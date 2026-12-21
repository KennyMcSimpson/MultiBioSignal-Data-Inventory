"""Pure-Python EEG channel evidence adjudicator (no I/O, no network).

Contract
--------
audit_channels(eeg: dict, channels: str | None) -> dict

``eeg``      : EEG sidecar JSON already merged along BIDS inheritance.  If the
               sidecar is missing or ambiguous the caller passes ``{}`` and
               records that fact elsewhere (this module never reads files).
``channels`` : raw text of the matching ``*_channels.tsv`` or ``None``.

Returned dict keys
------------------
state        : one of ``aux-present``, ``eeg-only-listed``, ``indeterminate``,
               ``conflict``.
types        : sorted list of declared *physiological* types (EOG/HEOG/VEOG ->
               EOG; ECG/EKG -> ECG; EMG, PPG, RESP, GSR, TEMP; EYEGAZE, PUPIL).
               Positive evidence is never erased by a later conflict.
flags        : sorted list of stable reason codes.
plus detail fields: tsv (status + per-type counts), json (parsed declarations),
conflicts, eeg_only_evidence, notes.

Semantics (conservative)
------------------------
* ``eeg-only-listed`` means only: every complete element type is EEG or a known
  non-physiological auxiliary (REF/TRIG/SYSCLOCK), no positive aux evidence in
  JSON or TSV, no ambiguity.  It does NOT mean no unpublished signal exists and
  says nothing about preprocessing.
* ``status=bad`` rows are still counted; bad status never removes a channel.
* File extensions and channel names never establish physiological type; explicit
  physio-like names on EEG-typed rows can block only the negative-only result.
* Unknown codes, MISC/AUX, blank/unclear units, duplicate channel names, malformed rows
  and count mismatches can never be accepted as pure.
"""

import csv
import io
import math
import re

STATES = ("aux-present", "eeg-only-listed", "indeterminate", "conflict")

# --- type vocabulary -------------------------------------------------------
PHYSIO_GROUPS = {
    "EOG": "EOG", "HEOG": "EOG", "VEOG": "EOG",
    "ECG": "ECG", "EKG": "ECG",
    "EMG": "EMG", "PPG": "PPG", "RESP": "RESP", "GSR": "GSR", "TEMP": "TEMP",
    "EYEGAZE": "EYEGAZE", "PUPIL": "PUPIL",
}
NON_PHYSIO_AUX = ("REF", "TRIG", "SYSCLOCK")
# JSON sidecar count fields -> canonical type
JSON_COUNT_FIELDS = (
    ("EEGChannelCount", "EEG"),
    ("EOGChannelCount", "EOG"),
    ("ECGChannelCount", "ECG"),
    ("EMGChannelCount", "EMG"),
    ("GSRChannelCount", "GSR"),
    ("PPGChannelCount", "PPG"),
)
AUX_JSON_FIELDS = (
    "EOGChannelCount", "ECGChannelCount", "EMGChannelCount",
    "GSRChannelCount", "PPGChannelCount",
)
EXTRA_UNRESOLVED_JSON_COUNTS = (
    "MiscChannelCount", "MISCChannelCount",
    "EDACHannelCount", "EDAChannelCount",
    "ECOGChannelCount", "SEEGChannelCount",
)
REQUIRED_COLS = ("type", "name", "units")
UNITS_ANY = "*"  # unit not constrained (name only)
UNITS_PHYSIO = (
    "uV", "µV", "μV", "V", "mV", "nV", "microV", "microvolts", "deg", "deg/s", "dps", "px",
    "m/s^2", "g", "cm/s^2", "m/s", "cm/s", "mm/s", "kPa", "mmHg", "cmH2O",
    "L/min", "ml", "mL", "L", "Ohm", "kOhm", "uS", "μS", "µS", "nS", "S", "degC", "C", "K",
    "°C", "bpm", "Hz", "m", "cm", "mm", "rad", "rad/s", "a.u.", "AU", "V/s",
    "mV/s", "uV/s", "N", "N/m", "Pa", "hPa", "bar", "mbar", "psi", "%",
    "dB", "s", "ms", "us", "beats/min", "breaths/min", "rpm", "counts",
)
UNITS_NONCANONICAL = {"microv", "microvolts"}
# units accepted for each canonical type (None => any non-empty unit)
UNITS_BY_TYPE = {
    "EEG": UNITS_PHYSIO,
    "EOG": UNITS_PHYSIO,
    "ECG": UNITS_PHYSIO,
    "EMG": UNITS_PHYSIO,
    "PPG": UNITS_PHYSIO,
    "RESP": UNITS_PHYSIO,
    "GSR": UNITS_PHYSIO,
    "TEMP": UNITS_PHYSIO,
    "EYEGAZE": UNITS_PHYSIO,
    "PUPIL": UNITS_PHYSIO,
    "REF": UNITS_PHYSIO,
    "TRIG": UNITS_ANY,
    "SYSCLOCK": UNITS_ANY,
}
# units that are clearly not measurements / unclear
UNITS_UNCLEAR = {"", "n/a", "na", "none", "null", "unknown", "?", "-", "--",
                 "tbd", "misc", "aux", "unit", "units", "arbitrary", "arb"}
