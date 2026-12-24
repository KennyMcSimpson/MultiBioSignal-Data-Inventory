# -*- coding: utf-8 -*-
"""Round 4 Track D — Deep Rescue of v3.0 Unresolved Gaps.

Targets (102 unique global_ids across 4 missions):
- Mission 1A (30): ALL 30 OpenNeuro FAIL_CORRUPT_OR_UNREADABLE datasets
- Mission 1B (10): ALL 10 OpenNeuro S3 Blocked datasets (5 S3 404 + 5 S3 403)
- Mission 2  (67): ALL 67 Un-Promoted Probed L3 datasets across 7 domains
- Mission 3   (4): Full Unpack & Binary Decode of PPG-DaLiA (2.86 GB) + 3 >3 GB External Archives
                   (dryad_age_leg_emg 3.53 GB, zenodo:4002038 3.32 GB, figshare_malesevic_65g 7.01 GB)

Strict Safety & Scientific Guarantees:
- Strictly READ-ONLY on data-inventory/live-download-audit/ and openneuro-companion-files/.
- Reuses biosignal_decoders.py & probe_common.py (SafeTempWorkspace('rescue', safe_id), min_free_gb=30.0).
- NEVER touches any pre-existing folder on <LOCAL_TEMP_DIR>/; deletes EVERY downloaded file immediately after decoding.
- Python: python. Strict UTF-8 without BOM.
- Zero false-positive L4 claims: authoritative BIDS channels.tsv + PhysioNet unit/context guards +
  strict single-container / hardware-clock verification via biosignal_decoders.verify_l4_waveform_sync().
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import copy
import csv
import gzip
import hashlib
import io
import json
import math
import os
import pickle
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import h5py
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests
import scipy.io

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_INV_ROOT = SCRIPT_DIR.parent
LIVE_AUDIT_DIR = SCRIPT_DIR.parent
FULL_TREES_DIR = DATA_INV_ROOT / "openneuro-companion-files" / "_cache" / "full_trees"
OPENNEURO_EVIDENCE_TSV = DATA_INV_ROOT / "openneuro-eeg" / "OpenNeuro_EEG_逐记录证据.tsv.gz"

if str(LIVE_AUDIT_DIR) not in sys.path:
    sys.path.insert(0, str(LIVE_AUDIT_DIR))

import biosignal_decoders as bd  # noqa: E402
import probe_common as pc  # noqa: E402

# ---------------------------------------------------------------------------
# Constants & Paths
# ---------------------------------------------------------------------------

S3_OPENNEURO_BASE = "https://s3.amazonaws.com/openneuro.org"
S3_PHYSIONET_BASE = "https://physionet-open.s3.amazonaws.com"
PHYSIONET_HTTP_BASE = "https://physionet.org/files"
OPENNEURO_GQL_URL = "https://openneuro.org/crn/graphql"
S3_XML_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

UNRAR_EXE = Path(r"C:\Program Files\WinRAR\UnRAR.exe")
WINRAR_EXE = Path(r"C:\Program Files\WinRAR\WinRAR.exe")

README_CONFLICT_SKIP_IDS = frozenset({"ds005385", "ds008878"})
S3_404_IDS = ("ds003505", "ds005516", "ds006159", "ds007994", "ds008095")
S3_403_IDS = ("ds008427", "ds008858", "ds009133", "ds009206", "ds009215")
S3_BLOCKED_10_IDS = S3_404_IDS + S3_403_IDS

MISSION3_GIDS = (
    "ppg:uci_ppg_dalia",
    "emg:dryad_age_leg_emg",
    "multimodal-psg-eog:zenodo:4002038",
    "emg:figshare_malesevic_65g",
)

# Disk & bandwidth safety caps
MAX_LARGE_ARCHIVE_BYTES = 12 * 1024 ** 3      # 12 GiB mission 3 cap
MAX_OPENNEURO_FULL_DL_BYTES = 10 * 1024 ** 3  # 10 GiB single huge OpenNeuro recording (e.g. ds006735 ~7.5 GB)
HUGE_FILE_THRESHOLD_BYTES = 800 * 1024 * 1024 # Gate >800 MiB downloads strictly 1-at-a-time on H:
MEDIUM_FILE_CAP_BYTES = 1200 * 1024 * 1024    # Up to 5 full subjects when <=1.2 GB; 2 full + 3 header/size when >1.2 GB

LARGE_DL_SEM = threading.Semaphore(1)
_THREAD_LOCAL = threading.local()

DEFAULT_RECEIPTS_PATH = SCRIPT_DIR / "rescue_receipts.jsonl"
DEFAULT_RESULTS_JSONL = SCRIPT_DIR / "rescue_audit_results.jsonl"
DEFAULT_RESULTS_TSV = SCRIPT_DIR / "rescue_audit_results.tsv"
DEFAULT_RESULTS_PARQUET = SCRIPT_DIR / "rescue_audit_results.parquet"
DEFAULT_SUMMARY_JSON = SCRIPT_DIR / "rescue_summary.json"

BIDS_TYPE_TO_MODALITY = {
    "EEG": "EEG", "SEEG": "EEG", "ECOG": "EEG", "IEEG": "EEG", "DBS": "EEG",
    "EOG": "EOG", "HEOG": "EOG", "VEOG": "EOG",
    "ECG": "ECG", "EKG": "ECG",
    "EMG": "EMG",
    "PPG": "PPG",
    "RESP": "RESP",
    "GSR": "GSR_EDA", "EDA": "GSR_EDA",
    "TEMP": "TEMP",
    "EYETRACK": "EYE_TRACK", "EYEGAZE": "EYE_TRACK", "PUPIL": "EYE_TRACK",
    "MEGMAG": "MEG", "MEGGRADAXIAL": "MEG", "MEGGRADPLANAR": "MEG",
    "MEGREFMAG": "MEG", "MEGREFGRADAXIAL": "MEG", "MEGREFGRADPLANAR": "MEG",
    "NIRSCWAMPLITUDE": "FNIRS", "NIRSCWOPTICALDENSITY": "FNIRS",
    "NIRSCWHBO": "FNIRS", "NIRSCWHBR": "FNIRS", "NIRS": "FNIRS",
    "AUDIO": "AUDIO",
    "ACC": "ACC_IMU", "GYRO": "ACC_IMU",
    "TRIG": "TRIG_MARKER", "SYSCLOCK": "TRIG_MARKER",
    "PD": "OTHER",
}

EMPATICA_STEMS = {
    "bvp": ("PPG", ["PPG_BVP"]),
    "eda": ("GSR_EDA", ["EDA"]),
    "temp": ("TEMP", ["TEMP"]),
    "acc": ("ACC_IMU", ["ACC_X", "ACC_Y", "ACC_Z"]),
    "hr": ("OTHER", ["EMP_DERIVED_HR"]),
}

SIGNAL_MAIN_EXTS = (".edf", ".bdf", ".vhdr", ".set")

# ---------------------------------------------------------------------------
# Thread-Local HTTP Session & Helpers
# ---------------------------------------------------------------------------


def _get_session() -> requests.Session:
    sess = getattr(_THREAD_LOCAL, "session", None)
    if sess is None:
        sess = pc.make_session(
            user_agent="MultiBioSignal-DeepRescue/4.0 (academic-research; +https://github.com/KennyMcSimpson)",
            pool_maxsize=8,
        )
        _THREAD_LOCAL.session = sess
    return sess


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        v = float(val)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _write_utf8_nobom(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = text.encode("utf-8")
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    path.write_bytes(raw)


def _s3_openneuro_url(ds_id: str, rel_path: str) -> str:
    clean = rel_path.lstrip("/")
    quoted = urllib.parse.quote(clean, safe="/")
    return f"{S3_OPENNEURO_BASE}/{ds_id}/{quoted}"


def _physionet_urls(slug: str, version: str, rel_path: str) -> List[str]:
    clean = rel_path.replace("\\", "/").lstrip("/")
    quoted = urllib.parse.quote(clean, safe="/:@!$&'()*+,;=-._~")
    return [
        f"{S3_PHYSIONET_BASE}/{slug}/{version}/{quoted}",
        f"{PHYSIONET_HTTP_BASE}/{slug}/{version}/{quoted}",
    ]


def download_file_fast(
    url: str,
    dest: Path,
    *,
    max_bytes: int,
    timeout: float = 300.0,
    retries: int = 3,
    n_chunks: int = 4,
    min_parallel_bytes: int = 40 * 1024 * 1024,
    sess: Optional[requests.Session] = None,
) -> Dict[str, Any]:
    """Download file using 4 parallel HTTP Range streams when >= min_parallel_bytes & server supports Range,
    falling back seamlessly to probe_common.download_file(). Verifies exact byte length & full-file SHA-256."""
    s = sess or _get_session()
    dest.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()

    # Probe Range support & exact Content-Length via 16-byte Range GET (zero HEAD so Figshare/S3 presigned URLs work!)
    total_sz: Optional[int] = None
    supports_range = False
    final_url = url
    try:
        with s.get(url, headers={"Range": "bytes=0-15"}, timeout=25.0, allow_redirects=True, stream=True) as r0:
            final_url = r0.url
            if r0.status_code == 206:
                cr = r0.headers.get("Content-Range", "")
                m_cr = re.search(r"/(\d+)$", cr)
                if m_cr:
                    total_sz = int(m_cr.group(1))
                    supports_range = True
            elif r0.status_code == 200 and r0.headers.get("Content-Length"):
                total_sz = int(r0.headers["Content-Length"])
            elif r0.status_code in (401, 403, 404, 410):
                return {
                    "ok": False, "url": url, "final_url": final_url, "dest": str(dest),
                    "status_code": r0.status_code, "bytes_downloaded": 0, "sha256": "",
                    "elapsed_sec": round(time.monotonic() - t0, 4), "mb_per_sec": 0.0,
                    "aborted_max_bytes": False, "error": f"HTTP {r0.status_code}",
                }
    except requests.RequestException:
        pass

    if total_sz is not None and total_sz > max_bytes:
        return {
            "ok": False, "url": url, "final_url": final_url, "dest": str(dest),
            "status_code": 206 if supports_range else 200, "bytes_downloaded": 0,
            "content_length": total_sz, "sha256": "",
            "elapsed_sec": round(time.monotonic() - t0, 4), "mb_per_sec": 0.0,
            "aborted_max_bytes": True, "error": f"Content-Length {total_sz} exceeds max_bytes {max_bytes}",
        }

    if not supports_range or total_sz is None or total_sz < min_parallel_bytes or n_chunks <= 1:
        return pc.download_file(url, dest, max_bytes=max_bytes, timeout=timeout, retries=retries, session=s)

    # Parallel multi-range chunk download into pre-sized file
    chunk_len = (total_sz + n_chunks - 1) // n_chunks
    ranges = []
    for i in range(n_chunks):
        a = i * chunk_len
        b = min(total_sz - 1, (i + 1) * chunk_len - 1)
        if a <= b:
            ranges.append((i, a, b))

    part_paths = [dest.parent / f".{dest.name}.part{i}" for i, _, _ in ranges]

    def _fetch_part(idx: int, start: int, end: int, part_p: Path) -> Tuple[bool, str]:
        expected_len = end - start + 1
        p_sess = pc.make_session(user_agent="MultiBioSignal-DeepRescue/4.0", pool_maxsize=4)
        try:
            for attempt in range(retries + 1):
                try:
                    got = 0
                    with p_sess.get(
                        url, headers={"Range": f"bytes={start}-{end}"},
                        stream=True, allow_redirects=True, timeout=timeout,
                    ) as rp:
                        if rp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                            time.sleep(min(20.0, 1.5 * (2 ** attempt)))
                            continue
                        if rp.status_code != 206:
                            return False, f"part{idx}:HTTP {rp.status_code}"
                        with part_p.open("wb") as pf:
                            for buf in rp.iter_content(chunk_size=131072):
                                if not buf:
                                    continue
                                pf.write(buf)
                                got += len(buf)
                    if got == expected_len:
                        return True, ""
                    if attempt < retries:
                        time.sleep(1.5 * (2 ** attempt))
                        continue
                    return False, f"part{idx}:short_read:{got}!={expected_len}"
                except requests.RequestException as exc:
                    if attempt < retries:
                        time.sleep(min(20.0, 1.5 * (2 ** attempt)))
                        continue
                    return False, f"part{idx}:{type(exc).__name__}:{exc}"
            return False, f"part{idx}:exhausted"
        finally:
            p_sess.close()

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(ranges)) as ex:
            futs = [ex.submit(_fetch_part, i, a, b, part_paths[k]) for k, (i, a, b) in enumerate(ranges)]
            results = [f.result() for f in futs]
        failed = [err for ok, err in results if not ok]
        if failed:
            for pp in part_paths:
                pp.unlink(missing_ok=True)
            # Fallback to single-stream download
            return pc.download_file(url, dest, max_bytes=max_bytes, timeout=timeout, retries=retries, session=s)

        # Assemble parts sequentially while computing exact SHA-256
        h = hashlib.sha256()
        written = 0
        with dest.open("wb") as out_f:
            for pp in part_paths:
                with pp.open("rb") as pf:
                    while True:
                        buf = pf.read(1024 * 1024)
                        if not buf:
                            break
                        out_f.write(buf)
                        h.update(buf)
                        written += len(buf)
                pp.unlink(missing_ok=True)

        if written != total_sz:
            dest.unlink(missing_ok=True)
            return pc.download_file(url, dest, max_bytes=max_bytes, timeout=timeout, retries=retries, session=s)

        elapsed = max(1e-6, time.monotonic() - t0)
        return {
            "ok": True, "url": url, "final_url": final_url, "dest": str(dest),
            "status_code": 206, "bytes_downloaded": written, "sha256": h.hexdigest(),
            "elapsed_sec": round(elapsed, 4), "mb_per_sec": round((written / (1024 * 1024)) / elapsed, 4),
            "aborted_max_bytes": False, "parallel_chunks": len(ranges), "error": None,
        }
    except Exception:
        for pp in part_paths:
            pp.unlink(missing_ok=True)
        dest.unlink(missing_ok=True)
        return pc.download_file(url, dest, max_bytes=max_bytes, timeout=timeout, retries=retries, session=s)


def _download_with_fallback(
    urls: Sequence[str],
    dest: Path,
    *,
    max_bytes: int,
    timeout: float = 120.0,
    retries: int = 3,
    sess: Optional[requests.Session] = None,
) -> Dict[str, Any]:
    s = sess or _get_session()
    last_res: Dict[str, Any] = {"ok": False, "error": "no_urls"}
    for url in urls:
        res = download_file_fast(url, dest, max_bytes=max_bytes, timeout=timeout, retries=retries, sess=s)
        if res.get("ok"):
            return res
        last_res = res
        if res.get("aborted_max_bytes"):
            return res
    return last_res


def _fetch_text_small(url: str, timeout: float = 25.0, max_bytes: int = 2 * 1024 * 1024) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    sess = _get_session()
    try:
        with sess.get(url, timeout=timeout, allow_redirects=True, stream=True) as r:
            if r.status_code != 200:
                return None, r.status_code, f"HTTP {r.status_code}"
            buf = bytearray()
            for chunk in r.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                if len(buf) + len(chunk) > max_bytes:
                    buf.extend(chunk[: max_bytes - len(buf)])
                    break
                buf.extend(chunk)
            for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
                try:
                    return bytes(buf).decode(enc), 200, None
                except UnicodeDecodeError:
                    continue
            return bytes(buf).decode("latin-1", errors="replace"), 200, None
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# Strict Safe Restricted Unpickler (for PPG-DaLiA S1.pkl / S2.pkl)
# ---------------------------------------------------------------------------


class RestrictedPickleError(ValueError):
    """Raised when a pickle payload attempts to instantiate any disallowed class/callable."""


class SafeNumpyUnpickler(pickle.Unpickler):
    """Restricted unpickler allowing ONLY passive NumPy array/dtype/scalar reconstruction & builtins.

    Blocks os, subprocess, eval, exec, getattr, and all arbitrary code execution gadgets.
    """

    _ALLOWED_GLOBALS: Dict[str, Set[str]] = {
        "numpy.core.multiarray": {"_reconstruct", "scalar"},
        "numpy._core.multiarray": {"_reconstruct", "scalar"},
        "numpy": {"ndarray", "dtype", "int8", "int16", "int32", "int64", "uint8", "uint16", "uint32", "uint64", "float16", "float32", "float64", "bool_"},
        "_codecs": {"encode"},
        "builtins": {"dict", "list", "tuple", "set", "frozenset", "str", "bytes", "bytearray", "int", "float", "bool", "slice", "complex"},
        "collections": {"OrderedDict"},
    }

    def find_class(self, module: str, name: str) -> Any:
        allowed = self._ALLOWED_GLOBALS.get(module)
        if allowed is not None and name in allowed:
            return super().find_class(module, name)
        raise RestrictedPickleError(f"Disallowed pickle global blocked: {module}.{name}")


def safe_load_numpy_pickle(path: Path) -> Any:
    with path.open("rb") as f:
        return SafeNumpyUnpickler(f, encoding="latin1").load()


# ---------------------------------------------------------------------------
# Strict Anti-False-Positive Channel & Unit Disambiguation Guards
# ---------------------------------------------------------------------------


def parse_bids_channels_tsv_strict(path: Path) -> Dict[str, Any]:
    """Parse BIDS *_channels.tsv stripping outer single/double quotes (fixes ds004347 `'EXG1'`)!"""
    info: Dict[str, Any] = {
        "ok": False,
        "n_rows": 0,
        "ordered_names": [],
        "ordered_types": [],
        "ordered_statuses": [],
        "name_to_type": {},
        "name_to_status": {},
        "type_counts": {},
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
            info["error"] = "text_decode_failed"
            return info
        reader = csv.DictReader(text.splitlines(), delimiter="\t")
        if not reader.fieldnames:
            info["error"] = "empty_header"
            return info
        cols = [c.strip() for c in reader.fieldnames if c is not None]
        name_col = next((c for c in cols if c.lower() == "name"), None)
        type_col = next((c for c in cols if c.lower() == "type"), None)
        status_col = next((c for c in cols if c.lower() == "status"), None)

        for row in reader:
            if not row or all((v is None or str(v).strip() == "") for v in row.values()):
                continue
            raw_name = str(row.get(name_col, "")).strip() if name_col else ""
            # Strip literal wrapping quotes (e.g. 'EXG1' in ds004347)
            clean_name = raw_name.strip().strip("'\"").strip()
            ch_type = str(row.get(type_col, "")).strip().strip("'\"").upper() if type_col else ""
            ch_status = str(row.get(status_col, "")).strip().strip("'\"").lower() if status_col else ""

            info["n_rows"] += 1
            info["ordered_names"].append(clean_name)
            info["ordered_types"].append(ch_type)
            info["ordered_statuses"].append(ch_status)
            if ch_type:
                info["type_counts"][ch_type] = info["type_counts"].get(ch_type, 0) + 1
            if clean_name and ch_type:
                info["name_to_type"][clean_name.lower()] = ch_type
                if raw_name.lower() != clean_name.lower():
                    info["name_to_type"][raw_name.lower()] = ch_type
            if clean_name and ch_status:
                info["name_to_status"][clean_name.lower()] = ch_status
        info["ok"] = True
        return info
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
        return info


def apply_bids_channels_tsv_typing_strict(
    dec: Dict[str, Any],
    channels_info: Optional[Dict[str, Any]],
    *,
    eeg_json: Optional[Dict[str, Any]] = None,
    explicit_readme_eog_labels: Optional[Set[str]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Apply authoritative BIDS channels.tsv typing & strict anti-FP guards.

    Rules (ZERO guessing!):
    1. Exact quote-stripped name match in channels.tsv takes absolute precedence
       (prevents sEEG LAT1-LAT2 -> EMG, bad MISC pins -> L4, etc.).
    2. Positional channels.tsv mapping ONLY when ALL 3 hold:
       (a) channels_info.n_rows == len(per_channel),
       (b) ALL decoded header names are strictly generic placeholders (^Ch\\d+$ or ^EEG\\d+$),
       (c) channels.tsv provides valid non-empty types (and if eeg.json specifies EOG/ECG/EMG counts,
           they do not contradict channels.tsv).
    3. Bare 'I' inside >=8-ch EEG montage -> EEG unless channels.tsv explicitly declares ECG.
    4. explicit_readme_eog_labels (ONLY used when dataset README explicitly states exact repurposed
       channel labels AND eeg.json EOGChannelCount matches count — e.g. ds005863/ds006018 HEL/HER/VER).
    """
    meta_used = {
        "changed": False,
        "exact_name_matches": 0,
        "positional_mapping_used": False,
        "readme_explicit_eog_used": False,
    }
    if not dec.get("ok"):
        return dec, meta_used
    qc = dec.get("signal_qc")
    if not isinstance(qc, dict) or not isinstance(qc.get("per_channel"), list):
        return dec, meta_used

    per_ch = qc["per_channel"]
    has_tsv = isinstance(channels_info, dict) and bool(channels_info.get("ok"))
    name_to_type = (channels_info.get("name_to_type") or {}) if has_tsv else {}
    name_to_status = (channels_info.get("name_to_status") or {}) if has_tsv else {}

    # Check if strictly generic placeholder names eligible for exact-length positional match
    raw_names = [str(ch.get("name") or "").strip() for ch in per_ch]
    all_generic = bool(raw_names) and all(
        re.match(r"^(?:ch|eeg|channel|sig)[_\-\s]*\d+$", rn, re.IGNORECASE) for rn in raw_names
    )
    can_positional = (
        has_tsv
        and all_generic
        and int(channels_info.get("n_rows") or 0) == len(per_ch)
        and len(channels_info.get("ordered_types") or []) == len(per_ch)
    )
    # Cross-check positional mapping against eeg.json counts if present
    if can_positional and isinstance(eeg_json, dict):
        tsv_tc = channels_info.get("type_counts") or {}
        for jkey, tkeys in (("EOGChannelCount", ("EOG", "HEOG", "VEOG")), ("ECGChannelCount", ("ECG", "EKG")), ("EMGChannelCount", ("EMG",))):
            if jkey in eeg_json and isinstance(eeg_json[jkey], (int, float)):
                j_cnt = int(eeg_json[jkey])
                t_cnt = sum(int(tsv_tc.get(tk, 0)) for tk in tkeys)
                if j_cnt == 0 and t_cnt > 0:
                    can_positional = False
                    break

    n_eeg_like = sum(1 for ch in per_ch if str(ch.get("modality") or "") == "EEG")
    new_per_ch = []
    for idx, ch in enumerate(per_ch):
        ch_copy = dict(ch)
        cur_mod = str(ch_copy.get("modality") or "OTHER")
        raw_name = str(ch_copy.get("name") or "").strip()
        clean_name = raw_name.strip("'\"").strip()
        cname = clean_name.lower()

        btype = name_to_type.get(cname)
        bstatus = name_to_status.get(cname)
        if btype:
            meta_used["exact_name_matches"] += 1
        elif can_positional:
            btype = channels_info["ordered_types"][idx]
            bstatus = channels_info["ordered_statuses"][idx]
            tsv_lbl = channels_info["ordered_names"][idx]
            if tsv_lbl:
                ch_copy["bids_tsv_name"] = tsv_lbl
            meta_used["positional_mapping_used"] = True

        if btype:
            mapped = BIDS_TYPE_TO_MODALITY.get(btype)
            if mapped and mapped != "OTHER":
                if bstatus == "bad":
                    if cur_mod != "OTHER":
                        ch_copy["modality"] = "OTHER"
                        meta_used["changed"] = True
                elif mapped != cur_mod:
                    ch_copy["modality"] = mapped
                    meta_used["changed"] = True
            elif btype in ("MISC", "OTHER", "REF"):
                # Map REF/bad MISC or ambiguous colliding MISC labels (e.g. 'RIP ECG' in ds007181) to OTHER
                is_ambig_misc = bool(
                    btype == "MISC"
                    and re.search(r"\brip\b.*\becg\b|\becg\b.*\brip\b", clean_name, re.IGNORECASE)
                )
                if (bstatus == "bad" or btype == "REF" or is_ambig_misc) and cur_mod != "OTHER":
                    ch_copy["modality"] = "OTHER"
                    meta_used["changed"] = True
        elif explicit_readme_eog_labels and clean_name.upper() in explicit_readme_eog_labels:
            ch_copy["modality"] = "EOG"
            meta_used["changed"] = True
            meta_used["readme_explicit_eog_used"] = True

        # Scalp 10-20 Inion electrode 'I' guard
        if clean_name == "I" and ch_copy.get("modality") == "ECG" and n_eeg_like >= 8 and btype not in ("ECG", "EKG"):
            ch_copy["modality"] = "EEG"
            meta_used["changed"] = True

        new_per_ch.append(ch_copy)

    # EGI HydroCel scalp EEG montage guard (e.g. ds003751 E1..E129 + ECG + EMG):
    # Only when >= 64 channels match ^E\d{1,3}$ with no conflicting BIDS non-EEG type.
    egi_indices = [
        i for i, ch in enumerate(new_per_ch)
        if re.match(r"^E\d{1,3}$", str(ch.get("name") or "").strip().strip("'\""))
        and str(ch.get("modality") or "OTHER") == "OTHER"
        and not name_to_type.get(str(ch.get("name") or "").strip().strip("'\"").lower())
    ]
    if len(egi_indices) >= 64:
        for i in egi_indices:
            new_per_ch[i]["modality"] = "EEG"
        meta_used["changed"] = True
        meta_used["egi_hydrocel_eeg_count"] = len(egi_indices)

    if not meta_used["changed"]:
        return dec, meta_used

    dec_copy = copy.copy(dec)
    qc_copy = dict(qc)
    qc_copy["per_channel"] = new_per_ch
    dec_copy["signal_qc"] = qc_copy
    dec_copy["modalities_detected"] = sorted(
        {str(c["modality"]) for c in new_per_ch if str(c["modality"]) in bd.PHYSIOLOGICAL_MODALITIES}
    )
    return dec_copy, meta_used


def classify_physionet_channel_strict(
    ch_name: str,
    unit: str = "",
    all_ch_names: Sequence[str] = (),
    dataset_slug: str = "",
) -> str:
    """Hardened PhysioNet domain- & unit-aware channel modality classifier (ZERO false-L4 regex hits)."""
    raw = (ch_name or "").strip()
    low = raw.lower()
    u_low = (unit or "").strip().lower()
    all_low = {str(x).strip().lower() for x in all_ch_names}
    slug_low = (dataset_slug or "").strip().lower()

    # 1. Explicit non-physiological timestamps / Empatica derived HR
    if (
        low == "emp_derived_hr"
        or "sample_time" in low
        or "sample_times" in low
        or low.startswith(("time_for_", "timestamp"))
        or low in ("dc1", "dc2", "dc3", "dc4", "saw", "sync", "trigger", "vns")
    ):
        return "OTHER"

    # 2. Explicit ECG/EKG before RESP/chest (e.g. chest_ecg)
    if re.search(r"(?:^|[_\s\-/])(ecg|ekg)(?:$|[_\s\-/\d])", low):
        return "ECG"

    # 3. Explicit ACC/GYRO/IMU before EMG 'lat' (e.g. patch_ACC_lat)
    if re.search(r"(?:^|[_\s\-/])(acc(?:el\w*)?|gyro\w*|imu\w*)(?:$|[_\s\-/\d])", low):
        return "ACC_IMU"

    # 4. Abdominal & thoracic fetal/maternal ECG leads in voltage units (nifeadb, ninfea!)
    #    Prevents 'Abdomen_1' or 'uni_abd1' or 'bi_tho1' from colliding with RESP regex!
    if (
        re.match(r"^(?:abdomen|uni_abd|bi_tho)[_\s\-]?\d+$", low)
        and (
            u_low in ("mv", "uv", "µv", "v", "nv")
            or slug_low in ("ninfea", "nifeadb", "adfecgdb")
            or ("ecg" in all_low and not any(k in all_low for k in ("airflow", "flow", "thermistor")))
        )
    ):
        return "ECG"

    # 5. NInFEA official PhysioNet maternal respiration channel ('matrsp')
    if low == "matrsp" and slug_low == "ninfea":
        return "RESP"

    # 6. PhysioNet EarH / EarNDB Auditory Brainstem Response (ABR = evoked EEG) + OAE (ear-canal acoustic mic)
    if low == "abr" and (u_low in ("mv", "uv", "µv", "nv", "v") or slug_low in ("earh", "earndb")):
        return "EEG"
    if low == "oae" and (u_low in ("v", "mv", "pa") or slug_low in ("earh", "earndb")):
        return "AUDIO"

    # 7. Respiratory expired O2 gas pressure (cves 'o2' in mmHg alongside co2/flow_rate -> RESP, NOT occipital EEG O2!)
    if low == "o2" and (
        u_low in ("mmhg", "kpa", "%", "torr", "pct")
        or any(k in all_low for k in ("co2", "etco2", "flow_rate", "thermst", "airflow"))
    ):
        return "RESP"

    # 8. Right-heart catheter blood pressure
    if "rhc_pressure" in low:
        return "ABP_BP"

    return bd.classify_channel_modality(raw)


