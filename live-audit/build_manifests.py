#!/usr/bin/env python3
r"""Deterministic zero-download manifest generator for MultiBioSignal Round 3 live audit.

Reads verified v2.0 catalogs (strictly read-only) and produces:
  - manifests/track1_physionet.jsonl
  - manifests/track2_external.jsonl
  - manifests/track3_openneuro.jsonl
  - manifests/track4_companions.jsonl
  - manifests/non_open_direct_90.jsonl
  - manifests/manifest_summary.json

Never performs network I/O and never touches <LOCAL_TEMP_DIR>/.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_INVENTORY_DIR = SCRIPT_DIR.parent
MANIFESTS_DIR = SCRIPT_DIR / "manifests"

MASTER_JSONL = DATA_INVENTORY_DIR / "master-synthesis" / "master_datasets.jsonl"
OPENNEURO_TREES_DIR = DATA_INVENTORY_DIR / "openneuro-companion-files" / "_cache" / "full_trees"
OPENNEURO_EVIDENCE_JSON = DATA_INVENTORY_DIR / "openneuro-eeg" / "完整调研证据.json"
OPENNEURO_TSV_GZ = DATA_INVENTORY_DIR / "openneuro-eeg" / "OpenNeuro_EEG_逐记录证据.tsv.gz"
SIGNAL_TEXT_JSONL = DATA_INVENTORY_DIR / "signal-text-qa" / "signal_text_datasets.jsonl"
COMPANION_EHR_JSONL = DATA_INVENTORY_DIR / "companion-clinical-ehr" / "companion_ehr_datasets.jsonl"

TRACK1_PATH = MANIFESTS_DIR / "track1_physionet.jsonl"
TRACK2_PATH = MANIFESTS_DIR / "track2_external.jsonl"
TRACK3_PATH = MANIFESTS_DIR / "track3_openneuro.jsonl"
TRACK4_PATH = MANIFESTS_DIR / "track4_companions.jsonl"
NON_OPEN_PATH = MANIFESTS_DIR / "non_open_direct_90.jsonl"
SUMMARY_PATH = MANIFESTS_DIR / "manifest_summary.json"

PREFERRED_MAX_RECORDING_BYTES = 120 * 1024 * 1024  # 120 MiB preferred single-recording ceiling
DATASET_TWO_REC_BUDGET_BYTES = 350 * 1024 * 1024   # Align with Track 3 per-dataset 350 MiB budget cap
GIANT_SINGLE_REC_BYTES = 1500 * 1024 * 1024        # 1500 MiB threshold flagging giant single recordings
COMPANION_MAX_BYTES = 5 * 1024 * 1024              # 5 MiB ceiling for non-signal companions

BRAIN_MODALITIES = {"EEG", "IEEG", "MEG", "SEEG", "ECOG"}
HEART_MODALITIES = {"ECG", "PPG", "ABP", "BP", "PCG"}

TOP_PHYSIONET_SLUGS = {
    "ptb-xl",
    "mimic-iv-ecg",
    "mimic3wdb",
    "mimic3wdb-matched",
    "mimic4wdb",
    "icentia11k-continuous-ecg",
    "ecg-arrhythmia",
    "challenge-2018",
    "sleep-edfx",
    "capslpdb",
    "hmc-sleep-staging",
    "ucddb",
    "slpdb",
    "vitaldb",
    "chbmit",
    "mitdb",
    "bidmc",
    "butppg",
    "ephnogram",
    "eegmmidb",
    "ptbdb",
    "siena-scalp-eeg",
    "grabmyo",
    "hyser",
}

# Verified Meta Reality Labs S3 object URLs (S3 bucket denies list-type=2 with 403, so direct URLs are essential)
META_S3_DIRECT_URLS: dict[str, dict[str, Any]] = {
    "emg:meta_emg2pose": {
        "record_id": "emg2pose",
        "direct_asset_urls": [
            "https://fb-ctrl-oss.s3.amazonaws.com/emg2pose/emg2pose_dataset_mini.tar",
            "https://fb-ctrl-oss.s3.amazonaws.com/emg2pose/emg2pose_dataset.tar",
        ],
    },
    "emg:meta_emg2qwerty": {
        "record_id": "emg2qwerty",
        "direct_asset_urls": [
            "https://fb-ctrl-oss.s3.amazonaws.com/emg2qwerty/emg2qwerty-data-2021-08.tar.gz",
        ],
    },
    "emg:meta_generic_neuromotor_interface": {
        "record_id": "neuromotor-data",
        "direct_asset_urls": [
            "https://fb-ctrl-oss.s3.amazonaws.com/neuromotor-data/data/discrete_gestures/discrete_gestures_corpus.csv",
            "https://fb-ctrl-oss.s3.amazonaws.com/neuromotor-data/data/wrist/wrist_corpus.csv",
            "https://fb-ctrl-oss.s3.amazonaws.com/neuromotor-data/data/handwriting/handwriting_corpus.csv",
            "https://fb-ctrl-oss.s3.amazonaws.com/neuromotor-data/data/discrete_gestures/full_data.tar",
            "https://fb-ctrl-oss.s3.amazonaws.com/neuromotor-data/data/wrist/full_data.tar",
            "https://fb-ctrl-oss.s3.amazonaws.com/neuromotor-data/data/handwriting/full_data.tar",
        ],
    },
}

# Ethically respected README-restriction OpenNeuro datasets (see Round 3 brief #94)
OPENNEURO_README_SKIP: dict[str, str] = {
    "ds005385": "README specifies 36-month grace period / DUA restriction; skip raw waveform download.",
    "ds008878": "README states dataset is not an authorized public release; skip raw waveform download.",
}

NINAPRO_DB10_DATAVERSE_DOIS = [
    "doi:10.7910/DVN/1Z3IOM",
    "doi:10.7910/DVN/78QFZH",
    "doi:10.7910/DVN/EJJ91H",
    "doi:10.7910/DVN/F9R33N",
]

CORE_MASTER_FIELDS = [
    "global_id",
    "dataset_id",
    "name",
    "source_track",
    "repository",
    "version_or_snapshot",
    "primary_url",
    "paper_doi_or_url",
    "primary_modality",
    "modalities_present",
    "is_multimodal",
    "sync_evidence_level",
    "recording_type",
    "raw_or_processed",
    "n_subjects",
    "n_recordings",
    "total_hours_declared",
    "storage_gb_declared",
    "sampling_rate_hz",
    "channel_count",
    "file_formats",
    "access_tier",
    "license",
    "has_diagnostic_text",
    "diagnostic_text_location",
    "noncommercial_or_conflict_flag",
    "companion_file_categories",
    "has_clinical_tabular_companion",
    "has_stimulus_or_transcript",
    "has_linked_imaging",
]


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def extract_core_master(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row.get(k) for k in CORE_MASTER_FIELDS}


def is_physionet_row(row: dict[str, Any]) -> bool:
    url = (row.get("primary_url") or "").lower()
    repo = (row.get("repository") or "").lower()
    return "physionet.org" in url or "physionet" in repo


def is_openneuro_row(row: dict[str, Any]) -> bool:
    url = (row.get("primary_url") or "").lower()
    repo = (row.get("repository") or "").lower()
    return "openneuro.org" in url or "openneuro" in repo


def build_track1_physionet(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        url = (row.get("primary_url") or "").strip()
        m = re.match(r"^https?://physionet\.org/(?:content|files)/([^/]+)/([^/]+)/?$", url)
        if not m:
            raise ValueError(f"Unparseable PhysioNet URL for {row['global_id']}: {url}")
        slug, version = m.group(1), m.group(2)
        files_base_url = f"https://physionet.org/files/{slug}/{version}/"

        mods = {str(x).upper() for x in (row.get("modalities_present") or [])}
        has_brain_heart = bool(mods & BRAIN_MODALITIES) and bool(mods & HEART_MODALITIES)
        is_l3 = row.get("sync_evidence_level") == "L3_shared_container_or_hardware_clock"
        has_diag = bool(row.get("has_diagnostic_text"))
        is_top = (
            slug in TOP_PHYSIONET_SLUGS
            or (row.get("n_subjects") or 0) >= 500
            or (row.get("total_hours_declared") or 0) >= 1000
        )

        reasons: list[str] = []
        if is_l3 and has_brain_heart:
            reasons.append("l3_brain_heart")
        elif is_l3:
            reasons.append("l3_multimodal")
        if has_diag:
            reasons.append("diagnostic_text")
        if is_top:
            reasons.append("top_corpus")

        priority = 1 if reasons else 2
        gb = row.get("storage_gb_declared")
        download_strategy = (
            "full_if_under_250mb"
            if (gb is not None and float(gb) <= 0.25)
            else "stratified_per_file"
        )

        rec = extract_core_master(row)
        rec.update(
            {
                "manifest_track": "track1_physionet",
                "portal_adapter": "physionet_files",
                "slug": slug,
                "version": version,
                "files_base_url": files_base_url,
                "records_url": files_base_url + "RECORDS",
                "sha256sums_url": files_base_url + "SHA256SUMS.txt",
                "priority": priority,
                "priority_reasons": reasons,
                "download_strategy": download_strategy,
            }
        )
        out.append(rec)

    out.sort(key=lambda r: (r["priority"], r["global_id"]))
    return out


def classify_external_portal(row: dict[str, Any]) -> dict[str, Any]:
    gid = row.get("global_id") or ""
    ds_id = row.get("dataset_id") or ""
    url = (row.get("primary_url") or "").strip()
    url_l = url.lower()
    repo_l = (row.get("repository") or "").lower()

    info: dict[str, Any] = {
        "portal_adapter": "generic_http",
        "portal_record_id": None,
        "portal_api_url": url,
        "direct_asset_urls": [],
    }

    # 1. Meta Reality Labs AWS S3
    if gid in META_S3_DIRECT_URLS:
        meta = META_S3_DIRECT_URLS[gid]
        info["portal_adapter"] = "meta_s3"
        info["portal_record_id"] = meta["record_id"]
        info["portal_api_url"] = meta["direct_asset_urls"][0]
        info["direct_asset_urls"] = list(meta["direct_asset_urls"])
        return info

    # 2. PhysioNet (for Track 4 reuse)
    m_pn = re.match(r"^https?://physionet\.org/(?:content|files)/([^/]+)/([^/]+)/?$", url)
    if m_pn:
        slug, ver = m_pn.group(1), m_pn.group(2)
        info["portal_adapter"] = "physionet_files"
        info["portal_record_id"] = f"{slug}/{ver}"
        info["slug"] = slug
        info["version"] = ver
        info["files_base_url"] = f"https://physionet.org/files/{slug}/{ver}/"
        info["portal_api_url"] = info["files_base_url"] + "SHA256SUMS.txt"
        return info

    # 3. OpenNeuro (for Track 4 reuse)
    m_on = re.search(r"openneuro\.org/datasets/(ds\d+)", url_l)
    if m_on:
        on_id = m_on.group(1)
        info["portal_adapter"] = "openneuro_s3"
        info["portal_record_id"] = on_id
        info["s3_base_url"] = f"https://s3.amazonaws.com/openneuro.org/{on_id}/"
        info["portal_api_url"] = f"https://s3.amazonaws.com/openneuro.org?list-type=2&prefix={on_id}/"
        return info

    # 4. Zenodo
    m_zen = re.search(r"zenodo\.org/records?/(\d+)", url_l)
    if m_zen:
        rid = m_zen.group(1)
        info["portal_adapter"] = "zenodo_api"
        info["portal_record_id"] = rid
        info["portal_api_url"] = f"https://zenodo.org/api/records/{rid}"
        if gid.endswith(":dod-h"):
            info["asset_filter_hint"] = "dodh"
        elif gid.endswith(":dod-o"):
            info["asset_filter_hint"] = "dodo"
        return info

    # 5. Figshare (collection vs article vs DOI)
    m_fc = re.search(r"figshare\.com/collections/[^/]+/(\d+)", url_l)
    if m_fc:
        cid = m_fc.group(1)
        info["portal_adapter"] = "figshare_api"
        info["figshare_resource_type"] = "collection"
        info["portal_record_id"] = cid
        info["portal_api_url"] = f"https://api.figshare.com/v2/collections/{cid}/articles"
        return info
    m_fa = re.search(r"figshare\.com/articles/[^/]+/[^/]+/(\d+)", url_l)
    if not m_fa:
        m_fa = re.search(r"10\.6084/m9\.figshare\.(\d+)", url_l)
    if m_fa:
        aid = m_fa.group(1)
        info["portal_adapter"] = "figshare_api"
        info["figshare_resource_type"] = "article"
        info["portal_record_id"] = aid
        info["portal_api_url"] = f"https://api.figshare.com/v2/articles/{aid}"
        return info

    # 6. OSF
    m_osf = re.search(r"osf\.io/([a-z0-9]{5,})/?", url_l)
    if m_osf:
        nid = m_osf.group(1)
        info["portal_adapter"] = "osf_api"
        info["portal_record_id"] = nid
        info["portal_api_url"] = f"https://api.osf.io/v2/nodes/{nid}/files/osfstorage/"
        return info

    # 7. Hugging Face Datasets
    m_hf = re.match(r"^https?://huggingface\.co/datasets/([^/]+/[^/?#]+)", url)
    if m_hf:
        hf_repo = m_hf.group(1).rstrip("/")
        info["portal_adapter"] = "hf_dataset_api"
        info["portal_record_id"] = hf_repo
        info["portal_api_url"] = f"https://huggingface.co/api/datasets/{hf_repo}/tree/main"
        return info

    # 8. UCI ML Repository
    m_uci = re.search(r"archive\.ics\.uci\.edu/dataset/(\d+)(?:/([^/?#]+))?", url_l)
    if m_uci:
        uid = m_uci.group(1)
        uslug = m_uci.group(2) or ""
        info["portal_adapter"] = "uci_http"
        info["portal_record_id"] = uid
        info["portal_api_url"] = f"https://archive.ics.uci.edu/api/dataset?id={uid}"
        if uslug:
            info["uci_slug"] = uslug
        return info

    # 9. Mendeley Data
    m_men = re.search(r"data\.mendeley\.com/datasets/([a-z0-9]+)(?:/(\d+))?", url_l)
    if m_men:
        mslug = m_men.group(1)
        mver = m_men.group(2) or "1"
        info["portal_adapter"] = "mendeley_api"
        info["portal_record_id"] = mslug
        info["portal_record_version"] = mver
        info["portal_api_url"] = f"https://data.mendeley.com/public-api/datasets/{mslug}/files?version={mver}"
        return info

    # 10. GigaDB
    m_giga = re.search(r"gigadb\.org/dataset/(\d+)", url_l)
    if m_giga:
        gid_num = m_giga.group(1)
        info["portal_adapter"] = "gigadb_http"
        info["portal_record_id"] = gid_num
        info["portal_api_url"] = f"https://gigadb.org/dataset/{gid_num}"
        info["direct_asset_urls"] = [f"https://ftp.cngb.org/pub/gigadb/pub/10.5524/100001_101000/{gid_num}/"]
        return info

    # 11. BNCI Horizon 2020
    if "bnci-horizon-2020.eu" in url_l:
        m_bnci = re.search(r"bnci_(\d{4})_(\d{3})", ds_id)
        bnci_code = f"{m_bnci.group(2)}-{m_bnci.group(1)}" if m_bnci else ds_id
        info["portal_adapter"] = "bnci_http"
        info["portal_record_id"] = bnci_code
        info["portal_api_url"] = url
        return info

    # 12. Ninapro DB10 (Harvard Dataverse) vs Ninapro HTTP (DB1-DB3, DB6-DB8)
    if ds_id == "ninapro_db10_meganepro":
        info["portal_adapter"] = "ninapro_http"
        info["portal_sub_adapter"] = "dataverse_api"
        info["portal_record_id"] = "DB10"
        info["dataverse_dois"] = list(NINAPRO_DB10_DATAVERSE_DOIS)
        info["portal_api_url"] = (
            "https://dataverse.harvard.edu/api/datasets/:persistentId/"
            f"?persistentId={quote(NINAPRO_DB10_DATAVERSE_DOIS[0], safe=':')}"
        )
        return info

    if "ninapro.hevs.ch" in url_l:
        m_db = re.search(r"(DB\d+)\.html", url, re.IGNORECASE)
        info["portal_adapter"] = "ninapro_http"
        info["portal_record_id"] = m_db.group(1).upper() if m_db else "ninapro_portal"
        info["portal_api_url"] = url
        return info

    # 13. Borealis Dataverse (CapnoBase TBME)
    if "10.5683/sp2/" in url_l or "borealis" in repo_l:
        m_doi = re.search(r"(10\.5683/SP2/[A-Z0-9]+)", url, re.IGNORECASE)
        doi = f"doi:{m_doi.group(1).upper()}" if m_doi else url
        info["portal_adapter"] = "generic_http"
        info["portal_sub_adapter"] = "dataverse_api"
        info["portal_record_id"] = doi
        info["portal_api_url"] = (
            f"https://borealisdata.ca/api/datasets/:persistentId/?persistentId={quote(doi, safe=':')}"
        )
        return info

    # 14. Dryad (in Track 4)
    m_dry = re.search(r"datadryad\.org/dataset/(doi:10\.[^?#]+)", url_l)
    if m_dry:
        doi = m_dry.group(1).rstrip("/")
        info["portal_adapter"] = "generic_http"
        info["portal_sub_adapter"] = "dryad_api"
        info["portal_record_id"] = doi
        info["portal_api_url"] = f"https://datadryad.org/api/v2/datasets/{quote(doi, safe='')}"
        return info

    # 15. Kaggle
    m_kag = re.search(r"kaggle\.com/datasets/([^/]+/[^/?#]+)", url_l)
    if m_kag:
        info["portal_adapter"] = "kaggle_http"
        info["portal_record_id"] = m_kag.group(1)
        info["portal_api_url"] = url
        return info

    # 16. GitHub repo
    m_gh = re.match(
        r"^https?://github\.com/([^/]+)/([^/?#]+?)(?:\.git)?(?:/tree/([^/?#]+))?(?:/.*)?$",
        url,
    )
    if m_gh:
        owner, repo, ref = m_gh.group(1), m_gh.group(2), m_gh.group(3)
        info["portal_adapter"] = "github_repo"
        info["portal_record_id"] = f"{owner}/{repo}"
        if ref:
            info["github_ref"] = ref
            info["portal_api_url"] = f"https://api.github.com/repos/{owner}/{repo}/contents?ref={ref}"
        else:
            info["portal_api_url"] = f"https://api.github.com/repos/{owner}/{repo}/contents"
        # Attach Meta S3 hints when Track 4 companion entries link to Meta GitHub repos
        if ds_id in ("emg2pose_mocap_3d",):
            info["direct_asset_urls"] = list(META_S3_DIRECT_URLS["emg:meta_emg2pose"]["direct_asset_urls"])
        elif ds_id in ("emg-text:meta-emg2qwerty",):
            info["direct_asset_urls"] = list(META_S3_DIRECT_URLS["emg:meta_emg2qwerty"]["direct_asset_urls"])
        elif ds_id in ("emg-text:meta-gni",):
            info["direct_asset_urls"] = list(
                META_S3_DIRECT_URLS["emg:meta_generic_neuromotor_interface"]["direct_asset_urls"]
            )
        return info

    # 17. Generic HTTP fallback with clean parsed slug
    parsed = urlparse(url)
    slug = f"{parsed.netloc}{parsed.path}".rstrip("/")
    info["portal_adapter"] = "generic_http"
    info["portal_record_id"] = slug or ds_id
    info["portal_api_url"] = url
    return info


def build_track2_external(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        rec = extract_core_master(row)
        portal = classify_external_portal(row)
        gb = row.get("storage_gb_declared")
        download_strategy = (
            "full_if_under_250mb"
            if (gb is not None and float(gb) <= 0.25)
            else "stratified_or_stream"
        )
        rec.update(portal)
        rec["manifest_track"] = "track2_external"
        rec["download_strategy"] = download_strategy
        out.append(rec)

    out.sort(key=lambda r: (r["portal_adapter"], r["global_id"]))
    return out


def extract_bids_subject(rel_path: str) -> str:
    m = re.match(r"^(sub-[^/]+)/", rel_path)
    if m:
        return m.group(1)
    m2 = re.search(r"(sub-[A-Za-z0-9]+)", rel_path)
    if m2:
        return m2.group(1)
    return os.path.dirname(rel_path) or "root"


def parse_bids_entities(filename: str) -> dict[str, str]:
    stem = filename
    for ext in (".tsv.gz", ".json", ".tsv", ".edf", ".bdf", ".vhdr", ".set"):
        if stem.lower().endswith(ext):
            stem = stem[: -len(ext)]
            break
    parts = stem.split("_")
    entities: dict[str, str] = {}
    for p in parts[:-1]:
        if "-" in p:
            k, v = p.split("-", 1)
            entities[k] = v
    return entities


def find_physio_jsons(physio_path: str, path_map: dict[str, int], all_physio_jsons: list[str]) -> list[str]:
    """Resolve exact sibling and BIDS-inherited *_physio.json files existing in path_map."""
    found: list[str] = []
    if physio_path.lower().endswith(".tsv.gz"):
        exact = physio_path[:-7] + ".json"
    elif physio_path.lower().endswith(".tsv"):
        exact = physio_path[:-4] + ".json"
    else:
        exact = None

    # Compute ancestor directories from root down to physio_path's parent directory
    p_dir = os.path.dirname(physio_path)
    ancestors: set[str] = {""}
    cur = p_dir
    while cur:
        ancestors.add(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent

    p_entities = parse_bids_entities(os.path.basename(physio_path))
    inherited: list[tuple[int, str]] = []
    for jp in all_physio_jsons:
        if jp == exact:
            continue
        j_dir = os.path.dirname(jp)
        if j_dir not in ancestors:
            continue
        j_entities = parse_bids_entities(os.path.basename(jp))
        if all(p_entities.get(k) == v for k, v in j_entities.items()):
            depth = 0 if j_dir == "" else len(j_dir.split("/"))
            inherited.append((depth, jp))

    inherited.sort()
    for _, jp in inherited:
        if jp in path_map and jp not in found:
            found.append(jp)
    if exact and exact in path_map and exact not in found:
        found.append(exact)
    return found


def load_openneuro_tsv_by_ds(target_ds_ids: set[str]) -> dict[str, list[dict[str, str]]]:
    raw_tsv = gzip.decompress(OPENNEURO_TSV_GZ.read_bytes()).decode("utf-8")
    by_ds: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in csv.DictReader(raw_tsv.splitlines(), delimiter="\t"):
        ds_id = row["id"]
        if ds_id in target_ds_ids:
            by_ds[ds_id].append(row)
    return by_ds


def load_full_tree(ds_id: str) -> dict[str, Any]:
    tp = OPENNEURO_TREES_DIR / f"{ds_id}.json.gz"
    return json.loads(gzip.decompress(tp.read_bytes()))


def build_candidate_bundle(
    rec: dict[str, str],
    path_map: dict[str, int],
    path_lower: dict[str, str],
    all_physio_jsons: list[str],
) -> dict[str, Any]:
    rp = rec["recording_path"]
    assert rp in path_map, f"TSV recording_path not in full_tree: {rec['id']} {rp}"

    items: list[tuple[str, str]] = [(rp, "eeg_main")]
    seen: set[str] = {rp}

    def add(p: str, role: str) -> None:
        if p in path_map and p not in seen:
            seen.add(p)
            items.append((p, role))

    complete_format_companions = True
    rp_l = rp.lower()
    if rp_l.endswith(".vhdr"):
        base = rp[:-5]
        eeg_bin = path_lower.get((base + ".eeg").lower()) or path_lower.get((base + ".dat").lower())
        vmrk = path_lower.get((base + ".vmrk").lower())
        if eeg_bin:
            add(eeg_bin, "brainvision_data")
        else:
            complete_format_companions = False
        if vmrk:
            add(vmrk, "brainvision_marker")
        else:
            complete_format_companions = False
    elif rp_l.endswith(".set"):
        base = rp[:-4]
        fdt = path_lower.get((base + ".fdt").lower())
        if fdt:
            add(fdt, "eeglab_fdt")

    for jp in (rec.get("eeg_json_paths") or "").split(";"):
        jp = jp.strip()
        if jp:
            add(jp, "eeg_json")

    for cp in (rec.get("channels_tsv_path") or "").split(";"):
        cp = cp.strip()
        if cp:
            add(cp, "channels_tsv")

    physio_paths = [p.strip() for p in (rec.get("linked_physio_paths") or "").split(";") if p.strip()]
    for pp in physio_paths:
        add(pp, "linked_physio_data")
        for pj in find_physio_jsons(pp, path_map, all_physio_jsons):
            add(pj, "linked_physio_json")

    planned_files = [{"path": p, "role": role, "bytes": int(path_map[p])} for p, role in items]
    bundle_bytes = sum(x["bytes"] for x in planned_files)
    listed_bytes = int(rec["listed_bytes"]) if (rec.get("listed_bytes") or "").isdigit() else bundle_bytes
    has_linked_physio = len(physio_paths) > 0
    is_aux_present = rec.get("channel_state") == "aux-present"
    is_continuous = rec.get("shape") == "continuous"

    # Priority tier:
    # 0 = linked_physio_paths present (L4 paired BIDS physio verification)
    # 1 = channel_state == 'aux-present' (L4 same-file EOG/ECG/EMG/PPG verification)
    # 2 = other recordings
    if has_linked_physio:
        tier = 0
    elif is_aux_present:
        tier = 1
    else:
        tier = 2

    # Size bucket: 0 if <= 120 MiB, 1 if > 120 MiB
    over_120mb = 0 if bundle_bytes <= PREFERRED_MAX_RECORDING_BYTES else 1
    # Within <= 120 MiB, mildly avoid degenerate tiny files (< 16 KiB) if normal recordings exist
    tiny_penalty = 1 if bundle_bytes < 16384 else 0

    rank_key = (
        tier,
        0 if complete_format_companions else 1,
        over_120mb,
        0 if is_continuous else 1,
        tiny_penalty,
        bundle_bytes,
        rp,
    )

    return {
        "recording_path": rp,
        "subject": extract_bids_subject(rp),
        "tier": tier,
        "has_linked_physio": has_linked_physio,
        "channel_state": rec.get("channel_state"),
        "additional_types": rec.get("additional_types"),
        "shape": rec.get("shape"),
        "declared_seconds": rec.get("declared_seconds"),
        "sampling_hz": rec.get("sampling_hz"),
        "listed_bytes": listed_bytes,
        "bundle_bytes": bundle_bytes,
        "complete_format_companions": complete_format_companions,
        "rank_key": rank_key,
        "planned_files": planned_files,
    }


def select_non_signal_companions(
    path_map: dict[str, int],
    selected_main_paths: list[str],
    already_seen: set[str],
) -> list[dict[str, Any]]:
    """Bundle up to 2 non-signal companion files under 5 MiB:
    participants.tsv, matched/first *_events.tsv, or first phenotype/*.tsv.
    """
    companions: list[dict[str, Any]] = []
    seen = set(already_seen)

    def try_add(p: str, role: str) -> bool:
        if len(companions) >= 2:
            return False
        if p in path_map and p not in seen and 0 <= int(path_map[p]) <= COMPANION_MAX_BYTES:
            seen.add(p)
            companions.append({"path": p, "role": role, "bytes": int(path_map[p])})
            return True
        return False

    # 1. participants.tsv
    try_add("participants.tsv", "companion_participants")

    # 2. First *_events.tsv (prefer matching one of the selected main recordings!)
    if len(companions) < 2:
        matched_event = None
        for mp in selected_main_paths:
            cand = re.sub(r"_eeg\.[^./]+$", "_events.tsv", mp)
            if cand != mp and cand in path_map and int(path_map[cand]) <= COMPANION_MAX_BYTES:
                matched_event = cand
                break
        if matched_event:
            try_add(matched_event, "companion_events")
        else:
            ev_cands = sorted(
                p
                for p, sz in path_map.items()
                if p.endswith("_events.tsv")
                and not p.startswith("derivatives/")
                and 0 <= int(sz) <= COMPANION_MAX_BYTES
            )
            if ev_cands:
                try_add(ev_cands[0], "companion_events")

    # 3. First phenotype/*.tsv under 5 MiB (if we still have a slot)
    if len(companions) < 2:
        pheno_cands = sorted(
            p
            for p, sz in path_map.items()
            if p.startswith("phenotype/")
            and p.endswith(".tsv")
            and 0 <= int(sz) <= COMPANION_MAX_BYTES
        )
        if pheno_cands:
            try_add(pheno_cands[0], "companion_phenotype")

    return companions


def plan_openneuro_derivative_fallback(
    ds_id: str, path_map: dict[str, int], path_lower: dict[str, str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fallback for OpenNeuro datasets with 0 non-derivative TSV rows but real EEG files in tree (e.g. ds008896)."""
    eeg_files = sorted(
        p
        for p in path_map
        if p.lower().endswith((".edf", ".bdf", ".vhdr", ".set")) and not p.startswith("derivatives/")
    )
    if not eeg_files:
        eeg_files = sorted(p for p in path_map if p.lower().endswith((".edf", ".bdf", ".vhdr", ".set")))

    by_sub: dict[str, list[str]] = defaultdict(list)
    for p in eeg_files:
        by_sub[extract_bids_subject(p)].append(p)

    selected_recs: list[dict[str, Any]] = []
    for sub in sorted(by_sub.keys()):
        # Pick smallest <= 120 MiB else smallest
        cands = sorted(
            by_sub[sub],
            key=lambda p: (0 if int(path_map[p]) <= PREFERRED_MAX_RECORDING_BYTES else 1, int(path_map[p]), p),
        )
        rp = cands[0]
        items: list[tuple[str, str]] = [(rp, "eeg_main")]
        seen = {rp}

        def add(p: str, role: str) -> None:
            if p in path_map and p not in seen:
                seen.add(p)
                items.append((p, role))

        if rp.lower().endswith(".set"):
            fdt = path_lower.get((rp[:-4] + ".fdt").lower())
            if fdt:
                add(fdt, "eeglab_fdt")
        elif rp.lower().endswith(".vhdr"):
            eeg_bin = path_lower.get((rp[:-5] + ".eeg").lower())
            vmrk = path_lower.get((rp[:-5] + ".vmrk").lower())
            if eeg_bin:
                add(eeg_bin, "brainvision_data")
            if vmrk:
                add(vmrk, "brainvision_marker")

        stem = os.path.splitext(rp)[0]
        add(stem + ".json", "eeg_json")
        ch_cand = re.sub(r"_eeg$", "_channels.tsv", stem)
        if ch_cand != stem:
            add(ch_cand, "channels_tsv")

        pfiles = [{"path": p, "role": role, "bytes": int(path_map[p])} for p, role in items]
        selected_recs.append(
            {
                "recording_path": rp,
                "subject": sub,
                "tier": 2,
                "has_linked_physio": False,
                "channel_state": "derivative_fallback",
                "additional_types": "",
                "shape": "unknown_derivative",
                "declared_seconds": "",
                "sampling_hz": "",
                "listed_bytes": sum(x["bytes"] for x in pfiles),
                "bundle_bytes": sum(x["bytes"] for x in pfiles),
                "complete_format_companions": True,
                "planned_files": pfiles,
            }
        )
        if len(selected_recs) >= 2:
            break

    planned_files: list[dict[str, Any]] = []
    seen_all: set[str] = set()
    for sr in selected_recs:
        for pf in sr["planned_files"]:
            if pf["path"] not in seen_all:
                seen_all.add(pf["path"])
                planned_files.append(pf)
    return selected_recs, planned_files


def build_track3_openneuro(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    eeg_rows = [r for r in rows if r["source_track"] == "openneuro-eeg"]
    other_rows = [r for r in rows if r["source_track"] != "openneuro-eeg"]

    eeg_ds_ids = {r["dataset_id"] for r in eeg_rows}
    tsv_by_ds = load_openneuro_tsv_by_ds(eeg_ds_ids)

    # Parallel decompression of all 487 frozen full trees
    with ThreadPoolExecutor(max_workers=12) as ex:
        tree_list = list(ex.map(load_full_tree, [r["dataset_id"] for r in eeg_rows]))
    trees_by_ds = {t["id"]: t for t in tree_list}

    out: list[dict[str, Any]] = []

    # 3A: 487 OpenNeuro EEG datasets with frozen-tree pre-selected S3 paths
    for row in sorted(eeg_rows, key=lambda r: r["global_id"]):
        ds_id = row["dataset_id"]
        tree = trees_by_ds[ds_id]
        path_map: dict[str, int] = {entry[0]: int(entry[2]) for entry in tree["files"]}
        path_lower: dict[str, str] = {p.lower(): p for p in path_map}
        all_physio_jsons = sorted(
            p for p in path_map if p.lower().endswith("_physio.json") or p.lower() == "physio.json"
        )

        tsv_recs = tsv_by_ds.get(ds_id, [])
        selected_meta: list[dict[str, Any]] = []
        planned_files: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        empty_eeg_scope = False
        declared_derivative_only = False
        selection_source = "tsv_and_full_tree"
        distinct_subjects_available = 0
        selection_budget_capped = False

        if tsv_recs:
            bundles = [
                build_candidate_bundle(rec, path_map, path_lower, all_physio_jsons)
                for rec in tsv_recs
            ]
            # Best candidate per distinct subject
            best_by_sub: dict[str, dict[str, Any]] = {}
            for b in bundles:
                sub = b["subject"]
                if sub not in best_by_sub or b["rank_key"] < best_by_sub[sub]["rank_key"]:
                    best_by_sub[sub] = b

            distinct_subjects_available = len(best_by_sub)
            ranked_subs = sorted(best_by_sub.values(), key=lambda b: b["rank_key"])
            first = ranked_subs[0]
            chosen = [first]

            if distinct_subjects_available >= 2:
                # Search across ALL recordings from any other subject that fit combined <= 350 MiB,
                # so a subject with both a huge aux-present run and a smaller run can still contribute.
                other_sub_fitting = [
                    b
                    for b in bundles
                    if b["subject"] != first["subject"]
                    and first["bundle_bytes"] + b["bundle_bytes"] <= DATASET_TWO_REC_BUDGET_BYTES
                ]
                if other_sub_fitting:
                    other_sub_fitting.sort(key=lambda b: b["rank_key"])
                    chosen.append(other_sub_fitting[0])
                else:
                    selection_budget_capped = True

            for c in chosen:
                selected_meta.append(
                    {
                        "recording_path": c["recording_path"],
                        "subject": c["subject"],
                        "selection_tier": c["tier"],
                        "has_linked_physio": c["has_linked_physio"],
                        "channel_state": c["channel_state"],
                        "additional_types": c["additional_types"],
                        "shape": c["shape"],
                        "declared_seconds": c["declared_seconds"],
                        "sampling_hz": c["sampling_hz"],
                        "listed_bytes": c["listed_bytes"],
                        "bundle_bytes": c["bundle_bytes"],
                        "complete_format_companions": c["complete_format_companions"],
                    }
                )
                for pf in c["planned_files"]:
                    if pf["path"] not in seen_paths:
                        seen_paths.add(pf["path"])
                        planned_files.append(pf)
        else:
            # Zero rows in non-derivative TSV: inspect full tree for derivative EEG files (e.g. ds008896)
            fallback_recs, fallback_files = plan_openneuro_derivative_fallback(ds_id, path_map, path_lower)
            if fallback_recs:
                declared_derivative_only = True
                selection_source = "full_tree_derivative_fallback"
                distinct_subjects_available = len({c["subject"] for c in fallback_recs})
                for c in fallback_recs:
                    selected_meta.append(
                        {
                            "recording_path": c["recording_path"],
                            "subject": c["subject"],
                            "selection_tier": c["tier"],
                            "has_linked_physio": False,
                            "channel_state": c["channel_state"],
                            "additional_types": "",
                            "shape": c["shape"],
                            "declared_seconds": "",
                            "sampling_hz": "",
                            "listed_bytes": c["listed_bytes"],
                            "bundle_bytes": c["bundle_bytes"],
                            "complete_format_companions": True,
                        }
                    )
                for pf in fallback_files:
                    if pf["path"] not in seen_paths:
                        seen_paths.add(pf["path"])
                        planned_files.append(pf)
            else:
                empty_eeg_scope = True
                selection_source = "empty_eeg_scope"

        # Add up to 2 non-signal companion paths from full tree
        companions = select_non_signal_companions(
            path_map,
            [m["recording_path"] for m in selected_meta],
            seen_paths,
        )
        for comp in companions:
            if comp["path"] not in seen_paths:
                seen_paths.add(comp["path"])
                planned_files.append(comp)

        planned_total_bytes = sum(int(x["bytes"]) for x in planned_files)
        skip_reason = OPENNEURO_README_SKIP.get(ds_id)
        exceeds_350mb = planned_total_bytes > DATASET_TWO_REC_BUDGET_BYTES
        exceeds_1500mb = planned_total_bytes > GIANT_SINGLE_REC_BYTES
        if skip_reason is not None:
            rec_dl_mode = "skip_readme_conflict"
        elif empty_eeg_scope:
            rec_dl_mode = "metadata_only_empty_eeg"
        elif exceeds_1500mb:
            rec_dl_mode = "single_smallest_or_http_range"
        elif exceeds_350mb:
            rec_dl_mode = "single_smallest_recording"
        else:
            rec_dl_mode = "full_planned"

        rec = extract_core_master(row)
        rec.update(
            {
                "manifest_track": "track3_openneuro",
                "portal_adapter": "openneuro_s3",
                "openneuro_ds_id": ds_id,
                "frozen_tree_tag": tree.get("tag"),
                "s3_base_url": f"https://s3.amazonaws.com/openneuro.org/{ds_id}/",
                "needs_s3_list": False,
                "empty_eeg_scope": empty_eeg_scope,
                "declared_derivative_only": declared_derivative_only,
                "selection_source": selection_source,
                "distinct_subjects_available": distinct_subjects_available,
                "selection_budget_capped": selection_budget_capped,
                "exceeds_350mb_min_recording": exceeds_350mb,
                "exceeds_1500mb_min_recording": exceeds_1500mb,
                "recommended_download_mode": rec_dl_mode,
                "skip_waveform_download_recommended": skip_reason is not None,
                "skip_reason": skip_reason,
                "selected_recordings": selected_meta,
                "planned_main_count": len(selected_meta),
                "planned_files": planned_files,
                "planned_total_bytes": planned_total_bytes,
            }
        )
        out.append(rec)

    # 3B: 11 OpenNeuro iEEG/fNIRS/MEG datasets from other-biosignals
    for row in sorted(other_rows, key=lambda r: r["global_id"]):
        m = re.search(r"(ds\d+)", (row.get("primary_url") or "") + " " + (row.get("dataset_id") or ""))
        if not m:
            raise ValueError(f"Cannot extract OpenNeuro ds_id for {row['global_id']}")
        ds_id = m.group(1)
        rec = extract_core_master(row)
        rec.update(
            {
                "manifest_track": "track3_openneuro",
                "portal_adapter": "openneuro_s3",
                "openneuro_ds_id": ds_id,
                "frozen_tree_tag": None,
                "s3_base_url": f"https://s3.amazonaws.com/openneuro.org/{ds_id}/",
                "needs_s3_list": True,
                "empty_eeg_scope": False,
                "declared_derivative_only": False,
                "selection_source": "s3_live_list_required",
                "distinct_subjects_available": None,
                "selection_budget_capped": False,
                "exceeds_350mb_min_recording": False,
                "exceeds_1500mb_min_recording": False,
                "recommended_download_mode": "s3_list_then_stratified",
                "skip_waveform_download_recommended": False,
                "skip_reason": None,
                "selected_recordings": [],
                "planned_main_count": 0,
                "planned_files": [],
                "planned_total_bytes": 0,
            }
        )
        out.append(rec)

    out.sort(key=lambda r: (0 if not r["needs_s3_list"] else 1, r["openneuro_ds_id"], r["global_id"]))
    return out


def build_track4_companions(
    stqa_rows: list[dict[str, Any]], cehr_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    for row in sorted(stqa_rows, key=lambda r: r["dataset_id"]):
        if row.get("access_tier") != "open_direct":
            continue
        portal = classify_external_portal(row)
        rec = {
            "manifest_track": "track4_companions",
            "source_catalog": "signal-text-qa",
            "global_id": f"signal-text-qa:{row['dataset_id']}",
            "dataset_id": row["dataset_id"],
            "name": row.get("name"),
            "repository": row.get("repository"),
            "version_or_snapshot": row.get("version_or_snapshot"),
            "primary_url": row.get("primary_url"),
            "paper_doi_or_url": row.get("paper_doi_or_url"),
            "primary_modality": row.get("primary_modality"),
            "modalities_present": row.get("modalities_present"),
            "access_tier": row.get("access_tier"),
            "license": row.get("license"),
            "storage_gb_declared": row.get("storage_gb_declared"),
            "file_formats": row.get("file_formats"),
            "linked_signal_dataset_ids": row.get("linked_signal_dataset_ids"),
            "text_modality_type": row.get("text_modality_type"),
            "text_source_authenticity": row.get("text_source_authenticity"),
            "text_languages": row.get("text_languages"),
            "n_text_items": row.get("n_text_items"),
            "join_key_or_alignment": row.get("join_key_or_alignment"),
            "companion_files_list": None,
            "companion_file_types": None,
            "clinical_domains_covered": None,
        }
        rec.update(portal)
        out.append(rec)

    for row in sorted(cehr_rows, key=lambda r: r["dataset_id"]):
        if row.get("access_tier") != "open_direct":
            continue
        portal = classify_external_portal(row)
        rec = {
            "manifest_track": "track4_companions",
            "source_catalog": "companion-clinical-ehr",
            "global_id": f"companion-clinical-ehr:{row['dataset_id']}",
            "dataset_id": row["dataset_id"],
            "name": row.get("name"),
            "repository": row.get("repository"),
            "version_or_snapshot": row.get("version_or_snapshot"),
            "primary_url": row.get("primary_url"),
            "paper_doi_or_url": row.get("paper_doi_or_url"),
            "primary_modality": row.get("primary_modality"),
            "modalities_present": row.get("modalities_present"),
            "access_tier": row.get("access_tier"),
            "license": row.get("license"),
            "storage_gb_declared": row.get("storage_gb_declared"),
            "file_formats": row.get("file_formats"),
            "linked_signal_dataset_ids": row.get("linked_signal_dataset_ids"),
            "text_modality_type": None,
            "text_source_authenticity": None,
            "text_languages": None,
            "n_text_items": None,
            "join_key_or_alignment": row.get("join_key_mechanism"),
            "companion_files_list": row.get("companion_files_list"),
            "companion_file_types": row.get("companion_file_types"),
            "clinical_domains_covered": row.get("clinical_domains_covered"),
        }
        rec.update(portal)
        out.append(rec)

    out.sort(key=lambda r: (r["source_catalog"], r["portal_adapter"], r["global_id"]))
    return out


def build_non_open_direct(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda r: (r["access_tier"], r["global_id"])):
        rec = extract_core_master(row)
        rec["manifest_track"] = "non_open_direct_90"
        rec["audit_disposition"] = "EXCLUDED_REQUIRES_AUTH_OR_DUA"
        rec["evidence_excerpt"] = row.get("evidence_excerpt")
        out.append(rec)
    return out


def build_summary(
    master_rows: list[dict[str, Any]],
    t1: list[dict[str, Any]],
    t2: list[dict[str, Any]],
    t3: list[dict[str, Any]],
    t4: list[dict[str, Any]],
    non_od: list[dict[str, Any]],
) -> dict[str, Any]:
    t3_eeg = [r for r in t3 if not r["needs_s3_list"]]
    t3_other = [r for r in t3 if r["needs_s3_list"]]

    t3_total_bytes = sum(int(r["planned_total_bytes"]) for r in t3_eeg)
    t3_active_bytes = sum(
        int(r["planned_total_bytes"]) for r in t3_eeg if not r["skip_waveform_download_recommended"]
    )
    t3_largest = sorted(
        (
            {
                "openneuro_ds_id": r["openneuro_ds_id"],
                "planned_mb": round(r["planned_total_bytes"] / (1024 * 1024), 2),
                "planned_main_count": r["planned_main_count"],
                "planned_file_count": len(r["planned_files"]),
                "skip_recommended": r["skip_waveform_download_recommended"],
            }
            for r in t3_eeg
        ),
        key=lambda x: -x["planned_mb"],
    )[:15]

    t3_linked_physio_ds = [
        r["openneuro_ds_id"]
        for r in t3_eeg
        if any(f["role"] == "linked_physio_data" for f in r["planned_files"])
    ]
    t3_aux_present_ds = [
        r["openneuro_ds_id"]
        for r in t3_eeg
        if any(s["channel_state"] == "aux-present" for s in r["selected_recordings"])
    ]

    return {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_counts": {
            "master_total_rows": len(master_rows),
            "canonical_primary_total": len(t1) + len(t2) + len(t3) + len(non_od),
            "canonical_primary_open_direct": len(t1) + len(t2) + len(t3),
            "canonical_primary_non_open_direct": len(non_od),
        },
        "manifests": {
            "track1_physionet": {
                "path": "manifests/track1_physionet.jsonl",
                "count": len(t1),
                "priority_counts": dict(sorted(Counter(r["priority"] for r in t1).items())),
                "download_strategy_counts": dict(sorted(Counter(r["download_strategy"] for r in t1).items())),
            },
            "track2_external": {
                "path": "manifests/track2_external.jsonl",
                "count": len(t2),
                "portal_adapter_counts": dict(sorted(Counter(r["portal_adapter"] for r in t2).items())),
                "download_strategy_counts": dict(sorted(Counter(r["download_strategy"] for r in t2).items())),
            },
            "track3_openneuro": {
                "path": "manifests/track3_openneuro.jsonl",
                "count": len(t3),
                "eeg_preselected_count": len(t3_eeg),
                "non_eeg_s3_list_count": len(t3_other),
                "empty_eeg_scope_datasets": [r["openneuro_ds_id"] for r in t3_eeg if r["empty_eeg_scope"]],
                "derivative_fallback_datasets": [
                    r["openneuro_ds_id"] for r in t3_eeg if r["declared_derivative_only"]
                ],
                "readme_skip_recommended_datasets": [
                    r["openneuro_ds_id"] for r in t3_eeg if r["skip_waveform_download_recommended"]
                ],
                "linked_physio_preselected_count": len(t3_linked_physio_ds),
                "linked_physio_datasets": sorted(t3_linked_physio_ds),
                "aux_present_preselected_count": len(t3_aux_present_ds),
                "planned_main_count_distribution": dict(
                    sorted(Counter(r["planned_main_count"] for r in t3_eeg).items())
                ),
                "recommended_download_mode_counts": dict(
                    sorted(Counter(r["recommended_download_mode"] for r in t3).items())
                ),
                "datasets_exceeding_350mb_min_recording": sum(
                    1 for r in t3_eeg if r["exceeds_350mb_min_recording"]
                ),
                "datasets_exceeding_1500mb_min_recording": [
                    r["openneuro_ds_id"] for r in t3_eeg if r["exceeds_1500mb_min_recording"]
                ],
                "total_planned_files": sum(len(r["planned_files"]) for r in t3_eeg),
                "total_planned_bytes": t3_total_bytes,
                "total_planned_gb_binary": round(t3_total_bytes / (1024**3), 3),
                "total_planned_gb_decimal": round(t3_total_bytes / 1e9, 3),
                "active_download_bytes_excl_readme_skip": t3_active_bytes,
                "active_download_gb_binary_excl_readme_skip": round(t3_active_bytes / (1024**3), 3),
                "max_single_dataset_planned_mb": t3_largest[0]["planned_mb"] if t3_largest else 0.0,
                "top15_largest_planned_datasets": t3_largest,
            },
            "track4_companions": {
                "path": "manifests/track4_companions.jsonl",
                "count": len(t4),
                "source_catalog_counts": dict(sorted(Counter(r["source_catalog"] for r in t4).items())),
                "portal_adapter_counts": dict(sorted(Counter(r["portal_adapter"] for r in t4).items())),
            },
            "non_open_direct_90": {
                "path": "manifests/non_open_direct_90.jsonl",
                "count": len(non_od),
                "access_tier_counts": dict(sorted(Counter(r["access_tier"] for r in non_od).items())),
            },
        },
    }


def generate_all() -> dict[str, Any]:
    master_rows = load_jsonl(MASTER_JSONL)
    stqa_rows = load_jsonl(SIGNAL_TEXT_JSONL)
    cehr_rows = load_jsonl(COMPANION_EHR_JSONL)

    canonical = [r for r in master_rows if r.get("dedup_role") == "canonical_primary"]
    open_direct = [r for r in canonical if r.get("access_tier") == "open_direct"]
    non_open_direct = [r for r in canonical if r.get("access_tier") != "open_direct"]

    t1_src: list[dict[str, Any]] = []
    t2_src: list[dict[str, Any]] = []
    t3_src: list[dict[str, Any]] = []
    for r in open_direct:
        if is_openneuro_row(r):
            t3_src.append(r)
        elif is_physionet_row(r):
            t1_src.append(r)
        else:
            t2_src.append(r)

    t1 = build_track1_physionet(t1_src)
    t2 = build_track2_external(t2_src)
    t3 = build_track3_openneuro(t3_src)
    t4 = build_track4_companions(stqa_rows, cehr_rows)
    non_od = build_non_open_direct(non_open_direct)
    summary = build_summary(master_rows, t1, t2, t3, t4, non_od)

    write_jsonl(TRACK1_PATH, t1)
    write_jsonl(TRACK2_PATH, t2)
    write_jsonl(TRACK3_PATH, t3)
    write_jsonl(TRACK4_PATH, t4)
    write_jsonl(NON_OPEN_PATH, non_od)
    write_json(SUMMARY_PATH, summary)
    return summary


def run_self_test() -> int:
    errors: list[str] = []

    def check(cond: bool, msg: str) -> None:
        if not cond:
            errors.append(msg)

    # 1. Verify all output files exist and are valid UTF-8 without BOM
    for p in (TRACK1_PATH, TRACK2_PATH, TRACK3_PATH, TRACK4_PATH, NON_OPEN_PATH, SUMMARY_PATH):
        check(p.exists(), f"Missing output file: {p}")
        if p.exists():
            raw = p.read_bytes()
            check(not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM detected in {p}")

    if errors:
        for e in errors:
            print(f"[FAIL] {e}", file=sys.stderr)
        return 1

    master_rows = load_jsonl(MASTER_JSONL)
    stqa_rows = load_jsonl(SIGNAL_TEXT_JSONL)
    cehr_rows = load_jsonl(COMPANION_EHR_JSONL)

    expected_canonical = [r for r in master_rows if r.get("dedup_role") == "canonical_primary"]
    expected_od_ids = {r["global_id"] for r in expected_canonical if r.get("access_tier") == "open_direct"}
    expected_non_od_ids = {r["global_id"] for r in expected_canonical if r.get("access_tier") != "open_direct"}
    expected_stqa_od = {f"signal-text-qa:{r['dataset_id']}" for r in stqa_rows if r.get("access_tier") == "open_direct"}
    expected_cehr_od = {
        f"companion-clinical-ehr:{r['dataset_id']}" for r in cehr_rows if r.get("access_tier") == "open_direct"
    }

    t1 = load_jsonl(TRACK1_PATH)
    t2 = load_jsonl(TRACK2_PATH)
    t3 = load_jsonl(TRACK3_PATH)
    t4 = load_jsonl(TRACK4_PATH)
    non_od = load_jsonl(NON_OPEN_PATH)
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))

    # 2. Exact cardinality & partition invariants
    s1 = {r["global_id"] for r in t1}
    s2 = {r["global_id"] for r in t2}
    s3 = {r["global_id"] for r in t3}
    s_non = {r["global_id"] for r in non_od}
    s4 = {r["global_id"] for r in t4}

    check(len(s1) == len(t1), f"Duplicate global_id in track1: {len(t1)} vs {len(s1)}")
    check(len(s2) == len(t2), f"Duplicate global_id in track2: {len(t2)} vs {len(s2)}")
    check(len(s3) == len(t3), f"Duplicate global_id in track3: {len(t3)} vs {len(s3)}")
    check(len(s_non) == len(non_od), f"Duplicate global_id in non_open_direct: {len(non_od)} vs {len(s_non)}")
    check(len(s4) == len(t4), f"Duplicate global_id in track4: {len(t4)} vs {len(s4)}")

    check(not (s1 & s2), f"Overlap track1 & track2: {s1 & s2}")
    check(not (s1 & s3), f"Overlap track1 & track3: {s1 & s3}")
    check(not (s2 & s3), f"Overlap track2 & track3: {s2 & s3}")
    check(len(t1) + len(t2) + len(t3) == 728, f"Expected 728 open_direct, got {len(t1)+len(t2)+len(t3)}")
    check((s1 | s2 | s3) == expected_od_ids, "Union(track1, track2, track3) != exact 728 open_direct canonical rows")

    check(len(non_od) == 90, f"Expected 90 non_open_direct, got {len(non_od)}")
    check(s_non == expected_non_od_ids, "non_open_direct_90 IDs != exact 90 non-open canonical rows")
    check(len(t1) + len(t2) + len(t3) + len(non_od) == 818, "728 + 90 != 818")
    check(not ((s1 | s2 | s3) & s_non), "Overlap between open_direct and non_open_direct")

    check(len(t4) == 71, f"Expected 71 track4_companions, got {len(t4)}")
    check(s4 == (expected_stqa_od | expected_cehr_od), "track4 global_id set mismatch vs 48 + 23 open_direct")

    # 3. Track 1 PhysioNet field checks
    for r in t1:
        check(bool(r.get("slug")) and bool(r.get("version")), f"Track1 missing slug/ver: {r['global_id']}")
        expected_base = f"https://physionet.org/files/{r['slug']}/{r['version']}/"
        check(r.get("files_base_url") == expected_base, f"Track1 bad files_base_url: {r['global_id']}")
        check(r.get("priority") in (1, 2), f"Track1 bad priority: {r['global_id']}")
        check(
            r.get("download_strategy") in ("full_if_under_250mb", "stratified_per_file"),
            f"Track1 bad download_strategy: {r['global_id']}",
        )

    # 4. Track 2 External field checks
    valid_t2_adapters = {
        "zenodo_api",
        "figshare_api",
        "osf_api",
        "meta_s3",
        "uci_http",
        "github_repo",
        "bnci_http",
        "ninapro_http",
        "mendeley_api",
        "kaggle_http",
        "gigadb_http",
        "hf_dataset_api",
        "generic_http",
    }
    for r in t2:
        check(r.get("portal_adapter") in valid_t2_adapters, f"Track2 bad adapter {r.get('portal_adapter')} on {r['global_id']}")
        check(bool(r.get("portal_record_id")), f"Track2 missing portal_record_id: {r['global_id']}")
        check(bool(r.get("portal_api_url")), f"Track2 missing portal_api_url: {r['global_id']}")

    # 5. Track 3 OpenNeuro frozen-tree path & byte verification (ALL 487 trees!)
    t3_eeg = [r for r in t3 if not r["needs_s3_list"]]
    t3_other = [r for r in t3 if r["needs_s3_list"]]
    check(len(t3_eeg) == 487, f"Expected 487 pre-selected OpenNeuro EEG rows, got {len(t3_eeg)}")
    check(len(t3_other) == 11, f"Expected 11 S3-list OpenNeuro non-EEG rows, got {len(t3_other)}")

    with ThreadPoolExecutor(max_workers=12) as ex:
        trees = list(ex.map(load_full_tree, [r["openneuro_ds_id"] for r in t3_eeg]))
    trees_by_id = {t["id"]: {x[0]: int(x[2]) for x in t["files"]} for t in trees}

    total_checked_paths = 0
    empty_scope_ids: list[str] = []
    linked_physio_found: set[str] = set()
    for r in t3_eeg:
        ds_id = r["openneuro_ds_id"]
        pm = trees_by_id[ds_id]
        check(
            r.get("s3_base_url") == f"https://s3.amazonaws.com/openneuro.org/{ds_id}/",
            f"Bad s3_base_url on {ds_id}",
        )
        if r.get("empty_eeg_scope"):
            empty_scope_ids.append(ds_id)
            check(r["planned_main_count"] == 0, f"empty_eeg_scope dataset {ds_id} has main files")
        else:
            check(r["planned_main_count"] in (1, 2), f"{ds_id} planned_main_count={r['planned_main_count']}")
            # Verify distinct subjects if 2 recordings picked
            subs = [s["subject"] for s in r["selected_recordings"]]
            check(len(subs) == len(set(subs)), f"{ds_id} picked duplicate subjects: {subs}")
            if r["planned_main_count"] == 2:
                rec_bytes_sum = sum(int(s["bundle_bytes"]) for s in r["selected_recordings"])
                check(
                    rec_bytes_sum <= DATASET_TWO_REC_BUDGET_BYTES,
                    f"{ds_id} 2-rec bundle exceeds 350 MiB budget: {rec_bytes_sum}",
                )
            elif r["planned_main_count"] == 1:
                check(
                    r.get("distinct_subjects_available") == 1 or r.get("selection_budget_capped") is True,
                    f"{ds_id} has 1 rec without single-subject or budget-cap flag",
                )

        byte_sum = 0
        seen_p: set[str] = set()
        for pf in r["planned_files"]:
            p = pf["path"]
            check(p not in seen_p, f"{ds_id} duplicate planned path {p}")
            seen_p.add(p)
            check(p in pm, f"{ds_id} planned path NOT in frozen tree: {p}")
            if p in pm:
                check(int(pf["bytes"]) == pm[p], f"{ds_id} byte mismatch for {p}: {pf['bytes']} vs {pm[p]}")
            byte_sum += int(pf["bytes"])
            total_checked_paths += 1
            if pf["role"] == "linked_physio_data":
                linked_physio_found.add(ds_id)
            # Check .vhdr companions exist when present in tree
            if pf["role"] == "eeg_main" and p.lower().endswith(".vhdr"):
                base = p[:-5]
                for ext in (".eeg", ".vmrk"):
                    if (base + ext) in pm:
                        check(
                            any(x["path"] == base + ext for x in r["planned_files"]),
                            f"{ds_id} missing bundled {base+ext} for {p}",
                        )
            if pf["role"] == "eeg_main" and p.lower().endswith(".set"):
                fdt = p[:-4] + ".fdt"
                if fdt in pm:
                    check(
                        any(x["path"] == fdt for x in r["planned_files"]),
                        f"{ds_id} missing bundled {fdt} for {p}",
                    )
        check(
            byte_sum == int(r["planned_total_bytes"]),
            f"{ds_id} planned_total_bytes mismatch: {r['planned_total_bytes']} vs {byte_sum}",
        )

    check(empty_scope_ids == ["ds006110"], f"Expected empty_eeg_scope==['ds006110'], got {empty_scope_ids}")
    check(
        linked_physio_found == {"ds005872", "ds006374", "ds006768", "ds007338"},
        f"Expected all 4 linked-physio datasets pre-selected, got {sorted(linked_physio_found)}",
    )
    # Verify ds006768 BIDS-inherited root physio JSON was bundled!
    ds6768 = [r for r in t3_eeg if r["openneuro_ds_id"] == "ds006768"][0]
    check(
        any(f["role"] == "linked_physio_json" for f in ds6768["planned_files"]),
        "ds006768 missing BIDS-inherited linked_physio_json!",
    )

    # 5b. Track 4 URL / Dryad DOI integrity checks
    for r in t4:
        check(bool(r.get("portal_adapter")), f"Track4 missing portal_adapter: {r['global_id']}")
        check(bool(r.get("portal_record_id")), f"Track4 missing portal_record_id: {r['global_id']}")
        if r.get("portal_sub_adapter") == "dryad_api":
            check(
                "/dryad." in str(r.get("portal_record_id", "")),
                f"Track4 truncated Dryad DOI on {r['global_id']}: {r.get('portal_record_id')}",
            )

    # 6. Check summary consistency
    m_sum = summary["manifests"]
    check(m_sum["track1_physionet"]["count"] == len(t1), "Summary track1 count mismatch")
    check(m_sum["track2_external"]["count"] == len(t2), "Summary track2 count mismatch")
    check(m_sum["track3_openneuro"]["count"] == len(t3), "Summary track3 count mismatch")
    check(m_sum["track4_companions"]["count"] == len(t4), "Summary track4 count mismatch")
    check(m_sum["non_open_direct_90"]["count"] == len(non_od), "Summary non_open_direct count mismatch")

    if errors:
        print(f"SELF-TEST FAILED ({len(errors)} errors):", file=sys.stderr)
        for e in errors[:30]:
            print(f"  - {e}", file=sys.stderr)
        return 1

    t3_sum = m_sum["track3_openneuro"]
    print(
        f"[SELF-TEST PASS] track1={len(t1)}, track2={len(t2)}, track3={len(t3)} "
        f"(eeg={len(t3_eeg)}, non_eeg={len(t3_other)}), sum_open_direct={len(t1)+len(t2)+len(t3)}, "
        f"non_open_direct={len(non_od)}, total_canonical={len(t1)+len(t2)+len(t3)+len(non_od)}, "
        f"track4={len(t4)} (48+23)."
    )
    print(
        f"[TRACK3 VERIFIED] {total_checked_paths} pre-selected paths verified across all 487 frozen trees; "
        f"total_planned={t3_sum['total_planned_gb_binary']} GiB ({t3_sum['total_planned_gb_decimal']} GB), "
        f"active_excl_readme_skip={t3_sum['active_download_gb_binary_excl_readme_skip']} GiB, "
        f"max_single_ds={t3_sum['max_single_dataset_planned_mb']} MiB."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build deterministic Round 3 audit manifests.")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Verify generated manifests against frozen v2.0 catalogs and full_trees without regenerating.",
    )
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    summary = generate_all()
    m = summary["manifests"]
    print(
        f"[GENERATED] track1={m['track1_physionet']['count']}, "
        f"track2={m['track2_external']['count']}, "
        f"track3={m['track3_openneuro']['count']} "
        f"(total_planned={m['track3_openneuro']['total_planned_gb_binary']} GiB, "
        f"active={m['track3_openneuro']['active_download_gb_binary_excl_readme_skip']} GiB), "
        f"track4={m['track4_companions']['count']}, "
        f"non_open_direct={m['non_open_direct_90']['count']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
