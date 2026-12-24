# MultiBioSignal 公开生理信号数据集全量调研总报告（v4.0）

> **状态：Master Catalog v4.0 — 全 10 模态/公库轨道（原 7 轨 937 行 + Round 4 OpenNeuro 非 EEG 179 行 + DANDI 人类 NWB 27 行 + Hugging Face 波形仓 167 行 = `1,310` 行 × `73` 列）+ Round 2 四条伴随审计轨道 + Round 3/4 累计实下 `364.47 GiB`（`391.35 GB`）二进制波形实操体检 + Track D 102 套深度抢救（v3 开放主库实测可用率 `93.27% → 97.66%`）+ Cross-Track A↔B↔C 交叉去重与非人隔离 + Track E 旗舰全文件体检（已完成 13 个旗舰库 100% 全文件实证）。**
> **生成时间**：`2026-12-24T14:04:03+00:00`（UTC）| **无损一致性**：`master_datasets.{jsonl,tsv,csv,parquet}` 严格同列序（73 列）、真实 Arrow `null` 语义、逐格无损相等、UTF-8 无 BOM、零本地盘符路径。**诚实边界**：需注册/DUA/审批主库诚实标为 `NEEDS_CREDENTIAL_NOT_PROBED`；所有非人动物（8 套主库 + 1 套犬类跨库重复）、体模/合成库与 `closed_not_public` 闭源模型（如 `SensorLM` `59.7M h`）均严格隔离于人类公开训练规模与算力池之外。

## 0. 开篇硬结论（v4.0 全景跃升与实操真值）

1. **十轨统一去重与严格物种隔离**：全量 **`1,310` 行**沉淀出 **`1,048` 套独立 `canonical_primary`**（另 113 跨轨/跨库重复、91 HF ML-Ready 镜像、41 子集/衍生、13 合成/体模、4 已下架，**0 未解 URL/DOI 碰撞**）；再经严格物种隔离剔除 **8 套非人动物库**（v3 OpenNeuro 5 套大鼠/小鼠/猕猴 + Track A 3 套大鼠/猕猴）后，**纯净人类独立主库 = `1,040` 套**（较 v3.0 `818` 净增 `+222` 套），累计声明容量 **`61,102.87 GB/GiB`**（三大新公库新增 `+13,782.65 GB/GiB`，扣除 v3 动物清理后较 v3.0 净增 **`+13,636.03 GB/GiB`**，首次突破 61 TB！）、已报受试者 **`3,353,435`** 人次、已报记录 **`15,583,673`** 条。
2. **Track D 深度抢救与全库实操可用率**：针对 v3.0 开放主库 728 套中的 102 个盲区（30 损坏 + 10 S3 阻断 + 67 未晋升 L3 + 4 巨型归档），Track D 实下 `53.26 GiB` 挽回 **26/30** 损坏库（揭露 v3 最小文件抽样倒置偏倚）、**5/5** S3 404 库与 **1** 个 `PPG-DaLiA`（全拆 2.865 GB），使 **v3 开放 728 队列实测可用率从 `679/728 (93.27%)` 跃升至 `711/728 (97.66%)`**；叠加 Round 4 三大新公库后，**v4.0 全量人类 `open_direct` 主库实测可用达 `908/938`（`96.80%`：`PASS_READY=537` + `PASS_WITH_CAVEATS=371`）**。
3. **`L4_waveform_verified_sync` 跨模态同步爆发（`212 → 289` 全量 / `287` 人类主库；脑–心 L4 `81 → 123`）**：在严格单容器/硬件时钟非平线波形级防误报闸门下，Track D 新证实 **+27** 套（含 +8 脑–心 L4）、Track A 净增人类主库贡献 **+44** 套（含 +33 脑–心 L4，扣除跨库子集 `ds008101`）、Track B 贡献 **+1** 套（`dandi_000623` iEEG+眼动）、Track C 贡献 **+4** 套（含 `PSG-Audio v3` 7 模态脑–心 L4；另 `pnpl/LibriBrain` 由其子集 `ds008101` 佐证 MEG+ECG）、Track E 旗舰体检新晋 **+1** 套（`multimodal-psg-eog:uci:wesad` 经官站 Sciebo 镜像 15/15 胸带 RespiBAN 6 模态 L4）。同时诚实将 `PPG-DaLiA` 跨设备离线对齐降级为 `L2`。
4. **Cross-Track A↔B↔C 法证去重零双计与红队捕犬**：跨轨交叉核验捕获并清零 **3 组跨新公库重叠**：(a) `openneuro-non-eeg:ds003374` 归口 `dandi-human-ephys:dandi_000576`（同一 9 人杏仁核研究，DANDI NWB 2.04 GiB 含单神经元+iEEG）；(b) **重磅红队发现 `openneuro-non-eeg:ds004624`（`EthicsApprovals=IACUC A00001713`、`sub-c02..c04`）实为 100% 犬类（`Canis lupus familiaris`）数据**，系 `dandi_000571` 被剔除犬类分支的子集，已双标 `cross_track_duplicate` 与 `is_human_biosignal=False`；(c) `openneuro-non-eeg:ds008101`（Sherlock 1 样例 1.35 GiB）归口为 `hf-biosignal-hub:hf:pnpl__libribrain`（Sherlock 1–7 完整 552.17 GB）的 `subset_or_derived`。另确证 `dandi_000623 ↔ ds004798`（fMRI）为互补非重复、`dandi_000574 ↔ ds004752` 为部分患者重叠不同发布并建立双向 `cross_repo_links`。
5. **Track E 核心旗舰库 100% 全文件地毯式体检（已完成 13 个旗舰库 100% 全文件实证）**：已逐文件下载校验 **`13` 个旗舰库**（核心 `12/12` + Bonus `1`），累计拉取 **`95.69 GiB`（`102.75 GB`）**、校验 **`298,872`** 个文件（官方 SHA-256 失配 **`0`**）、100% 扫描解码 **`130,157/130,162`** 条主波形（实测捕获 **`5`** 条损坏/截断文件）、实测精准总时长 **`6,724.33 h`**，全量 `deleted_ok=True`。
6. **时间与可商用双口径（人类独立主库 `1,040` 套）**：含 MIMIC-III 圆整声明 3M h 时为 **3,724,975.24 h**；**剔除 MIMIC-III 3M h 后**为 **724,975.24 h**（`open_direct` **691,444.05 h**；较 v3.0 `725,162.67 h` 净变动 `-187.43 h`，源于隔离大鼠 `ds006269` `-240.00 h` 并新入 `dandi_001285` `+2.57 h` 与 `LibriBrain` `+50.00 h`，因三大新公库绝大多数仅上报字节/文件数而未声明总小时）。严格可商用人类主库为 **936/1040 套**，**剔除 MIMIC-III 3M h 后可商用精确时长为 82,577.42 h（占 724,975.24 h 的 11.39%）**。

