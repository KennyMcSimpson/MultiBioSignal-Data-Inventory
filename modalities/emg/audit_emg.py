# -*- coding: utf-8 -*-
"""Reproducible live-verified EMG / EHG / MMG public dataset audit & exporter.

Zero hallucination policy:
Every metric in build_records() is anchored to primary-source snapshots cached in
`data-inventory/emg/_cache/` collected live on 2026-12-21T19Z (2026-12-22 UTC+8).
Values not reported verbatim by primary sources remain `None` (JSON `null`) or
`"not_reported"` (for required string fields such as `license`).

Usage:
  python -B audit_emg.py
  python -B audit_emg.py --self-test
  python -B audit_emg.py --live-check
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import requests

sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "_cache"
JSONL_PATH = BASE_DIR / "emg_datasets.jsonl"
TSV_PATH = BASE_DIR / "emg_datasets.tsv"
MD_PATH = BASE_DIR / "EMG_公开数据集调研.md"

VERIFIED_UTC = "2026-12-21T19:12:00+00:00"

REQUIRED_FIELDS = [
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
SYNC_ENUM = {
    "L0_single_modality",
    "L1_same_dataset_unlinked",
    "L2_same_subject_or_session_name",
    "L3_shared_container_or_hardware_clock",
    "L4_waveform_verified_sync",
}
RECORDING_ENUM = {"continuous", "epoched", "mixed", "short_snapshot", "unknown"}
RAW_ENUM = {
    "raw_declared",
    "preprocessed_declared",
    "mixed",
    "derivative_declared",
    "unknown",
}
ACCESS_ENUM = {
    "open_direct",
    "open_registration",
    "credentialed_dua",
    "restricted_application",
}
VERIFY_ENUM = {
    "api_tree_verified",
    "primary_page_verified",
    "paper_only_needs_portal_check",
}

# Logical grouping IDs (used ONLY for report categorization and non-double-counted summaries)
UTERINE_EHG_IDS = {
    "physionet_tpehgdb",
    "physionet_tpehgt",
    "physionet_icehg_ds",
    "physionet_e2tpehg_db",
    "physionet_ehgdb",
}
UTERINE_MMG_IDS = {"physionet_mmgdb"}
UTERINE_ALL_IDS = UTERINE_EHG_IDS | UTERINE_MMG_IDS
OPENNEURO_OVERLAP_IDS = {"openneuro_ds005873_seizeit2"}
LJUBLJANA_POOL_IDS = {
    "physionet_tpehgdb",
    "physionet_tpehgt",
    "physionet_icehg_ds",
    "physionet_e2tpehg_db",
}
CATEGORY_MAP: dict[str, list[str]] = {
    "A_Meta_Neuromotor_Wristband": [
        "meta_emg2pose",
        "meta_emg2qwerty",
        "meta_generic_neuromotor_interface",
    ],
    "B_HD_sEMG_Grids": [
        "physionet_hd_semg_hyser",
        "physionet_hand_kinematics_semg",
        "zenodo_cemhsey",
        "figshare_malesevic_65g",
        "zenodo_rpcnet_hdemg",
        "hf_flexwear_hd",
        "figshare_capgmyo_dba",
        "mendeley_openhdemg_sample",
    ],
    "C_Ninapro_Prosthetics": [
        "ninapro_db1",
        "ninapro_db2",
        "ninapro_db3",
        "ninapro_db4",
        "ninapro_db5",
        "ninapro_db6",
        "ninapro_db7",
        "ninapro_db8",
        "ninapro_db10_meganepro",
    ],
    "D_Sparse_Forearm_Wrist_Gesture": [
        "physionet_grabmyo",
        "physionet_grabmyo_flow",
        "zenodo_emg_epn_612",
        "putemg_poznan",
        "github_biopatrec",
        "uci_481_gestures",
        "uci_213_physaction",
        "github_myo_dataset",
        "kaggle_fors_emg",
    ],
    "E_Facial_Speech_sEMG": [
        "zenodo_silent_speech_gaddy",
        "bremen_emg_uka",
        "osf_myoverse_emg2speech",
    ],
    "F_Clinical_Needle_iEMG": [
        "physionet_emgdb",
        "mendeley_algiers_iemg",
    ],
    "G_LowerLimb_Gait_Rehab": [
        "physionet_semg_walking",
        "physionet_multimodal_gait",
        "physionet_scai_sci_gait",
        "physionet_taichidb",
        "physionet_plantar",
        "figshare_lencioni_gait",
        "mendeley_camargo_lowerlimb",
        "dryad_age_leg_emg",
        "uci_278_lowerlimb",
    ],
    "H_Multimodal_BrainMuscle_Wearable": [
        "figshare_way_eeg_gal",
        "physionet_scientisst_move",
        "openneuro_ds005873_seizeit2",
    ],
    "I_Uterine_EHG_and_MMG": [
        "physionet_tpehgdb",
        "physionet_tpehgt",
        "physionet_icehg_ds",
        "physionet_e2tpehg_db",
        "physionet_ehgdb",
        "physionet_mmgdb",
    ],
}
MULTIDAY_MULTISESSION_IDS = {
    "meta_emg2pose",
    "meta_emg2qwerty",
    "meta_generic_neuromotor_interface",
    "physionet_hd_semg_hyser",
    "physionet_hand_kinematics_semg",
    "zenodo_cemhsey",
    "zenodo_rpcnet_hdemg",
    "hf_flexwear_hd",
    "mendeley_openhdemg_sample",
    "ninapro_db6",
    "physionet_grabmyo",
    "physionet_grabmyo_flow",
    "physionet_taichidb",
    "physionet_e2tpehg_db",
    "physionet_icehg_ds",
    "physionet_ehgdb",
    "openneuro_ds005873_seizeit2",
}


def load_cache() -> dict[str, Any]:
    out = {}
    for name in [
        "probe_physionet",
        "probe_external",
        "probe_gaps",
        "probe_details",
        "probe_last",
        "probe_fixes",
        "micro_check",
        "crossref_abstracts",
        "meta_gni_corpus_stats",
        "openneuro_emg_crossref",
        "physionet_catalog_index",
    ]:
        p = CACHE_DIR / f"{name}.json"
        if p.exists():
            out[name] = json.loads(p.read_text(encoding="utf-8"))
    return out


def make_rec(**kw: Any) -> dict[str, Any]:
    rec = {k: kw.get(k) for k in REQUIRED_FIELDS}
    rec["primary_modality"] = kw.get("primary_modality", "EMG")
    rec["verified_utc"] = kw.get("verified_utc", VERIFIED_UTC)
    return rec


def build_records(cache: dict[str, Any]) -> list[dict[str, Any]]:
    ext = cache["probe_external"]
    det = cache["probe_details"]
    last = cache["probe_last"]
    gni_csv = cache["meta_gni_corpus_stats"]
    on_xref = cache["openneuro_emg_crossref"]

    # Exact byte sums pulled dynamically from cached API responses
    eq_bytes = int(ext["s3_emg2qwerty"]["content_length"])
    ep_bytes = int(ext["s3_emg2pose"]["content_length"])
    gni_bytes = (
        int(det["s3_gni_wrist"]["content_length"])
        + int(det["s3_gni_discrete_gestures"]["content_length"])
        + int(det["s3_gni_handwriting"]["content_length"])
    )
    gni_hdf5 = sum(gni_csv[t]["distinct_hdf5"] for t in gni_csv)
    gni_hours_finite = round(
        gni_csv["discrete_gestures"]["total_hours_finite"]
        + gni_csv["wrist"]["total_hours_finite"],
        2,
    )
    cem_p1_bytes = int(ext["zenodo_15077957_cemhsey_alt"]["total_bytes"])
    cem_p2_bytes = int(cache["probe_gaps"]["zenodo_cemhsey2"]["total_bytes"])
    cem_total_gb = round((cem_p1_bytes + cem_p2_bytes) / 1e9, 2)

    rpc_gb = round(ext["zenodo_16789929_rpcnet"]["total_bytes"] / 1e9, 2)
    mal_gb = round(ext["figshare_col_5090861_malesevic"]["total_bytes"] / 1e9, 2)
    capg_gb = round(ext["figshare_7210397_capgmyo_dba"]["total_bytes"] / 1e9, 2)
    epn_gb = round(ext["zenodo_4421500_epn612"]["total_bytes"] / 1e9, 2)
    sil_gb = round(ext["zenodo_4064408_silent_speech"]["total_bytes"] / 1e9, 2)
    way_gb = round(ext["figshare_col_988376_way_eeg_gal"]["total_bytes"] / 1e9, 2)
    len_gb = round(ext["figshare_col_4494755_lencioni"]["total_bytes"] / 1e9, 2)
    dry_gb = round(last["dryad_4997261"]["total_bytes"] / 1e9, 2)
    ohd_gb = round(cache["probe_fixes"]["mendeley_sizes"]["openhdemg"]["total_bytes"] / 1e9, 4)
    cam_bytes = (
        cache["probe_fixes"]["mendeley_sizes"]["camargo1"]["total_bytes"]
        + cache["probe_fixes"]["mendeley_sizes"]["camargo2"]["total_bytes"]
        + cache["probe_fixes"]["mendeley_sizes"]["camargo3"]["total_bytes"]
    )
    cam_gb = round(cam_bytes / 1e9, 2)
    cam_files = (
        cache["probe_fixes"]["mendeley_sizes"]["camargo1"]["n_files"]
        + cache["probe_fixes"]["mendeley_sizes"]["camargo2"]["n_files"]
        + cache["probe_fixes"]["mendeley_sizes"]["camargo3"]["n_files"]
    )
    db4_gb = round(det["zen_ninapro_db4"]["total_bytes"] / 1e9, 2)
    db5_gb = round(det["zen_ninapro_db5"]["total_bytes"] / 1e9, 2)
    dv10 = last["dataverse_db10"]
    db10_bytes = sum(int(dv10[k]["total_bytes"]) for k in dv10)
    db10_gb = round(db10_bytes / 1e9, 2)
    db10_files = sum(int(dv10[k]["n_files"]) for k in dv10)
    bp_bytes = sum(int(last["biopatrec_data"][k]["bytes"]) for k in last["biopatrec_data"]) + int(
        cache["micro_check"]["biopatrec_ll"]["bytes"]
    )
    bp_gb = round(bp_bytes / 1e9, 3)

    sz_on = on_xref["dedicated_emg_datasets"][0]
    sz_gb = round(sz_on["bytes"] / 1e9, 2)

    records: list[dict[str, Any]] = [
        # ==================== A. Meta Reality Labs Neuromotor ====================
        make_rec(
            dataset_id="meta_emg2pose",
            name="emg2pose: Large and Diverse Benchmark for sEMG Hand Pose Estimation",
            repository="GitHub / AWS S3 (Meta Reality Labs)",
            version_or_snapshot="2024-06-12 S3 tarball (emg2pose_dataset.tar)",
            primary_url="https://github.com/facebookresearch/emg2pose",
            paper_doi_or_url="https://arxiv.org/abs/2412.02725",
            modalities_present=["EMG", "Hand_Pose_MoCap"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Same HDF5 compound timeseries array with time-aligned 2 kHz sEMG and 26-camera MoCap joint angles (not independently waveform-inspected).",
            recording_type="epoched",
            raw_or_processed="preprocessed_declared",
            n_subjects=193,
            n_recordings=25253,
            total_hours_declared=370.0,
            duration_basis="declared_in_readme_and_arxiv (25,253 ~1-min stage HDF5 files)",
            storage_gb_declared=round(ep_bytes / 1e9, 2),
            sampling_rate_hz="2000",
            channel_count="16 (single wrist band per HDF5 hand file)",
            file_formats=["hdf5", "csv", "tar"],
            access_tier="open_direct",
            license="CC-BY-NC-SA-4.0",
            clinical_or_task_labels=["29_hand_pose_stages", "joint_angles_mocap", "left_right_hand"],
            has_diagnostic_text=False,
            population_species="human (healthy/general volunteers; not specified clinical)",
            overlap_or_dedup_notes="Independent Meta Reality Labs corpus; distinct task/release from emg2qwerty and GNI (participant overlap across Meta studies undisclosed). Also mini tar (~0.65 GB) exists—do not double-count.",
            verification_status="api_tree_verified",
            evidence_excerpt="GitHub README: '25,253 HDF5 files, each consisting of time-aligned, 2kHz sEMG and joint angles... 193 participants, spanning 370 hours and 29 stages.' data.py: 'The sampling rate of EMG is 2kHz, each EMG device has 16 electrode channels, and the signal has been high-pass filtered.' S3 HEAD: 462,824,048,640 bytes; LICENSE: CC-BY-NC-SA-4.0.",
        ),
        make_rec(
            dataset_id="meta_emg2qwerty",
            name="emg2qwerty: Touch Typing Dataset using Surface Electromyography",
            repository="GitHub / AWS S3 (Meta Reality Labs)",
            version_or_snapshot="emg2qwerty-data-2021-08.tar.gz",
            primary_url="https://github.com/facebookresearch/emg2qwerty",
            paper_doi_or_url="https://arxiv.org/abs/2410.20081",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single physiological waveform modality (bilateral wrist sEMG in emg_left/emg_right compound HDF5). Paired prompted text and keylogger timestamps are discrete task annotations, not a second physiological sensor.",
            recording_type="continuous",
            raw_or_processed="preprocessed_declared",
            n_subjects=108,
            n_recordings=1135,
            total_hours_declared=346.0,
            duration_basis="declared_in_readme_and_arxiv (1,135 session HDF5 files)",
            storage_gb_declared=round(eq_bytes / 1e9, 2),
            sampling_rate_hz="2000",
            channel_count="32 (16 left wrist + 16 right wrist)",
            file_formats=["hdf5", "csv", "tar.gz"],
            access_tier="open_direct",
            license="CC-BY-NC-SA-4.0",
            clinical_or_task_labels=["qwerty_touch_typing", "keystrokes_text_annotations"],
            has_diagnostic_text=False,
            population_species="human (touch typists)",
            overlap_or_dedup_notes="Independent Meta Reality Labs corpus; participant overlap with emg2pose and generic-neuromotor-interface is undisclosed.",
            verification_status="api_tree_verified",
            evidence_excerpt="GitHub README: '1,135 session files spanning 108 users and 346 hours of recording.' data.py: 'The sampling rate of EMG is 2kHz, each EMG device has 16 electrode channels, and the signal has been high-pass filtered. ... left and right EMG are 2D arrays of shape (T, 16) each.' S3 HEAD: 308,382,645,571 bytes; LICENSE: CC-BY-NC-SA-4.0.",
        ),
        make_rec(
            dataset_id="meta_generic_neuromotor_interface",
            name="Generic Non-Invasive Neuromotor Interface Dataset (Nature 2025)",
            repository="GitHub / AWS S3 (Meta Reality Labs)",
            version_or_snapshot="2025-04-14 S3 full_data.tar x3 tasks",
            primary_url="https://github.com/facebookresearch/generic-neuromotor-interface",
            paper_doi_or_url="https://doi.org/10.1038/s41586-025-09255-w",
            modalities_present=["EMG", "Wrist_Angles"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="In `wrist` task, transforms.py extracts both `timeseries['emg']` and `timeseries['wrist_angles']` from the same HDF5 timeseries container; discrete_gestures and handwriting pair sEMG with task prompts.",
            recording_type="mixed",
            raw_or_processed="unknown",
            n_subjects=300,
            n_recordings=gni_hdf5,
            total_hours_declared=gni_hours_finite,
            duration_basis="lower_bound_corpus_csv_finite_segments (discrete_gestures=40.00 h [1,192 segs] + wrist=36.24 h [3,350 segs]; handwriting=807 HDF5 with start=0,end=inf not summed)",
            storage_gb_declared=round(gni_bytes / 1e9, 2),
            sampling_rate_hz="2000",
            channel_count="16 (single wrist sEMG-RD band)",
            file_formats=["hdf5", "csv", "tar"],
            access_tier="open_direct",
            license="CC-BY-NC-4.0",
            clinical_or_task_labels=["discrete_gestures", "handwriting_transcription", "1dof_wrist_control"],
            has_diagnostic_text=False,
            population_species="human (100 participants per task)",
            overlap_or_dedup_notes="n_subjects=300 represents 100 user slots × 3 tasks (cross-task individual overlap and overlap with emg2pose/emg2qwerty undisclosed). Total S3 tars: discrete_gestures=33.36 GB, handwriting=74.66 GB, wrist=49.10 GB.",
            verification_status="api_tree_verified",
            evidence_excerpt="GitHub README: 'sEMG recordings from 100 participants in each of the three tasks: discrete_gestures, handwriting, and wrist.' constants.py: 'EMG_NUM_CHANNELS = 16; EMG_SAMPLE_RATE = 2000 # Hz'. S3 HEAD total: 157,121,617,920 bytes; LICENSE: CC-BY-NC-4.0.",
        ),
        # ==================== B. HD-sEMG Grid Corpora (64-448 ch) ====================
        make_rec(
            dataset_id="physionet_hd_semg_hyser",
            name="Hyser: High-Density Surface Electromyogram Recordings",
            repository="PhysioNet",
            version_or_snapshot="2.0.0 (hd-semg)",
            primary_url="https://physionet.org/content/hd-semg/2.0.0/",
            paper_doi_or_url="https://doi.org/10.1109/TNSRE.2021.3082551",
            modalities_present=["EMG", "Force"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Sub-datasets 2-5 (mvc, 1dof, ndof, random) explicitly acquire 256-ch HD-sEMG (2048 Hz) and individual finger forces (100 Hz) synchronously in WFDB format; sub-dataset 1 (PR) has gesture labels only.",
            recording_type="epoched",
            raw_or_processed="mixed",
            n_subjects=20,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_total (40 subject-sessions = 20 subjects × 2 separate days; PR dynamic 1 s / maintenance 4 s segments)",
            storage_gb_declared=142.8,
            sampling_rate_hz="2048 (EMG); 100 (Force)",
            channel_count="256 (HD-sEMG grids)",
            file_formats=["wfdb_dat_hea", "txt"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["34_hand_gestures", "mvc_force", "1dof_force", "ndof_force", "random_finger_force"],
            has_diagnostic_text=False,
            population_species="human (20 healthy adults, age 22-34)",
            overlap_or_dedup_notes="Independent PhysioNet HD-sEMG corpus; multi-day (2 separate days/subject). Includes both raw and preprocessed (10-500 Hz BP + 50 Hz harmonics notch) segments.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet hd-semg/2.0.0: '20 subjects with each subject participating... twice on separate days... 256-channel HD-sEMG... 2048 Hz... Ground truth force signals were acquired at 100 Hz... synchronously.' Folders: pr(37.1GB)+mvc(7.8GB)+1dof(29.3GB)+ndof(58.6GB)+random(9.8GB). Total uncompressed size: 142.8 GB; Open Access (ODC-By 1.0).",
        ),
        make_rec(
            dataset_id="physionet_hand_kinematics_semg",
            name="HD-FW KIN: Forearm & Wrist 448-ch HD-sEMG + Hand Kinematics",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (hand-kinematics-semg)",
            primary_url="https://physionet.org/content/hand-kinematics-semg/1.0.0/",
            paper_doi_or_url="https://doi.org/10.13026/ch3e-c195",
            modalities_present=["EMG", "Hand_Kinematics_Glove", "Force"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Simultaneous recording of 448-ch forearm+wrist HD-sEMG, 5DT 14-sensor data glove (200 Hz), and isometric finger press forces in WFDB files (hdkw_kin_expAA_subjBB_CC_{emg,press,glove}.dat).",
            recording_type="epoched",
            raw_or_processed="raw_declared",
            n_subjects=21,
            n_recordings=312,
            total_hours_declared=None,
            duration_basis="not_reported (3 sessions: exp_01 21×6=126 reps, exp_02 21×6=126 reps, exp_03 10×6=60 reps; n_recordings=312 repetition sets across 3 sessions)",
            storage_gb_declared=113.9,
            sampling_rate_hz="200 (glove); EMG Hz not_reported on landing snippet",
            channel_count="448 (forearm 3×8×8=192 + wrist 4×5×13=260 nominal; page states 448 ch)",
            file_formats=["wfdb_dat_hea"],
            access_tier="open_registration",
            license="PhysioNet Restricted Health Data License 1.5.0",
            clinical_or_task_labels=["20_hand_gestures", "9_finger_flexion_2_forces", "finger_joint_angles"],
            has_diagnostic_text=False,
            population_species="human (21 healthy right-handed adults, age 21-35)",
            overlap_or_dedup_notes="Independent SJTU corpus (published Jan 2025). PhysioNet label is 'Restricted Access' requiring registered account + online DUA (no CITI credentialing listed on page → mapped to open_registration).",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet hand-kinematics-semg/1.0.0: 'HD 448-channel sEMG arrays distributed on the forearm and wrist with simultaneous recording of finger joint angles and finger flexion forces... 21 subjects... exp_01 (55.1GB), exp_02 (40.1GB), exp_03 (18.7GB)... original data has not been processed by known digital filters.'",
        ),
        make_rec(
            dataset_id="zenodo_cemhsey",
            name="CEMHSEY: Consecutive Multi-Day HD-sEMG Dataset (Parts I & II)",
            repository="Zenodo",
            version_or_snapshot="v2 (Part I: zenodo.15077957 + Part II: zenodo.15070187)",
            primary_url="https://zenodo.org/records/15077957",
            paper_doi_or_url="https://doi.org/10.1038/s41597-025-05733-y",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Zenodo metadata reports multi-day forearm HD-sEMG (.mat) across GRASP & GESTURE tasks; no secondary co-recorded waveform verified in Zenodo API description.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=19,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_in_zenodo_api (GRASP S1-S13 + GESTURE S1-S6; multi-day consecutive recordings)",
            storage_gb_declared=cem_total_gb,
            sampling_rate_hz="not_reported",
            channel_count="not_reported_in_api",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["grasp_isometric", "hand_gestures", "multi_day_longitudinal"],
            has_diagnostic_text=False,
            population_species="human (assumed; not explicitly described in Zenodo summary)",
            overlap_or_dedup_notes="Single logical corpus split across 2 Zenodo records: Part I (10.5281/zenodo.15077957, 190.64 GB, GRASP S1-10) + Part II (10.5281/zenodo.15070187, 139.83 GB, GRASP S11-13 + GESTURE S1-6). Total n_subjects=19 assumes GRASP(13) and GESTURE(6) are separate cohorts (verify paper PDF). Failed files listed in description (e.g. S4_Day1_Session1_Task1_Trial1.mat).",
            verification_status="api_tree_verified",
            evidence_excerpt="Zenodo 15077957: 'Part I... subjects 1-10 of GRASP sub-dataset' (10 files, 190.6429 GB, cc-by-4.0). Zenodo 15070187: 'Part II... subjects 11-13 of GRASP sub-dataset and all subjects (1-6) of GESTURE sub-dataset' (10 files, 139.8285 GB, cc-by-4.0). Crossref: 10.1038/s41597-025-05733-y (Scientific Data, 2025).",
        ),
        make_rec(
            dataset_id="figshare_malesevic_65g",
            name="HD-sEMG Database of 65 Isometric Hand Gestures (Malešević et al.)",
            repository="Figshare",
            version_or_snapshot="v2 (c.5090861.v2)",
            primary_url="https://figshare.com/collections/_/5090861",
            paper_doi_or_url="https://doi.org/10.1038/s41597-021-00843-9",
            modalities_present=["EMG", "Force"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Crossref Scientific Data 2021 abstract verbatim: 'automated recording protocol which also synchronously recorded the electromyographic signals and hand joint forces.'",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=20,
            n_recordings=20,
            total_hours_declared=None,
            duration_basis="not_reported (20 subject archives; 65 isometric hand gestures per subject)",
            storage_gb_declared=mal_gb,
            sampling_rate_hz="not_reported",
            channel_count="128 (two electrode grids on forearm)",
            file_formats=["zip"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=["65_isometric_hand_gestures", "hand_joint_forces"],
            has_diagnostic_text=False,
            population_species="human (20 able-bodied volunteers)",
            overlap_or_dedup_notes="Independent Lund University HD-sEMG corpus. Figshare v2 replaced corrupted Subject 5 file.",
            verification_status="api_tree_verified",
            evidence_excerpt="Figshare collection 5090861 v2: 20 articles/files, 140.7409 GB, CC0. Crossref 10.1038/s41597-021-00843-9: 'recorded using 128 channels within two electrode grids positioned on the forearms of 20 able-bodied volunteers... 65 different hand gestures in an isometric manner... synchronously recorded... electromyographic signals and hand joint forces.'",
        ),
        make_rec(
            dataset_id="zenodo_rpcnet_hdemg",
            name="RPC-Net Dataset: Forearm HD-sEMG & 29-DOF Hand Kinematics",
            repository="Zenodo",
            version_or_snapshot="v3.0.1.0 (zenodo.16789929)",
            primary_url="https://zenodo.org/records/16789929",
            paper_doi_or_url="https://doi.org/10.1109/tbme.2023.3346192",
            modalities_present=["EMG", "Hand_Kinematics"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Title & Zenodo description declare simultaneous HD-sEMG recordings on forearm and 29-DOF hand kinematic model angles (gel in DS1, dry arrays in DS2/DS3).",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=32,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported (DS1: 12 subj×1 sess; DS2: 16 subj×2 sess; DS3: 4 subj w/ repositioning + real-time outputs; n_subjects=32 assumes distinct cohorts across DS1/2/3)",
            storage_gb_declared=rpc_gb,
            sampling_rate_hz="2048 (v1.0.0 MEACS; v3 DS2/3 verify README)",
            channel_count="96 (v1.0.0: 6×16 array; v3 README not accessible via HTTP 404)",
            file_formats=["zip", "txt"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["16_hand_poses", "29dof_hand_kinematics", "dry_vs_gel_electrodes"],
            has_diagnostic_text=False,
            population_species="human (healthy subjects)",
            overlap_or_dedup_notes="Supersedes v1.0.0 (10.5281/zenodo.10000899, 2.06 GB, 24-DOF, 96-ch @ 2048 Hz)—do NOT double-count v1 and v3!",
            verification_status="api_tree_verified",
            evidence_excerpt="Zenodo 16789929 (v3.0.1.0, 2025-08-10): 3 files, 25.5337 GB, cc-by-4.0. 'DS1: 12 healthy subjects... 16 hand poses... gel... DS2: dry-electrode... 16 subjects... two sessions, acquired hours to days apart... DS3.a... 4 subjects, introducing repositioning.' v1.0.0 (10000899): 'fs=2.048 kHz... N=96'.",
        ),
        make_rec(
            dataset_id="hf_flexwear_hd",
            name="FlexWear-HD (EMGBench 2024 Forearm Hydrogel HD-sEMG)",
            repository="Hugging Face",
            version_or_snapshot="main (jehanyang/FlexWear-HD)",
            primary_url="https://huggingface.co/datasets/jehanyang/FlexWear-HD",
            paper_doi_or_url="https://arxiv.org/abs/2312.07745",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality 64-ch HD-sEMG; SNR and per-electrode impedance scalars are quality metadata, not a second physiological waveform.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=13,
            n_recordings=26,
            total_hours_declared=None,
            duration_basis="approx_1h_wait_between_sessions; 960,000-1,200,000 timesteps/subj @ 4000 Hz = 4.0-5.0 min/subj declared (~0.87-1.08 h total; not declared as single total)",
            storage_gb_declared=7.90,
            sampling_rate_hz="4000",
            channel_count="64 (hydrogel forearm array)",
            file_formats=["hdf5", "pdf"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["10_wrist_hand_gestures", "ood_adaptation", "impedance_snr_metadata"],
            has_diagnostic_text=False,
            population_species="human (13 healthy users without motor disabilities)",
            overlap_or_dedup_notes="Introduced alongside EMGBench (NeurIPS 2024, emgbench.github.io). EMGBench itself wraps 9 existing datasets—do NOT count EMGBench wrapper separately!",
            verification_status="api_tree_verified",
            evidence_excerpt="Hugging Face API jehanyang/FlexWear-HD: 30 files, 7,902,140,903 bytes (7.9021 GB), cc-by-4.0. README: '13 users... 10 common gestures. Two sessions per user... About one hour passes between sessions... 64 hydrogel electrodes... 4000 Hz.'",
        ),
        make_rec(
            dataset_id="figshare_capgmyo_dba",
            name="CapgMyo DB-a (128-ch Instantaneous sEMG Images)",
            repository="Figshare",
            version_or_snapshot="v1 (10.6084/m9.figshare.7210397.v1)",
            primary_url="https://figshare.com/articles/dataset/Data_from_Gesture_Recognition_by_Instantaneous_Surface_EMG_Images_CapgMyo-DBa/7210397",
            paper_doi_or_url="https://doi.org/10.1038/srep36571",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality 128-ch (8×16) HD-sEMG differential array.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=18,
            n_recordings=18,
            total_hours_declared=None,
            duration_basis="not_reported (18 subject zip archives, dba-s1..s18, 8 gestures)",
            storage_gb_declared=capg_gb,
            sampling_rate_hz="1000",
            channel_count="128 (8×16 matrix differential array)",
            file_formats=["zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["8_isometric_isotonic_hand_gestures"],
            has_diagnostic_text=False,
            population_species="human (18 intact subjects)",
            overlap_or_dedup_notes="Only DB-a verified live on Figshare (API license=None). Official zju-capg.org/myo/data/ returned HTTP 404 on 2026-12-22, so DB-b (multi-session) and DB-c (12 finger movements) are NOT verified downloadable and excluded from quantitative totals.",
            verification_status="api_tree_verified",
            evidence_excerpt="Figshare 7210397 v1: 18 files, 1.4099 GB, license=None. '128 channels... matrix-type (8x16) differential electrode array... 8 isometric and isotonic hand gestures were obtained from 18 of the 23 subjects in DB-a.' Crossref 10.1038/srep36571: '1,000 Hz sampling rate.'",
        ),
        make_rec(
            dataset_id="mendeley_openhdemg_sample",
            name="openhdemg Tutorial Decomposed HD-sEMG Longitudinal Sample",
            repository="Mendeley Data",
            version_or_snapshot="v1 (10.17632/g2p2r6b5zr.1)",
            primary_url="https://data.mendeley.com/datasets/g2p2r6b5zr/1",
            paper_doi_or_url="https://doi.org/10.1016/j.jelekin.2023.102850",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality decomposed HD-sEMG motor unit JSON sample files (Pre/Post 4 weeks apart).",
            recording_type="epoched",
            raw_or_processed="derivative_declared",
            n_subjects=1,
            n_recordings=4,
            total_hours_declared=None,
            duration_basis="not_reported (4 JSON samples: Pre_25_a/b, Post_25_a/b + 3 .py scripts)",
            storage_gb_declared=ohd_gb,
            sampling_rate_hz="not_reported",
            channel_count="not_reported",
            file_formats=["json", "py"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["motor_unit_decomposition_sample", "longitudinal_pre_post"],
            has_diagnostic_text=False,
            population_species="human (1 young healthy subject)",
            overlap_or_dedup_notes="Tutorial/software validation sample only (not a pretraining-scale corpus); decomposed motor unit properties rather than raw EMG.",
            verification_status="api_tree_verified",
            evidence_excerpt="Mendeley API g2p2r6b5zr v1: 7 files, 76,365,748 bytes (0.0764 GB), CC BY 4.0. '4 weeks apart (Pre and Post) in a young subject... in duplicates (a and b)... decomposed High-Density surface EMG signals.'",
        ),
        # ==================== C. Ninapro Multimodal Prosthetics (DB1-DB8, DB10) ====================
        make_rec(
            dataset_id="ninapro_db1",
            name="Ninapro DB1 (Otto Bock sEMG + CyberGlove II)",
            repository="Ninapro (HES-SO Valais)",
            version_or_snapshot="DB1 official portal",
            primary_url="https://ninapro.hevs.ch/instructions/DB1.html",
            paper_doi_or_url="https://doi.org/10.1038/sdata.2014.53",
            modalities_present=["EMG", "Hand_Kinematics_Glove"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Official portal: 'one matlab file with synchronized variables' containing Emg (10 cols) and Glove (22 cols).",
            recording_type="epoched",
            raw_or_processed="preprocessed_declared",
            n_subjects=27,
            n_recordings=27,
            total_hours_declared=None,
            duration_basis="not_reported (27 subject zips; 10 reps × 52 movements + rest)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_on_html",
            channel_count="10 (Otto Bock MyoBock 13E200)",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["52_hand_movements", "rest", "prosthetics"],
            has_diagnostic_text=False,
            population_species="human (27 intact subjects)",
            overlap_or_dedup_notes="Ninapro DB9 (excluded kinematics-only derivative) re-calibrates CyberGlove II data from DB1/DB2/DB5—never add DB9 subjects.",
            verification_status="primary_page_verified",
            evidence_excerpt="ninapro.hevs.ch/instructions/DB1.html: '27 intact subjects... 10 Otto Bock MyoBock 13E200 electrodes... Cyberglove 2... 10 repetitions of 52 different movements... one matlab file with synchronized variables... Preprocessed/s3.zip.'",
        ),
        make_rec(
            dataset_id="ninapro_db2",
            name="Ninapro DB2 (Delsys Trigno Intact sEMG + Kinematics/Force/IMU)",
            repository="Ninapro (HES-SO Valais)",
            version_or_snapshot="DB2 official portal",
            primary_url="https://ninapro.hevs.ch/instructions/DB2.html",
            paper_doi_or_url="https://doi.org/10.1038/sdata.2014.53",
            modalities_present=["EMG", "Hand_Kinematics_Glove", "IMU_ACC", "Force"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Synchronized MATLAB variables per subject/exercise combining 12 Delsys Trigno sEMG, wrist accelerometer, CyberGlove 2, and FFLS force sensor (Ex3).",
            recording_type="epoched",
            raw_or_processed="preprocessed_declared",
            n_subjects=40,
            n_recordings=40,
            total_hours_declared=None,
            duration_basis="not_reported (40 subject zips; 10 reps × 49 movements + rest)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_on_html",
            channel_count="12 (Delsys Trigno Wireless)",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["49_hand_movements", "force_patterns", "prosthetics"],
            has_diagnostic_text=False,
            population_species="human (40 intact subjects)",
            overlap_or_dedup_notes="Ninapro DB9 reuses DB1/DB2/DB5 kinematics (no new sEMG). Portal serves DB2_Preproc zips.",
            verification_status="primary_page_verified",
            evidence_excerpt="ninapro.hevs.ch/instructions/DB2.html: '40 intact subjects... 12 Delsys Trigno electrodes... Cyberglove 2... accelerometer... Finger Force Linear Sensor... 10 repetitions of 49 hand movements.'",
        ),
        make_rec(
            dataset_id="ninapro_db3",
            name="Ninapro DB3 (11 Transradial Amputees sEMG + IMU/Force)",
            repository="Ninapro (HES-SO Valais)",
            version_or_snapshot="DB3 official portal",
            primary_url="https://ninapro.hevs.ch/instructions/DB3.html",
            paper_doi_or_url="https://doi.org/10.1038/sdata.2014.53",
            modalities_present=["EMG", "IMU_ACC", "Force"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Synchronized Ninapro protocol pairing up to 12 Delsys Trigno sEMG, accelerometer, and imagined/contralateral kinematics & FFLS force (note amputee clinical metadata table included).",
            recording_type="epoched",
            raw_or_processed="preprocessed_declared",
            n_subjects=11,
            n_recordings=11,
            total_hours_declared=None,
            duration_basis="not_reported (11 amputee zips; up to 10 reps × 49 movements)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_on_html",
            channel_count="up to 12 (Delsys Trigno Wireless)",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["transradial_amputees", "49_hand_movements", "phantom_limb_intensity", "dash_score"],
            has_diagnostic_text=False,
            population_species="human (11 transradial amputees)",
            overlap_or_dedup_notes="Core amputee clinical sEMG benchmark; includes structured clinical columns (amputation cause, remaining forearm %, DASH score, prosthesis history). Column header: 'Pre-Processed Files'.",
            verification_status="primary_page_verified",
            evidence_excerpt="ninapro.hevs.ch/instructions/DB3.html: '11 trans-radial amputees... up to 12 Delsys Trigno electrodes... up to 10 repetitions of 49 hand movements... Pre-Processed Files s1..s11.zip.'",
        ),
        make_rec(
            dataset_id="ninapro_db4",
            name="Ninapro DB4 (12 Cometa Electrodes + CyberGlove II)",
            repository="Ninapro / Zenodo",
            version_or_snapshot="Zenodo 1000138 (2017-10-01)",
            primary_url="https://zenodo.org/records/1000138",
            paper_doi_or_url="https://doi.org/10.1371/journal.pone.0186132",
            modalities_present=["EMG", "Hand_Kinematics_Glove"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Synchronized MATLAB file per subject/exercise with Emg (12 cols) and Glove (22 cols).",
            recording_type="epoched",
            raw_or_processed="mixed",
            n_subjects=10,
            n_recordings=10,
            total_hours_declared=None,
            duration_basis="not_reported (10 subject zips; 6 reps × 52 movements × ~5 s active + 3 s rest)",
            storage_gb_declared=db4_gb,
            sampling_rate_hz="2000",
            channel_count="12 (Cometa wireless single-differential)",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="cc-by-nd-4.0",
            clinical_or_task_labels=["52_hand_movements", "prosthetics"],
            has_diagnostic_text=False,
            population_species="human (10 intact subjects)",
            overlap_or_dedup_notes="Mirrored on ninapro.hevs.ch/instructions/DB4.html (DB4_Preproc) and Zenodo 10.5281/zenodo.1000138 (cc-by-nd-4.0—NoDerivatives!). Do NOT double-count portal vs Zenodo.",
            verification_status="api_tree_verified",
            evidence_excerpt="Zenodo 1000138: 10 files, 2,288,453,952 bytes (2.288 GB), cc-by-nd-4.0. '10 intact subjects... 12 active single-differential wireless electrodes from Cometa... 2 kHz... 6 repetitions of 52 different movements.'",
        ),
        make_rec(
            dataset_id="ninapro_db5",
            name="Ninapro DB5 (Dual Thalmic Myo Armbands, 16 ch)",
            repository="Ninapro / Zenodo",
            version_or_snapshot="Zenodo 1000116 (2017-10-01)",
            primary_url="https://zenodo.org/records/1000116",
            paper_doi_or_url="https://doi.org/10.1371/journal.pone.0186132",
            modalities_present=["EMG", "IMU_ACC", "Hand_Kinematics_Glove"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Synchronized MATLAB file per subject/exercise with Emg (16 cols), acc (3 cols), and Glove (22 cols).",
            recording_type="epoched",
            raw_or_processed="mixed",
            n_subjects=10,
            n_recordings=10,
            total_hours_declared=None,
            duration_basis="not_reported (10 subject zips; 6 reps × 52 movements × ~5 s active + 3 s rest)",
            storage_gb_declared=db5_gb,
            sampling_rate_hz="200",
            channel_count="16 (2× Thalmic Myo armbands, 2nd tilted 22.5°)",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="cc-by-nd-4.0",
            clinical_or_task_labels=["52_hand_movements", "low_cost_wearable"],
            has_diagnostic_text=False,
            population_species="human (10 intact subjects)",
            overlap_or_dedup_notes="Mirrored on ninapro.hevs.ch/instructions/DB5.html and Zenodo 10.5281/zenodo.1000116 (cc-by-nd-4.0). Ninapro DB9 reuses DB5 kinematics.",
            verification_status="api_tree_verified",
            evidence_excerpt="Zenodo 1000116: 10 files, 201,699,536 bytes (0.202 GB), cc-by-nd-4.0. '10 intact subjects... two Myo armbands... 16 active single-differential wireless electrodes... 200 Hz.' DB5.html: 'Emg (16 columns)... acc (3 columns)... Glove (22 columns).'",
        ),
        make_rec(
            dataset_id="ninapro_db6",
            name="Ninapro DB6 (Multi-Day Repeatability, 5 Days × 2 Sessions/Day)",
            repository="Ninapro (HES-SO Valais)",
            version_or_snapshot="DB6 official portal",
            primary_url="https://ninapro.hevs.ch/instructions/DB6.html",
            paper_doi_or_url="https://ninapro.hevs.ch/instructions/DB6.html",
            modalities_present=["EMG", "IMU", "Eye_Tracking_Video"],
            is_multimodal=True,
            sync_evidence_level="L2_same_subject_or_session_name",
            sync_evidence_notes="Separate Tobii Pro Glasses II eye-tracker and 14 Delsys Trigno wireless sensors recorded during same session; hardware clock sync not confirmed verbatim on HTML snippet.",
            recording_type="epoched",
            raw_or_processed="preprocessed_declared",
            n_subjects=10,
            n_recordings=20,
            total_hours_declared=None,
            duration_basis="not_reported (20 zips s1a/b..s10a/b covering 5 days × 2 sessions/day × 7 grasps × 12 reps)",
            storage_gb_declared=None,
            sampling_rate_hz="2000",
            channel_count="14 (Delsys Trigno double-differential)",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["7_hand_grasps", "inter_day_repeatability", "electrode_shift"],
            has_diagnostic_text=False,
            population_species="human (10 intact subjects)",
            overlap_or_dedup_notes="Dedicated multi-day repeatability benchmark (5 consecutive/separate days, morning+afternoon = 10 sessions/subject). Paper: Palermo et al., IEEE ICORR 2017.",
            verification_status="primary_page_verified",
            evidence_excerpt="ninapro.hevs.ch/instructions/DB6.html: '10 intact subjects... Tobii Pro Glasses II... 14 Delsys Trigno double differential sEMG... 2 kHz... repeating 7 grasps 12 times, twice a day for 5 days... Pre-Processed Files s1a..s10b.zip.'",
        ),
        make_rec(
            dataset_id="ninapro_db7",
            name="Ninapro DB7 (20 Intact + 2 Amputees sEMG + 9-axis IMU + Glove)",
            repository="Ninapro (HES-SO Valais)",
            version_or_snapshot="DB7 official portal",
            primary_url="https://ninapro.hevs.ch/instructions/DB7.html",
            paper_doi_or_url="https://ninapro.hevs.ch/instructions/DB7.html",
            modalities_present=["EMG", "IMU", "Hand_Kinematics_Glove"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Delsys Trigno IM Wireless system integrates EMG + 9-axis IMU alongside CyberGlove 2 in Ninapro synchronized recordings.",
            recording_type="epoched",
            raw_or_processed="preprocessed_declared",
            n_subjects=22,
            n_recordings=22,
            total_hours_declared=None,
            duration_basis="not_reported (22 zips; 6 reps × 40 movements × 5 s active + 3 s rest)",
            storage_gb_declared=None,
            sampling_rate_hz="2000",
            channel_count="12 (Delsys Trigno IM)",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["40_hand_movements", "transradial_amputees", "imu_fusion"],
            has_diagnostic_text=False,
            population_species="human (20 intact + 2 transradial amputees)",
            overlap_or_dedup_notes="Note: Ninapro home table lists '6' movements while DB7 instructions text specifies '40 different movements' (6 reps!). Check amputee overlap with DB8 (both have 2 right-hand amputees: 50% forearm, 6y accident & 18y epithelioid sarcoma — likely same 2 amputees!).",
            verification_status="primary_page_verified",
            evidence_excerpt="ninapro.hevs.ch/instructions/DB7.html: '20 intact subjects, 2 amputees... 12 active double differential wireless electrodes from a Delsys Trigno IM... 9-axes IMU... 2 kHz... Cyberglove 2... 6 repetitions of 40 different movements.' Paper: Krasoulis et al., JNER 2017.",
        ),
        make_rec(
            dataset_id="ninapro_db8",
            name="Ninapro DB8 (Bilateral Mirrored Finger Regression, 16 ch)",
            repository="Ninapro (HES-SO Valais)",
            version_or_snapshot="DB8 official portal",
            primary_url="https://ninapro.hevs.ch/instructions/DB8.html",
            paper_doi_or_url="https://ninapro.hevs.ch/instructions/DB8.html",
            modalities_present=["EMG", "IMU", "Hand_Kinematics_Glove"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Official portal verbatim: 'sEMG... 1111 Hz, accelerometer and gyroscope... 148 Hz, magnetometer... 74 Hz. All signals were upsampled to 2 kHz and post-synchronized.' Contralateral CyberGlove 2.",
            recording_type="epoched",
            raw_or_processed="preprocessed_declared",
            n_subjects=12,
            n_recordings=36,
            total_hours_declared=None,
            duration_basis="not_reported (12 subjects × 3 acquisitions A1/A2/A3 = 36 .mat files)",
            storage_gb_declared=None,
            sampling_rate_hz="1111 (native sEMG; upsampled to 2000)",
            channel_count="16 (Delsys Trigno IM, 2×8 rows)",
            file_formats=["mat"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["9_bilateral_movements", "finger_position_regression", "transradial_amputees"],
            has_diagnostic_text=False,
            population_species="human (10 intact + 2 transradial amputees)",
            overlap_or_dedup_notes="Its 2 right-hand amputees (remaining forearm 50%, 6y accident & 18y cancer epithelioid sarcoma, ages 30/56 vs 28/54) strongly match DB7's 2 amputees—flag potential cross-DB amputee overlap! Paper: Krasoulis et al., Frontiers in Neuroscience 2019.",
            verification_status="primary_page_verified",
            evidence_excerpt="ninapro.hevs.ch/instructions/DB8.html: 'Ten able-bodied... and two right-hand transradial amputee participants... 9 movements... 16 active double-differential... sEMG... 1111 Hz... upsampled to 2 kHz and post-synchronized... S1..S12_E1_A1..A3.mat.'",
        ),
        make_rec(
            dataset_id="ninapro_db10_meganepro",
            name="Ninapro DB10 / MeganePro (MDS1, MDS2, MDS4, MDSInfo)",
            repository="Harvard Dataverse / Ninapro",
            version_or_snapshot="2020 Dataverse releases (4 DOIs)",
            primary_url="https://ninapro.hevs.ch/instructions/DB10.html",
            paper_doi_or_url="https://doi.org/10.1038/s41597-020-0380-3",
            modalities_present=["EMG", "IMU_ACC", "Eye_Tracking_Gaze", "Video"],
            is_multimodal=True,
            sync_evidence_level="L2_same_subject_or_session_name",
            sync_evidence_notes="Multimodal grasping/pointing/repositioning MAT files + first-person gaze video across separate Harvard Dataverse sub-datasets (MDS1/2/4) + MDSInfo clinical table; waveform-level clock sync not independently checked.",
            recording_type="epoched",
            raw_or_processed="mixed",
            n_subjects=45,
            n_recordings=db10_files,
            total_hours_declared=None,
            duration_basis="not_reported (n_recordings=557 Dataverse files total: MDS1=244, MDS2=198, MDS4=114, MDSInfo=1; includes MAT + video/gaze)",
            storage_gb_declared=db10_gb,
            sampling_rate_hz="not_reported_in_api",
            channel_count="12 (Delsys Trigno per Ninapro home)",
            file_formats=["mat"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["10_grasps_eye_hand_coordination", "transradial_amputees", "phantom_limb_neurocognitive_clinical"],
            has_diagnostic_text=False,
            population_species="human (30 able-bodied + 15 transradial amputees; Saetta 2020 reports 29 controls + 15 amputees)",
            overlap_or_dedup_notes="Storage combines MDS1 (10.7910/DVN/1Z3IOM, 240.09 GB) + MDS2 (DVN/78QFZH, 33.20 GB) + MDS4 (DVN/F9R33N, 17.75 GB) + MDSInfo (DVN/EJJ91H, 0.0001 GB); large size is dominated by first-person video + gaze. Companion clinical paper: 10.1038/s41597-020-0402-1.",
            verification_status="api_tree_verified",
            evidence_excerpt="Harvard Dataverse API (4 DOIs, all CC BY 4.0): MDS1 244 files 240.0894 GB; MDS2 198 files 33.201 GB; MDS4 114 files 17.7458 GB; MDSInfo 1 file 0.0001 GB. Crossref 10.1038/s41597-020-0380-3: 'sEMG and accelerometry of the forearm, and gaze, first person video, and inertial measurements of the head... 15 transradial amputees and 30 able-bodied subjects.'",
        ),
        # ==================== D. Sparse Forearm / Wrist Multi-Day & Gesture ====================
        make_rec(
            dataset_id="physionet_grabmyo",
            name="GRABMyo: Gesture Recognition and Biometrics ElectroMyogram",
            repository="PhysioNet",
            version_or_snapshot="1.1.0 (grabmyo)",
            primary_url="https://physionet.org/content/grabmyo/1.1.0/",
            paper_doi_or_url="https://doi.org/10.1038/s41597-022-01836-y",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality forearm+wrist sEMG in WFDB format.",
            recording_type="epoched",
            raw_or_processed="raw_declared",
            n_subjects=43,
            n_recordings=14448,
            total_hours_declared=20.07,
            duration_basis="exact_protocol_arithmetic (43 subjects × 3 sessions × 16 gestures × 7 trials × 5 s = 72,240 s = 20.0667 h)",
            storage_gb_declared=9.4,
            sampling_rate_hz="2048",
            channel_count="28 active (16 forearm + 12 wrist; 32 WFDB cols w/ 4 unused)",
            file_formats=["wfdb_dat_hea", "csv"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["16_hand_finger_gestures", "biometrics_identification", "3_day_longitudinal"],
            has_diagnostic_text=False,
            population_species="human (43 healthy adults, age 24-35)",
            overlap_or_dedup_notes="Core multi-day benchmark (3 separate days/subject). Extended by GRABMyoFlow (20 NEW subjects IDs 44-63, no overlap!).",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet grabmyo/1.1.0: '43 healthy participants... three different days... 16 hand and finger gestures... t in {1..7}... 5 secs... sampled at 2048 Hz... 16 channels forearm and 12 channels wrist... 4 channels unused.' Total uncompressed size: 9.4 GB; CC-BY-4.0.",
        ),
        make_rec(
            dataset_id="physionet_grabmyo_flow",
            name="GRABMyoFlow: Dataset Extension (Static + Dynamic Transitions)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (grabmyo-flow, published 2026-04-16)",
            primary_url="https://physionet.org/content/grabmyo-flow/1.0.0/",
            paper_doi_or_url="https://doi.org/10.13026/ah52-zq51",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality wrist-only sEMG in WFDB format (static_extension_WFDB + dynamic_WFDB).",
            recording_type="mixed",
            raw_or_processed="raw_declared",
            n_subjects=20,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_exact (20 new subjects × 3 sessions; dynamic_WFDB has 30 continuous hold-A→transition→hold-B trials × 2 runs/session + static trials)",
            storage_gb_declared=4.4,
            sampling_rate_hz="2048",
            channel_count="12 (wrist-only, matching GRABMyo wrist rings)",
            file_formats=["wfdb_dat_hea"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["static_gestures", "dynamic_gesture_transitions", "biometrics", "3_day_longitudinal"],
            has_diagnostic_text=False,
            population_species="human (20 healthy adults, mean age 24.25 ± 6.03)",
            overlap_or_dedup_notes="Disjoint extension of GRABMyo! Adds 20 NEW subjects mapped to indices 44-63 (combined wrist cohort = 63 subjects total across GRABMyo + GRABMyoFlow).",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet grabmyo-flow/1.0.0 (2026-04-16): 'wrist-only recordings from 20 newly recruited healthy adults... indices 44 to 63... dynamic trial... 3 sessions.' Total uncompressed size: 4.4 GB; CC-BY-4.0; 2048 Hz.",
        ),
        make_rec(
            dataset_id="zenodo_emg_epn_612",
            name="EMG-EPN-612 Dataset (612 Subjects Myo Armband)",
            repository="Zenodo",
            version_or_snapshot="v2.1 (zenodo.4421500)",
            primary_url="https://zenodo.org/records/4421500",
            paper_doi_or_url="https://doi.org/10.5281/zenodo.4421500",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality forearm Myo armband sEMG.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=612,
            n_recordings=183600,
            total_hours_declared=None,
            duration_basis="not_reported_duration (n_recordings=612 subjects × 6 classes [5 gestures+relaxed] × 50 EMGs = 183,600 per Zenodo description)",
            storage_gb_declared=epn_gb,
            sampling_rate_hz="200 (Myo armband nominal; not stated in Zenodo snippet)",
            channel_count="8 (Myo armband nominal; not stated in Zenodo snippet)",
            file_formats=["zip"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["wave_in", "wave_out", "pinch", "open", "fist", "relaxed"],
            has_diagnostic_text=False,
            population_species="human (612 subjects: 306 train + 306 test)",
            overlap_or_dedup_notes="Largest subject count among public gesture sEMG datasets (612 people!). Note Myo 200 Hz / 8 ch not printed verbatim inside Zenodo description snippet—verify inside zip before training.",
            verification_status="api_tree_verified",
            evidence_excerpt="Zenodo 4421500 (v2.1): 1 file ('EMG-EPN612 Dataset.zip'), 5,483,385,161 bytes (5.4834 GB), cc-by-4.0. '612 people... Myo armband... five hand gestures: wave-in, wave-out, pinch, open and fist. EMGs of the hand relaxed... two groups of 306... each person has 50 EMGs for each of the 5 gesture... and 50 EMGs for the hand relaxed.'",
        ),
        make_rec(
            dataset_id="putemg_poznan",
            name="putEMG: Surface EMG Hand Gesture Recognition Dataset",
            repository="Poznań Univ. of Technology (biolab-put)",
            version_or_snapshot="2019 release (Sensors 19:3548; downloader pushed 2026-02-27)",
            primary_url="https://github.com/biolab-put/putemg-downloader",
            paper_doi_or_url="https://doi.org/10.3390/s19163548",
            modalities_present=["EMG", "RGB_Video", "Depth"],
            is_multimodal=True,
            sync_evidence_level="L2_same_subject_or_session_name",
            sync_evidence_notes="Co-collected 24-ch sEMG, RGB video, and depth camera streams downloadable by participant/experiment ID; hardware clock verification requires portal (currently TLS cert mismatch).",
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=44,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_in_abstract (uninterrupted recordings of 8 gestures across 44 subjects)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_in_abstract",
            channel_count="24 (forearm sEMG)",
            file_formats=["hdf5", "csv", "mp4", "png"],
            access_tier="open_direct",
            license="CC-BY-NC-4.0",
            clinical_or_task_labels=["3_full_hand_gestures", "4_pinches", "idle", "emg_force"],
            has_diagnostic_text=False,
            population_species="human (44 able-bodied subjects)",
            overlap_or_dedup_notes="WARNING: biolab.put.poznan.pl/putemg-dataset/ failed TLS hostname verification on 2026-12-22 (http returned 404); official GitHub downloader (MIT) remains active (pushed 2026-02-27). Crossref confirms CC BY-NC 4.0.",
            verification_status="paper_only_needs_portal_check",
            evidence_excerpt="Crossref 10.3390/s19163548: '44 able-bodied subjects and include 8 gestures... uninterrupted recordings of 24 sEMG channels... RGB video stream and depth camera images... CC BY-NC 4.0.' GitHub putemg-downloader: emg_gestures, emg_force; data-csv, data-hdf5, depth, video.",
        ),
        make_rec(
            dataset_id="github_biopatrec",
            name="BioPatRec Data_Repository (7 Multi-Cohort sEMG Subsets)",
            repository="GitHub (biopatrec/biopatrec)",
            version_or_snapshot="branch Data_Repository",
            primary_url="https://github.com/biopatrec/biopatrec/tree/Data_Repository",
            paper_doi_or_url="https://doi.org/10.1186/1751-0473-8-11",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality sEMG .mat recordings in GitHub Data_Repository branch.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=None,
            n_recordings=143,
            total_hours_declared=None,
            duration_basis="not_reported (n_recordings=143 entries counted across 5 inspected folders: 24+21+54+18+26; 2 extra MLP folders not recursively tallied)",
            storage_gb_declared=bp_gb,
            sampling_rate_hz="not_reported_in_api",
            channel_count="4 / 8 / 16 (subset-dependent: forearm & lower-limb)",
            file_formats=["mat"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["6_to_10_forearm_movements", "8_lower_limb_movements", "prosthetic_pattern_recognition"],
            has_diagnostic_text=False,
            population_species="human (multi-cohort; exact subject count per subset inside .mat files)",
            overlap_or_dedup_notes="Includes 5 main subsets: 10mov4chFU_AFEs (155.9 MB), 10mov4chForearmUntargeted (63.6 MB), 6mov4chWavelet (32.1 MB), 6mov8chFUS (632.5 MB), 8mov16chLowerLimb (137.5 MB). GitHub license SPDX=NOASSERTION (not_reported).",
            verification_status="api_tree_verified",
            evidence_excerpt="GitHub API biopatrec/biopatrec?ref=Data_Repository: 7 dirs (10mov4chFU_AFEs, 10mov4chForearmUntargeted, 6mov4chWavelet, 6mov8chFUS, 6mov8chFUS_MLP_Th, 6mov8chFUS_MLP_Topologies, 8mov16chLowerLimb); 5 subsets sum 1,021,657,992 bytes (1.022 GB). Crossref 10.1186/1751-0473-8-11.",
        ),
        make_rec(
            dataset_id="uci_481_gestures",
            name="UCI EMG Data for Gestures (Myo Bracelet, 36 Subjects)",
            repository="UCI ML Repository",
            version_or_snapshot="id=481 (donated 2019-01-06)",
            primary_url="https://archive.ics.uci.edu/dataset/481/emg+data+for+gestures",
            paper_doi_or_url="https://doi.org/10.24432/C5ZP5C",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality 8-ch Myo bracelet forearm sEMG.",
            recording_type="epoched",
            raw_or_processed="raw_declared",
            n_subjects=36,
            n_recordings=72,
            total_hours_declared=None,
            duration_basis="not_reported_exact (36 subjects × 2 series × 6-7 gestures × 3 s hold + 3 s pause)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_in_api",
            channel_count="8 (Myo Thalmic bracelet)",
            file_formats=["txt", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["rest", "fist", "wrist_flexion", "wrist_extension", "radial_dev", "ulnar_dev", "extended_palm"],
            has_diagnostic_text=False,
            population_species="human (36 subjects)",
            overlap_or_dedup_notes="Independent UCI dataset; static zip HTTP 200 without Content-Length header. API license=None.",
            verification_status="api_tree_verified",
            evidence_excerpt="UCI API id=481 (DOI 10.24432/C5ZP5C): 'raw EMG data recorded by MYO Thalmic bracelet... 8 sensors... 36 subjects... two series, each of which consists of six (seven) basic gestures. Each gesture was performed for 3 seconds with a pause of 3 seconds.'",
        ),
        make_rec(
            dataset_id="uci_213_physaction",
            name="UCI EMG Physical Action Data Set (Normal vs Aggressive)",
            repository="UCI ML Repository",
            version_or_snapshot="id=213 (donated 2011-07-26)",
            primary_url="https://archive.ics.uci.edu/dataset/213/emg+physical+action+data+set",
            paper_doi_or_url="https://doi.org/10.24432/C53W49",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality 8-ch Delsys sEMG (arms & legs).",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=4,
            n_recordings=80,
            total_hours_declared=None,
            duration_basis="not_reported (4 subjects × 20 experiments = 80 sessions; ~10,000 samples/series)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_in_api",
            channel_count="8 (biceps, triceps, thighs, hamstrings)",
            file_formats=["txt", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["10_normal_actions", "10_aggressive_actions"],
            has_diagnostic_text=False,
            population_species="human (4 subjects: 3M/1F, age 25-30)",
            overlap_or_dedup_notes="Independent small legacy UCI dataset; API license=None.",
            verification_status="api_tree_verified",
            evidence_excerpt="UCI API id=213 (DOI 10.24432/C53W49): '10 normal and 10 aggressive physical actions... 4 subjects using the Delsys EMG wireless apparatus... eight skin-surface electrodes placed on the upper arms... and upper legs.'",
        ),
        make_rec(
            dataset_id="github_myo_dataset",
            name="Myo Dataset (Rock-Paper-Scissors sEMG + IMU Orientation)",
            repository="GitHub (michidk/myo-dataset)",
            version_or_snapshot="main (pushed 2026-11-20)",
            primary_url="https://github.com/michidk/myo-dataset",
            paper_doi_or_url="https://github.com/michidk/myo-dataset",
            modalities_present=["EMG", "IMU_Orientation"],
            is_multimodal=True,
            sync_evidence_level="L2_same_subject_or_session_name",
            sync_evidence_notes="Separate `-emg.csv` and `-orientation.csv` files per gesture trial label; hardware clock alignment not independently verified.",
            recording_type="epoched",
            raw_or_processed="raw_declared",
            n_subjects=13,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_in_readme",
            channel_count="8 (Myo armband)",
            file_formats=["csv", "yaml"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["rock", "paper", "scissors"],
            has_diagnostic_text=False,
            population_species="human (13 subjects)",
            overlap_or_dedup_notes="Small community GitHub dataset; license=None.",
            verification_status="primary_page_verified",
            evidence_excerpt="GitHub michidk/myo-dataset README: 'sEMG Data of 13 subjects recorded with the Myo Armband... Rock, Paper, Scissors... Raw EMG Data from the Myo armband of the eight sensors... IMU Orientation data.'",
        ),
        make_rec(
            dataset_id="kaggle_fors_emg",
            name="FORS-EMG: Multi-Orientation Forearm sEMG Dataset",
            repository="Kaggle / arXiv",
            version_or_snapshot="arXiv:2409.07484 (2024-09)",
            primary_url="https://www.kaggle.com/datasets/ummerummanchaity/fors-emg-a-novel-semg-dataset",
            paper_doi_or_url="https://arxiv.org/abs/2409.07484",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality 8-ch forearm sEMG across 3 forearm orientations.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=19,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported (19 subjects × 12 gestures × 3 forearm orientations)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_in_abstract",
            channel_count="8 (MFI EMG electrodes: elbow + mid-forearm)",
            file_formats=["mat"],
            access_tier="open_registration",
            license="not_reported",
            clinical_or_task_labels=["12_hand_gestures", "3_forearm_orientations"],
            has_diagnostic_text=False,
            population_species="human (19 able-bodied subjects)",
            overlap_or_dedup_notes="Kaggle downloads require free registered Kaggle account → classified as open_registration. Kaggle HTML is JS-rendered (title verified HTTP 200), specs verified from arXiv:2409.07484 abstract.",
            verification_status="paper_only_needs_portal_check",
            evidence_excerpt="arXiv:2409.07484 abstract: 'nineteen able-bodied subjects performing twelve hand gestures in three forearm orientations--supination, rest, and pronation. Eight MFI EMG electrodes... publicly available in MATLAB format.' Kaggle HTTP 200.",
        ),
        # ==================== E. Facial / Orofacial / Silent Speech sEMG ====================
        make_rec(
            dataset_id="zenodo_silent_speech_gaddy",
            name="Silent Speech EMG (Gaddy & Klein, EMNLP 2020)",
            repository="Zenodo / GitHub",
            version_or_snapshot="v1.0 (zenodo.4064409)",
            primary_url="https://zenodo.org/records/4064409",
            paper_doi_or_url="https://arxiv.org/abs/2010.02960",
            modalities_present=["EMG", "Audio"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Paired facial sEMG + vocalized speech audio in `emg_data.tar.gz` (note silent articulation trials transfer audio targets from vocalized utterances via alignment).",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=None,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_in_zenodo_api",
            storage_gb_declared=sil_gb,
            sampling_rate_hz="not_reported_in_api",
            channel_count="not_reported_in_api",
            file_formats=["tar.gz"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["silent_speech", "vocalized_speech", "facial_emg_to_audio_text"],
            has_diagnostic_text=False,
            population_species="human (not quantified in Zenodo summary)",
            overlap_or_dedup_notes="Core benchmark for facial/orofacial silent speech sEMG. Companion MIT code: github.com/dgaddy/silent_speech (EMNLP 2020 + ACL 2021).",
            verification_status="api_tree_verified",
            evidence_excerpt="Zenodo 4064409 (concept 4064408): 1 file ('emg_data.tar.gz'), 3,919,507,637 bytes (3.9195 GB), cc-by-4.0. 'Facial electromyography recordings during both silent and vocalized speech... EMNLP 2020 (arxiv.org/abs/2010.02960).'",
        ),
        make_rec(
            dataset_id="bremen_emg_uka",
            name="EMG-UKA Corpus (Facial Speech Electromyography)",
            repository="University of Bremen CSL",
            version_or_snapshot="CorpusData download portal",
            primary_url="https://www.csl.uni-bremen.de/CorpusData/download.php?crps=EMG",
            paper_doi_or_url="https://doi.org/10.21437/Interspeech.2014-301",
            modalities_present=["EMG", "Audio"],
            is_multimodal=True,
            sync_evidence_level="L2_same_subject_or_session_name",
            sync_evidence_notes="Classic speech+facial-EMG corpus; portal shows registration form only (no machine-readable specs on download page), so hardware sync level conservatively capped at L2.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=None,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_on_portal (portal requires email registration to receive download link; verify full corpus PDF before sizing)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_on_portal",
            channel_count="not_reported_on_portal",
            file_formats=[],
            access_tier="open_registration",
            license="not_reported",
            clinical_or_task_labels=["emg_speech_recognition", "silent_audible_speech"],
            has_diagnostic_text=False,
            population_species="human",
            overlap_or_dedup_notes="Live portal HTTP 200 requires registration form (email/name/affiliation) → open_registration. ISCA Interspeech 2014 paper DOI verified via Crossref.",
            verification_status="paper_only_needs_portal_check",
            evidence_excerpt="csl.uni-bremen.de/CorpusData/download.php?crps=EMG (HTTP 200): 'Corpus Download Please register. You will receive a Link for direct download via email.' Crossref 10.21437/Interspeech.2014-301 (Wand & Schultz, Interspeech 2014).",
        ),
        make_rec(
            dataset_id="osf_myoverse_emg2speech",
            name="emg2speech: Orofacial sEMG-to-Speech (Healthy + ALS Patient)",
            repository="OSF (Box external storage) / GitHub",
            version_or_snapshot="OSF 65vbx (created 2026-04-17; ACL 2026)",
            primary_url="https://osf.io/65vbx/",
            paper_doi_or_url="https://doi.org/10.18653/v1/2026.acl-long.750",
            modalities_present=["EMG", "Audio"],
            is_multimodal=True,
            sync_evidence_level="L2_same_subject_or_session_name",
            sync_evidence_notes="GitHub README explicitly cautions `HuBERTLABELS.pkl ... (not synced to EMG)` for TTS targets, while `groundTruthAudioFiles.pkl` exists for healthy subject and ALS silent articulation is converted to speech.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=None,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_in_readme_or_osf_api (OSF displays 0B because files sit on external Box)",
            storage_gb_declared=None,
            sampling_rate_hz="not_reported_in_readme",
            channel_count="not_reported_in_readme",
            file_formats=["pkl", "txt"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["silent_speech_neuroprosthesis", "als_patient_speech", "orofacial_emg"],
            has_diagnostic_text=False,
            population_species="human (general corpus healthy subject + ALS participant)",
            overlap_or_dedup_notes="New ACL 2026 neuroprosthesis dataset (distinct from Gaddy & Klein). OSF node_license is empty (not_reported); Box external sizes hidden as 0B.",
            verification_status="api_tree_verified",
            evidence_excerpt="OSF API 65vbx (public=true, title='emg2audio', 2026-04-17). GitHub MyoVerse/emg2speech README: 'participant with amyotrophic lateral sclerosis (ALS), converting orofacial EMG recorded while she silently articulated speech into audio... GeneralCorpusData/DATA.pkl... HuBERTLABELS.pkl (not synced to EMG).' Crossref 10.18653/v1/2026.acl-long.750.",
        ),
        # ==================== F. Clinical Needle / Intramuscular EMG ====================
        make_rec(
            dataset_id="physionet_emgdb",
            name="Examples of Electromyograms (Clinical Needle EMG)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (emgdb)",
            primary_url="https://physionet.org/content/emgdb/1.0.0/",
            paper_doi_or_url="https://doi.org/10.13026/C24S3D",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single channel concentric needle intramuscular EMG (tibialis anterior).",
            recording_type="short_snapshot",
            raw_or_processed="preprocessed_declared",
            n_subjects=3,
            n_recordings=3,
            total_hours_declared=None,
            duration_basis="not_reported_exact (page states 'several seconds' per recording across 3 subjects)",
            storage_gb_declared=0.0051,
            sampling_rate_hz="4000 (recorded at 50000, downsampled to 4000)",
            channel_count="1 (25 mm concentric needle, tibialis anterior)",
            file_formats=["wfdb_dat_hea", "txt"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["healthy", "neuropathy_L5_radiculopathy", "myopathy_polymyositis"],
            has_diagnostic_text=False,
            population_species="human (3 males: 44y healthy, 62y neuropathy, 57y myopathy)",
            overlap_or_dedup_notes="Teaching/example benchmark only (frequently repurposed as NerveDamage). Note clinical diagnoses are case descriptions, not bulk clinical diagnostic text reports.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet emgdb/1.0.0: '25mm concentric needle electrode... tibialis anterior... 1) 44 year old man without history of neuromuscular disease; 2) 62 year old man... right L5 radiculopathy; 3) 57 year old man... polymyositis... recorded at 50 KHz and then downsampled to 4 KHz.' Size: 5.1 MB; ODC-By 1.0.",
        ),
        make_rec(
            dataset_id="mendeley_algiers_iemg",
            name="Algiers University Hospital Clinical Needle EMG (Healthy/Myopathy/Neuropathy)",
            repository="Mendeley Data",
            version_or_snapshot="v1 (10.17632/543xpjycj9.1)",
            primary_url="https://data.mendeley.com/datasets/543xpjycj9/1",
            paper_doi_or_url="https://doi.org/10.17632/543xpjycj9.1",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality clinical concentric needle intramuscular EMG (biceps brachii & deltoid); clinical diagnosis classes are labels, not a second waveform.",
            recording_type="epoched",
            raw_or_processed="raw_declared",
            n_subjects=241,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_in_mendeley_api",
            storage_gb_declared=None,
            sampling_rate_hz="32768",
            channel_count="2-ch headbox (deltoid & biceps brachii folders; exact ch/file not in API)",
            file_formats=["asc", "m"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["healthy_50", "myopathy_98", "neuropathy_93", "needle_iemg_diagnosis"],
            has_diagnostic_text=False,
            population_species="human (241 clinical participants: age 2-81)",
            overlap_or_dedup_notes="Largest verified open clinical needle/iEMG dataset found (191 patients + 50 controls!). Mendeley public API returned empty root file list (likely nested folders/JS rendering)—size remains null.",
            verification_status="api_tree_verified",
            evidence_excerpt="Mendeley API 543xpjycj9 v1 (CC BY 4.0): '241 participants... 50 healthy... 98 myopathy... 93 neuropathy... MATRIX LIGHT 2 channel EMG EP Headbox... disposable concentric needles... sampling frequency is 32768Hz... .asc files.'",
        ),
        # ==================== G. Lower-Limb Gait / Locomotion / Rehab ====================
        make_rec(
            dataset_id="physionet_semg_walking",
            name="Long-Lasting Ground Walking Lower-Limb sEMG (Di Nardo et al.)",
            repository="PhysioNet",
            version_or_snapshot="1.0.1 (semg)",
            primary_url="https://physionet.org/content/semg/1.0.1/",
            paper_doi_or_url="https://doi.org/10.1016/j.gaitpost.2022.09.047",
            modalities_present=["EMG", "Footswitch", "Goniometer"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Official page verbatim: 'All signals are recorded with a sampling rate of 2 kHz... by the multichannel recording system Step32... Footswitch, electrogoniometric, and sEMG signals are synchronized.'",
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=31,
            n_recordings=31,
            total_hours_declared=2.58,
            duration_basis="approx_declared (31 subjects × 'around 5 minutes' = ~155 min ≈ 2.58 h)",
            storage_gb_declared=0.427,
            sampling_rate_hz="2000",
            channel_count="10 sEMG (5/leg: GL, TA, RF, Ham, VL) + footswitch + goniometer",
            file_formats=["wfdb_dat_hea", "csv"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["level_ground_walking", "gait_events"],
            has_diagnostic_text=False,
            population_species="human (31 young able-bodied adults, age 20-30)",
            overlap_or_dedup_notes="Independent PhysioNet walking sEMG corpus (v1.0.1 fixed S01/S21 header signal order).",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet semg/1.0.1: '31 young (20 < age < 30) able-bodied subjects... around 5 minutes... 2 kHz... ten different leg muscles... Footswitch, electrogoniometric, and sEMG signals are synchronized.' Size: 427.0 MB; ODC-By 1.0.",
        ),
        make_rec(
            dataset_id="physionet_multimodal_gait",
            name="Multimodal Gait Dataset (EEG + 12-ch sEMG + IMU + Force Plates)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (multimodal-gait-dataset, published 2026-04-30)",
            primary_url="https://physionet.org/content/multimodal-gait-dataset/1.0.0/",
            paper_doi_or_url="https://doi.org/10.13026/r0ea-7161",
            modalities_present=["EMG", "EEG", "IMU", "Force_Plate"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Official page declares synchronized recordings of 19-ch dry EEG (300 Hz), 12-ch lower-limb sEMG (1000 Hz), 17 IMUs, and bilateral force plates across 3 treadmill speeds.",
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=59,
            n_recordings=177,
            total_hours_declared=2.95,
            duration_basis="nominal_protocol (59 subjects × 3 speeds × 1 min = 177 min = 2.95 h; page notes a small number of files absent)",
            storage_gb_declared=6.5,
            sampling_rate_hz="1000 (EMG); 300 (EEG)",
            channel_count="12 (sEMG) + 19 (EEG) + 17 IMUs + bilateral force plates",
            file_formats=["edf", "csv"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["treadmill_gait_3_speeds", "bmi_category", "brain_muscle_connectivity"],
            has_diagnostic_text=False,
            population_species="human (59 healthy adults: 22M/37F, mean age 24 ± 5)",
            overlap_or_dedup_notes="HIGH VALUE FOR MULTIBIOSIGNAL: rare open-direct synchronized EEG+EMG+IMU+FP dataset (published April 2026!). Cross-reference with eeg-other / multimodal-psg-eog to avoid double-counting in master synthesis.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet multimodal-gait-dataset/1.0.0 (2026-04-30): '59 healthy adults... three fixed treadmill speeds (0.5, 0.75, 1.0 m/s), with one minute... per condition... 19 scalp EEG (300 Hz)... 12 surface EMG... 17 IMUs... bilateral split-belt force plates.' Size: 6.5 GB; CC-BY-4.0.",
        ),
        make_rec(
            dataset_id="physionet_scai_sci_gait",
            name="SCAI-SCI Gait Dataset (Spinal Cord Injury Clinical Gait + sEMG)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (scai-sci-gait, published 2026-11-25)",
            primary_url="https://physionet.org/content/scai-sci-gait/1.0.0/",
            paper_doi_or_url="https://doi.org/10.13026/rjsm-p475",
            modalities_present=["EMG", "MoCap", "Force_Plate", "SMPL_Video_Pose"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="C3D files record 20 lower-body markers, two force plates (12 analog ch), and Noraxon Ultium wireless sEMG in the SAME analog stream (194 of 300 trials, 171 of 240 SCI patients).",
            recording_type="epoched",
            raw_or_processed="raw_declared",
            n_subjects=240,
            n_recordings=300,
            total_hours_declared=None,
            duration_basis="not_reported_total (300 C3D trials × 2.5-12.3 s; 194 trials/171 subjects have sEMG ≈ 0.13-0.66 h sEMG range)",
            storage_gb_declared=4.52,
            sampling_rate_hz="2000 nominal EMG (analog stream: 500-2000 Hz across trials)",
            channel_count="variable (TA, GL, BF, VM etc. in 194/300 C3D trials)",
            file_formats=["c3d", "npy", "mp4", "csv"],
            access_tier="credentialed_dua",
            license="PhysioNet Contributor Review Health Data License 1.5.0",
            clinical_or_task_labels=["spinal_cord_injury", "isncsci", "scim_iii", "spasticity", "10mwt_gait"],
            has_diagnostic_text=False,
            population_species="human (240 SCI adults, Swiss Paraplegic Centre)",
            overlap_or_dedup_notes="Storage 4.52 GB = MoCap_Data (218.5 MB) + SMPL_Data (3.7 GB) + SMPL_Videos (598.4 MB) listed in Data Description. True credentialed_dua: requires PhysioNet credentialing + CITI training + contributor review + DUA.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet scai-sci-gait/1.0.0 (2026-11-25): '240 adults with... SCI... 300 motion-capture trials (C3D... surface EMG in 194 trials [171 participants])... Noraxon Ultium... nominal rate 2000 Hz, recorded into the same analog stream... 2.5-12.3 s.' Access: credentialed user + CITI + contributor review.",
        ),
        make_rec(
            dataset_id="physionet_taichidb",
            name="Tai Chi, Physiological Complexity, and Healthy Aging (Gait + EMG)",
            repository="PhysioNet",
            version_or_snapshot="1.0.2 (taichidb)",
            primary_url="https://physionet.org/content/taichidb/1.0.2/",
            paper_doi_or_url="https://doi.org/10.13026/gq9q-rr81",
            modalities_present=["EMG", "Footswitch"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Official page verbatim: 'gait and EMG data were simultaneously recorded' using ME6000 (1500 Hz) + wireless FSR footswitches in WFDB format.",
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=87,
            n_recordings=398,
            total_hours_declared=None,
            duration_basis="not_reported_exact (10 min single-task + 90 s dual-task per visit; 60 RCT subjects at baseline/3mo/6mo + 27 experts baseline; 4 non-experts missing EMG)",
            storage_gb_declared=2.3,
            sampling_rate_hz="1500",
            channel_count="not_reported_on_page_snippet (lower-extremity agonist/antagonist)",
            file_formats=["wfdb_dat_hea", "csv"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["tai_chi_rct", "single_dual_task_walking", "healthy_aging", "longitudinal_6mo"],
            has_diagnostic_text=False,
            population_species="human (87 healthy older adults, age 50-79: 60 naive + 27 experts)",
            overlap_or_dedup_notes="Independent PhysioNet longitudinal intervention cohort (baseline/3mo/6mo). See EMG_Subset.csv for subjects with valid EMG.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet taichidb/1.0.2: '60 Tai Chi healthy naive subjects, aged 50-79... 27 healthy Tai Chi experts... simultaneously recorded... 10 minutes single-task... 90 seconds dual-task... 1500 Hz... RECORDS=398.' Size: 2.3 GB; ODC-By 1.0.",
        ),
        make_rec(
            dataset_id="physionet_plantar",
            name="Modulation of Plantar Pressure and Muscle During Gait",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (plantar)",
            primary_url="https://physionet.org/content/plantar/1.0.0/",
            paper_doi_or_url="https://doi.org/10.1371/journal.pone.0195309",
            modalities_present=["EMG", "Plantar_Pressure"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Official page: heel load-switch signals synchronized F-scan plantar pressure (50 Hz) and Biometrics SX230 EMG (1000 Hz).",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=20,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported (20 male adults × 10 m walk × 4 pre/post electrical stimulation trials)",
            storage_gb_declared=0.0178,
            sampling_rate_hz="1000 (EMG); 50 (Plantar pressure)",
            channel_count="2 (right gastrocnemius medialis & tibialis anterior)",
            file_formats=["txt"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["pre_post_es_gait", "plantar_pressure"],
            has_diagnostic_text=False,
            population_species="human (20 healthy male adults)",
            overlap_or_dedup_notes="Independent small PhysioNet biomechanics dataset.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet plantar/1.0.0: '20 healthy male adults... EMG activities were recorded from the right GM and TA... at 1,000 Hz... F-scan... at 50 Hz... synchronized between plantar pressure data and EMG data.' Size: 17.8 MB; ODC-By 1.0.",
        ),
        make_rec(
            dataset_id="figshare_lencioni_gait",
            name="Human Kinematic, Kinetic & EMG Gait/Stairs Dataset (Lencioni et al.)",
            repository="Figshare",
            version_or_snapshot="v1 (c.4494755.v1)",
            primary_url="https://figshare.com/collections/_/4494755",
            paper_doi_or_url="https://doi.org/10.1038/s41597-019-0323-z",
            modalities_present=["EMG", "MoCap", "Force_Plate"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Single SubjectX.mat container holds synchronized locomotor trials with KinFreq, GrfFreq, EMGfreq fields.",
            recording_type="epoched",
            raw_or_processed="mixed",
            n_subjects=50,
            n_recordings=50,
            total_hours_declared=None,
            duration_basis="not_reported (50 SubjectX.mat files + All_Subjects.zip, Demo_Anthro.xlsx, 2 .m scripts)",
            storage_gb_declared=len_gb,
            sampling_rate_hz="not_reported_in_collection_desc (stored in EMGfreq field)",
            channel_count="not_reported_in_collection_desc (dominant-leg muscles)",
            file_formats=["mat", "zip", "xlsx", "m"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=["level_walking_speeds", "toe_heel_walking", "stairs_asc_desc"],
            has_diagnostic_text=False,
            population_species="human (50 healthy subjects, age 6-72)",
            overlap_or_dedup_notes="Independent Scientific Data 2019 lifespan normative gait dataset.",
            verification_status="api_tree_verified",
            evidence_excerpt="Figshare collection 4494755 v1: 54 files, 0.5152 GB, CC0. '50 healthy subjects (age between 6 and 72 years) during level walking... toe- and heel-walking, stairs ascending and descending... both raw data and computed variables.'",
        ),
        make_rec(
            dataset_id="mendeley_camargo_lowerlimb",
            name="Camargo et al. 2021 Lower Limb Biomechanics (Parts 1-3, Georgia Tech EPIC)",
            repository="Mendeley Data",
            version_or_snapshot="Parts 1/2 v1 + Part 3 v2",
            primary_url="https://data.mendeley.com/datasets/fcgm3chfff/1",
            paper_doi_or_url="https://doi.org/10.1016/j.jbiomech.2021.110320",
            modalities_present=["EMG", "IMU", "Goniometer", "MoCap", "Force_Plate"],
            is_multimodal=True,
            sync_evidence_level="L2_same_subject_or_session_name",
            sync_evidence_notes="Multi-modal wearable + laboratory locomotion archive across 3 Mendeley Data records (AB06..AB30); exact hardware clock sync scheme not in Mendeley API summary.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=22,
            n_recordings=cam_files,
            total_hours_declared=None,
            duration_basis="not_reported_in_mendeley_api (23 zips across Parts 1-3; AB06..AB30)",
            storage_gb_declared=cam_gb,
            sampling_rate_hz="not_reported_in_mendeley_api",
            channel_count="not_reported_in_mendeley_api",
            file_formats=["zip"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["level_ground_walking", "treadmill", "stairs", "ramps", "transitions"],
            has_diagnostic_text=False,
            population_species="human (N=22 healthy subjects per official Georgia Tech EPIC page)",
            overlap_or_dedup_notes="Single dataset split across 3 Mendeley DOIs: Part 1 (10.17632/fcgm3chfff.1, 12 files, 10.08 GB) + Part 2 (10.17632/k9kvm5tn3f.1, 10 files, 10.67 GB) + Part 3 (10.17632/jj3r5f9pnf.2, 1 file, 4.66 GB). Verified N=22 on epic.gatech.edu/opensource-biomechanics-camargo-et-al/.",
            verification_status="api_tree_verified",
            evidence_excerpt="Mendeley APIs (all CC BY 4.0): fcgm3chfff.1 (10.0815 GB, 12 files), k9kvm5tn3f.1 (10.6655 GB, 10 files), jj3r5f9pnf.2 (4.6588 GB, 1 file); sum=25.4058 GB. EPIC page: 'The experiment consisted of N=22 healthy subjects performing locomotion trials... IMU, EMG and goniometers.' Crossref 10.1016/j.jbiomech.2021.110320.",
        ),
        make_rec(
            dataset_id="dryad_age_leg_emg",
            name="Leg Muscle sEMG During Treadmill Walking (Young vs Older Adults)",
            repository="Dryad / Zenodo",
            version_or_snapshot="Dryad mirror (10.5061/dryad.p937t)",
            primary_url="https://zenodo.org/records/4997261",
            paper_doi_or_url="https://doi.org/10.5061/dryad.p937t",
            modalities_present=["EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Single modality left leg surface EMG (VL, BF, GA, TA) described in Dryad/Zenodo abstract.",
            recording_type="continuous",
            raw_or_processed="unknown",
            n_subjects=35,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported_exact (35 subjects walked 5 min at 0.8x-1.2x preferred speed; exact number of speed trials not stated in abstract)",
            storage_gb_declared=dry_gb,
            sampling_rate_hz="not_reported_in_api",
            channel_count="4 (left VL, BF, GA, TA)",
            file_formats=["zip"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=["treadmill_walking_speeds", "aging_young_vs_older"],
            has_diagnostic_text=False,
            population_species="human (17 young + 18 older adults)",
            overlap_or_dedup_notes="Independent Dryad/Zenodo aging gait sEMG dataset discovered via live Zenodo API sweep.",
            verification_status="api_tree_verified",
            evidence_excerpt="Zenodo/Dryad 4997261 (10.5061/dryad.p937t): 5 files, 3,534,996,801 bytes (3.535 GB), cc-zero. 'Surface EMG was measured from the left vastus lateralis (VL), biceps femoris (BF), gastrocnemius (GA), and tibialis anterior (TA) in 17 young and 18 older adults as they walked on a treadmill for 5 minutes at 0.8x-1.2x of preferred speed.'",
        ),
        make_rec(
            dataset_id="uci_278_lowerlimb",
            name="UCI EMG Dataset in Lower Limb (Healthy vs Knee Abnormality)",
            repository="UCI ML Repository",
            version_or_snapshot="id=278 (donated 2014-02-04)",
            primary_url="https://archive.ics.uci.edu/dataset/278/emg+dataset+in+lower+limb",
            paper_doi_or_url="https://doi.org/10.24432/C5ZW3P",
            modalities_present=["EMG", "Goniometer"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Same Biometrics MWX8 datalogger acquires 4 sEMG + 1 knee goniometer channels at 1000 Hz (14-bit).",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=22,
            n_recordings=None,
            total_hours_declared=None,
            duration_basis="not_reported (132 instances reported; 22 subjects × 3 movements × ~5 reps)",
            storage_gb_declared=None,
            sampling_rate_hz="1000",
            channel_count="4 (RF, BF, VM, ST) + 1 goniometer",
            file_formats=["txt", "zip"],
            access_tier="open_direct",
            license="not_reported",
            clinical_or_task_labels=["knee_abnormality_11", "healthy_11", "gait", "leg_extension", "leg_flexion"],
            has_diagnostic_text=False,
            population_species="human (22 male subjects: 11 healthy + 11 knee abnormality)",
            overlap_or_dedup_notes="Independent UCI dataset; API license=None; static zip HTTP 200 without Content-Length.",
            verification_status="api_tree_verified",
            evidence_excerpt="UCI API id=278 (DOI 10.24432/C5ZW3P): '22 male subjects, 11 with different knee abnormalities... 4 electrodes (VM, ST, BF, RF) and the goniometer in the knee... MWX8... 14-bit resolution and sampling frequency of 1000Hz.'",
        ),
        # ==================== H. Multimodal Brain-Muscle / Wearable / OpenNeuro ====================
        make_rec(
            dataset_id="figshare_way_eeg_gal",
            name="WAY-EEG-GAL: Synchronized EEG + EMG + 3D Kinematics + Force (Grasp & Lift)",
            repository="Figshare",
            version_or_snapshot="v2 (c.988376.v2)",
            primary_url="https://figshare.com/collections/_/988376",
            paper_doi_or_url="https://doi.org/10.1038/sdata.2014.47",
            modalities_present=["EMG", "EEG", "3D_Kinematics", "Force_Torque"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Same per-participant dataset archives containing synchronized 32-ch EEG, 5-ch arm/hand EMG, 3D hand/object position, and bilateral contact plate force/torque across 3,936 trials.",
            recording_type="epoched",
            raw_or_processed="unknown",
            n_subjects=12,
            n_recordings=3936,
            total_hours_declared=None,
            duration_basis="not_reported (12 participant files × 328 grasp-and-lift trials = 3,936 trials)",
            storage_gb_declared=way_gb,
            sampling_rate_hz="not_reported_in_collection_desc",
            channel_count="5 (arm/hand EMG) + 32 (scalp EEG) + kinematics + force/torque",
            file_formats=["mat", "zip"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=["grasp_and_lift", "weight_friction_perturbation", "16_event_times", "18_behavior_measures"],
            has_diagnostic_text=False,
            population_species="human (12 participants)",
            overlap_or_dedup_notes="Cross-reference with multimodal-psg-eog / eeg-other so master synthesis does NOT double-count WAY-EEG-GAL!",
            verification_status="api_tree_verified",
            evidence_excerpt="Figshare collection 988376 v2: 12 articles/files, 10.3393 GB, CC0. 'Twelve participants... 3,936 trials... We recorded EEG (32 channels), EMG (five arm and hand muscles), the 3D position of both the hand and object, and force/torque at both contact plates.'",
        ),
        make_rec(
            dataset_id="physionet_scientisst_move",
            name="ScientISST MOVE: Wearable Multimodal (ECG+PPG+EDA+Bicep EMG+TEMP+ACC)",
            repository="PhysioNet",
            version_or_snapshot="1.0.1 (scientisst-move-biosignals)",
            primary_url="https://physionet.org/content/scientisst-move-biosignals/1.0.1/",
            paper_doi_or_url="https://doi.org/10.13026/hyxq-r919",
            modalities_present=["EMG", "ECG", "PPG", "EDA", "TEMP", "ACC"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="ScientISST-Chest and ScientISST-Forearm boards synchronously sample S1/S2/S3/S5/S7/S9 (incl. left bicep EMG) at 500 Hz; Empatica E4 streams are time-marked via initial event button in EDF+C files.",
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=17,
            n_recordings=51,
            total_hours_declared=10.48,
            duration_basis="approx_declared (17 subjects × 'average of 37 useful minutes' ≈ 10.48 h; n_recordings=17×3 EDF+C device files)",
            storage_gb_declared=0.4469,
            sampling_rate_hz="500 (ScientISST EMG/ECG/PPG/EDA/ACC); E4 lower (4-64 Hz)",
            channel_count="1 (left bicep sEMG) + 2 ECG + 2 PPG + 2 EDA + TEMP + 2×3-axis ACC",
            file_formats=["edf", "csv"],
            access_tier="open_direct",
            license="CC-BY-4.0",
            clinical_or_task_labels=["lift_chair", "greetings", "gesticulate", "jumps", "walk", "run"],
            has_diagnostic_text=False,
            population_species="human (17 healthy Caucasian adults: 10M/7F, median age 24)",
            overlap_or_dedup_notes="Cross-reference with ppg / multimodal-psg-eog (contains ECG+PPG+EDA+EMG). Useful for cross-modal denoising & motion artifact benchmarks.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet scientisst-move-biosignals/1.0.1: '17 healthy volunteers... average of 37 useful minutes of synchronised data... bicep Electromyography (EMG)... ScientISST-Chest and ScientISST-Forearm... synchronously sampling at 500 Hz... EDF+C.' Size: 446.9 MB; CC-BY-4.0.",
        ),
        make_rec(
            dataset_id="openneuro_ds005873_seizeit2",
            name="SeizeIT2 (OpenNeuro ds005873): Wearable Focal Epilepsy bte-EEG+ECG+EMG+IMU",
            repository="OpenNeuro (OVERLAP w/ openneuro-eeg)",
            version_or_snapshot="1.1.0 (ds005873)",
            primary_url="https://openneuro.org/datasets/ds005873",
            paper_doi_or_url="https://doi.org/10.1038/s41597-025-05580-x",
            modalities_present=["EMG", "EEG", "ECG", "IMU_ACC_GYR"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Same Byteflies Sensor Dot (`ECG/EMG SD` device) records chest ECG + left-deltoid EMG + ACC/GYR alongside `EEG SD` behind-the-ear EEG; EDF files organized in BIDS (cross-ref OpenNeuro R2: 2,804 emg, 2,804 ecg, 2,551 motion, 2,850 eeg).",
            recording_type="mixed",
            raw_or_processed="raw_declared",
            n_subjects=125,
            n_recordings=sz_on["emg_files"],
            total_hours_declared=11640.0,
            duration_basis="declared_in_readme ('around 11 640 hours of wearable data'; note OpenNeuro EEG sidecar did not declare continuous duration, and 3% lack ECG/EMG/motion)",
            storage_gb_declared=sz_gb,
            sampling_rate_hz="250 (README Sensor Dot); 256 (OpenNeuro EEG BIDS sidecar); 25 (IMU)",
            channel_count="1-pair left-deltoid EMG (exact per-file count not parsed) + ECG + bte-EEG + ACC/GYR",
            file_formats=["edf", "tsv", "json"],
            access_tier="open_direct",
            license="CC0",
            clinical_or_task_labels=["focal_epilepsy", "886_focal_seizures", "FA_FIA_FBTC_seizure_types"],
            has_diagnostic_text=False,
            population_species="human (125 adult & pediatric refractory epilepsy patients, 5 European EMUs)",
            overlap_or_dedup_notes="CRITICAL DEDUP: ALSO counted inside openneuro-eeg (ds005873 v1.1.0, 488-dataset master). ONLY OpenNeuro dataset with dedicated `emg/` files (2,804)! Excluded from non-OpenNeuro unique EMG subtotal to prevent double-counting. Discrepancy flagged: README says 250 Hz while EEG BIDS sidecar reports 256 Hz.",
            verification_status="api_tree_verified",
            evidence_excerpt="OpenNeuro GraphQL ds005873 v1.1.0: 8,556 files, 47,635,473,156 B, CC0. R2 完整调研证据.json: emg=2,804, ecg=2,804, motion=2,551, eeg=2,850, rates_hz=[256]. GitHub README: '125 patients... around 11 640 hours of wearable data... 886 focal seizures... two electrodes extended to the left deltoid muscle to measure EMG... 250 Hz.'",
        ),
        # ==================== I. Uterine EHG & MMG (Strictly Separated from Skeletal EMG) ====================
        make_rec(
            dataset_id="physionet_tpehgdb",
            name="TPEHG DB: Term-Preterm ElectroHysteroGram Database (Uterine EMG)",
            repository="PhysioNet",
            version_or_snapshot="1.0.1 (tpehgdb)",
            primary_url="https://physionet.org/content/tpehgdb/1.0.1/",
            paper_doi_or_url="https://doi.org/10.1007/s11517-008-0350-y",
            modalities_present=["EHG_Uterine_EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Uterine smooth-muscle EHG only (NOT skeletal muscle EMG); clinical metadata in .hea headers are labels/covariates, not a second physiological waveform.",
            recording_type="continuous",
            raw_or_processed="mixed",
            n_subjects=300,
            n_recordings=300,
            total_hours_declared=150.0,
            duration_basis="exact_protocol_arithmetic (300 records × 30 min = 150.0 h)",
            storage_gb_declared=0.2454,
            sampling_rate_hz="20",
            channel_count="3 bipolar EHG (S1-S3, each stored unfiltered + 3 bandpass copies = 12 cols)",
            file_formats=["wfdb_dat_hea"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["term_262", "preterm_38", "hypertension_header", "diabetes_header", "obstetrics"],
            has_diagnostic_text=False,
            population_species="human (300 pregnant women, UMC Ljubljana)",
            overlap_or_dedup_notes="UTERINE EHG (separate from skeletal EMG totals!). Drawn from the same 1997-2006 Ljubljana pool (~1,211 records) as tpehgt, icehg-ds, and e2tpehg-db—do NOT blindly sum across those 4! Headers include hypertension & diabetes fields.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet tpehgdb/1.0.1: '300 uterine EMG records from 300 pregnancies... 262 term... 38 preterm... 30 minutes... 20 samples per second... 3 channels... contains both the original and filtered signals... header files (.hea) include: hypertension; diabetes.' Size: 245.4 MB; ODC-By 1.0.",
        ),
        make_rec(
            dataset_id="physionet_tpehgt",
            name="TPEHGT DS: Term-Preterm EHG DataSet with Tocogram (Uterine EMG)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (tpehgt)",
            primary_url="https://physionet.org/content/tpehgt/1.0.0/",
            paper_doi_or_url="https://doi.org/10.1371/journal.pone.0202125",
            modalities_present=["EHG_Uterine_EMG", "Tocogram"],
            is_multimodal=True,
            sync_evidence_level="L3_shared_container_or_hardware_clock",
            sync_evidence_notes="Official page verbatim: 'three EHG signals accompanied by a simultaneously recorded external tocogram measuring mechanical uterine activity (TOCO signal)' in WFDB records.",
            recording_type="continuous",
            raw_or_processed="mixed",
            n_subjects=23,
            n_recordings=31,
            total_hours_declared=15.5,
            duration_basis="exact_protocol_arithmetic (31 records × 30 min = 15.5 h)",
            storage_gb_declared=0.0398,
            sampling_rate_hz="20 (protocol matching TPEHG DB; verify .hea)",
            channel_count="4 (3 bipolar EHG + 1 TOCO)",
            file_formats=["wfdb_dat_hea_atr"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["preterm_13", "term_13", "non_pregnant_5", "contraction_annotations"],
            has_diagnostic_text=False,
            population_species="human (18 pregnancies + 5 non-pregnant women, UMC Ljubljana)",
            overlap_or_dedup_notes="UTERINE EHG (separate from skeletal EMG totals!). Drawn from the same 1997-2006 Ljubljana pool as tpehgdb, icehg-ds, and e2tpehg-db.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet tpehgt/1.0.0: '26 four-signal 30-min uterine EHG records (8 preterm, 10 term pregnancies)... plus 5 non-pregnant... 3 EHG + external tocogram.' Size: 39.8 MB; ODC-By 1.0.",
        ),
        make_rec(
            dataset_id="physionet_icehg_ds",
            name="ICEHG DS: Induced & Cesarean Delivery EHG DataSet (Uterine EMG)",
            repository="PhysioNet",
            version_or_snapshot="1.0.1 (icehg-ds)",
            primary_url="https://physionet.org/content/icehg-ds/1.0.1/",
            paper_doi_or_url="https://doi.org/10.1038/s41597-023-02581-6",
            modalities_present=["EHG_Uterine_EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Uterine smooth-muscle EHG only (3-signal WFDB).",
            recording_type="continuous",
            raw_or_processed="mixed",
            n_subjects=91,
            n_recordings=126,
            total_hours_declared=63.0,
            duration_basis="exact_protocol_arithmetic (126 records × 30 min = 63.0 h)",
            storage_gb_declared=0.1156,
            sampling_rate_hz="20",
            channel_count="3 bipolar EHG",
            file_formats=["wfdb_dat_hea", "mat"],
            access_tier="open_direct",
            license="ODbL-1.0",
            clinical_or_task_labels=["induced_delivery", "cesarean_section", "induced_cesarean"],
            has_diagnostic_text=False,
            population_species="human (91 pregnancies, UMC Ljubljana)",
            overlap_or_dedup_notes="UTERINE EHG (separate from skeletal EMG totals!). Drawn from the same 1997-2006 Ljubljana 1,211-record pool as tpehgdb, tpehgt, and e2tpehg-db (different delivery modes: induced/cesarean).",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet icehg-ds/1.0.1: '126 three-signal 30-minute surface EHG records coming from 91 pregnancies... induced, cesarean, induced-cesarean.' Size: 115.6 MB; ODbL 1.0.",
        ),
        make_rec(
            dataset_id="physionet_e2tpehg_db",
            name="E2TPEHG DB: Enhanced & Enriched Term-Preterm EHG DataBase (Uterine EMG)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (e2tpehg-db, published 2026-12-14)",
            primary_url="https://physionet.org/content/e2tpehg-db/1.0.0/",
            paper_doi_or_url="https://doi.org/10.13026/f99d-ej15",
            modalities_present=["EHG_Uterine_EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Uterine smooth-muscle EHG only (4-signal record: 3 EHG + clinical table).",
            recording_type="continuous",
            raw_or_processed="mixed",
            n_subjects=400,
            n_recordings=537,
            total_hours_declared=268.5,
            duration_basis="exact_protocol_arithmetic (537 records × 30 min = 268.5 h)",
            storage_gb_declared=None,
            sampling_rate_hz="20",
            channel_count="4-signal (3 bipolar EHG matching TPEHG protocol)",
            file_formats=["wfdb_dat_hea"],
            access_tier="open_registration",
            license="PhysioNet Restricted Health Data License 1.5.0",
            clinical_or_task_labels=["preterm_80_records", "term_457_records", "longitudinal_23w_31w"],
            has_diagnostic_text=False,
            population_species="human (400 pregnancies, UMC Ljubljana)",
            overlap_or_dedup_notes="UTERINE EHG (separate from skeletal EMG totals!). Dec 2026 release re-evaluating the 1997-2006 Ljubljana 1,211-record pool and TPEHG DB (overlaps tpehgdb!). PhysioNet 'Restricted Access' requires registered account + DUA (no CITI listed → open_registration).",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet e2tpehg-db/1.0.0 (2026-12-14): '537 30-minute four-signal surface EHG records (coming from 400 pregnancies)... 80 preterm... 457 term... 36 preterm and 238 term records are longitudinal... rigorously re-evaluated... of the entire pool... and of the TPEHG DB.'",
        ),
        make_rec(
            dataset_id="physionet_ehgdb",
            name="Icelandic 16-Electrode Electrohysterogram Database (EHGDB)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (ehgdb)",
            primary_url="https://physionet.org/content/ehgdb/1.0.0/",
            paper_doi_or_url="https://doi.org/10.1038/sdata.2015.17",
            modalities_present=["EHG_Uterine_EMG"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Uterine 4×4 abdominal EHG grid only (tocograph annotations are event notes, not continuous multichannel TOCO waveform stated here).",
            recording_type="continuous",
            raw_or_processed="raw_declared",
            n_subjects=45,
            n_recordings=122,
            total_hours_declared=None,
            duration_basis="not_reported_exact (122 EHG recordings, RECORDS=123 incl. helper)",
            storage_gb_declared=3.7,
            sampling_rate_hz="200",
            channel_count="16 (4×4 abdominal monopolar grid)",
            file_formats=["wfdb_dat_hea_atr", "edf_orig"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["pregnancy_third_trimester", "labour_within_24h", "contraction_annotations"],
            has_diagnostic_text=False,
            population_species="human (45 pregnant Icelandic women)",
            overlap_or_dedup_notes="UTERINE EHG (separate from skeletal EMG totals!). Independent Icelandic cohort (NO overlap with Ljubljana EHG pool!).",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet ehgdb/1.0.0: '122 16-electrode EHG recordings performed on 45 pregnant Icelandic women... 4-by-4 configuration... sampling rate was 200 Hz... 16 bits.' Size: 3.7 GB; ODC-By 1.0. Sci Data 2:150017 (2015).",
        ),
        make_rec(
            dataset_id="physionet_mmgdb",
            name="MMG Database (Uterine Magnetomyography, 151-ch SARA SQUID)",
            repository="PhysioNet",
            version_or_snapshot="1.0.0 (mmgdb)",
            primary_url="https://physionet.org/content/mmgdb/1.0.0/",
            paper_doi_or_url="https://doi.org/10.13026/C2ZW95",
            modalities_present=["MMG_Magnetomyography"],
            is_multimodal=False,
            sync_evidence_level="L0_single_modality",
            sync_evidence_notes="Uterine magnetic field (MMG via superconducting SQUID, NOT electrical EMG!). Strictly separated in report.",
            recording_type="continuous",
            raw_or_processed="preprocessed_declared",
            n_subjects=25,
            n_recordings=26,
            total_hours_declared=None,
            duration_basis="range_declared (26 records × 10-20 min, typically ~20 min)",
            storage_gb_declared=0.2157,
            sampling_rate_hz="32 (recorded at 250, downsampled to 32)",
            channel_count="147-148 (from 151-ch SARA array)",
            file_formats=["wfdb_dat_hea"],
            access_tier="open_direct",
            license="ODC-By-1.0",
            clinical_or_task_labels=["labor_evaluation", "gestational_age", "days_to_delivery", "cervical_dilation"],
            has_diagnostic_text=False,
            population_species="human (25 pregnant women, UAMS triage)",
            overlap_or_dedup_notes="MAGNETOMYOGRAPHY (magnetic physics, NOT electrical EMG; uterine smooth muscle!). Excluded from skeletal EMG totals. Headers include BMI, race, cervical dilation, days to delivery.",
            verification_status="primary_page_verified",
            evidence_excerpt="PhysioNet mmgdb/1.0.0: 'uterine magnetomyographic (MMG) signals recorded using the 151 channel SARA... 25 subjects... original 250Hz data was downsampled to 32 Hz, bandpass filtered (0.1-1 Hz)... 147 to 148 channels... 10 and 20 minutes.' Size: 215.7 MB; RECORDS=26; ODC-By 1.0.",
        ),
    ]
    return records


def validate_records(records: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    for i, r in enumerate(records):
        keys = list(r.keys())
        if keys != REQUIRED_FIELDS:
            missing = [k for k in REQUIRED_FIELDS if k not in r]
            extra = [k for k in keys if k not in REQUIRED_FIELDS]
            errors.append(f"row[{i}] schema mismatch missing={missing} extra={extra}")
        did = r.get("dataset_id")
        if not isinstance(did, str) or not did.strip():
            errors.append(f"row[{i}] empty dataset_id")
        elif did in seen_ids:
            errors.append(f"row[{i}] duplicate dataset_id={did}")
        seen_ids.add(str(did))

        if r.get("primary_modality") != "EMG":
            errors.append(f"{did}: primary_modality={r.get('primary_modality')!r} != 'EMG'")
        if r.get("sync_evidence_level") not in SYNC_ENUM:
            errors.append(f"{did}: invalid sync_evidence_level={r.get('sync_evidence_level')!r}")
        if r.get("sync_evidence_level") == "L4_waveform_verified_sync":
            errors.append(f"{did}: L4_waveform_verified_sync forbidden without waveform inspection")
        if r.get("recording_type") not in RECORDING_ENUM:
            errors.append(f"{did}: invalid recording_type={r.get('recording_type')!r}")
        if r.get("raw_or_processed") not in RAW_ENUM:
            errors.append(f"{did}: invalid raw_or_processed={r.get('raw_or_processed')!r}")
        if r.get("access_tier") not in ACCESS_ENUM:
            errors.append(f"{did}: invalid access_tier={r.get('access_tier')!r}")
        if r.get("verification_status") not in VERIFY_ENUM:
            errors.append(f"{did}: invalid verification_status={r.get('verification_status')!r}")

        lic = r.get("license")
        if not isinstance(lic, str) or not lic.strip():
            errors.append(f"{did}: license must be non-empty string (use 'not_reported' if absent), got {lic!r}")

        for bf in BOOL_FIELDS:
            if not isinstance(r.get(bf), bool):
                errors.append(f"{did}: {bf} must be bool, got {type(r.get(bf)).__name__}")
        for lf in LIST_FIELDS:
            if not isinstance(r.get(lf), list):
                errors.append(f"{did}: {lf} must be list")

        mods = r.get("modalities_present") or []
        is_mm = r.get("is_multimodal")
        sync = r.get("sync_evidence_level")
        if is_mm is False and (sync != "L0_single_modality" or len(mods) > 1):
            errors.append(f"{did}: is_multimodal=False conflicts with sync={sync}, modalities={mods}")
        if is_mm is True and (sync == "L0_single_modality" or len(mods) < 2):
            errors.append(f"{did}: is_multimodal=True conflicts with sync={sync}, modalities={mods}")

        ex = r.get("evidence_excerpt")
        if not isinstance(ex, str) or len(ex.strip()) < 30:
            errors.append(f"{did}: evidence_excerpt missing or too short (<30 chars)")
        url = r.get("primary_url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            errors.append(f"{did}: invalid primary_url={url!r}")
        if not isinstance(r.get("verified_utc"), str) or not r["verified_utc"].startswith("2026-12-"):
            errors.append(f"{did}: invalid verified_utc={r.get('verified_utc')!r}")
        for nf in ("n_subjects", "n_recordings"):
            v = r.get(nf)
            if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
                errors.append(f"{did}: invalid int {nf}={v!r}")
        for ff in ("total_hours_declared", "storage_gb_declared"):
            v = r.get(ff)
            if v is not None and (
                not isinstance(v, (int, float))
                or isinstance(v, bool)
                or not math.isfinite(float(v))
                or float(v) < 0
            ):
                errors.append(f"{did}: invalid numeric {ff}={v!r}")
    return errors


def compute_summary_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    skeletal = [r for r in records if r["dataset_id"] not in UTERINE_ALL_IDS]
    skeletal_no_on = [r for r in skeletal if r["dataset_id"] not in OPENNEURO_OVERLAP_IDS]
    ehg = [r for r in records if r["dataset_id"] in UTERINE_EHG_IDS]
    mmg = [r for r in records if r["dataset_id"] in UTERINE_MMG_IDS]

    def sum_field(rows: list[dict[str, Any]], field: str) -> float:
        return round(sum(float(r[field]) for r in rows if r[field] is not None), 2)

    def count_nonnull(rows: list[dict[str, Any]], field: str) -> int:
        return sum(1 for r in rows if r[field] is not None)

    return {
        "total_entries": len(records),
        "skeletal_speech_needle_incl_seizeit2": len(skeletal),
        "skeletal_speech_needle_excl_openneuro": len(skeletal_no_on),
        "uterine_ehg_entries": len(ehg),
        "uterine_mmg_entries": len(mmg),
        "openneuro_overlap_entries": sum(1 for r in records if r["dataset_id"] in OPENNEURO_OVERLAP_IDS),
        "by_access_tier_all": dict(sorted(Counter(r["access_tier"] for r in records).items())),
        "by_access_tier_skeletal_no_on": dict(sorted(Counter(r["access_tier"] for r in skeletal_no_on).items())),
        "by_raw_or_processed_all": dict(sorted(Counter(r["raw_or_processed"] for r in records).items())),
        "by_recording_type_all": dict(sorted(Counter(r["recording_type"] for r in records).items())),
        "by_sync_level_all": dict(sorted(Counter(r["sync_evidence_level"] for r in records).items())),
        "by_verification_status_all": dict(sorted(Counter(r["verification_status"] for r in records).items())),
        "multimodal_count_all": sum(1 for r in records if r["is_multimodal"]),
        "multiday_multisession_count_all": sum(1 for r in records if r["dataset_id"] in MULTIDAY_MULTISESSION_IDS),
        "has_diagnostic_text_count_all": sum(1 for r in records if r["has_diagnostic_text"]),
        "null_license_count": sum(1 for r in records if r["license"] is None),
        "not_reported_license_count": sum(1 for r in records if r["license"] == "not_reported"),
        "L4_count": sum(1 for r in records if r["sync_evidence_level"] == "L4_waveform_verified_sync"),
        "declared_subjects_reported_n_skeletal_no_on": count_nonnull(skeletal_no_on, "n_subjects"),
        "declared_subjects_raw_sum_skeletal_no_on": sum(r["n_subjects"] for r in skeletal_no_on if r["n_subjects"] is not None),
        "declared_hours_reported_n_skeletal_no_on": count_nonnull(skeletal_no_on, "total_hours_declared"),
        "declared_hours_sum_skeletal_no_on": sum_field(skeletal_no_on, "total_hours_declared"),
        "declared_hours_sum_skeletal_incl_seizeit2": sum_field(skeletal, "total_hours_declared"),
        "declared_gb_reported_n_skeletal_no_on": count_nonnull(skeletal_no_on, "storage_gb_declared"),
        "declared_gb_sum_skeletal_no_on": sum_field(skeletal_no_on, "storage_gb_declared"),
        "declared_gb_sum_skeletal_no_on_open_direct": sum_field(
            [r for r in skeletal_no_on if r["access_tier"] == "open_direct"], "storage_gb_declared"
        ),
        "declared_gb_sum_all": sum_field(records, "storage_gb_declared"),
        "declared_hours_sum_ehg_ljubljana_naive_sum": sum_field(
            [r for r in ehg if r["dataset_id"] in LJUBLJANA_POOL_IDS], "total_hours_declared"
        ),
        "declared_gb_sum_uterine_all": sum_field(ehg + mmg, "storage_gb_declared"),
        "category_counts": {k: len(v) for k, v in CATEGORY_MAP.items()},
    }


def write_jsonl(records: list[dict[str, Any]], path: Path) -> None:
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n"
    path.write_bytes(text.encode("utf-8"))


def write_tsv(records: list[dict[str, Any]], path: Path) -> None:
    lines = ["\t".join(REQUIRED_FIELDS)]
    for r in records:
        row_cells = []
        for col in REQUIRED_FIELDS:
            val = r[col]
            if val is None:
                s = ""
            elif isinstance(val, bool):
                s = "true" if val else "false"
            elif isinstance(val, list):
                s = json.dumps(val, ensure_ascii=False)
            else:
                s = str(val).replace("\t", " ").replace("\r", " ").replace("\n", " ")
            row_cells.append(s)
        lines.append("\t".join(row_cells))
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def parse_tsv_back(path: Path) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"UTF-8 BOM detected in {path}")
    text = raw.decode("utf-8")
    reader = csv.DictReader(text.splitlines(), delimiter="\t")
    if reader.fieldnames != REQUIRED_FIELDS:
        raise ValueError(f"TSV header mismatch: {reader.fieldnames}")
    out = []
    for row in reader:
        rec: dict[str, Any] = {}
        for col in REQUIRED_FIELDS:
            s = row[col]
            if col in BOOL_FIELDS:
                rec[col] = s == "true"
            elif col in LIST_FIELDS:
                rec[col] = json.loads(s)
            elif col in ("n_subjects", "n_recordings"):
                rec[col] = None if s == "" else int(s)
            elif col in ("total_hours_declared", "storage_gb_declared"):
                rec[col] = None if s == "" else float(s)
            else:
                rec[col] = None if s == "" else s
        out.append(rec)
    return out


def check_jsonl_tsv_parity(jsonl_p: Path, tsv_p: Path) -> list[str]:
    errs = []
    jb = jsonl_p.read_bytes()
    tb = tsv_p.read_bytes()
    if jb.startswith(b"\xef\xbb\xbf"):
        errs.append("JSONL has UTF-8 BOM")
    if tb.startswith(b"\xef\xbb\xbf"):
        errs.append("TSV has UTF-8 BOM")
    if errs:
        return errs
    jrows = [json.loads(ln) for ln in jb.decode("utf-8").splitlines() if ln.strip()]
    trows = parse_tsv_back(tsv_p)
    if len(jrows) != len(trows):
        errs.append(f"Row count mismatch JSONL={len(jrows)} TSV={len(trows)}")
        return errs
    for i, (jr, tr) in enumerate(zip(jrows, trows)):
        for col in REQUIRED_FIELDS:
            if jr[col] != tr[col]:
                errs.append(f"Mismatch row {i} ({jr['dataset_id']}) col={col}: JSONL={jr[col]!r} TSV={tr[col]!r}")
    return errs


def extract_md_summary_json(md_path: Path) -> dict[str, Any]:
    raw = md_path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError("MD has UTF-8 BOM")
    txt = raw.decode("utf-8")
    m = re.search(
        r"<!-- SUMMARY_STATS_JSON:BEGIN -->\s*```json\s*(\{.*?\})\s*```\s*<!-- SUMMARY_STATS_JSON:END -->",
        txt,
        re.S,
    )
    if not m:
        raise ValueError("SUMMARY_STATS_JSON block missing in Markdown")
    return json.loads(m.group(1))


def check_md_integrity(md_path: Path, records: list[dict[str, Any]], stats: dict[str, Any]) -> list[str]:
    errs = []
    raw = md_path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errs.append("MD has UTF-8 BOM")
        return errs
    txt = raw.decode("utf-8")
    try:
        md_stats = extract_md_summary_json(md_path)
    except Exception as e:
        return [str(e)]
    if md_stats != stats:
        for k in sorted(set(stats) | set(md_stats)):
            if stats.get(k) != md_stats.get(k):
                errs.append(f"MD stats mismatch {k}: expected={stats.get(k)!r} md={md_stats.get(k)!r}")
    for r in records:
        if r["dataset_id"] not in txt:
            errs.append(f"MD missing dataset_id={r['dataset_id']}")
    # Check relative markdown links resolve on disk
    for m in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", txt):
        href = m.group(1).strip()
        if href.startswith(("http://", "https://", "mailto:", "#")):
            continue
        rel = href.split("#")[0]
        if rel and not (md_path.parent / rel).exists():
            errs.append(f"Broken relative Markdown link: {href}")
    return errs


def render_table_rows(rows: list[dict[str, Any]]) -> str:
    lines = [
        "| dataset_id | 数据集名称 | 仓库 / 入口 | 受试者 | 记录/文件数 | 声明时长 (h) | 容量 (GB) | 采样率 (Hz) | 通道数 | 权限 | 许可 | 原始/处理 | 同步 | 跨天 |",
        "|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        sub = str(r["n_subjects"]) if r["n_subjects"] is not None else "未披露"
        rec_n = str(r["n_recordings"]) if r["n_recordings"] is not None else "未披露"
        hrs = f"{r['total_hours_declared']:.2f}" if r["total_hours_declared"] is not None else "未披露"
        gb = f"{r['storage_gb_declared']:.2f}" if r["storage_gb_declared"] is not None else "未披露"
        multiday = "是" if r["dataset_id"] in MULTIDAY_MULTISESSION_IDS else "否"
        sync_short = r["sync_evidence_level"].split("_")[0]
        name_esc = r["name"].replace("|", "/")
        repo_link = f"[{r['repository']}]({r['primary_url']})"
        lines.append(
            f"| `{r['dataset_id']}` | {name_esc} | {repo_link} | {sub} | {rec_n} | {hrs} | {gb} | {r['sampling_rate_hz']} | {r['channel_count']} | `{r['access_tier']}` | `{r['license']}` | `{r['raw_or_processed']}` | `{sync_short}` | {multiday} |"
        )
    return "\n".join(lines)


def render_markdown(records: list[dict[str, Any]], stats: dict[str, Any], cache: dict[str, Any]) -> str:
    by_id = {r["dataset_id"]: r for r in records}
    on_xref = cache["openneuro_emg_crossref"]
    gni_csv = cache["meta_gni_corpus_stats"]
    pn_idx = cache["physionet_catalog_index"]

    cat_titles = {
        "A_Meta_Neuromotor_Wristband": "3.1 大规模腕带/神经运动交互 sEMG（Meta Reality Labs / CTRL-labs）",
        "B_HD_sEMG_Grids": "3.2 高密度表面肌电网格 HD-sEMG（64–448 通道）",
        "C_Ninapro_Prosthetics": "3.3 Ninapro 多模态假肢控制系列（DB1–DB8, DB10；DB9 见排除表）",
        "D_Sparse_Forearm_Wrist_Gesture": "3.4 稀疏前臂/腕部手势与多天 sEMG（4–28 通道）",
        "E_Facial_Speech_sEMG": "3.5 面部/口面部与无声语音 sEMG",
        "F_Clinical_Needle_iEMG": "3.6 临床针电极/肌内 EMG（神经病变 / 肌病）",
        "G_LowerLimb_Gait_Rehab": "3.7 下肢步态/运动/康复 EMG",
        "H_Multimodal_BrainMuscle_Wearable": "3.8 跨模态脑-肌同步与可穿戴库（含 OpenNeuro 重叠标记）",
        "I_Uterine_EHG_and_MMG": "3.9 子宫平滑肌电 EHG 与磁肌图 MMG（与骨骼肌 sEMG 严格分账）",
    }

    sec_tables = []
    for ck, ids in CATEGORY_MAP.items():
        rows = [by_id[i] for i in ids]
        sec_tables.append(f"### {cat_titles[ck]}（{len(rows)} 套）\n\n{render_table_rows(rows)}\n")

    # Build OpenNeuro 36 aux EMG summary table (read-only verified R2)
    aux_rows = on_xref["eeg_with_aux_emg_datasets"]
    aux_lines = [
        "| dataset_id | tag | 名称 | 受试者 | EMG 记录数 | 同文件其他辅助通道 | 连续声明 (h) | 采样率 (Hz) |",
        "|---|---|---|---:|---:|---|---:|---|",
    ]
    for a in aux_rows:
        nm = (a["name"] or "").replace("\n", " ").replace("|", "/")[:65]
        other_aux = ", ".join(f"{k}:{v}" for k, v in sorted(a["all_aux"].items()))
        hz = ", ".join(str(x) for x in (a.get("rates_hz") or []))
        aux_lines.append(
            f"| [`{a['id']}`](https://openneuro.org/datasets/{a['id']}) | {a['tag']} | {nm} | {a['subjects']} | {a['emg_records']} | {other_aux} | {a['continuous_hrs']:.2f} | {hz} |"
        )
    aux_table = "\n".join(aux_lines)

    stats_json = json.dumps(stats, ensure_ascii=False, indent=2)

    md = f"""# EMG（表面/肌内肌电、EHG 与 MMG）公开数据集全量调研报告

