# MultiBioSignal Independent Red-Team Verification Log 2 (`verifier-2`)

- **Verifier:** `verifier-2`（严格只读审查各作者目录；仅写入 `_audit/verification_log_2.md` 与 `_audit/v2_*.py`）
- **Python:** `python -B`（UTF-8 无 BOM）
- **Date:** 2026-12-22（UTC+8）

---

## Round 1 — `multimodal-psg-eog` (`#24`, `multimodal-scout`) — **REJECT**

### 已实测通过项
- `audit_multimodal.py --check --self-test` → `EXIT_CODE=0`（111 行、30 字段有序、逐字缓存子串 111/111、10/10 阴性对照全拦）
- `_audit/verify_modality_pack.py --check-urls -1` → `EXIT_CODE=0`（`rows=111, tsv_parity=True, errors=0, warnings=1` 仅 `zenodo:15900394` `dod-h`/`dod-o` 共用 URL）
- 独立重算（`_audit/v2_audit_core.py`）：全部统计与 `STATS` 标记及第 8 节 111 行、第 2 节 44 行脑心表完全一致；零 BOM；188 条 Markdown 链接零断链；`L4=0`；`null/blank license=0`；`is_multimodal ↔ sync` 零冲突。
- 独立对抗阴性对照（`_audit/v2_neg_controls.py`）：`10/10` 全拦（含 `fake_L4_sync`, `tampered_md_bh_l3`, `null_license`, `blank_license`, `fabricated_excerpt`, `single_modal_L2`, `tsv_drift`, `negative_storage_gb`, `bool_as_n_subjects`, `nan_hours`）。探测局限：共用语料池未能拦住跨条目互换的合法摘录。
- 实时 HTTP 抽检（PhysioNet / Zenodo / Figshare / BDSP / UCI 均 HTTP 200；注 `sleepdata.org` 本机 `urllib` 与 `curl --max-time 10` 均超时，NSRR 项基于 `cache/nsrr_clean.json` 55 键复核）：确认 `challenge-2018` (`266.6 GB`, `1,985`, `ODC-By` vs `CCAL 3.0`), `dreamt` v2.2.0 (`Restricted Access→open_registration`), `sleep-edfx` (`8.1 GB`), `capslpdb` (`40.1 GB`), `hmc-sleep-staging` (`15.7 GB`), `i-care/2.1/` (`no longer available`, `/files/` `403`), `vitaldb` (`95.4 GB`), `mimic3wdb` (`6.7 TB`), `mimic4wdb` (`12.8 GB`, `198/200`), `mghdb` (Patient Guide 含诊断/ECG 判读), `sleepbrl` (`1.5 GB`, bioradar+评分), `zenodo:15900394` (`58.0565 GB`, MIT), `zenodo:3931963` (K-EmoCon, restricted), `figshare:8869157` (`4.5537 GB`, CC0)。