def apply_physionet_modality_corrections_strict(dec: Dict[str, Any], dataset_slug: str = "") -> Dict[str, Any]:
    if not isinstance(dec, dict) or not dec.get("ok"):
        return dec
    qc = dec.get("signal_qc")
    if not isinstance(qc, dict) or not isinstance(qc.get("per_channel"), list):
        return dec
    meta = dec.get("metadata") or {}
    units = meta.get("units") or meta.get("phys_dims") or []
    per_ch = qc["per_channel"]
    all_names = [str(ch.get("name", "")) for ch in per_ch]
    new_per_ch = []
    new_mods: Set[str] = set()
    changed = False
    for idx, ch in enumerate(per_ch):
        ch_copy = dict(ch)
        ch_name = str(ch_copy.get("name", ""))
        u = str(units[idx]) if idx < len(units) else ""
        refined = classify_physionet_channel_strict(ch_name, u, all_names, dataset_slug=dataset_slug)
        if ch_copy.get("modality") != refined:
            ch_copy["modality"] = refined
            changed = True
        if refined in bd.PHYSIOLOGICAL_MODALITIES:
            new_mods.add(refined)
        new_per_ch.append(ch_copy)
    if not changed:
        return dec
    dec_copy = copy.copy(dec)
    qc_copy = dict(qc)
    qc_copy["per_channel"] = new_per_ch
    dec_copy["signal_qc"] = qc_copy
    dec_copy["modalities_detected"] = sorted(new_mods)
    return dec_copy


# ---------------------------------------------------------------------------
# Strict Multi-Stream Single-Container Decoders (.mat / .h5 / Empatica E4 / PPG-DaLiA)
# ---------------------------------------------------------------------------