> 审计日期：`2026-12-22`（UTC+8；采集时间戳 `{VERIFIED_UTC}`）
> 核验原则：**零幻觉 / 一手溯源 / 不下载波形**。全部条目均由可复现脚本 [`audit_emg.py`](audit_emg.py) 基于 `_cache/` 中的实时网页/API/S3 `HEAD`/Crossref 原始响应生成，数据文件 [`emg_datasets.jsonl`](emg_datasets.jsonl) 与 [`emg_datasets.tsv`](emg_datasets.tsv) 满足统一 30 字段 Schema 无损一致。
> 权限映射说明：PhysioNet 标注为 `"Restricted Access"` 但**仅需注册账号并在线签署 DUA、页面未列 CITI 资质审查**的数据集（`hand-kinematics-semg`、`e2tpehg-db`）以及需免费账号的 Kaggle（`FORS-EMG`）、邮件注册的 `EMG-UKA` 归入 `open_registration`；PhysioNet `"Contributor Review"` 且明确要求 **CITI 培训 + 资质认证 + 作者审核**的 `scai-sci-gait` 归入 `credentialed_dua`。`storage_gb_declared` 汇总混含十进制 GB（S3/Zenodo/Figshare/Mendeley/Dataverse/HF/Dryad 精确字节÷`1e9`）与 PhysioNet 页面标称 GB/MB。

