# -*- coding: utf-8 -*-
"""Hardened download, H:-drive disk-space guard, remote ZIP TOC, safe archive extraction,
safe temporary workspace cleanup, and thread-safe atomic JSONL receipt store.
"""

from __future__ import annotations

import datetime
import errno
import hashlib
import json
import math
import os
import random
import re
import shutil
import stat
import struct
import tarfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

import numpy as np
import requests
from requests.adapters import HTTPAdapter

__all__ = [
    "TEMP_ROOT",
    "REQUIRED_RECEIPT_KEYS",
    "DiskSpaceGuardError",
    "WorkspaceSecurityError",
    "WorkspaceCleanupError",
    "ArchiveSecurityError",
    "utc_now_iso",
    "sanitize_id",
    "sanitize_for_json",
    "check_disk_free_gb",
    "SafeTempWorkspace",
    "make_session",
    "http_head_probe",
    "download_file",
    "inspect_remote_zip_toc",
    "safe_extract_archive",
    "stream_extract_tar_prefix",
    "validate_receipt",
    "ReceiptStore",
]

TEMP_ROOT = Path(r"<LOCAL_TEMP_DIR>/mbs_verify_tmp")

REQUIRED_RECEIPT_KEYS = (
    "global_id",
    "dataset_id",
    "source_track",
    "live_status",
    "verified_utc",
    "download_mode",
    "files_attempted",
    "files_downloaded",
    "bytes_downloaded",
    "decoded_files",
    "signal_qc_summary",
    "l4_sync_result",
    "companion_qc_summary",
    "tmp_cleanup_ok",
    "h_free_gb_after",
    "notes",
)

_WIN_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class DiskSpaceGuardError(RuntimeError):
    """Raised when free disk space drops below the safety floor."""


class WorkspaceSecurityError(ValueError):
    """Raised when a workspace path attempts to escape TEMP_ROOT or uses symlinks/junctions."""


class WorkspaceCleanupError(RuntimeError):
    """Raised when SafeTempWorkspace cannot confirm deletion of its temporary directory."""


class ArchiveSecurityError(ValueError):
    """Raised on zip-slip, tar-slip, symlink escape, or archive bomb violation."""


