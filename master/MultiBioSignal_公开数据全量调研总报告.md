# MultiBioSignal 公开生理信号数据集全量调研总报告（v3.0）

> **状态：Master Catalog v3.0 终稿 — 全 7 模态轨道 + Round 2 四条伴随审计轨道 + Round 3 全量 `799` 项真实下载与二进制波形解码实操体检（`159.42 GiB / 171.17 GB` 实下解码并检完即删，零残留；严格升级 `L4_waveform_verified_sync = 212` 套、脑–心 L4 `81` 套）+ `prior-fm-benchmarks`（41 项：39 模型 + 2 理论/负控基准）+ `compute-sizing` + `D4-03-3D` 硬件偏斜预筛钩子统一合成。**
> **生成时间**：`2026-12-24T02:03:47+00:00`（UTC）| **表结构**：**`937 × 53`**（无损保留 v2.0 原 45 列［含原 `sync_evidence_level` 追踪 v2→v3 跃迁］+ 新增 8 列 Round 3 实操下载/解码/质检/L4 验真列）。**诚实边界**：仅 `728` 套 `open_direct` 主库与 `71` 套开放伴随/QA 经真实文件下载与二进制解码验证；`90` 套需注册/DUA/审批主库诚实标为 `NEEDS_CREDENTIAL_NOT_PROBED`、`119` 行非主库标为 `NOT_CANONICAL_PRIMARY`；所有声明规模仍为上游公开披露**下界**；`closed_not_public` 闭源模型（如 `SensorLM` `59.7M h`）**严格隔离于开源可下载总量之外**。

## 0. 开篇硬结论（v3.0 实操验真突破 + v2.0 纠偏基准）

1. **去重后真实独立母库**：7 轨共 **937 行**，沉淀出 **`canonical_primary` = 818 套独立母库**（另 75 跨轨重复、37 子集/衍生、2 已下架、5 合成隔离；零未解 URL/DOI 碰撞）；其中 **`728` 套 `open_direct`** + **`90` 套凭据/审批门控** = `818` 全量覆盖。
2. **Round 3 实操真下载与解码验真（`799/799` 覆盖）**：对全部 `728` 套开放主库与 `71` 套开放伴随/QA 实际下载 **`5,512/5,609`** 文件、**`159.42 GiB`（`171.17 GB`）** 并完成二进制波形解码与物理质检（H 盘检完即删 `tmp_cleanup_ok=799/799`，最低余量 `320.792 GB`）。全量 799 项实测通过 **`745/799`（93.24%）**；其中 **`open_direct` 主库实测可用 `679/728`（93.27%：`PASS_READY=436` + `PASS_WITH_CAVEATS=243`）**，对应可用声明时长 **`3,689,660.23 h`**（剔 MIMIC-III 3M h 为 **`689,660.23 h`**）/ **`42,187.69 GB/GiB`**；同时实盘排雷 **`30` 套 OpenNeuro 损坏不可读库**、**`10` 套 OpenNeuro S3 阻断**、**`3` 套外部站阻断** 与 **`73` 套二进制–元数据打架库**。
3. **`L4_waveform_verified_sync` 正式破零（`0 → 212` 套，含脑–心 L4 `81` 套）**：在严苛波形级同容器/BIDS `physio` 同步判据下（须 ≥2 独立活跃生理模态、非平线、低缺失且实测时间重叠 >0），共有 **`212` 套**开放主库从元数据声称跃升为 **`L4_waveform_verified_sync`**（Track 1 PhysioNet `36` + Track 2 External `9` + Track 3 OpenNeuro `167`），其中**实测脑–心同步 L4 高达 `81` 套**（Track 1 `7` + Track 2 `3` + Track 3 `71`，大量 OpenNeuro 库在二进制中藏有未在摘要声明的真 ECG/PPG 辅通道！）；反面亦实证原 v2.0 声明 `L3` 的 `201` 套已测库中有 **`67` 套未能过 L4 闸门**。
4. **全量时间与可商用双口径**：818 主库含 MIMIC-III 官网圆整声明（“over three million hours”）时为 **3,725,162.67 h** / **47,466.84 GB/GiB** / **3,348,418** 受试者人次；**剔除 MIMIC-III 3M h 圆整后**为 **725,162.67 h**（`open_direct` **691,631.47 h**）。严格可商用库数为 **745/818 套**，**剔除 MIMIC-III 3M h 后可商用精确时长为 82,814.85 h（占 725,162.67 h 的 11.42%）**；`Tier A` 1× Tokens 并列含 MIMIC-III `24.66B` 与剔除后的 **`3.06B`**。
5. **临床文本与 Round 2 超级增量库**：波形主库 `has_diagnostic_text=True` 共 **11 套**（随库直带 **8** + 内外双带 `mimic-iv-ecg` **1** + 外部关联临床库 **2**，严守 `has_diagnostic_text == (loc != 'none_declared')`）。Round 2 伴随档案含 **76 套信号配对文本/报告/QA**（含 `BDSP Neurotech EEG` `212,133 h` / `10.2 TB [10,444.8 GiB]` / `18,402` 核心临床报告，CC BY-NC 4.0）、**60 套关联 EHR/影像/刺激生态**、**OpenNeuro 488 套全树 `938,347` 路径伴随文件**，以及 **`Pulsewatch2025`**（~2 TB PPG+ECG，DOI `10.1109/TBME.2025.3613471`）。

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

