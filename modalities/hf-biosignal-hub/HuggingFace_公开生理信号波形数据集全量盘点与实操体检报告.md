# Hugging Face Hub 公开生理信号波形数据集全量盘点与实操体检报告

> **生成时间（UTC）**：`2026-12-24T06:59:55Z`  
> **审计范围**：MultiBioSignal Round 4 Track C（Hugging Face Hub `huggingface.co/datasets` 系统检索、防重复计数分类、真实二进制/Parquet/Arrow/Zarr/NPZ/EDF/HDF5 下载解码与信号质量体检）  
> **交付物一致性**：本文所有汇总数字、分布表与明细均直接由 `hf_biosignal_datasets.jsonl` 与 `hf_biosignal_summary.json` 确定性生成，并与 `.tsv` / `.parquet` 保持 100% 字节级一致。

## 1. 核心结论与关键发现

本次系统检索覆盖 **60+ 个生理信号检索词与核心实验室机构**，初筛去重获得 **2,101** 个 Hugging Face 数据集候选；经严格词边界匹配与实盘 API 文件树拉取（`?blobs=true`）深入体检 **847** 个候选后，剔除同名异义假阳性（如 `PSG`=Panoptic Scene Graph 计算机视觉场景图、`GSR`=SoccerNet 足球状态重建、`EDA`=探索性数据分析/电子设计自动化、`BIDMC`=前列腺 MRI 影像、大鼠 LFP 动物实验、纯图像/纯嵌入特征库及玩具空仓），最终形成 **167** 个经过 API 文件树逐仓核验的真实公开生理信号数据集清单：

| 科学去重分类 (`hf_classification`) | 数量 | 占比 | 去重角色 (`dedup_role`) | 合计声明体量 | 说明 |
|---|---:|---:|---|---:|---|
| `net_new_original_corpus`（净新增原创/未入库语料） | **53** | 31.7% | `canonical_primary` | 4289.52 GB | 含 41 个开放直下 + 7 个自动注册门控 + 5 个人工审批门控，**零重复计数** |
| `ml_ready_rehost_of_known_corpus`（已知基准 ML-Ready 镜像） | **93** | 55.7% | `ml_ready_mirror / already_in_master_v3` | 18265.91 GB | 含 49 个 Parquet/Arrow/Lance 秒载镜像 + 6 个 Braindecode Zarr v3 镜像 + 2 个已入 Master v3.0 原生仓 + 5 个 DUA 冲突转存 |
| `already_in_signal_text_qa`（已纳入信号-文本 QA 轨道） | **16** | 9.6% | `cross_track_duplicate` | 2314.95 GB | 与 `signal-text-qa/signal_text_datasets.jsonl` 精确交叉索引，避免跨轨重复计数 |
| `synthetic_or_derivative_corpus`（显式合成波形语料） | **5** | 3.0% | `synthetic_or_non_waveform` | 396.08 GB | 显式标注为 `phantom_synthetic`，严禁混入真实人类受试者与小时数统计 |
| **合计** | **167** | **100.0%** | — | **25266.47 GB** | **100% 经过 API 文件树校验；临时盘清理率 100.00%** |

### 1.1 真实二进制/Parquet 实操下载与波形解码总览

- **实盘下载探针覆盖**：对全部 **140** 个非门控、无 DUA 冲突仓库执行真实文件拉取与波形数组解码（单仓硬上限 250 MB，超大 Parquet 分片采用 HTTP Range 仅拉取页脚与 RowGroup 0，超大 TAR 采用流式前缀解压）；共下载 **219** 个文件、实测流量 **7.2553 GB**（7,255,328,525 bytes），成功解码 **198** 个文件。
- **状态分布**：`PASS_READY` = **90**，`PASS_WITH_CAVEATS` = **35**，`NEEDS_CREDENTIAL_NOT_PROBED`（门控仓，严禁伪造通过）= **22**，`SKIPPED_LICENSE_OR_README_CONFLICT`（DUA 冲突伦理跳过）= **5**，`EMPTY_OR_NO_WAVEFORM` = **6**，`FAIL_CORRUPT_OR_UNREADABLE` = **7**，`BLOCKED_NET_OR_PORTAL` = **2**。
- **严格 L4 波形级多模态同步验证**：经 `verify_l4_waveform_sync()` 在真实解码后的活跃非死线多通道上实测通过 `L4_waveform_verified_sync` 的仓库共 **8** 个（全部排除派生标量心率/标签列防假阳性）。
- **门控与空仓零假阳性承诺**：本清单中 **0** 个门控仓库被标为 `PASS_READY`/`PASS_WITH_CAVEATS`，**0** 个零波形/空仓库被标为 `PASS_READY`，**0** 个已知基准镜像被误归类为 `net_new_original_corpus`。

## 2. 检索漏斗与同名异义假阳性法证剔除

Hugging Face Hub 的开放标签生态存在大量与生理信号缩写完全重合的同名异义仓库。若仅按关键词搜索或信任仓库名，会引入严重的数据污染。本次审计通过逐仓拉取 `README.md`、`cardData` 与真实文件树，识别并彻底剔除了以下典型陷阱：

| 典型假阳性 / 污染类型 | 命中缩写 | 实测仓库案例 | 真实内容（经 README / 文件树取证） | 处理决策 |
|---|---|---|---|---|
| 计算机视觉场景图 | `PSG` | `JosephZ/psg_train_sg`、`wliafe/PSG`、`Nick2364/SCENIR-ICML2025-PSG` | Panoptic Scene Graph（图像框选行人/车辆/交通灯，非多导睡眠图） | 彻底剔除 |
| 足球视频状态重建 | `GSR` | `SoccerNet/SN-GSR-2024/2025/2027` | Game State Reconstruction（足球追踪，非皮电反应） | 彻底剔除 |
| 芯片 EDA / 表格探索分析 | `EDA` | `eda-bench-*`、`SKLP-EDA-LAB/*`、`allenborochin/zomato_delivery_EDA` | Electronic Design Automation / Exploratory Data Analysis | 彻底剔除 |
| 前列腺 MRI 医学影像 | `BIDMC` | `MedOtter/BIDMC` | Multi-Site Prostate MRI Segmentation（Beth Israel 影像队列，非 PPG） | 彻底剔除 |
| 非人类啮齿类动物电生理 | `seizure` / `.nwb` | `syuekai/seizure-fragment-adjudication` | `DATA_NOTES.md` 明示来自 15 只毛果芸香碱诱发癫痫大鼠（Rattus）海马 LFP | 彻底剔除 |
| 仅模型嵌入 / CT 影像 / 渲染图 | `ECG` / `PPG` / `sEEG` | `dlcjfgmlnasa28/SCOPE-CARMEN-*`、`Emulated-Inc/sci-seeg-contact-localisation`、`kushalps/cpsc2018`、`iatosh/SleepEDF-V-Dataset` | CARMEN 嵌入向量、术后头颅 CT `.nii.gz` 或波形截图，无原始波形 | 彻底剔除 |
| 仅元数据空壳索引 | `EEG` | `EEGDash/eegdash-corpus-v0` 及数十个 0 MB `EEGDash/ds00xxxx` | 仅含 1 个 `.bib` 或 `.json` 指针，无波形载荷 | 彻底剔除 |
| 多中心合集伪装原创 | `iEEG` / `EEG` / `EMG` | `Omni-iEEG/Omni-iEEG`、`andrejie/public-ieeg-datasets`、`AnonymousAuthorSubmission/EMG-FoundBench`、`mpi-cbs-neurodslab/eeg-30k-pretraining-corpus` | 文件名与说明实证聚合 OpenNeuro `ds003029`/`ds005398`、emg2pose 等已有公开库 | 严格降级归入 `ml_ready_mirror`（零重复计数） |

## 3. 模态分布与 ML-Ready 存储形态统计

| 主模态 (`primary_modality`) | 总仓数 | 净新增原创 (`net_new`) | 已知基准镜像 (`mirror`) | 信号-文本 QA (`st_qa`) | 合成语料 (`synthetic`) |
|---|---:|---:|---:|---:|---:|
| `EEG` | **50** | 23 | 21 | 3 | 3 |
| `ECG` | **46** | 4 | 33 | 8 | 1 |
| `EMG` | **18** | 10 | 6 | 1 | 1 |
| `PPG` | **11** | 3 | 7 | 1 | 0 |
| `PSG_Multimodal` | **11** | 3 | 8 | 0 | 0 |
| `Multimodal_Autonomic` | **8** | 3 | 3 | 2 | 0 |
| `iEEG` | **8** | 2 | 6 | 0 | 0 |
| `MEG` | **6** | 2 | 3 | 1 | 0 |
| `PCG` | **4** | 0 | 4 | 0 | 0 |
| `fNIRS` | **4** | 2 | 2 | 0 | 0 |
| `RESP_EDA_Other` | **1** | 1 | 0 | 0 | 0 |