## 1. 核心结论（先看数字与口径边界）

- **全表收录 {stats['total_entries']} 套**：包含 **{stats['skeletal_speech_needle_incl_seizeit2']} 套骨骼肌/面部语音/临床针电极/步态/脑-肌库**（其中 {stats['openneuro_overlap_entries']} 套 `openneuro_ds005873_seizeit2` **与 `openneuro-eeg` 重叠**，去重后独立非 OpenNeuro **{stats['skeletal_speech_needle_excl_openneuro']} 套**）、**{stats['uterine_ehg_entries']} 套子宫平滑肌电 EHG** 与 **{stats['uterine_mmg_entries']} 套子宫磁肌图 MMG**（物理传感器不同，均与骨骼肌严格分账）。
- **真正撑起大规模预训练的公开核心库（十亿级采样点 / 百 GB 级）**：
  1. **Meta Reality Labs 腕带 sEMG 三件套（合计 928.33 GB S3 原包，均 `CC-BY-NC-*`，高通滤波/未明）**：`emg2pose`（462.82 GB，193 人 / **370.00 h** / 2 kHz / 16 ch + 26 相机手部 MoCap）、`emg2qwerty`（308.38 GB，108 人 / **346.00 h** / 2 kHz / 32 ch 双腕）、`generic-neuromotor-interface` *Nature* 2025（**157.12 GB** = wrist 49.10 + discrete_gestures 33.36 + handwriting 74.66，300 任务人槽位，CSV 有限分段下界 ≥**76.24 h**，含 `handwriting` `end=inf` 未计入）。
  2. **高密度 HD-sEMG 网格库（合计 >660 GB）**：`CEMHSEY`（Zenodo 两部分合计 **{by_id['zenodo_cemhsey']['storage_gb_declared']:.2f} GB**，多天连续采集，*Sci Data* 2025）、`Hyser v2.0.0`（**142.80 GB**，20 人 × 2 天，256 ch，ODC-By）、`Malešević 65 手势`（**140.74 GB**，20 人，128 ch，CC0）、`HD-FW KIN`（**113.90 GB**，21 人 × 3 会话，**448 ch**，需在线注册 DUA）、`RPC-Net v3`（**25.53 GB**，32 人槽位，干/湿电极）、`FlexWear-HD`（**7.90 GB**，13 人 × 2 会话，64 ch @ 4 kHz）。
  3. **多模态假肢/癫痫/步态特色库**：`Ninapro DB10 / MeganePro`（Harvard Dataverse **{by_id['ninapro_db10_meganepro']['storage_gb_declared']:.2f} GB**，含大量第一视角视频与眼动）、`Camargo 2021`（Mendeley 三部分 **{by_id['mendeley_camargo_lowerlimb']['storage_gb_declared']:.2f} GB**）、`SeizeIT2 / ds005873`（OpenNeuro CC0，125 例局灶癫痫患者，README 声明 **~11,640 h** 可穿戴 bte-EEG+ECG+左三角肌 EMG+IMU，**与 OpenNeuro EEG 线重叠防重算**！）。
