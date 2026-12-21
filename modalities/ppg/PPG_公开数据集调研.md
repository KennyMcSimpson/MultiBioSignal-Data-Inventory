# MultiBioSignal｜PPG（光电容积脉搏波）公开数据集深度调研报告

> 核验日期：**2026-12-22（UTC+8，实测时间戳 `2026-12-21T19:10:00Z`）** · 执行者：`ppg-scout`  
> 口径声明：本报告**全部数字、许可、权限与版本号**均来自 2026-12-21/22 实测抓取的一手官方页面/API/PMC 全文（原始元数据留证于 `cache/`，**未下载任何大型波形文件，未跑模型训练**）。未在官方页面披露的字段一律记为 `null`（表内写「未披露」），**绝不凭记忆补数**；全表 `L4_waveform_verified_sync = 0`（未经波形抽样实测）。

## 1. 核心结论与去重总账

- **共纳入实证 PPG 波形数据集 `55` 套**：其中**独立母库/独立队列 `47` 套**、**严格衍生/子集/注解叠加 `8` 套**（包含 `PulseDB`、`MIMIC-III-Ext-PPG`、`MIMIC-III-Ext-CA`、`BIDMC`、`MIMIC PERform`、`UCI Cuff-Less BP`、`PulseDB-Ext-Synthetic`、`mimic3wdb-matched`）。
- **权限分层（严分立即可下 vs 凭据/申请）**：
  - `open_direct`（直接下载）：**44 套**（含 `mimic3wdb` 6.7 TB、`VitalDB` 95.4 GB、`Zenodo 23921320` 62.7 GB 房颤长程腕表、`BIG IDEAs Glycemic` 34.1 GB、`PhysioCGM` 25.0 GB、`Aurora-BP` 6.68 GB [注：受 Microsoft DUA 约束] 等）。
  - `open_registration`（注册+签 DUA，免 CITI）：**3 套**（`DREAMT`、`OpenOximetry`、`CapnoBase 8-min pediatric`）。
  - `credentialed_dua`（需 CITI 伦理培训+凭据审批）：**4 套**（`MC-MED` 急诊 70,545 人、`MIMIC-III-Ext-PPG`、`MIMIC-III-Ext-CA`、`CardioWave-Portable` 977 人）。
  - `restricted_application`（独立邮件/门户审批）：**4 套**（`DeepBeat`、`UMMC Simband`、`K-EmoCon`、`MMPD`）。
- **权限映射与容量单位说明**：PhysioNet 页面的 `"Restricted Access"`（仅需注册账号并在线签署项目 DUA、**无需 CITI 资质审核**，如 `DREAMT`、`OpenOximetry`）统一映射为 `open_registration`，与需 CITI 审核的 `"Credentialed Access"`（`credentialed_dua`）严格区分；`Aurora-BP` 在 Zenodo 上为免登录直下但附 Microsoft DUA，暂列 `open_direct` 并在许可栏明注 DUA 禁再分发条款。`storage_gb_declared` 对 Zenodo/Figshare/HF API 精确字节按 `÷1e9`（十进制 GB）换算，PhysioNet 页面则原样采录其显示的 `GB/TB` 数值（汇总时记作 GB/GiB 混口径声明量）。单值临床标签（如 `figshare_ppg_bp` 的袖带血压与糖尿病诊断）不计入第二生理模态，保持 `is_multimodal=false` / `L0_single_modality`。
- **去重独立规模（仅计 `independent=True` 的 47 个条目，已剔除 8 个 MIMIC/VitalDB 衍生子集；但须注意 `VTaC` 与 `Challenge 2015` 官方声明与 `mimic3wdb` 可能存在部分病房重叠）**：
  - 已披露受试者合计：**≥ 112,725 人**（其中 `open_direct` 直下 **≥ 40,988 人**）。
  - 已披露时长合计：**≥ 3,028,820.61 小时**（主要由 `MIMIC-III` 声明「>300 万小时」主导；**注意 `MC-MED`、`DREAMT`、`BIG IDEAs`、`PhysioCGM`、`Aurora-BP`、`OpenOximetry` 等大库未披露总小时数**）。
  - 已披露容量合计：**≥ 7,439.26 GB**（剔除含视频 rPPG 的 `MMPD` 370 GB 后纯生理波形 **≥ 7,069.26 GB**；其中 `open_direct` 直下 **≥ 7,069.22 GB**）。
- **重大一手实测发现（相比旧文献印象必须修正）**：
  1. **`Long-term ECG & Wrist PPG AF` 已在 Zenodo `23921320`（2026-11-03）全面开放下载（62.71 GB，`CC BY-NC-SA 4.0`）**，规模从旧受限版 `5815074`（8 人）扩至 **39 人 / 261 天**（其中 35 人有可用腕部 PPG，4 人仅 ECG）。
  2. **`Aurora-BP` 全量数据已于 2026-03-18 落地 Zenodo `19099166`（6.68 GB 压缩 / 21.5 GiB 解压）**，经实时解析 `participants.tsv` 确认含 **1,221 人（118 糖尿病、434 高血压、290 已治/191 未治自报高血压、33 心律失常、19 卒中）及 39,230 次血压测量**（受 Microsoft DUA 约束，禁止再分发）。
  3. **`MC-MED`（Stanford 急诊，2025 *Sci Data*）**：70,545 人 / 118,385 次就诊，官方 GitHub README 证实 **83,623 次就诊含连续生理波形（ECG II + Pleth/PPG + Resp）**，并附 **`rads.csv` 自由文本影像报告**（需 CITI 凭据审批）。
  4. **`OpenOximetry v1.1.1` 隐藏同步陷阱**：官方原文明确提示 `_ppg`（86 Hz）为**独立非同步 WFDB 文件**，绝不可与 150 Hz ECG/ABP 当作样本级同步。
  5. **`PhysioNet` 2026 新矿**：`MIMIC-III-Ext-PPG`（53,331 h 预处理基准，衍生自 MIMIC-III）、`CardioWave-Portable`（977 人 / 265 高血压 / 500 Hz）、`Auricle`（70 人含 28 心衰 / 1 kHz / 15.1 GB）、`Finger-PIP`（10 kHz / 3.8 GB）、`Neuro-Stress-Resilience-HCI`（35 人 EEG+fNIRS+Eye+BVP / 19.1 GB）、`MOVERS`（45 人 / 13.3 GB）、`STU-BA PPG BGL`（Zenodo 21978226，24 人三波长测血糖）。

