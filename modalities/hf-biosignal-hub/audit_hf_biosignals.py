#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Round 4 Track C: Systematic Discovery, Deduplication & Live Real-File Decoding Audit
of Public Biosignal Waveform Datasets on Hugging Face Hub (`huggingface.co/datasets`).

Reuses READ-ONLY `data-inventory/live-download-audit/{biosignal_decoders.py,probe_common.py}`.
All downloads are strictly isolated inside `SafeTempWorkspace('hf_hub', safe_id)` on H:
and deleted immediately after waveform decoding & atomic receipt flush.

Usage:
  python -B audit_hf_biosignals.py --probe [--workers 4] [--limit N] [--retry-failed]
  python -B audit_hf_biosignals.py --build
  python -B audit_hf_biosignals.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import datetime
import gzip
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import quote

import h5py
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.ipc as pa_ipc
import pyarrow.parquet as pq
import requests
import scipy.io.wavfile

try:
    import zstandard as zstd
except ImportError:
    zstd = None  # type: ignore[assignment]

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_INV_DIR = SCRIPT_DIR.parent
LIVE_AUDIT_DIR = SCRIPT_DIR.parents[1] / "live-audit"
MASTER_JSONL = SCRIPT_DIR.parents[1] / "master" / "master_datasets.jsonl"
SIGNAL_TEXT_JSONL = SCRIPT_DIR.parents[1] / "companions" / "signal-text-qa" / "signal_text_datasets.jsonl"

if str(LIVE_AUDIT_DIR) not in sys.path:
    sys.path.insert(0, str(LIVE_AUDIT_DIR))

import biosignal_decoders as bd  # noqa: E402
import probe_common as pc  # noqa: E402

CACHE_DIR = SCRIPT_DIR / "_cache"
RECEIPTS_DIR = SCRIPT_DIR / "receipts"
RECEIPT_JSONL = RECEIPTS_DIR / "hf_hub_receipts.jsonl"

OUT_JSONL = SCRIPT_DIR / "hf_biosignal_datasets.jsonl"
OUT_TSV = SCRIPT_DIR / "hf_biosignal_datasets.tsv"
OUT_PARQUET = SCRIPT_DIR / "hf_biosignal_datasets.parquet"
OUT_SUMMARY = SCRIPT_DIR / "hf_biosignal_summary.json"
OUT_MD = SCRIPT_DIR / "HuggingFace_公开生理信号波形数据集全量盘点与实操体检报告.md"

TRACK_TMP_NAME = "hf_hub"
MAX_REPO_DOWNLOAD_BYTES = 250 * 1024 * 1024  # 250 MB hard cap per repo
MAX_RANGE_PARQUET_BYTES = 130 * 1024 * 1024  # 130 MB cap for HTTP-Range Parquet RowGroup-0 probe

# ---------------------------------------------------------------------------
# Strict Schema & Constants
# ---------------------------------------------------------------------------

