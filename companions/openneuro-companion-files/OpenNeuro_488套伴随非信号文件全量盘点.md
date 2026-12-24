# OpenNeuro 488 套固定快照伴随非信号文件全量盘点报告

> 生成时间：2026-12-22T02:54:40+00:00 ｜ 固定快照基线：488 套 `id@tag`（与 `openneuro-eeg/完整调研证据.json` 完全一致）
> 覆盖范围：**全树 `938,347` / `938,347` 条路径（100.00%）** + **`929` / `929` 份 ≤200 KB `participants/phenotype` 表头与字典** + **缓存文本 `64,980` 条（488/488 套含可读 README/CHANGES，57,661 条含 TaskName/Description/Instructions）**
> 数据源边界声明：`openneuro-eeg/` 原目录保持只读未改动；本轮获授权通过 OpenNeuro GraphQL 只读补齐 `audit_fetch.py:94-97` 曾过滤丢弃的 **`249,072`** 条路径与 ≤200 KB `participants.tsv`（表头+行数+低基数摘要）、`participants.json`、`phenotype/*.json`，**未下载任何信号波形**，也**未拉取 `phenotype/*.tsv` 正文或 `stimuli/*` 媒体正文**。

## 一、全树 938,347 条路径文件生态总图（含昨日过滤差额对账）

### 1.1 与昨日波形缓存的对账

| 口径 | 数据集数 | 路径数 | 占全树比例 | 说明 |
|---|---:|---:|---:|---|
| OpenNeuro 488 套固定快照全树（本轮补齐） | 488 | 938,347 | 100.00% | 与 `完整调研证据.json` `tree_n` 逐套核对 0 差异 |
| 昨日 `openneuro-eeg/audit-cache/trees/` 过滤后缓存 | 488 | 689,275 | 73.46% | 仅保留 `sub-*`、根 `README`/`CHANGES` 及含 `eeg` 的衍生/原始目录 |
| **本轮新补回的非信号伴随路径** | **488** | **249,072** | **26.54%** | 包含 `participants.tsv/json`、`phenotype/`、`stimuli/`、`code/`、`dataset_description.json`、`LICENSE*` 及非 EEG `derivatives/`、`sourcedata/` |
| 原缓存子集缺失核验 | 488 | 0 | 0.00% | 昨日 689,275 条路径 100% 为本轮全树子集 |

### 1.2 16 类互斥文件生态统计（逐路径唯一归类，合计 = 938,347）

| 主分类 | 文件数 | 占比 | 已知字节 (GB) | 说明 |
|---|---:|---:|---:|---|
| `eeg_primary_and_sidecars` | 358,491 | 38.20% | 28067.51 | `sub-*/eeg/**` 主波形/侧车与根级继承 `task-*_eeg.json` |
| `events_and_stim_tables` | 140,046 | 14.92% | 4.55 | `*_events.tsv/.json/.csv` 与 `*_stim.tsv.gz/.json` |
| `stimuli_assets` | 120,626 | 12.86% | 105.04 | 顶层 `stimuli/**` 图像/视频/音频/文本/对齐/实验脚本 |
| `derivatives` | 102,334 | 10.91% | 4770.28 | `derivatives/**` 预处理/特征/模型输出（含嵌套） |
| `sourcedata` | 60,496 | 6.45% | 1714.66 | `sourcedata/**` 原始设备文件/备份（含嵌套） |
| `spatial_electrode_geometry` | 48,056 | 5.12% | 64.92 | `*_electrodes.tsv`、`*_coordsystem.json`、`pos/`、`headmodel/` |
| `other_non_eeg_modalities` | 44,473 | 4.74% | 3341.04 | `sub-*/` 下 MRI/fMRI/MEG/NIRS/iEEG/EMG/ECG/Motion/眼动/视频等 |
| `behavioral_logs` | 30,829 | 3.29% | 72.94 | `sub-*/beh\|behavior/**` 及 `*_responses.csv`/`.iqdat` |
| `root_clinical_tables` | 20,216 | 2.15% | 0.01 | 根级 `participants.tsv/json` 与 `sessions/scans.tsv/json` |
| `code_and_scripts` | 7,710 | 0.82% | 7.43 | 顶层 `code/**`（大小写不敏感）分析/范式代码 |
| `documentation_governance` | 1,460 | 0.16% | 0.00 | 根级 `dataset_description.json`、`README*`、`CHANGES*`、`LICENSE*`、`*.pdf/docx/md` |
| `special_companion_dirs` | 1,425 | 0.15% | 8.65 | 非标准顶层伴随目录（`textdataset/`、`QuestionnaireResponses/`、`annotation/`、`quiz/` 等 8 处） |
| `repo_vcs_governance` | 1,164 | 0.12% | 0.00 | `.datalad/**`、`.gitattributes`、`.bidsignore`、`datacite.yml` |
| `hidden_appledouble_junk` | 739 | 0.08% | 0.01 | `._*`、`__MACOSX`、`.DS_Store`、`Thumbs.db`、`.Rhistory`（已单列剔除） |
| `phenotype_batteries` | 175 | 0.02% | 0.00 | 顶层 `phenotype/**` 临床/心理/认知问卷表与字典 |
| `other_uncategorized` | 107 | 0.01% | 0.40 | 其他未归入上述目录的零星文件 |

> **垃圾/隐藏文件单列核计**：共 **`739`** 个隐藏垃圾文件（分布于 `33` 套数据集）：`__MACOSX`=252、`.ds_store`=242、`AppleDouble`=207、`thumbs.db`=36、`.rhistory`=1、`desktop.ini`=1。全部从信号与伴随资产统计中剥离，零虚增。

### 1.3 数据集级关键伴随资产覆盖率（分母 = 488）

| 伴随资产 | 昨日缓存可见套数 | **本轮全树实测套数** | 覆盖率 | 文件总数 | 关键实测信息 |
|---|---:|---:|---:|---:|---|
| `dataset_description.json` | 0（25 见许可复核） | **488** | 100.0% | 488 | 全部 488 套固定快照根描述文件在树 |
| `participants.tsv` | 0 | **456** | 93.4% | 456 | 已拉取 **456/456** 表头，合计 **26,717** 名被试行 |
| `participants.json` | 0 | **386** | 79.1% | 386 | 已拉取 **386/386** 字典，0 JSON 解析错误 |
| `phenotype/**` 问卷电池 | 0 | **20** | 4.1% | 175 | 87 `.tsv` + 87 `.json`（87/87 已拉取字典）+ 1 `.png` |
| `events.tsv`（raw 侧实证） | 432（混入 json-only） | **433** | 88.7% | 101,817 | 另有 `events.json`-only：**3** 套（ds003810, ds004200, ds005079，合计 `has_events_files=436`）；`derivatives/` 内含 `*_events.tsv`：15 套（如 `ds003555`=227）；`*_stim.tsv.gz/.json`：2 套（4,372 文件） |
| `stimuli/**` 多媒体刺激 | 0 | **106** | 21.7% | 120,626 | 图 87,718 / 视 21,633 / 音 2,041 / 文本对齐 865 |
| `sub-*/beh\|behavior/**`（互斥归类） | 52 | **51** | 10.5% | 30,829 | 互斥口径（`events` 优先于 `beh`，含 `ds006803` 无 `beh/` 目录之 `*_responses.csv`）；**全树任意 `beh`/`behavior`/`behavioral` 子目录=`61` 套**，raw `sub-*/beh` 子目录=`52` 套 |
| `electrodes.tsv` | 216 | **216** | 44.3% | 25,299 | `coordsystem.json`：193 套 |
| `sessions.tsv` / `scans.tsv` | 24 / 153 | **25 / 153** | 5.1% / 31.4% | — | 纵向会话/扫描元表 |
| `derivatives/**` | 61 (42,815) | **135** | 27.7% | 102,334 | 较昨日多发现 74 套、59,535 文件 |
| `sourcedata/**` | 13 (3,674) | **71** | 14.5% | 60,496 | 较昨日多发现 57 套、56,329 文件 |
| `code/**` | 0 | **163** | 33.4% | 7,710 | 实验/预处理/分析代码 |
| 根级 `LICENSE*` | 0 | **11** | 2.3% | — | 其余数据集许可字段位于 `dataset_description.json` |
| 非标准顶层伴随目录 | 0 | **6** | 1.2% | 1,425 | 含 `textdataset/`、`annotation/`、`quiz/`、`QuestionnaireResponses/` |