UNITS_NON_MEASURE = {"V", "mV", "uV", "µV", "μV", "nV", "a.u.", "AU", "counts"}

_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_INT_RE = re.compile(r"^[+-]?\d+$")
_WS_RE = re.compile(r"\s+")
_PHYSIO_NAME = re.compile(
    r'(?<![A-Z])(?:'
    r'[HVLR]?EOG[NP]?|VEO(?:G[LU]?)?|HEO(?:G[LU]?)?|PSG_EOG[LR]?|'
    r'ECG|EKG|[LR]?EMG|CHIN|[LR]LEGN?|EXG|BIP|'
    r'PPG|PLETH|SPO2|FLOW|SNORE|ABDOMEN|RESP|GSR|EDA|BVP|TEMP|ERG|PUPIL'
    r')(?=\d|[\s_.\-+]|$)',
    re.I,
)


def _is_nonneg_int(v):
    """True only for a real non-negative integer (bool and float rejected)."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _json_number(v):
    """Return float for a finite JSON number (bool rejected), else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, str):
        s = v.strip()
        if _NUM_RE.match(s):
            f = float(s)
            return f if math.isfinite(f) else None
    return None


def _norm_code(raw):
    """Uppercase a type code; return (code, case_anomaly)."""
    s = raw.strip()
    up = s.upper()
    anomaly = s != up
    return up, anomaly


def _classify(code):
    """Map an upper-case code to (kind, canonical).

    kind: 'eeg' | 'physio' | 'nonphysio' | 'unknown'
    """
    if code == "EEG":
        return "eeg", "EEG"
    if code in PHYSIO_GROUPS:
        return "physio", PHYSIO_GROUPS[code]
    if code in NON_PHYSIO_AUX:
        return "nonphysio", code
    return "unknown", code


def _unit_ok(canon, units):
    """Return (ok, unclear).  Unclear units are never accepted."""
    u = (units or "").strip()
    low = u.lower()
    if low in UNITS_UNCLEAR or u == "":
        return False, True
    allowed = UNITS_BY_TYPE.get(canon)
    if allowed is None or allowed == UNITS_ANY:
        return True, False
    # exact or case-insensitive match against allowed list
    if u in allowed:
        return True, False
    lowset = {a.lower() for a in allowed}
    if low in lowset:
        return True, False
    return False, False


