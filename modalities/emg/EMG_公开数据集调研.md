# EMG（表面/肌内肌电、EHG 与 MMG）公开数据集全量调研报告

> 审计日期：`2026-12-22`（UTC+8；采集时间戳 `2026-12-21T19:12:00+00:00`）
> 核验原则：**零幻觉 / 一手溯源 / 不下载波形**。全部条目均由可复现脚本 [`audit_emg.py`](audit_emg.py) 基于 `_cache/` 中的实时网页/API/S3 `HEAD`/Crossref 原始响应生成，数据文件 [`emg_datasets.jsonl`](emg_datasets.jsonl) 与 [`emg_datasets.tsv`](emg_datasets.tsv) 满足统一 30 字段 Schema 无损一致。
> 权限映射说明：PhysioNet 标注为 `"Restricted Access"` 但**仅需注册账号并在线签署 DUA、页面未列 CITI 资质审查**的数据集（`hand-kinematics-semg`、`e2tpehg-db`）以及需免费账号的 Kaggle（`FORS-EMG`）、邮件注册的 `EMG-UKA` 归入 `open_registration`；PhysioNet `"Contributor Review"` 且明确要求 **CITI 培训 + 资质认证 + 作者审核**的 `scai-sci-gait` 归入 `credentialed_dua`。`storage_gb_declared` 汇总混含十进制 GB（S3/Zenodo/Figshare/Mendeley/Dataverse/HF/Dryad 精确字节÷`1e9`）与 PhysioNet 页面标称 GB/MB。

## 1. 核心结论（先看数字与口径边界）

- **全表收录 52 套**：包含 **46 套骨骼肌/面部语音/临床针电极/步态/脑-肌库**（其中 1 套 `openneuro_ds005873_seizeit2` **与 `openneuro-eeg` 重叠**，去重后独立非 OpenNeuro **45 套**）、**5 套子宫平滑肌电 EHG** 与 **1 套子宫磁肌图 MMG**（物理传感器不同，均与骨骼肌严格分账）。
- **真正撑起大规模预训练的公开核心库（十亿级采样点 / 百 GB 级）**：
  1. **Meta Reality Labs 腕带 sEMG 三件套（合计 928.33 GB S3 原包，均 `CC-BY-NC-*`，高通滤波/未明）**：`emg2pose`（462.82 GB，193 人 / **370.00 h** / 2 kHz / 16 ch + 26 相机手部 MoCap）、`emg2qwerty`（308.38 GB，108 人 / **346.00 h** / 2 kHz / 32 ch 双腕）、`generic-neuromotor-interface` *Nature* 2025（**157.12 GB** = wrist 49.10 + discrete_gestures 33.36 + handwriting 74.66，300 任务人槽位，CSV 有限分段下界 ≥**76.24 h**，含 `handwriting` `end=inf` 未计入）。
  2. **高密度 HD-sEMG 网格库（合计 >660 GB）**：`CEMHSEY`（Zenodo 两部分合计 **330.47 GB**，多天连续采集，*Sci Data* 2025）、`Hyser v2.0.0`（**142.80 GB**，20 人 × 2 天，256 ch，ODC-By）、`Malešević 65 手势`（**140.74 GB**，20 人，128 ch，CC0）、`HD-FW KIN`（**113.90 GB**，21 人 × 3 会话，**448 ch**，需在线注册 DUA）、`RPC-Net v3`（**25.53 GB**，32 人槽位，干/湿电极）、`FlexWear-HD`（**7.90 GB**，13 人 × 2 会话，64 ch @ 4 kHz）。
  3. **多模态假肢/癫痫/步态特色库**：`Ninapro DB10 / MeganePro`（Harvard Dataverse **291.04 GB**，含大量第一视角视频与眼动）、`Camargo 2021`（Mendeley 三部分 **25.41 GB**）、`SeizeIT2 / ds005873`（OpenNeuro CC0，125 例局灶癫痫患者，README 声明 **~11,640 h** 可穿戴 bte-EEG+ECG+左三角肌 EMG+IMU，**与 OpenNeuro EEG 线重叠防重算**！）。
- **绝对稀缺项（重要科研提示）**：
  - **临床针电极/肌内 EMG 极少**：全网仅核实到 `Algiers`（241 例：50 正常 / 98 肌病 / 93 神经病变，32,768 Hz，CC BY 4.0）和教学级 `emgdb`（3 例，5.1 MB）；**无大规模附带自由文本诊断报告的公开 EMG 库**（`has_diagnostic_text = 0`）。
  - **真正跨模态脑-肌同步（EEG + EMG）公开库很少**：独立库仅 `PhysioNet multimodal-gait-dataset`（2026-04，59 人，19 EEG + 12 sEMG + 17 IMU + 力台，CC-BY-4.0）、`WAY-EEG-GAL`（12 人，32 EEG + 5 EMG + 3D 运动学 + 抓握力，CC0）、`SeizeIT2`（125 患者，OpenNeuro 重叠）及 36 套含同文件 `EMG` 辅助通道的 OpenNeuro EEG 库（详见第 5 节）。
  - **电极偏移/跨天稳健性黄金库**：全表 **17 套**明确包含跨天或多会话重复采集（代表：`GRABMyo` 43 人 × 3 天 + `GRABMyoFlow` 20 新人 × 3 天、`CEMHSEY` 连续多天、`Ninapro DB6` 10 人 × 5 天 × 2 次、`Hyser` 20 人 × 2 天、`RPC-Net DS2` 16 人 × 2 次、`FlexWear-HD` 13 人 × 2 次）。
- **严防过度声称与重复计算**：
  - **零 `L4_waveform_verified_sync`**：未下载波形，最高仅标 `L3_shared_container_or_hardware_clock`（文档/容器声明同步）。
  - **`Ninapro DB9` 已剔出 EMG 主表**：经核实为复用 DB1/DB2/DB5 的 77 名受试者标定运动学手套数据，不含独立 sEMG。
  - **Ljubljana 子宫 EHG 池 4 库同源**（1997–2006 年约 1,211 条母池）：`tpehgdb`（300 条 / 150.0 h）、`tpehgt`（31 条 / 15.5 h）、`icehg-ds`（126 条 / 63.0 h）与 2026-12 新发布的 `e2tpehg-db`（537 条 / 268.5 h）**严禁直接相加**！

## 2. 汇总统计与可机审口径（JSONL == TSV == MD）