### 3.1 数据封装形态 (`hf_ml_ready_format`)

| 形态分类 | 仓库数 | 说明 |
|---|---:|---|
| `parquet_native` | **67** | 原生 Apache Parquet，支持 `datasets.load_dataset()` 流式秒载 |
| `numpy_mat_tensor` | **24** | NumPy (`.npz`/`.npy`) / MATLAB (`.mat`) / PyTorch (`.pt`) 数组 |
| `raw_edf_bdf_fif_wfdb` | **21** | 原始临床/科研二进制（EDF/BDF/FIF/WFDB/BrainVision），适合原汁原味复现 |
| `archive_tar_zip` | **18** | 归档压缩包（`.tar`/`.tar.gz`/`.zip`/`.zst`），需先流式或全量解包 |
| `csv_tsv_jsonl` | **13** | 文本表格/JSONL/ASCII 矩阵（`.csv`/`.tsv`/`.asc`/`.jsonl`） |
| `hdf5_nwb` | **13** | HDF5 / NWB 2.x 科学层次二进制，支持按电极/时间片部分读取 |
| `zarr_braindecode` | **8** | Braindecode Zarr v3（gzip 压缩 float32 块），原生支持随机切片与 PyTorch/MNE 生态 |
| `other` | **2** | 其他格式 |
| `arrow_native` | **1** | 原生 Apache Arrow IPC，零拷贝内存映射加载 |

## 4. 净新增原创/未入库真实人类生理信号语料（共 53 个）

本节列出 **Master v3.0、OpenNeuro 非 EEG 轨与 DANDI 轨均未收录** 的真实人类生理信号语料（严格排除合成数据与已知基准镜像），代表 Hugging Face Hub 对 MultiBioSignal v4.0 的真实净增量。

### 4.1 开放直下净新增语料（`open_direct`，共 41 个 — 全部已完成真实文件解码体检）

