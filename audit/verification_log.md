# MultiBioSignal 公开生物信号盘点 · 独立红队复核日志（`_audit/`）

- 复核角色：`@verifier`（`Author ≠ Verifier`，对所有作者目录严格只读）
- Python 解释器：`python`（Python 3.13.5）
- 编码规范：UTF-8 无 BOM
- OpenNeuro 历史产物基线哈希快照：`openneuro_historical_baseline.json`（历史留档，未入公开包）（已于开场锁定 9 个历史文件字节数与 SHA-256）

## 轨道复核总表

| 轨道 | 目录 | 作者 | 轮次 | 结论 | 记录数 | 关键缺陷/备注 | 复核时间 (UTC) |
|---|---|---|---|---|---|---|---|
| `openneuro-eeg` | `data-inventory/openneuro-eeg/` | `@openneuro-pairing` | R2 | **VERIFIED PASS** | 488 / 103,656 | #10/#11/#14 全部闭环；历史基线 9/9 SHA-256 未改；8 条套件命令 + R2 `export_master_summary.py --self-test` + `independent_openneuro_audit.py` 全 exit 0（0 issues, 0 warnings） | 2026-12-21T19:10Z |
| `eeg-other` | `data-inventory/eeg-other/` | `@eeg-other` | R3 | **VERIFIED PASS** | 75（独立 64 / 非 PSG 54） | R3 `bdsp_icare` 同步 `1020` 例（`607/107/306`）已实盘核实；`audit_eeg_other.py --self-test` (0)、`verify_modality_pack.py` (0, `errors=0`)、`audit_eeg_other_deep.py` (0, 算术 21/21 `mismatches=0`, 独立总人数 `143,607`) | 2026-12-21T19:31Z |
| `ecg` | `data-inventory/ecg/` | `@ecg-scout` | R1 | **VERIFIED PASS** | 116（独立 82 / Phase1 开放 74） | `audit_ecg.py --self-test` (0, 10 阴性对照)、`verify_modality_pack.py` (0, `errors=0`, 5 预期警告)、`audit_ecg_deep.py` (0)；20 大 URL 与 HEEDB/MIMIC-IV-ECG/ICENTIA11K/PTB-XL/EchoNext/UKB 等一手页实测吻合 | 2026-12-21T19:16Z |
| `ppg` | `data-inventory/ppg/` | `@ppg-scout` | — | 待提交 | — | — | — |
| `emg` | `data-inventory/emg/` | `@emg-scout` | R1 | **VERIFIED PASS** | 52（骨骼肌独立 45 + EHG/MMG 6 + `ds005873` 1） | `audit_emg.py --self-test` (0, 13/13 阴性对照)、`verify_modality_pack.py` (0, `errors=0, warnings=0`)、`audit_emg_deep.py` (0, 23/23 算术 `mismatches=0`)；20 大 URL + Meta LICENSE + PhysioNet 权限/容量逐项实测吻合 | 2026-12-21T19:19Z |
| `multimodal-psg-eog` | `data-inventory/multimodal-psg-eog/` | `@multimodal-scout` | — | 待提交 | — | — | — |
| `compute-sizing` | `data-inventory/compute-sizing/` | `@openneuro-pairing` | R1 | **VERIFIED PASS** | OpenNeuro 干跑 | `compute_estimator.py --self-test` (0)、`test_compute_estimator.py` (0, 10/10)、手算闭式 `6ND+12LdsD+2ND` 与表 4.1–4.3 逐位一致；6 个独立阴性对照全拦；4 卡稠密 BF16 峰值（含 RTX 5090 `209.5 TFLOPS` FP32 累加）已在线核实 | 2026-12-21T19:15Z |
| `prior-fm-benchmarks` | `data-inventory/prior-fm-benchmarks/` | `@openneuro-auditor` | R1 | **VERIFIED PASS** | 36 模型（24 字段） | `audit_prior_fms.py --self-test` (0, 8/8 阴性对照 + `_cache/` 逐字校验)、`_audit/audit_prior_fms_deep.py` (JSONL==TSV 0 误差、无 BOM、零断链、12/12 主 URL HTTP 200 + `sleepfm-v2-public` 404 核实) | 2026-12-21T19:22Z |
| `other-biosignals` | `data-inventory/other-biosignals/` | `@eeg-other` | R1 | **VERIFIED PASS** | 40（+OpenNeuro GQL `iEEG=76/NIRS=33/MEG=69`） | `audit_other_biosignals.py --self-test` (0, 11/11 阴性对照)、`verify_modality_pack.py` (0, `errors=0`, 2 轻微警告：SWEC 共用入口 + PhysioNet 瞬时 502)、`audit_other_bio_deep.py` (0, 算术 `mismatches=0`)；实时 GQL 与 CirCor/EPHNOGRAM/e2tpehg 等吻合 | 2026-12-21T19:21Z |
| `master-synthesis` | `data-inventory/master-synthesis/` | `@openneuro-pairing` | R2 | **VERIFIED PASS** | 937 / primary 819 | R1 5 组同 DOI/子集双计与纯 RR 隔离全部闭环；`build_master_catalog.py --self-test` (0)、`test_master_catalog.py` (0, 4/4)、`_audit/audit_master_synthesis.py` (0, **`0 errors, 0 warnings`**)；`JSONL==TSV==CSV==Parquet` 往返无误；零 URL/DOI 真实碰撞 | 2026-12-21T19:37Z |

