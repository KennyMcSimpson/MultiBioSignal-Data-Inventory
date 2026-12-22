# 生理信号配对文本 / 临床诊断报告 / QA / 语言转录数据集调研报告（R2）

> **实证核验日期**：2026-12-22（全部一手来源经官方 API / 页面 / 论文实时抓取并缓存于 `_cache/`，SHA-256 与原文摘录逐条比对）。  
> **本表规模**：共收录 **76** 套去重条目的配对文本/报告/QA/语言转录/基准资源（Schema 严格 **36** 列：30 标准列 + 6 文本专有列；与 `signal_text_datasets.jsonl`、`signal_text_datasets.tsv`、`signal_text_summary.json` 逐格一致）。  
> **去重铁律**：本轨为 **Master v1.0（937 行 / 819 主库）** 的配对文本与 QA 生态补查。其中 **50** 套直接关联既有 Master v1.0 基础波形（禁止重复累加波形时长/人数！）；**23** 套为 Master v1.0 尚未收录的新资源（含 closed/paper-only 参考）；**3** 套明确标注为无波形纯文本/本体标准。

## 一、核心统计总览（JSONL == TSV == JSON == MD）

### 1.1 按文本来源真实性（`text_source_authenticity`）

| 真实性标签 | 条目数 | 含义与科研使用边界 |
|---|---:|---|
| `human_clinical_authentic` | 23 | 真实临床医生/技师文本、报告、病历摘要、ICD/ACNS/12SL 人工复核编码或问卷（**含政策撤回与纯文本桥接库**） |
| `human_stimulus_or_transcript` | 27 | 人类自然语言阅读/听觉刺激文本、语音转录、键盘敲击真值、手写提示词或人工标注睡眠科普 QA |
| `template_derived_from_clinical` | 12 | 基于机器诊断语句/临床标签经模板或规则生成的 QA/指令/结构化报告 |
| `llm_synthesized` | 9 | 由 LLM（如 GPT-4o 等）合成的对话、CoT 推理链或分级传感器描述（**严禁当作真实医生报告训练/评测**） |
| `mixed` | 5 | 同时混含真实/原始报告与 LLM 合成或规则生成内容（如 `MEETI`, `ECGInstruct`, `ECGBench`, `ECG-Expert-QA`） |
| **合计** | **76** | — |

### 1.2 按获取门槛（`access_tier`）与主模态（`primary_modality`）

| 获取门槛 | 条目数 | | 主模态 | 条目数 |
|---|---:|---|---|---:|
| `closed_not_public` | 3 | | `Clinical_Text` | 5 |
| `credentialed_dua` | 17 | | `ECG` | 23 |
| `open_direct` | 48 | | `EEG` | 25 |
| `open_registration` | 7 | | `EMG` | 6 |
| `restricted_application` | 1 | | `MEG` | 4 |
|  |  | | `Multimodal_Autonomic` | 6 |
|  |  | | `PPG` | 2 |
|  |  | | `PSG_Multimodal` | 2 |
|  |  | | `iEEG` | 3 |

- **显式 `has_diagnostic_text=true`**：**16** 套（严格细分：`human_clinical_authentic`=12 套真实临床诊断文本/病历/技师描述，`mixed`=2 套混合真实报告与自动/LLM 解读［`MEETI`, `LENS`］，`template_derived_from_clinical`=2 套设备/算法自动诊断语句［`PTB-XL+`, `MIMIC-IV-ECG`］；政策撤回停发的 `TUH` 单独置 `false` 防误计）。
- **非商用（NC）许可条目**：**4** 套（含 `CC-BY-NC-4.0`、`CC-BY-NC-SA-4.0`）；许可未在官方源明示标 `not_reported`（**20** 套；注：OSF `ZuCo 1.0/2.0`/`MEG-MASC`/`emg2speech` 与 GitHub `ecg-qa`/`Thought2Text` 已于 R2 补抓 live `?embed=license` / license API 落盘 `_cache/`）。
- **核验状态分布**：`api_tree_verified`=1、`paper_only_needs_portal_check`=6、`primary_page_verified`=69。

## 二、七大关键实证纠偏与避坑提示（必读！）