# ---------------------------------------------------------------------------
# General Helpers
# ---------------------------------------------------------------------------


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sanitize_id(raw_id: str, max_len: int = 80) -> str:
    """Normalize an arbitrary dataset/slug identifier into a safe single path component."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw_id).strip()).strip("._-")
    if not cleaned:
        cleaned = "item"
    if cleaned.upper().split(".")[0] in _WIN_RESERVED_NAMES:
        cleaned = f"ds_{cleaned}"
    if len(cleaned) > max_len:
        h = hashlib.sha1(str(raw_id).encode("utf-8")).hexdigest()[:8]
        cleaned = f"{cleaned[: max_len - 9]}_{h}"
    return cleaned


def sanitize_for_json(obj: Any) -> Any:
    """Recursively convert NumPy scalars/arrays & non-finite floats into strict JSON-safe types."""
    if obj is None or isinstance(obj, (bool, str, int)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        fv = float(obj)
        return fv if math.isfinite(fv) else None
    if isinstance(obj, np.ndarray):
        return sanitize_for_json(obj.tolist())
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [sanitize_for_json(x) for x in obj]
    return str(obj)


# ---------------------------------------------------------------------------
# Disk Space Guard & Safe Temporary Workspace
# ---------------------------------------------------------------------------


def _drive_anchor(path: Union[str, Path]) -> str:
    p = Path(path)
    if p.drive:
        return f"{p.drive}\\"
    return str(p.anchor or "<LOCAL_TEMP_DIR>/")


def check_disk_free_gb(drive: Union[str, Path] = "<LOCAL_TEMP_DIR>/", min_free_gb: float = 30.0) -> float:
    """Check free space on target drive; raise DiskSpaceGuardError if below min_free_gb."""
    anchor = _drive_anchor(drive) if isinstance(drive, Path) or (len(str(drive)) > 3) else str(drive)
    usage = shutil.disk_usage(anchor)
    free_gb = usage.free / float(1024 ** 3)
    if free_gb < float(min_free_gb):
        raise DiskSpaceGuardError(
            f"Drive {anchor} free space {free_gb:.2f} GB < required {min_free_gb:.2f} GB"
        )
    return round(free_gb, 3)


def _is_symlink_or_junction(path: Path) -> bool:
    if not path.exists() and not path.is_symlink():
        return False
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400):
            return True
    except OSError:
        return False
    return False


def _validate_component(name: str, label: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise WorkspaceSecurityError(f"Empty {label}")
    if name != name.strip():
        raise WorkspaceSecurityError(f"Leading/trailing whitespace not allowed in {label}: {name!r}")
    if "\x00" in name or "/" in name or "\\" in name or ":" in name:
        raise WorkspaceSecurityError(f"Illegal path characters in {label}: {name!r}")
    if name in (".", "..") or ".." in name:
        raise WorkspaceSecurityError(f"Path traversal pattern rejected in {label}: {name!r}")
    if name.upper().split(".")[0] in _WIN_RESERVED_NAMES:
        raise WorkspaceSecurityError(f"Windows reserved device name rejected in {label}: {name!r}")
    return name


def _dir_size_bytes(root: Path) -> int:
    total = 0
    if not root.exists():
        return 0
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            try:
                if not os.path.islink(fp):
                    total += os.lstat(fp).st_size
            except OSError:
                pass
    return total


def _handle_remove_readonly(func: Callable[..., Any], path: str, exc_info: Any) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        raise


def _rmtree_with_retry(target: Path, retries: int = 5, base_delay: float = 0.15) -> None:
    last_exc: Optional[BaseException] = None
    for attempt in range(retries):
        if not target.exists():
            return
        try:
            shutil.rmtree(target, onerror=_handle_remove_readonly)
            if not target.exists():
                return
        except OSError as exc:
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(base_delay * (attempt + 1))
    if target.exists():
        raise WorkspaceCleanupError(f"Failed to remove temporary workspace {target}: {last_exc}")


class SafeTempWorkspace:
    """Strict isolated temporary workspace `<temp_root>/<track_name>/<dataset_id>/`.

    Guarantees:
    - Refuses any path traversal, drive escape, or symlink/junction escape.
    - Checks disk space guard before creation.
    - On __exit__, ALWAYS removes ONLY this dataset's directory and asserts `not target.exists()`.
    - Records `{deleted_ok, peak_bytes, h_free_gb_after}` in `self.cleanup_stats`.
    """

    def __init__(
        self,
        track_name: str,
        dataset_id: str,
        temp_root: Union[str, Path] = TEMP_ROOT,
        min_free_gb: float = 30.0,
    ) -> None:
        self.track_name = _validate_component(track_name, "track_name")
        self.dataset_id = _validate_component(dataset_id, "dataset_id")
        self.temp_root = Path(temp_root)
        self.min_free_gb = float(min_free_gb)
        self.path: Path = self.temp_root / self.track_name / self.dataset_id
        self.peak_bytes: int = 0
        self.cleanup_stats: Dict[str, Any] = {
            "deleted_ok": False,
            "peak_bytes": 0,
            "h_free_gb_after": None,
        }
        self._entered = False

    def __fspath__(self) -> str:
        return os.fspath(self.path)

    def _assert_inside_root(self, candidate: Path, root_resolved: Path) -> Path:
        if _is_symlink_or_junction(candidate):
            raise WorkspaceSecurityError(f"Symlink or junction refused: {candidate}")
        resolved = candidate.resolve()
        try:
            rel = resolved.relative_to(root_resolved)
        except ValueError as exc:
            raise WorkspaceSecurityError(
                f"Workspace path {resolved} escapes temp_root {root_resolved}"
            ) from exc
        if len(rel.parts) == 0:
            raise WorkspaceSecurityError(f"Workspace path must be strictly below {root_resolved}")
        return resolved

    def safe_path(self, rel_path: Union[str, Path]) -> Path:
        """Resolve a relative path strictly inside this dataset workspace."""
        if not self._entered:
            raise RuntimeError("SafeTempWorkspace must be entered before calling safe_path()")
        rp = Path(rel_path)
        if rp.is_absolute() or rp.drive or ".." in rp.parts:
            raise WorkspaceSecurityError(f"Unsafe relative path inside workspace: {rel_path!r}")
        ws_resolved = self.path.resolve()
        candidate = self.path / rp
        # Check every existing intermediate component for symlinks/junctions
        cur = self.path
        for part in rp.parts:
            cur = cur / part
            if cur.exists() or cur.is_symlink():
                if _is_symlink_or_junction(cur):
                    raise WorkspaceSecurityError(f"Symlink/junction inside workspace refused: {cur}")
        resolved = candidate.resolve()
        if not resolved.is_relative_to(ws_resolved):
            raise WorkspaceSecurityError(f"Child path {resolved} escapes workspace {ws_resolved}")
        return candidate

    def update_peak_bytes(self) -> int:
        cur = _dir_size_bytes(self.path)
        if cur > self.peak_bytes:
            self.peak_bytes = cur
        return self.peak_bytes

    def __enter__(self) -> "SafeTempWorkspace":
        # Check temp_root itself is not a symlink/junction pointing elsewhere
        if self.temp_root.exists() or self.temp_root.is_symlink():
            if _is_symlink_or_junction(self.temp_root):
                raise WorkspaceSecurityError(f"temp_root cannot be a symlink/junction: {self.temp_root}")

        # Enforce disk-space guard BEFORE creating directory
        drive_target = _drive_anchor(self.temp_root)
        if self.min_free_gb > 0:
            check_disk_free_gb(drive_target, min_free_gb=self.min_free_gb)

        self.temp_root.mkdir(parents=True, exist_ok=True)
        root_resolved = self.temp_root.resolve()

        track_dir = self.temp_root / self.track_name
        if track_dir.exists() or track_dir.is_symlink():
            self._assert_inside_root(track_dir, root_resolved)
        track_dir.mkdir(parents=True, exist_ok=True)
        track_resolved = self._assert_inside_root(track_dir, root_resolved)

        target = track_dir / self.dataset_id
        if target.exists() or target.is_symlink():
            target_resolved = self._assert_inside_root(target, root_resolved)
            if target_resolved == track_resolved:
                raise WorkspaceSecurityError("Dataset target equals track directory")
        else:
            # Verify lexical resolution before mkdir
            target_resolved = target.resolve()
            if not target_resolved.is_relative_to(track_resolved) or target_resolved == track_resolved:
                raise WorkspaceSecurityError(
                    f"Dataset target {target_resolved} escapes track directory {track_resolved}"
                )

        target.mkdir(parents=True, exist_ok=True)
        final_resolved = self._assert_inside_root(target, root_resolved)
        if not final_resolved.is_relative_to(track_resolved) or final_resolved == track_resolved:
            raise WorkspaceSecurityError("Post-create workspace validation failed")

        self.path = target
        self._entered = True
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        deleted_ok = False
        cleanup_err: Optional[BaseException] = None
        try:
            self.update_peak_bytes()
            root_resolved = self.temp_root.resolve()
            if self.path.exists() or self.path.is_symlink():
                # Re-verify safety before deleting!
                if _is_symlink_or_junction(self.path):
                    raise WorkspaceSecurityError(
                        f"Refusing to rmtree symlink/junction at exit: {self.path}"
                    )
                resolved = self.path.resolve()
                if not resolved.is_relative_to(root_resolved) or resolved == root_resolved:
                    raise WorkspaceSecurityError(
                        f"Refusing to delete path outside temp_root: {resolved}"
                    )
                _rmtree_with_retry(self.path)
            if self.path.exists():
                raise WorkspaceCleanupError(f"Workspace still exists after rmtree: {self.path}")
            deleted_ok = True
        except BaseException as err:
            cleanup_err = err
            deleted_ok = False
        finally:
            self._entered = False
            try:
                drive_anchor = _drive_anchor(self.temp_root)
                free_gb = round(shutil.disk_usage(drive_anchor).free / float(1024 ** 3), 3)
            except OSError:
                free_gb = None
            self.cleanup_stats = {
                "deleted_ok": bool(deleted_ok),
                "peak_bytes": int(self.peak_bytes),
                "h_free_gb_after": free_gb,
            }

        if cleanup_err is not None and exc_type is None:
            raise cleanup_err
        return False


# ---------------------------------------------------------------------------
# HTTP Session, HEAD Probe, Streaming Download & Remote ZIP TOC
# ---------------------------------------------------------------------------


def make_session(
    user_agent: str = "MultiBioSignal-LiveAudit/3.0 (academic-research; +https://github.com/KennyMcSimpson)",
    pool_maxsize: int = 16,
) -> requests.Session:
    """Create a pooled requests.Session with polite User-Agent."""
    sess = requests.Session()
    adapter = HTTPAdapter(pool_connections=pool_maxsize, pool_maxsize=pool_maxsize)
    sess.mount("http://", adapter)
    sess.mount("https://", adapter)
    sess.headers.update({"User-Agent": user_agent})
    return sess


def _backoff_sleep(attempt: int, retry_after: Optional[str] = None, base: float = 1.0) -> None:
    if retry_after:
        try:
            wait = min(30.0, max(0.5, float(retry_after)))
            time.sleep(wait)
            return
        except ValueError:
            pass
    wait = min(30.0, base * (2 ** attempt) + random.uniform(0.05, 0.35))
    time.sleep(wait)


def http_head_probe(
    url: str,
    timeout: float = 30.0,
    retries: int = 2,
    session: Optional[requests.Session] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Probe remote URL metadata (Content-Length, Accept-Ranges, Content-Type) cleanly."""
    sess = session or make_session()
    own_sess = session is None
    req_headers = dict(headers or {})
    last_err: Optional[str] = None
    try:
        for attempt in range(retries + 1):
            try:
                r = sess.head(url, allow_redirects=True, timeout=timeout, headers=req_headers)
                if r.status_code in _RETRYABLE_STATUS and attempt < retries:
                    _backoff_sleep(attempt, r.headers.get("Retry-After"))
                    continue
                content_len = None
                if "Content-Length" in r.headers:
                    try:
                        content_len = int(r.headers["Content-Length"])
                    except ValueError:
                        content_len = None

                accept_ranges = r.headers.get("Accept-Ranges", "").lower()
                # Fallback to 1-byte Range GET if HEAD rejected (405/501) or Content-Length omitted
                if r.status_code in (405, 501) or (r.status_code == 200 and content_len is None):
                    rng_headers = dict(req_headers)
                    rng_headers["Range"] = "bytes=0-0"
                    with sess.get(url, allow_redirects=True, timeout=timeout, headers=rng_headers, stream=True) as gr:
                        cr = gr.headers.get("Content-Range", "")
                        m = re.search(r"/(\d+)$", cr)
                        if m:
                            content_len = int(m.group(1))
                            accept_ranges = "bytes"
                        elif "Content-Length" in gr.headers and gr.status_code == 200:
                            try:
                                content_len = int(gr.headers["Content-Length"])
                            except ValueError:
                                pass
                        return {
                            "ok": gr.status_code in (200, 206),
                            "url": url,
                            "final_url": gr.url,
                            "status_code": gr.status_code,
                            "content_length": content_len,
                            "accept_ranges": accept_ranges or ("bytes" if gr.status_code == 206 else ""),
                            "content_type": gr.headers.get("Content-Type", ""),
                            "etag": gr.headers.get("ETag", ""),
                            "last_modified": gr.headers.get("Last-Modified", ""),
                            "error": None if gr.status_code in (200, 206) else f"HTTP {gr.status_code}",
                        }

                return {
                    "ok": 200 <= r.status_code < 300,
                    "url": url,
                    "final_url": r.url,
                    "status_code": r.status_code,
                    "content_length": content_len,
                    "accept_ranges": accept_ranges,
                    "content_type": r.headers.get("Content-Type", ""),
                    "etag": r.headers.get("ETag", ""),
                    "last_modified": r.headers.get("Last-Modified", ""),
                    "error": None if 200 <= r.status_code < 300 else f"HTTP {r.status_code}",
                }
            except requests.RequestException as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < retries:
                    _backoff_sleep(attempt)
                    continue
        return {
            "ok": False,
            "url": url,
            "final_url": url,
            "status_code": None,
            "content_length": None,
            "accept_ranges": "",
            "content_type": "",
            "etag": "",
            "last_modified": "",
            "error": last_err or "head_probe_failed",
        }
    finally:
        if own_sess:
            sess.close()