## 1. 全量 10 轨去重、物种隔离与 v3.0 → v4.0 总账对照

- **去重与隔离守恒（1,310 行）**：`{'canonical_primary': 1048, 'cross_track_duplicate': 113, 'deprecated_or_removed': 4, 'ml_ready_mirror': 91, 'subset_or_derived': 41, 'synthetic_or_non_waveform': 13}`；`is_human_biosignal=True` 人类独立主库 **`1,040`** 套，非人动物独立主库隔离 **`8`** 套（`openneuro-eeg:ds003380, openneuro-eeg:ds004598, openneuro-eeg:ds006269, openneuro-eeg:ds006366, openneuro-eeg:ds007028, openneuro-non-eeg:ds004127, openneuro-non-eeg:ds006890, openneuro-non-eeg:ds008610`），未解 URL/DOI 碰撞 **`0`**。
- **OpenNeuro EEG 内部克隆簇定量（v1–v3 延续）**：41 套参与跨集共享（1256 共享负载 / 41 对）；≥90% 完整单元克隆簇共 **11 簇**（多计 16 套 / 626 人 / 187.70 h / 146.80 GB）；Track A 另通过 SHA-256 比特级比对剥离 **3 套 iEEG 克隆子集**（`ds005545`, `ds006234` → `ds006910`；`ds006233` → `ds006914`）。

### 1.1 按 10 条调研轨道对照（人类 `canonical_primary` = 1,040；全量 `canonical_primary` = 1,048）