def _parse_tsv(text):
    """Parse channels TSV text.  Never infers from name/label/extension."""
    info = {
        "present": False, "valid": False, "header": [], "missing_cols": [],
        "rows": 0, "malformed_rows": 0, "bad_status_rows": 0,
        "type_counts": {}, "unknown_codes": [], "case_anomalies": [],
        "unclear_units": [], "unexpected_units": [], "noncanonical_units": [],
        "duplicate_names": [],
        "possible_aux_names": [], "duplicate_columns": [],
        "blank_type_rows": 0, "blank_units_rows": 0, "blank_name_rows": 0,
        "eeg_rows": 0, "nonphysio_rows": 0, "physio_rows": 0,
        "unknown_rows": 0, "empty": False,
    }
    if text is None:
        return info
    info["present"] = True
    if not isinstance(text, str):
        info["malformed_rows"] = 1
        return info
    # strip BOM and normalise newlines
    body = text.lstrip("\ufeff")
    lines = body.splitlines()
    if not lines or all(not ln.strip() for ln in lines):
        info["empty"] = True
        return info
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter="\t")
    try:
        rows = list(reader)
    except csv.Error:
        info["malformed_rows"] = 1
        return info
    if not rows:
        info["empty"] = True
        return info
    header = [h.strip() for h in rows[0]]
    info["header"] = header
    lower = [h.lower() for h in header]
    missing = [c for c in REQUIRED_COLS if c not in lower]
    info["missing_cols"] = missing
    if missing:
        return info
    info["duplicate_columns"] = sorted({h for h in lower if h and lower.count(h) > 1})
    if info["duplicate_columns"]:
        return info
    idx = {h: i for i, h in enumerate(lower)}
    type_i, name_i, unit_i = idx["type"], idx["name"], idx["units"]
    status_i = idx.get("status")
    info["valid"] = True
    counts = {}
    names = set()
    duplicates = set()
    for raw in rows[1:]:
        if not raw or all(not c.strip() for c in raw):
            continue
        info["rows"] += 1
        # malformed: fewer columns than header needs (type/name/units)
        if len(raw) <= max(type_i, name_i, unit_i):
            info["malformed_rows"] += 1
            continue
        raw_type = raw[type_i]
        raw_name = raw[name_i]
        raw_unit = raw[unit_i]
        if not raw_type.strip():
            info["blank_type_rows"] += 1
            info["unknown_rows"] += 1
            counts["<blank>"] = counts.get("<blank>", 0) + 1
            continue
        name = raw_name.strip()
        if not name:
            info["blank_name_rows"] += 1
        elif name in names:
            duplicates.add(name)
        else:
            names.add(name)
        if not raw_unit.strip():
            info["blank_units_rows"] += 1
        if status_i is not None and len(raw) > status_i:
            if raw[status_i].strip().lower() == "bad":
                info["bad_status_rows"] += 1
        code, anomaly = _norm_code(raw_type)
        if anomaly:
            info["case_anomalies"].append(raw_type.strip())
        kind, canon = _classify(code)
        counts[canon] = counts.get(canon, 0) + 1
        if kind == "eeg":
            info["eeg_rows"] += 1
            if _PHYSIO_NAME.search(name):
                info["possible_aux_names"].append(name)
        elif kind == "physio":
            info["physio_rows"] += 1
        elif kind == "nonphysio":
            info["nonphysio_rows"] += 1
        else:
            info["unknown_rows"] += 1
            if code not in info["unknown_codes"]:
                info["unknown_codes"].append(code)
        ok, unclear = _unit_ok(canon, raw_unit)
        if unclear:
            info["unclear_units"].append(raw_type.strip())
        elif not ok:
            info["unexpected_units"].append(raw_type.strip())
        elif raw_unit.strip().lower() in UNITS_NONCANONICAL:
            info["noncanonical_units"].append(raw_unit.strip())
    info["type_counts"] = counts
    info["duplicate_names"] = sorted(duplicates)
    return info


def _parse_json(eeg):
    """Parse EEG sidecar declarations.  Never infers from names."""
    out = {
        "present": False, "eeg_count": None, "aux_counts": {},
        "aux_invalid": [], "aux_zero": [], "aux_positive": [],
        "eeg_invalid": False, "eeg_zero": False, "eeg_positive": False,
        "has_any_count": False,
    }
    if not isinstance(eeg, dict) or not eeg:
        return out
    out["present"] = True
    for field, canon in JSON_COUNT_FIELDS:
        if field not in eeg:
            continue
        out["has_any_count"] = True
        v = eeg[field]
        if canon == "EEG":
            if _is_nonneg_int(v):
                out["eeg_count"] = v
                out["eeg_zero"] = v == 0
                out["eeg_positive"] = v > 0
            else:
                out["eeg_invalid"] = True
            continue
        if _is_nonneg_int(v):
            out["aux_counts"][canon] = v
            if v > 0:
                out["aux_positive"].append(canon)
            else:
                out["aux_zero"].append(canon)
        else:
            out["aux_invalid"].append(field)
    out["aux_positive"] = sorted(set(out["aux_positive"]))
    out["aux_zero"] = sorted(set(out["aux_zero"]))
    return out