### 驳回缺陷清单（需 R2 修复）
1. **P1 — `nsrr:rasp`（`n_recordings=16116` 严重失真）**：`cache/nsrr_clean.json` 原文表格明示 5 中心总晚数为 **`1,637` 晚**（BCH `150` [150 EDF]、GEI `150` [16,116 个多为 ~4 分钟分段 EDF]、NIH `415` [415]、NYU `50` [50]、TCH `872` [1,058]；总 EDF `17,789`）。`16,116` 只是 GEI 一家 `150` 人的碎片文件数！且 `harmonized/` 仅含 `EEG/EOG/EMG`（无 ECG/呼吸），报告第 0 节「16,116 个 EDF（51–105 导联）」及 `n_recordings=16116` 严重高估 `rec_uniq`（并误把「用 NCHSDB 训练分期器」写成与 NCHSDB 疑似同站点重叠，可改为仅提示核查）。
2. **P1 — `physionet:mc-med`**：实测官网 `mc-med/1.0.1/` 明示 `70,545 unique patients`、`118,385 adult ED visits`、`(2) free-text radiology reports` / `triage reports, free-text notes` / `Free-text radiology impressions were processed`。现表错标 `has_diagnostic_text=false` 且 `n_subjects=null`（报告称仅 4 主源 / 5 条带诊断文本漏计了 MC-MED）；另 GitHub README 证实 **`83,623`** 次就诊含波形（非全 118,385 次）。
3. **P1 — `bdsp:icare-v2`**：实测 `https://bdsp.io/content/bdsp-icare/2.0/` Abstract 与 Methods 明示完整 v2.0 含 **`1,020` 名患者**（`training 607 + validation 107 + test 306`），现表只抄横幅 `607`（少计 413 人）。
4. **P1 — `physionet:finger-pip-database`**：实测官网明示 `processed with notch filters in MATLAB (50-150 Hz) ... low-pass filtered (LPF) at 150 Hz`，现表错标 `raw_or_processed="raw_declared"`，应改 `preprocessed_declared`。
5. **P1 — `physionet:auricle`**：实测官网明示 10 kHz 采集经 Silero VAD+人工脱敏语音后**降采样 10× 至 1 kHz**，且 `/files/auricle/1.0.1/RECORDS` 实测 **`107`** 行；现表错标 `raw_or_processed="raw_declared"` 且 `n_recordings=null`。
6. **P1 — `physionet:wearable-device-dataset`**：实测官网 Abstract 明示 **`36`** 名压力志愿者（另有 `30` 有氧 / `31` 无氧），现表错写 **`n_subjects=18`**。
7. **P1 — `physionet:brain-wearable-monitoring`**：实测 `/files/brain-wearable-monitoring/1.0.0/SHA256SUMS.txt`（HTTP 200，478 行）含 28 个子目录，其中 **`A1–A10` + `B1–B10` 共 20 人纳入**，另有 **`8` 个 `Excluded_ID_*` 排除文件夹**（Exp1: 5, 7, 9, 10, 13；Exp2: 1, 4, 10）。现表直接写 `n_subjects=28` 未区分排除例，应改 `20` 并注含 8 个排除文件夹（对齐 `ppg-scout`）。
8. **P1 — `physionet:multimodal-nback-music`**：实测官网明示 `11 participants originally participated, while we removed...`，且表格仅勾选 `#3, #4, #6, #8, #11` = **`5` 人**。现表错写 `n_subjects=11`（虚高超 2 倍）。
9. **P1 — 3 套 NSRR 非商用限制漏标**：`cache/nsrr_clean.json` 原文显示 `nsrr:nchsdb`、`nsrr:disecad`、`nsrr:luna-grins` 均写 `only available for non-commercial use`（不同于 `nsrr:cfs` 已标注），但 JSONL `license` 字段与第 5 节未标明非商用限制！
10. **P2 — 完整性与文本小修**：
    - `physionet:in-gauge-and-en-gage` 官网明示 `23 students and 6 teachers`（`n_subjects=29`）与 `1415.56 hours of wearable data`（`total_hours_declared=1415.56`），现为 `null`（连带报告第 0 节「仅 4 套直接写明总小时数」需更新）。
    - `physionet:wearable-exam-stress` 官网明示 `two female and eight male participants`（`10` 人）；`physionet:scientisst-move-biosignals` 明示 `17 healthy volunteers`；`physionet:movers` `45` 人每被试 CSV。
    - 报告第 0 节第 3 条称 `nsrr:riccadsa`「无常规 EEG/EOG」，但 `nsrr_clean.json` 显示 OSA 亚组另做了 Embla A10 PSG（含 EEG/EOG/EMG/ECG），建议改为更精确表述。
    - 第 5 节提及的 `sleep-dep-hemo-cog` 不在 111 行表内，加注「未纳入本表 111 套」。
    - `audit_multimodal.py` 第 633 行注释 `8 Negative Controls` 实为 `10`。

---

## Round 1 — `ppg` (`#25`, `ppg-scout`) — **REJECT**（轻度：1 项同步级下调 + 1 项校验器 Bug + 1 项文本过期）

