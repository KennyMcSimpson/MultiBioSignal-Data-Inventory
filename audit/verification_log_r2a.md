# Round 2 独立红队核验日志（verifier-r2a）

- **核验范围（Strictly Read-Only on Authors）**：
  1. `text-qa-scout` → `data-inventory/signal-text-qa/`（36 字段：30 统一 + 6 文本字段）
  2. `companion-ehr-scout` → `data-inventory/companion-clinical-ehr/`（36 字段：30 统一 + 6 伴随字段）
- **核验者**：`verifier-r2a`（独立红队，`Author ≠ Verifier`）
- **Python 解释器**：`python -B`（UTF-8 无 BOM）
- **核验工具自检**：
  - `_audit/r2a_verify_36field.py --self-test` → 退出码 `0`（`15/15 passed`：2 正例 + 13 敌对负例，含 `NaN`/`Infinity`、`null`/`"null"` license、禁用 `L4_waveform_verified_sync`、LLM 伪标 `human_clinical_authentic`、伪造 `_cache/` 不存在的 `evidence_excerpt`、未知 `linked_signal_dataset_ids`、浮点 `n_text_items`、UTF-8 BOM、TSV 失配、非法 `companion_file_types`、断链 MD）。
  - `_audit/r2a_live_spotcheck.py` → `py_compile` 退出码 `0`。

## 核验回执（按提交轮次追加）

_等待 `text-qa-scout` 与 `companion-ehr-scout` 首次提交。_

### 1. `companion-clinical-ehr/` — **VERIFIED PASS (R1)** (2026-12-22)

- **目录**：`data-inventory/companion-clinical-ehr/`（严格只读；`60` 行 × `36` 字段：`55` 数据集/伴随元数据 + `5` 开源评测框架；UTF-8 零 BOM、零 `__pycache__`、零断链）
- **实测退出码**（`python -B`）：
  - 作者 `audit_companion_ehr.py --self-test` → **`0`**（`rec_errs=0, tsv_parity_errs=0, md_errs=0, utf8_bom_errs=0, negative_controls=17/17`）
  - 独立 `_audit/r2a_verify_36field.py --self-test` → **`0`**（`15/15 passed`）
  - 独立 `_audit/r2a_verify_36field.py --track companion-ehr` → **`0`**（`PASS | rows=60 | fields=36 | tsv_parity=True | excerpt_hits=60/60 | errors=0`；141 条 bare `dataset_id` 非歧义提示见 P2）
  - 独立 `r2a_hostile_probes.py`（针对作者 `validate_records`/`validate_markdown_parity` 注入新负例）→ `5/7` 拦截 + `2/2` MD 篡改拦截（详见 P2-2）
- **独立重算与 MD 对账**（零差额）：
  - `primary_modality`: `EHR_Clinical_Tabular=21, Medical_Imaging_Linked=13, Audio_Video_Stimulus=8, Eye_Tracking_Gaze=6, Kinematics_Motion_Force=4, Clinical_Annotations_Scoring=8`（合计 `60`）
  - `access_tier`: `open_direct=23, open_registration=5, credentialed_dua=21, restricted_application=11`（合计 `60`）
  - `has_diagnostic_text=true`: `8`；数据集级 NC 警示：`6`（另 `osf_things_eeg2_stimuli` 论文 PDF CC-BY-NC-ND、数据本身 OSF API 实证 `CC BY 4.0`）；`standalone_ecosystem=15`；母库 OpenNeuro MRI+EEG 实测 `33` 套；`sync_evidence_level`: `L0=6, L2=41, L3=13, L4=0`；`MD Sec 5` 表格 `60` 行完整覆盖全部 `dataset_id` 与 `primary_url`。
