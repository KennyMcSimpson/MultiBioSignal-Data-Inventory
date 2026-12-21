# -*- coding: utf-8 -*-
"""Reproducible live-verified public PPG dataset inventory builder, validator, and report renderer.

All factual metadata were fetched on 2026-12-21 UTC (2026-12-22 UTC+8) directly from official
primary sources (PhysioNet, Zenodo API, Figshare API, Borealis Dataverse API, HuggingFace API,
UCI ML Repository, GitHub READMEs, Synapse API, VitalDB, and PMC full-text XML).
Raw metadata caches live under ./cache/ for independent auditability. No bulk waveforms were downloaded.
"""
from __future__ import annotations

import argparse
import copy
import csv
import datetime as dt
import io
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

OUT_DIR = Path(__file__).resolve().parent
JSONL_PATH = OUT_DIR / "ppg_datasets.jsonl"
TSV_PATH = OUT_DIR / "ppg_datasets.tsv"
MD_PATH = OUT_DIR / "PPG_公开数据集调研.md"
CACHE_DIR = OUT_DIR / "cache"

VERIFIED_UTC = "2026-12-21T19:10:00Z"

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
NUM_FIELDS = {"n_subjects", "n_recordings", "total_hours_declared", "storage_gb_declared"}

SYNC_LEVELS = {
    "L0_single_modality",
    "L1_same_dataset_unlinked",
    "L2_same_subject_or_session_name",
    "L3_shared_container_or_hardware_clock",
    "L4_waveform_verified_sync",
}
RECORDING_TYPES = {"continuous", "epoched", "mixed", "short_snapshot", "unknown"}
RAW_TYPES = {"raw_declared", "preprocessed_declared", "mixed", "derivative_declared", "unknown"}
ACCESS_TIERS = {"open_direct", "open_registration", "credentialed_dua", "restricted_application"}
VERIFICATION_STATUSES = {"api_tree_verified", "primary_page_verified", "paper_only_needs_portal_check"}