### 已实测通过项
- `audit_ppg.py --self-test` → `EXIT_CODE=0`（55 行、30 字段、JSONL==TSV==MD 一致、零 BOM、11/11 阴性对照）
- `_audit/verify_modality_pack.py --check-urls -1` → `EXIT_CODE=0`（`rows=55, tsv_parity=True, errors=0, warnings=0`）
- 独立重算（`_audit/v2_audit_core.py` & `_audit/v2_deep_spot.py`）：`SUMMARY_STATS_JSON` 全部字段 0 误差；零 BOM；58 条 Markdown 链接零断链；`license` 非空（2 条 `not_reported`）；`L4=0`；`is_multimodal ↔ sync` 零冲突。
- **8 个衍生/子集去重标记独立核实无误**：`physionet_mimic3wdb_matched`, `physionet_mimic_iii_ext_ppg`, `physionet_mimic_iii_ext_ca`, `physionet_bidmc`, `pulsedb`, `physionet_pulsedb_ext_synthetic`, `zenodo_mimic_perform`, `uci_cuffless_bp`（扣除 23,199 人 / 67,908.78 h / 2,407.5497 GB，精确得独立 `112,725` 人 / `3,028,820.61 h` / `7,439.2612 GB`，剔 `MMPD` `370.0 GB` 得 `7,069.2612`，再剔 `capnobase_long` `0.0422 GB` 得 `open_direct` `7,069.219`）。
- 实时 HTTP 抽检 + 缓存复核：`mimic3wdb` (`6.7 TB`, >3M h), `mimic4wdb` (`12.8 GB`, `198/200`), `vitaldb` (`95.4 GB`), `mc-med` (`70,545` 人, `83,623` 波形就诊, `rads.csv` 自由文本), `zenodo:23921320` (`open`, `other-nc`, `76` 文件, `62.7068 GB`), `zenodo:19099166` (`open`, `license=None`, `8` 文件, `6.6814 GB`, `DataUseAgreement_AuroraBPStudyData.pdf` 在列) + `aurorabp_participants.tsv` 实测 `1,221` 行（`diabetes=118, high_blood_pressure=434, coronary_artery_disease=14, previous_stroke=19, heart_failure=3, self_report_htn: managed=290/unmanaged=191`）, `butppg` (`3,888×10s=10.8h`, `50` 人, `203.3 MB`), `big-ideas-glycemic` (`34.1 GB`, A1C `5.2–6.4%`), `openox-repo` (`_ppg` 86 Hz `non-time-synced`, `Restricted Access`), `figshare:5459299` (`license=None`, `0.0024 GB`), `figshare:8869157` (`CC0`, `4.5537 GB`), `figshare:28136294` (`CC0`, `25.0361 GB`), `zenodo:3931963` (`restricted`, `license=None`), `uci:ppg-dalia` (`15` 人), `uci:wesad` (`15` 人), `auricle` (`107` 行, 降采样), `finger-pip` (notch+LPF), `brain-wearable-monitoring` (`SHA256SUMS` 20 纳入 + 8 排除), `multimodal-nback-music` (`5` 人), `wearable-device-dataset` (`36/30/31`), `wearable-exam-stress` (`10` 人, `60h`), `scientisst-move` (`17` 人), `in-gauge-and-en-gage` (`29` 人, `1415.56h`), `movers` (`45` 人), `borealis_capnobase_tbme` (缓存确认 `10.5683/SP2/NLB8IT`, `license=None`)。

### 驳回缺陷清单（需 R2 修复）
1. **P1 — `uci_wesad` 同步级别高估（`L3→L2`）**：自身 `sync_evidence_notes` 写明为胸带 RespiBAN (700 Hz) + 腕表 Empatica E4 (64 Hz) 两套独立无线设备同步打包，非同一硬件时钟；请下调为 `L2_same_subject_or_session_name`（同步对齐 `multimodal-psg-eog`）。另 `physionet_in_gauge_en_gage` 若保留 `'Environment'`（教室气象站 5 min 日志）在 `modalities_present`，同样建议改为 `L2`（或注明 `L3` 仅针对 E4 内部流）。
2. **P1 — `audit_ppg.py` 数值校验漏检 `NaN`/`Inf`**：独立对抗测试 `_audit/v2_neg_controls.py` 注入 `storage_gb_declared=float("nan")` **未被拦截**（第 2012 行 `r[nf] < 0` 对 `NaN` 为 `False`）。请补 `not math.isfinite(r[nf])` 并加入阴性对照（升级为 `12/12`）。
3. **P2 — 报告第 6 节文字过期**：`PPG_公开数据集调研.md` 第 240 行（`audit_ppg.py` 第 2232 行生成）写「`10` 个阴性对照」，但脚本实际执行 `11` 个（加完 `NaN` 后请同步改为 `12` 个）。
4. **P2 — 增强备注（非阻塞）**：
   - `physionet_neuro_stress_resilience_hci` 官网同时写「`Each MATB-II session lasted 30 minutes`」与「6 条件 × 每条件 6 分钟 (=36 分钟)」，`17.50 h` 忠实对应 30 分钟，建议备注该页面内部差异。
   - `audit_ppg.py` 当前未对 `evidence_excerpt` 做缓存子串校验（本次已人工/脚本实盘抽检无造假），如需进一步加固可后续补。
   - 跨轨口径说明：`physionet_mimic3wdb_matched`/`mimic4wdb` 标 `has_diagnostic_text=False` 比 `multimodal-psg-eog` 更严谨（波形库本身不含病历文本，需另过临床库凭据），已要求 `multimodal-scout` 在其文档中明确区分。

