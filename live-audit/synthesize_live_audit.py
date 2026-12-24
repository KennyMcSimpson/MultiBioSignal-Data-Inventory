# -*- coding: utf-8 -*-
"""Round 3 Live Download & Waveform Decoding Audit Synthesizer + Cross-Artifact Verifier.

Reads:
- 4 live probe receipt JSONLs (track1_physionet, track2_external, track3_openneuro, track4_companions)
- 5 manifest JSONLs (track1..4 + non_open_direct_90)
- master-synthesis/master_datasets.jsonl

Enforces 100% coverage, zero duplicates, zero UTF-8 BOM, zero hidden tmp_cleanup_ok=False,
anti-fake-L4 & anti-fake-PASS invariants, and master conservation.

Produces:
- live_download_audit.jsonl
- live_download_audit.tsv
- live_download_audit.parquet
- live_audit_summary.json
- 全量公开数据集实操下载与波形解码体检报告.md

And runs strict post-write cross-artifact verification (JSONL == TSV == Parquet == Summary == MD + zero BOM).
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import biosignal_decoders as bd
import probe_common as pc

DEFAULT_MANIFESTS_DIR = SCRIPT_DIR / "manifests"
DEFAULT_RECEIPTS_DIR = SCRIPT_DIR / "receipts"
DEFAULT_MASTER_JSONL = SCRIPT_DIR.parent / "master-synthesis" / "master_datasets.jsonl"
DEFAULT_OUT_DIR = SCRIPT_DIR

REPORT_FILENAME = "全量公开数据集实操下载与波形解码体检报告.md"
AUDIT_JSONL_NAME = "live_download_audit.jsonl"
AUDIT_TSV_NAME = "live_download_audit.tsv"
AUDIT_PARQUET_NAME = "live_download_audit.parquet"
SUMMARY_JSON_NAME = "live_audit_summary.json"

PROBED_TRACKS = (
    ("track1_physionet", "track1_physionet.jsonl", "master_open_direct_728"),
    ("track2_external", "track2_external.jsonl", "master_open_direct_728"),
    ("track3_openneuro", "track3_openneuro.jsonl", "master_open_direct_728"),
    ("track4_companions", "track4_companions.jsonl", "companion_text_open_71"),
)

BRAIN_MODALITIES = frozenset({"EEG", "MEG", "FNIRS"})
HEART_VASCULAR_MODALITIES = frozenset({"ECG", "PPG", "ABP_BP"})

QC_SEVERITY = {
    "clean": 0,
    "minor_warnings": 1,
    "severe_artifacts": 2,
    "unusable_empty_or_corrupt": 3,
}

NON_PASS_L4_DISALLOWED_STATUSES = frozenset(
    {
        "FAIL_CORRUPT_OR_UNREADABLE",
        "BLOCKED_NET_OR_PORTAL",
        "EMPTY_OR_NO_WAVEFORM",
        "SKIPPED_LICENSE_OR_README_CONFLICT",
        "NEEDS_CREDENTIAL_NOT_PROBED",
    }
)

FLAT_COLUMNS = [
    "global_id",
    "dataset_id",
    "name",
    "scope_group",
    "manifest_track",
    "source_track",
    "repository",
    "portal_adapter",
    "primary_url",
    "access_tier",
    "primary_modality",
    "modalities_present_declared",
    "is_multimodal_declared",
    "sync_evidence_level_v2",
    "sync_evidence_level_v3",
    "storage_gb_declared",
    "probed",
    "live_status",
    "verified_utc",
    "download_mode",
    "files_attempted",
    "files_downloaded",
    "bytes_downloaded",
    "peak_tmp_bytes",
    "tmp_cleanup_ok",
    "h_free_gb_after",
    "decoded_files_count",
    "decoded_ok_count",
    "decoded_fail_count",
    "formats_decoded",
    "modalities_decoded",
    "sampling_rates_hz_decoded",
    "total_duration_sec_decoded",
    "worst_qc_status",
    "max_nan_inf_frac",
    "max_clipped_frac",
    "any_int24_min_sentinel",
    "total_flatline_channels",
    "total_active_channels",
    "sha256_mismatch_count",
    "metadata_mismatch_flags",
    "s3_fallback_latest_used",
    "l4_verified",
    "l4_upgraded_from_v2",
    "l4_verified_modalities",
    "l4_timing_delta_sec",
    "l4_overlap_sec",
    "l4_reason",
    "is_brain_heart_l4",
    "companions_attempted",
    "companions_ok",
    "companion_n_rows_total",
    "companion_median_text_len",
    "text_source_authenticity",
    "text_modality_type",
    "defect_categories",
    "notes_summary",
]


class AuditIntegrityError(ValueError):
    """Raised when live audit inputs or synthesized outputs violate integrity invariants."""

    def __init__(self, code: str, message: str, details: Optional[List[str]] = None) -> None:
        self.code = code
        self.details = details or []
        super().__init__(f"[{code}] {message}")


# ---------------------------------------------------------------------------
# Strict UTF-8 No-BOM I/O Helpers
# ---------------------------------------------------------------------------


def _assert_no_bom(path: Path) -> None:
    if not path.exists():
        raise AuditIntegrityError("MISSING_FILE", f"Required file does not exist: {path}")
    with path.open("rb") as f:
        head = f.read(3)
    if head == b"\xef\xbb\xbf":
        raise AuditIntegrityError("BOM_DETECTED", f"UTF-8 BOM detected (forbidden): {path}")


def _read_jsonl_strict(path: Path, *, unique_key: Optional[str] = "global_id") -> List[Dict[str, Any]]:
    _assert_no_bom(path)
    rows: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    dups: List[str] = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, start=1):
            s = raw.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except json.JSONDecodeError as exc:
                raise AuditIntegrityError(
                    "CORRUPT_JSONL", f"Invalid JSON on line {line_no} of {path}: {exc}"
                ) from exc
            if not isinstance(obj, dict):
                raise AuditIntegrityError(
                    "CORRUPT_JSONL", f"Line {line_no} of {path} is not a JSON object"
                )
            if unique_key:
                k = obj.get(unique_key)
                if not isinstance(k, str) or not k.strip():
                    raise AuditIntegrityError(
                        "MISSING_GLOBAL_ID", f"Missing {unique_key!r} on line {line_no} of {path}"
                    )
                if k in seen:
                    dups.append(k)
                seen.add(k)
            rows.append(obj)
    if dups:
        raise AuditIntegrityError(
            "DUPLICATE_GLOBAL_ID",
            f"Found {len(dups)} duplicate {unique_key} values in {path.name}: {dups[:10]}",
            details=dups,
        )
    return rows


def _write_text_utf8_nobom(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8")
    if data.startswith(b"\xef\xbb\xbf"):
        raise AuditIntegrityError("BOM_DETECTED", f"Refusing to write UTF-8 BOM to {path}")
    with path.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _safe_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    return fv if math.isfinite(fv) else None


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _as_str_list(val: Any) -> List[str]:
    if val is None:
        return []
    if isinstance(val, str):
        s = val.strip()
        return [s] if s else []
    if isinstance(val, (list, tuple, set)):
        return [str(x).strip() for x in val if x is not None and str(x).strip()]
    return [str(val).strip()]


# ---------------------------------------------------------------------------
# Strict Input Validation & Anti-Forgery Gates
# ---------------------------------------------------------------------------


def _validate_receipt_integrity(
    rec: Dict[str, Any],
    *,
    manifest_track: str,
) -> None:
    gid = rec.get("global_id", "<unknown>")
    try:
        pc.validate_receipt(rec)
    except ValueError as exc:
        raise AuditIntegrityError(
            "INVALID_RECEIPT_SCHEMA", f"Track {manifest_track} receipt {gid}: {exc}"
        ) from exc

    # 1. Zero hidden tmp_cleanup_ok == False
    if rec["tmp_cleanup_ok"] is not True:
        raise AuditIntegrityError(
            "TMP_CLEANUP_FAILURE_DETECTED",
            f"Track {manifest_track} receipt {gid} has tmp_cleanup_ok={rec['tmp_cleanup_ok']!r}",
            details=[gid],
        )

    live_status = str(rec["live_status"]).strip()
    download_mode = str(rec["download_mode"]).strip()
    bytes_dl = int(rec["bytes_downloaded"])
    files_dl = int(rec["files_downloaded"])
    decoded_files = rec["decoded_files"]
    ok_decodes = [d for d in decoded_files if isinstance(d, dict) and d.get("ok") is True]

    # 2. Anti-Fake-PASS gate
    is_remote_toc = "remote" in download_mode.lower() and "toc" in download_mode.lower()
    if live_status in ("PASS_READY", "PASS_WITH_CAVEATS") and not is_remote_toc:
        if bytes_dl <= 0 or files_dl <= 0:
            raise AuditIntegrityError(
                "FAKE_PASS_ZERO_BYTES_OR_NO_OK_DECODE",
                f"Receipt {gid} claims {live_status} (mode={download_mode}) with files_downloaded={files_dl}, bytes_downloaded={bytes_dl}",
                details=[gid],
            )
        if decoded_files and len(ok_decodes) == 0:
            raise AuditIntegrityError(
                "FAKE_PASS_ZERO_BYTES_OR_NO_OK_DECODE",
                f"Receipt {gid} claims {live_status} but 0/{len(decoded_files)} decoded_files have ok=True",
                details=[gid],
            )

    # 3. Anti-Fake-L4 gate
    l4 = rec.get("l4_sync_result")
    if isinstance(l4, dict) and l4.get("l4_verified") is True:
        if live_status in NON_PASS_L4_DISALLOWED_STATUSES:
            raise AuditIntegrityError(
                "FAKE_L4_DETECTED",
                f"Receipt {gid} claims l4_verified=True despite live_status={live_status}",
                details=[gid],
            )
        if bytes_dl <= 0 or files_dl <= 0:
            raise AuditIntegrityError(
                "FAKE_L4_DETECTED",
                f"Receipt {gid} claims l4_verified=True with bytes_downloaded={bytes_dl}, files_downloaded={files_dl}",
                details=[gid],
            )
        if len(ok_decodes) == 0:
            raise AuditIntegrityError(
                "FAKE_L4_DETECTED",
                f"Receipt {gid} claims l4_verified=True without any decoded_files entry having ok=True",
                details=[gid],
            )
        v_mods = [str(m) for m in (l4.get("verified_modalities") or [])]
        phys_mods = sorted({m for m in v_mods if m in bd.PHYSIOLOGICAL_MODALITIES})
        if len(phys_mods) < 2:
            raise AuditIntegrityError(
                "FAKE_L4_DETECTED",
                f"Receipt {gid} claims l4_verified=True with <2 physiological modalities: {v_mods}",
                details=[gid],
            )
        ov = _safe_float(l4.get("overlap_sec"))
        if ov is not None and ov <= 0.0:
            raise AuditIntegrityError(
                "FAKE_L4_DETECTED",
                f"Receipt {gid} claims l4_verified=True with non-positive overlap_sec={ov}",
                details=[gid],
            )


def _extract_metadata_mismatches(rec: Dict[str, Any]) -> List[str]:
    flags: Set[str] = set()
    notes_list = _as_str_list(rec.get("notes"))

    # Inspect explicit parity dicts if present (Track 3 / OpenNeuro top-level or inside signal_qc_summary)
    sqc_mp = (rec.get("signal_qc_summary") or {}).get("metadata_parity") if isinstance(rec.get("signal_qc_summary"), dict) else None
    for mp in (rec.get("metadata_parity"), rec.get("bids_parity"), rec.get("parity_summary"), sqc_mp):
        if isinstance(mp, dict):
            for flag_k, alias_k in (
                ("fs_mismatch", "fs_mismatch_count"),
                ("ch_count_mismatch", "ch_count_mismatch_count"),
                ("dur_mismatch", "dur_mismatch_count"),
                ("header_mismatch", "header_mismatch_count"),
            ):
                v = mp.get(flag_k)
                vc = mp.get(alias_k)
                if (
                    v is True
                    or (isinstance(v, (int, float)) and v > 0)
                    or (isinstance(v, list) and len(v) > 0)
                    or (isinstance(vc, (int, float)) and vc > 0)
                ):
                    flags.add(flag_k)
            for mk in _as_str_list(mp.get("mismatches")):
                flags.add(mk)

    # Inspect decoded_files entries
    for df in rec.get("decoded_files") or []:
        if not isinstance(df, dict):
            continue
        for flag_k in ("fs_mismatch", "ch_count_mismatch", "dur_mismatch"):
            if df.get(flag_k) is True:
                flags.add(flag_k)
        if df.get("sha256_match") is False:
            flags.add("sha256_mismatch")
        mp = df.get("metadata_parity")
        if isinstance(mp, dict):
            for flag_k in ("fs_mismatch", "ch_count_mismatch", "dur_mismatch"):
                if mp.get(flag_k) is True:
                    flags.add(flag_k)
        for w in _as_str_list(df.get("warnings")):
            wl = w.lower()
            if "vhdr_pointer_mismatch" in wl:
                flags.add("vhdr_pointer_mismatch")
            elif "fdt_name_fallback" in wl:
                flags.add("fdt_pointer_mismatch")
            elif "datapoints_mismatch" in wl:
                flags.add("datapoints_mismatch")

    # Inspect notes tokens
    for n in notes_list:
        nl = n.lower()
        for tok in ("fs_mismatch", "ch_count_mismatch", "dur_mismatch", "sha256_mismatch", "vhdr_pointer_mismatch"):
            if tok in nl:
                flags.add(tok)

    return sorted(flags)


def _normalize_probed_row(
    manifest_row: Dict[str, Any],
    rec: Dict[str, Any],
    *,
    manifest_track: str,
    scope_group: str,
    master_row: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    gid = manifest_row["global_id"]
    ds_id = str(manifest_row.get("dataset_id") or rec.get("dataset_id") or gid)
    name = str(manifest_row.get("name") or (master_row or {}).get("name") or ds_id)
    source_track = str(manifest_row.get("source_track") or manifest_row.get("source_catalog") or rec.get("source_track") or manifest_track)
    repository = str(manifest_row.get("repository") or (master_row or {}).get("repository") or "")
    portal_adapter = str(manifest_row.get("portal_adapter") or rec.get("portal_adapter") or "")
    primary_url = str(manifest_row.get("primary_url") or (master_row or {}).get("primary_url") or "")
    access_tier = str(manifest_row.get("access_tier") or (master_row or {}).get("access_tier") or "open_direct")
    primary_modality = str(manifest_row.get("primary_modality") or (master_row or {}).get("primary_modality") or "")
    modalities_declared = _as_str_list(manifest_row.get("modalities_present") or (master_row or {}).get("modalities_present"))
    is_multimodal_decl = bool(manifest_row.get("is_multimodal", (master_row or {}).get("is_multimodal", len(modalities_declared) >= 2)))
    sync_v2 = str(manifest_row.get("sync_evidence_level") or (master_row or {}).get("sync_evidence_level") or "N/A")
    storage_gb_decl = _safe_float(manifest_row.get("storage_gb_declared", (master_row or {}).get("storage_gb_declared")))

    decoded_files = [d for d in (rec.get("decoded_files") or []) if isinstance(d, dict)]
    decoded_ok = [d for d in decoded_files if d.get("ok") is True]
    decoded_fail = [d for d in decoded_files if d.get("ok") is not True]

    sqc = rec.get("signal_qc_summary") if isinstance(rec.get("signal_qc_summary"), dict) else {}
    formats_decoded: Set[str] = set(_as_str_list(sqc.get("formats_decoded")))
    modalities_decoded: Set[str] = set(_as_str_list(sqc.get("modalities_decoded")))
    fs_decoded: Set[float] = set()
    for fv in (sqc.get("sampling_rates_hz") or []):
        f = _safe_float(fv)
        if f is not None and f > 0:
            fs_decoded.add(round(f, 3))

    worst_qc: Optional[str] = sqc.get("worst_qc_status") or sqc.get("qc_status")
    max_nan = _safe_float(sqc.get("max_nan_inf_frac", sqc.get("nan_inf_frac")))
    max_clip = _safe_float(sqc.get("max_clipped_frac", sqc.get("clipped_frac")))
    any_int24 = bool(sqc.get("any_int24_min_sentinel") or sqc.get("int24_min_sentinel_detected"))
    tot_flat = _safe_int(sqc.get("total_flatline_channels", sqc.get("flatline_channels_count")), 0)
    tot_active = _safe_int(sqc.get("total_active_channels", sqc.get("non_trivial_channels_count")), 0)
    sha_mismatch = _safe_int(sqc.get("sha256_mismatch_count"), 0)
    tot_dur = _safe_float(sqc.get("total_duration_sec_decoded")) or 0.0

    # Fallback enrichment directly from waveform decoded_files when summary omits per-field stats
    # (Strictly skip Track 4 companion tables & role=='companion' CSV/TSV so sparse clinical lab tables never pollute waveform QC!)
    dur_from_files = 0.0
    is_waveform_track = manifest_track != "track4_companions"
    for d in decoded_ok:
        is_comp_role = str(d.get("role") or "").lower() == "companion"
        if d.get("format"):
            formats_decoded.add(str(d["format"]))
        for m in _as_str_list(d.get("modalities_detected")):
            modalities_decoded.add(m)
        f = _safe_float(d.get("sampling_rate_hz"))
        if f is not None and f > 0:
            fs_decoded.add(round(f, 3))
        dur = _safe_float(d.get("duration_sec"))
        if dur is not None and dur > 0:
            dur_from_files += dur
        if d.get("sha256_match") is False and sha_mismatch == 0:
            sha_mismatch += 1
        if not is_waveform_track or is_comp_role:
            continue
        dqc = d.get("signal_qc") if isinstance(d.get("signal_qc"), dict) else None
        if dqc:
            st = dqc.get("qc_status")
            if st and (worst_qc is None or QC_SEVERITY.get(str(st), 0) > QC_SEVERITY.get(str(worst_qc), 0)):
                worst_qc = str(st)
            nf = _safe_float(dqc.get("nan_inf_frac"))
            if nf is not None:
                max_nan = nf if max_nan is None else max(max_nan, nf)
            cf = _safe_float(dqc.get("clipped_frac"))
            if cf is not None:
                max_clip = cf if max_clip is None else max(max_clip, cf)
            if dqc.get("int24_min_sentinel_detected"):
                any_int24 = True
            if "total_flatline_channels" not in sqc:
                tot_flat += len(dqc.get("flatline_channels") or [])
            if "total_active_channels" not in sqc:
                tot_active += _safe_int(dqc.get("non_trivial_channels_count"), 0)
        elif d.get("qc_status"):
            st = str(d["qc_status"])
            if worst_qc is None or QC_SEVERITY.get(st, 0) > QC_SEVERITY.get(str(worst_qc), 0):
                worst_qc = st

    if tot_dur <= 0.0 and dur_from_files > 0.0:
        tot_dur = round(dur_from_files, 3)

    # L4 Sync normalization
    l4 = rec.get("l4_sync_result") if isinstance(rec.get("l4_sync_result"), dict) else {}
    l4_verified = bool(l4.get("l4_verified") is True)
    l4_mods = sorted({str(m) for m in (l4.get("verified_modalities") or []) if str(m) in bd.PHYSIOLOGICAL_MODALITIES}) if l4_verified else []
    l4_delta = _safe_float(l4.get("timing_delta_sec")) if l4_verified else None
    l4_overlap = _safe_float(l4.get("overlap_sec")) if l4_verified else None
    l4_reason = str(l4.get("reason") or ("l4_not_evaluated" if not l4 else ""))
    sync_v3 = "L4_waveform_verified_sync" if l4_verified else sync_v2
    l4_upgraded = bool(l4_verified and sync_v2 != "L4_waveform_verified_sync")
    is_brain_heart_l4 = bool(
        l4_verified
        and (set(l4_mods) & BRAIN_MODALITIES)
        and (set(l4_mods) & HEART_VASCULAR_MODALITIES)
    )

    # Companion / Text QC normalization
    cqc = rec.get("companion_qc_summary") if isinstance(rec.get("companion_qc_summary"), dict) else {}
    comp_attempted = _safe_int(cqc.get("companions_attempted", cqc.get("files_attempted")), 0)
    comp_ok = _safe_int(cqc.get("companions_decoded_ok", cqc.get("files_decoded_ok")), 0)
    comp_rows_tot = _safe_int(cqc.get("total_rows_parsed", cqc.get("n_rows_total")), 0)
    comp_med_text = _safe_float(cqc.get("median_text_len"))

    tables = cqc.get("tables") if isinstance(cqc.get("tables"), list) else []
    text_lens: List[float] = []
    if comp_rows_tot == 0 and tables:
        for tb in tables:
            if isinstance(tb, dict):
                comp_rows_tot += _safe_int(tb.get("n_rows"), 0)
                tl = _safe_float(tb.get("median_text_len"))
                if tl is not None and tl > 0:
                    text_lens.append(tl)
    if manifest_track == "track4_companions" and comp_attempted == 0 and decoded_files:
        comp_attempted = len(decoded_files)
        comp_ok = len(decoded_ok)
    if comp_rows_tot == 0 and manifest_track == "track4_companions":
        for d in decoded_ok:
            tqc = d.get("tabular_qc") or (d.get("metadata") or {}).get("tabular_qc") or {}
            comp_rows_tot += _safe_int(tqc.get("n_rows", d.get("n_rows", d.get("n_samples"))), 0)
            tcs = tqc.get("text_columns_stats") if isinstance(tqc.get("text_columns_stats"), dict) else {}
            for _col, st in tcs.items():
                if isinstance(st, dict):
                    ml = _safe_float(st.get("median_len"))
                    if ml is not None and ml > 0:
                        text_lens.append(ml)
    if comp_med_text is None and text_lens:
        comp_med_text = round(float(max(text_lens)), 2)

    meta_flags = _extract_metadata_mismatches(rec)
    s3_fallback = bool(rec.get("s3_fallback_latest_used") is True)
    live_status = str(rec["live_status"]).strip()

    # Classify defects honestly
    defects: List[str] = []
    if live_status == "FAIL_CORRUPT_OR_UNREADABLE":
        defects.append("corrupt_or_unreadable")
    if live_status == "BLOCKED_NET_OR_PORTAL":
        defects.append("portal_or_net_blocked")
    if live_status == "EMPTY_OR_NO_WAVEFORM":
        defects.append("empty_no_waveform")
    if live_status == "SKIPPED_LICENSE_OR_README_CONFLICT":
        defects.append("readme_license_conflict")
    if worst_qc in ("severe_artifacts", "unusable_empty_or_corrupt"):
        defects.append(f"qc_{worst_qc}")
    if any_int24:
        defects.append("int24_min_sentinel")
    if tot_flat > 0:
        defects.append("flatline_channels")
    if max_nan is not None and max_nan >= 0.1:
        defects.append("high_nan_inf")
    if max_clip is not None and max_clip >= 0.1:
        defects.append("high_clipping")
    if sha_mismatch > 0:
        defects.append("sha256_mismatch")
    if meta_flags:
        defects.append("metadata_parity_mismatch")

    # Compact sample decoded evidence (prioritize ok waveform files first so L4 tables always cite real waveforms)
    def _ev_sort_key(d: Dict[str, Any]) -> Tuple[int, int, int]:
        is_ok = 1 if d.get("ok") is True else 0
        has_fs = 1 if (_safe_float(d.get("sampling_rate_hz")) or 0.0) > 0 else 0
        is_wf_role = 1 if str(d.get("role") or "").lower() in ("waveform", "eeg_main", "physio", "archive_member") else 0
        return (-is_ok, -has_fs, -is_wf_role)

    sample_ev: List[Dict[str, Any]] = []
    for d in sorted(decoded_files, key=_ev_sort_key)[:6]:
        sample_ev.append(
            {
                "path": d.get("path") or d.get("rel_path") or d.get("file") or "",
                "role": d.get("role"),
                "format": d.get("format"),
                "ok": bool(d.get("ok")),
                "n_channels": d.get("n_channels"),
                "sampling_rate_hz": _safe_float(d.get("sampling_rate_hz")),
                "duration_sec": _safe_float(d.get("duration_sec")),
                "sha256": str(d.get("sha256") or "")[:64],
                "error": d.get("error"),
            }
        )

    notes_raw = rec.get("notes")
    if isinstance(notes_raw, list):
        notes_str = "; ".join(str(x) for x in notes_raw[:15])
    else:
        notes_str = str(notes_raw or "")
    # If notes are empty on a failed/corrupt row, synthesize exact decode error(s) from decoded_files
    if (not notes_str.strip() or live_status == "FAIL_CORRUPT_OR_UNREADABLE") and decoded_fail:
        err_snippets = []
        for df in decoded_fail[:2]:
            ep = df.get("path") or df.get("rel_path") or df.get("file") or ""
            em = df.get("error") or "decode_failed"
            err_snippets.append(f"{ep}: {em}" if ep else str(em))
        err_joined = "; ".join(err_snippets)
        notes_str = f"{notes_str}; {err_joined}" if notes_str.strip() else err_joined

    peak_tmp = _safe_int(rec.get("peak_tmp_bytes"), -1)
    peak_tmp_out: Optional[int] = peak_tmp if peak_tmp >= 0 else None

    return pc.sanitize_for_json(
        {
            "global_id": gid,
            "dataset_id": ds_id,
            "name": name,
            "scope_group": scope_group,
            "manifest_track": manifest_track,
            "source_track": source_track,
            "repository": repository,
            "portal_adapter": portal_adapter,
            "primary_url": primary_url,
            "access_tier": access_tier,
            "primary_modality": primary_modality,
            "modalities_present_declared": modalities_declared,
            "is_multimodal_declared": is_multimodal_decl,
            "sync_evidence_level_v2": sync_v2,
            "sync_evidence_level_v3": sync_v3,
            "storage_gb_declared": storage_gb_decl,
            "probed": True,
            "live_status": live_status,
            "verified_utc": str(rec["verified_utc"]),
            "download_mode": str(rec["download_mode"]),
            "files_attempted": int(rec["files_attempted"]),
            "files_downloaded": int(rec["files_downloaded"]),
            "bytes_downloaded": int(rec["bytes_downloaded"]),
            "peak_tmp_bytes": peak_tmp_out,
            "tmp_cleanup_ok": True,
            "h_free_gb_after": round(float(rec["h_free_gb_after"]), 3),
            "decoded_files_count": len(decoded_files),
            "decoded_ok_count": len(decoded_ok),
            "decoded_fail_count": len(decoded_fail),
            "formats_decoded": sorted(formats_decoded),
            "modalities_decoded": sorted(modalities_decoded),
            "sampling_rates_hz_decoded": sorted(fs_decoded)[:10],
            "total_duration_sec_decoded": round(tot_dur, 3),
            "worst_qc_status": worst_qc,
            "max_nan_inf_frac": round(max_nan, 6) if max_nan is not None else None,
            "max_clipped_frac": round(max_clip, 6) if max_clip is not None else None,
            "any_int24_min_sentinel": bool(any_int24),
            "total_flatline_channels": int(tot_flat),
            "total_active_channels": int(tot_active),
            "sha256_mismatch_count": int(sha_mismatch),
            "metadata_mismatch_flags": meta_flags,
            "s3_fallback_latest_used": s3_fallback,
            "l4_verified": l4_verified,
            "l4_upgraded_from_v2": l4_upgraded,
            "l4_verified_modalities": l4_mods,
            "l4_timing_delta_sec": round(l4_delta, 6) if l4_delta is not None else None,
            "l4_overlap_sec": round(l4_overlap, 6) if l4_overlap is not None else None,
            "l4_reason": l4_reason,
            "is_brain_heart_l4": is_brain_heart_l4,
            "companions_attempted": int(comp_attempted),
            "companions_ok": int(comp_ok),
            "companion_n_rows_total": int(comp_rows_tot),
            "companion_median_text_len": comp_med_text,
            "text_source_authenticity": manifest_row.get("text_source_authenticity") or cqc.get("text_source_authenticity"),
            "empirical_text_class": (cqc.get("text_authenticity_audit") or {}).get("empirical_text_class") if isinstance(cqc.get("text_authenticity_audit"), dict) else None,
            "text_modality_type": manifest_row.get("text_modality_type") or cqc.get("text_modality_type"),
            "defect_categories": sorted(set(defects)),
            "notes_summary": notes_str[:600],
            "sample_decoded_evidence": sample_ev,
        }
    )


def _normalize_credential_row(
    manifest_row: Dict[str, Any],
    master_row: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    gid = manifest_row["global_id"]
    ds_id = str(manifest_row.get("dataset_id") or gid)
    name = str(manifest_row.get("name") or (master_row or {}).get("name") or ds_id)
    source_track = str(manifest_row.get("source_track") or (master_row or {}).get("source_track") or "")
    repository = str(manifest_row.get("repository") or (master_row or {}).get("repository") or "")
    primary_url = str(manifest_row.get("primary_url") or (master_row or {}).get("primary_url") or "")
    access_tier = str(manifest_row.get("access_tier") or (master_row or {}).get("access_tier") or "credentialed_dua")
    primary_modality = str(manifest_row.get("primary_modality") or (master_row or {}).get("primary_modality") or "")
    modalities_declared = _as_str_list(manifest_row.get("modalities_present") or (master_row or {}).get("modalities_present"))
    is_multimodal_decl = bool(manifest_row.get("is_multimodal", (master_row or {}).get("is_multimodal", len(modalities_declared) >= 2)))
    sync_v2 = str(manifest_row.get("sync_evidence_level") or (master_row or {}).get("sync_evidence_level") or "N/A")
    storage_gb_decl = _safe_float(manifest_row.get("storage_gb_declared", (master_row or {}).get("storage_gb_declared")))
    disposition = str(manifest_row.get("audit_disposition") or f"Not probed: requires {access_tier}")

    return pc.sanitize_for_json(
        {
            "global_id": gid,
            "dataset_id": ds_id,
            "name": name,
            "scope_group": "master_credential_gated_90",
            "manifest_track": "non_open_direct_90",
            "source_track": source_track,
            "repository": repository,
            "portal_adapter": str(manifest_row.get("portal_adapter") or "credential_gated"),
            "primary_url": primary_url,
            "access_tier": access_tier,
            "primary_modality": primary_modality,
            "modalities_present_declared": modalities_declared,
            "is_multimodal_declared": is_multimodal_decl,
            "sync_evidence_level_v2": sync_v2,
            "sync_evidence_level_v3": sync_v2,
            "storage_gb_declared": storage_gb_decl,
            "probed": False,
            "live_status": "NEEDS_CREDENTIAL_NOT_PROBED",
            "verified_utc": "",
            "download_mode": "not_probed_credential_gated",
            "files_attempted": 0,
            "files_downloaded": 0,
            "bytes_downloaded": 0,
            "peak_tmp_bytes": None,
            "tmp_cleanup_ok": None,
            "h_free_gb_after": None,
            "decoded_files_count": 0,
            "decoded_ok_count": 0,
            "decoded_fail_count": 0,
            "formats_decoded": [],
            "modalities_decoded": [],
            "sampling_rates_hz_decoded": [],
            "total_duration_sec_decoded": 0.0,
            "worst_qc_status": None,
            "max_nan_inf_frac": None,
            "max_clipped_frac": None,
            "any_int24_min_sentinel": False,
            "total_flatline_channels": 0,
            "total_active_channels": 0,
            "sha256_mismatch_count": 0,
            "metadata_mismatch_flags": [],
            "s3_fallback_latest_used": False,
            "l4_verified": False,
            "l4_upgraded_from_v2": False,
            "l4_verified_modalities": [],
            "l4_timing_delta_sec": None,
            "l4_overlap_sec": None,
            "l4_reason": "not_probed_credential_gated",
            "is_brain_heart_l4": False,
            "companions_attempted": 0,
            "companions_ok": 0,
            "companion_n_rows_total": 0,
            "companion_median_text_len": None,
            "text_source_authenticity": None,
            "text_modality_type": None,
            "defect_categories": [],
            "notes_summary": disposition[:600],
            "sample_decoded_evidence": [],
        }
    )


# ---------------------------------------------------------------------------
# Summary Computation & Markdown Report Generation
# ---------------------------------------------------------------------------


def _compute_summary(
    unified_rows: List[Dict[str, Any]],
    *,
    master_total_rows: int,
    master_canonical_count: int,
    generated_utc: str,
) -> Dict[str, Any]:
    probed_rows = [r for r in unified_rows if r["probed"]]
    master_open_rows = [r for r in unified_rows if r["scope_group"] == "master_open_direct_728"]
    comp_open_rows = [r for r in unified_rows if r["scope_group"] == "companion_text_open_71"]
    cred_rows = [r for r in unified_rows if r["scope_group"] == "master_credential_gated_90"]

    total_files_att = sum(r["files_attempted"] for r in probed_rows)
    total_files_dl = sum(r["files_downloaded"] for r in probed_rows)
    total_bytes_dl = sum(r["bytes_downloaded"] for r in probed_rows)
    total_dec_files = sum(r["decoded_files_count"] for r in probed_rows)
    total_dec_ok = sum(r["decoded_ok_count"] for r in probed_rows)
    total_dec_fail = sum(r["decoded_fail_count"] for r in probed_rows)

    cleanup_ok_cnt = sum(1 for r in probed_rows if r["tmp_cleanup_ok"] is True)
    cleanup_fail_cnt = sum(1 for r in probed_rows if r["tmp_cleanup_ok"] is not True)

    h_frees = [r["h_free_gb_after"] for r in probed_rows if r["h_free_gb_after"] is not None]
    min_h_free = round(min(h_frees), 3) if h_frees else None
    peaks = [r["peak_tmp_bytes"] for r in probed_rows if r["peak_tmp_bytes"] is not None]
    max_peak_bytes = max(peaks) if peaks else None

    # Breakdowns
    by_scope: Dict[str, Dict[str, Any]] = {}
    for sg in ("master_open_direct_728", "companion_text_open_71", "master_credential_gated_90"):
        sub = [r for r in unified_rows if r["scope_group"] == sg]
        by_scope[sg] = {
            "count": len(sub),
            "bytes_downloaded": sum(r["bytes_downloaded"] for r in sub),
            "by_live_status": dict(sorted(Counter(r["live_status"] for r in sub).items())),
        }

    by_track: Dict[str, Dict[str, Any]] = {}
    for tk in ("track1_physionet", "track2_external", "track3_openneuro", "track4_companions", "non_open_direct_90"):
        sub = [r for r in unified_rows if r["manifest_track"] == tk]
        sub_h = [r["h_free_gb_after"] for r in sub if r["h_free_gb_after"] is not None]
        by_track[tk] = {
            "count": len(sub),
            "files_attempted": sum(r["files_attempted"] for r in sub),
            "files_downloaded": sum(r["files_downloaded"] for r in sub),
            "bytes_downloaded": sum(r["bytes_downloaded"] for r in sub),
            "gb_downloaded": round(sum(r["bytes_downloaded"] for r in sub) / 1e9, 4),
            "gib_downloaded": round(sum(r["bytes_downloaded"] for r in sub) / float(1024 ** 3), 4),
            "decoded_ok_count": sum(r["decoded_ok_count"] for r in sub),
            "decoded_fail_count": sum(r["decoded_fail_count"] for r in sub),
            "l4_verified_count": sum(1 for r in sub if r["l4_verified"]),
            "brain_heart_l4_count": sum(1 for r in sub if r["is_brain_heart_l4"]),
            "min_h_free_gb_after": round(min(sub_h), 3) if sub_h else None,
            "by_live_status": dict(sorted(Counter(r["live_status"] for r in sub).items())),
        }

    by_live_status_all = dict(sorted(Counter(r["live_status"] for r in unified_rows).items()))
    by_live_status_probed = dict(sorted(Counter(r["live_status"] for r in probed_rows).items()))
    by_download_mode = dict(sorted(Counter(r["download_mode"] for r in unified_rows).items()))
    by_access_tier = dict(sorted(Counter(r["access_tier"] for r in unified_rows).items()))

    by_modality: Dict[str, Dict[str, Any]] = {}
    for mod, grp_rows in sorted(
        defaultdict(list, {m: [r for r in probed_rows if r["primary_modality"] == m] for m in {r["primary_modality"] for r in probed_rows}}).items()
    ):
        pass_cnt = sum(1 for r in grp_rows if r["live_status"] in ("PASS_READY", "PASS_WITH_CAVEATS"))
        by_modality[mod or "(unspecified)"] = {
            "count": len(grp_rows),
            "pass_count": pass_cnt,
            "l4_verified_count": sum(1 for r in grp_rows if r["l4_verified"]),
            "bytes_downloaded": sum(r["bytes_downloaded"] for r in grp_rows),
            "by_live_status": dict(sorted(Counter(r["live_status"] for r in grp_rows).items())),
        }

    # L4 Sync summary
    l4_rows = [r for r in probed_rows if r["l4_verified"]]
    l4_bh_rows = [r for r in l4_rows if r["is_brain_heart_l4"]]
    l4_upgraded_rows = [r for r in l4_rows if r["l4_upgraded_from_v2"]]
    l3_declared = [r for r in probed_rows if str(r["sync_evidence_level_v2"]).startswith("L3")]
    l3_upgraded = [r for r in l3_declared if r["l4_verified"]]
    l3_failed = [r for r in l3_declared if not r["l4_verified"]]

    l4_table_entries: List[Dict[str, Any]] = []
    for r in sorted(l4_rows, key=lambda x: (not x["is_brain_heart_l4"], x["manifest_track"], x["global_id"])):
        evs = r.get("sample_decoded_evidence") or []
        ev_ok = next(
            (e for e in evs if e.get("ok") and (_safe_float(e.get("sampling_rate_hz")) or 0.0) > 0),
            next((e for e in evs if e.get("ok")), {}),
        )
        l4_table_entries.append(
            {
                "global_id": r["global_id"],
                "dataset_id": r["dataset_id"],
                "name": r["name"],
                "manifest_track": r["manifest_track"],
                "repository": r["repository"],
                "sync_evidence_level_v2": r["sync_evidence_level_v2"],
                "verified_modalities": r["l4_verified_modalities"],
                "is_brain_heart": r["is_brain_heart_l4"],
                "timing_delta_sec": r["l4_timing_delta_sec"],
                "overlap_sec": r["l4_overlap_sec"],
                "reason": r["l4_reason"],
                "evidence_file": ev_ok.get("path", ""),
                "evidence_channels": ev_ok.get("n_channels"),
                "evidence_fs_hz": ev_ok.get("sampling_rate_hz"),
                "evidence_sha256": ev_ok.get("sha256", ""),
            }
        )

    l4_summary = {
        "l4_verified_total": len(l4_rows),
        "l4_brain_heart_total": len(l4_bh_rows),
        "l4_upgraded_from_v2_total": len(l4_upgraded_rows),
        "l4_by_track": dict(sorted(Counter(r["manifest_track"] for r in l4_rows).items())),
        "l4_by_modality_combo": dict(
            sorted(Counter("+".join(r["l4_verified_modalities"]) for r in l4_rows).items(), key=lambda kv: (-kv[1], kv[0]))
        ),
        "l3_declared_probed_total": len(l3_declared),
        "l3_upgraded_to_l4_count": len(l3_upgraded),
        "l3_not_upgraded_count": len(l3_failed),
        "l3_not_upgraded_reasons": dict(
            sorted(Counter(r["l4_reason"] or r["live_status"] for r in l3_failed).items(), key=lambda kv: (-kv[1], kv[0]))
        ),
        "l4_verified_datasets": l4_table_entries,
    }

    # Physical QC & Defect summary
    worst_qc_counts = dict(sorted(Counter(str(r["worst_qc_status"] or "none_or_tabular") for r in probed_rows).items()))
    defect_counter: Counter[str] = Counter()
    meta_flag_counter: Counter[str] = Counter()
    for r in probed_rows:
        for d in r["defect_categories"]:
            defect_counter[d] += 1
        for mf in r["metadata_mismatch_flags"]:
            meta_flag_counter[mf] += 1

    defects_summary = {
        "by_worst_qc_status": worst_qc_counts,
        "by_defect_category": dict(sorted(defect_counter.items(), key=lambda kv: (-kv[1], kv[0]))),
        "metadata_mismatch_dataset_count": sum(1 for r in probed_rows if r["metadata_mismatch_flags"]),
        "metadata_mismatch_by_type": dict(sorted(meta_flag_counter.items(), key=lambda kv: (-kv[1], kv[0]))),
        "s3_fallback_latest_used_count": sum(1 for r in probed_rows if r["s3_fallback_latest_used"]),
        "corrupt_or_unreadable_ids": [r["global_id"] for r in probed_rows if r["live_status"] == "FAIL_CORRUPT_OR_UNREADABLE"],
        "blocked_net_or_portal_ids": [r["global_id"] for r in probed_rows if r["live_status"] == "BLOCKED_NET_OR_PORTAL"],
        "empty_no_waveform_ids": [r["global_id"] for r in probed_rows if r["live_status"] == "EMPTY_OR_NO_WAVEFORM"],
        "skipped_conflict_ids": [r["global_id"] for r in probed_rows if r["live_status"] == "SKIPPED_LICENSE_OR_README_CONFLICT"],
        "int24_sentinel_ids": [r["global_id"] for r in probed_rows if r["any_int24_min_sentinel"]],
        "sha256_mismatch_ids": [r["global_id"] for r in probed_rows if r["sha256_mismatch_count"] > 0],
        "metadata_mismatch_ids": [r["global_id"] for r in probed_rows if r["metadata_mismatch_flags"]],
    }

    # Track 4 Companions summary
    comp_summary = {
        "total_rows": len(comp_open_rows),
        "by_source_catalog": dict(sorted(Counter(r["source_track"] for r in comp_open_rows).items())),
        "by_portal_adapter": dict(sorted(Counter(r["portal_adapter"] for r in comp_open_rows).items())),
        "by_live_status": dict(sorted(Counter(r["live_status"] for r in comp_open_rows).items())),
        "by_text_source_authenticity": dict(
            sorted(Counter(str(r["text_source_authenticity"] or "unspecified") for r in comp_open_rows).items())
        ),
        "by_empirical_text_class": dict(
            sorted(Counter(str(r.get("empirical_text_class") or "unspecified") for r in comp_open_rows).items())
        ),
        "total_bytes_downloaded": sum(r["bytes_downloaded"] for r in comp_open_rows),
        "total_rows_parsed": sum(r["companion_n_rows_total"] for r in comp_open_rows),
    }

    # Non-open-direct 90 summary
    cred_summary = {
        "total_rows": len(cred_rows),
        "by_access_tier": dict(sorted(Counter(r["access_tier"] for r in cred_rows).items())),
        "by_repository": dict(
            sorted(Counter(r["repository"] for r in cred_rows).items(), key=lambda kv: (-kv[1], kv[0]))
        ),
        "by_primary_modality": dict(
            sorted(Counter(r["primary_modality"] for r in cred_rows).items(), key=lambda kv: (-kv[1], kv[0]))
        ),
    }

    return pc.sanitize_for_json(
        {
            "schema_version": "3.0",
            "generated_utc": generated_utc,
            "inputs_verified": True,
            "totals": {
                "total_rows": len(unified_rows),
                "master_total_rows": master_total_rows,
                "master_canonical_primary_total": master_canonical_count,
                "master_open_direct_total": len(master_open_rows),
                "companion_text_open_total": len(comp_open_rows),
                "probed_total": len(probed_rows),
                "credential_gated_not_probed_total": len(cred_rows),
                "total_files_attempted": int(total_files_att),
                "total_files_downloaded": int(total_files_dl),
                "total_bytes_downloaded": int(total_bytes_dl),
                "total_gb_downloaded": round(total_bytes_dl / 1e9, 4),
                "total_gib_downloaded": round(total_bytes_dl / float(1024 ** 3), 4),
                "total_decoded_files": int(total_dec_files),
                "total_decoded_ok": int(total_dec_ok),
                "total_decoded_fail": int(total_dec_fail),
                "tmp_cleanup_ok_count": int(cleanup_ok_cnt),
                "tmp_cleanup_fail_count": int(cleanup_fail_cnt),
                "min_h_free_gb_after": min_h_free,
                "max_peak_tmp_bytes": max_peak_bytes,
            },
            "by_scope_group": by_scope,
            "by_manifest_track": by_track,
            "by_live_status_all": by_live_status_all,
            "by_live_status_probed": by_live_status_probed,
            "by_download_mode": by_download_mode,
            "by_access_tier": by_access_tier,
            "by_primary_modality": by_modality,
            "l4_sync_summary": l4_summary,
            "signal_qc_and_defects_summary": defects_summary,
            "companions_track4_summary": comp_summary,
            "credential_gated_90_summary": cred_summary,
        }
    )


def _md_esc(val: Any, max_len: int = 120) -> str:
    s = str(val if val is not None else "").replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip()
    if len(s) > max_len:
        return s[: max_len - 1] + "…"
    return s


def _render_markdown_report(
    unified_rows: List[Dict[str, Any]],
    summary: Dict[str, Any],
) -> str:
    t = summary["totals"]
    probed = [r for r in unified_rows if r["probed"]]
    st_p = summary["by_live_status_probed"]
    l4s = summary["l4_sync_summary"]
    defs = summary["signal_qc_and_defects_summary"]
    comp = summary["companions_track4_summary"]
    cred = summary["credential_gated_90_summary"]

    pass_ready = st_p.get("PASS_READY", 0)
    pass_cav = st_p.get("PASS_WITH_CAVEATS", 0)
    pass_total = pass_ready + pass_cav
    fail_corr = st_p.get("FAIL_CORRUPT_OR_UNREADABLE", 0)
    blocked = st_p.get("BLOCKED_NET_OR_PORTAL", 0)
    empty_nw = st_p.get("EMPTY_OR_NO_WAVEFORM", 0)
    skipped = st_p.get("SKIPPED_LICENSE_OR_README_CONFLICT", 0)

    lines: List[str] = []
    lines.append("# MultiBioSignal 全量公开数据集实操下载与波形解码体检报告（v3.0）")
    lines.append("")
    lines.append(f"> 生成时间（UTC）：`{summary['generated_utc']}` | 校验守恒：主库 `{t['master_open_direct_total']}` 开放直下 + `{t['credential_gated_not_probed_total']}` 凭据门控 = `{t['master_canonical_primary_total']}` 主库规范集；叠加 `{t['companion_text_open_total']}` 伴随临床/文本 QA 开放集 = 实操体检 **`{t['probed_total']}`** 项、总表 **`{t['total_rows']}`** 行。")
    lines.append("")

    # Machine-verifiable anchor block (also human-readable executive takeaway)
    lines.append("## 0. 核心结论与实测总指标（喜忧并报）")
    lines.append("")
    lines.append("| 核心指标 | 实测数值 |")
    lines.append("|---|---|")
    lines.append(f"| 汇总总行数（`live_download_audit`） | `{t['total_rows']}` |")
    lines.append(f"| 实际执行联网下载与解码体检总数（`probed`） | `{t['probed_total']}` |")
    lines.append(f"| 需凭据/申请未实拉边界数（`NEEDS_CREDENTIAL_NOT_PROBED`） | `{t['credential_gated_not_probed_total']}` |")
    lines.append(f"| 实测可用合计（`PASS_READY` + `PASS_WITH_CAVEATS`） | `{pass_total}`（`PASS_READY={pass_ready}`，`PASS_WITH_CAVEATS={pass_cav}`） |")
    lines.append(f"| 损坏或不可读（`FAIL_CORRUPT_OR_UNREADABLE`） | `{fail_corr}` |")
    lines.append(f"| 门户或网络阻断（`BLOCKED_NET_OR_PORTAL`） | `{blocked}` |")
    lines.append(f"| 空库或无可用波形（`EMPTY_OR_NO_WAVEFORM`） | `{empty_nw}` |")
    lines.append(f"| 遵守 README/许可冲突跳过载荷（`SKIPPED_LICENSE_OR_README_CONFLICT`） | `{skipped}` |")
    lines.append(f"| 波形实测认证同步（`L4_waveform_verified_sync`） | `{l4s['l4_verified_total']}`（其中脑–心实测 L4：`{l4s['l4_brain_heart_total']}`） |")
    lines.append(f"| 真实累计下载文件数 / 尝试文件数 | `{t['total_files_downloaded']}` / `{t['total_files_attempted']}` |")
    lines.append(f"| 真实累计下载字节 / 体量 | `{t['total_bytes_downloaded']}` B（`{t['total_gb_downloaded']:.4f} GB` / `{t['total_gib_downloaded']:.4f} GiB`） |")
    lines.append(f"| H 盘临时目录清理回执（`tmp_cleanup_ok` / 失败） | `{t['tmp_cleanup_ok_count']}` / `{t['tmp_cleanup_fail_count']}` |")
    lines.append(f"| 实操全程 H 盘最低剩余空间（`min_h_free_gb_after`） | `{t['min_h_free_gb_after']}` GB |")
    lines.append("")

    # Section 1
    lines.append("## 一、799 项实操总览、真实下载量与 H 盘安全清理回执")
    lines.append("")
    lines.append("### 1.1 分赛道实操汇总")
    lines.append("")
    lines.append("| 赛道（`manifest_track`） | 数量 | 实下文件 | 实下体量 (GB / GiB) | 解码成功/失败 | L4 认证（脑–心） | H 盘最低余量 (GB) | 状态分布 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for tk, info in summary["by_manifest_track"].items():
        st_str = ", ".join(f"{k}:{v}" for k, v in info["by_live_status"].items())
        lines.append(
            f"| `{tk}` | `{info['count']}` | `{info['files_downloaded']}` | `{info['gb_downloaded']:.4f}` / `{info['gib_downloaded']:.4f}` | "
            f"`{info['decoded_ok_count']}` / `{info['decoded_fail_count']}` | `{info['l4_verified_count']}` (`{info['brain_heart_l4_count']}`) | "
            f"`{info['min_h_free_gb_after']}` | {_md_esc(st_str, 160)} |"
        )
    lines.append("")

    lines.append("### 1.2 下载模式与 H 盘清理护栏核验")
    lines.append("")
    lines.append("| 下载模式（`download_mode`） | 数量 |")
    lines.append("|---|---:|")
    for dm, cnt in summary["by_download_mode"].items():
        lines.append(f"| `{dm}` | `{cnt}` |")
    lines.append("")
    peak_mb = f"{t['max_peak_tmp_bytes'] / (1024**2):.2f} MiB" if t["max_peak_tmp_bytes"] is not None else "N/A"
    lines.append(
        f"- **零残留清理**：全部 `{t['probed_total']}` 条实操回执均确认 `tmp_cleanup_ok == True`（失败数 `{t['tmp_cleanup_fail_count']}`），"
        f"单数据集观测峰值临时占用 `{peak_mb}`，全程 H 盘最低剩余空间 `{t['min_h_free_gb_after']} GB`（严格高于 30 GB 硬护栏）。"
    )
    lines.append("")

    # Section 2
    lines.append("## 二、实测状态分层清单（可用 vs 带瑕疵 vs 损坏 vs 门户阻断 vs 空/跳过）")
    lines.append("")
    lines.append("### 2.1 按主模态统计可用率")
    lines.append("")
    lines.append("| 主模态（`primary_modality`） | 实操总数 | 可用数（READY+CAVEATS） | L4 实测数 | 实下字节 | 状态分布 |")
    lines.append("|---|---:|---:|---:|---:|---|")
    for mod, info in summary["by_primary_modality"].items():
        st_str = ", ".join(f"{k}:{v}" for k, v in info["by_live_status"].items())
        lines.append(
            f"| `{mod}` | `{info['count']}` | `{info['pass_count']}` | `{info['l4_verified_count']}` | `{info['bytes_downloaded']}` | {_md_esc(st_str, 140)} |"
        )
    lines.append("")

    for heading, st_code in (
        ("2.2 损坏或不可读数据集（`FAIL_CORRUPT_OR_UNREADABLE`）", "FAIL_CORRUPT_OR_UNREADABLE"),
        ("2.3 门户或网络阻断数据集（`BLOCKED_NET_OR_PORTAL`）", "BLOCKED_NET_OR_PORTAL"),
        ("2.4 空库或无可用波形数据集（`EMPTY_OR_NO_WAVEFORM`）", "EMPTY_OR_NO_WAVEFORM"),
        ("2.5 遵守 README / 许可冲突未下载荷（`SKIPPED_LICENSE_OR_README_CONFLICT`）", "SKIPPED_LICENSE_OR_README_CONFLICT"),
    ):
        sub = [r for r in probed if r["live_status"] == st_code]
        lines.append(f"### {heading}（共 `{len(sub)}` 项）")
        lines.append("")
        if not sub:
            lines.append("本类别实测 `0` 项。")
            lines.append("")
        else:
            lines.append("| `global_id` | 赛道 | 仓库 | 下载模式 | 实下文件/字节 | 实测原因与备注 |")
            lines.append("|---|---|---|---|---:|---|")
            for r in sorted(sub, key=lambda x: (x["manifest_track"], x["global_id"])):
                lines.append(
                    f"| `{r['global_id']}` | `{r['manifest_track']}` | {_md_esc(r['repository'], 40)} | `{r['download_mode']}` | "
                    f"`{r['files_downloaded']}` / `{r['bytes_downloaded']}` | {_md_esc(r['notes_summary'], 140)} |"
                )
            lines.append("")

    # Section 3: L4 Waveform Verified Sync
    lines.append("## 三、真正通过波形实测升级为 `L4_waveform_verified_sync` 的权威清单")
    lines.append("")
    lines.append(
        f"- **L4 总计**：`{l4s['l4_verified_total']}` 套公开数据集在真实二进制解码后，满足 ≥2 种独立生理模态活跃（非平线、非全零、NaN/削顶 <50%、RMS > 0）且通过同容器或 BIDS 相对时间窗重叠检验（由 v2.0 升级总数：`{l4s['l4_upgraded_from_v2_total']}`）。"
    )
    lines.append(
        f"- **脑–心（Brain–Heart）L4 权威集**：共 **`{l4s['l4_brain_heart_total']}`** 套（同时含实测活跃脑信号 `EEG/MEG/FNIRS` 与心血管信号 `ECG/PPG/ABP_BP`）。"
    )
    lines.append(
        f"- **L3 声明升格检验**：实操覆盖 v2.0 `L3` 声明集 `{l4s['l3_declared_probed_total']}` 套，其中 **`{l4s['l3_upgraded_to_l4_count']}`** 套成功实测升格为 `L4_waveform_verified_sync`，"
        f"**`{l4s['l3_not_upgraded_count']}`** 套未通过 L4 严格波形检验。"
    )
    lines.append("")

    bh_entries = [e for e in l4s["l4_verified_datasets"] if e["is_brain_heart"]]
    lines.append(f"### 3.1 脑–心同步实测 `L4_waveform_verified_sync` 权威清单（`{len(bh_entries)}` 套）")
    lines.append("")
    if not bh_entries:
        lines.append("本次实测无脑–心 L4 通过项。")
        lines.append("")
    else:
        lines.append("| `global_id` | 数据集名称 | 赛道 | 原等级 | 实测同步模态 | 采样率 (Hz) | 通道 | 时长差/重叠 (s) | 实测代表文件 | SHA-256（前 16 位） |")
        lines.append("|---|---|---|---|---|---:|---:|---:|---|---|")
        for e in bh_entries:
            sha16 = (e["evidence_sha256"] or "")[:16]
            lines.append(
                f"| `{e['global_id']}` | {_md_esc(e['name'], 48)} | `{e['manifest_track']}` | `{e['sync_evidence_level_v2']}` | "
                f"`{','.join(e['verified_modalities'])}` | `{e['evidence_fs_hz']}` | `{e['evidence_channels']}` | "
                f"`{e['timing_delta_sec']}` / `{e['overlap_sec']}` | {_md_esc(e['evidence_file'], 45)} | `{sha16}` |"
            )
        lines.append("")

    lines.append(f"### 3.2 全部 `L4_waveform_verified_sync` 多模态清单（`{len(l4s['l4_verified_datasets'])}` 套）")
    lines.append("")
    if not l4s["l4_verified_datasets"]:
        lines.append("本次实测无 L4 通过项。")
        lines.append("")
    else:
        lines.append("| `global_id` | 赛道 | 原等级 | 实测活跃同步模态 | 脑–心 | 时长差/重叠 (s) | 检验路径 | 实测文件 | SHA-256（前 12 位） |")
        lines.append("|---|---|---|---|---|---:|---|---|---|")
        for e in l4s["l4_verified_datasets"]:
            sha12 = (e["evidence_sha256"] or "")[:12]
            lines.append(
                f"| `{e['global_id']}` | `{e['manifest_track']}` | `{e['sync_evidence_level_v2']}` | "
                f"`{','.join(e['verified_modalities'])}` | `{'YES' if e['is_brain_heart'] else 'no'}` | "
                f"`{e['timing_delta_sec']}` / `{e['overlap_sec']}` | `{_md_esc(e['reason'], 40)}` | "
                f"{_md_esc(e['evidence_file'], 45)} | `{sha12}` |"
            )
        lines.append("")

    lines.append("### 3.3 已声明 `L3` 但未通过 `L4` 波形实测的原因分布")
    lines.append("")
    if not l4s["l3_not_upgraded_reasons"]:
        lines.append("所有实操覆盖的 `L3` 数据集均已通过 L4 检验（0 项未过）。")
        lines.append("")
    else:
        lines.append("| 未过 L4 原因 | 数据集数 |")
        lines.append("|---|---:|")
        for rsn, cnt in l4s["l3_not_upgraded_reasons"].items():
            lines.append(f"| `{_md_esc(rsn, 100)}` | `{cnt}` |")
        lines.append("")

    # Section 4: Physical QC & Defect Minefield Table
    lines.append("## 四、物理质检与元数据排雷表（真坏文件 / 平线 / 削顶 / `INT24_MIN` / 元数据打架）")
    lines.append("")
    lines.append("### 4.1 质检等级与缺陷分类统计")
    lines.append("")
    lines.append("| 缺陷类别（`defect_category`） | 命中数据集数 |")
    lines.append("|---|---:|")
    if not defs["by_defect_category"]:
        lines.append("| `(无缺陷命中)` | `0` |")
    else:
        for dk, cnt in defs["by_defect_category"].items():
            lines.append(f"| `{dk}` | `{cnt}` |")
    lines.append("")
    lines.append(
        f"- **元数据与二进制头冲突数据集数**：`{defs['metadata_mismatch_dataset_count']}`（分项：`{json.dumps(defs['metadata_mismatch_by_type'], ensure_ascii=False)}`）；"
        f"**OpenNeuro S3 latest 回退使用数**：`{defs['s3_fallback_latest_used_count']}`；"
        f"**`INT24_MIN` 哨兵削顶命中数**：`{len(defs['int24_sentinel_ids'])}`；"
        f"**SHA-256 校验失配数**：`{len(defs['sha256_mismatch_ids'])}`。"
    )
    lines.append("")

    flagged = [r for r in probed if r["defect_categories"]]
    lines.append(f"### 4.2 重点排雷明细（共 `{len(flagged)}` 项，展示全部或前 120 项）")
    lines.append("")
    if not flagged:
        lines.append("无缺陷项。")
        lines.append("")
    else:
        lines.append("| `global_id` | 赛道 | `live_status` | `worst_qc` | 缺陷标签 | 元数据冲突 | 最大 NaN / 削顶 / 平线通道 |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in sorted(flagged, key=lambda x: (x["live_status"], x["manifest_track"], x["global_id"]))[:120]:
            lines.append(
                f"| `{r['global_id']}` | `{r['manifest_track']}` | `{r['live_status']}` | `{r['worst_qc_status']}` | "
                f"`{','.join(r['defect_categories'])}` | `{','.join(r['metadata_mismatch_flags'])}` | "
                f"`{r['max_nan_inf_frac']}` / `{r['max_clipped_frac']}` / `{r['total_flatline_channels']}` |"
            )
        lines.append("")

    # Section 5: Track 4 Companions & Text QA
    lines.append("## 五、71 套开放文本/QA 与伴随临床 EHR 实开检验结果（Track 4）")
    lines.append("")
    lines.append(
        f"- **实开总数**：`{comp['total_rows']}` 项（目录来源：`{json.dumps(comp['by_source_catalog'], ensure_ascii=False)}`），"
        f"实下总字节 `{comp['total_bytes_downloaded']}` B，实解析总行数 `{comp['total_rows_parsed']}`。"
    )
    lines.append(
        f"- **文本真实性分布（声明 `text_source_authenticity`）**：`{json.dumps(comp['by_text_source_authenticity'], ensure_ascii=False)}`；"
        f"**实测文本分类（`empirical_text_class`）**：`{json.dumps(comp.get('by_empirical_text_class', {}), ensure_ascii=False)}`；"
        f"**状态分布**：`{json.dumps(comp['by_live_status'], ensure_ascii=False)}`。"
    )
    row_by_gid = {r["global_id"]: r for r in unified_rows}
    if "emg:osf_myoverse_emg2speech" in row_by_gid and "signal-text-qa:emg-text:emg2speech-myoverse" in row_by_gid:
        t2_osf = row_by_gid["emg:osf_myoverse_emg2speech"]
        t4_osf = row_by_gid["signal-text-qa:emg-text:emg2speech-myoverse"]
        lines.append(
            f"- **跨赛道交叉说明（OSF 节点 `65vbx` / `myoverse_emg2speech`）**：Track 4（`{t4_osf['global_id']}`）仅检索默认 `osfstorage` 存储提供方，"
            f"实测返回 0 公开文件而诚实记为 `{t4_osf['live_status']}`；同一 OSF 节点 `65vbx` 在 Track 2（`{t2_osf['global_id']}`）遍历其它 OSF 存储提供方后实发现真实文件"
            f"并完成下载解码（`{t2_osf['live_status']}`，实下 `{t2_osf['files_downloaded']}` 文件 / `{t2_osf['bytes_downloaded']}` B），"
            f"说明该节点并非彻底空库，而是数据托管于非 `osfstorage` 的外部 OSF 存储提供方。"
        )
    lines.append("")
    t4_rows = [r for r in probed if r["manifest_track"] == "track4_companions"]
    lines.append("| `global_id` | 目录 | 适配器 | `live_status` | 实下字节 | 实解析行数 | 文本中位长度 | 真实性标注 | 备注 |")
    lines.append("|---|---|---|---|---:|---:|---:|---|---|")
    for r in sorted(t4_rows, key=lambda x: (x["source_track"], x["global_id"])):
        lines.append(
            f"| `{r['global_id']}` | `{r['source_track']}` | `{r['portal_adapter']}` | `{r['live_status']}` | "
            f"`{r['bytes_downloaded']}` | `{r['companion_n_rows_total']}` | `{r['companion_median_text_len']}` | "
            f"`{_md_esc(r['text_source_authenticity'], 32)}` | {_md_esc(r['notes_summary'], 80)} |"
        )
    lines.append("")

    # Section 6: 90 Credential-Gated Datasets
    lines.append("## 六、90 套需凭据/注册/申请数据集的诚实边界说明（`NEEDS_CREDENTIAL_NOT_PROBED`）")
    lines.append("")
    lines.append(
        f"- 本次实操严守伦理与访问控制底线，**绝不绕过任何凭据墙、DUA、注册登录或人机验证**；以下 **`{cred['total_rows']}`** 套规范主库数据集在总表中明确标为 `NEEDS_CREDENTIAL_NOT_PROBED`（`probed=false`），与 `{t['master_open_direct_total']}` 套开放直下主库合计严格守恒 **`{t['master_canonical_primary_total']}`** 套规范主库。"
    )
    lines.append("")
    lines.append("| 权限分级（`access_tier`） | 数量 |")
    lines.append("|---|---:|")
    for at, cnt in cred["by_access_tier"].items():
        lines.append(f"| `{at}` | `{cnt}` |")
    lines.append("")
    lines.append("| 所属仓库（Top 15） | 数量 |")
    lines.append("|---|---:|")
    for repo, cnt in list(cred["by_repository"].items())[:15]:
        lines.append(f"| {_md_esc(repo, 60)} | `{cnt}` |")
    lines.append("")

    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Flat Serialization (TSV / Parquet)
# ---------------------------------------------------------------------------


def _flatten_row_for_table(r: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for col in FLAT_COLUMNS:
        v = r.get(col)
        if isinstance(v, list):
            out[col] = "|".join(str(x) for x in v)
        else:
            out[col] = v
    return out


def _write_tsv(path: Path, flat_rows: List[Dict[str, Any]]) -> None:
    buf = []
    # Use csv.DictWriter into StringIO with lineterminator='\n' then strict UTF-8 no-BOM write
    import io

    sio = io.StringIO()
    writer = csv.DictWriter(
        sio,
        fieldnames=FLAT_COLUMNS,
        delimiter="\t",
        lineterminator="\n",
        quoting=csv.QUOTE_MINIMAL,
    )
    writer.writeheader()
    for row in flat_rows:
        serialized = {}
        for col in FLAT_COLUMNS:
            v = row.get(col)
            if v is None:
                serialized[col] = ""
            elif isinstance(v, bool):
                serialized[col] = "true" if v else "false"
            else:
                serialized[col] = str(v).replace("\t", " ").replace("\r", " ").replace("\n", " ")
        writer.writerow(serialized)
    _write_text_utf8_nobom(path, sio.getvalue())


def _write_parquet(path: Path, flat_rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(flat_rows, columns=FLAT_COLUMNS)
    # Enforce deterministic nullable Arrow-friendly column dtypes
    for col in ("storage_gb_declared", "h_free_gb_after", "total_duration_sec_decoded", "max_nan_inf_frac", "max_clipped_frac", "l4_timing_delta_sec", "l4_overlap_sec", "companion_median_text_len"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    for col in ("files_attempted", "files_downloaded", "bytes_downloaded", "decoded_files_count", "decoded_ok_count", "decoded_fail_count", "total_flatline_channels", "total_active_channels", "sha256_mismatch_count", "companions_attempted", "companions_ok", "companion_n_rows_total"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype("int64")
    df["peak_tmp_bytes"] = pd.array(df["peak_tmp_bytes"], dtype="Int64")
    for col in ("is_multimodal_declared", "probed", "any_int24_min_sentinel", "s3_fallback_latest_used", "l4_verified", "l4_upgraded_from_v2", "is_brain_heart_l4"):
        df[col] = df[col].astype("bool")
    df["tmp_cleanup_ok"] = pd.array(df["tmp_cleanup_ok"], dtype="boolean")
    table = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(table, str(path))


# ---------------------------------------------------------------------------
# Main Synthesis Pipeline
# ---------------------------------------------------------------------------


def synthesize_live_audit(
    *,
    manifests_dir: Union[str, Path] = DEFAULT_MANIFESTS_DIR,
    receipts_dir: Union[str, Path] = DEFAULT_RECEIPTS_DIR,
    master_jsonl: Union[str, Path] = DEFAULT_MASTER_JSONL,
    out_dir: Union[str, Path] = DEFAULT_OUT_DIR,
) -> Dict[str, Any]:
    """Validate all manifests + live receipts + master conservation and emit all 5 audit artifacts."""
    m_dir = Path(manifests_dir)
    r_dir = Path(receipts_dir)
    master_path = Path(master_jsonl)
    o_dir = Path(out_dir)

    # 1. Read master catalog (strict UTF-8 no-BOM)
    master_rows = _read_jsonl_strict(master_path, unique_key="global_id")
    master_by_gid = {r["global_id"]: r for r in master_rows}
    canonical_rows = [r for r in master_rows if r.get("dedup_role") == "canonical_primary"]
    canonical_ids = {r["global_id"] for r in canonical_rows}
    canonical_open_ids = {r["global_id"] for r in canonical_rows if r.get("access_tier") == "open_direct"}
    canonical_cred_ids = {r["global_id"] for r in canonical_rows if r.get("access_tier") != "open_direct"}

    # 2. Load 5 manifests and enforce disjointness + master conservation
    manifest_maps: Dict[str, Dict[str, Dict[str, Any]]] = {}
    all_seen_manifest_ids: Set[str] = set()
    for track_name, fname, _scope in PROBED_TRACKS:
        m_rows = _read_jsonl_strict(m_dir / fname, unique_key="global_id")
        m_map = {r["global_id"]: r for r in m_rows}
        overlap = all_seen_manifest_ids & set(m_map.keys())
        if overlap:
            raise AuditIntegrityError(
                "CROSS_TRACK_DUPLICATE_MANIFEST_ID",
                f"Manifest {fname} overlaps with earlier manifests: {sorted(overlap)[:10]}",
                details=sorted(overlap),
            )
        all_seen_manifest_ids |= set(m_map.keys())
        manifest_maps[track_name] = m_map

    cred_m_rows = _read_jsonl_strict(m_dir / "non_open_direct_90.jsonl", unique_key="global_id")
    cred_map = {r["global_id"]: r for r in cred_m_rows}
    overlap_cred = all_seen_manifest_ids & set(cred_map.keys())
    if overlap_cred:
        raise AuditIntegrityError(
            "CROSS_TRACK_DUPLICATE_MANIFEST_ID",
            f"non_open_direct_90.jsonl overlaps probed manifests: {sorted(overlap_cred)[:10]}",
            details=sorted(overlap_cred),
        )

    master_open_union = (
        set(manifest_maps["track1_physionet"].keys())
        | set(manifest_maps["track2_external"].keys())
        | set(manifest_maps["track3_openneuro"].keys())
    )
    if master_open_union != canonical_open_ids:
        missing = sorted(canonical_open_ids - master_open_union)
        extra = sorted(master_open_union - canonical_open_ids)
        raise AuditIntegrityError(
            "MASTER_CONSERVATION_MISMATCH",
            f"Track1+2+3 open_direct union ({len(master_open_union)}) != master open_direct canonical ({len(canonical_open_ids)}); missing={missing[:5]}, extra={extra[:5]}",
            details=missing + extra,
        )
    if set(cred_map.keys()) != canonical_cred_ids:
        missing = sorted(canonical_cred_ids - set(cred_map.keys()))
        extra = sorted(set(cred_map.keys()) - canonical_cred_ids)
        raise AuditIntegrityError(
            "MASTER_CONSERVATION_MISMATCH",
            f"non_open_direct_90 ({len(cred_map)}) != master non-open_direct canonical ({len(canonical_cred_ids)}); missing={missing[:5]}, extra={extra[:5]}",
            details=missing + extra,
        )
    if (master_open_union | set(cred_map.keys())) != canonical_ids:
        raise AuditIntegrityError("MASTER_CONSERVATION_MISMATCH", "Probed open + credential != canonical_primary")

    # 3. Load 4 receipt JSONLs, verify 100% coverage, zero duplicates, schema, cleanup & anti-fake gates
    unified_rows: List[Dict[str, Any]] = []
    global_receipt_ids: Set[str] = set()
    for track_name, fname, scope_group in PROBED_TRACKS:
        m_map = manifest_maps[track_name]
        r_rows = _read_jsonl_strict(r_dir / fname, unique_key="global_id")
        r_map = {r["global_id"]: r for r in r_rows}

        m_ids = set(m_map.keys())
        r_ids = set(r_map.keys())
        missing_ids = sorted(m_ids - r_ids)
        if missing_ids:
            raise AuditIntegrityError(
                "MISSING_RECEIPT_IDS",
                f"{fname} missing {len(missing_ids)}/{len(m_ids)} manifest IDs: {missing_ids[:10]}",
                details=missing_ids,
            )
        extra_ids = sorted(r_ids - m_ids)
        if extra_ids:
            raise AuditIntegrityError(
                "UNKNOWN_RECEIPT_IDS",
                f"{fname} contains {len(extra_ids)} unknown IDs not in manifest: {extra_ids[:10]}",
                details=extra_ids,
            )
        cross_dup = global_receipt_ids & r_ids
        if cross_dup:
            raise AuditIntegrityError(
                "DUPLICATE_GLOBAL_ID",
                f"{fname} duplicates global_id across tracks: {sorted(cross_dup)[:10]}",
                details=sorted(cross_dup),
            )
        global_receipt_ids |= r_ids

        for gid in sorted(m_ids):
            rec = r_map[gid]
            _validate_receipt_integrity(rec, manifest_track=track_name)
            unified_rows.append(
                _normalize_probed_row(
                    m_map[gid],
                    rec,
                    manifest_track=track_name,
                    scope_group=scope_group,
                    master_row=master_by_gid.get(gid),
                )
            )

    # 4. Append 90 credential-gated rows
    for gid in sorted(cred_map.keys()):
        unified_rows.append(_normalize_credential_row(cred_map[gid], master_by_gid.get(gid)))

    # 5. Compute summary & generate outputs (strict UTF-8 no-BOM)
    gen_utc = pc.utc_now_iso()
    summary = _compute_summary(
        unified_rows,
        master_total_rows=len(master_rows),
        master_canonical_count=len(canonical_rows),
        generated_utc=gen_utc,
    )
    flat_rows = [_flatten_row_for_table(r) for r in unified_rows]

    jsonl_out = o_dir / AUDIT_JSONL_NAME
    tsv_out = o_dir / AUDIT_TSV_NAME
    pq_out = o_dir / AUDIT_PARQUET_NAME
    sum_out = o_dir / SUMMARY_JSON_NAME
    md_out = o_dir / REPORT_FILENAME

    jsonl_text = "\n".join(json.dumps(r, ensure_ascii=False, allow_nan=False) for r in unified_rows) + "\n"
    _write_text_utf8_nobom(jsonl_out, jsonl_text)
    _write_tsv(tsv_out, flat_rows)
    _write_parquet(pq_out, flat_rows)
    _write_text_utf8_nobom(sum_out, json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    _write_text_utf8_nobom(md_out, _render_markdown_report(unified_rows, summary))

    # 6. Immediate self-audit of written artifacts (zero drift / zero BOM)
    verify_outputs(o_dir)
    return summary


# ---------------------------------------------------------------------------
# Cross-Artifact Consistency & Anti-Tamper Verifier
# ---------------------------------------------------------------------------


def verify_outputs(out_dir: Union[str, Path] = DEFAULT_OUT_DIR) -> Dict[str, Any]:
    """Independently cross-check JSONL == TSV == Parquet == Summary JSON == Markdown + zero BOM."""
    o_dir = Path(out_dir)
    jsonl_p = o_dir / AUDIT_JSONL_NAME
    tsv_p = o_dir / AUDIT_TSV_NAME
    pq_p = o_dir / AUDIT_PARQUET_NAME
    sum_p = o_dir / SUMMARY_JSON_NAME
    md_p = o_dir / REPORT_FILENAME

    # 1. Check all files exist and text files have zero UTF-8 BOM
    for p in (jsonl_p, tsv_p, sum_p, md_p):
        _assert_no_bom(p)
    if not pq_p.exists():
        raise AuditIntegrityError("MISSING_FILE", f"Missing Parquet output: {pq_p}")

    # 2. Load JSONL (canonical reference)
    j_rows = _read_jsonl_strict(jsonl_p, unique_key="global_id")
    j_by_id = {r["global_id"]: r for r in j_rows}

    # 3. Load TSV and compare exact row count + key fields row-by-row
    with tsv_p.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if list(reader.fieldnames or []) != FLAT_COLUMNS:
            raise AuditIntegrityError(
                "TSV_SCHEMA_MISMATCH",
                f"TSV columns mismatch expected FLAT_COLUMNS",
            )
        t_rows = list(reader)

    if len(t_rows) != len(j_rows):
        raise AuditIntegrityError(
            "CROSS_FORMAT_ROW_COUNT_MISMATCH",
            f"TSV rows ({len(t_rows)}) != JSONL rows ({len(j_rows)})",
        )
    for tr in t_rows:
        gid = tr["global_id"]
        if gid not in j_by_id:
            raise AuditIntegrityError("TSV_TAMPER_DETECTED", f"TSV unknown global_id={gid!r}")
        jr = j_by_id[gid]
        if tr["live_status"] != str(jr["live_status"]):
            raise AuditIntegrityError(
                "TSV_TAMPER_DETECTED",
                f"TSV live_status mismatch for {gid}: {tr['live_status']!r} != {jr['live_status']!r}",
            )
        if tr["scope_group"] != str(jr["scope_group"]):
            raise AuditIntegrityError("TSV_TAMPER_DETECTED", f"TSV scope_group mismatch for {gid}")
        if int(tr["bytes_downloaded"]) != int(jr["bytes_downloaded"]):
            raise AuditIntegrityError(
                "TSV_TAMPER_DETECTED",
                f"TSV bytes_downloaded mismatch for {gid}: {tr['bytes_downloaded']} != {jr['bytes_downloaded']}",
            )
        if (tr["l4_verified"] == "true") != bool(jr["l4_verified"]):
            raise AuditIntegrityError("TSV_TAMPER_DETECTED", f"TSV l4_verified mismatch for {gid}")
        if tr["sync_evidence_level_v3"] != str(jr["sync_evidence_level_v3"]):
            raise AuditIntegrityError("TSV_TAMPER_DETECTED", f"TSV sync_evidence_level_v3 mismatch for {gid}")

    # 4. Load Parquet and compare exact row count + key fields row-by-row
    pq_df = pq.read_table(str(pq_p)).to_pandas()
    if len(pq_df) != len(j_rows):
        raise AuditIntegrityError(
            "CROSS_FORMAT_ROW_COUNT_MISMATCH",
            f"Parquet rows ({len(pq_df)}) != JSONL rows ({len(j_rows)})",
        )
    if list(pq_df.columns) != FLAT_COLUMNS:
        raise AuditIntegrityError("PARQUET_SCHEMA_MISMATCH", "Parquet columns mismatch expected FLAT_COLUMNS")
    for idx, pr in pq_df.iterrows():
        gid = str(pr["global_id"])
        if gid not in j_by_id:
            raise AuditIntegrityError("PARQUET_TAMPER_DETECTED", f"Parquet unknown global_id={gid!r}")
        jr = j_by_id[gid]
        if str(pr["live_status"]) != str(jr["live_status"]):
            raise AuditIntegrityError(
                "PARQUET_TAMPER_DETECTED",
                f"Parquet live_status mismatch for {gid}: {pr['live_status']!r} != {jr['live_status']!r}",
            )
        if int(pr["bytes_downloaded"]) != int(jr["bytes_downloaded"]):
            raise AuditIntegrityError(
                "PARQUET_TAMPER_DETECTED",
                f"Parquet bytes_downloaded mismatch for {gid}: {pr['bytes_downloaded']} != {jr['bytes_downloaded']}",
            )
        if bool(pr["l4_verified"]) != bool(jr["l4_verified"]):
            raise AuditIntegrityError("PARQUET_TAMPER_DETECTED", f"Parquet l4_verified mismatch for {gid}")
        if str(pr["sync_evidence_level_v3"]) != str(jr["sync_evidence_level_v3"]):
            raise AuditIntegrityError("PARQUET_TAMPER_DETECTED", f"Parquet sync_evidence_level_v3 mismatch for {gid}")

    # 5. Recompute summary from JSONL and verify live_audit_summary.json parity
    summary = json.loads(sum_p.read_text(encoding="utf-8"))
    recomp = _compute_summary(
        j_rows,
        master_total_rows=int(summary["totals"]["master_total_rows"]),
        master_canonical_count=int(summary["totals"]["master_canonical_primary_total"]),
        generated_utc=str(summary["generated_utc"]),
    )
    for k in (
        "total_rows",
        "probed_total",
        "credential_gated_not_probed_total",
        "total_files_attempted",
        "total_files_downloaded",
        "total_bytes_downloaded",
        "tmp_cleanup_ok_count",
        "tmp_cleanup_fail_count",
        "min_h_free_gb_after",
    ):
        if summary["totals"].get(k) != recomp["totals"].get(k):
            raise AuditIntegrityError(
                "SUMMARY_TAMPER_DETECTED",
                f"Summary totals[{k!r}]={summary['totals'].get(k)!r} != recomputed {recomp['totals'].get(k)!r}",
            )
    if summary["by_live_status_probed"] != recomp["by_live_status_probed"]:
        raise AuditIntegrityError("SUMMARY_TAMPER_DETECTED", "Summary by_live_status_probed mismatch")
    if summary["l4_sync_summary"]["l4_verified_total"] != recomp["l4_sync_summary"]["l4_verified_total"]:
        raise AuditIntegrityError("SUMMARY_TAMPER_DETECTED", "Summary l4_verified_total mismatch")
    if summary["l4_sync_summary"]["l4_brain_heart_total"] != recomp["l4_sync_summary"]["l4_brain_heart_total"]:
        raise AuditIntegrityError("SUMMARY_TAMPER_DETECTED", "Summary l4_brain_heart_total mismatch")

    # 6. Verify Markdown report headline numbers match summary verbatim (catches MD tampering!)
    md_text = md_p.read_text(encoding="utf-8")
    t = recomp["totals"]
    st_p = recomp["by_live_status_probed"]
    l4s = recomp["l4_sync_summary"]
    pass_ready = st_p.get("PASS_READY", 0)
    pass_cav = st_p.get("PASS_WITH_CAVEATS", 0)
    pass_total = pass_ready + pass_cav

    required_md_snippets = [
        f"| 汇总总行数（`live_download_audit`） | `{t['total_rows']}` |",
        f"| 实际执行联网下载与解码体检总数（`probed`） | `{t['probed_total']}` |",
        f"| 需凭据/申请未实拉边界数（`NEEDS_CREDENTIAL_NOT_PROBED`） | `{t['credential_gated_not_probed_total']}` |",
        f"| 实测可用合计（`PASS_READY` + `PASS_WITH_CAVEATS`） | `{pass_total}`（`PASS_READY={pass_ready}`，`PASS_WITH_CAVEATS={pass_cav}`） |",
        f"| 损坏或不可读（`FAIL_CORRUPT_OR_UNREADABLE`） | `{st_p.get('FAIL_CORRUPT_OR_UNREADABLE', 0)}` |",
        f"| 门户或网络阻断（`BLOCKED_NET_OR_PORTAL`） | `{st_p.get('BLOCKED_NET_OR_PORTAL', 0)}` |",
        f"| 空库或无可用波形（`EMPTY_OR_NO_WAVEFORM`） | `{st_p.get('EMPTY_OR_NO_WAVEFORM', 0)}` |",
        f"| 遵守 README/许可冲突跳过载荷（`SKIPPED_LICENSE_OR_README_CONFLICT`） | `{st_p.get('SKIPPED_LICENSE_OR_README_CONFLICT', 0)}` |",
        f"| 波形实测认证同步（`L4_waveform_verified_sync`） | `{l4s['l4_verified_total']}`（其中脑–心实测 L4：`{l4s['l4_brain_heart_total']}`） |",
        f"| 真实累计下载文件数 / 尝试文件数 | `{t['total_files_downloaded']}` / `{t['total_files_attempted']}` |",
        f"| 真实累计下载字节 / 体量 | `{t['total_bytes_downloaded']}` B（`{t['total_gb_downloaded']:.4f} GB` / `{t['total_gib_downloaded']:.4f} GiB`） |",
        f"| H 盘临时目录清理回执（`tmp_cleanup_ok` / 失败） | `{t['tmp_cleanup_ok_count']}` / `{t['tmp_cleanup_fail_count']}` |",
        f"| 实操全程 H 盘最低剩余空间（`min_h_free_gb_after`） | `{t['min_h_free_gb_after']}` GB |",
    ]
    for snippet in required_md_snippets:
        if snippet not in md_text:
            raise AuditIntegrityError(
                "MARKDOWN_TAMPER_OR_DRIFT_DETECTED",
                f"Markdown report missing exact verified headline line: {snippet}",
            )

    return {
        "verified": True,
        "total_rows": len(j_rows),
        "probed_total": t["probed_total"],
        "l4_verified_total": l4s["l4_verified_total"],
        "l4_brain_heart_total": l4s["l4_brain_heart_total"],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Synthesize Round 3 live download & binary decoding audit artifacts with strict verification."
    )
    parser.add_argument("--manifests-dir", type=Path, default=DEFAULT_MANIFESTS_DIR)
    parser.add_argument("--receipts-dir", type=Path, default=DEFAULT_RECEIPTS_DIR)
    parser.add_argument("--master-jsonl", type=Path, default=DEFAULT_MASTER_JSONL)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--verify-only", action="store_true", help="Only verify already-generated outputs in --out-dir.")
    args = parser.parse_args(argv)

    try:
        if args.verify_only:
            res = verify_outputs(args.out_dir)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        summary = synthesize_live_audit(
            manifests_dir=args.manifests_dir,
            receipts_dir=args.receipts_dir,
            master_jsonl=args.master_jsonl,
            out_dir=args.out_dir,
        )
        print(
            json.dumps(
                {
                    "ok": True,
                    "totals": summary["totals"],
                    "by_live_status_probed": summary["by_live_status_probed"],
                    "l4_verified_total": summary["l4_sync_summary"]["l4_verified_total"],
                    "l4_brain_heart_total": summary["l4_sync_summary"]["l4_brain_heart_total"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except AuditIntegrityError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
