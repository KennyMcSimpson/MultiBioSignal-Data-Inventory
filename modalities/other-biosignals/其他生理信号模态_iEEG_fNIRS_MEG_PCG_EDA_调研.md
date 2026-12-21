# 其他关键生理信号模态公开数据集调研（iEEG / fNIRS / MEG / PCG / RESP·EDA·ABP·SCG·EHG）

> **审计说明**：本报告于 `2026-12-22` 通过 **OpenNeuro GraphQL（`ieeg`/`nirs`/`meg` 全量元数据分页，零波形下载）**、**PhysioNet 官方目录（478 库全扫描 + 相关页与 `/files/` HEAD 探测）**、**ETHZ SWEC-ETHZ**、**TU Berlin**、**McGill OMEGA**、**Radboud DataCite (MOUS)**、**Cambridge Cam-CAN**、**PASCAL 2011** 及 **PubMed** 实时核验。严格遵守零幻觉原则，未披露字段填 `null` / 「未报」，未披露许可写 `"not_reported"`，`L4_waveform_verified_sync=0`。

## 一、OpenNeuro 全量延伸模态目录快照（实时 GraphQL）

| OpenNeuro 模态 | 目录 ID 总数 | 可读快照数 | 异常/404 快照 | 可读受试者累加 | 可读容量 (GiB) | 可读文件数 | 许可构成 | 与 488 EEG 快照重叠 ID |
|---|---:|---:|---:|---:|---:|---:|---|---|
| `ieeg` | 76 | 56 | 20 | 2,610 | 2,859.75 | 86,290 | CC0 56/56 | `ds004752` |
| `nirs` | 33 | 32 | 1 | 1,467 | 640.92 | 54,444 | CC0 32/32 | `ds004514`, `ds004541`, `ds007554`, `ds008892` |
| `meg` | 69 | 69 | 0 | 1,759 | 8,618.16 | 88,941 | CC0 68 + PD 1 | `ds003645`, `ds007353` |

> **重要实测注记**：OpenNeuro `ieeg` 中有 **20 个** `latestSnapshot` 在 GraphQL 返回 404（含知名 HUP iEEG **`ds004100`**，未凭记忆编造其人数/容量），`nirs` 中有 **1 个**（`ds006528`）；`meg` **69/69 全部可读**，总容量达 **8.42 TiB（8,618.16 GiB）**。此外 UPenn RAM 系列多任务库（`ds004789/4809/5059/5411/5522/4865`）存在潜在跨任务患者重叠，不可简单相加作为去重患者数。

## 二、精选 40 套权威代表库统计总览（机器可核验）

<!-- SUMMARY_STATS_JSON_BEGIN -->
```json
{
  "total_rows": 40,
  "by_primary_modality": {
    "iEEG": 9,
    "PCG": 7,
    "fNIRS": 6,
    "MEG": 6,
    "RESP_EDA_Other": 12
  },
  "by_access_tier": {
    "open_direct": 33,
    "open_registration": 4,
    "restricted_application": 1,
    "credentialed_dua": 2
  },
  "by_raw_or_processed": {
    "preprocessed_declared": 2,
    "raw_declared": 36,
    "derivative_declared": 1,
    "mixed": 1
  },
  "by_recording_type": {
    "continuous": 33,
    "short_snapshot": 7
  },
  "by_sync_evidence_level": {
    "L0_single_modality": 15,
    "L2_same_subject_or_session_name": 14,
    "L3_shared_container_or_hardware_clock": 11
  },
  "by_verification_status": {
    "primary_page_verified": 20,
    "api_tree_verified": 20
  },
  "multimodal_count": 25,
  "diagnostic_text_count": 0,
  "openneuro_eeg_overlap_count": 2,
  "not_reported_license_count": 2,
  "sum_subjects_reported_all": 7190,
  "sum_hours_reported_all": 3301.12,
  "sum_gb_reported_all": 4686.82,
  "sum_gb_excl_openneuro_eeg_overlap": 4652.44,
  "open_direct_gb_reported": 3686.82
}
```
<!-- SUMMARY_STATS_JSON_END -->