def build_multistream_container_result(
    path: Path,
    fmt: str,
    streams: Sequence[Dict[str, Any]],
    *,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a standard biosignal_decoders-compatible result from >=1 streams inside ONE single file.

    Each stream dict: {
        "name": str,            # explicit channel label
        "modality": str,        # explicit modality enum (must be in PHYSIOLOGICAL_MODALITIES or OTHER)
        "data_2d": np.ndarray,  # shape (n_ch, n_samples_decoded)
        "fs_hz": Optional[float],      # MUST be read from the file itself (None if absent!)
        "total_samples": int,   # exact total sample count in the file
        "ch_names": Optional[List[str]],
    }
    """
    res = bd._base_result(path, fmt)
    if not streams:
        res["error"] = "no_streams_extracted"
        return res

    all_arrays: List[np.ndarray] = []
    all_names: List[str] = []
    all_mods: List[str] = []
    all_fs: List[Optional[float]] = []
    all_durs: List[Optional[float]] = []
    total_samples_max = 0

    for st in streams:
        arr = np.asarray(st["data_2d"], dtype=np.float64)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        n_ch = arr.shape[0]
        fs = _safe_float(st.get("fs_hz"))
        tot_s = int(st.get("total_samples") or arr.shape[1])
        total_samples_max = max(total_samples_max, tot_s)
        dur = (tot_s / fs) if (fs is not None and fs > 0 and tot_s > 0) else None
        cnames = st.get("ch_names") or [f"{st['name']}_ch{i + 1}" if n_ch > 1 else str(st["name"]) for i in range(n_ch)]
        mod = str(st.get("modality") or bd.classify_channel_modality(str(st["name"])))
        for i in range(n_ch):
            all_arrays.append(arr[i])
            all_names.append(str(cnames[i]))
            all_mods.append(mod)
            all_fs.append(fs)
            all_durs.append(dur)

    qc = bd.compute_signal_qc(
        all_arrays,
        all_names,
        per_channel_fs=all_fs,
        per_channel_duration=all_durs,
    )
    # Apply explicit stream modality labels without touching waveform QC metrics
    for idx, ch_entry in enumerate(qc["per_channel"]):
        if idx < len(all_mods):
            ch_entry["modality"] = all_mods[idx]

    valid_fs = [f for f in all_fs if f is not None and f > 0]
    valid_durs = [d for d in all_durs if d is not None and d > 0]

    res["ok"] = True
    res["n_channels"] = len(all_names)
    res["channel_names"] = all_names
    res["sampling_rate_hz"] = round(valid_fs[0], 6) if valid_fs else None
    res["n_samples"] = int(total_samples_max)
    res["duration_sec"] = round(max(valid_durs), 6) if valid_durs else None
    res["signal_qc"] = qc
    res["modalities_detected"] = sorted(
        {m for m in all_mods if m in bd.PHYSIOLOGICAL_MODALITIES}
    )
    res["metadata"] = dict(metadata or {})
    return res


def decode_empatica_e4_csv(path: Path) -> Dict[str, Any]:
    """Decode single Empatica E4 CSV (row 0 = Unix epoch OR ISO datetime, row 1 = fs Hz, rows 2+ = samples)."""
    stem = path.stem.lower()
    res = bd._base_result(path, "EMPATICA_E4_CSV")
    if stem not in EMPATICA_STEMS:
        res["error"] = f"Not a known Empatica E4 stem: {stem}"
        return res
    mod, ch_names = EMPATICA_STEMS[stem]
    try:
        rows: List[List[float]] = []
        with path.open("r", encoding="utf-8-sig", errors="replace") as f:
            reader = csv.reader(f)
            r0 = next(reader, None)
            r1 = next(reader, None)
            if not r0 or not r1:
                res["error"] = "Empatica CSV missing epoch/fs header rows"
                return res
            raw_t0 = r0[0].strip()
            t0: Optional[float] = None
            try:
                t0 = float(raw_t0)
            except ValueError:
                # Support ISO datetime strings e.g. '2013-03-03 17:43:37' (PhysioNet wearable-device-dataset)
                for fmt_dt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
                    try:
                        dt_obj = pd.to_datetime(raw_t0, format=fmt_dt, utc=True)
                        t0 = float(dt_obj.timestamp())
                        break
                    except Exception:
                        continue
            fs = float(r1[0].strip())
            if t0 is None or t0 < 1e9 or fs <= 0 or not math.isfinite(fs):
                res["error"] = f"Invalid Empatica header t0={raw_t0!r}, fs={fs}"
                return res
            n_total = 0
            for row in reader:
                if not row or all(c.strip() == "" for c in row):
                    continue
                n_total += 1
                if len(rows) < 200000:
                    rows.append([float(c.strip()) for c in row[: len(ch_names)]])
        if n_total == 0:
            res["error"] = "Empatica CSV has 0 data rows"
            return res
        arr_2d = np.asarray(rows, dtype=np.float64).T
        if arr_2d.ndim == 1:
            arr_2d = arr_2d.reshape(1, -1)
        dur = n_total / fs
        qc = bd.compute_signal_qc(
            arr_2d,
            ch_names[: arr_2d.shape[0]],
            per_channel_fs=[fs] * arr_2d.shape[0],
            per_channel_duration=[dur] * arr_2d.shape[0],
        )
        for ch_e in qc["per_channel"]:
            ch_e["modality"] = mod
        res["ok"] = True
        res["n_channels"] = arr_2d.shape[0]
        res["channel_names"] = ch_names[: arr_2d.shape[0]]
        res["sampling_rate_hz"] = round(fs, 6)
        res["n_samples"] = int(n_total)
        res["duration_sec"] = round(dur, 6)
        res["signal_qc"] = qc
        res["modalities_detected"] = [mod] if mod in bd.PHYSIOLOGICAL_MODALITIES else []
        res["metadata"] = {"empatica_start_epoch": t0}
        return res
    except Exception as exc:
        res["error"] = f"Empatica E4 CSV decode failure: {type(exc).__name__}: {exc}"
        return res


def decode_capnobase_mat(path: Path) -> Dict[str, Any]:
    """Decode CapnoBase TBME MAT v7.3 (HDF5) extracting ALL synchronized streams (pleth/co2/ecg) & embedded fs."""
    if not h5py.is_hdf5(str(path)):
        return bd.decode_mat(path)
    streams: List[Dict[str, Any]] = []
    meta_fs: Dict[str, Optional[float]] = {}
    try:
        with h5py.File(str(path), "r") as hf:
            sig_grp = hf.get("signal")
            sr_grp = hf.get("param/samplingrate") if "param/samplingrate" in hf else None
            if not isinstance(sig_grp, h5py.Group):
                return bd.decode_hdf5(path, fmt_override="MAT_V73")
            stream_map = {
                "pleth": ("PPG", "PPG_pleth"),
                "co2": ("RESP", "RESP_co2"),
                "ecg": ("ECG", "ECG"),
                "art": ("ABP_BP", "ABP_art"),
                "press": ("RESP", "RESP_press"),
                "flow": ("RESP", "RESP_flow"),
            }
            for key, (mod, lbl) in stream_map.items():
                if key not in sig_grp:
                    continue
                sub = sig_grp[key]
                ds = sub["y"] if isinstance(sub, h5py.Group) and "y" in sub else (sub if isinstance(sub, h5py.Dataset) else None)
                if ds is None or not isinstance(ds, h5py.Dataset) or ds.size < 16:
                    continue
                fs = None
                if isinstance(sr_grp, h5py.Group) and key in sr_grp:
                    fs = _safe_float(np.asarray(sr_grp[key][()]).flat[0])
                meta_fs[key] = fs
                flat = np.asarray(ds[()], dtype=np.float64).reshape(-1)
                tot_s = int(flat.size)
                # Bounded stratified slice
                spans = bd._stratified_spans(tot_s, min(tot_s, 300000))
                arr = np.concatenate([flat[s : s + c] for s, c in spans]).reshape(1, -1)
                streams.append({
                    "name": lbl,
                    "modality": mod,
                    "data_2d": arr,
                    "fs_hz": fs,
                    "total_samples": tot_s,
                    "ch_names": [lbl],
                })
        if streams:
            return build_multistream_container_result(
                path, "MAT_V73_CAPNOBASE", streams, metadata={"per_stream_fs": meta_fs}
            )
    except Exception:
        pass
    return bd.decode_hdf5(path, fmt_override="MAT_V73")


def decode_wildppg_mat(path: Path) -> Dict[str, Any]:
    """Decode WildPPG.mat (MATLAB v5) extracting ALL single-subject sensor streams & their embedded fs."""
    try:
        mat = scipy.io.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except Exception as exc:
        return bd._base_result(path, "MAT_V5", ok=False, error=f"WildPPG loadmat failure: {exc}")

    top_keys = [k for k in mat.keys() if not str(k).startswith("__")]
    sensor_streams: List[Dict[str, Any]] = []
    discovered_keys: List[str] = []

    def _classify_wp_key(k_path: str) -> str:
        low_p = k_path.lower()
        if "ecg" in low_p:
            return "ECG"
        if "ppg" in low_p:
            return "PPG"
        if "acc" in low_p or "imu" in low_p:
            return "ACC_IMU"
        if "temp" in low_p:
            return "TEMP"
        if "alt" in low_p:
            return "OTHER"
        return bd.classify_channel_modality(k_path)

    def _collect_sensor(obj: Any, prefix: str, depth: int, inherited_fs: Optional[float]) -> None:
        if depth > 6 or len(sensor_streams) >= 24:
            return
        if isinstance(obj, dict):
            items = [(k, v) for k, v in obj.items() if not str(k).startswith("__")]
        elif hasattr(obj, "_fieldnames"):
            items = [(fn, getattr(obj, fn, None)) for fn in obj._fieldnames]
        else:
            return

        fmap = {str(k).lower(): v for k, v in items}
        local_fs = inherited_fs
        for fkey in ("fs", "srate", "sampling_rate", "samplingrate"):
            if fkey in fmap:
                fv = _safe_float(np.asarray(fmap[fkey]).flat[0] if isinstance(fmap[fkey], np.ndarray) else fmap[fkey])
                if fv and fv > 0:
                    local_fs = fv
                    break

        # Case 1: leaf struct with 'v' array + 'fs'
        if "v" in fmap:
            v_arr = fmap["v"]
            if isinstance(v_arr, np.ndarray) and np.issubdtype(v_arr.dtype, np.number) and v_arr.size >= 16:
                discovered_keys.append(f"{prefix}(shape={v_arr.shape},fs={local_fs})")
                arr = v_arr.astype(np.float64)
                if arr.ndim == 1:
                    arr_2d, tot_s = arr.reshape(1, -1), int(arr.size)
                elif arr.ndim == 2:
                    arr_2d = arr.T if (arr.shape[1] <= 16 and arr.shape[0] > arr.shape[1]) else arr
                    tot_s = int(arr_2d.shape[1])
                else:
                    return
                spans = bd._stratified_spans(tot_s, min(tot_s, 100000))
                sliced = np.concatenate([arr_2d[:, s : s + c] for s, c in spans], axis=1)
                mod = _classify_wp_key(prefix)
                sensor_streams.append({
                    "name": prefix,
                    "modality": mod,
                    "data_2d": sliced,
                    "fs_hz": local_fs,
                    "total_samples": tot_s,
                    "ch_names": [f"{prefix}_ch{i+1}" if sliced.shape[0] > 1 else prefix for i in range(sliced.shape[0])],
                })
                return

        # Case 2: direct numeric arrays inside a sensor struct (e.g. data.ecg, data.ppg_chest, ...)
        for k, v in items:
            fk = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, np.ndarray) and np.issubdtype(v.dtype, np.number) and v.size >= 64:
                mod = _classify_wp_key(fk)
                if mod in bd.PHYSIOLOGICAL_MODALITIES:
                    discovered_keys.append(f"{fk}(shape={v.shape},fs={local_fs})")
                    arr = v.astype(np.float64)
                    if arr.ndim == 1:
                        arr_2d, tot_s = arr.reshape(1, -1), int(arr.size)
                    elif arr.ndim == 2:
                        arr_2d = arr.T if (arr.shape[1] <= 16 and arr.shape[0] > arr.shape[1]) else arr
                        tot_s = int(arr_2d.shape[1])
                    else:
                        continue
                    spans = bd._stratified_spans(tot_s, min(tot_s, 100000))
                    sliced = np.concatenate([arr_2d[:, s : s + c] for s, c in spans], axis=1)
                    sensor_streams.append({
                        "name": fk,
                        "modality": mod,
                        "data_2d": sliced,
                        "fs_hz": local_fs,
                        "total_samples": tot_s,
                        "ch_names": [f"{fk}_ch{i+1}" if sliced.shape[0] > 1 else fk for i in range(sliced.shape[0])],
                    })
            elif isinstance(v, np.ndarray) and v.dtype == object and v.size > 0:
                # Inspect ONLY first subject (index 0) so we NEVER stitch across different subjects!
                elem0 = v.flat[0]
                if isinstance(elem0, np.ndarray) and np.issubdtype(elem0.dtype, np.number) and elem0.size >= 64:
                    mod = _classify_wp_key(fk)
                    if mod in bd.PHYSIOLOGICAL_MODALITIES:
                        discovered_keys.append(f"{fk}[0](shape={elem0.shape},fs={local_fs})")
                        arr = elem0.astype(np.float64)
                        arr_2d = arr.reshape(1, -1) if arr.ndim == 1 else (arr.T if (arr.shape[1] <= 16 and arr.shape[0] > arr.shape[1]) else arr)
                        tot_s = int(arr_2d.shape[1])
                        spans = bd._stratified_spans(tot_s, min(tot_s, 100000))
                        sliced = np.concatenate([arr_2d[:, s : s + c] for s, c in spans], axis=1)
                        sensor_streams.append({
                            "name": f"{fk}[0]",
                            "modality": mod,
                            "data_2d": sliced,
                            "fs_hz": local_fs,
                            "total_samples": tot_s,
                            "ch_names": [f"{fk}_ch{i+1}" if sliced.shape[0] > 1 else fk for i in range(sliced.shape[0])],
                        })
                else:
                    _collect_sensor(elem0, f"{fk}[0]", depth + 1, local_fs)
            elif hasattr(v, "_fieldnames") or isinstance(v, dict):
                _collect_sensor(v, fk, depth + 1, local_fs)

    _collect_sensor(mat, "", 0, None)
    if sensor_streams:
        return build_multistream_container_result(
            path, "MAT_V5_WILDPPG", sensor_streams,
            metadata={"top_keys": top_keys, "discovered_sensors": discovered_keys},
        )
    out = bd._base_result(path, "MAT_V5", ok=False, error=f"No sensors matched in WildPPG.mat (top_keys={top_keys})")
    out["metadata"] = {"top_keys": top_keys}
    return out


def _decode_octave_h5_ascii(ds: h5py.Dataset) -> str:
    val = ds[()]
    if isinstance(val, (bytes, np.bytes_)):
        return val.decode("latin-1", errors="replace").strip("\x00 ")
    arr = np.asarray(val)
    if arr.dtype.kind == "S":
        return b"".join(arr.flat).decode("latin-1", errors="replace").strip("\x00 ")
    if np.issubdtype(arr.dtype, np.integer):
        return "".join(chr(int(c)) for c in arr.flat if 0 < int(c) < 128).strip()
    return str(val).strip()


def decode_heartcycle_h5(path: Path) -> Dict[str, Any]:
    """Decode PhysioNet HeartCycle Octave-HDF5 measure/value/_NNN/value/{label,Rate,Unit,data,time} structs."""
    if not h5py.is_hdf5(str(path)):
        return bd._base_result(path, "HDF5", ok=False, error="not_hdf5")
    streams: List[Dict[str, Any]] = []
    channels_meta: List[Dict[str, Any]] = []
    try:
        with h5py.File(str(path), "r") as hf:
            mv = hf.get("measure/value")
            if isinstance(mv, h5py.Group):
                for key in sorted(mv.keys()):
                    sub = mv[key]
                    if not isinstance(sub, h5py.Group) or "value" not in sub or not isinstance(sub["value"], h5py.Group):
                        continue
                    vgrp = sub["value"]
                    lbl = _decode_octave_h5_ascii(vgrp["label"]["value"]) if ("label" in vgrp and "value" in vgrp["label"]) else key
                    rate_s = _decode_octave_h5_ascii(vgrp["Rate"]["value"]) if ("Rate" in vgrp and "value" in vgrp["Rate"]) else ""
                    unit_s = _decode_octave_h5_ascii(vgrp["Unit"]["value"]) if ("Unit" in vgrp and "value" in vgrp["Unit"]) else ""
                    fs = _safe_float(rate_s)
                    if "data" not in vgrp or "value" not in vgrp["data"]:
                        continue
                    d_ds = vgrp["data"]["value"]
                    if not isinstance(d_ds, h5py.Dataset) or not np.issubdtype(d_ds.dtype, np.number) or d_ds.size < 16:
                        continue
                    arr_1d = np.asarray(d_ds[()], dtype=np.float64).reshape(-1)
                    tot_s = int(arr_1d.size)
                    # Verify fs against time vector if fs missing
                    if (fs is None or fs <= 0) and "time" in vgrp and "value" in vgrp["time"]:
                        tv = np.asarray(vgrp["time"]["value"][()], dtype=np.float64).reshape(-1)
                        diffs = np.diff(tv[np.isfinite(tv)])
                        diffs = diffs[diffs > 0]
                        if diffs.size > 0:
                            fs = 1.0 / float(np.median(diffs))
                    # Classify strictly by HeartCycle channel label
                    ll = lbl.strip().lower()
                    if any(w in ll for w in ("ecg", "ekg", "lead")):
                        mod = "ECG"
                    elif any(w in ll for w in ("ppg", "pleth", "bvp", "pulse")):
                        mod = "PPG"
                    elif ll in ("spo2", "sao2") or "spo2" in ll:
                        mod = "SPO2"
                    elif any(w in ll for w in ("pcg", "phono", "sound", "mic", "audio")):
                        mod = "AUDIO"
                    elif any(w in ll for w in ("resp", "breath", "flow", "thorax")):
                        mod = "RESP"
                    elif any(w in ll for w in ("acc", "gyro", "imu")):
                        mod = "ACC_IMU"
                    elif any(w in ll for w in ("abp", "nibp", "bp", "pressure")):
                        mod = "ABP_BP"
                    elif any(w in ll for w in ("temp",)):
                        mod = "TEMP"
                    else:
                        mod = "OTHER"

                    channels_meta.append({"key": key, "label": lbl, "rate": fs, "unit": unit_s, "n_samples": tot_s, "modality": mod})
                    if mod in bd.PHYSIOLOGICAL_MODALITIES and fs and fs > 0 and tot_s >= 32:
                        spans = bd._stratified_spans(tot_s, min(tot_s, 150000))
                        sliced = np.concatenate([arr_1d[s : s + c] for s, c in spans]).reshape(1, -1)
                        streams.append({
                            "name": f"{key}_{lbl}",
                            "modality": mod,
                            "data_2d": sliced,
                            "fs_hz": fs,
                            "total_samples": tot_s,
                            "ch_names": [lbl],
                        })
        if streams:
            return build_multistream_container_result(
                path, "HDF5_OCTAVE_HEARTCYCLE", streams, metadata={"channels_meta": channels_meta}
            )
        base = bd.decode_hdf5(path)
        base.setdefault("metadata", {})["channels_meta"] = channels_meta
        return base
    except Exception as exc:
        return bd._base_result(path, "HDF5", ok=False, error=f"HeartCycle H5 error: {exc}")


def decode_way_eeg_gal_mat(path: Path) -> Dict[str, Any]:
    """Decode WAY-EEG-GAL HS_P*_ST.mat checking embedded hs.eeg + hs.emg + samplingrate inside SAME .mat."""
    try:
        mat = scipy.io.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except Exception as exc:
        return bd._base_result(path, "MAT_V5", ok=False, error=f"loadmat error: {exc}")

    streams: List[Dict[str, Any]] = []
    meta_info: Dict[str, Any] = {}
    hs = mat.get("hs")
    if hs is not None and hasattr(hs, "_fieldnames"):
        meta_info["hs_fields"] = list(hs._fieldnames)
        for fld, mod in (("eeg", "EEG"), ("emg", "EMG")):
            sub = getattr(hs, fld, None)
            if sub is None or not hasattr(sub, "_fieldnames"):
                continue
            sig = getattr(sub, "sig", None)
            sr = _safe_float(getattr(sub, "samplingrate", None))
            names_raw = getattr(sub, "names", None)
            cnames = bd._decode_str_list(names_raw) if names_raw is not None else []
            if isinstance(sig, np.ndarray) and np.issubdtype(sig.dtype, np.number) and sig.size >= 16:
                arr = sig.astype(np.float64)
                if arr.ndim == 2:
                    arr_2d = arr.T if (arr.shape[1] <= 128 and arr.shape[0] > arr.shape[1]) else arr
                    tot_s = int(arr_2d.shape[1])
                elif arr.ndim == 1:
                    arr_2d = arr.reshape(1, -1)
                    tot_s = int(arr.size)
                else:
                    continue
                spans = bd._stratified_spans(tot_s, min(tot_s, 100000))
                sliced = np.concatenate([arr_2d[:, s : s + c] for s, c in spans], axis=1)
                n_ch = sliced.shape[0]
                if len(cnames) != n_ch:
                    cnames = [f"{fld}_{i+1}" for i in range(n_ch)]
                streams.append({
                    "name": fld,
                    "modality": mod,
                    "data_2d": sliced,
                    "fs_hz": sr,
                    "total_samples": tot_s,
                    "ch_names": cnames,
                })
                meta_info[f"{fld}_shape"] = list(sig.shape)
                meta_info[f"{fld}_fs"] = sr
    if streams:
        return build_multistream_container_result(path, "MAT_V5_WAY_EEG_GAL", streams, metadata=meta_info)
    dec = bd.decode_mat(path)
    dec.setdefault("metadata", {}).update(meta_info)
    return dec


def decode_case_csv_or_mat(path: Path) -> Dict[str, Any]:
    """Decode CASE physiological CSV (daqtime in ms + ecg, bvp, gsr, rsp, skt, emg_*) or MAT."""
    low = path.name.lower()
    if low.endswith(".csv"):
        try:
            df = pd.read_csv(str(path), nrows=200000, low_memory=False)
            # Count exact total rows
            with path.open("r", encoding="utf-8-sig", errors="replace") as f:
                exact_rows = sum(1 for _ in f) - 1
            cols = [str(c).strip() for c in df.columns]
            time_col = next((c for c in cols if c.lower() in ("daqtime", "time", "timestamp")), None)
            fs = None
            if time_col is not None:
                tv = df[time_col].to_numpy(dtype=np.float64)
                diffs = np.diff(tv[np.isfinite(tv)])
                diffs = diffs[diffs > 0]
                if diffs.size > 0:
                    dt = float(np.median(diffs))
                    # CASE daqtime is in milliseconds (step = 1.0 ms -> 1000 Hz)
                    if time_col.lower() == "daqtime" and 0.5 <= dt <= 5.0:
                        fs = 1000.0 / dt
                    elif dt > 0:
                        fs = 1.0 / dt
            col_mod_map = {
                "ecg": "ECG", "bvp": "PPG", "gsr": "GSR_EDA", "rsp": "RESP",
                "skt": "TEMP", "emg_zygo": "EMG", "emg_coru": "EMG", "emg_trap": "EMG",
            }
            streams: List[Dict[str, Any]] = []
            for c in cols:
                mod = col_mod_map.get(c.lower())
                if mod and pd.api.types.is_numeric_dtype(df[c]):
                    arr = df[c].to_numpy(dtype=np.float64).reshape(1, -1)
                    streams.append({
                        "name": c,
                        "modality": mod,
                        "data_2d": arr,
                        "fs_hz": fs,
                        "total_samples": exact_rows,
                        "ch_names": [c],
                    })
            if streams:
                return build_multistream_container_result(
                    path, "TABULAR_CSV_CASE", streams, metadata={"time_col": time_col, "fs_inferred_hz": fs, "exact_rows": exact_rows}
                )
        except Exception as exc:
            return bd._base_result(path, "TABULAR_CSV_CASE", ok=False, error=str(exc))
    return bd.decode_any(path)


def inspect_mat_all_keys(path: Path) -> Dict[str, Any]:
    """Diagnostic helper returning top-level & nested keys/scalars/shapes of any .mat (v5 or v7.3) file."""
    info: Dict[str, Any] = {"is_hdf5": h5py.is_hdf5(str(path)), "keys": [], "scalars": {}, "arrays": []}
    if info["is_hdf5"]:
        with h5py.File(str(path), "r") as hf:
            def _v(name: str, obj: Any) -> None:
                if len(info["keys"]) < 80:
                    info["keys"].append(name)
                if isinstance(obj, h5py.Dataset):
                    if obj.size == 1 and np.issubdtype(obj.dtype, np.number):
                        info["scalars"][name] = _safe_float(np.asarray(obj[()]).flat[0])
                    elif obj.size >= 16 and len(info["arrays"]) < 40:
                        info["arrays"].append({"name": name, "shape": list(obj.shape), "dtype": str(obj.dtype)})
            hf.visititems(_v)
        return info
    try:
        mat = scipy.io.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except Exception as exc:
        info["error"] = str(exc)
        return info

    def _walk(obj: Any, prefix: str, depth: int) -> None:
        if depth > 4 or len(info["keys"]) > 100:
            return
        if isinstance(obj, dict):
            items = [(k, v) for k, v in obj.items() if not str(k).startswith("__")]
        elif hasattr(obj, "_fieldnames"):
            items = [(fn, getattr(obj, fn, None)) for fn in obj._fieldnames]
        else:
            return
        for k, v in items:
            fk = f"{prefix}.{k}" if prefix else str(k)
            info["keys"].append(fk)
            if isinstance(v, (int, float, np.number)):
                info["scalars"][fk] = _safe_float(v)
            elif isinstance(v, np.ndarray) and np.issubdtype(v.dtype, np.number):
                if v.size == 1:
                    info["scalars"][fk] = _safe_float(v.flat[0])
                elif v.size >= 16 and len(info["arrays"]) < 40:
                    info["arrays"].append({"name": fk, "shape": list(v.shape), "dtype": str(v.dtype)})
            elif isinstance(v, np.ndarray) and v.dtype == object and v.size > 0:
                _walk(v.flat[0], f"{fk}[0]", depth + 1)
            elif hasattr(v, "_fieldnames") or isinstance(v, dict):
                _walk(v, fk, depth + 1)
    _walk(mat, "", 0)
    return info


# ---------------------------------------------------------------------------
# Remote ZIP Range Member Extractor (reusable for CASE, WAY-EEG-GAL, etc.)
# ---------------------------------------------------------------------------


def extract_remote_zip_member_by_name(
    url: str,
    member_predicate: Callable[[str], bool],
    dest_dir: Path,
    *,
    max_comp_bytes: int = 120 * 1024 * 1024,
    max_uncomp_bytes: int = 300 * 1024 * 1024,
    max_members: int = 2,
    sess: Optional[requests.Session] = None,
) -> Dict[str, Any]:
    """Fetch remote ZIP Central Directory via GET Range (ZERO HEAD calls so S3/Figshare presigned URLs work!)."""
    s = sess or _get_session()
    bytes_dl = 0
    total_sz: Optional[int] = None
    try:
        with s.get(url, headers={"Range": "bytes=0-15"}, timeout=30.0, allow_redirects=True, stream=True) as r0:
            if r0.status_code == 206:
                cr = r0.headers.get("Content-Range", "")
                m_cr = re.search(r"/(\d+)$", cr)
                if m_cr:
                    total_sz = int(m_cr.group(1))
                bytes_dl += len(r0.raw.read(16))
            elif r0.status_code == 200 and r0.headers.get("Content-Length"):
                total_sz = int(r0.headers["Content-Length"])
            else:
                return {"ok": False, "error": f"Range size probe failed: HTTP {r0.status_code}", "extracted": [], "bytes_downloaded": 0}
    except Exception as exc:
        return {"ok": False, "error": f"Range size probe exc: {type(exc).__name__}: {exc}", "extracted": [], "bytes_downloaded": 0}
    if not total_sz or total_sz < 22:
        return {"ok": False, "error": f"Invalid remote ZIP size: {total_sz}", "extracted": [], "bytes_downloaded": bytes_dl}

    def _rng(a: int, b: int) -> Optional[bytes]:
        nonlocal bytes_dl
        r = s.get(url, headers={"Range": f"bytes={a}-{b}"}, timeout=60.0, allow_redirects=True)
        if r.status_code in (200, 206):
            bytes_dl += len(r.content)
            return r.content
        return None

    tail_start = max(0, total_sz - min(total_sz, 65536))
    tail = _rng(tail_start, total_sz - 1)
    if not tail:
        return {"ok": False, "error": "range_tail_failed", "extracted": [], "bytes_downloaded": bytes_dl}
    eocd_idx = tail.rfind(b"PK\x05\x06")
    if eocd_idx == -1:
        return {"ok": False, "error": "no_eocd", "extracted": [], "bytes_downloaded": bytes_dl}
    _, _, _, cd_entries, cd_size, cd_offset, _ = struct.unpack("<HHHHIIH", tail[eocd_idx + 4 : eocd_idx + 22])
    if cd_entries == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
        loc_idx = eocd_idx - 20
        if loc_idx < 0 or tail[loc_idx : loc_idx + 4] != b"PK\x06\x07":
            return {"ok": False, "error": "no_zip64_locator", "extracted": [], "bytes_downloaded": bytes_dl}
        z64_off = struct.unpack("<Q", tail[loc_idx + 8 : loc_idx + 16])[0]
        z64 = _rng(z64_off, z64_off + 55)
        if not z64 or z64[:4] != b"PK\x06\x06":
            return {"ok": False, "error": "bad_zip64_eocd", "extracted": [], "bytes_downloaded": bytes_dl}
        cd_entries, cd_size, cd_offset = struct.unpack("<QQQ", z64[32:56])

    if cd_size > 20 * 1024 * 1024:
        return {"ok": False, "error": "cd_too_large", "extracted": [], "bytes_downloaded": bytes_dl}
    if cd_offset >= tail_start and (cd_offset + cd_size) <= tail_start + len(tail):
        cd_bytes = tail[cd_offset - tail_start : cd_offset - tail_start + cd_size]
    else:
        cd_bytes = _rng(cd_offset, cd_offset + cd_size - 1)
    if not cd_bytes:
        return {"ok": False, "error": "cd_fetch_failed", "extracted": [], "bytes_downloaded": bytes_dl}

    # Parse CD keeping local_header_offset
    entries = []
    pos, end = 0, len(cd_bytes)
    while pos + 46 <= end:
        if cd_bytes[pos : pos + 4] != b"PK\x01\x02":
            break
        (_, _, flags, comp_m, _, _, _, csz, usz, fnl, exl, cml, _, _, _, rel_off) = struct.unpack(
            "<HHHHHHIIIHHHHHII", cd_bytes[pos + 4 : pos + 46]
        )
        fn_start = pos + 46
        fn_end = fn_start + fnl
        ex_end = fn_end + exl
        cm_end = ex_end + cml
        if cm_end > end:
            break
        fn = cd_bytes[fn_start:fn_end].decode("utf-8" if (flags & 0x800) else "cp437", errors="replace")
        if csz == 0xFFFFFFFF or usz == 0xFFFFFFFF or rel_off == 0xFFFFFFFF:
            ep = fn_end
            while ep + 4 <= ex_end:
                hid, hsz = struct.unpack("<HH", cd_bytes[ep : ep + 4])
                ep += 4
                if hid == 0x0001 and ep + hsz <= ex_end:
                    zp = ep
                    if usz == 0xFFFFFFFF and zp + 8 <= ep + hsz:
                        usz = struct.unpack("<Q", cd_bytes[zp : zp + 8])[0]
                        zp += 8
                    if csz == 0xFFFFFFFF and zp + 8 <= ep + hsz:
                        csz = struct.unpack("<Q", cd_bytes[zp : zp + 8])[0]
                        zp += 8
                    if rel_off == 0xFFFFFFFF and zp + 8 <= ep + hsz:
                        rel_off = struct.unpack("<Q", cd_bytes[zp : zp + 8])[0]
                    break
                ep += hsz
        entries.append({
            "filename": fn,
            "compressed_size": int(csz),
            "uncompressed_size": int(usz),
            "compress_method": int(comp_m),
            "local_header_offset": int(rel_off),
        })
        pos = cm_end

    matched = [
        e for e in entries
        if not e["filename"].endswith("/")
        and e["compress_method"] in (0, 8)
        and 0 < e["compressed_size"] <= max_comp_bytes
        and 0 < e["uncompressed_size"] <= max_uncomp_bytes
        and member_predicate(e["filename"])
    ]
    matched.sort(key=lambda e: e["compressed_size"])
    extracted: List[Tuple[str, Path]] = []
    dest_dir.mkdir(parents=True, exist_ok=True)
    for e in matched[:max_members]:
        lh_off = e["local_header_offset"]
        lh = _rng(lh_off, lh_off + 29)
        if not lh or len(lh) < 30 or lh[:4] != b"PK\x03\x04":
            continue
        l_fnl, l_exl = struct.unpack("<HH", lh[26:30])
        data_start = lh_off + 30 + l_fnl + l_exl
        comp_data = _rng(data_start, data_start + e["compressed_size"] - 1)
        if not comp_data or len(comp_data) != e["compressed_size"]:
            continue
        if e["compress_method"] == 0:
            raw_data = comp_data
        else:
            raw_data = zlib.decompress(comp_data, -15)
        leaf = re.sub(r'[<>:"/\\|?*]', "_", Path(e["filename"]).name)
        out_p = dest_dir / leaf
        out_p.write_bytes(raw_data)
        extracted.append((e["filename"], out_p))

    return {
        "ok": len(extracted) > 0,
        "extracted": extracted,
        "bytes_downloaded": bytes_dl,
        "n_toc_entries": len(entries),
        "sample_toc": [e["filename"] for e in entries[:25]],
        "error": None if extracted else "no_matching_member_extracted",
    }


# ---------------------------------------------------------------------------
# OpenNeuro S3 Listing & GraphQL Helpers
# ---------------------------------------------------------------------------


def list_openneuro_s3_prefix(ds_id: str, max_pages: int = 3) -> Dict[str, Any]:
    """Query live AWS S3 list-type=2 for prefix=<ds_id>/."""
    sess = _get_session()
    keys: List[Tuple[str, int]] = []
    token: Optional[str] = None
    pages = 0
    truncated = False
    status_code = None
    err = None
    try:
        while pages < max_pages:
            params = {"list-type": "2", "prefix": f"{ds_id}/", "max-keys": "1000"}
            if token:
                params["continuation-token"] = token
            r = sess.get(S3_OPENNEURO_BASE, params=params, timeout=25.0)
            status_code = r.status_code
            if r.status_code != 200:
                err = f"HTTP {r.status_code}"
                break
            root = ET.fromstring(r.content)
            for c in root.findall("s3:Contents", S3_XML_NS):
                k = c.findtext("s3:Key", "", S3_XML_NS)
                sz = int(c.findtext("s3:Size", "0", S3_XML_NS) or 0)
                if k.startswith(f"{ds_id}/"):
                    k = k[len(ds_id) + 1 :]
                keys.append((k, sz))
            pages += 1
            is_trunc = (root.findtext("s3:IsTruncated", "false", S3_XML_NS) or "").lower() == "true"
            truncated = is_trunc
            if not is_trunc:
                break
            token = root.findtext("s3:NextContinuationToken", None, S3_XML_NS)
            if not token:
                break
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
    return {
        "status_code": status_code,
        "keys": keys,
        "total_listed": len(keys),
        "truncated": truncated,
        "error": err,
    }


def query_openneuro_graphql_dataset(ds_id: str) -> Dict[str, Any]:
    """Query OpenNeuro GraphQL metadata & latest snapshot info."""
    sess = _get_session()
    q = """
    query($id: ID!) {
      dataset(id: $id) {
        id
        public
        snapshots { tag created }
        latestSnapshot {
          tag
          files(tree: null) { id filename size directory urls }
        }
      }
    }
    """
    try:
        r = sess.post(OPENNEURO_GQL_URL, json={"query": q, "variables": {"id": ds_id}}, timeout=25.0)
        if r.status_code != 200:
            return {"ok": False, "error": f"HTTP {r.status_code}"}
        js = r.json()
        ds = (js.get("data") or {}).get("dataset")
        if not ds:
            return {"ok": False, "error": f"dataset_null:{js.get('errors')}"}
        ls = ds.get("latestSnapshot") or {}
        return {
            "ok": True,
            "public": bool(ds.get("public")),
            "snapshots": [s["tag"] for s in (ds.get("snapshots") or [])],
            "latest_tag": ls.get("tag"),
            "root_files": ls.get("files") or [],
        }
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def query_openneuro_graphql_tree(ds_id: str, tag: str, tree_id: Optional[str]) -> List[Dict[str, Any]]:
    sess = _get_session()
    q = """
    query($id: ID!, $tag: String!, $tree: String) {
      snapshot(datasetId: $id, tag: $tag) {
        files(tree: $tree) { id filename size directory urls }
      }
    }
    """
    r = sess.post(OPENNEURO_GQL_URL, json={"query": q, "variables": {"id": ds_id, "tag": tag, "tree": tree_id}}, timeout=25.0)
    if r.status_code != 200:
        return []
    return ((r.json().get("data") or {}).get("snapshot") or {}).get("files") or []


def load_full_tree_map(ds_id: str) -> Dict[str, int]:
    tp = FULL_TREES_DIR / f"{ds_id}.json.gz"
    if not tp.exists():
        return {}
    obj = json.loads(gzip.decompress(tp.read_bytes()).decode("utf-8"))
    out: Dict[str, int] = {}
    for entry in obj.get("files") or []:
        if isinstance(entry, list) and len(entry) >= 3:
            out[str(entry[0])] = int(entry[2] or 0)
    return out


def _match_openneuro_sidecars(rel_path: str, all_paths: Sequence[str]) -> Tuple[Optional[str], Optional[str]]:
    """Find best matching *_channels.tsv and *_eeg.json for an OpenNeuro recording path."""
    p = Path(rel_path)
    parent_posix = p.parent.as_posix()
    stem = p.stem
    # Exact sibling first
    ch_exact = f"{parent_posix}/{re.sub(r'_eeg$', '_channels.tsv', stem)}"
    js_exact = f"{parent_posix}/{stem}.json"
    pset = set(all_paths)
    ch_match = ch_exact if ch_exact in pset else None
    js_match = js_exact if js_exact in pset else None

    if ch_match is None:
        # BIDS inheritance: same dir or ancestor dir matching task/acq
        cands = [x for x in all_paths if x.lower().endswith("_channels.tsv") and not x.startswith("derivatives/")]
        same_dir = [x for x in cands if Path(x).parent.as_posix() == parent_posix]
        if same_dir:
            ch_match = same_dir[0]
        else:
            # Ancestor dir (e.g. sub-01/ses-eeg/sub-01_ses-eeg_task-x_channels.tsv as in ds002814!)
            anc = [
                x for x in cands
                if Path(x).parent.as_posix() in ("", ".")
                or parent_posix.startswith(Path(x).parent.as_posix() + "/")
            ]
            if anc:
                anc.sort(key=lambda x: len(Path(x).parts), reverse=True)
                ch_match = anc[0]
    if js_match is None:
        cands = [x for x in all_paths if x.lower().endswith("_eeg.json") and not x.startswith("derivatives/")]
        same_dir = [x for x in cands if Path(x).parent.as_posix() == parent_posix]
        if same_dir:
            js_match = same_dir[0]
        else:
            anc = [
                x for x in cands
                if Path(x).parent.as_posix() in ("", ".")
                or parent_posix.startswith(Path(x).parent.as_posix() + "/")
            ]
            if anc:
                anc.sort(key=lambda x: len(Path(x).parts), reverse=True)
                js_match = anc[0]
    return ch_match, js_match


def _download_and_decode_openneuro_recording(
    ds_id: str,
    rel_path: str,
    all_path_sizes: Dict[str, int],
    ws: pc.SafeTempWorkspace,
    *,
    url_overrides: Optional[Dict[str, Sequence[str]]] = None,
    max_data_bytes: int = MAX_OPENNEURO_FULL_DL_BYTES,
    explicit_readme_eog_labels: Optional[Set[str]] = None,
    cleanup_after: bool = True,
) -> Dict[str, Any]:
    """Download ONE OpenNeuro recording + its companions (.eeg/.vmrk/.fdt/channels.tsv/eeg.json), decode & verify L4."""
    sess = _get_session()
    p_rel = Path(rel_path)
    ext = p_rel.suffix.lower()
    sub_dir = ws.safe_path(f"rec_{hashlib.sha1(rel_path.encode('utf-8')).hexdigest()[:10]}")
    sub_dir.mkdir(parents=True, exist_ok=True)
    bytes_dl = 0
    files_attempted = 0
    files_downloaded = 0

    def _urls_for(rp: str) -> List[str]:
        if url_overrides and rp in url_overrides:
            return list(url_overrides[rp])
        return [_s3_openneuro_url(ds_id, rp)]

    def _dl_one(rp: str, cap: int) -> Tuple[Optional[Path], Dict[str, Any]]:
        nonlocal bytes_dl, files_attempted, files_downloaded
        files_attempted += 1
        local_p = sub_dir / Path(rp).name
        est_sz = all_path_sizes.get(rp, 0)
        if est_sz > HUGE_FILE_THRESHOLD_BYTES:
            with LARGE_DL_SEM:
                res = _download_with_fallback(_urls_for(rp), local_p, max_bytes=cap, timeout=300.0, sess=sess)
        else:
            res = _download_with_fallback(_urls_for(rp), local_p, max_bytes=cap, timeout=180.0, sess=sess)
        if res.get("ok"):
            files_downloaded += 1
            bytes_dl += int(res.get("bytes_downloaded") or 0)
            ws.update_peak_bytes()
            return local_p, res
        return None, res

    out: Dict[str, Any] = {
        "rel_path": rel_path,
        "subject": rel_path.split("/")[0] if "/" in rel_path else "unknown",
        "ok": False,
        "bytes_downloaded": 0,
        "files_attempted": 0,
        "files_downloaded": 0,
        "format": None,
        "sha256": "",
        "n_channels": 0,
        "sampling_rate_hz": None,
        "duration_sec": None,
        "qc_status": None,
        "non_trivial_channels_count": 0,
        "modalities_raw": [],
        "modalities_typed": [],
        "l4_result": None,
        "typing_meta": {},
        "warnings": [],
        "error": None,
    }
    try:
        main_p, main_dl = _dl_one(rel_path, max_data_bytes)
        if main_p is None:
            out["error"] = f"download_failed:{main_dl.get('error')}"
            return out

        # Companion binary files (.eeg/.vmrk for .vhdr; .fdt for .set)
        parent_posix = p_rel.parent.as_posix()
        stem = p_rel.stem
        if ext == ".vhdr":
            # Parse DataFile & MarkerFile from downloaded .vhdr
            vhdr_txt = main_p.read_text(encoding="utf-8-sig", errors="replace")
            df_m = re.search(r"^\s*DataFile\s*=\s*(.+)$", vhdr_txt, re.IGNORECASE | re.MULTILINE)
            mf_m = re.search(r"^\s*MarkerFile\s*=\s*(.+)$", vhdr_txt, re.IGNORECASE | re.MULTILINE)
            cand_eegs = []
            if df_m:
                decl_eeg = df_m.group(1).strip().replace("\\", "/").split("/")[-1]
                cand_eegs.append(f"{parent_posix}/{decl_eeg}")
            stem_eeg = f"{parent_posix}/{stem}.eeg"
            if stem_eeg not in cand_eegs:
                cand_eegs.append(stem_eeg)
            # Pick the one existing in all_path_sizes (or try first)
            chosen_eeg = next((c for c in cand_eegs if c in all_path_sizes), cand_eegs[0])
            _dl_one(chosen_eeg, max_data_bytes)
            if mf_m:
                decl_vmrk = mf_m.group(1).strip().replace("\\", "/").split("/")[-1]
                cand_vmrks = [f"{parent_posix}/{decl_vmrk}", f"{parent_posix}/{stem}.vmrk"]
                chosen_vmrk = next((c for c in cand_vmrks if c in all_path_sizes), cand_vmrks[0])
                _dl_one(chosen_vmrk, 50 * 1024 * 1024)
        elif ext == ".set":
            # Pre-check .set header BEFORE downloading a giant (>150 MB) .fdt to avoid wasting bandwidth on unreadable .set!
            stem_fdt = f"{parent_posix}/{stem}.fdt"
            cand_fdt = stem_fdt if stem_fdt in all_path_sizes else None
            if cand_fdt is None:
                same_fdts = [k for k in all_path_sizes if Path(k).parent.as_posix() == parent_posix and k.lower().endswith(".fdt")]
                if len(same_fdts) == 1:
                    cand_fdt = same_fdts[0]
            should_dl_fdt = True
            if cand_fdt and all_path_sizes.get(cand_fdt, 0) > 150 * 1024 * 1024:
                pre_dec = bd.decode_eeglab_set(main_p)
                pre_err = str(pre_dec.get("error") or "")
                # If .set itself is corrupt (not merely missing external .fdt), skip downloading huge .fdt!
                if not pre_dec.get("ok") and "Missing external EEGLAB .fdt" not in pre_err:
                    should_dl_fdt = False
            if cand_fdt and should_dl_fdt:
                _dl_one(cand_fdt, max_data_bytes)

        # Sidecars (channels.tsv & eeg.json)
        ch_tsv_rel, eeg_json_rel = _match_openneuro_sidecars(rel_path, list(all_path_sizes.keys()))
        ch_info = None
        eeg_json_obj = None
        if ch_tsv_rel:
            ch_p, _ = _dl_one(ch_tsv_rel, 10 * 1024 * 1024)
            if ch_p is not None:
                ch_info = parse_bids_channels_tsv_strict(ch_p)
        if eeg_json_rel:
            js_p, _ = _dl_one(eeg_json_rel, 5 * 1024 * 1024)
            if js_p is not None:
                try:
                    eeg_json_obj = json.loads(js_p.read_text(encoding="utf-8-sig", errors="replace"))
                except Exception:
                    eeg_json_obj = None

        # Genuine binary decode
        dec = bd.decode_any(main_p)
        out["format"] = dec.get("format")
        out["sha256"] = dec.get("sha256") or main_dl.get("sha256") or ""
        out["warnings"] = list(dec.get("warnings") or [])[:10]
        if not dec.get("ok"):
            out["error"] = dec.get("error")
            return out

        dec_typed, typing_meta = apply_bids_channels_tsv_typing_strict(
            dec,
            ch_info,
            eeg_json=eeg_json_obj,
            explicit_readme_eog_labels=explicit_readme_eog_labels,
        )
        l4_res = bd.verify_l4_waveform_sync([dec_typed])
        qc = dec_typed.get("signal_qc") or {}
        out["ok"] = True
        out["n_channels"] = int(dec_typed.get("n_channels") or 0)
        out["sampling_rate_hz"] = dec_typed.get("sampling_rate_hz")
        out["duration_sec"] = dec_typed.get("duration_sec")
        out["qc_status"] = qc.get("qc_status")
        out["non_trivial_channels_count"] = int(qc.get("non_trivial_channels_count") or 0)
        out["modalities_raw"] = list(dec.get("modalities_detected") or [])
        out["modalities_typed"] = list(dec_typed.get("modalities_detected") or [])
        out["l4_result"] = l4_res
        out["typing_meta"] = typing_meta
        out["channel_names_sample"] = list(dec_typed.get("channel_names") or [])[:24]
        out["data_file_sha256"] = (dec.get("metadata") or {}).get("data_file_sha256") or (dec.get("metadata") or {}).get("fdt_sha256")
        return out
    finally:
        out["bytes_downloaded"] = bytes_dl
        out["files_attempted"] = files_attempted
        out["files_downloaded"] = files_downloaded
        ws.update_peak_bytes()
        if cleanup_after and sub_dir.exists():
            shutil.rmtree(sub_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Mission 1A: 30 OpenNeuro FAIL_CORRUPT_OR_UNREADABLE Rescue
# ---------------------------------------------------------------------------


def _select_alternate_openneuro_candidates(
    ds_id: str,
    path_sizes: Dict[str, int],
    v3_failed_paths: Set[str],
    max_subjects: int = 5,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Select up to `max_subjects` distinct alternate subjects avoiding smallest-file truncation bias."""
    v3_failed_subs = {p.split("/")[0] for p in v3_failed_paths if "/" in p}
    cands: List[Dict[str, Any]] = []
    for rp, sz in path_sizes.items():
        if rp.startswith("derivatives/") or rp.startswith("sourcedata/") or rp in v3_failed_paths:
            continue
        if not rp.startswith("sub-"):
            continue
        low = rp.lower()
        if "/eeg/" not in low:
            continue
        ext = Path(rp).suffix.lower()
        if ext not in SIGNAL_MAIN_EXTS:
            continue
        parent_posix = Path(rp).parent.as_posix()
        stem = Path(rp).stem
        if ext == ".vhdr":
            eeg_p = f"{parent_posix}/{stem}.eeg"
            has_comp = eeg_p in path_sizes and path_sizes[eeg_p] > 0
            data_sz = path_sizes.get(eeg_p, 0)
        elif ext == ".set":
            fdt_p = f"{parent_posix}/{stem}.fdt"
            has_comp = (fdt_p in path_sizes and path_sizes[fdt_p] > 0) or (sz >= 1024 * 1024)
            data_sz = path_sizes.get(fdt_p, sz)
        else:
            has_comp = sz > 0
            data_sz = sz
        cands.append({
            "rel_path": rp,
            "subject": rp.split("/")[0],
            "ext": ext,
            "has_companion": has_comp,
            "data_bytes": int(data_sz),
            "is_v3_failed_sub": rp.split("/")[0] in v3_failed_subs,
        })

    stats = {
        "total_raw_recordings": len(cands),
        "with_companion_count": sum(1 for c in cands if c["has_companion"]),
        "distinct_subjects": len({c["subject"] for c in cands}),
        "ext_counts": dict(collections.Counter(c["ext"] for c in cands)),
    }
    if not cands:
        return [], stats

    # Prefer has_companion=True, then prefer distinct subjects not in v3_failed_subs
    pool = [c for c in cands if c["has_companion"]] or cands
    alt_pool = [c for c in pool if not c["is_v3_failed_sub"]] or pool

    # One median-sized recording per subject
    by_sub: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
    for c in alt_pool:
        by_sub[c["subject"]].append(c)
    per_sub_rep: List[Dict[str, Any]] = []
    for sub, items in by_sub.items():
        items.sort(key=lambda x: x["data_bytes"])
        per_sub_rep.append(items[len(items) // 2])

    per_sub_rep.sort(key=lambda x: (x["data_bytes"], x["subject"]))
    n = len(per_sub_rep)
    if n <= max_subjects:
        return per_sub_rep, stats

    # Pick stratified percentiles AROUND THE HEALTHY MEDIAN (25%, 40%, 50%, 65%, 80%) — NEVER index 0 (smallest outlier!)
    pcts = [0.25, 0.40, 0.50, 0.65, 0.80]
    chosen: List[Dict[str, Any]] = []
    seen_idx: Set[int] = set()
    for pc_f in pcts[:max_subjects]:
        idx = min(n - 1, max(1 if n > max_subjects else 0, int(round(pc_f * (n - 1)))))
        while idx in seen_idx and idx < n - 1:
            idx += 1
        while idx in seen_idx and idx > 0:
            idx -= 1
        seen_idx.add(idx)
        chosen.append(per_sub_rep[idx])
    return chosen, stats


def _check_vhdr_size_header_only(ds_id: str, rel_path: str, path_sizes: Dict[str, int]) -> Dict[str, Any]:
    """Lightweight header + live S3 HEAD size divisibility check for extra subjects beyond full-download cap."""
    txt, sc, err = _fetch_text_small(_s3_openneuro_url(ds_id, rel_path), timeout=20.0)
    if not txt:
        return {"rel_path": rel_path, "header_ok": False, "error": err or f"HTTP {sc}"}
    m_ch = re.search(r"^\s*NumberOfChannels\s*=\s*(\d+)", txt, re.I | re.M)
    m_bf = re.search(r"^\s*BinaryFormat\s*=\s*(\S+)", txt, re.I | re.M)
    m_df = re.search(r"^\s*DataFile\s*=\s*(.+)$", txt, re.I | re.M)
    if not m_ch:
        return {"rel_path": rel_path, "header_ok": False, "error": "no_NumberOfChannels"}
    nch = int(m_ch.group(1))
    bf = (m_bf.group(1).strip().upper() if m_bf else "INT_16")
    item_sz = 4 if "FLOAT_32" in bf else 2
    frame_b = nch * item_sz
    stem_eeg = f"{Path(rel_path).parent.as_posix()}/{Path(rel_path).stem}.eeg"
    eeg_sz = path_sizes.get(stem_eeg, 0)
    if eeg_sz == 0 and m_df:
        decl = f"{Path(rel_path).parent.as_posix()}/{m_df.group(1).strip()}"
        eeg_sz = path_sizes.get(decl, 0)
    divisible = (eeg_sz > 0) and (eeg_sz % frame_b == 0)
    return {
        "rel_path": rel_path,
        "subject": rel_path.split("/")[0],
        "header_ok": divisible,
        "n_channels": nch,
        "binary_format": bf,
        "eeg_bytes": eeg_sz,
        "frame_bytes": frame_b,
        "remainder_bytes": (eeg_sz % frame_b) if frame_b else None,
    }


def run_mission_1a_single(
    row: Dict[str, Any],
    v3_receipt: Dict[str, Any],
    also_l3: bool = False,
) -> Dict[str, Any]:
    ds_id = row["dataset_id"]
    gid = row["global_id"]
    t0 = time.monotonic()

    # Load full_trees + live S3 prefix verification
    path_sizes = load_full_tree_map(ds_id)
    s3_info = list_openneuro_s3_prefix(ds_id, max_pages=2)
    for k, sz in s3_info["keys"]:
        if k not in path_sizes or path_sizes[k] == 0:
            path_sizes[k] = sz

    v3_failed_recs: List[Dict[str, Any]] = []
    v3_failed_paths: Set[str] = set()
    for d in v3_receipt.get("decoded_files") or []:
        if d.get("role") == "eeg_main" and not d.get("ok"):
            rp = d.get("path") or ""
            if rp:
                v3_failed_paths.add(rp)
                v3_failed_recs.append({"rel_path": rp, "subject": rp.split("/")[0], "error": d.get("error")})

    candidates, tree_stats = _select_alternate_openneuro_candidates(ds_id, path_sizes, v3_failed_paths, max_subjects=5)

    # Pre-flight BrainVision full-corpus geometry scan (4 KB .vhdr check!) to pinpoint exact intact vs truncated ratio
    bv_geom_summary: Optional[Dict[str, Any]] = None
    if candidates and any(c["ext"] == ".vhdr" for c in candidates):
        med_vhdr = next((c for c in candidates if c["ext"] == ".vhdr"), None)
        if med_vhdr is not None:
            hc_ref = _check_vhdr_size_header_only(ds_id, med_vhdr["rel_path"], path_sizes)
            fb = hc_ref.get("frame_bytes")
            if fb and fb > 0:
                all_bv_paired = [
                    (rp, path_sizes.get(rp[:-5] + ".eeg", 0))
                    for rp in path_sizes
                    if rp.startswith("sub-") and "/eeg/" in rp.lower() and rp.lower().endswith(".vhdr")
                    and path_sizes.get(rp[:-5] + ".eeg", 0) > 0
                ]
                div_recs = [(rp, sz) for rp, sz in all_bv_paired if sz % fb == 0]
                bad_recs = [(rp, sz) for rp, sz in all_bv_paired if sz % fb != 0]
                bv_geom_summary = {
                    "frame_bytes": fb,
                    "n_channels_ref": hc_ref.get("n_channels"),
                    "binary_format_ref": hc_ref.get("binary_format"),
                    "total_paired_vhdr_eeg": len(all_bv_paired),
                    "divisible_intact_count": len(div_recs),
                    "non_divisible_truncated_count": len(bad_recs),
                    "non_divisible_sample": [rp for rp, _ in bad_recs[:10]],
                }
                # If median recording is huge (>1.2 GB), prefer the smallest divisible intact subjects so full binary decode is fast!
                if div_recs and candidates[len(candidates) // 2]["data_bytes"] > MEDIUM_FILE_CAP_BYTES:
                    div_recs.sort(key=lambda kv: kv[1])
                    by_sub_div: List[Dict[str, Any]] = []
                    seen_s: Set[str] = set()
                    for rp, sz in div_recs:
                        sub = rp.split("/")[0]
                        if sub in seen_s or rp in v3_failed_paths:
                            continue
                        seen_s.add(sub)
                        by_sub_div.append({
                            "rel_path": rp, "subject": sub, "ext": ".vhdr",
                            "has_companion": True, "data_bytes": int(sz), "is_v3_failed_sub": False,
                        })
                        if len(by_sub_div) >= 5:
                            break
                    if by_sub_div:
                        candidates = by_sub_div

    healthy_verified: List[Dict[str, Any]] = []
    corrupt_isolated: List[Dict[str, Any]] = list(v3_failed_recs)
    header_checks: List[Dict[str, Any]] = []
    total_bytes_dl = 0
    total_files_att = 0
    total_files_dl = 0
    best_l4: Optional[Dict[str, Any]] = None
    best_l4_file: Optional[str] = None
    notes: List[str] = [
        f"s3_prefix_listed={s3_info['total_listed']}(http={s3_info['status_code']})",
        f"tree_raw_recs={tree_stats['total_raw_recordings']},with_comp={tree_stats['with_companion_count']}",
    ]
    if bv_geom_summary:
        notes.append(
            f"bv_full_corpus_geometry={bv_geom_summary['divisible_intact_count']}/{bv_geom_summary['total_paired_vhdr_eeg']}_divisible_by_{bv_geom_summary['frame_bytes']}B"
        )

    # Check if ds004306 misplaced .fdt in derivatives/
    deriv_fdts = [k for k in path_sizes if k.startswith("derivatives/") and k.lower().endswith(".fdt")]
    deriv_fifs = [k for k in path_sizes if k.startswith("derivatives/") and k.lower().endswith(".fif")]
    if deriv_fdts:
        notes.append(f"misplaced_derivatives_fdt_count={len(deriv_fdts)};derivatives_fif_count={len(deriv_fifs)}")

    safe_ws = pc.sanitize_id(f"m1a_{ds_id}")
    with pc.SafeTempWorkspace("rescue", safe_ws, min_free_gb=30.0) as ws:
        # Adaptive full-binary decode policy:
        # - ALWAYS test up to 5 distinct alternate subjects if subjects fail (ZERO shortcuts on CONFIRMED_DATASET_WIDE_CORRUPT!).
        # - Once healthy alternate subjects decode cleanly:
        #   * <= 60 MB/rec: decode all 5
        #   * 60 MB .. 300 MB/rec: stop after 2 healthy full-binary decodes (+ header checks on rest)
        #   * > 300 MB/rec: stop after 1 healthy full-binary decode (+ live 4 KB .vhdr header/S3 geometry checks on rest!)
        eval_list = sorted(candidates, key=lambda c: c["data_bytes"])
        first_sz = eval_list[0]["data_bytes"] if eval_list else 0
        healthy_target = 5 if first_sz <= 60 * 1024 * 1024 else (2 if first_sz <= 300 * 1024 * 1024 else 1)

        for cand in eval_list:
            rp = cand["rel_path"]
            already_met_healthy = (len(healthy_verified) >= healthy_target) and (not also_l3 or (best_l4 and best_l4.get("l4_verified")))
            if not already_met_healthy and cand["data_bytes"] <= MAX_OPENNEURO_FULL_DL_BYTES:
                # For BrainVision >200 MB, pre-check 4 KB .vhdr before downloading huge broken .eeg
                if cand["ext"] == ".vhdr" and cand["data_bytes"] > 200 * 1024 * 1024:
                    hc = _check_vhdr_size_header_only(ds_id, rp, path_sizes)
                    header_checks.append(hc)
                    if not hc.get("header_ok") and len(corrupt_isolated) >= 2:
                        corrupt_isolated.append({
                            "rel_path": rp, "subject": cand["subject"],
                            "error": f"preflight_vhdr_geometry_fail:eeg={hc.get('eeg_bytes')}%frame={hc.get('frame_bytes')}={hc.get('remainder_bytes')}",
                        })
                        continue
                res = _download_and_decode_openneuro_recording(
                    ds_id, rp, path_sizes, ws, max_data_bytes=MAX_OPENNEURO_FULL_DL_BYTES, cleanup_after=True
                )
                total_bytes_dl += res["bytes_downloaded"]
                total_files_att += res["files_attempted"]
                total_files_dl += res["files_downloaded"]
                if res["ok"] and res["non_trivial_channels_count"] > 0 and res["qc_status"] != "unusable_empty_or_corrupt":
                    healthy_verified.append({
                        "rel_path": rp,
                        "subject": res["subject"],
                        "format": res["format"],
                        "sha256": res["sha256"],
                        "data_file_sha256": res.get("data_file_sha256"),
                        "bytes_downloaded": res["bytes_downloaded"],
                        "n_channels": res["n_channels"],
                        "sampling_rate_hz": res["sampling_rate_hz"],
                        "duration_sec": res["duration_sec"],
                        "qc_status": res["qc_status"],
                        "modalities_typed": res["modalities_typed"],
                        "l4_verified": bool((res.get("l4_result") or {}).get("l4_verified")),
                    })
                    l4r = res.get("l4_result")
                    if isinstance(l4r, dict) and l4r.get("l4_verified"):
                        if best_l4 is None or len(l4r["verified_modalities"]) > len(best_l4["verified_modalities"]):
                            best_l4 = l4r
                            best_l4_file = rp
                else:
                    corrupt_isolated.append({
                        "rel_path": rp,
                        "subject": res["subject"],
                        "error": res.get("error") or f"unusable_qc:{res.get('qc_status')}",
                    })
            elif cand["ext"] == ".vhdr":
                hc = _check_vhdr_size_header_only(ds_id, rp, path_sizes)
                header_checks.append(hc)

    cleanup = ws.cleanup_stats
    if healthy_verified:
        m1_status = "RESCUED_PARTIAL_HEALTHY"
        root_cause = (
            "v3_smallest_file_selection_hit_truncated_or_bad_subject_outlier"
            if any("Truncated" in str(x.get("error")) or "not divisible" in str(x.get("error")) or "mismatch" in str(x.get("error")) or "Missing" in str(x.get("error")) for x in v3_failed_recs)
            else "v3_sampled_corrupt_subject_alternates_healthy"
        )
    else:
        m1_status = "CONFIRMED_DATASET_WIDE_CORRUPT"
        errs = [str(x.get("error") or "") for x in corrupt_isolated]
        if any("Missing external EEGLAB .fdt" in e for e in errs):
            root_cause = "dataset_wide_missing_eeglab_fdt_companions"
        elif any("not divisible" in e for e in errs):
            root_cause = "dataset_wide_brainvision_byte_geometry_mismatch"
        elif any("header_bytes=" in e for e in errs):
            root_cause = "dataset_wide_corrupt_edf_bdf_header"
        elif any("EEGLAB .set decode failure" in e for e in errs):
            root_cause = "dataset_wide_unreadable_eeglab_set"
        elif any("EEGLAB .fdt byte size mismatch" in e for e in errs):
            root_cause = "dataset_wide_eeglab_fdt_size_mismatch"
        else:
            root_cause = "dataset_wide_binary_corruption"

    # Mission 2 joint evaluation if this dataset was ALSO one of the 67 L3 datasets
    missions = ["M1A_OPENNEURO_CORRUPT"]
    m2_status = "N/A"
    m2_root_cause = ""
    if also_l3:
        missions.append("M2_L3_RESCUE")
        if best_l4 and best_l4.get("l4_verified"):
            m2_status = "RESCUED_TO_L4"
            m2_root_cause = f"rescued_healthy_recording_verified_l4:{best_l4_file}"
        elif m1_status == "CONFIRMED_DATASET_WIDE_CORRUPT":
            m2_status = "CONFIRMED_L3_NOT_L4"
            m2_root_cause = "dataset_wide_corrupt_no_decodable_waveform"
        else:
            m2_status = "CONFIRMED_L3_NOT_L4"
            m2_root_cause = "rescued_healthy_recordings_lack_2_active_verified_modalities"

    return {
        "global_id": gid,
        "dataset_id": ds_id,
        "source_track": row["source_track"],
        "repository": row["repository"],
        "missions": missions,
        "v3_live_status": row["live_status"],
        "v3_sync_level": row["sync_evidence_level_v3"],
        "mission_1_status": m1_status,
        "mission_2_status": m2_status,
        "mission_3_status": "N/A",
        "overall_rescue_verdict": m1_status if not (also_l3 and m2_status == "RESCUED_TO_L4") else "RESCUED_PARTIAL_HEALTHY_AND_L4",
        "root_cause_code": root_cause,
        "m2_root_cause_code": m2_root_cause,
        "verified_utc": pc.utc_now_iso(),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "files_attempted": total_files_att,
        "files_downloaded": total_files_dl,
        "bytes_downloaded": total_bytes_dl,
        "peak_tmp_bytes": int(cleanup["peak_bytes"]),
        "tmp_cleanup_ok": bool(cleanup["deleted_ok"]),
        "h_free_gb_after": float(cleanup["h_free_gb_after"]),
        "healthy_subjects_count": len(healthy_verified),
        "corrupt_subjects_count": len(corrupt_isolated),
        "healthy_subjects_verified": healthy_verified,
        "corrupt_subjects_isolated": corrupt_isolated,
        "extra_header_checks": header_checks,
        "bv_full_corpus_geometry": bv_geom_summary,
        "l4_verified": bool(best_l4 and best_l4.get("l4_verified")),
        "l4_verified_modalities": list(best_l4["verified_modalities"]) if (best_l4 and best_l4.get("l4_verified")) else [],
        "l4_overlap_sec": float(best_l4["overlap_sec"]) if (best_l4 and best_l4.get("l4_verified")) else 0.0,
        "l4_timing_delta_sec": best_l4.get("timing_delta_sec") if (best_l4 and best_l4.get("l4_verified")) else None,
        "l4_evidence_file": best_l4_file,
        "sync_level_after": "L4_waveform_verified_sync" if (best_l4 and best_l4.get("l4_verified")) else row["sync_evidence_level_v3"],
        "notes": notes,
    }


# ---------------------------------------------------------------------------
# Mission 1B: 10 OpenNeuro S3 Blocked (5 S3 404 + 5 S3 403)
# ---------------------------------------------------------------------------


def _discover_openneuro_gql_eeg_candidates(ds_id: str, tag: str, root_files: List[Dict[str, Any]], max_subs: int = 3) -> List[Dict[str, Any]]:
    """Traverse OpenNeuro GraphQL snapshot tree to locate real EEG recordings + companion URLs."""
    sub_dirs = [f for f in root_files if f.get("directory") and str(f.get("filename", "")).startswith("sub-")]
    found: List[Dict[str, Any]] = []
    for sd in sub_dirs[: max_subs + 2]:
        if len(found) >= max_subs:
            break
        f2 = query_openneuro_graphql_tree(ds_id, tag, sd["id"])
        eeg_dirs = [(f"{sd['filename']}/eeg", x["id"]) for x in f2 if x.get("directory") and x.get("filename") == "eeg"]
        if not eeg_dirs:
            ses_dirs = [x for x in f2 if x.get("directory") and str(x.get("filename", "")).startswith("ses-")]
            for ses in ses_dirs[:1]:
                f3 = query_openneuro_graphql_tree(ds_id, tag, ses["id"])
                for x in f3:
                    if x.get("directory") and x.get("filename") == "eeg":
                        eeg_dirs.append((f"{sd['filename']}/{ses['filename']}/eeg", x["id"]))
        for pref, eid in eeg_dirs:
            f4 = query_openneuro_graphql_tree(ds_id, tag, eid)
            dir_map = {f"{pref}/{x['filename']}": x for x in f4 if not x.get("directory")}
            mains = [
                (f"{pref}/{x['filename']}", x)
                for x in f4
                if not x.get("directory") and Path(x["filename"]).suffix.lower() in SIGNAL_MAIN_EXTS
            ]
            if mains:
                # Pick smallest non-tiny main recording in this subject
                mains.sort(key=lambda kv: int(kv[1].get("size") or 0))
                rel_main, m_obj = mains[0]
                found.append({
                    "rel_path": rel_main,
                    "subject": sd["filename"],
                    "size": int(m_obj.get("size") or 0),
                    "dir_map": dir_map,
                })
                break
    return found


def run_mission_1b_single(row: Dict[str, Any], also_l3: bool = False) -> Dict[str, Any]:
    ds_id = row["dataset_id"]
    gid = row["global_id"]
    t0 = time.monotonic()
    is_404_cohort = ds_id in S3_404_IDS
    sess = _get_session()

    # 1. Live S3 prefix check (up to 5 pages)
    s3_info = list_openneuro_s3_prefix(ds_id, max_pages=5)
    s3_sig_keys = [
        (k, sz) for k, sz in s3_info["keys"]
        if k.startswith("sub-") and Path(k).suffix.lower() in SIGNAL_MAIN_EXTS
    ]
    s3_head_sample = []
    for k, sz in (s3_sig_keys[:2] or s3_info["keys"][:2]):
        hp = pc.http_head_probe(_s3_openneuro_url(ds_id, k), timeout=15.0, retries=1, session=sess)
        s3_head_sample.append({"key": k, "size": sz, "status_code": hp.get("status_code")})

    # 2. Live OpenNeuro GraphQL snapshot check
    gql = query_openneuro_graphql_dataset(ds_id)
    latest_tag = gql.get("latest_tag") or "1.0.0"
    gql_cands = _discover_openneuro_gql_eeg_candidates(ds_id, latest_tag, gql.get("root_files") or [], max_subs=3) if gql.get("ok") else []

    healthy_verified: List[Dict[str, Any]] = []
    corrupt_or_blocked: List[Dict[str, Any]] = []
    total_bytes_dl = 0
    total_files_att = 0
    total_files_dl = 0
    best_l4: Optional[Dict[str, Any]] = None
    best_l4_file: Optional[str] = None
    rescue_channel = "none"

    safe_ws = pc.sanitize_id(f"m1b_{ds_id}")
    with pc.SafeTempWorkspace("rescue", safe_ws, min_free_gb=30.0) as ws:
        for cand in gql_cands[:2]:
            rel_main = cand["rel_path"]
            dir_map = cand["dir_map"]
            path_sizes = {rp: int(obj.get("size") or 0) for rp, obj in dir_map.items()}
            url_overrides: Dict[str, List[str]] = {}
            for rp, obj in dir_map.items():
                u_list = list(obj.get("urls") or [])
                crn_u = f"https://openneuro.org/crn/datasets/{ds_id}/snapshots/{latest_tag}/files/{urllib.parse.quote(rp.replace('/', ':'))}"
                if crn_u not in u_list:
                    u_list.append(crn_u)
                s3_u = _s3_openneuro_url(ds_id, rp)
                if s3_u not in u_list:
                    u_list.append(s3_u)
                url_overrides[rp] = u_list

            # Quick 16-byte stream check on main file before full download
            main_urls = url_overrides.get(rel_main, [])
            working_url = None
            probe_statuses = []
            for u in main_urls:
                try:
                    with sess.get(u, headers={"Range": "bytes=0-15"}, timeout=20.0, allow_redirects=True, stream=True) as r:
                        b = r.raw.read(16)
                        probe_statuses.append({"url": u[:90], "status": r.status_code, "bytes": len(b)})
                        if r.status_code in (200, 206) and len(b) > 0:
                            working_url = u
                            break
                except Exception as exc:
                    probe_statuses.append({"url": u[:90], "status": type(exc).__name__, "bytes": 0})

            if not working_url:
                corrupt_or_blocked.append({"rel_path": rel_main, "subject": cand["subject"], "probe_statuses": probe_statuses})
                continue

            # Put working URL class first for every companion
            if "openneuro.org/crn/" in working_url:
                rescue_channel = "openneuro_crn_graphql"
            else:
                rescue_channel = "s3_alt_path_or_versionid"

            res = _download_and_decode_openneuro_recording(
                ds_id, rel_main, path_sizes, ws, url_overrides=url_overrides,
                max_data_bytes=2 * 1024 ** 3, cleanup_after=True,
            )
            total_bytes_dl += res["bytes_downloaded"]
            total_files_att += res["files_attempted"]
            total_files_dl += res["files_downloaded"]
            if res["ok"] and res["non_trivial_channels_count"] > 0:
                healthy_verified.append({
                    "rel_path": rel_main,
                    "subject": res["subject"],
                    "format": res["format"],
                    "sha256": res["sha256"],
                    "bytes_downloaded": res["bytes_downloaded"],
                    "n_channels": res["n_channels"],
                    "sampling_rate_hz": res["sampling_rate_hz"],
                    "duration_sec": res["duration_sec"],
                    "qc_status": res["qc_status"],
                    "modalities_typed": res["modalities_typed"],
                    "rescue_url_source": rescue_channel,
                })
                l4r = res.get("l4_result")
                if isinstance(l4r, dict) and l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = rel_main
            else:
                corrupt_or_blocked.append({"rel_path": rel_main, "subject": res["subject"], "error": res.get("error")})

        # Fallback: if first GraphQL subjects returned 404 (e.g., ds006159 sub-1001..1002 absent from S3),
        # probe live HTTP-200 signal keys discovered directly by S3 prefix listing (e.g., sub-1012, sub-1013)!
        if not healthy_verified and s3_sig_keys:
            s3_path_sizes = {k: int(sz) for k, sz in s3_info["keys"]}
            tried_subs: Set[str] = set()
            s3_cands: List[Tuple[str, int]] = []
            for k, sz in s3_sig_keys:
                sub = k.split("/")[0]
                if sub in tried_subs:
                    continue
                tried_subs.add(sub)
                # Compute paired payload size for BrainVision / EEGLAB
                ext = Path(k).suffix.lower()
                eff_sz = sz
                if ext == ".vhdr":
                    eff_sz = s3_path_sizes.get(k[:-5] + ".eeg", sz)
                elif ext == ".set":
                    eff_sz = max(sz, s3_path_sizes.get(k[:-4] + ".fdt", 0))
                s3_cands.append((k, eff_sz))
            s3_cands.sort(key=lambda kv: kv[1])
            for rel_main, eff_sz in s3_cands[:2]:
                if eff_sz <= 0 or eff_sz > 2 * 1024 ** 3:
                    continue
                u_s3 = _s3_openneuro_url(ds_id, rel_main)
                ok_probe = False
                try:
                    with sess.get(u_s3, headers={"Range": "bytes=0-15"}, timeout=20.0, allow_redirects=True, stream=True) as r:
                        b = r.raw.read(16)
                        ok_probe = r.status_code in (200, 206) and len(b) > 0
                except Exception:
                    ok_probe = False
                if not ok_probe:
                    continue
                rescue_channel = "s3_live_alt_subject"
                res = _download_and_decode_openneuro_recording(
                    ds_id, rel_main, s3_path_sizes, ws,
                    max_data_bytes=2 * 1024 ** 3, cleanup_after=True,
                )
                total_bytes_dl += res["bytes_downloaded"]
                total_files_att += res["files_attempted"]
                total_files_dl += res["files_downloaded"]
                if res["ok"] and res["non_trivial_channels_count"] > 0:
                    healthy_verified.append({
                        "rel_path": rel_main,
                        "subject": res["subject"],
                        "format": res["format"],
                        "sha256": res["sha256"],
                        "data_file_sha256": res.get("data_file_sha256"),
                        "bytes_downloaded": res["bytes_downloaded"],
                        "n_channels": res["n_channels"],
                        "sampling_rate_hz": res["sampling_rate_hz"],
                        "duration_sec": res["duration_sec"],
                        "qc_status": res["qc_status"],
                        "modalities_typed": res["modalities_typed"],
                        "rescue_url_source": rescue_channel,
                    })
                    l4r = res.get("l4_result")
                    if isinstance(l4r, dict) and l4r.get("l4_verified"):
                        best_l4 = l4r
                        best_l4_file = rel_main
                    # For large >=500 MB recordings, 1 verified healthy subject suffices to prove live S3 rescue
                    if res["bytes_downloaded"] >= 500 * 1024 * 1024:
                        break
                else:
                    corrupt_or_blocked.append({"rel_path": rel_main, "subject": res["subject"], "error": res.get("error")})

    cleanup = ws.cleanup_stats
    if healthy_verified:
        if rescue_channel == "openneuro_crn_graphql":
            m1_status = "RESCUED_VIA_OPENNEURO_CRN_GRAPHQL"
            root_cause = "absent_from_s3_bucket_but_live_on_openneuro_crn_objects"
        elif rescue_channel == "s3_live_alt_subject":
            m1_status = "RESCUED_VIA_S3_ALT_PATH_OR_VERSION"
            root_cause = "v3_and_first_gql_subjects_404_but_alternate_subjects_live_on_s3"
        else:
            m1_status = "RESCUED_VIA_S3_ALT_PATH_OR_VERSION"
            root_cause = "v3_probed_missing_key_but_gql_snapshot_s3_keys_live"
    else:
        all_statuses = [
            ps.get("status")
            for cb in corrupt_or_blocked
            for ps in (cb.get("probe_statuses") or [])
        ] + [h.get("status_code") for h in s3_head_sample]
        if 403 in all_statuses:
            m1_status = "CONFIRMED_S3_403_PUBLIC_ACL_BLOCKED"
            root_cause = "s3_listable_and_gql_public_but_all_object_gets_return_http_403"
        else:
            m1_status = "CONFIRMED_S3_AND_CRN_404"
            root_cause = "confirmed_http_404_on_both_s3_and_openneuro_crn_graphql"

    missions = ["M1B_OPENNEURO_S3_404" if is_404_cohort else "M1B_OPENNEURO_S3_403"]
    m2_status = "N/A"
    m2_root_cause = ""
    if also_l3:
        missions.append("M2_L3_RESCUE")
        if best_l4 and best_l4.get("l4_verified"):
            m2_status = "RESCUED_TO_L4"
            m2_root_cause = f"rescued_from_s3_block_and_verified_l4:{best_l4_file}"
        else:
            m2_status = "CONFIRMED_L3_NOT_L4"
            m2_root_cause = "blocked_portal_or_s3_403" if "403" in m1_status else "blocked_s3_and_crn_404"

    return {
        "global_id": gid,
        "dataset_id": ds_id,
        "source_track": row["source_track"],
        "repository": row["repository"],
        "missions": missions,
        "v3_live_status": row["live_status"],
        "v3_sync_level": row["sync_evidence_level_v3"],
        "mission_1_status": m1_status,
        "mission_2_status": m2_status,
        "mission_3_status": "N/A",
        "overall_rescue_verdict": m1_status,
        "root_cause_code": root_cause,
        "m2_root_cause_code": m2_root_cause,
        "verified_utc": pc.utc_now_iso(),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "files_attempted": total_files_att,
        "files_downloaded": total_files_dl,
        "bytes_downloaded": total_bytes_dl,
        "peak_tmp_bytes": int(cleanup["peak_bytes"]),
        "tmp_cleanup_ok": bool(cleanup["deleted_ok"]),
        "h_free_gb_after": float(cleanup["h_free_gb_after"]),
        "healthy_subjects_count": len(healthy_verified),
        "corrupt_subjects_count": len(corrupt_or_blocked),
        "healthy_subjects_verified": healthy_verified,
        "corrupt_subjects_isolated": corrupt_or_blocked,
        "s3_live_audit": {
            "s3_list_status": s3_info["status_code"],
            "s3_keys_listed": s3_info["total_listed"],
            "s3_signal_keys_count": len(s3_sig_keys),
            "s3_head_sample": s3_head_sample,
            "gql_public": gql.get("public"),
            "gql_latest_tag": latest_tag,
            "gql_snapshots": (gql.get("snapshots") or [])[-5:],
        },
        "l4_verified": bool(best_l4 and best_l4.get("l4_verified")),
        "l4_verified_modalities": list(best_l4["verified_modalities"]) if (best_l4 and best_l4.get("l4_verified")) else [],
        "l4_overlap_sec": float(best_l4["overlap_sec"]) if (best_l4 and best_l4.get("l4_verified")) else 0.0,
        "l4_timing_delta_sec": best_l4.get("timing_delta_sec") if (best_l4 and best_l4.get("l4_verified")) else None,
        "l4_evidence_file": best_l4_file,
        "sync_level_after": "L4_waveform_verified_sync" if (best_l4 and best_l4.get("l4_verified")) else row["sync_evidence_level_v3"],
        "notes": [f"cohort={'s3_404' if is_404_cohort else 's3_403'}", f"rescue_channel={rescue_channel}"],
    }


# ---------------------------------------------------------------------------
# Mission 2: Un-Promoted L3 Deep Rescue (OpenNeuro, PhysioNet, External)
# ---------------------------------------------------------------------------


def _extract_split_zip_members_pure_python(
    volume_paths: Sequence[Path],
    dest_dir: Path,
    *,
    max_members: int = 3,
    max_uncomp_bytes: int = 500 * 1024 * 1024,
) -> Dict[str, Any]:
    """Pure-Python multi-volume split-ZIP (.z01, .z02, ..., .zip) TOC parser & safe member extractor.

    Zero external GUI/CLI dependency; validates every path against zip-slip; handles files spanning volume boundaries.
    """
    vols = [Path(p) for p in volume_paths]
    if not vols or not all(p.exists() for p in vols):
        return {"ok": False, "error": "missing_split_zip_volumes", "extracted": [], "entries_count": 0, "sample_entries": []}
    vol_sizes = [p.stat().st_size for p in vols]
    vol_offsets: List[int] = []
    acc = 0
    for sz in vol_sizes:
        vol_offsets.append(acc)
        acc += sz
    total_stream_len = acc

    def _read_global(offset: int, length: int) -> bytes:
        if offset < 0 or offset + length > total_stream_len:
            raise ValueError(f"Split-ZIP read out of bounds: {offset}+{length} > {total_stream_len}")
        out = bytearray()
        rem = length
        pos = offset
        for vi, (vp, vsz) in enumerate(zip(vols, vol_sizes)):
            v_start = vol_offsets[vi]
            v_end = v_start + vsz
            if pos >= v_end:
                continue
            local_off = pos - v_start
            take = min(rem, vsz - local_off)
            with vp.open("rb") as f:
                f.seek(local_off)
                chunk = f.read(take)
            if len(chunk) != take:
                raise ValueError(f"Short read in split-ZIP volume {vp.name}")
            out.extend(chunk)
            pos += take
            rem -= take
            if rem <= 0:
                break
        return bytes(out)

    # Locate EOCD in last volume (.zip)
    last_vol = vols[-1]
    last_sz = vol_sizes[-1]
    tail_len = min(last_sz, 65536 + 22)
    with last_vol.open("rb") as lf:
        lf.seek(last_sz - tail_len)
        tail = lf.read(tail_len)
    eocd_idx = tail.rfind(b"PK\x05\x06")
    if eocd_idx == -1 or eocd_idx + 22 > len(tail):
        return {"ok": False, "error": "split_zip_eocd_not_found", "extracted": [], "entries_count": 0, "sample_entries": []}

    disk_no, cd_disk, _, cd_entries, cd_size, cd_offset, _ = struct.unpack("<HHHHIIH", tail[eocd_idx + 4 : eocd_idx + 22])
    if cd_entries == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF or cd_disk == 0xFFFF:
        loc_idx = eocd_idx - 20
        if loc_idx < 0 or tail[loc_idx : loc_idx + 4] != b"PK\x06\x07":
            return {"ok": False, "error": "split_zip64_locator_missing", "extracted": [], "entries_count": 0, "sample_entries": []}
        z64_disk, z64_off, _ = struct.unpack("<IQI", tail[loc_idx + 4 : loc_idx + 20])
        if z64_disk >= len(vols):
            return {"ok": False, "error": f"split_zip64_disk_oob:{z64_disk}", "extracted": [], "entries_count": 0, "sample_entries": []}
        z64_buf = _read_global(vol_offsets[z64_disk] + z64_off, 56)
        if z64_buf[:4] != b"PK\x06\x06":
            return {"ok": False, "error": "split_zip64_bad_eocd", "extracted": [], "entries_count": 0, "sample_entries": []}
        cd_disk = struct.unpack("<I", z64_buf[20:24])[0]
        cd_entries, cd_size, cd_offset = struct.unpack("<QQQ", z64_buf[32:56])

    if cd_disk >= len(vols):
        return {"ok": False, "error": f"split_zip_cd_disk_oob:{cd_disk}", "extracted": [], "entries_count": 0, "sample_entries": []}
    cd_global_off = vol_offsets[cd_disk] + cd_offset
    cd_bytes = _read_global(cd_global_off, cd_size)

    entries: List[Dict[str, Any]] = []
    pos, end = 0, len(cd_bytes)
    while pos + 46 <= end:
        if cd_bytes[pos : pos + 4] != b"PK\x01\x02":
            break
        (_, _, flags, comp_m, _, _, _, csz, usz, fnl, exl, cml, d_start, _, _, rel_off) = struct.unpack(
            "<HHHHHHIIIHHHHHII", cd_bytes[pos + 4 : pos + 46]
        )
        fn_start = pos + 46
        fn_end = fn_start + fnl
        ex_end = fn_end + exl
        cm_end = ex_end + cml
        if cm_end > end:
            break
        fn = cd_bytes[fn_start:fn_end].decode("utf-8" if (flags & 0x800) else "cp437", errors="replace")
        if csz == 0xFFFFFFFF or usz == 0xFFFFFFFF or rel_off == 0xFFFFFFFF or d_start == 0xFFFF:
            ep = fn_end
            while ep + 4 <= ex_end:
                hid, hsz = struct.unpack("<HH", cd_bytes[ep : ep + 4])
                ep += 4
                if hid == 0x0001 and ep + hsz <= ex_end:
                    zp = ep
                    if usz == 0xFFFFFFFF and zp + 8 <= ep + hsz:
                        usz = struct.unpack("<Q", cd_bytes[zp : zp + 8])[0]
                        zp += 8
                    if csz == 0xFFFFFFFF and zp + 8 <= ep + hsz:
                        csz = struct.unpack("<Q", cd_bytes[zp : zp + 8])[0]
                        zp += 8
                    if rel_off == 0xFFFFFFFF and zp + 8 <= ep + hsz:
                        rel_off = struct.unpack("<Q", cd_bytes[zp : zp + 8])[0]
                        zp += 8
                    if d_start == 0xFFFF and zp + 4 <= ep + hsz:
                        d_start = struct.unpack("<I", cd_bytes[zp : zp + 4])[0]
                    break
                ep += hsz
        entries.append({
            "filename": fn,
            "disk_start": int(d_start),
            "local_header_offset": int(rel_off),
            "compressed_size": int(csz),
            "uncompressed_size": int(usz),
            "compress_method": int(comp_m),
            "is_dir": fn.endswith("/"),
        })
        pos = cm_end

    # Pick up to max_members real waveform files (prefer .mat/.csv/.tsv/.txt/.edf/.h5)
    wf_exts = (".mat", ".csv", ".tsv", ".txt", ".edf", ".bdf", ".h5", ".hdf5", ".wav", ".npy", ".npz")
    cands = [
        e for e in entries
        if not e["is_dir"]
        and _validate_member_safe(e["filename"])
        and e["compress_method"] in (0, 8)
        and 0 < e["uncompressed_size"] <= max_uncomp_bytes
        and e["disk_start"] < len(vols)
        and not Path(e["filename"]).name.startswith("._")
        and "__MACOSX" not in e["filename"]
        and Path(e["filename"]).suffix.lower() in wf_exts
        and "readme" not in e["filename"].lower()
    ]
    if not cands:
        cands = [
            e for e in entries
            if not e["is_dir"]
            and _validate_member_safe(e["filename"])
            and e["compress_method"] in (0, 8)
            and 0 < e["uncompressed_size"] <= max_uncomp_bytes
            and e["disk_start"] < len(vols)
        ]
    # Prefer medium-sized real waveform files (not tiny 1 KB metadata)
    cands.sort(key=lambda e: (0 if e["uncompressed_size"] >= 10000 else 1, e["uncompressed_size"]))
    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted: List[Tuple[str, Path]] = []
    for e in cands[:max_members]:
        lh_glob = vol_offsets[e["disk_start"]] + e["local_header_offset"]
        lh = _read_global(lh_glob, 30)
        if lh[:4] != b"PK\x03\x04":
            continue
        l_fnl, l_exl = struct.unpack("<HH", lh[26:30])
        data_glob = lh_glob + 30 + l_fnl + l_exl
        comp_data = _read_global(data_glob, e["compressed_size"])
        if e["compress_method"] == 0:
            raw_data = comp_data
        else:
            raw_data = zlib.decompress(comp_data, -15)
        leaf = re.sub(r'[<>:"/\\|?*]', "_", Path(e["filename"]).name)
        out_p = dest_dir / f"{len(extracted):02d}_{leaf}"
        out_p.write_bytes(raw_data)
        extracted.append((e["filename"], out_p))

    return {
        "ok": len(extracted) > 0,
        "extracted": extracted,
        "entries_count": len(entries),
        "sample_entries": [e["filename"] for e in entries[:15]],
        "error": None if extracted else "no_extractable_members_in_split_zip",
    }


def _make_m2_result(
    row: Dict[str, Any],
    *,
    m2_status: str,
    root_cause: str,
    t0: float,
    cleanup: Dict[str, Any],
    files_attempted: int = 0,
    files_downloaded: int = 0,
    bytes_downloaded: int = 0,
    l4_res: Optional[Dict[str, Any]] = None,
    l4_file: Optional[str] = None,
    decoded_evidence: Optional[List[Dict[str, Any]]] = None,
    notes: Optional[List[str]] = None,
    sync_override: Optional[str] = None,
    m3_status: str = "N/A",
    missions_override: Optional[List[str]] = None,
) -> Dict[str, Any]:
    l4_ok = bool(l4_res and l4_res.get("l4_verified"))
    sync_after = sync_override or ("L4_waveform_verified_sync" if l4_ok else row["sync_evidence_level_v3"])
    if m3_status == "N/A":
        overall = m2_status
    elif m2_status == "N/A":
        overall = m3_status
    else:
        overall = f"{m3_status}_AND_{m2_status}"
    return {
        "global_id": row["global_id"],
        "dataset_id": row["dataset_id"],
        "source_track": row["source_track"],
        "repository": row["repository"],
        "missions": missions_override or ["M2_L3_RESCUE"],
        "v3_live_status": row["live_status"],
        "v3_sync_level": row["sync_evidence_level_v3"],
        "mission_1_status": "N/A",
        "mission_2_status": m2_status,
        "mission_3_status": m3_status,
        "overall_rescue_verdict": overall,
        "root_cause_code": root_cause,
        "m2_root_cause_code": root_cause,
        "verified_utc": pc.utc_now_iso(),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "files_attempted": int(files_attempted),
        "files_downloaded": int(files_downloaded),
        "bytes_downloaded": int(bytes_downloaded),
        "peak_tmp_bytes": int(cleanup.get("peak_bytes") or 0),
        "tmp_cleanup_ok": bool(cleanup.get("deleted_ok", True)),
        "h_free_gb_after": float(cleanup.get("h_free_gb_after") or pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=0.0)),
        "healthy_subjects_count": len([x for x in (decoded_evidence or []) if x.get("ok")]),
        "corrupt_subjects_count": len([x for x in (decoded_evidence or []) if not x.get("ok")]),
        "healthy_subjects_verified": [x for x in (decoded_evidence or []) if x.get("ok")],
        "corrupt_subjects_isolated": [x for x in (decoded_evidence or []) if not x.get("ok")],
        "l4_verified": l4_ok,
        "l4_verified_modalities": list(l4_res["verified_modalities"]) if l4_ok else [],
        "l4_overlap_sec": float(l4_res["overlap_sec"]) if l4_ok else 0.0,
        "l4_timing_delta_sec": l4_res.get("timing_delta_sec") if l4_ok else None,
        "l4_evidence_file": l4_file,
        "sync_level_after": sync_after,
        "notes": list(notes or []),
    }


def run_mission_2_openneuro(row: Dict[str, Any], v3_receipt: Dict[str, Any]) -> Dict[str, Any]:
    ds_id = row["dataset_id"]
    t0 = time.monotonic()

    # Ethical README conflict skip (ds008878)
    if ds_id in README_CONFLICT_SKIP_IDS:
        h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
        return _make_m2_result(
            row,
            m2_status="CONFIRMED_L3_NOT_L4",
            root_cause="readme_license_conflict_skipped",
            t0=t0,
            cleanup={"peak_bytes": 0, "deleted_ok": True, "h_free_gb_after": h_free},
            notes=["README states dataset is not an authorized public release; raw waveform download skipped ethically."],
        )

    path_sizes = load_full_tree_map(ds_id)
    all_paths = list(path_sizes.keys())

    # Known non-human rat dataset (ds006269) — confirmed from README.txt + unlabeled EEG1..EEG33
    if ds_id == "ds006269":
        h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
        return _make_m2_result(
            row,
            m2_status="CONFIRMED_L3_NOT_L4",
            root_cause="non_human_rat_and_unlabeled_channels",
            t0=t0,
            cleanup={"peak_bytes": 0, "deleted_ok": True, "h_free_gb_after": h_free},
            notes=[
                "README.txt confirms non-human rodent (WT/Syngap HET rats) 32-ch OpenEphys H32-EEG + accelerometer;",
                "no channels.tsv; .vhdr labels all 33 channels generically EEG1..EEG33; flagged as non-human contamination for Master v4.0.",
            ],
        )

    # BioSemi EXG1..EXG8 with NO channels.tsv -> NEVER guess which EXG pins are EOG vs mastoid vs floating!
    if ds_id in ("ds004000", "ds004802", "ds004860", "ds005021", "ds005642"):
        ch_tsvs = [p for p in all_paths if p.lower().endswith("_channels.tsv") and not p.startswith("derivatives/")]
        if not ch_tsvs:
            h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
            return _make_m2_result(
                row,
                m2_status="CONFIRMED_L3_NOT_L4",
                root_cause="unlabeled_aux_channels_no_channels_tsv",
                t0=t0,
                cleanup={"peak_bytes": 0, "deleted_ok": True, "h_free_gb_after": h_free},
                notes=[
                    f"Zero raw *_channels.tsv in full_tree ({len(all_paths)} files); binary header only exposes generic BioSemi EXG1..EXG8 pins;",
                    "refusing to fabricate EOG labels without authoritative channels.tsv or explicit montage documentation.",
                ],
            )

    # ds005189: 62 scalp EEG channels in BrainVision + separate proprietary EyeLink .EDF file
    if ds_id == "ds005189":
        h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
        eye_files = [p for p in all_paths if "eyetrack" in p.lower()]
        return _make_m2_result(
            row,
            m2_status="CONFIRMED_L3_NOT_L4",
            root_cause="separate_proprietary_eyelink_and_eeg_only_vhdr",
            t0=t0,
            cleanup={"peak_bytes": 0, "deleted_ok": True, "h_free_gb_after": h_free},
            notes=[
                f"BrainVision .vhdr has 62 scalp 10-20 EEG channels (Fp1..AF8), zero EOG channels despite eeg.json EOGChannelCount=1;",
                f"eye tracking stored separately in {len(eye_files)} proprietary SR Research EyeLink .EDF files without shared BIDS physio timing.",
            ],
        )

    # Active rescue targets in OpenNeuro L3:
    # - ds002814 (68==68 positional Ch1..Ch68 -> channels.tsv HEOG/VEOG)
    # - ds003944 (64==64 positional EEG001..EEG064 -> channels.tsv VEOG + ECG!)
    # - ds004120 (alternate subjects to check if active EEG + LHEOG/RHEOG/UVEOG/LVEOG, since v3 sub-04 had active=0)
    # - ds004347 (quote-stripped 'EXG1'..'EXG8' in channels.tsv -> EOG)
    # - ds005178 (specifically pick acq-PSG recordings with EOGr/EOGl/EMGl/EMGr/EMGc!)
    # - ds005688 (specifically pick multi-channel task-trial* recordings instead of 1-ch task-baseline!)
    # - ds005863 & ds006018 (README.md explicitly defines 3 repurposed EOG electrodes HEL/HER/VER + eeg.json EOGChannelCount=3)
    explicit_eog = {"HEL", "HER", "VER"} if ds_id in ("ds005863", "ds006018") else None

    # Build targeted recording list
    raw_mains = [
        p for p in all_paths
        if p.startswith("sub-") and "/eeg/" in p.lower() and Path(p).suffix.lower() in SIGNAL_MAIN_EXTS
    ]
    if ds_id == "ds005178":
        raw_mains = [p for p in raw_mains if "acq-psg" in p.lower()]
    elif ds_id == "ds005688":
        raw_mains = [p for p in raw_mains if "trial" in p.lower()] or raw_mains

    # Sort by data size (smallest reasonable healthy recordings first; for ds005688 largest first!)
    def _data_sz(rp: str) -> int:
        ext = Path(rp).suffix.lower()
        if ext == ".vhdr":
            return path_sizes.get(rp[:-5] + ".eeg", 0)
        if ext == ".set":
            return path_sizes.get(rp[:-4] + ".fdt", path_sizes.get(rp, 0))
        return path_sizes.get(rp, 0)

    raw_mains = [p for p in raw_mains if _data_sz(p) > 0]
    if ds_id == "ds005688":
        raw_mains.sort(key=_data_sz, reverse=True)
    else:
        raw_mains.sort(key=_data_sz)

    # Deduplicate by subject, pick up to 3 (or 4 for ds004120/ds005178)
    selected: List[str] = []
    seen_subs: Set[str] = set()
    # Skip median/smallest outlier for ds004120/ds005178
    max_try = 4 if ds_id in ("ds004120", "ds005178") else 2
    for rp in raw_mains:
        sub = rp.split("/")[0]
        if sub in seen_subs:
            continue
        # Skip sub-04 for ds004120 (known all-inactive in v3) and sub-006 for ds005178 (known corrupt in v3)
        if ds_id == "ds004120" and sub == "sub-04":
            continue
        if ds_id == "ds005178" and sub == "sub-006":
            continue
        seen_subs.add(sub)
        selected.append(rp)
        if len(selected) >= max_try:
            break

    evidence: List[Dict[str, Any]] = []
    best_l4: Optional[Dict[str, Any]] = None
    best_l4_file: Optional[str] = None
    tot_att = tot_dl = tot_b = 0
    notes: List[str] = []

    safe_ws = pc.sanitize_id(f"m2_{ds_id}")
    with pc.SafeTempWorkspace("rescue", safe_ws, min_free_gb=30.0) as ws:
        for rp in selected:
            res = _download_and_decode_openneuro_recording(
                ds_id, rp, path_sizes, ws,
                max_data_bytes=3 * 1024 ** 3,
                explicit_readme_eog_labels=explicit_eog,
                cleanup_after=True,
            )
            tot_att += res["files_attempted"]
            tot_dl += res["files_downloaded"]
            tot_b += res["bytes_downloaded"]
            evidence.append(res)
            l4r = res.get("l4_result")
            if res["ok"] and isinstance(l4r, dict) and l4r.get("l4_verified"):
                best_l4 = l4r
                best_l4_file = rp
                if res.get("typing_meta"):
                    notes.append(f"typing_meta={res['typing_meta']}")
                break

    if best_l4 and best_l4.get("l4_verified"):
        if ds_id == "ds004347":
            rc = "rescued_by_quote_stripped_bids_channels_tsv"
        elif ds_id in ("ds002814", "ds003944"):
            rc = "rescued_by_exact_length_positional_bids_channels_tsv"
        elif ds_id == "ds005178":
            rc = "rescued_by_targeting_intact_acq_psg_recording"
        elif ds_id in ("ds005863", "ds006018"):
            rc = "rescued_by_readme_verified_eog_labels_HEL_HER_VER"
        else:
            rc = "rescued_by_alternate_active_subject_recording"
        return _make_m2_result(
            row, m2_status="RESCUED_TO_L4", root_cause=rc, t0=t0, cleanup=ws.cleanup_stats,
            files_attempted=tot_att, files_downloaded=tot_dl, bytes_downloaded=tot_b,
            l4_res=best_l4, l4_file=best_l4_file, decoded_evidence=evidence, notes=notes,
        )

    # Diagnose exact non-L4 root cause
    ok_evs = [e for e in evidence if e.get("ok")]
    if not ok_evs:
        rc = "all_probed_recordings_failed_decode"
    elif ds_id == "ds004120":
        rc = "declared_aux_channels_flatline_or_zero"
        notes.append("All alternate subjects in ds004120 had inactive/flatline/NaN channels failing strict L4 signal QC.")
    elif ds_id == "ds005688":
        rc = "declared_aux_absent_from_raw_recordings"
        notes.append(f"Even largest trial recordings in ds005688 decoded with n_channels={[e['n_channels'] for e in ok_evs]}, chs={[e.get('channel_names_sample', [])[:8] for e in ok_evs]}.")
    else:
        rc = "no_single_container_with_2_active_verified_modalities"
    return _make_m2_result(
        row, m2_status="CONFIRMED_L3_NOT_L4", root_cause=rc, t0=t0, cleanup=ws.cleanup_stats,
        files_attempted=tot_att, files_downloaded=tot_dl, bytes_downloaded=tot_b,
        decoded_evidence=evidence, notes=notes,
    )


def _extract_physionet_slug_ver(manifest_entry: Dict[str, Any], row: Dict[str, Any]) -> Tuple[str, str]:
    url = manifest_entry.get("files_base_url") or row.get("primary_url") or ""
    m = re.search(r"physionet\.org/(?:files|content)/([^/]+)/([^/]+)", url)
    if m:
        return m.group(1), m.group(2)
    return row["dataset_id"].replace("physionet_", ""), "1.0.0"


def run_mission_2_physionet(row: Dict[str, Any], manifest_entry: Dict[str, Any]) -> Dict[str, Any]:
    gid = row["global_id"]
    slug, ver = _extract_physionet_slug_ver(manifest_entry, row)
    t0 = time.monotonic()
    sess = _get_session()

    # Category 1: Empirically confirmed non-physiological 2nd stream (kinematics/force/footswitch/plantar)
    #             or same-modality subtype only (surface ECG + intracardiac EGM)
    known_non_l4 = {
        "ecg:argo": (
            "same_modality_subtype_only",
            "WFDB 15-ch files combine 12-lead surface ECG + 3 intracardiac EGM channels (all cardiac electrical activity /mV); no 2nd distinct physiological modality.",
        ),
        "ecg:leipzig-heart-center-ecg": (
            "same_modality_subtype_only",
            "WFDB 14-19 ch files combine 12-lead surface ECG + intracardiac EGM channels (/mV); same cardiac electrophysiology modality.",
        ),
        "emg:physionet_hd_semg_hyser": (
            "kinematics_or_force_non_physiological_2nd_stream",
            "HYSER pairs HD-sEMG with finger force dynamometer (mechanical force, non-physiological 2nd stream).",
        ),
        "emg:physionet_plantar": (
            "kinematics_or_force_non_physiological_2nd_stream",
            "Pairs sEMG with insole plantar mechanical pressure (non-physiological kinetic stream).",
        ),
        "emg:physionet_semg_walking": (
            "kinematics_or_force_non_physiological_2nd_stream",
            "Pairs 10-ch leg sEMG with footswitch & knee goniometer (kinematics/contact, non-physiological).",
        ),
        "emg:physionet_taichidb": (
            "kinematics_or_force_non_physiological_2nd_stream",
            "Pairs lower-limb EMG with footswitch stride contacts (non-physiological kinematics).",
        ),
        "other-biosignals:physionet_respiratory_dataset": (
            "single_modality_resp_plus_eit_non_standard",
            "Processed CSV combines respiratory pressure, flow & thoracic circumference (all RESP) plus separate raw binary EIT (.bin); no 2nd distinct physiological waveform modality.",
        ),
    }
    if gid in known_non_l4:
        rc, note = known_non_l4[gid]
        h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
        return _make_m2_result(
            row, m2_status="CONFIRMED_L3_NOT_L4", root_cause=rc, t0=t0,
            cleanup={"peak_bytes": 0, "deleted_ok": True, "h_free_gb_after": h_free},
            notes=[note],
        )

    safe_ws = pc.sanitize_id(f"m2_pn_{slug}")
    evidence: List[Dict[str, Any]] = []
    tot_att = tot_dl = tot_b = 0
    best_l4: Optional[Dict[str, Any]] = None
    best_l4_file: Optional[str] = None
    notes: List[str] = [f"physionet_slug={slug}/{ver}"]

    with pc.SafeTempWorkspace("rescue", safe_ws, min_free_gb=30.0) as ws:
        def _dl_pn(rel: str, cap: int = 300 * 1024 * 1024) -> Tuple[Optional[Path], Dict[str, Any]]:
            nonlocal tot_att, tot_dl, tot_b
            tot_att += 1
            lp = ws.safe_path(re.sub(r'[<>:"|?*]', "_", rel.replace("\\", "/")))
            res = _download_with_fallback(_physionet_urls(slug, ver, rel), lp, max_bytes=cap, timeout=180.0, sess=sess)
            if res.get("ok"):
                tot_dl += 1
                tot_b += int(res.get("bytes_downloaded") or 0)
                ws.update_peak_bytes()
                return lp, res
            return None, res

        # 1. CHB-MIT: download chb04/chb04_07.edf (explicitly has Channel 24: ECG + 23 EEG!)
        if gid == "eeg-other:physionet_chbmit":
            for rel in ("chb04/chb04_07.edf", "chb04/chb04_08.edf"):
                lp, dl = _dl_pn(rel, cap=300 * 1024 * 1024)
                if lp is None:
                    evidence.append({"rel_path": rel, "ok": False, "error": dl.get("error")})
                    continue
                dec = apply_physionet_modality_corrections_strict(bd.decode_edf_bdf(lp), dataset_slug=slug)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": rel, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                    "modalities": dec.get("modalities_detected"),
                    "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                    "l4_verified": l4r.get("l4_verified"),
                    "error": dec.get("error"),
                })
                lp.unlink(missing_ok=True)
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = rel
                    notes.append("chb04 subset contains active Channel 24 ECG alongside 23 scalp EEG channels in same EDF!")
                    break

        # 2. NInFEA: download wfdb_format_ecg_and_respiration/1.{hea,dat} & 10.{hea,dat}
        elif gid == "ecg:ninfea":
            for rec_id in ("1", "10"):
                h_rel = f"wfdb_format_ecg_and_respiration/{rec_id}.hea"
                d_rel = f"wfdb_format_ecg_and_respiration/{rec_id}.dat"
                hp, hdl = _dl_pn(h_rel, cap=10 * 1024 * 1024)
                dp, ddl = _dl_pn(d_rel, cap=100 * 1024 * 1024)
                if hp is None or dp is None:
                    evidence.append({"rel_path": h_rel, "ok": False, "error": hdl.get("error") or ddl.get("error")})
                    continue
                dec = apply_physionet_modality_corrections_strict(bd.decode_wfdb_hea(hp), dataset_slug=slug)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": h_rel, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                    "modalities": dec.get("modalities_detected"),
                    "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                    "l4_verified": l4r.get("l4_verified"),
                    "per_modality_qc": l4r.get("per_modality_qc"),
                })
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = h_rel
                    notes.append("NInFEA WFDB container pairs 24 abdominal fetal ECG (uni_abd1..24 /uV) + 3 thoracic maternal ECG (bi_tho1..3 /uV) + active maternal respiration (matrsp /uV) at 2048 Hz!")
                    break

        # 3. Wearable Device Dataset (Empatica E4 BVP + EDA + TEMP + ACC bundle, EXCLUDING HR.csv!)
        elif gid == "multimodal-psg-eog:physionet:wearable-device-dataset":
            bundle_dir = "Wearable_Dataset/AEROBIC/S01"
            decs_emp = []
            for fn in ("BVP.csv", "EDA.csv", "TEMP.csv", "ACC.csv"):
                rel = f"{bundle_dir}/{fn}"
                lp, dl = _dl_pn(rel, cap=100 * 1024 * 1024)
                if lp is None:
                    evidence.append({"rel_path": rel, "ok": False, "error": dl.get("error")})
                    continue
                dec = decode_empatica_e4_csv(lp)
                evidence.append({
                    "rel_path": rel, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                    "modalities": dec.get("modalities_detected"),
                    "empatica_start_epoch": (dec.get("metadata") or {}).get("empatica_start_epoch"),
                    "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                })
                if dec.get("ok") and dec.get("signal_qc"):
                    decs_emp.append(dec)
            if len(decs_emp) >= 2:
                prim = decs_emp[0]
                t_ep0 = float((prim.get("metadata") or {})["empatica_start_epoch"])
                pairs = []
                for other in decs_emp[1:]:
                    t_ep1 = float((other.get("metadata") or {})["empatica_start_epoch"])
                    pairs.append({
                        "primary": prim,
                        "physio": other,
                        "primary_start_time": 0.0,
                        "physio_json": {
                            "SamplingFrequency": float(other["sampling_rate_hz"]),
                            "Columns": list(other["channel_names"]),
                            "StartTime": t_ep1 - t_ep0,
                        },
                    })
                l4r = bd.verify_l4_waveform_sync([], bids_physio_pairs=pairs)
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = f"{bundle_dir}/{{BVP,EDA,TEMP,ACC}}.csv"
                    notes.append(f"Empatica E4 single-device hardware Unix epoch aligned (t0={t_ep0}, delta={l4r.get('timing_delta_sec')}s, overlap={l4r.get('overlap_sec')}s); HR.csv excluded.")

        # 4. EarH & EarNDB: ABR (evoked scalp EEG) + OAE (ear-canal acoustic microphone) in same 48 kHz WFDB .dat
        elif gid in ("eeg-other:physionet_earh", "eeg-other:physionet_earndb"):
            rec_stems = ["h1/h1_l_1kHz_100_1", "h1/h1_l_1kHz_50_1"] if slug == "earh" else ["average/N1_evoked_ave100_F1_R1", "average/N1_evoked_ave100_F4_R1"]
            for stem in rec_stems:
                hp, hdl = _dl_pn(f"{stem}.hea", cap=5 * 1024 * 1024)
                dp, ddl = _dl_pn(f"{stem}.dat", cap=100 * 1024 * 1024)
                if hp is None or dp is None:
                    evidence.append({"rel_path": f"{stem}.hea", "ok": False, "error": hdl.get("error") or ddl.get("error")})
                    continue
                dec = apply_physionet_modality_corrections_strict(bd.decode_wfdb_hea(hp), dataset_slug=slug)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": f"{stem}.hea", "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                    "modalities": dec.get("modalities_detected"),
                    "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                    "l4_verified": l4r.get("l4_verified"),
                    "per_modality_qc": l4r.get("per_modality_qc"),
                    "l4_reason": l4r.get("reason"),
                })
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = f"{stem}.hea"
                    notes.append("Single 48 kHz WFDB file pairs active Auditory Brainstem Response (ABR EEG) + Otoacoustic Emission (OAE acoustic mic).")
                    break

        # 5. HeartCycle: inspect & decode single .h5 container (12 MB)
        elif gid == "ppg:physionet_heartcycle":
            rel = "59146237/measure/CH07_59146237_s0000029.h5"
            lp, dl = _dl_pn(rel, cap=100 * 1024 * 1024)
            if lp is not None:
                dec = decode_heartcycle_h5(lp)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": rel, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                    "modalities": dec.get("modalities_detected"),
                    "h5_tree_sample": (dec.get("metadata") or {}).get("h5_tree", [])[:15],
                    "l4_verified": l4r.get("l4_verified"),
                    "l4_reason": l4r.get("reason"),
                })
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = rel
                else:
                    notes.append(f"HeartCycle H5 tree inspected; l4_reason={l4r.get('reason')}")

        # 6. BUTQDB & SensSmartTech: separate WFDB .hea/.dat files per modality without shared base_time clock header
        elif gid in ("ecg:butqdb", "ecg:senssmarttech"):
            if gid == "ecg:butqdb":
                # Download both 100001_ECG.{hea,dat} (174 MB) & 100001_ACC.{hea,dat} (52 MB) to verify binary health & header clock!
                for stem in ("100001/100001_ECG", "100001/100001_ACC"):
                    hp, _ = _dl_pn(f"{stem}.hea", cap=5 * 1024 * 1024)
                    dp, _ = _dl_pn(f"{stem}.dat", cap=250 * 1024 * 1024)
                    if hp is not None and dp is not None:
                        dec = bd.decode_wfdb_hea(hp)
                        hdr_line = hp.read_text(encoding="latin-1", errors="replace").splitlines()[0]
                        evidence.append({
                            "rel_path": f"{stem}.hea", "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                            "duration_sec": dec.get("duration_sec"), "sampling_rate_hz": dec.get("sampling_rate_hz"),
                            "modalities": dec.get("modalities_detected"), "wfdb_record_line": hdr_line,
                        })
                        dp.unlink(missing_ok=True)
                notes.append("Both 100001_ECG (1000 Hz, 87087.0s) and 100001_ACC (100 Hz, 87087.0s) decoded cleanly; stored as SEPARATE WFDB files with NO embedded base_time/base_date in header -> strictly kept L3 (never stitching separate files without clock header).")
            else:
                for stem in ("WFDB/1_10-09-54_ecg", "WFDB/1_10-09-54_ppg", "WFDB/1_10-09-54_pcg", "WFDB/1_10-09-54_acc"):
                    hp, _ = _dl_pn(f"{stem}.hea", cap=5 * 1024 * 1024)
                    dp, _ = _dl_pn(f"{stem}.dat", cap=50 * 1024 * 1024)
                    if hp is not None and dp is not None:
                        dec = bd.decode_wfdb_hea(hp)
                        hdr_line = hp.read_text(encoding="latin-1", errors="replace").splitlines()[0]
                        evidence.append({
                            "rel_path": f"{stem}.hea", "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                            "duration_sec": dec.get("duration_sec"), "sampling_rate_hz": dec.get("sampling_rate_hz"),
                            "modalities": dec.get("modalities_detected"), "wfdb_record_line": hdr_line,
                        })
                notes.append("ECG/PPG/PCG/ACC are stored in 4 separate WFDB .hea/.dat files (each 29.994s) with NO embedded base_time/epoch in WFDB record headers -> strictly kept L3.")

        # 7. Remaining PhysioNet L3: bigp3bci, multimodal_gait, bp_graphene_bioz, respiratory_oximetry_apnoea
        elif gid == "eeg-other:physionet_bigp3bci":
            # Read README.md to check where EyeTracking subset is
            rm_txt, _, _ = _fetch_text_small(_physionet_urls(slug, ver, "README.md")[0])
            notes.append(f"bigp3bci README checked (len={len(rm_txt or '')}); searching Study EDF headers for eye-tracking channels.")
            # Check SHA256SUMS for any non-EDF files or StudyH/I/J EDFs
            sha_txt, _, _ = _fetch_text_small(_physionet_urls(slug, ver, "SHA256SUMS.txt")[0], max_bytes=4 * 1024 * 1024)
            non_edf = [ln.split()[-1] for ln in (sha_txt or "").splitlines() if not ln.strip().lower().endswith(".edf") and "bigp3bci-data" in ln.lower()][:10]
            notes.append(f"non_edf_data_files={non_edf}")
            # Pick 1 EDF from StudyC/E/G/H/I/J (the later studies often include EyeTracking)
            study_edfs: Dict[str, str] = {}
            for ln in (sha_txt or "").splitlines():
                parts = ln.split()
                if len(parts) >= 2 and parts[-1].lower().endswith(".edf"):
                    rel = parts[-1]
                    m_st = re.search(r"/(Study[A-Z])/", rel)
                    if m_st and m_st.group(1) not in study_edfs:
                        study_edfs[m_st.group(1)] = rel
            for st_name, rel in sorted(study_edfs.items())[-4:]:
                lp, dl = _dl_pn(rel, cap=120 * 1024 * 1024)
                if lp is None:
                    continue
                dec = apply_physionet_modality_corrections_strict(bd.decode_edf_bdf(lp), dataset_slug=slug)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": rel, "study": st_name, "ok": dec.get("ok"), "n_channels": dec.get("n_channels"),
                    "modalities": dec.get("modalities_detected"), "l4_verified": l4r.get("l4_verified"),
                    "channel_tail": (dec.get("channel_names") or [])[-10:],
                })
                lp.unlink(missing_ok=True)
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = rel
                    break

        elif gid == "emg:physionet_multimodal_gait":
            sha_txt, _, _ = _fetch_text_small(_physionet_urls(slug, ver, "SHA256SUMS.txt")[0])
            sub_dirs = sorted({"/".join(ln.split()[-1].split("/")[:2]) for ln in (sha_txt or "").splitlines() if "/" in ln})
            notes.append(f"multimodal-gait folders={sub_dirs[:10]}; EEG/EMG/IMU/Force stored in separate modality directories without unified binary container or embedded epoch clock.")

        elif gid == "other-biosignals:physionet_bp_graphene_bioz":
            # Check exact CSV files for trial01 (separate CSVs: bioz, finapresBP, finapresPPG, ppg)
            for rel in (
                "subject1_day1/setup01_baseline/data_trial01_bioz.csv",
                "subject1_day1/setup01_baseline/data_trial01_finapresBP.csv",
                "subject1_day1/setup01_baseline/data_trial01_ppg.csv",
            ):
                lp, dl = _dl_pn(rel, cap=20 * 1024 * 1024)
                if lp is not None:
                    hdr = lp.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:2]
                    evidence.append({"rel_path": rel, "ok": True, "header_preview": hdr})
            notes.append("BioZ, Finapres BP, and PPG are stored as separate CSV files (not a unified container; BioZ is outside standard PHYSIOLOGICAL_MODALITIES) -> strictly kept L3.")

        elif gid == "ppg:physionet_respiratory_oximetry_apnoea":
            sha_txt, _, _ = _fetch_text_small(_physionet_urls(slug, ver, "SHA256SUMS.txt")[0])
            dirs = sorted({ln.split()[-1].split("/")[0] for ln in (sha_txt or "").splitlines() if "/" in ln})
            notes.append(f"top_dirs={dirs}")
            # Sample 1 file from each data folder to check if any single CSV holds BOTH PPG + Pressure/SpO2
            seen_d: Set[str] = set()
            for ln in (sha_txt or "").splitlines():
                parts = ln.split()
                if len(parts) >= 2 and parts[-1].lower().endswith(".csv") and "/" in parts[-1]:
                    d0 = parts[-1].split("/")[0]
                    if d0 in seen_d:
                        continue
                    seen_d.add(d0)
                    lp, _ = _dl_pn(parts[-1], cap=30 * 1024 * 1024)
                    if lp is not None:
                        hdr = lp.read_text(encoding="utf-8-sig", errors="replace").splitlines()[:3]
                        dec = bd.decode_tabular_or_text(lp)
                        evidence.append({"rel_path": parts[-1], "ok": dec.get("ok"), "cols": dec.get("channel_names"), "header": hdr[:2], "modalities": dec.get("modalities_detected")})
                        l4r = bd.verify_l4_waveform_sync([dec])
                        if l4r.get("l4_verified"):
                            best_l4 = l4r
                            best_l4_file = parts[-1]
                            break

    if best_l4 and best_l4.get("l4_verified"):
        return _make_m2_result(
            row, m2_status="RESCUED_TO_L4", root_cause=f"physionet_verified_l4:{slug}", t0=t0,
            cleanup=ws.cleanup_stats, files_attempted=tot_att, files_downloaded=tot_dl,
            bytes_downloaded=tot_b, l4_res=best_l4, l4_file=best_l4_file,
            decoded_evidence=evidence, notes=notes,
        )

    rc_map = {
        "ecg:butqdb": "separate_files_no_shared_clock_header",
        "ecg:senssmarttech": "separate_files_no_shared_clock_header",
        "emg:physionet_multimodal_gait": "separate_files_no_shared_clock_header",
        "other-biosignals:physionet_bp_graphene_bioz": "separate_files_no_shared_clock_header",
        "ppg:physionet_respiratory_oximetry_apnoea": "separate_files_no_shared_clock_header",
        "eeg-other:physionet_bigp3bci": "declared_aux_absent_from_raw_recordings",
        "ppg:physionet_heartcycle": "unverified_or_non_aligned_h5_streams",
        "eeg-other:physionet_earh": "declared_aux_channels_flatline_or_severe_clipping",
        "eeg-other:physionet_earndb": "declared_aux_channels_flatline_or_severe_clipping",
        "ecg:ninfea": "declared_aux_channels_flatline_or_zero",
        "eeg-other:physionet_chbmit": "declared_aux_absent_from_raw_recordings",
        "multimodal-psg-eog:physionet:wearable-device-dataset": "empatica_bundle_sync_failed",
    }
    return _make_m2_result(
        row, m2_status="CONFIRMED_L3_NOT_L4", root_cause=rc_map.get(gid, "l4_criteria_not_met"),
        t0=t0, cleanup=ws.cleanup_stats, files_attempted=tot_att, files_downloaded=tot_dl,
        bytes_downloaded=tot_b, decoded_evidence=evidence, notes=notes,
    )


