# -*- coding: utf-8 -*-
"""Reproducible Other-Biosignals (iEEG/ECoG/SEEG, fNIRS, MEG, PCG, RESP/EDA/ABP/ICP/SCG/EHG)
dataset inventory builder, strict validator, and Chinese report generator.

Rules enforced:
- Strict UTF-8 without BOM for JSONL, TSV, and Markdown.
- Exact 30-field unified schema matching all MultiBioSignal inventory tracks.
- `primary_modality` in {"iEEG", "fNIRS", "MEG", "PCG", "RESP_EDA_Other"}.
- `license` is ALWAYS a non-empty string ("not_reported" when undisclosed on primary source).
- Strict bijection: `is_multimodal == False` <=> `sync_evidence_level == "L0_single_modality"`.
- Zero `L4_waveform_verified_sync` without waveform inspection.
- Every factual value traces to live primary sources fetched 2026-12-22 in `_cache/`.
- `--self-test` validates live outputs + OpenNeuro catalog totals JSON + 11 negative controls.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

OUT_DIR = Path(__file__).resolve().parent
CACHE_DIR = OUT_DIR / "_cache"
JSONL_PATH = OUT_DIR / "other_biosignals_datasets.jsonl"
TSV_PATH = OUT_DIR / "other_biosignals_datasets.tsv"
MD_PATH = OUT_DIR / "其他生理信号模态_iEEG_fNIRS_MEG_PCG_EDA_调研.md"

VERIFIED_UTC = "2026-12-22T03:18:00+00:00"

SCHEMA_FIELDS = [
    "dataset_id",
    "name",
    "repository",
    "version_or_snapshot",
    "primary_url",
    "paper_doi_or_url",
    "primary_modality",
    "modalities_present",
    "is_multimodal",
    "sync_evidence_level",
    "sync_evidence_notes",
    "recording_type",
    "raw_or_processed",
    "n_subjects",
    "n_recordings",
    "total_hours_declared",
    "duration_basis",
    "storage_gb_declared",
    "sampling_rate_hz",
    "channel_count",
    "file_formats",
    "access_tier",
    "license",
    "clinical_or_task_labels",
    "has_diagnostic_text",
    "population_species",
    "overlap_or_dedup_notes",
    "verification_status",
    "verified_utc",
    "evidence_excerpt",
]

LIST_FIELDS = {"modalities_present", "file_formats", "clinical_or_task_labels"}
BOOL_FIELDS = {"is_multimodal", "has_diagnostic_text"}
NUM_FIELDS = {"n_subjects", "n_recordings", "total_hours_declared", "storage_gb_declared"}

VALID_PRIMARY_MOD = {"iEEG", "fNIRS", "MEG", "PCG", "RESP_EDA_Other"}
VALID_SYNC = {
    "L0_single_modality",
    "L1_same_dataset_unlinked",
    "L2_same_subject_or_session_name",
    "L3_shared_container_or_hardware_clock",
    "L4_waveform_verified_sync",
}
VALID_REC_TYPE = {"continuous", "epoched", "mixed", "short_snapshot", "unknown"}
VALID_RAW_PROC = {"raw_declared", "preprocessed_declared", "mixed", "derivative_declared", "unknown"}
VALID_ACCESS = {"open_direct", "open_registration", "credentialed_dua", "restricted_application"}
VALID_VERIF = {"api_tree_verified", "primary_page_verified", "paper_only_needs_portal_check"}

CROSS_TRACK_OVERLAP_IDS = {
    "openneuro_ds004752",   # also in openneuro-eeg 488
    "openneuro_ds004514",   # also in openneuro-eeg 488
}


def _rec(**kw: Any) -> dict[str, Any]:
    row = {k: None for k in SCHEMA_FIELDS}
    row["population_species"] = "human"
    row["has_diagnostic_text"] = False
    row["verified_utc"] = VERIFIED_UTC
    row.update(kw)
    return row


def build_records() -> list[dict[str, Any]]:
    R: list[dict[str, Any]] = []

    # =========================================================================
    # 1. iEEG / ECoG / SEEG (9 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="swec_ethz_longterm",
        name="SWEC-ETHZ Long-term iEEG Database",
        repository="ETH Zurich / Inselspital Bern",
        version_or_snapshot="portal_live_2026",
        primary_url="http://ieeg-swez.ethz.ch/",
        paper_doi_or_url="http://ieeg-swez.ethz.ch/",
        primary_modality="iEEG",
        modalities_present=["iEEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Continuous intracranial EEG (strip, grid, depth electrodes); median-referenced & 0.5-120 Hz bandpass filtered.",
        recording_type="continuous",
        raw_or_processed="preprocessed_declared",
        n_subjects=18,
        n_recordings=None,
        total_hours_declared=2656.0,
        duration_basis="declared_total_2656_hours_on_official_page",
        storage_gb_declared=None,
        sampling_rate_hz="512; 1024",
        channel_count=None,
        file_formats=["MAT"],
        access_tier="open_direct",
        license="Free for research and education purposes (SWEC-ETHZ terms)",
        clinical_or_task_labels=["pharmacoresistant_epilepsy", "116_seizures", "seizure_onset_end"],
        overlap_or_dedup_notes="Independent Swiss clinical iEEG cohort; note short-term 16-patient dataset (swec_ethz_shortterm) is hosted on same page — confirm patient overlap before merging.",
        verification_status="primary_page_verified",
        evidence_excerpt="Live http://ieeg-swez.ethz.ch/ HTTP 200: '116 seizures in 2656 hours of anonymized and continuous intracranial electroencephalography (iEEG) of 18 patients... band-pass filtered between 0.5 and 120 Hz... 512 or 1024 Hz... free of charge only for research and education purposes.'",
    ))

    R.append(_rec(
        dataset_id="swec_ethz_shortterm",
        name="SWEC-ETHZ Short-term iEEG Database",
        repository="ETH Zurich / Inselspital Bern",
        version_or_snapshot="portal_live_2026",
        primary_url="http://ieeg-swez.ethz.ch/",
        paper_doi_or_url="http://ieeg-swez.ethz.ch/",
        primary_modality="iEEG",
        modalities_present=["iEEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Short-term anonymized iEEG datasets (strip, grid, depth electrodes).",
        recording_type="short_snapshot",
        raw_or_processed="preprocessed_declared",
        n_subjects=16,
        n_recordings=100,
        total_hours_declared=None,
        duration_basis="not_reported_in_excerpt",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT"],
        access_tier="open_direct",
        license="Free for research and education purposes (SWEC-ETHZ terms)",
        clinical_or_task_labels=["pharmacoresistant_epilepsy", "epilepsy_surgery"],
        overlap_or_dedup_notes="Hosted alongside swec_ethz_longterm from same Inselspital Bern SWEC center; potential patient overlap with long-term 18-patient cohort.",
        verification_status="primary_page_verified",
        evidence_excerpt="Live http://ieeg-swez.ethz.ch/ HTTP 200: 'Short-term Dataset and Algorithms... 100 anonymized intracranially recorded electroencephalographic (iEEG) datasets of 16 patients with pharmaco-resistant epilepsy'.",
    ))

    for dsid, tag, nm, nsub, nfiles, gb, mods, is_mm, sync_lvl, sync_n, lbls, ov in [
        ("openneuro_ds004789", "3.1.0", "Delayed Free Recall of Word Lists (UPenn RAM)", 280, 7425, 576.31,
         ["iEEG"], False, "L0_single_modality", "BIDS iEEG-only snapshots (no second waveform modality).",
         ["free_recall", "memory", "UPenn_RAM"],
         "UPenn RAM family hosted on OpenNeuro (no overlap w/ 488 EEG snapshot). Potential cross-task patient overlap with ds004809/ds005059/ds005411/ds005522/ds004865 — do NOT sum RAM subject counts as unique patients!"),
        ("openneuro_ds004809", "2.2.0", "Categorized Free Recall (UPenn RAM)", 258, 7226, 477.18,
         ["iEEG"], False, "L0_single_modality", "BIDS iEEG-only snapshots.",
         ["categorized_free_recall", "semantic_memory", "UPenn_RAM"],
         "UPenn RAM family hosted on OpenNeuro (no overlap w/ 488 EEG snapshot). Potential cross-task patient overlap with ds004789/ds005059/ds005411."),
        ("openneuro_ds004080", "1.2.4", "CCEP ECoG dataset across age 4-51", 74, 930, 269.11,
         ["iEEG"], False, "L0_single_modality", "BIDS ECoG cortico-cortical evoked potentials (CCEP).",
         ["CCEP", "ECoG", "age_4_51", "electrical_stimulation"],
         "Independent OpenNeuro iEEG dataset (not in 488 EEG snapshot)."),
        ("openneuro_ds005059", "1.0.6", "Paired Associates Learning (UPenn RAM)", 72, 2003, 167.3,
         ["iEEG"], False, "L0_single_modality", "BIDS iEEG-only snapshots.",
         ["paired_associates_learning", "memory", "UPenn_RAM"],
         "UPenn RAM family hosted on OpenNeuro (no overlap w/ 488 EEG snapshot). Potential cross-task patient overlap with ds004789/ds004809."),
        ("openneuro_ds005398", "1.1.3", "Open iEEG Dataset (Pediatric iEEG, Wayne State & UCLA)", 185, 1301, 102.19,
         ["iEEG"], False, "L0_single_modality", "BIDS pediatric iEEG dataset.",
         ["pediatric_iEEG", "epilepsy"],
         "Independent OpenNeuro pediatric iEEG dataset (not in 488 EEG snapshot)."),
        ("openneuro_ds005411", "1.0.1", "Free Recall of Word Lists with Repeated Items (UPenn RAM)", 48, 1370, 157.36,
         ["iEEG"], False, "L0_single_modality", "BIDS iEEG-only snapshots.",
         ["free_recall_repeated", "memory", "UPenn_RAM"],
         "UPenn RAM family hosted on OpenNeuro (no overlap w/ 488 EEG snapshot). Potential cross-task patient overlap with ds004789."),
        ("openneuro_ds004752", "1.0.1", "Intracranial EEG, scalp EEG & beamforming (verbal WM)", 15, 904, 10.23,
         ["iEEG", "EEG"], True, "L2_same_subject_or_session_name",
         "Both ieeg and eeg modalities declared in OpenNeuro BIDS snapshot; waveform-level sync not inspected.",
         ["epilepsy", "verbal_working_memory", "simultaneous_iEEG_EEG"],
         "CROSS-TRACK OVERLAP: Also present in openneuro-eeg 488-dataset snapshot (ds004752) — exclude from combined grand totals!"),
    ]:
        num_id = dsid.split("_")[1]
        R.append(_rec(
            dataset_id=dsid,
            name=nm,
            repository="OpenNeuro",
            version_or_snapshot=tag,
            primary_url=f"https://openneuro.org/datasets/{num_id}",
            paper_doi_or_url=f"https://openneuro.org/datasets/{num_id}",
            primary_modality="iEEG",
            modalities_present=mods,
            is_multimodal=is_mm,
            sync_evidence_level=sync_lvl,
            sync_evidence_notes=sync_n,
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=nsub,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis=f"not_reported_in_graphql_summary_{nfiles}_files",
            storage_gb_declared=gb,
            sampling_rate_hz=None,
            channel_count=None,
            file_formats=["BIDS", "iEEG"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=lbls,
            overlap_or_dedup_notes=ov,
            verification_status="api_tree_verified",
            evidence_excerpt=f"Live OpenNeuro GraphQL {num_id} v{tag}: license='CC0', subjects={nsub}, totalFiles={nfiles}, size={gb} GiB, modalities={mods}.",
        ))

    # =========================================================================
    # 2. PCG / Heart Sound (7 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="physionet_challenge_2016",
        name="Classification of Heart Sound Recordings: PhysioNet/CinC Challenge 2016",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/challenge-2016/1.0.0/",
        paper_doi_or_url="https://doi.org/10.1088/0967-3334/37/12/2181",
        primary_modality="PCG",
        modalities_present=["PCG", "ECG_subset"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Paper states some constituent databases include synchronously recorded signals (e.g., ECG in subset A); heterogeneous multi-center archive.",
        recording_type="short_snapshot",
        raw_or_processed="raw_declared",
        n_subjects=1297,
        n_recordings=3126,
        total_hours_declared=None,
        duration_basis="page_notes_3126_vs_paper_abstract_2435_several_sec_to_min",
        storage_gb_declared=1.1,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["WAV", "HEA"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["normal_vs_abnormal_PCG", "heart_valve_disease", "CAD", "S1_S2_segmentation"],
        overlap_or_dedup_notes="Multi-database Challenge aggregation (9 source heart sound DBs). Note recording count difference: live PhysioNet page cites 3,126 vs Liu et al. 2016 abstract 2,435. Live /files/ HTTP 200.",
        verification_status="api_tree_verified",
        evidence_excerpt="PhysioNet v1.0.0 HTTP 200 (/files/ 200), Total uncompressed size: 1.1 GB, ODC-By v1.0, cites 3,126; PMID 27869105: '2435 heart sound recordings in total collected from 1297 healthy subjects and patients... heart valve disease and coronary artery disease'.",
    ))

    R.append(_rec(
        dataset_id="physionet_circor_heart_sound",
        name="The CirCor DigiScope Phonocardiogram Dataset (Challenge 2022)",
        repository="PhysioNet",
        version_or_snapshot="1.0.3",
        primary_url="https://physionet.org/content/circor-heart-sound/1.0.3/",
        paper_doi_or_url="https://doi.org/10.13026/tshs-mw03",
        primary_modality="PCG",
        modalities_present=["PCG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="4 auscultation locations (AV, PV, TV, MV) digital stethoscope PCG at 4 kHz with murmur & S1/S2 annotations.",
        recording_type="short_snapshot",
        raw_or_processed="raw_declared",
        n_subjects=1568,
        n_recordings=5272,
        total_hours_declared=33.5,
        duration_basis="declared_more_than_33.5_hours_on_physionet_page",
        storage_gb_declared=0.55,
        sampling_rate_hz="4000",
        channel_count="1 (4 sequential sites)",
        file_formats=["WAV", "TXT", "TSV"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["heart_murmur", "S1_S2_segmentation", "pediatric_0_21", "clinical_outcome"],
        population_species="human_pediatric_and_young_adult",
        overlap_or_dedup_notes="PhysioNet live RECORDS=3,163 (public training subset of 5,272 total described); /files/ HTTP 200; ODC-By v1.0.",
        verification_status="api_tree_verified",
        evidence_excerpt="'5272 heart sound recordings... 1568 subjects, aged 0-21... totaling more than 33.5 hours... sampled at 4000 Hz'; live RECORDS=3163; Total uncompressed size: 558.9 MB; /files/ HTTP 200.",
    ))

    R.append(_rec(
        dataset_id="physionet_ephnogram",
        name="EPHNOGRAM: Simultaneous ECG and Phonocardiogram Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/ephnogram/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/tjtq-5911",
        primary_modality="PCG",
        modalities_present=["PCG", "ECG", "Env_Audio_Noise"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Custom v2.1 hardware simultaneously acquires ECG, PCG, and environmental audio noise at 8 kHz inside shared WFDB records.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=24,
        n_recordings=69,
        total_hours_declared=34.5,
        duration_basis="estimated_69_records_x_30min_stress_sessions",
        storage_gb_declared=10.5,
        sampling_rate_hz="8000",
        channel_count=None,
        file_formats=["WFDB", "MAT"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["rest_walk_run_bike_stress_test", "simultaneous_ECG_PCG"],
        overlap_or_dedup_notes="Cross-ref ecg-scout (co-records simultaneous ECG). Live /files/ HTTP 200; RECORDS=69.",
        verification_status="api_tree_verified",
        evidence_excerpt="'simultaneous electrocardiogram (ECG) and phonocardiogram... 24 healthy adults... 30min stress-test sessions... sampled at 8kHz with 12-bits'; live RECORDS=69; Total uncompressed size: 10.5 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_senssmarttech",
        name="SensSmartTech: Synchronous ECG, PCG, PPG and ACC Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/senssmarttech/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/fy9p-n277",
        primary_modality="PCG",
        modalities_present=["PCG", "ECG", "PPG", "ACC"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="10 synchronized channels (4 ECG @ 500 Hz, 1 PCG @ 1 kHz, 4 PPG @ 100 Hz, 1 ACC) stored with timestamps in shared CSV records.",
        recording_type="short_snapshot",
        raw_or_processed="raw_declared",
        n_subjects=32,
        n_recordings=338,
        total_hours_declared=2.82,
        duration_basis="computed_338_x_30s",
        storage_gb_declared=0.76,
        sampling_rate_hz="1000 (PCG); 500 (ECG); 100 (PPG)",
        channel_count="10 (4 ECG + 1 PCG + 4 PPG + 1 ACC)",
        file_formats=["CSV"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["rest_vs_post_activity", "polycardiography"],
        overlap_or_dedup_notes="Cross-ref ecg-scout & ppg-scout (contains simultaneous ECG + PPG + PCG + ACC!).",
        verification_status="primary_page_verified",
        evidence_excerpt="'338 30-s recordings taken from 32 healthy volunteers... 10 channels: 4 ECG... 1 PCG (1 kHz)... 4 PPG (100 Hz)... 1 ACC'; Total uncompressed size: 775.0 MB; CC BY 4.0.",
    ))

    R.append(_rec(
        dataset_id="physionet_sufhsdb",
        name="Shiraz University Fetal Heart Sounds Database (SUFHSDB)",
        repository="PhysioNet",
        version_or_snapshot="1.0.1",
        primary_url="https://physionet.org/content/sufhsdb/1.0.1/",
        paper_doi_or_url="https://doi.org/10.13026/42eg-8e59",
        primary_modality="PCG",
        modalities_present=["fetal_PCG", "maternal_PCG"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Maternal heart sounds recorded prior to fetal abdominal PCG for 91 of 109 subjects.",
        recording_type="short_snapshot",
        raw_or_processed="raw_declared",
        n_subjects=109,
        n_recordings=119,
        total_hours_declared=2.98,
        duration_basis="estimated_119_x_90s_avg",
        storage_gb_declared=0.77,
        sampling_rate_hz="16000; 44100",
        channel_count="1",
        file_formats=["WAV"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["fetal_heart_sound", "twin_pregnancy", "maternal_PCG"],
        overlap_or_dedup_notes="Fetal/maternal PCG — keep separate from adult stethoscope screening cohorts.",
        verification_status="primary_page_verified",
        evidence_excerpt="'109 pregnant women... 119 recordings. The average duration of each record is about 90 seconds. The sampling rate was generally 16,000 Hz... a few at 44,100 Hz'; Total uncompressed size: 789.3 MB.",
    ))

    R.append(_rec(
        dataset_id="physionet_fetalheartsounddata",
        name="IISc Fetal Heart Sound Database (IIScFHSDB)",
        repository="PhysioNet",
        version_or_snapshot="1.0",
        primary_url="https://physionet.org/content/fetalheartsounddata/1.0/",
        paper_doi_or_url="https://doi.org/10.13026/9vvw-cx05",
        primary_modality="PCG",
        modalities_present=["fetal_PCG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-channel electronic stethoscope abdominal fPCG recordings.",
        recording_type="short_snapshot",
        raw_or_processed="raw_declared",
        n_subjects=60,
        n_recordings=60,
        total_hours_declared=8.0,
        duration_basis="estimated_60_x_8min_avg",
        storage_gb_declared=0.37,
        sampling_rate_hz="2000",
        channel_count="1",
        file_formats=["WAV"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["fetal_heart_sound", "FHR_denoising"],
        overlap_or_dedup_notes="Hospital fetal PCG benchmark (St. John's Hospital, Bangalore).",
        verification_status="primary_page_verified",
        evidence_excerpt="'60 fetal phonocardiography (fPCG) recordings... 60 subjects... average duration of the recordings is 8 minutes with a sampling frequency of 2 kHz'; Total uncompressed size: 377.2 MB.",
    ))

    R.append(_rec(
        dataset_id="pascal_heart_sound_2011",
        name="PASCAL Classifying Heart Sounds Challenge 2011 (CHSC2011)",
        repository="peterjbentley.com",
        version_or_snapshot="2011_2012_release",
        primary_url="http://www.peterjbentley.com/heartchallenge/index.html",
        paper_doi_or_url="http://www.peterjbentley.com/heartchallenge/index.html",
        primary_modality="PCG",
        modalities_present=["PCG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Dataset A (iStethoscope Pro iPhone) + Dataset B (DigiScope hospital digital stethoscope) WAV/AIF clips.",
        recording_type="short_snapshot",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=832,
        total_hours_declared=None,
        duration_basis="not_reported_176_A_plus_656_B_wav_files",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="1",
        file_formats=["WAV", "AIF", "CSV"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["normal", "murmur", "extra_heart_sound", "artifact", "extrasystole", "S1_S2"],
        overlap_or_dedup_notes="Classic PCG benchmark; note Dataset B uses DigiScope hardware (distinct older 2011 campaign vs CirCor 2014-2015).",
        verification_status="primary_page_verified",
        evidence_excerpt="Live http://www.peterjbentley.com/heartchallenge/index.html HTTP 200: 'Dataset A, containing 176 files in WAV format... Dataset B, containing 656 files in WAV format' (total 832).",
    ))

    # =========================================================================
    # 3. fNIRS (6 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="tu_berlin_shin2017_mi_ma",
        name="TU Berlin Open Access EEG+fNIRS Dataset (Motor Imagery & Mental Arithmetic)",
        repository="TU Berlin ML Group",
        version_or_snapshot="2017_update",
        primary_url="http://doc.ml.tu-berlin.de/hBCI/",
        paper_doi_or_url="https://doi.org/10.1109/TNSRE.2016.2628057",
        primary_modality="fNIRS",
        modalities_present=["fNIRS", "EEG"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Simultaneous BrainAmp EEG + NIRx NIRScout fNIRS hybrid BCI recordings (separate modality files per subject).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=29,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_on_index",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT"],
        access_tier="open_direct",
        license="GNU license terms (declared on portal)",
        clinical_or_task_labels=["motor_imagery", "mental_arithmetic", "hybrid_EEG_fNIRS_BCI"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped as MOABB Shin2017A/B — do NOT double-count!",
        verification_status="primary_page_verified",
        evidence_excerpt="Live http://doc.ml.tu-berlin.de/hBCI/ HTTP 200: 'Data of 29 subjects from the original study... left vs. right hand motor imagery; mental arithmetic vs. resting state... GNU license terms'; PMID 27849545.",
    ))

    R.append(_rec(
        dataset_id="tu_berlin_shin2017_cog",
        name="TU Berlin Simultaneous EEG+fNIRS Cognitive Tasks (n-back, DSR, WG)",
        repository="TU Berlin ML Group / DepositOnce",
        version_or_snapshot="2017_release",
        primary_url="http://doc.ml.tu-berlin.de/simultaneous_EEG_NIRS/",
        paper_doi_or_url="http://dx.doi.org/10.14279/depositonce-5830",
        primary_modality="fNIRS",
        modalities_present=["fNIRS", "EEG"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Simultaneous EEG (Brain Products, 5.67 GB MAT) and NIRS (760 MB MAT) across 3 cognitive tasks.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=26,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_on_page",
        storage_gb_declared=6.43,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT", "BrainVision"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["n_back", "DSR", "word_generation", "hybrid_EEG_fNIRS"],
        overlap_or_dedup_notes="Separate 26-subject cognitive study from 29-subject MI/MA Shin2017 (tu_berlin_shin2017_mi_ma). Storage = 5.67 GB EEG + 0.76 GB NIRS = 6.43 GB.",
        verification_status="primary_page_verified",
        evidence_excerpt="Live http://doc.ml.tu-berlin.de/simultaneous_EEG_NIRS/ HTTP 200: 'Twenty-six healthy participants performed three cognitive tasks: 1) n-back 2) DSR 3) WG... EEG data (MATLAB): 5.67 GB... NIRS data (MATLAB): 760 MB'.",
    ))

    for dsid, tag, nm, nsub, nfiles, gb, mods, is_mm, sync_lvl, sync_n, lbls, ov in [
        ("openneuro_ds009191", "1.0.1", "Cognitive Aging (OpenNeuro fNIRS)", 480, 24544, 248.75,
         ["fNIRS"], False, "L0_single_modality", "Single-modality BIDS NIRS dataset (largest OpenNeuro fNIRS cohort by subjects & GB).",
         ["cognitive_aging", "lifespan"],
         "Not in openneuro-eeg 488-dataset snapshot."),
        ("openneuro_ds007816", "1.1.1", "Visual Semantic Encoding Naturalistic Movies (HD-DOT fNIRS + MRI)", 6, 799, 128.69,
         ["fNIRS", "MRI"], True, "L2_same_subject_or_session_name",
         "High-density diffuse optical tomography (NIRS) and anatomical MRI per subject (non-simultaneous).",
         ["naturalistic_movies", "HD_DOT", "visual_semantic"],
         "Not in openneuro-eeg 488-dataset snapshot. Note primaryModality in OpenNeuro is 'mri'."),
        ("openneuro_ds004514", "1.1.2", "Simultaneous EEG and fNIRS Semantic Decoding", 12, 161, 24.15,
         ["fNIRS", "EEG"], True, "L2_same_subject_or_session_name",
         "Both eeg and nirs present in OpenNeuro BIDS snapshot; waveform-level sync not inspected.",
         ["semantic_decoding", "imagined_animals_tools", "simultaneous_EEG_fNIRS"],
         "CROSS-TRACK OVERLAP: Also present in openneuro-eeg 488-dataset snapshot (ds004514) — exclude from combined grand totals!"),
    ]:
        num_id = dsid.split("_")[1]
        R.append(_rec(
            dataset_id=dsid,
            name=nm,
            repository="OpenNeuro",
            version_or_snapshot=tag,
            primary_url=f"https://openneuro.org/datasets/{num_id}",
            paper_doi_or_url=f"https://openneuro.org/datasets/{num_id}",
            primary_modality="fNIRS",
            modalities_present=mods,
            is_multimodal=is_mm,
            sync_evidence_level=sync_lvl,
            sync_evidence_notes=sync_n,
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=nsub,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis=f"not_reported_in_graphql_summary_{nfiles}_files",
            storage_gb_declared=gb,
            sampling_rate_hz=None,
            channel_count=None,
            file_formats=["BIDS", "SNIRF_or_NIRS"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=lbls,
            overlap_or_dedup_notes=ov,
            verification_status="api_tree_verified",
            evidence_excerpt=f"Live OpenNeuro GraphQL {num_id} v{tag}: license='CC0', subjects={nsub}, totalFiles={nfiles}, size={gb} GiB, modalities={mods}.",
        ))

    R.append(_rec(
        dataset_id="physionet_mental_fnirs",
        name="Mental workload during n-back task (TCD + fNIRS)",
        repository="PhysioNet",
        version_or_snapshot="1.0",
        primary_url="https://physionet.org/content/mental-fnirs/1.0/",
        paper_doi_or_url="https://doi.org/10.13026/zfb2-1g43",
        primary_modality="fNIRS",
        modalities_present=["fNIRS", "TCD_CBFV"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="48-channel fNIRS (HbO/HbR) paired with transcranial Doppler (TCD) cerebral blood flow velocity during n-back.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=14,
        n_recordings=None,
        total_hours_declared=2.57,
        duration_basis="estimated_14_x_11min_session",
        storage_gb_declared=0.23,
        sampling_rate_hz="400 (analog DAQ)",
        channel_count="48 fNIRS",
        file_formats=["CSV_or_TXT"],
        access_tier="open_direct",
        license="PhysioNet Contributor Review Health Data License 1.5.0",
        clinical_or_task_labels=["n_back", "neurovascular_coupling", "mental_workload"],
        overlap_or_dedup_notes="Live /files/mental-fnirs/1.0/ HEAD returned HTTP 200 (open_direct download), though license cites Contributor Review Health Data License 1.5.0.",
        verification_status="api_tree_verified",
        evidence_excerpt="'Fourteen healthy young individuals... HbO and HbR... cerebral Blood Flow Velocity (BFV)... 48 channels... total measurement time of 11 minutes... 400 Hz'; Total uncompressed size: 231.0 MB; HEAD /files/ HTTP 200.",
    ))

    # =========================================================================
    # 4. MEG (6 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="omega_meg",
        name="OMEGA: The Open MEG Archive",
        repository="McGill BIC / Université de Montréal",
        version_or_snapshot="3.1.1 (2025-07-17)",
        primary_url="https://www.mcgill.ca/bic/resources/omega",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2015.04.028",
        primary_modality="MEG",
        modalities_present=["MEG", "MRI"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Resting-state MEG-BIDS (v1.10.0) paired with defaced anatomical T1w MRI (co-registration for 480/644 participants).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=644,
        n_recordings=1800,
        total_hours_declared=150.0,
        duration_basis="declared_over_150_hours_about_1800_recordings",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["BIDS", "MEG"],
        access_tier="open_registration",
        license="OMEGA controlled access (institutional email verification; no Gmail/Yahoo)",
        clinical_or_task_labels=["healthy_444", "PD_161", "ADHD_21", "chronic_pain_18", "resting_state"],
        overlap_or_dedup_notes="Major dedicated open MEG archive; requires institutional email registration (non-public emails prohibited).",
        verification_status="primary_page_verified",
        evidence_excerpt="Live https://www.mcgill.ca/bic/resources/omega HTTP 200: 'Release 3.1.1, 2025-07-17... MEG data from 644 participants: 444 healthy controls and 200 patient volunteers (Parkinson, ADHD, chronic pain). About 1800 resting-state MEG recordings totaling over 150 hours.'",
    ))

    R.append(_rec(
        dataset_id="mous_meg",
        name="MOUS: Mother Of Unification Studies (MEG + MRI)",
        repository="Radboud Data Repository",
        version_or_snapshot="10.34973/37n0-yc51",
        primary_url="https://doi.org/10.34973/37n0-yc51",
        paper_doi_or_url="https://doi.org/10.1038/s41597-019-0020-0",
        primary_modality="MEG",
        modalities_present=["MEG", "MRI", "fMRI", "DWI"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Same 204 participants underwent MRI/fMRI/DWI and MEG in separate sessions (5 min rest MEG, 7 min rest fMRI).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=204,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_total_11360_files",
        storage_gb_declared=1000.0,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["BIDS", "CTF_MEG", "NIfTI"],
        access_tier="open_registration",
        license="Radboud University - Donders Institute - Human Data 1.0 (RU-DI-HD-1.0)",
        clinical_or_task_labels=["language_comprehension", "reading_vs_listening", "resting_state"],
        overlap_or_dedup_notes="DataCite reports '1 TB' (1,000 GB decimal) and '11360 files', rights 'Restricted Access' under RU-DI-HD-1.0 DUA (registration+agreement).",
        verification_status="api_tree_verified",
        evidence_excerpt="DataCite API 10.34973/37n0-yc51: sizes=['1 TB','11360 files'], rights='RU-DI-HD-1.0 (Restricted Access)', pubYear=2019; '204 healthy human subjects... MRI... fMRI... MEG... language task'.",
    ))

    R.append(_rec(
        dataset_id="camcan_meg_cc700",
        name="Cam-CAN Phase 2 Arm 1 (CC700) MEG",
        repository="MRC CBU Data Portal (Cambridge)",
        version_or_snapshot="Phases_1_3_live",
        primary_url="https://camcan-archive.mrc-cbu.cam.ac.uk/dataaccess/",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2014.09.029",
        primary_modality="MEG",
        modalities_present=["MEG", "MRI", "Peripheral_Physio"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Separate BIDS repositories per modality (MRI, MEG, cognitive); physiological measurements acquired in Phase 2.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=647,
        n_recordings=1933,
        total_hours_declared=None,
        duration_basis="647_rest_plus_647_sensorimotor_plus_639_sensory_runs",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["BIDS", "FIF_MEG"],
        access_tier="restricted_application",
        license="Cam-CAN Terms & Conditions (hypothesis proposal by supervisor required)",
        clinical_or_task_labels=["lifespan_aging_18_88", "resting_state", "sensorimotor", "sensory_passive"],
        overlap_or_dedup_notes="EXCLUDED FROM EEG (no scalp EEG — confirmed in eeg-other). Portal rejects student-only requests & vague AI/data-mining requests (supervisors must apply!).",
        verification_status="primary_page_verified",
        evidence_excerpt="Live https://camcan-archive.mrc-cbu.cam.ac.uk/dataaccess/ HTTP 200: 'Phase 2, Arm 1 (CC700) Raw MEG... Resting State 647, Sensorimotor 647, Sensory (passive) task 639... require the supervisors... to request data'.",
    ))

    for dsid, tag, nm, nsub, nfiles, gb, mods, is_mm, sync_lvl, sync_n, lbls, ov in [
        ("openneuro_ds005752", "2.1.0", "The NIMH Healthy Research Volunteer Dataset (MEG + MRI)", 251, 12324, 662.67,
         ["MEG", "MRI"], True, "L2_same_subject_or_session_name",
         "BIDS multimodal MRI+MEG dataset (separate scanning sessions; primaryModality='mri').",
         ["healthy_volunteer", "normative_MEG_MRI"],
         "Largest OpenNeuro MEG dataset by subjects & GB. Not in openneuro-eeg 488-dataset snapshot."),
        ("openneuro_ds004078", "1.2.1", "Synchronized Multimodal Neuroimaging Language Dataset (MEG + MRI)", 12, 5406, 631.1,
         ["MEG", "MRI"], True, "L2_same_subject_or_session_name",
         "BIDS multimodal MEG+MRI language dataset.",
         ["language_processing", "MEG_MRI"],
         "Not in openneuro-eeg 488-dataset snapshot."),
        ("openneuro_ds005356", "1.5.0", "MEG: Major Depression & Probabilistic Learning Task", 85, 630, 161.57,
         ["MEG"], False, "L0_single_modality",
         "Single-modality BIDS MEG dataset.",
         ["MDD", "probabilistic_learning"],
         "Not in openneuro-eeg 488-dataset snapshot."),
    ]:
        num_id = dsid.split("_")[1]
        R.append(_rec(
            dataset_id=dsid,
            name=nm,
            repository="OpenNeuro",
            version_or_snapshot=tag,
            primary_url=f"https://openneuro.org/datasets/{num_id}",
            paper_doi_or_url=f"https://openneuro.org/datasets/{num_id}",
            primary_modality="MEG",
            modalities_present=mods,
            is_multimodal=is_mm,
            sync_evidence_level=sync_lvl,
            sync_evidence_notes=sync_n,
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=nsub,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis=f"not_reported_in_graphql_summary_{nfiles}_files",
            storage_gb_declared=gb,
            sampling_rate_hz=None,
            channel_count=None,
            file_formats=["BIDS", "MEG"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=lbls,
            overlap_or_dedup_notes=ov,
            verification_status="api_tree_verified",
            evidence_excerpt=f"Live OpenNeuro GraphQL {num_id} v{tag}: license='CC0', subjects={nsub}, totalFiles={nfiles}, size={gb} GiB, modalities={mods}.",
        ))

    # =========================================================================
    # 5. Standalone RESP / EDA-GSR / ABP / ICP / SCG / Bio-Z / EHG (12 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="physionet_respiratory_dataset",
        name="Respiratory dataset from PEEP study with expiratory occlusion (with EIT)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/respiratory-dataset/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/d767-e709",
        primary_modality="RESP_EDA_Other",
        modalities_present=["RESP_Pressure_Flow", "Circumference", "EIT"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Venturi pressure/flow, chest/abdominal circumference (100 Hz), and electrical impedance tomography (EIT) aeration.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=80,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_PEEP_4_to_12_cmH2O_steps",
        storage_gb_declared=18.3,
        sampling_rate_hz="100",
        channel_count=None,
        file_formats=["CSV"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["CPAP_PEEP", "asthma", "smokers_vapers", "healthy"],
        overlap_or_dedup_notes="Independent Univ. of Canterbury respiratory cohort (distinct from 20-subj aeration & 30-subj CPAP datasets).",
        verification_status="primary_page_verified",
        evidence_excerpt="'80 adults, breathing with CPAP... PEEP increased from 4 to 12 cmH2O... gauge pressure, flow, dynamic circumference, EIT... sampled at 100Hz'; Total uncompressed size: 18.3 GB; CC BY 4.0.",
    ))

    R.append(_rec(
        dataset_id="physionet_respiratory_heartrate",
        name="Respiratory and heart rate monitoring dataset from aeration study",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/respiratory-heartrate-dataset/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/e4dt-f689",
        primary_modality="RESP_EDA_Other",
        modalities_present=["RESP_Pressure_Flow", "EIT", "ECG", "HRB"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Pressure/flow (100 Hz), 32x32 EIT frames (50 Hz), ECG, and heart-rate belt during breathing maneuvers.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=20,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=5.3,
        sampling_rate_hz="100 (resp); 50 (EIT 32x32)",
        channel_count=None,
        file_formats=["CSV"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["CPAP", "breath_holds", "forced_expiratory"],
        overlap_or_dedup_notes="Same Canterbury lab group as physionet_respiratory_dataset (separate 20-subj study HREC 2023/30). Cross-ref ecg-scout.",
        verification_status="primary_page_verified",
        evidence_excerpt="'20 subjects... pressure and flow (100Hz), EIT (32x32 frame, 50Hz), ECG, and heart-rate belt (HRB)'; Total uncompressed size: 5.3 GB; CC BY 4.0.",
    ))

    R.append(_rec(
        dataset_id="physionet_scg_rhc",
        name="SCG-RHC: Wearable Seismocardiogram and Right Heart Catheter Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/scg-rhc-wearable-database/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/133d-pk11",
        primary_modality="RESP_EDA_Other",
        modalities_present=["SCG", "ECG", "PAP_PCWP_Catheter"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Chest-worn wearable patch (ECG + tri-axial SCG) time-synchronized to invasive Right Heart Catheter PAP/PCWP.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=73,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=11.6,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT_or_CSV"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["pulmonary_arterial_pressure", "PCWP", "heart_failure_NYHA", "vasodilator"],
        overlap_or_dedup_notes="Unique invasive ground-truth cardiac mechanics dataset; cross-ref ecg-scout (contains synchronized ECG).",
        verification_status="primary_page_verified",
        evidence_excerpt="'73 patients (14 inpatients and 59 outpatients)... Right Heart Catheter... wearable ECG and tri-axial seismocardiogram (SCG) time synchronized to PAP and PCWP'; Total uncompressed size: 11.6 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_cebsdb",
        name="CEBSDB: Combined measurement of ECG, Breathing and Seismocardiograms",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/cebsdb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2KW23",
        primary_modality="RESP_EDA_Other",
        modalities_present=["SCG", "ECG", "Breathing"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="4-channel synchronized WFDB records (2 ECG, breathing, SCG).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=20,
        n_recordings=60,
        total_hours_declared=None,
        duration_basis="not_reported_60_records_in_RECORDS",
        storage_gb_declared=2.7,
        sampling_rate_hz=None,
        channel_count="4",
        file_formats=["WFDB"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["supine_basal_music_breathing", "cardiorespiratory"],
        overlap_or_dedup_notes="Cross-ref ecg-scout (also contains ECG).",
        verification_status="api_tree_verified",
        evidence_excerpt="'Combined measurement of ECG, Breathing, and Seismocardiograms... 60 records from 20 volunteers'; live RECORDS=60; Total uncompressed size: 2.7 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_bp_graphene_bioz",
        name="Continuous Cuffless ABP via Graphene Bioimpedance Tattoos",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/bp-graphene-bioimpedance/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/ce62-pc98",
        primary_modality="RESP_EDA_Other",
        modalities_present=["BioZ_Bioimpedance", "ABP_BP"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Radial/ulnar wrist graphene bioimpedance (75 kHz, 24-bit) paired with beat-to-beat continuous BP.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=7,
        n_recordings=None,
        total_hours_declared=28.0,
        duration_basis="estimated_7_subj_x_4h_avg",
        storage_gb_declared=2.3,
        sampling_rate_hz="75000",
        channel_count=None,
        file_formats=["CSV_or_MAT"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["cuffless_BP", "ambulatory_4h", "bioimpedance"],
        overlap_or_dedup_notes="Proof-of-principle 7-subject continuous Bio-Z/BP cohort; check ppg-scout so not conflated with optical PPG.",
        verification_status="primary_page_verified",
        evidence_excerpt="'N=7 subjects... On average, each participant underwent 4±1 hours of continuous BP monitoring... 75 kHz sampling frequency with 24-bit... graphene electronic tattoos (GETs) and bioimpedance (Bio-Z)'; Total uncompressed size: 2.3 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_charisdb",
        name="CHARIS Database (TBI ECG + ABP + ICP)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/charisdb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C24G6F",
        primary_modality="RESP_EDA_Other",
        modalities_present=["ABP", "ICP", "ECG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Bedside SICU multi-channel recordings of ECG, ABP, and ICP at 50 Hz.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_excerpt",
        storage_gb_declared=1.6,
        sampling_rate_hz="50",
        channel_count="3 (ECG, ABP, ICP)",
        file_formats=["WFDB"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["TBI", "neurocritical_care", "intracranial_pressure"],
        overlap_or_dedup_notes="Cross-ref ecg-scout (contains ECG); valuable open-direct ICP/ABP neurocritical waveform cohort.",
        verification_status="primary_page_verified",
        evidence_excerpt="'CHARIS database contains multi-channel recordings of ECG, arterial blood pressure (ABP), and intracranial pressure (ICP) of patients diagnosed with traumatic brain injury (TBI)... sampling rate was 50 Hz'; Total uncompressed size: 1.6 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_neurocritical_pediatric",
        name="Neurocritical care waveform recordings in pediatric patients",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/neurocritical-pediatric/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/5kvn-pp29",
        primary_modality="RESP_EDA_Other",
        modalities_present=["ABP", "ICP", "CBFV"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Time-locked bedside ABP, ICP, and cerebral blood flow velocity (CBFV) at 125 Hz.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=12,
        n_recordings=None,
        total_hours_declared=10.0,
        duration_basis="declared_approx_10_hours_total",
        storage_gb_declared=None,
        sampling_rate_hz="125",
        channel_count=None,
        file_formats=["WFDB_or_CSV"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["pediatric_neurocritical", "ICP", "autoregulation"],
        population_species="human_pediatric",
        overlap_or_dedup_notes="Requires PhysioNet Credentialed Access + CITI + DUA (/files/ HEAD returned HTTP 403).",
        verification_status="primary_page_verified",
        evidence_excerpt="'12 patients... ABP, ICP, and CBFV are sampled at 125 Hz... approximately 10 hours of recorded data'; PhysioNet Credentialed Health Data License 1.5.0 + CITI.",
    ))

    R.append(_rec(
        dataset_id="physionet_target_map",
        name="TARGET-MAP: TCD Autoregulation & Multiparameter Neurocritical DB",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/target-map/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/b53c-b825",
        primary_modality="RESP_EDA_Other",
        modalities_present=["TCD_CBFV", "ABP", "ECG", "ETCO2", "SpO2"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Continuous TCD + multiparameter bedside monitor (ECG 500 Hz; ABP, TCD, SpO2, ETCO2 125 Hz).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=24,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="30_to_60min_daily_up_to_5_days_per_patient",
        storage_gb_declared=None,
        sampling_rate_hz="500 (ECG); 125 (ABP/TCD/SpO2/ETCO2)",
        channel_count=None,
        file_formats=["WFDB_or_CSV"],
        access_tier="open_registration",
        license="PhysioNet Restricted Health Data License 1.5.0",
        clinical_or_task_labels=["neurocritical", "acute_brain_injury", "CPC_outcome", "autoregulation"],
        overlap_or_dedup_notes="Registered user + online DUA (no CITI required -> open_registration). Cross-ref ecg-scout & ppg-scout.",
        verification_status="primary_page_verified",
        evidence_excerpt="'24 neurocritical patients... 30-60 minutes long... up to 5 days... ECG 500 Hz, ABP/TCD/SpO2/ETCO2 125 Hz... Cerebral Performance Category'; PhysioNet Restricted Health Data License 1.5.0.",
    ))

    R.append(_rec(
        dataset_id="physionet_propofol_autonomic",
        name="Behavioral and autonomic dynamics during propofol-induced unconsciousness",
        repository="PhysioNet",
        version_or_snapshot="1.0",
        primary_url="https://physionet.org/content/propofol-anesthesia-dynamics/1.0/",
        paper_doi_or_url="https://doi.org/10.13026/2rbc-1r03",
        primary_modality="RESP_EDA_Other",
        modalities_present=["EDA", "HRV_point_process"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Multimodal point-process indices for HRV and EDA during staged propofol infusion (~3 h/subj).",
        recording_type="continuous",
        raw_or_processed="derivative_declared",
        n_subjects=9,
        n_recordings=9,
        total_hours_declared=27.0,
        duration_basis="estimated_9_subj_x_3h_approx",
        storage_gb_declared=6.6,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT_or_CSV"],
        access_tier="open_direct",
        license="PhysioNet Contributor Review Health Data License 1.5.0",
        clinical_or_task_labels=["propofol_sedation", "autonomic_dynamics", "EDA_HRV"],
        overlap_or_dedup_notes="DERIVED point-process indices! Live HEAD /files/propofol-anesthesia-dynamics/1.0/ returned HTTP 200 (open_direct download), license header Contributor Review 1.5.0.",
        verification_status="api_tree_verified",
        evidence_excerpt="'heart rate variability and electrodermal activity for 9 subjects... propofol sedation... approximately 3 hours of data'; Total uncompressed size: 6.6 GB; HEAD /files/ HTTP 200.",
    ))

    R.append(_rec(
        dataset_id="physionet_electrodermal_activity",
        name="Electrodermal Activity of Healthy Volunteers (Awake & Propofol Sedation)",
        repository="PhysioNet",
        version_or_snapshot="2.0",
        primary_url="https://physionet.org/content/electrodermal-activity/2.0/",
        paper_doi_or_url="https://doi.org/10.13026/136t-7g98",
        primary_modality="RESP_EDA_Other",
        modalities_present=["EDA"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality raw electrodermal conductance (11 awake 1 h @ 256 Hz; 11 propofol ~3 h @ 500 Hz).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=22,
        n_recordings=22,
        total_hours_declared=44.0,
        duration_basis="estimated_11x1h_plus_11x3h_approx",
        storage_gb_declared=None,
        sampling_rate_hz="256 (awake); 500 (sedation)",
        channel_count="1",
        file_formats=["MAT_or_CSV"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["awake_rest", "propofol_sedation", "EDA_conductance"],
        overlap_or_dedup_notes="Note eda-rest-sedation (323.4 KB) is derived pulse-amplitude version of these exact 11+11 subjects — do NOT double-count! Requires Credentialed + CITI + DUA (/files/ HEAD 403).",
        verification_status="primary_page_verified",
        evidence_excerpt="'11 healthy volunteer subjects... awake and at rest... one hour at 256 Hz... 11 (different)... propofol sedation... ~3 hours at 500 Hz'; PhysioNet Credentialed Health Data License 1.5.0 + CITI.",
    ))

    R.append(_rec(
        dataset_id="physionet_ecg_spider_clip",
        name="ECG, Skin Conductance (EDA) and Respiration in Spider-Fearful Exposure",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/ecg-spider-clip/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/sq6q-zg04",
        primary_modality="RESP_EDA_Other",
        modalities_present=["EDA", "RESP", "ECG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Raw BITalino simultaneous ECG, skin conductance, and respiration at 100 Hz (note page warns irregular timestamps in txt!).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=57,
        n_recordings=None,
        total_hours_declared=33.25,
        duration_basis="estimated_57_subj_x_35min_approx",
        storage_gb_declared=1.1,
        sampling_rate_hz="100",
        channel_count="3",
        file_formats=["TXT"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["spider_phobia_exposure", "HRV_biofeedback", "fear_stress"],
        overlap_or_dedup_notes="Cross-ref ecg-scout (co-records ECG). Note timestamps quality caveat declared directly on PhysioNet page.",
        verification_status="primary_page_verified",
        evidence_excerpt="'raw data... ECG, skin conductance and respiration... BITalino... 100 Hz... records from 57 subjects (although 80 participated)... approx 35 minutes long'; Total uncompressed size: 1.1 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_e2tpehg_db",
        name="E2TPEHG DB: Enhanced Term-Preterm Electrohysterogram (Uterine EMG)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/e2tpehg-db/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/f99d-ej15",
        primary_modality="RESP_EDA_Other",
        modalities_present=["EHG_uterine_EMG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="3 bipolar surface uterine EHG channels at 20 Hz (30-min records).",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=400,
        n_recordings=537,
        total_hours_declared=268.5,
        duration_basis="computed_537_x_30min",
        storage_gb_declared=None,
        sampling_rate_hz="20",
        channel_count="3 bipolar EHG",
        file_formats=["WFDB"],
        access_tier="open_registration",
        license="PhysioNet Restricted Health Data License 1.5.0",
        clinical_or_task_labels=["preterm_vs_term_delivery", "longitudinal_pregnancy", "EHG"],
        overlap_or_dedup_notes="Uterine smooth-muscle EHG — keep strictly separate from skeletal sEMG (emg-scout). Check overlap with legacy tpehgdb (300 women, 245.4 MB, same Ljubljana center). Registered user + online DUA -> open_registration (/files/ HEAD 403).",
        verification_status="primary_page_verified",
        evidence_excerpt="'537 30-minute EHG records from 400 pregnancies... University Medical Centre Ljubljana... three bipolar EHG signals... Fs=20 Hz'; PhysioNet Restricted Health Data License 1.5.0.",
    ))

    return R


def validate_records(records: list[dict[str, Any]]) -> list[str]:
    errs: list[str] = []
    seen: set[str] = set()
    for i, r in enumerate(records):
        keys = list(r.keys())
        if keys != SCHEMA_FIELDS:
            errs.append(f"Row {i} ({r.get('dataset_id')}): schema mismatch")
        did = r.get("dataset_id")
        if not isinstance(did, str) or not did:
            errs.append(f"Row {i}: bad dataset_id")
        elif did in seen:
            errs.append(f"Row {i}: duplicate dataset_id={did}")
        seen.add(str(did))
        if r.get("primary_modality") not in VALID_PRIMARY_MOD:
            errs.append(f"{did}: invalid primary_modality={r.get('primary_modality')!r}")
        for bf in BOOL_FIELDS:
            if not isinstance(r.get(bf), bool):
                errs.append(f"{did}: {bf} must be bool")
        for lf in LIST_FIELDS:
            v = r.get(lf)
            if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
                errs.append(f"{did}: {lf} must be non-empty list[str]")
        for nf in NUM_FIELDS:
            v = r.get(nf)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                errs.append(f"{did}: {nf} must be non-negative num or null")
        if r.get("sync_evidence_level") not in VALID_SYNC:
            errs.append(f"{did}: invalid sync_evidence_level")
        if r.get("sync_evidence_level") == "L4_waveform_verified_sync":
            errs.append(f"{did}: L4_waveform_verified_sync forbidden without waveform inspection")
        # Strict bijection: is_multimodal <=> sync_evidence_level != L0_single_modality
        is_mm = r.get("is_multimodal")
        sync_l = r.get("sync_evidence_level")
        if is_mm is False and sync_l != "L0_single_modality":
            errs.append(f"{did}: is_multimodal=False requires L0_single_modality, got {sync_l}")
        if is_mm is True and sync_l == "L0_single_modality":
            errs.append(f"{did}: is_multimodal=True cannot use L0_single_modality")
        if r.get("recording_type") not in VALID_REC_TYPE:
            errs.append(f"{did}: invalid recording_type")
        if r.get("raw_or_processed") not in VALID_RAW_PROC:
            errs.append(f"{did}: invalid raw_or_processed")
        if r.get("access_tier") not in VALID_ACCESS:
            errs.append(f"{did}: invalid access_tier")
        lic = r.get("license")
        if not isinstance(lic, str) or not lic.strip():
            errs.append(f"{did}: license must be non-empty string (use 'not_reported')")
        if r.get("verification_status") not in VALID_VERIF:
            errs.append(f"{did}: invalid verification_status")
        pu = r.get("primary_url") or ""
        if not (pu.startswith("http://") or pu.startswith("https://")):
            errs.append(f"{did}: invalid primary_url")
        if len((r.get("evidence_excerpt") or "").strip()) < 20:
            errs.append(f"{did}: evidence_excerpt too short")
        if not (r.get("verified_utc") or "").startswith("2026-12-22"):
            errs.append(f"{did}: unexpected verified_utc")
    return errs


def compute_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    non_eeg_ov = [r for r in records if r["dataset_id"] not in CROSS_TRACK_OVERLAP_IDS]
    return {
        "total_rows": len(records),
        "by_primary_modality": dict(Counter(r["primary_modality"] for r in records)),
        "by_access_tier": dict(Counter(r["access_tier"] for r in records)),
        "by_raw_or_processed": dict(Counter(r["raw_or_processed"] for r in records)),
        "by_recording_type": dict(Counter(r["recording_type"] for r in records)),
        "by_sync_evidence_level": dict(Counter(r["sync_evidence_level"] for r in records)),
        "by_verification_status": dict(Counter(r["verification_status"] for r in records)),
        "multimodal_count": sum(1 for r in records if r["is_multimodal"]),
        "diagnostic_text_count": sum(1 for r in records if r["has_diagnostic_text"]),
        "openneuro_eeg_overlap_count": sum(1 for r in records if r["dataset_id"] in CROSS_TRACK_OVERLAP_IDS),
        "not_reported_license_count": sum(1 for r in records if r["license"] == "not_reported"),
        "sum_subjects_reported_all": sum(r["n_subjects"] for r in records if r["n_subjects"] is not None),
        "sum_hours_reported_all": round(sum(r["total_hours_declared"] for r in records if r["total_hours_declared"] is not None), 2),
        "sum_gb_reported_all": round(sum(r["storage_gb_declared"] for r in records if r["storage_gb_declared"] is not None), 2),
        "sum_gb_excl_openneuro_eeg_overlap": round(sum(r["storage_gb_declared"] for r in non_eeg_ov if r["storage_gb_declared"] is not None), 2),
        "open_direct_gb_reported": round(sum(r["storage_gb_declared"] for r in records if r["access_tier"] == "open_direct" and r["storage_gb_declared"] is not None), 2),
    }


def write_jsonl(records: list[dict[str, Any]], path: Path) -> None:
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8", newline="\n")


def write_tsv(records: list[dict[str, Any]], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(SCHEMA_FIELDS)
        for r in records:
            out = []
            for k in SCHEMA_FIELDS:
                v = r[k]
                if v is None:
                    out.append("")
                elif isinstance(v, list):
                    out.append(json.dumps(v, ensure_ascii=False))
                elif isinstance(v, bool):
                    out.append("true" if v else "false")
                else:
                    out.append(str(v))
            w.writerow(out)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"UTF-8 BOM detected in {path}")
    return [json.loads(ln) for ln in raw.decode("utf-8").splitlines() if ln.strip()]


def read_tsv(path: Path) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"UTF-8 BOM detected in {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        rd = csv.reader(f, delimiter="\t")
        hdr = next(rd)
        if hdr != SCHEMA_FIELDS:
            raise ValueError("TSV header mismatch")
        for cols in rd:
            rec: dict[str, Any] = {}
            for k, val in zip(SCHEMA_FIELDS, cols):
                if val == "":
                    rec[k] = None
                elif k in LIST_FIELDS:
                    rec[k] = json.loads(val)
                elif k in BOOL_FIELDS:
                    rec[k] = val == "true"
                elif k in NUM_FIELDS:
                    rec[k] = int(val) if val.isdigit() else float(val)
                else:
                    rec[k] = val
            rows.append(rec)
    return rows


def verify_consistency(jsonl_path: Path, tsv_path: Path, md_path: Path) -> list[str]:
    errs: list[str] = []
    try:
        jrows = read_jsonl(jsonl_path)
        trows = read_tsv(tsv_path)
    except Exception as exc:
        return [str(exc)]
    errs.extend(validate_records(jrows))
    if jrows != trows:
        errs.append("JSONL != TSV mismatch")
    mb = md_path.read_bytes()
    if mb.startswith(b"\xef\xbb\xbf"):
        errs.append("UTF-8 BOM in MD")
    mt = mb.decode("utf-8")
    ms, me = "<!-- SUMMARY_STATS_JSON_BEGIN -->", "<!-- SUMMARY_STATS_JSON_END -->"
    if ms not in mt or me not in mt:
        errs.append("MD missing SUMMARY_STATS_JSON")
    else:
        blk = mt.split(ms, 1)[1].split(me, 1)[0].strip().removeprefix("```json").removesuffix("```").strip()
        if json.loads(blk) != compute_stats(jrows):
            errs.append("MD SUMMARY_STATS_JSON != computed JSONL stats")
    for r in jrows:
        if f"`{r['dataset_id']}`" not in mt:
            errs.append(f"MD missing dataset_id `{r['dataset_id']}`")
    return errs


def render_md(records: list[dict[str, Any]], stats: dict[str, Any], on_totals: dict[str, Any]) -> str:
    def fmt(v: Any) -> str:
        if v is None:
            return "未报"
        if isinstance(v, list):
            return ", ".join(v)
        if isinstance(v, bool):
            return "是" if v else "否"
        if isinstance(v, float):
            return f"{v:,.2f}".rstrip("0").rstrip(".")
        if isinstance(v, int):
            return f"{v:,}"
        return str(v).replace("|", "\\|").replace("\n", " ")

    L: list[str] = []
    L.append("# 其他关键生理信号模态公开数据集调研（iEEG / fNIRS / MEG / PCG / RESP·EDA·ABP·SCG·EHG）")
    L.append("")
    L.append("> **审计说明**：本报告于 `2026-12-22` 通过 **OpenNeuro GraphQL（`ieeg`/`nirs`/`meg` 全量元数据分页，零波形下载）**、**PhysioNet 官方目录（478 库全扫描 + 相关页与 `/files/` HEAD 探测）**、**ETHZ SWEC-ETHZ**、**TU Berlin**、**McGill OMEGA**、**Radboud DataCite (MOUS)**、**Cambridge Cam-CAN**、**PASCAL 2011** 及 **PubMed** 实时核验。严格遵守零幻觉原则，未披露字段填 `null` / 「未报」，未披露许可写 `\"not_reported\"`，`L4_waveform_verified_sync=0`。")
    L.append("")
    L.append("## 一、OpenNeuro 全量延伸模态目录快照（实时 GraphQL）")
    L.append("")
    L.append("| OpenNeuro 模态 | 目录 ID 总数 | 可读快照数 | 异常/404 快照 | 可读受试者累加 | 可读容量 (GiB) | 可读文件数 | 许可构成 | 与 488 EEG 快照重叠 ID |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---|---|")
    for mod, lic_txt in [("ieeg", "CC0 56/56"), ("nirs", "CC0 32/32"), ("meg", "CC0 68 + PD 1")]:
        d = on_totals[mod]
        ov = ", ".join(f"`{x}`" for x in d["overlap_with_openneuro_488_eeg"]) or "无"
        L.append(
            f"| `{mod}` | {d['count_reported']} | {d['ok_snapshots']} | {len(d['broken_snapshots'])} | {d['total_subjects_sum']:,} | {d['total_gb_sum']:,.2f} | {d['total_files_sum']:,} | {lic_txt} | {ov} |"
        )
    L.append("")
    L.append("> **重要实测注记**：OpenNeuro `ieeg` 中有 **20 个** `latestSnapshot` 在 GraphQL 返回 404（含知名 HUP iEEG **`ds004100`**，未凭记忆编造其人数/容量），`nirs` 中有 **1 个**（`ds006528`）；`meg` **69/69 全部可读**，总容量达 **8.42 TiB（8,618.16 GiB）**。此外 UPenn RAM 系列多任务库（`ds004789/4809/5059/5411/5522/4865`）存在潜在跨任务患者重叠，不可简单相加作为去重患者数。")
    L.append("")
    L.append("## 二、精选 40 套权威代表库统计总览（机器可核验）")
    L.append("")
    L.append("<!-- SUMMARY_STATS_JSON_BEGIN -->")
    L.append("```json")
    L.append(json.dumps(stats, ensure_ascii=False, indent=2))
    L.append("```")
    L.append("<!-- SUMMARY_STATS_JSON_END -->")
    L.append("")
    L.append(f"- **精选入表总数**：**{stats['total_rows']} 套**（`iEEG={stats['by_primary_modality']['iEEG']}`, `PCG={stats['by_primary_modality']['PCG']}`, `fNIRS={stats['by_primary_modality']['fNIRS']}`, `MEG={stats['by_primary_modality']['MEG']}`, `RESP_EDA_Other={stats['by_primary_modality']['RESP_EDA_Other']}`）。")
    L.append(f"- **权限分层**（PhysioNet/BDSP `Restricted Access` 无 CITI 归 `open_registration`；`Contributor Review` 若实测 `/files/` 返回 HTTP 200 归 `open_direct` 并保留原许可名）：" + "；".join(f"`{k}`={v}" for k, v in sorted(stats["by_access_tier"].items())) + "。")
    L.append(f"- **信号状态 / 同步证据**：`multimodal={stats['multimodal_count']}`（`L3={stats['by_sync_evidence_level'].get('L3_shared_container_or_hardware_clock',0)}`, `L2={stats['by_sync_evidence_level'].get('L2_same_subject_or_session_name',0)}`, `L0={stats['by_sync_evidence_level'].get('L0_single_modality',0)}`, **`L4=0`**）；`has_diagnostic_text={stats['diagnostic_text_count']}`；`license=\"not_reported\"={stats['not_reported_license_count']}`。")
    L.append(f"- **已披露容量下界（混含十进制 GB 与二进制 GiB）**：全部 **{stats['sum_gb_reported_all']:,.2f} GiB/GB**；剔除与 `openneuro-eeg` 488 快照重叠的 2 套（`ds004752`, `ds004514`）后 **{stats['sum_gb_excl_openneuro_eeg_overlap']:,.2f} GiB/GB**；其中 `open_direct` 直下已报 **{stats['open_direct_gb_reported']:,.2f} GiB/GB**。")
    L.append("")
    L.append("## 三、跨轨去重与防双计边界（Phase 2 总表必读）")
    L.append("")
    L.append("1. **与 `openneuro-eeg` 488 快照重叠**：精选表内 **`openneuro_ds004752`**（iEEG+EEG）与 **`openneuro_ds004514`**（fNIRS+EEG）已在 `openneuro-eeg` 收录；OpenNeuro 全量扩展中另有 `nirs` 的 `ds004541/7554/8892` 与 `meg` 的 `ds003645/7353` 重叠。")
    L.append("2. **与 `ecg-scout` / `ppg-scout` 跨模态重叠**：`physionet_ephnogram`、`physionet_senssmarttech`、`physionet_respiratory_heartrate`、`physionet_scg_rhc`、`physionet_cebsdb`、`physionet_charisdb`、`physionet_target_map`、`physionet_ecg_spider_clip` 均同步采集 ECG（且 `senssmarttech`/`target_map` 含 PPG/SpO2）；Phase 2 总表务必按 `dataset_id`/PhysioNet slug 合并去重。")
    L.append("3. **与 `emg-scout` 边界**：`physionet_e2tpehg_db` 为子宫平滑肌 EHG（20 Hz），严禁混入骨骼肌 sEMG 计数；且与旧 `tpehgdb`（300 人）同属 Ljubljana 中心，合并前须核查孕产妇重叠。")
    L.append("4. **库内子集/同中心提示**：`swec_ethz_longterm` 与 `swec_ethz_shortterm` 同属 Bern SWEC；UPenn RAM 系列 6 套任务库潜在患者重叠；`physionet_electrodermal_activity` 为原始电导（其衍生脉冲幅值版 `eda-rest-sedation` 未重复入表）。")
    L.append("")
    L.append("## 四、各模态亮点与科学适配性")
    L.append("")
    L.append("- **iEEG / ECoG / SEEG**：**`swec_ethz_longterm`**（18 人 / **2,656 h** / 116 发作，公开直下）与 OpenNeuro **56 套可读 CC0 iEEG（2.79 TiB）** 构成最强颅内脑电开放池；注意区分侵入式 iEEG 与头皮 EEG，不可无标记混训。")
    L.append("- **PCG 心音（机械-电心脏同步）**：**`physionet_ephnogram`**（24 人 69 段 10.5 GB，8 kHz 同步 ECG+PCG 运动负荷）与 **`physionet_senssmarttech`**（32 人 338 段，同步 ECG+PCG+PPG+ACC！）是「电-机械-血流」多模态验证极佳小样本；**`physionet_circor_heart_sound`**（1,568 儿童 / 33.5 h / 4 kHz）为最大儿科心脏杂音库。")
    L.append("- **fNIRS 脑血氧**：**`openneuro_ds009191`**（480 人 / 248.75 GiB CC0）与 **TU Berlin 两套同步 EEG+fNIRS**（29 人 MI/MA + 26 人 n-back/DSR/WG）兼具大队列与脑电-血氧神经血管耦合价值。")
    L.append("- **MEG 脑磁图**：**`omega_meg`** v3.1.1（644 人 / >150 h / 含 161 PD）、**`mous_meg`**（204 人 / 1 TB）、**`camcan_meg_cc700`**（647 人，需导师提假说申请）及 OpenNeuro **69 套全可读 CC0/PD MEG（8.42 TiB）** 构成全球开放脑磁主体。")
    L.append("- **RESP / SCG / ABP·ICP / EDA / EHG**：**`physionet_respiratory_dataset`**（80 人 18.3 GB CPAP+EIT）、**`physionet_scg_rhc`**（73 人 11.6 GB，有创右心导管金标准 PAP/PCWP！）、**`physionet_charisdb`** 与 **`neurocritical_pediatric`**（ABP+ICP）、**`physionet_propofol_autonomic`**（6.6 GB 麻醉自主神经，注意为衍生点过程）及 **`physionet_e2tpehg_db`**（400 例妊娠 268.5 h 子宫 EHG）。")
    L.append("")
    L.append("## 五、完整精选数据集清单（40 条，全部带一手官方链接）")
    L.append("")
    L.append("| # | `dataset_id` | 模态 | 名称 | 仓库 | 权限 | 状态 | 人数 | 记录数 | 小时 | GB | 采样率 (Hz) | 同步级别 | 许可 | 核验 |")
    L.append("|---:|---|---|---|---|---|---|---:|---:|---:|---:|---|---|---|---|")
    for idx, r in enumerate(records, 1):
        nm_lk = f"[{fmt(r['name'])}]({r['primary_url']})"
        tag = " [EEG重叠]" if r["dataset_id"] in CROSS_TRACK_OVERLAP_IDS else ""
        L.append(
            f"| {idx} | `{r['dataset_id']}` | `{r['primary_modality']}` | {nm_lk}{tag} | {fmt(r['repository'])} | `{r['access_tier']}` | `{r['raw_or_processed']}` | {fmt(r['n_subjects'])} | {fmt(r['n_recordings'])} | {fmt(r['total_hours_declared'])} | {fmt(r['storage_gb_declared'])} | {fmt(r['sampling_rate_hz'])} | `{r['sync_evidence_level']}` | {fmt(r['license'])} | `{r['verification_status']}` |"
        )
    L.append("")
    L.append("## 六、补充目录与失效/未入主表说明")
    L.append("- **PhysioNet 同域小/旧/衍生库（未占精选 40 席）**：`fpcgdb` (19.9 MB), `sleep-dep-hemo-cog` (10 人, 154.6 MB, 48-ch fNIRS), `multimodal-nback-music` (1.6 GB), `pressure-flow-circum-cpap` (30 人, 304.5 MB), `eda-rest-sedation` (323.4 KB, 衍生脉冲), `qol-stress` (66 人, 10.6 MB), `scientisst-move-biosignals` (446.9 MB), `wearable-exam-stress` (82.1 MB), `noneeg` (20 人, 3.7 MB), `ehgdb` (45 人, 3.7 GB), `tpehgdb` (300 人, 245.4 MB), `icehg-ds` (126 条, 115.6 MB), `ninfea` (2.0 GB), `nifecgdb` (1 人, 372.6 MB), `nifeadb` (26 条, 177.7 MB), `adfecgdb` (5 人, 14.6 MB), `tremordb` (3.5 MB)。")
    L.append("- **外部失效/异常探测记录**：`http://memory.psych.upenn.edu/RAM` 超时（但 UPenn RAM 核心任务库已直收 OpenNeuro）；OpenNeuro `ds004100`（HUP iEEG）等 20 个 `ieeg` ID 在 GraphQL `latestSnapshot` 返回 404，已据实留空未编数。")
    L.append("- **一手证据缓存**：`data-inventory/other-biosignals/_cache/`（含 `openneuro_catalog_totals.json`, `openneuro_ieeg_fixed.json`, `openneuro_nirs_fixed.json`, `openneuro_meg.json`, `physionet_pages/`, `external_pages/`, `pubmed_other.json`）。")
    L.append("")
    return "\n".join(L)


def run_self_test() -> int:
    print("=== Running audit_other_biosignals.py --self-test ===")
    records = build_records()
    errs = validate_records(records)
    if errs:
        print("FAIL:", errs)
        return 1
    assert len(records) == 40
    cons = verify_consistency(JSONL_PATH, TSV_PATH, MD_PATH)
    if cons:
        print("FAIL consistency:", cons)
        return 1
    st = compute_stats(records)
    assert st["by_sync_evidence_level"].get("L4_waveform_verified_sync", 0) == 0
    on_tot = json.loads((CACHE_DIR / "openneuro_catalog_totals.json").read_text(encoding="utf-8"))
    assert on_tot["ieeg"]["ok_snapshots"] == 56
    assert on_tot["nirs"]["ok_snapshots"] == 32
    assert on_tot["meg"]["ok_snapshots"] == 69
    print(f"[PASS] 40 records, JSONL==TSV==MD exact match, zero BOM, OpenNeuro totals verified (iEEG 56, NIRS 32, MEG 69).")

    # 11 negative controls
    negs = [
        ("missing_field", lambda: bool(validate_records([{k: v for k, v in records[0].items() if k != "evidence_excerpt"}]))),
        ("bad_primary_modality", lambda: bool(validate_records([dict(records[0], primary_modality="XYZ")]))),
        ("fake_L4_sync", lambda: bool(validate_records([dict(records[0], is_multimodal=True, sync_evidence_level="L4_waveform_verified_sync")]))),
        ("single_modal_L2", lambda: bool(validate_records([dict(records[0], is_multimodal=False, sync_evidence_level="L2_same_subject_or_session_name")]))),
        ("multimodal_L0", lambda: bool(validate_records([dict(records[0], is_multimodal=True, sync_evidence_level="L0_single_modality")]))),
        ("bad_access_tier", lambda: bool(validate_records([dict(records[0], access_tier="magic")]))),
        ("null_license", lambda: bool(validate_records([dict(records[0], license=None)]))),
        ("duplicate_id", lambda: bool(validate_records([dict(records[0]), dict(records[0])]))),
    ]
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        jl, ts, md = tp / "a.jsonl", tp / "a.tsv", tp / "a.md"
        write_jsonl(records, jl)
        write_tsv(records, ts)
        md.write_text(render_md(records, st, on_tot), encoding="utf-8", newline="\n")
        ts_bad = tp / "bad.tsv"
        ts_bad.write_text(ts.read_text(encoding="utf-8").replace("2656", "9999", 1), encoding="utf-8", newline="\n")
        md_bad = tp / "bad.md"
        md_bad.write_text(md.read_text(encoding="utf-8").replace('"total_rows": 40', '"total_rows": 99', 1), encoding="utf-8", newline="\n")
        jl_bom = tp / "bom.jsonl"
        jl_bom.write_bytes(b"\xef\xbb\xbf" + jl.read_bytes())
        negs.extend([
            ("jsonl_tsv_mismatch", lambda: bool(verify_consistency(jl, ts_bad, md))),
            ("md_stats_tampered", lambda: bool(verify_consistency(jl, ts, md_bad))),
            ("utf8_bom_rejected", lambda: bool(verify_consistency(jl_bom, ts, md))),
        ])
        for nm, fn in negs:
            if not fn():
                print(f"FAIL neg control: {nm}")
                return 1
            print(f"[PASS-NEG] Caught: {nm}")
    print(f"ALL SELF-TESTS PASSED ({len(negs)} negative controls caught, exit 0).")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return run_self_test()
    records = build_records()
    errs = validate_records(records)
    if errs:
        print("VALIDATION ERRORS:", errs, file=sys.stderr)
        return 1
    on_tot = json.loads((CACHE_DIR / "openneuro_catalog_totals.json").read_text(encoding="utf-8"))
    st = compute_stats(records)
    write_jsonl(records, JSONL_PATH)
    write_tsv(records, TSV_PATH)
    MD_PATH.write_text(render_md(records, st, on_tot), encoding="utf-8", newline="\n")
    cons = verify_consistency(JSONL_PATH, TSV_PATH, MD_PATH)
    if cons:
        print("CONSISTENCY ERRORS:", cons, file=sys.stderr)
        return 1
    print(f"Exported {len(records)} datasets ->")
    print(f"  JSONL: {JSONL_PATH} ({JSONL_PATH.stat().st_size} bytes)")
    print(f"  TSV:   {TSV_PATH} ({TSV_PATH.stat().st_size} bytes)")
    print(f"  MD:    {MD_PATH} ({MD_PATH.stat().st_size} bytes)")
    print("Stats:", json.dumps(st, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