- **精选入表总数**：**40 套**（`iEEG=9`, `PCG=7`, `fNIRS=6`, `MEG=6`, `RESP_EDA_Other=12`）。
- **权限分层**（PhysioNet/BDSP `Restricted Access` 无 CITI 归 `open_registration`；`Contributor Review` 若实测 `/files/` 返回 HTTP 200 归 `open_direct` 并保留原许可名）：`credentialed_dua`=2；`open_direct`=33；`open_registration`=4；`restricted_application`=1。
- **信号状态 / 同步证据**：`multimodal=25`（`L3=11`, `L2=14`, `L0=15`, **`L4=0`**）；`has_diagnostic_text=0`；`license="not_reported"=2`。
- **已披露容量下界（混含十进制 GB 与二进制 GiB）**：全部 **4,686.82 GiB/GB**；剔除与 `openneuro-eeg` 488 快照重叠的 2 套（`ds004752`, `ds004514`）后 **4,652.44 GiB/GB**；其中 `open_direct` 直下已报 **3,686.82 GiB/GB**。

## 三、跨轨去重与防双计边界（Phase 2 总表必读）

1. **与 `openneuro-eeg` 488 快照重叠**：精选表内 **`openneuro_ds004752`**（iEEG+EEG）与 **`openneuro_ds004514`**（fNIRS+EEG）已在 `openneuro-eeg` 收录；OpenNeuro 全量扩展中另有 `nirs` 的 `ds004541/7554/8892` 与 `meg` 的 `ds003645/7353` 重叠。
2. **与 `ecg-scout` / `ppg-scout` 跨模态重叠**：`physionet_ephnogram`、`physionet_senssmarttech`、`physionet_respiratory_heartrate`、`physionet_scg_rhc`、`physionet_cebsdb`、`physionet_charisdb`、`physionet_target_map`、`physionet_ecg_spider_clip` 均同步采集 ECG（且 `senssmarttech`/`target_map` 含 PPG/SpO2）；Phase 2 总表务必按 `dataset_id`/PhysioNet slug 合并去重。
3. **与 `emg-scout` 边界**：`physionet_e2tpehg_db` 为子宫平滑肌 EHG（20 Hz），严禁混入骨骼肌 sEMG 计数；且与旧 `tpehgdb`（300 人）同属 Ljubljana 中心，合并前须核查孕产妇重叠。
4. **库内子集/同中心提示**：`swec_ethz_longterm` 与 `swec_ethz_shortterm` 同属 Bern SWEC；UPenn RAM 系列 6 套任务库潜在患者重叠；`physionet_electrodermal_activity` 为原始电导（其衍生脉冲幅值版 `eda-rest-sedation` 未重复入表）。

## 四、各模态亮点与科学适配性