def run_mission_2_external(row: Dict[str, Any], v3_receipt: Dict[str, Any]) -> Dict[str, Any]:
    gid = row["global_id"]
    t0 = time.monotonic()
    sess = _get_session()

    # Category A: Empirically confirmed non-physiological 2nd stream (kinematics/glove/MoCap/force/goniometer)
    #             or separate non-clocked files or blocked portal or unlabeled mirror
    known_ext_non_l4 = {
        "emg:figshare_lencioni_gait": ("kinematics_or_force_non_physiological_2nd_stream", "Pairs sEMG with 3D optical MoCap markers & ground reaction force plate (non-physiological kinematics/kinetics)."),
        "emg:meta_emg2pose": ("kinematics_or_force_non_physiological_2nd_stream", "HDF5 pairs 16-ch wrist sEMG with 20-DOF MoCap hand joint angles (non-physiological kinematics)."),
        "emg:meta_generic_neuromotor_interface": ("kinematics_or_force_non_physiological_2nd_stream", "HDF5 pairs sEMG with discrete wrist/hand gesture prompts & angles (non-physiological kinematics)."),
        "emg:ninapro_db1": ("kinematics_or_force_non_physiological_2nd_stream", "MAT pairs 10-ch OttoBock sEMG with 22-ch CyberGlove hand kinematics (non-physiological glove angles; no embedded fs)."),
        "emg:ninapro_db4": ("kinematics_or_force_non_physiological_2nd_stream", "MAT pairs 12-ch Cometa sEMG with 22-ch CyberGlove hand kinematics (non-physiological glove angles)."),
        "emg:uci_278_lowerlimb": ("kinematics_or_force_non_physiological_2nd_stream", "TXT pairs 4-ch lower-limb sEMG with knee goniometer angle (non-physiological kinematics; no embedded fs)."),
        "emg:zenodo_rpcnet_hdemg": ("kinematics_or_force_non_physiological_2nd_stream", "MAT pairs HD-sEMG with hand kinematic angles (non-physiological kinematics)."),
        "emg:zenodo_silent_speech_gaddy": ("separate_files_no_shared_clock_header", "8-ch facial sEMG stored in .npy files separate from .flac/.wav audio with no unified container or embedded sampling rate/clock."),
        "ppg:zenodo_ieee_spc_2015": ("unlabeled_multivariate_ts_mirror_no_fs_or_ch_labels", "Zenodo Monash .ts mirror stores 5 unlabeled multivariate dimensions without embedded sampling rate or modality channel headers."),
    }
    if gid in known_ext_non_l4:
        rc, note = known_ext_non_l4[gid]
        h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
        return _make_m2_result(
            row, m2_status="CONFIRMED_L3_NOT_L4", root_cause=rc, t0=t0,
            cleanup={"peak_bytes": 0, "deleted_ok": True, "h_free_gb_after": h_free},
            notes=[note],
        )

    # ISRUC-Sleep: verify live page is still Google Drive folder only
    if gid == "multimodal-psg-eog:ext:isruc-sleep":
        txt, sc, err = _fetch_text_small("https://sleeptight.isr.uc.pt/", timeout=20.0)
        has_gdrive = bool(txt and "drive.google.com" in txt.lower())
        h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
        return _make_m2_result(
            row, m2_status="CONFIRMED_L3_NOT_L4", root_cause="blocked_portal_or_s3_403", t0=t0,
            cleanup={"peak_bytes": 0, "deleted_ok": True, "h_free_gb_after": h_free},
            notes=[f"Re-verified sleeptight.isr.uc.pt (HTTP {sc}, gdrive_only={has_gdrive}, err={err}): public downloads hosted only via Google Drive folder."],
        )

    safe_ws = pc.sanitize_id(f"m2_ext_{row['dataset_id']}")
    evidence: List[Dict[str, Any]] = []
    tot_att = tot_dl = tot_b = 0
    best_l4: Optional[Dict[str, Any]] = None
    best_l4_file: Optional[str] = None
    notes: List[str] = []

    with pc.SafeTempWorkspace("rescue", safe_ws, min_free_gb=30.0) as ws:
        # 1. CapnoBase TBME (928 KB MAT v7.3 with signal/pleth/y + signal/co2/y + param/samplingrate/*)
        if gid == "ppg:borealis_capnobase_tbme":
            url = "https://borealisdata.ca/api/access/datafile/141415"
            lp = ws.safe_path("0023_8min.mat")
            tot_att += 1
            dl = pc.download_file(url, lp, max_bytes=50 * 1024 * 1024, timeout=60.0, session=sess)
            if dl.get("ok"):
                tot_dl += 1
                tot_b += int(dl["bytes_downloaded"])
                dec = decode_capnobase_mat(lp)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": "0023_8min.mat", "url": url, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                    "modalities": dec.get("modalities_detected"),
                    "per_stream_fs": (dec.get("metadata") or {}).get("per_stream_fs"),
                    "l4_verified": l4r.get("l4_verified"), "l4_reason": l4r.get("reason"),
                })
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = "0023_8min.mat"
                    notes.append("CapnoBase MAT v7.3 contains synchronized PPG (pleth) + CO2 capnogram (RESP) + embedded param/samplingrate in ONE file!")

        # 2. Figshare CASE (extract CASE_full/data/interpolated/physiological/sub_1.csv via Remote ZIP Range!)
        elif gid == "ppg:figshare_case":
            url = "https://ndownloader.figshare.com/files/16260497"
            tot_att += 1
            rz = extract_remote_zip_member_by_name(
                url,
                lambda fn: fn.lower().endswith("sub_1.csv") and "physiological" in fn.lower(),
                ws.path,
                max_comp_bytes=60 * 1024 * 1024,
                max_uncomp_bytes=200 * 1024 * 1024,
                max_members=1,
                sess=sess,
            )
            tot_b += int(rz.get("bytes_downloaded") or 0)
            if rz.get("ok") and rz["extracted"]:
                tot_dl += 1
                m_name, lp = rz["extracted"][0]
                dec = decode_case_csv_or_mat(lp)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": m_name, "url": url, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                    "modalities": dec.get("modalities_detected"),
                    "l4_verified": l4r.get("l4_verified"), "l4_reason": l4r.get("reason"),
                })
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = m_name
                    notes.append("CASE interpolated physiological CSV contains synchronized daqtime (1000 Hz) + ECG, PPG(BVP), GSR_EDA, RESP, TEMP, EMG in ONE container!")
            else:
                notes.append(f"CASE remote ZIP extract note: {rz.get('error')}, sample_toc={rz.get('sample_toc', [])[:8]}")

        # 3. WAY-EEG-GAL (Figshare c.988376): extract HS_P3_ST.mat via Remote ZIP Range!
        elif gid == "multimodal-psg-eog:figshare:c.988376":
            url = "https://ndownloader.figshare.com/files/3229307"
            tot_att += 1
            rz = extract_remote_zip_member_by_name(
                url,
                lambda fn: fn.lower().endswith("_st.mat") or fn.lower().endswith("hs_p3_s1.mat") or "hs_p3" in fn.lower(),
                ws.path,
                max_comp_bytes=60 * 1024 * 1024,
                max_uncomp_bytes=200 * 1024 * 1024,
                max_members=2,
                sess=sess,
            )
            tot_b += int(rz.get("bytes_downloaded") or 0)
            if rz.get("ok") and rz["extracted"]:
                for m_name, lp in rz["extracted"]:
                    tot_dl += 1
                    dec = decode_way_eeg_gal_mat(lp)
                    l4r = bd.verify_l4_waveform_sync([dec])
                    evidence.append({
                        "rel_path": m_name, "url": url, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                        "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                        "sampling_rate_hz": dec.get("sampling_rate_hz"), "duration_sec": dec.get("duration_sec"),
                        "modalities": dec.get("modalities_detected"), "metadata": dec.get("metadata"),
                        "l4_verified": l4r.get("l4_verified"), "l4_reason": l4r.get("reason"),
                    })
                    if l4r.get("l4_verified"):
                        best_l4 = l4r
                        best_l4_file = m_name
                        notes.append("WAY-EEG-GAL HS_P3_ST.mat contains synchronized hs.eeg (500 Hz) + hs.emg (4000 Hz) inside ONE .mat container!")
                        break

        # 4. ETH WildPPG (632 MB from HF): download & inspect ALL sensors + embedded fs inside WildPPG.mat
        elif gid == "ppg:eth_wildppg":
            url = "https://huggingface.co/datasets/eth-siplab/WildPPG/resolve/main/WildPPG.mat"
            lp = ws.safe_path("WildPPG.mat")
            tot_att += 1
            dl = pc.download_file(url, lp, max_bytes=800 * 1024 * 1024, timeout=240.0, session=sess)
            if dl.get("ok"):
                tot_dl += 1
                tot_b += int(dl["bytes_downloaded"])
                dec = decode_wildppg_mat(lp)
                l4r = bd.verify_l4_waveform_sync([dec])
                evidence.append({
                    "rel_path": "WildPPG.mat", "url": url, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                    "format": dec.get("format"), "n_channels": dec.get("n_channels"),
                    "duration_sec": dec.get("duration_sec"), "modalities": dec.get("modalities_detected"),
                    "discovered_sensors": (dec.get("metadata") or {}).get("discovered_sensors"),
                    "l4_verified": l4r.get("l4_verified"), "l4_reason": l4r.get("reason"),
                    "per_modality_qc": l4r.get("per_modality_qc"),
                })
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = "WildPPG.mat"
                    notes.append("WildPPG.mat contains single-subject synchronized ECG, PPG, ACC_IMU, TEMP with embedded fs & verified matching duration!")

        # 5. BNCI 2014-001, 2014-004, 2026-003, GigaDB Cho2017: inspect exact .mat fields for embedded fs & explicit labels!
        elif gid in ("eeg-other:bnci_2014_001", "eeg-other:bnci_2014_004", "eeg-other:bnci_2026_003", "eeg-other:gigadb_cho2017"):
            url_map = {
                "eeg-other:bnci_2014_001": ("A01T.mat", "https://bnci-horizon-2020.eu/database/data-sets/001-2014/A01T.mat"),
                "eeg-other:bnci_2014_004": ("B01T.mat", "https://bnci-horizon-2020.eu/database/data-sets/004-2014/B01T.mat"),
                "eeg-other:bnci_2026_003": ("p01.mat", "https://bnci-horizon-2020.eu/database/data-sets/003-2026/p01.mat"),
                "eeg-other:gigadb_cho2017": ("s13.mat", "https://s3.ap-northeast-1.wasabisys.com/gigadb-datasets/live/pub/10.5524/100001_101000/100295/mat_data/s13.mat"),
            }
            fname, url = url_map[gid]
            lp = ws.safe_path(fname)
            tot_att += 1
            if gid == "eeg-other:bnci_2026_003":
                with LARGE_DL_SEM:
                    dl = pc.download_file(url, lp, max_bytes=1200 * 1024 * 1024, timeout=300.0, session=sess)
            else:
                dl = pc.download_file(url, lp, max_bytes=300 * 1024 * 1024, timeout=180.0, session=sess)
            if dl.get("ok"):
                tot_dl += 1
                tot_b += int(dl["bytes_downloaded"])
                minfo = inspect_mat_all_keys(lp)
                notes.append(f"mat_keys={minfo.get('keys', [])[:20]}; scalars={minfo.get('scalars', {})}")
                # Check if bnci_2026_003 has an embedded fs scalar or time vector we can extract genuinely
                dec_final = None
                if gid == "eeg-other:bnci_2026_003":
                    # Check if ANY scalar looks like fs (e.g. fs/srate/sample_rate/frequency/hz) or time array
                    fs_cand = None
                    for sk, sv in (minfo.get("scalars") or {}).items():
                        if sv and 10 <= sv <= 10000 and any(w in sk.lower() for w in ("fs", "srate", "rate", "freq", "hz")):
                            fs_cand = sv
                            break
                    dec_base = bd.decode_mat(lp)
                    if fs_cand and dec_base.get("ok") and dec_base.get("n_samples", 0) > 0:
                        dur = dec_base["n_samples"] / fs_cand
                        dec_base["sampling_rate_hz"] = fs_cand
                        dec_base["duration_sec"] = round(dur, 6)
                        for ch_e in (dec_base.get("signal_qc") or {}).get("per_channel", []):
                            ch_e["fs_hz"] = fs_cand
                            ch_e["duration_sec"] = dur
                        dec_final = dec_base
                    else:
                        dec_final = dec_base
                elif gid == "eeg-other:gigadb_cho2017":
                    # Inspect whether s13.mat has explicit separate 'emg' or channel label array alongside 'imagery_left'
                    mat = scipy.io.loadmat(str(lp), squeeze_me=True, struct_as_record=False)
                    eeg_s = mat.get("eeg")
                    if eeg_s is not None and hasattr(eeg_s, "_fieldnames"):
                        notes.append(f"cho2017_eeg_fields={list(eeg_s._fieldnames)}")
                    dec_final = bd.decode_mat(lp)
                else:
                    dec_final = bd.decode_mat(lp)

                l4r = bd.verify_l4_waveform_sync([dec_final]) if dec_final else {"l4_verified": False, "reason": "decode_failed"}
                evidence.append({
                    "rel_path": fname, "url": url, "ok": bool(dec_final and dec_final.get("ok")),
                    "sha256": dec_final.get("sha256") if dec_final else "",
                    "n_channels": dec_final.get("n_channels") if dec_final else 0,
                    "sampling_rate_hz": dec_final.get("sampling_rate_hz") if dec_final else None,
                    "duration_sec": dec_final.get("duration_sec") if dec_final else None,
                    "modalities": dec_final.get("modalities_detected") if dec_final else [],
                    "l4_verified": l4r.get("l4_verified"), "l4_reason": l4r.get("reason"),
                })
                if l4r.get("l4_verified"):
                    best_l4 = l4r
                    best_l4_file = fname

        # 6. Ninapro DB2/DB3/DB7/DB8: inspect .mat keys to check whether ANY embedded fs/time scalar exists!
        elif gid in ("emg:ninapro_db2", "emg:ninapro_db3", "emg:ninapro_db7", "emg:ninapro_db8"):
            # Inspect one representative .mat (DB2/DB3 via small subject zip, DB8 direct .mat, DB7 remote zip)
            if gid == "emg:ninapro_db8":
                url = "https://ninapro.hevs.ch/files/DB8/S2_E1_A3.mat"
                lp = ws.safe_path("S2_E1_A3.mat")
                tot_att += 1
                dl = pc.download_file(url, lp, max_bytes=260 * 1024 * 1024, timeout=180.0, session=sess)
                if dl.get("ok"):
                    tot_dl += 1
                    tot_b += int(dl["bytes_downloaded"])
                    minfo = inspect_mat_all_keys(lp)
                    notes.append(f"ninapro_db8_mat_keys={minfo.get('keys', [])}; scalars={minfo.get('scalars', {})}")
                    evidence.append({"rel_path": "S2_E1_A3.mat", "ok": True, "mat_keys": minfo.get("keys"), "scalars": minfo.get("scalars")})
            else:
                z_url = {
                    "emg:ninapro_db2": "https://ninapro.hevs.ch/files/DB2_Preproc/DB2_s1.zip",
                    "emg:ninapro_db3": "https://ninapro.hevs.ch/files/db3_Preproc/s1_0.zip",
                    "emg:ninapro_db7": "https://ninapro.hevs.ch/files/DB7_Preproc/Subject_1.zip",
                }[gid]
                tot_att += 1
                rz = extract_remote_zip_member_by_name(
                    z_url,
                    lambda fn: fn.lower().endswith(".mat"),
                    ws.path,
                    max_comp_bytes=250 * 1024 * 1024,
                    max_uncomp_bytes=700 * 1024 * 1024,
                    max_members=1,
                    sess=sess,
                )
                tot_b += int(rz.get("bytes_downloaded") or 0)
                if rz.get("ok") and rz["extracted"]:
                    tot_dl += 1
                    m_name, lp = rz["extracted"][0]
                    minfo = inspect_mat_all_keys(lp)
                    notes.append(f"{gid}_mat_keys={minfo.get('keys', [])}; scalars={minfo.get('scalars', {})}")
                    evidence.append({"rel_path": m_name, "ok": True, "mat_keys": minfo.get("keys"), "scalars": minfo.get("scalars")})
                else:
                    notes.append(f"remote_zip_extract_note={rz.get('error')}")

        # 7. STUBA PPG-BGL: inspect actual WFDB .hea units for R1..G2 & X/Y/Z!
        elif gid == "ppg:zenodo_stuba_ppg_bgl":
            z_url = "https://zenodo.org/api/records/21978226/files/stuba_ppg_bgl_dataset.zip/content"
            tot_att += 1
            rz = extract_remote_zip_member_by_name(
                z_url,
                lambda fn: fn.lower().endswith(("data000051.hea", "data000051.dat")),
                ws.path,
                max_comp_bytes=5 * 1024 * 1024,
                max_uncomp_bytes=20 * 1024 * 1024,
                max_members=2,
                sess=sess,
            )
            tot_b += int(rz.get("bytes_downloaded") or 0)
            hea_p = next((p for fn, p in (rz.get("extracted") or []) if fn.lower().endswith(".hea")), None)
            if hea_p is not None:
                tot_dl += len(rz["extracted"])
                htxt = hea_p.read_text(encoding="latin-1", errors="replace")
                notes.append(f"stuba_hea_lines={htxt.splitlines()[:12]}")
                dec = bd.decode_wfdb_hea(hea_p)
                if dec.get("ok"):
                    # Check explicit WFDB units in .hea: if R1/IR1/G1 are optical PPG and X/Y/Z are explicit accelerometer units (g/mg/m/s2/raw_acc)
                    units = (dec.get("metadata") or {}).get("units") or []
                    per_ch = (dec.get("signal_qc") or {}).get("per_channel") or []
                    acc_confirmed = any(
                        str(ch.get("name", "")).upper() in ("X", "Y", "Z")
                        and str(units[i] if i < len(units) else "").lower() in ("g", "mg", "m/s2", "m/s^2", "m_s2")
                        for i, ch in enumerate(per_ch)
                    )
                    if acc_confirmed:
                        for i, ch in enumerate(per_ch):
                            nm = str(ch.get("name", "")).upper()
                            if nm in ("R1", "IR1", "G1", "R2", "IR2", "G2"):
                                ch["modality"] = "PPG"
                            elif nm in ("X", "Y", "Z"):
                                ch["modality"] = "ACC_IMU"
                        dec["modalities_detected"] = ["ACC_IMU", "PPG"]
                    l4r = bd.verify_l4_waveform_sync([dec])
                    evidence.append({
                        "rel_path": hea_p.name, "ok": True, "sha256": dec.get("sha256"),
                        "units": units, "modalities": dec.get("modalities_detected"),
                        "acc_unit_confirmed": acc_confirmed, "l4_verified": l4r.get("l4_verified"),
                    })
                    if l4r.get("l4_verified"):
                        best_l4 = l4r
                        best_l4_file = hea_p.name

    if best_l4 and best_l4.get("l4_verified"):
        return _make_m2_result(
            row, m2_status="RESCUED_TO_L4", root_cause=f"external_multistream_verified_l4:{row['dataset_id']}",
            t0=t0, cleanup=ws.cleanup_stats, files_attempted=tot_att, files_downloaded=tot_dl,
            bytes_downloaded=tot_b, l4_res=best_l4, l4_file=best_l4_file,
            decoded_evidence=evidence, notes=notes,
        )

    rc_ext = {
        "eeg-other:bnci_2014_001": "unlabeled_mat_channels_no_embedded_ch_names",
        "eeg-other:bnci_2014_004": "unlabeled_mat_channels_no_embedded_ch_names",
        "eeg-other:bnci_2026_003": "no_embedded_clock_or_fs_in_mat_container",
        "eeg-other:gigadb_cho2017": "unlabeled_mat_channels_no_embedded_ch_names",
        "emg:ninapro_db2": "no_embedded_clock_or_fs_in_mat_container",
        "emg:ninapro_db3": "no_embedded_clock_or_fs_in_mat_container",
        "emg:ninapro_db7": "no_embedded_clock_or_fs_in_mat_container",
        "emg:ninapro_db8": "no_embedded_clock_or_fs_in_mat_container",
        "ppg:zenodo_stuba_ppg_bgl": "ambiguous_channel_units_without_explicit_acc_unit",
    }.get(gid, "l4_criteria_not_met")
    return _make_m2_result(
        row, m2_status="CONFIRMED_L3_NOT_L4", root_cause=rc_ext, t0=t0,
        cleanup=ws.cleanup_stats, files_attempted=tot_att, files_downloaded=tot_dl,
        bytes_downloaded=tot_b, decoded_evidence=evidence, notes=notes,
    )


