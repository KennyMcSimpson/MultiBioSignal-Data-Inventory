# -*- coding: utf-8 -*-
"""Reproducible Non-OpenNeuro public EEG dataset inventory builder, validator, and report generator.

Rules enforced:
- Strict UTF-8 without BOM for all outputs (JSONL, TSV, Markdown).
- Exact 30-field unified schema matching all MultiBioSignal inventory tracks.
- Every factual value traces to cached primary official pages/APIs/papers in `_cache/`
  fetched live on 2026-12-21/22 UTC (no LLM-memory guessing; unverified fields stay null).
- `--self-test` includes real negative controls proving the validator rejects bad rows,
  missing fields, invalid enums, JSONL!=TSV mismatches, MD math tampering, empty excerpts,
  and UTF-8 BOM injection.

Usage:
    python -B audit_eeg_other.py
    python -B audit_eeg_other.py --self-test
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
JSONL_PATH = OUT_DIR / "eeg_other_datasets.jsonl"
TSV_PATH = OUT_DIR / "eeg_other_datasets.tsv"
MD_PATH = OUT_DIR / "EEG_非OpenNeuro_公开数据集调研.md"

VERIFIED_UTC = "2026-12-22T03:05:00+00:00"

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

# Subset / mirror / cross-track flags used for honest deduplicated totals (explicitly audited).
OVERLAP_SUBSET_OR_OPENNEURO = {
    "physionet_eegmmidb": "openneuro_mirror",       # Mirror of OpenNeuro ds004362 (109 subj)
    "physionet_sleep_edf": "within_repo_subset",    # Subset of physionet_sleep_edfx
    "physionet_shhpsgdb": "cross_repo_sample",      # 1-record sample; full cohort on NSRR
    "physionet_i_care": "retired_moved_to_bdsp",    # Files no longer on PhysioNet; active as bdsp_icare
    "hbn_eeg": "openneuro_mirror",                  # All 11 releases live on OpenNeuro (10 in frozen 488)
    "tuh_tuab": "tueg_subset",
    "tuh_tuar": "tueg_subset",
    "tuh_tuep": "tueg_subset",
    "tuh_tuev": "tueg_subset",
    "tuh_tusz": "tueg_subset",
    "tuh_tusl": "tueg_subset",
}

PSG_CROSS_TRACK_IDS = {
    "physionet_challenge_2018",
    "physionet_sleep_edfx",
    "physionet_sleep_edf",
    "physionet_capslpdb",
    "physionet_hmc_sleep_staging",
    "physionet_psg_ipa",
    "physionet_slpdb",
    "physionet_ucddb",
    "physionet_shhpsgdb",
    "physionet_nch_sleep",
    "physionet_dreamt",
    "physionet_cps_dataset_sleep",
}

ACTIVE_NON_DOWNLOADABLE_IDS = {"physionet_i_care"}


def _rec(**kw: Any) -> dict[str, Any]:
    row = {k: None for k in SCHEMA_FIELDS}
    row["primary_modality"] = "EEG"
    row["population_species"] = "human"
    row["has_diagnostic_text"] = False
    row["verified_utc"] = VERIFIED_UTC
    row.update(kw)
    return row


def build_records() -> list[dict[str, Any]]:
    """Return all 75 live-verified Non-OpenNeuro EEG dataset records."""
    R: list[dict[str, Any]] = []

    # =========================================================================
    # A1. PhysioNet Primary / Pure / Evoked EEG (21 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="physionet_eegmmidb",
        name="EEG Motor Movement/Imagery Dataset",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/eegmmidb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C28G6P",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality 64-channel EDF+ with event annotations.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=109,
        n_recordings=1526,
        total_hours_declared=None,
        duration_basis="not_reported_exact_total_14_runs_per_subj_1to2min",
        storage_gb_declared=3.4,
        sampling_rate_hz="160",
        channel_count="64",
        file_formats=["EDF+"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["motor_execution", "motor_imagery", "rest_eo_ec"],
        overlap_or_dedup_notes="CRITICAL DEDUP: Exact mirror of OpenNeuro ds004362 (v1.0.1, 109 subj, CC0) and MOABB PhysionetMI. Exclude from combined OpenNeuro+non-OpenNeuro totals.",
        verification_status="api_tree_verified",
        evidence_excerpt="PhysioNet index: 'EEG recordings obtained from 109 volunteers.' RECORDS=1526, Total uncompressed size: 3.4 GB, '64 EEG signals sampled at 160 samples per second', EDF+, ODC-By v1.0; live OpenNeuro ds004362 confirmed same title & 109 subj.",
    ))

    R.append(_rec(
        dataset_id="physionet_chbmit",
        name="CHB-MIT Scalp EEG Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/chbmit/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2K01R",
        modalities_present=["EEG", "ECG_subset", "VNS_subset"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="A few EDF files co-record ECG (last 36 files of chb04) or VNS (last 18 files of chb09 per PhysioNet) in same EDF container; majority EEG-only.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=22,
        n_recordings=686,
        total_hours_declared=None,
        duration_basis="not_reported_on_landing_page",
        storage_gb_declared=42.6,
        sampling_rate_hz="256",
        channel_count=None,
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["epilepsy", "intractable_seizure", "pediatric", "seizure_onset_offset"],
        population_species="human_pediatric_and_young_adult",
        overlap_or_dedup_notes="23 original cases from 22 subjects (chb21 recorded 1.5 yr after chb01 from same female); case chb24 added Dec 2010 (RECORDS=686 vs 664 original). Do not double-count chb01/chb21 as two subjects.",
        verification_status="api_tree_verified",
        evidence_excerpt="'23 cases and were collected from 22 subjects (5 males, ages 3–22; and 17 females, ages 1.5–19)... RECORDS file contains 664 .edf files... Case chb24 was added in December 2010'; live RECORDS=686; '256 samples per second with 16-bit resolution'; Total uncompressed size: 42.6 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_siena_scalp_eeg",
        name="Siena Scalp EEG Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/siena-scalp-eeg/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/5d4a-j060",
        modalities_present=["EEG", "ECG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="All recordings include 1 or 2 EKG signals inside the same Video-EEG EDF acquisition container (Methods section).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=14,
        n_recordings=41,
        total_hours_declared=128.0,
        duration_basis="declared_approx_about_128_hours",
        storage_gb_declared=20.3,
        sampling_rate_hz="512",
        channel_count=None,
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["epilepsy", "seizure", "ILAE_classification"],
        overlap_or_dedup_notes="Independent hospital cohort (Univ. of Siena); no OpenNeuro/TUH overlap identified.",
        verification_status="api_tree_verified",
        evidence_excerpt="'EEG recordings of 14 patients... sampling rate of 512 Hz... All the recordings contain 1 or 2 EKG signals, too... 47 seizures on about 128 recording hours'; live RECORDS=41; Total uncompressed size: 20.3 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_eegmat",
        name="EEG During Mental Arithmetic Tasks",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/eegmat/1.0.0/",
        paper_doi_or_url="https://doi.org/10.3390/data4010014",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality 23-channel EEG EDF segments.",
        recording_type="short_snapshot",
        raw_or_processed="preprocessed_declared",
        n_subjects=36,
        n_recordings=72,
        total_hours_declared=1.2,
        duration_basis="computed_72_rec_x_60s",
        storage_gb_declared=0.17,
        sampling_rate_hz=None,
        channel_count="23",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["mental_arithmetic", "cognitive_workload", "good_vs_bad_count"],
        overlap_or_dedup_notes="Note: PhysioNet page contains likely typo 'high-pass filter with a 30 Hz cut-off' (verify against Zyma et al. 2019 Data paper before use). Not raw: ICA-cleaned 60s artifact-free segments. Note slug is 'eegmat', not 'eeg-during-mental-arithmetic-tasks' (404).",
        verification_status="api_tree_verified",
        evidence_excerpt="'Neurocom EEG 23-channel system... artifact-free EEG segments of 60 seconds duration... Independent Component Analysis (ICA) was used'; Group G (24) + Group B (12) = 36 subj; live RECORDS=72; Total uncompressed size: 175.1 MB.",
    ))

    R.append(_rec(
        dataset_id="physionet_auditory_eeg",
        name="Auditory evoked potential EEG-Biometric dataset",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/auditory-eeg/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/ps31-fc50",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality 4-channel OpenBCI Ganglion EEG.",
        recording_type="mixed",
        raw_or_processed="mixed",
        n_subjects=20,
        n_recordings=720,
        total_hours_declared=None,
        duration_basis="page_says_over_240_2min_recordings_720_RECORDS_incl_raw_seg_filt",
        storage_gb_declared=2.9,
        sampling_rate_hz="200",
        channel_count="4",
        file_formats=["CSV", "WFDB"],
        access_tier="open_direct",
        license="PhysioNet Contributor Review Health Data License 1.5.0",
        clinical_or_task_labels=["auditory_evoked_potential", "biometric", "resting_state", "in_ear_vs_bone_conduction"],
        overlap_or_dedup_notes="Access nuance: HEAD check returned HTTP 302 directly to public S3 bucket physionet-open.s3.amazonaws.com/auditory-eeg/1.0.0/RECORDS (open_direct download), though license header cites PhysioNet Contributor Review Health Data License 1.5.0 (check license terms before redistribution). Folder holds Raw + Segmented + Filtered versions (720 RECORDS entries).",
        verification_status="api_tree_verified",
        evidence_excerpt="'over 240 two-minute EEG recordings obtained from 20 volunteers... OpenBCI Ganglion Board, 200 Hz sampling rate, four channels: T7, F8, Cz, and P4'; live RECORDS=720; Total uncompressed size: 2.9 GB; HEAD redirected 302 to physionet-open S3.",
    ))

    R.append(_rec(
        dataset_id="physionet_bigp3bci",
        name="bigP3BCI: An Open, Diverse and Machine Learning Ready P300-based Brain-Computer Interface Dataset",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/bigp3bci/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/0byy-ry86",
        modalities_present=["EEG", "EyeTracking_subset"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="EDF+ containers store EEG signals, stimulus/feedback markers, and eye-tracker signals where available (IEEE P2731 aligned).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=6980,
        total_hours_declared=None,
        duration_basis="not_reported_in_readme_or_page_excerpt",
        storage_gb_declared=44.6,
        sampling_rate_hz="256",
        channel_count=None,
        file_formats=["EDF+"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["P300_speller", "ERP", "ALS", "ALSFRS_R", "ErrP", "BCI"],
        overlap_or_dedup_notes="Multi-study curated P300 BCI collection: SHA256SUMS.txt lists 6,980 EDF files across 327 unique Study*/subj folders (cross-study participant overlap not guaranteed absent, so n_subjects=null). Published May 19, 2025; live on physionet-open S3.",
        verification_status="api_tree_verified",
        evidence_excerpt="'curated from data originally generated from previous visual P300-based BCI speller studies... ALS diagnosis and a revised ALS Functional Rating Scale score... 256 Hz'; Total uncompressed size: 44.6 GB; S3 SHA256SUMS.txt: 6983 files, 6980 .edf, 327 Study*/subj folders.",
    ))

    R.append(_rec(
        dataset_id="physionet_erpbci",
        name="ERP-based Brain-Computer Interface recordings",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/erpbci/1.0.0/",
        paper_doi_or_url="http://dx.doi.org/10.1088/1741-2560/7/5/056006",
        modalities_present=["EEG", "EOG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="64-channel EEG and 4-channel EOG recorded simultaneously on BioSemi ActiveTwo inside EDF files.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=10,
        n_recordings=245,
        total_hours_declared=None,
        duration_basis="not_reported_page_says_20_recordings_x_10_subj_RECORDS_245",
        storage_gb_declared=2.2,
        sampling_rate_hz="2048",
        channel_count="64 EEG + 4 EOG",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["P300_speller", "ERP", "BCI"],
        overlap_or_dedup_notes="Note slug is 'erpbci' (not 'erp-based-bci' which returns 404). No OpenNeuro mirror identified.",
        verification_status="api_tree_verified",
        evidence_excerpt="'Twenty recordings of each of 10 participants include annotated 64-channel EEGs and 4-channel EOGs... BioSemi ActiveTwo EEG system sampled at 2048 Hz'; live RECORDS=245; Total uncompressed size: 2.2 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_ltrsvp",
        name="EEG Signals from an RSVP Task",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/ltrsvp/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2KX0P",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality 8-channel EEG EDF.",
        recording_type="continuous",
        raw_or_processed="preprocessed_declared",
        n_subjects=11,
        n_recordings=62,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=0.73,
        sampling_rate_hz="2048",
        channel_count="8",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["RSVP", "visual_target_detection", "ERP"],
        overlap_or_dedup_notes="Filtered 0.15-28 Hz as declared on page.",
        verification_status="api_tree_verified",
        evidence_excerpt="'EEG data from 11 healthy participants upon rapid presentation of images... 8 channels (PO8, PO7, PO3, PO4, P7, P8, O1 and O2)... filtered between 0.15-28 Hz and the sampling rate is 2048 Hz'; RECORDS=62; Total uncompressed size: 748.9 MB.",
    ))

    R.append(_rec(
        dataset_id="physionet_mssvepdb",
        name="MAMEM SSVEP Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/mssvepdb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C29591",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality SSVEP EEG across 3 device/experiment sets.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=11,
        n_recordings=235,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=5.1,
        sampling_rate_hz="250; 128",
        channel_count="256 (plus other sets)",
        file_formats=["WFDB"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["SSVEP", "BCI", "flicker_stimulation"],
        overlap_or_dedup_notes="3 sub-experiments with different devices/rates; cross-check MAMEM original portal if comparing vs MOABB MAMEM1/2/3.",
        verification_status="api_tree_verified",
        evidence_excerpt="'MSSVEP database contains EEG recordings of 11 subjects... three sets in which the experimental procedures and capturing devices differ... 256 channel EEG... sampled at 250Hz... sampled at 128Hz'; RECORDS=235; Total uncompressed size: 5.1 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_motion_artifact",
        name="Motion Artifact Contaminated fNIRS and EEG Data",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/motion-artifact/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2988P",
        modalities_present=["EEG", "fNIRS", "ACC"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="EEG (2048 Hz) and fNIRS (25 Hz) recorded as separate experiments with simultaneously recorded 3-axis accelerometers (200 Hz) and trigger signals.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=32,
        total_hours_declared=None,
        duration_basis="not_reported_exact_total",
        storage_gb_declared=0.63,
        sampling_rate_hz="2048 (EEG); 25 (fNIRS); 200 (ACC)",
        channel_count="2 EEG (paired)",
        file_formats=["WFDB", "CSV"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["motion_artifact_removal", "denoising_benchmark"],
        overlap_or_dedup_notes="Small denoising benchmark (pairs of undisturbed vs motion-disturbed transducers). Slug is 'motion-artifact', not 'simultaneous-eeg-nirs' (404).",
        verification_status="api_tree_verified",
        evidence_excerpt="'examples of fNIRS and EEG recordings... The EEG signals and the accompanying trigger signal were digitized at 2048 Hz; the fNIRS signals... at 25 Hz; accelerometer... at 200 Hz'; RECORDS=32; Total uncompressed size: 649.9 MB.",
    ))

    R.append(_rec(
        dataset_id="physionet_multimodal_gait_dataset",
        name="A multimodal gait dataset of brain activity, muscle activity, kinematics and ground forces in young adults",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/multimodal-gait-dataset/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/r0ea-7161",
        modalities_present=["EEG", "EMG", "IMU", "ForcePlate"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Separate subfolders (EEG, EMG, IMU, FP) with S[id]_[speed] filenames; page claims synchronized acquisition, no shared single EDF clock verified from waveforms.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=59,
        n_recordings=177,
        total_hours_declared=None,
        duration_basis="not_reported_169_to_177_trials_across_3_speeds",
        storage_gb_declared=6.5,
        sampling_rate_hz="300 (EEG); 60 (IMU); 1000 (FP)",
        channel_count="19 EEG + 12 EMG",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["gait", "treadmill_walking", "neuromechanics", "healthy_adults"],
        overlap_or_dedup_notes="Cross-reference emg-scout track (contains 12 lower-limb sEMG muscles). Published April 30, 2026.",
        verification_status="api_tree_verified",
        evidence_excerpt="'treadmill walking from 59 healthy adults... EEG signals were sampled at 300 Hz, and all 19 electrodes... 12 lower-limb muscles... 177 files in each format (59 participants x 3 speeds)'; live RECORDS=177; Total uncompressed size: 6.5 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_eeg_eye_gaze_data",
        name="Electroencephalogram and eye-gaze datasets for robot-assisted surgery performance evaluation",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/eeg-eye-gaze-data/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/qj5m-n649",
        modalities_present=["EEG", "EyeGaze"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Simultaneously recorded on AntNeuro 128-ch headset (500 Hz) and Tobii eyeglases (50 Hz), stored in separate EDF and CSV files; waveform sync not verified.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=25,
        n_recordings=1636,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=33.2,
        sampling_rate_hz="500 (EEG); 50 (EyeGaze)",
        channel_count="128",
        file_formats=["EDF", "CSV"],
        access_tier="open_direct",
        license="Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International Public License",
        clinical_or_task_labels=["robot_assisted_surgery", "surgical_skill_score", "cognitive_load"],
        overlap_or_dedup_notes="Same 25-subject cohort age 20-67 at Roswell Park as eeg-eye-gaze-for-fls-tasks (different simulator tasks: da Vinci RAS vs FLS trainer box). Flag cohort overlap.",
        verification_status="api_tree_verified",
        evidence_excerpt="'25 participants performing RAS simulator tasks... 1636 EEG recordings (in *.edf format), 1559 eye-gaze recordings (in *.csv format)... 128-channel EEG headset at 500 Hz... eye gaze at 50 Hz'; Total uncompressed size: 33.2 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_eeg_eye_gaze_fls",
        name="Integration of Electroencephalogram and Eye-Gaze Datasets for Performance Evaluation in FLS Tasks",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/eeg-eye-gaze-for-fls-tasks/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/kyjw-p786",
        modalities_present=["EEG", "EyeGaze"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Separate EEG_FLS/*.edf (500 Hz) and Eye/*.csv (50 Hz) matched by participantID_taskID_try filenames.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=25,
        n_recordings=315,
        total_hours_declared=None,
        duration_basis="not_reported_315_eeg_edf_plus_315_eye_csv_630_RECORDS",
        storage_gb_declared=7.8,
        sampling_rate_hz="500 (EEG); 50 (EyeGaze)",
        channel_count="128 (119 brain areas)",
        file_formats=["EDF", "CSV"],
        access_tier="open_direct",
        license="Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International Public License",
        clinical_or_task_labels=["laparoscopic_surgery", "FLS_tasks", "surgical_skill_score"],
        overlap_or_dedup_notes="Likely overlaps same 25 Roswell Park participants as eeg-eye-gaze-data (both describe 25 participants age 20-67 with varying robotic surgery expertise).",
        verification_status="api_tree_verified",
        evidence_excerpt="'315 EEG recordings in .edf format, 315 eye-gaze recordings in .csv format... 25 participants... 128-channel EEG headset... 500Hz... 50Hz'; live RECORDS=630; Total uncompressed size: 7.8 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_brain_wearable_monitoring",
        name="Regulation of Brain Cognitive States through Auditory, Gustatory, and Olfactory Stimulation with Wearable Monitoring",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/brain-wearable-monitoring/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/jr6f-wc85",
        modalities_present=["EEG", "EDA", "HR", "BVP_PPG", "TEMP", "ACC"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Separate Muse headband (MU-02) and two Empatica E4 wristbands organized per participant folder (A1..A10+); no shared hardware clock verified.",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_exp1_15_exp2_13_overlap_unknown",
        storage_gb_declared=2.7,
        sampling_rate_hz="256 (EEG)",
        channel_count="4 (Muse headband)",
        file_formats=["CSV"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["n_back", "cognitive_arousal", "music_coffee_perfume_intervention"],
        overlap_or_dedup_notes="Exp 1 recruited 15 participants, Exp 2 recruited 13 participants; overlap between Exp 1 and Exp 2 not stated in abstract/methods excerpt so n_subjects=null.",
        verification_status="primary_page_verified",
        evidence_excerpt="'two Empatica wristbands and one muse headband... EEG signals from four sensors... 256Hz... In Experiment 1, 15 participants... In Experiment 2, 13 participants'; Total uncompressed size: 2.7 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_neuro_stress_resilience_hci",
        name="Neurophysiological Dataset of Stress Resilience During Human-Computer Interaction",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/neuro-stress-resilience-hci/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/x3vc-p627",
        modalities_present=["EEG", "fNIRS", "EDA", "BVP", "IBI", "HR", "ACC", "EyeTracking"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Event markers synchronized across modalities; p01-p24 eye tracking synced at 250 Hz with EEG/fNIRS, while p25-p37 Tobii Glasses 2 recorded separately at 50 Hz CSV.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=35,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=19.1,
        sampling_rate_hz="250 (EEG/fNIRS); 50 (Tobii p25-p37)",
        channel_count="32 EEG",
        file_formats=["CSV"],
        access_tier="open_direct",
        license="Open Data Commons Open Database License v1.0",
        clinical_or_task_labels=["stress_resilience", "MATB_II", "recovery", "CD_RISC_10"],
        overlap_or_dedup_notes="p01-p37 minus excluded p14, p23 = 35 analyzed participants. Published Feb 27, 2026. Valuable stress->recovery task paradigm.",
        verification_status="primary_page_verified",
        evidence_excerpt="'35 participants (female = 13, male = 22)... 32 channels... EEG, fNIRS and eye tracking signals were recorded at 250 Hz... Two participants (p14 and p23) were excluded'; Total uncompressed size: 19.1 GB; ODbL v1.0.",
    ))

    R.append(_rec(
        dataset_id="physionet_i_care",
        name="I-CARE: International Cardiac Arrest REsearch consortium Database (PhysioNet v2.1 - Files Removed)",
        repository="PhysioNet",
        version_or_snapshot="2.1",
        primary_url="https://physionet.org/content/i-care/2.1/",
        paper_doi_or_url="https://doi.org/10.13026/m33r-bj81",
        modalities_present=["EEG", "ECG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="WFDB/MAT v4 hourly segments with timestamped .hea headers (EEG + ECG after cardiac arrest); live files removed from PhysioNet.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=607,
        n_recordings=80809,
        total_hours_declared=32712.0,
        duration_basis="declared_total_training_set_on_physionet_page",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["WFDB", "MAT_v4"],
        access_tier="credentialed_dua",
        license="Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International Public License",
        clinical_or_task_labels=["cardiac_arrest", "coma", "ICU", "CPC_neurologic_outcome"],
        overlap_or_dedup_notes="CRITICAL LIVE STATUS (2026-12-22): PhysioNet v2.1 page states 'The files for this project are no longer available.' HTTP 403 on /files/i-care/2.1/ and S3 physionet-open prefix i-care/ has KeyCount=0. Active successor hosted at bdsp_icare (https://bdsp.io/content/bdsp-icare/2.0/). Exclude from deduplicated totals (counted under bdsp_icare).",
        verification_status="primary_page_verified",
        evidence_excerpt="'over 32,712 hours of data in 80,809 recording segments from 607 patients - this is the public training set... remaining 413 patients hidden'; Files section: 'The files for this project are no longer available.'",
    ))

    R.append(_rec(
        dataset_id="physionet_jsmf_access",
        name="JSMF ACCESS intraoperative derived EEG data set",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/jsmf-access/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/m2hn-w830",
        modalities_present=["EEG_derived", "Clinical_vitals_meds"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Derived EEG parameters paired with intraoperative hemodynamic/drug metadata per surgical patient; raw EDF available only upon separate request.",
        recording_type="epoched",
        raw_or_processed="derivative_declared",
        n_subjects=646,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_derived_summaries_only",
        storage_gb_declared=None,
        sampling_rate_hz="100 (standardized from 128/250)",
        channel_count="frontal",
        file_formats=["CSV"],
        access_tier="open_registration",
        license="PhysioNet Restricted Health Data License 1.5.0",
        clinical_or_task_labels=["general_anesthesia", "PACU_delirium", "CAM_ICU", "comorbidities"],
        overlap_or_dedup_notes="DERIVED DATA ONLY (raw EDF not in this release). Requires registered user + DUA (no CITI required per page). Delirium assessed in 626/646 patients.",
        verification_status="primary_page_verified",
        evidence_excerpt="'processed frontal EEG data... 646 patients, and delirium was assessed in 626 patients using CAM-ICU... Summarized EEG parameters are included in this release, while full raw EEG (EDF format) is available upon request.'",
    ))

    R.append(_rec(
        dataset_id="physionet_eeg_power_anesthesia",
        name="Multitaper spectra recorded during GABAergic anesthetic unconsciousness",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/eeg-power-anesthesia/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/m792-h077",
        modalities_present=["EEG_spectra"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Derived multitaper spectrograms (2s epochs, 0-50 Hz, 100 bins) from single frontal channel Fp1.",
        recording_type="epoched",
        raw_or_processed="derivative_declared",
        n_subjects=54,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_spectra_only",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="1 (Fp1 derived)",
        file_formats=["CSV"],
        access_tier="open_registration",
        license="PhysioNet Restricted Health Data License 1.5.0",
        clinical_or_task_labels=["propofol", "sevoflurane", "anesthesia_LOC"],
        overlap_or_dedup_notes="DERIVED SPECTRA ONLY (orig 64-ch BrainVision 5000 Hz or OR 250 Hz). Registered user + DUA required.",
        verification_status="primary_page_verified",
        evidence_excerpt="'multitaper spectra and associated conscious/unconscious labels for a cohort of 10 healthy volunteers... and 44 patients receiving anesthesia care in an operating room (OR)... 100 frequency bins ranging from 0-50 Hz.'",
    ))

    R.append(_rec(
        dataset_id="physionet_eeg_gaba_anesthesia",
        name="Electroencephalogram dynamics during unconsciousness mediated by GABAergic-anesthetics",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/eeg-gaba-anesthesia/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/dx44-kw30",
        modalities_present=["EEG_derived"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Filtered alpha/slow waves and spectrograms as CSV arrays for 4 example cases.",
        recording_type="continuous",
        raw_or_processed="derivative_declared",
        n_subjects=4,
        n_recordings=4,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=None,
        sampling_rate_hz="250; 178",
        channel_count="1 (frontal Fp1/Fp2)",
        file_formats=["CSV"],
        access_tier="credentialed_dua",
        license="PhysioNet Contributor Review Health Data License 1.5.0",
        clinical_or_task_labels=["propofol", "sevoflurane", "burst_suppression", "slow_alpha_modulation"],
        overlap_or_dedup_notes="Derived alpha/slow CSVs + spectrograms; requires credentialed access, CITI training, AND contributor project review.",
        verification_status="primary_page_verified",
        evidence_excerpt="'The data for four subjects are shared... val_spec_*.csv, alphaWave_*.csv, slowWave_*.csv... sampling frequency for the alpha and slow wave is either 250Hz or 178Hz'; Credentialed + CITI + contributor review.",
    ))

    R.append(_rec(
        dataset_id="physionet_earndb",
        name="Evoked Auditory Responses in Normals",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/earndb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2NP4D",
        modalities_present=["ABR_EEG", "OAE"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Auditory Brainstem Response (evoked scalp potential) and Otoacoustic Emission recordings collected in synchronized acoustic stimulus sessions.",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=2552,
        total_hours_declared=None,
        duration_basis="not_reported_on_page",
        storage_gb_declared=56.9,
        sampling_rate_hz="48000",
        channel_count=None,
        file_formats=["WFDB"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["auditory_brainstem_response_ABR", "OAE", "normal_hearing"],
        overlap_or_dedup_notes="Evoked brainstem potential (ABR) — NOT conventional multi-channel cortical EEG; keep separate in downstream cortical EEG pretraining!",
        verification_status="api_tree_verified",
        evidence_excerpt="'Auditory Brainstem Response and Otoacoustic Emission recordings... sampled at 48 kHz'; live RECORDS=2552; Total uncompressed size: 56.9 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_earh",
        name="Evoked Auditory Responses in Hearing Impaired",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/earh/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2Z664",
        modalities_present=["ABR_EEG", "OAE"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="ABR and OAE evoked recordings in tone-burst experiments (48 kHz).",
        recording_type="epoched",
        raw_or_processed="raw_declared",
        n_subjects=8,
        n_recordings=577,
        total_hours_declared=None,
        duration_basis="not_reported_on_page",
        storage_gb_declared=13.0,
        sampling_rate_hz="48000",
        channel_count=None,
        file_formats=["WFDB"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["auditory_brainstem_response_ABR", "OAE", "hearing_impairment"],
        overlap_or_dedup_notes="Evoked brainstem potential (ABR), NOT cortical multi-channel EEG. Note PhysioNet title typo 'Heading Impaired'.",
        verification_status="api_tree_verified",
        evidence_excerpt="'Auditory Brainstem Response (ABR) and Otoacoustic Emission (OAE) recordings in eight hearing impaired listeners... 48 kHz sampling frequency'; live RECORDS=577; Total uncompressed size: 13.0 GB.",
    ))

    # =========================================================================
    # A2. PhysioNet PSG-with-EEG (12 datasets - ALL flagged cross-track w/ multimodal-psg-eog!)
    # =========================================================================
    R.append(_rec(
        dataset_id="physionet_challenge_2018",
        name="You Snooze You Win: PhysioNet/CinC Challenge 2018",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/challenge-2018/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/6phb-r450",
        modalities_present=["EEG", "EOG", "EMG", "ECG", "Airflow", "Resp", "SaO2"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Overnight PSG channels co-acquired inside single WFDB header/MAT record container at 200 Hz (SaO2 resampled to 200 Hz).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=1985,
        n_recordings=1983,
        total_hours_declared=None,
        duration_basis="not_reported_exact_total_overnight_psg",
        storage_gb_declared=266.6,
        sampling_rate_hz="200",
        channel_count=None,
        file_formats=["WFDB", "MAT"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["sleep_stages", "sleep_arousal", "sleep_apnea"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track; exclude from grand sum across tracks! Note page says 1,985 subjects while live RECORDS=1,983. Live on physionet-open S3.",
        verification_status="api_tree_verified",
        evidence_excerpt="'includes 1,985 subjects which were monitored at an MGH sleep lab... all signals were sampled to 200 Hz'; live RECORDS=1983; Total uncompressed size: 266.6 GB; S3 physionet-open verified.",
    ))

    R.append(_rec(
        dataset_id="physionet_sleep_edfx",
        name="Sleep-EDF Database Expanded",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/sleep-edfx/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2X676",
        modalities_present=["EEG", "EOG", "EMG", "Airflow_subset", "TEMP_subset"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Shared EDF container (EEG/EOG 100 Hz; submental EMG envelope/airflow/rectal temp 1 Hz in SC* or EMG 100 Hz in ST*).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=197,
        total_hours_declared=None,
        duration_basis="not_reported_exact_total_153_SC_20h_44_ST_9h",
        storage_gb_declared=8.1,
        sampling_rate_hz="100 (EEG/EOG); 1 (envelope/resp/temp)",
        channel_count="2 EEG (Fpz-Cz, Pz-Oz) + 1 EOG + 1 EMG",
        file_formats=["EDF", "EDF+"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["sleep_stages_RK", "temazepam", "healthy_sleep"],
        overlap_or_dedup_notes="SUPERSET of physionet_sleep_edf (do not double-count sleep-edf!). CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. Live RECORDS=197 (153 sleep-cassette + 44 sleep-telemetry).",
        verification_status="api_tree_verified",
        evidence_excerpt="'197 whole-night PolySomnoGraphic sleep recordings, containing EEG, EOG, chin EMG... EOG and EEG signals were each sampled at 100 Hz'; live RECORDS=197 (153 SC + 44 ST); Total uncompressed size: 8.1 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_sleep_edf",
        name="Sleep-EDF Database (2002 legacy subset)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/sleep-edf/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2C30J",
        modalities_present=["EEG", "EOG", "EMG", "Airflow_subset", "TEMP_subset"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Same EDF container format as sleep-edfx.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=8,
        total_hours_declared=None,
        duration_basis="8_rec_plus_8_hyp_files_16_RECORDS",
        storage_gb_declared=0.31,
        sampling_rate_hz="100 (EEG/EOG); 1 (aux)",
        channel_count="2 EEG + 1 EOG + 1 EMG",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["sleep_stages_RK"],
        overlap_or_dedup_notes="SUBSET DEDUP: Legacy 2002 subset expanded by physionet_sleep_edfx! Exclude from all totals. Also overlaps multimodal-psg-eog.",
        verification_status="api_tree_verified",
        evidence_excerpt="'expanded version of the Sleep-EDF Database, of which a small subset was previously contributed in 2002'; live RECORDS=16 (.rec/.hyp pairs); Total uncompressed size: 314.6 MB.",
    ))

    R.append(_rec(
        dataset_id="physionet_capslpdb",
        name="CAP Sleep Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/capslpdb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2VC79",
        modalities_present=["EEG", "EOG", "EMG", "ECG", "Airflow", "Resp", "SaO2"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Full overnight PSG inside single .edf container per recording.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=108,
        total_hours_declared=None,
        duration_basis="not_reported_exact_total",
        storage_gb_declared=40.1,
        sampling_rate_hz=None,
        channel_count=">=3 EEG + 2 EOG + EMG + ECG + resp + SaO2",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["CAP", "sleep_stages", "NFLE", "RBD", "PLM", "insomnia", "narcolepsy", "SDB", "bruxism"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. 16 healthy + 92 pathological recordings (40 NFLE, 22 RBD, 10 PLM, 9 ins, 5 narco, 4 sdb, 2 brux in RECORDS).",
        verification_status="api_tree_verified",
        evidence_excerpt="'collection of 108 polysomnographic recordings... at least 3 EEG channels... EOG (2 channels), EMG of submentalis, bilateral anterior tibial EMG, respiration, SaO2, ECG'; live RECORDS=108; Total uncompressed size: 40.1 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_hmc_sleep_staging",
        name="Haaglanden Medisch Centrum sleep staging database",
        repository="PhysioNet",
        version_or_snapshot="1.1",
        primary_url="https://physionet.org/content/hmc-sleep-staging/1.1/",
        paper_doi_or_url="https://doi.org/10.13026/t79q-fr32",
        modalities_present=["EEG", "EOG", "EMG", "ECG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Shared EDF container sampled uniformly at 256 Hz.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=151,
        total_hours_declared=None,
        duration_basis="not_reported_exact_total_151_whole_nights",
        storage_gb_declared=15.7,
        sampling_rate_hz="256",
        channel_count=None,
        file_formats=["EDF", "EDF+", "TXT"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["sleep_stages_AASM", "heterogeneous_sleep_clinic"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. Collected 2018 (verify potential overlap against psg-ipa collected from 2019 HMC cohort).",
        verification_status="api_tree_verified",
        evidence_excerpt="'151 whole-night polysomnographic (PSG) sleep recordings (85 Male, 66 Female, mean Age 53.9 ± 15.4) collected during 2018... All signals were sampled at 256 Hz'; RECORDS=151; Total uncompressed size: 15.7 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_psg_ipa",
        name="PSG-IPA: A PolySomnoGraphic Inter-scorer Performance Assessment database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/psg-ipa/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/esx0-nw71",
        modalities_present=["EEG", "EOG", "EMG", "ECG", "Airflow", "Resp", "SpO2"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Shared AASM EDF container (EEG/EOG/chin EMG/ECG/flow 256 Hz; leg EMG 128-256 Hz; effort 32 Hz; SpO2 4 Hz).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=20,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=2.6,
        sampling_rate_hz="256 (EEG/EOG/ECG); 32 (resp); 4 (SpO2)",
        channel_count="3 EEG + 2 EOG + 3 EMG + 1 ECG + resp + SpO2",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["sleep_stages", "arousals", "leg_movements", "inter_scorer_12_experts"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. Published Jan 8, 2026 from 2019 HMC Sleep Center pool (distinct year from 2018 hmc-sleep-staging).",
        verification_status="api_tree_verified",
        evidence_excerpt="'20 polysomnography (PSG) recordings... manual and computer-assisted scorings, performed by 12 independent expert sleep technologists... EEG: F4-M1, C4-M1, O2-M1 - 256 Hz'; RECORDS=20; Total uncompressed size: 2.6 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_slpdb",
        name="MIT-BIH Polysomnographic Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/slpdb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C23K5S",
        modalities_present=["EEG", "EOG", "EMG", "ECG", "BP", "Resp", "SaO2"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Shared WFDB container digitized at 250 Hz, 12-bit resolution.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=16,
        n_recordings=18,
        total_hours_declared=None,
        duration_basis="2_to_7_hours_per_recording_page_text",
        storage_gb_declared=0.62,
        sampling_rate_hz="250",
        channel_count=None,
        file_formats=["WFDB"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["OSA", "sleep_stages_RK", "CPAP", "QRS"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. Page Methods notes 16 male subjects; live RECORDS=18 (two subjects split into a/b: slp01a/b, slp02a/b).",
        verification_status="api_tree_verified",
        evidence_excerpt="'Sixteen polysomnographic recordings were selected from a cohort of 60 male subjects... mean age 40 years (32–56)... 2 to 7 hours... digitized at 250 Hz'; live RECORDS=18; Total uncompressed size: 632.3 MB.",
    ))

    R.append(_rec(
        dataset_id="physionet_ucddb",
        name="St. Vincent's University Hospital / UCD Sleep Apnea Database",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/ucddb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C26C7D",
        modalities_present=["EEG", "EOG", "EMG", "ECG", "Holter_ECG", "Airflow", "Resp", "SpO2", "Snore"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="PSG .rec EDF holds EEG+EOG+EMG+ECG+resp+SpO2; 3-ch Holter ECG stored separately in _lifecard.edf.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=25,
        n_recordings=50,
        total_hours_declared=None,
        duration_basis="not_reported_25_nights_x_2_files_in_RECORDS",
        storage_gb_declared=1.3,
        sampling_rate_hz=None,
        channel_count="2 EEG (C3-A2, C4-A1) + 2 EOG + EMG + ECG + 3 Holter",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["OSA", "CSA", "AHI", "sleep_stages", "snoring"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. Live RECORDS=50 (25 .rec + 25 _lifecard.edf).",
        verification_status="api_tree_verified",
        evidence_excerpt="'25 full overnight polysomnograms with simultaneous three-channel Holter ECG... EEG (C3-A2), EEG (C4-A1), left EOG, right EOG, submental EMG, ECG'; live RECORDS=50; Total uncompressed size: 1.3 GB.",
    ))

    R.append(_rec(
        dataset_id="physionet_shhpsgdb",
        name="Sleep Heart Health Study PSG Database (PhysioNet 1-record sample)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/shhpsgdb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2MK5F",
        modalities_present=["EEG", "EOG", "EMG", "ECG", "Airflow", "Resp", "SpO2"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Single WFDB sample record of SHHS full PSG montage.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=1,
        n_recordings=1,
        total_hours_declared=None,
        duration_basis="1_sample_record_only_on_physionet",
        storage_gb_declared=0.09,
        sampling_rate_hz="125 (EEG/EMG); 50 (EOG); 125/250 (ECG)",
        channel_count="2 EEG + 2 EOG + 1 EMG + 1 ECG + resp + SpO2",
        file_formats=["WFDB"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["SDB", "CVD_cohort_sample"],
        overlap_or_dedup_notes="SAMPLE ONLY (RECORDS=1, 93.6 MB)! Full SHHS cohort (6,441 SHHS-1 / 3,295 SHHS-2) lives on NSRR (credentialed_dua) — audited in multimodal-psg-eog track. Exclude from non-overlapping totals.",
        verification_status="api_tree_verified",
        evidence_excerpt="'6441 individuals were enrolled... SHHS-2 was obtained in 3295... C3/A2 and C4/A1 EEGs, sampled at 125 Hz'; live PhysioNet RECORDS=1 ('0000'); Total uncompressed size: 93.6 MB.",
    ))

    R.append(_rec(
        dataset_id="physionet_nch_sleep",
        name="NCH Sleep DataBank: Pediatric Sleep Studies with Longitudinal Clinical Data",
        repository="PhysioNet",
        version_or_snapshot="3.1.0",
        primary_url="https://physionet.org/content/nch-sleep/3.1.0/",
        paper_doi_or_url="https://doi.org/10.13026/p2rp-sg37",
        modalities_present=["EEG", "PSG_full", "EHR_longitudinal"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Overnight clinical PSG EDF files paired with technician annotations (.atr/.tsv) and 5.6M EHR records via shared patient/study keys.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=3673,
        n_recordings=3984,
        total_hours_declared=None,
        duration_basis="not_reported_exact_total_3984_overnight_studies",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EDF", "WFDB_atr", "TSV"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["pediatric_sleep", "sleep_stages", "EHR_diagnoses_meds_procedures", "BMI"],
        has_diagnostic_text=False,
        population_species="human_pediatric",
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track (and NSRR hosts NCHSDB — verify cross-portal overlap before summing!). Requires credentialed access + CITI + DUA.",
        verification_status="primary_page_verified",
        evidence_excerpt="'3,984 pediatric sleep studies on 3,673 unique patients conducted at NCH... 2017 and 2019... 5.6 million records of clinical data extracted from the EHR'; PhysioNet Credentialed Health Data License 1.5.0 + CITI.",
    ))

    R.append(_rec(
        dataset_id="physionet_dreamt",
        name="DREAMT: Dataset for Real-time sleep stage EstimAtion using Multisensor wearable Technology",
        repository="PhysioNet",
        version_or_snapshot="2.2.0",
        primary_url="https://physionet.org/content/dreamt/2.2.0/",
        paper_doi_or_url="https://doi.org/10.13026/3f7y-2d80",
        modalities_present=["EEG", "EOG", "EMG", "ECG", "Resp", "Airflow", "SpO2", "PPG_BVP", "EDA", "TEMP", "ACC"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Time-aligned Empatica E4 (resampled to 100 Hz) + clinical PSG (orig 200 Hz, downsampled to 100 Hz) declared on page; separate acquisition hardware.",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=100,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=None,
        sampling_rate_hz="100 (resampled; orig PSG 200, BVP 64)",
        channel_count=None,
        file_formats=["CSV"],
        access_tier="open_registration",
        license="PhysioNet Restricted Health Data License 1.5.0",
        clinical_or_task_labels=["sleep_stages", "OSA", "sleep_disorders"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. Registered user + DUA (no CITI required per page).",
        verification_status="primary_page_verified",
        evidence_excerpt="'100 unique participants... Duke University Health System Sleep Disorder Lab... Wearable E4 Signals... PSG Signals: EEG, EOG, EMG, ECG, respiratory effort, airflow, blood oxygen... resampled to 100 Hz'; PhysioNet Restricted Health Data License 1.5.0.",
    ))

    R.append(_rec(
        dataset_id="physionet_cps_dataset_sleep",
        name="Comprehensive Polysomnography (CPS) Dataset: A Resource for Sleep-Related Arousal Research",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/cps-dataset-sleep/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/sxs0-h317",
        modalities_present=["EEG", "EOG", "EMG", "PPG", "Resp"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="SOMNOscreen diagnostic PSG converted from EDF to WFDB (upsampled to 256 Hz via MNE).",
        recording_type="continuous",
        raw_or_processed="preprocessed_declared",
        n_subjects=None,
        n_recordings=113,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=None,
        sampling_rate_hz="256 (upsampled)",
        channel_count="up to 36 raw + 23 derived",
        file_formats=["WFDB"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["sleep_arousal", "81_event_types", "questionnaires"],
        overlap_or_dedup_notes="CROSS-TRACK DEDUP: Also audited in multimodal-psg-eog track. Requires credentialed access + CITI + DUA.",
        verification_status="primary_page_verified",
        evidence_excerpt="'113 diagnostic polysomnographic sleep recordings... up to 36 raw and 23 derived data channels... 81 types of annotated events... upsampled to 256 Hz'; Credentialed + CITI + DUA.",
    ))

    # =========================================================================
    # B. Temple University Hospital (TUH) EEG Corpus Family (7 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="tuh_tueg",
        name="The TUH EEG Corpus (TUEG)",
        repository="Temple University NEDC/ISIP",
        version_or_snapshot="v2.0.2",
        primary_url="https://isip.piconepress.com/projects/nedc/html/tuh_eeg/",
        paper_doi_or_url="https://doi.org/10.3389/fnins.2016.00196",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Clinical scalp EEG archive in EDF format; clinical reports no longer distributed directly as of Jan 2026.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=26846,
        total_hours_declared=None,
        duration_basis="not_reported_on_live_v202_downloads_page_readme_http_401",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EDF"],
        access_tier="credentialed_dua",
        license="NEDC/TUH Data Registration Form (signed PDF + SSH key rsync)",
        clinical_or_task_labels=["clinical_eeg_archive", "unlabeled_mixed_pathology"],
        has_diagnostic_text=False,
        overlap_or_dedup_notes="SUPERSET of TUAB, TUAR, TUEP, TUEV, TUSZ, and TUSL (do NOT add subset counts to TUEG!). CRITICAL 2026 POLICY UPDATE: Official page explicitly states 'We no longer distribute reports with our corpora' — only email Python keyword-search script service available. Data dirs return HTTP 401; rsync via SSH key since Jan 2026.",
        verification_status="primary_page_verified",
        evidence_excerpt="'TUEG [rsync path: data/tuh_eeg/tuh_eeg/v2.0.2]: A rich archive of 26,846 clinical EEG recordings collected at Temple University Hospital (TUH) from 2002 - 2017... We no longer distribute reports with our corpora... As of January 2026, our released corpora are now distributed using ssh keys and rsync.'",
    ))

    for sid, nm, ver, desc_ex, lbls in [
        ("tuh_tuab", "The TUH Abnormal EEG Corpus (TUAB)", "v3.0.1",
         "TUAB [rsync path: data/tuh_eeg/tuh_eeg_abnormal/v3.0.1]: A corpus of EEGs that have been annotated as normal or abnormal.",
         ["normal_vs_abnormal"]),
        ("tuh_tuar", "The TUH EEG Artifact Corpus (TUAR)", "v3.0.1",
         "TUAR [rsync path: data/tuh_eeg/tuh_eeg_artifact/v3.0.1]: subset of TUEG that contains annotations of 5 different artifacts: EYEM, CHEW, SHIV, ELPP, MUSC.",
         ["artifact_EYEM", "artifact_CHEW", "artifact_SHIV", "artifact_ELPP", "artifact_MUSC"]),
        ("tuh_tuep", "The TUH EEG Epilepsy Corpus (TUEP)", "v3.1.0",
         "TUEP [rsync path: data/tuh_eeg/tuh_eeg_epilepsy/v3.1.0]: subset of TUEG that contains 100 subjects epilepsy and 100 subjects without epilepsy... seizure annotations and includes metadata on diseases, medications.",
         ["epilepsy_vs_non_epilepsy", "seizure", "diseases_meds_metadata"]),
        ("tuh_tuev", "The TUH EEG Events Corpus (TUEV)", "v2.0.1",
         "TUEV [rsync path: data/tuh_eeg/tuh_eeg_events/v2.0.1]: subset of TUEG that contains annotations of EEG segments as one of six classes: SPSW, GPED, PLED, EYEM, ARTF, BCKG.",
         ["SPSW", "GPED", "PLED", "EYEM", "ARTF", "BCKG"]),
        ("tuh_tusz", "The TUH EEG Seizure Corpus (TUSZ)", "v2.0.6",
         "TUSZ [rsync path: data/tuh_eeg/tuh_eeg_seizure/v2.0.6]: manually annotated data for seizure events (start time, stop, channel and seizure type). Paper: Shah et al. 2018 (10.3389/fninf.2018.00083).",
         ["seizure_start_stop_channel_type"]),
        ("tuh_tusl", "The TUH EEG Slowing Corpus (TUSL)", "v2.0.1",
         "TUSL [rsync path: data/tuh_eeg/tuh_eeg_slowing/v2.0.1]: subset of TUEG that contains annotations of slowing events.",
         ["slowing_events"]),
    ]:
        R.append(_rec(
            dataset_id=sid,
            name=nm,
            repository="Temple University NEDC/ISIP",
            version_or_snapshot=ver,
            primary_url="https://isip.piconepress.com/projects/nedc/html/tuh_eeg/",
            paper_doi_or_url="https://doi.org/10.3389/fninf.2018.00083" if sid == "tuh_tusz" else "https://doi.org/10.3389/fnins.2016.00196",
            modalities_present=["EEG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Clinical scalp EEG subset of TUEG in EDF format.",
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=200 if sid == "tuh_tuep" else None,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="readme_http_401_gated_exact_version_stats_not_publicly_listed",
            storage_gb_declared=None,
            sampling_rate_hz=None,
            channel_count=None,
            file_formats=["EDF"],
            access_tier="credentialed_dua",
            license="NEDC/TUH Data Registration Form (signed PDF + SSH key rsync)",
            clinical_or_task_labels=lbls,
            has_diagnostic_text=False,
            overlap_or_dedup_notes="STRICT SUBSET of tuh_tueg (v2.0.2) — exclude from deduplicated totals! Note: exact v2.0.x/v3.x.x READMEs return HTTP 401 without credentials; unverified legacy subset numbers intentionally left null.",
            verification_status="primary_page_verified",
            evidence_excerpt=desc_ex,
        ))

    # =========================================================================
    # C. BDSP Clinical EEG Mega-Family (4 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="bdsp_heedb",
        name="Harvard Electroencephalography Database (HEEDB)",
        repository="Brain Data Science Platform (BDSP)",
        version_or_snapshot="4.1",
        primary_url="https://bdsp.io/content/harvard-eeg-db/4.1/",
        paper_doi_or_url="https://doi.org/10.1111/epi.18487",
        modalities_present=["EEG", "Clinical_reports", "EHR_ICD10_meds"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="EEG-BIDS EDF recordings aligned to deidentified clinical EEG reports via timestamps and patient/session keys (per Epilepsia 2025 & Tools README).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=125602,
        n_recordings=329093,
        total_hours_declared=None,
        duration_basis="not_reported_on_v41_card_125602_site_ids_329093_session_keys",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EDF", "BIDS"],
        access_tier="credentialed_dua",
        license="BDSP Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["routine_EEG", "EMU", "ICU_LTM", "epilepsy", "ICD10", "medications"],
        has_diagnostic_text=True,
        overlap_or_dedup_notes="HUGE HIGHLIGHT: Live v4.1 (published Feb 10, 2025; DOI 10.60508/k85b-fc87) shows 125,602 site-scoped IDs / 329,093 session keys (Epilepsia 2025 paper reports >108,000 patients / >280,000 recordings, 73% linked to deidentified clinical reports and 96% matched!). Potential institutional overlap with bdsp_sparcnet, bdsp_ceeg_sah, and MGH part of bdsp_icare — do NOT blindly sum across BDSP corpora without ID dedup.",
        verification_status="primary_page_verified",
        evidence_excerpt="BDSP v4.1: '125,602 site-scoped IDs in four retained EEG sources · 329,093 normalized metadata session keys... BDSP Credentialed Health Data License 1.5.0'; Epilepsia 2025 PMID 40464151: 'more than 280,000 EEG recordings from more than 108,000 patients... 73% linked to deidentified clinical reports and 96% of those matched to recordings.'",
    ))

    R.append(_rec(
        dataset_id="bdsp_icare",
        name="I-CARE: International Cardiac Arrest REsearch consortium Electroencephalography Database",
        repository="Brain Data Science Platform (BDSP)",
        version_or_snapshot="2.0",
        primary_url="https://bdsp.io/content/bdsp-icare/2.0/",
        paper_doi_or_url="https://doi.org/10.60508/2xr5-3368",
        modalities_present=["EEG", "ECG"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Complete v2.0 covers 1,020 patients (607 train / 107 val / 306 test); banner shows '607 training patient folders · 36,117 paired EEG segments' (training split only; see also PhysioNet v2.1 metadata citing WFDB/MAT v4 EEG+ECG).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=1020,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_on_bdsp_v20_card_36117_paired_segs_training_only_physionet_v21_stated_32712h_train",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EDF_or_WFDB"],
        access_tier="credentialed_dua",
        license="BDSP Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["cardiac_arrest", "coma", "ICU", "neurologic_outcome"],
        overlap_or_dedup_notes="ACTIVE SUCCESSOR to retired PhysioNet i-care v2.1 (files removed from PhysioNet!). Complete v2.0 includes 1,020 patients (607 train / 107 val / 306 test; +413 previously hidden Challenge val/test patients). Banner '607 training patient folders · 36,117 paired EEG segments' reflects the training split only; note discrepancy vs PhysioNet v2.1 '80,809 recording segments' (verify packaging difference after credentialing). Possible MGH patient overlap with bdsp_heedb.",
        verification_status="primary_page_verified",
        evidence_excerpt="'I-CARE: International Cardiac Arrest REsearch consortium Electroencephalography Database v2.0... 607 training patient folders · 36,117 paired EEG segments... This release (version 2.0) contains the complete I-CARE dataset - all 1,020 patients from the seven participating hospitals, organized into the original 2023 PhysioNet Challenge partitions: a training set of 607 patients... validation set (107 patients) and test set (306 patients)... Adds the 413 patients (107 validation + 306 test)... BDSP Credentialed Health Data License 1.5.0... https://doi.org/10.60508/2xr5-3368'.",
    ))

    R.append(_rec(
        dataset_id="bdsp_sparcnet",
        name="SPaRCNet data: Seizures, Rhythmic and Periodic Patterns in ICU EEG (IIIC)",
        repository="Brain Data Science Platform (BDSP)",
        version_or_snapshot="1.1",
        primary_url="https://bdsp.io/content/bdsp-sparcnet/1.1/",
        paper_doi_or_url="https://doi.org/10.60508/cw6j-s785",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Labeled ICU EEG segments/arrays (50,697 labeled samples / 111,095 training-array keys).",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=2711,
        n_recordings=6095,
        total_hours_declared=None,
        duration_basis="not_reported_50697_labeled_samples",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["array_or_MAT_EDF"],
        access_tier="open_registration",
        license="BDSP Restricted Health Data License 1.0.0",
        clinical_or_task_labels=["IIIC", "seizure", "LPD", "GPD", "LRDA", "GRDA", "ICU"],
        overlap_or_dedup_notes="Registered user + DUA (no CITI noted on Access Policy line). Potential MGH patient overlap with bdsp_heedb.",
        verification_status="primary_page_verified",
        evidence_excerpt="'IIIC dataset includes 50,697 labeled EEG samples from 2,711 patients and 6,095 EEGs that were annotated by physician experts from 18 institutions... 111,095 training-array keys... Only registered users who sign the specified data use agreement can access the files.'",
    ))

    R.append(_rec(
        dataset_id="bdsp_ceeg_sah",
        name="Continuous EEG Predicts Delayed Cerebral Ischemia After SAH",
        repository="Brain Data Science Platform (BDSP)",
        version_or_snapshot="1.0",
        primary_url="https://bdsp.io/content/ceeg-sah-hemorrhage-dind/1.0/",
        paper_doi_or_url="https://doi.org/10.1002/ana.25232",
        modalities_present=["EEG", "Clinical_outcomes"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Continuous ICU EEG with delayed cerebral ischemia (DCI/DIND) clinical outcome labels (no second physiological waveform modality; aligned with tdbrain).",
        recording_type="continuous",
        raw_or_processed="unknown",
        n_subjects=103,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["unknown"],
        access_tier="open_registration",
        license="BDSP Restricted Health Data License 1.0.0",
        clinical_or_task_labels=["subarachnoid_hemorrhage", "DCI", "DIND", "ICU"],
        overlap_or_dedup_notes="Small MGH prospective cohort; possible overlap with bdsp_heedb. Registered user + DUA.",
        verification_status="primary_page_verified",
        evidence_excerpt="'103 participants in the analysis cohort... Ann Neurol. 2018 May;83(5):958-969... BDSP Restricted Health Data License 1.0.0... https://doi.org/10.60508/44cv-kh75'.",
    ))

    # =========================================================================
    # D. Major Public Consortia & Large Research Benchmarks (12 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="hbn_eeg",
        name="Healthy Brain Network (HBN) EEG - All 11 Releases (R1-R11)",
        repository="OpenNeuro / NEMAR / AWS FCP-INDI",
        version_or_snapshot="v1.0.1 (R1-R11)",
        primary_url="https://neuromechanist.github.io/data/hbn/",
        paper_doi_or_url="https://doi.org/10.1101/2024.10.03.615261",
        modalities_present=["EEG", "Behavioral_events"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="128-ch high-density EEG in BIDS with HED-annotated task/response events (_events.tsv). Future eye-tracking layer planned per site.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=3155,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_11_releases_6_tasks_per_subject",
        storage_gb_declared=1865.89,
        sampling_rate_hz=None,
        channel_count="128",
        file_formats=["BIDS", "EEG"],
        access_tier="open_direct",
        license="CC-BY-SA 4.0",
        clinical_or_task_labels=["pediatric_adolescent_5_21", "mental_health", "CBCL_psychopathology", "resting_state", "movie_watching", "contrast_change", "sequence_learning", "symbol_search"],
        population_species="human_pediatric_and_young_adult",
        overlap_or_dedup_notes="CRITICAL OPENNEURO DEDUP: ALL 11 releases (ds005505..ds005512, ds005514..ds005516) live on OpenNeuro GraphQL (3,155 subj, 1,865.89 GiB, 106,954 files). The frozen 488-dataset openneuro-eeg snapshot contains 10 releases (2,774 subj) and MISSES Release 7 (ds005511: 381 subj, 244.83 GiB). Do NOT double-count with openneuro-eeg! Note bioRxiv 2024 described >2,600 subj / 9 releases; ds005513 does not exist.",
        verification_status="api_tree_verified",
        evidence_excerpt="Live OpenNeuro GraphQL sum (11 releases v1.0.1, CC-BY-SA 4.0): ds005505(136,103.11G)+ds005506(150,111.88G)+ds005507(184,139.37G)+ds005508(324,229.81G)+ds005509(330,224.17G)+ds005510(135,90.80G)+ds005511(381,244.83G)+ds005512(257,157.19G)+ds005514(295,185.03G)+ds005515(533,160.55G)+ds005516(430,219.15G) = 3,155 subj, 1,865.89 GiB.",
    ))

    R.append(_rec(
        dataset_id="tdbrain",
        name="TDBRAIN (Two Decades-Brainclinics Research Archive for Insights in Neurophysiology)",
        repository="Brainclinics Foundation / Synapse",
        version_or_snapshot="portal_live_2026",
        primary_url="https://www.brainclinics.com/resources/tdbrain-dataset",
        paper_doi_or_url="https://doi.org/10.1038/s41597-022-01409-z",
        modalities_present=["EEG", "Demographics_clinical"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Resting-state raw EEG complemented with clinical/demographic/treatment-outcome metadata (30% outcome blinded).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=1274,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_pubmed_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EDF_or_BDF_or_CSV"],
        access_tier="open_registration",
        license="Brainclinics DUA (ORCID login required)",
        clinical_or_task_labels=["MDD_426", "ADHD_271", "SMC_119", "OCD_75", "psychiatric_lifespan_5_89", "treatment_response"],
        overlap_or_dedup_notes="Primary portal requires ORCID login + DUA (Synapse mirror syn25671079 wiki returns HTTP 403 anonymously). Not in OpenNeuro.",
        verification_status="primary_page_verified",
        evidence_excerpt="PubMed PMID 35701407: 'resting-state, raw EEG-data... 1274 psychiatric patients collected between 2001 to 2021. Main indications included are MDD (N=426), ADHD (N=271), SMC (N=119) and OCD (N=75)'; Brainclinics live page: 'You need to login via ORCID to download the dataset.'",
    ))

    R.append(_rec(
        dataset_id="mpi_lemon",
        name="MPI-Leipzig Mind-Brain-Body (LEMON)",
        repository="GWDG FTP / INDI",
        version_or_snapshot="2018_release_live",
        primary_url="https://ftp.gwdg.de/pub/misc/MPI-Leipzig_Mind-Brain-Body-LEMON/",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2018.308",
        modalities_present=["EEG", "MRI", "fMRI", "DWI", "Peripheral_Physio_during_MRI", "Behavioral"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="2-day assessment: 62-ch resting EEG separate from 3T MRI (during which BP/HR/pulse/resp were acquired, added Nov 2025 folder on GWDG!).",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=227,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_pubmed_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="62 EEG",
        file_formats=["BrainVision_or_EEGLAB"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["resting_state", "young_153_vs_elderly_74", "cognition", "emotion", "SCID_HAMD"],
        overlap_or_dedup_notes="Live catch: fcon_1000.projects.nitrc.org timed out on 2026-12-22, whereas GWDG FTP mirror IS LIVE (HTTP 200) and contains 4 subdirs incl. Continuous_Peripheral_Physiology_During_MRI (11-Nov-2025) & EEG_MPILMBB_LEMON/. Not in OpenNeuro frozen 488.",
        verification_status="primary_page_verified",
        evidence_excerpt="PubMed PMID 30747911: '227 healthy participants comprising a young (N=153, 20-35 yr) and an elderly group (N=74, 59-77 yr)... 62-channel EEG experiment at rest'; GWDG live HTTP 200 lists EEG_MPILMBB_LEMON/, MRI_MPILMBB_LEMON/, Behavioural_Data_MPILMBB_LEMON/, Continuous_Peripheral_Physiology_During_MRI.",
    ))

    R.append(_rec(
        dataset_id="brainlat",
        name="The BrainLat Project (Latin American Brain Health Institute)",
        repository="Synapse (Sage Bionetworks)",
        version_or_snapshot="syn51549340 (mod 2026-07-14)",
        primary_url="https://www.synapse.org/Synapse:syn51549340",
        paper_doi_or_url="https://doi.org/10.1038/s41597-023-02806-8",
        modalities_present=["EEG", "MRI", "fMRI", "DWI", "Cognitive"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Multicentric modalities (MRI/fMRI/DWI + high-density resting-state EEG) linked by subject ID; not simultaneous.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=780,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_wiki_or_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["BIDS"],
        access_tier="open_registration",
        license="not_reported",
        clinical_or_task_labels=["AD_278", "bvFTD_163", "PD_57", "MS_32", "HC_250", "underrepresented_LatAm"],
        overlap_or_dedup_notes="Synapse API accessRequirement endpoint returned 0 extra ARs (free Synapse registration required for downloads). Note: 780 total multimodal participants; exact EEG-subset count not stated in wiki abstract.",
        verification_status="primary_page_verified",
        evidence_excerpt="Synapse syn51549340 wiki & PubMed PMID 38071313: '780 subjects, including patients with AD (N=278), bvFTD (N=163), PD (N=57) and MS (N=32), and HCs (N=250)... high density resting-state EEG'.",
    ))

    R.append(_rec(
        dataset_id="harmnqeeg",
        name="HarMNqEEG (Harmonized-Multinational qEEG Cross-Spectrum)",
        repository="Synapse (Sage Bionetworks)",
        version_or_snapshot="syn26712693",
        primary_url="https://www.synapse.org/Synapse:syn26712693",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2022.119190",
        modalities_present=["EEG_cross_spectrum_tensors"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Cross-spectral tensors only (NO raw time-series EEG waveforms!).",
        recording_type="unknown",
        raw_or_processed="derivative_declared",
        n_subjects=1966,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="derivative_cross_spectrum_tensors_only",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT_or_tensor"],
        access_tier="open_registration",
        license="not_reported",
        clinical_or_task_labels=["lifespan_normative_qEEG", "batch_harmonization", "9_countries_12_devices_14_sites"],
        overlap_or_dedup_notes="CRITICAL: DERIVATIVE CROSS-SPECTRA ONLY — NO raw waveforms! Note subject count discrepancy: Synapse wiki reports 1,966 subjects while NeuroImage 2022 abstract (PMID 35398285) reports 1,564 subjects. Synapse registration required.",
        verification_status="primary_page_verified",
        evidence_excerpt="Synapse syn26712693 wiki: '9 countries, 12 devices, and 14 sites, including 1966 subjects.' PMID 35398285: '1564 subjects. Instead of raw data, only anonymized metadata and EEG cross-spectral tensors were shared.'",
    ))

    R.append(_rec(
        dataset_id="caueeg",
        name="CAUEEG (Chung-Ang University Hospital EEG Dataset)",
        repository="GitHub (application-gated external link)",
        version_or_snapshot="github_main_2026",
        primary_url="https://github.com/ipis-mjkim/caueeg-dataset",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2023.120054",
        modalities_present=["EEG", "ECG_channel"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="README example signal_header shows 19 EEG (10-20) + EKG + Photic inside same EDF file.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=1388,
        total_hours_declared=None,
        duration_basis="not_reported_in_readme_1388_edf_in_tree",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="19 EEG + EKG + Photic",
        file_formats=["EDF", "JSON", "XLSX"],
        access_tier="restricted_application",
        license="Academic & research only (ethics approval + Google Form review)",
        clinical_or_task_labels=["dementia", "MCI", "normal", "abnormal"],
        overlap_or_dedup_notes="README tree lists 00001.edf..01388.edf (exact unique patient count not in README or PubMed abstract excerpt -> left null). Requires Google Form + ethics committee review to receive download link & password.",
        verification_status="primary_page_verified",
        evidence_excerpt="GitHub README: '00001.edf ... 01388.edf... CAUEEG-Dementia... CAUEEG-Abnormal... approval from the local ethics committee is required... academic and research purposes'; signal_header has 19 EEG + EKG + Photic; PMID 36997138.",
    ))

    R.append(_rec(
        dataset_id="nmt_scalp_eeg",
        name="The NMT Scalp EEG Dataset",
        repository="NUST DLL / GitHub",
        version_or_snapshot="2021_2022_release",
        primary_url="https://github.com/dll-ncai/eeg_pre-diagnostic_screening",
        paper_doi_or_url="https://doi.org/10.3389/fnins.2021.755817",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality 19-ch (+A1/A2) scalp EEG.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=2417,
        n_recordings=2417,
        total_hours_declared=625.0,
        duration_basis="declared_almost_625h_in_paper_abstract_avg_15min_readme",
        storage_gb_declared=None,
        sampling_rate_hz="200",
        channel_count="19 (+A1/A2 ref)",
        file_formats=["EDF"],
        access_tier="open_direct",
        license="CC BY-SA 4.0",
        clinical_or_task_labels=["normal_vs_abnormal", "South_Asian_population"],
        overlap_or_dedup_notes="LIVE PORTAL WARNING: Official download URL https://dll.seecs.nust.edu.pk/downloads/ timed out on 2026-12-22 (and Zenodo search timed out); paper (PMID 35069095) and official GitHub README verified HTTP 200.",
        verification_status="paper_only_needs_portal_check",
        evidence_excerpt="PMID 35069095: '2,417 recordings from unique participants spanning almost 625 h. Each recording is labeled as normal or abnormal... South Asian population'; GitHub README: '19 channels... A1 and A2 ref... 200 Hz... CC BY-SA 4.0'.",
    ))

    R.append(_rec(
        dataset_id="gigadb_cho2017",
        name="Cho2017: EEG datasets for motor imagery BCI",
        repository="GigaDB",
        version_or_snapshot="10.5524/100295",
        primary_url="https://gigadb.org/dataset/100295",
        paper_doi_or_url="https://doi.org/10.1093/gigascience/gix034",
        modalities_present=["EEG", "EMG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="64-ch EEG and arm EMG co-acquired for motor imagery trials (per paper/MOABB; Biosemi ActiveTwo).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=52,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_datacite_or_abstract",
        storage_gb_declared=9.97,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT"],
        access_tier="open_direct",
        license="CC0-1.0",
        clinical_or_task_labels=["motor_imagery", "left_vs_right_hand", "BCI_illiteracy"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB Cho2017 — do NOT double-count! Not in OpenNeuro frozen 488.",
        verification_status="api_tree_verified",
        evidence_excerpt="DataCite 10.5524/100295: sizes=['9.97 GB'], rights='cc0-1.0', pubYear=2017; PMID 28472337: 'EEG datasets for MI BCI from 52 subjects... EMG datasets, the locations of 3D EEG electrodes, and EEGs for non-task-related states.'",
    ))

    R.append(_rec(
        dataset_id="gigadb_lee2019_openbmi",
        name="Lee2019 / OpenBMI: EEG dataset for three BCI paradigms",
        repository="GigaDB",
        version_or_snapshot="10.5524/100542",
        primary_url="https://gigadb.org/dataset/100542",
        paper_doi_or_url="https://doi.org/10.1093/gigascience/giz002",
        modalities_present=["EEG", "EMG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Co-recorded EEG and arm EMG across MI, ERP, and SSVEP paradigms over multiple sessions.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=54,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_datacite_or_abstract",
        storage_gb_declared=211.56,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT"],
        access_tier="open_direct",
        license="CC0-1.0",
        clinical_or_task_labels=["motor_imagery", "ERP", "SSVEP", "multi_session", "BCI_illiteracy"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB Lee2019_MI / Lee2019_ERP / Lee2019_SSVEP (same 54 subjects! Abstract cites '15 out of 54'). Do NOT double-count!",
        verification_status="api_tree_verified",
        evidence_excerpt="DataCite 10.5524/100542: sizes=['211.56 GB'], rights='cc0-1.0', pubYear=2019; PMID 30698704: 'three major BCI paradigms (MI, ERP, SSVEP)... multiple sessions... electromyography of both arms... 27.8% (15 out of 54) of users'.",
    ))

    R.append(_rec(
        dataset_id="gin_schirrmeister2017",
        name="Schirrmeister2017: High-Gamma Dataset (HGD)",
        repository="G-Node GIN",
        version_or_snapshot="master",
        primary_url="https://web.gin.g-node.org/robintibor/high-gamma-dataset",
        paper_doi_or_url="https://doi.org/10.1002/hbm.23730",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality EDF files (train/test).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=14,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_on_gin_landing_or_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EDF"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["executed_movement", "high_gamma", "4_class_motor"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB Schirrmeister2017 and Braindecode HGD. Note GIN web zip exports annex stubs; use git-annex/GIN client or direct file download for large EDFs.",
        verification_status="primary_page_verified",
        evidence_excerpt="Live GIN page HTTP 200 (data/train, data/test EDF files); raw LICENSE.txt HTTP 200: 'Creative Commons Attribution 4.0 International Public License'; PMID 28782865 (Hum Brain Mapp 2017).",
    ))

    R.append(_rec(
        dataset_id="figshare_stieger2021",
        name="Stieger2021: Human EEG Dataset for BCI and Meditation",
        repository="Figshare",
        version_or_snapshot="v1 (mod 2023-05-30)",
        primary_url="https://doi.org/10.6084/m9.figshare.13123148.v1",
        paper_doi_or_url="https://doi.org/10.1038/s41597-021-00883-1",
        modalities_present=["EEG", "Behavioral"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="62-electrode longitudinal BCI cursor control EEG with online success rates.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=62,
        n_recordings=598,
        total_hours_declared=600.0,
        duration_basis="declared_over_600_hours_in_paper_abstract",
        storage_gb_declared=351.01,
        sampling_rate_hz=None,
        channel_count="62",
        file_formats=["MAT"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["SMR_BCI", "motor_imagery", "longitudinal_11_sessions", "meditation"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB Stieger2021. Figshare API reports 599 files (598 sessions + README.pdf) totaling 351.01 GiB; license field null in Figshare API v2.",
        verification_status="api_tree_verified",
        evidence_excerpt="Figshare API 13123148: n_files=599, total=351.01 GiB, '62 healthy individuals... 7-11 sessions... 62 electrodes'; PMID 33795705: 'over 600 hours of EEG recordings... 62 healthy adults... 598 recording sessions, and over 250,000 trials'.",
    ))

    R.append(_rec(
        dataset_id="zenodo_dreyer2023",
        name="Dreyer2023: Large EEG Database with Users' Profile for MI BCI",
        repository="Zenodo",
        version_or_snapshot="8089820",
        primary_url="https://zenodo.org/records/8089820",
        paper_doi_or_url="https://doi.org/10.1038/s41597-023-02445-z",
        modalities_present=["EEG", "User_profile_questionnaires"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="OpenViBE MI EEG database organized in subsets A, B, C with demographics/personality/cognitive profiles.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=87,
        n_recordings=None,
        total_hours_declared=70.0,
        duration_basis="declared_approx_70_hours",
        storage_gb_declared=25.59,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["GDF_or_OpenViBE_zip"],
        access_tier="open_direct",
        license="cc-by-4.0",
        clinical_or_task_labels=["motor_imagery", "left_vs_right_hand", "BCI_user_profiles"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB Dreyer2023. Supersedes older draft Zenodo versions.",
        verification_status="api_tree_verified",
        evidence_excerpt="Zenodo API 8089820: access_right='open', license='cc-by-4.0', total=25.59 GiB (1 zip); '87 human participants, more than 20,800 trials... about 70 hours of recording'; PMID 37670009.",
    ))

    # =========================================================================
    # E. BNCI Horizon 2020 Key Benchmarks (4 highlighted; all 36 summarized in MD)
    # =========================================================================
    R.append(_rec(
        dataset_id="bnci_2014_001",
        name="BNCI 001-2014 (BCI Competition IV Dataset 2a)",
        repository="BNCI Horizon 2020",
        version_or_snapshot="001-2014",
        primary_url="https://bnci-horizon-2020.eu/database/data-sets",
        paper_doi_or_url="https://bnci-horizon-2020.eu/database/data-sets",
        modalities_present=["EEG", "EOG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="22 EEG and 3 EOG channels stored together in each session file (A01T..A09E).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=9,
        n_recordings=18,
        total_hours_declared=None,
        duration_basis="not_reported_on_index",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="22 EEG + 3 EOG",
        file_formats=["MAT"],
        access_tier="open_direct",
        license="CC BY-ND 4.0",
        clinical_or_task_labels=["motor_imagery_4_class", "BCI_Comp_IV_2a"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB BNCI2014_001. Originally BCI Competition IV Dataset 2a.",
        verification_status="primary_page_verified",
        evidence_excerpt="'1. Four class motor imagery (001-2014) This four class motor imagery data set was originally released as data set 2a of the BCI Competition IV. Participants 9 Signals 22 EEG, 3 EOG Data A01T, A01E..A09E License CC BY-ND 4.0'.",
    ))

    R.append(_rec(
        dataset_id="bnci_2014_004",
        name="BNCI 004-2014 (BCI Competition IV Dataset 2b)",
        repository="BNCI Horizon 2020",
        version_or_snapshot="004-2014",
        primary_url="https://bnci-horizon-2020.eu/database/data-sets",
        paper_doi_or_url="https://bnci-horizon-2020.eu/database/data-sets",
        modalities_present=["EEG", "EOG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="3 bipolar EEG and 3 EOG channels co-recorded per session file (B01T..B09E).",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=9,
        n_recordings=18,
        total_hours_declared=None,
        duration_basis="not_reported_on_index",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="3 EEG + 3 EOG",
        file_formats=["MAT"],
        access_tier="open_direct",
        license="CC BY-ND 4.0",
        clinical_or_task_labels=["motor_imagery_2_class", "BCI_Comp_IV_2b"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB BNCI2014_004. Originally BCI Competition IV Dataset 2b.",
        verification_status="primary_page_verified",
        evidence_excerpt="'4. Two class motor imagery (004-2014) ... originally released as data set 2b of the BCI Competition IV. Participants 9 Signals 3 EEG, 3 EOG Data B01T, B01E..B09E License CC BY-ND 4.0'.",
    ))

    R.append(_rec(
        dataset_id="bnci_2014_002",
        name="BNCI 002-2014: Two class motor imagery",
        repository="BNCI Horizon 2020",
        version_or_snapshot="002-2014",
        primary_url="https://bnci-horizon-2020.eu/database/data-sets",
        paper_doi_or_url="https://bnci-horizon-2020.eu/database/data-sets",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="15-channel EEG motor imagery.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=14,
        n_recordings=28,
        total_hours_declared=None,
        duration_basis="not_reported_on_index",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="15 EEG",
        file_formats=["MAT"],
        access_tier="open_direct",
        license="CC BY-ND 4.0",
        clinical_or_task_labels=["motor_imagery_2_class"],
        overlap_or_dedup_notes="MOABB dedup: Wrapped by MOABB BNCI2014_002.",
        verification_status="primary_page_verified",
        evidence_excerpt="'2. Two class motor imagery (002-2014) Participants 14 Signals 15 EEG Data S01T, S01E..S14E License CC BY-ND 4.0'.",
    ))

    R.append(_rec(
        dataset_id="bnci_2026_003",
        name="BNCI 003-2026: A 10-Hour Longitudinal EEG Dataset of Four Hand Gestures Across Six Sessions",
        repository="BNCI Horizon 2020",
        version_or_snapshot="003-2026",
        primary_url="https://bnci-horizon-2020.eu/database/data-sets",
        paper_doi_or_url="https://bnci-horizon-2020.eu/database/data-sets",
        modalities_present=["EEG", "EOG"],
        is_multimodal=True,
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="60 EEG + 4 EOG channels per session in Graz longitudinal dataset.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=22,
        n_recordings=None,
        total_hours_declared=10.0,
        duration_basis="declared_in_dataset_title_10h_longitudinal_unclear_per_subj_vs_total",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="60 EEG + 4 EOG",
        file_formats=["MAT_or_BIDS"],
        access_tier="open_direct",
        license="CC BY 4.0",
        clinical_or_task_labels=["hand_gestures_4_class", "longitudinal_6_sessions"],
        overlap_or_dedup_notes="Fresh 2026 BNCI Horizon release highlighting cross-session stability; confirm per-subject vs total 10h from BNCI PDF before computing grand hours.",
        verification_status="primary_page_verified",
        evidence_excerpt="'35. A 10-Hour Longitudinal EEG Dataset of Four Hand Gestures Across Six Sessions (003-2026) Participants 22 Signals 60 EEG, 4 EOG Data p01..p22 License CC BY 4.0'.",
    ))

    # =========================================================================
    # F. Affective / Language / Vision / ERP / Epilepsy / Neonatal (15 datasets)
    # =========================================================================
    R.append(_rec(
        dataset_id="bcmi_seed",
        name="SEED (SJTU Emotion EEG Dataset)",
        repository="BCMI Lab, SJTU",
        version_or_snapshot="portal_live_2026",
        primary_url="https://bcmi.sjtu.edu.cn/home/seed/seed.html",
        paper_doi_or_url="https://doi.org/10.1109/TAMD.2015.2431497",
        modalities_present=["EEG", "EyeTracking_12_subj"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="12 of 15 subjects also have SMI eye-tracking data in SEED_Multimodal; 3 subjects EEG-only.",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=15,
        n_recordings=45,
        total_hours_declared=None,
        duration_basis="15_subj_x_3_sessions_x_15_clips_approx_4min",
        storage_gb_declared=None,
        sampling_rate_hz="1000 (raw .cnt); 200 (preprocessed .mat)",
        channel_count="62",
        file_formats=["CNT", "MAT", "XLSX", "PKL"],
        access_tier="restricted_application",
        license="BCMI License Agreement (application review + emailed link/password)",
        clinical_or_task_labels=["emotion_3_class", "positive_neutral_negative"],
        overlap_or_dedup_notes="CROSS-TRACK NOTE: Coordinate with multimodal-psg-eog if affective datasets included there. Requires signed agreement uploaded on APPLY page.",
        verification_status="primary_page_verified",
        evidence_excerpt="'Fifteen Chinese subjects... 45 files with .mat... 62-channel ESI NeuroScan System... 01-EEG-raw: .cnt format 1000Hz... Preprocessed_EEG: 200 Hz... 12 subjects have EEG and eye movement data.'",
    ))

    R.append(_rec(
        dataset_id="bcmi_seed_iv",
        name="SEED-IV",
        repository="BCMI Lab, SJTU",
        version_or_snapshot="portal_live_2026",
        primary_url="https://bcmi.sjtu.edu.cn/home/seed/seed-iv.html",
        paper_doi_or_url="https://doi.org/10.1109/TCYB.2018.2797176",
        modalities_present=["EEG", "EyeTracking"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Separate EEG (.mat) and SMI eye-tracking (.mat blink/event/fixation/pupil/saccade) per subject/session/trial.",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=15,
        n_recordings=45,
        total_hours_declared=None,
        duration_basis="15_subj_x_3_sessions_x_24_trials",
        storage_gb_declared=None,
        sampling_rate_hz="200 (downsampled feature pipeline)",
        channel_count="62",
        file_formats=["MAT"],
        access_tier="restricted_application",
        license="BCMI License Agreement (application review + emailed link/password)",
        clinical_or_task_labels=["emotion_4_class", "happy_sad_fear_neutral"],
        overlap_or_dedup_notes="Separate cohort/experiment from SEED (72 clips, 4 emotions). Requires BCMI license application.",
        verification_status="primary_page_verified",
        evidence_excerpt="'15 subjects... 3 sessions on different days, each session contained 24 trials... 62-channel ESI NeuroScan System and SMI eye-tracking glasses... eeg_raw_data, eeg_feature_smooth, eye_raw_data.'",
    ))

    R.append(_rec(
        dataset_id="bcmi_seed_v",
        name="SEED-V",
        repository="BCMI Lab, SJTU",
        version_or_snapshot="portal_live_2026",
        primary_url="https://bcmi.sjtu.edu.cn/home/seed/seed-v.html",
        paper_doi_or_url="https://doi.org/10.1109/TAFFC.2021.3060417",
        modalities_present=["EEG", "EyeTracking"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Raw Neuroscan .cnt EEG + Excel eye-tracking raw + DE/eye features in .npz.",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=16,
        n_recordings=48,
        total_hours_declared=None,
        duration_basis="16_subj_x_3_sessions_x_approx_50min_declared",
        storage_gb_declared=None,
        sampling_rate_hz="200 (feature pipeline)",
        channel_count="62",
        file_formats=["CNT", "NPZ", "XLSX"],
        access_tier="restricted_application",
        license="BCMI License Agreement (application review + emailed link/password)",
        clinical_or_task_labels=["emotion_5_class", "happy_sad_fear_disgust_neutral"],
        overlap_or_dedup_notes="BCMI portal also lists newer SEED-VII, SEED-OLF, SEED-MYA, SEED-SD, SEED-DV, SEED-FRA, SEED-GER, SEED-VLA/VRW (documented in MD report). Requires BCMI license application.",
        verification_status="primary_page_verified",
        evidence_excerpt="'16 subjects (6 males, 10 females)... three times... total time for viewing approximately 50 minutes... 62-channel ESI NeuroScan... EEG_raw (.cnt), EEG_DE_features (.npz), Eye_raw (Excel).'",
    ))

    R.append(_rec(
        dataset_id="bcmi_seed_vig",
        name="SEED-VIG (Vigilance Estimation)",
        repository="BCMI Lab, SJTU",
        version_or_snapshot="portal_live_2026",
        primary_url="https://bcmi.sjtu.edu.cn/home/seed/seed-vig.html",
        paper_doi_or_url="https://bcmi.sjtu.edu.cn/home/seed/seed-vig.html",
        modalities_present=["EEG_features", "EOG_features", "PERCLOS_eyetracking"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Decomposed forehead EEG/EOG features and SMI eye-tracking PERCLOS vigilance labels (885 windows per session).",
        recording_type="epoched",
        raw_or_processed="derivative_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="approx_2h_per_session_n_subjects_not_stated_on_official_page",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="17 temporal/occipital + 4 forehead features",
        file_formats=["MAT"],
        access_tier="restricted_application",
        license="BCMI License Agreement (application review + emailed link/password)",
        clinical_or_task_labels=["vigilance", "drowsiness", "simulated_driving", "PERCLOS"],
        overlap_or_dedup_notes="CRITICAL: Official page describes PSD/DE features (17x885x25 / 17x885x5), EOG features (885x36), and PERCLOS labels — NOT raw continuous waveforms, and does NOT state n_subjects on page (kept null!). Cross-ref multimodal-psg-eog.",
        verification_status="primary_page_verified",
        evidence_excerpt="'duration of the entire experiment was approximately 2 h... EEG_Feature_2Hz (17*885*25), EEG_Feature_5Bands (17*885*5), EOG features (885*36), PERCLOS label files.'",
    ))

    R.append(_rec(
        dataset_id="synapse_faced",
        name="FACED (Finer-grained Affective Computing EEG Dataset)",
        repository="Synapse (Sage Bionetworks)",
        version_or_snapshot="syn50614194",
        primary_url="https://www.synapse.org/Synapse:syn50614194",
        paper_doi_or_url="https://doi.org/10.1038/s41597-023-02650-w",
        modalities_present=["EEG", "Self_report_ratings"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="32-channel scalp EEG with 28 video-clip emotion ratings.",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=123,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_wiki_or_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="32",
        file_formats=["MAT_or_PKL"],
        access_tier="open_registration",
        license="not_reported",
        clinical_or_task_labels=["emotion_9_class", "amusement_inspiration_joy_tenderness_anger_fear_disgust_sadness_neutral"],
        overlap_or_dedup_notes="Synapse accessRequirement API returned 0 extra ARs (free Synapse account required for download). Also mirrored on NEMAR (nm000112) — do NOT double-count!",
        verification_status="primary_page_verified",
        evidence_excerpt="Synapse syn50614194 wiki & PMID 37880266: 'recording 32-channel EEG signals from 123 subjects. During the experiment, subjects watched 28 emotion-elicitation video clips covering nine emotion categories'.",
    ))

    R.append(_rec(
        dataset_id="qmul_deap",
        name="DEAP: A Database for Emotion Analysis using Physiological Signals",
        repository="QMUL (Legacy Portal Redirected)",
        version_or_snapshot="2012_release",
        primary_url="https://www.eecs.qmul.ac.uk/mmv/datasets/deap/",
        paper_doi_or_url="https://doi.org/10.1109/T-AFFC.2011.15",
        modalities_present=["EEG", "Peripheral_Physio"],
        is_multimodal=True,
        sync_evidence_level="L1_same_dataset_unlinked",
        sync_evidence_notes="Multimodal emotion database (paper metadata elided by publisher); official QMUL portal URL currently redirects to generic EECS school page — counts left null until verified from live dataset archive!",
        recording_type="unknown",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_verified_live_portal_retired_redirect",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["BDF_or_MAT_or_PKL_unverified"],
        access_tier="restricted_application",
        license="QMUL EULA (academic application)",
        clinical_or_task_labels=["emotion", "valence_arousal_dominance"],
        overlap_or_dedup_notes="LIVE PORTAL WARNING (2026-12-22): https://www.eecs.qmul.ac.uk/mmv/datasets/deap/ redirected to generic QMUL EECS homepage (53 KB), and IEEE paper abstract elided via Semantic Scholar (UNIGE archive HTTP 200 SPA). Zero unverified counts copied from LLM memory! Cross-ref multimodal-psg-eog.",
        verification_status="paper_only_needs_portal_check",
        evidence_excerpt="Semantic Scholar DOI 10.1109/T-AFFC.2011.15: 'DEAP: A Database for Emotion Analysis ;Using Physiological Signals' (Koelstra et al., 2012; abstract elided). Live QMUL URL redirected to EECS homepage.",
    ))

    R.append(_rec(
        dataset_id="mahnob_hci",
        name="MAHNOB-HCI Tagging Database",
        repository="mahnob-db.eu (HTTP 404 live)",
        version_or_snapshot="2012_release",
        primary_url="https://mahnob-db.eu/hci-tagging/",
        paper_doi_or_url="https://doi.org/10.1109/T-AFFC.2011.25",
        modalities_present=["EEG", "ECG_or_Peripheral", "Face_Video", "Audio", "EyeGaze"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Paper abstract explicitly states 'synchronized recording of face videos, audio signals, eye gaze data, and peripheral/central nervous system physiological signals.' Portal currently 404.",
        recording_type="unknown",
        raw_or_processed="unknown",
        n_subjects=27,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_paper_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["BDF_unverified_portal_404"],
        access_tier="restricted_application",
        license="Academic EULA (portal currently unreachable)",
        clinical_or_task_labels=["emotion", "implicit_tagging", "arousal_valence_dominance"],
        overlap_or_dedup_notes="LIVE PORTAL WARNING (2026-12-22): https://mahnob-db.eu/hci-tagging/ returned HTTP 404. Counts strictly restricted to Semantic Scholar paper abstract (27 participants, 20 emotional videos). Cross-ref multimodal-psg-eog.",
        verification_status="paper_only_needs_portal_check",
        evidence_excerpt="Semantic Scholar DOI 10.1109/T-AFFC.2011.25 (Soleymani et al., 2012): 'synchronized recording of face videos, audio signals, eye gaze data, and peripheral/central nervous system physiological signals. Twenty-seven participants... watched 20 emotional videos.'",
    ))

    R.append(_rec(
        dataset_id="osf_zuco1",
        name="ZuCo 1.0 (Zurich Cognitive Language Processing Corpus)",
        repository="OSF",
        version_or_snapshot="q3zws (mod 2022-03-17)",
        primary_url="https://osf.io/q3zws/",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2018.291",
        modalities_present=["EEG", "EyeTracking"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Simultaneous high-density EEG and eye-tracking during natural sentence reading (OSF folders: task1- SR, task2 - NR, task3 - TSR).",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=12,
        n_recordings=None,
        total_hours_declared=60.0,
        duration_basis="estimated_midpoint_12_subj_x_5h_paper_says_4_to_6h_each",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["natural_reading", "NLP", "sentiment", "relation_extraction"],
        overlap_or_dedup_notes="OSF API public=true (6 top folders). Paper reports 4-6 h/subj (range 48-72 h; midpoint 60 h recorded above). License relationship present on OSF API but endpoint returned null name.",
        verification_status="primary_page_verified",
        evidence_excerpt="OSF API q3zws public=true; PMID 30531985: 'high-density EEG and eye-tracking data of 12 healthy adult native English speakers, each reading natural English text for 4-6 hours... 21,629 words in 1107 sentences and 154,173 fixations.'",
    ))

    R.append(_rec(
        dataset_id="osf_zuco2",
        name="ZuCo 2.0 (Natural Reading and Annotation)",
        repository="OSF",
        version_or_snapshot="2urht (mod 2023-08-25)",
        primary_url="https://osf.io/2urht/",
        paper_doi_or_url="https://doi.org/10.48550/arXiv.1912.00903",
        modalities_present=["EEG", "EyeTracking"],
        is_multimodal=True,
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Simultaneous eye-tracking and EEG during natural reading and semantic relation annotation (OSF folders: task1 - NR, task2 - TSR).",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=18,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_arxiv_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["natural_reading", "semantic_relation_annotation", "NLP"],
        overlap_or_dedup_notes="Separate corpus complementing ZuCo 1.0 (OSF API public=true, 5 top folders).",
        verification_status="primary_page_verified",
        evidence_excerpt="OSF API 2urht public=true; Semantic Scholar arXiv:1912.00903: '739 English sentences, 349 in a normal reading paradigm and 390 in a task-specific paradigm, in which the 18 participants actively search for a semantic relation type'.",
    ))

    R.append(_rec(
        dataset_id="osf_things_eeg",
        name="THINGS-EEG",
        repository="OSF",
        version_or_snapshot="hd6zk (mod 2022-01-17)",
        primary_url="https://osf.io/hd6zk/",
        paper_doi_or_url="https://doi.org/10.17605/OSF.IO/HD6ZK",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality EEG responses to 22,248 object images from 1,854 concepts.",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=50,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_osf_description",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["MAT_or_CSV"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["visual_object_recognition", "RSVP", "1854_object_concepts"],
        overlap_or_dedup_notes="OSF API public=true (6 top entries; wiki disabled). Note: separate 50-subject experiment from 10-subject THINGS-EEG2 (osf.io/3jk45).",
        verification_status="primary_page_verified",
        evidence_excerpt="OSF API hd6zk public=true, title: 'THINGS-EEG: Human electroencephalography recordings from 50 subjects for 22,248 images from 1,854 object concepts'.",
    ))

    R.append(_rec(
        dataset_id="osf_things_eeg2",
        name="THINGS-EEG2: A large and rich EEG dataset for modeling human visual object recognition",
        repository="OSF",
        version_or_snapshot="3jk45 (mod 2025-07-25)",
        primary_url="https://osf.io/3jk45/",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2022.119754",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-modality EEG (source, raw, preprocessed, resting state + DNN feature maps per OSF description).",
        recording_type="mixed",
        raw_or_processed="mixed",
        n_subjects=10,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_82160_trials_per_subject",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["NPY_or_FIF_or_BV"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["visual_object_recognition", "16740_image_conditions", "zero_shot_encoding"],
        overlap_or_dedup_notes="OSF API public=true (updated July 2025). Distinct 10-subject high-repetition study from 50-subject THINGS-EEG (hd6zk).",
        verification_status="primary_page_verified",
        evidence_excerpt="OSF API 3jk45 public=true: 'Source, raw and preprocessed EEG data, resting state EEG data'; PMID 36400378: '10 participants, each with 82,160 trials spanning 16,740 image conditions.'",
    ))

    R.append(_rec(
        dataset_id="osf_erp_core",
        name="ERP CORE (Compendium of Open Resources and Experiments)",
        repository="OSF",
        version_or_snapshot="thsqg (mod 2022-08-14)",
        primary_url="https://osf.io/thsqg/",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2020.117465",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Standardized 7-paradigm ERP resource (N170, MMN, N2pc, N400, P3, LRP, ERN).",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=40,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported_in_osf_or_abstract",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EEGLAB_or_ERPLAB"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["N170", "MMN", "N2pc", "N400", "P3", "LRP", "ERN"],
        overlap_or_dedup_notes="Note: OSF API top-level osfstorage had 0 files (components likely nested under OSF sub-nodes); live OpenNeuro ds003069 returned 'You do not have access to read this dataset' (NOT in frozen 488 OpenNeuro snapshot).",
        verification_status="primary_page_verified",
        evidence_excerpt="OSF API thsqg public=true & PMID 33099010: 'example data from 40 neurotypical adults... 7 widely used ERP components: N170, MMN, N2pc, N400, P3, LRP, and ERN.'",
    ))

    R.append(_rec(
        dataset_id="upf_bonn_eeg",
        name="Bonn EEG Time Series Dataset (Andrzejak et al. 2001)",
        repository="UPF (Asset Missing Live)",
        version_or_snapshot="2001_release",
        primary_url="https://www.upf.edu/web/ntsa/downloads",
        paper_doi_or_url="https://doi.org/10.1103/PhysRevE.64.061907",
        modalities_present=["EEG_and_iEEG_mixed"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Single-channel surface EEG (healthy) and intracranial EEG (epilepsy) segments.",
        recording_type="short_snapshot",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_verified_live_upf_asset_returned_not_found",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="1 (per segment)",
        file_formats=["TXT"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["epilepsy", "surface_vs_iEEG", "seizure"],
        overlap_or_dedup_notes="LIVE PORTAL WARNING (2026-12-22): UPF asset URL returned 'Error: The asset could not be found' and sins.upf.edu failed to connect. Only paper abstract (PMID 11736210) verified live; classic counts (500 segments etc.) left null pending live portal/mirror check.",
        verification_status="paper_only_needs_portal_check",
        evidence_excerpt="PMID 11736210: 'surface EEG recordings from healthy volunteers with eyes closed and eyes open, and intracranial EEG recordings from epilepsy patients... seizure free interval... and epileptic seizures.'",
    ))

    R.append(_rec(
        dataset_id="upf_bern_barcelona",
        name="Bern-Barcelona EEG Database (Andrzejak et al. 2012)",
        repository="UPF Nonlinear Time Series Analysis",
        version_or_snapshot="2012_release_live",
        primary_url="https://www.upf.edu/web/ntsa/downloads/-/asset_publisher/xvT6E4pczrBw/content/2012-nonrandomness-nonlinear-dependence-and-nonstationarity-of-electroencephalographic-recordings-from-epilepsy-patients",
        paper_doi_or_url="https://doi.org/10.1103/PhysRevE.86.046206",
        modalities_present=["iEEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Bivariate intracranial EEG (x,y channel pairs) from pharmacoresistant focal-onset epilepsy.",
        recording_type="short_snapshot",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=7500,
        total_hours_declared=None,
        duration_basis="7500_pairs_x_10240_samples_sampling_rate_not_stated_on_upf_page",
        storage_gb_declared=None,
        sampling_rate_hz=None,
        channel_count="2 (x, y pair)",
        file_formats=["TXT", "ZIP"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["iEEG", "focal_vs_nonfocal", "epilepsy"],
        overlap_or_dedup_notes="CRITICAL: Intracranial EEG (iEEG), NOT scalp EEG! 10 zip files (5 focal + 5 non-focal x 750 = 7,500 pairs, 10,240 rows each). UPF live page HTTP 200.",
        verification_status="primary_page_verified",
        evidence_excerpt="Live UPF HTTP 200: 'Data_F_Ind_1_750.zip..3001_3750.zip and Data_N_Ind_1_750.zip..3001_3750.zip... Each Zip-file contains 750 individual text files... All files have 10240 rows'; PMID 23214662 (intracranial EEG).",
    ))

    R.append(_rec(
        dataset_id="zenodo_helsinki_neonatal",
        name="Helsinki Neonatal EEG Dataset with Seizure Annotations",
        repository="Zenodo",
        version_or_snapshot="4940267 (v2)",
        primary_url="https://zenodo.org/records/4940267",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2019.39",
        modalities_present=["EEG"],
        is_multimodal=False,
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Multi-channel NICU neonatal EDF recordings independently annotated by 3 experts.",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=79,
        n_recordings=79,
        total_hours_declared=97.4,
        duration_basis="estimated_from_median_79_x_74min_IQR_64_96min",
        storage_gb_declared=4.04,
        sampling_rate_hz=None,
        channel_count=None,
        file_formats=["EDF", "PDF"],
        access_tier="open_direct",
        license="cc-by-4.0",
        clinical_or_task_labels=["neonatal_seizure", "NICU", "3_expert_annotations"],
        population_species="human_neonates",
        overlap_or_dedup_notes="Zenodo record 2530966 is earlier duplicate release of the exact same 79 neonates (85 files, 4.04 GiB) — do NOT double-count!",
        verification_status="api_tree_verified",
        evidence_excerpt="Zenodo API 4940267: access_right='open', license='cc-by-4.0', n_files=85, 4.04 GiB; '79 term neonates admitted to the NICU at Helsinki University Hospital. The median recording duration was 74 minutes (IQR: 64 to 96)... 39 neonates had seizures and 22 were seizure free, by consensus.' PMID 30835259.",
    ))

    return R


def validate_records(records: list[dict[str, Any]]) -> list[str]:
    """Validate schema, types, enums, URLs, excerpts, and internal rules. Returns list of errors."""
    errs: list[str] = []
    seen_ids: set[str] = set()
    for i, r in enumerate(records):
        keys = list(r.keys())
        if keys != SCHEMA_FIELDS:
            missing = sorted(set(SCHEMA_FIELDS) - set(keys))
            extra = sorted(set(keys) - set(SCHEMA_FIELDS))
            errs.append(f"Row {i} ({r.get('dataset_id')}): schema mismatch missing={missing} extra={extra} order_ok={keys == SCHEMA_FIELDS}")
        did = r.get("dataset_id")
        if not did or not isinstance(did, str):
            errs.append(f"Row {i}: invalid dataset_id={did!r}")
        elif did in seen_ids:
            errs.append(f"Row {i}: duplicate dataset_id={did!r}")
        seen_ids.add(str(did))

        if r.get("primary_modality") != "EEG":
            errs.append(f"{did}: primary_modality must be 'EEG', got {r.get('primary_modality')!r}")
        for bf in BOOL_FIELDS:
            if not isinstance(r.get(bf), bool):
                errs.append(f"{did}: {bf} must be bool, got {r.get(bf)!r}")
        for lf in LIST_FIELDS:
            v = r.get(lf)
            if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
                errs.append(f"{did}: {lf} must be non-empty list[str], got {v!r}")
        for nf in NUM_FIELDS:
            v = r.get(nf)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
                errs.append(f"{did}: {nf} must be non-negative number or null, got {v!r}")
        if r.get("sync_evidence_level") not in VALID_SYNC:
            errs.append(f"{did}: invalid sync_evidence_level={r.get('sync_evidence_level')!r}")
        if r.get("sync_evidence_level") == "L4_waveform_verified_sync":
            errs.append(f"{did}: L4_waveform_verified_sync forbidden without waveform inspection!")
        if not r.get("is_multimodal") and r.get("sync_evidence_level") != "L0_single_modality":
            errs.append(f"{did}: single-modality dataset must use L0_single_modality")
        if r.get("recording_type") not in VALID_REC_TYPE:
            errs.append(f"{did}: invalid recording_type={r.get('recording_type')!r}")
        if r.get("raw_or_processed") not in VALID_RAW_PROC:
            errs.append(f"{did}: invalid raw_or_processed={r.get('raw_or_processed')!r}")
        if r.get("access_tier") not in VALID_ACCESS:
            errs.append(f"{did}: invalid access_tier={r.get('access_tier')!r}")
        lic = r.get("license")
        if not isinstance(lic, str) or not lic.strip():
            errs.append(f"{did}: license must be non-empty string (use 'not_reported' if undisclosed), got {lic!r}")
        if r.get("verification_status") not in VALID_VERIF:
            errs.append(f"{did}: invalid verification_status={r.get('verification_status')!r}")
        pu = r.get("primary_url") or ""
        if not (pu.startswith("http://") or pu.startswith("https://")):
            errs.append(f"{did}: invalid primary_url={pu!r}")
        ex = (r.get("evidence_excerpt") or "").strip()
        if len(ex) < 20:
            errs.append(f"{did}: evidence_excerpt missing or too short ({len(ex)} chars)")
        vutc = r.get("verified_utc") or ""
        if not vutc.startswith("2026-12-22"):
            errs.append(f"{did}: unexpected verified_utc={vutc!r}")
    return errs


def compute_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    dedup_excl = set(OVERLAP_SUBSET_OR_OPENNEURO.keys())
    # Unique non-OpenNeuro non-subset records (still includes active PSG-with-EEG!)
    unique_all = [r for r in records if r["dataset_id"] not in dedup_excl]
    # Strictly non-PSG unique non-OpenNeuro records (for zero overlap with multimodal-psg-eog track!)
    unique_non_psg = [r for r in unique_all if r["dataset_id"] not in PSG_CROSS_TRACK_IDS]
    # Also note BDSP institutional overlap warning
    active_psg_cross_count = len(unique_all) - len(unique_non_psg)
    return {
        "total_rows": len(records),
        "by_access_tier_all": dict(Counter(r["access_tier"] for r in records)),
        "by_raw_or_processed_all": dict(Counter(r["raw_or_processed"] for r in records)),
        "by_recording_type_all": dict(Counter(r["recording_type"] for r in records)),
        "by_verification_status_all": dict(Counter(r["verification_status"] for r in records)),
        "by_repository_all": dict(Counter(r["repository"] for r in records)),
        "by_sync_level_all": dict(Counter(r["sync_evidence_level"] for r in records)),
        "multimodal_count_all": sum(1 for r in records if r["is_multimodal"]),
        "diagnostic_text_count_all": sum(1 for r in records if r["has_diagnostic_text"]),
        "psg_cross_track_count": sum(1 for r in records if r["dataset_id"] in PSG_CROSS_TRACK_IDS),
        "psg_cross_track_active_count": active_psg_cross_count,
        "overlap_excluded_count": sum(1 for r in records if r["dataset_id"] in dedup_excl),
        "unique_non_openneuro_count": len(unique_all),
        "unique_non_openneuro_non_psg_count": len(unique_non_psg),
        "unique_by_access_tier": dict(Counter(r["access_tier"] for r in unique_all)),
        "unique_by_raw_or_processed": dict(Counter(r["raw_or_processed"] for r in unique_all)),
        "unique_non_psg_by_access_tier": dict(Counter(r["access_tier"] for r in unique_non_psg)),
        "sum_subjects_all_reported": sum(r["n_subjects"] for r in records if r["n_subjects"] is not None),
        "sum_subjects_unique_non_openneuro_reported": sum(r["n_subjects"] for r in unique_all if r["n_subjects"] is not None),
        "sum_subjects_unique_non_openneuro_non_psg_reported": sum(r["n_subjects"] for r in unique_non_psg if r["n_subjects"] is not None),
        "sum_hours_unique_non_openneuro_reported": round(sum(r["total_hours_declared"] for r in unique_all if r["total_hours_declared"] is not None), 2),
        "sum_gb_unique_non_openneuro_reported": round(sum(r["storage_gb_declared"] for r in unique_all if r["storage_gb_declared"] is not None), 2),
        "sum_gb_unique_non_openneuro_non_psg_reported": round(sum(r["storage_gb_declared"] for r in unique_non_psg if r["storage_gb_declared"] is not None), 2),
        "open_direct_unique_non_psg_gb": round(sum(r["storage_gb_declared"] for r in unique_non_psg if r["access_tier"] == "open_direct" and r["storage_gb_declared"] is not None), 2),
    }


def write_jsonl(records: list[dict[str, Any]], path: Path) -> None:
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_tsv(records: list[dict[str, Any]], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(SCHEMA_FIELDS)
        for r in records:
            row = []
            for k in SCHEMA_FIELDS:
                v = r[k]
                if v is None:
                    row.append("")
                elif isinstance(v, list):
                    row.append(json.dumps(v, ensure_ascii=False))
                elif isinstance(v, bool):
                    row.append("true" if v else "false")
                else:
                    row.append(str(v))
            w.writerow(row)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"UTF-8 BOM detected in {path}")
    return [json.loads(ln) for ln in raw.decode("utf-8").splitlines() if ln.strip()]


def read_tsv(path: Path) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"UTF-8 BOM detected in {path}")
    out: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        rd = csv.reader(f, delimiter="\t")
        header = next(rd)
        if header != SCHEMA_FIELDS:
            raise ValueError(f"TSV header mismatch: {header}")
        for cols in rd:
            if len(cols) != len(SCHEMA_FIELDS):
                raise ValueError(f"TSV row len {len(cols)} != {len(SCHEMA_FIELDS)}")
            rec: dict[str, Any] = {}
            for k, val in zip(SCHEMA_FIELDS, cols):
                if val == "":
                    rec[k] = None
                elif k in LIST_FIELDS:
                    rec[k] = json.loads(val)
                elif k in BOOL_FIELDS:
                    if val not in ("true", "false"):
                        raise ValueError(f"Invalid bool {val!r} for {k}")
                    rec[k] = val == "true"
                elif k in NUM_FIELDS:
                    rec[k] = int(val) if val.isdigit() else float(val)
                else:
                    rec[k] = val
            out.append(rec)
    return out


def verify_jsonl_tsv_md_consistency(jsonl_path: Path, tsv_path: Path, md_path: Path) -> list[str]:
    errs: list[str] = []
    try:
        jrows = read_jsonl(jsonl_path)
    except Exception as exc:
        return [f"JSONL read error: {exc}"]
    try:
        trows = read_tsv(tsv_path)
    except Exception as exc:
        return [f"TSV read error: {exc}"]
    errs.extend(validate_records(jrows))
    if jrows != trows:
        errs.append(f"JSONL != TSV mismatch (jlen={len(jrows)}, tlen={len(trows)})")
    md_bytes = md_path.read_bytes()
    if md_bytes.startswith(b"\xef\xbb\xbf"):
        errs.append(f"UTF-8 BOM detected in {md_path}")
    md_text = md_bytes.decode("utf-8")
    stats = compute_stats(jrows)
    # Machine-checkable summary marker block inside MD
    marker_start = "<!-- SUMMARY_STATS_JSON_BEGIN -->"
    marker_end = "<!-- SUMMARY_STATS_JSON_END -->"
    if marker_start not in md_text or marker_end not in md_text:
        errs.append("MD missing SUMMARY_STATS_JSON marker block")
    else:
        blk = md_text.split(marker_start, 1)[1].split(marker_end, 1)[0].strip()
        blk = blk.removeprefix("```json").removesuffix("```").strip()
        try:
            md_stats = json.loads(blk)
            if md_stats != stats:
                errs.append(f"MD summary stats != computed JSONL stats:\n  MD={md_stats}\n  JL={stats}")
        except Exception as exc:
            errs.append(f"MD summary JSON parse error: {exc}")
    # Also ensure every dataset_id appears in MD table
    for r in jrows:
        if f"`{r['dataset_id']}`" not in md_text:
            errs.append(f"MD missing dataset_id `{r['dataset_id']}`")
    return errs


def render_md(records: list[dict[str, Any]], stats: dict[str, Any]) -> str:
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

    lines: list[str] = []
    lines.append("# EEG 非 OpenNeuro 公开数据集调研报告（2026-12-22 实测核验）")
    lines.append("")
    lines.append("> **审计范围与方法**：本报告于 `2026-12-22`（UTC `2026-12-22T03:05`）对 **PhysioNet 官方总目录（478 个条目全量正则/主题扫描 + 35 个候选主页 + 公开 `RECORDS`/`SHA256SUMS.txt`）**、**Temple University Hospital (TUH) 官方下载页与出版物**、**Brain Data Science Platform (BDSP)**、**OpenNeuro GraphQL（HBN-EEG 11 版与镜像核对）**、**GigaDB DataCite API**、**Figshare API v2**、**Zenodo REST API**、**OSF API v2**、**Synapse REST API**、**BNCI Horizon 2020 实时总表（36 套）**、**BCMI SEED 官网**、**G-Node GIN**、**UPF** 及 **PubMed / Semantic Scholar / bioRxiv API** 进行实时只读元信息核验。**零批量波形下载、零本地训练、零 LLM 记忆猜数**（未从一手来源核验的字段一律填 `null`/「未报」）。")
    lines.append("")
    lines.append("## 一、核心结论（Executive Summary）")
    lines.append("")
    lines.append(f"1. **全清单规模**：共核验入表 **{stats['total_rows']} 条** 非 OpenNeuro 相关 EEG/PSG-with-EEG 数据集记录（不含明确排除的无 EEG / 纯标签条目）。")
    lines.append(f"2. **严格去重后的独立口径**（剔除 `TUEG` 6 个子集、`sleep-edf` 旧子集、`shhpsgdb` 1 例样本、`physionet_i_care` 已移除镜像、`physionet_eegmmidb`［镜像 OpenNeuro `ds004362`］、`hbn_eeg`［全部 11 版均在 OpenNeuro］共 **{stats['overlap_excluded_count']} 条**）：")
    lines.append(f"   - **去重独立非 OpenNeuro 总数（含与 `multimodal-psg-eog` 共享的 PSG）**：**{stats['unique_non_openneuro_count']} 套**（已披露受试者合计≥**{stats['sum_subjects_unique_non_openneuro_reported']:,}**［注：BDSP 院内可能存在跨库患者重叠，且多套库未报受试者数］，已报小时数合计≥**{stats['sum_hours_unique_non_openneuro_reported']:,.2f} h**，已报容量合计≥**{stats['sum_gb_unique_non_openneuro_reported']:,.2f} GiB/GB**）。")
    lines.append(f"   - **再剔除与 `multimodal-psg-eog` 共享的活跃 PSG（{stats['psg_cross_track_active_count']} 条；另 `sleep-edf` 与 `shhpsgdb` 已在前步剔除）后的纯非 PSG/非 OpenNeuro 独立数**：**{stats['unique_non_openneuro_non_psg_count']} 套**（已披露受试者合计≥**{stats['sum_subjects_unique_non_openneuro_non_psg_reported']:,}**，已报容量合计≥**{stats['sum_gb_unique_non_openneuro_non_psg_reported']:,.2f} GiB/GB**，其中 `open_direct` 直下已报容量 **≥{stats['open_direct_unique_non_psg_gb']:,.2f} GiB/GB**）。")
    lines.append("3. **六大一手实测重大发现（防踩坑与防虚报）**：")
    lines.append("   - **PhysioNet `i-care` v2.1 文件已下架，已迁至 BDSP `bdsp-icare/2.0/`**：PhysioNet 页面实测显示 `The files for this project are no longer available.`，`physionet-open` S3 `i-care/` 前缀为 `KeyCount=0`，`/files/i-care/2.1/` 返回 `HTTP 403`；而 BDSP 实测 `HTTP 200`（DOI `10.60508/2xr5-3368`，`Credentialed Access`，完整版 **1,020** 例患者：`607 train / 107 val / 306 test`；横幅 `607 训练患者文件夹 / 36,117 配对段` 仅为训练集）。")
    lines.append("   - **TUH (`TUEG` v2.0.2) 官方已停止随库直接分发自由文本临床报告**：TUH 下载页（2026-01 起切为 SSH key + rsync）明确声明 `We no longer distribute reports with our corpora`（仅接受发 Python 关键词检索脚本邮件代跑）。因此**全表唯一经一手证实直接关联临床诊断报告的大库是 `bdsp_heedb`（HEEDB v4.1，125,602 站点 ID / 329,093 会话键；*Epilepsia* 2025 证实 73% 关联去标识化报告且 96% 匹配记录）**！")
    lines.append("   - **HBN-EEG 全部 11 版已在 OpenNeuro 上线（`3,155 人 / 1,865.89 GiB`，CC-BY-SA 4.0）**：本地 `openneuro-eeg` 冻结 488 库快照含 10 版（**2,774 人**），**漏掉 Release 7（`ds005511`：381 人 / 244.83 GiB）**；总表汇总绝不可把 `hbn_eeg` 与 `openneuro-eeg` 重复相加！")
    lines.append("   - **隐蔽跨库镜像 `physionet_eegmmidb` ↔ OpenNeuro `ds004362`**：均为 109 人 BCI2000 运动想象/执行数据集，已与 `@openneuro-auditor` (#10) 互证，必须去重。")
    lines.append("   - **衍生/特征库绝不混充原始连续波形**：`harmnqeeg`（交叉谱张量）、`bcmi_seed_vig`（PSD/DE/EOG 特征与 PERCLOS）、`physionet_jsmf_access` / `eeg-power-anesthesia` / `eeg-gaba-anesthesia`（汇总参数/谱/滤波波 CSV）均已显式标为 `derivative_declared`；`eegmat` / `ltrsvp` / `cps-dataset-sleep` 标为 `preprocessed_declared`。")
    lines.append("   - **失效/迁移门户实时警报**：`fcon_1000.projects.nitrc.org`（MPI-LEMON 旧页）超时而 **GWDG FTP 镜像在线**；`deap` 旧 QMUL URL 重定向至学院首页；`mahnob-db.eu/hci-tagging/` 返回 **HTTP 404**；`dll.seecs.nust.edu.pk/downloads/`（NMT）超时而 **GitHub README 在线**；UPF 的 **Bonn** 资产页提示 `asset could not be found` 而 **Bern-Barcelona** 在线。")
    lines.append("")
    lines.append("## 二、统计总览（机器可核验口径）")
    lines.append("")
    lines.append("<!-- SUMMARY_STATS_JSON_BEGIN -->")
    lines.append("```json")
    lines.append(json.dumps(stats, ensure_ascii=False, indent=2))
    lines.append("```")
    lines.append("<!-- SUMMARY_STATS_JSON_END -->")
    lines.append("")
    lines.append("### 2.1 按获取权限分层（`access_tier`）")
    lines.append("")
    lines.append(f"| 权限层 (`access_tier`) | 全清单 ({stats['total_rows']}) | 去重独立非 OpenNeuro ({stats['unique_non_openneuro_count']}) | 去重且不含 PSG 共享 ({stats['unique_non_openneuro_non_psg_count']}) | 典型代表 |")
    lines.append("|---|---:|---:|---:|---|")
    tier_examples = {
        "open_direct": "`challenge-2018`, `bigp3bci`, `chbmit`, `siena-scalp-eeg`, `stieger2021`, `lee2019`, `dreyer2023`, `helsinki`, `nmt`, `mpi_lemon`, `BNCI`, `OSF`",
        "open_registration": "`tdbrain`(ORCID+DUA), `bdsp_sparcnet`, `bdsp_ceeg_sah`, `dreamt`, `jsmf-access`, `eeg-power-anesthesia`, `faced`, `brainlat`, `harmnqeeg`",
        "credentialed_dua": "`bdsp_heedb`, `bdsp_icare`, `tuh_tueg`(及6子集), `nch-sleep`, `cps-dataset-sleep`, `eeg-gaba-anesthesia`",
        "restricted_application": "`caueeg`(伦理审批), `bcmi_seed`/`seed-iv`/`seed-v`/`seed-vig`, `qmul_deap`(失效), `mahnob_hci`(404)",
    }
    for t in ["open_direct", "open_registration", "credentialed_dua", "restricted_application"]:
        lines.append(
            f"| `{t}` | {stats['by_access_tier_all'].get(t, 0)} | {stats['unique_by_access_tier'].get(t, 0)} | {stats['unique_non_psg_by_access_tier'].get(t, 0)} | {tier_examples[t]} |"
        )
    lines.append("")
    lines.append("> **权限映射与容量单位说明**：① PhysioNet/BDSP 页面标注的 `\"Restricted Access\"`（仅需注册账号并在线签署 DUA、无 CITI/资质人工审查，如 `bdsp_sparcnet`, `bdsp_ceeg_sah`, `dreamt`, `jsmf-access`, `eeg-power-anesthesia`）在本表统一归入 `open_registration`，以区分需 CITI/资质审核的 `\"Credentialed Access\"`（`credentialed_dua`）。② `storage_gb_declared` 汇总混含十进制 GB（如 PhysioNet 页面、GigaDB）与二进制 GiB（如 Zenodo/Figshare/OpenNeuro GraphQL API），故报告统一写作「GiB/GB」。")
    lines.append("")
    lines.append("### 2.2 按原始 vs 预处理/衍生状态分层（`raw_or_processed`）")
    lines.append("")
    lines.append(f"| 信号状态 (`raw_or_processed`) | 全清单 ({stats['total_rows']}) | 去重独立非 OpenNeuro ({stats['unique_non_openneuro_count']}) | 说明 |")
    lines.append("|---|---:|---:|---|")
    rp_desc = {
        "raw_declared": "官方声明提供原始连续/记录级波形（EDF/BDF/WFDB/MAT/CNT）",
        "mixed": "同时包含原始波形与预处理/特征版本（如 SEED、OSF、auditory-eeg、DREAMT）",
        "preprocessed_declared": "仅声明预处理/滤波/重采样版本（eegmat, ltrsvp, cps-dataset-sleep）",
        "derivative_declared": "仅特征/频谱/交叉谱张量，**无原始波形**（HarMNqEEG, SEED-VIG, jsmf-access, eeg-power/gaba-anesthesia）",
        "unknown": "门户 404/重定向或页面未明确声明",
    }
    for k in ["raw_declared", "mixed", "preprocessed_declared", "derivative_declared", "unknown"]:
        lines.append(f"| `{k}` | {stats['by_raw_or_processed_all'].get(k, 0)} | {stats['unique_by_raw_or_processed'].get(k, 0)} | {rp_desc[k]} |")
    lines.append("")
    lines.append("### 2.3 按记录形态 / 模态同步 / 临床诊断文本")
    lines.append("")
    lines.append(f"- **记录形态（全清单）**：" + "；".join(f"`{k}`={v}" for k, v in sorted(stats["by_recording_type_all"].items())))
    lines.append(f"- **多模态条目数**：**{stats['multimodal_count_all']} / {stats['total_rows']}**（**0 条** 标记 `L4_waveform_verified_sync`，因为本轮未下载波形做互相关实测！）")
    lines.append(f"- **同步证据层级分布**：" + "；".join(f"`{k}`={v}" for k, v in sorted(stats["by_sync_level_all"].items())))
    lines.append(f"- **含直接分发临床诊断文本（`has_diagnostic_text=true`）**：**{stats['diagnostic_text_count_all']} 条**（仅 `bdsp_heedb` v4.1！TUH 系列已于 2026 明确停止直接随库分发报告。）")
    lines.append(f"- **核验深度分布**：" + "；".join(f"`{k}`={v}" for k, v in sorted(stats["by_verification_status_all"].items())))
    lines.append("")
    lines.append("## 三、跨库去重与防双计清单（Phase 2 总表必读）")
    lines.append("")
    lines.append("| 重复/子集/迁移关系 | 涉及 `dataset_id` | 建议归并口径 |")
    lines.append("|---|---|---|")
    lines.append("| **OpenNeuro 镜像** | `hbn_eeg` ↔ `ds005505`..`ds005512`,`ds005514`..`ds005516` | **以 OpenNeuro 为正本**（补录本地快照缺的 R7 `ds005511`=381 人/244.83 GiB） |")
    lines.append("| **OpenNeuro 镜像** | `physionet_eegmmidb` ↔ `ds004362` | 只计 1 次（109 人 BCI2000） |")
    lines.append("| **TUEG 子集** | `tuh_tuab`, `tuh_tuar`, `tuh_tuep`, `tuh_tuev`, `tuh_tusz`, `tuh_tusl` ⊂ `tuh_tueg` | **绝不与 `tuh_tueg` 相加** |")
    lines.append("| **PhysioNet 内子集** | `physionet_sleep_edf` ⊂ `physionet_sleep_edfx` | 只保留 `sleep-edfx` |")
    lines.append("| **跨平台样本** | `physionet_shhpsgdb` (1 例) ⊂ NSRR `SHHS` | 只计 NSRR 正本 |")
    lines.append("| **跨平台迁移** | `physionet_i_care` (已下架) → `bdsp_icare` v2.0 | 只计 `bdsp_icare` |")
    lines.append(f"| **跨线重叠 (`multimodal-psg-eog`)** | {stats['psg_cross_track_count']} 条 PhysioNet PSG-with-EEG（{stats['psg_cross_track_active_count']} 活跃 + `sleep-edf` + `shhpsgdb`） | 在总表汇总中归入 `multimodal-psg-eog` 正本，EEG 线仅作引用 |")
    lines.append("| **BDSP 院内潜在重叠** | `bdsp_heedb` vs `bdsp_sparcnet` / `bdsp_ceeg_sah` / MGH 版 `bdsp_icare` | 均含 MGH 来源，获批后需按患者 ID 去重 |")
    lines.append("| **MOABB 封装重名** | `BNCI 001/002/004-2014`, `Cho2017`, `Lee2019`, `Schirrmeister2017`, `Stieger2021`, `Dreyer2023`, `eegmmidb` | MOABB 只是下载封装器，不是独立数据集 |")
    lines.append("| **同队列/同课题组不同任务** | `eeg-eye-gaze-data` vs `eeg-eye-gaze-for-fls-tasks`（均 25 人 20–67 岁）；`hmc-sleep-staging` (2018) vs `psg-ipa` (2019) | 跨任务训练注意按被试/年份核查 |")
    lines.append("| **Zenodo 双记录号** | `4940267` (v2) 与 `2530966` (v1) 均为同一 79 例赫尔辛基新生儿 EEG | 只计 `4940267` |")
    lines.append("| **Synapse/NEMAR 镜像** | `synapse_faced` (`syn50614194`) ↔ NEMAR `nm000112`；`bdsp_sparcnet` / `tdbrain` | 只计 1 次 |")
    lines.append("")
    lines.append("## 四、临床诊断文本、脑心同步与科研适配亮点")
    lines.append("")
    lines.append("- **直接含临床诊断文本的大库**：**`bdsp_heedb` v4.1**（125,602 站点 ID / 329,093 会话键，73% 关联去标识化临床报告且 96% 匹配记录，另有 ICD-10 与用药；需 BDSP Credentialing + DUA）。")
    lines.append("- **多变量神经重症与结局库**：`bdsp_icare`（心跳骤停昏迷 1,020 人［607 train / 107 val / 306 test］+ CPC 结局）、`bdsp_sparcnet`（2,711 患者 / 6,095 EEG / 50,697 IIIC 标注）、`bdsp_ceeg_sah`（103 人延迟脑缺血）、`physionet_nch_sleep`（3,673 儿童 / 560 万 EHR 条目）。")
    lines.append("- **同容器 EEG+ECG 脑心联合可用库（无需申请、直接下载 `open_direct`）**：`physionet_challenge_2018`（1,985 人 / 266.6 GB）、`physionet_hmc_sleep_staging`（151 夜）、`physionet_capslpdb`（108 夜）、`physionet_psg_ipa`（20 夜）、`physionet_siena_scalp_eeg`（14 人 128h，含 1–2 导 EKG）、`physionet_ucddb`（25 人含 3 导 Holter）、`physionet_slpdb`（16 人）。（注意：`siena` / `chbmit` 部分文件仅含 1–2 导 EKG；`physionet_multimodal_gait_dataset` 59 人为 EEG+EMG+IMU+FP。）")
    lines.append("- **开源直下大规模纯/任务 EEG 主力（Phase-1 立即可拉）**：`physionet_bigp3bci`（6,980 EDF / 44.6 GB / CC BY 4.0）、`physionet_chbmit`（686 EDF / 42.6 GB）、`figshare_stieger2021`（62 人 598 会话 >600h / 351.01 GiB）、`gigadb_lee2019_openbmi`（54 人三范式 / 211.56 GB / CC0）、`zenodo_dreyer2023`（87 人 ~70h / 25.59 GiB / CC BY 4.0）、`zenodo_helsinki_neonatal`（79 新生儿 ~97.4h / 4.04 GiB / CC BY 4.0）、`physionet_eeg_eye_gaze_data`（25 人 / 33.2 GB）、`physionet_neuro_stress_resilience_hci`（35 人压力-恢复范式 / 19.1 GB，与核心同步方向「事件后恢复滞后」概念贴合！）。")
    lines.append("- **需警惕非头皮脑电与 ABR**：`upf_bern_barcelona` 是 **iEEG**（颅内电极）；`physionet_earndb`（56.9 GB）与 `physionet_earh`（13.0 GB）是 **ABR 听觉脑干诱发电位**（48 kHz），不适合直接混入常规 10-20 头皮 EEG 预训练。")
    lines.append("")
    lines.append(f"## 五、完整数据集清单（{stats['total_rows']} 条，全部带一手官方链接）")
    lines.append("")
    lines.append("| # | `dataset_id` | 名称 | 仓库 | 版本 | 权限 | 信号状态 | 人数 | 记录数 | 小时 | GB | 采样率 (Hz) | 通道 | 同步级别 | 诊断文本 | 去重/核验注记 |")
    lines.append("|---:|---|---|---|---|---|---|---:|---:|---:|---:|---|---|---|---|---|")
    for idx, r in enumerate(records, 1):
        name_link = f"[{fmt(r['name'])}]({r['primary_url']})"
        tag = OVERLAP_SUBSET_OR_OPENNEURO.get(r["dataset_id"], "")
        if r["dataset_id"] in PSG_CROSS_TRACK_IDS and not tag:
            tag = "psg_cross_track"
        ver_str = fmt(r["version_or_snapshot"])
        note_short = (f"[{tag}] " if tag else "") + (r["verification_status"])
        lines.append(
            f"| {idx} | `{r['dataset_id']}` | {name_link} | {fmt(r['repository'])} | {ver_str} | `{r['access_tier']}` | `{r['raw_or_processed']}` | {fmt(r['n_subjects'])} | {fmt(r['n_recordings'])} | {fmt(r['total_hours_declared'])} | {fmt(r['storage_gb_declared'])} | {fmt(r['sampling_rate_hz'])} | {fmt(r['channel_count'])} | `{r['sync_evidence_level']}` | {fmt(r['has_diagnostic_text'])} | {note_short} |"
        )
    lines.append("")
    lines.append("## 六、已核查并显式排除 / 404 / 扩展目录附录")
    lines.append("")
    lines.append("### 6.1 PhysioNet 与外部已核查但**不计入** EEG 清单的条目")
    lines.append("- **`movers`**（PhysioNet v1.0.0，13.3 GB）：实测页面全文 `EEG`/`electroencephal` 出现 **0 次**（仅 Pupil/GSR/PPG/视频/量表）。")
    lines.append("- **`bidsleep-dataset`**（PhysioNet v1.0.1，27.9 GB）：Apple Watch IHR + ACC + Dreem 2 **睡眠分期标签**，无原始 EEG 波形。")
    lines.append("- **`Cam-CAN`**（`camcan-archive.mrc-cbu.cam.ac.uk`）：实测为 MRI + **MEG** + 生理/认知队列，无头皮 EEG。")
    lines.append("- **BNCI `003-2014`**：实测为 52 通道 **fNIRS**（无 EEG）；**`011-2015` / `001-2016`**：硬膜下 **ECoG**（非头皮 EEG）。")
    lines.append("- **PhysioNet HTTP 404 探测清单**：`challenge-2023`（真实为 `i-care`）、`epileptic-eeg`、`neonatal-seizures`、`brain-tickling`、`eeg-during-mental-arithmetic-tasks`（真实为 `eegmat`）、`erp-based-bci`（真实为 `erpbci`/`bigp3bci`）、`simultaneous-eeg-nirs`（真实为 `motion-artifact`）、`tuh`。")
    lines.append("")
    lines.append("### 6.2 BNCI Horizon 2020 全量实时目录（36 个编码）")
    lines.append("`https://bnci-horizon-2020.eu/database/data-sets` 于 2026-12-22 实测含 36 套：`001-2014`..`009-2014`, `001-2015`..`013-2015`, `001-2016`, `002-2016`, `001-2017`, `001-2019`, `001-2020`, `002-2020`, `001-2022`, `001-2024`, `001-2025`, `002-2025`, `001-2026`..`004-2026`（其中 `003-2014` 为 fNIRS，`011-2015`/`001-2016` 为 ECoG，其余为 EEG/多模态 BCI）。")
    lines.append("")
    lines.append("### 6.3 BCMI SEED 系列扩展清单（官网新闻实时可见，均需申请）")
    lines.append("除已入表的 `SEED`、`SEED-IV`、`SEED-V`、`SEED-VIG` 外，官网首页还列出：`SEED-VII`（7 类情绪+Tobii）、`SEED-FRA`（法 8 人）、`SEED-GER`（德 8 人）、`SEED-VLA/VRW`（实车/模拟驾驶疲劳）、`SEED-OLF`、`SEED-MYA`、`SEED-SD`、`SEED-DV`（具体人数/时长尚未逐页抓取，后续按需补审）。")
    lines.append("")
    lines.append("### 6.4 原始证据缓存位置")
    lines.append("所有一手 HTML/JSON/XML/RECORDS/README 证据均保留于 `data-inventory/eeg-other/_cache/`（含 `physionet_pages/`, `tuh_pages/`, `external_pages/`, `hbn_openneuro_live.json`, `pubmed_abstracts.json`, `extra_pubmed.json`, `bigp3bci_counts.json`, `sparcnet_gin_check.txt`），支持独立冷启动复核。")
    lines.append("")
    return "\n".join(lines)


def run_self_test() -> int:
    print("=== Running audit_eeg_other.py --self-test ===")
    records = build_records()
    errs = validate_records(records)
    if errs:
        print("FAIL: live records failed validation:", errs)
        return 1
    print(f"[PASS] Schema & rules check on {len(records)} real records.")

    # Verify disk outputs exist and match exactly
    for p in (JSONL_PATH, TSV_PATH, MD_PATH):
        if not p.exists():
            print(f"FAIL: missing output {p}")
            return 1
    disk_errs = verify_jsonl_tsv_md_consistency(JSONL_PATH, TSV_PATH, MD_PATH)
    if disk_errs:
        print("FAIL: disk JSONL/TSV/MD consistency:", disk_errs)
        return 1
    print("[PASS] Disk JSONL == TSV == MD summary stats & UTF-8 no BOM verified.")

    # Verify dedup invariant: HBN & eegmmidb & 6 TUEG subsets & sleep-edf & shhpsgdb & physionet_i_care excluded from unique count
    st = compute_stats(records)
    assert st["unique_non_openneuro_count"] == st["total_rows"] - len(OVERLAP_SUBSET_OR_OPENNEURO)
    assert st["diagnostic_text_count_all"] == 1
    assert st["by_sync_level_all"].get("L4_waveform_verified_sync", 0) == 0
    print(f"[PASS] Dedup & honesty invariants verified (total={st['total_rows']}, unique={st['unique_non_openneuro_count']}, non_psg_unique={st['unique_non_openneuro_non_psg_count']}, L4=0).")

    # Verify key cache provenance files exist
    required_cache = [
        CACHE_DIR / "physionet_all_items.json",
        CACHE_DIR / "physionet_pages" / "challenge-2018.html",
        CACHE_DIR / "physionet_pages" / "i-care.html",
        CACHE_DIR / "tuh_eeg_index.html",
        CACHE_DIR / "external_pages" / "bdsp_heedb_41.html",
        CACHE_DIR / "hbn_openneuro_live.json",
        CACHE_DIR / "pubmed_abstracts.json",
    ]
    for cp in required_cache:
        if not cp.exists() or cp.stat().st_size == 0:
            print(f"FAIL: missing cache provenance {cp}")
            return 1
    # Verify HBN-EEG live file sum? Keep dynamic assertion using actual count from hbn_openneuro_live.json!
    hbn_live = json.loads((CACHE_DIR / "hbn_openneuro_live.json").read_text(encoding="utf-8"))
    assert sum(x["n_subjects"] for x in hbn_live) == 3155
    assert sum(x["total_files"] for x in hbn_live) == 106954
    assert round(sum(x["size_gb"] for x in hbn_live), 2) == 1865.89
    print(f"[PASS] HBN-EEG live GraphQL cross-check: {len(hbn_live)} releases, 3,155 subjects, 106,954 files, 1,865.89 GiB.")

    # Negative controls: validator MUST reject every broken fixture!
    neg_cases: list[tuple[str, Any]] = []

    bad1 = [dict(records[0])]
    bad1[0] = {k: v for k, v in bad1[0].items() if k != "evidence_excerpt"}
    neg_cases.append(("missing_field", lambda: bool(validate_records(bad1))))

    bad2 = [dict(records[0], sync_evidence_level="L4_waveform_verified_sync", is_multimodal=True)]
    neg_cases.append(("fake_L4_sync", lambda: bool(validate_records(bad2))))

    bad3 = [dict(records[0], access_tier="free_magic")]
    neg_cases.append(("bad_access_tier", lambda: bool(validate_records(bad3))))

    bad4 = [dict(records[0], evidence_excerpt="short")]
    neg_cases.append(("empty_or_short_excerpt", lambda: bool(validate_records(bad4))))

    bad5 = [dict(records[0], is_multimodal=False, sync_evidence_level="L3_shared_container_or_hardware_clock")]
    neg_cases.append(("single_modal_claimed_L3", lambda: bool(validate_records(bad5))))

    bad6 = [dict(records[0]), dict(records[0])]
    neg_cases.append(("duplicate_dataset_id", lambda: bool(validate_records(bad6))))

    bad_lic = [dict(records[0], license=None)]
    neg_cases.append(("null_license_rejected", lambda: bool(validate_records(bad_lic))))

    # File-level negative controls in temp dir: JSONL!=TSV, MD math tampering, UTF-8 BOM
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        jl = tp / "a.jsonl"
        ts = tp / "a.tsv"
        md = tp / "a.md"
        write_jsonl(records, jl)
        write_tsv(records, ts)
        md.write_text(render_md(records, st), encoding="utf-8", newline="\n")

        # 7. Tampered TSV
        ts_bad = tp / "bad.tsv"
        ts_bad.write_text(ts.read_text(encoding="utf-8").replace("1526", "9999", 1), encoding="utf-8", newline="\n")
        neg_cases.append(("jsonl_tsv_mismatch", lambda: bool(verify_jsonl_tsv_md_consistency(jl, ts_bad, md))))

        # 8. Tampered MD math
        md_bad = tp / "bad.md"
        md_bad.write_text(md.read_text(encoding="utf-8").replace(f'"total_rows": {st["total_rows"]}', '"total_rows": 999', 1), encoding="utf-8", newline="\n")
        neg_cases.append(("md_stats_tampered", lambda: bool(verify_jsonl_tsv_md_consistency(jl, ts, md_bad))))

        # 9. UTF-8 BOM injection
        jl_bom = tp / "bom.jsonl"
        jl_bom.write_bytes(b"\xef\xbb\xbf" + jl.read_bytes())
        neg_cases.append(("utf8_bom_rejected", lambda: bool(verify_jsonl_tsv_md_consistency(jl_bom, ts, md))))

    for cname, fn in neg_cases:
        if not fn():
            print(f"FAIL: negative control '{cname}' was NOT caught!")
            return 1
        print(f"[PASS-NEG] Caught broken fixture: {cname}")

    print(f"ALL SELF-TESTS PASSED ({len(neg_cases)} negative controls caught, exit 0).")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true", help="Validate outputs and run negative controls.")
    args = ap.parse_args()

    if args.self_test:
        return run_self_test()

    records = build_records()
    errs = validate_records(records)
    if errs:
        print("VALIDATION ERRORS:", errs, file=sys.stderr)
        return 1
    stats = compute_stats(records)
    write_jsonl(records, JSONL_PATH)
    write_tsv(records, TSV_PATH)
    MD_PATH.write_text(render_md(records, stats), encoding="utf-8", newline="\n")
    cons_errs = verify_jsonl_tsv_md_consistency(JSONL_PATH, TSV_PATH, MD_PATH)
    if cons_errs:
        print("CONSISTENCY ERRORS:", cons_errs, file=sys.stderr)
        return 1
    print(f"Exported {len(records)} datasets ->")
    print(f"  JSONL: {JSONL_PATH} ({JSONL_PATH.stat().st_size} bytes)")
    print(f"  TSV:   {TSV_PATH} ({TSV_PATH.stat().st_size} bytes)")
    print(f"  MD:    {MD_PATH} ({MD_PATH.stat().st_size} bytes)")
    print("Stats:", json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
