# EOG、多导睡眠监测（PSG）与真同步多模态生理信号公开数据集调研｜MultiBioSignal

> **核验日期：** 2026-12-22（UTC+8，对应实际 API/网页抓取时间戳 `2026-12-21T19:05:00Z`）  
> **方法铁律：** 全量基于官方页面、REST API（Zenodo / Figshare / Crossref）与 OpenNeuro 本地冻结证据只读核查；**零下载原始波形、零本地训练、零 LLM 记忆猜数**。每条记录的 `evidence_excerpt` 均由 `audit_multimodal.py` 机械校验为 `./cache/*.json` 的逐字子串；未在官方公开页披露的数值一律填 `null`（表内标「未披露」）；本轮未检视波形，**严禁将任何数据集标为 `L4_waveform_verified_sync`**。

## 0. 执行摘要（直接回答三大核心研究问题）

<!-- STATS: total=111 unique_intra=104 non_unique_intra=7 cross_track=28 strict_non_cross_unique=78 multimodal=105 single_modal=6 bh_count=44 bh_l3=36 diag_text=6 open_direct=62 open_registration=3 credentialed_dua=36 restricted_application=10 gb_uniq=7790.2981 gb_open_uniq=7790.2981 gb_non_cross=890.004 -->
- **总纳入条目：** **111 套**（其中轨内去重主源 **104 套**；镜像/子集/已下架迁移/跨轨引用 **7 套**已显式隔离防重计；另显式标注与 ECG/PPG/EMG/EEG-Other/OpenNeuro 存在跨轨重叠的条目 **28 套**；严格非跨轨唯一主源为 **78 套**）。
- **模态结构：** 多模态 **105 套** / 单模态 **6 套**；主模态分布：`PSG_Multimodal` **52**、`Multimodal_Autonomic` **46**、`EOG` **13**。
- **访问层级：** `open_direct`（零审批直下，43/43 PhysioNet `/files/` 实测 HTTP 200）**62 套**、`open_registration`（注册+在线 DUA，无需 CITI）**3 套**、`credentialed_dua`（需审批/CITI+DUA）**36 套**、`restricted_application`（逐案/PI 审批、官网迁址或原站下架）**10 套**。
- **同步证据梯级（最高仅到 L3，零 L4）：** `L3_shared_container_or_hardware_clock`（同文件/同硬件时钟）**68 套**、`L2_same_subject_or_session_name`（同被试/会话命名或多设备时间戳对齐）**34 套**、`L1_same_dataset_unlinked` **3 套**、`L0_single_modality` **6 套**。
- **规模下界（仅对公开页已披露值求和，缺失不补估）：** 轨内去重已披露存储 **7,790.30 GB**（55/104 套有值；恰与 `open_direct` 存储 **7,790.30 GB** 相等，系因 NSRR 全系与 PhysioNet DUA 队列均不在公开网页披露总容量）；扣除跨轨重叠后严格本轨新增存储下界为 **890.00 GB**（37/78 套有值）；轨内去重已披露被试合计 **143,577**（83/104 套，未跨队列人群去重）；已披露记录/检查合计 **198,945**（58/104 套）；已披露小时数 **2,281.4 h**（仅 5 套直接写明总小时数，绝不用平均时长外推）。
- **核心科学亮点：** 含 **EEG + ECG/PPG/BVP** 的真脑-心同步候选共 **44 套**（注：含已下架 `physionet:i-care`，现役可用 43 套），其中达 `L3`（同容器/硬件时钟）者 **36 套**！另 `has_diagnostic_text=true` 共 **6 条**（含库内自带诊断/影像/指南文本的 `nsrr:nchsdb` 560 万 EHR 及镜像 `physionet:nch-sleep`、`physionet:mc-med` 自由文本放射报告/分诊记录、`physionet:mghdb` Patient Guide，以及可经 `SUBJECT_ID` 关联独立受控临床库的 `physionet:mimic3wdb-matched` 与 `physionet:mimic4wdb`——后两者波形仓本身不含自由文本，`ppg-scout` 标 `False`，供 `master-synthesis` 统一口径）。

### 2026-12-22 实时核验抓出的关键纠偏（防踩坑！）
0. **重大下架警报 — PhysioNet `i-care/2.1/` 文件已移除！** 实测 `/content/i-care/2.1/` 页面明确写 *`The files for this project are no longer available.`*，`/files/i-care/2.1/` 返回 **HTTP 403**（其余 43/43 个 PhysioNet `open_direct` 数据集 `/files/` 均实测 **HTTP 200**）。现役迁移版为 BDSP **`bdsp:icare-v2`**（`https://bdsp.io/content/bdsp-icare/2.0/`，2026-07-29，**Credentialed Access**，完整 v2.0 共 **1,020 名患者** [`607 train / 107 val / 306 test`]；横幅 `36,117 paired EEG segments` 仅指训练划分，公开页头写 18 导双极 EEG、未明确列 ECG）。
1. **`DREAMT` v2.2.0（2026-06-02）并非 `open_direct`**：官网现标 `Restricted Access`（本表按与 `eeg-other` 统一口径归入 `open_registration`：免费注册+在线签 DUA，无 CITI）。
2. **新发现 NSRR `rasp` 大队列**：5 中心回顾性儿科临床 PSG（*Sleep* 2025 `10.1093/sleep/zsaf157`），总计 **1,637 晚**（BCH `150/150`、GEI `150/16,116` [~4 min 碎片分段]、NIH `415/415`、NYU `50/50`、TCH `872/1,058`，合计 `17,789` 原始 EDF；仅 BCH 达 `51–105` 导联）；`harmonized/`（`N=1,552` 对）仅含 `EEG/EOG/EMG`（无 ECG/呼吸）。其自动分期器系基于 `NCHSDB` **训练**，非官方声明站点重叠。
3. **NSRR `heartbeat` / `numom2b` / `bestair` / `riccadsa` / `pvdomics` 涉及 HSAT 家庭睡眠测试**（Embletta Gold 等：主要含 ECG + Pleth/PPG + 呼吸 + SpO2，无常规 EEG/EOG；**特例：`nsrr:riccadsa` 的 OSA 亚组 `AHI >= 5` 另做了整夜 Embla A10 全导 PSG [EEG/EOG/下颌肌电/ECG/呼吸/SpO2]**），绝不能不加区分混入全导联 PSG 数量！
4. **`challenge-2018` 存在许可证文本冲突**：侧边栏写 `ODC-By v1.0`，正文历史说明写 `CCAL 3.0`，且 1,985 人含约半数隐藏/无标签测试集，训练与商用前须复核。
5. **2026 年新上线高价值开放直下多模态**：`bidsleep-dataset` v1.0.1（2026-09，27.9 GB，47 人 253 夜 Dreem 2+Apple Watch）、`neuro-stress-resilience-hci` v1.0.0（2026-02，19.1 GB，35 人 EEG+fNIRS+EDA+BVP **含压力→恢复两轮范式**）、`multimodal-gait-dataset` v1.0.0（2026-04，6.5 GB，59 人 EEG+EMG+IMU+测力台）、`auricle` v1.0.1（2026-12，15.1 GB，含心衰队列）、`movers` v1.0.0（2026-12，13.3 GB，CC-BY-NC-SA）、`psg-ipa` v1.0.0（2026-01，2.6 GB）。
6. **外部链接纠偏（实测 HTTP 拦截）**：`K-EmoCon` 真实 Zenodo ID 为 `3931963`（非 `3775468`）；`MASS` 正确论文 DOI 为 `10.1111/jsr.12169`（现托管于 Borealis Dataverse）；`J!NS MEME Raw EOG` 真实 ID 为 `7852426`（10.38 GB）；`DOD-H/DOD-O` 已从废弃 AWS S3 迁移至 Zenodo `15900394`（58.06 GB MIT）；QMUL `DEAP`/`AMIGOS` 旧链接现重定向至学院首页；`MAHNOB /hci-tagging/` 返回 404（根域名 200）；检索结果中 `zenodo:4452140`（实为新冠心肌论文）与 `zenodo:14925766`（实为鱼类 FASTA）均已核伪剔除。

## 1. 分维度汇总统计（由 JSONL 自动重算）

### 1.1 按仓库 / 访问层级 / 主模态 / 原始度 / 同步证据梯级

| 统计维度 | 类别 | 条目数 |
| --- | --- | --- |
| 仓库分组 | `BDSP` | 1 |
| 仓库分组 | `Figshare` | 2 |
| 仓库分组 | `NSRR` | 35 |
| 仓库分组 | `Other_External` | 9 |
| 仓库分组 | `PhysioNet` | 50 |
| 仓库分组 | `Zenodo` | 14 |
| 访问层级 | `credentialed_dua` | 36 |
| 访问层级 | `open_direct` | 62 |
| 访问层级 | `open_registration` | 3 |
| 访问层级 | `restricted_application` | 10 |
| 主模态 | `EOG` | 13 |
| 主模态 | `Multimodal_Autonomic` | 46 |
| 主模态 | `PSG_Multimodal` | 52 |
| 原始/处理声明 | `derivative_declared` | 2 |
| 原始/处理声明 | `mixed` | 30 |
| 原始/处理声明 | `preprocessed_declared` | 4 |
| 原始/处理声明 | `raw_declared` | 74 |
| 原始/处理声明 | `unknown` | 1 |
| 同步证据梯级 | `L0_single_modality` | 6 |
| 同步证据梯级 | `L1_same_dataset_unlinked` | 3 |
| 同步证据梯级 | `L2_same_subject_or_session_name` | 34 |
| 同步证据梯级 | `L3_shared_container_or_hardware_clock` | 68 |
| 核验等级 | `api_tree_verified` | 17 |
| 核验等级 | `paper_only_needs_portal_check` | 3 |
| 核验等级 | `primary_page_verified` | 91 |