| 口径维度 | 数值 | 说明 |
|---|---:|---|
| 全表总条目数 | 52 | Skeletal/Speech/Needle/Rehab 46 + EHG 5 + MMG 1 |
| 独立非 OpenNeuro 骨骼肌/语音/针电极/步态 | 45 | 已剔除 6 套子宫 EHG/MMG 与 1 套 `ds005873`（SeizeIT2） |
| ├─ 受试者简单求和（41/45 套已报） | ≥2562 | 含 Meta GNI 300 槽位与 Ninapro/Meta 潜在跨库重叠，仅作量级上界参考 |
| ├─ 已报时长求和（7/45 套已报） | ≥828.32 h | 含 `emg2pose` 370 + `emg2qwerty` 346 + `GNI` ≥76.24 + `GRABMyo` 20.07 等；大量手势库未披露总时长 |
| ├─ 已报容量求和（30/45 套已报） | ≥2062.92 GB | 含 `open_direct` 直下 ≥1944.50 GB（注：DB10/Camargo/PutEMG 含视频/运动学） |
| 若含 `SeizeIT2 (ds005873)`（与 OpenNeuro 重叠） | ≥12468.32 h | README 声明 ~11,640 h，须在跨模态总表去重 |
| 子宫 EHG（5）+ MMG（1）已报容量 | 4.32 GB | 卢布尔雅那 4 库表面合计 497.00 h（母池重叠，禁盲加） |
| 权限分布（全 52 套） | `open_direct=47` / `open_registration=4` / `credentialed_dua=1` / `restricted_application=0` | 独立骨骼肌（45 套）中 `open_direct=41` |
| 原始 vs 预处理（全 52 套） | `raw_declared=14` / `preprocessed_declared=10` / `mixed=9` / `derivative_declared=1` / `unknown=18` | Meta `emg2pose`/`emg2qwerty` 代码证实已高通滤波，诚实标为 `preprocessed_declared` |
| 多模态 vs 单模态（全 52 套） | 多模态 32 / 单模态 20 | 仅计真实共采第二物理波形/运动学/音视频模态；临床标签不计多模态 |
| 同步证据等级（全 52 套） | `L3=25` / `L2=7` / `L1=0` / `L0=20` / `L4=0` | 未下波形实测，零 `L4` |
| 许可为空 / 未披露 | `null=0` / `not_reported=15` | 严格禁 `null`，缺项统一写 `not_reported` |

### Meta `generic-neuromotor-interface` 实时 S3 元数据对账（`*_corpus.csv`）

| 任务子集 | 独立用户数 | HDF5 文件数 | CSV 行/分段数 | 有限时长分段数 | 有限时长合计 (h) | S3 tar 精确字节 / GB |
|---|---:|---:|---:|---:|---:|---:|
| `discrete_gestures` | 100 | 100 | 1192 | 1192 | 40.00 | 33.36 GB |
| `wrist` | 100 | 182 | 3350 | 3350 | 36.24 | 49.10 GB |
| `handwriting` | 100 | 807 | 807 | 0（全部 `end=inf`） | 未披露 | 74.66 GB |

> 注：网上二手帖子曾声称 GNI 总计 263 h；实盘拉取官方 S3 `*_corpus.csv` 仅核实 `discrete_gestures` 40.00 h + `wrist` 36.24 h 有限分段（`handwriting` CSV 全为 `start=0, end=inf`），故主表严格记为 **下界 ≥76.24 h**，绝不采信二手传闻数字。

<!-- SUMMARY_STATS_JSON:BEGIN -->
```json
{
  "total_entries": 52,
  "skeletal_speech_needle_incl_seizeit2": 46,
  "skeletal_speech_needle_excl_openneuro": 45,
  "uterine_ehg_entries": 5,
  "uterine_mmg_entries": 1,
  "openneuro_overlap_entries": 1,
  "by_access_tier_all": {
    "credentialed_dua": 1,
    "open_direct": 47,
    "open_registration": 4
  },
  "by_access_tier_skeletal_no_on": {
    "credentialed_dua": 1,
    "open_direct": 41,
    "open_registration": 3
  },
  "by_raw_or_processed_all": {
    "derivative_declared": 1,
    "mixed": 9,
    "preprocessed_declared": 10,
    "raw_declared": 14,
    "unknown": 18
  },
  "by_recording_type_all": {
    "continuous": 13,
    "epoched": 35,
    "mixed": 3,
    "short_snapshot": 1
  },
  "by_sync_level_all": {
    "L0_single_modality": 20,
    "L2_same_subject_or_session_name": 7,
    "L3_shared_container_or_hardware_clock": 25
  },
  "by_verification_status_all": {
    "api_tree_verified": 25,
    "paper_only_needs_portal_check": 3,
    "primary_page_verified": 24
  },
  "multimodal_count_all": 32,
  "multiday_multisession_count_all": 17,
  "has_diagnostic_text_count_all": 0,
  "null_license_count": 0,
  "not_reported_license_count": 15,
  "L4_count": 0,
  "declared_subjects_reported_n_skeletal_no_on": 41,
  "declared_subjects_raw_sum_skeletal_no_on": 2562,
  "declared_hours_reported_n_skeletal_no_on": 7,
  "declared_hours_sum_skeletal_no_on": 828.32,
  "declared_hours_sum_skeletal_incl_seizeit2": 12468.32,
  "declared_gb_reported_n_skeletal_no_on": 30,
  "declared_gb_sum_skeletal_no_on": 2062.92,
  "declared_gb_sum_skeletal_no_on_open_direct": 1944.5,
  "declared_gb_sum_all": 2114.86,
  "declared_hours_sum_ehg_ljubljana_naive_sum": 497.0,
  "declared_gb_sum_uterine_all": 4.32,
  "category_counts": {
    "A_Meta_Neuromotor_Wristband": 3,
    "B_HD_sEMG_Grids": 8,
    "C_Ninapro_Prosthetics": 9,
    "D_Sparse_Forearm_Wrist_Gesture": 9,
    "E_Facial_Speech_sEMG": 3,
    "F_Clinical_Needle_iEMG": 2,
    "G_LowerLimb_Gait_Rehab": 9,
    "H_Multimodal_BrainMuscle_Wearable": 3,
    "I_Uterine_EHG_and_MMG": 6
  }
}
```
<!-- SUMMARY_STATS_JSON:END -->

## 3. 分类数据集总表（按传感器形态与临床/HCI 域）