def download_file(
    url: str,
    dest: Union[str, Path],
    *,
    max_bytes: int = 500 * 1024 * 1024,
    timeout: float = 60.0,
    retries: int = 3,
    session: Optional[requests.Session] = None,
    headers: Optional[Dict[str, str]] = None,
    chunk_size: int = 65536,
) -> Dict[str, Any]:
    """Stream-download URL to dest with retry/backoff, live SHA-256, MB/s, and hard max_bytes abort."""
    dest_path = Path(dest)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    sess = session or make_session()
    own_sess = session is None
    req_headers = dict(headers or {})

    last_err: Optional[str] = None
    last_status: Optional[int] = None

    def _remove_partial() -> None:
        try:
            if dest_path.exists():
                dest_path.unlink()
        except OSError:
            pass

    try:
        for attempt in range(retries + 1):
            t0 = time.monotonic()
            h = hashlib.sha256()
            n_bytes = 0
            try:
                with sess.get(
                    url,
                    stream=True,
                    allow_redirects=True,
                    timeout=timeout,
                    headers=req_headers,
                ) as r:
                    last_status = r.status_code
                    if r.status_code in _RETRYABLE_STATUS and attempt < retries:
                        _backoff_sleep(attempt, r.headers.get("Retry-After"))
                        continue
                    if r.status_code not in (200, 206):
                        return {
                            "ok": False,
                            "url": url,
                            "final_url": r.url,
                            "dest": str(dest_path),
                            "status_code": r.status_code,
                            "bytes_downloaded": 0,
                            "sha256": "",
                            "elapsed_sec": round(time.monotonic() - t0, 4),
                            "mb_per_sec": 0.0,
                            "content_type": r.headers.get("Content-Type", ""),
                            "aborted_max_bytes": False,
                            "error": f"HTTP {r.status_code}",
                        }

                    cl_hdr = r.headers.get("Content-Length")
                    if cl_hdr is not None:
                        try:
                            cl_int = int(cl_hdr)
                            if cl_int > max_bytes:
                                return {
                                    "ok": False,
                                    "url": url,
                                    "final_url": r.url,
                                    "dest": str(dest_path),
                                    "status_code": r.status_code,
                                    "bytes_downloaded": 0,
                                    "content_length": cl_int,
                                    "sha256": "",
                                    "elapsed_sec": round(time.monotonic() - t0, 4),
                                    "mb_per_sec": 0.0,
                                    "content_type": r.headers.get("Content-Type", ""),
                                    "aborted_max_bytes": True,
                                    "error": f"Content-Length {cl_int} exceeds max_bytes {max_bytes}",
                                }
                        except ValueError:
                            pass

                    with dest_path.open("wb") as f:
                        for chunk in r.iter_content(chunk_size=chunk_size):
                            if not chunk:
                                continue
                            n_bytes += len(chunk)
                            if n_bytes > max_bytes:
                                f.close()
                                _remove_partial()
                                elapsed = max(1e-6, time.monotonic() - t0)
                                return {
                                    "ok": False,
                                    "url": url,
                                    "final_url": r.url,
                                    "dest": str(dest_path),
                                    "status_code": r.status_code,
                                    "bytes_downloaded": n_bytes,
                                    "sha256": "",
                                    "elapsed_sec": round(elapsed, 4),
                                    "mb_per_sec": round((n_bytes / (1024 * 1024)) / elapsed, 4),
                                    "content_type": r.headers.get("Content-Type", ""),
                                    "aborted_max_bytes": True,
                                    "error": f"Stream exceeded max_bytes ({max_bytes}); partial file removed",
                                }
                            f.write(chunk)
                            h.update(chunk)

                    elapsed = max(1e-6, time.monotonic() - t0)
                    return {
                        "ok": True,
                        "url": url,
                        "final_url": r.url,
                        "dest": str(dest_path),
                        "status_code": r.status_code,
                        "bytes_downloaded": n_bytes,
                        "sha256": h.hexdigest(),
                        "elapsed_sec": round(elapsed, 4),
                        "mb_per_sec": round((n_bytes / (1024 * 1024)) / elapsed, 4),
                        "content_type": r.headers.get("Content-Type", ""),
                        "aborted_max_bytes": False,
                        "error": None,
                    }
            except requests.RequestException as exc:
                _remove_partial()
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < retries:
                    _backoff_sleep(attempt)
                    continue
        return {
            "ok": False,
            "url": url,
            "final_url": url,
            "dest": str(dest_path),
            "status_code": last_status,
            "bytes_downloaded": 0,
            "sha256": "",
            "elapsed_sec": 0.0,
            "mb_per_sec": 0.0,
            "content_type": "",
            "aborted_max_bytes": False,
            "error": last_err or "download_failed",
        }
    finally:
        if own_sess:
            sess.close()