## 逐轨道复核回执

### 1. `openneuro-eeg` — R2 **VERIFIED PASS**（2026-12-21T19:10Z）
- 历史基线保护：`verify_openneuro_baseline.py` → exit `0`（9/9 文件字节与 SHA-256 完全未变）。
- 全部校验命令（`python -B`，直取退出码）：
  - `audit_pairing.py --self-test` → `0`（8/8）
  - `test_audit_pairing.py` → `0`（18/18）
  - `audit_channels.py` → `0`（25/25）
  - `audit_inventory.py --self-test` → `0`
  - `verify_full_audit.py` → `0`
  - `verify_full_audit.py --record-metadata-only` → `0`
  - `render_full_audit.py --check` → `0`
  - `render_full_audit.py --record-metadata-only --check` → `0`
  - R2 `export_master_summary.py --self-test` → `0`（1 正 + 6 阴性对照）
  - 独立审计 `_audit/independent_openneuro_audit.py` → `0`（`0 issues, 0 warnings`）
- 独立阴性对照注入：`verify_physio_full` 拦截重复 `Columns` 与 `StartTime=-1e8` 边界；`verify_pure_candidate_tree` 拦截 `fnirs/` 假纯候选。
- 核心实测数字：`488` 套 / `103,656` 主文件（剔 `ds007216` 1 个 `._*.vhdr`）/ `30.0761 TB` / 连续非派生声明 `22,981.1617 h`；跨集重复 `41` 套 / `1,256` 负载 / `681` 完整单元 / `41` 对（含 `MD5E-`：`ds002791↔ds003420` 92、`ds002833↔ds003421` 78）；集内重复 `32` 套 / `104` 组；`SoftwareFilters`：`listed=4,940, none-claimed=2,016, not-declared=96,700`（`0` 嵌套 null 漏网）；`physio`：`eeg-linked-metadata=910`（4 套：`ds006374` 705、`ds006768` 203、`ds005872` 1、`ds007338` 1）、`eeg-name-match-only=788`（含 `ds005540` 20 条 Unix Epoch 拦截）、`ambiguous=72`、`no-eeg-match=2,282`；`physio_json_coverage`：`valid-json=4,016, outside-fetch-allowlist=36`；冲突细分：`eeg-count-only=12,998` + `aux-count-involved=3,629` = `16,627`；纯候选 `93` 套（不含 `ds004588/6593/7114/4502/8859`）；非 `beh` 模态 `54` 套；`openneuro_eeg_summary_for_master.jsonl`：`access_tier={'open_direct':488}`, `recording_type={'continuous':360,'epoched':16,'mixed':4,'unknown':108}`, `sync_evidence_level={'L0':332,'L1':5,'L2':33,'L3':118}`, `L4=0`。
- R1 修复记录：R1 在 `export_master_summary.py` 检出 28 行 `mm=False` 矛盾 `L2`、2 行非规范 `access_tier`、9 行非规范 `recording_type`；R2 已全部修毕并加自测强断言。

### 2. `eeg-other` — R2 **VERIFIED PASS**（2026-12-21T19:11Z）
- 实测命令与退出码（`python -B`）：
  - `audit_eeg_other.py --self-test` → `0`（10 阴性对照全拦，含新增 `null_license_rejected`）
  - `_audit/verify_modality_pack.py --dir eeg-other ...` → `0`（`PASS`, `rows=75`, `tsv_parity=True`, `errors=0`, `warnings=2` 仅 TUH/BNCI 共用总入口 URL）
  - `_audit/audit_eeg_other_deep.py` → `0`（`SUMMARY_STATS_JSON` 21/21 独立重算 `mismatches=0`；`license=None` 0 行）