- **绝对稀缺项（重要科研提示）**：
  - **临床针电极/肌内 EMG 极少**：全网仅核实到 `Algiers`（241 例：50 正常 / 98 肌病 / 93 神经病变，32,768 Hz，CC BY 4.0）和教学级 `emgdb`（3 例，5.1 MB）；**无大规模附带自由文本诊断报告的公开 EMG 库**（`has_diagnostic_text = {stats['has_diagnostic_text_count_all']}`）。
  - **真正跨模态脑-肌同步（EEG + EMG）公开库很少**：独立库仅 `PhysioNet multimodal-gait-dataset`（2026-04，59 人，19 EEG + 12 sEMG + 17 IMU + 力台，CC-BY-4.0）、`WAY-EEG-GAL`（12 人，32 EEG + 5 EMG + 3D 运动学 + 抓握力，CC0）、`SeizeIT2`（125 患者，OpenNeuro 重叠）及 36 套含同文件 `EMG` 辅助通道的 OpenNeuro EEG 库（详见第 5 节）。
  - **电极偏移/跨天稳健性黄金库**：全表 **{stats['multiday_multisession_count_all']} 套**明确包含跨天或多会话重复采集（代表：`GRABMyo` 43 人 × 3 天 + `GRABMyoFlow` 20 新人 × 3 天、`CEMHSEY` 连续多天、`Ninapro DB6` 10 人 × 5 天 × 2 次、`Hyser` 20 人 × 2 天、`RPC-Net DS2` 16 人 × 2 次、`FlexWear-HD` 13 人 × 2 次）。
