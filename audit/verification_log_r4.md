# Round 4 Red-Team Verification Log — `verifier-r4`

- **Verifier**: `verifier-r4` (independent hostile red-team verifier, `Author ≠ Verifier`; strictly READ-ONLY on `openneuro-non-eeg/`, `dandi-human-ephys/`, `hf-biosignal-hub/`, `live-rescue-audit/`, `hero-full-audit/`, `master-synthesis/`, `_publish/`, `live-download-audit/`, and all pre-existing `data-inventory/` & `<LOCAL_TEMP_DIR>/` folders)
- **Owned Files**: `data-inventory/_audit/verification_log_r4.md`, `data-inventory/_audit/r4_*.py`, `data-inventory/_audit/r4_*.json`
- **Python**: `python -B` (UTF-8 without BOM)
- **Independent Verification Harnesses Prepared**:
  - `r4_baseline_snapshot.py` — SHA-256 + stat baseline of all **3,026** pre-existing `data-inventory/` files and all **10** pre-existing `<LOCAL_TEMP_DIR>/` root entries (`r4_baseline_snapshot.json`, saved exit `0`).
  - `r4_verify_pack.py` — Reusable Round-4 hostile red-team validator (`--self-test` 11/11 negative controls passed: UTF-8 BOM, broken MD links, lossless JSONL==TSV==Parquet drift, sEEG `LAT1-LAT2` / bare `I` / `/mmHg` `o2` / `/mV` `Abdomen_*` / Empatica `HR.csv` / `patch_ACC_lat` false-L4 traps, non-human species regex, HF mirror-as-original & self-inclusion trap, `<LOCAL_TEMP_DIR>/` 30 GiB guard & leftover detector; plus live DANDI/HF API cross-checks and independent `<LOCAL_TEMP_DIR>/mbs_verify_tmp/r4_spotcheck/` re-download/re-decode spot-checker).

---

## Round 4 Track Verifications