- **iEEG / ECoG / SEEG**：**`swec_ethz_longterm`**（18 人 / **2,656 h** / 116 发作，公开直下）与 OpenNeuro **56 套可读 CC0 iEEG（2.79 TiB）** 构成最强颅内脑电开放池；注意区分侵入式 iEEG 与头皮 EEG，不可无标记混训。
- **PCG 心音（机械-电心脏同步）**：**`physionet_ephnogram`**（24 人 69 段 10.5 GB，8 kHz 同步 ECG+PCG 运动负荷）与 **`physionet_senssmarttech`**（32 人 338 段，同步 ECG+PCG+PPG+ACC！）是「电-机械-血流」多模态验证极佳小样本；**`physionet_circor_heart_sound`**（1,568 儿童 / 33.5 h / 4 kHz）为最大儿科心脏杂音库。
- **fNIRS 脑血氧**：**`openneuro_ds009191`**（480 人 / 248.75 GiB CC0）与 **TU Berlin 两套同步 EEG+fNIRS**（29 人 MI/MA + 26 人 n-back/DSR/WG）兼具大队列与脑电-血氧神经血管耦合价值。
- **MEG 脑磁图**：**`omega_meg`** v3.1.1（644 人 / >150 h / 含 161 PD）、**`mous_meg`**（204 人 / 1 TB）、**`camcan_meg_cc700`**（647 人，需导师提假说申请）及 OpenNeuro **69 套全可读 CC0/PD MEG（8.42 TiB）** 构成全球开放脑磁主体。
- **RESP / SCG / ABP·ICP / EDA / EHG**：**`physionet_respiratory_dataset`**（80 人 18.3 GB CPAP+EIT）、**`physionet_scg_rhc`**（73 人 11.6 GB，有创右心导管金标准 PAP/PCWP！）、**`physionet_charisdb`** 与 **`neurocritical_pediatric`**（ABP+ICP）、**`physionet_propofol_autonomic`**（6.6 GB 麻醉自主神经，注意为衍生点过程）及 **`physionet_e2tpehg_db`**（400 例妊娠 268.5 h 子宫 EHG）。

## 五、完整精选数据集清单（40 条，全部带一手官方链接）