- **严防过度声称与重复计算**：
  - **零 `L4_waveform_verified_sync`**：未下载波形，最高仅标 `L3_shared_container_or_hardware_clock`（文档/容器声明同步）。
  - **`Ninapro DB9` 已剔出 EMG 主表**：经核实为复用 DB1/DB2/DB5 的 77 名受试者标定运动学手套数据，不含独立 sEMG。
  - **Ljubljana 子宫 EHG 池 4 库同源**（1997–2006 年约 1,211 条母池）：`tpehgdb`（300 条 / 150.0 h）、`tpehgt`（31 条 / 15.5 h）、`icehg-ds`（126 条 / 63.0 h）与 2026-12 新发布的 `e2tpehg-db`（537 条 / 268.5 h）**严禁直接相加**！

## 2. 汇总统计与可机审口径（JSONL == TSV == MD）

| 口径维度 | 数值 | 说明 |
|---|---:|---|
| 全表总条目数 | {stats['total_entries']} | Skeletal/Speech/Needle/Rehab 46 + EHG 5 + MMG 1 |
| 独立非 OpenNeuro 骨骼肌/语音/针电极/步态 | {stats['skeletal_speech_needle_excl_openneuro']} | 已剔除 6 套子宫 EHG/MMG 与 1 套 `ds005873`（SeizeIT2） |
| ├─ 受试者简单求和（{stats['declared_subjects_reported_n_skeletal_no_on']}/{stats['skeletal_speech_needle_excl_openneuro']} 套已报） | ≥{stats['declared_subjects_raw_sum_skeletal_no_on']} | 含 Meta GNI 300 槽位与 Ninapro/Meta 潜在跨库重叠，仅作量级上界参考 |
| ├─ 已报时长求和（{stats['declared_hours_reported_n_skeletal_no_on']}/{stats['skeletal_speech_needle_excl_openneuro']} 套已报） | ≥{stats['declared_hours_sum_skeletal_no_on']:.2f} h | 含 `emg2pose` 370 + `emg2qwerty` 346 + `GNI` ≥76.24 + `GRABMyo` 20.07 等；大量手势库未披露总时长 |
| ├─ 已报容量求和（{stats['declared_gb_reported_n_skeletal_no_on']}/{stats['skeletal_speech_needle_excl_openneuro']} 套已报） | ≥{stats['declared_gb_sum_skeletal_no_on']:.2f} GB | 含 `open_direct` 直下 ≥{stats['declared_gb_sum_skeletal_no_on_open_direct']:.2f} GB（注：DB10/Camargo/PutEMG 含视频/运动学） |
| 若含 `SeizeIT2 (ds005873)`（与 OpenNeuro 重叠） | ≥{stats['declared_hours_sum_skeletal_incl_seizeit2']:.2f} h | README 声明 ~11,640 h，须在跨模态总表去重 |
| 子宫 EHG（5）+ MMG（1）已报容量 | {stats['declared_gb_sum_uterine_all']:.2f} GB | 卢布尔雅那 4 库表面合计 {stats['declared_hours_sum_ehg_ljubljana_naive_sum']:.2f} h（母池重叠，禁盲加） |
| 权限分布（全 52 套） | `open_direct={stats['by_access_tier_all'].get('open_direct',0)}` / `open_registration={stats['by_access_tier_all'].get('open_registration',0)}` / `credentialed_dua={stats['by_access_tier_all'].get('credentialed_dua',0)}` / `restricted_application={stats['by_access_tier_all'].get('restricted_application',0)}` | 独立骨骼肌（45 套）中 `open_direct={stats['by_access_tier_skeletal_no_on'].get('open_direct',0)}` |
| 原始 vs 预处理（全 52 套） | `raw_declared={stats['by_raw_or_processed_all'].get('raw_declared',0)}` / `preprocessed_declared={stats['by_raw_or_processed_all'].get('preprocessed_declared',0)}` / `mixed={stats['by_raw_or_processed_all'].get('mixed',0)}` / `derivative_declared={stats['by_raw_or_processed_all'].get('derivative_declared',0)}` / `unknown={stats['by_raw_or_processed_all'].get('unknown',0)}` | Meta `emg2pose`/`emg2qwerty` 代码证实已高通滤波，诚实标为 `preprocessed_declared` |
| 多模态 vs 单模态（全 52 套） | 多模态 {stats['multimodal_count_all']} / 单模态 {stats['total_entries'] - stats['multimodal_count_all']} | 仅计真实共采第二物理波形/运动学/音视频模态；临床标签不计多模态 |
| 同步证据等级（全 52 套） | `L3={stats['by_sync_level_all'].get('L3_shared_container_or_hardware_clock',0)}` / `L2={stats['by_sync_level_all'].get('L2_same_subject_or_session_name',0)}` / `L1={stats['by_sync_level_all'].get('L1_same_dataset_unlinked',0)}` / `L0={stats['by_sync_level_all'].get('L0_single_modality',0)}` / `L4={stats['L4_count']}` | 未下波形实测，零 `L4` |
| 许可为空 / 未披露 | `null={stats['null_license_count']}` / `not_reported={stats['not_reported_license_count']}` | 严格禁 `null`，缺项统一写 `not_reported` |