| 主模态 | 套数 | 多模态 | 已报受试者 (有值套) | 已报记录 (有值套) | 已报小时 (有值套) | 已报容量 GB/GiB (有值套) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ECG` | 88 | 25 | 3,027,790 (60) | 14,539,520 (83) | 667,171.59 (43) | 1,643.38 (78) |
| `EEG` | 534 | 179 | 164,942 (528) | 490,048 (513) | 24,524.23 (320) | 30,861.86 (499) |
| `EMG` | 47 | 29 | 3,020 (43) | 228,651 (33) | 1,096.82 (8) | 2,056.81 (32) |
| `EOG` | 13 | 10 | 74 (5) | 472 (6) | N/A (0 reported) | 224.07 (12) |
| `MEG` | 6 | 5 | 1,843 (6) | 3,733 (2) | 150.00 (1) | 2,455.34 (4) |
| `Multimodal_Autonomic` | 32 | 32 | 2,023 (26) | 6,144 (15) | 2,281.36 (5) | 324.77 (24) |
| `PCG` | 5 | 2 | 3,034 (4) | 9,409 (5) | 44.48 (3) | 2.79 (4) |
| `PPG` | 27 | 26 | 111,046 (24) | 220,252 (22) | 3,027,153.62 (17) | 7,333.61 (23) |
| `PSG_Multimodal` | 48 | 46 | 32,938 (42) | 33,869 (31) | N/A (0 reported) | 398.46 (11) |
| `RESP_EDA_Other` | 6 | 5 | 218 (6) | 22 (1) | 82.00 (3) | 32.20 (3) |
| `fNIRS` | 5 | 4 | 555 (5) | N/A (0 reported) | 2.57 (1) | 384.10 (4) |
| `iEEG` | 7 | 0 | 935 (7) | N/A (0 reported) | 2,656.00 (1) | 1,749.45 (6) |

> **零上报口径说明（v2.1 显式防误读）**：凡该模态下 `0` 套母库在上游页面披露该字段（`EOG` / `PSG_Multimodal` 未上报总小时数；`fNIRS` / `iEEG` 未上报总记录数），一律显式渲染为 `N/A (0 reported)` 而非 `0.00 (0)`，避免误读为“零小时”或“零记录”。

### 1.3 按访问权限分档（四口径并列：全量 / 剔 MIMIC-III 3M / 可商用含 MIMIC-III / 可商用剔 MIMIC-III）

| 权限档位 | 全量套数 | 全量小时 | 容量 (GB/GiB) | 剔 MIMIC-III 小时 | 可商用套数 | 可商用含 3M 小时 | 可商用剔 3M 小时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 728 | 3,691,631.47 | 45,810.83 | 691,631.47 | 673 | 3,049,457.63 | 49,457.63 |
| `open_registration` | 25 | 731.06 | 1,114.26 | 731.06 | 19 | 731.06 | 731.06 |
| `credentialed_dua` | 44 | 32,322.05 | 4.52 | 32,322.05 | 40 | 32,322.05 | 32,322.05 |
| `restricted_application` | 21 | 478.09 | 537.22 | 478.09 | 13 | 304.11 | 304.11 |

> **许可与单位透明度**：`canonical_primary` 命中 NC/学术限定/冲突/DISCREPANCY 共 **37** 套，未披露许可 (`not_reported`) 共 **36** 套（较 v1.0 `-1`，因 `kaggle_fors_emg` 实测补齐 `ODbL 1.0`）。另 Mixed decimal GB (openneuro-eeg/ppg/emg/multimodal-psg-eog) and binary GiB (ecg & eeg-other MB->GB, ~7.4% diff per unit); treated conservatively as GB/GiB lower bounds.
> **伴随属性覆盖率（818 主库，新 8 列）**：含临床/结构化表 **`200`** 套 · 含刺激/转写/自评 **`149`** 套 · 含关联医学影像 **`51`** 套 · 关联 `signal-text-qa` **`32`** 套 · 关联 `companion-clinical-ehr` **`91`** 套。

## 2. 脑-心同步 `L3` 声明候选（`75` 套）与 v3.0 实测 `L4` 跃迁（`212` 套全量 / `81` 套脑-心 L4）

- 同步证据分布（v2.0 声明 `sync_evidence_level`）：`{'L0_single_modality': 455, 'L1_same_dataset_unlinked': 10, 'L2_same_subject_or_session_name': 109, 'L3_shared_container_or_hardware_clock': 244}`。
- 同步证据分布（**v3.0 实操升格 `sync_evidence_level_v3`**）：`{'L0_single_modality': 392, 'L1_same_dataset_unlinked': 8, 'L2_same_subject_or_session_name': 96, 'L3_shared_container_or_hardware_clock': 110, 'L4_waveform_verified_sync': 212}`（完整 L4 实证榜单与未升格原因见 **§11.2**）。
- 全部 v2.0 `L3` 主库 **244 套**；严格要求声明共采 **EEG/iEEG + ECG/PPG/BVP** 的脑-心同步候选 **75 套**（补回 `VitalDB`、`CHB-MIT`、`UCDDB`、`CAUEEG`；剔除未声明 EEG 的 `bestair`/`heartbeat`/`numom2b`/`riccadsa`［OSA 亚组另有 Embla A10］及 HSAT `nsrr:pvdomics`）。精选前 25 套（按容量/人数排序）：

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
- **核心伴随文件覆盖（/488）**：`dataset_description.json=488` · `participants.tsv=456` · `participants.json=386` · `phenotype/=20` · `events.tsv=433`（另有 `events.json`-only `3`） · `stimuli/=106` · `beh/=61`（原始 `raw_beh=52`） · `derivatives/=135` · `sourcedata/=71` · `code/=163` · `electrodes.tsv=216`。
- **严格去伪后临床/语言旗标**：`clinical_cohort=37`（剔除动物 `ds003380`、健康麻醉 `ds005620`、风险健康 `ds004796`） · `symptom_scale_only=67` · `language_text_paradigm=44` · `questionnaire=149` · **`narrative_report_mention=0`**（OpenNeuro 无自由文本临床 EEG 报告，均为结构化表/量表/范式说明）。

## 8. v2.0 超级增量候选库（未并入 937 波形主表防双计）

| 增量库 | 规模（已披露） | 伴随报告 / 模态 | 权限与许可 | 来源 |
| --- | --- | --- | --- | --- |
| **`BDSP Neurotech EEG`** | **4,912** 人 / **23,600** EDF / **`212,133 h`** / **10.2 TB (10,444.8 GiB = 10.2 x 1024)** | **18,402** 份核心临床报告与笔记（真实临床） | `credentialed_dua` / `CC BY-NC 4.0` | `signal-text-qa` (`eeg-text:bdsp-neurotech-eeg`) |
| **`Pulsewatch2025`** | **~`2.0 TB`**（待正式建表测精） | `PPG_Smartwatch, ECG_Reference`（DOI `10.1109/TBME.2025.3613471`） | `Google Form + Google Drive request (Dong Han)` | `retrospective-audit` P1-05 (`syn23565056`) |
| **其余 22 套文本新库** | 详见 `signal-text-qa` | 含 `Meta GNI` (`281.9 h`, CC-BY-NC-4.0) 等 | 逐条见 `signal_text_datasets.jsonl` | `signal-text-qa` |

## 9. 对标 41 项已发表生理信号基础模型与核心理论/负控基准（`prior-fm-benchmarks`）

- 样本总量：**41 项**（**39** 项生理基础模型 + **2** 项非生理预训练理论/负控审计基准：`ScaleIn` 与 `Zare et al.`，**绝不混计入纯生理预训练小时**）；模态分布 `{'ECG': 6, 'EEG': 16, 'EMG': 3, 'Method_Theory_Audit_Benchmark': 2, 'PPG_Wearable': 6, 'PSG_Multimodal': 8}`；数据可及性 `{'mixed_public_private': 8, 'private_or_proprietary': 8, 'public_only': 24, 'restricted_clinical_cohort': 1}`。
- **公开 vs 私有鸿沟**：纯公开代表上限 `LaBraM at Scale`（**79,910 h**）、`REVE`（61,415 h）、`PaPaGei`（57,641 h）、`PanLUNA`（~40,000 h EEG+ECG+PPG，5.4M）、`ScaleBrain`（~9,797 h EEG，5.0M）与 `PhysioWave-T`（28.1M 窗 EEG/ECG/sEMG + `RALF`）；私有/混合上限 `SleepFM-2`（2.0M h）、`UniPhy+`（2.6M h）、`LSM/LSM-2`（40M h）、`SensorLM`（59.7M h）、`Apple WBM`（2.5B h）。
- **v2.1 新增 2 大方法论/负控壁垒**：`ScaleIn` (`arXiv:2610.07324v3`, ICLR 2027) 证明 ReVIN 逆缩放引发 $b^p$ 梯度污染；`Zare et al.` (`arXiv:2607.24519v4`) 实证 `CAUEEG` V-vs-µV 单位错位翻转 5 款 EEG FM 结论且 5 款编码器均以 `0.985–1.000` AUROC 编码数据集身份。
- **v2.1 定位**：我们 818 主库的 **`open_direct` 非圆整口径达 691,631 h**（已是 `LaBraM at Scale` 的 **8.7×**；若另叠加 Round 2 新发现的 `BDSP Neurotech EEG` `212,133 h` [`credentialed_dua`]，公开可申请非圆整语料将再跃升至 `~937k h`！）。

| 模型 / 基准 | 模态家族 | 数据属性 | 声明时长 (h) | 参数量 | 卡型 / GPU-hours | 许可/开源 |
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
| `PanLUNA` (arXiv Apr 2026) | `PSG_Multimodal` | `public_only` | 40,000.0 | 5.4M | not_reported (edge… / — | arXiv perpetual… |
| `NeuroLM` (ICLR 2025 (arXiv Aug 2024)) | `EEG` | `public_only` | 25,000.0 | 254M / 500M / 1,696M (B/L/XL incl.… | NVIDIA A100-80G / — | MIT (GitHub) |
| `LUNA` (NeurIPS 2025 (arXiv Oct 2025)) | `EEG` | `public_only` | 21,900.0 | 7M / 43M / 311M (Base/Large/Huge) | NVIDIA A100 / — | Apache-2.0 (GitHub) |

## 10. 可复现算力与存储估算矩阵（v3.0 七口径：原四口径 + 实测可用 `open_direct` 三口径）

> NVIDIA 无稀疏稠密 BF16 FP32-accumulate 峰值（`H100=989.0`, `A100=312.0`, `RTX_5090=209.5`, `RTX_4090=165.2 TFLOPS`）、全量激活检查点（`+2ND`）与自注意力二次项（`+12LdsD`）；**卡时区间左端 = `MFU 0.45`（下界），右端 = `MFU 0.25`（上界）**。v3.0 新增仅纳入 Round 3 真解码通过（`PASS_READY` + `PASS_WITH_CAVEATS` = `679/728`）`open_direct` 主库的实测可用口径。

### 10.1 存储预算与 `1x` Tokens（`channel_independent_patch`）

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
| 严格可商用(剔 MIMIC-III 3M h) | `Tier_A_open_direct` | 49,457.6 | 36.00 | 1.22 | 38.43 | 3.06B |
| 严格可商用(剔 MIMIC-III 3M h) | `Tier_B_plus_registration` | 50,188.7 | 37.11 | 1.40 | 39.91 | 3.23B |
| 严格可商用(剔 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 82,510.7 | 37.12 | 2.09 | 41.31 | 4.62B |
| **v3.0 实测解码可用 `open_direct`(含 3M h)** | `Tier_A_open_direct` | 3,689,660.2 | 42.19 | 20.92 | 84.04 | 52.52B |
| **v3.0 实测解码可用 `open_direct`(剔 3M h)** | `Tier_A_open_direct` | 689,660.2 | 35.49 | 15.52 | 66.54 | 30.92B |
| **v3.0 实测可用+可商用 `open_direct`(剔 3M h)** | `Tier_A_open_direct` | 47,719.0 | 32.48 | 1.14 | 34.75 | 2.86B |

### 10.2 代表算力区间：`Tier_C_plus_credentialed_dua` 剔除 MIMIC-III 3M h（`channel_independent_patch`）

| 参数量 | `1x` FLOPs | `1x` H100 卡时 (左=MFU 0.45, 右=0.25) | `1x` A100 卡时 | `Chinchilla 20N` 有效 Epoch | `20N` H100 卡时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `50M` | 1.56e+19 | 9.7–17.5 | 30.8–55.4 | 0.03× | 0.30–0.53 |
| `300M` | 8.84e+19 | 55.2–99.3 | 174.9–314.8 | 0.18× | 10.1–18.2 |
| `1B` | 2.81e+20 | 175.7–316.2 | 556.8–1,002.3 | 0.61× | 107.4–193.3 |
| `3B` | 8.18e+20 | 510.5–919.0 | 1,618.3–2,913.0 | 1.83× | 936.5–1,685.7 |
| `7B` | 1.88e+21 | 1,176.2–2,117.2 | 3,728.4–6,711.1 | 4.28× ⚠️ | 5,034.1–9,061.3 |

## 11. Round 3 实操体检：全量 799 项真实下载、二进制波形解码与 `L4` 同步验真

> 完整逐条实证档案见 [全量公开数据集实操下载与波形解码体检报告.md](../live-audit/全量公开数据集实操下载与波形解码体检报告.md)（[live_download_audit.jsonl](../live-audit/live_download_audit.jsonl) / [live_audit_summary.json](../live-audit/live_audit_summary.json)，独立红队 Gate 1/2/3A 全线 `VERIFIED PASS`）。所有二进制格式（EDF/EDF+/BDF、BrainVision `.vhdr/.eeg/.vmrk`、EEGLAB v5/v7.3 `.set/.fdt`、WFDB 单/多段 `.hea/.dat`、HDF5/SNIRF/NWB、MAT、FIFF、BIDS `physio.tsv.gz`）均在独立暂存区真下载真解码，每库落盘回执后立即删除原文件。

### 11.1 全量 889 行（799 项实操 + 90 项凭据门控）五轨总账

| 清单轨道 | 条数 | 实下文件 | 实下体量 (GiB / GB) | 实解通过 | `PASS_READY` | `PASS_CAVEATS` | `CORRUPT` | `BLOCKED` | `EMPTY` | `SKIPPED` | `L4` (脑–心 L4) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Track 1 PhysioNet (`open_direct`) | 143 | 1,370/1,388 | 6.67 / 7.16 | 793 | 81 | 60 | 0 | 0 | 2 | 0 | 36 (7) |
| Track 2 External (`open_direct`) | 87 | 179/151 | 11.78 / 12.65 | 222 | 66 | 16 | 0 | 3 | 2 | 0 | 9 (3) |
| Track 3 OpenNeuro (`open_direct`) | 498 | 3,785/3,880 | 139.84 / 150.16 | 725 | 289 | 167 | 30 | 10 | 0 | 2 | 167 (71) |
| Track 4 开放伴随/文本 QA | 71 | 178/190 | 1.13 / 1.21 | 180 | 50 | 16 | 0 | 4 | 1 | 0 | 0 (0) |
| 凭据/注册/审批主库（未下载） | 90 | 0/0 | 0.00 / 0.00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 (0) |
| **799 实操合计（+90 未下=889）** | **799 (+90)** | **5,512/5,609** | **159.42 / 171.17** | **1,920/2,037** | **486** | **259** | **30** | **17** | **5** | **2** | **212 (81)** |

- **主库可用口径（`open_direct` 728 套）**：`PASS_READY=436` + `PASS_WITH_CAVEATS=243` = **`679/728`（93.27%）** 经实测波形/伴随解码可用；对应声明规模 **3,689,660.23 h**（剔 MIMIC-III 3M h 为 **689,660.23 h**）、**42,187.69 GB/GiB**、**366,285** 受试者；其中严格可商用且实测可用（剔 MIMIC-III 3M h）为 **627** 套 / **47,719.05 h**。
- **Track 4 开放伴随/文本 QA（71 套）**：实测通过 **`66/71`**（`PASS_READY=50`、`PASS_WITH_CAVEATS=16`、`BLOCKED=4`、`EMPTY=1`），共下载 `1.126 GiB`、解析 **`4,870,838`** 行伴随文本/表格。

### 11.2 实测 `L4_waveform_verified_sync` 榜单（全量 `212` 套；脑–心 L4 `81` 套）

- **v2 → v3 同步跃迁实证**：`{'L0_single_modality->L4_waveform_verified_sync': 63, 'L1_same_dataset_unlinked->L4_waveform_verified_sync': 2, 'L2_same_subject_or_session_name->L4_waveform_verified_sync': 13, 'L3_shared_container_or_hardware_clock->L4_waveform_verified_sync': 134}`。原 v2.0 声明 `L3` 且进入实操的 **`201`** 套中，**`134`** 套通过严格 L4 波形同步验证，**`67`** 套未升格（原因：`{'no_single_container_with_2_active_physiological_modalities': 56, 'no_ok_decoded_items': 10, 'l4_not_evaluated': 1}`）。同时有大量 OpenNeuro 库原 v2.0 仅记为 `L0`/`L1`，但在二进制文件中实测解出活跃 `ECG`/`PPG`/`EOG`/`EMG`/`GSR` 通道并直接跃升 L4！
- **脑–心实测 L4 精选前 20 套（共 `81` 套：PhysioNet `7` + External `3` + OpenNeuro `71`，按容量排序）**：

| 全局 ID | 轨道 | v2 声明级别 | 实测 L4 模态组合 | 实测重叠 (s) | 容量 (GB/GiB) |
| --- | --- | --- | --- | ---: | ---: |
| `openneuro-eeg:ds004024` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+EMG+EOG` | 58.8 | 1,083.04 |
| `openneuro-eeg:ds005127` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+EMG` | 377.2 | 418.37 |
| `other-biosignals:openneuro_ds004080` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+EOG` | 190.5 | 269.11 |
| `multimodal-psg-eog:physionet:challenge-2018` | `track1_physionet` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+EMG+EOG+RESP+SPO2` | 31,875.0 | 266.60 |
| `openneuro-eeg:ds008302` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+PPG` | 229.9 | 209.31 |
| `openneuro-eeg:ds006040` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG` | 183.5 | 182.90 |
| `other-biosignals:openneuro_ds005356` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+EOG+MEG` | 1,227.0 | 161.57 |
| `openneuro-eeg:ds008834` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+EOG` | 5,425.0 | 124.88 |
| `openneuro-eeg:ds006866` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+GSR_EDA` | 2,471.9 | 124.80 |
| `openneuro-eeg:ds008349` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+EOG+GSR_EDA` | 270.2 | 122.22 |
| `openneuro-eeg:ds005170` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+EMG` | 327.0 | 97.42 |
| `openneuro-eeg:ds003602` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+EOG` | 312.6 | 78.56 |
| `openneuro-eeg:ds008836` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+EMG+GSR_EDA+PPG+RESP` | 1,908.8 | 72.65 |
| `openneuro-eeg:ds003768` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+EOG` | 613.7 | 70.13 |
| `openneuro-eeg:ds005114` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+EOG` | 334.3 | 59.98 |
| `openneuro-eeg:ds006861` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG+GSR_EDA` | 1,180.0 | 55.97 |
| `openneuro-eeg:ds004572` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+EOG` | 300.0 | 46.77 |
| `openneuro-eeg:ds005280` | `track3_openneuro` | `L0_single_modality` | `ECG+EEG` | 529.4 | 45.50 |
| `openneuro-eeg:ds006848` | `track3_openneuro` | `L3_shared_container_or_hardware_clock` | `ECG+EEG+PPG` | 728.3 | 44.38 |
| `openneuro-eeg:ds007216` | `track3_openneuro` | `L2_same_subject_or_session_name` | `ECG+EEG` | 519.9 | 43.16 |