### 1.4 昨日 `openneuro_eeg_summary_for_master.jsonl` 的重要口径纠偏

- 昨日主表汇总将 **488/488** 套全部标为 `has_diagnostic_text = false`（理由是未扫描文本与表头）。
- 本轮经实证挖掘发现：**37** 套包含明确**人类疾病/患者队列**证据（已剥离动物实验 **1** 套［`ds003380` 11 头幼猪］、健康志愿者麻醉实验 **1** 套［`ds005620`］、遗传/家族风险健康队列 **1** 套［`ds004796` PEARL-Neuro，含 87 列血常规/APOE/CVLT］，并过滤否定句、排除章节、参考文献、背景引文、双极导联、`PD=photodiode`、`keystroke` 与 ASRS 筛查阈值）；另有 **67** 套为健康/社区人群附带精神/情绪/睡眠/认知/ADHD 自评量表（含 `ds005863`、`ds006018` `ASRS-V1.1` 阈值）；**149** 套提及或附带问卷/评估量表；**20** 套含正式 BIDS `phenotype/` 目录。
- **严格口径区分（不夸大）**：上述临床标签属于 **结构化表头/量表/分组或 README 描述**（`structured_clinical_or_phenotype` / `scale_questionnaire_only` / `readme_clinical_description`），**不等价于 MIMIC/TUH 那种自由文本神经科/放射科临床报告**；其中仅 **0** 套在文本中提及自由文本报告/病历字样（详见下文逐条核验）。

## 二、临床 / 疾病人群队列清单（已严格过滤否定句、参考文献与导联伪阳性）

> 共识别出 **37** 套存在正向疾病/患者队列证据的数据集（总计拒收伪阳性/否定句命中 `109` 条日志样本，分类统计：`{"guided_imagery_not_language": 30, "background_motivation": 18, "json_dictionary_or_template": 51, "reference_line": 3, "negated_or_excluded": 5, "exclusion_section": 1, "interviewer_read_aloud": 1}`）。

### 2.1 按 9 大疾病类别分布

| 疾病类别 | 命中的数据集数 | 数据集 ID |
|---|---:|---|
| `epilepsy_seizure` | 4 | `ds001785`, `ds003555`, `ds004752`, `ds005873` |
| `parkinson` | 15 | `ds002778`, `ds003194`, `ds003195`, `ds003490`, `ds003506`, `ds003509`, `ds004574`, `ds004579`, `ds004580`, `ds004584`, `ds007020`, `ds007526`, `ds007864`, `ds007865`, `ds008875` |
| `alzheimer_dementia_mci` | 4 | `ds003800`, `ds004504`, `ds005048`, `ds006036` |
| `schizophrenia_psychosis` | 5 | `ds003944`, `ds003947`, `ds004000`, `ds004367`, `ds004368` |
| `depression_mdd_bipolar` | 0 | — |
| `adhd_autism_dev` | 2 | `ds007629`, `ds009097` |
| `stroke_tbi_coma_anesthesia` | 6 | `ds003522`, `ds003523`, `ds005114`, `ds007314`, `ds007315`, `ds007801` |
| `sleep_disorders` | 0 | — |
| `tinnitus_chronic_pain` | 1 | `ds006921` |

### 2.2 临床/患者队列逐套证据表（附原文摘录与 `participants.tsv`/`phenotype/` 实测情况）