### 机器可核验汇总统计 (`SUMMARY_STATS_JSON`)

```json
{
  "total_entries": 55,
  "independent_parent_entries": 47,
  "derived_or_subset_entries": 8,
  "by_access_tier": {
    "credentialed_dua": 4,
    "open_direct": 44,
    "open_registration": 3,
    "restricted_application": 4
  },
  "by_sync_evidence_level": {
    "L0_single_modality": 1,
    "L1_same_dataset_unlinked": 2,
    "L2_same_subject_or_session_name": 15,
    "L3_shared_container_or_hardware_clock": 37
  },
  "by_recording_type": {
    "continuous": 37,
    "epoched": 13,
    "short_snapshot": 5
  },
  "by_raw_or_processed": {
    "derivative_declared": 6,
    "mixed": 12,
    "preprocessed_declared": 6,
    "raw_declared": 30,
    "unknown": 1
  },
  "by_verification_status": {
    "api_tree_verified": 21,
    "paper_only_needs_portal_check": 2,
    "primary_page_verified": 32
  },
  "by_group": {
    "A_bedside_icu_or_ed": 8,
    "B_derived_subset": 9,
    "C_clinical_portable": 9,
    "D_glycemic_diabetes": 3,
    "E_wearable_ambulatory": 20,
    "F_smartphone_rppg_gated": 6
  },
  "multimodal_count": 54,
  "diagnostic_text_count": 1,
  "l4_count": 0,
  "dedup_independent_declared_subjects": 112725,
  "dedup_independent_declared_hours": 3028820.61,
  "dedup_independent_declared_gb_incl_mmpd": 7439.2612,
  "dedup_independent_declared_gb_excl_mmpd": 7069.2612,
  "dedup_independent_open_direct_subjects": 40988,
  "dedup_independent_open_direct_gb": 7069.219
}
```

---

## 2. 防重复计算映射表（严禁叠加计数！）

| 母库 / 独立源 | 被其包含或衍生的条目（**不可叠加！**） | 去重说明 |
|---|---|---|
| `physionet_mimic3wdb` (6.7 TB, ~30k 人) | `physionet_mimic3wdb_matched` (2.4 TB, 10,282 人)、`physionet_mimic_iii_ext_ppg` (6,189 人/53,331 h)、`physionet_mimic_iii_ext_ca` (31 人注解)、`physionet_bidmc` (53 人/MIMIC-II)、`zenodo_mimic_perform` (1,283 条记录)、`uci_cuffless_bp` (12,000 段/MIMIC-II) | 全部源自 MIMIC-II/III 同一批 ICU 波形池；`matched` 可额外连 EHR，但波形仍属母库子集。 |
| `physionet_mimic3wdb_matched` + `vitaldb` | `pulsedb` (5,361 人 = 2,423 MIMIC + 2,938 VitalDB / 14,570.71 h) → `physionet_pulsedb_ext_synthetic` (100k 周期合成物理模型) | `PulseDB` v2.0 与 `PulseDB-Ext-Synthetic` 均为清洗/建模衍生，不可再加到 MIMIC-III + VitalDB 头上。 |
| `vitaldb` (`vitaldb.net` == PhysioNet `vitaldb`) | 同源双门户合并为 1 条 | 两者均为首尔大学医院同一批 6,388 台手术（`CC BY 4.0`）。另 PhysioNet 上 `vitaldb-arrhythmia`（482 人 ECG 标注）及 `vitaldb-anesllm` 亦属其子集。 |
| `physionet_vtac` / `physionet_challenge_2015` | 官方披露与 `mimic3wdb` 可能存在**部分未知重叠** | 跨多院收集但未给出患者 ID 去重键，报告已标注潜在重叠风险。 |
| `physionet_wearable_stress_exercise` | Zenodo `13993658` (81.6 MB .rar) | 同一批 36/30/31 人 Empatica E4 数据，仅计 1 条。 |
| `uci_ppg_dalia` | Zenodo `3902728` (Monash `.ts`) / Zenodo `12793711` (`.mat`) | 同一批 15 人数据，仅计 UCI 母源。 |
| `zenodo_lt_af_wrist_ppg` (`23921320`) | 替代旧版受限 Zenodo `5815074` (8 人) | 仅计最新 2026-11-03 开放版 39 人。 |
| `physionet_dreamt` / `uci_wesad` / `figshare_case` / `zenodo_k_emocon` | 与 `multimodal-psg-eog` / `emg` 兄弟线跨表共享 | 第二阶段汇总总表时须按 `dataset_id`/DOI 去重！ |

---

## 3. 按采集形态严格分层的全量清单（共 55 套）