### 11.3 坏文件、阻断站点与元数据打架实测排雷表

| 排雷类别 | 实测套数 | 代表 / 完整清单与工程处置建议 |
| --- | ---: | --- |
| **OpenNeuro 损坏/不可读 (`FAIL_CORRUPT_OR_UNREADABLE`)** | **30** | 全部 30 套：`ds002181, ds002833, ds003039, ds003343, ds003421, ds003570, ds003574, ds003751, ds004148, ds004166, ds004306, ds004388, ds004389, ds004502, ds004563, ds004718, ds004902, ds004952, ds005273, ds005363, ds005692, ds005697, ds005841, ds006554, ds006576, ds006735, ds007175, ds007181, ds007521, ds009134`（多为 `.vhdr` 指针指向缺失 `.eeg`/`.vmrk`、`.set` 缺 `.fdt` 或二进制头损毁；预训练管线须前置剔除或修复指针） |
| **OpenNeuro S3 阻断 (`BLOCKED_NET_OR_PORTAL`)** | **10** | 全部 10 套：`ds003505, ds005516, ds006159, ds007994, ds008095, ds008427, ds008858, ds009133, ds009206, ds009215`（S3 返回 404/AccessDenied，暂不可直下） |
| **External 站点阻断 (`BLOCKED_NET_OR_PORTAL`)** | **3** | `eeg-other:nmt_scalp_eeg, emg:ninapro_db10_meganepro, multimodal-psg-eog:ext:isruc-sleep`（`nmt_scalp_eeg` SSL 错误、`ninapro_db10_meganepro` Dataverse 403、`isruc-sleep` 仅 Google Drive 目录） |
| **主库空波形 (`EMPTY_OR_NO_WAVEFORM`)** | **4** | `ecg:crisdb, ecg:mvtdb, eeg-other:upf_bonn_eeg, ppg:uci_ppg_dalia`（仅含特征/文档或原始链接缺失） |
| **README/许可冲突主动跳过 (`SKIPPED`)** | **2** | `openneuro-eeg:ds005385, openneuro-eeg:ds008878`（尊重 README 36 个月保护期/非授权公开声明，不下载原始波形） |
| **二进制 vs BIDS 元数据打架** | **73** | 细分 `{'ch_count_mismatch': 31, 'dur_mismatch': 21, 'vhdr_pointer_mismatch': 12, 'fdt_pointer_mismatch': 11, 'fs_mismatch': 3}`（以二进制实解采样率/通道数/时长为准，绝不盲信 `*_eeg.json`/`*_channels.tsv`） |
| **物理质检异常（平线/伪迹/削波/NaN/INT24 哨兵）** | **平线 96 / 严伪迹 23** | `high_clipping=12`、`high_nan_inf=6`；BioSemi `INT24_MIN` (`-8388608`) 哨兵实测命中 **3 套**：`eeg-other:physionet_earh, eeg-other:physionet_earndb, openneuro-eeg:ds003645`；全量 PhysioNet 文件 SHA-256 失配 **`0`** 处 |