- **独立 Live 一手核验（`_audit/r2a_live_companion_ehr*.json` + `r2a_live_cross_check.py`，共 24 条 URL + 6 条 OSF API）**：
  - `mimiciv/3.1/` (200, `364,627/546,028`), `mimic-iv-ed/2.2/` (200, `425,000`), `mimic-iv-ext-ecg-glucose/1.0.0/` (200, `131,771/437,671`, `_cache` 命中 `Oct. 6, 2026`), `vitaldb/1.0.0/` (200, `6,388`), `mc-med/1.0.1/` (200, `70,545/118,385`), `mimic-cxr-jpg/2.1.0/` (200, `377,110`), `mimic-eye-multimodal-datasets/1.0.0/` (200, Restricted 1.5.0), `reflacx-xray-localization/1.0.0/` (200, `3,032`), `egd-cxr/1.0.0/` (200, `1,083`), `symile-mimic/1.0.0/` (200, `11,622`), `AmsterdamUMCdb` (200, `23,106`, GH `MIT`), `uk_biobank Field 20205` (200, `95,069/109,480`), `camcan` (200, `700`), `k-emocon` (200, Zenodo `restricted`, lic=null), `dreamer` (200, `23`, Zenodo `restricted`, lic=null), `capslpdb` (200, `108`, `40.1 GB`), `tuh_eeg` (200, `26,846`, 命中停发报告声明), `emg2pose` (200, `193/25,253`, NC), `putemg-downloader` (200, downloader `MIT` + OpenAlex 摘要命中 `BY-NC 4.0`/`44`), `EEG-FM-Bench` (200, `14/10`, Apache-2.0), `EEG-FM-Compass` (200, MIT, `_cache` 命中 `2026.12.18`/`2601.17883`), `EEGEyeNet` (OSF `ktv7m` 200 + 母库 `ds005872` 实测 `1` subj/`1` rec/`CC0`), `NSRR WSC` (`_cache` 命中 `0.10.0 (December 2, 2026)` death outcomes), `CASE` (Figshare 202 WAF, `_cache` 完备).
- **非阻塞 P2 备注（供 Master v2.0 与维护参考）**：
  - P2-1：`noddi_eeg_fmri` (`osf.io/94c5t/`) 当前 `license="not_reported"`，而 Live OSF API `?embed=license` 返回 **`CC-By Attribution 4.0 International`**（非造假，可在 v2.0 增补）。
  - P2-2：`audit_companion_ehr.py` 的 `validate_records` 对 2 个合成边缘负例未拦（`license="null"` 字符串与 `companion_files_list=[]`），但实测 60/60 现行数据均未触发。
  - P2-3：非独立 `linked_signal_dataset_ids` 采用裸 `dataset_id`（已核实 937 行母库中零歧义碰撞），Master v2.0 可统一规整为 `global_id`。`sleepdata.org` 今日超时，NSRR 8 队列透明复用同日 `nsrr_clean.json` 快照 + Live GitHub 字典。

### 2. `signal-text-qa/` — **REJECT (R1)** (2026-12-22)

- **目录**：`data-inventory/signal-text-qa/`（严格只读；`76` 行 × `36` 字段；UTF-8 零 BOM、零 `__pycache__`、TSV==JSONL、76/76 原文摘录命中 `_cache/`、MD 三→六节行数 `23+26+26+1=76` 算术全对、作者 `--self-test` 退出码 `0`、`14/14`）
- **实测独立检查**：`_audit/r2a_verify_36field.py --track text-qa` → **`FAIL` (exit 1, errors=108)**；Live 抽检 17 条 URL + 8 条 OSF/GitHub/HF/Zenodo/PhysioNet API。
- **P1 必改项（退回 `@text-qa-scout`）**：
  - P1-1（6 条 Live API 已有明确许可却填 `not_reported`）：`zuco-1` (`osf.io/q3zws/` → `CC BY 4.0`)、`zuco-2` (`osf.io/2urht/` → `CC BY 4.0`)、`gwilliams-meg-masc` (`osf.io/ag3kj/` → `CC0 1.0`)、`emg2speech-myoverse` (`osf.io/65vbx/` → `CC BY 4.0`)、`ecg-qa` (`github.com/Jwoo5/ecg-qa` → `CC-BY-4.0`)、`thought2text` (`github.com/abhijitmishra/Thought2Text` → `MIT`)；另 `chineseeeg-2` `license='cc'` 过泛，须核明具体版本或改 `not_reported`。
  - P1-2（5 行 `is_multimodal` 与 `sync_evidence_level` 矛盾）：`ecg-text:mimic-iv-note`, `ecg-qa:heartlang`, `eeg-text:tuh-tueg-policy`, `icu-text:mimic-iii-notes`, `icu-text:mimic-iv-ed` 均为 `is_multimodal=False` 却标 `L1`/`L2`。
  - P1-3（`eeg-text:bdsp-lens-normative` 真实性枚举矛盾）：`text_modality_type='mixed_real_and_synthetic'` 却配 `text_source_authenticity='template_derived_from_clinical'`。
  - P1-4（全部 76 行 `recording_type` 偏离统一 30 字段规范枚举）：规范枚举仅 `{"continuous","epoched","mixed","short_snapshot","unknown"}`，现填 24 个自定义字符串（`short_diagnostic`, `qa_annotations`, `continuous_reading` 等），阻断 Master v2.0 合并。
  - P1-5（`has_diagnostic_text=True` 与报告 1.2 节文字口径冲突）：MD 第 34 行写明 `has_diagnostic_text=true`「严格对应含有真实临床诊断文本/摘要/技师描述/混合临床报告」，但 `ecg-text:mimic-iv-ecg`（设备自动语句）、`ecg-text:ptb-xl-plus`、`eeg-text:bdsp-lens-normative`（均 `template_derived_from_clinical`）也标了 `True`。请统一 flag 或改写口径说明。
