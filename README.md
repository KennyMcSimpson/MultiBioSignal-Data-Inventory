# MultiBioSignal — Public Biosignal Dataset Inventory & Companion Ecosystems (v2.0)

<!-- Bilingual (EN / ZH) Public Metadata, Companion Ecosystems & Sizing Package -->

> **Repositories / 双端仓库**：[GitHub Repository](https://github.com/KennyMcSimpson/MultiBioSignal-Data-Inventory) · [Hugging Face Dataset Viewer](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)  
> **Status / 状态**：Release v2.0 — Full 7-track deduplicated inventory + 4 Round-2 companion & retrospective-audit tracks.  
> **Generated UTC**：`2026-12-22T03:01:51+00:00` | **Schema**：`master_v2.0` | **FM Benchmarks**：**36** models  
> **Scope / 范围**：Metadata, provenance, deduplication maps, companion non-signal indexes, published FM scaling benchmarks, and reproducible compute/storage sizing **only**. No raw clinical waveforms or private hospital data are redistributed.

## Overview (English)

**MultiBioSignal v2.0** is a live-verified, deduplicated public physiological signal catalog paired with exhaustive audits of **non-signal companion ecosystems** (clinical reports/QA/transcripts, EHR/lab/comorbidity tables, linked CXR/MRI imaging, stimuli, eye-tracking, 3D kinematics, and full OpenNeuro BIDS companion trees). Every record is grounded in primary official portals, APIs, papers, or headers with verbatim `evidence_excerpt` and UTC verification timestamps; unreported metrics stay `null` / `not_reported`.

### Key Deduplicated Totals (`canonical_primary`)

- **Total Catalog Rows (incl. supersets/derived/duplicates)**: **937**
- **Canonical Unique Primary Datasets**: **818**
- **Declared Subjects (known sum)**: **3,348,418** (756 datasets reporting)
- **Declared Recordings (known sum)**: **15,532,120** (711 datasets reporting)
- **Declared Hours (incl. MIMIC-III rounded 3M h claim)**: **3,725,162.67 h** (402 datasets reporting)
- **Declared Hours (excl. MIMIC-III rounded 3M h)**: **725,162.67 h** (`open_direct`: **691,631.47 h**)
- **Declared Storage (GB/GiB mixed units noted per row)**: **47,466.84 GB/GiB** (700 datasets reporting)
- **Strictly Commercial-Clear Subset**: **745 / 818** datasets (**82,814.85 h** excl. MIMIC-III rounded 3M h)
- **Shared-Container/Hardware-Clock Sync (`L3`)**: **244** datasets (`L4 = 0`, never claimed without waveform alignment verification)
- **Multimodal Datasets**: **363** | **Diagnostic Text Linked**: **11** | **Published FM Benchmarks**: **36**

### Round 2 Companion Ecosystems & Retrospective Audit (New in v2.0)

| Release v2.0 Track | Records / Scope | Key Verified Highlights | Report |
| --- | ---: | --- | --- |
| `companions/signal-text-qa` | **76** datasets | Auth: clinical=`23`, stimulus/transcript=`27`, template=`12`, LLM-synth=`9`, mixed=`5`; `has_diagnostic_text=16`; new vs v1=`23` | [Text/QA Report](companions/signal-text-qa/生理信号配对文本_报告_QA数据集调研.md) |
| `companions/companion-clinical-ehr` | **60** entries (`55` data + `5` harnesses) | Linked EHR/labs/CXR/MRI/stimuli/eye-tracking/kinematics/scoring; `open_direct=23`, `has_diagnostic_text=8` | [EHR/Companion Report](companions/companion-clinical-ehr/生理信号关联临床EHR_影像_刺激与元数据生态调研.md) |
| `companions/openneuro-companion-files` | **488** datasets / **938,347** paths | Recovered **249,072** omitted paths; `participants.tsv=456`, `phenotype/=20`, `stimuli/=106`, `events.tsv=433`; `clinical_cohort=37`, `language=44` | [OpenNeuro 488 Report](companions/openneuro-companion-files/OpenNeuro_488套伴随非信号文件全量盘点.md) |
| `audit/retrospective-audit` | P0=`0`, P1=`6`, P2=`6` | Full v1.0 re-audit, `12` portal rechecks, live spot-checks & `63`-item enrichment patch | [Retrospective Audit](audit/retrospective-audit/昨日全量调研成果深度复查报告.md) |

### Breakdown by Modality

| Primary Modality | Canonical Datasets | Subjects (declared sum) | Recordings (declared sum) | Hours (declared sum) | Storage GB/GiB (declared sum) | Multimodal | Diagnostic Text |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ECG` | 88 | 3,027,790 | 14,539,520 | 667,171.59 | 1,643.38 | 25 | 8 |
| `EEG` | 534 | 164,942 | 490,048 | 24,524.23 | 30,861.86 | 179 | 1 |
| `EMG` | 47 | 3,020 | 228,651 | 1,096.82 | 2,056.81 | 29 | 0 |
| `EOG` | 13 | 74 | 472 | 0.00 | 224.07 | 10 | 0 |
| `MEG` | 6 | 1,843 | 3,733 | 150.00 | 2,455.34 | 5 | 0 |
| `Multimodal_Autonomic` | 32 | 2,023 | 6,144 | 2,281.36 | 324.77 | 32 | 0 |
| `PCG` | 5 | 3,034 | 9,409 | 44.48 | 2.79 | 2 | 0 |
| `PPG` | 27 | 111,046 | 220,252 | 3,027,153.62 | 7,333.61 | 26 | 1 |
| `PSG_Multimodal` | 48 | 32,938 | 33,869 | 0.00 | 398.46 | 46 | 1 |
| `RESP_EDA_Other` | 6 | 218 | 22 | 82.00 | 32.20 | 5 | 0 |
| `fNIRS` | 5 | 555 | 0 | 2.57 | 384.10 | 4 | 0 |
| `iEEG` | 7 | 935 | 0 | 2,656.00 | 1,749.45 | 0 | 0 |

### Breakdown by Access Tier

| Access Tier | Canonical Datasets | Subjects (declared) | Recordings (declared) | Hours (declared) | Storage GB/GiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 728 | 371,719 | 2,039,902 | 3,691,631.47 | 45,810.83 |
| `open_registration` | 25 | 23,086 | 129,560 | 731.06 | 1,114.26 |
| `credentialed_dua` | 44 | 2,396,321 | 12,210,914 | 32,322.05 | 4.52 |
| `restricted_application` | 21 | 557,292 | 1,151,744 | 478.09 | 537.22 |

## 项目概览（中文）

本仓库发布 **MultiBioSignal v2.0** 公开生理信号数据集全量调研（共 **937** 行 / **818** 个去重主库、**47,466.84 GB/GiB**、**244** 个 `L3` 硬件/容器同步库），并新增 **4 大 Round 2 伴随生态与独立复查轨**：信号配对文本/报告/QA（**76** 套）、临床 EHR/化验/影像/刺激/眼动/运动学/评分生态（**60** 条）、OpenNeuro **488** 套全树 **938,347** 路径伴随文件盘点，以及 v1.0 深度复查纠偏（P1=`6`）。**本仓库仅含元数据、核验脚本、去重映射与报告，不含任何原始临床波形或私有医院数据。**

- **在线 5 表交互预览**：请访问 [Hugging Face Dataset (`KennySimpson/MultiBioSignal-Data-Inventory`)](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)

### 快速导航 / Quick Links

- **总报告与摘要**：[中文总报告](master/MultiBioSignal_公开数据全量调研总报告.md) · [English Executive Summary](master/EXECUTIVE_SUMMARY_EN.md) · [Master Parquet](master/master_datasets.parquet) · [Dedup Map](master/dedup_map.json)
- **v2.0 伴随生态**：[配对文本/报告/QA](companions/signal-text-qa/生理信号配对文本_报告_QA数据集调研.md) · [临床 EHR/影像/刺激/眼动/运动学](companions/companion-clinical-ehr/生理信号关联临床EHR_影像_刺激与元数据生态调研.md) · [OpenNeuro 488 全树伴随盘点](companions/openneuro-companion-files/OpenNeuro_488套伴随非信号文件全量盘点.md)
- **对标与算力估算**：[基础模型对标报告](benchmarks/prior-fm-benchmarks/已发表生理信号基础模型数据规模对标.md) · [算力与存储估算方法](benchmarks/compute-sizing/算力与存储估算方法说明.md) · [全量估算 JSON](master/full_compute_sizing_results.json)
- **分模态报告**：[OpenNeuro EEG](modalities/openneuro-eeg/OpenNeuro_EEG_完整调研.md) · [非 OpenNeuro EEG](modalities/eeg-other/EEG_非OpenNeuro_公开数据集调研.md) · [ECG](modalities/ecg/ECG_公开数据集调研.md) · [PPG](modalities/ppg/PPG_公开数据集调研.md) · [EMG](modalities/emg/EMG_公开数据集调研.md) · [Multimodal PSG/EOG](modalities/multimodal-psg-eog/Multimodal_PSG_EOG_公开数据集调研.md) · [Other Biosignals](modalities/other-biosignals/其他生理信号模态_iEEG_fNIRS_MEG_PCG_EDA_调研.md)
- **独立红队核验**：[v1.0 Log 1](audit/verification_log.md) · [v1.0 Log 2](audit/verification_log_2.md) · [v2.0 Log R2a](audit/verification_log_r2a.md) · [v2.0 Log R2b](audit/verification_log_r2b.md) · [Retrospective Audit](audit/retrospective-audit/昨日全量调研成果深度复查报告.md) · [Modality Pack Validator](audit/verify_modality_pack.py)

## Repository Structure

```text
.
├── master/                       # Unified deduplicated catalog (Parquet/CSV/TSV/JSONL) & EN/ZH summaries
├── companions/
│   ├── signal-text-qa/           # Paired clinical reports, QA, captions, speech/reading transcripts + Parquet
│   ├── companion-clinical-ehr/   # Linked EHR/labs/CXR/MRI/stimuli/eye-tracking/kinematics/harnesses + Parquet
│   └── openneuro-companion-files/# Full 488-dataset / 938,347-path OpenNeuro companion inventory + Parquet
├── benchmarks/
│   ├── prior-fm-benchmarks/      # Published biosignal FM scaling comparison + Parquet preview
│   └── compute-sizing/           # Reproducible Token/FLOPs/VRAM/storage estimator + unit tests
├── modalities/                   # Per-modality JSONL/TSV catalogs, Chinese reports & audit scripts
├── audit/
│   ├── retrospective-audit/      # Full v1.0 re-audit, 12 portal rechecks & 63-item enrichment patch
│   ├── verification_log*.md      # Independent red-team verification receipts (v1.0 & v2.0)
│   └── verify_modality_pack.py
├── LICENSE                       # CC-BY-4.0 (docs/metadata) + MIT (scripts)
└── README.md
```

## Reproducibility

```bash
# Verify compute estimator math & negative controls
python -B benchmarks/compute-sizing/compute_estimator.py --self-test
python -B benchmarks/compute-sizing/test_compute_estimator.py

# Validate any single modality JSONL/TSV/Markdown pack
python -B audit/verify_modality_pack.py --dir modalities/ecg --jsonl ecg_datasets.jsonl --tsv ecg_datasets.tsv --md ECG_公开数据集调研.md
```

## Data Governance, Licensing & Disclaimer

- **Docs & Metadata Catalog**: [CC-BY-4.0](LICENSE) (original dataset licenses remain governed strictly by each upstream source listed in the `license` column).
- **Audit & Sizing Scripts**: [MIT](LICENSE).
- **No Raw Waveforms / Closed Benchmarks Separated**: Users must obtain individual datasets directly from their official repositories under each dataset's declared `access_tier`. Closed/proprietary benchmarks (`closed_not_public`) are strictly excluded from open-source downloadable hour totals.
- **Synchronization Honesty**: `L4_waveform_verified_sync` is **never** claimed from metadata alone; all hardware/container co-acquisitions are capped at `L3_shared_container_or_hardware_clock` until sample-level waveform alignment is verified.
