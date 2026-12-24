# -*- coding: utf-8 -*-
"""Track 4 Live Real-File Download, Parsing & H:-Drive Cleanup Probe (v2).

Covers ALL 71 open_direct entries in manifests/track4_companions.jsonl:
  - signal-text-qa (48)
  - companion-clinical-ehr (23)

Strict rules:
  - Uses SafeTempWorkspace('companions', safe_id, min_free_gb=30.0) for EVERY dataset.
  - Deletes downloaded temp files immediately after parsing and before flushing receipt.
  - Never touches pre-existing <LOCAL_TEMP_DIR>/ folders.
  - Strict UTF-8 without BOM; atomic resume-safe JSONL receipts via ReceiptStore.
  - Canonical live_status aligned with synthesize_live_audit.py:
      PASS_READY | PASS_WITH_CAVEATS | BLOCKED_NET_OR_PORTAL |
      EMPTY_OR_NO_WAVEFORM | FAIL_CORRUPT_OR_UNREADABLE
"""

from __future__ import annotations

import argparse
import ast
import collections
import concurrent.futures
import csv
import gzip
import hashlib
import io
import json
import math
import os
import pickletools
import re
import statistics
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore

import h5py
import numpy as np
import numpy.lib.format as np_format
import openpyxl
import pandas as pd
import pyarrow.parquet as pq
import requests
import scipy.io
from bs4 import BeautifulSoup

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import biosignal_decoders as bd
import probe_common as pc

MANIFEST_PATH = SCRIPT_DIR / "manifests" / "track4_companions.jsonl"
RECEIPTS_PATH = SCRIPT_DIR / "receipts" / "track4_companions.jsonl"
TRACK_NAME = "companions"

_HOST_LOCKS: Dict[str, threading.Semaphore] = {}
_HOST_LOCKS_GUARD = threading.Lock()


def _host_sem(host: str, limit: int = 2) -> threading.Semaphore:
    key = host.lower().strip()
    with _HOST_LOCKS_GUARD:
        if key not in _HOST_LOCKS:
            _HOST_LOCKS[key] = threading.Semaphore(limit)
        return _HOST_LOCKS[key]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _safe_dest(ws: pc.SafeTempWorkspace, rel_name: str, subdir: str = "") -> Path:
    norm = str(rel_name).replace("\\", "/").strip("/")
    base = norm.rsplit("/", 1)[-1] if "/" in norm else norm
    low = base.lower()
    for multi in (".tar.gz", ".csv.gz", ".tsv.gz", ".jsonl.gz", ".nii.gz"):
        if low.endswith(multi):
            ext = multi
            break
    else:
        ext = Path(base).suffix
        if len(ext) > 12 or not re.match(r"^\.[A-Za-z0-9_+.-]+$", ext):
            ext = ""
    stem = base[: len(base) - len(ext)] if ext else base
    h = hashlib.sha1(norm.encode("utf-8", errors="replace")).hexdigest()[:8]
    safe_stem = pc.sanitize_id(stem, max_len=48)
    fname = f"{safe_stem}_{h}{ext}"
    if subdir:
        return ws.safe_path(f"{pc.sanitize_id(subdir, max_len=32)}/{fname}")
    return ws.safe_path(fname)


def _http_get_json(
    url: str,
    session: requests.Session,
    timeout: float = 35.0,
    retries: int = 3,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[Any], Optional[int], Optional[str]]:
    last_err = None
    last_code = None
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    for attempt in range(retries + 1):
        try:
            r = session.get(url, timeout=timeout, allow_redirects=True, headers=req_headers)
            last_code = r.status_code
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(min(20.0, 1.2 * (2 ** attempt)))
                continue
            if r.status_code != 200:
                return None, r.status_code, f"HTTP {r.status_code}"
            return r.json(), r.status_code, None
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(min(15.0, 1.0 * (2 ** attempt)))
    return None, last_code, last_err or "json_fetch_failed"


def _http_get_text(
    url: str,
    session: requests.Session,
    timeout: float = 35.0,
    retries: int = 3,
    headers: Optional[Dict[str, str]] = None,
    max_bytes: int = 4 * 1024 * 1024,
) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    last_err = None
    last_code = None
    final_url = url
    for attempt in range(retries + 1):
        try:
            with session.get(url, timeout=timeout, allow_redirects=True, headers=headers or {}, stream=True) as r:
                last_code = r.status_code
                final_url = r.url
                if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(min(20.0, 1.2 * (2 ** attempt)))
                    continue
                if r.status_code != 200:
                    return None, r.status_code, final_url, f"HTTP {r.status_code}"
                chunks: List[bytes] = []
                got = 0
                for chunk in r.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    chunks.append(chunk)
                    got += len(chunk)
                    if got >= max_bytes:
                        break
                raw = b"".join(chunks)
                enc = r.encoding or "utf-8"
                try:
                    txt = raw.decode(enc, errors="replace")
                except LookupError:
                    txt = raw.decode("utf-8", errors="replace")
                return txt, r.status_code, final_url, None
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < retries:
                time.sleep(min(15.0, 1.0 * (2 ** attempt)))
    return None, last_code, final_url, last_err or "text_fetch_failed"