| 数据集 (`id@tag`) | 疾病标签 | 被试数 (主/表行) | `participants.tsv` 临床列 | `phenotype/` | 原文证据摘录（含来源） |
|---|---|---|---|---|---|
| `ds001785@1.1.1` | epilepsy_seizure | 18 / 18 | 有表无临床列 | — | [changes:CHANGES] "- Added patient with epilepsy" |
| `ds002778@1.0.5` | parkinson | 31 / 31 | MMSE, disease_duration | — | [readme:README] "...ld strongly advice to be corrected before submission to a publication would be using machine learning to classify Par" |
| `ds003194@1.0.4` | parkinson | 15 / 15 | 有表无临床列 | — | [readme:README] "In a double-blind randomized placebo (https://clinicaltrials.gov/ number NCT04110678) twenty-five PD patients were assig" |
| `ds003195@1.0.4` | parkinson | 10 / 10 | 有表无临床列 | — | [readme:README] "In a double-blind randomized placebo (https://clinicaltrials.gov/ number NCT04110678) twenty-five PD patients were assig" |
| `ds003490@1.1.0` | parkinson | 50 / 50 | sess1_Med, sess2_Med | — | [readme:README] "Rest and 3 stimulus auditory oddball data with 25 Parkinson patients and 25 matched controls.  Some more subjects are in" |
| `ds003506@1.1.0` | parkinson | 56 / 56 | sess1_Med, sess2_Med | — | [readme:README] "Reinforcement learning task with 28 Parkinson patients and 28 matched controls.  Task with volitional and instucted choi" |
| `ds003509@1.1.0` | parkinson | 56 / 56 | sess1_Med, sess2_Med | — | [readme:README] "Simon conflict task with cost of conflict reinforcement manipulation.   28 Parkinson patients and 28 matched controls.  " |
| `ds003522@1.1.0` | stroke_tbi_coma_anesthesia | 96 / 96 | 有表无临床列 | — | [readme:README] "3 stimulus auditory oddball data in control, sub-acute mild TBI, and chronic TBI.   Rest data is also included.   3AOB d" |
| `ds003523@1.1.0` | stroke_tbi_coma_anesthesia | 91 / 91 | 有表无临床列 | — | [readme:README] "Visual working memory in control & sub-acute mild TBI.   Mind wandering probes were inserted between trials.       **DAT" |
| `ds003555@1.0.1` | epilepsy_seizure | 30 / 30 | pathology | — | [readme:README] "# Dataset of EEG recordings containing HFO markings for 30 pediatric patients with epilepsy" |
| `ds003800@1.0.0` | alzheimer_dementia_mci | 13 / 13 | MMSE | — | [readme:README] "...ntrain the brain oscillations through synthetic auditory stimulation conducted on a group of elderly suffering from d" |
| `ds003944@1.0.1` | schizophrenia_psychosis | 82 / 82 | 有表无临床列 | 18文件 | [readme:README] "Resting EEG and MEG data was gathered for two independently collected samples of healthy and First Episode Psychosis (FE" |
| `ds003947@1.0.1` | schizophrenia_psychosis | 61 / 61 | 有表无临床列 | 18文件 | [readme:README] "Resting EEG and MEG data was gathered for two independently collected samples of healthy and First Episode Psychosis (FE" |
| `ds004000@1.0.0` | schizophrenia_psychosis | 43 / 43 | 有表无临床列 | — | [readme:README] "This is a schizophrenia in ultimatum game task study for Fribourg University. Participants were asked to play the UG in " |
| `ds004367@1.0.2` | schizophrenia_psychosis | 40 / 40 | 有表无临床列 | — | [readme:README] "The study was approved by the ethical committee Sud Méditérannée II (217 R01). Twenty individuals with a schizophrenia s" |
| `ds004368@1.0.2` | schizophrenia_psychosis | 39 / 39 | 有表无临床列 | — | [readme:README.txt] "The study was approved by the ethical committee Sud Méditérannée II (217 R01). Twenty individuals with a schizophrenia s" |
| `ds004504@1.0.9` | alzheimer_dementia_mci | 88 / 88 | MMSE | — | [readme:README] "Participants: 36 of them were diagnosed with Alzheimer's disease (AD group), 23 were diagnosed with Frontotemporal Demen" |
| `ds004574@1.0.0` | parkinson | 146 / 146 | MOCA, UPDRS | — | [readme:README] "This experiment includes 146 subjects: 98 individuals with Parkinsons disease," |
| `ds004579@1.0.0` | parkinson | 139 / 139 | MOCA, UPDRS | — | [readme:README] "This experiment includes 139 subjects: 94 individuals with Parkinsons disease," |
| `ds004580@1.0.0` | parkinson | 147 / 147 | MOCA, UPDRS | — | [readme:README] "This experiment includes 146 subjects: 98 individuals with Parkinsons disease," |
| `ds004584@1.0.0` | parkinson | 149 / 149 | MOCA, UPDRS | — | [readme:README] "This experiment includes 149 subjects: 100 individuals with Parkinsons disease," |
| `ds004752@1.0.1` | epilepsy_seizure | 15 / 15 | pathology | — | [readme:README] "### Dataset of intracranial EEG, scalp EEG and beamforming sources from human epilepsy patients performing a verbal work" |
| `ds005048@1.0.1` | alzheimer_dementia_mci | 35 / 35 | MMSE | — | [readme:README] "...ntrain the brain oscillations through synthetic auditory stimulation conducted on a group of elderly suffering from d" |
| `ds005114@1.0.0` | stroke_tbi_coma_anesthesia | 91 / 91 | 有表无临床列 | — | [readme:README] "Dot Probe Continuous Performance Task in control & sub-acute mild TBI.   Published here: https://pubmed.ncbi.nlm.nih.gov" |
| `ds005873@1.1.0` | epilepsy_seizure | 125 / 125 | 有表无临床列 | — | [readme:README] "...ticenter, prospective study, was carried out to validate the Sensor Dot device in adult and pediatric patients with e" |
| `ds006036@1.1.0` | alzheimer_dementia_mci | 88 / 88 | MMSE | — | [readme:README] "This dataset provides complementary material to the previously published dataset named “A dataset of EEG recordings from" / [participants_tsv_vals:participants.tsv] "Confirmed same 88-subject AD/FTD/HC cohort as ds004504 (Group={A:36, C:29, F:23}, MMSE)" |
| `ds006921@1.1.1` | tinnitus_chronic_pain | 38 / 38 | 有表无临床列 | 3文件 | [readme:README.md] "# High Density Resting State EEG of Phantom Limb Pain and Controls" |
| `ds007020@1.0.0` | parkinson | 94 / 94 | 有表无临床列 | — | [readme:README.md] "This dataset contains de-identified resting-state EEG recordings from individuals with Parkinson’s disease (PD) and age-" |
| `ds007314@1.0.0` | stroke_tbi_coma_anesthesia | 2 / 2 | handedness, stroke_years_ago | — | [readme:README] "**Title:** Transcranial Alternating Current Stimulation (tACS) for Patients with Post-Stroke Anomia: Preliminary Data on" |
| `ds007315@1.0.1` | stroke_tbi_coma_anesthesia | 2 / 2 | handedness, stroke_years_ago | — | [readme:README] "**Title:** Transcranial Alternating Current Stimulation (tACS) for Patients with Post-Stroke Anomia: Preliminary Data on" |
| `ds007526@1.0.2` | parkinson | 144 / 144 | disease_duration, moca, updrs_part_iii, updrs_total | — | [readme:README.md] "# PD-EEG: Resting-State & Walking EEG in Parkinson's Disease" |
| `ds007629@1.3.0` | adhd_autism_dev | 1 / 44 | adhd | — | [participants_json:participants.json] "adhd: Diagnosis of ADHD" |
| `ds007801@1.0.0` | stroke_tbi_coma_anesthesia | 80 / 80 | 有表无临床列 | — | [readme:README] "...s automatically converted to BIDS format using MATLAB. This dataset comprises 40 EEG recordings obtained from 35 stro" |
| `ds007864@1.0.0` | parkinson | 45 / 45 | 有表无临床列 | 12文件 | [readme:README] "the source dataset. The motor performance was assessed by two certified neurologists using the Unified Parkinson Disease" |
| `ds007865@1.0.0` | parkinson | 24 / 24 | 有表无临床列 | 12文件 | [readme:README] "...able in the source dataset. The motor performance was assessed by two certified neurologists using the Unified Parkin" |
| `ds008875@1.0.0` | parkinson | 252 / 252 | 有表无临床列 | — | [readme:README] "Resting-state EEG in Parkinson's disease and controls" |
| `ds009097@1.0.0` | adhd_autism_dev | 15 / 15 | 有表无临床列 | — | [readme:README] "Resting-state EEG of children with developmental dyslexia before and after 60 sessions of Auto Train Brain neurofeedback" |

### 2.3 非确诊患者队列单列（共 70 套：症状量表 67、风险基因健康队列 1、健康麻醉实验 1、动物实验 1）