### A. 床旁临床 ICU / 手术室 / 急诊连续与报警流（8 套）
| `dataset_id` | 名称 / 机构与版本 | 权限 | 形态 / 原始性 | 同步等级 | 受试者 | 记录/段数 | 声明时长 (h) | 声明容量 (GB) | 采样率 | 许可 | 去重角色 |
|---|---|---|---|---|---:|---:|---:|---:|---|---|---|
| `physionet_mimic3wdb` | [MIMIC-III Waveform Database](https://physionet.org/content/mimic3wdb/1.0/) (`1.0 (published 2020-04-07)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 30,000 | 67,830 | 3,000,000.00 | 6,700.00 | 125 Hz (8/10/12-bit; ECG decimated peak-picked from 500 Hz with 2-14 ms jitter) | Open Data Commons Open Database License v1.0 (ODbL v1.0) | 独立 |
| `physionet_mimic3wdb_matched` | [MIMIC-III Waveform Database Matched Subset](https://physionet.org/content/mimic3wdb-matched/1.0/) (`1.0 (published 2020-04-07)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 10,282 | 22,317 | 未披露 | 2,400.00 | 125 Hz | Open Data Commons Open Database License v1.0 (ODbL v1.0) | 衍生/子集 |
| `physionet_mimic4wdb` | [MIMIC-IV Waveform Database](https://physionet.org/content/mimic4wdb/0.1.0/) (`0.1.0 (technical preview, published 2022-07-10)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 198 | 200 | 未披露 | 12.80 | 未披露 | Open Data Commons Open Database License v1.0 (ODbL v1.0) | 独立 |
| `physionet_mimicdb` | [MIMIC Database (MIMIC-I legacy)](https://physionet.org/content/mimicdb/1.0.0/) (`1.0.0 (published 2000-03-15)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 90 | 72 | 2,880.00 | 23.50 | ECG 500 Hz (12-bit); other signals bedside rate | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `vitaldb` | [VitalDB (High-Fidelity Multi-Parameter Vital Signs Database)](https://physionet.org/content/vitaldb/1.0.0/) (`1.0.0 (PhysioNet 2022-09-21; vitaldb.net ongoing)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 6,388 | 6,388 | 15,970.00 | 95.40 | 500 Hz (waveforms: ECG/PPG/ABP); 128 Hz (BIS EEG); 1-7 s (numerics) | Creative Commons Attribution 4.0 International (CC BY 4.0) | 独立 |
| `physionet_mc_med` | [MC-MED (Multimodal Clinical Monitoring in the Emergency Department)](https://physionet.org/content/mc-med/1.0.1/) (`1.0.1 (published 2025-09-25)`) | `credentialed_dua` | `continuous` / `mixed` | `L3_shared_container_or_hardware_clock` | 70,545 | 83,623 | 未披露 | 未披露 | 未披露 | PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA) | 独立 |
| `physionet_vtac` | [VTaC (Ventricular Tachycardia Alarms from ICU Monitors)](https://physionet.org/content/vtac/1.1/) (`1.1 (published 2026-09-14)`) | `open_direct` | `epoched` / `preprocessed_declared` | `L3_shared_container_or_hardware_clock` | 2,157 | 17,131 | 1,713.10 | 18.00 | 250 Hz (uniformly resampled) | Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0) | 独立 |
| `physionet_challenge_2015` | [PhysioNet/CinC Challenge 2015 (False Arrhythmia Alarms in ICU)](https://physionet.org/content/challenge-2015/1.0.0/) (`1.0.0 (published 2015-02-15)`) | `open_direct` | `epoched` / `preprocessed_declared` | `L3_shared_container_or_hardware_clock` | 未披露 | 750 | 65.62 | 未披露 | 250 Hz (resampled, bandpass 0.05-40 Hz) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |

### B. 衍生/清洗基准与呼吸麻醉子集（9 套 · 含 7 套 MIMIC/VitalDB 衍生与 2 套独立 CapnoBase）
| `dataset_id` | 名称 / 机构与版本 | 权限 | 形态 / 原始性 | 同步等级 | 受试者 | 记录/段数 | 声明时长 (h) | 声明容量 (GB) | 采样率 | 许可 | 去重角色 |
|---|---|---|---|---|---:|---:|---:|---:|---|---|---|
| `physionet_mimic_iii_ext_ppg` | [MIMIC-III-Ext-PPG (Cardiorespiratory Benchmark)](https://physionet.org/content/mimic-iii-ext-ppg/1.1.0/) (`1.1.0 (published 2026-03-17)`) | `credentialed_dua` | `epoched` / `derivative_declared` | `L3_shared_container_or_hardware_clock` | 6,189 | 6,399,754 | 53,331.00 | 未披露 | 125 Hz | PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA) | 衍生/子集 |
| `physionet_mimic_iii_ext_ca` | [MIMIC-III-Ext-CA (Cardiac Arrests in PPG)](https://physionet.org/content/mimic-iii-ext-ca/1.0.1/) (`1.0.1 (published 2026-11-16)`) | `credentialed_dua` | `epoched` / `derivative_declared` | `L2_same_subject_or_session_name` | 31 | 36 | 未披露 | 未披露 | 125 Hz (in referenced mimic3wdb-matched) | PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA) | 衍生/子集 |
| `physionet_bidmc` | [BIDMC PPG and Respiration Dataset](https://physionet.org/content/bidmc/1.0.0/) (`1.0.0 (published 2018-06-20)`) | `open_direct` | `continuous` / `derivative_declared` | `L3_shared_container_or_hardware_clock` | 53 | 53 | 7.07 | 0.21 | 125 Hz (waveforms); 1 Hz (numerics) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 衍生/子集 |
| `pulsedb` | [PulseDB (v2.0 Cleaned Cuff-Less BP Benchmark)](https://github.com/pulselabteam/PulseDB) (`v2_0 (paper Frontiers 2023-02-08)`) | `open_direct` | `epoched` / `derivative_declared` | `L3_shared_container_or_hardware_clock` | 5,361 | 5,245,454 | 14,570.71 | 未披露 | 125 Hz | Upstream ODbL v1.0 (MIMIC-III) & CC BY 4.0 (VitalDB); GitHub repo hosts links & scripts | 衍生/子集 |
| `physionet_pulsedb_ext_synthetic` | [PulseDB-Ext: Blood Pressure and Synthetic Modeled Quantities](https://physionet.org/content/pulsedb-ext-synthetic-model/1.0.0/) (`1.0.0 (published 2026-11-12)`) | `open_direct` | `epoched` / `derivative_declared` | `L3_shared_container_or_hardware_clock` | 未披露 | 100,000 | 未披露 | 2.30 | 100 uniform points per cardiac cycle (normalized) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 衍生/子集 |
| `zenodo_mimic_perform` | [MIMIC PERform Datasets (AF, Train/Test, Large RR)](https://zenodo.org/records/15906524) (`2.0 (published 2025-07-15)`) | `open_direct` | `epoched` / `derivative_declared` | `L3_shared_container_or_hardware_clock` | 1,283 | 6,940 | 未披露 | 1.94 | 125 Hz (from MIMIC-III) | Open Data Commons Open Database License v1.0 (ODbL v1.0) | 衍生/子集 |
| `uci_cuffless_bp` | [UCI Cuff-Less Blood Pressure Estimation](https://archive.ics.uci.edu/dataset/340/cuff+less+blood+pressure+estimation) (`UCI ID 340 (donated 2015-07-26)`) | `open_direct` | `epoched` / `preprocessed_declared` | `L3_shared_container_or_hardware_clock` | 未披露 | 12,000 | 未披露 | 3.10 | 125 Hz | CC BY 4.0 (UCI repository standard; check upstream PhysioNet terms) | 衍生/子集 |
| `borealis_capnobase_tbme` | [CapnoBase IEEE TBME Respiratory Rate Benchmark](https://doi.org/10.5683/SP2/NLB8IT) (`1.1 (2021-01-03)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 42 | 42 | 5.60 | 0.13 | 未披露 | not_reported (Borealis API license=None; check individual terms) | 独立 |
| `borealis_capnobase_long` | [CapnoBase 8-minute (long) Pediatric Dataset](https://doi.org/10.5683/SP2/MR0PTF) (`1.0 (2021-01-03)`) | `open_registration` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 9 | 9 | 1.20 | 0.04 | 未披露 | Borealis Dataverse Terms of Use (registered users accept terms) | 独立 |

### C. 临床指尖 / 便携设备 / 多波长 / 血氧监测队列（9 套）
| `dataset_id` | 名称 / 机构与版本 | 权限 | 形态 / 原始性 | 同步等级 | 受试者 | 记录/段数 | 声明时长 (h) | 声明容量 (GB) | 采样率 | 许可 | 去重角色 |
|---|---|---|---|---|---:|---:|---:|---:|---|---|---|
| `figshare_ppg_bp` | [PPG-BP Database (Guilin People's Hospital)](https://figshare.com/articles/dataset/PPG-BP_Database_zip/5459299) (`v5 (2022-09-22; paper 2018)`) | `open_direct` | `short_snapshot` / `raw_declared` | `L0_single_modality` | 219 | 657 | 0.38 | 0.00 | 1000 Hz (12-bit ADC; 660 nm red & 905 nm IR) | CC BY 4.0 (per Scientific Data paper PMC5827692; Figshare API license field null) | 独立 |
| `physionet_cardiowave_portable` | [CardioWave-Portable (Portable ECG & PPG for Cuffless BP)](https://physionet.org/content/cardiowave-portable/1.0.0/) (`1.0.0 (published 2026-09-30)`) | `credentialed_dua` | `short_snapshot` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 977 | 3,849 | 25.66 | 未披露 | 500 Hz (unfiltered raw digital counts) | PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA) | 独立 |
| `physionet_openox_repo` | [OpenOximetry Repository](https://physionet.org/content/openox-repo/1.1.1/) (`1.1.1 (published 2025-02-28)`) | `open_registration` | `continuous` / `mixed` | `L2_same_subject_or_session_name` | 未披露 | 未披露 | 未披露 | 未披露 | PPG 86 Hz (_ppg); ECG/ABP/Resp 150 Hz; reference oximeter 2 Hz | PhysioNet Restricted Health Data License 1.5.0 (registered + project DUA) | 独立 |
| `physionet_pulse_transit_time_ppg` | [Pulse Transit Time PPG Dataset](https://physionet.org/content/pulse-transit-time-ppg/1.1.0/) (`1.1.0 (published 2022-03-18)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 22 | 66 | 未披露 | 2.90 | PPG 1000 Hz (multi-LED 880/660/537 nm); ECG 500 Hz | Open Data Commons Open Database License v1.0 (ODbL v1.0) | 独立 |
| `physionet_finger_pip` | [Finger-PIP Database (Signals from Novel Biomedical FSR/PZT)](https://physionet.org/content/finger-pip-database/1.0.0/) (`1.0.0 (published 2026-11-25)`) | `open_direct` | `continuous` / `preprocessed_declared` | `L3_shared_container_or_hardware_clock` | 24 | 92 | 未披露 | 3.80 | 10000 Hz (50/100/150 Hz notch + 150 Hz LPF) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_senssmarttech` | [SensSmartTech (ECG/PCG/PPG/ACC Polycardiograph)](https://physionet.org/content/senssmarttech/1.0.0/) (`1.0.0 (published 2024-12-19)`) | `open_direct` | `short_snapshot` / `mixed` | `L3_shared_container_or_hardware_clock` | 32 | 338 | 2.82 | 0.78 | Native: ECG 500 Hz, PCG 1 kHz, PPG 100 Hz (660/800 nm); WFDB resampled 1 kHz | Creative Commons Attribution 4.0 International (CC BY 4.0) | 独立 |
| `physionet_bp_graphene_bioimpedance` | [Continuous Cuffless BP via Graphene Bioimpedance Tattoos](https://physionet.org/content/bp-graphene-bioimpedance/1.0.0/) (`1.0.0 (published 2022-06-04)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 7 | 未披露 | 28.00 | 2.30 | BioZ/BioZ-PPG 1250 Hz; Finapres BP 200 Hz; Finapres PPG 75 Hz | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_respiratory_oximetry_apnoea` | [Respiratory & Pulse Oximetry Waveforms During Simulated Apnoea](https://physionet.org/content/respiratory-oximetry-apnoea/1.0.0/) (`1.0.0 (published 2026-03-04)`) | `open_direct` | `epoched` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 20 | 160 | 2.67 | 0.24 | 未披露 | Creative Commons Attribution 4.0 International (CC BY 4.0) | 独立 |
| `physionet_heartcycle` | [HeartCycle (Synchronized ICG, ECHO, PPG, PCG, ECG)](https://physionet.org/content/heartcycle/1.0.0/) (`1.0.0 (published 2025-11-02)`) | `open_direct` | `epoched` / `mixed` | `L3_shared_container_or_hardware_clock` | 17 | 208 | 未披露 | 2.30 | 未披露 | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |

### D. 血糖变异与糖尿病专病 PPG 队列（3 套 · 高度契合糖尿病/血糖临床发现方向）
| `dataset_id` | 名称 / 机构与版本 | 权限 | 形态 / 原始性 | 同步等级 | 受试者 | 记录/段数 | 声明时长 (h) | 声明容量 (GB) | 采样率 | 许可 | 去重角色 |
|---|---|---|---|---|---:|---:|---:|---:|---|---|---|
| `physionet_big_ideas_glycemic` | [BIG IDEAs Lab Glycemic Variability and Wearable Device Data](https://physionet.org/content/big-ideas-glycemic-wearable/1.1.3/) (`1.1.3 (published 2026-04-13)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 16 | 16 | 未披露 | 34.10 | PPG/BVP 64 Hz; ACC 32 Hz; EDA/TEMP 4 Hz; HR 1 Hz; CGM 1/300 Hz | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `figshare_physiocgm` | [PhysioCGM (Multimodal Dataset for Non-Invasive Blood Glucose)](https://springernature.figshare.com/articles/dataset/PhysioCGM_a_multimodal_physiological_dataset_for_non-invasive_blood_glucose_estimation/28136294) (`v1 (published 2025-11-20)`) | `open_direct` | `continuous` / `mixed` | `L2_same_subject_or_session_name` | 10 | 未披露 | 未披露 | 25.04 | PPG 64 Hz (E4); ECG 250 Hz, Resp 25 Hz, ACC 100 Hz (Zephyr); EDA 4 Hz | CC0 1.0 Public Domain | 独立 |
| `zenodo_stuba_ppg_bgl` | [STU-BA PPG Dataset for Non-Invasive Blood Glucose Monitoring](https://zenodo.org/records/21978226) (`1.1.1 (published 2026-08-17)`) | `open_direct` | `short_snapshot` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 24 | 125 | 1.04 | 0.01 | 100 Hz (6-ch PPG + 3-axis ACC) | CC0 1.0 Public Domain | 独立 |

### E. 消费级 / 腕部可穿戴、长程动态房颤、血压与多模态应激（20 套）
| `dataset_id` | 名称 / 机构与版本 | 权限 | 形态 / 原始性 | 同步等级 | 受试者 | 记录/段数 | 声明时长 (h) | 声明容量 (GB) | 采样率 | 许可 | 去重角色 |
|---|---|---|---|---|---:|---:|---:|---:|---|---|---|
| `zenodo_lt_af_wrist_ppg` | [Long-Term ECG & Wrist-Based PPG with Annotated AF Episodes](https://zenodo.org/records/23921320) (`Zenodo 23921320 (published 2026-11-03; supersedes restricted 5815074)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 39 | 74 | 6,264.00 | 62.71 | PPG 100 Hz (green LED); ECG 500 Hz; wrist ACC 50 Hz; chest ACC 25 Hz | Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0, verified in LICENSE.txt) | 独立 |
| `zenodo_aurora_bp` | [Aurora-BP Study Dataset (Microsoft Research)](https://zenodo.org/records/19099166) (`Zenodo 19099166 (deposited 2026-03-18; paper 2022)`) | `open_direct` | `epoched` / `mixed` | `L3_shared_container_or_hardware_clock` | 1,221 | 39,230 | 未披露 | 6.68 | PPG (MAX30101) 250 Hz; ECG (ADS1292) 498.67 Hz | Microsoft Aurora-BP Data Use Agreement (no redistribution, no joining, non-PII; open download on Zenodo) | 独立 |
| `eth_wildppg` | [WildPPG (NeurIPS 2024 In-the-Wild Multi-Site PPG)](https://huggingface.co/datasets/eth-siplab/WildPPG) (`main (SHA 2b5701d1, NeurIPS 2024)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 16 | 16 | 216.00 | 0.63 | PPG (g/r/ir) 128 Hz; ECG 128 Hz; ACC 128 Hz; temp/alt 0.5 Hz | CC BY-NC-SA 4.0 | 独立 |
| `uci_ppg_dalia` | [PPG-DaLiA (Motion Compensation & HR in Daily Life)](https://archive.ics.uci.edu/dataset/495/ppg+dalia) (`UCI ID 495 (donated 2019-07-29)`) | `open_direct` | `continuous` / `mixed` | `L3_shared_container_or_hardware_clock` | 15 | 15 | 36.00 | 2.70 | E4 BVP/PPG 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz; RespiBAN ECG/Resp/ACC 700 Hz | CC BY 4.0 (UCI repository standard) | 独立 |
| `uci_wesad` | [WESAD (Wearable Stress and Affect Detection)](https://archive.ics.uci.edu/dataset/465/wesad+wearable+stress+and+affect+detection) (`UCI ID 465 (linked 2018-09-13)`) | `open_direct` | `continuous` / `mixed` | `L2_same_subject_or_session_name` | 15 | 15 | 未披露 | 未披露 | E4 BVP/PPG 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz; RespiBAN 700 Hz | not_reported explicitly on UCI external-link page | 独立 |
| `zenodo_galaxyppg` | [GalaxyPPG (Galaxy Watch 5 + Empatica E4 + Polar H10 ECG)](https://zenodo.org/records/14635823) (`1.0.0 (published 2025-01-20)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 24 | 24 | 未披露 | 0.48 | Galaxy Watch 5 PPG 25 Hz; E4 BVP 64 Hz; Polar H10 ECG 130 Hz | Creative Commons Attribution 4.0 International (CC BY 4.0) | 独立 |
| `physionet_auricle` | [Auricle (Multimodal Wearable Cardiovascular incl. Heart Failure)](https://physionet.org/content/auricle/1.0.1/) (`1.0.1 (published 2026-12-01)`) | `open_direct` | `continuous` / `preprocessed_declared` | `L3_shared_container_or_hardware_clock` | 70 | 107 | 53.50 | 15.10 | 1000 Hz (downsampled from 10 kHz after speech redaction) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_dreamt` | [DREAMT (Empatica E4 Wearable + Clinical PSG Sleep Apnea)](https://physionet.org/content/dreamt/2.2.0/) (`2.2.0 (published 2026-06-02)`) | `open_registration` | `continuous` / `mixed` | `L3_shared_container_or_hardware_clock` | 100 | 100 | 未披露 | 未披露 | data_64Hz: BVP 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz; data_100Hz: unified 100 Hz (PSG orig 200 Hz) | PhysioNet Restricted Health Data License 1.5.0 (registered + project DUA) | 独立 |
| `physionet_wearable_stress_exercise` | [Wearable Device Dataset from Induced Stress & Structured Exercise](https://physionet.org/content/wearable-device-dataset/1.0.1/) (`1.0.1 (published 2025-06-24)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 36 | 97 | 未披露 | 0.25 | BVP/PPG 64 Hz; ACC 32 Hz; EDA/TEMP 4 Hz | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_wearable_exam_stress` | [A Wearable Exam Stress Dataset (Predicting Cognitive Performance)](https://physionet.org/content/wearable-exam-stress/1.0.0/) (`1.0.0 (published 2022-05-26)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 10 | 30 | 60.00 | 0.08 | Empatica E4 native (stored in info.txt; typically 64 Hz BVP) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_cogwear` | [CogWear (Cognitive Effort w/ Consumer Wearables + Muse EEG)](https://physionet.org/content/consumer-grade-wearables/1.0.0/) (`1.0.0 (published 2023-03-31)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 24 | 未披露 | 未披露 | 2.70 | E4 BVP 64 Hz; Galaxy Watch4 PPG 25 Hz; Muse S EEG 256 Hz; EDA/TEMP 4 Hz | Open Data Commons Open Database License v1.0 (ODbL v1.0) | 独立 |
| `physionet_scientisst_move` | [ScientISST MOVE (Naturalistic Everyday Wearable Biosignals)](https://physionet.org/content/scientisst-move-biosignals/1.0.1/) (`1.0.1 (published 2024-03-25)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 17 | 51 | 10.48 | 0.45 | ScientISST (incl. finger PPG/ECG/EMG) 500 Hz; E4 PPG 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz | Creative Commons Attribution 4.0 International (CC BY 4.0) | 独立 |
| `physionet_brain_wearable_monitoring` | [Regulation of Brain Cognitive States w/ Wearable Monitoring](https://physionet.org/content/brain-wearable-monitoring/1.0.0/) (`1.0.0 (published 2023-12-18)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 20 | 20 | 未披露 | 2.70 | Muse EEG 256 Hz; Empatica E4 native (per-CSV sampling_rate row) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_simultaneous_measurements` | [Simultaneous Physiological Measurements w/ Five Devices](https://physionet.org/content/simultaneous-measurements/1.0.2/) (`1.0.2 (published 2023-01-18)`) | `open_direct` | `continuous` / `mixed` | `L3_shared_container_or_hardware_clock` | 13 | 13 | 4.33 | 1.70 | 1 Hz to 8000 Hz raw (merged resampled 256 Hz) | Creative Commons Attribution 4.0 International (CC BY 4.0) | 独立 |
| `physionet_wrist_ppg_exercise` | [Wrist PPG During Exercise](https://physionet.org/content/wrist/1.0.0/) (`1.0.0 (published 2017-10-20)`) | `open_direct` | `continuous` / `mixed` | `L3_shared_container_or_hardware_clock` | 8 | 未披露 | 未披露 | 0.05 | 256 Hz | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_in_gauge_en_gage` | [In-Gauge and En-Gage (School Wearable + Environment)](https://physionet.org/content/in-gauge-and-en-gage/1.0.0/) (`1.0.0 (published 2023-02-13)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 29 | 未披露 | 1,415.56 | 12.80 | Empatica E4 native (stored in per-file header) | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_movers` | [MOVERS (Emotional Video: PPG, GSR, Eye-Tracking, FER)](https://physionet.org/content/movers/1.0.0/) (`1.0.0 (published 2026-12-04)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 45 | 45 | 未披露 | 13.30 | Eye-tracking ~60 Hz; Shimmer3 GSR+/PPG rate inside CSV | Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0) | 独立 |
| `physionet_multimodal_nback_music` | [Multimodal Dataset for Working Memory in Presence of Music](https://physionet.org/content/multimodal-nback-music/1.0.0/) (`1.0.0 (published 2025-02-26)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 5 | 10 | 2.68 | 1.60 | Biopac (PPG/ECG/EMG/EDA/Resp) 2000 Hz; fNIRS 7.6294 Hz; E4 native | Open Data Commons Attribution License v1.0 (ODC-By v1.0) | 独立 |
| `physionet_neuro_stress_resilience_hci` | [Neurophysiological Dataset of Stress Resilience During HCI](https://physionet.org/content/neuro-stress-resilience-hci/1.0.0/) (`1.0.0 (published 2026-02-27)`) | `open_direct` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 35 | 35 | 17.50 | 19.10 | EEG/fNIRS 250 Hz; Eye 250 Hz (p01-p24) / 50 Hz (p25-p37); BVP/EDA/ACC rate in CSV | Open Data Commons Open Database License v1.0 (ODbL v1.0) | 独立 |
| `zenodo_ieee_spc_2015` | [IEEE Signal Processing Cup 2015 (TROIKA) Wrist PPG](https://zenodo.org/records/18484606) (`Zenodo 18484606 (2024-05; orig IEEE SPC 2015)`) | `open_direct` | `continuous` / `mixed` | `L3_shared_container_or_hardware_clock` | 未披露 | 22 | 未披露 | 0.14 | 未披露 | Creative Commons Attribution 4.0 International (CC BY 4.0 on Zenodo mirror) | 独立 |

### F. 手机摄像头 PPG、视频 rPPG（含接触 GT）与受控门户队列（6 套）
| `dataset_id` | 名称 / 机构与版本 | 权限 | 形态 / 原始性 | 同步等级 | 受试者 | 记录/段数 | 声明时长 (h) | 声明容量 (GB) | 采样率 | 许可 | 去重角色 |
|---|---|---|---|---|---:|---:|---:|---:|---|---|---|
| `physionet_butppg` | [BUT PPG v2.0.0 (Smartphone Camera PPG Database)](https://physionet.org/content/butppg/2.0.0/) (`2.0.0 (published 2024-08-23)`) | `open_direct` | `short_snapshot` / `raw_declared` | `L2_same_subject_or_session_name` | 50 | 3,888 | 10.80 | 0.20 | Smartphone PPG 30 Hz; ECG 1000 Hz; ACC 100 Hz | Creative Commons Attribution 4.0 International (CC BY 4.0) | 独立 |
| `figshare_case` | [CASE (Continuously Annotated Signals of Emotion)](https://springernature.figshare.com/articles/dataset/CASE_Dataset-full/8869157) (`v1 (published 2019-10-01)`) | `open_direct` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 30 | 30 | 20.00 | 4.55 | 1000 Hz (16-bit ADC) | CC0 1.0 Public Domain | 独立 |
| `synapse_deepbeat` | [Stanford DeepBeat (Wrist PPG AF & SQI)](https://www.synapse.org/Synapse:syn21985690) (`syn21985690 (modified 2020-04-25)`) | `restricted_application` | `epoched` / `preprocessed_declared` | `L1_same_dataset_unlinked` | 未披露 | 未披露 | 未披露 | 未披露 | 未披露 | Stanford non-commercial data use agreement (Synapse DUA) | 独立 |
| `synapse_ummc_simband` | [UMMC Simband Smartwatch AF/PAC/PVC Dataset](https://www.synapse.org/#!Synapse:syn23565056/wiki/608635) (`syn23565056 (GitHub Cassey2016)`) | `restricted_application` | `epoched` / `unknown` | `L1_same_dataset_unlinked` | 41 | 未披露 | 未披露 | 未披露 | 未披露 | Email approval required (Synapse ID + name + affiliation to dong.han@uconn.edu) | 独立 |
| `zenodo_k_emocon` | [K-EmoCon (Continuous Emotion in Naturalistic Conversations)](https://zenodo.org/records/3931963) (`1.0.0 (published 2020-07-07)`) | `restricted_application` | `continuous` / `raw_declared` | `L2_same_subject_or_session_name` | 32 | 16 | 2.67 | 未披露 | 未披露 | Restricted access (Zenodo access request required; license=None in API) | 独立 |
| `github_mmpd` | [MMPD (Multi-Domain Mobile Video Physiology / rPPG + GT PPG)](https://github.com/thuhci/MMPD_rPPG_Dataset) (`EMBC 2023 Oral (arXiv:2302.03840)`) | `restricted_application` | `continuous` / `raw_declared` | `L3_shared_container_or_hardware_clock` | 33 | 660 | 11.00 | 370.00 | 未披露 | Non-commercial academic protocol (signed letter emailed to Tsinghua Univ; commercial use banned) | 独立 |

---

## 4. 面向三大核心研究议题的专题提炼

### 4.1 核心同步假设：「事件后脑–心恢复时差」（需同人同时段真实同步）
- **临床手术室金矿**：`vitaldb`（6,388 例，单 `.vital` 文件内同时采集 **500 Hz ECG/PPG/ABP + 128 Hz 双通道 BIS/EEG + 麻醉/升压药物事件**，`open_direct` `CC BY 4.0`）！最适合检验药物/事件诱导下的脑电深度与外周脉搏/心率恢复时差。
- **睡眠觉醒与脑–心耦合**：`physionet_dreamt`（100 名 OSA 患者，Empatica E4 PPG + 完整临床 PSG 含 EEG/EOG/EMG/ECG，`open_registration`）。
- **应激–恢复实验室同步**：`physionet_neuro_stress_resilience_hci`（35 人，显式包含 **`Stress 1 → Recovery 1 → Stress 2 → Recovery 2`** 六阶段，同步 32-ch EEG + 8-ch fNIRS + Eye + E4 BVP，19.1 GB，`open_direct`！）、`physionet_cogwear`（24 人 Muse S EEG + Galaxy Watch 4 + E4）、`physionet_brain_wearable_monitoring`（20 人 Muse EEG + 双手 E4）。
- **同步警示**：**绝不可**把 `physionet_mimic3wdb`（高达 500 ms 可变跨通道延迟）、`zenodo_lt_af_wrist_ppg`（微调阶段假设了 0.3 s 固定脉冲延迟）或 `physionet_openox_repo`（`_ppg` 非同步）直接当作亚十毫秒级绝对脉搏到达时间/脑心时差真值！

### 4.2 缺模态与临床文本关注：缺模态鲁棒性与临床诊断文本
- **唯一直接附带自由文本影像报告的 PPG 大库**：`physionet_mc_med`（`rads.csv` 脱敏放射报告印象 + ICD-9/10 主诊断与既往史，需 `credentialed_dua`）。
- **可通过受控关联连接临床文本的大库**：`physionet_mimic3wdb_matched`（波形 `open_direct`，可通过 `subject_id` 关联需审批的 MIMIC-III Clinical `noteevents`）及 `physionet_mimic4wdb`（关联 MIMIC-IV Clinical）。
- **天然支持缺模态评测**：`vitaldb`、`physionet_auricle`（11 通道含心衰标签）、`physionet_dreamt`、`physionet_scientisst_move`、`physionet_simultaneous_measurements`（5 套设备同时采）。

### 4.3 临床标签与代谢发现关注：糖尿病 / 血糖 / 高血压 / 心血管临床标签发现
| 数据集 | 关键代谢 / 心血管标签（实测一手源） | 规模 | 获取门槛 |
|---|---|---|---|
| `zenodo_aurora_bp` | **糖尿病 n=118**、**高血压 n=434**、自报管理/未管 HTN (290/191)、心律失常 33、卒中 19、CAD 14、心衰 3、Fitzpatrick 肤色 | 1,221 人 / 39,230 次血压 | `open_direct`（受 Microsoft DUA 约束） |
| `physionet_big_ideas_glycemic` | **糖尿病前期/高正常 HbA1c (5.2–6.4%)** + Dexcom G6 5-min CGM 间质血糖 + 餐食日志 | 16 人 × 8–10 天 (34.1 GB) | `open_direct` (`ODC-By v1.0`) |
| `figshare_physiocgm` | **T1D（1 型糖尿病）** + CGM + 同步 ECG/Resp/EDA/PPG | 10 人 × ≤17 天 (25.04 GB) | `open_direct` (`CC0`) |
| `zenodo_stuba_ppg_bgl` | **T1DM (3) vs 正常 (21)** + 指尖毛细血管血糖 (mmol/L) + 6 通道三波长 PPG | 24 人 / 125 × 30 s | `open_direct` (`CC0`) |
| `figshare_ppg_bp` | **高血压、糖尿病、脑梗死、脑供血不足** + SBP/DBP | 219 人 / 657 × 2.1 s | `open_direct` (`CC BY 4.0`) |
| `physionet_cardiowave_portable` | **高血压确诊 n=265**、降压药 n=224 + 袖带 SBP/DBP | 977 人 / 3,849 × 24 s | `credentialed_dua` |
| `physionet_auricle` | **心衰 n=28** vs 非临床 n=42 + CNAP 连续血压/心排量 | 70 人 / 107 会话 (15.1 GB) | `open_direct` (`ODC-By v1.0`) |
| `zenodo_lt_af_wrist_ppg` | **疑似房颤长程发作**、高血压 I–III 期、合并症/用药 | 39 人 (35 含 PPG) / 261 天 (62.7 GB) | `open_direct` (`CC BY-NC-SA 4.0`) |
| `vitaldb` | 术前/术后 EMR 实验室检验含 **血糖 (`gluc`)、Hb、乳酸、ABG/SaO2** | 6,388 台手术 (95.4 GB) | `open_direct` (`CC BY 4.0`) |
| `physionet_butppg` | v2.0 扩展含单值 **BP、SpO2、血糖 (`glycaemia`)** 注解 | 50 人 / 3,888 × 10 s | `open_direct` (`CC BY 4.0`) |

---

## 5. 跨线交叉引用（OpenNeuro EEG）、排除项与失效门户留档

### 5.1 OpenNeuro EEG（488 套冻结快照）中提及 PPG 的 6 套（归 `openneuro-eeg` 线管辖，不重复入表）
只读核查 `data-inventory/openneuro-eeg/阶段调研证据-interim.json`：
- `ds001787` (`v1.1.1`, 24 人, CC0) — *EEG meditation study*
- `ds003838` (`v1.0.6`, 65 人, CC0) — *EEG, pupillometry, ECG and photoplethysmography, and behavioral data in the digit span task and rest*
- `ds005540` (`v1.0.7`, 59 人, CC0) — *EmoEEG-MC*（注：#10 审计警告其 `eeg/*_physio.json` `StartTime` 为 Unix Epoch 绝对秒数）
- `ds006848` (`v1.0.0`, 30 人, CC0) — *AlphaDirection1: EEG, ECG, PPG*
- `ds008302` (`v1.0.4`, 124 人, CC0) — *Cognitive overload and rest dataset. Simultaneous EEG + PPG + ECG + eye-tracking*
- `ds008836` (`v1.0.3`, 39 人, CC0) — *Heartbeat-evoked responses and self-reported meditative depth*

### 5.2 非原始 PPG 波形排除项（已实地抓页核实，避免误当 PPG 波形算规模）
- `blood-gas-oximetry` (`BOLD`, PhysioNet `v1.0`, `credentialed_dua`)：49,099 对表格化 SpO2/SaO2（源自 MIMIC-III/IV/eICU），**无原始 PPG 波形**。
- `noneeg` (PhysioNet `v1.0.0`, 3.7 MB, 40 记录)：腕部 `SpO2HR` + `AccTempEDA`，**无原始 PPG 波形**。
- `sleep-accel` (PhysioNet `v1.0.0`, 2.2 GB, 31 人)：Apple Watch **导出心率 bpm** 与加速度 + PSG 睡眠分期，**无原始 PPG 波形**。
- `qol-stress` (PhysioNet `v1.1.0`, 10.6 MB, 66 人)：Fitbit Charge 6 **ECG/EDA + 0.4–0.5 Hz 导出心率**，**无原始 PPG 波形**。
- `bigideaslab-step-hr-smartwatch` (PhysioNet `v1.0`, `open_registration`, 53 人)：单 CSV **对比心率 bpm**，**无原始 PPG 波形**。
- `D1NAMO-HR+` (Zenodo `21235053`, 91 MB, 9 名 T1D 患者)：仅含插补后 **HR 序列**，非 PPG 波形。

### 5.3 重定向 / 404 / 商业闭源参考（未凭记忆造数）
- **DEAP / AMIGOS (`eecs.qmul.ac.uk`)**：实测 HTTP 重定向至院系首页 `https://www.qmul.ac.uk/eecs/`（交由 `multimodal-psg-eog` 线或论文核验）。
- **MAHNOB-HCI (`mahnob-db.eu/hci-tagging/`)**：实测 HTTP 404。
- **Apple Heart and Movement Study (AHMS)**：商业研究闭源队列，无公开直接下载入口，仅作行业规模参照（不纳入一期可用清单）。
- **CapnoBase 其余 4 套子库**：`InVivo` (`10.5683/SP2/7JTWDZ`, 180.4 MB, 须逐文件申请)、`Respiratory Event Benchmark` (`10.5683/SP2/B1DDKP`, 55.1 MB)、`Simulation` (`10.5683/SP2/YP7VU5`, 合成模型)、`CSL Artifact Labels` (`10.5683/SP2/SJAKCB`, 仅标签)。
- **PURE / UBFC-rPPG**：经典桌面/摄像头 rPPG 基准，主线聚焦接触式 PPG，仅在讨论 rPPG 域迁移时提及。

---

## 6. 交付物与复现验证
- 脚本：[audit_ppg.py](audit_ppg.py)（含 30 字段严格 Schema 校验、`math.isfinite` 数值防 NaN/Inf 校验、`is_multimodal ↔ sync_evidence_level` 双向断言、`JSONL==TSV==MD` 对账、BOM 检查与 13 个阴性对照）。
- 数据表：[ppg_datasets.jsonl](ppg_datasets.jsonl) · [ppg_datasets.tsv](ppg_datasets.tsv)。
- 原始元数据缓存：`data-inventory/ppg/cache/`（含 40 份 PhysioNet 页面、Zenodo/Figshare/Borealis/HF JSON、PMC 摘录及 Aurora-BP/STU-BA 小型 CSV）。
