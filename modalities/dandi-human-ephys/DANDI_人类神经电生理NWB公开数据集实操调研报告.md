# DANDI Archive 人类神经电生理与多模态生物信号 NWB 公开数据集全量实操调研报告

- **调研与实操验证时间（UTC）**：`2026-12-24T04:54:39Z`
- **数据来源与范围**：NIH BRAIN Initiative 官方档案库 **DANDI Archive**（`https://api.dandiarchive.org/`）全库 **`987`** 个公开 Dandiset（100% 穷举分页 + 逐一拉取 `/versions/<ver>/info/` 元数据）
- **实操审计纪律**：全量实测二进制 NWB/MEF3 解码（基于 `h5py` + `biosignal_decoders.compute_signal_qc` + `verify_l4_waveform_sync`），单库临时隔离下载即删（`tmp_cleanup_ok = 100%`），严守零非人动物混入、零体外脑片/类器官混入、零虚假 L4 正则误报、零跨仓重复计数。
- **配套数据表与可复现脚本**：[dandi_human_datasets.jsonl](dandi_human_datasets.jsonl) · [dandi_human_datasets.tsv](dandi_human_datasets.tsv) · [dandi_human_datasets.parquet](dandi_human_datasets.parquet) · [dandi_human_summary.json](dandi_human_summary.json) · [audit_dandi_human.py](audit_dandi_human.py)

---

## 1. 核心结论与执行摘要

本次 Round 4 Track B 对 DANDI Archive 全库 **`987`** 个公开 Dandiset 进行了无遗漏 API 分页、严格物种与在体/离体甄别、全量资产清单抓取以及真实 S3 二进制 NWB/MEF3 实操解码体检：

1. **严格筛选漏斗（987 → 27）**：从 987 个公开项目中剔除 `287` 个空项目、`622` 个非人动物/电极阻抗测试/计算归档项目、`19` 个人类细胞系/显微成像/MRI 非电生理项目、`25` 个人类离体脑片膜片钳/Patch-seq 项目，以及 `7` 个人类脑类器官/离体脑片 MEA 项目；同时通过人工+程序全扫 93 个缺失 `species` 字段的非空项目，额外抢救回 **3 个重要在体人类数据集**（`000122` 人类 fNIRS、`000571` 人类 `sub-IMG` 颅内 MEF3、`001613` 人类 iEEG+眼动草稿），最终锁定 **`27`** 个在体人类神经电生理与生物信号 Dandiset（其中 **`26`** 个为真实人类主库、**`1`** 个为实测识别出的纯仿真数据 `dandi_001333` PESD）。
2. **100% 实操 S3 二进制验证与零残留**：对全部 `27` 套数据集完成实时验证，共实际下载/流式读取 **`50/50`** 个真实文件（累计 **`6.9030 GiB`** / `7,412,016,746` 字节），成功解码 **`50`** 个二进制文件（失败 `0` 个），可用率 **`26/27`**（`PASS_READY=10`，`PASS_WITH_CAVEATS=16`，`EMPTY_OR_NO_WAVEFORM=1`）；真实在体人类可用语料共 **`25`** 套，人类子集总计 **`1121.13 GiB`**、**`894`** 个真实人类记录文件（含仿真 `001333` 共 `946` 个）。所有临时目录 `tmp_cleanup_ok = 27/27`（100% 清零，H 盘最低剩余 `319.44 GiB`）。
3. **零非人混入与四大红队级实操排雷**：
   - **标题伪装大鼠库排雷（`000465` / `000554`）**：标题虽写 `Human brain mapping with multithousand-channel PtNRGrids`，但元数据与全部 36 个资产均为大鼠体感桶状皮层（`sub-YBT-Rat1/2-ECoG1024`, `Rattus norvegicus`），已严格排除。
   - **犬-人混合库精准剥离（`000571`）**：Mayo Clinic CorTec BrainInterchange BIDS 库共有 177,015 个文件（233.70 GiB），但实测读取 `participants.tsv` 揭露其中 6 例（`sub-c00..sub-c05`，172,698 文件）为**犬类（`Canis lupus familiaris`）**，仅 **`sub-IMG`**（4,313 文件，1.04 GiB，15 个 BCI 连续运行）为 `Homo sapiens`；本表仅计入并实测人类 `sub-IMG`。
   - **人-鼠混合库精准剥离（`001347`）**：Kauvar 等 Science 2025 氯胺酮全脑电生理库含 207 个 NWB，其中 152 个为小鼠（`sub-m*`），仅 55 个为人类（`sub-SD*` 颅内 iEEG / `sub-h*` 行为 / `sub-H`）；本表剔除全部 152 个小鼠文件，实测下载 `sub-SD*` 确认内部 `/general/subject/species == Homo sapiens`。
   - **仿真库与空壳草稿识破（`001333` / `001613`）**：`001333`（PESD）标注为人类帕金森 STN LFP，但实测全部 5 组被试均为 `sub-*-simulated-*` 仿真信号，已降标为 `synthetic_or_non_waveform`；`001613`（46 患者 iEEG+眼动）草稿当前仅上传了 9 个电影刺激视频（`.mp4/.avi/.mov`）、0 个 NWB 波形，诚实标注为 `EMPTY_OR_NO_WAVEFORM`。
