# -*- coding: utf-8 -*-
"""Track 3 — Live Real-File Download, Binary Decoding & H:-Drive Cleanup for ALL ~498 OpenNeuro open_direct Datasets.

Strict guarantees:
- Reads manifests/track3_openneuro.jsonl (498 datasets: 487 EEG + 11 iEEG/fNIRS/MEG).
- Never touches any pre-existing folder on <LOCAL_TEMP_DIR>/ or data-inventory/openneuro-eeg/.
- Uses SafeTempWorkspace("openneuro", safe_ds_id, min_free_gb=30.0) so EVERY dataset's
  downloaded files are deleted immediately before its JSONL receipt is flushed.
- Enforces check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0) before every dataset and gates
  giant (>800 MiB) datasets with a semaphore so peak H: temp usage remains tiny.
- Performs genuine binary decoding via biosignal_decoders.decode_any() (plus pure-Python
  CTF MEG .res4/.meg4 decoding via compute_signal_qc for ds005752), BIDS metadata parity
  cross-checks (SamplingFrequency, RecordingDuration, channels.tsv row count), signal QC,
  strict L4 waveform sync verification (same-container aux + paired BIDS physio), and
  companion tabular QC (participants.tsv, events.tsv, phenotype).
- Ethically skips raw waveform download for README-conflict datasets (ds005385, ds008878).
- Resume-safe atomic UTF-8 (no BOM) receipt persistence via ReceiptStore.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import os
import re
import struct
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
import requests

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import biosignal_decoders as bd
from probe_common import (
    DiskSpaceGuardError,
    ReceiptStore,
    SafeTempWorkspace,
    TEMP_ROOT,
    check_disk_free_gb,
    download_file,
    http_head_probe,
    make_session,
    sanitize_for_json,
    sanitize_id,
    utc_now_iso,
)

S3_BUCKET_BASE = "https://s3.amazonaws.com/openneuro.org"
S3_XML_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

README_CONFLICT_SKIP_IDS = frozenset({"ds005385", "ds008878"})

BIDS_TYPE_TO_MODALITY = {
    "EEG": "EEG",
    "SEEG": "EEG",
    "ECOG": "EEG",
    "IEEG": "EEG",
    "DBS": "EEG",
    "EOG": "EOG",
    "HEOG": "EOG",
    "VEOG": "EOG",
    "ECG": "ECG",
    "EKG": "ECG",
    "EMG": "EMG",
    "PPG": "PPG",
    "RESP": "RESP",
    "GSR": "GSR_EDA",
    "EDA": "GSR_EDA",
    "TEMP": "TEMP",
    "EYETRACK": "EYE_TRACK",
    "EYEGAZE": "EYE_TRACK",
    "PUPIL": "EYE_TRACK",
    "MEGMAG": "MEG",
    "MEGGRADAXIAL": "MEG",
    "MEGGRADPLANAR": "MEG",
    "MEGREFMAG": "MEG",
    "MEGREFGRADAXIAL": "MEG",
    "MEGREFGRADPLANAR": "MEG",
    "MEGOTHER": "MEG",
    "NIRSCWAMPLITUDE": "FNIRS",
    "NIRSCWFLUORESCENCEAMPLITUDE": "FNIRS",
    "NIRSCWOPTICALDENSITY": "FNIRS",
    "NIRSCWHBO": "FNIRS",
    "NIRSCWHBR": "FNIRS",
    "NIRS": "FNIRS",
    "AUDIO": "AUDIO",
    "ACC": "ACC_IMU",
    "GYRO": "ACC_IMU",
    "TRIG": "TRIG_MARKER",
    "SYSCLOCK": "TRIG_MARKER",
    "PD": "OTHER",
}

SIGNAL_MAIN_EXTS = (".edf", ".bdf", ".vhdr", ".set", ".snirf", ".fif", ".nwb", ".h5", ".hdf5")
MODALITY_DIR_ORDER = ("eeg", "ieeg", "meg", "nirs")

_THREAD_LOCAL = threading.local()


def _get_session() -> requests.Session:
    sess = getattr(_THREAD_LOCAL, "session", None)
    if sess is None:
        sess = make_session(pool_maxsize=8)
        _THREAD_LOCAL.session = sess
    return sess


def _s3_object_url(ds_id: str, rel_path: str) -> str:
    clean = rel_path.lstrip("/")
    quoted = urllib.parse.quote(clean, safe="/")
    return f"{S3_BUCKET_BASE}/{ds_id}/{quoted}"


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        v = float(val)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _parse_bids_entities(rel_path: str) -> Dict[str, str]:
    """Parse BIDS key-value entities from filename stem (e.g. sub-01_ses-02_task-rest_eeg.edf)."""
    name = Path(rel_path).name
    # Strip multi-part extensions like .tsv.gz
    stem = re.sub(r"\.(tsv\.gz|csv\.gz|json|tsv|csv|edf|bdf|vhdr|eeg|vmrk|set|fdt|snirf|nirs|fif|meg4|res4|nwb|h5|hdf5|mat)$", "", name, flags=re.IGNORECASE)
    entities: Dict[str, str] = {}
    for tok in stem.split("_"):
        if "-" in tok:
            k, v = tok.split("-", 1)
            if k and v:
                entities[k.lower()] = v
    return entities


def _is_ancestor_dir(candidate_rel: str, target_rel: str) -> bool:
    cand_dir = Path(candidate_rel).parent.as_posix()
    targ_dir = Path(target_rel).parent.as_posix()
    if cand_dir in ("", "."):
        return True
    if targ_dir == cand_dir:
        return True
    return targ_dir.startswith(cand_dir + "/")


def match_bids_sidecar(target_rel: str, candidate_rels: Sequence[str], suffix_hint: str = "") -> Optional[str]:
    """Match the most specific BIDS-inherited sidecar (json/tsv) for target_rel."""
    if not candidate_rels:
        return None
    t_ents = _parse_bids_entities(target_rel)
    t_dir = Path(target_rel).parent.as_posix()
    t_stem = Path(target_rel).stem
    best_score: Tuple[int, int, int, int] = (-1, -1, -1, -1)
    best_rel: Optional[str] = None

    for cand in candidate_rels:
        if suffix_hint and not cand.lower().endswith(suffix_hint.lower()):
            continue
        if not _is_ancestor_dir(cand, target_rel):
            continue
        c_ents = _parse_bids_entities(cand)
        # Every BIDS entity present in candidate must match target's entity
        compatible = True
        for k, v in c_ents.items():
            if k in t_ents and t_ents[k] != v:
                compatible = False
                break
            if k not in t_ents:
                # Candidate is MORE specific on an entity not present on target
                compatible = False
                break
        if not compatible:
            continue
        c_dir = Path(cand).parent.as_posix()
        same_dir = 1 if c_dir == t_dir else 0
        depth = 0 if c_dir in ("", ".") else len(c_dir.split("/"))
        # Exact prefix match (e.g. sub-01_task-x_eeg.json vs sub-01_task-x_eeg.edf)
        c_base = re.sub(r"_(eeg|ieeg|meg|nirs|channels|physio)\.(json|tsv|tsv\.gz)$", "", Path(cand).name, flags=re.IGNORECASE)
        t_base = re.sub(r"_(eeg|ieeg|meg|nirs|physio)\.(edf|bdf|vhdr|set|snirf|fif|meg4|tsv|tsv\.gz)$", "", Path(target_rel).name, flags=re.IGNORECASE)
        exact_base = 1 if (same_dir and c_base == t_base) else 0
        score = (exact_base, same_dir, depth, len(c_ents))
        if score > best_score:
            best_score = score
            best_rel = cand

    return best_rel


def _parse_channels_tsv(path: Path) -> Dict[str, Any]:
    """Parse BIDS *_channels.tsv returning row count, name->type map, and basic stats."""
    info: Dict[str, Any] = {
        "ok": False,
        "n_rows": 0,
        "name_to_type": {},
        "type_counts": {},
        "columns": [],
        "error": None,
    }
    try:
        raw = path.read_bytes()
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            info["error"] = "decode_failed"
            return info
        reader = csv.DictReader(text.splitlines(), delimiter="\t")
        if not reader.fieldnames:
            info["error"] = "empty_header"
            return info
        cols = [c.strip() for c in reader.fieldnames if c is not None]
        info["columns"] = cols
        name_col = next((c for c in cols if c.lower() == "name"), None)
        type_col = next((c for c in cols if c.lower() == "type"), None)
        status_col = next((c for c in cols if c.lower() == "status"), None)
        n_rows = 0
        name_to_type: Dict[str, str] = {}
        name_to_status: Dict[str, str] = {}
        type_counts: Dict[str, int] = {}
        for row in reader:
            if not row or all((v is None or str(v).strip() == "") for v in row.values()):
                continue
            n_rows += 1
            ch_name = str(row.get(name_col, "")).strip() if name_col else ""
            ch_type = str(row.get(type_col, "")).strip().upper() if type_col else ""
            ch_status = str(row.get(status_col, "")).strip().lower() if status_col else ""
            if ch_type:
                type_counts[ch_type] = type_counts.get(ch_type, 0) + 1
            if ch_name and ch_type:
                name_to_type[ch_name.lower()] = ch_type
            if ch_name and ch_status:
                name_to_status[ch_name.lower()] = ch_status
        info["ok"] = True
        info["n_rows"] = n_rows
        info["name_to_type"] = name_to_type
        info["name_to_status"] = name_to_status
        info["type_counts"] = type_counts
        return info
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
        return info


def _load_json_safe(path: Path) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        raw = path.read_bytes()
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            return None, "json_text_decode_failed"
        obj = json.loads(text)
        if not isinstance(obj, dict):
            return None, f"json_root_not_dict:{type(obj).__name__}"
        return obj, None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# Pure-Python CTF MEG (.res4 + .meg4) Binary Decoder (for OpenNeuro MEG ds005752)
# ---------------------------------------------------------------------------


def decode_ctf_meg(
    meg4_path: Path,
    res4_path: Optional[Path] = None,
    channels_tsv_info: Optional[Dict[str, Any]] = None,
    meg_json: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Genuine pure-Python binary CTF MEG (.res4 + .meg4) header & waveform decoder."""
    res: Dict[str, Any] = {
        "ok": False,
        "format": "CTF_MEG4",
        "file_bytes": meg4_path.stat().st_size if meg4_path.exists() else 0,
        "sha256": bd._sha256_file(meg4_path) if meg4_path.exists() else "",
        "n_channels": 0,
        "channel_names": [],
        "sampling_rate_hz": None,
        "n_samples": 0,
        "duration_sec": None,
        "signal_qc": None,
        "modalities_detected": [],
        "warnings": [],
        "error": None,
        "metadata": {},
    }
    if not meg4_path.exists() or res["file_bytes"] < 16:
        res["error"] = f"CTF meg4 missing or truncated: {meg4_path}"
        return res

    try:
        with meg4_path.open("rb") as f:
            magic = f.read(8)
        if not (magic.startswith(b"MEG41CP") or magic.startswith(b"MEG42CP")):
            res["error"] = f"Invalid CTF meg4 magic: {magic!r}"
            return res

        no_samples_per_trial: Optional[int] = None
        no_channels: Optional[int] = None
        sample_rate: Optional[float] = None
        no_trials: Optional[int] = None
        res4_magic = ""
        ch_names: List[str] = []

        if res4_path is not None and res4_path.exists() and res4_path.stat().st_size >= 1400:
            with res4_path.open("rb") as rf:
                rbuf = rf.read(2048)
            res4_magic = rbuf[0:8].decode("latin-1", errors="replace").strip("\x00 ")
            # Standard CTF res4 layout (big-endian):
            # 0..8: header ("MEG41RS\0" / "MEG42RS\0")
            # 8..1288: nf_appName (256), nf_dataOrigin (256), nf_dataDescription (256),
            #          nf_no_trials_avgd (2), nf_data_time (255), nf_data_date (255) -> total 1288
            # Wait: CTF GeneralResource starts at byte 8 + 1280 = 1288:
            # no_samples (int32 at 1288), no_channels (int16 at 1292), pad (2),
            # sample_rate (float64 at 1296), epoch_time (float64 at 1304), no_trials (int16 at 1312)
            if res4_magic.startswith("MEG4"):
                # Scan known CTF res4 offset (1288) and validate sanity against meg4 payload size
                payload_bytes = res["file_bytes"] - 8
                for base_off in (1288, 1280, 1284, 1292):
                    if base_off + 28 > len(rbuf):
                        continue
                    ns_cand = struct.unpack(">i", rbuf[base_off : base_off + 4])[0]
                    nc_cand = struct.unpack(">h", rbuf[base_off + 4 : base_off + 6])[0]
                    sr_cand = struct.unpack(">d", rbuf[base_off + 8 : base_off + 16])[0]
                    nt_cand = struct.unpack(">h", rbuf[base_off + 24 : base_off + 26])[0]
                    if (
                        1 <= nc_cand <= 2048
                        and ns_cand > 0
                        and nt_cand > 0
                        and math.isfinite(sr_cand)
                        and 1.0 <= sr_cand <= 100000.0
                        and ns_cand * nc_cand * nt_cand * 4 == payload_bytes
                    ):
                        no_samples_per_trial = int(ns_cand)
                        no_channels = int(nc_cand)
                        sample_rate = float(sr_cand)
                        no_trials = int(nt_cand)
                        break

        # Cross-validate / fallback with meg.json & channels.tsv ONLY if res4 offset differed
        payload_bytes = res["file_bytes"] - 8
        if payload_bytes % 4 != 0:
            res["error"] = f"CTF meg4 payload bytes ({payload_bytes}) not divisible by 4"
            return res

        if channels_tsv_info and channels_tsv_info.get("ok"):
            # Extract ordered channel names from channels.tsv if exact count matches
            pass

        if no_channels is None and channels_tsv_info and channels_tsv_info.get("ok") and channels_tsv_info["n_rows"] > 0:
            nc_tsv = int(channels_tsv_info["n_rows"])
            if (payload_bytes // 4) % nc_tsv == 0:
                no_channels = nc_tsv
                no_samples_per_trial = (payload_bytes // 4) // nc_tsv
                no_trials = 1
                res["warnings"].append("ctf_dims_inferred_from_channels_tsv_and_meg4_size")

        if sample_rate is None and isinstance(meg_json, dict):
            sample_rate = _safe_float(meg_json.get("SamplingFrequency"))

        if no_channels is None or no_samples_per_trial is None or no_trials is None:
            res["error"] = f"Unable to determine CTF meg4 dimensions (payload={payload_bytes}, res4_magic={res4_magic!r})"
            return res

        # Build channel names (read from channels.tsv if available & exact length, else generic MEG names)
        if channels_tsv_info and channels_tsv_info.get("ok") and channels_tsv_info.get("ordered_names") and len(channels_tsv_info["ordered_names"]) == no_channels:
            ch_names = list(channels_tsv_info["ordered_names"])
        else:
            ch_names = [f"MEG{i + 1:04d}" for i in range(no_channels)]

        # CTF meg4 stores data trial-by-trial; within each trial, channel-by-channel (no_channels x no_samples_per_trial big-endian int32)
        total_samples = no_samples_per_trial * no_trials
        trial_bytes = no_channels * no_samples_per_trial * 4
        max_samples_decode = max(1, min(no_samples_per_trial, bd.MAX_DECODE_BYTES // max(1, no_channels * 8)))

        # Sample from start, middle, end trials
        trial_indices = sorted({0, no_trials // 2, max(0, no_trials - 1)})
        per_trial_cap = max(1, max_samples_decode // len(trial_indices))
        blocks: List[np.ndarray] = []
        with meg4_path.open("rb") as f:
            for ti in trial_indices:
                trial_base = 8 + ti * trial_bytes
                # Read up to per_trial_cap samples per channel from start of this trial
                ch_rows: List[np.ndarray] = []
                for ci in range(no_channels):
                    f.seek(trial_base + ci * no_samples_per_trial * 4)
                    raw_c = f.read(per_trial_cap * 4)
                    arr_c = np.frombuffer(raw_c, dtype=">i4").astype(np.float64)
                    ch_rows.append(arr_c)
                blocks.append(np.vstack(ch_rows))

        data_2d = np.concatenate(blocks, axis=1)
        duration_sec = (total_samples / sample_rate) if (sample_rate and sample_rate > 0) else None
        qc = bd.compute_signal_qc(
            data_2d,
            ch_names,
            per_channel_fs=[sample_rate] * no_channels,
            per_channel_duration=[duration_sec] * no_channels,
        )

        res["ok"] = True
        res["n_channels"] = int(no_channels)
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = round(float(sample_rate), 6) if sample_rate else None
        res["n_samples"] = int(total_samples)
        res["duration_sec"] = round(float(duration_sec), 6) if duration_sec else None
        res["signal_qc"] = qc
        res["modalities_detected"] = sorted({bd.classify_channel_modality(n) for n in ch_names})
        res["metadata"] = {
            "meg4_magic": magic.decode("latin-1", errors="replace").strip("\x00 "),
            "res4_magic": res4_magic,
            "no_trials": int(no_trials),
            "no_samples_per_trial": int(no_samples_per_trial),
        }
        return res
    except Exception as exc:
        res["error"] = f"CTF MEG decode failure: {type(exc).__name__}: {exc}"
        return res


def _parse_channels_tsv_with_names(path: Path) -> Dict[str, Any]:
    info = _parse_channels_tsv(path)
    if not info.get("ok"):
        return info
    ordered: List[str] = []
    try:
        raw = path.read_bytes()
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is not None:
            reader = csv.DictReader(text.splitlines(), delimiter="\t")
            cols = [c.strip() for c in (reader.fieldnames or []) if c is not None]
            name_col = next((c for c in cols if c.lower() == "name"), None)
            if name_col:
                for row in reader:
                    if not row or all((v is None or str(v).strip() == "") for v in row.values()):
                        continue
                    ordered.append(str(row.get(name_col, "")).strip())
    except Exception:
        pass
    info["ordered_names"] = ordered
    return info


# ---------------------------------------------------------------------------
# OpenNeuro S3 XML Listing & Discovery (for 11 non-EEG datasets + 404 fallback)
# ---------------------------------------------------------------------------


def _s3_list_v2(
    prefix: str,
    *,
    delimiter: Optional[str] = None,
    max_keys: int = 200,
    session: Optional[requests.Session] = None,
    timeout: float = 30.0,
) -> Tuple[List[Tuple[str, int]], List[str], Optional[str]]:
    """Query OpenNeuro public S3 ListObjectsV2 XML API. Returns ([(key, size)], [common_prefixes], error)."""
    sess = session or _get_session()
    params: Dict[str, Any] = {
        "list-type": "2",
        "prefix": prefix,
        "max-keys": str(max_keys),
    }
    if delimiter:
        params["delimiter"] = delimiter
    last_err: Optional[str] = None
    for attempt in range(3):
        try:
            r = sess.get(S3_BUCKET_BASE, params=params, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(1.0 * (2 ** attempt))
                continue
            if r.status_code != 200:
                return [], [], f"S3 list HTTP {r.status_code}"
            root = ET.fromstring(r.content)
            contents: List[Tuple[str, int]] = []
            for c in root.findall("s3:Contents", S3_XML_NS):
                k_el = c.find("s3:Key", S3_XML_NS)
                s_el = c.find("s3:Size", S3_XML_NS)
                if k_el is not None and k_el.text:
                    contents.append((k_el.text, int(s_el.text) if (s_el is not None and s_el.text) else 0))
            prefixes: List[str] = []
            for cp in root.findall("s3:CommonPrefixes", S3_XML_NS):
                p_el = cp.find("s3:Prefix", S3_XML_NS)
                if p_el is not None and p_el.text:
                    prefixes.append(p_el.text)
            return contents, prefixes, None
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < 2:
                time.sleep(1.0 * (2 ** attempt))
    return [], [], last_err or "s3_list_failed"


def _strip_ds_prefix(ds_id: str, key: str) -> str:
    pref = f"{ds_id}/"
    return key[len(pref) :] if key.startswith(pref) else key


def _discover_s3_plan(
    ds_id: str,
    *,
    preferred_modality: str = "EEG",
    max_budget_bytes: int = 350 * 1024 * 1024,
    hard_single_cap_bytes: int = 3000 * 1024 * 1024,
    session: Optional[requests.Session] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """List OpenNeuro S3 live tree under sub-*/[ses-*/]{eeg,ieeg,meg,nirs}/ and build a stratified plan."""
    sess = session or _get_session()
    notes: List[str] = []
    mod_pref_low = preferred_modality.strip().lower()
    if mod_pref_low in ("fnirs", "nirs"):
        target_dirs = ("nirs", "eeg", "ieeg", "meg")
    elif mod_pref_low == "ieeg":
        target_dirs = ("ieeg", "eeg", "meg", "nirs")
    elif mod_pref_low == "meg":
        target_dirs = ("meg", "eeg", "ieeg", "nirs")
    else:
        target_dirs = ("eeg", "ieeg", "meg", "nirs")

    # 1. List root files for participants.tsv and inherited root JSON/TSV sidecars
    root_files, _, err_root = _s3_list_v2(f"{ds_id}/", delimiter="/", max_keys=200, session=sess)
    if err_root:
        notes.append(f"s3_root_list_err:{err_root}")
    root_map: Dict[str, int] = {_strip_ds_prefix(ds_id, k): sz for k, sz in root_files}

    # 2. List sub-* prefixes
    _, sub_prefixes, err_sub = _s3_list_v2(f"{ds_id}/sub-", delimiter="/", max_keys=40, session=sess)
    if err_sub:
        notes.append(f"s3_sub_list_err:{err_sub}")
    if not sub_prefixes:
        # Fallback: maybe recordings live under derivatives/ or non-sub-* folder
        all_items, _, err_all = _s3_list_v2(f"{ds_id}/", max_keys=200, session=sess)
        if err_all:
            notes.append(f"s3_fallback_all_err:{err_all}")
        # Build flat map
        sub_file_groups: Dict[str, List[Tuple[str, int]]] = {"_root": [(_strip_ds_prefix(ds_id, k), sz) for k, sz in all_items]}
    else:
        # Stratify subject prefixes (start, middle, end — up to 15 subjects scanned)
        if len(sub_prefixes) <= 15:
            pick_subs = sub_prefixes
        else:
            idxs = sorted(set([0, 1, 2, 3, 4, len(sub_prefixes) // 4, len(sub_prefixes) // 2, (3 * len(sub_prefixes)) // 4, len(sub_prefixes) - 2, len(sub_prefixes) - 1]))
            pick_subs = [sub_prefixes[i] for i in idxs]

        sub_file_groups = {}
        for sp in pick_subs:
            sub_name = _strip_ds_prefix(ds_id, sp).rstrip("/")
            _, l1_dirs, _ = _s3_list_v2(sp, delimiter="/", max_keys=30, session=sess)
            mod_dirs_to_scan: List[str] = []
            ses_dirs: List[str] = []
            for d in l1_dirs:
                leaf = d.rstrip("/").rsplit("/", 1)[-1].lower()
                if leaf in target_dirs:
                    mod_dirs_to_scan.append(d)
                elif leaf.startswith("ses-"):
                    ses_dirs.append(d)
            for sd in ses_dirs[:3]:
                _, l2_dirs, _ = _s3_list_v2(sd, delimiter="/", max_keys=20, session=sess)
                for d2 in l2_dirs:
                    leaf2 = d2.rstrip("/").rsplit("/", 1)[-1].lower()
                    if leaf2 in target_dirs:
                        mod_dirs_to_scan.append(d2)

            # Prioritize target modality folders first
            mod_dirs_to_scan.sort(key=lambda p: target_dirs.index(p.rstrip("/").rsplit("/", 1)[-1].lower()) if p.rstrip("/").rsplit("/", 1)[-1].lower() in target_dirs else 99)

            collected: List[Tuple[str, int]] = []
            for md in mod_dirs_to_scan[:3]:
                m_contents, m_subdirs, _ = _s3_list_v2(md, delimiter="/", max_keys=100, session=sess)
                for k, sz in m_contents:
                    collected.append((_strip_ds_prefix(ds_id, k), sz))
                # Handle CTF MEG .ds/ subdirectories!
                ds_subdirs = [sd for sd in m_subdirs if sd.rstrip("/").lower().endswith(".ds")]
                for ctf_d in ds_subdirs[:2]:
                    c_items, _, _ = _s3_list_v2(ctf_d, max_keys=50, session=sess)
                    for k, sz in c_items:
                        collected.append((_strip_ds_prefix(ds_id, k), sz))
            if collected:
                sub_file_groups[sub_name] = collected
            if len(sub_file_groups) >= 5:
                break

    # 3. Extract candidate recording bundles from sub_file_groups
    # Bundle = {"subject", "main_path", "main_role", "files": [(path, role, bytes)], "total_bytes", "is_split_frag"}
    bundles: List[Dict[str, Any]] = []
    for sub_name, items in sub_file_groups.items():
        path_to_size = {p: sz for p, sz in items}
        all_paths = list(path_to_size.keys())

        # Detect CTF .ds/ bundles first
        ctf_dirs: Dict[str, List[Tuple[str, int]]] = {}
        for p, sz in items:
            m = re.match(r"^(.+\.ds)/([^/]+)$", p, flags=re.IGNORECASE)
            if m:
                ctf_dirs.setdefault(m.group(1), []).append((p, sz))

        for ctf_dir, c_files in ctf_dirs.items():
            meg4_list = [(p, sz) for p, sz in c_files if p.lower().endswith(".meg4") and sz > 0]
            res4_list = [(p, sz) for p, sz in c_files if p.lower().endswith(".res4") and sz > 0]
            if not meg4_list:
                continue
            meg4_p, meg4_sz = meg4_list[0]
            b_files: List[Tuple[str, str, int]] = [(meg4_p, "signal_main", meg4_sz)]
            if res4_list:
                b_files.append((res4_list[0][0], "ctf_res4", res4_list[0][1]))
            # Match parent meg/ sidecars (channels.tsv, meg.json, events.tsv)
            parent_dir = Path(ctf_dir).parent.as_posix()
            stem_base = re.sub(r"_meg\.ds$", "", Path(ctf_dir).name, flags=re.IGNORECASE)
            for p2, sz2 in items:
                if Path(p2).parent.as_posix() != parent_dir:
                    continue
                n2 = Path(p2).name
                if n2.startswith(stem_base) and n2.lower().endswith("_meg.json"):
                    b_files.append((p2, "signal_json", sz2))
                elif n2.startswith(stem_base) and n2.lower().endswith("_channels.tsv"):
                    b_files.append((p2, "channels_tsv", sz2))
            tot_b = sum(x[2] for x in b_files)
            bundles.append(
                {
                    "subject": sub_name,
                    "main_path": meg4_p,
                    "files": b_files,
                    "total_bytes": tot_b,
                    "is_split_frag": False,
                }
            )

        # Detect standard single-file / multi-file waveform recordings (.edf, .bdf, .vhdr, .set, .snirf, .fif, .nwb)
        for p, sz in items:
            low = p.lower()
            if "/.ds/" in low or ".ds/" in low:
                continue
            if not low.endswith(SIGNAL_MAIN_EXTS):
                continue
            # Skip tiny empty/placeholder files if bigger real files exist, still allow >= 1 KB
            if sz <= 0:
                continue
            b_files = [(p, "eeg_main" if mod_pref_low == "eeg" else "signal_main", sz)]
            stem_no_ext = p.rsplit(".", 1)[0]
            if low.endswith(".vhdr"):
                eeg_p = stem_no_ext + ".eeg"
                vmrk_p = stem_no_ext + ".vmrk"
                if eeg_p in path_to_size:
                    b_files.append((eeg_p, "brainvision_data", path_to_size[eeg_p]))
                else:
                    # Case-insensitive or stem lookup in same dir
                    same_dir_eegs = [q for q in all_paths if q.lower() == eeg_p.lower()]
                    if same_dir_eegs:
                        b_files.append((same_dir_eegs[0], "brainvision_data", path_to_size[same_dir_eegs[0]]))
                if vmrk_p in path_to_size:
                    b_files.append((vmrk_p, "brainvision_marker", path_to_size[vmrk_p]))
                else:
                    same_dir_vmrks = [q for q in all_paths if q.lower() == vmrk_p.lower()]
                    if same_dir_vmrks:
                        b_files.append((same_dir_vmrks[0], "brainvision_marker", path_to_size[same_dir_vmrks[0]]))
            elif low.endswith(".set"):
                fdt_p = stem_no_ext + ".fdt"
                if fdt_p in path_to_size:
                    b_files.append((fdt_p, "eeglab_fdt", path_to_size[fdt_p]))
                else:
                    same_dir_fdts = [q for q in all_paths if q.lower() == fdt_p.lower()]
                    if same_dir_fdts:
                        b_files.append((same_dir_fdts[0], "eeglab_fdt", path_to_size[same_dir_fdts[0]]))

            # Match sidecars in same dir or root
            cand_jsons = [q for q in all_paths if q.lower().endswith(("_eeg.json", "_ieeg.json", "_meg.json", "_nirs.json"))]
            cand_jsons += [q for q in root_map if q.lower().endswith(("_eeg.json", "_ieeg.json", "_meg.json", "_nirs.json"))]
            mj = match_bids_sidecar(p, cand_jsons)
            if mj:
                b_files.append((mj, "eeg_json" if mj.lower().endswith("_eeg.json") else "signal_json", path_to_size.get(mj, root_map.get(mj, 0))))

            cand_ch = [q for q in all_paths if q.lower().endswith("_channels.tsv")]
            cand_ch += [q for q in root_map if q.lower().endswith("_channels.tsv")]
            mc = match_bids_sidecar(p, cand_ch)
            if mc:
                b_files.append((mc, "channels_tsv", path_to_size.get(mc, root_map.get(mc, 0))))

            # Linked physio in same dir
            t_dir = Path(p).parent.as_posix()
            t_ents = _parse_bids_entities(p)
            for q in all_paths:
                if Path(q).parent.as_posix() == t_dir and q.lower().endswith(("_physio.tsv.gz", "_physio.tsv")):
                    q_ents = _parse_bids_entities(q)
                    if all(q_ents.get(k) == t_ents.get(k) for k in ("sub", "ses", "task", "run") if k in q_ents and k in t_ents):
                        b_files.append((q, "linked_physio_data", path_to_size[q]))
                        p_jsons = [x for x in all_paths + list(root_map.keys()) if x.lower().endswith("_physio.json")]
                        mpj = match_bids_sidecar(q, p_jsons)
                        if mpj:
                            b_files.append((mpj, "linked_physio_json", path_to_size.get(mpj, root_map.get(mpj, 0))))

            tot_b = sum(x[2] for x in b_files)
            is_split_frag = bool(re.search(r"_split-0[2-9]_", low))
            bundles.append(
                {
                    "subject": sub_name,
                    "main_path": p,
                    "files": b_files,
                    "total_bytes": tot_b,
                    "is_split_frag": is_split_frag,
                }
            )

    if not bundles:
        # Still attach participants.tsv if present
        plan: List[Dict[str, Any]] = []
        if "participants.tsv" in root_map and root_map["participants.tsv"] <= 5 * 1024 * 1024:
            plan.append({"path": "participants.tsv", "role": "companion_participants", "bytes": root_map["participants.tsv"]})
        notes.append("s3_discovery_found_no_signal_recordings")
        return plan, notes

    # Prefer non-split-frag recordings first, smallest-first within budget, from distinct subjects!
    bundles.sort(key=lambda b: (1 if b["is_split_frag"] else 0, b["total_bytes"], b["main_path"]))
    selected: List[Dict[str, Any]] = []
    used_subs: Set[str] = set()
    used_bytes = 0

    for b in bundles:
        if len(selected) >= 2:
            break
        if b["subject"] in used_subs and len({x["subject"] for x in bundles}) > 1:
            continue
        if len(selected) == 0:
            if b["total_bytes"] <= hard_single_cap_bytes:
                selected.append(b)
                used_subs.add(b["subject"])
                used_bytes += b["total_bytes"]
        else:
            if used_bytes + b["total_bytes"] <= max_budget_bytes:
                selected.append(b)
                used_subs.add(b["subject"])
                used_bytes += b["total_bytes"]

    # If even non-split-frag exceeded hard_single_cap_bytes, allow smallest overall
    if not selected:
        bundles.sort(key=lambda b: (b["total_bytes"], b["main_path"]))
        if bundles[0]["total_bytes"] <= hard_single_cap_bytes:
            selected.append(bundles[0])
        else:
            notes.append(f"s3_smallest_recording_exceeds_hard_cap:{bundles[0]['total_bytes']}")
            selected.append(bundles[0])

    # Assemble deduplicated planned_files list
    seen_paths: Set[str] = set()
    plan = []
    for b in selected:
        for p, role, sz in b["files"]:
            if p not in seen_paths:
                seen_paths.add(p)
                plan.append({"path": p, "role": role, "bytes": sz})

    # Attach participants.tsv + up to 1 events.tsv <= 5 MiB
    if "participants.tsv" in root_map and root_map["participants.tsv"] <= 5 * 1024 * 1024 and "participants.tsv" not in seen_paths:
        seen_paths.add("participants.tsv")
        plan.append({"path": "participants.tsv", "role": "companion_participants", "bytes": root_map["participants.tsv"]})

    # Find 1 events.tsv from first selected subject
    for sub_name, items in sub_file_groups.items():
        ev_cands = [(p, sz) for p, sz in items if p.lower().endswith("_events.tsv") and 0 < sz <= 5 * 1024 * 1024]
        if ev_cands:
            ev_p, ev_sz = sorted(ev_cands, key=lambda x: x[1])[0]
            if ev_p not in seen_paths:
                seen_paths.add(ev_p)
                plan.append({"path": ev_p, "role": "companion_events", "bytes": ev_sz})
            break

    return plan, notes


# ---------------------------------------------------------------------------
# Metadata Parity, BIDS Typing Enrichment (for L4 Audit) & Summary Builders
# ---------------------------------------------------------------------------


def _compute_metadata_parity(
    rel_path: str,
    dec: Dict[str, Any],
    eeg_json: Optional[Dict[str, Any]],
    eeg_json_path: Optional[str],
    channels_info: Optional[Dict[str, Any]],
    channels_tsv_path: Optional[str],
) -> Dict[str, Any]:
    parity: Dict[str, Any] = {
        "recording_path": rel_path,
        "eeg_json_path": eeg_json_path,
        "channels_tsv_path": channels_tsv_path,
        "decoded_fs_hz": dec.get("sampling_rate_hz"),
        "json_fs_hz": None,
        "fs_mismatch": False,
        "decoded_n_channels": dec.get("n_channels"),
        "edf_annotation_channels_count": len((dec.get("metadata") or {}).get("annotation_channels") or []),
        "tsv_n_channels": None,
        "ch_count_mismatch": False,
        "ch_count_diff_explained_by_annotations": False,
        "decoded_duration_sec": dec.get("duration_sec"),
        "json_duration_sec": None,
        "dur_mismatch": False,
        "mismatch_reasons": [],
    }
    if not dec.get("ok"):
        return parity

    dec_fs = _safe_float(dec.get("sampling_rate_hz"))
    dec_dur = _safe_float(dec.get("duration_sec"))
    dec_nch = dec.get("n_channels")
    annot_cnt = parity["edf_annotation_channels_count"]

    if isinstance(eeg_json, dict):
        j_fs = _safe_float(eeg_json.get("SamplingFrequency"))
        parity["json_fs_hz"] = j_fs
        if j_fs is not None and j_fs > 0 and dec_fs is not None and dec_fs > 0:
            rel_err = abs(dec_fs - j_fs) / max(dec_fs, j_fs)
            if rel_err > 0.01:
                parity["fs_mismatch"] = True
                parity["mismatch_reasons"].append(f"fs_mismatch:decoded={dec_fs},json={j_fs}")

        j_dur = _safe_float(eeg_json.get("RecordingDuration"))
        parity["json_duration_sec"] = j_dur
        if j_dur is not None and j_dur > 0 and dec_dur is not None and dec_dur > 0:
            abs_err = abs(dec_dur - j_dur)
            rel_err = abs_err / max(dec_dur, j_dur)
            if abs_err > 2.0 and rel_err > 0.02:
                parity["dur_mismatch"] = True
                parity["mismatch_reasons"].append(f"dur_mismatch:decoded={dec_dur:.3f}s,json={j_dur:.3f}s")

    if isinstance(channels_info, dict) and channels_info.get("ok"):
        tsv_n = int(channels_info["n_rows"])
        parity["tsv_n_channels"] = tsv_n
        if isinstance(dec_nch, int) and tsv_n > 0 and dec_nch != tsv_n:
            if annot_cnt > 0 and (dec_nch + annot_cnt) == tsv_n:
                parity["ch_count_diff_explained_by_annotations"] = True
            else:
                parity["ch_count_mismatch"] = True
                parity["mismatch_reasons"].append(f"ch_count_mismatch:decoded={dec_nch},tsv={tsv_n},annot={annot_cnt}")

    return parity


def _apply_bids_channels_tsv_typing(
    dec: Dict[str, Any],
    channels_info: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, Any], bool]:
    """Return a shallow-copied decoded item applying authoritative BIDS channels.tsv typing & EEG context guards:
    1. Explicit BIDS physiological/trigger types (SEEG/ECOG/EEG/EOG/ECG/EMG/PPG/RESP/GSR/TEMP/MEG/NIRS/TRIG)
       override regex heuristics (preventing e.g. sEEG contact LAT1-LAT2 from misclassifying as leg EMG).
    2. Disconnected BIDS MISC channels explicitly marked status='bad' (e.g. Add_lead1/Add_lead2 in ds009081)
       are mapped to OTHER so bad floating auxiliary pins cannot fabricate false L4 sync.
    3. Bare channel label 'I' inside a multi-channel scalp EEG montage (>=8 EEG electrodes, e.g. OZ/I/CB1
       in ds002680) is the 10-20 Inion EEG electrode unless channels.tsv explicitly declares type='ECG'.
    Never modifies waveform QC metrics (active/rms/flatline/nan/clipped/duration).
    """
    if not dec.get("ok"):
        return dec, False
    qc = dec.get("signal_qc")
    if not isinstance(qc, dict) or not isinstance(qc.get("per_channel"), list):
        return dec, False

    has_tsv = isinstance(channels_info, dict) and bool(channels_info.get("ok"))
    name_to_type = (channels_info.get("name_to_type") or {}) if has_tsv else {}
    name_to_status = (channels_info.get("name_to_status") or {}) if has_tsv else {}

    n_eeg_like = sum(1 for ch in qc["per_channel"] if str(ch.get("modality") or "") == "EEG")
    changed = False
    new_per_ch = []
    for ch in qc["per_channel"]:
        ch_copy = dict(ch)
        cur_mod = str(ch_copy.get("modality") or "OTHER")
        raw_name = str(ch_copy.get("name") or "").strip()
        cname = raw_name.lower()
        btype = name_to_type.get(cname)
        bstatus = name_to_status.get(cname)

        if btype:
            mapped = BIDS_TYPE_TO_MODALITY.get(btype)
            if mapped and mapped != "OTHER" and mapped != cur_mod:
                ch_copy["modality"] = mapped
                changed = True
            elif btype in ("MISC", "OTHER") and bstatus == "bad" and cur_mod != "OTHER":
                ch_copy["modality"] = "OTHER"
                changed = True
        # Scalp 10-20 Inion electrode 'I' guard (only when >=8 EEG channels present and not explicitly ECG in channels.tsv)
        if raw_name == "I" and ch_copy.get("modality") == "ECG" and n_eeg_like >= 8 and btype not in ("ECG", "EKG"):
            ch_copy["modality"] = "EEG"
            changed = True
        new_per_ch.append(ch_copy)

    if not changed:
        return dec, False

    dec_copy = copy.copy(dec)
    qc_copy = dict(qc)
    qc_copy["per_channel"] = new_per_ch
    dec_copy["signal_qc"] = qc_copy
    dec_copy["modalities_detected"] = sorted({str(c["modality"]) for c in new_per_ch})
    return dec_copy, True


def _compact_decoded_entry(
    rel_path: str,
    url: str,
    role: str,
    dec: Dict[str, Any],
    parity: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    qc = dec.get("signal_qc") if isinstance(dec.get("signal_qc"), dict) else None
    ch_names = dec.get("channel_names") or []
    entry: Dict[str, Any] = {
        "path": rel_path,
        "url": url,
        "role": role,
        "ok": bool(dec.get("ok")),
        "format": dec.get("format"),
        "file_bytes": int(dec.get("file_bytes") or 0),
        "sha256": str(dec.get("sha256") or ""),
        "n_channels": int(dec.get("n_channels") or 0),
        "channel_names": list(ch_names[:128]),
        "channel_names_truncated": len(ch_names) > 128,
        "sampling_rate_hz": dec.get("sampling_rate_hz"),
        "n_samples": int(dec.get("n_samples") or 0),
        "duration_sec": dec.get("duration_sec"),
        "modalities_detected": list(dec.get("modalities_detected") or []),
        "warnings": list(dec.get("warnings") or []),
        "error": dec.get("error"),
    }
    if qc is not None:
        entry["qc_status"] = qc.get("qc_status")
        entry["nan_inf_frac"] = qc.get("nan_inf_frac")
        entry["flatline_count"] = len(qc.get("flatline_channels") or [])
        entry["all_zero_count"] = len(qc.get("all_zero_channels") or [])
        entry["clipped_frac"] = qc.get("clipped_frac")
        entry["int24_min_sentinel_detected"] = bool(qc.get("int24_min_sentinel_detected", False))
        entry["rms_median"] = qc.get("rms_median")
        entry["non_trivial_channels_count"] = int(qc.get("non_trivial_channels_count") or 0)
    if parity is not None:
        entry["metadata_parity"] = parity
    if extra:
        entry.update(extra)
    return entry


# ---------------------------------------------------------------------------
# Per-Dataset Live Audit Worker
# ---------------------------------------------------------------------------


def process_dataset(
    row: Dict[str, Any],
    *,
    store: ReceiptStore,
    giant_sem: threading.Semaphore,
    min_free_gb: float = 30.0,
) -> Dict[str, Any]:
    global_id = str(row["global_id"])
    dataset_id = str(row["dataset_id"])
    ds_id = str(row["openneuro_ds_id"])
    source_track = str(row["source_track"])
    rec_mode = str(row.get("recommended_download_mode") or "full_planned")
    planned_total_bytes = int(row.get("planned_total_bytes") or 0)
    notes: List[str] = []

    # 0. Ethically skip README-conflict datasets (ds005385, ds008878)
    if row.get("skip_waveform_download_recommended") or ds_id in README_CONFLICT_SKIP_IDS:
        free_gb = check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=min_free_gb)
        receipt = {
            "global_id": global_id,
            "dataset_id": dataset_id,
            "openneuro_ds_id": ds_id,
            "source_track": source_track,
            "live_status": "SKIPPED_LICENSE_OR_README_CONFLICT",
            "verified_utc": utc_now_iso(),
            "download_mode": "skipped_readme_conflict",
            "s3_fallback_latest_used": False,
            "files_attempted": 0,
            "files_downloaded": 0,
            "bytes_downloaded": 0,
            "decoded_files": [],
            "signal_qc_summary": None,
            "l4_sync_result": None,
            "companion_qc_summary": None,
            "tmp_cleanup_ok": True,
            "h_free_gb_after": free_gb,
            "peak_tmp_bytes": 0,
            "notes": [str(row.get("skip_reason") or "README/license restriction; raw waveform download skipped ethically.")],
        }
        return store.append(receipt)

    # Gate giant datasets (>800 MiB actual plan) dynamically so normal datasets are NEVER starved!
    sess = _get_session()
    safe_ds_id = sanitize_id(f"{ds_id}_{dataset_id}" if dataset_id != ds_id else ds_id)

    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    s3_fallback_used = False
    download_mode = rec_mode
    decoded_files_out: List[Dict[str, Any]] = []
    decoded_main_raw: List[Dict[str, Any]] = []
    decoded_main_typed: List[Dict[str, Any]] = []
    main_dec_by_path: Dict[str, Dict[str, Any]] = {}
    main_dec_typed_by_path: Dict[str, Dict[str, Any]] = {}
    bids_physio_pairs_raw: List[Dict[str, Any]] = []
    bids_physio_pairs_typed: List[Dict[str, Any]] = []
    parity_list: List[Dict[str, Any]] = []
    dl_errors: List[str] = []
    any_bids_typing_used = False
    physio_attempted = 0
    physio_failed = 0
    companion_decoded_ok = 0
    companion_failed = 0
    participants_qc: Optional[Dict[str, Any]] = None
    events_qc: Optional[Dict[str, Any]] = None
    phenotype_qcs: List[Dict[str, Any]] = []
    eeg_json_count = 0
    channels_tsv_count = 0
    empty_eeg_confirmed = False

    def _run_inside_workspace() -> Tuple[bool, float, int]:
        nonlocal files_attempted, files_downloaded, bytes_downloaded, s3_fallback_used
        nonlocal download_mode, any_bids_typing_used, physio_attempted, physio_failed
        nonlocal companion_decoded_ok, companion_failed, participants_qc, events_qc
        nonlocal eeg_json_count, channels_tsv_count, empty_eeg_confirmed

        # Explicit disk space guard before workspace creation
        check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=min_free_gb)

        with SafeTempWorkspace("openneuro", safe_ds_id, temp_root=TEMP_ROOT, min_free_gb=min_free_gb) as ws:
            # 1. Build active download file plan
            if row.get("needs_s3_list"):
                download_mode = "s3_list_stratified"
                plan, disc_notes = _discover_s3_plan(
                    ds_id,
                    preferred_modality=str(row.get("primary_modality") or "EEG"),
                    max_budget_bytes=350 * 1024 * 1024,
                    hard_single_cap_bytes=3000 * 1024 * 1024,
                    session=sess,
                )
                notes.extend(disc_notes)
            elif row.get("empty_eeg_scope"):
                download_mode = "metadata_only_empty_eeg"
                plan = list(row.get("planned_files") or [])
                # Verify against live S3 whether latest snapshot still has zero raw EEG files
                s3_chk_plan, s3_chk_notes = _discover_s3_plan(
                    ds_id,
                    preferred_modality="EEG",
                    max_budget_bytes=350 * 1024 * 1024,
                    hard_single_cap_bytes=1500 * 1024 * 1024,
                    session=sess,
                )
                has_live_sig = any(pf["role"] in ("eeg_main", "signal_main") for pf in s3_chk_plan)
                if has_live_sig:
                    plan = s3_chk_plan
                    s3_fallback_used = True
                    download_mode = "s3_fallback_live_eeg_found"
                    notes.append("empty_eeg_scope_in_frozen_tree_but_live_s3_has_eeg")
                else:
                    empty_eeg_confirmed = True
                    notes.append("empty_eeg_scope_confirmed_on_live_s3")
            else:
                plan = list(row.get("planned_files") or [])
                if row.get("exceeds_1500mb_min_recording"):
                    download_mode = "single_smallest_over_1500mb"
                elif row.get("recommended_download_mode") == "single_smallest_recording":
                    download_mode = "single_smallest_recording"
                else:
                    download_mode = "stratified_planned_files"

            def _download_plan(file_plan: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
                nonlocal files_attempted, files_downloaded, bytes_downloaded
                plan_bytes_est = sum(int(pf.get("bytes") or 0) for pf in file_plan)
                use_giant_gate = plan_bytes_est > 800 * 1024 * 1024
                if use_giant_gate:
                    giant_sem.acquire()
                try:
                    dl_map: Dict[str, Dict[str, Any]] = {}
                    for pf in file_plan:
                        rel_p = str(pf["path"]).lstrip("/")
                        role = str(pf.get("role") or "unknown")
                        est_b = int(pf.get("bytes") or 0)
                        # Generous per-file cap up to 4.5 GiB for verified single smallest files (max in manifest is 3.83 GiB)
                        per_file_cap = min(4600 * 1024 * 1024, max(500 * 1024 * 1024, int(est_b * 1.25) + 25 * 1024 * 1024))
                        url = _s3_object_url(ds_id, rel_p)
                        dest = ws.safe_path(rel_p)
                        files_attempted += 1
                        dl = download_file(
                            url,
                            dest,
                            max_bytes=per_file_cap,
                            timeout=120.0,
                            retries=3,
                            session=sess,
                        )
                        # Guard against silent truncated TCP streams from S3 (bytes < actual Content-Length)
                        if dl["ok"] and est_b > 0 and int(dl["bytes_downloaded"]) < int(est_b * 0.999):
                            hp = http_head_probe(url, timeout=30.0, retries=2, session=sess)
                            cl_real = hp.get("content_length") if hp.get("ok") else None
                            if isinstance(cl_real, int) and cl_real > int(dl["bytes_downloaded"]):
                                for _retry in range(2):
                                    time.sleep(1.5)
                                    dl2 = download_file(
                                        url,
                                        dest,
                                        max_bytes=per_file_cap,
                                        timeout=120.0,
                                        retries=2,
                                        session=sess,
                                    )
                                    dl = dl2
                                    if dl["ok"] and int(dl["bytes_downloaded"]) >= cl_real:
                                        break
                                if dl["ok"] and int(dl["bytes_downloaded"]) < cl_real:
                                    dl["ok"] = False
                                    dl["error"] = f"Incomplete HTTP stream: got {dl['bytes_downloaded']} B < Content-Length {cl_real} B"
                        dl["role"] = role
                        dl["rel_path"] = rel_p
                        dl["local_path"] = dest
                        dl_map[rel_p] = dl
                        if dl["ok"]:
                            files_downloaded += 1
                            bytes_downloaded += int(dl["bytes_downloaded"])
                        else:
                            dl_errors.append(f"{rel_p}:{dl.get('error')}")
                    return dl_map
                finally:
                    if use_giant_gate:
                        giant_sem.release()

            downloaded = _download_plan(plan)

            # 2. S3 Latest Fallback if pinned snapshot paths 404'd!
            main_entries = [pf for pf in plan if pf.get("role") in ("eeg_main", "signal_main")]
            if main_entries and not row.get("needs_s3_list"):
                # Check if ALL main recordings (or their required .eeg/.fdt binary companions) returned 404
                any_main_usable = False
                any_404 = False
                for mf in main_entries:
                    mp = str(mf["path"]).lstrip("/")
                    md = downloaded.get(mp)
                    if md and md.get("status_code") == 404:
                        any_404 = True
                    if md and md.get("ok"):
                        # Check required binary companion for .vhdr/.set
                        stem = mp.rsplit(".", 1)[0]
                        if mp.lower().endswith(".vhdr"):
                            comp_ok = any(
                                k.lower() == (stem + ".eeg").lower() and v.get("ok")
                                for k, v in downloaded.items()
                            )
                            comp_404 = any(
                                k.lower() == (stem + ".eeg").lower() and v.get("status_code") == 404
                                for k, v in downloaded.items()
                            )
                            if comp_404:
                                any_404 = True
                            if comp_ok:
                                any_main_usable = True
                        elif mp.lower().endswith(".set"):
                            fdt_planned = [k for k in downloaded if k.lower() == (stem + ".fdt").lower()]
                            if fdt_planned:
                                if downloaded[fdt_planned[0]].get("ok"):
                                    any_main_usable = True
                                elif downloaded[fdt_planned[0]].get("status_code") == 404:
                                    any_404 = True
                            else:
                                any_main_usable = True
                        else:
                            any_main_usable = True

                if (not any_main_usable) and any_404:
                    fb_plan, fb_notes = _discover_s3_plan(
                        ds_id,
                        preferred_modality=str(row.get("primary_modality") or "EEG"),
                        max_budget_bytes=350 * 1024 * 1024,
                        hard_single_cap_bytes=4500 * 1024 * 1024,
                        session=sess,
                    )
                    notes.extend(fb_notes)
                    if fb_plan:
                        s3_fallback_used = True
                        notes.append("pinned_snapshot_404_fallback_to_s3_latest")
                        # Filter out already-ok files to avoid duplicate download
                        new_fb = [pf for pf in fb_plan if not (downloaded.get(str(pf["path"]).lstrip("/"), {}).get("ok"))]
                        if new_fb:
                            fb_dl = _download_plan(new_fb)
                            downloaded.update(fb_dl)
                        plan = list(plan) + [pf for pf in fb_plan if pf["path"] not in {x["path"] for x in plan}]

            # 3. Parse downloaded JSON sidecars & channels.tsv
            json_sidecars: Dict[str, Dict[str, Any]] = {}
            physio_jsons: Dict[str, Dict[str, Any]] = {}
            channels_tsvs: Dict[str, Dict[str, Any]] = {}

            for rel_p, dl in downloaded.items():
                if not dl.get("ok"):
                    continue
                role = dl["role"]
                lp = dl["local_path"]
                if role in ("eeg_json", "signal_json"):
                    obj, jerr = _load_json_safe(lp)
                    if obj is not None:
                        json_sidecars[rel_p] = obj
                        eeg_json_count += 1
                    else:
                        notes.append(f"json_parse_err:{rel_p}:{jerr}")
                elif role == "linked_physio_json":
                    obj, jerr = _load_json_safe(lp)
                    if obj is not None:
                        physio_jsons[rel_p] = obj
                    else:
                        notes.append(f"physio_json_parse_err:{rel_p}:{jerr}")
                elif role == "channels_tsv":
                    cinfo = _parse_channels_tsv_with_names(lp)
                    channels_tsvs[rel_p] = cinfo
                    if cinfo.get("ok"):
                        channels_tsv_count += 1

            # 4. Decode every downloaded main waveform file + cross-check metadata parity
            main_dl_items = [
                (rel_p, dl)
                for rel_p, dl in downloaded.items()
                if dl.get("role") in ("eeg_main", "signal_main")
            ]

            for rel_p, dl in main_dl_items:
                url = dl["url"]
                if not dl.get("ok"):
                    # Only emit failure entry if we didn't succeed via S3 fallback on another main file, or always emit transparently
                    decoded_files_out.append(
                        {
                            "path": rel_p,
                            "url": url,
                            "role": dl["role"],
                            "ok": False,
                            "format": Path(rel_p).suffix.lstrip(".").upper() or "UNKNOWN",
                            "file_bytes": 0,
                            "sha256": "",
                            "n_channels": 0,
                            "channel_names": [],
                            "sampling_rate_hz": None,
                            "n_samples": 0,
                            "duration_sec": None,
                            "modalities_detected": [],
                            "warnings": [],
                            "error": f"download_failed:{dl.get('error')}",
                        }
                    )
                    continue

                lp = dl["local_path"]
                # Match BIDS sidecars
                m_json_path = match_bids_sidecar(rel_p, list(json_sidecars.keys()))
                m_json_obj = json_sidecars.get(m_json_path) if m_json_path else None
                m_ch_path = match_bids_sidecar(rel_p, list(channels_tsvs.keys()))
                m_ch_info = channels_tsvs.get(m_ch_path) if m_ch_path else None

                if rel_p.lower().endswith(".meg4"):
                    # Find sibling .res4
                    res4_dl = next(
                        (v for k, v in downloaded.items() if v.get("role") == "ctf_res4" and v.get("ok") and Path(k).parent == Path(rel_p).parent),
                        None,
                    )
                    dec = decode_ctf_meg(
                        lp,
                        res4_path=res4_dl["local_path"] if res4_dl else None,
                        channels_tsv_info=m_ch_info,
                        meg_json=m_json_obj,
                    )
                else:
                    dec = bd.decode_any(lp)

                # If BrainVision / EEGLAB and .eeg / .fdt companion failed download, ensure error is clear
                parity = _compute_metadata_parity(rel_p, dec, m_json_obj, m_json_path, m_ch_info, m_ch_path)
                parity_list.append(parity)

                dec_typed, used_typing = _apply_bids_channels_tsv_typing(dec, m_ch_info)
                if used_typing:
                    any_bids_typing_used = True

                decoded_main_raw.append(dec)
                decoded_main_typed.append(dec_typed)
                main_dec_by_path[rel_p] = dec
                main_dec_typed_by_path[rel_p] = dec_typed

                decoded_files_out.append(
                    _compact_decoded_entry(
                        rel_p,
                        url,
                        dl["role"],
                        dec,
                        parity=parity,
                        extra={
                            "bids_typed_modalities": list(dec_typed.get("modalities_detected") or []) if used_typing else None,
                        },
                    )
                )

            # 5. Decode linked BIDS *_physio.tsv(.gz) & pair with parent EEG for Path B L4 verification
            physio_dl_items = [
                (rel_p, dl)
                for rel_p, dl in downloaded.items()
                if dl.get("role") == "linked_physio_data"
            ]
            for rel_p, dl in physio_dl_items:
                physio_attempted += 1
                if not dl.get("ok"):
                    physio_failed += 1
                    decoded_files_out.append(
                        {
                            "path": rel_p,
                            "url": dl["url"],
                            "role": "linked_physio_data",
                            "ok": False,
                            "format": "BIDS_PHYSIO_TSV",
                            "file_bytes": 0,
                            "sha256": "",
                            "n_channels": 0,
                            "channel_names": [],
                            "sampling_rate_hz": None,
                            "n_samples": 0,
                            "duration_sec": None,
                            "modalities_detected": [],
                            "warnings": [],
                            "error": f"download_failed:{dl.get('error')}",
                        }
                    )
                    continue

                m_pjson_path = match_bids_sidecar(rel_p, list(physio_jsons.keys()))
                m_pjson_obj = physio_jsons.get(m_pjson_path) if m_pjson_path else None
                p_dec = bd.decode_tabular_or_text(dl["local_path"], sidecar_json=m_pjson_obj)
                if not p_dec.get("ok"):
                    physio_failed += 1

                decoded_files_out.append(
                    _compact_decoded_entry(
                        rel_p,
                        dl["url"],
                        "linked_physio_data",
                        p_dec,
                        extra={
                            "sidecar_path": m_pjson_path,
                            "start_time": (m_pjson_obj or {}).get("StartTime") if isinstance(m_pjson_obj, dict) else None,
                        },
                    )
                )

                # Match parent EEG recording in same directory & matching sub/ses/task/run entities
                p_dir = Path(rel_p).parent.as_posix()
                p_ents = _parse_bids_entities(rel_p)
                parent_path: Optional[str] = None
                for mp in main_dec_by_path:
                    if Path(mp).parent.as_posix() != p_dir:
                        continue
                    m_ents = _parse_bids_entities(mp)
                    if all(m_ents.get(k) == p_ents.get(k) for k in ("sub", "ses", "task", "run") if k in m_ents and k in p_ents):
                        parent_path = mp
                        break
                if parent_path is None and len(main_dec_by_path) == 1:
                    parent_path = next(iter(main_dec_by_path.keys()))

                if parent_path is not None:
                    bids_physio_pairs_raw.append(
                        {
                            "primary": main_dec_by_path[parent_path],
                            "physio": p_dec,
                            "physio_json": m_pjson_obj or {},
                            "primary_start_time": 0.0,
                        }
                    )
                    bids_physio_pairs_typed.append(
                        {
                            "primary": main_dec_typed_by_path[parent_path],
                            "physio": p_dec,
                            "physio_json": m_pjson_obj or {},
                            "primary_start_time": 0.0,
                        }
                    )

            # 6. Decode companion tabular files (participants.tsv, events.tsv, phenotype/*.tsv)
            for rel_p, dl in downloaded.items():
                role = dl.get("role")
                if role not in ("companion_participants", "companion_events", "companion_phenotype"):
                    continue
                if not dl.get("ok"):
                    companion_failed += 1
                    continue
                c_dec = bd.decode_tabular_or_text(dl["local_path"])
                tqc = (c_dec.get("metadata") or {}).get("tabular_qc") or {}
                comp_summary = {
                    "path": rel_p,
                    "url": dl["url"],
                    "ok": bool(c_dec.get("ok")),
                    "file_bytes": int(c_dec.get("file_bytes") or 0),
                    "sha256": str(c_dec.get("sha256") or ""),
                    "encoding": tqc.get("encoding"),
                    "n_rows": tqc.get("n_rows"),
                    "n_cols": tqc.get("n_cols"),
                    "column_names": (tqc.get("column_names") or [])[:40],
                    "missingness_rate": tqc.get("missingness_rate"),
                    "error": c_dec.get("error"),
                }
                if c_dec.get("ok"):
                    companion_decoded_ok += 1
                else:
                    companion_failed += 1
                if role == "companion_participants" and participants_qc is None:
                    participants_qc = comp_summary
                elif role == "companion_events" and events_qc is None:
                    events_qc = comp_summary
                elif role == "companion_phenotype":
                    phenotype_qcs.append(comp_summary)

            ws.update_peak_bytes()

        # Exited SafeTempWorkspace -> workspace has been deleted & verified!
        return (
            bool(ws.cleanup_stats["deleted_ok"]),
            float(ws.cleanup_stats["h_free_gb_after"]),
            int(ws.cleanup_stats["peak_bytes"]),
        )

    tmp_cleanup_ok, h_free_after, peak_bytes = _run_inside_workspace()

    # 7. Run strict L4 waveform sync verification (both raw binary header & BIDS channels.tsv typed)
    l4_raw = bd.verify_l4_waveform_sync(decoded_main_raw, bids_physio_pairs=bids_physio_pairs_raw or None)
    if any_bids_typing_used:
        l4_typed = bd.verify_l4_waveform_sync(decoded_main_typed, bids_physio_pairs=bids_physio_pairs_typed or None)
        # Authoritative BIDS channels.tsv typing takes precedence (fixes both generic names & regex false positives like sEEG LAT1->EMG)
        l4_result = dict(l4_typed)
        l4_result["l4_raw_header_only"] = bool(l4_raw.get("l4_verified"))
        l4_result["bids_channels_tsv_typing_used"] = bool(
            (bool(l4_typed.get("l4_verified")) != bool(l4_raw.get("l4_verified")))
            or (set(l4_typed.get("verified_modalities") or []) != set(l4_raw.get("verified_modalities") or []))
        )
    else:
        l4_result = dict(l4_raw)
        l4_result["l4_raw_header_only"] = bool(l4_raw.get("l4_verified"))
        l4_result["bids_channels_tsv_typing_used"] = False

    # 8. Build signal_qc_summary & companion_qc_summary (use authoritative typed modalities when BIDS channels.tsv applied)
    ok_mains = [d for d in decoded_main_typed if d.get("ok")]
    # Count main entries from decoded_files_out with role in eeg_main/signal_main
    main_out_entries = [e for e in decoded_files_out if e.get("role") in ("eeg_main", "signal_main")]
    # If S3 fallback succeeded after initial 404s, evaluate waveforms on the active downloaded/attempted set
    if s3_fallback_used:
        ok_main_entries = [e for e in main_out_entries if e.get("ok")]
        fail_main_entries = [e for e in main_out_entries if not e.get("ok") and not str(e.get("error") or "").startswith("download_failed:HTTP 404")]
    else:
        ok_main_entries = [e for e in main_out_entries if e.get("ok")]
        fail_main_entries = [e for e in main_out_entries if not e.get("ok")]

    qc_severity = {
        "clean": 0,
        "minor_warnings": 1,
        "severe_artifacts": 2,
        "unusable_empty_or_corrupt": 3,
    }
    qc_status_counts: Dict[str, int] = {}
    worst_qc_status: Optional[str] = None
    max_nan = 0.0
    max_clip = 0.0
    total_flat = 0
    total_active_channels = 0
    any_zero = False
    any_int24 = False
    any_non_trivial = False
    formats_union: Set[str] = set()
    mods_union: Set[str] = set()
    fs_vals: Set[float] = set()
    dur_vals: List[float] = []
    nch_vals: Set[int] = set()
    all_warnings: List[str] = []

    for d in ok_mains:
        qc = d.get("signal_qc") or {}
        st = str(qc.get("qc_status") or "unknown")
        qc_status_counts[st] = qc_status_counts.get(st, 0) + 1
        if worst_qc_status is None or qc_severity.get(st, -1) > qc_severity.get(worst_qc_status, -1):
            worst_qc_status = st
        nf = _safe_float(qc.get("nan_inf_frac")) or 0.0
        cf = _safe_float(qc.get("clipped_frac")) or 0.0
        max_nan = max(max_nan, nf)
        max_clip = max(max_clip, cf)
        total_flat += len(qc.get("flatline_channels") or [])
        nt_cnt = int(qc.get("non_trivial_channels_count") or 0)
        total_active_channels += nt_cnt
        if qc.get("all_zero_channels"):
            any_zero = True
        if qc.get("int24_min_sentinel_detected"):
            any_int24 = True
        if nt_cnt > 0:
            any_non_trivial = True
        if d.get("format"):
            formats_union.add(str(d["format"]))
        for m in d.get("modalities_detected") or []:
            mods_union.add(str(m))
        if d.get("sampling_rate_hz") is not None:
            fs_vals.add(float(d["sampling_rate_hz"]))
        if d.get("duration_sec") is not None:
            dur_vals.append(round(float(d["duration_sec"]), 3))
        if d.get("n_channels"):
            nch_vals.add(int(d["n_channels"]))
        for w in d.get("warnings") or []:
            all_warnings.append(str(w))

    # Also include BIDS-typed modalities and decoded physio modalities/formats cleanly
    for e in decoded_files_out:
        if e.get("ok") and e.get("role") == "linked_physio_data":
            if e.get("format"):
                formats_union.add(str(e["format"]))
            for m in e.get("modalities_detected") or []:
                mods_union.add(str(m))
            st_p = e.get("qc_status")
            if st_p and (worst_qc_status is None or qc_severity.get(str(st_p), -1) > qc_severity.get(worst_qc_status, -1)):
                worst_qc_status = str(st_p)
            nf_p = _safe_float(e.get("nan_inf_frac"))
            if nf_p is not None:
                max_nan = max(max_nan, nf_p)
    if l4_result.get("l4_verified"):
        for m in l4_result.get("verified_modalities") or []:
            mods_union.add(str(m))

    fs_mm = sum(1 for p in parity_list if p.get("fs_mismatch"))
    ch_mm = sum(1 for p in parity_list if p.get("ch_count_mismatch"))
    dur_mm = sum(1 for p in parity_list if p.get("dur_mismatch"))
    any_parity_mismatch = (fs_mm + ch_mm + dur_mm) > 0

    signal_qc_summary: Optional[Dict[str, Any]] = None
    if main_out_entries or ok_mains:
        signal_qc_summary = {
            "n_waveforms_attempted": len(main_out_entries),
            "n_waveforms_decoded_ok": len(ok_main_entries),
            "n_waveforms_failed": len(fail_main_entries),
            "worst_qc_status": worst_qc_status,
            "qc_statuses": qc_status_counts,
            "formats_decoded": sorted(formats_union),
            "modalities_decoded": sorted(mods_union),
            "modalities_detected_union": sorted(mods_union),
            "sampling_rates_hz": sorted(fs_vals),
            "sampling_rates_decoded_hz": sorted(fs_vals),
            "durations_decoded_sec": dur_vals,
            "total_duration_sec_decoded": round(sum(dur_vals), 3),
            "n_channels_decoded": sorted(nch_vals),
            "total_active_channels": total_active_channels,
            "any_nan_inf": max_nan > 0.0,
            "max_nan_inf_frac": round(max_nan, 6),
            "any_flatline": total_flat > 0,
            "total_flatline_channels": total_flat,
            "any_all_zero": any_zero,
            "any_clipped": max_clip > 0.0,
            "max_clipped_frac": round(max_clip, 6),
            "any_int24_min_sentinel": any_int24,
            "any_non_trivial_channels": any_non_trivial,
            "metadata_parity": {
                "n_checked": len(parity_list),
                "fs_mismatch_count": fs_mm,
                "ch_count_mismatch_count": ch_mm,
                "dur_mismatch_count": dur_mm,
                "any_mismatch": any_parity_mismatch,
            },
            "physio_attempted": physio_attempted,
            "physio_failed": physio_failed,
        }

    comp_rows_total = 0
    for c_obj in [participants_qc, events_qc, *phenotype_qcs]:
        if isinstance(c_obj, dict) and c_obj.get("ok") and isinstance(c_obj.get("n_rows"), int):
            comp_rows_total += c_obj["n_rows"]

    companion_qc_summary = {
        "companions_attempted": companion_decoded_ok + companion_failed,
        "companions_decoded_ok": companion_decoded_ok,
        "n_companion_files_decoded": companion_decoded_ok,
        "n_companion_files_failed": companion_failed,
        "total_rows_parsed": comp_rows_total,
        "eeg_json_count": eeg_json_count,
        "channels_tsv_count": channels_tsv_count,
        "participants_tsv": participants_qc,
        "events_tsv": events_qc,
        "phenotype_files": phenotype_qcs,
        "metadata_parity_summary": {
            "n_checked": len(parity_list),
            "fs_mismatch_count": fs_mm,
            "ch_count_mismatch_count": ch_mm,
            "dur_mismatch_count": dur_mm,
        },
    }

    # 9. Honest live_status classification
    if empty_eeg_confirmed:
        live_status = "EMPTY_OR_NO_WAVEFORM"
    elif len(main_out_entries) == 0:
        live_status = "EMPTY_OR_NO_WAVEFORM"
        notes.append("no_waveform_files_found_on_s3")
    elif len(ok_main_entries) == 0:
        # Distinguish network/download block vs corrupt/unreadable binary
        downloaded_any_main = len(decoded_main_raw) > 0
        if downloaded_any_main:
            live_status = "FAIL_CORRUPT_OR_UNREADABLE"
        else:
            live_status = "BLOCKED_NET_OR_PORTAL"
    elif not any_non_trivial:
        live_status = "FAIL_CORRUPT_OR_UNREADABLE"
        notes.append("all_decoded_waveforms_have_zero_non_trivial_channels")
    else:
        caveat_reasons: List[str] = []
        if len(fail_main_entries) > 0:
            caveat_reasons.append(f"partial_waveform_failures:{len(fail_main_entries)}")
        if any(st != "clean" for st in qc_status_counts) or worst_qc_status in ("severe_artifacts", "unusable_empty_or_corrupt"):
            non_clean = sorted({st for st in qc_status_counts if st != "clean"} | ({worst_qc_status} if worst_qc_status in ("severe_artifacts", "unusable_empty_or_corrupt") else set()))
            caveat_reasons.append(f"non_clean_qc:{non_clean}")
        if any_int24:
            caveat_reasons.append("int24_min_sentinel_detected")
        if any_parity_mismatch:
            caveat_reasons.append(f"metadata_parity_mismatch:fs={fs_mm},ch={ch_mm},dur={dur_mm}")
        if s3_fallback_used:
            caveat_reasons.append("s3_fallback_latest_used")
        if row.get("declared_derivative_only"):
            caveat_reasons.append("declared_derivative_only_eeg")
        if row.get("noncommercial_or_conflict_flag"):
            caveat_reasons.append("readme_license_conflict_caveat")
        if physio_failed > 0:
            caveat_reasons.append(f"linked_physio_failed:{physio_failed}")
        if all_warnings:
            caveat_reasons.append(f"decoder_warnings:{all_warnings[:5]}")

        if caveat_reasons:
            live_status = "PASS_WITH_CAVEATS"
            notes.extend(caveat_reasons)
        else:
            live_status = "PASS_READY"

    if dl_errors:
        notes.append(f"dl_errors_sample:{dl_errors[:5]}")

    receipt = {
        "global_id": global_id,
        "dataset_id": dataset_id,
        "openneuro_ds_id": ds_id,
        "source_track": source_track,
        "live_status": live_status,
        "verified_utc": utc_now_iso(),
        "download_mode": download_mode,
        "s3_fallback_latest_used": s3_fallback_used,
        "files_attempted": int(files_attempted),
        "files_downloaded": int(files_downloaded),
        "bytes_downloaded": int(bytes_downloaded),
        "decoded_files": decoded_files_out,
        "signal_qc_summary": signal_qc_summary,
        "l4_sync_result": l4_result if (main_out_entries or bids_physio_pairs_raw) else None,
        "companion_qc_summary": companion_qc_summary,
        "tmp_cleanup_ok": bool(tmp_cleanup_ok),
        "h_free_gb_after": float(h_free_after),
        "peak_tmp_bytes": int(peak_bytes),
        "notes": notes,
    }
    return store.append(receipt)


# ---------------------------------------------------------------------------
# Main Runner
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description="Track 3 OpenNeuro Live Download, Binary Decode & Cleanup Probe")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=SCRIPT_DIR / "manifests" / "track3_openneuro.jsonl",
        help="Path to manifests/track3_openneuro.jsonl",
    )
    parser.add_argument(
        "--receipts",
        type=Path,
        default=SCRIPT_DIR / "receipts" / "track3_openneuro.jsonl",
        help="Path to receipts/track3_openneuro.jsonl",
    )
    parser.add_argument("--workers", type=int, default=5, help="Parallel worker threads (4-6 recommended)")
    parser.add_argument("--max-giant-concurrent", type=int, default=1, help="Max concurrent giant (>800 MiB) datasets")
    parser.add_argument("--min-free-gb", type=float, default=30.0, help="H: free space safety floor (GB)")
    parser.add_argument("--only-ids", type=str, default="", help="Optional comma-separated ds_id or global_id subset")
    args = parser.parse_args()

    if not args.manifest.exists():
        print(f"ERROR: Manifest not found: {args.manifest}", file=sys.stderr)
        return 2

    rows: List[Dict[str, Any]] = []
    with args.manifest.open("r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s:
                rows.append(json.loads(s))

    if args.only_ids.strip():
        want = {x.strip() for x in args.only_ids.split(",") if x.strip()}
        rows = [r for r in rows if r["openneuro_ds_id"] in want or r["global_id"] in want or r["dataset_id"] in want]

    store = ReceiptStore(args.receipts)
    already_done = store.completed_ids()
    todo = [r for r in rows if r["global_id"] not in already_done]

    # Sort todo: smallest planned EEG first, then needs_s3_list, then giant >1500 MiB last
    todo.sort(key=lambda r: (2 if r.get("exceeds_1500mb_min_recording") else (1 if r.get("needs_s3_list") else 0), int(r.get("planned_total_bytes") or 0), r["openneuro_ds_id"]))

    free0 = check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=args.min_free_gb)
    print(
        f"[Track 3 OpenNeuro] Manifest={len(rows)} | AlreadyDone={len(already_done)} | Todo={len(todo)} | Workers={args.workers} | H_free={free0:.2f} GiB",
        flush=True,
    )

    if not todo:
        print("[Track 3 OpenNeuro] Nothing left to process (all target datasets already have receipts).", flush=True)
        return 0

    giant_sem = threading.Semaphore(max(1, args.max_giant_concurrent))
    t_start = time.monotonic()
    completed_this_run = 0
    total_bytes_this_run = 0
    status_counts: Dict[str, int] = {}
    l4_count = 0
    fatal_errors: List[str] = []
    disk_abort = threading.Event()
    stats_lock = threading.Lock()

    def _worker(r: Dict[str, Any]) -> Tuple[str, Optional[Dict[str, Any]], Optional[str]]:
        if disk_abort.is_set():
            return r["global_id"], None, "aborted_due_to_disk_guard"
        try:
            rec = process_dataset(
                r,
                store=store,
                giant_sem=giant_sem,
                min_free_gb=args.min_free_gb,
            )
            return r["global_id"], rec, None
        except DiskSpaceGuardError as exc:
            disk_abort.set()
            return r["global_id"], None, f"DISK_GUARD_ABORT:{exc}"
        except Exception as exc:
            return r["global_id"], None, f"UNHANDLED:{type(exc).__name__}:{exc}"

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(_worker, r) for r in todo]
        for fut in as_completed(futs):
            gid, rec, err = fut.result()
            with stats_lock:
                if err is not None:
                    fatal_errors.append(f"{gid}: {err}")
                    print(f"[ERROR] {gid}: {err}", file=sys.stderr, flush=True)
                    continue
                assert rec is not None
                completed_this_run += 1
                total_bytes_this_run += int(rec["bytes_downloaded"])
                st = rec["live_status"]
                status_counts[st] = status_counts.get(st, 0) + 1
                if isinstance(rec.get("l4_sync_result"), dict) and rec["l4_sync_result"].get("l4_verified"):
                    l4_count += 1
                total_done_now = len(already_done) + completed_this_run
                if completed_this_run % 10 == 0 or completed_this_run == len(todo):
                    elapsed = max(1e-3, time.monotonic() - t_start)
                    gb_dl = total_bytes_this_run / float(1024 ** 3)
                    rate_mb = (total_bytes_this_run / float(1024 ** 2)) / elapsed
                    print(
                        f"[PROGRESS] {total_done_now}/{len(rows)} (+{completed_this_run}/{len(todo)}) | "
                        f"dl={gb_dl:.2f} GiB ({rate_mb:.1f} MiB/s) | elapsed={elapsed/60:.1f}m | "
                        f"H_free={rec['h_free_gb_after']:.2f} GiB | L4={l4_count} | statuses={status_counts}",
                        flush=True,
                    )

    # Clean up empty <LOCAL_TEMP_DIR>/mbs_verify_tmp/openneuro directory if completely empty
    track_tmp_dir = TEMP_ROOT / "openneuro"
    if track_tmp_dir.exists():
        try:
            leftover = list(track_tmp_dir.iterdir())
            if not leftover:
                track_tmp_dir.rmdir()
                print(f"[CLEANUP] Removed empty temp dir: {track_tmp_dir}", flush=True)
            else:
                print(f"[WARNING] Leftover items in {track_tmp_dir}: {[p.name for p in leftover]}", file=sys.stderr, flush=True)
        except OSError as exc:
            print(f"[WARNING] Could not remove {track_tmp_dir}: {exc}", file=sys.stderr, flush=True)

    elapsed_all = time.monotonic() - t_start
    print(
        f"[DONE] Completed={completed_this_run}/{len(todo)} (store total={store.count()}/{len(rows)}) | "
        f"fatal_errors={len(fatal_errors)} | elapsed={elapsed_all/60:.2f}m | statuses={status_counts}",
        flush=True,
    )
    if fatal_errors:
        for fe in fatal_errors[:20]:
            print(f"  FATAL: {fe}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