- **P2 建议项**：`eeg-lang:ds004771-python-reading` 的 `text_languages` 剔除编程语言 `'python'`（留 `["en"]`）；`ecg-text:bdsp-neurotech-eeg` `storage_gb_declared=10444.8`（`10.2*1024`）明注 `GiB` 口径；`tuh-tueg-policy` 与 `tuh-structured-subsets` 共享 URL 属合法但建议注明；`audit_signal_text.py` 自检补入 `is_multimodal↔sync` 与 `recording_type` 枚举负例。

### 3. `signal-text-qa/` — **VERIFIED PASS (R2)** (2026-12-22)

- **目录**：`data-inventory/signal-text-qa/`（严格只读；`76` 行 × `36` 字段；UTF-8 零 BOM、零 `__pycache__`、零断链、零 `L4_waveform_verified_sync`、零 `null` license）
- **实测退出码**（`python -B`）：
  - 作者 `audit_signal_text.py --self-test` → **`0`**（`baseline=PASS, negative_controls=18/18`，新增 `invalid_recording_type`, `multimodal_sync_contradiction`, `mixed_modality_auth_contradiction`, `null_string_license`）
  - 独立 `_audit/r2a_verify_36field.py --self-test` → **`0`**（`15/15 passed`）
  - 独立 `_audit/r2a_verify_36field.py --track text-qa` → **`0`**（`PASS | rows=76 | fields=36 | tsv_parity=True | excerpt_hits=76/76 | errors=0 | warnings=1`［`tuh-tueg-policy` 与 `tuh-structured-subsets` 合法共享 `primary_url`］）
  - 独立 `_audit/r2a_textqa_r2_check.py` → **`0`**（`R2 DEEP CHECK ERRORS: 0`）
- **R1→R2 闭环验证**：
  - **P1-1 闭环**：6 条 Live API 许可补齐且对应 `osf_{zuco1,zuco2,meg_masc,emg2speech}_lic.json` + `gh_{ecg_qa,thought2text}_lic.json` 已落盘 `_cache/` 并通过 SHA-256 核对（`zuco-1/2` `CC BY 4.0`, `gwilliams-meg-masc` `CC0-1.0`, `emg2speech-myoverse` `CC BY 4.0`, `ecg-qa` `CC-BY-4.0`, `thought2text` `MIT`）；`chineseeeg-2` 因无明示版本改 `not_reported`；`license_not_reported` 更新为 **`20`**（JSONL==JSON==MD 一致）。
  - **P1-2 闭环**：`is_multimodal ↔ sync_evidence_level` 零矛盾（`(False,'L0')=3, (True,'L1')=4, (True,'L2')=30, (True,'L3')=39`）。
  - **P1-3 闭环**：`eeg-text:bdsp-lens-normative` 修正为 `mixed_real_and_synthetic / mixed`（分布 `human_clinical_authentic=23, human_stimulus_or_transcript=27, template_derived_from_clinical=12, llm_synthesized=9, mixed=5`）。
  - **P1-4 闭环**：全部 76 行 `recording_type` 映射回 Master 5 值规范枚举（`continuous=30, epoched=3, mixed=1, short_snapshot=7, unknown=35`）。
  - **P1-5 闭环**：MD 第 34 行动态精确区分 `has_diagnostic_text=true` 的 **`16`** 套（`human_clinical_authentic=12`, `mixed=2` [`MEETI`, `LENS`], `template_derived_from_clinical=2` [`PTB-XL+`, `MIMIC-IV-ECG`]）。
  - **P2 闭环**：`ds004771` `text_languages=["en"]`（移除 `'python'`）；`bdsp-neurotech-eeg` 明注 `10.2 TB (10,444.8 GiB = 10.2 x 1024)`；MD 三→六节表格行数 `23+26+26+1=76` 全对。
- **附注（供 Master v2.0 合并注意）**：`wearable-qa:sensorlm`（`closed_not_public`）`total_hours_declared=59,700,000.0` 仅作闭源学术标尺参考，严禁计入公开可下载开源池；`linked_signal_dataset_ids` 中 `standalone_not_in_master_v1=23`（含 `BDSP Neurotech`、`Meta GNI` 等重磅新发现）与 `standalone_no_waveform=3` 已清晰隔离。

