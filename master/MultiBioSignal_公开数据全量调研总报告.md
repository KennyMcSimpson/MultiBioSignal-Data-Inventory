# MultiBioSignal 公开生理信号数据集全量调研总报告（v2.0）

> **状态：Master Catalog v2.0 终稿 — 全 7 模态轨道 + Round 2 全部 4 条独立过审轨道（`retrospective-audit`、`signal-text-qa`、`companion-clinical-ehr`、`openneuro-companion-files`）+ `prior-fm-benchmarks`（36 模型）+ `compute-sizing` 统一合成。**
> **生成时间**：`2026-12-22T03:01:51+00:00`（UTC）| **表结构**：**`937 × 45`**（无损保留 v1.0 原 37 列 + 新增 8 列伴随/文本/EHR/OpenNeuro 富集列）。**诚实边界**：未下载波形原文件，未实测跨设备时钟漂移（`L4_waveform_verified_sync = 0`）；所有规模为公开披露**下界**；`closed_not_public` 闭源模型（如 `SensorLM` `59.7M h`）**严格隔离于开源可下载总量之外**。

## 0. 开篇硬结论（v2.0 关键增量与修正）

1. **去重后真实独立母库**：7 轨共 **937 行**，经补漏 `nsrr:sleepaccel ↔ physionet:sleep-accel` 跨仓镜像重复后，沉淀出 **`canonical_primary` = 818 套独立母库**（较 v1.0 `-1`；另 75 跨轨重复、37 子集/衍生、2 已下架、5 合成隔离；零未解 URL/DOI 碰撞）。
2. **时间与体量双口径**：含 MIMIC-III 官网圆整声明（“over three million hours”）时为 **3,725,162.67 h** / **47,466.84 GB/GiB** / **3,348,418** 受试者人次；**剔除 MIMIC-III 3M h 圆整后**为 **725,162.67 h**（`open_direct` **691,631.47 h**）/ **40,766.84 GB/GiB**。
3. **脑-心同步底座修复**：`L3_shared_container_or_hardware_clock` 共 **244 套**；修复 v1.0 匹配逻辑为**严格要求声明含 EEG/iEEG + ECG/PPG/BVP** 后，脑-心同步核心候选为 **`75 套`**（净变动 `0`：**补回 4 套**真脑-心 `VitalDB`/`CHB-MIT`/`UCDDB`/`CAUEEG`，**剔除 4 套**未在主表声明 EEG 的 HSAT/心肺队列 `bestair`/`heartbeat`/`numom2b`/`riccadsa`［注：`riccadsa` OSA 亚组另行 Embla A10 PSG］，并继续排除 HSAT `nsrr:pvdomics`）。
4. **商用合规更严实证**：修复 `commercial_filter_regex`（1 假阳性 `nsrr:stages` + 5 假阴性 `challenge-2018`/`swec_ethz_longterm`/`mahnob_hci`/`ext:mped`/`ext:seed-vig`）后，严格可商用库数为 **745/818 套**（较 v1.0 `-4`），**剔除 MIMIC-III 3M h 后可商用精确时长降至 82,814.85 h（占 725,162.67 h 的 11.42%，较 v1.0 `-2,656.00 h`）**；`Tier A` 1× Tokens 亦显式并列含 MIMIC-III `24.66B` 与剔除后的 **`3.06B`**！
5. **临床文本与 Round 2 超级增量库**：修正 3 处诊断文本假阳性并对齐布尔与位置字段后，波形主库 `has_diagnostic_text=True` 共 **11 套**（随库直带 **8** + 内外双带 `mimic-iv-ecg` **1** + 外部关联临床库 **2**，严守 `has_diagnostic_text == (loc != 'none_declared')`）。同时 Round 2 新盘出 **76 套信号配对文本/报告/QA**（含 **`BDSP Neurotech EEG` `212,133 h` / `10.2 TB [10,444.8 GiB]` / `18,402` 核心临床报告**，CC BY-NC 4.0）、**60 套关联 EHR/影像/刺激生态**、**OpenNeuro 488 套全树 `938,347` 路径伴随文件**，以及 **`Pulsewatch2025`（~2 TB PPG+ECG，DOI `10.1109/TBME.2025.3613471`）**！