def audit_channels(eeg, channels=None):
    """Adjudicate EEG channel evidence.  Pure function; see module docstring."""
    flags = set()
    conflicts = []
    notes = []

    j = _parse_json(eeg)
    t = _parse_tsv(channels)

    # ---- JSON flags ------------------------------------------------------
    if not j["present"]:
        flags.add("json-missing")
    if j["aux_invalid"]:
        flags.add("json-aux-count-invalid")
        notes.append("non-integer aux count: " + ",".join(j["aux_invalid"]))
    if j["eeg_invalid"]:
        flags.add("json-eeg-count-invalid")
    if j["aux_positive"]:
        flags.add("json-aux-positive")
    if j["aux_zero"]:
        flags.add("json-aux-zero")
    if j["eeg_zero"]:
        flags.add("json-eeg-zero")
    if j["eeg_positive"]:
        flags.add("json-eeg-positive")

    misc_unresolved = any(
        eeg.get(k) not in (None, '', 'n/a') and
        (not _is_nonneg_int(eeg[k]) or eeg[k] > 0)
        for k in EXTRA_UNRESOLVED_JSON_COUNTS
    ) if isinstance(eeg, dict) else False
    if misc_unresolved:
        flags.add('json-misc-aux-unresolved')

    # ---- TSV flags -------------------------------------------------------
    if not t['present']:
        flags.add('tsv-missing')
    elif t['empty']:
        flags.add('tsv-empty')
    elif not t["valid"]:
        if t['duplicate_columns']:
            flags.add('tsv-duplicate-column')
        else:
            flags.add('tsv-missing-columns')
            notes.append('missing columns: ' + ','.join(t['missing_cols']))
    else:
        if t["rows"] == 0:
            flags.add("tsv-no-data-rows")
        if t["malformed_rows"]:
            flags.add("tsv-malformed-rows")
        if t["blank_type_rows"]:
            flags.add("tsv-blank-type")
        if t["unknown_rows"]:
            flags.add("tsv-unknown-type")
            notes.append("unknown codes: " + ",".join(t["unknown_codes"]))
        if t["case_anomalies"]:
            flags.add("tsv-type-case-anomaly")
        if t["duplicate_names"]:
            flags.add("tsv-duplicate-name")
        if t["blank_name_rows"]:
            flags.add("tsv-blank-name")
        if t['possible_aux_names']:
            flags.add('tsv-eeg-type-physio-like-name')
        if t["unclear_units"]:
            flags.add("tsv-unclear-units")
        if t["unexpected_units"]:
            flags.add("tsv-unexpected-units")
        if t["noncanonical_units"]:
            flags.add("tsv-unit-noncanonical")
        if t["bad_status_rows"]:
            flags.add("tsv-bad-status-present")
        if t["physio_rows"]:
            flags.add("tsv-aux-present")
        if t["eeg_rows"] == 0 and t["rows"] > 0:
            flags.add("tsv-no-eeg-rows")

    # ---- declared physiological types (positive evidence, never erased) -
    types = set()
    for canon, n in t["type_counts"].items():
        if canon in PHYSIO_GROUPS.values() and n > 0:
            types.add(canon)
    for canon in j["aux_positive"]:
        types.add(canon)
    types = sorted(types)

    # ---- JSON vs TSV count reconciliation --------------------------------
    tsv_valid = t["valid"] and t["rows"] > 0
    tsv_counts = t["type_counts"] if t["valid"] else {}
    json_tsv_checked = False
    if tsv_valid and j["present"]:
        # aux fields
        for field, canon in JSON_COUNT_FIELDS:
            if canon == "EEG":
                continue
            if canon in j["aux_counts"]:
                json_tsv_checked = True
                jv = j["aux_counts"][canon]
                tv = tsv_counts.get(canon, 0)
                if jv != tv:
                    conflicts.append(
                        "count-mismatch:%s json=%d tsv=%d" % (canon, jv, tv)
                    )
        # EEGChannelCount
        if j["eeg_count"] is not None:
            json_tsv_checked = True
            tv = tsv_counts.get("EEG", 0)
            if j["eeg_count"] != tv:
                conflicts.append(
                    "count-mismatch:EEG json=%d tsv=%d" % (j["eeg_count"], tv)
                )
        if conflicts:
            flags.add("json-tsv-count-mismatch")
        if json_tsv_checked:
            flags.add("json-tsv-reconciled")

    # ---- explicit conflicts ---------------------------------------------
    # JSON positive aux vs TSV that shows zero of that type
    if tsv_valid:
        for canon in j["aux_positive"]:
            if tsv_counts.get(canon, 0) == 0:
                conflicts.append("json-positive-tsv-zero:%s" % canon)
    # JSON zero aux vs TSV positive of that type
    if tsv_valid:
        for canon in j["aux_zero"]:
            if tsv_counts.get(canon, 0) > 0:
                conflicts.append("json-zero-tsv-positive:%s" % canon)
    if conflicts:
        flags.add("conflict")

    # ---- decide state ----------------------------------------------------
    has_aux = bool(types)
    conflict = bool(conflicts)

    # pure-eligibility: only EEG + known non-physio aux, no ambiguity
    pure_blockers = []
    if not tsv_valid:
        pure_blockers.append("tsv-not-valid")
    else:
        if t["rows"] == 0:
            pure_blockers.append("tsv-no-rows")
        if t["malformed_rows"]:
            pure_blockers.append("tsv-malformed")
        if t["unknown_rows"]:
            pure_blockers.append("tsv-unknown")
        if t["duplicate_names"] or t["blank_name_rows"]:
            pure_blockers.append("tsv-name-ambiguous")
        if t["case_anomalies"]:
            pure_blockers.append("tsv-case-anomaly")
        if t["unclear_units"]:
            pure_blockers.append("tsv-unclear-units")
        if t["unexpected_units"]:
            pure_blockers.append("tsv-unexpected-units")
        if t["eeg_rows"] == 0:
            pure_blockers.append("tsv-no-eeg")
        if t['possible_aux_names']:
            pure_blockers.append('tsv-physio-like-name-unresolved')
    if misc_unresolved:
        pure_blockers.append('json-misc-aux-unresolved')
    if not j["present"]:
        pure_blockers.append("json-missing")
    if j["aux_invalid"] or j["eeg_invalid"]:
        pure_blockers.append("json-invalid-count")
    if j["aux_positive"]:
        pure_blockers.append("json-aux-positive")
    if j["eeg_zero"]:
        pure_blockers.append("json-eeg-zero")
    if j["present"] and not j["has_any_count"]:
        pure_blockers.append("json-no-counts")
    if conflict:
        pure_blockers.append("conflict")

    if conflict:
        state = "conflict"
    elif has_aux:
        state = "aux-present"
    elif not pure_blockers:
        state = "eeg-only-listed"
    else:
        state = "indeterminate"

    # eeg-only evidence: only true when state is eeg-only-listed
    eeg_only_evidence = {
        "json_present": j["present"],
        "json_aux_zero": j["aux_zero"],
        "json_eeg_positive": j["eeg_positive"],
        "tsv_valid": tsv_valid,
        "tsv_eeg_rows": t["eeg_rows"],
        "tsv_nonphysio_rows": t["nonphysio_rows"],
        "tsv_physio_rows": t["physio_rows"],
        "tsv_unknown_rows": t["unknown_rows"],
        "blockers": sorted(set(pure_blockers)),
    }

    return {
        "state": state,
        "types": types,
        "flags": sorted(flags),
        "conflicts": conflicts,
        "eeg_only_evidence": eeg_only_evidence,
        "tsv": t,
        "json": j,
        "notes": notes,
    }