---

## Round 2 — `ppg` (`#41`, `ppg-scout`) — **VERIFIED PASS**

- **实测退出码（`python -B`）：**
  - `audit_ppg.py --self-test` → `0`（`55 records, 30 schema fields, JSONL==TSV==MD exact match, zero BOM, 13/13 negative controls rejected`）
  - `_audit/verify_modality_pack.py --dir ppg --jsonl ppg_datasets.jsonl --tsv ppg_datasets.tsv --md PPG_公开数据集调研.md --expected-modalities PPG --check-urls -1 --out-json _audit/v2_ppg_r2_vmp.json` → `0`（`rows=55, tsv_parity=True, errors=0, warnings=0`）
  - `_audit/v2_neg_controls.py` → `0`（`PPG NC TOTAL 6/6`，含原漏检 `nan_storage_gb` 现已拦截）
  - `_audit/v2_ppg_r2_check.py` → `0`（验证 `uci_wesad`、`physionet_in_gauge_en_gage` 均下调为 `L2_same_subject_or_session_name`；`nan_gb`/`inf_hrs`/`neg_inf_sub`/`null_lic` 全拦；`physionet_neuro_stress_resilience_hci` 已注 `30 min vs 36 min` 差异；报告已更新为 `13 个阴性对照` 且 4 文件零 BOM）
- **核心基准（独立核实一致）：** `55` 条（`47` 独立 + `8` 衍生/子集去重标记无误）；`access_tier={'open_direct':44,'credentialed_dua':4,'open_registration':3,'restricted_application':4}`；`sync={'L0':1,'L1':2,'L2':15,'L3':37,'L4':0}`；`multimodal=54`, `has_diagnostic_text=1` (`physionet_mc_med`), `null_license=0`；独立已披露规模 `112,725` 人 / `3,028,820.61 h` / `7,439.2612 GB/GiB`（剔 `MMPD` `7,069.2612`，`open_direct` `7,069.219`）。
- **备注：** `audit_ppg.py` 未做 `evidence_excerpt` 缓存逐字匹配（已实盘抽检核心记录无造假，非阻塞）。

---

## Round 2 — `multimodal-psg-eog` (`#44`, `multimodal-scout`) — **VERIFIED PASS**

- **实测退出码（`python -B`）：**
  - `audit_multimodal.py --check --self-test` → `0`（`111` 行、30 字段有序、语料 `2,118,902` 字符逐字命中 `111/111`、JSONL==TSV==MD `STATS`、零 BOM、`10/10` 阴性对照全拦）
  - `_audit/verify_modality_pack.py --dir multimodal-psg-eog --jsonl multimodal_datasets.jsonl --tsv multimodal_datasets.tsv --md Multimodal_PSG_EOG_公开数据集调研.md --expected-modalities PSG_Multimodal,Multimodal_Autonomic,EOG --check-urls -1 --out-json _audit/v2_mm_r2_vmp.json` → `0`（`rows=111, tsv_parity=True, errors=0, warnings=1` 仅 `zenodo:15900394` `dod-h`/`dod-o` 共用 URL）
  - `_audit/v2_neg_controls.py` → `0`（`MM NC TOTAL 10/10`, `PPG NC TOTAL 6/6`, `ALL HARD NCs: MM=True, PPG=True`）
  - `_audit/v2_mm_r2_check.py` → `0`（全部 9 项 P1 + 全部 P2 断言通过；零过期 R1 字符串；189 条 MD 链接零断链；5 文件零 BOM；独立重算完全一致）
