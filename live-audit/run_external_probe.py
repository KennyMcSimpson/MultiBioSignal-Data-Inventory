# -*- coding: utf-8 -*-
"""Track 2 — Live Real-File Download, Binary Decoding & H:-Drive Cleanup Probe
for ALL 87 External (Non-OpenNeuro, Non-PhysioNet) `open_direct` Datasets.

Ownership:
- data-inventory/live-download-audit/run_external_probe.py
- data-inventory/live-download-audit/receipts/track2_external.jsonl
- temp subdir <LOCAL_TEMP_DIR>/mbs_verify_tmp/external/ (strictly via SafeTempWorkspace)

Python: python (UTF-8 without BOM).
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import csv
import gzip
import hashlib
import io
import json
import math
import os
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
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import h5py
import numpy as np
import pandas as pd
import requests
import scipy.io
from bs4 import BeautifulSoup

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from biosignal_decoders import (  # noqa: E402
    PHYSIOLOGICAL_MODALITIES,
    classify_channel_modality,
    compute_signal_qc,
    decode_any,
    decode_edf_bdf,
    decode_fif_header,
    decode_hdf5,
    decode_mat,
    decode_tabular_or_text,
    verify_l4_waveform_sync,
)
from probe_common import (  # noqa: E402
    TEMP_ROOT,
    ArchiveSecurityError,
    DiskSpaceGuardError,
    ReceiptStore,
    SafeTempWorkspace,
    check_disk_free_gb,
    download_file,
    http_head_probe,
    inspect_remote_zip_toc,
    make_session,
    safe_extract_archive,
    sanitize_for_json,
    sanitize_id,
    stream_extract_tar_prefix,
    utc_now_iso,
)

# ---------------------------------------------------------------------------
# Constants & Safety Caps
# ---------------------------------------------------------------------------

DEFAULT_MANIFEST = SCRIPT_DIR / "manifests" / "track2_external.jsonl"
DEFAULT_RECEIPTS = SCRIPT_DIR / "receipts" / "track2_external.jsonl"
UNRAR_EXE = Path(r"C:\Program Files\WinRAR\UnRAR.exe")

# Bounded caps keeping peak <LOCAL_TEMP_DIR>/mbs_verify_tmp/external/ usage well under 15 GB
MAX_FULL_DATASET_BYTES = 260 * 1024 * 1024        # 260 MiB full small dataset
MAX_SINGLE_WAVEFORM_BYTES = 260 * 1024 * 1024     # 260 MiB single direct waveform
MAX_FALLBACK_SINGLE_BYTES = 1150 * 1024 * 1024    # 1.15 GiB fallback when smallest file > 260 MiB
MAX_DATASET_TOTAL_BYTES = 450 * 1024 * 1024       # 450 MiB total per dataset
MAX_ARCHIVE_DIRECT_BYTES = 520 * 1024 * 1024      # 520 MiB direct archive download
MAX_REMOTE_ZIP_MEMBER_COMP = 260 * 1024 * 1024    # 260 MiB compressed member via HTTP Range
MAX_REMOTE_ZIP_MEMBER_UNCOMP = 850 * 1024 * 1024  # 850 MiB uncompressed member via HTTP Range
MAX_REMOTE_ZIP_FALLBACK_COMP = 850 * 1024 * 1024  # 850 MiB single-member fallback for Ninapro DB7 etc.
MAX_TAR_STREAM_BYTES = 220 * 1024 * 1024          # 220 MiB streaming tar/tar.gz prefix
MAX_EXTRACTED_BYTES = 1400 * 1024 * 1024          # 1.4 GiB extraction cap per dataset
MAX_COMPANION_BYTES = 40 * 1024 * 1024            # 40 MiB companion table/metadata

WAVEFORM_EXTS = (
    ".edf", ".edf+", ".bdf", ".bdf+", ".rec", ".gdf",
    ".vhdr", ".set", ".hea",
    ".h5", ".hdf5", ".snirf", ".nwb",
    ".mat", ".fif", ".fif.gz",
    ".wav", ".aif", ".aiff",
    ".npy", ".npz",
    ".asc", ".arff", ".ts",
)
TABULAR_OR_TEXT_SIGNAL_EXTS = (
    ".csv", ".tsv", ".csv.gz", ".tsv.gz", ".txt", ".xml", ".json", ".jsonl", ".parquet",
)
COMPANION_TABLE_EXTS = (
    ".csv", ".tsv", ".xlsx", ".xls", ".json", ".jsonl", ".yaml", ".yml", ".txt",
)
ARCHIVE_EXTS = (
    ".zip", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz", ".tar", ".rar",
)
SKIP_BINARY_EXTS = (
    ".mp4", ".avi", ".mov", ".mkv", ".mpg", ".mpeg", ".wmv",
    ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif", ".svg",
    ".pdf", ".doc", ".docx", ".ppt", ".pptx",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".apk", ".dmg", ".iso",
    ".m", ".py", ".r", ".sh", ".bat", ".ps1", ".md", ".html", ".htm", ".css", ".js",
)

# Per-host rate-limit semaphores / timestamps
_HOST_LOCKS: Dict[str, threading.Lock] = {}
_HOST_LAST_REQ: Dict[str, float] = {}
_HOST_REGISTRY_LOCK = threading.Lock()
_BNCI_HTML_CACHE: Dict[str, str] = {}
_BNCI_CACHE_LOCK = threading.Lock()


def _polite_throttle(host_key: str, min_interval_sec: float = 0.25) -> None:
    with _HOST_REGISTRY_LOCK:
        lk = _HOST_LOCKS.setdefault(host_key, threading.Lock())
    with lk:
        now = time.monotonic()
        prev = _HOST_LAST_REQ.get(host_key, 0.0)
        wait = min_interval_sec - (now - prev)
        if wait > 0:
            time.sleep(wait)
        _HOST_LAST_REQ[host_key] = time.monotonic()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _name_ext_lower(name: str) -> str:
    low = str(name).strip().lower()
    for multi in (".tar.gz", ".tar.bz2", ".tar.xz", ".tsv.gz", ".csv.gz", ".jsonl.gz", ".fif.gz"):
        if low.endswith(multi):
            return multi
    return Path(low).suffix


def _is_macos_junk(name: str) -> bool:
    norm = name.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    if any(p == "__MACOSX" or p.startswith("._") for p in parts):
        return True
    if parts and parts[-1] in (".DS_Store", "Thumbs.db"):
        return True
    return False


def _is_waveform_filename(name: str) -> bool:
    if _is_macos_junk(name):
        return False
    ext = _name_ext_lower(name)
    return ext in WAVEFORM_EXTS


def _is_archive_filename(name: str) -> bool:
    if _is_macos_junk(name):
        return False
    ext = _name_ext_lower(name)
    return ext in ARCHIVE_EXTS


def _is_companion_filename(name: str) -> bool:
    if _is_macos_junk(name):
        return False
    ext = _name_ext_lower(name)
    return ext in COMPANION_TABLE_EXTS


def _looks_like_html_or_login(path: Path, content_type: str = "") -> Optional[str]:
    """Detect if a downloaded file is actually an HTML error/login/captcha page."""
    try:
        with path.open("rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    low_ct = (content_type or "").lower()
    low_head = head.lstrip().lower()
    is_html = (
        "text/html" in low_ct
        or low_head.startswith((b"<!doctype html", b"<html", b"<?xml version=\"1.0\"?>\n<!doctype html"))
    )
    if not is_html:
        return None
    text = head.decode("utf-8", errors="ignore").lower()
    if any(tok in text for tok in ("captcha", "cloudflare", "verify you are human", "challenge-platform", "turnstile")):
        return "html_captcha_or_anti_bot_gate"
    if any(tok in text for tok in ("sign in", "log in", "login", "password", "unauthorized", "access denied", "request access")):
        return "html_login_or_access_gate"
    return "html_page_instead_of_binary_asset"


def _http_get_json(
    sess: requests.Session,
    url: str,
    *,
    timeout: float = 35.0,
    retries: int = 3,
    headers: Optional[Dict[str, str]] = None,
    throttle_key: Optional[str] = None,
    throttle_sec: float = 0.25,
) -> Tuple[Optional[Any], Optional[int], Optional[str]]:
    last_status: Optional[int] = None
    last_err: Optional[str] = None
    for attempt in range(retries + 1):
        if throttle_key:
            _polite_throttle(throttle_key, throttle_sec)
        try:
            r = sess.get(url, allow_redirects=True, timeout=timeout, headers=headers or {})
            last_status = r.status_code
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                ra = r.headers.get("Retry-After")
                wait = min(25.0, float(ra)) if (ra and ra.isdigit()) else min(20.0, 1.5 * (2 ** attempt))
                time.sleep(wait)
                continue
            if r.status_code != 200:
                return None, r.status_code, f"HTTP {r.status_code}"
            try:
                return r.json(), 200, None
            except ValueError as exc:
                return None, 200, f"Invalid JSON response: {exc}"
        except requests.RequestException as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(min(15.0, 1.2 * (2 ** attempt)))
                continue
    return None, last_status, last_err or "http_get_json_failed"


def _http_get_text(
    sess: requests.Session,
    url: str,
    *,
    timeout: float = 35.0,
    retries: int = 2,
    headers: Optional[Dict[str, str]] = None,
    throttle_key: Optional[str] = None,
    throttle_sec: float = 0.25,
) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    last_status: Optional[int] = None
    last_err: Optional[str] = None
    final_url = url
    for attempt in range(retries + 1):
        if throttle_key:
            _polite_throttle(throttle_key, throttle_sec)
        try:
            r = sess.get(url, allow_redirects=True, timeout=timeout, headers=headers or {})
            last_status = r.status_code
            final_url = r.url
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(min(20.0, 1.5 * (2 ** attempt)))
                continue
            if r.status_code != 200:
                return None, r.status_code, final_url, f"HTTP {r.status_code}"
            return r.text, 200, final_url, None
        except requests.RequestException as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(min(12.0, 1.2 * (2 ** attempt)))
                continue
    return None, last_status, final_url, last_err or "http_get_text_failed"


# ---------------------------------------------------------------------------
# Remote ZIP Range Parser + Selective Member Extractor (ZIP32 & ZIP64)
# ---------------------------------------------------------------------------


def _parse_cd_with_offsets(cd_bytes: bytes) -> List[Dict[str, Any]]:
    """Parse ZIP Central Directory preserving 64-bit local_header_offset."""
    entries: List[Dict[str, Any]] = []
    pos = 0
    end = len(cd_bytes)
    while pos + 46 <= end:
        if cd_bytes[pos : pos + 4] != b"PK\x01\x02":
            break
        (
            _ver_made,
            _ver_need,
            flags,
            comp_method,
            _mtime,
            _mdate,
            _crc32,
            comp_size,
            uncomp_size,
            fname_len,
            extra_len,
            comment_len,
            _disk_start,
            _int_attr,
            ext_attr,
            rel_off,
        ) = struct.unpack("<HHHHHHIIIHHHHHII", cd_bytes[pos + 4 : pos + 46])

        fn_start = pos + 46
        fn_end = fn_start + fname_len
        ex_end = fn_end + extra_len
        cm_end = ex_end + comment_len
        if cm_end > end:
            break

        encoding = "utf-8" if (flags & 0x800) else "cp437"
        filename = cd_bytes[fn_start:fn_end].decode(encoding, errors="replace")

        if comp_size == 0xFFFFFFFF or uncomp_size == 0xFFFFFFFF or rel_off == 0xFFFFFFFF:
            ep = fn_end
            while ep + 4 <= ex_end:
                hid, hsz = struct.unpack("<HH", cd_bytes[ep : ep + 4])
                ep += 4
                if hid == 0x0001 and ep + hsz <= ex_end:
                    zpos = ep
                    if uncomp_size == 0xFFFFFFFF and zpos + 8 <= ep + hsz:
                        uncomp_size = struct.unpack("<Q", cd_bytes[zpos : zpos + 8])[0]
                        zpos += 8
                    if comp_size == 0xFFFFFFFF and zpos + 8 <= ep + hsz:
                        comp_size = struct.unpack("<Q", cd_bytes[zpos : zpos + 8])[0]
                        zpos += 8
                    if rel_off == 0xFFFFFFFF and zpos + 8 <= ep + hsz:
                        rel_off = struct.unpack("<Q", cd_bytes[zpos : zpos + 8])[0]
                        zpos += 8
                    break
                ep += hsz

        mode = (ext_attr >> 16) & 0o170000
        is_symlink = (mode == 0o120000)

        entries.append(
            {
                "filename": filename,
                "compressed_size": int(comp_size),
                "uncompressed_size": int(uncomp_size),
                "compress_method": int(comp_method),
                "local_header_offset": int(rel_off),
                "is_dir": filename.endswith("/"),
                "is_symlink": is_symlink,
                "encrypted": bool(flags & 0x1),
            }
        )
        pos = cm_end
    return entries


def _safe_rel_member_path(member_name: str, dest_dir: Path) -> Optional[Path]:
    """Validate archive member path against zip-slip / drive / reserved names."""
    if not member_name or "\x00" in member_name:
        return None
    norm = member_name.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return None
    parts = [pt for pt in norm.split("/") if pt not in ("", ".")]
    if not parts or any(pt == ".." for pt in parts):
        return None
    # Guard Windows path length & illegal chars inside workspace
    safe_parts = [re.sub(r'[<>:"|?*]', "_", pt) for pt in parts]
    dest_root = dest_dir.resolve()
    target = (dest_dir.joinpath(*safe_parts)).resolve()
    if not target.is_relative_to(dest_root):
        return None
    # Keep total path < 230 chars so Windows never hits MAX_PATH issues
    if len(str(target)) > 230:
        h = hashlib.sha1(member_name.encode("utf-8", errors="replace")).hexdigest()[:10]
        leaf = safe_parts[-1]
        if len(leaf) > 80:
            ext = _name_ext_lower(leaf)
            leaf = leaf[: 75 - len(ext)] + ext
        target = (dest_dir / f"m_{h}_{leaf}").resolve()
        if not target.is_relative_to(dest_root):
            return None
    return target


def _rank_zip_members(entries: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Select up to 3 stratified waveform/data members + companions (e.g. .eeg/.vmrk/.fdt/.dat)."""
    by_norm = {e["filename"].replace("\\", "/"): e for e in entries if not e["is_dir"] and not e["is_symlink"]}

    def _file_score(e: Dict[str, Any]) -> Tuple[int, int]:
        fn = e["filename"]
        if _is_macos_junk(fn) or e.get("encrypted"):
            return (-100, 0)
        ext = _name_ext_lower(fn)
        sz = e["uncompressed_size"]
        if sz <= 0:
            return (-100, 0)
        if ext in (".edf", ".edf+", ".bdf", ".bdf+", ".rec", ".gdf", ".vhdr", ".set", ".hea", ".h5", ".hdf5", ".snirf", ".nwb", ".fif"):
            return (100, -abs(sz - 8 * 1024 * 1024))
        if ext in (".mat", ".wav", ".npy", ".npz"):
            return (90, -abs(sz - 5 * 1024 * 1024))
        if ext in (".asc", ".arff", ".ts"):
            return (80, -abs(sz - 2 * 1024 * 1024))
        if ext in (".csv", ".tsv", ".csv.gz", ".tsv.gz", ".txt", ".xml"):
            low = fn.lower()
            if any(k in low for k in ("readme", "license", "citation", "manifest", "sha256", "md5")):
                return (10, -sz)
            return (65, -abs(sz - 2 * 1024 * 1024))
        if ext in (".json", ".jsonl", ".parquet", ".xlsx"):
            return (40, -sz)
        if ext in (".zip", ".tar.gz", ".tgz"):
            # Nested archive (e.g. subject zip inside giant zip) — pick smallest valid one
            return (30, -sz)
        return (-50, 0)

    candidates = [
        e for e in entries
        if not e["is_dir"]
        and not e["is_symlink"]
        and not e.get("encrypted")
        and e["compress_method"] in (0, 8)
        and 0 < e["compressed_size"] <= MAX_REMOTE_ZIP_MEMBER_COMP
        and 0 < e["uncompressed_size"] <= MAX_REMOTE_ZIP_MEMBER_UNCOMP
        and _file_score(e)[0] > 0
    ]
    if not candidates:
        # Fallback: allow 1 single smallest waveform member up to MAX_REMOTE_ZIP_FALLBACK_COMP (e.g. Ninapro DB7 750 MB .mat)
        fb = [
            e for e in entries
            if not e["is_dir"]
            and not e["is_symlink"]
            and not e.get("encrypted")
            and e["compress_method"] in (0, 8)
            and 0 < e["compressed_size"] <= MAX_REMOTE_ZIP_FALLBACK_COMP
            and 0 < e["uncompressed_size"] <= MAX_REMOTE_ZIP_FALLBACK_COMP
            and _file_score(e)[0] > 0
        ]
        fb.sort(key=lambda e: e["compressed_size"])
        candidates = fb[:1]
    candidates.sort(key=_file_score, reverse=True)

    picked: List[Dict[str, Any]] = []
    picked_names: Set[str] = set()
    companions: List[Dict[str, Any]] = []

    def _add_if_present(norm_path: str) -> None:
        if norm_path in by_norm and norm_path not in picked_names:
            ce = by_norm[norm_path]
            if (
                ce["compress_method"] in (0, 8)
                and ce["compressed_size"] <= MAX_REMOTE_ZIP_MEMBER_COMP
                and ce["uncompressed_size"] <= MAX_REMOTE_ZIP_MEMBER_UNCOMP
            ):
                picked_names.add(norm_path)
                companions.append(ce)

    # Pick up to 2 primary waveform files (prefer distinct folders/subjects) + 1 tabular companion
    seen_dirs: Set[str] = set()
    for e in candidates:
        if len(picked) >= 2:
            break
        score = _file_score(e)[0]
        if score < 30:
            continue
        norm = e["filename"].replace("\\", "/")
        parent = norm.rsplit("/", 1)[0] if "/" in norm else ""
        if len(picked) == 1 and parent in seen_dirs and len(candidates) > 5:
            # Try to find a second subject/folder first
            continue
        picked.append(e)
        picked_names.add(norm)
        seen_dirs.add(parent)

        ext = _name_ext_lower(norm)
        stem = norm[: -len(ext)] if ext else norm
        if ext == ".vhdr":
            _add_if_present(stem + ".eeg")
            _add_if_present(stem + ".vmrk")
        elif ext == ".set":
            _add_if_present(stem + ".fdt")
        elif ext == ".hea":
            _add_if_present(stem + ".dat")

    # If diversity filter left us with only 1, grab next best candidate
    if len(picked) < 2:
        for e in candidates:
            if len(picked) >= 2:
                break
            norm = e["filename"].replace("\\", "/")
            if norm in picked_names or _file_score(e)[0] < 30:
                continue
            picked.append(e)
            picked_names.add(norm)
            ext = _name_ext_lower(norm)
            stem = norm[: -len(ext)] if ext else norm
            if ext == ".vhdr":
                _add_if_present(stem + ".eeg")
                _add_if_present(stem + ".vmrk")
            elif ext == ".set":
                _add_if_present(stem + ".fdt")
            elif ext == ".hea":
                _add_if_present(stem + ".dat")

    # Also grab 1 small companion metadata table if available
    for e in entries:
        if len(companions) >= 4:
            break
        fn = e["filename"]
        norm = fn.replace("\\", "/")
        if norm in picked_names or e["is_dir"] or e["is_symlink"] or _is_macos_junk(fn):
            continue
        ext = _name_ext_lower(fn)
        low = fn.lower()
        if (
            ext in (".csv", ".tsv", ".xlsx", ".json")
            and 0 < e["compressed_size"] <= MAX_COMPANION_BYTES
            and e["uncompressed_size"] <= MAX_COMPANION_BYTES
            and e["compress_method"] in (0, 8)
            and any(k in low for k in ("meta", "info", "subject", "participant", "label", "clinical", "diag", "attr", "summary", "readme"))
        ):
            picked_names.add(norm)
            companions.append(e)
            break

    return picked, companions


def _probe_size_via_range_get(
    url: str,
    sess: requests.Session,
    *,
    timeout: float = 30.0,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[int], Optional[int], Optional[bytes], Optional[str]]:
    """Probe remote file size using GET Range: bytes=0-63 (works on S3 presigned GET URLs where HEAD returns 403!)."""
    req_h = dict(headers or {})
    req_h["Range"] = "bytes=0-63"
    last_status = None
    last_err = None
    for attempt in range(3):
        try:
            with sess.get(url, allow_redirects=True, timeout=timeout, headers=req_h, stream=True) as r:
                last_status = r.status_code
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(1.5 * (2 ** attempt))
                    continue
                if r.status_code == 206:
                    head_bytes = r.raw.read(64) if hasattr(r, "raw") else r.content[:64]
                    cr = r.headers.get("Content-Range", "")
                    m = re.search(r"/(\d+)$", cr)
                    total = int(m.group(1)) if m else None
                    return total, 206, head_bytes, None
                if r.status_code == 200:
                    cl = r.headers.get("Content-Length")
                    total = int(cl) if (cl and cl.isdigit()) else None
                    head_bytes = r.raw.read(64)
                    return total, 200, head_bytes, None
                return None, r.status_code, None, f"HTTP {r.status_code}"
        except requests.RequestException as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < 2:
                time.sleep(1.5 * (2 ** attempt))
    return None, last_status, None, last_err or "range_probe_failed"