| 数据集 (`id@tag`) | 状态分类 | 量表/特征标签 | `participants.tsv` 临床/量表列 | `phenotype/` | 原文/表头摘录 |
|---|---|---|---|---|---|
| `ds002893@2.0.0` | `symptom_scale_only` | cognitive_neuropsych_scale | — | — | [readme:README] "...n the Older group received a battery of neuropsychological tests to assure normal cognitive functioning, in" |
| `ds003380@1.0.0` | `animal_model_experimental` | — | — | — | [participants_tsv_col:participants.tsv] "This sedation, ischemia, recovery experiment contains 11 animals (juvenile pigs)." |
| `ds003474@1.1.0` | `symptom_scale_only` | anxiety_stress_scale, depression_scale | BDI, STAI | — | [participants_json:participants.json] "STAI: Speilberger Trait Anxiety Inventory score" |
| `ds003478@1.1.0` | `symptom_scale_only` | anxiety_stress_scale, depression_scale, psychiatric_general_scale | BDI, HamD, STAI | — | [participants_json:participants.json] "STAI: Speilberger Trait Anxiety Inventory score" |
| `ds003690@1.0.0` | `symptom_scale_only` | cognitive_neuropsych_scale | MoCA | — | [participants_json:participants.json] "MoCA: Montreal Cognitive Assessment-MoCA, a dementia screening tool, applied on the day of the EEG acquisition" |
| `ds003775@1.2.1` | `symptom_scale_only` | cognitive_neuropsych_scale | ravlt_1, ravlt_5, ravlt_del, ravlt_fp, ravlt_imm, ravlt_rec | — | [participants_json:participants.json] "ds_back: WAIS-IV Digit Span backward score" |
| `ds003838@1.0.6` | `symptom_scale_only` | cognitive_neuropsych_scale | — | — | [readme:README] "...man participants during 4 minutes of eyes-closed resting and during performance of a classic working memory" |
| `ds004105@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "Karolinska Sleepiness Scale (KSS), Visual Analog Scale of Fatigue (VAS-F)." |
| `ds004106@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [changes:CHANGES] "- Previously release in ESS format on https://cancta.net" |
| `ds004117@1.0.1` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "screen center for 1.2s followed by a 0.2s ISI:" |
| `ds004118@1.0.1` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "Karolinska Sleepiness Scale (KSS), Visual Analog Scale of Fatigue (VAS-F)." |
| `ds004119@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "Karolinska Sleepiness Scale (KSS), Visual Analog Scale of Fatigue (VAS-F)." |
| `ds004120@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "Task-Induced Fatigue Scale (TIFS), Karolinska Sleepiness Scale (KSS), Visual Analog Scale of Fatigue (VAS-F)." |
| `ds004121@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "Task-Induced Fatigue Scale (TIFS), Karolinska Sleepiness Scale (KSS), Visual Analog Scale of Fatigue (VAS-F)." |
| `ds004122@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "Karolinska Sleepiness Scale (KSS), Visual Analog Scale of Fatigue (VAS-F)." |
| `ds004123@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "Karolinska Sleepiness Scale (KSS), Visual Analog Scale of Fatigue (VAS-F)." |
| `ds004148@1.0.1` | `symptom_scale_only` | sleep_fatigue_scale | KSS_session1, KSS_session2, KSS_session3 | — | [participants_json:participants.json] "ESS_1stVisit: Overall score of the ESS during participants' first visit" |
| `ds004315@1.0.0` | `symptom_scale_only` | depression_scale | BDI | — | [participants_json:participants.json] "BDI: aggregated BDI of the participant" |
| `ds004317@1.0.3` | `symptom_scale_only` | depression_scale | BDI | — | [participants_json:participants.json] "BDI: aggregated BDI of the participant" |
| `ds004515@1.0.0` | `symptom_scale_only` | depression_scale | BDI | — | [participants_json:participants.json] "BDI: BDI of the participant" |
| `ds004595@1.0.0` | `symptom_scale_only` | depression_scale | BDI | — | [participants_json:participants.json] "BDI: BDI of the participant" |
| `ds004602@1.0.3` | `symptom_scale_only` | cognitive_neuropsych_scale | — | — | [eeg_json:sub-1002/ses-2/eeg/sub-1002_ses-2_task-stroop_eeg.json] "TaskName: stroop" |
| `ds004718@1.1.2` | `symptom_scale_only` | cognitive_neuropsych_scale | — | — | [readme:README] "...ognitive tasks were selected to assess participants’ cognitive abilities in various domains, including the " |
| `ds004796@1.1.0` | `risk_factor_healthy_cohort` | — | BDI, dementia_history_parents, other_diseases, thyroid_diseases | — | [participants_tsv_col:participants.tsv] "Healthy adult cohort with APOE/PICALM risk genes, dementia_history_parents, 87-col blood labs & CVLT (not AD p" |
| `ds004840@1.0.1` | `symptom_scale_only` | anxiety_stress_scale | burn_severity, medication | — | [readme:README] "- **Anxiety and Depression**: The Colombian version of the Hospital Anxiety and Depression Scale (HADS) was us" |
| `ds004902@1.0.8` | `symptom_scale_only` | anxiety_stress_scale, sleep_fatigue_scale | KSS_NS, KSS_SD, PSQI_GlobalScore, PSQI_item1, PSQI_item2, PSQI_item3 | — | [readme:README] "...ion was initiated in March 2019 and was terminated in December 2020. The detailed description of the datase" |
| `ds005095@1.0.2` | `symptom_scale_only` | anxiety_stress_scale | hardiness | — | [participants_json:participants.json] "PA: The result of the the Russian adaptation of State-Trait Anxiety Inventory (Hanin & Spielberger, 1983)" |
| `ds005296@1.0.1` | `symptom_scale_only` | sleep_fatigue_scale | Handedness | — | [readme:README] "...-verb agreement + semantic) violations, 30 word-order violations, and 60 control (correct) sentences. Sente" |
| `ds005305@1.0.1` | `symptom_scale_only` | cognitive_neuropsych_scale | Handedness | — | [readme:README] "Available Tasks: Resting-State, Antisaccade, Category-Switch, Color-Shape, Dual N-back, Keep-Track, Letter-Mem" |
| `ds005383@1.0.0` | `symptom_scale_only` | anxiety_stress_scale | — | — | [readme:README] "- For any questions or issues, please refer to the `README` file or contact the corresponding authors: Yanru B" |
| `ds005410@1.0.1` | `symptom_scale_only` | anxiety_stress_scale | STAI_state_post_cond, STAI_state_pre_cond, STAI_trait | — | [participants_json:participants.json] "STAI_trait: Trait anxiety from State-Trait Anxiety Inventory (STAI) (Spielberger, 1970)" |
| `ds005429@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | handedness | — | [eeg_json:sub-01/ses-MMN/eeg/sub-01_ses-MMN_task-Optimum1_eeg.json] "TaskDescription: Stimuli consisted of standard sounds and four different types of deviant sounds. All sounds w" |
| `ds005505@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005506@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005507@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005508@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005509@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005510@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005512@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005514@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005515@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005516@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | externalizing, full_pheno, internalizing, p_factor | — | [readme:README] "* **P-Factor, Attention, Internalization and Externalization:** Derived from the CBCL questionnaire, these fac" |
| `ds005520@1.0.1` | `symptom_scale_only` | psychiatric_general_scale | Attentional Impulsiveness, Lack of Emotional Awareness, Limited Access to Emotion Regulation Strategies, Motor Impulsiveness, Nonplanning Impulsiveness, Total Score (BIS-11) | — | [participants_json:participants.json] "Motor Impulsiveness: Motor Impulsiveness in BIS-11" |
| `ds005620@1.0.0` | `experimental_intervention_healthy` | — | — | — | [readme:README.txt] "# A Repeated Awakening Study Exploring the Capacity of Complexity Measures to Capture Dreaming During Propofol" |
| `ds005692@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README] "...count in how many (rare) trials in each block (~5 min) there were two median nerve stimuli in rapid success" |
| `ds005795@1.0.0` | `symptom_scale_only` | psychiatric_general_scale | handedness | — | [readme:README] "...ng https://github.com/cbinyu/pydeface). Additional data of the participants (T2 weighted images, button pre" |
| `ds005863@2.0.0` | `symptom_scale_only` | psychiatric_general_scale | Handedness | — | [participants_json:participants.json] "asrs1: Response to ASRS item 1 (trouble wrapping up final details of projects)" |
| `ds005907@1.0.0` | `symptom_scale_only` | depression_scale | BDI | — | [participants_json:participants.json] "BDI: BDI of the participant" |
| `ds005946@1.0.1` | `symptom_scale_only` | cognitive_neuropsych_scale | handedness | — | [participants_json:participants.json] "vocabulary_tot: Total score of the Vocabulary task of the Weschler Adult Intelligence Scale–Revised - WAIS-R; " |
| `ds006018@1.2.2` | `symptom_scale_only` | psychiatric_general_scale | ADHD_binary, Handedness | — | [participants_json:participants.json] "asrs1: Response to ASRS item 1 (trouble wrapping up final details of projects)" |
| `ds006095@1.0.0` | `symptom_scale_only` | cognitive_neuropsych_scale | MOCA, handedness | — | [participants_json:participants.json] "MOCA: Montreal Cognitive Assessment (MoCA)" |
| `ds006848@1.0.0` | `symptom_scale_only` | cognitive_neuropsych_scale, sleep_fatigue_scale | — | — | [readme:README] "...hannel EEG, electrocardiography (ECG), photoplethysmography (PPG), and behavioral data recorded from 30 hea" |
| `ds006861@1.0.2` | `symptom_scale_only` | depression_scale | — | — | [participants_json:participants.json] "CESD: Center for Epidemiologic Studies Depression Scale score, measuring depressive symptoms." |
| `ds006866@1.0.0` | `symptom_scale_only` | depression_scale | — | — | [participants_json:participants.json] "CESD: Center for Epidemiologic Studies Depression Scale score, measuring depressive symptoms." |
| `ds007176@1.0.2` | `symptom_scale_only` | cognitive_neuropsych_scale | MMSE | — | [participants_tsv_col:participants.tsv] "MMSE" |
| `ds007181@1.0.1` | `symptom_scale_only` | anxiety_stress_scale | — | — | [readme:README.md] "- Haolei Bai — ellebai83@gmail.com" |
| `ds007216@1.2.0` | `symptom_scale_only` | anxiety_stress_scale, depression_scale | gad7_score, phq9_score, stai_v1_score, stai_v2_score | — | [readme:README] "- State Trait Anxiety Inventory (STAI-S)" |
| `ds007221@1.0.3` | `symptom_scale_only` | anxiety_stress_scale | — | — | [readme:README.md] "/ `Questionnaire.xlsx` / Questionnaire texts and raw STAI responses /" |
| `ds007554@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | — | 4文件 | [readme:README] "- Phenotypic / subjective measures (Karolinska Sleepiness Scale, cognitive load ratings, demographics, handedn" |
| `ds007605@1.0.3` | `symptom_scale_only` | anxiety_stress_scale, cognitive_neuropsych_scale, sleep_fatigue_scale | facit_f_FS, moca, neurological_diseases_1, psqi_total_score | — | [readme:README.md] "... fatigue (Piper \& Cella, 2010). Anxiety and depression were assessed with the Hospital Anxiety and Depress" |
| `ds007609@1.0.0` | `symptom_scale_only` | anxiety_stress_scale, psychiatric_general_scale | — | 6文件 | [readme:README] "- STAI: State-Trait Anxiety Inventory (Spielberger et al., 1983)" |
| `ds007615@1.0.0` | `symptom_scale_only` | depression_scale, psychiatric_general_scale | — | 8文件 | [readme:README] "- Additional data include hormonal contraceptive use, menstrual cycle phase, depressive symptoms (BDI-II), imp" |
| `ds007647@1.0.1` | `symptom_scale_only` | anxiety_stress_scale, depression_scale, psychiatric_general_scale | handedness | 4文件 | [phenotype_file:phenotype/bai.json] "bai.json" |
| `ds007827@1.0.1` | `symptom_scale_only` | anxiety_stress_scale, depression_scale | bsi53_depression, gad7_total, handedness, phq9_total | — | [readme:README] "(family/friends/total), GAD-7, PSS-10, and PHQ-9. Variable definitions and" |
| `ds007964@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | handedness | — | [readme:README.txt] "...nnel EEG data from 20 observers as they viewed object images appearing at a rate of 3.33 Hz (image duration" |
| `ds007968@1.0.0` | `symptom_scale_only` | anxiety_stress_scale, depression_scale, psychiatric_general_scale | handedness | 4文件 | [phenotype_file:phenotype/bai.json] "bai.json" |
| `ds008037@1.0.2` | `symptom_scale_only` | pain_scale | — | — | [participants_json:participants.json] "Premotor_painRate: Pain rating for the premotor area (on a scale of 0 to 10).." |
| `ds008083@1.0.1` | `symptom_scale_only` | sleep_fatigue_scale | — | — | [readme:README.md] "2. fixation-only interstimulus interval (ISI; approximately 1000 ms);" |
| `ds008302@1.0.4` | `symptom_scale_only` | cognitive_neuropsych_scale | handedness | 2文件 | [readme:README] "In the verbal working memory task - adaptive digit span, participants were presented visually with sequences o" |
| `ds008711@1.0.0` | `symptom_scale_only` | sleep_fatigue_scale | Handedness | — | [readme:README] "...e screen for a duration of 400ms before appearing to slide to the right and be replaced by the next word in" |

