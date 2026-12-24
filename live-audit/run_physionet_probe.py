# -*- coding: utf-8 -*-
"""Track 1 Live Download, Binary Decoding & H:-Drive Cleanup Audit for ALL PhysioNet open_direct Datasets.

Strict guarantees:
- Python: python, UTF-8 without BOM.
- Uses SafeTempWorkspace('physionet', safe_id) strictly under <LOCAL_TEMP_DIR>/mbs_verify_tmp/physionet/;
  EVERY dataset's downloaded files are deleted immediately before receipt flush, confirming
  tmp_cleanup_ok=True and h_free_gb_after >= 30 GB.
- Polite PhysioNet concurrency: 1..3 HTTP workers with exponential backoff & global 429 cooldown.
- Resume-safe via ReceiptStore(receipts/track1_physionet.jsonl).
- Supports --self-test (100% offline local HTTP mock server in tempfile.TemporaryDirectory()).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import html.parser
import io
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import requests

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import biosignal_decoders as bd
import probe_common as pc

DEFAULT_MANIFEST = SCRIPT_DIR / "manifests" / "track1_physionet.jsonl"
DEFAULT_OUT = SCRIPT_DIR / "receipts" / "track1_physionet.jsonl"

# Budget & Safety Caps
FULL_DATASET_MAX_GB = 0.25          # 250 MB declared threshold
FULL_DATASET_MAX_FILES = 60         # <= 60 files threshold
FULL_DATASET_HARD_BYTES = 300 * 1024 * 1024
STRAT_PER_FILE_CAP = 150 * 1024 * 1024
STRAT_FALLBACK_SINGLE_CAP = 350 * 1024 * 1024
STRAT_DATASET_CAP = 400 * 1024 * 1024
COMPANION_FILE_CAP = 50 * 1024 * 1024
PLAIN_TEXT_FULL_CAP = 25 * 1024 * 1024
PLAIN_TEXT_RANGE_PREFIX_BYTES = 4 * 1024 * 1024
SHA256SUMS_FULL_CAP = 20 * 1024 * 1024
RECORDS_FULL_CAP = 10 * 1024 * 1024

# Extension classifications
TIER1_BINARY_EXTS = {
    ".hea", ".edf", ".edf+", ".bdf", ".bdf+", ".rec",
    ".h5", ".hdf5", ".snirf", ".nwb", ".vital", ".wav", ".mat", ".gdf", ".fif", ".set", ".vhdr",
}
ARCHIVE_EXTS = {".zip", ".tar", ".tgz"}
TABULAR_EXTS = {".csv", ".tsv", ".txt", ".json", ".jsonl", ".parquet"}
NON_WAVEFORM_EXTS = {
    ".atr", ".qrs", ".ari", ".pu", ".pu0", ".pu1", ".q1c", ".apn", ".pwave", ".ecg",
    ".xws", ".seizures", ".st", ".event", ".st-", ".ann", ".hyp", ".score", ".scores",
    ".py", ".m", ".r", ".sh", ".c", ".h", ".cpp", ".java", ".ipynb", ".bat", ".ps1",
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".svg", ".tif", ".tiff", ".mp4", ".avi",
    ".html", ".htm", ".xml", ".md", ".rst", ".tex", ".docx", ".xlsx", ".xls", ".pptx",
    ".yml", ".yaml", ".cfg", ".ini", ".log", ".css", ".js", ".bib", ".doi",
}

NON_WAVEFORM_BASENAMES = {
    "sha256sums.txt", "records", "records-waveforms", "records-numerics", "records-clinical",
    "annotators", "license", "license.txt", "readme", "readme.txt", "readme.md",
    "index.html", "robots.txt", "checksums.txt", "md5sums.txt",
}

ANNOT_ONLY_NAME_RE = re.compile(
    r"(?:hypnogram|sleepscoring|scoring|arousal|annotation|annotations|events|markers|labels|seizure|summary|readme|license|checksum|sha256)",
    re.IGNORECASE,
)

COMPANION_NAME_RE = re.compile(
    r"(?:database|clinical|lab|labs|subject|patient|participant|demographic|metadata|meta|info|"
    r"machine_measurements|record_list|scp_statements|track_names|reference|grades|diagnos|"
    r"summary|cohort|outcome|questionnaire|phenotype|notes|report|records|readme|description|catalog|dictionary|header|survey)",
    re.IGNORECASE,
)

EMPATICA_STEMS = {
    "bvp": ("PPG", ["PPG_BVP"]),
    "eda": ("GSR_EDA", ["EDA"]),
    "temp": ("TEMP", ["TEMP"]),
    "acc": ("ACC_IMU", ["ACC_X", "ACC_Y", "ACC_Z"]),
    "hr": ("OTHER", ["EMP_DERIVED_HR"]),
}

MODALITY_SUFFIX_RE = re.compile(
    r"^(.+?)[_-](ecg|ppg|acc|imu|emg|eeg|eog|eda|gsr|bvp|resp|temp|pcg|abp|spo2|fnirs|force|hr|ibi|ppg\d*|ecg\d*)$",
    re.IGNORECASE,
)

QC_SEVERITY = {
    "clean": 0,
    "minor_warnings": 1,
    "severe_artifacts": 2,
    "unusable_empty_or_corrupt": 3,
}

# Global shared politeness gate (brief cooldown if PhysioNet returns 429/503)
_RATE_LOCK = threading.Lock()
_RATE_COOLDOWN_UNTIL = 0.0
_THREAD_LOCAL = threading.local()


def _get_session() -> requests.Session:
    sess = getattr(_THREAD_LOCAL, "session", None)
    if sess is None:
        sess = pc.make_session(
            user_agent="MultiBioSignal-LiveAudit/3.0-PhysioNet (academic-research; polite-2-3-workers)",
            pool_maxsize=8,
        )
        _THREAD_LOCAL.session = sess
    return sess


def _respect_cooldown() -> None:
    global _RATE_COOLDOWN_UNTIL
    with _RATE_LOCK:
        wait = _RATE_COOLDOWN_UNTIL - time.monotonic()
    if wait > 0:
        time.sleep(min(wait, 15.0))


def _signal_rate_limit(seconds: float = 3.0) -> None:
    global _RATE_COOLDOWN_UNTIL
    with _RATE_LOCK:
        _RATE_COOLDOWN_UNTIL = max(_RATE_COOLDOWN_UNTIL, time.monotonic() + seconds)


def _join_url(base_url: str, rel_path: str) -> str:
    clean = rel_path.replace("\\", "/").lstrip("/")
    encoded = urllib.parse.quote(clean, safe="/:@!$&'()*+,;=-._~")
    if not base_url.endswith("/"):
        base_url = base_url + "/"
    return base_url + encoded


def _norm_rel_path(p: str) -> str:
    s = p.strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    s = s.lstrip("/")
    return s


def _safe_local_rel(rel_path: str, max_path_len: int = 150) -> Path:
    """Turn a remote relative path into a Windows-safe relative path under workspace.

    Preserves exact basename (and sibling directory grouping for WFDB .hea/.dat resolution)
    while shortening excessively deep/long parent directories if needed.
    """
    norm = _norm_rel_path(rel_path)
    parts = [pt for pt in norm.split("/") if pt and pt not in (".", "..")]
    if not parts:
        parts = ["file.bin"]

    def _clean_part(pt: str, is_file: bool) -> str:
        # Remove Windows illegal filename chars <>:"|?* and trailing dots/spaces
        c = re.sub(r'[<>:"|?*\x00-\x1f]', "_", pt).rstrip(". ")
        if not c:
            c = "item"
        base_upper = c.upper().split(".")[0]
        if base_upper in pc._WIN_RESERVED_NAMES:
            c = f"f_{c}"
        if not is_file and len(c) > 48:
            c = f"{c[:38]}_{hashlib.sha1(pt.encode('utf-8')).hexdigest()[:8]}"
        return c

    cleaned = [
        _clean_part(pt, is_file=(i == len(parts) - 1))
        for i, pt in enumerate(parts)
    ]
    joined = "/".join(cleaned)
    if len(joined) > max_path_len and len(cleaned) > 1:
        parent_hash = hashlib.sha1("/".join(cleaned[:-1]).encode("utf-8")).hexdigest()[:12]
        cleaned = [f"d_{parent_hash}", cleaned[-1]]
    return Path(*cleaned)


class _HrefParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag.lower() == "a":
            for k, v in attrs:
                if k.lower() == "href" and v:
                    self.hrefs.append(v)


# ---------------------------------------------------------------------------
# HTTP Helpers (Polite Text/Range Fetch & Directory Listing)
# ---------------------------------------------------------------------------


def _fetch_text_bounded(
    url: str,
    sess: requests.Session,
    *,
    max_bytes: int = 10 * 1024 * 1024,
    timeout: float = 45.0,
    retries: int = 3,
    stratified_if_large: bool = False,
    head_first: bool = False,
) -> Dict[str, Any]:
    """Fetch a text manifest (SHA256SUMS.txt / RECORDS / HTML index) with size safety."""
    _respect_cooldown()
    cl: Optional[int] = None
    head: Dict[str, Any] = {}
    if head_first and stratified_if_large:
        head = pc.http_head_probe(url, timeout=min(timeout, 30.0), retries=2, session=sess)
        cl = head.get("content_length")
        if head.get("status_code") in (401, 403, 404, 410):
            return {
                "ok": False,
                "status_code": head.get("status_code"),
                "text": "",
                "truncated": False,
                "content_length": cl,
                "error": head.get("error") or f"HTTP {head.get('status_code')}",
            }

    # If file is larger than max_bytes and stratified_if_large=True, grab head + middle + tail slices!
    if stratified_if_large and cl is not None and cl > max_bytes:
        chunks: List[bytes] = []
        head_sz = min(2 * 1024 * 1024, max_bytes // 2)
        mid_sz = 512 * 1024
        tail_sz = 512 * 1024
        ranges = [(0, head_sz - 1)]
        if head.get("accept_ranges") == "bytes" and cl > head_sz + mid_sz + tail_sz:
            mid_start = max(head_sz, (cl // 2) - (mid_sz // 2))
            tail_start = max(mid_start + mid_sz, cl - tail_sz)
            ranges.append((mid_start, mid_start + mid_sz - 1))
            ranges.append((tail_start, cl - 1))

        for r_idx, (s, e) in enumerate(ranges):
            _respect_cooldown()
            for attempt in range(retries + 1):
                try:
                    resp = sess.get(url, headers={"Range": f"bytes={s}-{e}"}, timeout=timeout, allow_redirects=True)
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                        _signal_rate_limit(3.0 * (attempt + 1))
                        time.sleep(min(20.0, 1.5 * (2 ** attempt)))
                        continue
                    if resp.status_code in (200, 206):
                        raw = resp.content[: max_bytes]
                        lines = raw.splitlines()
                        # Drop partial edge lines on range slices
                        if r_idx > 0 and len(lines) > 1:
                            lines = lines[1:]
                        if e < cl - 1 and len(lines) > 1:
                            lines = lines[:-1]
                        chunks.append(b"\n".join(lines))
                    break
                except requests.RequestException:
                    if attempt < retries:
                        time.sleep(1.0 * (2 ** attempt))
        if chunks:
            text = b"\n".join(chunks).decode("utf-8", errors="replace")
            return {
                "ok": True,
                "status_code": 206,
                "text": text,
                "truncated": True,
                "content_length": cl,
                "error": None,
            }

    # Normal bounded streaming GET
    last_err = None
    last_status = head.get("status_code")
    for attempt in range(retries + 1):
        _respect_cooldown()
        try:
            with sess.get(url, stream=True, allow_redirects=True, timeout=timeout) as r:
                last_status = r.status_code
                if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                    _signal_rate_limit(3.0 * (attempt + 1))
                    time.sleep(min(20.0, 1.5 * (2 ** attempt)))
                    continue
                if r.status_code != 200:
                    return {
                        "ok": False,
                        "status_code": r.status_code,
                        "text": "",
                        "truncated": False,
                        "content_length": cl,
                        "error": f"HTTP {r.status_code}",
                    }
                buf = bytearray()
                truncated = False
                for chunk in r.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    if len(buf) + len(chunk) > max_bytes:
                        buf.extend(chunk[: max_bytes - len(buf)])
                        truncated = True
                        break
                    buf.extend(chunk)
                if truncated:
                    # Drop partial final line
                    nl = buf.rfind(b"\n")
                    if nl > 0:
                        del buf[nl:]
                text = bytes(buf).decode("utf-8", errors="replace")
                return {
                    "ok": True,
                    "status_code": 200,
                    "text": text,
                    "truncated": truncated,
                    "content_length": cl if cl is not None else len(buf),
                    "error": None,
                }
        except requests.RequestException as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(1.5 * (2 ** attempt))

    return {
        "ok": False,
        "status_code": last_status,
        "text": "",
        "truncated": False,
        "content_length": cl,
        "error": last_err or "fetch_failed",
    }


def _parse_sha256sums(text: str) -> Tuple[List[str], Dict[str, str]]:
    paths: List[str] = []
    sha_map: Dict[str, str] = {}
    seen: Set[str] = set()
    for ln in text.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", ln)
        if not m:
            continue
        digest = m.group(1).lower()
        rel = _norm_rel_path(m.group(2))
        if not rel or rel.endswith("/"):
            continue
        if rel not in seen:
            seen.add(rel)
            paths.append(rel)
        sha_map[rel] = digest
    return paths, sha_map


def _parse_records_lines(text: str, prefix: str = "") -> Tuple[List[str], List[str]]:
    """Return (file_or_rec_entries, subdir_entries) from a PhysioNet RECORDS file."""
    entries: List[str] = []
    subdirs: List[str] = []
    seen_e: Set[str] = set()
    seen_d: Set[str] = set()
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if prefix:
            full = _norm_rel_path(f"{prefix.rstrip('/')}/{s}")
        else:
            full = _norm_rel_path(s)
        if s.endswith("/"):
            d = full.rstrip("/") + "/"
            if d not in seen_d:
                seen_d.add(d)
                subdirs.append(d)
        else:
            if full not in seen_e:
                seen_e.add(full)
                entries.append(full)
    return entries, subdirs


def _stratified_pick(items: Sequence[Any], k: int) -> List[Any]:
    n = len(items)
    if n <= k:
        return list(items)
    if k <= 1:
        return [items[0]]
    idxs: List[int] = []
    for i in range(k):
        idx = int(round(i * (n - 1) / (k - 1)))
        if idx not in idxs:
            idxs.append(idx)
    return [items[i] for i in idxs]


def _crawl_html_dir(
    base_url: str,
    rel_dir: str,
    sess: requests.Session,
    *,
    depth: int = 0,
    max_depth: int = 3,
    max_subdirs_per_level: int = 3,
    notes: List[str],
) -> Tuple[List[str], Optional[int]]:
    url = _join_url(base_url, rel_dir) if rel_dir else base_url
    if not url.endswith("/"):
        url += "/"
    resp = _fetch_text_bounded(url, sess, max_bytes=2 * 1024 * 1024, timeout=30.0)
    if not resp["ok"]:
        return [], resp.get("status_code")

    parser = _HrefParser()
    parser.feed(resp["text"])
    files: List[str] = []
    subdirs: List[str] = []
    for href in parser.hrefs:
        h = href.strip()
        if not h or h.startswith(("?", "#", "/", "http://", "https://", "mailto:", "../")):
            continue
        if h in ("./", "../"):
            continue
        decoded = urllib.parse.unquote(h)
        full = _norm_rel_path(f"{rel_dir.rstrip('/')}/{decoded}" if rel_dir else decoded)
        if decoded.endswith("/"):
            d = full.rstrip("/") + "/"
            if d not in subdirs:
                subdirs.append(d)
        else:
            if full not in files:
                files.append(full)

    if depth < max_depth and subdirs:
        chosen_dirs = _stratified_pick(subdirs, max_subdirs_per_level)
        for sd in chosen_dirs:
            sub_files, _ = _crawl_html_dir(
                base_url,
                sd,
                sess,
                depth=depth + 1,
                max_depth=max_depth,
                max_subdirs_per_level=max_subdirs_per_level,
                notes=notes,
            )
            files.extend(sub_files)
    return files, 200


def discover_physionet_inventory(
    row: Dict[str, Any],
    sess: requests.Session,
    notes: List[str],
) -> Dict[str, Any]:
    """Discover real file inventory from SHA256SUMS.txt, RECORDS(-waveforms), and/or HTML index."""
    base_url = row["files_base_url"]
    if not base_url.endswith("/"):
        base_url += "/"
    sha_url = row.get("sha256sums_url") or _join_url(base_url, "SHA256SUMS.txt")
    rec_url = row.get("records_url") or _join_url(base_url, "RECORDS")

    all_paths: List[str] = []
    sha_map: Dict[str, str] = {}
    record_entries: List[str] = []
    sources_used: List[str] = []
    sha_complete = False
    http_errors: List[str] = []

    # 1. Try SHA256SUMS.txt (full if <= 20 MB, else stratified head/mid/tail!)
    storage_gb = row.get("storage_gb_declared")
    is_huge_dataset = (storage_gb is None) or (float(storage_gb) >= 20.0)
    sha_res = _fetch_text_bounded(
        sha_url,
        sess,
        max_bytes=SHA256SUMS_FULL_CAP,
        timeout=45.0,
        stratified_if_large=True,
        head_first=is_huge_dataset,
    )
    if sha_res["ok"]:
        paths_s, sha_map = _parse_sha256sums(sha_res["text"])
        if paths_s:
            all_paths = paths_s
            sha_complete = not sha_res["truncated"]
            sources_used.append("SHA256SUMS.txt" + ("(stratified)" if sha_res["truncated"] else "(complete)"))
            if sha_res["truncated"]:
                notes.append(
                    f"SHA256SUMS.txt_large_stratified:content_length={sha_res.get('content_length')},sampled_entries={len(paths_s)}"
                )
    else:
        http_errors.append(f"SHA256SUMS:{sha_res.get('error')}")

    # 2. Try RECORDS-waveforms (MIMIC) & RECORDS if SHA256SUMS.txt was missing, truncated, OR suspiciously tiny (<=10 files like cves!)
    slug_low = str(row.get("slug", "")).lower()
    if not sha_complete or len(all_paths) <= 10:
        rec_urls_to_try: List[Tuple[str, str]] = []
        if "mimic" in slug_low:
            rec_urls_to_try.append(("RECORDS-waveforms", _join_url(base_url, "RECORDS-waveforms")))
        rec_urls_to_try.append(("RECORDS", rec_url))

        for rec_label, rurl in rec_urls_to_try:
            r_res = _fetch_text_bounded(
                rurl,
                sess,
                max_bytes=RECORDS_FULL_CAP,
                timeout=30.0,
                stratified_if_large=True,
                head_first=is_huge_dataset,
            )
            if r_res["ok"]:
                entries, subdirs = _parse_records_lines(r_res["text"])
                # Recursively resolve nested subdir RECORDS (e.g. mimic3wdb / mimic4wdb / icentia11k / mimic-iv-ecg)
                depth = 0
                cur_subdirs = subdirs
                while not entries and cur_subdirs and depth < 3:
                    depth += 1
                    next_subdirs: List[str] = []
                    for sd in _stratified_pick(cur_subdirs, 3):
                        sub_r = _fetch_text_bounded(
                            _join_url(base_url, sd + "RECORDS"),
                            sess,
                            max_bytes=2 * 1024 * 1024,
                            timeout=30.0,
                            stratified_if_large=True,
                            head_first=False,
                        )
                        if sub_r["ok"]:
                            se, sds = _parse_records_lines(sub_r["text"], prefix=sd)
                            entries.extend(se)
                            next_subdirs.extend(sds)
                    cur_subdirs = next_subdirs
                if entries:
                    record_entries.extend(entries)
                    sources_used.append(rec_label + ("(stratified)" if r_res["truncated"] else ""))
                    if rec_label == "RECORDS-waveforms":
                        break
            else:
                http_errors.append(f"{rec_label}:{r_res.get('error')}")

    # Convert record_entries into concrete candidate paths and merge with all_paths
    seen_all = set(all_paths)
    for re_item in record_entries:
        ext = Path(re_item).suffix.lower()
        cand = re_item if ext else f"{re_item}.hea"
        if cand not in seen_all:
            seen_all.add(cand)
            all_paths.append(cand)

    # 3. HTML directory listing fallback if neither SHA256SUMS nor RECORDS found files (or to find root companions / incomplete SHA256SUMS like cves)
    if not all_paths or (len(all_paths) <= 10 and not record_entries):
        html_files, status = _crawl_html_dir(base_url, "", sess, max_depth=3, notes=notes)
        if html_files:
            for hf in html_files:
                if hf not in seen_all:
                    seen_all.add(hf)
                    all_paths.append(hf)
            sources_used.append("HTML_DIR_INDEX")
        else:
            http_errors.append(f"HTML_INDEX:HTTP_{status}")
    elif (not sha_complete or len(all_paths) <= 10) and not any(
        Path(p).suffix.lower() in (".csv", ".tsv", ".txt") and "/" not in p for p in all_paths
    ):
        # Quick root-only HTML check (depth 0) to pick up top-level companion tables on giant datasets
        root_files, status = _crawl_html_dir(base_url, "", sess, max_depth=0, notes=notes)
        if root_files:
            for rf in root_files:
                if rf not in seen_all:
                    seen_all.add(rf)
                    all_paths.append(rf)
            sources_used.append("HTML_ROOT_COMPANIONS")

    return {
        "ok": len(all_paths) > 0,
        "all_paths": all_paths,
        "sha_map": sha_map,
        "record_entries": record_entries,
        "sha_complete": sha_complete,
        "sources_used": sources_used,
        "http_errors": http_errors,
    }


# ---------------------------------------------------------------------------
# VitalDB .vital Binary Packet Decoder & Empatica/CSV Waveform Enhancement
# ---------------------------------------------------------------------------


def _read_vital_str(buf: bytes, pos: int) -> Tuple[str, int]:
    if pos + 4 > len(buf):
        return "", len(buf)
    slen = struct.unpack_from("<I", buf, pos)[0]
    pos += 4
    if slen > len(buf) - pos:
        slen = max(0, len(buf) - pos)
    s = buf[pos : pos + slen].decode("utf-8", errors="replace").strip("\x00")
    return s, pos + slen


_VITAL_REC_FMTS = {
    1: ("<f4", 4),
    2: ("<f8", 8),
    3: ("<i1", 1),
    4: ("<u1", 1),
    5: ("<i2", 2),
    6: ("<u2", 2),
    7: ("<i4", 4),
    8: ("<u4", 4),
}


def decode_vital_binary(path: Path) -> Dict[str, Any]:
    """Decode VitalDB .vital gzipped binary packet stream into real waveforms + signal_qc.

    Falls back gracefully to biosignal_decoders.decode_tabular_or_text (VITA magic + gzip check)
    if a file has non-standard packet framing.
    """
    base = bd.decode_tabular_or_text(path)
    if not base.get("ok"):
        return base

    try:
        tracks: Dict[int, Dict[str, Any]] = {}
        dev_names: Dict[int, str] = {}
        samples_by_tid: Dict[int, List[np.ndarray]] = {}
        times_by_tid: Dict[int, List[float]] = {}
        max_samples_per_track = 250000
        total_decomp_cap = 40 * 1024 * 1024
        bytes_read = 0

        with gzip.open(str(path), "rb") as gz:
            hdr10 = gz.read(10)
            if len(hdr10) < 10 or hdr10[:4] != b"VITA":
                return base
            hdr_extra_len = struct.unpack_from("<H", hdr10, 8)[0]
            _ = gz.read(hdr_extra_len)
            bytes_read = 10 + hdr_extra_len

            while bytes_read < total_decomp_cap:
                ph = gz.read(5)
                if len(ph) < 5:
                    break
                ptype, plen = struct.unpack("<BI", ph)
                if plen > 20 * 1024 * 1024:
                    break
                pdata = gz.read(plen)
                if len(pdata) < plen:
                    break
                bytes_read += 5 + plen

                if ptype == 9 and plen >= 8:  # DEVINFO
                    did = struct.unpack_from("<I", pdata, 0)[0]
                    tname, pos = _read_vital_str(pdata, 4)
                    dname, _ = _read_vital_str(pdata, pos)
                    dev_names[did] = dname or tname
                elif ptype == 0 and plen >= 30:  # TRKINFO
                    tid = struct.unpack_from("<H", pdata, 0)[0]
                    rectype = pdata[2]
                    recfmt = pdata[3]
                    tname, pos = _read_vital_str(pdata, 4)
                    unit, pos = _read_vital_str(pdata, pos)
                    if pos + 33 <= len(pdata):
                        _mind, _maxd, _col, srate, gain, offset = struct.unpack_from("<ffIfdd", pdata, pos)
                        pos += 32
                        _montype = pdata[pos]
                        pos += 1
                        did = struct.unpack_from("<I", pdata, pos)[0] if pos + 4 <= len(pdata) else 0
                        tracks[tid] = {
                            "tid": tid,
                            "rectype": rectype,
                            "recfmt": recfmt,
                            "name": tname,
                            "unit": unit,
                            "srate": float(srate),
                            "gain": float(gain) if gain != 0.0 else 1.0,
                            "offset": float(offset),
                            "did": did,
                        }
                elif ptype == 1 and plen >= 12:  # REC
                    infolen = struct.unpack_from("<H", pdata, 0)[0]
                    dt = struct.unpack_from("<d", pdata, 2)[0]
                    tid = struct.unpack_from("<H", pdata, 10)[0]
                    tr = tracks.get(tid)
                    if tr is None or tr["rectype"] != 1:  # Only WAV tracks
                        continue
                    fmt_spec = _VITAL_REC_FMTS.get(tr["recfmt"])
                    if fmt_spec is None:
                        continue
                    dt_str, item_sz = fmt_spec
                    pay_off = 2 + infolen
                    if pay_off + 4 > len(pdata):
                        continue
                    nsamp = struct.unpack_from("<I", pdata, pay_off)[0]
                    arr_off = pay_off + 4
                    arr_bytes = nsamp * item_sz
                    if nsamp == 0 or arr_off + arr_bytes > len(pdata):
                        continue
                    cur_list = samples_by_tid.setdefault(tid, [])
                    cur_count = sum(a.size for a in cur_list)
                    if cur_count < max_samples_per_track:
                        raw_arr = np.frombuffer(pdata[arr_off : arr_off + arr_bytes], dtype=dt_str).astype(np.float64)
                        phys = raw_arr * tr["gain"] + tr["offset"]
                        cur_list.append(phys)
                    times_by_tid.setdefault(tid, []).append(dt)

        # Build decoded arrays for all waveform tracks with data
        ch_names: List[str] = []
        ch_arrays: List[np.ndarray] = []
        ch_fs: List[Optional[float]] = []
        ch_dur: List[Optional[float]] = []
        for tid, chunks in samples_by_tid.items():
            if not chunks:
                continue
            tr = tracks[tid]
            arr = np.concatenate(chunks)
            if arr.size < 16:
                continue
            dev = dev_names.get(tr["did"], "")
            full_name = f"{dev}/{tr['name']}" if dev else tr["name"]
            fs = tr["srate"] if tr["srate"] > 0 else None
            ts = times_by_tid.get(tid) or []
            if len(ts) >= 2 and ts[-1] > ts[0]:
                dur = float(ts[-1] - ts[0]) + (chunks[-1].size / fs if fs else 0.0)
            elif fs:
                dur = float(arr.size / fs)
            else:
                dur = None
            ch_names.append(full_name)
            ch_arrays.append(arr)
            ch_fs.append(fs)
            ch_dur.append(dur)

        if not ch_arrays:
            base["warnings"].append("vital_no_wav_packets_in_prefix")
            return base

        qc = bd.compute_signal_qc(
            ch_arrays,
            ch_names,
            per_channel_fs=ch_fs,
            per_channel_duration=ch_dur,
        )
        valid_fs = [f for f in ch_fs if f is not None and f > 0]
        valid_durs = [d for d in ch_dur if d is not None and d > 0]
        base["format"] = "VITAL_WAVEFORM"
        base["n_channels"] = len(ch_names)
        base["channel_names"] = ch_names
        base["sampling_rate_hz"] = round(float(max(valid_fs)), 6) if valid_fs else None
        base["n_samples"] = int(max(a.size for a in ch_arrays))
        base["duration_sec"] = round(float(max(valid_durs)), 6) if valid_durs else None
        base["signal_qc"] = qc
        base["modalities_detected"] = sorted(
            {bd.classify_channel_modality(n) for n in ch_names} & bd.PHYSIOLOGICAL_MODALITIES
        )
        base["metadata"]["vital_tracks_total"] = len(tracks)
        base["metadata"]["vital_wav_tracks_decoded"] = len(ch_names)
        return base
    except Exception as exc:
        base["warnings"].append(f"vital_packet_parse_fallback:{type(exc).__name__}")
        return base


def _try_enhance_tabular_waveform(path: Path, dec: Dict[str, Any]) -> Dict[str, Any]:
    """If a CSV/TSV/TXT waveform file had no auto signal_qc (e.g. Empatica E4 or numeric TXT),
    genuinely parse its numeric waveform columns & run compute_signal_qc without fabricating metadata.
    """
    if not dec.get("ok") or dec.get("signal_qc") is not None:
        return dec

    low_name = path.name.lower()
    stem = path.stem.lower()
    if low_name.endswith(".gz"):
        stem = Path(path.stem).stem.lower()

    # 1. Empatica E4 CSV format: row 0 = Unix epoch (> 1e9), row 1 = sampling rate (Hz), rows 2+ = samples
    if stem in EMPATICA_STEMS and low_name.endswith((".csv", ".csv.gz")):
        try:
            opener = (lambda: gzip.open(str(path), "rt", encoding="utf-8-sig", errors="replace")) if low_name.endswith(".gz") else (lambda: path.open("r", encoding="utf-8-sig", errors="replace"))
            with opener() as f:
                reader = csv.reader(f)
                r0 = next(reader, None)
                r1 = next(reader, None)
                if r0 and r1:
                    t0 = float(r0[0].strip())
                    fs = float(r1[0].strip())
                    if 1.0e9 <= t0 <= 2.5e9 and 0.1 <= fs <= 2000.0:
                        rows_vals: List[List[float]] = []
                        n_cols = len(r0)
                        total_rows = 0
                        for row in reader:
                            if not row:
                                continue
                            total_rows += 1
                            if len(rows_vals) < 200000:
                                try:
                                    rows_vals.append([float(x.strip()) for x in row[:n_cols]])
                                except ValueError:
                                    continue
                        if len(rows_vals) >= 16:
                            arr = np.asarray(rows_vals, dtype=np.float64).T
                            _, default_names = EMPATICA_STEMS[stem]
                            ch_names = default_names[: arr.shape[0]]
                            if len(ch_names) < arr.shape[0]:
                                ch_names += [f"{stem.upper()}_{i+1}" for i in range(len(ch_names), arr.shape[0])]
                            dur = total_rows / fs
                            qc = bd.compute_signal_qc(
                                arr,
                                ch_names,
                                per_channel_fs=[fs] * arr.shape[0],
                                per_channel_duration=[dur] * arr.shape[0],
                            )
                            dec["format"] = "EMPATICA_E4_CSV"
                            dec["n_channels"] = arr.shape[0]
                            dec["channel_names"] = ch_names
                            dec["sampling_rate_hz"] = round(fs, 6)
                            dec["n_samples"] = total_rows
                            dec["duration_sec"] = round(dur, 6)
                            dec["signal_qc"] = qc
                            dec["modalities_detected"] = sorted(
                                {bd.classify_channel_modality(c) for c in ch_names} & bd.PHYSIOLOGICAL_MODALITIES
                            )
                            dec.setdefault("metadata", {})["empatica_start_epoch"] = t0
                            return dec
        except Exception:
            pass

    # 2. Generic numeric waveform CSV/TSV/TXT (e.g. Muse EEG CSV, fNIRS CSV, wearable TXT, plantar TXT)
    if low_name.endswith((".csv", ".tsv", ".csv.gz", ".tsv.gz", ".txt")):
        try:
            opener = (lambda: gzip.open(str(path), "rt", encoding="utf-8-sig", errors="replace")) if low_name.endswith(".gz") else (lambda: path.open("r", encoding="utf-8-sig", errors="replace"))
            lines_head: List[str] = []
            with opener() as f:
                for _ in range(6000):
                    ln = f.readline()
                    if not ln:
                        break
                    s = ln.strip()
                    if s and not s.lstrip('"').startswith(("#", "%")):
                        lines_head.append(s)
            if len(lines_head) < 32:
                return dec

            # Detect delimiter & parse cleanly via csv.reader when comma/tab/semicolon delimited
            sample_ln = lines_head[min(5, len(lines_head) - 1)]
            if "\t" in sample_ln:
                sep = "\t"
            elif "," in sample_ln:
                sep = ","
            elif ";" in sample_ln:
                sep = ";"
            else:
                sep = None  # whitespace

            def _split(ln: str) -> List[str]:
                if sep is not None:
                    return next(csv.reader([ln], delimiter=sep), [])
                return ln.split()

            first_toks = _split(lines_head[0])
            # Check whether first row is header or numeric data
            first_is_num = False
            try:
                [float(x) for x in first_toks if x.strip()]
                first_is_num = len(first_toks) >= 1
            except ValueError:
                first_is_num = False

            data_start = 0 if first_is_num else 1
            headers = [f"col_{i+1}" for i in range(len(first_toks))] if first_is_num else [t.strip().strip('"') for t in first_toks]
            n_cols = len(headers)
            if n_cols == 0 or n_cols > 512:
                return dec

            # Parse numeric matrix on up to 5000 rows
            col_vals: List[List[float]] = [[] for _ in range(n_cols)]
            valid_rows = 0
            for ln in lines_head[data_start:]:
                toks = _split(ln)
                if len(toks) < n_cols:
                    continue
                valid_rows += 1
                for ci in range(n_cols):
                    try:
                        col_vals[ci].append(float(toks[ci]))
                    except ValueError:
                        col_vals[ci].append(float("nan"))

            if valid_rows < 32:
                return dec

            # Identify time column & numeric signal columns (allow sparse multi-rate CSVs like iMotions >= 5% finite & >= 32 samples)
            time_col_idx: Optional[int] = None
            sig_indices: List[int] = []
            for ci, h in enumerate(headers):
                arr = np.asarray(col_vals[ci], dtype=np.float64)
                n_fin = int(np.count_nonzero(np.isfinite(arr)))
                fin_frac = float(n_fin / arr.size) if arr.size else 0.0
                if fin_frac < 0.05 or n_fin < 32:
                    continue
                hl = h.lower()
                if time_col_idx is None and (
                    hl in ("t", "time", "timestamp", "time_s", "time_sec", "seconds", "sec", "time [s]", "elapsed", "sample", "index")
                    or hl.startswith("time")
                ):
                    time_col_idx = ci
                    continue
                if hl in ("id", "subject", "label", "stage", "class", "event", "marker", "annotation", "epoch", "trial", "rownumber", "row"):
                    continue
                sig_indices.append(ci)

            if not sig_indices:
                return dec

            # Estimate fs from monotonic time column if available
            fs_est: Optional[float] = None
            if time_col_idx is not None:
                tv = np.asarray(col_vals[time_col_idx], dtype=np.float64)
                tv = tv[np.isfinite(tv)]
                diffs = np.diff(tv)
                diffs = diffs[diffs > 0]
                if diffs.size >= 10:
                    dt = float(np.median(diffs))
                    # Guard against millisecond timestamps vs seconds
                    if 1e-6 <= dt <= 10.0:
                        fs_est = 1.0 / dt
                    elif 10.0 < dt <= 5000.0 and "ms" in headers[time_col_idx].lower():
                        fs_est = 1000.0 / dt

            # If headerless, check if filename clearly indicates a physiological signal (for honest labeling)
            sig_names: List[str] = []
            for ci in sig_indices:
                h = headers[ci]
                if first_is_num and bd.classify_channel_modality(h) == "OTHER":
                    if bd.classify_channel_modality(stem) != "OTHER":
                        h = f"{stem}_{ci+1}"
                sig_names.append(h)

            arr_2d = np.vstack([np.asarray(col_vals[ci], dtype=np.float64) for ci in sig_indices])
            total_rows = int(dec.get("n_samples") or valid_rows)
            dur_est = (total_rows / fs_est) if (fs_est and fs_est > 0) else None
            qc = bd.compute_signal_qc(
                arr_2d,
                sig_names,
                per_channel_fs=[fs_est] * len(sig_names),
                per_channel_duration=[dur_est] * len(sig_names),
            )
            dec["signal_qc"] = qc
            dec["n_channels"] = len(sig_names)
            dec["channel_names"] = sig_names
            if fs_est is not None:
                dec["sampling_rate_hz"] = round(fs_est, 6)
            if dur_est is not None:
                dec["duration_sec"] = round(dur_est, 6)
            dec["modalities_detected"] = sorted(
                {bd.classify_channel_modality(c) for c in sig_names} & bd.PHYSIOLOGICAL_MODALITIES
            )
            dec.setdefault("warnings", []).append("numeric_tabular_waveform_parsed")
        except Exception:
            pass
    return dec


# ---------------------------------------------------------------------------
# Pure-Python RFC 9639 FLAC Decoder for WFDB Formats 508 / 516 / 524 (MIMIC-IV!)
# ---------------------------------------------------------------------------

_FLAC_SR_TABLE = {
    1: 88200, 2: 176400, 3: 192000, 4: 8000, 5: 16000, 6: 22050,
    7: 24000, 8: 32000, 9: 44100, 10: 48000, 11: 96000,
}
_FLAC_SS_TABLE = {1: 8, 2: 12, 4: 16, 5: 20, 6: 24, 7: 32}
_WFDB_FLAC_SENTINELS = {508: -128, 516: -32768, 524: bd.INT24_MIN}


class _BitReader:
    """Fast MSB-first bit reader over bytes for pure-Python FLAC frame decoding."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.nbytes = len(data)
        self.byte_pos = 0
        self.bit_buf = 0
        self.bit_cnt = 0

    def _fill(self, n: int) -> None:
        while self.bit_cnt < n:
            if self.byte_pos >= self.nbytes:
                raise EOFError("Unexpected EOF in FLAC bitstream")
            self.bit_buf = (self.bit_buf << 8) | self.data[self.byte_pos]
            self.byte_pos += 1
            self.bit_cnt += 8

    def read_bits(self, n: int) -> int:
        if n == 0:
            return 0
        self._fill(n)
        self.bit_cnt -= n
        val = (self.bit_buf >> self.bit_cnt) & ((1 << n) - 1)
        self.bit_buf &= (1 << self.bit_cnt) - 1
        return val

    def read_signed(self, n: int) -> int:
        v = self.read_bits(n)
        sign_bit = 1 << (n - 1)
        return v - (1 << n) if (v & sign_bit) else v

    def read_unary(self) -> int:
        cnt = 0
        while True:
            if self.bit_cnt == 0:
                if self.byte_pos >= self.nbytes:
                    raise EOFError("Unexpected EOF in FLAC unary")
                b = self.data[self.byte_pos]
                self.byte_pos += 1
                if b == 0:
                    cnt += 8
                    continue
                self.bit_buf = b
                self.bit_cnt = 8
            self.bit_cnt -= 1
            if (self.bit_buf >> self.bit_cnt) & 1:
                self.bit_buf &= (1 << self.bit_cnt) - 1
                return cnt
            self.bit_buf &= (1 << self.bit_cnt) - 1
            cnt += 1

    def align_byte(self) -> None:
        self.bit_cnt = 0
        self.bit_buf = 0

    def skip_bytes(self, n: int) -> None:
        self.align_byte()
        self.byte_pos += n
        if self.byte_pos > self.nbytes:
            raise EOFError("Unexpected EOF skipping bytes in FLAC")

    def remaining_bytes(self) -> int:
        return self.nbytes - self.byte_pos + (self.bit_cnt // 8)


def _decode_flac_residual(br: _BitReader, blocksize: int, order: int) -> List[int]:
    method = br.read_bits(2)
    if method not in (0, 1):
        raise ValueError(f"Unsupported FLAC residual coding method {method}")
    p_order = br.read_bits(4)
    n_parts = 1 << p_order
    param_bits = 4 if method == 0 else 5
    escape = (1 << param_bits) - 1
    out: List[int] = []
    part_base = blocksize >> p_order
    for p in range(n_parts):
        n_samp = (part_base - order) if p == 0 else part_base
        rparam = br.read_bits(param_bits)
        if rparam == escape:
            raw_bps = br.read_bits(5)
            if raw_bps == 0:
                out.extend([0] * n_samp)
            else:
                for _ in range(n_samp):
                    out.append(br.read_signed(raw_bps))
        else:
            for _ in range(n_samp):
                q = br.read_unary()
                rem = br.read_bits(rparam) if rparam else 0
                u = (q << rparam) | rem
                out.append((u >> 1) ^ -(u & 1))
    return out


def _decode_flac_subframe(br: _BitReader, blocksize: int, bps: int) -> np.ndarray:
    pad = br.read_bits(1)
    if pad != 0:
        raise ValueError("Invalid FLAC subframe zero-pad bit")
    stype = br.read_bits(6)
    wasted_flag = br.read_bits(1)
    wasted = (br.read_unary() + 1) if wasted_flag else 0
    eff_bps = bps - wasted
    if eff_bps <= 0:
        raise ValueError(f"Invalid effective FLAC bps={eff_bps}")

    if stype == 0:  # CONSTANT
        val = br.read_signed(eff_bps)
        s = np.full(blocksize, val, dtype=np.int64)
    elif stype == 1:  # VERBATIM
        s = np.array([br.read_signed(eff_bps) for _ in range(blocksize)], dtype=np.int64)
    elif 8 <= stype <= 12:  # FIXED
        order = stype - 8
        buf = [br.read_signed(eff_bps) for _ in range(order)]
        res = _decode_flac_residual(br, blocksize, order)
        if order == 0:
            buf = res
        elif order == 1:
            for r in res:
                buf.append(r + buf[-1])
        elif order == 2:
            for r in res:
                buf.append(r + (buf[-1] << 1) - buf[-2])
        elif order == 3:
            for r in res:
                buf.append(r + 3 * buf[-1] - 3 * buf[-2] + buf[-3])
        elif order == 4:
            for r in res:
                buf.append(r + 4 * buf[-1] - 6 * buf[-2] + 4 * buf[-3] - buf[-4])
        s = np.asarray(buf, dtype=np.int64)
    elif 32 <= stype <= 63:  # LPC
        order = stype - 31
        buf = [br.read_signed(eff_bps) for _ in range(order)]
        qlp_prec = br.read_bits(4) + 1
        qlp_shift = br.read_signed(5)
        coefs = [br.read_signed(qlp_prec) for _ in range(order)]
        res = _decode_flac_residual(br, blocksize, order)
        for r in res:
            acc = 0
            n_b = len(buf)
            for j in range(order):
                acc += coefs[j] * buf[n_b - 1 - j]
            pred = (acc >> qlp_shift) if qlp_shift >= 0 else (acc << (-qlp_shift))
            buf.append(r + pred)
        s = np.asarray(buf, dtype=np.int64)
    else:
        raise ValueError(f"Unsupported FLAC subframe type {stype}")

    if wasted > 0:
        s = s << wasted
    return s


def decode_flac_prefix_samples(path: Path, max_frames: int = 4) -> Dict[str, Any]:
    """Decode STREAMINFO + up to `max_frames` genuine lossless FLAC audio frames."""
    raw = path.read_bytes()
    if len(raw) < 42 or raw[:4] != b"fLaC":
        raise ValueError(f"Not a valid FLAC stream (magic={raw[:4]!r})")
    br = _BitReader(raw)
    br.skip_bytes(4)

    stream_sr = 0
    stream_ch = 0
    stream_bps = 0
    total_samples = 0
    found_si = False
    while True:
        bh = br.read_bits(8)
        is_last = (bh >> 7) & 1
        btype = bh & 0x7F
        blen = br.read_bits(24)
        if btype == 0 and blen >= 34:
            _min_bs = br.read_bits(16)
            _max_bs = br.read_bits(16)
            _min_fs = br.read_bits(24)
            _max_fs = br.read_bits(24)
            stream_sr = br.read_bits(20)
            stream_ch = br.read_bits(3) + 1
            stream_bps = br.read_bits(5) + 1
            total_samples = br.read_bits(36)
            br.skip_bytes(blen - 18)
            found_si = True
        else:
            br.skip_bytes(blen)
        if is_last:
            break

    if not found_si or stream_ch <= 0:
        raise ValueError("Missing FLAC STREAMINFO block")

    ch_chunks: List[List[np.ndarray]] = [[] for _ in range(stream_ch)]
    frames_decoded = 0
    while frames_decoded < max_frames and br.remaining_bytes() >= 6:
        sync = br.read_bits(14)
        if sync != 0x3FFE:
            break
        _res0 = br.read_bits(1)
        _blk_strat = br.read_bits(1)
        bs_code = br.read_bits(4)
        sr_code = br.read_bits(4)
        ch_assign = br.read_bits(4)
        ss_code = br.read_bits(3)
        _res1 = br.read_bits(1)

        # UTF-8 coded frame/sample number
        b0 = br.read_bits(8)
        if b0 >= 0x80:
            n_ones = 0
            mask = 0x80
            while b0 & mask:
                n_ones += 1
                mask >>= 1
            for _ in range(max(0, n_ones - 1)):
                br.read_bits(8)

        if bs_code == 1:
            bs = 192
        elif 2 <= bs_code <= 5:
            bs = 576 * (1 << (bs_code - 2))
        elif bs_code == 6:
            bs = br.read_bits(8) + 1
        elif bs_code == 7:
            bs = br.read_bits(16) + 1
        elif 8 <= bs_code <= 15:
            bs = 256 * (1 << (bs_code - 8))
        else:
            raise ValueError(f"Reserved FLAC blocksize code {bs_code}")

        if sr_code == 12:
            _ = br.read_bits(8)
        elif sr_code in (13, 14):
            _ = br.read_bits(16)

        bps = stream_bps if ss_code == 0 else _FLAC_SS_TABLE.get(ss_code, stream_bps)
        _crc8 = br.read_bits(8)

        if ch_assign <= 7:
            n_ch = ch_assign + 1
            sub_bps = [bps] * n_ch
        elif ch_assign in (8, 9, 10):
            n_ch = 2
            if ch_assign == 8:
                sub_bps = [bps, bps + 1]
            elif ch_assign == 9:
                sub_bps = [bps + 1, bps]
            else:
                sub_bps = [bps, bps + 1]
        else:
            raise ValueError(f"Invalid FLAC channel assignment {ch_assign}")

        subs = [_decode_flac_subframe(br, bs, sub_bps[c]) for c in range(n_ch)]
        if ch_assign == 8:  # left-side
            subs = [subs[0], subs[0] - subs[1]]
        elif ch_assign == 9:  # right-side
            subs = [subs[0] + subs[1], subs[1]]
        elif ch_assign == 10:  # mid-side
            side = subs[1]
            mid = (subs[0] << 1) | (side & 1)
            subs = [(mid + side) >> 1, (mid - side) >> 1]

        br.align_byte()
        _crc16 = br.read_bits(16)
        for c in range(min(n_ch, stream_ch)):
            ch_chunks[c].append(subs[c])
        frames_decoded += 1

    if frames_decoded == 0:
        raise ValueError("Zero FLAC audio frames decoded")
    return {
        "n_channels": stream_ch,
        "bps": stream_bps,
        "total_samples": total_samples,
        "frames_decoded": frames_decoded,
        "channels": [np.concatenate(c) for c in ch_chunks],
    }


def _decode_wfdb_flac_single(hea_path: Path) -> Dict[str, Any]:
    """Decode single-segment WFDB .hea backed by FLAC-compressed .dat (formats 508/516/524)."""
    res = bd._base_result(hea_path, "WFDB_FLAC")
    raw_text = hea_path.read_text(encoding="latin-1", errors="replace")
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        res["error"] = "Empty WFDB .hea"
        return res
    rec_toks = lines[0].split()
    n_signals = int(rec_toks[1])
    base_fs, _, _ = bd._parse_wfdb_freq(rec_toks[2]) if len(rec_toks) >= 3 else (250.0, None, None)
    decl_frames = int(rec_toks[3]) if len(rec_toks) >= 4 else 0

    signals: List[Dict[str, Any]] = []
    for i in range(n_signals):
        toks = lines[1 + i].split()
        dfn = toks[0]
        m_fmt = bd._RE_WFDB_FMT.match(toks[1])
        if not m_fmt:
            res["error"] = f"Invalid WFDB format token {toks[1]!r}"
            return res
        fmt = int(m_fmt.group(1))
        spp = int(m_fmt.group(2)) if m_fmt.group(2) else 1
        gain, baseline, units = 200.0, None, "mV"
        if len(toks) >= 3:
            m_g = bd._RE_WFDB_GAIN.match(toks[2])
            if m_g:
                gv = float(m_g.group(1))
                gain = 200.0 if gv == 0.0 else gv
                if m_g.group(2) is not None:
                    baseline = int(m_g.group(2))
                if m_g.group(3):
                    units = m_g.group(3)
        adc_zero = int(toks[4]) if len(toks) >= 5 else 0
        if baseline is None:
            baseline = adc_zero
        desc = " ".join(toks[8:]).strip() if len(toks) >= 9 else f"sig_{i}"
        signals.append({
            "index": i, "dat_file": dfn, "fmt": fmt, "spp": spp,
            "gain": gain, "baseline": baseline, "units": units, "description": desc,
        })

    file_groups: Dict[str, List[Dict[str, Any]]] = {}
    for s in signals:
        file_groups.setdefault(s["dat_file"], []).append(s)

    phys_by_idx: List[Optional[np.ndarray]] = [None] * n_signals
    dig_by_idx: List[Optional[np.ndarray]] = [None] * n_signals
    inferred_frames: List[int] = []

    for dfn, grp in file_groups.items():
        if dfn == "~":
            for s in grp:
                phys_by_idx[s["index"]] = np.full(max(1, decl_frames), np.nan, dtype=np.float64)
                dig_by_idx[s["index"]] = np.zeros(max(1, decl_frames), dtype=np.int32)
            continue
        dp = hea_path.parent / dfn
        if not dp.exists():
            res["error"] = f"Missing WFDB FLAC .dat file: {dfn}"
            return res
        fmt = grp[0]["fmt"]
        if fmt not in _WFDB_FLAC_SENTINELS:
            res["error"] = f"Unsupported WFDB FLAC format {fmt}"
            return res
        flac_out = decode_flac_prefix_samples(dp, max_frames=4)
        flac_chs = flac_out["channels"]
        # Map FLAC channels to signals in group (note: spp>1 signals pack multiple samples per frame or 1 ch/signal)
        if len(flac_chs) < len(grp):
            res["error"] = f"FLAC channel count {len(flac_chs)} < WFDB group signals {len(grp)} in {dfn}"
            return res
        sentinel = _WFDB_FLAC_SENTINELS[fmt]
        for g_i, s in enumerate(grp):
            dig = flac_chs[g_i]
            phys = (dig.astype(np.float64) - float(s["baseline"])) / float(s["gain"])
            phys[dig == sentinel] = np.nan
            dig_by_idx[s["index"]] = dig
            phys_by_idx[s["index"]] = phys
            if s["spp"] > 0 and flac_out["total_samples"] > 0:
                inferred_frames.append(flac_out["total_samples"] // s["spp"])

    total_frames = decl_frames if decl_frames > 0 else (min(inferred_frames) if inferred_frames else 0)
    dur = (total_frames / base_fs) if (base_fs > 0 and total_frames > 0) else None
    ch_names = [s["description"] for s in signals]
    per_ch_fs = [base_fs * s["spp"] for s in signals]
    phys_list = [a if a is not None else np.empty(0, dtype=np.float64) for a in phys_by_idx]
    dig_list = [a if a is not None else np.empty(0, dtype=np.int64) for a in dig_by_idx]
    qc = bd.compute_signal_qc(
        phys_list, ch_names, dig_data=dig_list,
        per_channel_fs=per_ch_fs, per_channel_duration=[dur] * n_signals,
    )
    res["ok"] = True
    res["format"] = "WFDB_FLAC_516"
    res["n_channels"] = n_signals
    res["channel_names"] = ch_names
    res["sampling_rate_hz"] = round(base_fs, 6)
    res["n_samples"] = int(total_frames)
    res["duration_sec"] = round(dur, 6) if dur is not None else None
    res["signal_qc"] = qc
    res["modalities_detected"] = sorted(
        {bd.classify_channel_modality(n) for n in ch_names} & bd.PHYSIOLOGICAL_MODALITIES
    )
    res["metadata"] = {"formats": [s["fmt"] for s in signals], "flac_pure_python_decoded": True}
    return res


def decode_wfdb_flac_fallback(hea_path: Path) -> Dict[str, Any]:
    """Decode single- or multi-segment WFDB records using FLAC formats 508/516/524."""
    deps = parse_wfdb_hea_dependencies(hea_path)
    if not deps.get("ok"):
        return bd._base_result(hea_path, "WFDB_FLAC", ok=False, error="Failed to parse WFDB .hea")
    if not deps["is_multi"]:
        return _decode_wfdb_flac_single(hea_path)

    res = bd._base_result(hea_path, "WFDB_MULTI_FLAC")
    raw_text = hea_path.read_text(encoding="latin-1", errors="replace")
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    rec_toks = lines[0].split()
    base_fs, _, _ = bd._parse_wfdb_freq(rec_toks[2]) if len(rec_toks) >= 3 else (250.0, None, None)
    decl_frames = int(rec_toks[3]) if len(rec_toks) >= 4 else 0

    seg_results: List[Dict[str, Any]] = []
    seg_errs: List[str] = []
    for seg_name, seg_len in deps["segments"]:
        seg_hea = hea_path.parent / f"{seg_name}.hea"
        if not seg_hea.exists():
            continue
        try:
            sub = _decode_wfdb_flac_single(seg_hea)
            if sub.get("ok"):
                seg_results.append({"segment": seg_name, "samples": seg_len, "decoded": sub})
            else:
                seg_errs.append(f"{seg_name}: {sub.get('error')}")
        except Exception as exc:
            seg_errs.append(f"{seg_name}: {type(exc).__name__}: {exc}")

    if not seg_results:
        res["error"] = f"All local WFDB FLAC segments failed: {'; '.join(seg_errs)}"
        return res

    best = max(
        seg_results,
        key=lambda sr: (
            len(sr["decoded"].get("modalities_detected") or []),
            (sr["decoded"].get("signal_qc") or {}).get("non_trivial_channels_count", 0),
        ),
    )
    prim = best["decoded"]
    total_samples = decl_frames if decl_frames > 0 else sum(sl for _, sl in deps["segments"])
    dur = (total_samples / base_fs) if (base_fs > 0 and total_samples > 0) else prim.get("duration_sec")
    res["ok"] = True
    res["n_channels"] = prim["n_channels"]
    res["channel_names"] = prim["channel_names"]
    res["sampling_rate_hz"] = round(base_fs, 6)
    res["n_samples"] = int(total_samples)
    res["duration_sec"] = round(dur, 6) if dur is not None else None
    res["signal_qc"] = prim["signal_qc"]
    res["modalities_detected"] = prim["modalities_detected"]
    res["warnings"].extend(seg_errs[:5])
    res["metadata"] = {"selected_segment": best["segment"], "flac_pure_python_decoded": True}
    return res


def _try_decode_horizontal_csv(path: Path) -> Optional[Dict[str, Any]]:
    """Fast-path decoder for transposed/horizontal time-series CSVs with >500 columns per row
    (e.g. propofol-anesthesia-dynamics S3_sigmaHR.csv with 257,527 comma-separated values on line 0!),
    avoiding pandas creating hundreds of thousands of DataFrame columns and locking the GIL.
    """
    low = path.name.lower()
    if not low.endswith((".csv", ".tsv", ".txt")):
        return None
    try:
        with path.open("rb") as f:
            head = f.read(131072)
        if not head:
            return None
        first_nl = head.find(b"\n")
        first_ln = head[:first_nl] if first_nl != -1 else head
        n_commas = first_ln.count(b",")
        n_tabs = first_ln.count(b"\t")
        if max(n_commas, n_tabs) <= 500:
            return None

        sep = "," if n_commas >= n_tabs else "\t"
        res = bd._base_result(path, "HORIZONTAL_CSV_WAVEFORM")
        rows_arrays: List[np.ndarray] = []
        ch_names: List[str] = []
        stem = path.stem
        with path.open("r", encoding="utf-8-sig", errors="replace") as tf:
            for r_idx, raw_ln in enumerate(tf):
                if r_idx >= 64:
                    break
                s = raw_ln.strip()
                if not s:
                    continue
                # Fast vectorized parse via pandas/numpy or split (handle 'NaN' cleanly)
                toks = s.split(sep)
                vals: List[float] = []
                # Skip optional leading label token if non-numeric
                start_i = 0
                lbl = f"{stem}_ch{r_idx + 1}"
                try:
                    float(toks[0])
                except ValueError:
                    if toks[0].strip().lower() not in ("nan", "na", "n/a", "inf", "-inf", ""):
                        lbl = toks[0].strip()
                        start_i = 1
                limit_toks = toks[start_i : start_i + 200000]
                for tk in limit_toks:
                    tks = tk.strip()
                    if not tks or tks.lower() in ("nan", "na", "n/a", "null"):
                        vals.append(float("nan"))
                    else:
                        try:
                            vals.append(float(tks))
                        except ValueError:
                            vals.append(float("nan"))
                if len(vals) >= 16:
                    rows_arrays.append(np.asarray(vals, dtype=np.float64))
                    ch_names.append(lbl)

        if not rows_arrays:
            res["error"] = "Horizontal CSV contained no numeric waveform rows"
            return res

        qc = bd.compute_signal_qc(rows_arrays, ch_names)
        res["ok"] = True
        res["n_channels"] = len(rows_arrays)
        res["channel_names"] = ch_names
        res["n_samples"] = int(max(a.size for a in rows_arrays))
        res["signal_qc"] = qc
        res["modalities_detected"] = sorted(
            {bd.classify_channel_modality(c) for c in ch_names} & bd.PHYSIOLOGICAL_MODALITIES
        )
        res["warnings"].append("horizontal_transposed_csv_fast_parsed")
        res["metadata"] = {
            "tabular_qc": {
                "encoding": "utf-8",
                "n_rows": len(rows_arrays),
                "n_cols": int(max(a.size for a in rows_arrays)),
                "column_names": ch_names[:20],
                "missingness_rate": qc.get("nan_inf_frac"),
            }
        }
        return res
    except Exception:
        return None


def _classify_physionet_channel(
    ch_name: str,
    unit: str = "",
    all_ch_names: Sequence[str] = (),
) -> str:
    """PhysioNet domain- and unit-aware channel modality refinement (preventing known regex collisions
    without modifying shared biosignal_decoders.py):
    - sample_times_* / EMP_DERIVED_HR -> OTHER (not ECG)
    - chest_ecg / *ecg* (non-timestamp) -> ECG (overrides RESP 'chest')
    - patch_ACC_lat / *acc*/*gyro*/*imu* -> ACC_IMU (overrides EMG 'lat')
    - Abdomen_1..N with voltage unit (mV/uV/V) -> ECG (fetal ECG in nifeadb, not RESP)
    - o2 with gas pressure unit (mmHg/kPa/%) or alongside co2/flow_rate -> RESP (not occipital EEG O2)
    - RHC_pressure -> ABP_BP
    """
    raw = (ch_name or "").strip()
    low = raw.lower()
    u_low = (unit or "").strip().lower()
    all_low = {str(x).strip().lower() for x in all_ch_names}

    # 1. Explicit non-physiological timestamps / Empatica PPG-derived HR
    if (
        low == "emp_derived_hr"
        or "sample_time" in low
        or "sample_times" in low
        or low.startswith(("time_for_", "timestamp"))
    ):
        return "OTHER"

    # 2. Explicit ECG/EKG before RESP/chest (e.g. wrist_ppg_exercise 'chest_ecg')
    if re.search(r"(?:^|[_\s\-/])(ecg|ekg)(?:$|[_\s\-/\d])", low):
        return "ECG"

    # 3. Explicit ACC/GYRO/IMU before EMG 'lat' (e.g. scg-rhc 'patch_ACC_lat')
    if re.search(r"(?:^|[_\s\-/])(acc(?:el\w*)?|gyro\w*|imu\w*)(?:$|[_\s\-/\d])", low):
        return "ACC_IMU"

    # 4. Maternal abdominal fetal ECG leads (e.g. nifeadb 'Abdomen_1..5' in mV/uV/V)
    if re.match(r"^abdomen[_\s\-]?\d+$", low) and (
        u_low in ("mv", "uv", "µv", "v")
        or ("ecg" in all_low and not any(k in all_low for k in ("thorax", "chest", "airflow", "flow", "resp")))
    ):
        return "ECG"

    # 5. Respiratory expired O2 gas pressure (e.g. cves 'o2' in mmHg alongside 'co2'/'flow_rate')
    if low == "o2" and (
        u_low in ("mmhg", "kpa", "%", "torr", "pct")
        or any(k in all_low for k in ("co2", "etco2", "flow_rate", "thermst", "airflow"))
    ):
        return "RESP"

    # 6. Right-heart catheter blood pressure (scg-rhc 'RHC_pressure')
    if "rhc_pressure" in low:
        return "ABP_BP"

    return bd.classify_channel_modality(raw)


def _apply_physionet_modality_corrections(dec: Dict[str, Any]) -> Dict[str, Any]:
    """Apply unit- and context-aware PhysioNet channel modality refinement to a decoded result."""
    if not isinstance(dec, dict) or not dec.get("ok"):
        return dec
    qc = dec.get("signal_qc")
    if not isinstance(qc, dict):
        return dec
    per_ch = qc.get("per_channel")
    if not isinstance(per_ch, list) or not per_ch:
        return dec

    meta = dec.get("metadata") or {}
    units = meta.get("units") or meta.get("phys_dims") or []
    all_names = [str(ch.get("name", "")) for ch in per_ch]
    new_mods: Set[str] = set()
    changed = False

    for idx, ch in enumerate(per_ch):
        ch_name = str(ch.get("name", ""))
        u = str(units[idx]) if idx < len(units) else ""
        refined = _classify_physionet_channel(ch_name, u, all_names)
        if ch.get("modality") != refined:
            ch["modality"] = refined
            changed = True
        if refined in bd.PHYSIOLOGICAL_MODALITIES:
            new_mods.add(refined)

    if changed:
        dec["modalities_detected"] = sorted(new_mods)
    return dec


def decode_downloaded_file(path: Path, role: str) -> Dict[str, Any]:
    """Decode any downloaded PhysioNet waveform or companion file."""
    low = path.name.lower()
    if low.endswith(".vital"):
        return _apply_physionet_modality_corrections(decode_vital_binary(path))
    if role == "companion" and path.suffix == "":
        return bd.decode_tabular_or_text(path)
    # Guard against horizontal/transposed CSVs with >500 columns per row (e.g. 257k-sample single-row CSV)
    horiz = _try_decode_horizontal_csv(path)
    if horiz is not None:
        return _apply_physionet_modality_corrections(horiz)
    dec = bd.decode_any(path)
    if not dec.get("ok") and low.endswith(".hea"):
        err_s = str(dec.get("error") or "")
        # Fallback A: WFDB FLAC formats 508/516/524 (e.g. MIMIC-IV Waveform Database!)
        if any(f"format {code}" in err_s for code in ("508", "516", "524")):
            try:
                flac_dec = decode_wfdb_flac_fallback(path)
                if flac_dec.get("ok"):
                    return _apply_physionet_modality_corrections(flac_dec)
            except Exception as exc:
                dec["error"] = f"{err_s} (FLAC fallback err: {exc})"
        # Fallback B: .hea references .mat and WFDB decode failed -> inspect sibling .mat directly
        sib_mat = path.with_suffix(".mat")
        if sib_mat.exists():
            mat_dec = bd.decode_mat(sib_mat)
            if mat_dec.get("ok"):
                mat_dec.setdefault("warnings", []).append(f"wfdb_hea_failed_fallback_mat:{dec.get('error')}")
                return _apply_physionet_modality_corrections(mat_dec)
    if role == "waveform":
        dec = _try_enhance_tabular_waveform(path, dec)
    return _apply_physionet_modality_corrections(dec)


# ---------------------------------------------------------------------------
# WFDB Header Inspector (Pre-download .hea -> exact .dat/.mat/segments!)
# ---------------------------------------------------------------------------


def parse_wfdb_hea_dependencies(hea_path: Path) -> Dict[str, Any]:
    """Inspect a downloaded .hea file to discover its exact companion files."""
    raw = hea_path.read_text(encoding="latin-1", errors="replace")
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return {"ok": False, "is_multi": False, "dat_files": [], "layout_seg": None, "segments": [], "n_signals": 0}
    rec_toks = lines[0].split()
    if len(rec_toks) < 2:
        return {"ok": False, "is_multi": False, "dat_files": [], "layout_seg": None, "segments": [], "n_signals": 0}

    rec_field = rec_toks[0]
    try:
        n_signals = int(rec_toks[1])
    except ValueError:
        n_signals = 0

    if "/" in rec_field:
        _, nseg_s = rec_field.split("/", 1)
        try:
            n_segs = int(nseg_s)
        except ValueError:
            n_segs = len(lines) - 1
        layout_seg = None
        segments: List[Tuple[str, int]] = []
        for s_ln in lines[1 : 1 + n_segs]:
            st = s_ln.split()
            if len(st) < 2:
                continue
            sname = st[0]
            try:
                slen = int(st[1])
            except ValueError:
                continue
            if sname == "~":
                continue
            if slen == 0:
                layout_seg = sname
            elif slen > 0:
                segments.append((sname, slen))
        return {
            "ok": True,
            "is_multi": True,
            "dat_files": [],
            "layout_seg": layout_seg,
            "segments": segments,
            "n_signals": n_signals,
        }

    # Single-segment WFDB: collect unique non-'~' data files (column 0)
    dat_files: List[str] = []
    seen: Set[str] = set()
    ch_descs: List[str] = []
    for s_ln in lines[1 : 1 + max(n_signals, 0)]:
        st = s_ln.split()
        if not st:
            continue
        dfn = st[0]
        if dfn != "~" and dfn not in seen:
            seen.add(dfn)
            dat_files.append(dfn)
        if len(st) >= 9:
            ch_descs.append(" ".join(st[8:]))
    return {
        "ok": True,
        "is_multi": False,
        "dat_files": dat_files,
        "layout_seg": None,
        "segments": [],
        "n_signals": n_signals,
        "ch_descs": ch_descs,
    }


# ---------------------------------------------------------------------------
# Candidate Classification & Stratified Selection
# ---------------------------------------------------------------------------


def _file_ext(rel_path: str) -> str:
    low = rel_path.lower()
    if low.endswith(".csv.gz"):
        return ".csv.gz"
    if low.endswith(".tsv.gz"):
        return ".tsv.gz"
    if low.endswith(".jsonl.gz"):
        return ".jsonl.gz"
    if low.endswith(".tar.gz"):
        return ".tar.gz"
    return Path(low).suffix


def _subject_group_key(rel_path: str) -> str:
    """Deterministic subject/recording grouping key for stratified sampling."""
    parts = rel_path.split("/")
    if len(parts) >= 2:
        # Use deepest meaningful subject directory (e.g. chb01, p00001, S001, 100001, training-a/a0001)
        if len(parts) >= 3:
            return f"{parts[0]}/{parts[1]}"
        return parts[0]
    stem = Path(parts[-1]).stem
    m = MODALITY_SUFFIX_RE.match(stem)
    if m:
        return m.group(1)
    # Strip trailing run/segment suffixes like _01, -02
    m2 = re.match(r"^([A-Za-z0-9]+?)[_-]\d+$", stem)
    if m2:
        return m2.group(1)
    return stem


def _classify_inventory_files(all_paths: Sequence[str], row: Dict[str, Any]) -> Dict[str, List[str]]:
    """Split inventory paths into waveform candidates (Tier1/Archive/Tabular) and companion tables."""
    tier1_hea: List[str] = []
    tier1_other: List[str] = []
    archives: List[str] = []
    tabular_waveforms: List[str] = []
    companions: List[str] = []

    all_set = set(all_paths)
    hea_stems = {p[:-4] for p in all_paths if p.lower().endswith(".hea")}
    # Track which .hea files are numeric-only (*n.hea) or layout (*_layout.hea) or segment (*_0001.hea)
    slug_low = str(row.get("slug", "")).lower()

    for p in all_paths:
        base = Path(p).name.lower()
        if base in NON_WAVEFORM_BASENAMES:
            if base == "records":
                companions.append(p)
            continue
        ext = _file_ext(p)
        if ext in NON_WAVEFORM_EXTS:
            continue

        # 1. WFDB .hea
        if ext == ".hea":
            stem_low = Path(p).stem.lower()
            if stem_low.endswith("_layout"):
                continue
            # In MIMIC multi-segment dirs, skip segment headers like 3000003_0001.hea if parent 3000003.hea exists
            m_seg = re.match(r"^(.+)_\d{4}$", p[:-4])
            if m_seg and m_seg.group(1) in hea_stems:
                continue
            tier1_hea.append(p)
            continue

        # Skip raw .dat (pulled via .hea!)
        if ext == ".dat":
            continue

        # 2. Other Tier 1 binary waveforms
        if ext in TIER1_BINARY_EXTS:
            if ext == ".mat":
                # Skip .mat that belongs to a .hea (pulled via .hea!) or *-arousal.mat label files
                if p[:-4] in hea_stems:
                    continue
                if ANNOT_ONLY_NAME_RE.search(base):
                    continue
            if ext in (".edf", ".edf+", ".bdf", ".bdf+", ".rec"):
                if ANNOT_ONLY_NAME_RE.search(base):
                    continue
            tier1_other.append(p)
            continue

        # 3. Archives
        if ext in ARCHIVE_EXTS or ext == ".tar.gz":
            archives.append(p)
            continue

        # 4. CSV / TSV / TXT / JSON / Parquet -> distinguish companion metadata vs waveform data
        if ext in TABULAR_EXTS or ext in (".csv.gz", ".tsv.gz", ".jsonl.gz"):
            is_root = "/" not in p
            stem_low = Path(p).stem.lower()
            if stem_low in EMPATICA_STEMS:
                tabular_waveforms.append(p)
            elif COMPANION_NAME_RE.search(base) and (is_root or "meta" in p.lower() or "info" in p.lower()):
                companions.append(p)
            elif is_root and ext in (".csv", ".tsv", ".txt", ".json") and ("mimic" in slug_low or "ptb" in slug_low or "vital" in slug_low):
                companions.append(p)
            else:
                # Could be either a waveform CSV/TXT (especially in subdirs) or a companion table
                if not is_root:
                    tabular_waveforms.append(p)
                else:
                    # Root CSV/TXT: treat as companion if small/metadata-like, else also candidate waveform
                    if COMPANION_NAME_RE.search(base) or base.endswith(("_list.csv", "_info.csv", "_labels.csv")):
                        companions.append(p)
                    else:
                        tabular_waveforms.append(p)

    # For MIMIC-style WFDB datasets, prioritize non-'n' waveform headers over '*n.hea' numerics!
    if tier1_hea:
        non_num_hea = [p for p in tier1_hea if not re.search(r"\dn\.hea$", p, re.IGNORECASE)]
        if non_num_hea:
            tier1_hea = non_num_hea

    # Sort companions so the richest clinical/database tables come first
    def _comp_prio(cp: str) -> Tuple[int, str]:
        bl = Path(cp).name.lower()
        if any(k in bl for k in ("ptbxl_database", "clinical_data", "subject-info", "subject_info", "participants", "machine_measurements", "scp_statements")):
            return (0, cp)
        if any(k in bl for k in ("lab_data", "track_names", "record_list", "demographic", "patient", "metadata", "reference")):
            return (1, cp)
        if bl == "records":
            return (3, cp)
        return (2, cp)

    companions = sorted(set(companions), key=_comp_prio)

    return {
        "tier1_hea": sorted(set(tier1_hea)),
        "tier1_other": sorted(set(tier1_other)),
        "archives": sorted(set(archives)),
        "tabular_waveforms": sorted(set(tabular_waveforms)),
        "companions": companions,
    }


def _select_stratified_waveform_units(
    classified: Dict[str, List[str]],
    all_paths: Sequence[str],
    target_units: int = 3,
) -> Tuple[str, List[List[str]]]:
    """Select 2-4 stratified recording units (each unit = 1 primary file or sibling modality bundle).

    Returns (tier_used, list_of_file_bundles).
    """
    # Prefer Tier 1 binary waveforms (.hea and .edf/.bdf/.rec/.h5/.vital/.wav/.mat)
    # Note: some multimodal datasets have BOTH .hea and .edf/.wav (e.g. challenge-2016 has .wav + .hea;
    # simultaneous-measurements has .edf + .hea). Prefer .hea if both exist, or mix!
    t1_hea = classified["tier1_hea"]
    t1_other = classified["tier1_other"]
    archives = classified["archives"]
    tab_wf = classified["tabular_waveforms"]

    if t1_hea or t1_other:
        # Choose primary Tier 1 pool; if both exist (e.g. challenge-2016 .wav + .hea, or multimodal-gait .edf + .csv),
        # check whether .hea is real waveform or annotation-only; prefer .edf/.vital/.h5/.wav alongside .hea!
        primary_pool = t1_hea if len(t1_hea) >= len(t1_other) else t1_other
        secondary_pool = t1_other if primary_pool is t1_hea else t1_hea

        # Group by subject/folder key so sibling modality files (e.g. butppg *_ECG.hea + *_PPG.hea + *_ACC.hea) stay bundled!
        groups: Dict[str, List[str]] = {}
        for p in primary_pool:
            gk = _subject_group_key(p)
            groups.setdefault(gk, []).append(p)

        sorted_keys = sorted(groups.keys())
        units: List[List[str]] = []
        if len(sorted_keys) < target_units and len(primary_pool) >= 2:
            # All recordings live inside 1-2 folders (e.g. vital_files/0001.vital .. 6388.vital) -> stratify by file!
            stem_bundles_all: Dict[str, List[str]] = {}
            for m_path in sorted(primary_pool):
                st = Path(m_path).stem
                mm = MODALITY_SUFFIX_RE.match(st)
                if mm:
                    bkey = f"{Path(m_path).parent.as_posix()}/{mm.group(1)}"
                    stem_bundles_all.setdefault(bkey, []).append(m_path)
            multi_mod_all = sorted((k, sorted(v)) for k, v in stem_bundles_all.items() if len(v) >= 2)
            if multi_mod_all:
                for _, b in _stratified_pick(multi_mod_all, min(target_units, len(multi_mod_all))):
                    units.append(b[:6])
            else:
                for p in _stratified_pick(sorted(primary_pool), min(target_units, len(primary_pool))):
                    units.append([p])
        else:
            chosen_keys = _stratified_pick(sorted_keys, target_units)
            for gk in chosen_keys:
                members = sorted(groups[gk])
                # Check if this group has distinct modality suffixes for the SAME recording stem (e.g. 100001_ECG, 100001_PPG, 100001_ACC)
                stem_bundles: Dict[str, List[str]] = {}
                for m_path in members:
                    st = Path(m_path).stem
                    mm = MODALITY_SUFFIX_RE.match(st)
                    if mm:
                        bkey = f"{Path(m_path).parent.as_posix()}/{mm.group(1)}"
                        stem_bundles.setdefault(bkey, []).append(m_path)
                multi_mod_bundles = [b for b in stem_bundles.values() if len(b) >= 2]
                if multi_mod_bundles:
                    units.append(sorted(multi_mod_bundles[0])[:6])
                else:
                    # Pick 1 representative file from this subject group
                    units.append([members[0]])

        # If secondary Tier 1 format also exists (e.g., .wav alongside .hea, or .edf alongside .hea), include 1 sample!
        if secondary_pool and len(units) < 4:
            units.append([secondary_pool[0]])
        return "tier1_binary", units

    # If no Tier 1 binary, check Empatica/tabular waveforms vs archives
    if tab_wf:
        # Group tabular files by parent directory (great for Empatica E4 subject dirs with BVP.csv + EDA.csv + TEMP.csv + ACC.csv!)
        dir_groups: Dict[str, List[str]] = {}
        for p in tab_wf:
            parent = str(Path(p).parent.as_posix())
            dir_groups.setdefault(parent, []).append(p)

        chosen_dirs = _stratified_pick(sorted(dir_groups.keys()), min(target_units, 3))
        units = []
        for d in chosen_dirs:
            files_in_dir = sorted(dir_groups[d])
            emp_files = [f for f in files_in_dir if Path(f).stem.lower() in EMPATICA_STEMS]
            if len(emp_files) >= 2:
                units.append(emp_files[:5])
            elif len(dir_groups) >= 2:
                units.append(_stratified_pick(files_in_dir, min(3, len(files_in_dir))))
            else:
                for p in _stratified_pick(files_in_dir, min(4, len(files_in_dir))):
                    units.append([p])
        return "tabular_waveform", units

    if archives:
        picks = _stratified_pick(archives, min(2, len(archives)))
        return "archive", [[p] for p in picks]

    return "none", []


# ---------------------------------------------------------------------------
# Dataset Execution Engine (Single Dataset -> Receipt)
# ---------------------------------------------------------------------------


def _compact_decoded_record(
    rel_path: str,
    role: str,
    dec: Dict[str, Any],
    sha_expected: Optional[str],
    dl_meta: Optional[Dict[str, Any]] = None,
    base_url: str = "",
) -> Dict[str, Any]:
    sha_actual = dec.get("sha256") or (dl_meta.get("sha256") if dl_meta else "")
    is_range_prefix = bool(dl_meta and dl_meta.get("range_prefix_of_bytes"))
    sha_match: Optional[bool] = None
    if sha_expected and sha_actual and not is_range_prefix:
        sha_match = (sha_actual.lower() == sha_expected.lower())

    url_str = ""
    if dl_meta and dl_meta.get("url"):
        url_str = str(dl_meta["url"])
    elif base_url:
        arch_part = rel_path.split("::", 1)[0]
        url_str = _join_url(base_url, arch_part)

    qc = dec.get("signal_qc")
    compact_qc = None
    if isinstance(qc, dict):
        compact_qc = {
            "n_channels_checked": qc.get("n_channels_checked"),
            "total_samples_checked": qc.get("total_samples_checked"),
            "nan_inf_frac": qc.get("nan_inf_frac"),
            "flatline_channels_count": len(qc.get("flatline_channels") or []),
            "flatline_channels_sample": (qc.get("flatline_channels") or [])[:12],
            "all_zero_channels_count": len(qc.get("all_zero_channels") or []),
            "clipped_frac": qc.get("clipped_frac"),
            "int24_min_sentinel_detected": qc.get("int24_min_sentinel_detected"),
            "rms_min": qc.get("rms_min"),
            "rms_median": qc.get("rms_median"),
            "rms_max": qc.get("rms_max"),
            "ptp_median": qc.get("ptp_median"),
            "non_trivial_channels_count": qc.get("non_trivial_channels_count"),
            "qc_status": qc.get("qc_status"),
        }

    meta = dec.get("metadata") or {}
    tab_qc = meta.get("tabular_qc")
    compact_tab = None
    if isinstance(tab_qc, dict):
        compact_tab = {
            "encoding": tab_qc.get("encoding"),
            "n_rows": tab_qc.get("n_rows"),
            "n_cols": tab_qc.get("n_cols"),
            "column_names_sample": (tab_qc.get("column_names") or [])[:25],
            "missingness_rate": tab_qc.get("missingness_rate"),
            "non_empty_lines": tab_qc.get("non_empty_lines"),
        }
        if tab_qc.get("text_columns_stats"):
            # Keep top 8 text columns
            tstats = tab_qc["text_columns_stats"]
            compact_tab["text_columns_stats"] = {k: tstats[k] for k in list(tstats.keys())[:8]}

    ch_names = dec.get("channel_names") or []
    return {
        "path": rel_path,
        "rel_path": rel_path,
        "url": url_str,
        "role": role,
        "ok": bool(dec.get("ok")),
        "format": dec.get("format"),
        "file_bytes": int(dec.get("file_bytes") or (dl_meta.get("bytes_downloaded") if dl_meta else 0)),
        "sha256": sha_actual,
        "sha256_expected": sha_expected,
        "sha256_match": sha_match,
        "n_channels": int(dec.get("n_channels") or 0),
        "channel_names_sample": ch_names[:32],
        "sampling_rate_hz": dec.get("sampling_rate_hz"),
        "n_samples": int(dec.get("n_samples") or 0),
        "duration_sec": dec.get("duration_sec"),
        "modalities_detected": dec.get("modalities_detected") or [],
        "signal_qc": compact_qc,
        "tabular_qc": compact_tab,
        "warnings": (dec.get("warnings") or [])[:15],
        "error": dec.get("error"),
    }


def _evaluate_dataset_l4(
    recording_groups: List[Tuple[str, List[Dict[str, Any]]]],
    manifest_sync_level: str,
) -> Dict[str, Any]:
    """Strictly evaluate L4 sync per recording (NEVER mixing unrelated subjects!)."""
    best_res: Optional[Dict[str, Any]] = None
    best_basis = "none"

    # Pass 1: Same binary container (strictest — single decoded file containing >=2 active modalities!)
    for grp_kind, items in recording_groups:
        for item in items:
            if not item.get("ok") or not item.get("signal_qc"):
                continue
            r = bd.verify_l4_waveform_sync([item])
            if r.get("l4_verified"):
                if best_res is None or not best_res.get("l4_verified") or len(r["verified_modalities"]) > len(best_res["verified_modalities"]):
                    best_res = r
                    best_basis = "same_binary_container"
            elif best_res is None:
                best_res = r

    # Pass 2: If no single container achieved L4, check strictly timestamp-aligned Empatica E4 sibling bundles
    # via Path B (relative StartTime = epoch_B - epoch_A from hardware row-0 Unix timestamps, overlap_sec > 0!)
    if best_res is None or not best_res.get("l4_verified"):
        for grp_kind, items in recording_groups:
            ok_sigs = [it for it in items if it.get("ok") and it.get("signal_qc")]
            if len(ok_sigs) < 2:
                continue
            if grp_kind == "empatica_bundle":
                with_ep = [
                    (it, (it.get("metadata") or {}).get("empatica_start_epoch"))
                    for it in ok_sigs
                    if isinstance((it.get("metadata") or {}).get("empatica_start_epoch"), (int, float))
                ]
                if len(with_ep) >= 2:
                    prim, t0 = with_ep[0]
                    pairs: List[Dict[str, Any]] = []
                    for other, t1 in with_ep[1:]:
                        rel_st = float(t1) - float(t0)
                        fs_o = other.get("sampling_rate_hz")
                        cols_o = other.get("channel_names") or []
                        if fs_o and fs_o > 0 and cols_o:
                            pairs.append(
                                {
                                    "primary": prim,
                                    "physio": other,
                                    "primary_start_time": 0.0,
                                    "physio_json": {
                                        "SamplingFrequency": float(fs_o),
                                        "Columns": list(cols_o),
                                        "StartTime": rel_st,
                                    },
                                }
                            )
                    if pairs:
                        r = bd.verify_l4_waveform_sync([], bids_physio_pairs=pairs)
                        if r.get("l4_verified"):
                            best_res = r
                            best_basis = "same_subject_empatica_hardware_epoch_matched"
                            break

    if best_res is None:
        best_res = {
            "l4_verified": False,
            "verified_modalities": [],
            "timing_delta_sec": None,
            "overlap_sec": 0.0,
            "reason": "no_usable_waveform_decoded",
            "per_modality_qc": {},
        }

    out = dict(best_res)
    out["sync_basis"] = best_basis
    out["previous_sync_level"] = manifest_sync_level
    out["verified_sync_level"] = "L4_waveform_verified_sync" if out.get("l4_verified") else manifest_sync_level
    return out


def _download_with_budget(
    base_url: str,
    rel_path: str,
    ws: pc.SafeTempWorkspace,
    sess: requests.Session,
    *,
    per_file_cap: int,
    remaining_budget: int,
    stats: Dict[str, int],
    downloaded_map: Dict[str, Tuple[Path, Dict[str, Any]]],
    notes: List[str],
    allow_head_precheck: bool = False,
) -> Optional[Path]:
    """Download rel_path into ws safely while tracking attempts, bytes, and caps."""
    if rel_path in downloaded_map:
        return downloaded_map[rel_path][0]

    effective_cap = min(per_file_cap, remaining_budget)
    if effective_cap <= 0:
        notes.append(f"budget_exhausted_skip:{rel_path}")
        return None

    url = _join_url(base_url, rel_path)
    _respect_cooldown()

    if allow_head_precheck:
        head = pc.http_head_probe(url, timeout=25.0, retries=2, session=sess)
        if head.get("status_code") in (429, 503):
            _signal_rate_limit(4.0)
        cl = head.get("content_length")
        if cl is not None and cl > effective_cap:
            notes.append(f"skip_oversized:{rel_path}({cl}_B>cap_{effective_cap}_B)")
            return None

    local_rel = _safe_local_rel(rel_path)
    dest = ws.safe_path(local_rel)
    ext_low = _file_ext(rel_path)

    # For huge plain-text CSV/TSV/TXT files (> 25 MB) in stratified mode, fetch a bounded 4 MB HTTP Range prefix
    # (cleanly truncated at last newline) so multi-hundred-MB text CSVs decode tens of thousands of real rows fast!
    if ext_low in (".csv", ".tsv", ".txt") and per_file_cap > PLAIN_TEXT_FULL_CAP:
        head = pc.http_head_probe(url, timeout=20.0, retries=2, session=sess)
        cl = head.get("content_length")
        if cl is not None and cl > PLAIN_TEXT_FULL_CAP:
            stats["files_attempted"] += 1
            rng_end = min(cl - 1, PLAIN_TEXT_RANGE_PREFIX_BYTES - 1)
            dl_rng = pc.download_file(
                url,
                dest,
                max_bytes=PLAIN_TEXT_RANGE_PREFIX_BYTES + 65536,
                timeout=(15.0, 30.0),
                retries=2,
                session=sess,
                headers={"Range": f"bytes=0-{rng_end}", "Connection": "close"},
            )
            if dl_rng["ok"] and dl_rng.get("status_code") in (200, 206):
                # Trim partial final line so CSV/TXT parser sees clean rows
                raw_b = dest.read_bytes()
                nl = raw_b.rfind(b"\n")
                if nl > 0 and dl_rng.get("status_code") == 206:
                    raw_b = raw_b[: nl + 1]
                    dest.write_bytes(raw_b)
                    dl_rng["bytes_downloaded"] = len(raw_b)
                    dl_rng["sha256"] = hashlib.sha256(raw_b).hexdigest()
                dl_rng["range_prefix_of_bytes"] = int(cl)
                stats["files_downloaded"] += 1
                stats["bytes_downloaded"] += int(dl_rng["bytes_downloaded"])
                downloaded_map[rel_path] = (dest, dl_rng)
                ws.update_peak_bytes()
                notes.append(f"plain_text_range_prefix:{rel_path}({dl_rng['bytes_downloaded']}_B_of_{cl}_B)")
                return dest

    stats["files_attempted"] += 1
    dl = pc.download_file(
        url,
        dest,
        max_bytes=effective_cap,
        timeout=(15.0, 30.0),
        retries=2,
        session=sess,
        headers={"Connection": "close"},
    )
    if dl.get("status_code") in (429, 503):
        _signal_rate_limit(4.0)
    if dl["ok"]:
        stats["files_downloaded"] += 1
        stats["bytes_downloaded"] += int(dl["bytes_downloaded"])
        downloaded_map[rel_path] = (dest, dl)
        ws.update_peak_bytes()
        return dest
    else:
        if dl.get("aborted_max_bytes"):
            notes.append(f"skip_oversized:{rel_path}({dl.get('content_length')}_B>cap_{effective_cap}_B)")
        else:
            notes.append(f"dl_fail:{rel_path}:{dl.get('error')}")
        return None


def _download_wfdb_unit(
    base_url: str,
    hea_rel: str,
    ws: pc.SafeTempWorkspace,
    sess: requests.Session,
    *,
    per_file_cap: int,
    dataset_cap: int,
    stats: Dict[str, int],
    downloaded_map: Dict[str, Tuple[Path, Dict[str, Any]]],
    notes: List[str],
) -> Optional[Path]:
    """Download a WFDB .hea file first, parse it, then download exact companion .dat/.mat or multi-segment files."""
    rem = dataset_cap - stats["bytes_downloaded"]
    hea_local = _download_with_budget(
        base_url, hea_rel, ws, sess,
        per_file_cap=min(5 * 1024 * 1024, per_file_cap),
        remaining_budget=rem,
        stats=stats,
        downloaded_map=downloaded_map,
        notes=notes,
        allow_head_precheck=False,
    )
    if hea_local is None:
        return None

    deps = parse_wfdb_hea_dependencies(hea_local)
    if not deps["ok"]:
        return hea_local

    parent_rel = str(Path(hea_rel).parent.as_posix())
    if parent_rel == ".":
        parent_rel = ""

    def _rel_in_parent(fname: str) -> str:
        return _norm_rel_path(f"{parent_rel}/{fname}" if parent_rel else fname)

    if not deps["is_multi"]:
        # Single-segment WFDB: download exact referenced .dat / .mat files
        for dfn in deps["dat_files"]:
            d_rel = _rel_in_parent(dfn)
            rem = dataset_cap - stats["bytes_downloaded"]
            got = _download_with_budget(
                base_url, d_rel, ws, sess,
                per_file_cap=per_file_cap,
                remaining_budget=rem,
                stats=stats,
                downloaded_map=downloaded_map,
                notes=notes,
                allow_head_precheck=False,
            )
            if got is None:
                # If single recording exceeds 150 MB and we have downloaded 0 waveforms yet, try fallback 350 MB cap!
                if stats["bytes_downloaded"] < 20 * 1024 * 1024 and per_file_cap < STRAT_FALLBACK_SINGLE_CAP:
                    rem2 = dataset_cap - stats["bytes_downloaded"]
                    _download_with_budget(
                        base_url, d_rel, ws, sess,
                        per_file_cap=STRAT_FALLBACK_SINGLE_CAP,
                        remaining_budget=rem2,
                        stats=stats,
                        downloaded_map=downloaded_map,
                        notes=notes,
                        allow_head_precheck=False,
                    )
        return hea_local

    # Multi-segment WFDB (MIMIC-III, MIMIC-IV, MIMICDB, etc.):
    # 1. Download *_layout.hea if declared
    if deps["layout_seg"]:
        lay_rel = _rel_in_parent(f"{deps['layout_seg']}.hea")
        _download_with_budget(
            base_url, lay_rel, ws, sess,
            per_file_cap=5 * 1024 * 1024,
            remaining_budget=dataset_cap - stats["bytes_downloaded"],
            stats=stats,
            downloaded_map=downloaded_map,
            notes=notes,
            allow_head_precheck=False,
        )

    # 2. Pick up to 2 candidate non-null segments (prefer compact-to-moderate length 1000..500_000 frames = ~10-130 min!)
    segs = deps["segments"]
    if not segs:
        notes.append(f"wfdb_multiseg_no_nonempty_segments:{hea_rel}")
        return hea_local

    mod_segs = [s for s in segs if 1000 <= s[1] <= 500_000]
    if not mod_segs:
        mod_segs = [s for s in segs if 1000 <= s[1] <= 3_000_000]
    cand_segs = _stratified_pick(mod_segs if mod_segs else segs, min(2, len(mod_segs if mod_segs else segs)))

    # Fetch tiny candidate segment .hea files first and pick the richest (most channels/modalities) segment!
    best_seg_info: Optional[Tuple[int, int, str, List[str]]] = None  # (n_mods, n_ch, seg_name, dat_files)
    for seg_name, _seg_len in cand_segs:
        seg_hea_rel = _rel_in_parent(f"{seg_name}.hea")
        seg_local = _download_with_budget(
            base_url, seg_hea_rel, ws, sess,
            per_file_cap=5 * 1024 * 1024,
            remaining_budget=dataset_cap - stats["bytes_downloaded"],
            stats=stats,
            downloaded_map=downloaded_map,
            notes=notes,
            allow_head_precheck=False,
        )
        if seg_local is None:
            continue
        sdeps = parse_wfdb_hea_dependencies(seg_local)
        if not sdeps["ok"] or not sdeps["dat_files"]:
            continue
        mods = {bd.classify_channel_modality(c) for c in sdeps.get("ch_descs", [])} & bd.PHYSIOLOGICAL_MODALITIES
        score = (len(mods), sdeps["n_signals"])
        if best_seg_info is None or score > (best_seg_info[0], best_seg_info[1]):
            best_seg_info = (score[0], score[1], seg_name, sdeps["dat_files"])

    if best_seg_info is not None:
        _, _, chosen_seg, seg_dats = best_seg_info
        notes.append(f"wfdb_multiseg_chosen:{hea_rel}->seg={chosen_seg}(mods={best_seg_info[0]},ch={best_seg_info[1]})")
        for dfn in seg_dats:
            d_rel = _rel_in_parent(dfn)
            _download_with_budget(
                base_url, d_rel, ws, sess,
                per_file_cap=per_file_cap,
                remaining_budget=dataset_cap - stats["bytes_downloaded"],
                stats=stats,
                downloaded_map=downloaded_map,
                notes=notes,
                allow_head_precheck=False,
            )
    return hea_local


def audit_single_dataset(
    row: Dict[str, Any],
    *,
    temp_root: Path = pc.TEMP_ROOT,
    min_free_gb: float = 30.0,
) -> Dict[str, Any]:
    """Execute live download, binary decoding, L4 sync verification & H: cleanup for 1 PhysioNet dataset."""
    t0 = time.monotonic()
    gid = row["global_id"]
    ds_id = row["dataset_id"]
    src_track = row["source_track"]
    base_url = row["files_base_url"]
    if not base_url.endswith("/"):
        base_url += "/"
    sess = _get_session()

    notes: List[str] = []
    stats = {"files_attempted": 0, "files_downloaded": 0, "bytes_downloaded": 0}
    decoded_records: List[Dict[str, Any]] = []
    raw_waveform_decodes: List[Dict[str, Any]] = []
    recording_groups: List[Tuple[str, List[Dict[str, Any]]]] = []
    companion_decodes: List[Tuple[str, Dict[str, Any]]] = []
    download_mode = "stratified_real_files"
    inventory: Dict[str, Any] = {
        "ok": False, "all_paths": [], "sha_map": {}, "sha_complete": False, "sources_used": [], "http_errors": []
    }

    safe_ws_id = pc.sanitize_id(gid)
    ws = pc.SafeTempWorkspace("physionet", safe_ws_id, temp_root=temp_root, min_free_gb=min_free_gb)
    fatal_err: Optional[str] = None

    try:
        with ws:
            # 1. Discover remote inventory
            inventory = discover_physionet_inventory(row, sess, notes)
            all_paths: List[str] = inventory["all_paths"]
            sha_map: Dict[str, str] = inventory["sha_map"]

            if not inventory["ok"]:
                download_mode = "none_blocked"
                notes.append("inventory_failed:" + "; ".join(inventory["http_errors"]))
            else:
                notes.append(
                    f"inventory_sources={'+'.join(inventory['sources_used'])};total_listed={len(all_paths)}"
                )
                classified = _classify_inventory_files(all_paths, row)
                storage_gb = row.get("storage_gb_declared")
                non_meta_files = [p for p in all_paths if Path(p).name.lower() != "sha256sums.txt"]

                # Decide full_dataset vs stratified_real_files
                is_full = bool(
                    inventory["sha_complete"]
                    and len(non_meta_files) <= FULL_DATASET_MAX_FILES
                    and (storage_gb is not None and float(storage_gb) <= FULL_DATASET_MAX_GB)
                )
                download_mode = "full_dataset" if is_full else "stratified_real_files"
                downloaded_map: Dict[str, Tuple[Path, Dict[str, Any]]] = {}

                if is_full:
                    # Download ALL files (<= 60 files, <= 300 MB hard cap)
                    for rel_p in non_meta_files:
                        rem = FULL_DATASET_HARD_BYTES - stats["bytes_downloaded"]
                        if rem <= 0:
                            notes.append("full_dataset_hard_300mb_cap_reached")
                            break
                        _download_with_budget(
                            base_url, rel_p, ws, sess,
                            per_file_cap=FULL_DATASET_HARD_BYTES,
                            remaining_budget=rem,
                            stats=stats,
                            downloaded_map=downloaded_map,
                            notes=notes,
                            allow_head_precheck=False,
                        )

                    # Decode representative + anomaly scan across downloaded waveform files (up to 12 waveforms + 4 companions)
                    wf_candidates: List[str] = []
                    for k in ("tier1_hea", "tier1_other", "tabular_waveforms"):
                        wf_candidates.extend([p for p in classified[k] if p in downloaded_map])
                    if not wf_candidates:
                        # Check archives downloaded in full mode
                        for arch_p in [p for p in classified["archives"] if p in downloaded_map]:
                            local_arch = downloaded_map[arch_p][0]
                            ext_dir = ws.safe_path("_extracted_full")
                            try:
                                ex = pc.safe_extract_archive(local_arch, ext_dir, max_files=120, max_extracted_bytes=300 * 1024 * 1024)
                                if ex["ok"]:
                                    notes.append(f"extracted_archive:{arch_p}:n={ex['n_extracted']}")
                                    ex_files = sorted(Path(fp) for fp in ex["extracted_files"])
                                    ex_wf = [
                                        fp for fp in ex_files
                                        if _file_ext(fp.name) in (TIER1_BINARY_EXTS | TABULAR_EXTS)
                                        and not ANNOT_ONLY_NAME_RE.search(fp.name)
                                    ]
                                    # Group extracted files by parent dir for Empatica/sibling L4 check
                                    ex_by_dir: Dict[str, List[Path]] = {}
                                    for fp in _stratified_pick(ex_wf, min(12, len(ex_wf))):
                                        ex_by_dir.setdefault(str(fp.parent), []).append(fp)
                                    for _, fps in ex_by_dir.items():
                                        grp_decs: List[Dict[str, Any]] = []
                                        is_emp = any(fp.stem.lower() in EMPATICA_STEMS for fp in fps)
                                        for fp in fps:
                                            dec = decode_downloaded_file(fp, role="waveform")
                                            raw_waveform_decodes.append(dec)
                                            grp_decs.append(dec)
                                            decoded_records.append(
                                                _compact_decoded_record(f"{arch_p}::{fp.name}", "archive_member", dec, None, base_url=base_url)
                                            )
                                        recording_groups.append(("empatica_bundle" if is_emp else "single", grp_decs))
                            except Exception as exc:
                                notes.append(f"archive_extract_err:{arch_p}:{exc}")

                    if wf_candidates:
                        chosen_wf = _stratified_pick(wf_candidates, min(12, len(wf_candidates)))
                        # Group chosen_wf by subject/folder for honest L4 evaluation
                        grp_map: Dict[str, List[str]] = {}
                        for p in chosen_wf:
                            grp_map.setdefault(_subject_group_key(p), []).append(p)
                        for _, grp_paths in grp_map.items():
                            grp_decs = []
                            is_emp = len(grp_paths) >= 2 and all(Path(x).stem.lower() in EMPATICA_STEMS for x in grp_paths)
                            is_same_stem_wfdb = (
                                len(grp_paths) >= 2
                                and all(x.lower().endswith(".hea") for x in grp_paths)
                                and len({MODALITY_SUFFIX_RE.match(Path(x).stem).group(1) for x in grp_paths if MODALITY_SUFFIX_RE.match(Path(x).stem)}) == 1
                            )
                            for p in grp_paths:
                                loc_p, dl_m = downloaded_map[p]
                                dec = decode_downloaded_file(loc_p, role="waveform")
                                raw_waveform_decodes.append(dec)
                                grp_decs.append(dec)
                                decoded_records.append(
                                    _compact_decoded_record(p, "waveform", dec, sha_map.get(p), dl_m, base_url=base_url)
                                )
                            gkind = "empatica_bundle" if is_emp else ("same_stem_wfdb_bundle" if is_same_stem_wfdb else "single")
                            recording_groups.append((gkind, grp_decs))

                    # Anomaly scan: verify SHA256 for ALL downloaded files in full_dataset mode!
                    sha_checked_extra = 0
                    sha_fail_extra = 0
                    for rel_p, (_lp, dl_m) in downloaded_map.items():
                        exp = sha_map.get(rel_p)
                        if exp:
                            sha_checked_extra += 1
                            if dl_m.get("sha256", "").lower() != exp.lower():
                                sha_fail_extra += 1
                                notes.append(f"sha256_mismatch:{rel_p}")
                    notes.append(f"full_mode_sha_scan:checked={sha_checked_extra},mismatches={sha_fail_extra}")

                    # Decode up to 4 downloaded companion tables
                    for cp in [p for p in classified["companions"] if p in downloaded_map][:4]:
                        loc_p, dl_m = downloaded_map[cp]
                        dec = decode_downloaded_file(loc_p, role="companion")
                        companion_decodes.append((cp, dec))
                        decoded_records.append(
                            _compact_decoded_record(cp, "companion", dec, sha_map.get(cp), dl_m, base_url=base_url)
                        )

                else:
                    # STRATIFIED REAL FILES MODE (2-4 stratified recordings: 3 distinct subjects/subdirs head/mid/tail)
                    target_u = 3
                    tier_used, units = _select_stratified_waveform_units(classified, all_paths, target_units=target_u)
                    notes.append(f"stratified_tier={tier_used};units_selected={len(units)}")

                    for u_idx, unit_files in enumerate(units):
                        if stats["bytes_downloaded"] >= STRAT_DATASET_CAP:
                            notes.append("dataset_400mb_cap_reached")
                            break
                        if u_idx >= 2 and stats["bytes_downloaded"] >= 150 * 1024 * 1024 and len(raw_waveform_decodes) >= 2:
                            notes.append("stratified_2plus_recordings_150mb_sufficient")
                            break
                        grp_decs: List[Dict[str, Any]] = []
                        is_emp_bundle = len(unit_files) >= 2 and all(Path(x).stem.lower() in EMPATICA_STEMS for x in unit_files)
                        is_wfdb_bundle = len(unit_files) >= 2 and all(x.lower().endswith(".hea") for x in unit_files)

                        for rel_p in unit_files:
                            ext = _file_ext(rel_p)
                            if ext == ".hea":
                                loc_p = _download_wfdb_unit(
                                    base_url, rel_p, ws, sess,
                                    per_file_cap=STRAT_PER_FILE_CAP,
                                    dataset_cap=STRAT_DATASET_CAP,
                                    stats=stats,
                                    downloaded_map=downloaded_map,
                                    notes=notes,
                                )
                                if loc_p is not None and rel_p in downloaded_map:
                                    dec = decode_downloaded_file(loc_p, role="waveform")
                                    raw_waveform_decodes.append(dec)
                                    grp_decs.append(dec)
                                    decoded_records.append(
                                        _compact_decoded_record(rel_p, "waveform", dec, sha_map.get(rel_p), downloaded_map[rel_p][1], base_url=base_url)
                                    )
                            elif ext in ARCHIVE_EXTS or ext == ".tar.gz":
                                rem = STRAT_DATASET_CAP - stats["bytes_downloaded"]
                                loc_p = _download_with_budget(
                                    base_url, rel_p, ws, sess,
                                    per_file_cap=STRAT_PER_FILE_CAP,
                                    remaining_budget=rem,
                                    stats=stats,
                                    downloaded_map=downloaded_map,
                                    notes=notes,
                                    allow_head_precheck=False,
                                )
                                if loc_p is not None:
                                    ext_dir = ws.safe_path(f"_arch_{u_idx}")
                                    try:
                                        ex = pc.safe_extract_archive(loc_p, ext_dir, max_files=80, max_extracted_bytes=400 * 1024 * 1024)
                                        if ex["ok"]:
                                            notes.append(f"extracted_archive:{rel_p}:n={ex['n_extracted']}")
                                            ex_files = sorted(Path(fp) for fp in ex["extracted_files"])
                                            ex_wf = [
                                                fp for fp in ex_files
                                                if _file_ext(fp.name) in (TIER1_BINARY_EXTS | TABULAR_EXTS)
                                                and not ANNOT_ONLY_NAME_RE.search(fp.name)
                                            ]
                                            emp_ex = [fp for fp in ex_wf if fp.stem.lower() in EMPATICA_STEMS]
                                            picks_ex = emp_ex[:5] if emp_ex else _stratified_pick(ex_wf, min(4, len(ex_wf)))
                                            if len(emp_ex) >= 2:
                                                is_emp_bundle = True
                                            for fp in picks_ex:
                                                dec = decode_downloaded_file(fp, role="waveform")
                                                raw_waveform_decodes.append(dec)
                                                grp_decs.append(dec)
                                                decoded_records.append(
                                                    _compact_decoded_record(f"{rel_p}::{fp.name}", "archive_member", dec, None, base_url=base_url)
                                                )
                                    except Exception as exc:
                                        notes.append(f"archive_extract_err:{rel_p}:{exc}")
                                elif ext == ".zip":
                                    # Oversized ZIP: inspect remote TOC cleanly via HTTP Range!
                                    toc = pc.inspect_remote_zip_toc(_join_url(base_url, rel_p), session=sess)
                                    if toc.get("ok"):
                                        notes.append(
                                            f"remote_zip_toc:{rel_p}:entries={toc['n_entries']},exts={toc['extensions_summary']}"
                                        )
                            else:
                                # Direct binary (.edf/.bdf/.rec/.h5/.vital/.wav/.mat) or tabular waveform (.csv/.tsv/.txt)
                                rem = STRAT_DATASET_CAP - stats["bytes_downloaded"]
                                cap = STRAT_PER_FILE_CAP
                                loc_p = _download_with_budget(
                                    base_url, rel_p, ws, sess,
                                    per_file_cap=cap,
                                    remaining_budget=rem,
                                    stats=stats,
                                    downloaded_map=downloaded_map,
                                    notes=notes,
                                    allow_head_precheck=False,
                                )
                                # If skipped due to >150 MB and 0 waveforms downloaded yet, allow fallback 350 MB cap for 1 real file!
                                if loc_p is None and not raw_waveform_decodes and rem >= STRAT_PER_FILE_CAP:
                                    loc_p = _download_with_budget(
                                        base_url, rel_p, ws, sess,
                                        per_file_cap=STRAT_FALLBACK_SINGLE_CAP,
                                        remaining_budget=rem,
                                        stats=stats,
                                        downloaded_map=downloaded_map,
                                        notes=notes,
                                        allow_head_precheck=False,
                                    )
                                if loc_p is not None and rel_p in downloaded_map:
                                    dec = decode_downloaded_file(loc_p, role="waveform")
                                    raw_waveform_decodes.append(dec)
                                    grp_decs.append(dec)
                                    decoded_records.append(
                                        _compact_decoded_record(rel_p, "waveform", dec, sha_map.get(rel_p), downloaded_map[rel_p][1], base_url=base_url)
                                    )

                        if grp_decs:
                            gkind = "empatica_bundle" if is_emp_bundle else ("same_stem_wfdb_bundle" if is_wfdb_bundle else "single")
                            recording_groups.append((gkind, grp_decs))

                    # Fallback 1: if no usable waveform decoded yet and archives exist, probe 1-2 archives!
                    has_usable_yet = any(
                        d.get("ok") and (isinstance(d.get("signal_qc"), dict) or d.get("format") == "VITAL")
                        for d in raw_waveform_decodes
                    )
                    if not has_usable_yet and classified["archives"] and tier_used != "archive":
                        for a_idx, arch_rel in enumerate(_stratified_pick(classified["archives"], min(2, len(classified["archives"])))):
                            rem = STRAT_DATASET_CAP - stats["bytes_downloaded"]
                            lp = _download_with_budget(
                                base_url, arch_rel, ws, sess,
                                per_file_cap=STRAT_PER_FILE_CAP,
                                remaining_budget=rem,
                                stats=stats,
                                downloaded_map=downloaded_map,
                                notes=notes,
                                allow_head_precheck=False,
                            )
                            if lp is not None:
                                ext_dir = ws.safe_path(f"_arch_fb_{a_idx}")
                                try:
                                    ex = pc.safe_extract_archive(lp, ext_dir, max_files=80, max_extracted_bytes=400 * 1024 * 1024)
                                    if ex["ok"]:
                                        notes.append(f"fallback_extracted_archive:{arch_rel}:n={ex['n_extracted']}")
                                        ex_files = sorted(Path(fp) for fp in ex["extracted_files"])
                                        ex_hea_stems = {fp.with_suffix("") for fp in ex_files if fp.suffix.lower() == ".hea"}
                                        ex_wf = [
                                            fp for fp in ex_files
                                            if _file_ext(fp.name) in (TIER1_BINARY_EXTS | TABULAR_EXTS)
                                            and not ANNOT_ONLY_NAME_RE.search(fp.name)
                                            and not (fp.suffix.lower() == ".mat" and fp.with_suffix("") in ex_hea_stems)
                                        ]
                                        emp_ex = [fp for fp in ex_wf if fp.stem.lower() in EMPATICA_STEMS]
                                        picks_ex = emp_ex[:5] if emp_ex else _stratified_pick(ex_wf, min(4, len(ex_wf)))
                                        grp_decs_fb: List[Dict[str, Any]] = []
                                        for fp in picks_ex:
                                            dec = decode_downloaded_file(fp, role="waveform")
                                            raw_waveform_decodes.append(dec)
                                            grp_decs_fb.append(dec)
                                            decoded_records.append(
                                                _compact_decoded_record(f"{arch_rel}::{fp.name}", "archive_member", dec, None, base_url=base_url)
                                            )
                                        if grp_decs_fb:
                                            recording_groups.append(("empatica_bundle" if len(emp_ex) >= 2 else "single", grp_decs_fb))
                                except Exception as exc:
                                    notes.append(f"fallback_archive_extract_err:{arch_rel}:{exc}")
                            elif _file_ext(arch_rel) == ".zip":
                                toc = pc.inspect_remote_zip_toc(_join_url(base_url, arch_rel), session=sess)
                                if toc.get("ok"):
                                    notes.append(
                                        f"remote_zip_toc:{arch_rel}:entries={toc['n_entries']},exts={toc['extensions_summary']}"
                                    )

                    # Fallback 2: if no usable waveform decoded yet (all skipped oversized OR failed decode like capslpdb/brux1.edf), scan up to 6 other candidates!
                    has_usable_bin = any(
                        d.get("ok") and (isinstance(d.get("signal_qc"), dict) and d["signal_qc"].get("qc_status") != "unusable_empty_or_corrupt")
                        for d in raw_waveform_decodes
                    )
                    if not has_usable_bin and (classified["tier1_other"] or classified["tier1_hea"]):
                        fallback_pool = classified["tier1_other"] + classified["tier1_hea"]
                        tried = {p for u in units for p in u}
                        extras = [p for p in fallback_pool if p not in tried]
                        # Allow extra recovery headroom up to 600 MB if first downloaded file was genuinely corrupt (e.g. capslpdb/brux1.edf 231 MB)
                        recovery_dataset_cap = max(STRAT_DATASET_CAP, stats["bytes_downloaded"] + 320 * 1024 * 1024)
                        recovery_dataset_cap = min(recovery_dataset_cap, 650 * 1024 * 1024)
                        for cand in _stratified_pick(extras, min(6, len(extras))):
                            if any(
                                d.get("ok") and isinstance(d.get("signal_qc"), dict) and d["signal_qc"].get("qc_status") != "unusable_empty_or_corrupt"
                                for d in raw_waveform_decodes
                            ):
                                break
                            rem = recovery_dataset_cap - stats["bytes_downloaded"]
                            if rem < 1024 * 1024:
                                break
                            if cand.lower().endswith(".hea"):
                                lp = _download_wfdb_unit(
                                    base_url, cand, ws, sess,
                                    per_file_cap=min(STRAT_FALLBACK_SINGLE_CAP, rem),
                                    dataset_cap=recovery_dataset_cap,
                                    stats=stats,
                                    downloaded_map=downloaded_map,
                                    notes=notes,
                                )
                            else:
                                lp = _download_with_budget(
                                    base_url, cand, ws, sess,
                                    per_file_cap=min(STRAT_FALLBACK_SINGLE_CAP, rem),
                                    remaining_budget=rem,
                                    stats=stats,
                                    downloaded_map=downloaded_map,
                                    notes=notes,
                                    allow_head_precheck=False,
                                )
                            if lp is not None and cand in downloaded_map:
                                dec = decode_downloaded_file(lp, role="waveform")
                                raw_waveform_decodes.append(dec)
                                recording_groups.append(("single", [dec]))
                                decoded_records.append(
                                    _compact_decoded_record(cand, "waveform", dec, sha_map.get(cand), downloaded_map[cand][1], base_url=base_url)
                                )

                    # Download up to 2 real clinical/companion tables (<= 50 MB each)
                    comp_done = 0
                    for cp in classified["companions"]:
                        if comp_done >= 2:
                            break
                        rem = max(0, (STRAT_DATASET_CAP + 100 * 1024 * 1024) - stats["bytes_downloaded"])
                        lp = _download_with_budget(
                            base_url, cp, ws, sess,
                            per_file_cap=COMPANION_FILE_CAP,
                            remaining_budget=rem,
                            stats=stats,
                            downloaded_map=downloaded_map,
                            notes=notes,
                            allow_head_precheck=False,
                        )
                        if lp is not None and cp in downloaded_map:
                            dec = decode_downloaded_file(lp, role="companion")
                            companion_decodes.append((cp, dec))
                            decoded_records.append(
                                _compact_decoded_record(cp, "companion", dec, sha_map.get(cp), downloaded_map[cp][1], base_url=base_url)
                            )
                            comp_done += 1

    except (pc.DiskSpaceGuardError, pc.WorkspaceSecurityError, pc.WorkspaceCleanupError):
        raise
    except Exception as exc:
        fatal_err = f"{type(exc).__name__}: {exc}"
        notes.append(f"fatal_exception:{fatal_err}")

    # SafeTempWorkspace has NOW EXITED and deleted <LOCAL_TEMP_DIR>/mbs_verify_tmp/physionet/<safe_id>/!
    cleanup_ok = bool(ws.cleanup_stats.get("deleted_ok", False))
    h_free_after = ws.cleanup_stats.get("h_free_gb_after")
    if h_free_after is None:
        h_free_after = pc.check_disk_free_gb(temp_root, min_free_gb=0.0)
    peak_tmp_bytes = int(ws.cleanup_stats.get("peak_bytes", 0))

    # Build signal_qc_summary
    wf_attempted = len(raw_waveform_decodes)
    wf_ok = [d for d in raw_waveform_decodes if d.get("ok")]
    wf_with_qc = [d for d in wf_ok if isinstance(d.get("signal_qc"), dict)]
    wf_usable = [
        d for d in wf_ok
        if (
            (isinstance(d.get("signal_qc"), dict) and d["signal_qc"].get("non_trivial_channels_count", 0) >= 1)
            or (d.get("format") == "VITAL" and d.get("signal_qc") is None)
        )
    ]

    qc_counts: Dict[str, int] = {}
    worst_qc: Optional[str] = None
    max_nan = 0.0
    max_clip = 0.0
    any_int24 = False
    tot_flat = 0
    tot_active = 0
    fs_set: Set[float] = set()
    mods_set: Set[str] = set()
    fmts_set: Set[str] = set()
    tot_dur = 0.0

    for d in wf_ok:
        if d.get("format"):
            fmts_set.add(str(d["format"]))
        if isinstance(d.get("sampling_rate_hz"), (int, float)) and d["sampling_rate_hz"] > 0:
            fs_set.add(round(float(d["sampling_rate_hz"]), 3))
        if isinstance(d.get("duration_sec"), (int, float)) and d["duration_sec"] > 0:
            tot_dur += float(d["duration_sec"])
        for m in (d.get("modalities_detected") or []):
            mods_set.add(str(m))
        qc = d.get("signal_qc")
        if isinstance(qc, dict):
            st = str(qc.get("qc_status") or "unknown")
            qc_counts[st] = qc_counts.get(st, 0) + 1
            if worst_qc is None or QC_SEVERITY.get(st, 0) > QC_SEVERITY.get(worst_qc, 0):
                worst_qc = st
            max_nan = max(max_nan, float(qc.get("nan_inf_frac") or 0.0))
            max_clip = max(max_clip, float(qc.get("clipped_frac") or 0.0))
            if qc.get("int24_min_sentinel_detected"):
                any_int24 = True
            tot_flat += len(qc.get("flatline_channels") or [])
            tot_active += int(qc.get("non_trivial_channels_count") or 0)

    sha_verified = sum(1 for r in decoded_records if r.get("sha256_match") is True)
    sha_mismatch = sum(1 for r in decoded_records if r.get("sha256_match") is False)

    signal_qc_summary = {
        "waveforms_attempted": wf_attempted,
        "waveforms_decoded_ok": len(wf_ok),
        "waveforms_usable": len(wf_usable),
        "formats_decoded": sorted(fmts_set),
        "modalities_decoded": sorted(mods_set),
        "sampling_rates_hz": sorted(fs_set)[:12],
        "total_duration_sec_decoded": round(tot_dur, 3),
        "worst_qc_status": worst_qc,
        "qc_status_counts": qc_counts,
        "max_nan_inf_frac": round(max_nan, 6),
        "max_clipped_frac": round(max_clip, 6),
        "any_int24_min_sentinel": any_int24,
        "total_flatline_channels": tot_flat,
        "total_active_channels": tot_active,
        "sha256_verified_count": sha_verified,
        "sha256_mismatch_count": sha_mismatch,
    }

    # Strict L4 sync evaluation
    l4_sync_result = _evaluate_dataset_l4(recording_groups, str(row.get("sync_evidence_level") or "unknown"))

    # Build companion_qc_summary
    comp_tables: List[Dict[str, Any]] = []
    comp_ok_cnt = 0
    for cp, cdec in companion_decodes:
        if cdec.get("ok"):
            comp_ok_cnt += 1
        tqc = (cdec.get("metadata") or {}).get("tabular_qc") or {}
        comp_tables.append(
            {
                "rel_path": cp,
                "ok": bool(cdec.get("ok")),
                "format": cdec.get("format"),
                "encoding": tqc.get("encoding"),
                "n_rows": tqc.get("n_rows"),
                "n_cols": tqc.get("n_cols"),
                "columns_sample": (tqc.get("column_names") or [])[:20],
                "missingness_rate": tqc.get("missingness_rate"),
                "error": cdec.get("error"),
            }
        )
    companion_qc_summary = {
        "companions_attempted": len(companion_decodes),
        "companions_decoded_ok": comp_ok_cnt,
        "tables": comp_tables,
    }

    # Honest live_status assignment
    if not inventory["ok"] or stats["files_downloaded"] == 0:
        if inventory["ok"] and wf_attempted == 0 and stats["files_attempted"] == 0:
            live_status = "EMPTY_OR_NO_WAVEFORM"
            download_mode = "none_empty"
        else:
            live_status = "BLOCKED_NET_OR_PORTAL"
    elif wf_attempted == 0:
        live_status = "EMPTY_OR_NO_WAVEFORM"
        notes.append("no_waveform_files_identified_in_inventory")
    elif len(wf_usable) == 0:
        # Distinguish annotation/RR-only text or zero-signal WFDB annotation headers vs genuine corrupt waveforms
        all_no_signal_meta = all(
            (d.get("ok") and d.get("signal_qc") is None and d.get("format") in ("TEXT", "TABULAR_CSV", "TABULAR_TSV", "EDF+_ANNOTATIONS", "BDF+_ANNOTATIONS"))
            or (not d.get("ok") and "n_signals=0" in str(d.get("error") or ""))
            for d in raw_waveform_decodes
        )
        if all_no_signal_meta:
            live_status = "EMPTY_OR_NO_WAVEFORM"
            notes.append("downloaded_files_contain_no_numeric_waveform_signals_only_text_or_annotations")
        else:
            live_status = "FAIL_CORRUPT_OR_UNREADABLE"
    else:
        caveats: List[str] = []
        if len(wf_usable) < wf_attempted:
            caveats.append(f"partial_waveform_decode:{len(wf_usable)}/{wf_attempted}")
        if sha_mismatch > 0:
            caveats.append(f"sha256_mismatches:{sha_mismatch}")
        if worst_qc in ("minor_warnings", "severe_artifacts", "unusable_empty_or_corrupt"):
            caveats.append(f"signal_qc_{worst_qc}")
        if any(d.get("format") == "VITAL" and d.get("signal_qc") is None for d in wf_usable):
            caveats.append("vital_magic_verified_no_wav_packets_decoded")
        if any("plain_text_range_prefix:" in n for n in notes):
            caveats.append("large_plain_text_csv_range_prefix_used")
        if any("horizontal_transposed_csv_fast_parsed" in (d.get("warnings") or []) for d in wf_usable):
            caveats.append("horizontal_transposed_csv_missing_embedded_fs")
        if any("numeric_tabular_waveform_parsed" in (d.get("warnings") or []) and d.get("sampling_rate_hz") is None for d in wf_usable):
            caveats.append("tabular_waveform_missing_embedded_fs")
        if not cleanup_ok:
            caveats.append("tmp_cleanup_failed")
        if fatal_err:
            caveats.append("nonfatal_exception_caught")

        if caveats:
            live_status = "PASS_WITH_CAVEATS"
            notes.extend(caveats)
        else:
            live_status = "PASS_READY"

    # Hard invariant: never allow l4_verified=True on non-PASS live_status!
    if live_status not in ("PASS_READY", "PASS_WITH_CAVEATS") and l4_sync_result.get("l4_verified"):
        l4_sync_result["l4_verified"] = False
        l4_sync_result["verified_modalities"] = []
        l4_sync_result["verified_sync_level"] = l4_sync_result.get("previous_sync_level")
        l4_sync_result["reason"] = f"revoked_due_to_live_status:{live_status}"

    elapsed = round(time.monotonic() - t0, 3)

    return {
        "global_id": gid,
        "dataset_id": ds_id,
        "source_track": src_track,
        "slug": row.get("slug"),
        "version": row.get("version"),
        "files_base_url": base_url,
        "priority": row.get("priority"),
        "manifest_download_strategy": row.get("download_strategy"),
        "live_status": live_status,
        "verified_utc": pc.utc_now_iso(),
        "download_mode": download_mode,
        "files_attempted": int(stats["files_attempted"]),
        "files_downloaded": int(stats["files_downloaded"]),
        "bytes_downloaded": int(stats["bytes_downloaded"]),
        "decoded_files": decoded_records,
        "signal_qc_summary": signal_qc_summary,
        "l4_sync_result": l4_sync_result,
        "companion_qc_summary": companion_qc_summary,
        "tmp_cleanup_ok": bool(cleanup_ok),
        "h_free_gb_after": float(h_free_after),
        "peak_tmp_bytes": peak_tmp_bytes,
        "inventory_total_files": len(inventory.get("all_paths") or []),
        "elapsed_sec": elapsed,
        "notes": notes[:40],
    }


# ---------------------------------------------------------------------------
# Offline Self-Test (Local Mock HTTP Server in tempfile.TemporaryDirectory())
# ---------------------------------------------------------------------------


def run_self_test() -> int:
    """Verify full Track 1 pipeline offline using a local HTTP mock PhysioNet server."""
    import http.server
    import socketserver

    with tempfile.TemporaryDirectory(prefix="mbs_t1_selftest_") as td:
        root = Path(td)
        srv_root = root / "physionet_mock"
        tmp_ws_root = root / "tmp_ws"
        out_jsonl = root / "receipts" / "track1_test.jsonl"

        # Dataset 1: Small multi-modal WFDB (ECG + RESP + PPG, fmt 16) + clinical CSV -> full_dataset + L4 PASS!
        ds1_dir = srv_root / "files" / "mock-multimodal" / "1.0.0"
        ds1_dir.mkdir(parents=True)
        fs = 250
        n_frames = 2500  # 10 sec
        t = np.arange(n_frames) / fs
        ecg = (np.sin(2 * np.pi * 1.2 * t) * 1000).astype("<i2")
        ppg = (np.sin(2 * np.pi * 1.2 * t + 0.5) * 800).astype("<i2")
        resp = (np.sin(2 * np.pi * 0.25 * t) * 600).astype("<i2")
        interleaved = np.stack([ecg, ppg, resp], axis=1).reshape(-1)
        dat_path = ds1_dir / "rec01.dat"
        dat_path.write_bytes(interleaved.tobytes())
        hea_path = ds1_dir / "rec01.hea"
        hea_path.write_text(
            f"rec01 3 {fs} {n_frames}\n"
            "rec01.dat 16 1000/mV 12 0 0 0 0 ECG II\n"
            "rec01.dat 16 1000/nu 12 0 0 0 0 PLETH\n"
            "rec01.dat 16 1000/nu 12 0 0 0 0 RESP\n",
            encoding="utf-8",
        )
        csv_path = ds1_dir / "clinical_data.csv"
        csv_path.write_text("subject_id,age,diagnosis\nS01,45,Normal sinus rhythm\nS02,62,Atrial fibrillation\n", encoding="utf-8")
        (ds1_dir / "RECORDS").write_text("rec01\n", encoding="utf-8")
        sha_lines = []
        for fn in ("rec01.hea", "rec01.dat", "clinical_data.csv", "RECORDS"):
            h = hashlib.sha256((ds1_dir / fn).read_bytes()).hexdigest()
            sha_lines.append(f"{h} {fn}")
        (ds1_dir / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

        # Dataset 2: Multi-segment WFDB (MIMIC style) -> stratified_real_files + L4 PASS!
        ds2_dir = srv_root / "files" / "mock-mimic" / "1.0"
        seg_dir = ds2_dir / "30" / "3000001"
        seg_dir.mkdir(parents=True)
        (seg_dir / "3000001_0001.dat").write_bytes(interleaved.tobytes())
        (seg_dir / "3000001_0001.hea").write_text(
            f"3000001_0001 3 {fs} {n_frames}\n"
            "3000001_0001.dat 16 1000/mV 12 0 0 0 0 II\n"
            "3000001_0001.dat 16 1000/nu 12 0 0 0 0 PLETH\n"
            "3000001_0001.dat 16 1000/mmHg 12 0 0 0 0 ABP\n",
            encoding="utf-8",
        )
        (seg_dir / "3000001_layout.hea").write_text(
            f"3000001_layout 3 {fs} 0\n"
            "~ 0 1000/mV 12 0 0 0 0 II\n"
            "~ 0 1000/nu 12 0 0 0 0 PLETH\n"
            "~ 0 1000/mmHg 12 0 0 0 0 ABP\n",
            encoding="utf-8",
        )
        (seg_dir / "3000001.hea").write_text(
            f"3000001/3 3 {fs} {n_frames}\n"
            "3000001_layout 0\n"
            "~ 500\n"
            f"3000001_0001 {n_frames}\n",
            encoding="utf-8",
        )
        (ds2_dir / "RECORDS-waveforms").write_text("30/3000001/3000001\n", encoding="utf-8")

        # Dataset 3: Empatica E4 wearable bundle (BVP.csv + EDA.csv) -> L4 PASS!
        ds3_dir = srv_root / "files" / "mock-empatica" / "1.0.0"
        s1_dir = ds3_dir / "S01"
        s1_dir.mkdir(parents=True)
        bvp_vals = "\n".join(f"{math.sin(i * 0.1):.4f}" for i in range(640))
        eda_vals = "\n".join(f"{1.5 + 0.1 * math.cos(i * 0.2):.4f}" for i in range(40))
        (s1_dir / "BVP.csv").write_text(f"1600000000.00\n64.00\n{bvp_vals}\n", encoding="utf-8")
        (s1_dir / "EDA.csv").write_text(f"1600000000.00\n4.00\n{eda_vals}\n", encoding="utf-8")
        sha3 = []
        for rp in ("S01/BVP.csv", "S01/EDA.csv"):
            h = hashlib.sha256((ds3_dir / rp).read_bytes()).hexdigest()
            sha3.append(f"{h} {rp}")
        (ds3_dir / "SHA256SUMS.txt").write_text("\n".join(sha3) + "\n", encoding="utf-8")

        # Dataset 4: Corrupt/404 blocked negative control
        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, directory=str(srv_root), **kwargs)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        with socketserver.TCPServer(("127.0.0.1", 0), QuietHandler) as httpd:
            port = httpd.server_address[1]
            th = threading.Thread(target=httpd.serve_forever, daemon=True)
            th.start()
            try:
                base = f"http://127.0.0.1:{port}/files"
                rows = [
                    {
                        "global_id": "test:mock-multimodal",
                        "dataset_id": "mock-multimodal",
                        "source_track": "ecg",
                        "slug": "mock-multimodal",
                        "version": "1.0.0",
                        "files_base_url": f"{base}/mock-multimodal/1.0.0/",
                        "records_url": f"{base}/mock-multimodal/1.0.0/RECORDS",
                        "sha256sums_url": f"{base}/mock-multimodal/1.0.0/SHA256SUMS.txt",
                        "storage_gb_declared": 0.001,
                        "sync_evidence_level": "L3_shared_container_or_hardware_clock",
                        "priority": 1,
                        "download_strategy": "full_if_under_250mb",
                    },
                    {
                        "global_id": "test:mock-mimic",
                        "dataset_id": "mock-mimic",
                        "source_track": "ppg",
                        "slug": "mock-mimic",
                        "version": "1.0",
                        "files_base_url": f"{base}/mock-mimic/1.0/",
                        "records_url": f"{base}/mock-mimic/1.0/RECORDS",
                        "sha256sums_url": f"{base}/mock-mimic/1.0/SHA256SUMS.txt",
                        "storage_gb_declared": 500.0,
                        "sync_evidence_level": "L3_shared_container_or_hardware_clock",
                        "priority": 1,
                        "download_strategy": "stratified_per_file",
                    },
                    {
                        "global_id": "test:mock-empatica",
                        "dataset_id": "mock-empatica",
                        "source_track": "multimodal-psg-eog",
                        "slug": "mock-empatica",
                        "version": "1.0.0",
                        "files_base_url": f"{base}/mock-empatica/1.0.0/",
                        "records_url": f"{base}/mock-empatica/1.0.0/RECORDS",
                        "sha256sums_url": f"{base}/mock-empatica/1.0.0/SHA256SUMS.txt",
                        "storage_gb_declared": 1.0,
                        "sync_evidence_level": "L3_shared_container_or_hardware_clock",
                        "priority": 1,
                        "download_strategy": "stratified_per_file",
                    },
                    {
                        "global_id": "test:mock-404",
                        "dataset_id": "mock-404",
                        "source_track": "ecg",
                        "slug": "mock-404",
                        "version": "1.0.0",
                        "files_base_url": f"{base}/mock-404/1.0.0/",
                        "records_url": f"{base}/mock-404/1.0.0/RECORDS",
                        "sha256sums_url": f"{base}/mock-404/1.0.0/SHA256SUMS.txt",
                        "storage_gb_declared": 1.0,
                        "sync_evidence_level": "L0_single_modality",
                        "priority": 2,
                        "download_strategy": "stratified_per_file",
                    },
                ]
                store = pc.ReceiptStore(out_jsonl)
                for r in rows:
                    rec = audit_single_dataset(r, temp_root=tmp_ws_root, min_free_gb=0.0)
                    store.append(rec)

                all_recs = {x["global_id"]: x for x in store.load_all()}
                assert all_recs["test:mock-multimodal"]["live_status"] == "PASS_READY", all_recs["test:mock-multimodal"]
                assert all_recs["test:mock-multimodal"]["download_mode"] == "full_dataset"
                assert all_recs["test:mock-multimodal"]["l4_sync_result"]["l4_verified"] is True
                assert all_recs["test:mock-multimodal"]["companion_qc_summary"]["companions_decoded_ok"] >= 2
                assert all_recs["test:mock-multimodal"]["tmp_cleanup_ok"] is True

                assert all_recs["test:mock-mimic"]["live_status"] == "PASS_READY", all_recs["test:mock-mimic"]
                assert all_recs["test:mock-mimic"]["download_mode"] == "stratified_real_files"
                assert all_recs["test:mock-mimic"]["l4_sync_result"]["l4_verified"] is True
                assert all_recs["test:mock-mimic"]["tmp_cleanup_ok"] is True

                assert all_recs["test:mock-empatica"]["live_status"] == "PASS_READY", all_recs["test:mock-empatica"]
                assert all_recs["test:mock-empatica"]["l4_sync_result"]["l4_verified"] is True
                assert all_recs["test:mock-empatica"]["tmp_cleanup_ok"] is True

                assert all_recs["test:mock-404"]["live_status"] == "BLOCKED_NET_OR_PORTAL", all_recs["test:mock-404"]
                assert all_recs["test:mock-404"]["tmp_cleanup_ok"] is True

                # Verify zero leftover files under tmp_ws_root/physionet
                pn_tmp = tmp_ws_root / "physionet"
                leftover = list(pn_tmp.iterdir()) if pn_tmp.exists() else []
                assert len(leftover) == 0, f"Leftover dirs: {leftover}"

                # Regression checks for Gate 2 P1 PhysioNet channel/unit disambiguation (5x P1)
                assert _classify_physionet_channel("Abdomen_1", "mV", ["ECG", "Abdomen_1"]) == "ECG"
                assert _classify_physionet_channel("o2", "mmHg", ["ecg", "abp", "o2", "co2"]) == "RESP"
                assert _classify_physionet_channel("O2", "uV", ["Fp1", "O1", "O2"]) == "EEG"
                assert _classify_physionet_channel("EMP_DERIVED_HR", "", ["EMP_DERIVED_HR"]) == "OTHER"
                assert _classify_physionet_channel("patch_ACC_lat", "mg", ["patch_ECG", "patch_ACC_lat"]) == "ACC_IMU"
                assert _classify_physionet_channel("RHC_pressure", "mmHg", ["patch_ECG", "RHC_pressure"]) == "ABP_BP"
                assert _classify_physionet_channel("chest_ecg", "mV", ["chest_ecg", "wrist_ppg"]) == "ECG"
                assert _classify_physionet_channel("sample_times_for_all_signals_apart_from_ecg", "s", ["chest_ecg"]) == "OTHER"

                print(
                    "SELF-TEST PASS: 4/4 mock datasets + 8/8 PhysioNet modality disambiguation checks verified "
                    "(full WFDB + L4 + companion CSV, multi-segment MIMIC WFDB + L4, "
                    "Empatica E4 CSV bundle + L4, 404 negative control, 0 leftover temp dirs)."
                )
                return 0
            finally:
                httpd.shutdown()


# ---------------------------------------------------------------------------
# Main Runner
# ---------------------------------------------------------------------------


def main() -> int:
    ap = argparse.ArgumentParser(description="Track 1 PhysioNet Live Download & Binary Decoding Audit")
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--workers", type=int, default=3, help="Polite PhysioNet concurrency (1..3)")
    ap.add_argument("--limit", type=int, default=0, help="Optional cap on number of datasets to run")
    ap.add_argument("--only", type=str, default="", help="Optional comma-separated global_id or slug filter")
    ap.add_argument("--self-test", action="store_true", help="Run offline mock-server self-test (no network, no H:)")
    args = ap.parse_args()

    if args.self_test:
        return run_self_test()

    workers = max(1, min(3, int(args.workers)))
    rows: List[Dict[str, Any]] = []
    with args.manifest.open("r", encoding="utf-8") as f:
        for ln in f:
            s = ln.strip()
            if s:
                rows.append(json.loads(s))

    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        rows = [r for r in rows if r["global_id"] in wanted or r.get("slug") in wanted or r["dataset_id"] in wanted]

    # Run Priority 1 first, then Priority 2 (manifest is already ordered, preserve stable sort)
    rows.sort(key=lambda r: (int(r.get("priority") or 2), r["global_id"]))
    if args.limit and args.limit > 0:
        rows = rows[: args.limit]

    store = pc.ReceiptStore(args.out)
    pending = [r for r in rows if not store.has(r["global_id"])]
    total_target = len(rows)
    already_done = total_target - len(pending)

    print(
        f"[Track1-PhysioNet] manifest={total_target} | already_done={already_done} | "
        f"pending={len(pending)} | workers={workers} | out={args.out}",
        flush=True,
    )
    if not pending:
        print("[Track1-PhysioNet] All target datasets already completed in ReceiptStore.", flush=True)
        return 0

    # Pre-check H: free space before starting batch
    h_free = pc.check_disk_free_gb(pc.TEMP_ROOT, min_free_gb=30.0)
    print(f"[Track1-PhysioNet] H: free before start = {h_free:.2f} GB", flush=True)

    done_cnt = already_done
    status_counts: Dict[str, int] = {}
    l4_cnt = 0
    total_bytes_session = 0
    t_start = time.monotonic()

    def _run_one(r: Dict[str, Any]) -> Dict[str, Any]:
        rec = audit_single_dataset(r, temp_root=pc.TEMP_ROOT, min_free_gb=30.0)
        store.append(rec)
        return rec

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_run_one, r): r for r in pending}
        for fut in as_completed(futs):
            r = futs[fut]
            try:
                rec = fut.result()
                done_cnt += 1
                st = rec["live_status"]
                status_counts[st] = status_counts.get(st, 0) + 1
                if (rec.get("l4_sync_result") or {}).get("l4_verified"):
                    l4_cnt += 1
                total_bytes_session += int(rec.get("bytes_downloaded") or 0)
                elapsed = time.monotonic() - t_start
                print(
                    f"  [{done_cnt:3d}/{total_target}] {rec['global_id']} -> {st} "
                    f"| mode={rec['download_mode']} | dl={rec['files_downloaded']}f/{rec['bytes_downloaded']/1e6:.1f}MB "
                    f"| L4={rec['l4_sync_result']['l4_verified']} | t={rec['elapsed_sec']:.1f}s "
                    f"| H_free={rec['h_free_gb_after']:.1f}GB | wall={elapsed:.0f}s",
                    flush=True,
                )
            except Exception as exc:
                print(f"  [ERROR] {r['global_id']}: {type(exc).__name__}: {exc}", flush=True)
                raise

    # Final cleanup verification of <LOCAL_TEMP_DIR>/mbs_verify_tmp/physionet/
    track_tmp_dir = pc.TEMP_ROOT / "physionet"
    if track_tmp_dir.exists():
        leftover = list(track_tmp_dir.iterdir())
        if not leftover:
            try:
                track_tmp_dir.rmdir()
            except OSError:
                pass

    all_final = store.load_all()
    final_statuses: Dict[str, int] = {}
    final_l4 = 0
    final_bytes = 0
    for rec in all_final:
        st = rec["live_status"]
        final_statuses[st] = final_statuses.get(st, 0) + 1
        if (rec.get("l4_sync_result") or {}).get("l4_verified"):
            final_l4 += 1
        final_bytes += int(rec.get("bytes_downloaded") or 0)

    print(
        f"[Track1-PhysioNet] COMPLETE: {len(all_final)}/{total_target} receipts | "
        f"statuses={final_statuses} | L4_verified={final_l4} | "
        f"total_dl={final_bytes / (1024**3):.3f} GiB | "
        f"tmp_dir_exists={track_tmp_dir.exists()}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
