# MultiBioSignal 公开生理信号数据集全量调研总报告

> **状态：全 7 模态轨道 + `prior-fm-benchmarks`（36 模型）+ `compute-sizing` 均已通过独立红队终审，本报告为去重统一总表终稿。**
> **生成时间**：2026-12-21T19:36:26+00:00（UTC）。**诚实边界**：本阶段未下载波形原文件，未实测跨设备时钟漂移或样本偏移（`L4_waveform_verified_sync = 0`）；所有小时/受试者/容量均为各权威官网/API 披露的**下界**（缺失不补零）。

## 0. 开篇硬结论（面向研究规划的 5 句核心结论）

1. **真实独立规模**：7 条调研轨道共盘点 **937 行**，经显式父子集/退役/合成/跨轨 URL 确定性去重后，沉淀出 **`canonical_primary` = 819 套独立公开母库**（零未解 URL 碰撞；另有 74 条跨轨重复、37 条子集/衍生、2 条已下架、5 条合成隔离）。
2. **时间与体量双口径**：含 MIMIC-III 官网圆整声明（“over three million hours”）时，已披露总时长达 **3,725,162.67 h**、存储 **47,467.08 GB/GiB**、受试者简单去重累加 **3,348,449**（非跨院病人唯一ID去重）；**剔除 MIMIC-III 3M h 圆整声明后**，其余精确/分记录口径时长仍达 **725,162.67 h**（401 套有值）、存储 **40,767.08 GB/GiB**。
3. **脑-心同步与缺模态底座**：`canonical_primary` 中达 **`L3_shared_container_or_hardware_clock`（同容器/同硬件时钟元数据证据）共 244 套**，其中模态标签明确同含 **EEG/PSG + ECG/PPG/BVP** 的脑-心同步候选 **75 套**（核心推荐：`CinC 2018`、`NSRR SHHS/MESA/MrOS/NCHSDB/RASP`、`VitalDB`、`DREAMT`、`CAP`、`HMC`、`OpenNeuro ds004024/ds004279`、`Neuro-Stress-Resilience HCI`；另 `ds006374` 通过独立 `eeg/` `physio` 含 `cardiac`）。
4. **商用合规缺口极大**：按数量计，剔除 `NC`/非商用/学术限定/许可冲突及未标注许可后剩 **749/819 套**（含 MIMIC-III ODbL 共享协议）；但**按精确时长计（剔除 MIMIC-III 3M h 后），可商用小时骤降至 85,470.85 h（仅占 725,162.67 h 的 11.8%！）**——核心因 `ICENTIA11K`（`631k h`）、`emg2pose`/`emg2qwerty`（`716 h`）、`LT-AF wrist PPG`（`6.26k h`）与 `NCHSDB` 均属非商用！
5. **临床报告与算力现实**：`canonical_primary` 中标 `has_diagnostic_text=True` 共 **11 套**（**10 套**随库直带报告如 `HEEDB v5.0`、`MC-MED`、`NCHSDB` + `ecg:mimic-iv-ecg` 关联临床库）；另 **2 套**波形库（`ecg:mimic4wdb`、`ecg:mghdb`，及衍生子集 `mimic3wdb-matched`）亦可在获批后跨库关联外部受控临床库取报告（合计 10+3=13）。按 `channel_independent_patch` 参数化估算，公开数据已足够支撑 **50M–1B 级**跨模态联合预训练，冲击 3B–7B Chinchilla 最优 Token 则仍须依赖 `MIMIC-III` 等连续床旁超长流。

## 1. 全量 7 轨去重与权限分档规模总表

- **去重规则执行**：显式规则 **54 条** + 同 URL 自动跨轨去重 **60 条**（豁免 3 个共享目录门户 URL），未解 `canonical_primary` URL 碰撞 = **0**。
- **OpenNeuro 内部重复（保留全部 488 个快照，未删行）**：41 套参与跨集对象重复（1256 共享负载 / 681 完整单元 / 41 对，含 `MD5E-`）；另 32 套集内有 104 组重复对象。

### 1.1 按原始调研轨道对照