def remote_zip_inspect_and_extract(
    url: str,
    dest_dir: Path,
    *,
    sess: requests.Session,
    timeout: float = 45.0,
    headers: Optional[Dict[str, str]] = None,
    known_size: Optional[int] = None,
) -> Dict[str, Any]:
    """Inspect a huge remote ZIP via HTTP GET Range (ZERO HEAD calls so S3/Figshare/Mendeley presigned URLs work!)
    AND selectively extract 2-3 real waveform members."""
    req_headers = dict(headers or {})
    total_size = int(known_size) if (known_size is not None and int(known_size) > 0) else None
    if total_size is None:
        sz_p, st_p, _hb, err_p = _probe_size_via_range_get(url, sess, timeout=timeout, headers=req_headers)
        if sz_p is None:
            return {
                "ok": False,
                "toc_ok": False,
                "toc": {},
                "bytes_downloaded": 0,
                "extracted": [],
                "error": err_p or f"size_probe_failed(HTTP {st_p})",
            }
        total_size = sz_p

    if total_size < 22:
        return {"ok": False, "toc_ok": False, "toc": {}, "bytes_downloaded": 0, "extracted": [], "error": f"too_small:{total_size}"}

    def _fetch_range(start: int, end: int) -> Tuple[Optional[bytes], Optional[str]]:
        h = dict(req_headers)
        h["Range"] = f"bytes={start}-{end}"
        for attempt in range(3):
            try:
                r = sess.get(url, allow_redirects=True, timeout=timeout, headers=h)
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(1.5 * (2 ** attempt))
                    continue
                if r.status_code == 206:
                    return r.content, None
                if r.status_code == 200 and start == 0 and len(r.content) <= 25 * 1024 * 1024:
                    return r.content, None
                return None, f"HTTP {r.status_code}"
            except requests.RequestException as exc:
                if attempt < 2:
                    time.sleep(1.5 * (2 ** attempt))
                    continue
                return None, f"{type(exc).__name__}: {exc}"
        return None, "range_failed"

    bytes_dl = 0
    tail_start = max(0, total_size - min(total_size, 65536))
    tail_data, err = _fetch_range(tail_start, total_size - 1)
    if tail_data is None:
        return {
            "ok": False,
            "toc_ok": False,
            "toc": {},
            "bytes_downloaded": 0,
            "extracted": [],
            "error": err or "tail_range_fetch_failed",
        }
    bytes_dl += len(tail_data)

    eocd_idx = tail_data.rfind(b"PK\x05\x06")
    if eocd_idx == -1 or eocd_idx + 22 > len(tail_data):
        return {"ok": False, "toc_ok": False, "toc": {}, "bytes_downloaded": bytes_dl, "extracted": [], "error": "eocd_signature_missing"}

    _d1, _d2, _e1, cd_entries, cd_size, cd_offset, _cl = struct.unpack("<HHHHIIH", tail_data[eocd_idx + 4 : eocd_idx + 22])
    is_zip64 = False
    if cd_entries == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
        is_zip64 = True
        loc_idx = eocd_idx - 20
        if loc_idx < 0 or tail_data[loc_idx : loc_idx + 4] != b"PK\x06\x07":
            return {"ok": False, "toc_ok": False, "toc": {}, "bytes_downloaded": bytes_dl, "extracted": [], "error": "zip64_locator_missing"}
        z64_off = struct.unpack("<Q", tail_data[loc_idx + 8 : loc_idx + 16])[0]
        if z64_off >= tail_start and (z64_off - tail_start + 56) <= len(tail_data):
            z64_buf = tail_data[z64_off - tail_start : z64_off - tail_start + 56]
        else:
            z64_buf, zerr = _fetch_range(z64_off, z64_off + 55)
            if z64_buf:
                bytes_dl += len(z64_buf)
            else:
                return {"ok": False, "toc_ok": False, "toc": {}, "bytes_downloaded": bytes_dl, "extracted": [], "error": f"zip64_eocd_failed:{zerr}"}
        if len(z64_buf) < 56 or z64_buf[:4] != b"PK\x06\x06":
            return {"ok": False, "toc_ok": False, "toc": {}, "bytes_downloaded": bytes_dl, "extracted": [], "error": "invalid_zip64_eocd"}
        cd_entries, cd_size, cd_offset = struct.unpack("<QQQ", z64_buf[32:56])

    if cd_size > 25 * 1024 * 1024:
        return {"ok": False, "toc_ok": False, "toc": {}, "bytes_downloaded": bytes_dl, "extracted": [], "error": f"cd_too_large:{cd_size}"}

    if cd_offset >= tail_start and (cd_offset + cd_size) <= tail_start + len(tail_data):
        cd_bytes = tail_data[cd_offset - tail_start : cd_offset - tail_start + cd_size]
    else:
        cd_bytes, cerr = _fetch_range(cd_offset, cd_offset + cd_size - 1)
        if cd_bytes is None:
            return {"ok": False, "toc_ok": False, "toc": {}, "bytes_downloaded": bytes_dl, "extracted": [], "error": f"cd_fetch_failed:{cerr}"}
        bytes_dl += len(cd_bytes)

    entries_off = _parse_cd_with_offsets(cd_bytes)
    ext_counts: Dict[str, int] = {}
    total_uncomp = 0
    for e in entries_off:
        if not e["is_dir"]:
            total_uncomp += e["uncompressed_size"]
            ext = Path(e["filename"]).suffix.lower() or "(no_ext)"
            ext_counts[ext] = ext_counts.get(ext, 0) + 1
    toc = {
        "ok": True,
        "url": url,
        "total_zip_bytes": total_size,
        "is_zip64": is_zip64,
        "n_entries": len(entries_off),
        "total_uncompressed_bytes": total_uncomp,
        "extensions_summary": ext_counts,
    }
    picked, companions = _rank_zip_members(entries_off)
    to_extract = picked + companions

    extracted_items: List[Dict[str, Any]] = []
    budget_remaining = max(MAX_DATASET_TOTAL_BYTES, MAX_REMOTE_ZIP_FALLBACK_COMP + 20 * 1024 * 1024)

    for mem in to_extract:
        comp_sz = mem["compressed_size"]
        if comp_sz + 4096 > budget_remaining:
            continue
        target = _safe_rel_member_path(mem["filename"], dest_dir)
        if target is None:
            continue
        off = mem["local_header_offset"]
        lfh, lerr = _fetch_range(off, min(total_size - 1, off + 29))
        if lfh is None or len(lfh) < 30 or lfh[:4] != b"PK\x03\x04":
            continue
        bytes_dl += len(lfh)
        lfh_fn_len, lfh_ex_len = struct.unpack("<HH", lfh[26:30])
        data_start = off + 30 + lfh_fn_len + lfh_ex_len
        data_end = data_start + comp_sz - 1
        if data_end >= total_size:
            continue

        h = dict(req_headers)
        h["Range"] = f"bytes={data_start}-{data_end}"
        try:
            with sess.get(url, stream=True, allow_redirects=True, timeout=max(timeout, 120.0), headers=h) as r:
                if r.status_code != 206:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                method = mem["compress_method"]
                decomp = zlib.decompressobj(-15) if method == 8 else None
                written_uncomp = 0
                read_comp = 0
                sha = hashlib.sha256()
                aborted = False
                max_uncomp_allow = max(MAX_REMOTE_ZIP_MEMBER_UNCOMP, MAX_REMOTE_ZIP_FALLBACK_COMP)
                with target.open("wb") as out_f:
                    for chunk in r.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        read_comp += len(chunk)
                        if read_comp > comp_sz + 65536:
                            aborted = True
                            break
                        if decomp is not None:
                            out_chunk = decomp.decompress(chunk, max_uncomp_allow - written_uncomp + 1)
                        else:
                            out_chunk = chunk
                        if out_chunk:
                            written_uncomp += len(out_chunk)
                            if written_uncomp > max_uncomp_allow:
                                aborted = True
                                break
                            out_f.write(out_chunk)
                            sha.update(out_chunk)
                    if not aborted and decomp is not None:
                        tail_out = decomp.flush()
                        if tail_out:
                            written_uncomp += len(tail_out)
                            if written_uncomp > max_uncomp_allow:
                                aborted = True
                            else:
                                out_f.write(tail_out)
                                sha.update(tail_out)
                bytes_dl += read_comp
                budget_remaining -= read_comp
                if aborted or written_uncomp == 0:
                    try:
                        target.unlink()
                    except OSError:
                        pass
                    continue
                extracted_items.append(
                    {
                        "path": target,
                        "archive_member": mem["filename"],
                        "url": url,
                        "compressed_bytes": read_comp,
                        "uncompressed_bytes": written_uncomp,
                        "sha256": sha.hexdigest(),
                    }
                )
        except Exception:
            try:
                if target.exists():
                    target.unlink()
            except OSError:
                pass
            continue

    return {
        "ok": True,
        "toc_ok": True,
        "toc": toc,
        "bytes_downloaded": bytes_dl,
        "extracted": extracted_items,
        "error": None if extracted_items else "toc_ok_no_extractable_member_within_cap",
    }


# ---------------------------------------------------------------------------
# Safe RAR Inspection & Bounded Extraction (via local WinRAR UnRAR.exe)
# ---------------------------------------------------------------------------