### Meta `generic-neuromotor-interface` 实时 S3 元数据对账（`*_corpus.csv`）

| 任务子集 | 独立用户数 | HDF5 文件数 | CSV 行/分段数 | 有限时长分段数 | 有限时长合计 (h) | S3 tar 精确字节 / GB |
|---|---:|---:|---:|---:|---:|---:|
| `discrete_gestures` | {gni_csv['discrete_gestures']['distinct_users']} | {gni_csv['discrete_gestures']['distinct_hdf5']} | {gni_csv['discrete_gestures']['rows']} | {gni_csv['discrete_gestures']['finite_dur_n']} | {gni_csv['discrete_gestures']['total_hours_finite']:.2f} | 33.36 GB |
| `wrist` | {gni_csv['wrist']['distinct_users']} | {gni_csv['wrist']['distinct_hdf5']} | {gni_csv['wrist']['rows']} | {gni_csv['wrist']['finite_dur_n']} | {gni_csv['wrist']['total_hours_finite']:.2f} | 49.10 GB |
| `handwriting` | {gni_csv['handwriting']['distinct_users']} | {gni_csv['handwriting']['distinct_hdf5']} | {gni_csv['handwriting']['rows']} | {gni_csv['handwriting']['finite_dur_n']}（全部 `end=inf`） | 未披露 | 74.66 GB |