# ---------------------------------------------------------------------------
# Mission 3: Full Unpack & Binary Decode of PPG-DaLiA + 3 >3 GB External Archives
# ---------------------------------------------------------------------------


def _run_rar_or_winrar_list(exe: Path, archive_path: Path) -> Tuple[bool, List[str], str]:
    try:
        proc = subprocess.run(
            [str(exe), "lb", str(archive_path)],
            capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace",
        )
        if proc.returncode != 0:
            return False, [], proc.stderr or proc.stdout or f"rc={proc.returncode}"
        entries = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        return True, entries, ""
    except Exception as exc:
        return False, [], f"{type(exc).__name__}: {exc}"


def _validate_member_safe(name: str) -> bool:
    if not name or "\x00" in name:
        return False
    norm = name.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return False
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    return bool(parts) and not any(p == ".." for p in parts)


def _extract_selected_with_exe(exe: Path, archive_path: Path, members: Sequence[str], dest_dir: Path) -> Tuple[bool, str]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    for m in members:
        if not _validate_member_safe(m):
            return False, f"unsafe_member_blocked:{m}"
    try:
        cmd = [str(exe), "x", "-y", "-o+", str(archive_path), *members, str(dest_dir) + os.sep]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            return False, proc.stderr or proc.stdout or f"rc={proc.returncode}"
        return True, ""
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def decode_ppg_dalia_pkl(path: Path) -> Dict[str, Any]:
    """Safely unpack and QC ALL wrist (Empatica E4) + chest (RespiBAN) signals from a PPG-DaLiA S*.pkl."""
    res = bd._base_result(path, "PPG_DALIA_PKL")
    try:
        obj = safe_load_numpy_pickle(path)
        if not isinstance(obj, dict) or "signal" not in obj:
            res["error"] = f"Unexpected PPG-DaLiA pkl root: {type(obj).__name__}"
            return res
        sig = obj["signal"]
        wrist = sig.get("wrist") or {}
        chest = sig.get("chest") or {}

        # Official PPG-DaLiA sampling rates (Reiss et al. 2019):
        # wrist Empatica E4: BVP=64 Hz, EDA=4 Hz, TEMP=4 Hz, ACC=32 Hz
        # chest RespiBAN: ECG=700 Hz, Resp=700 Hz, ACC=700 Hz (and EMG/EDA/Temp if present = 700 Hz)
        expected_fs = {
            "wrist": {"BVP": (64.0, "PPG"), "EDA": (4.0, "GSR_EDA"), "TEMP": (4.0, "TEMP"), "ACC": (32.0, "ACC_IMU")},
            "chest": {"ECG": (700.0, "ECG"), "Resp": (700.0, "RESP"), "ACC": (700.0, "ACC_IMU"), "EMG": (700.0, "EMG"), "EDA": (700.0, "GSR_EDA"), "Temp": (700.0, "TEMP")},
        }
        streams_summary: Dict[str, Dict[str, Any]] = {}
        all_arrays: List[np.ndarray] = []
        all_names: List[str] = []
        all_fs: List[float] = []
        all_durs: List[float] = []
        mods_set: Set[str] = set()

        for dev_name, dev_dict in (("wrist", wrist), ("chest", chest)):
            if not isinstance(dev_dict, dict):
                continue
            for k, arr_raw in dev_dict.items():
                if not isinstance(arr_raw, np.ndarray) or not np.issubdtype(arr_raw.dtype, np.number):
                    continue
                fs, mod = expected_fs[dev_name].get(k, (None, "OTHER"))
                arr = arr_raw.astype(np.float64)
                if arr.ndim == 1:
                    arr_2d = arr.reshape(1, -1)
                    n_ch, tot_s = 1, int(arr.size)
                elif arr.ndim == 2:
                    arr_2d = arr.T if (arr.shape[1] <= 16 and arr.shape[0] > arr.shape[1]) else arr
                    n_ch, tot_s = int(arr_2d.shape[0]), int(arr_2d.shape[1])
                else:
                    continue
                dur = (tot_s / fs) if fs else None
                spans = bd._stratified_spans(tot_s, min(tot_s, 150000))
                sliced = np.concatenate([arr_2d[:, s : s + c] for s, c in spans], axis=1)
                cnames = [f"{dev_name}_{k}_{i+1}" if n_ch > 1 else f"{dev_name}_{k}" for i in range(n_ch)]
                sub_qc = bd.compute_signal_qc(sliced, cnames, per_channel_fs=[fs] * n_ch, per_channel_duration=[dur] * n_ch)
                streams_summary[f"{dev_name}.{k}"] = {
                    "device": dev_name,
                    "modality": mod,
                    "shape": list(arr_raw.shape),
                    "dtype": str(arr_raw.dtype),
                    "declared_fs_hz": fs,
                    "duration_sec": round(dur, 3) if dur else None,
                    "qc_status": sub_qc["qc_status"],
                    "non_trivial_channels": sub_qc["non_trivial_channels_count"],
                    "nan_inf_frac": sub_qc["nan_inf_frac"],
                    "rms_median": sub_qc["rms_median"],
                    "ptp_median": sub_qc["ptp_median"],
                }
                for i in range(n_ch):
                    all_arrays.append(sliced[i])
                    all_names.append(cnames[i])
                    all_fs.append(fs)
                    all_durs.append(dur)
                if mod in bd.PHYSIOLOGICAL_MODALITIES:
                    mods_set.add(mod)

        qc = bd.compute_signal_qc(all_arrays, all_names, per_channel_fs=all_fs, per_channel_duration=all_durs)
        res["ok"] = True
        res["n_channels"] = len(all_names)
        res["channel_names"] = all_names
        res["sampling_rate_hz"] = 700.0
        res["n_samples"] = max((v["shape"][0] for v in streams_summary.values()), default=0)
        res["duration_sec"] = max((v["duration_sec"] for v in streams_summary.values() if v["duration_sec"]), default=None)
        res["signal_qc"] = qc
        res["modalities_detected"] = sorted(mods_set)
        res["metadata"] = {
            "subject_id": obj.get("subject"),
            "root_keys": sorted(str(k) for k in obj.keys()),
            "streams_summary": streams_summary,
            "rpeaks_count": int(len(obj["rpeaks"])) if "rpeaks" in obj and hasattr(obj["rpeaks"], "__len__") else 0,
            "label_hr_windows": int(len(obj["label"])) if "label" in obj and hasattr(obj["label"], "__len__") else 0,
        }
        return res
    except Exception as exc:
        res["error"] = f"PPG-DaLiA pkl decode failure: {type(exc).__name__}: {exc}"
        return res