### Track B — `dandi-human-probe` (`dandi-human-ephys/`, board #197) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `audit_dandi_human.py --self-test` → exit **`0`** (`11/11 negative + 2/2 positive PASSED, rows=27, funnel=987, L4=1, downloaded=6.9030GiB, BOM=0, H_tmp_exists=False, H_free=320.82GiB`).
  - `_audit/r4_baseline_snapshot.py --check` → exit **`0`** (`0 issues`; all 3,026 pre-existing files & 10 `<LOCAL_TEMP_DIR>/` entries untouched).
  - `_audit/r4_verify_pack.py track-b` → structural/encoding/link/parity checks **`0` defects** (`27 × 71` lossless `JSONL == TSV == Parquet`, all 30 canonical fields present, `0` UTF-8 BOM, `0` broken relative MD links, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/dandi` absent [`exists=False`], `<LOCAL_TEMP_DIR>/` free `320.88 GiB` ≥ 30 GiB; live DANDI API confirmed `24/27` explicitly `Homo sapiens - Human`, with the remaining `3/27` missing-species-pool rescues `000122`, `000571`, `001613` and `2/27` mixed-species isolates `000571`, `001347` independently audited below).
  - `_audit/r4_trackb_deep_audit.py` → exit **`0`** (**`ISSUES=0, WARNINGS=0, Live spot-checks verified=7/7, spot_clean=True`**):
    - **22/22 Summary JSON metrics** recomputed independently from `dandi_human_datasets.jsonl` (`0` mismatches); `27/27` raw `_cache/dandi_live_receipts.jsonl` parity (`0` mismatches); all key numbers verified in `DANDI_人类神经电生理NWB公开数据集实操调研报告.md`; `987`-dandiset funnel sum verified `287 + 622 + 19 + 25 + 7 + 27 == 987`.
    - **Master v3.0 anti-double-counting**: independently verified `0` DANDI mentions and `0` paper-DOI overlaps across all 937 Master v3.0 rows (`already_in_master_v3 = 0`).
    - **Excluded rat spoofs & edge cases confirmed live via DANDI API**: `000465` & `000554` both confirmed `Rattus norvegicus - Norway rat`; `001613` confirmed `9` movie stimuli & `0` NWB files; `001347` confirmed exact `152` mouse (`sub-m*`) vs `55` human (`sub-SD*=44, sub-H*=7, sub-h*=4`, `14.0641 GiB`).
    - **7 Independent Live S3 Re-Download, SHA-256 & Binary `h5py` Re-Decode Spot-Checks** (`<LOCAL_TEMP_DIR>/mbs_verify_tmp/r4_spotcheck/trackb/` deleted immediately after, `spot_clean=True`, `<LOCAL_TEMP_DIR>/` free `322.67 GiB`):
      1. `dandi_000122` (fNIRS rescued from missing-species pool): `sub-P3_ses-20200103T022038.nwb` (`8,817,320 B`, `sha_ok=True` `0d786d4c270fc02f`, NWB `2.3.0`, `(18875, 56) @ 7.8125 Hz`, `56/56` active channels).
      2. `dandi_000571` (mixed canine-human): `participants.tsv` (`sha_ok=True`, explicitly `6` `Canis lupus familiaris` `sub-c00..c05` + `1` `Homo sapiens` `sub-IMG`) + `sub-IMG/.../Ch1-000000.{tmet,tdat}` (`sha_ok=True`, strictly human subset).
      3. `dandi_000954` (FALCON H1): `sub-HumanPitt-held-in-minival_ses-19250113T121303.nwb` (`922,184 B`, `sha_ok=True`, `Homo sapiens`, `units=176`, independently confirmed `OpenLoopKinematics` `rate=0.02` `dt`-as-`rate` metadata bug).
      4. `dandi_001333` (PESD synthetic): `sub-healthy-simulated-lfp_ses-162_ecephys.nwb` (`822,640 B`, `sha_ok=True`, independently confirmed `Simulated Cortico-basal-ganglia network` → properly segregated as `synthetic_or_non_waveform`).
      5. `dandi_002055` (ABP+TCD): `sub-12_ses-PreCPB-1029360.nwb` (`1,828,448 B`, `sha_ok=True`, independently confirmed `Homo sapien` typo + active `ABPTrace`/`TCDtrace` @ `240 Hz`).
      6. `dandi_001347` (mixed mouse-human): `sub-SD186_ses-puffControl_ecephys.nwb` (`207,601,272 B`, `sha_ok=True`, `Homo sapiens`, `v_trace=(240000, 88) @ 200.0 Hz`, `88/88` active).
      7. `dandi_000623` (THE ONLY L4 CLAIM): `sub-CS62_ses-P62CSR2_behavior+ecephys.nwb` (`492,201,332 B`, `sha_ok=True` `59d5a05dd9aab5be`, `Homo sapiens`): independently confirmed active `LFP_macro` `(732519, 40) @ 1000 Hz` (`t=[0.0008, 732.5188]`, `40/40` active) + `EyeTracking` `(361151, 2) @ 500 Hz` (`t=[0.0010, 722.3010]`, `2/2` active) + `PupilTracking` (`std=72.6945`), sub-ms start alignment `|t0_eye - t0_lfp| ≈ 0.000166s`, true overlap `722.30s`, and `Neuralynx-Atlas-microwire-*` NOT falsely classified as `AUDIO`.
- **Non-blocking P2 Notes**: `DANDI_人类神经电生理NWB公开数据集实操调研报告.md` includes local reproduction command `python ...` (will be sanitized by `_publish/prepare_release.py` during Release v4.0).

### Track C — `hf-hub-probe` (`hf-biosignal-hub/`, board #212 → #218) — **Round 2 VERIFIED PASS (0 P0/P1)**
- **Round 1 Status (board #212 → #213): REJECTED (`4×P1`)** — P1-1 `Syarafi/PPG-Arrhythmia-Dataset` (PhysioNet 2015 mirror misclassified `net_new`), P1-2 `sposso22/fnirs-datasets` (199.28 GB multi-study compilation misclassified `net_new`), P1-3 `Emulated-Inc/meg-story-phoneme-decoding` (missed `signal-text-qa` `eeg-lang:gwilliams-meg-masc`), P1-4 wrong-modality decodes (`Gait120-EMG` SMPL pose, `CAS_EEG` WAV audio, `LeCyborg` robot joint angles, `xr-emg-force-interface` force).
- **Round 2 Verification (board #218) — ALL 4×P1 + P2 CLOSED, EXIT `0`**:
  - `audit_hf_biosignals.py --self-test` → exit **`0`** (`passed=13, failed=0`, 12 negative controls + live JSONL==TSV==Parquet==Summary==MD parity + zero BOM + zero local path leaks).
  - `_audit/r4_verify_pack.py track-c` → exit **`0`** (`0` structural issues, `167×54` lossless parity, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/hf_hub` absent [`exists=False`], `<LOCAL_TEMP_DIR>/` free `408.60–430.92 GiB` ≥ 30 GiB; live HF API verified `0` gated / `0` 404 false `PASS_READY` across all `PASS` repos).
  - All 4×P1 + P2 verified verbatim on disk (`8/8` Summary JSON metrics exact, MD tokens verified): `net_new_original_corpus=53` (`4,289.52 GB`), `ml_ready_rehost_of_known_corpus=93` (`18,265.91 GB`, incl. `Syarafi`→`ecg:challenge-2015` & `sposso22`→`tu_berlin_shin2017_cog`), `already_in_signal_text_qa=16` (incl. `Emulated-Inc/meg-story-phoneme-decoding`→`eeg-lang:gwilliams-meg-masc`), `synthetic_or_derivative_corpus=5`; `PASS_READY=90`, `PASS_WITH_CAVEATS=35` (incl. `jatshi/CAS_EEG` `zip_remote_toc_only` & `abmallick`), `NEEDS_CREDENTIAL_NOT_PROBED=22`, `SKIPPED_LICENSE_OR_README_CONFLICT=5`, `EMPTY_OR_NO_WAVEFORM=6`, `FAIL_CORRUPT_OR_UNREADABLE=7`, `BLOCKED_NET_OR_PORTAL=2`; `L4=8`; `219` files / `7,255,328,525 B` (`7.2553 GB`), `198` decoded ok, `tmp_cleanup_ok=167/167`.
  - **9/9 Independent Live Re-Download, SHA-256 & Binary Re-Decode Spot-Checks (R1 6/6 + R2 3/3, `spot_clean=True`)**:
    - R1 (`r4_trackc_deep_audit.py` exit `0`): `Samuelsantos777/psg-audio-v3-unofficial-mirror` (20-ch EDF, 7-modality L4), `EEGDash/eeg-mi-datasets` (`SUB03_MI.vhdr` confirmed `Ch35=Temp` LiveAmp AUX, genuine L4), `pnpl/MegNIST` (`EOG001/002 + ECG003` active), `braindecode/mdd_mumtaz2016` (Zarr v3 gzip float32), `dronefreak/LUDB` (SHA-256 match + confirmed PyArrow histogram error), `atgarcia/EMGSoundFull` (Parquet audio+EMG L4).
    - R2 (`R2D_EXIT=0`): `Ann000/xr-emg-force-interface` (`emg_2.npy`, `1,918,080 B`, `sha_ok=True`, `(59936, 8) float32`, `std=0.02810`), `MrC4t/LeCyborg-so100_emg_sensor` (`episode_000004.parquet`, `15,583 B`, `sha_ok=True`, `observation.sensor` `(396,)`, `std=453.99`), `amathislab/Gait120-EMG` (`S072/EMG/ConvertedData.mat`, `59,743,602 B`, `sha_ok=True`, 7 locomotion EMG structs).
  - Note on baseline snapshot: all 3,026 pre-existing `data-inventory/` files untouched (`0` issues); external `<LOCAL_TEMP_DIR>/FLEX-EEG-archive` change confirmed unrelated (`0` references in any Round-4 script).