def safe_extract_rar_subset(
    rar_path: Path,
    dest_dir: Path,
    *,
    max_members: int = 4,
) -> Dict[str, Any]:
    if not UNRAR_EXE.exists():
        return {"ok": False, "extracted_files": [], "error": "UnRAR.exe not available"}
    try:
        proc = subprocess.run(
            [str(UNRAR_EXE), "lb", "-p-", str(rar_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if proc.returncode != 0:
            return {"ok": False, "extracted_files": [], "error": f"UnRAR list failed rc={proc.returncode}"}
        members = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        # Validate ALL member paths first against traversal
        safe_members: List[str] = []
        for m in members:
            norm = m.replace("\\", "/")
            if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm) or ".." in norm.split("/"):
                raise ArchiveSecurityError(f"Unsafe RAR member path blocked: {m!r}")
            if not _is_macos_junk(m):
                safe_members.append(m)

        # Prioritize waveform members (+ companions)
        def _m_score(m: str) -> int:
            ext = _name_ext_lower(m)
            if ext in (".rec", ".edf", ".bdf", ".vhdr", ".set", ".hea", ".h5", ".hdf5", ".gdf"):
                return 100
            if ext in (".mat", ".wav", ".npy"):
                return 80
            if ext in (".eeg", ".vmrk", ".fdt", ".dat"):
                return 70
            if ext in (".csv", ".tsv", ".txt"):
                return 50
            return 0

        ranked = sorted([m for m in safe_members if _m_score(m) > 0], key=_m_score, reverse=True)
        picked: List[str] = []
        picked_set: Set[str] = set()
        for m in ranked:
            if len(picked) >= max_members:
                break
            if m in picked_set:
                continue
            picked.append(m)
            picked_set.add(m)
            ext = _name_ext_lower(m)
            stem = m[: -len(ext)] if ext else m
            if ext == ".vhdr":
                for suf in (".eeg", ".vmrk"):
                    cand = stem + suf
                    if cand in safe_members and cand not in picked_set:
                        picked.append(cand)
                        picked_set.add(cand)
            elif ext == ".set":
                cand = stem + ".fdt"
                if cand in safe_members and cand not in picked_set:
                    picked.append(cand)
                    picked_set.add(cand)
            elif ext == ".hea":
                cand = stem + ".dat"
                if cand in safe_members and cand not in picked_set:
                    picked.append(cand)
                    picked_set.add(cand)

        if not picked:
            return {"ok": False, "extracted_files": [], "error": f"No waveform members found in RAR ({len(safe_members)} entries)"}

        dest_dir.mkdir(parents=True, exist_ok=True)
        cmd = [str(UNRAR_EXE), "x", "-o+", "-p-", "-y", str(rar_path), *picked, str(dest_dir) + "\\"]
        ex_proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        extracted_files = [str(p) for p in dest_dir.rglob("*") if p.is_file()]
        return {
            "ok": ex_proc.returncode == 0 and len(extracted_files) > 0,
            "extracted_files": extracted_files,
            "n_rar_members_total": len(safe_members),
            "error": None if (ex_proc.returncode == 0 and extracted_files) else f"UnRAR extract rc={ex_proc.returncode}",
        }
    except ArchiveSecurityError:
        raise
    except Exception as exc:
        return {"ok": False, "extracted_files": [], "error": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Extended Decoders & Multimodal Same-Container Enrichment
# ---------------------------------------------------------------------------


def _decode_npy_npz(path: Path) -> Dict[str, Any]:
    res: Dict[str, Any] = {
        "ok": False,
        "format": "NPZ" if path.suffix.lower() == ".npz" else "NPY",
        "file_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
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
    try:
        obj = np.load(str(path), allow_pickle=False)
        arr = None
        arr_name = path.stem
        if isinstance(obj, np.lib.npyio.NpzFile):
            best = None
            for k in obj.files:
                a = obj[k]
                if isinstance(a, np.ndarray) and np.issubdtype(a.dtype, np.number) and a.size >= 16:
                    if best is None or a.size > best[1].size:
                        best = (k, a)
            if best:
                arr_name, arr = best
            obj.close()
        elif isinstance(obj, np.ndarray) and np.issubdtype(obj.dtype, np.number):
            arr = obj
        if arr is None or arr.size < 16:
            res["error"] = "No numeric waveform array (size>=16) in NPY/NPZ (or pickled object skipped)"
            return res
        if arr.ndim == 1:
            data_2d = arr[:200000].astype(np.float64).reshape(1, -1)
            n_ch, n_s = 1, int(arr.size)
        elif arr.ndim == 2:
            a2 = arr.T if (arr.shape[1] <= 256 and arr.shape[0] > arr.shape[1]) else arr
            n_ch, n_s = int(a2.shape[0]), int(a2.shape[1])
            data_2d = a2[:, : min(n_s, max(1000, 2000000 // max(1, n_ch)))].astype(np.float64)
        else:
            flat = arr.reshape(arr.shape[0], -1) if arr.shape[0] <= 256 else arr.reshape(-1, arr.shape[-1]).T
            n_ch, n_s = int(flat.shape[0]), int(flat.shape[1])
            data_2d = flat[:, : min(n_s, max(1000, 2000000 // max(1, n_ch)))].astype(np.float64)
        ch_names = [f"{arr_name}_ch{i+1}" for i in range(n_ch)]
        qc = compute_signal_qc(data_2d, ch_names)
        res["ok"] = True
        res["n_channels"] = n_ch
        res["channel_names"] = ch_names[:64]
        res["n_samples"] = n_s
        res["signal_qc"] = qc
        res["modalities_detected"] = sorted({classify_channel_modality(c) for c in ch_names})
        res["metadata"] = {"shape": list(arr.shape), "dtype": str(arr.dtype)}
        return res
    except ValueError as exc:
        if "Object arrays cannot be loaded when allow_pickle=False" in str(exc):
            res["warnings"].append("npy_contains_pickled_object_skipped_for_safety")
            res["error"] = "NPY contains Python object pickle (allow_pickle=False enforced)"
            return res
        res["error"] = f"NPY decode error: {exc}"
        return res
    except Exception as exc:
        res["error"] = f"NPY decode error: {type(exc).__name__}: {exc}"
        return res


def _decode_xlsx(path: Path) -> Dict[str, Any]:
    res: Dict[str, Any] = {
        "ok": False,
        "format": "XLSX",
        "file_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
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
    try:
        with pd.ExcelFile(str(path), engine="openpyxl") as xl:
            sheets = xl.sheet_names
            df = xl.parse(sheets[0], nrows=10000)
        cols = [str(c) for c in df.columns]
        miss = float(df.isna().sum().sum()) / float(max(1, df.size))
        res["ok"] = True
        res["n_channels"] = len(cols)
        res["channel_names"] = cols[:64]
        res["n_samples"] = len(df)
        res["metadata"] = {
            "tabular_qc": {
                "encoding": "xlsx_binary",
                "sheets": sheets[:10],
                "n_rows": len(df),
                "n_cols": len(cols),
                "column_names": cols[:64],
                "missingness_rate": round(miss, 6),
            }
        }
        return res
    except Exception as exc:
        res["error"] = f"XLSX decode error: {type(exc).__name__}: {exc}"
        return res


def _decode_numeric_text_signal(path: Path, fmt_label: str) -> Dict[str, Any]:
    """Decode numeric ASCII waveform files (.asc, .arff, .ts, or pure numeric .txt)."""
    res: Dict[str, Any] = {
        "ok": False,
        "format": fmt_label,
        "file_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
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
    try:
        rows: List[List[float]] = []
        n_total_lines = 0
        header_meta: Dict[str, Any] = {}
        in_data = fmt_label not in ("ARFF", "TS_SKTIME")
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for raw in f:
                s = raw.strip()
                if not s:
                    continue
                if fmt_label == "ARFF":
                    if not in_data:
                        if s.lower().startswith("@data"):
                            in_data = True
                        elif s.lower().startswith("@relation"):
                            header_meta["relation"] = s.split(None, 1)[-1]
                        continue
                elif fmt_label == "TS_SKTIME":
                    if not in_data:
                        if s.lower().startswith("@data"):
                            in_data = True
                        elif s.startswith("@"):
                            parts = s.split(None, 1)
                            if len(parts) == 2:
                                header_meta[parts[0][1:].lower()] = parts[1]
                        continue
                    # sktime .ts format: dim1_csv:dim2_csv:...:label
                    n_total_lines += 1
                    if len(rows) < 64:
                        dims = s.split(":")
                        series_vals: List[List[float]] = []
                        for d_str in dims[:-1]:
                            vals = []
                            for tok in d_str.split(",")[:5000]:
                                try:
                                    vals.append(float(tok))
                                except ValueError:
                                    vals.append(float("nan"))
                            if len(vals) >= 8:
                                series_vals.append(vals)
                        if series_vals and not rows:
                            min_l = min(len(v) for v in series_vals)
                            rows = [v[:min_l] for v in series_vals]
                    continue

                # Skip comment / header lines
                if s[0] in ("#", "%", "@"):
                    continue
                toks = re.split(r"[\s,;]+", s)
                vals_row: List[float] = []
                for tok in toks:
                    if not tok:
                        continue
                    try:
                        vals_row.append(float(tok))
                    except ValueError:
                        # Allow trailing class label in ARFF
                        if fmt_label == "ARFF" and vals_row:
                            break
                        vals_row = []
                        break
                if vals_row:
                    n_total_lines += 1
                    if len(rows) < 50000:
                        rows.append(vals_row)

        if fmt_label == "TS_SKTIME":
            if not rows:
                res["error"] = "No numeric series parsed from .ts file"
                return res
            data_2d = np.asarray(rows, dtype=np.float64)
            n_ch, n_s = data_2d.shape
            ch_names = [f"{path.stem}_dim{i+1}" for i in range(n_ch)]
            qc = compute_signal_qc(data_2d, ch_names)
            res["ok"] = True
            res["n_channels"] = n_ch
            res["channel_names"] = ch_names
            res["n_samples"] = n_s
            res["signal_qc"] = qc
            res["metadata"] = {"n_instances": n_total_lines, "header": header_meta}
            return res

        if not rows:
            return decode_tabular_or_text(path)

        # Normalize ragged rows if any
        col_counts = collections.Counter(len(r) for r in rows)
        mode_cols = col_counts.most_common(1)[0][0]
        clean_rows = [r for r in rows if len(r) == mode_cols]
        if len(clean_rows) < 8:
            return decode_tabular_or_text(path)

        arr = np.asarray(clean_rows, dtype=np.float64)
        # In ARFF (e.g. UCR EOGVerticalSignal), rows are instances and cols are time steps!
        if fmt_label == "ARFF" and arr.shape[1] >= 64 and arr.shape[0] <= 2000:
            data_2d = arr[: min(32, arr.shape[0]), :]
            n_ch, n_s = data_2d.shape
            ch_names = [f"instance_{i+1}" for i in range(n_ch)]
        else:
            data_2d = arr.T
            n_ch, n_s = data_2d.shape[0], n_total_lines
            ch_names = [f"{path.stem}_ch{i+1}" for i in range(n_ch)]

        qc = compute_signal_qc(data_2d, ch_names)
        res["ok"] = True
        res["n_channels"] = n_ch
        res["channel_names"] = ch_names[:64]
        res["n_samples"] = n_s
        res["signal_qc"] = qc
        res["modalities_detected"] = sorted({classify_channel_modality(c) for c in ch_names})
        res["metadata"] = {"n_numeric_rows": n_total_lines, "header": header_meta}
        return res
    except Exception as exc:
        res["error"] = f"{fmt_label} decode error: {type(exc).__name__}: {exc}"
        return res


def _decode_xml_ecg(path: Path) -> Dict[str, Any]:
    """Decode XML ECG waveform files (e.g. ZZU-VADB / HL7 aECG / GE MUSE XML)."""
    res: Dict[str, Any] = {
        "ok": False,
        "format": "XML_ECG",
        "file_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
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
    try:
        tree = ET.parse(str(path))
        root = tree.getroot()
        series_list: List[Tuple[str, np.ndarray]] = []
        fs_found: Optional[float] = None
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            txt = (elem.text or "").strip()
            if not txt:
                continue
            if fs_found is None and tag in ("samplebase", "samplingrate", "fs", "frequency", "rate"):
                try:
                    v = float(txt)
                    if 10 <= v <= 20000:
                        fs_found = v
                except ValueError:
                    pass
            if len(txt) > 80 and tag in ("digits", "waveform", "waveformdata", "data", "samples", "values", "signal", "lead"):
                toks = re.split(r"[\s,]+", txt)
                vals = []
                for t in toks[:10000]:
                    try:
                        vals.append(float(t))
                    except ValueError:
                        break
                if len(vals) >= 64:
                    lbl = elem.attrib.get("name") or elem.attrib.get("id") or f"ECG_{len(series_list)+1}"
                    series_list.append((str(lbl), np.asarray(vals, dtype=np.float64)))
        if series_list:
            min_l = min(len(v) for _, v in series_list)
            data_2d = np.vstack([v[:min_l] for _, v in series_list])
            ch_names = [n for n, _ in series_list]
            dur = (min_l / fs_found) if (fs_found and fs_found > 0) else None
            qc = compute_signal_qc(data_2d, ch_names, per_channel_fs=[fs_found] * len(ch_names), per_channel_duration=[dur] * len(ch_names))
            res["ok"] = True
            res["n_channels"] = len(ch_names)
            res["channel_names"] = ch_names[:64]
            res["sampling_rate_hz"] = fs_found
            res["n_samples"] = min_l
            res["duration_sec"] = round(dur, 4) if dur else None
            res["signal_qc"] = qc
            res["modalities_detected"] = ["ECG"]
            return res
        # Valid XML but base64 or non-space-delimited waveform
        res["ok"] = True
        res["warnings"].append("xml_parsed_no_plain_numeric_digits_tag")
        res["metadata"] = {"root_tag": root.tag.split("}")[-1], "n_elements": sum(1 for _ in root.iter())}
        return res
    except Exception as exc:
        res["error"] = f"XML parse error: {type(exc).__name__}: {exc}"
        return res


def _decode_compound_or_multimodal_h5(path: Path, base_res: Dict[str, Any]) -> Dict[str, Any]:
    """Handle compound-dtype HDF5 (e.g. Meta emg2pose) AND multimodal multi-dataset HDF5 (e.g. DOD-H/DOD-O)."""
    if not h5py.is_hdf5(str(path)):
        return base_res
    try:
        with h5py.File(str(path), "r") as hf:
            # 1. If base_res failed, look for compound-dtype datasets (like Meta emg2pose 'emg2pose/timeseries')
            if not base_res.get("ok"):
                comp_ds: Optional[Tuple[str, h5py.Dataset]] = None

                def _find_comp(name: str, obj: Any) -> None:
                    nonlocal comp_ds
                    if isinstance(obj, h5py.Dataset) and obj.dtype.names:
                        if comp_ds is None or obj.size > comp_ds[1].size:
                            comp_ds = (name, obj)

                hf.visititems(_find_comp)
                if comp_ds is not None:
                    cname, cds = comp_ds
                    n_total = int(cds.shape[0])
                    n_take = min(n_total, 40000)
                    sl = cds[:n_take]
                    fs_est: Optional[float] = None
                    for k, v in list(hf.attrs.items()) + list(cds.attrs.items()) + list(cds.parent.attrs.items()):
                        if str(k).lower() in ("fs", "srate", "sample_rate", "sampling_rate", "sampling_frequency"):
                            try:
                                fv = float(np.asarray(v).flat[0])
                                if fv > 0:
                                    fs_est = fv
                                    break
                            except Exception:
                                pass
                    if fs_est is None and "time" in (cds.dtype.names or ()):
                        tv = np.asarray(sl["time"], dtype=np.float64)
                        diffs = np.diff(tv[np.isfinite(tv)])
                        diffs = diffs[diffs > 0]
                        if diffs.size > 0:
                            fs_est = 1.0 / float(np.median(diffs))
                    ch_rows: List[np.ndarray] = []
                    ch_names: List[str] = []
                    for fn in cds.dtype.names or ():
                        if fn.lower() in ("time", "timestamp", "timestamps", "t"):
                            continue
                        field_arr = np.asarray(sl[fn])
                        if not np.issubdtype(field_arr.dtype, np.number):
                            continue
                        if field_arr.ndim == 1:
                            ch_rows.append(field_arr.astype(np.float64))
                            ch_names.append(fn)
                        elif field_arr.ndim == 2:
                            for ci in range(min(field_arr.shape[1], 32)):
                                ch_rows.append(field_arr[:, ci].astype(np.float64))
                                ch_names.append(f"{fn}_ch{ci+1}")
                    if ch_rows:
                        data_2d = np.vstack(ch_rows)
                        dur = (n_total / fs_est) if (fs_est and fs_est > 0) else None
                        qc = compute_signal_qc(
                            data_2d,
                            ch_names,
                            per_channel_fs=[fs_est] * len(ch_names),
                            per_channel_duration=[dur] * len(ch_names),
                        )
                        out = dict(base_res)
                        out["ok"] = True
                        out["error"] = None
                        out["format"] = "HDF5_COMPOUND"
                        out["n_channels"] = len(ch_names)
                        out["channel_names"] = ch_names[:64]
                        out["sampling_rate_hz"] = round(fs_est, 4) if fs_est else None
                        out["n_samples"] = n_total
                        out["duration_sec"] = round(dur, 4) if dur else None
                        out["signal_qc"] = qc
                        out["modalities_detected"] = sorted({classify_channel_modality(c) for c in ch_names})
                        out["metadata"] = {
                            "selected_dataset": cname,
                            "compound_fields": list(cds.dtype.names or ()),
                            "shape": list(cds.shape),
                        }
                        return out

            # 2. If base_res succeeded, check if this SINGLE HDF5 container has MULTIPLE distinct physiological modality datasets (e.g. DOD-H/DOD-O signals/eeg/*, signals/eog/*, signals/emg/*, signals/ecg/*)
            if base_res.get("ok"):
                existing_phys = {m for m in (base_res.get("modalities_detected") or []) if m in PHYSIOLOGICAL_MODALITIES}
                if len(existing_phys) >= 2:
                    return base_res

                streams_by_mod: Dict[str, List[Tuple[str, h5py.Dataset, Optional[float]]]] = {}

                def _collect_streams(name: str, obj: Any) -> None:
                    if not isinstance(obj, h5py.Dataset):
                        return
                    if not np.issubdtype(obj.dtype, np.number) or obj.size < 64:
                        return
                    # Infer modality from dataset path components (e.g. signals/eeg/C3_M2, signals/eog/EOG1, signals/emg/EMG)
                    parts = [pt for pt in name.split("/") if pt]
                    mod = "OTHER"
                    for pt in reversed(parts):
                        m = classify_channel_modality(pt)
                        if m in PHYSIOLOGICAL_MODALITIES:
                            mod = m
                            break
                    if mod == "OTHER":
                        return
                    # Extract fs strictly from dataset/parent/root attrs
                    fs_val: Optional[float] = None
                    for node in (obj, obj.parent, obj.parent.parent if obj.parent else None, hf):
                        if node is None:
                            continue
                        for k, v in node.attrs.items():
                            if str(k).lower() in ("fs", "srate", "sample_rate", "sampling_rate", "sampling_frequency", "frequency"):
                                try:
                                    fv = float(np.asarray(v).flat[0])
                                    if fv > 0:
                                        fs_val = fv
                                        break
                                except Exception:
                                    pass
                        if fs_val is not None:
                            break
                    streams_by_mod.setdefault(mod, []).append((name, obj, fs_val))

                hf.visititems(_collect_streams)
                if len(streams_by_mod) >= 2:
                    # Sample up to 2 channels per modality from this SAME HDF5 container
                    ch_names_all: List[str] = []
                    ch_fs_all: List[Optional[float]] = []
                    ch_dur_all: List[Optional[float]] = []
                    per_ch_qc: List[Dict[str, Any]] = []
                    active_mods: Set[str] = set()
                    for mod, slist in sorted(streams_by_mod.items()):
                        for sname, sds, sfs in slist[:2]:
                            if sds.ndim == 1:
                                n_s = int(sds.shape[0])
                                take = min(n_s, 100000)
                                arr1 = np.asarray(sds[:take], dtype=np.float64).reshape(1, -1)
                            elif sds.ndim == 2:
                                n_s = max(sds.shape)
                                if sds.shape[0] <= sds.shape[1]:
                                    arr1 = np.asarray(sds[0, : min(sds.shape[1], 100000)], dtype=np.float64).reshape(1, -1)
                                else:
                                    arr1 = np.asarray(sds[: min(sds.shape[0], 100000), 0], dtype=np.float64).reshape(1, -1)
                            else:
                                continue
                            dur = (n_s / sfs) if (sfs and sfs > 0) else None
                            cname = f"{mod}:{sname.split('/')[-1]}"
                            sub_qc = compute_signal_qc(
                                arr1,
                                [cname],
                                per_channel_fs=[sfs],
                                per_channel_duration=[dur],
                            )
                            if sub_qc.get("per_channel"):
                                pc = dict(sub_qc["per_channel"][0])
                                pc["modality"] = mod
                                per_ch_qc.append(pc)
                                if pc.get("active"):
                                    active_mods.add(mod)
                            ch_names_all.append(cname)
                            ch_fs_all.append(sfs)
                            ch_dur_all.append(dur)
                    if len(active_mods) >= 2 and per_ch_qc:
                        out = dict(base_res)
                        qc_copy = dict(out.get("signal_qc") or {})
                        qc_copy["per_channel"] = per_ch_qc
                        qc_copy["non_trivial_channels_count"] = sum(1 for c in per_ch_qc if c.get("active"))
                        out["signal_qc"] = qc_copy
                        out["channel_names"] = ch_names_all[:64]
                        out["n_channels"] = len(ch_names_all)
                        out["modalities_detected"] = sorted(active_mods)
                        durs_valid = [d for d in ch_dur_all if d is not None and d > 0]
                        if durs_valid:
                            out["duration_sec"] = round(float(np.median(durs_valid)), 4)
                        return out
    except Exception:
        pass
    return base_res


def _enrich_multimodal_mat(path: Path, base_res: Dict[str, Any]) -> Dict[str, Any]:
    """For multimodal .mat v5 containers (e.g. CapnoBase, WildPPG, Ninapro, Cho2017, WAY-EEG-GAL),
    inspect distinct physiological modality arrays INSIDE THE SAME .mat file so L4 sync is tested accurately."""
    if not base_res.get("ok") or base_res.get("format") != "MAT_V5":
        return base_res
    existing_phys = {m for m in (base_res.get("modalities_detected") or []) if m in PHYSIOLOGICAL_MODALITIES}
    if len(existing_phys) >= 2:
        return base_res
    try:
        mat = scipy.io.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except Exception:
        return base_res

    streams_by_mod: Dict[str, List[Tuple[str, np.ndarray, Optional[float]]]] = {}
    fs_map: Dict[str, float] = {}
    global_fs: Optional[float] = base_res.get("sampling_rate_hz")

    def _walk(obj: Any, prefix: str, depth: int, local_fs: Optional[float]) -> None:
        nonlocal global_fs
        if depth > 4:
            return
        if isinstance(obj, dict):
            items = [(k, v) for k, v in obj.items() if not str(k).startswith("__")]
        elif hasattr(obj, "_fieldnames"):
            items = [(fn, getattr(obj, fn, None)) for fn in obj._fieldnames]
        else:
            return
        cur_fs = local_fs
        # First pass: find sampling rate attributes at this struct level
        for k, v in items:
            kl = str(k).lower()
            if kl in ("fs", "srate", "sfreq", "samplingrate", "sampling_rate", "samplerate", "emgfreq"):
                if isinstance(v, (int, float, np.number)) and float(v) > 0:
                    cur_fs = float(v)
                    if global_fs is None:
                        global_fs = cur_fs
                elif isinstance(v, np.ndarray) and v.size == 1 and np.issubdtype(v.dtype, np.number):
                    fv = float(v.flat[0])
                    if fv > 0:
                        cur_fs = fv
                        if global_fs is None:
                            global_fs = fv
                elif hasattr(v, "_fieldnames"):
                    # CapnoBase: param.samplingrate.pleth / co2 / ecg
                    for subk in v._fieldnames:
                        subv = getattr(v, subk, None)
                        try:
                            fv = float(np.asarray(subv).flat[0])
                            if fv > 0:
                                fs_map[subk.lower()] = fv
                        except Exception:
                            pass
        # Second pass: collect numeric modality arrays
        for k, v in items:
            full_k = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, np.ndarray) and np.issubdtype(v.dtype, np.number) and v.ndim in (1, 2) and v.size >= 64:
                parts = re.split(r"[.\[\]]+", full_k)
                mod = "OTHER"
                matched_tok = ""
                for pt in reversed(parts):
                    if not pt:
                        continue
                    m = classify_channel_modality(pt)
                    if m in PHYSIOLOGICAL_MODALITIES:
                        mod = m
                        matched_tok = pt.lower()
                        break
                    if pt.lower() in ("co2", "capno", "capnogram"):
                        mod = "RESP"
                        matched_tok = pt.lower()
                        break
                if mod != "OTHER":
                    eff_fs = cur_fs or fs_map.get(matched_tok) or global_fs
                    streams_by_mod.setdefault(mod, []).append((full_k, v, eff_fs))
            elif hasattr(v, "_fieldnames") or isinstance(v, dict):
                _walk(v, full_k, depth + 1, cur_fs)

    _walk(mat, "", 0, global_fs)
    if len(streams_by_mod) < 2:
        return base_res

    per_ch_qc: List[Dict[str, Any]] = []
    ch_names_all: List[str] = []
    durs_all: List[float] = []
    active_mods: Set[str] = set()
    for mod, slist in sorted(streams_by_mod.items()):
        # Pick largest array for this modality
        slist.sort(key=lambda x: x[1].size, reverse=True)
        fname, arr, sfs = slist[0]
        if arr.ndim == 1:
            n_s = int(arr.size)
            data_1 = arr[: min(n_s, 100000)].astype(np.float64).reshape(1, -1)
        else:
            a2 = arr.T if (arr.shape[1] <= 256 and arr.shape[0] > arr.shape[1]) else arr
            n_s = int(a2.shape[1])
            data_1 = a2[: min(2, a2.shape[0]), : min(n_s, 100000)].astype(np.float64)
        dur = (n_s / sfs) if (sfs and sfs > 0) else None
        names = [f"{mod}:{fname}_ch{i+1}" for i in range(data_1.shape[0])]
        sub_qc = compute_signal_qc(
            data_1,
            names,
            per_channel_fs=[sfs] * len(names),
            per_channel_duration=[dur] * len(names),
        )
        for pc in sub_qc.get("per_channel") or []:
            pc2 = dict(pc)
            pc2["modality"] = mod
            per_ch_qc.append(pc2)
            if pc2.get("active"):
                active_mods.add(mod)
        ch_names_all.extend(names)
        if dur is not None and dur > 0:
            durs_all.append(dur)

    if len(active_mods) >= 2 and per_ch_qc:
        out = dict(base_res)
        qc_copy = dict(out.get("signal_qc") or {})
        qc_copy["per_channel"] = per_ch_qc
        qc_copy["non_trivial_channels_count"] = sum(1 for c in per_ch_qc if c.get("active"))
        out["signal_qc"] = qc_copy
        out["channel_names"] = ch_names_all[:64]
        out["n_channels"] = len(ch_names_all)
        out["modalities_detected"] = sorted(active_mods)
        if durs_all:
            out["duration_sec"] = round(float(np.median(durs_all)), 4)
        return out
    return base_res


def _enrich_waveform_csv_time(path: Path, base_res: Dict[str, Any]) -> Dict[str, Any]:
    """Handle waveform CSVs whose time column is e.g. 'daqtime' (CASE dataset in ms)."""
    if not base_res.get("ok") or base_res.get("format") not in ("TABULAR_CSV", "TABULAR_TSV"):
        return base_res
    if base_res.get("signal_qc") is not None and base_res.get("duration_sec"):
        return base_res
    cols = base_res.get("channel_names") or []
    time_cands = [c for c in cols if "time" in c.lower() and not c.lower().startswith("start")]
    phys_cols = [c for c in cols if classify_channel_modality(c) in PHYSIOLOGICAL_MODALITIES]
    if not phys_cols or not time_cands:
        return base_res
    try:
        sep = "\t" if base_res.get("format") == "TABULAR_TSV" else ","
        df = pd.read_csv(str(path), sep=sep, nrows=50000, low_memory=False)
        tcol = time_cands[0]
        tv = pd.to_numeric(df[tcol], errors="coerce").to_numpy(dtype=np.float64)
        diffs = np.diff(tv[np.isfinite(tv)])
        diffs = diffs[diffs > 0]
        if diffs.size == 0:
            return base_res
        dt = float(np.median(diffs))
        # Detect milliseconds (e.g. CASE daqtime steps by 1.0 ms -> fs=1000 Hz)
        if "daqtime" in tcol.lower() or (0.5 <= dt <= 20.0 and tv[-1] > 10000):
            fs_est = 1000.0 / dt
        else:
            fs_est = 1.0 / dt
        if not (0.1 <= fs_est <= 100000.0):
            return base_res
        n_total = int(base_res.get("n_samples") or len(df))
        dur = n_total / fs_est
        sig_cols_num = [c for c in phys_cols if pd.api.types.is_numeric_dtype(df[c])]
        if not sig_cols_num:
            return base_res
        arr_2d = np.vstack([df[c].to_numpy(dtype=np.float64) for c in sig_cols_num])
        qc = compute_signal_qc(
            arr_2d,
            sig_cols_num,
            per_channel_fs=[fs_est] * len(sig_cols_num),
            per_channel_duration=[dur] * len(sig_cols_num),
        )
        out = dict(base_res)
        out["signal_qc"] = qc
        out["sampling_rate_hz"] = round(fs_est, 4)
        out["duration_sec"] = round(dur, 4)
        out["modalities_detected"] = sorted({classify_channel_modality(c) for c in sig_cols_num})
        return out
    except Exception:
        return base_res


def _decode_gzipped_json_waveform(path: Path) -> Dict[str, Any]:
    """Decode gzip-compressed JSON files with .json extension (e.g. openhdemg HD-sEMG files!)."""
    res: Dict[str, Any] = {
        "ok": False,
        "format": "JSON_GZIP",
        "file_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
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
    try:
        with gzip.open(str(path), "rb") as gz:
            raw_bytes = gz.read(120 * 1024 * 1024)
        obj = json.loads(raw_bytes.decode("utf-8", errors="replace"))
        if isinstance(obj, dict):
            keys = list(obj.keys())
            fs_val = None
            for fk in ("FSAMP", "fsamp", "fs", "sampling_rate", "srate"):
                if fk in obj:
                    try:
                        fv = float(obj[fk])
                        if fv > 0:
                            fs_val = fv
                            break
                    except Exception:
                        pass
            # openhdemg stores RAW_SIGNAL as JSON-encoded pandas DataFrame string or nested dict/list!
            arr_2d = None
            ch_names: List[str] = []
            for sk in ("RAW_SIGNAL", "raw_signal", "REF_SIGNAL", "emg", "signal", "data"):
                val = obj.get(sk)
                if isinstance(val, str) and len(val) > 20 and val.lstrip().startswith(("{", "[")):
                    try:
                        df = pd.read_json(io.StringIO(val))
                        num_df = df.select_dtypes(include=[np.number])
                        if num_df.shape[0] >= 16 and num_df.shape[1] >= 1:
                            arr_2d = num_df.iloc[:40000, :64].to_numpy(dtype=np.float64).T
                            ch_names = [f"EMG_{c}" for c in num_df.columns[:64]]
                            n_total_s = int(num_df.shape[0])
                            break
                    except Exception:
                        pass
                elif isinstance(val, list) and len(val) >= 16:
                    try:
                        a = np.asarray(val, dtype=np.float64)
                        if a.ndim == 2:
                            a2 = a.T if a.shape[0] > a.shape[1] else a
                            arr_2d = a2[:64, :40000]
                            ch_names = [f"EMG_ch{i+1}" for i in range(arr_2d.shape[0])]
                            n_total_s = int(a2.shape[1])
                            break
                    except Exception:
                        pass
            res["ok"] = True
            res["sampling_rate_hz"] = fs_val
            if arr_2d is not None:
                dur = (n_total_s / fs_val) if (fs_val and fs_val > 0) else None
                qc = compute_signal_qc(arr_2d, ch_names, per_channel_fs=[fs_val] * len(ch_names), per_channel_duration=[dur] * len(ch_names))
                res["n_channels"] = len(ch_names)
                res["channel_names"] = ch_names[:32]
                res["n_samples"] = n_total_s
                res["duration_sec"] = round(dur, 4) if dur else None
                res["signal_qc"] = qc
                res["modalities_detected"] = ["EMG"]
            else:
                res["n_channels"] = len(keys)
                res["channel_names"] = [str(k) for k in keys[:32]]
                res["n_samples"] = 1
            res["metadata"] = {"json_keys": [str(k) for k in keys[:30]], "decompressed_bytes": len(raw_bytes)}
            return res
        res["ok"] = True
        res["metadata"] = {"decompressed_bytes": len(raw_bytes)}
        return res
    except Exception as exc:
        res["error"] = f"Gzipped JSON decode failure: {type(exc).__name__}: {exc}"
        return res


def _decode_gdf_v2(path: Path) -> Dict[str, Any]:
    """Pure-Python GDF v2.x binary header & sample decoder (handles OpenViBE/Dreyer2023 GDF 2.20)."""
    res: Dict[str, Any] = {
        "ok": False,
        "format": "GDF_V2",
        "file_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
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
    _GDF_TYPE_MAP = {
        1: (np.int8, 1),
        2: (np.uint8, 1),
        3: (np.int16, 2),
        4: (np.uint16, 2),
        5: (np.int32, 4),
        6: (np.uint32, 4),
        7: (np.int64, 8),
        8: (np.uint64, 8),
        16: (np.float32, 4),
        17: (np.float64, 8),
    }
    try:
        with path.open("rb") as f:
            h1 = f.read(256)
            if len(h1) < 256 or not h1.startswith(b"GDF "):
                res["error"] = "Not a GDF file"
                return res
            ver = h1[:8].decode("latin-1", errors="replace").strip()
            hdr_blocks = struct.unpack("<H", h1[184:186])[0]
            hdr_bytes = hdr_blocks * 256
            num_records = struct.unpack("<q", h1[236:244])[0]
            dur_num, dur_den = struct.unpack("<II", h1[244:252])
            rec_dur = (dur_num / dur_den) if dur_den > 0 else 1.0
            ns = struct.unpack("<H", h1[252:254])[0]
            if ns <= 0 or ns > 4096:
                res["error"] = f"Invalid GDF v2 channel count: {ns}"
                return res
            h2 = f.read(ns * 256)
            if len(h2) < ns * 256:
                res["error"] = "Truncated GDF v2 variable header"
                return res
            labels = [h2[i * 16 : (i + 1) * 16].decode("latin-1", errors="replace").strip("\x00 ") for i in range(ns)]
            pmin_off = ns * 104
            pmax_off = pmin_off + ns * 8
            dmin_off = pmax_off + ns * 8
            dmax_off = dmin_off + ns * 8
            spr_off = ns * 216
            typ_off = ns * 220
            pmins = struct.unpack(f"<{ns}d", h2[pmin_off : pmin_off + ns * 8])
            pmaxs = struct.unpack(f"<{ns}d", h2[pmax_off : pmax_off + ns * 8])
            dmins = struct.unpack(f"<{ns}d", h2[dmin_off : dmin_off + ns * 8])
            dmaxs = struct.unpack(f"<{ns}d", h2[dmax_off : dmax_off + ns * 8])
            sprs = struct.unpack(f"<{ns}I", h2[spr_off : spr_off + ns * 4])
            typs = struct.unpack(f"<{ns}I", h2[typ_off : typ_off + ns * 4])

            rec_bytes = 0
            for i in range(ns):
                dt_info = _GDF_TYPE_MAP.get(typs[i])
                if dt_info is None:
                    res["error"] = f"Unsupported GDF v2 channel dtype code {typs[i]}"
                    return res
                rec_bytes += sprs[i] * dt_info[1]
            if rec_bytes <= 0:
                res["error"] = "Zero-byte GDF v2 record size"
                return res
            data_bytes_avail = max(0, res["file_bytes"] - hdr_bytes)
            if num_records <= 0:
                num_records = data_bytes_avail // rec_bytes
            else:
                num_records = min(num_records, data_bytes_avail // rec_bytes)
            if num_records <= 0:
                res["error"] = "GDF v2 file contains 0 complete data records"
                return res

            n_take = min(num_records, max(1, min(30, (20 * 1024 * 1024) // rec_bytes)))
            f.seek(hdr_bytes)
            raw = f.read(n_take * rec_bytes)
            actual_recs = len(raw) // rec_bytes
            if actual_recs <= 0:
                res["error"] = "Unable to read GDF v2 data records"
                return res

            # Decode channels with uniform max spr (or resample/decode each channel independently)
            max_spr = max(sprs)
            per_ch_qc: List[Dict[str, Any]] = []
            ch_fs: List[Optional[float]] = []
            ch_dur: List[Optional[float]] = []
            data_rows: List[np.ndarray] = []
            same_spr = all(s == max_spr for s in sprs)
            for ci in range(ns):
                dt_cls, bsz = _GDF_TYPE_MAP[typs[ci]]
                s_per_r = sprs[ci]
                ch_off = sum(sprs[j] * _GDF_TYPE_MAP[typs[j]][1] for j in range(ci))
                ch_segs = []
                for r_idx in range(actual_recs):
                    st = r_idx * rec_bytes + ch_off
                    seg = np.frombuffer(raw[st : st + s_per_r * bsz], dtype=dt_cls).astype(np.float64)
                    ch_segs.append(seg)
                vec = np.concatenate(ch_segs) if ch_segs else np.zeros(1, dtype=np.float64)
                if typs[ci] not in (16, 17) and dmaxs[ci] != dmins[ci]:
                    scale = (pmaxs[ci] - pmins[ci]) / (dmaxs[ci] - dmins[ci])
                    vec = (vec - dmins[ci]) * scale + pmins[ci]
                fs_c = (s_per_r / rec_dur) if rec_dur > 0 else None
                dur_c = num_records * rec_dur if rec_dur > 0 else None
                ch_fs.append(fs_c)
                ch_dur.append(dur_c)
                if same_spr:
                    data_rows.append(vec)
                else:
                    sub_qc = compute_signal_qc(vec.reshape(1, -1), [labels[ci]], per_channel_fs=[fs_c], per_channel_duration=[dur_c])
                    if sub_qc.get("per_channel"):
                        per_ch_qc.append(sub_qc["per_channel"][0])

            if same_spr and data_rows:
                qc = compute_signal_qc(np.vstack(data_rows), labels, per_channel_fs=ch_fs, per_channel_duration=ch_dur)
            else:
                qc = {
                    "qc_status": "clean" if any(c.get("active") for c in per_ch_qc) else "unusable_empty_or_corrupt",
                    "per_channel": per_ch_qc,
                    "non_trivial_channels_count": sum(1 for c in per_ch_qc if c.get("active")),
                    "nan_inf_frac": max((c.get("nan_inf_frac", 0.0) for c in per_ch_qc), default=0.0),
                    "clipped_frac": max((c.get("clipped_frac", 0.0) for c in per_ch_qc), default=0.0),
                    "flatline_channels": [c["name"] for c in per_ch_qc if c.get("is_flatline")],
                    "all_zero_channels": [c["name"] for c in per_ch_qc if c.get("is_all_zero")],
                    "int24_min_sentinel_detected": False,
                }
            res["ok"] = True
            res["n_channels"] = ns
            res["channel_names"] = labels[:64]
            res["sampling_rate_hz"] = round(float(max_spr / rec_dur), 4) if rec_dur > 0 else None
            res["n_samples"] = int(num_records * max_spr)
            res["duration_sec"] = round(float(num_records * rec_dur), 4) if rec_dur > 0 else None
            res["signal_qc"] = qc
            res["modalities_detected"] = sorted({classify_channel_modality(lb) for lb in labels})
            res["metadata"] = {"gdf_version": ver, "num_records": int(num_records), "record_duration_sec": rec_dur}
            return res
    except Exception as exc:
        res["error"] = f"GDF v2 decode failure: {type(exc).__name__}: {exc}"
        return res


def _decode_mat_deep_fallback(path: Path, base_res: Dict[str, Any]) -> Dict[str, Any]:
    """Deep MATLAB v5 walker handling large cell arrays (>32 elements, e.g. Stieger2021 BCI.data) & deep sensor structs (WildPPG)."""
    if h5py.is_hdf5(str(path)):
        return base_res
    try:
        mat = scipy.io.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    except Exception:
        return base_res

    arrays: List[Tuple[str, np.ndarray, Optional[float]]] = []
    fs_found: Optional[float] = None
    ch_names_found: List[str] = []

    def _walk(obj: Any, prefix: str, depth: int, local_fs: Optional[float]) -> None:
        nonlocal fs_found, ch_names_found
        if depth > 6 or len(arrays) >= 40:
            return
        cur_fs = local_fs
        if isinstance(obj, dict):
            items = [(k, v) for k, v in obj.items() if not str(k).startswith("__")]
        elif hasattr(obj, "_fieldnames"):
            items = [(fn, getattr(obj, fn, None)) for fn in obj._fieldnames]
        else:
            return
        for k, v in items:
            kl = str(k).lower()
            if kl in ("fs", "srate", "sfreq", "samplingrate", "sampling_rate", "samplerate"):
                try:
                    fv = float(np.asarray(v).flat[0])
                    if fv > 0:
                        cur_fs = fv
                        if fs_found is None:
                            fs_found = fv
                except Exception:
                    pass
            elif not ch_names_found and kl in ("chaninfo", "label", "labels", "clab", "ch_names", "channels"):
                if isinstance(v, np.ndarray) and v.dtype.kind in ("U", "S", "O") and v.size <= 256:
                    vals = [str(x).strip() for x in v.flat if isinstance(x, (str, bytes)) and str(x).strip()]
                    if vals:
                        ch_names_found = vals
        for k, v in items:
            full_k = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, np.ndarray) and np.issubdtype(v.dtype, np.number) and v.size >= 16:
                arrays.append((full_k, v, cur_fs))
            elif isinstance(v, np.ndarray) and v.dtype == object:
                # Walk up to first 6 elements even when cell array has 450 trials!
                for idx, elem in enumerate(v.flat):
                    if idx >= 6:
                        break
                    if isinstance(elem, np.ndarray) and np.issubdtype(elem.dtype, np.number) and elem.size >= 16:
                        arrays.append((f"{full_k}[{idx}]", elem, cur_fs))
                    elif hasattr(elem, "_fieldnames") or isinstance(elem, dict) or (isinstance(elem, np.ndarray) and elem.dtype == object):
                        _walk(elem, f"{full_k}[{idx}]", depth + 1, cur_fs)
            elif hasattr(v, "_fieldnames") or isinstance(v, dict):
                _walk(v, full_k, depth + 1, cur_fs)

    _walk(mat, "", 0, None)
    if not arrays:
        return base_res

    arrays.sort(key=lambda t: (1 if t[1].ndim == 2 else 0, int(t[1].size)), reverse=True)
    chosen_name, arr, arr_fs = arrays[0]
    eff_fs = arr_fs or fs_found
    if arr.ndim == 1:
        n_ch, n_s = 1, int(arr.size)
        data_2d = arr[:100000].astype(np.float64).reshape(1, -1)
    elif arr.ndim == 2:
        a2 = arr.T if (arr.shape[1] <= 256 and arr.shape[0] > arr.shape[1]) else arr
        n_ch, n_s = int(a2.shape[0]), int(a2.shape[1])
        data_2d = a2[:, : min(n_s, 100000)].astype(np.float64)
    else:
        flat = arr.reshape(arr.shape[0], -1) if arr.shape[0] <= 256 else arr.reshape(-1, arr.shape[-1]).T
        n_ch, n_s = int(flat.shape[0]), int(flat.shape[1])
        data_2d = flat[:, : min(n_s, 100000)].astype(np.float64)

    ch_names = ch_names_found if len(ch_names_found) == n_ch else [f"{chosen_name.split('.')[-1]}_ch{i+1}" for i in range(n_ch)]
    dur = (n_s / eff_fs) if (eff_fs and eff_fs > 0) else None
    qc = compute_signal_qc(data_2d, ch_names, per_channel_fs=[eff_fs] * n_ch, per_channel_duration=[dur] * n_ch)
    out = dict(base_res)
    out["ok"] = True
    out["error"] = None
    out["format"] = "MAT_V5"
    out["n_channels"] = n_ch
    out["channel_names"] = ch_names[:64]
    out["sampling_rate_hz"] = round(eff_fs, 4) if eff_fs else None
    out["n_samples"] = n_s
    out["duration_sec"] = round(dur, 4) if dur else None
    out["signal_qc"] = qc
    out["modalities_detected"] = sorted({classify_channel_modality(c) for c in ch_names})
    out["metadata"] = {"selected_var": chosen_name, "selected_shape": list(arr.shape), "n_arrays_found": len(arrays)}
    return out


def _stream_extract_zip_prefix(
    url: str,
    dest_dir: Path,
    *,
    sess: requests.Session,
    max_download_bytes: int = 80 * 1024 * 1024,
    max_members: int = 3,
    timeout: float = 90.0,
    headers: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Stream-extract initial members directly from a chunked remote ZIP (no Content-Length / no Accept-Ranges, e.g. UCI PPG-DaLiA!)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted: List[Dict[str, Any]] = []
    bytes_read = 0
    try:
        with sess.get(url, stream=True, allow_redirects=True, timeout=timeout, headers=headers or {}) as r:
            if r.status_code != 200:
                return {"ok": False, "bytes_downloaded": 0, "extracted": [], "error": f"HTTP {r.status_code}"}
            buf = bytearray()
            it = r.iter_content(chunk_size=65536)

            def _ensure(n: int) -> bool:
                nonlocal bytes_read
                while len(buf) < n and bytes_read < max_download_bytes:
                    try:
                        chunk = next(it)
                    except StopIteration:
                        return len(buf) >= n
                    if chunk:
                        buf.extend(chunk)
                        bytes_read += len(chunk)
                return len(buf) >= n

            while len(extracted) < max_members and bytes_read < max_download_bytes:
                if not _ensure(30):
                    break
                if buf[:4] != b"PK\x03\x04":
                    break
                _ver, flags, method, _mt, _md, _crc, comp_sz, uncomp_sz, fn_len, ex_len = struct.unpack("<HHHHHIIIHH", buf[4:30])
                if not _ensure(30 + fn_len + ex_len):
                    break
                fname = bytes(buf[30 : 30 + fn_len]).decode("utf-8" if (flags & 0x800) else "cp437", errors="replace")
                del buf[: 30 + fn_len + ex_len]
                is_dir = fname.endswith("/")
                has_dd = bool(flags & 0x08)
                target = None if (is_dir or _is_macos_junk(fname)) else _safe_rel_member_path(fname, dest_dir)
                keep = (
                    target is not None
                    and method in (0, 8)
                    and not (flags & 0x01)
                    and (_is_waveform_filename(fname) or _name_ext_lower(fname) in (".csv", ".tsv", ".txt", ".json", ".pkl"))
                )
                if method == 0 and not has_dd:
                    # If this is an uncompressed (STORED) wrapper .zip (e.g. UCI PPG-DaLiA's 2.86 GB data.zip inside ppg+dalia.zip!),
                    # step straight into the inner ZIP's local headers at byte 0 of its payload!
                    if fname.lower().endswith(".zip") and comp_sz > 60 * 1024 * 1024 and _ensure(4) and buf[:4] == b"PK\x03\x04":
                        continue
                    # Stored
                    rem = comp_sz
                    written = 0
                    sha = hashlib.sha256()
                    out_f = None
                    if keep and target is not None and comp_sz <= 60 * 1024 * 1024:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        out_f = target.open("wb")
                    try:
                        while rem > 0:
                            if not buf and not _ensure(1):
                                break
                            take = min(rem, len(buf))
                            piece = bytes(buf[:take])
                            del buf[:take]
                            rem -= take
                            if out_f is not None:
                                out_f.write(piece)
                                sha.update(piece)
                                written += take
                    finally:
                        if out_f is not None:
                            out_f.close()
                    if out_f is not None and rem == 0 and written > 0:
                        extracted.append({"path": target, "archive_member": fname, "url": url, "sha256": sha.hexdigest()})
                    elif rem > 0:
                        break
                elif method == 8:
                    # Deflate — zlib.decompressobj(-15) detects exact EOF even with data descriptor (flags & 0x08)!
                    decomp = zlib.decompressobj(-15)
                    written = 0
                    sha = hashlib.sha256()
                    out_f = None
                    if keep and target is not None:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        out_f = target.open("wb")
                    try:
                        while not decomp.eof:
                            if not buf and not _ensure(1):
                                break
                            in_chunk = bytes(buf)
                            buf.clear()
                            out_chunk = decomp.decompress(in_chunk, 60 * 1024 * 1024 - written + 1)
                            if out_chunk and out_f is not None:
                                written += len(out_chunk)
                                if written > 60 * 1024 * 1024:
                                    out_f.close()
                                    out_f = None
                                    try:
                                        target.unlink()
                                    except OSError:
                                        pass
                                else:
                                    out_f.write(out_chunk)
                                    sha.update(out_chunk)
                            if decomp.eof:
                                if decomp.unused_data:
                                    buf[:0] = decomp.unused_data
                                break
                            if bytes_read >= max_download_bytes:
                                break
                        if decomp.eof and out_f is not None:
                            tail_o = decomp.flush()
                            if tail_o:
                                out_f.write(tail_o)
                                sha.update(tail_o)
                                written += len(tail_o)
                    finally:
                        if out_f is not None:
                            out_f.close()
                    if not decomp.eof:
                        if target is not None and target.exists():
                            try:
                                target.unlink()
                            except OSError:
                                pass
                        break
                    if has_dd:
                        if _ensure(16) and buf[:4] == b"PK\x07\x08":
                            del buf[:16]
                        elif _ensure(12):
                            del buf[:12]
                    if out_f is not None and written > 0 and target is not None and target.exists():
                        extracted.append({"path": target, "archive_member": fname, "url": url, "sha256": sha.hexdigest()})
                else:
                    break
        return {
            "ok": len(extracted) > 0,
            "bytes_downloaded": bytes_read,
            "extracted": extracted,
            "error": None if extracted else "no_members_extracted_in_zip_stream_prefix",
        }
    except Exception as exc:
        return {"ok": False, "bytes_downloaded": bytes_read, "extracted": extracted, "error": f"{type(exc).__name__}: {exc}"}


def _safe_extract_zip_shortpaths(arch_path: Path, dest_dir: Path, *, max_files: int = 80) -> Dict[str, Any]:
    """Fallback ZIP extractor that safely flattens Windows >220 char paths (e.g. Mendeley Algiers iEMG)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted: List[str] = []
    total_bytes = 0
    with zipfile.ZipFile(str(arch_path), "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir() and not _is_macos_junk(i.filename)]
        # Prefer waveform/data files first so we don't waste cap on hundreds of .m scripts
        infos.sort(key=lambda i: (0 if _is_waveform_filename(i.filename) else 1, i.file_size))
        for info in infos[:max_files]:
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                continue
            target = _safe_rel_member_path(info.filename, dest_dir)
            if target is None:
                continue
            if total_bytes + info.file_size > MAX_EXTRACTED_BYTES:
                break
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                while True:
                    b = src.read(65536)
                    if not b:
                        break
                    dst.write(b)
                    total_bytes += len(b)
            extracted.append(str(target))
    return {"ok": len(extracted) > 0, "extracted_files": extracted, "total_extracted_bytes": total_bytes, "error": None}


def decode_external_file(path: Path, is_multimodal: bool = False) -> Dict[str, Any]:
    """Unified decoder calling biosignal_decoders.decode_any + external format helpers."""
    ext = _name_ext_lower(path.name)
    if ext == ".json":
        try:
            with path.open("rb") as f:
                magic2 = f.read(2)
            if magic2 == b"\x1f\x8b":
                return _decode_gzipped_json_waveform(path)
        except OSError:
            pass
    if ext == ".fif.gz":
        # Bounded gunzip into sibling .fif
        out_fif = path.with_suffix("")
        try:
            written = 0
            with gzip.open(str(path), "rb") as src, out_fif.open("wb") as dst:
                while written < 300 * 1024 * 1024:
                    buf = src.read(65536)
                    if not buf:
                        break
                    dst.write(buf)
                    written += len(buf)
            return decode_fif_header(out_fif)
        except Exception as exc:
            return {"ok": False, "format": "FIFF_GZ", "file_bytes": path.stat().st_size, "sha256": _sha256_file(path), "error": str(exc)}
    if ext in (".npy", ".npz"):
        return _decode_npy_npz(path)
    if ext in (".xlsx", ".xls"):
        return _decode_xlsx(path)
    if ext == ".asc":
        return _decode_numeric_text_signal(path, "ASCII_WAVEFORM")
    if ext == ".arff":
        return _decode_numeric_text_signal(path, "ARFF")
    if ext == ".ts":
        return _decode_numeric_text_signal(path, "TS_SKTIME")
    if ext == ".xml":
        return _decode_xml_ecg(path)
    if ext == ".txt":
        # Try numeric waveform first if it looks numeric, else standard tabular/text
        num_res = _decode_numeric_text_signal(path, "TXT_WAVEFORM")
        if num_res.get("ok") and num_res.get("signal_qc") is not None:
            return num_res
        return decode_tabular_or_text(path)

    res = decode_any(path)
    if ext == ".gdf" and not res.get("ok"):
        res = _decode_gdf_v2(path)
    elif ext in (".h5", ".hdf5", ".snirf", ".nwb"):
        res = _decode_compound_or_multimodal_h5(path, res)
    elif ext == ".mat":
        if not res.get("ok") and h5py.is_hdf5(str(path)):
            res = _decode_compound_or_multimodal_h5(path, res)
        elif not res.get("ok"):
            res = _decode_mat_deep_fallback(path, res)
        if res.get("ok") and is_multimodal:
            res = _enrich_multimodal_mat(path, res)
    elif ext in (".csv", ".tsv", ".csv.gz", ".tsv.gz") and is_multimodal:
        res = _enrich_waveform_csv_time(path, res)
    return res


def _compact_decoded_record(
    dec: Dict[str, Any],
    *,
    rel_path: str,
    url: str,
    archive_member: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a clean, Gate-2-verifiable summary record for `decoded_files`."""
    qc = dec.get("signal_qc")
    qc_short = None
    if isinstance(qc, dict):
        qc_short = {
            "qc_status": qc.get("qc_status"),
            "nan_inf_frac": qc.get("nan_inf_frac"),
            "clipped_frac": qc.get("clipped_frac"),
            "flatline_channels_count": len(qc.get("flatline_channels") or []),
            "all_zero_channels_count": len(qc.get("all_zero_channels") or []),
            "non_trivial_channels_count": qc.get("non_trivial_channels_count"),
            "int24_min_sentinel_detected": qc.get("int24_min_sentinel_detected"),
            "rms_median": qc.get("rms_median"),
            "ptp_median": qc.get("ptp_median"),
        }
    meta = dec.get("metadata") or {}
    tab_qc = meta.get("tabular_qc") if isinstance(meta, dict) else None
    out: Dict[str, Any] = {
        "path": rel_path,
        "url": url,
        "ok": bool(dec.get("ok")),
        "format": dec.get("format"),
        "file_bytes": int(dec.get("file_bytes") or 0),
        "sha256": str(dec.get("sha256") or ""),
        "n_channels": dec.get("n_channels"),
        "channel_names": list(dec.get("channel_names") or [])[:32],
        "sampling_rate_hz": dec.get("sampling_rate_hz"),
        "n_samples": dec.get("n_samples"),
        "duration_sec": dec.get("duration_sec"),
        "modalities_detected": list(dec.get("modalities_detected") or []),
        "signal_qc": qc_short,
        "tabular_qc": tab_qc,
        "warnings": list(dec.get("warnings") or [])[:10],
        "error": dec.get("error"),
    }
    if archive_member:
        out["archive_member"] = archive_member
    return out


# ---------------------------------------------------------------------------
# Generic Asset Discovery & Execution Engine
# ---------------------------------------------------------------------------


def _score_remote_asset(asset: Dict[str, Any]) -> Tuple[int, int]:
    """Rank remote assets: prefer direct waveform files > reasonable archives > tabular signals."""
    name = str(asset.get("name") or "")
    sz = asset.get("size")
    sz_int = int(sz) if (sz is not None and sz >= 0) else 50 * 1024 * 1024
    if _is_macos_junk(name):
        return (-100, 0)
    ext = _name_ext_lower(name)
    if ext in SKIP_BINARY_EXTS:
        return (-80, 0)
    if ext in (".edf", ".edf+", ".bdf", ".bdf+", ".rec", ".gdf", ".vhdr", ".set", ".hea", ".h5", ".hdf5", ".snirf", ".nwb", ".fif"):
        # Strongly prefer <= 250 MB
        if sz_int <= MAX_SINGLE_WAVEFORM_BYTES:
            return (120, -abs(sz_int - 20 * 1024 * 1024))
        return (40, -sz_int)
    if ext in (".mat", ".wav", ".npy", ".npz", ".fif.gz"):
        if sz_int <= MAX_SINGLE_WAVEFORM_BYTES:
            return (110, -abs(sz_int - 15 * 1024 * 1024))
        return (35, -sz_int)
    if ext in (".asc", ".arff", ".ts", ".xml"):
        if sz_int <= MAX_SINGLE_WAVEFORM_BYTES:
            return (95, -abs(sz_int - 5 * 1024 * 1024))
        return (30, -sz_int)
    if ext in (".zip", ".tar.gz", ".tgz", ".tar", ".tar.bz2", ".tar.xz", ".rar"):
        if sz_int <= MAX_ARCHIVE_DIRECT_BYTES:
            return (85, -sz_int)
        return (75, -sz_int)  # Giant archive -> Range ZIP or streaming TAR!
    if ext in (".csv", ".tsv", ".csv.gz", ".tsv.gz", ".txt", ".json", ".jsonl", ".parquet"):
        low = name.lower()
        if any(k in low for k in ("readme", "license", "citation", "manifest", "sha256", "md5", "checksum")):
            return (10, -sz_int)
        if sz_int <= MAX_SINGLE_WAVEFORM_BYTES:
            return (65, -abs(sz_int - 5 * 1024 * 1024))
        return (20, -sz_int)
    if ext in (".xlsx", ".xls"):
        return (25, -sz_int)
    return (-10, 0)


def _execute_asset_plan(
    row: Dict[str, Any],
    assets: List[Dict[str, Any]],
    ws: SafeTempWorkspace,
    sess: requests.Session,
    *,
    notes: List[str],
    throttle_key: Optional[str] = None,
    extra_headers: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Download, extract (bounded/streaming/Range), decode, QC & L4-verify a list of discovered assets."""
    is_mm = bool(row.get("is_multimodal"))
    filter_hint = (row.get("asset_filter_hint") or "").strip().lower()

    if filter_hint:
        matched = [a for a in assets if filter_hint in str(a.get("name", "")).lower()]
        if matched:
            assets = matched
            notes.append(f"filtered_by_hint:{filter_hint}({len(matched)})")

    if not assets:
        return {
            "live_status": "EMPTY_OR_NO_WAVEFORM",
            "download_mode": "no_downloadable_assets_found",
            "files_attempted": 0,
            "files_downloaded": 0,
            "bytes_downloaded": 0,
            "decoded_raw": [],
            "decoded_compact": [],
            "companion_raw": [],
            "toc_summaries": [],
        }

    # Build lookup by normalized basename / relative path for companion pairing (.vhdr->.eeg/.vmrk, .set->.fdt, .hea->.dat)
    by_name: Dict[str, Dict[str, Any]] = {}
    for a in assets:
        n = str(a.get("name") or "").replace("\\", "/")
        by_name[n.lower()] = a
        by_name[n.split("/")[-1].lower()] = a

    known_sizes = [int(a["size"]) for a in assets if a.get("size") is not None and int(a["size"]) > 0]
    total_known = sum(known_sizes) if len(known_sizes) == len(assets) and assets else None
    strategy = row.get("download_strategy") or "stratified_or_stream"

    # Decide plan: full small dataset vs stratified direct vs archive handling
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_raw: List[Dict[str, Any]] = []
    decoded_compact: List[Dict[str, Any]] = []
    companion_raw: List[Dict[str, Any]] = []
    toc_summaries: List[Dict[str, Any]] = []
    download_modes_used: List[str] = []
    block_errors: List[str] = []

    def _handle_downloaded_file(local_path: Path, src_url: str, rel_label: str, arch_member: Optional[str] = None) -> None:
        ext = _name_ext_lower(local_path.name)
        if ext in SKIP_BINARY_EXTS:
            return
        dec = decode_external_file(local_path, is_multimodal=is_mm)
        comp = _compact_decoded_record(dec, rel_path=rel_label, url=src_url, archive_member=arch_member)
        decoded_compact.append(comp)
        if dec.get("signal_qc") is not None or ext in WAVEFORM_EXTS:
            decoded_raw.append(dec)
        elif (dec.get("metadata") or {}).get("tabular_qc") is not None:
            companion_raw.append(dec)
        else:
            decoded_raw.append(dec)

    def _download_and_process_archive(asset: Dict[str, Any]) -> bool:
        nonlocal files_attempted, files_downloaded, bytes_downloaded
        url = asset["url"]
        aname = str(asset.get("name") or "archive.zip").replace("\\", "/").split("/")[-1]
        ext = _name_ext_lower(aname)
        sz = asset.get("size")
        if sz is None:
            sz_p, st_p, _hb, err_p = _probe_size_via_range_get(url, sess, timeout=30.0, headers=extra_headers)
            if sz_p is not None:
                sz = int(sz_p)
            elif st_p in (401, 403, 404, 410):
                block_errors.append(f"{aname}:HTTP_{st_p}")
                return False

        # Path 1: Giant .tar / .tar.gz / .tgz -> streaming tar prefix extraction!
        if ext in (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz") and (sz is None or sz > MAX_ARCHIVE_DIRECT_BYTES):
            files_attempted += 1
            extract_dir = ws.path / f"tar_{sanitize_id(aname, 30)}"
            if throttle_key:
                _polite_throttle(throttle_key, 0.3)

            def _tar_wf_filter(mname: str) -> bool:
                if _is_macos_junk(mname):
                    return False
                mext = _name_ext_lower(mname)
                return mext in WAVEFORM_EXTS or mext in (".csv", ".tsv", ".json", ".txt", ".yaml", ".yml")

            sr = stream_extract_tar_prefix(
                url,
                extract_dir,
                max_members=5,
                max_download_bytes=360 * 1024 * 1024 if row.get("portal_adapter") == "meta_s3" else MAX_TAR_STREAM_BYTES,
                max_extracted_bytes=360 * 1024 * 1024,
                timeout=120.0,
                session=sess,
                headers=extra_headers,
                member_filter=_tar_wf_filter,
            )
            bytes_downloaded += int(sr.get("bytes_downloaded") or 0)
            ws.update_peak_bytes()
            if sr.get("ok") and sr.get("extracted_files"):
                files_downloaded += len(sr["extracted_files"])
                download_modes_used.append("streaming_tar_prefix_extract")
                for ef_str in sr["extracted_files"]:
                    ef = Path(ef_str)
                    rel = str(ef.relative_to(ws.path)).replace("\\", "/")
                    _handle_downloaded_file(ef, url, rel, arch_member=str(ef.relative_to(extract_dir)).replace("\\", "/"))
                return True
            block_errors.append(f"stream_tar_failed:{aname}:{sr.get('error')}")
            return False

        # Path 2: .zip > 100 MiB (or unknown chunked size) -> try HTTP Range TOC + selective member extraction FIRST!
        # Avoids downloading/extracting 250+ CSVs (1+ GB) for GalaxyPPG / Zenodo 4501988, AND handles 2–45 GB giant ZIPs!
        if ext == ".zip" and (sz is None or sz > 100 * 1024 * 1024):
            files_attempted += 1
            extract_dir = ws.path / f"rzip_{sanitize_id(aname, 30)}"
            if throttle_key:
                _polite_throttle(throttle_key, 0.3)
            rz = remote_zip_inspect_and_extract(url, extract_dir, sess=sess, timeout=45.0, headers=extra_headers, known_size=sz)
            bytes_downloaded += int(rz.get("bytes_downloaded") or 0)
            ws.update_peak_bytes()
            if rz.get("toc_ok"):
                toc = rz["toc"]
                toc_summaries.append(
                    {
                        "archive_name": aname,
                        "url": url,
                        "total_zip_bytes": toc.get("total_zip_bytes"),
                        "is_zip64": toc.get("is_zip64"),
                        "n_entries": toc.get("n_entries"),
                        "total_uncompressed_bytes": toc.get("total_uncompressed_bytes"),
                        "extensions_summary": dict(list((toc.get("extensions_summary") or {}).items())[:20]),
                    }
                )
                if rz.get("extracted"):
                    files_downloaded += len(rz["extracted"])
                    download_modes_used.append("remote_zip_range_extract")
                    for ex_item in rz["extracted"]:
                        ep: Path = ex_item["path"]
                        eext = _name_ext_lower(ep.name)
                        if eext == ".zip" and ep.stat().st_size <= MAX_ARCHIVE_DIRECT_BYTES:
                            sub_dir = ws.path / f"nested_{sanitize_id(ep.stem, 24)}"
                            try:
                                sub_res = _safe_extract_zip_shortpaths(ep, sub_dir, max_files=40)
                            except zipfile.BadZipFile:
                                sub_res = {"ok": False}
                            ws.update_peak_bytes()
                            if sub_res.get("ok"):
                                _decode_extracted_tree(sub_dir, url, prefix_member=ex_item["archive_member"] + "!")
                        elif eext not in (".eeg", ".vmrk", ".fdt", ".dat"):
                            rel = str(ep.relative_to(ws.path)).replace("\\", "/")
                            _handle_downloaded_file(ep, url, rel, arch_member=ex_item["archive_member"])
                    return True
                else:
                    download_modes_used.append("remote_archive_toc_verified")
                    notes.append(f"remote_zip_toc_ok_no_member_extracted:{aname}:{rz.get('error')}")
                    return True
            elif sz is None:
                # Chunked ZIP with no Content-Length and no Accept-Ranges (e.g. UCI PPG-DaLiA 2.7 GB!) -> stream local headers!
                sz_dir = ws.path / f"szip_{sanitize_id(aname, 28)}"
                sr_z = _stream_extract_zip_prefix(url, sz_dir, sess=sess, max_download_bytes=80 * 1024 * 1024, max_members=4, headers=extra_headers)
                bytes_downloaded += int(sr_z.get("bytes_downloaded") or 0)
                ws.update_peak_bytes()
                if sr_z.get("ok") and sr_z.get("extracted"):
                    files_downloaded += len(sr_z["extracted"])
                    download_modes_used.append("streaming_zip_prefix_extract")
                    for ex_item in sr_z["extracted"]:
                        ep = ex_item["path"]
                        rel = str(ep.relative_to(ws.path)).replace("\\", "/")
                        _handle_downloaded_file(ep, url, rel, arch_member=ex_item["archive_member"])
                    return True
                notes.append(f"stream_zip_prefix_failed:{aname}:{sr_z.get('error')}")
            elif sz > MAX_ARCHIVE_DIRECT_BYTES:
                block_errors.append(f"remote_zip_toc_failed:{aname}:{rz.get('error')}")
                return False

        # Path 3: Giant .rar (> MAX_ARCHIVE_DIRECT_BYTES, e.g. Zenodo 4002038 3.3 GB RAR) -> Range magic header verification!
        if ext == ".rar" and sz is not None and sz > MAX_ARCHIVE_DIRECT_BYTES:
            files_attempted += 1
            sz_r, st_r, hb_r, err_r = _probe_size_via_range_get(url, sess, timeout=30.0, headers=extra_headers)
            if hb_r and st_r in (200, 206) and hb_r.startswith(b"Rar!"):
                bytes_downloaded += len(hb_r)
                toc_summaries.append(
                    {
                        "archive_name": aname,
                        "url": url,
                        "total_bytes": sz_r or int(sz),
                        "magic_hex": hb_r[:16].hex(),
                        "note": "monolithic_rar_exceeds_520MB_cap_header_verified_via_range_206",
                    }
                )
                download_modes_used.append("remote_toc_header_range_verified")
                notes.append(f"monolithic_rar_header_verified:{aname}:{sz_r or sz}B")
                return True
            notes.append(f"archive_exceeds_direct_cap:{aname}:{sz}")
            return False

        # Path 4: Direct bounded archive download (<= MAX_ARCHIVE_DIRECT_BYTES)
        if sz is not None and sz > MAX_ARCHIVE_DIRECT_BYTES:
            notes.append(f"archive_exceeds_direct_cap:{aname}:{sz}")
            return False

        files_attempted += 1
        dest_arch = ws.safe_path(f"arch_{sanitize_id(aname, 50)}{ext}")
        if throttle_key:
            _polite_throttle(throttle_key, 0.3)
        dl = download_file(url, dest_arch, max_bytes=MAX_ARCHIVE_DIRECT_BYTES, timeout=120.0, retries=3, session=sess, headers=extra_headers)
        bytes_downloaded += int(dl.get("bytes_downloaded") or 0)
        ws.update_peak_bytes()
        if not dl.get("ok"):
            block_errors.append(f"dl_archive_failed:{aname}:{dl.get('error')}")
            return False
        html_err = _looks_like_html_or_login(dest_arch, dl.get("content_type", ""))
        if html_err:
            block_errors.append(f"{aname}:{html_err}")
            return False
        files_downloaded += 1

        extract_dir = ws.path / f"ext_{sanitize_id(aname, 28)}"
        if ext == ".rar":
            ex = safe_extract_rar_subset(dest_arch, extract_dir, max_members=4)
        else:
            try:
                ex = safe_extract_archive(dest_arch, extract_dir, max_files=120, max_extracted_bytes=MAX_EXTRACTED_BYTES)
            except (FileNotFoundError, OSError):
                # Windows >260 char MAX_PATH inside ZIP (e.g. Mendeley Algiers iEMG) -> safe short-path extraction!
                ex = _safe_extract_zip_shortpaths(dest_arch, extract_dir, max_files=80)
            except zipfile.BadZipFile:
                # Split-volume ZIP (e.g. Dryad Zenodo 4997261 z01..z04 + .zip) -> parse local EOCD/CD TOC!
                raw_tail = dest_arch.read_bytes()[-min(dest_arch.stat().st_size, 4 * 1024 * 1024) :]
                eocd_i = raw_tail.rfind(b"PK\x05\x06")
                if eocd_i != -1:
                    _a, _b, _c, cd_ent, cd_sz, _cd_off, _cl = struct.unpack("<HHHHIIH", raw_tail[eocd_i + 4 : eocd_i + 22])
                    cd_start = max(0, eocd_i - cd_sz)
                    entries_split = _parse_cd_with_offsets(raw_tail[cd_start:eocd_i])
                    ext_c: Dict[str, int] = {}
                    for ee in entries_split:
                        if not ee["is_dir"]:
                            ex_s = Path(ee["filename"]).suffix.lower() or "(no_ext)"
                            ext_c[ex_s] = ext_c.get(ex_s, 0) + 1
                    toc_summaries.append(
                        {
                            "archive_name": aname,
                            "url": url,
                            "split_zip_volume_bytes": dest_arch.stat().st_size,
                            "n_entries": len(entries_split) or cd_ent,
                            "extensions_summary": dict(list(ext_c.items())[:20]),
                            "note": "multi_volume_split_zip_toc_verified_from_final_zip_volume",
                        }
                    )
                    download_modes_used.append("remote_archive_toc_verified")
                    notes.append(f"split_zip_toc_verified:{aname}:entries={len(entries_split) or cd_ent}")
                    return True
                block_errors.append(f"bad_zip_file:{aname}")
                return False
        ws.update_peak_bytes()
        if not ex.get("ok"):
            block_errors.append(f"extract_failed:{aname}:{ex.get('error')}")
            return False
        download_modes_used.append("archive_download_and_extract")
        _decode_extracted_tree(extract_dir, url, prefix_member=aname + "!")
        return True

    def _decode_extracted_tree(extract_dir: Path, src_url: str, prefix_member: str = "") -> None:
        all_files = [p for p in extract_dir.rglob("*") if p.is_file() and not _is_macos_junk(str(p.relative_to(extract_dir)))]
        # Also unpack at most 1 nested small .zip or .rar if no direct waveform files found yet (UCI 213/278 wrap .rar inside .zip!)
        wf_candidates = [p for p in all_files if _is_waveform_filename(p.name)]
        if not wf_candidates:
            nested_zips = sorted(
                [p for p in all_files if _name_ext_lower(p.name) == ".zip" and p.stat().st_size <= 250 * 1024 * 1024],
                key=lambda p: p.stat().st_size,
            )
            nested_rars = sorted(
                [p for p in all_files if _name_ext_lower(p.name) == ".rar" and p.stat().st_size <= 250 * 1024 * 1024],
                key=lambda p: p.stat().st_size,
            )
            if nested_zips:
                nz = nested_zips[0]
                nz_dir = extract_dir / f"_nested_{sanitize_id(nz.stem, 24)}"
                try:
                    nres = _safe_extract_zip_shortpaths(nz, nz_dir, max_files=80)
                    if nres.get("ok"):
                        all_files = [p for p in extract_dir.rglob("*") if p.is_file() and not _is_macos_junk(str(p.relative_to(extract_dir)))]
                except Exception:
                    pass
            elif nested_rars:
                nr = nested_rars[0]
                nr_dir = extract_dir / f"_nested_rar_{sanitize_id(nr.stem, 20)}"
                try:
                    nres = safe_extract_rar_subset(nr, nr_dir, max_members=4)
                    if nres.get("ok"):
                        all_files = [p for p in extract_dir.rglob("*") if p.is_file() and not _is_macos_junk(str(p.relative_to(extract_dir)))]
                except Exception:
                    pass

        def _f_rank(p: Path) -> Tuple[int, int]:
            ext = _name_ext_lower(p.name)
            sz = p.stat().st_size
            if sz == 0 or ext in SKIP_BINARY_EXTS or ext in (".eeg", ".vmrk", ".fdt", ".dat", ".atr", ".zip", ".rar"):
                return (-100, 0)
            if ext in (".edf", ".edf+", ".bdf", ".bdf+", ".rec", ".gdf", ".vhdr", ".set", ".hea", ".h5", ".hdf5", ".snirf", ".nwb", ".fif"):
                return (120, -abs(sz - 5 * 1024 * 1024))
            if ext in (".mat", ".wav", ".npy", ".npz"):
                return (110, -abs(sz - 3 * 1024 * 1024))
            if ext in (".asc", ".arff", ".ts", ".xml"):
                return (95, -sz)
            if ext in (".csv", ".tsv", ".txt", ".json", ".jsonl"):
                low = p.name.lower()
                if any(k in low for k in ("readme", "license", "citation", "manifest")):
                    return (10, -sz)
                return (70, -abs(sz - 1024 * 1024))
            if ext in (".xlsx", ".xls"):
                return (35, -sz)
            return (-50, 0)

        ranked = sorted([p for p in all_files if _f_rank(p)[0] > 0], key=_f_rank, reverse=True)
        # Pick up to 3 stratified signal files + up to 2 companion metadata tables
        picked_sig: List[Path] = []
        picked_comp: List[Path] = []
        seen_paths: Set[Path] = set()
        for p in ranked:
            sc = _f_rank(p)[0]
            if sc >= 70 and len(picked_sig) < 3:
                picked_sig.append(p)
                seen_paths.add(p)
            elif sc < 70 and len(picked_comp) < 2:
                picked_comp.append(p)
                seen_paths.add(p)
            if len(picked_sig) >= 3 and len(picked_comp) >= 2:
                break
        if not picked_sig:
            for p in ranked[:3]:
                if p not in seen_paths:
                    picked_sig.append(p)
                    seen_paths.add(p)
        for p in picked_sig + picked_comp:
            rel_in_ex = str(p.relative_to(extract_dir)).replace("\\", "/")
            rel_ws = str(p.relative_to(ws.path)).replace("\\", "/")
            _handle_downloaded_file(p, src_url, rel_ws, arch_member=prefix_member + rel_in_ex)

    # Sort assets by priority score
    ranked_assets = sorted(assets, key=_score_remote_asset, reverse=True)
    direct_wf = [a for a in ranked_assets if _score_remote_asset(a)[0] >= 90]
    oversize_direct_wf = [a for a in ranked_assets if _is_waveform_filename(str(a.get("name") or "")) and _score_remote_asset(a)[0] < 90]
    archives = [a for a in ranked_assets if _is_archive_filename(str(a.get("name") or ""))]
    tabular_sig = [a for a in ranked_assets if 55 <= _score_remote_asset(a)[0] < 85 and not _is_archive_filename(str(a.get("name") or ""))]
    companions = [
        a for a in ranked_assets
        if _is_companion_filename(str(a.get("name") or ""))
        and (a.get("size") is None or int(a["size"]) <= MAX_COMPANION_BYTES)
    ]

    # Mode A: Full small dataset download when <= 250 MB and <= 25 files (and no huge archives)
    if (
        strategy == "full_if_under_250mb"
        and total_known is not None
        and 0 < total_known <= MAX_FULL_DATASET_BYTES
        and len(assets) <= 25
    ):
        download_modes_used.append("full_dataset")
        dl_files: List[Tuple[Path, str, str]] = []
        for idx, a in enumerate(assets):
            aname = str(a.get("name") or f"file_{idx}").replace("\\", "/")
            if _is_macos_junk(aname):
                continue
            ext = _name_ext_lower(aname)
            if ext in SKIP_BINARY_EXTS:
                continue
            if ext in ARCHIVE_EXTS:
                _download_and_process_archive(a)
                continue
            files_attempted += 1
            safe_rel = "/".join(sanitize_id(pt, 50) for pt in aname.split("/") if pt) or f"f_{idx}"
            if ext and not safe_rel.lower().endswith(ext):
                safe_rel += ext
            dest = ws.safe_path(safe_rel)
            if throttle_key:
                _polite_throttle(throttle_key, 0.2)
            dl = download_file(a["url"], dest, max_bytes=MAX_SINGLE_WAVEFORM_BYTES, timeout=90.0, retries=3, session=sess, headers=extra_headers)
            bytes_downloaded += int(dl.get("bytes_downloaded") or 0)
            ws.update_peak_bytes()
            if dl.get("ok"):
                html_err = _looks_like_html_or_login(dest, dl.get("content_type", ""))
                if html_err:
                    block_errors.append(f"{aname}:{html_err}")
                else:
                    files_downloaded += 1
                    dl_files.append((dest, a["url"], safe_rel))
            else:
                block_errors.append(f"{aname}:{dl.get('error')}")
        # Decode downloaded non-companion waveform files (skip raw .dat/.eeg/.vmrk/.fdt directly since their header decodes them)
        dec_count = 0
        for lp, src_u, rel_l in dl_files:
            ext = _name_ext_lower(lp.name)
            if ext in (".dat", ".eeg", ".vmrk", ".fdt", ".atr"):
                continue
            if dec_count >= 5 and ext in WAVEFORM_EXTS:
                continue
            _handle_downloaded_file(lp, src_u, rel_l)
            dec_count += 1
    else:
        # Mode B: Stratified direct waveform files if present
        picked_direct: List[Dict[str, Any]] = []
        if direct_wf:
            # Stratified: smallest/best + middle (distinct subjects if >3)
            if len(direct_wf) >= 4:
                picked_direct = [direct_wf[0], direct_wf[len(direct_wf) // 2]]
            else:
                picked_direct = direct_wf[:2]

            budget = MAX_DATASET_TOTAL_BYTES
            for a in picked_direct:
                aname = str(a.get("name") or "sig").replace("\\", "/")
                ext = _name_ext_lower(aname)
                sz = a.get("size")
                if sz is not None and int(sz) > min(MAX_SINGLE_WAVEFORM_BYTES, budget):
                    notes.append(f"skip_oversize_direct:{aname}:{sz}")
                    continue

                # Check required companion files (.vhdr->.eeg/.vmrk, .set->.fdt, .hea->.dat)
                req_comps: List[Dict[str, Any]] = []
                stem_full = aname[: -len(ext)] if ext else aname
                stem_leaf = stem_full.split("/")[-1]
                comp_exts: Tuple[str, ...] = ()
                if ext == ".vhdr":
                    comp_exts = (".eeg", ".vmrk")
                elif ext == ".set":
                    comp_exts = (".fdt",)
                elif ext == ".hea":
                    comp_exts = (".dat",)
                comp_ok = True
                for ce in comp_exts:
                    found_c = by_name.get((stem_full + ce).lower()) or by_name.get((stem_leaf + ce).lower())
                    if found_c:
                        if found_c.get("size") and int(found_c["size"]) > MAX_SINGLE_WAVEFORM_BYTES:
                            comp_ok = False
                        else:
                            req_comps.append(found_c)
                if not comp_ok:
                    continue

                # Download main file + required companions into SAME directory so relative links resolve!
                grp_dir = ws.path / f"sig_{len(decoded_compact)}"
                grp_dir.mkdir(parents=True, exist_ok=True)
                leaf = aname.split("/")[-1]
                dest_main = grp_dir / re.sub(r'[<>:"|?*]', "_", leaf)

                all_ok = True
                for item_a, target_p in [(a, dest_main)] + [
                    (ca, grp_dir / re.sub(r'[<>:"|?*]', "_", str(ca.get("name", "")).replace("\\", "/").split("/")[-1]))
                    for ca in req_comps
                ]:
                    files_attempted += 1
                    if throttle_key:
                        _polite_throttle(throttle_key, 0.25)
                    dl = download_file(
                        item_a["url"],
                        target_p,
                        max_bytes=min(MAX_SINGLE_WAVEFORM_BYTES, max(10 * 1024 * 1024, budget)),
                        timeout=120.0,
                        retries=3,
                        session=sess,
                        headers=extra_headers,
                    )
                    bytes_downloaded += int(dl.get("bytes_downloaded") or 0)
                    budget -= int(dl.get("bytes_downloaded") or 0)
                    ws.update_peak_bytes()
                    if not dl.get("ok"):
                        block_errors.append(f"{item_a.get('name')}:{dl.get('error')}")
                        all_ok = False
                        break
                    html_err = _looks_like_html_or_login(target_p, dl.get("content_type", ""))
                    if html_err:
                        block_errors.append(f"{item_a.get('name')}:{html_err}")
                        all_ok = False
                        break
                    files_downloaded += 1

                if all_ok and dest_main.exists():
                    download_modes_used.append("stratified_real_files")
                    rel = str(dest_main.relative_to(ws.path)).replace("\\", "/")
                    _handle_downloaded_file(dest_main, a["url"], rel)

        # Mode B2: If no <=260 MiB direct waveform succeeded, allow 1 single smallest waveform file up to 1.15 GiB
        # (covers Stieger2021 480MB, WildPPG 632MB, GIN HGD 326MB, Ninapro DB8 1001MB), OR Range header magic verification for >1.15 GiB monolithic files (e.g. Malesevic 7GB .mat)!
        if not any(d.get("ok") for d in decoded_raw) and (oversize_direct_wf or direct_wf):
            pool_big = sorted(
                oversize_direct_wf + direct_wf,
                key=lambda a: int(a["size"]) if (a.get("size") is not None and int(a["size"]) > 0) else 10**12,
            )
            a_big = pool_big[0]
            aname = str(a_big.get("name") or "sig").replace("\\", "/")
            ext = _name_ext_lower(aname)
            sz_b = a_big.get("size")
            if sz_b is None:
                sz_b, _, _, _ = _probe_size_via_range_get(a_big["url"], sess, timeout=30.0, headers=extra_headers)
            if sz_b is not None and 0 < int(sz_b) <= MAX_FALLBACK_SINGLE_BYTES:
                grp_dir = ws.path / "sig_big_0"
                grp_dir.mkdir(parents=True, exist_ok=True)
                dest_big = grp_dir / re.sub(r'[<>:"|?*]', "_", aname.split("/")[-1])
                files_attempted += 1
                if throttle_key:
                    _polite_throttle(throttle_key, 0.25)
                dl = download_file(
                    a_big["url"],
                    dest_big,
                    max_bytes=MAX_FALLBACK_SINGLE_BYTES,
                    timeout=300.0,
                    retries=3,
                    session=sess,
                    headers=extra_headers,
                )
                bytes_downloaded += int(dl.get("bytes_downloaded") or 0)
                ws.update_peak_bytes()
                if dl.get("ok") and not _looks_like_html_or_login(dest_big, dl.get("content_type", "")):
                    files_downloaded += 1
                    download_modes_used.append("single_smallest_large_file")
                    _handle_downloaded_file(dest_big, a_big["url"], str(dest_big.relative_to(ws.path)).replace("\\", "/"))
                else:
                    block_errors.append(f"{aname}:{dl.get('error') or 'html_gate'}")
            elif sz_b is not None and int(sz_b) > MAX_FALLBACK_SINGLE_BYTES:
                # Monolithic >1.15 GiB non-archive binary (e.g. Malesevic 7.01 GB .mat) -> verify live Range 206 + binary header magic!
                files_attempted += 1
                sz_r, st_r, head_b, err_r = _probe_size_via_range_get(a_big["url"], sess, timeout=30.0, headers=extra_headers)
                if head_b and st_r in (200, 206):
                    magic_ok = (
                        head_b.startswith(b"MATLAB")
                        or head_b.startswith(b"\x89HDF\r\n\x1a\n")
                        or head_b.startswith(b"0       ")
                        or head_b.startswith(b"\xffBIOSEMI")
                    )
                    bytes_downloaded += len(head_b)
                    if magic_ok:
                        toc_summaries.append(
                            {
                                "archive_name": aname,
                                "url": a_big["url"],
                                "total_bytes": sz_r or int(sz_b),
                                "magic_hex": head_b[:16].hex(),
                                "magic_ascii": head_b[:32].decode("latin-1", errors="replace").strip("\x00"),
                                "note": "monolithic_binary_exceeds_1.15GB_cap_header_verified_via_range_206",
                            }
                        )
                        download_modes_used.append("remote_toc_header_range_verified")
                        notes.append(f"monolithic_header_verified:{aname}:{sz_r or sz_b}B")
                    else:
                        block_errors.append(f"monolithic_unexpected_magic:{aname}:{head_b[:16]!r}")
                else:
                    block_errors.append(f"monolithic_range_failed:{aname}:{err_r}")

        # Mode C: If no direct waveform succeeded yet (or archives exist), process 1–2 archives!
        if not any(d.get("ok") for d in decoded_raw) and archives:
            # Prefer smaller direct archive first; if all are giant, pick smallest giant archive
            arch_sorted = sorted(
                archives,
                key=lambda a: (
                    0 if (a.get("size") is not None and int(a["size"]) <= MAX_ARCHIVE_DIRECT_BYTES) else 1,
                    int(a["size"]) if a.get("size") is not None else 10**12,
                ),
            )
            for arch in arch_sorted[:2]:
                ok_arch = _download_and_process_archive(arch)
                if ok_arch and (any(d.get("ok") for d in decoded_raw) or toc_summaries):
                    break

        # Mode D: If still no waveform decoded, try direct tabular signal files (CSV/TSV/TXT/JSON)
        if not any(d.get("ok") for d in decoded_raw) and tabular_sig:
            for a in tabular_sig[:2]:
                aname = str(a.get("name") or "tab.csv").replace("\\", "/").split("/")[-1]
                ext = _name_ext_lower(aname)
                dest = ws.safe_path(f"tab_{len(decoded_compact)}_{sanitize_id(aname, 40)}{ext}")
                files_attempted += 1
                if throttle_key:
                    _polite_throttle(throttle_key, 0.25)
                dl = download_file(a["url"], dest, max_bytes=MAX_SINGLE_WAVEFORM_BYTES, timeout=90.0, retries=3, session=sess, headers=extra_headers)
                bytes_downloaded += int(dl.get("bytes_downloaded") or 0)
                ws.update_peak_bytes()
                if dl.get("ok") and not _looks_like_html_or_login(dest, dl.get("content_type", "")):
                    files_downloaded += 1
                    download_modes_used.append("stratified_real_files")
                    _handle_downloaded_file(dest, a["url"], str(dest.relative_to(ws.path)).replace("\\", "/"))
                else:
                    block_errors.append(f"{aname}:{dl.get('error') or 'html_gate'}")

        # Always fetch up to 1 small companion metadata table if available and not yet fetched
        if not companion_raw and companions:
            for ca in companions:
                cname = str(ca.get("name") or "meta.csv").replace("\\", "/").split("/")[-1]
                if any(cname.lower() in str(x.get("path", "")).lower() for x in decoded_compact):
                    continue
                cext = _name_ext_lower(cname)
                dest_c = ws.safe_path(f"comp_{sanitize_id(cname, 40)}{cext}")
                files_attempted += 1
                if throttle_key:
                    _polite_throttle(throttle_key, 0.2)
                dl = download_file(ca["url"], dest_c, max_bytes=MAX_COMPANION_BYTES, timeout=60.0, retries=2, session=sess, headers=extra_headers)
                bytes_downloaded += int(dl.get("bytes_downloaded") or 0)
                ws.update_peak_bytes()
                if dl.get("ok") and not _looks_like_html_or_login(dest_c, dl.get("content_type", "")):
                    files_downloaded += 1
                    _handle_downloaded_file(dest_c, ca["url"], str(dest_c.relative_to(ws.path)).replace("\\", "/"))
                    break

    # Determine honest live_status
    ok_waveforms = [d for d in decoded_raw if d.get("ok")]
    ok_companions = [d for d in companion_raw if d.get("ok")]

    if block_errors:
        notes.extend(block_errors[:8])

    if ok_waveforms:
        qc_statuses = [(d.get("signal_qc") or {}).get("qc_status") for d in ok_waveforms if isinstance(d.get("signal_qc"), dict)]
        has_clean = any(s in ("clean", "minor_warnings") for s in qc_statuses)
        all_unusable = bool(qc_statuses) and all(s == "unusable_empty_or_corrupt" for s in qc_statuses)
        if all_unusable:
            live_status = "FAIL_CORRUPT_OR_UNREADABLE"
        elif has_clean:
            live_status = "PASS_READY"
        else:
            live_status = "PASS_WITH_CAVEATS"
    elif toc_summaries:
        live_status = "PASS_WITH_CAVEATS"
        if not any("remote" in m.lower() and "toc" in m.lower() for m in download_modes_used):
            download_modes_used.insert(0, "remote_archive_toc_verified")
    elif ok_companions:
        live_status = "PASS_WITH_CAVEATS"
        notes.append("only_companion_or_tabular_decoded_no_raw_waveform")
    elif files_downloaded > 0:
        live_status = "FAIL_CORRUPT_OR_UNREADABLE"
    elif any(
        tok in " ".join(block_errors).lower()
        for tok in ("401", "403", "404", "410", "ssl", "tls", "cert", "timeout", "connection", "html_login", "html_captcha", "html_page")
    ):
        live_status = "BLOCKED_NET_OR_PORTAL"
    else:
        live_status = "EMPTY_OR_NO_WAVEFORM"

    primary_mode = download_modes_used[0] if download_modes_used else "probe_attempted_none_downloaded"

    return {
        "live_status": live_status,
        "download_mode": primary_mode,
        "files_attempted": files_attempted,
        "files_downloaded": files_downloaded,
        "bytes_downloaded": bytes_downloaded,
        "decoded_raw": decoded_raw,
        "decoded_compact": decoded_compact,
        "companion_raw": companion_raw,
        "toc_summaries": toc_summaries,
    }


# ---------------------------------------------------------------------------
# Portal Adapters (All 12 Portal Types in Track 2)
# ---------------------------------------------------------------------------


def _discover_zenodo(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    rec_id = str(row.get("portal_record_id") or "").strip()
    api_url = row.get("portal_api_url") or f"https://zenodo.org/api/records/{rec_id}"
    data, status, err = _http_get_json(sess, api_url, throttle_key="zenodo", throttle_sec=0.45)
    if data is None:
        return [], f"zenodo_api_error:status={status}:{err}"
    access = (data.get("metadata") or {}).get("access_right") or (data.get("access") or {}).get("files")
    if str(access).lower() in ("restricted", "closed", "embargoed"):
        return [], f"zenodo_access_restricted:{access}"
    files = data.get("files") or []
    assets: List[Dict[str, Any]] = []
    for f in files:
        key = f.get("key") or f.get("filename") or ""
        if not key:
            continue
        links = f.get("links") or {}
        dl_url = links.get("self") or links.get("download") or f"https://zenodo.org/api/records/{rec_id}/files/{urllib.parse.quote(key)}/content"
        # Zenodo new InvenioRDM API: links.self may end in /content already; ensure /content!
        if "/api/records/" in dl_url and "/files/" in dl_url and not dl_url.endswith("/content"):
            dl_url = dl_url.rstrip("/") + "/content"
        assets.append({"name": key, "size": f.get("size"), "url": dl_url})
    notes.append(f"zenodo_listed:{len(assets)}_files")
    return assets, None


def _discover_figshare(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    rec_id = str(row.get("portal_record_id") or "").strip()
    rtype = str(row.get("figshare_resource_type") or "article").lower()
    assets: List[Dict[str, Any]] = []
    if rtype == "collection":
        col_url = f"https://api.figshare.com/v2/collections/{rec_id}/articles?page_size=50"
        arts, status, err = _http_get_json(sess, col_url, throttle_key="figshare", throttle_sec=0.3)
        if not isinstance(arts, list):
            return [], f"figshare_collection_error:status={status}:{err}"
        notes.append(f"figshare_collection_articles:{len(arts)}")
        # Inspect up to 8 stratified articles (first 5 + last 3) to capture both waveforms & metadata tables
        sample_arts = arts[:5] + (arts[-3:] if len(arts) > 5 else [])
        seen_aids: Set[int] = set()
        for a in sample_arts:
            aid = a.get("id")
            if not aid or aid in seen_aids:
                continue
            seen_aids.add(aid)
            ad, _, _ = _http_get_json(sess, f"https://api.figshare.com/v2/articles/{aid}", throttle_key="figshare", throttle_sec=0.25)
            if isinstance(ad, dict):
                for f in ad.get("files") or []:
                    if f.get("download_url"):
                        assets.append({"name": f.get("name") or f"f_{f.get('id')}", "size": f.get("size"), "url": f["download_url"]})
    else:
        art_url = f"https://api.figshare.com/v2/articles/{rec_id}"
        ad, status, err = _http_get_json(sess, art_url, throttle_key="figshare", throttle_sec=0.3)
        if not isinstance(ad, dict):
            return [], f"figshare_article_error:status={status}:{err}"
        for f in ad.get("files") or []:
            if f.get("download_url"):
                assets.append({"name": f.get("name") or f"f_{f.get('id')}", "size": f.get("size"), "url": f["download_url"]})
    notes.append(f"figshare_listed:{len(assets)}_files")
    return assets, None


def _discover_meta_s3(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    urls = list(row.get("direct_asset_urls") or [])
    if not urls and row.get("portal_api_url"):
        urls = [row["portal_api_url"]]
    assets: List[Dict[str, Any]] = []
    for u in urls:
        name = u.rstrip("/").split("/")[-1]
        hp = http_head_probe(u, timeout=30.0, session=sess)
        if hp.get("ok"):
            assets.append({"name": name, "size": hp.get("content_length"), "url": u})
        else:
            notes.append(f"meta_s3_head_fail:{name}:{hp.get('error')}")
    if not assets:
        return [], "meta_s3_all_head_failed"
    notes.append(f"meta_s3_live_assets:{len(assets)}")
    return assets, None


def _discover_hf_dataset(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    repo = str(row.get("portal_record_id") or "").strip()
    assets: List[Dict[str, Any]] = []
    queue = [""]
    visited = 0
    while queue and visited < 25 and len(assets) < 200:
        sub = queue.pop(0)
        visited += 1
        tree_url = f"https://huggingface.co/api/datasets/{repo}/tree/main" + (f"/{urllib.parse.quote(sub)}" if sub else "")
        items, status, err = _http_get_json(sess, tree_url, throttle_key="huggingface", throttle_sec=0.25)
        if not isinstance(items, list):
            if visited == 1:
                return [], f"hf_tree_error:status={status}:{err}"
            continue
        for it in items:
            itype = it.get("type")
            ipath = it.get("path") or ""
            if itype == "directory":
                queue.append(ipath)
            elif itype == "file":
                sz = it.get("size") or (it.get("lfs") or {}).get("size")
                dl_url = f"https://huggingface.co/datasets/{repo}/resolve/main/{urllib.parse.quote(ipath, safe='/')}"
                assets.append({"name": ipath, "size": sz, "url": dl_url})
    notes.append(f"hf_listed:{len(assets)}_files")
    return assets, None


def _discover_osf(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    node_id = str(row.get("portal_record_id") or "").strip()
    assets: List[Dict[str, Any]] = []
    req_budget = [35]

    def _walk_folder(folder_url: str, prefix: str, depth: int) -> None:
        if depth > 4 or req_budget[0] <= 0 or len(assets) >= 40:
            return
        req_budget[0] -= 1
        data, status, err = _http_get_json(sess, folder_url, throttle_key="osf", throttle_sec=0.45)
        if not isinstance(data, dict):
            return
        for item in data.get("data") or []:
            attrs = item.get("attributes") or {}
            links = item.get("links") or {}
            rels = item.get("relationships") or {}
            kind = attrs.get("kind")
            name = attrs.get("name") or item.get("id") or "item"
            full_n = f"{prefix}/{name}" if prefix else name
            if kind == "file":
                dl = links.get("download")
                if dl:
                    assets.append({"name": full_n, "size": attrs.get("size"), "url": dl})
            elif kind == "folder":
                sub_url = ((rels.get("files") or {}).get("links") or {}).get("related", {}).get("href")
                if sub_url:
                    _walk_folder(sub_url, full_n, depth + 1)

    def _walk_node(nid: str, prefix: str, depth: int) -> None:
        if depth > 2 or req_budget[0] <= 0 or len(assets) >= 40:
            return
        req_budget[0] -= 1
        prov_data, status, err = _http_get_json(sess, f"https://api.osf.io/v2/nodes/{nid}/files/", throttle_key="osf", throttle_sec=0.45)
        if isinstance(prov_data, dict):
            for prov in prov_data.get("data") or []:
                pname = (prov.get("attributes") or {}).get("provider") or "osfstorage"
                f_href = (((prov.get("relationships") or {}).get("files") or {}).get("links") or {}).get("related", {}).get("href")
                if f_href:
                    _walk_folder(f_href, f"{prefix}/{pname}".strip("/"), 0)
        if len([a for a in assets if _is_waveform_filename(a["name"]) or _is_archive_filename(a["name"])]) >= 4:
            return
        # Check child components (critical for ERP CORE, THINGS-EEG, ZuCo!)
        req_budget[0] -= 1
        ch_data, _, _ = _http_get_json(sess, f"https://api.osf.io/v2/nodes/{nid}/children/", throttle_key="osf", throttle_sec=0.45)
        if isinstance(ch_data, dict):
            for child in (ch_data.get("data") or [])[:8]:
                cid = child.get("id")
                ctitle = ((child.get("attributes") or {}).get("title") or cid or "")[:40]
                if cid:
                    _walk_node(cid, f"{prefix}/{ctitle}".strip("/"), depth + 1)
                if len([a for a in assets if _is_waveform_filename(a["name"]) or _is_archive_filename(a["name"])]) >= 6:
                    break

    _walk_node(node_id, "", 0)
    notes.append(f"osf_listed:{len(assets)}_files")
    if not assets:
        return [], "osf_no_public_files_listed"
    return assets, None


def _discover_mendeley(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    ds_id = str(row.get("portal_record_id") or "").strip()
    ver = str(row.get("portal_record_version") or "1").strip()
    assets: List[Dict[str, Any]] = []

    def _walk_mendeley(folder_id: Optional[str], prefix: str, depth: int) -> None:
        if depth > 4 or len(assets) >= 80:
            return
        url = f"https://data.mendeley.com/public-api/datasets/{ds_id}/files?version={ver}"
        if folder_id:
            url += f"&folder_id={folder_id}"
        else:
            url += "&folder_id=root"
        data, status, err = _http_get_json(sess, url, throttle_key="mendeley", throttle_sec=0.35)
        if not isinstance(data, list) and folder_id is None:
            # Fallback without folder_id=root (returns flat list on some datasets)
            data, status, err = _http_get_json(
                sess, f"https://data.mendeley.com/public-api/datasets/{ds_id}/files?version={ver}",
                throttle_key="mendeley", throttle_sec=0.35,
            )
        if not isinstance(data, list):
            return
        for it in data:
            if not isinstance(it, dict):
                continue
            fname = it.get("filename") or it.get("name") or ""
            cd = it.get("content_details") or {}
            dl_url = cd.get("download_url") or it.get("download_url")
            if dl_url:
                sz = it.get("size") or cd.get("size")
                assets.append({"name": f"{prefix}/{fname}".strip("/"), "size": sz, "url": dl_url})
            elif it.get("id") and (it.get("type") == "folder" or not cd):
                _walk_mendeley(str(it["id"]), f"{prefix}/{fname}".strip("/"), depth + 1)

    _walk_mendeley(None, "", 0)
    if not assets:
        # Fallback for Mendeley datasets whose files live inside nested folders (e.g. Algiers iEMG 543xpjycj9):
        # Mendeley serves the complete versioned dataset ZIP at /public-api/zip/<id>/download/<ver>
        zip_u = f"https://data.mendeley.com/public-api/zip/{ds_id}/download/{ver}"
        sz_z, st_z, hb_z, err_z = _probe_size_via_range_get(zip_u, sess, timeout=30.0)
        if st_z in (200, 206) and hb_z and hb_z.startswith(b"PK"):
            assets.append({"name": f"mendeley_{ds_id}_v{ver}.zip", "size": sz_z, "url": zip_u})
            notes.append(f"mendeley_zip_fallback_ok:{sz_z}B")
        else:
            notes.append(f"mendeley_zip_fallback_failed:st={st_z}:{err_z}")
    notes.append(f"mendeley_listed:{len(assets)}_files")
    if not assets:
        return [], "mendeley_api_no_files"
    return assets, None


def _discover_uci(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    uci_id = str(row.get("portal_record_id") or "").strip()
    api_url = f"https://archive.ics.uci.edu/api/dataset?id={uci_id}"
    data, status, err = _http_get_json(sess, api_url, throttle_key="uci", throttle_sec=0.3)
    assets: List[Dict[str, Any]] = []
    if isinstance(data, dict):
        d = data.get("data") or data
        data_url = d.get("data_url")
        if data_url:
            name = data_url.rstrip("/").split("/")[-1]
            if not name.lower().endswith(".zip"):
                name = f"uci_{uci_id}.zip"
            assets.append({"name": name, "size": None, "url": data_url})
    if not assets:
        slug = row.get("uci_slug") or ""
        if slug:
            fallback = f"https://archive.ics.uci.edu/static/public/{uci_id}/{slug}.zip"
            assets.append({"name": f"uci_{uci_id}.zip", "size": None, "url": fallback})
    if not assets:
        return [], f"uci_api_no_data_url:status={status}:{err}"
    notes.append(f"uci_resolved:{assets[0]['url']}")
    return assets, None


def _discover_dataverse(dois: Sequence[str], host: str, sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    assets: List[Dict[str, Any]] = []
    last_err = None
    for doi in dois:
        api = f"https://{host}/api/datasets/:persistentId/?persistentId={urllib.parse.quote(doi, safe=':')}"
        data, status, err = _http_get_json(sess, api, throttle_key=host, throttle_sec=0.35)
        if not isinstance(data, dict) or data.get("status") != "OK":
            last_err = f"dataverse_api_err:{doi}:status={status}:{err}"
            continue
        files = ((data.get("data") or {}).get("latestVersion") or {}).get("files") or []
        for f in files:
            if f.get("restricted"):
                continue
            df = f.get("dataFile") or {}
            fid = df.get("id")
            fname = df.get("filename") or f.get("label") or f"file_{fid}"
            dlabel = f.get("directoryLabel") or ""
            full_n = f"{dlabel}/{fname}".strip("/") if dlabel else fname
            if fid:
                assets.append(
                    {
                        "name": full_n,
                        "size": df.get("filesize"),
                        "url": f"https://{host}/api/access/datafile/{fid}",
                    }
                )
        if len(assets) >= 10:
            break
    notes.append(f"dataverse_listed:{len(assets)}_files")
    if not assets:
        return [], last_err or "dataverse_no_public_files"
    return assets, None


def _discover_ninapro(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    if row.get("portal_sub_adapter") == "dataverse_api" and row.get("dataverse_dois"):
        return _discover_dataverse(row["dataverse_dois"], "dataverse.harvard.edu", sess, notes)
    url = row.get("primary_url") or row.get("portal_api_url") or ""
    html, status, final_url, err = _http_get_text(sess, url, throttle_key="ninapro", throttle_sec=0.35)
    if html is None:
        return [], f"ninapro_html_err:status={status}:{err}"
    soup = BeautifulSoup(html, "lxml")
    assets: List[Dict[str, Any]] = []
    seen_u: Set[str] = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        abs_u = urllib.parse.urljoin(final_url, href)
        low_u = abs_u.lower()
        # Capture direct .zip/.mat files (Ninapro hosts s1.zip..s40.zip or S1_E1_A1.mat directly)
        path_part = urllib.parse.urlparse(abs_u).path
        ext = _name_ext_lower(path_part)
        if ext in (".zip", ".mat", ".tar.gz", ".csv", ".txt") and abs_u not in seen_u:
            seen_u.add(abs_u)
            fname = urllib.parse.unquote(path_part.rstrip("/").split("/")[-1])
            assets.append({"name": fname, "size": None, "url": abs_u})
        elif "zenodo.org/records/" in low_u or "zenodo.org/record/" in low_u:
            m = re.search(r"zenodo\.org/records?/(\d+)", low_u)
            if m:
                z_assets, _ = _discover_zenodo({"portal_record_id": m.group(1)}, sess, notes)
                assets.extend(z_assets)
    # For DB8 (where A1/A2 are ~1 GB and A3 is ~230 MB!), probe first 6 .mat sizes so smaller A3 files are picked first!
    if str(row.get("portal_record_id") or "").upper() == "DB8":
        for a_it in assets[:9]:
            hp = http_head_probe(a_it["url"], timeout=20.0, session=sess)
            if hp.get("ok") and hp.get("content_length"):
                a_it["size"] = int(hp["content_length"])
    notes.append(f"ninapro_scraped:{len(assets)}_links")
    if not assets:
        return [], "ninapro_no_download_links_on_page"
    return assets, None


def _discover_bnci(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    rec_id = str(row.get("portal_record_id") or "").strip()  # e.g. 001-2014, 003-2026
    url = "https://bnci-horizon-2020.eu/database/data-sets"
    with _BNCI_CACHE_LOCK:
        html = _BNCI_HTML_CACHE.get(url)
    if html is None:
        html, status, _fu, err = _http_get_text(sess, url, throttle_key="bnci", throttle_sec=0.4)
        if html is None:
            return [], f"bnci_page_err:status={status}:{err}"
        with _BNCI_CACHE_LOCK:
            _BNCI_HTML_CACHE[url] = html

    soup = BeautifulSoup(html, "lxml")
    assets: List[Dict[str, Any]] = []
    seen_u: Set[str] = set()
    # Find the heading or block mentioning rec_id (e.g. "(001-2014)") and collect links until next heading
    anchors = soup.find_all(["h1", "h2", "h3", "h4", "p", "div", "tr", "li"])
    target_block_links: List[str] = []
    for tag in anchors:
        txt = tag.get_text(" ", strip=True)
        if rec_id in txt and len(txt) < 4000:
            for a in tag.find_all("a", href=True):
                target_block_links.append(urllib.parse.urljoin(url, a["href"].strip()))
            # Also check following sibling table/div/p elements
            sib = tag.find_next_sibling()
            steps = 0
            while sib is not None and steps < 8:
                if sib.name in ("h1", "h2", "h3", "h4"):
                    break
                for a in sib.find_all("a", href=True):
                    target_block_links.append(urllib.parse.urljoin(url, a["href"].strip()))
                sib = sib.find_next_sibling()
                steps += 1
            if target_block_links:
                break

    # Also match direct lampx.tugraz.at/<rec_id>/ links anywhere in the page!
    for a in soup.find_all("a", href=True):
        abs_u = urllib.parse.urljoin(url, a["href"].strip())
        if f"/{rec_id}/" in abs_u:
            target_block_links.append(abs_u)

    for abs_u in target_block_links:
        if abs_u in seen_u:
            continue
        path_part = urllib.parse.urlparse(abs_u).path
        ext = _name_ext_lower(path_part)
        if ext in (".mat", ".gdf", ".edf", ".zip", ".tar.gz", ".vhdr", ".set"):
            seen_u.add(abs_u)
            fname = urllib.parse.unquote(path_part.rstrip("/").split("/")[-1])
            assets.append({"name": fname, "size": None, "url": abs_u})
        elif "zenodo.org/records/" in abs_u.lower() or "zenodo.org/record/" in abs_u.lower():
            m = re.search(r"zenodo\.org/records?/(\d+)", abs_u.lower())
            if m:
                z_assets, _ = _discover_zenodo({"portal_record_id": m.group(1)}, sess, notes)
                assets.extend(z_assets)
        elif "osf.io/" in abs_u.lower():
            m = re.search(r"osf\.io/([a-z0-9]{5})", abs_u.lower())
            if m:
                o_assets, _ = _discover_osf({"portal_record_id": m.group(1)}, sess, notes)
                assets.extend(o_assets)
        elif "doi.org/" in abs_u.lower():
            # Follow DOI redirect (e.g. 003-2026 might point to Zenodo/OSF/TUGraz repository)
            hp = http_head_probe(abs_u, timeout=25.0, session=sess)
            fu = hp.get("final_url") or ""
            zm = re.search(r"zenodo\.org/records?/(\d+)", fu.lower())
            om = re.search(r"osf\.io/([a-z0-9]{5})", fu.lower())
            if zm:
                z_assets, _ = _discover_zenodo({"portal_record_id": zm.group(1)}, sess, notes)
                assets.extend(z_assets)
            elif om:
                o_assets, _ = _discover_osf({"portal_record_id": om.group(1)}, sess, notes)
                assets.extend(o_assets)

    notes.append(f"bnci_discovered:{len(assets)}_assets")
    if not assets:
        return [], f"bnci_no_assets_found_for_{rec_id}"
    return assets, None


def _crawl_http_dir_index(
    base_url: str,
    sess: requests.Session,
    *,
    max_depth: int = 3,
    max_pages: int = 20,
    max_assets: int = 50,
    throttle_key: str = "http_dir",
) -> List[Dict[str, Any]]:
    """Crawl an Apache/Nginx/CNGB/GWDG HTML directory index cleanly."""
    assets: List[Dict[str, Any]] = []
    seen_pages: Set[str] = set()
    queue: List[Tuple[str, str, int]] = [(base_url.rstrip("/") + "/", "", 0)]
    while queue and len(seen_pages) < max_pages and len(assets) < max_assets:
        cur_url, prefix, depth = queue.pop(0)
        if cur_url in seen_pages:
            continue
        seen_pages.add(cur_url)
        html, status, final_url, err = _http_get_text(sess, cur_url, throttle_key=throttle_key, throttle_sec=0.25)
        if html is None:
            continue
        soup = BeautifulSoup(html, "lxml")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href or href.startswith(("?", "#", "mailto:", "javascript:")):
                continue
            if href in ("../", "./", "/") or ".." in href:
                continue
            abs_u = urllib.parse.urljoin(final_url, href)
            if not abs_u.startswith(base_url.rstrip("/")):
                continue
            rel = urllib.parse.unquote(abs_u[len(base_url.rstrip("/")) :].lstrip("/"))
            if href.endswith("/"):
                if depth < max_depth:
                    queue.append((abs_u, rel.rstrip("/"), depth + 1))
            else:
                ext = _name_ext_lower(rel)
                if ext not in SKIP_BINARY_EXTS:
                    assets.append({"name": rel, "size": None, "url": abs_u})
    return assets


def _discover_gigadb(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    rec_id = str(row.get("portal_record_id") or "").strip()
    assets: List[Dict[str, Any]] = []
    # 1. Try GigaDB public Wasabi S3 XML listing first (super fast & reliable!)
    s3_prefix = f"live/pub/10.5524/100001_101000/{rec_id}/"
    s3_list_url = f"https://s3.ap-northeast-1.wasabisys.com/gigadb-datasets?list-type=2&prefix={urllib.parse.quote(s3_prefix)}&max-keys=100"
    xml_txt, status, _, err = _http_get_text(sess, s3_list_url, throttle_key="gigadb", throttle_sec=0.3)
    if xml_txt and "<ListBucketResult" in xml_txt:
        try:
            root = ET.fromstring(xml_txt)
            ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
            for cont in root.findall("s3:Contents", ns) or root.findall(".//{*}Contents"):
                k_el = cont.find("s3:Key", ns)
                if k_el is None:
                    k_el = cont.find("{*}Key")
                s_el = cont.find("s3:Size", ns)
                if s_el is None:
                    s_el = cont.find("{*}Size")
                if k_el is not None and k_el.text:
                    key = k_el.text
                    sz = int(s_el.text) if (s_el is not None and s_el.text and s_el.text.isdigit()) else None
                    rel = key[len(s3_prefix) :] if key.startswith(s3_prefix) else key.split("/")[-1]
                    if rel and not rel.endswith("/"):
                        assets.append(
                            {
                                "name": rel,
                                "size": sz,
                                "url": f"https://s3.ap-northeast-1.wasabisys.com/gigadb-datasets/{urllib.parse.quote(key, safe='/')}",
                            }
                        )
        except Exception:
            pass
    # 2. Fallback to CNGB HTTPS mirror index from manifest direct_asset_urls
    if not assets:
        for base_u in row.get("direct_asset_urls") or []:
            found = _crawl_http_dir_index(base_u, sess, max_depth=2, max_pages=10, throttle_key="gigadb")
            if found:
                assets.extend(found)
                break
    notes.append(f"gigadb_listed:{len(assets)}_files")
    if not assets:
        return [], f"gigadb_no_assets_listed:{rec_id}"
    return assets, None


def _discover_github(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    repo = str(row.get("portal_record_id") or "").strip()  # owner/repo
    ref = str(row.get("github_ref") or "").strip()
    ds_id = str(row.get("dataset_id") or "")
    assets: List[Dict[str, Any]] = []

    # 1. Special handling for code-downloader / external-hosted repos:
    #    putemg_poznan (biolab-put/putemg-downloader) & nmt_scalp_eeg (dll-ncai/eeg_pre-diagnostic_screening)
    if ds_id == "putemg_poznan":
        # Official putemg-downloader uses Nextcloud share on chmura.put.poznan.pl (valid TLS!) while legacy biolab.put.poznan.pl has SSL mismatch.
        chmura_base = "https://chmura.put.poznan.pl/s/45NY5snj0U4tgQz"
        rec_url = f"{chmura_base}/download?path=%2F&files=records.txt"
        rec_txt, rst, _, rerr = _http_get_text(sess, rec_url, throttle_key="putemg", throttle_sec=0.35)
        if rec_txt:
            recs = [ln.strip() for ln in rec_txt.splitlines() if ln.strip() and not ln.strip().startswith("<")]
            notes.append(f"putemg_chmura_records_txt:{len(recs)}_records")
            for rec_name in recs[:4]:
                # Strip extension if present
                stem = re.sub(r"\.(hdf5|zip|csv|mp4)$", "", rec_name, flags=re.I)
                assets.append(
                    {
                        "name": f"Data-HDF5/{stem}.hdf5",
                        "size": None,
                        "url": f"{chmura_base}/download?path=%2FData-HDF5&files={urllib.parse.quote(stem + '.hdf5')}",
                    }
                )
            if assets:
                return assets, None
        notes.append(f"putemg_chmura_records_failed:st={rst}:{rerr}")
        return [], f"putemg_portal_blocked:legacy_ssl_mismatch_and_chmura_err:{rerr}"

    if ds_id == "nmt_scalp_eeg":
        # Fetch README to inspect official data download link
        readme_txt = None
        for branch in ("main", "master"):
            txt, st, _, _ = _http_get_text(sess, f"https://raw.githubusercontent.com/{repo}/{branch}/README.md", throttle_key="github_raw", throttle_sec=0.2)
            if txt:
                readme_txt = txt
                break
        if readme_txt:
            urls = re.findall(r"https?://[^\s'\"<>)\]]+", readme_txt)
            # Check for Zenodo/Figshare/OSF/direct EDF/NUST links
            for u in urls:
                ul = u.lower()
                if "zenodo.org/records/" in ul or "zenodo.org/record/" in ul:
                    m = re.search(r"zenodo\.org/records?/(\d+)", ul)
                    if m:
                        return _discover_zenodo({"portal_record_id": m.group(1)}, sess, notes)
                if "figshare.com" in ul:
                    m = re.search(r"/(\d{5,})", ul)
                    if m:
                        return _discover_figshare({"portal_record_id": m.group(1), "figshare_resource_type": "article"}, sess, notes)
                if "dll.seecs.nust.edu.pk" in ul or "nmt" in ul and ("download" in ul or ".zip" in ul or ".tar" in ul or ".edf" in ul):
                    hp = http_head_probe(u, timeout=25.0, session=sess)
                    notes.append(f"nmt_link_probe:{u}:status={hp.get('status_code')}:err={hp.get('error')}")
                    if hp.get("ok") and "text/html" not in (hp.get("content_type") or "").lower():
                        assets.append({"name": u.rstrip("/").split("/")[-1], "size": hp.get("content_length"), "url": u})
                    elif hp.get("ok") and "text/html" in (hp.get("content_type") or "").lower():
                        # Scrape page for direct download links
                        phtml, _, pfu, _ = _http_get_text(sess, u, throttle_key="nmt", throttle_sec=0.3)
                        if phtml:
                            psoup = BeautifulSoup(phtml, "lxml")
                            for a in psoup.find_all("a", href=True):
                                au = urllib.parse.urljoin(pfu, a["href"].strip())
                                if _name_ext_lower(urllib.parse.urlparse(au).path) in (".zip", ".tar.gz", ".edf"):
                                    assets.append({"name": au.split("/")[-1], "size": None, "url": au})
                            if not assets:
                                notes.append(f"nmt_html_page_requires_form_or_no_direct_zip:{pfu}")
                    else:
                        notes.append(f"nmt_portal_unreachable:{u}:{hp.get('error')}")
            if not assets:
                return [], "nmt_external_host_unreachable_or_form_gated"

    # 2. General GitHub repo data files (e.g. biopatrec/biopatrec Data_Repository, michidk/myo-dataset)
    # Try GitHub web-JSON tree FIRST (ZERO 60/hr API rate limit!), falling back to api.github.com if needed!
    branches = [ref] if ref else ["main", "master"]
    used_branch = branches[0]
    web_headers = {"Accept": "application/json"}
    for br in branches:
        queue = [""]
        visited = 0
        found_br: List[Dict[str, Any]] = []
        while queue and visited < 15 and len(found_br) < 30:
            sub = queue.pop(0)
            visited += 1
            page_u = f"https://github.com/{repo}/tree/{urllib.parse.quote(br)}" + (f"/{urllib.parse.quote(sub, safe='/')}" if sub else "")
            jd, st, err = _http_get_json(sess, page_u, headers=web_headers, throttle_key="github_web", throttle_sec=0.35)
            if not isinstance(jd, dict):
                if visited == 1:
                    break
                continue
            payload = jd.get("payload") or {}
            route = payload.get("codeViewTreeRoute") or payload.get("codeViewRepoRoute") or {}
            items = (route.get("tree") or {}).get("items") or []
            for it in items:
                ctype = it.get("contentType")
                ipath = it.get("path") or ""
                if ctype == "directory" and not ipath.startswith("."):
                    queue.append(ipath)
                elif ctype == "file":
                    ext = _name_ext_lower(ipath)
                    if ext in WAVEFORM_EXTS or ext in (".csv", ".tsv", ".yaml", ".yml", ".zip", ".tar.gz"):
                        raw_u = f"https://raw.githubusercontent.com/{repo}/{urllib.parse.quote(br)}/{urllib.parse.quote(ipath, safe='/')}"
                        found_br.append({"name": ipath, "size": None, "url": raw_u})
        if found_br:
            assets = found_br
            used_branch = br
            break

    if not assets:
        for br in branches:
            t_url = f"https://api.github.com/repos/{repo}/git/trees/{urllib.parse.quote(br)}?recursive=1"
            td, st, err = _http_get_json(sess, t_url, throttle_key="github_api", throttle_sec=0.4)
            if isinstance(td, dict) and isinstance(td.get("tree"), list):
                used_branch = br
                for item in td["tree"]:
                    if item.get("type") != "blob":
                        continue
                    ipath = item.get("path") or ""
                    ext = _name_ext_lower(ipath)
                    if ext in WAVEFORM_EXTS or ext in (".csv", ".tsv", ".yaml", ".yml", ".zip", ".tar.gz"):
                        raw_u = f"https://raw.githubusercontent.com/{repo}/{urllib.parse.quote(used_branch)}/{urllib.parse.quote(ipath, safe='/')}"
                        assets.append({"name": ipath, "size": item.get("size"), "url": raw_u})
                break
    if not assets:
        return [], f"github_tree_discovery_failed:{repo}"
    notes.append(f"github_tree_listed:{len(assets)}_data_files(branch={used_branch})")
    return assets, None


def _discover_generic_http(row: Dict[str, Any], sess: requests.Session, notes: List[str]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    ds_id = str(row.get("dataset_id") or "")
    url = str(row.get("primary_url") or "")

    # 1. Borealis Dataverse (CapnoBase TBME)
    if row.get("portal_sub_adapter") == "dataverse_api":
        doi = str(row.get("portal_record_id") or "doi:10.5683/SP2/NLB8IT")
        return _discover_dataverse([doi], "borealisdata.ca", sess, notes)

    # 2. MPI-LEMON (GWDG Apache HTTP index)
    if ds_id == "mpi_lemon":
        # Walk EEG_MPILMBB_LEMON/EEG_Raw_BIDS_ID/ or EEG_Preprocessed_BIDS_ID/ (prefer Raw BrainVision .vhdr/.eeg/.vmrk!)
        raw_base = url.rstrip("/") + "/EEG_MPILMBB_LEMON/EEG_Raw_BIDS_ID/"
        assets = _crawl_http_dir_index(raw_base, sess, max_depth=2, max_pages=8, max_assets=30, throttle_key="gwdg")
        if not assets:
            pre_base = url.rstrip("/") + "/EEG_MPILMBB_LEMON/EEG_Preprocessed_BIDS_ID/"
            assets = _crawl_http_dir_index(pre_base, sess, max_depth=2, max_pages=8, max_assets=30, throttle_key="gwdg")
        if not assets:
            assets = _crawl_http_dir_index(url.rstrip("/") + "/EEG_MPILMBB_LEMON/", sess, max_depth=2, max_pages=10, max_assets=30, throttle_key="gwdg")
        notes.append(f"gwdg_lemon_listed:{len(assets)}_files")
        return assets, (None if assets else "gwdg_lemon_no_eeg_files_found")

    # 3. G-Node GIN Schirrmeister2017 High-Gamma Dataset (HEAD works cleanly on GIN raw git-annex!)
    if ds_id == "gin_schirrmeister2017":
        assets: List[Dict[str, Any]] = []
        for split in ("test", "train"):
            for sub in ("1.edf", "2.edf"):
                raw_u = url.rstrip("/") + f"/raw/master/data/{split}/{sub}"
                hp = http_head_probe(raw_u, timeout=25.0, session=sess)
                if hp.get("ok") and (hp.get("content_length") or 0) > 10000:
                    assets.append({"name": f"data/{split}/{sub}", "size": int(hp["content_length"]), "url": raw_u})
        notes.append(f"gin_hgd_listed:{len(assets)}_edfs")
        return assets, (None if assets else "gin_hgd_probe_failed")

    # 4. NSRR coxfell2020 (check if public direct download or NSRR login-gated)
    if ds_id == "nsrr:coxfell2020":
        html, st, fu, err = _http_get_text(sess, url, throttle_key="nsrr", throttle_sec=0.35)
        if html is None:
            return [], f"nsrr_page_err:status={st}:{err}"
        soup = BeautifulSoup(html, "lxml")
        assets = []
        for a in soup.find_all("a", href=True):
            abs_u = urllib.parse.urljoin(fu, a["href"].strip())
            if _name_ext_lower(urllib.parse.urlparse(abs_u).path) in (".zip", ".edf", ".tar.gz"):
                assets.append({"name": abs_u.split("/")[-1], "size": None, "url": abs_u})
        # Also check /files tab
        if not assets:
            fhtml, fst, ffu, _ = _http_get_text(sess, url.rstrip("/") + "/files", throttle_key="nsrr", throttle_sec=0.35)
            if fhtml:
                fsoup = BeautifulSoup(fhtml, "lxml")
                for a in fsoup.find_all("a", href=True):
                    abs_u = urllib.parse.urljoin(ffu, a["href"].strip())
                    if _name_ext_lower(urllib.parse.urlparse(abs_u).path) in (".zip", ".edf"):
                        assets.append({"name": abs_u.split("/")[-1], "size": None, "url": abs_u})
                if not assets and ("sign in" in fhtml.lower() or "request access" in fhtml.lower() or "nsrr" in fhtml.lower()):
                    return [], f"nsrr_files_require_login_or_token(http={fst})"
        return assets, (None if assets else "nsrr_no_open_direct_file_links")

    # 5. UPF Bonn EEG (known asset missing live on UPF — verify honestly!)
    if ds_id == "upf_bonn_eeg":
        html, st, fu, err = _http_get_text(sess, url, throttle_key="upf", throttle_sec=0.35)
        if html is None:
            return [], f"upf_bonn_page_err:status={st}:{err}"
        soup = BeautifulSoup(html, "lxml")
        assets = []
        for a in soup.find_all("a", href=True):
            txt = a.get_text(" ", strip=True).lower()
            href = a["href"].strip()
            abs_u = urllib.parse.urljoin(fu, href)
            ext = _name_ext_lower(urllib.parse.urlparse(abs_u).path)
            if ext in (".zip", ".txt") and any(k in (txt + " " + href.lower()) for k in ("bonn", "2001", "z.zip", "o.zip", "n.zip", "f.zip", "s.zip", "andrzejak")):
                assets.append({"name": abs_u.split("/")[-1], "size": None, "url": abs_u})
        notes.append(f"upf_bonn_live_links:{len(assets)}")
        if not assets:
            return [], "upf_bonn_2001_asset_confirmed_missing_live_on_upf_page"
        return assets, None

    # 6. Generic HTML page link scraper (covers UPF Bern-Barcelona, ISRUC-Sleep, PASCAL Heart Sound, SWEC-ETHZ, TU Berlin x2!)
    html, st, fu, err = _http_get_text(sess, url, throttle_key="generic_http", throttle_sec=0.3)
    if html is None:
        return [], f"generic_http_err:status={status if 'status' in locals() else st}:{err}"
    soup = BeautifulSoup(html, "lxml")
    assets: List[Dict[str, Any]] = []
    seen_u: Set[str] = set()
    subpages: List[str] = []

    def _scan_soup(sp: BeautifulSoup, page_u: str) -> None:
        # Also follow open static license-agreement form actions (e.g. TU Berlin hBCI contactthanks.html)
        for frm in sp.find_all("form", action=True):
            act = frm["action"].strip()
            if act and act.endswith((".html", ".htm")) and not act.startswith(("http://", "https://", "mailto:")):
                abs_f = urllib.parse.urljoin(page_u, act)
                if abs_f not in seen_u:
                    seen_u.add(abs_f)
                    subpages.append(abs_f)
        for a in sp.find_all("a", href=True):
            href = a["href"].strip()
            if not href or href.startswith(("#", "mailto:", "javascript:")):
                continue
            abs_u = urllib.parse.urljoin(page_u, href)
            if abs_u in seen_u:
                continue
            p_path = urllib.parse.urlparse(abs_u).path
            ext = _name_ext_lower(p_path)
            if ext in (".zip", ".rar", ".tar.gz", ".tgz", ".mat", ".edf", ".bdf", ".rec", ".wav", ".csv", ".txt", ".vhdr", ".h5", ".hdf5"):
                seen_u.add(abs_u)
                fname = urllib.parse.unquote(p_path.rstrip("/").split("/")[-1])
                assets.append({"name": fname, "size": None, "url": abs_u})
            elif "drive.google.com/drive/folders/" in abs_u.lower():
                seen_u.add(abs_u)
                notes.append(f"external_google_drive_folder_only:{abs_u}")
            elif "zenodo.org/records/" in abs_u.lower() or "zenodo.org/record/" in abs_u.lower():
                m = re.search(r"zenodo\.org/records?/(\d+)", abs_u.lower())
                if m:
                    seen_u.add(abs_u)
                    za, _ = _discover_zenodo({"portal_record_id": m.group(1)}, sess, notes)
                    assets.extend(za)
            elif "depositonce.tu-berlin.de" in abs_u.lower() or "dx.doi.org/10.14279" in abs_u.lower():
                seen_u.add(abs_u)
                subpages.append(abs_u)
            else:
                txt = a.get_text(" ", strip=True).lower()
                if any(k in txt or k in href.lower() for k in ("download", "subgroup", "dataset", "data", "short-term", "long-term", "eeg", "nirs", "mat")):
                    # Same host subpage
                    if urllib.parse.urlparse(abs_u).netloc == urllib.parse.urlparse(page_u).netloc:
                        seen_u.add(abs_u)
                        subpages.append(abs_u)

    _scan_soup(soup, fu)
    # Follow up to 6 subpages (e.g. ISRUC-Sleep Subgroup I/II/III, SWEC-ETHZ patient list, TU Berlin DepositOnce)
    if not assets or ds_id in ("ext:isruc-sleep", "swec_ethz_longterm", "tu_berlin_shin2017_cog", "tu_berlin_shin2017_mi_ma"):
        for sp_u in subpages[:6]:
            if len(assets) >= 20:
                break
            shtml, sst, sfu, _ = _http_get_text(sess, sp_u, throttle_key="generic_http", throttle_sec=0.3)
            if shtml:
                _scan_soup(BeautifulSoup(shtml, "lxml"), sfu)

    notes.append(f"generic_http_scraped:{len(assets)}_assets")
    if not assets:
        # Note: if ISRUC-Sleep only points to a Google Drive folder (legacy dataset.isr.uc.pt unreachable), mark BLOCKED_NET_OR_PORTAL honestly
        if ds_id == "ext:isruc-sleep" and any("google_drive_folder" in n for n in notes):
            return [], "isruc_sleep_migrated_to_google_drive_folder_and_legacy_host_timeout"
        return [], f"generic_http_no_download_links:{fu}"
    return assets, None


# ---------------------------------------------------------------------------
# Per-Dataset Orchestrator
# ---------------------------------------------------------------------------


def probe_one_dataset(row: Dict[str, Any], sess: requests.Session) -> Dict[str, Any]:
    gid = str(row["global_id"])
    ds_id = str(row["dataset_id"])
    adapter = str(row.get("portal_adapter") or "generic_http")
    safe_ds_id = sanitize_id(gid, max_len=70)

    notes: List[str] = [f"adapter={adapter}"]
    plan_res: Optional[Dict[str, Any]] = None
    discover_err: Optional[str] = None
    extra_headers: Optional[Dict[str, str]] = None
    throttle_key: Optional[str] = adapter

    with SafeTempWorkspace("external", safe_ds_id, temp_root=TEMP_ROOT, min_free_gb=30.0) as ws:
        try:
            assets: List[Dict[str, Any]] = []
            if adapter == "zenodo_api":
                assets, discover_err = _discover_zenodo(row, sess, notes)
                throttle_key = "zenodo"
            elif adapter == "figshare_api":
                assets, discover_err = _discover_figshare(row, sess, notes)
                throttle_key = "figshare"
            elif adapter == "meta_s3":
                assets, discover_err = _discover_meta_s3(row, sess, notes)
                throttle_key = "meta_s3"
            elif adapter == "hf_dataset_api":
                assets, discover_err = _discover_hf_dataset(row, sess, notes)
                throttle_key = "huggingface"
            elif adapter == "osf_api":
                assets, discover_err = _discover_osf(row, sess, notes)
                throttle_key = "osf"
            elif adapter == "mendeley_api":
                assets, discover_err = _discover_mendeley(row, sess, notes)
                throttle_key = "mendeley"
            elif adapter == "uci_http":
                assets, discover_err = _discover_uci(row, sess, notes)
                throttle_key = "uci"
            elif adapter == "ninapro_http":
                assets, discover_err = _discover_ninapro(row, sess, notes)
                throttle_key = "ninapro"
            elif adapter == "bnci_http":
                assets, discover_err = _discover_bnci(row, sess, notes)
                throttle_key = "bnci"
            elif adapter == "gigadb_http":
                assets, discover_err = _discover_gigadb(row, sess, notes)
                throttle_key = "gigadb"
            elif adapter == "github_repo":
                assets, discover_err = _discover_github(row, sess, notes)
                throttle_key = "github"
            else:
                assets, discover_err = _discover_generic_http(row, sess, notes)
                throttle_key = "generic_http"

            if discover_err and not assets:
                notes.append(discover_err)
                is_empty = any(tok in discover_err.lower() for tok in ("missing_live", "no_download_links", "no_public_files", "no_assets_found"))
                plan_res = {
                    "live_status": "EMPTY_OR_NO_WAVEFORM" if is_empty else "BLOCKED_NET_OR_PORTAL",
                    "download_mode": "discovery_failed",
                    "files_attempted": 0,
                    "files_downloaded": 0,
                    "bytes_downloaded": 0,
                    "decoded_raw": [],
                    "decoded_compact": [],
                    "companion_raw": [],
                    "toc_summaries": [],
                }
            else:
                plan_res = _execute_asset_plan(
                    row,
                    assets,
                    ws,
                    sess,
                    notes=notes,
                    throttle_key=throttle_key,
                    extra_headers=extra_headers,
                )
        except DiskSpaceGuardError:
            raise
        except ArchiveSecurityError as exc:
            notes.append(f"archive_security_blocked:{exc}")
            plan_res = {
                "live_status": "FAIL_CORRUPT_OR_UNREADABLE",
                "download_mode": "archive_security_blocked",
                "files_attempted": 1,
                "files_downloaded": 0,
                "bytes_downloaded": 0,
                "decoded_raw": [],
                "decoded_compact": [],
                "companion_raw": [],
                "toc_summaries": [],
            }
        except Exception as exc:
            notes.append(f"unhandled_error:{type(exc).__name__}:{exc}")
            plan_res = {
                "live_status": "BLOCKED_NET_OR_PORTAL",
                "download_mode": "exception",
                "files_attempted": 0,
                "files_downloaded": 0,
                "bytes_downloaded": 0,
                "decoded_raw": [],
                "decoded_compact": [],
                "companion_raw": [],
                "toc_summaries": [],
            }

        # Compute Signal QC summary & strict L4 sync BEFORE workspace exits (all dicts already in memory)
        decoded_raw = plan_res["decoded_raw"]
        companion_raw = plan_res["companion_raw"]
        ok_sig = [d for d in decoded_raw if d.get("ok") and isinstance(d.get("signal_qc"), dict)]

        sig_qc_summary: Optional[Dict[str, Any]] = None
        if ok_sig:
            statuses = [d["signal_qc"].get("qc_status") for d in ok_sig]
            mods_union = sorted({m for d in ok_sig for m in (d.get("modalities_detected") or [])})
            sig_qc_summary = {
                "n_waveform_files_decoded_ok": len(ok_sig),
                "qc_statuses": statuses,
                "worst_qc_status": (
                    "unusable_empty_or_corrupt" if "unusable_empty_or_corrupt" in statuses
                    else "severe_artifacts" if "severe_artifacts" in statuses
                    else "minor_warnings" if "minor_warnings" in statuses
                    else "clean"
                ),
                "modalities_detected": mods_union,
                "max_nan_inf_frac": max((float(d["signal_qc"].get("nan_inf_frac") or 0.0) for d in ok_sig), default=0.0),
                "any_int24_sentinel": any(bool(d["signal_qc"].get("int24_min_sentinel_detected")) for d in ok_sig),
                "total_non_trivial_channels": sum(int(d["signal_qc"].get("non_trivial_channels_count") or 0) for d in ok_sig),
            }
            if plan_res["toc_summaries"]:
                sig_qc_summary["remote_archive_toc"] = plan_res["toc_summaries"]
        elif plan_res["toc_summaries"]:
            sig_qc_summary = {
                "n_waveform_files_decoded_ok": 0,
                "remote_archive_toc": plan_res["toc_summaries"],
            }

        l4_result = verify_l4_waveform_sync(decoded_raw) if decoded_raw else {
            "l4_verified": False,
            "verified_modalities": [],
            "timing_delta_sec": None,
            "overlap_sec": 0.0,
            "reason": "no_ok_decoded_items",
            "per_modality_qc": {},
        }

        comp_qc_summary: Optional[Dict[str, Any]] = None
        if companion_raw:
            ok_c = [c for c in companion_raw if c.get("ok")]
            comp_qc_summary = {
                "n_companions_decoded_ok": len(ok_c),
                "formats": sorted({str(c.get("format")) for c in ok_c}),
                "total_rows": sum(int(((c.get("metadata") or {}).get("tabular_qc") or {}).get("n_rows") or 0) for c in ok_c),
            }

    # --- Post-exit: SafeTempWorkspace has ALREADY deleted <LOCAL_TEMP_DIR>/mbs_verify_tmp/external/<id>/ ---
    cleanup = ws.cleanup_stats
    h_free = cleanup.get("h_free_gb_after")
    if h_free is None:
        h_free = check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=0.0)

    receipt: Dict[str, Any] = {
        "global_id": gid,
        "dataset_id": ds_id,
        "source_track": str(row.get("source_track") or "external"),
        "portal_adapter": adapter,
        "primary_url": str(row.get("primary_url") or ""),
        "live_status": str(plan_res["live_status"]),
        "verified_utc": utc_now_iso(),
        "download_mode": str(plan_res["download_mode"]),
        "files_attempted": int(plan_res["files_attempted"]),
        "files_downloaded": int(plan_res["files_downloaded"]),
        "bytes_downloaded": int(plan_res["bytes_downloaded"]),
        "peak_tmp_bytes": int(cleanup.get("peak_bytes") or 0),
        "decoded_files": plan_res["decoded_compact"],
        "signal_qc_summary": sig_qc_summary,
        "l4_sync_result": l4_result,
        "companion_qc_summary": comp_qc_summary,
        "tmp_cleanup_ok": bool(cleanup.get("deleted_ok")),
        "h_free_gb_after": float(h_free),
        "notes": notes,
    }
    return receipt


# ---------------------------------------------------------------------------
# Offline Self-Test (Zero External Network, Zero <LOCAL_TEMP_DIR>/ Touch!)
# ---------------------------------------------------------------------------


def run_self_test() -> int:
    import http.server
    import socketserver

    print("[self-test] Starting offline Track 2 unit & Range-ZIP extraction self-test...")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. Build a synthetic ZIP containing a real multimodal HDF5 + companion CSV
        h5_src = tmp / "sample_psg.h5"
        with h5py.File(str(h5_src), "w") as hf:
            t = np.linspace(0, 10, 2500, endpoint=False)
            g_eeg = hf.create_group("signals/eeg")
            g_eeg.attrs["fs"] = 250.0
            g_eeg.create_dataset("F3_M2", data=np.sin(2 * np.pi * 10 * t).astype(np.float32))
            g_ecg = hf.create_group("signals/ecg")
            g_ecg.attrs["fs"] = 250.0
            g_ecg.create_dataset("ECG", data=np.sin(2 * np.pi * 1.2 * t).astype(np.float32))
        csv_src = tmp / "subject_info.csv"
        csv_src.write_text("subject_id,age,sex\nS01,34,F\nS02,45,M\n", encoding="utf-8")

        zip_path = tmp / "giant_mock.zip"
        with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(h5_src, "cohort/S01/sample_psg.h5")
            zf.write(csv_src, "metadata/subject_info.csv")

        # 2. Serve synthetic ZIP over a local HTTP Range-capable server
        zip_bytes = zip_path.read_bytes()

        class RangeHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def do_HEAD(self) -> None:
                self.send_response(200)
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()

            def do_GET(self) -> None:
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):
                    s, e = rng[6:].split("-", 1)
                    si = int(s)
                    ei = int(e) if e else len(zip_bytes) - 1
                    chunk = zip_bytes[si : ei + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {si}-{ei}/{len(zip_bytes)}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                else:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(zip_bytes)))
                    self.end_headers()
                    self.wfile.write(zip_bytes)

        httpd = socketserver.TCPServer(("127.0.0.1", 0), RangeHandler)
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            sess = make_session()
            out_dir = tmp / "extracted"
            rz = remote_zip_inspect_and_extract(f"http://127.0.0.1:{port}/giant_mock.zip", out_dir, sess=sess)
            assert rz["ok"] and rz["toc_ok"], f"Range ZIP TOC failed: {rz}"
            assert len(rz["extracted"]) == 2, f"Expected 2 extracted files, got {len(rz['extracted'])}"
            h5_ex = [x["path"] for x in rz["extracted"] if str(x["path"]).endswith(".h5")][0]
            dec = decode_external_file(h5_ex, is_multimodal=True)
            assert dec["ok"], f"Multimodal H5 decode failed: {dec}"
            l4 = verify_l4_waveform_sync([dec])
            assert l4["l4_verified"] is True, f"Expected L4 verified on synthetic EEG+ECG H5, got {l4}"
            assert set(l4["verified_modalities"]) == {"EEG", "ECG"}

            # 3. Test compound HDF5 (Meta emg2pose layout)
            comp_h5 = tmp / "emg2pose_mock.hdf5"
            dt = np.dtype([("time", np.float64), ("emg", np.float32, (4,)), ("joint_angles", np.float32, (2,))])
            arr = np.zeros(1000, dtype=dt)
            arr["time"] = np.arange(1000) / 2000.0
            arr["emg"] = np.random.default_rng(42).normal(size=(1000, 4)).astype(np.float32)
            arr["joint_angles"] = np.random.default_rng(43).normal(size=(1000, 2)).astype(np.float32)
            with h5py.File(str(comp_h5), "w") as hf:
                hf.create_dataset("emg2pose/timeseries", data=arr)
            dec_c = decode_external_file(comp_h5, is_multimodal=True)
            assert dec_c["ok"] and dec_c["format"] == "HDF5_COMPOUND", f"Compound H5 failed: {dec_c}"
            assert abs(dec_c["sampling_rate_hz"] - 2000.0) < 1.0

            # 4. Test ARFF, TS, NPY, XLSX decoders
            npy_p = tmp / "eeg.npy"
            np.save(str(npy_p), np.random.default_rng(7).normal(size=(8, 500)).astype(np.float32))
            dec_n = decode_external_file(npy_p)
            assert dec_n["ok"] and dec_n["n_channels"] == 8

            ts_p = tmp / "ppg.ts"
            ts_p.write_text("@problemName test\n@data\n" + ",".join(str(math.sin(i * 0.1)) for i in range(60)) + ":1\n", encoding="utf-8")
            dec_ts = decode_external_file(ts_p)
            assert dec_ts["ok"] and dec_ts["n_samples"] == 60
        finally:
            httpd.shutdown()
            httpd.server_close()

    print("[self-test] ALL PASSED (exit 0)")
    return 0


# ---------------------------------------------------------------------------
# Main Runner
# ---------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Track 2 External Live Download & Decode Probe")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--receipts", type=Path, default=DEFAULT_RECEIPTS)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--only", type=str, default="", help="Comma-separated global_id or dataset_id filter")
    parser.add_argument("--retry-statuses", type=str, default="", help="Rewrite receipts by retrying entries with these statuses")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    rows = [json.loads(ln) for ln in args.manifest.read_text(encoding="utf-8").splitlines() if ln.strip()]
    only_set = {s.strip() for s in args.only.split(",") if s.strip()}
    retry_set = {s.strip() for s in args.retry_statuses.split(",") if s.strip()}

    # If --retry-statuses is provided, compact existing receipts dropping those statuses so they re-run cleanly!
    if retry_set and args.receipts.exists():
        existing = [json.loads(ln) for ln in args.receipts.read_text(encoding="utf-8").splitlines() if ln.strip()]
        kept = [
            r for r in existing
            if not (
                r.get("live_status") in retry_set
                and (not only_set or r.get("global_id") in only_set or r.get("dataset_id") in only_set)
            )
        ]
        tmp_rew = args.receipts.with_suffix(".jsonl.tmp")
        with tmp_rew.open("wb") as f:
            for r in kept:
                f.write((json.dumps(sanitize_for_json(r), ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        tmp_rew.replace(args.receipts)
        print(f"[track2] Retry filter kept {len(kept)}/{len(existing)} receipts; re-probing matching statuses={sorted(retry_set)}")

    store = ReceiptStore(args.receipts)
    done_ids = store.completed_ids()

    todo = []
    for r in rows:
        gid = r["global_id"]
        if only_set and gid not in only_set and r.get("dataset_id") not in only_set:
            continue
        if gid in done_ids:
            continue
        todo.append(r)

    free_start = check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
    print(f"[track2] Manifest={len(rows)} | AlreadyDone={len(done_ids)} | Todo={len(todo)} | Workers={args.workers} | H:_free={free_start:.2f} GB")

    if not todo:
        print("[track2] Nothing to run.")
    else:
        t_start = time.monotonic()
        completed_now = 0
        status_counts: collections.Counter[str] = collections.Counter()
        lock_print = threading.Lock()
        tls_sessions = threading.local()

        def _get_sess() -> requests.Session:
            s = getattr(tls_sessions, "sess", None)
            if s is None:
                s = make_session(pool_maxsize=8)
                tls_sessions.sess = s
            return s

        def _worker(r: Dict[str, Any]) -> Dict[str, Any]:
            rec = probe_one_dataset(r, _get_sess())
            store.append(rec)
            return rec

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {pool.submit(_worker, r): r for r in todo}
            for fut in concurrent.futures.as_completed(futs):
                r = futs[fut]
                try:
                    rec = fut.result()
                    completed_now += 1
                    status_counts[rec["live_status"]] += 1
                    l4_flag = "L4=YES" if (rec.get("l4_sync_result") or {}).get("l4_verified") else "L4=no"
                    with lock_print:
                        print(
                            f"[{store.count():02d}/{len(rows)}] {rec['global_id']} | "
                            f"{rec['live_status']} | mode={rec['download_mode']} | "
                            f"dl={rec['files_downloaded']}/{rec['files_attempted']} ({rec['bytes_downloaded'] / (1024*1024):.1f} MB) | "
                            f"{l4_flag} | clean={rec['tmp_cleanup_ok']} | H={rec['h_free_gb_after']:.1f}GB",
                            flush=True,
                        )
                except Exception as exc:
                    with lock_print:
                        print(f"[ERROR] {r['global_id']}: {type(exc).__name__}: {exc}", flush=True)
                    # Do NOT crash the whole thread pool; continue collecting remaining futures!
                    continue

        elapsed = time.monotonic() - t_start
        print(f"[track2] Run complete: {completed_now} datasets in {elapsed:.1f}s | statuses={dict(status_counts)}")

    # Final cleanup of empty track temp directory <LOCAL_TEMP_DIR>/mbs_verify_tmp/external/
    track_tmp = TEMP_ROOT / "external"
    if track_tmp.exists():
        leftovers = list(track_tmp.rglob("*"))
        if not leftovers:
            try:
                track_tmp.rmdir()
            except OSError:
                pass
        else:
            print(f"[WARN] Leftover items in {track_tmp}: {len(leftovers)}", flush=True)
            return 2

    print(f"[track2] Receipts total={store.count()}/{len(rows)} | track_tmp_exists={track_tmp.exists()} | H:_free={check_disk_free_gb('<LOCAL_TEMP_DIR>/', min_free_gb=0.0):.2f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