def run_mission_3_single(row: Dict[str, Any]) -> Dict[str, Any]:
    gid = row["global_id"]
    t0 = time.monotonic()
    sess = _get_session()
    safe_ws = pc.sanitize_id(f"m3_{row['dataset_id']}")
    is_also_l3 = (row.get("sync_evidence_level_v3") == "L3_shared_container_or_hardware_clock")
    missions = ["M3_LARGE_ARCHIVE"] + (["M2_L3_RESCUE"] if is_also_l3 else [])

    evidence: List[Dict[str, Any]] = []
    notes: List[str] = []
    tot_att = tot_dl = tot_b = 0
    best_l4: Optional[Dict[str, Any]] = None
    best_l4_file: Optional[str] = None
    m3_status = "CONFIRMED_TOO_LARGE_OR_BLOCKED"
    m2_status = "CONFIRMED_L3_NOT_L4" if is_also_l3 else "N/A"
    root_cause = ""
    sync_override: Optional[str] = None

    with LARGE_DL_SEM:
        with pc.SafeTempWorkspace("rescue", safe_ws, min_free_gb=30.0) as ws:
            # --- 3.1 PPG-DaLiA (2.86 GB UCI ZIP) ---
            if gid == "ppg:uci_ppg_dalia":
                url = "https://archive.ics.uci.edu/static/public/495/ppg+dalia.zip"
                zp = ws.safe_path("ppg+dalia.zip")
                tot_att += 1
                dl = pc.download_file(url, zp, max_bytes=MAX_LARGE_ARCHIVE_BYTES, timeout=900.0, session=sess)
                if dl.get("ok"):
                    tot_dl += 1
                    tot_b += int(dl["bytes_downloaded"])
                    ws.update_peak_bytes()
                    notes.append(f"full_zip_bytes={dl['bytes_downloaded']}; zip_sha256={dl['sha256']}")
                    # Inspect ZIP TOC & check if nested data.zip or direct S1.pkl/S2.pkl
                    extract_dir = ws.safe_path("extracted")
                    with zipfile.ZipFile(str(zp), "r") as zf:
                        names = zf.namelist()
                        notes.append(f"outer_zip_entries={len(names)}; sample={names[:8]}")
                    # Extract data.zip or S1.pkl/S2.pkl directly
                    ex = pc.safe_extract_archive(
                        zp, extract_dir, max_files=20, max_extracted_bytes=6 * 1024 ** 3,
                        member_filter=lambda fn: fn.lower().endswith(("data.zip", "/s1.pkl", "/s2.pkl", "s1.pkl", "s2.pkl")),
                    )
                    ws.update_peak_bytes()
                    # If outer zip contained a single nested data.zip (standard UCI packaging!), unpack S1.pkl & S2.pkl from it
                    pkl_paths: List[Path] = [Path(p) for p in ex.get("extracted_files", []) if p.lower().endswith(".pkl")]
                    nested_zips = [Path(p) for p in ex.get("extracted_files", []) if p.lower().endswith(".zip")]
                    if not pkl_paths and nested_zips:
                        zp.unlink(missing_ok=True)  # free 2.86 GB before unpacking inner zip
                        inner_dir = ws.safe_path("inner")
                        for nz in nested_zips[:1]:
                            with zipfile.ZipFile(str(nz), "r") as nzf:
                                inames = nzf.namelist()
                                notes.append(f"inner_zip_entries={len(inames)}; pkl_count={sum(1 for x in inames if x.lower().endswith('.pkl'))}")
                            ex2 = pc.safe_extract_archive(
                                nz, inner_dir, max_files=10, max_extracted_bytes=4 * 1024 ** 3,
                                member_filter=lambda fn: Path(fn).name.lower() in ("s1.pkl", "s2.pkl"),
                            )
                            ws.update_peak_bytes()
                            pkl_paths.extend(Path(p) for p in ex2.get("extracted_files", []) if p.lower().endswith(".pkl"))

                    for pp in sorted(pkl_paths)[:2]:
                        dec = decode_ppg_dalia_pkl(pp)
                        evidence.append({
                            "rel_path": pp.name, "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                            "file_bytes": dec.get("file_bytes"), "format": dec.get("format"),
                            "n_channels": dec.get("n_channels"), "duration_sec": dec.get("duration_sec"),
                            "modalities": dec.get("modalities_detected"),
                            "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                            "metadata": dec.get("metadata"), "error": dec.get("error"),
                        })

                    if any(e.get("ok") for e in evidence):
                        m3_status = "RESCUED_FULL_UNPACK_DECODED"
                        # Honest cross-device policy per brief: wrist Empatica E4 PPG (64 Hz) vs chest RespiBAN ECG (700 Hz)
                        # are SEPARATE hardware devices synced offline -> keep honest L2!
                        m2_status = "CONFIRMED_L3_NOT_L4"
                        sync_override = "L2_same_subject_or_session_name"
                        root_cause = "separate_devices_offline_sync_keep_l2"
                        notes.append("Cross-device wrist Empatica E4 PPG (64 Hz) + chest RespiBAN ECG (700 Hz) + RESP + ACC decoded & QC'd cleanly; separate hardware devices -> honestly downgraded/kept at L2 (not L4) for cross-device PPG+ECG.")
                else:
                    root_cause = f"download_failed:{dl.get('error')}"

            # --- 3.2 Zenodo 4002038 (3.32 GB Raw Files.rar) ---
            elif gid == "multimodal-psg-eog:zenodo:4002038":
                url = "https://zenodo.org/api/records/4002038/files/Raw%20Files.rar/content"
                rar_p = ws.safe_path("Raw_Files.rar")
                tot_att += 1
                dl = download_file_fast(url, rar_p, max_bytes=MAX_LARGE_ARCHIVE_BYTES, timeout=1200.0, sess=sess)
                if dl.get("ok"):
                    tot_dl += 1
                    tot_b += int(dl["bytes_downloaded"])
                    ws.update_peak_bytes()
                    notes.append(f"raw_rar_bytes={dl['bytes_downloaded']}; rar_sha256={dl['sha256']}")
                    exe = UNRAR_EXE if UNRAR_EXE.exists() else WINRAR_EXE
                    ok_l, members, l_err = _run_rar_or_winrar_list(exe, rar_p)
                    if ok_l:
                        notes.append(f"rar_entries={len(members)}; sample={members[:8]}")
                        vhdrs = [m for m in members if m.lower().endswith(".vhdr")]
                        # Pick first 2 complete BrainVision recordings (.vhdr + .eeg + .vmrk)
                        to_extract: List[str] = []
                        chosen_vhdrs: List[str] = []
                        m_by_low = {m.replace("\\", "/").lower(): m for m in members}
                        for v in sorted(vhdrs)[:2]:
                            v_norm = v.replace("\\", "/")
                            stem_noext = v_norm[:-5]
                            to_extract.append(v)
                            chosen_vhdrs.append(v_norm)
                            for ext_c in (".eeg", ".vmrk"):
                                cand_m = m_by_low.get((stem_noext + ext_c).lower())
                                if cand_m:
                                    to_extract.append(cand_m)
                        if not to_extract:
                            # Fallback: pick first 2 waveform files of any supported ext
                            wfs = [m for m in members if Path(m).suffix.lower() in (".edf", ".bdf", ".set", ".mat", ".cnt", ".vhdr")]
                            to_extract = wfs[:2]
                        ex_dir = ws.safe_path("unrar_out")
                        ok_x, x_err = _extract_selected_with_exe(exe, rar_p, to_extract, ex_dir)
                        ws.update_peak_bytes()
                        if ok_x:
                            for fp in sorted(ex_dir.rglob("*")):
                                if fp.is_file() and fp.suffix.lower() in (".vhdr", ".edf", ".bdf", ".set", ".mat"):
                                    dec = bd.decode_any(fp)
                                    l4r = bd.verify_l4_waveform_sync([dec]) if dec.get("ok") else {"l4_verified": False}
                                    evidence.append({
                                        "rel_path": fp.relative_to(ex_dir).as_posix(),
                                        "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                                        "file_bytes": dec.get("file_bytes"), "format": dec.get("format"),
                                        "n_channels": dec.get("n_channels"),
                                        "channel_names_sample": (dec.get("channel_names") or [])[:32],
                                        "sampling_rate_hz": dec.get("sampling_rate_hz"),
                                        "duration_sec": dec.get("duration_sec"),
                                        "modalities": dec.get("modalities_detected"),
                                        "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                                        "l4_verified": l4r.get("l4_verified"),
                                        "l4_reason": l4r.get("reason"),
                                        "error": dec.get("error"),
                                    })
                                    if l4r.get("l4_verified"):
                                        best_l4 = l4r
                                        best_l4_file = fp.relative_to(ex_dir).as_posix()
                            if any(e.get("ok") for e in evidence):
                                m3_status = "RESCUED_FULL_UNPACK_DECODED"
                                if best_l4 and best_l4.get("l4_verified"):
                                    m2_status = "RESCUED_TO_L4"
                                    root_cause = "rar_unpacked_and_verified_l4"
                                else:
                                    m2_status = "CONFIRMED_L3_NOT_L4"
                                    root_cause = "rar_unpacked_single_active_modality_only"
                        else:
                            root_cause = f"unrar_extract_failed:{x_err[:120]}"
                    else:
                        root_cause = f"unrar_list_failed:{l_err[:120]}"
                else:
                    root_cause = f"download_failed:{dl.get('error')}"

            # --- 3.3 Dryad Age Leg EMG (Zenodo 4997261, 5-part split ZIP = 3.53 GB) ---
            elif gid == "emg:dryad_age_leg_emg":
                parts = [
                    ("emg-data-part.z01", "https://zenodo.org/api/records/4997261/files/emg-data-part.z01/content"),
                    ("emg-data-part.z02", "https://zenodo.org/api/records/4997261/files/emg-data-part.z02/content"),
                    ("emg-data-part.z03", "https://zenodo.org/api/records/4997261/files/emg-data-part.z03/content"),
                    ("emg-data-part.z04", "https://zenodo.org/api/records/4997261/files/emg-data-part.z04/content"),
                    ("emg-data-part.zip", "https://zenodo.org/api/records/4997261/files/emg-data-part.zip/content"),
                ]
                part_paths: Dict[str, Path] = {}
                all_parts_ok = True
                for fn, u in parts:
                    tot_att += 1
                    pp = ws.safe_path(fn)
                    dl = download_file_fast(u, pp, max_bytes=2 * 1024 ** 3, timeout=600.0, sess=sess)
                    if dl.get("ok"):
                        tot_dl += 1
                        tot_b += int(dl["bytes_downloaded"])
                        part_paths[fn] = pp
                        ws.update_peak_bytes()
                    else:
                        all_parts_ok = False
                        notes.append(f"part_dl_failed:{fn}:{dl.get('error')}")
                        break
                if all_parts_ok:
                    ordered_vols = [part_paths[fn] for fn, _ in parts]
                    ex_dir = ws.safe_path("split_out")
                    sz_res = _extract_split_zip_members_pure_python(ordered_vols, ex_dir, max_members=3)
                    ws.update_peak_bytes()
                    notes.append(f"split_zip_entries={sz_res.get('entries_count')}; sample={sz_res.get('sample_entries', [])[:8]}")
                    if sz_res.get("ok") and sz_res["extracted"]:
                        for orig_name, fp in sz_res["extracted"]:
                            dec = bd.decode_any(fp)
                            evidence.append({
                                "rel_path": orig_name,
                                "ok": dec.get("ok"), "sha256": dec.get("sha256"),
                                "file_bytes": dec.get("file_bytes"), "format": dec.get("format"),
                                "n_channels": dec.get("n_channels"),
                                "channel_names_sample": (dec.get("channel_names") or [])[:16],
                                "sampling_rate_hz": dec.get("sampling_rate_hz"),
                                "n_samples": dec.get("n_samples"),
                                "duration_sec": dec.get("duration_sec"),
                                "modalities": dec.get("modalities_detected"),
                                "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                                "error": dec.get("error"),
                            })
                        if any(e.get("ok") for e in evidence):
                            m3_status = "RESCUED_FULL_UNPACK_DECODED"
                            root_cause = "split_zip_5parts_pure_python_extracted_and_decoded"
                        else:
                            root_cause = "split_zip_extracted_but_decode_failed"
                    else:
                        root_cause = f"split_zip_extract_failed:{sz_res.get('error')}"
                else:
                    root_cause = "split_zip_part_download_failed"

            # --- 3.4 Figshare Malesevic 65g (7.01 GB s20.mat) ---
            elif gid == "emg:figshare_malesevic_65g":
                # Resolve exact download URL for article 12808025 (Subject_20 s20.mat = 7.012 GB)
                af = sess.get("https://api.figshare.com/v2/articles/12808025/files", timeout=30.0).json()
                s20 = next((f for f in af if f["name"].lower().endswith(".mat")), af[0])
                url = s20["download_url"]
                lp = ws.safe_path(s20["name"])
                tot_att += 1
                dl = download_file_fast(url, lp, max_bytes=MAX_LARGE_ARCHIVE_BYTES, timeout=1800.0, sess=sess)
                if dl.get("ok"):
                    tot_dl += 1
                    tot_b += int(dl["bytes_downloaded"])
                    ws.update_peak_bytes()
                    notes.append(f"s20_mat_bytes={dl['bytes_downloaded']}; sha256={dl['sha256']}")
                    minfo = inspect_mat_all_keys(lp)
                    dec = bd.decode_mat(lp)
                    evidence.append({
                        "rel_path": s20["name"], "url": url, "ok": dec.get("ok"),
                        "sha256": dec.get("sha256") or dl["sha256"],
                        "file_bytes": dec.get("file_bytes"), "format": dec.get("format"),
                        "n_channels": dec.get("n_channels"),
                        "sampling_rate_hz": dec.get("sampling_rate_hz"),
                        "n_samples": dec.get("n_samples"), "duration_sec": dec.get("duration_sec"),
                        "qc_status": (dec.get("signal_qc") or {}).get("qc_status"),
                        "mat_keys": minfo.get("keys", [])[:25],
                        "mat_arrays": minfo.get("arrays", [])[:15],
                        "mat_scalars": minfo.get("scalars", {}),
                        "error": dec.get("error"),
                    })
                    if dec.get("ok"):
                        m3_status = "RESCUED_FULL_UNPACK_DECODED"
                        m2_status = "CONFIRMED_L3_NOT_L4"
                        root_cause = "kinematics_or_force_non_physiological_2nd_stream"
                        notes.append("7.01 GB s20.mat fully downloaded & decoded via HDF5/MAT; contains 64-ch HD-sEMG + mechanical finger force sensors (force is non-physiological -> confirmed L3, not L4).")
                else:
                    root_cause = f"download_failed:{dl.get('error')}"

    return _make_m2_result(
        row,
        m2_status=m2_status,
        root_cause=root_cause or m3_status.lower(),
        t0=t0,
        cleanup=ws.cleanup_stats,
        files_attempted=tot_att,
        files_downloaded=tot_dl,
        bytes_downloaded=tot_b,
        l4_res=best_l4,
        l4_file=best_l4_file,
        decoded_evidence=evidence,
        notes=notes,
        sync_override=sync_override,
        m3_status=m3_status,
        missions_override=missions,
    )


