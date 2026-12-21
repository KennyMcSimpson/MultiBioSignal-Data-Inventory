# OpenNeuro EEG 完整元数据调研｜MultiBioSignal

**冻结窗口：** 2026-12-21T15:50:30+00:00 至 2026-12-21T15:53:09+00:00（UTC）。分析产物时间：2026-12-21T19:03:20+00:00。
**结论：** 固定 **488 套公开版本**，目录中有 **103,656 个 EEG 主文件**（较阶段版排除 1 个隐藏 AppleDouble 文件 `ds007216` `._*.vhdr`）。不含明确声明 `derivative` 的版本时，**361 套 / 86,158 个主文件**有连续声明；不是等量可用原始 EEG。
按通道表或侧车，在 **115 套 / 21,007 个 EEG 主文件**上找到非冲突附加类型证据；另有 **16,627 个主文件**计数冲突，单列。
独立 `physio` 文件见于 **18 套**，其中 **4 套 / 563 个 EEG 主文件**（910 条独立 `physio` 路径）建立了相对元数据时间映射；**2 套 / 788 条**仅名称对应（含 `ds008257` 缺 `SamplingFrequency` 及 `ds005540` Unix Epoch 绝对时间戳），**72 条**歧义，**2,282 条**无 EEG 对应。本轮没有验证任何样本级同步。
严格口径下，**93 套**满足‘在已检查元数据中只列 EEG（可含触发/参考等）’候选。它不同于 OpenNeuro 标签只写 EEG，也不是纯 EEG 保证。

证据：[逐记录 TSV.GZ](OpenNeuro_EEG_逐记录证据.tsv.gz) · [逐版本 JSON](完整调研证据.json) · 冻结目录（历史留档，未入公开包） · 初次补扫（历史留档，未入公开包） · [独立复核报告](独立复核报告.md) · 阶段版交接（历史留档，未入公开包）。此前带抽样上限的目录初筛（历史留档，未入公开包）和模态分表（历史留档，未入公开包）保留作历史对照。

## 0. 较阶段版（`historical-interim-artifacts`）的关键修复与口径变更

| 修复项 | 阶段版（历史存档未改） | 完整版（本报告） | 说明 |
| --- | --- | --- | --- |
| 主文件数（P0-4） | 103,657 | 103,656 | 排除 `ds007216` 1 个 AppleDouble 隐藏文件 `._*.vhdr`（4,096 B，含配套 `-12,288 B`、`continuous -0.17 h`） |
| 跨集重复（P0-1） | 37 套 / 1,086 负载 / 511 单元 / 39 对 | 41 套 / 1,256 负载 / 681 单元 / 41 对 | 补入遗留 `MD5E-` annex 摘要，恢复 `ds002791↔ds003420`(92) 与 `ds002833↔ds003421`(78) |
| 其他非 `beh` 模态（P0-2） | 44 套 | 54 套 | 补全 `eye_tracker/`、`et/`、`pupil/`、`ecg/`、`fnirs/`、`eye/`、`eyetrack/`、`mov/`、`pos/`、`biopac/`、`video/`、`func-complex/`、`ieeg/*.TRC`；`headmodel/` 单列衍生头模型不计第二信号 |
| `SoftwareFilters`（P0-3） | `listed` 9,790 / `none-claimed` 0 / `not-declared` 93,867 | `listed` 4,940 / `none-claimed` 2,016 / `not-declared` 96,700 | 递归识别嵌套 `FilterDescription.Description` 的 `none/n/a/NA` 占位字典与 `{}`，消除 4,850 条假阳性 |
| 通道口径（P1-5/P1-6） | `eeg-only-listed` 42,708 / `indeterminate` 23,315 | `eeg-only-listed` 46,084 / `indeterminate` 19,938 | 补入 `microV/microvolts/nS/μS`（留 `tsv-unit-noncanonical` 标记）、扩大 EEG 名上生理线索正则（新拦 `ds004502` `EOGN/EOGP`、`ds008859` `EXG09..16`）、补 `GSR/PPGChannelCount` |
| 严格纯 EEG 候选 | 81 套 | 93 套 | 净变化 +12：剔除 3 套含眼动/瞳孔目录（`ds004588/6593/7114`）与 2 套含生理样通道名（`ds004502/8859`），放回 17 套仅因 `microV/microvolts` 写法被误拒且无其他模态的集合 |
| `ecg/*_physio.json`（P1-3） | `not-listed` 36 | `outside-fetch-allowlist` 36 | `ds007169/7262` 共 36 个 JSON 存在于目录树但不在历史抓取白名单 |

## 1. 范围、证据和缺口

- 目录：OpenNeuro GraphQL `datasets(modality: EEG)`，各页 100, 100, 100, 100, 88；再以 `snapshot(datasetId,tag)` 列全冻结版本。此处不是实时站点总数，也不推测未标 EEG 的其他库藏。
- 结构：488/488 套树；API 非空唯一路径共 938,347。主文件定义为非 `desc-` 的 `sub-*/[ses-*/]eeg/*_eeg.{edf,bdf,vhdr,set}` 目录条目（排除隐藏 `._*` 文件）；同 basename 的 BrainVision `.vmrk/.eeg` 和 EEGLAB `.fdt`（若列出）是配套，不另算 EEG 主文件。
- 文本覆盖：64,943/64,944 个有可读正文；按对象身份去重，不是记录覆盖。正文只读 EEG/physio JSON、通道表、根 README/CHANGES；按冻结对象校验，遗留格式补核另记。未读信号、医学影像、`physio` 波形、`scans.tsv`、事件载荷或衍生信号。
- 按记录：覆盖 102,423/103,656 个匹配且可解析的 EEG JSON 链，92,679/103,656 个匹配且读到正文的通道表（读到不等于格式正确）。488/488 套读到至少一份根 README/CHANGES。

| 元数据文本类别 | 唯一对象范围 | 成功对象 | 目录路径 | 可对应已读正文路径 |
| --- | --- | --- | --- | --- |
| channels | 2,218 | 2,218 | 90,355 | 90,355 |
| docs | 908 | 908 | 956 | 956 |
| eeg | 58,794 | 58,793 | 98,134 | 98,133 |
| physio | 3,024 | 3,024 | 3,554 | 3,554 |

剩余未读：`ds007895/sub-04/eeg/._sub-04_task-discrimination_eeg.json`（outside recovery text scope）。`._` 隐藏文件不参与侧车继承。

有 13 个正文是按对象摘要补回的遗留编码/异常文本：cp1252 9、cp1252+single-nul-marked 1、mixed-utf8-cp1252 3。这不代表原文件符合 UTF-8 或 BIDS；证据 JSON 保留对象、来源及解释方式。

## 2. 连续、分段、未判定：不能和原始程度混为一谈

| 记录形态 | 全部主文件 | 非声明 derivative 主文件 | 有该形态证据的非声明 derivative 版本† |
| --- | --- | --- | --- |
| 连续 | 86,324 | 86,158 | 361 |
| 等长分段 | 2,802 | 2,623 | 16 |
| 非等长/中断分段 | 3,128 | 3,128 | 5 |
| 未判定 | 11,402 | 11,402 | 108 |

† 同一版本可含多种形态，因此上列版本数不能相加；下列按版本互斥。

全数连续 **352**；有连续，余下未判定 **5**；连续与分段均有声明 **4**；全数等长分段 **14**；全数非等长/中断分段 **3**；有分段声明，未归入全等长/全非等长 **0**；形态均未判定 **103**；明确声明 derivative **6**；范围内无主文件 **1**。
- 未判定记录的原因：`shape-not-declared` 8,926；`shape-epochlength-conflict` 1,243；`not-listed` 1,214；`same-level-ambiguous` 19。
- `RecordingType` 指发布数据的记录形态；近处 JSON 覆盖远处键，同层多份可用或形态/`EpochLength` 矛盾留未知。BIDS 根结构、扩展名、`events.tsv`、无滤波声明都不能证明未重参考、未降采样、无伪迹、可打开或可直接训练。

## 3. 同文件额外通道：把明确标注、侧车声明、冲突分开

| 状态 | EEG 主文件 | 至少一条这样的固定版本† |
| --- | --- | --- |
| 有附加类型的元数据证据，未发现结构化计数冲突 | 21,007 | 115 |
| 可解析通道表仅列 EEG 与允许的非生理辅助项，未检出附加生理类型 | 46,084 | 145 |
| JSON 与通道表计数冲突；保留正向线索，但不计入非冲突证据 | 16,627 | 103 |
| 通道表或计数证据不足/含未明类型；不能当作无附加信号 | 19,938 | 168 |

非冲突附加证据：至少一项通道表类型明确 **17,782**，仅由侧车给正数声明 **3,225**。单条记录可能混有不同来源的类型，下面按类型分开，不用单条记录级别代替类型级别。脚本对 TSV 类型、名称、单位、状态及 JSON 通道计数留异常标记；`bad` 不会让一个已列的通道消失。

- **冲突细分（16,627 条）：** 仅 `EEGChannelCount` 与通道表不一致、无附加生理计数冲突的 **12,998 条**（78.2%）；涉及 `EOG/ECG/EMG/GSR/PPG` 计数的冲突 **3,629 条**（21.8%）。下游筛选附加生理时勿将前者误读为附加生理冲突。
- **非规范单位与未解字段：** `microV`/`microvolts` 等非规范微伏拼写及 `nS`/`μS` 已纳为可识别单位并保留 `tsv-unit-noncanonical` 标记（`microV/24` 仍留 `unexpected`）；`ds008837` 等同时存在 `acq-aux_eeg.json`（含 `PPGChannelCount=2`、`EDACHannelCount=1`、50 Hz）与主 `eeg.json`（250 Hz）的同层歧义仍保守留 `same-level-ambiguous`。

| 附加类型 | 全部：表明确 | 全部：仅侧车 | 全部：冲突 | 连续非派生声明：表明确 | 连续非派生声明：仅侧车 | 连续非派生声明：冲突 |
| --- | --- | --- | --- | --- | --- | --- |
| ECG | 3,346 | 952 | 1,897 | 3,025 | 561 | 1,652 |
| EMG | 3,519 | 319 | 670 | 3,058 | 319 | 514 |
| EOG | 13,549 | 2,502 | 3,939 | 11,977 | 1,882 | 3,246 |
| GSR | 704 | 0 | 727 | 451 | 0 | 727 |
| PPG | 118 | 0 | 0 | 118 | 0 | 0 |
| PUPIL | 365 | 0 | 0 | 365 | 0 | 0 |
| RESP | 470 | 0 | 0 | 451 | 0 | 0 |
| TEMP | 392 | 0 | 0 | 373 | 0 | 0 |

类型可在一条记录里重叠，不能把上表逐列相加当作记录数。限定“未声明 derivative、标为连续”的记录：
- 任一 EOG/ECG/EMG：非冲突 17,622 条 / 80 套；带冲突 3,751 条 / 30 套。仅表示发布记录元数据列出，不证明三路无坏道或样本对齐。
- 同时 EOG+ECG+EMG：非冲突 557 条 / 2 套；带冲突 96 条 / 4 套。仅表示发布记录元数据列出，不证明三路无坏道或样本对齐。

触发、参考和其他已识别非生理项不是额外生理模态；`n/a`、未知类型或缺表不判作纯 EEG。严格数据集候选额外要求所有范围内记录都 `eeg-only-listed`、非声明 derivative、目录和标签未出现未清除的其他信号/影像线索、无另存 physio、无已识别范围外 EEG。

## 4. 独立生理文件、其他模态和配对强度

共 4,052 个 `*_physio.tsv[.gz]` 路径，分布在 18 套。`*_stim.tsv[.gz]` 列出 2,186 个，单独记，不算生理记录；普通事件表也不当作生理波形。

| 独立 physio 证据 | 文件路径 | 有该状态的固定版本† |
| --- | --- | --- |
| EEG 目录内可唯一归属到主文件，且起点、采样率和列名字段有效 | 910 | 4 |
| EEG 命名对应，但时间元数据不足 | 788 | 2 |
| 命名关系不唯一或有冲突 | 72 | 1 |
| 目录或实体规则不能建立 EEG 对应 | 2,282 | 13 |

成功合并 physio JSON 的独立路径：4,016/4,052；另有 36 个（`ds007169@1.0.5`、`ds007262@1.1.0` 的 `ecg/*_physio.json`）存在于目录树但不在历史抓取白名单，**并非未列出**。时间映射要求同 EEG 数据类型目录内的 BIDS 实体唯一精确对应（剥离 `recording-`）、`StartTime` 为有限且合理的相对偏移（`|StartTime| < 1e8 s`，拒绝未配 EEG 绝对锚点的 Unix Epoch 时间戳）、`SamplingFrequency` 正有限、`Columns` 为非空无重复字符串列表。未从信号验证持续期重叠、时钟漂移和样本偏移；`func/`/`anat/`/`beh/`/`ecg/` 的起点不能拿来对 EEG。

以 EEG 主文件为分母，同文件证据与独立映射按下列互斥组合计数，避免一个 EEG 对多个 physio 时重复计数：

| 证据组合 | 全部主文件 | 连续且非声明 derivative 主文件 |
| --- | --- | --- |
| 仅同文件有非冲突附加类型证据 | 20,649 | 17,637 |
| 仅有独立 physio 的 EEG 时间映射证据 | 205 | 205 |
| 同文件正向证据与独立 physio 映射均有 | 358 | 358 |
| 这两类证据均未建立（不等于无两类信号） | 82,444 | 67,958 |

另有 54 套从认可的文件名/扩展名看到非 EEG、非行为的信号或影像文件（各模态可重叠，独立 physio 已单列不并入该数）。

按 OpenNeuro 标签另计：EEG/描述项 420 套；标有其他信号/影像等 42 套；EEG+行为项 25 套；无目录标签 1 套。这与独立文件、同文件通道和配对证据都不是同一口径。

有元数据时间映射的版本（每套列第一个路径示例，其他路径和字段见逐版本证据）：

