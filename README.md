# MultiBioSignal — Public Biosignal Dataset Inventory, Companion Ecosystems & Live Decoding Audit (v3.0)

<!-- Bilingual (EN / ZH) Public Metadata, Companion Ecosystems, Live Download Audit & Sizing Package -->

> **Repositories / 双端仓库**：[GitHub Repository](https://github.com/KennyMcSimpson/MultiBioSignal-Data-Inventory) · [Hugging Face Dataset Viewer (6 Parquet Configs)](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)  
> **Status / 状态**：Release v3.0 — Full 7-track deduplicated inventory + 4 Round-2 companion tracks + Round-3 **799**-dataset live download, binary waveform decoding & `L4` sync verification.  
> **Generated UTC**：`2026-12-24T02:03:47+00:00` | **Schema**：`master_v3.0` (`937×53`) | **Live Audit**：**799** probed + **90** gated = **889** rows | **FM Benchmarks**：**41** models  
> **Scope / 范围**：Metadata, provenance, deduplication maps, live download/decoding receipts, companion non-signal indexes, published FM scaling benchmarks, and reproducible compute/storage sizing **only**. No raw clinical waveforms or private hospital data are redistributed.

## Overview (English)

**MultiBioSignal v3.0** is a live-downloaded, binary-decoded, deduplicated public physiological signal catalog paired with exhaustive audits of **non-signal companion ecosystems** (clinical reports/QA/transcripts, EHR/lab/comorbidity tables, linked CXR/MRI imaging, stimuli, eye-tracking, 3D kinematics, and full OpenNeuro BIDS companion trees). In **v3.0**, all **799** `open_direct` targets (**728** canonical primary waveform datasets + **71** companion text/QA/EHR entries) were live-fetched (**159.42 GiB / 171.17 GB** across **5,512** files), decoded with pure-Python binary parsers (`EDF/BDF`, `BrainVision`, `EEGLAB`, `WFDB`, `HDF5/SNIRF/NWB`, `MAT`, `FIFF`, `GDF`, `Parquet/CSV/JSON`), verified for physical signal QC & waveform-level synchronization (**212** datasets formally upgraded to **`L4_waveform_verified_sync`**, including **81** verified **Brain–Heart `L4`** cohorts), and immediately purged (`tmp_cleanup_ok = 799/799`).

### Key Deduplicated Totals (`canonical_primary` & Live v3.0 Verification)

- **Total Catalog Rows (incl. supersets/derived/duplicates)**: **937** (`53` columns, incl. 8 new v3.0 live-audit columns)
- **Canonical Unique Primary Datasets**: **818** (`728` `open_direct` live-probed + `90` credential/registration/application gated)
- **Declared Subjects (known sum)**: **3,348,418** (756 datasets reporting)
- **Declared Recordings (known sum)**: **15,532,120** (711 datasets reporting)
- **Declared Hours (incl. MIMIC-III rounded 3M h claim)**: **3,725,162.67 h** (402 datasets reporting)
- **Declared Hours (excl. MIMIC-III rounded 3M h)**: **725,162.67 h** (`open_direct`: **691,631.47 h**)
- **Declared Storage (GB/GiB mixed units noted per row)**: **47,466.84 GB/GiB** (700 datasets reporting)
- **Strictly Commercial-Clear Subset**: **745 / 818** datasets (**82,814.85 h** excl. MIMIC-III rounded 3M h)
- **Live Download & Binary Decode Outcome (`799` open targets)**: **745** usable (`PASS_READY=486`, `PASS_WITH_CAVEATS=259`) | `FAIL_CORRUPT_OR_UNREADABLE=30` | `BLOCKED_NET_OR_PORTAL=17` | `EMPTY_OR_NO_WAVEFORM=5` | `SKIPPED_LICENSE_OR_README_CONFLICT=2` | metadata parity mismatches=`73`
- **Waveform-Verified Multimodal Sync (`L4_waveform_verified_sync`)**: **212** datasets empirically upgraded in v3.0 (incl. **81** **Brain–Heart `L4`** datasets; v2.0 metadata-level `L3` baseline was **244**)
- **Multimodal Datasets**: **363** | **Diagnostic Text Linked**: **11** | **Published FM Benchmarks**: **41**

### Round 3 Live Download, Binary Decoding & `L4` Sync Audit (New in v3.0)

| Audit Track | Datasets | Downloaded (GiB) | Decoded OK / Fail | `L4` Verified Sync | Brain–Heart `L4` | Status Breakdown |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Track 1 — PhysioNet (`open_direct`) | **143** | 6.67 | 793 / 30 | **36** | **7** | `EMPTY_OR_NO_WAVEFORM`=2, `PASS_READY`=81, `PASS_WITH_CAVEATS`=60 |
| Track 2 — External Portals (`open_direct`) | **87** | 11.78 | 222 / 13 | **9** | **3** | `BLOCKED_NET_OR_PORTAL`=3, `EMPTY_OR_NO_WAVEFORM`=2, `PASS_READY`=66, `PASS_WITH_CAVEATS`=16 |
| Track 3 — OpenNeuro S3 (`open_direct`) | **498** | 139.84 | 725 / 74 | **167** | **71** | `BLOCKED_NET_OR_PORTAL`=10, `FAIL_CORRUPT_OR_UNREADABLE`=30, `PASS_READY`=289, `PASS_WITH_CAVEATS`=167, `SKIPPED_LICENSE_OR_README_CONFLICT`=2 |
| Track 4 — Signal-Text/QA & Companion EHR (`open_direct`) | **71** | 1.13 | 180 / 0 | **0** | **0** | `BLOCKED_NET_OR_PORTAL`=4, `EMPTY_OR_NO_WAVEFORM`=1, `PASS_READY`=50, `PASS_WITH_CAVEATS`=16 |
| Credential / Registration / Application Gated (Not Probed) | **90** | 0.00 | 0 / 0 | **0** | **0** | `NEEDS_CREDENTIAL_NOT_PROBED`=90 |

### Round 2 Companion Ecosystems & Retrospective Audit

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
| `EOG` | 13 | 74 | 472 | N/A (0 reported) | 224.07 | 10 | 0 |
| `MEG` | 6 | 1,843 | 3,733 | 150.00 | 2,455.34 | 5 | 0 |
| `Multimodal_Autonomic` | 32 | 2,023 | 6,144 | 2,281.36 | 324.77 | 32 | 0 |
| `PCG` | 5 | 3,034 | 9,409 | 44.48 | 2.79 | 2 | 0 |
| `PPG` | 27 | 111,046 | 220,252 | 3,027,153.62 | 7,333.61 | 26 | 1 |
| `PSG_Multimodal` | 48 | 32,938 | 33,869 | N/A (0 reported) | 398.46 | 46 | 1 |
| `RESP_EDA_Other` | 6 | 218 | 22 | 82.00 | 32.20 | 5 | 0 |
| `fNIRS` | 5 | 555 | N/A (0 reported) | 2.57 | 384.10 | 4 | 0 |
| `iEEG` | 7 | 935 | N/A (0 reported) | 2,656.00 | 1,749.45 | 0 | 0 |

### Breakdown by Access Tier

| Access Tier | Canonical Datasets | Subjects (declared) | Recordings (declared) | Hours (declared) | Storage GB/GiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 728 | 371,719 | 2,039,902 | 3,691,631.47 | 45,810.83 |
| `open_registration` | 25 | 23,086 | 129,560 | 731.06 | 1,114.26 |
| `credentialed_dua` | 44 | 2,396,321 | 12,210,914 | 32,322.05 | 4.52 |
| `restricted_application` | 21 | 557,292 | 1,151,744 | 478.09 | 537.22 |

## 项目概览（中文）

本仓库发布 **MultiBioSignal v3.0** 公开生理信号数据集全量调研与**实操真下载真解码体检**成果：主库覆盖 **937** 行 / **818** 个去重主库（`53` 列），并在 **v3.0** 对全部 **799** 项开放直下目标（`728` 主库 + `71` 伴随文本/QA/EHR）完成了真文件下载、二进制波形解码与物理信号质检（累计实下 **159.42 GiB / 171.17 GB**、**5,512** 文件、**1,920/2,037** 成功解码，逐库验完即删 `tmp_cleanup_ok=799/799`）。经严格同容器/BIDS 波形重叠核验，共有 **212** 套数据集正式升级为 **`L4_waveform_verified_sync`**（其中 **81** 套为真同步**脑–心 `L4`** 队列），同时如实揭露 **`30`** 套损坏/不可读、**`17`** 套门户阻断与 **`73`** 套元数据失配排雷清单。**本仓库仅含元数据、实操回执、核验脚本、去重映射与报告，不含任何原始临床波形或私有医院数据。**

- **在线 6 表交互预览**：请访问 [Hugging Face Dataset (`KennySimpson/MultiBioSignal-Data-Inventory`)](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)

### 快速导航 / Quick Links

- **总报告与摘要**：[中文总报告 (v3.0)](master/MultiBioSignal_公开数据全量调研总报告.md) · [English Executive Summary (v3.0)](master/EXECUTIVE_SUMMARY_EN.md) · [Master Parquet](master/master_datasets.parquet) · [Dedup Map](master/dedup_map.json)
- **v3.0 实操下载与解码体检**：[全量实操体检报告](live-audit/全量公开数据集实操下载与波形解码体检报告.md) · [Live Audit Parquet (`889` 行)](live-audit/live_download_audit.parquet) · [Live Audit Summary JSON](live-audit/live_audit_summary.json) · [纯 Python 二进制解码器](live-audit/biosignal_decoders.py) · [独立复核日志 R3](audit/verification_log_r3.md)
- **v2.0 伴随生态**：[配对文本/报告/QA](companions/signal-text-qa/生理信号配对文本_报告_QA数据集调研.md) · [临床 EHR/影像/刺激/眼动/运动学](companions/companion-clinical-ehr/生理信号关联临床EHR_影像_刺激与元数据生态调研.md) · [OpenNeuro 488 全树伴随盘点](companions/openneuro-companion-files/OpenNeuro_488套伴随非信号文件全量盘点.md)
- **对标与算力估算**：[基础模型对标报告](benchmarks/prior-fm-benchmarks/已发表生理信号基础模型数据规模对标.md) · [算力与存储估算方法](benchmarks/compute-sizing/算力与存储估算方法说明.md) · [全量估算 JSON](master/full_compute_sizing_results.json)
- **分模态报告**：[OpenNeuro EEG](modalities/openneuro-eeg/OpenNeuro_EEG_完整调研.md) · [非 OpenNeuro EEG](modalities/eeg-other/EEG_非OpenNeuro_公开数据集调研.md) · [ECG](modalities/ecg/ECG_公开数据集调研.md) · [PPG](modalities/ppg/PPG_公开数据集调研.md) · [EMG](modalities/emg/EMG_公开数据集调研.md) · [Multimodal PSG/EOG](modalities/multimodal-psg-eog/Multimodal_PSG_EOG_公开数据集调研.md) · [Other Biosignals](modalities/other-biosignals/其他生理信号模态_iEEG_fNIRS_MEG_PCG_EDA_调研.md)
- **独立红队核验**：[v1.0 Log 1](audit/verification_log.md) · [v1.0 Log 2](audit/verification_log_2.md) · [v2.0 Log R2a](audit/verification_log_r2a.md) · [v2.0 Log R2b](audit/verification_log_r2b.md) · [v3.0 Log R3](audit/verification_log_r3.md) · [Retrospective Audit](audit/retrospective-audit/昨日全量调研成果深度复查报告.md) · [Modality Pack Validator](audit/verify_modality_pack.py)

## Repository Structure

```text
.
├── master/                       # Unified deduplicated v3.0 catalog (937x53 Parquet/CSV/TSV/JSONL) & EN/ZH reports
├── live-audit/                   # Round 3 live download & binary waveform decoding audit (889 rows + decoders + probes)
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
│   ├── verification_log*.md      # Independent red-team verification receipts (v1.0, v2.0 & v3.0 R3)
│   └── verify_modality_pack.py
├── LICENSE                       # CC-BY-4.0 (docs/metadata) + MIT (scripts)
└── README.md
```

## Reproducibility

```bash
# Verify compute estimator math & negative controls
python -B benchmarks/compute-sizing/compute_estimator.py --self-test
python -B benchmarks/compute-sizing/test_compute_estimator.py

# Inspect live-audit synthesizer CLI (re-verify cross-artifact parity)
python -B live-audit/synthesize_live_audit.py --help

# Validate any single modality JSONL/TSV/Markdown pack
python -B audit/verify_modality_pack.py --dir modalities/ecg --jsonl ecg_datasets.jsonl --tsv ecg_datasets.tsv --md ECG_公开数据集调研.md
```

## Data Governance, Licensing & Disclaimer

- **Docs & Metadata Catalog**: [CC-BY-4.0](LICENSE) (original dataset licenses remain governed strictly by each upstream source listed in the `license` column).
- **Audit, Decoder & Sizing Scripts**: [MIT](LICENSE).
- **No Raw Waveforms / Closed Benchmarks Separated**: Users must obtain individual datasets directly from their official repositories under each dataset's declared `access_tier`. Closed/proprietary benchmarks (`closed_not_public`) are strictly excluded from open-source downloadable hour totals.
- **Synchronization Honesty (v3.0 `L4` Upgrade Standard)**: `L4_waveform_verified_sync` is **never** claimed from metadata alone; in v3.0, **212** open datasets earned `L4` strictly after real binary waveform decoding confirmed `>= 2` active, non-flatline physiological modalities with verified same-container duration parity or finite BIDS relative-`StartTime` overlap. All unverified or credential-gated co-acquisitions remain capped at `L3_shared_container_or_hardware_clock` or below.