- 一手实时抽检（18 站点/API）：确认 `physionet_i_care` 页面原文 `The files for this project are no longer available.`、`tuh_tueg` `We no longer distribute reports with our corpora`、`bdsp_heedb` `125,602 / 329,093`、`bdsp_icare` `607 / 36,117`、`bdsp_sparcnet`/`ceeg_sah`/`dreamt`/`jsmf-access` 属 `"Restricted Access"`（注册+在线 DUA、无 CITI，归 `open_registration` 准确）、`figshare_stieger2021` API `license=None`（如实写 `"not_reported"`）、`zenodo_helsinki_neonatal`、`challenge-2018`、`bigp3bci`、`nch-sleep`、`hbn_eeg`（注：`zenodo_dreyer2023` 本机直连 HTTP 403 反爬，不判错）。
- 核心基准：`75` 条（`open_direct=46, open_registration=9, credentialed_dua=13, restricted_application=7`；`raw_declared=47, mixed=17, preprocessed_declared=3, derivative_declared=5, unknown=3`；`multimodal=44`, `has_diagnostic_text=1` [`bdsp_heedb`], `L4=0`；`sync=L0:31/L1:1/L2:18/L3:25`）；去重独立非 OpenNeuro `64` 套（≥143,194 人 / ≥1,591.6 h / ≥1,195.62 GiB/GB）；剔活跃 PSG 后 `54` 套（≥137,395 人 / ≥860.60 GiB/GB）。`physionet_eegmmidb` ↔ `ds004362`、`hbn_eeg` ↔ OpenNeuro 11 版已显式标明去重。
- **R3 跨轨对齐（2026-12-21T19:31Z，VERIFIED PASS）**：`bdsp_icare` 更新为 `n_subjects=1020`、`n_recordings=null`（实盘命中 `1,020/607/107/306/36,117`）；`audit_eeg_other.py --self-test` (0)、`verify_modality_pack.py` (0, `errors=0, warnings=2`)、`audit_eeg_other_deep.py` (0, 21/21 `mismatches=0`)；更新后 `sum_subjects_all=147,679`、独立 `64` 套 `143,607`、剔活跃 PSG `54` 套 `137,808`。

### 3. `compute-sizing` — R1 **VERIFIED PASS**（2026-12-21T19:15Z）
- 实测命令与退出码（`python -B`）：`compute_estimator.py --self-test` (0)、`test_compute_estimator.py` (0, 10/10)、`_audit/audit_compute_sizing.py` (0，手算闭式 `C32/1B/3x` = `6.833530e+19 FLOPs`, `H100@0.35=54.84 h` 逐位吻合 + 6 个独立阴性对照全拦)。
- NVIDIA 白皮书核实 `RTX_5090_32GB` 稠密 BF16 FP32 累加为 `209.5 TFLOPS`（`419` 为稀疏/FP16 累加）；无 BOM、零断链。P2 提示：`act_gb` 仅含层输入检查点，未含 CUDA 上下文/单层峰值缓冲。

### 4. `ecg` — R1 **VERIFIED PASS**（2026-12-21T19:16Z）
- 实测命令与退出码（`python -B`）：
  - `audit_ecg.py --self-test` → `0`（10/10 阴性对照）
  - `_audit/verify_modality_pack.py --dir ecg ... --check-urls 20` → `0`（`PASS`, `rows=116`, `tsv_parity=True`, `errors=0`, `warnings=5`：仅 4 个预期 `phantom_synthetic` + `challenge-2020`/`cpsc-2018` 共用门户 URL）
  - `_audit/audit_ecg_deep.py` + 定向实盘复核 → `0`