4. **严格 L4 波形级多模态同步验证**：依据 `biosignal_decoders.verify_l4_waveform_sync` + NWB 绝对时间重叠门控（彻底杜绝 sEEG 电极名 `LAT1/RAT1/TEMP1/ART1/I1` 误判为 EMG/TEMP/ABP/ECG），共实测认证 **`1`** 套真 L4 同步数据集（`dandi_000623`）；另有 `dandi_000574` 在同一 NWB 容器内实现**头皮 EEG + 颅内 iEEG + 单神经元脉冲（Multi-scale Neural）**三尺度同步。
5. **Master v3.0 跨库去重零重复计数**：全部 `27` 套数据集在 Master v3.0（937 行）中均为 **0 重复净新增**（`already_in_master_v3 = 0`）；同时显式标注了 6 组跨库变体/互补/同实验室关联（尤其是 `dandi_000576 ↔ OpenNeuro ds003374` 同源变体，供 Master v4.0 汇总时与 Track A 协同去重；`dandi_000623 ↔ OpenNeuro ds004798` 为颅内电生理与 fMRI 互补而非重复）。

---

## 2. DANDI Archive 全库 987 项目严格筛选漏斗（100% 守恒）

| 筛选桶（互斥完备） | Dandiset 数量 | 占 987 比例 | 处置 | 典型示例与说明 |
|---|---:|---:|---|---|
| 空项目（`asset_count == 0`） | 287 | 29.08% | 排除 | 含 34 个人类/电生理占位空壳（如 `000359`, `000401`, `000468`, `001286`, `001467`, `001638` 等） |
| 非人动物 / 电极阻抗 / 计算归档 | 622 | 63.02% | 排除 | 小鼠/大鼠/猕猴/斑马鱼/果蝇等；含标题写 Human 实为大鼠的 `000465`、`000554` 及 DANDI Compute 归档 `001697`、`001873` |
| 人类非电生理（HEK 细胞 / 显微 / MRI / 组织学） | 19 | 1.93% | 排除 | 含 HEK293 荧光成像（`000537`, `000538`, `000559`, `000938`, `000988`, `001048`）及脑干/皮层光片/MRI/sOCT（`000026`, `000108`, `001278`, `001769`, `001882` 等） |
| 人类离体脑片膜片钳 / Patch-seq（Ex-vivo） | 25 | 2.53% | 排除 | Allen Institute (AIBS/BICAN)、UHN、Gabor Tamas、Kriegstein 等离体脑片全细胞膜片钳（`CurrentClampSeries`/`VoltageClampSeries`），共 25 套 |
| 人类脑类器官 / 离体脑片 / 干细胞 MEA（In-vitro） | 7 | 0.71% | 排除 | `001132`（离体海马脑片 HD-MEA）、`001336`、`001603`、`001850`、`001872`（脑类器官 MEA）、`001939`、`001940`（干细胞神经元 MEA），共 7 套 |
| **纳入：在体人类神经电生理与生物信号** | 27 | 2.74% | **全量实测** | 24 套带 `Homo sapiens` 标签 + 3 套从缺失物种池抢救（`000122`, `000571` sub-IMG, `001613`） |
| **总计（守恒校验）** | **987** | **100.00%** | — | `sum == 987`（API `published_nonempty=491`, `draft_nonempty=700`） |