| 轨道 (`source_track`) | 原始行数 | 全量主库 | 人类主库 | 人类多模态 | 含诊断文本 | 人类已报受试者 | 人类已报记录 | 人类已报小时（下界） | 人类已报容量 (GB/GiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `openneuro-eeg` | 488 | 487 | 482 | 153 | 0 | 27,040 | 101,918 | 22,692.63 | 29,921.17 |
| `eeg-other` | 75 | 47 | 47 | 23 | 1 | 137,773 | 387,918 | 1,591.60 | 794.07 |
| `ecg` | 116 | 88 | 88 | 25 | 8 | 3,027,790 | 14,539,520 | 667,171.59 | 1,643.38 |
| `ppg` | 55 | 27 | 27 | 26 | 1 | 111,046 | 220,252 | 3,027,153.62 | 7,333.61 |
| `emg` | 52 | 47 | 47 | 29 | 0 | 3,020 | 228,651 | 1,096.82 | 2,056.81 |
| `multimodal-psg-eog` | 111 | 93 | 93 | 88 | 1 | 35,035 | 40,485 | 2,281.36 | 947.30 |
| `other-biosignals` | 40 | 29 | 29 | 16 | 0 | 6,585 | 13,164 | 2,935.05 | 4,623.88 |
| `openneuro-non-eeg` | 179 | 151 | 148 | 46 | 0 | 3,924 | N/A (0 reported) | N/A (0 reported) | 8,366.53 |
| `dandi-human-ephys` | 27 | 26 | 26 | 6 | 0 | 337 | 894 | 2.57 | 1,126.60 |
| `hf-biosignal-hub` | 167 | 53 | 53 | 24 | 0 | 885 | 50,871 | 50.00 | 4,289.52 |
| **合计（10 轨）** | **1,310** | **1,048** | **1,040** | **436** | **11** | **3,353,435** | **15,583,673** | **3,724,975.24** | **61,102.87** |

### 1.2 按主模态统计（人类 `canonical_primary`）

| 主模态 | 套数 | 多模态 | 已报受试者 (有值套) | 已报记录 (有值套) | 已报小时 (有值套) | 已报容量 GB/GiB (有值套) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ECG` | 92 | 26 | 3,027,840 (62) | 14,545,901 (87) | 667,171.59 (43) | 1,671.33 (82) |
| `EEG` | 553 | 181 | 164,932 (530) | 511,293 (532) | 24,286.80 (320) | 31,966.54 (518) |
| `EMG` | 57 | 34 | 3,020 (43) | 239,422 (43) | 1,096.82 (8) | 2,158.15 (42) |
| `EOG` | 13 | 10 | 74 (5) | 472 (6) | N/A (0 reported) | 224.07 (12) |
| `MEG` | 69 | 36 | 3,198 (69) | 4,999 (4) | 200.00 (2) | 9,925.88 (67) |
| `Multimodal_Autonomic` | 36 | 36 | 2,517 (29) | 14,332 (19) | 2,281.36 (5) | 993.30 (28) |
| `PCG` | 5 | 2 | 3,034 (4) | 9,409 (5) | 44.48 (3) | 2.79 (4) |
| `PPG` | 30 | 28 | 111,046 (24) | 220,856 (25) | 3,027,153.62 (17) | 7,390.43 (26) |
| `PSG_Multimodal` | 51 | 49 | 33,150 (43) | 35,929 (34) | N/A (0 reported) | 1,384.49 (14) |
| `RESP_EDA_Other` | 7 | 6 | 218 (6) | 302 (2) | 82.00 (3) | 594.33 (4) |
| `fNIRS` | 34 | 6 | 1,451 (32) | 52 (3) | 2.57 (1) | 631.78 (33) |
| `iEEG` | 93 | 22 | 2,955 (93) | 706 (25) | 2,656.00 (1) | 4,159.78 (92) |

> **零上报口径说明**：凡某模态下 `0` 套母库在上游披露该指标（如 `EOG` / `PSG_Multimodal` 总小时），一律显式渲染为 `N/A (0 reported)` 而非 `0.00 (0)`。另注意新增 `iEEG`、`MEG`、`fNIRS` 与 `HF` 语料多为按文件/字节上报，小时数仍为严格下界。

### 1.3 按访问权限分档（人类独立主库四口径并列）

| 权限档位 | 人类全量套数 | 全量小时 | 容量 (GB/GiB) | 剔 MIMIC-III 小时 | 可商用套数 | 可商用含 3M 小时 | 可商用剔 3M 小时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `open_direct` | 938 | 3,691,444.05 | 57,669.17 | 691,444.05 | 863 | 3,049,220.21 | 49,220.21 |
| `open_registration` | 32 | 731.06 | 1,510.54 | 731.06 | 20 | 731.06 | 731.06 |
| `credentialed_dua` | 49 | 32,322.05 | 1,385.93 | 32,322.05 | 40 | 32,322.05 | 32,322.05 |
| `restricted_application` | 21 | 478.09 | 537.22 | 478.09 | 13 | 304.11 | 304.11 |

> **许可与伴随属性透明度**：人类独立主库命中 NC/学术/DUA 冲突共 **50** 套，未披露许可（`not_reported`/`unknown`）共 **54** 套。伴随属性覆盖：临床/结构化表 **`200`** 套 · 刺激/转写 **`150`** 套 · 关联医学影像 **`98`** 套 · 关联 `signal-text-qa` **`33`** 套 · 关联 `companion-clinical-ehr` **`91`** 套。

## 2. Round 4 核心突破：Cross-Track A↔B↔C 交叉去重与物种清障台账

Tracks A、B、C 在单轨阶段各自仅对齐 Master v3.0；v4.0 集成层执行了全量 URL / DOI / OpenNeuro `ds*` / DANDI 编号 / 论文作者重合 / 标题语义六重法证交叉核验，彻底清零跨新公库重复并捕出隐蔽非人数据：

| 关系类别 | 涉及条目 A | 涉及条目 B / 权威主源 | v4.0 裁定与法证依据 |
| --- | --- | --- | --- |
| **A↔B 跨库同源变体** | `openneuro-non-eeg:ds003374` (`0.16 GiB` EDF) | **`dandi-human-ephys:dandi_000576`** (`2.04 GiB` NWB) | `ds003374` 降为 `cross_track_duplicate`；DANDI NWB 同时含单神经元脉冲+2 kHz iEEG 与论文 DOI (`10.1016/j.neuroimage.2020.116705`) |
| **A↔B 红队犬类捕雷** | `openneuro-non-eeg:ds004624` (`19.31 GiB`, 3 被试) | **`dandi-human-ephys:dandi_000571`** (`1.04 GiB` 人类 `sub-IMG`) | **重磅发现**：`ds004624` 的 `dataset_description.json` 声明 `EthicsApprovals=["IACUC A00001713"]` 且被试 `sub-c02..c04` 为 100% 犬类（`Canis lupus familiaris`），实为 `dandi_000571` 被剔除犬类分支子集！双标 `cross_track_duplicate` + `is_human_biosignal=False` |
| **A↔C 跨库样例子集** | `openneuro-non-eeg:ds008101` (`1.35 GiB`, Sherlock 1) | **`hf-biosignal-hub:hf:pnpl__libribrain`** (`552.17 GB`, Sherlock 1–7) | `ds008101` 降为 `subset_or_derived`；`pnpl/LibriBrain` 为 50 h 全量主源（并跨库关联 `ds008101` 验证的 `MEG+ECG+EMG+EOG` L4 证据） |
| **B 跨库互补非重复** | **`dandi-human-ephys:dandi_000623`** (`25.84 GiB`, iEEG+眼动 L4) | `openneuro:ds004798`（纯 fMRI，未入波形表） | 互补模态，绝非重复；保留 `canonical_primary` 并记录 `cross_repo_links` |
| **B↔v3 部分患者重叠** | **`dandi-human-ephys:dandi_000574`** (`99.95 GiB`, 9 人含单神经元) | **`openneuro-eeg:ds004752`** (`2.14 GB`, 15 人无单神经元) | Zurich USZ 同实验室不同发布；均保留 `canonical_primary`，双向 `cross_repo_links` 警示勿盲目叠加去重人数 |
| **Track A 内部克隆簇** | `ds005545`, `ds006234` → `ds006910`；`ds006233` → `ds006914` | `openneuro-non-eeg:ds006910` / `ds006914` | SHA-256 比特级完全一致（`73b13a31c0ea`, `cc02a3a2a588`），3 套子集归 `subset_or_derived`（剔除 101.19 GiB 冗余） |
| **Track C 已知库镜像** | HF `ml_ready_mirror`（**91** 套）+ 跨轨重复（**18** 套） | 精确归一化至 Master v4 / `signal-text-qa` 主键 | 含 `WildPPG`、`FlexWear-HD`、`AJILE12`、`ds005574`/`ds004212`/`ds000117`/`ds003029`/`ds004100` 等，0 重复计入主库 |
| **非人动物与体模隔离** | 8 套动物主库 + 2 套 Track A 体模 + 1 套犬类重复 + 1 套 DANDI 仿真 + 5 套 HF 合成 | `is_human_biosignal = False` | 动物主库：`openneuro-eeg:ds003380, openneuro-eeg:ds004598, openneuro-eeg:ds006269, openneuro-eeg:ds006366, openneuro-eeg:ds007028, openneuro-non-eeg:ds004127, openneuro-non-eeg:ds006890, openneuro-non-eeg:ds008610`；全部排除出人类规模与算力估算 |

## 3. Round 4 三大新公库增量全景（Tracks A / B / C）

### 3.1 Track A：OpenNeuro 全量非 EEG（`iEEG` / `fNIRS` / `MEG`）— [详细报告](../modalities/openneuro-non-eeg/OpenNeuro_全量非EEG_iEEG_fNIRS_MEG实操体检报告.md)

- **收录与去重**：GraphQL 穷举 **179** 套（`iEEG=77, fNIRS=33, MEG=69`；找回全部 19/19 Round 1 超时 iEEG + 1 新上线 `ds009262`），剥离 18 套 v3 重叠、2 套已删、3 套 SHA-256 克隆子集、2 套 MEG 体模、3 套跨轨 A↔B/A↔C 重叠（`ds003374`, `ds004624`, `ds008101`）与 3 套非人动物后，沉淀出 **148 套纯净人类净增主库**（申报容量 **8,366.53 GiB**）。
- **实操解码与 L4**：实下 `42.44 GiB` 解码覆盖 FIFF/EDF+/SNIRF/CTF `.meg4`/BrainVision/MEF3/KIT `.con` 等 10 种格式，净增人类主库实证 **`44` 套 L4**（其中 **`33` 套脑–心 L4**：`14 iEEG + 19 MEG`）。

### 3.2 Track B：DANDI Archive 人类神经电生理 NWB — [详细报告](../modalities/dandi-human-ephys/DANDI_人类神经电生理NWB公开数据集实操调研报告.md)

- **漏斗与精准剥离**：穷举全库 **987** 个公开 Dandiset → 剔除空壳 287、动物 622（含标题伪装大鼠 `000465`/`000554`）、非电生理 19、离体脑片膜片钳 25、脑类器官 MEA 7 → 锁定 **27** 套在体人类候选（含缺失物种池抢救的 `000122`, `000571` 人类子集, `001613`）；剥离仿真 `dandi_001333` 后净增 **26 套人类主库**（其中 **25** 套实测可用，`1,121.13 GiB`、`894` 人类文件；`dandi_001613` 诚实标为 `EMPTY_OR_NO_WAVEFORM`）。
- **混合库剥离与 L4**：`dandi_000571`（剔 6 犬仅计人类 `sub-IMG` 1.04 GiB）与 `dandi_001347`（剔 152 小鼠仅计 55 人类文件 14.06 GiB）；**`dandi_000623`** 通过严格单容器 L4 认证（`EEG+EYE_TRACK`, `722.3 s`, `delta=0.166 ms`）；捕获 `dandi_001285` 转置矩阵违规与 `dandi_000954` `dt`-as-`rate` 陷阱。

### 3.3 Track C：Hugging Face Hub 生理信号波形仓 — [详细报告](../modalities/hf-biosignal-hub/HuggingFace_公开生理信号波形数据集全量盘点与实操体检报告.md)

- **漏斗与反重复**：检索去重 **2,101** 候选 → 剔除同名异义假阳性（CV `PSG`/足球 `GSR`/芯片 `EDA`/MRI `BIDMC`/大鼠 LFP）→ 核验 **167** 个真实生理信号仓：净增原创人类主库 **53 套**（**4,289.52 GB**，含 `Samuelsantos777/psg-audio-v3` 984.9 GB、`pnpl/LibriBrain` 552.2 GB、`McGregorW/SeizureTT` 998.6 GB [门控]、`HABSteam` 355.4 GB [门控]、`EEGMeditation` 312.5 GB [门控]），另有 **91 套已知库 ML-Ready 镜像**（49 Parquet/Arrow/Lance + 6 Zarr v3）、18 跨轨重复与 5 套合成语料。
- **DUA 红线与 L4**：对 5 个未经授权公开发布受控临床库（`MIMIC-IV-ECG`, `TUAB`, `TUSZ`, `NSRR MESA`）的第三方仓严格标为 `SKIPPED_LICENSE_OR_README_CONFLICT`；净增人类主库实证 **`4` 套 L4**（含 `PSG-Audio v3` 7 模态脑–心 L4）。

## 4. Round 4 Track D 深度抢救与 L3→L4 专项复核 — [详细报告](../live-audit/live-rescue-audit/深度抢救与L3升L4专项复核报告.md)

- **覆盖与吞吐**：102 套唯一 v3 开放主库实下 **`53.26 GiB`（`57.18 GB`）**，`tmp_cleanup_ok=102/102`。揭示并根治了 v3「最小文件抽样倒置偏倚」（86.7% 原判损坏库仅因最小文件恰好为全库 1–4 例截断个体，如 `ds004148` 896/900 = 99.6% 完好）。
- **四项核心战果**：(1) **M1A OpenNeuro 损坏 30 套**：挽回 **26/30**（`RESCUED_PARTIAL_HEALTHY`），仅 4 套确证全库损坏（`ds002181, ds003343, ds004166, ds004306`）；(2) **M1B S3 阻断 10 套**：5/5 S3 `404` 全部抢救成功（3 S3 备选路径 + 2 OpenNeuro CRN GraphQL），5/5 S3 `403` 确证上游桶对象 ACL 故障不绕过；(3) **M2 未晋升 L3 67 套 + M1A 附赠 5 套**：累计新证实 **+27 套真 L4**（含 **+8 套脑–心 L4**：`chbmit`, `ds003944`, `ds005692`, `ds006576`, `ds003574`, `ds003751`, `ds004388`, `ds004389`），45 套确证非 L4 全部归因 16 类精确根因；(4) **M3 4 套 >2.5 GB 巨型归档全拆**：`PPG-DaLiA`（2.865 GB）揭露 3 路胸部硬件未接常量平线并诚实降级 **`L2`**，`zenodo:4002038` 拆 RAR 晋升 L4，`ds006269` 确证为大鼠污染已隔离。

## 5. Round 4 Track E 一期核心旗舰库 100% 全文件深度体检 — [一期核心旗舰库100%全文件深度体检报告.md](../live-audit/hero-full-audit/一期核心旗舰库100%全文件深度体检报告.md)

- **状态与总量**：已完成 13 个旗舰库 100% 全文件实证；覆盖 **13** 个旗舰库（核心 **12/12** + Bonus **1**），累计下载 **`95.69 GiB`（`102.75 GB`）**，核验 **`298,872/298,872`** 文件（官方 SHA-256 校验 **`213,155`**、失配 **`0`**），100% 主波形解码 **`130,157/130,162`**（损坏/截断 **`5`** 条），精准实测总时长 **`6,724.33 h`**，单库即下即删 `all_deleted_ok=True`（最低盘余 `322.24 GiB`）。
- **关键逐文件排雷发现**：(a) 精准捕获全部 **5 条源端损坏/截断文件**（`acs-19955` 7s 截断 `.dat` ×2：`03228.dat`/`14262.dat`；`ecg-arrhythmia` 损坏 `.hea` ×2：`JS01052.hea`/`JS23074.hea`；`capslpdb` 唯一截断 `brux1.edf`：`231.3 MB < 521.6 MB`）；(b) 实证 UCI `WESAD.txt` 指针 `404` 死链，切官站 Siegen Sciebo 镜像完整抢救 `15/15` 并实证胸带 700 Hz 6 模态 L4 晋升；(c) 实证 `eegmat` 72/72（100%）隐藏 ECG 脑心 L4、`ptb-xl` 唯一 1 条平线录制、`eegmmidb` 36 条 128 Hz 非标采样率（`S088/S092/S100`）与 `sph-12lead` `records.tar.gz` 实为未压缩 `.tar`。

| # | 旗舰库 (`global_id`) | 模态 | 实下文件 | SHA-256 错 | 主波形 OK / 坏 | 100% 实测时长 (h) | 目录原声明 (h) | L4 / 脑心实测率 |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | `eeg-other:physionet_eegmat` | EEG (+Hidden ECG) | 75 | 0 | **72** / **0** | **2.41** | 1.20 | 100.0% / 100.0% |
| 2 | `ecg:ptb-xl` | ECG | 87,203 | 0 | **21,799** / **0** | **60.55** | 60.55 | 0.0% / 0.0% |
| 3 | `ecg:acs-19955-figshare` | ECG | 59,867 | 0 | **19,953** / **2** | **55.42** | 55.43 | 0.0% / 0.0% |
| 4 | `ecg:sph-12lead` | ECG | 25,774 | 0 | **25,770** / **0** | **78.09** | 未声明 | 0.0% / 0.0% |
| 5 | `ecg:ecg-arrhythmia` | ECG | 90,759 | 0 | **45,150** / **2** | **125.42** | 125.42 | 0.0% / 0.0% |
| 6 | `eeg-other:physionet_eegmmidb` | EEG | 3,058 | 0 | **1,526** / **0** | **48.53** | 未声明 | 0.0% / 0.0% |
| 7 | `multimodal-psg-eog:physionet:ucddb` | PSG/Multimodal | 102 | 0 | **25** / **0** | **173.36** | 未声明 | 100.0% / 100.0% |
| 8 | `multimodal-psg-eog:physionet:sleep-edfx` | PSG/Multimodal | 398 | 0 | **197** / **0** | **3,849.04** | 未声明 | 100.0% / 0.0% |
| 9 | `multimodal-psg-eog:physionet:hmc-sleep-staging` | PSG/Multimodal | 457 | 0 | **151** / **0** | **1,144.22** | 未声明 | 100.0% / 98.7% |
| 10 | `emg:physionet_grabmyo` | EMG | 30,715 | 0 | **15,351** / **0** | **21.32** | 20.07 | 0.0% / 0.0% |
| 11 | `multimodal-psg-eog:uci:wesad` | PPG/Wearable Multimodal | 76 | 0 | **15** / **0** | **24.97** | 未声明 | 100.0% / 0.0% |
| 12 | `eeg-other:physionet_siena_scalp_eeg` | Clinical EEG (+ECG) | 58 | 0 | **41** / **0** | **141.02** | 128.00 | 80.5% / 80.5% |
| 13 | `multimodal-psg-eog:physionet:capslpdb` *(Bonus)* | PSG/Multimodal | 330 | 0 | **107** / **1** | **999.98** | 未声明 | 98.2% / 95.4% |

## 6. 全量 `L4_waveform_verified_sync` 同步图谱（人类 `287` 套 / 脑–心 `123` 套）与诊断文本地图

- **v4.0 同步证据等级分布（人类独立主库 `1,040` 套）**：`{'L0_single_modality': 537, 'L1_same_dataset_unlinked': 11, 'L2_same_subject_or_session_name': 115, 'L3_shared_container_or_hardware_clock': 90, 'L4_waveform_verified_sync': 287}`。
- **L4 分轨贡献（全量 `289` 套，含 2 套非人动物 `ds004598`/`ds006366`；人类主库 `287` 套；脑–心人类主库 `123` 套）**：`{'dandi-human-ephys': 1, 'ecg': 8, 'eeg-other': 11, 'emg': 2, 'hf-biosignal-hub': 4, 'multimodal-psg-eog': 24, 'openneuro-eeg': 180, 'openneuro-non-eeg': 44, 'other-biosignals': 3, 'ppg': 12}`；脑–心 L4 分轨 `{'eeg-other': 4, 'hf-biosignal-hub': 1, 'multimodal-psg-eog': 7, 'openneuro-eeg': 76, 'openneuro-non-eeg': 33, 'other-biosignals': 2}`（注：`hf-biosignal-hub:hf:pnpl__libribrain` 另由其 OpenNeuro 子集 `ds008101` 交叉验证 323 导 `MEG+ECG+EMG+EOG`）。
- **诊断文本地图（`has_diagnostic_text == (loc != 'none_declared')`，人类主库共 `11` 套）**：随库直带 **8** 套 + 内外双带（`ecg:mimic-iv-ecg`）**1** 套 + 仅关联外部受控临床库（`ecg:mimic4wdb`, `ecg:mghdb`）**2** 套。

## 7. Round 2 伴随多模态与 OpenNeuro 488 套全树 `938,347` 路径档案（完整保留）

- **信号–文本/报告/QA（76 套，[详报](../companions/signal-text-qa/生理信号配对文本_报告_QA数据集调研.md)）**：真实临床 vs 合成严格分账（`{'human_clinical_authentic': 23, 'human_stimulus_or_transcript': 27, 'llm_synthesized': 9, 'mixed': 5, 'template_derived_from_clinical': 12}`）；闭源模型 `['wearable-qa:health-llm', 'wearable-qa:ph-llm', 'wearable-qa:sensorlm']` 严格隔离于开源小时与算力池之外。高价值待申请增量库：**`BDSP Neurotech EEG`**（`4,912` 人 / `212,133 h` / `10.2 TB (10,444.8 GiB = 10.2 x 1024)` / `18,402` 报告, `CC BY-NC 4.0`）与 **`Pulsewatch2025`**（~`2.0 TB` PPG+ECG, DOI `10.1109/TBME.2025.3613471`）。
- **关联 EHR / 影像 / 刺激与评测框架（60 条，[详报](../companions/companion-clinical-ehr/生理信号关联临床EHR_影像_刺激与元数据生态调研.md)）**：`55` 套数据 + `5` 套评测框架；`noddi_eeg_fmri` Live OSF API 实证 `CC BY 4.0`。
- **OpenNeuro 488 套伴随非信号文件（[详报](../companions/openneuro-companion-files/OpenNeuro_488套伴随非信号文件全量盘点.md)）**：全树 **`938,347`** 路径（缓存 `689,275` + 补回 `249,072`，AppleDouble 垃圾 `739` 单列）；核心覆盖：`dataset_description.json=488` · `participants.tsv=456` · `participants.json=386` · `phenotype/=20` · `events.tsv=433`（另有 `events.json`-only `3`） · `stimuli/=106` · `beh/=61`（原始 `raw_beh=52`） · `derivatives/=135` · `sourcedata/=71` · `code/=163` · `electrodes.tsv=216`；去伪旗标：`clinical_cohort=37` · `symptom_scale_only=67` · `language_text_paradigm=44` · `questionnaire=149` · `narrative_report_mention=0`。
- **Round 2 复查纠偏档案**：[昨日全量调研成果深度复查报告.md](../audit/retrospective-audit/昨日全量调研成果深度复查报告.md)（[companion_enrichment_patch.json](../audit/retrospective-audit/companion_enrichment_patch.json)）；Round 3 全量实操基线：[全量公开数据集实操下载与波形解码体检报告.md](../live-audit/全量公开数据集实操下载与波形解码体检报告.md)（`799/799` 项、`159.42 GiB`、`tmp_cleanup_ok=799/799`）。

## 8. 对标 41 项已发表生理信号基础模型与理论/负控基准（`prior-fm-benchmarks`）

- 共 **41 项**（**39** 项生理基础模型 + **2** 项非生理理论/负控基准：`ScaleIn` 与 `Zare et al.`，严禁混计小时）；数据属性 `{'mixed_public_private': 8, 'private_or_proprietary': 8, 'public_only': 24, 'restricted_clinical_cohort': 1}`。
- 公开纯生理代表上限为 `LaBraM at Scale`（`79,910 h`）、`REVE`（`61,415 h`）、`PaPaGei`（`57,641 h`）、`PanLUNA`（`40,000 h`）；本库 v4.0 人类 `open_direct` 非圆整声明小时已达 **691,444 h**（`LaBraM at Scale` 的 **8.7×**），且三大新公库额外带来 **`+13,782.65 GB/GiB`**（~`13.78 TB`）尚未完全声明时长的真实高密度波形语料。

## 9. 可复现算力与存储估算矩阵（`compute_sizing_v4.0` — 严格仅含人类主库）

> 仅计入 **`1,040` 套人类独立主库**（其中实测可用 `open_direct` **`908` 套**），彻底排除所有非人动物、体模/合成库与闭源模型。采用 NVIDIA 无稀疏稠密 BF16 峰值（`H100=989.0`, `A100=312.0`, `RTX_5090=209.5`, `RTX_4090=165.2 TFLOPS`）、全量激活检查点（`+2ND`）与自注意力二次项（`+12LdsD`）；**卡时区间左端 = `MFU 0.45`，右端 = `MFU 0.25`**。

| 场景（人类独立主库 v4.0） | 权限分档 | 计入小时 | 原始下载 (TB) | 重采样 `float16` (TB) | 预处理峰值 (TB) | `1x` Tokens (`channel_indep`) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 全人类主库(剔 MIMIC-III 3M h) | `Tier_A_open_direct` | 691,444.0 | 50.97 | 15.65 | 82.27 | 31.17B |
| 全人类主库(剔 MIMIC-III 3M h) | `Tier_B_plus_registration` | 692,175.1 | 52.48 | 15.83 | 84.14 | 31.34B |
| 全人类主库(剔 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 724,497.2 | 53.87 | 16.53 | 86.92 | 32.73B |
| 全人类主库(含 MIMIC-III 3M h) | `Tier_A_open_direct` | 3,691,444.0 | 57.67 | 21.05 | 99.77 | 52.77B |
| 全人类主库(含 MIMIC-III 3M h) | `Tier_B_plus_registration` | 3,692,175.1 | 59.18 | 21.23 | 101.64 | 52.94B |
| 全人类主库(含 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 3,724,497.2 | 60.57 | 21.93 | 104.42 | 54.33B |
| 严格可商用(含 MIMIC-III 3M h) | `Tier_A_open_direct` | 3,049,220.2 | 53.27 | 6.61 | 66.48 | 24.63B |
| 严格可商用(含 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 3,082,273.3 | 54.39 | 7.48 | 69.35 | 26.19B |
| 严格可商用(剔 MIMIC-III 3M h) | `Tier_A_open_direct` | 49,220.2 | 46.57 | 1.21 | 48.98 | 3.03B |
| 严格可商用(剔 MIMIC-III 3M h) | `Tier_C_plus_credentialed_dua` | 82,273.3 | 47.69 | 2.08 | 51.85 | 4.59B |
| **v4.0 实测可用 `open_direct`(含 3M h)** | `Tier_A_open_direct` | 3,690,501.0 | 55.83 | 21.01 | 97.84 | 52.66B |
| **v4.0 实测可用 `open_direct`(剔 3M h)** | `Tier_A_open_direct` | 690,501.0 | 49.13 | 15.61 | 80.34 | 31.06B |
| **v4.0 实测可用+可商用 `open_direct`(剔 3M h)** | `Tier_A_open_direct` | 48,509.9 | 45.38 | 1.17 | 47.73 | 2.95B |

### 9.1 代表算力区间：`Tier_C_plus_credentialed_dua` 人类主库（剔 MIMIC-III 3M h，`channel_independent_patch`）

| 参数量 | `1x` FLOPs | `1x` H100 卡时 (MFU 0.45–0.25) | `1x` A100 卡时 | `Chinchilla 20N` 有效 Epoch | `20N` H100 卡时 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `50M` | 1.56e+19 | 9.7–17.5 | 30.8–55.4 | 0.03× | 0.30–0.53 |
| `300M` | 8.84e+19 | 55.2–99.4 | 175.0–315.0 | 0.18× | 10.1–18.2 |
| `1B` | 2.82e+20 | 175.8–316.4 | 557.2–1,002.9 | 0.61× | 107.4–193.3 |
| `3B` | 8.19e+20 | 510.9–919.6 | 1,619.4–2,914.9 | 1.83× | 936.5–1,685.7 |
| `7B` | 1.89e+21 | 1,177.0–2,118.5 | 3,730.8–6,715.4 | 4.28× ⚠️ | 5,034.1–9,061.3 |

## 10. 工程红线排雷与两周落地建议

1. **硬排雷清单**：(a) 8 套非人动物主库 + 1 套犬类跨库重复（`ds004624`）+ 13 套合成/体模（严守 `is_human_biosignal == True` 过滤）；(b) 4 套确证全库损坏 OpenNeuro（`ds002181, ds003343, ds004166, ds004306`）+ 5 套上游 S3 403 ACL 故障（`ds008427, ds008858, ds009133, ds009206, ds009215`）；(c) 5 个 HF 非授权受控库转存（`SKIPPED_LICENSE_OR_README_CONFLICT`）；(d) 26 套部分损坏 OpenNeuro 的隔离受试者名单（直接读取 `live_rescue_corrupt_subjects` 列）；(e) `PPG-DaLiA` 3 路胸部未接平线与 `L2` 跨设备口径；(f) 3 套 BioSemi `INT24_MIN` (`-8388608`) 哨兵库、`dandi_001285` 转置矩阵与 `dandi_000954` `dt`-as-`rate` 陷阱。
2. **直接落地训练种子池**：直接按 `dedup_role == 'canonical_primary' & is_human_biosignal == True & live_download_status in ('PASS_READY', 'PASS_WITH_CAVEATS')` 拉取 **`908` 套**零重复人类可用 `open_direct` 语料（优先纳入 **`123` 套脑–心实测 L4**、**`287` 套全量人类 L4** 及 Track E 100% 逐文件零缺陷/黑名单清晰的一期旗舰库）；快速原型可直接通过 `cross_repo_links` 命中 91 套 HF Parquet/Zarr 秒载镜像而零双计。
3. **剩余 5 套 `paper_only`**：`ecg:tianchi-hefei-ecg, eeg-other:mahnob_hci, emg:putemg_poznan, multimodal-psg-eog:ext:amigos, multimodal-psg-eog:ext:deap`（仍为上游 TLS/404/跳转阻断）。