- 实盘核实：`heedb-bdsp` v5.0 (`10,608,417+998,844=11,607,261`, `1,818,247+349,548=2,167,795`, `Credentialed Access`)、`mimic-iv-ecg` (`Open Access`, `ODbL 1.0`, `800,000`, `90.4 GB`)、`icentia11k-continuous-ecg` (`Open Access`, `NonCommercial`, `1.1 TB`, `541,794×1,048,577/250/3600=631,236.36 h`)、`ptb-xl` (`21799/18869`, `CC BY 4.0`)、`echonext` (`Restricted Access`, `100,000`)、`ukb-ecg-20205` (`95,069/109,480`)、`but-cgm` (`60.5 GB`)、`ecg-arrhythmia` (`45,152`)、`mimic3wdb` (`67,830`, `6.7 TB`)；4 个 `phantom_synthetic` 隔离清晰；零 `open_direct`/`credentialed_dua` 错标；无 BOM、零断链。
- 核心基准：`116` 条（`open_direct=99, open_registration=5, credentialed_dua=8, restricted_application=4`；`short_snapshot=50, continuous=52, epoched=9, mixed=4, unknown=1`；`multimodal=39, has_diagnostic_text=12, L4=0`）；全层级独立真实波形 `82` 套；Phase 1 独立 `open_direct` `74` 套（`8,403.83 GiB` / `1,949,038` 条 / `554,688` 人 / 已知 `634,888.30 h`，其中 `short_snapshot=28` / `1,318,994` 条 / `161.51 GiB`，`continuous=40` / `620,975` 条 / `8,151.34 GiB` / `632,164.70 h`）；原始重叠相加 `11,096.49 GiB`。

### 5. `emg` — R1 **VERIFIED PASS**（2026-12-21T19:19Z）
- 实测命令与退出码（`python -B`）：
  - `audit_emg.py --self-test` → `0`（13/13 阴性对照全拦）
  - `_audit/verify_modality_pack.py --dir emg ... --check-urls 20` → `0`（`PASS`, `rows=52`, `tsv_parity=True`, `errors=0`, `warnings=0`）
  - `_audit/audit_emg_deep.py` → `0`（`SUMMARY_STATS_JSON` 23/23 `mismatches=0`；无 BOM、零断链）
- 实盘抽检：20 大 URL（19×200 + 1×202 Figshare）；Meta `emg2pose`/`emg2qwerty` `LICENSE` 原文证实 `CC-BY-NC-SA-4.0`；`hd-semg/2.0.0` (`Open Access`, `142.8 GB`, `2048 Hz`)、`hand-kinematics-semg/1.0.0` (`Restricted Access→open_registration`, `448 ch`, `55.1+40.1+18.7=113.9 GB`)、`scai-sci-gait/1.0.0` (`Contributor Review`+CITI→`credentialed_dua`)、`multimodal-gait-dataset`、`e2tpehg-db`、`grabmyo` 全部吻合。
- 核心基准：`52` 条（骨骼肌/语音/针电极/步态独立非 OpenNeuro `45` 套 + `ds005873` 1 + 子宫 EHG 5 + MMG 1）；`open_direct=47, open_registration=4, credentialed_dua=1, restricted_application=0`；`raw=14, preprocessed=10, mixed=9, derivative=1, unknown=18`；`multimodal=32, has_diagnostic_text=0, L4=0, null_license=0 (not_reported=15)`；独立骨骼肌 ≥`2,562` 人 / ≥`828.32 h` / ≥`2,062.92 GB`（`open_direct` ≥`1,944.50 GB`）。Ljubljana EHG 4 库同源、`Ninapro DB9` 剔除与 `ds005873` 跨轨重叠均已清晰披露。

### 6. `other-biosignals` — R1 **VERIFIED PASS**（2026-12-21T19:21Z）
- 实测命令与退出码（`python -B`）：
  - `audit_other_biosignals.py --self-test` → `0`（11/11 阴性对照全拦）
  - `_audit/verify_modality_pack.py --dir other-biosignals ... --check-urls 15` → `0`（`PASS`, `rows=40`, `tsv_parity=True`, `errors=0`, `warnings=2`：SWEC 共用入口 + PhysioNet `ecg-spider-clip` 瞬时 502）
  - `_audit/audit_other_bio_deep.py` + `_audit/check_ob_quick.py` → `0`（`SUMMARY_STATS_JSON` 算术 `mismatches=0`；无 BOM、零断链）
- 实时核实：OpenNeuro GraphQL 精确返回 `ieeg=76, nirs=33, meg=69`；`circor-heart-sound/1.0.3` 实测 `5272 heart sound / 1568 subjects`；`ephnogram`、`e2tpehg-db` 吻合。跨轨重叠 `ds004752/4514` (`10.23+24.15=34.38 GB`, 剔重后 `4,652.44 GB`)、`e2tpehg-db`（子宫 EHG 与 `emg` 重叠）与 `ephnogram/senssmarttech/cebsdb/charisdb` 均已标注。
- 核心基准：`40` 条（`iEEG=9, PCG=7, fNIRS=6, MEG=6, RESP_EDA_Other=12`；`open_direct=33, open_registration=4, credentialed_dua=2, restricted_application=1`；`multimodal=25`, `has_diagnostic_text=0`, `L4=0`, `null_license=0 (not_reported=2)`；累加 ≥`7,190` 人 / ≥`3,301.12 h` / ≥`4,686.82 GiB/GB`，`open_direct` ≥`3,686.82 GiB/GB`）。