- **R1→R2 闭环验证（9/9 P1 + P2）：** `nsrr:rasp` (`1637` 晚，注 `17,789` 总 EDF 含 GEI `16,116` 碎片)、`physionet:mc-med` (`70,545` 人 / `83,623` 波形就诊 / `has_diagnostic_text=true` / `mixed`)、`bdsp:icare-v2` (`1,020` 人 `607/107/306` / `n_recordings=null`)、`physionet:finger-pip-database` (`preprocessed_declared`)、`physionet:auricle` (`preprocessed_declared` / `107` 记录)、`physionet:wearable-device-dataset` (`36` 人)、`physionet:brain-wearable-monitoring` (`20` 人)、`physionet:multimodal-nback-music` (`5` 人)、`nsrr:nchsdb`/`disecad`/`luna-grins` 补标 `non-commercial use only`、`in-gauge-and-en-gage` (`29` 人 / `1415.56 h`)、`wearable-exam-stress` (`10`)、`scientisst-move-biosignals` (`17`)、`movers` (`45`)、`riccadsa` Embla A10 PSG 说明、`sleep-dep-hemo-cog` 未纳入声明、注释 `8→10`。
- **核心基准（独立重算一致）：** `111` 条（轨内唯一 `104` / 跨轨重叠标记 `28` / 严格非跨轨唯一 `78`）；`access_tier={'open_direct':62,'open_registration':3,'credentialed_dua':36,'restricted_application':10}`；`sync={'L0':6,'L1':3,'L2':34,'L3':68,'L4':0}`；`raw_or_processed={'raw_declared':74,'mixed':30,'preprocessed_declared':4,'derivative_declared':2,'unknown':1}`；`multimodal=105`, `diag_text_count=6`, `bh_count=44`（现役 `43`），`bh_l3=36`；去重已披露规模 `143,577` 人 (`83/104`) / `198,945` 记录 (`58/104`) / `2,281.36 h` (`5/104`) / `7,790.2981 GB` (`55/104`, `open_direct` 同值，`gb_non_cross=890.004`)。
- **跨轨对账（22 个归一化共用 URL vs `ppg`）：** `access_tier`、`sync_evidence_level`、`n_subjects`、`storage_gb_declared` 现已 **0 冲突**；仅余口径粒度差异（`ppg` 对协议算出的小时/记录数填空 vs `multimodal` 仅采页面直报值，以及 `mimic3wdb-matched`/`mimic4wdb` 跨库关联文本标志），已标注供 `master-synthesis` 统一。
- **观测边界声明：** `sleepdata.org` 本机实时连接超时（`urllib` 与 `curl --max-time 10` 均 timeout），NSRR 项系基于 `cache/nsrr_clean.json`（55 键）复核；PhysioNet / Zenodo / Figshare / BDSP / UCI 均实时 HTTP 200 验证。

---

## Round 1 — `release-bundles` (`#54`, `ecg-scout`) — **REJECT（1 项真实漏脱敏人名 `临床发现方向`，其余安全/完整性门禁全绿）**

- **目标：** `<local-workspace-path>`
- **独立扫描器（`_audit/v2_release_audit.py`，`--self-test` 前期 6/6 负例）：**
  - `gh_repo`：`67` 文件、`16,906,171 B`、`1,252` MD 链接零断链；`hf_repo`：`66` 文件、`16,903,459 B`、`1,239` MD 链接零断链；最大单文件 `4,292,817 B`（`4.09 MiB` ≤ `25 MiB`）；`GH - HF = {'.gitignore'}`，共享文件仅 `README.md` 不同。
  - **已通过：** 零密钥/Token、零本机盘符路径（`audit/verify_modality_pack.py:321-322` 的 `file:///` 系通用链接检查代码，误报排除）、零禁入目录/文件、零 UTF-8 BOM、零 Python AST 语法错、含 `.tsv.gz` 与全部 Parquet 字符串/列表列内容扫描、两份 Parquet 细胞级与 JSONL 完全一致（`master: 937×37` `246,240 B`、`fm: 36×24` `26,027 B`）、HF YAML 头可 `yaml.safe_load` 合法解析且双 config 文件均存在、双端首页指标与 `master_summary_stats.json` 逐位一致。
