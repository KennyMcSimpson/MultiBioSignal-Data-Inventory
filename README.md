# MultiBioSignal — Public Biosignal Dataset Inventory & Compute Sizing

<!-- Bilingual (EN / ZH) Public Metadata & Sizing Package -->

> **Repositories / 双端仓库**：[GitHub Repository](https://github.com/KennyMcSimpson/MultiBioSignal-Data-Inventory) · [Hugging Face Dataset Viewer](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)  
> **Status / 状态**：Full 7-track deduplicated inventory.  
> **Generated UTC**：`2026-12-21T19:36:26+00:00` | **Foundation Model Benchmarks**：**36** published models  
> **Scope / 范围**：Metadata, provenance, deduplication maps, published FM scaling benchmarks, and reproducible compute/storage sizing **only**. No raw clinical waveforms or private hospital data are redistributed in this repository.

## Overview (English)

**MultiBioSignal** is a live-verified, deduplicated public physiological signal catalog designed for multimodal biosignal foundation model pretraining and evaluation (EEG, ECG, PPG, EMG, EOG/PSG, iEEG, fNIRS, MEG, PCG, Resp/EDA). Every record is grounded in primary official portals, APIs, papers, or WFDB/BIDS headers with verbatim `evidence_excerpt` and UTC verification timestamps; unreported metrics are explicitly recorded as `null` / `not_reported`.

### Key Deduplicated Totals (`canonical_primary`)

- **Total Catalog Rows (incl. supersets/derived/duplicates)**: **937**
- **Canonical Unique Primary Datasets**: **819**
- **Declared Subjects (known sum)**: **3,348,449** (757 datasets reporting)
- **Declared Recordings (known sum)**: **15,532,120** (711 datasets reporting)
- **Declared Hours (incl. MIMIC-III rounded 3M h claim)**: **3,725,162.67 h** (402 datasets reporting)
- **Declared Hours (excl. MIMIC-III rounded 3M h)**: **725,162.67 h** (`open_direct`: **691,631.47 h**)
- **Declared Storage (GB/GiB mixed units noted per row)**: **47,467.08 GB/GiB** (700 datasets reporting)
- **Strictly Commercial-Clear Subset**: **749 / 819** datasets (**85,470.85 h** excl. MIMIC-III rounded 3M h)
- **Shared-Container/Hardware-Clock Sync (`L3`)**: **244** datasets (`L4 = 0`, never claimed without waveform alignment verification)
- **Multimodal Datasets**: **364** | **Diagnostic Text Linked**: **11** | **Published FM Benchmarks**: **36**

### Breakdown by Modality

| Primary Modality | Canonical Datasets | Subjects (declared sum) | Recordings (declared sum) | Hours (declared sum) | Storage GB/GiB (declared sum) | Multimodal | Diagnostic Text |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ECG` | 88 | 3,027,790 | 14,539,520 | 667,171.59 | 1,643.38 | 25 | 8 |
| `EEG` | 534 | 164,942 | 490,048 | 24,524.23 | 30,861.86 | 179 | 1 |
| `EMG` | 47 | 3,020 | 228,651 | 1,096.82 | 2,056.49 | 29 | 0 |
| `EOG` | 13 | 74 | 472 | 0.00 | 224.07 | 10 | 0 |
| `MEG` | 6 | 1,843 | 3,733 | 150.00 | 2,455.34 | 5 | 0 |
| `Multimodal_Autonomic` | 33 | 2,054 | 6,144 | 2,281.36 | 325.33 | 33 | 0 |
| `PCG` | 5 | 3,034 | 9,409 | 44.48 | 2.79 | 2 | 0 |
| `PPG` | 27 | 111,046 | 220,252 | 3,027,153.62 | 7,333.61 | 26 | 1 |
| `PSG_Multimodal` | 48 | 32,938 | 33,869 | 0.00 | 398.46 | 46 | 1 |
| `RESP_EDA_Other` | 6 | 218 | 22 | 82.00 | 32.20 | 5 | 0 |
| `fNIRS` | 5 | 555 | 0 | 2.57 | 384.10 | 4 | 0 |
| `iEEG` | 7 | 935 | 0 | 2,656.00 | 1,749.45 | 0 | 0 |

### Breakdown by Access Tier

| Access Tier | Canonical Datasets | Subjects (declared) | Recordings (declared) | Hours (declared) | Storage GB/GiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 729 | 371,750 | 2,039,902 | 3,691,631.47 | 45,811.39 |
| `open_registration` | 25 | 23,086 | 129,560 | 731.06 | 1,113.94 |
| `credentialed_dua` | 44 | 2,396,321 | 12,210,914 | 32,322.05 | 4.52 |
| `restricted_application` | 21 | 557,292 | 1,151,744 | 478.09 | 537.22 |

## 项目概览（中文）

本仓库汇总 **MultiBioSignal** 公开生理信号数据集全量调研（覆盖 EEG、ECG、PPG、EMG、PSG/EOG 及 iEEG/fNIRS/MEG/PCG 等延伸模态，共 **937** 行 / **819** 个去重主库、**47,467.08 GB/GiB**、**244** 个 `L3` 同容器/同设备时钟同步库）、已发表生理信号基础模型规模对标（**36** 个）以及可复现的 Token / FLOPs / 显存 / 存储估算引擎。**本仓库仅发布元数据、核验脚本、去重映射与调研报告，不包含任何原始临床波形或私有医院数据。**

- **在线数据集表格预览**：请访问 [Hugging Face Dataset (`KennySimpson/MultiBioSignal-Data-Inventory`)](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)

### 快速导航 / Quick Links

- **总报告与摘要**：[中文总报告](master/MultiBioSignal_公开数据全量调研总报告.md) · [English Executive Summary](master/EXECUTIVE_SUMMARY_EN.md) · [Master Parquet](master/master_datasets.parquet) · [Dedup Map](master/dedup_map.json)
- **对标与算力估算**：[基础模型对标报告](benchmarks/prior-fm-benchmarks/已发表生理信号基础模型数据规模对标.md) · [算力与存储估算方法](benchmarks/compute-sizing/算力与存储估算方法说明.md) · [全量估算 JSON](master/full_compute_sizing_results.json)
- **分模态报告**：[OpenNeuro EEG](modalities/openneuro-eeg/OpenNeuro_EEG_完整调研.md) · [非 OpenNeuro EEG](modalities/eeg-other/EEG_非OpenNeuro_公开数据集调研.md) · [ECG](modalities/ecg/ECG_公开数据集调研.md) · [PPG](modalities/ppg/PPG_公开数据集调研.md) · [EMG](modalities/emg/EMG_公开数据集调研.md) · [Multimodal PSG/EOG](modalities/multimodal-psg-eog/Multimodal_PSG_EOG_公开数据集调研.md) · [Other Biosignals](modalities/other-biosignals/其他生理信号模态_iEEG_fNIRS_MEG_PCG_EDA_调研.md)
- **独立红队核验**：[Verification Log 1](audit/verification_log.md) · [Verification Log 2](audit/verification_log_2.md) · [Modality Pack Validator](audit/verify_modality_pack.py)

## Repository Structure

```text
.
├── master/                 # Unified deduplicated catalog (Parquet/CSV/TSV/JSONL) & EN/ZH summaries
├── benchmarks/
│   ├── prior-fm-benchmarks/ # Published biosignal FM scaling comparison + Parquet preview
│   └── compute-sizing/      # Reproducible Token/FLOPs/VRAM/storage estimator + unit tests
├── modalities/             # Per-modality JSONL/TSV catalogs, Chinese reports & audit scripts
│   ├── openneuro-eeg/
│   ├── eeg-other/
│   ├── ecg/
│   ├── ppg/
│   ├── emg/
│   ├── multimodal-psg-eog/
│   └── other-biosignals/
├── audit/                  # Independent red-team verification logs & schema validator
├── LICENSE                 # CC-BY-4.0 (docs/metadata) + MIT (scripts)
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
- **No Raw Waveforms**: Users must obtain individual datasets directly from their official repositories under each dataset's declared `access_tier` (`open_direct`, `open_registration`, `credentialed_dua`, or `restricted_application`).
- **Synchronization Honesty**: `L4_waveform_verified_sync` is **never** claimed from metadata alone; all hardware/container co-acquisitions are capped at `L3_shared_container_or_hardware_clock` until sample-level waveform alignment is verified.