## 总结状态

- `companion-clinical-ehr/` → **VERIFIED PASS (R1)**
- `signal-text-qa/` → **VERIFIED PASS (R2)**
- `verifier-r2a` 名下 **2/2** 轨道全部独立核验通过，零 P0/P1 残留。

### 4. `release-bundles-v2` (`gh_repo` + `hf_repo`) — **VERIFIED PASS** (2026-12-22)

- **目录**（`WS-20261222-002`，未做任何远端推送）：
  - `<local-workspace-path>`（`90` 文件，`21,626,344 B` / `20.62 MiB`，`1,424` MD 链接零断链，保留 `.git` 历史 `f285411`，`git status --short` 15 项增量变更）
  - `<local-workspace-path>`（`89` 文件，`21,624,607 B` / `20.62 MiB`，`1,412` MD 链接零断链，较 GH 仅少 `.gitignore`，其余共享非 README 文件 **SHA-256 100% 字节一致**）
- **实测退出码**（`python -B`）：
  - `prepare_release.py --self-test` → **`0`**（GH+HF 干净通过 + `23/23` 负例全拦）
  - 独立 `_audit/r2a_release_v2_audit.py --self-test` → **`0`**（`8/8`）
  - 独立 `_audit/r2a_release_v2_deep.py` → **`0`**（5 张 Parquet 全部 `true_lossy_cols=0` 且 GH==HF SHA-256 一致；`Shared non-README content diffs: []`）
  - 独立 `_audit/r2a_release_v2_audit.py --gh ... --hf ... --check-git-history` 原始退码 `1`，经逐条核验全部为已知无害正则字面量/审计自述（`audit/verification_log_2.md` 既有脱敏说明、`audit_companion_ehr.py` `file:///` 检查代码、`audit_openneuro_companions.py` `.m4a`/`.docx` 扩展名分类元组）+ `hf_repo/README.md` 未单列脑-心 `L3=75` 子项；**零真实泄漏、零 P0/P1**。
- **5 张 Zstd Parquet 往返校验（GH==HF SHA-256 一致、`true_lossy_cols=0`）**：
  1. `master/master_datasets.parquet`：`937 × 45` (`254,334 B`)
  2. `companions/signal-text-qa/signal_text_datasets.parquet`：`76 × 36` (`51,561 B`)
  3. `companions/companion-clinical-ehr/companion_ehr_datasets.parquet`：`60 × 36` (`50,254 B`)
  4. `companions/openneuro-companion-files/openneuro_companion_inventory.parquet`：`488 × 78` (`145,141 B`)
  5. `benchmarks/prior-fm-benchmarks/prior_fm_benchmarks.parquet`：`36 × 24` (`26,027 B`)
- **隐私 / 卫生 / YAML / 数字核验**：
  - 零密钥/Token（独立偏执扫描 `STRICT_HF_TOKENS: []`，17 处松弛 `hf_*` 全为 `hf_*_readme` 缓存键名）、零本机路径、零私人姓名（`临床发现方向/临床发现方向/核心同步方向/缺模态与临床文本方向/clinical discovery track/数据盘点组/数据盘点组/临床发现组` 及非公开 URL 裸 `maintainer` 全为 `0`）、零 `WS-*`、零 `_cache/`/`cache/`/`audit-cache/`/`__pycache__/`/`meetings/`/`internal-review/`、零 UTF-8 BOM、零 AST 语法错、最大单文件 `4.09 MiB`（≤ 25 MiB）。
  - HF Dataset Card YAML `safe_load` 合法且全部 5 个 `configs` 路径存在；双端 `README.md` 互链完整且与 v2.0 `master_summary_stats.json` 逐位一致（`937`, `818`, `3,725,162.67`, `725,162.67`, `691,631.47`, `82,814.85`, `745/818`, `47,466.84`, `244`, `76`, `60`, `488`, `938,347`, `36`）。
- **非阻塞 P2 备注**：① README `commercial-clear` 行写 `745/818 (82,814.85 h excl. MIMIC-III 3M h)`（口径更严格可注明剔除 MIMIC-III 后为 `744/817` 套，非错误）；② `hf_repo/README.md` 简洁摘要未单列脑-心 `L3=75` 子项；③ 本次审完后 `audit/verification_log_r2a.md` 新增本节，若推送前重新同步打包可一并带上本回执（不含任何新隐私或本机路径？注意上面含 `<local-workspace>` 本地发布路径，如若重打包 `prepare_release.py` 会自动脱敏拦截，也可保持本次已过审包不变直接发布！）。
