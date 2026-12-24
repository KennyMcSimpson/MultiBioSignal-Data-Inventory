# Round 3 Red-Team Verification Log — `verifier-r3`

- **Verifier**: `verifier-r3` (strictly read-only on `live-download-audit/` and all pre-existing `data-inventory/` directories & `<LOCAL_TEMP_DIR>/` pre-existing folders)
- **Owned Files**: `data-inventory/_audit/verification_log_r3.md`, `data-inventory/_audit/r3_*.py`, `data-inventory/_audit/r3_*.json`
- **Python**: `python -B` (UTF-8 without BOM)
- **Independent Verification Harnesses Prepared**:
  - `r3_baseline_snapshot.py` — SHA-256 + stat baseline of all pre-existing `data-inventory/` files and all 8 pre-existing `<LOCAL_TEMP_DIR>/` root directories (`EEGCL`, `EEG_Datasets`, `Conda_Package_Archive`, `Observatory_Retired_2026-10-28`, `flex_eeg_9train_return_20261102`, `EEGCL_Backups`, `FLEX-EEG-archive`, `HF_eeg-output-archive_20261126`).
  - `r3_gate1_decoder_audit.py` — Hostile red-team synthetic binary & security audit suite (BDF 24-bit sign extension & `INT24_MIN` sentinel, EDF+ `EDF Annotations` & `num_records=-1` & `dig_max==dig_min`, truncated EDF, BrainVision case-insensitive INI/VECTORIZED/FLOAT32/`\1` unescape/missing `.vmrk`/missing `.eeg`/non-divisible bytes, EEGLAB v5 & v7.3 `.fdt` missing/truncated, WFDB fmt 212 12-bit sign extension & `-2048` sentinel & multi-segment `~` gap & `+offset`, HDF5/SNIRF, FIFF tag stream, BIDS `physio.tsv.gz`, 9-case strict L4 sync matrix, `DiskSpaceGuardError`, `SafeTempWorkspace` path-escape & read-only cleanup on exception, `safe_extract_archive` zip-slip/zip-bomb, local HTTP Range `inspect_remote_zip_toc` & `download_file` `max_bytes` abort, `ReceiptStore` schema validation & BOM check).
  - `r3_gate1_manifest_audit.py` — Independent ground-truth cross-check of `track1+track2+track3==728` disjoint == `open_direct` `canonical_primary`, `non_open_direct_90==90`, `track4==71` (`48+23`), no PhysioNet/OpenNeuro leaks, and **exhaustive 487/487** OpenNeuro EEG path/byte/companion verification against frozen `full_trees/*.json.gz` + 4 linked-physio priority checks + 15+ stratified spot-checks.
  - `r3_gate2_receipt_audit.py` — 100% manifest coverage, duplicate/extra ID check, schema & real SHA-256 audit, strict L4 sanity audit, zero leftover files in `<LOCAL_TEMP_DIR>/mbs_verify_tmp/<track>/`, and `<LOCAL_TEMP_DIR>/` free space guard audit (paired with live independent re-download & re-decode spot-checks in `<LOCAL_TEMP_DIR>/mbs_verify_tmp/r3_spotcheck/`).

---

## Gate 1 — Core Decoders (`decoder-architect`) & Manifests (`manifest-planner`)