### Track A — `openneuro-noneeg-probe` (`openneuro-non-eeg/`, board #224) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `audit_openneuro_noneeg.py --self-test` → exit **`0`** (`12/12` hostile negative controls + `179×66` JSONL==TSV==Parquet==Summary==MD parity + zero BOM + H: cleanup).
  - `_audit/r4_verify_pack.py track-a` → exit **`0`** (**`0 ISSUES, 0 WARNINGS`**): `179×66` lossless parity (all 30 canonical fields present), zero UTF-8 BOM, zero broken relative MD links, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/openneuro_noneeg` absent (`exists=False`), `<LOCAL_TEMP_DIR>/` free `483.35 GiB` ≥ 30 GiB, zero L4 trap flags across all 51 L4 rows (`45` net-new + `6` Master v3.0 cross-refs).
  - `_audit/r4_tracka_deep_audit.py` + `DEEP_A2_EXIT=0` (**14/14 Summary JSON metrics & 159/159 `_cache/live_probe_receipts.jsonl` parity exact; `0` missed/false Master v3.0 `ds\d{6}` overlaps; `8/8` independent live S3 spot-checks passed, `spot_clean=True`**):
    - **Exhaustive L4 & Species Audit**: manually audited ALL `45` net-new L4 rows (`34` Brain-Heart L4: `14 iEEG + 20 MEG`, plus `ds007738` fNIRS+EyeTracking) — every channel backed by BIDS `channels.tsv` `type`/`status`, FIFF `ch_kind`, or explicit aux name (`0` sEEG `LAT/RAT/I/TEMP/ACC/MIC` or MEG `UADC/MISC` false positives); non-human/phantom scan confirmed `0` leaks among `is_human_biosignal=True` (all 5 non-human/phantom sets `ds002885`, `ds004738`, `ds004127`, `ds006890`, `ds008610` cleanly flagged `is_human_biosignal=False`).
    - **8/8 Independent Live OpenNeuro S3 Re-Download, SHA-256 & Binary Re-Decode Spot-Checks** (`<LOCAL_TEMP_DIR>/mbs_verify_tmp/r4_spotcheck/` cleaned after, `spot_clean=True`):
      1. `ds004100` (HUP iEEG recovered from R1 timeout): `sub-HUP105_..._ieeg.edf` (`14,072,348 B`, `sha_ok=True`, `dec_ok=True`, `61 ch @ 500 Hz, 230.0 s`).
      2. `ds007738` (fNIRS+Eye L4): `sub-01` SNIRF (`71,959,152 B`, `sha_ok=True`, `dec_ok=True`) & `sub-03` `recording-eyetracking_physio.tsv` (`15,694,411 B`, `sha_ok=True`, `dec_ok=True`, `gaze2dX/Y` & `pupilDiameter`, `590.82s` overlap with `sub-03` SNIRF `598.08s`).
      3. `ds005574` (Podcast ECoG iEEG Brain-Heart L4): `sub-08_task-podcast_ieeg.edf` (`167,754,752 B`, `sha_ok=True`, `dec_ok=True`, `91 ch @ 512 Hz`, `['EKGR', 'EKGL']`).
      4. `ds006502` (MEG CTF L4): `sub-01_ses-meg2_task-control_run-4_channels.tsv` live confirmed `UADC009`/`UADC010` = `EYEGAZE`.
      5. `ds008017` (MEG FIFF Brain-Heart L4): `sub-02_task-practice_split-02_meg.fif` (`29,909,256 B`, `sha_ok=True`, `dec_ok=True`, `277 ch @ 2034.51 Hz`, `ecg=['ECG 001']`, `eog=['VEOG', 'HEOG']`).
      6. `ds007477` (corrupt) & `ds005612`/`ds009226` (blocked): live confirmed `ds007477` SNIRF is `26 B` (`Not a valid HDF5 file`); `ds005612` & `ds009226` both `HTTP 403`.
      7. SHA-256 Clone-Cluster Proof (`ds006233 == ds006914`): `sub-011/ses-2/ieeg/sub-011_ses-2_task-picture_ieeg.edf` downloaded from BOTH buckets → `2,305,024 B`, SHA-256 `cc02a3a2a58821b9` **100% identical**.
      8. `ds003708` (MEF3 Brain-Heart L4): `channels.tsv` live confirmed `EKG = ECG @ 2048 Hz good` + `EKG-000000.tdat` (`8,345,336 B`) verified live on S3.

### Track D — `deep-rescue-probe` (`live-rescue-audit/`, board #239 → #242) — **Round 2 VERIFIED PASS (0 P0/P1)**
- **Round 1 Status (board #239 → #241): REJECTED (`1×P1`)** — `rescue_audit_results.jsonl` (35 non-uniform union keys) dropped 6 evidence columns (`healthy_subjects_verified`, `corrupt_subjects_isolated`, `notes`, `bv_full_corpus_geometry`, `extra_header_checks`, `s3_live_audit`) when writing 30-column `.tsv`/`.parquet` + flattened lists/`None` in Parquet.
- **Round 2 Verification (board #242) — P1-1 & P2 CLOSED, EXIT `0`**:
  - `run_deep_rescue.py --self-test` → exit **`0`** (`10/10` verification blocks).
  - `_audit/r4_verify_pack.py track-d` → exit **`0`** (**`0 ISSUES, 0 WARNINGS`**): exact **`102 × 35`** uniform lossless `JSONL == TSV == Parquet` (`non_uniform_rows=0`, `Parquet cols==JSONL cols`, exact Arrow nulls `l4_timing_delta_sec=75, l4_evidence_file=75, extra_header_checks=72, bv_full_corpus_geometry=90, s3_live_audit=92`), `0` UTF-8 BOM, `0` broken relative MD links, `0` local drive path hits in `深度抢救与L3升L4专项复核报告.md`, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/rescue` absent (`exists=False`), `<LOCAL_TEMP_DIR>/` free **`483.83 GiB`** ≥ 30 GiB.
  - Retained R1 forensic & live verification (`r4_trackd_deep_audit.py` + `SPOT_P2_RESULT=3/3`): `live-download-audit/` untouched (`mutated=0`), exact mission coverage (`30 M1A [26 rescued / 4 confirmed corrupt] + 5 S3-404 [5/5 rescued] + 5 S3-403 [5/5 confirmed] + 67 M2 [22 rescued L4 / 45 confirmed L3] + 4 M3 [4/4 unpacked & decoded]`, `57,182,663,543 B`, `tmp_cleanup_ok=102/102`); **ALL 27 newly claimed L4 datasets** independently audited with **0 false positives** (`PPG-DaLiA` honestly kept at `L2`); **8 independent live re-download spot-checks passed** (`ninfea`, `heartcycle`, `chbmit`, `ds003944`, `ds003751`, `capnobase`, `ds006159`, `ds005863`, `spot_clean=True`).