def _parse_zip_central_directory(cd_bytes: bytes) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    pos = 0
    end = len(cd_bytes)
    while pos + 46 <= end:
        sig = cd_bytes[pos : pos + 4]
        if sig != b"PK\x01\x02":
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
            _ext_attr,
            _rel_off,
        ) = struct.unpack("<HHHHHHIIIHHHHHII", cd_bytes[pos + 4 : pos + 46])

        fn_start = pos + 46
        fn_end = fn_start + fname_len
        ex_end = fn_end + extra_len
        cm_end = ex_end + comment_len
        if cm_end > end:
            break

        raw_name = cd_bytes[fn_start:fn_end]
        encoding = "utf-8" if (flags & 0x800) else "cp437"
        filename = raw_name.decode(encoding, errors="replace")

        # Parse ZIP64 extra field (header id 0x0001) if sizes are 0xFFFFFFFF
        if comp_size == 0xFFFFFFFF or uncomp_size == 0xFFFFFFFF:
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
                    break
                ep += hsz

        entries.append(
            {
                "filename": filename,
                "compressed_size": int(comp_size),
                "uncompressed_size": int(uncomp_size),
                "compress_method": int(comp_method),
                "is_dir": filename.endswith("/"),
            }
        )
        pos = cm_end
    return entries


