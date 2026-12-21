#!/usr/bin/env python3
"""Independent red-team verifier for MultiBioSignal modality inventory packs.

Strictly read-only on target author directories. Checks:
1. UTF-8 without BOM across all text files (.py, .jsonl, .tsv, .md, .json).
2. Exact 30-field schema, types, enums, URL syntax, ISO-8601 UTC timestamps,
   non-empty evidence_excerpt, duplicate dataset_id, and scientific honesty
   (no unverified L4_waveform_verified_sync, consistent is_multimodal/sync level).
3. Exact row-by-row parity between JSONL and TSV.
4. Markdown integrity (relative links exist, every JSONL dataset_id/primary_url
   is covered in the report).
5. Independently recomputed summary metrics (counts & numeric sums by access_tier,
   recording_type, raw_or_processed, is_multimodal, sync_evidence_level, etc.).
6. Optional live HTTP spot-check (--check-urls) saving excerpts into an output JSON.
7. --self-test with comprehensive positive and negative controls.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import html
import json
import math
import pathlib
import re
import shutil
import sys
import tempfile
import urllib.parse
from typing import Any

REQUIRED_FIELDS = [
    "dataset_id",
    "name",
    "repository",
    "version_or_snapshot",
    "primary_url",
    "paper_doi_or_url",
    "primary_modality",
    "modalities_present",
    "is_multimodal",
    "sync_evidence_level",
    "sync_evidence_notes",
    "recording_type",
    "raw_or_processed",
    "n_subjects",
    "n_recordings",
    "total_hours_declared",
    "duration_basis",
    "storage_gb_declared",
    "sampling_rate_hz",
    "channel_count",
    "file_formats",
    "access_tier",
    "license",
    "clinical_or_task_labels",
    "has_diagnostic_text",
    "population_species",
    "overlap_or_dedup_notes",
    "verification_status",
    "verified_utc",
    "evidence_excerpt",
]

SYNC_LEVELS = {
    "L0_single_modality",
    "L1_same_dataset_unlinked",
    "L2_same_subject_or_session_name",
    "L3_shared_container_or_hardware_clock",
    "L4_waveform_verified_sync",
}

RECORDING_TYPES = {
    "continuous",
    "epoched",
    "mixed",
    "short_snapshot",
    "unknown",
}

CANONICAL_RAW_PROCESSED = {
    "raw_declared",
    "preprocessed_declared",
    "mixed",
    "derivative_declared",
    "unknown",
}

ACCESS_TIERS = {
    "open_direct",
    "open_registration",
    "credentialed_dua",
    "restricted_application",
}

VERIFICATION_STATUSES = {
    "api_tree_verified",
    "primary_page_verified",
    "paper_only_needs_portal_check",
}

NULL_STRINGS = {"", "null", "none", "n/a", "na", "not_reported"}

PLACEHOLDER_PATTERNS = [
    r"\bTODO\b",
    r"\bTBD\b",
    r"\bPLACEHOLDER\b",
    r"lorem ipsum",
    r"example\.com",
]

DISTINCT_BIOSIGNAL_TOKENS = {
    "eeg",
    "ecg",
    "ekg",
    "ppg",
    "bvp",
    "emg",
    "ehg",
    "eog",
    "fnirs",
    "nirs",
    "meg",
    "ieeg",
    "ecog",
    "seeg",
    "resp",
    "respiration",
    "airflow",
    "spo2",
    "sao2",
    "abp",
    "bp",
    "eda",
    "gsr",
    "temp",
    "temperature",
    "acc",
    "imu",
    "motion",
    "pupil",
    "gaze",
    "audio",
    "speech",
    "video",
    "depth",
    "fmri",
    "mri",
    "bis",
    "capnography",
    "co2",
    "kinematics",
    "force",
    "cgm",
    "glucose",
}


def check_encoding_no_bom(path: pathlib.Path) -> list[str]:
    issues: list[str] = []
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append(f"UTF-8 BOM detected: {path}")
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
        issues.append(f"UTF-16/UTF-32 BOM detected: {path}")
    try:
        raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        issues.append(f"Invalid UTF-8 in {path}: {exc}")
    return issues


def is_valid_http_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    value = value.strip()
    if not value or any(ch.isspace() for ch in value):
        return False
    parsed = urllib.parse.urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc) and "." in parsed.netloc


def parse_utc_iso(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    s = value.strip()
    if not s:
        return False
    if s.endswith("Z"):
        s_norm = s[:-1] + "+00:00"
    else:
        s_norm = s
    try:
        parsed = dt.datetime.fromisoformat(s_norm)
    except ValueError:
        return False
    if parsed.tzinfo is None:
        return False
    return parsed.utcoffset() == dt.timedelta(0)


def is_real_number(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return math.isfinite(float(val))
    return False


def normalize_tsv_null(val: str | None) -> bool:
    if val is None:
        return True
    return val.strip().lower() in NULL_STRINGS


def parse_tsv_list(val: str | None) -> list[str] | None:
    if val is None:
        return None
    s = val.strip()
    if s == "" or s.lower() in {"null", "none"}:
        return []
    if s.startswith("["):
        try:
            loaded = json.loads(s)
            if isinstance(loaded, list):
                return [str(x) for x in loaded]
        except json.JSONDecodeError:
            pass
    if ";" in s:
        return [x.strip() for x in s.split(";") if x.strip()]
    if "|" in s:
        return [x.strip() for x in s.split("|") if x.strip()]
    if "," in s:
        return [x.strip() for x in s.split(",") if x.strip()]
    return [s]


def values_equal(field: str, jval: Any, tval: str | None) -> tuple[bool, str]:
    t_str = "" if tval is None else tval
    if jval is None:
        if t_str.strip() == "" or t_str.strip().lower() in {"null", "none"}:
            return True, ""
        return False, f"jsonl=None vs tsv={t_str!r}"
    if isinstance(jval, bool):
        low = t_str.strip().lower()
        if (jval is True and low == "true") or (jval is False and low == "false"):
            return True, ""
        return False, f"jsonl={jval!r} vs tsv={t_str!r}"
    if isinstance(jval, list):
        parsed = parse_tsv_list(t_str)
        jlist = [str(x) for x in jval]
        if parsed == jlist:
            return True, ""
        # Also allow identical elements when author used comma inside a single element via JSON
        if t_str.strip().startswith("["):
            return False, f"jsonl_list={jlist!r} vs tsv_json={t_str!r}"
        return False, f"jsonl_list={jlist!r} vs tsv_parsed={parsed!r} (raw={t_str!r})"
    if is_real_number(jval):
        if normalize_tsv_null(t_str):
            return False, f"jsonl_num={jval!r} vs tsv_null={t_str!r}"
        try:
            tf = float(t_str.strip())
        except ValueError:
            return False, f"jsonl_num={jval!r} vs tsv_non_num={t_str!r}"
        if not math.isfinite(tf):
            return False, f"jsonl_num={jval!r} vs tsv_nonfinite={t_str!r}"
        if math.isclose(float(jval), tf, rel_tol=1e-6, abs_tol=1e-6):
            return True, ""
        return False, f"jsonl_num={jval!r} vs tsv_num={tf!r}"
    # string
    if str(jval).strip() == t_str.strip():
        return True, ""
    return False, f"jsonl={jval!r} vs tsv={t_str!r}"


def strip_code_fences(md_text: str) -> str:
    lines = md_text.splitlines()
    out: list[str] = []
    in_fence = False
    fence_marker = ""
    for line in lines:
        stripped = line.lstrip()
        m = re.match(r"^(`{3,}|~{3,})", stripped)
        if m:
            marker = m.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_marker = marker
                continue
            if marker == fence_marker:
                in_fence = False
                fence_marker = ""
                continue
        if not in_fence:
            out.append(line)
    return "\n".join(out)


def check_markdown(md_path: pathlib.Path, rows: list[dict[str, Any]]) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    text = md_path.read_text(encoding="utf-8")
    no_fences = strip_code_fences(text)

    # Check inline markdown links
    link_re = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
    local_links_checked = 0
    broken_links: list[str] = []
    external_links = 0
    for m in link_re.finditer(no_fences):
        target = m.group(1).strip()
        if target.startswith("#") or target.startswith("mailto:"):
            continue
        if target.startswith(("http://", "https://")):
            external_links += 1
            continue
        local_links_checked += 1
        if target.startswith("file:///"):
            local_path = pathlib.Path(urllib.parse.unquote(target[len("file:///"):]).split("#")[0])
        else:
            rel = urllib.parse.unquote(target.split("#")[0])
            if not rel:
                continue
            local_path = (md_path.parent / rel).resolve()
        if not local_path.exists():
            broken_links.append(target)
            errors.append(f"Broken local Markdown link in {md_path.name}: {target} -> {local_path}")

    # Check dataset coverage in report
    missing_ids: list[str] = []
    missing_urls: list[str] = []
    for row in rows:
        did = str(row.get("dataset_id", "")).strip()
        purl = str(row.get("primary_url", "")).strip()
        if did and did not in text:
            missing_ids.append(did)
        if purl and purl.rstrip("/") not in text:
            missing_urls.append(f"{did} ({purl})")
    if missing_ids:
        errors.append(
            f"Report {md_path.name} missing {len(missing_ids)} dataset_id(s): {missing_ids[:15]}"
        )
    if missing_urls:
        warnings.append(
            f"Report {md_path.name} missing exact primary_url for {len(missing_urls)} row(s): {missing_urls[:10]}"
        )

    info = {
        "md_file": str(md_path),
        "bytes": md_path.stat().st_size,
        "lines": len(text.splitlines()),
        "external_links": external_links,
        "local_links_checked": local_links_checked,
        "broken_links": broken_links,
        "missing_dataset_ids": missing_ids,
        "missing_primary_urls_count": len(missing_urls),
    }
    return errors, warnings, info


def compute_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def sum_numeric(subset: list[dict[str, Any]], key: str) -> dict[str, Any]:
        vals = [float(r[key]) for r in subset if is_real_number(r.get(key))]
        nulls = sum(1 for r in subset if r.get(key) is None or (isinstance(r.get(key), str) and r[key].strip().lower() in NULL_STRINGS))
        other = len(subset) - len(vals) - nulls
        return {
            "sum": round(sum(vals), 4),
            "numeric_rows": len(vals),
            "null_or_not_reported_rows": nulls,
            "other_text_rows": other,
        }

    by_access: dict[str, Any] = {}
    for tier in sorted({str(r.get("access_tier")) for r in rows}):
        sub = [r for r in rows if str(r.get("access_tier")) == tier]
        by_access[tier] = {
            "count": len(sub),
            "n_subjects": sum_numeric(sub, "n_subjects"),
            "n_recordings": sum_numeric(sub, "n_recordings"),
            "total_hours_declared": sum_numeric(sub, "total_hours_declared"),
            "storage_gb_declared": sum_numeric(sub, "storage_gb_declared"),
        }

    by_rec_type: dict[str, Any] = {}
    for rt in sorted({str(r.get("recording_type")) for r in rows}):
        sub = [r for r in rows if str(r.get("recording_type")) == rt]
        by_rec_type[rt] = {
            "count": len(sub),
            "total_hours_declared": sum_numeric(sub, "total_hours_declared"),
            "storage_gb_declared": sum_numeric(sub, "storage_gb_declared"),
        }

    return {
        "total_datasets": len(rows),
        "by_repository": dict(collections.Counter(str(r.get("repository")) for r in rows).most_common()),
        "by_primary_modality": dict(collections.Counter(str(r.get("primary_modality")) for r in rows).most_common()),
        "by_access_tier": by_access,
        "by_recording_type": by_rec_type,
        "by_raw_or_processed": dict(collections.Counter(str(r.get("raw_or_processed")) for r in rows).most_common()),
        "by_is_multimodal": dict(collections.Counter(str(r.get("is_multimodal")) for r in rows).most_common()),
        "by_sync_evidence_level": dict(collections.Counter(str(r.get("sync_evidence_level")) for r in rows).most_common()),
        "by_has_diagnostic_text": dict(collections.Counter(str(r.get("has_diagnostic_text")) for r in rows).most_common()),
        "by_verification_status": dict(collections.Counter(str(r.get("verification_status")) for r in rows).most_common()),
        "raw_sum_un_deduped": {
            "n_subjects": sum_numeric(rows, "n_subjects"),
            "n_recordings": sum_numeric(rows, "n_recordings"),
            "total_hours_declared": sum_numeric(rows, "total_hours_declared"),
            "storage_gb_declared": sum_numeric(rows, "storage_gb_declared"),
        },
        "datasets_with_overlap_notes": sum(
            1 for r in rows
            if r.get("overlap_or_dedup_notes")
            and str(r.get("overlap_or_dedup_notes")).strip().lower() not in (NULL_STRINGS | {"none", "no known overlap", "no"})
        ),
    }


def extract_title_and_snippet(raw_html: str) -> tuple[str, str]:
    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, flags=re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", title_m.group(1)).strip()) if title_m else ""
    body = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body))
    text = re.sub(r"\s+", " ", text).strip()
    return title[:180], text[:400]


def check_urls_live(rows: list[dict[str, Any]], max_count: int) -> list[dict[str, Any]]:
    import requests

    # Prioritize rows with largest declared hours/subjects/GB or non-zero values
    def priority(r: dict[str, Any]) -> tuple[float, float, float]:
        h = float(r["total_hours_declared"]) if is_real_number(r.get("total_hours_declared")) else -1.0
        s = float(r["n_subjects"]) if is_real_number(r.get("n_subjects")) else -1.0
        g = float(r["storage_gb_declared"]) if is_real_number(r.get("storage_gb_declared")) else -1.0
        return (h, s, g)

    selected = sorted(rows, key=priority, reverse=True)[:max_count] if max_count > 0 else list(rows)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    }
    results: list[dict[str, Any]] = []
    sess = requests.Session()
    for row in selected:
        url = str(row.get("primary_url", "")).strip()
        rec: dict[str, Any] = {
            "dataset_id": row.get("dataset_id"),
            "primary_url": url,
            "claimed_access_tier": row.get("access_tier"),
            "claimed_n_subjects": row.get("n_subjects"),
            "claimed_n_recordings": row.get("n_recordings"),
            "claimed_license": row.get("license"),
            "claimed_verification_status": row.get("verification_status"),
        }
        try:
            resp = sess.get(url, headers=headers, timeout=20, allow_redirects=True)
            rec["http_status"] = resp.status_code
            rec["final_url"] = resp.url
            rec["content_type"] = resp.headers.get("Content-Type", "")
            if "json" in rec["content_type"].lower():
                rec["title"] = ""
                rec["snippet"] = resp.text[:400]
            else:
                title, snippet = extract_title_and_snippet(resp.text[:250000])
                rec["title"] = title
                rec["snippet"] = snippet
        except Exception as exc:
            rec["http_status"] = None
            rec["error"] = f"{type(exc).__name__}: {exc}"
        results.append(rec)
    return results


def audit_pack(
    target_dir: pathlib.Path,
    jsonl_name: str,
    tsv_name: str,
    md_name: str,
    expected_modalities: set[str] | None = None,
    allow_l4: bool = False,
    check_urls_n: int = -1,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    if not target_dir.is_dir():
        return {"verdict": "FAIL", "errors": [f"Directory not found: {target_dir}"], "warnings": []}

    # 1. Check encoding & BOM across all text files in directory (top-level + non-cache)
    text_exts = {".py", ".jsonl", ".tsv", ".md", ".json", ".txt"}
    checked_files: list[str] = []
    for p in sorted(target_dir.iterdir()):
        if p.is_file() and p.suffix.lower() in text_exts:
            checked_files.append(p.name)
            errors.extend(check_encoding_no_bom(p))

    jsonl_path = target_dir / jsonl_name
    tsv_path = target_dir / tsv_name
    md_path = target_dir / md_name
    for req in (jsonl_path, tsv_path, md_path):
        if not req.is_file():
            errors.append(f"Required file missing: {req}")

    if not jsonl_path.is_file():
        return {"verdict": "FAIL", "errors": errors, "warnings": warnings, "checked_files": checked_files}

    # 2. Load JSONL
    rows: list[dict[str, Any]] = []
    for lineno, line in enumerate(jsonl_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            warnings.append(f"{jsonl_name}:{lineno} blank line")
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{jsonl_name}:{lineno} invalid JSON: {exc}")
            continue
        if not isinstance(obj, dict):
            errors.append(f"{jsonl_name}:{lineno} row is not a JSON object")
            continue
        rows.append(obj)

    if not rows:
        errors.append(f"{jsonl_name} contains 0 rows")

    # 3. Validate each row
    seen_ids: dict[str, int] = {}
    seen_urls: dict[str, list[str]] = collections.defaultdict(list)
    required_set = set(REQUIRED_FIELDS)

    for idx, row in enumerate(rows, start=1):
        did_raw = row.get("dataset_id")
        did = str(did_raw).strip() if isinstance(did_raw, str) else f"<row-{idx}>"

        keys = set(row.keys())
        missing = [k for k in REQUIRED_FIELDS if k not in keys]
        extra = sorted(keys - required_set)
        if missing:
            errors.append(f"[{did}] missing required fields: {missing}")
        if extra:
            warnings.append(f"[{did}] extra non-schema fields: {extra}")

        # dataset_id uniqueness & non-empty
        if not isinstance(did_raw, str) or not did_raw.strip():
            errors.append(f"[row-{idx}] empty or non-string dataset_id")
        else:
            key_low = did.lower()
            if key_low in seen_ids:
                errors.append(f"[{did}] duplicate dataset_id (also at row {seen_ids[key_low]})")
            else:
                seen_ids[key_low] = idx

        # Required non-empty strings
        for sf in ("name", "repository", "primary_url", "license", "population_species", "verified_utc", "evidence_excerpt"):
            val = row.get(sf)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"[{did}] field {sf!r} must be a non-empty string, got {val!r}")

        # URL checks
        purl = row.get("primary_url")
        if not is_valid_http_url(purl):
            errors.append(f"[{did}] invalid primary_url: {purl!r}")
        else:
            seen_urls[purl.strip().rstrip("/").lower()].append(did)

        paper = row.get("paper_doi_or_url")
        if paper is not None and isinstance(paper, str) and paper.strip().lower() not in NULL_STRINGS:
            ps = paper.strip()
            if not (is_valid_http_url(ps) or re.match(r"^10\.\d{4,9}/\S+$", ps) or ps.lower().startswith("doi:") or "arxiv" in ps.lower()):
                warnings.append(f"[{did}] unusual paper_doi_or_url format: {ps!r}")

        # primary_modality
        pm = row.get("primary_modality")
        if not isinstance(pm, str) or not pm.strip():
            errors.append(f"[{did}] primary_modality empty/non-string: {pm!r}")
        elif expected_modalities and pm not in expected_modalities:
            errors.append(f"[{did}] primary_modality {pm!r} not in expected {sorted(expected_modalities)}")

        # list fields
        for lf in ("modalities_present", "file_formats", "clinical_or_task_labels"):
            lv = row.get(lf)
            if not isinstance(lv, list):
                errors.append(f"[{did}] field {lf!r} must be a list, got {type(lv).__name__}")
            else:
                if any((not isinstance(x, str) or not x.strip()) for x in lv):
                    errors.append(f"[{did}] field {lf!r} contains non-string or empty item: {lv!r}")
        if isinstance(row.get("modalities_present"), list) and len(row["modalities_present"]) == 0:
            errors.append(f"[{did}] modalities_present is empty")

        # bool fields
        for bf in ("is_multimodal", "has_diagnostic_text"):
            bv = row.get(bf)
            if not isinstance(bv, bool):
                errors.append(f"[{did}] field {bf!r} must be strict bool, got {bv!r} ({type(bv).__name__})")

        # enums
        sel = row.get("sync_evidence_level")
        if sel not in SYNC_LEVELS:
            errors.append(f"[{did}] invalid sync_evidence_level: {sel!r}")
        elif sel == "L4_waveform_verified_sync" and not allow_l4:
            errors.append(f"[{did}] FORBIDDEN L4_waveform_verified_sync without waveform inspection!")

        rt = row.get("recording_type")
        if rt not in RECORDING_TYPES:
            errors.append(f"[{did}] invalid recording_type: {rt!r}")

        rp = row.get("raw_or_processed")
        if not isinstance(rp, str) or not rp.strip():
            errors.append(f"[{did}] invalid raw_or_processed: {rp!r}")
        elif rp not in CANONICAL_RAW_PROCESSED:
            warnings.append(f"[{did}] non-canonical raw_or_processed={rp!r} (verify intentionally tagged, e.g. phantom_synthetic)")

        at = row.get("access_tier")
        if at not in ACCESS_TIERS:
            errors.append(f"[{did}] invalid access_tier: {at!r}")

        vs = row.get("verification_status")
        if vs not in VERIFICATION_STATUSES:
            errors.append(f"[{did}] invalid verification_status: {vs!r}")

        # is_multimodal <-> sync_evidence_level <-> modalities_present consistency
        mods = row.get("modalities_present") if isinstance(row.get("modalities_present"), list) else []
        is_mm = row.get("is_multimodal")
        if isinstance(is_mm, bool) and sel in SYNC_LEVELS:
            if is_mm and sel == "L0_single_modality":
                errors.append(f"[{did}] is_multimodal=True contradicts sync_evidence_level=L0_single_modality")
            if (not is_mm) and sel != "L0_single_modality":
                errors.append(f"[{did}] is_multimodal=False contradicts sync_evidence_level={sel}")
            if is_mm and len(mods) < 2:
                errors.append(f"[{did}] is_multimodal=True but len(modalities_present)={len(mods)}: {mods}")
            if (not is_mm) and len(mods) > 1:
                distinct_bio = {
                    tok for m in mods for tok in re.findall(r"[a-z0-9]+", m.lower()) if tok in DISTINCT_BIOSIGNAL_TOKENS
                }
                if len(distinct_bio) > 1:
                    warnings.append(
                        f"[{did}] is_multimodal=False yet multiple signal tokens in modalities_present={mods}"
                    )

        # Numeric checks
        for nf in ("n_subjects", "n_recordings", "total_hours_declared", "storage_gb_declared"):
            nv = row.get(nf)
            if isinstance(nv, bool):
                errors.append(f"[{did}] numeric field {nf!r} is bool: {nv!r}")
            elif isinstance(nv, (int, float)):
                if not math.isfinite(float(nv)) or float(nv) < 0:
                    errors.append(f"[{did}] numeric field {nf!r} invalid/negative: {nv!r}")
            elif nv is None:
                pass
            elif isinstance(nv, str) and nv.strip().lower() in NULL_STRINGS:
                pass
            else:
                warnings.append(f"[{did}] numeric field {nf!r} holds non-numeric text: {nv!r}")

        # verified_utc
        if not parse_utc_iso(row.get("verified_utc")):
            errors.append(f"[{did}] invalid UTC ISO-8601 verified_utc: {row.get('verified_utc')!r}")

        # evidence_excerpt quality
        exc = row.get("evidence_excerpt")
        if isinstance(exc, str) and exc.strip():
            if len(exc.strip()) < 15:
                warnings.append(f"[{did}] short evidence_excerpt (<15 chars): {exc!r}")
            for pat in PLACEHOLDER_PATTERNS:
                if re.search(pat, exc, flags=re.IGNORECASE):
                    errors.append(f"[{did}] placeholder pattern {pat!r} in evidence_excerpt: {exc!r}")
            # Also check other fields for TODO/TBD
            for fcheck in ("name", "version_or_snapshot", "license", "sync_evidence_notes"):
                fv = row.get(fcheck)
                if isinstance(fv, str) and re.search(r"\b(TODO|TBD|PLACEHOLDER)\b", fv, flags=re.IGNORECASE):
                    errors.append(f"[{did}] placeholder in {fcheck}: {fv!r}")

    for url_norm, ids in seen_urls.items():
        if len(ids) > 1:
            warnings.append(f"Duplicate primary_url across dataset_ids {ids}: {url_norm}")

    # 4. TSV parity check
    tsv_parity_ok = False
    if tsv_path.is_file():
        with tsv_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh, delimiter="\t")
            fieldnames = list(reader.fieldnames or [])
            if fieldnames != REQUIRED_FIELDS:
                missing_h = [f for f in REQUIRED_FIELDS if f not in fieldnames]
                extra_h = [f for f in fieldnames if f not in REQUIRED_FIELDS]
                if missing_h or extra_h:
                    errors.append(f"{tsv_name} header mismatch: missing={missing_h}, extra={extra_h}")
                else:
                    warnings.append(f"{tsv_name} header column order differs from canonical REQUIRED_FIELDS")
            tsv_rows = list(reader)
        if len(tsv_rows) != len(rows):
            errors.append(f"Row count mismatch: {jsonl_name}={len(rows)} vs {tsv_name}={len(tsv_rows)}")
        else:
            mismatches = 0
            for idx, (jr, tr) in enumerate(zip(rows, tsv_rows), start=1):
                if None in tr:
                    errors.append(f"{tsv_name} row {idx} has extra unkeyed columns: {tr[None]!r}")
                    mismatches += 1
                did = str(jr.get("dataset_id", f"<row-{idx}>"))
                for field in REQUIRED_FIELDS:
                    if field in jr and field in tr:
                        ok, detail = values_equal(field, jr[field], tr[field])
                        if not ok:
                            mismatches += 1
                            if mismatches <= 40:
                                errors.append(f"JSONL!=TSV row {idx} [{did}] field={field}: {detail}")
            if mismatches > 40:
                errors.append(f"... and {mismatches - 40} more JSONL!=TSV mismatches")
            tsv_parity_ok = mismatches == 0

    # 5. Markdown check
    md_info: dict[str, Any] = {}
    if md_path.is_file():
        md_errs, md_warns, md_info = check_markdown(md_path, rows)
        errors.extend(md_errs)
        warnings.extend(md_warns)

    # 6. Summary recomputation
    summary = compute_summary(rows)

    # 7. Optional live URL check
    url_checks: list[dict[str, Any]] = []
    if check_urls_n >= 0 and rows:
        url_checks = check_urls_live(rows, check_urls_n)
        for uc in url_checks:
            st = uc.get("http_status")
            if st is None or st >= 400:
                warnings.append(
                    f"URL check non-2xx/3xx for [{uc['dataset_id']}] {uc['primary_url']}: status={st} err={uc.get('error', '')}"
                )

    verdict = "PASS" if not errors else "FAIL"
    return {
        "verdict": verdict,
        "target_dir": str(target_dir),
        "checked_files": checked_files,
        "jsonl_rows": len(rows),
        "tsv_parity_ok": tsv_parity_ok,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "markdown": md_info,
        "summary": summary,
        "url_checks": url_checks,
    }


def make_valid_row(idx: int, modality: str = "ECG") -> dict[str, Any]:
    return {
        "dataset_id": f"test-ds-{idx}",
        "name": f"Test Dataset {idx}",
        "repository": "PhysioNet",
        "version_or_snapshot": "1.0.0",
        "primary_url": f"https://physionet.org/content/test-ds-{idx}/1.0.0/",
        "paper_doi_or_url": "10.1000/test.doi",
        "primary_modality": modality,
        "modalities_present": [modality] if idx == 1 else [modality, "PPG"],
        "is_multimodal": False if idx == 1 else True,
        "sync_evidence_level": "L0_single_modality" if idx == 1 else "L3_shared_container_or_hardware_clock",
        "sync_evidence_notes": "Single modality" if idx == 1 else "Shared WFDB container",
        "recording_type": "continuous",
        "raw_or_processed": "raw_declared",
        "n_subjects": 100 * idx,
        "n_recordings": 200 * idx,
        "total_hours_declared": 50.5 * idx,
        "duration_basis": "declared on official landing page",
        "storage_gb_declared": 1.25 * idx,
        "sampling_rate_hz": "250",
        "channel_count": "12",
        "file_formats": ["wfdb", "dat", "hea"],
        "access_tier": "open_direct",
        "license": "ODC-By 1.0",
        "clinical_or_task_labels": ["arrhythmia"],
        "has_diagnostic_text": False,
        "population_species": "human",
        "overlap_or_dedup_notes": "none",
        "verification_status": "primary_page_verified",
        "verified_utc": "2026-12-22T03:00:00Z",
        "evidence_excerpt": f"Official landing page states {100*idx} subjects and {200*idx} recordings.",
    }


def write_pack(d: pathlib.Path, rows: list[dict[str, Any]], tsv_rows: list[dict[str, Any]] | None = None,
               md_text: str | None = None, bom_file: str | None = None) -> None:
    d.mkdir(parents=True, exist_ok=True)
    jsonl_content = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    jp = d / "ds.jsonl"
    jp.write_bytes((b"\xef\xbb\xbf" if bom_file == "jsonl" else b"") + jsonl_content.encode("utf-8"))

    t_rows = rows if tsv_rows is None else tsv_rows
    tp = d / "ds.tsv"
    buf_lines: list[str] = []
    import io
    sio = io.StringIO()
    writer = csv.DictWriter(sio, fieldnames=REQUIRED_FIELDS, delimiter="\t", lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for r in t_rows:
        out_r = {}
        for k in REQUIRED_FIELDS:
            v = r.get(k)
            if v is None:
                out_r[k] = ""
            elif isinstance(v, bool):
                out_r[k] = "true" if v else "false"
            elif isinstance(v, list):
                out_r[k] = json.dumps(v, ensure_ascii=False)
            else:
                out_r[k] = str(v)
        writer.writerow(out_r)
    tp.write_bytes((b"\xef\xbb\xbf" if bom_file == "tsv" else b"") + sio.getvalue().encode("utf-8"))

    if md_text is None:
        md_lines = ["# Report", ""]
        for r in rows:
            md_lines.append(f"- [{r.get('dataset_id')}]({r.get('primary_url')})")
        md_text = "\n".join(md_lines) + "\n"
    mp = d / "report.md"
    mp.write_bytes((b"\xef\xbb\xbf" if bom_file == "md" else b"") + md_text.encode("utf-8"))


def run_self_test() -> int:
    tmp_root = pathlib.Path(tempfile.mkdtemp(prefix="vmp_selftest_"))
    cases: list[tuple[str, bool, dict[str, Any]]] = []
    try:
        def test_case(name: str, expect_pass: bool, fn) -> None:
            case_dir = tmp_root / name
            fn(case_dir)
            res = audit_pack(case_dir, "ds.jsonl", "ds.tsv", "report.md", expected_modalities={"ECG"})
            ok = (res["verdict"] == "PASS") == expect_pass
            print(f"[{'OK' if ok else 'FAIL'}] {name}: verdict={res['verdict']} (expected {'PASS' if expect_pass else 'FAIL'}) errors={res['error_count']}")
            if not ok:
                print("   errors:", res["errors"])
            cases.append((name, ok, res))

        test_case("valid_pack", True, lambda d: write_pack(d, [make_valid_row(1), make_valid_row(2)]))

        def missing_field(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            del r["evidence_excerpt"]
            write_pack(d, [r])
        test_case("neg_missing_field", False, missing_field)

        test_case("neg_bom_jsonl", False, lambda d: write_pack(d, [make_valid_row(1)], bom_file="jsonl"))
        test_case("neg_bom_md", False, lambda d: write_pack(d, [make_valid_row(1)], bom_file="md"))

        def l4_forbidden(d: pathlib.Path) -> None:
            r = make_valid_row(2)
            r["sync_evidence_level"] = "L4_waveform_verified_sync"
            write_pack(d, [r])
        test_case("neg_l4_forbidden", False, l4_forbidden)

        def tsv_mismatch(d: pathlib.Path) -> None:
            r1 = make_valid_row(1)
            r2 = make_valid_row(1)
            r2["n_subjects"] = 999
            write_pack(d, [r1], tsv_rows=[r2])
        test_case("neg_tsv_mismatch", False, tsv_mismatch)

        def dup_id(d: pathlib.Path) -> None:
            r1 = make_valid_row(1)
            r2 = make_valid_row(1)
            write_pack(d, [r1, r2])
        test_case("neg_duplicate_id", False, dup_id)

        def empty_excerpt(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            r["evidence_excerpt"] = "   "
            write_pack(d, [r])
        test_case("neg_empty_excerpt", False, empty_excerpt)

        def bad_enum(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            r["access_tier"] = "super_free"
            write_pack(d, [r])
        test_case("neg_bad_access_tier", False, bad_enum)

        def bad_url(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            r["primary_url"] = "not-a-url"
            write_pack(d, [r])
        test_case("neg_bad_url", False, bad_url)

        def bad_multimodal(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            r["is_multimodal"] = True
            write_pack(d, [r])
        test_case("neg_multimodal_contradiction", False, bad_multimodal)

        def broken_md_link(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            write_pack(d, [r], md_text=f"# Report\n- [{r['dataset_id']}]({r['primary_url']})\n- [missing](./does_not_exist.md)\n")
        test_case("neg_broken_md_link", False, broken_md_link)

        def missing_from_md(d: pathlib.Path) -> None:
            write_pack(d, [make_valid_row(1), make_valid_row(2)], md_text="# Report\nOnly test-ds-1 here.\n")
        test_case("neg_missing_from_md", False, missing_from_md)

        def string_bool(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            r["has_diagnostic_text"] = "false"
            write_pack(d, [r])
        test_case("neg_string_bool", False, string_bool)

        def bad_utc(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            r["verified_utc"] = "2026-12-22"
            write_pack(d, [r])
        test_case("neg_bad_utc", False, bad_utc)

        def placeholder_excerpt(d: pathlib.Path) -> None:
            r = make_valid_row(1)
            r["evidence_excerpt"] = "TODO verify later from official page"
            write_pack(d, [r])
        test_case("neg_placeholder_excerpt", False, placeholder_excerpt)

    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    failed = [c for c in cases if not c[1]]
    print(f"Self-test complete: {len(cases) - len(failed)}/{len(cases)} passed")
    return 0 if not failed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent verifier for MultiBioSignal inventory packs.")
    parser.add_argument("--self-test", action="store_true", help="Run positive + negative self-tests")
    parser.add_argument("--dir", type=pathlib.Path, help="Target track directory (read-only)")
    parser.add_argument("--jsonl", default="", help="JSONL filename inside --dir")
    parser.add_argument("--tsv", default="", help="TSV filename inside --dir")
    parser.add_argument("--md", default="", help="Markdown report filename inside --dir")
    parser.add_argument("--expected-modalities", default="", help="Comma-separated allowed primary_modality values")
    parser.add_argument("--check-urls", type=int, default=-1, help="Live-check top N URLs (0 = ALL, -1 = skip)")
    parser.add_argument("--out-json", type=pathlib.Path, help="Write full audit JSON report to path (inside _audit/)")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    if not args.dir or not args.jsonl or not args.tsv or not args.md:
        parser.error("Provide --dir, --jsonl, --tsv, --md (or --self-test)")

    exp_mods = {x.strip() for x in args.expected_modalities.split(",") if x.strip()} or None
    res = audit_pack(
        target_dir=args.dir,
        jsonl_name=args.jsonl,
        tsv_name=args.tsv,
        md_name=args.md,
        expected_modalities=exp_mods,
        check_urls_n=args.check_urls,
    )
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"VERDICT: {res['verdict']} | rows={res.get('jsonl_rows', 0)} | tsv_parity={res.get('tsv_parity_ok')} | errors={res.get('error_count', 0)} | warnings={res.get('warning_count', 0)}")
    if res.get("errors"):
        print("\n=== ERRORS ===")
        for e in res["errors"]:
            print("  ERROR:", e)
    if res.get("warnings"):
        print("\n=== WARNINGS ===")
        for w in res["warnings"][:50]:
            print("  WARN:", w)
        if len(res["warnings"]) > 50:
            print(f"  ... ({len(res['warnings']) - 50} more warnings in out-json)")
    if res.get("summary"):
        print("\n=== RECOMPUTED SUMMARY ===")
        print(json.dumps(res["summary"], ensure_ascii=False, indent=2))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
