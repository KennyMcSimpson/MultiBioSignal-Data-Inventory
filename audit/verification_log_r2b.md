# Round 2 Red-Team Verification Log — `verifier-r2b`

- **Verifier**: `verifier-r2b` (strictly read-only on all author directories)
- **Assigned Tracks**:
  1. `openneuro-files-scout` (`data-inventory/openneuro-companion-files/`, Option B authorized in board #69)
  2. `retro-auditor` (`data-inventory/retrospective-audit/`)
- **Owned Files**: `data-inventory/_audit/verification_log_r2b.md`, `data-inventory/_audit/r2b_*.py`, `data-inventory/_audit/r2b_*.json`
- **Python**: `python -B` (UTF-8 no BOM)

## Baseline Snapshots (Pre-Submission)

- `r2b_baseline_snapshot.json`: **1,541** existing files in `data-inventory/` (excluding `_audit/`), sha256 + size + mtime_ns (mtime_ns + size for `openneuro-eeg/audit-cache/`).
- `r2b_reports_snapshot.json`: **9** existing files in `reports/`, sha256 + size + mtime_ns.
- `r2b_openneuro_cache_groundtruth.json`: Independent scan of `openneuro-eeg/audit-cache/`:
  - `trees/*.json.gz`: **488** datasets, `0` tag mismatches vs `完整调研证据.json`
  - `sum(total_paths)` = **`938,347`** vs `sum(len(files))` = **`689,275`** (diff **`249,072`**, caused by `openneuro-eeg/audit_fetch.py:94-97` pre-filtering out `participants.tsv`, `phenotype/`, `stimuli/`, `code/`, `dataset_description.json`, `LICENSE*`, non-EEG `derivatives/`/`sourcedata/`!)
  - `null_entries` = `0`, `dir_entries_in_files` = `0`
  - AppleDouble/junk in filtered 689k cache = `412` files across `18` datasets
  - Cached texts (`audit-cache/texts/`): `166` batches, `64,980` rows — OK: `eeg=58,793`, `physio=3,024`, `channels=2,218`, `docs=908` (`changes*=457`, `readme*=451`); FAIL: `docs=25`, `channels=8`, `eeg=4`
  - Note: Option B approved in board #69 (`openneuro-companion-files/_cache/full_trees/` + `_cache/companion_headers/`).

## Verification Results

### 1. `openneuro-files-scout` (`openneuro-companion-files/`)
- **Round 1 Status: REJECTED (3×P1 + 1×P2, board #72)** — fixed in board #76.
- **Round 2 Status: VERIFIED PASS (zero P0/P1)**
  - `r2b_tree_crosscheck.py --check-baseline` → exit `0` (`1,541` baseline `data-inventory/` files + `9` `reports/` files SHA-256 untouched; `openneuro-eeg/` untouched).
  - `audit_openneuro_companions.py --self-test` → exit `0` (`16/16` controls + live parity `rows=488, sum_paths=cat_sum_all=938,347, checked_tokens=15`).
  - `r2b_verify_openneuro_r2.py` → exit `0` (**`FINAL ISSUES (0)`**):
    - **P1-A closed**: `has_events_tsv=433` strictly verified against raw `*_events.tsv/.tsv.gz/.csv`; `has_events_json_only=3` (`ds003810`, `ds004200`, `ds005079`); `derivatives_events_tsv_count` across `15` datasets (`ds003555=227`).
    - **P1-B closed**: `clinical_cohort=37` (excluded `ds003380` → `animal_model_experimental`, `ds005620` → `experimental_intervention_healthy`, `ds004796` → `risk_factor_healthy_cohort`, `ds005863`/`ds006018` → `symptom_scale_only=67`, verified `ds006018` `participants.json` codes `ADHD_binary` from `ASRS-V1.1`; restored `ds003194`/`ds003195`; updated `ds007864`/`ds007865` excerpts to verbatim UPDRS III; verified `ds006036` `participants.tsv` `88` rows with `Group` + `MMSE`).
    - **P1-C closed**: `language_text_paradigm=44` (`ds003004`, `ds004514`, `ds004517`, `ds004579`, `ds007521`, `ds009082`, `ds005932` all confirmed `[]`; `ds008257` excerpt centered on `5 sentence text descriptions, 1 spoken transcription`).
    - **P2 closed**: `has_any_beh_subdir=61` (exact match), `has_raw_beh_subdir=52` (properly excludes `ds006840`'s `sub-01/sourcedata/beh/`), `has_beh_dir=51` (mutually exclusive).
    - **Parity & hygiene**: `JSONL(488) == TSV(488)` (`0` scalar mismatches), `diagnostic_companion_type_dist` sums to `488` (`14+23+79+372`), `0` missing MD tokens, `0` UTF-8 BOM, `0` broken MD links.
    - **R1 retained verifications**: `938,347 = 689,275 + 249,072` (`orig_missing_from_full=0`), Live OpenNeuro GraphQL 1:1 match (`ds003810`/`ds004574`/`ds005170`), 29-tree stratified re-parse `0` mismatches, `ds006033`/`ds007315` SHA1 dedup genuine.

### 2. `retro-auditor` (`retrospective-audit/`)
- **Status: VERIFIED PASS (zero P0/P1; 1 minor P2 note)**
- **Commands & Exit Codes**:
  - `r2b_tree_crosscheck.py --check-baseline` → exit `0` (`1,541` baseline `data-inventory/` files + `9` `reports/` files SHA-256 untouched).
  - `audit_retrospective.py --self-test` → exit `0` (`1 positive + 10/10 negative controls rejected`).
  - `r2b_retro_check.py` → `reports/` `9/9` SHA-256 exact match, `0` BOM, `0` broken MD links (script exit `1` only due to schema key-name mismatch `global_id` vs `dataset_id` and dict shapes; verified directly in `r2b_verify_retro_part2.py` & `r2b_verify_retro_final.py`, both exit `0`).
- **Independent Hostile Cross-Checks (exit `0`)**:
  - `companion_enrichment_patch.json`: `63/63` `global_id`s exist in `master_datasets.jsonl`, `0` empty `evidence_source`/`evidence_excerpt`.
  - `P1-01` `commercial_filter_regex`: exact math verified (`nsrr:stages` FP; `challenge-2018` `266.6 GB`, `swec_ethz_longterm` `2,656.0 h`, `mahnob_hci`, `ext:mped`, `ext:seed-vig` FNs → `749→745`, `85,470.85→82,814.85 h`, `11.79%→11.42%` over `725,162.67 h`).
  - `P1-02` `nsrr:sleepaccel ↔ physionet:sleep-accel`: both confirmed `canonical_primary` (31 subj each; PhysioNet HTTP 200).
  - `P1-03` `has_diagnostic_text=True`: live PhysioNet verified `argo` (WFDB point labels only), `smartwatch-and-12-lead-ecg` (self-reported meta only), `mimic-iv-ecg` (`machine_measurements.csv` + clinical note link), plus `mimic4wdb`/`mghdb` bool-vs-location mismatch confirmed in master.
  - `P1-04` Brain-heart L3: `ppg:vitaldb`, `eeg-other:physionet_chbmit` (chb04 ECG subset), `multimodal-psg-eog:physionet:ucddb`, `eeg-other:caueeg` all confirmed `L3_shared_container_or_hardware_clock`.
  - `P1-05` `Pulsewatch2025`: live Synapse API `syn23565056/wiki/608635` confirmed `modifiedOn=2025-10-12T19:05:21.309Z`, DOI `10.1109/TBME.2025.3613471`, `~2TB` Google Drive.
  - `portal_rechecks_12`: all 12 expected IDs covered; ALL 7 upgraded URLs verified live HTTP 200 (`syn21985690` 7 files confirmed `modifiedOn=2026-12-14T22:39-23:01Z`; `kaggle_fors_emg` `318219946 bytes` = `0.3182 GB` & `ODbL 1.0` confirmed live; `bremen_emg_uka` genuine 933 B registration form); `mahnob_hci` HTTP 404 & `putemg_poznan` TLS error confirmed live.
  - Live GH (`7,090` chars) & HF (`5,005` chars) READMEs exact match to cached `_GH_README.md` / `_HF_README.md`; 3/3 sampled FM arXiv links HTTP 200 (`bendr`, `biot`, `neuro_gpt`); MD contains all 12 headline numbers.
- **Minor P2 note (non-blocking)**: `cpsc-2020` upgraded via `DeepPSP/torch_ecg` Python wrapper docstring (`2020.icbeb.org` DNS dead); transparently documented in `notes`. Master v2.0 may optionally distinguish `secondary_mirror_verified`.

### 3. `retro-auditor` — Master Catalog v2.0 (`master-synthesis/`)
- **Status: VERIFIED PASS (zero P0/P1)**
- **Commands & Exit Codes (`python -B`)**:
  - `build_master_catalog.py --self-test` → exit `0` (`8 negative controls + P1-01 regex + P1-04 BH-L3 + URL/DOI dedup + shared-portal + synthetic`).
  - `test_master_catalog.py` → exit `0` (`4/4 OK`, incl. 45-col Parquet roundtrip).
  - Independent `r2b_verify_master_v2.py` + follow-up check (correcting MIMIC-III 3M h ID to `ppg:physionet_mimic3wdb`):
    - **Upstream source tracks & `reports/` untouched**: ZERO changes in any source track or `9` `reports/` files (only authorized `_publish/{prepare_release.py,test_prepare_release.py}` updated by `@companion-ehr-scout` per #82/#83).
    - **Schema & Parquet parity**: exact **`937 × 45`** across JSONL/TSV/CSV/Parquet; first `37` cols byte-exact match to v1.0 snapshot; exact `8` new cols; `0` `NaN`/`Inf`, `0` `null` license, `0` `L4_waveform_verified_sync`, `0` `closed_not_public` leaked into canonical; `0` BOM, `0` broken MD links.
    - **Dedup & Totals**: `canonical_primary=818`, `cross_track_duplicate=75`, `subset_or_derived=37`, `deprecated_or_removed=2`, `synthetic_or_non_waveform=5` (sum=`937`); `nsrr:sleepaccel` demoted vs `physionet:sleep-accel` canonical; shared URLs limited to legitimate multi-dataset portals (`bnci-horizon-2020.eu` ×4, `zenodo.org/records/15900394` DOD-H/DOD-O ×2); storage `47,466.84 GB/GiB`, subjects `3,348,418`, recordings `15,532,120`, hours `3,725,162.67 h` (`725,162.67 h` excl. MIMIC-III 3M h, `691,631.47 h` open_direct excl. MIMIC-III 3M h).
    - **P1-01 / P1-03 / P1-04 / Portals**: commercial-clear `745/818` (`744` excl. MIMIC-III = `82,814.85 h`, `11.42%`); `Tier A` `channel_independent_patch` `1×` tokens = `24,655,582,351` (`24.66B`) incl. MIMIC-III vs `3,055,582,351` (`3.06B`) excl. MIMIC-III (diff = exact `21.6B`); `has_diagnostic_text == (diagnostic_text_location != 'none_declared')` holds on `937/937` rows (`11` canonical, 3 FPs removed, `ecg:mimic-iv-ecg` = `bundled_and_linked_external`); `brain_heart_l3=75` net (`+4/-4`, confirmed `bestair`/`heartbeat`/`numom2b`/`riccadsa`/`pvdomics` carry zero EEG channels in master); `paper_only=5` canonical remaining; `not_reported` license = `36`; `kaggle_fors_emg` = `0.3182 GB` & `ODbL 1.0`.
    - **Enrichment & OpenNeuro propagation**: `488/488` OpenNeuro rows match `openneuro_companion_inventory.jsonl` (`0` mismatches on `clinical_cohort_status` & `language_text_paradigm_flags`); 8-col coverage `/818` = `clinical_tabular=200`, `stimulus_or_transcript=149`, `linked_imaging=51`, `linked_text_qa=32`, `linked_companion_ehr=91`; `noddi_eeg_fmri` `CC BY 4.0`, `Pulsewatch2025`, `BDSP Neurotech EEG` `212,133 h`, and `SensorLM` quarantine all present in summary/ZH report (`md_zh` missing `0/22` key tokens; `md_en` lacks literal `SensorLM` string — non-blocking P2 note).