| 轨道 | 原始行数 | 去重后 `canonical_primary` | 多模态 | 含诊断文本 | 已报受试者 | 已报记录 | 已报小时（含下界） | 已报容量 (GB/GiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `openneuro-eeg` | 488 | 487 | 156 | 0 | 27,169 | 102,130 | 22,932.63 | 30,067.79 |
| `eeg-other` | 75 | 47 | 23 | 1 | 137,773 | 387,918 | 1,591.60 | 794.07 |
| `ecg` | 116 | 88 | 25 | 8 | 3,027,790 | 14,539,520 | 667,171.59 | 1,643.38 |
| `ppg` | 55 | 27 | 26 | 1 | 111,046 | 220,252 | 3,027,153.62 | 7,333.61 |
| `emg` | 52 | 47 | 29 | 0 | 3,020 | 228,651 | 1,096.82 | 2,056.49 |
| `multimodal-psg-eog` | 111 | 94 | 89 | 1 | 35,066 | 40,485 | 2,281.36 | 947.86 |
| `other-biosignals` | 40 | 29 | 16 | 0 | 6,585 | 13,164 | 2,935.05 | 4,623.88 |
| **合计** | **937** | **819** | **364** | **11** | **3,348,449** | **15,532,120** | **3,725,162.67** | **47,467.08** |

### 1.2 按主模态统计（`canonical_primary`）

| 主模态 | 套数 | 多模态 | 已报受试者 (有值套) | 已报小时 (有值套) | 已报容量 GB/GiB (有值套) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ECG` | 88 | 25 | 3,027,790 (60) | 667,171.59 (43) | 1,643.38 (78) |
| `EEG` | 534 | 179 | 164,942 (528) | 24,524.23 (320) | 30,861.86 (499) |
| `EMG` | 47 | 29 | 3,020 (43) | 1,096.82 (8) | 2,056.49 (31) |
| `EOG` | 13 | 10 | 74 (5) | 0.00 (0) | 224.07 (12) |
| `MEG` | 6 | 5 | 1,843 (6) | 150.00 (1) | 2,455.34 (4) |
| `Multimodal_Autonomic` | 33 | 33 | 2,054 (27) | 2,281.36 (5) | 325.33 (25) |
| `PCG` | 5 | 2 | 3,034 (4) | 44.48 (3) | 2.79 (4) |
| `PPG` | 27 | 26 | 111,046 (24) | 3,027,153.62 (17) | 7,333.61 (23) |
| `PSG_Multimodal` | 48 | 46 | 32,938 (42) | 0.00 (0) | 398.46 (11) |
| `RESP_EDA_Other` | 6 | 5 | 218 (6) | 82.00 (3) | 32.20 (3) |
| `fNIRS` | 5 | 4 | 555 (5) | 2.57 (1) | 384.10 (4) |
| `iEEG` | 7 | 0 | 935 (7) | 2,656.00 (1) | 1,749.45 (6) |

### 1.3 按访问权限分档（三口径并列：全量 / 剔 MIMIC-III 3M h 圆整 / 严格可商用无 NC 无冲突）

| 权限档位 | 全量套数 | 全量已报小时 | 全量已报容量 (GB/GiB) | 剔 MIMIC-III 3M h 小时 | 严格可商用套数 | 可商用已报小时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 729 | 3,691,631.47 | 45,811.39 | 691,631.47 | 676 | 3,052,113.63 |
| `open_registration` | 25 | 731.06 | 1,113.94 | 731.06 | 18 | 731.06 |
| `credentialed_dua` | 44 | 32,322.05 | 4.52 | 32,322.05 | 39 | 32,322.05 |
| `restricted_application` | 21 | 478.09 | 537.22 | 478.09 | 16 | 304.11 |

> **口径备注**：各上游门户混用十进制 GB 与二进制 GiB，保守汇总为 GB/GiB 下界；受试者总和按数据集级规则去重，**并非跨院病人唯一 ID 链接去重**；大量公开库未报告总时长，故总时长为下界，而 MIMIC-III（`3,000,000 h`）为官网圆整声明（“over three million hours”）。
> **许可过滤透明度**：`canonical_primary` 中命中 NC/非商用/冲突关键词共 **33** 套，未披露许可 (`not_reported`) 共 **37** 套（严格可商用口径暂剔除两者；另 `ODbL 1.0` 属共享相同方式协议，商用分发前须经法务逐库核查）。
> **开放替代与保守口径提示**：① `ecg:code-full`（167.21 GB）受限，故其开放子集 `ecg:code-15`（345,779 条 / 43.12 GB）与 `ecg:code-test`（827 条 / 0.20 GB）在全量总账中标 `subset_or_derived` 防双计，**但 Phase 1 开放下载可替代拉取 `code-15` + `code-test`**；② `vtac` 主行采用全量 `ppg:physionet_vtac`（`1,713.1 h`），`ecg:vtac`（`503.7 h` 事件子集）归为重复；③ `openneuro-eeg:ds005873`（SeizeIT2）主行 `total_hours_declared=null`（保守不猜），其 `emg` 轨道 README 另载声明 `11,640 h` 供参考。

## 2. 脑-心同步与真多模态 `L3` 候选专题（`L4_waveform_verified_sync = 0`）

- 同步证据分布（`canonical_primary`）：`{'L0_single_modality': 455, 'L1_same_dataset_unlinked': 10, 'L2_same_subject_or_session_name': 110, 'L3_shared_container_or_hardware_clock': 244}`。
- 全部 `L3_shared_container_or_hardware_clock` 独立主库 **244 套**；其中**同时包含脑电/PSG（EEG/iEEG/PSG_Multimodal）与心血管（ECG/PPG/BVP）**的脑-心恢复时差核心候选共 **75 套**（精选前 25 套按记录/体量排序）：

| 全局 ID | 主模态 | 涵盖模态 | 权限档 | 受试者 | 记录 | 已报小时 | 容量 (GB/GiB) |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| `openneuro-eeg:ds004024` | `EEG` | `ECG, EEG, EMG, EOG, MRI` | `open_direct` | 13 | 497 | 54.5004 | 1083.0356 |
| `openneuro-eeg:ds005127` | `EEG` | `BIOPAC, ECG, EEG, EMG, MRI, VIDEO` | `open_direct` | 16 | 234 | 175.0469 | 418.3678 |
| `multimodal-psg-eog:physionet:challenge-2018` | `PSG_Multimodal` | `EEG, EOG, EMG, ECG, Airflow, Resp_Effort` | `open_direct` | 1985 | 1985 | — | 266.6 |
| `openneuro-eeg:ds008302` | `EEG` | `ECG, EEG, PHYSIO_UNLINKED` | `open_direct` | 124 | 370 | 223.2642 | 209.3144 |
| `openneuro-eeg:ds006040` | `EEG` | `ECG, EEG, MRI` | `open_direct` | 28 | 392 | — | 182.8968 |
| `openneuro-eeg:ds008834` | `EEG` | `ECG, EEG, EOG` | `open_direct` | 25 | 75 | 135.5056 | 124.8822 |
| `openneuro-eeg:ds005692` | `EEG` | `ECG, EEG` | `open_direct` | 30 | 59 | 112.2062 | 99.6377 |
| `openneuro-eeg:ds008836` | `EEG` | `ECG, EEG, EMG, GSR, PPG, RESP` | `open_direct` | 39 | 78 | 137.9533 | 72.65 |
| `openneuro-eeg:ds003768` | `EEG` | `ECG, EEG, EOG, MRI` | `open_direct` | 33 | 255 | 58.25 | 70.1251 |
| `openneuro-eeg:ds006576` | `EEG` | `ECG, EEG, EMG, EOG, MRI` | `open_direct` | 67 | 67 | — | 59.606 |
| `openneuro-eeg:ds004572` | `EEG` | `ECG, EEG, EOG` | `open_direct` | 52 | 516 | 53.2471 | 46.7736 |
| `openneuro-eeg:ds006848` | `EEG` | `ECG, EEG` | `open_direct` | 30 | 52 | 47.4096 | 44.3773 |
| `multimodal-psg-eog:physionet:capslpdb` | `PSG_Multimodal` | `EEG, EOG, EMG, ECG, Airflow, Resp_Effort` | `open_direct` | 108 | 108 | — | 40.1 |
| `multimodal-psg-eog:zenodo:15900394:dod-o` | `PSG_Multimodal` | `EEG, EOG, EMG, ECG` | `open_direct` | 55 | 55 | — | 36.1845 |
| `openneuro-eeg:ds005207` | `EEG` | `ECG, EEG, EMG, EOG` | `open_direct` | 20 | 39 | — | 30.6268 |
| `openneuro-eeg:ds004279` | `EEG` | `ECG, EEG, EMG, EOG` | `open_direct` | 56 | 60 | 53.7287 | 27.0803 |
| `openneuro-eeg:ds003690` | `EEG` | `ECG, EEG, EOG, PUPIL` | `open_direct` | 75 | 375 | 47.657 | 23.0396 |
| `multimodal-psg-eog:zenodo:15900394:dod-h` | `PSG_Multimodal` | `EEG, EOG, EMG, ECG` | `open_direct` | 25 | 25 | — | 21.872 |
| `eeg-other:physionet_siena_scalp_eeg` | `EEG` | `EEG, ECG` | `open_direct` | 14 | 41 | 128.0 | 20.3 |
| `openneuro-eeg:ds005307` | `EEG` | `ECG, EEG, EOG` | `open_direct` | 7 | 73 | 1.5768 | 19.4109 |
| `multimodal-psg-eog:physionet:hmc-sleep-staging` | `PSG_Multimodal` | `EEG, EOG, EMG, ECG` | `open_direct` | 151 | 151 | — | 15.7 |
| `openneuro-eeg:ds003645` | `EEG` | `ECG, EEG, EOG, MEG, MRI` | `open_direct` | 18 | 108 | 14.8442 | 13.2344 |
| `openneuro-eeg:ds005982` | `EEG` | `ECG, EEG, MRI` | `open_direct` | 3 | 5 | 2.1884 | 10.0895 |
| `openneuro-eeg:ds006033` | `EEG` | `ECG, EEG, MRI` | `open_direct` | 3 | 5 | 2.1884 | 10.0895 |
| `openneuro-eeg:ds007895` | `EEG` | `ECG, EEG` | `open_direct` | 22 | 44 | 17.992 | 7.7726 |

> **关键提醒**：`L3` 仅代表元数据声明同一容器（如 EDF+/WFDB）或同设备相对时间锚点，**绝不等于已实测波形零漂移对齐**！`ds005540` 的 `StartTime` 实为 Unix Epoch 秒数已降为 `L2`；`WESAD`（胸带+腕表）与 `In-Gauge and En-Gage`（腕表+气象站）均为跨设备 `L2`。正式研究核心同步方向“脑-心事件恢复时差”前，须抽取首尾样本做 `L4` 硬件触发/R-peak 互相关校验。

## 3. 诊断文本与临床共病（CVD / 糖尿病 / 癫痫 / 睡眠）下游地图

- **A 类：随库/同仓库直接提供报告或自由文本（`bundled_or_same_repo_table`）— 10 套**：
  - `eeg-other:bdsp_heedb`（`EEG`, `credentialed_dua`, 受试者=125602, 记录=329093）：Harvard Electroencephalography Database (HEEDB)
  - `ecg:heedb-bdsp`（`ECG`, `credentialed_dua`, 受试者=2167795, 记录=11607261）：Harvard-Emory ECG Database (HEEDB)
  - `ecg:ptb-xl`（`ECG`, `open_direct`, 受试者=18869, 记录=21799）：PTB-XL, a large publicly available electrocardiography dataset
  - `ecg:ptbdb`（`ECG`, `open_direct`, 受试者=294, 记录=549）：PTB Diagnostic ECG Database
  - `ecg:norwegian-athlete-ecg`（`ECG`, `open_direct`, 受试者=28, 记录=28）：Norwegian Endurance Athlete ECG Database
  - `ecg:smartwatch-and-12-lead-ecg`（`ECG`, `open_direct`, 受试者=32, 记录=711）：Simultaneous smartwatch and 12-lead electrocardiograms from healthy adults at rest before and after exercise
  - `ecg:argo`（`ECG`, `open_direct`, 受试者=9, 记录=1962）：Annotated dataset of post-ischemic ventricular tachycardia electrograms (ARGO)
  - `ecg:ukb-ecg-20205`（`ECG`, `restricted_application`, 受试者=95069, 记录=109480）：UK Biobank 12-Lead ECG at Rest (Data-Field 20205)
  - `ppg:physionet_mc_med`（`PPG`, `credentialed_dua`, 受试者=70545, 记录=83623）：MC-MED (Multimodal Clinical Monitoring in the Emergency Department)
  - `multimodal-psg-eog:nsrr:nchsdb`（`PSG_Multimodal`, `credentialed_dua`, 受试者=3673, 记录=3984）：NCH Sleep DataBank (Nationwide Children's Hospital)
- **B 类：波形库本体不含文本，须跨库关联独立受控临床库（`linked_external_clinical_db`）— 3 套**：
  - `ecg:mimic-iv-ecg`（`ECG`, `open_direct`, 受试者=160000, 记录=800000）：MIMIC-IV-ECG: Diagnostic Electrocardiogram Matched Subset
  - `ecg:mimic4wdb`（`ECG`, `open_direct`, 受试者=198, 记录=200）：MIMIC-IV Waveform Database
  - `ecg:mghdb`（`ECG`, `open_direct`, 受试者=250, 记录=250）：MGH/MF Waveform Database
- **糖尿病 / 血糖 / 代谢与 CVD 共病重点数据集**：
  - **糖尿病/血糖直接信号关联**：`ppg:physionet_big_ideas_glycemic`（`open_direct`，穿戴 PPG/BVP + CGM）、`ecg:but-cgm`（`open_direct`，60.5 GB 血糖+ECG）、`ecg:mimic-iv-ext-ecg-glucose`（`credentialed_dua` 衍生，437,671 对 ECG–血糖）、`ppg:zenodo_aurora_bp`（`restricted_application`，1,221 人含 118 糖尿病 + 434 高血压 + 39,230 次血压）、`ppg:figshare_ppg_bp`（219 人含高血压/糖尿病标签）。
  - **心脑血管/死亡率/纵向队列**：`multimodal-psg-eog:nsrr:shhs` / `mesa` / `mros` / `cfs` / `nchsdb` / `rasp`、`ecg:heedb-bdsp`（v5.0 11.6M ECG + 12SL/复核报告 + ICD + 死亡率）、`ppg:physionet_mc_med`（70,545 患者 / 83,623 波形急诊就诊 + `rads.csv` 报告）、`ppg:vitaldb`（6,388 手术例，含临床化验+BIS/EEG+ECG+PPG+ABP）、`eeg-other:bdsp_icare`（1,020 心脏骤停昏迷患者 EEG）。
  - **停发提醒**：TUH `TUEG v2.0.2` 官方 2026 已明示不再随库分发报告（`We no longer distribute reports with our corpora`），切勿沿用旧论文假设。

## 4. 对标 36 个已发表生理信号基础模型数据规模（`prior-fm-benchmarks`）

- 样本总量：**36 个**模型；模态分布 `{'ECG': 6, 'EEG': 15, 'EMG': 3, 'PPG_Wearable': 6, 'PSG_Multimodal': 6}`；数据可及性 `{'mixed_public_private': 8, 'private_or_proprietary': 8, 'public_only': 19, 'restricted_clinical_cohort': 1}`。
- **公开 vs 私有鸿沟**：
  - 纯公开语料代表上限：`LaBraM at Scale`（**79,910 h**）、`REVE`（61,415 h）、`PaPaGei`（57,641 h）、`NeuroLM`（25,000 h）、`LUNA`（21,900 h）、`FEMBA`（21,000 h）；EMG 代表 `emg2pose`（370 h）、`emg2qwerty`（346 h）。
  - 混合/私有语料代表上限：`SleepFM-2`（**2.0M h**，BioSerenity 私有为主）、`UniPhy+`（2.6M h 私有）、`LSM/LSM-2`（40M h 私有）、`SensorLM`（59.7M h 私有）、`Apple WBM`（2.5B h 小时级汇总私有）。
- **本总表对标定位**：我们已盘清的独立公开语料中，**仅 `open_direct` 精确/非圆整口径（剔 MIMIC-III 3M h）即达 691,631 h**（已是 `LaBraM at Scale` 的 **8.7×**；计入 `Tier C` 全权限非圆整口径达 **725,163 h**，**计入 MIMIC-III 3M h 后达 3.73M h**，在公开可获取量级上首次与 `SleepFM-2` / `UniPhy+` 同量级！）。但**真正的跨模态联合公开预训练**（同时跨脑电+心电+脉搏+肌电+临床文本）在现有 36 个模型中仍属明显空白。

| 模型 | 模态家族 | 数据属性 | 声明时长 (h) | 参数量 | 卡型 / GPU-hours | 许可/开源 |
| --- | --- | --- | ---: | --- | --- | --- |
| `Apple Wearable Behavior Model (WBM)` (ICML 2025 (arXiv Jun 2025)) | `PPG_Wearable` | `private_or_proprietary` | 2,500,000,000.0 | not_reported in cached snippet | NVIDIA A100 / 128.0 | proprietary |
| `Google SensorLM` (arXiv Jun 2025) | `PPG_Wearable` | `private_or_proprietary` | 59,700,000.0 | 3M / 114M / 404M / 1.27B (S/B/L/XL… | Google TPU v6 / 174.0 | proprietary |
| `Google LSM (Large Sensor Model)` (arXiv Oct 2024 (ICLR)) | `PPG_Wearable` | `private_or_proprietary` | 40,000,000.0 | LSM-Base 110M (scaling up to… | Google TPU v5e / — | proprietary |
| `Google LSM-2` (arXiv Jun 2025) | `PPG_Wearable` | `private_or_proprietary` | 40,000,000.0 | 25M (12 enc / 4 dec layers, d=384) | Google TPU v5e / — | proprietary |
| `UNIPHY+ (physioFM pilot)` (arXiv Sep 2025) | `PSG_Multimodal` | `private_or_proprietary` | 2,600,000.0 | 19M to 1B | not_reported / — | not_reported |
| `SleepFM-2` (arXiv Sep 2026 / v2 Oct 2026) | `PSG_Multimodal` | `mixed_public_private` | 2,000,000.0 | 2.57M encoder (+0.96M discarded… | NVIDIA H100 / 48.0 | CC-BY-4.0 (arXiv) |
| `SleepFM (Nature Medicine)` (Nature Medicine Jan 2026) | `PSG_Multimodal` | `mixed_public_private` | 585,000.0 | 4.44M (finetune head 0.91M) | NVIDIA A100 / — | CC-BY-NC-4.0 (GitHub);… |
| `SleepFM (v1)` (ICML 2024 (arXiv May 2024)) | `PSG_Multimodal` | `private_or_proprietary` | 100,000.0 | not_reported in cached snippet… | NVIDIA Tesla V100S 32GB / — | CC-BY-NC-4.0 (GitHub… |
| `LaBraM at Scale (Quark/Atom/Molecule)` (arXiv Nov 2026) | `EEG` | `public_only` | 79,910.0 | 5.82M / 46.26M / 369.24M / 1.968B… | AMD MI300X (Quark-G;… / — | CC-BY-4.0 (arXiv) |
| `REVE` (arXiv Oct 2025 (NeurIPS)) | `EEG` | `public_only` | 61,415.0 | not_reported in cached HTML text… | NVIDIA A100 / 260.0 | CC-BY-NC-ND-4.0 (arXiv);… |
| `PaPaGei` (ICLR 2025 (arXiv Oct 2024)) | `PPG_Wearable` | `public_only` | 57,641.0 | 5M (P) / 5.7M (S); ablation 35M &… | NVIDIA V100 / — | BSD-3-Clause (GitHub);… |
| `Pulse-PPG` (IMWUT 2025 (arXiv Feb 2025)) | `PPG_Wearable` | `private_or_proprietary` | 55,000.0 | 28.5M (1D ResNet-26) | NVIDIA L40S / 120.0 | not_reported for… |
| `BrainWave (arXiv:2402.10251 v8; Brant-2 lineage)` (arXiv Feb 2024 / v8 Sep 2026) | `EEG` | `mixed_public_private` | 40,000.0 | not_reported in cached HTML snippet | NVIDIA A100 / 400.0 | not_reported |
| `NeuroLM` (ICLR 2025 (arXiv Aug 2024)) | `EEG` | `public_only` | 25,000.0 | 254M / 500M / 1,696M (B/L/XL incl.… | NVIDIA A100-80G / — | MIT (GitHub) |
| `LUNA` (NeurIPS 2025 (arXiv Oct 2025)) | `EEG` | `public_only` | 21,900.0 | 7M / 43M / 311M (Base/Large/Huge) | NVIDIA A100 / — | Apache-2.0 (GitHub) |

## 5. 可复现算力与存储估算矩阵（调用 `compute-sizing/compute_estimator.py`）

> 使用 NVIDIA 官方无稀疏稠密 BF16 FP32-accumulate 峰值（`H100=989.0`, `A100=312.0`, `RTX_5090=209.5`, `RTX_4090=165.2 TFLOPS`）、MFU `0.25–0.45`、全量激活检查点重计算（`+2ND`）与自注意力二次项（`+12LdsD`）；各模态通道与采样率为显式参数化默认值（见 `full_compute_sizing_results.json`）。

### 5.1 三种总口径存储预算与 `1x` Token 量对比（`channel_independent_patch`）

| 场景 | 权限分档 | 计入小时 | 原始下载 (TB) | 重采样 `float16` (TB) | 预处理峰值 (TB) | `1x` Tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 剔 MIMIC-III 3M h | `Tier_A_open_direct` | 691,631.5 | 39.11 | 15.61 | 70.34 | 31.15B |
| 剔 MIMIC-III 3M h | `Tier_B_plus_registration` | 692,362.5 | 40.23 | 15.79 | 71.81 | 31.32B |
| 剔 MIMIC-III 3M h | `Tier_C_plus_credentialed_dua` | 724,684.6 | 40.23 | 16.49 | 73.21 | 32.71B |
| 全量(含 MIMIC-III 3M h) | `Tier_A_open_direct` | 3,691,631.5 | 45.81 | 21.01 | 87.84 | 52.75B |
| 全量(含 MIMIC-III 3M h) | `Tier_B_plus_registration` | 3,692,362.5 | 46.93 | 21.19 | 89.31 | 52.92B |
| 全量(含 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 3,724,684.6 | 46.93 | 21.89 | 90.71 | 54.31B |
| 严格可商用(无 NC/冲突) | `Tier_A_open_direct` | 3,052,113.6 | 42.97 | 7.23 | 57.43 | 25.27B |
| 严格可商用(无 NC/冲突) | `Tier_B_plus_registration` | 3,052,844.7 | 44.08 | 7.41 | 58.90 | 25.44B |
| 严格可商用(无 NC/冲突) | `Tier_C_plus_credentialed_dua` | 3,085,166.7 | 44.08 | 8.11 | 60.30 | 26.83B |

### 5.2 代表算力区间：`Tier_C_plus_credentialed_dua` 剔除 MIMIC-III 3M h 圆整声明（`channel_independent_patch`）

| 参数量 | `1x` FLOPs | `1x` H100 卡时 (MFU 0.25–0.45) | `1x` A100 卡时 | `Chinchilla 20N` 有效 Epoch | `20N` H100 卡时 (MFU 0.25–0.45) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `50M` | 1.56e+19 | 9.7–17.5 | 30.8–55.4 | 0.03× | 0.30–0.53 |
| `300M` | 8.84e+19 | 55.2–99.3 | 174.9–314.8 | 0.18× | 10.1–18.2 |
| `1B` | 2.81e+20 | 175.7–316.2 | 556.8–1,002.3 | 0.61× | 107.4–193.3 |
| `3B` | 8.18e+20 | 510.5–919.0 | 1,618.3–2,913.0 | 1.83× | 936.5–1,685.7 |
| `7B` | 1.88e+21 | 1,176.2–2,117.2 | 3,728.4–6,711.1 | 4.28× ⚠️ | 5,034.1–9,061.3 |

### 5.3 代表算力区间：`Tier_C_plus_credentialed_dua` 含 MIMIC-III 3M h 圆整声明（`channel_independent_patch`）

| 参数量 | `1x` Tokens | `1x` H100 卡时 (MFU 0.25–0.45) | `3x` H100 卡时 | `Chinchilla 20N` 有效 Epoch | `20N` H100 卡时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `50M` | 54.31B | 16.1–29.0 | 48.4–87.0 | 0.018× | 0.30–0.53 |
| `300M` | 54.31B | 91.6–164.9 | 274.8–494.6 | 0.110× | 10.1–18.2 |
| `1B` | 54.31B | 291.7–525.0 | 875.0–1,575.0 | 0.368× | 107.4–193.3 |
| `3B` | 54.31B | 847.7–1,525.8 | 2,543.0–4,577.4 | 1.105× | 936.5–1,685.7 |
| `7B` | 54.31B | 1,952.9–3,515.2 | 5,858.6–10,545.5 | 2.578× | 5,034.1–9,061.3 |

## 6. 许可冲突、非商用、重复与数据质量排雷表

1. **已下架/失效库（切勿规划下载）**：PhysioNet `i-care/2.1` 文件已移除（迁至 `bdsp_icare` v2.0，`1,020` 人）；`zenodo:18078043` 空壳；`sleepfm-v2-public` 404；`zju-capg`/`CSL-HDEMG` 404；`putEMG` TLS 异常；`OpenNeuro ds004100` HUP iEEG 等 20 个 `latestSnapshot` 404。
2. **重大许可冲突与非商用红线**：
   - `OpenNeuro` 12 套元数据写 `CC0` 但 README/LICENSE 冲突（`ds003620/3751` ODbL、`ds002720/2721/2722/2724/5620/6850` CC BY 4.0、`ds005385` DUA+36月宽限期、`ds005688` 学术非商用小鼠 ECoG、`ds005946` 专有非商用、`ds008878` 非授权发布）；HBN `Release NC` 为非商用（1–11 为 CC BY SA 4.0）。
   - **高体量非商用**：`ICENTIA11K`（`631k h`, CC BY-NC-SA 4.0）、Meta `emg2pose`/`emg2qwerty`（CC-BY-NC-SA-4.0）、`nsrr:nchsdb`/`disecad`/`luna-grins`、`zenodo_lt_af_wrist_ppg`（62.7 GB）、`movers`、`eeg-eye-gaze-*`、`PaPaGei` 论文部分。
   - `PhysioNet challenge-2018` 存 `ODC-By v1.0` vs `CCAL 3.0` 冲突。
3. **跨库重复防坑（均已在 `dedup_map.json` 隔离）**：`OpenNeuro ds004362 ↔ PhysioNet eegmmidb`、`OpenNeuro ds005505..5516 ↔ HBN-EEG`（注冻结快照漏了新发 R7 `ds005511`）、`TUEG` 6 子集、`CinC 2020/2021` ⊇ PTB-XL/Chapman/Ningbo/CPSC、`CODE-full` ⊇ `CODE-15/CODE-test`、`CASE`/`WAY-EEG-GAL`/`DEAP`/`MAHNOB-HCI` 同 DOI 跨轨合并、`MIMIC-III` ⊇ Matched/BIDMC/PulseDB/UCI、`NSRR NCHSDB ↔ PhysioNet nch-sleep`、Ljubljana EHG 4 库同源（`e2tpehg-db/tpehgdb/tpehgt/icehg-ds`）；纯 RR 衍生 `nsr2db`/`chf2db` 已隔离为 `subset_or_derived`。
4. **信号质量与合成陷阱**：`ds005540` `StartTime` 实为 Unix Epoch；`ds007216` 混 1 个 AppleDouble `._*.vhdr`（已剔）；`ds003458` EKG 标签可能实为肌电；`drivedb` 降采样 ~15.5 Hz；`OpenOx` `_ppg` 官方声明非同步；4 套 `phantom_synthetic` ECG + `pulsedb_ext_synthetic` 已隔离；`ds004784` 为导电体模。

## 7. 面向下一阶段的两周可执行落地路线图

- **第 1–3 天（权限申请 + 零成本快速启动）**：提交 **NSRR DUA**（SHHS/MESA/MrOS/NCHSDB/RASP，免费但需人工审）与 **PhysioNet/BDSP CITI Credentialed 申请**（`HEEDB v5.0`, `MC-MED`, `TUEG`, `bdsp_icare`, `MIMIC-IV`）；同步在本地/校内存储拉取 **Tier A 黄金种子集**（`CinC 2018` 267 GB + `VitalDB` 95 GB + `PTB-XL` + `MIMIC-IV-ECG` 90 GB + `OpenNeuro ds004024/ds004279/ds006374/ds005873` + `multimodal-gait` + `BIG IDEAs Glycemic`）。
- **第 4–7 天（`L4` 波形级同步验真与清洗流水线）**：对首批种子集抽检实际波形头（采样率/单位/缺通道/R-peak 互相关/触发脉冲偏移），淘汰或标注未对齐记录；实测 Zarr/Parquet/WebDataset 压缩比替换启发式区间；将 `compute_estimator.py` 切至清洗后真实小时数与实测 `channels/fs`。
- **第 8–10 天（50M–300M 消融与基准验证）**：在 Tier A 种子集上对比 `channel_independent_patch` vs `channel_packed_spatiotemporal` 在脑-心恢复时差、缺模态鲁棒性与临床结局（CVD/糖尿病/睡眠分期）任务上的 scaling 曲线与 MFU 实测值。
- **第 11–14 天（CSIRO / 校内算力申请包定稿）**：基于实测 MFU 与 Tier A/B/C 分批拉取计划，提交 `300M–1B` 主干模型与多模态联合预训练的精确卡时与暂存盘（含预处理 2× 临时峰值）申请表。