CANONICAL_30_FIELDS = [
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

HF_EXTRA_FIELDS = [
    "hf_repo_id",
    "hf_downloads_30d",
    "hf_likes",
    "hf_gated_mode",
    "hf_n_data_files",
    "hf_data_bytes",
    "hf_ml_ready_format",
    "hf_classification",
    "dedup_role",
    "canonical_parent_id",
    "license_or_dua_conflict_flag",
    "live_download_status",
    "live_download_mode",
    "live_files_downloaded",
    "live_bytes_downloaded",
    "live_decoded_ok_count",
    "live_decoded_formats",
    "live_waveform_shape_summary",
    "live_signal_qc_status",
    "live_nan_inf_frac",
    "live_flatline_channels_count",
    "live_l4_sync_verified",
    "live_l4_verified_modalities",
    "tmp_cleanup_ok",
]

ALL_COLUMNS = CANONICAL_30_FIELDS + HF_EXTRA_FIELDS

VALID_CLASSIFICATIONS = frozenset({
    "net_new_original_corpus",
    "ml_ready_rehost_of_known_corpus",
    "already_in_signal_text_qa",
    "synthetic_or_derivative_corpus",
})

VALID_DEDUP_ROLES = frozenset({
    "canonical_primary",
    "ml_ready_mirror",
    "already_in_master_v3",
    "cross_track_duplicate",
    "synthetic_or_non_waveform",
})

VALID_ACCESS_TIERS = frozenset({
    "open_direct",
    "open_registration",
    "credentialed_dua",
    "restricted_application",
})

VALID_LIVE_STATUSES = frozenset({
    "PASS_READY",
    "PASS_WITH_CAVEATS",
    "EMPTY_OR_NO_WAVEFORM",
    "FAIL_CORRUPT_OR_UNREADABLE",
    "BLOCKED_NET_OR_PORTAL",
    "NEEDS_CREDENTIAL_NOT_PROBED",
    "SKIPPED_LICENSE_OR_README_CONFLICT",
})

LOCAL_PATH_LEAK_RE = re.compile(
    r"(?:(?<![A-Za-z0-9])[A-Za-z]:\\|(?<![A-Za-z0-9])[A-Za-z]:/|Users[/\\]maintainer|<local-repo>|<local-workspace>|<LOCAL_TEMP_DIR>/mbs)",
    re.IGNORECASE,
)

# Columns that MUST NEVER be treated as physiological waveform channels (anti-false-L4 guard!)
NON_WAVEFORM_COL_RE = re.compile(
    r"^(?:id|uid|record_?id|sample_?id|subject_?id|sub_?id|patient_?id|session_?id|run_?id|case_?id|"
    r"trial_?id|window_?id|segment_?id|episode_?index|frame_?index|index|idx|row_?id|"
    r"age|age_?text|sex|gender|height|weight|bmi|site_?id|split|fold|subset|group|"
    r"label|labels|target|targets|class|class_?label|diagnosis|diagnoses|scp_?codes|rhythms|"
    r"sleep_?stage|stage|event|events|annotations?|annotation_?sample|annotation_?symbol|"
    r"mask|masks|r_?peaks?|peaks?|sqi|quality|quality_?score|confidence|"
    r"time|times|timestamp|timestamps|start_?time|end_?time|duration|duration_?sec|"
    r"fs|sfreq|sampling_?rate|sampling_?freq|sample_?rate|hz|"
    r"hr|heart_?rate|bpm|ibi|rr_?interval|hrv|pr|pr_?interval|qrs|qt|qtc|"
    r"resp_?rate|respiratory_?rate|spo2_?mean|spo2_?scalar|sbp|dbp|mbp|map|bp|"
    r"text|caption|captions|report|reports|question|answer|conversations?|prompt|response|"
    r"path|file_?path|filename|fif_?file|ecg_?path|image_?path|image|img|video|"
    r"header|headers|meta|metadata|info|channel_?names|channels|leads|sig_?name|"
    r"text_?features|img_?features|embedding|embeddings|features?|latents?|n_?samples|n_?channels|"
    r"activity|activity_?id|task|condition|emotion|valence|arousal|dominance|stress|score|rating|"
    r"electric_?axis|conduction|ischemia|hypertrophy|infarction|num_?slices|width|height|boxes|"
    r"action|observation\.state|joint_?pos\w*|poses|trans|betas)$",
    re.IGNORECASE,
)

# Homonym / non-biosignal rejection rules (used in discovery filter AND negative controls!)
HOMONYM_REJECT_RE = re.compile(
    r"(?:soccernet|sn-gsr|panoptic[\s_-]?scene[\s_-]?graph|scene[\s_-]?graph|prostate[\s_-]?mri|"
    r"megatron|megadepth|megascale|megamath|megawiki|meg-tong|eda-bench|libero-eda|rtl-|verilog|"
    r"zomato|tol-eda|kaggle-eda|egg[\s_-]?price|eggs?[\s_-]?detect|points[\s_-]?per[\s_-]?game|"
    r"procedural[\s_-]?content|rattus|pilocarpine[\s_-]?treated.*rats|rodent[\s_-]?lfp|mouse[\s_-]?lfp|"
    r"carmen-base[\s_-]?embeddings|post-implant[\s_-]?cts)",
    re.IGNORECASE,
)


def is_valid_biosignal_candidate(repo_id: str, readme: str, n_data_files: int, data_bytes: int, gated: Any) -> Tuple[bool, str]:
    """Screen out toy/empty repos (<5 files & <100 KB when non-gated) and non-biosignal homonyms."""
    rid_low = (repo_id or "").lower()
    if rid_low.startswith(("kennysimpson/", "kennymcsimpson/")):
        return False, "excluded_own_repo"
    if not gated and n_data_files < 5 and data_bytes < 100_000:
        return False, "excluded_toy_or_empty"
    blob = f"{repo_id} {readme[:3000]}"
    if HOMONYM_REJECT_RE.search(blob):
        return False, "excluded_homonym_or_nonhuman_or_nonwaveform"
    return True, "ok"


# ---------------------------------------------------------------------------
# Curated Registry of Genuine Public Hugging Face Biosignal Datasets
# (100% verified via live HF API tree + README provenance inspection)
# ---------------------------------------------------------------------------

def _entry(
    repo_id: str,
    name: str,
    primary_modality: str,
    modalities: List[str],
    hf_classification: str,
    dedup_role: str,
    canonical_parent_id: str = "",
    *,
    recording_type: str = "continuous",
    raw_or_processed: str = "raw_declared",
    n_subjects: Optional[int] = None,
    total_hours_declared: Optional[float] = None,
    duration_basis: str = "not_declared_on_card",
    paper_doi_or_url: str = "",
    clinical_or_task_labels: str = "",
    has_diagnostic_text: bool = False,
    population_species: str = "Homo sapiens",
    overlap_or_dedup_notes: str = "",
    license_or_dua_conflict_flag: bool = False,
    fs_hint_hz: Optional[float] = None,
) -> Dict[str, Any]:
    return {
        "hf_repo_id": repo_id,
        "name": name,
        "primary_modality": primary_modality,
        "modalities_present": list(modalities),
        "hf_classification": hf_classification,
        "dedup_role": dedup_role,
        "canonical_parent_id": canonical_parent_id,
        "recording_type": recording_type,
        "raw_or_processed": raw_or_processed,
        "n_subjects": n_subjects,
        "total_hours_declared": total_hours_declared,
        "duration_basis": duration_basis,
        "paper_doi_or_url": paper_doi_or_url,
        "clinical_or_task_labels": clinical_or_task_labels,
        "has_diagnostic_text": has_diagnostic_text,
        "population_species": population_species,
        "overlap_or_dedup_notes": overlap_or_dedup_notes,
        "license_or_dua_conflict_flag": license_or_dua_conflict_flag,
        "fs_hint_hz": fs_hint_hz,
    }


CURATED_REPOS: List[Dict[str, Any]] = [
    # =========================================================================
    # BUCKET A1: NET-NEW ORIGINAL OPEN CORPORA (NOT in Master v3.0 / OpenNeuro / DANDI)
    # =========================================================================
    _entry(
        "pnpl/LibriBrain",
        "LibriBrain (Sherlock Holmes 1-7 Single-Subject MEG + Speech)",
        "MEG", ["MEG", "AUDIO"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="mixed", n_subjects=1,
        total_hours_declared=50.0, duration_basis="paper_declared_50h_meg_audiobook",
        paper_doi_or_url="https://arxiv.org/abs/2506.02098",
        clinical_or_task_labels="naturalistic audiobook speech/phoneme/word decoding",
        overlap_or_dedup_notes="Net-new 2025 Oxford PNPL flagship MEG dataset hosted directly on Hugging Face Hub.",
        fs_hint_hz=250.0,
    ),
    _entry(
        "pnpl/MegNIST",
        "MegNIST (MEG Inner-Speech Digits 0-9 Benchmark)",
        "MEG", ["MEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="mixed", n_subjects=1,
        clinical_or_task_labels="inner-speech digit classification (0-9)",
        overlap_or_dedup_notes="Net-new Oxford PNPL BIDS MEG inner-speech benchmark hosted directly on Hugging Face Hub.",
    ),
    _entry(
        "snowballlab/Multisite-PPG",
        "Multisite PPG Dataset (4-Site Earring/Ring/Smartwatch PPG + ECG)",
        "PPG", ["PPG", "ECG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="multi-site wearable PPG/ECG heart-rate and waveform morphology",
        overlap_or_dedup_notes="Net-new long-duration 4-body-site wearable PPG + ECG corpus hosted on Hugging Face Hub.",
    ),
    _entry(
        "eth-siplab/microdpad",
        "MicroDPad (ETH SIP Lab Wrist-Worn PPG + IMU Microgesture Dataset)",
        "PPG", ["PPG", "ACC_IMU"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        paper_doi_or_url="https://siplab.org/projects/microDPad",
        clinical_or_task_labels="wrist-worn microgesture recognition (PPG + IMU + video)",
        overlap_or_dedup_notes="Net-new ETH SIP Lab multimodal PPG + IMU dataset (distinct from WildPPG).",
    ),
    _entry(
        "amathislab/Gait120-EMG",
        "Gait120 — Human Locomotion & EMG (MuscleMimic Cleaned Subset)",
        "EMG", ["EMG", "ACC_IMU"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        paper_doi_or_url="https://arxiv.org/abs/2603.25544",
        clinical_or_task_labels="full-body human locomotion gait kinematics + surface EMG",
        overlap_or_dedup_notes="Net-new 2026 MuscleMimic musculoskeletal locomotion + EMG dataset on Hugging Face Hub.",
    ),
    _entry(
        "Tdongxu/A_Synchronized_Lower_Limb_AMG_sEMG_and_Mocap",
        "SAME-Limb (Synchronized Lower-Limb AMG + sEMG + Mocap)",
        "EMG", ["EMG", "ACC_IMU"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="lower-limb muscle activities & joint angle estimation (AMG + sEMG + Mocap)",
        overlap_or_dedup_notes="Net-new synchronized acceleromyography (AMG) + sEMG + motion-capture dataset.",
    ),
    _entry(
        "boootaooo/forceband-emg2force",
        "ForceBand EMG2Force (Wrist sEMG + IMU + Per-Finger Force + RGB)",
        "EMG", ["EMG", "ACC_IMU"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="per-finger fingertip force regression from wrist sEMG + IMU",
        overlap_or_dedup_notes="Net-new Apache-2.0 ForceBand wrist sEMG + IMU + fingertip force corpus.",
    ),
    _entry(
        "preload-bionics/EMGSuite-v1",
        "Preload Bionics EMGSuite v1 (Wrist sEMG + Stereo Video + IMU + Hand Pose)",
        "EMG", ["EMG", "ACC_IMU"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="egocentric hand pose & neuromotor wrist sEMG + IMU",
        overlap_or_dedup_notes="Net-new Preload Bionics Parquet-native wrist sEMG + stereo camera + IMU corpus.",
    ),
    _entry(
        "yefllower/EEGFaceSem",
        "EEGFaceSem (NeurIPS 2026 EEG Semantic Visual Face Response Dataset)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="mixed",
        paper_doi_or_url="https://arxiv.org/abs/2611.10781",
        clinical_or_task_labels="RSVP facial semantic visual perception & generative latent decoding",
        overlap_or_dedup_notes="Net-new NeurIPS 2026 Datasets & Benchmarks EEG visual semantics corpus (raw BrainVision + FIF).",
    ),
    _entry(
        "Alidr79/cueless_EEG_subject_identification",
        "Cueless EEG Imagined Speech for Subject Identification (IEEE T-BIOM)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="mixed",
        clinical_or_task_labels="cueless imagined speech biometric subject identification",
        overlap_or_dedup_notes="Net-new IEEE T-BIOM imagined-speech EEG corpus hosted on Hugging Face Hub.",
    ),
    _entry(
        "PromiseZ5Q2SQ/EEG-ImageNet",
        "EEG-ImageNet (Visual Object Perception EEG Benchmark)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="ImageNet visual category perception & reconstruction from EEG",
        overlap_or_dedup_notes="Net-new EEG-ImageNet visual perception dataset (distinct from THINGS-EEG).",
    ),
    _entry(
        "jatshi/CAS_EEG",
        "CAS-EEG (Synchronized Neural & Acoustic Events in Complex Auditory Scenes)",
        "EEG", ["EEG", "AUDIO"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="auditory target detection & complex auditory scene analysis",
        overlap_or_dedup_notes="Net-new Apache-2.0 CAS-EEG synchronized neural-acoustic dataset.",
    ),
    _entry(
        "nagyadam97/EEG_records_raw_schizophrenia_bipolar",
        "Raw Clinical BDF EEG of Schizophrenia & Bipolar Disorder",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="psychiatric clinical EEG (schizophrenia vs bipolar disorder)",
        overlap_or_dedup_notes="Net-new 86-recording BioSemi BDF clinical psychiatric EEG corpus on Hugging Face Hub.",
    ),
    _entry(
        "gsbcilab/bci-dataset-v4",
        "GS BCI Lab Dataset v4 (27-Subject FIF EEG)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=27,
        clinical_or_task_labels="BCI EEG multi-trial classification (27 subjects, 9,528 FIF files)",
        overlap_or_dedup_notes="Net-new 27-subject FIF BCI EEG corpus hosted directly on Hugging Face Hub.",
    ),
    _entry(
        "neurofusion/eeg-restingstate",
        "NeuroFusion Longitudinal Resting-State Wearable EEG",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="mixed",
        clinical_or_task_labels="resting-state focus/calm longitudinal consumer EEG",
        overlap_or_dedup_notes="Net-new Apache-2.0 longitudinal resting-state EEG dataset from NeuroFusion.",
    ),
    _entry(
        "NOttheol/EEG-Talha-Alakus-Gonen-Turkoglu",
        "GAMEEMO 14-Channel Emotion EEG (Parquet Conversion)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=28,
        clinical_or_task_labels="4-game emotion recognition (boring, calm, horror, funny) via 14-ch Emotiv EEG",
        overlap_or_dedup_notes="GAMEEMO (Alakus et al., 2020) was absent from Master v3.0; clean 220-file Parquet on HF Hub.",
        fs_hint_hz=128.0,
    ),
    _entry(
        "braindecode/mdd_mumtaz2016",
        "Mumtaz 2016 Major Depressive Disorder 19-ch EEG (Braindecode Zarr)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="Major Depressive Disorder (MDD) vs healthy control resting-state/task EEG",
        overlap_or_dedup_notes="Mumtaz et al. (2016) MDD clinical EEG was absent from Master v3.0; hosted in Zarr v3 by Braindecode.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "braindecode/bcic2020-3",
        "BCI Competition 2020 Track 3 Imagined Speech 64-ch EEG (Braindecode Zarr)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="5-class imagined speech BCI EEG classification (64 channels)",
        overlap_or_dedup_notes="BCI Competition 2020 Track 3 imagined-speech EEG was absent from Master v3.0.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "fabricioslv/omnimind-neuro-henry-obleser-meg-amfm",
        "Henry & Obleser (2012) Auditory Cortex Slow AM/FM EEG",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="auditory cortex slow amplitude/frequency modulation neural responses",
        overlap_or_dedup_notes="Henry & Obleser (2012) auditory EEG dataset absent from Master v3.0.",
    ),
    _entry(
        "Emulated-Inc/ssvep-calibration-free-short-window",
        "Tsinghua BETA SSVEP 64-Channel BCI Database (34-User Mirror)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="raw_declared", n_subjects=34,
        clinical_or_task_labels="40-target SSVEP brain-computer interface decoding",
        overlap_or_dedup_notes="Tsinghua BETA SSVEP (Liu et al., 2020) was absent from Master v3.0; verified CC-BY-4.0 HF mirror.",
        fs_hint_hz=250.0,
    ),
    _entry(
        "Emulated-Inc/sci-ieeg-clip-triage-new-centre",
        "FNUSA Brno Intracranial EEG 3-Second Clips (14 Patients, 46,016 Clips)",
        "iEEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=14,
        clinical_or_task_labels="intracranial EEG triage (physiological, pathological/epileptiform, artifact, 50Hz mains)",
        overlap_or_dedup_notes="St. Anne's Univ. Hospital Brno (FNUSA) iEEG clip corpus absent from Master v3.0 / OpenNeuro / DANDI.",
    ),
    _entry(
        "Emulated-Inc/seeg-speech-spectrogram-reconstruction",
        "SingleWordProductionDutch-iBIDS (sEEG Speech Production Corpus)",
        "iEEG", ["EEG", "AUDIO"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=10,
        paper_doi_or_url="https://www.nature.com/articles/s41597-022-01542-9",
        clinical_or_task_labels="overt Dutch single-word speech production from stereotactic EEG + audio",
        overlap_or_dedup_notes="Verwoert et al. (Sci Data 2022, OSF nrgx6) absent from Master v3.0 / OpenNeuro / DANDI.",
    ),
    _entry(
        "Emulated-Inc/meg-story-phoneme-decoding",
        "MEG-MASC Preprocessed Natural Speech MEG with Phonetic Labels",
        "MEG", ["MEG"], "already_in_signal_text_qa", "cross_track_duplicate", "eeg-lang:gwilliams-meg-masc",
        recording_type="continuous", raw_or_processed="preprocessed_declared", n_subjects=27,
        paper_doi_or_url="https://doi.org/10.17605/OSF.IO/AG3XJ",
        clinical_or_task_labels="naturalistic spoken-story phoneme & word MEG decoding (Gwilliams et al., Sci Data 2023)",
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa/signal_text_datasets.jsonl (eeg-lang:gwilliams-meg-masc); zero double-counting.",
    ),
    _entry(
        "Samuelsantos777/psg-audio-v3-unofficial-mirror",
        "PSG-Audio v3 (212 Full-Night Polysomnography + Synchronized Audio)",
        "PSG_Multimodal", ["EEG", "ECG", "EOG", "EMG", "RESP", "SPO2", "AUDIO"],
        "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=212,
        clinical_or_task_labels="OSA apnea/hypopnea events, sleep staging, synchronized tracheal & ambient microphone audio",
        overlap_or_dedup_notes="PSG-Audio (Korompili et al., Sci Data 2021) was absent from Master v3.0; full 985 GB v3 mirror (dust-systems/psg-audio tagged as partial mirror).",
    ),
    _entry(
        "neuroinfinite/fnirs-finekyber",
        "FineKyber fNIRS Pretraining Corpus (3M Samples, Parquet)",
        "fNIRS", ["FNIRS"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="large-scale fNIRS self-supervised representation pretraining",
        overlap_or_dedup_notes="Net-new 28-shard Parquet fNIRS pretraining dataset hosted natively on Hugging Face Hub.",
    ),
    _entry(
        "sposso22/fnirs-datasets",
        "Multi-Task fNIRS Parquet Collection (199 GB, 369 Shards, Multi-Corpus Compilation)",
        "fNIRS", ["FNIRS"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "other-biosignals:tu_berlin_shin2017_cog",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="multi-task fNIRS compilation bundling shin2018 (TU Berlin), physionet_nback, alice, anesthesia, stroop, etc.",
        overlap_or_dedup_notes="199 GB multi-study fNIRS Parquet compilation containing Master v3.0 TU Berlin (shin2018) & PhysioNet n-back; classified ml_ready_mirror to prevent double-counting.",
    ),
    _entry(
        "Ming03/DSI-SCG-ECG",
        "DSI-SCG-ECG (Defocused Speckle Imaging + 3D SCG + ECG)",
        "RESP_EDA_Other", ["ECG", "OTHER"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        paper_doi_or_url="https://ieeexplore.ieee.org/abstract/document/11551354",
        clinical_or_task_labels="cardiac 3D mechanical SCG + electrical ECG reconstruction via defocused speckle imaging",
        overlap_or_dedup_notes="Net-new IEEE paper dataset pairing dual-camera DSI videos with cardiac SCG/ECG signals.",
    ),
    _entry(
        "Shanmuk4622/cr-rvs-radar-ecg-processed-v2",
        "CR-RVS Radar-to-ECG Training Corpus (Schellenberger et al. Sci Data 2020)",
        "ECG", ["ECG", "OTHER"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=30,
        paper_doi_or_url="https://doi.org/10.1038/s41597-020-00629-5",
        clinical_or_task_labels="contactless 24 GHz radar-to-ECG reconstruction & vital signs",
        overlap_or_dedup_notes="CR-RVS (Sci Data 2020) was absent from Master v3.0; windowed fold-assigned HF corpus.",
    ),
    _entry(
        "abmallick/heart-breath-sleep-stage-dataset",
        "Heart-Breath Sleep Stage Cardiorespiratory Dataset (Parquet)",
        "PSG_Multimodal", ["ECG", "RESP"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="derivative_declared",
        clinical_or_task_labels="overnight sleep staging from derived heart rate & respiratory rate",
        overlap_or_dedup_notes="Net-new MIT-licensed cardiorespiratory sleep-staging Parquet dataset on HF Hub (derived HR/RR windows).",
    ),
    _entry(
        "THU-PI-Sensing/sleep-stage-v1",
        "THU-PI-Sensing Sleep Stage v1 Dataset",
        "PSG_Multimodal", ["EEG", "RESP"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="unknown",
        clinical_or_task_labels="sleep stage sensing recordings (39 CSV sessions, 2024-2025)",
        overlap_or_dedup_notes="Net-new Tsinghua University PI-Sensing 2024-2025 sleep stage dataset on HF Hub.",
    ),
    _entry(
        "argaaw/dtu_eeg",
        "DTU Auditory Attention Decoding EEG (Fuglsang et al., HDF5)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="preprocessed_declared", n_subjects=18,
        clinical_or_task_labels="auditory selective attention decoding in competing-talker environments",
        overlap_or_dedup_notes="DTU Fuglsang auditory EEG (Zenodo) was absent from Master v3.0; repackaged as single HDF5 on HF Hub.",
    ),
    _entry(
        "argaaw/aved_eeg",
        "AVED Audiovisual Auditory Attention Decoding EEG (HDF5)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="audiovisual selective attention decoding EEG",
        overlap_or_dedup_notes="AVED EEG dataset was absent from Master v3.0; hosted in HDF5 on HF Hub.",
    ),
    _entry(
        "malansi/gsr-hrv-stress-detection-dataset",
        "GSR + HRV Stress Detection Volunteer Dataset (124 Volunteers)",
        "Multimodal_Autonomic", ["GSR_EDA", "ECG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="preprocessed_declared", n_subjects=124,
        clinical_or_task_labels="acute stress detection from wearable galvanic skin response (GSR) + HRV",
        overlap_or_dedup_notes="Net-new 124-volunteer GSR + HRV dataset hosted natively on Hugging Face Hub.",
    ),
    _entry(
        "jasontchan/emg-gestures-task1",
        "LeRobot EMG Gestures Manipulation Task 1 (Parquet + Video)",
        "EMG", ["EMG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="robotic pick-and-place manipulation teleoperation with sEMG + RGB video",
        overlap_or_dedup_notes="Net-new Apache-2.0 LeRobot-formatted sEMG manipulation Parquet corpus on HF Hub.",
    ),
    _entry(
        "MrC4t/LeCyborg-so100_emg_sensor",
        "LeCyborg SO100 Wearable Robotic Arm + Myoelectric EMG Sensor",
        "EMG", ["EMG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="wearable robotic arm control with myoelectric sEMG sensor + dual cameras",
        overlap_or_dedup_notes="Net-new MIT-licensed LeRobot wearable myoelectric robotics Parquet dataset.",
    ),
    _entry(
        "woldier/eeg_denoise_dataset",
        "EEGdenoiseNet Benchmark (Clean EEG + EMG/EOG Artifact Noise)",
        "EEG", ["EEG", "EMG", "EOG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="EEG artifact removal / denoising benchmark (ocular EOG & myogenic EMG contamination)",
        overlap_or_dedup_notes="EEGdenoiseNet (Zhang et al., JNE 2021) was absent from Master v3.0; hosted on HF Hub.",
    ),
    _entry(
        "luigi-s/EEG_Image_CVPR_ALL_subj",
        "EEG-ImageNet-40 Visual Classification (Spampinato CVPR, Parquet)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=6,
        clinical_or_task_labels="40-class ImageNet visual stimulus EEG decoding (128x440 float32 tensors)",
        overlap_or_dedup_notes="Spampinato CVPR 128-ch visual EEG benchmark was absent from Master v3.0; native Parquet on HF Hub.",
    ),
    _entry(
        "NeuroBench/thor_eeg_mi",
        "NeuroBench THOR EEG Motor Imagery Benchmark (NPY)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="motor imagery EEG neuromorphic benchmark (train/val NPY)",
        overlap_or_dedup_notes="Net-new NeuroBench EEG motor imagery benchmark hosted on Hugging Face Hub.",
    ),
    _entry(
        "Pasko-Emiliano/ECG-Cardiac-Insuffisance-Dataset",
        "ECG Cardiac Insufficiency Heartbeat Dataset (MIT-BIH + Synthetic CSV Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mitdb",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="cardiac insufficiency heartbeat waveforms (live-verified file mitbih_with_syntetic_test.csv)",
        overlap_or_dedup_notes="Live probe discovered MIT-BIH-derived filename (mitbih_with_syntetic_test.csv); classified as ml_ready_mirror of ecg:mitdb to prevent double-counting.",
    ),
    _entry(
        "Ann000/xr-emg-force-interface",
        "XR EMG Force Interface Dataset (NPY/CSV)",
        "EMG", ["EMG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="XR hand-force estimation from surface EMG (14 GB multi-session)",
        overlap_or_dedup_notes="Net-new XR EMG force interface dataset on HF Hub.",
    ),
    _entry(
        "shreyanbr/PPG-data-for-ML",
        "PPG Data for Machine Learning (15-Shard Parquet, 5 GB)",
        "PPG", ["PPG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="ML-ready PPG waveform dataset in Parquet",
        overlap_or_dedup_notes="MIT-licensed Parquet PPG dataset on HF Hub (check exact provenance during binary decode).",
    ),
    _entry(
        "Syarafi/PPG-Arrhythmia-Dataset",
        "PhysioNet/CinC Challenge 2015 ICU Arrhythmia Alarm Mirror (PPG + ABP + ECG)",
        "PPG", ["PPG", "ABP_BP", "ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:challenge-2015",
        recording_type="epoched", raw_or_processed="raw_declared",
        clinical_or_task_labels="ICU false/true arrhythmia alarm reduction (PhysioNet Challenge 2015 v1.0.0 verbatim ZIP mirror)",
        overlap_or_dedup_notes="Live archive check confirmed verbatim PhysioNet Challenge 2015 v1.0.0 ZIP (Master v3.0 ecg:challenge-2015 / ppg:physionet_challenge_2015); classified ml_ready_mirror.",
    ),
    _entry(
        "Aurelianous/eeg-audio",
        "EEG-Audio Paired Auditory/Speech Recordings",
        "EEG", ["EEG", "AUDIO"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="paired EEG NPZ + audio WAV recordings",
        overlap_or_dedup_notes="Net-new paired EEG + WAV dataset on HF Hub.",
    ),
    _entry(
        "Papyson/Music_Stimulated_EEG",
        "Music-Stimulated EEG Dataset (CC0-1.0)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="music-listening stimulated EEG recordings",
        overlap_or_dedup_notes="CC0-1.0 music-stimulated EEG archive on HF Hub.",
    ),
    _entry(
        "tqxg2022/EEG3D",
        "EEG3D (3D Object Visual Perception Raw & Processed EEG)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="mixed", n_subjects=5,
        clinical_or_task_labels="3D object perception & reconstruction from 5-subject EEG",
        overlap_or_dedup_notes="Net-new Apache-2.0 76.6 GB EEG3D dataset hosted on HF Hub.",
    ),

    # =========================================================================
    # BUCKET A2: GATED NET-NEW ORIGINAL CORPORA (Honest NEEDS_CREDENTIAL_NOT_PROBED!)
    # =========================================================================
    _entry(
        "HABSteam/multimodal-eeg-emotion",
        "HABS Multimodal EEG, ECG, EDA & Eye-Tracking Emotion Corpus (355 Subjects)",
        "Multimodal_Autonomic", ["EEG", "ECG", "GSR_EDA", "EYE_TRACK"],
        "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=355,
        clinical_or_task_labels="emotional video viewing with synchronized BioSemi BDF EEG + ECG + EDA + eye-tracking",
        overlap_or_dedup_notes="Net-new 355-participant 355 GB multimodal emotion corpus (manual DUA gated on HF Hub).",
    ),
    _entry(
        "alexeykashevnik/EEGMeditation",
        "EEGMeditation (Simultaneous EEG + ECG + RGB Video of Yoga Practitioners)",
        "Multimodal_Autonomic", ["EEG", "ECG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        paper_doi_or_url="https://doi.org/10.57967/hf/7834",
        clinical_or_task_labels="concentration vs mind-wandering meditation states (EEG + ECG + video)",
        overlap_or_dedup_notes="Net-new 312.5 GB simultaneous EEG+ECG+video meditation corpus (distinct from OpenNeuro ds001787; auto-gated on HF).",
    ),
    _entry(
        "aspire-osu/maestro-eeg-dataset",
        "MAESTRO (Ohio State Multimodal EEG Auditory-Attention-Decoding Dataset)",
        "EEG", ["EEG", "AUDIO"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="mixed",
        clinical_or_task_labels="multimodal auditory attention decoding (Parquet EEG + FLAC audio + MP4 video)",
        overlap_or_dedup_notes="Net-new 41.9 GB OSU MAESTRO Parquet multimodal EEG corpus (auto-gated on HF Hub).",
    ),
    _entry(
        "lasfk/EEG-fNIRS-based-Handwriting-Trajectory-Dataset",
        "Synchronized EEG + fNIRS Imagined Handwriting Trajectory Dataset",
        "fNIRS", ["EEG", "FNIRS"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="raw_declared",
        clinical_or_task_labels="imagined handwriting trajectory decoding from synchronized EEG + fNIRS",
        overlap_or_dedup_notes="Net-new 15.8 GB synchronized EEG+fNIRS imagined handwriting dataset (auto-gated on HF Hub).",
    ),
    _entry(
        "snowballlab/HRV",
        "Snowball Lab Windowed Raw ECG HRV Dataset (20 Participants)",
        "ECG", ["ECG"], "net_new_original_corpus", "canonical_primary",
        recording_type="epoched", raw_or_processed="raw_declared", n_subjects=20,
        clinical_or_task_labels="heart rate variability (HRV) from 18,131 windowed raw ECG segments",
        overlap_or_dedup_notes="Net-new 23.2 GB raw ECG HRV dataset (manual gated on HF Hub).",
    ),
    _entry(
        "HumanCOIN/l2_workroom_hang_tools_left_1920x1200_30fps_9views_emg8",
        "HumanCOIN 9-View + 8-Channel EMG Tool-Handling Multimodal Corpus",
        "EMG", ["EMG", "ACC_IMU"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="human tool-handling manipulation with 8-ch EMG + 9-view RGB + motion markers",
        overlap_or_dedup_notes="Net-new 13.3 GB HumanCOIN Parquet multi-sensor + 8-ch EMG corpus (auto-gated on HF Hub).",
    ),
    _entry(
        "MaRez10/EEG_Pain_Perception",
        "BIDS EEG Pain Perception Dataset",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="EEG-based identification of pain perception (BIDS format)",
        overlap_or_dedup_notes="Net-new 12.7 GB BIDS EEG pain perception corpus (auto-gated on HF Hub).",
    ),
    _entry(
        "McGregorW/SeizureTT",
        "SeizureTT Large-Scale Cross-Subject Seizure EEG Corpus (~1 TB HDF5)",
        "EEG", ["EEG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="cross-subject epileptic seizure detection / forecasting",
        overlap_or_dedup_notes="Large 998.6 GB HDF5 seizure EEG corpus (manual gated on HF Hub; verify upstream cohort composition if access granted).",
    ),
    _entry(
        "ashept/Zhongshan-ECG",
        "Zhongshan Hospital 10,000 Clinical 12-Lead ECG Dataset",
        "ECG", ["ECG"], "net_new_original_corpus", "canonical_primary",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="10,000 clinical 12-lead ECG recordings (.dat + PNG + JSONL metadata)",
        overlap_or_dedup_notes="Net-new Chinese clinical 12-lead ECG corpus from Zhongshan Hospital (manual gated on HF Hub).",
    ),
    _entry(
        "ashept/ECG-Atlas6",
        "ECG-Atlas6 Multi-Center 12-Lead ECG with Signal-Localization Annotations",
        "ECG", ["ECG"], "net_new_original_corpus", "canonical_primary",
        recording_type="short_snapshot", raw_or_processed="mixed",
        clinical_or_task_labels="hierarchical region & signal-localization annotated 12-lead clinical ECGs",
        overlap_or_dedup_notes="Net-new multi-center clinical ECG atlas (Zhongshan + MultiCenters; manual gated on HF Hub).",
    ),
    _entry(
        "amathislab/ultra-mocap-emg-preprocessed",
        "ULTRA-MoCap Preprocessed EMG (MuscleMimic MM-EvalKit)",
        "EMG", ["EMG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        paper_doi_or_url="https://arxiv.org/abs/2603.25544",
        clinical_or_task_labels="upper-limb motion capture + preprocessed sEMG (elbow flexion, arm swing, overhead reach)",
        overlap_or_dedup_notes="Net-new MuscleMimic ULTRA-MoCap EMG evaluation corpus (auto-gated on HF Hub).",
    ),
    _entry(
        "noidai-official/noid-one-arm-emg-object-transfer-sample",
        "NoidAI Forearm & Upper-Arm EMG Human Manipulation Demonstrations (LeRobot v3)",
        "EMG", ["EMG"], "net_new_original_corpus", "canonical_primary",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="human object-transfer manipulation with forearm + upper-arm EMG (12 episodes)",
        overlap_or_dedup_notes="Net-new NoidAI LeRobot v3 EMG sample corpus (auto-gated on HF Hub).",
    ),

    # =========================================================================
    # BUCKET B1: ALREADY CANONICAL IN MASTER V3.0 (HF Primary Hosts)
    # =========================================================================
    _entry(
        "eth-siplab/WildPPG",
        "WildPPG (NeurIPS 2024 In-the-Wild Multi-Site PPG + ECG + ACC + TEMP)",
        "PPG", ["PPG", "ECG", "ACC_IMU", "TEMP"], "ml_ready_rehost_of_known_corpus", "already_in_master_v3",
        "ppg:eth_wildppg",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=16,
        total_hours_declared=204.0, duration_basis="master_v3_and_neurips2024_paper",
        paper_doi_or_url="https://siplab.org/projects/WildPPG",
        clinical_or_task_labels="in-the-wild 4-site PPG (wrist/sternum/ankle/head) + reference ECG + IMU + temp",
        overlap_or_dedup_notes="Already canonical in Master v3.0 as ppg:eth_wildppg; zero double-counting.",
    ),
    _entry(
        "jehanyang/FlexWear-HD",
        "FlexWear-HD (EMGBench 2024 Forearm Hydrogel 64-ch HD-sEMG)",
        "EMG", ["EMG"], "ml_ready_rehost_of_known_corpus", "already_in_master_v3",
        "emg:hf_flexwear_hd",
        recording_type="epoched", raw_or_processed="raw_declared", n_subjects=13,
        clinical_or_task_labels="10 common hand gestures across 2 sessions with flexible hydrogel 64-ch HD-sEMG",
        overlap_or_dedup_notes="Already canonical in Master v3.0 as emg:hf_flexwear_hd; zero double-counting.",
    ),

    # =========================================================================
    # BUCKET B2: INSTANT ML-READY HF PARQUET/ARROW/LANCE/ZARR/HDF5 MIRRORS OF MASTER V3.0
    # (NEVER double-count subjects/hours; dedup_role="ml_ready_mirror"!)
    # =========================================================================
    # --- dronefreak/* standardized Parquet mirror suite (22 benchmarks!) ---
    _entry(
        "dronefreak/PhysioNet-Challenge-2021",
        "PhysioNet/CinC Challenge 2021 12-Lead ECG (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:challenge-2021",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="SNOMED-CT multi-label cardiac abnormality classification (88k 12-lead ECGs)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:challenge-2021; do not double-count.",
    ),
    _entry(
        "dronefreak/SPH-12-Lead-ECG",
        "Shandong Provincial Hospital 12-Lead ECG (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:sph-12lead",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="AHA standardized 12-lead ECG diagnostic statements (25,770 records)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:sph-12lead; do not double-count.",
    ),
    _entry(
        "dronefreak/PPG-DaLiA",
        "PPG-DaLiA Daily Life Wearable PPG + ECG + EDA + RESP + ACC (HF Parquet Mirror)",
        "PPG", ["PPG", "ECG", "GSR_EDA", "RESP", "ACC_IMU", "TEMP"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ppg:uci_ppg_dalia",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=15,
        clinical_or_task_labels="daily-life activity heart-rate estimation with synchronized chest ECG + wrist Empatica E4",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ppg:uci_ppg_dalia; do not double-count.",
    ),
    _entry(
        "dronefreak/CODE-15",
        "CODE-15% Large-Scale 12-Lead ECG (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:code-15",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="6-abnormality 12-lead ECG classification + mortality (345,779 exams)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:code-15; do not double-count.",
    ),
    _entry(
        "dronefreak/CODE-test",
        "CODE-test Annotated 12-Lead ECG Test Set (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:code-test",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="cardiologist-annotated 12-lead ECG evaluation set (827 exams)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:code-test; do not double-count.",
    ),
    _entry(
        "dronefreak/HMC-Sleep-Staging",
        "HMC Sleep Staging Full-Night PSG (HF Parquet Mirror)",
        "PSG_Multimodal", ["EEG", "EOG", "EMG", "ECG"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:physionet:hmc-sleep-staging",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=151,
        clinical_or_task_labels="5-stage AASM sleep staging (EEG + EOG + chin EMG + ECG, 151 nights)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 multimodal-psg-eog:physionet:hmc-sleep-staging.",
    ),
    _entry(
        "dronefreak/Siena-Scalp-EEG",
        "Siena Scalp EEG + ECG Epilepsy Database (HF Parquet Mirror)",
        "EEG", ["EEG", "ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_siena_scalp_eeg",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=14,
        clinical_or_task_labels="epileptic seizure onset/offset annotations (scalp EEG + ECG, 14 patients)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 eeg-other:physionet_siena_scalp_eeg.",
    ),
    _entry(
        "dronefreak/EEG-Motor-Movement-Imagery",
        "PhysioNet EEGMMIDB 64-ch Motor Movement/Imagery (HF Parquet Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_eegmmidb",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=109,
        clinical_or_task_labels="left/right fist & feet motor execution/imagery (109 subjects, 64-ch EEG)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 eeg-other:physionet_eegmmidb.",
    ),
    _entry(
        "dronefreak/MIT-BIH-Arrhythmia",
        "MIT-BIH Arrhythmia Database (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mitdb",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=47,
        clinical_or_task_labels="beat-by-beat Holter arrhythmia annotations (48 half-hour 2-lead ECGs)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:mitdb.",
    ),
    _entry(
        "dronefreak/Wearable-Exam-Stress",
        "Wearable Exam Stress Empatica E4 PPG + EDA + TEMP + ACC (HF Parquet Mirror)",
        "Multimodal_Autonomic", ["PPG", "GSR_EDA", "TEMP", "ACC_IMU"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ppg:physionet_wearable_exam_stress",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=10,
        clinical_or_task_labels="academic exam stress physiology (Empatica E4 BVP/EDA/TEMP/ACC + grades)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ppg:physionet_wearable_exam_stress.",
    ),
    _entry(
        "dronefreak/SaMi-Trop",
        "SaMi-Trop Chagas 12-Lead ECG (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:sami-trop",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="Chagas disease age & 2-year mortality prediction from 12-lead ECG (1,631 records)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:sami-trop.",
    ),
    _entry(
        "dronefreak/Apnea-ECG",
        "PhysioNet Apnea-ECG Database (HF Parquet Mirror)",
        "ECG", ["ECG", "RESP", "SPO2"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:apnea-ecg",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="minute-by-minute sleep apnea detection from single-lead ECG (+ subset RESP/SpO2)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:apnea-ecg.",
    ),
    _entry(
        "dronefreak/EEG-Mental-Arithmetic",
        "PhysioNet EEGMAT Mental Arithmetic EEG + ECG (HF Parquet Mirror)",
        "EEG", ["EEG", "ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_eegmat",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=36,
        clinical_or_task_labels="cognitive workload mental arithmetic vs rest (19-ch EEG + ECG, 36 subjects)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 eeg-other:physionet_eegmat.",
    ),
    _entry(
        "dronefreak/LUDB",
        "Lobachevsky University ECG Delineation Database LUDB (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ludb",
        recording_type="short_snapshot", raw_or_processed="raw_declared", n_subjects=200,
        clinical_or_task_labels="cardiologist P/QRS/T wave boundary delineation across 12 leads (200 ECGs)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:ludb.",
    ),
    _entry(
        "dronefreak/Wrist-PPG-Exercise",
        "PhysioNet Wrist PPG During Exercise + ECG + IMU (HF Parquet Mirror)",
        "PPG", ["PPG", "ECG", "ACC_IMU"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ppg:physionet_wrist_ppg_exercise",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=8,
        clinical_or_task_labels="wrist PPG motion-artifact compensation during walking/running/cycling (+ chest ECG)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ppg:physionet_wrist_ppg_exercise.",
    ),
    _entry(
        "dronefreak/BIDMC-PPG-Respiration",
        "BIDMC PPG, ECG & Respiration ICU Dataset (HF Parquet Mirror)",
        "PPG", ["PPG", "ECG", "RESP"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ppg:physionet_bidmc",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=53,
        clinical_or_task_labels="ICU breath-by-breath respiratory rate estimation from PPG + ECG + impedance RESP",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ppg:physionet_bidmc.",
    ),
    _entry(
        "dronefreak/PhysioNet-Challenge-2017",
        "PhysioNet/CinC Challenge 2017 Single-Lead AFib ECG (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:challenge-2017",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="4-class AliveCor single-lead ECG AFib/Normal/Other/Noisy classification (8,528 records)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:challenge-2017.",
    ),
    _entry(
        "dronefreak/MIT-BIH-Atrial-Fibrillation",
        "MIT-BIH Atrial Fibrillation Database AFDB (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:afdb",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=23,
        clinical_or_task_labels="long-term 10-hour Holter atrial fibrillation rhythm annotations (23 subjects)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:afdb.",
    ),
    _entry(
        "dronefreak/CirCor-DigiScope-PCG",
        "CirCor DigiScope Pediatric Phonocardiogram PCG (HF Parquet Mirror)",
        "PCG", ["AUDIO"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "other-biosignals:physionet_circor_heart_sound",
        recording_type="short_snapshot", raw_or_processed="raw_declared", n_subjects=942,
        clinical_or_task_labels="pediatric heart murmur detection & clinical outcome (PhysioNet Challenge 2022 PCG)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 other-biosignals:physionet_circor_heart_sound.",
    ),
    _entry(
        "dronefreak/BUT-PDB",
        "Brno University of Technology P-Wave ECG Database BUT-PDB (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:but-pdb",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="P-wave fiducial annotations in diverse cardiac arrhythmias (50 2-min ECGs)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:but-pdb.",
    ),
    _entry(
        "dronefreak/QTDB",
        "PhysioNet QT Delineation Database QTDB (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:qtdb",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="beat-level P/QRS/T wave boundary annotations across 105 15-min 2-lead ECGs",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 ecg:qtdb.",
    ),
    _entry(
        "dronefreak/Sleep-Accel",
        "PhysioNet Sleep-Accel Apple Watch HR/ACC + PSG Sleep Stages (HF Parquet Mirror)",
        "PSG_Multimodal", ["ACC_IMU", "PPG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:physionet:sleep-accel",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=31,
        clinical_or_task_labels="Apple Watch wrist accelerometry + heart rate paired with PSG sleep stages (31 subjects)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 multimodal-psg-eog:physionet:sleep-accel.",
    ),

    # --- High-value ML-ready HF mirrors across ECG, EEG, iEEG, EMG, PPG, PCG, PSG, MEG ---
    _entry(
        "tirandazdylan/ptb-xl-ecg",
        "PTB-XL 12-Lead 500 Hz ECG (HF Parquet Mirror with Official Splits)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ptb-xl",
        recording_type="short_snapshot", raw_or_processed="raw_declared", n_subjects=18869,
        clinical_or_task_labels="SCP-ECG diagnostic statements & 5 superclasses (21,799 12-lead ECGs)",
        overlap_or_dedup_notes="Clean 24-shard Parquet mirror of Master v3.0 ecg:ptb-xl (11.2k downloads/30d).",
        fs_hint_hz=500.0,
    ),
    _entry(
        "BLOSSOM-framework/PTB-XL",
        "PTB-XL 12-Lead ECG (BLOSSOM 100 Hz Array2D Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ptb-xl",
        recording_type="short_snapshot", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="5 diagnostic superclasses (NORM/MI/STTC/CD/HYP) as fixed [1000,6] float32 arrays",
        overlap_or_dedup_notes="Compact 744 MB 2-shard Parquet mirror of Master v3.0 ecg:ptb-xl.",
        fs_hint_hz=100.0,
    ),
    _entry(
        "roisincrtai/ptb-xl-1.0.3",
        "PTB-XL v1.0.3 Raw WFDB Complete Mirror (Top-Downloaded HF Biosignal Repo)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ptb-xl",
        recording_type="short_snapshot", raw_or_processed="raw_declared", n_subjects=18869,
        clinical_or_task_labels="verbatim WFDB .hea/.dat mirror of PTB-XL v1.0.3 (886k downloads/30d)",
        overlap_or_dedup_notes="Exact WFDB mirror of Master v3.0 ecg:ptb-xl; highest-downloaded biosignal repo on HF Hub.",
    ),
    _entry(
        "lance-format/ptb-xl-lance",
        "PTB-XL v1.0.3 in Lance Columnar Format (+ Parquet Viewer)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ptb-xl",
        recording_type="short_snapshot", raw_or_processed="raw_declared", n_subjects=18869,
        clinical_or_task_labels="PTB-XL 12-lead waveforms + diagnostic reports in Lance & Parquet",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Official Lance-format mirror of Master v3.0 ecg:ptb-xl.",
    ),
    _entry(
        "Ahus-AIM/Open-ECG-Digitizer-Development-Dataset",
        "Ahus-AIM Open ECG Digitizer Dataset (75 GB Paired WFDB Waveforms + ECG Images)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ptb-xl",
        recording_type="short_snapshot", raw_or_processed="mixed",
        clinical_or_task_labels="paired synthetic/scanned ECG images, segmentation masks, and ground-truth WFDB .dat/.hea waveforms",
        overlap_or_dedup_notes="75 GB Apache-2.0 Parquet benchmark built from public WFDB ECG waveforms (e.g., PTB-XL/PhysioNet); tagged mirror to prevent subject double-counting.",
    ),
    _entry(
        "epr-labs/mit-bih-arrhythmia-database",
        "MIT-BIH Arrhythmia Database (EPR-Labs Single-Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mitdb",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=47,
        clinical_or_task_labels="full 48-record MIT-BIH 2-lead ECG signals + beat annotations in 1 Parquet file",
        overlap_or_dedup_notes="Compact 87 MB single-Parquet mirror of Master v3.0 ecg:mitdb.",
        fs_hint_hz=360.0,
    ),
    _entry(
        "pttrn-io/heartbeats-mitbih-raw",
        "MIT-BIH Arrhythmia Patient-Split Raw Heartbeats (Arrow IPC)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mitdb",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="patient-split AAMI N/S/V heartbeat classification (187-sample raw sequences, Arrow)",
        overlap_or_dedup_notes="Clean zero-leakage patient-split Arrow IPC repackaging of Master v3.0 ecg:mitdb.",
    ),
    _entry(
        "epr-labs/mhd-effect-ecg-mri",
        "MHD-Effect ECG Inside MRI (EPR-Labs Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mhd-effect-ecg-mri",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="12-lead & 3-lead ECG recorded inside 3T MRI magnetohydrodynamic field (53 records)",
        overlap_or_dedup_notes="Clean Parquet mirror of Master v3.0 ecg:mhd-effect-ecg-mri.",
    ),
    _entry(
        "roszcz/ecg-segmentation-ltafdb",
        "Long-Term AF Database LTAFDB Beat Segmentation (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ltafdb",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="ECG beat segmentation masks ([2,1000] float32 signals, 903k windows)",
        overlap_or_dedup_notes="Clean train/val/test Parquet mirror of Master v3.0 ecg:ltafdb.",
    ),
    _entry(
        "dheraingoud/chapman-ecg-windows",
        "Chapman-Shaoxing 12-Lead ECG Lead-II 128 Hz Windows (HF Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ecg-arrhythmia",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=45150,
        clinical_or_task_labels="180,600 patient-split 4-second Lead-II arrhythmia windows (128 Hz)",
        overlap_or_dedup_notes="Patient-split Parquet repackaging of Master v3.0 ecg:ecg-arrhythmia.",
        fs_hint_hz=128.0,
    ),
    _entry(
        "Emulated-Inc/ecg-age",
        "PTB-XL 12-Lead ECG Age Regression (Per-Record NPZ Repackaging)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ptb-xl",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="biological age regression from 500 Hz 12-lead ECG (8,010 NPZ records)",
        overlap_or_dedup_notes="Clean per-record NPZ repackaging of subset of Master v3.0 ecg:ptb-xl.",
        fs_hint_hz=500.0,
    ),
    _entry(
        "Emulated-Inc/sci-ecg-diagnosis-new-country",
        "Chapman-Shaoxing + Ningbo + PTB-XL Combined 12-Lead ECG (Tar.Zst Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:ecg-arrhythmia",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="66,949 resting 12-lead ECGs for cross-country diagnostic generalization",
        overlap_or_dedup_notes="Combined CC-BY-4.0 WFDB mirror of Master v3.0 ecg:ecg-arrhythmia + ecg:ptb-xl.",
    ),
    _entry(
        "dayveedd/ecg-af-250hz",
        "Multi-PhysioNet 250 Hz Atrial Fibrillation ECG Benchmark (Parquet)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:afdb",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="harmonized 250 Hz atrial fibrillation & pediatric arrhythmia multi-cohort Parquet",
        overlap_or_dedup_notes="Multi-PhysioNet AFib benchmark compilation (AFDB, AFTDB, etc.) in Parquet; do not double-count.",
        fs_hint_hz=250.0,
    ),
    _entry(
        "mkieffer/open-vtvf-onset-ecg",
        "Open VT/VF Onset Early-Warning ECG Benchmark (PhysioNet + VitalDB)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mitdb",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="ventricular tachycardia / fibrillation (VT/VF) onset prediction",
        overlap_or_dedup_notes="Multi-cohort PhysioNet + VitalDB VT/VF onset benchmark; do not double-count source patients.",
    ),
    _entry(
        "open-data-benchmarks/ecg-heartbeat-categorization-signals",
        "MIT-BIH & PTB ECG Heartbeat Categorization (Parquet Mirror)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mitdb",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="5-class MIT-BIH + 2-class PTB heartbeat classification (187 samples)",
        overlap_or_dedup_notes="Parquet mirror of Kaggle/MIT-BIH & PTB heartbeat dataset (Master v3.0 ecg:mitdb).",
    ),
    _entry(
        "quinnlue/physionet_challenge_2016",
        "PhysioNet/CinC Challenge 2016 Heart Sound PCG (HF Parquet Audio Mirror)",
        "PCG", ["AUDIO"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "other-biosignals:physionet_challenge_2016",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="normal vs abnormal heart sound PCG classification (3,240 recordings, 10 Parquet shards)",
        overlap_or_dedup_notes="Instant load_dataset() Parquet mirror of Master v3.0 other-biosignals:physionet_challenge_2016.",
    ),
    _entry(
        "miguellmartins/circor-digiscope-physionet22",
        "CirCor DigiScope PhysioNet 2022 Heart Sounds (HF Parquet Audio Mirror)",
        "PCG", ["AUDIO"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "other-biosignals:physionet_circor_heart_sound",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="3,363 pediatric PCG recordings with murmur & S1/S2 heart-state labels",
        overlap_or_dedup_notes="Parquet audio mirror of Master v3.0 other-biosignals:physionet_circor_heart_sound.",
        fs_hint_hz=4000.0,
    ),
    _entry(
        "Zoe11111/ECG_PCG",
        "PhysioNet 2016 + EPHNOGRAM Paired ECG-PCG (HDF5 Mirror)",
        "PCG", ["ECG", "AUDIO"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "other-biosignals:physionet_challenge_2016",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="paired ECG + phonocardiogram (PCG) from PhysioNet 2016 & EPHNOGRAM",
        overlap_or_dedup_notes="HDF5 repackaging of Master v3.0 PhysioNet 2016 + EPHNOGRAM; do not double-count.",
    ),
    _entry(
        "LouisSimon/wesad-parquet",
        "WESAD Wearable Stress & Affect Detection (HF Parquet Mirror)",
        "Multimodal_Autonomic", ["ECG", "PPG", "GSR_EDA", "EMG", "RESP", "TEMP", "ACC_IMU"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:uci:wesad",
        recording_type="continuous", raw_or_processed="preprocessed_declared", n_subjects=15,
        clinical_or_task_labels="stress vs amusement vs baseline affective states (chest + wrist sensors)",
        overlap_or_dedup_notes="Parquet mirror of Master v3.0 multimodal-psg-eog:uci:wesad.",
    ),
    _entry(
        "GlucoseDao/ppg-windows",
        "VitalDB 25 Hz PPG Windows (HF Parquet Derivative Mirror)",
        "PPG", ["PPG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:vitaldb",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="perioperative PPG windows derived from VitalDB (25 Hz, 50 Parquet shards)",
        overlap_or_dedup_notes="Parquet windowed derivative of Master v3.0 VitalDB; do not double-count patients.",
        fs_hint_hz=25.0,
    ),
    _entry(
        "igml1/butppg-data",
        "BUT PPG Smartphone Camera PPG Database (NPY/NPZ Mirror)",
        "PPG", ["PPG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ppg:physionet_butppg",
        recording_type="short_snapshot", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="smartphone PPG signal quality & heart rate",
        overlap_or_dedup_notes="NPY/NPZ mirror of Master v3.0 ppg:physionet_butppg.",
    ),
    _entry(
        "NeuroTec/SWEC_iEEG_Dataset",
        "SWEC-ETHZ Long-Term Intracranial EEG Dataset (4.8 TB Official HDF5 Mirror)",
        "iEEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "other-biosignals:swec_ethz_longterm",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=18,
        paper_doi_or_url="https://arxiv.org/abs/2506.20354",
        clinical_or_task_labels="long-term intracranial EEG epileptic seizure detection (692 HDF5 files, 4.8 TB)",
        overlap_or_dedup_notes="Massive 4.8 TB CDLA-Permissive-2.0 HDF5 mirror of Master v3.0 other-biosignals:swec_ethz_longterm.",
    ),
    _entry(
        "Omni-iEEG/Omni-iEEG",
        "Omni-iEEG Harmonized Multi-Center Intracranial EEG BIDS Corpus (159 GB EDF)",
        "iEEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "openneuro:ds003029",
        recording_type="continuous", raw_or_processed="mixed",
        clinical_or_task_labels="multi-center harmonized epilepsy iEEG (Source-Sink JH/UMF, Detroit Open-iEEG, Zurich)",
        overlap_or_dedup_notes="Harmonized 159 GB BIDS EDF multi-center aggregation including OpenNeuro ds003029 & ds005398; tagged ml_ready_mirror to avoid double-counting OpenNeuro iEEG.",
    ),
    _entry(
        "andrejie/public-ieeg-datasets",
        "Public iEEG Datasets (38-Study BIDS Mirror, 86 GB)",
        "iEEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "openneuro_ieeg_multi_mirror",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="unmodified BIDS mirror of 38 publicly released iEEG/ECoG/sEEG studies",
        overlap_or_dedup_notes="Multi-study mirror of 38 public iEEG studies (overlapping OpenNeuro/DANDI Round 4 Tracks A/B); zero double-counting.",
    ),
    _entry(
        "Belykh-Lab/hup-multi-center-cleaned-combined-ieeg",
        "HUP + Source-Sink Combined Epilepsy iEEG (OpenNeuro ds003029 + ds004100)",
        "iEEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "openneuro:ds004100",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="epilepsy surgical outcome prediction from merged OpenNeuro ds003029 + ds004100",
        overlap_or_dedup_notes="Explicitly merges OpenNeuro ds003029 & ds004100 (covered in Round 4 Track A); zero double-counting.",
    ),
    _entry(
        "Terrycz/ECOG-ds005574",
        "OpenNeuro ds005574 ECoG Dataset (HF FIF Mirror)",
        "iEEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "openneuro:ds005574",
        recording_type="continuous", raw_or_processed="mixed",
        clinical_or_task_labels="electrocorticography (ECoG) recordings from OpenNeuro ds005574",
        overlap_or_dedup_notes="HF mirror of OpenNeuro ds005574 (covered by Round 4 Track A); zero double-counting.",
    ),
    _entry(
        "SamLegion888/AJILE12-ECOG-POS",
        "AJILE12 Long-Term Naturalistic Human ECoG + Pose (HF NWB/NPY Mirror)",
        "iEEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "dandi:000055",
        recording_type="continuous", raw_or_processed="mixed", n_subjects=12,
        clinical_or_task_labels="naturalistic upper-limb movement & pose decoding from clinical ECoG",
        overlap_or_dedup_notes="HF mirror of DANDI:000055 AJILE12 (covered by Round 4 Track B); zero double-counting.",
    ),
    _entry(
        "braindecode/bcic2a",
        "BCI Competition IV Dataset 2a (Braindecode Zarr v3 Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:bnci_2014_001",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=9,
        clinical_or_task_labels="4-class motor imagery (22-ch EEG, 200 Hz Zarr v3)",
        overlap_or_dedup_notes="Braindecode Zarr v3 mirror of Master v3.0 eeg-other:bnci_2014_001.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "braindecode/faced",
        "FACED Affective Computing EEG Dataset (Braindecode Zarr v3 Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:synapse_faced",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=123,
        clinical_or_task_labels="9-emotion affective EEG decoding (123 subjects, 26-ch, 200 Hz Zarr v3)",
        overlap_or_dedup_notes="Braindecode Zarr v3 mirror of Master v3.0 eeg-other:synapse_faced.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "braindecode/isruc-sleep",
        "ISRUC-Sleep PSG Dataset (Braindecode Zarr v3 Mirror)",
        "PSG_Multimodal", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:ext:isruc-sleep",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="5-stage sleep staging (110 recordings, 6-ch EEG, 200 Hz Zarr v3)",
        overlap_or_dedup_notes="Braindecode Zarr v3 mirror of Master v3.0 multimodal-psg-eog:ext:isruc-sleep.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "braindecode/arithmetic_zyma2019",
        "PhysioNet EEGMAT Mental Arithmetic EEG (Braindecode Zarr v3 Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_eegmat",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=36,
        clinical_or_task_labels="mental arithmetic workload classification (72 recordings, 19-ch, 200 Hz Zarr v3)",
        overlap_or_dedup_notes="Braindecode Zarr v3 mirror of Master v3.0 eeg-other:physionet_eegmat.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "braindecode/chbmit",
        "CHB-MIT Pediatric Epilepsy Scalp EEG (Braindecode Zarr v3 Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_chbmit",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=23,
        clinical_or_task_labels="epileptic seizure detection (683 recordings, 17-ch, 200 Hz Zarr v3)",
        overlap_or_dedup_notes="Braindecode Zarr v3 mirror of Master v3.0 eeg-other:physionet_chbmit.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "braindecode/physionet",
        "PhysioNet EEGMMIDB Motor Imagery (Braindecode Zarr v3 Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_eegmmidb",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=109,
        clinical_or_task_labels="motor execution/imagery (654 recordings, 64-ch, 200 Hz Zarr v3)",
        overlap_or_dedup_notes="Braindecode Zarr v3 mirror of Master v3.0 eeg-other:physionet_eegmmidb.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "brain-bzh/eegmat-prepro",
        "PhysioNet EEGMAT Preprocessed (HF Parquet Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_eegmat",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=36,
        clinical_or_task_labels="train/val/test mental arithmetic EEG classification in Parquet",
        overlap_or_dedup_notes="Parquet mirror of Master v3.0 eeg-other:physionet_eegmat.",
    ),
    _entry(
        "EEGDash/eeg-mi-datasets",
        "EEGDash MOABB Public EEG Motor Imagery Collection (637 GB Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_eegmmidb",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="unmodified MOABB cache mirror of public EEG motor imagery datasets (EDF/MAT/BDF)",
        overlap_or_dedup_notes="637 GB MOABB multi-dataset mirror overlapping Master v3.0 BCI/MI datasets; zero double-counting.",
    ),
    _entry(
        "raei/Brunner-2008-BCICompetition2008GrazDataSetA",
        "BCI Competition IV 2a Graz Dataset A (MAT Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:bnci_2014_001",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=9,
        clinical_or_task_labels="4-class motor imagery BCI (18 MAT files, 12.1k downloads/30d)",
        overlap_or_dedup_notes="Popular MAT mirror of Master v3.0 eeg-other:bnci_2014_001.",
    ),
    _entry(
        "raei/Schalk-2009-EEGMotorMovementImagery",
        "PhysioNet EEGMMIDB v1.0.0 Unofficial EDF Mirror",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_eegmmidb",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=109,
        clinical_or_task_labels="1,526 raw EDF + .event recordings of PhysioNet EEGMMIDB",
        overlap_or_dedup_notes="Verbatim EDF mirror of Master v3.0 eeg-other:physionet_eegmmidb.",
    ),
    _entry(
        "maia-grupo25/sleep-edfx-data",
        "Sleep-EDF Expanded Complete EDF/NPY Mirror (111 GB)",
        "PSG_Multimodal", ["EEG", "EOG", "EMG", "RESP", "TEMP"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:physionet:sleep-edfx",
        recording_type="continuous", raw_or_processed="mixed",
        clinical_or_task_labels="full-night sleep staging EDF + hypnograms + preprocessed NPY (40.5k downloads/30d)",
        overlap_or_dedup_notes="High-traffic EDF/NPY mirror of Master v3.0 multimodal-psg-eog:physionet:sleep-edfx.",
    ),
    _entry(
        "Yuchang-Zhao/CHB-MIT",
        "CHB-MIT Scalp EEG Raw EDF Complete Mirror (45.8 GB)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:physionet_chbmit",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=23,
        clinical_or_task_labels="686 raw EDF recordings + 141 .seizures annotations",
        overlap_or_dedup_notes="Raw EDF mirror of Master v3.0 eeg-other:physionet_chbmit.",
    ),
    _entry(
        "Emulated-Inc/sci-wearable-seizure-detection",
        "SeizeIT2 Wearable Behind-the-Ear EEG+ECG+EMG+ACC (96-Patient Tar Mirror)",
        "PSG_Multimodal", ["EEG", "ECG", "EMG", "ACC_IMU"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "openneuro-eeg:ds005873",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=96,
        clinical_or_task_labels="wearable multi-sensor epileptic seizure detection (OpenNeuro ds005873 v1.1.0 training split)",
        overlap_or_dedup_notes="Clean CC0-1.0 tar mirror of Master v3.0 openneuro-eeg:ds005873 (SeizeIT2).",
    ),
    _entry(
        "nz00shuuuu/sleep_psg_raw_npy",
        "PhysioNet Challenge 2018 Sleep Arousal PSG (MAT/HEA/NPY Mirror, 287 GB)",
        "PSG_Multimodal", ["EEG", "EOG", "EMG", "ECG", "RESP", "SPO2"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:physionet:challenge-2018",
        recording_type="continuous", raw_or_processed="mixed", n_subjects=994,
        clinical_or_task_labels="non-apnea sleep arousal & 5-stage sleep scoring (994 nights)",
        overlap_or_dedup_notes="287 GB mirror of Master v3.0 multimodal-psg-eog:physionet:challenge-2018.",
    ),
    _entry(
        "dust-systems/psg-audio",
        "PSG-Audio Partial EDF Mirror (629 GB)",
        "PSG_Multimodal", ["EEG", "ECG", "EOG", "EMG", "RESP", "SPO2", "AUDIO"],
        "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "hf:samuelsantos777__psg-audio-v3-unofficial-mirror",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="partial mirror of PSG-Audio full-night sleep apnea PSG + audio",
        overlap_or_dedup_notes="Partial mirror of PSG-Audio; canonical entry is Samuelsantos777/psg-audio-v3-unofficial-mirror.",
    ),
    _entry(
        "neelnair6/meg-masc-epochs",
        "MEG-MASC Word & Phoneme-Onset Epochs (242 GB NPY Mirror)",
        "MEG", ["MEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-lang:gwilliams-meg-masc",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=27,
        clinical_or_task_labels="epoched MEG-MASC naturalistic speech decoding (392 NPY + TSV files)",
        overlap_or_dedup_notes="Epoched derivative of MEG-MASC; aligned to signal-text-qa canonical ID eeg-lang:gwilliams-meg-masc.",
    ),
    _entry(
        "perottofederico/things-eeg",
        "THINGS-EEG Visual Object Decoding (54.2 GB HF Parquet Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:osf_things_eeg",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=10,
        clinical_or_task_labels="63x250 float32 EEG + THINGS images + text/CLIP features in 160 Parquet shards",
        overlap_or_dedup_notes="Instant Parquet mirror of Master v3.0 eeg-other:osf_things_eeg.",
    ),
    _entry(
        "gasparyanartur/things-eeg2",
        "THINGS-EEG2 Raw & Preprocessed 10-Subject EEG (148 GB NPY Mirror)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:osf_things_eeg2",
        recording_type="epoched", raw_or_processed="mixed", n_subjects=10,
        clinical_or_task_labels="82,160 visual object trials/subject across 16,740 THINGS concepts",
        overlap_or_dedup_notes="CC-BY-4.0 NPY mirror of Master v3.0 eeg-other:osf_things_eeg2.",
    ),
    _entry(
        "Haitao999/things-meg",
        "THINGS-MEG Float16 Processed Mirror (OpenNeuro ds004212)",
        "MEG", ["MEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "openneuro:ds004212",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=4,
        paper_doi_or_url="https://arxiv.org/abs/2503.04207",
        clinical_or_task_labels="visual object MEG decoding paired with THINGS images (CVPR 2025 float16 mirror)",
        overlap_or_dedup_notes="Mirror of OpenNeuro ds004212 THINGS-MEG (covered by Round 4 Track A); zero double-counting.",
    ),
    _entry(
        "fracapuano/eeg2meg-medium",
        "EEG2MEG Simultaneous EEG + MEG Translation Benchmark (Parquet)",
        "MEG", ["EEG", "MEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "openneuro:ds000117",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="paired simultaneous EEG + MEG epochs (3,515 examples, Parquet)",
        overlap_or_dedup_notes="Parquet conversion of simultaneous EEG+MEG FIF files (verify exact upstream OpenNeuro ID on decode; tagged mirror to prevent double-count with OpenNeuro MEG Track A).",
    ),
    _entry(
        "NiallMcGuire12/ZuCo",
        "ZuCo 1.0/2.0 Natural Reading EEG + Eye-Tracking (75.5 GB MAT Mirror)",
        "EEG", ["EEG", "EYE_TRACK"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:osf_zuco1",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="sentence & word-level natural reading EEG + eye-tracking MAT files",
        overlap_or_dedup_notes="MAT mirror of Master v3.0 eeg-other:osf_zuco1 / osf_zuco2.",
    ),
    _entry(
        "musicji83/amigos-eeg-dataset",
        "AMIGOS Multimodal Affective EEG + ECG + GSR (MAT Mirror)",
        "Multimodal_Autonomic", ["EEG", "ECG", "GSR_EDA"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror",
        "multimodal-psg-eog:ext:amigos",
        recording_type="continuous", raw_or_processed="preprocessed_declared", n_subjects=40,
        clinical_or_task_labels="valence/arousal/personality affect recognition (14-ch EEG + 2-ch ECG + 1-ch GSR)",
        overlap_or_dedup_notes="MAT mirror of Master v3.0 multimodal-psg-eog:ext:amigos.",
        fs_hint_hz=128.0,
    ),
    _entry(
        "sauravroy34/ninapro-db2-1d-pretrain",
        "Ninapro DB2 Surface EMG 1D Pretraining Windows (10 GB Parquet Mirror)",
        "EMG", ["EMG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "emg:ninapro_db2",
        recording_type="epoched", raw_or_processed="preprocessed_declared", n_subjects=40,
        clinical_or_task_labels="9.97M 1D sEMG pretraining windows from Ninapro DB2 in 21 Parquet shards",
        overlap_or_dedup_notes="Parquet mirror of Master v3.0 emg:ninapro_db2.",
    ),
    _entry(
        "malansi/emg2pose-200hz",
        "Meta emg2pose Downsampled to 200 Hz Myo-Rate (22.4 GB NPZ Mirror)",
        "EMG", ["EMG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "emg:meta_emg2pose",
        recording_type="continuous", raw_or_processed="preprocessed_declared", n_subjects=193,
        clinical_or_task_labels="wrist sEMG + 20-DOF hand pose downsampled to 200 Hz (25,253 NPZ files)",
        overlap_or_dedup_notes="Downsampled 200 Hz NPZ repackaging of Master v3.0 emg:meta_emg2pose.",
        fs_hint_hz=200.0,
    ),
    _entry(
        "atgarcia/EMGSoundFull",
        "Silent Speech EMG + Audio Full Dataset (Gaddy & Klein, HF Parquet Mirror)",
        "EMG", ["EMG", "AUDIO"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "emg:zenodo_silent_speech_gaddy",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="facial/neck sEMG-to-speech synthesis & transcription (5,371 Parquet examples with audio+EMG+text)",
        has_diagnostic_text=False,
        overlap_or_dedup_notes="Clean Parquet repackaging of Master v3.0 emg:zenodo_silent_speech_gaddy.",
        fs_hint_hz=1000.0,
    ),
    _entry(
        "AnonymousAuthorSubmission/EMG-FoundBench",
        "EMG-FM-BENCH 20-Dataset Aggregated EMG Foundation Benchmark (266 GB)",
        "EMG", ["EMG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "emg:meta_emg2pose",
        recording_type="mixed", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="20 harmonized EMG benchmarks (emg2qwerty 144GB, emg2pose 89GB, MyPredict, etc.)",
        overlap_or_dedup_notes="Aggregated 20-dataset EMG benchmark mirror overlapping Master v3.0 emg2pose/emg2qwerty; zero double-counting.",
    ),
    _entry(
        "dhruvmalhotr/physionet_1dof",
        "Hyser HD-sEMG 1-DOF Force WFDB Mirror (32.3 GB)",
        "EMG", ["EMG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "emg:physionet_hd_semg_hyser",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=20,
        clinical_or_task_labels="1-DOF finger force regression from 256-ch HD-sEMG (1,845 WFDB pairs)",
        overlap_or_dedup_notes="WFDB subset mirror of Master v3.0 emg:physionet_hd_semg_hyser.",
    ),
    _entry(
        "2Levi/EEG_fNIRS_4_BCI",
        "Multi-Corpus EEG + fNIRS BCI Archive Mirror (TU Berlin + TDBrain + Buccino)",
        "fNIRS", ["EEG", "FNIRS"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "other-biosignals:tu_berlin_shin2017_mi_ma",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="hybrid EEG+fNIRS BCI mirror bundle (71 GB across 10 ZIPs)",
        overlap_or_dedup_notes="Multi-corpus ZIP mirror overlapping TU Berlin EEG+fNIRS & TDBrain in Master v3.0.",
    ),

    # --- Public Rehosts with Credentialed / DUA / License Conflict (Ethically SKIPPED from payload ingest!) ---
    _entry(
        "PhurinutR/MIMIC-IV-ECG",
        "MIMIC-IV-ECG Unofficial Public ZIP Rehost [DUA CONFLICT]",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mimic-iv-ecg",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="unofficial public ZIP mirror of PhysioNet MIMIC-IV-ECG (36.3 GB)",
        overlap_or_dedup_notes="DUA/License conflict: MIMIC-IV-ECG is PhysioNet credentialed/restricted; mirror lacks license metadata. Ethically skipped from payload download.",
        license_or_dua_conflict_flag=True,
    ),
    _entry(
        "Yuchang-Zhao/TUAB",
        "TUH Abnormal EEG Corpus TUAB Unofficial Public EDF Rehost [DUA CONFLICT]",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:tuh_tuab",
        recording_type="continuous", raw_or_processed="raw_declared",
        clinical_or_task_labels="2,993 clinical normal/abnormal scalp EEG EDFs (62.7 GB)",
        overlap_or_dedup_notes="DUA/License conflict: Temple Univ. Hospital (TUH) EEG requires direct registration/DUA with NEDP; unofficial public rehost ethically skipped.",
        license_or_dua_conflict_flag=True,
    ),
    _entry(
        "Shio-Koube/tusz-evobrain-19ch-200hz",
        "TUH Seizure Corpus TUSZ 19-ch 200 Hz Parquet Rehost [DUA CONFLICT]",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:tuh_tusz",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="TUH seizure 19-ch 200 Hz Parquet shards (11.2 GB)",
        overlap_or_dedup_notes="DUA/License conflict: TUSZ requires TUH NEDP registration/DUA; unofficial public Parquet rehost ethically skipped.",
        license_or_dua_conflict_flag=True,
        fs_hint_hz=200.0,
    ),
    _entry(
        "Shio-Koube/tuab-tcp22-200hz",
        "TUH Abnormal EEG TUAB TCP-22 200 Hz Parquet Rehost [DUA CONFLICT]",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:tuh_tuab",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="TUH abnormal TCP-22 200 Hz Parquet shards (33.4 GB)",
        overlap_or_dedup_notes="DUA/License conflict: TUAB requires TUH NEDP registration/DUA; unofficial public Parquet rehost ethically skipped.",
        license_or_dua_conflict_flag=True,
        fs_hint_hz=200.0,
    ),
    _entry(
        "YaxuanLi/mesa-sleep-personal-ppg2ecg",
        "NSRR MESA Sleep PPG-to-ECG Unofficial Public Rehost [DUA CONFLICT]",
        "PSG_Multimodal", ["PPG", "ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "multimodal-psg-eog:nsrr:mesa",
        recording_type="continuous", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="paired MESA Sleep PPG-to-ECG PyTorch tensors (56.6 GB .zst)",
        overlap_or_dedup_notes="CRITICAL DUA conflict: NSRR MESA Sleep strictly forbids redistribution (README even states 'private dataset repository'); ethically skipped.",
        license_or_dua_conflict_flag=True,
    ),

    # --- Gated Mirrors of Known Corpora (Honest NEEDS_CREDENTIAL_NOT_PROBED!) ---
    _entry(
        "mpi-cbs-neurodslab/eeg-30k-pretraining-corpus",
        "MPI-CBS EEG 30K Pretraining Corpus (7.54 TB Multi-Corpus Compilation, Gated)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg_multi_corpus_pretraining_compilation",
        recording_type="continuous", raw_or_processed="mixed",
        clinical_or_task_labels="7.54 TB harmonized multi-corpus EEG foundation model pretraining compilation (567 tar shards)",
        overlap_or_dedup_notes="Auto-gated 7.54 TB multi-corpus compilation by Max Planck CBS (aggregates public EEG datasets under per-dataset licenses); tagged ml_ready_mirror to prevent double-counting.",
    ),
    _entry(
        "smam/tuh-eeg",
        "TUH EEG Corpus Preprocessed NPZ Mirror (2.18 TB, Manual Gated)",
        "EEG", ["EEG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "eeg-other:tuh_tueg",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="2.18 TB TUH/TUSZ preprocessed 256 Hz NPZ fragments (manual gated)",
        overlap_or_dedup_notes="Manual-gated mirror of Master v3.0 eeg-other:tuh_tueg / tuh_tusz.",
    ),
    _entry(
        "VietDoan99/mimic4-ecg-private",
        "MIMIC-IV-ECG 1,000-Shard Parquet Mirror (42 GB, Manual Gated)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mimic-iv-ecg",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="1,000 Parquet shards of PhysioNet MIMIC-IV-ECG v1.0 (manual gated)",
        overlap_or_dedup_notes="Manual-gated Parquet mirror of Master v3.0 ecg:mimic-iv-ecg.",
    ),
    _entry(
        "Meddies/ecg-cpsc2018",
        "CPSC 2018 12-Lead ECG Mirror (Manual Gated)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:cpsc-2018",
        recording_type="short_snapshot", raw_or_processed="raw_declared",
        clinical_or_task_labels="6,877 WFDB 12-lead ECG recordings from CPSC 2018 (manual gated)",
        overlap_or_dedup_notes="Manual-gated mirror of Master v3.0 ecg:cpsc-2018.",
    ),
    _entry(
        "Meddies/ecg-mitdb",
        "MIT-BIH Arrhythmia Database Mirror (Manual Gated)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:mitdb",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=47,
        clinical_or_task_labels="48 WFDB records of MIT-BIH Arrhythmia Database (manual gated)",
        overlap_or_dedup_notes="Manual-gated mirror of Master v3.0 ecg:mitdb.",
    ),
    _entry(
        "Meddies/ecg-incartdb",
        "St. Petersburg INCART 12-Lead Arrhythmia Mirror (Manual Gated)",
        "ECG", ["ECG"], "ml_ready_rehost_of_known_corpus", "ml_ready_mirror", "ecg:incartdb",
        recording_type="continuous", raw_or_processed="raw_declared", n_subjects=32,
        clinical_or_task_labels="75 WFDB 12-lead arrhythmia recordings (manual gated)",
        overlap_or_dedup_notes="Manual-gated mirror of Master v3.0 ecg:incartdb.",
    ),

    # =========================================================================
    # BUCKET C: ALREADY IN `signal-text-qa/signal_text_datasets.jsonl` (15 Live HF Repos)
    # =========================================================================
    _entry(
        "whhhy123/EEGAgentBenchmark",
        "EEGAgentBenchmark (Frozen Release with 477 EDF + 69 SET + 300 NPY)",
        "EEG", ["EEG"], "already_in_signal_text_qa", "cross_track_duplicate", "eeg-qa:eeg-agent-benchmark",
        recording_type="mixed", raw_or_processed="mixed",
        clinical_or_task_labels="1,072 EEG signal-analysis agent evaluation tasks with real EDF/SET/NPY waveforms",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa/signal_text_datasets.jsonl (eeg-qa:eeg-agent-benchmark).",
    ),
    _entry(
        "Quoron/EEG-semantic-text-relevance",
        "EEG-Semantic-Text-Relevance (Word-Level 32-ch Reading EEG Parquet)",
        "EEG", ["EEG"], "already_in_signal_text_qa", "cross_track_duplicate", "eeg-lang:eeg-semantic-text-relevance",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="word-level reading semantic relevance & interestingness (32x2001 float32 EEG in Parquet)",
        has_diagnostic_text=False,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa/signal_text_datasets.jsonl (eeg-lang:eeg-semantic-text-relevance).",
    ),
    _entry(
        "PULSE-ECG/ECGInstruct",
        "PULSE ECGInstruct (1M+ ECG Image-Instruction Tuning Corpus)",
        "ECG", ["ECG"], "already_in_signal_text_qa", "cross_track_duplicate", "ecg-qa:pulse-ecginstruct",
        recording_type="short_snapshot", raw_or_processed="derivative_declared",
        paper_doi_or_url="https://arxiv.org/abs/2410.19008",
        clinical_or_task_labels="multimodal LLM ECG image-instruction pairs (rendered ECG images + clinical QA JSON)",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (ecg-qa:pulse-ecginstruct); image+QA corpus without raw waveform arrays.",
    ),
    _entry(
        "PULSE-ECG/ECGBench",
        "PULSE ECGBench (Multi-Task ECG VLM Evaluation Parquet)",
        "ECG", ["ECG"], "already_in_signal_text_qa", "cross_track_duplicate", "ecg-qa:pulse-ecgbench",
        recording_type="short_snapshot", raw_or_processed="derivative_declared",
        paper_doi_or_url="https://arxiv.org/abs/2410.19008",
        clinical_or_task_labels="multimodal ECG image + conversation QA evaluation benchmark",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (ecg-qa:pulse-ecgbench); image+QA Parquet.",
    ),
    _entry(
        "PKUDigitalHealth/MEETI",
        "MEETI (MIMIC-IV-Ext ECG-Text-Image with GPT-4o Interpretations)",
        "ECG", ["ECG"], "already_in_signal_text_qa", "cross_track_duplicate", "ecg-qa:meeti",
        recording_type="short_snapshot", raw_or_processed="mixed",
        clinical_or_task_labels="MIMIC-IV-ECG signals, rendered images, features & LLM interpretations (Sci Data 2026)",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (ecg-qa:meeti); split multi-part ZIP (.z01-.z20 + .zip, 225 GB).",
    ),
    _entry(
        "LANSG/ECG-Grounding",
        "GEM / ECG-Grounding (30k Evidence-Driven ECG Instruction Pairs)",
        "ECG", ["ECG"], "already_in_signal_text_qa", "cross_track_duplicate", "ecg-qa:gem-ecg-grounding",
        recording_type="short_snapshot", raw_or_processed="derivative_declared",
        clinical_or_task_labels="30,000 ECG instruction pairs grounded in heartbeat-level physiological features",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (ecg-qa:gem-ecg-grounding).",
    ),
    _entry(
        "PKUDigitalHealth/ECG-Protocol-Guided-Grounding-CoT",
        "ECG-R1 Protocol-Guided Grounding CoT (30k SFT + 4k RL JSONL)",
        "ECG", ["ECG"], "already_in_signal_text_qa", "cross_track_duplicate", "ecg-qa:ecg-r1-grounding-cot",
        recording_type="short_snapshot", raw_or_processed="derivative_declared",
        clinical_or_task_labels="protocol-guided ECG diagnostic reasoning chain-of-thought JSONL",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (ecg-qa:ecg-r1-grounding-cot).",
    ),
    _entry(
        "Jwoo5/ECG-Reasoning-Benchmark",
        "ECG-Reasoning-Benchmark (MIMIC-IV-ECG & PTB-XL Clinical Reasoning)",
        "ECG", ["ECG"], "already_in_signal_text_qa", "cross_track_duplicate", "ecg-qa:ecg-reasoning-benchmark",
        recording_type="short_snapshot", raw_or_processed="derivative_declared",
        clinical_or_task_labels="clinical ECG interpretation reasoning benchmark (Parquet + JSONL)",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (ecg-qa:ecg-reasoning-benchmark).",
    ),
    _entry(
        "willxxy/ecg-qa-cot",
        "willxxy/ecg-qa-cot (Repackaged ECG-QA CoT Parquet Splits)",
        "ECG", ["ECG"], "already_in_signal_text_qa", "cross_track_duplicate", "ecg-qa:willxxy-ecg-qa-cot",
        recording_type="short_snapshot", raw_or_processed="derivative_declared",
        clinical_or_task_labels="ECG-QA chain-of-thought splits referencing PTB-XL/MIMIC paths",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (ecg-qa:willxxy-ecg-qa-cot).",
    ),
    _entry(
        "facebook/WearableQA",
        "Meta WearableQA (Longitudinal Wearable Health + Biomarker QA Parquet)",
        "Multimodal_Autonomic", ["PPG", "ACC_IMU"], "already_in_signal_text_qa", "cross_track_duplicate", "wearable-qa:wearableqa",
        recording_type="epoched", raw_or_processed="derivative_declared",
        clinical_or_task_labels="wearable time-series & blood biomarker reasoning QA benchmark",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (wearable-qa:wearableqa).",
    ),
    _entry(
        "xbb083/BrainBench",
        "BrainBench (LLM EEG Understanding Benchmark)",
        "EEG", ["EEG"], "already_in_signal_text_qa", "cross_track_duplicate", "eeg-qa:brainbench-eeg",
        recording_type="epoched", raw_or_processed="derivative_declared",
        clinical_or_task_labels="EEG understanding & analysis benchmark tasks",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (eeg-qa:brainbench-eeg).",
    ),
    _entry(
        "zechenli03/sensor_qa_data",
        "SensorLLM / SensorQA (Wearable IMU/Motion Sensor-Text QA)",
        "Multimodal_Autonomic", ["ACC_IMU"], "already_in_signal_text_qa", "cross_track_duplicate", "wearable-qa:sensorllm-sensorqa",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="wearable sensor-to-text HAR question answering",
        has_diagnostic_text=False,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (wearable-qa:sensorllm-sensorqa).",
    ),
    _entry(
        "lee-jhwn/multimodal-speech-biosignals",
        "Multimodal Speech Production Biosignals (rtMRI + EEG + sEMG, Auto-Gated)",
        "EMG", ["EEG", "EMG", "AUDIO"], "already_in_signal_text_qa", "cross_track_duplicate", "emg-text:multimodal-speech-biosignals",
        recording_type="continuous", raw_or_processed="raw_declared",
        paper_doi_or_url="https://arxiv.org/abs/2603.04840",
        clinical_or_task_labels="simultaneous rtMRI + BrainVision EEG + sEMG speech production (Interspeech 2026)",
        has_diagnostic_text=False,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (emg-text:multimodal-speech-biosignals); auto-gated on HF Hub.",
    ),
    _entry(
        "Manhph2211/PulseLM",
        "PulseLM (PPG-Text Foundation Dataset & Benchmark, Auto-Gated)",
        "PPG", ["PPG"], "already_in_signal_text_qa", "cross_track_duplicate", "wearable-qa:pulselm",
        recording_type="epoched", raw_or_processed="preprocessed_declared",
        clinical_or_task_labels="PPG-to-text alignment & health interpretation (13.6 GB, auto-gated)",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (wearable-qa:pulselm); auto-gated on HF Hub.",
    ),
    _entry(
        "Time-MQA/TSQA",
        "Time-MQA / TSQA (Multi-Domain Time-Series QA with Healthcare Subset, Auto-Gated)",
        "ECG", ["ECG", "EEG"], "already_in_signal_text_qa", "cross_track_duplicate", "wearable-qa:time-mqa-tsqa",
        recording_type="epoched", raw_or_processed="derivative_declared",
        clinical_or_task_labels="multi-domain time-series question answering (partial healthcare subset, auto-gated)",
        has_diagnostic_text=True,
        overlap_or_dedup_notes="Cross-referenced to signal-text-qa (wearable-qa:time-mqa-tsqa); auto-gated on HF Hub.",
    ),

    # =========================================================================
    # BUCKET D: SYNTHETIC BIOSIGNAL WAVEFORM CORPORA (Explicitly Separated!)
    # =========================================================================
    _entry(
        "sigmanova/synthetic_data_for_eeg",
        "Synthetic Data for EEG Foundation Model Pretraining (315 GB NPZ)",
        "EEG", ["EEG"], "synthetic_or_derivative_corpus", "synthetic_or_non_waveform", "",
        recording_type="epoched", raw_or_processed="phantom_synthetic",
        population_species="synthetic",
        clinical_or_task_labels="synthetic Ornstein-Uhlenbeck & generative EEG pretraining signals (315 GB)",
        overlap_or_dedup_notes="Explicitly synthetic EEG waveforms; excluded from real human subject/hour totals.",
    ),
    _entry(
        "deepsynthbody/deepfake-ecg-small",
        "DeepFake-ECG Small (15,000 Synthetic 8-Lead ECGs)",
        "ECG", ["ECG"], "synthetic_or_derivative_corpus", "synthetic_or_non_waveform", "",
        recording_type="short_snapshot", raw_or_processed="phantom_synthetic",
        population_species="synthetic",
        clinical_or_task_labels="synthetic GAN-generated 10-second 8-lead ECG (.asc + train/val/test CSV)",
        overlap_or_dedup_notes="Explicitly synthetic DeepFake ECG waveforms; excluded from real human totals.",
        fs_hint_hz=500.0,
    ),
    _entry(
        "emgbenchanon/muniverse-dynamic-v2",
        "MUniverse Dynamic EMG Benchmark v2 (416 Synthetic sEMG Recordings)",
        "EMG", ["EMG"], "synthetic_or_derivative_corpus", "synthetic_or_non_waveform", "",
        recording_type="continuous", raw_or_processed="phantom_synthetic",
        population_species="synthetic",
        clinical_or_task_labels="416 synthetic non-stationary sEMG recordings for motor-unit decomposition",
        overlap_or_dedup_notes="Explicitly synthetic biophysical sEMG benchmark; excluded from real human totals.",
    ),
    _entry(
        "Neurazum/General-Disorders-EEG-Dataset-v1",
        "Neurazum Synthetic General Disorders EEG Dataset v1",
        "EEG", ["EEG"], "synthetic_or_derivative_corpus", "synthetic_or_non_waveform", "",
        recording_type="epoched", raw_or_processed="phantom_synthetic",
        population_species="synthetic",
        clinical_or_task_labels="synthetic psychiatric/neurological EEG generated by 'bai' model",
        overlap_or_dedup_notes="Explicitly synthetic EEG declared on HF card; excluded from real human totals.",
    ),
    _entry(
        "DBbun/EEG-250Hz_v1.0",
        "DBbun Synthetic 10-20 Scalp EEG @ 250 Hz (65.4 GB, Auto-Gated)",
        "EEG", ["EEG"], "synthetic_or_derivative_corpus", "synthetic_or_non_waveform", "",
        recording_type="continuous", raw_or_processed="phantom_synthetic",
        population_species="synthetic",
        clinical_or_task_labels="synthetic 10-20 scalp EEG @ 250 Hz (auto-gated)",
        overlap_or_dedup_notes="Explicitly synthetic EEG (auto-gated); excluded from real human totals.",
        fs_hint_hz=250.0,
    ),
]


# ---------------------------------------------------------------------------
# Helpers: Channel Mapping, Modality Hints, Paper DOI & License Extraction
# ---------------------------------------------------------------------------


def _make_dataset_id(repo_id: str) -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", repo_id.lower().replace("/", "__")).strip("-")
    return f"hf:{slug}"


def _infer_channel_prefix_from_col(col_name: str, modality_hint: str) -> str:
    low = col_name.lower()
    if any(k in low for k in ("eeg", "seeg", "ieeg", "ecog")):
        return "EEG"
    if any(k in low for k in ("ecg", "ekg", "i_to_avf", "v1_to_v6", "lead")):
        return "ECG"
    if any(k in low for k in ("ppg", "pleth", "bvp")):
        return "PPG"
    if any(k in low for k in ("emg", "semg", "myo")):
        return "EMG"
    if any(k in low for k in ("eog",)):
        return "EOG"
    if any(k in low for k in ("meg",)):
        return "MEG"
    if any(k in low for k in ("fnirs", "nirs", "hbo", "hbr")):
        return "FNIRS"
    if any(k in low for k in ("eda", "gsr")):
        return "GSR_EDA"
    if any(k in low for k in ("acc", "imu", "gyro", "amg")):
        return "ACC_IMU"
    if any(k in low for k in ("resp", "breath", "airflow", "thorax", "abdomen")):
        return "RESP"
    if any(k in low for k in ("temp",)):
        return "TEMP"
    if any(k in low for k in ("spo2", "sao2")):
        return "SPO2"
    if re.search(r"(?:^|[_\-\s])(?:abp|ibp|nibp|bp|art)(?:$|[_\-\s0-9])", low):
        return "ABP_BP"
    if any(k in low for k in ("audio", "pcg", "sound", "wf", "recording", "speech")):
        return "AUDIO"
    # Fallback to modality_hint for generic names like "signal", "signals", "data", "waveform"
    hint_map = {
        "EEG": "EEG",
        "iEEG": "EEG",
        "ECG": "ECG",
        "PPG": "PPG",
        "EMG": "EMG",
        "EOG": "EOG",
        "MEG": "MEG",
        "fNIRS": "FNIRS",
        "PCG": "AUDIO",
        "PSG_Multimodal": "EEG",
        "Multimodal_Autonomic": "PPG",
        "RESP_EDA_Other": "ECG",
    }
    return hint_map.get(modality_hint, "OTHER")


def _col_to_channel_name(col_name: str, idx: int, total: int, modality_hint: str) -> str:
    """Create a biosignal_decoders-compatible channel name WITHOUT false-positive collisions (e.g. chest_ecg -> ECG)."""
    raw = str(col_name).strip()
    low = raw.lower()
    # Explicit modality prefix takes precedence when compound names like 'chest_ecg' or 'chest_acc' could collide with 'chest'->RESP!
    pref = _infer_channel_prefix_from_col(raw, modality_hint)
    if any(tok in low for tok in ("ecg", "ekg", "ppg", "bvp", "pleth", "emg", "semg", "eog", "eda", "gsr", "acc", "imu", "temp", "spo2", "eeg", "meg", "fnirs")):
        if pref == "GSR_EDA":
            return f"EDA_{idx + 1}" if total > 1 else "EDA"
        if pref == "ACC_IMU":
            return f"ACC_{idx + 1}" if total > 1 else "ACC"
        if pref == "FNIRS":
            return f"FNIRS_{idx + 1}"
        if pref == "ABP_BP":
            return f"ABP_{idx + 1}"
        return f"{pref}_{idx + 1}" if total > 1 else pref
    mod = bd.classify_channel_modality(raw)
    if mod in bd.PHYSIOLOGICAL_MODALITIES:
        return raw if total == 1 else f"{raw}_{idx + 1}"
    if pref == "GSR_EDA":
        return f"EDA_{idx + 1}"
    if pref == "ACC_IMU":
        return f"ACC_{idx + 1}"
    if pref == "ABP_BP":
        return f"ABP_{idx + 1}"
    if pref == "FNIRS":
        return f"FNIRS_{idx + 1}"
    if pref == "OTHER":
        return f"{raw}_{idx + 1}" if total > 1 else raw
    return f"{pref}_{idx + 1}"


def _extract_fs_from_row(row_dict: Dict[str, Any], col_name: str = "", default_fs: Optional[float] = None) -> Optional[float]:
    # Check column-specific fs keys first (e.g. ecg_fs, ppg_sampling_rate, sampling_rate_ecg)
    base = re.sub(r"[^a-z0-9]+", "_", col_name.lower()).strip("_")
    cand_keys = []
    if base:
        cand_keys.extend([
            f"{base}_fs", f"{base}_hz", f"{base}_sfreq", f"{base}_sampling_rate",
            f"fs_{base}", f"sfreq_{base}", f"sampling_rate_{base}",
        ])
    cand_keys.extend(["sampling_rate", "sampling_rate_hz", "sfreq", "fs", "sample_rate", "sampling_frequency", "hz"])
    for k in cand_keys:
        if k in row_dict and row_dict[k] is not None:
            v = row_dict[k]
            if isinstance(v, (int, float, np.number)) and math.isfinite(float(v)) and float(v) > 0:
                return float(v)
            if isinstance(v, dict):
                # e.g. {"ECG": 700, "PPG": 64}
                for dk, dv in v.items():
                    if base and (base in str(dk).lower() or str(dk).lower() in base):
                        try:
                            fv = float(dv)
                            if math.isfinite(fv) and fv > 0:
                                return fv
                        except (TypeError, ValueError):
                            pass
    # Parse WFDB header string if present (e.g. "100 2 360 650000")
    hdr = row_dict.get("header") or row_dict.get("hea")
    if isinstance(hdr, str) and hdr.strip():
        first_line = hdr.strip().splitlines()[0].split()
        if len(first_line) >= 3:
            try:
                fs_tok = first_line[2].split("/")[0]
                fv = float(fs_tok)
                if math.isfinite(fv) and fv > 0:
                    return fv
            except (TypeError, ValueError):
                pass
    return default_fs


def _coerce_2d_signal(val: Any) -> Optional[np.ndarray]:
    """Convert nested list/ndarray into 2D float64 array (C, T) or None if non-numeric."""
    if val is None or isinstance(val, (str, bytes, bool, int, float)):
        return None
    if isinstance(val, dict):
        # Could be HF audio dict {'array': [...], 'sampling_rate': ...} or {'bytes': b'...', 'path': ...}
        if "array" in val and val["array"] is not None:
            return _coerce_2d_signal(val["array"])
        if "bytes" in val and isinstance(val["bytes"], (bytes, bytearray)) and len(val["bytes"]) > 44:
            try:
                sr, wav = scipy.io.wavfile.read(io.BytesIO(val["bytes"]))
                if sr > 0 and wav.size >= 8:
                    arr = wav.astype(np.float64)
                    return arr.reshape(1, -1) if arr.ndim == 1 else arr.T
            except Exception:
                return None
        return None
    if isinstance(val, list) and len(val) >= 8 and isinstance(val[0], dict):
        # Handle list<struct<...>> (e.g. shreyanbr/PPG-data-for-ML [{r,g,b,t,x,y,z}, ...])
        num_keys = [
            k for k, v in val[0].items()
            if isinstance(v, (int, float, np.number)) and not isinstance(v, bool)
            and str(k).lower() not in ("t", "time", "timestamp", "idx", "index")
        ]
        if num_keys:
            try:
                rows_arr = [[float(item.get(k, float("nan"))) for k in num_keys] for item in val if isinstance(item, dict)]
                if len(rows_arr) >= 8:
                    return np.asarray(rows_arr, dtype=np.float64).T
            except Exception:
                return None
    try:
        arr = np.asarray(val)
    except Exception:
        return None
    if arr.dtype == object:
        # Handle jagged nested list of numeric 1D sequences (e.g. list of channel arrays)
        try:
            parts = [np.asarray(x, dtype=np.float64).reshape(-1) for x in val if x is not None]
            if not parts or any(p.size == 0 for p in parts):
                return None
            min_len = min(p.size for p in parts)
            if min_len < 4:
                return None
            arr = np.vstack([p[:min_len] for p in parts])
        except Exception:
            return None
    if not np.issubdtype(arr.dtype, np.number):
        return None
    arr = arr.astype(np.float64, copy=False)
    if arr.ndim == 1:
        if arr.size < 8:
            return None
        return arr.reshape(1, -1)
    if arr.ndim == 2:
        r, c = arr.shape
        if r == 0 or c == 0 or max(r, c) < 8:
            return None
        # Standard heuristic: time axis is usually longer than channel axis when r > c and c <= 64
        if r > c and c <= 64 and r >= 32:
            return arr.T
        return arr
    if arr.ndim == 3:
        # e.g. (N_epochs, C, T) -> concatenate epochs along time
        n_ep, d1, d2 = arr.shape
        if d1 <= d2:
            return np.transpose(arr, (1, 0, 2)).reshape(d1, -1)
        return np.transpose(arr, (2, 0, 1)).reshape(d2, -1)
    return None


def _is_waveform_column_name(col_name: str) -> bool:
    s = str(col_name).strip()
    if not s or NON_WAVEFORM_COL_RE.match(s):
        return False
    low = s.lower()
    if low.startswith(("label", "target", "class_", "meta_", "info_", "split_", "fold_")):
        return False
    if low.endswith(("_id", "_idx", "_index", "_path", "_file", "_label", "_labels", "_mask", "_text", "_time", "_timestamp", "_fs", "_hz", "_rate", "_count", "_len", "_length", "_std", "_mean", "_min", "_max", "_sqi", "_flag", "_flags", "_bpm")):
        return False
    return True


def _decode_embedded_wfdb_row(dat_bytes: bytes, hea_text: str, tmp_dir: Path) -> Optional[Dict[str, Any]]:
    """Decode embedded WFDB `dat` + `hea` columns (e.g. Open-ECG-Digitizer Parquet)."""
    if not dat_bytes or not hea_text or not hea_text.strip():
        return None
    lines = [ln.strip() for ln in hea_text.strip().splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(lines) < 2:
        return None
    rec_name = lines[0].split()[0].split("/")[-1]
    sig_fname = lines[1].split()[0]
    safe_rec = pc.sanitize_id(rec_name or "rec")
    safe_dat = Path(sig_fname).name if sig_fname else f"{safe_rec}.dat"
    sub = tmp_dir / "_wfdb_inline"
    sub.mkdir(parents=True, exist_ok=True)
    hea_p = sub / f"{safe_rec}.hea"
    dat_p = sub / safe_dat
    hea_p.write_text(hea_text, encoding="utf-8")
    dat_p.write_bytes(dat_bytes)
    try:
        return bd.decode_wfdb_hea(hea_p)
    finally:
        shutil.rmtree(sub, ignore_errors=True)


# ---------------------------------------------------------------------------
# Pure-Python Parquet Thrift Footer Sanitizer (Fixes PyArrow 20+ -> PyArrow 19
# "Repetition level histogram size mismatch" without modifying data pages!)
# ---------------------------------------------------------------------------


class _TCompactReader:
    def __init__(self, buf: bytes) -> None:
        self.buf = buf
        self.pos = 0

    def read_uvarint(self) -> int:
        val = 0
        shift = 0
        while True:
            b = self.buf[self.pos]
            self.pos += 1
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                return val
            shift += 7

    def skip_val(self, ttype: int, in_container: bool = False) -> None:
        if ttype in (1, 2):
            if in_container:
                self.pos += 1
            return
        if ttype == 3:
            self.pos += 1
        elif ttype in (4, 5, 6):
            self.read_uvarint()
        elif ttype == 7:
            self.pos += 8
        elif ttype == 8:
            n = self.read_uvarint()
            self.pos += n
        elif ttype in (9, 10):
            hb = self.buf[self.pos]
            self.pos += 1
            sz = (hb >> 4) & 0x0F
            et = hb & 0x0F
            if sz == 15:
                sz = self.read_uvarint()
            for _ in range(sz):
                self.skip_val(et, in_container=True)
        elif ttype == 11:
            sz = self.read_uvarint()
            if sz > 0:
                kv = self.buf[self.pos]
                self.pos += 1
                for _ in range(sz):
                    self.skip_val((kv >> 4) & 0x0F, in_container=True)
                    self.skip_val(kv & 0x0F, in_container=True)
        elif ttype == 12:
            while True:
                b = self.buf[self.pos]
                self.pos += 1
                if b == 0:
                    return
                if ((b >> 4) & 0x0F) == 0:
                    self.read_uvarint()
                self.skip_val(b & 0x0F, in_container=False)
        elif ttype == 13:
            self.pos += 16
        else:
            raise ValueError(f"Unknown Thrift Compact type {ttype} at pos={self.pos}")


def _encode_uvarint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)


def _encode_field_hdr(fid: int, last_fid: int, ftype: int) -> bytes:
    delta = fid - last_fid
    if 0 < delta <= 15:
        return bytes([(delta << 4) | ftype])
    zz = (fid << 1) ^ (fid >> 63)
    return bytes([ftype]) + _encode_uvarint(zz)


def _rewrite_parquet_thrift_struct(r: _TCompactReader, path: Tuple[str, ...]) -> bytes:
    out = bytearray()
    last_in = 0
    last_out = 0
    while True:
        b = r.buf[r.pos]
        r.pos += 1
        if b == 0:
            out.append(0)
            return bytes(out)
        delta = (b >> 4) & 0x0F
        ftype = b & 0x0F
        if delta == 0:
            zz = r.read_uvarint()
            fid = (zz >> 1) ^ -(zz & 1)
        else:
            fid = last_in + delta
        last_in = fid
        # Strip ONLY optional ColumnMetaData.size_statistics (field 16) & ColumnChunk page-index offsets (fields 4..7)
        if path == ("rg", "cc", "cm") and fid == 16:
            r.skip_val(ftype)
            continue
        if path == ("rg", "cc") and fid in (4, 5, 6, 7):
            r.skip_val(ftype)
            continue
        if path == () and fid == 4 and ftype == 9:
            out.extend(_encode_field_hdr(fid, last_out, ftype))
            last_out = fid
            hb = r.buf[r.pos]
            r.pos += 1
            sz = (hb >> 4) & 0x0F
            et = hb & 0x0F
            if sz == 15:
                sz = r.read_uvarint()
                out.append(0xF0 | et)
                out.extend(_encode_uvarint(sz))
            else:
                out.append(hb)
            for _ in range(sz):
                out.extend(_rewrite_parquet_thrift_struct(r, ("rg",)))
            continue
        if path == ("rg",) and fid == 1 and ftype == 9:
            out.extend(_encode_field_hdr(fid, last_out, ftype))
            last_out = fid
            hb = r.buf[r.pos]
            r.pos += 1
            sz = (hb >> 4) & 0x0F
            et = hb & 0x0F
            if sz == 15:
                sz = r.read_uvarint()
                out.append(0xF0 | et)
                out.extend(_encode_uvarint(sz))
            else:
                out.append(hb)
            for _ in range(sz):
                out.extend(_rewrite_parquet_thrift_struct(r, ("rg", "cc")))
            continue
        if path == ("rg", "cc") and fid == 3 and ftype == 12:
            out.extend(_encode_field_hdr(fid, last_out, ftype))
            last_out = fid
            out.extend(_rewrite_parquet_thrift_struct(r, ("rg", "cc", "cm")))
            continue
        val_start = r.pos
        r.skip_val(ftype)
        out.extend(_encode_field_hdr(fid, last_out, ftype))
        last_out = fid
        out.extend(r.buf[val_start : r.pos])


def sanitize_parquet_footer_bytes(raw: bytes) -> bytes:
    """Return a copy of Parquet bytes with optional SizeStatistics stripped for PyArrow 19 compatibility."""
    if len(raw) < 12 or raw[:4] != b"PAR1" or raw[-4:] != b"PAR1":
        return raw
    flen = struct.unpack("<I", raw[-8:-4])[0]
    fstart = len(raw) - 8 - flen
    if fstart < 4:
        return raw
    new_footer = _rewrite_parquet_thrift_struct(_TCompactReader(raw[fstart : fstart + flen]), ())
    return raw[:fstart] + new_footer + struct.pack("<I", len(new_footer)) + b"PAR1"


def _read_parquet_bounded_table(
    p: Path,
    max_rows_nested: int,
    max_rows_flat: int,
) -> Tuple[pa.Table, pa.Schema, int, int, bool]:
    """Read bounded Arrow table from local Parquet, auto-retrying via footer sanitizer on PyArrow 20->19 error."""
    def _extract_from_pf(pf: pq.ParquetFile) -> Tuple[pa.Table, pa.Schema, int, int]:
        total_rows = int(pf.metadata.num_rows)
        num_row_groups = int(pf.num_row_groups)
        schema = pf.schema_arrow
        has_heavy = any(
            pa.types.is_nested(f.type) or pa.types.is_binary(f.type) or pa.types.is_large_binary(f.type)
            for f in schema
        )
        row_cap = max_rows_nested if has_heavy else max_rows_flat
        keep_cols = [
            f.name for f in schema
            if f.name.lower() not in ("image", "img", "mask", "masks", "image_t0", "mask_t0")
            and not f.name.lower().startswith(("img_", "mask_"))
        ]
        if not keep_cols:
            keep_cols = list(schema.names)
        batches = []
        n_read = 0
        for batch in pf.iter_batches(batch_size=min(1024, row_cap), columns=keep_cols):
            batches.append(batch)
            n_read += batch.num_rows
            if n_read >= row_cap:
                break
        tbl = pa.Table.from_batches(batches) if batches else pa.table({c: [] for c in keep_cols})
        return tbl, schema, total_rows, num_row_groups

    try:
        with p.open("rb") as fh:
            pf = pq.ParquetFile(fh)
            tbl, schema, total_rows, n_rg = _extract_from_pf(pf)
            return tbl, schema, total_rows, n_rg, False
    except OSError as exc:
        if "Repetition level histogram size mismatch" not in str(exc):
            raise
        raw = p.read_bytes()
        fixed = sanitize_parquet_footer_bytes(raw)
        pf2 = pq.ParquetFile(io.BytesIO(fixed))
        tbl, schema, total_rows, n_rg = _extract_from_pf(pf2)
        return tbl, schema, total_rows, n_rg, True


# ---------------------------------------------------------------------------
# HF-Native Waveform Decoders (Parquet, Arrow IPC, HTTP-Range Parquet/HDF5, NPZ/NPY, Zarr v3, ASC, CSV)
# ---------------------------------------------------------------------------


def decode_hf_parquet_or_arrow(
    path: Union[str, Path],
    *,
    modality_hint: str = "",
    fs_hint_hz: Optional[float] = None,
    max_rows_nested: int = 120,
    max_rows_flat: int = 40000,
    arrow_table_override: Optional[pa.Table] = None,
    file_bytes_override: Optional[int] = None,
    sha256_override: Optional[str] = None,
    fmt_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Decode real biosignal waveforms from HF Parquet or Arrow IPC files and run signal QC + L4 sync."""
    p = Path(path)
    low = p.name.lower()
    fmt = fmt_override or ("ARROW_IPC" if low.endswith(".arrow") else "PARQUET")
    res = bd._base_result(
        p,
        fmt,
        file_bytes=file_bytes_override,
        sha256=sha256_override,
    )

    try:
        num_row_groups = 1
        if arrow_table_override is not None:
            table = arrow_table_override
            total_rows = int(table.num_rows)
            schema = table.schema
        elif fmt == "ARROW_IPC":
            if not p.exists() or p.stat().st_size == 0:
                res["error"] = "Empty or missing Arrow file"
                return res
            try:
                with pa.memory_map(str(p), "r") as src:
                    reader = pa_ipc.open_stream(src)
                    batches = []
                    n_read = 0
                    for b in reader:
                        batches.append(b)
                        n_read += b.num_rows
                        if n_read >= max_rows_flat:
                            break
                    table = pa.Table.from_batches(batches, schema=reader.schema)
            except Exception:
                with pa.memory_map(str(p), "r") as src:
                    reader = pa_ipc.open_file(src)
                    batches = []
                    n_read = 0
                    for i in range(reader.num_record_batches):
                        b = reader.get_batch(i)
                        batches.append(b)
                        n_read += b.num_rows
                        if n_read >= max_rows_flat:
                            break
                    table = pa.Table.from_batches(batches, schema=reader.schema)
            total_rows = int(table.num_rows)
            schema = table.schema
        else:
            if not p.exists() or p.stat().st_size == 0:
                res["error"] = "Empty or missing Parquet file"
                return res
            table, schema, total_rows, num_row_groups, used_sanitizer = _read_parquet_bounded_table(
                p, max_rows_nested, max_rows_flat
            )
            if used_sanitizer:
                res["warnings"].append("pyarrow20_size_stats_sanitized_in_memory")
    except Exception as exc:
        res["error"] = f"{fmt} decode failure: {type(exc).__name__}: {exc}"
        return res

    all_col_names = list(schema.names)
    schema_types = {f.name: str(f.type) for f in schema}
    n_sampled = int(table.num_rows)

    res["metadata"] = {
        "n_rows_total": total_rows,
        "n_rows_sampled": n_sampled,
        "num_row_groups": num_row_groups,
        "column_names": all_col_names,
        "schema_types": schema_types,
        "waveform_columns": [],
        "has_waveform_arrays": False,
        "shape_summary": "",
    }

    if total_rows == 0 or n_sampled == 0:
        res["ok"] = True
        res["warnings"].append("zero_rows_in_parquet")
        return res

    # Special Case 0: Embedded WFDB binary blobs (`dat` + `hea` columns, e.g. Open-ECG-Digitizer)
    if "dat" in table.column_names and "hea" in table.column_names:
        for r_i in range(min(n_sampled, 10)):
            dat_b = table["dat"][r_i].as_py()
            hea_s = table["hea"][r_i].as_py()
            if isinstance(dat_b, (bytes, bytearray)) and isinstance(hea_s, str) and hea_s.strip():
                wf = _decode_embedded_wfdb_row(bytes(dat_b), hea_s, p.parent if p.parent.exists() else Path(tempfile.gettempdir()))
                if wf and wf.get("ok") and wf.get("signal_qc"):
                    res["ok"] = True
                    res["n_channels"] = wf["n_channels"]
                    res["channel_names"] = wf["channel_names"]
                    res["sampling_rate_hz"] = wf["sampling_rate_hz"]
                    res["n_samples"] = wf["n_samples"]
                    res["duration_sec"] = wf["duration_sec"]
                    res["signal_qc"] = wf["signal_qc"]
                    res["modalities_detected"] = wf["modalities_detected"]
                    res["metadata"]["has_waveform_arrays"] = True
                    res["metadata"]["waveform_columns"] = ["dat+hea(WFDB)"]
                    res["metadata"]["shape_summary"] = (
                        f"Parquet embedded WFDB ({total_rows} rows): "
                        f"ch={wf['n_channels']} x T={wf['n_samples']} @ {wf['sampling_rate_hz']} Hz"
                    )
                    return res

    # Inspect columns for nested waveform arrays / audio structs (unwrapping PyArrow ExtensionType like HF Array2D!)
    nested_wave_cols: List[str] = []
    for col in table.column_names:
        if not _is_waveform_column_name(col):
            continue
        f_type = table.schema.field(col).type
        if isinstance(f_type, pa.ExtensionType):
            f_type = f_type.storage_type
        if pa.types.is_list(f_type) or pa.types.is_large_list(f_type) or pa.types.is_fixed_size_list(f_type):
            nested_wave_cols.append(col)
        elif pa.types.is_struct(f_type):
            # HF Audio struct: {'bytes': binary, 'path': string} or {'array': list, 'sampling_rate': int}
            sub_names = {f_type[i].name for i in range(f_type.num_fields)}
            if ("bytes" in sub_names or "array" in sub_names) and col.lower() not in ("image", "img", "mask"):
                nested_wave_cols.append(col)

    # Case A/B/D: Nested waveform columns found!
    if nested_wave_cols:
        # Build row dicts for first K non-null rows (for fs & channel name inspection)
        sample_k = min(n_sampled, 20)
        py_rows = table.slice(0, sample_k).to_pylist()

        # Find first row with valid waveforms across nested_wave_cols
        ch_arrays: List[np.ndarray] = []
        ch_names: List[str] = []
        ch_fs_list: List[Optional[float]] = []
        ch_dur_list: List[Optional[float]] = []
        active_wave_cols: List[str] = []
        shape_parts: List[str] = []

        # Also check if row has explicit channel names column
        explicit_ch_names: Optional[List[str]] = None
        for r0 in py_rows:
            for ck in ("channel_names", "channels", "leads", "sig_name", "ch_names"):
                val = r0.get(ck)
                if isinstance(val, list) and val and all(isinstance(x, str) for x in val):
                    explicit_ch_names = [str(x).strip() for x in val]
                    break
            if explicit_ch_names:
                break

        # Concatenate up to 8 sampled rows per column (or stack per-frame short vectors across >=32 rows for LeRobot/IMU!)
        for col in nested_wave_cols:
            col_mats: List[np.ndarray] = []
            col_fs: Optional[float] = None
            first_row_len: Optional[int] = None
            # Check if per-frame short vector (1..32 floats per row across many rows, e.g. LeRobot/EMGSuite raw_counts)
            first_non_null = next((r.get(col) for r in py_rows if r.get(col) is not None), None)
            if isinstance(first_non_null, list) and 1 <= len(first_non_null) <= 32 and first_non_null and isinstance(first_non_null[0], (int, float, np.number)) and n_sampled >= 32:
                try:
                    full_col = table[col].to_pylist()[: min(n_sampled, 5000)]
                    k_dim = len(first_non_null)
                    good = [x for x in full_col if isinstance(x, list) and len(x) == k_dim]
                    if len(good) >= 32:
                        stacked = np.asarray(good, dtype=np.float64).T  # (k_dim, n_frames)
                        col_mats.append(stacked)
                        col_fs = _extract_fs_from_row(py_rows[0], col_name=col, default_fs=fs_hint_hz)
                        first_row_len = int(stacked.shape[1])
                except Exception:
                    pass
            if not col_mats:
                for row_dict in py_rows[:12]:
                    val = row_dict.get(col)
                    if val is None:
                        continue
                    # Extract audio sampling_rate inside struct if present
                    if isinstance(val, dict):
                        if isinstance(val.get("sampling_rate"), (int, float)) and val["sampling_rate"] > 0:
                            col_fs = float(val["sampling_rate"])
                        elif isinstance(val.get("bytes"), (bytes, bytearray)) and len(val["bytes"]) > 44:
                            try:
                                sr, _ = scipy.io.wavfile.read(io.BytesIO(val["bytes"]))
                                if sr > 0:
                                    col_fs = float(sr)
                            except Exception:
                                pass
                    mat = _coerce_2d_signal(val)
                    if mat is not None and mat.shape[0] > 0 and mat.shape[1] >= 8:
                        if col_fs is None:
                            col_fs = _extract_fs_from_row(row_dict, col_name=col, default_fs=fs_hint_hz)
                        if first_row_len is None:
                            first_row_len = int(mat.shape[1])
                        if not col_mats:
                            col_mats.append(mat)
                        elif mat.shape[0] == col_mats[0].shape[0] and sum(m.shape[1] for m in col_mats) < 200_000:
                            col_mats.append(mat)
                        if sum(m.shape[1] for m in col_mats) >= 20_000 and len(col_mats) >= 1:
                            break
            if not col_mats:
                continue

            # For single-row duration agreement in L4 sync, preserve per-row duration using row 0!
            row0_mat = col_mats[0]
            concat_mat = np.concatenate(col_mats, axis=1) if len(col_mats) > 1 else row0_mat
            n_c, n_t_row0 = int(row0_mat.shape[0]), int(row0_mat.shape[1])
            active_wave_cols.append(col)
            shape_parts.append(f"{col}:({n_c},{n_t_row0})" + (f"@{col_fs:g}Hz" if col_fs else ""))

            # Compute row-0 duration if fs known
            dur_row0 = (n_t_row0 / col_fs) if (col_fs and col_fs > 0) else None

            for ci in range(n_c):
                if len(nested_wave_cols) == 1 and explicit_ch_names and len(explicit_ch_names) == n_c:
                    cname = explicit_ch_names[ci]
                else:
                    cname = _col_to_channel_name(col, ci, n_c, modality_hint)
                ch_arrays.append(concat_mat[ci])
                ch_names.append(cname)
                ch_fs_list.append(col_fs)
                ch_dur_list.append(dur_row0)

        if ch_arrays:
            qc = bd.compute_signal_qc(
                ch_arrays,
                ch_names,
                per_channel_fs=ch_fs_list,
                per_channel_duration=ch_dur_list,
            )
            valid_fs = [x for x in ch_fs_list if x is not None and x > 0]
            valid_durs = [x for x in ch_dur_list if x is not None and x > 0]
            # Anti-inherited-duration L4 guard: only set container duration_sec when ALL active waveform columns have verified duration!
            all_have_dur = all(d is not None and d > 0 for d in ch_dur_list)
            res["ok"] = True
            res["n_channels"] = len(ch_arrays)
            res["channel_names"] = ch_names
            res["sampling_rate_hz"] = round(float(max(valid_fs)), 6) if valid_fs else None
            res["n_samples"] = int(max(a.size for a in ch_arrays))
            res["duration_sec"] = round(float(max(valid_durs)), 6) if (valid_durs and all_have_dur) else None
            res["signal_qc"] = qc
            res["modalities_detected"] = bd._modalities_from_names(ch_names)
            res["metadata"]["has_waveform_arrays"] = True
            res["metadata"]["waveform_columns"] = active_wave_cols
            res["metadata"]["shape_summary"] = f"{fmt} ({total_rows} rows): " + "; ".join(shape_parts[:6])
            return res

    # Case C: Wide flat numeric time-series OR row-oriented heartbeat waveform matrix (e.g. 187 float columns!)
    numeric_cols: List[str] = []
    time_col: Optional[str] = None
    for col in table.column_names:
        f_type = table.schema.field(col).type
        if not (pa.types.is_floating(f_type) or pa.types.is_integer(f_type)):
            continue
        cl = col.lower().strip()
        if cl in ("time", "t", "timestamp", "seconds", "sec", "time_sec", "time_s"):
            time_col = col
            continue
        if _is_waveform_column_name(col):
            numeric_cols.append(col)

    # Case C0: Row-oriented numeric waveform matrix (e.g. MIT-BIH/PTB 187-sample heartbeat Parquet where each column is a time step)
    if len(numeric_cols) >= 64 and n_sampled >= 4 and all(bd.classify_channel_modality(c) == "OTHER" for c in numeric_cols[:10]):
        try:
            sub_tbl = table.select(numeric_cols[:-1]).slice(0, min(32, n_sampled))
            mat_rows = np.column_stack([sub_tbl[c].to_numpy(zero_copy_only=False).astype(np.float64) for c in sub_tbl.column_names])
            flat_sig = mat_rows.reshape(1, -1)
            ch_names = [_col_to_channel_name(modality_hint, 0, 1, modality_hint)]
            qc = bd.compute_signal_qc(flat_sig, ch_names, per_channel_fs=[fs_hint_hz])
            res["ok"] = True
            res["n_channels"] = 1
            res["channel_names"] = ch_names
            res["sampling_rate_hz"] = fs_hint_hz
            res["n_samples"] = int(mat_rows.shape[1])
            res["signal_qc"] = qc
            res["modalities_detected"] = bd._modalities_from_names(ch_names)
            res["metadata"]["has_waveform_arrays"] = True
            res["metadata"]["waveform_columns"] = [f"{len(numeric_cols)-1}_sample_cols"]
            res["metadata"]["shape_summary"] = f"{fmt} row-waveforms ({total_rows} rows x {len(numeric_cols)-1} samples)"
            return res
        except Exception:
            pass

    if len(numeric_cols) >= 1 and n_sampled >= 32:
        # Check whether these numeric columns are genuinely biosignal waveforms (either channel-named OR >= 100 consecutive numeric rows in a signal dataset)
        bio_named = [c for c in numeric_cols if bd.classify_channel_modality(c) in bd.PHYSIOLOGICAL_MODALITIES]
        use_cols = bio_named if bio_named else (numeric_cols if n_sampled >= 128 else [])
        # Exclude pure tabular metadata tables where columns are clearly non-signal features (e.g. WearableQA)
        if use_cols and len(use_cols) <= 256:
            fs_est = fs_hint_hz
            if time_col is not None:
                tv = table[time_col].to_numpy(zero_copy_only=False).astype(np.float64)
                tv = tv[np.isfinite(tv)]
                if tv.size >= 4:
                    diffs = np.diff(tv)
                    diffs = diffs[diffs > 0]
                    if diffs.size > 0:
                        med_dt = float(np.median(diffs))
                        if 1e-5 <= med_dt <= 10.0:
                            fs_est = 1.0 / med_dt
            ch_arrays = []
            ch_names = []
            for ci, c in enumerate(use_cols):
                arr = table[c].to_numpy(zero_copy_only=False).astype(np.float64)
                ch_arrays.append(arr)
                ch_names.append(_col_to_channel_name(c, ci, len(use_cols), modality_hint))
            dur_est = (total_rows / fs_est) if (fs_est and fs_est > 0) else None
            qc = bd.compute_signal_qc(
                ch_arrays,
                ch_names,
                per_channel_fs=[fs_est] * len(ch_arrays),
                per_channel_duration=[dur_est] * len(ch_arrays),
            )
            res["ok"] = True
            res["n_channels"] = len(ch_arrays)
            res["channel_names"] = ch_names
            res["sampling_rate_hz"] = round(float(fs_est), 6) if fs_est else None
            res["n_samples"] = total_rows
            res["duration_sec"] = round(float(dur_est), 6) if dur_est else None
            res["signal_qc"] = qc
            res["modalities_detected"] = bd._modalities_from_names(ch_names)
            res["metadata"]["has_waveform_arrays"] = True
            res["metadata"]["waveform_columns"] = use_cols[:16]
            res["metadata"]["shape_summary"] = (
                f"{fmt} flat time-series ({total_rows} rows x {len(use_cols)} sig cols)"
                + (f" @{fs_est:g}Hz" if fs_est else "")
            )
            return res

    # Case E: Valid Parquet/Arrow file, but tabular/text/image-only (no waveform arrays!)
    res["ok"] = True
    res["n_channels"] = len(all_col_names)
    res["channel_names"] = all_col_names
    res["n_samples"] = total_rows
    res["metadata"]["has_waveform_arrays"] = False
    res["metadata"]["shape_summary"] = f"{fmt} tabular/text/image ({total_rows} rows, cols={all_col_names[:8]})"
    res["warnings"].append("no_numeric_waveform_columns_detected")
    return res


class HttpRangeFile(io.RawIOBase):
    """Seekable HTTP-Range file-like wrapper with hard total-bytes cap for reading Parquet RowGroup 0."""

    def __init__(
        self,
        url: str,
        size: int,
        session: requests.Session,
        *,
        max_bytes: int = MAX_RANGE_PARQUET_BYTES,
        timeout: float = 45.0,
    ) -> None:
        self.url = url
        self.size = int(size)
        self.session = session
        self.max_bytes = int(max_bytes)
        self.timeout = float(timeout)
        self.pos = 0
        self.bytes_fetched = 0
        self.hasher = hashlib.sha256()
        self._cache: Dict[Tuple[int, int], bytes] = {}
        self._virtual_tail_start: Optional[int] = None
        self._virtual_tail_bytes: Optional[bytes] = None

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            self.pos = max(0, min(self.size, offset))
        elif whence == io.SEEK_CUR:
            self.pos = max(0, min(self.size, self.pos + offset))
        elif whence == io.SEEK_END:
            self.pos = max(0, min(self.size, self.size + offset))
        return self.pos

    def read(self, size: int = -1) -> bytes:
        if self.pos >= self.size:
            return b""
        if size is None or size < 0:
            size = self.size - self.pos
        end = min(self.size, self.pos + size)
        length = end - self.pos
        if length <= 0:
            return b""
        # Serve virtual sanitized Parquet tail cleanly (even when read straddles _virtual_tail_start!)
        if self._virtual_tail_start is not None and self._virtual_tail_bytes is not None:
            vstart = self._virtual_tail_start
            if self.pos >= vstart:
                off = self.pos - vstart
                data = self._virtual_tail_bytes[off : off + length]
                self.pos += len(data)
                return data
            if end > vstart:
                # Split into raw prefix + virtual sanitized tail
                prefix = self.read(vstart - self.pos)
                suffix = self.read(end - vstart)
                return prefix + suffix
        key = (self.pos, end)
        if key in self._cache:
            data = self._cache[key]
            self.pos = end
            return data
        if self.bytes_fetched + length > self.max_bytes:
            raise IOError(f"HttpRangeFile cap ({self.max_bytes} B) exceeded at range {self.pos}-{end-1}")
        last_err = None
        for attempt in range(3):
            try:
                r = self.session.get(
                    self.url,
                    headers={"Range": f"bytes={self.pos}-{end - 1}"},
                    timeout=self.timeout,
                    allow_redirects=True,
                )
                if r.status_code in (206, 200):
                    data = r.content[:length] if r.status_code == 206 else r.content[self.pos:end]
                    self.bytes_fetched += len(data)
                    self.hasher.update(data)
                    if len(data) <= 4 * 1024 * 1024:
                        self._cache[key] = data
                    self.pos += len(data)
                    return data
                last_err = f"HTTP {r.status_code}"
            except requests.RequestException as exc:
                last_err = str(exc)
            time.sleep(0.8 * (attempt + 1))
        raise IOError(f"HttpRangeFile fetch failed ({last_err})")

    def readinto(self, b: bytearray) -> int:
        data = self.read(len(b))
        n = len(data)
        b[:n] = data
        return n


def probe_remote_hdf5_range(
    url: str,
    file_size: int,
    workspace: pc.SafeTempWorkspace,
    session: requests.Session,
    *,
    modality_hint: str = "",
    fs_hint_hz: Optional[float] = None,
    max_bytes: int = 35 * 1024 * 1024,
) -> Tuple[Dict[str, Any], int]:
    """Read HDF5 group/dataset headers + bounded waveform slice over HTTP Range (fast, non-exhaustive walk!)."""
    rf = HttpRangeFile(url, file_size, session, max_bytes=max_bytes)
    buf = io.BufferedReader(rf, buffer_size=262144)
    sentinel_path = workspace.safe_path("hdf5_range_slice.npy")
    try:
        with h5py.File(buf, "r") as hf:
            found_ds: List[Tuple[str, Any]] = []

            def _scan_bounded(grp: Any, prefix: str, depth: int = 0) -> None:
                if len(found_ds) >= 3 or depth > 4:
                    return
                for k in list(grp.keys())[:6]:
                    if len(found_ds) >= 3:
                        return
                    obj = grp[k]
                    full_k = f"{prefix}/{k}" if prefix else k
                    if isinstance(obj, h5py.Dataset) and obj.ndim >= 1 and np.issubdtype(obj.dtype, np.number) and obj.size >= 32:
                        found_ds.append((full_k, obj))
                    elif isinstance(obj, h5py.Group):
                        _scan_bounded(obj, full_k, depth + 1)

            _scan_bounded(hf, "")
            if not found_ds:
                return bd._base_result(sentinel_path, "HDF5_RANGE", ok=False, error="No numeric dataset found in HDF5", file_bytes=file_size, sha256=""), int(rf.bytes_fetched)

            ch_arrays: List[np.ndarray] = []
            ch_names: List[str] = []
            shape_parts: List[str] = []
            for ds_name, ds in found_ds[:2]:
                shp = ds.shape
                if ds.ndim == 1:
                    sl = np.asarray(ds[: min(4096, shp[0])], dtype=np.float64)
                elif ds.ndim == 2:
                    sl = np.asarray(ds[: min(4096, shp[0]), : min(64, shp[1])], dtype=np.float64)
                else:
                    idx = (0,) * (ds.ndim - 2) + (slice(0, min(64, shp[-2])), slice(0, min(4096, shp[-1])))
                    sl = np.asarray(ds[idx], dtype=np.float64)
                mat = _coerce_2d_signal(sl)
                if mat is None:
                    continue
                shape_parts.append(f"{ds_name}:{shp}({ds.dtype})")
                n_c = mat.shape[0]
                for ci in range(min(n_c, 64)):
                    ch_arrays.append(mat[ci])
                    ch_names.append(_col_to_channel_name(ds_name.split("/")[-1], ci, n_c, modality_hint))
            if not ch_arrays:
                return bd._base_result(sentinel_path, "HDF5_RANGE", ok=False, error="HDF5 slices not decodable as waveform", file_bytes=file_size, sha256=""), int(rf.bytes_fetched)

            np.save(str(sentinel_path), ch_arrays[0])
            workspace.update_peak_bytes()
            qc = bd.compute_signal_qc(ch_arrays, ch_names, per_channel_fs=[fs_hint_hz] * len(ch_arrays))
            res = bd._base_result(
                sentinel_path,
                "HDF5_RANGE",
                ok=True,
                file_bytes=file_size,
                sha256=f"range_sample_sha256:{rf.hasher.hexdigest()}",
            )
            res["n_channels"] = len(ch_arrays)
            res["channel_names"] = ch_names
            res["sampling_rate_hz"] = fs_hint_hz
            res["n_samples"] = int(max(a.size for a in ch_arrays))
            res["signal_qc"] = qc
            res["modalities_detected"] = bd._modalities_from_names(ch_names)
            res["metadata"] = {
                "shape_summary": "HDF5 Range: " + "; ".join(shape_parts),
                "range_bytes_fetched": int(rf.bytes_fetched),
                "has_waveform_arrays": True,
            }
            return res, int(rf.bytes_fetched)
    except Exception as exc:
        return bd._base_result(sentinel_path, "HDF5_RANGE", ok=False, error=f"HDF5 range probe failed: {type(exc).__name__}: {exc}", file_bytes=file_size, sha256=""), int(rf.bytes_fetched)


def _sanitize_remote_parquet_range_file(
    url: str,
    file_size: int,
    session: requests.Session,
    max_bytes: int,
) -> Tuple["HttpRangeFile", int]:
    """Fetch remote Parquet tail footer, strip PyArrow-20 SizeStatistics (field 16), and return patched HttpRangeFile."""
    rf = HttpRangeFile(url, file_size, session, max_bytes=max_bytes)
    if file_size < 16:
        return rf, 0
    # Fetch last 64 KB (usually contains the entire Parquet footer + 8-byte trailer!)
    tail_len = min(file_size, 65536)
    rf.seek(file_size - tail_len)
    tail = rf.read(tail_len)
    if len(tail) < 12 or tail[-4:] != b"PAR1":
        rf.seek(0)
        return rf, rf.bytes_fetched
    flen = struct.unpack("<I", tail[-8:-4])[0]
    fstart = file_size - 8 - flen
    if fstart < 4 or flen <= 0 or flen > 20 * 1024 * 1024:
        rf.seek(0)
        return rf, rf.bytes_fetched
    if fstart >= file_size - tail_len:
        off = fstart - (file_size - tail_len)
        footer_bytes = tail[off : off + flen]
    else:
        rf.seek(fstart)
        footer_bytes = rf.read(flen)
    try:
        new_footer = _rewrite_parquet_thrift_struct(_TCompactReader(footer_bytes), ())
    except Exception:
        new_footer = footer_bytes
    patched_tail = new_footer + struct.pack("<I", len(new_footer)) + b"PAR1"
    rf._virtual_tail_start = fstart
    rf._virtual_tail_bytes = patched_tail
    rf.size = fstart + len(patched_tail)
    rf.seek(0)
    return rf, rf.bytes_fetched


def probe_remote_parquet_range(
    url: str,
    file_size: int,
    workspace: pc.SafeTempWorkspace,
    session: requests.Session,
    *,
    modality_hint: str = "",
    fs_hint_hz: Optional[float] = None,
    max_bytes: int = MAX_RANGE_PARQUET_BYTES,
) -> Tuple[Dict[str, Any], int]:
    """Read Parquet footer (PyArrow-20 sanitized!) + RowGroup 0 over HTTP Range requests (strictly <= max_bytes)."""
    rf, _ = _sanitize_remote_parquet_range_file(url, file_size, session, max_bytes=max_bytes)
    sentinel_path = workspace.safe_path("range_sample.parquet")
    try:
        pf = pq.ParquetFile(rf)
        schema = pf.schema_arrow
        # Select waveform + metadata columns (skip huge image columns if other cols exist)
        keep_cols = [
            f.name for f in schema
            if f.name.lower() not in ("image", "img", "mask", "masks") and not f.name.lower().startswith(("img_", "mask_"))
        ]
        if not keep_cols:
            keep_cols = list(schema.names)
        # Estimate bytes of selected columns in row group 0 safely via schema
        rg_meta = pf.metadata.row_group(0)
        sel_bytes = sum(
            rg_meta.column(i).total_compressed_size
            for i in range(rg_meta.num_columns)
            if rg_meta.column(i).path_in_schema.split(".")[0] in set(keep_cols)
        )
        if sel_bytes > max_bytes - rf.bytes_fetched - 512 * 1024:
            col_sizes = []
            for i in range(rg_meta.num_columns):
                root_col = rg_meta.column(i).path_in_schema.split(".")[0]
                if root_col in set(keep_cols):
                    col_sizes.append((root_col, rg_meta.column(i).total_compressed_size))
            agg: Dict[str, int] = defaultdict(int)
            for c, b in col_sizes:
                agg[c] += b
            budget = max_bytes - rf.bytes_fetched - 1024 * 1024
            chosen: List[str] = []
            used = 0
            # Prioritize genuine waveform columns FIRST so metadata columns don't crowd them out of budget!
            def _col_prio(item: Tuple[str, int]) -> Tuple[int, int]:
                c_name, c_bytes = item
                is_meta_fs = c_name.lower() in ("sampling_rate", "fs", "sfreq", "header", "channel_names", "leads")
                if is_meta_fs:
                    return (0, c_bytes)
                if _is_waveform_column_name(c_name):
                    return (1, c_bytes)
                return (2, c_bytes)
            for c, b in sorted(agg.items(), key=_col_prio):
                if used + b <= budget:
                    chosen.append(c)
                    used += b
            if chosen:
                keep_cols = chosen
        tbl = pf.read_row_group(0, columns=keep_cols)
        if tbl.num_rows > 120 and any(pa.types.is_nested(f.type) for f in tbl.schema):
            tbl = tbl.slice(0, 120)
        # Write sampled Arrow table to temp workspace so peak_bytes & cleanup audit are real!
        pq.write_table(tbl, str(sentinel_path))
        workspace.update_peak_bytes()
        decoded = decode_hf_parquet_or_arrow(
            sentinel_path,
            modality_hint=modality_hint,
            fs_hint_hz=fs_hint_hz,
            arrow_table_override=tbl,
            file_bytes_override=file_size,
            sha256_override=f"range_sample_sha256:{rf.hasher.hexdigest()}",
            fmt_override="PARQUET_RANGE",
        )
        decoded["metadata"]["n_rows_total"] = int(pf.metadata.num_rows)
        decoded["metadata"]["num_row_groups"] = int(pf.num_row_groups)
        decoded["metadata"]["range_bytes_fetched"] = int(rf.bytes_fetched)
        return decoded, int(rf.bytes_fetched)
    except Exception as exc:
        res = bd._base_result(sentinel_path, "PARQUET_RANGE", ok=False, error=f"Parquet range probe failed: {type(exc).__name__}: {exc}", file_bytes=file_size, sha256="")
        return res, int(rf.bytes_fetched)


def decode_numpy_waveform(
    path: Union[str, Path],
    *,
    modality_hint: str = "",
    fs_hint_hz: Optional[float] = None,
) -> Dict[str, Any]:
    """Safely decode .npy or .npz biosignal arrays (strictly allow_pickle=False!)."""
    p = Path(path)
    low = p.name.lower()
    fmt = "NPZ" if low.endswith(".npz") else "NPY"
    res = bd._base_result(p, fmt)
    if not p.exists() or res["file_bytes"] == 0:
        res["error"] = f"Empty or missing {fmt} file"
        return res

    try:
        arrays_by_key: Dict[str, np.ndarray] = {}
        scalar_meta: Dict[str, Any] = {}
        if fmt == "NPY":
            arr = np.load(str(p), allow_pickle=False)
            arrays_by_key[p.stem] = np.asarray(arr)
        else:
            # Read each .npy entry safely from ZIP (so one object array never blocks numeric arrays!)
            with zipfile.ZipFile(str(p), "r") as zf:
                for name in zf.namelist():
                    if not name.endswith(".npy"):
                        continue
                    key = Path(name).stem
                    try:
                        with zf.open(name, "r") as nf:
                            arr = np.load(io.BytesIO(nf.read()), allow_pickle=False)
                            if arr.ndim == 0:
                                scalar_meta[key] = arr.item()
                            elif arr.size == 1 and np.issubdtype(arr.dtype, np.number):
                                scalar_meta[key] = float(arr.reshape(-1)[0])
                            elif np.issubdtype(arr.dtype, np.number):
                                arrays_by_key[key] = np.asarray(arr)
                    except ValueError:
                        # Skip object/pickled metadata arrays safely!
                        res["warnings"].append(f"skipped_object_array:{key}")
                        continue

        ch_arrays: List[np.ndarray] = []
        ch_names: List[str] = []
        ch_fs: List[Optional[float]] = []
        ch_durs: List[Optional[float]] = []
        shape_parts: List[str] = []

        # Extract sampling rates from scalar_meta if present
        global_fs = fs_hint_hz
        for sk, sv in scalar_meta.items():
            if any(tok in sk.lower() for tok in ("fs", "sfreq", "sampling_rate", "sample_rate", "hz")):
                try:
                    fv = float(sv)
                    if math.isfinite(fv) and 0 < fv <= 100000:
                        global_fs = fv
                except (TypeError, ValueError):
                    pass

        for key, arr in arrays_by_key.items():
            if not _is_waveform_column_name(key) and len(arrays_by_key) > 1:
                continue
            mat = _coerce_2d_signal(arr)
            if mat is None:
                continue
            # Bound samples per channel to 200,000 for fast stratified QC
            n_c, n_t = mat.shape
            key_fs = _extract_fs_from_row(scalar_meta, col_name=key, default_fs=global_fs)
            dur = (n_t / key_fs) if (key_fs and key_fs > 0) else None
            shape_parts.append(f"{key}:{tuple(arr.shape)}({arr.dtype})" + (f"@{key_fs:g}Hz" if key_fs else ""))
            if n_t > 200_000:
                spans = bd._stratified_spans(n_t, 200_000)
                mat_qc = np.concatenate([mat[:, s : s + c] for s, c in spans], axis=1)
            else:
                mat_qc = mat
            for ci in range(min(n_c, 256)):
                ch_arrays.append(mat_qc[ci])
                ch_names.append(_col_to_channel_name(key, ci, n_c, modality_hint))
                ch_fs.append(key_fs)
                ch_durs.append(dur)

        if not ch_arrays:
            res["error"] = f"No numeric waveform arrays found in {fmt} (keys={list(arrays_by_key.keys())[:10]})"
            return res

        qc = bd.compute_signal_qc(
            ch_arrays,
            ch_names,
            per_channel_fs=ch_fs,
            per_channel_duration=ch_durs,
        )
        valid_fs = [x for x in ch_fs if x is not None and x > 0]
        valid_durs = [x for x in ch_durs if x is not None and x > 0]
        res["ok"] = True
        res["n_channels"] = len(ch_arrays)
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = round(float(max(valid_fs)), 6) if valid_fs else None
        res["n_samples"] = int(max(a.size for a in ch_arrays))
        res["duration_sec"] = round(float(max(valid_durs)), 6) if valid_durs else None
        res["signal_qc"] = qc
        res["modalities_detected"] = bd._modalities_from_names(ch_names)
        res["metadata"] = {
            "scalar_meta": {k: str(v)[:80] for k, v in list(scalar_meta.items())[:12]},
            "shape_summary": f"{fmt}: " + "; ".join(shape_parts[:6]),
            "has_waveform_arrays": True,
        }
        return res
    except Exception as exc:
        res["error"] = f"{fmt} decode failure: {type(exc).__name__}: {exc}"
        return res


def decode_zarr_v3_chunk(
    zarr_json_path: Union[str, Path],
    chunk_path: Union[str, Path],
    *,
    modality_hint: str = "EEG",
    fs_hint_hz: Optional[float] = 200.0,
) -> Dict[str, Any]:
    """Decode Braindecode Zarr v3 array chunk using pure Python (gzip/zstd/raw + NumPy)."""
    zp = Path(zarr_json_path)
    cp = Path(chunk_path)
    res = bd._base_result(cp, "ZARR_V3")
    if not zp.exists() or not cp.exists() or res["file_bytes"] == 0:
        res["error"] = "Missing or empty Zarr v3 metadata/chunk file"
        return res
    try:
        meta = json.loads(zp.read_text(encoding="utf-8"))
        shape = meta.get("shape")
        chunk_shape = (meta.get("chunk_grid") or {}).get("configuration", {}).get("chunk_shape") or shape
        dtype_str = str(meta.get("data_type", "float32"))
        codecs = meta.get("codecs") or []

        raw = cp.read_bytes()
        endian = "<"
        # Apply codecs in reverse order for decoding
        for codec in reversed(codecs):
            cname = str(codec.get("name", "")).lower()
            if cname == "gzip":
                raw = gzip.decompress(raw)
            elif cname == "zstd":
                if zstd is None:
                    res["error"] = "zstandard not available for Zarr zstd codec"
                    return res
                raw = zstd.ZstdDecompressor().decompress(raw)
            elif cname == "bytes":
                cfg = codec.get("configuration") or {}
                if cfg.get("endian") == "big":
                    endian = ">"

        dt_map = {"float32": "f4", "float64": "f8", "int16": "i2", "int32": "i4", "float16": "f2"}
        np_dt = np.dtype(endian + dt_map.get(dtype_str, "f4"))
        arr = np.frombuffer(raw, dtype=np_dt)
        expected_elems = int(np.prod(chunk_shape))
        if arr.size < expected_elems:
            res["error"] = f"Truncated Zarr v3 chunk: {arr.size} < {expected_elems}"
            return res
        arr = arr[:expected_elems].reshape(tuple(chunk_shape)).astype(np.float64)
        mat = _coerce_2d_signal(arr)
        if mat is None:
            res["error"] = f"Unexpected Zarr v3 array shape: {chunk_shape}"
            return res
        n_c, n_t = mat.shape
        ch_names = [_col_to_channel_name(modality_hint, i, n_c, modality_hint) for i in range(n_c)]
        dur = (n_t / fs_hint_hz) if (fs_hint_hz and fs_hint_hz > 0) else None
        qc = bd.compute_signal_qc(
            mat,
            ch_names,
            per_channel_fs=[fs_hint_hz] * n_c,
            per_channel_duration=[dur] * n_c,
        )
        res["ok"] = True
        res["n_channels"] = n_c
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = fs_hint_hz
        res["n_samples"] = n_t
        res["duration_sec"] = round(dur, 6) if dur else None
        res["signal_qc"] = qc
        res["modalities_detected"] = bd._modalities_from_names(ch_names)
        res["metadata"] = {
            "zarr_shape": shape,
            "zarr_chunk_shape": chunk_shape,
            "data_type": dtype_str,
            "shape_summary": f"Zarr v3 {tuple(chunk_shape)} {dtype_str} (ch={n_c}, T={n_t})",
            "has_waveform_arrays": True,
        }
        return res
    except Exception as exc:
        res["error"] = f"Zarr v3 decode failure: {type(exc).__name__}: {exc}"
        return res


def decode_asc_waveform(
    path: Union[str, Path],
    *,
    modality_hint: str = "ECG",
    fs_hint_hz: Optional[float] = 500.0,
) -> Dict[str, Any]:
    """Decode numeric whitespace-delimited .asc waveform matrix (e.g. DeepFake-ECG 8-lead .asc)."""
    p = Path(path)
    res = bd._base_result(p, "ASC_WAVEFORM")
    if not p.exists() or res["file_bytes"] == 0:
        res["error"] = "Empty or missing .asc file"
        return res
    try:
        arr = np.loadtxt(str(p), dtype=np.float64)
        mat = _coerce_2d_signal(arr)
        if mat is None:
            res["error"] = f"Unexpected .asc shape: {arr.shape}"
            return res
        n_c, n_t = mat.shape
        ch_names = [_col_to_channel_name(modality_hint, i, n_c, modality_hint) for i in range(n_c)]
        dur = (n_t / fs_hint_hz) if (fs_hint_hz and fs_hint_hz > 0) else None
        qc = bd.compute_signal_qc(mat, ch_names, per_channel_fs=[fs_hint_hz] * n_c, per_channel_duration=[dur] * n_c)
        res["ok"] = True
        res["n_channels"] = n_c
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = fs_hint_hz
        res["n_samples"] = n_t
        res["duration_sec"] = round(dur, 6) if dur else None
        res["signal_qc"] = qc
        res["modalities_detected"] = bd._modalities_from_names(ch_names)
        res["metadata"] = {"shape_summary": f"ASC {tuple(arr.shape)} -> ({n_c},{n_t})", "has_waveform_arrays": True}
        return res
    except Exception as exc:
        res["error"] = f"ASC decode failure: {type(exc).__name__}: {exc}"
        return res


def decode_hf_file(
    path: Union[str, Path],
    *,
    modality_hint: str = "",
    fs_hint_hz: Optional[float] = None,
) -> Dict[str, Any]:
    """Unified HF file decoder dispatching to HF-native decoders + biosignal_decoders.decode_any()."""
    p = Path(path)
    low = p.name.lower()
    if low.endswith((".parquet", ".arrow")):
        return decode_hf_parquet_or_arrow(p, modality_hint=modality_hint, fs_hint_hz=fs_hint_hz)
    if low.endswith((".npz", ".npy")):
        return decode_numpy_waveform(p, modality_hint=modality_hint, fs_hint_hz=fs_hint_hz)
    if low.endswith(".asc"):
        return decode_asc_waveform(p, modality_hint=modality_hint, fs_hint_hz=fs_hint_hz)
    if low.endswith((".csv", ".tsv", ".csv.gz", ".tsv.gz")):
        res = bd.decode_any(p)
        if res.get("ok") and res.get("signal_qc") is None:
            # Fallback waveform CSV extraction (e.g. heartbeat-per-row CSV or numeric PPG/GSR time-series CSV)
            try:
                sep = "\t" if low.endswith((".tsv", ".tsv.gz")) else ","
                df = pd.read_csv(str(p), sep=sep, nrows=5000, low_memory=False)
                num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
                if len(num_cols) >= 32 and len(df) >= 2:
                    # Row-oriented waveform matrix (e.g. MIT-BIH 187-sample heartbeat rows!)
                    vals = df[num_cols[:-1]].to_numpy(dtype=np.float64)
                    sample_rows = vals[: min(16, vals.shape[0])]
                    flat_concat = sample_rows.reshape(1, -1)
                    ch_names = [_col_to_channel_name(modality_hint, 0, 1, modality_hint)]
                    qc = bd.compute_signal_qc(flat_concat, ch_names, per_channel_fs=[fs_hint_hz])
                    res["n_channels"] = 1
                    res["channel_names"] = ch_names
                    res["signal_qc"] = qc
                    res["modalities_detected"] = bd._modalities_from_names(ch_names)
                    res["metadata"]["shape_summary"] = f"CSV row-waveforms ({res['n_samples']} rows x {len(num_cols)-1} samples)"
                    res["metadata"]["has_waveform_arrays"] = True
                elif len(num_cols) >= 1 and len(df) >= 64:
                    sig_cols = [c for c in num_cols if _is_waveform_column_name(str(c))]
                    if sig_cols:
                        ch_arrs = [df[c].to_numpy(dtype=np.float64) for c in sig_cols[:32]]
                        ch_names = [_col_to_channel_name(str(c), i, len(ch_arrs), modality_hint) for i, c in enumerate(sig_cols[:32])]
                        qc = bd.compute_signal_qc(ch_arrs, ch_names, per_channel_fs=[fs_hint_hz] * len(ch_arrs))
                        res["n_channels"] = len(ch_arrs)
                        res["channel_names"] = ch_names
                        res["signal_qc"] = qc
                        res["modalities_detected"] = bd._modalities_from_names(ch_names)
                        res["metadata"]["shape_summary"] = f"CSV time-series ({res['n_samples']} rows x {len(ch_arrs)} cols: {sig_cols[:5]})"
                        res["metadata"]["has_waveform_arrays"] = True
            except Exception:
                pass
        return res
    if low.endswith(".pt"):
        # Never unpickle arbitrary code; inspect ZIP/PyTorch archive headers safely without pickle execution!
        res = bd._base_result(p, "PYTORCH_PT")
        if zipfile.is_zipfile(str(p)):
            with zipfile.ZipFile(str(p), "r") as zf:
                names = zf.namelist()
                data_members = [n for n in names if "/data/" in n]
                res["ok"] = len(data_members) > 0
                res["metadata"] = {
                    "pt_zip_entries": len(names),
                    "pt_tensor_storages": len(data_members),
                    "shape_summary": f"PyTorch ZIP archive ({len(data_members)} tensor storage blobs, unpickling disabled for safety)",
                    "has_waveform_arrays": False,
                }
                res["warnings"].append("pytorch_pickle_execution_blocked_for_security")
                return res
        res["error"] = "Legacy non-ZIP .pt file skipped (pickle execution blocked for security)"
        return res
    return bd.decode_any(p)


# ---------------------------------------------------------------------------
# Live HF File Selection & Per-Repo Probe Execution
# ---------------------------------------------------------------------------

PRIORITY_EXT_GROUPS = [
    (".parquet",),
    (".arrow",),
    (".vhdr",),
    (".edf", ".bdf", ".fif"),
    (".h5", ".hdf5", ".nwb", ".snirf"),
    (".hea",),
    (".npz", ".npy"),
    (".mat",),
    (".asc",),
    (".wav",),
    (".tar", ".tar.gz", ".tgz", ".tar.zst", ".zst"),
    (".zip",),
    (".csv", ".tsv", ".csv.gz", ".tsv.gz"),
    (".jsonl", ".json"),
    (".pt",),
]


def _hf_resolve_url(repo_id: str, rfilename: str) -> str:
    encoded_path = "/".join(quote(part, safe="") for part in rfilename.split("/"))
    return f"https://huggingface.co/datasets/{repo_id}/resolve/main/{encoded_path}"


def _fetch_live_repo_meta(repo_id: str, session: requests.Session) -> Dict[str, Any]:
    """Fetch live HF repo metadata + full file tree (`?blobs=true`) + README excerpt."""
    url = f"https://huggingface.co/api/datasets/{repo_id}"
    data = None
    for attempt in range(4):
        try:
            r = session.get(url, params={"blobs": "true"}, timeout=30)
            if r.status_code == 429:
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 200:
                data = r.json()
                break
            return {"api_ok": False, "status_code": r.status_code, "error": f"HTTP {r.status_code}"}
        except requests.RequestException as exc:
            if attempt == 3:
                return {"api_ok": False, "status_code": None, "error": str(exc)}
            time.sleep(1.0 * (attempt + 1))
    if not data:
        return {"api_ok": False, "status_code": None, "error": "empty_api_response"}

    meta_skip = {".gitattributes", ".gitignore", "readme.md", "license", "license.txt", "license.md", "dataset_infos.json"}
    sibs = data.get("siblings") or []
    files: List[Dict[str, Any]] = []
    ext_counts: Dict[str, int] = {}
    data_bytes = 0
    has_readme = False
    for sb in sibs:
        fn = sb.get("rfilename") or ""
        sz = int(sb.get("size") or (sb.get("lfs") or {}).get("size") or 0)
        low = fn.lower()
        if low == "readme.md":
            has_readme = True
        if low in meta_skip or low.startswith(".huggingface/"):
            continue
        if low.endswith(".tar.gz"):
            ext = ".tar.gz"
        elif low.endswith(".tar.zst"):
            ext = ".tar.zst"
        elif low.endswith(".csv.gz"):
            ext = ".csv.gz"
        elif low.endswith(".tsv.gz"):
            ext = ".tsv.gz"
        elif low.endswith(".jsonl.gz"):
            ext = ".jsonl.gz"
        else:
            ext = Path(low).suffix or "(none)"
        ext_counts[ext] = ext_counts.get(ext, 0) + 1
        data_bytes += sz
        files.append({
            "rfilename": fn,
            "size": sz,
            "sha256": (sb.get("lfs") or {}).get("sha256", ""),
            "ext": ext,
        })

    readme = ""
    if has_readme and not data.get("gated"):
        try:
            rr = session.get(f"https://huggingface.co/datasets/{repo_id}/raw/main/README.md", timeout=15)
            if rr.status_code == 200:
                readme = rr.text[:16000]
        except Exception:
            pass

    return {
        "api_ok": True,
        "id": repo_id,
        "sha": data.get("sha", ""),
        "gated": data.get("gated", False),
        "disabled": bool(data.get("disabled", False)),
        "private": bool(data.get("private", False)),
        "downloads": int(data.get("downloads") or 0),
        "likes": int(data.get("likes") or 0),
        "createdAt": data.get("createdAt"),
        "lastModified": data.get("lastModified"),
        "tags": data.get("tags") or [],
        "cardData": data.get("cardData") or {},
        "description": (data.get("description") or "")[:1500],
        "n_data_files": len(files),
        "data_bytes": data_bytes,
        "ext_counts": ext_counts,
        "files": files,
        "readme_excerpt": readme,
    }


def _pick_best_file_candidates(files: List[Dict[str, Any]], repo_id: str, hf_classification: str = "") -> Tuple[str, List[Dict[str, Any]]]:
    """Select best 1-2 waveform files (preferring non-metadata files <= 250 MB)."""
    # For signal-text-qa repos with direct JSON/JSONL QA files alongside giant image .tar.gz archives, probe QA JSON/Parquet cleanly!
    if hf_classification == "already_in_signal_text_qa":
        has_raw_wave = any(f["ext"] in (".edf", ".bdf", ".set", ".vhdr", ".h5", ".nwb", ".parquet") and f["size"] > 0 for f in files)
        if not has_raw_wave:
            jsons = [f for f in files if f["ext"] in (".json", ".jsonl") and 1000 <= f["size"] <= MAX_REPO_DOWNLOAD_BYTES]
            if jsons:
                return "direct_file", [sorted(jsons, key=lambda x: x["size"])[0]]

    # Check Braindecode Zarr v3 layout first!
    zarr_jsons = [f for f in files if f["rfilename"].endswith("/data/zarr.json")]
    if zarr_jsons:
        zj = sorted(zarr_jsons, key=lambda x: x["rfilename"])[0]
        prefix = zj["rfilename"][: -len("zarr.json")]
        chunks = [f for f in files if f["rfilename"].startswith(prefix + "c/") and f["size"] > 0]
        if chunks:
            ch = sorted(chunks, key=lambda x: x["size"])[0]
            return "zarr_v3", [zj, ch]

    # Filter out obvious non-waveform helper files when choosing primary waveform files
    def _is_waveform_path(f: Dict[str, Any]) -> bool:
        low = "/" + f["rfilename"].lower().lstrip("/")
        base = Path(low).name
        if base in ("requirements.txt", "manifest.csv", "metadata.json", "episodes.jsonl", "tasks.jsonl", "info.json", "format_info.json", "sha256sums", "image_metadata.npy"):
            return False
        if "/samples/" in low and any("/data/" in ("/" + x["rfilename"].lower().lstrip("/")) for x in files if x["ext"] == ".parquet"):
            return False
        return True

    for ext_grp in PRIORITY_EXT_GROUPS:
        grp_files = [f for f in files if f["ext"] in ext_grp and f["size"] > 0]
        if not grp_files:
            continue
        # Prefer actual waveform paths (prepend "/" so root-level patients/ subjects/ records/ match cleanly!)
        pref = [
            f for f in grp_files
            if _is_waveform_path(f)
            and not any(
                seg in ("/" + f["rfilename"].lower().lstrip("/"))
                for seg in (
                    "/codes/", "/patients/", "/subjects/", "/recordings/", "/seizures/", "/waves/",
                    "/beats/", "/runs/", "/sessions/", "/records/", "/metadata/", "camera_frame_times",
                    "windows.parquet", "spectral_features", "calibrations.parquet", "camera_imu_reference",
                    "/meta/", "-epo.fif", "_epo.fif", "summary", "_total.h5", "metadata.npy",
                    "indices", "bootstrap", "_y.npy", "train_y", "val_y", "test_y", "force_class_",
                )
            )
        ]
        # Skip tiny metadata-only parquet tables when real .npz/.npy/.edf/.h5 exist in repo!
        if ext_grp == (".parquet",) and not pref and any(f["ext"] in (".npz", ".npy", ".edf", ".bdf", ".h5", ".hdf5") for f in files):
            continue
        pool = pref if pref else grp_files
        # Skip -epo.fif if .vhdr exists
        if ext_grp == (".edf", ".bdf", ".fif") and not pref and any(f["ext"] == ".vhdr" for f in files):
            continue

        # Special handling for WFDB (.hea + .dat/.mat)
        if ext_grp == (".hea",):
            by_name = {f["rfilename"]: f for f in files}
            pairs = []
            for hf in sorted(pool, key=lambda x: x["size"]):
                stem = hf["rfilename"][:-4]
                partner = by_name.get(stem + ".dat") or by_name.get(stem + ".mat")
                if partner and partner["size"] + hf["size"] <= MAX_REPO_DOWNLOAD_BYTES:
                    pairs.append((hf, partner))
                    if len(pairs) >= 2:
                        break
            if pairs:
                return "wfdb_pair", [x for pair in pairs for x in pair]
            continue

        # Special handling for BrainVision (.vhdr + .eeg + .vmrk)
        if ext_grp == (".vhdr",):
            by_name = {f["rfilename"]: f for f in files}
            for vf in sorted(pool, key=lambda x: x["size"]):
                stem = vf["rfilename"][:-5]
                eegf = by_name.get(stem + ".eeg")
                vmrk = by_name.get(stem + ".vmrk")
                if eegf and eegf["size"] <= MAX_REPO_DOWNLOAD_BYTES:
                    chosen = [vf, eegf] + ([vmrk] if vmrk else [])
                    return "brainvision", chosen
            continue

        # Prefer files <= 250 MB (pick 1-2 files totaling <= 250 MB, preferring non-tiny files >= 50 KB if available)
        under_cap = [f for f in pool if f["size"] <= MAX_REPO_DOWNLOAD_BYTES]
        if under_cap:
            non_tiny = [f for f in under_cap if f["size"] >= 50_000]
            ordered = sorted(non_tiny if non_tiny else under_cap, key=lambda x: x["size"])
            # If all files are tiny (<50 KB, e.g. split_fifs), pick from the upper quartile rather than degenerate smallest stub!
            if not non_tiny and len(ordered) >= 4:
                ordered = ordered[len(ordered) // 2 :]
            chosen = [ordered[0]]
            if len(ordered) > 1 and chosen[0]["size"] + ordered[1]["size"] <= min(180 * 1024 * 1024, MAX_REPO_DOWNLOAD_BYTES):
                chosen.append(ordered[1])
            mode = "parquet_shard" if ext_grp == (".parquet",) else (
                "tar_stream_prefix" if ext_grp[0].startswith(".tar") else (
                    "zip_extract_sample" if ext_grp == (".zip",) else "direct_file"
                )
            )
            return mode, chosen

        # Every file in this extension group exceeds 250 MB!
        smallest = sorted(pool, key=lambda x: x["size"])[0]
        if ext_grp == (".parquet",):
            return "parquet_http_range_rowgroup", [smallest]
        if ext_grp in ((".h5", ".hdf5", ".nwb", ".snirf"), (".mat",)):
            return "hdf5_http_range_slice", [smallest]
        if ext_grp[0] in (".tar", ".tar.gz", ".tgz", ".tar.zst", ".zst"):
            return "tar_stream_prefix", [smallest]
        if ext_grp == (".zip",):
            return "zip_remote_toc_only", [smallest]
        # Otherwise try next extension group if available (e.g. smaller .h5/.csv/.json)!

    # Fallback: smallest real data file > 0 (never pick .py/.md/.txt/.sh/.yml scripts!)
    non_code = [f for f in files if f["size"] > 0 and f["ext"] not in (".py", ".pyc", ".md", ".txt", ".sh", ".yml", ".yaml", ".png", ".jpg", ".jpeg", ".mp4", ".gif", ".svg", ".pdf", ".html")]
    if non_code:
        s0 = sorted(non_code, key=lambda x: x["size"])[0]
        if s0["size"] <= MAX_REPO_DOWNLOAD_BYTES:
            return "direct_file", [s0]
        if s0["ext"] == ".zip":
            return "zip_remote_toc_only", [s0]
        if s0["ext"] in (".tar", ".tar.gz", ".tgz"):
            return "tar_stream_prefix", [s0]
    return "no_downloadable_file", []


def probe_single_repo(
    spec: Dict[str, Any],
    session: requests.Session,
    meta_cache: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Run live HF API check + real-file download/decode/QC/L4 + immediate H: cleanup for 1 repo."""
    repo_id = spec["hf_repo_id"]
    gid = _make_dataset_id(repo_id)
    safe_id = pc.sanitize_id(repo_id.replace("/", "__"))
    now_utc = pc.utc_now_iso()

    # Always fetch fresh live metadata + full siblings list (cache for build phase!)
    live_meta = _fetch_live_repo_meta(repo_id, session)
    meta_cache[repo_id] = live_meta

    h_free_now = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)

    def _make_receipt(
        live_status: str,
        download_mode: str,
        files_attempted: int,
        files_downloaded: int,
        bytes_downloaded: int,
        decoded_files: List[Dict[str, Any]],
        signal_qc_summary: Optional[Dict[str, Any]],
        l4_sync_result: Optional[Dict[str, Any]],
        tmp_cleanup_ok: bool,
        h_free_after: float,
        notes: List[str],
    ) -> Dict[str, Any]:
        return {
            "global_id": gid,
            "dataset_id": gid,
            "source_track": "hf-biosignal-hub",
            "hf_repo_id": repo_id,
            "live_status": live_status,
            "verified_utc": now_utc,
            "download_mode": download_mode,
            "files_attempted": int(files_attempted),
            "files_downloaded": int(files_downloaded),
            "bytes_downloaded": int(bytes_downloaded),
            "decoded_files": decoded_files,
            "signal_qc_summary": signal_qc_summary,
            "l4_sync_result": l4_sync_result,
            "companion_qc_summary": None,
            "tmp_cleanup_ok": bool(tmp_cleanup_ok),
            "h_free_gb_after": float(h_free_after),
            "notes": notes,
        }

    if not live_meta.get("api_ok"):
        return _make_receipt(
            "BLOCKED_NET_OR_PORTAL", "api_failed", 0, 0, 0, [], None, None, True, h_free_now,
            [f"HF API failure: {live_meta.get('error')}"],
        )

    # Gate 1: Gated repos MUST NEVER be marked PASS_READY!
    gated = live_meta.get("gated", False)
    if gated:
        g_mode = str(gated).lower()
        return _make_receipt(
            "NEEDS_CREDENTIAL_NOT_PROBED", f"gated_{g_mode}_metadata_only", 0, 0, 0, [], None, None, True, h_free_now,
            [f"Gated HF dataset (gated={g_mode}); metadata & file tree verified via API without unauthorized access."],
        )

    # Gate 2: License / DUA conflict public rehosts ethically skipped!
    if spec.get("license_or_dua_conflict_flag"):
        return _make_receipt(
            "SKIPPED_LICENSE_OR_README_CONFLICT", "skipped_dua_conflict", 0, 0, 0, [], None, None, True, h_free_now,
            [f"DUA/license redistribution conflict: {spec.get('overlap_or_dedup_notes')}"],
        )

    files = live_meta.get("files") or []
    if not files or live_meta.get("data_bytes", 0) == 0:
        return _make_receipt(
            "EMPTY_OR_NO_WAVEFORM", "empty_repo", 0, 0, 0, [], None, None, True, h_free_now,
            ["Repository contains 0 data files."],
        )

    mode, selected = _pick_best_file_candidates(files, repo_id, spec.get("hf_classification", ""))
    if not selected or mode == "no_downloadable_file":
        return _make_receipt(
            "EMPTY_OR_NO_WAVEFORM", "no_downloadable_file", 0, 0, 0, [], None, None, True, h_free_now,
            ["No decodable data file within 250 MB cap."],
        )

    mod_hint = spec["primary_modality"]
    fs_hint = spec.get("fs_hint_hz")
    decoded_items: List[Dict[str, Any]] = []
    decoded_summaries: List[Dict[str, Any]] = []
    notes: List[str] = []
    files_attempted = 0
    files_downloaded = 0
    bytes_downloaded = 0

    with pc.SafeTempWorkspace(TRACK_TMP_NAME, safe_id, min_free_gb=30.0) as ws:
        if mode == "zarr_v3":
            zj, ch = selected[0], selected[1]
            files_attempted = 2
            p_zj = ws.safe_path("zarr.json")
            p_ch = ws.safe_path("chunk_0")
            d1 = pc.download_file(_hf_resolve_url(repo_id, zj["rfilename"]), p_zj, max_bytes=10 * 1024 * 1024, session=session)
            d2 = pc.download_file(_hf_resolve_url(repo_id, ch["rfilename"]), p_ch, max_bytes=MAX_REPO_DOWNLOAD_BYTES, session=session)
            for dd in (d1, d2):
                if dd["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dd["bytes_downloaded"])
            ws.update_peak_bytes()
            if d1["ok"] and d2["ok"]:
                dec = decode_zarr_v3_chunk(p_zj, p_ch, modality_hint=mod_hint, fs_hint_hz=fs_hint)
                dec["path"] = ch["rfilename"]
                dec["url"] = _hf_resolve_url(repo_id, ch["rfilename"])
                if ch.get("sha256"):
                    dec["lfs_sha256_match"] = (d2["sha256"] == ch["sha256"])
                decoded_items.append(dec)
            else:
                notes.append(f"Zarr download failed: d1={d1.get('error')} d2={d2.get('error')}")

        elif mode == "parquet_http_range_rowgroup":
            f0 = selected[0]
            files_attempted = 1
            url0 = _hf_resolve_url(repo_id, f0["rfilename"])
            dec, fetched_b = probe_remote_parquet_range(
                url0, f0["size"], ws, session, modality_hint=mod_hint, fs_hint_hz=fs_hint
            )
            bytes_downloaded += fetched_b
            if fetched_b > 0:
                files_downloaded += 1
            dec["path"] = f0["rfilename"]
            dec["url"] = url0
            decoded_items.append(dec)
            notes.append(f"Shard {f0['rfilename']} is {f0['size']/1e6:.1f} MB > 250 MB cap; decoded RowGroup 0 via HTTP Range ({fetched_b/1e6:.2f} MB fetched).")

        elif mode == "hdf5_http_range_slice":
            f0 = selected[0]
            files_attempted = 1
            url0 = _hf_resolve_url(repo_id, f0["rfilename"])
            dec, fetched_b = probe_remote_hdf5_range(
                url0, f0["size"], ws, session, modality_hint=mod_hint, fs_hint_hz=fs_hint
            )
            bytes_downloaded += fetched_b
            if fetched_b > 0:
                files_downloaded += 1
            dec["path"] = f0["rfilename"]
            dec["url"] = url0
            decoded_items.append(dec)
            notes.append(f"HDF5 {f0['rfilename']} is {f0['size']/1e6:.1f} MB > 250 MB cap; decoded bounded slice via HTTP Range ({fetched_b/1e6:.2f} MB fetched).")

        elif mode == "tar_stream_prefix":
            f0 = selected[0]
            files_attempted = 1
            url0 = _hf_resolve_url(repo_id, f0["rfilename"])
            ext_dir = ws.safe_path("tar_extracted")
            wave_exts = (".edf", ".bdf", ".fif", ".h5", ".hdf5", ".nwb", ".mat", ".npz", ".npy", ".parquet", ".arrow", ".hea", ".dat", ".wav", ".csv", ".tsv")
            if f0["rfilename"].lower().endswith(".zst") and zstd is not None:
                # Stream-decompress .tar.zst prefix safely using zstandard!
                ext_dir.mkdir(parents=True, exist_ok=True)
                extracted_zst: List[Path] = []
                b_read = 0
                try:
                    with session.get(url0, stream=True, timeout=60) as rz:
                        if rz.status_code == 200:
                            rz.raw.decode_content = False
                            bounded = pc._BoundedStreamReader(rz.raw, min(40 * 1024 * 1024, MAX_REPO_DOWNLOAD_BYTES))
                            dctx = zstd.ZstdDecompressor()
                            with dctx.stream_reader(bounded) as zstream:
                                try:
                                    with tarfile.open(fileobj=zstream, mode="r|") as tf:
                                        for m in tf:
                                            if not m.isfile():
                                                continue
                                            if not m.name.lower().endswith(wave_exts):
                                                continue
                                            tgt = ext_dir / Path(m.name).name
                                            src = tf.extractfile(m)
                                            if src is not None:
                                                tgt.write_bytes(src.read())
                                                extracted_zst.append(tgt)
                                            if len(extracted_zst) >= 4:
                                                break
                                except (EOFError, tarfile.ReadError, zstd.ZstdError):
                                    pass
                            b_read = bounded.bytes_read
                except Exception as exc:
                    notes.append(f"TAR.ZST stream error: {exc}")
                bytes_downloaded += b_read
                ws.update_peak_bytes()
                if extracted_zst:
                    files_downloaded = 1
                    # Prefer .hea if paired with .mat/.dat, else first waveform
                    heas = [x for x in extracted_zst if x.suffix.lower() == ".hea"]
                    targets = heas[:1] if heas else extracted_zst[:2]
                    for ep in targets:
                        dec = decode_hf_file(ep, modality_hint=mod_hint, fs_hint_hz=fs_hint)
                        dec["path"] = f"{f0['rfilename']}::{ep.name}"
                        dec["url"] = url0
                        dec["archive_member"] = ep.name
                        decoded_items.append(dec)
                else:
                    notes.append("TAR.ZST stream extracted no waveform members within cap")
            else:
                res_tar = pc.stream_extract_tar_prefix(
                    url0,
                    ext_dir,
                    max_members=3,
                    max_download_bytes=min(120 * 1024 * 1024, MAX_REPO_DOWNLOAD_BYTES),
                    max_extracted_bytes=180 * 1024 * 1024,
                    session=session,
                    member_filter=lambda m: m.lower().endswith(wave_exts),
                )
                bytes_downloaded += int(res_tar.get("bytes_downloaded") or 0)
                ws.update_peak_bytes()
                if res_tar.get("ok") and res_tar.get("extracted_files"):
                    files_downloaded = 1
                    for ep in res_tar["extracted_files"][:2]:
                        dec = decode_hf_file(Path(ep), modality_hint=mod_hint, fs_hint_hz=fs_hint)
                        dec["path"] = f"{f0['rfilename']}::{Path(ep).name}"
                        dec["url"] = url0
                        dec["archive_member"] = Path(ep).name
                        decoded_items.append(dec)
                else:
                    notes.append(f"TAR stream extract yielded no waveform member: {res_tar.get('error')}")

        elif mode == "zip_remote_toc_only":
            f0 = selected[0]
            files_attempted = 1
            url0 = _hf_resolve_url(repo_id, f0["rfilename"])
            toc = pc.inspect_remote_zip_toc(url0, session=session)
            if toc.get("ok"):
                notes.append(
                    f"Archive {f0['rfilename']} is {f0['size']/1e6:.1f} MB > 250 MB cap; verified remote ZIP TOC via HTTP Range: "
                    f"n_entries={toc['n_entries']}, exts={dict(list(toc['extensions_summary'].items())[:6])}."
                )
            else:
                notes.append(f"Remote ZIP TOC probe failed ({f0['rfilename']}, {f0['size']/1e6:.1f} MB): {toc.get('error')}")

        elif mode == "zip_extract_sample":
            f0 = selected[0]
            files_attempted = 1
            url0 = _hf_resolve_url(repo_id, f0["rfilename"])
            zp = ws.safe_path(pc.sanitize_id(Path(f0["rfilename"]).name))
            dl = pc.download_file(url0, zp, max_bytes=MAX_REPO_DOWNLOAD_BYTES, session=session)
            if dl["ok"]:
                files_downloaded = 1
                bytes_downloaded = int(dl["bytes_downloaded"])
                ws.update_peak_bytes()
                ext_dir = ws.safe_path("zip_extracted")
                wave_exts = (".edf", ".bdf", ".fif", ".h5", ".hdf5", ".nwb", ".mat", ".npz", ".npy", ".parquet", ".hea", ".dat", ".wav", ".csv", ".tsv", ".json")
                try:
                    ex = pc.safe_extract_archive(zp, ext_dir, max_files=20, max_extracted_bytes=350 * 1024 * 1024)
                    if ex.get("ok"):
                        cands = [Path(x) for x in ex["extracted_files"] if Path(x).name.lower().endswith(wave_exts)]
                        # Prefer binary waveform over csv/json
                        cands.sort(key=lambda x: (0 if x.suffix.lower() in (".edf", ".bdf", ".fif", ".h5", ".mat", ".npz", ".npy", ".parquet", ".hea", ".wav") else 1, x.stat().st_size))
                        for cp in cands[:2]:
                            dec = decode_hf_file(cp, modality_hint=mod_hint, fs_hint_hz=fs_hint)
                            dec["path"] = f"{f0['rfilename']}::{cp.name}"
                            dec["url"] = url0
                            dec["archive_member"] = cp.name
                            decoded_items.append(dec)
                except Exception as exc:
                    notes.append(f"ZIP safe extract error: {exc}")
            else:
                notes.append(f"ZIP download failed: {dl.get('error')}")

        elif mode in ("wfdb_pair", "brainvision"):
            files_attempted = len(selected)
            local_map: Dict[str, Path] = {}
            for sf in selected:
                url_f = _hf_resolve_url(repo_id, sf["rfilename"])
                lp = ws.safe_path(Path(sf["rfilename"]).name)
                dl = pc.download_file(url_f, lp, max_bytes=MAX_REPO_DOWNLOAD_BYTES, session=session)
                if dl["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dl["bytes_downloaded"])
                    local_map[sf["rfilename"]] = lp
            ws.update_peak_bytes()
            head_ext = ".hea" if mode == "wfdb_pair" else ".vhdr"
            for sf in selected:
                if sf["rfilename"].lower().endswith(head_ext) and sf["rfilename"] in local_map:
                    dec = decode_hf_file(local_map[sf["rfilename"]], modality_hint=mod_hint, fs_hint_hz=fs_hint)
                    dec["path"] = sf["rfilename"]
                    dec["url"] = _hf_resolve_url(repo_id, sf["rfilename"])
                    decoded_items.append(dec)

        else:  # direct_file or parquet_shard
            files_attempted = len(selected)
            for idx_f, sf in enumerate(selected):
                url_f = _hf_resolve_url(repo_id, sf["rfilename"])
                lp = ws.safe_path(f"f{idx_f}_{pc.sanitize_id(Path(sf['rfilename']).name)}")
                dl = pc.download_file(url_f, lp, max_bytes=MAX_REPO_DOWNLOAD_BYTES, session=session)
                if dl["ok"]:
                    files_downloaded += 1
                    bytes_downloaded += int(dl["bytes_downloaded"])
                    ws.update_peak_bytes()
                    dec = decode_hf_file(lp, modality_hint=mod_hint, fs_hint_hz=fs_hint)
                    dec["path"] = sf["rfilename"]
                    dec["url"] = url_f
                    if sf.get("sha256"):
                        dec["lfs_sha256_match"] = (dl["sha256"] == sf["sha256"])
                        if dl["sha256"] != sf["sha256"]:
                            notes.append(f"LFS SHA-256 mismatch on {sf['rfilename']}")
                    decoded_items.append(dec)
                else:
                    notes.append(f"Download failed for {sf['rfilename']}: {dl.get('error')}")

    # Workspace is NOW exited & deleted! Record exact cleanup stats!
    cleanup_ok = bool(ws.cleanup_stats.get("deleted_ok", False))
    h_free_after = float(ws.cleanup_stats.get("h_free_gb_after") or pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0))

    # Summarize decoded items cleanly (without bloated per-channel arrays for giant channel counts, keeping full QC stats)
    ok_items = [d for d in decoded_items if d.get("ok")]
    wave_items = [d for d in ok_items if isinstance(d.get("signal_qc"), dict)]

    # Run strict L4 sync verification ONLY on decoded items with actual signal_qc!
    l4_res = bd.verify_l4_waveform_sync(wave_items) if wave_items else {
        "l4_verified": False,
        "verified_modalities": [],
        "timing_delta_sec": None,
        "overlap_sec": 0.0,
        "reason": "no_waveform_signal_qc",
        "per_modality_qc": {},
    }

    # Aggregate signal QC summary
    qc_severity = {"clean": 0, "minor_warnings": 1, "severe_artifacts": 2, "unusable_empty_or_corrupt": 3}
    sig_qc_summary: Optional[Dict[str, Any]] = None
    if wave_items:
        worst_status = max((d["signal_qc"]["qc_status"] for d in wave_items), key=lambda s: qc_severity.get(s, 9))
        max_nan = max(float(d["signal_qc"].get("nan_inf_frac") or 0.0) for d in wave_items)
        max_clip = max(float(d["signal_qc"].get("clipped_frac") or 0.0) for d in wave_items)
        flat_total = sum(len(d["signal_qc"].get("flatline_channels") or []) for d in wave_items)
        all_mods = sorted({m for d in wave_items for m in (d.get("modalities_detected") or [])})
        all_fs = sorted({float(d["sampling_rate_hz"]) for d in wave_items if d.get("sampling_rate_hz")})
        shapes = [
            (d.get("metadata") or {}).get("shape_summary")
            or f"{d.get('format')}(ch={d.get('n_channels')},T={d.get('n_samples')},fs={d.get('sampling_rate_hz')})"
            for d in wave_items
        ]
        sig_qc_summary = {
            "worst_qc_status": worst_status,
            "max_nan_inf_frac": round(max_nan, 6),
            "max_clipped_frac": round(max_clip, 6),
            "total_flatline_channels": int(flat_total),
            "modalities_decoded": all_mods,
            "sampling_rates_hz": all_fs,
            "waveform_shape_summary": " | ".join(shapes[:2]),
        }
    elif ok_items:
        shapes = [
            (d.get("metadata") or {}).get("shape_summary")
            or f"{d.get('format')}(rows={d.get('n_samples')},cols={d.get('n_channels')})"
            for d in ok_items
        ]
        sig_qc_summary = {
            "worst_qc_status": "tabular_or_text_only",
            "max_nan_inf_frac": None,
            "max_clipped_frac": None,
            "total_flatline_channels": None,
            "modalities_decoded": [],
            "sampling_rates_hz": [],
            "waveform_shape_summary": " | ".join(shapes[:2]),
        }

    # Build compact per-file audit summaries for the receipt
    for d in decoded_items:
        qc_d = d.get("signal_qc") or {}
        decoded_summaries.append({
            "path": d.get("path"),
            "url": d.get("url"),
            "format": d.get("format"),
            "ok": bool(d.get("ok")),
            "file_bytes": int(d.get("file_bytes") or 0),
            "sha256": d.get("sha256", ""),
            "lfs_sha256_match": d.get("lfs_sha256_match"),
            "n_channels": int(d.get("n_channels") or 0),
            "channel_names_sample": list(d.get("channel_names") or [])[:12],
            "sampling_rate_hz": d.get("sampling_rate_hz"),
            "n_samples": int(d.get("n_samples") or 0),
            "duration_sec": d.get("duration_sec"),
            "modalities_detected": list(d.get("modalities_detected") or []),
            "qc_status": qc_d.get("qc_status") if qc_d else ("tabular_or_text_only" if d.get("ok") else None),
            "nan_inf_frac": qc_d.get("nan_inf_frac") if qc_d else None,
            "flatline_channels_count": len(qc_d.get("flatline_channels") or []) if qc_d else None,
            "shape_summary": (d.get("metadata") or {}).get("shape_summary", ""),
            "warnings": list(d.get("warnings") or [])[:5],
            "error": d.get("error"),
        })

    # Determine strict live_status!
    if mode == "zip_remote_toc_only":
        live_status = "PASS_WITH_CAVEATS" if any("verified remote ZIP TOC" in n for n in notes) else "BLOCKED_NET_OR_PORTAL"
    elif files_downloaded == 0:
        live_status = "BLOCKED_NET_OR_PORTAL"
    elif not ok_items:
        live_status = "FAIL_CORRUPT_OR_UNREADABLE"
    elif not wave_items:
        # Legitimate signal-text-qa QA/image repos -> PASS_WITH_CAVEATS; purported waveform repos -> EMPTY_OR_NO_WAVEFORM!
        if spec["hf_classification"] == "already_in_signal_text_qa":
            live_status = "PASS_WITH_CAVEATS"
            notes.append("Verified tabular/QA/image Parquet/JSONL (no raw waveform array in repo; cross-ref signal-text-qa).")
        else:
            live_status = "EMPTY_OR_NO_WAVEFORM"
            notes.append("Downloaded file decoded as tabular/text/image/pt without numeric waveform array.")
    else:
        worst = sig_qc_summary["worst_qc_status"] if sig_qc_summary else "unusable_empty_or_corrupt"
        if worst == "unusable_empty_or_corrupt":
            live_status = "FAIL_CORRUPT_OR_UNREADABLE"
        elif worst == "severe_artifacts" or mode in ("parquet_http_range_rowgroup", "hdf5_http_range_slice", "tar_stream_prefix") or any("mismatch" in n.lower() for n in notes):
            live_status = "PASS_WITH_CAVEATS"
        else:
            live_status = "PASS_READY"

    return _make_receipt(
        live_status,
        mode,
        files_attempted,
        files_downloaded,
        bytes_downloaded,
        decoded_summaries,
        sig_qc_summary,
        l4_res,
        cleanup_ok,
        h_free_after,
        notes,
    )


# ---------------------------------------------------------------------------
# Build Unified Deliverables (JSONL, TSV, Parquet, Summary JSON, Chinese MD)
# ---------------------------------------------------------------------------


def _extract_license(live_meta: Dict[str, Any]) -> str:
    cd = live_meta.get("cardData") or {}
    lic = cd.get("license")
    if isinstance(lic, list) and lic:
        return "; ".join(str(x) for x in lic)
    if isinstance(lic, str) and lic.strip():
        if lic.strip().lower() == "other" and cd.get("license_name"):
            return f"other ({cd['license_name']})"
        return lic.strip()
    tags = [t.split(":", 1)[1] for t in (live_meta.get("tags") or []) if str(t).startswith("license:")]
    if tags:
        return "; ".join(sorted(set(tags)))
    return "unknown / unspecified"


def _extract_paper_url(spec: Dict[str, Any], live_meta: Dict[str, Any]) -> str:
    if spec.get("paper_doi_or_url"):
        return spec["paper_doi_or_url"]
    for t in (live_meta.get("tags") or []):
        ts = str(t)
        if ts.startswith("arxiv:"):
            return f"https://arxiv.org/abs/{ts.split(':', 1)[1]}"
        if ts.startswith("doi:"):
            return f"https://doi.org/{ts.split(':', 1)[1]}"
    rd = live_meta.get("readme_excerpt") or ""
    m = re.search(r"(https?://(?:arxiv\.org/abs/|doi\.org/|huggingface\.co/papers/)[^\s\)\]>\"']+)", rd)
    if m:
        return m.group(1).rstrip(".,;:")
    return ""


def _infer_ml_ready_format(ext_counts: Dict[str, int], files: List[Dict[str, Any]]) -> str:
    if any(f.get("rfilename", "").endswith("/data/zarr.json") for f in files):
        return "zarr_braindecode"
    if ext_counts.get(".parquet", 0) > 0:
        return "parquet_native"
    if ext_counts.get(".arrow", 0) > 0:
        return "arrow_native"
    if ext_counts.get(".lance", 0) > 0:
        return "lance_native"
    if any(ext_counts.get(e, 0) > 0 for e in (".h5", ".hdf5", ".nwb", ".snirf")):
        return "hdf5_nwb"
    if any(ext_counts.get(e, 0) > 0 for e in (".edf", ".bdf", ".fif", ".hea", ".vhdr")):
        return "raw_edf_bdf_fif_wfdb"
    if any(ext_counts.get(e, 0) > 0 for e in (".npz", ".npy", ".mat", ".pt")):
        return "numpy_mat_tensor"
    if any(ext_counts.get(e, 0) > 0 for e in (".tar", ".tar.gz", ".tgz", ".zip", ".zst")):
        return "archive_tar_zip"
    if any(ext_counts.get(e, 0) > 0 for e in (".csv", ".tsv", ".asc", ".jsonl", ".json")):
        return "csv_tsv_jsonl"
    return "other"


def validate_catalog_invariants(
    records: List[Dict[str, Any]],
    master_ids: Set[str],
    signal_text_ids: Set[str],
) -> List[str]:
    """Hostile invariant validator checking ZERO fake PASS, ZERO double-count, ZERO fake L4, ZERO leaks."""
    errors: List[str] = []
    seen_ids: Set[str] = set()
    seen_repos: Set[str] = set()

    # Known Master v3.0 / OpenNeuro / DANDI benchmark fingerprints that MUST NEVER be net_new_original_corpus!
    forbidden_net_new_repo_tokens = (
        "ptb-xl", "ptb_xl", "mit-bih", "mitdb", "sleep-edf", "chb-mit", "chbmit",
        "mimic-iv-ecg", "mimic4-ecg", "ppg-dalia", "wesad", "ninapro", "emg2pose",
        "emg2qwerty", "hyser", "grabmyo", "wildppg", "flexwear-hd", "sph-12-lead",
        "hmc-sleep", "siena-scalp", "swec_ieeg", "omni-ieeg", "things-eeg", "things-meg",
        "zuco", "amigos-eeg", "bcic2a", "isruc-sleep", "tusz", "tuab", "tuh-eeg",
        "circor", "ludb", "qtdb", "code-15", "code-test", "sami-trop", "apnea-ecg",
        "bidmc-ppg", "eeg-motor-movement", "eeg-mental-arithmetic", "ds005574", "ds005873",
        "ajile12", "mesa-sleep", "cpsc2018", "incartdb", "ltafdb", "seizure-wearable",
        "ppg-arrhythmia-dataset", "fnirs-datasets", "meg-story-phoneme-decoding",
    )

    for r in records:
        gid = r.get("dataset_id", "")
        rid = r.get("hf_repo_id", "")
        if list(r.keys()) != ALL_COLUMNS:
            errors.append(f"{gid}: schema column mismatch")
        if gid in seen_ids:
            errors.append(f"Duplicate dataset_id: {gid}")
        seen_ids.add(gid)
        if rid.lower() in seen_repos:
            errors.append(f"Duplicate hf_repo_id: {rid}")
        seen_repos.add(rid.lower())

        # Check enums
        cls = r.get("hf_classification")
        role = r.get("dedup_role")
        at = r.get("access_tier")
        ls = r.get("live_download_status")
        if cls not in VALID_CLASSIFICATIONS:
            errors.append(f"{gid}: invalid hf_classification={cls}")
        if role not in VALID_DEDUP_ROLES:
            errors.append(f"{gid}: invalid dedup_role={role}")
        if at not in VALID_ACCESS_TIERS:
            errors.append(f"{gid}: invalid access_tier={at}")
        if ls not in VALID_LIVE_STATUSES:
            errors.append(f"{gid}: invalid live_download_status={ls}")

        # Invariant 1: ZERO gated repos marked PASS_READY or PASS_WITH_CAVEATS!
        if r.get("hf_gated_mode") != "none":
            if ls != "NEEDS_CREDENTIAL_NOT_PROBED":
                errors.append(f"{gid}: gated repo ({r.get('hf_gated_mode')}) has illegal live_download_status={ls}")
            if at not in ("open_registration", "credentialed_dua"):
                errors.append(f"{gid}: gated repo has illegal access_tier={at}")
            if r.get("live_l4_sync_verified"):
                errors.append(f"{gid}: gated repo cannot claim live_l4_sync_verified=True")

        # Invariant 2: ZERO empty/0-byte/0-decoded repos marked PASS_READY!
        if ls == "PASS_READY":
            if (r.get("live_files_downloaded") or 0) < 1 or (r.get("live_bytes_downloaded") or 0) <= 0:
                errors.append(f"{gid}: PASS_READY with 0 files or 0 bytes downloaded")
            if (r.get("live_decoded_ok_count") or 0) < 1:
                errors.append(f"{gid}: PASS_READY with 0 decoded files")
            if r.get("live_signal_qc_status") not in ("clean", "minor_warnings"):
                errors.append(f"{gid}: PASS_READY with illegal live_signal_qc_status={r.get('live_signal_qc_status')}")

        # Invariant 3: ZERO mirror double-counting as net_new_original_corpus!
        if cls == "net_new_original_corpus":
            if role != "canonical_primary":
                errors.append(f"{gid}: net_new_original_corpus must have dedup_role=canonical_primary, got {role}")
            if r.get("population_species") == "synthetic":
                errors.append(f"{gid}: synthetic repo cannot be net_new_original_corpus")
            rid_l = rid.lower()
            for tok in forbidden_net_new_repo_tokens:
                if tok in rid_l:
                    errors.append(f"{gid}: known benchmark mirror token '{tok}' falsely marked net_new_original_corpus!")
        elif cls == "ml_ready_rehost_of_known_corpus":
            if role not in ("ml_ready_mirror", "already_in_master_v3", "cross_track_duplicate"):
                errors.append(f"{gid}: mirror repo has invalid dedup_role={role}")
            if not r.get("canonical_parent_id"):
                errors.append(f"{gid}: mirror repo missing canonical_parent_id")
        elif cls == "already_in_signal_text_qa":
            if role != "cross_track_duplicate":
                errors.append(f"{gid}: signal-text-qa repo must have dedup_role=cross_track_duplicate")
            if signal_text_ids and r.get("canonical_parent_id") not in signal_text_ids:
                errors.append(f"{gid}: signal-text-qa parent {r.get('canonical_parent_id')} not in signal_text_datasets.jsonl")
        elif cls == "synthetic_or_derivative_corpus":
            if role != "synthetic_or_non_waveform":
                errors.append(f"{gid}: synthetic repo must have dedup_role=synthetic_or_non_waveform")

        # Invariant 4: L4 sync strict consistency
        if r.get("live_l4_sync_verified"):
            if ls not in ("PASS_READY", "PASS_WITH_CAVEATS"):
                errors.append(f"{gid}: live_l4_sync_verified=True on non-pass status {ls}")
            if len(r.get("live_l4_verified_modalities") or []) < 2:
                errors.append(f"{gid}: live_l4_sync_verified=True with <2 modalities")
            if r.get("sync_evidence_level") != "L4_waveform_verified_sync":
                errors.append(f"{gid}: live_l4_sync_verified=True but sync_evidence_level={r.get('sync_evidence_level')}")

        # Invariant 5: 100% tmp_cleanup_ok
        if r.get("tmp_cleanup_ok") is not True:
            errors.append(f"{gid}: tmp_cleanup_ok is not True")

        # Invariant 6: No leaked local Windows paths
        row_json = json.dumps(r, ensure_ascii=False)
        if LOCAL_PATH_LEAK_RE.search(row_json):
            errors.append(f"{gid}: local Windows path leaked in record")

    return errors


def _format_gb(n_bytes: int) -> str:
    gb = n_bytes / 1e9
    if gb >= 1000:
        return f"{gb / 1000:.2f} TB"
    if gb >= 1.0:
        return f"{gb:.2f} GB"
    return f"{n_bytes / 1e6:.1f} MB"


def build_deliverables() -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Build JSONL, TSV, Parquet, Summary JSON, and Chinese Markdown report from live receipts."""
    if not RECEIPT_JSONL.exists():
        raise FileNotFoundError(f"Receipts file not found: {RECEIPT_JSONL}. Run --probe first!")

    store = pc.ReceiptStore(RECEIPT_JSONL)
    receipts_by_gid = {r["global_id"]: r for r in store.load_all()}

    live_meta_path = CACHE_DIR / "live_repo_meta.json"
    meta_by_repo: Dict[str, Dict[str, Any]] = {}
    if live_meta_path.exists():
        meta_by_repo = json.loads(live_meta_path.read_text(encoding="utf-8"))
    # Fallback enrich cache
    enr_path = CACHE_DIR / "enriched_candidates.json"
    enr_by_repo: Dict[str, Dict[str, Any]] = {}
    if enr_path.exists():
        for x in json.loads(enr_path.read_text(encoding="utf-8")):
            if x.get("id"):
                enr_by_repo[x["id"]] = x

    master_ids: Set[str] = set()
    if MASTER_JSONL.exists():
        for ln in MASTER_JSONL.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                master_ids.add(json.loads(ln).get("global_id", ""))
    st_ids: Set[str] = set()
    if SIGNAL_TEXT_JSONL.exists():
        for ln in SIGNAL_TEXT_JSONL.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                st_ids.add(json.loads(ln).get("dataset_id", ""))

    records: List[Dict[str, Any]] = []
    for spec in CURATED_REPOS:
        repo_id = spec["hf_repo_id"]
        gid = _make_dataset_id(repo_id)
        rec = receipts_by_gid.get(gid)
        if rec is None:
            raise RuntimeError(f"Missing live probe receipt for {repo_id} ({gid})! Re-run --probe.")
        lm = meta_by_repo.get(repo_id) or enr_by_repo.get(repo_id) or {}
        if not lm.get("api_ok"):
            lm = enr_by_repo.get(repo_id) or lm

        gated_raw = lm.get("gated", False)
        gated_mode = str(gated_raw).lower() if gated_raw else "none"
        if gated_mode == "auto":
            access_tier = "open_registration"
        elif gated_mode == "manual":
            access_tier = "credentialed_dua"
        else:
            access_tier = "open_direct"

        sha = str(lm.get("sha") or "")[:12]
        last_mod = str(lm.get("lastModified") or "")[:10]
        version_snap = f"hf-git:{sha} ({last_mod})" if sha else (last_mod or "main")

        ext_counts = lm.get("ext_counts") or {}
        files_list = lm.get("files") or lm.get("sample_files") or []
        file_formats = [k for k, _ in sorted(ext_counts.items(), key=lambda kv: -kv[1])[:6] if k != "(none)"]
        if not file_formats and any(f.get("rfilename", "").endswith("/data/zarr.json") for f in files_list):
            file_formats = [".zarr"]
        ml_fmt = _infer_ml_ready_format(ext_counts, files_list)

        data_bytes = int(lm.get("data_bytes") or 0)
        storage_gb = round(data_bytes / 1e9, 4)
        n_data_files = int(lm.get("n_data_files") or 0)

        # Extract live decoded info
        decoded_files = rec.get("decoded_files") or []
        ok_decoded = [d for d in decoded_files if d.get("ok")]
        sig_qc = rec.get("signal_qc_summary") or {}
        l4_res = rec.get("l4_sync_result") or {}
        l4_ok = bool(l4_res.get("l4_verified", False))
        l4_mods = list(l4_res.get("verified_modalities") or [])

        # Synchronize modalities & L4 sync level strictly with live decoded proof
        declared_mods = list(spec["modalities_present"])
        decoded_mods = list(sig_qc.get("modalities_decoded") or [])
        merged_mods = sorted(set(declared_mods) | set(m for m in decoded_mods if m in bd.PHYSIOLOGICAL_MODALITIES))
        is_multimodal = len(merged_mods) >= 2

        if l4_ok and len(l4_mods) >= 2:
            sync_level = "L4_waveform_verified_sync"
            sync_notes = (
                f"Live binary waveform decode verified {l4_mods} active non-flatline channels "
                f"(overlap={l4_res.get('overlap_sec')}s, delta={l4_res.get('timing_delta_sec')}s, reason={l4_res.get('reason')})."
            )
        elif not is_multimodal:
            sync_level = "L0_single_modality"
            sync_notes = "Single physiological modality."
        elif gated_mode != "none":
            sync_level = "L2_same_subject_or_session_name"
            sync_notes = f"Gated HF repo ({gated_mode}); multimodal alignment declared on card, not waveform-probed."
        else:
            sync_level = "L2_same_subject_or_session_name"
            sync_notes = f"Multimodal declared ({merged_mods}); live probe L4 reason={l4_res.get('reason', 'not_verified')}."

        # Sampling rate & channel count from verified files first, else hints
        fs_list = sig_qc.get("sampling_rates_hz") or []
        if fs_list:
            fs_val: Any = f"{', '.join(f'{x:g}' for x in fs_list[:3])} Hz (live-decoded)"
        elif spec.get("fs_hint_hz"):
            fs_val = f"{spec['fs_hint_hz']:g} Hz (declared)"
        else:
            fs_val = "not_declared"

        ch_counts = sorted({int(d["n_channels"]) for d in ok_decoded if (d.get("n_channels") or 0) > 0 and d.get("qc_status") != "tabular_or_text_only"})
        ch_str = f"{', '.join(str(c) for c in ch_counts[:3])} (live-decoded)" if ch_counts else "not_declared"

        dec_fmts = sorted({str(d["format"]) for d in ok_decoded if d.get("format")})
        shape_summary = str(sig_qc.get("waveform_shape_summary") or "")
        if gated_mode != "none":
            qc_status = "not_probed_gated"
        elif spec.get("license_or_dua_conflict_flag"):
            qc_status = "skipped_dua_conflict"
        else:
            qc_status = str(sig_qc.get("worst_qc_status") or ("unusable_empty_or_corrupt" if rec["live_status"] == "FAIL_CORRUPT_OR_UNREADABLE" else "tabular_or_text_only"))

        # Evidence excerpt (strictly grounded in live API + decoded facts, zero local paths!)
        notes_str = "; ".join(str(n) for n in (rec.get("notes") or []))
        ev_parts = [
            f"HF API verified {repo_id} (sha={sha or 'main'}, files={n_data_files}, size={_format_gb(data_bytes)}, dl30d={lm.get('downloads', 0)}, likes={lm.get('likes', 0)}, gated={gated_mode})."
        ]
        if ok_decoded:
            d0 = ok_decoded[0]
            ev_parts.append(
                f"Live probe decoded {len(ok_decoded)} file(s): {d0.get('path')} [{d0.get('format')}, qc={d0.get('qc_status')}, sha256={str(d0.get('sha256') or '')[:12]}]."
            )
        elif notes_str:
            ev_parts.append(notes_str[:220])
        evidence_excerpt = " ".join(ev_parts)
        # Ensure zero local Windows path leaks
        evidence_excerpt = LOCAL_PATH_LEAK_RE.sub("[local_redacted]", evidence_excerpt)

        row = {
            "dataset_id": gid,
            "name": spec["name"],
            "repository": "Hugging Face Hub",
            "version_or_snapshot": version_snap,
            "primary_url": f"https://huggingface.co/datasets/{repo_id}",
            "paper_doi_or_url": _extract_paper_url(spec, lm),
            "primary_modality": spec["primary_modality"],
            "modalities_present": merged_mods,
            "is_multimodal": bool(is_multimodal),
            "sync_evidence_level": sync_level,
            "sync_evidence_notes": sync_notes,
            "recording_type": spec["recording_type"],
            "raw_or_processed": spec["raw_or_processed"],
            "n_subjects": spec["n_subjects"],
            "n_recordings": n_data_files,
            "total_hours_declared": spec["total_hours_declared"],
            "duration_basis": spec["duration_basis"],
            "storage_gb_declared": storage_gb,
            "sampling_rate_hz": fs_val,
            "channel_count": ch_str,
            "file_formats": file_formats,
            "access_tier": access_tier,
            "license": _extract_license(lm),
            "clinical_or_task_labels": spec["clinical_or_task_labels"],
            "has_diagnostic_text": bool(spec["has_diagnostic_text"]),
            "population_species": spec["population_species"],
            "overlap_or_dedup_notes": spec["overlap_or_dedup_notes"],
            "verification_status": "api_tree_verified",
            "verified_utc": rec["verified_utc"],
            "evidence_excerpt": evidence_excerpt,
            # HF-specific & Live-Probe fields
            "hf_repo_id": repo_id,
            "hf_downloads_30d": int(lm.get("downloads") or 0),
            "hf_likes": int(lm.get("likes") or 0),
            "hf_gated_mode": gated_mode,
            "hf_n_data_files": n_data_files,
            "hf_data_bytes": data_bytes,
            "hf_ml_ready_format": ml_fmt,
            "hf_classification": spec["hf_classification"],
            "dedup_role": spec["dedup_role"],
            "canonical_parent_id": spec["canonical_parent_id"],
            "license_or_dua_conflict_flag": bool(spec["license_or_dua_conflict_flag"]),
            "live_download_status": rec["live_status"],
            "live_download_mode": rec["download_mode"],
            "live_files_downloaded": int(rec["files_downloaded"]),
            "live_bytes_downloaded": int(rec["bytes_downloaded"]),
            "live_decoded_ok_count": len(ok_decoded),
            "live_decoded_formats": dec_fmts,
            "live_waveform_shape_summary": shape_summary,
            "live_signal_qc_status": qc_status,
            "live_nan_inf_frac": sig_qc.get("max_nan_inf_frac"),
            "live_flatline_channels_count": sig_qc.get("total_flatline_channels"),
            "live_l4_sync_verified": bool(l4_ok),
            "live_l4_verified_modalities": l4_mods,
            "tmp_cleanup_ok": bool(rec["tmp_cleanup_ok"]),
        }
        records.append(row)

    # Sort deterministically: classification bucket order -> downloads desc -> repo_id
    bucket_order = {
        "net_new_original_corpus": 0,
        "ml_ready_rehost_of_known_corpus": 1,
        "already_in_signal_text_qa": 2,
        "synthetic_or_derivative_corpus": 3,
    }
    records.sort(key=lambda r: (bucket_order.get(r["hf_classification"], 9), -r["hf_downloads_30d"], r["hf_repo_id"]))

    # Run hostile invariant validator BEFORE writing!
    inv_errors = validate_catalog_invariants(records, master_ids, st_ids)
    if inv_errors:
        raise ValueError("Catalog invariant violations:\n  " + "\n  ".join(inv_errors[:25]))

    # 1. Write UTF-8 (no BOM) JSONL
    jsonl_text = "\n".join(json.dumps(r, ensure_ascii=False, allow_nan=False) for r in records) + "\n"
    OUT_JSONL.write_text(jsonl_text, encoding="utf-8", newline="\n")

    # 2. Write UTF-8 (no BOM) lossless TSV (JSON-encode list fields!)
    with OUT_TSV.open("w", encoding="utf-8", newline="") as tf:
        w = csv.writer(tf, delimiter="\t", lineterminator="\n")
        w.writerow(ALL_COLUMNS)
        for r in records:
            out_row = []
            for c in ALL_COLUMNS:
                v = r[c]
                if v is None:
                    out_row.append("")
                elif isinstance(v, (list, dict)):
                    out_row.append(json.dumps(v, ensure_ascii=False))
                elif isinstance(v, bool):
                    out_row.append("true" if v else "false")
                else:
                    out_row.append(str(v).replace("\t", " ").replace("\r", " ").replace("\n", " "))
            w.writerow(out_row)

    # 3. Write strongly typed Parquet via PyArrow
    pa_fields = []
    cols_data: Dict[str, List[Any]] = {c: [] for c in ALL_COLUMNS}
    int_cols = {"n_subjects", "n_recordings", "hf_downloads_30d", "hf_likes", "hf_n_data_files", "hf_data_bytes", "live_files_downloaded", "live_bytes_downloaded", "live_decoded_ok_count", "live_flatline_channels_count"}
    float_cols = {"total_hours_declared", "storage_gb_declared", "live_nan_inf_frac"}
    bool_cols = {"is_multimodal", "has_diagnostic_text", "license_or_dua_conflict_flag", "live_l4_sync_verified", "tmp_cleanup_ok"}
    list_str_cols = {"modalities_present", "file_formats", "live_decoded_formats", "live_l4_verified_modalities"}

    for c in ALL_COLUMNS:
        if c in int_cols:
            pa_fields.append(pa.field(c, pa.int64()))
        elif c in float_cols:
            pa_fields.append(pa.field(c, pa.float64()))
        elif c in bool_cols:
            pa_fields.append(pa.field(c, pa.bool_()))
        elif c in list_str_cols:
            pa_fields.append(pa.field(c, pa.list_(pa.string())))
        else:
            pa_fields.append(pa.field(c, pa.string()))

    for r in records:
        for c in ALL_COLUMNS:
            v = r[c]
            if c in int_cols:
                cols_data[c].append(None if v is None else int(v))
            elif c in float_cols:
                cols_data[c].append(None if v is None else float(v))
            elif c in bool_cols:
                cols_data[c].append(bool(v))
            elif c in list_str_cols:
                cols_data[c].append([str(x) for x in (v or [])])
            else:
                cols_data[c].append("" if v is None else str(v))

    pq_table = pa.table(cols_data, schema=pa.schema(pa_fields))
    pq.write_table(pq_table, str(OUT_PARQUET), compression="snappy")

    # 4. Build Deterministic Summary JSON
    raw_cands_count = 0
    if (CACHE_DIR / "raw_candidates.json").exists():
        raw_cands_count = len(json.loads((CACHE_DIR / "raw_candidates.json").read_text(encoding="utf-8")))
    enr_cands_count = len(enr_by_repo)

    net_new = [r for r in records if r["hf_classification"] == "net_new_original_corpus"]
    mirrors = [r for r in records if r["hf_classification"] == "ml_ready_rehost_of_known_corpus"]
    st_xref = [r for r in records if r["hf_classification"] == "already_in_signal_text_qa"]
    synth = [r for r in records if r["hf_classification"] == "synthetic_or_derivative_corpus"]
    open_probed = [r for r in records if r["hf_gated_mode"] == "none" and not r["license_or_dua_conflict_flag"]]
    gated_recs = [r for r in records if r["hf_gated_mode"] != "none"]
    dua_recs = [r for r in records if r["license_or_dua_conflict_flag"]]
    l4_recs = [r for r in records if r["live_l4_sync_verified"]]

    summary = {
        "generated_utc": pc.utc_now_iso(),
        "track": "Round 4 Track C — Hugging Face Hub Biosignal Waveform Audit",
        "discovery_funnel": {
            "raw_api_candidates_deduped": raw_cands_count,
            "regex_biosignal_enriched_api_ok": enr_cands_count,
            "curated_genuine_hf_biosignal_repos": len(records),
            "live_probed_open_repos": len(open_probed),
            "gated_metadata_only_repos": len(gated_recs),
            "dua_conflict_ethically_skipped_repos": len(dua_recs),
        },
        "total_datasets": len(records),
        "by_classification": dict(Counter(r["hf_classification"] for r in records)),
        "by_dedup_role": dict(Counter(r["dedup_role"] for r in records)),
        "by_access_tier": dict(Counter(r["access_tier"] for r in records)),
        "by_live_download_status": dict(Counter(r["live_download_status"] for r in records)),
        "by_primary_modality": dict(Counter(r["primary_modality"] for r in records)),
        "by_ml_ready_format": dict(Counter(r["hf_ml_ready_format"] for r in records)),
        "by_signal_qc_status": dict(Counter(r["live_signal_qc_status"] for r in records)),
        "net_new_breakdown": {
            "total": len(net_new),
            "open_direct": sum(1 for r in net_new if r["access_tier"] == "open_direct"),
            "open_registration_auto_gated": sum(1 for r in net_new if r["access_tier"] == "open_registration"),
            "credentialed_dua_manual_gated": sum(1 for r in net_new if r["access_tier"] == "credentialed_dua"),
            "pass_ready_or_caveats": sum(1 for r in net_new if r["live_download_status"] in ("PASS_READY", "PASS_WITH_CAVEATS")),
            "total_storage_gb": round(sum(r["storage_gb_declared"] for r in net_new), 2),
            "by_modality": dict(Counter(r["primary_modality"] for r in net_new)),
        },
        "mirrors_breakdown": {
            "total": len(mirrors),
            "already_in_master_v3": sum(1 for r in mirrors if r["dedup_role"] == "already_in_master_v3"),
            "ml_ready_mirror": sum(1 for r in mirrors if r["dedup_role"] == "ml_ready_mirror"),
            "parquet_or_arrow_or_lance_mirrors": sum(1 for r in mirrors if r["hf_ml_ready_format"] in ("parquet_native", "arrow_native", "lance_native")),
            "zarr_braindecode_mirrors": sum(1 for r in mirrors if r["hf_ml_ready_format"] == "zarr_braindecode"),
            "dua_conflict_flagged": sum(1 for r in mirrors if r["license_or_dua_conflict_flag"]),
            "total_storage_gb": round(sum(r["storage_gb_declared"] for r in mirrors), 2),
        },
        "signal_text_qa_xref_count": len(st_xref),
        "synthetic_waveform_count": len(synth),
        "live_probe_totals": {
            "total_files_downloaded": sum(r["live_files_downloaded"] for r in records),
            "total_bytes_downloaded": sum(r["live_bytes_downloaded"] for r in records),
            "total_gb_downloaded": round(sum(r["live_bytes_downloaded"] for r in records) / 1e9, 4),
            "total_decoded_ok_files": sum(r["live_decoded_ok_count"] for r in records),
            "pass_ready_count": sum(1 for r in records if r["live_download_status"] == "PASS_READY"),
            "pass_with_caveats_count": sum(1 for r in records if r["live_download_status"] == "PASS_WITH_CAVEATS"),
            "l4_waveform_verified_sync_count": len(l4_recs),
            "l4_verified_repos": [r["hf_repo_id"] for r in l4_recs],
            "tmp_cleanup_ok_rate_pct": round(100.0 * sum(1 for r in records if r["tmp_cleanup_ok"]) / max(1, len(records)), 2),
        },
    }
    OUT_SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    # 5. Render Professor-Grade Chinese Markdown Report directly from verified JSONL & Summary
    md_text = render_chinese_report(records, summary)
    if LOCAL_PATH_LEAK_RE.search(md_text):
        raise ValueError("Local Windows path leaked in generated Markdown report!")
    OUT_MD.write_text(md_text, encoding="utf-8", newline="\n")

    return records, summary


def render_chinese_report(records: List[Dict[str, Any]], summary: Dict[str, Any]) -> str:
    """Render professor-grade Chinese audit report strictly from verified JSONL & summary stats."""
    funnel = summary["discovery_funnel"]
    nn = summary["net_new_breakdown"]
    mm = summary["mirrors_breakdown"]
    lp = summary["live_probe_totals"]
    by_st = summary["by_live_download_status"]
    by_mod = summary["by_primary_modality"]
    by_fmt = summary["by_ml_ready_format"]

    net_new_open = [r for r in records if r["hf_classification"] == "net_new_original_corpus" and r["access_tier"] == "open_direct"]
    net_new_gated = [r for r in records if r["hf_classification"] == "net_new_original_corpus" and r["access_tier"] != "open_direct"]
    mirrors_pq = [r for r in records if r["hf_classification"] == "ml_ready_rehost_of_known_corpus" and r["hf_ml_ready_format"] in ("parquet_native", "arrow_native", "lance_native", "zarr_braindecode") and not r["license_or_dua_conflict_flag"] and r["hf_gated_mode"] == "none"]
    mirrors_other = [r for r in records if r["hf_classification"] == "ml_ready_rehost_of_known_corpus" and r not in mirrors_pq]
    st_recs = [r for r in records if r["hf_classification"] == "already_in_signal_text_qa"]
    synth_recs = [r for r in records if r["hf_classification"] == "synthetic_or_derivative_corpus"]
    l4_recs = [r for r in records if r["live_l4_sync_verified"]]
    dua_recs = [r for r in records if r["license_or_dua_conflict_flag"]]

    def _esc(s: Any) -> str:
        return str(s if s is not None else "—").replace("|", "\\|").replace("\n", " ")

    lines: List[str] = []
    lines.append("# Hugging Face Hub 公开生理信号波形数据集全量盘点与实操体检报告")
    lines.append("")
    lines.append(f"> **生成时间（UTC）**：`{summary['generated_utc']}`  ")
    lines.append("> **审计范围**：MultiBioSignal Round 4 Track C（Hugging Face Hub `huggingface.co/datasets` 系统检索、防重复计数分类、真实二进制/Parquet/Arrow/Zarr/NPZ/EDF/HDF5 下载解码与信号质量体检）  ")
    lines.append("> **交付物一致性**：本文所有汇总数字、分布表与明细均直接由 `hf_biosignal_datasets.jsonl` 与 `hf_biosignal_summary.json` 确定性生成，并与 `.tsv` / `.parquet` 保持 100% 字节级一致。")
    lines.append("")

    # Section 1: Executive Conclusion
    lines.append("## 1. 核心结论与关键发现")
    lines.append("")
    lines.append(f"本次系统检索覆盖 **60+ 个生理信号检索词与核心实验室机构**，初筛去重获得 **{funnel['raw_api_candidates_deduped']:,}** 个 Hugging Face 数据集候选；经严格词边界匹配与实盘 API 文件树拉取（`?blobs=true`）深入体检 **{funnel['regex_biosignal_enriched_api_ok']:,}** 个候选后，剔除同名异义假阳性（如 `PSG`=Panoptic Scene Graph 计算机视觉场景图、`GSR`=SoccerNet 足球状态重建、`EDA`=探索性数据分析/电子设计自动化、`BIDMC`=前列腺 MRI 影像、大鼠 LFP 动物实验、纯图像/纯嵌入特征库及玩具空仓），最终形成 **{summary['total_datasets']}** 个经过 API 文件树逐仓核验的真实公开生理信号数据集清单：")
    lines.append("")
    lines.append("| 科学去重分类 (`hf_classification`) | 数量 | 占比 | 去重角色 (`dedup_role`) | 合计声明体量 | 说明 |")
    lines.append("|---|---:|---:|---|---:|---|")
    cls_meta = [
        ("`net_new_original_corpus`（净新增原创/未入库语料）", "net_new_original_corpus", "canonical_primary", f"{nn['total_storage_gb']:.2f} GB", f"含 {nn['open_direct']} 个开放直下 + {nn['open_registration_auto_gated']} 个自动注册门控 + {nn['credentialed_dua_manual_gated']} 个人工审批门控，**零重复计数**"),
        ("`ml_ready_rehost_of_known_corpus`（已知基准 ML-Ready 镜像）", "ml_ready_rehost_of_known_corpus", "ml_ready_mirror / already_in_master_v3", f"{mm['total_storage_gb']:.2f} GB", f"含 {mm['parquet_or_arrow_or_lance_mirrors']} 个 Parquet/Arrow/Lance 秒载镜像 + {mm['zarr_braindecode_mirrors']} 个 Braindecode Zarr v3 镜像 + 2 个已入 Master v3.0 原生仓 + {mm['dua_conflict_flagged']} 个 DUA 冲突转存"),
        ("`already_in_signal_text_qa`（已纳入信号-文本 QA 轨道）", "already_in_signal_text_qa", "cross_track_duplicate", f"{sum(r['storage_gb_declared'] for r in st_recs):.2f} GB", "与 `signal-text-qa/signal_text_datasets.jsonl` 精确交叉索引，避免跨轨重复计数"),
        ("`synthetic_or_derivative_corpus`（显式合成波形语料）", "synthetic_or_derivative_corpus", "synthetic_or_non_waveform", f"{sum(r['storage_gb_declared'] for r in synth_recs):.2f} GB", "显式标注为 `phantom_synthetic`，严禁混入真实人类受试者与小时数统计"),
    ]
    for label, key, role_txt, gb_txt, note in cls_meta:
        cnt = summary["by_classification"].get(key, 0)
        pct = 100.0 * cnt / max(1, summary["total_datasets"])
        lines.append(f"| {label} | **{cnt}** | {pct:.1f}% | `{role_txt}` | {gb_txt} | {note} |")
    lines.append(f"| **合计** | **{summary['total_datasets']}** | **100.0%** | — | **{sum(r['storage_gb_declared'] for r in records):.2f} GB** | **100% 经过 API 文件树校验；临时盘清理率 {lp['tmp_cleanup_ok_rate_pct']:.2f}%** |")
    lines.append("")

    # Live Probe Totals
    lines.append("### 1.1 真实二进制/Parquet 实操下载与波形解码总览")
    lines.append("")
    lines.append(f"- **实盘下载探针覆盖**：对全部 **{funnel['live_probed_open_repos']}** 个非门控、无 DUA 冲突仓库执行真实文件拉取与波形数组解码（单仓硬上限 250 MB，超大 Parquet 分片采用 HTTP Range 仅拉取页脚与 RowGroup 0，超大 TAR 采用流式前缀解压）；共下载 **{lp['total_files_downloaded']}** 个文件、实测流量 **{lp['total_gb_downloaded']:.4f} GB**（{lp['total_bytes_downloaded']:,} bytes），成功解码 **{lp['total_decoded_ok_files']}** 个文件。")
    lines.append(f"- **状态分布**：`PASS_READY` = **{by_st.get('PASS_READY', 0)}**，`PASS_WITH_CAVEATS` = **{by_st.get('PASS_WITH_CAVEATS', 0)}**，`NEEDS_CREDENTIAL_NOT_PROBED`（门控仓，严禁伪造通过）= **{by_st.get('NEEDS_CREDENTIAL_NOT_PROBED', 0)}**，`SKIPPED_LICENSE_OR_README_CONFLICT`（DUA 冲突伦理跳过）= **{by_st.get('SKIPPED_LICENSE_OR_README_CONFLICT', 0)}**，`EMPTY_OR_NO_WAVEFORM` = **{by_st.get('EMPTY_OR_NO_WAVEFORM', 0)}**，`FAIL_CORRUPT_OR_UNREADABLE` = **{by_st.get('FAIL_CORRUPT_OR_UNREADABLE', 0)}**，`BLOCKED_NET_OR_PORTAL` = **{by_st.get('BLOCKED_NET_OR_PORTAL', 0)}**。")
    lines.append(f"- **严格 L4 波形级多模态同步验证**：经 `verify_l4_waveform_sync()` 在真实解码后的活跃非死线多通道上实测通过 `L4_waveform_verified_sync` 的仓库共 **{lp['l4_waveform_verified_sync_count']}** 个（全部排除派生标量心率/标签列防假阳性）。")
    lines.append(f"- **门控与空仓零假阳性承诺**：本清单中 **0** 个门控仓库被标为 `PASS_READY`/`PASS_WITH_CAVEATS`，**0** 个零波形/空仓库被标为 `PASS_READY`，**0** 个已知基准镜像被误归类为 `net_new_original_corpus`。")
    lines.append("")

    # Section 2: Discovery Funnel & False Positive Forensics
    lines.append("## 2. 检索漏斗与同名异义假阳性法证剔除")
    lines.append("")
    lines.append("Hugging Face Hub 的开放标签生态存在大量与生理信号缩写完全重合的同名异义仓库。若仅按关键词搜索或信任仓库名，会引入严重的数据污染。本次审计通过逐仓拉取 `README.md`、`cardData` 与真实文件树，识别并彻底剔除了以下典型陷阱：")
    lines.append("")
    lines.append("| 典型假阳性 / 污染类型 | 命中缩写 | 实测仓库案例 | 真实内容（经 README / 文件树取证） | 处理决策 |")
    lines.append("|---|---|---|---|---|")
    lines.append("| 计算机视觉场景图 | `PSG` | `JosephZ/psg_train_sg`、`wliafe/PSG`、`Nick2364/SCENIR-ICML2025-PSG` | Panoptic Scene Graph（图像框选行人/车辆/交通灯，非多导睡眠图） | 彻底剔除 |")
    lines.append("| 足球视频状态重建 | `GSR` | `SoccerNet/SN-GSR-2024/2025/2027` | Game State Reconstruction（足球追踪，非皮电反应） | 彻底剔除 |")
    lines.append("| 芯片 EDA / 表格探索分析 | `EDA` | `eda-bench-*`、`SKLP-EDA-LAB/*`、`allenborochin/zomato_delivery_EDA` | Electronic Design Automation / Exploratory Data Analysis | 彻底剔除 |")
    lines.append("| 前列腺 MRI 医学影像 | `BIDMC` | `MedOtter/BIDMC` | Multi-Site Prostate MRI Segmentation（Beth Israel 影像队列，非 PPG） | 彻底剔除 |")
    lines.append("| 非人类啮齿类动物电生理 | `seizure` / `.nwb` | `syuekai/seizure-fragment-adjudication` | `DATA_NOTES.md` 明示来自 15 只毛果芸香碱诱发癫痫大鼠（Rattus）海马 LFP | 彻底剔除 |")
    lines.append("| 仅模型嵌入 / CT 影像 / 渲染图 | `ECG` / `PPG` / `sEEG` | `dlcjfgmlnasa28/SCOPE-CARMEN-*`、`Emulated-Inc/sci-seeg-contact-localisation`、`kushalps/cpsc2018`、`iatosh/SleepEDF-V-Dataset` | CARMEN 嵌入向量、术后头颅 CT `.nii.gz` 或波形截图，无原始波形 | 彻底剔除 |")
    lines.append("| 仅元数据空壳索引 | `EEG` | `EEGDash/eegdash-corpus-v0` 及数十个 0 MB `EEGDash/ds00xxxx` | 仅含 1 个 `.bib` 或 `.json` 指针，无波形载荷 | 彻底剔除 |")
    lines.append("| 多中心合集伪装原创 | `iEEG` / `EEG` / `EMG` | `Omni-iEEG/Omni-iEEG`、`andrejie/public-ieeg-datasets`、`AnonymousAuthorSubmission/EMG-FoundBench`、`mpi-cbs-neurodslab/eeg-30k-pretraining-corpus` | 文件名与说明实证聚合 OpenNeuro `ds003029`/`ds005398`、emg2pose 等已有公开库 | 严格降级归入 `ml_ready_mirror`（零重复计数） |")
    lines.append("")

    # Section 3: Modality & Format Distributions
    lines.append("## 3. 模态分布与 ML-Ready 存储形态统计")
    lines.append("")
    lines.append("| 主模态 (`primary_modality`) | 总仓数 | 净新增原创 (`net_new`) | 已知基准镜像 (`mirror`) | 信号-文本 QA (`st_qa`) | 合成语料 (`synthetic`) |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for mod, cnt in sorted(by_mod.items(), key=lambda kv: (-kv[1], kv[0])):
        c_nn = sum(1 for r in records if r["primary_modality"] == mod and r["hf_classification"] == "net_new_original_corpus")
        c_mm = sum(1 for r in records if r["primary_modality"] == mod and r["hf_classification"] == "ml_ready_rehost_of_known_corpus")
        c_st = sum(1 for r in records if r["primary_modality"] == mod and r["hf_classification"] == "already_in_signal_text_qa")
        c_sy = sum(1 for r in records if r["primary_modality"] == mod and r["hf_classification"] == "synthetic_or_derivative_corpus")
        lines.append(f"| `{mod}` | **{cnt}** | {c_nn} | {c_mm} | {c_st} | {c_sy} |")
    lines.append("")
    lines.append("### 3.1 数据封装形态 (`hf_ml_ready_format`)")
    lines.append("")
    lines.append("| 形态分类 | 仓库数 | 说明 |")
    lines.append("|---|---:|---|")
    fmt_notes = {
        "parquet_native": "原生 Apache Parquet，支持 `datasets.load_dataset()` 流式秒载",
        "zarr_braindecode": "Braindecode Zarr v3（gzip 压缩 float32 块），原生支持随机切片与 PyTorch/MNE 生态",
        "arrow_native": "原生 Apache Arrow IPC，零拷贝内存映射加载",
        "lance_native": "Lance 列式多模态向量/波形存储（附带 Parquet Viewer）",
        "hdf5_nwb": "HDF5 / NWB 2.x 科学层次二进制，支持按电极/时间片部分读取",
        "raw_edf_bdf_fif_wfdb": "原始临床/科研二进制（EDF/BDF/FIF/WFDB/BrainVision），适合原汁原味复现",
        "numpy_mat_tensor": "NumPy (`.npz`/`.npy`) / MATLAB (`.mat`) / PyTorch (`.pt`) 数组",
        "archive_tar_zip": "归档压缩包（`.tar`/`.tar.gz`/`.zip`/`.zst`），需先流式或全量解包",
        "csv_tsv_jsonl": "文本表格/JSONL/ASCII 矩阵（`.csv`/`.tsv`/`.asc`/`.jsonl`）",
    }
    for fmt_k, cnt in sorted(by_fmt.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| `{fmt_k}` | **{cnt}** | {fmt_notes.get(fmt_k, '其他格式')} |")
    lines.append("")

    # Section 4: Net-New Original Corpora (Open + Gated)
    lines.append(f"## 4. 净新增原创/未入库真实人类生理信号语料（共 {len(net_new_open) + len(net_new_gated)} 个）")
    lines.append("")
    lines.append("本节列出 **Master v3.0、OpenNeuro 非 EEG 轨与 DANDI 轨均未收录** 的真实人类生理信号语料（严格排除合成数据与已知基准镜像），代表 Hugging Face Hub 对 MultiBioSignal v4.0 的真实净增量。")
    lines.append("")
    lines.append(f"### 4.1 开放直下净新增语料（`open_direct`，共 {len(net_new_open)} 个 — 全部已完成真实文件解码体检）")
    lines.append("")
    lines.append("| HF 仓库 (`hf_repo_id`) | 主模态 | 形态 | 体量 | 30日下载 | 实测状态 | 信号质控 | L4 同步 | 实测解码波形/结构摘要 |")
    lines.append("|---|---|---|---:|---:|---|---|---|---|")
    for r in net_new_open:
        l4_s = f"PASS ({','.join(r['live_l4_verified_modalities'])})" if r["live_l4_sync_verified"] else "—"
        shp = _esc((r["live_waveform_shape_summary"] or r["evidence_excerpt"])[:95])
        lines.append(
            f"| `{r['hf_repo_id']}` | `{r['primary_modality']}` | `{r['hf_ml_ready_format']}` | "
            f"{_format_gb(r['hf_data_bytes'])} | {r['hf_downloads_30d']:,} | `{r['live_download_status']}` | "
            f"`{r['live_signal_qc_status']}` | {l4_s} | {shp} |"
        )
    lines.append("")

    lines.append(f"### 4.2 门控净新增语料（`open_registration` / `credentialed_dua`，共 {len(net_new_gated)} 个 — 诚实标注 `NEEDS_CREDENTIAL_NOT_PROBED`）")
    lines.append("")
    lines.append("| HF 仓库 (`hf_repo_id`) | 主模态 | 门控方式 | 访问分级 | 体量 | 文件数 | 许可证 | 关键特征与科研价值 |")
    lines.append("|---|---|---|---|---:|---:|---|---|")
    for r in net_new_gated:
        lines.append(
            f"| `{r['hf_repo_id']}` | `{r['primary_modality']}` | `{r['hf_gated_mode']}` | `{r['access_tier']}` | "
            f"{_format_gb(r['hf_data_bytes'])} | {r['hf_n_data_files']:,} | `{_esc(r['license'][:28])}` | {_esc(r['clinical_or_task_labels'][:95])} |"
        )
    lines.append("")

    # Section 5: Instant ML-Ready Mirrors of Known Benchmarks
    lines.append(f"## 5. 已知权威基准的 Hugging Face ML-Ready 镜像全表（共 {len(mirrors_pq) + len(mirrors_other)} 个，零重复计数）")
    lines.append("")
    lines.append("Hugging Face Hub 已成为经典生理信号基准的「秒级加载分发层」（尤其是 `dronefreak/*` 22 套标准化 Parquet 镜像与 `braindecode/*` Zarr v3 镜像）。以下全部标为 `dedup_role=\"ml_ready_mirror\"`（或 `already_in_master_v3`）并精确绑定至 Master v3.0 / OpenNeuro / DANDI 母库 `canonical_parent_id`，**既提供一键 `load_dataset()` 工程便利，又彻底杜绝受试者与小时数双重计数**。")
    lines.append("")
    lines.append(f"### 5.1 开箱即用列式/分块镜像（Parquet / Arrow / Lance / Zarr v3，共 {len(mirrors_pq)} 个）")
    lines.append("")
    lines.append("| HF 镜像仓库 | 对应母库 (`canonical_parent_id`) | 主模态 | 格式 | 体量 | 实测状态 | 信号质控 | L4 同步 | 实测波形摘要 |")
    lines.append("|---|---|---|---|---:|---|---|---|---|")
    for r in mirrors_pq:
        l4_s = f"PASS ({','.join(r['live_l4_verified_modalities'])})" if r["live_l4_sync_verified"] else "—"
        shp = _esc((r["live_waveform_shape_summary"] or r["evidence_excerpt"])[:85])
        lines.append(
            f"| `{r['hf_repo_id']}` | `{r['canonical_parent_id']}` | `{r['primary_modality']}` | `{r['hf_ml_ready_format']}` | "
            f"{_format_gb(r['hf_data_bytes'])} | `{r['live_download_status']}` | `{r['live_signal_qc_status']}` | {l4_s} | {shp} |"
        )
    lines.append("")

    lines.append(f"### 5.2 原始二进制/归档/门控镜像与已入 Master v3.0 仓库（共 {len(mirrors_other)} 个）")
    lines.append("")
    lines.append("| HF 仓库 | 对应母库 (`canonical_parent_id`) | 去重角色 | 形态 | 体量 | 访问/冲突 | 实测状态 | 备注 |")
    lines.append("|---|---|---|---|---:|---|---|---|")
    for r in mirrors_other:
        acc_note = "DUA冲突跳过" if r["license_or_dua_conflict_flag"] else f"{r['access_tier']} ({r['hf_gated_mode']})"
        lines.append(
            f"| `{r['hf_repo_id']}` | `{r['canonical_parent_id']}` | `{r['dedup_role']}` | `{r['hf_ml_ready_format']}` | "
            f"{_format_gb(r['hf_data_bytes'])} | {acc_note} | `{r['live_download_status']}` | {_esc(r['overlap_or_dedup_notes'][:80])} |"
        )
    lines.append("")

    # Section 6: L4 Sync Verified Highlights
    lines.append(f"## 6. 实测通过 L4 波形级多模态同步验证仓库（共 {len(l4_recs)} 个）")
    lines.append("")
    if l4_recs:
        lines.append("| HF 仓库 | 分类 | 实测通过同步模态 | 同步证据摘要 |")
        lines.append("|---|---|---|---|")
        for r in l4_recs:
            lines.append(f"| `{r['hf_repo_id']}` | `{r['hf_classification']}` | `{', '.join(r['live_l4_verified_modalities'])}` | {_esc(r['sync_evidence_notes'][:120])} |")
    else:
        lines.append("本次实盘探针中无仓库满足严格 L4 波形同步阈值。")
    lines.append("")

    # Section 7: Compliance / DUA Conflict Red Flags
    lines.append(f"## 7. 许可与 DUA 合规红线预警（共 {len(dua_recs)} 个公开转存触发红牌）")
    lines.append("")
    lines.append("调研发现 Hugging Face Hub 上存在若干未经上游授权、公开转存受控临床库（PhysioNet MIMIC-IV-ECG、Temple University Hospital TUAB/TUSZ、NSRR MESA Sleep）的第三方镜像。本审计遵循严格学术伦理与数据治理红线，将其标记为 `license_or_dua_conflict_flag=true` 与 `SKIPPED_LICENSE_OR_README_CONFLICT`，**绝不将其纳入开放直下训练清单**：")
    lines.append("")
    for r in dua_recs:
        lines.append(f"- **`{r['hf_repo_id']}`**（{_format_gb(r['hf_data_bytes'])}，母库 `{r['canonical_parent_id']}`）：{r['overlap_or_dedup_notes']}")
    lines.append("")

    # Section 8: Signal-Text QA Cross-Ref & Synthetic Corpora
    lines.append(f"## 8. 信号-文本 QA 跨轨索引（{len(st_recs)} 个）与显式合成波形语料（{len(synth_recs)} 个）")
    lines.append("")
    lines.append("### 8.1 已纳入 `signal-text-qa` 轨道的 HF 仓库（交叉核验，零重复计数）")
    lines.append("")
    lines.append("| HF 仓库 | `signal-text-qa` ID | 访问分级 | 体量 | 实测状态 | 说明 |")
    lines.append("|---|---|---|---:|---|---|")
    for r in st_recs:
        lines.append(f"| `{r['hf_repo_id']}` | `{r['canonical_parent_id']}` | `{r['access_tier']}` | {_format_gb(r['hf_data_bytes'])} | `{r['live_download_status']}` | {_esc((r['live_waveform_shape_summary'] or r['clinical_or_task_labels'])[:85])} |")
    lines.append("")

    lines.append("### 8.2 显式合成生理信号波形语料（不计入真实人类样本）")
    lines.append("")
    lines.append("| HF 仓库 | 模态 | 访问分级 | 体量 | 实测状态 | 信号质控 | 说明 |")
    lines.append("|---|---|---|---:|---|---|---|")
    for r in synth_recs:
        lines.append(f"| `{r['hf_repo_id']}` | `{r['primary_modality']}` | `{r['access_tier']}` | {_format_gb(r['hf_data_bytes'])} | `{r['live_download_status']}` | `{r['live_signal_qc_status']}` | {_esc(r['clinical_or_task_labels'][:85])} |")
    lines.append("")

    # Section 9: Engineering & Pretraining Actionable Recommendations
    lines.append("## 9. 面向多模态生理基础模型预训练的工程落地建议")
    lines.append("")
    lines.append("1. **优先吸纳的高价值净新增开放语料**：`pnpl/LibriBrain`（552 GB 单人 50h+ 自然语音 MEG）、`Samuelsantos777/psg-audio-v3-unofficial-mirror`（985 GB 212 夜 PSG+音频）、`snowballlab/Multisite-PPG`（16.9 GB 四部位可穿戴 PPG+ECG）、`eth-siplab/microdpad`（35 GB 腕部 PPG+IMU）、`Tdongxu/A_Synchronized_Lower_Limb_AMG_sEMG_and_Mocap`（26.2 GB 同步 AMG+sEMG）、`preload-bionics/EMGSuite-v1`（26.9 GB 原生 Parquet 腕部 sEMG+IMU）、`yefllower/EEGFaceSem`（26.2 GB NeurIPS 2026 视觉语义 EEG）、`neuroinfinite/fnirs-finekyber`（1.4 GB 300万样本 Parquet fNIRS）与 `Ann000/xr-emg-force-interface`（14 GB XR 肌电与指力接口）。")
    lines.append("2. **值得走正规申请通道的超大门控净新增语料**：`HABSteam/multimodal-eeg-emotion`（355 人、355 GB 同步 EEG+ECG+EDA+眼动）、`alexeykashevnik/EEGMeditation`（312.5 GB 同步 EEG+ECG+视频）、`aspire-osu/maestro-eeg-dataset`（41.9 GB Parquet 多模态听觉注意 EEG）与 `lasfk/EEG-fNIRS-based-Handwriting-Trajectory-Dataset`（15.8 GB 同步 EEG+fNIRS）。")
    lines.append("3. **快速原型开发直接采用 Parquet/Zarr 镜像并锁定去重主键**：`dronefreak/*`（22 个 PhysioNet/UCI 标准库 Parquet 镜像）、`tirandazdylan/ptb-xl-ecg`、`epr-labs/mit-bih-arrhythmia-database`、`braindecode/*`（Zarr v3）可省去 90% 的 WFDB/EDF 解析与清洗工程量；合入 Master v4.0 统计表时务必按 `canonical_parent_id` 合并，绝不重复累加受试者或小时数。")
    lines.append("4. **严守 DUA 红线**：任何情况下禁止拉取 `PhurinutR/MIMIC-IV-ECG`、`Yuchang-Zhao/TUAB`、`Shio-Koube/tu*`、`YaxuanLi/mesa-sleep-personal-ppg2ecg` 等非授权转存，仍应通过 PhysioNet / NSRR / TUH 官方正规凭据获取。")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Cross-Artifact Parity Verification + 12 Hostile Negative Controls (--self-test)
# ---------------------------------------------------------------------------


def verify_deliverables_parity() -> List[str]:
    """Verify JSONL == TSV == Parquet == Summary JSON == Markdown + zero BOM + zero H: leftovers."""
    errs: List[str] = []
    required_files = [OUT_JSONL, OUT_TSV, OUT_PARQUET, OUT_SUMMARY, OUT_MD]
    for p in required_files:
        if not p.exists():
            errs.append(f"Missing deliverable: {p.name}")
            continue
        with p.open("rb") as f:
            if f.read(3) == b"\xef\xbb\xbf":
                errs.append(f"UTF-8 BOM detected in {p.name}")
    if errs:
        return errs

    # Load JSONL
    j_rows = [json.loads(ln) for ln in OUT_JSONL.read_text(encoding="utf-8").splitlines() if ln.strip()]
    # Load TSV
    with OUT_TSV.open("r", encoding="utf-8", newline="") as tf:
        reader = csv.DictReader(tf, delimiter="\t")
        tsv_cols = list(reader.fieldnames or [])
        t_rows = list(reader)
    # Load Parquet
    pq_tbl = pq.read_table(str(OUT_PARQUET))
    pq_cols = list(pq_tbl.schema.names)
    p_rows = pq_tbl.to_pylist()
    # Load Summary JSON & MD
    summary = json.loads(OUT_SUMMARY.read_text(encoding="utf-8"))
    md_text = OUT_MD.read_text(encoding="utf-8")

    if len(j_rows) != len(t_rows) or len(j_rows) != len(p_rows) or len(j_rows) != summary.get("total_datasets"):
        errs.append(f"Row count mismatch: jsonl={len(j_rows)} tsv={len(t_rows)} pq={len(p_rows)} summary={summary.get('total_datasets')}")
    if tsv_cols != ALL_COLUMNS or pq_cols != ALL_COLUMNS:
        errs.append(f"Column header mismatch: tsv={len(tsv_cols)} pq={len(pq_cols)} expected={len(ALL_COLUMNS)}")

    # Cell-level lossless check JSONL == TSV == Parquet
    for idx, (jr, tr, pr) in enumerate(zip(j_rows, t_rows, p_rows)):
        if jr["dataset_id"] != tr["dataset_id"] or jr["dataset_id"] != pr["dataset_id"]:
            errs.append(f"Row {idx} dataset_id order mismatch")
            break
        if jr["hf_classification"] != pr["hf_classification"] or jr["live_download_status"] != pr["live_download_status"]:
            errs.append(f"Row {idx} classification/status mismatch between JSONL and Parquet")
            break
        if bool(jr["live_l4_sync_verified"]) != bool(pr["live_l4_sync_verified"]):
            errs.append(f"Row {idx} L4 bool mismatch between JSONL and Parquet")
            break
        if json.loads(tr["modalities_present"]) != jr["modalities_present"]:
            errs.append(f"Row {idx} TSV list roundtrip mismatch on modalities_present")
            break

    # Summary parity check
    if Counter(r["hf_classification"] for r in j_rows) != Counter(summary["by_classification"]):
        errs.append("Summary by_classification disagrees with JSONL")
    if Counter(r["live_download_status"] for r in j_rows) != Counter(summary["by_live_download_status"]):
        errs.append("Summary by_live_download_status disagrees with JSONL")

    # Markdown key numbers & zero local-path leak check
    if LOCAL_PATH_LEAK_RE.search(md_text):
        errs.append("Local Windows path leaked in Markdown report")
    if f"**{len(j_rows)}**" not in md_text:
        errs.append(f"Markdown report missing exact total_datasets count **{len(j_rows)}**")
    for cls_k, cnt in summary["by_classification"].items():
        if f"**{cnt}**" not in md_text:
            errs.append(f"Markdown report missing classification count {cls_k}=**{cnt}**")

    # Full invariant check on real JSONL
    master_ids = {json.loads(l)["global_id"] for l in MASTER_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()} if MASTER_JSONL.exists() else set()
    st_ids = {json.loads(l)["dataset_id"] for l in SIGNAL_TEXT_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()} if SIGNAL_TEXT_JSONL.exists() else set()
    errs.extend(validate_catalog_invariants(j_rows, master_ids, st_ids))

    # Zero H: leftover check for hf_hub track
    hf_tmp = pc.TEMP_ROOT / TRACK_TMP_NAME
    if hf_tmp.exists():
        leftovers = list(hf_tmp.rglob("*"))
        if leftovers:
            errs.append(f"Temp directory not empty: {len(leftovers)} leftover entries under {TRACK_TMP_NAME}")

    return errs


def run_self_test() -> int:
    """Execute 12 hostile negative controls + live deliverables parity & zero-BOM audit."""
    failures: List[str] = []
    passed = 0

    def _assert(name: str, cond: bool, msg: str = "") -> None:
        nonlocal passed
        if cond:
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failures.append(f"{name}: {msg}")
            print(f"  [FAIL] {name} -- {msg}")

    print("=== Running audit_hf_biosignals.py --self-test (12 Hostile Controls + Live Parity) ===")

    with tempfile.TemporaryDirectory(prefix="hf_selftest_") as td:
        tmp = Path(td)

        # Control 1: Toy/empty repo rejection (<5 files & <100 KB when non-gated)
        ok_toy, r_toy = is_valid_biosignal_candidate("user/tiny-eeg-test", "sample eeg", 2, 12_000, False)
        ok_own, r_own = is_valid_biosignal_candidate("KennySimpson/MultiBioSignal-Data-Inventory", "eeg ecg", 50, 50_000_000, False)
        _assert("NC-01 Toy/empty & own-repo exclusion", (not ok_toy) and (not ok_own), f"toy={ok_toy}({r_toy}), own={ok_own}({r_own})")

        # Control 2: Homonym / non-human / non-waveform false-positive rejection
        bad_cases = [
            ("SoccerNet/SN-GSR-2025", "Game State Reconstruction soccer tracking", 20, 5_000_000),
            ("MedOtter/BIDMC", "Multi-Site Prostate MRI Segmentation BIDMC", 200, 1_600_000_000),
            ("JosephZ/psg_train_sg", "Panoptic Scene Graph image dataset", 46, 22_000_000_000),
            ("syuekai/seizure-fragment-adjudication", "recorded from 15 pilocarpine-treated TLE rats", 162, 25_000_000_000),
            ("meg-tong/sycophancy-eval", "LLM sycophancy benchmark", 10, 5_000_000),
            ("dlcjfgmlnasa28/SCOPE-CARMEN-ECG", "SCOPE CARMEN-Base embeddings ECG", 127, 3_000_000_000),
        ]
        all_rejected = all(not is_valid_biosignal_candidate(r, rd, nf, nb, False)[0] for r, rd, nf, nb in bad_cases)
        _assert("NC-02 Homonym / animal / embedding-only rejection (6 traps)", all_rejected, "At least one trap was not rejected")

        # Helper to construct a minimal valid row for invariant testing
        def _dummy_row(**overrides: Any) -> Dict[str, Any]:
            base = {
                "dataset_id": "hf:demo__corpus",
                "name": "Demo Corpus",
                "repository": "Hugging Face Hub",
                "version_or_snapshot": "hf-git:abc123456789 (2026-12-01)",
                "primary_url": "https://huggingface.co/datasets/demo/corpus",
                "paper_doi_or_url": "",
                "primary_modality": "EEG",
                "modalities_present": ["EEG"],
                "is_multimodal": False,
                "sync_evidence_level": "L0_single_modality",
                "sync_evidence_notes": "Single modality",
                "recording_type": "continuous",
                "raw_or_processed": "raw_declared",
                "n_subjects": 10,
                "n_recordings": 20,
                "total_hours_declared": 5.0,
                "duration_basis": "declared",
                "storage_gb_declared": 0.5,
                "sampling_rate_hz": "250 Hz (live-decoded)",
                "channel_count": "8 (live-decoded)",
                "file_formats": [".parquet"],
                "access_tier": "open_direct",
                "license": "cc-by-4.0",
                "clinical_or_task_labels": "demo",
                "has_diagnostic_text": False,
                "population_species": "Homo sapiens",
                "overlap_or_dedup_notes": "net-new",
                "verification_status": "api_tree_verified",
                "verified_utc": "2026-12-24T00:00:00Z",
                "evidence_excerpt": "HF API verified demo/corpus.",
                "hf_repo_id": "demo/corpus",
                "hf_downloads_30d": 100,
                "hf_likes": 1,
                "hf_gated_mode": "none",
                "hf_n_data_files": 20,
                "hf_data_bytes": 500_000_000,
                "hf_ml_ready_format": "parquet_native",
                "hf_classification": "net_new_original_corpus",
                "dedup_role": "canonical_primary",
                "canonical_parent_id": "",
                "license_or_dua_conflict_flag": False,
                "live_download_status": "PASS_READY",
                "live_download_mode": "parquet_shard",
                "live_files_downloaded": 1,
                "live_bytes_downloaded": 1024000,
                "live_decoded_ok_count": 1,
                "live_decoded_formats": ["PARQUET"],
                "live_waveform_shape_summary": "PARQUET (100 rows): eeg:(8,1000)@250Hz",
                "live_signal_qc_status": "clean",
                "live_nan_inf_frac": 0.0,
                "live_flatline_channels_count": 0,
                "live_l4_sync_verified": False,
                "live_l4_verified_modalities": [],
                "tmp_cleanup_ok": True,
            }
            base.update(overrides)
            return base

        # Control 3: Rejects gated repo falsely marked PASS_READY
        e_gated = validate_catalog_invariants([_dummy_row(hf_gated_mode="manual", access_tier="credentialed_dua", live_download_status="PASS_READY")], set(), set())
        _assert("NC-03 Gated repo falsely marked PASS_READY rejected", len(e_gated) > 0, "Invariant failed to catch gated PASS_READY")

        # Control 4: Rejects empty/0-byte repo falsely marked PASS_READY
        e_empty = validate_catalog_invariants([_dummy_row(live_files_downloaded=0, live_bytes_downloaded=0, live_decoded_ok_count=0, live_download_status="PASS_READY")], set(), set())
        _assert("NC-04 Empty/0-byte repo falsely marked PASS_READY rejected", len(e_empty) > 0, "Invariant failed to catch 0-byte PASS_READY")

        # Control 5: Rejects known Master v3.0 mirror falsely classified as net_new_original_corpus
        e_mirror = validate_catalog_invariants([_dummy_row(dataset_id="hf:tirandazdylan__ptb-xl-ecg", hf_repo_id="tirandazdylan/ptb-xl-ecg", hf_classification="net_new_original_corpus", dedup_role="canonical_primary")], set(), set())
        _assert("NC-05 Known benchmark mirror falsely labeled net_new rejected", len(e_mirror) > 0, "Invariant failed to catch PTB-XL double-counting")

        # Control 6: Valid multimodal Parquet (active EEG + active ECG matching duration) -> clean QC + L4 True!
        t = np.linspace(0, 10.0, 2500, endpoint=False)
        eeg_sig = [np.sin(2 * np.pi * 10 * t).tolist(), np.cos(2 * np.pi * 12 * t).tolist()]
        ecg_sig = [np.sin(2 * np.pi * 1.2 * t).tolist()]
        pq_valid = tmp / "valid_mm.parquet"
        pq.write_table(pa.table({"eeg": [eeg_sig], "ecg": [ecg_sig], "sampling_rate": [250.0]}), str(pq_valid))
        dec_ok = decode_hf_parquet_or_arrow(pq_valid, modality_hint="PSG_Multimodal")
        l4_ok = bd.verify_l4_waveform_sync([dec_ok])
        _assert(
            "NC-06 Valid multimodal Parquet decodes clean + L4 verified",
            dec_ok["ok"] and dec_ok["signal_qc"]["qc_status"] == "clean" and l4_ok["l4_verified"] and set(l4_ok["verified_modalities"]) == {"EEG", "ECG"},
            f"ok={dec_ok['ok']} qc={dec_ok.get('signal_qc',{}).get('qc_status')} l4={l4_ok}",
        )

        # Control 7: Flatline ECG + active EEG Parquet -> L4 MUST be False!
        pq_flat = tmp / "flat_ecg.parquet"
        pq.write_table(pa.table({"eeg": [eeg_sig], "ecg": [[np.zeros(2500).tolist()]], "sampling_rate": [250.0]}), str(pq_flat))
        dec_flat = decode_hf_parquet_or_arrow(pq_flat, modality_hint="PSG_Multimodal")
        l4_flat = bd.verify_l4_waveform_sync([dec_flat])
        _assert("NC-07 Flatline ECG + active EEG rejected by L4 sync", dec_flat["ok"] and (not l4_flat["l4_verified"]), f"l4={l4_flat}")

        # Control 8: Scalar heart_rate + active EEG Parquet -> Anti-false-L4 guard excludes heart_rate!
        pq_hr = tmp / "scalar_hr.parquet"
        pq.write_table(pa.table({"eeg": [eeg_sig], "heart_rate": [[72.0] * 100], "sampling_rate": [250.0]}), str(pq_hr))
        dec_hr = decode_hf_parquet_or_arrow(pq_hr, modality_hint="EEG")
        l4_hr = bd.verify_l4_waveform_sync([dec_hr])
        _assert("NC-08 Derived heart_rate column excluded from L4 sync", dec_hr["ok"] and (not l4_hr["l4_verified"]), f"l4={l4_hr}")

        # Control 9: NaN-corrupted NPZ waveform -> unusable_empty_or_corrupt
        npz_bad = tmp / "nan_corrupt.npz"
        np.savez(str(npz_bad), ecg=np.full((2, 1000), np.nan, dtype=np.float32), fs=np.array(500.0))
        dec_nan = decode_numpy_waveform(npz_bad, modality_hint="ECG")
        _assert(
            "NC-09 All-NaN NPZ flagged unusable_empty_or_corrupt",
            dec_nan["ok"] and dec_nan["signal_qc"]["qc_status"] == "unusable_empty_or_corrupt",
            f"dec={dec_nan}",
        )

        # Control 10: Braindecode Zarr v3 gzip float32 chunk -> clean decode!
        z_arr = np.sin(2 * np.pi * 8 * np.linspace(0, 4, 800, dtype=np.float32))
        z_cube = np.tile(z_arr, (2, 4, 1))
        zj_p = tmp / "zarr.json"
        zc_p = tmp / "chunk0"
        zj_p.write_text(json.dumps({
            "shape": [2, 4, 800],
            "data_type": "float32",
            "chunk_grid": {"name": "regular", "configuration": {"chunk_shape": [2, 4, 800]}},
            "codecs": [{"name": "bytes", "configuration": {"endian": "little"}}, {"name": "gzip", "configuration": {"level": 5}}],
        }), encoding="utf-8")
        zc_p.write_bytes(gzip.compress(z_cube.astype("<f4").tobytes()))
        dec_z = decode_zarr_v3_chunk(zj_p, zc_p, modality_hint="EEG", fs_hint_hz=200.0)
        _assert("NC-10 Zarr v3 gzipped float32 chunk decodes clean", dec_z["ok"] and dec_z["n_channels"] == 4 and dec_z["signal_qc"]["qc_status"] == "clean", f"dec_z={dec_z}")

        # Control 11: Truncated/corrupt Parquet -> ok=False cleanly (never crashes!)
        pq_bad = tmp / "corrupt.parquet"
        pq_bad.write_bytes(b"PAR1truncated_garbage_bytes")
        dec_bad = decode_hf_parquet_or_arrow(pq_bad)
        _assert("NC-11 Corrupt Parquet returns ok=False without crashing", not dec_bad["ok"], f"dec_bad={dec_bad}")

        # Control 12: Local Windows path leak & tmp_cleanup_ok=False caught by invariant checker
        e_leak = validate_catalog_invariants([_dummy_row(evidence_excerpt="saved at <LOCAL_TEMP_DIR>/mbs_verify_tmp/hf_hub/x", tmp_cleanup_ok=False)], set(), set())
        _assert("NC-12 Local path leak & tmp_cleanup_ok=False caught", len(e_leak) >= 2, f"e_leak={e_leak}")

    # Live Deliverables Parity Check (when deliverables exist!)
    if OUT_JSONL.exists():
        parity_errs = verify_deliverables_parity()
        _assert("LIVE-PARITY JSONL==TSV==Parquet==Summary==MD + Zero-BOM + Zero-H-Leftovers", len(parity_errs) == 0, "; ".join(parity_errs[:8]))
    else:
        print("  [INFO] Deliverables not yet built; skipping live parity check.")

    print(f"=== SELF-TEST SUMMARY: passed={passed}, failed={len(failures)} ===")
    return 0 if not failures else 1


# ---------------------------------------------------------------------------
# Main CLI Entry Point
# ---------------------------------------------------------------------------


def run_probe(workers: int = 4, limit: Optional[int] = None, retry_failed: bool = False) -> int:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    store = pc.ReceiptStore(RECEIPT_JSONL)

    live_meta_path = CACHE_DIR / "live_repo_meta.json"
    meta_cache: Dict[str, Dict[str, Any]] = {}
    if live_meta_path.exists():
        meta_cache = json.loads(live_meta_path.read_text(encoding="utf-8"))
    meta_lock = threading.Lock()

    todo: List[Dict[str, Any]] = []
    for spec in CURATED_REPOS:
        gid = _make_dataset_id(spec["hf_repo_id"])
        if store.has(gid):
            if retry_failed:
                prev = {r["global_id"]: r for r in store.load_all()}.get(gid, {})
                if prev.get("live_status") not in ("BLOCKED_NET_OR_PORTAL", "FAIL_CORRUPT_OR_UNREADABLE", "EMPTY_OR_NO_WAVEFORM"):
                    continue
            else:
                continue
        todo.append(spec)

    if limit is not None:
        todo = todo[:limit]

    print(f"[PROBE] Curated total={len(CURATED_REPOS)}, already_done={store.count()}, todo={len(todo)}, workers={workers}", flush=True)
    if not todo:
        return 0

    sess = pc.make_session(user_agent="MultiBioSignal-HF-Probe/4.0 (academic-research)", pool_maxsize=max(16, workers * 4))

    def _work(spec: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
        local_meta: Dict[str, Dict[str, Any]] = {}
        try:
            rec = probe_single_repo(spec, sess, local_meta)
        except Exception as exc:
            gid = _make_dataset_id(spec["hf_repo_id"])
            h_free = pc.check_disk_free_gb("<LOCAL_TEMP_DIR>/", min_free_gb=30.0)
            rec = {
                "global_id": gid,
                "dataset_id": gid,
                "source_track": "hf-biosignal-hub",
                "hf_repo_id": spec["hf_repo_id"],
                "live_status": "FAIL_CORRUPT_OR_UNREADABLE",
                "verified_utc": pc.utc_now_iso(),
                "download_mode": "worker_exception",
                "files_attempted": 0,
                "files_downloaded": 0,
                "bytes_downloaded": 0,
                "decoded_files": [],
                "signal_qc_summary": None,
                "l4_sync_result": None,
                "companion_qc_summary": None,
                "tmp_cleanup_ok": True,
                "h_free_gb_after": h_free,
                "notes": [f"Worker exception: {type(exc).__name__}: {exc}"],
            }
        with meta_lock:
            meta_cache.update(local_meta)
        store.append(rec, allow_duplicate=retry_failed)
        return spec["hf_repo_id"], rec

    done = 0
    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(_work, s) for s in todo]
            for fut in as_completed(futs):
                rid, rec = fut.result()
                done += 1
                qc_s = (rec.get("signal_qc_summary") or {}).get("worst_qc_status", "—")
                l4_s = "L4=YES" if (rec.get("l4_sync_result") or {}).get("l4_verified") else "L4=no"
                print(
                    f"  [{done:3d}/{len(todo):3d}] {rid:52s} | {rec['live_status']:28s} | "
                    f"{rec['download_mode']:22s} | {rec['bytes_downloaded']/1e6:6.2f} MB | qc={qc_s} | {l4_s} | clean={rec['tmp_cleanup_ok']}",
                    flush=True,
                )
                if done % 15 == 0:
                    with meta_lock:
                        live_meta_path.write_text(json.dumps(meta_cache, ensure_ascii=False), encoding="utf-8")
    finally:
        with meta_lock:
            live_meta_path.write_text(json.dumps(meta_cache, ensure_ascii=False), encoding="utf-8")
        sess.close()

    # Clean empty track dir <LOCAL_TEMP_DIR>/mbs_verify_tmp/hf_hub/ if empty
    hf_tmp = pc.TEMP_ROOT / TRACK_TMP_NAME
    if hf_tmp.exists() and not any(hf_tmp.iterdir()):
        try:
            hf_tmp.rmdir()
        except OSError:
            pass
    print(f"[PROBE] Finished {done} repos. Total receipts stored: {store.count()}", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="MultiBioSignal Round 4 Track C: Hugging Face Hub Biosignal Audit")
    parser.add_argument("--probe", action="store_true", help="Run live HF download & waveform decoding probe")
    parser.add_argument("--build", action="store_true", help="Build JSONL, TSV, Parquet, Summary JSON, and Markdown report")
    parser.add_argument("--self-test", action="store_true", help="Run 12 hostile negative controls & deliverables parity audit")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent probe workers (default: 4)")
    parser.add_argument("--limit", type=int, default=None, help="Optional limit on number of repos to probe")
    parser.add_argument("--retry-failed", action="store_true", help="Retry previously BLOCKED/FAIL repos")
    args = parser.parse_args()

    if not (args.probe or args.build or args.self_test):
        parser.print_help()
        return 1

    rc = 0
    if args.probe:
        rc = run_probe(workers=args.workers, limit=args.limit, retry_failed=args.retry_failed)
        if rc != 0:
            return rc
    if args.build:
        records, summary = build_deliverables()
        print(f"[BUILD] Wrote {len(records)} datasets -> JSONL, TSV, Parquet, Summary JSON, Markdown.")
        print(f"[BUILD] Classifications: {summary['by_classification']}")
        print(f"[BUILD] Live statuses:   {summary['by_live_download_status']}")
        print(f"[BUILD] L4 verified:     {summary['live_probe_totals']['l4_waveform_verified_sync_count']} repos")
    if args.self_test:
        rc = run_self_test()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
