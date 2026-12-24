# MultiBioSignal Public Biosignal Dataset Inventory — Executive Summary (v3.0)

Status: **FINAL v3.0 — 7 MODALITY TRACKS + 4 ROUND-2 AUDITED TRACKS + ROUND-3 LIVE DOWNLOAD & BINARY WAVEFORM AUDIT (799/799 PROBED, 159.42 GiB DECODED & CLEANED, 212 VERIFIED L4 / 81 BRAIN-HEART L4) + 41 PRIOR FM & AUDIT BENCHMARKS (39 FMs + 2 THEORY/AUDIT) + COMPUTE SIZING + D4-03-3D HARDWARE SKEW HOOK**
Generated UTC: 2026-12-24T02:03:47+00:00 | Schema: **937 × 53** (45 v2.0 cols preserved losslessly + 8 Round-3 live-audit & L4 columns)

## Key Findings

- **Deduplicated Scale (`canonical_primary`)**: **818** unique primary datasets across **937** catalog rows (`728` `open_direct` + `90` credential/registration/application-gated = `818`; zero unresolved URL/DOI collisions).
- **Round 3 Empirical Live Download & Binary Decoding (`799/799` Probed)**: Downloaded and decoded **`5,512/5,609`** real files totaling **`159.42 GiB` (`171.17 GB`)** across all `728` `open_direct` primary datasets plus `71` open signal-text/QA & companion-EHR datasets (`1,920/2,037` binary files decoded; zero-residual temp cleanup `tmp_cleanup_ok=799/799`, min disk free `320.792 GB`). Overall pass rate: **`745/799` (93.24%)**; usable `open_direct` primary datasets: **`679/728` (93.27%: `PASS_READY=436` + `PASS_WITH_CAVEATS=243`)**, representing **`3,689,660.23 h`** (**`689,660.23 h`** excl. MIMIC-III 3M h rounded; `30.92B` 1× `channel_independent_patch` tokens) and **`42,187.69 GB/GiB`**.
- **Waveform-Verified `L4_waveform_verified_sync` (`0 → 212`; Brain–Heart L4 = `81`)**: Strict binary waveform sync verification upgraded **`212`** `open_direct` datasets (`Track 1 PhysioNet=36`, `Track 2 External=9`, `Track 3 OpenNeuro=167`), including **`81` Brain–Heart L4** datasets (`7 + 3 + 71`). Original v2.0 `sync_evidence_level` (`L0`–`L3`) is preserved intact alongside `sync_evidence_level_v3`. Among `201` probed v2.0 `L3` datasets, `134` passed L4 while `67` did not.
- **Empirical Defect & Blocker Discovery**: Identified **`30`** corrupt/unreadable OpenNeuro datasets, **`10`** S3-blocked OpenNeuro datasets + **`3`** blocked external portals (`4` blocked in Track 4), **`4`** empty-waveform primary entries, **`2`** skipped README-conflict OpenNeuro releases (`ds005385`, `ds008878`), **`73`** binary-vs-BIDS metadata parity mismatches, **`3`** BioSemi `INT24_MIN` (`-8388608`) sentinel datasets, and **`0`** SHA-256 checksum mismatches.
- **Declared Lower-Bound Volume & Commercial Licensing**: Full `818` canonical primary totals **3,348,418** dataset-level subjects, **15,532,120** recordings, **3,725,162.67 h** (**725,162.67 h** excl. MIMIC-III rounded 3M h; `open_direct` **691,631.47 h**), **47,466.84 GB/GiB**. Strictly commercial-clear: **745/818** canonical datasets (**82,814.85 h = 11.42%** of non-MIMIC-III exact hours; `Tier A` 1× tokens excl. MIMIC-III 3M h = **3.06B** vs `24.66B` incl. MIMIC-III).
- **Diagnostic Text & Round 2 Companion Ecosystem**: **11** canonical waveform repos carry diagnostic text (`8` bundled + `1` both bundled & linked [`mimic-iv-ecg`] + `2` linked external clinical DB). Round 2 adds **76** signal-text/QA datasets (incl. **`BDSP Neurotech EEG`**: `4,912` subj, `212,133 h`, `10.2 TB [10,444.8 GiB]`, `18,402` reports, `CC BY-NC 4.0`; `closed_not_public` models strictly excluded), **60** companion EHR/imaging/stimulus/harness records (`noddi_eeg_fmri` live OSF API `CC BY 4.0`), **488** full OpenNeuro trees (**938,347** paths), and **`Pulsewatch2025`** (~2 TB, `10.1109/TBME.2025.3613471`).
- **Portal Upgrades**: **7/12** v1.0 `paper_only_needs_portal_check` entries upgraded to `primary_page_verified` (remaining **5** genuinely blocked/redirected/TLS-broken).

## Deliverables

- `master_datasets.{parquet,csv,tsv,jsonl}` — unified 937 × 53 schema (45 v2.0 cols + 8 Round-3 live-audit/L4 cols; UTF-8 no BOM)
- `dedup_map.json` — explicit + URL dedup registry + OpenNeuro clone-cluster overcount quantification
- `master_summary_stats.json` — `master_v3.0` stats, v1→v2 & v2→v3 deltas, `live_probe_summary` (799 probed, 212 L4, 81 brain-heart L4, 30 corrupt + 10 S3 blocked lists)
- `full_compute_sizing_results.json` — `compute_sizing_v3.0` (4 canonical scenarios + 3 live-verified usable `open_direct` scenarios × 3 tokenizers × 5 model sizes × 4 GPUs)
- `MultiBioSignal_公开数据全量调研总报告.md` — full Chinese master report (v3.0; incl. Section 11 full 799-dataset live download/decode & L4 empirical verification)
- `../live-download-audit/live_download_audit.{jsonl,tsv,parquet}` & `全量公开数据集实操下载与波形解码体检报告.md` — full 889-row Round-3 live binary audit ledger
- `../_audit/d403_3d_prescreen.py` — zero-training `D4-03-3D + SlotRaw` EEG sequential ADC-MUX hardware skew prescreening hook