# Separate display/dedup metadata (NOT written as extra columns to JSONL/TSV).
# category: bedside_icu_or_ed | derived_subset | clinical_portable | glycemic_diabetes | wearable_ambulatory | smartphone_rppg_gated
# is_independent_base: True means NOT a derived/annotated subset of another row in this table
# (note: potential partial overlap of VTaC/Challenge2015 with MIMIC-III is explicitly disclosed).
META_ROLES: dict[str, dict[str, Any]] = {
    "physionet_mimic3wdb": {"group": "A_bedside_icu_or_ed", "independent": True, "sensor": "bedside_finger_ear_ppg", "dedup_group": "MIMIC-III parent"},
    "physionet_mimic3wdb_matched": {"group": "A_bedside_icu_or_ed", "independent": False, "sensor": "bedside_finger_ear_ppg", "dedup_group": "subset_of:physionet_mimic3wdb"},
    "physionet_mimic4wdb": {"group": "A_bedside_icu_or_ed", "independent": True, "sensor": "bedside_finger_ear_ppg", "dedup_group": "independent"},
    "physionet_mimicdb": {"group": "A_bedside_icu_or_ed", "independent": True, "sensor": "bedside_finger_ear_ppg", "dedup_group": "independent_legacy_mimic1"},
    "vitaldb": {"group": "A_bedside_icu_or_ed", "independent": True, "sensor": "bedside_or_ppg", "dedup_group": "VitalDB parent (vitaldb.net == PhysioNet vitaldb)"},
    "physionet_mc_med": {"group": "A_bedside_icu_or_ed", "independent": True, "sensor": "bedside_ed_ppg", "dedup_group": "independent"},
    "physionet_mimic_iii_ext_ppg": {"group": "B_derived_subset", "independent": False, "sensor": "bedside_finger_ear_ppg", "dedup_group": "subset_of:physionet_mimic3wdb_matched"},
    "physionet_mimic_iii_ext_ca": {"group": "B_derived_subset", "independent": False, "sensor": "bedside_finger_ear_ppg", "dedup_group": "subset_of:physionet_mimic3wdb_matched"},
    "physionet_vtac": {"group": "A_bedside_icu_or_ed", "independent": True, "sensor": "bedside_icu_ppg", "dedup_group": "potential_partial_overlap:physionet_mimic3wdb"},
    "physionet_challenge_2015": {"group": "A_bedside_icu_or_ed", "independent": True, "sensor": "bedside_icu_ppg", "dedup_group": "potential_partial_overlap:physionet_mimic3wdb"},
    "physionet_bidmc": {"group": "B_derived_subset", "independent": False, "sensor": "bedside_finger_ear_ppg", "dedup_group": "subset_of:physionet_mimic3wdb"},
    "pulsedb": {"group": "B_derived_subset", "independent": False, "sensor": "bedside_icu_or_ppg", "dedup_group": "subset_of:mimic3wdb_matched+vitaldb"},
    "physionet_pulsedb_ext_synthetic": {"group": "B_derived_subset", "independent": False, "sensor": "synthetic_modeled", "dedup_group": "synthetic_derivative_of:pulsedb"},
    "zenodo_mimic_perform": {"group": "B_derived_subset", "independent": False, "sensor": "bedside_finger_ear_ppg", "dedup_group": "subset_of:physionet_mimic3wdb"},
    "uci_cuffless_bp": {"group": "B_derived_subset", "independent": False, "sensor": "bedside_finger_ear_ppg", "dedup_group": "subset_of:physionet_mimic3wdb"},
    "borealis_capnobase_tbme": {"group": "B_derived_subset", "independent": True, "sensor": "bedside_or_ppg", "dedup_group": "independent_capnobase"},
    "borealis_capnobase_long": {"group": "B_derived_subset", "independent": True, "sensor": "bedside_or_ppg", "dedup_group": "independent_capnobase_pediatric"},
    "figshare_ppg_bp": {"group": "C_clinical_portable", "independent": True, "sensor": "clinical_fingertip_ppg", "dedup_group": "independent"},
    "physionet_cardiowave_portable": {"group": "C_clinical_portable", "independent": True, "sensor": "portable_card_ppg", "dedup_group": "independent"},
    "physionet_openox_repo": {"group": "C_clinical_portable", "independent": True, "sensor": "clinical_lab_oximetry_ppg", "dedup_group": "independent"},
    "physionet_pulse_transit_time_ppg": {"group": "C_clinical_portable", "independent": True, "sensor": "multi_site_finger_ppg", "dedup_group": "independent"},
    "physionet_finger_pip": {"group": "C_clinical_portable", "independent": True, "sensor": "clinical_fingertip_ppg", "dedup_group": "independent"},
    "physionet_senssmarttech": {"group": "C_clinical_portable", "independent": True, "sensor": "arterial_multi_site_ppg", "dedup_group": "independent"},
    "physionet_bp_graphene_bioimpedance": {"group": "C_clinical_portable", "independent": True, "sensor": "clinical_fingertip_ppg", "dedup_group": "independent"},
    "physionet_respiratory_oximetry_apnoea": {"group": "C_clinical_portable", "independent": True, "sensor": "neck_reflectance_ppg", "dedup_group": "independent"},
    "physionet_heartcycle": {"group": "C_clinical_portable", "independent": True, "sensor": "clinical_fingertip_ppg", "dedup_group": "independent"},
    "physionet_big_ideas_glycemic": {"group": "D_glycemic_diabetes", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "figshare_physiocgm": {"group": "D_glycemic_diabetes", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "zenodo_stuba_ppg_bgl": {"group": "D_glycemic_diabetes", "independent": True, "sensor": "thumb_multi_lambda_ppg", "dedup_group": "independent"},
    "zenodo_lt_af_wrist_ppg": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_replaces_zenodo_5815074"},
    "zenodo_aurora_bp": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "eth_wildppg": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "multi_site_wearable_ppg", "dedup_group": "independent"},
    "uci_ppg_dalia": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_mirror_zenodo_3902728"},
    "uci_wesad": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "zenodo_galaxyppg": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_consumer_and_e4_ppg", "dedup_group": "independent"},
    "physionet_auricle": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "earable_and_wrist_ppg", "dedup_group": "independent"},
    "physionet_dreamt": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_shared_with_multimodal_psg"},
    "physionet_wearable_stress_exercise": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_mirror_zenodo_13993658"},
    "physionet_wearable_exam_stress": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "physionet_cogwear": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_consumer_and_e4_ppg", "dedup_group": "independent"},
    "physionet_scientisst_move": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_and_finger_ppg", "dedup_group": "independent"},
    "physionet_brain_wearable_monitoring": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "physionet_simultaneous_measurements": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wearable_multi_device_ppg", "dedup_group": "independent"},
    "physionet_wrist_ppg_exercise": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "physionet_in_gauge_en_gage": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "physionet_movers": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wearable_shimmer_ppg", "dedup_group": "independent"},
    "physionet_multimodal_nback_music": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_and_biopac_ppg", "dedup_group": "independent"},
    "physionet_neuro_stress_resilience_hci": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent"},
    "zenodo_ieee_spc_2015": {"group": "E_wearable_ambulatory", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_troika_mirror"},
    "physionet_butppg": {"group": "F_smartphone_rppg_gated", "independent": True, "sensor": "smartphone_camera_ppg", "dedup_group": "independent"},
    "figshare_case": {"group": "F_smartphone_rppg_gated", "independent": True, "sensor": "lab_fingertip_bvp", "dedup_group": "independent"},
    "synapse_deepbeat": {"group": "F_smartphone_rppg_gated", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_gated"},
    "synapse_ummc_simband": {"group": "F_smartphone_rppg_gated", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_gated"},
    "zenodo_k_emocon": {"group": "F_smartphone_rppg_gated", "independent": True, "sensor": "wrist_wearable_ppg", "dedup_group": "independent_gated"},
    "github_mmpd": {"group": "F_smartphone_rppg_gated", "independent": True, "sensor": "smartphone_video_rppg_plus_gt_ppg", "dedup_group": "independent_gated"},
}


def make_records() -> list[dict[str, Any]]:
    """Return 55 live-verified PPG dataset records matching the exact 30-field schema."""
    v = VERIFIED_UTC
    return [
        # --- Group A: Clinical Bedside / ICU / OR / ED Continuous & Alarm Streams ---
        {
            "dataset_id": "physionet_mimic3wdb",
            "name": "MIMIC-III Waveform Database",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0 (published 2020-04-07)",
            "primary_url": "https://physionet.org/content/mimic3wdb/1.0/",
            "paper_doi_or_url": "https://doi.org/10.1038/sdata.2016.35",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "Resp", "Numerics"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "WFDB bedside monitor segments; landing page explicitly warns of up to 500 ms varying inter-waveform delay between ECG and other signals (not sub-ms hardware sync).",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 30000,
            "n_recordings": 67830,
            "total_hours_declared": 3000000.0,
            "duration_basis": "Landing page declares '67,830 record sets for approximately 30,000 ICU patients' and 'over three million hours of waveform data'; live RECORDS-waveforms contains 66,505 entries.",
            "storage_gb_declared": 6700.0,
            "sampling_rate_hz": "125 Hz (8/10/12-bit; ECG decimated peak-picked from 500 Hz with 2-14 ms jitter)",
            "channel_count": "up to 8 simultaneous waveforms",
            "file_formats": ["WFDB (.hea/.dat)"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Open Database License v1.0 (ODbL v1.0)",
            "clinical_or_task_labels": ["ICU bedside vitals", "adult & neonatal ICU", "no direct EHR linkage in unmatched subset"],
            "has_diagnostic_text": False,
            "population_species": "human (adult & neonatal ICU)",
            "overlap_or_dedup_notes": "PARENT SUPERSET: subsumes mimic3wdb-matched (22,317 records), MIMIC-II WDB v3.2 (numbered 3000003-3999988), MIMIC-III-Ext-PPG, MIMIC-III-Ext-CA, BIDMC, MIMIC PERform, UCI Cuff-Less BP, and MIMIC half of PulseDB. Never sum together.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "The MIMIC-III Waveform Database contains 67,830 record sets for approximately 30,000 ICU patients... over three million hours of waveform data... Total uncompressed size: 6.7 TB... digitized at 125 Hz... delay of up to 500ms between any of the other waveforms.",
        },
        {
            "dataset_id": "physionet_mimic3wdb_matched",
            "name": "MIMIC-III Waveform Database Matched Subset",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0 (published 2020-04-07)",
            "primary_url": "https://physionet.org/content/mimic3wdb-matched/1.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/c2294b",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "Resp", "Numerics"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "WFDB multi-segment bedside monitor records matched by subject_ID to MIMIC-III Clinical Database v1.4; inherits MIMIC-III up-to-500 ms inter-channel lag caveat.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 10282,
            "n_recordings": 22317,
            "total_hours_declared": None,
            "duration_basis": "not_reported explicitly on landing page (example record p044083 ~45 h; total hours not summed without downloading headers).",
            "storage_gb_declared": 2400.0,
            "sampling_rate_hz": "125 Hz",
            "channel_count": "variable (typical 3-8 channels)",
            "file_formats": ["WFDB (.hea/.dat)"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Open Database License v1.0 (ODbL v1.0)",
            "clinical_or_task_labels": ["ICU waveforms", "linkable to MIMIC-III Clinical EHR v1.4 (credentialed separately: ICD-9, labs, notes, mortality)"],
            "has_diagnostic_text": False,
            "population_species": "human (adult & neonatal ICU)",
            "overlap_or_dedup_notes": "STRICT SUBSET of physionet_mimic3wdb (and superset of MIMIC-II Matched). Source for MIMIC-III-Ext-PPG, MIMIC-III-Ext-CA, and MIMIC portion of PulseDB. Waveforms are open_direct; clinical text/labs in MIMIC-III Clinical require separate credentialed_dua.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "contains 22,317 waveform records, and 22,247 numerics records, for 10,282 distinct ICU patients... Total uncompressed size: 2.4 TB... live RECORDS-waveforms: 22,317 lines.",
        },
        {
            "dataset_id": "physionet_mimic4wdb",
            "name": "MIMIC-IV Waveform Database",
            "repository": "PhysioNet",
            "version_or_snapshot": "0.1.0 (technical preview, published 2022-07-10)",
            "primary_url": "https://physionet.org/content/mimic4wdb/0.1.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/a2mw-f949",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "NIBP", "Resp", "Numerics"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "WFDB FLAC-compressed bedside ICU waveforms + paired numerics CSV (csv.gz) linked via subject_id/hadm_id to MIMIC-IV.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 198,
            "n_recordings": 200,
            "total_hours_declared": None,
            "duration_basis": "not_reported explicitly on landing page (v0.1.0 technical preview; upcoming ~10,000-record v1.0.0 not yet released on live page).",
            "storage_gb_declared": 12.8,
            "sampling_rate_hz": None,
            "channel_count": "variable per ICU bedside monitor",
            "file_formats": ["WFDB (FLAC-compressed .hea/.dat)", "CSV.gz (numerics)"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Open Database License v1.0 (ODbL v1.0)",
            "clinical_or_task_labels": ["ICU bedside vitals", "linkable to MIMIC-IV Clinical EHR (credentialed separately)"],
            "has_diagnostic_text": False,
            "population_species": "human (adult ICU)",
            "overlap_or_dedup_notes": "Independent ICU cohort preview (200 records / 198 pts; live RECORDS=198 patient dirs) separate from MIMIC-III v1.0. Do not cite planned 10,000 records as released.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "Version 0.1.0 is the first public release... contains just 200 records from 198 patients... Total uncompressed size: 12.8 GB... live RECORDS: 198 patient dirs.",
        },
        {
            "dataset_id": "physionet_mimicdb",
            "name": "MIMIC Database (MIMIC-I legacy)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2000-03-15)",
            "primary_url": "https://physionet.org/content/mimicdb/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/C2JS34",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "Resp", "Numerics"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Legacy bedside ICU monitor WFDB records segmented into gapless 10-min files; ECG at 500 Hz 12-bit (superior to MIMIC-II peak-picked 125 Hz).",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 90,
            "n_recordings": 72,
            "total_hours_declared": 2880.0,
            "duration_basis": "Landing page states '72 complete records... average about 40 hours each' (72*40=2,880 h) and 'nearly 200 patient-days' including 121 numerics records from over 90 ICU patients.",
            "storage_gb_declared": 23.5,
            "sampling_rate_hz": "ECG 500 Hz (12-bit); other signals bedside rate",
            "channel_count": "multi-channel bedside monitor",
            "file_formats": ["WFDB (.hea/.dat)"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["ICU bedside vitals", "heart rate", "blood pressure", "respiration", "SpO2"],
            "has_diagnostic_text": False,
            "population_species": "human (adult ICU)",
            "overlap_or_dedup_notes": "Legacy MIMIC-I (distinct from MIMIC-II/III numbered 30-39). Live RECORDS=72 patient dirs.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "contains 72 complete records together with periodic measurements ('numerics') for all 121 records of MIMIC, including multiple recordings of some of the 90 subjects... average about 40 hours each... Total uncompressed size: 23.5 GB.",
        },
        {
            "dataset_id": "vitaldb",
            "name": "VitalDB (High-Fidelity Multi-Parameter Vital Signs Database)",
            "repository": "VitalDB.net / PhysioNet",
            "version_or_snapshot": "1.0.0 (PhysioNet 2022-09-21; vitaldb.net ongoing)",
            "primary_url": "https://physionet.org/content/vitaldb/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-022-01411-5",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "BIS_EEG", "EMG_power", "Capnography", "Labs", "DrugInfusion"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Vital Recorder v1.7.4 records time-synchronized tracks from up to 11 OR devices (Tram-Rac 4A 500 Hz, BIS Vista 128 Hz EEG1/EEG2, Solar 8000M, Primus, Orchestra) into one .vital case file.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 6388,
            "n_recordings": 6388,
            "total_hours_declared": 15970.0,
            "duration_basis": "Approximate lower/central estimate from vitaldb.net median anesthesia duration 150 min (2.5 h, IQR 90-240 min) x 6,388 cases = 15,970 h (exact total sum not declared on landing page).",
            "storage_gb_declared": 95.4,
            "sampling_rate_hz": "500 Hz (waveforms: ECG/PPG/ABP); 128 Hz (BIS EEG); 1-7 s (numerics)",
            "channel_count": "16-136 tracks/case (mean 87; up to 12 waveform + 184 numeric)",
            "file_formats": ["vital (binary)", "CSV.gz (vitaldb.net)", "CSV (clinical/labs)"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "clinical_or_task_labels": ["non-cardiac surgery", "anesthesia drugs", "EMR lab results incl. glucose/Hb/lactate/ABG/SaO2", "BIS depth of anesthesia"],
            "has_diagnostic_text": False,
            "population_species": "human (surgical patients, SNUH Korea)",
            "overlap_or_dedup_notes": "PARENT DATASET: PhysioNet vitaldb v1.0.0 and https://vitaldb.net/dataset/ are the same 6,388 cases (do not double-count!). Source for VitalDB half of PulseDB (2,938 subjects), vitaldb-arrhythmia (482 pts), and vitaldb-anesllm.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "6,388 surgical patients composed of intraoperative biosignals and clinical information... 500 Hz for wave data... BIS/EEG1_WAV W/128... Duration of anesthesia (min): 150 (90-240)... Total uncompressed size: 95.4 GB... CC BY 4.0.",
        },
        {
            "dataset_id": "physionet_mc_med",
            "name": "MC-MED (Multimodal Clinical Monitoring in the Emergency Department)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.1 (published 2025-09-25)",
            "primary_url": "https://physionet.org/content/mc-med/1.0.1/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-025-05419-5",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "Resp", "Numerics", "EHR_Labs_Meds", "Radiology_Reports"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Philips IntelliVue bedside monitor waveforms (II, Pleth, Resp) segmented by ED rooming/departure timestamps into WFDB files per CSN; EHR timestamps randomly shifted per MRN preserving season.",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": 70545,
            "n_recordings": 83623,
            "total_hours_declared": None,
            "duration_basis": "Official GitHub README declares 118,385 total adult ED visits (70,545 patients) of which 83,623 visits have physiologic waveforms; total hours not reported publicly.",
            "storage_gb_declared": None,
            "sampling_rate_hz": None,
            "channel_count": "3 waveform types (ECG II, Pleth/PPG, Resp) + 12 numeric vitals",
            "file_formats": ["WFDB (.hea/.dat)", "CSV", "ZIP"],
            "access_tier": "credentialed_dua",
            "license": "PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA)",
            "clinical_or_task_labels": ["ICD-9/10 primary & PMH diagnoses", "labs", "home & ED meds", "chief complaint", "ESI triage", "ED/hospital disposition", "LOS", "radiology impressions"],
            "has_diagnostic_text": True,
            "population_species": "human (adult ED, Stanford Health Care 2020-2022)",
            "overlap_or_dedup_notes": "Independent Stanford ED cohort (distinct from BIDMC/MIMIC and SNUH/VitalDB). Flatline segments >=10 s removed. Free-text radiology impressions in rads.csv (de-identified).",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "118,385 adult ED visits... from 70,545 unique patients... For a subset of 83,623 visits, physiologic waveforms are available (II, Pleth, Resp)... rads.csv... free-text radiology reports... PhysioNet Credentialed Health Data License 1.5.0.",
        },
        {
            "dataset_id": "physionet_vtac",
            "name": "VTaC (Ventricular Tachycardia Alarms from ICU Monitors)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.1 (published 2026-09-14)",
            "primary_url": "https://physionet.org/content/vtac/1.1/",
            "paper_doi_or_url": "https://doi.org/10.13026/jg2e-tf67",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Commercial ICU bedside monitor multi-channel WFDB recordings uniformly resampled to 250 Hz around VT alarm onset (5 min pre + 1 min post).",
            "recording_type": "epoched",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": 2157,
            "n_recordings": 17131,
            "total_hours_declared": 1713.1,
            "duration_basis": "17,131 waveform records x 6 min (0.1 h) = 1,713.1 h in v1.1 waveforms/ folder (5,037 annotated events in annotated_waveforms/ = 503.7 h).",
            "storage_gb_declared": 18.0,
            "sampling_rate_hz": "250 Hz (uniformly resampled)",
            "channel_count": ">=2 ECG leads + >=1 pulsatile (PPG/PLETH and/or ABP)",
            "file_formats": ["WFDB (.hea/.dat)", "CSV"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)",
            "clinical_or_task_labels": ["VT true vs false alarm (1,441 true / 5,037 annotated)", "per-annotator labels", "unlabeled SSL expansion in v1.1"],
            "has_diagnostic_text": False,
            "population_species": "human (ICU, 3 US hospitals)",
            "overlap_or_dedup_notes": "Landing page explicitly notes: distinct from MIMIC-II, 'although some waveform records could potentially overlap with the MIMIC-III Waveform Database'. Live RECORDS=5,037 annotated entries.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "5,037 annotated VT alarm events, among which 1,441 (28.61%) are true alarms... waveforms folder now contains a total of 17,131 waveform records (from 2,157 patients), each corresponding to a 6-minute waveform segment... 250 Hz... Total uncompressed size: 18.0 GB.",
        },
        {
            "dataset_id": "physionet_challenge_2015",
            "name": "PhysioNet/CinC Challenge 2015 (False Arrhythmia Alarms in ICU)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2015-02-15)",
            "primary_url": "https://physionet.org/content/challenge-2015/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/c9fg-a467",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "ICU bedside monitor WFDB records resampled to 250 Hz (12-bit, FIR 0.05-40 Hz + notch) containing 2 ECG leads + PPG and/or ABP.",
            "recording_type": "epoched",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": None,
            "n_recordings": 750,
            "total_hours_declared": 65.62,
            "duration_basis": "750 public training records (50% 5.0 min + 50% 5.5 min = avg 5.25 min) = 65.625 h. 500 private test records remain hidden.",
            "storage_gb_declared": None,
            "sampling_rate_hz": "250 Hz (resampled, bandpass 0.05-40 Hz)",
            "channel_count": "3-4 (2 ECG + PPG and/or ABP)",
            "file_formats": ["WFDB (.hea/.dat)"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["asystole", "extreme bradycardia", "extreme tachycardia", "VT", "VF/VFl", "true vs false alarm"],
            "has_diagnostic_text": False,
            "population_species": "human (ICU, 4 US/EU hospitals)",
            "overlap_or_dedup_notes": "Sourced from 4 hospitals in USA/Europe; potential partial overlap with bedside ICU archives (e.g. MIMIC-III). Live training/RECORDS=750 lines. ZIP download=352.4 MB (uncompressed not displayed).",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "training set contains 750 recordings and the test set contains 500 recordings. The test is unavailable to the public... resampled... to 12 bit, 250 Hz... FIR band pass [0.05 to 40Hz]... two ECG leads... PPG and/or ABP... Download the ZIP file (352.4 MB).",
        },
        # --- Group B: Derived / Cleaned / Curated Subsets (Strict Dedup Flags!) ---
        {
            "dataset_id": "physionet_mimic_iii_ext_ppg",
            "name": "MIMIC-III-Ext-PPG (Cardiorespiratory Benchmark)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.1.0 (published 2026-03-17)",
            "primary_url": "https://physionet.org/content/mimic-iii-ext-ppg/1.1.0/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-026-07335-8",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "Resp"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "30-s WFDB segments extracted directly from MIMIC-III Waveform Matched Subset (inherits up-to-500 ms bedside monitor inter-channel delay caveat).",
            "recording_type": "epoched",
            "raw_or_processed": "derivative_declared",
            "n_subjects": 6189,
            "n_recordings": 6399754,
            "total_hours_declared": 53331.0,
            "duration_basis": "Official Dataset Summary table: Heart Rhythm 6,189 pts / 6,399,754 30-s segments / ~53,331 h (subsets: RR 4,695 pts/46,218 h; HR 5,924 pts/43,227 h; BP 2,391 pts/20,572 h).",
            "storage_gb_declared": None,
            "sampling_rate_hz": "125 Hz",
            "channel_count": "1-4 (PPG + optional ECG II, ABP, RESP)",
            "file_formats": ["WFDB (.hea/.dat)", "CSV"],
            "access_tier": "credentialed_dua",
            "license": "PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA)",
            "clinical_or_task_labels": ["heart rhythm (SR/AF/AFL/heart block/pacing)", "respiratory rate", "heart rate", "SBP/DBP", "SQI vectors"],
            "has_diagnostic_text": False,
            "population_species": "human (adult ICU)",
            "overlap_or_dedup_notes": "DERIVED STRICT SUBSET of physionet_mimic3wdb_matched (and thus physionet_mimic3wdb). DO NOT double-count subjects/hours on top of MIMIC-III! Very useful ready-cleaned benchmark.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "Metric Heart Rhythm RR HR BP | Number of subjects 6,189 4,695 5,924 2,391 | Number of 30s segments 6,399,754 5,546,169 5,187,183 2,468,693 | Total Duration (hours) ~53,331 ~46,218 ~43,227 ~20,572 | 125 Hz.",
        },
        {
            "dataset_id": "physionet_mimic_iii_ext_ca",
            "name": "MIMIC-III-Ext-CA (Cardiac Arrests in PPG)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.1 (published 2026-11-16)",
            "primary_url": "https://physionet.org/content/mimic-iii-ext-ca/1.0.1/",
            "paper_doi_or_url": "https://doi.org/10.22489/CinC.2025.135",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Annotation overlay CSV pointing to MIMIC-III Matched WFDB files + start/end timestamps of cardiac arrest verified against ECG/ABP/notes.",
            "recording_type": "epoched",
            "raw_or_processed": "derivative_declared",
            "n_subjects": 31,
            "n_recordings": 36,
            "total_hours_declared": None,
            "duration_basis": "36 annotated cardiac arrest episodes from 31 patients (waveform files fetched separately from mimic3wdb-matched); total hours not reported.",
            "storage_gb_declared": None,
            "sampling_rate_hz": "125 Hz (in referenced mimic3wdb-matched)",
            "channel_count": "CSV annotation overlay only",
            "file_formats": ["CSV (links to WFDB)"],
            "access_tier": "credentialed_dua",
            "license": "PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA)",
            "clinical_or_task_labels": ["cardiac arrest episodes (OHCA proxy)", "VT/VF/asystole onset"],
            "has_diagnostic_text": False,
            "population_species": "human (ICU)",
            "overlap_or_dedup_notes": "DERIVED ANNOTATION SUBSET of physionet_mimic3wdb_matched + MIMIC-III Clinical. Zero independent new patients/waveforms.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "we compiled 36 annotated cardiac arrest episodes from 31 patients... To be able to view the actual cardiac arrest episodes... acquire the corresponding files from the MIMIC-III Waveform Database Matched Subset.",
        },
        {
            "dataset_id": "physionet_bidmc",
            "name": "BIDMC PPG and Respiration Dataset",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2018-06-20)",
            "primary_url": "https://physionet.org/content/bidmc/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.1109/TBME.2016.2613124",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "Resp", "Numerics"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Extracted from MIMIC-II Matched WFDB bedside monitor recordings at 125 Hz with manual breath annotations aligned to sample indices.",
            "recording_type": "continuous",
            "raw_or_processed": "derivative_declared",
            "n_subjects": 53,
            "n_recordings": 53,
            "total_hours_declared": 7.07,
            "duration_basis": "53 recordings x 8 min = 424 min = 7.067 h (live RECORDS=53 lines).",
            "storage_gb_declared": 0.2077,
            "sampling_rate_hz": "125 Hz (waveforms); 1 Hz (numerics)",
            "channel_count": "3 core waveforms (PPG, ECG II, Imp Resp) + HR/PR/RR/SpO2",
            "file_formats": ["WFDB (.hea/.dat/.breath)", "CSV", "MAT"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["manual breath-by-breath annotations (2 annotators)", "RR", "HR", "PR", "SpO2"],
            "has_diagnostic_text": False,
            "population_species": "human (critically ill ICU)",
            "overlap_or_dedup_notes": "DERIVED STRICT SUBSET of MIMIC-II Matched Waveform Database (now subsumed by physionet_mimic3wdb). DO NOT double-count.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "53 recordings within the dataset, each of 8-minute duration... extracted from the much larger MIMIC II matched waveform Database... sampled at 125 Hz... Total uncompressed size: 207.7 MB.",
        },
        {
            "dataset_id": "pulsedb",
            "name": "PulseDB (v2.0 Cleaned Cuff-Less BP Benchmark)",
            "repository": "GitHub / Box / Google Drive / Kaggle",
            "version_or_snapshot": "v2_0 (paper Frontiers 2023-02-08)",
            "primary_url": "https://github.com/pulselabteam/PulseDB",
            "paper_doi_or_url": "https://doi.org/10.3389/fdgth.2022.1090854",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "10-s aligned ECG/PPG/ABP segments retrieved from MIMIC-III Matched and VitalDB; v2.0 adds raw non-normalized PPG_Record/ECG_Record and absolute sample timestamps T.",
            "recording_type": "epoched",
            "raw_or_processed": "derivative_declared",
            "n_subjects": 5361,
            "n_recordings": 5245454,
            "total_hours_declared": 14570.71,
            "duration_basis": "5,245,454 x 10-second segments = 52,454,540 s = 14,570.71 h (2,423 MIMIC-III + 2,938 VitalDB subjects).",
            "storage_gb_declared": None,
            "sampling_rate_hz": "125 Hz",
            "channel_count": "3 core waveforms (ECG, PPG, ABP) + fiducial points",
            "file_formats": ["MATLAB v7.3 (.mat)"],
            "access_tier": "open_direct",
            "license": "Upstream ODbL v1.0 (MIMIC-III) & CC BY 4.0 (VitalDB); GitHub repo hosts links & scripts",
            "clinical_or_task_labels": ["SBP", "DBP", "demographics (age/gender; height/weight VitalDB only)", "ECG/PPG characteristic points"],
            "has_diagnostic_text": False,
            "population_species": "human (ICU + surgical OR)",
            "overlap_or_dedup_notes": "DERIVED STRICT SUBSET of physionet_mimic3wdb_matched (2,423 subj) + vitaldb (2,938 subj). DO NOT double-count on top of MIMIC-III + VitalDB! Source for PulseDB-Ext-Synthetic.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "re-generated the 5,361 MATLAB data files in PulseDB... subjects from MIMIC/VitalDB 2,423/2,938... Number of segments 5,245,454... 10-s segments... 125 Hz.",
        },
        {
            "dataset_id": "physionet_pulsedb_ext_synthetic",
            "name": "PulseDB-Ext: Blood Pressure and Synthetic Modeled Quantities",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2026-11-12)",
            "primary_url": "https://physionet.org/content/pulsedb-ext-synthetic-model/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/zqga-jh51",
            "primary_modality": "PPG",
            "modalities_present": ["ABP", "PPG", "Synthetic_BioZ_ArterialRadius"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Physics-modeled synthetic arterial radius, conductivity, and wrist BioZ computed directly from single-period PulseDB BP cycles (100 uniform time points/cycle).",
            "recording_type": "epoched",
            "raw_or_processed": "derivative_declared",
            "n_subjects": None,
            "n_recordings": 100000,
            "total_hours_declared": None,
            "duration_basis": "100,000 subselected single-cardiac-cycle packets (from 1,261,832 extracted PulseDB cycles); period length varies beat-by-beat.",
            "storage_gb_declared": 2.3,
            "sampling_rate_hz": "100 uniform points per cardiac cycle (normalized)",
            "channel_count": "BP + modeled radius/conductivity/BioZ",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["synthetic BP/BioZ pretraining", "age", "gender", "BP restricted 90/60 to 140/90 mmHg"],
            "has_diagnostic_text": False,
            "population_species": "synthetic_derived_from_human (PulseDB)",
            "overlap_or_dedup_notes": "SYNTHETIC PHYSICS-MODELED DERIVATIVE of pulsedb (and thus MIMIC-III + VitalDB). Zero real new subjects; do NOT count as independent PPG corpus.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "Synthetic training data were sourced from pressure waveforms obtained from PulseDB... 100,000 blood pressure signals... Total uncompressed size: 2.3 GB.",
        },
        {
            "dataset_id": "zenodo_mimic_perform",
            "name": "MIMIC PERform Datasets (AF, Train/Test, Large RR)",
            "repository": "Zenodo",
            "version_or_snapshot": "2.0 (published 2025-07-15)",
            "primary_url": "https://zenodo.org/records/15906524",
            "paper_doi_or_url": "https://doi.org/10.1088/1361-6579/ac826d",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "Resp"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Curated WFDB/MAT/CSV subsets extracted directly from MIMIC-III Waveform Database (inherits bedside monitor alignment).",
            "recording_type": "epoched",
            "raw_or_processed": "derivative_declared",
            "n_subjects": 1283,
            "n_recordings": 6940,
            "total_hours_declared": None,
            "duration_basis": "Sum across 5 sub-cohorts listed on Zenodo v2.0 (AF 35 + Train 200 + Test 200 + Large Train 681 subj/5,248x32s + Large Test 167 subj/1,257x32s = 1,283 subj entries, 6,940 recs; potential internal overlap between sub-cohorts).",
            "storage_gb_declared": 1.942,
            "sampling_rate_hz": "125 Hz (from MIMIC-III)",
            "channel_count": "2-4 (ECG, PPG, optional imp resp & ABP)",
            "file_formats": ["MAT", "WFDB", "CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Open Database License v1.0 (ODbL v1.0)",
            "clinical_or_task_labels": ["AF vs non-AF (19/16)", "adult vs neonate", "derived RR (Large Train/Test 32-s)"],
            "has_diagnostic_text": False,
            "population_species": "human (adult & neonatal ICU)",
            "overlap_or_dedup_notes": "DERIVED STRICT SUBSET of physionet_mimic3wdb. DO NOT double-count on top of MIMIC-III! Notice Large Train/Test (5,248+1,257) added in v2.0.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "extracted from the MIMIC III Waveform Database... AF: 35... Training: 200... Testing: 200... Large Training: 5,248 Recordings from 681 patients (32 s)... Large Testing: 1,257 Recordings from 167 patients (32 s)... 34 files, 1,941,979,071 bytes.",
        },
        {
            "dataset_id": "uci_cuffless_bp",
            "name": "UCI Cuff-Less Blood Pressure Estimation",
            "repository": "UCI Machine Learning Repository",
            "version_or_snapshot": "UCI ID 340 (donated 2015-07-26)",
            "primary_url": "https://archive.ics.uci.edu/dataset/340/cuff+less+blood+pressure+estimation",
            "paper_doi_or_url": "https://doi.org/10.24432/C5B602",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ABP", "ECG"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Preprocessed 3-row matrices (PPG, ABP, ECG II at 125 Hz) extracted from PhysioNet MIMIC-II.",
            "recording_type": "epoched",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": None,
            "n_recordings": 12000,
            "total_hours_declared": None,
            "duration_basis": "UCI page declares '# Instances: 12000' record parts; unique subject IDs stripped in UCI release so patient-level splits are impossible.",
            "storage_gb_declared": 3.1,
            "sampling_rate_hz": "125 Hz",
            "channel_count": "3 (PPG, ABP, ECG II)",
            "file_formats": ["MATLAB v7.3 (.mat)"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0 (UCI repository standard; check upstream PhysioNet terms)",
            "clinical_or_task_labels": ["continuous ABP (SBP/DBP/MAP)", "cuffless BP estimation"],
            "has_diagnostic_text": False,
            "population_species": "human (ICU)",
            "overlap_or_dedup_notes": "DERIVED STRICT SUBSET of PhysioNet MIMIC-II (subsumed by physionet_mimic3wdb). Subject IDs absent -> high data-leakage risk! Use PulseDB or MIMIC-III-Ext-PPG instead for patient-level splits.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "12000 Instances... 1: PPG signal, FS=125Hz... 2: ABP signal, FS=125Hz... 3: ECG signal, FS=125Hz... originally collected from the physionet.org... Download (3.1 GB).",
        },
        {
            "dataset_id": "borealis_capnobase_tbme",
            "name": "CapnoBase IEEE TBME Respiratory Rate Benchmark",
            "repository": "Borealis Dataverse",
            "version_or_snapshot": "1.1 (2021-01-03)",
            "primary_url": "https://doi.org/10.5683/SP2/NLB8IT",
            "paper_doi_or_url": "https://doi.org/10.5683/SP2/NLB8IT",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "CO2_Capnogram", "ECG"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "42 clinical anesthesia 8-min cases with co-recorded CO2 capnogram, pulse oximetry PPG, and expert-labeled pulse peaks/breaths.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 42,
            "n_recordings": 42,
            "total_hours_declared": 5.6,
            "duration_basis": "42 cases x 8 min = 336 min = 5.6 h.",
            "storage_gb_declared": 0.1333,
            "sampling_rate_hz": None,
            "channel_count": "PPG + CO2 capnogram (+ ECG/annotations)",
            "file_formats": ["MAT/CSV (337 files on Dataverse)"],
            "access_tier": "open_direct",
            "license": "not_reported (Borealis API license=None; check individual terms)",
            "clinical_or_task_labels": ["expert PPG pulse peaks", "expert breath labels", "respiratory rate"],
            "has_diagnostic_text": False,
            "population_species": "human (pediatric & adult anesthesia)",
            "overlap_or_dedup_notes": "Independent CapnoBase benchmark (API: 337 files, 0 restricted, 133.32 MB). Distinct from MIMIC/VitalDB.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "CapnoBase TBME RR benchmark dataset contains 42 cases of 8-min recordings... CO2 waveforms (capnograms)... Photoplethysmogram (PPG) from pulse oximetry... 337 files, restricted=0, 133,323,425 bytes.",
        },
        {
            "dataset_id": "borealis_capnobase_long",
            "name": "CapnoBase 8-minute (long) Pediatric Dataset",
            "repository": "Borealis Dataverse",
            "version_or_snapshot": "1.0 (2021-01-03)",
            "primary_url": "https://doi.org/10.5683/SP2/MR0PTF",
            "paper_doi_or_url": "https://doi.org/10.5683/SP2/MR0PTF",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "CO2_Capnogram"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "9 longer 8-min spontaneously breathing pediatric cases containing capnography, ECG, and PPG.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 9,
            "n_recordings": 9,
            "total_hours_declared": 1.2,
            "duration_basis": "9 recordings x 8 min = 72 min = 1.2 h.",
            "storage_gb_declared": 0.0422,
            "sampling_rate_hz": None,
            "channel_count": "PPG + ECG + CO2 capnogram",
            "file_formats": ["Dataverse files (82 files; 36 restricted)"],
            "access_tier": "open_registration",
            "license": "Borealis Dataverse Terms of Use (registered users accept terms)",
            "clinical_or_task_labels": ["spontaneously breathing pediatric cases", "no respiratory event rating"],
            "has_diagnostic_text": False,
            "population_species": "human (pediatric)",
            "overlap_or_dedup_notes": "Check overlap against CapnoBase TBME 42 cases (possible shared pediatric anesthesia pool); 36/82 files require Borealis registration.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "contains currently nine longer recordings of 8 minutes. All are pediatric cases... additionally ECG and photoplethysmogram recordings... 82 files, restricted=36, 42,223,022 bytes.",
        },
        # --- Group C: Clinical / Portable / Multi-Wavelength / Oximetry Cohorts ---
        {
            "dataset_id": "figshare_ppg_bp",
            "name": "PPG-BP Database (Guilin People's Hospital)",
            "repository": "Figshare",
            "version_or_snapshot": "v5 (2022-09-22; paper 2018)",
            "primary_url": "https://figshare.com/articles/dataset/PPG-BP_Database_zip/5459299",
            "paper_doi_or_url": "https://doi.org/10.1038/sdata201820",
            "primary_modality": "PPG",
            "modalities_present": ["PPG"],
            "is_multimodal": False,
            "sync_evidence_level": "L0_single_modality",
            "sync_evidence_notes": "Single-modality fingertip dual-wavelength PPG (3 x 2.1 s segments/subject) paired with single-value cuff BP & clinical diagnosis labels (non-waveform labels not counted as a second physiological modality).",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 219,
            "n_recordings": 657,
            "total_hours_declared": 0.38,
            "duration_basis": "657 segments x 2.1 s (2,100 pts @ 1 kHz) = 1,379.7 s = 0.383 h.",
            "storage_gb_declared": 0.0024,
            "sampling_rate_hz": "1000 Hz (12-bit ADC; 660 nm red & 905 nm IR)",
            "channel_count": "2 optical wavelengths (red/IR fingertip PPG)",
            "file_formats": ["ZIP (text/xlsx)"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0 (per Scientific Data paper PMC5827692; Figshare API license field null)",
            "clinical_or_task_labels": ["hypertension", "diabetes", "cerebral infarction", "insufficient brain blood supply", "SBP/DBP", "HR", "age 21-86 (20-89 in Figshare desc)"],
            "has_diagnostic_text": False,
            "population_species": "human (hospital cohort, Guilin China)",
            "overlap_or_dedup_notes": "Independent clinical cohort. High value for clinical discovery track's hypertension/diabetes screening hypothesis (note tiny 0.38 h duration limits deep pretraining; ideal for probing/downstream clinical label testing).",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "657 data records from 219 subjects... hypertension, diabetes, cerebral infarction, and insufficient brain blood supply... 660nm (Red light) and 905 nm (Infrared)... 1 kHz and 12-bit ADC... 2.1 seconds each... size=2,448,531 bytes.",
        },
        {
            "dataset_id": "physionet_cardiowave_portable",
            "name": "CardioWave-Portable (Portable ECG & PPG for Cuffless BP)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2026-09-30)",
            "primary_url": "https://physionet.org/content/cardiowave-portable/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/yasp-vq73",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "ChoiceMed MD100S portable card-type device records 2 synchronized 32-bit channels (ECG + PPG) at 500 Hz in one WFDB record; cuff BP measured separately without cuff overlap.",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 977,
            "n_recordings": 3849,
            "total_hours_declared": 25.66,
            "duration_basis": "3,849 released records x 24 s (12,000 samples @ 500 Hz) = 92,376 s = 25.66 h.",
            "storage_gb_declared": None,
            "sampling_rate_hz": "500 Hz (unfiltered raw digital counts)",
            "channel_count": "2 (single-lead ECG + PPG)",
            "file_formats": ["WFDB (.hea/.dat)", "CSV"],
            "access_tier": "credentialed_dua",
            "license": "PhysioNet Credentialed Health Data License 1.5.0 (CITI + DUA)",
            "clinical_or_task_labels": ["hypertension (265 yes / 694 no / 18 missing)", "BP medication (224 yes)", "cuff SBP/DBP", "manual ECG/PPG SQI (0-3)"],
            "has_diagnostic_text": False,
            "population_species": "human (adults, Nenjiang tertiary hospital, China 2026)",
            "overlap_or_dedup_notes": "Independent 2026 Chinese cohort (zero overlap with MIMIC/VitalDB/PPG-BP). Unfiltered raw waveforms + strict participant-level evaluation guidance.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "final controlled-access release contains 3,849 records from 977 adult participants... Diagnosed hypertension was recorded for 265 participants... medication use... 224... two signed 32-bit digital channels sampled at 500 Hz for 12,000 samples, corresponding to 24 seconds.",
        },
        {
            "dataset_id": "physionet_openox_repo",
            "name": "OpenOximetry Repository",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.1.1 (published 2025-02-28)",
            "primary_url": "https://physionet.org/content/openox-repo/1.1.1/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-025-04870-8",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ABP", "Resp", "Oximetry_SpO2_SaO2", "SkinColor"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "CRITICAL: Page explicitly states raw 86 Hz PPG (_ppg.dat) is 'for only a subset of encounters as a separate, non-time-synced WFDB file' relative to the 150 Hz ECG/ABP/CO2/Resp waveforms.",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": None,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "not_reported explicitly in public landing page text (relational tables require registration + DUA to count encounters/patients).",
            "storage_gb_declared": None,
            "sampling_rate_hz": "PPG 86 Hz (_ppg); ECG/ABP/Resp 150 Hz; reference oximeter 2 Hz",
            "channel_count": "variable per encounter/device",
            "file_formats": ["WFDB (.hea/.dat)", "CSV"],
            "access_tier": "open_registration",
            "license": "PhysioNet Restricted Health Data License 1.5.0 (registered + project DUA)",
            "clinical_or_task_labels": ["paired SpO2 vs arterial blood gas SaO2", "controlled desaturation", "quantitative skin tone/spectrophotometry", "disparity audit"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy desaturation lab + clinical patients)",
            "overlap_or_dedup_notes": "Independent UCSF OpenOximetry hub. Raw PPG files NOT time-synced with ECG/ABP in v1.1.1 — never use for beat-level brain/heart timing!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "raw PPG data in this release is available for only a subset of encounters as a separate, non-time-synced WFDB file (suffix _ppg), recorded at 86 Hz... 150hz: ECG, oxygen and carbon dioxide... arterial blood pressure... PhysioNet Restricted Health Data License 1.5.0.",
        },
        {
            "dataset_id": "physionet_pulse_transit_time_ppg",
            "name": "Pulse Transit Time PPG Dataset",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.1.0 (published 2022-03-18)",
            "primary_url": "https://physionet.org/content/pulse-transit-time-ppg/1.1.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/jpan-6n92",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "IMU", "Pressure_Temp", "SpO2"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Time-synchronized 19-channel hardware acquisition (2x MAX30101 multi-wavelength PPG + 3-lead ECG + IMU + attachment pressure/temp) in single WFDB/CSV per trial.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 22,
            "n_recordings": 66,
            "total_hours_declared": None,
            "duration_basis": "66 waveform records (22 subjects x 3 activities: sit/walk/run) totaling >40,000 heartbeats; exact hours not stated.",
            "storage_gb_declared": 2.9,
            "sampling_rate_hz": "PPG 1000 Hz (multi-LED 880/660/537 nm); ECG 500 Hz",
            "channel_count": "19",
            "file_formats": ["WFDB (.hea/.dat/.atr)", "CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Open Database License v1.0 (ODbL v1.0)",
            "clinical_or_task_labels": ["start/end SBP & DBP (fixed in v1.1.0)", "SpO2", "sit/walk/run", "manually verified ECG R-peaks"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, age 20-53)",
            "overlap_or_dedup_notes": "Independent University of Sydney dataset. Note v1.1.0 fixed v1.0.0 bug where bp_dia duplicated bp_sys.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "22 healthy subjects performing 3 physical activities. This dataset contains 66 waveform records... total of 19 channels... more than 40000 heartbeats... 1000Hz (multi-LED mode)... ECG captured at 500Hz... Total uncompressed size: 2.9 GB.",
        },
        {
            "dataset_id": "physionet_finger_pip",
            "name": "Finger-PIP Database (Signals from Novel Biomedical FSR/PZT)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2026-11-25)",
            "primary_url": "https://physionet.org/content/finger-pip-database/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/fmh5-3812",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "FSR", "PZT"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "BIOPAC MP36 simultaneous 4-channel acquisition at 10 kHz into single 32-bit WFDB record.",
            "recording_type": "continuous",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": 24,
            "n_recordings": 92,
            "total_hours_declared": None,
            "duration_basis": "92 recordings from 24 subjects, each typically 1.5-12.5 min (exact sum not reported).",
            "storage_gb_declared": 3.8,
            "sampling_rate_hz": "10000 Hz (50/100/150 Hz notch + 150 Hz LPF)",
            "channel_count": "4 (ECG, IR PPG, FSR, PZT)",
            "file_formats": ["WFDB (.hea/.dat/.ecg/.ppgP/.ppgT/.ppgN)", "CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["per-beat R-peak", "systolic peak/trough/dicrotic notch annotations", "PAT/PTT/PWV"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, Western Sydney Univ)",
            "overlap_or_dedup_notes": "Independent 2026 dataset. High-frequency (10 kHz) fiducial timing ideal for morphology/notch benchmarks.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "24 participants contributed 92 recordings... sampled at 10 kHz using a BIOPAC MP36... typically between 1.5 and 12.5 minutes... four time aligned signals: ECG, IR PPG, FSR, PZT... Total uncompressed size: 3.8 GB.",
        },
        {
            "dataset_id": "physionet_senssmarttech",
            "name": "SensSmartTech (ECG/PCG/PPG/ACC Polycardiograph)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2024-12-19)",
            "primary_url": "https://physionet.org/content/senssmarttech/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/fy9p-n277",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "PCG", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Custom modular polycardiograph hardware streams synchronized sensors over Ethernet; WFDB folder resampled to common 1 kHz sample axis.",
            "recording_type": "short_snapshot",
            "raw_or_processed": "mixed",
            "n_subjects": 32,
            "n_recordings": 338,
            "total_hours_declared": 2.82,
            "duration_basis": "338 recordings x 30 s = 10,140 s = 2.817 h.",
            "storage_gb_declared": 0.775,
            "sampling_rate_hz": "Native: ECG 500 Hz, PCG 1 kHz, PPG 100 Hz (660/800 nm); WFDB resampled 1 kHz",
            "channel_count": "10 (4 ECG, 4 PPG, 1 PCG, 1 ACC)",
            "file_formats": ["WFDB (.hea/.dat)", "CSV"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "clinical_or_task_labels": ["rest vs post-activity relaxation HR dynamics", "BMI/demographics"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults without CVD history)",
            "overlap_or_dedup_notes": "Independent Belgrade polycardiograph dataset.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "338 30-sec polycardiographic signals, each containing 10 channels: 4 ECG, 4 PPG, 1 PCG, and 1 ACC channel... 32 subjects... ECG 500 Hz, PCG 1 kHz, PPG 100 Hz (660nm and 800 nm)... Total uncompressed size: 775.0 MB.",
        },
        {
            "dataset_id": "physionet_bp_graphene_bioimpedance",
            "name": "Continuous Cuffless BP via Graphene Bioimpedance Tattoos",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2022-06-04)",
            "primary_url": "https://physionet.org/content/bp-graphene-bioimpedance/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/ce62-pc98",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "BioZ", "Continuous_BP"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Page states signals are time-synchronized across Finapres NOVA BP (200 Hz), Finapres fingertip PPG (75 Hz), BioZ XL-board PPG & 4-ch Bio-Z (1,250 Hz).",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 7,
            "n_recordings": None,
            "total_hours_declared": 28.0,
            "duration_basis": "Approximate from landing page 'On average, each participant underwent 4±1 hours of continuous BP monitoring' x 7 subjects = ~28 h.",
            "storage_gb_declared": 2.3,
            "sampling_rate_hz": "BioZ/BioZ-PPG 1250 Hz; Finapres BP 200 Hz; Finapres PPG 75 Hz",
            "channel_count": "4 Bio-Z + Finapres BP + dual PPG",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["continuous brachial BP (Finapres)", "HGCP", "Valsalva", "cycling", "multi-day repeatability (subj 1)"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy young adults)",
            "overlap_or_dedup_notes": "Independent UT Austin dataset (8 folders: subject1_day1, subject1_day4, subject2-7).",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "N=7 subjects... On average, each participant underwent 4±1 hours of continuous BP monitoring... Signals are time-synchronized... 1250 Hz... finapresBP 200 Hz... finapresPPG 75Hz... Total uncompressed size: 2.3 GB.",
        },
        {
            "dataset_id": "physionet_respiratory_oximetry_apnoea",
            "name": "Respiratory & Pulse Oximetry Waveforms During Simulated Apnoea",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2026-03-04)",
            "primary_url": "https://physionet.org/content/respiratory-oximetry-apnoea/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/s45r-k263",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "Airway_Pressure_Flow", "SpO2"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Simultaneous neck reflectance dual-wavelength PPG (carotid/jugular, 4 PD x 660/940 nm) and inline CPAP airway pressure/flow sensors with shared relative seconds.",
            "recording_type": "epoched",
            "raw_or_processed": "raw_declared",
            "n_subjects": 20,
            "n_recordings": 160,
            "total_hours_declared": 2.67,
            "duration_basis": "20 subjects x 8 trials x 60 s = 9,600 s = 2.667 h (test 1 upright pulse-only; tests 2-8 dual-sensor).",
            "storage_gb_declared": 0.2391,
            "sampling_rate_hz": None,
            "channel_count": "8 neck PPG voltage channels (4x660 nm, 4x940 nm) + 2 airway pressure",
            "file_formats": ["CSV", "MATLAB code"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "clinical_or_task_labels": ["simulated 10-s/20-s breath-hold apnoea", "PEEP 0/4/8 cmH2O", "BMI/neck circumference/smoking/asthma"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, no diagnosed OSA)",
            "overlap_or_dedup_notes": "Independent 2026 Univ. of Canterbury NZ dataset. Explicitly NOT diagnosed OSA patients; neck sensor uncalibrated.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "20 healthy adult participants (10 females, 10 males)... 8 × 60-second breathing trials... 8 voltage readings... 660nm and 940nm... Total uncompressed size: 239.1 MB.",
        },
        {
            "dataset_id": "physionet_heartcycle",
            "name": "HeartCycle (Synchronized ICG, ECHO, PPG, PCG, ECG)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2025-11-02)",
            "primary_url": "https://physionet.org/content/heartcycle/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-026-08612-2",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ICG", "ECHO", "PCG"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "MATLAB-synchronized HDF5 files containing ICG, finger PPG, heart sounds, echocardiography, and paired ECG for each modality.",
            "recording_type": "epoched",
            "raw_or_processed": "mixed",
            "n_subjects": 17,
            "n_recordings": 208,
            "total_hours_declared": None,
            "duration_basis": "208 HDF5 records across 3 experiments (32+84+92); total hours not disclosed on landing page.",
            "storage_gb_declared": 2.3,
            "sampling_rate_hz": None,
            "channel_count": "multi-modal HDF5 (ICG, PPG, PCG, ECHO, ECG)",
            "file_formats": ["HDF5 (.h5)", "CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["aortic valve opening/closing notches", "LVET", "systolic time intervals", "hemodynamics"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy volunteers, FP7-216695)",
            "overlap_or_dedup_notes": "Independent HeartCycle dataset with rare simultaneous ECHO ground truth.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "17 healthy volunteers... 208 records stored in HDF5 files and distributed in three experiments (32, 84, 92)... synchronized signals for ICG, finger PPG, heart sounds, ECHO, and ECG... Total uncompressed size: 2.3 GB.",
        },
        # --- Group D: Glycemic Variability / Diabetes PPG Cohorts ---
        {
            "dataset_id": "physionet_big_ideas_glycemic",
            "name": "BIG IDEAs Lab Glycemic Variability and Wearable Device Data",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.1.3 (published 2026-04-13)",
            "primary_url": "https://physionet.org/content/big-ideas-glycemic-wearable/1.1.3/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41746-021-00465-w",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EDA", "TEMP", "ACC", "CGM_Glucose"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Separate Empatica E4 CSVs (64 Hz BVP, 32 Hz ACC, 4 Hz EDA/TEMP) and Dexcom G6 CGM (5-min interstitial glucose), date-shifted identically per subject for timestamp alignment.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 16,
            "n_recordings": 16,
            "total_hours_declared": None,
            "duration_basis": "16 participants monitored 8-10 days each (potential ~3,072-3,840 calendar hours; actual wear hours not explicitly declared).",
            "storage_gb_declared": 34.1,
            "sampling_rate_hz": "PPG/BVP 64 Hz; ACC 32 Hz; EDA/TEMP 4 Hz; HR 1 Hz; CGM 1/300 Hz",
            "channel_count": "7 feature streams + food logs",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["prediabetes/high-normal HbA1c (5.2-6.4%)", "interstitial glucose (mg/dL)", "food logs"],
            "has_diagnostic_text": False,
            "population_species": "human (adults 35-65, Duke Univ)",
            "overlap_or_dedup_notes": "Independent Duke BIG IDEAs Lab cohort. Directly tests clinical discovery track's glycemic/prediabetes wearable hypothesis! Note: OGTT corrupted/omitted; ZIP=4.7 GB, uncompressed=34.1 GB.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "Study participants (n = 16) with elevated blood glucose... A1C 5.2-6.4%... Dexcom G6... Empatica E4... 8-10 days... PPG was sampled at 64 Hz... Total uncompressed size: 34.1 GB.",
        },
        {
            "dataset_id": "figshare_physiocgm",
            "name": "PhysioCGM (Multimodal Dataset for Non-Invasive Blood Glucose)",
            "repository": "Figshare (Springer Nature)",
            "version_or_snapshot": "v1 (published 2025-11-20)",
            "primary_url": "https://springernature.figshare.com/articles/dataset/PhysioCGM_a_multimodal_physiological_dataset_for_non-invasive_blood_glucose_estimation/28136294",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-025-06090-6",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "Resp", "EDA", "ACC", "CGM_Glucose"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Independent E4, Zephyr Bioharness, and CGM devices aligned by timestamps; processed .pkl clips package synchronized 5-min blocks per CGM reading.",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": 10,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "10 participants with T1D worn up to 17 days ambulatory (exact total wear hours not stated in abstract/API).",
            "storage_gb_declared": 25.0361,
            "sampling_rate_hz": "PPG 64 Hz (E4); ECG 250 Hz, Resp 25 Hz, ACC 100 Hz (Zephyr); EDA 4 Hz",
            "channel_count": "multi-device (E4 + Zephyr + CGM)",
            "file_formats": ["ZIP (CSV raw + PKL processed 5-min clips)"],
            "access_tier": "open_direct",
            "license": "CC0 1.0 Public Domain",
            "clinical_or_task_labels": ["Type 1 Diabetes (T1D)", "continuous interstitial glucose (CGM)"],
            "has_diagnostic_text": False,
            "population_species": "human (T1D adults, ambulatory)",
            "overlap_or_dedup_notes": "Independent CC0 2025 Scientific Data dataset. Rare simultaneous ECG+PPG+EDA+Resp+CGM in T1D! Includes both raw and processed zips (25.04 GB total).",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "10 participants with T1D who wore the three sensing devices in ambulatory settings for up to 17 days... Zephyr... ECG at 250 Hz... Empatica E4... PPG at 64 Hz... size=25,036,070,503 bytes... CC0.",
        },
        {
            "dataset_id": "zenodo_stuba_ppg_bgl",
            "name": "STU-BA PPG Dataset for Non-Invasive Blood Glucose Monitoring",
            "repository": "Zenodo",
            "version_or_snapshot": "1.1.1 (published 2026-08-17)",
            "primary_url": "https://zenodo.org/records/21978226",
            "paper_doi_or_url": "https://doi.org/10.5281/zenodo.21978226",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Custom ePPG device records 6 PPG channels (530/655/940 nm x 2 PD) + 3-axis ACC synchronously at 100 Hz; capillary glucose measured <=1 min prior and timestamped at sample 0 in .atr.",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 24,
            "n_recordings": 125,
            "total_hours_declared": 1.04,
            "duration_basis": "125 records trimmed to 30 s = 3,750 s = 1.042 h (verified qc_records.csv=125 rows, 24 subjects).",
            "storage_gb_declared": 0.0062,
            "sampling_rate_hz": "100 Hz (6-ch PPG + 3-axis ACC)",
            "channel_count": "9 (6 PPG + 3 ACC)",
            "file_formats": ["WFDB (.hea/.dat/.atr)", "CSV (QC)"],
            "access_tier": "open_direct",
            "license": "CC0 1.0 Public Domain",
            "clinical_or_task_labels": ["T1DM (3 subjects) vs Normoglycemic (21 subjects)", "capillary blood glucose (mmol/L)", "per-channel SQI"],
            "has_diagnostic_text": False,
            "population_species": "human (21 healthy + 3 T1DM, Slovakia)",
            "overlap_or_dedup_notes": "Independent 2026 STU Bratislava dataset. Very clean QC files (qc_records.csv / qc_channels.csv) & multi-wavelength green/red/IR.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "125 signal samples from 24 volunteers... 21 healthy controls and 3 individuals with Type 1 Diabetes Mellitus... 6-channel... 530 nm, 655 nm, 940 nm... 100 Hz... wfdb format... 6,179,717 bytes... cc-zero.",
        },
        # --- Group E: Consumer / Wrist Wearable, Ambulatory AF, BP & Multimodal Stress/Affect ---
        {
            "dataset_id": "zenodo_lt_af_wrist_ppg",
            "name": "Long-Term ECG & Wrist-Based PPG with Annotated AF Episodes",
            "repository": "Zenodo",
            "version_or_snapshot": "Zenodo 23921320 (published 2026-11-03; supersedes restricted 5815074)",
            "primary_url": "https://zenodo.org/records/23921320",
            "paper_doi_or_url": "https://doi.org/10.5281/zenodo.23921320",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Separate clocks (wrist PPG vs Bittium Faros 180 ECG) post-hoc aligned per segment ('beat' ~±0.05 s assuming 0.3 s pulse delay; 'coarse' ~±1 s). Do NOT treat R-to-PPG delay as independent!",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 39,
            "n_recordings": 74,
            "total_hours_declared": 6264.0,
            "duration_basis": "39 suspected AF patients monitored 5-8 days (261 patient-days = 6,264 h declared); note 4 subjects (024/025/034/037) have ECG only, so 35 subjects have usable PPG (76 total files incl. LICENSE/subject_info = 74 MAT files).",
            "storage_gb_declared": 62.7068,
            "sampling_rate_hz": "PPG 100 Hz (green LED); ECG 500 Hz; wrist ACC 50 Hz; chest ACC 25 Hz",
            "channel_count": "wrist PPG + 3-axis ACC + Bittium ECG + 3-axis ACC",
            "file_formats": ["MATLAB (.mat)", "XLSX (subject_info)"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0, verified in LICENSE.txt)",
            "clinical_or_task_labels": ["expert-refined beat-to-beat AF annotations", "QRS indices", "hypertension stages I-III", "comorbidities", "medications"],
            "has_diagnostic_text": False,
            "population_species": "human (39 suspected AF patients, Lithuania)",
            "overlap_or_dedup_notes": "Independent massive free-living AF wrist PPG dataset (62.71 GB open download!). Replaces earlier restricted v1.0.0 Zenodo 5815074 (8 patients). Non-commercial license!",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "39 patients with suspected AF monitored for 5 to 8 days (261 days in total)... PPG 100 Hz... ECG 500 Hz... 024, 025, 034 and 037 ECG only... 76 files, 62,706,777,282 bytes... CC BY-NC-SA 4.0.",
        },
        {
            "dataset_id": "zenodo_aurora_bp",
            "name": "Aurora-BP Study Dataset (Microsoft Research)",
            "repository": "Zenodo (sample/docs on GitHub)",
            "version_or_snapshot": "Zenodo 19099166 (deposited 2026-03-18; paper 2022)",
            "primary_url": "https://zenodo.org/records/19099166",
            "paper_doi_or_url": "https://doi.org/10.1109/JBHI.2022.3153259",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "Tonometry", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Time-aligned wearable optical/PPG, ECG, tonometric pressure, and 3-axis ACC per measurement TSV (cuff BP measured in-lab auscultatory or 24-h ambulatory oscillometric).",
            "recording_type": "epoched",
            "raw_or_processed": "mixed",
            "n_subjects": 1221,
            "n_recordings": 39230,
            "total_hours_declared": None,
            "duration_basis": "Live TSV counts: 1,221 unique participants (participants.tsv); 11,597 auscultatory + 27,633 oscillometric = 39,230 measurements (per-measurement duration varies).",
            "storage_gb_declared": 6.6814,
            "sampling_rate_hz": "PPG (MAX30101) 250 Hz; ECG (ADS1292) 498.67 Hz",
            "channel_count": "6 waveform cols (ekg, optical, pressure, accel_x/y/z)",
            "file_formats": ["TSV", "ZIP"],
            "access_tier": "open_direct",
            "license": "Microsoft Aurora-BP Data Use Agreement (no redistribution, no joining, non-PII; open download on Zenodo)",
            "clinical_or_task_labels": ["diabetes (n=118)", "high_blood_pressure (n=434)", "self_report_htn (290 managed/191 unmanaged)", "arrhythmia (33)", "stroke (19)", "CAD (14)", "HF (3)", "Fitzpatrick skin scale", "CVD meds"],
            "has_diagnostic_text": False,
            "population_species": "human (broad ambulatory & lab adult cohort)",
            "overlap_or_dedup_notes": "Independent Microsoft Research cohort. Open download (6.68 GB zipped; README notes 6.5+15=21.5 GiB uncompressed) BUT strictly governed by Microsoft DUA (no redistribution!). Gold for BP/diabetes/skin-tone fairness.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "participants.tsv: 1,221 unique pid (diabetes=118, high_blood_pressure=434)... measurements_auscultatory.tsv: 11,597... measurements_oscillometric.tsv: 27,633... MAX30101 250 S/s; ADS1292 498.67 S/s... 6,681,375,934 bytes.",
        },
        {
            "dataset_id": "eth_wildppg",
            "name": "WildPPG (NeurIPS 2024 In-the-Wild Multi-Site PPG)",
            "repository": "HuggingFace (eth-siplab/WildPPG)",
            "version_or_snapshot": "main (SHA 2b5701d1, NeurIPS 2024)",
            "primary_url": "https://huggingface.co/datasets/eth-siplab/WildPPG",
            "paper_doi_or_url": "https://siplab.org/projects/WildPPG",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ACC", "TEMP", "Altitude"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Synchronized 4-body-site (forehead/sternum/wrist/ankle) 3-wavelength PPG + sternum Lead I ECG + 3-axis ACC packaged in WildPPG.mat.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 16,
            "n_recordings": 16,
            "total_hours_declared": 216.0,
            "duration_basis": "16 healthy adults x ~810 min (~13.5 h) each = 216 h total.",
            "storage_gb_declared": 0.6322,
            "sampling_rate_hz": "PPG (g/r/ir) 128 Hz; ECG 128 Hz; ACC 128 Hz; temp/alt 0.5 Hz",
            "channel_count": "4 sites x (3 PPG + 3 ACC + temp + alt) + 1 ECG",
            "file_formats": ["MATLAB (.mat)"],
            "access_tier": "open_direct",
            "license": "CC BY-NC-SA 4.0",
            "clinical_or_task_labels": ["outdoor mobility/stationary/transit contexts", "Pan-Tompkins cleaned ECG HR ground truth", "0C to full sun / up to 3571 m"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, ETH Zurich)",
            "overlap_or_dedup_notes": "Independent ETH SIPLAB dataset (not to be confused with Zenodo 24485648 analysis-code repo). Non-commercial license.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "WildPPG provides 216 hours of continuous physiological recordings from 16 participants... 810 min (~13.5 h) each... ppg_g/ir/r fs = 128 Hz, ecg fs = 128 Hz, acc fs = 128 Hz... usedStorage=632,163,496 bytes... cc-by-nc-sa-4.0.",
        },
        {
            "dataset_id": "uci_ppg_dalia",
            "name": "PPG-DaLiA (Motion Compensation & HR in Daily Life)",
            "repository": "UCI Machine Learning Repository",
            "version_or_snapshot": "UCI ID 495 (donated 2019-07-29)",
            "primary_url": "https://archive.ics.uci.edu/dataset/495/ppg+dalia",
            "paper_doi_or_url": "https://doi.org/10.24432/C53890",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "Resp", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Includes synchronized Empatica E4 wrist + RespiBAN chest streams (ECG HR ground truth) across 8 daily-life activities.",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": 15,
            "n_recordings": 15,
            "total_hours_declared": 36.0,
            "duration_basis": "Original paper (PMC6679242) declares 'more than 36 h of data, recorded from 15 subjects' (~2.4 h/subject).",
            "storage_gb_declared": 2.7,
            "sampling_rate_hz": "E4 BVP/PPG 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz; RespiBAN ECG/Resp/ACC 700 Hz",
            "channel_count": "11 variables (E4 + RespiBAN)",
            "file_formats": ["ZIP (PKL/CSV)"],
            "access_tier": "open_direct",
            "license": "CC BY 4.0 (UCI repository standard)",
            "clinical_or_task_labels": ["8 daily activities", "ECG-derived HR ground truth"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, age 24-35)",
            "overlap_or_dedup_notes": "Independent benchmark. Zenodo 3902728 (0.64 GB Monash .ts regression split) and Zenodo 12793711 (MATLAB conversion) are derived mirrors — DO NOT double-count!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "PPG-DaLiA contains data from 15 subjects... more than 36 h of data... RespiBAN (700 Hz)... Empatica E4: BVP 64 Hz, EDA 4 Hz, TEMP 4 Hz, ACC 32 Hz... data.zip 2.7 GB.",
        },
        {
            "dataset_id": "uci_wesad",
            "name": "WESAD (Wearable Stress and Affect Detection)",
            "repository": "UCI Machine Learning Repository",
            "version_or_snapshot": "UCI ID 465 (linked 2018-09-13)",
            "primary_url": "https://archive.ics.uci.edu/dataset/465/wesad+wearable+stress+and+affect+detection",
            "paper_doi_or_url": "https://doi.org/10.24432/C57K5T",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "EMG", "EDA", "Resp", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Two independent wireless devices (chest RespiBAN 700 Hz + wrist Empatica E4 64 Hz BVP) time-aligned and packaged together with protocol labels & questionnaires (not a single hardware clock; aligned to L2 with multimodal-psg-eog).",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": 15,
            "n_recordings": 15,
            "total_hours_declared": None,
            "duration_basis": "not_reported explicitly on UCI landing page (external link page; #Instances=63,000,000).",
            "storage_gb_declared": None,
            "sampling_rate_hz": "E4 BVP/PPG 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz; RespiBAN 700 Hz",
            "channel_count": "14 raw channels (8 chest + 6 wrist)",
            "file_formats": ["ZIP (PKL/CSV)"],
            "access_tier": "open_direct",
            "license": "not_reported explicitly on UCI external-link page",
            "clinical_or_task_labels": ["neutral / stress (TSST) / amusement", "PANAS/STAI/SAM questionnaires"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults)",
            "overlap_or_dedup_notes": "Independent Univ. of Siegen lab dataset (same group as PPG-DaLiA; distinct subjects/protocol). Cross-ref multimodal-psg-eog & emg-scout so zero double-counting!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "WESAD contains data of 15 subjects... blood volume pulse, ECG, EDA, EMG, respiration, body temp, 3-axis ACC... RespiBAN 700 Hz... Empatica E4 BVP 64 Hz... three affective states (neutral, stress, amusement).",
        },
        {
            "dataset_id": "zenodo_galaxyppg",
            "name": "GalaxyPPG (Galaxy Watch 5 + Empatica E4 + Polar H10 ECG)",
            "repository": "Zenodo",
            "version_or_snapshot": "1.0.0 (published 2025-01-20)",
            "primary_url": "https://zenodo.org/records/14635823",
            "paper_doi_or_url": "https://doi.org/10.5281/zenodo.14635823",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Three independent wearables (Galaxy Watch 5, Empatica E4, Polar H10) aligned via adjusted timestamps across semi-naturalistic sessions.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 24,
            "n_recordings": 24,
            "total_hours_declared": None,
            "duration_basis": "24 participants in semi-naturalistic motion/stress protocol; total hours not reported in Zenodo API/README.",
            "storage_gb_declared": 0.4816,
            "sampling_rate_hz": "Galaxy Watch 5 PPG 25 Hz; E4 BVP 64 Hz; Polar H10 ECG 130 Hz",
            "channel_count": "3 devices (consumer PPG + research BVP + chest ECG + ACC)",
            "file_formats": ["ZIP (CSV)"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "clinical_or_task_labels": ["physical activities", "stress-inducing activities", "consumer vs research PPG comparison"],
            "has_diagnostic_text": False,
            "population_species": "human (adults, KAIST Korea)",
            "overlap_or_dedup_notes": "Independent 2025 KAIST dataset. Ideal consumer-grade 25 Hz vs research-grade 64 Hz domain-shift benchmark.",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "24 participants... Galaxy Watch 5 (25 Hz PPG) and Empatica E4 (64 Hz BVP)... Polar H10 (130 Hz ECG)... GalaxyPPG.zip, 481,594,233 bytes... cc-by-4.0.",
        },
        {
            "dataset_id": "physionet_auricle",
            "name": "Auricle (Multimodal Wearable Cardiovascular incl. Heart Failure)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.1 (published 2026-12-01)",
            "primary_url": "https://physionet.org/content/auricle/1.0.1/",
            "paper_doi_or_url": "https://doi.org/10.13026/pmet-th75",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "SCG", "Audio_PCG_InEar", "Continuous_BP", "Resp"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "11 synchronous cardiovascular waveforms originally captured at 10 kHz and downsampled to 1 kHz in a single WFDB record per session.",
            "recording_type": "continuous",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": 70,
            "n_recordings": 107,
            "total_hours_declared": 53.5,
            "duration_basis": "107 live RECORDS (42 NCC x 1 + 37 returning NCC x 1 + 28 HFC x 1) x ~30 min data collection = ~53.5 h.",
            "storage_gb_declared": 15.1,
            "sampling_rate_hz": "1000 Hz (downsampled from 10 kHz after speech redaction)",
            "channel_count": "11 synchronous cardiovascular waveforms",
            "file_formats": ["WFDB (.hea/.dat)", "CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["Heart Failure cohort (n=28) vs Non-Clinical (n=42)", "stressor activities", "CNAP continuous SBP/DBP/CO", "2-day repeatability"],
            "has_diagnostic_text": False,
            "population_species": "human (ages 19-79, Toronto Canada)",
            "overlap_or_dedup_notes": "Independent Dec 2026 release. Rare open_direct Heart Failure multimodal cohort w/ in-ear PPG & audio + continuous BP!",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "70 participants: 28 with lived experience of heart failure and 42 without... 11 synchronous cardiovascular waveforms... 1 kHz... live RECORDS: 107 lines... Total uncompressed size: 15.1 GB.",
        },
        {
            "dataset_id": "physionet_dreamt",
            "name": "DREAMT (Empatica E4 Wearable + Clinical PSG Sleep Apnea)",
            "repository": "PhysioNet",
            "version_or_snapshot": "2.2.0 (published 2026-06-02)",
            "primary_url": "https://physionet.org/content/dreamt/2.2.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/3f7y-2d80",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EEG", "EOG", "EMG", "ECG", "Resp", "SpO2", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Time-aligned E4 + clinical PSG resampled to unified 100 Hz in data_100Hz/ (v2.2.0 fixed ACC-PSG misalignment). Note: originally separate hardware clocks.",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": 100,
            "n_recordings": 100,
            "total_hours_declared": None,
            "duration_basis": "100 overnight PSG + E4 sleep lab nights at Duke; exact total hours & GB not disclosed on public landing page.",
            "storage_gb_declared": None,
            "sampling_rate_hz": "data_64Hz: BVP 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz; data_100Hz: unified 100 Hz (PSG orig 200 Hz)",
            "channel_count": "6 E4 raw + HR/IBI + full clinical PSG channels",
            "file_formats": ["CSV"],
            "access_tier": "open_registration",
            "license": "PhysioNet Restricted Health Data License 1.5.0 (registered + project DUA)",
            "clinical_or_task_labels": ["30-s sleep stages (W/N1/N2/N3/R)", "OSA severity / AHI (23 severe OSA >30/h)", "demographics/obesity"],
            "has_diagnostic_text": False,
            "population_species": "human (sleep disorder patients, Duke Univ)",
            "overlap_or_dedup_notes": "Independent Duke Sleep Disorder Lab cohort. Shared cross-ref with multimodal-psg-eog scout — DO NOT double-count in master synthesis!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "100 unique participants... Duke University Health System Sleep Disorder Lab... Wearable E4 Signals (BVP 64 Hz) and Polysomnography (EEG, EOG, EMG, ECG, resp, SpO2) in data_100Hz... 23 severe OSA (AHI > 30 /h)... v2.2.0 fixed misalignment.",
        },
        {
            "dataset_id": "physionet_wearable_stress_exercise",
            "name": "Wearable Device Dataset from Induced Stress & Structured Exercise",
            "repository": "PhysioNet (mirror on Zenodo 13993658)",
            "version_or_snapshot": "1.0.1 (published 2025-06-24)",
            "primary_url": "https://physionet.org/content/wearable-device-dataset/1.0.1/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-025-04845-9",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Single Empatica E4 wristband logs synchronized BVP, EDA, TEMP, ACC, HR, IBI, and protocol event tags.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 36,
            "n_recordings": 97,
            "total_hours_declared": None,
            "duration_basis": "36 stress + 30 aerobic (~35 min each) + 31 anaerobic (20-30 min) = 97 sessions; exact total hours not summed on landing page.",
            "storage_gb_declared": 0.2474,
            "sampling_rate_hz": "BVP/PPG 64 Hz; ACC 32 Hz; EDA/TEMP 4 Hz",
            "channel_count": "6 (BVP, 3-axis ACC, EDA, TEMP) + HR/IBI",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["acute cognitive stress", "self-reported stress levels", "aerobic cycling", "anaerobic sprint"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy volunteers, two cohorts V1/V2)",
            "overlap_or_dedup_notes": "SAME DATASET as Zenodo 13993658 (81.6 MB .rar, CC BY 4.0) — deduplicated into one canonical entry!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "36 healthy volunteers for stress sessions, 30 for aerobic exercise, and 31 for anaerobic exercise... Empatica E4... PPG 64 Hz, ACC 32 Hz, TEMP 4 Hz, EDA 4 Hz... Total uncompressed size: 247.4 MB.",
        },
        {
            "dataset_id": "physionet_wearable_exam_stress",
            "name": "A Wearable Exam Stress Dataset (Predicting Cognitive Performance)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2022-05-26)",
            "primary_url": "https://physionet.org/content/wearable-exam-stress/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/kvkb-aj90",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Direct Empatica E4 wristband CSV outputs (BVP, EDA, HR, IBI, TEMP, ACC, tags) sharing session start UTC timestamp.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 10,
            "n_recordings": 30,
            "total_hours_declared": 60.0,
            "duration_basis": "10 students (2 F / 8 M) x (Midterm 1: 1.5 h + Midterm 2: 1.5 h + Final: 3 h) = 60.0 h.",
            "storage_gb_declared": 0.0821,
            "sampling_rate_hz": "Empatica E4 native (stored in info.txt; typically 64 Hz BVP)",
            "channel_count": "6 (BVP, 3-axis ACC, EDA, TEMP) + HR/IBI",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["real-world exam stress (3 exams)", "student grades"],
            "has_diagnostic_text": False,
            "population_species": "human (university students, Univ of Houston)",
            "overlap_or_dedup_notes": "Independent real-world exam stressor dataset.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "two female and eight male participants... three exam sessions (midterm 1, midterm 2 and final)... Mid terms are 1.5 hr long and final is 3 hr long... BVP.csv... Total uncompressed size: 82.1 MB.",
        },
        {
            "dataset_id": "physionet_cogwear",
            "name": "CogWear (Cognitive Effort w/ Consumer Wearables + Muse EEG)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2023-03-31)",
            "primary_url": "https://physionet.org/content/consumer-grade-wearables/1.0.0/",
            "paper_doi_or_url": "https://arxiv.org/abs/2302.03616",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EEG", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Three independent wearables (Empatica E4, Samsung Galaxy Watch 4, Muse S EEG headband) aligned via E4 button tagging mechanism.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 24,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "11 pilot + 13 survey gamification volunteers = 24 subjects (exact total hours not disclosed).",
            "storage_gb_declared": 2.7,
            "sampling_rate_hz": "E4 BVP 64 Hz; Galaxy Watch4 PPG 25 Hz; Muse S EEG 256 Hz; EDA/TEMP 4 Hz",
            "channel_count": "multi-device (E4 + Galaxy Watch4 + 4-ch EEG)",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Open Database License v1.0 (ODbL v1.0)",
            "clinical_or_task_labels": ["Stroop cognitive load vs baseline", "survey gamification"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy volunteers)",
            "overlap_or_dedup_notes": "Independent dataset bridging consumer PPG (25 Hz) + research BVP (64 Hz) + dry EEG (256 Hz).",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "pilot: 11 volunteers... survey_gamification: 13 volunteers... Empatica E4 BVP 64Hz... Samsung Galaxy Watch4 PPG Green 25 Hz... Muse S EEG 256 Hz... Total uncompressed size: 2.7 GB.",
        },
        {
            "dataset_id": "physionet_scientisst_move",
            "name": "ScientISST MOVE (Naturalistic Everyday Wearable Biosignals)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.1 (published 2024-03-25)",
            "primary_url": "https://physionet.org/content/scientisst-move-biosignals/1.0.1/",
            "paper_doi_or_url": "https://doi.org/10.13026/hyxq-r919",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "EMG", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Three devices (ScientISST chest, forearm, Empatica E4) stored in separate EDF+C files synchronized via LTBio to initial session timepoints.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 17,
            "n_recordings": 51,
            "total_hours_declared": 10.48,
            "duration_basis": "17 volunteers x 37 useful min avg = 629 min = 10.483 h (3 EDF files per subject = 51 EDF files).",
            "storage_gb_declared": 0.4469,
            "sampling_rate_hz": "ScientISST (incl. finger PPG/ECG/EMG) 500 Hz; E4 PPG 64 Hz, ACC 32 Hz, EDA/TEMP 4 Hz",
            "channel_count": "10 sensors across 3 devices",
            "file_formats": ["EDF+C (.edf)", "CSV"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "clinical_or_task_labels": ["baseline", "lift", "greetings", "jumps", "walk_before", "run", "walk_after"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, median age 24)",
            "overlap_or_dedup_notes": "Independent everyday motion artifact benchmark (finger + wrist PPG paired w/ gel/dry ECG & EMG).",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "17 healthy volunteers... average of 37 useful minutes of synchronised data... ScientISST 500 Hz... Empatica E4 PPG 64 Hz... EDF+C files... Total uncompressed size: 446.9 MB.",
        },
        {
            "dataset_id": "physionet_brain_wearable_monitoring",
            "name": "Regulation of Brain Cognitive States w/ Wearable Monitoring",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2023-12-18)",
            "primary_url": "https://physionet.org/content/brain-wearable-monitoring/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/jr6f-wc85",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EEG", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Dual Empatica E4 wristbands (both hands) + Muse MU-02 EEG headband stored as separate CSVs with UNIX UTC timestamps and unified tags.csv.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 20,
            "n_recordings": 20,
            "total_hours_declared": None,
            "duration_basis": "Verified SHA256SUMS.txt contains 20 released subject folders (A1-A10 Exp 1 + B1-B10 Exp 2; page notes 15+13 recruited).",
            "storage_gb_declared": 2.7,
            "sampling_rate_hz": "Muse EEG 256 Hz; Empatica E4 native (per-CSV sampling_rate row)",
            "channel_count": "Muse 4-ch EEG (+Right AUX) + 2x E4 (BVP/EDA/TEMP/ACC)",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["n-back working memory", "music/coffee/perfume interventions", "reaction times/accuracy"],
            "has_diagnostic_text": False,
            "population_species": "human (students & postdocs, Univ of Houston)",
            "overlap_or_dedup_notes": "Independent cohort. Note discrepancy caught via SHA256SUMS: 28 recruited in Methods vs 20 folders released (A1-A10, B1-B10).",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "SHA256SUMS.txt verified 20 subject folders (A1-A10, B1-B10)... Muse MU-02 RAW EEG 256Hz... two Empatica E4... Total uncompressed size: 2.7 GB.",
        },
        {
            "dataset_id": "physionet_simultaneous_measurements",
            "name": "Simultaneous Physiological Measurements w/ Five Devices",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.2 (published 2023-01-18)",
            "primary_url": "https://physionet.org/content/simultaneous-measurements/1.0.2/",
            "paper_doi_or_url": "https://doi.org/10.13026/wce5-fj54",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "SpO2", "Resp", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Five devices (NeXus-10, Faros 360, SOMNOtouch NIBP, Hexoskin, Polar RS800) beat-aligned & non-linearly resampled to 256 Hz in merged WFDB + raw EDF+C files.",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": 13,
            "n_recordings": 13,
            "total_hours_declared": 4.33,
            "duration_basis": "4 x 5-min phases (20 min core protocol) x 13 subjects = 4.333 h (raw EDF+C also includes several min pre-rest).",
            "storage_gb_declared": 1.7,
            "sampling_rate_hz": "1 Hz to 8000 Hz raw (merged resampled 256 Hz)",
            "channel_count": "multi-device (5 simultaneous wearable systems)",
            "file_formats": ["EDF+C (.edf)", "WFDB", "HRM"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "clinical_or_task_labels": ["baseline", "treadmill walk", "2-back audio test", "uphill walk", "manual expert R-peaks"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, Dortmund Germany)",
            "overlap_or_dedup_notes": "Independent cross-device comparison benchmark.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "13 adult and healthy subjects... five different devices... NeXus-10 MKII, Faros 360, SOMNOtouch NIBP, Hexoskin Hx1, Polar RS800... 1 Hz and 8000 Hz... merged 256 Hz... Total uncompressed size: 1.7 GB.",
        },
        {
            "dataset_id": "physionet_wrist_ppg_exercise",
            "name": "Wrist PPG During Exercise",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2017-10-20)",
            "primary_url": "https://physionet.org/content/wrist/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.3390/data2010001",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "IMU"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Shimmer3 GSR+ wrist PPG/IMU + Actiwave chest ECG stored in WFDB format at 256 Hz with manual R-peak annotations (cycling PPG 15 Hz LPF).",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": 8,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "8 participants, mostly 4-6 min per activity (walk/run/low-bike/high-bike; exact sum not stated).",
            "storage_gb_declared": 0.0498,
            "sampling_rate_hz": "256 Hz",
            "channel_count": "PPG + gyro + accel + mag + 1-ch ECG",
            "file_formats": ["WFDB (.hea/.dat/.atr)"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["walking", "running", "low/high-resistance cycling", "manual ECG R-peaks"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, age 22-32)",
            "overlap_or_dedup_notes": "Independent Univ. of Manchester classic motion-artifact benchmark.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "Records from 8 participants... Shimmer 3 GSR+... Actiwave... All signals were sampled at 256 Hz... Total uncompressed size: 49.8 MB.",
        },
        {
            "dataset_id": "physionet_in_gauge_en_gage",
            "name": "In-Gauge and En-Gage (School Wearable + Environment)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2023-02-13)",
            "primary_url": "https://physionet.org/content/in-gauge-and-en-gage/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-022-01347-w",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EDA", "TEMP", "ACC", "Environment"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Empatica E4 internal streams (BVP, EDA, TEMP, ACC) share the E4 hardware clock, but pairing to separate classroom indoor/outdoor weather stations (5-min logging resolution) is timestamp/session-level; overall multimodal entry rated L2.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 29,
            "n_recordings": None,
            "total_hours_declared": 1415.56,
            "duration_basis": "Landing page explicitly declares '1415.56 hours of wearable data from all participants' (23 students + 6 teachers over 4 weeks).",
            "storage_gb_declared": 12.8,
            "sampling_rate_hz": "Empatica E4 native (stored in per-file header)",
            "channel_count": "6 E4 CSV streams + classroom weather",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["student engagement", "emotion", "thermal comfort", "seating behaviors"],
            "has_diagnostic_text": False,
            "population_species": "human (K-12 students & teachers, Melbourne Australia)",
            "overlap_or_dedup_notes": "Independent large-duration open wearable BVP corpus (1,415.56 h!).",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "tracked 23 students and 6 teachers in a 4-week cross-sectional study En-Gage... Empatica E4... 1415.56 hours of wearable data... BVP.csv... Total uncompressed size: 12.8 GB.",
        },
        {
            "dataset_id": "physionet_movers",
            "name": "MOVERS (Emotional Video: PPG, GSR, Eye-Tracking, FER)",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2026-12-04)",
            "primary_url": "https://physionet.org/content/movers/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.1186/s40708-026-00332-y",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "GSR", "EyeTracking_Pupil", "FER"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "All streams (Tobii Pro Nano eye-tracker ~60 Hz, Shimmer3 GSR+/PPG, Affectiva FER) synchronized within iMotions acquisition pipeline into one CSV/subject.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 45,
            "n_recordings": 45,
            "total_hours_declared": None,
            "duration_basis": "45 participant CSVs covering baselines, meditation, and 32 video clips (10-100 s each); exact total hours not stated.",
            "storage_gb_declared": 13.3,
            "sampling_rate_hz": "Eye-tracking ~60 Hz; Shimmer3 GSR+/PPG rate inside CSV",
            "channel_count": "per-participant synchronized iMotions CSV",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0)",
            "clinical_or_task_labels": ["12 emotional states (0-9)", "valence/arousal", "TAS-20/PHQ-9/GAD-7 screening"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, Univ of Essex UK)",
            "overlap_or_dedup_notes": "Independent Dec 2026 release (confirmed in eeg-other: 0 EEG channels). Non-commercial license!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "final dataset includes 45 participants... Shimmer3 GSR+ (GSR, PPG), Tobii Pro Nano (~60 Hz), iMotions FER... Total uncompressed size: 13.3 GB... CC BY-NC-SA 4.0.",
        },
        {
            "dataset_id": "physionet_multimodal_nback_music",
            "name": "Multimodal Dataset for Working Memory in Presence of Music",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2025-02-26)",
            "primary_url": "https://physionet.org/content/multimodal-nback-music/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/6vh4-dk68",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "EMG", "EDA", "Resp", "fNIRS", "FER"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Biopac (2 kHz), fNIRS (NIRSport 2), Empatica E4, and FaceReader saved in separate folders with relative t=0 triggers.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 5,
            "n_recordings": 10,
            "total_hours_declared": 2.68,
            "duration_basis": "5 complete subjects in table (#3,#4,#6,#8,#11; out of 11 recruited) x 2 sessions x 964 s (~16 min) = 9,640 s = 2.678 h.",
            "storage_gb_declared": 1.6,
            "sampling_rate_hz": "Biopac (PPG/ECG/EMG/EDA/Resp) 2000 Hz; fNIRS 7.6294 Hz; E4 native",
            "channel_count": "multi-device (Biopac + Empatica + fNIRS)",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Attribution License v1.0 (ODC-By v1.0)",
            "clinical_or_task_labels": ["n-back cognitive load", "calming vs exciting music"],
            "has_diagnostic_text": False,
            "population_species": "human (adults)",
            "overlap_or_dedup_notes": "Independent 2025 dataset (subject table confirms 5 populated entries out of 11 recruited).",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "11 participants originally participated... Subject # table shows checkmarks for 3, 4, 6, 8, 11... raw Biopac 2 kHz... session 964 seconds... Total uncompressed size: 1.6 GB.",
        },
        {
            "dataset_id": "physionet_neuro_stress_resilience_hci",
            "name": "Neurophysiological Dataset of Stress Resilience During HCI",
            "repository": "PhysioNet",
            "version_or_snapshot": "1.0.0 (published 2026-02-27)",
            "primary_url": "https://physionet.org/content/neuro-stress-resilience-hci/1.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/x3vc-p627",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EEG", "fNIRS", "EyeTracking", "EDA", "TEMP", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "g.Nautilus fNIRS-32 hybrid EEG-fNIRS (+ eye-tracking 250 Hz p01-p24 / separate Tobii 50 Hz p25-p37) paired with PPG/BVP/EDA/IBI/TEMP/ACC via synchronized event markers.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 35,
            "n_recordings": 35,
            "total_hours_declared": 17.5,
            "duration_basis": "35 analyzed participants (p14 & p23 excluded from 37) x 30-min MATB-II session = 17.5 h. Note landing-page internal discrepancy: text says both 'Each MATB-II session lasted 30 minutes' and 'six sequential phases... Each condition lasted six minutes' (36 min = 21.0 h if Resting Baseline is additional to 5 MATB-II phases); conservative 17.5 h uses the explicit 30-min figure.",
            "storage_gb_declared": 19.1,
            "sampling_rate_hz": "EEG/fNIRS 250 Hz; Eye 250 Hz (p01-p24) / 50 Hz (p25-p37); BVP/EDA/ACC rate in CSV",
            "channel_count": "32 EEG + 8 fNIRS + Eye + E4 BVP/EDA/TEMP/ACC",
            "file_formats": ["CSV"],
            "access_tier": "open_direct",
            "license": "Open Data Commons Open Database License v1.0 (ODbL v1.0)",
            "clinical_or_task_labels": ["6 phases (rest/work/stress1/rec1/stress2/rec2)", "CD-RISC resilience scores", "MATB-II performance"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, mean age 26.1±4.9)",
            "overlap_or_dedup_notes": "Independent Feb 2026 release! Rare EEG+fNIRS+BVP+stress/RECOVERY phases — directly interesting for brain–heart recovery lag testing!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "35 participants (p14 and p23 excluded)... six sequential phases: Resting Baseline, Working Baseline, Stress 1, Recovery 1, Stress 2, Recovery 2... 30 minutes... 32 EEG + 8 fNIRS + BVP... Total uncompressed size: 19.1 GB.",
        },
        {
            "dataset_id": "zenodo_ieee_spc_2015",
            "name": "IEEE Signal Processing Cup 2015 (TROIKA) Wrist PPG",
            "repository": "Zenodo (Monash .ts mirror; raw ZIPs on GitHub)",
            "version_or_snapshot": "Zenodo 18484606 (2024-05; orig IEEE SPC 2015)",
            "primary_url": "https://zenodo.org/records/18484606",
            "paper_doi_or_url": "https://doi.org/10.5281/zenodo.18484606",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Simultaneously recorded wrist PPG, 3-axis ACC, and reference chest ECG ground-truth HR across 22 exercise recordings (per HeartBEAT/TROIKA docs).",
            "recording_type": "continuous",
            "raw_or_processed": "mixed",
            "n_subjects": None,
            "n_recordings": 22,
            "total_hours_declared": None,
            "duration_basis": "22 competition recordings (10 exercise/arm + 12 treadmill running); exact total hours not declared in Zenodo 18484606 metadata.",
            "storage_gb_declared": 0.1417,
            "sampling_rate_hz": None,
            "channel_count": "wrist PPG + 3-axis ACC + ECG ground truth",
            "file_formats": [".ts (Zenodo mirror)", "MAT (GitHub mirrors)"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0 on Zenodo mirror)",
            "clinical_or_task_labels": ["treadmill running HR", "forearm/upper-arm exercises", "ECG ground-truth BPM"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults)",
            "overlap_or_dedup_notes": "Classic TROIKA benchmark (note Monash .ts mirror on Zenodo 18484606 is derived windowed split of the 22 raw recordings).",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "Zenodo 18484606 IEEEPPG: 2 files (IEEEPPG_TRAIN.ts, IEEEPPG_TEST.ts), 141,666,253 bytes, cc-by-4.0; HeartBEAT README confirms 22 datasets (10 arm/jump/pushup + 12 treadmill) with simultaneous PPG, 3-axis ACC, ECG HR.",
        },
        # --- Group F: Smartphone Camera PPG, Video rPPG w/ GT PPG & Gated Major Cohorts ---
        {
            "dataset_id": "physionet_butppg",
            "name": "BUT PPG v2.0.0 (Smartphone Camera PPG Database)",
            "repository": "PhysioNet",
            "version_or_snapshot": "2.0.0 (published 2024-08-23)",
            "primary_url": "https://physionet.org/content/butppg/2.0.0/",
            "paper_doi_or_url": "https://doi.org/10.13026/tn53-8153",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Separate WFDB files (*_PPG, *_ECG, *_ACC) recorded by smartphone camera (30 fps) and Bittium Faros 360/180 (1 kHz ECG, 100 Hz ACC); page states 'manually synchronized'.",
            "recording_type": "short_snapshot",
            "raw_or_processed": "raw_declared",
            "n_subjects": 50,
            "n_recordings": 3888,
            "total_hours_declared": 10.8,
            "duration_basis": "3,888 recordings x 10 s = 38,880 s = 10.80 h.",
            "storage_gb_declared": 0.2033,
            "sampling_rate_hz": "Smartphone PPG 30 Hz; ECG 1000 Hz; ACC 100 Hz",
            "channel_count": "3 modalities (separate WFDB files)",
            "file_formats": ["WFDB (.hea/.dat)", "CSV"],
            "access_tier": "open_direct",
            "license": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
            "clinical_or_task_labels": ["expert PPG signal quality (3-5 annotators)", "reference ECG HR & QRS", "single-value BP, SpO2, glycaemia (v2 extension)"],
            "has_diagnostic_text": False,
            "population_species": "human (50 adults, ages 19-76, Czech Republic)",
            "overlap_or_dedup_notes": "Independent leading smartphone camera PPG benchmark (finger rear camera + ear front camera). Note v2.0.0 adds ACC + BP/SpO2/glycaemia.",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "3,888 10-second recordings of PPGs... 50 subjects (25 female, 25 male) aged 19-76... Xiaomi Mi9 and Huawei P20 Pro... 30 Hz... ECG 1,000 Hz... ACC 100 Hz... BP, SpO2, glycaemia... Total uncompressed size: 203.3 MB.",
        },
        {
            "dataset_id": "figshare_case",
            "name": "CASE (Continuously Annotated Signals of Emotion)",
            "repository": "Figshare (Springer Nature)",
            "version_or_snapshot": "v1 (published 2019-10-01)",
            "primary_url": "https://springernature.figshare.com/articles/dataset/CASE_Dataset-full/8869157",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-019-0209-0",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "EMG", "GSR", "Resp", "TEMP"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "8 synchronized physiological channels acquired on 16-bit ADC at 1,000 Hz alongside continuous joystick valence/arousal annotations.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 30,
            "n_recordings": 30,
            "total_hours_declared": 20.0,
            "duration_basis": "Approximate from paper (PMC6785543): 30 participants x ~40 min = ~20.0 h.",
            "storage_gb_declared": 4.5537,
            "sampling_rate_hz": "1000 Hz (16-bit ADC)",
            "channel_count": "8 physiological channels (ECG, BVP, 3x EMG, GSR, RSP, SKT)",
            "file_formats": ["ZIP (CSV/TXT)"],
            "access_tier": "open_direct",
            "license": "CC0 1.0 Public Domain",
            "clinical_or_task_labels": ["continuous joystick valence & arousal"],
            "has_diagnostic_text": False,
            "population_species": "human (healthy adults, 15 M / 15 F)",
            "overlap_or_dedup_notes": "Independent German Aerospace Center (DLR) dataset. Cross-ref multimodal-psg-eog & emg-scout so zero double-counting!",
            "verification_status": "api_tree_verified",
            "verified_utc": v,
            "evidence_excerpt": "30 participants, 15 male and 15 female... eight high quality, synchronized physiological recordings (1000 Hz, 16-bit ADC)... ECG, BVP, EMG (3x), GSR, RSP, SKT... ~40 min... CASE_full.zip 4,553,720,945 bytes... CC0.",
        },
        {
            "dataset_id": "synapse_deepbeat",
            "name": "Stanford DeepBeat (Wrist PPG AF & SQI)",
            "repository": "Synapse (AshleyLab / Stanford)",
            "version_or_snapshot": "syn21985690 (modified 2020-04-25)",
            "primary_url": "https://www.synapse.org/Synapse:syn21985690",
            "paper_doi_or_url": "https://github.com/AshleyLab/deepbeat",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG"],
            "is_multimodal": True,
            "sync_evidence_level": "L1_same_dataset_unlinked",
            "sync_evidence_notes": "De-identified train/val/test partitions on gated Synapse project; detailed signal-level sync requires Synapse portal login.",
            "recording_type": "epoched",
            "raw_or_processed": "preprocessed_declared",
            "n_subjects": None,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "Gated behind Synapse DUA; exact counts/hours/GB not exposed via public Synapse REST API.",
            "storage_gb_declared": None,
            "sampling_rate_hz": None,
            "channel_count": None,
            "file_formats": ["gated Synapse project"],
            "access_tier": "restricted_application",
            "license": "Stanford non-commercial data use agreement (Synapse DUA)",
            "clinical_or_task_labels": ["atrial fibrillation (AF)", "signal quality estimation"],
            "has_diagnostic_text": False,
            "population_species": "human (cardioversion & exercise patients)",
            "overlap_or_dedup_notes": "Independent Stanford dataset; NOT immediately downloadable without Synapse DUA approval.",
            "verification_status": "paper_only_needs_portal_check",
            "verified_utc": v,
            "evidence_excerpt": "Synapse API verified project name='deepbeat', id='syn21985690'; GitHub AshleyLab/deepbeat README states 'shared with a non-commerical data use agreement and can be found at synapase, ID:syn21985690'.",
        },
        {
            "dataset_id": "synapse_ummc_simband",
            "name": "UMMC Simband Smartwatch AF/PAC/PVC Dataset",
            "repository": "Synapse (UConn / UMass)",
            "version_or_snapshot": "syn23565056 (GitHub Cassey2016)",
            "primary_url": "https://www.synapse.org/#!Synapse:syn23565056/wiki/608635",
            "paper_doi_or_url": "https://doi.org/10.3390/s20195683",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "ECG", "ACC"],
            "is_multimodal": True,
            "sync_evidence_level": "L1_same_dataset_unlinked",
            "sync_evidence_notes": "Gated Synapse project; exact file alignment details not publicly readable without author approval.",
            "recording_type": "epoched",
            "raw_or_processed": "unknown",
            "n_subjects": 41,
            "n_recordings": None,
            "total_hours_declared": None,
            "duration_basis": "GitHub main.m documentation states 'Input 1 to 41 to run specific subject listed'; hours/GB gated on Synapse.",
            "storage_gb_declared": None,
            "sampling_rate_hz": None,
            "channel_count": None,
            "file_formats": ["MATLAB (gated Synapse)"],
            "access_tier": "restricted_application",
            "license": "Email approval required (Synapse ID + name + affiliation to dong.han@uconn.edu)",
            "clinical_or_task_labels": ["AF", "PAC", "PVC", "normal sinus rhythm"],
            "has_diagnostic_text": False,
            "population_species": "human (clinical patients, UMass)",
            "overlap_or_dedup_notes": "Distinct from Pulsewatch syn25005551 (flagged by verifying GitHub README directly).",
            "verification_status": "paper_only_needs_portal_check",
            "verified_utc": v,
            "evidence_excerpt": "GitHub Cassey2016/UMass_Simband_Dataset README: 'Please download the Data (syn23565056)... send your Synapse ID and your true name and organization affiliation to Dong Han... Input 1 to 41 to run specific subject listed.'",
        },
        {
            "dataset_id": "zenodo_k_emocon",
            "name": "K-EmoCon (Continuous Emotion in Naturalistic Conversations)",
            "repository": "Zenodo",
            "version_or_snapshot": "1.0.0 (published 2020-07-07)",
            "primary_url": "https://zenodo.org/records/3931963",
            "paper_doi_or_url": "https://doi.org/10.1038/s41597-020-00630-y",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "EEG", "ECG", "EDA", "TEMP", "ACC", "Audio_Video"],
            "is_multimodal": True,
            "sync_evidence_level": "L2_same_subject_or_session_name",
            "sync_evidence_notes": "Off-the-shelf Empatica E4, NeuroSky EEG, Polar H7 ECG, and audiovisual recordings stored in separate tarballs across 16 paired debate sessions.",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 32,
            "n_recordings": 16,
            "total_hours_declared": 2.67,
            "duration_basis": "16 paired debate sessions x ~10 min each = ~2.67 session-hours (~5.33 participant-hours).",
            "storage_gb_declared": None,
            "sampling_rate_hz": None,
            "channel_count": "multi-device (E4 + NeuroSky + Polar + AV)",
            "file_formats": ["tar.gz (restricted on Zenodo)"],
            "access_tier": "restricted_application",
            "license": "Restricted access (Zenodo access request required; license=None in API)",
            "clinical_or_task_labels": ["5-s arousal/valence", "18 categorical emotions (self/partner/external)"],
            "has_diagnostic_text": False,
            "population_species": "human (32 participants, Korea)",
            "overlap_or_dedup_notes": "Independent restricted Zenodo dataset. Cross-ref multimodal-psg-eog scout!",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "access_right='restricted', files=[]... 32 participants... 16 sessions of approximately 10-minute long paired debates... audiovisual, EEG, peripheral physiological (e4_data.tar.gz, neurosky_polar_data.tar.gz).",
        },
        {
            "dataset_id": "github_mmpd",
            "name": "MMPD (Multi-Domain Mobile Video Physiology / rPPG + GT PPG)",
            "repository": "GitHub (OneDrive / Baidu Netdisk after approval)",
            "version_or_snapshot": "EMBC 2023 Oral (arXiv:2302.03840)",
            "primary_url": "https://github.com/thuhci/MMPD_rPPG_Dataset",
            "paper_doi_or_url": "https://doi.org/10.48550/arXiv.2302.03840",
            "primary_modality": "PPG",
            "modalities_present": ["PPG", "Mobile_Video_rPPG"],
            "is_multimodal": True,
            "sync_evidence_level": "L3_shared_container_or_hardware_clock",
            "sync_evidence_notes": "Each .mat file pairs smartphone video frames [t, w, h, c] with frame-aligned ground-truth contact GT_ppg [t].",
            "recording_type": "continuous",
            "raw_or_processed": "raw_declared",
            "n_subjects": 33,
            "n_recordings": 660,
            "total_hours_declared": 11.0,
            "duration_basis": "README explicitly declares 11 hours (1,152K frames) across 33 subjects (p1_0..p1_19 -> 20 trials x 33 = 660 .mat files).",
            "storage_gb_declared": 370.0,
            "sampling_rate_hz": None,
            "channel_count": "video RGB + 1 contact GT_ppg",
            "file_formats": ["MATLAB (.mat)"],
            "access_tier": "restricted_application",
            "license": "Non-commercial academic protocol (signed letter emailed to Tsinghua Univ; commercial use banned)",
            "clinical_or_task_labels": ["skin tone 3-6", "lighting (4)", "motion (4)", "exercise/glasses/hair/makeup"],
            "has_diagnostic_text": False,
            "population_species": "human (33 adults, Tsinghua Univ China)",
            "overlap_or_dedup_notes": "NOTE: Primary sensor is non-contact smartphone video (rPPG), with contact fingertip GT_ppg included. Full=370 GB (320x240), mini=48 GB (80x60).",
            "verification_status": "primary_page_verified",
            "verified_utc": v,
            "evidence_excerpt": "11 hours (1152K frames) of recordings from mobile phones of 33 subjects... full dataset(370G, 320x240), mini dataset(48G, 80x60)... Any commercial usage is banned... signed or sealed protocol.",
        },
    ]


def normalize_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip any accidental extra keys (like primary_url_note) and enforce exact field order."""
    out = []
    for r in records:
        out.append({k: r.get(k) for k in REQUIRED_FIELDS})
    return out


def compute_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    ind = [r for r in records if META_ROLES[r["dataset_id"]]["independent"]]
    # Careful: exclude potential-overlap? No, disclose BOTH strictly independent & full-raw parent totals!
    by_access = Counter(r["access_tier"] for r in records)
    by_sync = Counter(r["sync_evidence_level"] for r in records)
    by_rec = Counter(r["recording_type"] for r in records)
    by_raw = Counter(r["raw_or_processed"] for r in records)
    by_ver = Counter(r["verification_status"] for r in records)
    by_group = Counter(META_ROLES[r["dataset_id"]]["group"] for r in records)

    # Deduplicated independent totals (only rows where independent=True)
    ind_subj = sum(r["n_subjects"] for r in ind if isinstance(r["n_subjects"], (int, float)))
    ind_hours = round(sum(r["total_hours_declared"] for r in ind if isinstance(r["total_hours_declared"], (int, float))), 2)
    ind_gb = round(sum(r["storage_gb_declared"] for r in ind if isinstance(r["storage_gb_declared"], (int, float))), 4)
    ind_open_gb = round(
        sum(r["storage_gb_declared"] for r in ind if r["access_tier"] == "open_direct" and isinstance(r["storage_gb_declared"], (int, float))),
        4,
    )
    ind_open_subj = sum(r["n_subjects"] for r in ind if r["access_tier"] == "open_direct" and isinstance(r["n_subjects"], (int, float)))
    ind_no_mmpd_gb = round(
        sum(r["storage_gb_declared"] for r in ind if r["dataset_id"] != "github_mmpd" and isinstance(r["storage_gb_declared"], (int, float))),
        4,
    )
    return {
        "total_entries": len(records),
        "independent_parent_entries": len(ind),
        "derived_or_subset_entries": len(records) - len(ind),
        "by_access_tier": dict(sorted(by_access.items())),
        "by_sync_evidence_level": dict(sorted(by_sync.items())),
        "by_recording_type": dict(sorted(by_rec.items())),
        "by_raw_or_processed": dict(sorted(by_raw.items())),
        "by_verification_status": dict(sorted(by_ver.items())),
        "by_group": dict(sorted(by_group.items())),
        "multimodal_count": sum(1 for r in records if r["is_multimodal"]),
        "diagnostic_text_count": sum(1 for r in records if r["has_diagnostic_text"]),
        "l4_count": sum(1 for r in records if r["sync_evidence_level"] == "L4_waveform_verified_sync"),
        "dedup_independent_declared_subjects": ind_subj,
        "dedup_independent_declared_hours": ind_hours,
        "dedup_independent_declared_gb_incl_mmpd": ind_gb,
        "dedup_independent_declared_gb_excl_mmpd": ind_no_mmpd_gb,
        "dedup_independent_open_direct_subjects": ind_open_subj,
        "dedup_independent_open_direct_gb": ind_open_gb,
    }


def validate_records(records: list[dict[str, Any]]) -> None:
    if not records:
        raise ValueError("Empty records list")
    seen_ids: set[str] = set()
    for i, r in enumerate(records):
        keys = list(r.keys())
        if keys != REQUIRED_FIELDS:
            raise ValueError(f"Row {i} ({r.get('dataset_id')}): schema keys mismatch: {set(keys) ^ set(REQUIRED_FIELDS)}")
        did = r["dataset_id"]
        if not isinstance(did, str) or not did.strip():
            raise ValueError(f"Row {i}: empty dataset_id")
        if did in seen_ids:
            raise ValueError(f"Duplicate dataset_id: {did}")
        seen_ids.add(did)
        if r["primary_modality"] != "PPG":
            raise ValueError(f"{did}: primary_modality must be 'PPG', got {r['primary_modality']!r}")
        if not isinstance(r["primary_url"], str) or not r["primary_url"].startswith(("https://", "http://")):
            raise ValueError(f"{did}: invalid primary_url {r['primary_url']!r}")
        if not isinstance(r["evidence_excerpt"], str) or len(r["evidence_excerpt"].strip()) < 20:
            raise ValueError(f"{did}: evidence_excerpt missing or too short (<20 chars)")
        if not isinstance(r["verified_utc"], str) or not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", r["verified_utc"]):
            raise ValueError(f"{did}: invalid verified_utc {r['verified_utc']!r}")
        if r["sync_evidence_level"] not in SYNC_LEVELS:
            raise ValueError(f"{did}: invalid sync_evidence_level {r['sync_evidence_level']!r}")
        if r["sync_evidence_level"] == "L4_waveform_verified_sync":
            raise ValueError(f"{did}: L4_waveform_verified_sync forbidden without waveform inspection")
        if r["recording_type"] not in RECORDING_TYPES:
            raise ValueError(f"{did}: invalid recording_type {r['recording_type']!r}")
        if r["raw_or_processed"] not in RAW_TYPES:
            raise ValueError(f"{did}: invalid raw_or_processed {r['raw_or_processed']!r}")
        if not isinstance(r["license"], str) or not r["license"].strip():
            raise ValueError(f"{did}: license must be non-empty string (use 'not_reported' if undisclosed)")
        if r["access_tier"] not in ACCESS_TIERS:
            raise ValueError(f"{did}: invalid access_tier {r['access_tier']!r}")
        if r["verification_status"] not in VERIFICATION_STATUSES:
            raise ValueError(f"{did}: invalid verification_status {r['verification_status']!r}")
        for lf in LIST_FIELDS:
            if not isinstance(r[lf], list):
                raise ValueError(f"{did}: {lf} must be list")
        for bf in BOOL_FIELDS:
            if not isinstance(r[bf], bool):
                raise ValueError(f"{did}: {bf} must be bool")
        for nf in NUM_FIELDS:
            if r[nf] is not None and (
                not isinstance(r[nf], (int, float))
                or isinstance(r[nf], bool)
                or not math.isfinite(r[nf])
                or r[nf] < 0
            ):
                raise ValueError(f"{did}: {nf} must be finite non-negative number or None, got {r[nf]!r}")
        # Strict bidirectional multimodal <-> sync consistency
        if r["is_multimodal"]:
            if len(r["modalities_present"]) < 2:
                raise ValueError(f"{did}: is_multimodal=True requires >=2 modalities_present")
            if r["sync_evidence_level"] == "L0_single_modality":
                raise ValueError(f"{did}: is_multimodal=True cannot have L0_single_modality")
        else:
            if r["sync_evidence_level"] != "L0_single_modality":
                raise ValueError(f"{did}: is_multimodal=False requires L0_single_modality")
            if len(r["modalities_present"]) != 1:
                raise ValueError(f"{did}: is_multimodal=False requires exactly 1 modality")


def serialize_tsv(records: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    w.writerow(REQUIRED_FIELDS)
    for r in records:
        row = []
        for k in REQUIRED_FIELDS:
            val = r[k]
            if val is None:
                row.append("")
            elif isinstance(val, bool):
                row.append("true" if val else "false")
            elif isinstance(val, list):
                row.append(json.dumps(val, ensure_ascii=False))
            else:
                row.append(str(val).replace("\t", " ").replace("\n", " ").replace("\r", " "))
        w.writerow(row)
    return buf.getvalue()


def parse_tsv_and_compare(tsv_text: str, records: list[dict[str, Any]]) -> None:
    reader = csv.DictReader(io.StringIO(tsv_text), delimiter="\t")
    if list(reader.fieldnames or []) != REQUIRED_FIELDS:
        raise ValueError("TSV header mismatch vs REQUIRED_FIELDS")
    tsv_rows = list(reader)
    if len(tsv_rows) != len(records):
        raise ValueError(f"TSV row count {len(tsv_rows)} != JSONL {len(records)}")
    for idx, (tr, jr) in enumerate(zip(tsv_rows, records)):
        for k in REQUIRED_FIELDS:
            jv = jr[k]
            tv = tr[k]
            if k in LIST_FIELDS:
                if json.loads(tv) != jv:
                    raise ValueError(f"Row {idx} ({jr['dataset_id']}) list mismatch on {k}")
            elif k in BOOL_FIELDS:
                if (tv == "true") != jv or tv not in ("true", "false"):
                    raise ValueError(f"Row {idx} ({jr['dataset_id']}) bool mismatch on {k}")
            elif k in NUM_FIELDS:
                if jv is None:
                    if tv != "":
                        raise ValueError(f"Row {idx} ({jr['dataset_id']}) null mismatch on {k}: {tv!r}")
                else:
                    if abs(float(tv) - float(jv)) > 1e-6:
                        raise ValueError(f"Row {idx} ({jr['dataset_id']}) num mismatch on {k}: {tv} vs {jv}")
            else:
                expected = "" if jv is None else str(jv).replace("\t", " ").replace("\n", " ").replace("\r", " ")
                if tv != expected:
                    raise ValueError(f"Row {idx} ({jr['dataset_id']}) str mismatch on {k}: {tv!r} vs {expected!r}")


def render_markdown(records: list[dict[str, Any]], stats: dict[str, Any]) -> str:
    def fmt_num(x: Any, decimals: int = 0) -> str:
        if x is None:
            return "未披露"
        if decimals == 0:
            return f"{int(x):,}"
        return f"{x:,.{decimals}f}"

    def group_rows(gkey: str) -> str:
        lines = [
            "| `dataset_id` | 名称 / 机构与版本 | 权限 | 形态 / 原始性 | 同步等级 | 受试者 | 记录/段数 | 声明时长 (h) | 声明容量 (GB) | 采样率 | 许可 | 去重角色 |",
            "|---|---|---|---|---|---:|---:|---:|---:|---|---|---|",
        ]
        for r in records:
            if META_ROLES[r["dataset_id"]]["group"] != gkey:
                continue
            dedup_tag = "独立" if META_ROLES[r["dataset_id"]]["independent"] else "衍生/子集"
            link = f"[{r['name']}]({r['primary_url']})"
            lines.append(
                f"| `{r['dataset_id']}` | {link} (`{r['version_or_snapshot']}`) | `{r['access_tier']}` | "
                f"`{r['recording_type']}` / `{r['raw_or_processed']}` | `{r['sync_evidence_level']}` | "
                f"{fmt_num(r['n_subjects'])} | {fmt_num(r['n_recordings'])} | {fmt_num(r['total_hours_declared'], 2)} | "
                f"{fmt_num(r['storage_gb_declared'], 2)} | {r['sampling_rate_hz'] or '未披露'} | {r['license']} | {dedup_tag} |"
            )
        return "\n".join(lines)

    stats_json = json.dumps(stats, ensure_ascii=False, indent=2)
    md = f"""# MultiBioSignal｜PPG（光电容积脉搏波）公开数据集深度调研报告

> 核验日期：**2026-12-22（UTC+8，实测时间戳 `{VERIFIED_UTC}`）** · 执行者：`ppg-scout`  
> 口径声明：本报告**全部数字、许可、权限与版本号**均来自 2026-12-21/22 实测抓取的一手官方页面/API/PMC 全文（原始元数据留证于 `cache/`，**未下载任何大型波形文件，未跑模型训练**）。未在官方页面披露的字段一律记为 `null`（表内写「未披露」），**绝不凭记忆补数**；全表 `L4_waveform_verified_sync = 0`（未经波形抽样实测）。

## 1. 核心结论与去重总账

- **共纳入实证 PPG 波形数据集 `{stats['total_entries']}` 套**：其中**独立母库/独立队列 `{stats['independent_parent_entries']}` 套**、**严格衍生/子集/注解叠加 `{stats['derived_or_subset_entries']}` 套**（包含 `PulseDB`、`MIMIC-III-Ext-PPG`、`MIMIC-III-Ext-CA`、`BIDMC`、`MIMIC PERform`、`UCI Cuff-Less BP`、`PulseDB-Ext-Synthetic`、`mimic3wdb-matched`）。
- **权限分层（严分立即可下 vs 凭据/申请）**：
  - `open_direct`（直接下载）：**{stats['by_access_tier'].get('open_direct', 0)} 套**（含 `mimic3wdb` 6.7 TB、`VitalDB` 95.4 GB、`Zenodo 23921320` 62.7 GB 房颤长程腕表、`BIG IDEAs Glycemic` 34.1 GB、`PhysioCGM` 25.0 GB、`Aurora-BP` 6.68 GB [注：受 Microsoft DUA 约束] 等）。
  - `open_registration`（注册+签 DUA，免 CITI）：**{stats['by_access_tier'].get('open_registration', 0)} 套**（`DREAMT`、`OpenOximetry`、`CapnoBase 8-min pediatric`）。
  - `credentialed_dua`（需 CITI 伦理培训+凭据审批）：**{stats['by_access_tier'].get('credentialed_dua', 0)} 套**（`MC-MED` 急诊 70,545 人、`MIMIC-III-Ext-PPG`、`MIMIC-III-Ext-CA`、`CardioWave-Portable` 977 人）。
  - `restricted_application`（独立邮件/门户审批）：**{stats['by_access_tier'].get('restricted_application', 0)} 套**（`DeepBeat`、`UMMC Simband`、`K-EmoCon`、`MMPD`）。
- **权限映射与容量单位说明**：PhysioNet 页面的 `"Restricted Access"`（仅需注册账号并在线签署项目 DUA、**无需 CITI 资质审核**，如 `DREAMT`、`OpenOximetry`）统一映射为 `open_registration`，与需 CITI 审核的 `"Credentialed Access"`（`credentialed_dua`）严格区分；`Aurora-BP` 在 Zenodo 上为免登录直下但附 Microsoft DUA，暂列 `open_direct` 并在许可栏明注 DUA 禁再分发条款。`storage_gb_declared` 对 Zenodo/Figshare/HF API 精确字节按 `÷1e9`（十进制 GB）换算，PhysioNet 页面则原样采录其显示的 `GB/TB` 数值（汇总时记作 GB/GiB 混口径声明量）。单值临床标签（如 `figshare_ppg_bp` 的袖带血压与糖尿病诊断）不计入第二生理模态，保持 `is_multimodal=false` / `L0_single_modality`。
- **去重独立规模（仅计 `independent=True` 的 {stats['independent_parent_entries']} 个条目，已剔除 8 个 MIMIC/VitalDB 衍生子集；但须注意 `VTaC` 与 `Challenge 2015` 官方声明与 `mimic3wdb` 可能存在部分病房重叠）**：
  - 已披露受试者合计：**≥ {stats['dedup_independent_declared_subjects']:,} 人**（其中 `open_direct` 直下 **≥ {stats['dedup_independent_open_direct_subjects']:,} 人**）。
  - 已披露时长合计：**≥ {stats['dedup_independent_declared_hours']:,.2f} 小时**（主要由 `MIMIC-III` 声明「>300 万小时」主导；**注意 `MC-MED`、`DREAMT`、`BIG IDEAs`、`PhysioCGM`、`Aurora-BP`、`OpenOximetry` 等大库未披露总小时数**）。
  - 已披露容量合计：**≥ {stats['dedup_independent_declared_gb_incl_mmpd']:,.2f} GB**（剔除含视频 rPPG 的 `MMPD` 370 GB 后纯生理波形 **≥ {stats['dedup_independent_declared_gb_excl_mmpd']:,.2f} GB**；其中 `open_direct` 直下 **≥ {stats['dedup_independent_open_direct_gb']:,.2f} GB**）。
- **重大一手实测发现（相比旧文献印象必须修正）**：
  1. **`Long-term ECG & Wrist PPG AF` 已在 Zenodo `23921320`（2026-11-03）全面开放下载（62.71 GB，`CC BY-NC-SA 4.0`）**，规模从旧受限版 `5815074`（8 人）扩至 **39 人 / 261 天**（其中 35 人有可用腕部 PPG，4 人仅 ECG）。
  2. **`Aurora-BP` 全量数据已于 2026-03-18 落地 Zenodo `19099166`（6.68 GB 压缩 / 21.5 GiB 解压）**，经实时解析 `participants.tsv` 确认含 **1,221 人（118 糖尿病、434 高血压、290 已治/191 未治自报高血压、33 心律失常、19 卒中）及 39,230 次血压测量**（受 Microsoft DUA 约束，禁止再分发）。
  3. **`MC-MED`（Stanford 急诊，2025 *Sci Data*）**：70,545 人 / 118,385 次就诊，官方 GitHub README 证实 **83,623 次就诊含连续生理波形（ECG II + Pleth/PPG + Resp）**，并附 **`rads.csv` 自由文本影像报告**（需 CITI 凭据审批）。
  4. **`OpenOximetry v1.1.1` 隐藏同步陷阱**：官方原文明确提示 `_ppg`（86 Hz）为**独立非同步 WFDB 文件**，绝不可与 150 Hz ECG/ABP 当作样本级同步。
  5. **`PhysioNet` 2026 新矿**：`MIMIC-III-Ext-PPG`（53,331 h 预处理基准，衍生自 MIMIC-III）、`CardioWave-Portable`（977 人 / 265 高血压 / 500 Hz）、`Auricle`（70 人含 28 心衰 / 1 kHz / 15.1 GB）、`Finger-PIP`（10 kHz / 3.8 GB）、`Neuro-Stress-Resilience-HCI`（35 人 EEG+fNIRS+Eye+BVP / 19.1 GB）、`MOVERS`（45 人 / 13.3 GB）、`STU-BA PPG BGL`（Zenodo 21978226，24 人三波长测血糖）。

### 机器可核验汇总统计 (`SUMMARY_STATS_JSON`)

```json
{stats_json}
```

---

## 2. 防重复计算映射表（严禁叠加计数！）

| 母库 / 独立源 | 被其包含或衍生的条目（**不可叠加！**） | 去重说明 |
|---|---|---|
| `physionet_mimic3wdb` (6.7 TB, ~30k 人) | `physionet_mimic3wdb_matched` (2.4 TB, 10,282 人)、`physionet_mimic_iii_ext_ppg` (6,189 人/53,331 h)、`physionet_mimic_iii_ext_ca` (31 人注解)、`physionet_bidmc` (53 人/MIMIC-II)、`zenodo_mimic_perform` (1,283 条记录)、`uci_cuffless_bp` (12,000 段/MIMIC-II) | 全部源自 MIMIC-II/III 同一批 ICU 波形池；`matched` 可额外连 EHR，但波形仍属母库子集。 |
| `physionet_mimic3wdb_matched` + `vitaldb` | `pulsedb` (5,361 人 = 2,423 MIMIC + 2,938 VitalDB / 14,570.71 h) → `physionet_pulsedb_ext_synthetic` (100k 周期合成物理模型) | `PulseDB` v2.0 与 `PulseDB-Ext-Synthetic` 均为清洗/建模衍生，不可再加到 MIMIC-III + VitalDB 头上。 |
| `vitaldb` (`vitaldb.net` == PhysioNet `vitaldb`) | 同源双门户合并为 1 条 | 两者均为首尔大学医院同一批 6,388 台手术（`CC BY 4.0`）。另 PhysioNet 上 `vitaldb-arrhythmia`（482 人 ECG 标注）及 `vitaldb-anesllm` 亦属其子集。 |
| `physionet_vtac` / `physionet_challenge_2015` | 官方披露与 `mimic3wdb` 可能存在**部分未知重叠** | 跨多院收集但未给出患者 ID 去重键，报告已标注潜在重叠风险。 |
| `physionet_wearable_stress_exercise` | Zenodo `13993658` (81.6 MB .rar) | 同一批 36/30/31 人 Empatica E4 数据，仅计 1 条。 |
| `uci_ppg_dalia` | Zenodo `3902728` (Monash `.ts`) / Zenodo `12793711` (`.mat`) | 同一批 15 人数据，仅计 UCI 母源。 |
| `zenodo_lt_af_wrist_ppg` (`23921320`) | 替代旧版受限 Zenodo `5815074` (8 人) | 仅计最新 2026-11-03 开放版 39 人。 |
| `physionet_dreamt` / `uci_wesad` / `figshare_case` / `zenodo_k_emocon` | 与 `multimodal-psg-eog` / `emg` 兄弟线跨表共享 | 第二阶段汇总总表时须按 `dataset_id`/DOI 去重！ |

---

## 3. 按采集形态严格分层的全量清单（共 {stats['total_entries']} 套）

### A. 床旁临床 ICU / 手术室 / 急诊连续与报警流（8 套）
{group_rows('A_bedside_icu_or_ed')}

### B. 衍生/清洗基准与呼吸麻醉子集（9 套 · 含 7 套 MIMIC/VitalDB 衍生与 2 套独立 CapnoBase）
{group_rows('B_derived_subset')}

### C. 临床指尖 / 便携设备 / 多波长 / 血氧监测队列（9 套）
{group_rows('C_clinical_portable')}

### D. 血糖变异与糖尿病专病 PPG 队列（3 套 · 高度契合糖尿病/血糖临床发现方向）
{group_rows('D_glycemic_diabetes')}

### E. 消费级 / 腕部可穿戴、长程动态房颤、血压与多模态应激（20 套）
{group_rows('E_wearable_ambulatory')}

### F. 手机摄像头 PPG、视频 rPPG（含接触 GT）与受控门户队列（6 套）
{group_rows('F_smartphone_rppg_gated')}

---

## 4. 面向三大核心研究议题的专题提炼

### 4.1 核心同步假设：「事件后脑–心恢复时差」（需同人同时段真实同步）
- **临床手术室金矿**：`vitaldb`（6,388 例，单 `.vital` 文件内同时采集 **500 Hz ECG/PPG/ABP + 128 Hz 双通道 BIS/EEG + 麻醉/升压药物事件**，`open_direct` `CC BY 4.0`）！最适合检验药物/事件诱导下的脑电深度与外周脉搏/心率恢复时差。
- **睡眠觉醒与脑–心耦合**：`physionet_dreamt`（100 名 OSA 患者，Empatica E4 PPG + 完整临床 PSG 含 EEG/EOG/EMG/ECG，`open_registration`）。
- **应激–恢复实验室同步**：`physionet_neuro_stress_resilience_hci`（35 人，显式包含 **`Stress 1 → Recovery 1 → Stress 2 → Recovery 2`** 六阶段，同步 32-ch EEG + 8-ch fNIRS + Eye + E4 BVP，19.1 GB，`open_direct`！）、`physionet_cogwear`（24 人 Muse S EEG + Galaxy Watch 4 + E4）、`physionet_brain_wearable_monitoring`（20 人 Muse EEG + 双手 E4）。
- **同步警示**：**绝不可**把 `physionet_mimic3wdb`（高达 500 ms 可变跨通道延迟）、`zenodo_lt_af_wrist_ppg`（微调阶段假设了 0.3 s 固定脉冲延迟）或 `physionet_openox_repo`（`_ppg` 非同步）直接当作亚十毫秒级绝对脉搏到达时间/脑心时差真值！

### 4.2 缺模态与临床文本关注：缺模态鲁棒性与临床诊断文本
- **唯一直接附带自由文本影像报告的 PPG 大库**：`physionet_mc_med`（`rads.csv` 脱敏放射报告印象 + ICD-9/10 主诊断与既往史，需 `credentialed_dua`）。
- **可通过受控关联连接临床文本的大库**：`physionet_mimic3wdb_matched`（波形 `open_direct`，可通过 `subject_id` 关联需审批的 MIMIC-III Clinical `noteevents`）及 `physionet_mimic4wdb`（关联 MIMIC-IV Clinical）。
- **天然支持缺模态评测**：`vitaldb`、`physionet_auricle`（11 通道含心衰标签）、`physionet_dreamt`、`physionet_scientisst_move`、`physionet_simultaneous_measurements`（5 套设备同时采）。

### 4.3 临床标签与代谢发现关注：糖尿病 / 血糖 / 高血压 / 心血管临床标签发现
| 数据集 | 关键代谢 / 心血管标签（实测一手源） | 规模 | 获取门槛 |
|---|---|---|---|
| `zenodo_aurora_bp` | **糖尿病 n=118**、**高血压 n=434**、自报管理/未管 HTN (290/191)、心律失常 33、卒中 19、CAD 14、心衰 3、Fitzpatrick 肤色 | 1,221 人 / 39,230 次血压 | `open_direct`（受 Microsoft DUA 约束） |
| `physionet_big_ideas_glycemic` | **糖尿病前期/高正常 HbA1c (5.2–6.4%)** + Dexcom G6 5-min CGM 间质血糖 + 餐食日志 | 16 人 × 8–10 天 (34.1 GB) | `open_direct` (`ODC-By v1.0`) |
| `figshare_physiocgm` | **T1D（1 型糖尿病）** + CGM + 同步 ECG/Resp/EDA/PPG | 10 人 × ≤17 天 (25.04 GB) | `open_direct` (`CC0`) |
| `zenodo_stuba_ppg_bgl` | **T1DM (3) vs 正常 (21)** + 指尖毛细血管血糖 (mmol/L) + 6 通道三波长 PPG | 24 人 / 125 × 30 s | `open_direct` (`CC0`) |
| `figshare_ppg_bp` | **高血压、糖尿病、脑梗死、脑供血不足** + SBP/DBP | 219 人 / 657 × 2.1 s | `open_direct` (`CC BY 4.0`) |
| `physionet_cardiowave_portable` | **高血压确诊 n=265**、降压药 n=224 + 袖带 SBP/DBP | 977 人 / 3,849 × 24 s | `credentialed_dua` |
| `physionet_auricle` | **心衰 n=28** vs 非临床 n=42 + CNAP 连续血压/心排量 | 70 人 / 107 会话 (15.1 GB) | `open_direct` (`ODC-By v1.0`) |
| `zenodo_lt_af_wrist_ppg` | **疑似房颤长程发作**、高血压 I–III 期、合并症/用药 | 39 人 (35 含 PPG) / 261 天 (62.7 GB) | `open_direct` (`CC BY-NC-SA 4.0`) |
| `vitaldb` | 术前/术后 EMR 实验室检验含 **血糖 (`gluc`)、Hb、乳酸、ABG/SaO2** | 6,388 台手术 (95.4 GB) | `open_direct` (`CC BY 4.0`) |
| `physionet_butppg` | v2.0 扩展含单值 **BP、SpO2、血糖 (`glycaemia`)** 注解 | 50 人 / 3,888 × 10 s | `open_direct` (`CC BY 4.0`) |

---

## 5. 跨线交叉引用（OpenNeuro EEG）、排除项与失效门户留档

### 5.1 OpenNeuro EEG（488 套冻结快照）中提及 PPG 的 6 套（归 `openneuro-eeg` 线管辖，不重复入表）
只读核查 `data-inventory/openneuro-eeg/阶段调研证据_待配对.json`：
- `ds001787` (`v1.1.1`, 24 人, CC0) — *EEG meditation study*
- `ds003838` (`v1.0.6`, 65 人, CC0) — *EEG, pupillometry, ECG and photoplethysmography, and behavioral data in the digit span task and rest*
- `ds005540` (`v1.0.7`, 59 人, CC0) — *EmoEEG-MC*（注：#10 审计警告其 `eeg/*_physio.json` `StartTime` 为 Unix Epoch 绝对秒数）
- `ds006848` (`v1.0.0`, 30 人, CC0) — *AlphaDirection1: EEG, ECG, PPG*
- `ds008302` (`v1.0.4`, 124 人, CC0) — *Cognitive overload and rest dataset. Simultaneous EEG + PPG + ECG + eye-tracking*
- `ds008836` (`v1.0.3`, 39 人, CC0) — *Heartbeat-evoked responses and self-reported meditative depth*

### 5.2 非原始 PPG 波形排除项（已实地抓页核实，避免误当 PPG 波形算规模）
- `blood-gas-oximetry` (`BOLD`, PhysioNet `v1.0`, `credentialed_dua`)：49,099 对表格化 SpO2/SaO2（源自 MIMIC-III/IV/eICU），**无原始 PPG 波形**。
- `noneeg` (PhysioNet `v1.0.0`, 3.7 MB, 40 记录)：腕部 `SpO2HR` + `AccTempEDA`，**无原始 PPG 波形**。
- `sleep-accel` (PhysioNet `v1.0.0`, 2.2 GB, 31 人)：Apple Watch **导出心率 bpm** 与加速度 + PSG 睡眠分期，**无原始 PPG 波形**。
- `qol-stress` (PhysioNet `v1.1.0`, 10.6 MB, 66 人)：Fitbit Charge 6 **ECG/EDA + 0.4–0.5 Hz 导出心率**，**无原始 PPG 波形**。
- `bigideaslab-step-hr-smartwatch` (PhysioNet `v1.0`, `open_registration`, 53 人)：单 CSV **对比心率 bpm**，**无原始 PPG 波形**。
- `D1NAMO-HR+` (Zenodo `21235053`, 91 MB, 9 名 T1D 患者)：仅含插补后 **HR 序列**，非 PPG 波形。

### 5.3 重定向 / 404 / 商业闭源参考（未凭记忆造数）
- **DEAP / AMIGOS (`eecs.qmul.ac.uk`)**：实测 HTTP 重定向至院系首页 `https://www.qmul.ac.uk/eecs/`（交由 `multimodal-psg-eog` 线或论文核验）。
- **MAHNOB-HCI (`mahnob-db.eu/hci-tagging/`)**：实测 HTTP 404。
- **Apple Heart and Movement Study (AHMS)**：商业研究闭源队列，无公开直接下载入口，仅作行业规模参照（不纳入一期可用清单）。
- **CapnoBase 其余 4 套子库**：`InVivo` (`10.5683/SP2/7JTWDZ`, 180.4 MB, 须逐文件申请)、`Respiratory Event Benchmark` (`10.5683/SP2/B1DDKP`, 55.1 MB)、`Simulation` (`10.5683/SP2/YP7VU5`, 合成模型)、`CSL Artifact Labels` (`10.5683/SP2/SJAKCB`, 仅标签)。
- **PURE / UBFC-rPPG**：经典桌面/摄像头 rPPG 基准，主线聚焦接触式 PPG，仅在讨论 rPPG 域迁移时提及。

---

## 6. 交付物与复现验证
- 脚本：[audit_ppg.py](ppg/audit_ppg.py)（含 30 字段严格 Schema 校验、`math.isfinite` 数值防 NaN/Inf 校验、`is_multimodal ↔ sync_evidence_level` 双向断言、`JSONL==TSV==MD` 对账、BOM 检查与 13 个阴性对照）。
- 数据表：[ppg_datasets.jsonl](ppg/ppg_datasets.jsonl) · [ppg_datasets.tsv](ppg/ppg_datasets.tsv)。
- 原始元数据缓存：`data-inventory/ppg/cache/`（含 40 份 PhysioNet 页面、Zenodo/Figshare/Borealis/HF JSON、PMC 摘录及 Aurora-BP/STU-BA 小型 CSV）。
"""
    return md


def check_md_and_files(records: list[dict[str, Any]], stats: dict[str, Any], md_text: str) -> None:
    # Check SUMMARY_STATS_JSON block matches recomputed stats
    m = re.search(r"### 机器可核验汇总统计 \(`SUMMARY_STATS_JSON`\)\s+```json\s*(\{.*?\})\s*```", md_text, re.S)
    if not m:
        raise ValueError("Missing SUMMARY_STATS_JSON block in Markdown")
    md_stats = json.loads(m.group(1))
    if md_stats != stats:
        raise ValueError(f"MD SUMMARY_STATS_JSON mismatch vs recomputed stats:\nMD={md_stats}\nCALC={stats}")
    # Check zero broken/empty markdown links & all dataset_ids appear in MD
    if re.search(r"\]\(\s*\)", md_text):
        raise ValueError("Found empty Markdown link []()")
    for r in records:
        if f"`{r['dataset_id']}`" not in md_text:
            raise ValueError(f"Dataset ID missing from Markdown: {r['dataset_id']}")
    # Check no UTF-8 BOM on deliverables
    for path in (JSONL_PATH, TSV_PATH, MD_PATH, Path(__file__)):
        if path.exists():
            raw = path.read_bytes()
            if raw.startswith(b"\xef\xbb\xbf"):
                raise ValueError(f"UTF-8 BOM detected in {path}")


def run_self_test(records: list[dict[str, Any]]) -> None:
    # 1. Validate live artifacts on disk
    disk_jsonl = [json.loads(line) for line in JSONL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    validate_records(disk_jsonl)
    if len(disk_jsonl) != len(records):
        raise ValueError("JSONL count on disk != make_records()")
    tsv_text = TSV_PATH.read_text(encoding="utf-8")
    parse_tsv_and_compare(tsv_text, disk_jsonl)
    stats = compute_stats(disk_jsonl)
    md_text = MD_PATH.read_text(encoding="utf-8")
    check_md_and_files(disk_jsonl, stats, md_text)

    # 2. Verify cache directory provenance exists
    if not (CACHE_DIR / "pn_pages").exists() or len(list((CACHE_DIR / "pn_pages").glob("*.html"))) < 30:
        raise ValueError("Expected >=30 cached PhysioNet HTML pages in cache/pn_pages")

    # 3. Thirteen negative controls (must ALL fail!)
    expected_neg = 13
    neg_passed = 0

    def expect_fail(name: str, fn) -> None:
        nonlocal neg_passed
        try:
            fn()
        except Exception:
            neg_passed += 1
            return
        raise AssertionError(f"NEGATIVE CONTROL FAILED TO REJECT: {name}")

    # NC1: missing field
    bad1 = copy.deepcopy(disk_jsonl)
    del bad1[0]["evidence_excerpt"]
    expect_fail("missing_field", lambda: validate_records(bad1))

    # NC2: invalid access_tier
    bad2 = copy.deepcopy(disk_jsonl)
    bad2[0]["access_tier"] = "open_direct_maybe"
    expect_fail("bad_access_tier", lambda: validate_records(bad2))

    # NC3: forbidden L4 sync
    bad3 = copy.deepcopy(disk_jsonl)
    bad3[0]["sync_evidence_level"] = "L4_waveform_verified_sync"
    expect_fail("fake_L4_sync", lambda: validate_records(bad3))

    # NC4: is_multimodal=False with L2
    bad4 = copy.deepcopy(disk_jsonl)
    bad4[0]["is_multimodal"] = False
    bad4[0]["modalities_present"] = ["PPG"]
    bad4[0]["sync_evidence_level"] = "L2_same_subject_or_session_name"
    expect_fail("unimodal_with_L2", lambda: validate_records(bad4))

    # NC5: is_multimodal=True with L0
    bad5 = copy.deepcopy(disk_jsonl)
    bad5[0]["is_multimodal"] = True
    bad5[0]["sync_evidence_level"] = "L0_single_modality"
    expect_fail("multimodal_with_L0", lambda: validate_records(bad5))

    # NC6: short evidence_excerpt
    bad6 = copy.deepcopy(disk_jsonl)
    bad6[0]["evidence_excerpt"] = "ok"
    expect_fail("short_excerpt", lambda: validate_records(bad6))

    # NC7: duplicate dataset_id
    bad7 = copy.deepcopy(disk_jsonl)
    bad7[1]["dataset_id"] = bad7[0]["dataset_id"]
    expect_fail("duplicate_id", lambda: validate_records(bad7))

    # NC8: TSV mismatch
    bad_tsv = tsv_text.replace("67830", "67831", 1)
    expect_fail("jsonl_tsv_mismatch", lambda: parse_tsv_and_compare(bad_tsv, disk_jsonl))

    # NC9: tampered MD stats JSON
    bad_md = md_text.replace(f'"total_entries": {stats["total_entries"]}', f'"total_entries": {stats["total_entries"] + 1}', 1)
    expect_fail("tampered_md_stats", lambda: check_md_and_files(disk_jsonl, stats, bad_md))

    # NC10: empty markdown link
    bad_md2 = md_text + "\n[broken]()\n"
    expect_fail("empty_md_link", lambda: check_md_and_files(disk_jsonl, stats, bad_md2))

    # NC11: null/empty license
    bad11 = copy.deepcopy(disk_jsonl)
    bad11[0]["license"] = None
    expect_fail("null_license", lambda: validate_records(bad11))

    # NC12: NaN numeric field (storage_gb_declared)
    bad12 = copy.deepcopy(disk_jsonl)
    bad12[0]["storage_gb_declared"] = float("nan")
    expect_fail("nan_storage_gb", lambda: validate_records(bad12))

    # NC13: Inf numeric field (total_hours_declared)
    bad13 = copy.deepcopy(disk_jsonl)
    bad13[0]["total_hours_declared"] = float("inf")
    expect_fail("inf_total_hours", lambda: validate_records(bad13))

    if neg_passed != expected_neg:
        raise AssertionError(f"Expected {expected_neg} negative controls, got {neg_passed}")

    print(
        f"SELFTEST PASSED: {len(disk_jsonl)} records, {len(REQUIRED_FIELDS)} schema fields, "
        f"JSONL==TSV==MD exact match, zero BOM, {neg_passed}/{expected_neg} negative controls rejected."
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and verify public PPG dataset inventory.")
    parser.add_argument("--self-test", action="store_true", help="Validate outputs and run negative controls.")
    args = parser.parse_args()

    records = normalize_records(make_records())
    validate_records(records)

    if args.self_test:
        run_self_test(records)
        return

    stats = compute_stats(records)
    jsonl_text = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n"
    tsv_text = serialize_tsv(records)
    md_text = render_markdown(records, stats)

    JSONL_PATH.write_text(jsonl_text, encoding="utf-8", newline="\n")
    TSV_PATH.write_text(tsv_text, encoding="utf-8", newline="\n")
    MD_PATH.write_text(md_text, encoding="utf-8", newline="\n")

    # Round-trip check immediately after export
    parse_tsv_and_compare(TSV_PATH.read_text(encoding="utf-8"), records)
    check_md_and_files(records, stats, MD_PATH.read_text(encoding="utf-8"))

    print(f"EXPORTED OK: {len(records)} datasets -> {JSONL_PATH.name}, {TSV_PATH.name}, {MD_PATH.name}")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