## 三、语言 / 阅读 / 语音 / 文本刺激范式清单（EEG-to-Text / Brain-Language 宝库）

> 共识别出 **44** 套语言/语音/阅读/语义/文本刺激数据集（涵盖自然语音听觉、内心/想象语音、句子阅读、N400 语义判断、代码阅读与 `.TextGrid`/词级对齐标注）。

### 3.1 按范式类别分布

| 语言范式类别 | 命中的数据集数 | 数据集 ID |
|---|---:|---|
| `speech_listening_naturalistic` | 11 | `ds004369`, `ds004408`, `ds004718`, `ds004952`, `ds005340`, `ds005345`, `ds005408`, `ds006434`, `ds006576`, `ds008065`, `ds008834` |
| `speech_perception_phoneme_word` | 11 | `ds004279`, `ds004306`, `ds004408`, `ds004940`, `ds005385`, `ds006104`, `ds006434`, `ds008014`, `ds008834`, `ds008968`, `ds009097` |
| `speech_production_overt_covert_inner` | 14 | `ds003626`, `ds004196`, `ds004279`, `ds005170`, `ds005262`, `ds005982`, `ds006033`, `ds006104`, `ds006317`, `ds006465`, `ds007591`, `ds008895`, `ds008968`, `ds009147` |
| `reading_sentence_word_text` | 6 | `ds004771`, `ds005383`, `ds006260`, `ds007629`, `ds009147`, `ds009206` |
| `semantic_n400_lexical` | 8 | `ds003420`, `ds004306`, `ds004718`, `ds004860`, `ds004940`, `ds005383`, `ds006260`, `ds007955` |
| `bilingual_multilingual_language` | 8 | `ds003825`, `ds004718`, `ds004940`, `ds005383`, `ds006465`, `ds007629`, `ds007753`, `ds008968` |
| `code_reading_programming_lang` | 1 | `ds004771` |
| `subtitle_caption_story_narrative` | 10 | `ds004408`, `ds004718`, `ds005345`, `ds006437`, `ds007058`, `ds007753`, `ds007968`, `ds008257`, `ds008834`, `ds008968` |

### 3.2 高价值文本/对齐/语言数据集清单（精选含原文摘录与 `stimuli/`、`special_dir` 实测）

