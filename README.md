# MultiBioSignal — Public Biosignal Dataset Inventory, Companion Ecosystems & Live Decoding Audit (v4.0)

<!-- Bilingual (EN / ZH) Public Metadata, Companion Ecosystems, Live Download Audit, Rescue & Hero Audit Package -->

> **Repositories / 双端仓库**：[GitHub Repository](https://github.com/KennyMcSimpson/MultiBioSignal-Data-Inventory) · [Hugging Face Dataset Viewer (11 Parquet Configs)](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)  
> **Status / 状态**：Release v4.0 — Full 10-track deduplicated inventory (`1,310×73`) + 4 Round-2 companion tracks + Round 3/4 **364.47 GiB** live binary decoding, Track D deep rescue (`679→711/728 = 97.66%`), Cross-Track A↔B↔C forensic dedup & Track E **13**-corpus 100% full-file flagship audit.  
> **Generated UTC**：`2026-12-24T14:04:03+00:00` | **Schema**：`master_v4.0` (`1,310×73`) | **Pure Human Primary**：**1,040** (excl. `8` non-human) | **Cumulative Empirical Download**：**364.47 GiB** (`391.35 GB`) | **FM Benchmarks**：**41**  
> **Scope / 范围**：Metadata, provenance, cross-repository deduplication maps, live download/decoding/rescue/full-corpus receipts, companion non-signal indexes, published FM scaling benchmarks, and reproducible compute/storage sizing **only**. No raw clinical waveforms or private hospital data are redistributed.

## Overview (English)

**MultiBioSignal v4.0** unifies **10 public biosignal repository/modality tracks** (**1,310** rows × **73** lossless columns; **1,048** unique `canonical_primary`, **1,040** pure human `canonical_primary` after strict species isolation of `8` non-human animal corpora) together with **4 Round-2 non-signal companion audits**, **Round-3 full-scale live binary decoding**, and **5 Round-4 tracks** (OpenNeuro non-EEG `iEEG`/`fNIRS`/`MEG`, DANDI human NWB, Hugging Face Hub biosignal repos, Track D 102-dataset deep rescue, and Track E 100% file-by-file audit of **13** flagship corpora). Across Rounds 3 and 4, **364.47 GiB (391.35 GB)** of real waveforms were downloaded, binary-decoded, QC-checked, and immediately purged (`deleted_ok = 100%`).

### Key Deduplicated Totals (Pure Human `canonical_primary` & Live v4.0 Verification)

- **Total Catalog Rows (10 Tracks, incl. mirrors/duplicates/subsets/phantoms)**: **1,310** (`73` lossless columns; `0` unresolved URL/DOI collisions, `0` unresolved `canonical_parent_id`)
- **Pure Human Unique Primary Datasets**: **1,040** (`1,048` all canonical minus `8` isolated non-human animal datasets; Cross-Track A↔B↔C forensic dedup caught `ds003374→dandi_000576`, canine `ds004624→dandi_000571` [`IACUC A00001713`], and `ds008101→pnpl/LibriBrain`)
- **Declared Storage (Pure Human Primary, GB/GiB lower bound)**: **61,102.87 GB/GiB** (922 datasets reporting)
- **Declared Subjects & Recordings (Pure Human Primary)**: **3,353,435** subjects · **15,583,673** recordings
- **Declared Hours (Pure Human Primary)**: **3,724,975.24 h** incl. MIMIC-III 3M h claim | **724,975.24 h** excl. MIMIC-III (`open_direct`: **691,444.05 h**)
- **Strictly Commercial-Clear Human Subset**: **936 / 1,040** datasets (**82,577.42 h** = **11.39%** excl. MIMIC-III 3M h)
- **Live Usability (v3→v4 Rescue & All-v4 Open Direct)**: v3 728-cohort lifted **`679/728 (93.27%)` → `711/728 (97.66%)`**; all-v4 human `open_direct` usable = **908/938 (96.80%)** (`PASS_READY=537`, `PASS_WITH_CAVEATS=371`)
- **Waveform-Verified Multimodal Sync (`L4_waveform_verified_sync`)**: **289** canonical (**287** pure human; **123** strict **Brain–Heart `L4`** + `pnpl/LibriBrain` MEG+ECG cross-evidenced via subset `ds008101`; `PPG-DaLiA` honestly downgraded `L3→L2`; `uci:wesad` promoted `L2→L4` via 15/15 RespiBAN 6-modality verification)
- **Track E 100% Flagship Full-Corpus Verification**: **13** corpora (`12/12` core + Bonus `capslpdb`) — **298,872** files (`0` SHA-256 mismatches), **130,157/130,162** main waveforms decoded (**5** source-corrupt/truncated blacklisted), **6,724.33 h** exact header-measured
- **Multimodal Human Datasets**: **436** | **Diagnostic Text Linked**: **11** | **Published FM Benchmarks**: **41**

### Round 4 Expansion, Deep Rescue & 100% Flagship Audit (New in v4.0)

| Round 4 Track | Parquet Shape | Verified Highlights | Report |
| --- | ---: | --- | --- |
| **Track A** — `modalities/openneuro-non-eeg` (`iEEG`/`fNIRS`/`MEG`) | `179×66` | GraphQL exhaustive `179` repos → **148** net-new human primary (`8,366.53 GiB`); **44** new `L4` (**33** Brain–Heart `L4`); `3` SHA-256 clones, `2` phantoms & canine `ds004624` (`IACUC`) isolated | [Track A Report](modalities/openneuro-non-eeg/OpenNeuro_全量非EEG_iEEG_fNIRS_MEG实操体检报告.md) |
| **Track B** — `modalities/dandi-human-ephys` (DANDI NWB) | `27×71` | Full `987`-dandiset funnel → **26** human primary (**25** usable, `1,121.13 GiB`, `894` NWB files); mixed-species animal stripping (`000571`/`001347`); `dandi_000623` `L4` verified | [Track B Report](modalities/dandi-human-ephys/DANDI_人类神经电生理NWB公开数据集实操调研报告.md) |
| **Track C** — `modalities/hf-biosignal-hub` (HF Hub) | `167×54` | `2,101` raw candidates → `167` verified biosignal repos: **53** net-new human primary (`4,289.52 GB`, incl. `PSG-Audio v3` & `LibriBrain`) + `91` ML-ready mirrors (`0` double-counted); `5` DUA conflicts isolated | [Track C Report](modalities/hf-biosignal-hub/HuggingFace_公开生理信号波形数据集全量盘点与实操体检报告.md) |
| **Track D** — `live-audit/live-rescue-audit` (Deep Rescue) | `102×35` | `102` v3 blind-spot repos (`53.26 GiB`): rescued `26/30` corrupt + `5/5` S3 `404` + `PPG-DaLiA` (honestly downgraded `L2`) → v3 open rate **`679→711/728 (97.66%)`**; **+27** new `L4` (**+8** Brain–Heart `L4`); `ds006269` rat isolated | [Track D Report](live-audit/live-rescue-audit/深度抢救与L3升L4专项复核报告.md) |
| **Track E** — `live-audit/hero-full-audit` (100% Flagship Audit) | `13×44` | **13** flagship corpora (`12/12` core + Bonus `capslpdb`): **95.69 GiB**, **298,872** files (`0` SHA-256 errors), **130,157/130,162** decoded (`5` corrupt blacklisted), **6,724.33 h** measured; `uci:wesad` promoted to `L4` | [Track E Report](live-audit/hero-full-audit/一期核心旗舰库100%全文件深度体检报告.md) |

### Round 3 Baseline Live Download, Binary Decoding & `L4` Sync Audit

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

### Breakdown by Modality (Pure Human `canonical_primary`)

| Primary Modality | Canonical Datasets | Subjects (declared sum) | Recordings (declared sum) | Hours (declared sum) | Storage GB/GiB (declared sum) | Multimodal | Diagnostic Text |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ECG` | 92 | 3,027,840 | 14,545,901 | 667,171.59 | 1,671.33 | 26 | 8 |
| `EEG` | 553 | 164,932 | 511,293 | 24,286.80 | 31,966.54 | 181 | 1 |
| `EMG` | 57 | 3,020 | 239,422 | 1,096.82 | 2,158.15 | 34 | 0 |
| `EOG` | 13 | 74 | 472 | N/A (0 reported) | 224.07 | 10 | 0 |
| `MEG` | 69 | 3,198 | 4,999 | 200.00 | 9,925.88 | 36 | 0 |
| `Multimodal_Autonomic` | 36 | 2,517 | 14,332 | 2,281.36 | 993.30 | 36 | 0 |
| `PCG` | 5 | 3,034 | 9,409 | 44.48 | 2.79 | 2 | 0 |
| `PPG` | 30 | 111,046 | 220,856 | 3,027,153.62 | 7,390.43 | 28 | 1 |
| `PSG_Multimodal` | 51 | 33,150 | 35,929 | N/A (0 reported) | 1,384.49 | 49 | 1 |
| `RESP_EDA_Other` | 7 | 218 | 302 | 82.00 | 594.33 | 6 | 0 |
| `fNIRS` | 34 | 1,451 | 52 | 2.57 | 631.78 | 6 | 0 |
| `iEEG` | 93 | 2,955 | 706 | 2,656.00 | 4,159.78 | 22 | 0 |

### Breakdown by Access Tier (Pure Human `canonical_primary`)

| Access Tier | Canonical Datasets | Subjects (declared) | Recordings (declared) | Hours (declared) | Storage GB/GiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 938 | 376,361 | 2,067,716 | 3,691,444.05 | 57,669.17 |
| `open_registration` | 32 | 23,086 | 140,111 | 731.06 | 1,510.54 |
| `credentialed_dua` | 49 | 2,396,696 | 12,224,102 | 32,322.05 | 1,385.93 |
| `restricted_application` | 21 | 557,292 | 1,151,744 | 478.09 | 537.22 |

## 项目概览（中文）

本仓库发布 **MultiBioSignal v4.0** 公开生理信号数据集全量调研与**实操真下载、深度抢救与旗舰库 100% 逐文件体检**终版成果：全量统一整合 **10 条公库/模态轨道**（**1,310** 行 × **73** 列无损同序表，沉淀出 **1,048** 个独立主库；严格剔除 `8` 套非人动物主库与犬类跨库重复 `ds004624` 后，**纯净人类独立主库 = 1,040 套**，总容量首次突破 61 TB 达 **61,102.87 GB/GiB**）。Round 3+4 累计实下 **364.47 GiB（391.35 GB）** 二进制波形并即下即删零残留；Track D 深度抢救将 v3 开放 728 队列实测可用率从 `93.27%` 推升至 **`97.66%`**（`711/728`），全量人类 `open_direct` 实测可用达 **`908/938 (96.80%)`**；严格波形级同步 **`L4_waveform_verified_sync`** 增至 **289** 套（人类 **287** 套、脑–心 L4 **123** 套）；Track E 对一期 **13** 个旗舰库（12 核心 + Bonus `capslpdb`）完成 100% 全文件地毯式二进制体检（**298,872** 文件、`0` SHA-256 失配、精准捕出全部 **5** 条源端损坏/截断文件、实测 **6,724.33 h**）。**本仓库仅含元数据、实操回执、核验脚本、去重映射与报告，不含任何原始临床波形或私有医院数据。**

- **在线 11 表交互预览**：请访问 [Hugging Face Dataset (`KennySimpson/MultiBioSignal-Data-Inventory`)](https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory)

### 快速导航 / Quick Links

- **v4.0 总报告与主表**：[中文总报告 (v4.0)](master/MultiBioSignal_公开数据全量调研总报告.md) · [English Executive Summary (v4.0)](master/EXECUTIVE_SUMMARY_EN.md) · [Master Parquet (`1,310×73`)](master/master_datasets.parquet) · [Dedup Map v4.0](master/dedup_map.json)
- **Round 4 三大新公库与深度体检**：[Track A OpenNeuro 非 EEG](modalities/openneuro-non-eeg/OpenNeuro_全量非EEG_iEEG_fNIRS_MEG实操体检报告.md) · [Track B DANDI 人类 NWB](modalities/dandi-human-ephys/DANDI_人类神经电生理NWB公开数据集实操调研报告.md) · [Track C Hugging Face 波形仓](modalities/hf-biosignal-hub/HuggingFace_公开生理信号波形数据集全量盘点与实操体检报告.md) · [Track D 深度抢救与 L3→L4](live-audit/live-rescue-audit/深度抢救与L3升L4专项复核报告.md) · [Track E 旗舰库 100% 全文件体检](live-audit/hero-full-audit/一期核心旗舰库100%全文件深度体检报告.md)
- **Round 3 实操下载与解码基线**：[全量实操体检报告](live-audit/全量公开数据集实操下载与波形解码体检报告.md) · [Live Audit Parquet (`889` 行)](live-audit/live_download_audit.parquet) · [纯 Python 二进制解码器](live-audit/biosignal_decoders.py)
- **Round 2 伴随生态**：[配对文本/报告/QA](companions/signal-text-qa/生理信号配对文本_报告_QA数据集调研.md) · [临床 EHR/影像/刺激/眼动/运动学](companions/companion-clinical-ehr/生理信号关联临床EHR_影像_刺激与元数据生态调研.md) · [OpenNeuro 488 全树伴随盘点](companions/openneuro-companion-files/OpenNeuro_488套伴随非信号文件全量盘点.md)
- **对标与算力估算**：[基础模型对标报告](benchmarks/prior-fm-benchmarks/已发表生理信号基础模型数据规模对标.md) · [算力与存储估算方法](benchmarks/compute-sizing/算力与存储估算方法说明.md) · [全量估算 JSON](master/full_compute_sizing_results.json)
- **原 7 轨分模态报告**：[OpenNeuro EEG](modalities/openneuro-eeg/OpenNeuro_EEG_完整调研.md) · [非 OpenNeuro EEG](modalities/eeg-other/EEG_非OpenNeuro_公开数据集调研.md) · [ECG](modalities/ecg/ECG_公开数据集调研.md) · [PPG](modalities/ppg/PPG_公开数据集调研.md) · [EMG](modalities/emg/EMG_公开数据集调研.md) · [Multimodal PSG/EOG](modalities/multimodal-psg-eog/Multimodal_PSG_EOG_公开数据集调研.md) · [Other Biosignals](modalities/other-biosignals/其他生理信号模态_iEEG_fNIRS_MEG_PCG_EDA_调研.md)
- **独立红队核验**：[v1.0 Log 1](audit/verification_log.md) · [v1.0 Log 2](audit/verification_log_2.md) · [v2.0 Log R2a](audit/verification_log_r2a.md) · [v2.0 Log R2b](audit/verification_log_r2b.md) · [v3.0 Log R3](audit/verification_log_r3.md) · [v4.0 Log R4](audit/verification_log_r4.md) · [Retrospective Audit](audit/retrospective-audit/昨日全量调研成果深度复查报告.md) · [Modality Pack Validator](audit/verify_modality_pack.py)

## Repository Structure

```text
.
├── master/                          # Unified deduplicated v4.0 catalog (1,310x73 Parquet/CSV/TSV/JSONL) & EN/ZH reports
├── live-audit/
│   ├── live_download_audit.*        # Round 3 baseline live download & decoding audit (889 rows + pure-Python decoders)
│   ├── live-rescue-audit/           # Round 4 Track D 102-dataset deep rescue & L3->L4 verification
│   └── hero-full-audit/             # Round 4 Track E 13 flagship corpora 100% full-file binary audit & anomaly ledger
├── modalities/
│   ├── openneuro-non-eeg/           # Round 4 Track A: OpenNeuro exhaustive non-EEG (iEEG/fNIRS/MEG, 179 rows)
│   ├── dandi-human-ephys/           # Round 4 Track B: DANDI Archive human NWB ephys (27 rows)
│   ├── hf-biosignal-hub/            # Round 4 Track C: Hugging Face Hub biosignal repos (167 rows)
│   └── {openneuro-eeg,eeg-other,ecg,ppg,emg,multimodal-psg-eog,other-biosignals}/
├── companions/
│   ├── signal-text-qa/              # Paired clinical reports, QA, captions, speech/reading transcripts + Parquet
│   ├── companion-clinical-ehr/      # Linked EHR/labs/CXR/MRI/stimuli/eye-tracking/kinematics/harnesses + Parquet
│   └── openneuro-companion-files/   # Full 488-dataset / 938,347-path OpenNeuro companion inventory + Parquet
├── benchmarks/
│   ├── prior-fm-benchmarks/         # 41 published biosignal FM & theory/neg-control benchmarks + Parquet
│   └── compute-sizing/              # Reproducible Token/FLOPs/VRAM/storage estimator + unit tests
├── audit/
│   ├── retrospective-audit/         # Full v1.0 re-audit, 12 portal rechecks & 63-item enrichment patch
│   ├── verification_log*.md         # Independent red-team verification receipts (v1.0, v2.0, v3.0 R3 & v4.0 R4)
│   └── verify_modality_pack.py
├── LICENSE                          # CC-BY-4.0 (docs/metadata) + MIT (scripts)
└── README.md
```

## Reproducibility

```bash
# Verify compute estimator math & negative controls
python -B benchmarks/compute-sizing/compute_estimator.py --self-test
python -B benchmarks/compute-sizing/test_compute_estimator.py

# Verify Round 4 Track E 13-corpus flagship report parity
python -B live-audit/hero-full-audit/build_hero_report.py --verify-only

# Validate any single modality JSONL/TSV/Markdown pack
python -B audit/verify_modality_pack.py --dir modalities/ecg --jsonl ecg_datasets.jsonl --tsv ecg_datasets.tsv --md ECG_公开数据集调研.md
```

## Data Governance, Licensing & Disclaimer

- **Docs & Metadata Catalog**: [CC-BY-4.0](LICENSE) (original dataset licenses remain governed strictly by each upstream source listed in the `license` column).
- **Audit, Decoder & Sizing Scripts**: [MIT](LICENSE).
- **No Raw Waveforms / Species & Closed-Model Isolation**: Users must obtain individual datasets directly from their official repositories under each dataset's declared `access_tier`. Non-human animal datasets (`is_human_biosignal=False`), calibration phantoms, synthetic corpora, and `closed_not_public` models are strictly excluded from pure-human downloadable hour and compute totals.
- **Synchronization Honesty (`L4_waveform_verified_sync`)**: `L4` is **never** claimed from metadata alone; in v4.0, **289** canonical datasets (**287** pure human; **123** Brain–Heart `L4`) earned `L4` strictly after real binary waveform decoding confirmed `>= 2` active, non-flatline physiological modalities with verified single-container duration parity or finite BIDS relative-`StartTime` overlap.
