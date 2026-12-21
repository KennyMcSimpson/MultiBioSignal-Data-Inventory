# -*- coding: utf-8 -*-
"""
Reproducible metadata audit, validator, exporter, and Chinese report generator for:
EOG, Polysomnography (PSG), and True Synchronized Multimodal Biosignal Corpora.

Usage:
  python audit_multimodal.py --build
  python audit_multimodal.py --check
  python audit_multimodal.py --self-test
"""
import argparse
import csv
import json
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from catalog_records import (
    ALLOWED_ACCESS_TIER,
    ALLOWED_PRIMARY_MODALITY,
    ALLOWED_RAW_PROC,
    ALLOWED_RECORDING_TYPE,
    ALLOWED_SYNC_LEVEL,
    ALLOWED_VERIF_STATUS,
    SCHEMA_FIELDS,
    build_records,
)

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
JSONL_PATH = BASE_DIR / "multimodal_datasets.jsonl"
TSV_PATH = BASE_DIR / "multimodal_datasets.tsv"
MD_PATH = BASE_DIR / "Multimodal_PSG_EOG_公开数据集调研.md"

LIST_FIELDS = {"modalities_present", "file_formats", "clinical_or_task_labels"}
BOOL_FIELDS = {"is_multimodal", "has_diagnostic_text"}
INT_FIELDS = {"n_subjects", "n_recordings"}
FLOAT_FIELDS = {"total_hours_declared", "storage_gb_declared"}

# Known intra-track duplicates/mirrors/subsets (excluded from deduplicated unique sums!)
INTRA_TRACK_NON_UNIQUE_IDS = {
    "nsrr:sleepaccel",          # mirror of physionet:sleep-accel
    "physionet:nch-sleep",      # mirror of nsrr:nchsdb
    "physionet:shhpsgdb",       # tiny legacy subset of nsrr:shhs
    "physionet:sleep-edf",      # superseded subset of physionet:sleep-edfx
    "physionet:mimic3wdb-matched",  # strict subset of physionet:mimic3wdb
    "physionet:i-care",         # REMOVED on PhysioNet; replaced by bdsp:icare-v2
    "openneuro:ds005555",       # cross-track duplicate of openneuro-eeg:ds005555@1.1.3
}

# Explicit NSRR excluded datasets verified live from /datasets?page=1..2 (55 total = 35 included + 20 excluded)
NSRR_EXCLUDED_NONHUMAN = [
    ("cmmw", "C57BL6/J Mouse Morphine Withdrawal", "小鼠"),
    ("gulledge-2025", "Gulledge 2025 (Sprague Dawley rats oxycodone withdrawal)", "大鼠"),
    ("lhcamkiia", "Pharmacogenetic Stimulation of Lateral Hypothalamic CaMKIIɑ Neurons", "小鼠"),
    ("mecp2zz", "Sleep Phenotyping in a Mouse Model of Rett Syndrome", "小鼠"),
    ("medina-2022", "Medina 2022 (Shank3e21-/- autism mice)", "小鼠"),
    ("nop-nhp", "Efficacy Assessment of NOP Agonists in Non-Human Primates", "食蟹猴(NHP)"),
    ("shank3zz", "Shank3 Modulates Sex Specific Sleep Architecture", "小鼠"),
    ("taar1", "TAAR1 Partial Agonism (C57BL/6J mice)", "小鼠"),
    ("taar2-9-knockout-mice", "TAAR2-9 Knockout (KO) Mice", "小鼠"),
    ("toien-2025", "Toien 2025 (Ursus americanus hibernating black bears)", "美洲黑熊"),
]

NSRR_EXCLUDED_NON_PSG = [
    ("answers", "ANSWERS", "971 名本科生睡眠与心理问卷，无生理波形"),
    ("ffcws", "FFCWS Sleep Sub-Study", "923 名青少年腕表体动记录 + 日记，无 PSG/EEG/ECG"),
    ("learn", "Learn", "3 例随机化教学示例文件"),
    ("oya", "One Year of Actigraphy", "1 名 62 岁男性 1 年体动 CSV"),
    ("pimecfs", "PI-ME/CFS (NIH)", "38 例临床/问卷表格 CSV（公开目录未列 polysomnography/EDF）"),
    ("sandd", "SandD", "青少年饮酒与昼夜节律研究，公开目录仅 datasets/original 表格/体动"),
    ("shine", "Rise & SHINE", "婴幼儿腕/踝体动记录（actigraphy）"),
    ("snapshot", "SNAPSHOT", "323 名大学生可穿戴/手机行为与 DLMO，公开目录无 PSG/EDF"),
    ("urbanpoor", "Urban Poor in India", "经济学随机对照试验复现包 ZIP，无 PSG"),
    ("wumod", "WUMOD", "孕妇腕表体动记录（actigraphy）"),
]


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def load_cache_corpus() -> str:
    """Concatenate all live-fetched primary-source cache JSON files for verbatim substring checking."""
    parts = []
    cache_files = [
        "nsrr_clean.json",
        "nsrr_montages.json",
        "exact_counts_raw.json",
        "physionet_raw.json",
        "physionet_sections.json",
        "pn_licenses_all.json",
        "external_raw.json",
        "zenodo_eog_extra.json",
        "openneuro_overlap.json",
        "last_checks.json",
        "bdsp_icare.json",
        "extra_3_pn.json",
        "r1_fix_evidence.json",
    ]
    for fn in cache_files:
        p = CACHE_DIR / fn
        if not p.exists():
            raise FileNotFoundError(f"Missing primary cache file: {p}")
        parts.append(p.read_text(encoding="utf-8"))
    raw = "\n".join(parts)
    # Normalize JSON-escaped quotes/slashes so HTML snippets match verbatim
    raw_unesc = raw.replace('\\"', '"').replace("\\/", "/")
    return norm_ws(raw_unesc)