1. **TUH EEG 临床报告已停止随库分发（2026 一手核实）**：`isip.piconepress.com` 原文写明 *"We no longer distribute reports with our corpora. However, we do offer users the opportunity to search the anonymized reports for keywords or items of interest."* 切勿按旧文献假设可本地下载 TUH 自由文本报告用于预训练！
2. **MIMIC-IV-ECG v1.0 公开发布版不含心脏科医生自由文本报告**：PhysioNet 原文写明 *"This release removes the sensitive information (i.e. free-text note) from the cardiologist reports... only members who are part of our consortium can access the cardiologist reports"*。公开 `machine_measurements.csv` 的 `report_0..report_17` 为设备自动生成语句，**未经心内科医师逐条复核**（`ECG-QA` README 亦专门警示这点）。真实医师自由文本须通过 `subject_id`/`hadm_id` 连接 **`MIMIC-IV-Note v2.2`**（331,794 出院小结 + 2,321,355 放射报告，需 credentialed DUA）！
3. **重磅新发现 — BDSP Neurotech EEG 数据集（Master v1.0 未收录）**：官方 `bdsp-core/Neurotech-EEG-Wrangling` README 实测声明 **4,912 名患者、23,600 个 EDF 片段、212,133 小时、10.2 TB（按二进制换算 `10,444.8 GiB`）、256 Hz（10-20 + 2 导 ECG）**，伴随 **11,298** 份 `tech_scan_report`、**4,886** 份 `clinical_progress_note`、**1,336** 份 `imaging_report`、**735** 份 `H&P`、**147** 份 `patient_event_log`（CC BY-NC 4.0；论文在投、BIDS 管线正迁往 BDSP S3，暂标 `credentialed_dua`）。
4. **HEEDB-EEG 报告配对粒度陷阱**：`BDSP LENS v1.1.0` 官方页面揭示，在 MGB 站点上游合并中 *"a single report is stamped onto a mean of ~2.9 EEGs of that patient (maximum 170)"*——做脑电-报告对比学习前务必按时间戳就近重配对！
5. **`EEG-To-Text`（ZuCo）历史评测缺陷警示**：`MikeWangWZHL/EEG-To-Text` 官方 README 顶部已置顶更正通知，指出原代码存在隐式 teacher-forcing 评测缺陷（详见 `arXiv:2405.06459` *"Are EEG-to-Text Models Working?"*，纯噪声输入可获近似 BLEU/ROUGE）。开展 EEG-to-Text 务必加入噪声基线对照！
6. **严防同名数据集混淆（Disambiguation）**：
   - `xbb083/BrainBench`（`arXiv:2608.04156`，EEG/PSG 智能体理解基准，仅发 JSON 规范不含原始 EDF）**≠** `BrainGPT/BrainBench_GPT-4_v0.1.csv`（100 条神经科学文献摘要对比，**无任何生理信号**！已排除出主表）。
   - `CardioBench`（`arXiv:2607.25186`，心血管全流程 2,263 项临床 LLM 基准）**≠** `BioMedIA-MBZUAI/CardioBench`（`arXiv:2510.00520`，超声心动图影像基准，已排除出主表）。
   - `facebook/WearableQA`（`arXiv:2609.05405`，200 人 × ≤500 天穿戴生理时序 + 血液标志物 4,084 道十选题，CC BY-NC 4.0）**≠** `facebook/wearable-ai`（智能眼镜第一视角视频问答，非生理波形，已排除出主表）。
   - `IvaBojic/SleepQA`（纯文本睡眠科普抽取式 QA，无 PSG/PPG 信号，已标 `standalone_no_waveform`）。
   - `NEMAR nm000114` 是重度抑郁静息态/P300 EEG，**≠** Brennan & Hale（2019）*Alice in Wonderland* 叙事听觉 EEG（`doi:10.7302/746w-g237`）。
   - **NMT Scalp EEG**（Zenodo `21629135`，2,417 条 / 625 h / CC BY 4.0）**无自由文本临床报告**，仅有 normal/abnormal 二分类标签与人口学信息（其细粒度时间/导联异常事件伴随版见主表 `eeg-text:nmt-events`，Zenodo `21630052`）。
7. **封闭商业数据切勿混入开源总量**：Google `SensorLM`（59.7M h / >103k 人）与 `PH-LLM`（857 例专家案例）均标为 `closed_not_public`，仅作学术标尺参考；**绝对不可**将其时长计入公开可下载开源池。

## 三、① 真实临床医生 / 技师报告、病历摘要与结构化临床编码（`human_clinical_authentic`）

共 **23** 套（包含直接可下的 `PTB-XL`/`PTBDB`、需 DUA 拼接的 `MIMIC-IV-Note`/`MIMIC-III`/`MC-MED`/`HEEDB`/`Neurotech`/`NCHSDB`、已停止分发报告的 `TUH` 警示条目及 `HED-SCORE` 本体）。