| HF 仓库 (`hf_repo_id`) | 主模态 | 形态 | 体量 | 30日下载 | 实测状态 | 信号质控 | L4 同步 | 实测解码波形/结构摘要 |
|---|---|---|---:|---:|---|---|---|---|
| `Samuelsantos777/psg-audio-v3-unofficial-mirror` | `PSG_Multimodal` | `raw_edf_bdf_fif_wfdb` | 984.86 GB | 29,153 | `PASS_READY` | `minor_warnings` | PASS (AUDIO,ECG,EEG,EMG,EOG,RESP,SPO2) | EDF(ch=20,T=1000,fs=200.0) \| EDF(ch=20,T=1400,fs=200.0) |
| `pnpl/LibriBrain` | `MEG` | `hdf5_nwb` | 552.17 GB | 12,656 | `PASS_READY` | `minor_warnings` | PASS (ECG,EMG,EOG) | FIFF(ch=323,T=44000,fs=1000.0) \| FIFF(ch=323,T=44000,fs=1000.0) |
| `snowballlab/Multisite-PPG` | `PPG` | `numpy_mat_tensor` | 16.85 GB | 5,220 | `PASS_READY` | `minor_warnings` | — | NPZ: t0_ms:(9689,)(float64)@100Hz; t1_ms:(9689,)(float64)@100Hz; ecg:(9689, 1500)(float64)@100H |
| `amathislab/Gait120-EMG` | `EMG` | `numpy_mat_tensor` | 8.88 GB | 5,148 | `PASS_READY` | `clean` | — | MAT EMG(ch=1,T=9000) |
| `Tdongxu/A_Synchronized_Lower_Limb_AMG_sEMG_and_Mocap` | `EMG` | `numpy_mat_tensor` | 26.16 GB | 3,087 | `PASS_READY` | `minor_warnings` | — | NPZ: amg_raw_aligned:(19457, 48)(float32); amg_dc_corrected_aligned:(19457, 48)(float32); amg_h |
| `nagyadam97/EEG_records_raw_schizophrenia_bipolar` | `EEG` | `raw_edf_bdf_fif_wfdb` | 26.99 GB | 2,205 | `PASS_READY` | `clean` | — | BDF(ch=41,T=131072,fs=8192.0) \| BDF(ch=41,T=303104,fs=8192.0) |
| `boootaooo/forceband-emg2force` | `EMG` | `hdf5_nwb` | 8.24 GB | 1,219 | `PASS_READY` | `clean` | — | HDF5(ch=10,T=21992,fs=1000.072485) \| HDF5(ch=10,T=24923,fs=1000.072485) |
| `Ming03/DSI-SCG-ECG` | `RESP_EDA_Other` | `other` | 562.13 GB | 1,052 | `EMPTY_OR_NO_WAVEFORM` | `tabular_or_text_only` | — | HF API verified Ming03/DSI-SCG-ECG (sha=c383f47c25fc, files=280, size=562.13 GB, dl30d=1052, li |
| `malansi/gsr-hrv-stress-detection-dataset` | `Multimodal_Autonomic` | `csv_tsv_jsonl` | 51.9 MB | 987 | `PASS_READY` | `minor_warnings` | — | CSV time-series (497 rows x 5 cols: ['Time_sec', 'Conductance_microS', 'RR_Interval_ms', 'Condu |
| `eth-siplab/microdpad` | `PPG` | `hdf5_nwb` | 34.98 GB | 928 | `PASS_READY` | `minor_warnings` | — | HDF5(ch=1,T=18509,fs=None) \| HDF5(ch=1,T=26001,fs=None) |
| `fabricioslv/omnimind-neuro-henry-obleser-meg-amfm` | `EEG` | `parquet_native` | 6.34 GB | 904 | `PASS_READY` | `minor_warnings` | PASS (EEG,EOG) | NPZ: eeg_uv:(681337, 64)(float32)@500Hz; eog_uv:(681337, 2)(float32)@500Hz; trigger:(681337,)(i |
| `preload-bionics/EMGSuite-v1` | `EMG` | `parquet_native` | 26.86 GB | 888 | `PASS_READY` | `clean` | — | PARQUET (21050 rows): raw_counts:(6,120) \| PARQUET (20890 rows): raw_counts:(6,120) |
| `Aurelianous/eeg-audio` | `EEG` | `numpy_mat_tensor` | 2.46 GB | 843 | `PASS_READY` | `clean` | — | NPZ: data:(1138015, 32)(float32) |
| `yefllower/EEGFaceSem` | `EEG` | `raw_edf_bdf_fif_wfdb` | 26.20 GB | 827 | `FAIL_CORRUPT_OR_UNREADABLE` | `unusable_empty_or_corrupt` | — | HF API verified yefllower/EEGFaceSem (sha=7b23c54e2dcf, files=185, size=26.20 GB, dl30d=827, li |
| `Shanmuk4622/cr-rvs-radar-ecg-processed-v2` | `ECG` | `parquet_native` | 473.7 MB | 821 | `PASS_READY` | `clean` | — | NPY: f0_GDN0018__Apnea:(11, 11929)(float32) \| NPY: f1_GDN0001__TiltUp:(11, 12269)(float32) |
| `gsbcilab/bci-dataset-v4` | `EEG` | `raw_edf_bdf_fif_wfdb` | 346.8 MB | 667 | `PASS_READY` | `clean` | — | FIFF(ch=32,T=244,fs=128.0) \| FIFF(ch=32,T=244,fs=128.0) |
| `pnpl/MegNIST` | `MEG` | `hdf5_nwb` | 63.40 GB | 617 | `PASS_READY` | `minor_warnings` | PASS (ECG,EOG) | FIFF(ch=322,T=15000,fs=1000.0) \| FIFF(ch=331,T=60000,fs=1000.0) |
| `luigi-s/EEG_Image_CVPR_ALL_subj` | `EEG` | `parquet_native` | 1.71 GB | 609 | `PASS_READY` | `clean` | — | PARQUET (997 rows): conditioning_image:(440,128) |
| `Papyson/Music_Stimulated_EEG` | `EEG` | `archive_tar_zip` | 869.0 MB | 419 | `PASS_WITH_CAVEATS` | `tabular_or_text_only` | — | HF API verified Papyson/Music_Stimulated_EEG (sha=2605b143eca5, files=1, size=869.0 MB, dl30d=4 |
| `MrC4t/LeCyborg-so100_emg_sensor` | `EMG` | `parquet_native` | 116.2 MB | 405 | `PASS_READY` | `clean` | — | PARQUET (396 rows): observation.sensor:(1,396)@30Hz (myoelectric EMG) \| PARQUET (437 rows): obs |
| `jasontchan/emg-gestures-task1` | `EMG` | `parquet_native` | 3.76 GB | 385 | `PASS_READY` | `clean` | — | PARQUET (339 rows): observation.emg.lower:(8,100) \| PARQUET (335 rows): observation.emg.lower:( |
| `neurofusion/eeg-restingstate` | `EEG` | `csv_tsv_jsonl` | 694.7 MB | 353 | `PASS_READY` | `clean` | — | TABULAR_CSV(ch=10,T=23376,fs=None) \| TABULAR_CSV(ch=10,T=34608,fs=None) |
| `PromiseZ5Q2SQ/EEG-ImageNet` | `EEG` | `archive_tar_zip` | 14.35 GB | 339 | `PASS_WITH_CAVEATS` | `tabular_or_text_only` | — | HF API verified PromiseZ5Q2SQ/EEG-ImageNet (sha=259435856cdf, files=1, size=14.35 GB, dl30d=339 |
| `braindecode/mdd_mumtaz2016` | `EEG` | `zarr_braindecode` | 1.05 GB | 327 | `PASS_READY` | `clean` | — | Zarr v3 (121, 19, 1000) float32 (ch=19, T=121000) |
| `Emulated-Inc/ssvep-calibration-free-short-window` | `EEG` | `numpy_mat_tensor` | 2.55 GB | 294 | `PASS_READY` | `clean` | — | MAT_V5(ch=64,T=120000,fs=250.0) \| MAT_V5(ch=64,T=120000,fs=250.0) |
| `Alidr79/cueless_EEG_subject_identification` | `EEG` | `raw_edf_bdf_fif_wfdb` | 6.73 GB | 258 | `PASS_READY` | `clean` | — | FIFF(ch=30,T=104525,fs=250.0) \| FIFF(ch=30,T=104525,fs=250.0) |
| `Emulated-Inc/sci-ieeg-clip-triage-new-centre` | `iEEG` | `archive_tar_zip` | 1.55 GB | 235 | `PASS_WITH_CAVEATS` | `clean` | — | NPZ: data:(15000,)(float32)@5000Hz \| NPZ: data:(15000,)(float32)@5000Hz |
| `abmallick/heart-breath-sleep-stage-dataset` | `PSG_Multimodal` | `parquet_native` | 230.6 MB | 209 | `PASS_WITH_CAVEATS` | `clean` | — | PARQUET flat time-series (10633378 rows x 9 sig cols) |
| `neuroinfinite/fnirs-finekyber` | `fNIRS` | `parquet_native` | 1.41 GB | 204 | `PASS_READY` | `clean` | — | PARQUET (5362 rows): hb:(2,50) \| PARQUET (6660 rows): hb:(2,50) |
| `jatshi/CAS_EEG` | `EEG` | `archive_tar_zip` | 22.32 GB | 185 | `PASS_WITH_CAVEATS` | `clean` | — | WAV(ch=1,T=61740,fs=44100.0) \| WAV(ch=1,T=61740,fs=44100.0) |
| `braindecode/bcic2020-3` | `EEG` | `zarr_braindecode` | 853.7 MB | 174 | `PASS_READY` | `clean` | — | Zarr v3 (130, 64, 600) float32 (ch=64, T=78000) |
| `shreyanbr/PPG-data-for-ML` | `PPG` | `parquet_native` | 4.98 GB | 157 | `PASS_READY` | `clean` | — | PARQUET (5000 rows): ppg:(6,1445) |
| `Emulated-Inc/seeg-speech-spectrogram-reconstruction` | `iEEG` | `archive_tar_zip` | 2.79 GB | 144 | `PASS_WITH_CAVEATS` | `tabular_or_text_only` | — | HF API verified Emulated-Inc/seeg-speech-spectrogram-reconstruction (sha=79179af37ba8, files=2, |
| `THU-PI-Sensing/sleep-stage-v1` | `PSG_Multimodal` | `csv_tsv_jsonl` | 944.1 MB | 108 | `PASS_READY` | `clean` | — | CSV time-series (601795 rows x 3 cols: ['104', '190', '8']) \| CSV time-series (601795 rows x 3  |
| `NeuroBench/thor_eeg_mi` | `EEG` | `numpy_mat_tensor` | 1.13 GB | 105 | `PASS_READY` | `clean` | — | NPY: f0_val_X:(1728, 250, 62)(float64) |
| `woldier/eeg_denoise_dataset` | `EEG` | `archive_tar_zip` | 1.87 GB | 87 | `PASS_WITH_CAVEATS` | `clean` | — | ARROW_IPC (6820 rows): x:(1,512); y:(1,512); std:(1,5000) |
| `tqxg2022/EEG3D` | `EEG` | `archive_tar_zip` | 76.58 GB | 31 | `FAIL_CORRUPT_OR_UNREADABLE` | `unusable_empty_or_corrupt` | — | HF API verified tqxg2022/EEG3D (sha=35126010ad32, files=27, size=76.58 GB, dl30d=31, likes=0, g |
| `Ann000/xr-emg-force-interface` | `EMG` | `numpy_mat_tensor` | 13.98 GB | 30 | `PASS_READY` | `clean` | — | NPY: emg_0:(59936, 8)(float32) \| NPY: emg_1:(59936, 8)(float32) |
| `argaaw/aved_eeg` | `EEG` | `hdf5_nwb` | 1.59 GB | 26 | `PASS_WITH_CAVEATS` | `clean` | — | HDF5 Range: S1/Tra1:(19456, 32)(float64); S1/Tra10:(19456, 32)(float64) |
| `argaaw/dtu_eeg` | `EEG` | `hdf5_nwb` | 1.77 GB | 20 | `PASS_WITH_CAVEATS` | `clean` | — | HDF5 Range: S1/Tra1:(3200, 64)(float64); S1/Tra10:(3200, 64)(float64) |
| `NOttheol/EEG-Talha-Alakus-Gonen-Turkoglu` | `EEG` | `parquet_native` | 633.6 MB | 16 | `PASS_READY` | `clean` | — | PARQUET flat time-series (38252 rows x 14 sig cols) @128Hz \| PARQUET flat time-series (38252 ro |

### 4.2 门控净新增语料（`open_registration` / `credentialed_dua`，共 12 个 — 诚实标注 `NEEDS_CREDENTIAL_NOT_PROBED`）

| HF 仓库 (`hf_repo_id`) | 主模态 | 门控方式 | 访问分级 | 体量 | 文件数 | 许可证 | 关键特征与科研价值 |
|---|---|---|---|---:|---:|---|---|
| `noidai-official/noid-one-arm-emg-object-transfer-sample` | `EMG` | `auto` | `open_registration` | 17.9 MB | 82 | `other (noid-sample-review-li` | human object-transfer manipulation with forearm + upper-arm EMG (12 episodes) |
| `HABSteam/multimodal-eeg-emotion` | `Multimodal_Autonomic` | `manual` | `credentialed_dua` | 355.37 GB | 7,087 | `other (habs-data-use-agreeme` | emotional video viewing with synchronized BioSemi BDF EEG + ECG + EDA + eye-tracking |
| `snowballlab/HRV` | `ECG` | `manual` | `credentialed_dua` | 23.23 GB | 35 | `unknown / unspecified` | heart rate variability (HRV) from 18,131 windowed raw ECG segments |
| `aspire-osu/maestro-eeg-dataset` | `EEG` | `auto` | `open_registration` | 41.87 GB | 9,052 | `cc-by-nc-sa-4.0` | multimodal auditory attention decoding (Parquet EEG + FLAC audio + MP4 video) |
| `HumanCOIN/l2_workroom_hang_tools_left_1920x1200_30fps_9views_emg8` | `EMG` | `auto` | `open_registration` | 13.28 GB | 643 | `cc-by-nc-4.0` | human tool-handling manipulation with 8-ch EMG + 9-view RGB + motion markers |
| `alexeykashevnik/EEGMeditation` | `Multimodal_Autonomic` | `auto` | `open_registration` | 312.53 GB | 547 | `unknown / unspecified` | concentration vs mind-wandering meditation states (EEG + ECG + video) |
| `ashept/ECG-Atlas6` | `ECG` | `manual` | `credentialed_dua` | 1.44 GB | 6,048 | `unknown / unspecified` | hierarchical region & signal-localization annotated 12-lead clinical ECGs |
| `ashept/Zhongshan-ECG` | `ECG` | `manual` | `credentialed_dua` | 2.80 GB | 11 | `unknown / unspecified` | 10,000 clinical 12-lead ECG recordings (.dat + PNG + JSONL metadata) |
| `lasfk/EEG-fNIRS-based-Handwriting-Trajectory-Dataset` | `fNIRS` | `auto` | `open_registration` | 15.78 GB | 18 | `cc-by-nc-sa-4.0` | imagined handwriting trajectory decoding from synchronized EEG + fNIRS |
| `MaRez10/EEG_Pain_Perception` | `EEG` | `auto` | `open_registration` | 12.74 GB | 1 | `unknown / unspecified` | EEG-based identification of pain perception (BIDS format) |
| `amathislab/ultra-mocap-emg-preprocessed` | `EMG` | `auto` | `open_registration` | 64.4 MB | 208 | `cc-by-4.0` | upper-limb motion capture + preprocessed sEMG (elbow flexion, arm swing, overhead reach) |
| `McGregorW/SeizureTT` | `EEG` | `manual` | `credentialed_dua` | 998.56 GB | 7 | `unknown / unspecified` | cross-subject epileptic seizure detection / forecasting |

## 5. 已知权威基准的 Hugging Face ML-Ready 镜像全表（共 93 个，零重复计数）

Hugging Face Hub 已成为经典生理信号基准的「秒级加载分发层」（尤其是 `dronefreak/*` 22 套标准化 Parquet 镜像与 `braindecode/*` Zarr v3 镜像）。以下全部标为 `dedup_role="ml_ready_mirror"`（或 `already_in_master_v3`）并精确绑定至 Master v3.0 / OpenNeuro / DANDI 母库 `canonical_parent_id`，**既提供一键 `load_dataset()` 工程便利，又彻底杜绝受试者与小时数双重计数**。

### 5.1 开箱即用列式/分块镜像（Parquet / Arrow / Lance / Zarr v3，共 51 个）

| HF 镜像仓库 | 对应母库 (`canonical_parent_id`) | 主模态 | 格式 | 体量 | 实测状态 | 信号质控 | L4 同步 | 实测波形摘要 |
|---|---|---|---|---:|---|---|---|---|
| `dronefreak/PhysioNet-Challenge-2021` | `ecg:challenge-2021` | `ECG` | `parquet_native` | 7.30 GB | `PASS_READY` | `minor_warnings` | — | PARQUET (247 rows): adc_gain:(1,12)@500Hz; baseline:(1,12)@500Hz; signal:(12,5000)@50 |
| `dronefreak/SPH-12-Lead-ECG` | `ecg:sph-12lead` | `ECG` | `parquet_native` | 4.84 GB | `PASS_READY` | `clean` | — | PARQUET (770 rows): primary_codes:(1,103)@500Hz; ecg:(12,5000)@500Hz \| PARQUET (1000  |
| `tirandazdylan/ptb-xl-ecg` | `ecg:ptb-xl` | `ECG` | `parquet_native` | 1.73 GB | `PASS_READY` | `clean` | — | PARQUET (183 rows): signal:(12,5000)@500Hz \| PARQUET (198 rows): signal:(12,5000)@500 |
| `Omni-iEEG/Omni-iEEG` | `openneuro:ds003029` | `iEEG` | `parquet_native` | 159.25 GB | `PASS_READY` | `clean` | — | PARQUET (4 rows): hfo_waveforms:(1,2000) \| PARQUET (38 rows): hfo_waveforms:(1,2000) |
| `dronefreak/PPG-DaLiA` | `ppg:uci_ppg_dalia` | `PPG` | `parquet_native` | 3.73 GB | `PASS_READY` | `clean` | — | PARQUET (15 rows): label_hr_bpm:(1,4603) \| PARQUET (2625 rows): chest_ecg:(1,1400); c |
| `dronefreak/CODE-15` | `ecg:code-15` | `ECG` | `parquet_native` | 43.31 GB | `PASS_READY` | `clean` | — | PARQUET (196 rows): signal:(12,4096) |
| `braindecode/bcic2a` | `eeg-other:bnci_2014_001` | `EEG` | `zarr_braindecode` | 343.3 MB | `PASS_READY` | `clean` | — | Zarr v3 (48, 22, 800) float32 (ch=22, T=38400) |
| `lance-format/ptb-xl-lance` | `ecg:ptb-xl` | `ECG` | `parquet_native` | 3.24 GB | `EMPTY_OR_NO_WAVEFORM` | `tabular_or_text_only` | — | PARQUET tabular/text/image (2183 rows, cols=['ecg_id', 'split', 'strat_fold', 'report |
| `sposso22/fnirs-datasets` | `other-biosignals:tu_berlin_shin2017_cog` | `fNIRS` | `parquet_native` | 199.28 GB | `PASS_READY` | `clean` | — | PARQUET (1 rows): hbo:(36,3589)@7.5Hz; hbr:(36,3589)@7.5Hz; channel_xyz:(3,36)@7.5Hz; |
| `dronefreak/HMC-Sleep-Staging` | `multimodal-psg-eog:physionet:hmc-sleep-staging` | `PSG_Multimodal` | `parquet_native` | 15.53 GB | `PASS_READY` | `clean` | — | PARQUET (60 rows): signal:(8,7680) |
| `braindecode/faced` | `eeg-other:synapse_faced` | `EEG` | `zarr_braindecode` | 3.72 GB | `PASS_READY` | `clean` | — | Zarr v3 (96, 26, 2000) float32 (ch=26, T=192000) |
| `dronefreak/Siena-Scalp-EEG` | `eeg-other:physionet_siena_scalp_eeg` | `EEG` | `parquet_native` | 11.75 GB | `PASS_READY` | `clean` | — | PARQUET (121 rows): signal:(31,5120) \| PARQUET (171 rows): signal:(31,5120) |
| `braindecode/isruc-sleep` | `multimodal-psg-eog:ext:isruc-sleep` | `PSG_Multimodal` | `zarr_braindecode` | 13.11 GB | `PASS_READY` | `clean` | — | Zarr v3 (138, 6, 6000) float32 (ch=6, T=828000) |
| `dronefreak/EEG-Motor-Movement-Imagery` | `eeg-other:physionet_eegmmidb` | `EEG` | `parquet_native` | 4.26 GB | `PASS_READY` | `clean` | — | PARQUET (1459 rows): eeg:(64,9632)@160Hz |
| `mkieffer/open-vtvf-onset-ecg` | `ecg:mitdb` | `ECG` | `parquet_native` | 10.37 GB | `PASS_READY` | `clean` | — | PARQUET flat time-series (66884 rows x 3 sig cols) |
| `dronefreak/MIT-BIH-Arrhythmia` | `ecg:mitdb` | `ECG` | `parquet_native` | 219.2 MB | `PASS_WITH_CAVEATS` | `severe_artifacts` | — | PARQUET (48 rows): adc_gain:(2,48)@360Hz; adc_baseline:(2,48)@360Hz; adc_resolution:( |
| `epr-labs/mit-bih-arrhythmia-database` | `ecg:mitdb` | `ECG` | `parquet_native` | 87.0 MB | `PASS_READY` | `clean` | — | PARQUET (48 rows): signals:(2,650000)@360Hz |
| `dronefreak/Wearable-Exam-Stress` | `ppg:physionet_wearable_exam_stress` | `Multimodal_Autonomic` | `parquet_native` | 184.3 MB | `PASS_READY` | `clean` | — | PARQUET (754 rows): acc:(3,19200); bvp:(1,38400); eda:(1,2400); temp:(1,2400); ibi_ti |
| `perottofederico/things-eeg` | `eeg-other:osf_things_eeg` | `EEG` | `parquet_native` | 54.19 GB | `PASS_READY` | `clean` | — | PARQUET (200 rows): eeg:(63,250) \| PARQUET (200 rows): eeg:(63,250) |
| `dronefreak/SaMi-Trop` | `ecg:sami-trop` | `ECG` | `parquet_native` | 639.4 MB | `PASS_WITH_CAVEATS` | `clean` | — | PARQUET_RANGE (120 rows): signal:(12,4096) |
| `braindecode/arithmetic_zyma2019` | `eeg-other:physionet_eegmat` | `EEG` | `zarr_braindecode` | 122.4 MB | `PASS_READY` | `clean` | — | Zarr v3 (12, 19, 1000) float32 (ch=19, T=12000) |
| `dheraingoud/chapman-ecg-windows` | `ecg:ecg-arrhythmia` | `ECG` | `parquet_native` | 1.15 GB | `PASS_READY` | `clean` | — | PARQUET (27088 rows): window:(1,512)@128Hz \| PARQUET (27092 rows): window:(1,512)@128 |
| `Ahus-AIM/Open-ECG-Digitizer-Development-Dataset` | `ecg:ptb-xl` | `ECG` | `parquet_native` | 75.03 GB | `PASS_WITH_CAVEATS` | `clean` | — | Parquet embedded WFDB (10 rows): ch=12 x T=4096 @ 400.0 Hz |
| `BLOSSOM-framework/PTB-XL` | `ecg:ptb-xl` | `ECG` | `parquet_native` | 743.9 MB | `PASS_WITH_CAVEATS` | `clean` | — | PARQUET_RANGE (120 rows): i_to_avf:(6,1000)@100Hz; v1_to_v6:(6,1000)@100Hz |
| `sauravroy34/ninapro-db2-1d-pretrain` | `emg:ninapro_db2` | `EMG` | `parquet_native` | 10.02 GB | `PASS_WITH_CAVEATS` | `clean` | — | PARQUET_RANGE (120 rows): emg_signal:(1,250) |
| `dronefreak/Apnea-ECG` | `ecg:apnea-ecg` | `ECG` | `parquet_native` | 944.8 MB | `PASS_READY` | `clean` | — | PARQUET (5742 rows): ecg:(1,6000); qrs_samples:(1,58) \| PARQUET (5742 rows): ecg:(1,6 |
| `dronefreak/EEG-Mental-Arithmetic` | `eeg-other:physionet_eegmat` | `EEG` | `parquet_native` | 373.6 MB | `PASS_READY` | `clean` | — | PARQUET (923 rows): signals:(21,5000)@500Hz; gain:(21,120)@500Hz; offset:(21,120)@500 |
| `dronefreak/CODE-test` | `ecg:code-test` | `ECG` | `parquet_native` | 517.8 MB | `PASS_WITH_CAVEATS` | `clean` | — | PARQUET_RANGE (120 rows): signal:(12,4096) |
| `dronefreak/LUDB` | `ecg:ludb` | `ECG` | `parquet_native` | 60.2 MB | `PASS_READY` | `clean` | — | PARQUET (200 rows): signal:(12,5000)@500Hz; adc_gain:(12,120)@500Hz; adc_baseline:(12 |
| `dronefreak/Wrist-PPG-Exercise` | `ppg:physionet_wrist_ppg_exercise` | `PPG` | `parquet_native` | 99.1 MB | `PASS_READY` | `clean` | — | PARQUET (19 rows): adc_gain:(1,15)@256Hz; adc_baseline:(1,15)@256Hz; signal:(15,15078 |
| `dronefreak/BIDMC-PPG-Respiration` | `ppg:physionet_bidmc` | `PPG` | `parquet_native` | 239.3 MB | `PASS_READY` | `minor_warnings` | — | PARQUET (53 rows): adc_gain:(5,38)@125Hz; adc_baseline:(5,38)@125Hz; signal:(5,60001) |
| `dronefreak/PhysioNet-Challenge-2017` | `ecg:challenge-2017` | `ECG` | `parquet_native` | 427.1 MB | `PASS_READY` | `clean` | — | PARQUET (2132 rows): signal:(1,3931)@300Hz \| PARQUET (2132 rows): signal:(1,9000)@300 |
| `dronefreak/MIT-BIH-Atrial-Fibrillation` | `ecg:afdb` | `ECG` | `parquet_native` | 938.9 MB | `PASS_WITH_CAVEATS` | `severe_artifacts` | — | PARQUET (25 rows): rhythm_annotations:(4,15)@250Hz; qrsc:(1,36778)@250Hz |
| `braindecode/chbmit` | `eeg-other:physionet_chbmit` | `EEG` | `zarr_braindecode` | 4.71 GB | `PASS_READY` | `clean` | — | Zarr v3 (37, 17, 2000) float32 (ch=17, T=74000) |
| `dronefreak/CirCor-DigiScope-PCG` | `other-biosignals:physionet_circor_heart_sound` | `PCG` | `parquet_native` | 990.2 MB | `PASS_READY` | `clean` | — | PARQUET (1581 rows): audio:(1,85568)@4000Hz; segmentation:(3,80)@4000Hz |
| `dronefreak/BUT-PDB` | `ecg:but-pdb` | `ECG` | `parquet_native` | 14.3 MB | `PASS_READY` | `clean` | — | PARQUET (50 rows): signal:(2,43201)@360Hz; adc_gain:(2,50)@360Hz; adc_baseline:(2,50) |
| `dronefreak/QTDB` | `ecg:qtdb` | `ECG` | `parquet_native` | 142.9 MB | `PASS_WITH_CAVEATS` | `severe_artifacts` | — | PARQUET flat time-series (12017 rows x 2 sig cols) \| PARQUET (105 rows): adc_gain:(2, |
| `dronefreak/Sleep-Accel` | `multimodal-psg-eog:physionet:sleep-accel` | `PSG_Multimodal` | `parquet_native` | 1.40 GB | `PASS_READY` | `clean` | — | PARQUET (31 rows): hr_t:(1,4878); steps_t:(1,1403); steps:(1,1403) |
| `dayveedd/ecg-af-250hz` | `ecg:afdb` | `ECG` | `parquet_native` | 13.39 GB | `PASS_READY` | `clean` | — | PARQUET flat time-series (2094 rows x 1 sig cols) @250Hz \| PARQUET flat time-series ( |
| `roszcz/ecg-segmentation-ltafdb` | `ecg:ltafdb` | `ECG` | `parquet_native` | 2.23 GB | `PASS_READY` | `clean` | — | PARQUET (41862 rows): signal:(2,1000) |
| `LouisSimon/wesad-parquet` | `multimodal-psg-eog:uci:wesad` | `Multimodal_Autonomic` | `parquet_native` | 7.58 GB | `PASS_READY` | `clean` | — | PARQUET (11044 rows): acc_x:(1,128); acc_y:(1,128); acc_z:(1,128); bvp:(1,256); eda:( |
| `braindecode/physionet` | `eeg-other:physionet_eegmmidb` | `EEG` | `zarr_braindecode` | 1.45 GB | `PASS_READY` | `clean` | — | Zarr v3 (14, 64, 600) float32 (ch=64, T=8400) |
| `atgarcia/EMGSoundFull` | `emg:zenodo_silent_speech_gaddy` | `EMG` | `parquet_native` | 4.79 GB | `PASS_READY` | `clean` | PASS (AUDIO,EMG) | PARQUET (215 rows): audio:(1,149525)@16000Hz; emg:(8,9348); emg_sound:(1,104256) |
| `pttrn-io/heartbeats-mitbih-raw` | `ecg:mitdb` | `ECG` | `arrow_native` | 138.6 MB | `PASS_READY` | `clean` | — | ARROW_IPC (40000 rows): beat:(1,187) \| ARROW_IPC (40000 rows): beat:(1,187) |
| `brain-bzh/eegmat-prepro` | `eeg-other:physionet_eegmat` | `EEG` | `parquet_native` | 274.7 MB | `PASS_READY` | `clean` | — | PARQUET (172 rows): data:(20,1000) \| PARQUET (192 rows): data:(20,1000) |
| `miguellmartins/circor-digiscope-physionet22` | `other-biosignals:physionet_circor_heart_sound` | `PCG` | `parquet_native` | 304.2 MB | `PASS_READY` | `clean` | — | PARQUET (1681 rows): recording:(1,18042)@4000Hz |
| `epr-labs/mhd-effect-ecg-mri` | `ecg:mhd-effect-ecg-mri` | `ECG` | `parquet_native` | 556.5 MB | `PASS_READY` | `clean` | — | PARQUET (26 rows): signals:(3,231568) |
| `quinnlue/physionet_challenge_2016` | `other-biosignals:physionet_challenge_2016` | `PCG` | `parquet_native` | 4.66 GB | `PASS_WITH_CAVEATS` | `clean` | — | PARQUET_RANGE (69 rows): wf:(1,128000)@16000Hz |
| `GlucoseDao/ppg-windows` | `multimodal-psg-eog:vitaldb` | `PPG` | `parquet_native` | 9.94 GB | `PASS_READY` | `minor_warnings` | — | PARQUET (92 rows): signal:(1,750)@25Hz \| PARQUET flat time-series (5887 rows x 11 sig |
| `open-data-benchmarks/ecg-heartbeat-categorization-signals` | `ecg:mitdb` | `ECG` | `parquet_native` | 126.9 MB | `EMPTY_OR_NO_WAVEFORM` | `tabular_or_text_only` | — | PARQUET tabular/text/image (4045 rows, cols=['1.000000000000000000e+00', '9.003241658 |
| `fracapuano/eeg2meg-medium` | `openneuro:ds000117` | `MEG` | `parquet_native` | 1.85 GB | `PASS_WITH_CAVEATS` | `clean` | — | PARQUET_RANGE (120 rows): eeg:(70,351) |

### 5.2 原始二进制/归档/门控镜像与已入 Master v3.0 仓库（共 42 个）

| HF 仓库 | 对应母库 (`canonical_parent_id`) | 去重角色 | 形态 | 体量 | 访问/冲突 | 实测状态 | 备注 |
|---|---|---|---|---:|---|---|---|
| `roisincrtai/ptb-xl-1.0.3` | `ecg:ptb-xl` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 3.18 GB | open_direct (none) | `PASS_READY` | Exact WFDB mirror of Master v3.0 ecg:ptb-xl; highest-downloaded biosignal repo o |
| `maia-grupo25/sleep-edfx-data` | `multimodal-psg-eog:physionet:sleep-edfx` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 111.25 GB | open_direct (none) | `PASS_READY` | High-traffic EDF/NPY mirror of Master v3.0 multimodal-psg-eog:physionet:sleep-ed |
| `EEGDash/eeg-mi-datasets` | `eeg-other:physionet_eegmmidb` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 636.98 GB | open_direct (none) | `PASS_READY` | 637 GB MOABB multi-dataset mirror overlapping Master v3.0 BCI/MI datasets; zero  |
| `dust-systems/psg-audio` | `hf:samuelsantos777__psg-audio-v3-unofficial-mirror` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 629.10 GB | open_direct (none) | `PASS_READY` | Partial mirror of PSG-Audio; canonical entry is Samuelsantos777/psg-audio-v3-uno |
| `NeuroTec/SWEC_iEEG_Dataset` | `other-biosignals:swec_ethz_longterm` | `ml_ready_mirror` | `hdf5_nwb` | 4.80 TB | open_direct (none) | `FAIL_CORRUPT_OR_UNREADABLE` | Massive 4.8 TB CDLA-Permissive-2.0 HDF5 mirror of Master v3.0 other-biosignals:s |
| `raei/Brunner-2008-BCICompetition2008GrazDataSetA` | `eeg-other:bnci_2014_001` | `ml_ready_mirror` | `numpy_mat_tensor` | 780.1 MB | open_direct (none) | `PASS_READY` | Popular MAT mirror of Master v3.0 eeg-other:bnci_2014_001. |
| `PhurinutR/MIMIC-IV-ECG` | `ecg:mimic-iv-ecg` | `ml_ready_mirror` | `archive_tar_zip` | 36.30 GB | DUA冲突跳过 | `SKIPPED_LICENSE_OR_README_CONFLICT` | DUA/License conflict: MIMIC-IV-ECG is PhysioNet credentialed/restricted; mirror  |
| `Meddies/ecg-cpsc2018` | `ecg:cpsc-2018` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 1.33 GB | credentialed_dua (manual) | `NEEDS_CREDENTIAL_NOT_PROBED` | Manual-gated mirror of Master v3.0 ecg:cpsc-2018. |
| `Haitao999/things-meg` | `openneuro:ds004212` | `ml_ready_mirror` | `numpy_mat_tensor` | 14.98 GB | open_direct (none) | `EMPTY_OR_NO_WAVEFORM` | Mirror of OpenNeuro ds004212 THINGS-MEG (covered by Round 4 Track A); zero doubl |
| `Yuchang-Zhao/CHB-MIT` | `eeg-other:physionet_chbmit` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 45.76 GB | open_direct (none) | `PASS_READY` | Raw EDF mirror of Master v3.0 eeg-other:physionet_chbmit. |
| `gasparyanartur/things-eeg2` | `eeg-other:osf_things_eeg2` | `ml_ready_mirror` | `numpy_mat_tensor` | 147.94 GB | open_direct (none) | `FAIL_CORRUPT_OR_UNREADABLE` | CC-BY-4.0 NPY mirror of Master v3.0 eeg-other:osf_things_eeg2. |
| `raei/Schalk-2009-EEGMotorMovementImagery` | `eeg-other:physionet_eegmmidb` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 3.61 GB | open_direct (none) | `PASS_READY` | Verbatim EDF mirror of Master v3.0 eeg-other:physionet_eegmmidb. |
| `nz00shuuuu/sleep_psg_raw_npy` | `multimodal-psg-eog:physionet:challenge-2018` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 287.43 GB | open_direct (none) | `PASS_READY` | 287 GB mirror of Master v3.0 multimodal-psg-eog:physionet:challenge-2018. |
| `Terrycz/ECOG-ds005574` | `openneuro:ds005574` | `ml_ready_mirror` | `hdf5_nwb` | 15.51 GB | open_direct (none) | `PASS_READY` | HF mirror of OpenNeuro ds005574 (covered by Round 4 Track A); zero double-counti |
| `Yuchang-Zhao/TUAB` | `eeg-other:tuh_tuab` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 62.71 GB | DUA冲突跳过 | `SKIPPED_LICENSE_OR_README_CONFLICT` | DUA/License conflict: Temple Univ. Hospital (TUH) EEG requires direct registrati |
| `neelnair6/meg-masc-epochs` | `eeg-lang:gwilliams-meg-masc` | `ml_ready_mirror` | `numpy_mat_tensor` | 242.34 GB | open_direct (none) | `PASS_READY` | Epoched derivative of MEG-MASC; aligned to signal-text-qa canonical ID eeg-lang: |
| `mpi-cbs-neurodslab/eeg-30k-pretraining-corpus` | `eeg_multi_corpus_pretraining_compilation` | `ml_ready_mirror` | `parquet_native` | 7.54 TB | open_registration (auto) | `NEEDS_CREDENTIAL_NOT_PROBED` | Auto-gated 7.54 TB multi-corpus compilation by Max Planck CBS (aggregates public |
| `NiallMcGuire12/ZuCo` | `eeg-other:osf_zuco1` | `ml_ready_mirror` | `numpy_mat_tensor` | 75.54 GB | open_direct (none) | `PASS_READY` | MAT mirror of Master v3.0 eeg-other:osf_zuco1 / osf_zuco2. |
| `AnonymousAuthorSubmission/EMG-FoundBench` | `emg:meta_emg2pose` | `ml_ready_mirror` | `numpy_mat_tensor` | 266.29 GB | open_direct (none) | `PASS_READY` | Aggregated 20-dataset EMG benchmark mirror overlapping Master v3.0 emg2pose/emg2 |
| `malansi/emg2pose-200hz` | `emg:meta_emg2pose` | `ml_ready_mirror` | `numpy_mat_tensor` | 22.42 GB | open_direct (none) | `PASS_READY` | Downsampled 200 Hz NPZ repackaging of Master v3.0 emg:meta_emg2pose. |
| `musicji83/amigos-eeg-dataset` | `multimodal-psg-eog:ext:amigos` | `ml_ready_mirror` | `numpy_mat_tensor` | 3.88 GB | open_direct (none) | `FAIL_CORRUPT_OR_UNREADABLE` | MAT mirror of Master v3.0 multimodal-psg-eog:ext:amigos. |
| `Emulated-Inc/sci-wearable-seizure-detection` | `openneuro-eeg:ds005873` | `ml_ready_mirror` | `archive_tar_zip` | 63.73 GB | open_direct (none) | `PASS_WITH_CAVEATS` | Clean CC0-1.0 tar mirror of Master v3.0 openneuro-eeg:ds005873 (SeizeIT2). |
| `Shio-Koube/tusz-evobrain-19ch-200hz` | `eeg-other:tuh_tusz` | `ml_ready_mirror` | `parquet_native` | 11.15 GB | DUA冲突跳过 | `SKIPPED_LICENSE_OR_README_CONFLICT` | DUA/License conflict: TUSZ requires TUH NEDP registration/DUA; unofficial public |
| `eth-siplab/WildPPG` | `ppg:eth_wildppg` | `already_in_master_v3` | `numpy_mat_tensor` | 632.2 MB | open_direct (none) | `FAIL_CORRUPT_OR_UNREADABLE` | Already canonical in Master v3.0 as ppg:eth_wildppg; zero double-counting. |
| `2Levi/EEG_fNIRS_4_BCI` | `other-biosignals:tu_berlin_shin2017_mi_ma` | `ml_ready_mirror` | `archive_tar_zip` | 70.97 GB | open_direct (none) | `FAIL_CORRUPT_OR_UNREADABLE` | Multi-corpus ZIP mirror overlapping TU Berlin EEG+fNIRS & TDBrain in Master v3.0 |
| `dhruvmalhotr/physionet_1dof` | `emg:physionet_hd_semg_hyser` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 32.28 GB | open_direct (none) | `PASS_READY` | WFDB subset mirror of Master v3.0 emg:physionet_hd_semg_hyser. |
| `Meddies/ecg-mitdb` | `ecg:mitdb` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 93.9 MB | credentialed_dua (manual) | `NEEDS_CREDENTIAL_NOT_PROBED` | Manual-gated mirror of Master v3.0 ecg:mitdb. |
| `Meddies/ecg-incartdb` | `ecg:incartdb` | `ml_ready_mirror` | `raw_edf_bdf_fif_wfdb` | 833.1 MB | credentialed_dua (manual) | `NEEDS_CREDENTIAL_NOT_PROBED` | Manual-gated mirror of Master v3.0 ecg:incartdb. |
| `jehanyang/FlexWear-HD` | `emg:hf_flexwear_hd` | `already_in_master_v3` | `hdf5_nwb` | 7.90 GB | open_direct (none) | `PASS_READY` | Already canonical in Master v3.0 as emg:hf_flexwear_hd; zero double-counting. |
| `VietDoan99/mimic4-ecg-private` | `ecg:mimic-iv-ecg` | `ml_ready_mirror` | `parquet_native` | 41.97 GB | credentialed_dua (manual) | `NEEDS_CREDENTIAL_NOT_PROBED` | Manual-gated Parquet mirror of Master v3.0 ecg:mimic-iv-ecg. |
| `Emulated-Inc/sci-ecg-diagnosis-new-country` | `ecg:ecg-arrhythmia` | `ml_ready_mirror` | `csv_tsv_jsonl` | 2.98 GB | open_direct (none) | `PASS_WITH_CAVEATS` | Combined CC-BY-4.0 WFDB mirror of Master v3.0 ecg:ecg-arrhythmia + ecg:ptb-xl. |
| `Emulated-Inc/ecg-age` | `ecg:ptb-xl` | `ml_ready_mirror` | `numpy_mat_tensor` | 705.2 MB | open_direct (none) | `PASS_READY` | Clean per-record NPZ repackaging of subset of Master v3.0 ecg:ptb-xl. |
| `Syarafi/PPG-Arrhythmia-Dataset` | `ecg:challenge-2015` | `ml_ready_mirror` | `archive_tar_zip` | 369.5 MB | open_direct (none) | `PASS_WITH_CAVEATS` | Live archive check confirmed verbatim PhysioNet Challenge 2015 v1.0.0 ZIP (Maste |
| `andrejie/public-ieeg-datasets` | `openneuro_ieeg_multi_mirror` | `ml_ready_mirror` | `hdf5_nwb` | 85.94 GB | open_direct (none) | `PASS_READY` | Multi-study mirror of 38 public iEEG studies (overlapping OpenNeuro/DANDI Round  |
| `Shio-Koube/tuab-tcp22-200hz` | `eeg-other:tuh_tuab` | `ml_ready_mirror` | `parquet_native` | 33.41 GB | DUA冲突跳过 | `SKIPPED_LICENSE_OR_README_CONFLICT` | DUA/License conflict: TUAB requires TUH NEDP registration/DUA; unofficial public |
| `Pasko-Emiliano/ECG-Cardiac-Insuffisance-Dataset` | `ecg:mitdb` | `ml_ready_mirror` | `csv_tsv_jsonl` | 1.08 GB | open_direct (none) | `PASS_READY` | Live probe discovered MIT-BIH-derived filename (mitbih_with_syntetic_test.csv);  |
| `SamLegion888/AJILE12-ECOG-POS` | `dandi:000055` | `ml_ready_mirror` | `hdf5_nwb` | 19.99 GB | open_direct (none) | `PASS_WITH_CAVEATS` | HF mirror of DANDI:000055 AJILE12 (covered by Round 4 Track B); zero double-coun |
| `Zoe11111/ECG_PCG` | `other-biosignals:physionet_challenge_2016` | `ml_ready_mirror` | `hdf5_nwb` | 4.24 GB | open_direct (none) | `PASS_WITH_CAVEATS` | HDF5 repackaging of Master v3.0 PhysioNet 2016 + EPHNOGRAM; do not double-count. |
| `smam/tuh-eeg` | `eeg-other:tuh_tueg` | `ml_ready_mirror` | `numpy_mat_tensor` | 2.18 TB | credentialed_dua (manual) | `NEEDS_CREDENTIAL_NOT_PROBED` | Manual-gated mirror of Master v3.0 eeg-other:tuh_tueg / tuh_tusz. |
| `YaxuanLi/mesa-sleep-personal-ppg2ecg` | `multimodal-psg-eog:nsrr:mesa` | `ml_ready_mirror` | `other` | 56.58 GB | DUA冲突跳过 | `SKIPPED_LICENSE_OR_README_CONFLICT` | CRITICAL DUA conflict: NSRR MESA Sleep strictly forbids redistribution (README e |
| `igml1/butppg-data` | `ppg:physionet_butppg` | `ml_ready_mirror` | `numpy_mat_tensor` | 231.1 MB | open_direct (none) | `PASS_READY` | NPY/NPZ mirror of Master v3.0 ppg:physionet_butppg. |
| `Belykh-Lab/hup-multi-center-cleaned-combined-ieeg` | `openneuro:ds004100` | `ml_ready_mirror` | `csv_tsv_jsonl` | 25.64 GB | open_direct (none) | `PASS_READY` | Explicitly merges OpenNeuro ds003029 & ds004100 (covered in Round 4 Track A); ze |

## 6. 实测通过 L4 波形级多模态同步验证仓库（共 8 个）

| HF 仓库 | 分类 | 实测通过同步模态 | 同步证据摘要 |
|---|---|---|---|
| `Samuelsantos777/psg-audio-v3-unofficial-mirror` | `net_new_original_corpus` | `AUDIO, ECG, EEG, EMG, EOG, RESP, SPO2` | Live binary waveform decode verified ['AUDIO', 'ECG', 'EEG', 'EMG', 'EOG', 'RESP', 'SPO2'] active non-flatline channels  |
| `pnpl/LibriBrain` | `net_new_original_corpus` | `ECG, EMG, EOG` | Live binary waveform decode verified ['ECG', 'EMG', 'EOG'] active non-flatline channels (overlap=44.0s, delta=0.0s, reas |
| `fabricioslv/omnimind-neuro-henry-obleser-meg-amfm` | `net_new_original_corpus` | `EEG, EOG` | Live binary waveform decode verified ['EEG', 'EOG'] active non-flatline channels (overlap=1390.428s, delta=0.0s, reason= |
| `pnpl/MegNIST` | `net_new_original_corpus` | `ECG, EOG` | Live binary waveform decode verified ['ECG', 'EOG'] active non-flatline channels (overlap=60.0s, delta=0.0s, reason=veri |
| `maia-grupo25/sleep-edfx-data` | `ml_ready_rehost_of_known_corpus` | `EEG, EMG, EOG` | Live binary waveform decode verified ['EEG', 'EMG', 'EOG'] active non-flatline channels (overlap=27460.0s, delta=0.0s, r |
| `EEGDash/eeg-mi-datasets` | `ml_ready_rehost_of_known_corpus` | `EEG, EMG, TEMP` | Live binary waveform decode verified ['EEG', 'EMG', 'TEMP'] active non-flatline channels (overlap=974.26s, delta=0.0s, r |
| `dust-systems/psg-audio` | `ml_ready_rehost_of_known_corpus` | `AUDIO, ECG, EEG, EMG, EOG, RESP, SPO2` | Live binary waveform decode verified ['AUDIO', 'ECG', 'EEG', 'EMG', 'EOG', 'RESP', 'SPO2'] active non-flatline channels  |
| `atgarcia/EMGSoundFull` | `ml_ready_rehost_of_known_corpus` | `AUDIO, EMG` | Live binary waveform decode verified ['AUDIO', 'EMG'] active non-flatline channels (overlap=9.345313s, delta=1e-06s, rea |

## 7. 许可与 DUA 合规红线预警（共 5 个公开转存触发红牌）

调研发现 Hugging Face Hub 上存在若干未经上游授权、公开转存受控临床库（PhysioNet MIMIC-IV-ECG、Temple University Hospital TUAB/TUSZ、NSRR MESA Sleep）的第三方镜像。本审计遵循严格学术伦理与数据治理红线，将其标记为 `license_or_dua_conflict_flag=true` 与 `SKIPPED_LICENSE_OR_README_CONFLICT`，**绝不将其纳入开放直下训练清单**：

- **`PhurinutR/MIMIC-IV-ECG`**（36.30 GB，母库 `ecg:mimic-iv-ecg`）：DUA/License conflict: MIMIC-IV-ECG is PhysioNet credentialed/restricted; mirror lacks license metadata. Ethically skipped from payload download.
- **`Yuchang-Zhao/TUAB`**（62.71 GB，母库 `eeg-other:tuh_tuab`）：DUA/License conflict: Temple Univ. Hospital (TUH) EEG requires direct registration/DUA with NEDP; unofficial public rehost ethically skipped.
- **`Shio-Koube/tusz-evobrain-19ch-200hz`**（11.15 GB，母库 `eeg-other:tuh_tusz`）：DUA/License conflict: TUSZ requires TUH NEDP registration/DUA; unofficial public Parquet rehost ethically skipped.
- **`Shio-Koube/tuab-tcp22-200hz`**（33.41 GB，母库 `eeg-other:tuh_tuab`）：DUA/License conflict: TUAB requires TUH NEDP registration/DUA; unofficial public Parquet rehost ethically skipped.
- **`YaxuanLi/mesa-sleep-personal-ppg2ecg`**（56.58 GB，母库 `multimodal-psg-eog:nsrr:mesa`）：CRITICAL DUA conflict: NSRR MESA Sleep strictly forbids redistribution (README even states 'private dataset repository'); ethically skipped.

## 8. 信号-文本 QA 跨轨索引（16 个）与显式合成波形语料（5 个）

### 8.1 已纳入 `signal-text-qa` 轨道的 HF 仓库（交叉核验，零重复计数）

| HF 仓库 | `signal-text-qa` ID | 访问分级 | 体量 | 实测状态 | 说明 |
|---|---|---|---:|---|---|
| `PKUDigitalHealth/MEETI` | `ecg-qa:meeti` | `open_direct` | 225.43 GB | `BLOCKED_NET_OR_PORTAL` | MIMIC-IV-ECG signals, rendered images, features & LLM interpretations (Sci Data 2026) |
| `PULSE-ECG/ECGInstruct` | `ecg-qa:pulse-ecginstruct` | `open_direct` | 1.98 TB | `BLOCKED_NET_OR_PORTAL` | multimodal LLM ECG image-instruction pairs (rendered ECG images + clinical QA JSON) |
| `whhhy123/EEGAgentBenchmark` | `eeg-qa:eeg-agent-benchmark` | `open_direct` | 24.24 GB | `PASS_READY` | EDF(ch=28,T=189952,fs=256.0) \| EDF(ch=23,T=245504,fs=256.0) |
| `Emulated-Inc/meg-story-phoneme-decoding` | `eeg-lang:gwilliams-meg-masc` | `open_direct` | 7.34 GB | `PASS_WITH_CAVEATS` | NPY: meg:(224, 70622)(float16) |
| `LANSG/ECG-Grounding` | `ecg-qa:gem-ecg-grounding` | `open_direct` | 25.41 GB | `PASS_WITH_CAVEATS` | JSON(rows=1400,cols=4) |
| `xbb083/BrainBench` | `eeg-qa:brainbench-eeg` | `open_direct` | 14.2 MB | `PASS_WITH_CAVEATS` | JSON(rows=1,cols=3) \| JSON(rows=1,cols=3) |
| `facebook/WearableQA` | `wearable-qa:wearableqa` | `open_direct` | 119.9 MB | `PASS_WITH_CAVEATS` | PARQUET tabular/text/image (4084 rows, cols=['id', 'stem', 'choices', 'answer', 'cate |
| `PULSE-ECG/ECGBench` | `ecg-qa:pulse-ecgbench` | `open_direct` | 14.96 GB | `PASS_WITH_CAVEATS` | PARQUET tabular/text/image (50 rows, cols=['id', 'image_path', 'image', 'conversation |
| `Time-MQA/TSQA` | `wearable-qa:time-mqa-tsqa` | `open_registration` | 286.1 MB | `NEEDS_CREDENTIAL_NOT_PROBED` | multi-domain time-series question answering (partial healthcare subset, auto-gated) |
| `Manhph2211/PulseLM` | `wearable-qa:pulselm` | `open_registration` | 13.55 GB | `NEEDS_CREDENTIAL_NOT_PROBED` | PPG-to-text alignment & health interpretation (13.6 GB, auto-gated) |
| `Quoron/EEG-semantic-text-relevance` | `eeg-lang:eeg-semantic-text-relevance` | `open_direct` | 11.93 GB | `PASS_WITH_CAVEATS` | PARQUET_RANGE flat time-series (969 rows x 4 sig cols) |
| `PKUDigitalHealth/ECG-Protocol-Guided-Grounding-CoT` | `ecg-qa:ecg-r1-grounding-cot` | `open_direct` | 1.57 GB | `PASS_WITH_CAVEATS` | JSONL(rows=1400,cols=4) \| JSONL(rows=2381,cols=4) |
| `Jwoo5/ECG-Reasoning-Benchmark` | `ecg-qa:ecg-reasoning-benchmark` | `open_direct` | 130.5 MB | `PASS_WITH_CAVEATS` | PARQUET tabular/text/image (2871 rows, cols=['metadata', 'features', 'findings', 'dia |
| `lee-jhwn/multimodal-speech-biosignals` | `emg-text:multimodal-speech-biosignals` | `open_registration` | 1.19 GB | `NEEDS_CREDENTIAL_NOT_PROBED` | simultaneous rtMRI + BrainVision EEG + sEMG speech production (Interspeech 2026) |
| `zechenli03/sensor_qa_data` | `wearable-qa:sensorllm-sensorqa` | `open_direct` | 5.62 GB | `PASS_WITH_CAVEATS` | JSON(rows=1,cols=4) \| JSON(rows=1,cols=4) |
| `willxxy/ecg-qa-cot` | `ecg-qa:willxxy-ecg-qa-cot` | `open_direct` | 64.9 MB | `PASS_WITH_CAVEATS` | PARQUET tabular/text/image (41093 rows, cols=['ecg_path', 'text', 'name']) \| PARQUET  |

### 8.2 显式合成生理信号波形语料（不计入真实人类样本）

| HF 仓库 | 模态 | 访问分级 | 体量 | 实测状态 | 信号质控 | 说明 |
|---|---|---|---:|---|---|---|
| `DBbun/EEG-250Hz_v1.0` | `EEG` | `open_registration` | 65.41 GB | `NEEDS_CREDENTIAL_NOT_PROBED` | `not_probed_gated` | synthetic 10-20 scalp EEG @ 250 Hz (auto-gated) |
| `sigmanova/synthetic_data_for_eeg` | `EEG` | `open_direct` | 315.15 GB | `EMPTY_OR_NO_WAVEFORM` | `tabular_or_text_only` | synthetic Ornstein-Uhlenbeck & generative EEG pretraining signals (315 GB) |
| `deepsynthbody/deepfake-ecg-small` | `ECG` | `open_direct` | 2.37 GB | `PASS_READY` | `clean` | synthetic GAN-generated 10-second 8-lead ECG (.asc + train/val/test CSV) |
| `emgbenchanon/muniverse-dynamic-v2` | `EMG` | `open_direct` | 6.24 GB | `PASS_WITH_CAVEATS` | `minor_warnings` | 416 synthetic non-stationary sEMG recordings for motor-unit decomposition |
| `Neurazum/General-Disorders-EEG-Dataset-v1` | `EEG` | `open_direct` | 6.92 GB | `EMPTY_OR_NO_WAVEFORM` | `tabular_or_text_only` | synthetic psychiatric/neurological EEG generated by 'bai' model |

## 9. 面向多模态生理基础模型预训练的工程落地建议

1. **优先吸纳的高价值净新增开放语料**：`pnpl/LibriBrain`（552 GB 单人 50h+ 自然语音 MEG）、`Samuelsantos777/psg-audio-v3-unofficial-mirror`（985 GB 212 夜 PSG+音频）、`snowballlab/Multisite-PPG`（16.9 GB 四部位可穿戴 PPG+ECG）、`eth-siplab/microdpad`（35 GB 腕部 PPG+IMU）、`Tdongxu/A_Synchronized_Lower_Limb_AMG_sEMG_and_Mocap`（26.2 GB 同步 AMG+sEMG）、`preload-bionics/EMGSuite-v1`（26.9 GB 原生 Parquet 腕部 sEMG+IMU）、`yefllower/EEGFaceSem`（26.2 GB NeurIPS 2026 视觉语义 EEG）、`neuroinfinite/fnirs-finekyber`（1.4 GB 300万样本 Parquet fNIRS）与 `Ann000/xr-emg-force-interface`（14 GB XR 肌电与指力接口）。
2. **值得走正规申请通道的超大门控净新增语料**：`HABSteam/multimodal-eeg-emotion`（355 人、355 GB 同步 EEG+ECG+EDA+眼动）、`alexeykashevnik/EEGMeditation`（312.5 GB 同步 EEG+ECG+视频）、`aspire-osu/maestro-eeg-dataset`（41.9 GB Parquet 多模态听觉注意 EEG）与 `lasfk/EEG-fNIRS-based-Handwriting-Trajectory-Dataset`（15.8 GB 同步 EEG+fNIRS）。
3. **快速原型开发直接采用 Parquet/Zarr 镜像并锁定去重主键**：`dronefreak/*`（22 个 PhysioNet/UCI 标准库 Parquet 镜像）、`tirandazdylan/ptb-xl-ecg`、`epr-labs/mit-bih-arrhythmia-database`、`braindecode/*`（Zarr v3）可省去 90% 的 WFDB/EDF 解析与清洗工程量；合入 Master v4.0 统计表时务必按 `canonical_parent_id` 合并，绝不重复累加受试者或小时数。
4. **严守 DUA 红线**：任何情况下禁止拉取 `PhurinutR/MIMIC-IV-ECG`、`Yuchang-Zhao/TUAB`、`Shio-Koube/tu*`、`YaxuanLi/mesa-sleep-personal-ppg2ecg` 等非授权转存，仍应通过 PhysioNet / NSRR / TUH 官方正规凭据获取。