> **被排除的 25 套人类离体 Patch-seq/膜片钳 ID**：`000012, 000023, 000043, 000109, 000142, 000209, 000228, 000288, 000293, 000297, 000337, 000341, 000570, 000630, 000636, 000769, 000933, 001281, 001359, 001464, 001475, 001625, 001855, 002018, 002184`
>
> **被排除的 7 套人类脑类器官/离体脑片 MEA ID**：`001132, 001336, 001603, 001850, 001872, 001939, 001940`

---

## 3. 全部 27 套在体人类神经电生理与生物信号数据集总表

| Dandiset | 版本 | 主模态 | 实测包含模态 | 被试数 | 人类文件数 | 人类容量 (GiB) | NWB/格式 | 实测状态 | 实测 QC | L4 同步 | 实测采样率 (Hz) | 电极/单元数样本 | 许可 | 简述 |
|---|---|---|---|---:|---:|---:|---|---|---|---|---|---|---|
| [`000004`](https://dandiarchive.org/dandiset/000004/0.220126.1852) | `0.220126.1852` | iEEG | iEEG, Single_Unit | 59 | 87 | 5.77 | 2.1.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | 10ch/16u | CC-BY-4.0 | A NWB-based dataset and processing pipeline of human… |
| [`000019`](https://dandiarchive.org/dandiset/000019/0.220126.2148) | `0.220126.2148` | iEEG | iEEG | 4 | 31 | 51.77 | 2.0.2 | `PASS_READY` | `clean` | L0 | 3051.76 | 256ch | CC-BY-4.0 | Human ECoG speaking consonant-vowel syllables |
| [`000055`](https://dandiarchive.org/dandiset/000055/0.261123.1703) | `0.261123.1703` | iEEG | iEEG, Kinematics_Pose | 12 | 55 | 787.78 | 2.2.5 | `PASS_WITH_CAVEATS` | `clean` | L3 | 500 | 84ch | CC-BY-4.0 | AJILE12: Long-term naturalistic human intracranial n… |
| [`000122`](https://dandiarchive.org/dandiset/000122/draft) | `draft` | fNIRS | fNIRS | 5 | 5 | 0.05 | 2.3.0 | `PASS_READY` | `clean` | L0 | 7.812 | 56ch | CC-BY-4.0 | Human fNIRS recordings of motor cortex during finger… |
| [`000147`](https://dandiarchive.org/dandiset/000147/0.221122.2256) | `0.221122.2256` | iEEG | iEEG, Single_Unit | 1 | 10 | 0.07 | 2.3.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | 96ch/99u | CC-BY-4.0 | PPC_Finger: human posterior parietal cortex recordin… |
| [`000207`](https://dandiarchive.org/dandiset/000207/0.230530.1822) | `0.230530.1822` | iEEG | iEEG, Single_Unit | 19 | 19 | 0.05 | 2.5.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | 16ch/34u | CC-BY-4.0 | Data for: Neurons detect cognitive boundaries to str… |
| [`000252`](https://dandiarchive.org/dandiset/000252/0.230408.2207) | `0.230408.2207` | iEEG | iEEG, Single_Unit | 2 | 12 | 0.04 | 2.6.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | 192ch/280u | CC-BY-4.0 | Finger_RL: human intracortical recordings during att… |
| [`000397`](https://dandiarchive.org/dandiset/000397/draft) | `draft` | iEEG | iEEG, Single_Unit | 3 | 3 | 22.42 | 2.5.0 | `PASS_WITH_CAVEATS` | `clean` | L0 | 2500; 30000 | 768ch | CC0-1.0 | Large-scale neural recordings with single neuron res… |
| [`000469`](https://dandiarchive.org/dandiset/000469/0.240123.1806) | `0.240123.1806` | iEEG | iEEG, Single_Unit | 21 | 41 | 9.12 | 2.6.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | 14ch/22u | CC-BY-4.0 | Dataset of human-single neuron activity during a Ste… |
| [`000571`](https://dandiarchive.org/dandiset/000571/0.261011.0232) | `0.261011.0232` | iEEG | iEEG | 1 | 15 | 1.04 | MEF3_BIDS | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | 1000 | 33ch | CC0-1.0 | Intracranial recordings using BCI2000 and the CorTec… |
| [`000574`](https://dandiarchive.org/dandiset/000574/0.250815.1108) | `0.250815.1108` | iEEG | iEEG, EEG, Single_Unit | 9 | 37 | 99.95 | 2.8.0 | `PASS_READY` | `clean` | L3 | 200; 2000; 32000 | 52ch/6u | CC-BY-4.0 | Dataset of human medial temporal lobe neurons, scalp… |
| [`000575`](https://dandiarchive.org/dandiset/000575/0.231010.1811) | `0.231010.1811` | iEEG | iEEG, Single_Unit | 13 | 18 | 47.31 | 2.6.0 | `PASS_READY` | `clean` | L0 | 32000 | 40ch/29u | CC-BY-4.0 | Dataset of human medial temporal lobe neurons during… |
| [`000576`](https://dandiarchive.org/dandiset/000576/0.231010.1811) | `0.231010.1811` | iEEG | iEEG | 9 | 18 | 2.04 | 2.6.0 | `PASS_READY` | `clean` | L0 | 2000 | 2ch | CC-BY-4.0 | Dataset of neurons and intracranial EEG from human a… |
| [`000623`](https://dandiarchive.org/dandiset/000623/0.240227.2023) | `0.240227.2023` | iEEG | iEEG, Single_Unit, EYE_TRACK | 16 | 29 | 25.84 | 2.6.0 | `PASS_WITH_CAVEATS` | `minor_warnings` | **L4** (EEG+EYE_TRACK) | 500; 1000 | 96ch/44u | CC-BY-4.0 | Data for: Multimodal single-neuron, intracranial EEG… |
| [`000673`](https://dandiarchive.org/dandiset/000673/0.250122.0110) | `0.250122.0110` | iEEG | iEEG, Single_Unit | 36 | 44 | 21.83 | 2.6.0 | `PASS_READY` | `clean` | L0 | 400 | 16ch/12u | CC-BY-4.0 | Data for: Control of working memory by phase–amplitu… |
| [`000940`](https://dandiarchive.org/dandiset/000940/draft) | `draft` | iEEG | iEEG, Single_Unit | 8 | 16 | 1.91 | 2.5.0 | `PASS_READY` | `clean` | L0 | 200 | 24ch/31u | CC-BY-4.0 | Data for: Hippocampal Theta Phase Precession Support… |
| [`000950`](https://dandiarchive.org/dandiset/000950/0.241029.1403) | `0.241029.1403` | iEEG | iEEG, Single_Unit | 3 | 47 | 1.14 | 2.6.0 | `PASS_WITH_CAVEATS` | `clean` | L0 | 50 | 192ch | CC-BY-4.0 | FALCON Benchmark H2: Human Handwriting iBCI |
| [`000954`](https://dandiarchive.org/dandiset/000954/draft) | `draft` | iEEG | iEEG, Single_Unit, Kinematics_Pose | 3 | 40 | 0.10 | 2.6.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L3 | — | 7ch/176u | CC-BY-4.0 | FALCON Benchmark H1: Human 7DoF Reach and Grasp Moto… |
| [`001187`](https://dandiarchive.org/dandiset/001187/0.240904.2347) | `0.240904.2347` | iEEG | iEEG, Single_Unit | 39 | 46 | 19.25 | 2.6.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | 7ch/11u | CC-BY-4.0 | Data for: Daume et al. (2024) "Persistent activity d… |
| [`001193`](https://dandiarchive.org/dandiset/001193/0.240921.1006) | `0.240921.1006` | iEEG | iEEG | 10 | 40 | 1.27 | 2.7.0 | `PASS_READY` | `clean` | L0 | 400 | 256ch | CC-BY-4.0 | Data for: Distinct spatiotemporal patterns of syntac… |
| [`001285`](https://dandiarchive.org/dandiset/001285/0.250110.2125) | `0.250110.2125` | EEG | EEG | 1 | 1 | 1.11 | 2.7.0 | `PASS_WITH_CAVEATS` | `clean` | L0 | 250 | 64ch | CC-BY-4.0 | EEG Anesthesia Dataset |
| [`001333`](https://dandiarchive.org/dandiset/001333/0.250327.2220) | `0.250327.2220` | iEEG | iEEG | 5 | 52 | 0.03 | 2.8.0 | `PASS_WITH_CAVEATS` | `clean` | L0 | 2000 | 12ch | CC-BY-4.0 | Parkinson's Electrophysiological Signal Dataset (PES… |
| [`001347`](https://dandiarchive.org/dandiset/001347/0.250528.0702) | `0.250528.0702` | iEEG | iEEG | 18 | 48 | 14.06 | 2.6.0 | `PASS_READY` | `clean` | L0 | 200 | 112ch | CC-BY-4.0 | Brain-wide human electrophysiology during aversive s… |
| [`001535`](https://dandiarchive.org/dandiset/001535/0.260608.0617) | `0.260608.0617` | iEEG | iEEG | 1 | 1 | 4.45 | 2.9.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | — | CC-BY-4.0 | Sampling representational plasticity of simple imagi… |
| [`001613`](https://dandiarchive.org/dandiset/001613/draft) | `draft` | iEEG | iEEG, EYE_TRACK | 0 | 0 | 5.47 | none | `EMPTY_OR_NO_WAVEFORM` | `not_applicable` | L1 | — | — | CC-BY-4.0 | Large-scale human intracranial electrophysiology and… |
| [`001616`](https://dandiarchive.org/dandiset/001616/0.260702.0824) | `0.260702.0824` | iEEG | iEEG, Single_Unit | 29 | 29 | 2.22 | 2.7.0 | `PASS_WITH_CAVEATS` | `not_applicable` | L0 | — | 39ch/83u | CC-BY-4.0 | SUMMER: Dataset of human single-neuron activity duri… |
| [`002055`](https://dandiarchive.org/dandiset/002055/draft) | `draft` | Multimodal_Autonomic | ABP_BP, TCD_CBFV | 15 | 202 | 0.57 | 2.11.0 | `PASS_READY` | `clean` | L3 | 240; 300 | 1ch | CC-BY-4.0 | Ultralow frequency vaso-oscillations in human cerebr… |

---

## 4. 实操二进制 NWB 解码深度发现与信号物理 QC 汇总

### 4.1 实测状态与下载方式统计

| 指标 | 实测数值 |
|---|---:|
| 纳入审计的人类数据集总数 | 27 |
| 真实人类可用数据集（排除仿真 `001333` 与空壳 `001613`） | 25 |
| `PASS_READY`（全文件下载 + 波形 QC 全净） | 10 |
| `PASS_WITH_CAVEATS`（含单元脉冲无连续波形 / >1.5 GiB Range 流式 / MEF3 / 轻微伪迹 / 仿真） | 16 |
| `EMPTY_OR_NO_WAVEFORM`（`001613` 仅含刺激视频，0 个 NWB） | 1 |
| `FAIL_CORRUPT_OR_UNREADABLE` | 0 |
| 实际下载/流式读取文件数 | 50 / 50 |
| 实际传输字节总量 | 6.9030 GiB (`7,412,016,746` B) |
| 二进制解码成功数 / 失败数 | 50 / 0 |
| 严格单容器 L4 多模态同步认证数 | 1 |
| 临时目录清零校验（`tmp_cleanup_ok`） | 27 / 27 (100%) |
| 审计全程 H 盘最低剩余空间 | 319.44 GiB |

### 4.2 严格 L4 波形级多模态同步认证清单

| Dataset ID | Dandiset | 验证通过的活跃生理模态 | 时长差 Δt (s) | 真实重叠时长 (s) | 说明 |
|---|---|---|---:|---:|---|
| `dandi_000623` | `000623` | `EEG, EYE_TRACK` | 0.000166 | 722.302 | Data for: Multimodal single-neuron, intracranial EEG, and fMRI brain respon |

### 4.3 超大单体文件（>1.5 GiB）HTTP Range HDF5 流式实操解码

DANDI 上有 3 套标志性人类高密度神经电生理数据集（`000055` AJILE12 最小单体 8.03 GiB、`000397` 人类皮层 Neuropixels 最小单体 6.00 GiB、`001535` BRAVO1 128 导长期 ECoG BCI 单体 4.45 GiB）的每一个 NWB 均超过 1.5 GiB。我们实现了带预算上限的纯 `requests` `HttpRangeFile` + `h5py`（自动绕过 S3 GET-presigned URL 拒绝 `HEAD` 返回 403 的陷阱），仅消耗 13–47 MiB HTTP Range 字节即直接穿透 S3 读出真实的 `nwb_version`、`/general/subject/species == Homo sapiens`、电极表、试次表及真实波形切片，全部实证为真人类神经电生理 NWB。

### 4.4 实操二进制解码新捕获的 4 类真实 NWB 格式缺陷与数据陷阱

1. **`dandi_001285`（Purdon 麻醉 64 导 EEG）转置矩阵违规**：其 `acquisition/example_timeseries` 维度存储为 `(64, 2316950)`（通道优先，违背 NWB 2.x 时间轴在第 0 维规范），且未使用 `ElectricalSeries` 与电极表；若按标准 NWB 读取会被误判为 231 万通道 × 0.256 秒。经转置纠偏后验证真实时长为 **9,267.8 秒（2.57 小时 @ 250 Hz）**，已标 `PASS_WITH_CAVEATS` 提醒训练管线做转置适配。
2. **`dandi_000954`（FALCON H1 运动 BCI）采样周期误填采样率**：`acquisition/OpenLoopKinematics` 的 `starting_time.rate` 被原作者误填为 `0.02`（实际为 20 ms 采样步长 `dt=0.02s`，即 50 Hz），直接除 `rate` 会使时长虚增 2,500 倍至 21 小时；已在解码器加装 `dt-as-rate` 哨兵并阻断虚高时长外推。
3. **`dandi_000575`（USZ 视觉工作记忆）文件形态双峰分布**：同库 18 个 NWB 中，5 个仅 `0.5–1.3 MiB`（仅含 `/units` 单神经元脉冲与试次，无连续波形），另 13 个为 `1.4–8.0 GiB`（含 32 kHz 宽带 `ecephys.lfp` 连续电压波形）；批量训练拉取时须按字节阈值或 HDF5 路径过滤，切勿假定每文件均含 LFP。
4. **`dandi_002055`（体外循环脑血管振荡）双流同步与物种拼写笔误**：全部解码文件内部 `/general/subject/species` 拼写为 `Homo sapien`（漏末尾 `s`），且同容器内同步采集 `ABPTrace`（有创动脉压）与 `TCDtrace`（经颅多普勒脑血流速度）双连续波形（240–300 Hz，完全等长零漂移，硬件级同步）。

### 4.5 值得重点关注的高价值旗舰库（面向 MultiBioSignal 神经基础模型预训练）

1. **`dandi_000055`（AJILE12, 787.78 GiB, 12 患者, CC-BY-4.0）**：DANDI 人类最大规模长期自然行为颅内 ECoG + 2D 肢体姿态同步库，连续记录长达数天，极适合长程自然神经表征预训练。
2. **`dandi_000574`（USZ Zurich, 99.95 GiB, 9 患者, CC-BY-4.0）**：罕见的**头皮 EEG + 颅内 iEEG/LFP + 单神经元微丝脉冲**同容器三尺度同步人类工作记忆数据集，可直接搭建跨尺度（Scalp↔Intracranial↔Spike）对齐基准。
3. **`dandi_000019`（UCSF Chang Lab, 51.77 GiB, 4 患者, 256 导高密度 ECoG, CC-BY-4.0）**：高密度 256 导人类语音构音 ECoG 旗舰库，直接支撑神经语音解码。
4. **`dandi_000623`（Rutishauser/Keles Sci Data 2024, 25.84 GiB, 16 患者, CC-BY-4.0）**：83 分钟自然电影观看期间**单神经元 + iEEG/LFP + 眼动/瞳孔追踪**多模态同步（并与 OpenNeuro `ds004798` 构成 fMRI 互补），为自然刺激跨模态对齐核心资产。
5. **`dandi_000397`（MGH Paulk/Cash Nat Neurosci 2022, 22.42 GiB, 3 患者, 768 通道 Neuropixels）**：首批公开的人类术中硅基 Neuropixels 细胞级超高密度记录。
6. **`dandi_000575` / `000673` / `001187` / `000469` / `000004` / `001616`（Rutishauser & USZ 联盟，合计 160+ 患者记录、~105 GiB）**：涵盖情景记忆、Sternberg 工作记忆、电影认知边界与持久性神经发放的人类内侧颞叶（MTL）大规模单神经元 + LFP NWB 集群。
7. **`dandi_001347`（Science 2025 氯胺酮全脑人类 iEEG, 人类子集 14.06 GiB / 55 NWB）** & **`dandi_001535`（UCSF BRAVO1 Cell 2025 128 导 ECoG 神经假体, 4.45 GiB, 9,737 试次）** & **`dandi_000950` / `000954`（FALCON H2/H1 人类皮层内 BCI 基准）**：代表 2024–2026 年最新顶级期刊人类 BCI 与药物调控电生理数据。
8. **`dandi_002055`（体外循环人脑血管超低频振荡, 0.57 GiB, 202 NWB）** & **`dandi_001285`（Purdon 丙泊酚麻醉 64 导头皮 EEG, 1.11 GiB）** & **`dandi_000122`（运动皮层人类 fNIRS NWB, 0.05 GiB）**：补齐了脑血管动力学、全身麻醉 EEG 与 NWB 格式 fNIRS 模态。

---

## 5. 跨库去重与 Master v3.0 / Round 4 协同核查

| DANDI ID | Master v3.0 已收录？ | 跨库关联 ID | 关系判定与 Master v4.0 合并建议 |
|---|---|---|---|
| `dandi_000122` | 否（净新增） | `github:rob-luke/BIDS-NIRS-Tapping` | Net-new vs Master v3.0; NWB conversion of Rob Luke BIDS-NIRS-Tapping (5 subj motor-cortex finger-tapping fNIRS). |
| `dandi_000397` | 否（净新增） | `dryad:10.5061/dryad.d2547d840` | Net-new vs Master v3.0; NWB mirror/derived release of Paulk/Cash Nat Neurosci 2022 Dryad doi:10.5061/dryad.d2547d840 (3 intraoperative human Neuropixels participants). |
| `dandi_000574` | 否（净新增） | `openneuro-eeg:ds004752`, `gnode:USZ_NCH/Human_MTL_units_scalp_EEG_and_iEEG_verbal_WM` | Net-new NWB release (Boran et al. Sci Data 2020, 9 pts, MTL single units + iEEG + scalp EEG); related Zurich USZ verbal WM lab cohort partially overlaps OpenNeuro ds004752 (15 pts, iEEG+scalp EEG without single units) — do NOT sum unique patient counts blindly. |
| `dandi_000576` | 否（净新增） | `openneuro:ds003374`, `gnode:USZ_NCH/Human_Amygdala_MUA_sEEG_FearVideo` | Net-new vs Master v3.0 (ds003374 not in Master v3.0); official NWB variant of OpenNeuro ds003374 (v1.1.1) — reconcile with Round 4 Track A openneuro-non-eeg during Master v4.0 synthesis to avoid double-counting. |
| `dandi_000623` | 否（净新增） | `openneuro:ds004798` | Net-new NWB intracranial single-neuron + iEEG + LFP + EyeTracking/PupilTracking; complementary (NOT duplicate) to OpenNeuro ds004798 which hosts the paired fMRI modality. |
| `dandi_001285` | 否（净新增） | `multimodal-psg-eog:physionet:propofol-anesthesia-dynamics`, `eeg-other:physionet_eeg_gaba_anesthesia` | Net-new 1-subject NWB 64-ch propofol scalp EEG (Purdon et al. PNAS 2013 protocol); related MGH Purdon study family as PhysioNet propofol-anesthesia-dynamics (9 subj autonomic/behavioral) and eeg-gaba-anesthesia (4 subj) — check subject overlap before pooling. |
| `dandi_001333` | 否（净新增） | — | SIMULATED/SYNTHETIC STN LFP & beta ARV (sub-*-simulated-*); do NOT pool with real human patient recordings. |

---

## 6. 复现与自检方法

```powershell
python audit_dandi_human.py --self-test
```

`--self-test` 内置 **11 项阴性对照 + 2 项阳性对照（共 13 项对照测试）**（覆盖标题伪装大鼠库拦截、非人灵长类拦截、离体脑片膜片钳拦截、脑类器官 MEA 拦截、HEK 细胞系拦截、空壳项目拦截、sEEG `LAT1/RAT2/TEMP1/ART1/I1` 虚假 L4 拦截、微丝电极 `mic1/micro3` 防误判 `AUDIO` 拦截、错位时间窗拦截、平线第二模态拦截、损坏文件拦截，以及标准等长与 NWB Path-B 相对起止时间跨流 `EEG + EYE_TRACK` 真实 L4 正向验证）以及全部交付物的 **UTF-8 零 BOM + JSONL == TSV == Parquet == Summary JSON == Markdown 全量一致性核验**。