### 7. `prior-fm-benchmarks` — R1 **VERIFIED PASS**（2026-12-21T19:22Z）
- 实测命令与退出码（`python -B`）：
  - `audit_prior_fms.py --self-test` → `0`（36 模型、`verbatim _cache/` 核验、8/8 阴性对照全拦）
  - 独立核验 `_audit/audit_prior_fms_deep.py`：4 个交付文件均 UTF-8 无 BOM、零断链、`JSONL==TSV` 0 误差、`SUMMARY_STATS_JSON` 全字段独立重算一致（注：深度脚本因 MD 表格渲染 `model_name` 而非 `model_id` 及 json 标签格式差异产生非实质性正则告警，人工逐行复读 MD 第 1–131 行确认全部 36 模型与 `SUMMARY_STATS_JSON` 完全对应）。
- 实盘抽检：12/12 `primary_url` HTTP 200（`labram`, `cbramod`, `fome`, `reve`, `sleepfm_v1`, `normwear`, `papagei`, `pulse_ppg`, `apple_wbm`, `emg2pose`, `brainwave_brant2`, `ecgfounder`）；证实 `zou-group/sleepfm-v2-public` HTTP 404、`arXiv:2609.06849` (`235,865`)、`arXiv:2402.10251` (`BrainWave`/`40,000`)、`PMC12443603` (`neuromotor`/`sEMG`)；`_cache/` 原文证实 `emg2pose` 论文写 `g5.48xlarge instances which have 8 x NVIDIA T4 GPUs`（P2 备注：真实 AWS `g5.48xlarge` 为 A10G，但作者按原文忠实引述）。
- 核心基准：`36` 模型（`EEG=15, ECG=6, PPG_Wearable=6, EMG=3, PSG_Multimodal=6`；`public_only=19, mixed_public_private=8, private_or_proprietary=8, restricted_clinical_cohort=1`；`n_with_declared_hours=23`, `max_public_only=79,910 h`, `max_mixed=2.00M h`, `max_private=2.50B h`, `n_with_declared_gpu_hours=8`）。

### 8. `master-synthesis` — R2 **VERIFIED PASS**（2026-12-21T19:37Z）
- 实测命令与退出码（`python -B`）：
  - `build_master_catalog.py --self-test` → `0`（5 阴性对照 + URL/DOI 去重 + 共享门户 + 合成隔离）
  - `test_master_catalog.py` → `0`（4/4 OK，含全 7 轨不变量与 Parquet 往返）
  - `_audit/audit_master_synthesis.py` → `0`（**`0 errors, 0 warnings`**）
- R1→R2 闭环：R1 独立 DOI 碰撞审计检出 `CASE`、`WAY-EEG-GAL`（10.34 GB）、`DEAP`、`MAHNOB-HCI` 4 组同 DOI 跨轨双计、`CODE-15/CODE-test` 与 `CODE-full` 同为 `canonical_primary` 及 `nsr2db/chf2db` 纯 RR；R2 全部修复，并切换 `vtac` 主行至全量 `ppg:physionet_vtac`（`1,713.1 h`），加 `unresolved_canonical_doi_collisions==0` 硬断言。
- 最终核验基准：`937` 行 × `37` 列（`canonical_primary=819, cross_track_duplicate=74, subset_or_derived=37, deprecated_or_removed=2, synthetic_or_non_waveform=5`）；全量 `3,348,449` 人 / `15,532,120` 记录 / `3,725,162.67 h` / `47,467.08 GB/GiB`；剔 MIMIC-III `3M h` 圆整 **`725,162.67 h`**（`open_direct` **`691,631.47 h`**）/ `40,767.08 GB/GiB`；严格可商用 `749/819` 套（剔 MIMIC-III `3M h` 后 **`85,470.85 h`**）；`sync={'L0':455,'L1':10,'L2':110,'L3':244,'L4':0}`；`multimodal=364, has_diagnostic_text=11`；57 组 URL 碰撞 `0` 残留，DOI 仅余 4 组合法同论文多子集/多队列（`Eye-BCI`, `Ninapro DB1-3`, `DOD-H/O`, `Ninapro DB4-5`）。无 BOM、零断链、无 smoke-test/草稿词残留。