> 注：网上二手帖子曾声称 GNI 总计 263 h；实盘拉取官方 S3 `*_corpus.csv` 仅核实 `discrete_gestures` 40.00 h + `wrist` 36.24 h 有限分段（`handwriting` CSV 全为 `start=0, end=inf`），故主表严格记为 **下界 ≥76.24 h**，绝不采信二手传闻数字。

<!-- SUMMARY_STATS_JSON:BEGIN -->
```json
{stats_json}
```
<!-- SUMMARY_STATS_JSON:END -->

## 3. 分类数据集总表（按传感器形态与临床/HCI 域）

{"".join(sec_tables)}

## 4. 关键科学发现与下游选型建议（对应研究规划）

1. **高密度 vs 稀疏腕带互补显著**：
   - 若研究**通用跨用户/跨会话腕带运动解码基础模型**，优先 Tier A 直下 Meta 三件套（`emg2pose` + `emg2qwerty` + `GNI`，928.33 GB，均 16 ch/腕 @ 2 kHz，非商用 `CC-BY-NC-*`），再辅以 `GRABMyo` + `GRABMyoFlow`（63 人 × 3 天，**CC-BY-4.0 商用友好**）与 `EMG-EPN-612`（612 人，5.48 GB，**CC-BY-4.0**）。
   - 若研究**神经驱动/运动单元分解与高空间分辨率预训练**，优先 `CEMHSEY`（330.47 GB，CC-BY-4.0）、`Hyser v2.0.0`（142.80 GB，256 ch，ODC-By）、`Malešević 65 手势`（140.74 GB，128 ch，CC0）、`HD-FW KIN`（113.90 GB，448 ch，需注册签 DUA）。