| # | `dataset_id` | 模态 | 名称 | 仓库 | 权限 | 状态 | 人数 | 记录数 | 小时 | GB | 采样率 (Hz) | 同步级别 | 许可 | 核验 |
|---:|---|---|---|---|---|---|---:|---:|---:|---:|---|---|---|---|
| 1 | `swec_ethz_longterm` | `iEEG` | [SWEC-ETHZ Long-term iEEG Database](http://ieeg-swez.ethz.ch/) | ETH Zurich / Inselspital Bern | `open_direct` | `preprocessed_declared` | 18 | 未报 | 2,656 | 未报 | 512; 1024 | `L0_single_modality` | Free for research and education purposes (SWEC-ETHZ terms) | `primary_page_verified` |
| 2 | `swec_ethz_shortterm` | `iEEG` | [SWEC-ETHZ Short-term iEEG Database](http://ieeg-swez.ethz.ch/) | ETH Zurich / Inselspital Bern | `open_direct` | `preprocessed_declared` | 16 | 100 | 未报 | 未报 | 未报 | `L0_single_modality` | Free for research and education purposes (SWEC-ETHZ terms) | `primary_page_verified` |
| 3 | `openneuro_ds004789` | `iEEG` | [Delayed Free Recall of Word Lists (UPenn RAM)](https://openneuro.org/datasets/ds004789) | OpenNeuro | `open_direct` | `raw_declared` | 280 | 未报 | 未报 | 576.31 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 4 | `openneuro_ds004809` | `iEEG` | [Categorized Free Recall (UPenn RAM)](https://openneuro.org/datasets/ds004809) | OpenNeuro | `open_direct` | `raw_declared` | 258 | 未报 | 未报 | 477.18 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 5 | `openneuro_ds004080` | `iEEG` | [CCEP ECoG dataset across age 4-51](https://openneuro.org/datasets/ds004080) | OpenNeuro | `open_direct` | `raw_declared` | 74 | 未报 | 未报 | 269.11 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 6 | `openneuro_ds005059` | `iEEG` | [Paired Associates Learning (UPenn RAM)](https://openneuro.org/datasets/ds005059) | OpenNeuro | `open_direct` | `raw_declared` | 72 | 未报 | 未报 | 167.3 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 7 | `openneuro_ds005398` | `iEEG` | [Open iEEG Dataset (Pediatric iEEG, Wayne State & UCLA)](https://openneuro.org/datasets/ds005398) | OpenNeuro | `open_direct` | `raw_declared` | 185 | 未报 | 未报 | 102.19 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 8 | `openneuro_ds005411` | `iEEG` | [Free Recall of Word Lists with Repeated Items (UPenn RAM)](https://openneuro.org/datasets/ds005411) | OpenNeuro | `open_direct` | `raw_declared` | 48 | 未报 | 未报 | 157.36 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 9 | `openneuro_ds004752` | `iEEG` | [Intracranial EEG, scalp EEG & beamforming (verbal WM)](https://openneuro.org/datasets/ds004752) [EEG重叠] | OpenNeuro | `open_direct` | `raw_declared` | 15 | 未报 | 未报 | 10.23 | 未报 | `L2_same_subject_or_session_name` | CC0 | `api_tree_verified` |
| 10 | `physionet_challenge_2016` | `PCG` | [Classification of Heart Sound Recordings: PhysioNet/CinC Challenge 2016](https://physionet.org/content/challenge-2016/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 1,297 | 3,126 | 未报 | 1.1 | 未报 | `L2_same_subject_or_session_name` | Open Data Commons Attribution License v1.0 | `api_tree_verified` |
| 11 | `physionet_circor_heart_sound` | `PCG` | [The CirCor DigiScope Phonocardiogram Dataset (Challenge 2022)](https://physionet.org/content/circor-heart-sound/1.0.3/) | PhysioNet | `open_direct` | `raw_declared` | 1,568 | 5,272 | 33.5 | 0.55 | 4000 | `L0_single_modality` | Open Data Commons Attribution License v1.0 | `api_tree_verified` |
| 12 | `physionet_ephnogram` | `PCG` | [EPHNOGRAM: Simultaneous ECG and Phonocardiogram Database](https://physionet.org/content/ephnogram/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 24 | 69 | 34.5 | 10.5 | 8000 | `L3_shared_container_or_hardware_clock` | Open Data Commons Attribution License v1.0 | `api_tree_verified` |
| 13 | `physionet_senssmarttech` | `PCG` | [SensSmartTech: Synchronous ECG, PCG, PPG and ACC Database](https://physionet.org/content/senssmarttech/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 32 | 338 | 2.82 | 0.76 | 1000 (PCG); 500 (ECG); 100 (PPG) | `L3_shared_container_or_hardware_clock` | Creative Commons Attribution 4.0 International Public License | `primary_page_verified` |
| 14 | `physionet_sufhsdb` | `PCG` | [Shiraz University Fetal Heart Sounds Database (SUFHSDB)](https://physionet.org/content/sufhsdb/1.0.1/) | PhysioNet | `open_direct` | `raw_declared` | 109 | 119 | 2.98 | 0.77 | 16000; 44100 | `L2_same_subject_or_session_name` | Open Data Commons Attribution License v1.0 | `primary_page_verified` |
| 15 | `physionet_fetalheartsounddata` | `PCG` | [IISc Fetal Heart Sound Database (IIScFHSDB)](https://physionet.org/content/fetalheartsounddata/1.0/) | PhysioNet | `open_direct` | `raw_declared` | 60 | 60 | 8 | 0.37 | 2000 | `L0_single_modality` | Open Data Commons Attribution License v1.0 | `primary_page_verified` |
| 16 | `pascal_heart_sound_2011` | `PCG` | [PASCAL Classifying Heart Sounds Challenge 2011 (CHSC2011)](http://www.peterjbentley.com/heartchallenge/index.html) | peterjbentley.com | `open_direct` | `raw_declared` | 未报 | 832 | 未报 | 未报 | 未报 | `L0_single_modality` | not_reported | `primary_page_verified` |
| 17 | `tu_berlin_shin2017_mi_ma` | `fNIRS` | [TU Berlin Open Access EEG+fNIRS Dataset (Motor Imagery & Mental Arithmetic)](http://doc.ml.tu-berlin.de/hBCI/) | TU Berlin ML Group | `open_direct` | `raw_declared` | 29 | 未报 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | GNU license terms (declared on portal) | `primary_page_verified` |
| 18 | `tu_berlin_shin2017_cog` | `fNIRS` | [TU Berlin Simultaneous EEG+fNIRS Cognitive Tasks (n-back, DSR, WG)](http://doc.ml.tu-berlin.de/simultaneous_EEG_NIRS/) | TU Berlin ML Group / DepositOnce | `open_direct` | `raw_declared` | 26 | 未报 | 未报 | 6.43 | 未报 | `L2_same_subject_or_session_name` | not_reported | `primary_page_verified` |
| 19 | `openneuro_ds009191` | `fNIRS` | [Cognitive Aging (OpenNeuro fNIRS)](https://openneuro.org/datasets/ds009191) | OpenNeuro | `open_direct` | `raw_declared` | 480 | 未报 | 未报 | 248.75 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 20 | `openneuro_ds007816` | `fNIRS` | [Visual Semantic Encoding Naturalistic Movies (HD-DOT fNIRS + MRI)](https://openneuro.org/datasets/ds007816) | OpenNeuro | `open_direct` | `raw_declared` | 6 | 未报 | 未报 | 128.69 | 未报 | `L2_same_subject_or_session_name` | CC0 | `api_tree_verified` |
| 21 | `openneuro_ds004514` | `fNIRS` | [Simultaneous EEG and fNIRS Semantic Decoding](https://openneuro.org/datasets/ds004514) [EEG重叠] | OpenNeuro | `open_direct` | `raw_declared` | 12 | 未报 | 未报 | 24.15 | 未报 | `L2_same_subject_or_session_name` | CC0 | `api_tree_verified` |
| 22 | `physionet_mental_fnirs` | `fNIRS` | [Mental workload during n-back task (TCD + fNIRS)](https://physionet.org/content/mental-fnirs/1.0/) | PhysioNet | `open_direct` | `raw_declared` | 14 | 未报 | 2.57 | 0.23 | 400 (analog DAQ) | `L2_same_subject_or_session_name` | PhysioNet Contributor Review Health Data License 1.5.0 | `api_tree_verified` |
| 23 | `omega_meg` | `MEG` | [OMEGA: The Open MEG Archive](https://www.mcgill.ca/bic/resources/omega) | McGill BIC / Université de Montréal | `open_registration` | `raw_declared` | 644 | 1,800 | 150 | 未报 | 未报 | `L2_same_subject_or_session_name` | OMEGA controlled access (institutional email verification; no Gmail/Yahoo) | `primary_page_verified` |
| 24 | `mous_meg` | `MEG` | [MOUS: Mother Of Unification Studies (MEG + MRI)](https://doi.org/10.34973/37n0-yc51) | Radboud Data Repository | `open_registration` | `raw_declared` | 204 | 未报 | 未报 | 1,000 | 未报 | `L2_same_subject_or_session_name` | Radboud University - Donders Institute - Human Data 1.0 (RU-DI-HD-1.0) | `api_tree_verified` |
| 25 | `camcan_meg_cc700` | `MEG` | [Cam-CAN Phase 2 Arm 1 (CC700) MEG](https://camcan-archive.mrc-cbu.cam.ac.uk/dataaccess/) | MRC CBU Data Portal (Cambridge) | `restricted_application` | `raw_declared` | 647 | 1,933 | 未报 | 未报 | 未报 | `L2_same_subject_or_session_name` | Cam-CAN Terms & Conditions (hypothesis proposal by supervisor required) | `primary_page_verified` |
| 26 | `openneuro_ds005752` | `MEG` | [The NIMH Healthy Research Volunteer Dataset (MEG + MRI)](https://openneuro.org/datasets/ds005752) | OpenNeuro | `open_direct` | `raw_declared` | 251 | 未报 | 未报 | 662.67 | 未报 | `L2_same_subject_or_session_name` | CC0 | `api_tree_verified` |
| 27 | `openneuro_ds004078` | `MEG` | [Synchronized Multimodal Neuroimaging Language Dataset (MEG + MRI)](https://openneuro.org/datasets/ds004078) | OpenNeuro | `open_direct` | `raw_declared` | 12 | 未报 | 未报 | 631.1 | 未报 | `L2_same_subject_or_session_name` | CC0 | `api_tree_verified` |
| 28 | `openneuro_ds005356` | `MEG` | [MEG: Major Depression & Probabilistic Learning Task](https://openneuro.org/datasets/ds005356) | OpenNeuro | `open_direct` | `raw_declared` | 85 | 未报 | 未报 | 161.57 | 未报 | `L0_single_modality` | CC0 | `api_tree_verified` |
| 29 | `physionet_respiratory_dataset` | `RESP_EDA_Other` | [Respiratory dataset from PEEP study with expiratory occlusion (with EIT)](https://physionet.org/content/respiratory-dataset/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 80 | 未报 | 未报 | 18.3 | 100 | `L3_shared_container_or_hardware_clock` | Creative Commons Attribution 4.0 International Public License | `primary_page_verified` |
| 30 | `physionet_respiratory_heartrate` | `RESP_EDA_Other` | [Respiratory and heart rate monitoring dataset from aeration study](https://physionet.org/content/respiratory-heartrate-dataset/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 20 | 未报 | 未报 | 5.3 | 100 (resp); 50 (EIT 32x32) | `L3_shared_container_or_hardware_clock` | Creative Commons Attribution 4.0 International Public License | `primary_page_verified` |
| 31 | `physionet_scg_rhc` | `RESP_EDA_Other` | [SCG-RHC: Wearable Seismocardiogram and Right Heart Catheter Database](https://physionet.org/content/scg-rhc-wearable-database/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 73 | 未报 | 未报 | 11.6 | 未报 | `L3_shared_container_or_hardware_clock` | Open Data Commons Attribution License v1.0 | `primary_page_verified` |
| 32 | `physionet_cebsdb` | `RESP_EDA_Other` | [CEBSDB: Combined measurement of ECG, Breathing and Seismocardiograms](https://physionet.org/content/cebsdb/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 20 | 60 | 未报 | 2.7 | 未报 | `L3_shared_container_or_hardware_clock` | Open Data Commons Attribution License v1.0 | `api_tree_verified` |
| 33 | `physionet_bp_graphene_bioz` | `RESP_EDA_Other` | [Continuous Cuffless ABP via Graphene Bioimpedance Tattoos](https://physionet.org/content/bp-graphene-bioimpedance/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 7 | 未报 | 28 | 2.3 | 75000 | `L3_shared_container_or_hardware_clock` | Open Data Commons Attribution License v1.0 | `primary_page_verified` |
| 34 | `physionet_charisdb` | `RESP_EDA_Other` | [CHARIS Database (TBI ECG + ABP + ICP)](https://physionet.org/content/charisdb/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 未报 | 未报 | 未报 | 1.6 | 50 | `L3_shared_container_or_hardware_clock` | Open Data Commons Attribution License v1.0 | `primary_page_verified` |
| 35 | `physionet_neurocritical_pediatric` | `RESP_EDA_Other` | [Neurocritical care waveform recordings in pediatric patients](https://physionet.org/content/neurocritical-pediatric/1.0.0/) | PhysioNet | `credentialed_dua` | `raw_declared` | 12 | 未报 | 10 | 未报 | 125 | `L3_shared_container_or_hardware_clock` | PhysioNet Credentialed Health Data License 1.5.0 | `primary_page_verified` |
| 36 | `physionet_target_map` | `RESP_EDA_Other` | [TARGET-MAP: TCD Autoregulation & Multiparameter Neurocritical DB](https://physionet.org/content/target-map/1.0.0/) | PhysioNet | `open_registration` | `raw_declared` | 24 | 未报 | 未报 | 未报 | 500 (ECG); 125 (ABP/TCD/SpO2/ETCO2) | `L3_shared_container_or_hardware_clock` | PhysioNet Restricted Health Data License 1.5.0 | `primary_page_verified` |
| 37 | `physionet_propofol_autonomic` | `RESP_EDA_Other` | [Behavioral and autonomic dynamics during propofol-induced unconsciousness](https://physionet.org/content/propofol-anesthesia-dynamics/1.0/) | PhysioNet | `open_direct` | `derivative_declared` | 9 | 9 | 27 | 6.6 | 未报 | `L2_same_subject_or_session_name` | PhysioNet Contributor Review Health Data License 1.5.0 | `api_tree_verified` |
| 38 | `physionet_electrodermal_activity` | `RESP_EDA_Other` | [Electrodermal Activity of Healthy Volunteers (Awake & Propofol Sedation)](https://physionet.org/content/electrodermal-activity/2.0/) | PhysioNet | `credentialed_dua` | `raw_declared` | 22 | 22 | 44 | 未报 | 256 (awake); 500 (sedation) | `L0_single_modality` | PhysioNet Credentialed Health Data License 1.5.0 | `primary_page_verified` |
| 39 | `physionet_ecg_spider_clip` | `RESP_EDA_Other` | [ECG, Skin Conductance (EDA) and Respiration in Spider-Fearful Exposure](https://physionet.org/content/ecg-spider-clip/1.0.0/) | PhysioNet | `open_direct` | `raw_declared` | 57 | 未报 | 33.25 | 1.1 | 100 | `L3_shared_container_or_hardware_clock` | Open Data Commons Attribution License v1.0 | `primary_page_verified` |
| 40 | `physionet_e2tpehg_db` | `RESP_EDA_Other` | [E2TPEHG DB: Enhanced Term-Preterm Electrohysterogram (Uterine EMG)](https://physionet.org/content/e2tpehg-db/1.0.0/) | PhysioNet | `open_registration` | `mixed` | 400 | 537 | 268.5 | 未报 | 20 | `L0_single_modality` | PhysioNet Restricted Health Data License 1.5.0 | `primary_page_verified` |

## 六、补充目录与失效/未入主表说明
- **PhysioNet 同域小/旧/衍生库（未占精选 40 席）**：`fpcgdb` (19.9 MB), `sleep-dep-hemo-cog` (10 人, 154.6 MB, 48-ch fNIRS), `multimodal-nback-music` (1.6 GB), `pressure-flow-circum-cpap` (30 人, 304.5 MB), `eda-rest-sedation` (323.4 KB, 衍生脉冲), `qol-stress` (66 人, 10.6 MB), `scientisst-move-biosignals` (446.9 MB), `wearable-exam-stress` (82.1 MB), `noneeg` (20 人, 3.7 MB), `ehgdb` (45 人, 3.7 GB), `tpehgdb` (300 人, 245.4 MB), `icehg-ds` (126 条, 115.6 MB), `ninfea` (2.0 GB), `nifecgdb` (1 人, 372.6 MB), `nifeadb` (26 条, 177.7 MB), `adfecgdb` (5 人, 14.6 MB), `tremordb` (3.5 MB)。
- **外部失效/异常探测记录**：`http://memory.psych.upenn.edu/RAM` 超时（但 UPenn RAM 核心任务库已直收 OpenNeuro）；OpenNeuro `ds004100`（HUP iEEG）等 20 个 `ieeg` ID 在 GraphQL `latestSnapshot` 返回 404，已据实留空未编数。
- **一手证据缓存**：`data-inventory/other-biosignals/_cache/`（含 `openneuro_catalog_totals.json`, `openneuro_ieeg_fixed.json`, `openneuro_nirs_fixed.json`, `openneuro_meg.json`, `physionet_pages/`, `external_pages/`, `pubmed_other.json`）。
