# EEG 非 OpenNeuro 公开数据集调研报告（2026-12-22 实测核验）

> **审计范围与方法**：本报告于 `2026-12-22`（UTC `2026-12-22T03:05`）对 **PhysioNet 官方总目录（478 个条目全量正则/主题扫描 + 35 个候选主页 + 公开 `RECORDS`/`SHA256SUMS.txt`）**、**Temple University Hospital (TUH) 官方下载页与出版物**、**Brain Data Science Platform (BDSP)**、**OpenNeuro GraphQL（HBN-EEG 11 版与镜像核对）**、**GigaDB DataCite API**、**Figshare API v2**、**Zenodo REST API**、**OSF API v2**、**Synapse REST API**、**BNCI Horizon 2020 实时总表（36 套）**、**BCMI SEED 官网**、**G-Node GIN**、**UPF** 及 **PubMed / Semantic Scholar / bioRxiv API** 进行实时只读元信息核验。**零批量波形下载、零本地训练、零 LLM 记忆猜数**（未从一手来源核验的字段一律填 `null`/「未报」）。

## 一、核心结论（Executive Summary）

1. **全清单规模**：共核验入表 **75 条** 非 OpenNeuro 相关 EEG/PSG-with-EEG 数据集记录（不含明确排除的无 EEG / 纯标签条目）。
2. **严格去重后的独立口径**（剔除 `TUEG` 6 个子集、`sleep-edf` 旧子集、`shhpsgdb` 1 例样本、`physionet_i_care` 已移除镜像、`physionet_eegmmidb`［镜像 OpenNeuro `ds004362`］、`hbn_eeg`［全部 11 版均在 OpenNeuro］共 **11 条**）：
   - **去重独立非 OpenNeuro 总数（含与 `multimodal-psg-eog` 共享的 PSG）**：**64 套**（已披露受试者合计≥**143,607**［注：BDSP 院内可能存在跨库患者重叠，且多套库未报受试者数］，已报小时数合计≥**1,591.60 h**，已报容量合计≥**1,195.62 GiB/GB**）。
   - **再剔除与 `multimodal-psg-eog` 共享的活跃 PSG（10 条；另 `sleep-edf` 与 `shhpsgdb` 已在前步剔除）后的纯非 PSG/非 OpenNeuro 独立数**：**54 套**（已披露受试者合计≥**137,808**，已报容量合计≥**860.60 GiB/GB**，其中 `open_direct` 直下已报容量 **≥860.60 GiB/GB**）。