def validate_records(rows, corpus: str, check_excerpts: bool = True):
    """Strict validator returning list of error strings (empty == PASS)."""
    errors = []
    seen_ids = set()
    if not rows:
        errors.append("Dataset list is empty")
        return errors

    for idx, r in enumerate(rows):
        did = r.get("dataset_id", f"<row {idx}>")
        if list(r.keys()) != SCHEMA_FIELDS:
            missing = [f for f in SCHEMA_FIELDS if f not in r]
            extra = [f for f in r if f not in SCHEMA_FIELDS]
            errors.append(f"{did}: schema mismatch missing={missing} extra={extra} order_ok={list(r.keys())==SCHEMA_FIELDS}")
            continue

        if not isinstance(did, str) or not did.strip():
            errors.append(f"row {idx}: empty dataset_id")
        elif did in seen_ids:
            errors.append(f"{did}: duplicate dataset_id")
        seen_ids.add(did)

        purl = r["primary_url"]
        if not isinstance(purl, str) or not re.match(r"^https?://", purl):
            errors.append(f"{did}: invalid primary_url={purl!r}")

        if r["primary_modality"] not in ALLOWED_PRIMARY_MODALITY:
            errors.append(f"{did}: invalid primary_modality={r['primary_modality']!r}")

        if r["sync_evidence_level"] not in ALLOWED_SYNC_LEVEL:
            errors.append(f"{did}: invalid sync_evidence_level={r['sync_evidence_level']!r}")
        if r["sync_evidence_level"] == "L4_waveform_verified_sync":
            errors.append(f"{did}: FORBIDDEN L4_waveform_verified_sync without waveform inspection!")

        if r["recording_type"] not in ALLOWED_RECORDING_TYPE:
            errors.append(f"{did}: invalid recording_type={r['recording_type']!r}")

        if r["raw_or_processed"] not in ALLOWED_RAW_PROC:
            errors.append(f"{did}: invalid raw_or_processed={r['raw_or_processed']!r}")

        if r["access_tier"] not in ALLOWED_ACCESS_TIER:
            errors.append(f"{did}: invalid access_tier={r['access_tier']!r}")

        if not isinstance(r["license"], str) or not r["license"].strip():
            errors.append(f"{did}: license must be non-empty string, got {r['license']!r}")

        if r["verification_status"] not in ALLOWED_VERIF_STATUS:
            errors.append(f"{did}: invalid verification_status={r['verification_status']!r}")

        if not isinstance(r["verified_utc"], str) or not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", r["verified_utc"]):
            errors.append(f"{did}: invalid verified_utc={r['verified_utc']!r}")

        for lf in LIST_FIELDS:
            if not isinstance(r[lf], list) or not all(isinstance(x, str) and x.strip() for x in r[lf]):
                errors.append(f"{did}: {lf} must be non-empty-string list, got {r[lf]!r}")

        for bf in BOOL_FIELDS:
            if not isinstance(r[bf], bool):
                errors.append(f"{did}: {bf} must be bool, got {r[bf]!r}")

        expected_mm = len(r["modalities_present"]) >= 2
        if r["is_multimodal"] != expected_mm:
            errors.append(f"{did}: is_multimodal={r['is_multimodal']} inconsistent with modalities_present={r['modalities_present']}")
        if r["is_multimodal"] and r["sync_evidence_level"] == "L0_single_modality":
            errors.append(f"{did}: is_multimodal=True cannot use L0_single_modality")
        if (not r["is_multimodal"]) and r["sync_evidence_level"] != "L0_single_modality":
            errors.append(f"{did}: is_multimodal=False must use L0_single_modality, got {r['sync_evidence_level']!r}")

        for inf in INT_FIELDS:
            v = r[inf]
            if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
                errors.append(f"{did}: {inf} must be non-negative int or null, got {v!r}")

        for ff in FLOAT_FIELDS:
            v = r[ff]
            if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v < 0):
                errors.append(f"{did}: {ff} must be non-negative finite float or null, got {v!r}")

        exc = r["evidence_excerpt"]
        if not isinstance(exc, str) or len(norm_ws(exc)) < 10:
            errors.append(f"{did}: evidence_excerpt missing or too short: {exc!r}")
        elif check_excerpts and corpus:
            if norm_ws(exc) not in corpus:
                errors.append(f"{did}: evidence_excerpt NOT FOUND VERBATIM in cache corpus: {exc[:90]!r}")

    return errors


def check_no_bom(path: Path):
    if path.read_bytes().startswith(b"\xef\xbb\xbf"):
        return f"{path.name}: contains forbidden UTF-8 BOM!"
    return None


def compute_stats(rows):
    by_mod = Counter(r["primary_modality"] for r in rows)
    by_acc = Counter(r["access_tier"] for r in rows)
    by_sync = Counter(r["sync_evidence_level"] for r in rows)
    by_verif = Counter(r["verification_status"] for r in rows)
    by_raw = Counter(r["raw_or_processed"] for r in rows)
    by_repo_grp = Counter()
    for r in rows:
        repo = r["repository"]
        if repo.startswith("NSRR"):
            by_repo_grp["NSRR"] += 1
        elif repo.startswith("PhysioNet"):
            by_repo_grp["PhysioNet"] += 1
        elif repo.startswith("Brain Data Science Platform"):
            by_repo_grp["BDSP"] += 1
        elif repo.startswith("Zenodo"):
            by_repo_grp["Zenodo"] += 1
        elif repo.startswith("Figshare"):
            by_repo_grp["Figshare"] += 1
        else:
            by_repo_grp["Other_External"] += 1

    unique_rows = [r for r in rows if r["dataset_id"] not in INTRA_TRACK_NON_UNIQUE_IDS]
    cross_track_rows = [r for r in rows if "CROSS-TRACK_" in (r["overlap_or_dedup_notes"] or "")]
    non_cross_rows = [r for r in unique_rows if "CROSS-TRACK_" not in (r["overlap_or_dedup_notes"] or "")]

    def sum_field(sub, fld):
        vals = [r[fld] for r in sub if r[fld] is not None]
        return round(sum(vals), 4), len(vals)

    gb_all, gb_all_n = sum_field(rows, "storage_gb_declared")
    gb_uniq, gb_uniq_n = sum_field(unique_rows, "storage_gb_declared")
    gb_open_uniq, gb_open_uniq_n = sum_field([r for r in unique_rows if r["access_tier"] == "open_direct"], "storage_gb_declared")
    gb_non_cross, gb_non_cross_n = sum_field(non_cross_rows, "storage_gb_declared")
    hrs_uniq, hrs_uniq_n = sum_field(unique_rows, "total_hours_declared")
    sub_uniq, sub_uniq_n = sum_field(unique_rows, "n_subjects")
    rec_uniq, rec_uniq_n = sum_field(unique_rows, "n_recordings")

    # Brain-heart synchronized (EEG + ECG or PPG/BVP)
    bh_rows = [
        r for r in rows
        if any("EEG" in m for m in r["modalities_present"])
        and any(("ECG" in m or "PPG" in m or "BVP" in m) for m in r["modalities_present"])
    ]
    bh_l3 = [r for r in bh_rows if r["sync_evidence_level"] == "L3_shared_container_or_hardware_clock"]

    return {
        "total": len(rows),
        "unique_intra": len(unique_rows),
        "non_unique_intra": len(rows) - len(unique_rows),
        "cross_track_flagged": len(cross_track_rows),
        "strict_non_cross_unique": len(non_cross_rows),
        "by_mod": dict(sorted(by_mod.items())),
        "by_acc": dict(sorted(by_acc.items())),
        "by_sync": dict(sorted(by_sync.items())),
        "by_verif": dict(sorted(by_verif.items())),
        "by_raw": dict(sorted(by_raw.items())),
        "by_repo_grp": dict(sorted(by_repo_grp.items())),
        "multimodal_count": sum(1 for r in rows if r["is_multimodal"]),
        "single_modal_count": sum(1 for r in rows if not r["is_multimodal"]),
        "diag_text_count": sum(1 for r in rows if r["has_diagnostic_text"]),
        "gb_all": gb_all, "gb_all_n": gb_all_n,
        "gb_uniq": gb_uniq, "gb_uniq_n": gb_uniq_n,
        "gb_open_uniq": gb_open_uniq, "gb_open_uniq_n": gb_open_uniq_n,
        "gb_non_cross": gb_non_cross, "gb_non_cross_n": gb_non_cross_n,
        "hrs_uniq": hrs_uniq, "hrs_uniq_n": hrs_uniq_n,
        "sub_uniq": int(sub_uniq), "sub_uniq_n": sub_uniq_n,
        "rec_uniq": int(rec_uniq), "rec_uniq_n": rec_uniq_n,
        "bh_count": len(bh_rows), "bh_l3_count": len(bh_l3),
    }


def write_outputs(rows):
    # 1. JSONL
    with JSONL_PATH.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # 2. TSV (lists joined by "; ", None -> "")
    with TSV_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(SCHEMA_FIELDS)
        for r in rows:
            out = []
            for k in SCHEMA_FIELDS:
                v = r[k]
                if isinstance(v, list):
                    out.append("; ".join(v))
                elif isinstance(v, bool):
                    out.append("true" if v else "false")
                elif v is None:
                    out.append("")
                else:
                    out.append(str(v))
            w.writerow(out)

    # 3. Markdown report
    st = compute_stats(rows)
    on_ov = json.loads((CACHE_DIR / "openneuro_overlap.json").read_text(encoding="utf-8"))
    md = render_markdown(rows, st, on_ov)
    MD_PATH.write_text(md, encoding="utf-8", newline="\n")


def fmt_opt(v):
    return "未披露" if v is None else (f"{v:,}" if isinstance(v, int) else f"{v}")