| 数据集 (`id@tag`) | 语言范式标签 | 被试数 | 刺激/特异伴随文件 | 原文摘录 |
|---|---|---:|---|---|
| `ds005345@1.0.1` | speech_listening_naturalistic, subtitle_caption_story_narrative | 26 | stim:audio=3; dir:annotation,quiz | [readme:README] "...to maintain fixation on a crosshair on the screen and minimize eye movements and head motions. The task involved" |
| `ds005170@1.1.2` | speech_production_overt_covert_inner, text_stimulus_or_transcript_assets | 5 | dir:json,textdataset | [readme:README] "This dataset is a Chinese imagined speech dataset with five participants, identified as sub-01 to sub-05. The datas" |
| `ds008834@1.0.4` | speech_listening_naturalistic, speech_perception_phoneme_word, subtitle_caption_story_narrative | 25 | stim:audio=50,binary_other=1,text=52; events=76 | [readme:README] "speakers during continuous speech perception and eyes-open rest. All participants" |
| `ds008968@1.1.0` | bilingual_multilingual_language, speech_perception_phoneme_word, speech_production_overt_covert_inner | 25 | stim:audio=20,text=21; events=152 | [readme:README] "EEG recorded while native Italian speakers listened to sentences, repeated" |
| `ds004408@1.0.8` | speech_listening_naturalistic, speech_perception_phoneme_word, subtitle_caption_story_narrative | 19 | stim:audio=20,text=21 | [readme:README] "... and then added to by another [^2] and contains EEG responses of healthy, neurotypical adults who listened to na" |
| `ds004771@1.0.0` | code_reading_programming_lang, reading_sentence_word_text | 61 | stim:code_experiment=2,text=14; events=62 | [readme:README] "EEG data for the Python reading task (acceptability judgments) described in [Kuo, C-H. and Prat, C.S. Programmers s" |
| `ds009206@1.0.1` | reading_sentence_word_text | 29 | stim:text=5; events=118 | [eeg_json:sub-001/eeg/sub-001_task-practice_eeg.json] "TaskDescription: Practice block before the recording (RSVP reading of example items)." |
| `ds009147@1.0.0` | reading_sentence_word_text, speech_production_overt_covert_inner | 38 | stim:binary_other=1,text=2; events=76 | [readme:README] "# Production effect in a remember/know paradigm: continuous EEG during study (aloud vs. silent reading) and recogni" |
| `ds003420@1.0.2` | semantic_n400_lexical | 23 | stim:code_experiment=4,image=127,text=2; events=184 | [readme:README] "* The spelling task always follow the naming task and its instruction was not given before the naming task was comp" |
| `ds008257@1.1.1` | subtitle_caption_story_narrative | 6 | stim:text=1; events=769 | [readme:README] "...he 102 video testing set 24 times. Each video is additionally human-annotated with 15 object labels, 5 scene lab" |
| `ds004718@1.1.2` | bilingual_multilingual_language, semantic_n400_lexical, speech_listening_naturalistic | 51 | — | [readme:README] "In the field of neurobiology of language, existing research predominantly focuses on data from a limited number of " |
| `ds005383@1.0.0` | bilingual_multilingual_language, reading_sentence_word_text, semantic_n400_lexical | 30 | events=480 | [readme:README] "- Participants: 30 healthy, right-handed individuals (average age: 22.07 years, standard deviation: 2.7 years; 18 f" |
| `ds004940@1.0.1` | bilingual_multilingual_language, semantic_n400_lexical, speech_perception_phoneme_word | 22 | stim:audio=419; events=46 | [readme:README] "Abstract: Language comprehension requires semantic processing of individual words and their context within a senten" |
| `ds006260@1.0.1` | reading_sentence_word_text, semantic_n400_lexical | 76 | stim:image=110; events=222 | [readme:README.txt] "...hic and 2) phonological errors were considered, 3) reading speed, expressed in words read per minute, and 4) rea" |
| `ds006434@1.2.0` | speech_listening_naturalistic, speech_perception_phoneme_word | 66 | stim:audio=60,binary_other=9; events=236 | [readme:README] "entitled "The auditory brainstem response to natural speech is not affected" |
| `ds004279@1.1.2` | speech_perception_phoneme_word, speech_production_overt_covert_inner | 56 | events=60 | [readme:README] "We investigated the neural signals recorded using a 64-channel EEG system during speech perception and silent speec" |
| `ds007753@2.0.0` | bilingual_multilingual_language, subtitle_caption_story_narrative | 41 | events=82 | [readme:README.md] "...in; three types of brain data (fMRI, MEG, and EEG) were acquired from separate groups of participants using the " |
| `ds006104@1.0.1` | speech_perception_phoneme_word, speech_production_overt_covert_inner | 24 | events=112 | [readme:README] "This dataset contains EEG recordings from a phoneme discrimination task with TMS." |
| `ds006465@2.0.0` | bilingual_multilingual_language, speech_production_overt_covert_inner | 20 | events=160 | [readme:README.md] "Participants: 20 healthy, right-handed individuals (average age: 24.55 years, standard deviation: 2.58 years; 11 fe" |
| `ds004306@1.0.2` | semantic_n400_lexical, speech_perception_phoneme_word | 12 | stim:audio=8,image=422; events=15 | [readme:README] "The task consisted of imagining and perceiving stimuli from three modalities; visual pictorial, visual orthographic" |
| `ds007629@1.3.0` | bilingual_multilingual_language, reading_sentence_word_text | 1 | events=5 | [readme:README] "...ng naturalistic reading with **span-level mind-wandering annotations**. ROAMM provides a benchmark for mind-wand" |
| `ds005385@1.0.3` | speech_perception_phoneme_word | 608 | events=6528 | [readme:README.md] "...s on visual attention, vigilance, stimulus-response conflict processing, updating and statistical learning, and " |
| `ds008014@1.0.0` | speech_perception_phoneme_word | 78 | events=234 | [eeg_json:sub-001/eeg/sub-001_task-control_eeg.json] "TaskDescription: Control condition with random syllable stream." |
| `ds006576@1.0.5` | speech_listening_naturalistic | 67 | events=1250 | [eeg_json:sub-104/eeg/sub-104_task-rest_eeg.json] "TaskDescription: Subjects were given an opportunity to nap or quietly rest while listening to a podcast." |
| `ds008065@1.0.1` | speech_listening_naturalistic | 62 | stim:binary_other=4955; events=130 | [readme:README] "This is the dataset for the paper: "Optimal parameters for measuring multiband auditory brainstem responses to cont" |
| `ds003825@1.2.0` | bilingual_multilingual_language | 50 | events=101 | [participants_json:participants.json] "native_english: Whether the participant was a native English speaker" |
| `ds004369@1.0.1` | speech_listening_naturalistic | 41 | stim:binary_other=12; events=82 | [changes:CHANGES] "- - included correlation values of speech envelope analysis (xcorr_max.mat)" |
| `ds007968@1.0.0` | subtitle_caption_story_narrative | 40 | events=41 | [readme:README] "# Narrative Reward" |
| `ds004860@1.0.0` | semantic_n400_lexical | 31 | events=32 | [readme:README.txt] "The experiment consists of a third-party moral judgment task integrated into a semantic judgment task (N400). Parti" |
| `ds005408@1.0.1` | speech_listening_naturalistic | 25 | stim:binary_other=2040; events=30 | [readme:README] "eNeuro: Polonenko, M. J., & Maddox, R. K. (2025). The effect of speech masking on the human subcortical response to" |
| `ds008895@1.1.0` | speech_production_overt_covert_inner | 16 | events=32 | [readme:README] "An EEG Dataset of Overt and Covert Speech Recorded with Tripolar Concentric Ring Electrodes" |
| `ds005340@1.0.4` | speech_listening_naturalistic | 15 | stim:binary_other=810; events=16 | [readme:README] "Melissa J. Polonenko, Ross K. Maddox; Fundamental frequency predominantly drives talker differences in auditory bra" |
| `ds009097@1.0.0` | speech_perception_phoneme_word | 15 | — | [readme:README] "highest absolute theta) followed by phoneme-grapheme multisensory learning; ~20 min per session, 3 sessions/week," |
| `ds005262@1.0.1` | speech_production_overt_covert_inner | 12 | — | [readme:README.md] "This dataset is a collection of Inner Speech EEG recordings from 12 subjects, 7 males and 5 females with visual cue" |
| `ds003626@2.1.2` | speech_production_overt_covert_inner | 10 | — | [readme:README] "Inner Speech Dataset." |
| `ds004952@1.2.2` | speech_listening_naturalistic | 10 | events=490 | [readme:README] "The experimental materials consist of two novels in Chinese, both in the genre of children's literature. The first " |
| `ds007058@1.2.0` | subtitle_caption_story_narrative | 10 | events=790 | [readme:README] "Participants viewed word stimuli forming naturalistic narratives, presented on a grey background with a central fix" |
| `ds006437@1.1.0` | subtitle_caption_story_narrative | 9 | events=28 | [readme:README] "a hypnotherapist integrates storytelling and deep" |
| `ds007591@1.0.3` | speech_production_overt_covert_inner | 9 | events=92 | [readme:README] "128-channel EEG recordings during speech production tasks." |
| `ds007955@1.0.0` | semantic_n400_lexical | 9 | events=18 | [readme:README.md] "* Semantic similarity measures between consecutive words" |
| `ds004196@2.0.2` | speech_production_overt_covert_inner | 4 | events=20 | [readme:README] "Bimodal dataset on Inner Speech" |
| `ds005982@1.0.0` | speech_production_overt_covert_inner | 3 | events=11 | [readme:README] "# Inner Speech EEG-fMRI Dataset" |
| `ds006033@1.0.3` | speech_production_overt_covert_inner | 3 | events=11 | [readme:README] "# Inner Speech EEG-fMRI Dataset" |
| `ds006317@1.1.1` | speech_production_overt_covert_inner | 2 | events=128 | [readme:README] "This dataset is a imagined speech dataset with two participants, identified as sub-01 to sub-02. The dataset includ" |