def _download_bounded_range(
    url: str,
    dest: Path,
    *,
    range_bytes: int = 20 * 1024 * 1024,
    timeout: float = 60.0,
    session: requests.Session,
) -> Dict[str, Any]:
    """Download a bounded HTTP Range prefix (0..range_bytes-1) cleanly for oversized text/JSON/CSV files."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    h = hashlib.sha256()
    n_bytes = 0
    headers = {"Range": f"bytes=0-{range_bytes - 1}"}
    try:
        with session.get(url, stream=True, allow_redirects=True, timeout=timeout, headers=headers) as r:
            if r.status_code not in (200, 206):
                return {
                    "ok": False,
                    "url": url,
                    "final_url": r.url,
                    "dest": str(dest),
                    "status_code": r.status_code,
                    "bytes_downloaded": 0,
                    "sha256": "",
                    "elapsed_sec": round(time.monotonic() - t0, 4),
                    "is_partial_range": True,
                    "error": f"HTTP {r.status_code}",
                }
            with dest.open("wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    if n_bytes + len(chunk) > range_bytes:
                        chunk = chunk[: range_bytes - n_bytes]
                    if chunk:
                        f.write(chunk)
                        h.update(chunk)
                        n_bytes += len(chunk)
                    if n_bytes >= range_bytes:
                        break
            elapsed = max(1e-6, time.monotonic() - t0)
            return {
                "ok": n_bytes > 0,
                "url": url,
                "final_url": r.url,
                "dest": str(dest),
                "status_code": r.status_code,
                "bytes_downloaded": n_bytes,
                "sha256": h.hexdigest(),
                "elapsed_sec": round(elapsed, 4),
                "mb_per_sec": round((n_bytes / (1024 * 1024)) / elapsed, 4),
                "is_partial_range": True,
                "content_range": r.headers.get("Content-Range", ""),
                "error": None if n_bytes > 0 else "0 bytes downloaded",
            }
    except Exception as exc:
        if dest.exists():
            try:
                dest.unlink()
            except OSError:
                pass
        return {
            "ok": False,
            "url": url,
            "final_url": url,
            "dest": str(dest),
            "status_code": None,
            "bytes_downloaded": 0,
            "sha256": "",
            "elapsed_sec": round(time.monotonic() - t0, 4),
            "is_partial_range": True,
            "error": f"{type(exc).__name__}: {exc}",
        }


# ---------------------------------------------------------------------------
# GET-Only Remote ZIP TOC & Single-Member Range Extraction
# (Works on Figshare S3 GET-presigned URLs, OSF, Zenodo, HF without HEAD!)
# ---------------------------------------------------------------------------


def _parse_cd_full(cd_bytes: bytes) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    pos = 0
    end = len(cd_bytes)
    while pos + 46 <= end:
        if cd_bytes[pos : pos + 4] != b"PK\x01\x02":
            break
        (
            _vm, _vn, flags, comp_method, _mt, _md, crc32,
            comp_size, uncomp_size, fname_len, extra_len, comment_len,
            _ds, _ia, _ea, rel_off,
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

        entries.append({
            "filename": filename,
            "compressed_size": int(comp_size),
            "uncompressed_size": int(uncomp_size),
            "compress_method": int(comp_method),
            "crc32": int(crc32),
            "local_header_offset": int(rel_off),
            "is_dir": filename.endswith("/"),
        })
        pos = cm_end
    return entries


def _remote_zip_inspect_get_only(
    url: str,
    total_size: Optional[int],
    session: requests.Session,
    timeout: float = 45.0,
    max_cd_bytes: int = 25 * 1024 * 1024,
) -> Dict[str, Any]:
    """Inspect a remote ZIP TOC strictly using HTTP GET + Range (never HEAD!)."""
    def _get_range(start: int, end: int) -> Tuple[Optional[bytes], Optional[int], Optional[str]]:
        for attempt in range(3):
            try:
                r = session.get(
                    url,
                    headers={"Range": f"bytes={start}-{end}"},
                    allow_redirects=True,
                    timeout=timeout,
                )
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if r.status_code == 206:
                    tot = None
                    m = re.search(r"/(\d+)$", r.headers.get("Content-Range", ""))
                    if m:
                        tot = int(m.group(1))
                    return r.content, tot, None
                if r.status_code == 200 and start == 0 and len(r.content) <= max_cd_bytes:
                    return r.content, len(r.content), None
                return None, None, f"GET Range HTTP {r.status_code}"
            except Exception as exc:
                if attempt < 2:
                    time.sleep(1.5)
                else:
                    return None, None, f"{type(exc).__name__}: {exc}"
        return None, None, "range_failed"

    if not total_size or total_size <= 0:
        b0, tot, err = _get_range(0, 0)
        if b0 is None or not tot:
            return {"ok": False, "error": err or "Cannot determine remote ZIP size via GET Range"}
        total_size = tot

    if total_size < 22:
        return {"ok": False, "error": f"Remote ZIP too small ({total_size} B)"}

    tail_len = min(total_size, 65536)
    tail_start = total_size - tail_len
    tail_data, _, err = _get_range(tail_start, total_size - 1)
    if tail_data is None:
        return {"ok": False, "error": err or "Tail Range fetch failed"}

    eocd_idx = tail_data.rfind(b"PK\x05\x06")
    if eocd_idx == -1 or eocd_idx + 22 > len(tail_data):
        return {"ok": False, "error": "ZIP EOCD signature not found in tail"}

    _d, _cd_d, _ed, cd_entries, cd_size, cd_offset, _cl = struct.unpack(
        "<HHHHIIH", tail_data[eocd_idx + 4 : eocd_idx + 22]
    )
    is_zip64 = False
    if cd_entries == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
        is_zip64 = True
        loc_idx = eocd_idx - 20
        if loc_idx < 0 or tail_data[loc_idx : loc_idx + 4] != b"PK\x06\x07":
            return {"ok": False, "error": "ZIP64 EOCD locator missing"}
        z64_off = struct.unpack("<Q", tail_data[loc_idx + 8 : loc_idx + 16])[0]
        if z64_off >= tail_start and (z64_off - tail_start + 56) <= len(tail_data):
            z64_buf = tail_data[z64_off - tail_start : z64_off - tail_start + 56]
        else:
            z64_buf, _, zerr = _get_range(z64_off, z64_off + 55)
            if z64_buf is None or len(z64_buf) < 56:
                return {"ok": False, "error": zerr or "ZIP64 EOCD fetch failed"}
        if z64_buf[:4] != b"PK\x06\x06":
            return {"ok": False, "error": "Invalid ZIP64 EOCD signature"}
        cd_entries, cd_size, cd_offset = struct.unpack("<QQQ", z64_buf[32:56])

    if cd_size > max_cd_bytes:
        return {"ok": False, "error": f"CD size {cd_size} exceeds cap {max_cd_bytes}"}

    if cd_offset >= tail_start and (cd_offset + cd_size) <= tail_start + len(tail_data):
        cd_bytes = tail_data[cd_offset - tail_start : cd_offset - tail_start + cd_size]
    else:
        cd_bytes, _, cerr = _get_range(cd_offset, cd_offset + cd_size - 1)
        if cd_bytes is None:
            return {"ok": False, "error": cerr or "CD Range fetch failed"}

    entries = _parse_cd_full(cd_bytes)
    ext_counts: Dict[str, int] = {}
    for e in entries:
        if not e["is_dir"]:
            ext = Path(e["filename"]).suffix.lower() or "(no_ext)"
            ext_counts[ext] = ext_counts.get(ext, 0) + 1

    return {
        "ok": len(entries) > 0,
        "url": url,
        "total_zip_bytes": total_size,
        "is_zip64": is_zip64,
        "n_entries": len(entries),
        "extensions_summary": ext_counts,
        "entries": entries,
        "range_bytes_fetched": len(tail_data) + (0 if cd_offset >= tail_start else len(cd_bytes)),
        "error": None if entries else "0 entries parsed from Central Directory",
    }


def _extract_member_from_remote_zip(
    url: str,
    entry: Dict[str, Any],
    dest: Path,
    session: requests.Session,
    timeout: float = 90.0,
) -> Dict[str, Any]:
    """Download and CRC32-verify ONE single real member from a multi-GB remote ZIP via HTTP GET Range."""
    comp_size = int(entry["compressed_size"])
    method = int(entry["compress_method"])
    off = int(entry["local_header_offset"])
    if method not in (0, 8):
        return {"ok": False, "bytes_downloaded": 0, "error": f"Unsupported ZIP method {method}"}
    if comp_size <= 0 or comp_size > 60 * 1024 * 1024:
        return {"ok": False, "bytes_downloaded": 0, "error": f"Member compressed size {comp_size} out of bounds"}

    # Fetch local header + filename + extra + compressed payload in ONE GET Range
    pad = 1024 + len(entry["filename"].encode("utf-8", errors="replace"))
    start = off
    end = off + 30 + pad + comp_size - 1
    try:
        r = session.get(url, headers={"Range": f"bytes={start}-{end}"}, allow_redirects=True, timeout=timeout)
        if r.status_code not in (200, 206):
            return {"ok": False, "bytes_downloaded": 0, "error": f"Member GET Range HTTP {r.status_code}"}
        buf = r.content
        if len(buf) < 30 or buf[:4] != b"PK\x03\x04":
            return {"ok": False, "bytes_downloaded": len(buf), "error": "Invalid local file header magic (split archive or bad offset)"}
        l_fname_len, l_extra_len = struct.unpack("<HH", buf[26:30])
        data_start = 30 + l_fname_len + l_extra_len
        data_end = data_start + comp_size
        if data_end > len(buf):
            # Need a tiny follow-up range for the remaining bytes
            r2 = session.get(
                url,
                headers={"Range": f"bytes={start + data_start}-{start + data_end - 1}"},
                allow_redirects=True,
                timeout=timeout,
            )
            if r2.status_code != 206 or len(r2.content) < comp_size:
                return {"ok": False, "bytes_downloaded": len(buf), "error": "Truncated member payload"}
            comp_payload = r2.content[:comp_size]
            dl_bytes = len(buf) + len(r2.content)
        else:
            comp_payload = buf[data_start:data_end]
            dl_bytes = len(buf)

        raw = comp_payload if method == 0 else zlib.decompress(comp_payload, -15)
        actual_crc = zlib.crc32(raw) & 0xFFFFFFFF
        if entry.get("crc32") and actual_crc != int(entry["crc32"]):
            return {"ok": False, "bytes_downloaded": dl_bytes, "error": f"CRC32 mismatch ({actual_crc:#x} != {entry['crc32']:#x})"}

        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        return {
            "ok": True,
            "bytes_downloaded": dl_bytes,
            "uncompressed_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "crc32_verified": True,
            "error": None,
        }
    except Exception as exc:
        return {"ok": False, "bytes_downloaded": 0, "error": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Companion & Text Authenticity Parsers
# ---------------------------------------------------------------------------

_CLINICAL_PAT = re.compile(
    r"\b(sinusrhythmus|sinus\s+rhythm|myocardial|infarction|atrial\s+fibrillation|"
    r"normal\s+ecg|left\s+axis|av\s+block|st-?t|tachycardia|bradycardia|bundle\s+branch|"
    r"ventricular|hypertrophy|reason\s+for\s+admission|patient|clinical\s+summary|"
    r"ischemi|repolarization|qt\s+interval|qrs|premature)\b",
    re.IGNORECASE,
)

_LLM_COT_PAT = re.compile(
    r"(<think>|step\s*1\s*[:.]|\*\*step|\*\*conclusion|let'?s\s+analyze|"
    r"based\s+on\s+the\s+(provided|given)\s+(ecg|eeg|signal|sensor|waveform)|"
    r"in\s+summary,|therefore,\s+the\s+answer|as\s+an\s+ai|chain[- ]of[- ]thought|"
    r"llm_interpretation|1\.\s+\*\*|###\s+)",
    re.IGNORECASE,
)

_TEMPLATE_QA_PAT = re.compile(
    r"^(does\s+this\s+ecg|is\s+there\s+any|what\s+(is|are)\s+the\s+(rhythm|diagnosis|heart\s+rate|abnormality|activity)|"
    r"which\s+of\s+the\s+following|can\s+you\s+(identify|detect|tell)|select\s+the\s+correct)",
    re.IGNORECASE,
)

_QA_KEY_NAMES = {
    "question", "answer", "answers", "conversations", "messages", "prompt",
    "response", "instruction", "input", "output", "cot", "reasoning",
    "choices", "options", "query", "llm_interpretation", "turns", "dialogue", "stem",
}

_CLINICAL_KEY_NAMES = {
    "report", "report_0", "report_1", "scp_codes", "clinical_summary",
    "reason for admission", "diagnosis", "dx", "icd", "gluc", "lab",
    "clinical_data", "chiefcomplaint", "sleep stage", "event", "cap",
}


def _extract_nested_texts(obj: Any, out: List[str], key_hits: collections.Counter, depth: int = 0) -> None:
    if depth > 5 or len(out) >= 600:
        return
    if isinstance(obj, str):
        s = obj.strip()
        if s and s.lower() not in ("nan", "none", "null", "n/a", "na"):
            out.append(s)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower().strip()
            if kl in _QA_KEY_NAMES:
                key_hits[f"qa:{kl}"] += 1
            elif kl in _CLINICAL_KEY_NAMES or kl.startswith("report_"):
                key_hits[f"clin:{kl}"] += 1
            if kl in (
                "value", "content", "text", "question", "answer", "response",
                "prompt", "instruction", "output", "report", "report_0", "report_1",
                "cot", "reasoning", "llm_interpretation", "caption", "sentence",
                "transcript", "word", "passage", "context", "summary", "stem",
                "grounding", "rationale", "explanation",
            ) or kl.startswith("report_"):
                _extract_nested_texts(v, out, key_hits, depth + 1)
            elif kl in ("conversations", "messages", "turns", "qa_pairs", "dialogue", "dialog", "rows", "row", "choices"):
                _extract_nested_texts(v, out, key_hits, depth + 1)
    elif isinstance(obj, list):
        for item in obj[:25]:
            _extract_nested_texts(item, out, key_hits, depth + 1)


def _classify_text_authenticity(
    sample_texts: List[str],
    column_names: Sequence[str],
    key_hits: Optional[collections.Counter] = None,
    declared_auth: Optional[str] = None,
) -> Dict[str, Any]:
    cleaned = [t.strip() for t in sample_texts if isinstance(t, str) and t.strip()]
    cols_lower = {str(c).lower().strip() for c in column_names}
    key_hits = key_hits or collections.Counter()

    if not cleaned:
        return {
            "empirical_text_class": "no_text_strings_found",
            "n_text_samples_inspected": 0,
            "median_text_len": 0.0,
            "mean_text_len": 0.0,
            "max_text_len": 0,
            "clinical_term_hit_rate": 0.0,
            "llm_cot_hit_rate": 0.0,
            "template_prefix_hit_rate": 0.0,
            "unique_prefix_ratio": 0.0,
            "qa_schema_detected": bool(cols_lower & _QA_KEY_NAMES),
            "clinical_schema_detected": bool(cols_lower & _CLINICAL_KEY_NAMES),
            "declared_text_source_authenticity": declared_auth,
        }

    lens = [len(t) for t in cleaned]
    med_len = round(float(statistics.median(lens)), 2)
    mean_len = round(float(sum(lens) / len(lens)), 2)
    max_len = int(max(lens))

    n = len(cleaned)
    clin_hits = sum(1 for t in cleaned if _CLINICAL_PAT.search(t))
    llm_hits = sum(1 for t in cleaned if _LLM_COT_PAT.search(t))
    tpl_hits = sum(1 for t in cleaned if _TEMPLATE_QA_PAT.search(t))
    prefixes = {t[:32].lower() for t in cleaned}
    uniq_prefix_ratio = round(len(prefixes) / max(1, n), 4)

    qa_schema = bool(cols_lower & _QA_KEY_NAMES) or any(k.startswith("qa:") for k in key_hits)
    clin_schema = (
        bool(cols_lower & _CLINICAL_KEY_NAMES)
        or any(c.startswith("report_") for c in cols_lower)
        or any(k.startswith("clin:") for k in key_hits)
    )
    has_llm_col = any(
        any(tok in c for tok in ("llm_", "gpt", "cot", "reasoning", "conversations", "messages"))
        for c in cols_lower
    )

    clin_rate = round(clin_hits / n, 4)
    llm_rate = round(llm_hits / n, 4)
    tpl_rate = round(tpl_hits / n, 4)

    if has_llm_col and (llm_rate >= 0.05 or med_len >= 180):
        emp_class = "llm_synthesized_or_cot_qa"
    elif llm_rate >= 0.12:
        emp_class = "llm_synthesized_or_cot_qa"
    elif qa_schema and (tpl_rate >= 0.10 or (n >= 20 and uniq_prefix_ratio < 0.35)):
        emp_class = "template_or_structured_qa"
    elif qa_schema:
        emp_class = "qa_instruction_corpus"
    elif clin_schema and any(c.startswith("report_") for c in cols_lower):
        emp_class = "machine_ecg_statement_table"
    elif clin_schema and clin_rate >= 0.15:
        emp_class = "authentic_clinical_or_device_report"
    elif clin_rate >= 0.25 and med_len < 300:
        emp_class = "authentic_clinical_or_device_report"
    else:
        emp_class = "natural_language_stimulus_or_tabular_text"

    return {
        "empirical_text_class": emp_class,
        "n_text_samples_inspected": n,
        "median_text_len": med_len,
        "mean_text_len": mean_len,
        "max_text_len": max_len,
        "clinical_term_hit_rate": clin_rate,
        "llm_cot_hit_rate": llm_rate,
        "template_prefix_hit_rate": tpl_rate,
        "unique_prefix_ratio": uniq_prefix_ratio,
        "qa_schema_detected": qa_schema,
        "clinical_schema_detected": clin_schema,
        "declared_text_source_authenticity": declared_auth,
    }


def _decode_parquet_resilient(path: Path) -> Dict[str, Any]:
    """Decode Parquet via biosignal_decoders first; if PyArrow 19 hits page-index histogram bug,
    parse Parquet Thrift metadata cleanly (exact rows/schema/row-groups) and record the PyArrow-19 warning!"""
    dec = bd.decode_tabular_or_text(path)
    if dec.get("ok"):
        return dec
    err = str(dec.get("error") or "")
    if "Repetition level histogram size mismatch" in err:
        try:
            with path.open("rb") as f:
                pf = pq.ParquetFile(f)
                n_rows = int(pf.metadata.num_rows)
                col_names = [str(c) for c in pf.schema_arrow.names]
                n_rgs = int(pf.num_row_groups)
                schema_types = {str(field.name): str(field.type) for field in pf.schema_arrow}
                del pf
            dec["ok"] = True
            dec["error"] = None
            dec["n_channels"] = len(col_names)
            dec["channel_names"] = col_names
            dec["n_samples"] = n_rows
            dec["warnings"] = list(dec.get("warnings") or []) + [
                "pyarrow19_page_index_histogram_mismatch_metadata_verified"
            ]
            dec["metadata"] = {
                "parquet_schema_types": dict(list(schema_types.items())[:30]),
                "tabular_qc": {
                    "encoding": "parquet_binary",
                    "n_rows": n_rows,
                    "n_cols": len(col_names),
                    "sampled_rows": 0,
                    "column_names": col_names,
                    "missingness_rate": None,
                    "num_row_groups": n_rgs,
                },
            }
            return dec
        except Exception as inner:
            dec["error"] = f"{err} (metadata fallback failed: {inner})"
    return dec


def _decode_hdf5_compound_fallback(path: Path) -> Dict[str, Any]:
    """Decode HDF5 via biosignal_decoders, with fallback for compound structured dtypes (e.g. Meta emg2pose!)."""
    dec = bd.decode_hdf5(path)
    if dec.get("ok"):
        return dec
    try:
        with h5py.File(str(path), "r") as hf:
            compound_ds: List[Tuple[str, Any]] = []
            def _visit(name: str, obj: Any) -> None:
                if isinstance(obj, h5py.Dataset) and obj.dtype.names:
                    compound_ds.append((name, obj))
            hf.visititems(_visit)
            if not compound_ds:
                return dec
            ds_name, ds = compound_ds[0]
            fields = list(ds.dtype.names)
            n_rows = int(ds.shape[0]) if ds.ndim >= 1 else 0
            if n_rows <= 0:
                return dec
            # Read bounded slice (up to 40,000 samples)
            n_take = min(n_rows, 40000)
            sl = ds[:n_take]
            fs_hz = None
            if "time" in fields:
                tv = np.asarray(sl["time"], dtype=np.float64)
                diffs = np.diff(tv[np.isfinite(tv)])
                diffs = diffs[diffs > 0]
                if diffs.size > 0:
                    fs_hz = round(1.0 / float(np.median(diffs)), 4)
            # Extract EMG / numeric waveform matrix if present
            ch_names: List[str] = []
            mats: List[np.ndarray] = []
            field_shapes: Dict[str, Any] = {}
            for fn in fields:
                arr = np.asarray(sl[fn])
                field_shapes[fn] = {"shape": list(arr.shape), "dtype": str(arr.dtype)}
                if fn.lower() == "time":
                    continue
                if np.issubdtype(arr.dtype, np.number):
                    if arr.ndim == 2 and arr.shape[0] == n_take:
                        mats.append(arr.astype(np.float64).T)
                        for ci in range(arr.shape[1]):
                            ch_names.append(f"{fn}_{ci}")
                    elif arr.ndim == 1 and arr.shape[0] == n_take:
                        mats.append(arr.astype(np.float64)[None, :])
                        ch_names.append(fn)
            dur = round(n_rows / fs_hz, 4) if (fs_hz and fs_hz > 0) else None
            sig_qc = None
            mods: List[str] = []
            if mats:
                data_2d = np.vstack(mats)
                sig_qc = bd.compute_signal_qc(
                    data_2d, ch_names,
                    per_channel_fs=[fs_hz] * len(ch_names),
                    per_channel_duration=[dur] * len(ch_names),
                )
                mods = bd._modalities_from_names(ch_names)
            dec["ok"] = True
            dec["error"] = None
            dec["format"] = "HDF5_COMPOUND"
            dec["n_channels"] = len(ch_names) or len(fields)
            dec["channel_names"] = ch_names[:40] if ch_names else fields
            dec["sampling_rate_hz"] = fs_hz
            dec["n_samples"] = n_rows
            dec["duration_sec"] = dur
            dec["signal_qc"] = sig_qc
            dec["modalities_detected"] = mods
            dec["metadata"] = {
                "compound_dataset": ds_name,
                "compound_fields": field_shapes,
                "root_attrs": {str(k): str(v)[:120] for k, v in list(hf.attrs.items())[:20]},
            }
            return dec
    except Exception:
        return dec


def _decode_xlsx(path: Path) -> Dict[str, Any]:
    res = {
        "ok": False, "format": "XLSX",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": [], "error": None, "metadata": {},
    }
    try:
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        sheets = list(wb.sheetnames)
        ws = wb[sheets[0]]
        rows_iter = ws.iter_rows(values_only=True)
        header_row = next(rows_iter, None)
        if header_row is None:
            wb.close()
            res["error"] = "Empty XLSX sheet (0 rows)"
            return res
        raw_cols = [str(c).strip() if c is not None else f"col_{i}" for i, c in enumerate(header_row)]
        seen_c: Dict[str, int] = {}
        cols: List[str] = []
        for c in raw_cols:
            seen_c[c] = seen_c.get(c, 0) + 1
            cols.append(c if seen_c[c] == 1 else f"{c}_{seen_c[c]}")
        data_rows: List[Tuple[Any, ...]] = []
        total_rows = 0
        for row in rows_iter:
            if row is None or all(v is None or str(v).strip() == "" for v in row):
                continue
            total_rows += 1
            if len(data_rows) < 20000:
                data_rows.append(row[: len(cols)])
        wb.close()
        df = pd.DataFrame(data_rows, columns=cols) if data_rows else pd.DataFrame(columns=cols)
        text_stats = bd._compute_text_stats_from_df(df) if not df.empty else {}
        miss = bd._df_missingness_rate(df) if not df.empty else 0.0
        sample_texts: List[str] = []
        for col in df.columns:
            if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
                vals = df[col].dropna().astype(str).str.strip()
                vals = vals[vals != ""]
                sample_texts.extend(vals.head(100).tolist())
        res["ok"] = True
        res["n_channels"] = len(cols)
        res["channel_names"] = cols
        res["n_samples"] = total_rows
        res["metadata"] = {
            "sheets": sheets,
            "tabular_qc": {
                "encoding": "xlsx_openxml",
                "n_rows": total_rows,
                "n_cols": len(cols),
                "sampled_rows": len(df),
                "column_names": cols,
                "missingness_rate": miss,
                "text_columns_stats": text_stats,
            },
            "_sample_texts": sample_texts[:400],
        }
        return res
    except Exception as exc:
        res["error"] = f"XLSX decode failure: {type(exc).__name__}: {exc}"
        return res


def _decode_xml(path: Path) -> Dict[str, Any]:
    res = {
        "ok": False, "format": "XML",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": [], "error": None, "metadata": {},
    }
    try:
        tree = ET.parse(str(path))
        root = tree.getroot()
        elem_count = 0
        tags: collections.Counter = collections.Counter()
        texts: List[str] = []
        for elem in root.iter():
            elem_count += 1
            tag = elem.tag.split("}")[-1]
            tags[tag] += 1
            if elem.text and elem.text.strip() and len(texts) < 500:
                texts.append(elem.text.strip())
        res["ok"] = elem_count > 0
        res["n_samples"] = elem_count
        res["n_channels"] = len(tags)
        res["channel_names"] = [t for t, _ in tags.most_common(25)]
        res["metadata"] = {
            "root_tag": root.tag.split("}")[-1],
            "root_attrib": dict(root.attrib),
            "tabular_qc": {
                "encoding": "utf-8",
                "n_rows": elem_count,
                "n_cols": len(tags),
                "column_names": [t for t, _ in tags.most_common(25)],
                "missingness_rate": 0.0,
            },
            "_sample_texts": texts,
        }
        return res
    except Exception as exc:
        res["error"] = f"XML decode failure: {type(exc).__name__}: {exc}"
        return res


def _decode_textgrid(path: Path) -> Dict[str, Any]:
    res = {
        "ok": False, "format": "PRAAT_TEXTGRID",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": [], "error": None, "metadata": {},
    }
    try:
        raw = path.read_bytes()
        enc, is_bin = bd._detect_text_encoding(raw[:65536])
        if is_bin:
            res["error"] = "Binary garbage in TextGrid"
            return res
        txt = raw.decode(enc, errors="replace")
        if "TextGrid" not in txt[:512]:
            res["error"] = "Missing TextGrid header signature"
            return res
        xmin_m = re.search(r"xmin\s*=\s*([0-9.eE+-]+)", txt[:2000])
        xmax_m = re.search(r"xmax\s*=\s*([0-9.eE+-]+)", txt[:2000])
        dur = (float(xmax_m.group(1)) - float(xmin_m.group(1))) if (xmin_m and xmax_m) else None
        tier_names = re.findall(r'name\s*=\s*"([^"]+)"', txt)
        texts = [m.strip() for m in re.findall(r'text\s*=\s*"([^"]*)"', txt) if m.strip()]
        res["ok"] = True
        res["n_channels"] = len(tier_names)
        res["channel_names"] = tier_names[:30]
        res["n_samples"] = len(texts)
        res["duration_sec"] = round(dur, 4) if dur is not None else None
        lens = [len(t) for t in texts]
        res["metadata"] = {
            "tabular_qc": {
                "encoding": enc,
                "n_rows": len(texts),
                "n_cols": len(tier_names),
                "column_names": tier_names[:30],
                "missingness_rate": 0.0,
                "median_interval_text_len": round(float(statistics.median(lens)), 2) if lens else 0.0,
            },
            "_sample_texts": texts[:500],
        }
        return res
    except Exception as exc:
        res["error"] = f"TextGrid decode failure: {type(exc).__name__}: {exc}"
        return res


def _decode_pickle_safe(path: Path, start_offset: int = 0) -> Dict[str, Any]:
    res = {
        "ok": False, "format": "PICKLE_SAFE_INSPECT",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": ["passive_pickletools_inspection_no_code_exec"],
        "error": None, "metadata": {},
    }
    try:
        with path.open("rb") as f:
            if start_offset:
                f.seek(start_offset)
            head = f.read(min(res["file_bytes"] - start_offset, 4 * 1024 * 1024))
        ops = 0
        proto = None
        strings: List[str] = []
        globals_seen: List[str] = []
        stop_seen = False
        try:
            for op, arg, _pos in pickletools.genops(io.BytesIO(head)):
                ops += 1
                if op.name == "PROTO":
                    proto = arg
                elif op.name in ("SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "STRING", "BINSTRING"):
                    if isinstance(arg, str) and arg.strip() and len(strings) < 300:
                        strings.append(arg.strip())
                elif op.name in ("GLOBAL", "STACK_GLOBAL"):
                    if arg and len(globals_seen) < 40:
                        globals_seen.append(str(arg))
                elif op.name == "STOP":
                    stop_seen = True
                    break
                if ops >= 200000:
                    break
        except Exception as inner:
            if ops < 5:
                raise inner
        res["ok"] = ops >= 3
        res["n_samples"] = len(strings) or ops
        res["metadata"] = {
            "pickle_protocol": proto,
            "opcodes_inspected": ops,
            "stop_opcode_seen": stop_seen,
            "globals_referenced": sorted(set(globals_seen))[:20],
            "tabular_qc": {
                "encoding": "python_pickle_binary",
                "n_rows": len(strings),
                "n_cols": 0,
                "column_names": strings[:25],
                "missingness_rate": 0.0,
            },
            "_sample_texts": strings[:300],
        }
        return res
    except Exception as exc:
        res["error"] = f"Safe pickle inspection failure: {type(exc).__name__}: {exc}"
        return res


def _decode_npz_npy_safe(path: Path) -> Dict[str, Any]:
    res = {
        "ok": False,
        "format": "NPZ" if path.name.lower().endswith(".npz") else "NPY",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": [], "error": None, "metadata": {},
    }
    try:
        if path.name.lower().endswith(".npz"):
            with np.load(str(path), allow_pickle=False) as z:
                keys = list(z.files)
                shapes: Dict[str, Any] = {}
                max_rows = 0
                for k in keys[:30]:
                    arr = z[k]
                    shapes[k] = {"shape": list(arr.shape), "dtype": str(arr.dtype)}
                    if arr.ndim >= 1:
                        max_rows = max(max_rows, int(arr.shape[0]))
            res["ok"] = len(keys) > 0
            res["n_channels"] = len(keys)
            res["channel_names"] = keys[:30]
            res["n_samples"] = max_rows
            res["metadata"] = {"arrays": shapes}
            return res
        else:
            # Read NPY header first (handles object-dtype .npy safely without executing pickle!)
            with path.open("rb") as f:
                ver = np_format.read_magic(f)
                if ver == (1, 0):
                    shape, fortran, dtype = np_format.read_array_header_1_0(f)
                elif ver == (2, 0):
                    shape, fortran, dtype = np_format.read_array_header_2_0(f)
                else:
                    shape, fortran, dtype = np_format._read_array_header(f, ver)
                payload_off = f.tell()
            if dtype.hasobject:
                pkl = _decode_pickle_safe(path, start_offset=payload_off)
                res["ok"] = bool(pkl.get("ok"))
                res["format"] = "NPY_OBJECT_SAFE_INSPECT"
                res["n_samples"] = pkl.get("n_samples", 0)
                res["warnings"] = ["npy_object_dtype_inspected_passively_without_unpickle"]
                res["metadata"] = {
                    "shape": list(shape),
                    "dtype": str(dtype),
                    **(pkl.get("metadata") or {}),
                }
                return res
            arr = np.load(str(path), mmap_mode="r", allow_pickle=False)
            res["ok"] = arr.size > 0
            res["n_channels"] = int(arr.shape[-1]) if arr.ndim >= 2 else 1
            res["n_samples"] = int(arr.shape[0]) if arr.ndim >= 1 else 1
            res["metadata"] = {"shape": list(arr.shape), "dtype": str(arr.dtype)}
            del arr
            return res
    except Exception as exc:
        res["error"] = f"NPZ/NPY decode failure: {type(exc).__name__}: {exc}"
        return res


def _decode_wfdb_hea_comments(path: Path) -> Dict[str, Any]:
    res = {
        "ok": False, "format": "WFDB_HEA_COMMENTS",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": [], "error": None, "metadata": {},
    }
    try:
        raw = path.read_bytes()
        enc, is_bin = bd._detect_text_encoding(raw[:65536])
        if is_bin:
            res["error"] = "Binary garbage in .hea"
            return res
        lines = [ln.strip() for ln in raw.decode(enc, errors="replace").splitlines() if ln.strip()]
        if not lines:
            res["error"] = "Empty .hea file"
            return res
        rec_parts = lines[0].split()
        n_sig = int(rec_parts[1]) if len(rec_parts) > 1 and rec_parts[1].isdigit() else 0
        fs_hz = None
        if len(rec_parts) > 2:
            try:
                fs_hz = float(rec_parts[2].split("/")[0])
            except ValueError:
                fs_hz = None
        n_samp = int(rec_parts[3]) if len(rec_parts) > 3 and rec_parts[3].isdigit() else 0
        ch_names: List[str] = []
        comments: List[str] = []
        kv_fields: Dict[str, str] = {}
        for ln in lines[1:]:
            if ln.startswith("#"):
                c = ln.lstrip("#").strip()
                if c:
                    comments.append(c)
                    if ":" in c:
                        k, v = c.split(":", 1)
                        k, v = k.strip(), v.strip()
                        if k and v and v.lower() not in ("n/a", "none"):
                            kv_fields[k] = v
            elif len(ch_names) < n_sig:
                parts = ln.split()
                if parts:
                    ch_names.append(parts[-1])
        res["ok"] = True
        res["n_channels"] = n_sig or len(ch_names)
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = fs_hz
        res["n_samples"] = n_samp
        res["duration_sec"] = round(n_samp / fs_hz, 4) if (fs_hz and fs_hz > 0 and n_samp > 0) else None
        res["modalities_detected"] = bd._modalities_from_names(ch_names) if ch_names else []
        res["metadata"] = {
            "comment_line_count": len(comments),
            "clinical_kv_keys": list(kv_fields.keys())[:30],
            "non_empty_clinical_kv_count": len(kv_fields),
            "tabular_qc": {
                "encoding": enc,
                "n_rows": len(comments),
                "n_cols": len(kv_fields),
                "column_names": list(kv_fields.keys())[:30],
                "missingness_rate": 0.0,
            },
            "_sample_texts": comments[:300],
        }
        return res
    except Exception as exc:
        res["error"] = f"WFDB .hea comment parse failure: {type(exc).__name__}: {exc}"
        return res


def _decode_code_or_config(path: Path) -> Dict[str, Any]:
    low = path.name.lower()
    res = {
        "ok": False, "format": "CODE_OR_CONFIG",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": [], "error": None, "metadata": {},
    }
    try:
        raw = path.read_bytes()
        if low.endswith(".pdf"):
            res["format"] = "PDF_HEADER"
            if not raw.startswith(b"%PDF-"):
                res["error"] = "Invalid PDF header magic"
                return res
            res["ok"] = True
            res["n_samples"] = len(raw)
            res["metadata"] = {"pdf_magic": raw[:16].decode("latin-1", errors="replace").strip()}
            return res
        enc, is_bin = bd._detect_text_encoding(raw[:65536])
        if is_bin:
            res["error"] = f"Binary garbage in {path.name}"
            return res
        txt = raw.decode(enc, errors="replace")
        lines = txt.splitlines()
        non_empty = [ln.strip() for ln in lines if ln.strip()]
        meta: Dict[str, Any] = {
            "tabular_qc": {
                "encoding": enc,
                "n_rows": len(lines),
                "non_empty_lines": len(non_empty),
                "total_chars": len(txt),
                "missingness_rate": 0.0,
            }
        }
        if low.endswith(".toml") and tomllib is not None:
            res["format"] = "TOML"
            parsed = tomllib.loads(txt)
            proj = parsed.get("project") or parsed.get("tool", {}).get("poetry") or {}
            meta["package_name"] = proj.get("name")
            meta["package_version"] = proj.get("version")
            meta["top_keys"] = list(parsed.keys())[:20]
        elif low.endswith(".py"):
            res["format"] = "PYTHON_SOURCE"
            tree = ast.parse(txt)
            classes = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
            funcs = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
            meta["ast_valid"] = True
            meta["n_classes"] = len(classes)
            meta["n_functions"] = len(funcs)
            meta["sample_classes"] = classes[:25]
        elif low.endswith((".yaml", ".yml")):
            res["format"] = "YAML"
            kv_keys = [m.group(1) for m in re.finditer(r"^([A-Za-z0-9_.-]+)\s*:", txt, re.M)]
            meta["top_keys"] = list(dict.fromkeys(kv_keys))[:30]
        elif low.endswith((".md", ".rst", ".mediawiki")):
            res["format"] = "MARKDOWN_OR_DOC"
            meta["_sample_texts"] = non_empty[:100]
        res["ok"] = len(raw) > 0
        res["n_samples"] = len(lines)
        res["metadata"] = meta
        return res
    except Exception as exc:
        res["error"] = f"Code/config parse failure: {type(exc).__name__}: {exc}"
        return res


def _extract_texts_for_authenticity(path: Path, dec: Dict[str, Any]) -> Tuple[List[str], collections.Counter]:
    out: List[str] = []
    key_hits: collections.Counter = collections.Counter()
    meta = dec.get("metadata") or {}
    if isinstance(meta.get("_sample_texts"), list):
        out.extend(meta["_sample_texts"][:500])
        return out, key_hits

    low = path.name.lower()
    try:
        if low.endswith(".parquet"):
            with path.open("rb") as f:
                pf = pq.ParquetFile(f)
                for batch in pf.iter_batches(batch_size=300):
                    df = batch.to_pandas()
                    for col in df.columns:
                        cl = str(col).lower().strip()
                        if cl in _QA_KEY_NAMES:
                            key_hits[f"qa:{cl}"] += 1
                        elif cl in _CLINICAL_KEY_NAMES or cl.startswith("report_"):
                            key_hits[f"clin:{cl}"] += 1
                        ser = df[col]
                        if ser.dtype == object or pd.api.types.is_string_dtype(ser):
                            for val in ser.dropna().head(120):
                                if isinstance(val, (dict, list, np.ndarray)):
                                    v_conv = val.tolist() if isinstance(val, np.ndarray) else val
                                    _extract_nested_texts(v_conv, out, key_hits)
                                else:
                                    s = str(val).strip()
                                    if s and s.lower() not in ("nan", "none", "null", "n/a"):
                                        out.append(s)
                                if len(out) >= 500:
                                    break
                    break
        elif low.endswith((".jsonl", ".jsonl.gz", ".ndjson")):
            opener = (lambda: gzip.open(str(path), "rb")) if low.endswith(".gz") else (lambda: path.open("rb"))
            with opener() as bf:
                with io.TextIOWrapper(bf, encoding="utf-8", errors="replace") as tf:
                    for i, ln in enumerate(tf):
                        if i >= 250 or len(out) >= 500:
                            break
                        s = ln.strip()
                        if not s:
                            continue
                        try:
                            obj = json.loads(s)
                            _extract_nested_texts(obj, out, key_hits)
                        except json.JSONDecodeError:
                            continue
        elif low.endswith(".json"):
            raw = path.read_bytes()
            if len(raw) <= 60 * 1024 * 1024:
                obj = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(obj, list):
                    for item in obj[:250]:
                        _extract_nested_texts(item, out, key_hits)
                        if len(out) >= 500:
                            break
                elif isinstance(obj, dict):
                    _extract_nested_texts(obj, out, key_hits)
        elif low.endswith((".csv", ".tsv", ".csv.gz", ".tsv.gz")):
            sep = "\t" if low.endswith((".tsv", ".tsv.gz")) else ","
            opener = (lambda: gzip.open(str(path), "rb")) if low.endswith(".gz") else (lambda: path.open("rb"))
            with opener() as bf:
                with io.TextIOWrapper(bf, encoding="utf-8", errors="replace") as tf:
                    df = pd.read_csv(tf, sep=sep, nrows=300, low_memory=False, on_bad_lines="skip")
            for col in df.columns:
                cl = str(col).lower().strip()
                if cl in _QA_KEY_NAMES:
                    key_hits[f"qa:{cl}"] += 1
                elif cl in _CLINICAL_KEY_NAMES or cl.startswith("report_"):
                    key_hits[f"clin:{cl}"] += 1
                if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
                    vals = df[col].dropna().astype(str).str.strip()
                    vals = vals[(vals != "") & (~vals.str.lower().isin(["n/a", "na", "nan", "null"]))]
                    out.extend(vals.head(80).tolist())
                    if len(out) >= 500:
                        break
        elif low.endswith(".txt"):
            with path.open("r", encoding="utf-8", errors="replace") as tf:
                for i, ln in enumerate(tf):
                    if i >= 200:
                        break
                    s = ln.strip()
                    if s:
                        out.append(s)
    except Exception:
        pass
    return out[:500], key_hits


def _parse_partial_json_or_jsonl(path: Path) -> Dict[str, Any]:
    res = {
        "ok": False, "format": "PARTIAL_RANGE_JSON",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": ["bounded_http_range_prefix_parsed"],
        "error": None, "metadata": {},
    }
    try:
        raw = path.read_bytes()
        enc, is_bin = bd._detect_text_encoding(raw[:65536])
        if is_bin:
            res["error"] = "Binary garbage in partial JSON/JSONL"
            return res
        txt = raw.decode(enc, errors="replace")
        objs: List[Any] = []
        low = path.name.lower()
        if low.endswith((".jsonl", ".ndjson")) or (not txt.lstrip().startswith("[")):
            for ln in txt.splitlines()[:-1]:
                s = ln.strip()
                if not s:
                    continue
                try:
                    objs.append(json.loads(s))
                except json.JSONDecodeError:
                    continue
                if len(objs) >= 2000:
                    break
        if not objs and txt.lstrip().startswith("["):
            dec = json.JSONDecoder()
            idx = txt.find("[") + 1
            n_len = len(txt)
            while idx < n_len and len(objs) < 500:
                while idx < n_len and txt[idx] in " \r\n\t,":
                    idx += 1
                if idx >= n_len or txt[idx] == "]":
                    break
                try:
                    obj, end_idx = dec.raw_decode(txt, idx)
                    objs.append(obj)
                    idx = end_idx
                except json.JSONDecodeError:
                    break
        if not objs:
            res["error"] = "Could not decode any complete JSON records from Range prefix"
            return res
        cols: List[str] = []
        seen = set()
        sample_texts: List[str] = []
        key_hits: collections.Counter = collections.Counter()
        for o in objs:
            if isinstance(o, dict):
                for k in o.keys():
                    if k not in seen:
                        seen.add(k)
                        cols.append(str(k))
            _extract_nested_texts(o, sample_texts, key_hits)
        res["ok"] = True
        res["n_samples"] = len(objs)
        res["n_channels"] = len(cols)
        res["channel_names"] = cols[:40]
        res["metadata"] = {
            "tabular_qc": {
                "encoding": enc,
                "n_rows": len(objs),
                "n_rows_in_prefix": len(objs),
                "n_cols": len(cols),
                "column_names": cols[:40],
                "missingness_rate": 0.0,
            },
            "_sample_texts": sample_texts[:500],
        }
        return res
    except Exception as exc:
        res["error"] = f"Partial JSON/JSONL parse failure: {type(exc).__name__}: {exc}"
        return res


def _parse_partial_csv(path: Path, sep: str = ",") -> Dict[str, Any]:
    res = {
        "ok": False, "format": "PARTIAL_RANGE_CSV",
        "file_bytes": path.stat().st_size if path.exists() else 0,
        "sha256": _sha256_file(path) if path.exists() else "",
        "n_channels": 0, "channel_names": [], "sampling_rate_hz": None,
        "n_samples": 0, "duration_sec": None, "signal_qc": None,
        "modalities_detected": [], "warnings": ["bounded_http_range_prefix_parsed"],
        "error": None, "metadata": {},
    }
    try:
        raw = path.read_bytes()
        enc, is_bin = bd._detect_text_encoding(raw[:65536])
        if is_bin:
            res["error"] = "Binary garbage in partial CSV"
            return res
        last_nl = raw.rfind(b"\n")
        if last_nl <= 0:
            res["error"] = "No complete line in Range prefix"
            return res
        txt = raw[:last_nl].decode(enc, errors="replace")
        df = pd.read_csv(io.StringIO(txt), sep=sep, low_memory=False, on_bad_lines="skip")
        cols = [str(c).strip() for c in df.columns]
        res["ok"] = len(df) > 0 and len(cols) > 0
        res["n_channels"] = len(cols)
        res["channel_names"] = cols
        res["n_samples"] = len(df)
        res["metadata"] = {
            "tabular_qc": {
                "encoding": enc,
                "n_rows": len(df),
                "n_rows_in_prefix": len(df),
                "n_cols": len(cols),
                "column_names": cols,
                "missingness_rate": bd._df_missingness_rate(df),
                "text_columns_stats": bd._compute_text_stats_from_df(df),
            }
        }
        return res
    except Exception as exc:
        res["error"] = f"Partial CSV parse failure: {type(exc).__name__}: {exc}"
        return res


def decode_companion_file(
    path: Path,
    *,
    is_partial_range: bool = False,
    sidecar_json: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    low = path.name.lower()
    if is_partial_range:
        if low.endswith((".json", ".jsonl", ".ndjson")):
            return _parse_partial_json_or_jsonl(path)
        if low.endswith(".tsv"):
            return _parse_partial_csv(path, sep="\t")
        if low.endswith(".csv"):
            return _parse_partial_csv(path, sep=",")

    if low.endswith(".parquet"):
        return _decode_parquet_resilient(path)
    if low.endswith((".h5", ".hdf5", ".snirf", ".nwb")):
        return _decode_hdf5_compound_fallback(path)
    if low.endswith(".xlsx"):
        return _decode_xlsx(path)
    if low.endswith(".xml"):
        return _decode_xml(path)
    if low.endswith(".textgrid"):
        return _decode_textgrid(path)
    if low.endswith((".pkl", ".pickle")):
        return _decode_pickle_safe(path)
    if low.endswith((".npz", ".npy")):
        return _decode_npz_npy_safe(path)
    if low.endswith(".hea"):
        comments_dec = _decode_wfdb_hea_comments(path)
        dat_cand = path.with_suffix(".dat")
        if dat_cand.exists():
            wfdb_dec = bd.decode_wfdb_hea(path)
            if wfdb_dec.get("ok"):
                wfdb_dec.setdefault("metadata", {})
                wfdb_dec["metadata"]["hea_comments"] = {
                    k: v for k, v in (comments_dec.get("metadata") or {}).items() if k != "_sample_texts"
                }
                wfdb_dec["metadata"]["_sample_texts"] = (comments_dec.get("metadata") or {}).get("_sample_texts", [])
                return wfdb_dec
        return comments_dec
    if low.endswith((".toml", ".py", ".yaml", ".yml", ".md", ".rst", ".mediawiki", ".sql", ".pdf")):
        return _decode_code_or_config(path)
    if path.name.upper() in ("ANNOTATORS", "RECORDS", "CONTROLS", "LICENSE", "README", "SHA256SUMS.TXT"):
        return bd.decode_tabular_or_text(path)
    if low.endswith(
        (
            ".edf", ".edf+", ".bdf", ".bdf+", ".rec", ".vhdr", ".set",
            ".mat", ".fif", ".gdf", ".wav",
            ".csv", ".tsv", ".csv.gz", ".tsv.gz",
            ".json", ".jsonl", ".jsonl.gz", ".ndjson", ".txt", ".vital",
        )
    ):
        return bd.decode_any(path, sidecar_json=sidecar_json)
    return _decode_code_or_config(path)


def _compact_decoded_record(
    rel_path: str,
    url: str,
    dl_bytes: int,
    dec: Dict[str, Any],
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    meta = dict(dec.get("metadata") or {})
    meta.pop("_sample_texts", None)
    tab = meta.get("tabular_qc")
    if isinstance(tab, dict):
        if isinstance(tab.get("column_names"), list) and len(tab["column_names"]) > 40:
            tab = dict(tab)
            tab["column_names_total"] = len(tab["column_names"])
            tab["column_names"] = tab["column_names"][:40]
        if isinstance(tab.get("text_columns_stats"), dict) and len(tab["text_columns_stats"]) > 20:
            tab = dict(tab)
            items = list(tab["text_columns_stats"].items())
            items.sort(key=lambda kv: (-kv[1].get("non_empty_count", 0), -kv[1].get("median_len", 0)))
            tab["text_columns_stats"] = dict(items[:20])
        meta["tabular_qc"] = tab

    sig_qc = dec.get("signal_qc")
    compact_sqc = {k: v for k, v in sig_qc.items() if k != "per_channel"} if isinstance(sig_qc, dict) else None

    rec: Dict[str, Any] = {
        "path": rel_path,
        "url": url,
        "ok": bool(dec.get("ok")),
        "format": dec.get("format"),
        "file_bytes": int(dec.get("file_bytes") or dl_bytes),
        "sha256": dec.get("sha256") or "",
        "n_channels": int(dec.get("n_channels") or 0),
        "sampling_rate_hz": dec.get("sampling_rate_hz"),
        "n_samples": int(dec.get("n_samples") or 0),
        "duration_sec": dec.get("duration_sec"),
        "modalities_detected": dec.get("modalities_detected") or [],
        "signal_qc": compact_sqc,
        "metadata": meta,
        "warnings": (dec.get("warnings") or [])[:10],
        "error": dec.get("error"),
    }
    if extra:
        rec.update(extra)
    return rec


# ---------------------------------------------------------------------------
# Adapter 1: PhysioNet (7 entries)
# ---------------------------------------------------------------------------


def _probe_physionet(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    did = row["dataset_id"]
    base_url = row["files_base_url"].rstrip("/") + "/"
    sha_url = base_url + "SHA256SUMS.txt"

    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()

    sha_map: Dict[str, str] = {}
    sha_txt, code, _, err = _http_get_text(sha_url, session, timeout=30.0)
    if sha_txt:
        for ln in sha_txt.splitlines():
            parts = ln.strip().split()
            if len(parts) >= 2:
                sha_map[parts[1]] = parts[0].lower()
        notes.append(f"physionet_sha256sums_entries={len(sha_map)}")
    else:
        notes.append(f"sha256sums_unavailable:{err or code}")

    targets: List[Tuple[str, int, bool]] = []  # (rel_path, max_bytes, force_range_if_over_25mb)
    if did == "ecg-text:ptb-xl":
        targets = [("ptbxl_database.csv", 150 * 1024 * 1024, False), ("scp_statements.csv", 20 * 1024 * 1024, False)]
    elif did == "ecg-text:ptb-xl-plus":
        cand_csvs = [p for p in sha_map.keys() if p.lower().endswith(".csv")]
        preferred = [p for p in cand_csvs if any(k in p.lower() for k in ("ptbxl_statements", "feature_description", "scp_statements"))]
        targets = [(p, 200 * 1024 * 1024, False) for p in (preferred[:2] if preferred else cand_csvs[:2])]
    elif did == "ecg-text:ptbdb":
        heas = sorted(p for p in sha_map.keys() if p.lower().endswith(".hea"))
        if heas:
            h0 = heas[0]
            targets.append((h0, 5 * 1024 * 1024, False))
            d0 = h0[:-4] + ".dat"
            if d0 in sha_map:
                targets.append((d0, 50 * 1024 * 1024, False))
            for h_extra in heas[1:3]:
                targets.append((h_extra, 5 * 1024 * 1024, False))
    elif did == "ecg-text:mimic-iv-ecg":
        # Both files are large on PhysioNet (waveform_note_links ~20 MB, machine_measurements 182 MB);
        # use fast bounded 4 MB Range slices (~10k-30k real complete rows each) to avoid PhysioNet stream stalls!
        targets = [
            ("waveform_note_links.csv", 4 * 1024 * 1024, True),
            ("machine_measurements.csv", 4 * 1024 * 1024, True),
        ]
    elif did == "vitaldb_clinical_labs":
        for fn in ("clinical_data.csv", "lab_data.csv", "clinical_parameters.csv", "lab_parameters.csv"):
            if not sha_map or fn in sha_map:
                targets.append((fn, 150 * 1024 * 1024, False))
    elif did == "physionet_cinc2018_scoring":
        for fn in ("age-sex.csv", "results.csv"):
            if fn in sha_map:
                targets.append((fn, 50 * 1024 * 1024, False))
        arousal_mats = sorted(p for p in sha_map.keys() if p.lower().endswith("-arousal.mat"))
        if arousal_mats:
            targets.append((arousal_mats[0], 50 * 1024 * 1024, False))
    elif did == "physionet_capslpdb_scoring":
        for fn in ("ANNOTATORS", "n1.txt", "brux1.txt"):
            if not sha_map or fn in sha_map:
                targets.append((fn, 50 * 1024 * 1024, False))
    else:
        csvs = sorted(p for p in sha_map.keys() if p.lower().endswith((".csv", ".tsv", ".txt", ".json")))
        targets = [(p, 150 * 1024 * 1024, False) for p in csvs[:2]]

    download_mode = "physionet_direct_companion"
    local_paths: List[Tuple[str, str, Path, Dict[str, Any]]] = []
    used_range = False

    with _host_sem("physionet.org", 2):
        for rel, cap, use_range_if_big in targets:
            url = base_url + urllib.parse.quote(rel, safe="/")
            dest = ws.safe_path(rel)
            files_attempted += 1
            head = pc.http_head_probe(url, timeout=25.0, session=session)
            cl = head.get("content_length")
            if cl:
                notes.append(f"head:{rel}:bytes={cl}")
            if (use_range_if_big or (cl and cl > cap)) and rel.lower().endswith((".csv", ".tsv", ".txt", ".json", ".jsonl")):
                rng_sz = min(cap, 20 * 1024 * 1024)
                dl = _download_bounded_range(url, dest, range_bytes=rng_sz, timeout=45.0, session=session)
                download_mode = "physionet_range_bounded_slice"
                used_range = True
            else:
                dl = pc.download_file(url, dest, max_bytes=cap, timeout=90.0, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                local_paths.append((rel, url, dest, dl))
            else:
                notes.append(f"dl_fail:{rel}:{dl.get('error')}")

    hea_stems = {rel[:-4] for rel, _, _, _ in local_paths if rel.lower().endswith(".hea")}
    for rel, url, dest, dl in local_paths:
        if rel.lower().endswith(".dat") and rel[:-4] in hea_stems:
            exp_sha = sha_map.get(rel)
            decoded_files.append({
                "path": rel, "url": url, "ok": True, "format": "WFDB_DAT_COMPANION",
                "file_bytes": int(dl["bytes_downloaded"]), "sha256": dl["sha256"],
                "sha256_match": (dl["sha256"].lower() == exp_sha) if exp_sha else None,
                "n_channels": 0, "sampling_rate_hz": None, "n_samples": 0, "duration_sec": None,
                "modalities_detected": [], "signal_qc": None,
                "metadata": {"paired_with_hea": rel[:-4] + ".hea"}, "warnings": [], "error": None,
            })
            continue
        dec = decode_companion_file(dest, is_partial_range=bool(dl.get("is_partial_range")))
        raw_dec_items.append(dec)
        exp_sha = sha_map.get(rel)
        sha_match = (dl["sha256"].lower() == exp_sha) if (exp_sha and not dl.get("is_partial_range")) else None
        txts, kh = _extract_texts_for_authenticity(dest, dec)
        all_texts.extend(txts)
        all_key_hits.update(kh)
        all_cols.extend(dec.get("channel_names") or [])
        decoded_files.append(
            _compact_decoded_record(
                rel, url, int(dl["bytes_downloaded"]), dec,
                extra={"sha256_match": sha_match},
            )
        )

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        caveat_reason="bounded_range_slice" if used_range else None,
    )


# ---------------------------------------------------------------------------
# Adapter 2: Hugging Face Datasets (13 entries)
# ---------------------------------------------------------------------------


def _hf_list_tree(repo_id: str, session: requests.Session) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Optional[str]]:
    meta_url = f"https://huggingface.co/api/datasets/{repo_id}"
    meta, code, err = _http_get_json(meta_url, session, timeout=30.0)
    if meta is None:
        return [], {"status_code": code, "error": err}, f"hf_meta_error:{err}"
    if meta.get("gated"):
        return [], meta, f"hf_gated:{meta.get('gated')}"
    if meta.get("private") or meta.get("disabled"):
        return [], meta, "hf_private_or_disabled"

    tree_url = f"https://huggingface.co/api/datasets/{repo_id}/tree/main?recursive=true"
    items, tcode, terr = _http_get_json(tree_url, session, timeout=45.0)
    if isinstance(items, list) and items:
        return [x for x in items if x.get("type") == "file"], meta, None

    root_url = f"https://huggingface.co/api/datasets/{repo_id}/tree/main"
    root_items, rcode, rerr = _http_get_json(root_url, session, timeout=35.0)
    if not isinstance(root_items, list):
        return [], meta, f"hf_tree_error:{terr or rerr}"
    files = [x for x in root_items if x.get("type") == "file"]
    dirs = [x["path"] for x in root_items if x.get("type") == "directory"][:6]
    for d in dirs:
        sub_url = f"https://huggingface.co/api/datasets/{repo_id}/tree/main/{urllib.parse.quote(d, safe='/')}"
        sub_items, _, _ = _http_get_json(sub_url, session, timeout=30.0)
        if isinstance(sub_items, list):
            files.extend(x for x in sub_items if x.get("type") == "file")
    return files, meta, None


def _hf_fetch_ds_server_rows(
    repo_id: str,
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
    length: int = 50,
) -> Optional[Tuple[str, str, Path, int, Dict[str, Any]]]:
    """Fetch real rows from Hugging Face datasets-server /rows API and save to ws as JSON for authentic parsing."""
    splits_j, sc, _ = _http_get_json(
        f"https://datasets-server.huggingface.co/splits?dataset={urllib.parse.quote(repo_id, safe='/')}",
        session, timeout=20.0, retries=1,
    )
    splits = (splits_j or {}).get("splits") if isinstance(splits_j, dict) else None
    if not splits:
        return None
    sp = splits[0]
    cfg = sp.get("config", "default")
    split = sp.get("split", "train")
    for try_len in (length, 10, 3):
        rows_url = (
            f"https://datasets-server.huggingface.co/rows?"
            f"{urllib.parse.urlencode({'dataset': repo_id, 'config': cfg, 'split': split, 'offset': 0, 'length': try_len})}"
        )
        dest = _safe_dest(ws, f"ds_server_{cfg}_{split}_{try_len}_rows.json", "hf_rows")
        dl = pc.download_file(rows_url, dest, max_bytes=30 * 1024 * 1024, timeout=45.0, session=session)
        if dl["ok"]:
            break
    else:
        return None
    try:
        payload = json.loads(dest.read_text(encoding="utf-8", errors="replace"))
        row_objs = [r.get("row", r) for r in (payload.get("rows") or [])]
        if not row_objs:
            return None
        # Save clean JSON array of actual dataset rows for standard decoding & text inspection!
        clean_path = _safe_dest(ws, f"ds_server_{cfg}_{split}_clean.json", "hf_rows")
        clean_bytes = json.dumps(row_objs, ensure_ascii=False).encode("utf-8")
        clean_path.write_bytes(clean_bytes)
        dec = decode_companion_file(clean_path)
        dec.setdefault("metadata", {})["hf_datasets_server_num_rows_total"] = payload.get("num_rows_total")
        dec["metadata"]["hf_config"] = cfg
        dec["metadata"]["hf_split"] = split
        return f"datasets-server/{cfg}/{split} (sample {len(row_objs)} of {payload.get('num_rows_total')})", rows_url, clean_path, int(dl["bytes_downloaded"]), dec
    except Exception:
        return None


def _probe_hf_dataset(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    repo_id = row["portal_record_id"]
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    caveat_reason: Optional[str] = None

    with _host_sem("huggingface.co", 3):
        tree_files, meta, err = _hf_list_tree(repo_id, session)
        if err:
            notes.append(err)
            if "gated" in err or "401" in err or "403" in err or "private" in err:
                return _finalize_probe_outcome(
                    row, "hf_api_blocked", 0, 0, 0, [], [], [], [], collections.Counter(), notes,
                    override_status="BLOCKED_NET_OR_PORTAL",
                )

        notes.append(f"hf_tree_files_listed={len(tree_files)}")

        def _fsize(item: Dict[str, Any]) -> int:
            if isinstance(item.get("lfs"), dict) and item["lfs"].get("size"):
                return int(item["lfs"]["size"])
            return int(item.get("size") or 0)

        def _is_ignore(p: str) -> bool:
            bn = p.lower().rsplit("/", 1)[-1]
            return bn in (".gitattributes", ".gitignore", "readme.md", "license", "license.txt", "dataset_infos.json")

        data_exts = (".parquet", ".jsonl", ".jsonl.gz", ".json", ".csv", ".tsv", ".csv.gz", ".tsv.gz", ".xlsx", ".txt")
        sig_exts = (".edf", ".bdf", ".mat", ".h5", ".hdf5", ".wav")
        zip_exts = (".zip", ".tar", ".tar.gz", ".tgz")
        pkl_exts = (".pkl", ".pickle", ".npz", ".npy")

        data_cands = [f for f in tree_files if f["path"].lower().endswith(data_exts) and not _is_ignore(f["path"]) and _fsize(f) > 50]
        sig_cands = [f for f in tree_files if f["path"].lower().endswith(sig_exts) and _fsize(f) > 50]
        zip_cands = [f for f in tree_files if f["path"].lower().endswith(zip_exts) and _fsize(f) > 50]
        pkl_cands = [f for f in tree_files if f["path"].lower().endswith(pkl_exts) and _fsize(f) > 50]

        MAX_FILE = 200 * 1024 * 1024
        selected: List[Tuple[str, str, int, bool]] = []

        ext_rank = {".jsonl": 0, ".jsonl.gz": 0, ".parquet": 1, ".json": 2, ".csv": 3, ".tsv": 3, ".xlsx": 4, ".txt": 5}
        small_data = [f for f in data_cands if _fsize(f) <= MAX_FILE]
        small_data.sort(key=lambda f: (
            ext_rank.get(Path(f["path"]).suffix.lower(), 9),
            0 if _fsize(f) >= 2048 else 1,
            _fsize(f),
        ))
        for f in small_data[:2]:
            p = f["path"]
            u = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{urllib.parse.quote(p, safe='/')}"
            selected.append((p, u, _fsize(f), False))

        small_sig = sorted([f for f in sig_cands if _fsize(f) <= 80 * 1024 * 1024], key=_fsize)
        if small_sig:
            f = small_sig[0]
            p = f["path"]
            u = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{urllib.parse.quote(p, safe='/')}"
            selected.append((p, u, _fsize(f), False))

        # Only allow bounded Range slice on line-oriented JSON/JSONL/CSV/TXT (NEVER on binary .parquet!)
        if not selected and data_cands:
            text_cands = [f for f in data_cands if not f["path"].lower().endswith(".parquet")]
            if text_cands:
                f = sorted(text_cands, key=_fsize)[0]
                p = f["path"]
                u = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{urllib.parse.quote(p, safe='/')}"
                selected.append((p, u, _fsize(f), True))

        if not selected and pkl_cands:
            small_pkl = sorted([f for f in pkl_cands if _fsize(f) <= MAX_FILE], key=_fsize)
            if small_pkl:
                f = small_pkl[0]
                p = f["path"]
                u = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{urllib.parse.quote(p, safe='/')}"
                selected.append((p, u, _fsize(f), False))

        download_mode = "hf_direct_data_files"
        need_ds_server_rows = False
        for rel, url, sz, allow_range in selected:
            dest = _safe_dest(ws, rel, "hf")
            files_attempted += 1
            if allow_range and sz > MAX_FILE:
                dl = _download_bounded_range(url, dest, range_bytes=20 * 1024 * 1024, session=session)
                download_mode = "hf_range_bounded_slice"
                caveat_reason = "bounded_range_slice"
            else:
                dl = pc.download_file(url, dest, max_bytes=MAX_FILE, timeout=120.0, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest, is_partial_range=bool(dl.get("is_partial_range")))
                raw_dec_items.append(dec)
                if any("pyarrow19_page_index" in w for w in (dec.get("warnings") or [])):
                    need_ds_server_rows = True
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(rel, url, int(dl["bytes_downloaded"]), dec))
            else:
                notes.append(f"hf_dl_fail:{rel}:{dl.get('error')}")

        # If oversized .parquet shards (>200MB, e.g. Quoron/EEG-semantic-text-relevance) OR PyArrow-19 page-index caveat,
        # pull 50 genuine decoded rows via HF datasets-server /rows API!
        if need_ds_server_rows or (not decoded_files and any(f["path"].lower().endswith(".parquet") for f in data_cands)):
            if need_ds_server_rows:
                caveat_reason = "pyarrow19_parquet_metadata_verified_only"
            files_attempted += 1
            ds_res = _hf_fetch_ds_server_rows(repo_id, ws, session, length=50)
            if ds_res:
                rlabel, rurl, cpath, rbytes, rdec = ds_res
                files_downloaded += 1
                bytes_downloaded += rbytes
                raw_dec_items.append(rdec)
                txts, kh = _extract_texts_for_authenticity(cpath, rdec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(rdec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(rlabel, rurl, rbytes, rdec))
                if not selected:
                    download_mode = "hf_datasets_server_rows_sample"
                    caveat_reason = "oversized_parquet_sampled_via_datasets_server"
                else:
                    caveat_reason = "pyarrow19_parquet_metadata_plus_ds_server_rows"

        # Handle large ZIP or split-ZIP (e.g., PKUDigitalHealth/MEETI MEETI.zip + MEETI.z01..z20!)
        if not any(d["ok"] for d in decoded_files) and zip_cands:
            zip_cands.sort(key=_fsize)
            z0 = zip_cands[0]
            zp = z0["path"]
            zsz = _fsize(z0)
            zu = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{urllib.parse.quote(zp, safe='/')}"
            if zsz <= MAX_FILE and zp.lower().endswith(".zip"):
                dest = _safe_dest(ws, zp, "hf_zip")
                files_attempted += 1
                dl = pc.download_file(zu, dest, max_bytes=MAX_FILE, timeout=120.0, session=session)
                if dl["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dl["bytes_downloaded"])
                    ext_dir = ws.safe_path("_extracted")
                    ext_res = pc.safe_extract_archive(dest, ext_dir, max_files=50, max_extracted_bytes=300 * 1024 * 1024)
                    if ext_res["ok"]:
                        download_mode = "hf_zip_extract_and_parse"
                        for ef_str in ext_res["extracted_files"][:3]:
                            ef = Path(ef_str)
                            dec = decode_companion_file(ef)
                            raw_dec_items.append(dec)
                            txts, kh = _extract_texts_for_authenticity(ef, dec)
                            all_texts.extend(txts)
                            all_key_hits.update(kh)
                            all_cols.extend(dec.get("channel_names") or [])
                            decoded_files.append(_compact_decoded_record(f"{zp}::{ef.name}", zu, ef.stat().st_size, dec))
            elif zp.lower().endswith(".zip"):
                toc = _remote_zip_inspect_get_only(zu, zsz, session)
                if toc.get("ok"):
                    download_mode = "hf_remote_zip_toc"
                    caveat_reason = "oversized_zip_remote_toc"
                    notes.append(f"remote_zip_toc:{zp}:entries={toc['n_entries']}:exts={toc['extensions_summary']}")
                    decoded_files.append({
                        "path": zp, "url": zu, "ok": True, "format": "REMOTE_ZIP_TOC",
                        "file_bytes": int(toc["total_zip_bytes"] or zsz), "sha256": "",
                        "n_channels": 0, "sampling_rate_hz": None, "n_samples": int(toc["n_entries"]),
                        "duration_sec": None, "modalities_detected": [], "signal_qc": None,
                        "metadata": {
                            "n_entries": toc["n_entries"],
                            "extensions_summary": toc["extensions_summary"],
                            "sample_entries": [e["filename"] for e in toc["entries"][:15]],
                        },
                        "warnings": ["oversized_zip_verified_via_http_range_toc"], "error": None,
                    })

        # For split-archive repos like MEETI (MEETI.z01..z20 + README.md), download README.md and check split volume count!
        split_vols = [f for f in tree_files if re.search(r"\.z\d{2}$", f["path"], re.I)]
        if split_vols:
            tot_split_gb = sum(_fsize(f) for f in split_vols) / (1024 ** 3)
            notes.append(f"hf_multivolume_split_zip:parts={len(split_vols)}:total_gib={tot_split_gb:.2f}")
            caveat_reason = caveat_reason or "multivolume_split_zip_archive_200gb_plus"
        if not any(d["ok"] for d in decoded_files) or split_vols:
            readme = next((f for f in tree_files if f["path"].lower() == "readme.md"), None)
            if readme:
                u = f"https://huggingface.co/datasets/{repo_id}/resolve/main/README.md"
                dest = _safe_dest(ws, "README.md", "hf")
                files_attempted += 1
                dl = pc.download_file(u, dest, max_bytes=5 * 1024 * 1024, session=session)
                if dl["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dl["bytes_downloaded"])
                    dec = decode_companion_file(dest)
                    decoded_files.append(_compact_decoded_record("README.md", u, int(dl["bytes_downloaded"]), dec))
                    if split_vols:
                        download_mode = "hf_multivolume_split_zip_metadata_verified"

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        caveat_reason=caveat_reason,
    )


# ---------------------------------------------------------------------------
# Adapter 3: GitHub Repos (19 entries — git tree + codeload ZIP fallback + S3 assets!)
# ---------------------------------------------------------------------------


def _github_list_tree(
    repo_slug: str,
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Tuple[Optional[str], List[Tuple[str, int]], Optional[Path], Optional[str]]:
    """List repo tree + exact blob sizes with ZERO GitHub REST API quota!

    1) Try `git clone --depth 1 --filter=blob:none --no-checkout` (with 1 retry).
    2) Fallback to `https://codeload.github.com/{repo_slug}/zip/refs/heads/{main,master}` (zero API limit!).
    3) Last fallback: GitHub REST API.
    Returns (ref_or_sha, [(rel_path, size)], optional_local_codeload_zip, err).
    """
    repo_url = f"https://github.com/{repo_slug}.git"
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    last_git_err = ""

    for attempt in range(1):
        git_dir = ws.safe_path(f"_git_meta_{attempt}")
        try:
            p1 = subprocess.run(
                ["git", "clone", "--depth", "1", "--filter=blob:none", "--no-checkout", "--quiet", repo_url, str(git_dir)],
                capture_output=True, text=True, timeout=15, env=env,
            )
            if p1.returncode == 0:
                p_sha = subprocess.run(
                    ["git", "-C", str(git_dir), "rev-parse", "HEAD"],
                    capture_output=True, text=True, timeout=15, env=env,
                )
                commit_sha = p_sha.stdout.strip() if p_sha.returncode == 0 else "HEAD"
                p2 = subprocess.run(
                    ["git", "-C", str(git_dir), "ls-tree", "-r", "-l", "HEAD"],
                    capture_output=True, text=True, timeout=30, env=env, encoding="utf-8", errors="replace",
                )
                if p2.returncode == 0:
                    files: List[Tuple[str, int]] = []
                    for ln in p2.stdout.splitlines():
                        if "\t" not in ln:
                            continue
                        left, fpath = ln.split("\t", 1)
                        parts = left.split()
                        if len(parts) >= 4 and parts[1] == "blob":
                            sz = int(parts[3]) if parts[3].isdigit() else 0
                            files.append((fpath, sz))
                    return commit_sha, files, None, None
                last_git_err = f"ls-tree:{p2.stderr.strip()[:120]}"
            else:
                last_git_err = f"clone:{p1.stderr.strip()[:120]}"
        except Exception as exc:
            last_git_err = f"git_exc:{type(exc).__name__}:{exc}"
        time.sleep(2.0)

    # Fallback 2: codeload.github.com ZIP (ZERO REST API rate limit!)
    for branch in ("main", "master"):
        zu = f"https://codeload.github.com/{repo_slug}/zip/refs/heads/{branch}"
        zdest = ws.safe_path(f"_codeload_{branch}.zip")
        dl = pc.download_file(zu, zdest, max_bytes=120 * 1024 * 1024, timeout=90.0, session=session)
        if dl["ok"] and zipfile.is_zipfile(str(zdest)):
            files = []
            with zipfile.ZipFile(str(zdest), "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    # Strip top-level "<repo>-<branch>/" prefix
                    rel = info.filename.split("/", 1)[1] if "/" in info.filename else info.filename
                    if rel:
                        files.append((rel, int(info.file_size)))
            if files:
                return branch, files, zdest, None

    # Fallback 3: GitHub REST API
    tree_url = f"https://api.github.com/repos/{repo_slug}/git/trees/HEAD?recursive=1"
    data, code, err = _http_get_json(tree_url, session, timeout=30.0, retries=1)
    if isinstance(data, dict) and isinstance(data.get("tree"), list):
        sha = data.get("sha") or "HEAD"
        files = [(it["path"], int(it.get("size") or 0)) for it in data["tree"] if it.get("type") == "blob" and it.get("path")]
        return sha, files, None, None
    return None, [], None, f"github_tree_failed:{last_git_err}|api:{err or code}"


def _probe_github_repo(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    did = row["dataset_id"]
    repo_slug = row["portal_record_id"]
    direct_urls: List[str] = list(row.get("direct_asset_urls") or [])
    is_harness = did.startswith("harness_")

    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()

    with _host_sem("github.com", 2):
        commit_ref, tree_files, codeload_zip, tree_err = _github_list_tree(repo_slug, ws, session)
    if tree_err:
        notes.append(tree_err)
    else:
        src_tag = "codeload" if codeload_zip else "git"
        notes.append(f"github_ref={commit_ref[:12]}({src_tag}):tree_blobs={len(tree_files)}")

    ref = commit_ref or "main"
    raw_base = f"https://raw.githubusercontent.com/{repo_slug}/{ref}/"

    def _dl_and_decode_raw(rel_path: str, max_b: int = 100 * 1024 * 1024) -> bool:
        nonlocal files_attempted, files_downloaded, bytes_downloaded
        url = raw_base + urllib.parse.quote(rel_path, safe="/")
        dest = _safe_dest(ws, rel_path, "repo")
        files_attempted += 1
        dl = pc.download_file(url, dest, max_bytes=max_b, timeout=90.0, session=session)
        if not dl["ok"]:
            notes.append(f"raw_dl_fail:{rel_path}:{dl.get('error')}")
            return False
        files_downloaded += 1
        bytes_downloaded += int(dl["bytes_downloaded"])
        dec = decode_companion_file(dest)
        raw_dec_items.append(dec)
        txts, kh = _extract_texts_for_authenticity(dest, dec)
        all_texts.extend(txts)
        all_key_hits.update(kh)
        all_cols.extend(dec.get("channel_names") or [])
        decoded_files.append(_compact_decoded_record(rel_path, url, int(dl["bytes_downloaded"]), dec))
        return bool(dec.get("ok"))

    # Step 1: Direct AWS S3 assets (emg2pose, emg2qwerty, meta-gni!)
    s3_data_parsed = False
    if direct_urls:
        csv_assets = [u for u in direct_urls if u.lower().endswith((".csv", ".tsv", ".json", ".jsonl"))]
        tar_assets = [u for u in direct_urls if u.lower().endswith((".tar", ".tar.gz", ".tgz"))]
        for cu in csv_assets[:2]:
            fname = "s3_assets/" + cu.rsplit("/", 1)[-1]
            dest = _safe_dest(ws, fname, "s3")
            files_attempted += 1
            dl = pc.download_file(cu, dest, max_bytes=150 * 1024 * 1024, timeout=120.0, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(fname, cu, int(dl["bytes_downloaded"]), dec))
                if dec.get("ok"):
                    s3_data_parsed = True
            else:
                notes.append(f"s3_csv_fail:{fname}:{dl.get('error')}")

        tar_assets.sort(key=lambda u: (0 if "mini" in u.lower() else 1, 0 if "handwriting" in u.lower() else 1, u))
        if tar_assets:
            tu = tar_assets[0]
            ext_dir = ws.safe_path("s3_tar_stream")
            st = pc.stream_extract_tar_prefix(
                tu,
                ext_dir,
                max_members=2,
                max_download_bytes=210 * 1024 * 1024,
                max_extracted_bytes=260 * 1024 * 1024,
                timeout=150.0,
                session=session,
                member_filter=lambda m: m.lower().endswith((".hdf5", ".h5", ".csv", ".tsv", ".json", ".txt", ".parquet")),
            )
            bytes_downloaded += int(st.get("bytes_downloaded") or 0)
            extracted = st.get("extracted_files") or []
            files_attempted += max(1, len(extracted))
            if st.get("ok"):
                files_downloaded += len(extracted)
                for ef_str in extracted:
                    ef = Path(ef_str)
                    dec = decode_companion_file(ef)
                    raw_dec_items.append(dec)
                    txts, kh = _extract_texts_for_authenticity(ef, dec)
                    all_texts.extend(txts)
                    all_key_hits.update(kh)
                    all_cols.extend(dec.get("channel_names") or [])
                    rel = f"s3_tar::{ef.relative_to(ext_dir).as_posix()}"
                    decoded_files.append(_compact_decoded_record(rel, tu, ef.stat().st_size, dec))
                    if dec.get("ok"):
                        s3_data_parsed = True
            else:
                notes.append(f"s3_tar_stream_note:{tu.rsplit('/',1)[-1]}:{st.get('error')}")

    # Step 2: Repo files
    picked_data_in_repo = False
    if tree_files:
        readmes = [p for p, sz in tree_files if p.lower() in ("readme.md", "readme.rst", "readme.txt")]
        if readmes:
            _dl_and_decode_raw(readmes[0], 5 * 1024 * 1024)

        if is_harness:
            pkg_meta = [p for p, _ in tree_files if p.lower() in ("pyproject.toml", "setup.py", "setup.cfg")]
            for pm in pkg_meta[:1]:
                _dl_and_decode_raw(pm, 5 * 1024 * 1024)
            reg_cands = [
                (p, sz) for p, sz in tree_files
                if p.lower().endswith((".py", ".yaml", ".yml", ".json", ".csv"))
                and any(k in p.lower() for k in ("dataset", "registry", "benchmark", "config", "tasks"))
                and not p.lower().startswith(("tests/", "test/", "docs/", ".github/", ".vscode/"))
                and 200 <= sz <= 5 * 1024 * 1024
            ]
            reg_cands.sort(key=lambda x: (
                0 if any(k in x[0].lower() for k in ("registry", "datasets/__init__", "dataset/__init__", ".yaml", ".json", ".csv")) else 1,
                x[0].count("/"),
                -x[1],
            ))
            for p, _ in reg_cands[:2]:
                _dl_and_decode_raw(p, 5 * 1024 * 1024)
        else:
            ignore_re = re.compile(r"(package-lock|tsconfig|pyproject|pre-commit|\.github/|\.vscode/|node_modules/|^tests?/)", re.I)
            data_cands = [
                (p, sz) for p, sz in tree_files
                if p.lower().endswith((".json", ".jsonl", ".csv", ".tsv", ".xlsx", ".xml", ".txt", ".parquet", ".zip"))
                and not ignore_re.search(p)
                and p.lower() not in ("requirements.txt", "license.txt")
                and 100 <= sz <= 150 * 1024 * 1024
            ]
            data_cands.sort(key=lambda x: (
                0 if any(k in x[0].lower() for k in ("data", "qa", "score", "hed", "template", "label", "annot", "question", "corpus", "novel", "ecg", "sleep", "stim")) else 1,
                0 if x[0].lower().endswith((".jsonl", ".json", ".csv", ".tsv", ".xml", ".xlsx", ".parquet")) else 1,
                -min(x[1], 10 * 1024 * 1024),
            ))
            for p, sz in data_cands[:2]:
                if p.lower().endswith(".zip") and sz <= 100 * 1024 * 1024:
                    url = raw_base + urllib.parse.quote(p, safe="/")
                    dest = _safe_dest(ws, p, "repo_zip")
                    files_attempted += 1
                    dl = pc.download_file(url, dest, max_bytes=120 * 1024 * 1024, session=session)
                    if dl["ok"]:
                        files_downloaded += 1
                        bytes_downloaded += int(dl["bytes_downloaded"])
                        ext = pc.safe_extract_archive(dest, ws.safe_path("repo_zip_ext"), max_files=30, max_extracted_bytes=200 * 1024 * 1024)
                        if ext["ok"]:
                            for ef_str in ext["extracted_files"][:2]:
                                ef = Path(ef_str)
                                dec = decode_companion_file(ef)
                                raw_dec_items.append(dec)
                                txts, kh = _extract_texts_for_authenticity(ef, dec)
                                all_texts.extend(txts)
                                all_key_hits.update(kh)
                                all_cols.extend(dec.get("channel_names") or [])
                                decoded_files.append(_compact_decoded_record(f"{p}::{ef.name}", url, ef.stat().st_size, dec))
                                if dec.get("ok"):
                                    picked_data_in_repo = True
                else:
                    if _dl_and_decode_raw(p, 150 * 1024 * 1024):
                        picked_data_in_repo = True

            if not picked_data_in_repo and not s3_data_parsed:
                py_cands = [
                    (p, sz) for p, sz in tree_files
                    if p.lower().endswith((".py", ".yaml", ".yml", ".sh"))
                    and 200 <= sz <= 2 * 1024 * 1024
                ]
                py_cands.sort(key=lambda x: (
                    0 if any(k in x[0].lower() for k in ("dataset", "data", "download", "build", "instruct", "token", "preprocess")) else 1,
                    -min(x[1], 100000),
                ))
                for p, _ in py_cands[:2]:
                    _dl_and_decode_raw(p, 5 * 1024 * 1024)

    caveat_reason: Optional[str] = None
    if s3_data_parsed:
        download_mode = "github_plus_s3_real_data"
    elif is_harness:
        download_mode = "github_software_harness_verified"
        caveat_reason = "software_evaluation_harness_no_bundled_waveforms"
    elif picked_data_in_repo:
        download_mode = "github_direct_data_files"
    else:
        download_mode = "github_code_repo_external_data"
        caveat_reason = "code_repo_verified_payload_hosted_externally"

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        caveat_reason=caveat_reason,
    )


# ---------------------------------------------------------------------------
# Adapter 4: OpenNeuro S3 (10 entries)
# ---------------------------------------------------------------------------


def _s3_list_prefix(
    bucket_base: str,
    prefix: str,
    session: requests.Session,
    max_pages: int = 3,
    max_keys: int = 500,
) -> List[Tuple[str, int]]:
    out: List[Tuple[str, int]] = []
    token: Optional[str] = None
    for _ in range(max_pages):
        params = {"list-type": "2", "prefix": prefix, "max-keys": str(max_keys)}
        if token:
            params["continuation-token"] = token
        url = f"{bucket_base}?{urllib.parse.urlencode(params)}"
        txt, code, _, err = _http_get_text(url, session, timeout=35.0, max_bytes=8 * 1024 * 1024)
        if not txt:
            break
        try:
            root = ET.fromstring(txt)
        except ET.ParseError:
            break
        ns = (root.tag.split("}")[0] + "}") if root.tag.startswith("{") else ""
        for content in root.findall(f"{ns}Contents"):
            k_el = content.find(f"{ns}Key")
            s_el = content.find(f"{ns}Size")
            if k_el is not None and k_el.text:
                sz = int(s_el.text) if (s_el is not None and s_el.text and s_el.text.isdigit()) else 0
                out.append((k_el.text, sz))
        trunc = root.find(f"{ns}IsTruncated")
        nxt = root.find(f"{ns}NextContinuationToken")
        if trunc is not None and trunc.text == "true" and nxt is not None and nxt.text:
            token = nxt.text
        else:
            break
    return out


def _probe_openneuro_s3(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    ds_id = row["portal_record_id"]
    did = row["dataset_id"]
    bucket_url = "https://s3.amazonaws.com/openneuro.org"
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    s3_403_count = 0

    with _host_sem("s3.amazonaws.com", 4):
        keys = _s3_list_prefix(bucket_url, f"{ds_id}/", session, max_pages=3, max_keys=500)
        for subp in ("stimuli/", "derivatives/", "annotation/", "annotations/", "phenotype/", "code/"):
            sub_keys = _s3_list_prefix(bucket_url, f"{ds_id}/{subp}", session, max_pages=1, max_keys=200)
            if sub_keys:
                keys.extend(sub_keys)

        seen_k: Dict[str, int] = {}
        for k, sz in keys:
            if k not in seen_k:
                seen_k[k] = sz
        all_items = list(seen_k.items())
        notes.append(f"openneuro_s3_keys_listed={len(all_items)}")

        chosen: List[Tuple[str, int]] = []
        for std in (f"{ds_id}/dataset_description.json", f"{ds_id}/participants.tsv"):
            if std in seen_k:
                chosen.append((std, seen_k[std]))

        stim_exts = (".xlsx", ".textgrid", ".csv", ".tsv", ".txt", ".json")
        stim_cands = [
            (k, sz) for k, sz in all_items
            if k.lower().endswith(stim_exts)
            and k not in {c[0] for c in chosen}
            and 50 <= sz <= 150 * 1024 * 1024
            and any(t in k.lower() for t in ("stim", "novel", "text", "transcript", "word", "annot", "quiz", "question", "events.tsv", "phenotype", "lpp", "timing", "sentence"))
        ]
        stim_cands.sort(key=lambda x: (
            0 if any(t in x[0].lower() for t in (".textgrid", ".xlsx", "novel", "transcript", "word", "stim", "quiz", "sentence", "lpp", "timing")) else 1,
            0 if "events.tsv" in x[0].lower() else 1,
            x[1],
        ))
        picked_stim = [x for x in stim_cands if "events.tsv" not in x[0].lower()][:2]
        picked_evt = [x for x in stim_cands if "events.tsv" in x[0].lower()][:1]
        for x in picked_stim + picked_evt:
            if len(chosen) < 5 and x[0] not in {c[0] for c in chosen}:
                chosen.append(x)

        if did == "openneuro_eeg_fmri_pack":
            bold_jsons = [(k, sz) for k, sz in all_items if "bold.json" in k.lower() and sz <= 10 * 1024 * 1024]
            eeg_jsons = [(k, sz) for k, sz in all_items if "eeg.json" in k.lower() and sz <= 10 * 1024 * 1024]
            nii_count = sum(1 for k, _ in all_items if ".nii" in k.lower())
            eeg_count = sum(1 for k, _ in all_items if "/eeg/" in k.lower())
            notes.append(f"eeg_fmri_pack_anchor_{ds_id}:nii_keys={nii_count}:eeg_keys={eeg_count}")
            for x in bold_jsons[:1] + eeg_jsons[:1]:
                if x[0] not in {c[0] for c in chosen}:
                    chosen.append(x)

        if len(chosen) <= 2:
            mat_cands = sorted(
                [(k, sz) for k, sz in all_items if k.lower().endswith(".mat") and 100 <= sz <= 150 * 1024 * 1024],
                key=lambda x: x[1],
            )
            if mat_cands:
                chosen.append(mat_cands[0])

        for key, sz in chosen:
            rel = key[len(ds_id) + 1 :] if key.startswith(f"{ds_id}/") else key
            url = f"{bucket_url}/{urllib.parse.quote(key, safe='/')}"
            dest = _safe_dest(ws, rel, "on_s3")
            files_attempted += 1
            dl = pc.download_file(url, dest, max_bytes=200 * 1024 * 1024, timeout=120.0, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(rel, url, int(dl["bytes_downloaded"]), dec))
            else:
                if dl.get("status_code") == 403:
                    s3_403_count += 1
                notes.append(f"s3_dl_fail:{rel}:{dl.get('error')}")

    caveat = f"openneuro_s3_partial_acl_403_on_{s3_403_count}_files" if s3_403_count > 0 else None
    return _finalize_probe_outcome(
        row, "openneuro_s3_companion_files", files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        caveat_reason=caveat,
    )


# ---------------------------------------------------------------------------
# Adapter 5: OSF API (10 entries)
# ---------------------------------------------------------------------------


def _osf_walk_files(
    node_id: str,
    session: requests.Session,
    max_requests: int = 24,
    prefer_folder_keywords: Optional[Sequence[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    collected: List[Dict[str, Any]] = []
    notes: List[str] = []
    req_count = 0
    pref_kw = [k.lower() for k in (prefer_folder_keywords or ())]

    def _fetch_page(url: str) -> Optional[Dict[str, Any]]:
        nonlocal req_count
        if req_count >= max_requests:
            return None
        req_count += 1
        data, code, err = _http_get_json(url, session, timeout=30.0, retries=2)
        if not isinstance(data, dict):
            notes.append(f"osf_api_err:{code}:{err}")
            return None
        return data

    queue: List[Tuple[str, str, int]] = [
        (node_id, f"https://api.osf.io/v2/nodes/{node_id}/files/osfstorage/?page[size]=50", 0)
    ]

    children_data = _fetch_page(f"https://api.osf.io/v2/nodes/{node_id}/children/?page[size]=30")
    if children_data and isinstance(children_data.get("data"), list):
        child_nodes = children_data["data"]
        if child_nodes:
            notes.append(f"osf_children={len(child_nodes)}")
            child_nodes.sort(key=lambda ch: (0 if any(k in str((ch.get("attributes") or {}).get("title") or "").lower() for k in pref_kw) else 1, str((ch.get("attributes") or {}).get("title") or "").lower()))
            for ch in child_nodes[:8]:
                cid = ch.get("id")
                ctitle = str((ch.get("attributes") or {}).get("title") or cid)
                if cid:
                    queue.append((f"{ctitle}({cid})", f"https://api.osf.io/v2/nodes/{cid}/files/osfstorage/?page[size]=50", 1))

    visited_urls = set()
    while queue and req_count < max_requests:
        label, url, depth = queue.pop(0)
        if url in visited_urls:
            continue
        visited_urls.add(url)
        page = _fetch_page(url)
        if not page:
            continue
        entries = page.get("data") or []
        subfolders: List[Tuple[int, str, str]] = []
        for item in entries:
            attr = item.get("attributes") or {}
            kind = attr.get("kind")
            name = str(attr.get("name") or "")
            mpath = str(attr.get("materialized_path") or f"/{name}")
            if kind == "file":
                dl_url = (item.get("links") or {}).get("download")
                sz = int(attr.get("size") or 0)
                if dl_url:
                    collected.append({
                        "node_label": label, "name": name,
                        "path": f"{label}/{mpath.lstrip('/')}",
                        "size": sz, "download_url": dl_url,
                    })
            elif kind == "folder" and depth < 3:
                rel_href = (((item.get("relationships") or {}).get("files") or {}).get("links") or {}).get("related", {}).get("href")
                if rel_href:
                    nl = name.lower()
                    rank = 0 if any(k in nl for k in pref_kw) else (1 if any(k in nl for k in ("material", "answer", "desc", "stim", "meta", "csv", "txt", "task", "matlab", "preprocessed", "raw")) else 2)
                    subfolders.append((rank, name, rel_href))
        subfolders.sort(key=lambda x: (x[0], x[1]))
        for _, fn, href in subfolders[:6]:
            queue.append((label, href, depth + 1))

    notes.append(f"osf_files_discovered={len(collected)}:api_reqs={req_count}")
    return collected, notes


def _probe_osf(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    node_id = row["portal_record_id"]
    did = row["dataset_id"]
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    caveat_reason: Optional[str] = None

    pref_kw: List[str] = ["material", "answer", "stim", "desc", "text", "meta"]
    if "eye_tracking" in did or "gaze" in did:
        pref_kw = ["matlab", "task1", "task2", "eye", "gaze", "prepared", "desc", "answer"]
    elif "meg-masc" in did:
        pref_kw = ["stim", "bids", "sub-01", "events", "meta"]
    elif "things" in did:
        pref_kw = ["image", "concept", "stim", "meta", "eeg", "csv"]
    elif "noddi" in did:
        pref_kw = ["bids", "meta", "eeg", "fmri"]

    with _host_sem("api.osf.io", 2):
        files, walk_notes = _osf_walk_files(node_id, session, max_requests=24, prefer_folder_keywords=pref_kw)
        notes.extend(walk_notes)

        if not files:
            notes.append(f"osf_node_{node_id}_contains_0_public_files")
            return _finalize_probe_outcome(
                row, "osf_empty_public_node", 0, 0, 0, [], [], [], [], collections.Counter(), notes,
                override_status="EMPTY_OR_NO_WAVEFORM",
            )

        MAX_FILE = 220 * 1024 * 1024
        pref_exts = (".csv", ".tsv", ".xlsx", ".txt", ".json", ".jsonl", ".md", ".mat", ".npz", ".npy", ".pkl", ".wav")
        small_good = [
            f for f in files
            if f["name"].lower().endswith(pref_exts)
            and 50 <= f["size"] <= MAX_FILE
            and not f["name"].startswith(".")
        ]

        def _file_score(f: Dict[str, Any]) -> Tuple[int, int, int]:
            nl = f["name"].lower()
            pl = f["path"].lower()
            is_text_tab = nl.endswith((".csv", ".tsv", ".xlsx", ".txt", ".json", ".jsonl"))
            is_signal_mat = nl.endswith((".mat", ".npz", ".npy", ".pkl", ".wav"))
            if "eye_tracking" in did or "gaze" in did:
                return (0 if is_signal_mat else (1 if is_text_tab else 2), 0 if f["size"] >= 1000 else 1, f["size"])
            return (0 if is_text_tab else (1 if is_signal_mat else 2), 0 if any(k in pl for k in pref_kw) else 1, f["size"])

        small_good.sort(key=_file_score)
        txt_pick = [f for f in small_good if f["name"].lower().endswith((".csv", ".tsv", ".xlsx", ".txt", ".json", ".jsonl", ".md"))]
        bin_pick = [f for f in small_good if f["name"].lower().endswith((".mat", ".npz", ".npy", ".pkl", ".wav"))]
        selected: List[Dict[str, Any]] = []
        for f in txt_pick[:2] + bin_pick[:1]:
            if len(selected) < 3 and f not in selected:
                selected.append(f)

        zips = sorted([f for f in files if f["name"].lower().endswith(".zip") and f["size"] > 50], key=lambda x: x["size"])
        download_mode = "osf_direct_companion_files"

        for f in selected:
            dest = _safe_dest(ws, f["path"], "osf")
            files_attempted += 1
            dl = pc.download_file(f["download_url"], dest, max_bytes=MAX_FILE, timeout=120.0, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(f["path"], f["download_url"], int(dl["bytes_downloaded"]), dec))
            else:
                notes.append(f"osf_dl_fail:{f['name']}:{dl.get('error')}")

        # Handle large ZIPs on OSF (e.g., noddi_eeg_fmri Part1_meta_and_derivatives.zip / EEG1.zip) via GET-Range TOC + single-member extract!
        if zips and (len(decoded_files) < 2 or not any(d["format"] not in ("MARKDOWN_OR_DOC", "TEXT", "PDF_HEADER") for d in decoded_files)):
            z0 = zips[0]
            if z0["size"] <= MAX_FILE:
                dest = _safe_dest(ws, z0["name"], "osf_zip")
                files_attempted += 1
                dl = pc.download_file(z0["download_url"], dest, max_bytes=MAX_FILE, timeout=150.0, session=session)
                if dl["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dl["bytes_downloaded"])
                    ext = pc.safe_extract_archive(dest, ws.safe_path("osf_zip_ext"), max_files=40, max_extracted_bytes=350 * 1024 * 1024)
                    if ext["ok"]:
                        download_mode = "osf_zip_extract_and_parse"
                        for ef_str in ext["extracted_files"][:3]:
                            ef = Path(ef_str)
                            dec = decode_companion_file(ef)
                            raw_dec_items.append(dec)
                            txts, kh = _extract_texts_for_authenticity(ef, dec)
                            all_texts.extend(txts)
                            all_key_hits.update(kh)
                            all_cols.extend(dec.get("channel_names") or [])
                            decoded_files.append(_compact_decoded_record(f"{z0['name']}::{ef.name}", z0["download_url"], ef.stat().st_size, dec))
            else:
                toc = _remote_zip_inspect_get_only(z0["download_url"], z0["size"], session)
                if toc.get("ok"):
                    download_mode = "osf_remote_zip_range_extract"
                    caveat_reason = "oversized_zip_range_member_extracted"
                    notes.append(f"osf_remote_zip_toc:{z0['name']}:entries={toc['n_entries']}:exts={toc['extensions_summary']}")
                    # Extract 1-2 real small companion files directly from remote ZIP!
                    cands = [
                        e for e in toc["entries"]
                        if not e["is_dir"]
                        and "__MACOSX/" not in e["filename"]
                        and not e["filename"].rsplit("/", 1)[-1].startswith("._")
                        and e["compress_method"] in (0, 8)
                        and 50 <= e["compressed_size"] <= 25 * 1024 * 1024
                        and e["filename"].lower().endswith((".tsv", ".csv", ".json", ".txt", ".vhdr", ".mat"))
                    ]
                    cands.sort(key=lambda e: (0 if any(t in e["filename"].lower() for t in ("participants", "dataset_description", "events", "channels", "eeg.json")) else 1, e["compressed_size"]))
                    extracted_any = False
                    for ent in cands[:2]:
                        mdest = _safe_dest(ws, ent["filename"], "osf_zmem")
                        files_attempted += 1
                        ex = _extract_member_from_remote_zip(z0["download_url"], ent, mdest, session)
                        bytes_downloaded += int(ex.get("bytes_downloaded") or 0)
                        if ex.get("ok"):
                            files_downloaded += 1
                            extracted_any = True
                            dec = decode_companion_file(mdest)
                            raw_dec_items.append(dec)
                            txts, kh = _extract_texts_for_authenticity(mdest, dec)
                            all_texts.extend(txts)
                            all_key_hits.update(kh)
                            all_cols.extend(dec.get("channel_names") or [])
                            decoded_files.append(_compact_decoded_record(f"{z0['name']}::{ent['filename']}", z0["download_url"], mdest.stat().st_size, dec))
                    if not extracted_any:
                        decoded_files.append({
                            "path": z0["path"], "url": z0["download_url"], "ok": True, "format": "REMOTE_ZIP_TOC",
                            "file_bytes": int(toc["total_zip_bytes"] or z0["size"]), "sha256": "",
                            "n_channels": 0, "sampling_rate_hz": None, "n_samples": int(toc["n_entries"]),
                            "duration_sec": None, "modalities_detected": [], "signal_qc": None,
                            "metadata": {"n_entries": toc["n_entries"], "extensions_summary": toc["extensions_summary"], "sample_entries": [e["filename"] for e in toc["entries"][:15]]},
                            "warnings": ["oversized_zip_verified_via_http_range_toc"], "error": None,
                        })

        if not decoded_files and files:
            smallest = sorted([f for f in files if 0 < f["size"] <= MAX_FILE], key=lambda x: x["size"])
            for f in smallest[:1]:
                dest = _safe_dest(ws, f["path"], "osf")
                files_attempted += 1
                dl = pc.download_file(f["download_url"], dest, max_bytes=MAX_FILE, session=session)
                if dl["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dl["bytes_downloaded"])
                    dec = decode_companion_file(dest)
                    decoded_files.append(_compact_decoded_record(f["path"], f["download_url"], int(dl["bytes_downloaded"]), dec))
                    caveat_reason = "only_pdf_or_doc_under_cap_on_osf_root"

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        caveat_reason=caveat_reason,
    )


# ---------------------------------------------------------------------------
# Adapter 6: Zenodo API (2 entries)
# ---------------------------------------------------------------------------


def _probe_zenodo(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    api_url = row["portal_api_url"]
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    download_mode = "zenodo_direct_files"
    caveat_reason: Optional[str] = None

    with _host_sem("zenodo.org", 2):
        rec, code, err = _http_get_json(api_url, session, timeout=35.0)
        if not isinstance(rec, dict):
            notes.append(f"zenodo_api_err:{code}:{err}")
            return _finalize_probe_outcome(
                row, download_mode, 0, 0, 0, [], [], [], [], collections.Counter(), notes,
                override_status="BLOCKED_NET_OR_PORTAL" if code in (401, 403, 404) else "FAIL_CORRUPT_OR_UNREADABLE",
            )
        zfiles = rec.get("files") or []
        notes.append(f"zenodo_files_count={len(zfiles)}")
        MAX_FILE = 250 * 1024 * 1024

        direct_cands = [
            f for f in zfiles
            if f.get("key", "").lower().endswith((".csv", ".tsv", ".json", ".jsonl", ".txt", ".md", ".edf", ".mat", ".xlsx"))
            and int(f.get("size") or 0) <= MAX_FILE
        ]
        direct_cands.sort(key=lambda x: int(x.get("size") or 0))
        for f in direct_cands[:2]:
            key = f["key"]
            u = (f.get("links") or {}).get("self") or f"https://zenodo.org/records/{row['portal_record_id']}/files/{urllib.parse.quote(key)}?download=1"
            dest = _safe_dest(ws, key, "zen")
            files_attempted += 1
            dl = pc.download_file(u, dest, max_bytes=MAX_FILE, timeout=150.0, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(key, u, int(dl["bytes_downloaded"]), dec))

        archives = sorted(
            [f for f in zfiles if f.get("key", "").lower().endswith((".tar.gz", ".tgz", ".tar", ".zip"))],
            key=lambda x: int(x.get("size") or 0),
        )
        if archives and not any(d["ok"] for d in decoded_files):
            af = archives[0]
            key = af["key"]
            sz = int(af.get("size") or 0)
            u = (af.get("links") or {}).get("self") or f"https://zenodo.org/records/{row['portal_record_id']}/files/{urllib.parse.quote(key)}?download=1"
            if key.lower().endswith((".tar.gz", ".tgz", ".tar")) and sz > MAX_FILE:
                ext_dir = ws.safe_path("zenodo_tar_stream")
                st = pc.stream_extract_tar_prefix(
                    u, ext_dir, max_members=4, max_download_bytes=120 * 1024 * 1024,
                    max_extracted_bytes=200 * 1024 * 1024, timeout=120.0, session=session,
                    member_filter=lambda m: m.lower().endswith((".json", ".txt", ".csv", ".tsv", ".npy", ".wav", ".edf")),
                )
                bytes_downloaded += int(st.get("bytes_downloaded") or 0)
                extracted = st.get("extracted_files") or []
                files_attempted += max(1, len(extracted))
                if st.get("ok"):
                    download_mode = "zenodo_stream_tar_prefix"
                    files_downloaded += len(extracted)
                    for ef_str in extracted:
                        ef = Path(ef_str)
                        dec = decode_companion_file(ef)
                        raw_dec_items.append(dec)
                        txts, kh = _extract_texts_for_authenticity(ef, dec)
                        all_texts.extend(txts)
                        all_key_hits.update(kh)
                        all_cols.extend(dec.get("channel_names") or [])
                        decoded_files.append(_compact_decoded_record(f"{key}::{ef.name}", u, ef.stat().st_size, dec))
            elif sz <= MAX_FILE:
                dest = _safe_dest(ws, key, "zen_arch")
                files_attempted += 1
                dl = pc.download_file(u, dest, max_bytes=MAX_FILE, timeout=180.0, session=session)
                if dl["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dl["bytes_downloaded"])
                    ext = pc.safe_extract_archive(dest, ws.safe_path("zenodo_ext"), max_files=40, max_extracted_bytes=400 * 1024 * 1024)
                    if ext["ok"]:
                        download_mode = "zenodo_archive_extract_and_parse"
                        for ef_str in ext["extracted_files"][:3]:
                            ef = Path(ef_str)
                            dec = decode_companion_file(ef)
                            raw_dec_items.append(dec)
                            txts, kh = _extract_texts_for_authenticity(ef, dec)
                            all_texts.extend(txts)
                            all_key_hits.update(kh)
                            all_cols.extend(dec.get("channel_names") or [])
                            decoded_files.append(_compact_decoded_record(f"{key}::{ef.name}", u, ef.stat().st_size, dec))
            elif key.lower().endswith(".zip"):
                # GET-Range TOC + single real CSV & small EDF member extraction directly from Zenodo ZIP!
                toc = _remote_zip_inspect_get_only(u, sz, session)
                if toc.get("ok"):
                    download_mode = "zenodo_remote_zip_range_extract"
                    notes.append(f"zenodo_remote_zip_toc:{key}:entries={toc['n_entries']}:exts={toc['extensions_summary']}")
                    csv_ents = sorted(
                        [e for e in toc["entries"] if not e["is_dir"] and e["compress_method"] in (0, 8) and e["filename"].lower().endswith(".csv") and 50 <= e["compressed_size"] <= 20 * 1024 * 1024],
                        key=lambda e: e["compressed_size"],
                    )
                    edf_ents = sorted(
                        [e for e in toc["entries"] if not e["is_dir"] and e["compress_method"] in (0, 8) and e["filename"].lower().endswith(".edf") and 1000 <= e["compressed_size"] <= 25 * 1024 * 1024],
                        key=lambda e: e["compressed_size"],
                    )
                    picks = csv_ents[:2] + edf_ents[:1]
                    for ent in picks:
                        mdest = _safe_dest(ws, ent["filename"], "zen_zmem")
                        files_attempted += 1
                        ex = _extract_member_from_remote_zip(u, ent, mdest, session)
                        bytes_downloaded += int(ex.get("bytes_downloaded") or 0)
                        if ex.get("ok"):
                            files_downloaded += 1
                            dec = decode_companion_file(mdest)
                            raw_dec_items.append(dec)
                            txts, kh = _extract_texts_for_authenticity(mdest, dec)
                            all_texts.extend(txts)
                            all_key_hits.update(kh)
                            all_cols.extend(dec.get("channel_names") or [])
                            decoded_files.append(_compact_decoded_record(f"{key}::{ent['filename']}", u, mdest.stat().st_size, dec))
                    if not decoded_files:
                        caveat_reason = "oversized_zip_remote_toc_only"
                        decoded_files.append({
                            "path": key, "url": u, "ok": True, "format": "REMOTE_ZIP_TOC",
                            "file_bytes": int(toc["total_zip_bytes"] or sz), "sha256": "",
                            "n_channels": 0, "sampling_rate_hz": None, "n_samples": int(toc["n_entries"]),
                            "duration_sec": None, "modalities_detected": [], "signal_qc": None,
                            "metadata": {"n_entries": toc["n_entries"], "extensions_summary": toc["extensions_summary"], "sample_entries": [e["filename"] for e in toc["entries"][:15]]},
                            "warnings": ["oversized_zip_verified_via_http_range_toc"], "error": None,
                        })

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        caveat_reason=caveat_reason,
    )


# ---------------------------------------------------------------------------
# Adapter 7: Figshare API (2 entries: CASE 4.55 GB ZIP + WAY-EEG-GAL collection)
# Uses GET-Only Range TOC + single-member Range extraction!
# ---------------------------------------------------------------------------


def _probe_figshare(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    api_url = row["portal_api_url"]
    rtype = row.get("figshare_resource_type", "article")
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    download_mode = "figshare_direct_download"
    caveat_reason: Optional[str] = None

    with _host_sem("api.figshare.com", 2):
        all_files: List[Dict[str, Any]] = []
        if rtype == "collection":
            arts, code, err = _http_get_json(api_url + "?page_size=50", session, timeout=30.0)
            if not isinstance(arts, list):
                notes.append(f"figshare_coll_err:{code}:{err}")
                return _finalize_probe_outcome(row, download_mode, 0, 0, 0, [], [], [], [], collections.Counter(), notes, override_status="BLOCKED_NET_OR_PORTAL")
            notes.append(f"figshare_collection_articles={len(arts)}")
            for art in arts[:12]:
                aid = art.get("id")
                adet, _, _ = _http_get_json(f"https://api.figshare.com/v2/articles/{aid}", session, timeout=25.0)
                if isinstance(adet, dict) and isinstance(adet.get("files"), list):
                    for f in adet["files"]:
                        if f.get("download_url"):
                            all_files.append(f)
                if len(all_files) >= 12:
                    break
        else:
            adet, code, err = _http_get_json(api_url, session, timeout=30.0)
            if not isinstance(adet, dict):
                notes.append(f"figshare_art_err:{code}:{err}")
                return _finalize_probe_outcome(row, download_mode, 0, 0, 0, [], [], [], [], collections.Counter(), notes, override_status="BLOCKED_NET_OR_PORTAL")
            all_files = [f for f in (adet.get("files") or []) if f.get("download_url")]

        notes.append(f"figshare_files_listed={len(all_files)}")
        all_files.sort(key=lambda x: int(x.get("size") or 0))
        MAX_FILE = 250 * 1024 * 1024

        for f in all_files[:2]:
            name = f["name"]
            sz = int(f.get("size") or 0)
            u = f["download_url"]
            if sz > MAX_FILE and name.lower().endswith(".zip"):
                toc = _remote_zip_inspect_get_only(u, sz, session)
                if not toc.get("ok"):
                    notes.append(f"figshare_toc_fail:{name}:{toc.get('error')}")
                    continue
                download_mode = "figshare_remote_zip_range_extract"
                notes.append(f"figshare_remote_zip_toc:{name}:entries={toc['n_entries']}:exts={toc['extensions_summary']}")
                # Pick 2 real companion files (for CASE: 1 annotation CSV + 1 physiological CSV; for WAY-EEG-GAL: 1 small .mat!)
                ents = [
                    e for e in toc["entries"]
                    if not e["is_dir"]
                    and e["compress_method"] in (0, 8)
                    and 100 <= e["compressed_size"] <= 55 * 1024 * 1024
                    and e["filename"].lower().endswith((".csv", ".tsv", ".txt", ".json", ".mat"))
                ]
                ann_csvs = sorted([e for e in ents if "annot" in e["filename"].lower() and e["filename"].lower().endswith(".csv")], key=lambda e: e["compressed_size"])
                phys_csvs = sorted([e for e in ents if "physio" in e["filename"].lower() and e["filename"].lower().endswith(".csv")], key=lambda e: e["compressed_size"])
                mats = sorted([e for e in ents if e["filename"].lower().endswith(".mat")], key=lambda e: e["compressed_size"])
                other_tabs = sorted([e for e in ents if e["filename"].lower().endswith((".csv", ".tsv", ".txt", ".json"))], key=lambda e: e["compressed_size"])
                picks: List[Dict[str, Any]] = []
                for lst in (ann_csvs[:1], phys_csvs[:1], mats[:1]):
                    for item in lst:
                        if item not in picks:
                            picks.append(item)
                if not picks:
                    picks = other_tabs[:2]
                for ent in picks[:2]:
                    mdest = _safe_dest(ws, ent["filename"], "fig_zmem")
                    files_attempted += 1
                    ex = _extract_member_from_remote_zip(u, ent, mdest, session)
                    bytes_downloaded += int(ex.get("bytes_downloaded") or 0)
                    if ex.get("ok"):
                        files_downloaded += 1
                        dec = decode_companion_file(mdest)
                        raw_dec_items.append(dec)
                        txts, kh = _extract_texts_for_authenticity(mdest, dec)
                        all_texts.extend(txts)
                        all_key_hits.update(kh)
                        all_cols.extend(dec.get("channel_names") or [])
                        decoded_files.append(_compact_decoded_record(f"{name}::{ent['filename']}", u, mdest.stat().st_size, dec))
                    else:
                        notes.append(f"figshare_zmem_fail:{ent['filename']}:{ex.get('error')}")
                if not any(d["ok"] for d in decoded_files):
                    caveat_reason = "oversized_zip_remote_toc_only"
                    decoded_files.append({
                        "path": name, "url": u, "ok": True, "format": "REMOTE_ZIP_TOC",
                        "file_bytes": int(toc["total_zip_bytes"] or sz), "sha256": "",
                        "n_channels": 0, "sampling_rate_hz": None, "n_samples": int(toc["n_entries"]),
                        "duration_sec": None, "modalities_detected": [], "signal_qc": None,
                        "metadata": {"n_entries": toc["n_entries"], "extensions_summary": toc["extensions_summary"], "sample_entries": [e["filename"] for e in toc["entries"][:15]]},
                        "warnings": ["oversized_zip_verified_via_http_range_toc"], "error": None,
                    })
                if decoded_files:
                    break
            elif sz <= MAX_FILE:
                dest = _safe_dest(ws, name, "fig")
                files_attempted += 1
                dl = pc.download_file(u, dest, max_bytes=MAX_FILE, timeout=180.0, session=session)
                if not dl["ok"]:
                    notes.append(f"figshare_dl_fail:{name}:{dl.get('error')}")
                    continue
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                if name.lower().endswith(".zip"):
                    ext = pc.safe_extract_archive(dest, ws.safe_path("fig_ext"), max_files=60, max_extracted_bytes=500 * 1024 * 1024)
                    if ext["ok"]:
                        download_mode = "figshare_zip_extract_and_parse"
                        for ef_str in ext["extracted_files"][:2]:
                            ef = Path(ef_str)
                            dec = decode_companion_file(ef)
                            raw_dec_items.append(dec)
                            txts, kh = _extract_texts_for_authenticity(ef, dec)
                            all_texts.extend(txts)
                            all_key_hits.update(kh)
                            all_cols.extend(dec.get("channel_names") or [])
                            decoded_files.append(_compact_decoded_record(f"{name}::{ef.name}", u, ef.stat().st_size, dec))
                else:
                    dec = decode_companion_file(dest)
                    raw_dec_items.append(dec)
                    txts, kh = _extract_texts_for_authenticity(dest, dec)
                    all_texts.extend(txts)
                    all_key_hits.update(kh)
                    all_cols.extend(dec.get("channel_names") or [])
                    decoded_files.append(_compact_decoded_record(name, u, int(dl["bytes_downloaded"]), dec))
                break

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        caveat_reason=caveat_reason,
    )


# ---------------------------------------------------------------------------
# Adapter 8: Generic HTTP + Dryad API + FCP-INDI S3 + Deep Blue Data (7 entries)
# ---------------------------------------------------------------------------


def _probe_dryad(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    api_url = row["portal_api_url"]
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    download_mode = "dryad_api_v2_blocked"
    blocked_http = False

    with _host_sem("datadryad.org", 2):
        ds, code, err = _http_get_json(api_url, session, timeout=35.0)
        if not isinstance(ds, dict):
            notes.append(f"dryad_ds_err:{code}:{err}")
            return _finalize_probe_outcome(row, download_mode, 0, 0, 0, [], [], [], [], collections.Counter(), notes, override_status="BLOCKED_NET_OR_PORTAL")
        ver_href = (((ds.get("_links") or {}).get("stash:version") or {}).get("href"))
        ver, _, _ = _http_get_json(urllib.parse.urljoin("https://datadryad.org", ver_href), session, timeout=30.0) if ver_href else (None, None, None)
        files_href = (((ver or {}).get("_links") or {}).get("stash:files") or {}).get("href")
        fjson, _, _ = _http_get_json(urllib.parse.urljoin("https://datadryad.org", files_href) + "?per_page=100", session, timeout=30.0) if files_href else (None, None, None)
        dfiles = (((fjson or {}).get("_embedded") or {}).get("stash:files")) or []
        total_listed_bytes = sum(int(f.get("size") or 0) for f in dfiles)
        notes.append(f"dryad_api_v2_metadata_ok:files_listed={len(dfiles)}:total_bytes={total_listed_bytes}")
        notes.append("dryad_sample_files=" + ",".join(str(f.get("path")) for f in dfiles[:5]))

        dfiles.sort(key=lambda x: int(x.get("size") or 0))
        for f in dfiles[:2]:
            fpath = str(f.get("path") or "file")
            dl_href = (((f.get("_links") or {}).get("stash:download") or {}).get("href"))
            if not dl_href:
                continue
            dl_url = urllib.parse.urljoin("https://datadryad.org", dl_href)
            dest = _safe_dest(ws, fpath, "dryad")
            files_attempted += 1
            dl = pc.download_file(dl_url, dest, max_bytes=200 * 1024 * 1024, timeout=90.0, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(fpath, dl_url, int(dl["bytes_downloaded"]), dec))
                download_mode = "dryad_api_direct_files"
            else:
                if dl.get("status_code") in (401, 403):
                    blocked_http = True
                notes.append(f"dryad_dl_fail:{fpath}:{dl.get('error')}")

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
        override_status="BLOCKED_NET_OR_PORTAL" if (blocked_http and not decoded_files) else None,
    )


def _probe_generic_http(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    if row.get("portal_sub_adapter") == "dryad_api":
        return _probe_dryad(row, ws, session)

    did = row["dataset_id"]
    primary_url = row["primary_url"]
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    download_mode = "generic_http_companion"
    fcp_bucket = "https://fcp-indi.s3.amazonaws.com"

    if did == "mpi_lemon_behavioral_metadata":
        download_mode = "fcp_indi_s3_behavioral_csv"
        # Grab the real 228-subject META_File_IDs CSV + 2 real clinical/medical CSVs from Medical_LEMON!
        med_keys = _s3_list_prefix(fcp_bucket, "data/Projects/INDI/MPI-LEMON/Behavioural_Data_MPILMBB_LEMON/Medical_LEMON/", session, max_pages=1, max_keys=100)
        targets = [
            ("data/Projects/INDI/MPI-LEMON/Behavioural_Data_MPILMBB_LEMON/META_File_IDs_Age_Gender_Education_Drug_Smoke_SKID_LEMON.csv", 46190),
        ]
        med_csvs = sorted(
            [(k, sz) for k, sz in med_keys if k.lower().endswith(".csv") and sz >= 2000],
            key=lambda x: -x[1],
        )
        targets.extend(med_csvs[:2])
        notes.append(f"fcp_indi_medical_lemon_keys={len(med_keys)}")
        for k, _ in targets:
            u = f"{fcp_bucket}/{urllib.parse.quote(k, safe='/')}"
            dest = _safe_dest(ws, k, "lemon")
            files_attempted += 1
            dl = pc.download_file(u, dest, max_bytes=100 * 1024 * 1024, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(k, u, int(dl["bytes_downloaded"]), dec))

    elif did == "hbn_mri_eeg_paired":
        download_mode = "fcp_indi_and_openneuro_paired_check"
        mri_keys = _s3_list_prefix(fcp_bucket, "data/Projects/HBN/BIDS_MRI/", session, max_pages=1, max_keys=200)
        notes.append(f"fcp_indi_hbn_mri_keys={len(mri_keys)}")
        mri_meta = [(k, sz) for k, sz in mri_keys if k.lower().endswith((".tsv", ".csv", ".json")) and 20 <= sz <= 20 * 1024 * 1024]
        for k, _ in mri_meta[:1]:
            u = f"{fcp_bucket}/{urllib.parse.quote(k, safe='/')}"
            dest = _safe_dest(ws, k, "hbn_mri")
            files_attempted += 1
            dl = pc.download_file(u, dest, max_bytes=20 * 1024 * 1024, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                decoded_files.append(_compact_decoded_record(f"fcp-indi/{k}", u, int(dl["bytes_downloaded"]), dec))
        on_bucket = "https://s3.amazonaws.com/openneuro.org"
        for fn in ("ds005505/participants.tsv", "ds005505/dataset_description.json"):
            u = f"{on_bucket}/{fn}"
            dest = _safe_dest(ws, fn, "hbn_eeg")
            files_attempted += 1
            dl = pc.download_file(u, dest, max_bytes=20 * 1024 * 1024, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(f"openneuro/{fn}", u, int(dl["bytes_downloaded"]), dec))

    elif did == "natview_eeg_fmri":
        download_mode = "fcp_indi_s3_natview_bids"
        s3_keys = _s3_list_prefix(fcp_bucket, "data/Projects/NATVIEW_EEGFMRI/raw_data/", session, max_pages=2, max_keys=400)
        notes.append(f"fcp_indi_natview_raw_keys={len(s3_keys)}")
        cands = [
            (k, sz) for k, sz in s3_keys
            if k.lower().endswith((".tsv", ".csv", ".json", ".tsv.gz")) and 30 <= sz <= 50 * 1024 * 1024
        ]
        cands.sort(key=lambda x: (
            0 if any(t in x[0].lower() for t in ("participants", "dataset_description", "events.tsv", "channels.tsv", "eeg.json", "physio")) else 1,
            0 if x[1] >= 200 else 1,
            x[1],
        ))
        for k, _ in cands[:3]:
            u = f"{fcp_bucket}/{urllib.parse.quote(k, safe='/')}"
            dest = _safe_dest(ws, k, "natview")
            files_attempted += 1
            dl = pc.download_file(u, dest, max_bytes=50 * 1024 * 1024, session=session)
            if dl["ok"]:
                files_downloaded += 1
                bytes_downloaded += int(dl["bytes_downloaded"])
                dec = decode_companion_file(dest)
                raw_dec_items.append(dec)
                txts, kh = _extract_texts_for_authenticity(dest, dec)
                all_texts.extend(txts)
                all_key_hits.update(kh)
                all_cols.extend(dec.get("channel_names") or [])
                decoded_files.append(_compact_decoded_record(k, u, int(dl["bytes_downloaded"]), dec))

    elif did == "eeg-lang:brennan-hale-alice":
        download_mode = "deep_blue_data_http"
        hdrs = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        html, code, final_url, err = _http_get_text(primary_url, session, timeout=30.0, headers=hdrs)
        notes.append(f"doi_landing_http={code}:final_url={final_url}")
        if not html or code != 200:
            notes.append(f"deepblue_blocked_or_err:{code}:{err}")
            return _finalize_probe_outcome(
                row, download_mode, 0, 0, 0, [], [], [], [], collections.Counter(), notes,
                override_status="BLOCKED_NET_OR_PORTAL",
            )

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
    )


# ---------------------------------------------------------------------------
# Adapter 9: Ninapro HTTP (1 entry)
# ---------------------------------------------------------------------------


def _probe_ninapro(
    row: Dict[str, Any],
    ws: pc.SafeTempWorkspace,
    session: requests.Session,
) -> Dict[str, Any]:
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0
    decoded_files: List[Dict[str, Any]] = []
    raw_dec_items: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    all_cols: List[str] = []
    all_key_hits: collections.Counter = collections.Counter()
    download_mode = "ninapro_http_archive"

    zip_urls: List[str] = ["https://ninapro.hevs.ch/files/DB1/Preproc/s1.zip"]
    html, code, final_url, _ = _http_get_text("https://ninapro.hevs.ch/instructions/DB1.html", session, timeout=25.0)
    notes.append(f"ninapro_db1_page_http={code}")
    if html:
        soup = BeautifulSoup(html, "lxml")
        for a in soup.find_all("a", href=True):
            href = urllib.parse.urljoin(final_url, a["href"])
            if href.lower().endswith(".zip") and href not in zip_urls:
                zip_urls.append(href)

    for zu in zip_urls[:3]:
        fname = zu.rsplit("/", 1)[-1] or "ninapro_s1.zip"
        dest = _safe_dest(ws, fname, "ninapro")
        files_attempted += 1
        dl = pc.download_file(zu, dest, max_bytes=150 * 1024 * 1024, timeout=120.0, session=session)
        if dl["ok"]:
            files_downloaded += 1
            bytes_downloaded += int(dl["bytes_downloaded"])
            ext = pc.safe_extract_archive(dest, ws.safe_path("ninapro_ext"), max_files=30, max_extracted_bytes=300 * 1024 * 1024)
            if ext["ok"]:
                mats = [Path(x) for x in ext["extracted_files"] if x.lower().endswith(".mat")]
                for mf in mats[:2]:
                    dec = decode_companion_file(mf)
                    try:
                        md = scipy.io.loadmat(str(mf), squeeze_me=True)
                        mat_keys = [k for k in md.keys() if not k.startswith("__")]
                        dec.setdefault("metadata", {})["ninapro_mat_keys"] = {
                            k: list(md[k].shape) if hasattr(md[k], "shape") else type(md[k]).__name__
                            for k in mat_keys[:20]
                        }
                    except Exception:
                        pass
                    raw_dec_items.append(dec)
                    decoded_files.append(_compact_decoded_record(f"{fname}::{mf.name}", zu, mf.stat().st_size, dec))
                break
        else:
            notes.append(f"ninapro_dl_fail:{zu}:{dl.get('error')}")

    return _finalize_probe_outcome(
        row, download_mode, files_attempted, files_downloaded, bytes_downloaded,
        decoded_files, raw_dec_items, all_texts, all_cols, all_key_hits, notes,
    )


# ---------------------------------------------------------------------------
# Outcome Synthesis (Canonical synthesize_live_audit.py Schema!)
# ---------------------------------------------------------------------------


def _finalize_probe_outcome(
    row: Dict[str, Any],
    download_mode: str,
    files_attempted: int,
    files_downloaded: int,
    bytes_downloaded: int,
    decoded_files: List[Dict[str, Any]],
    raw_dec_items: List[Dict[str, Any]],
    all_texts: List[str],
    all_cols: List[str],
    all_key_hits: collections.Counter,
    notes: List[str],
    override_status: Optional[str] = None,
    caveat_reason: Optional[str] = None,
) -> Dict[str, Any]:
    files_attempted = max(int(files_attempted), int(files_downloaded))
    n_ok = sum(1 for d in decoded_files if d.get("ok"))
    n_fail = sum(1 for d in decoded_files if not d.get("ok"))
    has_real_file = any(d.get("ok") and d.get("format") not in ("REMOTE_ZIP_TOC",) for d in decoded_files)
    has_toc = any(d.get("ok") and d.get("format") == "REMOTE_ZIP_TOC" for d in decoded_files)

    if caveat_reason:
        notes.append(f"caveat:{caveat_reason}")

    if override_status:
        live_status = override_status
    elif has_real_file and bytes_downloaded > 0:
        if caveat_reason or n_fail > 0:
            live_status = "PASS_WITH_CAVEATS"
        else:
            live_status = "PASS_READY"
    elif has_toc:
        live_status = "PASS_WITH_CAVEATS"
    elif files_downloaded > 0:
        live_status = "FAIL_CORRUPT_OR_UNREADABLE"
    else:
        live_status = "BLOCKED_NET_OR_PORTAL"

    # Signal QC + L4 sync check if any waveform files were decoded
    sig_items = [d for d in raw_dec_items if d.get("ok") and isinstance(d.get("signal_qc"), dict)]
    signal_qc_summary: Optional[Dict[str, Any]] = None
    l4_sync_result: Optional[Dict[str, Any]] = None
    if sig_items:
        mods = sorted({m for d in sig_items for m in (d.get("modalities_detected") or [])})
        signal_qc_summary = {
            "n_waveform_files_decoded": len(sig_items),
            "modalities_decoded": mods,
            "qc_statuses": [d["signal_qc"].get("qc_status") for d in sig_items],
        }
        l4_sync_result = bd.verify_l4_waveform_sync(sig_items)

    auth_info = _classify_text_authenticity(
        all_texts, all_cols, all_key_hits, declared_auth=row.get("text_source_authenticity")
    )
    total_rows = 0
    missing_rates: List[float] = []
    encodings: List[str] = []
    formats_parsed: List[str] = []
    for d in decoded_files:
        if not d.get("ok"):
            continue
        if d.get("format"):
            formats_parsed.append(str(d["format"]))
        tqc = (d.get("metadata") or {}).get("tabular_qc")
        if isinstance(tqc, dict):
            total_rows += int(tqc.get("n_rows") or tqc.get("n_rows_in_prefix") or 0)
            if isinstance(tqc.get("missingness_rate"), (int, float)):
                missing_rates.append(float(tqc["missingness_rate"]))
            if tqc.get("encoding"):
                encodings.append(str(tqc["encoding"]))

    med_tlen = auth_info.get("median_text_len")
    companion_qc_summary = {
        "source_catalog": row.get("source_catalog"),
        "portal_adapter": row.get("portal_adapter"),
        "portal_sub_adapter": row.get("portal_sub_adapter"),
        "portal_record_id": row.get("portal_record_id"),
        "companions_attempted": len(decoded_files),
        "companions_decoded_ok": n_ok,
        "total_rows_parsed": total_rows,
        "median_text_len": med_tlen if (med_tlen and med_tlen > 0) else None,
        "text_source_authenticity": row.get("text_source_authenticity"),
        "text_modality_type": row.get("text_modality_type"),
        "formats_parsed": sorted(set(formats_parsed)),
        "mean_missingness_rate": round(sum(missing_rates) / len(missing_rates), 6) if missing_rates else None,
        "encodings_observed": sorted(set(encodings)),
        "text_authenticity_audit": auth_info,
    }

    return {
        "live_status": live_status,
        "download_mode": download_mode,
        "files_attempted": int(files_attempted),
        "files_downloaded": int(files_downloaded),
        "bytes_downloaded": int(bytes_downloaded),
        "decoded_files": decoded_files,
        "signal_qc_summary": signal_qc_summary,
        "l4_sync_result": l4_sync_result,
        "companion_qc_summary": companion_qc_summary,
        "notes": notes,
    }


def process_one_entry(row: Dict[str, Any]) -> Dict[str, Any]:
    gid = row["global_id"]
    did = row["dataset_id"]
    adapter = row["portal_adapter"]
    safe_id = pc.sanitize_id(gid, max_len=72)
    session = pc.make_session()
    t0 = time.monotonic()

    outcome: Optional[Dict[str, Any]] = None
    ws = pc.SafeTempWorkspace(TRACK_NAME, safe_id, min_free_gb=30.0)
    try:
        with ws:
            if adapter == "physionet_files":
                outcome = _probe_physionet(row, ws, session)
            elif adapter == "hf_dataset_api":
                outcome = _probe_hf_dataset(row, ws, session)
            elif adapter == "github_repo":
                outcome = _probe_github_repo(row, ws, session)
            elif adapter == "openneuro_s3":
                outcome = _probe_openneuro_s3(row, ws, session)
            elif adapter == "osf_api":
                outcome = _probe_osf(row, ws, session)
            elif adapter == "zenodo_api":
                outcome = _probe_zenodo(row, ws, session)
            elif adapter == "figshare_api":
                outcome = _probe_figshare(row, ws, session)
            elif adapter == "generic_http":
                outcome = _probe_generic_http(row, ws, session)
            elif adapter == "ninapro_http":
                outcome = _probe_ninapro(row, ws, session)
            else:
                outcome = _finalize_probe_outcome(
                    row, "unknown_adapter", 0, 0, 0, [], [], [], [], collections.Counter(),
                    [f"unsupported_adapter:{adapter}"], override_status="BLOCKED_NET_OR_PORTAL",
                )
    except Exception as exc:
        outcome = _finalize_probe_outcome(
            row, f"{adapter}_exception", 0, 0, 0, [], [], [], [], collections.Counter(),
            [f"unhandled_exception:{type(exc).__name__}:{exc}"],
            override_status="FAIL_CORRUPT_OR_UNREADABLE",
        )
    finally:
        session.close()

    cstats = ws.cleanup_stats
    h_free = cstats.get("h_free_gb_after")
    if h_free is None:
        h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=0.0)
    tmp_cleanup_ok = bool(cstats.get("deleted_ok")) and (not ws.path.exists())
    peak_bytes = int(cstats.get("peak_bytes") or 0)
    elapsed = round(time.monotonic() - t0, 2)
    notes_list = list(outcome["notes"]) + [f"elapsed_sec={elapsed}", f"peak_tmp_bytes={peak_bytes}"]

    return {
        "global_id": gid,
        "dataset_id": did,
        "source_track": "track4_companions",
        "live_status": outcome["live_status"],
        "verified_utc": pc.utc_now_iso(),
        "download_mode": outcome["download_mode"],
        "files_attempted": int(outcome["files_attempted"]),
        "files_downloaded": int(outcome["files_downloaded"]),
        "bytes_downloaded": int(outcome["bytes_downloaded"]),
        "peak_tmp_bytes": peak_bytes,
        "decoded_files": outcome["decoded_files"],
        "signal_qc_summary": outcome["signal_qc_summary"],
        "l4_sync_result": outcome["l4_sync_result"],
        "companion_qc_summary": outcome["companion_qc_summary"],
        "tmp_cleanup_ok": tmp_cleanup_ok,
        "h_free_gb_after": float(h_free),
        "notes": notes_list,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Track 4 Live Real-File Download & Parsing Probe (71 entries)")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--receipts", type=Path, default=RECEIPTS_PATH)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--only", type=str, nargs="*", default=None)
    parser.add_argument("--force-rerun", action="store_true")
    args = parser.parse_args()

    rows = [json.loads(ln) for ln in args.manifest.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if args.only:
        only_set = set(args.only)
        rows = [r for r in rows if r["global_id"] in only_set]

    if args.force_rerun and args.only and args.receipts.exists():
        existing = [json.loads(ln) for ln in args.receipts.read_text(encoding="utf-8").splitlines() if ln.strip()]
        kept = [rec for rec in existing if rec.get("global_id") not in set(args.only)]
        with args.receipts.open("wb") as f:
            for rec in kept:
                f.write((json.dumps(rec, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())

    store = pc.ReceiptStore(args.receipts)
    pending = [r for r in rows if not store.has(r["global_id"])]
    print(f"[track4] manifest_rows={len(rows)} already_done={len(rows) - len(pending)} pending={len(pending)} workers={args.workers}", flush=True)

    done_counter = 0
    t_start = time.monotonic()

    if pending:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            fut_map = {ex.submit(process_one_entry, r): r for r in pending}
            for fut in concurrent.futures.as_completed(fut_map):
                r = fut_map[fut]
                gid = r["global_id"]
                try:
                    rec = fut.result()
                except Exception as exc:
                    h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=0.0)
                    rec = {
                        "global_id": gid, "dataset_id": r["dataset_id"],
                        "source_track": "track4_companions",
                        "live_status": "FAIL_CORRUPT_OR_UNREADABLE",
                        "verified_utc": pc.utc_now_iso(), "download_mode": "worker_exception",
                        "files_attempted": 0, "files_downloaded": 0, "bytes_downloaded": 0,
                        "peak_tmp_bytes": 0, "decoded_files": [], "signal_qc_summary": None,
                        "l4_sync_result": None, "companion_qc_summary": {"error": str(exc)},
                        "tmp_cleanup_ok": True, "h_free_gb_after": float(h_free),
                        "notes": [f"worker_future_exc:{type(exc).__name__}:{exc}"],
                    }
                store.append(rec)
                done_counter += 1
                mb = rec["bytes_downloaded"] / (1024 * 1024)
                print(
                    f"[{done_counter:2d}/{len(pending)}] {rec['live_status']:28s} | {mb:7.2f} MB | "
                    f"files={rec['files_downloaded']}/{rec['files_attempted']} | clean={rec['tmp_cleanup_ok']} | {gid}",
                    flush=True,
                )

    track_tmp_dir = pc.TEMP_ROOT / TRACK_NAME
    if track_tmp_dir.exists():
        leftovers = list(track_tmp_dir.rglob("*"))
        if not leftovers:
            try:
                track_tmp_dir.rmdir()
            except OSError:
                pass

    all_recs = store.load_all()
    full_counts = collections.Counter(r["live_status"] for r in all_recs)
    total_bytes = sum(int(r["bytes_downloaded"]) for r in all_recs)
    cleanup_fails = [r["global_id"] for r in all_recs if not r.get("tmp_cleanup_ok")]
    elapsed_all = round(time.monotonic() - t_start, 2)

    print("\n=== TRACK 4 SUMMARY ===", flush=True)
    print(f"Total receipts in store: {len(all_recs)}", flush=True)
    print(f"Total downloaded: {total_bytes / (1024 ** 3):.3f} GiB ({total_bytes:,} bytes)", flush=True)
    print(f"Elapsed: {elapsed_all} s", flush=True)
    print(f"Cleanup failures: {len(cleanup_fails)} {cleanup_fails}", flush=True)
    print(f"Track temp dir exists: {track_tmp_dir.exists()}", flush=True)
    for k, v in sorted(full_counts.items()):
        print(f"  {k}: {v}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