# ---------------------------------------------------------------------------
# self-test
# ---------------------------------------------------------------------------
def _selftest():
    results = []

    def check(name, cond, detail=""):
        results.append((name, bool(cond), detail))
        if not cond:
            print("FAIL:", name, detail)

    # 1. JSON negative (all zero) + complete EEG+TRIG TSV -> eeg-only-listed
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\nTrig\tTRIG\tV\n",
    )
    check("negative-json+EEG+TRIG -> eeg-only-listed",
          r["state"] == "eeg-only-listed" and r["types"] == [],
          repr(r["state"]) + " " + repr(r["types"]) + " " + repr(r["flags"]))

    # 2. JSON positive EOG, TSV shows EOG -> aux-present
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 1, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\nHEOG\tEOG\tuV\n",
    )
    check("json-positive-eog+tsv-eog -> aux-present",
          r["state"] == "aux-present" and r["types"] == ["EOG"],
          repr(r["state"]) + " " + repr(r["types"]))

    # 3. JSON positive EOG, TSV zero EOG -> conflict, types keeps EOG
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 1, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\n",
    )
    check("json-positive-tsv-zero -> conflict, keeps EOG",
          r["state"] == "conflict" and r["types"] == ["EOG"]
          and "conflict" in r["flags"],
          repr(r["state"]) + " " + repr(r["types"]) + " " + repr(r["flags"]))
    # 4. JSON negative but TSV has EOG -> conflict, keeps EOG
    # 4. JSON negative but TSV has EOG -> conflict, keeps EOG
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\nHEOG\tEOG\tuV\n",
    )
    check("json-zero-tsv-positive -> conflict, keeps EOG",
          r["state"] == "conflict" and r["types"] == ["EOG"],
          repr(r["state"]) + " " + repr(r["types"]))

    # 5. HEOG/VEOG -> EOG; ECG/EKG -> ECG
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 2, "ECGChannelCount": 2,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\nHEOG\tHEOG\tuV\n"
        "VEOG\tVEOG\tuV\nECG\tECG\tmV\nEKG\tEKG\tmV\n",
    )
    check("HEOG/VEOG->EOG, ECG/EKG->ECG",
          r["state"] == "aux-present" and r["types"] == ["ECG", "EOG"],
          repr(r["state"]) + " " + repr(r["types"]))

    # 6. unknown channel type -> indeterminate, cannot be pure
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\nX\tMISC\tuV\n",
    )
    check("unknown type -> indeterminate",
          r["state"] == "indeterminate" and "tsv-unknown-type" in r["flags"],
          repr(r["state"]) + " " + repr(r["flags"]))

    # 7. missing column -> indeterminate
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\nFp1\tEEG\nFp2\tEEG\n",
    )
    check("missing units column -> indeterminate",
          r["state"] == "indeterminate"
          and "tsv-missing-columns" in r["flags"],
          repr(r["state"]) + " " + repr(r["flags"]))

    # 8. bad status still counted (not removed)
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 1, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\tstatus\nFp1\tEEG\tuV\tgood\nFp2\tEEG\tuV\tgood\n"
        "HEOG\tEOG\tuV\tbad\n",
    )
    check("bad status still counted -> aux-present",
          r["state"] == "aux-present" and r["types"] == ["EOG"],
          repr(r["state"]) + " " + repr(r["types"]))

    # 9. Multiple distinct channels of the same type are normal, duplicate names are not.
    r = audit_channels({"EEGChannelCount": 2}, "name\ttype\tunits\nA\tEEG\tuV\nB\tEEG\tuV\n"
                       "T1\tTRIG\tV\nT2\tTRIG\tV\n")
    check("same type, different names -> eeg-only-listed", r["state"] == "eeg-only-listed", repr(r))
    r = audit_channels({"EEGChannelCount": 2}, "name\ttype\tunits\nA\tEEG\tuV\nA\tEEG\tuV\n")
    check("duplicate name -> indeterminate", r["state"] == "indeterminate" and
          "tsv-duplicate-name" in r["flags"], repr(r))

    # 10. no TSV, JSON all zero -> indeterminate (not pure)
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        None,
    )
    check("no TSV + json zero -> indeterminate",
          r["state"] == "indeterminate" and "tsv-missing" in r["flags"],
          repr(r["state"]) + " " + repr(r["flags"]))

    # 11. empty eeg dict + valid pure TSV -> indeterminate (json-missing)
    r = audit_channels(
        {},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\n",
    )
    check("empty json + pure TSV -> indeterminate",
          r["state"] == "indeterminate" and "json-missing" in r["flags"],
          repr(r["state"]) + " " + repr(r["flags"]))

    # 12. lowercase 'eeg' accepted with case anomaly, but not pure
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\teeg\tuV\nFp2\tEEG\tuV\n",
    )
    check("lowercase eeg -> case anomaly, indeterminate",
          r["state"] == "indeterminate"
          and "tsv-type-case-anomaly" in r["flags"],
          repr(r["state"]) + " " + repr(r["flags"]))

    # 13. EEGChannelCount mismatch -> conflict
    r = audit_channels(
        {"EEGChannelCount": 3, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\n",
    )
    check("EEGChannelCount mismatch -> conflict",
          r["state"] == "conflict"
          and "json-tsv-count-mismatch" in r["flags"],
          repr(r["state"]) + " " + repr(r["flags"]))

    # 14. unclear units -> indeterminate
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 0, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tn/a\n",
    )
    check("unclear units -> indeterminate",
          r["state"] == "indeterminate"
          and "tsv-unclear-units" in r["flags"],
          repr(r["state"]) + " " + repr(r["flags"]))

    # 15. aux count mismatch (JSON EOG=1, TSV EOG=2) -> conflict, keeps EOG
    r = audit_channels(
        {"EEGChannelCount": 2, "EOGChannelCount": 1, "ECGChannelCount": 0,
         "EMGChannelCount": 0},
        "name\ttype\tunits\nFp1\tEEG\tuV\nFp2\tEEG\tuV\nA\tEOG\tuV\nB\tEOG\tuV\n",
    )
    check("aux count mismatch -> conflict, keeps EOG",
          r["state"] == "conflict" and r["types"] == ["EOG"],
          repr(r["state"]) + " " + repr(r["types"]))

    # 16. JSON positive EMG, no TSV -> aux-present (positive evidence)
    r = audit_channels({"EMGChannelCount": 1}, None)
    check("json positive EMG no TSV -> aux-present",
          r["state"] == "aux-present" and r["types"] == ["EMG"],
          repr(r["state"]) + " " + repr(r["types"]))

    one_eeg = 'name\ttype\tunits\nFp1\tEEG\tuV\n'
    r = audit_channels({'EEGChannelCount':1,'MiscChannelCount':1},one_eeg)
    check('untyped misc declaration blocks pure', r['state']=='indeterminate' and not r['types'], repr(r))
    r = audit_channels({'EEGChannelCount':1},one_eeg.replace('Fp1','EKG2'))
    check('name clue blocks pure without asserting an ECG', r['state']=='indeterminate' and not r['types'], repr(r))
    r = audit_channels({'EEGChannelCount':1},'name\ttype\ttype\tunits\nFp1\tEOG\tEEG\tuV\n')
    check('duplicate type header is not negative or positive typed evidence',
          r['state']=='indeterminate' and 'tsv-duplicate-column' in r['flags'], repr(r))
    r = audit_channels({'EEGChannelCount': 1}, 'name\ttype\tunits\nFp1\tEEG\tmicroV\n')
    check('microV accepted with noncanonical flag',
          r['state'] == 'eeg-only-listed' and 'tsv-unit-noncanonical' in r['flags'], repr(r))
    r = audit_channels({'EEGChannelCount': 1}, 'name\ttype\tunits\nFp1\tEEG\tmicroV/24\n')
    check('microV/24 remains unexpected unit',
          r['state'] == 'indeterminate' and 'tsv-unexpected-units' in r['flags'], repr(r))
    r = audit_channels({'EEGChannelCount': 1}, 'name\ttype\tunits\nEXG1\tEEG\tuV\n')
    check('EXG1 on EEG-typed row blocks pure',
          r['state'] == 'indeterminate' and 'tsv-eeg-type-physio-like-name' in r['flags'], repr(r))
    r = audit_channels({'EEGChannelCount': 1, 'GSRChannelCount': 1},
                       'name\ttype\tunits\nFp1\tEEG\tuV\nG1\tGSR\tuS\n')
    check('GSRChannelCount reconciles with GSR row',
          r['state'] == 'aux-present' and r['types'] == ['GSR'], repr(r))
    r = audit_channels({'EEGChannelCount': 0, 'PPGChannelCount': 2, 'EDACHannelCount': 1}, None)
    check('PPGChannelCount positive detected and EDACHannelCount flagged',
          r['state'] == 'aux-present' and r['types'] == ['PPG']
          and 'json-misc-aux-unresolved' in r['flags'], repr(r))

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print("SELFTEST %d/%d passed" % (passed, total))
    return 0 if passed == total else 1


if __name__ == "__main__":
    import sys
    sys.exit(_selftest())
