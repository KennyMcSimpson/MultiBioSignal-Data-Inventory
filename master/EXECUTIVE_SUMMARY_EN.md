# MultiBioSignal Public Biosignal Dataset Inventory — Executive Summary (v2.0)

Status: **FINAL v2.0 — 7 MODALITY TRACKS + 4 ROUND-2 AUDITED TRACKS + 36 PRIOR FMs + COMPUTE SIZING**
Generated UTC: 2026-12-22T03:01:51+00:00 | Schema: **937 × 45** (37 v1.0 cols + 8 companion/text/EHR/OpenNeuro cols)

## Key Findings

- **Deduplicated Scale (`canonical_primary`)**: **818** unique primary datasets across **937** catalog rows (v1→v2 `-1` after merging `nsrr:sleepaccel` into `physionet:sleep-accel`; zero unresolved URL/DOI collisions; `L4_waveform_verified_sync = 0`).
- **Declared Lower-Bound Volume**: **3,348,418** dataset-level subjects, **15,532,120** recordings, **3,725,162.67 h** (**725,162.67 h** excl. MIMIC-III rounded 3M h; `open_direct` **691,631.47 h**), **47,466.84 GB/GiB**.
- **Brain–Heart `L3` Sync**: **244** `L3` datasets total; **75** strictly verified co-recording EEG/iEEG with ECG/PPG/BVP (net `0` vs v1.0, swapping **+4** true brain-heart `VitalDB`/`CHB-MIT`/`UCDDB`/`CAUEEG` in and **-4** HSAT/no-declared-EEG `bestair`/`heartbeat`/`numom2b`/`riccadsa` out; `riccadsa` OSA subgroup noted separately; HSAT `pvdomics` excluded).
- **Stricter Commercial Licensing Reality**: After fixing `commercial_filter_regex` (1 FP `nsrr:stages` + 5 FNs incl. `challenge-2018` & `swec_ethz_longterm`), **745/818** canonical datasets are commercial-clear (**82,814.85 h = 11.42%** of non-MIMIC-III exact hours; `Tier A` 1× tokens excl. MIMIC-III 3M h = **3.06B** vs `24.66B` incl. MIMIC-III).
- **Diagnostic Text & Round 2 Companion Ecosystem**: **11** canonical waveform repos carry diagnostic text (`8` bundled + `1` both bundled & linked [`mimic-iv-ecg`] + `2` linked external clinical DB; 3 v1.0 false positives removed). Round 2 adds **76** signal-text/QA datasets (incl. **`BDSP Neurotech EEG`**: `4,912` subj, `212,133 h`, `10.2 TB [10,444.8 GiB]`, `18,402` reports, `CC BY-NC 4.0`; `closed_not_public` models strictly excluded), **60** companion EHR/imaging/stimulus/harness records (`noddi_eeg_fmri` live OSF API `CC BY 4.0`), **488** full OpenNeuro trees (**938,347** paths, `249,072` recovered), and **`Pulsewatch2025`** (~2 TB, `10.1109/TBME.2025.3613471`).
- **Portal Upgrades**: **7/12** v1.0 `paper_only_needs_portal_check` entries upgraded to `primary_page_verified` (remaining **5** genuinely blocked/redirected/TLS-broken).

## Deliverables

- `master_datasets.{parquet,csv,tsv,jsonl}` — unified 937 × 45 schema (UTF-8 no BOM)
- `dedup_map.json` — explicit + URL dedup registry + OpenNeuro clone-cluster overcount quantification
- `master_summary_stats.json` — v1→v2 delta, 4 licensing/sizing scenarios, Round 2 enrichment summaries
- `full_compute_sizing_results.json` — 4 scenarios × 3 access tiers × 3 tokenizers × 5 model sizes × 4 GPUs
- `MultiBioSignal_公开数据全量调研总报告.md` — full Chinese master report (v2.0)