### 3.1 大规模腕带/神经运动交互 sEMG（Meta Reality Labs / CTRL-labs）（3 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `meta_emg2pose` | emg2pose: Large and Diverse Benchmark for sEMG Hand Pose Estimation | [GitHub / AWS S3 (Meta Reality Labs)](https://github.com/facebookresearch/emg2pose) | 193 | 25253 | 370.00 | 462.82 | 2000 | 16 (single wrist band per HDF5 hand file) | `open_direct` | `CC-BY-NC-SA-4.0` | `preprocessed_declared` | `L3` | 是 |
| `meta_emg2qwerty` | emg2qwerty: Touch Typing Dataset using Surface Electromyography | [GitHub / AWS S3 (Meta Reality Labs)](https://github.com/facebookresearch/emg2qwerty) | 108 | 1135 | 346.00 | 308.38 | 2000 | 32 (16 left wrist + 16 right wrist) | `open_direct` | `CC-BY-NC-SA-4.0` | `preprocessed_declared` | `L0` | 是 |
| `meta_generic_neuromotor_interface` | Generic Non-Invasive Neuromotor Interface Dataset (Nature 2025) | [GitHub / AWS S3 (Meta Reality Labs)](https://github.com/facebookresearch/generic-neuromotor-interface) | 300 | 1089 | 76.24 | 157.12 | 2000 | 16 (single wrist sEMG-RD band) | `open_direct` | `CC-BY-NC-4.0` | `unknown` | `L3` | 是 |
### 3.2 高密度表面肌电网格 HD-sEMG（64–448 通道）（8 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `physionet_hd_semg_hyser` | Hyser: High-Density Surface Electromyogram Recordings | [PhysioNet](https://physionet.org/content/hd-semg/2.0.0/) | 20 | 未披露 | 未披露 | 142.80 | 2048 (EMG); 100 (Force) | 256 (HD-sEMG grids) | `open_direct` | `ODC-By-1.0` | `mixed` | `L3` | 是 |
| `physionet_hand_kinematics_semg` | HD-FW KIN: Forearm & Wrist 448-ch HD-sEMG + Hand Kinematics | [PhysioNet](https://physionet.org/content/hand-kinematics-semg/1.0.0/) | 21 | 312 | 未披露 | 113.90 | 200 (glove); EMG Hz not_reported on landing snippet | 448 (forearm 3×8×8=192 + wrist 4×5×13=260 nominal; page states 448 ch) | `open_registration` | `PhysioNet Restricted Health Data License 1.5.0` | `raw_declared` | `L3` | 是 |
| `zenodo_cemhsey` | CEMHSEY: Consecutive Multi-Day HD-sEMG Dataset (Parts I & II) | [Zenodo](https://zenodo.org/records/15077957) | 19 | 未披露 | 未披露 | 330.47 | not_reported | not_reported_in_api | `open_direct` | `CC-BY-4.0` | `unknown` | `L0` | 是 |
| `figshare_malesevic_65g` | HD-sEMG Database of 65 Isometric Hand Gestures (Malešević et al.) | [Figshare](https://figshare.com/collections/_/5090861) | 20 | 20 | 未披露 | 140.74 | not_reported | 128 (two electrode grids on forearm) | `open_direct` | `CC0` | `unknown` | `L3` | 否 |
| `zenodo_rpcnet_hdemg` | RPC-Net Dataset: Forearm HD-sEMG & 29-DOF Hand Kinematics | [Zenodo](https://zenodo.org/records/16789929) | 32 | 未披露 | 未披露 | 25.53 | 2048 (v1.0.0 MEACS; v3 DS2/3 verify README) | 96 (v1.0.0: 6×16 array; v3 README not accessible via HTTP 404) | `open_direct` | `CC-BY-4.0` | `unknown` | `L3` | 是 |
| `hf_flexwear_hd` | FlexWear-HD (EMGBench 2024 Forearm Hydrogel HD-sEMG) | [Hugging Face](https://huggingface.co/datasets/jehanyang/FlexWear-HD) | 13 | 26 | 未披露 | 7.90 | 4000 | 64 (hydrogel forearm array) | `open_direct` | `CC-BY-4.0` | `unknown` | `L0` | 是 |
| `figshare_capgmyo_dba` | CapgMyo DB-a (128-ch Instantaneous sEMG Images) | [Figshare](https://figshare.com/articles/dataset/Data_from_Gesture_Recognition_by_Instantaneous_Surface_EMG_Images_CapgMyo-DBa/7210397) | 18 | 18 | 未披露 | 1.41 | 1000 | 128 (8×16 matrix differential array) | `open_direct` | `not_reported` | `unknown` | `L0` | 否 |
| `mendeley_openhdemg_sample` | openhdemg Tutorial Decomposed HD-sEMG Longitudinal Sample | [Mendeley Data](https://data.mendeley.com/datasets/g2p2r6b5zr/1) | 1 | 4 | 未披露 | 0.08 | not_reported | not_reported | `open_direct` | `CC-BY-4.0` | `derivative_declared` | `L0` | 是 |
### 3.3 Ninapro 多模态假肢控制系列（DB1–DB8, DB10；DB9 见排除表）（9 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `ninapro_db1` | Ninapro DB1 (Otto Bock sEMG + CyberGlove II) | [Ninapro (HES-SO Valais)](https://ninapro.hevs.ch/instructions/DB1.html) | 27 | 27 | 未披露 | 未披露 | not_reported_on_html | 10 (Otto Bock MyoBock 13E200) | `open_direct` | `not_reported` | `preprocessed_declared` | `L3` | 否 |
| `ninapro_db2` | Ninapro DB2 (Delsys Trigno Intact sEMG + Kinematics/Force/IMU) | [Ninapro (HES-SO Valais)](https://ninapro.hevs.ch/instructions/DB2.html) | 40 | 40 | 未披露 | 未披露 | not_reported_on_html | 12 (Delsys Trigno Wireless) | `open_direct` | `not_reported` | `preprocessed_declared` | `L3` | 否 |
| `ninapro_db3` | Ninapro DB3 (11 Transradial Amputees sEMG + IMU/Force) | [Ninapro (HES-SO Valais)](https://ninapro.hevs.ch/instructions/DB3.html) | 11 | 11 | 未披露 | 未披露 | not_reported_on_html | up to 12 (Delsys Trigno Wireless) | `open_direct` | `not_reported` | `preprocessed_declared` | `L3` | 否 |
| `ninapro_db4` | Ninapro DB4 (12 Cometa Electrodes + CyberGlove II) | [Ninapro / Zenodo](https://zenodo.org/records/1000138) | 10 | 10 | 未披露 | 2.29 | 2000 | 12 (Cometa wireless single-differential) | `open_direct` | `cc-by-nd-4.0` | `mixed` | `L3` | 否 |
| `ninapro_db5` | Ninapro DB5 (Dual Thalmic Myo Armbands, 16 ch) | [Ninapro / Zenodo](https://zenodo.org/records/1000116) | 10 | 10 | 未披露 | 0.20 | 200 | 16 (2× Thalmic Myo armbands, 2nd tilted 22.5°) | `open_direct` | `cc-by-nd-4.0` | `mixed` | `L3` | 否 |
| `ninapro_db6` | Ninapro DB6 (Multi-Day Repeatability, 5 Days × 2 Sessions/Day) | [Ninapro (HES-SO Valais)](https://ninapro.hevs.ch/instructions/DB6.html) | 10 | 20 | 未披露 | 未披露 | 2000 | 14 (Delsys Trigno double-differential) | `open_direct` | `not_reported` | `preprocessed_declared` | `L2` | 是 |
| `ninapro_db7` | Ninapro DB7 (20 Intact + 2 Amputees sEMG + 9-axis IMU + Glove) | [Ninapro (HES-SO Valais)](https://ninapro.hevs.ch/instructions/DB7.html) | 22 | 22 | 未披露 | 未披露 | 2000 | 12 (Delsys Trigno IM) | `open_direct` | `not_reported` | `preprocessed_declared` | `L3` | 否 |
| `ninapro_db8` | Ninapro DB8 (Bilateral Mirrored Finger Regression, 16 ch) | [Ninapro (HES-SO Valais)](https://ninapro.hevs.ch/instructions/DB8.html) | 12 | 36 | 未披露 | 未披露 | 1111 (native sEMG; upsampled to 2000) | 16 (Delsys Trigno IM, 2×8 rows) | `open_direct` | `not_reported` | `preprocessed_declared` | `L3` | 否 |
| `ninapro_db10_meganepro` | Ninapro DB10 / MeganePro (MDS1, MDS2, MDS4, MDSInfo) | [Harvard Dataverse / Ninapro](https://ninapro.hevs.ch/instructions/DB10.html) | 45 | 557 | 未披露 | 291.04 | not_reported_in_api | 12 (Delsys Trigno per Ninapro home) | `open_direct` | `CC-BY-4.0` | `mixed` | `L2` | 否 |
### 3.4 稀疏前臂/腕部手势与多天 sEMG（4–28 通道）（9 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `physionet_grabmyo` | GRABMyo: Gesture Recognition and Biometrics ElectroMyogram | [PhysioNet](https://physionet.org/content/grabmyo/1.1.0/) | 43 | 14448 | 20.07 | 9.40 | 2048 | 28 active (16 forearm + 12 wrist; 32 WFDB cols w/ 4 unused) | `open_direct` | `CC-BY-4.0` | `raw_declared` | `L0` | 是 |
| `physionet_grabmyo_flow` | GRABMyoFlow: Dataset Extension (Static + Dynamic Transitions) | [PhysioNet](https://physionet.org/content/grabmyo-flow/1.0.0/) | 20 | 未披露 | 未披露 | 4.40 | 2048 | 12 (wrist-only, matching GRABMyo wrist rings) | `open_direct` | `CC-BY-4.0` | `raw_declared` | `L0` | 是 |
| `zenodo_emg_epn_612` | EMG-EPN-612 Dataset (612 Subjects Myo Armband) | [Zenodo](https://zenodo.org/records/4421500) | 612 | 183600 | 未披露 | 5.48 | 200 (Myo armband nominal; not stated in Zenodo snippet) | 8 (Myo armband nominal; not stated in Zenodo snippet) | `open_direct` | `CC-BY-4.0` | `unknown` | `L0` | 否 |
| `putemg_poznan` | putEMG: Surface EMG Hand Gesture Recognition Dataset | [Poznań Univ. of Technology (biolab-put)](https://github.com/biolab-put/putemg-downloader) | 44 | 未披露 | 未披露 | 未披露 | not_reported_in_abstract | 24 (forearm sEMG) | `open_direct` | `CC-BY-NC-4.0` | `raw_declared` | `L2` | 否 |
| `github_biopatrec` | BioPatRec Data_Repository (7 Multi-Cohort sEMG Subsets) | [GitHub (biopatrec/biopatrec)](https://github.com/biopatrec/biopatrec/tree/Data_Repository) | 未披露 | 143 | 未披露 | 1.02 | not_reported_in_api | 4 / 8 / 16 (subset-dependent: forearm & lower-limb) | `open_direct` | `not_reported` | `unknown` | `L0` | 否 |
| `uci_481_gestures` | UCI EMG Data for Gestures (Myo Bracelet, 36 Subjects) | [UCI ML Repository](https://archive.ics.uci.edu/dataset/481/emg+data+for+gestures) | 36 | 72 | 未披露 | 未披露 | not_reported_in_api | 8 (Myo Thalmic bracelet) | `open_direct` | `not_reported` | `raw_declared` | `L0` | 否 |
| `uci_213_physaction` | UCI EMG Physical Action Data Set (Normal vs Aggressive) | [UCI ML Repository](https://archive.ics.uci.edu/dataset/213/emg+physical+action+data+set) | 4 | 80 | 未披露 | 未披露 | not_reported_in_api | 8 (biceps, triceps, thighs, hamstrings) | `open_direct` | `not_reported` | `unknown` | `L0` | 否 |
| `github_myo_dataset` | Myo Dataset (Rock-Paper-Scissors sEMG + IMU Orientation) | [GitHub (michidk/myo-dataset)](https://github.com/michidk/myo-dataset) | 13 | 未披露 | 未披露 | 未披露 | not_reported_in_readme | 8 (Myo armband) | `open_direct` | `not_reported` | `raw_declared` | `L2` | 否 |
| `kaggle_fors_emg` | FORS-EMG: Multi-Orientation Forearm sEMG Dataset | [Kaggle / arXiv](https://www.kaggle.com/datasets/ummerummanchaity/fors-emg-a-novel-semg-dataset) | 19 | 未披露 | 未披露 | 未披露 | not_reported_in_abstract | 8 (MFI EMG electrodes: elbow + mid-forearm) | `open_registration` | `not_reported` | `unknown` | `L0` | 否 |
### 3.5 面部/口面部与无声语音 sEMG（3 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `zenodo_silent_speech_gaddy` | Silent Speech EMG (Gaddy & Klein, EMNLP 2020) | [Zenodo / GitHub](https://zenodo.org/records/4064409) | 未披露 | 未披露 | 未披露 | 3.92 | not_reported_in_api | not_reported_in_api | `open_direct` | `CC-BY-4.0` | `unknown` | `L3` | 否 |
| `bremen_emg_uka` | EMG-UKA Corpus (Facial Speech Electromyography) | [University of Bremen CSL](https://www.csl.uni-bremen.de/CorpusData/download.php?crps=EMG) | 未披露 | 未披露 | 未披露 | 未披露 | not_reported_on_portal | not_reported_on_portal | `open_registration` | `not_reported` | `unknown` | `L2` | 否 |
| `osf_myoverse_emg2speech` | emg2speech: Orofacial sEMG-to-Speech (Healthy + ALS Patient) | [OSF (Box external storage) / GitHub](https://osf.io/65vbx/) | 未披露 | 未披露 | 未披露 | 未披露 | not_reported_in_readme | not_reported_in_readme | `open_direct` | `not_reported` | `unknown` | `L2` | 否 |
### 3.6 临床针电极/肌内 EMG（神经病变 / 肌病）（2 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `physionet_emgdb` | Examples of Electromyograms (Clinical Needle EMG) | [PhysioNet](https://physionet.org/content/emgdb/1.0.0/) | 3 | 3 | 未披露 | 0.01 | 4000 (recorded at 50000, downsampled to 4000) | 1 (25 mm concentric needle, tibialis anterior) | `open_direct` | `ODC-By-1.0` | `preprocessed_declared` | `L0` | 否 |
| `mendeley_algiers_iemg` | Algiers University Hospital Clinical Needle EMG (Healthy/Myopathy/Neuropathy) | [Mendeley Data](https://data.mendeley.com/datasets/543xpjycj9/1) | 241 | 未披露 | 未披露 | 未披露 | 32768 | 2-ch headbox (deltoid & biceps brachii folders; exact ch/file not in API) | `open_direct` | `CC-BY-4.0` | `raw_declared` | `L0` | 否 |
### 3.7 下肢步态/运动/康复 EMG（9 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `physionet_semg_walking` | Long-Lasting Ground Walking Lower-Limb sEMG (Di Nardo et al.) | [PhysioNet](https://physionet.org/content/semg/1.0.1/) | 31 | 31 | 2.58 | 0.43 | 2000 | 10 sEMG (5/leg: GL, TA, RF, Ham, VL) + footswitch + goniometer | `open_direct` | `ODC-By-1.0` | `raw_declared` | `L3` | 否 |
| `physionet_multimodal_gait` | Multimodal Gait Dataset (EEG + 12-ch sEMG + IMU + Force Plates) | [PhysioNet](https://physionet.org/content/multimodal-gait-dataset/1.0.0/) | 59 | 177 | 2.95 | 6.50 | 1000 (EMG); 300 (EEG) | 12 (sEMG) + 19 (EEG) + 17 IMUs + bilateral force plates | `open_direct` | `CC-BY-4.0` | `raw_declared` | `L3` | 否 |
| `physionet_scai_sci_gait` | SCAI-SCI Gait Dataset (Spinal Cord Injury Clinical Gait + sEMG) | [PhysioNet](https://physionet.org/content/scai-sci-gait/1.0.0/) | 240 | 300 | 未披露 | 4.52 | 2000 nominal EMG (analog stream: 500-2000 Hz across trials) | variable (TA, GL, BF, VM etc. in 194/300 C3D trials) | `credentialed_dua` | `PhysioNet Contributor Review Health Data License 1.5.0` | `raw_declared` | `L3` | 否 |
| `physionet_taichidb` | Tai Chi, Physiological Complexity, and Healthy Aging (Gait + EMG) | [PhysioNet](https://physionet.org/content/taichidb/1.0.2/) | 87 | 398 | 未披露 | 2.30 | 1500 | not_reported_on_page_snippet (lower-extremity agonist/antagonist) | `open_direct` | `ODC-By-1.0` | `raw_declared` | `L3` | 是 |
| `physionet_plantar` | Modulation of Plantar Pressure and Muscle During Gait | [PhysioNet](https://physionet.org/content/plantar/1.0.0/) | 20 | 未披露 | 未披露 | 0.02 | 1000 (EMG); 50 (Plantar pressure) | 2 (right gastrocnemius medialis & tibialis anterior) | `open_direct` | `ODC-By-1.0` | `unknown` | `L3` | 否 |
| `figshare_lencioni_gait` | Human Kinematic, Kinetic & EMG Gait/Stairs Dataset (Lencioni et al.) | [Figshare](https://figshare.com/collections/_/4494755) | 50 | 50 | 未披露 | 0.52 | not_reported_in_collection_desc (stored in EMGfreq field) | not_reported_in_collection_desc (dominant-leg muscles) | `open_direct` | `CC0` | `mixed` | `L3` | 否 |
| `mendeley_camargo_lowerlimb` | Camargo et al. 2021 Lower Limb Biomechanics (Parts 1-3, Georgia Tech EPIC) | [Mendeley Data](https://data.mendeley.com/datasets/fcgm3chfff/1) | 22 | 23 | 未披露 | 25.41 | not_reported_in_mendeley_api | not_reported_in_mendeley_api | `open_direct` | `CC-BY-4.0` | `unknown` | `L2` | 否 |
| `dryad_age_leg_emg` | Leg Muscle sEMG During Treadmill Walking (Young vs Older Adults) | [Dryad / Zenodo](https://zenodo.org/records/4997261) | 35 | 未披露 | 未披露 | 3.53 | not_reported_in_api | 4 (left VL, BF, GA, TA) | `open_direct` | `CC0` | `unknown` | `L0` | 否 |
| `uci_278_lowerlimb` | UCI EMG Dataset in Lower Limb (Healthy vs Knee Abnormality) | [UCI ML Repository](https://archive.ics.uci.edu/dataset/278/emg+dataset+in+lower+limb) | 22 | 未披露 | 未披露 | 未披露 | 1000 | 4 (RF, BF, VM, ST) + 1 goniometer | `open_direct` | `not_reported` | `unknown` | `L3` | 否 |
### 3.8 跨模态脑-肌同步与可穿戴库（含 OpenNeuro 重叠标记）（3 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `figshare_way_eeg_gal` | WAY-EEG-GAL: Synchronized EEG + EMG + 3D Kinematics + Force (Grasp & Lift) | [Figshare](https://figshare.com/collections/_/988376) | 12 | 3936 | 未披露 | 10.34 | not_reported_in_collection_desc | 5 (arm/hand EMG) + 32 (scalp EEG) + kinematics + force/torque | `open_direct` | `CC0` | `unknown` | `L3` | 否 |
| `physionet_scientisst_move` | ScientISST MOVE: Wearable Multimodal (ECG+PPG+EDA+Bicep EMG+TEMP+ACC) | [PhysioNet](https://physionet.org/content/scientisst-move-biosignals/1.0.1/) | 17 | 51 | 10.48 | 0.45 | 500 (ScientISST EMG/ECG/PPG/EDA/ACC); E4 lower (4-64 Hz) | 1 (left bicep sEMG) + 2 ECG + 2 PPG + 2 EDA + TEMP + 2×3-axis ACC | `open_direct` | `CC-BY-4.0` | `raw_declared` | `L3` | 否 |
| `openneuro_ds005873_seizeit2` | SeizeIT2 (OpenNeuro ds005873): Wearable Focal Epilepsy bte-EEG+ECG+EMG+IMU | [OpenNeuro (OVERLAP w/ openneuro-eeg)](https://openneuro.org/datasets/ds005873) | 125 | 2804 | 11640.00 | 47.63 | 250 (README Sensor Dot); 256 (OpenNeuro EEG BIDS sidecar); 25 (IMU) | 1-pair left-deltoid EMG (exact per-file count not parsed) + ECG + bte-EEG + ACC/GYR | `open_direct` | `CC0` | `raw_declared` | `L3` | 是 |
### 3.9 子宫平滑肌电 EHG 与磁肌图 MMG（与骨骼肌 sEMG 严格分账）（6 套）

| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |
|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|
| `physionet_tpehgdb` | TPEHG DB: Term-Preterm ElectroHysteroGram Database (Uterine EMG) | [PhysioNet](https://physionet.org/content/tpehgdb/1.0.1/) | 300 | 300 | 150.00 | 0.25 | 20 | 3 bipolar EHG (S1-S3, each stored unfiltered + 3 bandpass copies = 12 cols) | `open_direct` | `ODC-By-1.0` | `mixed` | `L0` | 否 |
| `physionet_tpehgt` | TPEHGT DS: Term-Preterm EHG DataSet with Tocogram (Uterine EMG) | [PhysioNet](https://physionet.org/content/tpehgt/1.0.0/) | 23 | 31 | 15.50 | 0.04 | 20 (protocol matching TPEHG DB; verify .hea) | 4 (3 bipolar EHG + 1 TOCO) | `open_direct` | `ODC-By-1.0` | `mixed` | `L3` | 否 |
| `physionet_icehg_ds` | ICEHG DS: Induced & Cesarean Delivery EHG DataSet (Uterine EMG) | [PhysioNet](https://physionet.org/content/icehg-ds/1.0.1/) | 91 | 126 | 63.00 | 0.12 | 20 | 3 bipolar EHG | `open_direct` | `ODbL-1.0` | `mixed` | `L0` | 是 |
| `physionet_e2tpehg_db` | E2TPEHG DB: Enhanced & Enriched Term-Preterm EHG DataBase (Uterine EMG) | [PhysioNet](https://physionet.org/content/e2tpehg-db/1.0.0/) | 400 | 537 | 268.50 | 未披露 | 20 | 4-signal (3 bipolar EHG matching TPEHG protocol) | `open_registration` | `PhysioNet Restricted Health Data License 1.5.0` | `mixed` | `L0` | 是 |
| `physionet_ehgdb` | Icelandic 16-Electrode Electrohysterogram Database (EHGDB) | [PhysioNet](https://physionet.org/content/ehgdb/1.0.0/) | 45 | 122 | 未披露 | 3.70 | 200 | 16 (4×4 abdominal monopolar grid) | `open_direct` | `ODC-By-1.0` | `raw_declared` | `L0` | 是 |
| `physionet_mmgdb` | MMG Database (Uterine Magnetomyography, 151-ch SARA SQUID) | [PhysioNet](https://physionet.org/content/mmgdb/1.0.0/) | 25 | 26 | 未披露 | 0.22 | 32 (recorded at 250, downsampled to 32) | 147-148 (from 151-ch SARA array) | `open_direct` | `ODC-By-1.0` | `preprocessed_declared` | `L0` | 否 |


## 4. 关键科学发现与下游选型建议（对应研究规划）

1. **高密度 vs 稀疏腕带互补显著**：
   - 若研究**通用跨用户/跨会话腕带运动解码基础模型**，优先 Tier A 直下 Meta 三件套（`emg2pose` + `emg2qwerty` + `GNI`，928.33 GB，均 16 ch/腕 @ 2 kHz，非商用 `CC-BY-NC-*`），再辅以 `GRABMyo` + `GRABMyoFlow`（63 人 × 3 天，**CC-BY-4.0 商用友好**）与 `EMG-EPN-612`（612 人，5.48 GB，**CC-BY-4.0**）。
   - 若研究**神经驱动/运动单元分解与高空间分辨率预训练**，优先 `CEMHSEY`（330.47 GB，CC-BY-4.0）、`Hyser v2.0.0`（142.80 GB，256 ch，ODC-By）、`Malešević 65 手势`（140.74 GB，128 ch，CC0）、`HD-FW KIN`（113.90 GB，448 ch，需注册签 DUA）。
2. **与「代谢/心血管/临床共病」目标的真实衔接度**：
   - 骨骼肌公开 EMG 库几乎全是**健康受试者 + 运动/手势/假肢任务**；含临床疾病标签的少数库是：`Algiers`（肌病 98 / 神经病变 93）、`emgdb`（3 例教学）、`SCAI-SCI Gait`（240 脊髓损伤，ISNCSCI/SCIM III，需资质审核）、`Ninapro DB3/7/8/10`（截肢/幻肢 DASH）、`UCI 278`（11 例膝关节异常）、`SeizeIT2`（125 局灶癫痫）、`emg2speech`（ALS 无声语音）。**唯一明确含糖尿病/高血压字段的肌电库反而是子宫 EHG `tpehgdb`（`.hea` 头部）**——不要误将其当作骨骼肌糖尿病 EMG。
3. **非商用与禁衍生许可警示**：
   - Meta `emg2pose`/`emg2qwerty` 为 **`CC-BY-NC-SA-4.0`**，`GNI` 与 `putEMG` 为 **`CC-BY-NC-4.0`**（均禁商用）；`Ninapro DB4/DB5` Zenodo 镜像为 **`cc-by-nd-4.0`**（禁发布衍生数据集）。

## 5. 与 OpenNeuro EEG（488 套已验真 R2 快照）交叉去重表

> 来源：只读读取 `openneuro-eeg/完整调研证据.json`（488 套）。Phase 2 汇总时**严禁与 `openneuro-eeg` 重复计算**！

### 5.1 含独立 `emg/` 文件的 OpenNeuro 数据集（共 1 套）

- **[`ds005873`（SeizeIT2 v1.1.0）](https://openneuro.org/datasets/ds005873)**：125 例局灶癫痫患者，CC0，`main_eeg=2,850`、`emg=2,804`、`ecg=2,804`、`motion=2,551`（共 47.63 GB 负载 / 47.64 GB 快照），README 声明 **~11,640 h** 可穿戴数据。已收入本表第 3.8 节并显式标记 `OPENNEURO_OVERLAP`，**未计入独立非 OpenNeuro 骨骼肌汇总**。另发现采样率文档差异：`README` 声明 **250 Hz**，而 OpenNeuro EEG BIDS sidecar 记录为 **256 Hz**（须下载首文件复核）。

### 5.2 EEG 同文件内含 `EMG` 辅助通道的 OpenNeuro 数据集（共 36 套，均未计入本表主计数）

| dataset_id | tag | 名称 | 受试者 | EMG 记录数 | 同文件其他辅助通道 | 连续声明 (h) | 采样率 (Hz) |
|---|---|---|---:|---:|---|---:|---|
| [`ds001971`](https://openneuro.org/datasets/ds001971) | 1.1.1 | Audiocue walking study | 20 | 273 | EMG:273 | 39.85 | 512 |
| [`ds003458`](https://openneuro.org/datasets/ds003458) | 1.1.0 | EEG: Three armed bandit gambling task | 23 | 23 | ECG:23, EMG:23, EOG:23 | 10.45 | 500 |
| [`ds003574`](https://openneuro.org/datasets/ds003574) | 1.0.2 | Reward biases spontaneous neural reactivation during sleep | 18 | 18 | ECG:18, EMG:18, EOG:18 | 0.00 | 500 |
| [`ds003739`](https://openneuro.org/datasets/ds003739) | 1.0.3 | Perturbed beam-walking task | 30 | 120 | EMG:120, EOG:120 | 20.57 | 256 |
| [`ds004024`](https://openneuro.org/datasets/ds004024) | 1.0.1 | TMS-EEG-MRI-fMRI-DWI data on paired associative stimulation and c | 13 | 497 | ECG:497, EMG:497, EOG:497 | 54.50 | 20000.0 |
| [`ds004279`](https://openneuro.org/datasets/ds004279) | 1.1.2 | Large Spanish EEG | 56 | 60 | ECG:60, EMG:60, EOG:60 | 53.73 | 1000.0 |
| [`ds004388`](https://openneuro.org/datasets/ds004388) | 1.0.0 | Somatosensory evoked potentials in the human spinal cord to mixed | 40 | 399 | ECG:399, EMG:399 | 43.49 | 10000 |
| [`ds004447`](https://openneuro.org/datasets/ds004447) | 1.0.1 | The BMI-HDEEG dataset 3 | 22 | 3 | EMG:3 | 23.55 | 1000 |
| [`ds004475`](https://openneuro.org/datasets/ds004475) | 1.0.3 | Mobile EEG split-belt walking study | 30 | 30 | EMG:30 | 26.90 | 512 |
| [`ds004505`](https://openneuro.org/datasets/ds004505) | 1.0.4 | Real World Table Tennis | 25 | 25 | EMG:25 | 30.40 | 250 |
| [`ds004598`](https://openneuro.org/datasets/ds004598) | 1.0.0 | LFP during linear track in 6-month old TgF344-AD rats | 9 | 20 | EMG:20 | 0.00 | 10000 |
| [`ds004625`](https://openneuro.org/datasets/ds004625) | 1.0.2 | Mind in Motion Young Adults Walking Over Uneven Terrain | 32 | 543 | EMG:543 | 28.58 | 500 |
| [`ds004784`](https://openneuro.org/datasets/ds004784) | 1.0.4 | Phantom EEG Dataset with Motion, Muscle, and Eye Artifacts and Ex | 1 | 6 | EMG:6 | 0.54 | 512 |
| [`ds004840`](https://openneuro.org/datasets/ds004840) | 1.0.1 | Dataset of electrophysiological signals (EEG, ECG, EMG) during Mu | 9 | 45 | ECG:48, EMG:45 | 10.94 | 256, 512, 1024 |
| [`ds005113`](https://openneuro.org/datasets/ds005113) | 1.0.0 | EEG: Flankers with varying luminance | 21 | 21 | ECG:21, EMG:21, EOG:21 | 6.28 | 250 |
| [`ds005121`](https://openneuro.org/datasets/ds005121) | 1.0.2 | Siefert2024 | 34 | 39 | EMG:39, EOG:39 | 0.00 | 512 |
| [`ds005127`](https://openneuro.org/datasets/ds005127) | 2.0.3 | AMRI 16-N-0031 sleep1 | 16 | 234 | ECG:234, EMG:234 | 175.05 | 5000 |
| [`ds005178`](https://openneuro.org/datasets/ds005178) | 1.0.0 | Ear-EEG Sleep Monitoring 2023 (EESM23) | 10 | 20 | EMG:20, EOG:20 | 0.00 | 250 |
| [`ds005185`](https://openneuro.org/datasets/ds005185) | 1.0.2 | Ear-EEG Sleep Monitoring 2019 (EESM19) | 20 | 236 | EMG:236, EOG:356 | 0.00 | 500 |
| [`ds005207`](https://openneuro.org/datasets/ds005207) | 1.0.0 | Surrey cEEGrid sleep data set | 20 | 20 | ECG:20, EMG:20, EOG:12 | 0.00 | 128, 250 |
| [`ds005672`](https://openneuro.org/datasets/ds005672) | 1.0.0 | PerceiveImagine | 3 | 2 | EMG:2 | 4.59 | 1000 |
| [`ds005697`](https://openneuro.org/datasets/ds005697) | 1.0.2 | PerceiveImagine | 51 | 6 | EMG:6 | 77.69 | 1000 |
| [`ds005811`](https://openneuro.org/datasets/ds005811) | 1.0.9 | NOD-EEG | 19 | 8 | EMG:8, EOG:448 | 0.00 | 500.0, 1000.0 |
| [`ds006095`](https://openneuro.org/datasets/ds006095) | 1.0.0 | Mind in Motion Older Adults Walking Over Uneven Terrain | 71 | 1182 | EMG:1182 | 61.10 | 500 |
| [`ds006269`](https://openneuro.org/datasets/ds006269) | 1.0.0 | Tethered EEG Recordings in Syngap1 rats | 24 | 40 | EMG:40 | 240.00 | 1000 |
| [`ds006366`](https://openneuro.org/datasets/ds006366) | 1.0.1 | Mouse Sleep Staging Validation dataset (MSSV) | 92 | 148 | EMG:148 | 0.00 | 128 |
| [`ds006576`](https://openneuro.org/datasets/ds006576) | 1.0.5 | The role of REM sleep in neural differentiation of memories in th | 67 | 67 | ECG:67, EMG:67, EOG:67 | 0.00 | 512 |
| [`ds006866`](https://openneuro.org/datasets/ds006866) | 1.0.0 | Discrepancy between self-report and neurophysiological markers of | 148 | 2 | EMG:2 | 123.35 | 1000 |
| [`ds007181`](https://openneuro.org/datasets/ds007181) | 1.0.1 | Structural MRI, Resting-state fMRI, and PSG/EEG Dataset of Zoster | 59 | 59 | EMG:59, EOG:59 | 0.00 | 1024 |
| [`ds007222`](https://openneuro.org/datasets/ds007222) | 1.0.0 | Visual Occlusions with Treadmill Walking Speeds EEG | 15 | 75 | EMG:75 | 3.77 | 500 |
| [`ds007347`](https://openneuro.org/datasets/ds007347) | 1.0.0 | Sterotactic Focused Ultrasound Mesencephalotomy for the Treatment | 5 | 6 | ECG:4, EMG:6 | 4.47 | 256, 512 |
| [`ds007591`](https://openneuro.org/datasets/ds007591) | 1.0.3 | Delineating neural contributions to EEG-based speech decoding | 9 | 55 | EMG:55, EOG:55 | 11.91 | 256 |
| [`ds008836`](https://openneuro.org/datasets/ds008836) | 1.0.3 | Heartbeat-evoked responses and self-reported meditative depth in  | 39 | 78 | ECG:78, EMG:78, GSR:78, PPG:78, RESP:78 | 137.95 | 500 |
| [`ds008837`](https://openneuro.org/datasets/ds008837) | 1.1.3 | Neural and physiological dynamics before and after unpredictable  | 18 | 19 | EMG:19, EOG:19 | 8.39 | 250 |
| [`ds009189`](https://openneuro.org/datasets/ds009189) | 1.0.0 | EEG: Pavlovian Go/NoGo Reinforcement Learning | 34 | 34 | ECG:34, EMG:34, EOG:34 | 19.68 | 250 |
| [`ds009215`](https://openneuro.org/datasets/ds009215) | 1.0.0 | Visual Occlusions with Overground Walking Speeds EEG | 19 | 95 | EMG:95 | 4.83 | 500 |

> 注：以上 36 套中含 **27 套 `continuous`** 与 **1 套小鼠睡眠数据集 `ds006366`（MSSV）**；多套为 PSG/TMS-EEG/步态 EEG 顺带采集的颊/颏/腿部 EMG 辅助通道（例如 `ds004024`/`ds004279`/`ds008836` 同时含 ECG+EMG，`ds006095` 为老人不平地面行走高密度 EEG+颈部 EMG，**全部由 `openneuro-eeg` 牵头计量，本线只作交叉引用**）。

## 6. 已排除的 PhysioNet 假阳性、失效/404 门户与衍生包裹清单

- **PhysioNet 目录全量扫描（`478` 个数据集 slug）后排除的非 EMG / 假阳性命中**：
  - `umwdb`：步态步幅间隔时间序列（非 EMG 波形）；
  - `noneeg`：EDA / 温度 / 加速度 / 心率 / SpO2（非 EMG）；
  - `ob1db`：胎儿头皮 ECG 单例样例（非 EMG）；
  - `phdsm`：小鼠离体骨骼肌介电常数 CSV（97.4 KB，非人类 EMG 波形）；
  - `wearable-exercise-frailty`：Polar H10 单导 ECG + 三轴 ACC（无 EMG）。
- **PSG 睡眠多导数据库（含颏/腿 EMG，交叉归口 `multimodal-psg-eog`，本线不重复入表）**：`sleep-edf`、`sleep-edfx`、`capslpdb`、`hmc-sleep-staging`、`ucddb`、`dreamt`、`nch-sleep`、`cps-dataset-sleep`、`psg-ipa`。
- **衍生/非 EMG 与包裹框架（严禁计作独立 EMG）**：
  - **`Ninapro DB9`**（`https://ninapro.hevs.ch/instructions/DB9.html` / Zenodo `10.5281/zenodo.3480074`, 6.81 GB, CC-BY-4.0）：经实盘核实为**仅含标定后 CyberGlove II 运动学数据**（复用 DB1/DB2/DB5 的 77 名健康受试者），不含新 sEMG。
  - **`EMGBench`**（`https://emgbench.github.io/`，NeurIPS 2024）：封装 9 个既有数据集的 OOD 评测框架；仅将其**新引入的 `FlexWear-HD`** 独立计入第 3.2 节。
- **2026-12-22 实测失效 / 404 / TLS 异常门户（如实披露，未凭记忆补数）**：
  - `http://zju-capg.org/myo/data/`（CapgMyo 官网，DB-b/DB-c 入口）→ **HTTP 404**（仅保留 Figshare 实测在线的 DB-a）。
  - `https://www.uni-bremen.de/en/csl/research/gesture-recognition` 与德文/biosignals 替代路径（**CSL-HDEMG** 192-ch 入口）→ **HTTP 404**（仅待核验新地址）。
  - `https://www.emglab.net/emglab/Signals/N2001.php`（**EMGLAB N2001** 针电极库）→ **HTTP 404**（`signals.php` 为空壳页）。
  - `https://meganepro.github.io/` → **HTTP 404**（实际数据已通过 Harvard Dataverse 4 个 DOI 全量核验）。
  - `https://www.biolab.put.poznan.pl/putemg-dataset/`（putEMG 官网）→ **TLS 证书主机名不匹配**（`http` 返回 404；GitHub `putemg-downloader` 仍活跃，故保留条目并标 `paper_only_needs_portal_check`）。

## 7. 未核实缺口清单（供 Phase 2 人工/深读补充）

- `CEMHSEY`：Zenodo API 未写出采样率、通道数（论文标题指向连续多天 HD-sEMG，`10.1038/s41597-025-05733-y`），且需核实 GRASP(13) 与 GESTURE(6) 是否存在跨子集受试者重叠。
- `Ninapro DB1–DB3 / DB6–DB8`：官网 HTML 未显示 `.zip` 字节大小与开放许可文本；DB1/DB2 HTML 未列出采样率；DB7/DB8 的 2 名右臂截肢者人口学高度重合，须核查是否同人。
- `Meta GNI`：`handwriting` 任务 `handwriting_corpus.csv` 全部为 `start=0, end=inf`，须读取 HDF5 或 Nature 论文补充表才能补齐精确小时数；三任务 300 槽位间是否有重复受试者未知。
- `EMG-UKA` / `FORS-EMG` / `putEMG` / `emg2speech`：需人工注册/登录 Box/Kaggle 或排查 TLS 后核实精确总字节数与采样率。