## 四、`phenotype/` 问卷电池、`stimuli/`、`events.tsv`、`derivatives/`、`code/` 与特异目录全量统计

### 4.1 全部 20 套含 `phenotype/` 目录的数据集

| 数据集 (`id@tag`) | `.tsv` | `.json` | 文件列表（前 10 个） | 疾病/量表标签 |
|---|---:|---:|---|---|
| `ds003944@1.0.1` | 9 | 9 | `bprs.json`, `bprs.tsv`, `gafgas.json`, `gafgas.tsv`, `hollingshead.json`, `hollingshead.tsv`, `matrics.json`, `matrics.tsv`, `medication.json`, `medication.tsv` 等18个 | schizophrenia_psychosis |
| `ds003947@1.0.1` | 9 | 9 | `bprs.json`, `bprs.tsv`, `gafgas.json`, `gafgas.tsv`, `hollingshead.json`, `hollingshead.tsv`, `matrics.json`, `matrics.tsv`, `medication.json`, `medication.tsv` 等18个 | schizophrenia_psychosis |
| `ds005662@2.0.1` | 4 | 4 | `EQ_data.json`, `EQ_data.tsv`, `IRI_data.json`, `IRI_data.tsv`, `MTS_data.json`, `MTS_data.tsv`, `VT_data.json`, `VT_data.tsv` | — |
| `ds006921@1.1.1` | 1 | 1 | `PLPlocation.png`, `pain-questionnaire_sessions.json`, `pain-questionnaire_sessions.tsv` | tinnitus_chronic_pain |
| `ds007322@1.0.1` | 3 | 3 | `mppus_responses.json`, `mppus_responses.tsv`, `other_responses.json`, `other_responses.tsv`, `sas_responses.json`, `sas_responses.tsv` | — |
| `ds007537@2.0.2` | 2 | 2 | `mppus.json`, `mppus.tsv`, `sas.json`, `sas.tsv` | — |
| `ds007554@1.0.0` | 2 | 2 | `cognitive_load.json`, `cognitive_load.tsv`, `kss_values.json`, `kss_values.tsv` | sleep_fatigue_scale |
| `ds007609@1.0.0` | 3 | 3 | `bis.json`, `bis.tsv`, `stai.json`, `stai.tsv`, `tipi.json`, `tipi.tsv` | anxiety_stress_scale, psychiatric_general_scale |
| `ds007615@1.0.0` | 4 | 4 | `bdi.json`, `bdi.tsv`, `hc_usage.json`, `hc_usage.tsv`, `lifestyle.json`, `lifestyle.tsv`, `upps.json`, `upps.tsv` | depression_scale, psychiatric_general_scale |
| `ds007647@1.0.1` | 2 | 2 | `bai.json`, `bai.tsv`, `phq9.json`, `phq9.tsv` | anxiety_stress_scale, depression_scale, psychiatric_general_scale |
| `ds007822@1.0.0` | 1 | 1 | `Response_by_Subject.json`, `Response_by_Subject.tsv` | — |
| `ds007823@1.0.3` | 1 | 1 | `neurological_assesment.json`, `neurological_assesment.tsv` | — |
| `ds007864@1.0.0` | 6 | 6 | `clinical_ses-1.json`, `clinical_ses-1.tsv`, `clinical_ses-2.json`, `clinical_ses-2.tsv`, `cognition_ses-1.json`, `cognition_ses-1.tsv`, `cognition_ses-2.json`, `cognition_ses-2.tsv`, `motor_ses-1.json`, `motor_ses-1.tsv` 等12个 | parkinson |
| `ds007865@1.0.0` | 6 | 6 | `clinical_ses-1.json`, `clinical_ses-1.tsv`, `clinical_ses-2.json`, `clinical_ses-2.tsv`, `cognition_ses-1.json`, `cognition_ses-1.tsv`, `cognition_ses-2.json`, `cognition_ses-2.tsv`, `motor_ses-1.json`, `motor_ses-1.tsv` 等12个 | parkinson |
| `ds007968@1.0.0` | 2 | 2 | `bai.json`, `bai.tsv`, `phq9.json`, `phq9.tsv` | anxiety_stress_scale, depression_scale, psychiatric_general_scale |
| `ds008082@1.0.0` | 2 | 2 | `Clinical , Psychiatry and Demographic.json`, `Clinical , Psychiatry and Demographic.tsv`, `neurological_assesment.json`, `neurological_assesment.tsv` | — |
| `ds008302@1.0.4` | 1 | 1 | `nasa_tlx.json`, `nasa_tlx.tsv` | cognitive_neuropsych_scale |
| `ds008322@1.0.10` | 4 | 4 | `coordination_level.json`, `coordination_level.tsv`, `coordination_skill.json`, `coordination_skill.tsv`, `display_comfort.json`, `display_comfort.tsv`, `game_familiarity.json`, `game_familiarity.tsv` | — |
| `ds008836@1.0.3` | 22 | 22 | `block1_ratings_ses1.json`, `block1_ratings_ses1.tsv`, `block1_ratings_ses2.json`, `block1_ratings_ses2.tsv`, `block2_ratings_ses1.json`, `block2_ratings_ses1.tsv`, `block2_ratings_ses2.json`, `block2_ratings_ses2.tsv`, `camsr_ses1.json`, `camsr_ses1.tsv` 等44个 | — |
| `ds009198@1.0.0` | 3 | 3 | `Clinical , Psychiatry and Demographic.json`, `Clinical , Psychiatry and Demographic.tsv`, `GTE score.json`, `GTE score.tsv`, `neurological_assesment.json`, `neurological_assesment.tsv` | — |

### 4.2 非标准顶层伴随目录（共 6 套，极高价值隐藏宝藏）

| 数据集 (`id@tag`) | 目录名 | 文件数 | 价值说明 |
|---|---|---:|---|
| `ds003343@2.0.1` | `stimulation_sequences/` | 3 | 刺激协议文本 `stimulation_sequences/Protocol1-3.txt` |
| `ds004588@1.2.0` | `QuestionnaireResponses/` | 43 | 被试级问卷原始 Excel（43 份含编码表） |
| `ds005170@1.1.2` | `json/`, `textdataset/` | 47 | 文本数据集 `textdataset/` (45 `.xlsx`) + `json/textmaps.json` + `json/classnumber.json` |
| `ds005345@1.0.1` | `annotation/`, `quiz/` | 6 | 鸡尾酒会/多说话人 `annotation/` 词级信息与声学 CSV + `quiz/` 理解测验题 |
| `ds006979@1.1.5` | `ds006979_derivatives/` | 1,314 | 嵌套 `ds006979_derivatives/` 衍生分析结果 |
| `ds007813@1.0.0` | `behavioral/` | 12 | Go/No-Go 行为日志 (`behavioral/`) |

