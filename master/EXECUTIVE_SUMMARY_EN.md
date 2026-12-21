# MultiBioSignal Public Biosignal Dataset Inventory — Executive Summary

Status: **FINAL — ALL 7 MODALITY TRACKS + 36 PRIOR FM BENCHMARKS + COMPUTE SIZING**
Generated UTC: 2026-12-21T19:36:26+00:00

## Key Findings

- **Deduplicated Scale**: Across 7 audited modality tracks (**937** total entries), deterministic rule + normalized-URL deduplication yields **819 canonical primary datasets** (zero unresolved canonical URL collisions; 74 cross-track duplicates, 37 subsets/derivatives, 2 deprecated/removed, 5 synthetic isolated).
- **Declared Lower-Bound Volume (canonical primary)**: **3,348,449** dataset-level subjects (non-linked across hospitals), **15,532,120** recordings, **3,725,162.67 hours** (**725,162.67 hours** excluding MIMIC-III's rounded 'over three million hours' landing-page headline), and **47,467.08 GB/GiB** (mixed decimal/binary units).
- **Brain–Heart & Multimodal Sync**: **244** canonical primary datasets achieve `L3_shared_container_or_hardware_clock` (metadata/container evidence only; **`L4_waveform_verified_sync = 0`** as no waveforms were downloaded), including **75** co-recording EEG/PSG with ECG/PPG/BVP.
- **Commercial Licensing Reality**: Excluding non-commercial (`NC`), conflict-flagged, and unreported-license entries leaves **749/819** clearly commercially permissive canonical datasets by count (**3,085,470.85 h** incl. MIMIC-III ODbL share-alike), **but only 85,470.85 h (11.8%) of the 725,162.67 h non-MIMIC-III exact declared hours** because major high-volume corpora (`ICENTIA11K`, `emg2pose`/`emg2qwerty`, `NCHSDB`, `LT-AF wrist PPG`) carry NC terms.
- **Clinical Reports & Diagnostic Text**: **11** canonical rows carry `has_diagnostic_text=True` (**10** bundled in the same repo: `HEEDB v5.0`, `MC-MED`, `NCHSDB`, etc., plus `ecg:mimic-iv-ecg` linked to MIMIC-IV Clinical); **2** additional canonical waveform repos (`ecg:mimic4wdb`, `ecg:mghdb`, plus subset `mimic3wdb-matched`) can link to separate credentialed clinical DBs (**10 + 3 = 13** total). TUH `TUEG v2.0.2` no longer distributes reports with the corpus.
- **Prior FM Context & Compute Sizing**: Compared against 36 audited published biosignal foundation models (max public-only: `LaBraM at Scale` 79,910 h; max mixed/private: `SleepFM-2` 2M h, `Apple WBM` 2.5B h), verified `open_direct` non-MIMIC-III public resources alone reach **691,631 h (8.7×** `LaBraM at Scale`), while true cross-modal EEG+ECG+PPG+EMG+text pretraining remains open. Dense (non-sparse) BF16 GPU-hour bands (`H100=989`, `A100=312`, `RTX_5090=209.5`, `RTX_4090=165.2 TFLOPS`, MFU `0.25–0.45`) are archived in `full_compute_sizing_results.json`.

## Deliverables

- `master_datasets.{parquet,csv,tsv,jsonl}` — unified 37-column schema (30 standard + 7 dedup/compliance columns)
- `dedup_map.json` — deterministic explicit + URL-based cross-track dedup registry
- `master_summary_stats.json` — full reproducible breakdowns (all / excl. MIMIC-III 3M h / commercial-clear)
- `full_compute_sizing_results.json` — 3 cumulative access tiers × 3 tokenizers × 5 model sizes × 4 GPUs
- `MultiBioSignal_公开数据全量调研总报告.md` — full Chinese technical & executive report