- **驳回缺陷（需极小修补后重建）：**
  1. **P1 — 漏脱敏人名 `临床发现方向`**：`modalities/multimodal-psg-eog/Multimodal_PSG_EOG_公开数据集调研.md` 与 `modalities/multimodal-psg-eog/audit_multimodal.py` 残留 `（服务下游临床发现需求）`（`核心同步方向`/`缺模态与临床文本方向`/`clinical discovery track` 已清，漏了 `临床发现方向`）。请在 `prepare_release.py` 的 `sanitize_copy()` 中一并脱敏（如改为 `（服务下游临床发现需求）`），并加入 `--verify-release` 黑名单防复发；不动源文件。
  2. **P2 建议顺手修（非阻塞）：** `hf_repo/README.md` 顶部补充自引用规范链接 `https://huggingface.co/datasets/KennySimpson/MultiBioSignal-Data-Inventory`；若方便可一并柔化少量 `启动会`/`立项会`/`面向研究规划的 5 句核心结论` 文案。

---

## Round 2 — `release-bundles` (`#56`, `ecg-scout`) — **VERIFIED PASS**

- **目标：** `<local-workspace-path>`
- **独立复核命令与真实退出码（`python -B`）：**
  - `_audit/v2_release_audit.py --gh ... --hf ... --out-json _audit/v2_release_audit_r2.json` → 原始退出码 `1`，经逐行核验 **仅命中 3 处无害字面量误报**（`audit/verify_modality_pack.py:321-322` 通用 `target.startswith("file:///")` 校验逻辑 + `audit/verification_log_2.md:88` 本日志引用说明），**零真实泄漏、零 P0/P1**。
  - **独立人名/私词补扫（GH + HF 全量文本文件）：** `临床发现方向|临床发现方向|核心同步方向|缺模态与临床文本方向|clinical discovery track|三位导师|数据盘点组|数据盘点组|临床发现组` → `[]`（0 命中）。
  - **核心完整性与合规核实：**
    - `gh_repo`：`67` 文件、`16,908,169 B`、`1,252` MD 链接零断链；`hf_repo`：`66` 文件、`16,905,510 B`、`1,240` MD 链接零断链；最大单文件 `4,292,817 B`（`4.09 MiB` ≤ `25 MiB`）；零 UTF-8 BOM、零 Python AST 语法错、零禁入目录/文件（无 `cache/`/`_cache/`/`audit-cache/`/`__pycache__/`/`meetings/`/`internal-review/`/`.git/`/`*.m4a`/`*.docx`/`*-interim*` 文件）。
    - 零密钥/Token、零本机盘符路径（`<local-repo>`, `<local-workspace>`, `<LOCAL_WORKSPACE_DIR>/PI-Data`, `<local-home>`, `C:\ProgramData`）、零 `kickoff session`/`项目立项纪要`/`issue-tracker`/`research workspace`/`team channel`/`pi.sqlite`/`WS-*`/`Lyra`（已覆盖 `.tsv.gz` 解压与 Parquet 字符串/列表列）。
    - Parquet 细胞级与 JSONL 完全一致：`master/master_datasets.parquet` (`937×37`, `246,240 B`)、`benchmarks/prior-fm-benchmarks/prior_fm_benchmarks.parquet` (`36×24`, `26,027 B`)。
    - `hf_repo/README.md` YAML frontmatter 合法解析且双 config 文件均存在，顶部已补齐 GH 与 HF 双向规范链接；双端首页数字与 `master/master_summary_stats.json` 逐位一致（`937`, `819`, `3,725,162.67`, `725,162.67`, `691,631.47`, `85,470.85`, `47,467.08`, `244`, `36`）。
- **结论：** 允许进入 maintainer 确认后的远端创建/发布步骤（本审计未执行任何远端操作）。