> **规模口径警示：** 上述 `storage_gb_declared` 中 **NSRR 全系 DUA 队列公开网页不披露总 GB/总小时数**，仅可在申请通过后通过 `nsrr` CLI 枚举文件表获得精确值；`n_subjects` 亦未跨队列去重（如 `SHHS`/`MESA`/`MrOS` 可能独立，但 `RASP` 分期器基于 `NCHSDB` 训练 [仍建议核查 5 中心独立性]、`MNC` 与 `STAGES`/`APOE`、`HMC` 与 `PSG-IPA`、`RAS` 与 `FLS` 均已标注需排查人群重叠）。

## 2. 脑-心真同步核心队列（服务「事件后脑-心恢复时差」假设）

满足 **同一人、同一时段、同时含 EEG 与 ECG/PPG/BVP** 的候选如下（按 `L3` 硬件时钟同容器优先）：

| ID | 名称 | 访问层级 | 同步级 | 关键模态 | 被试 / 记录 | 采样率 (Hz) | 事件/恢复相关性 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [physionet:vitaldb](https://physionet.org/content/vitaldb/1.0.0/) | VitalDB (High-Fidelity Surgical Multi-Paramete | `open_direct` | `L3` | EEG_BIS, ECG, PPG, ABP, Capnography_CO2 | 6,388 / 6,388 | 500 (waveforms); 1-7 s (nume | surgery_outcomes \| 60+_clinical_vars \| lab_results |
| [physionet:challenge-2018](https://physionet.org/content/challenge-2018/1.0.0/) | You Snooze You Win: PhysioNet/CinC Challenge 2 | `open_direct` | `L3` | EEG, EOG, EMG, ECG, Airflow, Resp_Effort | 1,985 / 1,985 | 200 (SaO2 resampled to 200) | sleep_stages \| sleep_arousal \| RERA |
| [physionet:hmc-sleep-staging](https://physionet.org/content/hmc-sleep-staging/1.1/) | Haaglanden Medisch Centrum Sleep Staging Datab | `open_direct` | `L3` | EEG, EOG, EMG, ECG | 151 / 151 | 256 | sleep_stages_AASM \| heterogeneous_sleep_disorders |
| [ext:isruc-sleep](https://sleeptight.isr.uc.pt/) | ISRUC-Sleep Dataset (Cohorts I, II, III) | `open_direct` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 118 / 126 | 未披露 | sleep_stages_2_scorers \| sleep_disorders_vs_healthy |
| [physionet:capslpdb](https://physionet.org/content/capslpdb/1.0.0/) | CAP Sleep Database | `open_direct` | `L3` | EEG, EOG, EMG, ECG, Airflow, Resp_Effort | 108 / 108 | 未披露 | CAP_microstructure \| sleep_stages \| NFLE_40 |
| [zenodo:15900394:dod-o](https://zenodo.org/records/15900394) | Dreem Open Dataset — OSA (DOD-O) | `open_direct` | `L3` | EEG, EOG, EMG, ECG | 55 / 55 | 未披露 | sleep_stages_5_scorers_consensus \| OSA |
| [physionet:ucddb](https://physionet.org/content/ucddb/1.0.0/) | St. Vincent's UCD Sleep Apnea Database (UCDDB) | `open_direct` | `L3` | EEG, EOG, EMG, ECG_3ch_Holter, SpO2, Airflow | 25 / 25 | 未披露 | OSA \| sleep_apnea \| sleep_stages |
| [zenodo:15900394:dod-h](https://zenodo.org/records/15900394) | Dreem Open Dataset — Healthy (DOD-H) | `open_direct` | `L3` | EEG, EOG, EMG, ECG | 25 / 25 | 未披露 | sleep_stages_5_scorers_consensus \| healthy |
| [physionet:psg-ipa](https://physionet.org/content/psg-ipa/1.0.0/) | PSG-IPA: PolySomnoGraphic Inter-scorer Perform | `open_direct` | `L3` | EEG, EOG, EMG, ECG | 20 / 20 | EEG/EOG/chin_EMG 256; leg_EM | multi_expert_sleep_scoring \| inter_scorer_reliability |
| [physionet:slpdb](https://physionet.org/content/slpdb/1.0.0/) | MIT-BIH Polysomnographic Database (SLPDB) | `open_direct` | `L3` | EEG, ECG, ABP, Resp_Effort | 16 / 18 | 250 | OSA \| sleep_stages \| QRS_annotations |
| [physionet:shhpsgdb](https://physionet.org/content/shhpsgdb/1.0.0/) | Sleep Heart Health Study PSG Database (PhysioN | `open_direct` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 未披露 / 未披露 | EEG/EMG/ECG 125; EOG 50; Res | SDB \| CVD_risk \| sleep_stages (镜像/子集) |
| [nsrr:shhs](https://sleepdata.org/datasets/shhs) | Sleep Heart Health Study (SHHS) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 5,804 / 8,444 | EEG/EMG 125; EOG 50; ECG 125 | OSA \| AHI \| sleep_stages |
| [nsrr:nchsdb](https://sleepdata.org/datasets/nchsdb) | NCH Sleep DataBank (Nationwide Children's Hosp | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 3,673 / 3,984 | 未披露 | pediatric_PSG \| sleep_stages \| EHR_diagnoses |
| [physionet:nch-sleep](https://physionet.org/content/nch-sleep/3.1.0/) | NCH Sleep DataBank (PhysioNet Mirror) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 3,673 / 3,984 | 未披露 | pediatric_PSG \| EHR_5.6M_records \| tech_notes (镜像/子集) |
| [nsrr:mros](https://sleepdata.org/datasets/mros) | MrOS Sleep Study | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 2,911 / 3,933 | 未披露 | sleep_stages \| OSA \| falls |
| [nsrr:mesa](https://sleepdata.org/datasets/mesa) | Multi-Ethnic Study of Atherosclerosis (MESA Sl | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, PPG_Pleth, SpO2 | 2,237 / 未披露 | EEG/EOG/Chin_EMG/ECG 256; Le | sleep_stages \| OSA \| subclinical_CVD |
| [nsrr:stages](https://sleepdata.org/datasets/stages) | Stanford Technology Analytics and Genomics in  | `credentialed_dua` | `L3` | EEG, EMG, ECG, Airflow, Resp_Effort, Position | 1,500 / 未披露 | 未披露 | sleep_disorders \| OSA \| ASQ_medical_history |
| [nsrr:wsc](https://sleepdata.org/datasets/wsc) | Wisconsin Sleep Cohort (WSC) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 1,500 / 未披露 | 未披露 | OSA \| CVD \| metabolic_dysfunction |
| [nsrr:chat](https://sleepdata.org/datasets/chat) | Childhood Adenotonsillectomy Trial (CHAT) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, PPG_Pleth, SpO2 | 1,232 / 未披露 | >=200 (EEG/EOG min 200 Hz) | pediatric_OSA \| adenotonsillectomy_RCT \| neurocognitive |
| [nsrr:cfs](https://sleepdata.org/datasets/cfs) | Cleveland Family Study (CFS Visit 5) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 735 / 735 | EEG/EOG 128; ECG/Chin_EMG 25 | OSA \| familial_aggregation \| obesity |
| [nsrr:haassa](https://sleepdata.org/datasets/haassa) | Honolulu-Asia Aging Study of Sleep Apnea (HAAS | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 718 / 718 | EEG/EMG 125; ECG 250; EOG 50 | SDB \| Alzheimers_disease \| dementia |
| [nsrr:apoe](https://sleepdata.org/datasets/apoe) | Sleep Disordered Breathing, ApoE and Lipid Met | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 712 / 712 | EEG 256; EOG 256 (page also  | OSA \| ApoE_e4_genotype \| lipid_panel |
| [physionet:i-care](https://physionet.org/content/i-care/2.1/) | I-CARE v2.1 (PhysioNet — REMOVED, Migrated to  | `restricted_application` | `L3` | EEG, ECG | 607 / 80,809 | 未披露 | cardiac_arrest_coma \| CPC_neurological_outcome \| TTM (镜像/子集) |
| [nsrr:ccshs](https://sleepdata.org/datasets/ccshs) | Cleveland Children's Sleep and Health Study (C | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 517 / 517 | EEG/EOG 128; ECG 256; Abdo/T | pediatric_sleep \| BP \| spirometry |
| [nsrr:sof](https://sleepdata.org/datasets/sof) | Study of Osteoporotic Fractures (SOF Visit 8 S | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 461 / 461 | EEG/EOG/Chin_EMG 128; ECG1/2 | aging \| fractures \| breast_cancer |
| [nsrr:homepap](https://sleepdata.org/datasets/homepap) | Home Positive Airway Pressure (HomePAP) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, PPG_Pleth, SpO2 | 373 / 未披露 | EEG/EOG/Chin_EMG 200; ECG1-3 | OSA \| CPAP_RCT \| sleep_stages |
| [nsrr:naps](https://sleepdata.org/datasets/naps) | North American Prodromal Synucleinopathy Conso | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, Airflow, Pulse | 360 / 未披露 | 200-500 (recommended 500 Hz) | RBD \| prodromal_Parkinsons \| DLB |
| [borealis:mass](https://borealisdata.ca/dataverse/mass) | Montreal Archive of Sleep Studies (MASS Cohort | `restricted_application` | `L3` | EEG, EOG, EMG, ECG | 200 / 200 | 未披露 | sleep_stages \| spindles_microstructure \| healthy_adults |
| [physionet:cps-dataset-sleep](https://physionet.org/content/cps-dataset-sleep/1.0.0/) | Comprehensive Polysomnography (CPS) Dataset | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, PPG_PulseWave, SpO2 | 113 / 113 | 256 (upsampled in WFDB) | sleep_related_arousals \| 81_event_types \| pulse_wave_analysis |
| [physionet:dreamt](https://physionet.org/content/dreamt/2.2.0/) | DREAMT: Real-time Sleep Stage Estimation (Wear | `open_registration` | `L3` | EEG, EOG, EMG, ECG, PPG_BVP, EDA | 100 / 100 | orig PSG 200, E4 BVP 64 / AC | sleep_stages \| OSA \| obesity |
| [nsrr:dnspn](https://sleepdata.org/datasets/dnspn) | Disrupted Nighttime Sleep in Pediatric Narcole | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, Airflow, Pulse | 55 / 未披露 | 200 | pediatric_narcolepsy_NT1 \| sleep_spindles \| memory_consolidation |
| [nsrr:abc](https://sleepdata.org/datasets/abc) | Apnea, Bariatric Surgery, and CPAP (ABC) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, PPG_Pleth, SpO2 | 49 / 未披露 | EEG/EOG/ECG 256 | severe_OSA \| class_II_obesity \| bariatric_surgery_vs_CPAP |
| [nsrr:isaps](https://sleepdata.org/datasets/isaps) | Intern Sleep and Patient Safety (ISAPS) | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG | 34 / 未披露 | EEG/EMG/ECG 256; EOG 128 | shift_work \| attentional_failure \| fatigue |
| [nsrr:fdcsr](https://sleepdata.org/datasets/fdcsr) | Forced Desynchrony with and without Chronic Sl | `restricted_application` | `L3` | EEG, EOG, EMG, ECG, Core_Body_Temp, Actigraphy | 28 / 未披露 | 未披露 | circadian_phase \| sleep_restriction \| PVT |
| [nsrr:pats](https://sleepdata.org/datasets/pats) | Pediatric Adenotonsillectomy Trial of Snoring  | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 未披露 / 未披露 | 未披露 | pediatric_snoring \| mild_SDB \| asthma |
| [nsrr:mnc](https://sleepdata.org/datasets/mnc) | Mignot Nature Communications (MNC) Sleep Cohor | `credentialed_dua` | `L3` | EEG, EOG, EMG, ECG, SpO2, Airflow | 未披露 / 3,000 | EEG/EOG/EMG 128; ECG 200-256 | narcolepsy_T1N \| hypnodensity \| sleep_stages |
| [physionet:neuro-stress-resilience-hci](https://physionet.org/content/neuro-stress-resilience-hci/1.0.0/) | Neurophysiological Dataset of Stress Resilienc | `open_direct` | `L2` | EEG, fNIRS, EDA, BVP_PPG, IBI, HR | 35 / 未披露 | EEG 250 (32 ch); fNIRS 50 (p | stress_resilience \| Recovery_1 \| Recovery_2 |
| [physionet:consumer-grade-wearables](https://physionet.org/content/consumer-grade-wearables/1.0.0/) | CogWear: Consumer-Grade Wearables Cognitive Ef | `open_direct` | `L2` | EEG_MuseS, BVP_PPG, EDA, TEMP, ACC | 24 / 未披露 | E4 BVP 64, EDA/TEMP 4; GW4 2 | cognitive_effort \| Stroop \| baseline |
| [physionet:brain-wearable-monitoring](https://physionet.org/content/brain-wearable-monitoring/1.0.0/) | Regulation of Brain Cognitive States w/ Wearab | `open_direct` | `L2` | EEG_Muse, BVP_PPG, EDA, TEMP, ACC | 20 / 未披露 | EEG 256 (Muse) | n_back_working_memory \| arousal_regulation |
| [nsrr:msp](https://sleepdata.org/datasets/msp) | Maternal Sleep in Pregnancy and the Fetus (MSP | `credentialed_dua` | `L2` | EEG, EOG, EMG, ECG_maternal, ECG_fetal, SpO2 | 106 / 106 | 未披露 | pregnancy \| obesity \| SDB |
| [zenodo:546113](https://zenodo.org/records/546113) | DREAMER: Wireless EEG & ECG Emotion Database | `restricted_application` | `L2` | EEG, ECG | 23 / 未披露 | 未披露 | valence \| arousal \| dominance |
| [ext:deap](https://doi.org/10.1109/T-AFFC.2011.15) | DEAP: Database for Emotion Analysis using Phys | `restricted_application` | `L1` | EEG, EOG, EMG, GSR_EDA, PPG_Pleth, Resp | 未披露 / 未披露 | 未披露 | valence \| arousal \| dominance |
| [ext:amigos](https://doi.org/10.1109/TAFFC.2018.2884461) | AMIGOS: Affect, Personality and Mood Research  | `restricted_application` | `L1` | EEG, ECG, GSR_EDA, Video | 未披露 / 未披露 | 未披露 | affect \| personality \| mood |
| [ext:mped](https://github.com/tengfei000/mped) | MPED: Multi-Modal Physiological Emotion Databa | `restricted_application` | `L2` | EEG, GSR_EDA, Resp, ECG | 未披露 / 未披露 | 未披露 | resting \| neutral \| joy |

**第一阶段最优先验证路线建议：**
1. **立即可跑（零审批 `open_direct`）：** `physionet:challenge-2018`（1,985 人全导联 PSG，含微觉醒 RERA/呼吸暂停事件标注——天然检验事件后脑电与心率恢复时差！）、`physionet:capslpdb`（108 例含 CAP 周期交替模式与癫痫/RBD/PLM）、`physionet:hmc-sleep-staging`（151 例 256 Hz）、`physionet:ucddb`（25 例 PSG+3 导 Holter）、`zenodo:15900394` DOD-H/DOD-O（80 例 5 专家标注，MIT）、以及 **`physionet:neuro-stress-resilience-hci`**（2026-02 新发，自带 Stress 1→Recovery 1→Stress 2→Recovery 2 受控恢复段！）。注：`physionet:i-care/2.1/` 文件已移除，勿列入直下计划，需改走 BDSP `bdsp:icare-v2`（Credentialed Access）。
2. **DUA 批下后放大规模（主战场）：** `nsrr:shhs`（8,444 晚，双次随访）、`nsrr:mros`（3,933 晚）、`nsrr:nchsdb`（3,984 晚+560 万 EHR）、`nsrr:mesa`（2,237 人，同时含 EEG+EOG+EMG+ECG+Pleth！）、`nsrr:mnc`（~3,000 晚）、`nsrr:stages`（1,500 人，商用亦许可）、`nsrr:wsc`（1,500 人纵向）、`nsrr:chat`（1,232+ 基线儿童）、`nsrr:cfs`（735 例）、`nsrr:apoe`（712 例）。

## 3. 缺模态鲁棒性评估核心队列（服务缺模态评估需求）

评估「完整多模态训练 → 推理时随机/结构化遮蔽某一路信号」需要 **通道完备且临床/穿戴互补** 的真同步数据集：
- **院内/居家全通道 PSG（可逐路遮蔽 EEG / EOG / EMG / ECG / PPG / Resp / SpO2）：** `nsrr:mesa`（**7 类信号齐备**：EEG+EOG+EMG+ECG+Pleth/PPG+Resp+SpO2）、`nsrr:chat`、`nsrr:homepap`、`nsrr:abc`、`nsrr:mnc`（含 ETCO2）、`physionet:challenge-2018`（1,985 例 13 导 `open_direct`）、`physionet:cps-dataset-sleep`（最多 36 原始+23 衍生通道，81 类事件）。
- **临床金标准 ↔ 消费级可穿戴双端跨设备对齐（检验极度缺模态退化）：** `physionet:dreamt` v2.2.0（**100 例 Empatica E4 + 临床 PSG 时间对齐**，64/100 Hz，Restricted DUA）、`physionet:bidsleep-dataset`（47 人 253 夜 Dreem 2 + Apple Watch，`open_direct`）、`physionet:sleep-accel`（31 人 Apple Watch + PSG 标签，`open_direct`）、`uci:wesad`（胸带 RespiBAN 700 Hz + 手腕 E4，交叉引用 `ppg-scout`）、`openneuro:ds005555` BOAS（临床 PSG + 可穿戴头带双采，交叉引用 `openneuro-eeg`）。
- **临床多参数重症监护（缺某波形仍保 EHR/其余流）：** `physionet:vitaldb`（6,388 例手术，BIS+ECG+PPG+ABP+CO2+化验，`open_direct`）、`physionet:mc-med`（118,385 次急诊，ECG+PPG+Resp+EHR，DUA）、`physionet:mimic3wdb-matched`（10,282 人，2.4 TB `open_direct` 波形+可配对 MIMIC-III EHR）。

## 4. 临床共病、心血管/代谢/糖尿病、死亡率与诊断文本清单（服务下游临床发现需求）

| 研究目标 | 代表队列（ID 与实测链接） | 关键临床结局 / 标签 | 访问与备注 |
| --- | --- | --- | --- |
| **心血管事件 / 卒中 / 死亡率** | [nsrr:shhs](https://sleepdata.org/datasets/shhs), [nsrr:mesa](https://sleepdata.org/datasets/mesa), [nsrr:mros](https://sleepdata.org/datasets/mros), [nsrr:sof](https://sleepdata.org/datasets/sof), [nsrr:wsc](https://sleepdata.org/datasets/wsc), [nsrr:riccadsa](https://sleepdata.org/datasets/riccadsa), [nsrr:lofthf](https://sleepdata.org/datasets/lofthf) | 冠心病(CHD)、卒中、全因/心血管死亡率、亚临床动脉硬化、心梗、再血管化、HFrEF 住院 | 均为 NSRR `credentialed_dua`；`heartbeat` 为 HSAT 无常规 EEG；`riccadsa` 全员 HSAT 且 OSA 亚组（AHI≥5）另含 Embla A10 全导 PSG |
| **糖尿病 / 血糖波动 / 代谢** | [physionet:big-ideas-glycemic-wearable](https://physionet.org/content/big-ideas-glycemic-wearable/1.1.3/), [nsrr:msp](https://sleepdata.org/datasets/msp), [nsrr:apoe](https://sleepdata.org/datasets/apoe), [nsrr:wsc](https://sleepdata.org/datasets/wsc), [nsrr:chat](https://sleepdata.org/datasets/chat), [nsrr:bestair](https://sleepdata.org/datasets/bestair) | Dexcom G6 CGM 间质血糖+HbA1c（糖尿病前期）、妊娠/既往高血压与糖尿病、ApoE ε4 与血脂(LDL/HDL/甘油三酯)、代谢功能障碍 | `big-ideas` `open_direct` 34.1 GB（与 `ppg-scout` 重叠，勿重计） |
| **神经退行 / 痴呆 / 发作性睡病 / 昏迷** | [nsrr:naps](https://sleepdata.org/datasets/naps), [nsrr:haassa](https://sleepdata.org/datasets/haassa), [nsrr:mnc](https://sleepdata.org/datasets/mnc), [nsrr:dnspn](https://sleepdata.org/datasets/dnspn), [bdsp:icare-v2](https://bdsp.io/content/bdsp-icare/2.0/)（替代已下架 [physionet:i-care](https://physionet.org/content/i-care/2.1/)）, [physionet:cves](https://physionet.org/content/cves/1.0.0/), [physionet:capslpdb](https://physionet.org/content/capslpdb/1.0.0/) | RBD 前驱突触核蛋白病(PD/DLB/MSA)、AD/痴呆、T1N 发作性睡病、心脏骤停昏迷 CPC 预后、缺血性卒中、NFLE 癫痫 | `cves`/`capslpdb` 为 `open_direct`；`physionet:i-care/2.1/` 已下架移除，迁移版 `bdsp:icare-v2` 为 `credentialed_dua`（公开头仅确证 EEG） |
| **含诊断文本 / 病历报告链接** | [nsrr:nchsdb](https://sleepdata.org/datasets/nchsdb)（镜像 `physionet:nch-sleep`）, [physionet:mc-med](https://physionet.org/content/mc-med/1.0.1/), [physionet:mghdb](https://physionet.org/content/mghdb/1.0.0/), [physionet:mimic3wdb-matched](https://physionet.org/content/mimic3wdb-matched/1.0/), [physionet:mimic4wdb](https://physionet.org/content/mimic4wdb/0.1.0/) | NCH 含 560 万条 EHR 记录+技师异常描述；MC-MED 含自由文本放射学报告与分诊记录（70,545 人 / 118,385 次就诊，其中 83,623 次含波形）；MGHDB 含 Patient Guide 诊断/ECG 判读；MIMIC 波形配对可经 `SUBJECT_ID` 关联独立受控临床库 ICD/出院小结 | 共 6 条（5 主源+1 镜像）标 `has_diagnostic_text=true`；注 `mimic3wdb-matched`/`mimic4wdb` 波形仓本身不含文本（`ppg-scout` 标 `False`），待 `master-synthesis` 统一口径 |

## 5. 获取周期与许可证合规清单（`open_direct` vs DUA）

| 通道 | 代表数据集 | 所需步骤与周期说明 | 重要许可红线 |
| --- | --- | --- | --- |
| **`open_direct`（立即可用）** | PhysioNet Open Access 多数集（`challenge-2018`, `vitaldb`, `mimic3wdb`, `capslpdb`, `hmc-sleep-staging`, `sleep-edfx`, `bidsleep-dataset`, `neuro-stress-resilience-hci` 等，43/43 实测 `/files/` HTTP 200）、Zenodo `15900394`/`7852426`/`4002038`/`4501988`/`Eye-BCI`、Figshare `CASE`/`WAY-EEG-GAL`、ISRUC | 无需人工审批，可直接通过 HTTPS / AWS S3 / `nsrr`（仅 `coxfell2020`, `sleepaccel`）下载 | **非商用警示：** `movers`, `eeg-eye-gaze-data`, `eeg-eye-gaze-for-fls-tasks`, `wearable-exercise-frailty` 为 `CC-BY-NC-SA 4.0`；**许可冲突：** `challenge-2018` 侧边栏 `ODC-By v1.0` vs 正文 `CCAL 3.0`；`propofol-anesthesia-dynamics` 与 `sleep-dep-hemo-cog`（未纳入本表 111 套）标 Open Access 但挂 `Contributor Review Health Data License 1.5.0`；注：`physionet:i-care/2.1/` 已下架移除！ |
| **`open_registration`（注册+在线签 DUA，无 CITI）** | PhysioNet 页面标 `"Restricted Access"` 的 3 套：`physionet:dreamt` v2.2.0、`physionet:multimodal-surgery-anesthesia`、`physionet:virtual-reality-piloting` | 免费账号 + 在线签 Restricted Health Data DUA 1.5.0（无需 CITI 审查，与 `eeg-other` 赛道口径统一） | 注意：`dreamt` v2.2.0 并非 `open_direct`！ |
| **`credentialed_dua`（免费但需审批/CITI）** | **NSRR 全系 32 套人体队列**（含 `shhs`, `mesa`, `mros`, `nchsdb`, `rasp`, `mnc`, `stages`, `wsc` 等）、BDSP `bdsp:icare-v2` 及 PhysioNet `mc-med`, `cps-dataset-sleep`, `nch-sleep` | NSRR 需免费注册账号并提交项目用途签 DUA（`sleepdata.org` 首页 2026-12-18 公告确认下载服务已恢复）；PhysioNet/BDSP Credentialed 需 CITI 伦理培训证书 + 签 DUA | **非商用限制红线：** `nsrr:cfs`、`nsrr:nchsdb`、`nsrr:disecad`、`nsrr:luna-grins` 明确 **仅限非商用（non-commercial use only）**；**`nsrr:stages` 明确允许商用与非商用**；`nsrr:luna-grins` **`/v2` 为刻意注入损坏数据的教学集，研究训练只能用 `/v1`！** |
| **`restricted_application`（逐案/PI 审批或失效/迁址）** | `nsrr:fdcsr`（需 Dr. Klerman 预审批问卷）、`borealis:mass`（机构注册+伦理/DUA）、`zenodo:546113` DREAMER、`zenodo:3931963` K-EmoCon、`ext:mped`、`ext:seed-vig`、`ext:deap`/`amigos`/`mahnob-hci` 及已下架 `physionet:i-care` | 周期不定且受门户状态影响；`DEAP`/`AMIGOS` 旧 QMUL 网址实测已重定向，`MAHNOB /hci-tagging/` 实测 404 | 切勿将此类设为第一阶段关键路径依赖 |

## 6. 跨赛道去重总表（严格对接 OpenNeuro / ECG / PPG / EMG / EEG-Other）

### 6.1 轨内镜像与子集（严禁相加）
- `nsrr:nchsdb` ↔ `physionet:nch-sleep`（**完全镜像**，3,984 研究 / 3,673 儿童，*Scientific Data* 2022 确认双库发布）。
- `nsrr:shhs` ⊃ `physionet:shhpsgdb`（93.6 MB 早期子集）。
- `physionet:sleep-accel` ↔ `nsrr:sleepaccel`（**完全镜像**，31 人 Apple Watch+PSG 标签）。
- `physionet:sleep-edfx` ⊃ `physionet:sleep-edf`（2002 早期子集）。
- `physionet:mimic3wdb`（6.7 TB）⊃ `physionet:mimic3wdb-matched`（2.4 TB）；`physionet:slpdb` ⊃ `physionet:santa-fe`（573 KB，仅 `slp60`）。
- `physionet:vitaldb` ↔ `vitaldb.net`（同一队列镜像）；`PulseDB`（`ppg-scout`）派生自 `MIMIC-III + VitalDB`。
- **同院/同源重叠待核对：** `nsrr:rasp`（1,637 晚 / 17,789 原始 EDF，GEI 150 人拆分出 16,116 段碎片；分期器系基于 `NCHSDB` 训练，仍建议核查站点独立性）、`nsrr:mnc`（含 `ssc`）↔ `nsrr:stages`/`nsrr:apoe`、`physionet:hmc-sleep-staging` ↔ `physionet:psg-ipa`（HMC-IPA）、`physionet:eeg-eye-gaze-data` ↔ `physionet:eeg-eye-gaze-for-fls-tasks`（均来自 Roswell Park 25 人团队，任务不同）。

### 6.2 与 `openneuro-eeg`（冻结 488 套）交叉引用（只读核查 `historical-interim-stage.json`，冻结于 `2026-12-21T15:50:30+00:00`）

以下 OpenNeuro 数据集由 `openneuro-eeg` / `openneuro-pairing` 赛道统一计入，**本表仅作跨赛道关联索引，严禁重复计入主汇总！**

- **同文件同时检出 EOG + ECG + EMG（共 8 套，其中连续非冲突 2 套为 `ds004024` 与 `ds004279`）：**
  - [ds003458@1.1.0](https://openneuro.org/datasets/ds003458/versions/1.1.0)：EEG: Three armed bandit gambling task（sub=23, main=23, sfn=0, 5.06 GB, CC0）
  - [ds003574@1.0.2](https://openneuro.org/datasets/ds003574/versions/1.0.2)：Reward biases spontaneous neural reactivation during sleep（sub=18, main=18, sfn=0, 7.48 GB, CC0）
  - [ds004024@1.0.1](https://openneuro.org/datasets/ds004024/versions/1.0.1)：TMS-EEG-MRI-fMRI-DWI data on paired associative stimulation and c（sub=13, main=497, sfn=497, 1083.04 GB, CC0）
  - [ds004279@1.1.2](https://openneuro.org/datasets/ds004279/versions/1.1.2)：Large Spanish EEG （sub=56, main=60, sfn=60, 27.08 GB, CC0）
  - [ds005113@1.0.0](https://openneuro.org/datasets/ds005113/versions/1.0.0)：EEG: Flankers with varying luminance（sub=21, main=21, sfn=0, 2.95 GB, CC0）
  - [ds005207@1.0.0](https://openneuro.org/datasets/ds005207/versions/1.0.0)：Surrey cEEGrid sleep data set（sub=20, main=39, sfn=20, 30.63 GB, CC0）
  - [ds006576@1.0.5](https://openneuro.org/datasets/ds006576/versions/1.0.5)：The role of REM sleep in neural differentiation of memories in th（sub=67, main=67, sfn=67, 59.61 GB, CC0）
  - [ds009189@1.0.0](https://openneuro.org/datasets/ds009189/versions/1.0.0)：EEG: Pavlovian Go/NoGo Reinforcement Learning（sub=34, main=34, sfn=0, 9.16 GB, CC0）
- **含独立 `*_physio.tsv[.gz]` 文件（共 18 套，详见 `@openneuro-auditor` #10 关于 `ds005540` Unix Epoch 绝对时间戳与 `ds007169/7262` `ecg/` 警告）：** 代表多模态重点项包括 `ds008302@1.0.4`（124 人 EEG+PPG+ECG+眼动，209.3 GB，CC0）、`ds005540@1.0.7` EmoEEG-MC（59 人 EEG+GSR+PPG，50.6 GB）、`ds007554@1.0.0`（30 人 EEG+fNIRS+ECG）、`ds005185@1.0.2` EESM19（20 人耳道睡眠 EEG+EOG+EMG+体动，275.6 GB）、`ds007169/ds007262`（18 人 EEG+`ecg/`）、`ds006374`/`ds006768`/`ds008257`（眼动）。
- **OpenNeuro 睡眠/PSG 重点项（交叉索引，不含小鼠 `ds006366`）：** `ds005555@1.1.3` **BOAS**（128 sub / 256 EDF / 35.91 GB，已单列为跨轨引用行防重计）、`ds003768@1.0.13`（33 人同时 EEG-fMRI 睡眠含 ECG+EOG，70.1 GB）、`ds005127@2.0.3`（16 人睡眠含 ECG+EMG，418.4 GB）、`ds005207@1.0.0`（20 人 cEEGrid 睡眠含 ECG+EMG+EOG，30.6 GB）、`ds006576@1.0.5`（67 人 REM 睡眠含 EOG+ECG+EMG，59.6 GB）、`ds007181@1.0.1`（59 人带状疱疹 PSG/EEG+EMG+EOG+MRI，22.3 GB）。
- **OpenNeuro 其他物理模态文件（`emg`/`nirs`/`motion`/`meg`/`ieeg`，共 13 套）：** 重点如 `ds005873@1.1.0` SeizeIT2（125 人，2,804 个 `emg` 文件！）、`ds004514@1.1.2`（EEG+fNIRS 同步声明）。

### 6.3 与 `ecg` / `ppg` / `emg` / `eeg-other` 赛道重叠清单

- **轨内/跨轨同时重叠说明：** `physionet:mimic3wdb-matched` 与 `openneuro:ds005555` 同时属于「轨内非唯一（7 套）」与「跨轨重叠（28 套）」，故 `104 - 28 + 2 = 78`（严格非跨轨唯一主源）。
凡 `overlap_or_dedup_notes` 以 `CROSS-TRACK_OVERLAP:` 或 `CROSS-TRACK_DUPLICATE_WITH:` 开头的条目（共 **28 套**）均已在 JSONL/TSV 中机械打标，供二阶段总表一键去重：`vitaldb`, `mimic3wdb`, `mimic3wdb-matched`, `mimic4wdb`, `mc-med`, `mghdb`, `autonomic-aging-cardiovascular`, `dreamt`, `big-ideas-glycemic-wearable`, `pulse-transit-time-ppg`, `auricle`, `finger-pip-database`, `scientisst-move-biosignals`, `wearable-device-dataset`, `brain-wearable-monitoring`, `consumer-grade-wearables`, `multimodal-gait-dataset`, `motion-artifact`, `qol-stress`, `wearable-exercise-frailty`, `bdsp:icare-v2`, `deap`, `mahnob-hci`, `amigos`, `seed-vig`, `wesad`, `way-eeg-gal`, `openneuro:ds005555`。

> **单位说明：** `storage_gb_declared` 汇总中 PhysioNet 页面标称值多为二进制/展示近似 `GB/TB`、Zenodo 与 Figshare 由 REST API 精确字节 `/1e9`（十进制 GB）计算；严禁将未披露值（`null`）视作 0。

## 7. 已核查并显式排除 / 纠偏清单（防误入与反幻觉留痕）

### 7.1 NSRR 官网全量 55 套中的排除项（35 套纳入 + 10 套非人类 + 10 套非 PSG = 55）
**非人类实验动物队列（10 套，严禁混入人体基座模型训练总量）：**
- `cmmw` (C57BL6/J Mouse Morphine Withdrawal) — **小鼠**
- `gulledge-2025` (Gulledge 2025 (Sprague Dawley rats oxycodone withdrawal)) — **大鼠**
- `lhcamkiia` (Pharmacogenetic Stimulation of Lateral Hypothalamic CaMKIIɑ Neurons) — **小鼠**
- `mecp2zz` (Sleep Phenotyping in a Mouse Model of Rett Syndrome) — **小鼠**
- `medina-2022` (Medina 2022 (Shank3e21-/- autism mice)) — **小鼠**
- `nop-nhp` (Efficacy Assessment of NOP Agonists in Non-Human Primates) — **食蟹猴(NHP)**
- `shank3zz` (Shank3 Modulates Sex Specific Sleep Architecture) — **小鼠**
- `taar1` (TAAR1 Partial Agonism (C57BL/6J mice)) — **小鼠**
- `taar2-9-knockout-mice` (TAAR2-9 Knockout (KO) Mice) — **小鼠**
- `toien-2025` (Toien 2025 (Ursus americanus hibernating black bears)) — **美洲黑熊**

**非 PSG / 问卷 / 体动 / 教学示例（10 套）：**
- `answers` (ANSWERS) — 971 名本科生睡眠与心理问卷，无生理波形
- `ffcws` (FFCWS Sleep Sub-Study) — 923 名青少年腕表体动记录 + 日记，无 PSG/EEG/ECG
- `learn` (Learn) — 3 例随机化教学示例文件
- `oya` (One Year of Actigraphy) — 1 名 62 岁男性 1 年体动 CSV
- `pimecfs` (PI-ME/CFS (NIH)) — 38 例临床/问卷表格 CSV（公开目录未列 polysomnography/EDF）
- `sandd` (SandD) — 青少年饮酒与昼夜节律研究，公开目录仅 datasets/original 表格/体动
- `shine` (Rise & SHINE) — 婴幼儿腕/踝体动记录（actigraphy）
- `snapshot` (SNAPSHOT) — 323 名大学生可穿戴/手机行为与 DLMO，公开目录无 PSG/EDF
- `urbanpoor` (Urban Poor in India) — 经济学随机对照试验复现包 ZIP，无 PSG
- `wumod` (WUMOD) — 孕妇腕表体动记录（actigraphy）

### 7.2 PhysioNet 及外部检索误命中 / 纠偏项
- **`physionet:eye-tracking-ecg` / `physionet:mimic-eye-multimodal-datasets`**：实为**医生阅片时的眼动轨迹**（看 12 导联 ECG 图片/胸片），非同一被试同步生理信号，已排除！
- **`physionet:apnea-ecg`**（70 例纯单导 ECG 睡眠呼吸暂停，归 `ecg-scout`）与 **`physionet:santa-fe`**（573 KB，派生自 `slpdb/slp60`，防重计）。
- **`physionet:target-map`**（2026-10，24 例神经重症 TCD+ABP+ECG，Restricted Access；核验时发现其官网 `Data Description` 误留助手草稿文本 `Anthropic Claude 4.5 Haiku Thoughts`，暂不入核心计数表）。
- **假/失效 Zenodo ID 纠偏：** `zenodo:4452140` 实为新冠心肌蛋白论文数据集（非 EEGlass）；`zenodo:14925766` 实为鱼类基因组 FASTA（非 Eye-BCI）；`zenodo:3775468` 非 K-EmoCon（真实 ID 为 `zenodo:3931963`）；`zenodo:2532900` 与 `zenodo:11190930` 实测超时未响应，不入已核实计数表。

## 8. 全部 111 套已核验数据集总表（含可点击官方链接）

| dataset_id | 名称 | 仓库 | 主模态 | 访问层级 | 同步级 | 被试 / 记录 | GB (声明) | 许可 / 冲突说明 | 去重标签 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [nsrr:shhs](https://sleepdata.org/datasets/shhs) | Sleep Heart Health Study (SHHS) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 5,804 / 8,444 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:mesa](https://sleepdata.org/datasets/mesa) | Multi-Ethnic Study of Atherosclerosis (MESA  | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 2,237 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:mros](https://sleepdata.org/datasets/mros) | MrOS Sleep Study | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 2,911 / 3,933 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:cfs](https://sleepdata.org/datasets/cfs) | Cleveland Family Study (CFS Visit 5) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 735 / 735 | 未披露 | NSRR DUA (non-commercial use only) | 唯一主源 |
| [nsrr:chat](https://sleepdata.org/datasets/chat) | Childhood Adenotonsillectomy Trial (CHAT) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 1,232 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:ccshs](https://sleepdata.org/datasets/ccshs) | Cleveland Children's Sleep and Health Study  | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 517 / 517 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:sof](https://sleepdata.org/datasets/sof) | Study of Osteoporotic Fractures (SOF Visit 8 | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 461 / 461 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:haassa](https://sleepdata.org/datasets/haassa) | Honolulu-Asia Aging Study of Sleep Apnea (HA | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 718 / 718 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:homepap](https://sleepdata.org/datasets/homepap) | Home Positive Airway Pressure (HomePAP) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 373 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:abc](https://sleepdata.org/datasets/abc) | Apnea, Bariatric Surgery, and CPAP (ABC) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 49 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:apples](https://sleepdata.org/datasets/apples) | Apnea Positive Pressure Long-term Efficacy S | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 1,516 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:bestair](https://sleepdata.org/datasets/bestair) | Best Apnea Interventions in Research (BestAI | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 169 / 446 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:heartbeat](https://sleepdata.org/datasets/heartbeat) | Heart Biomarker Evaluation in Apnea Treatmen | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 318 / 619 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:hchs](https://sleepdata.org/datasets/hchs) | Hispanic Community Health Study / Study of L | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 未披露 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (re | 唯一主源 |
| [nsrr:numom2b](https://sleepdata.org/datasets/numom2b) | nuMoM2b Sleep-Disordered Breathing Substudy | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 3,702 / 5,344 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:pats](https://sleepdata.org/datasets/pats) | Pediatric Adenotonsillectomy Trial of Snorin | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 未披露 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:stages](https://sleepdata.org/datasets/stages) | Stanford Technology Analytics and Genomics i | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 1,500 / 未披露 | 未披露 | NSRR DUA (non-commercial and commercia | 唯一主源 |
| [nsrr:nchsdb](https://sleepdata.org/datasets/nchsdb) | NCH Sleep DataBank (Nationwide Children's Ho | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 3,673 / 3,984 | 未披露 | NSRR Data Access and Use Agreement (no | 唯一主源 |
| [nsrr:rasp](https://sleepdata.org/datasets/rasp) | Retrospective Analysis of Sleep in Pediatric | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 未披露 / 1,637 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:mnc](https://sleepdata.org/datasets/mnc) | Mignot Nature Communications (MNC) Sleep Coh | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 未披露 / 3,000 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:wsc](https://sleepdata.org/datasets/wsc) | Wisconsin Sleep Cohort (WSC) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 1,500 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:apoe](https://sleepdata.org/datasets/apoe) | Sleep Disordered Breathing, ApoE and Lipid M | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 712 / 712 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:naps](https://sleepdata.org/datasets/naps) | North American Prodromal Synucleinopathy Con | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 360 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:msp](https://sleepdata.org/datasets/msp) | Maternal Sleep in Pregnancy and the Fetus (M | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L2` | 106 / 106 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:dnspn](https://sleepdata.org/datasets/dnspn) | Disrupted Nighttime Sleep in Pediatric Narco | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 55 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:fdcsr](https://sleepdata.org/datasets/fdcsr) | Forced Desynchrony with and without Chronic  | NSRR | `PSG_Multimodal` | `restricted_application` | `L3` | 28 / 未披露 | 未披露 | NSRR DUA + mandatory PI (Dr. Klerman)  | 唯一主源 |
| [nsrr:isaps](https://sleepdata.org/datasets/isaps) | Intern Sleep and Patient Safety (ISAPS) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 34 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:nfs](https://sleepdata.org/datasets/nfs) | Need for Sleep (NFS) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 110 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:disecad](https://sleepdata.org/datasets/disecad) | DISE-CAD Upper Airway Obstruction | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L2` | 33 / 32 | 未披露 | NSRR Data Access and Use Agreement (no | 唯一主源 |
| [nsrr:riccadsa](https://sleepdata.org/datasets/riccadsa) | RICCADSA (CAD + OSA CPAP Trial) | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 511 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:pvdomics](https://sleepdata.org/datasets/pvdomics) | PVDOMICS (Pulmonary Hypertension Sleep Subst | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 461 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:lofthf](https://sleepdata.org/datasets/lofthf) | LOFT-HF (Heart Failure + Central Sleep Apnea | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L1` | 174 / 未披露 | 未披露 | NSRR Data Access and Use Agreement (fr | 唯一主源 |
| [nsrr:luna-grins](https://sleepdata.org/datasets/luna-grins) | Luna/GRINS Didactic Sleep hd-EEG Subset | NSRR | `PSG_Multimodal` | `credentialed_dua` | `L3` | 20 / 20 | 未披露 | NSRR Data Access and Use Agreement (no | 唯一主源 |
| [nsrr:coxfell2020](https://sleepdata.org/datasets/coxfell2020) | Cox & Fell (2020) Sleep EEG Primer EDFs | NSRR | `PSG_Multimodal` | `open_direct` | `L0` | 3 / 6 | 3.87 | Public Zenodo/NSRR tutorial share (exa | 唯一主源 |
| [nsrr:sleepaccel](https://sleepdata.org/datasets/sleepaccel) | SleepAccel (NSRR Mirror of PhysioNet sleep-a | NSRR | `Multimodal_Autonomic` | `open_direct` | `L2` | 31 / 未披露 | 0.563 | NSRR public mirror (see PhysioNet slee | 轨内镜像/子集 |
| [physionet:challenge-2018](https://physionet.org/content/challenge-2018/1.0.0/) | You Snooze You Win: PhysioNet/CinC Challenge | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 1,985 / 1,985 | 266.6 | ODC-By v1.0 (sidebar) / CCAL 3.0 (inli | 唯一主源 |
| [physionet:sleep-edfx](https://physionet.org/content/sleep-edfx/1.0.0/) | Sleep-EDF Database Expanded (sleep-edfx) | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 未披露 / 197 | 8.1 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:sleep-edf](https://physionet.org/content/sleep-edf/1.0.0/) | Sleep-EDF Database (Legacy 2002) | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 未披露 / 未披露 | 0.3146 | Open Data Commons Attribution License  | 轨内镜像/子集 |
| [physionet:capslpdb](https://physionet.org/content/capslpdb/1.0.0/) | CAP Sleep Database | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 108 / 108 | 40.1 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:hmc-sleep-staging](https://physionet.org/content/hmc-sleep-staging/1.1/) | Haaglanden Medisch Centrum Sleep Staging Dat | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 151 / 151 | 15.7 | Creative Commons Attribution 4.0 Inter | 唯一主源 |
| [physionet:psg-ipa](https://physionet.org/content/psg-ipa/1.0.0/) | PSG-IPA: PolySomnoGraphic Inter-scorer Perfo | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 20 / 20 | 2.6 | Creative Commons Attribution 4.0 Inter | 唯一主源 |
| [physionet:slpdb](https://physionet.org/content/slpdb/1.0.0/) | MIT-BIH Polysomnographic Database (SLPDB) | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 16 / 18 | 0.6323 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:ucddb](https://physionet.org/content/ucddb/1.0.0/) | St. Vincent's UCD Sleep Apnea Database (UCDD | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 25 / 25 | 1.3 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:dreamt](https://physionet.org/content/dreamt/2.2.0/) | DREAMT: Real-time Sleep Stage Estimation (We | PhysioNet | `PSG_Multimodal` | `open_registration` | `L3` | 100 / 100 | 未披露 | PhysioNet Restricted Health Data Licen | 跨轨重叠 |
| [physionet:cps-dataset-sleep](https://physionet.org/content/cps-dataset-sleep/1.0.0/) | Comprehensive Polysomnography (CPS) Dataset | PhysioNet | `PSG_Multimodal` | `credentialed_dua` | `L3` | 113 / 113 | 未披露 | PhysioNet Credentialed Health Data Lic | 唯一主源 |
| [physionet:nch-sleep](https://physionet.org/content/nch-sleep/3.1.0/) | NCH Sleep DataBank (PhysioNet Mirror) | PhysioNet | `PSG_Multimodal` | `credentialed_dua` | `L3` | 3,673 / 3,984 | 未披露 | PhysioNet Credentialed Health Data Lic | 轨内镜像/子集 |
| [physionet:shhpsgdb](https://physionet.org/content/shhpsgdb/1.0.0/) | Sleep Heart Health Study PSG Database (Physi | PhysioNet | `PSG_Multimodal` | `open_direct` | `L3` | 未披露 / 未披露 | 0.0936 | Open Data Commons Attribution License  | 轨内镜像/子集 |
| [physionet:bidsleep-dataset](https://physionet.org/content/bidsleep-dataset/1.0.1/) | Multi-Night Instantaneous HR & ACC Dataset w | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 47 / 253 | 27.9 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:sleep-accel](https://physionet.org/content/sleep-accel/1.0.0/) | Motion & Heart Rate from Wrist Wearable + PS | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 31 / 31 | 2.2 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:mmash](https://physionet.org/content/mmash/1.0.0/) | Multilevel Monitoring of Activity and Sleep  | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 22 / 22 | 0.0235 | Open Data Commons Open Database Licens | 唯一主源 |
| [physionet:sleepbrl](https://physionet.org/content/sleepbrl/1.0.0/) | Sleep Bioradiolocation Database (SLEEPBRL) | PhysioNet | `PSG_Multimodal` | `open_direct` | `L0` | 未披露 / 32 | 1.5 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:i-care](https://physionet.org/content/i-care/2.1/) | I-CARE v2.1 (PhysioNet — REMOVED, Migrated t | PhysioNet | `Multimodal_Autonomic` | `restricted_application` | `L3` | 607 / 80,809 | 未披露 | Creative Commons Attribution-NonCommer | 轨内镜像/子集 |
| [bdsp:icare-v2](https://bdsp.io/content/bdsp-icare/2.0/) | I-CARE: International Cardiac Arrest REsearc | Brain Data Science | `Multimodal_Autonomic` | `credentialed_dua` | `L0` | 1,020 / 未披露 | 未披露 | BDSP Credentialed Health Data License  | 跨轨重叠 |
| [physionet:mc-med](https://physionet.org/content/mc-med/1.0.1/) | MC-MED: Multimodal Clinical Monitoring in th | PhysioNet | `Multimodal_Autonomic` | `credentialed_dua` | `L3` | 70,545 / 83,623 | 未披露 | PhysioNet Credentialed Health Data Lic | 跨轨重叠 |
| [physionet:vitaldb](https://physionet.org/content/vitaldb/1.0.0/) | VitalDB (High-Fidelity Surgical Multi-Parame | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 6,388 / 6,388 | 95.4 | Creative Commons Attribution 4.0 Inter | 跨轨重叠 |
| [physionet:mimic3wdb](https://physionet.org/content/mimic3wdb/1.0/) | MIMIC-III Waveform Database (Unmatched + Mat | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 30,000 / 67,830 | 6700 | Open Data Commons Open Database Licens | 跨轨重叠 |
| [physionet:mimic3wdb-matched](https://physionet.org/content/mimic3wdb-matched/1.0/) | MIMIC-III Waveform Database Matched Subset | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 10,282 / 22,317 | 2400 | Open Data Commons Open Database Licens | 跨轨重叠 |
| [physionet:mimic4wdb](https://physionet.org/content/mimic4wdb/0.1.0/) | MIMIC-IV Waveform Database (Preview) | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 198 / 200 | 12.8 | Open Data Commons Open Database Licens | 跨轨重叠 |
| [physionet:mghdb](https://physionet.org/content/mghdb/1.0.0/) | MGH/MF Waveform Database | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 250 / 250 | 4.2 | Open Data Commons Attribution License  | 跨轨重叠 |
| [physionet:autonomic-aging-cardiovascular](https://physionet.org/content/autonomic-aging-cardiovascular/1.0.0/) | Autonomic Aging: Cardiovascular Autonomic Fu | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 1,121 / 1,121 | 5.9 | Open Data Commons Open Database Licens | 跨轨重叠 |
| [physionet:cves](https://physionet.org/content/cves/1.0.0/) | Cerebral Vasoregulation in Elderly with Stro | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 120 / 未披露 | 173.9 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:propofol-anesthesia-dynamics](https://physionet.org/content/propofol-anesthesia-dynamics/1.0/) | Behavioral & Autonomic Dynamics During Propo | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 9 / 9 | 6.6 | PhysioNet Contributor Review Health Da | 唯一主源 |
| [physionet:multimodal-surgery-anesthesia](https://physionet.org/content/multimodal-surgery-anesthesia/1.0/) | Multimodal Physiological Indices During Surg | PhysioNet | `Multimodal_Autonomic` | `open_registration` | `L2` | 101 / 101 | 未披露 | PhysioNet Restricted Health Data Licen | 唯一主源 |
| [physionet:neuro-stress-resilience-hci](https://physionet.org/content/neuro-stress-resilience-hci/1.0.0/) | Neurophysiological Dataset of Stress Resilie | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 35 / 未披露 | 19.1 | Open Data Commons Open Database Licens | 唯一主源 |
| [physionet:movers](https://physionet.org/content/movers/1.0.0/) | MOVERS: Multimodal Responses to Emotional Vi | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 45 / 45 | 13.3 | Creative Commons Attribution-NonCommer | 唯一主源 |
| [physionet:auricle](https://physionet.org/content/auricle/1.0.1/) | Auricle: Earable Multimodal Cardiovascular & | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 70 / 107 | 15.1 | Open Data Commons Attribution License  | 跨轨重叠 |
| [physionet:big-ideas-glycemic-wearable](https://physionet.org/content/big-ideas-glycemic-wearable/1.1.3/) | BIG IDEAs Lab Glycemic Variability & Wearabl | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 16 / 未披露 | 34.1 | Open Data Commons Attribution License  | 跨轨重叠 |
| [physionet:finger-pip-database](https://physionet.org/content/finger-pip-database/1.0.0/) | Finger - PIP Database (ECG + PPG + FSR + PZT | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 24 / 92 | 3.8 | Open Data Commons Attribution License  | 跨轨重叠 |
| [physionet:scientisst-move-biosignals](https://physionet.org/content/scientisst-move-biosignals/1.0.1/) | ScientISST MOVE: Annotated Wearable Multimod | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 17 / 未披露 | 0.4469 | Creative Commons Attribution 4.0 Inter | 跨轨重叠 |
| [physionet:multimodal-gait-dataset](https://physionet.org/content/multimodal-gait-dataset/1.0.0/) | Multimodal Gait Dataset (EEG + EMG + IMU + F | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 59 / 169 | 6.5 | Creative Commons Attribution 4.0 Inter | 跨轨重叠 |
| [physionet:drivedb](https://physionet.org/content/drivedb/1.0.0/) | Stress Recognition in Automobile Drivers (DR | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 未披露 / 18 | 0.1087 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:wearable-exam-stress](https://physionet.org/content/wearable-exam-stress/1.0.0/) | Wearable Exam Stress Dataset | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 10 / 未披露 | 0.0821 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:wearable-device-dataset](https://physionet.org/content/wearable-device-dataset/1.0.1/) | Wearable Device Dataset: Induced Stress & Ex | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 36 / 未披露 | 0.2474 | Open Data Commons Attribution License  | 跨轨重叠 |
| [physionet:brain-wearable-monitoring](https://physionet.org/content/brain-wearable-monitoring/1.0.0/) | Regulation of Brain Cognitive States w/ Wear | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 20 / 未披露 | 2.7 | Open Data Commons Attribution License  | 跨轨重叠 |
| [physionet:consumer-grade-wearables](https://physionet.org/content/consumer-grade-wearables/1.0.0/) | CogWear: Consumer-Grade Wearables Cognitive  | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 24 / 未披露 | 2.7 | Open Data Commons Open Database Licens | 跨轨重叠 |
| [physionet:in-gauge-and-en-gage](https://physionet.org/content/in-gauge-and-en-gage/1.0.0/) | In-Gauge and En-Gage: Classroom Wearables &  | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 29 / 未披露 | 12.8 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:multimodal-nback-music](https://physionet.org/content/multimodal-nback-music/1.0.0/) | Multimodal Working Memory (n-back) in Presen | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 5 / 未披露 | 1.6 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:motion-artifact](https://physionet.org/content/motion-artifact/1.0.0/) | Motion Artifact Contaminated fNIRS and EEG D | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 未披露 / 未披露 | 0.6499 | Open Data Commons Attribution License  | 跨轨重叠 |
| [physionet:virtual-reality-piloting](https://physionet.org/content/virtual-reality-piloting/1.0.0/) | Multimodal Physiological Monitoring During V | PhysioNet | `Multimodal_Autonomic` | `open_registration` | `L2` | 35 / 未披露 | 未披露 | PhysioNet Restricted Health Data Licen | 唯一主源 |
| [physionet:pulse-transit-time-ppg](https://physionet.org/content/pulse-transit-time-ppg/1.1.0/) | Pulse Transit Time PPG Dataset | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 22 / 66 | 2.9 | Open Data Commons Open Database Licens | 跨轨重叠 |
| [physionet:qol-stress](https://physionet.org/content/qol-stress/1.1.0/) | QoL_Stress (Fitbit Charge 6 ECG + EDA) | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 66 / 132 | 0.0106 | Creative Commons Attribution 4.0 Inter | 跨轨重叠 |
| [physionet:respiratory-heartrate-dataset](https://physionet.org/content/respiratory-heartrate-dataset/1.0.0/) | Respiratory & Heart Rate Monitoring (Aeratio | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 20 / 未披露 | 5.3 | Creative Commons Attribution 4.0 Inter | 唯一主源 |
| [physionet:wearable-exercise-frailty](https://physionet.org/content/wearable-exercise-frailty/1.0.0/) | Wearable Exercise Signals in Frailty Post Op | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L2` | 80 / 196 | 2.5 | Creative Commons Attribution-NonCommer | 跨轨重叠 |
| [physionet:noneeg](https://physionet.org/content/noneeg/1.0.0/) | Non-EEG Dataset for Assessment of Neurologic | PhysioNet | `Multimodal_Autonomic` | `open_direct` | `L3` | 20 / 未披露 | 0.0037 | Open Data Commons Attribution License  | 唯一主源 |
| [physionet:eeg-eye-gaze-data](https://physionet.org/content/eeg-eye-gaze-data/1.0.0/) | EEG and Eye-Gaze for Robot-Assisted Surgery  | PhysioNet | `EOG` | `open_direct` | `L2` | 25 / 未披露 | 33.2 | Creative Commons Attribution-NonCommer | 唯一主源 |
| [physionet:eeg-eye-gaze-for-fls-tasks](https://physionet.org/content/eeg-eye-gaze-for-fls-tasks/1.0.0/) | EEG and Eye-Gaze for Laparoscopic Surgery (F | PhysioNet | `EOG` | `open_direct` | `L2` | 25 / 315 | 7.8 | Creative Commons Attribution-NonCommer | 唯一主源 |
| [ext:isruc-sleep](https://sleeptight.isr.uc.pt/) | ISRUC-Sleep Dataset (Cohorts I, II, III) | Univ. Coimbra (sle | `PSG_Multimodal` | `open_direct` | `L3` | 118 / 126 | 未披露 | not_reported_on_homepage (academic cit | 唯一主源 |
| [zenodo:15900394:dod-h](https://zenodo.org/records/15900394) | Dreem Open Dataset — Healthy (DOD-H) | Zenodo (migrated f | `PSG_Multimodal` | `open_direct` | `L3` | 25 / 25 | 21.872 | MIT | 唯一主源 |
| [zenodo:15900394:dod-o](https://zenodo.org/records/15900394) | Dreem Open Dataset — OSA (DOD-O) | Zenodo (migrated f | `PSG_Multimodal` | `open_direct` | `L3` | 55 / 55 | 36.1845 | MIT | 唯一主源 |
| [borealis:mass](https://borealisdata.ca/dataverse/mass) | Montreal Archive of Sleep Studies (MASS Coho | Borealis Dataverse | `PSG_Multimodal` | `restricted_application` | `L3` | 200 / 200 | 未披露 | Borealis/CEAMS institutional registrat | 唯一主源 |
| [openneuro:ds005555](https://openneuro.org/datasets/ds005555) | Bitbrain Open Access Sleep (BOAS) Dataset [O | OpenNeuro | `PSG_Multimodal` | `open_direct` | `L2` | 128 / 256 | 35.9137 | CC0 | 跨轨重叠 |
| [ext:deap](https://doi.org/10.1109/T-AFFC.2011.15) | DEAP: Database for Emotion Analysis using Ph | QMUL (legacy URL r | `Multimodal_Autonomic` | `restricted_application` | `L1` | 未披露 / 未披露 | 未披露 | EULA required (historical QMUL portal  | 跨轨重叠 |
| [ext:mahnob-hci](https://mahnob-db.eu/) | MAHNOB-HCI-Tagging Database | MAHNOB Portal (mah | `Multimodal_Autonomic` | `restricted_application` | `L3` | 未披露 / 未披露 | 未披露 | MAHNOB EULA / academic application req | 跨轨重叠 |
| [ext:amigos](https://doi.org/10.1109/TAFFC.2018.2884461) | AMIGOS: Affect, Personality and Mood Researc | QMUL (legacy URL r | `Multimodal_Autonomic` | `restricted_application` | `L1` | 未披露 / 未披露 | 未披露 | EULA required (verify active host!) | 跨轨重叠 |
| [zenodo:546113](https://zenodo.org/records/546113) | DREAMER: Wireless EEG & ECG Emotion Database | Zenodo | `Multimodal_Autonomic` | `restricted_application` | `L2` | 23 / 未披露 | 未披露 | Zenodo restricted access (request appr | 唯一主源 |
| [ext:mped](https://github.com/tengfei000/mped) | MPED: Multi-Modal Physiological Emotion Data | GitHub (tengfei000 | `Multimodal_Autonomic` | `restricted_application` | `L2` | 未披露 / 未披露 | 未披露 | Signed academic license application re | 唯一主源 |
| [ext:seed-vig](https://bcmi.sjtu.edu.cn/home/seed/seed-vig.html) | SEED-VIG: Multimodal EEG + Forehead EOG Vigi | SJTU BCMI (bcmi.sj | `EOG` | `restricted_application` | `L3` | 未披露 / 未披露 | 未披露 | SJTU BCMI academic application form re | 跨轨重叠 |
| [zenodo:3931963](https://zenodo.org/records/3931963) | K-EmoCon: Continuous Emotion in Naturalistic | Zenodo | `Multimodal_Autonomic` | `restricted_application` | `L2` | 未披露 / 未披露 | 未披露 | Zenodo restricted access (request form | 唯一主源 |
| [figshare:8869157](https://figshare.com/articles/dataset/8869157) | CASE: Continuously Annotated Signals of Emot | Figshare | `Multimodal_Autonomic` | `open_direct` | `L3` | 30 / 未披露 | 4.5537 | CC0 | 唯一主源 |
| [uci:wesad](https://archive.ics.uci.edu/dataset/465/wesad+wearable+stress+and+affect+detection) | WESAD: Wearable Stress and Affect Detection | UCI ML Repository | `Multimodal_Autonomic` | `open_direct` | `L2` | 15 / 15 | 未披露 | not_reported_on_UCI_excerpt (academic  | 跨轨重叠 |
| [figshare:c.988376](https://figshare.com/collections/WAY-EEG-GAL_Multi-channel_EEG_Recordings_During_3_936_Grasp_and_Lift_Trials_with_Varying_Weight_and_Friction/988376) | WAY-EEG-GAL: Multi-channel EEG + EMG Grasp-a | Figshare Collectio | `Multimodal_Autonomic` | `open_direct` | `L3` | 12 / 3,936 | 10.3393 | CC0 | 跨轨重叠 |
| [zenodo:7852426](https://zenodo.org/records/7852426) | Raw EOG Data (J!NS MEME Smart Glasses, 2-Wee | Zenodo | `EOG` | `open_direct` | `L0` | 16 / 未披露 | 10.3763 | CC-BY-4.0 | 唯一主源 |
| [zenodo:4002038](https://zenodo.org/records/4002038) | Auditory EOG-based Communication System (Loc | Zenodo | `EOG` | `open_direct` | `L3` | 4 / 未披露 | 7.2236 | CC-BY-4.0 | 唯一主源 |
| [zenodo:4501988](https://zenodo.org/records/4501988) | Neurophysiological Measurements in Completel | Zenodo | `EOG` | `open_direct` | `L2` | 4 / 未披露 | 3.0343 | CC-BY-4.0 | 唯一主源 |
| [zenodo:11190951](https://zenodo.org/records/11190951) | UCR Archive: EOGVerticalSignal | Zenodo | `EOG` | `open_direct` | `L0` | 未披露 / 未披露 | 0.0068 | CC-BY-4.0 | 唯一主源 |
| [zenodo:4733142](https://zenodo.org/records/4733142) | SKIMP Electrooculography (EOG) Data | Zenodo | `EOG` | `open_direct` | `L0` | 未披露 / 未披露 | 0.0001 | CC-BY-4.0 | 唯一主源 |
| [zenodo:18970793](https://zenodo.org/records/18970793) | Eye-BCI Multimodal (GuttmannFlury2025): Moto | Zenodo (re-host of | `EOG` | `open_direct` | `L2` | 未披露 / 31 | 26.1987 | CC0 | 唯一主源 |
| [zenodo:18971758](https://zenodo.org/records/18971758) | Eye-BCI Multimodal (GuttmannFlury2025): Moto | Zenodo (re-host of | `EOG` | `open_direct` | `L2` | 未披露 / 31 | 27.4743 | CC0 | 唯一主源 |
| [zenodo:21905748](https://zenodo.org/records/21905748) | Eye-BCI Multimodal (GuttmannFlury2025): Stea | Zenodo (re-host of | `EOG` | `open_direct` | `L2` | 未披露 / 31 | 28.5517 | CC0 | 唯一主源 |
| [zenodo:18980192](https://zenodo.org/records/18980192) | Eye-BCI Multimodal (GuttmannFlury2025): P300 | Zenodo (re-host of | `EOG` | `open_direct` | `L2` | 未披露 / 33 | 35.1612 | CC0 | 唯一主源 |
| [zenodo:18982867](https://zenodo.org/records/18982867) | Eye-BCI Multimodal (GuttmannFlury2025): P300 | Zenodo (re-host of | `EOG` | `open_direct` | `L2` | 未披露 / 31 | 45.0465 | CC0 | 唯一主源 |

---
*产物生成：`audit_multimodal.py`（作者代理：`multimodal-scout`，2026-12-22 UTC+8）。运行 `python audit_multimodal.py --self-test` 可复现全部 schema、逐字证据子串、JSONL==TSV==MD 算术校验与 10 项阴性对照。*