def md_esc(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def render_markdown(rows, st, on_ov) -> str:
    lines = []
    lines.append("# EOG、多导睡眠监测（PSG）与真同步多模态生理信号公开数据集调研｜MultiBioSignal")
    lines.append("")
    lines.append("> **核验日期：** 2026-12-22（UTC+8，对应实际 API/网页抓取时间戳 `2026-12-21T19:05:00Z`）  ")
    lines.append("> **方法铁律：** 全量基于官方页面、REST API（Zenodo / Figshare / Crossref）与 OpenNeuro 本地冻结证据只读核查；**零下载原始波形、零本地训练、零 LLM 记忆猜数**。每条记录的 `evidence_excerpt` 均由 `audit_multimodal.py` 机械校验为 `./cache/*.json` 的逐字子串；未在官方公开页披露的数值一律填 `null`（表内标「未披露」）；本轮未检视波形，**严禁将任何数据集标为 `L4_waveform_verified_sync`**。")
    lines.append("")
    lines.append("## 0. 执行摘要（直接回答三大核心研究问题）")
    lines.append("")
    # Machine-checkable summary marker line!
    lines.append(
        f"<!-- STATS: total={st['total']} unique_intra={st['unique_intra']} non_unique_intra={st['non_unique_intra']} "
        f"cross_track={st['cross_track_flagged']} strict_non_cross_unique={st['strict_non_cross_unique']} "
        f"multimodal={st['multimodal_count']} single_modal={st['single_modal_count']} "
        f"bh_count={st['bh_count']} bh_l3={st['bh_l3_count']} diag_text={st['diag_text_count']} "
        f"open_direct={st['by_acc'].get('open_direct',0)} open_registration={st['by_acc'].get('open_registration',0)} "
        f"credentialed_dua={st['by_acc'].get('credentialed_dua',0)} restricted_application={st['by_acc'].get('restricted_application',0)} "
        f"gb_uniq={st['gb_uniq']} gb_open_uniq={st['gb_open_uniq']} gb_non_cross={st['gb_non_cross']} -->"
    )
    lines.append(
        f"- **总纳入条目：** **{st['total']} 套**（其中轨内去重主源 **{st['unique_intra']} 套**；镜像/子集/已下架迁移/跨轨引用 **{st['non_unique_intra']} 套**已显式隔离防重计；另显式标注与 ECG/PPG/EMG/EEG-Other/OpenNeuro 存在跨轨重叠的条目 **{st['cross_track_flagged']} 套**；严格非跨轨唯一主源为 **{st['strict_non_cross_unique']} 套**）。"
    )
    lines.append(
        f"- **模态结构：** 多模态 **{st['multimodal_count']} 套** / 单模态 **{st['single_modal_count']} 套**；主模态分布：`PSG_Multimodal` **{st['by_mod'].get('PSG_Multimodal',0)}**、`Multimodal_Autonomic` **{st['by_mod'].get('Multimodal_Autonomic',0)}**、`EOG` **{st['by_mod'].get('EOG',0)}**。"
    )
    lines.append(
        f"- **访问层级：** `open_direct`（零审批直下，43/43 PhysioNet `/files/` 实测 HTTP 200）**{st['by_acc'].get('open_direct',0)} 套**、`open_registration`（注册+在线 DUA，无需 CITI）**{st['by_acc'].get('open_registration',0)} 套**、`credentialed_dua`（需审批/CITI+DUA）**{st['by_acc'].get('credentialed_dua',0)} 套**、`restricted_application`（逐案/PI 审批、官网迁址或原站下架）**{st['by_acc'].get('restricted_application',0)} 套**。"
    )
    lines.append(
        f"- **同步证据梯级（最高仅到 L3，零 L4）：** `L3_shared_container_or_hardware_clock`（同文件/同硬件时钟）**{st['by_sync'].get('L3_shared_container_or_hardware_clock',0)} 套**、`L2_same_subject_or_session_name`（同被试/会话命名或多设备时间戳对齐）**{st['by_sync'].get('L2_same_subject_or_session_name',0)} 套**、`L1_same_dataset_unlinked` **{st['by_sync'].get('L1_same_dataset_unlinked',0)} 套**、`L0_single_modality` **{st['by_sync'].get('L0_single_modality',0)} 套**。"
    )
    lines.append(
        f"- **规模下界（仅对公开页已披露值求和，缺失不补估）：** 轨内去重已披露存储 **{st['gb_uniq']:,.2f} GB**（{st['gb_uniq_n']}/{st['unique_intra']} 套有值；恰与 `open_direct` 存储 **{st['gb_open_uniq']:,.2f} GB** 相等，系因 NSRR 全系与 PhysioNet DUA 队列均不在公开网页披露总容量）；扣除跨轨重叠后严格本轨新增存储下界为 **{st['gb_non_cross']:,.2f} GB**（{st['gb_non_cross_n']}/{st['strict_non_cross_unique']} 套有值）；轨内去重已披露被试合计 **{st['sub_uniq']:,}**（{st['sub_uniq_n']}/{st['unique_intra']} 套，未跨队列人群去重）；已披露记录/检查合计 **{st['rec_uniq']:,}**（{st['rec_uniq_n']}/{st['unique_intra']} 套）；已披露小时数 **{st['hrs_uniq']:,.1f} h**（仅 {st['hrs_uniq_n']} 套直接写明总小时数，绝不用平均时长外推）。"
    )
    lines.append(
        f"- **核心科学亮点：** 含 **EEG + ECG/PPG/BVP** 的真脑-心同步候选共 **{st['bh_count']} 套**（注：含已下架 `physionet:i-care`，现役可用 {st['bh_count']-1} 套），其中达 `L3`（同容器/硬件时钟）者 **{st['bh_l3_count']} 套**！另 `has_diagnostic_text=true` 共 **{st['diag_text_count']} 条**（含库内自带诊断/影像/指南文本的 `nsrr:nchsdb` 560 万 EHR 及镜像 `physionet:nch-sleep`、`physionet:mc-med` 自由文本放射报告/分诊记录、`physionet:mghdb` Patient Guide，以及可经 `SUBJECT_ID` 关联独立受控临床库的 `physionet:mimic3wdb-matched` 与 `physionet:mimic4wdb`——后两者波形仓本身不含自由文本，`ppg-scout` 标 `False`，供 `master-synthesis` 统一口径）。"
    )
    lines.append("")
    lines.append("### 2026-12-22 实时核验抓出的关键纠偏（防踩坑！）")
    lines.append("0. **重大下架警报 — PhysioNet `i-care/2.1/` 文件已移除！** 实测 `/content/i-care/2.1/` 页面明确写 *`The files for this project are no longer available.`*，`/files/i-care/2.1/` 返回 **HTTP 403**（其余 43/43 个 PhysioNet `open_direct` 数据集 `/files/` 均实测 **HTTP 200**）。现役迁移版为 BDSP **`bdsp:icare-v2`**（`https://bdsp.io/content/bdsp-icare/2.0/`，2026-07-29，**Credentialed Access**，完整 v2.0 共 **1,020 名患者** [`607 train / 107 val / 306 test`]；横幅 `36,117 paired EEG segments` 仅指训练划分，公开页头写 18 导双极 EEG、未明确列 ECG）。")
    lines.append("1. **`DREAMT` v2.2.0（2026-06-02）并非 `open_direct`**：官网现标 `Restricted Access`（本表按与 `eeg-other` 统一口径归入 `open_registration`：免费注册+在线签 DUA，无 CITI）。")
    lines.append("2. **新发现 NSRR `rasp` 大队列**：5 中心回顾性儿科临床 PSG（*Sleep* 2025 `10.1093/sleep/zsaf157`），总计 **1,637 晚**（BCH `150/150`、GEI `150/16,116` [~4 min 碎片分段]、NIH `415/415`、NYU `50/50`、TCH `872/1,058`，合计 `17,789` 原始 EDF；仅 BCH 达 `51–105` 导联）；`harmonized/`（`N=1,552` 对）仅含 `EEG/EOG/EMG`（无 ECG/呼吸）。其自动分期器系基于 `NCHSDB` **训练**，非官方声明站点重叠。")
    lines.append("3. **NSRR `heartbeat` / `numom2b` / `bestair` / `riccadsa` / `pvdomics` 涉及 HSAT 家庭睡眠测试**（Embletta Gold 等：主要含 ECG + Pleth/PPG + 呼吸 + SpO2，无常规 EEG/EOG；**特例：`nsrr:riccadsa` 的 OSA 亚组 `AHI >= 5` 另做了整夜 Embla A10 全导 PSG [EEG/EOG/下颌肌电/ECG/呼吸/SpO2]**），绝不能不加区分混入全导联 PSG 数量！")
    lines.append("4. **`challenge-2018` 存在许可证文本冲突**：侧边栏写 `ODC-By v1.0`，正文历史说明写 `CCAL 3.0`，且 1,985 人含约半数隐藏/无标签测试集，训练与商用前须复核。")
    lines.append("5. **2026 年新上线高价值开放直下多模态**：`bidsleep-dataset` v1.0.1（2026-09，27.9 GB，47 人 253 夜 Dreem 2+Apple Watch）、`neuro-stress-resilience-hci` v1.0.0（2026-02，19.1 GB，35 人 EEG+fNIRS+EDA+BVP **含压力→恢复两轮范式**）、`multimodal-gait-dataset` v1.0.0（2026-04，6.5 GB，59 人 EEG+EMG+IMU+测力台）、`auricle` v1.0.1（2026-12，15.1 GB，含心衰队列）、`movers` v1.0.0（2026-12，13.3 GB，CC-BY-NC-SA）、`psg-ipa` v1.0.0（2026-01，2.6 GB）。")
    lines.append("6. **外部链接纠偏（实测 HTTP 拦截）**：`K-EmoCon` 真实 Zenodo ID 为 `3931963`（非 `3775468`）；`MASS` 正确论文 DOI 为 `10.1111/jsr.12169`（现托管于 Borealis Dataverse）；`J!NS MEME Raw EOG` 真实 ID 为 `7852426`（10.38 GB）；`DOD-H/DOD-O` 已从废弃 AWS S3 迁移至 Zenodo `15900394`（58.06 GB MIT）；QMUL `DEAP`/`AMIGOS` 旧链接现重定向至学院首页；`MAHNOB /hci-tagging/` 返回 404（根域名 200）；检索结果中 `zenodo:4452140`（实为新冠心肌论文）与 `zenodo:14925766`（实为鱼类 FASTA）均已核伪剔除。")
    lines.append("")

    # Section 1: Summary tables
    lines.append("## 1. 分维度汇总统计（由 JSONL 自动重算）")
    lines.append("")
    lines.append("### 1.1 按仓库 / 访问层级 / 主模态 / 原始度 / 同步证据梯级")
    lines.append("")
    lines.append("| 统计维度 | 类别 | 条目数 |")
    lines.append("| --- | --- | --- |")
    for k, v in st["by_repo_grp"].items():
        lines.append(f"| 仓库分组 | `{k}` | {v} |")
    for k, v in st["by_acc"].items():
        lines.append(f"| 访问层级 | `{k}` | {v} |")
    for k, v in st["by_mod"].items():
        lines.append(f"| 主模态 | `{k}` | {v} |")
    for k, v in st["by_raw"].items():
        lines.append(f"| 原始/处理声明 | `{k}` | {v} |")
    for k, v in st["by_sync"].items():
        lines.append(f"| 同步证据梯级 | `{k}` | {v} |")
    for k, v in st["by_verif"].items():
        lines.append(f"| 核验等级 | `{k}` | {v} |")
    lines.append("")
    lines.append("> **规模口径警示：** 上述 `storage_gb_declared` 中 **NSRR 全系 DUA 队列公开网页不披露总 GB/总小时数**，仅可在申请通过后通过 `nsrr` CLI 枚举文件表获得精确值；`n_subjects` 亦未跨队列去重（如 `SHHS`/`MESA`/`MrOS` 可能独立，但 `RASP` 分期器基于 `NCHSDB` 训练 [仍建议核查 5 中心独立性]、`MNC` 与 `STAGES`/`APOE`、`HMC` 与 `PSG-IPA`、`RAS` 与 `FLS` 均已标注需排查人群重叠）。")
    lines.append("")

    # Section 2: Brain-Heart synchronized cohorts (Prof. Ding)
    lines.append("## 2. 脑-心真同步核心队列（服务「事件后脑-心恢复时差」假设）")
    lines.append("")
    lines.append("满足 **同一人、同一时段、同时含 EEG 与 ECG/PPG/BVP** 的候选如下（按 `L3` 硬件时钟同容器优先）：")
    lines.append("")
    lines.append("| ID | 名称 | 访问层级 | 同步级 | 关键模态 | 被试 / 记录 | 采样率 (Hz) | 事件/恢复相关性 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    bh_rows = sorted(
        [
            r for r in rows
            if any("EEG" in m for m in r["modalities_present"])
            and any(("ECG" in m or "PPG" in m or "BVP" in m) for m in r["modalities_present"])
        ],
        key=lambda x: (0 if x["sync_evidence_level"] == "L3_shared_container_or_hardware_clock" else 1, 0 if x["access_tier"] == "open_direct" else 1, -(x["n_subjects"] or 0)),
    )
    for r in bh_rows:
        note = " | ".join(r["clinical_or_task_labels"][:3])
        if r["dataset_id"] in INTRA_TRACK_NON_UNIQUE_IDS:
            note += " (镜像/子集)"
        lines.append(
            f"| [{r['dataset_id']}]({r['primary_url']}) | {md_esc(r['name'][:46])} | `{r['access_tier']}` | `{r['sync_evidence_level'][:2]}` | "
            f"{md_esc(', '.join(r['modalities_present'][:6]))} | {fmt_opt(r['n_subjects'])} / {fmt_opt(r['n_recordings'])} | "
            f"{md_esc(str(r['sampling_rate_hz'] or '未披露')[:28])} | {md_esc(note)} |"
        )
    lines.append("")
    lines.append("**第一阶段最优先验证路线建议：**")
    lines.append("1. **立即可跑（零审批 `open_direct`）：** `physionet:challenge-2018`（1,985 人全导联 PSG，含微觉醒 RERA/呼吸暂停事件标注——天然检验事件后脑电与心率恢复时差！）、`physionet:capslpdb`（108 例含 CAP 周期交替模式与癫痫/RBD/PLM）、`physionet:hmc-sleep-staging`（151 例 256 Hz）、`physionet:ucddb`（25 例 PSG+3 导 Holter）、`zenodo:15900394` DOD-H/DOD-O（80 例 5 专家标注，MIT）、以及 **`physionet:neuro-stress-resilience-hci`**（2026-02 新发，自带 Stress 1→Recovery 1→Stress 2→Recovery 2 受控恢复段！）。注：`physionet:i-care/2.1/` 文件已移除，勿列入直下计划，需改走 BDSP `bdsp:icare-v2`（Credentialed Access）。")
    lines.append("2. **DUA 批下后放大规模（主战场）：** `nsrr:shhs`（8,444 晚，双次随访）、`nsrr:mros`（3,933 晚）、`nsrr:nchsdb`（3,984 晚+560 万 EHR）、`nsrr:mesa`（2,237 人，同时含 EEG+EOG+EMG+ECG+Pleth！）、`nsrr:mnc`（~3,000 晚）、`nsrr:stages`（1,500 人，商用亦许可）、`nsrr:wsc`（1,500 人纵向）、`nsrr:chat`（1,232+ 基线儿童）、`nsrr:cfs`（735 例）、`nsrr:apoe`（712 例）。")
    lines.append("")

    # Section 3: Missing-modality robustness (Prof. Liu)
    lines.append("## 3. 缺模态鲁棒性评估核心队列（服务缺模态评估需求）")
    lines.append("")
    lines.append("评估「完整多模态训练 → 推理时随机/结构化遮蔽某一路信号」需要 **通道完备且临床/穿戴互补** 的真同步数据集：")
    lines.append("- **院内/居家全通道 PSG（可逐路遮蔽 EEG / EOG / EMG / ECG / PPG / Resp / SpO2）：** `nsrr:mesa`（**7 类信号齐备**：EEG+EOG+EMG+ECG+Pleth/PPG+Resp+SpO2）、`nsrr:chat`、`nsrr:homepap`、`nsrr:abc`、`nsrr:mnc`（含 ETCO2）、`physionet:challenge-2018`（1,985 例 13 导 `open_direct`）、`physionet:cps-dataset-sleep`（最多 36 原始+23 衍生通道，81 类事件）。")
    lines.append("- **临床金标准 ↔ 消费级可穿戴双端跨设备对齐（检验极度缺模态退化）：** `physionet:dreamt` v2.2.0（**100 例 Empatica E4 + 临床 PSG 时间对齐**，64/100 Hz，Restricted DUA）、`physionet:bidsleep-dataset`（47 人 253 夜 Dreem 2 + Apple Watch，`open_direct`）、`physionet:sleep-accel`（31 人 Apple Watch + PSG 标签，`open_direct`）、`uci:wesad`（胸带 RespiBAN 700 Hz + 手腕 E4，交叉引用 `ppg-scout`）、`openneuro:ds005555` BOAS（临床 PSG + 可穿戴头带双采，交叉引用 `openneuro-eeg`）。")
    lines.append("- **临床多参数重症监护（缺某波形仍保 EHR/其余流）：** `physionet:vitaldb`（6,388 例手术，BIS+ECG+PPG+ABP+CO2+化验，`open_direct`）、`physionet:mc-med`（118,385 次急诊，ECG+PPG+Resp+EHR，DUA）、`physionet:mimic3wdb-matched`（10,282 人，2.4 TB `open_direct` 波形+可配对 MIMIC-III EHR）。")
    lines.append("")

    # Section 4: Clinical comorbidities, CVD, diabetes, mortality & diagnostic text (Dr. Huang)
    lines.append("## 4. 临床共病、心血管/代谢/糖尿病、死亡率与诊断文本清单（服务下游临床发现需求）")
    lines.append("")
    lines.append("| 研究目标 | 代表队列（ID 与实测链接） | 关键临床结局 / 标签 | 访问与备注 |")
    lines.append("| --- | --- | --- | --- |")
    lines.append("| **心血管事件 / 卒中 / 死亡率** | [nsrr:shhs](https://sleepdata.org/datasets/shhs), [nsrr:mesa](https://sleepdata.org/datasets/mesa), [nsrr:mros](https://sleepdata.org/datasets/mros), [nsrr:sof](https://sleepdata.org/datasets/sof), [nsrr:wsc](https://sleepdata.org/datasets/wsc), [nsrr:riccadsa](https://sleepdata.org/datasets/riccadsa), [nsrr:lofthf](https://sleepdata.org/datasets/lofthf) | 冠心病(CHD)、卒中、全因/心血管死亡率、亚临床动脉硬化、心梗、再血管化、HFrEF 住院 | 均为 NSRR `credentialed_dua`；`heartbeat` 为 HSAT 无常规 EEG；`riccadsa` 全员 HSAT 且 OSA 亚组（AHI≥5）另含 Embla A10 全导 PSG |")
    lines.append("| **糖尿病 / 血糖波动 / 代谢** | [physionet:big-ideas-glycemic-wearable](https://physionet.org/content/big-ideas-glycemic-wearable/1.1.3/), [nsrr:msp](https://sleepdata.org/datasets/msp), [nsrr:apoe](https://sleepdata.org/datasets/apoe), [nsrr:wsc](https://sleepdata.org/datasets/wsc), [nsrr:chat](https://sleepdata.org/datasets/chat), [nsrr:bestair](https://sleepdata.org/datasets/bestair) | Dexcom G6 CGM 间质血糖+HbA1c（糖尿病前期）、妊娠/既往高血压与糖尿病、ApoE ε4 与血脂(LDL/HDL/甘油三酯)、代谢功能障碍 | `big-ideas` `open_direct` 34.1 GB（与 `ppg-scout` 重叠，勿重计） |")
    lines.append("| **神经退行 / 痴呆 / 发作性睡病 / 昏迷** | [nsrr:naps](https://sleepdata.org/datasets/naps), [nsrr:haassa](https://sleepdata.org/datasets/haassa), [nsrr:mnc](https://sleepdata.org/datasets/mnc), [nsrr:dnspn](https://sleepdata.org/datasets/dnspn), [bdsp:icare-v2](https://bdsp.io/content/bdsp-icare/2.0/)（替代已下架 [physionet:i-care](https://physionet.org/content/i-care/2.1/)）, [physionet:cves](https://physionet.org/content/cves/1.0.0/), [physionet:capslpdb](https://physionet.org/content/capslpdb/1.0.0/) | RBD 前驱突触核蛋白病(PD/DLB/MSA)、AD/痴呆、T1N 发作性睡病、心脏骤停昏迷 CPC 预后、缺血性卒中、NFLE 癫痫 | `cves`/`capslpdb` 为 `open_direct`；`physionet:i-care/2.1/` 已下架移除，迁移版 `bdsp:icare-v2` 为 `credentialed_dua`（公开头仅确证 EEG） |")
    lines.append("| **含诊断文本 / 病历报告链接** | [nsrr:nchsdb](https://sleepdata.org/datasets/nchsdb)（镜像 `physionet:nch-sleep`）, [physionet:mc-med](https://physionet.org/content/mc-med/1.0.1/), [physionet:mghdb](https://physionet.org/content/mghdb/1.0.0/), [physionet:mimic3wdb-matched](https://physionet.org/content/mimic3wdb-matched/1.0/), [physionet:mimic4wdb](https://physionet.org/content/mimic4wdb/0.1.0/) | NCH 含 560 万条 EHR 记录+技师异常描述；MC-MED 含自由文本放射学报告与分诊记录（70,545 人 / 118,385 次就诊，其中 83,623 次含波形）；MGHDB 含 Patient Guide 诊断/ECG 判读；MIMIC 波形配对可经 `SUBJECT_ID` 关联独立受控临床库 ICD/出院小结 | 共 6 条（5 主源+1 镜像）标 `has_diagnostic_text=true`；注 `mimic3wdb-matched`/`mimic4wdb` 波形仓本身不含文本（`ppg-scout` 标 `False`），待 `master-synthesis` 统一口径 |")
    lines.append("")

    # Section 5: Access timeline & license risk
    lines.append("## 5. 获取周期与许可证合规清单（`open_direct` vs DUA）")
    lines.append("")
    lines.append("| 通道 | 代表数据集 | 所需步骤与周期说明 | 重要许可红线 |")
    lines.append("| --- | --- | --- | --- |")
    lines.append("| **`open_direct`（立即可用）** | PhysioNet Open Access 多数集（`challenge-2018`, `vitaldb`, `mimic3wdb`, `capslpdb`, `hmc-sleep-staging`, `sleep-edfx`, `bidsleep-dataset`, `neuro-stress-resilience-hci` 等，43/43 实测 `/files/` HTTP 200）、Zenodo `15900394`/`7852426`/`4002038`/`4501988`/`Eye-BCI`、Figshare `CASE`/`WAY-EEG-GAL`、ISRUC | 无需人工审批，可直接通过 HTTPS / AWS S3 / `nsrr`（仅 `coxfell2020`, `sleepaccel`）下载 | **非商用警示：** `movers`, `eeg-eye-gaze-data`, `eeg-eye-gaze-for-fls-tasks`, `wearable-exercise-frailty` 为 `CC-BY-NC-SA 4.0`；**许可冲突：** `challenge-2018` 侧边栏 `ODC-By v1.0` vs 正文 `CCAL 3.0`；`propofol-anesthesia-dynamics` 与 `sleep-dep-hemo-cog`（未纳入本表 111 套）标 Open Access 但挂 `Contributor Review Health Data License 1.5.0`；注：`physionet:i-care/2.1/` 已下架移除！ |")
    lines.append("| **`open_registration`（注册+在线签 DUA，无 CITI）** | PhysioNet 页面标 `\"Restricted Access\"` 的 3 套：`physionet:dreamt` v2.2.0、`physionet:multimodal-surgery-anesthesia`、`physionet:virtual-reality-piloting` | 免费账号 + 在线签 Restricted Health Data DUA 1.5.0（无需 CITI 审查，与 `eeg-other` 赛道口径统一） | 注意：`dreamt` v2.2.0 并非 `open_direct`！ |")
    lines.append("| **`credentialed_dua`（免费但需审批/CITI）** | **NSRR 全系 32 套人体队列**（含 `shhs`, `mesa`, `mros`, `nchsdb`, `rasp`, `mnc`, `stages`, `wsc` 等）、BDSP `bdsp:icare-v2` 及 PhysioNet `mc-med`, `cps-dataset-sleep`, `nch-sleep` | NSRR 需免费注册账号并提交项目用途签 DUA（`sleepdata.org` 首页 2026-12-18 公告确认下载服务已恢复）；PhysioNet/BDSP Credentialed 需 CITI 伦理培训证书 + 签 DUA | **非商用限制红线：** `nsrr:cfs`、`nsrr:nchsdb`、`nsrr:disecad`、`nsrr:luna-grins` 明确 **仅限非商用（non-commercial use only）**；**`nsrr:stages` 明确允许商用与非商用**；`nsrr:luna-grins` **`/v2` 为刻意注入损坏数据的教学集，研究训练只能用 `/v1`！** |")
    lines.append("| **`restricted_application`（逐案/PI 审批或失效/迁址）** | `nsrr:fdcsr`（需 Dr. Klerman 预审批问卷）、`borealis:mass`（机构注册+伦理/DUA）、`zenodo:546113` DREAMER、`zenodo:3931963` K-EmoCon、`ext:mped`、`ext:seed-vig`、`ext:deap`/`amigos`/`mahnob-hci` 及已下架 `physionet:i-care` | 周期不定且受门户状态影响；`DEAP`/`AMIGOS` 旧 QMUL 网址实测已重定向，`MAHNOB /hci-tagging/` 实测 404 | 切勿将此类设为第一阶段关键路径依赖 |")
    lines.append("")

    # Section 6: Cross-track deduplication matrix
    lines.append("## 6. 跨赛道去重总表（严格对接 OpenNeuro / ECG / PPG / EMG / EEG-Other）")
    lines.append("")
    lines.append("### 6.1 轨内镜像与子集（严禁相加）")
    lines.append("- `nsrr:nchsdb` ↔ `physionet:nch-sleep`（**完全镜像**，3,984 研究 / 3,673 儿童，*Scientific Data* 2022 确认双库发布）。")
    lines.append("- `nsrr:shhs` ⊃ `physionet:shhpsgdb`（93.6 MB 早期子集）。")
    lines.append("- `physionet:sleep-accel` ↔ `nsrr:sleepaccel`（**完全镜像**，31 人 Apple Watch+PSG 标签）。")
    lines.append("- `physionet:sleep-edfx` ⊃ `physionet:sleep-edf`（2002 早期子集）。")
    lines.append("- `physionet:mimic3wdb`（6.7 TB）⊃ `physionet:mimic3wdb-matched`（2.4 TB）；`physionet:slpdb` ⊃ `physionet:santa-fe`（573 KB，仅 `slp60`）。")
    lines.append("- `physionet:vitaldb` ↔ `vitaldb.net`（同一队列镜像）；`PulseDB`（`ppg-scout`）派生自 `MIMIC-III + VitalDB`。")
    lines.append("- **同院/同源重叠待核对：** `nsrr:rasp`（1,637 晚 / 17,789 原始 EDF，GEI 150 人拆分出 16,116 段碎片；分期器系基于 `NCHSDB` 训练，仍建议核查站点独立性）、`nsrr:mnc`（含 `ssc`）↔ `nsrr:stages`/`nsrr:apoe`、`physionet:hmc-sleep-staging` ↔ `physionet:psg-ipa`（HMC-IPA）、`physionet:eeg-eye-gaze-data` ↔ `physionet:eeg-eye-gaze-for-fls-tasks`（均来自 Roswell Park 25 人团队，任务不同）。")
    lines.append("")
    lines.append(f"### 6.2 与 `openneuro-eeg`（冻结 488 套）交叉引用（只读核查 `阶段调研证据_待配对.json`，冻结于 `{on_ov['frozen_utc']}`）")
    lines.append("")
    lines.append("以下 OpenNeuro 数据集由 `openneuro-eeg` / `openneuro-pairing` 赛道统一计入，**本表仅作跨赛道关联索引，严禁重复计入主汇总！**")
    lines.append("")
    lines.append(f"- **同文件同时检出 EOG + ECG + EMG（共 {len(on_ov['aux_all_three_eog_ecg_emg'])} 套，其中连续非冲突 2 套为 `ds004024` 与 `ds004279`）：**")
    for x in on_ov["aux_all_three_eog_ecg_emg"]:
        lines.append(f"  - [{x['id']}@{x['tag']}](https://openneuro.org/datasets/{x['id']}/versions/{x['tag']})：{md_esc(x['name'][:65])}（sub={x['subjects']}, main={x['main']}, sfn={x['same_file_nonconflict']}, {round((x['known_bytes'] or 0)/1e9, 2)} GB, {x['license']}）")
    lines.append(f"- **含独立 `*_physio.tsv[.gz]` 文件（共 {len(on_ov['physio_18_datasets'])} 套，详见 `@openneuro-auditor` #10 关于 `ds005540` Unix Epoch 绝对时间戳与 `ds007169/7262` `ecg/` 警告）：** 代表多模态重点项包括 `ds008302@1.0.4`（124 人 EEG+PPG+ECG+眼动，209.3 GB，CC0）、`ds005540@1.0.7` EmoEEG-MC（59 人 EEG+GSR+PPG，50.6 GB）、`ds007554@1.0.0`（30 人 EEG+fNIRS+ECG）、`ds005185@1.0.2` EESM19（20 人耳道睡眠 EEG+EOG+EMG+体动，275.6 GB）、`ds007169/ds007262`（18 人 EEG+`ecg/`）、`ds006374`/`ds006768`/`ds008257`（眼动）。")
    lines.append(f"- **OpenNeuro 睡眠/PSG 重点项（交叉索引，不含小鼠 `ds006366`）：** `ds005555@1.1.3` **BOAS**（128 sub / 256 EDF / 35.91 GB，已单列为跨轨引用行防重计）、`ds003768@1.0.13`（33 人同时 EEG-fMRI 睡眠含 ECG+EOG，70.1 GB）、`ds005127@2.0.3`（16 人睡眠含 ECG+EMG，418.4 GB）、`ds005207@1.0.0`（20 人 cEEGrid 睡眠含 ECG+EMG+EOG，30.6 GB）、`ds006576@1.0.5`（67 人 REM 睡眠含 EOG+ECG+EMG，59.6 GB）、`ds007181@1.0.1`（59 人带状疱疹 PSG/EEG+EMG+EOG+MRI，22.3 GB）。")
    lines.append(f"- **OpenNeuro 其他物理模态文件（`emg`/`nirs`/`motion`/`meg`/`ieeg`，共 {len(on_ov['other_signal_modalities'])} 套）：** 重点如 `ds005873@1.1.0` SeizeIT2（125 人，2,804 个 `emg` 文件！）、`ds004514@1.1.2`（EEG+fNIRS 同步声明）。")
    lines.append("")
    lines.append("### 6.3 与 `ecg` / `ppg` / `emg` / `eeg-other` 赛道重叠清单")
    lines.append("")
    lines.append("- **轨内/跨轨同时重叠说明：** `physionet:mimic3wdb-matched` 与 `openneuro:ds005555` 同时属于「轨内非唯一（7 套）」与「跨轨重叠（28 套）」，故 `104 - 28 + 2 = 78`（严格非跨轨唯一主源）。")
    lines.append("凡 `overlap_or_dedup_notes` 以 `CROSS-TRACK_OVERLAP:` 或 `CROSS-TRACK_DUPLICATE_WITH:` 开头的条目（共 "
                 f"**{st['cross_track_flagged']} 套**）均已在 JSONL/TSV 中机械打标，供二阶段总表一键去重：`vitaldb`, `mimic3wdb`, `mimic3wdb-matched`, `mimic4wdb`, `mc-med`, `mghdb`, `autonomic-aging-cardiovascular`, `dreamt`, `big-ideas-glycemic-wearable`, `pulse-transit-time-ppg`, `auricle`, `finger-pip-database`, `scientisst-move-biosignals`, `wearable-device-dataset`, `brain-wearable-monitoring`, `consumer-grade-wearables`, `multimodal-gait-dataset`, `motion-artifact`, `qol-stress`, `wearable-exercise-frailty`, `bdsp:icare-v2`, `deap`, `mahnob-hci`, `amigos`, `seed-vig`, `wesad`, `way-eeg-gal`, `openneuro:ds005555`。")
    lines.append("")
    lines.append("> **单位说明：** `storage_gb_declared` 汇总中 PhysioNet 页面标称值多为二进制/展示近似 `GB/TB`、Zenodo 与 Figshare 由 REST API 精确字节 `/1e9`（十进制 GB）计算；严禁将未披露值（`null`）视作 0。")
    lines.append("")

    # Section 7: Excluded & falsified items
    lines.append("## 7. 已核查并显式排除 / 纠偏清单（防误入与反幻觉留痕）")
    lines.append("")
    lines.append(f"### 7.1 NSRR 官网全量 55 套中的排除项（35 套纳入 + 10 套非人类 + 10 套非 PSG = 55）")
    lines.append("**非人类实验动物队列（10 套，严禁混入人体基座模型训练总量）：**")
    for slug, nm, sp in NSRR_EXCLUDED_NONHUMAN:
        lines.append(f"- `{slug}` ({md_esc(nm)}) — **{sp}**")
    lines.append("")
    lines.append("**非 PSG / 问卷 / 体动 / 教学示例（10 套）：**")
    for slug, nm, why in NSRR_EXCLUDED_NON_PSG:
        lines.append(f"- `{slug}` ({md_esc(nm)}) — {why}")
    lines.append("")
    lines.append("### 7.2 PhysioNet 及外部检索误命中 / 纠偏项")
    lines.append("- **`physionet:eye-tracking-ecg` / `physionet:mimic-eye-multimodal-datasets`**：实为**医生阅片时的眼动轨迹**（看 12 导联 ECG 图片/胸片），非同一被试同步生理信号，已排除！")
    lines.append("- **`physionet:apnea-ecg`**（70 例纯单导 ECG 睡眠呼吸暂停，归 `ecg-scout`）与 **`physionet:santa-fe`**（573 KB，派生自 `slpdb/slp60`，防重计）。")
    lines.append("- **`physionet:target-map`**（2026-10，24 例神经重症 TCD+ABP+ECG，Restricted Access；核验时发现其官网 `Data Description` 误留助手草稿文本 `Anthropic Claude 4.5 Haiku Thoughts`，暂不入核心计数表）。")
    lines.append("- **假/失效 Zenodo ID 纠偏：** `zenodo:4452140` 实为新冠心肌蛋白论文数据集（非 EEGlass）；`zenodo:14925766` 实为鱼类基因组 FASTA（非 Eye-BCI）；`zenodo:3775468` 非 K-EmoCon（真实 ID 为 `zenodo:3931963`）；`zenodo:2532900` 与 `zenodo:11190930` 实测超时未响应，不入已核实计数表。")
    lines.append("")

    # Section 8: Complete Master Table
    lines.append(f"## 8. 全部 {st['total']} 套已核验数据集总表（含可点击官方链接）")
    lines.append("")
    lines.append("| dataset_id | 名称 | 仓库 | 主模态 | 访问层级 | 同步级 | 被试 / 记录 | GB (声明) | 许可 / 冲突说明 | 去重标签 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in rows:
        gb_s = "未披露" if r["storage_gb_declared"] is None else f"{r['storage_gb_declared']:g}"
        tag = "跨轨重叠" if "CROSS-TRACK_" in r["overlap_or_dedup_notes"] else (
            "轨内镜像/子集" if r["dataset_id"] in INTRA_TRACK_NON_UNIQUE_IDS else "唯一主源"
        )
        lines.append(
            f"| [{r['dataset_id']}]({r['primary_url']}) | {md_esc(r['name'][:44])} | {md_esc(r['repository'][:18])} | "
            f"`{r['primary_modality']}` | `{r['access_tier']}` | `{r['sync_evidence_level'][:2]}` | "
            f"{fmt_opt(r['n_subjects'])} / {fmt_opt(r['n_recordings'])} | {gb_s} | "
            f"{md_esc(str(r['license'])[:38])} | {tag} |"
        )
    lines.append("")
    lines.append("---")
    lines.append(f"*产物生成：`audit_multimodal.py`（作者代理：`multimodal-scout`，2026-12-22 UTC+8）。运行 `python audit_multimodal.py --self-test` 可复现全部 schema、逐字证据子串、JSONL==TSV==MD 算术校验与 10 项阴性对照。*")
    lines.append("")
    return "\n".join(lines)


def check_artifacts(jsonl_path=JSONL_PATH, tsv_path=TSV_PATH, md_path=MD_PATH, corpus=None):
    errors = []
    for p in (jsonl_path, tsv_path, md_path):
        if not p.exists():
            errors.append(f"Missing artifact: {p}")
            return errors
        bom_err = check_no_bom(p)
        if bom_err:
            errors.append(bom_err)
    if errors:
        return errors

    rows = [json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    errors.extend(validate_records(rows, corpus, check_excerpts=corpus is not None))

    # Cross-check JSONL == TSV
    with tsv_path.open("r", encoding="utf-8", newline="") as f:
        reader = list(csv.reader(f, delimiter="\t"))
    if not reader:
        errors.append("TSV is empty")
        return errors
    if reader[0] != SCHEMA_FIELDS:
        errors.append(f"TSV header mismatch: {reader[0]}")
    if len(reader) - 1 != len(rows):
        errors.append(f"Row count mismatch JSONL={len(rows)} vs TSV={len(reader)-1}")
    else:
        for r, trow in zip(rows, reader[1:]):
            if trow[0] != r["dataset_id"]:
                errors.append(f"TSV order/id mismatch: {trow[0]} vs {r['dataset_id']}")
            for ci, k in enumerate(SCHEMA_FIELDS):
                v = r[k]
                if isinstance(v, list):
                    exp = "; ".join(v)
                elif isinstance(v, bool):
                    exp = "true" if v else "false"
                elif v is None:
                    exp = ""
                else:
                    exp = str(v)
                if trow[ci] != exp:
                    errors.append(f"{r['dataset_id']}.{k}: TSV={trow[ci]!r} != JSONL={exp!r}")

    # Cross-check JSONL == MD stats marker
    st = compute_stats(rows)
    md_text = md_path.read_text(encoding="utf-8")
    m = re.search(r"<!-- STATS: (.*?) -->", md_text)
    if not m:
        errors.append("MD missing <!-- STATS: ... --> marker")
    else:
        kv = dict(re.findall(r"(\w+)=([0-9.]+)", m.group(1)))
        checks = {
            "total": str(st["total"]),
            "unique_intra": str(st["unique_intra"]),
            "non_unique_intra": str(st["non_unique_intra"]),
            "cross_track": str(st["cross_track_flagged"]),
            "strict_non_cross_unique": str(st["strict_non_cross_unique"]),
            "multimodal": str(st["multimodal_count"]),
            "single_modal": str(st["single_modal_count"]),
            "bh_count": str(st["bh_count"]),
            "bh_l3": str(st["bh_l3_count"]),
            "diag_text": str(st["diag_text_count"]),
            "open_direct": str(st["by_acc"].get("open_direct", 0)),
            "open_registration": str(st["by_acc"].get("open_registration", 0)),
            "credentialed_dua": str(st["by_acc"].get("credentialed_dua", 0)),
            "restricted_application": str(st["by_acc"].get("restricted_application", 0)),
            "gb_uniq": str(st["gb_uniq"]),
            "gb_open_uniq": str(st["gb_open_uniq"]),
            "gb_non_cross": str(st["gb_non_cross"]),
        }
        for k, exp in checks.items():
            if kv.get(k) != exp:
                errors.append(f"MD STATS mismatch for {k}: md={kv.get(k)!r} != recomputed={exp!r}")

    # Check total table rows in MD Section 8 matches JSONL count
    sec8_idx = md_text.find("## 8. 全部")
    if sec8_idx == -1:
        errors.append("MD missing Section 8 table")
    else:
        sec8_rows = re.findall(r"^\| \[[^\]]+\]\(https?://", md_text[sec8_idx:], flags=re.M)
        if len(sec8_rows) != len(rows):
            errors.append(f"MD Section 8 row count={len(sec8_rows)} != JSONL={len(rows)}")

    return errors


def run_self_test():
    corpus = load_cache_corpus()
    rows = build_records()
    print(f"[INFO] Loaded {len(rows)} records; cache corpus len={len(corpus):,} chars")

    # Positive check on live records
    pos_errs = validate_records(rows, corpus, check_excerpts=True)
    if pos_errs:
        print(f"[FAIL] Primary records failed validation ({len(pos_errs)} errors):")
        for e in pos_errs[:30]:
            print("  -", e)
        return 1
    print("[PASS] All primary records pass 30-field schema + verbatim cache excerpt checks!")

    # Positive check on disk artifacts
    art_errs = check_artifacts(corpus=corpus)
    if art_errs:
        print(f"[FAIL] Artifact check failed ({len(art_errs)} errors):")
        for e in art_errs[:30]:
            print("  -", e)
        return 1
    print("[PASS] On-disk JSONL == TSV == MD + zero BOM check passed!")

    # 10 Negative Controls — prove validator actually catches broken inputs!
    neg_tests = []

    def clone_one():
        return [json.loads(json.dumps(rows[0]))]

    # NC1: Missing required field
    b1 = clone_one()
    del b1[0]["license"]
    neg_tests.append(("NC1_missing_field", lambda: validate_records(b1, corpus, True)))

    # NC2: Forbidden L4_waveform_verified_sync
    b2 = clone_one()
    b2[0]["sync_evidence_level"] = "L4_waveform_verified_sync"
    neg_tests.append(("NC2_forbidden_L4_sync", lambda: validate_records(b2, corpus, True)))

    # NC3: Invalid access_tier enum
    b3 = clone_one()
    b3[0]["access_tier"] = "free_maybe"
    neg_tests.append(("NC3_bad_access_tier", lambda: validate_records(b3, corpus, True)))

    # NC4: is_multimodal=True with only 1 modality
    b4 = clone_one()
    b4[0]["modalities_present"] = ["EEG"]
    b4[0]["is_multimodal"] = True
    neg_tests.append(("NC4_multimodal_lie", lambda: validate_records(b4, corpus, True)))

    # NC5: Hallucinated evidence_excerpt not in cache
    b5 = clone_one()
    b5[0]["evidence_excerpt"] = "This dataset definitely contains 999999 patients fabricated by an LLM."
    neg_tests.append(("NC5_fabricated_excerpt", lambda: validate_records(b5, corpus, True)))

    # NC6: Duplicate dataset_id
    b6 = [json.loads(json.dumps(rows[0])), json.loads(json.dumps(rows[0]))]
    neg_tests.append(("NC6_duplicate_id", lambda: validate_records(b6, corpus, True)))

    # NC7: Tampered MD stats count
    with tempfile.TemporaryDirectory() as td:
        tmd = Path(td) / "bad.md"
        tmd.write_text(MD_PATH.read_text(encoding="utf-8").replace(f"total={len(rows)}", f"total={len(rows)+7}"), encoding="utf-8")
        res7 = check_artifacts(JSONL_PATH, TSV_PATH, tmd, corpus=corpus)
        neg_tests.append(("NC7_tampered_md_total", lambda r=res7: r))

    # NC8: UTF-8 BOM injection
    with tempfile.TemporaryDirectory() as td:
        tbom = Path(td) / "bom.jsonl"
        tbom.write_bytes(b"\xef\xbb\xbf" + JSONL_PATH.read_bytes())
        res8 = check_artifacts(tbom, TSV_PATH, MD_PATH, corpus=corpus)
        neg_tests.append(("NC8_utf8_bom", lambda r=res8: r))

    # NC9: Null license
    b9 = clone_one()
    b9[0]["license"] = None
    neg_tests.append(("NC9_null_license", lambda: validate_records(b9, corpus, True)))

    # NC10: is_multimodal=False paired with L2 sync
    b10 = clone_one()
    b10[0]["modalities_present"] = ["EEG"]
    b10[0]["is_multimodal"] = False
    b10[0]["sync_evidence_level"] = "L2_same_subject_or_session_name"
    neg_tests.append(("NC10_single_modal_L2", lambda: validate_records(b10, corpus, True)))

    failed_nc = 0
    for name, fn in neg_tests:
        errs = fn()
        if not errs:
            print(f"[FAIL] Negative control {name} DID NOT catch injected defect!")
            failed_nc += 1
        else:
            print(f"[PASS] Negative control {name} caught defect: {errs[0][:90]}")

    if failed_nc:
        return 1
    st = compute_stats(rows)
    print(f"[SUMMARY] ALL CHECKS PASSED: total={st['total']} unique_intra={st['unique_intra']} cross_track={st['cross_track_flagged']} bh_l3={st['bh_l3_count']} gb_uniq={st['gb_uniq']} gb_open_uniq={st['gb_open_uniq']}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if not any((args.build, args.check, args.self_test)):
        args.build = True

    corpus = load_cache_corpus()
    if args.build:
        rows = build_records()
        errs = validate_records(rows, corpus, check_excerpts=True)
        if errs:
            print(f"[ERROR] Build validation failed ({len(errs)} errors):", file=sys.stderr)
            for e in errs:
                print("  -", e, file=sys.stderr)
            sys.exit(1)
        write_outputs(rows)
        st = compute_stats(rows)
        print(f"[BUILT] {len(rows)} records -> {JSONL_PATH.name}, {TSV_PATH.name}, {MD_PATH.name}")
        print(json.dumps(st, ensure_ascii=False, indent=2))

    if args.check:
        errs = check_artifacts(corpus=corpus)
        if errs:
            print(f"[FAIL] --check failed ({len(errs)}):", file=sys.stderr)
            for e in errs:
                print("  -", e, file=sys.stderr)
            sys.exit(1)
        print("[PASS] --check passed")

    if args.self_test:
        sys.exit(run_self_test())


if __name__ == "__main__":
    main()