def inspect_remote_zip_toc(
    url: str,
    *,
    timeout: float = 30.0,
    retries: int = 2,
    session: Optional[requests.Session] = None,
    headers: Optional[Dict[str, str]] = None,
    tail_bytes: int = 65536,
    max_cd_bytes: int = 20 * 1024 * 1024,
) -> Dict[str, Any]:
    """Inspect a remote ZIP archive's table of contents via HTTP Range EOCD + Central Directory.

    Supports both standard ZIP32 and ZIP64 (>4 GB archives) without downloading the full payload!
    """
    sess = session or make_session()
    own_sess = session is None
    req_headers = dict(headers or {})

    def _fetch_range(start: int, end: int) -> Tuple[Optional[bytes], Optional[int], Optional[str]]:
        h = dict(req_headers)
        h["Range"] = f"bytes={start}-{end}"
        last_err = None
        for attempt in range(retries + 1):
            try:
                r = sess.get(url, allow_redirects=True, timeout=timeout, headers=h)
                if r.status_code in _RETRYABLE_STATUS and attempt < retries:
                    _backoff_sleep(attempt, r.headers.get("Retry-After"))
                    continue
                if r.status_code == 206:
                    total = None
                    cr = r.headers.get("Content-Range", "")
                    m = re.search(r"/(\d+)$", cr)
                    if m:
                        total = int(m.group(1))
                    return r.content, total, None
                if r.status_code == 200 and start == 0 and len(r.content) <= max_cd_bytes:
                    return r.content, len(r.content), None
                return None, None, f"Range request returned HTTP {r.status_code}"
            except requests.RequestException as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < retries:
                    _backoff_sleep(attempt)
        return None, None, last_err or "range_request_failed"

    try:
        head = http_head_probe(url, timeout=timeout, retries=retries, session=sess, headers=req_headers)
        if not head["ok"] or not head.get("content_length"):
            return {
                "ok": False,
                "url": url,
                "total_zip_bytes": head.get("content_length"),
                "is_zip64": False,
                "n_entries": 0,
                "total_uncompressed_bytes": 0,
                "extensions_summary": {},
                "entries": [],
                "error": head.get("error") or "Unable to determine remote ZIP size",
            }

        total_size = int(head["content_length"])
        if total_size < 22:
            return {
                "ok": False,
                "url": url,
                "total_zip_bytes": total_size,
                "is_zip64": False,
                "n_entries": 0,
                "total_uncompressed_bytes": 0,
                "extensions_summary": {},
                "entries": [],
                "error": f"Remote file too small to be a ZIP ({total_size} < 22 bytes)",
            }

        tail_start = max(0, total_size - min(total_size, tail_bytes))
        tail_data, _, err = _fetch_range(tail_start, total_size - 1)
        if tail_data is None:
            return {
                "ok": False,
                "url": url,
                "total_zip_bytes": total_size,
                "is_zip64": False,
                "n_entries": 0,
                "total_uncompressed_bytes": 0,
                "extensions_summary": {},
                "entries": [],
                "error": err or "Range tail fetch failed",
            }

        eocd_idx = tail_data.rfind(b"PK\x05\x06")
        if eocd_idx == -1 or eocd_idx + 22 > len(tail_data):
            return {
                "ok": False,
                "url": url,
                "total_zip_bytes": total_size,
                "is_zip64": False,
                "n_entries": 0,
                "total_uncompressed_bytes": 0,
                "extensions_summary": {},
                "entries": [],
                "error": "ZIP EOCD signature (PK\\x05\\x06) not found in tail bytes",
            }

        (
            _disk_no,
            _cd_disk,
            _entries_disk,
            cd_entries,
            cd_size,
            cd_offset,
            _comment_len,
        ) = struct.unpack("<HHHHIIH", tail_data[eocd_idx + 4 : eocd_idx + 22])

        is_zip64 = False
        if cd_entries == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
            is_zip64 = True
            loc_idx = eocd_idx - 20
            if loc_idx < 0 or tail_data[loc_idx : loc_idx + 4] != b"PK\x06\x07":
                return {
                    "ok": False,
                    "url": url,
                    "total_zip_bytes": total_size,
                    "is_zip64": True,
                    "n_entries": 0,
                    "total_uncompressed_bytes": 0,
                    "extensions_summary": {},
                    "entries": [],
                    "error": "ZIP64 EOCD locator (PK\\x06\\x07) missing",
                }
            z64_eocd_off = struct.unpack("<Q", tail_data[loc_idx + 8 : loc_idx + 16])[0]
            if z64_eocd_off >= tail_start and (z64_eocd_off - tail_start + 56) <= len(tail_data):
                z64_buf = tail_data[z64_eocd_off - tail_start : z64_eocd_off - tail_start + 56]
            else:
                z64_buf, _, zerr = _fetch_range(z64_eocd_off, z64_eocd_off + 55)
                if z64_buf is None or len(z64_buf) < 56:
                    return {
                        "ok": False,
                        "url": url,
                        "total_zip_bytes": total_size,
                        "is_zip64": True,
                        "n_entries": 0,
                        "total_uncompressed_bytes": 0,
                        "extensions_summary": {},
                        "entries": [],
                        "error": zerr or "Failed to fetch ZIP64 EOCD record",
                    }
            if z64_buf[:4] != b"PK\x06\x06":
                return {
                    "ok": False,
                    "url": url,
                    "total_zip_bytes": total_size,
                    "is_zip64": True,
                    "n_entries": 0,
                    "total_uncompressed_bytes": 0,
                    "extensions_summary": {},
                    "entries": [],
                    "error": "Invalid ZIP64 EOCD signature",
                }
            cd_entries, cd_size, cd_offset = struct.unpack("<QQQ", z64_buf[32:56])

        if cd_size > max_cd_bytes:
            return {
                "ok": False,
                "url": url,
                "total_zip_bytes": total_size,
                "is_zip64": is_zip64,
                "n_entries": int(cd_entries),
                "total_uncompressed_bytes": 0,
                "extensions_summary": {},
                "entries": [],
                "error": f"Central Directory size {cd_size} exceeds safety cap {max_cd_bytes}",
            }

        if cd_offset >= tail_start and (cd_offset + cd_size) <= tail_start + len(tail_data):
            cd_bytes = tail_data[cd_offset - tail_start : cd_offset - tail_start + cd_size]
        else:
            cd_bytes, _, cerr = _fetch_range(cd_offset, cd_offset + cd_size - 1)
            if cd_bytes is None:
                return {
                    "ok": False,
                    "url": url,
                    "total_zip_bytes": total_size,
                    "is_zip64": is_zip64,
                    "n_entries": int(cd_entries),
                    "total_uncompressed_bytes": 0,
                    "extensions_summary": {},
                    "entries": [],
                    "error": cerr or "Central Directory range fetch failed",
                }

        entries = _parse_zip_central_directory(cd_bytes)
        ext_counts: Dict[str, int] = {}
        total_uncomp = 0
        for e in entries:
            if not e["is_dir"]:
                total_uncomp += e["uncompressed_size"]
                ext = Path(e["filename"]).suffix.lower() or "(no_ext)"
                ext_counts[ext] = ext_counts.get(ext, 0) + 1

        return {
            "ok": True,
            "url": url,
            "total_zip_bytes": total_size,
            "is_zip64": is_zip64,
            "n_entries": len(entries),
            "total_uncompressed_bytes": total_uncomp,
            "extensions_summary": ext_counts,
            "entries": entries,
            "error": None,
        }
    finally:
        if own_sess:
            sess.close()