### 1A. `manifest-planner` (`build_manifests.py` + `manifests/*`, board #97) — **PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `build_manifests.py --self-test` → exit **`0`** (`track1=143, track2=87, track3=498, sum=728, non_open_direct=90, total_canonical=818, track4=71`).
  - Independent `_audit/r3_gate1_manifest_audit.py` → exit **`0`** (`0 ISSUES, 0 WARNINGS`):
    - Zero UTF-8 BOM across `build_manifests.py` and all 6 `manifests/*`.
    - Exact disjoint partition verified against `master_datasets.jsonl`: `143 + 87 + 498 == 728` exact `open_direct` `canonical_primary`, `non_open_direct_90 == 90`, `728 + 90 == 818`, `track4 == 71` (`48` `signal-text-qa` + `23` `companion-clinical-ehr`).
    - Exhaustive **487/487** frozen `full_trees/*.json.gz` check: **`3,817`** pre-selected S3 paths, `path_misses=0`, `byte_mismatches=0`, `companion_misses=0` (all `.vhdr` bundle `.eeg/.vmrk`, all `.set` bundle `.fdt`), all 4 `eeg-linked-metadata` datasets (`ds005872`, `ds006374`, `ds006768` incl. root inherited `task-MOM_recording-eyetracking_physio.json`, `ds007338`) prioritized, `ds006110` marked `empty_eeg_scope=true`, `ds008896` derivative fallback, `ds005385`/`ds008878` marked `skip_waveform_download_recommended=true`, total planned **`137.313 GiB`** (`137.234 GiB` active excl. 2 README-conflict skips).
  - Independent `_audit/r3_manifest_deepcheck.py` → exit **`0`** (`0 ISSUES`): zero leaked PhysioNet/OpenNeuro/API URLs in `track2`/`track4`, all 143 PhysioNet slug/versions clean, all 11 Track 3 non-EEG `dsXXXXXX` IDs valid, Dryad DOIs intact.
  - Note on baseline snapshot: `<LOCAL_TEMP_DIR>/` 10 pre-existing root entries and `master_datasets.jsonl` untouched (`12` unrelated `prior-fm-benchmarks` / `master-synthesis` / `_publish` doc files were updated concurrently around 04:19–04:22 outside `live-download-audit/`).