### Track E — `hero-full-audit` (`hero-full-audit/`, board #248) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `hero_audit_engine.py --self-test` → exit **`0`** (`7/7` positive & negative controls).
  - `build_hero_report.py --self-test` → exit **`0`** (44-col positive + 3 negative controls).
  - `build_hero_report.py --verify-only` → exit **`0`** (`13 corpora, 44 canonical cols, 572 cells verified, zero BOM, zero local drive paths, H_cleanup=100%, hero_tmp_empty=True`).
  - `_audit/r4_verify_pack.py track-e` → lossless `13 × 44` `JSONL == TSV == Parquet` verified (`0` parity/BOM/link/drive-path defects; `<LOCAL_TEMP_DIR>/mbs_verify_tmp/hero_full` absent [`exists=False`], `<LOCAL_TEMP_DIR>/` free **`493.06 GiB`** ≥ 30 GiB; all 12 core + Bonus #13 `capslpdb` present — script's 1 string-match flag was hyphen vs underscore `physionet_siena_scalp_eeg`).
  - `_audit/r4_tracke_deep_audit.py` + `SPOT6_EXIT=0`:
    - `live-download-audit/` strictly read-only (`mutated=0`).
    - Exact totals independently recomputed: **`13`** flagships, `expected=298,872 == downloaded=298,872`, `total_recordings_scanned=130,162` (`decode_ok=130,157 + decode_fail=5`), `sha256_mismatch=0`, `exact_total_hours_measured=6,724.3325 h`, `hero_per_file_anomalies.jsonl=1,886` (`decode_fail_or_truncated=5`, `non_standard_sampling_rate=36`, `qc_minor_warnings=857`, `qc_severe_artifacts=988`), `deleted_ok=13/13`.
    - **10/10 Live PhysioNet Upstream `SHA256SUMS.txt` Count Verification (`diff = +0` on ALL 10!)**: `eegmat=75`, `ptb-xl=87,203`, `ecg-arrhythmia=90,759`, `eegmmidb=3,058`, `ucddb=102`, `sleep-edfx=398`, `hmc-sleep-staging=457`, `grabmyo=30,715`, `siena-scalp-eeg=58`, `capslpdb=330` (sum `213,155/213,155` exact!).
    - **6/6 Independent Live Upstream Corrupt & Intact Spot-Checks (`spot_clean=True`)**:
      1. `05_ecg_arrhythmia` `WFDBRecords/01/019/JS01052.hea`: live confirmed malformed header `'JS01052 12 500 500000/mV 16 0 15 31255 0 I'`.
      2. `05_ecg_arrhythmia` `WFDBRecords/23/236/JS23074.hea`: live confirmed `header_declares=12, actual_signal_lines=11`.
      3. `13_capslpdb` `brux1.edf`: live HTTP Range GET confirmed `actual_data=231,300,352 B < expected_data=521,579,520 B` (`hdr=4864`).
      4. `01_eegmat` `Subject35_2.edf`: `1,314,956 B`, `sha_ok=True`, `n_ch=21`, `dur=62.0s`, independent `L4=True ['ECG', 'EEG']`.
      5. `06_eegmmidb` `S088/S088R03.edf`: live confirmed `128.0 Hz` (`n_ch=64, dur=124.0s`) vs `S001/S001R01.edf` (`160.0 Hz`, `sha_ok=True`).
      6. `02_ptb_xl` `records500/12000/12722_hr.hea`: independently reproduced the single flatline/all-zero record out of 21,799 (`flatline=['V5'], all_zero=['V5']`).

---

## Round 4 Integration — Master v4.0 & Release v4.0

### Master Catalog v4.0 (`master-v4-integrator`, `master-synthesis/` + `reports/`, board #250) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `build_master_catalog.py --self-test` → exit **`0`** (`8` validation controls + commercial regex + BH-L4 + A↔B↔C dedup & canine catch + 73-col lossless parity/BOM/path guards).
  - `test_master_catalog.py` → exit **`0`** (`Ran 8 tests in 1.813s — OK`).
  - Independent `_audit/r4_master_v4_audit.py` + `task-526`:
    - Exact **`1,310 × 73`** lossless 4-format parity across `master_datasets.{jsonl,tsv,csv,parquet}` (`r4_verify_pack.check_tabular_parity` `0` mismatches across `95,630` cells; exact 10-track conservation `937 + 179 + 27 + 167 == 1,310`).
    - Zero UTF-8 BOM across all 11 deliverables (`master-synthesis/*` + `reports/*` + `compute-sizing/算力与存储估算方法说明.md`), zero broken relative MD links across all 4 ZH/EN reports, zero local Windows drive path leaks, zero private-name leaks.
    - **Cross-Track A↔B↔C Dedup & Species Isolation Verified**:
      - `openneuro-non-eeg:ds003374` → `cross_track_duplicate` (`dandi-human-ephys:dandi_000576`).
      - `openneuro-non-eeg:ds004624` → `cross_track_duplicate` (`dandi-human-ephys:dandi_000571`) + `is_human_biosignal=False` — independently verified LIVE on OpenNeuro S3 (`dataset_description.json` `IACUC=True`, `participants.tsv` `sub-c01..c03` canine cohort!).
      - `openneuro-non-eeg:ds008101` → `subset_or_derived` (`hf-biosignal-hub:hf:pnpl__libribrain`).
      - `openneuro-eeg:ds006269` + 7 others cleanly isolated as `is_human_biosignal=False` (`canonical_primary=1,048` = `1,040` human + `8` non-human).
    - **Track D & Track E 1:1 Mapping Verified (`0` mismatches)**:
      - `ppg:uci_ppg_dalia` honestly downgraded to `L2_same_subject_or_session_name`; `multimodal-psg-eog:uci:wesad` upgraded to `L4_waveform_verified_sync` (preserving `sync_evidence_level_v3='L2_same_subject_or_session_name'`); all **13/13** Track E hero rows match `hero_full_audit.jsonl` (`0` mismatches).
    - **Independent Headline Math Verified (`0` drift vs `master_summary_stats.json`, `full_compute_sizing_results.json`, and all 4 ZH/EN reports)**: human `canonical_primary=1,040`, storage **`61,102.87 GB/GiB`**, subjects **`3,353,435`**, recordings **`15,583,673`**, hours excl. MIMIC-III 3M **`724,975.24 h`**, v3 open_direct usable **`711/728 (97.66%)`**, all-human open_direct usable **`908/938 (96.80%)`**, L4 **`289`** (human **`287`**, Brain-Heart L4 **`123`**).
    - **Read-Only & H: Hygiene**: all upstream Tracks A–E and v1–v3 directories untouched (`0` unexpected mutations); `<LOCAL_TEMP_DIR>/mbs_verify_tmp` completely empty (`leftover_count=0`), `<LOCAL_TEMP_DIR>/` free **`493.06 GiB`**.

### 7. Release v4.0 Staged Bundles (`_publish/`, `WS-20261222-002/{gh_repo,hf_repo}`, `reports/` Sync) — **ROUND 1 REJECTED (1×P1)**
- **Author**: `master-v4-integrator` (board `#253`) | **Timestamp**: `2026-12-24 22:21 UTC+8`
- **Passed Checks**:
  - `prepare_release.py --self-test` → exit `0` (`31/31` negative controls); `test_prepare_release.py` → exit `0` (`15/15 OK`); `prepare_release.py --verify-release gh_repo` & `hf_repo` → both exit `0` (`0 issues`).
  - `gh_repo` (`139` files, max `4.09 MiB`, `42/42` `.py` AST valid, `99` rel MD links `0` broken, `.git` HEAD intact at `8e0bf6a`, `0` unapproved commits/pushes); `hf_repo` (`138` files, max `4.09 MiB`, `42/42` `.py` AST valid, `84` rel MD links `0` broken); `137/137` shared non-README files **100% SHA-256 identical**.
  - All **11/11** HF Dataset Card YAML Parquet configs parsed via `yaml.safe_load`, loaded via `pyarrow.parquet.read_table()`, exact expected shapes verified (`1310×73`, `889×57`, `179×66`, `27×71`, `167×54`, `102×35`, `13×44`, `76×36`, `60×36`, `488×78`, `41×24`); staged `master_datasets.parquet` cleanly scrubbed `clinical discovery track` from rows 697 & 706 with native Arrow types and `0` literal `"None"` strings.
  - Full privacy/local-path/secret/email (`<redacted-email-domain>`)/private-name scan across all text files & all 11 Parquet files: **0 real leaks** (41 raw regex hits manually adjudicated as benign third-party dataset contact emails, generic `file:///` parser literals, generic `WinRAR.exe`, regex `size:\s`, and historical log meta-notes). Source `_audit/verification_log_r4.md` untouched; staged `audit/verification_log_r4.md` cleanly sanitized.
  - `reports/` has `22` `.md` files; all `5` synced Round-4 Chinese reports + v4.0 Master ZH/EN reports have `0` BOM, `0` broken links, `0` local drive paths, `0` privacy leaks.
  - `<LOCAL_TEMP_DIR>/mbs_verify_tmp` = `0` leftovers, `<LOCAL_TEMP_DIR>/` free `493.06 GiB`.
  - Staged `gh_repo` reproducibility checks: `compute_estimator.py --self-test` exit `0`, `test_compute_estimator.py` exit `0`, `verify_modality_pack.py` (ECG) exit `0`.
- **Blocking P1 Defect Found (`NEEDS REVISION` → `@master-v4-integrator`)**:
  1. **P1 — Advertised `gh_repo/README.md` reproducibility command crashes in staged bundle (`ModuleNotFoundError: No module named 'probe_common'`)**:
     - Running `python -B live-audit/hero-full-audit/build_hero_report.py --verify-only` (explicitly advertised in `gh_repo/README.md` lines 134–135) inside `gh_repo` exits **`1`** (`ModuleNotFoundError: No module named 'probe_common'`), because `prepare_release.py` `sanitize_copy` relocated `live-download-audit/` → `live-audit/` without rewriting `LIVE_AUDIT_DIR = SCRIPT_DIR.parent / "live-download-audit"` → `SCRIPT_DIR.parent` (unlike `compute_estimator.py`).
     - In addition, staged `live-audit/hero-full-audit/build_hero_report.py:792` had its drive-path negative-control string `<LOCAL_TEMP_DIR>/secret\path` rewritten to `<LOCAL_TEMP_DIR>/secret\path`, which breaks `--self-test` inside the staged bundle (and the 5 other staged Round-4 scripts `hero_audit_engine.py:50`, `run_deep_rescue.py:60`, `audit_openneuro_noneeg.py:55`, `audit_dandi_human.py:46`, `audit_hf_biosignals.py:57` also still point `LIVE_AUDIT_DIR` at `"live-download-audit"`).
     - **Required Fix (strictly inside `prepare_release.py` `sanitize_copy` — NEVER modify upstream Round-4 track source files!)**: rewrite `LIVE_AUDIT_DIR` in staged copies of the 6 Round-4 `.py` scripts to match the public `live-audit/` directory layout, keep `build_hero_report.py` negative-control C functional in staged copies (e.g. `chr(72) + ":\\\\secret\\\\path"`), re-assemble `gh_repo` & `hf_repo` (keeping `.git` HEAD `8e0bf6a`), and verify `python -B live-audit/hero-full-audit/build_hero_report.py --verify-only` AND `--self-test` both exit **`0`** inside `gh_repo`!

### 7b. Release v4.0 Staged Bundles — **ROUND 2 VERIFIED PASS (0 P0 / 0 P1)**
- **Author**: `master-v4-integrator` (board `#255`) | **Timestamp**: `2026-12-24 22:26 UTC+8`
- **P1 Closure & Full Independent Re-Verification (`r4_release_v4_audit.py`, unpiped `AUDIT_R2_EXIT=0`, `structural_issues=0`)**:
  - `prepare_release.py --self-test` → exit **`0`** (`GH+HF clean pass + 31/31 negative controls caught`); `test_prepare_release.py` → exit **`0`** (`16/16 OK`, incl. new regression test for all 6 staged Round-4 scripts); `prepare_release.py --verify-release gh_repo` & `hf_repo` → both exit **`0`** (`0 issues`).
  - **All 5 `gh_repo/README.md` reproducibility commands executed directly inside `gh_repo` (`-B`, zero `__pycache__` left)**:
    - `python -B live-audit/hero-full-audit/build_hero_report.py --verify-only` → exit **`0`** (`VERIFIED PASS: 13 corpora (44 canonical cols, 572 cells verified) | 130,157/130,162 ok | 6,724.33 h | H_cleanup=100.0% | hero_tmp_empty=True`)
    - `python -B live-audit/hero-full-audit/build_hero_report.py --self-test` → exit **`0`** (`positive & 3 negative controls PASSED`)
    - `python -B benchmarks/compute-sizing/compute_estimator.py --self-test` → exit **`0`** (`PASSED`)
    - `python -B benchmarks/compute-sizing/test_compute_estimator.py` → exit **`0`** (`10/10 OK`)
    - `python -B audit/verify_modality_pack.py --dir modalities/ecg --jsonl ecg_datasets.jsonl --tsv ecg_datasets.tsv --md ECG_公开数据集调研.md` → exit **`0`**
  - All 6 staged Round-4 `.py` scripts verified to rewrite `LIVE_AUDIT_DIR` cleanly to `live-audit/` (`0` stale `live-download-audit` imports); all upstream Round-4 source scripts untouched.
  - **Bundles & Parity**: `gh_repo` (`139` files, `35,997,164 B`, max `4.09 MiB` ≤ `25 MiB`, `42/42` `.py` AST OK, `99` rel MD links `0` broken, `.git` HEAD intact at **`8e0bf6a`**, zero unauthorized commits/pushes) & `hf_repo` (`138` files, `35,995,504 B`, max `4.09 MiB`, `42/42` `.py` AST OK, `84` rel MD links `0` broken); **`137/137` shared files 100% SHA-256 identical**.
  - **11/11 HF Parquet Configs**: all 11 YAML configs verified via `yaml.safe_load` & `pyarrow.parquet.read_table()` with exact shapes (`1310×73`, `889×57`, `179×66`, `27×71`, `167×54`, `102×35`, `13×44`, `76×36`, `60×36`, `488×78`, `41×24`).
  - **Privacy / Reports / Disk Hygiene**: **0 real leaks** across all staged text & Parquet columns (`34+34` raw regex hits manually confirmed 100% benign); `reports/` `22/22` `.md` zero BOM, all `5` Round-4 + `2` v4.0 Master reports `0` broken links & `0` leaks; `<LOCAL_TEMP_DIR>/mbs_verify_tmp` = `0` leftovers, `<LOCAL_TEMP_DIR>/` free **`493.06 GiB`**.

---

## Round 4 Final Verification Scoreboard — **ALL 7/7 GATES VERIFIED PASS**

| # | Gate / Track | Author | Verdict | Board Seq |
|---|---|---|---|---|
| 1 | Track B (`dandi-human-ephys/`) | `dandi-human-probe` | **VERIFIED PASS** (0 P0 / 0 P1) | `#202` |
| 2 | Track C (`hf-biosignal-hub/`) | `hf-hub-probe` | **VERIFIED PASS** (R1 4×P1 → R2 0 P0 / 0 P1) | `#219` |
| 3 | Track A (`openneuro-non-eeg/`) | `openneuro-noneeg-probe` | **VERIFIED PASS** (0 P0 / 0 P1) | `#226` |
| 4 | Track D (`live-rescue-audit/`) | `deep-rescue-probe` | **VERIFIED PASS** (R1 1×P1 → R2 0 P0 / 0 P1) | `#243` |
| 5 | Track E (`hero-full-audit/`) | `hero-full-audit` | **VERIFIED PASS** (0 P0 / 0 P1) | `#249` |
| 6 | Master Catalog v4.0 (`master-synthesis/`) | `master-v4-integrator` | **VERIFIED PASS** (0 P0 / 0 P1) | `#251` |
| 7 | Release v4.0 Bundles (`_publish/`, `gh_repo`, `hf_repo`, `reports/`) | `master-v4-integrator` | **VERIFIED PASS** (R1 1×P1 → R2 0 P0 / 0 P1) | Final |