## 1. 全量 7 轨去重、权限分档与 v1.0 → v2.0 纠偏对照

- **去重规则执行**：显式规则 **55 条**（较 v1.0 +1：`nsrr:sleepaccel`） + 同 URL 自动跨轨去重 **60 条**，未解 `canonical_primary` URL / DOI 碰撞均为 **0**。
- **OpenNeuro 内部重复与克隆簇定量**：41 套参与跨集共享（1256 共享负载 / 41 对）；其中 **≥90% 完整单元克隆簇共 11 簇**，在保留 488 快照溯源口径下多计 **16 套 / 626 人 / 187.70 h / 146.80 GB**。

### 1.1 按原始调研轨道对照（`canonical_primary` = 818）

| 轨道 | 原始行数 | 去重后主库 | 多模态 | 含诊断文本 | 已报受试者 | 已报记录 | 已报小时（下界） | 已报容量 (GB/GiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `openneuro-eeg` | 488 | 487 | 156 | 0 | 27,169 | 102,130 | 22,932.63 | 30,067.79 |
| `eeg-other` | 75 | 47 | 23 | 1 | 137,773 | 387,918 | 1,591.60 | 794.07 |
| `ecg` | 116 | 88 | 25 | 8 | 3,027,790 | 14,539,520 | 667,171.59 | 1,643.38 |
| `ppg` | 55 | 27 | 26 | 1 | 111,046 | 220,252 | 3,027,153.62 | 7,333.61 |
| `emg` | 52 | 47 | 29 | 0 | 3,020 | 228,651 | 1,096.82 | 2,056.81 |
| `multimodal-psg-eog` | 111 | 93 | 88 | 1 | 35,035 | 40,485 | 2,281.36 | 947.30 |
| `other-biosignals` | 40 | 29 | 16 | 0 | 6,585 | 13,164 | 2,935.05 | 4,623.88 |
| **合计** | **937** | **818** | **363** | **11** | **3,348,418** | **15,532,120** | **3,725,162.67** | **47,466.84** |

### 1.2 按主模态统计（`canonical_primary`）

| 主模态 | 套数 | 多模态 | 已报受试者 (有值套) | 已报小时 (有值套) | 已报容量 GB/GiB (有值套) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ECG` | 88 | 25 | 3,027,790 (60) | 667,171.59 (43) | 1,643.38 (78) |
| `EEG` | 534 | 179 | 164,942 (528) | 24,524.23 (320) | 30,861.86 (499) |
| `EMG` | 47 | 29 | 3,020 (43) | 1,096.82 (8) | 2,056.81 (32) |
| `EOG` | 13 | 10 | 74 (5) | 0.00 (0) | 224.07 (12) |
| `MEG` | 6 | 5 | 1,843 (6) | 150.00 (1) | 2,455.34 (4) |
| `Multimodal_Autonomic` | 32 | 32 | 2,023 (26) | 2,281.36 (5) | 324.77 (24) |
| `PCG` | 5 | 2 | 3,034 (4) | 44.48 (3) | 2.79 (4) |
| `PPG` | 27 | 26 | 111,046 (24) | 3,027,153.62 (17) | 7,333.61 (23) |
| `PSG_Multimodal` | 48 | 46 | 32,938 (42) | 0.00 (0) | 398.46 (11) |
| `RESP_EDA_Other` | 6 | 5 | 218 (6) | 82.00 (3) | 32.20 (3) |
| `fNIRS` | 5 | 4 | 555 (5) | 2.57 (1) | 384.10 (4) |
| `iEEG` | 7 | 0 | 935 (7) | 2,656.00 (1) | 1,749.45 (6) |

### 1.3 按访问权限分档（四口径并列：全量 / 剔 MIMIC-III 3M / 可商用含 MIMIC-III / 可商用剔 MIMIC-III）

| 权限档位 | 全量套数 | 全量小时 | 容量 (GB/GiB) | 剔 MIMIC-III 小时 | 可商用套数 | 可商用含 3M 小时 | 可商用剔 3M 小时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 728 | 3,691,631.47 | 45,810.83 | 691,631.47 | 673 | 3,049,457.63 | 49,457.63 |
| `open_registration` | 25 | 731.06 | 1,114.26 | 731.06 | 19 | 731.06 | 731.06 |
| `credentialed_dua` | 44 | 32,322.05 | 4.52 | 32,322.05 | 40 | 32,322.05 | 32,322.05 |
| `restricted_application` | 21 | 478.09 | 537.22 | 478.09 | 13 | 304.11 | 304.11 |

> **许可与单位透明度**：`canonical_primary` 命中 NC/学术限定/冲突/DISCREPANCY 共 **37** 套，未披露许可 (`not_reported`) 共 **36** 套（较 v1.0 `-1`，因 `kaggle_fors_emg` 实测补齐 `ODbL 1.0`）。另 Mixed decimal GB (openneuro-eeg/ppg/emg/multimodal-psg-eog) and binary GiB (ecg & eeg-other MB->GB, ~7.4% diff per unit); treated conservatively as GB/GiB lower bounds.
> **伴随属性覆盖率（818 主库，新 8 列）**：含临床/结构化表 **`200`** 套 · 含刺激/转写/自评 **`149`** 套 · 含关联医学影像 **`51`** 套 · 关联 `signal-text-qa` **`32`** 套 · 关联 `companion-clinical-ehr` **`91`** 套。

## 2. 脑-心同步 `L3` 候选专题（严格重算 `75` 套：`+4` 真脑-心 / `-4` 未声明 EEG；`L4 = 0`）

- 同步证据分布（`canonical_primary`）：`{'L0_single_modality': 455, 'L1_same_dataset_unlinked': 10, 'L2_same_subject_or_session_name': 109, 'L3_shared_container_or_hardware_clock': 244}`。
- 全部 `L3` 主库 **244 套**；严格要求声明共采 **EEG/iEEG + ECG/PPG/BVP** 的脑-心同步候选 **75 套**（补回 `VitalDB`、`CHB-MIT`、`UCDDB`、`CAUEEG`；剔除未声明 EEG 的 `bestair`/`heartbeat`/`numom2b`/`riccadsa`［OSA 亚组另有 Embla A10］及 HSAT `nsrr:pvdomics`）。精选前 25 套（按容量/人数排序）：

| 全局 ID | 主模态 | 涵盖模态 | 权限档 | 受试者 | 记录 | 已报小时 | 容量 (GB/GiB) |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| `openneuro-eeg:ds004024` | `EEG` | `ECG, EEG, EMG, EOG, MRI` | `open_direct` | 13 | 497 | 54.5004 | 1083.0356 |
| `openneuro-eeg:ds005127` | `EEG` | `BIOPAC, ECG, EEG, EMG, MRI, VIDEO` | `open_direct` | 16 | 234 | 175.0469 | 418.3678 |
| `multimodal-psg-eog:physionet:challenge-2018` | `PSG_Multimodal` | `EEG, EOG, EMG, ECG, Airflow, Resp_Effort` | `open_direct` | 1985 | 1985 | — | 266.6 |
| `openneuro-eeg:ds008302` | `EEG` | `ECG, EEG, PHYSIO_UNLINKED` | `open_direct` | 124 | 370 | 223.2642 | 209.3144 |
| `openneuro-eeg:ds006040` | `EEG` | `ECG, EEG, MRI` | `open_direct` | 28 | 392 | — | 182.8968 |
| `openneuro-eeg:ds008834` | `EEG` | `ECG, EEG, EOG` | `open_direct` | 25 | 75 | 135.5056 | 124.8822 |
| `openneuro-eeg:ds005692` | `EEG` | `ECG, EEG` | `open_direct` | 30 | 59 | 112.2062 | 99.6377 |
| `ppg:vitaldb` | `PPG` | `PPG, ECG, ABP, BIS_EEG, EMG_power, Capnography` | `open_direct` | 6388 | 6388 | 15970.0 | 95.4 |
| `openneuro-eeg:ds008836` | `EEG` | `ECG, EEG, EMG, GSR, PPG, RESP` | `open_direct` | 39 | 78 | 137.9533 | 72.65 |
| `openneuro-eeg:ds003768` | `EEG` | `ECG, EEG, EOG, MRI` | `open_direct` | 33 | 255 | 58.25 | 70.1251 |
| `openneuro-eeg:ds006576` | `EEG` | `ECG, EEG, EMG, EOG, MRI` | `open_direct` | 67 | 67 | — | 59.606 |
| `openneuro-eeg:ds004572` | `EEG` | `ECG, EEG, EOG` | `open_direct` | 52 | 516 | 53.2471 | 46.7736 |
| `openneuro-eeg:ds006848` | `EEG` | `ECG, EEG` | `open_direct` | 30 | 52 | 47.4096 | 44.3773 |
| `eeg-other:physionet_chbmit` | `EEG` | `EEG, ECG_subset, VNS_subset` | `open_direct` | 22 | 686 | — | 42.6 |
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

## 3. 诊断文本地图（v2.0 纠偏后：`has_diagnostic_text == (loc != none_declared)`）

- **A 类：随库/同仓库直接提供报告或自由文本（`bundled_or_same_repo_table`）— 8 套**：
  - `eeg-other:bdsp_heedb`（`EEG`, `credentialed_dua`, 受试者=125602, 记录=329093）：Harvard Electroencephalography Database (HEEDB)
  - `ecg:heedb-bdsp`（`ECG`, `credentialed_dua`, 受试者=2167795, 记录=11607261）：Harvard-Emory ECG Database (HEEDB)
  - `ecg:ptb-xl`（`ECG`, `open_direct`, 受试者=18869, 记录=21799）：PTB-XL, a large publicly available electrocardiography dataset
  - `ecg:ptbdb`（`ECG`, `open_direct`, 受试者=294, 记录=549）：PTB Diagnostic ECG Database
  - `ecg:norwegian-athlete-ecg`（`ECG`, `open_direct`, 受试者=28, 记录=28）：Norwegian Endurance Athlete ECG Database
  - `ecg:ukb-ecg-20205`（`ECG`, `restricted_application`, 受试者=95069, 记录=109480）：UK Biobank 12-Lead ECG at Rest (Data-Field 20205)
  - `ppg:physionet_mc_med`（`PPG`, `credentialed_dua`, 受试者=70545, 记录=83623）：MC-MED (Multimodal Clinical Monitoring in the Emergency Department)
  - `multimodal-psg-eog:nsrr:nchsdb`（`PSG_Multimodal`, `credentialed_dua`, 受试者=3673, 记录=3984）：NCH Sleep DataBank (Nationwide Children's Hospital)
- **B 类：内外双带（仓库内置机器报告表 + 外部临床笔记联动，`bundled_and_linked_external`）— 1 套**：
  - `ecg:mimic-iv-ecg`（`ECG`, `open_direct`, 受试者=160000, 记录=800000）：MIMIC-IV-ECG: Diagnostic Electrocardiogram Matched Subset（内置 `machine_measurements.csv` 182.7 MB `report_#` + 外部 `MIMIC-IV-Note`）
- **C 类：仅关联外部受控临床库（`linked_external_clinical_db`）— 2 套**（另衍生子集 `ecg:mimic3wdb-matched` 同此）：
  - `ecg:mimic4wdb`（`ECG`, `open_direct`, 受试者=198, 记录=200）：MIMIC-IV Waveform Database
  - `ecg:mghdb`（`ECG`, `open_direct`, 受试者=250, 记录=250）：MGH/MF Waveform Database
- **v2.0 剔除的 3 处假阳性**：`ecg:argo`（仅 `P/A/U` 点标注 + 5 列人口表）、`ecg:smartwatch-and-12-lead-ecg`（仅自评体能与手表节律标签）、重复行 `ecg:wearable-exercise-frailty`（数值步态参数 + `subject-info.csv` 共病表）。TUH `TUEG v2.0.2` 2026 停发报告声明再次实盘确认。

## 4. Round 2 专项审计：昨日 v1.0 复查与 6 项 P1 纠偏实证

> 完整证据见 [昨日全量调研成果深度复查报告.md](../audit/retrospective-audit/昨日全量调研成果深度复查报告.md) 与 [companion_enrichment_patch.json](../audit/retrospective-audit/companion_enrichment_patch.json)（63 条逐字摘录校验通过，独立红队 `#75 VERIFIED PASS`）。

| 纠偏项 | v1.0 数值 / 状态 | v2.0 修正后 | 说明 |
| --- | --- | --- | --- |
| **P1-01 可商用正则** | `749/819` (`85,470.85 h`, `11.79%`) | **`745/818` (`82,814.85 h`, `11.42%`)** | 修 1 FP (`nsrr:stages`) + 5 FN (`challenge-2018`, `swec_ethz_longterm`, `mahnob_hci`, `ext:mped`, `ext:seed-vig`) |
| **P1-02 漏标重复** | `819` 主库（双计 `sleepaccel`） | **`818` 主库** | `nsrr:sleepaccel` 归口 `physionet:sleep-accel`（31 人镜像） |
| **P1-03 诊断文本** | 3 假阳性 + `mimic-iv-ecg` 单标 + 2 行布尔矛盾 | **`11` (`8+1+2`)** | `argo`/`smartwatch`/`frailty` 清零；`mimic-iv-ecg` 双标；`mimic4wdb`/`mghdb` 布尔自洽 |
| **P1-04 脑-心 `L3`** | `75` 套（漏 4 真 + 混 4 HSAT/无 EEG） | **`75` 套（`+4 / -4`）** | 补回 `VitalDB`/`CHB-MIT`/`UCDDB`/`CAUEEG`，剔除 `bestair`/`heartbeat`/`numom2b`/`riccadsa`（OSA 亚组另有 PSG） |
| **P1-05 增量大库** | 未发现 `Pulsewatch2025` | **单列 `Pulsewatch2025` (~2 TB)** | Synapse `syn23565056/wiki/608635` (2025-10-12 更新, `10.1109/TBME.2025.3613471`) |
| **P1-06 OpenNeuro 树** | 缓存仅存 `689,275` / `938,347` 路径 | **补齐全部 `249,072` 缺失路径** | Option B 全树 + `929/929` `≤200 KB` 表头（`#79 VERIFIED PASS`） |
| **12 `paper_only` 重查** | `12` 套待核 | **`5` 套待核（7 套已升级）** | 升级 `nmt`/`bonn(ukbonn.de)`/`deepbeat(2026-12-14)`/`ummc`/`fors_emg(0.3182 GB, ODbL 1.0)`/`cpsc-2020(镜像)`/`bremen` |

## 5. Round 2 专项：76 套信号配对文本、报告与 QA 数据集（真实临床 vs 合成严格分账）

> 完整档案见 [signal-text-qa/生理信号配对文本_报告_QA数据集调研.md](../companions/signal-text-qa/生理信号配对文本_报告_QA数据集调研.md)（独立红队 `#81 VERIFIED PASS`，**76/76** 原文摘录核验通过）。

- **总量与关联**：共 **76** 套（关联 v1.0 主库 **`50`** 套、**v1.0 未收录新库 `23` 套**、纯文本无波形基准 **`3`** 套；未披露许可 `20` 套）。
- **来源真实性分布（绝不混标）**：`{'human_clinical_authentic': 23, 'human_stimulus_or_transcript': 27, 'llm_synthesized': 9, 'mixed': 5, 'template_derived_from_clinical': 12}`。
- **文本模态分布**：`{'health_log_or_questionnaire_text': 4, 'llm_or_template_qa_caption': 19, 'mixed_real_and_synthetic': 5, 'natural_language_stimulus_transcript': 18, 'real_clinical_report': 9, 'structured_clinical_codes_and_notes': 13, 'user_keystroke_or_speech_transcript': 8}`；`has_diagnostic_text=true` 共 **`16`** 套（细分 `{'human_clinical_authentic': 12, 'mixed': 2, 'template_derived_from_clinical': 2}`）。
- **权限档与闭源隔离**：`{'closed_not_public': 3, 'credentialed_dua': 17, 'open_direct': 48, 'open_registration': 7, 'restricted_application': 1}`。**⚠️ 严格隔离**：闭源模型基准 `['wearable-qa:health-llm', 'wearable-qa:ph-llm', 'wearable-qa:sensorlm']`（含 `SensorLM` `59.7M h`）**绝对不计入任何公开可下载时长或算力池！**

## 6. Round 2 专项：60 套关联 EHR / 化验 / 影像 / 刺激与评测生态

> 完整档案见 [companion-clinical-ehr/生理信号关联临床EHR_影像_刺激与元数据生态调研.md](../companions/companion-clinical-ehr/生理信号关联临床EHR_影像_刺激与元数据生态调研.md)（独立红队 `#78 VERIFIED PASS`）。

- **总量构成**：**60** 条 = **55** 套数据集/伴随生态 + **5** 套开源评测框架（`standalone_ecosystem=15`）。
- **类别分布**：`{'Audio_Video_Stimulus': 8, 'Clinical_Annotations_Scoring': 8, 'EHR_Clinical_Tabular': 21, 'Eye_Tracking_Gaze': 6, 'Kinematics_Motion_Force': 4, 'Medical_Imaging_Linked': 13}` | **权限档分布**：`{'credentialed_dua': 21, 'open_direct': 23, 'open_registration': 5, 'restricted_application': 11}`。
- **复核补正注记**：`noddi_eeg_fmri` 在源表记 `not_reported`，经 `#78` Live OSF API (`?embed=license`) 实证为 **`CC BY 4.0`**。

## 7. Round 2 专项：OpenNeuro 488 套全树 `938,347` 路径伴随非信号文件盘点

> 完整档案见 [openneuro-companion-files/OpenNeuro_488套伴随非信号文件全量盘点.md](../companions/openneuro-companion-files/OpenNeuro_488套伴随非信号文件全量盘点.md)（独立红队 `#79 VERIFIED PASS`）。

- **目录树对账**：全树 **`938,347`** 路径 = 昨日缓存 `689,275` + 本轮补回 **`249,072`**（`hidden_appledouble_junk=739` 单列分离；`0` 缺失）。
- **核心伴随文件覆盖（/488）**：`dataset_description.json=0` · `participants.tsv=0` · `participants.json=0` · `phenotype/=0` · `events.tsv=0`（另有 `events.json`-only `0`） · `stimuli/=0` · `beh/=61`（原始 `raw_beh=52`） · `derivatives/=0` · `sourcedata/=0` · `code/=0` · `electrodes.tsv=0`。
- **严格去伪后临床/语言旗标**：`clinical_cohort=0`（剔除动物 `ds003380`、健康麻醉 `ds005620`、风险健康 `ds004796`） · `symptom_scale_only=0` · `language_text_paradigm=0` · `questionnaire=0` · **`narrative_report_mention=0`**（OpenNeuro 无自由文本临床 EEG 报告，均为结构化表/量表/范式说明）。

## 8. v2.0 超级增量候选库（未并入 937 波形主表防双计）

| 增量库 | 规模（已披露） | 伴随报告 / 模态 | 权限与许可 | 来源 |
| --- | --- | --- | --- | --- |
| **`BDSP Neurotech EEG`** | **4,912** 人 / **23,600** EDF / **`212,133 h`** / **10.2 TB (10,444.8 GiB = 10.2 x 1024)** | **18,402** 份核心临床报告与笔记（真实临床） | `credentialed_dua` / `CC BY-NC 4.0` | `signal-text-qa` (`eeg-text:bdsp-neurotech-eeg`) |
| **`Pulsewatch2025`** | **~`2.0 TB`**（待正式建表测精） | `PPG_Smartwatch, ECG_Reference`（DOI `10.1109/TBME.2025.3613471`） | `Google Form + Google Drive request (Dong Han)` | `retrospective-audit` P1-05 (`syn23565056`) |
| **其余 22 套文本新库** | 详见 `signal-text-qa` | 含 `Meta GNI` (`281.9 h`, CC-BY-NC-4.0) 等 | 逐条见 `signal_text_datasets.jsonl` | `signal-text-qa` |

## 9. 对标 36 个已发表生理信号基础模型数据规模（`prior-fm-benchmarks`）

- 样本总量：**36 个**模型；模态分布 `{'ECG': 6, 'EEG': 15, 'EMG': 3, 'PPG_Wearable': 6, 'PSG_Multimodal': 6}`；数据可及性 `{'mixed_public_private': 8, 'private_or_proprietary': 8, 'public_only': 19, 'restricted_clinical_cohort': 1}`。
- **公开 vs 私有鸿沟**：纯公开代表上限 `LaBraM at Scale`（**79,910 h**）、`REVE`（61,415 h）、`PaPaGei`（57,641 h）；私有/混合上限 `SleepFM-2`（2.0M h）、`UniPhy+`（2.6M h）、`LSM/LSM-2`（40M h）、`SensorLM`（59.7M h）、`Apple WBM`（2.5B h）。
- **v2.0 定位**：我们 818 主库的 **`open_direct` 非圆整口径达 691,631 h**（已是 `LaBraM at Scale` 的 **8.7×**；若另叠加 Round 2 新发现的 `BDSP Neurotech EEG` `212,133 h` [`credentialed_dua`]，公开可申请非圆整语料将再跃升至 `~937k h`！）。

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

## 10. 可复现算力与存储估算矩阵（v2.0 四口径并列，含 `commercial_clear_excl_mimic3_3m`）

> NVIDIA 无稀疏稠密 BF16 FP32-accumulate 峰值（`H100=989.0`, `A100=312.0`, `RTX_5090=209.5`, `RTX_4090=165.2 TFLOPS`）、全量激活检查点（`+2ND`）与自注意力二次项（`+12LdsD`）；**卡时区间左端 = `MFU 0.45`（下界），右端 = `MFU 0.25`（上界）**。

### 10.1 四种口径存储预算与 `1x` Tokens（`channel_independent_patch`）

| 场景 | 权限分档 | 计入小时 | 原始下载 (TB) | 重采样 `float16` (TB) | 预处理峰值 (TB) | `1x` Tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 剔 MIMIC-III 3M h | `Tier_A_open_direct` | 691,631.5 | 39.11 | 15.61 | 70.34 | 31.15B |
| 剔 MIMIC-III 3M h | `Tier_B_plus_registration` | 692,362.5 | 40.23 | 15.79 | 71.81 | 31.32B |
| 剔 MIMIC-III 3M h | `Tier_C_plus_credentialed_dua` | 724,684.6 | 40.23 | 16.49 | 73.21 | 32.71B |
| 全量(含 MIMIC-III 3M h) | `Tier_A_open_direct` | 3,691,631.5 | 45.81 | 21.01 | 87.84 | 52.75B |
| 全量(含 MIMIC-III 3M h) | `Tier_B_plus_registration` | 3,692,362.5 | 46.93 | 21.19 | 89.31 | 52.92B |
| 全量(含 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 3,724,684.6 | 46.93 | 21.89 | 90.71 | 54.31B |
| 严格可商用(含 MIMIC-III 3M h) | `Tier_A_open_direct` | 3,049,457.6 | 42.70 | 6.62 | 55.93 | 24.66B |
| 严格可商用(含 MIMIC-III 3M h) | `Tier_B_plus_registration` | 3,050,188.7 | 43.81 | 6.80 | 57.41 | 24.83B |
| 严格可商用(含 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 3,082,510.7 | 43.82 | 7.49 | 58.81 | 26.22B |
| **严格可商用(剔 MIMIC-III 3M h)** | `Tier_A_open_direct` | 49,457.6 | 36.00 | 1.22 | 38.43 | 3.06B |
| **严格可商用(剔 MIMIC-III 3M h)** | `Tier_B_plus_registration` | 50,188.7 | 37.11 | 1.40 | 39.91 | 3.23B |
| **严格可商用(剔 MIMIC-III 3M h)** | `Tier_C_plus_credentialed_dua` | 82,510.7 | 37.12 | 2.09 | 41.31 | 4.62B |

### 10.2 代表算力区间：`Tier_C_plus_credentialed_dua` 剔除 MIMIC-III 3M h（`channel_independent_patch`）

| 参数量 | `1x` FLOPs | `1x` H100 卡时 (左=MFU 0.45, 右=0.25) | `1x` A100 卡时 | `Chinchilla 20N` 有效 Epoch | `20N` H100 卡时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `50M` | 1.56e+19 | 9.7–17.5 | 30.8–55.4 | 0.03× | 0.30–0.53 |
| `300M` | 8.84e+19 | 55.2–99.3 | 174.9–314.8 | 0.18× | 10.1–18.2 |
| `1B` | 2.81e+20 | 175.7–316.2 | 556.8–1,002.3 | 0.61× | 107.4–193.3 |
| `3B` | 8.18e+20 | 510.5–919.0 | 1,618.3–2,913.0 | 1.83× | 936.5–1,685.7 |
| `7B` | 1.88e+21 | 1,176.2–2,117.2 | 3,728.4–6,711.1 | 4.28× ⚠️ | 5,034.1–9,061.3 |

## 11. 剩余 5 套 `paper_only`、排雷清单与可执行路线图

1. **剩余未打通 `paper_only`（5 套）**：`ecg:tianchi-hefei-ecg, eeg-other:mahnob_hci, emg:putemg_poznan, multimodal-psg-eog:ext:amigos, multimodal-psg-eog:ext:deap`（TLS 错证 / 子页 404 / 静默跳转主页）。已升级 7 套：`nmt_scalp_eeg`, `upf_bonn_eeg`, `synapse_deepbeat` (2026-12-14 重传 7 文件), `synapse_ummc_simband`, `kaggle_fors_emg` (`0.3182 GB`, `ODbL 1.0`), `cpsc-2020` (镜像 docstring), `bremen_emg_uka` (`open_registration`)。
2. **重大风险排雷**：`ICENTIA11K` (`631k h`, NC)、`emg2pose`/`emg2qwerty` (NC)、`BDSP Neurotech EEG` (`212k h`, CC BY-NC 4.0)、`challenge-2018` (`266.6 GB`, `ODC-By` vs `CCAL 3.0` 冲突)、`swec_ethz_longterm` (`2,656 h`, 仅科研教学)、`OpenNeuro` 12 套 CC0 冲突、TUH `TUEG v2.0.2` 停发报告、`EEG-To-Text` 撤回警示（`arXiv:2405.06459`）。
3. **两周落地路径**：第 1–3 天提交 NSRR + PhysioNet/BDSP CITI（优先申请 `HEEDB v5.0`、`BDSP Neurotech EEG`、`MC-MED`、`MIMIC-IV-Note`），并行拉取 Tier A 种子集（`CinC 2018` 注意许可、`VitalDB`、`PTB-XL`、`MIMIC-IV-ECG`、`OpenNeuro ds004024/ds004279/ds006374/ds005873`、`BIG IDEAs`）；第 4–7 天做 `L4` 波形级互相关对齐与压缩比实测；第 8–10 天跑 50M–300M 消融与真实 MFU；第 11–14 天定稿算力申请包。