2. **与「代谢/心血管/临床共病」目标的真实衔接度**：
   - 骨骼肌公开 EMG 库几乎全是**健康受试者 + 运动/手势/假肢任务**；含临床疾病标签的少数库是：`Algiers`（肌病 98 / 神经病变 93）、`emgdb`（3 例教学）、`SCAI-SCI Gait`（240 脊髓损伤，ISNCSCI/SCIM III，需资质审核）、`Ninapro DB3/7/8/10`（截肢/幻肢 DASH）、`UCI 278`（11 例膝关节异常）、`SeizeIT2`（125 局灶癫痫）、`emg2speech`（ALS 无声语音）。**唯一明确含糖尿病/高血压字段的肌电库反而是子宫 EHG `tpehgdb`（`.hea` 头部）**——不要误将其当作骨骼肌糖尿病 EMG。
3. **非商用与禁衍生许可警示**：
   - Meta `emg2pose`/`emg2qwerty` 为 **`CC-BY-NC-SA-4.0`**，`GNI` 与 `putEMG` 为 **`CC-BY-NC-4.0`**（均禁商用）；`Ninapro DB4/DB5` Zenodo 镜像为 **`cc-by-nd-4.0`**（禁发布衍生数据集）。

## 5. 与 OpenNeuro EEG（488 套已验真 R2 快照）交叉去重表

> 来源：只读读取 `openneuro-eeg/完整调研证据.json`（{on_xref['total_openneuro_eeg_datasets']} 套）。Phase 2 汇总时**严禁与 `openneuro-eeg` 重复计算**！

### 5.1 含独立 `emg/` 文件的 OpenNeuro 数据集（共 {len(on_xref['dedicated_emg_datasets'])} 套）

- **[`ds005873`（SeizeIT2 v1.1.0）](https://openneuro.org/datasets/ds005873)**：125 例局灶癫痫患者，CC0，`main_eeg=2,850`、`emg=2,804`、`ecg=2,804`、`motion=2,551`（共 47.63 GB 负载 / 47.64 GB 快照），README 声明 **~11,640 h** 可穿戴数据。已收入本表第 3.8 节并显式标记 `OPENNEURO_OVERLAP`，**未计入独立非 OpenNeuro 骨骼肌汇总**。另发现采样率文档差异：`README` 声明 **250 Hz**，而 OpenNeuro EEG BIDS sidecar 记录为 **256 Hz**（须下载首文件复核）。

### 5.2 EEG 同文件内含 `EMG` 辅助通道的 OpenNeuro 数据集（共 {len(aux_rows)} 套，均未计入本表主计数）

{aux_table}

> 注：以上 36 套中含 **27 套 `continuous`** 与 **1 套小鼠睡眠数据集 `ds006366`（MSSV）**；多套为 PSG/TMS-EEG/步态 EEG 顺带采集的颊/颏/腿部 EMG 辅助通道（例如 `ds004024`/`ds004279`/`ds008836` 同时含 ECG+EMG，`ds006095` 为老人不平地面行走高密度 EEG+颈部 EMG，**全部由 `openneuro-eeg` 牵头计量，本线只作交叉引用**）。

## 6. 已排除的 PhysioNet 假阳性、失效/404 门户与衍生包裹清单

- **PhysioNet 目录全量扫描（`{pn_idx['total_slugs']}` 个数据集 slug）后排除的非 EMG / 假阳性命中**：
  - `umwdb`：步态步幅间隔时间序列（非 EMG 波形）；
  - `noneeg`：EDA / 温度 / 加速度 / 心率 / SpO2（非 EMG）；
  - `ob1db`：胎儿头皮 ECG 单例样例（非 EMG）；
  - `phdsm`：小鼠离体骨骼肌介电常数 CSV（97.4 KB，非人类 EMG 波形）；
  - `wearable-exercise-frailty`：Polar H10 单导 ECG + 三轴 ACC（无 EMG）。
- **PSG 睡眠多导数据库（含颏/腿 EMG，交叉归口 `multimodal-psg-eog`，本线不重复入表）**：`sleep-edf`、`sleep-edfx`、`capslpdb`、`hmc-sleep-staging`、`ucddb`、`dreamt`、`nch-sleep`、`cps-dataset-sleep`、`psg-ipa`。
- **衍生/非 EMG 与包裹框架（严禁计作独立 EMG）**：
  - **`Ninapro DB9`**（`https://ninapro.hevs.ch/instructions/DB9.html` / Zenodo `10.5281/zenodo.3480074`, 6.81 GB, CC-BY-4.0）：经实盘核实为**仅含标定后 CyberGlove II 运动学数据**（复用 DB1/DB2/DB5 的 77 名健康受试者），不含新 sEMG。
  - **`EMGBench`**（`https://emgbench.github.io/`，NeurIPS 2024）：封装 9 个既有数据集的 OOD 评测框架；仅将其**新引入的 `FlexWear-HD`** 独立计入第 3.2 节。
- **2026-12-22 实测失效 / 404 / TLS 异常门户（如实披露，未凭记忆补数）**：
  - `http://zju-capg.org/myo/data/`（CapgMyo 官网，DB-b/DB-c 入口）→ **HTTP 404**（仅保留 Figshare 实测在线的 DB-a）。
  - `https://www.uni-bremen.de/en/csl/research/gesture-recognition` 与德文/biosignals 替代路径（**CSL-HDEMG** 192-ch 入口）→ **HTTP 404**（仅待核验新地址）。
  - `https://www.emglab.net/emglab/Signals/N2001.php`（**EMGLAB N2001** 针电极库）→ **HTTP 404**（`signals.php` 为空壳页）。
  - `https://meganepro.github.io/` → **HTTP 404**（实际数据已通过 Harvard Dataverse 4 个 DOI 全量核验）。
  - `https://www.biolab.put.poznan.pl/putemg-dataset/`（putEMG 官网）→ **TLS 证书主机名不匹配**（`http` 返回 404；GitHub `putemg-downloader` 仍活跃，故保留条目并标 `paper_only_needs_portal_check`）。

## 7. 未核实缺口清单（供 Phase 2 人工/深读补充）

- `CEMHSEY`：Zenodo API 未写出采样率、通道数（论文标题指向连续多天 HD-sEMG，`10.1038/s41597-025-05733-y`），且需核实 GRASP(13) 与 GESTURE(6) 是否存在跨子集受试者重叠。
- `Ninapro DB1–DB3 / DB6–DB8`：官网 HTML 未显示 `.zip` 字节大小与开放许可文本；DB1/DB2 HTML 未列出采样率；DB7/DB8 的 2 名右臂截肢者人口学高度重合，须核查是否同人。
- `Meta GNI`：`handwriting` 任务 `handwriting_corpus.csv` 全部为 `start=0, end=inf`，须读取 HDF5 或 Nature 论文补充表才能补齐精确小时数；三任务 300 槽位间是否有重复受试者未知。
- `EMG-UKA` / `FORS-EMG` / `putEMG` / `emg2speech`：需人工注册/登录 Box/Kaggle 或排查 TLS 后核实精确总字节数与采样率。
"""
    return md


def run_self_test() -> int:
    print("[self-test] Loading cache and building records...")
    cache = load_cache()
    records = build_records(cache)
    stats = compute_summary_stats(records)

    # 1. Positive checks on real generated files
    errs = validate_records(records)
    if errs:
        print("[FAIL] Real records schema errors:", errs)
        return 1
    if not JSONL_PATH.exists() or not TSV_PATH.exists() or not MD_PATH.exists():
        print("[FAIL] Missing output files; run audit_emg.py first.")
        return 1
    perrs = check_jsonl_tsv_parity(JSONL_PATH, TSV_PATH)
    if perrs:
        print("[FAIL] JSONL/TSV parity errors:", perrs)
        return 1
    merrs = check_md_integrity(MD_PATH, records, stats)
    if merrs:
        print("[FAIL] MD integrity errors:", merrs)
        return 1

    # Also verify cache cross-ref integrity (e.g. SeizeIT2 counts match openneuro R2)
    on_ded = cache["openneuro_emg_crossref"]["dedicated_emg_datasets"]
    if len(on_ded) != 1 or on_ded[0]["id"] != "ds005873" or on_ded[0]["emg_files"] != 2804:
        print("[FAIL] OpenNeuro dedicated EMG crossref mismatch:", on_ded)
        return 1

    # Verify Meta GNI S3 math independently
    gni_sum = (
        cache["probe_details"]["s3_gni_wrist"]["content_length"]
        + cache["probe_details"]["s3_gni_discrete_gestures"]["content_length"]
        + cache["probe_details"]["s3_gni_handwriting"]["content_length"]
    )
    gni_rec = next(r for r in records if r["dataset_id"] == "meta_generic_neuromotor_interface")
    if abs(gni_rec["storage_gb_declared"] - round(gni_sum / 1e9, 2)) > 1e-6:
        print("[FAIL] Meta GNI storage mismatch")
        return 1

    # 2. Negative controls (13 distinct failure modes MUST be caught!)
    neg_cases: list[tuple[str, bool]] = []

    def expect_caught(label: str, mut_fn) -> None:
        sample = json.loads(json.dumps(records[:2]))
        mut_fn(sample)
        caught = bool(validate_records(sample))
        neg_cases.append((label, caught))

    expect_caught("missing_field", lambda s: s[0].pop("license"))
    expect_caught("invalid_primary_modality", lambda s: s[0].update({"primary_modality": "EEG"}))
    expect_caught("invalid_access_tier", lambda s: s[0].update({"access_tier": "open_direct_ish"}))
    expect_caught("invalid_recording_type", lambda s: s[0].update({"recording_type": "discontinuous"}))
    expect_caught("invalid_raw_or_processed", lambda s: s[0].update({"raw_or_processed": "clean_raw"}))
    expect_caught("fake_L4_sync", lambda s: s[0].update({"sync_evidence_level": "L4_waveform_verified_sync"}))
    expect_caught("null_license_rejected", lambda s: s[0].update({"license": None}))
    expect_caught(
        "multimodal_sync_mismatch",
        lambda s: s[0].update({"is_multimodal": False, "sync_evidence_level": "L3_shared_container_or_hardware_clock"}),
    )
    expect_caught("empty_or_short_excerpt", lambda s: s[0].update({"evidence_excerpt": "ok"}))
    expect_caught("duplicate_dataset_id", lambda s: s[1].update({"dataset_id": s[0]["dataset_id"]}))

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        jp = tdp / "a.jsonl"
        tp = tdp / "a.tsv"
        mp = tdp / "a.md"
        write_jsonl(records[:2], jp)
        write_tsv(records[:2], tp)
        # 11. jsonl_tsv_mismatch
        bad_t = tp.read_text(encoding="utf-8").replace("meta_emg2pose", "tampered_id", 1)
        tp.write_bytes(bad_t.encode("utf-8"))
        neg_cases.append(("jsonl_tsv_mismatch", bool(check_jsonl_tsv_parity(jp, tp))))
        # 12. md_stats_tampered
        tampered_stats = dict(stats)
        tampered_stats["total_entries"] = stats["total_entries"] + 99
        mp.write_bytes(
            render_markdown(records, tampered_stats, cache).encode("utf-8")
        )
        neg_cases.append(("md_stats_tampered", bool(check_md_integrity(mp, records, stats))))
        # 13. utf8_bom_rejected
        write_jsonl(records[:1], jp)
        jp.write_bytes(b"\xef\xbb\xbf" + jp.read_bytes())
        write_tsv(records[:1], tp)
        neg_cases.append(("utf8_bom_rejected", bool(check_jsonl_tsv_parity(jp, tp))))

    failed_neg = [lbl for lbl, ok in neg_cases if not ok]
    if failed_neg:
        print("[FAIL] Negative controls NOT caught:", failed_neg)
        return 1

    print(
        f"[PASS] self-test OK: records={len(records)}, schema_errors=0, parity=True, "
        f"md_integrity=True, negative_controls={len(neg_cases)}/{len(neg_cases)} caught"
    )
    print("  Caught:", ", ".join(lbl for lbl, _ in neg_cases))
    return 0


def run_live_check(records: list[dict[str, Any]]) -> int:
    hdr = {"User-Agent": "MultiBioSignal-Audit/1.0"}
    ok = 0
    for r in records[:10]:
        try:
            resp = requests.head(r["primary_url"], timeout=15, allow_redirects=True, headers=hdr)
            if resp.status_code >= 400:
                resp = requests.get(r["primary_url"], timeout=15, stream=True, headers=hdr)
            print(f"  {r['dataset_id']}: HTTP {resp.status_code} ({resp.url})")
            if resp.status_code < 400:
                ok += 1
        except Exception as e:
            print(f"  {r['dataset_id']}: ERR {e}")
    print(f"Live spot-check: {ok}/10 HTTP<400")
    return 0 if ok >= 8 else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--live-check", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()

    cache = load_cache()
    records = build_records(cache)
    # Verify CATEGORY_MAP covers all records exactly once
    cat_ids = [i for ids in CATEGORY_MAP.values() for i in ids]
    if len(cat_ids) != len(records) or set(cat_ids) != {r["dataset_id"] for r in records}:
        print("FATAL: CATEGORY_MAP mismatch vs records!")
        return 2

    errs = validate_records(records)
    if errs:
        print("VALIDATION ERRORS:", errs)
        return 1

    stats = compute_summary_stats(records)
    write_jsonl(records, JSONL_PATH)
    write_tsv(records, TSV_PATH)
    md = render_markdown(records, stats, cache)
    MD_PATH.write_bytes(md.encode("utf-8"))

    # Post-write parity & MD check
    perrs = check_jsonl_tsv_parity(JSONL_PATH, TSV_PATH)
    merrs = check_md_integrity(MD_PATH, records, stats)
    if perrs or merrs:
        print("POST-WRITE ERRORS:", perrs, merrs)
        return 1

    print(
        f"EXPORTED OK: records={len(records)} | "
        f"JSONL={JSONL_PATH.stat().st_size} B | "
        f"TSV={TSV_PATH.stat().st_size} B | "
        f"MD={MD_PATH.stat().st_size} B"
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    if args.live_check:
        return run_live_check(records)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
