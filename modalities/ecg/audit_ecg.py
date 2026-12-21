# -*- coding: utf-8 -*-
"""Reproducible live-verified public ECG dataset inventory, validator, and report generator.

Inputs: lightweight cached official pages/APIs/WFDB headers in ./cache/ (fetched 2026-12-22 local / 2026-12-21 UTC).
Outputs (UTF-8 without BOM):
  - ecg_datasets.jsonl
  - ecg_datasets.tsv
  - ecg_summary_stats.json
  - ECG_公开数据集调研.md

Usage:
  python -B audit_ecg.py
  python -B audit_ecg.py --self-test
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
PAGES_DIR = CACHE_DIR / "pages"

JSONL_PATH = BASE_DIR / "ecg_datasets.jsonl"
TSV_PATH = BASE_DIR / "ecg_datasets.tsv"
STATS_PATH = BASE_DIR / "ecg_summary_stats.json"
MD_PATH = BASE_DIR / "ECG_公开数据集调研.md"

SCHEMA_FIELDS = [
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

VALID_SYNC = {
    "L0_single_modality",
    "L1_same_dataset_unlinked",
    "L2_same_subject_or_session_name",
    "L3_shared_container_or_hardware_clock",
    "L4_waveform_verified_sync",
}
VALID_REC_TYPE = {"continuous", "epoched", "mixed", "short_snapshot", "unknown"}
VALID_RAW_PROC = {
    "raw_declared",
    "preprocessed_declared",
    "mixed",
    "derivative_declared",
    "phantom_synthetic",
    "unknown",
}
VALID_ACCESS = {
    "open_direct",
    "open_registration",
    "credentialed_dua",
    "restricted_application",
}
VALID_STATUS = {
    "api_tree_verified",
    "primary_page_verified",
    "paper_only_needs_portal_check",
}

# Datasets excluded from ALL-TIER deduplicated real waveform totals (supersets / derived subsets)
NON_UNIQUE_SUPERSET_OR_DERIVED = {
    "mimic-iv-ecg-demo",
    "mimic-iv-ecg-ext-icd-labels",
    "mimic-iv-ext-ecg-glucose",
    "mimic-iv-ext-cardiac-disease",
    "multimodal-emergency-benchmark",
    "symile-mimic",
    "code-15",
    "code-test",
    "chapman-shaoxing-figshare",
    "ptb-xl-plus",
    "cpsc-2018",
    "challenge-2020",
    "challenge-2021",
    "mimic3wdb-matched",
    "bidmc",
    "vitaldb-arrhythmia",
    "qtdb",
    "vfdb",
    "ecg-fragment-high-risk-label",
    "but-pdb",
    "pwave",
    "nstdb",
    "chf2db",
    "nsr2db",
    "cdb",
    "ahadb",
}

# For Phase-1 open_direct deduplication, code-full is restricted/embargoed, so its open subsets
# code-15 (15% stratified public train) and code-test (disjoint expert test set) DO count as unique open data!
OPEN_DIRECT_UNIQUE_OVERRIDES = {"code-15", "code-test"}

# Datasets whose row does NOT contribute new raw waveform bytes on top of primary corpora
NO_WAVEFORM_OR_LINKED_ONLY = {
    "mimic-iv-ecg-ext-icd-labels",
    "mimic-iv-ext-ecg-glucose",
    "mimic-iv-ext-cardiac-disease",
    "ptb-xl-plus",
    "vitaldb-arrhythmia",
    "ecg-view-ii",
    "pecg-norm",
    "nsr2db",
    "chf2db",
    "crisdb",
    "mvtdb",
}


def strip_html(s: str) -> str:
    s = re.sub(r"<script.*?</script>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<style.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", unescape(s)).strip()


def parse_size_gb(size_str: str | None) -> float | None:
    """Convert PhysioNet binary size strings (B/KB/MB/GB/TB) to GiB (base-1024 GB)."""
    if not size_str:
        return None
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(bytes|B|KB|MB|GB|TB)", size_str, re.I)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).upper()
    if unit in ("B", "BYTES"):
        return round(val / (1024 ** 3), 4)
    if unit == "KB":
        return round(val / (1024 ** 2), 4)
    if unit == "MB":
        return round(val / 1024.0, 4)
    if unit == "GB":
        return round(val, 4)
    if unit == "TB":
        return round(val * 1024.0, 2)
    return None


def clean_license(raw: str | None) -> str:
    if not raw:
        return "not_reported"
    r = raw.strip()
    lo = r.lower()
    if "open data commons attribution" in lo:
        return "ODC-By 1.0"
    if "open data commons open database" in lo:
        return "ODbL 1.0"
    if "creative commons attribution-noncommercial-sharealike 4" in lo:
        return "CC BY-NC-SA 4.0"
    if "creative commons attribution-sharealike 4" in lo:
        return "CC BY-SA 4.0"
    if "creative commons attribution 4" in lo or lo == "cc-by-4.0":
        return "CC BY 4.0"
    if "creative commons attribution license 3" in lo:
        return "CC BY 3.0"
    if "physionet credentialed health data license" in lo:
        return "PhysioNet Credentialed Health Data License 1.5.0"
    if "physionet restricted health data license" in lo:
        return "PhysioNet Restricted Health Data License 1.5.0"
    if lo == "cc0":
        return "CC0"
    return r[:120]


def map_pn_access(badge: str | None) -> str:
    b = (badge or "").lower()
    if "open access" in b:
        return "open_direct"
    if "credentialed" in b:
        return "credentialed_dua"
    if "restricted" in b:
        # Align with project-wide rule (#17/#20): PhysioNet "Restricted Access" = registered user + online DUA (no CITI)
        return "open_registration"
    return "restricted_application"


def load_caches() -> dict[str, Any]:
    pn = json.loads((CACHE_DIR / "physionet_parsed.json").read_text(encoding="utf-8"))
    leg = json.loads((CACHE_DIR / "pn_legacy_text.json").read_text(encoding="utf-8"))
    wfdb = json.loads((CACHE_DIR / "wfdb_header_probes.json").read_text(encoding="utf-8"))
    pm = json.loads((CACHE_DIR / "pubmed_key_papers.json").read_text(encoding="utf-8"))

    ext = {}
    for key, fn in [
        ("code15", "ext_zenodo_code15.json"),
        ("code_test", "ext_zenodo_code_test.json"),
        ("samitrop", "ext_zenodo_samitrop.json"),
        ("medalcare", "ext_zenodo_medalcare.json"),
        ("cpsc2019", "ext_zenodo_cpsc2019.json"),
        ("sph_col", "ext_figshare_sph_col.json"),
        ("sph_arts", "ext_figshare_sph_arts.json"),
    ]:
        ext[key] = json.loads((PAGES_DIR / fn).read_text(encoding="utf-8"))

    for key, aid in [
        ("code_full", 15169716),
        ("zzu_vadb", 33942946),
        ("pecg_norm", 31922949),
        ("acs_19955", 29925314),
        ("chap_data", 8361860),
        ("chap_den", 8378291),
        ("chap_diag", 8360408),
        ("chap_attr", 8360405),
        ("chap_cond", 8360411),
        ("chap_rhy", 8360414),
    ]:
        ext[key] = json.loads((CACHE_DIR / f"figshare_art_{aid}.json").read_text(encoding="utf-8"))

    sph_bytes = 0
    for aid in [17912444, 17912441, 17912507, 19738468, 17914088]:
        d = json.loads((PAGES_DIR / f"sph_art_{aid}.json").read_text(encoding="utf-8"))
        sph_bytes += sum(f.get("size", 0) for f in d.get("files", []))
    ext["sph_total_bytes"] = sph_bytes

    ext["heedb_html"] = strip_html((PAGES_DIR / "ext3_bdsp_ecg_direct.html").read_text(encoding="utf-8", errors="ignore"))
    ext["ukb_html"] = strip_html((PAGES_DIR / "ext_ukb_20205.html").read_text(encoding="utf-8", errors="ignore"))
    ext["ecgview_html"] = strip_html((PAGES_DIR / "ext_ecgview_home.html").read_text(encoding="utf-8", errors="ignore"))
    ext["tianchi_html"] = strip_html((PAGES_DIR / "ext_tianchi_74929.html").read_text(encoding="utf-8", errors="ignore"))
    ext["cpsc2020_readme"] = (PAGES_DIR / "ext_gh_cpsc2020_readme.md").read_text(encoding="utf-8", errors="ignore")
    ext["hfecg_readme"] = (PAGES_DIR / "ext_gh_hfecg_readme.md").read_text(encoding="utf-8", errors="ignore")

    return {"pn": pn, "leg": leg, "wfdb": wfdb, "pm": pm, "ext": ext}


def pn_excerpt(slug: str, caches: dict[str, Any], max_len: int = 340) -> str:
    p = caches["pn"][slug]
    txt = p.get("abstract") or ""
    if not txt:
        lt = caches["leg"].get(slug, {}).get("main_text", "")
        title = p.get("title") or slug
        pos = lt.find(title)
        if pos >= 0:
            lt = lt[pos:]
        # drop boilerplate PhysioNet 2026 Nature Health citation tail
        cut = lt.find("Please include the standard citation for PhysioNet")
        if cut > 80:
            lt = lt[:cut]
        txt = lt.strip()
    hea = caches["wfdb"].get(slug, {}).get("hea_line0")
    size_tag = p.get("uncompressed_size") or p.get("zip_size") or "size_hidden_credentialed"
    base = f"[{p.get('access_badge')}; size={size_tag}] {txt}"
    if hea:
        base += f" | hea0: {hea}"
    return base[:max_len].strip()


def pn_rec(
    slug: str,
    caches: dict[str, Any],
    *,
    paper_doi: str | None = None,
    modalities: list[str] | None = None,
    sync_level: str = "L0_single_modality",
    sync_notes: str = "单模态 ECG 数据库。",
    recording_type: str = "continuous",
    raw_or_processed: str = "raw_declared",
    n_subjects: int | None = None,
    n_recordings: int | None = None,
    total_hours: float | None = None,
    duration_basis: str = "not_reported",
    fs: Any = None,
    ch: Any = None,
    formats: list[str] | None = None,
    labels: list[str] | None = None,
    has_text: bool = False,
    population: str = "human_adult",
    overlap: str = "独立队列，未发现与其他主流核心库整库重复。",
    status: str | None = None,
    excerpt_override: str | None = None,
    access_override: str | None = None,
) -> dict[str, Any]:
    p = caches["pn"][slug]
    leg = caches["leg"].get(slug, {})
    mods = modalities if modalities is not None else ["ECG"]
    ver = p.get("version") or "latest"
    size_str = p.get("uncompressed_size") or p.get("zip_size")
    size_gb = parse_size_gb(size_str)
    lic = clean_license(leg.get("license_clean") or p.get("license_raw"))
    doi = leg.get("doi") or p.get("doi")
    paper = paper_doi or doi or p["final_url"]
    access = access_override or map_pn_access(p.get("access_badge"))
    vstat = status or ("api_tree_verified" if p.get("records_line_count") or caches["wfdb"].get(slug, {}).get("hea_line0") else "primary_page_verified")
    return {
        "dataset_id": slug,
        "name": p.get("title") or slug,
        "repository": "PhysioNet",
        "version_or_snapshot": ver,
        "primary_url": p["final_url"],
        "paper_doi_or_url": paper,
        "primary_modality": "ECG",
        "modalities_present": mods,
        "is_multimodal": len(mods) > 1,
        "sync_evidence_level": sync_level,
        "sync_evidence_notes": sync_notes,
        "recording_type": recording_type,
        "raw_or_processed": raw_or_processed,
        "n_subjects": n_subjects,
        "n_recordings": n_recordings,
        "total_hours_declared": total_hours,
        "duration_basis": duration_basis,
        "storage_gb_declared": size_gb,
        "sampling_rate_hz": fs,
        "channel_count": ch,
        "file_formats": formats if formats is not None else ["WFDB (.dat/.hea)"],
        "access_tier": access,
        "license": lic,
        "clinical_or_task_labels": labels if labels is not None else [],
        "has_diagnostic_text": has_text,
        "population_species": population,
        "overlap_or_dedup_notes": overlap,
        "verification_status": vstat,
        "verified_utc": p["verified_utc"],
        "evidence_excerpt": excerpt_override or pn_excerpt(slug, caches),
    }


def build_records(caches: dict[str, Any]) -> list[dict[str, Any]]:
    ext = caches["ext"]
    pm = caches["pm"]
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    recs: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # A. 超大规模与临床 12 导联 / ECG-Ext / 限制级队列
    # ------------------------------------------------------------------
    recs.append(
        {
            "dataset_id": "heedb-bdsp",
            "name": "Harvard-Emory ECG Database (HEEDB)",
            "repository": "BDSP / AWS Open Data",
            "version_or_snapshot": "5.0",
            "primary_url": "https://bdsp.io/content/heedb/5.0/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-026-06861-9",
            "primary_modality": "ECG",
            "modalities_present": ["ECG", "Clinical_EHR_ICD", "Diagnostic_Text_12SL_Overread"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "ECG 波形与人口学、12SL 机器标签、医师复核及 ICD-9/10 诊断/死亡日期通过记录索引表关联。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 2167795,
            "n_recordings": 11607261,
            "total_hours_declared": round(11607261 * 10 / 3600, 2),
            "duration_basis": "computed_from_n_x_10s (10,608,417 MGH + 998,844 EUH deduplicated = 11,607,261 × 10 s)",
            "storage_gb_declared": None,
            "sampling_rate_hz": "250;500",
            "channel_count": 12,
            "file_formats": ["WFDB (.dat/.hea)", "MATLAB v4", "CSV"],
            "access_tier": "credentialed_dua",
            "license": "BDSP Credentialed Health Data License 1.5.0",
            "clinical_or_task_labels": ["Marquette 12SL v24", "original 12SL", "physician_overreads", "ICD-9/ICD-10", "mortality_death_date"],
            "has_diagnostic_text": True,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "独立临床超大队列（MGH I0001 10,608,417 份 / 1,818,247 人 + EUH I0006 998,844 份 / 349,548 人，v3.0 已去重）。不与 PTB-XL/MIMIC-IV-ECG 重叠（但注意 Emory 同院部分少量可能与 Georgia 2020/2021 或 ECG-Image-Database 有源头关联，尚未逐ID核对）。",
            "verification_status": "primary_page_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": "BDSP v5.0 live page: '11,607,261 header file references... 10,608,417 ECGs from 1,818,247 unique patients at MGH and 998,844 ECGs from 349,548 patients at EUH... 10 s, 250/500 Hz... BDSP Credentialed Health Data License 1.5.0; CITI Data or Specimens Only Research.'",
        }
    )

    # PhysioNet massive & clinical 12-lead
    recs.extend([
        pn_rec(
            "mimic-iv-ecg", caches,
            modalities=["ECG", "Diagnostic_Text_Reports"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="waveform_note_links.csv 提供 subject_id/study_id/note_id，链接 MIMIC-IV-Note 心内科文本报告及 MIMIC-IV 住院/急诊 EHR（需另外持证获取 MIMIC-IV）。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=160000, n_recordings=800000,
            total_hours=round(800000 * 10 / 3600, 2),
            duration_basis="declared_approx_n_x_10s ('approximately 800,000' 10-s ECGs across 'nearly 160,000' patients)",
            fs=500, ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["machine_measurements_report_0_17", "cardiologist_report_link_key", "HR/PR/QRS/QT intervals"],
            has_text=True, population="human_adult",
            overlap="独立开源 12 导联核心库（公开免签直下 Open Access!）。注意 mimic-iv-ecg-demo、mimic-iv-ecg-ext-icd-labels、mimic-iv-ext-ecg-glucose、multimodal-emergency-benchmark、symile-mimic 均为其子集或派生表，严禁重复计入波形总量！",
            status="primary_page_verified",
            excerpt_override="[Open Access; size=90.4 GB uncompressed / 33.8 GB zip; record_list.csv=70.4 MB] 'approximately 800,000 diagnostic electrocardiograms across nearly 160,000 unique patients. These diagnostic ECGs use 12 leads and are 10 seconds in length. They are sampled at 500 Hz... machine_measurements.csv... report_0..report_17... A little more than 600,000 cardiologist reports... waveform_note_links.csv.'",
        ),
        pn_rec(
            "mimic-iv-ecg-demo", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=92, n_recordings=659, total_hours=round(659 * 10 / 3600, 2),
            duration_basis="computed_from_n_x_10s (659 × 10 s)",
            fs=500, ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["demo_subset_of_mimic_iv_ecg"], has_text=False,
            overlap="完全包含于 mimic-iv-ecg 中，仅用于管线冒烟测试，严禁计入去重总量。",
        ),
        pn_rec(
            "mimic-iv-ecg-ext-icd-labels", caches,
            modalities=["ECG"],
            sync_level="L0_single_modality",
            sync_notes="派生 ICD-10-CM 诊断标签表（通过 study_id/subject_id/ed_stay_id/hosp_hadm_id 链接 MIMIC-IV-ECG，非第二生理波形/自由文本模态）。",
            recording_type="short_snapshot", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=None, total_hours=None,
            duration_basis="derived_label_table_only (no new waveforms bundled)",
            fs=500, ch=12, formats=["CSV"],
            labels=["ICD-10-CM ED discharge diagnoses", "hospital discharge diagnoses"],
            has_text=False,
            overlap="派生标签表：波形全部复用 mimic-iv-ecg，不新增独立波形/时长；需持证获取。",
        ),
        pn_rec(
            "mimic-iv-ext-ecg-glucose", caches,
            modalities=["ECG_Index_Only", "Lab_Blood_Glucose"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="基于时间戳将 MIMIC-IV v3.1 检验血糖与 ±240 min 内最近的 MIMIC-IV-ECG v1.0 记录对齐（分层 TIGHT ≤30 min 至 EXTENDED 121–240 min），含胰岛素/葡萄糖用药暴露与 10 项 SQI。",
            recording_type="short_snapshot", raw_or_processed="derivative_declared",
            n_subjects=131771, n_recordings=376648, total_hours=None,
            duration_basis="derived_pair_table_only (437,671 glucose-ECG pairs across 376,648 unique ECG studies; no new waveforms)",
            fs=500, ch=12, formats=["CSV", "SQL"],
            labels=["blood_glucose", "dysglycaemia", "insulin_dextrose_exposure", "SQI", "QTc_4_formulas"],
            has_text=False,
            overlap="派生配对表（直接支撑糖尿病/血糖发现方向！）：波形复用 mimic-iv-ecg，不计入独立波形总量。",
            excerpt_override="[Credentialed Access; size=hidden] '437,671 glucose-ECG pairs from 131,771 patients... 376,648 Unique ECG studies... linking laboratory blood glucose results from MIMIC-IV (v3.1) with the temporally nearest 12-lead diagnostic ECG from MIMIC-IV-ECG (v1.0) recorded within ±240 minutes.'",
        ),
        pn_rec(
            "multimodal-emergency-benchmark", caches,
            modalities=["ECG_Index_or_Features", "Vital_Signs", "Lab_Results", "Clinical_EHR_ICD"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="整合急诊到达前 1.5 小时人口学、生命体征趋势、检验结果与 MIMIC-IV-ECG 索引/特征（共 129,095 行 × 2,408 列 mds_ed.csv）。",
            recording_type="short_snapshot", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=129095, total_hours=None,
            duration_basis="derived_benchmark_table_only (129,095 ECG rows; no new waveforms)",
            fs=500, ch=12, formats=["CSV"],
            labels=["1428 ICD-10 codes", "15 deterioration/ICU/mortality labels"],
            has_text=False,
            overlap="派生多模态急诊基准：底层 ECG 源自 mimic-iv-ecg，不重复计入波形总量。",
        ),
        pn_rec(
            "symile-mimic", caches,
            modalities=["ECG", "CXR", "Lab_Results"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="同一住院次（11,622 admissions）对齐 ECG + 胸片 CXR + ≤50 项血液检验，属跨检查异步配对（非硬件同步）。",
            recording_type="short_snapshot", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=11622, total_hours=None,
            duration_basis="derived_subset_tensors (11,622 admissions; underlying ECGs from mimic-iv-ecg)",
            fs=None, ch=12, formats=["CSV", "PyTorch Tensor"],
            labels=["CXR-ECG-lab cross-modal retrieval"],
            has_text=False,
            overlap="派生跨模态对比学习集：底层 ECG 源自 mimic-iv-ecg，严禁重复计入波形总量。",
        ),
        pn_rec(
            "mimic-iv-ext-cardiac-disease", caches,
            modalities=["Clinical_Notes", "Exam_Metadata"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="围绕 4,761 名心脏病患者构建的出院小结与检查结果病例集（链接 hadm_id / note_id）。",
            recording_type="unknown", raw_or_processed="derivative_declared",
            n_subjects=4761, n_recordings=None, total_hours=None,
            duration_basis="derived_ehr_case_table_only (no raw ECG waveforms declared on landing page)",
            fs=None, ch=None, formats=["CSV"],
            labels=["heart_diagnoses", "in-hospital_examinations", "LLM_dialogue_benchmark"],
            has_text=True,
            overlap="派生临床病例集（MIMIC-IV / MIMIC-IV-Note）：不含新原始 ECG 波形，仅供临床诊断/文本评测。",
        ),
        pn_rec(
            "echonext", caches,
            modalities=["ECG"],
            sync_level="L0_single_modality",
            sync_notes="单模态 12 导联 ECG；配对超声心动图推导的结构性心脏病（SHD）二分类/表格标签（不含超声影像，故不计为多模态波形）。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=100000, total_hours=None,
            duration_basis="not_reported (landing page reports 100,000 ECGs; fixed duration not explicitly stated in excerpt)",
            fs=250, ch=12, formats=["WFDB/NumPy (per page)", "CSV"],
            labels=["structural_heart_disease", "LVEF", "wall_thickness", "valvular_disease", "pulmonary_HTN"],
            has_text=False,
            overlap="独立哥伦比亚大学医疗中心（CUIMC/Allen）队列，PhysioNet Restricted Access（注册+签在线 DUA，无需 CITI → 归 open_registration），未与开源核心库重叠。",
        ),
        pn_rec(
            "kurias-ecg", caches,
            modalities=["ECG"],
            sync_level="L0_single_modality",
            sync_notes="单模态 12 导联 ECG；机器诊断映射至 SNOMED-CT/OMOP-CDM/明尼苏达编码表格标签（非第二生理模态）。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=13862, n_recordings=20000, total_hours=None,
            duration_basis="not_reported (exact duration not explicitly stated in fetched abstract)",
            fs=None, ch=12, formats=["XML/WFDB (not specified in excerpt)"],
            labels=["147 ECG diagnoses", "10 Minnesota code categories", "SNOMED-CT", "OMOP-CDM"],
            has_text=False,
            overlap="独立韩国队列（PhysioNet Restricted Access：注册+签在线 DUA，无需 CITI → 归 open_registration），与 PTB-XL/MIMIC/Chapman 等无重叠。",
        ),
        pn_rec(
            "kingston-icu-af", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=596, total_hours=round(596 * 10 / 3600, 3),
            duration_basis="computed_from_n_x_10s (596 × 10 s)",
            fs=None, ch=4, formats=["not_reported_in_excerpt"],
            labels=["atrial_fibrillation_flutter (99)", "sinus_rhythm (497)"],
            has_text=False,
            overlap="独立加拿大 Kingston General Hospital ICU 队列（PhysioNet Restricted Access：注册+签在线 DUA，无需 CITI → 归 open_registration）。",
        ),
        pn_rec(
            "ptb-xl", caches,
            modalities=["ECG", "Diagnostic_Text_Reports"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="ptbxl_database.csv 为每份 10 s 波形配对原始自由文本 report 字段（心电医师/机器判读，含德语等）及 71 条 SCP-ECG 编码。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=18869, n_recordings=21799, total_hours=round(21799 * 10 / 3600, 2),
            duration_basis="computed_from_n_x_10s (v1.0.3 abstract: 21,799 × 10 s)",
            fs="100;500", ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["71 SCP-ECG statements", "infarction_stadium", "heart_axis", "pacemaker", "strat_fold"],
            has_text=True,
            overlap="独立开源 12 导联核心基准！注意：PhysioNet/CinC 2020/2021 内嵌的是旧版 PTB-XL (21,837 条)，PTB-XL+ 为其派生特征库，严禁重复计入。",
            excerpt_override="[Open Access; size=3.0 GB uncompressed / 1.7 GB zip; v1.0.3] '21799 clinical 12-lead ECGs from 18869 patients of 10 second length... 100 Hz (00001_lr) & 500 Hz (00001_hr)... 71 different ECG statements conform to SCP-ECG... report string.' | hea0: 00001_lr 12 100 1000",
        ),
        pn_rec(
            "ptb-xl-plus", caches,
            modalities=["ECG_Features", "Diagnostic_Text_Statements"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="与 PTB-XL ecg_id 一一对应，提供 Marquette 12SL、Uni-G、ECGDeli 提取的特征、中位搏与 12SL 自动诊断语句。",
            recording_type="short_snapshot", raw_or_processed="derivative_declared",
            n_subjects=18869, n_recordings=21799, total_hours=None,
            duration_basis="derived_feature_dataset_no_raw_waveforms (supplements ptb-xl; median beats & features)",
            fs=None, ch=12, formats=["CSV", "WFDB (median beats)"],
            labels=["Marquette 12SL features & auto statements", "Uni-G features", "ECGDeli features"],
            has_text=True,
            overlap="完全派生自 ptb-xl，仅作特征/自动报告补充，严禁重复计入患者或波形总量。",
        ),
        pn_rec(
            "ecg-arrhythmia", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=45152, n_recordings=45152, total_hours=round(45152 * 10 / 3600, 2),
            duration_basis="computed_from_n_x_10s (45,152 × 10 s)",
            fs=500, ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["multiple rhythms", "SB", "AF", "AT", "PVC", "RBBB", "LBBB", "APB"],
            has_text=False,
            overlap="独立开源 12 导联核心库（Chapman-Shaoxing + Ningbo First Hospital 合集）。完全包含 chapman-shaoxing-figshare 原始版，且全部被 challenge-2021 收入，严禁与二者重复相加！",
            excerpt_override="[Open Access; size=5.1 GB uncompressed / 2.3 GB zip; 452 subdir lines in RECORDS] 'Chapman University, Shaoxing People’s Hospital, and Ningbo First Hospital... 45,152 patient ECGs... 12-lead... 500 Hz... 10 seconds.'",
        ),
        pn_rec(
            "challenge-2020", caches,
            recording_type="mixed", raw_or_processed="mixed",
            n_subjects=None, n_recordings=43101, total_hours=None,
            duration_basis="mixed_variable_duration (6 s to 30 min across 6 sources; sum of listed training subsets = 6877+3453+74+516+21837+10344 = 43,101)",
            fs="257;500;1000", ch=12, formats=["WFDB (.hea/.mat)"],
            labels=["SNOMED-CT cardiac abnormalities (multilabel)"],
            has_text=False,
            overlap="聚合超集（严禁与子库重复计算！）：公开训练集含 CPSC2018 (6,877) + CPSC-Extra (3,453) + INCART (74) + PTB (516) + PTB-XL 旧版 (21,837) + Georgia/G12EC (10,344) = 43,101 条；其全部子集亦被 challenge-2021 覆盖。唯一新增独立子集仅 Georgia (10,344) 与 CPSC-Extra (3,453)。",
            status="primary_page_verified",
            excerpt_override="[Open Access; size=7.5 GB uncompressed / 4.5 GB zip; v1.0.2] Sources: CPSC (6,877) + CPSC-Extra (3,453) + INCART (74) + PTB (516) + PTB-XL (21,837) + Georgia G12EC (10,344) = 43,101 public training 12-lead ECGs.",
        ),
        pn_rec(
            "challenge-2021", caches,
            recording_type="mixed", raw_or_processed="mixed",
            n_subjects=None, n_recordings=88253, total_hours=None,
            duration_basis="mixed_variable_duration (5 s to 30 min; public training sum = 10330+74+22353+10344+45152 = 88,253; plus 6,630 val & 36,266 private test withheld)",
            fs="257;500;1000", ch="12 (benchmark also 6/4/3/2)", formats=["WFDB (.hea/.mat)"],
            labels=["SNOMED-CT cardiac abnormalities", "reduced-lead benchmark"],
            has_text=False,
            overlap="最大 PhysioNet/CinC 聚合超集（严禁与单库重复相加！）：公开 88,253 条 = challenge-2020 全部 (43,101: CPSC/Extra/INCART/PTB/PTB-XL/Georgia) + ecg-arrhythmia (Chapman-Shaoxing+Ningbo: 45,152)。去重后相对单库仅额外贡献 Georgia G12EC (10,344) 与 CPSC-Extra (3,453)！",
            status="primary_page_verified",
            excerpt_override="[Open Access; size=12.6 GB uncompressed; v1.0.3] 'over 88,000 ECGs shared publicly as training data': CPSC/Extra (10,330) + INCART (74) + PTB/PTB-XL (22,353) + Georgia (10,344) + Chapman-Shaoxing & Ningbo (45,152) = 88,253.",
        ),
        pn_rec(
            "challenge-2017", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=8528, total_hours=None,
            duration_basis="variable_short_single_lead (training/REFERENCE.csv verified 8,528 rows; sample A00001.hea=9000/300Hz=30s; validation 300 rows is subset)",
            fs=300, ch=1, formats=["WFDB (.hea/.mat)", "CSV"],
            labels=["Normal (N)", "AF (A)", "Other (O)", "Noisy (~)"],
            has_text=False,
            overlap="独立开源短单导联房颤挑战集（AliveCor）。注意 validation/300 条为训练/验证拆分，不另加。",
            status="api_tree_verified",
            excerpt_override="[Open Access; size=1.4 GB zip; v1.0.0] training/REFERENCE.csv = 8,528 lines; validation/REFERENCE.csv = 300 lines; A00001.hea = 'A00001 1 300 9000' (1-ch, 300 Hz, 30 s).",
        ),
        pn_rec(
            "challenge-2015", caches,
            modalities=["ECG", "PPG_or_ABP"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 WFDB 记录容器内同步采样 2 路 ECG 与脉搏波/动脉血压（如 a103l.hea: II, V, PLETH, 250 Hz）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=1250, total_hours=None,
            duration_basis="not_reported_exact_total (page lists 1250 alarms; sample a103l.hea=82,500/250Hz=330s; subset derived from ICU monitors)",
            fs=250, ch="3-4 (2 ECG + PLETH/ABP)", formats=["WFDB (.hea/.mat)"],
            labels=["Asystole", "Extreme Bradycardia/Tachycardia", "VT", "VF", "true_vs_false_alarm"],
            has_text=False,
            overlap="部分源头来自 ICU 监护库（与 mghdb/mimic 可能有潜在重叠风险，未逐记录核验）；含 750 训练 + 500 评估（公开包合计约 1,250 条声明）。",
            status="api_tree_verified",
            excerpt_override="[Open Access; size=352.4 MB zip; v1.0.0] 'Reducing False Arrhythmia Alarms in the ICU' | sample a103l.hea: 'a103l 3 250 82500' (II, V, PLETH).",
        ),
        pn_rec(
            "challenge-2011", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=1000, total_hours=round(1000 * 10 / 3600, 2),
            duration_basis="computed_from_set_a_1000_x_10s (set-a/RECORDS=1,000; page states 10 s 12-lead 500 Hz)",
            fs=500, ch=12, formats=["WFDB (.dat/.hea)", "TXT"],
            labels=["ECG signal quality (acceptable/unacceptable)"],
            has_text=False,
            overlap="独立开源移动端 ECG 质量评估基准（公开 set-a 1,000 条）。",
            status="api_tree_verified",
            excerpt_override="[Open Access; size=169.7 MB zip; v1.0.0] 'Improving the Quality of ECGs Collected using Mobile Phones' 12-lead, 10 second, 500 Hz; set-a/RECORDS=1,000.",
        ),
        pn_rec(
            "ptbdb", caches,
            modalities=["ECG", "Clinical_Summary"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="每份 15 导联 ECG 头文件注释附带临床病史摘要。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=294, n_recordings=549, total_hours=None,
            duration_basis="variable_short_recordings (sample s0010_re.hea=38,400/1000Hz=38.4s; legacy page notes 294 subjects vs index 290)",
            fs=1000, ch=15, formats=["WFDB (.dat/.hea)"],
            labels=["MI", "cardiomyopathy", "bundle_branch_block", "dysrhythmia", "hypertrophy", "healthy"],
            has_text=True,
            overlap="独立开源经典库（12 标准导联 + Frank XYZ）。注意 challenge-2020/2021 已收入其中 516 条，勿重复计入！",
        ),
        pn_rec(
            "ludb", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=200, n_recordings=200, total_hours=round(200 * 10 / 3600, 3),
            duration_basis="computed_from_n_x_10s (200 × 10 s)",
            fs=500, ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["P/QRS/T wave delineation (58,429 waves)", "rhythm diagnosis"],
            has_text=False,
            overlap="独立开源波形界标（P/QRS/T）金标准库。",
        ),
        pn_rec(
            "brugada-huca", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=363, n_recordings=363, total_hours=round(363 * 12 / 3600, 3),
            duration_basis="computed_from_n_x_12s (363 × 12 s)",
            fs=100, ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["Brugada syndrome (162)", "non-Brugada (201)", "spontaneous_type_I_history"],
            has_text=False,
            overlap="独立开源罕见心律失常（Brugada 综合征）单中心队列（v2.0.0 修订标签）。",
        ),
        pn_rec(
            "ecgiddb", caches,
            recording_type="short_snapshot", raw_or_processed="mixed",
            n_subjects=90, n_recordings=310, total_hours=round(310 * 20 / 3600, 3),
            duration_basis="computed_from_n_x_20s (sample rec_1.hea=10,000/500Hz=20s; contains raw+filtered 2 channels)",
            fs=500, ch="1 lead (2 ch: raw + filtered)", formats=["WFDB (.dat/.hea)"],
            labels=["biometric_subject_ID"],
            has_text=False,
            overlap="独立开源生物特征识别 ECG 库（注：hea 显示 2 通道为同一导联的原始与滤波版本）。",
        ),
        pn_rec(
            "norwegian-athlete-ecg", caches,
            modalities=["ECG", "Diagnostic_Text_Reports"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="每份 10 s 波形配对 GE Marquette SL12 与运动心脏病专家判读。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=28, n_recordings=28, total_hours=round(28 * 10 / 3600, 4),
            duration_basis="computed_from_n_x_10s (28 × 10 s)",
            fs=None, ch=12, formats=["WFDB (.dat/.hea)"],
            labels=["elite_athlete_normal_vs_adaptation"], has_text=True,
            overlap="独立开源精英耐力运动员 12 导联 ECG 库。",
        ),
        pn_rec(
            "wctecgdb", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=92, n_recordings=540, total_hours=round(540 * 10 / 3600, 2),
            duration_basis="computed_from_n_x_10s (540 × 10 s)",
            fs=None, ch="12 standard + 9 true unipolar (WCT)", formats=["WFDB (.dat/.hea)"],
            labels=["Wilson Central Terminal potential"], has_text=False,
            overlap="独立开源真单极导联 / WCT 电位数据集。",
        ),
        pn_rec(
            "ecgrdvq", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=22, n_recordings=10455, total_hours=round(10455 * 10 / 3600, 2),
            duration_basis="computed_from_RECORDS_10455_x_10s (hea0: 12 1000 10000 = 10 s)",
            fs=1000, ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["drug-induced QT (ranolazine/dofetilide/verapamil/quinidine/placebo)"],
            has_text=False,
            overlap="独立 FDA 药物 QT 交叉临床试验库。",
        ),
        pn_rec(
            "ecgcipa", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=60, n_recordings=11498, total_hours=None,
            duration_basis="not_reported_uniform (11,498 in index/RECORDS; sample hea0=1,200/1000Hz=1.2s beat/excerpt)",
            fs=1000, ch=16, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["CiPA drug multi-ion channel block QT"],
            has_text=False,
            overlap="独立 FDA CiPA 药物验证试验库。",
        ),
        pn_rec(
            "ecgdmmld", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=8422, total_hours=round(8422 * 10 / 3600, 2),
            duration_basis="computed_from_RECORDS_8422_x_10s (hea0: 12 1000 10000 = 10 s)",
            fs=1000, ch=12, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["drug-induced long QT combination trial"],
            has_text=False,
            overlap="独立 FDA 药物联合试验库。",
        ),
        pn_rec(
            "ecg-fragment-high-risk-label", caches,
            recording_type="epoched", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=1016, total_hours=round(1016 * 2 / 3600, 3),
            duration_basis="computed_from_n_x_2s (1,016 × 2 s fragments)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea)"],
            labels=["VFL/VF", "VTTdP", "VTHR", "dangerous_arrhythmias"],
            has_text=False,
            overlap="派生片段库：直接抽取自 MIT-BIH Malignant Ventricular Ectopy Database (vfdb)，严禁重复计入。",
        ),
    ])

    # ------------------------------------------------------------------
    # B. 长程连续 Holter / 可穿戴 / ICU / 术中监护波形
    # ------------------------------------------------------------------
    recs.extend([
        pn_rec(
            "icentia11k-continuous-ecg", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=11000, n_recordings=541794,
            total_hours=round(541794 * 1048577 / 250 / 3600, 2),
            duration_basis=f"computed_from_declared_segments (541,794 segments × 1,048,577 samples ÷ 250 Hz ÷ 3600 = {round(541794 * 1048577 / 250 / 3600, 2):.2f} h)",
            fs=250, ch=1, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["~2 billion beat annotations (N/PAC/PVC)", "rhythm (NSR/AF/AFL)"],
            has_text=False,
            overlap="独立开源超大规模连续 Holter 标杆（1.1 TB 未压缩 / 188.3 GB zip；CC BY-NC-SA 4.0 非商用限制需留意！）。",
            status="primary_page_verified",
            excerpt_override="[Open Access; size=1.1 TB uncompressed / 188.3 GB zip; v1.0; CC BY-NC-SA 4.0] '11 thousand patients and 2 billion labelled beats... 250Hz... CardioSTAT... up to 2 weeks... Segment level (1,048,577 int16 samples, approximately 1 hour)... 541,794 (not all patients have enough for 50 segments).'",
        ),
        pn_rec(
            "mimic3wdb", caches,
            modalities=["ECG", "PPG", "ABP", "Resp"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一床旁监护 WFDB 记录容器内同步采集 ECG、PPG(PLETH)、ABP、呼吸等连续波形与周期数值。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=30000, n_recordings=67830, total_hours=None,
            duration_basis="not_reported_exact_total ('typically a few days, but many are several weeks'; 67,830 record sets, 6.7 TB)",
            fs=125, ch="multi-channel (typical 3-8)", formats=["WFDB (.dat/.hea)"],
            labels=["ICU bedside continuous monitoring"],
            has_text=False,
            overlap="超大规模 ICU 连续波形母库（Open Access, ODbL 1.0）。mimic3wdb-matched (10,282 人 / 2.4 TB) 为其子集；bidmc、PulseDB 部分、UCI Cuffless BP 均源自 MIMIC-II/III，严禁重复相加！",
            excerpt_override="[Open Access; size=6.7 TB uncompressed; v1.0; RECORDS=67,830] '67,830 record sets for approximately 30,000 ICU patients... typically including ECG, ABP, respiration, and PPG... typically a few days, but many are several weeks.'",
        ),
        pn_rec(
            "mimic3wdb-matched", caches,
            modalities=["ECG", "PPG", "ABP", "Resp", "Clinical_EHR_Link"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一床旁监护 WFDB 容器同步 ECG+PPG+ABP+Resp，且通过 subject_id 匹配 MIMIC-III Clinical Database（需持证）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=10282, n_recordings=22317, total_hours=None,
            duration_basis="not_reported_exact_total (22,317 waveform + 22,247 numerics recs across 10,282 matched patients, 2.4 TB)",
            fs=125, ch="multi-channel (typical 3-8)", formats=["WFDB (.dat/.hea)"],
            labels=["ICU EHR-matched continuous waveforms"],
            has_text=False,
            overlap="完全为 mimic3wdb 的已匹配 EHR 子集！严禁与 mimic3wdb 相加统计时长/字节/患者。",
        ),
        pn_rec(
            "mimic4wdb", caches,
            modalities=["ECG", "PPG", "ABP", "Resp", "Clinical_EHR_Link"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一床旁监护 WFDB 容器同步采集连续 ECG+PPG+Resp+有创/无创血压，关联 MIMIC-IV（需持证获取临床库）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=198, n_recordings=200, total_hours=None,
            duration_basis="not_reported_exact_total (v0.1.0 initial release: 198 patients / 200 records, 12.8 GB; upcoming release ~10,000 planned)",
            fs=None, ch="multi-channel", formats=["WFDB (.dat/.hea)", "CSV (numerics)"],
            labels=["ICU EHR-matched continuous monitoring"],
            has_text=False,
            overlap="独立 MIMIC-IV 连续床旁波形首发子集（Open Access, v0.1.0），不与 mimic-iv-ecg（10s 诊断快照）重叠。",
        ),
        pn_rec(
            "mc-med", caches,
            modalities=["ECG", "PPG", "Resp", "Vital_Signs", "Clinical_EHR_Labs_Rads"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="急诊床旁监护器连续采集同步波形（ECG/PPG/呼吸）并经 visit_id 与检验、用药、影像印象、结局表对齐。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=118385, total_hours=None,
            duration_basis="not_reported_exact_total (118,385 adult ED visits, 2020-2022; hidden credentialed size)",
            fs=None, ch="multi-channel", formats=["WFDB/CSV (per page)"],
            labels=["ED visits", "PMH ICD-9/10", "labs", "meds", "rads impressions", "disposition/outcomes"],
            has_text=True,
            overlap="独立斯坦福急诊多模态连续监护超大队列（Credentialed Access），与 MIMIC 系列无重叠。",
        ),
        pn_rec(
            "music-sudden-cardiac-death", caches,
            modalities=["ECG", "Clinical_Echo_Labs_Mortality"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="subject-info.csv 通过患者编号关联 24h Holter ECG、高分辨 3 导联 ECG、胸片/超声/血检与死亡结局。",
            recording_type="mixed", raw_or_processed="raw_declared",
            n_subjects=992, n_recordings=1623, total_hours=None,
            duration_basis="mixed_936_holter_24h_plus_687_highres (RECORDS=1,623; sample P0001.hea=16,460,600/200Hz=22.86h)",
            fs=200, ch=3, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["chronic_heart_failure", "sudden_cardiac_death (SCD)", "pump_failure_death (PFD)", "44mo_followup"],
            has_text=False,
            overlap="独立开源西班牙 8 中心慢性心衰前瞻性队列（90.2 GB 未压缩，43.5 GB zip！极高临床结局价值）。",
        ),
        pn_rec(
            "but-cgm", caches,
            modalities=["ECG", "CGM_Glucose", "ACC", "Sleep_Activity_Diet"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="同一受试者目录内通过随机整周平移但保留相对时钟的 timestamp 跨设备对齐 Bittium Faros 180 单导联 ECG (1000 Hz)、CGM 连续血糖、ACC (100 Hz) 与饮食日志。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=60, n_recordings=None, total_hours=None,
            duration_basis="approx_60_subj_x_10_days (abstract states '60 participants... approximately ten consecutive days'; exact recording count not in excerpt)",
            fs=1000, ch=1, formats=["WFDB/CSV (per page)"],
            labels=["interstitial_glucose_CGM", "sports_activity", "sleep", "dietary_intake", "CPET_ventilatory_threshold"],
            has_text=False,
            overlap="独立开源长时 ECG+CGM 连续血糖多模态库（60.5 GB 未压缩！直接服务代谢/血糖波动研究方向）。",
            status="primary_page_verified",
        ),
        pn_rec(
            "shdb-af", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=122, n_recordings=128, total_hours=None,
            duration_basis="not_reported_exact_total (128 ~24h Holter recs; sample 001.hea=17,220,000/200Hz=23.92h)",
            fs=200, ch=2, formats=["WFDB (.dat/.hea/.atr/.qrs)", "CSV"],
            labels=["paroxysmal_AF (2.5M beats)", "AFL", "AT", "PAT/NOD", "EMR_clinical_metadata"],
            has_text=False,
            overlap="独立开源日本埼玉心脏数据库（补足东亚人群长程 Holter 房颤空白！）。",
            status="api_tree_verified",
            excerpt_override="[Open Access; size=8.3 GB uncompressed / 7.3 GB zip; v1.0.1] '122 unique subjects with paroxysmal atrial fibrillation... 128 recordings, 98 contain raw ECG data with rhythm annotations... ECG1 (CC5), ECG2 (NASA).' | hea0: 001 2 200 17220000",
        ),
        pn_rec(
            "cpsc2021", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=105, n_recordings=1436, total_hours=None,
            duration_basis="variable_length_dynamic_segments (Stage1 730 recs/54 pts + Stage2 706 recs/51 pts = 1,436 recs; sample data_30_2.hea=520,088/200Hz=43.3min)",
            fs=200, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["paroxysmal_AF_onset_offset", "persistent_AF", "non_AF", "beat_R_peaks"],
            has_text=False,
            overlap="独立开源第 4 届中国生理信号挑战赛（CPSC 2021）动态 Holter 阵发房颤库，官方托管于 PhysioNet。",
        ),
        pn_rec(
            "ltstdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=80, n_recordings=86, total_hours=None,
            duration_basis="declared_21_to_24h_per_record (86 recs × 21–24 h; sample s20011.hea=20,594,750/250Hz=22.88h)",
            fs=250, ch="2-3", formats=["WFDB (.dat/.hea/.atr)"],
            labels=["beat-by-beat", "ST_episodes", "rhythm_changes", "signal_quality"],
            has_text=False,
            overlap="独立开源经典长程 ST 变化 Holter 库（9.5 GB）。",
        ),
        pn_rec(
            "ltafdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=84, n_recordings=84, total_hours=None,
            duration_basis="declared_24_to_25h_per_record (84 recs × 24–25 h; sample 00.hea=9,661,440/128Hz=20.97h)",
            fs=128, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["paroxysmal/sustained_AF", ">9M beat & rhythm annotations"],
            has_text=False,
            overlap="独立开源经典长程房颤 Holter 库（注意 but-pdb 抽取了其部分 2 min 片段）。",
        ),
        pn_rec(
            "ltdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=7, n_recordings=7, total_hours=None,
            duration_basis="not_reported_exact_total (sample 14046.hea=10,828,800/128Hz=23.50h)",
            fs=128, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["long-term ambulatory ECG beat annotations"],
            has_text=False,
            overlap="独立开源 MIT-BIH 长程 ECG 库。",
        ),
        pn_rec(
            "shareedb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=139, n_recordings=139, total_hours=None,
            duration_basis="not_reported_exact_total (139 Holter recs; sample 01911.hea=10,322,048/128Hz=22.40h)",
            fs=128, ch=3, formats=["WFDB (.dat/.hea)"],
            labels=["hypertension", "cardiovascular_cerebrovascular_event_risk", "HRV"],
            has_text=False,
            overlap="独立开源高血压患者 24h Holter 事件风险库。",
        ),
        pn_rec(
            "butqdb", caches,
            modalities=["ECG", "ACC"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="Bittium Faros 180 单机采集但以独立 *_ECG 与 *_ACC WFDB 文件存储（共 36 行 RECORDS = 18×2），同一测量 ID 对应。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=15, n_recordings=18, total_hours=None,
            duration_basis="not_reported_exact_total (18 long-term free-living recs; sample 100001_ACC.hea=8,708,700/100Hz=24.19h)",
            fs=1000, ch="1 ECG + 3 ACC", formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["ECG signal quality (3 classes)"],
            has_text=False,
            overlap="独立开源自由生活 ECG 质量评价库（4.2 GB）。",
        ),
        pn_rec(
            "mghdb", caches,
            modalities=["ECG", "ABP", "PAP", "CVP", "Resp"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 WFDB 记录内同步采集 8 通道重症监护生理波形（3 路 ECG + 血压/中心静脉压/呼吸等）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=250, n_recordings=250, total_hours=None,
            duration_basis="not_reported_exact_total (250 recs; sample mgh001.hea=1,376,831/360Hz=63.74min)",
            fs=360, ch=8, formats=["WFDB (.dat/.hea/.ari)"],
            labels=["ICU critical care hemodynamic & ECG"],
            has_text=False,
            overlap="独立开源经典 MGH/MF 重症波形库（4.2 GB）。",
        ),
        pn_rec(
            "vtac", caches,
            modalities=["ECG", "PPG_or_ABP"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 6 min WFDB 报警记录容器内统一重采样至 250 Hz 同步包含 ≥2 路 ECG 与 PPG/ABP。",
            recording_type="continuous", raw_or_processed="preprocessed_declared",
            n_subjects=None, n_recordings=5037, total_hours=round(5037 * 6 / 60, 2),
            duration_basis="computed_from_annotated_5037_x_6min (5,037 labeled × 6 min = 503.7 h; v1.1 expands >17,000 incl. unlabeled)",
            fs=250, ch=">=3 (2+ ECG + PPG/ABP)", formats=["WFDB (.dat/.hea)"],
            labels=["ventricular_tachycardia_alarm (1441 true / 3596 false)"],
            has_text=False,
            overlap="独立美国 3 医院 ICU 室速报警基准（v1.1 扩至 18.0 GB / >17,000 段含未标）。",
        ),
        pn_rec(
            "vitaldb-arrhythmia", caches,
            recording_type="continuous", raw_or_processed="derivative_declared",
            n_subjects=482, n_recordings=482, total_hours=round(734528 / 3600, 2),
            duration_basis="declared_exact (734,528 seconds analyzed = 204.04 h; annotation-only CSV package, raw waveforms fetched separately from VitalDB)",
            fs=500, ch=1, formats=["CSV"],
            labels=[">660k beat types (4)", "10 intraoperative rhythm classes", "Cohen kappa 0.93"],
            has_text=False,
            overlap="注释派生包（仅 20.9 MB CSV，无波形！）：原始术中波形在 VitalDB 主库（由 @ppg-scout 盘点），严禁重复计入波形规模。",
            status="primary_page_verified",
        ),
        pn_rec(
            "autonomic-aging-cardiovascular", caches,
            modalities=["ECG", "NIBP"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 WFDB 记录容器内 1000 Hz 同步采集静息 ECG 与连续无创血压（sample 0001.hea: 3 ch, 1000 Hz）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=1121, n_recordings=1121, total_hours=None,
            duration_basis="not_reported_exact_total (1,121 healthy recs; sample 0001.hea=900,401/1000Hz=15.0min)",
            fs=1000, ch=3, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["healthy_aging (15 age groups 18-92y)", "autonomic_regulation"],
            has_text=False,
            overlap="独立开源健康老龄化自主神经高分辨 ECG+NIBP 库（5.9 GB）。",
        ),
        pn_rec(
            "sddb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=23, n_recordings=23, total_hours=None,
            duration_basis="not_reported_exact_total (23 long-term Holters; sample 30.hea=22,099,250/250Hz=24.55h)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["sudden_cardiac_death", "VF_onset"],
            has_text=False,
            overlap="独立开源心脏性猝死长程 Holter 库。注意 vfdb 为从中截取的半小时片段子集，严禁与 vfdb 重复计算！",
        ),
        pn_rec(
            "afdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=25, n_recordings=25, total_hours=None,
            duration_basis="not_reported_exact_total (25 long-term recs, ~10 h each typical; header 00735 lists 0 sigs legacy quirk)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["atrial_fibrillation", "AFL", "J", "N"],
            has_text=False,
            overlap="独立开源经典 MIT-BIH 房颤库。",
        ),
        pn_rec(
            "mitdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=47, n_recordings=48, total_hours=round(48 * 650000 / 360 / 3600, 2),
            duration_basis="computed_from_48_x_650000_samples_at_360Hz (≈24.07 h; recs 201 & 202 from same subject)",
            fs=360, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["~110k beat annotations", "arrhythmia classes"],
            has_text=False,
            overlap="经典金标准心律失常库。注意 qtdb(部分)、nstdb、pwave、but-pdb(部分) 均抽取自 mitdb！",
        ),
        pn_rec(
            "nsrdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=18, n_recordings=18, total_hours=None,
            duration_basis="not_reported_exact_total (18 long-term recs; sample 16265.hea=11,730,944/128Hz=25.46h)",
            fs=128, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["normal_sinus_rhythm"],
            has_text=False,
            overlap="独立开源经典正常窦律长程 Holter 库。",
        ),
        pn_rec(
            "edb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=79, n_recordings=90, total_hours=round(90 * 2.0, 2),
            duration_basis="computed_from_90_x_2h_sample (e0103.hea=1,800,000/250Hz=2.00h)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["myocardial_ischemia", "ST-T_changes"],
            has_text=False,
            overlap="独立开源欧洲 ST-T 缺血库（注意 qtdb 抽取了其部分片段）。",
        ),
        pn_rec(
            "incartdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=32, n_recordings=75, total_hours=round(75 * 0.5, 2),
            duration_basis="computed_from_75_x_30min (page states 75 half-hour recordings from 32 Holters)",
            fs=257, ch=12, formats=["WFDB (.dat/.hea/.atr)"],
            labels=[">175k beat annotations", "CAD_arrhythmias"],
            has_text=False,
            overlap="独立开源 12 导联 Holter 切片库。注意 challenge-2020/2021 收入了其中 74 条，勿重复计算！",
        ),
        pn_rec(
            "qtdb", caches,
            recording_type="epoched", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=105, total_hours=round(105 * 15 / 60, 2),
            duration_basis="computed_from_105_x_15min (page: 'over 100 fifteen-minute two-lead'; RECORDS=105)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea/.pu/.q1c)"],
            labels=["P/QRS/T/U onset-peak-end markers (30-50 beats/rec)"],
            has_text=False,
            overlap="派生精选库：大量片段抽取自 mitdb、edb、nstdb、svdb、sddb 等已有数据库，严禁重复计入波形时长！",
        ),
        pn_rec(
            "svdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=78, total_hours=round(78 * 0.5, 2),
            duration_basis="computed_from_78_x_30min (page: 78 half-hour ECG recordings)",
            fs=128, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["supraventricular_arrhythmia"],
            has_text=False,
            overlap="独立开源室上性心律失常库（注意 qtdb、but-pdb 抽取了其部分片段）。",
        ),
        pn_rec(
            "vfdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=22, total_hours=round(22 * 525000 / 250 / 3600, 2),
            duration_basis="computed_from_22_x_35min (sample 418.hea=525,000/250Hz=35.0min)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["VT", "VF", "ventricular_flutter"],
            has_text=False,
            overlap="与 sddb 高度重叠（sddb 页面注明 vfdb 是其半小时精选片段！），且 ecg-fragment-high-risk-label 派生自 vfdb。",
        ),
        pn_rec(
            "cudb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=35, n_recordings=35, total_hours=round(35 * 8 / 60, 2),
            duration_basis="declared_approx_35_x_8min (index: '35 eight-minute ECG recordings'; sample cu01.hea=8.48min)",
            fs=250, ch=1, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["sustained_VT", "VF", "ventricular_flutter"],
            has_text=False,
            overlap="独立开源 Creighton 室性心动过速/室颤库。",
        ),
        pn_rec(
            "stdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=28, total_hours=None,
            duration_basis="variable_length (sample 300.hea=536,976/360Hz=24.86min)",
            fs=360, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["exercise_ST_segment_changes"],
            has_text=False,
            overlap="独立开源运动负荷 ST 段变化库。",
        ),
        pn_rec(
            "chfdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=15, n_recordings=15, total_hours=None,
            duration_basis="not_reported_exact_total (sample chf01.hea=17,994,491/250Hz=20.00h)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea/.ecg)"],
            labels=["severe_CHF_NYHA_III_IV"],
            has_text=False,
            overlap="独立开源严重充血性心衰 20h 长程 ECG 库。",
        ),
        pn_rec(
            "apnea-ecg", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=70, total_hours=None,
            duration_basis="not_reported_exact_total (index: 'Seventy ECG signals'; RECORDS=86 incl. ancillary r-records; sample a01.hea=8.21h)",
            fs=100, ch=1, formats=["WFDB (.dat/.hea/.apn/.qrs)"],
            labels=["minute-by-minute_sleep_apnea"],
            has_text=False,
            overlap="独立开源睡眠呼吸暂停单导联整夜 ECG 库（CinC 2000）。",
        ),
        pn_rec(
            "staffiii", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=104, n_recordings=520, total_hours=None,
            duration_basis="variable_length (520 recs; sample 001a.hea=300,000/1000Hz=5.0min PTCA balloon inflation)",
            fs=1000, ch="9 recorded (12 standard derivable)", formats=["WFDB (.dat/.hea)"],
            labels=["acutely_induced_myocardial_ischemia_PTCA"],
            has_text=False,
            overlap="独立开源 PTCA 球囊扩张急性心肌缺血 12 导联库（3.2 GB）。",
        ),
        pn_rec(
            "noise-holter-database", caches,
            recording_type="epoched", raw_or_processed="raw_declared",
            n_subjects=258, n_recordings=6255, total_hours=35.0,
            duration_basis="declared_approx ('Encompassing approximately 35 hours of data, the database features 6,255 ECG segments')",
            fs=None, ch=2, formats=["WFDB (.dat/.hea)"],
            labels=["Clean (43.7%)", "N1 QRS identifiable (36.0%)", "N2 unidentifiable (20.3%)", "multi-arrhythmia"],
            has_text=False,
            overlap="独立开源真实世界多设备 Holter 噪声质量基准（258 人 / 6,255 段）。",
        ),
        pn_rec(
            "leipzig-heart-center-ecg", caches,
            modalities=["ECG", "Intracardiac_EGM"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="电生理检查（EPS）期间同步采集体表 12 导联 ECG 与心内电图（EGM）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=39, n_recordings=39, total_hours=round(1075.85 / 60, 2),
            duration_basis="declared_exact (1,075.85 min = 17.93 h; 113,924 annotated beats)",
            fs=None, ch="12 ECG + intracardiac EGM", formats=["WFDB (.dat/.hea/.atr)", "CSV"],
            labels=["pediatric_SVT", "CHD_arrhythmias", "AVRT/AVNRT", "preexcitation", "RBBB"],
            has_text=False, population="human_mixed_pediatric_and_chd",
            overlap="独立开源儿童及先天性心脏病心律失常库（3.3 GB）。",
        ),
        pn_rec(
            "charisdb", caches,
            modalities=["ECG", "ABP", "ICP"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 WFDB 记录内同步采集 ECG、动脉血压 (ABP) 与颅内压 (ICP)。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=13, n_recordings=13, total_hours=None,
            duration_basis="not_reported_exact_total (sample charis10.hea=21,278,773/50Hz=118.22h)",
            fs=50, ch=3, formats=["WFDB (.dat/.hea)"],
            labels=["traumatic_brain_injury_ICU"],
            has_text=False,
            overlap="独立开源颅脑创伤 ICU 同步 ECG+ABP+ICP 库（1.6 GB）。",
        ),
        pn_rec(
            "bidmc", caches,
            modalities=["ECG", "PPG", "Resp"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 WFDB 容器内 125 Hz 同步 ECG+PPG+阻抗呼吸（sample bidmc01.hea: 5 ch, 125 Hz, 480 s）。",
            recording_type="continuous", raw_or_processed="derivative_declared",
            n_subjects=53, n_recordings=53, total_hours=round(53 * 8 / 60, 2),
            duration_basis="computed_from_53_x_8min (sample bidmc01.hea=60,001/125Hz=8.0min)",
            fs=125, ch=5, formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["manual_breath_annotations", "respiratory_rate"],
            has_text=False,
            overlap="派生子集：抽取自 MIMIC-II Matched Waveform Database，严禁与 MIMIC 系列重复计入（亦见 @ppg-scout）。",
        ),
        pn_rec(
            "fantasia", caches,
            modalities=["ECG", "Resp", "NIBP_half"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 WFDB 记录内 250 Hz 同步采集静息 ECG 与呼吸（半数含连续无创血压）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=40, n_recordings=40, total_hours=round(40 * 2.0, 2),
            duration_basis="declared_exact (page: 40 subjects × 2 hours each = 80 h)",
            fs=250, ch="2-3", formats=["WFDB (.dat/.hea/.ecg)"],
            labels=["healthy_young_vs_elderly_resting"],
            has_text=False,
            overlap="独立开源健康青年与老年自主神经对照库。",
        ),
        pn_rec(
            "drivedb", caches,
            modalities=["ECG", "EMG", "GSR", "Resp"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 WFDB 记录容器内同步采集驾驶压力多模态信号（ECG/EMG/皮电/呼吸）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=18, total_hours=None,
            duration_basis="not_reported_exact_total (sample drive01.hea=61,499/15.5Hz=66.13min)",
            fs=15.5, ch=6, formats=["WFDB (.dat/.hea)"],
            labels=["real-world_driving_stress"],
            has_text=False,
            overlap="独立开源真实驾驶压力多模态库（注：PhysioNet 分发版本被降采样至 ~15.5 Hz！）。",
        ),
        pn_rec(
            "cebsdb", caches,
            modalities=["ECG", "Resp", "SCG"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="同一 5000 Hz 4 通道 WFDB 记录同步采集 2 路 ECG + 呼吸 + 心震图 (SCG)。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=20, n_recordings=60, total_hours=None,
            duration_basis="not_reported_exact_total (60 recs; sample b001.hea=1,360,050/5000Hz=4.53min)",
            fs=5000, ch=4, formats=["WFDB (.dat/.hea)"],
            labels=["resting_breathing_SCG_HRV"],
            has_text=False,
            overlap="独立开源超高采样率 ECG+呼吸+SCG 同步库（2.7 GB）。",
        ),
        pn_rec(
            "ephnogram", caches,
            modalities=["ECG", "PCG"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="自研硬件单机同步采集 3 导联 ECG 与心音听诊 PCG（及环境噪声通道）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=24, n_recordings=69, total_hours=round(61 * 0.5 + 8 * 30 / 3600, 2),
            duration_basis="computed_from_declared_61x30min_plus_8x30s (30.57 h)",
            fs=8000, ch="3 ECG + 1 PCG", formats=["WFDB (.dat/.hea)", "MAT"],
            labels=["rest_walking_running_biking_stress"],
            has_text=False,
            overlap="独立开源同步 ECG+PCG 运动负荷库（10.5 GB）。",
            status="primary_page_verified",
        ),
        pn_rec(
            "twadb", caches,
            recording_type="epoched", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=100, total_hours=round(100 * 120 / 3600, 2),
            duration_basis="computed_from_sample_100_x_2min (twa00.hea=59,999/500Hz=2.0min)",
            fs=500, ch="2-12 (sample=2)", formats=["WFDB (.dat/.hea)"],
            labels=["T-wave_alternans"],
            has_text=False,
            overlap="独立开源 CinC 2008 T 波交替挑战库（注：含部分合成/临床混合记录）。",
        ),
        pn_rec(
            "afpdb", caches,
            recording_type="epoched", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=300, total_hours=round(300 * 30 / 60, 2),
            duration_basis="computed_from_300_x_30min (sample n01.hea=230,400/128Hz=30.0min)",
            fs=128, ch=2, formats=["WFDB (.dat/.hea/.qrs)"],
            labels=["PAF_onset_prediction"],
            has_text=False,
            overlap="独立开源 CinC 2001 阵发房颤预测挑战库。",
        ),
        pn_rec(
            "aftdb", caches,
            recording_type="epoched", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=80, total_hours=round(80 * 1 / 60, 2),
            duration_basis="computed_from_80_x_1min (sample n01.hea=7,680/128Hz=60s)",
            fs=128, ch=2, formats=["WFDB (.dat/.hea/.qrs)"],
            labels=["AF_spontaneous_termination"],
            has_text=False,
            overlap="独立开源 CinC 2004 房颤自发终止挑战库。",
        ),
    ])

    # ------------------------------------------------------------------
    # C. 专项 / 胎儿 / 合成 / 穿戴同步 / 派生注释与参考基准 (PhysioNet)
    # ------------------------------------------------------------------
    recs.extend([
        pn_rec(
            "adfecgdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=5, n_recordings=5, total_hours=round(5 * 5 / 60, 3),
            duration_basis="computed_from_5_x_5min (page: five-minute recordings from five women in labor)",
            fs=1000, ch="5 (4 abdominal + 1 fetal scalp)", formats=["EDF (.edf)"],
            labels=["fetal_R_peaks_cardiologist_verified"],
            has_text=False, population="human_fetal_maternal",
            overlap="独立开源母体腹壁+胎儿头皮直采参考 ECG 库。",
        ),
        pn_rec(
            "nifecgdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=1, n_recordings=55, total_hours=None,
            duration_basis="not_reported_exact_total (55 EDF+ recs from 1 pregnant subject over 20 weeks)",
            fs=1000, ch="5-6 (2 thoracic + 3-4 abdominal)", formats=["EDF+ (.edf)"],
            labels=["non_invasive_fetal_ECG"],
            has_text=False, population="human_fetal_maternal",
            overlap="独立开源单一孕妇纵向 20 周胎儿 ECG 库。",
        ),
        pn_rec(
            "nifeadb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=26, total_hours=None,
            duration_basis="variable_length (26 recs; sample ARR_01.hea=600,052/1000Hz=10.0min)",
            fs=1000, ch="5-6 (sample=6)", formats=["WFDB (.dat/.hea)"],
            labels=["fetal_arrhythmia"],
            has_text=False, population="human_fetal_maternal",
            overlap="独立开源无创胎儿心律失常 ECG 库。",
        ),
        pn_rec(
            "ninfea", caches,
            modalities=["ECG", "Fetal_Doppler_PWD", "Resp"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="TMSi Porti7 同步采集 27 通道电生理信号、胸带母体呼吸与同步胎儿脉冲波多普勒图像。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=39, n_recordings=60, total_hours=round(60 * 30.6 / 3600, 3),
            duration_basis="computed_from_60_x_mean_30.6s (range 7.5-119.8 s; page states mean 30.6 ± 20.6 s)",
            fs=2048, ch="27 electrophysiological + 1 Resp", formats=["WFDB/BIN", "BMP (Doppler)"],
            labels=["fetal_PWD_ground_truth", "antenatal_cardiology"],
            has_text=False, population="human_fetal_maternal",
            overlap="独立开源胎儿多模态 ECG+多普勒库（2.0 GB）。",
        ),
        pn_rec(
            "fecgsyndb", caches,
            recording_type="epoched", raw_or_processed="phantom_synthetic",
            n_subjects=None, n_recordings=7000, total_hours=round(7000 * 75000 / 250 / 3600, 2),
            duration_basis="computed_from_7000_x_5min (sample hea0=75,000/250Hz=5.0min; SYNTHETIC simulator!)",
            fs=250, ch=34, formats=["WFDB (.dat/.hea)", "MAT"],
            labels=["simulated_fetal_maternal_ECG", "noise_arrhythmia_stress_test"],
            has_text=False, population="synthetic_virtual",
            overlap="【合成数据 phantom_synthetic】由 FECGSYN 模拟器生成（33.3 GB），严禁混入真实患者预训练/队列统计！",
        ),
        pn_rec(
            "cardiowave-portable", caches,
            modalities=["ECG", "PPG"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="便携式卡片设备同一 WFDB 记录内 500 Hz 同步双通道采集 ECG 与 PPG（32-bit, 12,000 samples = 24 s）。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=977, n_recordings=3849, total_hours=round(3849 * 24 / 3600, 2),
            duration_basis="computed_from_3849_x_24s (25.66 h)",
            fs=500, ch="2 (1 ECG + 1 PPG)", formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["cuff_SBP_DBP", "signal_quality"],
            has_text=False,
            overlap="独立持证便携式同步 ECG+PPG 无袖带血压队列（977 人）。",
            status="primary_page_verified",
        ),
        pn_rec(
            "smartwatch-and-12-lead-ecg", caches,
            modalities=["ECG_12lead", "ECG_Smartwatch"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="Garmin Venu 3 与临床 12 导联设备时钟未硬件同步，提供逐条人工对齐映射表及 1–2 搏误差标记。",
            recording_type="mixed", raw_or_processed="raw_declared",
            n_subjects=32, n_recordings=711, total_hours=None,
            duration_basis="mixed_647_watch_30s_plus_64_12lead_8_to_10min (RECORDS=711)",
            fs="128;500", ch="1 (watch) / 12 (clinical)", formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["pre_vs_post_exercise", "watch_vs_clinical_lead_I_transfer"],
            has_text=True,
            overlap="独立开源手表与临床 12 导联对照数据集。",
        ),
        pn_rec(
            "senssmarttech", caches,
            modalities=["ECG", "PCG", "PPG", "ACC"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="多传感器同步采集 10 通道心血管信号（4 ECG + 1 PCG + 4 PPG + 1 ACC），原始 CSV + 重采样 WFDB。",
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=32, n_recordings=338, total_hours=round(338 * 30 / 3600, 2),
            duration_basis="computed_from_338_x_30s (2.82 h)",
            fs="500 (ECG);1000 (PCG);100 (PPG)", ch="10 (4 ECG + 1 PCG + 4 PPG + 1 ACC)", formats=["CSV", "WFDB (.dat/.hea)"],
            labels=["rest_post_activity_HR_dynamics"],
            has_text=False,
            overlap="独立开源心血管机电耦合同步多模态库。",
        ),
        pn_rec(
            "scientisst-move-biosignals", caches,
            modalities=["ECG", "PPG", "EDA", "EMG", "TEMP", "ACC"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="胸带 + 臂带 + Empatica E4 腕带三设备同步实验采集（页面声明平均每人 37 分钟同步有效段）。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=17, n_recordings=17, total_hours=round(17 * 37 / 60, 2),
            duration_basis="computed_from_17_x_mean_37min (10.48 h)",
            fs="500 (ECG);64 (PPG);4 (TEMP);32 (ACC)", ch=None, formats=["CSV/TXT (per page)"],
            labels=["everyday_activities_motion_artifacts"],
            has_text=False,
            overlap="独立开源日常活动多穿戴多模态库（同时含 ECG+PPG+EMG+EDA！）。",
        ),
        pn_rec(
            "wearable-exercise-frailty", caches,
            modalities=["ECG", "ACC"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="Polar H10 蓝牙胸带同步采集单导联 ECG (130 Hz) 与三轴加速度 (200 Hz)。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=80, n_recordings=196, total_hours=None,
            duration_basis="not_reported_exact_total (RECORDS=196; 5 exercise tests per patient)",
            fs=130, ch="1 ECG + 3 ACC", formats=["WFDB/CSV"],
            labels=["frailty_Edmonton_scale", "post_open_heart_surgery_rehab", "gait_exercise"],
            has_text=True,
            overlap="独立开源老年心脏术后衰弱康复穿戴库（2.5 GB）。",
        ),
        pn_rec(
            "ecg-spider-clip", caches,
            modalities=["ECG", "EDA", "Resp"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="BITalino 穿戴设备以 100 Hz 采集 57 名蜘蛛恐惧受试者视频暴露实验信号。",
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=57, n_recordings=None, total_hours=None,
            duration_basis="not_reported_exact_total (57 subjects; txt files per subject)",
            fs=100, ch=3, formats=["TXT"],
            labels=["anxiety_spider_exposure", "HRV_biofeedback"],
            has_text=False,
            overlap="独立开源焦虑暴露穿戴 ECG+EDA+Resp 库（1.1 GB）。",
        ),
        pn_rec(
            "qol-stress", caches,
            modalities=["ECG", "EDA", "HR", "Self_Report"],
            sync_level="L2_same_subject_or_session_name",
            sync_notes="Fitbit Charge 6 单次 30 min 会话内 RELAX/STRESS 两阶段 ECG+EDA+问卷。",
            recording_type="short_snapshot", raw_or_processed="preprocessed_declared",
            n_subjects=66, n_recordings=132, total_hours=round(132 * 30 / 3600, 2),
            duration_basis="computed_from_132_x_30s (1.10 h)",
            fs=250, ch=1, formats=["CSV"],
            labels=["RELAX", "STRESS", "PSS-14", "STAI-S"],
            has_text=False,
            overlap="独立开源消费级 Fitbit 压力响应 ECG+EDA 库。",
        ),
        pn_rec(
            "tollet", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=86, n_recordings=149, total_hours=None,
            duration_basis="not_reported_exact_total (149 thigh ECG recs + reference 12-lead)",
            fs=1000, ch="4 differential thigh + 12-lead ref", formats=["WFDB/CSV"],
            labels=["thigh_dry_electrode_invisible_ECG"],
            has_text=False,
            overlap="独立开源马桶圈干电极大腿 ECG 与临床 12 导联对照库。",
        ),
        pn_rec(
            "iafdb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=32, total_hours=None,
            duration_basis="not_reported_exact_total (sample iaf1_afw.hea=154,500/1000Hz=154.5s)",
            fs=1000, ch=8, formats=["WFDB (.dat/.hea)"],
            labels=["endocardial_right_atrium_AF"],
            has_text=False,
            overlap="独立开源心内电生理房颤记录库。",
        ),
        pn_rec(
            "argo", caches,
            modalities=["ECG_12lead", "Intracardiac_EGM", "EA_Map"],
            sync_level="L3_shared_container_or_hardware_clock",
            sync_notes="CARTO 3 标测系统同步采集心内双极/单极 EGM 与体表 12 导联 ECG。",
            recording_type="short_snapshot", raw_or_processed="preprocessed_declared",
            n_subjects=9, n_recordings=1962, total_hours=None,
            duration_basis="not_reported_exact_total (1,962 entries from 9 post-ischemic VT patients)",
            fs=None, ch="12 ECG + unipolar/bipolar EGM", formats=["WFDB (.dat/.hea)", "CSV"],
            labels=["abnormal_ventricular_potentials (AVP)", "RFCA_ablation_map"],
            has_text=True,
            overlap="独立开源心肌缺血后室速导管消融 EGM+12 导联库。",
        ),
        pn_rec(
            "nsr2db", caches,
            recording_type="continuous", raw_or_processed="derivative_declared",
            n_subjects=54, n_recordings=54, total_hours=None,
            duration_basis="RR_interval_annotations_only (hea0: 'nsr001 0 128 0' — NO raw ECG waveforms!)",
            fs=128, ch=0, formats=["WFDB (.atr/.hea)"],
            labels=["NSR_RR_intervals"],
            has_text=False,
            overlap="仅含 RR 间期注释无波形（11.1 MB）；与 nsrdb 同源研究族但不同受试者数量，不计入波形库。",
        ),
        pn_rec(
            "chf2db", caches,
            recording_type="continuous", raw_or_processed="derivative_declared",
            n_subjects=29, n_recordings=29, total_hours=None,
            duration_basis="RR_interval_annotations_only (hea0: 'chf201 0 128 0' — NO raw ECG waveforms!)",
            fs=128, ch=0, formats=["WFDB (.ecg/.hea)"],
            labels=["CHF_RR_intervals"],
            has_text=False,
            overlap="仅含 RR 间期注释无波形（6.4 MB），不计入波形总量。",
        ),
        pn_rec(
            "crisdb", caches,
            recording_type="continuous", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=1543, total_hours=None,
            duration_basis="RR_interval_annotations_only (hea0: 'e001a 0 128 0' — NO raw ECG waveforms!)",
            fs=128, ch=0, formats=["WFDB (.atr/.hea)"],
            labels=["CAST_post_MI_suppression_trial_RR"],
            has_text=False,
            overlap="仅含 RR 间期注释无波形（615.4 MB），独立 CAST 试验子研究，不计入波形库。",
        ),
        pn_rec(
            "mvtdb", caches,
            recording_type="epoched", raw_or_processed="derivative_declared",
            n_subjects=78, n_recordings=270, total_hours=None,
            duration_basis="RR_interval_time_series_only (135 pairs = 270 series from ICDs; NO raw ECG waveforms)",
            fs=None, ch=0, formats=["TXT/RR"],
            labels=["ICD_spontaneous_VT_VF_vs_sinus"],
            has_text=False,
            overlap="仅含 ICD 记录的 RR 间期序列无波形，不计入波形库。",
        ),
        pn_rec(
            "but-pdb", caches,
            recording_type="epoched", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=50, total_hours=round(50 * 2 / 60, 2),
            duration_basis="computed_from_50_x_2min (1.67 h)",
            fs=None, ch=2, formats=["WFDB (.dat/.hea/.pwave)"],
            labels=["5437 expert P-wave annotations", "7638 QRS"],
            has_text=False,
            overlap="派生注释库：50 段 2 min 波形抽取自 mitdb、svdb 与 ltafdb，严禁重复计入。",
        ),
        pn_rec(
            "pwave", caches,
            recording_type="continuous", raw_or_processed="derivative_declared",
            n_subjects=12, n_recordings=12, total_hours=round(12 * 0.5, 2),
            duration_basis="computed_from_12_x_30min (6.0 h)",
            fs=360, ch=2, formats=["WFDB (.dat/.hea/.pwave)"],
            labels=["expert P-wave annotations"],
            has_text=False,
            overlap="派生注释库：12 条波形直接来自 mitdb，严禁重复计入。",
        ),
        pn_rec(
            "nstdb", caches,
            recording_type="continuous", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=15, total_hours=round(15 * 0.5, 2),
            duration_basis="computed_from_15_x_30min (12 mitdb+noise + 3 pure noise recs)",
            fs=360, ch=2, formats=["WFDB (.dat/.hea/.atr)"],
            labels=["baseline_wander", "muscle_artifact", "electrode_motion_noise"],
            has_text=False,
            overlap="派生噪声压力测试库：基于 mitdb 记录 118/119 叠加 3 段实测噪声生成，严禁重复计入（注：qtdb 亦含其部分片段）。",
        ),
        pn_rec(
            "ecg-capable-smartwatches", caches,
            recording_type="short_snapshot", raw_or_processed="phantom_synthetic",
            n_subjects=0, n_recordings=900, total_hours=None,
            duration_basis="simulator_phantom (METRON PS-440 patient simulator measured across Philips TC30 + 4 smartwatches)",
            fs=None, ch=1, formats=["WFDB (.dat/.hea)"],
            labels=["simulator_device_accuracy_benchmark"],
            has_text=False, population="simulator_phantom",
            overlap="【模拟器/体模数据 phantom_synthetic】使用 METRON PS-440 模拟器采集，非真实人类受试者！",
        ),
        pn_rec(
            "mhd-effect-ecg-mri", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=None, n_recordings=53, total_hours=None,
            duration_basis="not_reported_exact_total (53 recs at 1024 Hz inside 1T-7T MRI)",
            fs=1024, ch="3 or 12", formats=["WFDB (.dat/.hea)"],
            labels=["MRI_MHD_effect"],
            has_text=False,
            overlap="独立开源磁流体动力学（MHD）效应特种 ECG 库。",
        ),
        pn_rec(
            "macecgdb", caches,
            recording_type="short_snapshot", raw_or_processed="raw_declared",
            n_subjects=1, n_recordings=27, total_hours=round(27 * 4000 / 500 / 3600, 3),
            duration_basis="computed_from_sample_27_x_8s (sample test01_00s.hea=4,000/500Hz=8s)",
            fs=500, ch=4, formats=["WFDB (.dat/.hea)"],
            labels=["motion_artifact_sparsity"],
            has_text=False,
            overlap="独立开源单受试者运动伪迹短片段库。",
        ),
        pn_rec(
            "cdb", caches,
            recording_type="short_snapshot", raw_or_processed="derivative_declared",
            n_subjects=None, n_recordings=168, total_hours=round(168 * 20.48 / 3600, 2),
            duration_basis="declared_exact (168 × 20.48 s = 0.96 h)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea)"],
            labels=["ECG_compression_test"],
            has_text=False,
            overlap="派生压缩测试库：摘自 MIT-BIH 系列已有记录。",
        ),
        pn_rec(
            "aami-ec13", caches,
            recording_type="short_snapshot", raw_or_processed="phantom_synthetic",
            n_subjects=0, n_recordings=10, total_hours=round(10 * 43081 / 720 / 3600, 3),
            duration_basis="computed_sample_approx (hea0: aami3a 1 720 43081 = ~60s; ANSI/AAMI compliance test waveforms)",
            fs=720, ch=1, formats=["WFDB (.dat/.hea)"],
            labels=["AAMI_EC13_device_compliance_test"],
            has_text=False, population="simulator_phantom",
            overlap="【测试波形/标准基准 phantom_synthetic】仅用于监护仪合规测试，不计入临床队列。",
        ),
        pn_rec(
            "ahadb", caches,
            recording_type="continuous", raw_or_processed="raw_declared",
            n_subjects=2, n_recordings=2, total_hours=round(2 * 2700000 / 250 / 3600, 2),
            duration_basis="computed_sample (0001.hea=2,700,000/250Hz=3.00h)",
            fs=250, ch=2, formats=["WFDB (.dat/.hea)"],
            labels=["excluded_AHA_sample"],
            has_text=False,
            overlap="历史 AHA 剔除样例 2 条，无大规模训练价值。",
        ),
    ])

    # ------------------------------------------------------------------
    # D. 非 PhysioNet 重大公开 ECG 数据库（Zenodo / Figshare / 官方门户 / 学术文献）
    # ------------------------------------------------------------------
    def zbytes_gib(z: dict[str, Any]) -> float:
        return round(sum(f.get("size", 0) for f in z.get("files", [])) / (1024 ** 3), 3)

    def fbytes_gib(fobj: dict[str, Any]) -> float:
        return round((fobj.get("size") or sum(x.get("size", 0) for x in fobj.get("files", []))) / (1024 ** 3), 3)

    z_code15 = ext["code15"]
    z_codetest = ext["code_test"]
    z_sami = ext["samitrop"]
    z_medal = ext["medalcare"]
    z_cpsc19 = ext["cpsc2019"]
    f_codefull = ext["code_full"]
    f_zzu = ext["zzu_vadb"]
    f_pecg = ext["pecg_norm"]
    f_acs = ext["acs_19955"]
    chap_bytes = sum(ext[k].get("size", 0) for k in ["chap_data", "chap_den", "chap_diag", "chap_attr", "chap_cond", "chap_rhy"])

    recs.extend([
        {
            "dataset_id": "code-full",
            "name": "CODE Dataset (Full TNMG Cohort, SciLifeLab)",
            "repository": "SciLifeLab Figshare",
            "version_or_snapshot": "v1",
            "primary_url": "https://figshare.scilifelab.se/articles/dataset/CODE_dataset/15169716",
            "paper_doi_or_url": "https://doi.org/10.1038/s41467-020-15432-4",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联 ECG；附带年龄/性别/随访死亡结局标签（非第二生理波形或自由文本模态）。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": None,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "embargoed_metadata (179.54 GB / 167.21 GiB on SciLifeLab API; exact full count not printed in Figshare description)",
            "storage_gb_declared": fbytes_gib(f_codefull),
            "sampling_rate_hz": 400,
            "channel_count": 12,
            "file_formats": ["WFDB (.dat/.hea)", "CSV"],
            "access_tier": "restricted_application",
            "license": "Restricted Access (SciLifeLab DUA)",
            "clinical_or_task_labels": ["1dAVb", "RBBB", "LBBB", "SB", "AF", "ST", "mortality"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "母库（restricted_application）：CODE-15% 为其 15% 患者分层公开子集，CODE-test 为其独立专家标测试集。Phase 1 立即可用仅 CODE-15% 与 CODE-test！",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"SciLifeLab Figshare API 15169716: size={f_codefull.get('size')} bytes ({fbytes_gib(f_codefull)} GiB), is_confidential={f_codefull.get('is_confidential')}, is_embargoed={f_codefull.get('is_embargoed')}, license='Restricted Access'.",
        },
        {
            "dataset_id": "code-15",
            "name": "CODE-15%: Large-Scale Annotated 12-Lead ECGs",
            "repository": "Zenodo",
            "version_or_snapshot": z_code15["metadata"].get("version", "1.0.0"),
            "primary_url": "https://zenodo.org/records/4916206",
            "paper_doi_or_url": "https://doi.org/10.1038/s41467-021-25351-7",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联 ECG，附带年龄/性别/预测 ECG-age/6 类异常与首检死亡随访列。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": 233770,
            "n_recordings": 345779,
            "total_hours_declared": None,
            "duration_basis": "variable_7s_or_10s_zero_padded_to_4096_at_400Hz (exact ratio of 7s vs 10s not declared in metadata)",
            "storage_gb_declared": zbytes_gib(z_code15),
            "sampling_rate_hz": 400,
            "channel_count": 12,
            "file_formats": ["HDF5 (.hdf5 in .zip)", "CSV"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0",
            "clinical_or_task_labels": ["1dAVb", "RBBB", "LBBB", "SB", "AF", "ST", "normal_ecg", "death", "timey", "nn_predicted_age"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "为 code-full（restricted_application）的 15% 患者公开子集！Phase 1 开源统计计入 code-15，绝不与 code-full 同时相加（二者互斥二选一）。亦为 PhysioNet Challenge 2025 (Chagas) 数据来源之一。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Zenodo API 4916206: '345 779 exams from 233 770 patients... 400 Hz... (N, 4096, 12)... 10s or 7s padded with zeros.' files={len(z_code15['files'])}, total={zbytes_gib(z_code15)} GiB, license=cc-by-4.0.",
        },
        {
            "dataset_id": "code-test",
            "name": "CODE-test: Annotated 12-Lead ECG Test Set",
            "repository": "Zenodo",
            "version_or_snapshot": z_codetest["metadata"].get("version", "v1.0.3"),
            "primary_url": "https://zenodo.org/records/3765780",
            "paper_doi_or_url": "https://doi.org/10.1038/s41467-020-15432-4",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联专家标注测试集。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": 827,
            "n_recordings": 827,
            "total_hours_declared": None,
            "duration_basis": "variable_7s_or_10s_zero_padded_to_4096_at_400Hz",
            "storage_gb_declared": zbytes_gib(z_codetest),
            "sampling_rate_hz": 400,
            "channel_count": 12,
            "file_formats": ["HDF5 (.hdf5 in .zip)", "CSV"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0",
            "clinical_or_task_labels": ["1dAVb", "RBBB", "LBBB", "SB", "AF", "ST (multi-reader gold standard)"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "来自巴西 TNMG/CODE 体系的专家复核测试集，可能与 code-full 重叠，不与 code-full 双算；与 code-15 属独立测试切分（按论文声明）。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Zenodo API 3765780: 'Contain 827 ECG tracings from different patients... (827, 4096, 12)... 400 Hz... 10s or 7s padded.' total={zbytes_gib(z_codetest)} GiB, license=cc-by-4.0.",
        },
        {
            "dataset_id": "sami-trop",
            "name": "SaMi-Trop: 12-Lead ECGs with Age & Mortality (Chagas)",
            "repository": "Zenodo",
            "version_or_snapshot": z_sami["metadata"].get("version", "1.0.0"),
            "primary_url": "https://zenodo.org/records/4905618",
            "paper_doi_or_url": "https://doi.org/10.1038/s41467-021-25351-7",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联 ECG，附带年龄/性别/正常标签/死亡与随访时长。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": 1631,
            "n_recordings": 1631,
            "total_hours_declared": None,
            "duration_basis": "variable_7s_or_10s_zero_padded_to_4096_at_400Hz",
            "storage_gb_declared": zbytes_gib(z_sami),
            "sampling_rate_hz": 400,
            "channel_count": 12,
            "file_formats": ["HDF5 (.hdf5 in .zip)", "CSV"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0",
            "clinical_or_task_labels": ["chronic_Chagas_cardiomyopathy", "normal_ecg", "death", "timey"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "独立巴西 NIH 资助慢性查加斯心肌病前瞻队列（公开首检 1,631 人；原队列 1,959 人）。同时用作 PhysioNet Challenge 2025 (Chagas) 强标签来源之一。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Zenodo API 4905618: 'first ECG exam taken by 1631 patients... (1631, 4096, 12)... 400 Hz... death, timey.' total={zbytes_gib(z_sami)} GiB, license=cc-by-4.0.",
        },
        {
            "dataset_id": "sph-12lead",
            "name": "Shandong Provincial Hospital (SPH) 12-Lead ECG Database",
            "repository": "Figshare",
            "version_or_snapshot": "c.5779802.v1",
            "primary_url": "https://figshare.com/collections/A_large-scale_multi-label_12-lead_electrocardiogram_database_with_standardized_diagnostic_statements/5779802",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-022-01403-5",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联临床 ECG，附带年龄/性别及标准化 AHA/ACC/HRS 编码表。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 24666,
            "n_recordings": 25770,
            "total_hours_declared": None,
            "duration_basis": "variable_10s_to_60s_at_500Hz (exact sum not reported in Figshare description)",
            "storage_gb_declared": round(ext["sph_total_bytes"] / (1024 ** 3), 3),
            "sampling_rate_hz": 500,
            "channel_count": 12,
            "file_formats": ["HDF5/records.tar.gz", "CSV", "PDF"],
            "access_tier": "open_direct",
            "license": "CC0",
            "clinical_or_task_labels": ["44 AHA primary statements", "15 modifiers", "46.04% abnormal", "14.45% multi-label"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "独立中国山东省立医院 CC0 开源 12 导联核心库（2019/08–2020/08），不与 Chapman/Ningbo/CPSC/PTB-XL 重叠。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Figshare Collection 5779802 API: '25770 12-lead clinical ECG records from 24666 patients... 500 Hz... 10 to 60 seconds... 44 primary statements and 15 modifiers.' Total bytes={ext['sph_total_bytes']} ({round(ext['sph_total_bytes']/(1024**3),3)} GiB), license=CC0.",
        },
        {
            "dataset_id": "chapman-shaoxing-figshare",
            "name": "Chapman-Shaoxing 12-Lead ECG (Original Figshare Release)",
            "repository": "Figshare",
            "version_or_snapshot": "v1/v2",
            "primary_url": "https://figshare.com/articles/dataset/ECGData_zip/8361860",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-020-0386-x",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联 ECG（原始版 ECGData.zip + 去噪版 ECGDataDenoised.zip + Diagnostics.xlsx）。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "mixed",
            "n_subjects": None,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "not_reported_in_api_item (note: >10,000 patients in original Zheng 2020 paper; exact count superseded by PhysioNet ecg-arrhythmia 45,152)",
            "storage_gb_declared": round(chap_bytes / (1024 ** 3), 3),
            "sampling_rate_hz": 500,
            "channel_count": 12,
            "file_formats": ["CSV (.zip)", "XLSX"],
            "access_tier": "open_direct",
            "license": "not_reported",
            "clinical_or_task_labels": ["arrhythmia_rhythms", "cardiac_conditions"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "【重复子集预警】为 PhysioNet ecg-arrhythmia (45,152) 与 challenge-2021 的早期子集！严禁与 ecg-arrhythmia/challenge-2021 重复计数。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Figshare API articles 8361860/8378291/8360408/8360405/8360411/8360414: combined bytes={chap_bytes} ({round(chap_bytes/(1024**3),3)} GiB); license=None in API; raw+denoised zips.",
        },
        {
            "dataset_id": "acs-19955-figshare",
            "name": "ACS 19,955 12-Lead ECG Dataset (DSA-Confirmed OMI/STEMI)",
            "repository": "Springer Nature Figshare",
            "version_or_snapshot": "v1",
            "primary_url": "https://springernature.figshare.com/articles/dataset/A_large-scale_12-lead_electrocardiogram_dataset_for_acute_coronary_syndrome_prediction_containing_19_955_ECGs/29925314",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-026-07278-0",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联 ECG，全部患者均接受数字减影血管造影（DSA）确诊标签。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 18909,
            "n_recordings": 19955,
            "total_hours_declared": round(19955 * 10 / 3600, 2),
            "duration_basis": "computed_from_n_x_10s (19,955 × 10 s = 55.43 h)",
            "storage_gb_declared": fbytes_gib(f_acs),
            "sampling_rate_hz": 500,
            "channel_count": 12,
            "file_formats": ["ZIP (ECG_row_data/median_data/CSV)"],
            "access_tier": "open_direct",
            "license": "CC0",
            "clinical_or_task_labels": ["STEMI", "NSTEMI", "unstable_angina", "OMI", "infarction_location"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "【2026-07-09 新发布！】独立开源 CC0 金标准 DSA 确诊急性冠脉综合征/闭塞性心梗 12 导联库（Scientific Data 2026）。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Figshare API 29925314.v1 (2026-07-09): '19,955 ten-second recordings sampled at 500Hz from 18,909 patients—all of whom underwent digital subtraction angiography.' size={fbytes_gib(f_acs)} GiB, license=CC0.",
        },
        {
            "dataset_id": "zzu-vadb",
            "name": "ZZU-VADB: Zhengzhou University Ventricular Arrhythmia 12-Lead ECG DB",
            "repository": "Figshare",
            "version_or_snapshot": "v3",
            "primary_url": "https://figshare.com/articles/dataset/A_publicly_available_12-lead_ECG_database_for_ventricular_arrhythmia_research_covering_11_467_records/33942946",
            "paper_doi_or_url": "https://doi.org/10.6084/m9.figshare.33942946.v3",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联 ECG；附带标准化诊断编码映射表（SCP/AHA/CHN）、置信度关键词与 SQI（不含自由文本报告，归 L0）。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 4345,
            "n_recordings": 11467,
            "total_hours_declared": None,
            "duration_basis": "not_reported_in_api_abstract (11,467 12-lead recs from Jan 2015–Dec 2025)",
            "storage_gb_declared": fbytes_gib(f_zzu),
            "sampling_rate_hz": None,
            "channel_count": 12,
            "file_formats": ["ZIP (XML/CSV)", "CSV", "Python"],
            "access_tier": "open_direct",
            "license": "not_reported",
            "clinical_or_task_labels": ["6 ventricular superclasses", "44 subclasses", "6,623 V+ / 4,844 V-", "SCP/AHA/CHN", "SQI"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "【2026-12-11 新发布！】独立郑州大学第一附属医院室性心律失常专项 12 导联库。注意 API 显示 license 为 null，商用前须核实作者授权。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Figshare API 33942946.v3 (2026-12-11): '11,467 12-lead ECG recordings from 4,345 patients, First Affiliated Hospital of Zhengzhou University (2015–2025)... 6,623 ventricular-positive... 6 superclasses and 44 subclasses.' size={fbytes_gib(f_zzu)} GiB, license=None.",
        },
        {
            "dataset_id": "pecg-norm",
            "name": "pECG-Norm: Standardized Pediatric Normal ECG Dataset",
            "repository": "Figshare / pecg.nbscn.org",
            "version_or_snapshot": "v4",
            "primary_url": "https://figshare.com/articles/dataset/_b_pECG-Norm_A_Large-Scale_Standardized_Pediatric_Normal_Electrocardiogram_Dataset_b_/31922949",
            "paper_doi_or_url": "https://doi.org/10.6084/m9.figshare.31922949.v4",
            "primary_modality": "ECG",
            "modalities_present": ["ECG_Metadata_Only_on_Figshare"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态儿童正常 12 导联 ECG；注意 Figshare 仅含 NORM.csv (13.96 MB)，原始波形须至 pecg.nbscn.org 申请。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": None,
            "n_recordings": 58672,
            "total_hours_declared": round(58672 * 10 / 3600, 2),
            "duration_basis": "computed_from_n_x_10s (58,672 × 10 s = 162.98 h; RAW WAVEFORMS REQUIRE APPLICATION!)",
            "storage_gb_declared": fbytes_gib(f_pecg),
            "sampling_rate_hz": 500,
            "channel_count": 12,
            "file_formats": ["CSV (NORM.csv only on Figshare)"],
            "access_tier": "restricted_application",
            "license": "not_reported",
            "clinical_or_task_labels": ["pediatric_normal_baseline_0_6y"],
            "has_diagnostic_text": False,
            "population_species": "human_pediatric",
            "overlap_or_dedup_notes": "独立浙大儿院 0–6 岁儿童正常 12 导联队列（2026-09-16）。重要区分：Figshare 仅公开 13.96 MB 清单，原始波形须单独申请，勿误标 open_direct！",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Figshare API 31922949.v4 (2026-09-16): '58,672 standardized 12-lead ECG recordings, each 10 s, 500 Hz, children aged 0-6 years... Please apply the rawdata at http://pecg.nbscn.org.' Figshare file NORM.csv only ({fbytes_gib(f_pecg)} GiB).",
        },
        {
            "dataset_id": "medalcare-xl",
            "name": "MedalCare-XL: Synthetic 12-Lead ECGs",
            "repository": "Zenodo",
            "version_or_snapshot": z_medal["metadata"].get("version", "v1.3"),
            "primary_url": "https://zenodo.org/records/8068944",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-023-02416-4",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态多尺度电生理机理仿真合成 12 导联 ECG。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "phantom_synthetic",
            "n_subjects": 0,
            "n_recordings": 16900,
            "total_hours_declared": round(16900 * 10 / 3600, 2),
            "duration_basis": "computed_from_n_x_10s (16,900 × 10 s = 46.94 h; SYNTHETIC VIRTUAL COHORT!)",
            "storage_gb_declared": zbytes_gib(z_medal),
            "sampling_rate_hz": 500,
            "channel_count": 12,
            "file_formats": ["CSV (.zip)", "PDF"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0",
            "clinical_or_task_labels": ["sinus", "MI (6 subclasses)", "LBBB", "RBBB", "avblock", "fam", "iab", "lae"],
            "has_diagnostic_text": False,
            "population_species": "synthetic_virtual",
            "overlap_or_dedup_notes": "【合成数据 phantom_synthetic】机理仿真虚拟队列，含真值参数标签，严禁混入真实临床患者总量或直接用于宣称真实队列性能！",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Zenodo API 8068944 (v1.3): '16,900 12 lead ECGs based on multi-scale electrophysiological simulations... 10 seconds length... 500Hz... CSV.' total={zbytes_gib(z_medal)} GiB, license=cc-by-4.0.",
        },
        {
            "dataset_id": "cpsc-2018",
            "name": "CPSC 2018 (1st China Physiological Signal Challenge 12-Lead ECG)",
            "repository": "ICBEB / PhysioNet Challenge 2020-2021 mirror",
            "version_or_snapshot": "2018 (incl. Extra in CinC 2020/2021)",
            "primary_url": "https://physionet.org/content/challenge-2020/1.0.2/",
            "paper_doi_or_url": "https://doi.org/10.1088/1361-6579/abc960",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态 12 导联 ECG；原 2018.icbeb.org 站点不稳定，现权威开放分发通过 PhysioNet Challenge 2020/2021 子目录 cpsc_2018/ 与 cpsc_2018_extra/。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": None,
            "n_recordings": 10330,
            "total_hours_declared": None,
            "duration_basis": "variable_6s_to_60s_at_500Hz (6,877 CPSC + 3,453 CPSC-Extra = 10,330 public via challenge-2020/2021)",
            "storage_gb_declared": None,
            "sampling_rate_hz": 500,
            "channel_count": 12,
            "file_formats": ["WFDB (.hea/.mat)"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0",
            "clinical_or_task_labels": ["N", "AF", "I-AVB", "LBBB", "RBBB", "PAC", "PVC", "STD", "STE"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "【已内嵌于超集】6,877 训练 + 3,453 Extra 全部包含在 challenge-2020/2021 中！严禁重复计入。",
            "verification_status": "primary_page_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": "PhysioNet challenge-2020 v1.0.2 live page: 'CPSC Database (6,877: male 3,699, female 3,178) and CPSC-Extra Database (3,453: male 1,843, female 1,610)... 6 s to 60 s... 500 Hz.' (Original icbeb.org unreachable.)",
        },
        {
            "dataset_id": "cpsc-2019",
            "name": "CPSC 2019 Challenge Training Set (Single-Lead QRS Mirror)",
            "repository": "Zenodo (torch_ecg verbatim mirror)",
            "version_or_snapshot": "2019-train (mirror 2026-10-06)",
            "primary_url": "https://zenodo.org/records/23179391",
            "paper_doi_or_url": "https://doi.org/10.5281/zenodo.23179391",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态单导联 QRS R 峰定位基准，因原站点 2019.icbeb.org 失联由 Zenodo 原样镜像。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": None,
            "n_recordings": 2000,
            "total_hours_declared": round(2000 * 10 / 3600, 2),
            "duration_basis": "computed_from_n_x_10s (2,000 × 10 s = 5.56 h)",
            "storage_gb_declared": zbytes_gib(z_cpsc19),
            "sampling_rate_hz": 500,
            "channel_count": 1,
            "file_formats": ["MATLAB (.mat in .zip)"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0",
            "clinical_or_task_labels": ["R_peak_QRS_detection", "heart_rate_estimation"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "独立第 2 届 CPSC 2019 训练集（原官网已不可达，Zenodo 镜像长期可复现）。",
            "verification_status": "api_tree_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": f"Zenodo API 23179391 (2026-10-06): '2,000 single-lead ECG recordings... 10 seconds long, sampled at 500 Hz... official R-peak reference annotations... official challenge website no longer reachable.' size={zbytes_gib(z_cpsc19)} GiB, license=cc-by-4.0.",
        },
        {
            "dataset_id": "cpsc-2020",
            "name": "CPSC 2020 (3rd China Physiological Signal Challenge Wearable Long-term ECG)",
            "repository": "ICBEB / GitHub community mirror (DeepPSP/torch_ecg)",
            "version_or_snapshot": "2020-train",
            "primary_url": "https://github.com/DeepPSP/cpsc2020",
            "paper_doi_or_url": "https://github.com/DeepPSP/torch_ecg/blob/master/torch_ecg/databases/cpsc_databases/cpsc2020.py",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态穿戴长程 24h 单导联 ECG（原 icbeb.org 失联，信息核自 DeepPSP/torch_ecg 权威加载器文档）。",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 10,
            "n_recordings": 10,
            "total_hours_declared": None,
            "duration_basis": "approx_10_x_24h_from_torch_ecg_doc (exact A09/A10 tail truncated in probe; A01-A08 range 22.83-25.89 h)",
            "storage_gb_declared": None,
            "sampling_rate_hz": 400,
            "channel_count": 1,
            "file_formats": ["MATLAB v5 (.mat)"],
            "access_tier": "open_registration",
            "license": "not_reported",
            "clinical_or_task_labels": ["PVC", "SPB", "AF_patients (3/10)"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "独立穿戴长程单导联早搏库；因原官方下载页失联且无稳定 Zenodo 官方 DOI，标记 paper_only_needs_portal_check。",
            "verification_status": "paper_only_needs_portal_check",
            "verified_utc": now_utc,
            "evidence_excerpt": "DeepPSP/torch_ecg cpsc2020.py live raw fetch: 'training data consists of 10 single-lead ECG recordings collected from arrhythmia patients, each... last for about 24 hours... sampling frequency = 400 Hz... v5 .mat files.'",
        },
        {
            "dataset_id": "tianchi-hefei-ecg",
            "name": "TianChi Hefei High-Tech Cup ECG Dataset (合肥高新杯心电异常事件预测)",
            "repository": "Aliyun TianChi",
            "version_or_snapshot": "Dataset 74929 / Competition 231754",
            "primary_url": "https://tianchi.aliyun.com/dataset/74929",
            "paper_doi_or_url": "https://github.com/hzzhangqf0558/ECG_Nets",
            "primary_modality": "ECG",
            "modalities_present": ["ECG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "单模态多导联 ECG；官网页面为 JS SPA 未直接返回数据字段，数量仅据开源参赛仓库说明待门户登录后二次核验。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "unknown",
            "n_subjects": None,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "not_verified_on_official_portal (GitHub README hzzhangqf0558/ECG_Nets mentions A=24,106 8-lead + B=20,036; official TianChi SPA requires login/JS)",
            "storage_gb_declared": None,
            "sampling_rate_hz": None,
            "channel_count": 8,
            "file_formats": ["TXT (per community repos)"],
            "access_tier": "open_registration",
            "license": "not_reported",
            "clinical_or_task_labels": ["multi-label_arrhythmia_abnormality"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "需阿里云天池注册登录核验官方条款与是否允许再分发；因官方 SPA 未直接暴露明细，严守零幻觉口径保留 n_recordings=null 并标 paper_only_needs_portal_check。",
            "verification_status": "paper_only_needs_portal_check",
            "verified_utc": now_utc,
            "evidence_excerpt": "tianchi.aliyun.com/dataset/74929 returned SPA shell (HTTP 200, 4482 B); GitHub hzzhangqf0558/ECG_Nets README reports 'dataset A consists of 24106 ECGs, 8 leading records (I,II,V1-V6)... dataset B consists of 20036 ECGs'.",
        },
        {
            "dataset_id": "ecg-view-ii",
            "name": "ECG-ViEW II: Electrocardiogram Vigilance with Electronic data Warehouse II",
            "repository": "Ajou University ABMI (ecgview.org)",
            "version_or_snapshot": "II (1994–2013)",
            "primary_url": "http://www.ecgview.org/",
            "paper_doi_or_url": "https://doi.org/10.1371/journal.pone.0176222",
            "primary_modality": "ECG",
            "modalities_present": ["ECG_Numeric_Parameters_Only", "Diagnoses", "Prescriptions", "Labs"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_notes": None,  # removed below — use sync_evidence_notes!
            "sync_evidence_notes": "纵向 19 年 EHR 库，将心电数值参数（RR/PR/QRS/QT/QTc/轴）与诊断、处方、化验关联（注意：无原始波形！）。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "derivative_declared",
            "n_subjects": 461178,
            "n_recordings": 979273,
            "total_hours_declared": None,
            "duration_basis": "tabular_numeric_parameters_only (NO raw ECG waveforms!)",
            "storage_gb_declared": None,
            "sampling_rate_hz": None,
            "channel_count": None,
            "file_formats": ["CSV/DB_Table (via request)"],
            "access_tier": "restricted_application",
            "license": "Academic non-commercial agreement (form submission required)",
            "clinical_or_task_labels": ["drug_proarrhythmic_QTc", "diagnoses (~7.7M)", "prescriptions (~49M)", "labs (~3.8M)", "Charlson_index"],
            "has_diagnostic_text": False,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "【仅数值参数无原始波形！】独立韩国单中心 19 年药物警戒库（restricted_application），供临床表型/QT 关联参考，不计入波形预训练规模。",
            "verification_status": "primary_page_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": "Live ecgview.org + PubMed PMID 28437484 (PLoS One 2017): '979,273 electrocardiograms from 461,178 patients over a 19-year study period... numeric parameter data... RR, PR, QRS, QT, QTc, P/QRS/T axis... NO raw waveforms.'",
        },
        {
            "dataset_id": "ukb-ecg-20205",
            "name": "UK Biobank 12-Lead ECG at Rest (Data-Field 20205)",
            "repository": "UK Biobank Showcase",
            "version_or_snapshot": "Sep 2025 Showcase",
            "primary_url": "https://biobank.ndph.ox.ac.uk/showcase/field.cgi?id=20205",
            "paper_doi_or_url": "https://biobank.ndph.ox.ac.uk/showcase/label.cgi?id=104",
            "primary_modality": "ECG",
            "modalities_present": ["ECG", "Biobank_EHR_Genetics_Imaging"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "同一受试者成像访视（Instance 2/3）采集 XML 12 导联静息 ECG，可按 eid 链接全基因组、MRI、电子病历与代谢表型（仅限获批项目，不可外传）。",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 95069,
            "n_recordings": 109480,
            "total_hours_declared": round(109480 * 10 / 3600, 2),
            "duration_basis": "computed_from_109480_items_x_10s (Sep 2025 UKB Showcase: Instance 2=91,955 + Instance 3=17,518 + others = 109,480 bulk items; standard Cardiosoft 10s)",
            "storage_gb_declared": None,
            "sampling_rate_hz": None,
            "channel_count": 12,
            "file_formats": ["XML (GE Cardiosoft bulk)"],
            "access_tier": "restricted_application",
            "license": "UK Biobank Material Transfer Agreement (paid institutional application)",
            "clinical_or_task_labels": ["automated_diagnoses (Field 12653)", "intervals (22330-22338)", "population_epidemiology_genetics"],
            "has_diagnostic_text": True,
            "population_species": "human_adult",
            "overlap_or_dedup_notes": "【仅作长期参考，非 Phase 1 立即可用！】UK Biobank 须机构课题审批与费用（restricted_application），严禁计入 Phase 1 公开直取规模。",
            "verification_status": "primary_page_verified",
            "verified_utc": now_utc,
            "evidence_excerpt": "Live UK Biobank Showcase Field 20205 (Version Sep 2025): 'Participants 95,069... Item count 109,480... Instance 2: 91,955; Instance 3: 17,518... XML formatted records containing the lead-traces and some ancillary reporting data.'",
        },
    ])

    # Remove accidental helper key if present
    for r in recs:
        r.pop("sync_notes", None)

    return recs


def validate_records(records: list[dict[str, Any]], pn_parsed: dict[str, Any] | None = None) -> list[str]:
    """Strict schema, enum, arithmetic, access-tier, and scientific-honesty validator."""
    errors: list[str] = []
    seen_ids: set[str] = set()

    if not records:
        errors.append("EMPTY_RECORD_LIST")
        return errors

    for idx, rec in enumerate(records):
        rid = rec.get("dataset_id", f"<row_{idx}>")
        # 1. Exact 30 keys
        keys = list(rec.keys())
        missing = [k for k in SCHEMA_FIELDS if k not in rec]
        extra = [k for k in keys if k not in SCHEMA_FIELDS]
        if missing:
            errors.append(f"{rid}: MISSING_FIELDS {missing}")
        if extra:
            errors.append(f"{rid}: EXTRA_FIELDS {extra}")

        # 2. Unique ID
        if rid in seen_ids:
            errors.append(f"{rid}: DUPLICATE_DATASET_ID")
        seen_ids.add(rid)

        # 3. Primary modality
        if rec.get("primary_modality") != "ECG":
            errors.append(f"{rid}: BAD_PRIMARY_MODALITY={rec.get('primary_modality')}")

        # 4. Enums
        if rec.get("sync_evidence_level") not in VALID_SYNC:
            errors.append(f"{rid}: BAD_SYNC_LEVEL={rec.get('sync_evidence_level')}")
        if rec.get("sync_evidence_level") == "L4_waveform_verified_sync":
            errors.append(f"{rid}: FORBIDDEN_L4_WITHOUT_WAVEFORM_INSPECTION")
        if rec.get("recording_type") not in VALID_REC_TYPE:
            errors.append(f"{rid}: BAD_RECORDING_TYPE={rec.get('recording_type')}")
        if rec.get("raw_or_processed") not in VALID_RAW_PROC:
            errors.append(f"{rid}: BAD_RAW_OR_PROCESSED={rec.get('raw_or_processed')}")
        if rec.get("access_tier") not in VALID_ACCESS:
            errors.append(f"{rid}: BAD_ACCESS_TIER={rec.get('access_tier')}")
        if rec.get("verification_status") not in VALID_STATUS:
            errors.append(f"{rid}: BAD_VERIFICATION_STATUS={rec.get('verification_status')}")

        # 5. Types & multimodal consistency
        mods = rec.get("modalities_present")
        if not isinstance(mods, list) or not mods:
            errors.append(f"{rid}: BAD_MODALITIES_PRESENT")
        else:
            expected_mm = len(mods) > 1
            if rec.get("is_multimodal") is not expected_mm:
                errors.append(f"{rid}: IS_MULTIMODAL_MISMATCH (is_multimodal={rec.get('is_multimodal')}, len={len(mods)})")
            if not expected_mm and rec.get("sync_evidence_level") != "L0_single_modality":
                errors.append(f"{rid}: SINGLE_MODALITY_MUST_BE_L0")
            if expected_mm and rec.get("sync_evidence_level") == "L0_single_modality":
                errors.append(f"{rid}: MULTIMODAL_CANNOT_BE_L0")

        for list_col in ("file_formats", "clinical_or_task_labels"):
            if not isinstance(rec.get(list_col), list):
                errors.append(f"{rid}: {list_col}_NOT_LIST")
        for bool_col in ("is_multimodal", "has_diagnostic_text"):
            if not isinstance(rec.get(bool_col), bool):
                errors.append(f"{rid}: {bool_col}_NOT_BOOL")

        # 6. Required non-empty provenance strings
        for str_col in ("name", "repository", "primary_url", "verified_utc", "evidence_excerpt", "overlap_or_dedup_notes", "duration_basis", "license"):
            v = rec.get(str_col)
            if not isinstance(v, str) or not v.strip():
                errors.append(f"{rid}: EMPTY_{str_col.upper()}")

        if not str(rec.get("primary_url", "")).startswith(("http://", "https://")):
            errors.append(f"{rid}: INVALID_PRIMARY_URL")

        # 7. Numeric sanity
        for num_col in ("n_subjects", "n_recordings", "total_hours_declared", "storage_gb_declared"):
            v = rec.get(num_col)
            if v is not None:
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    errors.append(f"{rid}: {num_col.upper()}_BAD_TYPE={type(v).__name__}")
                elif v < 0:
                    errors.append(f"{rid}: {num_col.upper()}_NEGATIVE={v}")

        # 8. Synthetic/phantom guard
        if rec.get("raw_or_processed") == "phantom_synthetic":
            pop = str(rec.get("population_species", ""))
            if "human" in pop.lower():
                errors.append(f"{rid}: SYNTHETIC_MISLABELED_AS_HUMAN ({pop})")

        # 9. Cross-check PhysioNet live access_badge against access_tier (no credentialed/restricted passed off as open_direct!)
        if pn_parsed and rec.get("repository") == "PhysioNet" and rid in pn_parsed:
            badge = (pn_parsed[rid].get("access_badge") or "").lower()
            tier = rec.get("access_tier")
            if "credentialed" in badge and tier != "credentialed_dua":
                errors.append(f"{rid}: ACCESS_TIER_MISMATCH (live='Credentialed Access', claimed='{tier}')")
            if "restricted" in badge and tier != "open_registration":
                errors.append(f"{rid}: ACCESS_TIER_MISMATCH (live='Restricted Access', claimed='{tier}')")
            if "open access" in badge and tier != "open_direct":
                errors.append(f"{rid}: ACCESS_TIER_MISMATCH (live='Open Access', claimed='{tier}')")

    return errors


def compute_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_access = dict(sorted(Counter(r["access_tier"] for r in records).items()))
    by_repo = dict(sorted(Counter(r["repository"] for r in records).items()))
    by_rec_type = dict(sorted(Counter(r["recording_type"] for r in records).items()))
    by_raw_proc = dict(sorted(Counter(r["raw_or_processed"] for r in records).items()))
    by_sync = dict(sorted(Counter(r["sync_evidence_level"] for r in records).items()))
    by_status = dict(sorted(Counter(r["verification_status"] for r in records).items()))

    n_multimodal = sum(1 for r in records if r["is_multimodal"])
    n_diag_text = sum(1 for r in records if r["has_diagnostic_text"])
    n_synthetic = sum(1 for r in records if r["raw_or_processed"] == "phantom_synthetic")

    # Separate real unique primary waveform corpora (excluding supersets, derived, synthetic, metadata-only, RR-only)
    unique_real_wave = [
        r for r in records
        if r["dataset_id"] not in NON_UNIQUE_SUPERSET_OR_DERIVED
        and r["dataset_id"] not in NO_WAVEFORM_OR_LINKED_ONLY
        and r["raw_or_processed"] != "phantom_synthetic"
    ]
    # Phase-1 open_direct unique view: include code-15 and code-test (since restricted code-full is not in open_direct)
    open_unique_real = [
        r for r in records
        if r["access_tier"] == "open_direct"
        and (r["dataset_id"] not in NON_UNIQUE_SUPERSET_OR_DERIVED or r["dataset_id"] in OPEN_DIRECT_UNIQUE_OVERRIDES)
        and r["dataset_id"] not in NO_WAVEFORM_OR_LINKED_ONLY
        and r["raw_or_processed"] != "phantom_synthetic"
    ]
    open_unique_short = [r for r in open_unique_real if r["recording_type"] == "short_snapshot"]
    open_unique_cont = [r for r in open_unique_real if r["recording_type"] == "continuous"]
    open_unique_other = [r for r in open_unique_real if r["recording_type"] not in ("short_snapshot", "continuous")]
    open_reg_unique_real = [r for r in unique_real_wave if r["access_tier"] == "open_registration"]
    cred_unique_real = [r for r in unique_real_wave if r["access_tier"] == "credentialed_dua"]
    restr_unique_real = [r for r in unique_real_wave if r["access_tier"] == "restricted_application"]

    def sum_field(items: list[dict[str, Any]], key: str) -> float:
        return round(sum(float(x[key]) for x in items if isinstance(x.get(key), (int, float))), 2)

    raw_gb_sum = sum_field(records, "storage_gb_declared")
    unique_open_gb = sum_field(open_unique_real, "storage_gb_declared")
    unique_open_hours = sum_field(open_unique_real, "total_hours_declared")
    unique_open_recs = int(sum(x["n_recordings"] for x in open_unique_real if isinstance(x.get("n_recordings"), int)))
    unique_open_subj = int(sum(x["n_subjects"] for x in open_unique_real if isinstance(x.get("n_subjects"), int)))

    open_short_recs = int(sum(x["n_recordings"] for x in open_unique_short if isinstance(x.get("n_recordings"), int)))
    open_short_subj = int(sum(x["n_subjects"] for x in open_unique_short if isinstance(x.get("n_subjects"), int)))
    open_short_gb = sum_field(open_unique_short, "storage_gb_declared")
    open_short_hours = sum_field(open_unique_short, "total_hours_declared")

    open_cont_recs = int(sum(x["n_recordings"] for x in open_unique_cont if isinstance(x.get("n_recordings"), int)))
    open_cont_subj = int(sum(x["n_subjects"] for x in open_unique_cont if isinstance(x.get("n_subjects"), int)))
    open_cont_gb = sum_field(open_unique_cont, "storage_gb_declared")
    open_cont_hours = sum_field(open_unique_cont, "total_hours_declared")

    open_other_recs = int(sum(x["n_recordings"] for x in open_unique_other if isinstance(x.get("n_recordings"), int)))
    open_other_subj = int(sum(x["n_subjects"] for x in open_unique_other if isinstance(x.get("n_subjects"), int)))
    open_other_gb = sum_field(open_unique_other, "storage_gb_declared")
    open_other_hours = sum_field(open_unique_other, "total_hours_declared")

    # Arithmetic partition invariants
    assert len(open_unique_short) + len(open_unique_cont) + len(open_unique_other) == len(open_unique_real)
    assert open_short_recs + open_cont_recs + open_other_recs == unique_open_recs
    assert open_short_subj + open_cont_subj + open_other_subj == unique_open_subj
    assert abs((open_short_gb + open_cont_gb + open_other_gb) - unique_open_gb) < 0.05
    assert abs((open_short_hours + open_cont_hours + open_other_hours) - unique_open_hours) < 0.05

    cred_recs = int(sum(x["n_recordings"] for x in cred_unique_real if isinstance(x.get("n_recordings"), int)))
    cred_subj = int(sum(x["n_subjects"] for x in cred_unique_real if isinstance(x.get("n_subjects"), int)))

    # Add Georgia G12EC (10,344) + CPSC-Extra (3,453) only note (not double-counted inside challenge-2021)
    cinc_incremental_recs = 10344 + 3453

    return {
        "total_datasets": len(records),
        "by_access_tier": by_access,
        "by_repository": by_repo,
        "by_recording_type": by_rec_type,
        "by_raw_or_processed": by_raw_proc,
        "by_sync_evidence_level": by_sync,
        "by_verification_status": by_status,
        "multimodal_datasets": n_multimodal,
        "single_modality_datasets": len(records) - n_multimodal,
        "has_diagnostic_text_datasets": n_diag_text,
        "synthetic_phantom_datasets": n_synthetic,
        "raw_storage_gb_sum_with_overlaps": raw_gb_sum,
        "unique_real_waveform_datasets_all_tiers": len(unique_real_wave),
        "open_unique_real_count": len(open_unique_real),
        "open_unique_real_storage_gb": unique_open_gb,
        "open_unique_real_declared_hours_known_only": unique_open_hours,
        "open_unique_real_recordings_known_only": unique_open_recs,
        "open_unique_real_subjects_known_only": unique_open_subj,
        "open_unique_short_count": len(open_unique_short),
        "open_unique_short_recordings": open_short_recs,
        "open_unique_short_subjects": open_short_subj,
        "open_unique_short_gb": open_short_gb,
        "open_unique_short_hours_known_only": open_short_hours,
        "open_unique_cont_count": len(open_unique_cont),
        "open_unique_cont_recordings": open_cont_recs,
        "open_unique_cont_subjects": open_cont_subj,
        "open_unique_cont_gb": open_cont_gb,
        "open_unique_cont_hours_known_only": open_cont_hours,
        "open_unique_other_count": len(open_unique_other),
        "open_unique_other_recordings": open_other_recs,
        "open_unique_other_subjects": open_other_subj,
        "open_unique_other_gb": open_other_gb,
        "open_unique_other_hours_known_only": open_other_hours,
        "credentialed_unique_real_count": len(cred_unique_real),
        "credentialed_unique_real_recordings": cred_recs,
        "credentialed_unique_real_subjects": cred_subj,
        "open_reg_unique_real_count": len(open_reg_unique_real),
        "restricted_unique_real_count": len(restr_unique_real),
        "cinc_2020_2021_incremental_unique_records_note": cinc_incremental_recs,
    }


def write_outputs(records: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    # 1. JSONL (UTF-8 no BOM)
    with JSONL_PATH.open("w", encoding="utf-8", newline="\n") as f:
        for r in records:
            ordered = {k: r[k] for k in SCHEMA_FIELDS}
            f.write(json.dumps(ordered, ensure_ascii=False) + "\n")

    # 2. TSV (UTF-8 no BOM, lists joined by "; ")
    with TSV_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SCHEMA_FIELDS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        for r in records:
            row = {}
            for k in SCHEMA_FIELDS:
                v = r[k]
                if isinstance(v, list):
                    row[k] = "; ".join(str(x) for x in v)
                elif v is None:
                    row[k] = ""
                elif isinstance(v, bool):
                    row[k] = "true" if v else "false"
                else:
                    row[k] = str(v).replace("\t", " ").replace("\r", " ").replace("\n", " ")
            w.writerow(row)

    # 3. Summary stats JSON
    STATS_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 4. Professor-grade Chinese Markdown report
    render_markdown(records, summary)


def fmt_num(v: Any) -> str:
    if v is None or v == "":
        return "未报告"
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return str(v)


def fmt_access(tier: str) -> str:
    return {
        "open_direct": "开放直取 (`open_direct`)",
        "open_registration": "注册即取 (`open_registration`)",
        "credentialed_dua": "持证+DUA (`credentialed_dua`)",
        "restricted_application": "审批受限 (`restricted_application`)",
    }.get(tier, tier)


def md_table_rows(items: list[dict[str, Any]]) -> str:
    out = [
        "| ID | 数据集名称 | 仓库/版本 | 权限档位 | 类型/形态 | 受试者 | 记录数 | 声明时长(h) | 体积(GiB) | 采样率(Hz) | 通道 | 文本报告 | 许可 | 去重/核验注记 |",
        "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | :---: | --- | --- |",
    ]
    for r in items:
        link_name = f"[{r['name'][:52]}]({r['primary_url']})"
        txt_flag = "是" if r["has_diagnostic_text"] else "否"
        dedup_short = r["overlap_or_dedup_notes"][:68].replace("|", "/")
        if len(r["overlap_or_dedup_notes"]) > 68:
            dedup_short += "…"
        lic_short = r["license"][:48].replace("|", "/")
        out.append(
            f"| `{r['dataset_id']}` | {link_name} | {r['repository']}<br>`{r['version_or_snapshot']}` | "
            f"{fmt_access(r['access_tier'])} | `{r['recording_type']}`<br>`{r['raw_or_processed']}` | "
            f"{fmt_num(r['n_subjects'])} | {fmt_num(r['n_recordings'])} | {fmt_num(r['total_hours_declared'])} | "
            f"{fmt_num(r['storage_gb_declared'])} | {r['sampling_rate_hz'] if r['sampling_rate_hz'] is not None else '未报告'} | "
            f"{r['channel_count'] if r['channel_count'] is not None else '未报告'} | {txt_flag} | {lic_short} | {dedup_short} |"
        )
    return "\n".join(out)


def render_markdown(records: list[dict[str, Any]], s: dict[str, Any]) -> None:
    short_grp = [
        r for r in records
        if r["recording_type"] == "short_snapshot"
        and r["raw_or_processed"] != "phantom_synthetic"
        and r["dataset_id"] not in NO_WAVEFORM_OR_LINKED_ONLY
    ]
    cont_grp = [
        r for r in records
        if r["recording_type"] in ("continuous", "mixed")
        and r["raw_or_processed"] != "phantom_synthetic"
        and r["dataset_id"] not in NO_WAVEFORM_OR_LINKED_ONLY
    ]
    special_grp = [
        r for r in records
        if r["raw_or_processed"] == "phantom_synthetic"
        or r["dataset_id"] in NO_WAVEFORM_OR_LINKED_ONLY
        or r["recording_type"] in ("epoched", "unknown")
    ]
    # Ensure partition table covers every record exactly once in full appendix
    diag_grp = [r for r in records if r["has_diagnostic_text"]]
    cred_restr_grp = [r for r in records if r["access_tier"] in ("open_registration", "credentialed_dua", "restricted_application")]

    ic_h = next(r["total_hours_declared"] for r in records if r["dataset_id"] == "icentia11k-continuous-ecg")
    cred_h_text = f"{s['credentialed_unique_real_recordings']:,}"
    lines = [
        "# MultiBioSignal｜ECG（心电）公开数据集调研报告",
        "",
        f"> **实时核验日期**：2026-12-22（UTC 抓取时间戳见 JSONL `verified_utc`）  ",
        f"> **覆盖范围**：PhysioNet 官方目录全量扫描（`478` 个库，筛选 `106` 个 ECG 相关库及挑战赛）+ Zenodo / Figshare / SciLifeLab / BDSP / AWS Open Data / UK Biobank / ECG-ViEW II / 阿里云天池 / PubMed 实时元数据核验。  ",
        f"> **红线声明**：全程零波形批量下载、零模型训练、零 LLM 记忆臆测。所有字段均直接取自官方页面/API/WFDB `.hea` 头文件；未公开或未在原始页面披露的指标一律写 `null` / `未报告`。体积统一按 **二进制 GiB（PhysioNet 页面口径，`1 TB = 1024 GiB`）** 换算。",
        "",
        "---",
        "",
        "## 一、执行摘要与核心结论",
        "",
        f"本次共实测盘点 **{s['total_datasets']}** 个 ECG 数据集/派生资源（`open_direct`: **{s['by_access_tier'].get('open_direct', 0)}**，`open_registration`: **{s['by_access_tier'].get('open_registration', 0)}**，`credentialed_dua`: **{s['by_access_tier'].get('credentialed_dua', 0)}**，`restricted_application`: **{s['by_access_tier'].get('restricted_application', 0)}**）。",
        "",
        "### 核心发现（直接回应三大核心研究问题）",
        "",
        f"1. **Phase 1 立即可下载、去重后的真实波形开放直取规模（`open_direct`，不含超集/派生/合成/纯RR/纯表；注：因 `code-full` 属受限审批，Phase 1 开放口径纳入其公开子集 `code-15` 与 `code-test`）**：共 **{s['open_unique_real_count']}** 个独立直取库，已知申报存储约 **{s['open_unique_real_storage_gb']:,.2f} GiB**（含 `mimic3wdb` 6.7 TB 与 `icentia11k-continuous-ecg` 1.1 TB 未压缩；其余中小库多在 MB–tens of GB）。",
        f"   - **短时 10–60 s 临床 12 导联/单导联快照（`short_snapshot`）**：**{s['open_unique_short_count']}** 个独立直取库，已知合计至少 **{s['open_unique_short_recordings']:,}** 条记录（注：`challenge-2020/2021` 中相对单库另有 **+{s['cinc_2020_2021_incremental_unique_records_note']:,}** 条增量唯一快照：Georgia `10,344` + CPSC-Extra `3,453`）。主力为 **`mimic-iv-ecg`**（约 800,000 条，90.4 GiB，**现为 PhysioNet Open Access 直取！**）、**`code-15`**（345,779 条，43.12 GiB）、**`ecg-arrhythmia`**（45,152 条，5.1 GiB）、**`sph-12lead`**（25,770 条，CC0）、**`ptb-xl`**（21,799 条）、**`acs-19955-figshare`**（2026-07 新发布，DSA 确诊 OMI/ACS，19,955 条，CC0）、**`zzu-vadb`**（2026-12-11 新发布，室性心律失常 11,467 条）。",
        f"   - **长程连续 Holter / ICU / 穿戴监护流（`continuous`）**：**{s['open_unique_cont_count']}** 个独立直取库，已知体积约 **{s['open_unique_cont_gb']:,.2f} GiB**（含未报准确总小时数的 `mimic3wdb` 6.7 TB、`music-sudden-cardiac-death` 90.2 GiB、`but-cgm` 60.5 GiB）。**仅就已声明可精确计算小时数的直取连续库而言，已达 `{s['open_unique_cont_hours_known_only']:,.2f}` 小时**——主要由 **`icentia11k-continuous-ecg`**（`541,794` 段 × `1,048,577` 样点 @ 250 Hz ≈ **`{ic_h:,.2f}` 小时**，注意许可为 **CC BY-NC-SA 4.0 非商用**！）主导。",
        f"2. **注册/持证/审批后可跃迁至千万级规模（`open_registration` / `credentialed_dua` / `restricted_application`）**：仅 **PhysioNet `Restricted Access`（注册+签在线 DUA，无需 CITI，按生态口径统一归 `open_registration`）** 即立得 **`echonext`**（100,000 条超声确诊结构性心脏病）、**`kurias-ecg`**（20,000 条 SNOMED-CT）、**`kingston-icu-af`**（596 条）！再进一步，独立真实波形持证库（**{s['credentialed_unique_real_count']}** 个：`heedb-bdsp`、`mc-med`、`cardiowave-portable`）中已知记录数即达 **{s['credentialed_unique_real_recordings']:,}** 条（主力为 **`HEEDB v5.0`**，2026 实时核验 **`11,607,261`** 份 12 导联 ECG / **`2,167,795`** 患者，含 Marquette 12SL + 专家复核 + ICD-9/10 + 死亡率！）；需机构逐项审批/付费的 `restricted_application` 独立波形队列共 **{s['restricted_unique_real_count']}** 个（`ukb-ecg-20205` [2025-09 Showcase：**95,069 人 / 109,480 份 XML**]、`code-full` [167.21 GiB 封存]）。",
        f"3. **诊断文本与临床共病/糖尿病（直接服务临床标签/共病发现与诊断文本方向）**：共 **{s['has_diagnostic_text_datasets']}** 个条目包含自由文本报告、自动诊断语句或临床摘要链接（核心：`mimic-iv-ecg` 机器报告+60万心内科报告链接键、`ptb-xl` `report` 自由文本、`heedb-bdsp` 12SL+医师复核、`ptb-xl-plus`、`ptbdb`、`ukb-ecg-20205`）。**血糖/糖尿病直接相关**：`mimic-iv-ext-ecg-glucose`（437,671 对 ±240 min 检验血糖-ECG 配对，持证）与 `but-cgm`（60 人×10 天连续血糖 CGM + 1000 Hz ECG，**开放直取** 60.5 GiB！）。",
        "4. **合成数据与非波形库严格隔离**：已识别并隔离 `phantom_synthetic`（`medalcare-xl`、`fecgsyndb`、`ecg-capable-smartwatches`、`aami-ec13` 共 **" + str(s['synthetic_phantom_datasets']) + "** 个）以及无原始波形/纯标签/纯参数/RR 注释库（**" + str(len(NO_WAVEFORM_OR_LINKED_ONLY)) + "** 个），绝不混入真实患者波形总量！",
        "",
        "<!-- STATS_ANCHOR: total={total} open_direct={od} open_reg={or_} cred={cr} restr={re_} multimodal={mm} diag_text={dt} synthetic={sy} raw_gb={rgb} uniq_open_gb={uogb} uniq_open_h={uoh} -->".format(
            total=s["total_datasets"],
            od=s["by_access_tier"].get("open_direct", 0),
            or_=s["by_access_tier"].get("open_registration", 0),
            cr=s["by_access_tier"].get("credentialed_dua", 0),
            re_=s["by_access_tier"].get("restricted_application", 0),
            mm=s["multimodal_datasets"],
            dt=s["has_diagnostic_text_datasets"],
            sy=s["synthetic_phantom_datasets"],
            rgb=s["raw_storage_gb_sum_with_overlaps"],
            uogb=s["open_unique_real_storage_gb"],
            uoh=s["open_unique_real_declared_hours_known_only"],
        ),
        "",
        "## 二、统计总览与严格去重口径（原始相加 vs 独立去重）",
        "",
        "| 统计维度 | 数值 | 说明 |",
        "| --- | ---: | --- |",
        f"| 盘点条目总数 | **{s['total_datasets']}** | 含独立主库、聚合超集、派生表、合成/体模、纯 RR/参数库 |",
        f"| 开放直取 (`open_direct`) | **{s['by_access_tier'].get('open_direct', 0)}** | 无需 DUA，Phase 1 立即可拉取 |",
        f"| 注册即取 (`open_registration`) | **{s['by_access_tier'].get('open_registration', 0)}** | 含 PhysioNet `Restricted Access`（注册+签在线 DUA，无 CITI：`echonext`/`kurias-ecg`/`kingston-icu-af`）及 `tianchi-hefei-ecg`/`cpsc-2020` |",
        f"| 持证+DUA (`credentialed_dua`) | **{s['by_access_tier'].get('credentialed_dua', 0)}** | PhysioNet/BDSP `Credentialed Access`（须 CITI 伦理培训 + 签署 DUA） |",
        f"| 审批受限 (`restricted_application`) | **{s['by_access_tier'].get('restricted_application', 0)}** | 须逐项目审批、外部申请或机构协议费用（`code-full`/`ukb-ecg-20205`/`pecg-norm`/`ecg-view-ii`） |",
        f"| 多模态条目 (`is_multimodal=true`) | **{s['multimodal_datasets']}** | 含同机同步 (`L3`) 与表级索引关联 (`L2`)，**无未经波形核验的 `L4`** |",
        f"| 单模态条目 (`is_multimodal=false`) | **{s['single_modality_datasets']}** | 全为 `L0_single_modality` |",
        f"| 含诊断文本/报告链接 (`has_diagnostic_text`) | **{s['has_diagnostic_text_datasets']}** | 含自由文本、自动诊断语句或临床摘要字段 |",
        f"| 合成/模拟器隔离 (`phantom_synthetic`) | **{s['synthetic_phantom_datasets']}** | 禁止混入真实人类患者总量 |",
        f"| 原始简单相加体积（含重叠，仅已报） | **{s['raw_storage_gb_sum_with_overlaps']:,.2f} GiB** | **严禁直接对外引用**（含 `mimic3wdb-matched`、`challenge-2020/2021`、`code-full` 等重叠） |",
        f"| **全层级去重独立真实波形库总数** | **{s['unique_real_waveform_datasets_all_tiers']}** | 剔除全部超集、派生、纯表、纯 RR 与合成/模拟器（`code-full` 计全层级，`code-15`/`code-test` 另见 Phase 1 行） |",
        f"| └ Phase 1 独立 `open_direct` 真实波形库 | **{s['open_unique_real_count']}** | 含 `code-15`/`code-test` 替代封存的 `code-full`；已知 **{s['open_unique_real_storage_gb']:,.2f} GiB** / **{s['open_unique_real_recordings_known_only']:,}** 条 / **{s['open_unique_real_subjects_known_only']:,}** 人 / 已知时长 **{s['open_unique_real_declared_hours_known_only']:,.2f} h** |",
        f"| 　 └ 其中 `short_snapshot` 短快照 | **{s['open_unique_short_count']}** | 已知 **{s['open_unique_short_subjects']:,}** 人 / **{s['open_unique_short_recordings']:,}** 条 / **{s['open_unique_short_gb']:,.2f} GiB** / 已知时长 **{s['open_unique_short_hours_known_only']:,.2f} h** |",
        f"| 　 └ 其中 `continuous` 长连续流 | **{s['open_unique_cont_count']}** | 已知 **{s['open_unique_cont_subjects']:,}** 人 / **{s['open_unique_cont_recordings']:,}** 条 / **{s['open_unique_cont_gb']:,.2f} GiB** / 精确已知 **{s['open_unique_cont_hours_known_only']:,.2f} h** |",
        f"| 　 └ 其中 `epoched` / `mixed` | **{s['open_unique_other_count']}** | 已知 **{s['open_unique_other_subjects']:,}** 人 / **{s['open_unique_other_recordings']:,}** 条 / **{s['open_unique_other_gb']:,.2f} GiB** / 已知时长 **{s['open_unique_other_hours_known_only']:,.2f} h**（`music-sudden-cardiac-death`、`smartwatch-and-12-lead-ecg`、`afpdb`、`aftdb`、`twadb`、`noise-holter-database`） |",
        "",
        "### 按记录形态 / 原始度 / 同步证据等级 / 核验状态分布",
        "",
        "| 维度 | 分类分布 |",
        "| --- | --- |",
        "| `recording_type` | " + "；".join(f"`{k}`: **{v}**" for k, v in s["by_recording_type"].items()) + " |",
        "| `raw_or_processed` | " + "；".join(f"`{k}`: **{v}**" for k, v in s["by_raw_or_processed"].items()) + " |",
        "| `sync_evidence_level` | " + "；".join(f"`{k}`: **{v}**" for k, v in s["by_sync_evidence_level"].items()) + " |",
        "| `verification_status` | " + "；".join(f"`{k}`: **{v}**" for k, v in s["by_verification_status"].items()) + " |",
        "",
        "### 关键跨库/跨子集去重映射表（防重复计算必查！）",
        "",
        "| 超集 / 派生库 | 真实底层来源 / 重叠关系 | 去重口径 |",
        "| --- | --- | --- |",
        "| `challenge-2021` (公开 88,253) | `cpsc_2018` (6,877) + `cpsc_2018_extra` (3,453) + `incartdb` (74) + `ptbdb` (516) + `ptb-xl` 旧版 (21,837) + `georgia` G12EC (10,344) + `ecg-arrhythmia` (45,152) | **勿与单库相加！**相对单库仅增量 **13,797 条**（Georgia 10,344 + CPSC-Extra 3,453） |",
        "| `challenge-2020` (公开 43,101) | 完全被 `challenge-2021` 公开集覆盖（缺 Chapman-Shaoxing/Ningbo） | 已纳入上行说明，不另计 |",
        "| `chapman-shaoxing-figshare` | 原始早期 10k+ 版，已全部整合进 PhysioNet `ecg-arrhythmia` (45,152) | 仅计 `ecg-arrhythmia` |",
        "| `code-full` (167.21 GiB 封存) vs `code-15` (345,779) / `code-test` (827) | `code-15` 为 `code-full` 15% 患者子集；`code-test` 为同体系测试集 | Phase 1 仅计 `code-15` (+`code-test` 测试)，**绝不与 `code-full` 双算** |",
        "| `mimic-iv-ecg` (~800,000) 派生家族 | `mimic-iv-ecg-demo`、`ext-icd-labels`、`ext-ecg-glucose`、`multimodal-emergency-benchmark`、`symile-mimic` | **仅计 `mimic-iv-ecg` 波形一次**；派生表只贡献标签/配对 |",
        "| `mimic3wdb` (6.7 TB) 派生家族 | `mimic3wdb-matched` (2.4 TB, 10,282 人) 完全为子集；`bidmc` (53 条) 源自 MIMIC-II | 仅计 `mimic3wdb`；`PulseDB`/UCI Cuffless BP 见 `@ppg-scout` 去重 |",
        "| `ptb-xl` (21,799) vs `ptb-xl-plus` | `ptb-xl-plus` 仅含特征、中位搏与 12SL 语句，无新原始波形 | 仅计 `ptb-xl` |",
        "| `sddb` (23) → `vfdb` (22) → `ecg-fragment-high-risk-label` (1,016) | `vfdb` 为 `sddb` 半小时节选，片段库又派生自 `vfdb` | 仅计 `sddb` |",
        "| `mitdb` (48) → `qtdb` (105) / `nstdb` (15) / `pwave` (12) / `but-pdb` (50) | `qtdb` 混采 `mitdb/edb/nstdb/svdb/sddb`；`but-pdb` 混采 `mitdb/svdb/ltafdb` | 仅作界标/噪声测试，不计入独立预训练波形 |",
        "| `vitaldb-arrhythmia` (20.9 MB CSV) | 仅含 482 例注释，波形需从 **VitalDB** 下载（见 `@ppg-scout`） | 不计入 ECG 独立波形规模 |",
        "| **跨轨提醒：OpenNeuro EEG 中的 `ecg/` 目录** | 据 `#10` 独立复核报告，`ds003838`、`ds007169`、`ds007262` 在 OpenNeuro 含 `ecg/` 独立文件 | 已在 `openneuro-eeg` 轨统一追踪，本表不重复建档 |",
        "",
        "## 三、重要区分：短时 12 导联快照 vs 长程连续 Holter / ICU / 穿戴流",
        "",
        "研究设计要求：做事件前后**脑-心恢复时差**需要长程连续同步波形，而短时 10 s 12 导联快照擅长**大规模病种形态表征与诊断对齐**。两者不可混为一谈：",
        "",
        "### 3.1 短时临床快照（`short_snapshot`，真实波形）",
        "",
        "- **最适合**：多标签心血管疾病表征、ECG-文本对齐、年龄/死亡率风险、冠脉闭塞（OMI）/结构性心脏病（SHD）等诊断任务。",
        "- **Phase 1 主力**：`mimic-iv-ecg` (~800k)、`code-15` (345.8k)、`ecg-arrhythmia` (45.2k)、`sph-12lead` (25.8k)、`ptb-xl` (21.8k)、`acs-19955-figshare` (20.0k)、`zzu-vadb` (11.5k) + `challenge-2021` 增量 Georgia (10.3k) / CPSC-Extra (3.5k)。",
        "",
        md_table_rows(short_grp),
        "",
        "### 3.2 长程连续 Holter / ICU / 术中 / 穿戴流（`continuous` / `mixed`，真实波形）",
        "",
        "- **最适合**：长上下文基础模型预训练、阵发房颤起止定位、事件前后恢复动力学、真实动态伪迹鲁棒性及跨模态同步（ECG+PPG+ABP+Resp+CGM）。",
        "- **注意许可**：`icentia11k-continuous-ecg` 高达 **63.1 万小时 / 1.1 TB**，但许可为 **CC BY-NC-SA 4.0（仅限非商用）**！商用/转开源权重前须法务复核。",
        "",
        md_table_rows(cont_grp),
        "",
        "## 四、诊断文本、临床共病与糖尿病/代谢关联专题",
        "",
        f"共 **{len(diag_grp)}** 个条目含诊断文本/报告链接/临床摘要（`has_diagnostic_text=true`）：",
        "",
        md_table_rows(diag_grp),
        "",
        "**针对下游临床关注的“糖尿病/血糖、死亡率与多共病关联”亮点**：",
        "- **`but-cgm`（开放直取，60.5 GiB）**：60 名受试者连续 ~10 天自由生活 **CGM 组织间液血糖 + 1000 Hz Bittium Faros 单导联 ECG + ACC + 饮食/睡眠/CPET**，立即可用于血糖波动–心电动力学先导验证！",
        "- **`mimic-iv-ext-ecg-glucose`（持证）**：**437,671** 对住院/急诊/ICU ±240 min 检验血糖与 `mimic-iv-ecg` 12 导联对齐，含胰岛素/静注葡萄糖用药窗口与 SQI 分层。",
        "- **`music-sudden-cardiac-death`（开放直取，90.2 GiB）**：992 例慢性心衰前瞻随访 44 个月，配心脏性猝死 (SCD) 与泵衰竭死亡 (PFD) 结局。",
        "- **`code-15` / `sami-trop` / `heedb-bdsp`**：均提供随访死亡结局（`death`/`timey` 或 `DateOfDeath`），`heedb-bdsp` 另附全量 ICD-9/10 诊断与日期。",
        "",
        "## 五、权限分层与 Phase 1 获取路线图",
        "",
        "| 档位 | 代表主力 | 获取条件与周期 | Phase 1 定位 |",
        "| --- | --- | --- | --- |",
        "| **`open_direct`** | `mimic-iv-ecg`, `icentia11k`, `mimic3wdb`, `code-15`, `ecg-arrhythmia`, `sph-12lead`, `ptb-xl`, `acs-19955-figshare`, `zzu-vadb`, `music-sudden-cardiac-death`, `but-cgm`, `shdb-af`, `vtac` | **0 天**：直接 `wget`/Python/API 拉取（注意 `icentia11k` 非商用条款、`zzu-vadb` 许可未报） | **主力立即可用** |",
        "| **`open_registration`** | **`echonext` (100k)**, **`kurias-ecg` (20k)**, `kingston-icu-af`, `tianchi-hefei-ecg`, `cpsc-2020` | 只需注册并在线签 DUA（PhysioNet `Restricted Access` **无需 CITI**！）；天池需注册、`cpsc-2020` 原站失联 | **低门槛快速扩充** |",
        "| **`credentialed_dua`** | **`heedb-bdsp` v5.0 (11.6M)**, `mc-med` (118k ED visits), `mimic-iv-ext-ecg-glucose`, `mimic-iv-ecg-ext-icd-labels`, `cardiowave-portable` | 约 **1–2 周**：完成 CITI 伦理培训并在 PhysioNet/BDSP 签署个人 DUA | **Phase 1.5 核心增量（强烈建议尽快启动 CITI！）** |",
        "| **`restricted_application`** | `ukb-ecg-20205` (109.5k), `code-full` (167 GiB), `pecg-norm` (58.7k), `ecg-view-ii` | 数周–数月：逐项目申请、机构协议或费用（UKB） | **仅作参考，不作 Phase 1 前置条件** |",
        "",
        "> **权限映射口径注记**（与 `eeg-other` 跨线对齐）：PhysioNet/BDSP 页面标注 `\"Restricted Access\"` 且原文仅写 *\"Only registered users who sign the specified data use agreement\"*（无需 CITI 审查）的库统一归入 **`open_registration`**；明确要求 CITI 培训的 `\"Credentialed Access\"` 归入 **`credentialed_dua`**；需要逐项目审批/邮件申请/机构协议付费的外部库归入 **`restricted_application`**。",
        "",
        "### 注册 DUA、持证与受限审批清单（非 `open_direct` 完整对照）",
        "",
        md_table_rows(cred_restr_grp),
        "",
        "## 六、专项片段、纯注释/纯参数与合成/模拟器隔离清单",
        "",
        "以下条目包含：**合成/体模（`phantom_synthetic`，严禁混入真实患者）**、**无原始波形（纯 RR/CSV 注释/表格参数）**以及 **epoched 短片段/派生噪声测试库**：",
        "",
        md_table_rows(special_grp),
        "",
        "## 七、未单独入表但已实时核验的近期 PhysioNet 挑战赛与剔除项",
        "",
        "- **PhysioNet Challenge 2024（ECG 图像数字化）**：官方主页 [moody-challenge.physionet.org/2024/](https://moody-challenge.physionet.org/2024/) 实测 200；对应论文 *ECG-Image-Database* (`10.1088/1361-6579/ae85b2`, PMID `42504433`) 基于 PTB-XL (977) + Emory (1,000) + Akershus (266) 生成 35,595 张带真实物理退化扫描图，属**图像数字化模态**而非新增独立数字波形，因此未在 `/content/ecg-image-database/`（404）重复造条。",
        "- **PhysioNet Challenge 2025（Chagas 查加斯病筛查）**：官方主页 [moody-challenge.physionet.org/2025/](https://moody-challenge.physionet.org/2025/) 实测 200；训练集整合 **CODE-15% + SaMi-Trop + PTB-XL**（均为本表已有库），故不另重复建档。",
        "- **Zenodo `18078043`（\"National Heart Foundation ECG dataset\"）**：实测 API 仅含 1 个 25 字节 `.condarc` 空壳文件，已主动剔除。",
        "- **PhysioNet `mimic-iv-ecg` 权限核实特别提示**：截至 2026-12-22 实时抓取，[`mimic-iv-ecg` v1.0](https://physionet.org/content/mimic-iv-ecg/1.0/) 徽章确为 **`Open Access`（ODbL 1.0，90.4 GB 未压缩）**，可免签直取波形与 `machine_measurements.csv`；但关联其临床报告全文（`MIMIC-IV-Note`）与住院 EHR/ICD（`MIMIC-IV`、`ext-icd-labels`、`ext-ecg-glucose`）仍须 **Credentialed Access + DUA**。",
        "",
        "## 八、可复现性与核验说明",
        "",
        f"- **数据产物**：[`ecg_datasets.jsonl`](ecg_datasets.jsonl)、[`ecg_datasets.tsv`](ecg_datasets.tsv)、[`ecg_summary_stats.json`](ecg_summary_stats.json)、[`audit_ecg.py`](audit_ecg.py)（全部 UTF-8 无 BOM）。",
        "- **证据链缓存**：`cache/physionet_parsed.json`（100 个 PhysioNet 实时页全 200）、`cache/wfdb_header_probes.json`（59 个经典/现代库 WFDB `.hea` 实测采样率与通道数）、`cache/pages/ext_*.json|html`（Zenodo / Figshare / SciLifeLab / BDSP / UKB / ECG-ViEW II / PubMed 原始响应）。",
        "- **已知诚实边界**：`mimic-iv-ecg` 总条数按官网 `approximately 800,000` 记录（`record_list.csv` 70.4 MB 未下载全文逐行计数）；`tianchi-hefei-ecg` 与 `cpsc-2020` 因官网 SPA/失联标记为 `paper_only_needs_portal_check`；部分库未在官方摘要声明精确总小时数或总患者数者一律留空 `null`（绝不估算伪造）。",
    ]
    MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def validate_exports(expected_records: list[dict[str, Any]], expected_summary: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    # Check UTF-8 no BOM on all outputs
    for p in (JSONL_PATH, TSV_PATH, STATS_PATH, MD_PATH):
        raw = p.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            errors.append(f"UTF8_BOM_DETECTED: {p.name}")

    # Round-trip JSONL
    jsonl_rows = [json.loads(line) for line in JSONL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(jsonl_rows) != len(expected_records):
        errors.append(f"JSONL_COUNT_MISMATCH: {len(jsonl_rows)} != {len(expected_records)}")
    for r in jsonl_rows:
        if list(r.keys()) != SCHEMA_FIELDS:
            errors.append(f"JSONL_SCHEMA_ORDER_MISMATCH: {r.get('dataset_id')}")

    # Round-trip TSV
    with TSV_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if list(reader.fieldnames or []) != SCHEMA_FIELDS:
            errors.append("TSV_HEADER_MISMATCH")
        tsv_rows = list(reader)
    if len(tsv_rows) != len(jsonl_rows):
        errors.append(f"TSV_COUNT_MISMATCH: {len(tsv_rows)} != {len(jsonl_rows)}")
    else:
        for jr, tr in zip(jsonl_rows, tsv_rows):
            if jr["dataset_id"] != tr["dataset_id"]:
                errors.append(f"ID_ORDER_MISMATCH: {jr['dataset_id']} != {tr['dataset_id']}")
            if (jr["access_tier"] != tr["access_tier"]) or (jr["sync_evidence_level"] != tr["sync_evidence_level"]):
                errors.append(f"FIELD_DRIFT: {jr['dataset_id']}")

    # Markdown STATS_ANCHOR check
    md_text = MD_PATH.read_text(encoding="utf-8")
    anchor = (
        f"<!-- STATS_ANCHOR: total={expected_summary['total_datasets']} "
        f"open_direct={expected_summary['by_access_tier'].get('open_direct', 0)} "
        f"open_reg={expected_summary['by_access_tier'].get('open_registration', 0)} "
        f"cred={expected_summary['by_access_tier'].get('credentialed_dua', 0)} "
        f"restr={expected_summary['by_access_tier'].get('restricted_application', 0)} "
        f"multimodal={expected_summary['multimodal_datasets']} "
        f"diag_text={expected_summary['has_diagnostic_text_datasets']} "
        f"synthetic={expected_summary['synthetic_phantom_datasets']} "
        f"raw_gb={expected_summary['raw_storage_gb_sum_with_overlaps']} "
        f"uniq_open_gb={expected_summary['open_unique_real_storage_gb']} "
        f"uniq_open_h={expected_summary['open_unique_real_declared_hours_known_only']} -->"
    )
    if anchor not in md_text:
        errors.append("MD_STATS_ANCHOR_MISMATCH")
    for r in expected_records:
        if f"`{r['dataset_id']}`" not in md_text:
            errors.append(f"MD_MISSING_DATASET_ID: {r['dataset_id']}")
    return errors


def run_self_test(records: list[dict[str, Any]], pn_parsed: dict[str, Any], summary: dict[str, Any]) -> int:
    print("Running audit_ecg.py --self-test with negative controls...")
    # 1. Valid dataset must pass
    base_errs = validate_records(records, pn_parsed)
    assert not base_errs, f"Baseline failed validation: {base_errs}"
    exp_errs = validate_exports(records, summary)
    assert not exp_errs, f"Export validation failed: {exp_errs}"

    # 2. Negative controls: every injected fault MUST be caught!
    sample = records[0]
    neg_cases: list[tuple[str, list[dict[str, Any]], str]] = []

    c1 = copy.deepcopy(sample)
    del c1["evidence_excerpt"]
    neg_cases.append(("missing_field", [c1], "MISSING_FIELDS"))

    c2 = copy.deepcopy(sample)
    c2["sync_evidence_level"] = "L4_waveform_verified_sync"
    neg_cases.append(("forbidden_L4", [c2], "FORBIDDEN_L4_WITHOUT_WAVEFORM_INSPECTION"))

    c3 = copy.deepcopy(sample)
    c3["modalities_present"] = ["ECG", "PPG"]
    c3["is_multimodal"] = False
    neg_cases.append(("multimodal_flag_lie", [c3], "IS_MULTIMODAL_MISMATCH"))

    c4 = copy.deepcopy([r for r in records if r["dataset_id"] == "echonext"][0])
    c4["access_tier"] = "open_direct"
    neg_cases.append(("access_tier_lie_on_restricted", [c4], "ACCESS_TIER_MISMATCH"))

    c5a, c5b = copy.deepcopy(sample), copy.deepcopy(sample)
    neg_cases.append(("duplicate_dataset_id", [c5a, c5b], "DUPLICATE_DATASET_ID"))

    c6 = copy.deepcopy(sample)
    c6["evidence_excerpt"] = "   "
    neg_cases.append(("empty_excerpt", [c6], "EMPTY_EVIDENCE_EXCERPT"))

    c7 = copy.deepcopy([r for r in records if r["dataset_id"] == "medalcare-xl"][0])
    c7["population_species"] = "human_adult"
    neg_cases.append(("synthetic_as_human", [c7], "SYNTHETIC_MISLABELED_AS_HUMAN"))

    c8 = copy.deepcopy(sample)
    c8["storage_gb_declared"] = -1.5
    neg_cases.append(("negative_storage", [c8], "STORAGE_GB_DECLARED_NEGATIVE"))

    # Also test c9: single modality claiming L2
    c9 = copy.deepcopy([r for r in records if r["dataset_id"] == "ptb-xl"][0])
    c9["modalities_present"] = ["ECG"]
    c9["is_multimodal"] = False
    c9["sync_evidence_level"] = "L2_same_subject_or_session_name"
    neg_cases.append(("single_modality_not_L0", [c9], "SINGLE_MODALITY_MUST_BE_L0"))

    c10 = copy.deepcopy(sample)
    c10["license"] = None
    neg_cases.append(("null_license", [c10], "EMPTY_LICENSE"))
    passed = 0
    for name, bad_recs, expected_code in neg_cases:
        errs = validate_records(bad_recs, pn_parsed)
        joined = " | ".join(errs)
        if expected_code not in joined:
            print(f"  [FAIL] Negative control '{name}' was NOT caught (expected {expected_code}, got {errs})")
            return 1
        print(f"  [PASS] Negative control '{name}' caught: {expected_code}")
        passed += 1

    # Also verify exact recomputed counts match stats file
    saved_stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    if saved_stats != summary:
        print("  [FAIL] Saved ecg_summary_stats.json differs from live recomputed summary!")
        return 1

    print(f"SELF-TEST OK: baseline=PASS, exports=PASS, negative_controls={passed}/{len(neg_cases)} caught, total_datasets={len(records)}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    caches = load_caches()
    records = build_records(caches)
    errs = validate_records(records, caches["pn"])
    if errs:
        print("VALIDATION FAILED:")
        for e in errs:
            print("  -", e)
        return 1

    summary = compute_summary(records)
    if args.self_test:
        if not JSONL_PATH.exists():
            write_outputs(records, summary)
        return run_self_test(records, caches["pn"], summary)

    write_outputs(records, summary)
    exp_errs = validate_exports(records, summary)
    if exp_errs:
        print("EXPORT VALIDATION FAILED:")
        for e in exp_errs:
            print("  -", e)
        return 1

    print(f"SUCCESS: wrote {len(records)} validated ECG datasets.")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