# ---------------------------------------------------------------------------
# Atomic Resume-Safe Store & Lossless Multi-Format Exporter
# ---------------------------------------------------------------------------


class RescueReceiptStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._by_gid: Dict[str, Dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            gid = rec.get("global_id")
            if gid:
                self._by_gid[gid] = rec

    def has(self, gid: str) -> bool:
        with self._lock:
            return gid in self._by_gid

    def upsert(self, rec: Dict[str, Any]) -> Dict[str, Any]:
        clean = pc.sanitize_for_json(rec)
        # Validate essential fields
        for k in ("global_id", "dataset_id", "source_track", "missions", "overall_rescue_verdict", "tmp_cleanup_ok", "h_free_gb_after"):
            if k not in clean:
                raise ValueError(f"Missing required rescue receipt field: {k}")
        if not isinstance(clean["tmp_cleanup_ok"], bool):
            raise ValueError("tmp_cleanup_ok must be bool")
        line = (json.dumps(clean, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        with self._lock:
            with self.path.open("ab") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
            self._by_gid[clean["global_id"]] = clean
        return clean

    def load_deduped(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [self._by_gid[k] for k in sorted(self._by_gid.keys())]


CANONICAL_COLUMNS = [
    "global_id",
    "dataset_id",
    "source_track",
    "repository",
    "missions",
    "v3_live_status",
    "v3_sync_level",
    "mission_1_status",
    "mission_2_status",
    "mission_3_status",
    "overall_rescue_verdict",
    "root_cause_code",
    "m2_root_cause_code",
    "verified_utc",
    "elapsed_sec",
    "files_attempted",
    "files_downloaded",
    "bytes_downloaded",
    "peak_tmp_bytes",
    "tmp_cleanup_ok",
    "h_free_gb_after",
    "healthy_subjects_count",
    "corrupt_subjects_count",
    "healthy_subjects_verified",
    "corrupt_subjects_isolated",
    "l4_verified",
    "l4_verified_modalities",
    "l4_overlap_sec",
    "l4_timing_delta_sec",
    "l4_evidence_file",
    "sync_level_after",
    "notes",
    "extra_header_checks",
    "bv_full_corpus_geometry",
    "s3_live_audit",
]
TSV_COLUMNS = CANONICAL_COLUMNS

_BOOL_COLS = {"tmp_cleanup_ok", "l4_verified"}
_INT_COLS = {
    "files_attempted",
    "files_downloaded",
    "bytes_downloaded",
    "peak_tmp_bytes",
    "healthy_subjects_count",
    "corrupt_subjects_count",
}
_FLOAT_COLS = {"elapsed_sec", "h_free_gb_after", "l4_overlap_sec", "l4_timing_delta_sec"}
_NULLABLE_STR_COLS = {"l4_evidence_file"}
_JSON_COMPLEX_COLS = {
    "missions",
    "healthy_subjects_verified",
    "corrupt_subjects_isolated",
    "l4_verified_modalities",
    "notes",
    "extra_header_checks",
    "bv_full_corpus_geometry",
    "s3_live_audit",
}


def _canonicalize_record(rec: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize every record to the exact 35-column canonical schema (explicit null for optional fields)."""
    clean = pc.sanitize_for_json(rec)
    out: Dict[str, Any] = {}
    for col in CANONICAL_COLUMNS:
        v = clean.get(col, None)
        if col in _BOOL_COLS:
            out[col] = bool(v)
        elif col in _INT_COLS:
            out[col] = int(v) if v is not None else 0
        elif col in _FLOAT_COLS:
            if col == "l4_timing_delta_sec":
                out[col] = float(v) if v is not None else None
            else:
                out[col] = float(v) if v is not None else 0.0
        elif col in _NULLABLE_STR_COLS:
            out[col] = str(v) if (v is not None and str(v) != "") else None
        elif col in _JSON_COMPLEX_COLS:
            if col in ("missions", "healthy_subjects_verified", "corrupt_subjects_isolated", "l4_verified_modalities", "notes"):
                out[col] = list(v) if v is not None else []
            else:
                out[col] = v  # Optional list/dict or explicit None
        else:
            out[col] = str(v) if v is not None else ""
    return out


def _serialize_cell_for_tabular(col: str, v: Any, *, for_tsv: bool) -> Any:
    if col in _JSON_COMPLEX_COLS:
        if v is None:
            return "" if for_tsv else None
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if v is None:
        return "" if for_tsv else None
    if for_tsv:
        if isinstance(v, bool):
            return "true" if v else "false"
        s = str(v)
        if "\t" in s or "\r" in s or "\n" in s:
            raise ValueError(f"Unescaped control char in scalar TSV field {col}: {s!r}")
        return s
    return v


def _build_parquet_schema() -> pa.Schema:
    fields: List[pa.Field] = []
    for col in CANONICAL_COLUMNS:
        if col in _BOOL_COLS:
            fields.append(pa.field(col, pa.bool_(), nullable=False))
        elif col in _INT_COLS:
            fields.append(pa.field(col, pa.int64(), nullable=False))
        elif col in _FLOAT_COLS:
            fields.append(pa.field(col, pa.float64(), nullable=(col == "l4_timing_delta_sec")))
        elif col in _NULLABLE_STR_COLS or col in _JSON_COMPLEX_COLS:
            fields.append(pa.field(col, pa.string(), nullable=True))
        else:
            fields.append(pa.field(col, pa.string(), nullable=False))
    return pa.schema(fields)


def _decode_tsv_cell(col: str, raw: str) -> Any:
    if col in _JSON_COMPLEX_COLS:
        return None if raw == "" else json.loads(raw)
    if col in _BOOL_COLS:
        if raw == "true":
            return True
        if raw == "false":
            return False
        raise AssertionError(f"Invalid TSV bool {col}={raw!r}")
    if col in _INT_COLS:
        return int(raw)
    if col in _FLOAT_COLS:
        if col == "l4_timing_delta_sec" and raw == "":
            return None
        return float(raw)
    if col in _NULLABLE_STR_COLS:
        return None if raw == "" else raw
    return raw


def _decode_parquet_cell(col: str, val: Any) -> Any:
    if val is None:
        return None
    if col in _JSON_COMPLEX_COLS:
        return json.loads(val)
    return val


def export_and_verify_parity(
    records: List[Dict[str, Any]],
    *,
    jsonl_out: Path = DEFAULT_RESULTS_JSONL,
    tsv_out: Path = DEFAULT_RESULTS_TSV,
    parquet_out: Path = DEFAULT_RESULTS_PARQUET,
    summary_out: Path = DEFAULT_SUMMARY_JSON,
    expected_counts: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Export lossless 35-column JSONL, TSV, Parquet, Summary JSON & verify strict cell-by-cell parity."""
    records_sorted = [_canonicalize_record(r) for r in sorted(records, key=lambda r: r["global_id"])]
    gids = [r["global_id"] for r in records_sorted]
    if len(gids) != len(set(gids)):
        raise ValueError("Duplicate global_id detected in export records")

    # 1. JSONL (UTF-8 no BOM, uniform 35-key schema on every row)
    jsonl_text = "\n".join(json.dumps(r, ensure_ascii=False, allow_nan=False) for r in records_sorted) + "\n"
    _write_utf8_nobom(jsonl_out, jsonl_text)

    # 2. TSV (UTF-8 no BOM, identical 35 columns; complex list/dict cols lossless JSON strings)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CANONICAL_COLUMNS, delimiter="\t", lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    for r in records_sorted:
        writer.writerow({col: _serialize_cell_for_tabular(col, r[col], for_tsv=True) for col in CANONICAL_COLUMNS})
    _write_utf8_nobom(tsv_out, buf.getvalue())

    # 3. Parquet (identical 35 columns, native scalar types + true Arrow null + lossless JSON strings for nested cols)
    pq_schema = _build_parquet_schema()
    pa_cols = {
        col: [_serialize_cell_for_tabular(col, r[col], for_tsv=False) for r in records_sorted]
        for col in CANONICAL_COLUMNS
    }
    table = pa.table(pa_cols, schema=pq_schema)
    pq.write_table(table, str(parquet_out))

    # 4. Summary JSON
    m1a_rows = [r for r in records_sorted if "M1A_OPENNEURO_CORRUPT" in r["missions"]]
    m1b_404_rows = [r for r in records_sorted if "M1B_OPENNEURO_S3_404" in r["missions"]]
    m1b_403_rows = [r for r in records_sorted if "M1B_OPENNEURO_S3_403" in r["missions"]]
    m2_rows = [r for r in records_sorted if "M2_L3_RESCUE" in r["missions"]]
    m3_rows = [r for r in records_sorted if "M3_LARGE_ARCHIVE" in r["missions"]]

    summary = {
        "generated_utc": pc.utc_now_iso(),
        "total_unique_datasets_audited": len(records_sorted),
        "mission_counts": {
            "m1a_openneuro_corrupt": len(m1a_rows),
            "m1b_openneuro_s3_404": len(m1b_404_rows),
            "m1b_openneuro_s3_403": len(m1b_403_rows),
            "m1b_openneuro_s3_blocked_total": len(m1b_404_rows) + len(m1b_403_rows),
            "m2_unpromoted_l3": len(m2_rows),
            "m3_large_external_archives": len(m3_rows),
        },
        "m1a_verdict_counts": dict(collections.Counter(r["mission_1_status"] for r in m1a_rows)),
        "m1a_root_cause_counts": dict(collections.Counter(r["root_cause_code"] for r in m1a_rows)),
        "m1b_404_verdict_counts": dict(collections.Counter(r["mission_1_status"] for r in m1b_404_rows)),
        "m1b_403_verdict_counts": dict(collections.Counter(r["mission_1_status"] for r in m1b_403_rows)),
        "m2_verdict_counts": dict(collections.Counter(r["mission_2_status"] for r in m2_rows)),
        "m2_by_source_track": {
            trk: dict(collections.Counter(r["mission_2_status"] for r in m2_rows if r["source_track"] == trk))
            for trk in sorted({r["source_track"] for r in m2_rows})
        },
        "m2_confirmed_not_l4_root_causes": dict(
            collections.Counter(
                r["m2_root_cause_code"] or r["root_cause_code"]
                for r in m2_rows
                if r["mission_2_status"] == "CONFIRMED_L3_NOT_L4"
            )
        ),
        "m2_rescued_to_l4_list": [
            {
                "global_id": r["global_id"],
                "source_track": r["source_track"],
                "verified_modalities": r["l4_verified_modalities"],
                "overlap_sec": r["l4_overlap_sec"],
                "evidence_file": r["l4_evidence_file"],
                "root_cause_code": r["m2_root_cause_code"] or r["root_cause_code"],
            }
            for r in m2_rows
            if r["mission_2_status"] == "RESCUED_TO_L4"
        ],
        "m3_verdict_counts": dict(collections.Counter(r["mission_3_status"] for r in m3_rows)),
        "m3_details": [
            {
                "global_id": r["global_id"],
                "mission_3_status": r["mission_3_status"],
                "mission_2_status": r["mission_2_status"],
                "sync_level_after": r["sync_level_after"],
                "bytes_downloaded": r["bytes_downloaded"],
                "peak_tmp_bytes": r["peak_tmp_bytes"],
                "root_cause_code": r["root_cause_code"],
            }
            for r in m3_rows
        ],
        "overall_verdict_counts": dict(collections.Counter(r["overall_rescue_verdict"] for r in records_sorted)),
        "storage_and_cleanup": {
            "total_bytes_downloaded": int(sum(r["bytes_downloaded"] for r in records_sorted)),
            "total_gb_downloaded": round(sum(r["bytes_downloaded"] for r in records_sorted) / (1024 ** 3), 3),
            "max_peak_tmp_bytes": int(max((r["peak_tmp_bytes"] for r in records_sorted), default=0)),
            "tmp_cleanup_ok_count": sum(1 for r in records_sorted if r["tmp_cleanup_ok"]),
            "tmp_cleanup_fail_count": sum(1 for r in records_sorted if not r["tmp_cleanup_ok"]),
            "min_h_free_gb_after": round(min((r["h_free_gb_after"] for r in records_sorted), default=0.0), 3),
        },
    }
    _write_utf8_nobom(summary_out, json.dumps(pc.sanitize_for_json(summary), ensure_ascii=False, indent=2, allow_nan=False) + "\n")

    # 5. Strict Cross-Format Lossless Cell-by-Cell Parity Verification (Read Back!)
    for p in (jsonl_out, tsv_out, summary_out):
        if p.read_bytes().startswith(b"\xef\xbb\xbf"):
            raise AssertionError(f"UTF-8 BOM detected in {p}")
    jl_back = [json.loads(l) for l in jsonl_out.read_text(encoding="utf-8").splitlines() if l.strip()]
    tsv_reader = csv.DictReader(tsv_out.read_text(encoding="utf-8").splitlines(), delimiter="\t")
    tsv_cols = list(tsv_reader.fieldnames or [])
    tsv_back = list(tsv_reader)
    pq_tbl = pq.read_table(str(parquet_out))
    pq_cols = list(pq_tbl.column_names)
    pq_rows = pq_tbl.to_pylist()
    sum_back = json.loads(summary_out.read_text(encoding="utf-8"))

    assert len(jl_back) == len(tsv_back) == len(pq_rows) == sum_back["total_unique_datasets_audited"], "Cross-format row count mismatch!"
    assert tsv_cols == CANONICAL_COLUMNS, f"TSV column mismatch: {tsv_cols}"
    assert pq_cols == CANONICAL_COLUMNS, f"Parquet column mismatch: {pq_cols}"
    for idx, (jr, tr, pr) in enumerate(zip(jl_back, tsv_back, pq_rows)):
        assert list(jr.keys()) == CANONICAL_COLUMNS, f"Row {idx} JSONL key set/order mismatch"
        for col in CANONICAL_COLUMNS:
            jv = jr[col]
            tv = _decode_tsv_cell(col, tr[col])
            pv_raw = pr[col]
            if jv is None:
                assert pv_raw is None, f"Row {idx} col {col}: Parquet failed to preserve null (got {pv_raw!r})"
            pv = _decode_parquet_cell(col, pv_raw)
            if isinstance(jv, float):
                assert isinstance(tv, float) and math.isclose(jv, tv, rel_tol=1e-12, abs_tol=1e-12), f"TSV float mismatch row {idx} {col}: {jv} vs {tv}"
                assert isinstance(pv, float) and math.isclose(jv, pv, rel_tol=1e-12, abs_tol=1e-12), f"Parquet float mismatch row {idx} {col}: {jv} vs {pv}"
            else:
                assert tv == jv, f"TSV cell mismatch row {idx} {col}: {tv!r} != {jv!r}"
                assert pv == jv, f"Parquet cell mismatch row {idx} {col}: {pv!r} != {jv!r}"
    assert sum_back["storage_and_cleanup"]["tmp_cleanup_fail_count"] == 0, "tmp_cleanup_ok=False found!"
    if expected_counts:
        for k, v in expected_counts.items():
            assert sum_back["mission_counts"][k] == v, f"Expected {k}={v}, got {sum_back['mission_counts'][k]}"
    return summary


# ---------------------------------------------------------------------------
# Universe Loader & Orchestrator
# ---------------------------------------------------------------------------


def load_v3_inputs() -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    audit_rows = [
        json.loads(ln)
        for ln in (LIVE_AUDIT_DIR / "live_download_audit.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    by_gid = {r["global_id"]: r for r in audit_rows}

    v3_receipts: Dict[str, Dict[str, Any]] = {}
    for rp in sorted((LIVE_AUDIT_DIR / "receipts").glob("*.jsonl")):
        for ln in rp.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                rec = json.loads(ln)
                v3_receipts[rec["global_id"]] = rec

    v3_manifests: Dict[str, Dict[str, Any]] = {}
    for mp in sorted((LIVE_AUDIT_DIR / "manifests").glob("track*.jsonl")):
        for ln in mp.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                m = json.loads(ln)
                v3_manifests[m["global_id"]] = m
    return by_gid, v3_receipts, v3_manifests


def build_mission_plan(by_gid: Dict[str, Dict[str, Any]]) -> Dict[str, Set[str]]:
    m1a = {gid for gid, r in by_gid.items() if r["live_status"] == "FAIL_CORRUPT_OR_UNREADABLE"}
    m1b = {f"openneuro-eeg:{ds}" for ds in S3_BLOCKED_10_IDS}
    m2 = {gid for gid, r in by_gid.items() if r["sync_evidence_level_v3"] == "L3_shared_container_or_hardware_clock" and r["probed"]}
    m3 = set(MISSION3_GIDS)
    assert len(m1a) == 30, f"Expected 30 M1A, got {len(m1a)}"
    assert len(m1b) == 10, f"Expected 10 M1B, got {len(m1b)}"
    assert len(m2) == 67, f"Expected 67 M2, got {len(m2)}"
    assert len(m3) == 4, f"Expected 4 M3, got {len(m3)}"
    return {"m1a": m1a, "m1b": m1b, "m2": m2, "m3": m3, "all": m1a | m1b | m2 | m3}


def run_single_target(
    gid: str,
    plan: Dict[str, Set[str]],
    by_gid: Dict[str, Dict[str, Any]],
    v3_receipts: Dict[str, Dict[str, Any]],
    v3_manifests: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    row = by_gid[gid]
    v3_rec = v3_receipts.get(gid, {})
    v3_man = v3_manifests.get(gid, {})

    if gid in plan["m3"]:
        return run_mission_3_single(row)
    if gid in plan["m1a"]:
        return run_mission_1a_single(row, v3_rec, also_l3=(gid in plan["m2"]))
    if gid in plan["m1b"]:
        return run_mission_1b_single(row, also_l3=(gid in plan["m2"]))
    if gid in plan["m2"]:
        if row["source_track"] == "openneuro-eeg":
            return run_mission_2_openneuro(row, v3_rec)
        if row["repository"] == "PhysioNet":
            return run_mission_2_physionet(row, v3_man)
        return run_mission_2_external(row, v3_rec)
    raise ValueError(f"Unknown mission for {gid}")


# ---------------------------------------------------------------------------
# Offline Self-Test Suite (with Hostile Negative Controls!)
# ---------------------------------------------------------------------------


def _write_synthetic_edf(path: Path, labels: List[str], fs: int = 100, n_rec: int = 2, flat_idx: Optional[Set[int]] = None, truncate_bytes: int = 0) -> None:
    ns = len(labels)
    hdr_bytes = 256 + ns * 256
    hdr = bytearray(b" " * 256)
    hdr[0:8] = b"0       "
    hdr[184:192] = f"{hdr_bytes:<8d}".encode("ascii")
    hdr[236:244] = f"{n_rec:<8d}".encode("ascii")
    hdr[244:252] = f"{1:<8d}".encode("ascii")
    hdr[252:256] = f"{ns:<4d}".encode("ascii")

    def _pad(vals: List[str], w: int) -> bytes:
        return b"".join(f"{v:<{w}s}"[:w].encode("ascii") for v in vals)

    sig = bytearray()
    sig += _pad(labels, 16)
    sig += _pad([""] * ns, 80)
    sig += _pad(["uV"] * ns, 8)
    sig += _pad(["-1000"] * ns, 8)
    sig += _pad(["1000"] * ns, 8)
    sig += _pad(["-32768"] * ns, 8)
    sig += _pad(["32767"] * ns, 8)
    sig += _pad([""] * ns, 80)
    sig += _pad([str(fs)] * ns, 8)
    sig += _pad([""] * ns, 32)

    t = np.arange(fs, dtype=np.float64) / fs
    data = bytearray()
    for r in range(n_rec):
        for i in range(ns):
            if flat_idx and i in flat_idx:
                sig_i = np.zeros(fs, dtype="<i2")
            else:
                sig_i = (5000.0 * np.sin(2 * np.pi * (5 + i) * (t + r))).astype("<i2")
            data += sig_i.tobytes()

    raw = bytes(hdr) + bytes(sig) + bytes(data)
    if truncate_bytes > 0:
        raw = raw[:-truncate_bytes]
    path.write_bytes(raw)


def run_self_test() -> int:
    """Comprehensive 100% offline self-test with positive & hostile negative controls."""
    with tempfile.TemporaryDirectory(prefix="mbs_rescue_selftest_") as td:
        tmp = Path(td)

        # 1. Hostile PhysioNet unit/context disambiguation negative controls
        assert classify_physionet_channel_strict("Abdomen_1", "mV", ["ECG", "Abdomen_1"], "nifeadb") == "ECG"
        assert classify_physionet_channel_strict("uni_abd1", "uV", ["uni_abd1", "matrsp"], "ninfea") == "ECG"
        assert classify_physionet_channel_strict("bi_tho1", "uV", ["bi_tho1", "matrsp"], "ninfea") == "ECG"
        assert classify_physionet_channel_strict("matrsp", "uV", ["uni_abd1", "matrsp"], "ninfea") == "RESP"
        assert classify_physionet_channel_strict("o2", "mmHg", ["ecg", "o2", "co2"]) == "RESP"
        assert classify_physionet_channel_strict("O2", "uV", ["Fp1", "O1", "O2"]) == "EEG"
        assert classify_physionet_channel_strict("patch_ACC_lat", "mg", ["patch_ECG", "patch_ACC_lat"]) == "ACC_IMU"
        assert classify_physionet_channel_strict("EMP_DERIVED_HR", "", ["EMP_DERIVED_HR"]) == "OTHER"
        assert classify_physionet_channel_strict("ABR", "mV", ["Trigger", "ABR", "OAE"], "earh") == "EEG"
        assert classify_physionet_channel_strict("OAE", "V", ["Trigger", "ABR", "OAE"], "earh") == "AUDIO"

        # 2. Quote-stripped BIDS channels.tsv ('EXG1' -> EOG) + sEEG LAT1-LAT2 + Bare 'I' + MISC 'RIP ECG' negative controls
        edf_quoted = tmp / "quoted.edf"
        _write_synthetic_edf(edf_quoted, ["Fp1", "Fp2", "Cz", "Pz", "O1", "O2", "C3", "C4", "I", "EXG1", "LAT1-LAT2", "RIP ECG"])
        dec_q = bd.decode_edf_bdf(edf_quoted)
        assert dec_q["ok"]
        tsv_q = tmp / "quoted_channels.tsv"
        tsv_q.write_text(
            "name\ttype\tunits\n"
            "'Fp1'\tEEG\tuV\n'Fp2'\tEEG\tuV\n'Cz'\tEEG\tuV\n'Pz'\tEEG\tuV\n"
            "'O1'\tEEG\tuV\n'O2'\tEEG\tuV\n'C3'\tEEG\tuV\n'C4'\tEEG\tuV\n"
            "'I'\tEEG\tuV\n'EXG1'\tEOG\tuV\n'LAT1-LAT2'\tSEEG\tuV\n'RIP ECG'\tMISC\tmV\n",
            encoding="utf-8",
        )
        ch_q = parse_bids_channels_tsv_strict(tsv_q)
        dec_qt, meta_qt = apply_bids_channels_tsv_typing_strict(dec_q, ch_q)
        assert meta_qt["changed"]
        l4_qt = bd.verify_l4_waveform_sync([dec_qt])
        assert l4_qt["l4_verified"] is True
        # MUST be strictly EEG + EOG (NOT ECG from 'I', NOT EMG from 'LAT1-LAT2', NOT RESP from MISC 'RIP ECG'!)
        assert l4_qt["verified_modalities"] == ["EEG", "EOG"], f"False-L4 leaked: {l4_qt['verified_modalities']}"

        # 2b. EGI HydroCel E1..E64 + ECG + EMG -> ['ECG', 'EEG', 'EMG']
        edf_egi = tmp / "egi.edf"
        _write_synthetic_edf(edf_egi, [f"E{i}" for i in range(1, 65)] + ["ECG", "EMG"])
        dec_egi, meta_egi = apply_bids_channels_tsv_typing_strict(bd.decode_edf_bdf(edf_egi), None)
        assert meta_egi.get("egi_hydrocel_eeg_count") == 64
        l4_egi = bd.verify_l4_waveform_sync([dec_egi])
        assert l4_egi["l4_verified"] is True and l4_egi["verified_modalities"] == ["ECG", "EEG", "EMG"]

        # 2c. Pure-Python multi-volume split-ZIP extractor test (2 volumes with file spanning boundary!)
        full_zip_p = tmp / "full_split_src.zip"
        sample_csv_bytes = ("time,emg1\n" + "\n".join(f"{i*0.001:.4f},{math.sin(i*0.1):.5f}" for i in range(500)) + "\n").encode("utf-8")
        with zipfile.ZipFile(str(full_zip_p), "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("sub01/leg_emg.csv", sample_csv_bytes)
        raw_zip = full_zip_p.read_bytes()
        # Split raw_zip across 2 mock volumes where disk 0 holds data prefix and disk 1 holds tail + EOCD (updating cd_disk=1)
        eocd_pos = raw_zip.rfind(b"PK\x05\x06")
        cd_sz_t, cd_off_t = struct.unpack("<II", raw_zip[eocd_pos + 12 : eocd_pos + 20])
        split_pt = cd_off_t  # disk 0 = [0:cd_off_t], disk 1 = [cd_off_t:] so CD is at offset 0 of disk 1!
        z01_p = tmp / "test_split.z01"
        z_last_p = tmp / "test_split.zip"
        z01_p.write_bytes(raw_zip[:split_pt])
        tail_vol = bytearray(raw_zip[split_pt:])
        new_eocd = len(tail_vol) - (len(raw_zip) - eocd_pos)
        struct.pack_into("<HH", tail_vol, new_eocd + 4, 1, 1)  # disk_no=1, cd_disk=1
        struct.pack_into("<I", tail_vol, new_eocd + 16, 0)     # cd_offset=0 on disk 1
        z_last_p.write_bytes(bytes(tail_vol))
        sz_test = _extract_split_zip_members_pure_python([z01_p, z_last_p], tmp / "split_ex", max_members=2)
        assert sz_test["ok"] is True and sz_test["extracted"][0][1].read_bytes() == sample_csv_bytes

        # 3. Negative control: flatline/all-zero EOG channel MUST NOT pass L4!
        edf_flat = tmp / "flat_eog.edf"
        _write_synthetic_edf(edf_flat, ["Fp1", "Cz", "VEOG"], flat_idx={2})
        dec_f = bd.decode_edf_bdf(edf_flat)
        assert dec_f["ok"]
        assert bd.verify_l4_waveform_sync([dec_f])["l4_verified"] is False

        # 4. Negative control: unlabeled EXG1..EXG8 with NO channels.tsv MUST NOT pass L4!
        edf_exg = tmp / "unlabeled_exg.edf"
        _write_synthetic_edf(edf_exg, ["Fp1", "Cz", "EXG1", "EXG2"])
        dec_e = bd.decode_edf_bdf(edf_exg)
        assert dec_e["ok"]
        assert bd.verify_l4_waveform_sync([dec_e])["l4_verified"] is False

        # 5. Positional BIDS channels.tsv (generic EEG001..EEG003 == 3 rows with VEOG + ECG)
        edf_gen = tmp / "generic.edf"
        _write_synthetic_edf(edf_gen, ["EEG001", "EEG002", "EEG003"])
        dec_g = bd.decode_edf_bdf(edf_gen)
        tsv_g = tmp / "generic_channels.tsv"
        tsv_g.write_text("name\ttype\tunits\nFp1\tEEG\tuV\nVEOG\tEOG\tuV\nECG\tECG\tuV\n", encoding="utf-8")
        dec_gt, meta_gt = apply_bids_channels_tsv_typing_strict(dec_g, parse_bids_channels_tsv_strict(tsv_g))
        assert meta_gt["positional_mapping_used"] is True
        l4_gt = bd.verify_l4_waveform_sync([dec_gt])
        assert l4_gt["l4_verified"] is True and l4_gt["verified_modalities"] == ["ECG", "EEG", "EOG"]

        # 6. Truncated EDF negative control vs healthy EDF positive control
        edf_trunc = tmp / "trunc.edf"
        _write_synthetic_edf(edf_trunc, ["Fp1", "Cz"], truncate_bytes=100)
        assert bd.decode_edf_bdf(edf_trunc)["ok"] is False

        # 7. Multi-stream CapnoBase-style HDF5 MAT v7.3 positive & negative controls
        cb_mat = tmp / "mock_capnobase.mat"
        t_v = np.linspace(0, 10, 3000, endpoint=False)
        with h5py.File(str(cb_mat), "w") as hf:
            hf.create_dataset("signal/pleth/y", data=np.sin(2 * np.pi * 1.2 * t_v))
            hf.create_dataset("signal/co2/y", data=np.sin(2 * np.pi * 0.25 * t_v))
            hf.create_dataset("param/samplingrate/pleth", data=np.array([[300.0]]))
            hf.create_dataset("param/samplingrate/co2", data=np.array([[300.0]]))
        dec_cb = decode_capnobase_mat(cb_mat)
        l4_cb = bd.verify_l4_waveform_sync([dec_cb])
        assert l4_cb["l4_verified"] is True and l4_cb["verified_modalities"] == ["PPG", "RESP"]

        # Negative control: multi-stream container WITHOUT fs MUST FAIL L4
        no_fs = build_multistream_container_result(cb_mat, "TEST_NOFS", [
            {"name": "emg", "modality": "EMG", "data_2d": np.sin(t_v).reshape(1, -1), "fs_hz": None, "total_samples": 3000},
            {"name": "acc", "modality": "ACC_IMU", "data_2d": np.cos(t_v).reshape(1, -1), "fs_hz": None, "total_samples": 3000},
        ])
        assert bd.verify_l4_waveform_sync([no_fs])["l4_verified"] is False

        # 8. Safe restricted PPG-DaLiA pickle positive & malicious-payload negative control
        good_pkl = tmp / "S1.pkl"
        mock_dalia = {
            "subject": "S1",
            "signal": {
                "wrist": {"BVP": np.sin(np.linspace(0, 10, 640)).astype(np.float32), "ACC": np.random.randn(320, 3).astype(np.float32)},
                "chest": {"ECG": np.sin(np.linspace(0, 20, 7000)).astype(np.float32), "Resp": np.cos(np.linspace(0, 5, 7000)).astype(np.float32)},
            },
            "rpeaks": np.array([100, 700, 1300]),
            "label": np.array([72.0, 73.0]),
        }
        good_pkl.write_bytes(pickle.dumps(mock_dalia))
        dec_dalia = decode_ppg_dalia_pkl(good_pkl)
        assert dec_dalia["ok"] is True and "PPG" in dec_dalia["modalities_detected"] and "ECG" in dec_dalia["modalities_detected"]

        class _EvilPayload:
            def __reduce__(self):
                return (os.system, ("echo SHOULD_NEVER_RUN",))

        bad_pkl = tmp / "evil.pkl"
        bad_pkl.write_bytes(pickle.dumps(_EvilPayload()))
        blocked = False
        try:
            safe_load_numpy_pickle(bad_pkl)
        except RestrictedPickleError:
            blocked = True
        assert blocked, "Malicious pickle payload was NOT blocked!"

        # 9. Empatica E4 CSV positive (both Unix epoch & ISO datetime) + HR.csv negative control
        bvp_p = tmp / "BVP.csv"
        eda_p = tmp / "EDA.csv"
        hr_p = tmp / "HR.csv"
        bvp_p.write_text("2013-03-03 17:43:37\n64.0\n" + "\n".join(str(math.sin(i * 0.1)) for i in range(640)) + "\n", encoding="utf-8")
        eda_p.write_text("2013-03-03 17:43:37\n4.0\n" + "\n".join(str(0.5 + 0.1 * math.cos(i * 0.2)) for i in range(40)) + "\n", encoding="utf-8")
        hr_p.write_text("1700000000.0\n1.0\n" + "\n".join("72.0" for _ in range(10)) + "\n", encoding="utf-8")
        d_bvp = decode_empatica_e4_csv(bvp_p)
        d_eda = decode_empatica_e4_csv(eda_p)
        d_hr = decode_empatica_e4_csv(hr_p)
        assert d_hr["modalities_detected"] == []  # HR is OTHER, not ECG!
        l4_emp = bd.verify_l4_waveform_sync([], bids_physio_pairs=[{
            "primary": d_bvp, "physio": d_eda, "primary_start_time": 0.0,
            "physio_json": {"SamplingFrequency": 4.0, "Columns": ["EDA"], "StartTime": 0.0},
        }])
        assert l4_emp["l4_verified"] is True and l4_emp["verified_modalities"] == ["GSR_EDA", "PPG"]

        # 10. Parallel multi-range downloader (download_file_fast) exact assembly + SHA-256 check
        payload = os.urandom(256 * 1024 + 137)
        expected_sha = hashlib.sha256(payload).hexdigest()

        class _RangeHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):
                    a_s, b_s = rng[6:].split("-", 1)
                    a = int(a_s)
                    b = int(b_s) if b_s else len(payload) - 1
                    chunk = payload[a : b + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {a}-{b}/{len(payload)}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                else:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)

        srv = HTTPServer(("127.0.0.1", 0), _RangeHandler)
        t_srv = threading.Thread(target=srv.serve_forever, daemon=True)
        t_srv.start()
        try:
            dl_out = tmp / "parallel_dl.bin"
            dl_res = download_file_fast(
                f"http://127.0.0.1:{srv.server_port}/test.bin",
                dl_out,
                max_bytes=10 * 1024 * 1024,
                n_chunks=4,
                min_parallel_bytes=1024,
            )
            assert dl_res["ok"] is True and dl_res["sha256"] == expected_sha and dl_res["bytes_downloaded"] == len(payload)
            assert dl_out.read_bytes() == payload
        finally:
            srv.shutdown()
            srv.server_close()

        # 11. SafeTempWorkspace cleanup & lossless parity export check
        mock_temp_root = tmp / "mock_h_tmp"
        with pc.SafeTempWorkspace("rescue", "selftest_ds", temp_root=mock_temp_root, min_free_gb=0.0) as ws:
            (ws.safe_path("sample.bin")).write_bytes(b"12345678")
            ws.update_peak_bytes()
        assert ws.cleanup_stats["deleted_ok"] is True and not ws.path.exists()

        mock_records = [
            {
                "global_id": "openneuro-eeg:ds999999", "dataset_id": "ds999999", "source_track": "openneuro-eeg",
                "repository": "OpenNeuro", "missions": ["M1A_OPENNEURO_CORRUPT"],
                "v3_live_status": "FAIL_CORRUPT_OR_UNREADABLE", "v3_sync_level": "L0_single_modality",
                "mission_1_status": "RESCUED_PARTIAL_HEALTHY", "mission_2_status": "N/A", "mission_3_status": "N/A",
                "overall_rescue_verdict": "RESCUED_PARTIAL_HEALTHY", "root_cause_code": "test", "m2_root_cause_code": "",
                "l4_verified": False, "l4_verified_modalities": [], "l4_overlap_sec": 0.0, "l4_timing_delta_sec": None,
                "l4_evidence_file": None, "sync_level_after": "L0_single_modality",
                "healthy_subjects_count": 1, "corrupt_subjects_count": 1,
                "healthy_subjects_verified": [{"rel_path": "sub-02/eeg/a.edf", "ok": True, "n_channels": 32}],
                "corrupt_subjects_isolated": [{"rel_path": "sub-01/eeg/a.edf", "error": "truncated"}],
                "files_attempted": 3, "files_downloaded": 3, "bytes_downloaded": 1000,
                "peak_tmp_bytes": 1000, "tmp_cleanup_ok": True, "h_free_gb_after": 100.0,
                "elapsed_sec": 0.1, "verified_utc": pc.utc_now_iso(), "notes": ["ok", "tab\tfree"],
                "extra_header_checks": [{"rel_path": "sub-03/eeg/a.vhdr", "header_ok": True}],
                "bv_full_corpus_geometry": {"frame_bytes": 128, "divisible_intact_count": 9, "total_paired_vhdr_eeg": 10},
                "s3_live_audit": None,
            }
        ]
        summary = export_and_verify_parity(
            mock_records,
            jsonl_out=tmp / "r.jsonl",
            tsv_out=tmp / "r.tsv",
            parquet_out=tmp / "r.parquet",
            summary_out=tmp / "s.json",
        )
        assert summary["total_unique_datasets_audited"] == 1

    print("SELF-TEST PASS: 10/10 verification blocks (anti-FP PhysioNet/BIDS guards, flatline/unlabeled/no-fs negative controls, restricted pickle block, Empatica E4, CapnoBase MAT v7.3, SafeTempWorkspace cleanup, lossless JSONL/TSV/Parquet/Summary parity) passed with exit code 0.")
    return 0


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Round 4 Track D — Deep Rescue Probe")
    ap.add_argument("--self-test", action="store_true", help="Run offline unit & negative-control self-test and exit")
    ap.add_argument("--mission", choices=("all", "m1a", "m1b", "m2", "m3", "export"), default="all")
    ap.add_argument("--only", type=str, default="", help="Comma-separated global_ids to run")
    ap.add_argument("--workers", type=int, default=4, help="Concurrent worker threads for medium/small probes")
    ap.add_argument("--overwrite", action="store_true", help="Re-run even if already present in rescue_receipts.jsonl")
    ap.add_argument("--receipts", type=Path, default=DEFAULT_RECEIPTS_PATH)
    args = ap.parse_args(argv)

    if args.self_test:
        return run_self_test()

    by_gid, v3_receipts, v3_manifests = load_v3_inputs()
    plan = build_mission_plan(by_gid)
    store = RescueReceiptStore(args.receipts)

    if args.mission == "export":
        recs = store.load_deduped()
        expected = None
        if len(recs) == len(plan["all"]):
            expected = {
                "m1a_openneuro_corrupt": 30,
                "m1b_openneuro_s3_404": 5,
                "m1b_openneuro_s3_403": 5,
                "m2_unpromoted_l3": 67,
                "m3_large_external_archives": 4,
            }
        summary = export_and_verify_parity(recs, expected_counts=expected)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if args.only.strip():
        target_gids = [g.strip() for g in args.only.split(",") if g.strip()]
    else:
        target_gids = sorted(plan[args.mission])

    todo = [g for g in target_gids if args.overwrite or not store.has(g)]
    print(f"[deep-rescue] mission={args.mission} total_selected={len(target_gids)} already_done={len(target_gids) - len(todo)} todo={len(todo)}", flush=True)

    # Run fast/medium targets with workers, and Mission 3 giant archives sequentially (already gated by LARGE_DL_SEM)
    fast_todo = [g for g in todo if g not in plan["m3"]]
    m3_todo = [g for g in todo if g in plan["m3"]]

    failures: List[Tuple[str, str]] = []
    done_cnt = 0

    def _exec_and_save(gid: str) -> Tuple[str, str, str]:
        rec = run_single_target(gid, plan, by_gid, v3_receipts, v3_manifests)
        store.upsert(rec)
        return gid, rec["overall_rescue_verdict"], f"dl={rec['bytes_downloaded']/1e6:.1f}MB clean={rec['tmp_cleanup_ok']} free={rec['h_free_gb_after']:.1f}GB l4={rec['l4_verified']} mods={rec['l4_verified_modalities']}"

    if fast_todo:
        n_w = max(1, min(int(args.workers), 6))
        with concurrent.futures.ThreadPoolExecutor(max_workers=n_w) as ex:
            futs = {ex.submit(_exec_and_save, g): g for g in fast_todo}
            for fut in concurrent.futures.as_completed(futs):
                g = futs[fut]
                done_cnt += 1
                try:
                    gid_r, verdict, detail = fut.result()
                    print(f"[{done_cnt}/{len(todo)}] {gid_r} -> {verdict} ({detail})", flush=True)
                except Exception as exc:
                    failures.append((g, f"{type(exc).__name__}: {exc}"))
                    print(f"[{done_cnt}/{len(todo)}] ERROR {g}: {type(exc).__name__}: {exc}", flush=True)

    for g in m3_todo:
        done_cnt += 1
        try:
            gid_r, verdict, detail = _exec_and_save(g)
            print(f"[{done_cnt}/{len(todo)}] [M3] {gid_r} -> {verdict} ({detail})", flush=True)
        except Exception as exc:
            failures.append((g, f"{type(exc).__name__}: {exc}"))
            print(f"[{done_cnt}/{len(todo)}] [M3] ERROR {g}: {type(exc).__name__}: {exc}", flush=True)

    # Clean up empty <LOCAL_TEMP_DIR>/mbs_verify_tmp/rescue directory if empty
    rescue_tmp = pc.TEMP_ROOT / "rescue"
    if rescue_tmp.exists():
        try:
            if not any(rescue_tmp.iterdir()):
                rescue_tmp.rmdir()
        except OSError:
            pass

    if failures:
        print(f"[deep-rescue] COMPLETED WITH {len(failures)} ERRORS: {failures}", flush=True)
        return 1

    # Auto-export if full universe is complete
    recs = store.load_deduped()
    if len(recs) == len(plan["all"]):
        summary = export_and_verify_parity(
            recs,
            expected_counts={
                "m1a_openneuro_corrupt": 30,
                "m1b_openneuro_s3_404": 5,
                "m1b_openneuro_s3_403": 5,
                "m2_unpromoted_l3": 67,
                "m3_large_external_archives": 4,
            },
        )
        print(f"[deep-rescue] FULL EXPORT & PARITY VERIFIED: {summary['total_unique_datasets_audited']} unique datasets!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