| 版本 | 独立 physio 通过条目 | physio 示例 | 对应 EEG 主文件 |
| --- | --- | --- | --- |
| [ds005872@1.0.0](https://openneuro.org/datasets/ds005872/versions/1.0.0) | 1 | `sub-EP10/ses-01/eeg/sub-EP10_ses-01_task-dots_run-01_recording-eye1_physio.tsv` | `sub-EP10/ses-01/eeg/sub-EP10_ses-01_task-dots_run-01_eeg.edf` |
| [ds006374@1.0.0](https://openneuro.org/datasets/ds006374/versions/1.0.0) | 705 | `sub-es01/eeg/sub-es01_task-detection_run-01_recording-brainamp_physio.tsv.gz` | `sub-es01/eeg/sub-es01_task-detection_run-01_eeg.vhdr` |
| [ds006768@1.1.0](https://openneuro.org/datasets/ds006768/versions/1.1.0) | 203 | `sub-01/eeg/sub-01_task-MOM_run-01_recording-eyetracking_physio.tsv.gz` | `sub-01/eeg/sub-01_task-MOM_run-01_eeg.edf` |
| [ds007338@1.0.0](https://openneuro.org/datasets/ds007338/versions/1.0.0) | 1 | `sub-EP10/ses-01/eeg/sub-EP10_ses-01_task-dots_run-01_recording-eye1_physio.tsv` | `sub-EP10/ses-01/eeg/sub-EP10_ses-01_task-dots_run-01_eeg.edf` |

| 路径识别模态 | 固定版本 | 路径条目 |
| --- | --- | --- |
| beh | 44 | 12,443 |
| mri | 33 | 6,727 |
| motion | 7 | 4,957 |
| ecg | 2 | 2,970 |
| emg | 1 | 2,804 |
| nirs | 5 | 571 |
| video | 3 | 561 |
| eyetrack | 8 | 373 |
| meg | 2 | 365 |
| biopac | 1 | 229 |
| ieeg | 2 | 72 |

同一个 `sub-` 只证明命名属于同一被试标签；另外明确同 `ses-` 才是会话级命名证据；同名 `task-/run-` 也不是共同时间轴。行为记录/问卷和普通事件表不算第二路采样信号。

## 5. 来源、版本、许可与重复

- 原始程度：以快照 `DatasetType` 声明单列派生版本；其余写“非声明 derivative”，不是“已核验原厂原始数据”。`SoftwareFilters` 的 JSON 字段仅作弱证据，不代替文档或信号。
- `SoftwareFilters`：明确写无的 2,016、列出内容的 4,940、未可判出的 96,700 个主文件。
- 标题和可读 README/CHANGES 的关键词只打复核标记。物种、模拟、预处理或同步的否定句、引用他人协议、工具名和实际发布事实必须逐例分开；没命中不等于人类原始数据或未同步。
- 许可读当前冻结快照的 `dataset_description` 结构化 `License` 值，未空填、不从网站政策替单套补值。OpenNeuro 平台公开发布原则与单套说明、引用和第三方复用条件分别看。

| 许可原字段（分组） | 固定版本数 |
| --- | --- |
| CC0 | 474 |
| CC-BY-SA 4.0 | 10 |
| 未填 | 3 |
| Creative commons | 1 |

另核对 [重点版本根文件](来源与许可复核证据.json)：25/25 套读到固定版 `dataset_description.json`。目录字段与根文件字段不同的 3 套：`ds007541@1.0.2` 目录 — → 根文件 CC0；`ds007823@1.0.3` 目录 — → 根文件 CC0；`ds007964@1.0.0` 目录 — → 根文件 CC0。总表保留目录原字段，以上是根文件补证，不把 README 条款冲突自动消掉。
- `ds003620@1.1.1` 与 `ds003751@1.0.6`：冻结版 JSON 写 CC0，根 `LICENSE` 标题为 ODbL，README 也指向 ODbL。`ds002721@1.0.3`：根 JSON 写 CC0，README 第 49 行却写 CC BY 4.0。
- `ds005688@1.0.1`：根 JSON 写 CC0，README.txt 第 11–16 行写仅学术非商业等条件；`ds008878@1.0.0`：根 JSON 写 CC0，README.md 第 5 行自述不是授权公开版本。上述都标为来源/条款冲突，不据平台字段假定可无条件复用。
- `ds002720/ds002722/ds002724`（与 `ds002721` 同系列）：冻结目录写 CC0，README 分别第 44/54/51 行写 Reading 大学 CC BY 4.0。`ds005385`（3,264 主文件）：目录写 CC0，README.md 第 5–7 行勾选 Data user agreement 并注明 **36 个月宽限期**后才按 CC0 公开。
- 已入 [来源与许可复核证据.json](来源与许可复核证据.json) 亦须正文显式披露：`ds005620@1.0.0`（目录 CC0，README.txt 第 19 行 CC-BY-4.0）、`ds006850@1.0.0`（目录 CC0，README 第 7 行 CC BY 4.0）、`ds005946@1.0.1`（`derivative`，目录 CC0，README 第 7–9 行写 IUSS Pavia 专有且仅限学术非商用 `CC-BY-NC-SA`）。HBN-EEG（`ds005505`–`ds005516`）Releases 1–11 为 `CC BY SA 4.0`，其 README 第 84 行另提及未托管于 OpenNeuro/NEMAR 的 `Release NC` 为非商用 `CC-BY-NC-SA-4.0`。
- 跨库去重提醒：`ds004362@1.0.1`（1,526 条主文件）README 第 4 行明文标注来源为 PhysioNet `eegmmidb/1.0.0/`，与非 OpenNeuro EEG 汇总时禁止双计。
- 还区分数据、代码和刺激材料的条款。版本字段、作者文档及许可证存在冲突时，此表只记录证据，不作法律裁决。

重复：在非声明 derivative 的版本中，**41 套**参与跨版本 ID 的对象重复；**1,256 个**负载对象摘要、**681 个**列全配套的单元摘要跨数据集相同，共 41 对数据集（含遗留 `MD5E-` annex 对象标识，非抗碰撞密码学声明）。另检测到 **32 套**数据集内部存在 **104 组**完全相同的负载对象（104 个多余主文件）。摘要来自目录对象，不是重下载的波形比对；不同摘要也不排除同一数据重编码、预处理或人群重叠。

| 版本 A | 版本 B | 共享负载对象数 | 共享完整列举单元摘要数 |
| --- | --- | --- | --- |
| [ds005863@2.0.0](https://openneuro.org/datasets/ds005863/versions/2.0.0) | [ds006018@1.2.2](https://openneuro.org/datasets/ds006018/versions/1.2.2) | 357 | 0 |
| [ds008082@1.0.0](https://openneuro.org/datasets/ds008082/versions/1.0.0) | [ds009198@1.0.0](https://openneuro.org/datasets/ds009198/versions/1.0.0) | 172 | 172 |
| [ds007823@1.0.3](https://openneuro.org/datasets/ds007823/versions/1.0.3) | [ds008082@1.0.0](https://openneuro.org/datasets/ds008082/versions/1.0.0) | 171 | 171 |
| [ds007823@1.0.3](https://openneuro.org/datasets/ds007823/versions/1.0.3) | [ds009198@1.0.0](https://openneuro.org/datasets/ds009198/versions/1.0.0) | 170 | 170 |
| [ds009167@1.1.0](https://openneuro.org/datasets/ds009167/versions/1.1.0) | [ds009169@1.0.0](https://openneuro.org/datasets/ds009169/versions/1.0.0) | 119 | 119 |
| [ds007666@1.0.0](https://openneuro.org/datasets/ds007666/versions/1.0.0) | [ds007667@1.0.0](https://openneuro.org/datasets/ds007667/versions/1.0.0) | 109 | 109 |
| [ds007020@1.0.0](https://openneuro.org/datasets/ds007020/versions/1.0.0) | [ds008875@1.0.0](https://openneuro.org/datasets/ds008875/versions/1.0.0) | 94 | 0 |
| [ds002791@1.0.0](https://openneuro.org/datasets/ds002791/versions/1.0.0) | [ds003420@1.0.2](https://openneuro.org/datasets/ds003420/versions/1.0.2) | 92 | 92 |
| [ds007558@1.0.0](https://openneuro.org/datasets/ds007558/versions/1.0.0) | [ds007666@1.0.0](https://openneuro.org/datasets/ds007666/versions/1.0.0) | 92 | 92 |
| [ds007558@1.0.0](https://openneuro.org/datasets/ds007558/versions/1.0.0) | [ds007667@1.0.0](https://openneuro.org/datasets/ds007667/versions/1.0.0) | 92 | 92 |
| [ds002833@1.0.0](https://openneuro.org/datasets/ds002833/versions/1.0.0) | [ds003421@1.0.2](https://openneuro.org/datasets/ds003421/versions/1.0.2) | 78 | 78 |
| [ds006222@1.0.1](https://openneuro.org/datasets/ds006222/versions/1.0.1) | [ds007509@1.0.3](https://openneuro.org/datasets/ds007509/versions/1.0.3) | 70 | 0 |
| [ds004256@1.0.5](https://openneuro.org/datasets/ds004256/versions/1.0.5) | [ds005131@1.0.1](https://openneuro.org/datasets/ds005131/versions/1.0.1) | 53 | 0 |
| [ds007895@1.0.0](https://openneuro.org/datasets/ds007895/versions/1.0.0) | [ds007949@1.0.0](https://openneuro.org/datasets/ds007949/versions/1.0.0) | 44 | 44 |
| [ds008867@1.0.0](https://openneuro.org/datasets/ds008867/versions/1.0.0) | [ds009033@1.0.0](https://openneuro.org/datasets/ds009033/versions/1.0.0) | 30 | 30 |
| [ds007176@1.0.2](https://openneuro.org/datasets/ds007176/versions/1.0.2) | [ds007427@1.0.2](https://openneuro.org/datasets/ds007427/versions/1.0.2) | 15 | 15 |
| [ds007314@1.0.0](https://openneuro.org/datasets/ds007314/versions/1.0.0) | [ds007315@1.0.1](https://openneuro.org/datasets/ds007315/versions/1.0.1) | 14 | 14 |
| [ds005982@1.0.0](https://openneuro.org/datasets/ds005982/versions/1.0.0) | [ds006033@1.0.3](https://openneuro.org/datasets/ds006033/versions/1.0.3) | 5 | 5 |
| [ds004849@1.0.0](https://openneuro.org/datasets/ds004849/versions/1.0.0) | [ds004850@1.0.0](https://openneuro.org/datasets/ds004850/versions/1.0.0) | 1 | 1 |
| [ds004849@1.0.0](https://openneuro.org/datasets/ds004849/versions/1.0.0) | [ds004852@1.0.0](https://openneuro.org/datasets/ds004852/versions/1.0.0) | 1 | 1 |
| [ds004849@1.0.0](https://openneuro.org/datasets/ds004849/versions/1.0.0) | [ds004853@1.0.0](https://openneuro.org/datasets/ds004853/versions/1.0.0) | 1 | 1 |
| [ds004849@1.0.0](https://openneuro.org/datasets/ds004849/versions/1.0.0) | [ds004854@1.0.0](https://openneuro.org/datasets/ds004854/versions/1.0.0) | 1 | 1 |
| [ds004849@1.0.0](https://openneuro.org/datasets/ds004849/versions/1.0.0) | [ds004855@1.0.0](https://openneuro.org/datasets/ds004855/versions/1.0.0) | 1 | 1 |
| [ds004850@1.0.0](https://openneuro.org/datasets/ds004850/versions/1.0.0) | [ds004852@1.0.0](https://openneuro.org/datasets/ds004852/versions/1.0.0) | 1 | 1 |
| [ds004850@1.0.0](https://openneuro.org/datasets/ds004850/versions/1.0.0) | [ds004853@1.0.0](https://openneuro.org/datasets/ds004853/versions/1.0.0) | 1 | 1 |
| [ds004850@1.0.0](https://openneuro.org/datasets/ds004850/versions/1.0.0) | [ds004854@1.0.0](https://openneuro.org/datasets/ds004854/versions/1.0.0) | 1 | 1 |
| [ds004850@1.0.0](https://openneuro.org/datasets/ds004850/versions/1.0.0) | [ds004855@1.0.0](https://openneuro.org/datasets/ds004855/versions/1.0.0) | 1 | 1 |
| [ds004852@1.0.0](https://openneuro.org/datasets/ds004852/versions/1.0.0) | [ds004853@1.0.0](https://openneuro.org/datasets/ds004853/versions/1.0.0) | 1 | 1 |
| [ds004852@1.0.0](https://openneuro.org/datasets/ds004852/versions/1.0.0) | [ds004854@1.0.0](https://openneuro.org/datasets/ds004854/versions/1.0.0) | 1 | 1 |
| [ds004852@1.0.0](https://openneuro.org/datasets/ds004852/versions/1.0.0) | [ds004855@1.0.0](https://openneuro.org/datasets/ds004855/versions/1.0.0) | 1 | 1 |
| [ds004853@1.0.0](https://openneuro.org/datasets/ds004853/versions/1.0.0) | [ds004854@1.0.0](https://openneuro.org/datasets/ds004854/versions/1.0.0) | 1 | 1 |
| [ds004853@1.0.0](https://openneuro.org/datasets/ds004853/versions/1.0.0) | [ds004855@1.0.0](https://openneuro.org/datasets/ds004855/versions/1.0.0) | 1 | 1 |
| [ds004854@1.0.0](https://openneuro.org/datasets/ds004854/versions/1.0.0) | [ds004855@1.0.0](https://openneuro.org/datasets/ds004855/versions/1.0.0) | 1 | 1 |
| [ds005872@1.0.0](https://openneuro.org/datasets/ds005872/versions/1.0.0) | [ds007338@1.0.0](https://openneuro.org/datasets/ds007338/versions/1.0.0) | 1 | 1 |
| [ds004582@1.0.0](https://openneuro.org/datasets/ds004582/versions/1.0.0) | [ds004587@1.0.0](https://openneuro.org/datasets/ds004587/versions/1.0.0) | 1 | 0 |
| [ds004661@1.1.0](https://openneuro.org/datasets/ds004661/versions/1.1.0) | [ds004849@1.0.0](https://openneuro.org/datasets/ds004849/versions/1.0.0) | 1 | 0 |
| [ds004661@1.1.0](https://openneuro.org/datasets/ds004661/versions/1.1.0) | [ds004850@1.0.0](https://openneuro.org/datasets/ds004850/versions/1.0.0) | 1 | 0 |
| [ds004661@1.1.0](https://openneuro.org/datasets/ds004661/versions/1.1.0) | [ds004852@1.0.0](https://openneuro.org/datasets/ds004852/versions/1.0.0) | 1 | 0 |
| [ds004661@1.1.0](https://openneuro.org/datasets/ds004661/versions/1.1.0) | [ds004853@1.0.0](https://openneuro.org/datasets/ds004853/versions/1.0.0) | 1 | 0 |
| [ds004661@1.1.0](https://openneuro.org/datasets/ds004661/versions/1.1.0) | [ds004854@1.0.0](https://openneuro.org/datasets/ds004854/versions/1.0.0) | 1 | 0 |
| [ds004661@1.1.0](https://openneuro.org/datasets/ds004661/versions/1.1.0) | [ds004855@1.0.0](https://openneuro.org/datasets/ds004855/versions/1.0.0) | 1 | 0 |

## 6. 规模口径

- 目录索引被试数合计 **27,486**（487/488 套有值）；从主文件 `sub-` 反推的 **27,278** 是各固定版本内部去重后相加。都不是跨数据集去重后的独立人数，也不等于参与全部模态的人数。
- 显式 `(sub-, ses-)` 在各套内去重后合计 **22,879**；含 `run-` 实体的 EEG 主文件 **35,193** 个。都不是实测会话/实验次数。
- 主文件格式：`.set` 48,586；`.edf` 27,833；`.vhdr` 22,375；`.bdf` 4,862。
- `RecordingDuration` 正数时长：非声明 derivative 的连续记录中 80,970/86,158 有值（94.0%）；声明合计 **22,981.2 小时**。对缺失不补值；没有验证中断、丢包、有效时长、病理标签或质量。
- 目录文件大小可加总的主记录 103,500/103,656，主文件加同名已列配套合计 **30,076,129,599,896 B**（30.076 TB，十进制）。不是整个快照容量、去重体积或下载/解包空间。BrainVision 缺同名配套的 156 条，未读 `.vhdr`/`.set` 验正文指针或可加载性。
- 非标准格式范围内 EEG 条目 **0**，在规定主路径以外的标准格式 EEG 条目 **5,245**，单列且未并入主文件形态/时长。

## 7. 关键样例与边界

- `ds003458@1.1.0`：目录标签不能排除附加生理。侧车写 EOG/ECG/EMG，通道表类型/单位不足，说明文件又提醒 EKG 标签可能对应肌电；不按已确认三路生理采集计。
- `ds003768@1.0.13`：作者文档描述同时 EEG/fMRI，提及 EOG/ECG；采集描述 5000 Hz 和发布 EEG 侧车 250 Hz 分属不同证据。没有任务级样本同步或同步残差实测。
- `ds005540`：94 个 `eeg/*_physio.json` 的 `StartTime` 全部为 2023–2024 年 Unix Epoch 绝对秒数（1,692,357,967–1,721,627,846），而 EEG JSON 无对应绝对时间锚点；故 20 条唯一实体匹配保守降级为 `eeg-name-match-only`（非有效相对时间映射），72 条匹配 `run-01`/`run-02` 标 `ambiguous`，2 条（`sub-01` 无 EEG）标 `no-eeg-match`。
- `ds005873@1.1.0`（SeizeIT2）：除 EEG 外独立目录含 `ecg`（2,804）、`emg`（2,804）、`motion`/`mov`（2,551）；124 个共有 `sub-/ses-` 与 2,804 个同名 `run-` 仍仅作命名级证据，未验样本级同步。`ds003838@1.0.6` 另含 `ecg`（166 `.set`）与 `eyetrack`/`pupil`（84 `.tsv`）；`ds004022@1.0.0` 另含 `fnirs`（21 `.mat`）；`ds007554@1.0.0` 另含 `nirs`（519）与 `beh/` 下 `ECG/EMG/biodex/pushbutton`（781 `physio`）；`ds008892@1.0.0` 的 `nirs`（10）与 EEG 零共有被试。`ds007353@1.1.1` 为 `ses-eeg` vs `ses-meg`（27 共有被试、0 共有会话）。
- `ds007181@1.0.1`：T1w 与 EEG/PSG 同套、部分同被试；任务和采集关系仍需证据，不算同步。

- `ds004514@1.1.2` README 第 2 行：作者明确称 12 名参与者 EEG 与 fNIRS 同时记录。`ds006945@1.2.1` README.md 第 5 行：MRI 在 9 次 EEG 相关实验之后进行。两者都可能有相同被试标签，只有前者有共同采集的作者声明。
- `ds005688@1.0.1` README.txt 第 29、32 行是小鼠 ECoG；`ds006366@1.0.1` README.md 第 26 行记 128 Hz 降采样和 4 秒分段；`ds004784@1.0.4` README 第 1–5 行是导电头部体模。相反，`ds006921@1.1.1` README.md 第 1、3 行的 `phantom` 指幻肢痛患者，不是体模。
- `ds005982@1.0.0` README 第 4 行记同时 EEG-fMRI 且去过脉冲伪迹；不能把根目录看起来是 BIDS raw 当未处理的证据。
判据来源：[BIDS EEG](https://bids-specification.readthedocs.io/en/stable/modality-specific-files/electroencephalography.html) · [BIDS 生理记录](https://bids-specification.readthedocs.io/en/stable/modality-specific-files/physiological-recordings.html) · [BIDS 继承](https://bids-specification.readthedocs.io/en/stable/common-principles.html#the-inheritance-principle) · [OpenNeuro 版本与发布说明](https://docs.openneuro.org/user_guide.html)。

## 8. 全部 488 套固定版本

`C/E/D/?` 为连续/等长段/非等长段/未判定主文件数；`表/侧/冲/仅/未知` 为有类型表证据/仅有侧车附加证据/冲突/仅列 EEG 状态/未判定。其他列为认可的非 EEG 文件路径方向，`beh` 不是生理波形。文档标签是复核入口，不是筛除判决。
`时/名/歧/无` 为有时间映射/仅名称对应/歧义/无 EEG 对应的独立 physio 文件数，不是对应 EEG 条数。

| 固定快照 | 名称 | EEG 路径被试 | EEG主文件 | 互斥版本分组 | C/E/D/? | 表/侧/冲/仅/未知 | 时/名/歧/无 | 其他文件方向 | 文档复核 | 目录许可 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [ds001785@1.1.1](https://openneuro.org/datasets/ds001785/versions/1.1.1) | Evidence accumulation relates to perceptual consciousness and monitoring | 18 | 54 | 全数连续 | 54/0/0/0 | 0/0/54/0/0 | 0/0/0/0 | ieeg | 处理 | CC0 |
| [ds001787@1.1.1](https://openneuro.org/datasets/ds001787/versions/1.1.1) | EEG meditation study | 24 | 40 | 全数连续 | 40/0/0/0 | 40/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds001810@1.1.0](https://openneuro.org/datasets/ds001810/versions/1.1.0) | EEG study of the attentional blink; before, during, and after transcranial Direct Current Stimulation (tDCS) | 47 | 263 | 形态均未判定 | 0/0/0/263 | 0/0/263/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds001849@1.0.2](https://openneuro.org/datasets/ds001849/versions/1.0.2) | RS_TMSEEG_Data | 20 | 120 | 全数连续 | 120/0/0/0 | 0/0/0/120/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds001971@1.1.1](https://openneuro.org/datasets/ds001971/versions/1.1.1) | Audiocue walking study | 20 | 273 | 全数连续 | 273/0/0/0 | 273/0/0/0/0 | 0/0/0/0 | — | — | Creative commons |
| [ds002034@1.0.3](https://openneuro.org/datasets/ds002034/versions/1.0.3) | Real-time EEG feedback on alpha power lateralization leads to behavioral improvements in a covert attention task | 14 | 167 | 全数连续 | 167/0/0/0 | 0/0/0/0/167 | 0/0/0/0 | — | — | CC0 |
| [ds002094@1.0.0](https://openneuro.org/datasets/ds002094/versions/1.0.0) | Single-pulse open-loop TMS-EEG dataset | 20 | 43 | 形态均未判定 | 0/0/0/43 | 0/0/0/0/43 | 0/0/0/0 | — | — | CC0 |
| [ds002158@1.0.2](https://openneuro.org/datasets/ds002158/versions/1.0.2) | Disentangling the origins of confidence in speeded perceptual judgments through multimodal imaging | 20 | 117 | 形态均未判定 | 0/0/0/117 | 0/0/0/0/117 | 0/0/0/0 | mri | 处理 | CC0 |
| [ds002181@1.0.0](https://openneuro.org/datasets/ds002181/versions/1.0.0) | CRYPTO and PROVIDE EEG Baseline Data | 226 | 226 | 形态均未判定 | 0/0/0/226 | 0/0/0/0/226 | 0/0/0/0 | — | — | CC0 |
| [ds002218@2.0.0](https://openneuro.org/datasets/ds002218/versions/2.0.0) | Auditory and Visual Rhythm Omission EEG | 18 | 18 | 全数连续 | 18/0/0/0 | 0/0/0/0/18 | 0/0/0/0 | — | — | CC0 |
| [ds002336@2.0.2](https://openneuro.org/datasets/ds002336/versions/2.0.2) | A multi-modal human neuroimaging dataset for data integration: simultaneous EEG and fMRI acquisition during a motor imagery neurofeedback task: XP1 | 10 | 54 | 形态均未判定 | 0/0/0/54 | 0/0/0/0/54 | 0/0/0/0 | mri | 处理/时间关系 | CC0 |
| [ds002338@2.0.2](https://openneuro.org/datasets/ds002338/versions/2.0.2) | A multi-modal human neuroimaging dataset for data integration: simultaneous EEG and fMRI acquisition during a motor imagery neurofeedback task: XP2 | 17 | 85 | 形态均未判定 | 0/0/0/85 | 0/0/0/0/85 | 0/0/0/0 | mri | 处理/时间关系 | CC0 |
| [ds002578@1.1.0](https://openneuro.org/datasets/ds002578/versions/1.1.0) | Visual Oddball Task (256 channels) | 2 | 2 | 全数连续 | 2/0/0/0 | 0/0/0/0/2 | 0/0/0/0 | mri | — | CC0 |
| [ds002680@1.2.0](https://openneuro.org/datasets/ds002680/versions/1.2.0) | Go-nogo categorization and detection task | 14 | 350 | 全数连续 | 350/0/0/0 | 0/0/0/0/350 | 0/0/0/0 | — | — | CC0 |
| [ds002691@1.1.0](https://openneuro.org/datasets/ds002691/versions/1.1.0) | Internal attention study | 20 | 20 | 全数连续 | 20/0/0/0 | 0/0/0/20/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds002718@1.1.0](https://openneuro.org/datasets/ds002718/versions/1.1.0) | Face processing EEG dataset for EEGLAB | 18 | 18 | 全数连续 | 18/0/0/0 | 0/0/18/0/0 | 0/0/0/0 | mri | 时间关系 | CC0 |
| [ds002720@1.0.1](https://openneuro.org/datasets/ds002720/versions/1.0.1) | A  dataset  recorded  during  development  of a  tempo-based  brain-computer  music  interface | 18 | 165 | 形态均未判定 | 0/0/0/165 | 0/0/0/165/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds002721@1.0.3](https://openneuro.org/datasets/ds002721/versions/1.0.3) | An EEG dataset recorded during affective music listening | 31 | 185 | 形态均未判定 | 0/0/0/185 | 0/0/0/185/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds002722@1.0.1](https://openneuro.org/datasets/ds002722/versions/1.0.1) | A dataset recorded during development of an affective brain-computer music interface: calibration session | 19 | 94 | 形态均未判定 | 0/0/0/94 | 94/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds002723@1.1.0](https://openneuro.org/datasets/ds002723/versions/1.1.0) | A dataset recorded during development of an affective brain-computer music interface: testing session | 8 | 44 | 形态均未判定 | 0/0/0/44 | 44/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds002724@1.0.1](https://openneuro.org/datasets/ds002724/versions/1.0.1) | A dataset recorded during development of an affective brain-computer music interface: training sessions | 10 | 96 | 形态均未判定 | 0/0/0/96 | 96/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds002725@1.0.0](https://openneuro.org/datasets/ds002725/versions/1.0.0) | A dataset recording joint EEG-fMRI during affective music listening  | 21 | 105 | 形态均未判定 | 0/0/0/105 | 0/0/105/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds002778@1.0.5](https://openneuro.org/datasets/ds002778/versions/1.0.5) | UC San Diego Resting State EEG Data from Patients with Parkinson's Disease | 31 | 46 | 全数连续 | 46/0/0/0 | 0/0/0/0/46 | 0/0/0/0 | beh | — | CC0 |
| [ds002791@1.0.0](https://openneuro.org/datasets/ds002791/versions/1.0.0) | DataSet1 | 23 | 92 | 形态均未判定 | 0/0/0/92 | 0/0/0/0/92 | 0/0/0/0 | — | — | CC0 |
| [ds002814@1.3.0](https://openneuro.org/datasets/ds002814/versions/1.3.0) | A Multimodal Neuroimaging Dataset to Study Spatiotemporal Dynamics of Visual Processing in Humans | 21 | 168 | 全数连续 | 168/0/0/0 | 0/168/0/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds002833@1.0.0](https://openneuro.org/datasets/ds002833/versions/1.0.0) | DataSet2 | 20 | 80 | 形态均未判定 | 0/0/0/80 | 0/0/0/0/80 | 0/0/0/0 | — | — | CC0 |
| [ds002893@2.0.0](https://openneuro.org/datasets/ds002893/versions/2.0.0) | Auditory-Visual Shift Study | 49 | 52 | 全数连续 | 52/0/0/0 | 52/0/0/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds003004@1.1.1](https://openneuro.org/datasets/ds003004/versions/1.1.1) | Imagined Emotion Study | 34 | 34 | 全数连续 | 34/0/0/0 | 0/0/0/1/33 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003039@1.0.2](https://openneuro.org/datasets/ds003039/versions/1.0.2) | free walking study | 19 | 19 | 全数连续 | 19/0/0/0 | 0/0/0/0/19 | 0/0/0/0 | — | — | CC0 |
| [ds003061@1.1.2](https://openneuro.org/datasets/ds003061/versions/1.1.2) | EEG data from an auditory oddball task | 13 | 39 | 全数连续 | 39/0/0/0 | 39/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003190@1.0.1](https://openneuro.org/datasets/ds003190/versions/1.0.1) | Assesment of the visual stimuli properties in P300 paradigm | 19 | 384 | 形态均未判定 | 0/0/0/384 | 0/0/0/0/384 | 0/0/0/0 | — | — | CC0 |
| [ds003194@1.0.4](https://openneuro.org/datasets/ds003194/versions/1.0.4) | Neuroepo multisession | 15 | 29 | 全数连续 | 29/0/0/0 | 4/0/0/25/0 | 0/0/0/0 | — | — | CC0 |
| [ds003195@1.0.4](https://openneuro.org/datasets/ds003195/versions/1.0.4) | Placebo Neuroepo multisession | 10 | 20 | 全数连续 | 20/0/0/0 | 0/0/0/20/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds003343@2.0.1](https://openneuro.org/datasets/ds003343/versions/2.0.1) | Disentangling the percepts of illusory movement and sensory stimulation during tendon vibration in the EEG | 20 | 59 | 形态均未判定 | 0/0/0/59 | 0/0/0/0/59 | 0/0/0/0 | — | — | CC0 |
| [ds003380@1.0.0](https://openneuro.org/datasets/ds003380/versions/1.0.0) | Corticothalamic communication under analgesia, sedation and gradual ischemia: a multimodal model of controlled gradual cerebral ischemia in pig | 1 | 1 | 形态均未判定 | 0/0/0/1 | 0/0/0/0/1 | 0/0/0/0 | — | — | CC0 |
| [ds003420@1.0.2](https://openneuro.org/datasets/ds003420/versions/1.0.2) | HD-EEGtask(Dataset 1) | 23 | 92 | 形态均未判定 | 0/0/0/92 | 0/0/0/92/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds003421@1.0.2](https://openneuro.org/datasets/ds003421/versions/1.0.2) | HD-EEGtask(Dataset 2) | 20 | 80 | 形态均未判定 | 0/0/0/80 | 0/0/0/80/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds003458@1.1.0](https://openneuro.org/datasets/ds003458/versions/1.1.0) | EEG: Three armed bandit gambling task | 23 | 23 | 全数连续 | 23/0/0/0 | 0/0/23/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003474@1.1.0](https://openneuro.org/datasets/ds003474/versions/1.1.0) | EEG: Probabilistic Selection and Depression | 122 | 122 | 全数连续 | 122/0/0/0 | 0/0/122/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003478@1.1.0](https://openneuro.org/datasets/ds003478/versions/1.1.0) | EEG: Depression rest | 122 | 243 | 全数连续 | 243/0/0/0 | 0/0/243/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003490@1.1.0](https://openneuro.org/datasets/ds003490/versions/1.1.0) | EEG: 3-Stim Auditory Oddball and Rest in Parkinson's | 50 | 75 | 全数连续 | 75/0/0/0 | 0/0/75/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003505@1.1.2](https://openneuro.org/datasets/ds003505/versions/1.1.2) | VEPCON: Source imaging of high-density visual evoked potentials with multi-scale brain parcellations and connectomes | 19 | 37 | 全数连续 | 37/0/0/0 | 0/0/0/37/0 | 0/0/0/0 | mri | 处理 | CC0 |
| [ds003506@1.1.0](https://openneuro.org/datasets/ds003506/versions/1.1.0) | EEG: Reinforcement Learning in Parkinson's | 56 | 84 | 全数连续 | 84/0/0/0 | 0/0/84/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003509@1.1.0](https://openneuro.org/datasets/ds003509/versions/1.1.0) | EEG: Simon Conflict in Parkinson's | 56 | 84 | 全数连续 | 84/0/0/0 | 0/0/84/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003516@1.1.3](https://openneuro.org/datasets/ds003516/versions/1.1.3) | EEG: Attended Speaker Paradigm (Own Name in Ignored Stream) | 25 | 25 | 全数连续 | 25/0/0/0 | 25/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003517@1.1.0](https://openneuro.org/datasets/ds003517/versions/1.1.0) | EEG: Continuous gameplay of an 8-bit style video game | 17 | 34 | 全数连续 | 34/0/0/0 | 0/0/34/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003518@1.1.0](https://openneuro.org/datasets/ds003518/versions/1.1.0) | EEG: Simon Conflict w/ Reinforcement + Cabergoline Challenge | 110 | 137 | 全数连续 | 137/0/0/0 | 0/0/137/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003519@1.1.0](https://openneuro.org/datasets/ds003519/versions/1.1.0) | EEG: Visual Working Memory + Cabergoline Challenge | 27 | 54 | 全数连续 | 54/0/0/0 | 0/0/54/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003522@1.1.0](https://openneuro.org/datasets/ds003522/versions/1.1.0) | EEG: Three-Stim Auditory Oddball and Rest in Acute and Chronic TBI | 96 | 200 | 全数连续 | 200/0/0/0 | 0/0/200/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003523@1.1.0](https://openneuro.org/datasets/ds003523/versions/1.1.0) | EEG: Visual Working Memory in Acute TBI | 91 | 221 | 全数连续 | 221/0/0/0 | 0/0/221/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003555@1.0.1](https://openneuro.org/datasets/ds003555/versions/1.0.1) | Dataset of EEG recordings of pediatric patients with epilepsy based on the 10-20 system  | 30 | 30 | 形态均未判定 | 0/0/0/30 | 0/0/0/0/30 | 0/0/0/0 | — | — | CC0 |
| [ds003570@1.0.0](https://openneuro.org/datasets/ds003570/versions/1.0.0) | EEG: Improvisation and Musical Structures | 40 | 40 | 全数连续 | 40/0/0/0 | 0/0/40/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003574@1.0.2](https://openneuro.org/datasets/ds003574/versions/1.0.2) | Reward biases spontaneous neural reactivation during sleep | 18 | 18 | 全数连续 | 18/0/0/0 | 0/0/18/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds003602@1.0.1](https://openneuro.org/datasets/ds003602/versions/1.0.1) | Childhood Sexual Abuse and problem drinking in women: Neurobehavioral mechanisms | 118 | 699 | 全数连续 | 699/0/0/0 | 0/0/699/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003620@1.1.1](https://openneuro.org/datasets/ds003620/versions/1.1.1) | Runabout: A mobile EEG study of auditory oddball processing in laboratory and real-world conditions | 44 | 56 | 有连续，余下未判定 | 55/0/0/1 | 0/0/55/0/1 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003626@2.1.2](https://openneuro.org/datasets/ds003626/versions/2.1.2) | Inner Speech | 10 | 30 | 形态均未判定 | 0/0/0/30 | 0/0/0/0/30 | 0/0/0/0 | — | — | CC0 |
| [ds003638@1.0.0](https://openneuro.org/datasets/ds003638/versions/1.0.0) | EEG: Electrophysiological biomarkers of behavioral dimensions  from cross-species paradigms | 57 | 57 | 全数连续 | 57/0/0/0 | 0/0/0/0/57 | 0/0/0/0 | — | — | CC0 |
| [ds003645@2.1.0](https://openneuro.org/datasets/ds003645/versions/2.1.0) | Face processing MEEG dataset with HED annotation | 18 | 108 | 全数连续 | 108/0/0/0 | 108/0/0/0/0 | 0/0/0/0 | meg, mri | 时间关系 | CC0 |
| [ds003655@1.0.2](https://openneuro.org/datasets/ds003655/versions/1.0.2) | VerbalWorkingMemory | 156 | 156 | 全数连续 | 156/0/0/0 | 156/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003670@1.1.0](https://openneuro.org/datasets/ds003670/versions/1.1.0) | Dataset of Concurrent EEG, ECG, and Behavior with Multiple Doses of transcranial Electrical Stimulation - BIDS | 25 | 62 | 全数连续 | 62/0/0/0 | 0/0/62/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003690@1.0.0](https://openneuro.org/datasets/ds003690/versions/1.0.0) | EEG, ECG and pupil data from young and older adults: rest and auditory cued reaction time tasks | 75 | 375 | 全数连续 | 375/0/0/0 | 375/0/0/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds003702@1.0.2](https://openneuro.org/datasets/ds003702/versions/1.0.2) | Social Memory cuing | 47 | 47 | 全数连续 | 47/0/0/0 | 0/0/47/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003710@1.0.2](https://openneuro.org/datasets/ds003710/versions/1.0.2) | APPLESEED Example Dataset | 13 | 48 | 连续与分段均有声明 | 46/0/2/0 | 0/0/0/48/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds003739@1.0.3](https://openneuro.org/datasets/ds003739/versions/1.0.3) | Perturbed beam-walking task | 30 | 120 | 全数连续 | 120/0/0/0 | 120/0/0/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds003751@1.0.6](https://openneuro.org/datasets/ds003751/versions/1.0.6) | Dataset on Emotion with Naturalistic Stimuli (DENS) | 40 | 40 | 形态均未判定 | 0/0/0/40 | 0/0/0/0/40 | 0/0/0/0 | beh | — | CC0 |
| [ds003753@1.1.0](https://openneuro.org/datasets/ds003753/versions/1.1.0) | EEG: Probabilistic Learning with Affective Feedback: Exp #2 | 25 | 25 | 全数连续 | 25/0/0/0 | 0/0/25/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003766@2.0.3](https://openneuro.org/datasets/ds003766/versions/2.0.3) | A resource for assessing dynamic binary choices in the adult brain using EEG and mouse-tracking | 31 | 124 | 全数非等长/中断分段 | 0/0/124/0 | 0/0/0/124/0 | 0/0/0/0 | beh | 处理 | CC0 |
| [ds003768@1.0.13](https://openneuro.org/datasets/ds003768/versions/1.0.13) | Simultaneous EEG and fMRI signals during sleep from humans | 33 | 255 | 全数连续 | 255/0/0/0 | 0/255/0/0/0 | 0/0/0/0 | mri | 时间关系 | CC0 |
| [ds003774@1.0.2](https://openneuro.org/datasets/ds003774/versions/1.0.2) | Music Listening- Genre EEG dataset (MUSIN-G) | 20 | 240 | 全数连续 | 240/0/0/0 | 0/0/0/240/0 | 0/0/0/0 | — | — | CC0 |
| [ds003775@1.2.1](https://openneuro.org/datasets/ds003775/versions/1.2.1) | SRM Resting-state EEG | 111 | 153 | 全数连续 | 153/0/0/0 | 0/0/0/153/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003800@1.0.0](https://openneuro.org/datasets/ds003800/versions/1.0.0) | Auditory Gamma Entrainment | 13 | 24 | 全数连续 | 24/0/0/0 | 0/0/13/0/11 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003801@1.0.0](https://openneuro.org/datasets/ds003801/versions/1.0.0) | Neural Tracking to go | 20 | 20 | 全数连续 | 20/0/0/0 | 0/0/0/20/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds003805@1.0.0](https://openneuro.org/datasets/ds003805/versions/1.0.0) | Multisensory Gamma Entrainment | 1 | 1 | 全数等长分段 | 0/1/0/0 | 0/0/1/0/0 | 0/0/0/0 | — | 处理/物种/时间关系 | CC0 |
| [ds003810@2.0.2](https://openneuro.org/datasets/ds003810/versions/2.0.2) | Motor Imagery vs Rest - Low-Cost EEG System | 10 | 50 | 全数连续 | 50/0/0/0 | 0/0/0/50/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds003822@1.1.0](https://openneuro.org/datasets/ds003822/versions/1.1.0) | EEG: Probabilistic Learning with Affective Feedback: Exp #1 | 25 | 25 | 全数连续 | 25/0/0/0 | 0/0/25/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003825@1.2.0](https://openneuro.org/datasets/ds003825/versions/1.2.0) | Human electroencephalography recordings from 50 subjects for 22,248 images from 1,854 object concepts | 50 | 50 | 形态均未判定 | 0/0/0/50 | 0/0/0/0/50 | 0/0/0/0 | — | — | CC0 |
| [ds003838@1.0.6](https://openneuro.org/datasets/ds003838/versions/1.0.6) | EEG, pupillometry, ECG and photoplethysmography, and behavioral data in the digit span task and rest | 65 | 130 | 全数连续 | 130/0/0/0 | 0/0/0/130/0 | 0/0/0/0 | beh, ecg, eyetrack | — | CC0 |
| [ds003846@2.0.2](https://openneuro.org/datasets/ds003846/versions/2.0.2) | Prediction Error | 19 | 50 | 形态均未判定 | 0/0/0/50 | 50/0/0/0/0 | 0/0/0/0 | motion | — | CC0 |
| [ds003885@1.0.8](https://openneuro.org/datasets/ds003885/versions/1.0.8) | Capacity for movement is an organisational principle in object representations: EEG data from Experiment 1 | 24 | 24 | 全数连续 | 24/0/0/0 | 0/0/0/0/24 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003887@1.2.3](https://openneuro.org/datasets/ds003887/versions/1.2.3) | Capacity for movement is an organisational principle in object representations: EEG data from Experiment 2 | 24 | 24 | 全数连续 | 24/0/0/0 | 0/0/0/0/24 | 0/0/0/0 | — | 处理 | CC0 |
| [ds003944@1.0.1](https://openneuro.org/datasets/ds003944/versions/1.0.1) | EEG: First Episode Psychosis vs. Control Resting Task 1 | 82 | 82 | 全数连续 | 82/0/0/0 | 82/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003947@1.0.1](https://openneuro.org/datasets/ds003947/versions/1.0.1) | EEG: First Episode Psychosis vs. Control Resting Task 2 | 61 | 61 | 全数连续 | 61/0/0/0 | 61/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds003969@1.0.0](https://openneuro.org/datasets/ds003969/versions/1.0.0) | Meditation vs thinking task | 98 | 392 | 全数连续 | 392/0/0/0 | 294/0/0/0/98 | 0/0/0/0 | — | — | CC0 |
| [ds003987@1.0.0](https://openneuro.org/datasets/ds003987/versions/1.0.0) | EEG: Amphetamine trials 5CCPT and Probabilistic Learning | 23 | 69 | 全数连续 | 69/0/0/0 | 0/0/69/0/0 | 0/0/0/0 | — | 处理/物种 | CC0 |
| [ds004000@1.0.0](https://openneuro.org/datasets/ds004000/versions/1.0.0) | Fribourg Ultimatum Game in Schizophrenia Study | 43 | 86 | 全数连续 | 86/0/0/0 | 0/86/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004010@1.0.0](https://openneuro.org/datasets/ds004010/versions/1.0.0) | MAVIS | 24 | 24 | 全数连续 | 24/0/0/0 | 0/0/0/24/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 时间关系 | CC0 |
| [ds004015@1.0.2](https://openneuro.org/datasets/ds004015/versions/1.0.2) | Attended speaker paradigm (cEEGrid data) | 36 | 36 | 全数连续 | 36/0/0/0 | 0/0/0/36/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004017@1.0.3](https://openneuro.org/datasets/ds004017/versions/1.0.3) | Embodied Learning for Literacy EEG | 21 | 63 | 形态均未判定 | 0/0/0/63 | 0/0/0/0/63 | 0/0/0/0 | — | — | CC0 |
| [ds004018@2.0.0](https://openneuro.org/datasets/ds004018/versions/2.0.0) | EEG recordings for 200 object images presented in RSVP sequences at 5Hz or 20Hz | 16 | 32 | 形态均未判定 | 0/0/0/32 | 0/0/0/0/32 | 0/0/0/0 | — | — | CC0 |
| [ds004019@1.0.0](https://openneuro.org/datasets/ds004019/versions/1.0.0) | Effect of obesity on arithmetic processing in preteens with high and low math skills. An event-related potentials study | 62 | 62 | 全数连续 | 62/0/0/0 | 0/0/62/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004022@1.0.0](https://openneuro.org/datasets/ds004022/versions/1.0.0) | Multimodal EEG and fNIRS Biosignal Acquisition during Motor Imagery Tasks in Patients with Orthopedic Impairment | 7 | 21 | 全数连续 | 21/0/0/0 | 0/0/0/0/21 | 0/0/0/0 | nirs | — | CC0 |
| [ds004024@1.0.1](https://openneuro.org/datasets/ds004024/versions/1.0.1) | TMS-EEG-MRI-fMRI-DWI data on paired associative stimulation and connectivity (Shirley Ryan AbilityLab, Chicago, IL) | 13 | 497 | 全数连续 | 497/0/0/0 | 497/0/0/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds004033@1.0.0](https://openneuro.org/datasets/ds004033/versions/1.0.0) | Electrode walking study | 18 | 36 | 全数连续 | 36/0/0/0 | 0/0/0/0/36 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds004040@1.0.0](https://openneuro.org/datasets/ds004040/versions/1.0.0) | Trance channeling EEG study | 13 | 26 | 全数连续 | 26/0/0/0 | 0/0/26/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004043@1.1.0](https://openneuro.org/datasets/ds004043/versions/1.1.0) | The time-course of feature-based attention effects dissociated from temporal expectation and target-related processes | 20 | 20 | 形态均未判定 | 0/0/0/20 | 0/0/0/0/20 | 0/0/0/0 | — | — | CC0 |
| [ds004067@1.0.1](https://openneuro.org/datasets/ds004067/versions/1.0.1) | Moral conviction and metacognitive ability shape multiple stages of information processing | 80 | 84 | 形态均未判定 | 0/0/0/84 | 0/0/0/0/84 | 0/0/0/0 | — | — | CC0 |
| [ds004075@1.0.0](https://openneuro.org/datasets/ds004075/versions/1.0.0) | what_are_we_talking_about | 29 | 116 | 形态均未判定 | 0/0/0/116 | 0/0/0/0/116 | 0/0/0/0 | — | — | CC0 |
| [ds004105@1.0.0](https://openneuro.org/datasets/ds004105/versions/1.0.0) | BCIT Auditory Cueing | 17 | 34 | 形态均未判定 | 0/0/0/34 | 34/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004106@1.0.0](https://openneuro.org/datasets/ds004106/versions/1.0.0) | BCIT Advanced Guard Duty | 27 | 29 | 形态均未判定 | 0/0/0/29 | 29/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004117@1.0.1](https://openneuro.org/datasets/ds004117/versions/1.0.1) | Sternberg Working Memory | 23 | 85 | 全数连续 | 85/0/0/0 | 85/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004118@1.0.1](https://openneuro.org/datasets/ds004118/versions/1.0.1) | BCIT Calibration Driving | 156 | 247 | 形态均未判定 | 0/0/0/247 | 247/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004119@1.0.0](https://openneuro.org/datasets/ds004119/versions/1.0.0) | BCIT Basic Guard Duty | 21 | 22 | 形态均未判定 | 0/0/0/22 | 22/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004120@1.0.0](https://openneuro.org/datasets/ds004120/versions/1.0.0) | BCIT Baseline Driving | 109 | 131 | 形态均未判定 | 0/0/0/131 | 131/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004121@1.0.0](https://openneuro.org/datasets/ds004121/versions/1.0.0) | BCIT Mind Wandering | 21 | 60 | 形态均未判定 | 0/0/0/60 | 60/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004122@1.0.0](https://openneuro.org/datasets/ds004122/versions/1.0.0) | BCIT Speed Control | 32 | 63 | 形态均未判定 | 0/0/0/63 | 63/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004123@1.0.0](https://openneuro.org/datasets/ds004123/versions/1.0.0) | BCIT Traffic Complexity | 29 | 30 | 形态均未判定 | 0/0/0/30 | 30/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004147@1.0.2](https://openneuro.org/datasets/ds004147/versions/1.0.2) | Average Task Value | 12 | 12 | 全数连续 | 12/0/0/0 | 0/0/0/12/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds004148@1.0.1](https://openneuro.org/datasets/ds004148/versions/1.0.1) | A test-retest resting and cognitive state EEG dataset | 60 | 900 | 形态均未判定 | 0/0/0/900 | 0/0/201/699/0 | 0/0/0/0 | — | — | CC0 |
| [ds004151@1.0.0](https://openneuro.org/datasets/ds004151/versions/1.0.0) | Effect of obesity on inhibitory control in preadolescents during stop-signal  task. An event-related potentials study | 57 | 57 | 全数连续 | 57/0/0/0 | 0/0/0/0/57 | 0/0/0/0 | — | — | CC0 |
| [ds004152@1.1.2](https://openneuro.org/datasets/ds004152/versions/1.1.2) | Drum Trainer | 21 | 21 | 全数连续 | 21/0/0/0 | 0/0/0/21/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds004166@1.0.0](https://openneuro.org/datasets/ds004166/versions/1.0.0) | Effects of Forward and Backward Span Trainings on Working Memory: Evidence from a Randomized, Controlled Trial | 71 | 213 | 形态均未判定 | 0/0/0/213 | 0/0/0/0/213 | 0/0/0/0 | — | — | CC0 |
| [ds004196@2.0.2](https://openneuro.org/datasets/ds004196/versions/2.0.2) | Bimodal dataset on Inner speech | 4 | 4 | 全数连续 | 4/0/0/0 | 0/0/4/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds004200@1.0.1](https://openneuro.org/datasets/ds004200/versions/1.0.1) | Temporal Scaling | 20 | 20 | 全数连续 | 20/0/0/0 | 0/0/20/0/0 | 0/0/0/0 | beh | — | CC0 |
| [ds004252@1.1.0](https://openneuro.org/datasets/ds004252/versions/1.1.0) | Rotation-tolerant representations elucidate the time course of high-level object processing | 16 | 16 | 形态均未判定 | 0/0/0/16 | 0/0/0/0/16 | 0/0/0/0 | — | — | CC0 |
| [ds004256@1.0.5](https://openneuro.org/datasets/ds004256/versions/1.0.5) |  Encoding of Sound Source Elevation in Human Cortex | 53 | 53 | 全数连续 | 53/0/0/0 | 0/0/0/53/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds004262@1.0.0](https://openneuro.org/datasets/ds004262/versions/1.0.0) | Continuous Feedback Processing | 21 | 21 | 全数连续 | 21/0/0/0 | 0/0/0/21/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds004264@1.1.0](https://openneuro.org/datasets/ds004264/versions/1.1.0) | Steer the Ship | 21 | 21 | 全数连续 | 21/0/0/0 | 0/0/0/21/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds004279@1.1.2](https://openneuro.org/datasets/ds004279/versions/1.1.2) | Large Spanish EEG  | 56 | 60 | 全数连续 | 60/0/0/0 | 60/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004284@1.0.0](https://openneuro.org/datasets/ds004284/versions/1.0.0) | eeg-neuroforecasting | 18 | 18 | 全数连续 | 18/0/0/0 | 0/0/0/18/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004295@1.0.0](https://openneuro.org/datasets/ds004295/versions/1.0.0) | Reward gain and punishment avoidance reversal learning | 26 | 26 | 全数连续 | 26/0/0/0 | 0/0/26/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004306@1.0.2](https://openneuro.org/datasets/ds004306/versions/1.0.2) | EEG Semantic Imagination and Perception Dataset | 12 | 15 | 全数连续 | 15/0/0/0 | 15/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds004315@1.0.0](https://openneuro.org/datasets/ds004315/versions/1.0.0) | Mood Manipulation and PST, Experiment 1 | 50 | 50 | 全数连续 | 50/0/0/0 | 0/0/50/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004317@1.0.3](https://openneuro.org/datasets/ds004317/versions/1.0.3) | Mood Manipulation and PST, Experiment 2 | 50 | 50 | 全数连续 | 50/0/0/0 | 0/0/50/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004324@1.0.0](https://openneuro.org/datasets/ds004324/versions/1.0.0) | ToonFaces | 26 | 26 | 全数连续 | 26/0/0/0 | 26/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004347@1.0.0](https://openneuro.org/datasets/ds004347/versions/1.0.0) | Symmetry perception and affective responses: a combined EEG/EMG study | 24 | 24 | 全数连续 | 24/0/0/0 | 24/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004348@1.0.5](https://openneuro.org/datasets/ds004348/versions/1.0.5) | Ear-EEG Sleep Monitoring 2017 (EESM17) | 9 | 18 | 形态均未判定 | 0/0/0/18 | 0/0/0/0/18 | 0/0/0/0 | — | — | CC0 |
| [ds004350@2.0.0](https://openneuro.org/datasets/ds004350/versions/2.0.0) | Executive Functionning Study for Assessing the Effect of Neurofeedback | 24 | 240 | 全数连续 | 240/0/0/0 | 0/0/0/240/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds004356@2.2.1](https://openneuro.org/datasets/ds004356/versions/2.2.1) | Subcortical responses to music and speech are alike while cortical responses diverge | 22 | 24 | 全数连续 | 24/0/0/0 | 0/0/0/24/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004357@1.0.1](https://openneuro.org/datasets/ds004357/versions/1.0.1) | Features-EEG | 16 | 16 | 形态均未判定 | 0/0/0/16 | 0/0/0/0/16 | 0/0/0/0 | — | — | CC0 |
| [ds004362@1.0.1](https://openneuro.org/datasets/ds004362/versions/1.0.1) | EEG Motor Movement/Imagery Dataset | 109 | 1,526 | 全数连续 | 1,526/0/0/0 | 0/0/0/1,526/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004367@1.0.2](https://openneuro.org/datasets/ds004367/versions/1.0.2) | Meta-rdk: Raw EEG data | 40 | 40 | 全数连续 | 40/0/0/0 | 0/0/40/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004368@1.0.2](https://openneuro.org/datasets/ds004368/versions/1.0.2) | Meta-rdk: Preprocessed EEG data | 39 | 40 | 全数等长分段 | 0/40/0/0 | 0/0/40/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds004369@1.0.1](https://openneuro.org/datasets/ds004369/versions/1.0.1) | Blink-Pause-Relation (Competing Speaker Paradigm) | 41 | 41 | 全数连续 | 41/0/0/0 | 0/0/41/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004381@1.0.2](https://openneuro.org/datasets/ds004381/versions/1.0.2) | Intraoperative EEG dataset during medianus-tibialis stimulation with 8 different rates | 18 | 437 | 全数连续 | 437/0/0/0 | 0/0/0/437/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds004388@1.0.0](https://openneuro.org/datasets/ds004388/versions/1.0.0) | Somatosensory evoked potentials in the human spinal cord to mixed nerve stimulation | 40 | 399 | 全数连续 | 399/0/0/0 | 0/0/399/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds004389@1.0.0](https://openneuro.org/datasets/ds004389/versions/1.0.0) | Somatosensory evoked potentials in the human spinal cord to mixed and sensory nerve stimulation | 26 | 260 | 全数连续 | 260/0/0/0 | 0/0/260/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds004395@2.0.0](https://openneuro.org/datasets/ds004395/versions/2.0.0) | Penn Electrophysiology of Encoding and Retrieval Study (PEERS) | 364 | 6,483 | 全数连续 | 6,483/0/0/0 | 6,445/0/0/0/38 | 0/0/0/0 | beh | — | CC0 |
| [ds004408@1.0.8](https://openneuro.org/datasets/ds004408/versions/1.0.8) | EEG responses to continuous naturalistic speech  | 19 | 380 | 全数连续 | 380/0/0/0 | 0/0/0/380/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004444@1.0.1](https://openneuro.org/datasets/ds004444/versions/1.0.1) | The BMI-HDEEG dataset 1 | 30 | 465 | 全数连续 | 465/0/0/0 | 0/0/0/465/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004446@1.0.1](https://openneuro.org/datasets/ds004446/versions/1.0.1) | The BMI-HDEEG dataset 2 | 30 | 237 | 全数连续 | 237/0/0/0 | 0/0/0/237/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004447@1.0.1](https://openneuro.org/datasets/ds004447/versions/1.0.1) | The BMI-HDEEG dataset 3 | 22 | 418 | 全数连续 | 418/0/0/0 | 0/0/3/415/0 | 0/0/0/0 | — | — | CC0 |
| [ds004448@1.0.2](https://openneuro.org/datasets/ds004448/versions/1.0.2) | The BMI-HDEEG dataset 4 | 56 | 280 | 全数连续 | 280/0/0/0 | 0/0/0/280/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004460@1.1.0](https://openneuro.org/datasets/ds004460/versions/1.1.0) | EEG and motion capture data set for a full-body/joystick rotation task | 20 | 40 | 形态均未判定 | 0/0/0/40 | 0/0/0/40/0 | 0/0/0/0 | motion | — | CC0 |
| [ds004475@1.0.3](https://openneuro.org/datasets/ds004475/versions/1.0.3) | Mobile EEG split-belt walking study | 30 | 30 | 全数连续 | 30/0/0/0 | 30/0/0/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds004477@1.0.2](https://openneuro.org/datasets/ds004477/versions/1.0.2) | PES - Pandemic Emergency Scenario | 9 | 9 | 全数连续 | 9/0/0/0 | 0/0/0/0/9 | 0/0/0/0 | — | — | CC0 |
| [ds004502@1.0.1](https://openneuro.org/datasets/ds004502/versions/1.0.1) | Anticipatory differences between Attention and Expectation | 48 | 48 | 形态均未判定 | 0/0/0/48 | 0/0/0/44/4 | 0/0/0/0 | — | — | CC0 |
| [ds004504@1.0.9](https://openneuro.org/datasets/ds004504/versions/1.0.9) | A dataset of EEG recordings from: Alzheimer's disease, Frontotemporal dementia and Healthy subjects | 88 | 88 | 全数连续 | 88/0/0/0 | 0/0/0/88/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds004505@1.0.4](https://openneuro.org/datasets/ds004505/versions/1.0.4) | Real World Table Tennis | 25 | 25 | 全数连续 | 25/0/0/0 | 25/0/0/0/0 | 0/0/0/0 | mri, video | — | CC0 |
| [ds004511@1.0.2](https://openneuro.org/datasets/ds004511/versions/1.0.2) | Deception_data | 45 | 134 | 全数连续 | 134/0/0/0 | 0/0/0/134/0 | 0/0/0/136 | beh | — | CC0 |
| [ds004514@1.1.2](https://openneuro.org/datasets/ds004514/versions/1.1.2) | Simultaneous EEG and fNIRS recordings for semantic decoding of imagined animals and tools | 12 | 12 | 形态均未判定 | 0/0/0/12 | 12/0/0/0/0 | 0/0/0/0 | nirs | 时间关系 | CC0 |
| [ds004515@1.0.0](https://openneuro.org/datasets/ds004515/versions/1.0.0) | EEG: Alcohol imagery reinforcement learning task with light and heavy drinker participants | 54 | 54 | 全数连续 | 54/0/0/0 | 0/0/54/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004517@1.0.2](https://openneuro.org/datasets/ds004517/versions/1.0.2) | EEG recordings for semantic decoding of imagined animals and tools during auditory imagery task | 7 | 7 | 形态均未判定 | 0/0/0/7 | 7/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004519@1.0.1](https://openneuro.org/datasets/ds004519/versions/1.0.1) | Internal selective attention is delayed by competition between endogenous and exogenous factors | 40 | 40 | 全数等长分段 | 0/40/0/0 | 0/0/0/40/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds004520@1.0.1](https://openneuro.org/datasets/ds004520/versions/1.0.1) | Changes in behavioral priority influence the accessibility of working memory content - Experiment 2  | 33 | 33 | 全数等长分段 | 0/33/0/0 | 0/0/0/33/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds004521@1.0.1](https://openneuro.org/datasets/ds004521/versions/1.0.1) | Changes in behavioral priority influence the accessibility of working memory content - Experiment 1 | 34 | 34 | 全数等长分段 | 0/34/0/0 | 0/0/0/34/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds004532@1.2.0](https://openneuro.org/datasets/ds004532/versions/1.2.0) | EEG: Probabilistic Selection Task (PST) + PST with Cabergoline Challenge | 110 | 137 | 全数连续 | 137/0/0/0 | 0/0/137/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004541@1.0.0](https://openneuro.org/datasets/ds004541/versions/1.0.0) | Multimodal EEG-fNIRS data from patients undergoing general anesthesia | 8 | 9 | 全数连续 | 9/0/0/0 | 0/0/0/0/9 | 0/0/0/0 | nirs | — | CC0 |
| [ds004554@1.0.4](https://openneuro.org/datasets/ds004554/versions/1.0.4) | Forced Picture Naming Task | 16 | 16 | 全数等长分段 | 0/16/0/0 | 0/0/16/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds004561@1.0.0](https://openneuro.org/datasets/ds004561/versions/1.0.0) | Illusion of Agency over Electrically-Actuated Movements | 23 | 23 | 全数连续 | 23/0/0/0 | 23/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004563@1.0.1](https://openneuro.org/datasets/ds004563/versions/1.0.1) | Vicarious touch: overlapping neural patterns between seeing and feeling touch | 40 | 119 | 全数连续 | 119/0/0/0 | 0/0/0/0/119 | 0/0/0/0 | — | — | CC0 |
| [ds004572@1.3.2](https://openneuro.org/datasets/ds004572/versions/1.3.2) | The effects of sham hypnosis techniques | 52 | 516 | 全数连续 | 516/0/0/0 | 516/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004574@1.0.0](https://openneuro.org/datasets/ds004574/versions/1.0.0) | Cross-modal Oddball Task. | 146 | 146 | 全数连续 | 146/0/0/0 | 0/0/146/0/0 | 0/0/0/0 | beh | — | CC0 |
| [ds004577@1.0.1](https://openneuro.org/datasets/ds004577/versions/1.0.1) | Dataset containing resting EEG for a sample of 103 normal infants in the first year of life | 103 | 130 | 全数连续 | 130/0/0/0 | 0/0/0/130/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004579@1.0.0](https://openneuro.org/datasets/ds004579/versions/1.0.0) | Interval Timing Task | 139 | 139 | 全数连续 | 139/0/0/0 | 0/0/139/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004580@1.0.0](https://openneuro.org/datasets/ds004580/versions/1.0.0) | Simon-conflict Task. | 147 | 147 | 全数连续 | 147/0/0/0 | 0/0/147/0/0 | 0/0/0/0 | beh | — | CC0 |
| [ds004582@1.0.0](https://openneuro.org/datasets/ds004582/versions/1.0.0) | FakeFaceEmo_data | 73 | 73 | 全数连续 | 73/0/0/0 | 73/0/0/0/0 | 0/0/0/73 | beh | — | CC0 |
| [ds004584@1.0.0](https://openneuro.org/datasets/ds004584/versions/1.0.0) | Rest eyes open | 149 | 149 | 全数连续 | 149/0/0/0 | 0/0/149/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004587@1.0.0](https://openneuro.org/datasets/ds004587/versions/1.0.0) | IllusionGameEEG_data | 103 | 114 | 全数连续 | 114/0/0/0 | 114/0/0/0/0 | 0/0/0/202 | beh | — | CC0 |
| [ds004588@1.2.0](https://openneuro.org/datasets/ds004588/versions/1.2.0) | Neuma | 42 | 42 | 全数连续 | 42/0/0/0 | 0/0/0/42/0 | 0/0/0/0 | eyetrack | 处理 | CC0 |
| [ds004595@1.0.0](https://openneuro.org/datasets/ds004595/versions/1.0.0) | EEG: RL Task (3-Armed Bandit) with alcohol cues in hazardous drinkers and ctls | 53 | 53 | 全数连续 | 53/0/0/0 | 0/0/53/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004598@1.0.0](https://openneuro.org/datasets/ds004598/versions/1.0.0) | LFP during linear track in 6-month old TgF344-AD rats | 9 | 20 | 形态均未判定 | 0/0/0/20 | 20/0/0/0/0 | 0/0/0/0 | — | 物种 | CC0 |
| [ds004602@1.0.3](https://openneuro.org/datasets/ds004602/versions/1.0.3) | Registered Replication Report of ERN/Pe Psychometrics | 182 | 545 | 全数连续 | 545/0/0/0 | 0/0/0/545/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004603@1.1.0](https://openneuro.org/datasets/ds004603/versions/1.1.0) | Visual Attribute-Specific Contextual Trajectory Paradigm | 37 | 37 | 全数连续 | 37/0/0/0 | 0/0/0/0/37 | 0/0/0/0 | beh | — | CC0 |
| [ds004621@1.0.4](https://openneuro.org/datasets/ds004621/versions/1.0.4) | The Nencki-Symfonia EEG/ERP dataset | 42 | 167 | 形态均未判定 | 0/0/0/167 | 0/0/0/0/167 | 0/0/0/0 | — | — | CC0 |
| [ds004625@1.0.2](https://openneuro.org/datasets/ds004625/versions/1.0.2) | Mind in Motion Young Adults Walking Over Uneven Terrain | 32 | 543 | 全数连续 | 543/0/0/0 | 543/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004626@1.0.2](https://openneuro.org/datasets/ds004626/versions/1.0.2) | Can we dissociate hypervigilance to social threats from altered perceptual decision-making processes in lonely individuals? An exploration with Drift Diffusion Modelling and event-related potentials. | 52 | 52 | 全数连续 | 52/0/0/0 | 0/0/52/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004635@3.1.0](https://openneuro.org/datasets/ds004635/versions/3.1.0) | Gaffrey Lab Infant Microstates Reliability | 48 | 48 | 有连续，余下未判定 | 47/0/0/1 | 0/0/0/47/1 | 0/0/0/0 | — | — | CC0 |
| [ds004657@1.0.3](https://openneuro.org/datasets/ds004657/versions/1.0.3) | Driving with Autonomous Aids | 24 | 119 | 全数连续 | 119/0/0/0 | 0/0/0/0/119 | 0/0/0/0 | — | — | CC0 |
| [ds004660@1.0.2](https://openneuro.org/datasets/ds004660/versions/1.0.2) | TNO | 21 | 42 | 全数连续 | 42/0/0/0 | 0/0/0/0/42 | 0/0/0/0 | — | — | CC0 |
| [ds004661@1.1.0](https://openneuro.org/datasets/ds004661/versions/1.1.0) | ANDI | 17 | 17 | 全数连续 | 17/0/0/0 | 0/0/17/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004706@1.0.0](https://openneuro.org/datasets/ds004706/versions/1.0.0) | Spatial memory and non-invasive closed-loop stimulus timing | 34 | 298 | 全数连续 | 298/0/0/0 | 298/0/0/0/0 | 0/0/0/0 | beh | — | CC0 |
| [ds004718@1.1.2](https://openneuro.org/datasets/ds004718/versions/1.1.2) | Le Petit Prince Hong Kong: Naturalistic fMRI and EEG dataset from older Cantonese speakers | 51 | 51 | 全数连续 | 51/0/0/0 | 0/0/0/0/51 | 0/0/0/0 | mri | 处理/时间关系 | CC0 |
| [ds004745@1.0.1](https://openneuro.org/datasets/ds004745/versions/1.0.1) | 8-Channel SSVEP EEG Dataset with Artifact Trials | 6 | 6 | 全数连续 | 6/0/0/0 | 0/0/6/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004752@1.0.1](https://openneuro.org/datasets/ds004752/versions/1.0.1) | Dataset of intracranial EEG, scalp EEG and beamforming sources from epilepsy patients performing a verbal working memory task | 15 | 68 | 全数等长分段 | 0/68/0/0 | 0/0/0/68/0 | 0/0/0/0 | ieeg | 时间关系 | CC0 |
| [ds004771@1.0.0](https://openneuro.org/datasets/ds004771/versions/1.0.0) | EEG/ERP data from a Python Reading Task | 61 | 61 | 全数等长分段 | 0/61/0/0 | 0/0/61/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004784@1.0.4](https://openneuro.org/datasets/ds004784/versions/1.0.4) | Phantom EEG Dataset with Motion, Muscle, and Eye Artifacts and Example Scripts | 1 | 6 | 全数连续 | 6/0/0/0 | 6/0/0/0/0 | 0/0/0/0 | — | 模拟/体模/时间关系 | CC0 |
| [ds004785@1.0.1](https://openneuro.org/datasets/ds004785/versions/1.0.1) | EEG data for paper titled - Precise cortical contributions to feedback sensorimotor control during reactive balance | 17 | 17 | 全数等长分段 | 0/17/0/0 | 0/0/17/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004796@1.1.0](https://openneuro.org/datasets/ds004796/versions/1.1.0) | A Polish Electroencephalography, Alzheimer’s Risk-genes, Lifestyle and Neuroimaging (PEARL-Neuro) Database | 79 | 235 | 形态均未判定 | 0/0/0/235 | 0/0/0/0/235 | 0/0/0/0 | mri | — | CC0 |
| [ds004802@1.0.0](https://openneuro.org/datasets/ds004802/versions/1.0.0) | Pilot data for Loneliness in the Brain: Distinguishing Between Hypersensitivity and Hyperalertness | 38 | 38 | 形态均未判定 | 0/0/0/38 | 0/38/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004816@1.0.1](https://openneuro.org/datasets/ds004816/versions/1.0.1) | EEG-attention-rsvp-exp1 | 20 | 20 | 形态均未判定 | 0/0/0/20 | 0/0/0/0/20 | 0/0/0/0 | — | — | CC0 |
| [ds004817@1.0.1](https://openneuro.org/datasets/ds004817/versions/1.0.1) | EEG-attention-rsvp-exp2 | 20 | 20 | 形态均未判定 | 0/0/0/20 | 0/0/0/0/20 | 0/0/0/0 | — | — | CC0 |
| [ds004840@1.0.1](https://openneuro.org/datasets/ds004840/versions/1.0.1) | Dataset of electrophysiological signals (EEG, ECG, EMG) during Music therapy with adult burn patients in the Intensive Care Unit. | 9 | 51 | 全数连续 | 51/0/0/0 | 0/48/0/0/3 | 0/0/0/0 | — | — | CC0 |
| [ds004841@1.0.1](https://openneuro.org/datasets/ds004841/versions/1.0.1) | TX14 | 20 | 147 | 全数连续 | 147/0/0/0 | 0/0/0/0/147 | 0/0/0/0 | — | — | CC0 |
| [ds004842@1.0.0](https://openneuro.org/datasets/ds004842/versions/1.0.0) | TX15 | 14 | 102 | 全数连续 | 102/0/0/0 | 0/0/0/0/102 | 0/0/0/0 | — | — | CC0 |
| [ds004843@1.0.0](https://openneuro.org/datasets/ds004843/versions/1.0.0) | T16 | 14 | 92 | 全数连续 | 92/0/0/0 | 0/0/0/0/92 | 0/0/0/0 | — | — | CC0 |
| [ds004844@1.0.0](https://openneuro.org/datasets/ds004844/versions/1.0.0) | T22 | 17 | 68 | 全数连续 | 68/0/0/0 | 0/0/0/0/68 | 0/0/0/0 | — | — | CC0 |
| [ds004849@1.0.0](https://openneuro.org/datasets/ds004849/versions/1.0.0) | STRONG | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/1/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004850@1.0.0](https://openneuro.org/datasets/ds004850/versions/1.0.0) | ODE | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/1/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004851@2.1.0](https://openneuro.org/datasets/ds004851/versions/2.1.0) | HID | 66 | 66 | 全数连续 | 66/0/0/0 | 0/0/0/0/66 | 0/0/0/0 | eyetrack, motion | — | CC0 |
| [ds004852@1.0.0](https://openneuro.org/datasets/ds004852/versions/1.0.0) | InsurgentCivilian | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/1/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004853@1.0.0](https://openneuro.org/datasets/ds004853/versions/1.0.0) | TX17 | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/1/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004854@1.0.0](https://openneuro.org/datasets/ds004854/versions/1.0.0) | TX18 | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/1/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004855@1.0.0](https://openneuro.org/datasets/ds004855/versions/1.0.0) | FT | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/1/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004860@1.0.0](https://openneuro.org/datasets/ds004860/versions/1.0.0) | Investigating the cognitive conflict triggered by moral judgment of accidental harm : an event-related potentials study | 31 | 31 | 全数连续 | 31/0/0/0 | 0/31/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004883@1.0.1](https://openneuro.org/datasets/ds004883/versions/1.0.1) | Registered Report of ERN During Three Versions of a Flanker Task | 172 | 515 | 全数连续 | 515/0/0/0 | 0/0/0/515/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds004902@1.0.8](https://openneuro.org/datasets/ds004902/versions/1.0.8) | A Resting-state EEG Dataset for Sleep Deprivation | 71 | 218 | 全数连续 | 218/0/0/0 | 0/0/0/218/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds004917@1.0.1](https://openneuro.org/datasets/ds004917/versions/1.0.1) | Probability Decision-making Task with ambiguity | 24 | 24 | 形态均未判定 | 0/0/0/24 | 0/0/0/0/24 | 0/0/0/0 | mri | — | CC0 |
| [ds004940@1.0.1](https://openneuro.org/datasets/ds004940/versions/1.0.1) | Neurophysiological measures of covert semantic processing in neurotypical adolescents actively ignoring spoken sentence inputs: A high-density event-related potential (ERP) study. | 22 | 48 | 全数连续 | 48/0/0/0 | 0/0/48/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds004942@1.0.0](https://openneuro.org/datasets/ds004942/versions/1.0.0) | SpatialMemory | 62 | 62 | 全数连续 | 62/0/0/0 | 0/0/62/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds004951@1.0.0](https://openneuro.org/datasets/ds004951/versions/1.0.0) | Braille letters - EEG | 11 | 23 | 全数连续 | 23/0/0/0 | 13/0/0/10/0 | 0/0/0/0 | — | — | CC0 |
| [ds004952@1.2.2](https://openneuro.org/datasets/ds004952/versions/1.2.2) | ChineseEEG: A Chinese Linguistic Corpora EEG Dataset for Semantic Alignment and Neural Decoding | 10 | 245 | 全数连续 | 245/0/0/0 | 0/0/0/245/0 | 0/0/0/0 | — | 处理/时间关系 | CC0 |
| [ds004980@1.0.0](https://openneuro.org/datasets/ds004980/versions/1.0.0) | EEG data set for a architectural affordances task | 17 | 17 | 形态均未判定 | 0/0/0/17 | 0/0/0/0/17 | 0/0/0/0 | — | — | CC0 |
| [ds004995@1.0.2](https://openneuro.org/datasets/ds004995/versions/1.0.2) | The Time-Course of Food Representation in the Human Brain | 20 | 20 | 形态均未判定 | 0/0/0/20 | 0/0/0/0/20 | 0/0/0/0 | — | — | CC0 |
| [ds005021@1.2.1](https://openneuro.org/datasets/ds005021/versions/1.2.1) | Tilt Illusion by Phase | 36 | 36 | 全数连续 | 36/0/0/0 | 0/36/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005028@1.0.0](https://openneuro.org/datasets/ds005028/versions/1.0.0) | Comparing P300 Flashing paradigms in online typing with language models | 11 | 105 | 形态均未判定 | 0/0/0/105 | 0/0/0/0/105 | 0/0/0/0 | — | — | CC0 |
| [ds005034@1.0.1](https://openneuro.org/datasets/ds005034/versions/1.0.1) | The effect of theta tACS on working memory | 25 | 100 | 全数连续 | 100/0/0/0 | 0/0/0/100/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005048@1.0.1](https://openneuro.org/datasets/ds005048/versions/1.0.1) | 40Hz Auditory Entrainment | 35 | 35 | 全数连续 | 35/0/0/0 | 0/0/0/0/35 | 0/0/0/0 | — | 处理/时间关系 | CC0 |
| [ds005079@2.0.0](https://openneuro.org/datasets/ds005079/versions/2.0.0) | The Effects of Directed Therapeutic Intent on Live and Damaged Cells | 1 | 60 | 全数连续 | 60/0/0/0 | 0/0/60/0/0 | 0/0/0/0 | beh | — | CC0 |
| [ds005087@1.0.1](https://openneuro.org/datasets/ds005087/versions/1.0.1) | rapid-hemifield-object-eeg | 20 | 60 | 形态均未判定 | 0/0/0/60 | 0/0/0/0/60 | 0/0/0/0 | — | — | CC0 |
| [ds005089@1.0.1](https://openneuro.org/datasets/ds005089/versions/1.0.1) | Proactive selective attention across competition contexts | 36 | 36 | 形态均未判定 | 0/0/0/36 | 0/0/0/36/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005095@1.0.2](https://openneuro.org/datasets/ds005095/versions/1.0.2) | STERNBERG DIFFICULT | 48 | 48 | 全数连续 | 48/0/0/0 | 0/0/0/48/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005106@1.5.0](https://openneuro.org/datasets/ds005106/versions/1.5.0) | 200 Objects Infants EEG | 42 | 42 | 形态均未判定 | 0/0/0/42 | 0/0/0/0/42 | 0/0/0/0 | — | — | CC0 |
| [ds005113@1.0.0](https://openneuro.org/datasets/ds005113/versions/1.0.0) | EEG: Flankers with varying luminance | 21 | 21 | 全数连续 | 21/0/0/0 | 0/0/21/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005114@1.0.0](https://openneuro.org/datasets/ds005114/versions/1.0.0) | EEG: DPX Cog Ctl Task in Acute Mild TBI | 91 | 223 | 全数连续 | 223/0/0/0 | 0/0/223/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005121@1.0.2](https://openneuro.org/datasets/ds005121/versions/1.0.2) | Siefert2024 | 34 | 39 | 形态均未判定 | 0/0/0/39 | 39/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005127@2.0.3](https://openneuro.org/datasets/ds005127/versions/2.0.3) | AMRI 16-N-0031 sleep1 | 16 | 234 | 全数连续 | 234/0/0/0 | 0/234/0/0/0 | 0/0/0/0 | biopac, mri, video | 处理 | CC0 |
| [ds005131@1.0.1](https://openneuro.org/datasets/ds005131/versions/1.0.1) | Evoked responses to elevated sounds | 58 | 63 | 全数连续 | 63/0/0/0 | 0/0/0/63/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds005170@1.1.2](https://openneuro.org/datasets/ds005170/versions/1.1.2) | Chisco | 5 | 225 | 形态均未判定 | 0/0/0/225 | 0/0/0/0/225 | 0/0/0/0 | — | 处理 | CC0 |
| [ds005178@1.0.0](https://openneuro.org/datasets/ds005178/versions/1.0.0) | Ear-EEG Sleep Monitoring 2023 (EESM23) | 10 | 140 | 形态均未判定 | 0/0/0/140 | 20/0/0/0/120 | 0/0/0/0 | — | — | CC0 |
| [ds005185@1.0.2](https://openneuro.org/datasets/ds005185/versions/1.0.2) | Ear-EEG Sleep Monitoring 2019 (EESM19) | 20 | 356 | 形态均未判定 | 0/0/0/356 | 200/0/156/0/0 | 0/0/0/192 | beh | — | CC0 |
| [ds005189@1.0.2](https://openneuro.org/datasets/ds005189/versions/1.0.2) | Search Superiority Recollection Familiarity | 30 | 30 | 形态均未判定 | 0/0/0/30 | 0/30/0/0/0 | 0/0/0/0 | beh, eyetrack | 处理 | CC0 |
| [ds005207@1.0.0](https://openneuro.org/datasets/ds005207/versions/1.0.0) | Surrey cEEGrid sleep data set | 20 | 39 | 形态均未判定 | 0/0/0/39 | 20/0/0/0/19 | 0/0/0/0 | — | — | CC0 |
| [ds005262@1.0.1](https://openneuro.org/datasets/ds005262/versions/1.0.1) | ArEEG: Arabic Inner Speech EEG dataset | 12 | 186 | 形态均未判定 | 0/0/0/186 | 0/0/0/0/186 | 0/0/0/0 | — | — | CC0 |
| [ds005273@1.0.0](https://openneuro.org/datasets/ds005273/versions/1.0.0) | Neural representation of consciously seen and unseen information | 33 | 33 | 全数连续 | 33/0/0/0 | 0/0/0/0/33 | 0/0/0/0 | — | — | CC0 |
| [ds005274@1.0.0](https://openneuro.org/datasets/ds005274/versions/1.0.0) | UV_EEG | 22 | 22 | 形态均未判定 | 0/0/0/22 | 0/0/0/22/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005280@1.0.0](https://openneuro.org/datasets/ds005280/versions/1.0.0) | 223 By BP | 223 | 669 | 全数连续 | 669/0/0/0 | 0/0/15/654/0 | 0/0/0/0 | — | — | CC0 |
| [ds005284@1.0.0](https://openneuro.org/datasets/ds005284/versions/1.0.0) | 26 By Biosemi | 26 | 26 | 全数连续 | 26/0/0/0 | 0/0/0/26/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005285@1.0.0](https://openneuro.org/datasets/ds005285/versions/1.0.0) | 29 By ANT | 29 | 116 | 全数连续 | 116/0/0/0 | 0/0/0/116/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005286@1.0.0](https://openneuro.org/datasets/ds005286/versions/1.0.0) | 30 By ANT | 30 | 30 | 全数连续 | 30/0/0/0 | 0/0/2/28/0 | 0/0/0/0 | — | — | CC0 |
| [ds005289@1.0.0](https://openneuro.org/datasets/ds005289/versions/1.0.0) | 39 By BP | 39 | 195 | 全数连续 | 195/0/0/0 | 0/0/0/195/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005291@1.0.0](https://openneuro.org/datasets/ds005291/versions/1.0.0) | 65 By ANT | 65 | 65 | 全数连续 | 65/0/0/0 | 0/0/0/65/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005292@1.0.0](https://openneuro.org/datasets/ds005292/versions/1.0.0) | 142 by Biosemi | 142 | 426 | 全数连续 | 426/0/0/0 | 0/0/24/402/0 | 0/0/0/0 | — | — | CC0 |
| [ds005293@1.0.0](https://openneuro.org/datasets/ds005293/versions/1.0.0) | 95 By BP | 95 | 570 | 全数连续 | 570/0/0/0 | 0/0/570/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005296@1.0.1](https://openneuro.org/datasets/ds005296/versions/1.0.1) | Assessing sensitivity to semantic and syntactic information in deaf readers: An ERP study | 62 | 62 | 全数连续 | 62/0/0/0 | 0/0/0/0/62 | 0/0/0/0 | — | — | CC0 |
| [ds005305@1.0.1](https://openneuro.org/datasets/ds005305/versions/1.0.1) | EEG Resting-state Microstates Correlates of Executive Functions | 165 | 165 | 全数连续 | 165/0/0/0 | 0/0/0/165/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005307@1.0.1](https://openneuro.org/datasets/ds005307/versions/1.0.1) | Laser-evoked potentials in the human spinal cord and cortex | 7 | 73 | 全数连续 | 73/0/0/0 | 73/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005340@1.0.4](https://openneuro.org/datasets/ds005340/versions/1.0.4) | Fundamental frequency predominantly drives talker differences in auditory brainstem responses to continuous speech | 15 | 15 | 全数连续 | 15/0/0/0 | 0/0/0/15/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005342@1.0.3](https://openneuro.org/datasets/ds005342/versions/1.0.3) | EEG data offline and online during motor imagery for standing and sitting | 32 | 32 | 全数连续 | 32/0/0/0 | 0/0/0/32/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005343@1.0.0](https://openneuro.org/datasets/ds005343/versions/1.0.0) | Gaffrey Lab Infant Microstates and Attention | 43 | 43 | 全数连续 | 43/0/0/0 | 0/0/0/43/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005345@1.0.1](https://openneuro.org/datasets/ds005345/versions/1.0.1) | Le Petit Prince (LPP) Multi-talker: Naturalistic 7T fMRI and EEG Dataset | 26 | 26 | 全数连续 | 26/0/0/0 | 0/0/0/0/26 | 0/0/0/0 | mri | — | CC0 |
| [ds005363@1.0.0](https://openneuro.org/datasets/ds005363/versions/1.0.0) | Object recognition in healthy aging (ORHA) - EEG | 43 | 43 | 全数连续 | 43/0/0/0 | 0/0/0/43/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005383@1.0.0](https://openneuro.org/datasets/ds005383/versions/1.0.0) | TMNRED, A Chinese Language EEG Dataset for Fuzzy Semantic Target Identification in Natural Reading Environments | 30 | 240 | 全数连续 | 240/0/0/0 | 0/0/0/240/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds005385@1.0.3](https://openneuro.org/datasets/ds005385/versions/1.0.3) | Resting-state EEG data before and after cognitive activity across the adult lifespan and a 5-year follow-up | 608 | 3,264 | 全数连续 | 3,264/0/0/0 | 0/0/0/3,264/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds005397@1.0.4](https://openneuro.org/datasets/ds005397/versions/1.0.4) | Affordances of stairs | 26 | 26 | 形态均未判定 | 0/0/0/26 | 0/0/26/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005403@1.0.1](https://openneuro.org/datasets/ds005403/versions/1.0.1) | Delayed Auditory Feedback EEG/EGG | 32 | 32 | 全数连续 | 32/0/0/0 | 32/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds005406@1.0.0](https://openneuro.org/datasets/ds005406/versions/1.0.0) | EEG frequency tagging reveals the integration of dissimilar observed actions | 29 | 29 | 全数连续 | 29/0/0/0 | 0/0/0/0/29 | 0/0/0/0 | — | — | CC0 |
| [ds005408@1.0.1](https://openneuro.org/datasets/ds005408/versions/1.0.1) | The effect of speech masking on the human subcortical response to continuous speech | 25 | 29 | 全数连续 | 29/0/0/0 | 0/0/0/29/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 时间关系 | CC0 |
| [ds005410@1.0.1](https://openneuro.org/datasets/ds005410/versions/1.0.1) | Semantic_conditioning | 81 | 81 | 全数连续 | 81/0/0/0 | 0/0/0/81/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005416@1.0.1](https://openneuro.org/datasets/ds005416/versions/1.0.1) | Fatigue Characterization of EEG under Mixed Reality Stereo Vision | 23 | 23 | 全数连续 | 23/0/0/0 | 0/0/23/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005420@1.0.0](https://openneuro.org/datasets/ds005420/versions/1.0.0) | Resting state EEG with closed eyes and open eyes in females from 60 to 80 years old | 37 | 72 | 全数连续 | 72/0/0/0 | 0/0/0/72/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds005429@1.0.0](https://openneuro.org/datasets/ds005429/versions/1.0.0) | Auditory oddball comparison (Optimum-1, Learning-oddball, and the local–global paradigm) | 15 | 61 | 形态均未判定 | 0/0/0/61 | 0/0/0/0/61 | 0/0/0/0 | — | — | CC0 |
| [ds005473@1.0.0](https://openneuro.org/datasets/ds005473/versions/1.0.0) | 29 By BP | 29 | 58 | 全数连续 | 58/0/0/0 | 0/0/58/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005486@1.0.1](https://openneuro.org/datasets/ds005486/versions/1.0.1) | PREDICT | 159 | 445 | 形态均未判定 | 0/0/0/445 | 0/0/0/0/445 | 0/0/0/0 | — | — | CC0 |
| [ds005505@1.0.1](https://openneuro.org/datasets/ds005505/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 1 | 136 | 1,342 | 全数连续 | 1,342/0/0/0 | 0/0/0/1,342/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC-BY-SA 4.0 |
| [ds005506@1.0.1](https://openneuro.org/datasets/ds005506/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 2 | 150 | 1,405 | 全数连续 | 1,405/0/0/0 | 0/0/0/1,405/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC-BY-SA 4.0 |
| [ds005507@1.0.1](https://openneuro.org/datasets/ds005507/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 3 | 184 | 1,812 | 全数连续 | 1,812/0/0/0 | 0/0/0/265/1,547 | 0/0/0/0 | — | — | CC-BY-SA 4.0 |
| [ds005508@1.0.1](https://openneuro.org/datasets/ds005508/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 4 | 324 | 3,342 | 全数连续 | 3,342/0/0/0 | 0/0/0/3,342/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC-BY-SA 4.0 |
| [ds005509@1.0.1](https://openneuro.org/datasets/ds005509/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 5 | 330 | 3,326 | 全数连续 | 3,326/0/0/0 | 0/0/0/3,326/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC-BY-SA 4.0 |
| [ds005510@1.0.1](https://openneuro.org/datasets/ds005510/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 6 | 135 | 1,227 | 全数连续 | 1,227/0/0/0 | 0/0/0/1,227/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC-BY-SA 4.0 |
| [ds005512@1.0.1](https://openneuro.org/datasets/ds005512/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 8 | 257 | 2,320 | 全数连续 | 2,320/0/0/0 | 0/0/0/2,320/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC-BY-SA 4.0 |
| [ds005514@1.0.1](https://openneuro.org/datasets/ds005514/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 9 | 295 | 2,885 | 全数连续 | 2,885/0/0/0 | 0/0/0/2,885/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC-BY-SA 4.0 |
| [ds005515@1.0.1](https://openneuro.org/datasets/ds005515/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 10 | 533 | 2,516 | 全数连续 | 2,516/0/0/0 | 0/0/2,516/0/0 | 0/0/0/0 | — | — | CC-BY-SA 4.0 |
| [ds005516@1.0.1](https://openneuro.org/datasets/ds005516/versions/1.0.1) | Healthy Brain Network (HBN) EEG - Release 11 | 430 | 3,397 | 全数连续 | 3,397/0/0/0 | 0/0/3,397/0/0 | 0/0/0/0 | — | — | CC-BY-SA 4.0 |
| [ds005520@1.0.1](https://openneuro.org/datasets/ds005520/versions/1.0.1) | Research data supporting 'EEG recording during playing MOBA game' | 23 | 69 | 形态均未判定 | 0/0/0/69 | 0/0/69/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds005530@1.0.9](https://openneuro.org/datasets/ds005530/versions/1.0.9) | Depotentiation of emotional reactivity using TMR during REM sleep | 17 | 21 | 全数连续 | 21/0/0/0 | 0/0/0/0/21 | 0/0/0/17 | beh, mri | 处理 | CC0 |
| [ds005540@1.0.7](https://openneuro.org/datasets/ds005540/versions/1.0.7) | EmoEEG-MC: A Multi-Context Emotional EEG Dataset for Cross-Context Emotion Decoding | 59 | 103 | 全数连续 | 103/0/0/0 | 0/0/0/0/103 | 0/20/72/2 | beh | 处理 | CC0 |
| [ds005555@1.1.3](https://openneuro.org/datasets/ds005555/versions/1.1.3) | The Bitbrain Open Access Sleep (BOAS) dataset | 128 | 256 | 形态均未判定 | 0/0/0/256 | 0/0/0/16/240 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds005565@1.0.3](https://openneuro.org/datasets/ds005565/versions/1.0.3) | Neural associations between fingerspelling, print, and signs: An ERP priming study with deaf readers | 24 | 24 | 全数连续 | 24/0/0/0 | 0/0/0/0/24 | 0/0/0/0 | — | — | CC0 |
| [ds005571@1.0.1](https://openneuro.org/datasets/ds005571/versions/1.0.1) | Expectation of Conflict Stimuli  | 24 | 45 | 全数连续 | 45/0/0/0 | 0/0/45/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds005586@2.0.0](https://openneuro.org/datasets/ds005586/versions/2.0.0) | Electroencephalographic responses to the number of objects in partially occluded and uncovered scenes | 23 | 23 | 全数连续 | 23/0/0/0 | 0/0/0/0/23 | 0/0/0/0 | — | — | CC0 |
| [ds005594@1.0.3](https://openneuro.org/datasets/ds005594/versions/1.0.3) | Alphabetic Decision Task (Arial Light Font) | 16 | 16 | 全数连续 | 16/0/0/0 | 16/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005620@1.0.0](https://openneuro.org/datasets/ds005620/versions/1.0.0) | A repeated awakening study exploring the capacity of complexity measures to capture dreaming during propofol sedation | 21 | 202 | 全数连续 | 202/0/0/0 | 0/0/0/0/202 | 0/0/0/0 | — | — | CC0 |
| [ds005628@1.0.0](https://openneuro.org/datasets/ds005628/versions/1.0.0) | Dataset of Visual and Audiovisual Stimuli in Virtual Reality from the Edzna Archaeological Site | 102 | 306 | 全数连续 | 306/0/0/0 | 0/0/306/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds005642@1.0.1](https://openneuro.org/datasets/ds005642/versions/1.0.1) | illusory-face-eeg | 21 | 21 | 形态均未判定 | 0/0/0/21 | 0/21/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005648@1.0.3](https://openneuro.org/datasets/ds005648/versions/1.0.3) | Mapping object space dimensions: new insights from temporal dynamics | 21 | 21 | 全数连续 | 21/0/0/0 | 0/0/0/0/21 | 0/0/0/0 | — | — | CC0 |
| [ds005662@2.0.1](https://openneuro.org/datasets/ds005662/versions/2.0.1) | A comprehensive EEG dataset for investigating visual touch perception | 80 | 80 | 全数连续 | 80/0/0/0 | 0/0/0/0/80 | 0/0/0/0 | — | — | CC0 |
| [ds005672@1.0.0](https://openneuro.org/datasets/ds005672/versions/1.0.0) | PerceiveImagine | 3 | 3 | 全数连续 | 3/0/0/0 | 0/0/3/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005688@1.0.1](https://openneuro.org/datasets/ds005688/versions/1.0.1) | visStim | 20 | 89 | 有连续，余下未判定 | 3/0/0/86 | 0/86/0/0/3 | 0/0/0/0 | — | 物种/时间关系 | CC0 |
| [ds005692@1.0.0](https://openneuro.org/datasets/ds005692/versions/1.0.0) | SpinalExpect_NonInvasive | 30 | 59 | 全数连续 | 59/0/0/0 | 59/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005697@1.0.2](https://openneuro.org/datasets/ds005697/versions/1.0.2) | PerceiveImagine | 51 | 51 | 有连续，余下未判定 | 50/0/0/1 | 0/0/50/0/1 | 0/0/0/0 | — | — | CC0 |
| [ds005779@1.0.1](https://openneuro.org/datasets/ds005779/versions/1.0.1) | Real-time personalized brain state-dependent TMS in healthy adults  | 19 | 250 | 形态均未判定 | 0/0/0/250 | 0/0/0/1/249 | 0/0/0/0 | — | — | CC0 |
| [ds005795@1.0.0](https://openneuro.org/datasets/ds005795/versions/1.0.0) | MULTI-CLARID (Multimodal Category Learning and Resting-state Imaging Data) | 34 | 39 | 全数连续 | 39/0/0/0 | 0/0/0/0/39 | 0/0/0/71 | mri | 时间关系 | CC0 |
| [ds005811@1.0.9](https://openneuro.org/datasets/ds005811/versions/1.0.9) | NOD-EEG | 19 | 448 | 形态均未判定 | 0/0/0/448 | 448/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds005815@2.0.1](https://openneuro.org/datasets/ds005815/versions/2.0.1) | A Human EEG Dataset for Multisensory Perception and Mental Imagery | 20 | 103 | 全数连续 | 103/0/0/0 | 0/0/0/0/103 | 0/0/0/0 | — | — | CC0 |
| [ds005841@1.0.0](https://openneuro.org/datasets/ds005841/versions/1.0.0) | EEG Experiment measuring ERPs in VR | 48 | 288 | 形态均未判定 | 0/0/0/288 | 0/0/0/0/288 | 0/0/0/0 | — | — | CC0 |
| [ds005857@1.0.0](https://openneuro.org/datasets/ds005857/versions/1.0.0) | ltpDelayRepFRReadOnly | 29 | 110 | 全数连续 | 110/0/0/0 | 110/0/0/0/0 | 0/0/0/0 | beh | — | CC0 |
| [ds005863@2.0.0](https://openneuro.org/datasets/ds005863/versions/2.0.0) | Cognitive Electrophysiology in Socioeconomic Context in Adulthood | 127 | 357 | 全数连续 | 357/0/0/0 | 0/357/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds005866@1.0.1](https://openneuro.org/datasets/ds005866/versions/1.0.1) | Flankers-NEAR | 60 | 60 | 全数连续 | 60/0/0/0 | 0/0/0/0/60 | 0/0/0/0 | — | — | CC0 |
| [ds005868@1.0.1](https://openneuro.org/datasets/ds005868/versions/1.0.1) | Flankers-FAR | 48 | 48 | 全数连续 | 48/0/0/0 | 0/0/0/0/48 | 0/0/0/0 | — | — | CC0 |
| [ds005872@1.0.0](https://openneuro.org/datasets/ds005872/versions/1.0.0) | EEGEyeNet Dataset | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/0/1/0 | 1/0/0/0 | — | 时间关系 | CC0 |
| [ds005873@1.1.0](https://openneuro.org/datasets/ds005873/versions/1.1.0) | SeizeIT2 | 125 | 2,850 | 全数非等长/中断分段 | 0/0/2,850/0 | 0/0/0/0/2,850 | 0/0/0/0 | ecg, emg, motion | 时间关系 | CC0 |
| [ds005876@1.0.1](https://openneuro.org/datasets/ds005876/versions/1.0.1) | Song Familiarity | 29 | 29 | 全数连续 | 29/0/0/0 | 0/0/0/0/29 | 0/0/0/0 | beh | 时间关系 | CC0 |
| [ds005907@1.0.0](https://openneuro.org/datasets/ds005907/versions/1.0.0) | EEG: RL Task (3-Armed Bandit) with alcohol cues in hazardous drinkers and ctls | 53 | 53 | 明确声明 derivative | 53/0/0/0 | 0/0/0/0/53 | 0/0/0/0 | — | — | CC0 |
| [ds005932@1.0.0](https://openneuro.org/datasets/ds005932/versions/1.0.0) | PWIe | 29 | 29 | 全数连续 | 29/0/0/0 | 0/0/0/0/29 | 0/0/0/0 | — | — | CC0 |
| [ds005946@1.0.1](https://openneuro.org/datasets/ds005946/versions/1.0.1) | ERC_CoG PROMENADE - WP2 - MetaImagery (Metaphor and Mental Imagery) | 39 | 39 | 明确声明 derivative | 0/39/0/0 | 39/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds005960@1.0.0](https://openneuro.org/datasets/ds005960/versions/1.0.0) | General Info: inst-comp-eeg | 41 | 41 | 全数连续 | 41/0/0/0 | 0/0/41/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds005982@1.0.0](https://openneuro.org/datasets/ds005982/versions/1.0.0) | Synchronous EEG and fMRI dataset on inner speech | 3 | 5 | 全数连续 | 5/0/0/0 | 0/5/0/0/0 | 0/0/0/0 | mri | 处理/时间关系 | CC0 |
| [ds006018@1.2.2](https://openneuro.org/datasets/ds006018/versions/1.2.2) | Cognitive Electrophysiology in Socioeconomic Context in Adulthood: An EEG dataset | 127 | 357 | 形态均未判定 | 0/0/0/357 | 0/357/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006033@1.0.3](https://openneuro.org/datasets/ds006033/versions/1.0.3) | Synchronous EEG and fMRI dataset on inner speech | 3 | 5 | 全数连续 | 5/0/0/0 | 0/5/0/0/0 | 0/0/0/0 | mri | 处理/时间关系 | CC0 |
| [ds006036@1.1.0](https://openneuro.org/datasets/ds006036/versions/1.1.0) | A complementary dataset of open-eyes EEG recordings in a photo-stimulation setting from: Alzheimer's disease, Frontotemporal dementia and Healthy subjects | 88 | 88 | 全数连续 | 88/0/0/0 | 0/0/0/0/88 | 0/0/0/0 | — | 处理 | CC0 |
| [ds006040@1.0.2](https://openneuro.org/datasets/ds006040/versions/1.0.2) | Sustained Attention Task (gradCPT) Dataset using simultaneous EEG-fMRI and DTI | 28 | 392 | 形态均未判定 | 0/0/0/392 | 0/391/0/0/1 | 0/0/0/0 | beh, mri | 处理/时间关系 | CC0 |
| [ds006095@1.0.0](https://openneuro.org/datasets/ds006095/versions/1.0.0) | Mind in Motion Older Adults Walking Over Uneven Terrain | 71 | 1,182 | 全数连续 | 1,182/0/0/0 | 1,182/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006104@1.0.1](https://openneuro.org/datasets/ds006104/versions/1.0.1) | EEG dataset for speech decoding | 24 | 56 | 形态均未判定 | 0/0/0/56 | 0/0/0/0/56 | 0/0/0/0 | — | — | CC0 |
| [ds006110@1.2.2](https://openneuro.org/datasets/ds006110/versions/1.2.2) | PsiConnect | 0 | 0 | 范围内无主文件 | 0/0/0/0 | 0/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006126@1.0.0](https://openneuro.org/datasets/ds006126/versions/1.0.0) | TDCS Modulation of Visual Cortex in Motor Imagery | 5 | 90 | 全数连续 | 90/0/0/0 | 0/0/0/90/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds006142@1.0.2](https://openneuro.org/datasets/ds006142/versions/1.0.2) | Essex EEG Movie Memory dataset | 27 | 27 | 形态均未判定 | 0/0/0/27 | 0/0/0/27/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds006159@1.0.0](https://openneuro.org/datasets/ds006159/versions/1.0.0) | Implicit Learning EEG (BioSemi) | 61 | 61 | 全数连续 | 61/0/0/0 | 0/0/0/0/61 | 0/0/0/0 | beh | — | CC0 |
| [ds006171@1.0.0](https://openneuro.org/datasets/ds006171/versions/1.0.0) | EEG data during three near-threshold visual detection tasks: a no-cue task, a noninformative cue task (50% validity), and an informative cue task (100% validity) | 36 | 104 | 全数连续 | 104/0/0/0 | 0/0/104/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006222@1.0.1](https://openneuro.org/datasets/ds006222/versions/1.0.1) | MultisensoryFlickerHealthyYoungAdults_AllSubjectsRawData | 69 | 70 | 全数连续 | 70/0/0/0 | 0/0/0/0/70 | 0/0/0/0 | — | — | CC0 |
| [ds006260@1.0.1](https://openneuro.org/datasets/ds006260/versions/1.0.1) | Dataset of psychophysiological data from children with learning difficulties who strengthen reading and math skills through assistive technology | 76 | 366 | 全数连续 | 366/0/0/0 | 0/0/366/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006269@1.0.0](https://openneuro.org/datasets/ds006269/versions/1.0.0) | Tethered EEG Recordings in Syngap1 rats | 24 | 40 | 全数连续 | 40/0/0/0 | 0/40/0/0/0 | 0/0/0/0 | — | 物种 | CC0 |
| [ds006317@1.1.1](https://openneuro.org/datasets/ds006317/versions/1.1.1) | Chisco-2.0 | 2 | 64 | 全数连续 | 64/0/0/0 | 64/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006366@1.0.1](https://openneuro.org/datasets/ds006366/versions/1.0.1) | Mouse Sleep Staging Validation dataset (MSSV) | 92 | 148 | 形态均未判定 | 0/0/0/148 | 148/0/0/0/0 | 0/0/0/0 | — | 处理/物种 | CC0 |
| [ds006367@1.0.1](https://openneuro.org/datasets/ds006367/versions/1.0.1) | Memory Reactivation Levels Remain Unaffected by Anticipated Interference | 52 | 52 | 全数等长分段 | 0/52/0/0 | 0/0/52/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006370@1.0.1](https://openneuro.org/datasets/ds006370/versions/1.0.1) | Memory Reactivation Levels Remain Unaffected by Anticipated Interference Experiment 2 Dataset | 56 | 56 | 全数等长分段 | 0/56/0/0 | 0/0/56/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006374@1.0.0](https://openneuro.org/datasets/ds006374/versions/1.0.0) | Expectation effects on repetition suppression in nociception | 36 | 358 | 全数连续 | 358/0/0/0 | 358/0/0/0/0 | 705/0/0/0 | beh | — | CC0 |
| [ds006386@1.0.1](https://openneuro.org/datasets/ds006386/versions/1.0.1) | PhysioMotion_Artifact | 30 | 180 | 全数连续 | 180/0/0/0 | 0/0/0/180/0 | 0/0/0/0 | — | — | CC0 |
| [ds006394@1.0.5](https://openneuro.org/datasets/ds006394/versions/1.0.5) | Electrophysiological markers of surprise-induced failures of visual and auditory awareness | 33 | 60 | 全数连续 | 60/0/0/0 | 0/0/0/0/60 | 0/0/0/0 | beh | — | CC0 |
| [ds006434@1.2.0](https://openneuro.org/datasets/ds006434/versions/1.2.0) | The auditory brainstem response to natural speech is not affected by selective attention | 66 | 118 | 全数连续 | 118/0/0/0 | 0/0/0/118/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理/时间关系 | CC0 |
| [ds006437@1.1.0](https://openneuro.org/datasets/ds006437/versions/1.1.0) | LIGHT Hypnotherapy | 9 | 63 | 明确声明 derivative | 63/0/0/0 | 0/0/0/63/0 | 0/0/0/0 | — | — | CC0 |
| [ds006446@1.0.0](https://openneuro.org/datasets/ds006446/versions/1.0.0) | Cueing the future to reduce temporal discounting | 29 | 29 | 全数连续 | 29/0/0/0 | 0/0/0/0/29 | 0/0/0/0 | — | — | CC0 |
| [ds006465@2.0.0](https://openneuro.org/datasets/ds006465/versions/2.0.0) | 3M-CPSEED：An EEG-based Dataset for Chinese Pinyin Production in Overt, Silent-intended, and Imagined Speech | 20 | 80 | 全数连续 | 80/0/0/0 | 0/0/19/60/1 | 0/0/0/0 | — | 处理 | CC0 |
| [ds006466@1.0.1](https://openneuro.org/datasets/ds006466/versions/1.0.1) | HeartBEAM: Older Adult Resting State and Auditory Oddball Task EEG Data | 66 | 1,257 | 全数连续 | 1,257/0/0/0 | 0/0/0/1,257/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds006480@1.0.1](https://openneuro.org/datasets/ds006480/versions/1.0.1) | Young Adult Resting State and Auditory Oddball Task EEG Data | 68 | 68 | 全数连续 | 68/0/0/0 | 0/0/0/68/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds006525@1.0.0](https://openneuro.org/datasets/ds006525/versions/1.0.0) | Resting EEG | 34 | 34 | 形态均未判定 | 0/0/0/34 | 0/0/0/1/33 | 0/0/0/0 | mri | 处理 | CC0 |
| [ds006547@1.0.0](https://openneuro.org/datasets/ds006547/versions/1.0.0) | Visual EEG Study (BrainVision → BIDS) | 31 | 31 | 全数连续 | 31/0/0/0 | 0/0/0/0/31 | 0/0/0/0 | — | — | CC0 |
| [ds006554@1.0.0](https://openneuro.org/datasets/ds006554/versions/1.0.0) | Social Observation EEG raw data | 47 | 47 | 全数连续 | 47/0/0/0 | 0/0/47/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006563@1.0.0](https://openneuro.org/datasets/ds006563/versions/1.0.0) | Dimension-based attention modulates early visual processing | 12 | 12 | 全数连续 | 12/0/0/0 | 0/0/12/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds006576@1.0.5](https://openneuro.org/datasets/ds006576/versions/1.0.5) | The role of REM sleep in neural differentiation of memories in the hippocampus | 67 | 67 | 形态均未判定 | 0/0/0/67 | 67/0/0/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds006593@1.0.0](https://openneuro.org/datasets/ds006593/versions/1.0.0) | cBCI Matrix Multimodal Dataset | 21 | 21 | 全数连续 | 21/0/0/0 | 0/0/0/21/0 | 0/0/0/0 | eyetrack | — | CC0 |
| [ds006647@1.0.1](https://openneuro.org/datasets/ds006647/versions/1.0.1) | Poetry Assessment EEG Dataset 2 | 4 | 4 | 全数连续 | 4/0/0/0 | 0/0/0/0/4 | 0/0/0/0 | — | — | CC0 |
| [ds006648@1.0.0](https://openneuro.org/datasets/ds006648/versions/1.0.0) | Poetry Assessment EEG Dataset 1 | 47 | 47 | 全数连续 | 47/0/0/0 | 0/0/0/0/47 | 0/0/0/0 | — | — | CC0 |
| [ds006695@1.0.2](https://openneuro.org/datasets/ds006695/versions/1.0.2) | Validation of Sleep Staging with Forehead EEG Patch | 19 | 19 | 全数连续 | 19/0/0/0 | 0/0/19/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006735@2.0.0](https://openneuro.org/datasets/ds006735/versions/2.0.0) | Chimeric music reveals an interaction of pitch and time in electrophysiological signatures of music encoding | 27 | 27 | 全数连续 | 27/0/0/0 | 0/0/0/27/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds006761@1.0.0](https://openneuro.org/datasets/ds006761/versions/1.0.0) | Neural decoding of competitive decision-making in Rock-Paper-Scissors | 31 | 31 | 形态均未判定 | 0/0/0/31 | 0/0/0/0/31 | 0/0/0/0 | — | — | CC0 |
| [ds006768@1.1.0](https://openneuro.org/datasets/ds006768/versions/1.1.0) | Multiple Object Monitoring (EEG) | 30 | 210 | 全数连续 | 210/0/0/0 | 0/0/0/0/210 | 203/0/0/0 | — | — | CC0 |
| [ds006801@1.0.0](https://openneuro.org/datasets/ds006801/versions/1.0.0) | Resting-state EEG before and after different study methods | 21 | 42 | 全数连续 | 42/0/0/0 | 0/0/0/0/42 | 0/0/0/0 | — | — | CC0 |
| [ds006802@1.0.0](https://openneuro.org/datasets/ds006802/versions/1.0.0) | Collaborative rule learning promotes interbrain information alignment | 24 | 24 | 形态均未判定 | 0/0/0/24 | 0/0/0/0/24 | 0/0/0/0 | — | — | CC0 |
| [ds006803@1.1.1](https://openneuro.org/datasets/ds006803/versions/1.1.1) | NeuroTechs Dataset for Stem Skills | 63 | 126 | 全数连续 | 126/0/0/0 | 0/0/126/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds006817@1.1.0](https://openneuro.org/datasets/ds006817/versions/1.1.0) | Visual Attribute-Specific Contextual Trajectory Paradigm 2.0 | 34 | 34 | 全数连续 | 34/0/0/0 | 0/0/0/0/34 | 0/0/0/0 | — | — | CC0 |
| [ds006839@1.0.0](https://openneuro.org/datasets/ds006839/versions/1.0.0) | EEG recordings during sham neurofeedback in virtual reality | 36 | 144 | 形态均未判定 | 0/0/0/144 | 0/0/0/0/144 | 0/0/0/0 | — | — | CC0 |
| [ds006840@1.0.0](https://openneuro.org/datasets/ds006840/versions/1.0.0) | IACKD: Intention Action Conflict EEG-Hand Kinematics Dataset  | 15 | 128 | 全数连续 | 128/0/0/0 | 0/0/0/0/128 | 0/0/0/0 | — | 处理 | CC0 |
| [ds006848@1.0.0](https://openneuro.org/datasets/ds006848/versions/1.0.0) | AlphaDirection1: EEG, ECG, PPG in the resting state and working memory for sequentially and simultaneously presented digits | 30 | 52 | 全数连续 | 52/0/0/0 | 52/0/0/0/0 | 0/0/0/0 | beh | 时间关系 | CC0 |
| [ds006850@1.0.0](https://openneuro.org/datasets/ds006850/versions/1.0.0) | Urban Appraisal: Physiological Recording during Rating of Different Urban Environments | 63 | 126 | 形态均未判定 | 0/0/0/126 | 0/0/0/0/126 | 0/0/0/0 | — | — | CC0 |
| [ds006861@1.0.2](https://openneuro.org/datasets/ds006861/versions/1.0.2) | Targeted Neuromodulation of the Left Dorsolateral Prefrontal Cortex Alleviates Altered Affective Response Evaluation in Lonely Individuals  | 120 | 239 | 全数连续 | 239/0/0/0 | 0/0/239/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006866@1.0.0](https://openneuro.org/datasets/ds006866/versions/1.0.0) | Discrepancy between self-report and neurophysiological markers of socio-affective responses in lonely individuals | 148 | 148 | 全数连续 | 148/0/0/0 | 0/0/148/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds006897@1.0.1](https://openneuro.org/datasets/ds006897/versions/1.0.1) | No effect of rhythmic visual stimulation on experimental pain perception  | 41 | 41 | 全数连续 | 41/0/0/0 | 0/0/0/41/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds006921@1.1.1](https://openneuro.org/datasets/ds006921/versions/1.1.1) | High Density Resting State EEG of Phantom Limb Pain and Controls | 38 | 152 | 全数连续 | 152/0/0/0 | 124/0/0/28/0 | 0/0/0/0 | — | 模拟/体模 | CC0 |
| [ds006923@1.0.1](https://openneuro.org/datasets/ds006923/versions/1.0.1) | Dataset of Electroencephalograms of Juvenile Offenders | 140 | 140 | 明确声明 derivative | 0/140/0/0 | 0/0/140/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds006945@1.2.1](https://openneuro.org/datasets/ds006945/versions/1.2.1) | Dataset: T1-Weighted Structural MRI and fMRI of Participants Viewing Self-Avatar Exoskeleton Walking (11 SWS Cycles) | 5 | 14 | 全数连续 | 14/0/0/0 | 0/14/0/0/0 | 0/0/0/0 | mri | 处理/时间关系 | CC0 |
| [ds006963@1.0.1](https://openneuro.org/datasets/ds006963/versions/1.0.1) | Motor Control Processes Moderate Visual Working Memory Gating Dataset | 32 | 32 | 全数连续 | 32/0/0/0 | 0/0/0/32/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds006979@1.1.5](https://openneuro.org/datasets/ds006979/versions/1.1.5) | Examining Perceptual Grouping on Stages of Processing in Visual Working Memory: An ERP Study | 53 | 54 | 全数连续 | 54/0/0/0 | 54/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds007006@1.0.0](https://openneuro.org/datasets/ds007006/versions/1.0.0) | VR-Compassion Cultivation Training | 10 | 50 | 明确声明 derivative | 50/0/0/0 | 0/0/0/50/0 | 0/0/0/0 | — | — | CC0 |
| [ds007012@1.1.1](https://openneuro.org/datasets/ds007012/versions/1.1.1) | FOODEEG: An open dataset of human electroencephalographic and behavioural responses to food images | 117 | 118 | 全数连续 | 118/0/0/0 | 0/0/0/0/118 | 0/0/0/0 | beh | — | CC0 |
| [ds007020@1.0.0](https://openneuro.org/datasets/ds007020/versions/1.0.0) | EEG Mortality Dataset in Parkinson's Disease | 94 | 94 | 全数连续 | 94/0/0/0 | 0/0/0/76/18 | 0/0/0/0 | — | — | CC0 |
| [ds007028@1.0.0](https://openneuro.org/datasets/ds007028/versions/1.0.0) | Auditory Cortex Macaque Monkey DISC Data | 3 | 3 | 形态均未判定 | 0/0/0/3 | 0/0/0/0/3 | 0/0/0/0 | — | 物种 | CC0 |
| [ds007052@1.1.2](https://openneuro.org/datasets/ds007052/versions/1.1.2) | PURSUE N400 Word Processing | 288 | 288 | 全数连续 | 288/0/0/0 | 0/0/288/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007056@1.1.1](https://openneuro.org/datasets/ds007056/versions/1.1.1) | PURSUE P300 Visual Oddball | 286 | 286 | 全数连续 | 286/0/0/0 | 0/0/286/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007058@1.2.0](https://openneuro.org/datasets/ds007058/versions/1.2.0) | Read EEG | 10 | 395 | 全数连续 | 395/0/0/0 | 0/0/0/395/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds007069@1.0.0](https://openneuro.org/datasets/ds007069/versions/1.0.0) | PURSUE MMN Auditory Oddball | 281 | 281 | 全数连续 | 281/0/0/0 | 0/0/281/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007081@1.0.0](https://openneuro.org/datasets/ds007081/versions/1.0.0) | Passive but accessible:  Studied information is not actively stored in working memory, yet attended regardless of anticipated load | 41 | 41 | 全数等长分段 | 0/41/0/0 | 0/0/0/0/41 | 0/0/0/0 | — | — | CC0 |
| [ds007096@1.0.0](https://openneuro.org/datasets/ds007096/versions/1.0.0) | PURSUE N170 Face Perception | 292 | 292 | 全数连续 | 292/0/0/0 | 0/0/292/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007114@1.0.1](https://openneuro.org/datasets/ds007114/versions/1.0.1) | SUBEMOcondEEG1 | 28 | 28 | 全数连续 | 28/0/0/0 | 0/0/0/0/28 | 0/0/0/0 | beh, eyetrack | — | CC0 |
| [ds007137@1.0.0](https://openneuro.org/datasets/ds007137/versions/1.0.0) | PURSUE N2pc Visual Search | 294 | 294 | 全数连续 | 294/0/0/0 | 0/0/294/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007139@1.0.0](https://openneuro.org/datasets/ds007139/versions/1.0.0) | PURSUE LRP/ERN Flanker | 292 | 292 | 全数连续 | 292/0/0/0 | 0/0/292/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007162@1.0.0](https://openneuro.org/datasets/ds007162/versions/1.0.0) | Adaptive recruitment of cortex-wide recurrence for visual object recognition (EEG) | 34 | 69 | 全数连续 | 69/0/0/0 | 0/0/0/69/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds007169@1.0.5](https://openneuro.org/datasets/ds007169/versions/1.0.5) | Multimodal Cognitive Workload n-back Task, 4 Difficulties | 18 | 18 | 全数连续 | 18/0/0/0 | 18/0/0/0/0 | 0/0/0/18 | eyetrack | 时间关系 | CC0 |
| [ds007172@1.0.0](https://openneuro.org/datasets/ds007172/versions/1.0.0) | EEG-Asymmetries Dataset | 100 | 501 | 全数连续 | 501/0/0/0 | 0/0/0/501/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds007175@1.0.1](https://openneuro.org/datasets/ds007175/versions/1.0.1) | FFR-active-listening | 41 | 41 | 全数连续 | 41/0/0/0 | 0/0/0/0/41 | 0/0/0/0 | — | — | CC0 |
| [ds007176@1.0.2](https://openneuro.org/datasets/ds007176/versions/1.0.2) | Longitudinal EEG Test-Retest Reliability in Healthy Individuals | 45 | 300 | 全数连续 | 300/0/0/0 | 300/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds007180@1.0.0](https://openneuro.org/datasets/ds007180/versions/1.0.0) | Exo-EEG Experiment | 25 | 25 | 全数连续 | 25/0/0/0 | 0/0/0/25/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds007181@1.0.1](https://openneuro.org/datasets/ds007181/versions/1.0.1) | Structural MRI, Resting-state fMRI, and PSG/EEG Dataset of Zoster-associated Neuralgia | 59 | 59 | 形态均未判定 | 0/0/0/59 | 59/0/0/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds007216@1.2.0](https://openneuro.org/datasets/ds007216/versions/1.2.0) | A multi-session simultaneous EEG-fMRI dataset with online experience sampling | 24 | 186 | 全数连续 | 186/0/0/0 | 0/0/0/0/186 | 0/0/0/0 | mri | 处理/时间关系 | CC0 |
| [ds007221@1.0.3](https://openneuro.org/datasets/ds007221/versions/1.0.3) | Cross-Environment Multi-Paradigm Motor Imagery EEG Dataset | 84 | 1,265 | 全数连续 | 1,265/0/0/0 | 0/0/0/22/1,243 | 0/0/0/0 | — | 处理 | CC0 |
| [ds007222@1.0.0](https://openneuro.org/datasets/ds007222/versions/1.0.0) | Visual Occlusions with Treadmill Walking Speeds EEG | 15 | 75 | 全数连续 | 75/0/0/0 | 75/0/0/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds007262@1.1.0](https://openneuro.org/datasets/ds007262/versions/1.1.0) | Cognitive Workload 8-level arithmetic | 18 | 18 | 全数连续 | 18/0/0/0 | 18/0/0/0/0 | 0/0/0/18 | eyetrack | 时间关系 | CC0 |
| [ds007314@1.0.0](https://openneuro.org/datasets/ds007314/versions/1.0.0) | tACS for Patients with Post-Stroke Anomia | 2 | 14 | 全数连续 | 14/0/0/0 | 0/0/0/0/14 | 0/0/0/0 | — | — | CC0 |
| [ds007315@1.0.1](https://openneuro.org/datasets/ds007315/versions/1.0.1) | tACS for Patients with Post-Stroke Anomia | 2 | 14 | 全数连续 | 14/0/0/0 | 0/0/0/0/14 | 0/0/0/0 | — | — | CC0 |
| [ds007322@1.0.1](https://openneuro.org/datasets/ds007322/versions/1.0.1) | Personalized smartphone notifications bias auditory salience across processing stages | 57 | 57 | 全数连续 | 57/0/0/0 | 0/0/0/0/57 | 0/0/0/0 | — | — | CC0 |
| [ds007338@1.0.0](https://openneuro.org/datasets/ds007338/versions/1.0.0) | EEGEyeNet Dataset | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/0/1/0 | 1/0/0/0 | — | 时间关系 | CC0 |
| [ds007347@1.0.0](https://openneuro.org/datasets/ds007347/versions/1.0.0) | Sterotactic Focused Ultrasound Mesencephalotomy for the Treatment of Head and Neck Cancer Pain | 5 | 10 | 全数连续 | 10/0/0/0 | 0/0/10/0/0 | 0/0/0/0 | mri | — | CC0 |
| [ds007353@1.1.1](https://openneuro.org/datasets/ds007353/versions/1.1.1) | HAD-MEEG | 28 | 224 | 全数连续 | 224/0/0/0 | 224/0/0/0/0 | 0/0/0/0 | meg, mri | 处理 | CC0 |
| [ds007358@1.0.0](https://openneuro.org/datasets/ds007358/versions/1.0.0) | A subset of large-scale EEG dataset (India + Tanzania) | 2,000 | 6,000 | 全数连续 | 6,000/0/0/0 | 0/0/0/6,000/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds007406@1.1.0](https://openneuro.org/datasets/ds007406/versions/1.1.0) | EEG dataset on consumer responses to extreme versus traditional marketing videos | 10 | 20 | 连续与分段均有声明 | 10/10/0/0 | 0/0/0/20/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds007427@1.0.2](https://openneuro.org/datasets/ds007427/versions/1.0.2) | Comprehensive methodology for sample enrichment in EEG biomarker studies for Alzheimer’s risk classification | 44 | 44 | 全数连续 | 44/0/0/0 | 44/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007431@1.0.0](https://openneuro.org/datasets/ds007431/versions/1.0.0) | Diffuse predictions stabilize and reshape neural code during memory encoding | 47 | 47 | 全数连续 | 47/0/0/0 | 0/0/47/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007454@1.0.1](https://openneuro.org/datasets/ds007454/versions/1.0.1) | A common neural mechanism underlies experiences of passage of time | 42 | 42 | 全数连续 | 42/0/0/0 | 0/0/0/0/42 | 0/0/0/0 | — | — | CC0 |
| [ds007471@1.0.0](https://openneuro.org/datasets/ds007471/versions/1.0.0) | Joint agency EEG dataset | 31 | 31 | 全数连续 | 31/0/0/0 | 0/0/0/0/31 | 0/0/0/0 | beh | 时间关系 | CC0 |
| [ds007509@1.0.3](https://openneuro.org/datasets/ds007509/versions/1.0.3) | 1hrPVTdataset_allSubjects | 69 | 70 | 全数连续 | 70/0/0/0 | 0/0/0/0/70 | 0/0/0/0 | — | — | CC0 |
| [ds007521@1.0.1](https://openneuro.org/datasets/ds007521/versions/1.0.1) | The effect of hunger and state preferences on the neural processing of food images | 23 | 46 | 形态均未判定 | 0/0/0/46 | 0/0/0/0/46 | 0/0/0/0 | — | — | CC0 |
| [ds007526@1.0.2](https://openneuro.org/datasets/ds007526/versions/1.0.2) | PD-EEG: Resting-State &amp; Walking EEG in Parkinson's Disease | 144 | 277 | 全数连续 | 277/0/0/0 | 0/0/0/0/277 | 0/0/0/0 | — | — | CC0 |
| [ds007537@2.0.2](https://openneuro.org/datasets/ds007537/versions/2.0.2) | A multimodal dataset of EEG, eye-tracking, and physiological signals during smartphone interaction | 30 | 30 | 全数连续 | 30/0/0/0 | 0/0/0/0/30 | 0/0/0/60 | — | 时间关系 | CC0 |
| [ds007541@1.0.2](https://openneuro.org/datasets/ds007541/versions/1.0.2) | ds007541 | 32 | 960 | 全数连续 | 960/0/0/0 | 0/0/0/960/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | — |
| [ds007554@1.0.0](https://openneuro.org/datasets/ds007554/versions/1.0.0) | Multimodal dataset from the CMx7-MM Experiment | 30 | 515 | 全数连续 | 515/0/0/0 | 0/0/0/515/0 | 0/0/0/781 | nirs | — | CC0 |
| [ds007558@1.0.0](https://openneuro.org/datasets/ds007558/versions/1.0.0) | EEG Pre/Post Intervention Dataset | 67 | 121 | 全数连续 | 121/0/0/0 | 2/0/0/119/0 | 0/0/0/0 | — | — | CC0 |
| [ds007591@1.0.3](https://openneuro.org/datasets/ds007591/versions/1.0.3) | Delineating neural contributions to EEG-based speech decoding | 9 | 55 | 全数连续 | 55/0/0/0 | 55/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007605@1.0.3](https://openneuro.org/datasets/ds007605/versions/1.0.3) | EPOC | 97 | 97 | 形态均未判定 | 0/0/0/97 | 0/0/0/97/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds007609@1.0.0](https://openneuro.org/datasets/ds007609/versions/1.0.0) | Resting-State EEG and Trait Anxiety | 51 | 51 | 全数连续 | 51/0/0/0 | 0/0/0/51/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds007615@1.0.0](https://openneuro.org/datasets/ds007615/versions/1.0.0) | LDAEP and resting-state EEG in healthy women | 69 | 192 | 全数连续 | 192/0/0/0 | 192/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007629@1.3.0](https://openneuro.org/datasets/ds007629/versions/1.3.0) | ROAMM | 1 | 5 | 全数连续 | 5/0/0/0 | 0/0/0/5/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理/时间关系 | CC0 |
| [ds007647@1.0.1](https://openneuro.org/datasets/ds007647/versions/1.0.1) | Different Doors | 40 | 40 | 全数连续 | 40/0/0/0 | 0/0/40/0/0 | 0/0/0/0 | beh | — | CC0 |
| [ds007648@1.1.0](https://openneuro.org/datasets/ds007648/versions/1.1.0) | CrossModal Study | 22 | 22 | 形态均未判定 | 0/0/0/22 | 22/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007655@1.0.2](https://openneuro.org/datasets/ds007655/versions/1.0.2) | MorseEEG-ATP | 32 | 64 | 全数连续 | 64/0/0/0 | 0/0/0/64/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds007666@1.0.0](https://openneuro.org/datasets/ds007666/versions/1.0.0) | Grupos Pre and Post bids | 55 | 110 | 全数连续 | 110/0/0/0 | 2/0/0/108/0 | 0/0/0/0 | — | — | CC0 |
| [ds007667@1.0.0](https://openneuro.org/datasets/ds007667/versions/1.0.0) | Grupos Pre and Post bids | 55 | 110 | 全数连续 | 110/0/0/0 | 2/0/0/108/0 | 0/0/0/0 | — | — | CC0 |
| [ds007688@1.0.0](https://openneuro.org/datasets/ds007688/versions/1.0.0) | The Temporal Sequence of Party Leader Incongruence | 44 | 88 | 形态均未判定 | 0/0/0/88 | 0/88/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds007720@1.0.1](https://openneuro.org/datasets/ds007720/versions/1.0.1) | BCI-FIT: A customization protocol for communication brain-computer interface systems. | 5 | 371 | 全数连续 | 371/0/0/0 | 0/0/0/371/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds007721@1.0.1](https://openneuro.org/datasets/ds007721/versions/1.0.1) | Bone conducted responses using the parallel auditory brainstem response (pABR) paradigm | 20 | 40 | 全数连续 | 40/0/0/0 | 0/0/0/40/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds007753@2.0.0](https://openneuro.org/datasets/ds007753/versions/2.0.0) | BCCWJ-EEG | 41 | 41 | 全数连续 | 41/0/0/0 | 0/0/0/41/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds007788@1.0.1](https://openneuro.org/datasets/ds007788/versions/1.0.1) | Dataset: EEG-Controlled Exoskeleton for Walking and Standing - A Longitudinal Study of Healthy Individuals | 7 | 935 | 全数连续 | 935/0/0/0 | 0/935/0/0/0 | 0/0/0/0 | motion | 处理/时间关系 | CC0 |
| [ds007801@1.0.0](https://openneuro.org/datasets/ds007801/versions/1.0.0) | OpenNeuro EEG Dataset | 80 | 80 | 全数连续 | 80/0/0/0 | 0/0/0/0/80 | 0/0/0/0 | — | — | CC0 |
| [ds007813@1.0.0](https://openneuro.org/datasets/ds007813/versions/1.0.0) | EEG Practice Set | 4 | 4 | 形态均未判定 | 0/0/0/4 | 0/0/0/0/4 | 0/0/0/0 | — | — | CC0 |
| [ds007822@1.0.0](https://openneuro.org/datasets/ds007822/versions/1.0.0) | Prisoner's Dilemma EEG Dataset | 33 | 99 | 连续与分段均有声明 | 33/66/0/0 | 0/0/0/0/99 | 0/0/0/0 | — | — | CC0 |
| [ds007823@1.0.3](https://openneuro.org/datasets/ds007823/versions/1.0.3) | ds007823 | 173 | 173 | 全数连续 | 173/0/0/0 | 169/0/0/4/0 | 0/0/0/0 | — | — | — |
| [ds007827@1.0.1](https://openneuro.org/datasets/ds007827/versions/1.0.1) | Loneliness EEG - Roving Oddball Task | 99 | 99 | 形态均未判定 | 0/0/0/99 | 0/0/0/0/99 | 0/0/0/0 | beh | 处理 | CC0 |
| [ds007864@1.0.0](https://openneuro.org/datasets/ds007864/versions/1.0.0) | Neuroepo multisession Phase II and III | 45 | 84 | 全数连续 | 84/0/0/0 | 2/0/0/82/0 | 0/0/0/0 | — | — | CC0 |
| [ds007865@1.0.0](https://openneuro.org/datasets/ds007865/versions/1.0.0) | Placebo Neuroepo multisession Phase II and III | 24 | 47 | 全数连续 | 47/0/0/0 | 0/0/0/47/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds007895@1.0.0](https://openneuro.org/datasets/ds007895/versions/1.0.0) | Auditory Streaming and Interoception | 22 | 44 | 全数连续 | 44/0/0/0 | 44/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007949@1.0.0](https://openneuro.org/datasets/ds007949/versions/1.0.0) | Auditory Streaming and Interoception | 22 | 44 | 全数连续 | 44/0/0/0 | 44/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds007955@1.0.0](https://openneuro.org/datasets/ds007955/versions/1.0.0) | EEG and autonomic responses during emotional word association | 9 | 9 | 形态均未判定 | 0/0/0/9 | 0/0/0/9/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 时间关系 | CC0 |
| [ds007964@1.0.0](https://openneuro.org/datasets/ds007964/versions/1.0.0) | ds007964 | 19 | 19 | 形态均未判定 | 0/0/0/19 | 0/0/0/0/19 | 0/0/0/0 | — | — | — |
| [ds007968@1.0.0](https://openneuro.org/datasets/ds007968/versions/1.0.0) | Narrative Reward | 40 | 40 | 全数连续 | 40/0/0/0 | 0/0/0/0/40 | 0/0/0/0 | beh | — | CC0 |
| [ds007987@1.1.0](https://openneuro.org/datasets/ds007987/versions/1.1.0) | Raw resting-state EEG dataset with alternating eyes-open and eyes-closed recordings in healthy adults | 43 | 172 | 形态均未判定 | 0/0/0/172 | 0/0/0/0/172 | 0/0/0/0 | — | — | CC0 |
| [ds007994@1.0.0](https://openneuro.org/datasets/ds007994/versions/1.0.0) | Retinopathy | 40 | 40 | 全数连续 | 40/0/0/0 | 0/0/0/0/40 | 0/0/0/0 | beh | — | CC0 |
| [ds008003@1.1.0](https://openneuro.org/datasets/ds008003/versions/1.1.0) | Working Memory Disruption and Altered Alpha Dynamics In Misophonics | 54 | 54 | 全数连续 | 54/0/0/0 | 0/0/0/0/54 | 0/0/0/0 | — | 处理 | CC0 |
| [ds008014@1.0.0](https://openneuro.org/datasets/ds008014/versions/1.0.0) | Not passive sponges: When attention wanes, our brains are less synchronized with the environment | 78 | 234 | 全数连续 | 234/0/0/0 | 0/0/0/0/234 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds008037@1.0.2](https://openneuro.org/datasets/ds008037/versions/1.0.2) | The neural dynamics of working memory and transcranial magnetic stimulation | 123 | 717 | 全数连续 | 717/0/0/0 | 0/0/0/717/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds008065@1.0.1](https://openneuro.org/datasets/ds008065/versions/1.0.1) | Optimizing parameters for multiband ABRs to continuous speech | 62 | 65 | 全数连续 | 65/0/0/0 | 0/0/0/65/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds008082@1.0.0](https://openneuro.org/datasets/ds008082/versions/1.0.0) | A COVID-19 survivors and close contacts EEG dataset | 173 | 173 | 全数连续 | 173/0/0/0 | 169/0/0/4/0 | 0/0/0/0 | — | — | CC0 |
| [ds008083@1.0.1](https://openneuro.org/datasets/ds008083/versions/1.0.1) | Hierarchical Priors in Perceptual Uncertainty and Psychosis Proneness | 43 | 43 | 全数连续 | 43/0/0/0 | 0/0/0/43/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds008095@1.0.0](https://openneuro.org/datasets/ds008095/versions/1.0.0) | Longevity of the TIME effect  | 62 | 123 | 全数连续 | 123/0/0/0 | 0/0/0/122/1 | 0/0/0/0 | beh | — | CC0 |
| [ds008099@1.0.0](https://openneuro.org/datasets/ds008099/versions/1.0.0) | Pizza-topping meat/vegetarian word categorization with consumer EEG (EMOTIV EPOC X) | 30 | 30 | 全数连续 | 30/0/0/0 | 0/0/0/30/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds008104@1.0.1](https://openneuro.org/datasets/ds008104/versions/1.0.1) | FNR Effort Study EEG Dataset | 81 | 81 | 全数连续 | 81/0/0/0 | 0/0/0/74/7 | 0/0/0/0 | — | — | CC0 |
| [ds008115@1.0.0](https://openneuro.org/datasets/ds008115/versions/1.0.0) | ValidPain2 - Performance of the Nociception Level Index and the PainSensor to predict and detect responsiveness to nociceptive procedures in critical care patients | 180 | 180 | 全数连续 | 180/0/0/0 | 0/0/0/180/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds008161@1.0.4](https://openneuro.org/datasets/ds008161/versions/1.0.4) | Auditory-motor EEG (one-channel) | 33 | 303 | 全数连续 | 303/0/0/0 | 0/0/0/0/303 | 0/0/0/0 | — | — | CC0 |
| [ds008198@1.0.2](https://openneuro.org/datasets/ds008198/versions/1.0.2) | Auditory N1/MMN during treadmill walking (passive frequency oddball) | 22 | 88 | 全数连续 | 88/0/0/0 | 84/0/0/4/0 | 0/0/0/0 | — | 处理/时间关系 | CC0 |
| [ds008257@1.1.1](https://openneuro.org/datasets/ds008257/versions/1.1.1) | EEG Moments Dataset (EMD) | 6 | 768 | 全数连续 | 768/0/0/0 | 0/0/0/0/768 | 0/768/0/0 | — | 处理 | CC0 |
| [ds008302@1.0.4](https://openneuro.org/datasets/ds008302/versions/1.0.4) | Cognitive overload and rest dataset. Simultaneous EEG + PPG + ECG + eye-tracking | 124 | 370 | 全数连续 | 370/0/0/0 | 370/0/0/0/0 | 0/0/0/692 | — | 时间关系 | CC0 |
| [ds008322@1.0.10](https://openneuro.org/datasets/ds008322/versions/1.0.10) | Duorhythm: EEG hyperscanning during dyadic joint rhythmic action | 20 | 60 | 全数连续 | 60/0/0/0 | 0/0/0/60/0 | 0/0/0/20 | — | 时间关系 | CC0 |
| [ds008349@2.0.1](https://openneuro.org/datasets/ds008349/versions/2.0.1) | A comprehensive physiological dataset of pain and aversive modalities for pain biomarkers research | 125 | 1,165 | 全数连续 | 1,165/0/0/0 | 0/0/727/0/438 | 0/0/0/0 | — | — | CC0 |
| [ds008427@1.0.1](https://openneuro.org/datasets/ds008427/versions/1.0.1) | Longitudinal Mobile Brain–Body Imaging Dataset of Balinese Gamelan Dance and Music During Rehearsals and Performance | 6 | 88 | 全数连续 | 88/0/0/0 | 88/0/0/0/0 | 0/0/0/0 | motion, video | 时间关系 | CC0 |
| [ds008446@1.0.1](https://openneuro.org/datasets/ds008446/versions/1.0.1) | Random and Sequential Order Finger Motor Imagery  | 20 | 80 | 形态均未判定 | 0/0/0/80 | 0/0/0/0/80 | 0/0/0/0 | — | — | CC0 |
| [ds008465@1.0.0](https://openneuro.org/datasets/ds008465/versions/1.0.0) | NeuralEcho MACS high-density communication-related EEG dataset | 30 | 240 | 全数连续 | 240/0/0/0 | 240/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds008496@1.0.3](https://openneuro.org/datasets/ds008496/versions/1.0.3) | EEG RKI | 15 | 15 | 全数连续 | 15/0/0/0 | 0/0/0/0/15 | 0/0/0/0 | — | — | CC0 |
| [ds008701@1.0.6](https://openneuro.org/datasets/ds008701/versions/1.0.6) | MET - Music-Induced Emotion EEG Dataset | 20 | 399 | 全数连续 | 399/0/0/0 | 399/0/0/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds008709@1.0.0](https://openneuro.org/datasets/ds008709/versions/1.0.0) | KILOPIC: ERP megastudies | 1 | 1 | 全数连续 | 1/0/0/0 | 0/0/0/0/1 | 0/0/0/0 | — | — | CC0 |
| [ds008711@1.0.0](https://openneuro.org/datasets/ds008711/versions/1.0.0) | RSVP with flankers - sentences with semantic and syntactic violations | 64 | 64 | 全数连续 | 64/0/0/0 | 0/0/0/0/64 | 0/0/0/0 | — | — | CC0 |
| [ds008730@1.0.0](https://openneuro.org/datasets/ds008730/versions/1.0.0) | Flavors of Reward Positivity: Testing the Psychometric Properties of Tasks used to Elicit the Reward Positivity in Healthy Individuals | 104 | 311 | 全数连续 | 311/0/0/0 | 0/0/0/0/311 | 0/0/0/0 | — | — | CC0 |
| [ds008809@1.0.1](https://openneuro.org/datasets/ds008809/versions/1.0.1) | ChineseInnerSpeech_HI | 13 | 156 | 全数连续 | 156/0/0/0 | 0/0/0/156/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds008834@1.0.4](https://openneuro.org/datasets/ds008834/versions/1.0.4) | PKUEEG | 25 | 75 | 全数连续 | 75/0/0/0 | 75/0/0/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
| [ds008836@1.0.3](https://openneuro.org/datasets/ds008836/versions/1.0.3) | Heartbeat-evoked responses and self-reported meditative depth in Vipassana practitioners | 39 | 78 | 全数连续 | 78/0/0/0 | 78/0/0/0/0 | 0/0/0/0 | — | 处理/时间关系 | CC0 |
| [ds008837@1.1.3](https://openneuro.org/datasets/ds008837/versions/1.1.3) | Neural and physiological dynamics before and after unpredictable collision events in virtual reality | 18 | 38 | 有连续，余下未判定 | 19/0/0/19 | 19/0/0/0/19 | 0/0/0/0 | — | 处理 | CC0 |
| [ds008851@1.0.0](https://openneuro.org/datasets/ds008851/versions/1.0.0) | EEG Data for Emotion Recognition: Alcohol Cue-Reactivity Dataset (Alcohol Dependence vs Healthy Controls) | 60 | 180 | 全数连续 | 180/0/0/0 | 0/0/0/180/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds008858@1.0.2](https://openneuro.org/datasets/ds008858/versions/1.0.2) | EEG Based MI-BCI Mouse Cursor Control Dataset | 18 | 18 | 全数连续 | 18/0/0/0 | 0/0/0/18/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds008859@1.0.2](https://openneuro.org/datasets/ds008859/versions/1.0.2) | EEG MI-BCI Multidirectional Mouse Cursor Dataset - OpenBCI recordings | 7 | 7 | 全数连续 | 7/0/0/0 | 0/0/0/3/4 | 0/0/0/0 | — | — | CC0 |
| [ds008867@1.0.0](https://openneuro.org/datasets/ds008867/versions/1.0.0) | EEG and hedonic responses to sonic-seasoning soundscapes | 30 | 30 | 全数连续 | 30/0/0/0 | 0/0/0/0/30 | 0/0/0/0 | — | — | CC0 |
| [ds008875@1.0.0](https://openneuro.org/datasets/ds008875/versions/1.0.0) | Resting-state EEG in Parkinson's disease and controls | 252 | 252 | 形态均未判定 | 0/0/0/252 | 0/0/0/223/29 | 0/0/0/0 | — | — | CC0 |
| [ds008878@1.0.0](https://openneuro.org/datasets/ds008878/versions/1.0.0) | Chinese compound word priming EEG local review snapshot | 98 | 99 | 全数连续 | 99/0/0/0 | 99/0/0/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds008892@1.0.0](https://openneuro.org/datasets/ds008892/versions/1.0.0) | CuBiAAD: A cue-masked bimodal auditory attention dataset based on EEG and fNIRS | 30 | 360 | 全数等长分段 | 0/360/0/0 | 0/0/0/0/360 | 0/0/0/0 | nirs | 处理 | CC0 |
| [ds008895@1.1.0](https://openneuro.org/datasets/ds008895/versions/1.1.0) | An EEG Dataset of Overt and Covert Speech Recorded with Tripolar Concentric Ring Electrodes | 16 | 16 | 全数连续 | 16/0/0/0 | 9/0/0/7/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds008896@1.0.1](https://openneuro.org/datasets/ds008896/versions/1.0.1) | Preprocessed EEG data in CLN3 disease and NIH healthy volunteers | 0 | 0 | 明确声明 derivative | 0/0/0/0 | 0/0/0/0/0 | 0/0/0/0 | — | 处理 | CC0 |
| [ds008940@1.0.0](https://openneuro.org/datasets/ds008940/versions/1.0.0) | Dietary identity and the neural categorization of food images: an open EEG dataset with Food-pics stimuli | 77 | 77 | 全数非等长/中断分段 | 0/0/77/0 | 0/0/0/0/77 | 0/0/0/0 | — | 处理 | CC0 |
| [ds008968@1.1.0](https://openneuro.org/datasets/ds008968/versions/1.1.0) | Spell-IT-Out | 25 | 150 | 全数连续 | 150/0/0/0 | 150/0/0/0/0 | 0/0/0/0 | — | 处理/时间关系 | CC0 |
| [ds009033@1.0.0](https://openneuro.org/datasets/ds009033/versions/1.0.0) | EEG and hedonic responses to sonic-seasoning soundscapes | 30 | 30 | 全数连续 | 30/0/0/0 | 0/0/0/0/30 | 0/0/0/0 | — | — | CC0 |
| [ds009081@1.0.0](https://openneuro.org/datasets/ds009081/versions/1.0.0) | EEG during Balinese dance movements and balance tasks in expert dancers and non-dancers | 38 | 76 | 全数连续 | 76/0/0/0 | 0/0/0/0/76 | 0/0/0/0 | — | — | CC0 |
| [ds009082@1.0.3](https://openneuro.org/datasets/ds009082/versions/1.0.3) | EEG Lie Detection Dataset using Emotiv EPOC+: Instructed-Response and Free-Response Protocols | 54 | 1,728 | 全数等长分段 | 0/1,728/0/0 | 0/0/0/1,728/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds009097@1.0.0](https://openneuro.org/datasets/ds009097/versions/1.0.0) | Resting-state EEG of children with developmental dyslexia before and after 60 sessions of Auto Train Brain neurofeedback and multisensory learning | 15 | 28 | 全数连续 | 28/0/0/0 | 0/0/0/28/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | 处理 | CC0 |
| [ds009133@2.0.0](https://openneuro.org/datasets/ds009133/versions/2.0.0) | Effects of Active and Sham tDCS on Pain Perception and Brain Activity | 42 | 499 | 形态均未判定 | 0/0/0/499 | 0/0/0/0/499 | 0/0/0/0 | — | 处理 | CC0 |
| [ds009134@1.0.0](https://openneuro.org/datasets/ds009134/versions/1.0.0) | The neural processes of illusory occlusion in object recognition | 28 | 28 | 形态均未判定 | 0/0/0/28 | 0/0/0/0/28 | 0/0/0/0 | — | — | CC0 |
| [ds009136@1.0.0](https://openneuro.org/datasets/ds009136/versions/1.0.0) | Real-World Multiactivity EEG-IMU Dataset for Motion Artifact Removal and Classification Research | 20 | 496 | 连续与分段均有声明 | 421/0/75/0 | 0/0/0/0/496 | 0/0/0/0 | motion | 处理 | CC0 |
| [ds009147@1.0.0](https://openneuro.org/datasets/ds009147/versions/1.0.0) | Production effect in a remember/know paradigm: continuous EEG during study (aloud vs. silent reading) and recognition test | 38 | 38 | 全数连续 | 38/0/0/0 | 0/0/0/38/0 | 0/0/0/0 | — · 仅 EEG 元数据候选 | — | CC0 |
| [ds009152@1.0.0](https://openneuro.org/datasets/ds009152/versions/1.0.0) | EEG, gaze, and hand kinematics during the planning and execution of interceptive movements | 34 | 40 | 形态均未判定 | 0/0/0/40 | 0/0/0/0/40 | 0/0/0/0 | beh | — | CC0 |
| [ds009167@1.1.0](https://openneuro.org/datasets/ds009167/versions/1.1.0) | ECO/SOC | 119 | 119 | 全数连续 | 119/0/0/0 | 0/0/0/0/119 | 0/0/0/0 | — | — | CC0 |
| [ds009169@1.0.0](https://openneuro.org/datasets/ds009169/versions/1.0.0) | ECO/SOC | 119 | 119 | 全数连续 | 119/0/0/0 | 0/0/0/0/119 | 0/0/0/0 | — | — | CC0 |
| [ds009189@1.0.0](https://openneuro.org/datasets/ds009189/versions/1.0.0) | EEG: Pavlovian Go/NoGo Reinforcement Learning | 34 | 34 | 全数连续 | 34/0/0/0 | 0/0/34/0/0 | 0/0/0/0 | — | — | CC0 |
| [ds009198@1.0.0](https://openneuro.org/datasets/ds009198/versions/1.0.0) | A COVID-19 survivors and close contacts EEG dataset | 173 | 173 | 全数连续 | 173/0/0/0 | 169/0/0/4/0 | 0/0/0/0 | — | — | CC0 |
| [ds009206@1.0.1](https://openneuro.org/datasets/ds009206/versions/1.0.1) | Implicit emotion in Spanish and English: EEG during reading and valence rating (STEM cohort) | 29 | 86 | 全数连续 | 86/0/0/0 | 0/0/0/86/0 | 0/0/0/0 | beh · 仅 EEG 元数据候选 | — | CC0 |
| [ds009215@1.0.0](https://openneuro.org/datasets/ds009215/versions/1.0.0) | Visual Occlusions with Overground Walking Speeds EEG | 19 | 95 | 全数连续 | 95/0/0/0 | 95/0/0/0/0 | 0/0/0/0 | — | 时间关系 | CC0 |