### 1B. `decoder-architect` (`biosignal_decoders.py`, `probe_common.py`, `test_decoders.py`, board #98 → #100) — **Round 2 VERIFIED PASS (0 P0/P1)**
- **Round 1 Status (board #98 → #99): REJECTED (3×P1 + 2×P2)**:
  - P1-1: `verify_l4_waveform_sync` Path A pooled active modalities across separate files (`T09_neg8` & `T09_neg9` failed).
  - P1-2: `decode_wfdb_hea` multi-segment selected `best_qc` from `best_seg` while keeping `ch_names`/`n_channels` from `seg_results[0]` (`T07e` failed: `n_channels=2` vs `qc_n_ch=3`).
  - P1-3: `classify_channel_modality` mapped OpenNeuro eye-tracking `physio` columns (`L-GAZE-X`, `pupil_left`, `pupil_right`, `xpos_left`, `ypos_right`) and `MEG0111`/`HbO`/`HbR` to `'OTHER'`, causing false-negative L4 on 3/4 OpenNeuro `eeg-linked-metadata` datasets (`ds005872`, `ds006768`, `ds007338`).
  - P2-1 & P2-2: BrainVision stale `.vhdr` pointer stem fallback with warning; EEGLAB v7.3 `uint16` char check narrowed.
- **Round 2 Verification (board #100) — ALL CLOSED, EXIT `0`**:
  - Author `test_decoders.py` → unpiped exit **`0`** (`Ran 18 tests in 1.167s — OK`).
  - Independent hostile `_audit/r3_gate1_decoder_audit.py` → unpiped exit **`0`** (**`68 PASSED, 0 ISSUES, 0 WARNINGS`**):
    - Verified UTF-8 no BOM on all 3 files; `<LOCAL_TEMP_DIR>/mbs_verify_tmp` untouched (`exists=False`); `<LOCAL_TEMP_DIR>/` free **`325.59 GiB`** (`>= 30 GiB`).
    - Verified `T09_neg8` (`[eeg10s, ecg10s]`) and `T09_neg9` (complementary flatline files) strictly rejected (`l4_verified=False`); `T09_pos3` (BIDS EEG + `eyetracking_physio` `xpos_left/ypos_left/pupil_left`) passes (`l4_verified=True`).
    - Verified `T07e` multi-segment WFDB `n_channels == len(channel_names) == len(signal_qc.per_channel) == 3`.
    - Verified 22-case modality boundary matrix (`MODALITY_FAILS: 0`): `time`/`xpos`/`ypos`/`area`/`interpolated_bool` → `OTHER`; `MagX`/`mag_z` → `ACC_IMU`; `L-GAZE-X`/`pupil_left`/`xpos_left` → `EYE_TRACK`; `MEG0111` → `MEG`; `HbO`/`HbR` → `FNIRS`.
- **Gate 1 Combined Verdict**: **`[GATE-1 PASS]`** — both `manifest-planner` (#97) and `decoder-architect` (#100) verified PASS with zero P0/P1. All 4 live download tracks unlocked!

---

## Gate 2 — Live Download & Binary Decoding Receipts

### 2A. Track 4 (`probe-companions`, `receipts/track4_companions.jsonl`, board #115) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - Independent `_audit/r3_gate2_receipt_audit.py track4` → exit **`0`** (`0 ISSUES, 0 WARNINGS`):
    - Exact 100% manifest coverage: **`71/71`** (`0` missing, `0` extra, `0` duplicates, `0` UTF-8 BOM).
    - Status breakdown verified: `PASS_READY=50`, `PASS_WITH_CAVEATS=16`, `EMPTY_OR_NO_WAVEFORM=1`, `BLOCKED_NET_OR_PORTAL=4`.
    - Total downloaded: **`1,208,628,641 B` (`1.126 GiB`)**, `178/190` files downloaded, `180/180` decoded `ok=True`.
    - `71/71` pass `probe_common.validate_receipt` AND `synthesize_live_audit._validate_receipt_integrity(r, manifest_track='track4_companions')` → exit **`0`**.
    - Cleanup & disk guard verified: `71/71` `tmp_cleanup_ok=True`, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/companions` does not exist (`exists=False`), `<LOCAL_TEMP_DIR>/` free **`323.88 GiB`** (`>= 30 GiB`).
  - Independent Live Re-Download, SHA-256 & Re-Decode Spot-Checks (**11 distinct datasets + 4 negative/blocked checks**, temp `<LOCAL_TEMP_DIR>/mbs_verify_tmp/r3_spotcheck/` deleted and confirmed `exists=False`):
    - `_audit/r3_gate2_spotcheck.py track4 --k 6` → exit **`0`** (`verified=6/6, issues=0, spot_root_clean=True`): 100% byte/SHA-256/decode match on `ds009206-bilingual-reading` (`dataset_description.json`), `natview_eeg_fmri` (3 JSONs), `zuco-2` (2 CSVs + `.mat`), `gwilliams-meg-masc` (2 files), `brainbench-eeg` (2 JSONs), `openneuro_eeg_fmri_pack` (5 files).
    - Additional cross-portal live spot-checks (`r3_gate2_t4_deepcheck.py`, `spot_ok=6/6`): exact SHA-256 + re-decode match on PhysioNet `ptb-xl/scp_statements.csv` (`ad05b0b1fcae`, 71 rows) & `vitaldb/lab_parameters.csv` (`0d937b50a19a`, 33 rows), OpenNeuro `podcast-ecog/participants.tsv` (`1c11b72ab821`, 9 rows), HuggingFace `ecg-reasoning-benchmark/ptbxl.jsonl` (`353ddc413b68`, 13.66 MB / 3,084 rows), OSF `zuco-1/Fullresults_TSR_ZDM.mat` (`a14de6342a02`), `openneuro_eeg_fmri_pack/task-MIpost_eeg.json` (`719e9cb67b6d`).
    - Negative/blocked claims independently confirmed live: `ds009206` S3 ACL (`dataset_description.json=200`, `participants.tsv=403`), OSF `65vbx` (`emg2speech-myoverse`, `HTTP 200, items=0`), Dryad `broderick` (`metadata=200, file_download=401`), UMich Deep Blue Data `brennan-hale-alice` (`HTTP 403`).

### 2B. Track 2 (`probe-external`, `receipts/track2_external.jsonl`, board #130) — **VERIFIED PASS (0 P0/P1; minor P2 notes)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `run_external_probe.py --self-test` → exit **`0`**.
  - `_audit/r3_gate2_receipt_audit.py track2` → `87/87` exact manifest parity (`0` missing, `0` extra, `0` duplicates, `0` UTF-8 BOM), `12,645,105,546 B` (`11.777 GiB`), `PASS_READY=66, PASS_WITH_CAVEATS=16, EMPTY_OR_NO_WAVEFORM=2, BLOCKED_NET_OR_PORTAL=3, FAIL_CORRUPT_OR_UNREADABLE=0`, `L4=9`, `87/87` `tmp_cleanup_ok=True`, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/external` deleted (`exists=False`), `<LOCAL_TEMP_DIR>/` free `323.77 GiB` (script's 1 flagged item `emg:figshare_malesevic_65g` confirmed to be legitimate `remote_toc_header_range_verified` on a 7.01 GB monolithic `.mat`, accepted by `synthesize_live_audit`).
  - `_audit/r3_gate2_t2_deepcheck.py` → exit **`0`** (`87/87` pass `probe_common.validate_receipt` AND `synthesize_live_audit._validate_receipt_integrity(r, manifest_track='track2_external')`; `spot_ok=8/8, issues=0, spot_clean=True`).
  - **Forensic Audit of All 9 `L4_waveform_verified_sync` Claims & Live Binary Waveform Re-Downloads (`<LOCAL_TEMP_DIR>/mbs_verify_tmp/r3_spotcheck/` cleaned after, `exists=False`)**:
    - All 9 L4 rows confirmed single-container verified (`delta=0.0s`, positive overlap, real active non-flatline channels).
    - **4 Full Binary Waveforms Re-Downloaded & Verified (`130.9 MB` live!)**:
      1. `eeg-other:zenodo_helsinki_neonatal` (`eeg57.edf`, `33,691,648 B`): `sha_ok=True` (`b3bf8696f4ae`), independently re-decoded `21 ch @ 256 Hz, 3133.0 s`, **`verify_l4_waveform_sync` independently confirmed `L4=True ['ECG', 'EEG', 'RESP']`**!
      2. `eeg-other:gigadb_lee2019_openbmi` (`sess01_subj29_EEG_Artifact.mat`, `20,237,111 B`): `sha_ok=True` (`2cd6bff31416`), raw `scipy.io.loadmat` independently confirmed `EEG_Artifact.x=(82640, 62)` (`std=80.885`) + `EEG_Artifact.EMG=(82640, 4)` (`std=152.600`) at `1000 Hz` — genuine L4!
      3. `eeg-other:bnci_2014_001` (`A01T.mat`, `42,806,453 B`): `sha_ok=True`, `redec_ok=True` (`25 ch @ 250 Hz`).
      4. `eeg-other:bnci_2014_004` (`B01T.mat`, `34,203,437 B`): `sha_ok=True`, `redec_ok=True` (`6 ch @ 250 Hz`).
    - **8 Cross-Portal Direct File Spot-Checks (`spot_ok=8/8`)**: 100% SHA-256 & re-decode parity across `gigadb_lee2019_openbmi`, `zenodo_helsinki_neonatal`, `zenodo_aurora_bp`, `osf_myoverse_emg2speech`, `borealis_capnobase_tbme`, `pascal_heart_sound_2011`, `figshare_ppg_bp`, `tu_berlin_shin2017_mi_ma`.
    - **Negative/Blocked Claims Confirmed Live**: `ninapro_db10_meganepro` Harvard Dataverse `HTTP 403`; `upf_bonn_eeg` UPF page `0` Bonn ZIP links.
- **Non-blocking P2 Notes**: `emg:figshare_malesevic_65g` (7.01 GB `.mat`), `zenodo:4002038` (3.32 GB `.rar`), `dryad_age_leg_emg` (ZIP TOC) honestly marked `PASS_WITH_CAVEATS` (`remote_toc_*`); `ppg:zenodo_galaxyppg` records `files_downloaded=3 > files_attempted=1` (3 CSVs extracted from 1 remote ZIP); cross-track note: OSF `65vbx` (`myoverse_emg2speech`) has 0 files in `osfstorage` (Track 4) vs real files in another OSF provider (Track 2).

### 2C. Track 3 (`probe-openneuro`, `receipts/track3_openneuro.jsonl`, board #155) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `_audit/r3_gate2_receipt_audit.py track3` → **`498/498`** exact manifest parity (`0` missing, `0` extra, `0` duplicates, `0` UTF-8 BOM), **`150,155,249,874 B` (`139.843 GiB`)**, `PASS_READY=289, PASS_WITH_CAVEATS=167, FAIL_CORRUPT_OR_UNREADABLE=30, BLOCKED_NET_OR_PORTAL=10, SKIPPED_LICENSE_OR_README_CONFLICT=2` (`ds005385`/`ds008878` ethically skipped with `0 B`), `L4=167` (`71` Brain-Heart L4, `4/4` BIDS `linked_physio` L4), `498/498` `tmp_cleanup_ok=True`, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/openneuro` deleted (`exists=False`), `<LOCAL_TEMP_DIR>/` free **`325.50 GiB`** (the 4 empty `sha256: ''` items in `ds004018`/`ds004196` were confirmed to be only the pinned-snapshot `HTTP 404` entries with `ok=False`, while S3-latest fallback files all carried valid 64-hex SHA-256).
  - `_audit/r3_gate2_t3_forensics.py` → exit **`0`** (**`issues=0`**): **498/498** pass `probe_common.validate_receipt` AND `synthesize_live_audit._validate_receipt_integrity(r, manifest_track='track3_openneuro')`; forensic scan across ALL **167** L4 rows confirmed zero remaining channel-regex false positives (all ECG channels explicitly ECG/EKG/cardiac; `LAT1/LAT2` only in genuine 50-ch PSG `ds007347`; `ROC/LOC` genuine EOG; `AudioOutput` only in datasets already carrying ECG/EOG/GSR).
  - Independent Live S3 Re-Download, SHA-256 & Binary Re-Decode Spot-Checks (`_audit/r3_gate2_t3_live_spotcheck.py`) → exit **`0`** (**`verified=10, issues=0, spot_clean=True`**, `<LOCAL_TEMP_DIR>/mbs_verify_tmp/r3_spotcheck/` cleaned):
    - **2 BIDS `linked_physio` L4**: `ds005872` (`41.85 MB` EDF + `3.80 MB` physio, both `sha_ok=True`, independent `L4=True ['EEG','EYE_TRACK'] ov=323.466s`) & `ds006768` (`30.46 MB` EDF + root-inherited JSON + `0.59 MB` physio, both `sha_ok=True`, independent `L4=True ['EEG','EYE_TRACK'] ov=233.76s`).
    - **2 Brain-Heart L4**: `ds007823` & `ds008082` (`2.49 MB` EDF each, `sha_ok=True`, independent `L4=True ['ECG','EEG']`).
    - **3 `FAIL_CORRUPT_OR_UNREADABLE`**: `ds005841` (truncated BDF `324,931 < 9,082,368 B`), `ds002181` (missing `.fdt`), `ds003343` (corrupt BDF `header_bytes=4608 < 5376`) — all 3 `sha_ok=True` and independently reproduced `redec_ok=False` with exact error!
    - **3 `BLOCKED` & `fs_mismatch`**: `ds009215` (`HTTP 403`), `ds008427` (`HTTP 403`), `ds003505` (`HTTP 404`), `ds005815` (`sha_ok=True, fs=500.0`).

### 2D. Track 1 (`probe-physionet`, `receipts/track1_physionet.jsonl`, board #156 → #170) — **Round 2 VERIFIED PASS (0 P0/P1)**
- **Round 1 Status (board #156 → #159): REJECTED (5×P1 channel-modality false-positive L4s across 6 datasets)**:
  - P1-1: `ecg:nifeadb` (`/mV` `Abdomen_1..5` fetal ECG misclassified as `RESP` → fake L4).
  - P1-2: `multimodal-psg-eog:physionet:cves` (`/mmHg` expired `o2` gas misclassified as occipital EEG `O2` → fake Brain-Heart L4).
  - P1-3: `wearable-exam-stress` & `neuro-stress-resilience-hci` (Empatica E4 `HR.csv` PPG-derived HR misclassified as `ECG`).
  - P1-4: `other-biosignals:physionet_scg_rhc` (`patch_ACC_lat` `/mg` lateral accelerometer misclassified as `EMG`).
  - P1-5: `ppg:physionet_wrist_ppg_exercise` (`chest_ecg` `/mV` misclassified as `RESP`).
- **Round 2 Verification (board #170) — ALL 5×P1 CLOSED, EXIT `0`**:
  - `run_physionet_probe.py --self-test` → exit **`0`** (`4/4` mock datasets + `8/8` PhysioNet modality disambiguation checks).
  - `_audit/r3_gate2_receipt_audit.py track1` → exit **`0`** (**`0 ISSUES, 0 WARNINGS`**): `143/143` exact manifest parity (`0` missing/extra/dup/BOM), `7,162,832,438 B` (`6.671 GiB`), `PASS_READY=81, PASS_WITH_CAVEATS=60, EMPTY_OR_NO_WAVEFORM=2`, `L4=36` (**`7` Brain-Heart L4**: `eegmat`, `siena-scalp-eeg`, `capslpdb`, `challenge-2018`, `hmc-sleep-staging`, `psg-ipa`, `slpdb`).
  - `143/143` pass `probe_common.validate_receipt` & `synthesize_live_audit._validate_receipt_integrity(r, manifest_track='track1_physionet')` → exit **`0`**.
  - All 6 P1 fixes verified verbatim on disk: `nifeadb` (`L4=False, []`), `cves` (`L4=True, ['ABP_BP','ECG','RESP']`), `wearable-exam-stress` & `neuro-stress-resilience-hci` (`L4=True, ['ACC_IMU','GSR_EDA','PPG','TEMP']`), `scg_rhc` (`L4=True, ['ABP_BP','ACC_IMU','ECG','PPG','TEMP']`), `wrist` (`L4=True, ['ACC_IMU','ECG','PPG']`).
  - Retained live spot-checks from R1 (`_audit/r3_gate2_t1_deepcheck.py` exit `0`, `verified=7/7`, plus `r3_gate2_t1_l4_forensics.py`): exact SHA-256 & binary re-decode on `eegmat` (`Subject00_1.edf` genuine `ECG+EEG` Brain-Heart L4), `drivedb`, `ephnogram`, `mitdb`, `butppg`, `vitaldb/3195.vital` (`11.05 MB`, `sha_ok=True`, `VITA` magic), `mimic4wdb/81739927_0001e.dat` (`fLaC` magic + `516x4`), `challenge-2018` (`te03-0024.hea`), `crisdb` (`n_signals=0`), and `capslpdb/brux1.edf` (`231,305,216 B < 521,584,384 B` real PhysioNet server truncation).
  - Cleanup verified across ALL 4 tracks: `<LOCAL_TEMP_DIR>/mbs_verify_tmp` leftovers = `[]`, `<LOCAL_TEMP_DIR>/` free **`325.50 GiB`** (`>= 30 GiB`).

### Gate 2 Combined Summary (**4/4 TRACKS VERIFIED PASS**)
- **799/799** `open_direct` entries verified live (`143 + 87 + 498 = 728` master + `71` companions), total **`159.417 GiB`** (`171.172 GB`) downloaded, decoded, verified & deleted cleanly (`<LOCAL_TEMP_DIR>/mbs_verify_tmp` leftovers = `[]`, `<LOCAL_TEMP_DIR>/` free `325.50 GiB`).
- **212** verified `L4_waveform_verified_sync` datasets across all tracks (`36` PhysioNet + `9` External + `167` OpenNeuro), including **`81`** verified Brain-Heart L4 (`7` PhysioNet + `3` External [`dod-h`, `dod-o`, `helsinki_neonatal`] + `71` OpenNeuro).

---

## Gate 3 — Final Report, Master v3.0 & Release v3.0 Bundles

### 3A. `live-download-audit` Final Synthesis (`decoder-architect`, board #173) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `test_synthesize_live_audit.py` → exit **`0`** (`Ran 11 tests — OK`).
  - `synthesize_live_audit.py --verify-only` → exit **`0`** (`verified=true, total_rows=889, probed_total=799, l4_verified_total=212, l4_brain_heart_total=81`).
  - Independent `_audit/r3_gate3a_synth_audit.py` → exit **`0`** (`issues=0`):
    - Zero UTF-8 BOM on all 5 outputs (`live_download_audit.{jsonl,tsv,parquet}`, `live_audit_summary.json`, `全量公开数据集实操下载与波形解码体检报告.md`); all files ≤ `2.19 MiB` (well under 20 MiB release cap).
    - Exact row-by-row parity (`889 × 57`) across `JSONL == TSV == Parquet` AND exact parity with raw `receipts/track{1..4}_*.jsonl` + `non_open_direct_90.jsonl` (`728 + 71 + 90 = 889`).
    - Exact totals independently verified: `799` probed (`PASS_READY=486, PASS_WITH_CAVEATS=259 [745/799 = 93.24%], FAIL_CORRUPT_OR_UNREADABLE=30, BLOCKED_NET_OR_PORTAL=17, EMPTY_OR_NO_WAVEFORM=5, SKIPPED=2`), `NEEDS_CREDENTIAL_NOT_PROBED=90`; `171,171,816,499 B` (`159.4162 GiB` / `171.1718 GB`); `5,512/5,609` files; `tmp_cleanup_ok=799/799`; `min_h_free_gb_after=320.792 GB`; `L4=212` (`36+9+167`), `Brain-Heart L4=81` (`7+3+71`).
    - Semantic spot-checks passed (`ecg:nifeadb` `L4=False`, `cves` `L4=True/bh=False`, `ds005385`/`ds008878` `SKIPPED`, `OSF 65vbx` cross-track note present, `0` broken MD links).

### 3B. `master-synthesis` Master Catalog v3.0 (`manifest-planner`, board #175) — **VERIFIED PASS (0 P0/P1)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `build_master_catalog.py --self-test` → exit **`0`**.
  - `test_master_catalog.py` → exit **`0`** (`Ran 9 tests — OK`).
  - Independent `_audit/r3_gate3b_master_v3_audit.py` → exit **`0`** (**`issues=0, warnings=0`**):
    - Exact **`937 × 53`** across `master_datasets.{jsonl,tsv,csv,parquet}`; original 45 v2.0 columns intact (`sync_evidence_level` untouched at `L4=0`); 8 new live-audit columns verified across all formats (Parquet Arrow types `int64` / `bool` / `string`).
    - Exact 1:1 parity against `live_download_audit.jsonl` across all `728` `open_direct` canonical primary (`PASS_READY=436, PASS_WITH_CAVEATS=243` → **`679/728 = 93.27%`** usable, `3,689,660.23 h` / excl. 3M h `689,660.23 h` / `42,187.69 GB/GiB`; `CORRUPT=30, BLOCKED=13, EMPTY=4, SKIPPED=2`), `90` `NEEDS_CREDENTIAL_NOT_PROBED`, `119` `NOT_CANONICAL_PRIMARY` (209 non-probed rows strictly `null` bytes/decoded & `'not_applicable'`).
    - Canonical `sync_evidence_level_v3` verified: **`L4=212`** (`81` Brain-Heart L4), `L3=110`, `L2=96`, `L1=8`, `L0=392` (`sum=818`).
    - `master_summary_stats.json` (`master_v3.0`) & `full_compute_sizing_results.json` (`compute_sizing_v3.0`) verified; zero UTF-8 BOM, zero local drive path leaks, zero broken relative MD links across both `master-synthesis/` and `reports/` ZH/EN v3.0 reports.

### 3C. `release-bundles-v3` Staged GH + HF Bundles (`probe-companions`, board #178) — **VERIFIED PASS (0 P0/P1; ready for maintainer-authorized push)**
- **Commands & Unpiped Exit Codes (`python -B`)**:
  - `prepare_release.py --self-test` → exit **`0`** (`GH+HF clean pass + 28/28 negative controls caught`).
  - `test_prepare_release.py` → exit **`0`** (`Ran 14 tests in 2.061s — OK`).
  - `prepare_release.py --verify-release <gh_repo>` → exit **`0`** (`0 issues`).
  - `prepare_release.py --verify-release <hf_repo>` → exit **`0`** (`0 issues`).
  - Independent hostile `_audit/r3_gate3c_release_v3_audit.py` + 6-Parquet full string-column leak scan:
    - **`gh_repo`**: **`106`** files (`28,365,739 B` / `27.05 MiB`, max file `4.09 MiB` ≤ 25 MiB), `71` relative MD links (`0` broken), `.git` HEAD preserved at **`b15a218`** (zero unauthorized commits or remote pushes).
    - **`hf_repo`**: **`105`** files (`28,362,778 B` / `27.05 MiB`), `54` relative MD links (`0` broken), `104/104` shared non-README files **100% SHA-256 identical** (`only_gh=[]`, `only_hf=[]`, `sha_diff=[]`).
    - **All 6 Hugging Face YAML Interactive Parquet Configs Verified on Disk (`yaml.safe_load` valid, `0` privacy/path hits across every string column!)**:
      1. `master_catalog`: `master/master_datasets.parquet` → **`(937, 53)`** (`264,243 B`)
      2. `live_download_audit`: `live-audit/live_download_audit.parquet` → **`(889, 57)`** (`175,489 B`)
      3. `signal_text_qa`: `companions/signal-text-qa/signal_text_datasets.parquet` → **`(76, 36)`** (`51,561 B`)
      4. `companion_clinical_ehr`: `companions/companion-clinical-ehr/companion_ehr_datasets.parquet` → **`(60, 36)`** (`50,254 B`)
      5. `openneuro_companions`: `companions/openneuro-companion-files/openneuro_companion_inventory.parquet` → **`(488, 78)`** (`145,141 B`)
      6. `prior_fm_benchmarks`: `benchmarks/prior-fm-benchmarks/prior_fm_benchmarks.parquet` → **`(41, 24)`** (`31,602 B`)
    - **Hygiene, AST & Privacy**: `0` forbidden dirs (`_cache`/`cache`/`audit-cache`/`__pycache__`/`manifests`/`receipts`/`meetings`/`internal-review`/`secrets`), `0` UTF-8 BOM, `0` Python AST syntax errors across all staged `.py` files after `<LOCAL_TEMP_DIR>/` sanitization, `0` real secrets/tokens/private names/local drive path leaks (`81` raw scanner hits manually audited: public HF handle `KennySimpson`, generic `file:///` link-checker code, regex `\s` escape, standard WinRAR path `C:\Program Files\WinRAR\UnRAR.exe`, third-party public dataset contact emails on OpenNeuro/Synapse, and legacy v1/v2 audit notes — zero real leaks!).
    - **H: Cleanup Final Check**: `<LOCAL_TEMP_DIR>/mbs_verify_tmp` leftovers = `[]`, pre-existing `<LOCAL_TEMP_DIR>/` folders untouched.
- **Non-blocking P2 Notes**: GH & HF READMEs report the 4-track `745/799` usable total + per-track table (`141+82+456=679`) without explicitly repeating the literal `679` master-only sum; `verification_log_r3.md` was updated locally with this final 3C entry post-staging (no repack needed).

---

**`verifier-r3` All Gates Complete**: Gate 1 (`manifest-planner` + `decoder-architect` R2 [3×P1 caught & fixed]) → Gate 2 (Track 4 + Track 2 + Track 3 + Track 1 R2 [5×P1 caught & fixed]) → Gate 3A (`live-download-audit`) → Gate 3B (`master-synthesis` v3.0) → Gate 3C (`release-bundles-v3`) — **100% VERIFIED PASS!**