### 11.4 本地 H 盘“检完即删”零残留工程证据

- 全部 **`799/799`** 项实操任务均经 `SafeTempWorkspace` 隔离运行于本地 H 盘临时目录（单集峰值 **`3,832.94 MiB`**），落盘回执后立即彻底清空并校验 `tmp_cleanup_ok=True`（失败数 **`0`**）；全程 H 盘可用空间最低值为 **`320.792 GB`**（远高于 30 GB 红线），最终独立复核确认临时目录残留为 **`[]`**。

## 12. 剩余 5 套 `paper_only`、排雷清单与可执行路线图

1. **剩余未打通 `paper_only`（5 套）**：`ecg:tianchi-hefei-ecg, eeg-other:mahnob_hci, emg:putemg_poznan, multimodal-psg-eog:ext:amigos, multimodal-psg-eog:ext:deap`（TLS 错证 / 子页 404 / 静默跳转主页）。已升级 7 套：`nmt_scalp_eeg`, `upf_bonn_eeg`, `synapse_deepbeat` (2026-12-14 重传 7 文件), `synapse_ummc_simband`, `kaggle_fors_emg` (`0.3182 GB`, `ODbL 1.0`), `cpsc-2020` (镜像 docstring), `bremen_emg_uka` (`open_registration`)。
2. **重大合规与工程排雷**：`ICENTIA11K` (`631k h`, NC)、`emg2pose`/`emg2qwerty` (NC)、`BDSP Neurotech EEG` (`212k h`, CC BY-NC 4.0)、`challenge-2018` (`266.6 GB`, `ODC-By` vs `CCAL 3.0` 冲突)、`swec_ethz_longterm` (`2,656 h`, 仅科研教学)、`OpenNeuro` 12 套 CC0 冲突、30 套 OpenNeuro 实测损毁库、73 套 BIDS 元数据打架库、3 套 BioSemi `INT24_MIN` 哨兵库、TUH `TUEG v2.0.2` 停发报告、`EEG-To-Text` 撤回警示（`arXiv:2405.06459`）。
3. **两周落地路径（Round 3 实操验真已前置完成）**：第 1–3 天提交 NSRR + PhysioNet/BDSP CITI（优先申请 `HEEDB v5.0`、`BDSP Neurotech EEG`、`MC-MED`、`MIMIC-IV-Note`），直接基于 v3.0 实测通过清单拉取 `679` 套可用 `open_direct` 种子集（优先 `81` 套脑–心实测 L4 与 `212` 套全量 L4，前置屏蔽 `30` 套损毁与 `13` 套阻断库）；第 4–7 天执行 `D4-03-3D` 硬件偏斜预筛与全量重采样压测；第 8–10 天跑 50M–300M 消融与真实 MFU；第 11–14 天定稿算力申请包。