3. **六大一手实测重大发现（防踩坑与防虚报）**：
   - **PhysioNet `i-care` v2.1 文件已下架，已迁至 BDSP `bdsp-icare/2.0/`**：PhysioNet 页面实测显示 `The files for this project are no longer available.`，`physionet-open` S3 `i-care/` 前缀为 `KeyCount=0`，`/files/i-care/2.1/` 返回 `HTTP 403`；而 BDSP 实测 `HTTP 200`（DOI `10.60508/2xr5-3368`，`Credentialed Access`，完整版 **1,020** 例患者：`607 train / 107 val / 306 test`；横幅 `607 训练患者文件夹 / 36,117 配对段` 仅为训练集）。
   - **TUH (`TUEG` v2.0.2) 官方已停止随库直接分发自由文本临床报告**：TUH 下载页（2026-01 起切为 SSH key + rsync）明确声明 `We no longer distribute reports with our corpora`（仅接受发 Python 关键词检索脚本邮件代跑）。因此**全表唯一经一手证实直接关联临床诊断报告的大库是 `bdsp_heedb`（HEEDB v4.1，125,602 站点 ID / 329,093 会话键；*Epilepsia* 2025 证实 73% 关联去标识化报告且 96% 匹配记录）**！
   - **HBN-EEG 全部 11 版已在 OpenNeuro 上线（`3,155 人 / 1,865.89 GiB`，CC-BY-SA 4.0）**：本地 `openneuro-eeg` 冻结 488 库快照含 10 版（**2,774 人**），**漏掉 Release 7（`ds005511`：381 人 / 244.83 GiB）**；总表汇总绝不可把 `hbn_eeg` 与 `openneuro-eeg` 重复相加！
   - **隐蔽跨库镜像 `physionet_eegmmidb` ↔ OpenNeuro `ds004362`**：均为 109 人 BCI2000 运动想象/执行数据集，已与 `@openneuro-auditor` (#10) 互证，必须去重。
   - **衍生/特征库绝不混充原始连续波形**：`harmnqeeg`（交叉谱张量）、`bcmi_seed_vig`（PSD/DE/EOG 特征与 PERCLOS）、`physionet_jsmf_access` / `eeg-power-anesthesia` / `eeg-gaba-anesthesia`（汇总参数/谱/滤波波 CSV）均已显式标为 `derivative_declared`；`eegmat` / `ltrsvp` / `cps-dataset-sleep` 标为 `preprocessed_declared`。
   - **失效/迁移门户实时警报**：`fcon_1000.projects.nitrc.org`（MPI-LEMON 旧页）超时而 **GWDG FTP 镜像在线**；`deap` 旧 QMUL URL 重定向至学院首页；`mahnob-db.eu/hci-tagging/` 返回 **HTTP 404**；`dll.seecs.nust.edu.pk/downloads/`（NMT）超时而 **GitHub README 在线**；UPF 的 **Bonn** 资产页提示 `asset could not be found` 而 **Bern-Barcelona** 在线。

## 二、统计总览（机器可核验口径）

<!-- SUMMARY_STATS_JSON_BEGIN -->
```json
{
  "total_rows": 75,
  "by_access_tier_all": {
    "open_direct": 46,
    "credentialed_dua": 13,
    "open_registration": 9,
    "restricted_application": 7
  },
  "by_raw_or_processed_all": {
    "raw_declared": 47,
    "preprocessed_declared": 3,
    "mixed": 17,
    "derivative_declared": 5,
    "unknown": 3
  },
  "by_recording_type_all": {
    "continuous": 59,
    "short_snapshot": 3,
    "mixed": 2,
    "epoched": 8,
    "unknown": 3
  },
  "by_verification_status_all": {
    "api_tree_verified": 30,
    "primary_page_verified": 41,
    "paper_only_needs_portal_check": 4
  },
  "by_repository_all": {
    "PhysioNet": 33,
    "Temple University NEDC/ISIP": 7,
    "Brain Data Science Platform (BDSP)": 4,
    "OpenNeuro / NEMAR / AWS FCP-INDI": 1,
    "Brainclinics Foundation / Synapse": 1,
    "GWDG FTP / INDI": 1,
    "Synapse (Sage Bionetworks)": 3,
    "GitHub (application-gated external link)": 1,
    "NUST DLL / GitHub": 1,
    "GigaDB": 2,
    "G-Node GIN": 1,
    "Figshare": 1,
    "Zenodo": 2,
    "BNCI Horizon 2020": 4,
    "BCMI Lab, SJTU": 4,
    "QMUL (Legacy Portal Redirected)": 1,
    "mahnob-db.eu (HTTP 404 live)": 1,
    "OSF": 5,
    "UPF (Asset Missing Live)": 1,
    "UPF Nonlinear Time Series Analysis": 1
  },
  "by_sync_level_all": {
    "L0_single_modality": 31,
    "L3_shared_container_or_hardware_clock": 25,
    "L2_same_subject_or_session_name": 18,
    "L1_same_dataset_unlinked": 1
  },
  "multimodal_count_all": 44,
  "diagnostic_text_count_all": 1,
  "psg_cross_track_count": 12,
  "psg_cross_track_active_count": 10,
  "overlap_excluded_count": 11,
  "unique_non_openneuro_count": 64,
  "unique_non_openneuro_non_psg_count": 54,
  "unique_by_access_tier": {
    "open_direct": 42,
    "open_registration": 9,
    "credentialed_dua": 6,
    "restricted_application": 7
  },
  "unique_by_raw_or_processed": {
    "raw_declared": 36,
    "preprocessed_declared": 3,
    "mixed": 17,
    "derivative_declared": 5,
    "unknown": 3
  },
  "unique_non_psg_by_access_tier": {
    "open_direct": 35,
    "open_registration": 8,
    "credentialed_dua": 4,
    "restricted_application": 7
  },
  "sum_subjects_all_reported": 147679,
  "sum_subjects_unique_non_openneuro_reported": 143607,
  "sum_subjects_unique_non_openneuro_non_psg_reported": 137808,
  "sum_hours_unique_non_openneuro_reported": 1591.6,
  "sum_gb_unique_non_openneuro_reported": 1195.62,
  "sum_gb_unique_non_openneuro_non_psg_reported": 860.6,
  "open_direct_unique_non_psg_gb": 860.6
}
```
<!-- SUMMARY_STATS_JSON_END -->

### 2.1 按获取权限分层（`access_tier`）

| 权限层 (`access_tier`) | 全清单 (75) | 去重独立非 OpenNeuro (64) | 去重且不含 PSG 共享 (54) | 典型代表 |
|---|---:|---:|---:|---|
| `open_direct` | 46 | 42 | 35 | `challenge-2018`, `bigp3bci`, `chbmit`, `siena-scalp-eeg`, `stieger2021`, `lee2019`, `dreyer2023`, `helsinki`, `nmt`, `mpi_lemon`, `BNCI`, `OSF` |
| `open_registration` | 9 | 9 | 8 | `tdbrain`(ORCID+DUA), `bdsp_sparcnet`, `bdsp_ceeg_sah`, `dreamt`, `jsmf-access`, `eeg-power-anesthesia`, `faced`, `brainlat`, `harmnqeeg` |
| `credentialed_dua` | 13 | 6 | 4 | `bdsp_heedb`, `bdsp_icare`, `tuh_tueg`(及6子集), `nch-sleep`, `cps-dataset-sleep`, `eeg-gaba-anesthesia` |
| `restricted_application` | 7 | 7 | 7 | `caueeg`(伦理审批), `bcmi_seed`/`seed-iv`/`seed-v`/`seed-vig`, `qmul_deap`(失效), `mahnob_hci`(404) |

> **权限映射与容量单位说明**：① PhysioNet/BDSP 页面标注的 `"Restricted Access"`（仅需注册账号并在线签署 DUA、无 CITI/资质人工审查，如 `bdsp_sparcnet`, `bdsp_ceeg_sah`, `dreamt`, `jsmf-access`, `eeg-power-anesthesia`）在本表统一归入 `open_registration`，以区分需 CITI/资质审核的 `"Credentialed Access"`（`credentialed_dua`）。② `storage_gb_declared` 汇总混含十进制 GB（如 PhysioNet 页面、GigaDB）与二进制 GiB（如 Zenodo/Figshare/OpenNeuro GraphQL API），故报告统一写作「GiB/GB」。

### 2.2 按原始 vs 预处理/衍生状态分层（`raw_or_processed`）

| 信号状态 (`raw_or_processed`) | 全清单 (75) | 去重独立非 OpenNeuro (64) | 说明 |
|---|---:|---:|---|
| `raw_declared` | 47 | 36 | 官方声明提供原始连续/记录级波形（EDF/BDF/WFDB/MAT/CNT） |
| `mixed` | 17 | 17 | 同时包含原始波形与预处理/特征版本（如 SEED、OSF、auditory-eeg、DREAMT） |
| `preprocessed_declared` | 3 | 3 | 仅声明预处理/滤波/重采样版本（eegmat, ltrsvp, cps-dataset-sleep） |
| `derivative_declared` | 5 | 5 | 仅特征/频谱/交叉谱张量，**无原始波形**（HarMNqEEG, SEED-VIG, jsmf-access, eeg-power/gaba-anesthesia） |
| `unknown` | 3 | 3 | 门户 404/重定向或页面未明确声明 |

### 2.3 按记录形态 / 模态同步 / 临床诊断文本

- **记录形态（全清单）**：`continuous`=59；`epoched`=8；`mixed`=2；`short_snapshot`=3；`unknown`=3
- **多模态条目数**：**44 / 75**（**0 条** 标记 `L4_waveform_verified_sync`，因为本轮未下载波形做互相关实测！）
- **同步证据层级分布**：`L0_single_modality`=31；`L1_same_dataset_unlinked`=1；`L2_same_subject_or_session_name`=18；`L3_shared_container_or_hardware_clock`=25
- **含直接分发临床诊断文本（`has_diagnostic_text=true`）**：**1 条**（仅 `bdsp_heedb` v4.1！TUH 系列已于 2026 明确停止直接随库分发报告。）
- **核验深度分布**：`api_tree_verified`=30；`paper_only_needs_portal_check`=4；`primary_page_verified`=41

## 三、跨库去重与防双计清单（Phase 2 总表必读）

| 重复/子集/迁移关系 | 涉及 `dataset_id` | 建议归并口径 |
|---|---|---|
| **OpenNeuro 镜像** | `hbn_eeg` ↔ `ds005505`..`ds005512`,`ds005514`..`ds005516` | **以 OpenNeuro 为正本**（补录本地快照缺的 R7 `ds005511`=381 人/244.83 GiB） |
| **OpenNeuro 镜像** | `physionet_eegmmidb` ↔ `ds004362` | 只计 1 次（109 人 BCI2000） |
| **TUEG 子集** | `tuh_tuab`, `tuh_tuar`, `tuh_tuep`, `tuh_tuev`, `tuh_tusz`, `tuh_tusl` ⊂ `tuh_tueg` | **绝不与 `tuh_tueg` 相加** |
| **PhysioNet 内子集** | `physionet_sleep_edf` ⊂ `physionet_sleep_edfx` | 只保留 `sleep-edfx` |
| **跨平台样本** | `physionet_shhpsgdb` (1 例) ⊂ NSRR `SHHS` | 只计 NSRR 正本 |
| **跨平台迁移** | `physionet_i_care` (已下架) → `bdsp_icare` v2.0 | 只计 `bdsp_icare` |
| **跨线重叠 (`multimodal-psg-eog`)** | 12 条 PhysioNet PSG-with-EEG（10 活跃 + `sleep-edf` + `shhpsgdb`） | 在总表汇总中归入 `multimodal-psg-eog` 正本，EEG 线仅作引用 |
| **BDSP 院内潜在重叠** | `bdsp_heedb` vs `bdsp_sparcnet` / `bdsp_ceeg_sah` / MGH 版 `bdsp_icare` | 均含 MGH 来源，获批后需按患者 ID 去重 |
| **MOABB 封装重名** | `BNCI 001/002/004-2014`, `Cho2017`, `Lee2019`, `Schirrmeister2017`, `Stieger2021`, `Dreyer2023`, `eegmmidb` | MOABB 只是下载封装器，不是独立数据集 |
| **同队列/同课题组不同任务** | `eeg-eye-gaze-data` vs `eeg-eye-gaze-for-fls-tasks`（均 25 人 20–67 岁）；`hmc-sleep-staging` (2018) vs `psg-ipa` (2019) | 跨任务训练注意按被试/年份核查 |
| **Zenodo 双记录号** | `4940267` (v2) 与 `2530966` (v1) 均为同一 79 例赫尔辛基新生儿 EEG | 只计 `4940267` |
| **Synapse/NEMAR 镜像** | `synapse_faced` (`syn50614194`) ↔ NEMAR `nm000112`；`bdsp_sparcnet` / `tdbrain` | 只计 1 次 |

## 四、临床诊断文本、脑心同步与科研适配亮点

- **直接含临床诊断文本的大库**：**`bdsp_heedb` v4.1**（125,602 站点 ID / 329,093 会话键，73% 关联去标识化临床报告且 96% 匹配记录，另有 ICD-10 与用药；需 BDSP Credentialing + DUA）。
- **多变量神经重症与结局库**：`bdsp_icare`（心跳骤停昏迷 1,020 人［607 train / 107 val / 306 test］+ CPC 结局）、`bdsp_sparcnet`（2,711 患者 / 6,095 EEG / 50,697 IIIC 标注）、`bdsp_ceeg_sah`（103 人延迟脑缺血）、`physionet_nch_sleep`（3,673 儿童 / 560 万 EHR 条目）。
- **同容器 EEG+ECG 脑心联合可用库（无需申请、直接下载 `open_direct`）**：`physionet_challenge_2018`（1,985 人 / 266.6 GB）、`physionet_hmc_sleep_staging`（151 夜）、`physionet_capslpdb`（108 夜）、`physionet_psg_ipa`（20 夜）、`physionet_siena_scalp_eeg`（14 人 128h，含 1–2 导 EKG）、`physionet_ucddb`（25 人含 3 导 Holter）、`physionet_slpdb`（16 人）。（注意：`siena` / `chbmit` 部分文件仅含 1–2 导 EKG；`physionet_multimodal_gait_dataset` 59 人为 EEG+EMG+IMU+FP。）
- **开源直下大规模纯/任务 EEG 主力（Phase-1 立即可拉）**：`physionet_bigp3bci`（6,980 EDF / 44.6 GB / CC BY 4.0）、`physionet_chbmit`（686 EDF / 42.6 GB）、`figshare_stieger2021`（62 人 598 会话 >600h / 351.01 GiB）、`gigadb_lee2019_openbmi`（54 人三范式 / 211.56 GB / CC0）、`zenodo_dreyer2023`（87 人 ~70h / 25.59 GiB / CC BY 4.0）、`zenodo_helsinki_neonatal`（79 新生儿 ~97.4h / 4.04 GiB / CC BY 4.0）、`physionet_eeg_eye_gaze_data`（25 人 / 33.2 GB）、`physionet_neuro_stress_resilience_hci`（35 人压力-恢复范式 / 19.1 GB，与核心同步方向「事件后恢复滞后」概念贴合！）。
- **需警惕非头皮脑电与 ABR**：`upf_bern_barcelona` 是 **iEEG**（颅内电极）；`physionet_earndb`（56.9 GB）与 `physionet_earh`（13.0 GB）是 **ABR 听觉脑干诱发电位**（48 kHz），不适合直接混入常规 10-20 头皮 EEG 预训练。

## 五、完整数据集清单（75 条，全部带一手官方链接）

| # | `dataset_id` | 名称 | 仓库 | 版本 | 权限 | 信号状态 | 人数 | 记录数 | 小时 | GB | 采样率 (Hz) | 通道 | 同步级别 | 诊断文本 | 去重/核验注记 |
|---:|---|---|---|---|---|---|---:|---:|---:|---:|---|---|---|---|---|
| 1 | `physionet_eegmmidb` | [EEG Motor Movement/Imagery Dataset](https://physionet.org/content/eegmmidb/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 109 | 1,526 | 未报 | 3.4 | 160 | 64 | `L0_single_modality` | 否 | [openneuro_mirror] api_tree_verified |
| 2 | `physionet_chbmit` | [CHB-MIT Scalp EEG Database](https://physionet.org/content/chbmit/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 22 | 686 | 未报 | 42.6 | 256 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 3 | `physionet_siena_scalp_eeg` | [Siena Scalp EEG Database](https://physionet.org/content/siena-scalp-eeg/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 14 | 41 | 128 | 20.3 | 512 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 4 | `physionet_eegmat` | [EEG During Mental Arithmetic Tasks](https://physionet.org/content/eegmat/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `preprocessed_declared` | 36 | 72 | 1.2 | 0.17 | 未报 | 23 | `L0_single_modality` | 否 | api_tree_verified |
| 5 | `physionet_auditory_eeg` | [Auditory evoked potential EEG-Biometric dataset](https://physionet.org/content/auditory-eeg/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `mixed` | 20 | 720 | 未报 | 2.9 | 200 | 4 | `L0_single_modality` | 否 | api_tree_verified |
| 6 | `physionet_bigp3bci` | [bigP3BCI: An Open, Diverse and Machine Learning Ready P300-based Brain-Computer Interface Dataset](https://physionet.org/content/bigp3bci/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 未报 | 6,980 | 未报 | 44.6 | 256 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 7 | `physionet_erpbci` | [ERP-based Brain-Computer Interface recordings](https://physionet.org/content/erpbci/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 10 | 245 | 未报 | 2.2 | 2048 | 64 EEG + 4 EOG | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 8 | `physionet_ltrsvp` | [EEG Signals from an RSVP Task](https://physionet.org/content/ltrsvp/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `preprocessed_declared` | 11 | 62 | 未报 | 0.73 | 2048 | 8 | `L0_single_modality` | 否 | api_tree_verified |
| 9 | `physionet_mssvepdb` | [MAMEM SSVEP Database](https://physionet.org/content/mssvepdb/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 11 | 235 | 未报 | 5.1 | 250; 128 | 256 (plus other sets) | `L0_single_modality` | 否 | api_tree_verified |
| 10 | `physionet_motion_artifact` | [Motion Artifact Contaminated fNIRS and EEG Data](https://physionet.org/content/motion-artifact/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 未报 | 32 | 未报 | 0.63 | 2048 (EEG); 25 (fNIRS); 200 (ACC) | 2 EEG (paired) | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 11 | `physionet_multimodal_gait_dataset` | [A multimodal gait dataset of brain activity, muscle activity, kinematics and ground forces in young adults](https://physionet.org/content/multimodal-gait-dataset/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 59 | 177 | 未报 | 6.5 | 300 (EEG); 60 (IMU); 1000 (FP) | 19 EEG + 12 EMG | `L2_same_subject_or_session_name` | 否 | api_tree_verified |
| 12 | `physionet_eeg_eye_gaze_data` | [Electroencephalogram and eye-gaze datasets for robot-assisted surgery performance evaluation](https://physionet.org/content/eeg-eye-gaze-data/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 25 | 1,636 | 未报 | 33.2 | 500 (EEG); 50 (EyeGaze) | 128 | `L2_same_subject_or_session_name` | 否 | api_tree_verified |
| 13 | `physionet_eeg_eye_gaze_fls` | [Integration of Electroencephalogram and Eye-Gaze Datasets for Performance Evaluation in FLS Tasks](https://physionet.org/content/eeg-eye-gaze-for-fls-tasks/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 25 | 315 | 未报 | 7.8 | 500 (EEG); 50 (EyeGaze) | 128 (119 brain areas) | `L2_same_subject_or_session_name` | 否 | api_tree_verified |
| 14 | `physionet_brain_wearable_monitoring` | [Regulation of Brain Cognitive States through Auditory, Gustatory, and Olfactory Stimulation with Wearable Monitoring](https://physionet.org/content/brain-wearable-monitoring/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `mixed` | 未报 | 未报 | 未报 | 2.7 | 256 (EEG) | 4 (Muse headband) | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 15 | `physionet_neuro_stress_resilience_hci` | [Neurophysiological Dataset of Stress Resilience During Human-Computer Interaction](https://physionet.org/content/neuro-stress-resilience-hci/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 35 | 未报 | 未报 | 19.1 | 250 (EEG/fNIRS); 50 (Tobii p25-p37) | 32 EEG | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 16 | `physionet_i_care` | [I-CARE: International Cardiac Arrest REsearch consortium Database (PhysioNet v2.1 - Files Removed)](https://physionet.org/content/i-care/2.1/) | PhysioNet | 2.1 | `credentialed_dua` | `raw_declared` | 607 | 80,809 | 32,712 | 未报 | 未报 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | [retired_moved_to_bdsp] primary_page_verified |
| 17 | `physionet_jsmf_access` | [JSMF ACCESS intraoperative derived EEG data set](https://physionet.org/content/jsmf-access/1.0.0/) | PhysioNet | 1.0.0 | `open_registration` | `derivative_declared` | 646 | 未报 | 未报 | 未报 | 100 (standardized from 128/250) | frontal | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 18 | `physionet_eeg_power_anesthesia` | [Multitaper spectra recorded during GABAergic anesthetic unconsciousness](https://physionet.org/content/eeg-power-anesthesia/1.0.0/) | PhysioNet | 1.0.0 | `open_registration` | `derivative_declared` | 54 | 未报 | 未报 | 未报 | 未报 | 1 (Fp1 derived) | `L0_single_modality` | 否 | primary_page_verified |
| 19 | `physionet_eeg_gaba_anesthesia` | [Electroencephalogram dynamics during unconsciousness mediated by GABAergic-anesthetics](https://physionet.org/content/eeg-gaba-anesthesia/1.0.0/) | PhysioNet | 1.0.0 | `credentialed_dua` | `derivative_declared` | 4 | 4 | 未报 | 未报 | 250; 178 | 1 (frontal Fp1/Fp2) | `L0_single_modality` | 否 | primary_page_verified |
| 20 | `physionet_earndb` | [Evoked Auditory Responses in Normals](https://physionet.org/content/earndb/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `mixed` | 未报 | 2,552 | 未报 | 56.9 | 48000 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 21 | `physionet_earh` | [Evoked Auditory Responses in Hearing Impaired](https://physionet.org/content/earh/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 8 | 577 | 未报 | 13 | 48000 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 22 | `physionet_challenge_2018` | [You Snooze You Win: PhysioNet/CinC Challenge 2018](https://physionet.org/content/challenge-2018/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 1,985 | 1,983 | 未报 | 266.6 | 200 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] api_tree_verified |
| 23 | `physionet_sleep_edfx` | [Sleep-EDF Database Expanded](https://physionet.org/content/sleep-edfx/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 未报 | 197 | 未报 | 8.1 | 100 (EEG/EOG); 1 (envelope/resp/temp) | 2 EEG (Fpz-Cz, Pz-Oz) + 1 EOG + 1 EMG | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] api_tree_verified |
| 24 | `physionet_sleep_edf` | [Sleep-EDF Database (2002 legacy subset)](https://physionet.org/content/sleep-edf/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 未报 | 8 | 未报 | 0.31 | 100 (EEG/EOG); 1 (aux) | 2 EEG + 1 EOG + 1 EMG | `L3_shared_container_or_hardware_clock` | 否 | [within_repo_subset] api_tree_verified |
| 25 | `physionet_capslpdb` | [CAP Sleep Database](https://physionet.org/content/capslpdb/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 未报 | 108 | 未报 | 40.1 | 未报 | >=3 EEG + 2 EOG + EMG + ECG + resp + SaO2 | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] api_tree_verified |
| 26 | `physionet_hmc_sleep_staging` | [Haaglanden Medisch Centrum sleep staging database](https://physionet.org/content/hmc-sleep-staging/1.1/) | PhysioNet | 1.1 | `open_direct` | `raw_declared` | 未报 | 151 | 未报 | 15.7 | 256 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] api_tree_verified |
| 27 | `physionet_psg_ipa` | [PSG-IPA: A PolySomnoGraphic Inter-scorer Performance Assessment database](https://physionet.org/content/psg-ipa/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 未报 | 20 | 未报 | 2.6 | 256 (EEG/EOG/ECG); 32 (resp); 4 (SpO2) | 3 EEG + 2 EOG + 3 EMG + 1 ECG + resp + SpO2 | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] api_tree_verified |
| 28 | `physionet_slpdb` | [MIT-BIH Polysomnographic Database](https://physionet.org/content/slpdb/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 16 | 18 | 未报 | 0.62 | 250 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] api_tree_verified |
| 29 | `physionet_ucddb` | [St. Vincent's University Hospital / UCD Sleep Apnea Database](https://physionet.org/content/ucddb/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 25 | 50 | 未报 | 1.3 | 未报 | 2 EEG (C3-A2, C4-A1) + 2 EOG + EMG + ECG + 3 Holter | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] api_tree_verified |
| 30 | `physionet_shhpsgdb` | [Sleep Heart Health Study PSG Database (PhysioNet 1-record sample)](https://physionet.org/content/shhpsgdb/1.0.0/) | PhysioNet | 1.0.0 | `open_direct` | `raw_declared` | 1 | 1 | 未报 | 0.09 | 125 (EEG/EMG); 50 (EOG); 125/250 (ECG) | 2 EEG + 2 EOG + 1 EMG + 1 ECG + resp + SpO2 | `L3_shared_container_or_hardware_clock` | 否 | [cross_repo_sample] api_tree_verified |
| 31 | `physionet_nch_sleep` | [NCH Sleep DataBank: Pediatric Sleep Studies with Longitudinal Clinical Data](https://physionet.org/content/nch-sleep/3.1.0/) | PhysioNet | 3.1.0 | `credentialed_dua` | `raw_declared` | 3,673 | 3,984 | 未报 | 未报 | 未报 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] primary_page_verified |
| 32 | `physionet_dreamt` | [DREAMT: Dataset for Real-time sleep stage EstimAtion using Multisensor wearable Technology](https://physionet.org/content/dreamt/2.2.0/) | PhysioNet | 2.2.0 | `open_registration` | `mixed` | 100 | 未报 | 未报 | 未报 | 100 (resampled; orig PSG 200, BVP 64) | 未报 | `L2_same_subject_or_session_name` | 否 | [psg_cross_track] primary_page_verified |
| 33 | `physionet_cps_dataset_sleep` | [Comprehensive Polysomnography (CPS) Dataset: A Resource for Sleep-Related Arousal Research](https://physionet.org/content/cps-dataset-sleep/1.0.0/) | PhysioNet | 1.0.0 | `credentialed_dua` | `preprocessed_declared` | 未报 | 113 | 未报 | 未报 | 256 (upsampled) | up to 36 raw + 23 derived | `L3_shared_container_or_hardware_clock` | 否 | [psg_cross_track] primary_page_verified |
| 34 | `tuh_tueg` | [The TUH EEG Corpus (TUEG)](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | Temple University NEDC/ISIP | v2.0.2 | `credentialed_dua` | `raw_declared` | 未报 | 26,846 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 35 | `tuh_tuab` | [The TUH Abnormal EEG Corpus (TUAB)](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | Temple University NEDC/ISIP | v3.0.1 | `credentialed_dua` | `raw_declared` | 未报 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | [tueg_subset] primary_page_verified |
| 36 | `tuh_tuar` | [The TUH EEG Artifact Corpus (TUAR)](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | Temple University NEDC/ISIP | v3.0.1 | `credentialed_dua` | `raw_declared` | 未报 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | [tueg_subset] primary_page_verified |
| 37 | `tuh_tuep` | [The TUH EEG Epilepsy Corpus (TUEP)](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | Temple University NEDC/ISIP | v3.1.0 | `credentialed_dua` | `raw_declared` | 200 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | [tueg_subset] primary_page_verified |
| 38 | `tuh_tuev` | [The TUH EEG Events Corpus (TUEV)](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | Temple University NEDC/ISIP | v2.0.1 | `credentialed_dua` | `raw_declared` | 未报 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | [tueg_subset] primary_page_verified |
| 39 | `tuh_tusz` | [The TUH EEG Seizure Corpus (TUSZ)](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | Temple University NEDC/ISIP | v2.0.6 | `credentialed_dua` | `raw_declared` | 未报 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | [tueg_subset] primary_page_verified |
| 40 | `tuh_tusl` | [The TUH EEG Slowing Corpus (TUSL)](https://isip.piconepress.com/projects/nedc/html/tuh_eeg/) | Temple University NEDC/ISIP | v2.0.1 | `credentialed_dua` | `raw_declared` | 未报 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | [tueg_subset] primary_page_verified |
| 41 | `bdsp_heedb` | [Harvard Electroencephalography Database (HEEDB)](https://bdsp.io/content/harvard-eeg-db/4.1/) | Brain Data Science Platform (BDSP) | 4.1 | `credentialed_dua` | `raw_declared` | 125,602 | 329,093 | 未报 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | 是 | primary_page_verified |
| 42 | `bdsp_icare` | [I-CARE: International Cardiac Arrest REsearch consortium Electroencephalography Database](https://bdsp.io/content/bdsp-icare/2.0/) | Brain Data Science Platform (BDSP) | 2.0 | `credentialed_dua` | `raw_declared` | 1,020 | 未报 | 未报 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 43 | `bdsp_sparcnet` | [SPaRCNet data: Seizures, Rhythmic and Periodic Patterns in ICU EEG (IIIC)](https://bdsp.io/content/bdsp-sparcnet/1.1/) | Brain Data Science Platform (BDSP) | 1.1 | `open_registration` | `mixed` | 2,711 | 6,095 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 44 | `bdsp_ceeg_sah` | [Continuous EEG Predicts Delayed Cerebral Ischemia After SAH](https://bdsp.io/content/ceeg-sah-hemorrhage-dind/1.0/) | Brain Data Science Platform (BDSP) | 1.0 | `open_registration` | `unknown` | 103 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 45 | `hbn_eeg` | [Healthy Brain Network (HBN) EEG - All 11 Releases (R1-R11)](https://neuromechanist.github.io/data/hbn/) | OpenNeuro / NEMAR / AWS FCP-INDI | v1.0.1 (R1-R11) | `open_direct` | `raw_declared` | 3,155 | 未报 | 未报 | 1,865.89 | 未报 | 128 | `L0_single_modality` | 否 | [openneuro_mirror] api_tree_verified |
| 46 | `tdbrain` | [TDBRAIN (Two Decades-Brainclinics Research Archive for Insights in Neurophysiology)](https://www.brainclinics.com/resources/tdbrain-dataset) | Brainclinics Foundation / Synapse | portal_live_2026 | `open_registration` | `raw_declared` | 1,274 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 47 | `mpi_lemon` | [MPI-Leipzig Mind-Brain-Body (LEMON)](https://ftp.gwdg.de/pub/misc/MPI-Leipzig_Mind-Brain-Body-LEMON/) | GWDG FTP / INDI | 2018_release_live | `open_direct` | `mixed` | 227 | 未报 | 未报 | 未报 | 未报 | 62 EEG | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 48 | `brainlat` | [The BrainLat Project (Latin American Brain Health Institute)](https://www.synapse.org/Synapse:syn51549340) | Synapse (Sage Bionetworks) | syn51549340 (mod 2026-07-14) | `open_registration` | `raw_declared` | 780 | 未报 | 未报 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 49 | `harmnqeeg` | [HarMNqEEG (Harmonized-Multinational qEEG Cross-Spectrum)](https://www.synapse.org/Synapse:syn26712693) | Synapse (Sage Bionetworks) | syn26712693 | `open_registration` | `derivative_declared` | 1,966 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 50 | `caueeg` | [CAUEEG (Chung-Ang University Hospital EEG Dataset)](https://github.com/ipis-mjkim/caueeg-dataset) | GitHub (application-gated external link) | github_main_2026 | `restricted_application` | `raw_declared` | 未报 | 1,388 | 未报 | 未报 | 未报 | 19 EEG + EKG + Photic | `L3_shared_container_or_hardware_clock` | 否 | primary_page_verified |
| 51 | `nmt_scalp_eeg` | [The NMT Scalp EEG Dataset](https://github.com/dll-ncai/eeg_pre-diagnostic_screening) | NUST DLL / GitHub | 2021_2022_release | `open_direct` | `raw_declared` | 2,417 | 2,417 | 625 | 未报 | 200 | 19 (+A1/A2 ref) | `L0_single_modality` | 否 | paper_only_needs_portal_check |
| 52 | `gigadb_cho2017` | [Cho2017: EEG datasets for motor imagery BCI](https://gigadb.org/dataset/100295) | GigaDB | 10.5524/100295 | `open_direct` | `raw_declared` | 52 | 未报 | 未报 | 9.97 | 未报 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 53 | `gigadb_lee2019_openbmi` | [Lee2019 / OpenBMI: EEG dataset for three BCI paradigms](https://gigadb.org/dataset/100542) | GigaDB | 10.5524/100542 | `open_direct` | `raw_declared` | 54 | 未报 | 未报 | 211.56 | 未报 | 未报 | `L3_shared_container_or_hardware_clock` | 否 | api_tree_verified |
| 54 | `gin_schirrmeister2017` | [Schirrmeister2017: High-Gamma Dataset (HGD)](https://web.gin.g-node.org/robintibor/high-gamma-dataset) | G-Node GIN | master | `open_direct` | `raw_declared` | 14 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 55 | `figshare_stieger2021` | [Stieger2021: Human EEG Dataset for BCI and Meditation](https://doi.org/10.6084/m9.figshare.13123148.v1) | Figshare | v1 (mod 2023-05-30) | `open_direct` | `raw_declared` | 62 | 598 | 600 | 351.01 | 未报 | 62 | `L0_single_modality` | 否 | api_tree_verified |
| 56 | `zenodo_dreyer2023` | [Dreyer2023: Large EEG Database with Users' Profile for MI BCI](https://zenodo.org/records/8089820) | Zenodo | 8089820 | `open_direct` | `raw_declared` | 87 | 未报 | 70 | 25.59 | 未报 | 未报 | `L0_single_modality` | 否 | api_tree_verified |
| 57 | `bnci_2014_001` | [BNCI 001-2014 (BCI Competition IV Dataset 2a)](https://bnci-horizon-2020.eu/database/data-sets) | BNCI Horizon 2020 | 001-2014 | `open_direct` | `raw_declared` | 9 | 18 | 未报 | 未报 | 未报 | 22 EEG + 3 EOG | `L3_shared_container_or_hardware_clock` | 否 | primary_page_verified |
| 58 | `bnci_2014_004` | [BNCI 004-2014 (BCI Competition IV Dataset 2b)](https://bnci-horizon-2020.eu/database/data-sets) | BNCI Horizon 2020 | 004-2014 | `open_direct` | `raw_declared` | 9 | 18 | 未报 | 未报 | 未报 | 3 EEG + 3 EOG | `L3_shared_container_or_hardware_clock` | 否 | primary_page_verified |
| 59 | `bnci_2014_002` | [BNCI 002-2014: Two class motor imagery](https://bnci-horizon-2020.eu/database/data-sets) | BNCI Horizon 2020 | 002-2014 | `open_direct` | `raw_declared` | 14 | 28 | 未报 | 未报 | 未报 | 15 EEG | `L0_single_modality` | 否 | primary_page_verified |
| 60 | `bnci_2026_003` | [BNCI 003-2026: A 10-Hour Longitudinal EEG Dataset of Four Hand Gestures Across Six Sessions](https://bnci-horizon-2020.eu/database/data-sets) | BNCI Horizon 2020 | 003-2026 | `open_direct` | `raw_declared` | 22 | 未报 | 10 | 未报 | 未报 | 60 EEG + 4 EOG | `L3_shared_container_or_hardware_clock` | 否 | primary_page_verified |
| 61 | `bcmi_seed` | [SEED (SJTU Emotion EEG Dataset)](https://bcmi.sjtu.edu.cn/home/seed/seed.html) | BCMI Lab, SJTU | portal_live_2026 | `restricted_application` | `mixed` | 15 | 45 | 未报 | 未报 | 1000 (raw .cnt); 200 (preprocessed .mat) | 62 | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 62 | `bcmi_seed_iv` | [SEED-IV](https://bcmi.sjtu.edu.cn/home/seed/seed-iv.html) | BCMI Lab, SJTU | portal_live_2026 | `restricted_application` | `mixed` | 15 | 45 | 未报 | 未报 | 200 (downsampled feature pipeline) | 62 | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 63 | `bcmi_seed_v` | [SEED-V](https://bcmi.sjtu.edu.cn/home/seed/seed-v.html) | BCMI Lab, SJTU | portal_live_2026 | `restricted_application` | `mixed` | 16 | 48 | 未报 | 未报 | 200 (feature pipeline) | 62 | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 64 | `bcmi_seed_vig` | [SEED-VIG (Vigilance Estimation)](https://bcmi.sjtu.edu.cn/home/seed/seed-vig.html) | BCMI Lab, SJTU | portal_live_2026 | `restricted_application` | `derivative_declared` | 未报 | 未报 | 未报 | 未报 | 未报 | 17 temporal/occipital + 4 forehead features | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 65 | `synapse_faced` | [FACED (Finer-grained Affective Computing EEG Dataset)](https://www.synapse.org/Synapse:syn50614194) | Synapse (Sage Bionetworks) | syn50614194 | `open_registration` | `mixed` | 123 | 未报 | 未报 | 未报 | 未报 | 32 | `L0_single_modality` | 否 | primary_page_verified |
| 66 | `qmul_deap` | [DEAP: A Database for Emotion Analysis using Physiological Signals](https://www.eecs.qmul.ac.uk/mmv/datasets/deap/) | QMUL (Legacy Portal Redirected) | 2012_release | `restricted_application` | `unknown` | 未报 | 未报 | 未报 | 未报 | 未报 | 未报 | `L1_same_dataset_unlinked` | 否 | paper_only_needs_portal_check |
| 67 | `mahnob_hci` | [MAHNOB-HCI Tagging Database](https://mahnob-db.eu/hci-tagging/) | mahnob-db.eu (HTTP 404 live) | 2012_release | `restricted_application` | `unknown` | 27 | 未报 | 未报 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | 否 | paper_only_needs_portal_check |
| 68 | `osf_zuco1` | [ZuCo 1.0 (Zurich Cognitive Language Processing Corpus)](https://osf.io/q3zws/) | OSF | q3zws (mod 2022-03-17) | `open_direct` | `mixed` | 12 | 未报 | 60 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 69 | `osf_zuco2` | [ZuCo 2.0 (Natural Reading and Annotation)](https://osf.io/2urht/) | OSF | 2urht (mod 2023-08-25) | `open_direct` | `mixed` | 18 | 未报 | 未报 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | 否 | primary_page_verified |
| 70 | `osf_things_eeg` | [THINGS-EEG](https://osf.io/hd6zk/) | OSF | hd6zk (mod 2022-01-17) | `open_direct` | `mixed` | 50 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 71 | `osf_things_eeg2` | [THINGS-EEG2: A large and rich EEG dataset for modeling human visual object recognition](https://osf.io/3jk45/) | OSF | 3jk45 (mod 2025-07-25) | `open_direct` | `mixed` | 10 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 72 | `osf_erp_core` | [ERP CORE (Compendium of Open Resources and Experiments)](https://osf.io/thsqg/) | OSF | thsqg (mod 2022-08-14) | `open_direct` | `mixed` | 40 | 未报 | 未报 | 未报 | 未报 | 未报 | `L0_single_modality` | 否 | primary_page_verified |
| 73 | `upf_bonn_eeg` | [Bonn EEG Time Series Dataset (Andrzejak et al. 2001)](https://www.upf.edu/web/ntsa/downloads) | UPF (Asset Missing Live) | 2001_release | `open_direct` | `mixed` | 未报 | 未报 | 未报 | 未报 | 未报 | 1 (per segment) | `L0_single_modality` | 否 | paper_only_needs_portal_check |
| 74 | `upf_bern_barcelona` | [Bern-Barcelona EEG Database (Andrzejak et al. 2012)](https://www.upf.edu/web/ntsa/downloads/-/asset_publisher/xvT6E4pczrBw/content/2012-nonrandomness-nonlinear-dependence-and-nonstationarity-of-electroencephalographic-recordings-from-epilepsy-patients) | UPF Nonlinear Time Series Analysis | 2012_release_live | `open_direct` | `mixed` | 未报 | 7,500 | 未报 | 未报 | 未报 | 2 (x, y pair) | `L0_single_modality` | 否 | primary_page_verified |
| 75 | `zenodo_helsinki_neonatal` | [Helsinki Neonatal EEG Dataset with Seizure Annotations](https://zenodo.org/records/4940267) | Zenodo | 4940267 (v2) | `open_direct` | `raw_declared` | 79 | 79 | 97.4 | 4.04 | 未报 | 未报 | `L0_single_modality` | 否 | api_tree_verified |

## 六、已核查并显式排除 / 404 / 扩展目录附录

### 6.1 PhysioNet 与外部已核查但**不计入** EEG 清单的条目
- **`movers`**（PhysioNet v1.0.0，13.3 GB）：实测页面全文 `EEG`/`electroencephal` 出现 **0 次**（仅 Pupil/GSR/PPG/视频/量表）。
- **`bidsleep-dataset`**（PhysioNet v1.0.1，27.9 GB）：Apple Watch IHR + ACC + Dreem 2 **睡眠分期标签**，无原始 EEG 波形。
- **`Cam-CAN`**（`camcan-archive.mrc-cbu.cam.ac.uk`）：实测为 MRI + **MEG** + 生理/认知队列，无头皮 EEG。
- **BNCI `003-2014`**：实测为 52 通道 **fNIRS**（无 EEG）；**`011-2015` / `001-2016`**：硬膜下 **ECoG**（非头皮 EEG）。
- **PhysioNet HTTP 404 探测清单**：`challenge-2023`（真实为 `i-care`）、`epileptic-eeg`、`neonatal-seizures`、`brain-tickling`、`eeg-during-mental-arithmetic-tasks`（真实为 `eegmat`）、`erp-based-bci`（真实为 `erpbci`/`bigp3bci`）、`simultaneous-eeg-nirs`（真实为 `motion-artifact`）、`tuh`。

### 6.2 BNCI Horizon 2020 全量实时目录（36 个编码）
`https://bnci-horizon-2020.eu/database/data-sets` 于 2026-12-22 实测含 36 套：`001-2014`..`009-2014`, `001-2015`..`013-2015`, `001-2016`, `002-2016`, `001-2017`, `001-2019`, `001-2020`, `002-2020`, `001-2022`, `001-2024`, `001-2025`, `002-2025`, `001-2026`..`004-2026`（其中 `003-2014` 为 fNIRS，`011-2015`/`001-2016` 为 ECoG，其余为 EEG/多模态 BCI）。

### 6.3 BCMI SEED 系列扩展清单（官网新闻实时可见，均需申请）
除已入表的 `SEED`、`SEED-IV`、`SEED-V`、`SEED-VIG` 外，官网首页还列出：`SEED-VII`（7 类情绪+Tobii）、`SEED-FRA`（法 8 人）、`SEED-GER`（德 8 人）、`SEED-VLA/VRW`（实车/模拟驾驶疲劳）、`SEED-OLF`、`SEED-MYA`、`SEED-SD`、`SEED-DV`（具体人数/时长尚未逐页抓取，后续按需补审）。

### 6.4 原始证据缓存位置
所有一手 HTML/JSON/XML/RECORDS/README 证据均保留于 `data-inventory/eeg-other/_cache/`（含 `physionet_pages/`, `tuh_pages/`, `external_pages/`, `hbn_openneuro_live.json`, `pubmed_abstracts.json`, `extra_pubmed.json`, `bigp3bci_counts.json`, `sparcnet_gin_check.txt`），支持独立冷启动复核。