| dataset_id | 名称 | 模态 | 文本类型 | 来源真实性 | 语种 | 文本条目数 | 主体/记录 | 获取门槛 | 许可 | 关联 Master v1.0 | 核验 |
|---|---|---|---|---|---|---:|---:|---|---|---|---|
| [ecg-text:ptb-xl](https://physionet.org/content/ptb-xl/1.0.3/) | PTB-XL, a large publicly available electrocardiography dataset (report column) | `ECG` | `real_clinical_report` | `human_clinical_authentic` | de,en | 21,799 | 18,869 / 21,799 | `open_direct` | CC BY 4.0 | `ecg:ptb-xl` | `primary_page_verified` |
| [ecg-text:ptbdb](https://physionet.org/content/ptbdb/1.0.0/) | PTB Diagnostic ECG Database (WFDB header clinical summaries) | `ECG` | `real_clinical_report` | `human_clinical_authentic` | en | 549 | 294 / 549 | `open_direct` | Open Data Commons Attribution License v1.0 | `ecg:ptbdb` | `primary_page_verified` |
| [ecg-text:mimic-iv-ecg-ext-icd](https://physionet.org/content/mimic-iv-ecg-ext-icd-labels/1.0.1/) | MIMIC-IV-ECG-Ext-ICD: Diagnostic labels for MIMIC-IV-ECG | `ECG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | — | — / — | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ecg:mimic-iv-ecg-ext-icd-labels, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-text:mimic-iv-note](https://physionet.org/content/mimic-iv-note/2.2/) | MIMIC-IV-Note: Deidentified free-text clinical notes | `Clinical_Text` | `real_clinical_report` | `human_clinical_authentic` | en | 2,653,149 | 237,427 / — | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ecg:mimic-iv-ecg, ecg:mimic4wdb` | `primary_page_verified` |
| [ecg-text:mimic-iv-ext-cardiac-disease](https://physionet.org/content/mimic-iv-ext-cardiac-disease/1.0.0/) | MIMIC-IV-Ext Cardiac Disease | `ECG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | — | 4,761 / — | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ecg:mimic-iv-ext-cardiac-disease, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-text:mimic-iv-ext-mds-ed](https://physionet.org/content/multimodal-emergency-benchmark/1.0.0/) | MIMIC-IV-Ext-MDS-ED: Multimodal Decision Support in the Emergency Department | `ECG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | 129,095 | — / 129,095 | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ecg:multimodal-emergency-benchmark, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-text:heedb-ecg-bdsp](https://bdsp.io/content/heedb/5.0/) | Harvard-Emory ECG Database (HEEDB) v5.0 (12SL + physician overreads + ICD-9/10) | `ECG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | 11,607,261 | 2,167,795 / 11,607,261 | `credentialed_dua` | BDSP Credentialed Health Data License 1.5.0 | `ecg:heedb-bdsp` | `primary_page_verified` |
| [ecg-text:symile-mimic](https://physionet.org/content/symile-mimic/1.0.0/) | Symile-MIMIC (CXR + ECG + 50 Lab Panels) | `ECG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | 11,214 | 9,573 / 11,214 | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ecg:symile-mimic, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:cardiobench-care](https://arxiv.org/abs/2607.25186) | CardioBench: Cardiovascular Care Continuum LLM Benchmark (arXiv:2607.25186) | `ECG` | `real_clinical_report` | `human_clinical_authentic` | en | 2,263 | — / — | `restricted_application` | not_reported | `standalone_not_in_master_v1` | `paper_only_needs_portal_check` |
| [eeg-text:bdsp-heedb-eeg](https://bdsp.io/content/harvard-eeg-db/4.1/) | Harvard Electroencephalography Database (HEEDB) v4.1 (EHR + Unstructured Notes/Reports) | `EEG` | `real_clinical_report` | `human_clinical_authentic` | en | — | 109,178 / 284,343 | `credentialed_dua` | BDSP Credentialed Health Data License 1.5.0 | `eeg-other:bdsp_heedb` | `primary_page_verified` |
| [eeg-text:bdsp-neurotech-eeg](https://github.com/bdsp-core/Neurotech-EEG-Wrangling) | Neurotech Ambulatory EEG Dataset (BDSP Wrangling Pipeline — 11,298 Tech Scan Reports + Notes) | `EEG` | `real_clinical_report` | `human_clinical_authentic` | en | 18,402 | 4,912 / 23,600 | `credentialed_dua` | CC BY-NC 4.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-text:bdsp-grond-acns](https://bdsp.io/content/s58yrgqds7xqn8622x7u/1.0.0/) | GROND: Automated Characterization of Periodic and Rhythmic EEG Patterns v1.0.0 | `EEG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | — | — / — | `credentialed_dua` | BDSP Credentialed Health Data License 1.5.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-text:tuh-tueg-policy](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | TUH EEG Corpus (TUEG) — Reports Distribution Policy (NO Longer Distributed in 2026!) | `EEG` | `real_clinical_report` | `human_clinical_authentic` | en | — | — / 26,846 | `credentialed_dua` | NEDC/TUH Data Registration Form (signed PDF + SSH key rsync) | `eeg-other:tuh_tueg` | `primary_page_verified` |
| [eeg-text:tuh-structured-subsets](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | TUH Annotated Subsets (TUAB/TUAR/TUEP/TUEV/TUSZ/TUSL — Structured Clinician Labels) | `EEG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | — | — / — | `credentialed_dua` | NEDC/TUH Data Registration Form (signed PDF + SSH key rsync) | `eeg-other:tuh_tuab, eeg-other:tuh_tuar, eeg-other:tuh_tuep, eeg-other:tuh_tuev, eeg-other:tuh_tusz, eeg-other:tuh_tusl` | `primary_page_verified` |
| [eeg-text:nmt-events](https://zenodo.org/records/21630052) | NMT-Events: Scalp EEG with Fine-Grained Temporal & Channel-Level Abnormal Event Annotations | `EEG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | — | — / 1,075 | `open_direct` | cc-by-4.0 | `eeg-other:nmt_scalp_eeg` | `primary_page_verified` |
| [eeg-text:hed-score-schema](https://github.com/hed-standard/hed-schemas) | HED-SCORE / HED Standardized Event Annotation Schema Library | `EEG` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | — | — / — | `open_direct` | not_reported | `standalone_no_waveform` | `primary_page_verified` |
| [icu-text:mimic-iii-notes](https://physionet.org/content/mimiciii/1.4/) | MIMIC-III Clinical Database v1.4 (NOTEEVENTS Free-Text Clinical Notes) | `Clinical_Text` | `real_clinical_report` | `human_clinical_authentic` | en | — | 40,000 / — | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ppg:physionet_mimic3wdb_matched, ecg:mimic3wdb-matched` | `primary_page_verified` |
| [icu-text:mimic-iv-ed](https://physionet.org/content/mimic-iv-ed/2.2/) | MIMIC-IV-ED v2.2 (Triage Free-Text chiefcomplaint + Vitals + ICD) | `Clinical_Text` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | 425,000 | — / 425,000 | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ecg:mimic-iv-ecg, ecg:mimic4wdb` | `primary_page_verified` |
| [icu-text:mc-med](https://physionet.org/content/mc-med/1.0.1/) | MC-MED v1.0.1 (Free-Text Radiology Reports rads.csv + ED Waveforms) | `PPG` | `real_clinical_report` | `human_clinical_authentic` | en | — | 70,545 / 118,385 | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `ppg:physionet_mc_med` | `primary_page_verified` |
| [sleep-text:nchsdb](https://physionet.org/content/nch-sleep/3.1.0/) | NCH Sleep DataBank v3.1.0 (Pediatric PSG + Technician Assessments & Descriptions) | `PSG_Multimodal` | `structured_clinical_codes_and_notes` | `human_clinical_authentic` | en | 3,984 | 3,673 / 3,984 | `credentialed_dua` | PhysioNet Credentialed Health Data License 1.5.0 | `multimodal-psg-eog:nsrr:nchsdb` | `primary_page_verified` |
| [sleep-text:nsrr-clinical-forms](https://sleepdata.org/datasets/shhs) | NSRR Harmonized Clinical Questionnaires & Outcome Variables (SHHS/MESA/MrOS/CFS/CHAT) | `PSG_Multimodal` | `health_log_or_questionnaire_text` | `human_clinical_authentic` | en | — | 5,804 / — | `credentialed_dua` | not_reported | `multimodal-psg-eog:nsrr:shhs, multimodal-psg-eog:nsrr:mesa, multimodal-psg-eog:nsrr:mros, multimodal-psg-eog:nsrr:cfs, multimodal-psg-eog:nsrr:chat` | `paper_only_needs_portal_check` |
| [wearable-qa:ph-llm](https://arxiv.org/abs/2406.06474) | Google PH-LLM Personal Health Datasets (CLOSED / PROPRIETARY) | `Multimodal_Autonomic` | `health_log_or_questionnaire_text` | `human_clinical_authentic` | en | 857 | — / — | `closed_not_public` | not_reported | `standalone_not_in_master_v1` | `paper_only_needs_portal_check` |
| [wearable-qa:health-llm](https://arxiv.org/abs/2402.00746) | Health-LLM (RAG Disease Prediction over Health Reports — Paper Only) | `Clinical_Text` | `health_log_or_questionnaire_text` | `human_clinical_authentic` | en | — | — / — | `closed_not_public` | not_reported | `standalone_no_waveform` | `paper_only_needs_portal_check` |

## 四、② 自然语言刺激阅读/听觉、语音转录与键盘/手写输入真值

共 **26** 套（覆盖 **ZuCo 1.0/2.0**、**ChineseEEG / ChineseEEG-2 / TMNRED**、**SMN4Lang**、**MEG-MASC**、**MOUS**、**Armeni Sherlock**、**Le Petit Prince**、**Podcast ECoG**、**Willett 2023 / Card 2024 Speech BCI**、**Meta emg2qwerty / Meta GNI Nature 2025**、**Gaddy Silent Speech / EMG-UKA / emg2speech**）。

| dataset_id | 名称 | 模态 | 文本类型 | 来源真实性 | 语种 | 文本条目数 | 主体/记录 | 获取门槛 | 许可 | 关联 Master v1.0 | 核验 |
|---|---|---|---|---|---|---:|---:|---|---|---|---|
| [eeg-lang:zuco-1](https://osf.io/q3zws/) | ZuCo 1.0 (Zurich Cognitive Language Processing Corpus) | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | 12 / — | `open_direct` | CC BY 4.0 | `eeg-other:osf_zuco1` | `primary_page_verified` |
| [eeg-lang:zuco-2](https://osf.io/2urht/) | ZuCo 2.0 (Natural Reading and Annotation EEG + Eye-Tracking) | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | 18 / — | `open_direct` | CC BY 4.0 | `eeg-other:osf_zuco2` | `primary_page_verified` |
| [eeg-lang:chineseeeg](https://openneuro.org/datasets/ds004952) | ChineseEEG (Silent Reading — Little Prince & Garnett Dream, 115,233 chars) | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | zh | 115,233 | 10 / 245 | `open_direct` | CC0 | `openneuro-eeg:ds004952` | `primary_page_verified` |
| [eeg-lang:chineseeeg-2](https://github.com/ncclab-sustech/ChineseEEG-2) | ChineseEEG-2 (Reading Aloud & Passive Listening Multimodal Chinese Corpus) | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | zh | — | 12 / — | `open_direct` | not_reported | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-lang:tmnred](https://openneuro.org/datasets/ds005383) | TMNRED: Chinese Natural Reading EEG for Fuzzy Semantic Target Identification | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | zh | — | 30 / 240 | `open_direct` | CC0 | `openneuro-eeg:ds005383` | `primary_page_verified` |
| [eeg-lang:eeg-semantic-text-relevance](https://huggingface.co/datasets/Quoron/EEG-semantic-text-relevance) | Quoron/EEG-semantic-text-relevance (Word-Level Reading EEG) | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | — / — | `open_direct` | apache-2.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-lang:broderick-natural-speech](https://datadryad.org/dataset/doi:10.5061/dryad.070jc) | Broderick Natural Speech Narrative Comprehension EEG | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | — / — | `open_direct` | CC0-1.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-lang:brennan-hale-alice](https://doi.org/10.7302/746w-g237) | Brennan & Hale (2019) Alice in Wonderland Naturalistic Listening EEG | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | — / — | `open_direct` | not_reported | `standalone_not_in_master_v1` | `paper_only_needs_portal_check` |
| [eeg-lang:gwilliams-meg-masc](https://osf.io/ag3kj/) | MEG-MASC (Gwilliams et al., 2023 — Natural Speech Stories MEG) | `MEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | 27 / — | `open_direct` | CC0-1.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-lang:schoffelen-mous](https://doi.org/10.34973/37n0-yc51) | MOUS: Mother Of Unification Studies (204-Subject Dutch MEG + MRI) | `MEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | nl | — | 204 / — | `open_registration` | RU-DI-HD-1.0 | `other-biosignals:mous_meg` | `primary_page_verified` |
| [eeg-lang:armeni-meg-sherlock](https://doi.org/10.34973/5rpw-rn92) | Armeni et al. (2022) 10-Hour Within-Participant Narrative MEG (Sherlock) | `MEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | — / — | `open_registration` | not_reported | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-lang:smn4lang](https://openneuro.org/datasets/ds004078) | SMN4Lang: Synchronized Multimodal Neuroimaging for Language Processing (MEG + fMRI) | `MEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | zh | — | 12 / — | `open_direct` | CC0 | `other-biosignals:openneuro_ds004078` | `primary_page_verified` |
| [eeg-lang:lpp-hk](https://openneuro.org/datasets/ds004718) | Le Petit Prince Hong Kong (Cantonese EEG + fMRI + Comprehension Qs) | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | yue,zh | — | 51 / 51 | `open_direct` | CC0 | `openneuro-eeg:ds004718` | `primary_page_verified` |
| [eeg-lang:lpp-multi-talker](https://openneuro.org/datasets/ds005345) | Le Petit Prince (LPP) Multi-talker: Mandarin 7T fMRI & EEG | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | zh | — | 25 / 26 | `open_direct` | CC0 | `openneuro-eeg:ds005345` | `primary_page_verified` |
| [eeg-lang:ds004408-natural-speech](https://openneuro.org/datasets/ds004408) | EEG Responses to Continuous Naturalistic Speech (Old Man and the Sea + TextGrid) | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | 19 / 380 | `open_direct` | CC0 | `openneuro-eeg:ds004408` | `primary_page_verified` |
| [eeg-lang:ds004771-python-reading](https://openneuro.org/datasets/ds004771) | EEG/ERP Data from a Python Code Reading Task | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | — | 61 / 61 | `open_direct` | CC0 | `openneuro-eeg:ds004771` | `primary_page_verified` |
| [eeg-lang:ds009206-bilingual-reading](https://openneuro.org/datasets/ds009206/versions/1.0.1) | Implicit Emotion in Spanish and English: EEG During Reading & Valence Rating | `EEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | es,en | — | 29 / 86 | `open_direct` | CC0 | `openneuro-eeg:ds009206` | `api_tree_verified` |
| [ieeg-lang:podcast-ecog](https://openneuro.org/datasets/ds005574) | The "Podcast" ECoG Dataset (Natural Story Listening + Word Transcript + LLM Features) | `iEEG` | `natural_language_stimulus_transcript` | `human_stimulus_or_transcript` | en | 5,000 | — / — | `open_direct` | CC0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [ieeg-lang:willett-speech-bci-2023](https://datadryad.org/dataset/doi:10.5061/dryad.x69p8czpq) | Willett et al. (Nature 2023) High-Performance Intracortical Speech Neuroprosthesis | `iEEG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | — | 1 / — | `open_direct` | CC0-1.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [ieeg-lang:card-speech-bci-2024](https://datadryad.org/dataset/doi:10.5061/dryad.dncjsxm85) | Card et al. (NEJM 2024) Rapidly Calibrating Intracortical Speech Neuroprosthesis | `iEEG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | — | 1 / — | `open_direct` | CC0-1.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [emg-text:meta-emg2qwerty](https://github.com/facebookresearch/emg2qwerty) | Meta emg2qwerty (Wrist sEMG Touch-Typing + Ground-Truth Keystrokes/Text) | `EMG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | — | 108 / 1,135 | `open_direct` | CC-BY-NC-SA-4.0 | `emg:meta_emg2qwerty` | `primary_page_verified` |
| [emg-text:meta-gni](https://github.com/facebookresearch/generic-neuromotor-interface) | Meta Generic Neuromotor Interface (Nature 2025 — sEMG Handwriting-to-Text, Gestures, Wrist) | `EMG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | — | 100 / 1,089 | `open_direct` | CC-BY-NC-4.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [emg-text:gaddy-silent-speech](https://zenodo.org/records/4064409) | Gaddy & Klein Silent Speech EMG (Voiced + Silent Facial sEMG + Text Transcripts) | `EMG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | — | — / — | `open_direct` | cc-by-4.0 | `emg:zenodo_silent_speech_gaddy` | `primary_page_verified` |
| [emg-text:bremen-emg-uka](https://www.csl.uni-bremen.de/CorpusData/download.php?crps=EMG) | Bremen EMG-UKA Corpus (Facial Speech sEMG + Transcripts) | `EMG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | — | — / — | `open_registration` | not_reported | `emg:bremen_emg_uka` | `primary_page_verified` |
| [emg-text:emg2speech-myoverse](https://osf.io/65vbx/) | emg2speech / MyoVerse (ACL 2026 — Healthy + ALS Orofacial sEMG-to-Speech) | `EMG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | 460 | 2 / — | `open_direct` | CC BY 4.0 | `emg:osf_myoverse_emg2speech` | `primary_page_verified` |
| [emg-text:multimodal-speech-biosignals](https://huggingface.co/datasets/lee-jhwn/multimodal-speech-biosignals) | Multimodal Speech Production Biosignals (Simultaneous rtMRI + EEG + sEMG) | `EMG` | `user_keystroke_or_speech_transcript` | `human_stimulus_or_transcript` | en | — | — / — | `open_registration` | other | `standalone_not_in_master_v1` | `primary_page_verified` |

## 五、③ 模板生成 / LLM 合成 QA、指令微调与思维链（CoT）基准

共 **26** 套（**严格与真实临床报告隔离！** 适合指令微调、多模态对齐与能力评测，但须关注 `LLM_Interpretation` 幻觉与上游数据重叠）。

| dataset_id | 名称 | 模态 | 文本类型 | 来源真实性 | 语种 | 文本条目数 | 主体/记录 | 获取门槛 | 许可 | 关联 Master v1.0 | 核验 |
|---|---|---|---|---|---|---:|---:|---|---|---|---|
| [ecg-text:ptb-xl-plus](https://physionet.org/content/ptb-xl-plus/1.0.1/) | PTB-XL+, a comprehensive electrocardiographic feature dataset | `ECG` | `structured_clinical_codes_and_notes` | `template_derived_from_clinical` | en | 21,799 | 18,869 / 21,799 | `open_direct` | CC BY 4.0 | `ecg:ptb-xl-plus, ecg:ptb-xl` | `primary_page_verified` |
| [ecg-text:mimic-iv-ecg](https://physionet.org/content/mimic-iv-ecg/1.0/) | MIMIC-IV-ECG (machine_measurements.csv report_0..report_17; cardiologist notes withheld) | `ECG` | `structured_clinical_codes_and_notes` | `template_derived_from_clinical` | en | 800,000 | 160,000 / 800,000 | `open_direct` | Open Data Commons Open Database License v1.0 | `ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:ecg-qa](https://github.com/Jwoo5/ecg-qa) | ECG-QA (PTB-XL & MIMIC-IV-ECG v1.0.2) | `ECG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | 267,539 | — / — | `open_direct` | CC-BY-4.0 | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:ecg-reasoning-benchmark](https://huggingface.co/datasets/Jwoo5/ECG-Reasoning-Benchmark) | ECG-Reasoning-Benchmark (Jwoo5) | `ECG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | 6,400 | — / 6,188 | `open_direct` | odbl | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:ecg-chat](https://github.com/YubaoZhao/ECG-Chat) | ECG-Chat (ecg_instruct_45k + pretrain_mimic) | `ECG` | `llm_or_template_qa_caption` | `llm_synthesized` | en | 44,000 | — / — | `open_direct` | not_reported | `ecg:mimic-iv-ecg, ecg:ptb-xl, ecg:sph-12lead` | `primary_page_verified` |
| [ecg-qa:pulse-ecginstruct](https://huggingface.co/datasets/PULSE-ECG/ECGInstruct) | PULSE ECGInstruct | `ECG` | `mixed_real_and_synthetic` | `mixed` | en | 1,000,000 | — / — | `open_direct` | apache-2.0 | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:pulse-ecgbench](https://huggingface.co/datasets/PULSE-ECG/ECGBench) | PULSE ECGBench | `ECG` | `mixed_real_and_synthetic` | `mixed` | en | 11,247 | — / — | `open_direct` | not_reported | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:meit](https://github.com/AIoT-MLSys-Lab/MEIT) | MEIT: Multimodal ECG Instruction Tuning for Report Generation | `ECG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en,de | 800,000 | — / — | `open_direct` | not_reported | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:meeti](https://huggingface.co/datasets/PKUDigitalHealth/MEETI) | MEETI: MIMIC-IV-Ext ECG-Text-Image (with GPT-4o Interpretations) | `ECG` | `mixed_real_and_synthetic` | `mixed` | en | 800,000 | 160,000 / 800,000 | `open_direct` | cc-by-4.0 | `ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:gem-ecg-grounding](https://huggingface.co/datasets/LANSG/ECG-Grounding) | GEM / ECG-Grounding (30k High-Granularity Grounding Instructions) | `ECG` | `llm_or_template_qa_caption` | `llm_synthesized` | en | 30,000 | — / — | `open_direct` | apache-2.0 | `ecg:mimic-iv-ecg, ecg:ptb-xl` | `primary_page_verified` |
| [ecg-qa:ecg-r1-grounding-cot](https://huggingface.co/datasets/PKUDigitalHealth/ECG-Protocol-Guided-Grounding-CoT) | ECG-R1 Protocol-Guided Grounding CoT (30k SFT + 4k RL) | `ECG` | `llm_or_template_qa_caption` | `llm_synthesized` | en | 34,000 | — / — | `open_direct` | apache-2.0 | `ecg:mimic-iv-ecg, ecg:ptb-xl` | `primary_page_verified` |
| [ecg-qa:ecg-expert-qa](https://github.com/Zaozzz/ECG-Expert-QA) | ECG-Expert-QA (BIBM 2025) | `ECG` | `mixed_real_and_synthetic` | `mixed` | en | 47,211 | — / — | `open_direct` | not_reported | `ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:heartlang](https://github.com/PKUDigitalHealth/HeartLang) | HeartLang (QRS-Tokenizer Heartbeat-as-Word ECG Language Pretraining) | `ECG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | — | — / — | `open_direct` | not_reported | `ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:fsl-ecg-qa](https://huggingface.co/datasets/jialucode/FSL_ECG_QA_Dataset) | FSL ECG QA Dataset (Few-Shot Meta-Learning over ECG-QA) | `ECG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | — | — / — | `open_direct` | mit | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [ecg-qa:willxxy-ecg-qa-cot](https://huggingface.co/datasets/willxxy/ecg-qa-cot) | willxxy/ecg-qa-cot (Repackaged ECG-QA CoT Splits for ECG-Bench) | `ECG` | `llm_or_template_qa_caption` | `llm_synthesized` | en | 200,406 | — / — | `open_direct` | not_reported | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [eeg-text:bdsp-lens-normative](https://bdsp.io/content/q8qpxsk3sgq57vkm5abp/1.1.0/) | LENS: Lifespan and Sleep-Stage-Resolved Normative EEG Background Slowing v1.1.0 | `EEG` | `mixed_real_and_synthetic` | `mixed` | en | 25,536 | 21,757 / 25,536 | `credentialed_dua` | BDSP Credentialed Health Data License 1.5.0 | `eeg-other:bdsp_heedb` | `primary_page_verified` |
| [eeg-qa:brainbench-eeg](https://huggingface.co/datasets/xbb083/BrainBench) | BrainBench: Benchmarking LLMs for Comprehensive EEG Understanding (xbb083) | `EEG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | — | — / — | `open_direct` | other | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-qa:eeg-agent-benchmark](https://huggingface.co/datasets/whhhy123/EEGAgentBenchmark) | EEGAgentBench: Short- and Long-Horizon EEG Analysis Agent Benchmark | `EEG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | 1,072 | — / 477 | `open_direct` | other | `standalone_not_in_master_v1` | `primary_page_verified` |
| [eeg-qa:neurolm](https://github.com/935963004/NeuroLM) | NeuroLM (Text-Aligned EEG Tokenization & Multi-Task Instruction Tuning) | `EEG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | — | — / — | `open_direct` | not_reported | `eeg-other:tuh_tueg` | `primary_page_verified` |
| [eeg-qa:thought2text](https://github.com/abhijitmishra/Thought2Text) | Thought2Text (Visual-Stimuli EEG to LLM Text Descriptions) | `EEG` | `llm_or_template_qa_caption` | `llm_synthesized` | en | — | 6 / — | `open_direct` | MIT | `standalone_not_in_master_v1` | `primary_page_verified` |
| [wearable-qa:pulselm](https://huggingface.co/datasets/Manhph2211/PulseLM) | PulseLM: Foundation Dataset & Benchmark for PPG-Text Learning | `PPG` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | 2,500,000 | — / 1,000,000 | `open_registration` | not_reported | `standalone_not_in_master_v1` | `primary_page_verified` |
| [wearable-qa:wearableqa](https://huggingface.co/datasets/facebook/WearableQA) | Meta WearableQA (Real-World Longitudinal Wearable + Blood Biomarkers Benchmark) | `Multimodal_Autonomic` | `llm_or_template_qa_caption` | `template_derived_from_clinical` | en | 4,084 | 200 / — | `open_direct` | cc-by-nc-4.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [wearable-qa:opentslm](https://github.com/StanfordBDHG/OpenTSLM) | OpenTSLM (HAR-CoT, Sleep-CoT, ECG-QA-CoT Framework & Suite) | `Multimodal_Autonomic` | `llm_or_template_qa_caption` | `llm_synthesized` | en | — | — / — | `open_registration` | MIT | `ecg:ptb-xl, ecg:mimic-iv-ecg` | `primary_page_verified` |
| [wearable-qa:time-mqa-tsqa](https://huggingface.co/datasets/Time-MQA/TSQA) | Time-MQA / TSQA (Multi-Domain Time-Series QA — Partial Healthcare Subset) | `Multimodal_Autonomic` | `llm_or_template_qa_caption` | `llm_synthesized` | en | 200,000 | — / — | `open_registration` | apache-2.0 | `standalone_not_in_master_v1` | `primary_page_verified` |
| [wearable-qa:sensorlm](https://arxiv.org/abs/2506.09108) | Google SensorLM Wearable Sensor-Language Corpus (CLOSED / PROPRIETARY) | `Multimodal_Autonomic` | `llm_or_template_qa_caption` | `llm_synthesized` | en | — | 103,000 / — | `closed_not_public` | not_reported | `standalone_not_in_master_v1` | `paper_only_needs_portal_check` |
| [wearable-qa:sensorllm-sensorqa](https://huggingface.co/datasets/zechenli03/sensor_qa_data) | SensorLLM / SensorQA (zechenli03/sensor_qa_data — IMU/Motion HAR) | `Multimodal_Autonomic` | `llm_or_template_qa_caption` | `llm_synthesized` | en | — | — / — | `open_direct` | not_reported | `standalone_not_in_master_v1` | `primary_page_verified` |

## 六、其他健康日志 / 问卷条目

| dataset_id | 名称 | 模态 | 文本类型 | 来源真实性 | 语种 | 文本条目数 | 主体/记录 | 获取门槛 | 许可 | 关联 Master v1.0 | 核验 |
|---|---|---|---|---|---|---:|---:|---|---|---|---|
| [sleep-qa:sleepqa-bojic](https://github.com/IvaBojic/SleepQA) | SleepQA (Text-Only Sleep Health Coaching Extractive QA — NO Waveforms) | `Clinical_Text` | `health_log_or_questionnaire_text` | `human_stimulus_or_transcript` | en | 5,000 | — / — | `open_direct` | not_reported | `standalone_no_waveform` | `primary_page_verified` |

## 七、与 Master v1.0 波形主库的无重复拼接指南

| 典型联合任务 | 主波形表（Master v1.0 `global_id`） | 本轨文本/报告/QA 层（`dataset_id`） | 拼接主键（`join_key_or_alignment`） | 门槛 |
|---|---|---|---|---|
| 12 导联 ECG + 医师/设备诊断语句 | `ecg:ptb-xl` | `ecg-text:ptb-xl` / `ecg-qa:ecg-qa` | `ptbxl_database.csv` `ecg_id` | `open_direct` |
| 80 万 12 导联 ECG + 真实出院/放射报告 | `ecg:mimic-iv-ecg` | `ecg-text:mimic-iv-note` | `subject_id` + `hadm_id` + `waveform_note_links.csv` | `credentialed_dua` |
| 80 万 ECG + 特征锚定 GPT-4o 解读 | `ecg:mimic-iv-ecg` | `ecg-qa:meeti` | `record_list.csv` `subject_id` + `file_name` | `open_direct` |
| 1160 万 ECG + GE 12SL/医师复核/ICD | `ecg:heedb-bdsp` | `ecg-text:heedb-ecg-bdsp` | `BDSPPatientID` + `EUH/MGH` 路径 | `credentialed_dua` |
| 28.4 万临床 EEG + 病历报告 | `eeg-other:bdsp_heedb` | `eeg-text:bdsp-heedb-eeg` + `bdsp-lens-normative` | BIDS `sub-` + 报告时间戳就近对齐 | `credentialed_dua` |
| 21.2 万 h 居家动态 EEG + 技师/病程/影像报告 | *待补入 Master v2.0* | `eeg-text:bdsp-neurotech-eeg` | BIDS `sub-` + `studies.csv`/`clinical_encounters.csv` | `credentialed_dua` |
| 10,282 患者 ICU 波形 + 自由文本病程 | `ppg:physionet_mimic3wdb_matched` | `icu-text:mimic-iii-notes` | `SUBJECT_ID` | `credentialed_dua` |
| 急诊多模态波形 + 放射报告 | `ppg:physionet_mc_med` | `icu-text:mc-med` | `rads.csv` + `visits.csv` | `credentialed_dua` |
| 儿科 PSG + 技师描述与纵向 EHR | `multimodal-psg-eog:nsrr:nchsdb` | `sleep-text:nchsdb` | `Sleep_Data` EDF/WFDB 同名主键 | `credentialed_dua` |
| 中文自然阅读/朗读/听觉 + 脑电语义对齐 | `openneuro-eeg:ds004952` | `eeg-lang:chineseeeg` / `chineseeeg-2` | `derivatives/novels/` + trigger / 同步音频 | `open_direct` |
| 腕部 sEMG + 英文打字/手写文本真值 | `emg:meta_emg2qwerty` | `emg-text:meta-emg2qwerty` / `meta-gni` | 同 HDF5 + `stages` / 按键时间戳 | `open_direct` (NC) |

## 八、已排除 / 易混淆非配对文本清单（不计入主表）

| 候选资源 | 实测排除原因（2026-12-22 核验） |
|---|---|
| `BrainGPT/BrainBench_GPT-4_v0.1.csv` | 仅含 100 条神经科学论文摘要对错对比（`original_abstract` vs `incorrect_abstract`），无 EEG 信号 |
| `BioMedIA-MBZUAI/CardioBench` (`arXiv:2510.00520`) | 8 套超声心动图（Echocardiography）影像基准，非生理波形/文本 |
| `facebook/wearable-ai` (`cc-by-nc-4.0`) | HF 标签为 `video-text-to-text` / `visual-question-answering`（视频问答），非 PPG/ECG/IMU 波形 |
| `NMT Scalp EEG` (`Zenodo 21629135`, CC BY 4.0) | 2,417 条 / 625 h 仅有 normal/abnormal 二分类标签与人口学字段，无自由文本临床报告（细粒度异常事件版已单列 `eeg-text:nmt-events`） |
| `kazi420/ptbxl-ecg_report` / `willxxy/*` 重复镜像 | 社区二次封装/镜像（仅保留代表性 `willxxy/ecg-qa-cot` 与 `fsl-ecg-qa` 并注明衍生源，避免重复计入） |
| `Emulated-Inc/silent-speech-emg-decoding` | 字节级镜像（`file mirror`），正本已收 `emg-text:gaddy-silent-speech`（Zenodo 4064409） |
| `moriartyJM/ChineseEEG-2_audio` | 音频伴随镜像，正本已收 `eeg-lang:chineseeeg-2` |

## 九、可复现校验命令

```powershell
python -B audit_signal_text.py --verify
python -B audit_signal_text.py --self-test
```