# ---------------------------------------------------------------------------
# Safe Archive Extraction (Zip-Slip / Tar-Slip / Symlink / Bomb Defense)
# ---------------------------------------------------------------------------


def _validate_archive_member_path(member_name: str, dest_root: Path) -> Path:
    if not member_name or "\x00" in member_name:
        raise ArchiveSecurityError(f"Null/empty archive member name: {member_name!r}")
    norm = member_name.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        raise ArchiveSecurityError(f"Absolute/drive-prefixed archive path blocked: {member_name!r}")
    parts = [pt for pt in norm.split("/") if pt not in ("", ".")]
    if any(pt == ".." for pt in parts):
        raise ArchiveSecurityError(f"Archive path traversal ('..') blocked: {member_name!r}")
    if any(pt.upper().split(".")[0] in _WIN_RESERVED_NAMES for pt in parts):
        raise ArchiveSecurityError(f"Windows reserved name in archive blocked: {member_name!r}")
    target = (dest_root.joinpath(*parts)).resolve()
    if not target.is_relative_to(dest_root):
        raise ArchiveSecurityError(f"Archive member escapes dest_dir: {member_name!r} -> {target}")
    return target


def safe_extract_archive(
    archive_path: Union[str, Path],
    dest_dir: Union[str, Path],
    *,
    max_files: int = 200,
    max_extracted_bytes: int = 2 * 1024 ** 3,
    member_filter: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Safely extract .zip or .tar(.gz/.bz2/.xz) blocking zip-slip, symlinks & decompression bombs."""
    arch = Path(archive_path)
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    dest_root = dest.resolve()

    if not arch.exists() or not arch.is_file():
        return {
            "ok": False,
            "extracted_files": [],
            "total_extracted_bytes": 0,
            "n_extracted": 0,
            "error": f"Archive not found: {arch}",
        }

    extracted: List[str] = []
    total_bytes = 0
    low = arch.name.lower()

    if zipfile.is_zipfile(str(arch)):
        with zipfile.ZipFile(str(arch), "r") as zf:
            infos = zf.infolist()
            # Pass 1: validate EVERY member path before extracting anything (strict zip-slip block)
            for info in infos:
                # Detect Unix symlink mode 0o120000 in external_attr
                mode = (info.external_attr >> 16) & 0o170000
                if mode == stat.S_IFLNK:
                    raise ArchiveSecurityError(f"ZIP symlink member blocked: {info.filename!r}")
                _validate_archive_member_path(info.filename, dest_root)

            # Pass 2: bounded streaming extraction
            for info in infos:
                if info.is_dir():
                    continue
                if member_filter is not None and not member_filter(info.filename):
                    continue
                if len(extracted) >= max_files:
                    break
                if total_bytes + info.file_size > max_extracted_bytes:
                    raise ArchiveSecurityError(
                        f"ZIP extracted bytes cap ({max_extracted_bytes}) exceeded at {info.filename!r}"
                    )
                target = _validate_archive_member_path(info.filename, dest_root)
                target.parent.mkdir(parents=True, exist_ok=True)
                written = 0
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    while True:
                        buf = src.read(65536)
                        if not buf:
                            break
                        written += len(buf)
                        if total_bytes + written > max_extracted_bytes:
                            dst.close()
                            try:
                                target.unlink()
                            except OSError:
                                pass
                            raise ArchiveSecurityError(
                                f"ZIP bomb detected: streaming bytes exceeded {max_extracted_bytes} at {info.filename!r}"
                            )
                        dst.write(buf)
                total_bytes += written
                extracted.append(str(target))
        return {
            "ok": True,
            "extracted_files": extracted,
            "total_extracted_bytes": total_bytes,
            "n_extracted": len(extracted),
            "error": None,
        }

    if low.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")) or tarfile.is_tarfile(str(arch)):
        with tarfile.open(str(arch), "r:*") as tf:
            members = tf.getmembers()
            for m in members:
                if m.issym() or m.islnk() or m.isdev():
                    raise ArchiveSecurityError(f"TAR symlink/hardlink/device blocked: {m.name!r}")
                _validate_archive_member_path(m.name, dest_root)

            for m in members:
                if not m.isfile():
                    continue
                if member_filter is not None and not member_filter(m.name):
                    continue
                if len(extracted) >= max_files:
                    break
                if total_bytes + m.size > max_extracted_bytes:
                    raise ArchiveSecurityError(
                        f"TAR extracted bytes cap ({max_extracted_bytes}) exceeded at {m.name!r}"
                    )
                target = _validate_archive_member_path(m.name, dest_root)
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(m)
                if src is None:
                    continue
                written = 0
                with src, target.open("wb") as dst:
                    while True:
                        buf = src.read(65536)
                        if not buf:
                            break
                        written += len(buf)
                        if total_bytes + written > max_extracted_bytes:
                            dst.close()
                            try:
                                target.unlink()
                            except OSError:
                                pass
                            raise ArchiveSecurityError(
                                f"TAR bomb detected: streaming bytes exceeded {max_extracted_bytes}"
                            )
                        dst.write(buf)
                total_bytes += written
                extracted.append(str(target))
        return {
            "ok": True,
            "extracted_files": extracted,
            "total_extracted_bytes": total_bytes,
            "n_extracted": len(extracted),
            "error": None,
        }

    return {
        "ok": False,
        "extracted_files": [],
        "total_extracted_bytes": 0,
        "n_extracted": 0,
        "error": f"Unsupported archive format: {arch.name}",
    }


class _BoundedStreamReader:
    """Wrap raw HTTP stream to cap total compressed bytes read while tracking count & SHA-256."""

    def __init__(self, raw_stream: Any, max_bytes: int) -> None:
        self._raw = raw_stream
        self.max_bytes = max_bytes
        self.bytes_read = 0
        self.limit_hit = False

    def read(self, size: int = -1) -> bytes:
        if self.bytes_read >= self.max_bytes:
            self.limit_hit = True
            return b""
        rem = self.max_bytes - self.bytes_read
        to_read = rem if (size is None or size < 0) else min(size, rem)
        data = self._raw.read(to_read)
        self.bytes_read += len(data)
        return data


def stream_extract_tar_prefix(
    url: str,
    dest_dir: Union[str, Path],
    *,
    max_members: int = 3,
    max_download_bytes: int = 150 * 1024 * 1024,
    max_extracted_bytes: int = 200 * 1024 * 1024,
    timeout: float = 60.0,
    session: Optional[requests.Session] = None,
    headers: Optional[Dict[str, str]] = None,
    member_filter: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """Stream-extract the first `max_members` real files from a giant remote .tar.gz without downloading the full archive."""
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    dest_root = dest.resolve()
    sess = session or make_session()
    own_sess = session is None

    extracted: List[str] = []
    total_extracted = 0
    bytes_downloaded = 0
    try:
        with sess.get(url, stream=True, allow_redirects=True, timeout=timeout, headers=headers or {}) as r:
            if r.status_code != 200:
                return {
                    "ok": False,
                    "status_code": r.status_code,
                    "bytes_downloaded": 0,
                    "extracted_files": [],
                    "error": f"HTTP {r.status_code}",
                }
            r.raw.decode_content = False
            bounded = _BoundedStreamReader(r.raw, max_download_bytes)
            try:
                with tarfile.open(fileobj=bounded, mode="r|*") as tf:
                    for member in tf:
                        if member.issym() or member.islnk() or member.isdev():
                            raise ArchiveSecurityError(f"Streaming TAR symlink/device blocked: {member.name!r}")
                        if not member.isfile():
                            continue
                        target = _validate_archive_member_path(member.name, dest_root)
                        if member_filter is not None and not member_filter(member.name):
                            continue
                        if member.size > max_extracted_bytes - total_extracted:
                            continue
                        src = tf.extractfile(member)
                        if src is None:
                            continue
                        target.parent.mkdir(parents=True, exist_ok=True)
                        written = 0
                        with target.open("wb") as dst:
                            while True:
                                buf = src.read(65536)
                                if not buf:
                                    break
                                written += len(buf)
                                if total_extracted + written > max_extracted_bytes:
                                    dst.close()
                                    try:
                                        target.unlink()
                                    except OSError:
                                        pass
                                    raise ArchiveSecurityError("Streaming TAR extracted cap exceeded")
                                dst.write(buf)
                        total_extracted += written
                        extracted.append(str(target))
                        if len(extracted) >= max_members:
                            break
            except (EOFError, tarfile.ReadError):
                # Expected when bounded download cap cuts off the stream after extracting members
                pass
            bytes_downloaded = bounded.bytes_read

        return {
            "ok": len(extracted) > 0,
            "status_code": 200,
            "bytes_downloaded": bytes_downloaded,
            "total_extracted_bytes": total_extracted,
            "extracted_files": extracted,
            "error": None if extracted else "No matching files extracted within stream cap",
        }
    except ArchiveSecurityError:
        raise
    except Exception as exc:
        return {
            "ok": False,
            "status_code": None,
            "bytes_downloaded": bytes_downloaded,
            "extracted_files": extracted,
            "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        if own_sess:
            sess.close()


# ---------------------------------------------------------------------------
# Thread-Safe Atomic JSONL Receipt Store
# ---------------------------------------------------------------------------


def validate_receipt(receipt: Dict[str, Any]) -> None:
    """Strictly validate receipt schema before persistence."""
    if not isinstance(receipt, dict):
        raise ValueError("Receipt must be a dict")
    missing = [k for k in REQUIRED_RECEIPT_KEYS if k not in receipt]
    if missing:
        raise ValueError(f"Receipt missing required keys: {missing}")

    for sk in ("global_id", "dataset_id", "source_track", "live_status", "verified_utc", "download_mode"):
        val = receipt[sk]
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Receipt field {sk!r} must be a non-empty string, got {val!r}")

    for ik in ("files_attempted", "files_downloaded", "bytes_downloaded"):
        val = receipt[ik]
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise ValueError(f"Receipt field {ik!r} must be an int >= 0, got {val!r}")

    if not isinstance(receipt["decoded_files"], list):
        raise ValueError("Receipt field 'decoded_files' must be a list")

    for dk in ("signal_qc_summary", "l4_sync_result", "companion_qc_summary"):
        val = receipt[dk]
        if val is not None and not isinstance(val, dict):
            raise ValueError(f"Receipt field {dk!r} must be a dict or None, got {type(val).__name__}")

    if not isinstance(receipt["tmp_cleanup_ok"], bool):
        raise ValueError(f"Receipt field 'tmp_cleanup_ok' must be bool, got {receipt['tmp_cleanup_ok']!r}")

    h_free = receipt["h_free_gb_after"]
    if isinstance(h_free, bool) or not isinstance(h_free, (int, float)) or not math.isfinite(float(h_free)) or float(h_free) < 0:
        raise ValueError(f"Receipt field 'h_free_gb_after' must be finite number >= 0, got {h_free!r}")

    notes = receipt["notes"]
    if not isinstance(notes, (str, list)):
        raise ValueError(f"Receipt field 'notes' must be str or list, got {type(notes).__name__}")


class ReceiptStore:
    """Thread-safe, resume-capable, schema-validated UTF-8 (no BOM) JSONL receipt store."""

    def __init__(self, jsonl_path: Union[str, Path]) -> None:
        self.path = Path(jsonl_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._completed: Dict[str, Dict[str, Any]] = {}
        self._load_existing()

    def _load_existing(self) -> None:
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as f:
            for line_no, raw in enumerate(f, start=1):
                s = raw.strip()
                if not s:
                    continue
                try:
                    rec = json.loads(s)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Corrupt JSONL line {line_no} in {self.path}: {exc}"
                    ) from exc
                gid = rec.get("global_id")
                if isinstance(gid, str) and gid:
                    self._completed[gid] = rec

    def has(self, global_id: str) -> bool:
        with self._lock:
            return global_id in self._completed

    def completed_ids(self) -> Set[str]:
        with self._lock:
            return set(self._completed.keys())

    def count(self) -> int:
        with self._lock:
            return len(self._completed)

    def load_all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._completed.values())

    def append(self, receipt: Dict[str, Any], *, allow_duplicate: bool = False) -> Dict[str, Any]:
        """Validate, sanitize, append (UTF-8 no BOM), flush & fsync a receipt atomically."""
        clean = sanitize_for_json(receipt)
        validate_receipt(clean)
        gid = clean["global_id"]
        line = json.dumps(clean, ensure_ascii=False, allow_nan=False) + "\n"
        encoded = line.encode("utf-8")

        with self._lock:
            if not allow_duplicate and gid in self._completed:
                raise ValueError(f"Duplicate receipt global_id={gid!r} in {self.path}")
            with self.path.open("ab") as f:
                f.write(encoded)
                f.flush()
                os.fsync(f.fileno())
            self._completed[gid] = clean
        return clean