### 4.3 `stimuli/` 多媒体刺激库分类统计（106 套，120,626 文件）

| 刺激类型 | 文件数 | 已知字节 (GB) | 含该类型数据集数 | Top 数据集 |
|---|---:|---:|---:|---|
| `image` | 87,718 | 3.02 | 46 | `ds005811`(80,000), `ds002680`(2,520), `ds004515`(580), `ds003645`(452), `ds002718`(450) |
| `video` | 21,633 | 4.66 | 10 | `ds007353`(21,600), `ds004563`(12), `ds004317`(8), `ds005565`(4), `ds004315`(3) |
| `binary_other` | 8,090 | 89.93 | 33 | `ds008065`(4,955), `ds005408`(2,040), `ds005340`(810), `ds002814`(125), `ds004515`(26) |
| `audio` | 2,041 | 7.38 | 30 | `ds004356`(490), `ds004940`(419), `ds002725`(233), `ds002724`(216), `ds005876`(121) |
| `text` | 865 | 0.04 | 47 | `ds006142`(643), `ds008834`(52), `ds008968`(21), `ds004408`(21), `ds004771`(14) |
| `code_experiment` | 279 | 0.02 | 26 | `ds003517`(73), `ds003506`(21), `ds004315`(17), `ds003518`(17), `ds004515`(16) |

### 4.4 `participants.tsv` 实测表头与常见列（456 套，26,717 行）

- 全部 456 份 `participants.tsv` 均已 SHA1/SHA256 校验落盘（仅存表头行、列名、行数、非空计数与低基数分组/诊断摘要，未转储原始个人明细）。
- 含明确临床/量表/用药列名的数据集：**157** 套；高频列名（前 15）：`participant_id`(458)、`age`(356)、`sex`(250)、`gender`(128)、`handedness`(96)、`group`(91)、`hand`(61)、`weight`(39)、`height`(38)、`original_id`(21)、`race`(16)、`ethnicity`(15)、`date`(15)、`id`(13)、`notes`(11)。

### 4.5 其余非 EEG 模态目录（与 `完整调研证据.json` 交叉核对）

| 树内模态目录（归一化） | 树内文件数 | 含该目录数据集数 | `完整调研证据.json` `other_file_counts` 数据集数 |
|---|---:|---:|---:|
| `motion` | 14,241 | 6 | 7 |
| `func` | 8,685 | 25 | 0 |
| `ecg` | 6,178 | 4 | 2 |
| `emg` | 5,608 | 1 | 1 |
| `anat` | 2,624 | 32 | 0 |
| `fmap` | 1,774 | 7 | 0 |
| `nirs` | 1,726 | 5 | 5 |
| `video` | 1,004 | 2 | 3 |
| `meg` | 881 | 2 | 2 |
| `eyetrack` | 758 | 7 | 8 |
| `dwi` | 512 | 4 | 0 |
| `biopac` | 229 | 1 | 1 |
| `ieeg` | 208 | 2 | 2 |
| `misc` | 45 | 1 | 0 |
| `mri` | 0 | 0 | 33 |
| `beh` | 0 | 0 | 44 |

### 4.6 叙事类报告/病历提及核查

- 文本中命中 `clinical_report_or_record_mention` 的数据集数：**0** 套（无）。

## 五、与 `openneuro-eeg` 波形主表的互补使用建议与诚实边界

1. **Clinical-EEG / 疾病表型联合建模首选**：
   - **帕金森病与运动障碍**：`ds007526`（`PD-EEG`，116 名 PD + 28 HC，且 `sourcedata/clinical_data/` 内藏 `full_UPDRS_data.tsv` 与 `longitudinal_clinical_data.tsv`，昨日缓存因无 `eeg` 字样而整段漏掉！）、`ds002778`（含 `MMSE`/`disease_duration`）、`ds003490`/`ds003506`/`ds003509`/`ds004574`/`ds004579`/`ds004580`/`ds004584`/`ds007020`/`ds008875`。
   - **精神病学深度表型电池**：`ds003944`、`ds003947`（含 BPRS/GAF/MATRICS/SANS/SAPS/SFS/medication 完整 18 文件）；`ds007647`、`ds007968`（BAI+PHQ-9）；`ds007615`（BDI-II+UPPS）。
   - **纵向神经临床+认知+运动表型**：`ds007864`、`ds007865`（PD NeuroEPO 随机对照 9 月双时点 `clinical/cognition/motor`）；`ds007823`、`ds008082`、`ds009198`（COVID-19 康复者与对照，含 `neurological_assesment` + 精神病学量表；其字典中提及的失眠/耳鸣/昏迷条目属筛查问卷定义，已避免误标为对应确诊患者队列）。
   - **大样本发展性精神病理多模态队列**：10 套 HBN-EEG 发布集（`ds005505`–`ds005516`；`participants.tsv` 含 `p_factor`/`attention`/`internalizing`/`externalizing` 与电影/认知多任务侧车，已诚实归入 `symptom_scale_only` 而非单一 ADHD 确诊队列）。
2. **EEG-to-Text / Brain-Language 联合建模首选**：
   - **语音-文本强对齐宝库**：`ds004408`、`ds008968`（各含 20 份 `.TextGrid` + 20 份音频）；`ds005345`（多说话人词级信息与声学 CSV + 理解 quiz）。
   - **显式文本数据集/刺激**：`ds005170`（`textdataset/` + `textmaps.json`）、`ds006142`（643 份文本/文档刺激）、`ds008834`（52 份文本 + 50 份音频）。
   - **想象/内心语音与阅读**：`ds003626`、`ds004196`、`ds004279`、`ds004771`（Python 代码阅读）。
   - **跨库重复提示**：`ds006036` 与 `ds004504` 为同一批 88 名受试者（AD=36、FTD=23、HC=29，均含 `MMSE`；前者为睁眼闪光刺激补充采集，切勿在训练集/测试集间泄漏）。
   - **特殊模态/非语言区分**：`ds008257`（EMD）为 3 秒音视频配 5 句人工文本描述 + 1 条口语转写（需另下版权受限视频刺激）；`ds006437` 为催眠引导想象叙事；`ds007968` 为交互式故事阅读奖励任务。
3. **清洗与入仓避坑**：
   - 入仓加载器必须按路径规则排除 **739** 个 AppleDouble/`.DS_Store`/`__MACOSX` 文件（分布于 33 套）。
   - `ds006979` 的衍生结果位于非标准 `ds006979_derivatives/` 目录而非 `derivatives/`。
   - **千万不要把 `participants.tsv` / `phenotype/*.tsv` 误标为自由文本临床报告**，也不要把健康大学生填写 BDI/PHQ-9 误归为确诊 MDD 患者队列。
4. **本盘点诚实边界**：
   - 全树路径、字节、哈希均来自固定快照 `id@tag`（`938,347/938,347`）；`participants.tsv` 仅核验表头/行数/低基数摘要，未导出个体级原始明细。
   - `phenotype/*.tsv`（87 份）、`stimuli/**`（非垃圾 120,626 份，含垃圾共 120,913 份）、`dataset_description.json`（仅 25 份见于 `openneuro-eeg/来源与许可复核证据.json`）、`code/**`、`derivatives/**`、`sourcedata/**` 仅核验目录树路径与字节，未拉取文件正文。
   - `README`/`CHANGES`/`eeg.json` 文本挖掘为确定性规则匹配（附否定句/参考文献/伪阳性过滤与逐条原文摘录），后续若用于训练标签需按选定数据集抽检正文 TSV。
