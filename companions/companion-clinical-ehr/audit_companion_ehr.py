#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Live primary-source verified catalog, validator, exporter, and self-test suite
for Non-Signal Companion Corpora & Linked Clinical EHR / Lab / Imaging / Stimulus /
Eye-Tracking / Kinematics / Scoring Ecosystems paired with public biosignals.

Rules enforced:
- Strict 36-field schema (30 canonical + 6 companion-specific).
- Exact UTF-8 without BOM across all text outputs.
- Zero hallucination: every record maps to a cached primary-source file in `_cache/`
  and its `evidence_excerpt` must occur verbatim (whitespace-normalized) inside it.
- `license` is NEVER null (use "not_reported" when undisclosed).
- `sync_evidence_level` is NEVER "L4_waveform_verified_sync" (metadata-only audit).
- Every non-"standalone_ecosystem" entry in `linked_signal_dataset_ids` must exist
  in `../master-synthesis/master_datasets.jsonl`.
- Lossless JSONL == TSV parity + deterministic MD math/link parity verified from disk.
- `--self-test` is strictly read-only on generated deliverables and runs 16 hostile
  negative controls on isolated copies.
"""
from __future__ import annotations

import argparse
import collections
import copy
import csv
import datetime as dt
import hashlib
import json
import math
import pathlib
import re
import sys
import tempfile
import urllib.parse
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent
CACHE = ROOT / "_cache"
MASTER_JSONL = ROOT.parent / "master-synthesis" / "master_datasets.jsonl"
JSONL_PATH = ROOT / "companion_ehr_datasets.jsonl"
TSV_PATH = ROOT / "companion_ehr_datasets.tsv"
MD_PATH = ROOT / "生理信号关联临床EHR_影像_刺激与元数据生态调研.md"
MANIFEST_PATH = CACHE / "_cache_manifest.json"

VERIFIED_UTC = "2026-12-22T02:44:20Z"

CANONICAL_30 = [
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

COMPANION_6 = [
    "companion_file_types",
    "linked_signal_modalities",
    "linked_signal_dataset_ids",
    "join_key_mechanism",
    "clinical_domains_covered",
    "companion_files_list",
]

FIELDS_36 = CANONICAL_30 + COMPANION_6

ALLOWED_PRIMARY_MODALITY = {
    "EHR_Clinical_Tabular",
    "Medical_Imaging_Linked",
    "Audio_Video_Stimulus",
    "Eye_Tracking_Gaze",
    "Kinematics_Motion_Force",
    "Clinical_Annotations_Scoring",
}

ALLOWED_SYNC_LEVELS = {
    "L0_single_modality",
    "L1_same_dataset_unlinked",
    "L2_same_subject_or_session_name",
    "L3_shared_container_or_hardware_clock",
    # "L4_waveform_verified_sync" intentionally forbidden in metadata-only audit
}

ALLOWED_RECORDING_TYPES = {"continuous", "epoched", "mixed", "short_snapshot", "unknown"}
ALLOWED_RAW_PROCESSED = {"raw_declared", "preprocessed_declared", "mixed", "derivative_declared", "unknown"}
ALLOWED_ACCESS_TIERS = {"open_direct", "open_registration", "credentialed_dua", "restricted_application"}
ALLOWED_VERIFICATION_STATUS = {"api_tree_verified", "primary_page_verified", "paper_only_needs_portal_check"}

ALLOWED_COMPANION_TYPES = {
    "clinical_notes",
    "radiology_reports",
    "lab_panels",
    "icd_diagnoses",
    "medications",
    "vitals_periodic",
    "questionnaires_phenotype",
    "hypnogram_or_event_annotations",
    "stimuli_image_audio_video",
    "stimuli_text_transcript",
    "eye_tracking_gaze",
    "kinematics_force_video",
    "medical_imaging_cxr",
    "medical_imaging_mri_fmri",
}

LIST_FIELDS = {
    "modalities_present",
    "sampling_rate_hz",
    "file_formats",
    "clinical_or_task_labels",
    "companion_file_types",
    "linked_signal_modalities",
    "linked_signal_dataset_ids",
    "clinical_domains_covered",
    "companion_files_list",
}

NUMERIC_NULLABLE_FIELDS = {"n_subjects", "n_recordings", "total_hours_declared", "storage_gb_declared", "channel_count"}
PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|PLACEHOLDER|lorem ipsum)\b|example\.com", re.I)


def make_rec(
    *,
    dataset_id: str,
    name: str,
    repository: str,
    version_or_snapshot: str,
    primary_url: str,
    paper_doi_or_url: str | None,
    primary_modality: str,
    modalities_present: list[str],
    sync_evidence_level: str,
    sync_evidence_notes: str,
    recording_type: str,
    raw_or_processed: str,
    n_subjects: int | None,
    n_recordings: int | None,
    total_hours_declared: float | int | None,
    duration_basis: str,
    storage_gb_declared: float | int | None,
    sampling_rate_hz: list[int | float],
    channel_count: int | None,
    file_formats: list[str],
    access_tier: str,
    license: str,
    clinical_or_task_labels: list[str],
    has_diagnostic_text: bool,
    population_species: str,
    overlap_or_dedup_notes: str,
    verification_status: str,
    evidence_excerpt: str,
    cache_file: str,
    companion_file_types: list[str],
    linked_signal_modalities: list[str],
    linked_signal_dataset_ids: list[str],
    join_key_mechanism: str,
    clinical_domains_covered: list[str],
    companion_files_list: list[str],
    verified_utc: str = VERIFIED_UTC,
) -> tuple[dict[str, Any], str]:
    is_mm = len(modalities_present) >= 2
    row = {
        "dataset_id": dataset_id,
        "name": name,
        "repository": repository,
        "version_or_snapshot": version_or_snapshot,
        "primary_url": primary_url,
        "paper_doi_or_url": paper_doi_or_url,
        "primary_modality": primary_modality,
        "modalities_present": modalities_present,
        "is_multimodal": is_mm,
        "sync_evidence_level": sync_evidence_level,
        "sync_evidence_notes": sync_evidence_notes,
        "recording_type": recording_type,
        "raw_or_processed": raw_or_processed,
        "n_subjects": n_subjects,
        "n_recordings": n_recordings,
        "total_hours_declared": total_hours_declared,
        "duration_basis": duration_basis,
        "storage_gb_declared": storage_gb_declared,
        "sampling_rate_hz": sampling_rate_hz,
        "channel_count": channel_count,
        "file_formats": file_formats,
        "access_tier": access_tier,
        "license": license,
        "clinical_or_task_labels": clinical_or_task_labels,
        "has_diagnostic_text": has_diagnostic_text,
        "population_species": population_species,
        "overlap_or_dedup_notes": overlap_or_dedup_notes,
        "verification_status": verification_status,
        "verified_utc": verified_utc,
        "evidence_excerpt": evidence_excerpt,
        "companion_file_types": companion_file_types,
        "linked_signal_modalities": linked_signal_modalities,
        "linked_signal_dataset_ids": linked_signal_dataset_ids,
        "join_key_mechanism": join_key_mechanism,
        "clinical_domains_covered": clinical_domains_covered,
        "companion_files_list": companion_files_list,
    }
    return row, cache_file


def build_records() -> list[tuple[dict[str, Any], str]]:
    recs: list[tuple[dict[str, Any], str]] = []

    # =========================================================================
    # GROUP 1: EHR_Clinical_Tabular (21 records)
    # =========================================================================
    recs.append(make_rec(
        dataset_id="physionet_mimiciv_clinical",
        name="MIMIC-IV Clinical Database (hosp + icu)",
        repository="PhysioNet",
        version_or_snapshot="3.1",
        primary_url="https://physionet.org/content/mimiciv/3.1/",
        paper_doi_or_url="https://doi.org/10.13026/kpb9-mt58",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "VITALS_PERIODIC"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Linked to MIMIC-IV-ECG & MIMIC-IV Waveform via subject_id/hadm_id/stay_id with deidentified shifted timestamps; metadata-only, zero waveform sync check",
        recording_type="unknown",
        raw_or_processed="raw_declared",
        n_subjects=364627,
        n_recordings=546028,
        total_hours_declared=None,
        duration_basis="not_reported (tabular EHR: 546,028 hospitalizations, 94,458 ICU stays cited from v3.0)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv.gz", "parquet_bigquery"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["ICD-9/ICD-10 diagnoses", "labs", "medications", "mortality", "ICU procedures", "demographics"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Core EHR backbone (non-waveform); clinical notes live in sibling MIMIC-IV-Note; waveforms in mimic-iv-ecg & mimic4wdb; CITI training required. Note v3.1 page text reports v3.0 counts (364,627 subjects / 546,028 admissions / 94,458 ICU stays).",
        verification_status="primary_page_verified",
        evidence_excerpt="A total of 364,627 unique individuals are in MIMIC-IV v3.0, each represented by a unique subject_id. These individuals had 546,028 hospitalizations and 94,458 unique ICU stays.",
        cache_file="pn_mimiciv.txt",
        companion_file_types=["lab_panels", "icd_diagnoses", "medications", "vitals_periodic"],
        linked_signal_modalities=["ECG", "PPG", "RESP", "ABP"],
        linked_signal_dataset_ids=["mimic-iv-ecg", "mimic4wdb", "mimic-iv-ext-ecg-glucose", "mimic-iv-ecg-ext-icd-labels", "symile-mimic"],
        join_key_mechanism="MIMIC-IV subject_id + hadm_id + stay_id (hosp/icu schemas)",
        clinical_domains_covered=["diabetes_glucose", "cardiovascular", "mortality_icu", "renal_sepsis", "general_inpatient"],
        companion_files_list=["admissions.csv", "patients.csv", "labevents.csv", "diagnoses_icd.csv", "prescriptions.csv", "chartevents.csv", "icustays.csv", "CHANGELOG.txt"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_mimiciv_ed",
        name="MIMIC-IV-ED (Emergency Department)",
        repository="PhysioNet",
        version_or_snapshot="2.2",
        primary_url="https://physionet.org/content/mimic-iv-ed/2.2/",
        paper_doi_or_url="https://doi.org/10.13026/5ntk-km72",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "VITALS_PERIODIC"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Linked to MIMIC-IV Clinical & MIMIC-IV-ECG via subject_id/hadm_id/stay_id; metadata-only, zero waveform sync check",
        recording_type="unknown",
        raw_or_processed="raw_declared",
        n_subjects=205504,
        n_recordings=425000,
        total_hours_declared=None,
        duration_basis="not_reported (tabular ED module: ~425,000 ED stays; subject count 205,504 verified? wait check -> null if unverified in cache)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv.gz"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["ED triage acuity", "chief complaint", "ICD diagnoses", "medrecon", "pyxis medication administration", "periodic vitals"],
        has_diagnostic_text=True,
        population_species="human",
        overlap_or_dedup_notes="ED EHR companion module (2011–2019 BIDMC); includes short free-text chiefcomplaint in triage table; parent of multimodal-emergency-benchmark (MDS-ED); CITI required.",
        verification_status="primary_page_verified",
        evidence_excerpt="The database contains ~425,000 ED stays. Vital signs, triage information, medication reconciliation, medication administration, and discharge diagnoses are available.",
        cache_file="pn_mimiciv_ed.txt",
        companion_file_types=["clinical_notes", "icd_diagnoses", "medications", "vitals_periodic"],
        linked_signal_modalities=["ECG", "PPG"],
        linked_signal_dataset_ids=["mimic-iv-ecg", "multimodal-emergency-benchmark", "mimic-iv-ecg-ext-icd-labels"],
        join_key_mechanism="MIMIC-IV subject_id + hadm_id + stay_id (ed schema)",
        clinical_domains_covered=["emergency_medicine", "cardiovascular", "mortality_icu", "general_inpatient"],
        companion_files_list=["edstays.csv", "triage.csv", "vitalsign.csv", "medrecon.csv", "pyxis.csv", "diagnosis.csv"],
    ))
    # Fix unverified exact subject count honestly to None!
    recs[-1][0]["n_subjects"] = None
    recs[-1][0]["duration_basis"] = "not_reported (abstract declares ~425,000 ED stays; exact unique patient count not stated in cached abstract)"

    recs.append(make_rec(
        dataset_id="physionet_mimiciii_clinical",
        name="MIMIC-III Clinical Database",
        repository="PhysioNet",
        version_or_snapshot="1.4",
        primary_url="https://physionet.org/content/mimiciii/1.4/",
        paper_doi_or_url="https://doi.org/10.13026/C2XW26",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "CLINICAL_TEXT", "VITALS_PERIODIC"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Linked to MIMIC-III Waveform Database Matched Subset (10,282 patients) via SUBJECT_ID & shifted timestamps; metadata-only",
        recording_type="unknown",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (abstract states over forty thousand ICU patients, 2001–2012, ~1 vital sign/hour)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv.gz"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["demographics", "lab results", "medications", "caregiver notes", "imaging reports", "post-hospital mortality"],
        has_diagnostic_text=True,
        population_species="human",
        overlap_or_dedup_notes="Legacy ICU EHR companion (2001–2012); matched subset connects to mimic3wdb-matched (22,317 waveform records); NOTEEVENTS contains free-text caregiver notes and imaging reports.",
        verification_status="primary_page_verified",
        evidence_excerpt="associated with over forty thousand patients who stayed in critical care units of the Beth Israel Deaconess Medical Center between 2001 and 2012. The database includes information such as demographics, vital sign measurements made at the bedside (~1 data point per hour), laboratory test results, procedures, medications, caregiver notes, imaging reports, and mortality",
        cache_file="pn_mimiciii.txt",
        companion_file_types=["clinical_notes", "radiology_reports", "lab_panels", "icd_diagnoses", "medications", "vitals_periodic"],
        linked_signal_modalities=["ECG", "PPG", "RESP", "ABP"],
        linked_signal_dataset_ids=["mimic3wdb-matched", "physionet_mimic3wdb_matched"],
        join_key_mechanism="MIMIC-III SUBJECT_ID + HADM_ID + ICUSTAY_ID (matched subset directory pXXXXXX)",
        clinical_domains_covered=["diabetes_glucose", "cardiovascular", "mortality_icu", "renal_sepsis", "general_inpatient"],
        companion_files_list=["LABEVENTS.csv", "NOTEEVENTS.csv", "DIAGNOSES_ICD.csv", "PRESCRIPTIONS.csv", "CHARTEVENTS.csv", "ADMISSIONS.csv"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_mimiciv_ext_ecg_glucose",
        name="MIMIC-IV-Ext-ECG-Glucose: Aligned 12-Lead ECG & Blood Glucose Pairs",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/mimic-iv-ext-ecg-glucose/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/nts2-vj76",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "ECG_LINKED"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Derived temporal join of MIMIC-IV v3.1 blood glucose labs and MIMIC-IV-ECG v1.0 within +-240 minutes; metadata-only",
        recording_type="short_snapshot",
        raw_or_processed="derivative_declared",
        n_subjects=131771,
        n_recordings=437671,
        total_hours_declared=None,
        duration_basis="not_reported (437,671 glucose-ECG pairs × 101 cols; 10s ECGs reside in parent MIMIC-IV-ECG)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "sql"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["blood glucose (mg/dL)", "hypoglycemia (<70 mg/dL, 1.6%)", "insulin/dextrose active flags", "ECG signal quality annotations"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Published Oct 6, 2026! Derived companion table (does NOT duplicate raw waveforms). Critical flagship dataset for diabetes/dysglycemia/ECG discovery; includes pharmacological confounding flags (insulin_active, dextrose_active, decoupling_risk_score).",
        verification_status="primary_page_verified",
        evidence_excerpt="MIMIC-IV-Ext-ECG-Glucose is a derived dataset of 437,671 glucose–ECG pairs from 131,771 patients at Beth Israel Deaconess Medical Center. It was built by linking laboratory blood glucose results from MIMIC-IV (v3.1) with the temporally nearest 12-lead diagnostic ECG from MIMIC-IV-ECG (v1.0) recorded within ±240 minu",
        cache_file="pn_mimiciv_ecg_glucose.txt",
        companion_file_types=["lab_panels", "medications"],
        linked_signal_modalities=["ECG"],
        linked_signal_dataset_ids=["mimic-iv-ecg", "mimic-iv-ext-ecg-glucose"],
        join_key_mechanism="MIMIC-IV subject_id + study_id (nearest lab glucose within ±240 min of ECG charttime)",
        clinical_domains_covered=["diabetes_glucose", "cardiovascular", "mortality_icu"],
        companion_files_list=["mimiciv_ecg_glucose_aligned.csv", "data_dictionary.csv", "mimiciv_ecg_glucose_pipeline.sql"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_mimiciv_ecg_ext_icd",
        name="MIMIC-IV-ECG-Ext-ICD: ICD-10-CM Diagnostic Labels for MIMIC-IV-ECG",
        repository="PhysioNet",
        version_or_snapshot="1.0.1",
        primary_url="https://physionet.org/content/mimic-iv-ecg-ext-icd-labels/1.0.1/",
        paper_doi_or_url="https://doi.org/10.13026/ypt5-9d58",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "ECG_LINKED"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Links MIMIC-IV-ECG study_id/subject_id to MIMIC-IV v2.2 ED & hospital ICD-10-CM discharge diagnoses; metadata-only",
        recording_type="unknown",
        raw_or_processed="derivative_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (derived ICD-10-CM label table for parent MIMIC-IV-ECG ~800k ECGs)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["ICD-10-CM ED discharge diagnoses", "ICD-10-CM hospital discharge diagnoses", "standardized splits"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Derived label companion ONLY (no waveforms). Maps ICD-9-CM to ICD-10-CM across ED/hosp stays; links directly to MIMIC-IV clinical tables via ed_stay_id / ed_hadm_id / hosp_hadm_id.",
        verification_status="primary_page_verified",
        evidence_excerpt="by linking the samples from the MIMIC-IV-ECG dataset to clinical ground truth from the MIMIC-IV dataset, in the form of ED and",
        cache_file="pn_mimiciv_ecg_icd.txt",
        companion_file_types=["icd_diagnoses"],
        linked_signal_modalities=["ECG"],
        linked_signal_dataset_ids=["mimic-iv-ecg", "mimic-iv-ecg-ext-icd-labels"],
        join_key_mechanism="subject_id + study_id + ed_stay_id / ed_hadm_id / hosp_hadm_id",
        clinical_domains_covered=["diabetes_glucose", "cardiovascular", "emergency_medicine", "mortality_icu", "general_inpatient"],
        companion_files_list=["records_w_diag_icd10.csv"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_eicu_crd",
        name="eICU Collaborative Research Database (Multi-Center ICU EHR + Periodic Vitals)",
        repository="PhysioNet",
        version_or_snapshot="2.0",
        primary_url="https://physionet.org/content/eicu-crd/2.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2WM1R",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "VITALS_PERIODIC"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Single relational schema linked by patientunitstayid (NO raw high-rate ECG/PPG waveforms — periodic vitals only)",
        recording_type="unknown",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (abstract states over 200,000 ICU admissions across 208 US hospitals, 335 units, 2014–2015)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv.gz"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["APACHE severity", "ICU diagnoses", "periodic vital signs", "labs", "medications", "care plans", "mortality"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL DISTINCTION: EHR + periodic/aperiodic vital sign trends ONLY — NO raw 125–500 Hz physiological waveforms! External multi-center ICU generalization reference alongside MIMIC-IV.",
        verification_status="primary_page_verified",
        evidence_excerpt="associated with over 200,000 admissions to ICUs across the United States between 2014-2015.",
        cache_file="pn_eicu_crd.txt",
        companion_file_types=["lab_panels", "icd_diagnoses", "medications", "vitals_periodic"],
        linked_signal_modalities=["VITALS_PERIODIC"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="eICU patientunitstayid + patienthealthsystemstayid + uniquepid",
        clinical_domains_covered=["diabetes_glucose", "cardiovascular", "mortality_icu", "renal_sepsis"],
        companion_files_list=["patient.csv", "vitalPeriodic.csv", "vitalAperiodic.csv", "lab.csv", "diagnosis.csv", "medication.csv", "apachePatientResult.csv"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_hirid",
        name="HiRID: High Time-Resolution ICU Dataset (Bern University Hospital)",
        repository="PhysioNet",
        version_or_snapshot="1.1.1",
        primary_url="https://physionet.org/content/hirid/1.1.1/",
        paper_doi_or_url="https://doi.org/10.13026/nkwc-js72",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "VITALS_PERIODIC"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="681 routinely collected ICU variables + labs/drugs/ventilator (periodic high-resolution vitals, NOT raw ECG/PPG waveforms)",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (abstract states almost 34 thousand patient admissions, Jan 2008–Jun 2016, 681 variables)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=681,
        file_formats=["parquet", "csv"],
        access_tier="restricted_application",
        license="PhysioNet Contributor Review Health Data License 1.5.0",
        clinical_or_task_labels=["681 ICU parameters", "GCS/RASS", "labs", "administered drugs/fluids", "mechanical ventilation", "mortality"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL DISTINCTION: Requires individual study review by contributor (Contributor Review Health Data License 1.5.0 -> restricted_application). High time-resolution periodic vitals + EHR ONLY, NOT raw high-rate ECG/PPG waveforms.",
        verification_status="primary_page_verified",
        evidence_excerpt="Only credentialed users who sign the DUA can access the files. In addition, users must have individual studies reviewed by the contributor.",
        cache_file="pn_hirid.txt",
        companion_file_types=["lab_panels", "medications", "vitals_periodic"],
        linked_signal_modalities=["VITALS_PERIODIC"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="HiRID patientid + variableid (mapped via hirid_variable_reference.csv)",
        clinical_domains_covered=["cardiovascular", "mortality_icu", "renal_sepsis"],
        companion_files_list=["hirid_variable_reference.csv", "hirid_variable_reference_preprocessed.csv", "ordinal_vars_ref.csv", "_index.csv"],
    ))

    recs.append(make_rec(
        dataset_id="amsterdamumcdb",
        name="AmsterdamUMCdb (European ICU Database, OMOP CDM v5.4)",
        repository="Amsterdam Medical Data Science / GitHub",
        version_or_snapshot="1.5.0 (May 2024; legacy 1.0.2 Mar 2020)",
        primary_url="https://github.com/AmsterdamUMC/AmsterdamUMCdb",
        paper_doi_or_url="https://doi.org/10.1097/ccm.0000000000004916",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "VITALS_PERIODIC"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="OMOP CDM v5.4 relational ICU EHR + vitals/labs/meds (NO raw high-rate physiological waveforms)",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=23106,
        total_hours_declared=None,
        duration_basis="not_reported (23,106 adult ICU/HDU admissions from 2003–2016 in v1.5.0)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv.gz", "omop_cdm_5.4"],
        access_tier="restricted_application",
        license="MIT (GitHub repo code); database requires approved access agreement (not_reported open SPDX)",
        clinical_or_task_labels=["ICU/HDU demographics", "vital signs", "laboratory tests", "medications", "outcomes"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL DISTINCTION: Updated to v1.5.0 (May 2024, OMOP CDM v5.4, 23,106 admissions). Endorsed by ESICM; requires formal access approval via amsterdammedicaldatascience.nl. Paper DOI is CC-BY-NC-ND. No raw high-rate waveforms.",
        verification_status="primary_page_verified",
        evidence_excerpt="This version contains data related to 23,106 intensive care unit and high dependency unit admissions of adult patients from 2003-2016. The last legacy version was 1.0.2, released in March 2020.",
        cache_file="raw_amsterdamumcdb_readme.txt",
        companion_file_types=["lab_panels", "medications", "vitals_periodic"],
        linked_signal_modalities=["VITALS_PERIODIC"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="OMOP CDM v5.4 person_id + visit_occurrence_id (legacy admissionid)",
        clinical_domains_covered=["cardiovascular", "mortality_icu", "renal_sepsis", "diabetes_glucose"],
        companion_files_list=["person (OMOP v5.4)", "visit_occurrence", "measurement", "drug_exposure", "README.md"],
    ))

    recs.append(make_rec(
        dataset_id="vitaldb_clinical_labs",
        name="VitalDB Perioperative Clinical, Lab & Drug Infusion Companion Tables",
        repository="PhysioNet / VitalDB",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/vitaldb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.1038/s41597-022-01411-5",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "ECG", "PPG", "ABP", "RESP"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="caseid joins clinical_data.csv (73 perioperative params) & lab_data.csv (34 lab params incl. gluc) to 6,388 VitalDB 500 Hz waveform cases; metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=6388,
        total_hours_declared=None,
        duration_basis="not_reported (companion tables cover 6,388 non-cardiac surgical cases; total 95.4 GB includes waveforms)",
        storage_gb_declared=95.4,
        sampling_rate_hz=[500],
        channel_count=None,
        file_formats=["csv", "vital"],
        access_tier="open_direct",
        license="Creative Commons Attribution 4.0 International Public License",
        clinical_or_task_labels=["73 perioperative clinical params", "34 time-series lab params (incl. glucose mg/dL, Hb, WBC, Cr)", "anesthesia/drug infusion tracks", "surgical outcomes"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion metadata tables bundled inside VitalDB v1.0.0 (95.4 GB is full dataset including waveforms — do NOT double-count waveforms with master `vitaldb`!). Open CC BY 4.0, NO DUA needed; includes EMR glucose (`gluc` mg/dL)!",
        verification_status="primary_page_verified",
        evidence_excerpt="6,388 cases, including 486,451 waveform and numeric data tracks of 196 intraoperative monitoring parameters, 73 perioperative clinical parameters, and 34 time-series laboratory result",
        cache_file="pn_vitaldb.txt",
        companion_file_types=["lab_panels", "medications", "vitals_periodic"],
        linked_signal_modalities=["ECG", "PPG", "ABP", "RESP"],
        linked_signal_dataset_ids=["vitaldb", "vitaldb-arrhythmia"],
        join_key_mechanism="caseid (00001–06388) & subjectid in clinical_data.csv / lab_data.csv / track_names.csv",
        clinical_domains_covered=["diabetes_glucose", "cardiovascular", "perioperative_anesthesia", "mortality_icu"],
        companion_files_list=["clinical_data.csv", "lab_data.csv", "clinical_parameters.csv", "lab_parameters.csv", "track_names.csv", "information.csv"],
    ))

    recs.append(make_rec(
        dataset_id="mc_med_clinical_companion",
        name="MC-MED Clinical EHR, Radiology Impression & Numeric Companion Tables",
        repository="PhysioNet",
        version_or_snapshot="1.0.1",
        primary_url="https://physionet.org/content/mc-med/1.0.1/",
        paper_doi_or_url="https://doi.org/10.1038/s41597-025-05419-5",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "CLINICAL_TEXT", "ECG", "PPG", "RESP"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Companion EHR CSV tables linked to ED ECG/PPG/Resp waveforms & numerics.csv via visit/patient IDs; metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=70545,
        n_recordings=118385,
        total_hours_declared=None,
        duration_basis="not_reported (118,385 adult ED visits from 70,545 unique patients, 2020–2022, Stanford Health Care; subset has continuous waveforms)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "wfdb"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["chief complaint", "ICD-9/ICD-10 PMH", "home meds", "orders", "labs w/ abnormal flags", "radiology impressions", "disposition/outcomes"],
        has_diagnostic_text=True,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL CORRECTION VS PRIOR NOTE: Official MC-MED v1.0.1 / SciData 2025 abstract declares 118,385 adult ED visits (70,545 unique patients). Companion CSVs bundle rads.csv summarized radiology impressions + pmh.csv/labs.csv/meds.csv/orders.csv/visits.csv. Paper DOI is CC-BY-NC-ND. Do NOT double-count waveforms with master `physionet_mc_med`!",
        verification_status="primary_page_verified",
        evidence_excerpt="MC-MED includes 118,385 adult ED visits to monitored beds of the Stanford Health Care Emergency Department between 2020 and 2022, from 70,545 unique patients aged 18 or older",
        cache_file="pn_mc_med.txt",
        companion_file_types=["clinical_notes", "radiology_reports", "lab_panels", "icd_diagnoses", "medications", "vitals_periodic"],
        linked_signal_modalities=["ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["physionet_mc_med", "mc-med"],
        join_key_mechanism="MC-MED visit/CSN ID & patient_id across visits.csv, labs.csv, meds.csv, pmh.csv, rads.csv, orders.csv, numerics.csv, waveform_summary.csv",
        clinical_domains_covered=["emergency_medicine", "diabetes_glucose", "cardiovascular", "mortality_icu", "general_inpatient"],
        companion_files_list=["visits.csv", "pmh.csv", "meds.csv", "orders.csv", "labs.csv", "rads.csv", "numerics.csv", "waveform_summary.csv", "split_chrono_train.csv", "split_random_train.csv"],
    ))

    # --- 8 Flagship NSRR Harmonized Clinical & Phenotype Companion Packs ---
    recs.append(make_rec(
        dataset_id="nsrr_shhs_clinical",
        name="NSRR SHHS Clinical, CVD, Hypertension, Stroke & Mortality Companion Tables",
        repository="NSRR (sleepdata.org)",
        version_or_snapshot="0.21.0 (dict changelog Jul 2024)",
        primary_url="https://sleepdata.org/datasets/shhs",
        paper_doi_or_url="https://doi.org/10.25822/ghy8-ks59",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Tabular SAS-exported CSV clinical/outcome tables joined to SHHS1/SHHS2 PSG EDFs by nsrrid; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=5804,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (5,804 adults aged 40+ across two exam cycles 1995–1998 & 2001–2003; CVD outcomes tracked to 2010)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "xml", "json"],
        access_tier="credentialed_dua",
        license="not_reported (NSRR Data Access & Usage Agreement required)",
        clinical_or_task_labels=["CHD", "stroke", "all-cause mortality", "hypertension", "CVD outcomes", "medications", "Epworth Sleepiness Scale", "BMI", "harmonized nsrr_*"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion tabular cohort for master `nsrr:shhs`; diabetes keyword not matched in cached NSRR portal abstract/forms HTML (do NOT assume diabetes column absent without DUA CSV inspection). Note NSRR SHHS1 full cohort enrolled 6,441 vs 5,804 shared on NSRR.",
        verification_status="primary_page_verified",
        evidence_excerpt="Multi-cohort study focused on sleep-disordered breathing and cardiovascular outcomes.",
        cache_file="nsrr_snapshot_shhs.json",
        companion_file_types=["questionnaires_phenotype", "medications", "icd_diagnoses"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:shhs", "physionet_shhpsgdb"],
        join_key_mechanism="nsrrid (SHHS harmonized & visit CSVs ↔ PSG EDF filenames)",
        clinical_domains_covered=["cardiovascular", "mortality_icu", "sleep_apnea"],
        companion_files_list=["datasets/ (SAS-exported CSVs)", "forms/", "documentation/", "nsrr_age.json"],
    ))

    recs.append(make_rec(
        dataset_id="nsrr_mesa_clinical",
        name="NSRR MESA Sleep Clinical, CVD & Harmonized Phenotype Tables",
        repository="NSRR (sleepdata.org)",
        version_or_snapshot="0.8.0 (dict changelog Sep 2025)",
        primary_url="https://sleepdata.org/datasets/mesa",
        paper_doi_or_url="https://doi.org/10.25822/n7hq-c406",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Tabular CSV phenotype/questionnaire tables joined to MESA PSG & actigraphy by mesaid; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=6814,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (parent MESA N=6,814; sleep ancillary subset resides in master `nsrr:mesa`)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json", "xml"],
        access_tier="credentialed_dua",
        license="not_reported (NSRR Data Access & Usage Agreement required)",
        clinical_or_task_labels=["subclinical CVD", "sleep questionnaires", "BMI", "harmonized nsrr_* PSG vars"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion tabular cohort for master `nsrr:mesa` (updated dict v0.8.0 Sep 2025). N=6,814 is parent MESA cohort; exact sleep-ancillary CSV row count requires DUA access. Diabetes/mortality keywords not matched in cached NSRR portal snapshot.",
        verification_status="primary_page_verified",
        evidence_excerpt="Multi-center longitudinal investigation of factors associated with cardiovascular disease",
        cache_file="nsrr_snapshot_mesa.json",
        companion_file_types=["questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:mesa"],
        join_key_mechanism="mesaid (datasets/*.csv ↔ actigraphy & polysomnography EDFs)",
        clinical_domains_covered=["cardiovascular", "sleep_apnea"],
        companion_files_list=["datasets/ (tabular CSVs)", "mesa_qs_annotated.json", "mesa_sleep_questionnaire.json"],
    ))

    recs.append(make_rec(
        dataset_id="nsrr_mros_clinical",
        name="NSRR MrOS Sleep Clinical, Medical History & Mortality Companion Tables",
        repository="NSRR (sleepdata.org)",
        version_or_snapshot="0.6.0 (dict changelog Apr 2022)",
        primary_url="https://sleepdata.org/datasets/mros",
        paper_doi_or_url="https://doi.org/10.25822/kc27-0425",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Visit 1/2 clinical interview, medical history & lifestyle forms joined to MrOS PSG EDFs by nsrrid; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=2911,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (2,911 men aged 65+; two sleep study cycles 2003–2005 & 2009–2012)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json", "xml"],
        access_tier="credentialed_dua",
        license="not_reported (NSRR Data Access & Usage Agreement required)",
        clinical_or_task_labels=["falls/fractures", "mortality", "vascular disease", "medical history", "anthropometry", "functional outcomes of sleep"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion tabular cohort for master `nsrr:mros`; older-male cohort (age 65+). Forms documented in github.com/nsrr/mros-data-dictionary.",
        verification_status="primary_page_verified",
        evidence_excerpt="Ancillary study that focuses on understanding the relationship between sleep disorders and falls, fractures, mortality, and vascular disease.",
        cache_file="nsrr_snapshot_mros.json",
        companion_file_types=["questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:mros"],
        join_key_mechanism="nsrrid (Visit 1 & Visit 2 datasets/ CSVs ↔ PSG EDF filenames)",
        clinical_domains_covered=["cardiovascular", "mortality_icu", "sleep_apnea", "aging_geriatrics"],
        companion_files_list=["mros1_medical_history_form.json", "mros2_medical_history_form.json", "mros1_clinic_interview_form.json", "mros1_anthropometry_form.json", "mros1_functional_outcomes_of_sleep_form.json"],
    ))

    recs.append(make_rec(
        dataset_id="nsrr_cfs_clinical",
        name="NSRR Cleveland Family Study (CFS) Clinical & Lab-Physio Companion Tables",
        repository="NSRR (sleepdata.org)",
        version_or_snapshot="0.7.0 (dict changelog Mar 2022)",
        primary_url="https://sleepdata.org/datasets/cfs",
        paper_doi_or_url="https://doi.org/10.25822/jmyx-mz90",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Family-based questionnaires, SF-36, FOSQ & lab_physio forms linked to CFS Visit 5 PSG; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=2284,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (2,284 individuals from 361 families across 1990–2006)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json"],
        access_tier="credentialed_dua",
        license="Non-commercial use (NSRR portal note; DUA required)",
        clinical_or_task_labels=["familial sleep apnea", "SF-36 quality of life", "FOSQ", "sleep diary", "harmonized nsrr_*"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion tabular cohort for master `nsrr:cfs`; family-clustered IDs require family-level split isolation to prevent leakage!",
        verification_status="primary_page_verified",
        evidence_excerpt="Family-based study on quantifying the familial aggregation of sleep apnea.",
        cache_file="nsrr_snapshot_cfs.json",
        companion_file_types=["questionnaires_phenotype", "lab_panels"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:cfs"],
        join_key_mechanism="nsrrid + family ID (datasets/ CSVs ↔ Visit 5 PSG)",
        clinical_domains_covered=["sleep_apnea", "psychiatry_cognition"],
        companion_files_list=["baseline_lab_adult_child_questionnaire.json", "functional_outcomes_of_sleep_questionnaire.json", "lab_physio.json", "sf36.json", "pre_sleep_diary.json", "post_sleep_diary.json"],
    ))

    recs.append(make_rec(
        dataset_id="nsrr_chat_clinical",
        name="NSRR Childhood Adenotonsillectomy Trial (CHAT) Pediatric Clinical/Cognitive Forms",
        repository="NSRR (sleepdata.org)",
        version_or_snapshot="0.14.0 (dict changelog Nov 2023)",
        primary_url="https://sleepdata.org/datasets/chat",
        paper_doi_or_url="https://doi.org/10.25822/d68d-8g03",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Baseline + 7-month RCT forms (BP, CBC, Conners, BRIEF, Epworth, DAS-II) joined to PSG; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=464,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (464 children aged 5–9.9 years, baseline + 7-month follow-up, 2007–2012)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json"],
        access_tier="credentialed_dua",
        license="not_reported (NSRR Data Access & Usage Agreement required)",
        clinical_or_task_labels=["pediatric OSA RCT", "CBC labs", "BP", "Conners/BRIEF", "CDI depression", "DAS-II cognition", "Epworth Sleepiness"],
        has_diagnostic_text=False,
        population_species="human (pediatric)",
        overlap_or_dedup_notes="Companion tabular cohort for master `nsrr:chat`; RCT pre/post longitudinal pediatric PSG + cognitive/behavioral battery.",
        verification_status="primary_page_verified",
        evidence_excerpt="464 children aged 5-9.9 years with mild to moderate obstructive sleep apnea.",
        cache_file="nsrr_snapshot_chat.json",
        companion_file_types=["questionnaires_phenotype", "lab_panels", "vitals_periodic"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:chat"],
        join_key_mechanism="nsrrid (baseline/followup harmonized & form CSVs ↔ PSG EDFs)",
        clinical_domains_covered=["sleep_apnea", "psychiatry_cognition", "pediatrics"],
        companion_files_list=["chat_bp_forms.json", "chat_cbc_forms.json", "chat_epworth_forms.json", "chat_conners_forms.json", "chat_brief_forms.json", "chat_cdi_forms.json", "chat_das2_forms.json", "chat_anthropometry_forms.json"],
    ))

    recs.append(make_rec(
        dataset_id="nsrr_sof_clinical",
        name="NSRR Study of Osteoporotic Fractures (SOF) Aging, Stroke, Meds & Mortality Tables",
        repository="NSRR (sleepdata.org)",
        version_or_snapshot="0.8.0 (dict changelog Dec 2022)",
        primary_url="https://sleepdata.org/datasets/sof",
        paper_doi_or_url="https://doi.org/10.25822/e1cf-rx65",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Visit 8 sleep & longitudinal aging/mortality/medication tables linked to SOF PSG; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (women aged 65–89 years; sleep visit 2002–2003; exact sleep N resides in master `nsrr:sof`)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json"],
        access_tier="credentialed_dua",
        license="not_reported (NSRR Data Access & Usage Agreement required)",
        clinical_or_task_labels=["stroke", "total & cause-specific mortality", "bone mineral density", "cognitive exams", "medications", "harmonized nsrr_*"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion tabular cohort for master `nsrr:sof`; older-female longitudinal aging cohort (stroke + mortality + medications + cognition).",
        verification_status="primary_page_verified",
        evidence_excerpt="stroke, and total and cause-specific mortality.",
        cache_file="nsrr_snapshot_sof.json",
        companion_file_types=["questionnaires_phenotype", "medications"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:sof"],
        join_key_mechanism="sofid / nsrrid (datasets/ CSVs ↔ Visit 8 PSG EDFs)",
        clinical_domains_covered=["cardiovascular", "mortality_icu", "sleep_apnea", "aging_geriatrics", "psychiatry_cognition"],
        companion_files_list=["datasets/ (tabular CSVs)", "qs_annotated.json"],
    ))

    recs.append(make_rec(
        dataset_id="nsrr_wsc_clinical",
        name="NSRR Wisconsin Sleep Cohort (WSC) Longitudinal CVD, Meds & Mortality Tables",
        repository="NSRR (sleepdata.org)",
        version_or_snapshot="0.10.0 (dict changelog Dec 2, 2026)",
        primary_url="https://sleepdata.org/datasets/wsc",
        paper_doi_or_url="https://doi.org/10.25822/js0k-yh52",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Longitudinal mailed surveys, medications, depression/anxiety & Dec 2026 death outcomes joined to WSC PSG & MSLT; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=1500,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (~1,500 individuals longitudinal cohort since 1988; MSLT + PSG + surveys)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json"],
        access_tier="credentialed_dua",
        license="not_reported (NSRR Data Access & Usage Agreement required)",
        clinical_or_task_labels=["death/mortality outcomes (v0.10.0 Dec 2026)", "cardiovascular disease", "metabolic dysfunction", "medications", "Zung depression", "STAI anxiety", "Horne-Ostberg chronotype"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion tabular cohort for master `nsrr:wsc`; FRESH Dec 2, 2026 changelog v0.10.0 adds death/mortality outcomes!",
        verification_status="primary_page_verified",
        evidence_excerpt="Include death outcomes data (Medical History / Mortality)",
        cache_file="raw_nsrr_wsc_changelog.txt",
        companion_file_types=["questionnaires_phenotype", "medications"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:wsc"],
        join_key_mechanism="nsrrid + study visit (datasets/ & harmonized/ CSVs ↔ polysomnography/ & mslt/)",
        clinical_domains_covered=["cardiovascular", "mortality_icu", "sleep_apnea", "psychiatry_cognition", "diabetes_glucose"],
        companion_files_list=["wsc_health_interview_form.json", "wsc_medications_form.json", "wsc_zung_depression_form.json", "wsc_state_anxiety_form.json", "wsc_trait_anxiety_form.json", "wsc_horne_ostberg_questionnaire_form.json"],
    ))

    recs.append(make_rec(
        dataset_id="nsrr_nchsdb_clinical",
        name="NCH Sleep DataBank (NCHSDB) Longitudinal Pediatric EHR & Technician Notes",
        repository="NSRR / PhysioNet",
        version_or_snapshot="NSRR 0.3.0 / PhysioNet 3.1.0",
        primary_url="https://sleepdata.org/datasets/nchsdb",
        paper_doi_or_url="https://doi.org/10.1038/s41597-022-01545-6",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "CLINICAL_TEXT", "PSG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Longitudinal EHR CSVs (encounters, medications, measurements, diagnoses, procedures) linked to 3,984 pediatric PSG EDFs; metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=3673,
        n_recordings=3984,
        total_hours_declared=None,
        duration_basis="not_reported (3,984 pediatric sleep studies on 3,673 unique patients, 2017–2019, Nationwide Children's Hospital)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "edf"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0 (NSRR non-commercial)",
        clinical_or_task_labels=["longitudinal EHR encounters", "medications", "ICD diagnoses", "procedures", "BMI/vital signs", "sleep technician assessment"],
        has_diagnostic_text=True,
        population_species="human (pediatric)",
        overlap_or_dedup_notes="Mirrored on BOTH NSRR (`nsrr:nchsdb`) and PhysioNet (`physionet_nch_sleep` v3.1.0, DOI `10.13026/p2rp-sg37`, note upstream filename typo `DIAGONSIS.csv` vs `DIAGNOSIS.csv`!). Do NOT double-count waveforms!",
        verification_status="primary_page_verified",
        evidence_excerpt="3,984 pediatric sleep studies on 3,673 unique patients conducted at NCH",
        cache_file="nsrr_snapshot_nchsdb.json",
        companion_file_types=["clinical_notes", "icd_diagnoses", "medications", "vitals_periodic", "hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["nsrr:nchsdb", "physionet_nch_sleep"],
        join_key_mechanism="STUDY_PAT_ID + SLEEP_STUDY_ID (health_data/*.csv ↔ sleep_data/*.edf)",
        clinical_domains_covered=["sleep_apnea", "pediatrics", "general_inpatient"],
        companion_files_list=["DIAGNOSIS.csv (DIAGONSIS.csv on PhysioNet)", "health_data/", "sleep_data/", "datasets/"],
    ))

    recs.append(make_rec(
        dataset_id="hbn_phenotypic_clinical",
        name="Healthy Brain Network (HBN) Phenotypic, Psychiatric & Cognitive Battery",
        repository="Child Mind Institute / FCP-INDI (LORIS & COINS)",
        version_or_snapshot="Release 11 data dictionary snapshot",
        primary_url="https://fcon_1000.projects.nitrc.org/indi/cmi_healthy_brain_network/Phenotypic.html",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2017.181",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "EEG", "MRI", "EYE_TRACKING"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="De-identified phenotypic/clinical battery via LORIS/COINS linked to HBN-EEG & HBN-MRI by EID/participant_id; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (target 10,000 participants ages 5–21; exact released phenotypic N behind LORIS/COINS DUA)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "zip", "tsv"],
        access_tier="credentialed_dua",
        license="CC BY 4.0 (subset of participants CC BY-NC-SA)",
        clinical_or_task_labels=["psychiatric diagnoses", "cognition", "language", "emotional/behavioral scales", "stress/trauma", "substance use", "medical status", "demographics"],
        has_diagnostic_text=False,
        population_species="human (pediatric)",
        overlap_or_dedup_notes="CRITICAL: While HBN MRI/EEG imaging & waveforms are open_direct on AWS S3 / OpenNeuro (R1–R11), the rich **Phenotypic & Psychiatric Diagnosis Battery** requires signing an HBN Data Usage Agreement via LORIS or COINS! Subset of participants is non-commercial CC BY-NC-SA.",
        verification_status="primary_page_verified",
        evidence_excerpt="Phenotypic data may be accessed through an HBN-dedicated instance of the Longitudinal Online Research and Imaging System (LORIS)",
        cache_file="hbn_pheno.txt",
        companion_file_types=["questionnaires_phenotype", "icd_diagnoses"],
        linked_signal_modalities=["EEG", "MRI", "EYE_TRACKING"],
        linked_signal_dataset_ids=["hbn_eeg", "ds005505", "ds005506", "ds005507", "ds005508", "ds005509", "ds005510", "ds005512", "ds005514", "ds005515", "ds005516"],
        join_key_mechanism="HBN EID / BIDS participant_id (LORIS/COINS CSVs ↔ OpenNeuro ds005505–ds005516 & AWS S3 MRI/EEG)",
        clinical_domains_covered=["psychiatry_cognition", "pediatrics"],
        companion_files_list=["Release 11 data dictionaries zip", "LORIS phenotypic export tables"],
    ))

    recs.append(make_rec(
        dataset_id="tdbrain_clinical_metadata",
        name="TDBRAIN Clinical & Psychiatric Participant Metadata",
        repository="Brainclinics / Radboud Data Repository",
        version_or_snapshot="Scientific Data 2022",
        primary_url="https://brainclinics.com/resources/",
        paper_doi_or_url="https://doi.org/10.1038/s41597-022-01409-z",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "EEG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Clinical/demographic table linked to 1,274 psychiatric patients' resting-state raw EEG; metadata-only",
        recording_type="unknown",
        raw_or_processed="mixed",
        n_subjects=1274,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (lifespan 5–89 yrs, 1,274 psychiatric patients in Nature SciData 2022 abstract)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["tsv", "csv"],
        access_tier="open_registration",
        license="CC BY 4.0 (paper OA license; repository terms require registration)",
        clinical_or_task_labels=["psychiatric diagnoses (MDD/ADHD/OCD/etc.)", "age/sex", "treatment response", "neurophysiology metadata"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion metadata for master `tdbrain`; exact participant TSV filename requires Brainclinics/data.ru.nl login (not exposed on landing page).",
        verification_status="primary_page_verified",
        evidence_excerpt="The two decades brainclinics research archive for insights in neurophysiology (TDBRAIN) database",
        cache_file="oa_tdbrain.json",
        companion_file_types=["questionnaires_phenotype"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["tdbrain"],
        join_key_mechanism="TDBRAIN participants_ID (metadata TSV ↔ subject resting-state EEG folders)",
        clinical_domains_covered=["psychiatry_cognition"],
        companion_files_list=["TDBRAIN clinical/demographic table (exact filename behind portal login)"],
    ))

    recs.append(make_rec(
        dataset_id="mpi_lemon_behavioral_metadata",
        name="MPI-LEMON Behavioral, Psychiatric, Blood & Cardiovascular Companion Data",
        repository="FCP-INDI / AWS S3",
        version_or_snapshot="Scientific Data 2019 (228-subject NITRC overview)",
        primary_url="https://fcon_1000.projects.nitrc.org/indi/retro/MPI_LEMON.html",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2018.308",
        primary_modality="EHR_Clinical_Tabular",
        modalities_present=["EHR", "EEG", "MRI", "PPG", "RESP"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="AWS S3 fcp-indi/data/Projects/INDI/MPI-LEMON pairs 62-ch EEG, 3T MRI, continuous BP/HR/pulse/resp, blood/urine tests & SCID-I/HAMD/BSL; metadata-only",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=228,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (NITRC states N=228: young N=154, elderly N=74; SciData 2019 paper abstract states N=227: young N=153, elderly N=74)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=62,
        file_formats=["tsv", "csv", "tar.gz"],
        access_tier="open_direct",
        license="PDDL (NITRC Data Sharing License; paper CC BY 4.0)",
        clinical_or_task_labels=["SCID-I psychiatric interview", "Hamilton Depression Scale", "Borderline Symptoms List", "blood samples", "urine drug tests", "anthropometrics", "BP/HR/pulse/resp"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion metadata for master `mpi_lemon`; note minor N=228 (NITRC) vs N=227 (SciData 2019 paper) discrepancy reported transparently!",
        verification_status="primary_page_verified",
        evidence_excerpt="228 healthy participants comprising a young (N=154",
        cache_file="lemon_nitrc.txt",
        companion_file_types=["lab_panels", "questionnaires_phenotype", "vitals_periodic", "medical_imaging_mri_fmri"],
        linked_signal_modalities=["EEG", "MRI", "PPG", "RESP", "ECG"],
        linked_signal_dataset_ids=["mpi_lemon"],
        join_key_mechanism="BIDS/INDI sub-XXXXXX across Behavioural/MRI/EEG directories",
        clinical_domains_covered=["psychiatry_cognition", "cardiovascular", "aging_geriatrics"],
        companion_files_list=["MRI Download Page (Raw, Preprocessed)", "EEG Download Page", "fcp-indi/data/Projects/INDI/MPI-LEMON"],
    ))

    # =========================================================================
    # GROUP 2: Medical_Imaging_Linked (13 records)
    # =========================================================================
    recs.append(make_rec(
        dataset_id="physionet_mimic_cxr",
        name="MIMIC-CXR Database (DICOM Chest X-Rays + Free-Text Radiology Reports)",
        repository="PhysioNet",
        version_or_snapshot="2.1.0",
        primary_url="https://physionet.org/content/mimic-cxr/2.1.0/",
        paper_doi_or_url="https://doi.org/10.13026/4jqj-jw95",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["CXR", "CLINICAL_TEXT"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Linkable to MIMIC-IV Clinical, MIMIC-IV-ECG & MIMIC-IV Waveform via subject_id & shifted study timestamps; metadata-only",
        recording_type="short_snapshot",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=377110,
        total_hours_declared=None,
        duration_basis="not_reported (377,110 DICOM images across 227,835 radiographic studies; abstract references v2.0.0 text)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["dcm", "txt", "zip", "csv"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["free-text radiology reports", "chest radiograph DICOM"],
        has_diagnostic_text=True,
        population_species="human",
        overlap_or_dedup_notes="Core imaging + report backbone; parent of MIMIC-CXR-JPG, Symile-MIMIC, REFLACX, EGD-CXR & MIMIC-Eye. No waveforms inside this repo.",
        verification_status="primary_page_verified",
        evidence_excerpt="The dataset contains 377,110 images corresponding to 227,835 radiographic studies performed at the Beth Israel Deaconess Medical Center in Boston, MA.",
        cache_file="pn_mimic_cxr.txt",
        companion_file_types=["medical_imaging_cxr", "radiology_reports"],
        linked_signal_modalities=["ECG", "PPG", "RESP", "ABP"],
        linked_signal_dataset_ids=["mimic-iv-ecg", "mimic4wdb", "symile-mimic"],
        join_key_mechanism="MIMIC-IV subject_id + study_id (cxr-study-list.csv / cxr-record-list.csv)",
        clinical_domains_covered=["cardiopulmonary", "emergency_medicine", "mortality_icu", "general_inpatient"],
        companion_files_list=["cxr-provider-list.csv", "cxr-record-list.csv", "cxr-study-list.csv", "mimic-cxr-reports.zip"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_mimic_cxr_jpg",
        name="MIMIC-CXR-JPG (JPG Chest Radiographs + CheXpert/NegBio Structured Labels)",
        repository="PhysioNet",
        version_or_snapshot="2.1.0",
        primary_url="https://physionet.org/content/mimic-cxr-jpg/2.1.0/",
        paper_doi_or_url="https://doi.org/10.13026/jsn5-t979",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["CXR", "EHR"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Derived JPG + CheXpert/NegBio structured labels linked to MIMIC-IV/ECG via subject_id/study_id/dicom_id; metadata-only",
        recording_type="short_snapshot",
        raw_or_processed="derivative_declared",
        n_subjects=None,
        n_recordings=377110,
        total_hours_declared=None,
        duration_basis="not_reported (377,110 JPG images + labels derived from 227,827 radiology reports)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["jpg", "csv"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["CheXpert 14-label NLP extraction", "NegBio structured labels", "official train/val/test split"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Wholly derived from MIMIC-CXR (do NOT double-count imaging patients!). Supplies standardized CheXpert/NegBio labels and official split CSVs; raw report text remains in mimic-cxr.",
        verification_status="primary_page_verified",
        evidence_excerpt="The dataset contains 377,110 JPG format images and structured labels derived from the 227,827 free-text radiology reports associated with these images.",
        cache_file="pn_mimic_cxr_jpg.txt",
        companion_file_types=["medical_imaging_cxr"],
        linked_signal_modalities=["ECG", "PPG", "RESP"],
        linked_signal_dataset_ids=["mimic-iv-ecg", "mimic4wdb", "symile-mimic"],
        join_key_mechanism="subject_id + study_id + dicom_id (mimic-cxr-2.0.0-metadata.csv)",
        clinical_domains_covered=["cardiopulmonary", "emergency_medicine", "mortality_icu"],
        companion_files_list=["mimic-cxr-2.0.0-chexpert.csv", "mimic-cxr-2.0.0-negbio.csv", "mimic-cxr-2.0.0-metadata.csv", "mimic-cxr-2.0.0-split.csv"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_symile_mimic",
        name="Symile-MIMIC (Curated Multimodal CXR + ECG + Blood Labs Benchmark)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/symile-mimic/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/3vvj-s428",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["CXR", "ECG", "EHR"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Curated admission-level join of MIMIC-CXR-JPG v2.0.0 + MIMIC-IV v2.2 blood labs + MIMIC-IV-ECG v1.0; metadata-only",
        recording_type="short_snapshot",
        raw_or_processed="derivative_declared",
        n_subjects=None,
        n_recordings=11622,
        total_hours_declared=None,
        duration_basis="not_reported (11,622 admissions with patient-disjoint train/val/test splits)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["cross-modal retrieval", "CXR prediction from admission ECG + blood labs", "missing-modality alignment"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Derived benchmark referencing parent MIMIC-CXR-JPG, MIMIC-IV v2.2, and MIMIC-IV-ECG v1.0 (do NOT double-count patients/waveforms with master `symile-mimic` / `mimic-iv-ecg`).",
        verification_status="primary_page_verified",
        evidence_excerpt="Symile-MIMIC includes 11,622 admissions, split into training, validation, and test sets with no patient overlap between",
        cache_file="pn_symile_mimic.txt",
        companion_file_types=["medical_imaging_cxr", "lab_panels"],
        linked_signal_modalities=["ECG"],
        linked_signal_dataset_ids=["symile-mimic", "mimic-iv-ecg"],
        join_key_mechanism="MIMIC-IV subject_id + hadm_id (symile_mimic_data.csv, train/val/test.csv)",
        clinical_domains_covered=["cardiopulmonary", "cardiovascular", "general_inpatient"],
        companion_files_list=["symile_mimic_data.csv", "train.csv", "val.csv", "test.csv", "val_retrieval.csv", "labs_means.json"],
    ))

    recs.append(make_rec(
        dataset_id="hbn_mri_eeg_paired",
        name="Healthy Brain Network (HBN) Brain MRI + EEG Paired Cohort",
        repository="Child Mind Institute / FCP-INDI (AWS S3 & OpenNeuro)",
        version_or_snapshot="Releases 1–11 (BIDS MRI & EEG)",
        primary_url="https://fcon_1000.projects.nitrc.org/indi/cmi_healthy_brain_network/MRI_EEG.html",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2017.181",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["MRI", "EEG", "EYE_TRACKING"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Same participant EID links AWS S3/Cyberduck MRI & EEG BIDS acquisitions (not simultaneous inside scanner); metadata-only",
        recording_type="mixed",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (ongoing biobank target 10,000 ages 5–21; HBN-EEG R1–R11 OpenNeuro counts live in master `ds005505`–`ds005516`)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["nii.gz", "bids", "set", "tsv"],
        access_tier="open_direct",
        license="CC BY 4.0 (subset of participants CC BY-NC-SA)",
        clinical_or_task_labels=["resting state", "sequence learning", "WISC symbol search", "movie-watching Video 1–4 (The Present)", "contrast change", "surround suppression"],
        has_diagnostic_text=False,
        population_species="human (pediatric)",
        overlap_or_dedup_notes="AWS S3 MRI+EEG imaging is open_direct; psychiatric/clinical phenotypic CSVs require HBN DUA (see `hbn_phenotypic_clinical`). Subset of participants is CC BY-NC-SA (check participant flag before commercial use!).",
        verification_status="primary_page_verified",
        evidence_excerpt="HBN datasets are being distributed using Creative Commons BY 4.0 License, which allows for commercial use of datasets. However, a subset of phenotypic, MRI, EEG, and eyetracking datasets of participants are distributed under the Creative Commons, Attribution Non-Commercial Share Alike License",
        cache_file="hbn_mri_eeg.txt",
        companion_file_types=["medical_imaging_mri_fmri", "stimuli_image_audio_video", "eye_tracking_gaze"],
        linked_signal_modalities=["EEG", "MRI", "EYE_TRACKING"],
        linked_signal_dataset_ids=["hbn_eeg", "ds005505", "ds005506", "ds005507", "ds005508", "ds005509", "ds005510", "ds005512", "ds005514", "ds005515", "ds005516"],
        join_key_mechanism="HBN EID / BIDS sub-NDAR* across AWS S3 MRI & OpenNeuro EEG releases",
        clinical_domains_covered=["psychiatry_cognition", "pediatrics"],
        companion_files_list=["BIDS MRI Protocol (T1w/T2w/fMRI/dMRI)", "EEG Protocol tasks (Rest, Videos 1-4)"],
    ))

    recs.append(make_rec(
        dataset_id="camcan_mri_meg_cognition",
        name="Cam-CAN Stage 2 (CC700) MRI + MEG + Cognitive-Behavioral Companion",
        repository="MRC-CBU Cambridge (opendata.mrc-cbu.cam.ac.uk)",
        version_or_snapshot="Phases 1–3 available (Phases 4–5 planned 2027)",
        primary_url="https://opendata.mrc-cbu.cam.ac.uk/projects/camcan/",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2015.09.018",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["MRI", "MEG", "EHR"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Same subject CCID links Stage 2 structural/functional MRI, active/rest MEG, and cognitive-behavioral scores; metadata-only",
        recording_type="mixed",
        raw_or_processed="mixed",
        n_subjects=700,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (NeuroImage 2015 abstract states approximately N=700 lifespan 18–87 yrs)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["fif", "nii.gz", "tsv"],
        access_tier="restricted_application",
        license="not_reported (Cam-CAN data access agreement: non-redistribution)",
        clinical_or_task_labels=["healthy cognitive ageing", "epidemiological & lifestyle scores", "active tasks & resting-state fMRI/MEG"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Cross-modal imaging+cognition companion for master `camcan_meg_cc700`; legacy camcan-archive URL redirected to opendata.mrc-cbu.cam.ac.uk/projects/camcan/. Note Phases 4–5 repeat data slated for 2027.",
        verification_status="primary_page_verified",
        evidence_excerpt="Phase 2, Arm 1 (CC700) Raw MRI",
        cache_file="camcan_site.txt",
        companion_file_types=["medical_imaging_mri_fmri", "questionnaires_phenotype"],
        linked_signal_modalities=["MEG", "MRI"],
        linked_signal_dataset_ids=["camcan_meg_cc700"],
        join_key_mechanism="Cam-CAN participant CCID (sub-CC* across MRI, MEG & cognitive tables)",
        clinical_domains_covered=["aging_geriatrics", "psychiatry_cognition"],
        companion_files_list=["Phase 2 Arm 1 (CC700) Raw/Preprocessed MRI", "Cognitive-behavioral derived scores"],
    ))

    recs.append(make_rec(
        dataset_id="mous_mri_meg",
        name="MOUS (Mother Of Unification Studies) 204-Subject MRI + MEG Language Dataset",
        repository="Donders Data Repository (data.ru.nl)",
        version_or_snapshot="DSC_3011020.09_236",
        primary_url="https://data.ru.nl/collections/di/dccn/DSC_3011020.09_236",
        paper_doi_or_url="https://doi.org/10.1038/s41597-019-0020-y",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["MRI", "MEG", "TEXT_STIMULI"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="BIDS sub-A/V* links anatomical/diffusion/functional MRI with resting & language-task MEG + sentence/word events; metadata-only",
        recording_type="mixed",
        raw_or_processed="raw_declared",
        n_subjects=204,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (204 healthy subjects; 5 min eyes-open MEG rest + 7 min eyes-closed fMRI rest + sentence reading/listening tasks)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["bids", "ds_ctf", "nii.gz", "tsv"],
        access_tier="open_registration",
        license="not_reported (Donders repository registration/DUA; paper CC BY 4.0)",
        clinical_or_task_labels=["normal vs scrambled sentences", "visual reading vs auditory listening", "language unification"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired MRI + language-stimulus companion for master `mous_meg`. Half subjects read stimuli, half listened.",
        verification_status="primary_page_verified",
        evidence_excerpt="204 healthy human subjects",
        cache_file="mous_donders.txt",
        companion_file_types=["medical_imaging_mri_fmri", "stimuli_text_transcript"],
        linked_signal_modalities=["MEG", "MRI"],
        linked_signal_dataset_ids=["mous_meg"],
        join_key_mechanism="BIDS sub-* + events.tsv (task/rest MEG ↔ structural/fMRI)",
        clinical_domains_covered=["psychiatry_cognition", "language_neuroscience"],
        companion_files_list=["BIDS MRI (anatomical/DWI/fMRI)", "BIDS MEG + events.tsv"],
    ))

    recs.append(make_rec(
        dataset_id="uk_biobank_multimodal",
        name="UK Biobank Multimodal Cohort (Brain/Heart/Abdominal MRI + 12-Lead ECG + EHR)",
        repository="UK Biobank Showcase (Oxford NDPH)",
        version_or_snapshot="Sep 2025 showcase snapshot (Field 20205)",
        primary_url="https://biobank.ndph.ox.ac.uk/showcase/field.cgi?id=20205",
        paper_doi_or_url="https://doi.org/10.1371/journal.pmed.1001779",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["MRI", "ECG", "EHR"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Linked at participant eid + imaging visit instance across 12-lead resting ECG (Field 20205), Brain/Heart/Abdominal MRI (Category 100003), EHR & genomics; metadata-only",
        recording_type="short_snapshot",
        raw_or_processed="mixed",
        n_subjects=95069,
        n_recordings=109480,
        total_hours_declared=None,
        duration_basis="not_reported (Field 20205 resting 12-lead ECG: 95,069 participants / 109,480 bulk items as of Sep 2025; full UKB ~500k)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["xml", "dcm", "bulk_tabular"],
        access_tier="restricted_application",
        license="UK Biobank Material Transfer Agreement (Cost Tier o1 s2; paid application)",
        clinical_or_task_labels=["Brain MRI (Cat 100)", "Heart MRI (Cat 102)", "Abdominal MRI (Cat 105)", "DXA (Cat 103)", "ICD/GP/mortality EHR", "blood biochemistry/HbA1c", "genomics"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Commercial/academic restricted-application gold-standard biobank reference (`ukb-ecg-20205`). Do NOT treat as openly downloadable! Sep 2025 Field 20205 shows 95,069 ECG participants (109,480 items).",
        verification_status="primary_page_verified",
        evidence_excerpt="Participants 95,069 Value Type Text Sexed Both sexes Debut Jul 2014 Item count 109,480 Item Type Bulk Instances Defined (3) Version Sep 2025",
        cache_file="ukb_ecg_20205.txt",
        companion_file_types=["medical_imaging_mri_fmri", "lab_panels", "icd_diagnoses", "medications", "questionnaires_phenotype"],
        linked_signal_modalities=["ECG", "MRI"],
        linked_signal_dataset_ids=["ukb-ecg-20205"],
        join_key_mechanism="UK Biobank participant eid + instance index (e.g. 20205_2_0 ↔ Cat 100003 imaging)",
        clinical_domains_covered=["diabetes_glucose", "cardiovascular", "mortality_icu", "aging_geriatrics", "psychiatry_cognition"],
        companion_files_list=["Field 20205 (12-lead ECG XML)", "Category 100 (Brain MRI)", "Category 102 (Heart MRI)", "Category 105 (Abdominal MRI)", "Category 103 (DXA)"],
    ))

    recs.append(make_rec(
        dataset_id="nki_rockland_multimodal",
        name="Enhanced NKI-Rockland Sample (Lifespan MRI/fMRI + Physio + Phenotypic)",
        repository="FCP-INDI / Nathan Kline Institute (moved to rocklandsample.org)",
        version_or_snapshot="NITRC legacy snapshot (deprecated July 2025)",
        primary_url="https://fcon_1000.projects.nitrc.org/indi/enhanced/",
        paper_doi_or_url="https://doi.org/10.3389/fnins.2012.00152",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["MRI", "PPG", "RESP", "EHR"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Lifespan community sample (N>1000 target) combining neuroimaging, cardiac/respiratory physiological traces, psychology & genetics; metadata-only",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (ongoing lifespan cohort targeting N > 1000)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["nii.gz", "tsv", "csv"],
        access_tier="open_registration",
        license="not_reported (legacy NITRC site states moved to rocklandsample.org as of July 2025; phenotypic requires DUA)",
        clinical_or_task_labels=["psychiatry", "lifespan development/aging", "neuroimaging", "genetics", "physiology"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL PORTAL UPDATE: Legacy NITRC banner explicitly states 'AS OF JULY 2025, THIS WEBSITE IS NO LONGER MAINTAINED, PLEASE USE https://rocklandsample.org/'.",
        verification_status="primary_page_verified",
        evidence_excerpt="AS OF JULY 2025, THIS WEBSITE IS NO LONGER MAINTAINED, PLEASE USE https://rocklandsample.org/",
        cache_file="nki_rockland.txt",
        companion_file_types=["medical_imaging_mri_fmri", "questionnaires_phenotype", "vitals_periodic"],
        linked_signal_modalities=["MRI", "PPG", "RESP"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="NKI-RS anonymized subject ID (sub-* across imaging, physio & phenotypic tables)",
        clinical_domains_covered=["psychiatry_cognition", "aging_geriatrics"],
        companion_files_list=["Legacy NITRC/INDI portal index (redirected to rocklandsample.org)"],
    ))

    recs.append(make_rec(
        dataset_id="hcp_ya_meg_mri",
        name="HCP Young Adult (1200 Subjects Data Release: MRI + MEG + Behavioral)",
        repository="ConnectomeDB (humanconnectome.org)",
        version_or_snapshot="1200 Subjects Data Release",
        primary_url="https://www.humanconnectome.org/study/hcp-young-adult/document/1200-subjects-data-release",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2021.118543",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["MRI", "MEG", "EHR"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Same subject ID links 3T/7T MRI, MEG pipelines, and behavioral/cognitive tables (restricted tier for sensitive family/zygosity fields); metadata-only",
        recording_type="mixed",
        raw_or_processed="mixed",
        n_subjects=1200,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (1,200 healthy young adults total; MEG subset is smaller — exact MEG N not cited in cached header)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["nii.gz", "cifti", "mat", "csv"],
        access_tier="open_registration",
        license="HCP Open Access Data Use Terms (Restricted Data requires separate approval)",
        clinical_or_task_labels=["resting/task fMRI", "dMRI", "MEG pipelines", "cognitive/behavioral battery"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Open Access requires ConnectomeDB registration & Data Use Terms; sensitive twin/family/psychiatric variables require separate Restricted Access approval.",
        verification_status="primary_page_verified",
        evidence_excerpt="1200 Subjects Data Release",
        cache_file="hcp_ya_1200.txt",
        companion_file_types=["medical_imaging_mri_fmri", "questionnaires_phenotype"],
        linked_signal_modalities=["MEG", "MRI"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="HCP 6-digit Subject ID across ConnectomeDB MRI, MEG & behavioral CSVs",
        clinical_domains_covered=["psychiatry_cognition"],
        companion_files_list=["HCP MR Pipelines", "HCP MEG Pipelines", "Data Use Terms"],
    ))

    # Dynamically compute exact OpenNeuro MRI+EEG dataset count from master_datasets.jsonl!
    on_mri_rows = []
    if MASTER_JSONL.exists():
        for ln in MASTER_JSONL.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            mr = json.loads(ln)
            if mr.get("source_track") == "openneuro-eeg" and "MRI" in mr.get("modalities_present", []):
                on_mri_rows.append(mr)
    on_mri_ids = sorted(r["dataset_id"] for r in on_mri_rows)
    on_mri_count = len(on_mri_ids)
    # Representative curated highlights verified present in master_datasets.jsonl
    on_highlights = [d for d in ["ds002336", "ds002338", "ds003768", "ds002725", "ds004718", "ds005345", "ds006040", "ds003645", "ds006576", "ds007181"] if d in on_mri_ids]

    recs.append(make_rec(
        dataset_id="openneuro_eeg_fmri_pack",
        name=f"OpenNeuro EEG+MRI/fMRI Paired Cohort Cross-Ref ({on_mri_count} Datasets; anchor ds002336)",
        repository="OpenNeuro",
        version_or_snapshot="ds002336 v2.0.2 (anchor; live count from master catalog)",
        primary_url="https://openneuro.org/datasets/ds002336/versions/2.0.2",
        paper_doi_or_url="https://doi.org/10.18112/openneuro.ds002336.v2.0.2",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["EEG", "MRI", "ECG", "EOG", "EMG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes=f"Cross-reference pack summarizing all {on_mri_count} OpenNeuro datasets containing both EEG and MRI in master_datasets.jsonl (L2/L3 metadata-only; zero waveform sync check)",
        recording_type="mixed",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis=f"not_reported (aggregate summary over {on_mri_count} heterogeneous OpenNeuro cohorts; never sum subjects blindly)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["vhdr", "edf", "set", "nii.gz", "tsv", "json"],
        access_tier="open_direct",
        license="CC0 (anchor ds002336; check individual dataset licenses)",
        clinical_or_task_labels=["simultaneous EEG-fMRI", "motor imagery neurofeedback", "sleep EEG-fMRI", "naturalistic language 7T", "gradCPT sustained attention"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes=f"Pure cross-reference summary pointing to {on_mri_count} existing `openneuro-eeg` rows in master_datasets.jsonl (do NOT double-count!). Anchor verified live via OpenNeuro GraphQL (`ds002336` v2.0.2, CC0). Highlights: {', '.join(on_highlights)}.",
        verification_status="api_tree_verified",
        evidence_excerpt="simultaneous EEG and fMRI acquisition during a motor imagery neurofeedback task: XP1",
        cache_file="on_gql_ds002336.json",
        companion_file_types=["medical_imaging_mri_fmri"],
        linked_signal_modalities=["EEG", "MRI", "ECG", "EOG", "EMG", "MEG"],
        linked_signal_dataset_ids=on_mri_ids,
        join_key_mechanism="BIDS sub-/ses- + *_events.tsv across eeg/ & func/anat/",
        clinical_domains_covered=["sleep_apnea", "psychiatry_cognition", "motor_rehab", "language_neuroscience"],
        companion_files_list=[f"{d} (OpenNeuro BIDS MRI+EEG)" for d in on_highlights],
    ))

    recs.append(make_rec(
        dataset_id="natview_eeg_fmri",
        name="NatView: Naturalistic Viewing Simultaneous EEG-fMRI + Eye-Tracking + Physio",
        repository="FCP-INDI (NITRC)",
        version_or_snapshot="NITRC INDI snapshot (2022 preprint)",
        primary_url="https://fcon_1000.projects.nitrc.org/indi/retro/nat_view.html",
        paper_doi_or_url="https://doi.org/10.1101/2022.11.23.517540",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["EEG", "MRI", "ECG", "EOG", "EYE_TRACKING", "RESP"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Simultaneously collected 64-ch BrainCapMR EEG (incl. ECG ch32, EOG ch63-64), fMRI, eye-tracking, HR & respiration; metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=22,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (22 individuals ages 23–51; naturalistic movie/checkerboard/rest scans)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=64,
        file_formats=["nii.gz", "vhdr", "tsv"],
        access_tier="open_direct",
        license="CC BY 4.0",
        clinical_or_task_labels=["naturalistic movie viewing", "eye-tracking", "heart rate & respiration", "phenotypic data"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Independent open simultaneous EEG-fMRI + eye-tracking + movie-viewing cohort (note Crossref/OA lookup on 10.1038/s41597-023-02446-y hit a wrong paper; anchored cleanly to verified bioRxiv DOI 10.1101/2022.11.23.517540 from NITRC!).",
        verification_status="primary_page_verified",
        evidence_excerpt="22 individuals between the ages of 23 and 51 years-old",
        cache_file="natview_nitrc.txt",
        companion_file_types=["medical_imaging_mri_fmri", "stimuli_image_audio_video", "eye_tracking_gaze", "questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "MRI", "ECG", "EOG", "EYE_TRACKING", "RESP"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="BIDS/INDI sub-XX across simultaneous EEG, fMRI, eye-tracking & physio files",
        clinical_domains_covered=["psychiatry_cognition", "visual_neuroscience"],
        companion_files_list=["EEG 64-ch BrainCapMR", "fMRI", "eye-tracking", "heart rate & respiration traces", "phenotypic tables"],
    ))

    recs.append(make_rec(
        dataset_id="noddi_eeg_fmri",
        name="NODDI Simultaneous EEG-fMRI Resting-State Dataset (OSF)",
        repository="OSF (Open Science Framework)",
        version_or_snapshot="OSF node 94c5t",
        primary_url="https://osf.io/94c5t/",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2021.117864",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["EEG", "MRI"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="OSF hosts README.md, EEG1.zip, EEG2.zip, fMRI.zip, NODDI.zip; metadata-only (zero waveform inspection)",
        recording_type="continuous",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (exact N not disclosed in cached OSF top-level listing)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["zip", "md"],
        access_tier="open_direct",
        license="not_reported",
        clinical_or_task_labels=["resting-state simultaneous EEG-fMRI", "NODDI diffusion MRI"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Verified live OSF storage listing contains EEG1.zip, EEG2.zip, fMRI.zip, NODDI.zip, README.md. Exact subject count requires downloading README.md or paper full-text.",
        verification_status="api_tree_verified",
        evidence_excerpt="NODDI.zip",
        cache_file="osf_noddi_files.json",
        companion_file_types=["medical_imaging_mri_fmri"],
        linked_signal_modalities=["EEG", "MRI"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="OSF archive subject folders (EEG1/EEG2 ↔ fMRI/NODDI)",
        clinical_domains_covered=["psychiatry_cognition"],
        companion_files_list=["README.md", "fMRI.zip", "NODDI.zip", "EEG1.zip", "EEG2.zip"],
    ))

    recs.append(make_rec(
        dataset_id="cwl_eeg_fmri",
        name="CWL Simultaneous EEG-fMRI Carbon-Wire Loop Dataset (van der Meer et al.)",
        repository="NITRC (Anubis PoW-gated; anchored via OpenAlex)",
        version_or_snapshot="NeuroImage 2015 publication",
        primary_url="https://www.nitrc.org/projects/cwl_eeg_fmri/",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2015.10.064",
        primary_modality="Medical_Imaging_Linked",
        modalities_present=["EEG", "MRI"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Simultaneous EEG-fMRI with carbon-wire loop artifact correction; NITRC portal gated by Anubis PoW challenge (NOT bypassed!)",
        recording_type="continuous",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (NITRC portal behind Anubis PoW gate; numbers withheld per zero-hallucination rule)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=[],
        access_tier="open_registration",
        license="not_reported (NITRC portal PoW-gated; paper CC BY 4.0)",
        clinical_or_task_labels=["helium-pump/ballistocardiogram artifact removal", "simultaneous EEG-fMRI"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="HONEST ACCESS NOTE: `www.nitrc.org/projects/cwl_eeg_fmri/` served an Anubis Proof-of-Work anti-bot challenge; per strict policy we did NOT bypass it. Verified scholarly record via OpenAlex (`10.1016/j.neuroimage.2015.10.064`).",
        verification_status="paper_only_needs_portal_check",
        evidence_excerpt="Carbon-wire loop based artifact correction outperforms post-processing EEG/fMRI corrections",
        cache_file="oa_cwl_search.json",
        companion_file_types=["medical_imaging_mri_fmri"],
        linked_signal_modalities=["EEG", "MRI"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="not_reported (manual browser access past NITRC Anubis gate required)",
        clinical_domains_covered=["artifact_denoising"],
        companion_files_list=["not_reported (NITRC listing gated by Anubis PoW)"],
    ))

    # =========================================================================
    # GROUP 3: Audio_Video_Stimulus (8 records)
    # =========================================================================
    recs.append(make_rec(
        dataset_id="osf_things_eeg_stimuli",
        name="THINGS-EEG (22,248 Object Images / 1,854 Concepts Visual Stimuli + EEG)",
        repository="OSF (hd6zk) & OpenNeuro (ds003825)",
        version_or_snapshot="OpenNeuro ds003825 v1.2.0 / OSF hd6zk",
        primary_url="https://osf.io/hd6zk/",
        paper_doi_or_url="https://doi.org/10.18112/openneuro.ds003825.v1.2.0",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["EEG", "IMAGE_STIMULI"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="OSF hd6zk pairs test_images.csv, object_concepts.xlsx & experiment_code with 50-subject RSVP EEG (OpenNeuro ds003825 v1.2.0, CC0); metadata-only",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=50,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (50 subjects viewing 22,248 images from 1,854 object concepts)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "xlsx", "gif", "bids"],
        access_tier="open_direct",
        license="CC BY 4.0 (OSF hd6zk); CC0 (OpenNeuro ds003825)",
        clinical_or_task_labels=["1,854 object concepts", "22,248 natural object images", "visual object recognition RSVP"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion stimuli/metadata for master `osf_things_eeg` & `ds003825` (do NOT double-count EEG waveforms!).",
        verification_status="api_tree_verified",
        evidence_excerpt="22,248 images from 1,854 object concepts",
        cache_file="osf_things_eeg1.json",
        companion_file_types=["stimuli_image_audio_video"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["osf_things_eeg", "ds003825"],
        join_key_mechanism="image filename / object concept ID (test_images.csv & object_concepts.xlsx ↔ OpenNeuro ds003825 events.tsv)",
        clinical_domains_covered=["visual_neuroscience", "multimodal_alignment"],
        companion_files_list=["test_images.csv", "object_concepts.xlsx", "experiment_code", "code", "figures", "example_sequence.gif"],
    ))

    recs.append(make_rec(
        dataset_id="osf_things_eeg2_stimuli",
        name="THINGS-EEG2 (Wiki Images, DNN Features & Visual Object EEG)",
        repository="OSF (3jk45)",
        version_or_snapshot="OSF node 3jk45 (NeuroImage 2022)",
        primary_url="https://osf.io/3jk45/",
        paper_doi_or_url="https://doi.org/10.1016/j.neuroimage.2022.119754",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["EEG", "IMAGE_STIMULI"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="OSF 3jk45 hosts experimental_paradigm_movie.mkv, Wiki images, raw/preprocessed EEG & DNN feature maps; metadata-only",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=10,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (10 participants, each 82,160 trials per NeuroImage 2022 abstract)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["mkv", "npy", "png", "csv"],
        access_tier="open_direct",
        license="CC BY 4.0 (OSF 3jk45; paper PDF CC-BY-NC-ND)",
        clinical_or_task_labels=["visual object recognition", "82,160 trials/subject", "DNN feature maps"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Companion stimuli/DNN-features entry for master `osf_things_eeg2` (note OSF license CC BY 4.0 vs NeuroImage paper PDF CC-BY-NC-ND!).",
        verification_status="api_tree_verified",
        evidence_excerpt="A large and rich EEG dataset for modeling human visual object recognition",
        cache_file="osf_things_eeg2.json",
        companion_file_types=["stimuli_image_audio_video"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["osf_things_eeg2"],
        join_key_mechanism="image index / metadata mapping inside OSF 3jk45 stimulus & EEG arrays",
        clinical_domains_covered=["visual_neuroscience", "multimodal_alignment"],
        companion_files_list=["experimental_paradigm_movie.mkv", "Wiki images/"],
    ))

    recs.append(make_rec(
        dataset_id="deap_stimulus_affect",
        name="DEAP (Music Video Stimuli, Frontal Face Video & Affect Ratings)",
        repository="QMUL (legacy URL redirected; verified via OpenAlex)",
        version_or_snapshot="IEEE T-AFFC 2011/2012",
        primary_url="https://www.eecs.qmul.ac.uk/mmv/datasets/deap/",
        paper_doi_or_url="https://doi.org/10.1109/t-affc.2011.15",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["EEG", "VIDEO", "EHR"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="32 participants × 40 one-min music videos + frontal face video (22/32 subj) + valence/arousal/dominance/liking/familiarity ratings; metadata-only",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=32,
        n_recordings=1280,
        total_hours_declared=None,
        duration_basis="not_reported (32 participants × 40 one-minute video excerpts ≈ 21.3h net stimulus; raw includes baselines)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=[],
        access_tier="restricted_application",
        license="not_reported (EULA application; legacy QMUL page redirected to EECS homepage in 2026-12)",
        clinical_or_task_labels=["arousal", "valence", "dominance", "like/dislike", "familiarity", "frontal face video (22 subj)"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL PORTAL UPDATE: Legacy `eecs.qmul.ac.uk/mmv/datasets/deap/` redirected to `https://www.qmul.ac.uk/eecs/` during live fetch on 2026-12-22. Paired with master `ext:deap` / `qmul_deap`.",
        verification_status="paper_only_needs_portal_check",
        evidence_excerpt="DEAP: A Database for Emotion Analysis ;Using Physiological Signals",
        cache_file="oa_deap.json",
        companion_file_types=["stimuli_image_audio_video", "questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "ECG", "GSR", "RESP", "TEMP", "EOG", "EMG", "VIDEO"],
        linked_signal_dataset_ids=["ext:deap"],
        join_key_mechanism="participant ID (s01–s32) × trial index (1–40 music video stimuli)",
        clinical_domains_covered=["affective_computing", "psychiatry_cognition"],
        companion_files_list=["not_reported (portal redirected; 40 music videos + 22 frontal face videos per paper)"],
    ))

    recs.append(make_rec(
        dataset_id="mahnob_hci_video_stimuli",
        name="MAHNOB-HCI-Tagging (6-Camera Video, Audio, Gaze & Affect Tagging)",
        repository="mahnob-db.eu (subpage 404; root portal live)",
        version_or_snapshot="Root portal live 2026-12-22",
        primary_url="https://mahnob-db.eu/",
        paper_doi_or_url="https://doi.org/10.1109/T-AFFC.2011.25",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["EEG", "ECG", "VIDEO", "AUDIO", "EYE_TRACKING", "GSR", "RESP", "TEMP"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Root portal states synchronised multi-camera (6 views), sound, gaze & peripheral/CNS signals; metadata-only",
        recording_type="epoched",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (subpage `/hci-tagging/` returned HTTP 404 on 2026-12-22)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=[],
        access_tier="restricted_application",
        license="not_reported (academic EULA portal)",
        clinical_or_task_labels=["spontaneous elicited emotions", "image/video tag correctness", "arousal-valence 1–9 ratings", "9 emotional keywords"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL PORTAL UPDATE: `mahnob-db.eu/hci-tagging/` returned HTTP 404 on 2026-12-22, while root `https://mahnob-db.eu/` is live! Companion to master `mahnob_hci`.",
        verification_status="primary_page_verified",
        evidence_excerpt="MAHNOB-HCI-Tagging database contains synchronised, high quality, multi-camera",
        cache_file="mahnob_root.txt",
        companion_file_types=["stimuli_image_audio_video", "eye_tracking_gaze", "questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "ECG", "GSR", "RESP", "TEMP", "VIDEO", "AUDIO", "EYE_TRACKING"],
        linked_signal_dataset_ids=["mahnob_hci"],
        join_key_mechanism="session trial folder ID (synchronised 6-camera video, audio, gaze & BDF physio)",
        clinical_domains_covered=["affective_computing", "multimodal_alignment"],
        companion_files_list=["not_reported (subpage 404; root declares 6 camera views + sound + gaze)"],
    ))

    recs.append(make_rec(
        dataset_id="amigos_video_affect",
        name="AMIGOS (Short/Long Video Stimuli, Individual/Group Social Video & Affect)",
        repository="QMUL (legacy URL redirected; verified via OpenAlex)",
        version_or_snapshot="IEEE TAFFC 2018",
        primary_url="https://www.eecs.qmul.ac.uk/mmv/datasets/amigos/",
        paper_doi_or_url="https://doi.org/10.1109/taffc.2018.2884461",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["EEG", "ECG", "GSR", "VIDEO"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="40 participants × 16 short + 4 long videos in individual & group social contexts; metadata-only",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=40,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (40 participants; 16 short videos + 4 long videos)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=[],
        access_tier="restricted_application",
        license="not_reported (EULA application; legacy QMUL URL redirected to EECS homepage in 2026-12)",
        clinical_or_task_labels=["affect", "personality traits", "mood", "individual vs group social context"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL PORTAL UPDATE: Legacy `eecs.qmul.ac.uk/mmv/datasets/amigos/` redirected to `https://www.qmul.ac.uk/eecs/` during live fetch on 2026-12-22. Paired with master `ext:amigos`.",
        verification_status="paper_only_needs_portal_check",
        evidence_excerpt="AMIGOS: A Dataset for Affect, Personality and Mood Research on Individuals and Groups",
        cache_file="oa_amigos.json",
        companion_file_types=["stimuli_image_audio_video", "questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "ECG", "GSR", "VIDEO"],
        linked_signal_dataset_ids=["ext:amigos"],
        join_key_mechanism="participant ID × experiment setting (short individual / long individual & group)",
        clinical_domains_covered=["affective_computing", "psychiatry_cognition"],
        companion_files_list=["not_reported (portal redirected; 16 short + 4 long videos per paper)"],
    ))

    recs.append(make_rec(
        dataset_id="k_emocon_video_affect",
        name="K-EmoCon (Naturalistic Debate Video, Audio & 3-Perspective Affect Annotations)",
        repository="Zenodo (3931963)",
        version_or_snapshot="1.0.0",
        primary_url="https://zenodo.org/records/3931963",
        paper_doi_or_url="https://doi.org/10.5281/zenodo.3931963",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["VIDEO", "AUDIO", "ECG", "PPG", "EDA", "EEG"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Zenodo metadata restricted access (file list hidden without approval); paired with master `zenodo:3931963`; metadata-only",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (restricted Zenodo API hides files[] array)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=[],
        access_tier="restricted_application",
        license="not_reported (Zenodo access_right=restricted; license field null in API)",
        clinical_or_task_labels=["continuous emotion in naturalistic conversations", "self/partner/external observer annotations"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired with master `zenodo:3931963`. Zenodo API returned access_right=`restricted`, license=null, files=[] on 2026-12-22.",
        verification_status="api_tree_verified",
        evidence_excerpt="K-EmoCon, a multimodal sensor dataset for continuous emotion recognition in naturalistic conversations",
        cache_file="zenodo_kemocon.json",
        companion_file_types=["stimuli_image_audio_video", "questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "ECG", "PPG", "GSR", "TEMP", "VIDEO", "AUDIO"],
        linked_signal_dataset_ids=["zenodo:3931963"],
        join_key_mechanism="participant ID + conversation timestamp (exact filenames hidden behind Zenodo restricted gate)",
        clinical_domains_covered=["affective_computing", "multimodal_alignment"],
        companion_files_list=["not_reported (Zenodo files[] hidden under restricted access)"],
    ))

    recs.append(make_rec(
        dataset_id="case_video_joystick_affect",
        name="CASE (Continuous Joystick Valence-Arousal Annotations & Video Emotion Stimuli)",
        repository="Springer Nature Figshare",
        version_or_snapshot="v1 (8869157)",
        primary_url="https://springernature.figshare.com/articles/dataset/CASE_Dataset-full/8869157",
        paper_doi_or_url="https://doi.org/10.1038/s41597-019-0209-0",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["ECG", "BVP", "GSR", "RESP", "TEMP", "EMG", "VIDEO"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Real-time joystick valence/arousal annotations recorded synchronously with physiological signals during video stimuli (30 participants); metadata-only",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=30,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (30 participants watching emotional videos with continuous joystick rating)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["zip", "csv"],
        access_tier="open_direct",
        license="CC0",
        clinical_or_task_labels=["real-time continuous valence", "real-time continuous arousal", "video stimulus IDs"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Open CC0 Figshare companion paired with master `figshare_case` / `figshare:8869157` (do NOT double-count waveforms!).",
        verification_status="api_tree_verified",
        evidence_excerpt="CASE_Dataset-full",
        cache_file="figshare_case.json",
        companion_file_types=["stimuli_image_audio_video", "questionnaires_phenotype"],
        linked_signal_modalities=["ECG", "PPG", "GSR", "RESP", "TEMP", "EMG"],
        linked_signal_dataset_ids=["figshare_case", "figshare:8869157"],
        join_key_mechanism="sub_XX + video_id + synchronized millisecond timestamp",
        clinical_domains_covered=["affective_computing"],
        companion_files_list=["CASE_Dataset-full (Figshare 8869157 v1)"],
    ))

    recs.append(make_rec(
        dataset_id="dreamer_stimulus_affect",
        name="DREAMER (Audio-Visual Film Stimuli & VAD Self-Assessment Ratings)",
        repository="Zenodo (546113)",
        version_or_snapshot="Zenodo record 546113",
        primary_url="https://zenodo.org/records/546113",
        paper_doi_or_url="https://doi.org/10.1109/JBHI.2017.2688239",
        primary_modality="Audio_Video_Stimulus",
        modalities_present=["EEG", "ECG", "VIDEO", "AUDIO"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="23 participants' wireless EEG + ECG + post-stimulus valence/arousal/dominance ratings for audio-visual stimuli; restricted Zenodo access; metadata-only",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=23,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (23 participants; restricted Zenodo API hides files[])",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=[],
        access_tier="restricted_application",
        license="not_reported (Zenodo access_right=restricted; license null in API)",
        clinical_or_task_labels=["valence", "arousal", "dominance", "audio-visual emotion elicitation"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired with master `zenodo:546113`. Zenodo API confirmed access_right=`restricted`, files=[] on 2026-12-22.",
        verification_status="api_tree_verified",
        evidence_excerpt="DREAMER: A Database for Emotion Recognition through EEG and ECG Signals",
        cache_file="zenodo_dreamer.json",
        companion_file_types=["stimuli_image_audio_video", "questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "ECG"],
        linked_signal_dataset_ids=["zenodo:546113"],
        join_key_mechanism="participant index × stimulus index (files hidden behind Zenodo restricted access)",
        clinical_domains_covered=["affective_computing"],
        companion_files_list=["not_reported (Zenodo files[] hidden under restricted access)"],
    ))

    # =========================================================================
    # GROUP 4: Eye_Tracking_Gaze (6 records)
    # =========================================================================
    recs.append(make_rec(
        dataset_id="osf_zuco1_eye_tracking",
        name="ZuCo 1.0 (Natural Sentence Text + Eye-Tracking + 128-ch EEG)",
        repository="OSF (q3zws)",
        version_or_snapshot="OSF node q3zws (SciData 2018)",
        primary_url="https://osf.io/q3zws/",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2018.291",
        primary_modality="Eye_Tracking_Gaze",
        modalities_present=["EEG", "EYE_TRACKING", "TEXT_STIMULI"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Simultaneous EEG and eye-tracking during reading of 21,629 words / 1,107 sentences / 154,173 fixations; metadata-only",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=12,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (12 healthy native English speakers, 4–6 h each ≈ 48–72h declared range in SciData abstract)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["mat", "csv", "txt"],
        access_tier="open_direct",
        license="CC BY 4.0",
        clinical_or_task_labels=["normal reading (SR/NR)", "task-specific relation reading (TSR)", "word-level gaze/EEG features", "comprehension answers"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired with master `osf_zuco1` (do NOT double-count EEG waveforms!). Cross-reference to `signal-text-qa` track for NLP text reading alignment.",
        verification_status="api_tree_verified",
        evidence_excerpt="Zurich Cognitive Language Processing Corpus",
        cache_file="osf_zuco1.json",
        companion_file_types=["eye_tracking_gaze", "stimuli_text_transcript"],
        linked_signal_modalities=["EEG", "EYE_TRACKING"],
        linked_signal_dataset_ids=["osf_zuco1"],
        join_key_mechanism="sentence_id + word_idx (task_materials/ & answers/ ↔ task1-SR/task2-NR/task3-TSR MAT files)",
        clinical_domains_covered=["language_neuroscience", "psychiatry_cognition"],
        companion_files_list=["task1- SR/", "task2 - NR/", "task3 - TSR/", "task_materials/", "answers/", "scripts/"],
    ))

    recs.append(make_rec(
        dataset_id="osf_zuco2_eye_tracking",
        name="ZuCo 2.0 (Natural Reading & Relation Annotation + Eye-Tracking + EEG)",
        repository="OSF (2urht)",
        version_or_snapshot="OSF node 2urht (arXiv:1912.00903 / LREC 2020)",
        primary_url="https://osf.io/2urht/",
        paper_doi_or_url="https://arxiv.org/abs/1912.00903",
        primary_modality="Eye_Tracking_Gaze",
        modalities_present=["EEG", "EYE_TRACKING", "TEXT_STIMULI"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Simultaneous eye-tracking & EEG over 739 sentences (349 NR + 390 TSR) from 18 participants; metadata-only",
        recording_type="continuous",
        raw_or_processed="mixed",
        n_subjects=18,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (18 participants, 739 sentences)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["mat", "csv", "txt"],
        access_tier="open_direct",
        license="CC BY 4.0",
        clinical_or_task_labels=["normal reading (NR, 349 sentences)", "semantic relation annotation (TSR, 390 sentences)", "eye-tracking fixation features"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired with master `osf_zuco2` (do NOT double-count EEG waveforms!).",
        verification_status="api_tree_verified",
        evidence_excerpt="739 sentences, 349 in a normal reading paradigm and 390 in a task-specific paradigm",
        cache_file="oa_zuco2_arxiv.txt",
        companion_file_types=["eye_tracking_gaze", "stimuli_text_transcript"],
        linked_signal_modalities=["EEG", "EYE_TRACKING"],
        linked_signal_dataset_ids=["osf_zuco2"],
        join_key_mechanism="sentence_id + word_idx (task_materials/ & answers/ ↔ task1-NR/task2-TSR)",
        clinical_domains_covered=["language_neuroscience", "psychiatry_cognition"],
        companion_files_list=["task1 - NR/", "task2 - TSR/", "task_materials/", "answers/", "scripts/"],
    ))

    recs.append(make_rec(
        dataset_id="eegeyenet_gaze_eeg",
        name="EEGEyeNet (Full 356-Subject Synchronized Eye-Tracking + 128-ch EEG Benchmark)",
        repository="OSF (ktv7m) — note OpenNeuro ds005872 only has 1 subject",
        version_or_snapshot="OSF node ktv7m (arXiv:2111.05100)",
        primary_url="https://osf.io/ktv7m/",
        paper_doi_or_url="https://arxiv.org/abs/2111.05100",
        primary_modality="Eye_Tracking_Gaze",
        modalities_present=["EEG", "EYE_TRACKING"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Simultaneous EEG + ET across 356 subjects / 3 paradigms (OSF full release); metadata-only",
        recording_type="epoched",
        raw_or_processed="mixed",
        n_subjects=356,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (356 subjects across 3 paradigms per arXiv:2111.05100 abstract)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["npz", "mat", "pdf"],
        access_tier="open_direct",
        license="Other (OSF license id 563c1cf88c5e4a3877f9e96e — see license.pdf)",
        clinical_or_task_labels=["left-right saccade", "absolute position gaze prediction", "direction/angle regression"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL AUDIT CATCH: OpenNeuro `ds005872` (v1.0.0) only hosts **1 subject (`EP10`, 12 files)**! The FULL 356-subject EEGEyeNet dataset & benchmark live on OSF (`osf.io/ktv7m/`).",
        verification_status="api_tree_verified",
        evidence_excerpt="356 different subjects collected from three different experimental paradigms",
        cache_file="arxiv_eegeyenet.txt",
        companion_file_types=["eye_tracking_gaze"],
        linked_signal_modalities=["EEG", "EYE_TRACKING"],
        linked_signal_dataset_ids=["ds005872"],
        join_key_mechanism="subject ID + paradigm event sync (OSF DATA DESCRIPTION)",
        clinical_domains_covered=["visual_neuroscience", "bci_gaze"],
        companion_files_list=["EEGEyeNet_MANUSCRIPT.pdf", "DATA DESCRIPTION/", "license.pdf"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_mimic_eye",
        name="MIMIC-Eye (Integrated MIMIC-IV/ED + CXR + REFLACX + Eye Gaze)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/mimic-eye-multimodal-datasets/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/pc72-as03",
        primary_modality="Eye_Tracking_Gaze",
        modalities_present=["EYE_TRACKING", "CXR", "EHR", "CLINICAL_TEXT"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Patient-level folder integration linking MIMIC-IV v1.0, MIMIC-IV-ED v1.0, MIMIC-CXR/JPG, REFLACX v1.0.0 & EGD-CXR v1.0.0; metadata-only",
        recording_type="short_snapshot",
        raw_or_processed="derivative_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (derived patient-folder integration of EGD-CXR 1,083 + REFLACX 3,032 studies; exact total N withheld as not printed in cached excerpt)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "jpg", "dcm", "txt"],
        access_tier="restricted_application",
        license="PhysioNet Restricted Health Data License 1.5.0",
        clinical_or_task_labels=["radiologist eye gaze", "fixations", "bounding boxes & anomaly ellipses", "CXR CheXpert/NegBio", "ED triage/vitals/labs/ICD"],
        has_diagnostic_text=True,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL SLUG & LICENSE CATCH: Old slug `physionet.org/content/mimic-eye/` returned HTTP 404! True canonical slug is **`mimic-eye-multimodal-datasets/1.0.0/`** under **PhysioNet Restricted Health Data License 1.5.0** (distinct from Credentialed 1.5.0). Wholly derived from MIMIC-IV/ED/CXR/REFLACX/EGD-CXR — do NOT double-count!",
        verification_status="primary_page_verified",
        evidence_excerpt="PhysioNet Restricted Health Data License 1.5.0",
        cache_file="pn_mimic_eye_multimodal.txt",
        companion_file_types=["eye_tracking_gaze", "medical_imaging_cxr", "radiology_reports", "lab_panels", "icd_diagnoses", "medications", "vitals_periodic"],
        linked_signal_modalities=["CXR", "EYE_TRACKING"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="patient_{subject_id}/ folder + stay_id timestamp interval matching (cxr_meta.csv / cxr_meta_with_stay_id_only.csv)",
        clinical_domains_covered=["cardiopulmonary", "emergency_medicine", "explainable_ai"],
        companion_files_list=["cxr_meta.csv", "cxr_meta_with_stay_id_only.csv", "eye_gaze.csv", "fixations.csv", "gaze.csv", "anomaly_location_ellipses.csv", "bounding_boxes.csv", "admissions.csv", "edstays.csv", "diagnoses_icd.csv", "chartevents.csv"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_reflacx_xray",
        name="REFLACX: Radiologist Eye-Tracking & Dictation Transcriptions for MIMIC-CXR",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/reflacx-xray-localization/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/e0dj-8498",
        primary_modality="Eye_Tracking_Gaze",
        modalities_present=["EYE_TRACKING", "CXR", "CLINICAL_TEXT"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="3,032 cases of synchronized eye-tracking & timestamped radiology report dictation transcriptions by 5 radiologists; metadata-only",
        recording_type="epoched",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=3032,
        total_hours_declared=None,
        duration_basis="not_reported (3,032 eye-tracking + transcription cases derived from MIMIC-CXR v2.0.0)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "txt"],
        access_tier="restricted_application",
        license="PhysioNet Restricted Health Data License 1.5.0",
        clinical_or_task_labels=["timestamped report transcription", "fixation heatmaps", "anomaly location ellipses", "chest bounding box"],
        has_diagnostic_text=True,
        population_species="human",
        overlap_or_dedup_notes="Bonus live discovery during MIMIC-Eye slug check! Derived on top of MIMIC-CXR/JPG (images not duplicated). PhysioNet Restricted Health Data License 1.5.0.",
        verification_status="primary_page_verified",
        evidence_excerpt="3,032 cases of synchronized eye-tracking and transcription pairs labeled by five radiologists",
        cache_file="pn_reflacx_xray.txt",
        companion_file_types=["eye_tracking_gaze", "radiology_reports", "medical_imaging_cxr"],
        linked_signal_modalities=["CXR", "EYE_TRACKING"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="dicom_id + ref_id (metadata_phase_*.csv ↔ MIMIC-CXR)",
        clinical_domains_covered=["cardiopulmonary", "explainable_ai"],
        companion_files_list=["anomaly_location_ellipses.csv", "chest_bounding_box.csv", "fixations.csv", "gaze.csv", "metadata_phase_1.csv", "timestamps_transcription.csv", "transcription.txt"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_egd_cxr",
        name="Eye Gaze Data for Chest X-rays (EGD-CXR: Gaze + Dictation Audio + Transcript)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/egd-cxr/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/qfdz-zr67",
        primary_modality="Eye_Tracking_Gaze",
        modalities_present=["EYE_TRACKING", "CXR", "AUDIO", "CLINICAL_TEXT"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Aligned eye gaze, dictation audio & transcribed report text while radiologist interpreted 1,083 MIMIC-CXR images; metadata-only",
        recording_type="epoched",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=1083,
        total_hours_declared=None,
        duration_basis="not_reported (1,083 CXR reading sessions; derived from MIMIC-CXR v1.0.0 & MIMIC-IV v0.4)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["csv", "json", "wav"],
        access_tier="credentialed_dua",
        license="PhysioNet Credentialed Health Data License 1.5.0",
        clinical_or_task_labels=["radiologist eye gaze", "fixations", "dictation audio", "report transcript", "anatomical bounding boxes"],
        has_diagnostic_text=True,
        population_species="human",
        overlap_or_dedup_notes="Bonus live discovery during MIMIC-Eye check! Requires Credentialed Health Data License 1.5.0 (CITI). Subset also repackaged in MIMIC-Eye.",
        verification_status="primary_page_verified",
        evidence_excerpt="1,083 public CXR images",
        cache_file="pn_egd_cxr.txt",
        companion_file_types=["eye_tracking_gaze", "radiology_reports", "stimuli_text_transcript", "medical_imaging_cxr"],
        linked_signal_modalities=["CXR", "EYE_TRACKING", "AUDIO"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="dicom_id (master_sheet.csv ↔ MIMIC-CXR & MIMIC-IV)",
        clinical_domains_covered=["cardiopulmonary", "explainable_ai"],
        companion_files_list=["bounding_boxes.csv", "eye_gaze.csv", "fixations.csv", "master_sheet.csv", "transcript.json"],
    ))

    # =========================================================================
    # GROUP 5: Kinematics_Motion_Force (4 records)
    # =========================================================================
    recs.append(make_rec(
        dataset_id="way_eeg_gal_kinematics",
        name="WAY-EEG-GAL (3D Hand Kinematics + Grip/Load Force + EEG + EMG)",
        repository="Springer Nature Figshare",
        version_or_snapshot="v2 (collection 988376)",
        primary_url="https://figshare.com/collections/WAY-EEG-GAL_Multi-channel_EEG_Recordings_During_3_936_Grasp_and_Lift_Trials_with_Varying_Weight_and_Friction/988376",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2014.47",
        primary_modality="Kinematics_Motion_Force",
        modalities_present=["EEG", "EMG", "KINEMATICS", "FORCE"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Synchronized scalp EEG, forearm EMG, 3D motion tracking & fingertip force sensors across 3,936 grasp-and-lift trials (12 subjects); metadata-only",
        recording_type="epoched",
        raw_or_processed="raw_declared",
        n_subjects=12,
        n_recordings=3936,
        total_hours_declared=None,
        duration_basis="not_reported (12 participants × 3,936 total trials across weight 165/330/660g & sandpaper/suede/silk friction)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["mat"],
        access_tier="open_direct",
        license="not_reported (Figshare collection API returned license=null; SciData 2014 paper CC BY 4.0)",
        clinical_or_task_labels=["grasp-and-lift events", "object weight (165/330/660g)", "surface friction (sandpaper/suede/silk)", "3D kinematics & fingertip force"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired with master `figshare:c.988376` / `figshare_way_eeg_gal` (do NOT double-count waveforms!).",
        verification_status="api_tree_verified",
        evidence_excerpt="3,936 Grasp and Lift Trials with Varying Weight and Friction",
        cache_file="figshare_way_eeg_gal.json",
        companion_file_types=["kinematics_force_video"],
        linked_signal_modalities=["EEG", "EMG"],
        linked_signal_dataset_ids=["figshare:c.988376"],
        join_key_mechanism="P{1..12}_S{series} MAT trial structs (synchronized EEG, EMG, force & 3D position)",
        clinical_domains_covered=["motor_rehab", "bci_gaze"],
        companion_files_list=["Figshare collection 988376 (P1-P12 EEG/EMG/kinematics/force MAT archives)"],
    ))

    recs.append(make_rec(
        dataset_id="ninapro_kinematics_force_gaze",
        name="Ninapro (DB1–DB10) CyberGlove / IMU / Force / Eye-Hand Gaze Companion",
        repository="Ninapro (HES-SO Valais, ninapro.hevs.ch)",
        version_or_snapshot="DB1–DB10 portal live 2026-12-22",
        primary_url="https://ninapro.hevs.ch/",
        paper_doi_or_url="https://doi.org/10.1038/sdata.2014.53",
        primary_modality="Kinematics_Motion_Force",
        modalities_present=["EMG", "KINEMATICS", "IMU", "FORCE", "EYE_TRACKING"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="10 sub-databases (>180 acquisitions) co-recording sEMG with kinematics, inertial (IMU), clinical/neurocognitive & eye-hand coordination data; metadata-only",
        recording_type="epoched",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (portal states 'over 180 data acquisitions' across DB1–DB10; individual DB counts live in master `ninapro_db*`)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["zip", "mat"],
        access_tier="open_direct",
        license="not_reported (portal requests citing linked open-access papers; verify per-DB Zenodo/Figshare license)",
        clinical_or_task_labels=["hand/finger gestures", "CyberGlove II kinematics", "9-axis IMU", "force", "clinical amputee metadata", "eye-hand gaze (DB10)"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Umbrella companion metadata pack for master `ninapro_db1..db8`, `ninapro_db10_meganepro` (do NOT double-count sEMG!).",
        verification_status="primary_page_verified",
        evidence_excerpt="over 180 data acquisitions",
        cache_file="ninapro_site.txt",
        companion_file_types=["kinematics_force_video", "eye_tracking_gaze", "questionnaires_phenotype"],
        linked_signal_modalities=["EMG"],
        linked_signal_dataset_ids=["ninapro_db1", "ninapro_db2", "ninapro_db3", "ninapro_db4", "ninapro_db5", "ninapro_db6", "ninapro_db7", "ninapro_db8", "ninapro_db10_meganepro"],
        join_key_mechanism="DB{k} s{id}.zip MAT structs (emg, glove/kinematics, acc/imu, force, stimulus, repetition)",
        clinical_domains_covered=["motor_rehab", "prosthetics"],
        companion_files_list=["DB1–DB10 s{n}.zip archives", "instructions/DB1.html"],
    ))

    recs.append(make_rec(
        dataset_id="putemg_rgbd_video",
        name="putEMG Synchronized RGB Video, Depth Camera & Hand-Gesture Companion",
        repository="BioLab PUT (Poznan) / GitHub downloader",
        version_or_snapshot="Sensors 2019 (putemg-downloader)",
        primary_url="https://github.com/biolab-put/putemg-downloader",
        paper_doi_or_url="https://doi.org/10.3390/s19163548",
        primary_modality="Kinematics_Motion_Force",
        modalities_present=["EMG", "VIDEO", "DEPTH"],
        sync_evidence_level="L2_same_subject_or_session_name",
        sync_evidence_notes="Downloader exposes aligned experiment_type (emg_gestures, emg_force) & media_type (data-csv, data-hdf5, depth, video-1080p, video-576p) per participant ID; metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=44,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (44 able-bodied subjects, 8 gestures, 24 sEMG channels per Sensors 2019 abstract)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=24,
        file_formats=["hdf5", "csv", "mp4_video", "depth"],
        access_tier="open_direct",
        license="CC BY-NC 4.0 (Non-Commercial; stated in Sensors 2019 paper abstract)",
        clinical_or_task_labels=["8 hand gestures (3 full hand, 4 pinches, idle)", "RGB video", "depth camera hand tracking", "force experiment"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL LICENSE & URL NOTE: Non-commercial **CC BY-NC 4.0**! Original `biolab.put.poznan.pl/putemg-dataset/` returned HTTP 404 on 2026-12-22; official downloader `github.com/biolab-put/putemg-downloader` is live! Paired with master `putemg_poznan`.",
        verification_status="primary_page_verified",
        evidence_excerpt="putEMG—A Surface Electromyography Hand Gesture Recognition Dataset",
        cache_file="oa_putemg_search.json",
        companion_file_types=["kinematics_force_video", "stimuli_image_audio_video"],
        linked_signal_modalities=["EMG"],
        linked_signal_dataset_ids=["putemg_poznan"],
        join_key_mechanism="two-digit participant ID × experiment_type (emg_gestures/emg_force) across data-hdf5/csv, depth & video",
        clinical_domains_covered=["motor_rehab", "prosthetics"],
        companion_files_list=["data-csv", "data-hdf5", "depth", "video-1080p", "video-576p"],
    ))

    recs.append(make_rec(
        dataset_id="emg2pose_mocap_3d",
        name="emg2pose (26-Camera Motion-Capture 3D Hand Pose Ground Truth + sEMG)",
        repository="Meta Reality Labs / AWS S3 / GitHub",
        version_or_snapshot="NeurIPS 2024 (arXiv:2412.02725)",
        primary_url="https://github.com/facebookresearch/emg2pose",
        paper_doi_or_url="https://doi.org/10.52202/079017-1770",
        primary_modality="Kinematics_Motion_Force",
        modalities_present=["EMG", "KINEMATICS"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="25,253 HDF5 files each storing time-aligned 2 kHz sEMG and joint-angle hand pose ground truth; metadata-only",
        recording_type="epoched",
        raw_or_processed="raw_declared",
        n_subjects=193,
        n_recordings=25253,
        total_hours_declared=370,
        duration_basis="README declares 193 participants, 25,253 HDF5 files (~1 min stages), spanning 370 hours and 29 stages",
        storage_gb_declared=None,
        sampling_rate_hz=[2000],
        channel_count=None,
        file_formats=["hdf5", "tar"],
        access_tier="open_direct",
        license="CC-BY-NC-SA-4.0 (Non-Commercial; UmeTrack dependency CC BY-NC 4.0)",
        clinical_or_task_labels=["3D hand joint-angle regression", "29 behavioral stages", "cross-user & cross-session generalization"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL LICENSE FLAG: **CC-BY-NC-SA-4.0** (Non-Commercial, ShareAlike)! Direct S3 tarball (`fb-ctrl-oss.s3.amazonaws.com/emg2pose/emg2pose_dataset.tar`). Paired with master `meta_emg2pose` (do NOT double-count sEMG hours!).",
        verification_status="primary_page_verified",
        evidence_excerpt="emg2pose is CC-BY-NC-SA-4.0 licensed",
        cache_file="raw_emg2pose_readme.txt",
        companion_file_types=["kinematics_force_video"],
        linked_signal_modalities=["EMG"],
        linked_signal_dataset_ids=["meta_emg2pose"],
        join_key_mechanism="HDF5 file container (time-aligned 2 kHz sEMG + joint_angles arrays via Emg2PoseSessionData)",
        clinical_domains_covered=["motor_rehab", "hci_xr"],
        companion_files_list=["emg2pose_dataset.tar (25,253 HDF5 session files)", "README.md"],
    ))

    # =========================================================================
    # GROUP 6: Clinical_Annotations_Scoring (8 records)
    # =========================================================================
    recs.append(make_rec(
        dataset_id="physionet_cinc2018_scoring",
        name="PhysioNet/CinC Challenge 2018 Sleep Stages & Non-Apnea Arousal Scoring",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/challenge-2018/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/6phb-r450",
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["PSG", "EEG", "EOG", "EMG", "ECG", "SAO2"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Sample-aligned *-arousal.mat sleep stage & non-apnea arousal annotations paired with 1,983 PSG recordings (994 public train labels); metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=1983,
        total_hours_declared=None,
        duration_basis="not_reported (1,983 PSG recordings: 994 public train + 989 hidden test; 266.6 GB total uncompressed)",
        storage_gb_declared=266.6,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["mat", "csv", "zip"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["non-apnea arousal detection", "sleep stages", "age/sex CSV"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired with master `physionet:challenge-2018` (266.6 GB includes waveforms — do NOT double-count!). Open AWS S3 `s3://physionet-open/challenge-2018/1.0.0/`.",
        verification_status="primary_page_verified",
        evidence_excerpt="Total uncompressed size: 266.6 GB.",
        cache_file="pn_cinc2018.txt",
        companion_file_types=["hypnogram_or_event_annotations", "questionnaires_phenotype"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG", "SAO2"],
        linked_signal_dataset_ids=["physionet:challenge-2018"],
        join_key_mechanism="record ID trXX-XXXX ↔ trXX-XXXX-arousal.mat + age-sex.csv",
        clinical_domains_covered=["sleep_apnea"],
        companion_files_list=["age-sex.csv", "tr03-0005-arousal.mat", "new-arousals.zip", "results.csv", "unofficial-phase-results.csv"],
    ))

    recs.append(make_rec(
        dataset_id="physionet_capslpdb_scoring",
        name="CAP Sleep Database (Cyclic Alternating Pattern Microstructure Scoring)",
        repository="PhysioNet",
        version_or_snapshot="1.0.0",
        primary_url="https://physionet.org/content/capslpdb/1.0.0/",
        paper_doi_or_url="https://doi.org/10.13026/C2VC79",
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["PSG", "EEG", "EOG", "EMG", "ECG"],
        sync_evidence_level="L3_shared_container_or_hardware_clock",
        sync_evidence_notes="Matched .txt sleep macro-stage & CAP A1/A2/A3 microstructure scoring files paired with 108 PSG .edf recordings; metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=108,
        total_hours_declared=None,
        duration_basis="not_reported (108 PSG EDF+TXT records across healthy & pathology cohorts; 40.1 GB uncompressed)",
        storage_gb_declared=40.1,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["edf", "txt"],
        access_tier="open_direct",
        license="Open Data Commons Attribution License v1.0",
        clinical_or_task_labels=["CAP A1/A2/A3 phases", "sleep stages", "bruxism", "insomnia", "NFLE", "narcolepsy", "PLM", "RBD", "SDB"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Paired with master `physionet:capslpdb` (40.1 GB includes waveforms — do NOT double-count!). Open AWS S3 `s3://physionet-open/capslpdb/1.0.0/`.",
        verification_status="primary_page_verified",
        evidence_excerpt="Total uncompressed size: 40.1 GB.",
        cache_file="pn_capslpdb.txt",
        companion_file_types=["hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "ECG"],
        linked_signal_dataset_ids=["physionet:capslpdb"],
        join_key_mechanism="matching filename stem (e.g., brux1.edf ↔ brux1.txt, ins1.edf ↔ ins1.txt, n1.edf ↔ n1.txt)",
        clinical_domains_covered=["sleep_apnea", "epilepsy_neuro"],
        companion_files_list=["ANNOTATORS", "brux1.txt", "ins1.txt", "n1.txt", "SHA256SUMS.txt"],
    ))

    recs.append(make_rec(
        dataset_id="tuh_clinical_event_suites",
        name="TUH Clinical EEG Annotation Suites (TUSZ v2.0.6, TUAR v3.0.1, TUEV v2.0.1, TUEP v3.1.0, TUAB v3.0.1, TUSL v2.0.1)",
        repository="Temple University NEDC (isip.piconepress.com)",
        version_or_snapshot="Jan 2026 rsync/ssh distribution (TUEG v2.0.2; TUSZ v2.0.6)",
        primary_url="https://isip.piconepress.com/projects/nedc/html/tuh_eeg/",
        paper_doi_or_url=None,
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["EEG"],
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Clinician-annotated seizure/artifact/event/slowing/epilepsy files linked back to TUEG v2.0.2 EDFs (26,846 clinical recordings 2002–2017); metadata-only",
        recording_type="continuous",
        raw_or_processed="raw_declared",
        n_subjects=None,
        n_recordings=26846,
        total_hours_declared=None,
        duration_basis="not_reported (parent TUEG v2.0.2 declares 26,846 clinical EEG recordings 2002–2017; subset counts omitted here)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["edf", "csv_bi", "tse", "rsync"],
        access_tier="credentialed_dua",
        license="not_reported (NEDC signed registration form + SSH key rsync required as of Jan 2026)",
        clinical_or_task_labels=["TUSZ v2.0.6 seizures", "TUAR v3.0.1 5 artifacts", "TUEV v2.0.1 6 events", "TUAB v3.0.1 normal/abnormal", "TUEP v3.1.0 epilepsy + meds", "TUSL v2.0.1 slowing"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="CRITICAL 2026 POLICY CATCH: Verbatim quote from NEDC downloads page — **'We no longer distribute reports with our corpora.'** Only keyword-search script execution on anonymized reports is offered via email! Also distribution shifted to SSH keys + rsync as of Jan 2026. Linked to master `tuh_*` (do NOT double-count EDFs!).",
        verification_status="primary_page_verified",
        evidence_excerpt="We no longer distribute reports with our corpora.",
        cache_file="tuh_eeg_site.txt",
        companion_file_types=["hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["tuh_tueg", "tuh_tuab", "tuh_tuar", "tuh_tuep", "tuh_tuev", "tuh_tusz", "tuh_tusl"],
        join_key_mechanism="TUEG v2.0.2 EDF filename/session stem across annotation suites (symlinked via rsync -L)",
        clinical_domains_covered=["epilepsy_neuro", "artifact_denoising", "general_inpatient"],
        companion_files_list=["tuh_eeg/v2.0.2", "tuh_eeg_abnormal/v3.0.1", "tuh_eeg_artifact/v3.0.1", "tuh_eeg_epilepsy/v3.1.0", "tuh_eeg_events/v2.0.1", "tuh_eeg_seizure/v2.0.6", "tuh_eeg_slowing/v2.0.1"],
    ))

    recs.append(make_rec(
        dataset_id="harness_moabb",
        name="MOABB: Mother of All BCI Benchmarks (Open-Source Evaluation Harness)",
        repository="GitHub / PyPI (NeuroTechX/moabb)",
        version_or_snapshot="1.7.2 (PyPI live 2026-12-22)",
        primary_url="https://github.com/NeuroTechX/moabb",
        paper_doi_or_url="https://doi.org/10.1088/1741-2552/aadea0",
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["EEG"],
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Evaluation harness / standardized dataset fetcher library (contains NO primary raw recordings itself)",
        recording_type="unknown",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (software harness fetching external public BCI EEG datasets)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["python_pkg", "mne"],
        access_tier="open_direct",
        license="BSD-3-Clause",
        clinical_or_task_labels=["MI-BCI", "P300/ERP", "SSVEP", "cross-session/cross-subject CV"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Open-source software evaluation harness (NOT a dataset — zero subjects added to inventory totals!). Built on MNE-Python & scikit-learn.",
        verification_status="api_tree_verified",
        evidence_excerpt="1.7.2",
        cache_file="pypi_moabb.json",
        companion_file_types=["hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="Python API dataset classes wrapping external open BCI repositories",
        clinical_domains_covered=["bci_gaze", "motor_rehab"],
        companion_files_list=["README.md", "pyproject.toml", "moabb (PyPI v1.7.2)"],
    ))

    recs.append(make_rec(
        dataset_id="harness_braindecode",
        name="Braindecode: Deep Learning Toolbox for Electrophysiological Decoding",
        repository="GitHub / PyPI (braindecode/braindecode)",
        version_or_snapshot="2.1.0 (PyPI live 2026-12-22)",
        primary_url="https://github.com/braindecode/braindecode",
        paper_doi_or_url="https://doi.org/10.1002/hbm.23730",
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["EEG"],
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="PyTorch decoding & dataset fetcher library (contains NO primary raw recordings itself)",
        recording_type="unknown",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (software library wrapping MOABB/TUH/Sleep-EDF/HBN etc.)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["python_pkg", "pytorch"],
        access_tier="open_direct",
        license="BSD-3-Clause",
        clinical_or_task_labels=["raw EEG decoding", "sleep staging", "abnormal detection", "data augmentation", "pretrained architectures"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Open-source PyTorch software harness (NOT a dataset — zero subjects added to inventory totals!).",
        verification_status="api_tree_verified",
        evidence_excerpt="2.1.0",
        cache_file="pypi_braindecode.json",
        companion_file_types=["hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG", "EOG", "EMG", "MEG"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="Python dataset fetchers & BaseConcatDataset windowers",
        clinical_domains_covered=["epilepsy_neuro", "sleep_apnea", "bci_gaze"],
        companion_files_list=["README.rst", "pyproject.toml", "braindecode (PyPI v2.1.0)"],
    ))

    recs.append(make_rec(
        dataset_id="harness_torcheeg",
        name="TorchEEG: PyTorch Library for EEG Representation & Benchmarking",
        repository="GitHub / PyPI (tczhangzhi/torcheeg)",
        version_or_snapshot="1.1.3 (PyPI live 2026-12-22)",
        primary_url="https://github.com/tczhangzhi/torcheeg",
        paper_doi_or_url=None,
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["EEG"],
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="PyTorch EEG benchmarking & dataset wrapper library (contains NO primary raw recordings itself)",
        recording_type="unknown",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (software library wrapping DEAP/SEED/MAHNOB/DREAMER/AMIGOS etc.)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["python_pkg", "pytorch"],
        access_tier="open_direct",
        license="MIT",
        clinical_or_task_labels=["affective EEG benchmarks", "motor imagery", "sleep", "transforms/splits"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Open-source software harness (NOT a dataset — note canonical GitHub path is `tczhangzhi/torcheeg`, NOT `torcheeg/torcheeg`!).",
        verification_status="api_tree_verified",
        evidence_excerpt="1.1.3",
        cache_file="pypi_torcheeg.json",
        companion_file_types=["hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="Python dataset classes expecting user-downloaded archives",
        clinical_domains_covered=["affective_computing", "bci_gaze", "sleep_apnea"],
        companion_files_list=["README.md", "setup.py", "torcheeg (PyPI v1.1.3)"],
    ))

    recs.append(make_rec(
        dataset_id="harness_eeg_fm_bench",
        name="EEG-FM-Bench (Systematic Evaluation Benchmark: 14 Curated Datasets / 10 Paradigms)",
        repository="GitHub (xw1216/EEG-FM-Bench) & arXiv",
        version_or_snapshot="arXiv:2508.17742v3",
        primary_url="https://github.com/xw1216/EEG-FM-Bench",
        paper_doi_or_url="https://arxiv.org/abs/2508.17742",
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["EEG"],
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Standardized evaluation benchmark suite wrapping 14 external datasets (users download data separately from original sources)",
        recording_type="unknown",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (benchmark harness covering 14 external datasets across 10 paradigms)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["python_pkg", "yaml"],
        access_tier="open_direct",
        license="Apache-2.0",
        clinical_or_task_labels=["BCIC-2a/PhysioMI/Mimul-11", "SEED/SEED-V/SEED-VII", "TUAB/TUEV/Siena/HMC/TUSL", "diagnostic analyses"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Software evaluation harness ONLY (users must download all 14 underlying datasets separately under original licenses). Verified distinct from `harness_eeg_fm_compass`!",
        verification_status="primary_page_verified",
        evidence_excerpt="14 datasets across 10 canonical EEG paradigms",
        cache_file="raw_eegfmbench_xw.txt",
        companion_file_types=["hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["tuh_tuab", "tuh_tuev", "tuh_tusl", "bcmi_seed", "bcmi_seed_v", "physionet:hmc-sleep-staging"],
        join_key_mechanism="data/dataset/*.py adapter definitions pointing to separately downloaded corpora",
        clinical_domains_covered=["epilepsy_neuro", "sleep_apnea", "affective_computing", "bci_gaze"],
        companion_files_list=["README.md", "LICENSE (Apache 2.0)", "data/dataset/"],
    ))

    recs.append(make_rec(
        dataset_id="harness_eeg_fm_compass",
        name="EEG-FM-Compass (Fair & Comprehensive EEG Foundation Model Benchmark)",
        repository="GitHub (Dingkun0817/EEG-FM-Benchmark) & arXiv",
        version_or_snapshot="arXiv:2601.17883 (updated Dec 18, 2026)",
        primary_url="https://github.com/Dingkun0817/EEG-FM-Benchmark",
        paper_doi_or_url="https://arxiv.org/abs/2601.17883",
        primary_modality="Clinical_Annotations_Scoring",
        modalities_present=["EEG"],
        sync_evidence_level="L0_single_modality",
        sync_evidence_notes="Evaluation benchmark codebase for open-source EEG foundation models (no raw recordings redistributed)",
        recording_type="unknown",
        raw_or_processed="unknown",
        n_subjects=None,
        n_recordings=None,
        total_hours_declared=None,
        duration_basis="not_reported (benchmark harness; no primary raw EEG cohort)",
        storage_gb_declared=None,
        sampling_rate_hz=[],
        channel_count=None,
        file_formats=["python_pkg"],
        access_tier="open_direct",
        license="MIT",
        clinical_or_task_labels=["open-source EEG-FM leaderboard", "fair evaluation protocol"],
        has_diagnostic_text=False,
        population_species="human",
        overlap_or_dedup_notes="Bonus live discovery alongside `harness_eeg_fm_bench`! Distinct repo (`Dingkun0817/EEG-FM-Benchmark`, MIT License, arXiv:2601.17883; note README badge displays 2507.20254 while linking to 2601.17883!).",
        verification_status="primary_page_verified",
        evidence_excerpt="EEG-FM-Compass",
        cache_file="raw_eegfmbench_dk.txt",
        companion_file_types=["hypnogram_or_event_annotations"],
        linked_signal_modalities=["EEG"],
        linked_signal_dataset_ids=["standalone_ecosystem"],
        join_key_mechanism="benchmark evaluation scripts over separately downloaded public EEG datasets",
        clinical_domains_covered=["foundation_model_eval"],
        companion_files_list=["README.md", "LICENSE (MIT)"],
    ))

    return recs


# =============================================================================
# VALIDATION ENGINE (reused by both main run and hostile --self-test!)
# =============================================================================
def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _is_valid_url(val: Any) -> bool:
    if not isinstance(val, str) or any(ch.isspace() for ch in val.strip()):
        return False
    p = urllib.parse.urlparse(val.strip())
    return p.scheme in {"http", "https"} and bool(p.netloc) and "." in p.netloc


def _is_utc_iso(val: Any) -> bool:
    if not isinstance(val, str) or not val.strip():
        return False
    s = val.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return False
    return d.tzinfo is not None and d.utcoffset() == dt.timedelta(0)


def _is_finite_num(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(float(val))


def load_master_ids(master_path: pathlib.Path = MASTER_JSONL) -> set[str]:
    ids: set[str] = set()
    for ln in master_path.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            ids.add(json.loads(ln)["dataset_id"])
    return ids


def check_no_bom_utf8(path: pathlib.Path) -> list[str]:
    raw = path.read_bytes()
    errs: list[str] = []
    if raw.startswith(b"\xef\xbb\xbf"):
        errs.append(f"UTF-8 BOM detected: {path}")
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")):
        errs.append(f"UTF-16/32 BOM detected: {path}")
    try:
        raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        errs.append(f"Invalid UTF-8 in {path}: {exc}")
    return errs


def validate_records(
    rows: list[dict[str, Any]],
    manifest: dict[str, dict[str, str]],
    master_ids: set[str],
    cache_dir: pathlib.Path = CACHE,
) -> list[str]:
    errs: list[str] = []
    if not rows:
        return ["Zero records!"]
    seen_ids: set[str] = set()
    cache_text_memo: dict[str, str] = {}

    for idx, r in enumerate(rows):
        did = r.get("dataset_id", f"<row-{idx}>")
        if list(r.keys()) != FIELDS_36:
            missing = set(FIELDS_36) - set(r.keys())
            extra = set(r.keys()) - set(FIELDS_36)
            errs.append(f"[{did}] Schema mismatch: missing={sorted(missing)} extra={sorted(extra)} order_ok={list(r.keys())==FIELDS_36}")
        if not isinstance(did, str) or not did.strip():
            errs.append(f"[row-{idx}] Empty dataset_id")
            continue
        if did in seen_ids:
            errs.append(f"[{did}] Duplicate dataset_id")
        seen_ids.add(did)

        if not _is_valid_url(r.get("primary_url")):
            errs.append(f"[{did}] Invalid primary_url: {r.get('primary_url')!r}")
        if r.get("paper_doi_or_url") is not None and not _is_valid_url(r.get("paper_doi_or_url")):
            errs.append(f"[{did}] Invalid paper_doi_or_url: {r.get('paper_doi_or_url')!r}")

        if r.get("primary_modality") not in ALLOWED_PRIMARY_MODALITY:
            errs.append(f"[{did}] Bad primary_modality: {r.get('primary_modality')!r}")
        if r.get("sync_evidence_level") not in ALLOWED_SYNC_LEVELS:
            errs.append(f"[{did}] Forbidden/invalid sync_evidence_level: {r.get('sync_evidence_level')!r}")
        if r.get("recording_type") not in ALLOWED_RECORDING_TYPES:
            errs.append(f"[{did}] Bad recording_type: {r.get('recording_type')!r}")
        if r.get("raw_or_processed") not in ALLOWED_RAW_PROCESSED:
            errs.append(f"[{did}] Bad raw_or_processed: {r.get('raw_or_processed')!r}")
        if r.get("access_tier") not in ALLOWED_ACCESS_TIERS:
            errs.append(f"[{did}] Bad access_tier: {r.get('access_tier')!r}")
        if r.get("verification_status") not in ALLOWED_VERIFICATION_STATUS:
            errs.append(f"[{did}] Bad verification_status: {r.get('verification_status')!r}")

        lic = r.get("license")
        if lic is None or not isinstance(lic, str) or not lic.strip():
            errs.append(f"[{did}] license must be non-empty string (never null): {lic!r}")

        if not isinstance(r.get("is_multimodal"), bool):
            errs.append(f"[{did}] is_multimodal must be bool")
        if not isinstance(r.get("has_diagnostic_text"), bool):
            errs.append(f"[{did}] has_diagnostic_text must be bool")

        mods = r.get("modalities_present")
        if isinstance(mods, list):
            if (len(mods) >= 2) != bool(r.get("is_multimodal")):
                errs.append(f"[{did}] is_multimodal={r.get('is_multimodal')} inconsistent with modalities_present={mods}")
            if len(mods) >= 2 and r.get("sync_evidence_level") == "L0_single_modality":
                errs.append(f"[{did}] multimodal row cannot have L0_single_modality")
            if len(mods) == 1 and r.get("sync_evidence_level") != "L0_single_modality":
                errs.append(f"[{did}] single-modality row must have L0_single_modality")

        for nf in NUMERIC_NULLABLE_FIELDS:
            nv = r.get(nf)
            if nv is not None and not _is_finite_num(nv):
                errs.append(f"[{did}] Non-finite/invalid numeric {nf}={nv!r}")
            elif nv is not None and float(nv) < 0:
                errs.append(f"[{did}] Negative numeric {nf}={nv!r}")

        for lf in LIST_FIELDS:
            lv = r.get(lf)
            if not isinstance(lv, list):
                errs.append(f"[{did}] Field {lf} must be list, got {type(lv).__name__}")

        if isinstance(r.get("sampling_rate_hz"), list):
            for sr in r["sampling_rate_hz"]:
                if not _is_finite_num(sr) or float(sr) <= 0:
                    errs.append(f"[{did}] Invalid sampling_rate_hz element: {sr!r}")

        cft = r.get("companion_file_types")
        if isinstance(cft, list):
            if not cft:
                errs.append(f"[{did}] companion_file_types cannot be empty")
            for tok in cft:
                if tok not in ALLOWED_COMPANION_TYPES:
                    errs.append(f"[{did}] Invalid companion_file_types token: {tok!r}")

        linked_ids = r.get("linked_signal_dataset_ids")
        if isinstance(linked_ids, list):
            if not linked_ids:
                errs.append(f"[{did}] linked_signal_dataset_ids cannot be empty")
            for lid in linked_ids:
                if lid != "standalone_ecosystem" and lid not in master_ids:
                    errs.append(f"[{did}] linked_signal_dataset_ids contains unknown master ID: {lid!r}")

        if not _is_utc_iso(r.get("verified_utc")):
            errs.append(f"[{did}] Invalid UTC ISO-8601 verified_utc: {r.get('verified_utc')!r}")

        ex = r.get("evidence_excerpt")
        if not isinstance(ex, str) or not ex.strip():
            errs.append(f"[{did}] Empty evidence_excerpt")
        else:
            mf = manifest.get(did)
            if not mf:
                errs.append(f"[{did}] Missing _cache_manifest entry")
            else:
                cf = cache_dir / mf["cache_file"]
                if not cf.exists():
                    errs.append(f"[{did}] Missing cache file: {cf}")
                else:
                    if mf["cache_file"] not in cache_text_memo:
                        cache_text_memo[mf["cache_file"]] = _norm_ws(cf.read_text(encoding="utf-8"))
                    if _norm_ws(ex) not in cache_text_memo[mf["cache_file"]]:
                        errs.append(f"[{did}] evidence_excerpt NOT found verbatim in _cache/{mf['cache_file']}: {ex[:80]!r}")

        # Placeholder check on visible string fields
        for k in ["name", "repository", "version_or_snapshot", "duration_basis", "join_key_mechanism", "overlap_or_dedup_notes"]:
            v = r.get(k)
            if isinstance(v, str) and PLACEHOLDER_RE.search(v):
                errs.append(f"[{did}] Placeholder detected in {k}: {v[:80]!r}")

    return errs


def _to_tsv_cell(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, list):
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def validate_jsonl_tsv_parity(jsonl_path: pathlib.Path, tsv_path: pathlib.Path) -> list[str]:
    errs: list[str] = []
    jrows = [json.loads(ln) for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    with tsv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if reader.fieldnames != FIELDS_36:
            return [f"TSV header mismatch: {reader.fieldnames}"]
        trows = list(reader)
    if len(jrows) != len(trows):
        return [f"Row count mismatch JSONL={len(jrows)} vs TSV={len(trows)}"]
    for i, (jr, tr) in enumerate(zip(jrows, trows)):
        did = jr.get("dataset_id", i)
        for col in FIELDS_36:
            jv = jr.get(col)
            tv = tr.get(col)
            if jv is None:
                if tv != "":
                    errs.append(f"[{did}] {col}: JSONL=None vs TSV={tv!r}")
            elif isinstance(jv, bool):
                if tv != ("true" if jv else "false"):
                    errs.append(f"[{did}] {col}: JSONL={jv} vs TSV={tv!r}")
            elif isinstance(jv, list):
                try:
                    parsed = json.loads(tv) if tv else []
                except json.JSONDecodeError:
                    errs.append(f"[{did}] {col}: invalid JSON list in TSV: {tv!r}")
                    continue
                if parsed != jv:
                    errs.append(f"[{did}] {col}: list mismatch JSONL={jv!r} vs TSV={parsed!r}")
            elif _is_finite_num(jv):
                try:
                    tf = float(tv)
                except (TypeError, ValueError):
                    errs.append(f"[{did}] {col}: JSONL={jv} vs non-numeric TSV={tv!r}")
                    continue
                if not math.isfinite(tf) or not math.isclose(float(jv), tf, rel_tol=1e-6, abs_tol=1e-6):
                    errs.append(f"[{did}] {col}: num mismatch JSONL={jv} vs TSV={tf}")
            else:
                if str(jv) != str(tv):
                    errs.append(f"[{did}] {col}: str mismatch JSONL={jv!r} vs TSV={tv!r}")
    return errs


def validate_markdown_parity(md_path: pathlib.Path, rows: list[dict[str, Any]]) -> list[str]:
    errs: list[str] = []
    txt = md_path.read_text(encoding="utf-8")
    # Check machine-verifiable header totals
    m_tot = re.search(r"记录总数\*\*：`(\d+)`", txt)
    if not m_tot or int(m_tot.group(1)) != len(rows):
        errs.append(f"MD total mismatch: found={m_tot.group(1) if m_tot else None}, expected={len(rows)}")
    diag_exp = sum(1 for r in rows if r["has_diagnostic_text"])
    m_diag = re.search(r"has_diagnostic_text=true`\)\*\*：`(\d+)`", txt)
    if not m_diag or int(m_diag.group(1)) != diag_exp:
        errs.append(f"MD has_diagnostic_text mismatch: found={m_diag.group(1) if m_diag else None}, expected={diag_exp}")
    sa_exp = sum(1 for r in rows if r["linked_signal_dataset_ids"] == ["standalone_ecosystem"])
    m_sa = re.search(r"standalone_ecosystem`\)\*\*：`(\d+)`", txt)
    if not m_sa or int(m_sa.group(1)) != sa_exp:
        errs.append(f"MD standalone_ecosystem mismatch: found={m_sa.group(1) if m_sa else None}, expected={sa_exp}")
    nc_re = re.compile(r"(?:cc[- ]by[- ]nc|non-commercial|noncommercial)", re.I)
    nc_exp = sum(1 for r in rows if nc_re.search(r["license"]) and r["dataset_id"] != "osf_things_eeg2_stimuli")
    m_nc = re.search(r"非商用限制提示.*?：\s*`(\d+)`", txt)
    if not m_nc or int(m_nc.group(1)) != nc_exp:
        errs.append(f"MD NC count mismatch: found={m_nc.group(1) if m_nc else None}, expected={nc_exp}")

    # Check primary_modality table counts
    pm_counts = collections.Counter(r["primary_modality"] for r in rows)
    for mod, cnt in pm_counts.items():
        m = re.search(rf"\|\s*`{re.escape(mod)}`\s*\|\s*(\d+)\s*\|", txt)
        if not m or int(m.group(1)) != cnt:
            errs.append(f"MD primary_modality count mismatch for {mod}: found={m.group(1) if m else None}, expected={cnt}")

    # Check access_tier table counts
    at_counts = collections.Counter(r["access_tier"] for r in rows)
    for tier, cnt in at_counts.items():
        m = re.search(rf"\|\s*`{re.escape(tier)}`\s*\|\s*(\d+)\s*\|", txt)
        if not m or int(m.group(1)) != cnt:
            errs.append(f"MD access_tier count mismatch for {tier}: found={m.group(1) if m else None}, expected={cnt}")

    # Check every dataset_id and exact primary_url appears in MD
    for r in rows:
        if r["dataset_id"] not in txt:
            errs.append(f"MD missing dataset_id: {r['dataset_id']}")
        if r["primary_url"].rstrip("/") not in txt:
            errs.append(f"MD missing primary_url: {r['dataset_id']} -> {r['primary_url']}")

    # Check local Markdown links resolve
    link_re = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
    for m in link_re.finditer(txt):
        target = m.group(1).strip()
        if target.startswith(("#", "mailto:", "http://", "https://")):
            continue
        if target.startswith("file:///"):
            lp = pathlib.Path(urllib.parse.unquote(target[len("file:///"):]).split("#")[0])
        else:
            rel = urllib.parse.unquote(target.split("#")[0])
            if not rel:
                continue
            lp = (md_path.parent / rel).resolve()
        if not lp.exists():
            errs.append(f"MD broken local link: {target} -> {lp}")
    return errs


def render_markdown(rows: list[dict[str, Any]], master_row_count: int, master_unique_ids: int, on_mri_count: int) -> str:
    pm_c = collections.Counter(r["primary_modality"] for r in rows)
    at_c = collections.Counter(r["access_tier"] for r in rows)
    diag_n = sum(1 for r in rows if r["has_diagnostic_text"])
    nc_re = re.compile(r"(?:cc[- ]by[- ]nc|non-commercial|noncommercial)", re.I)
    # Exclude paper-PDF-only NC note on osf_things_eeg2_stimuli (dataset on OSF is CC BY 4.0)
    nc_rows = [r["dataset_id"] for r in rows if nc_re.search(r["license"]) and r["dataset_id"] != "osf_things_eeg2_stimuli"]
    nc_n = len(nc_rows)
    harness_n = sum(1 for r in rows if r["dataset_id"].startswith("harness_"))
    data_n = len(rows) - harness_n
    linked_standalone = sum(1 for r in rows if r["linked_signal_dataset_ids"] == ["standalone_ecosystem"])

    def esc(s: Any) -> str:
        if s is None:
            return "—"
        return str(s).replace("|", "\\|").replace("\n", " ")

    lines: list[str] = []
    lines.append("# 生理信号关联临床 EHR、医学影像、刺激、眼动、运动学与标注生态调研")
    lines.append("")
    lines.append("> **核验声明**：本报告所有记录均于 **2026-12-22** 针对官方一手页面/API/数据字典/论文元数据实时抓取并缓存于 [`_cache/`](_cache/)，每一条 `evidence_excerpt` 均通过脚本对缓存原文件的逐字子串校验。未公开字段一律标 `null` / `not_reported`，绝不凭印象补全；元数据级审计绝不标注 `L4_waveform_verified_sync`。")
    lines.append("")
    lines.append("## 0. 核心统计总览（机器校验锚点）")
    lines.append("")
    lines.append(f"- **记录总数**：`{len(rows)}`（含 `{data_n}` 条数据集/伴随元数据生态 + `{harness_n}` 条开源评测框架；36 字段统一 Schema：30 标准字段 + 6 伴随生态字段；关联基准母库 `master-synthesis/master_datasets.jsonl` 共 `{master_row_count}` 行 / `{master_unique_ids}` 个唯一 `dataset_id`，防止波形重复计数）")
    lines.append(f"- **含自由文本诊断/分诊/影像报告 (`has_diagnostic_text=true`)**：`{diag_n}` 条")
    lines.append(f"- **数据集级含非商用限制提示 (`CC-BY-NC*`/`non-commercial`)**：`{nc_n}` 条（`{', '.join(nc_rows)}`；另 `osf_things_eeg2_stimuli` 仅论文 PDF 为 CC-BY-NC-ND，OSF 数据集本身为 CC BY 4.0）")
    lines.append(f"- **独立/未映射母库 ID 生态 (`standalone_ecosystem`)**：`{linked_standalone}` 条")
    lines.append(f"- **OpenNeuro 含 MRI+EEG 交叉引用总数（动态读自母库）**：`{on_mri_count}` 套")
    lines.append("")
    lines.append("### 按 `primary_modality` 分布")
    lines.append("")
    lines.append("| primary_modality | 记录数 | 说明 |")
    lines.append("|---|---:|---|")
    pm_desc = {
        "EHR_Clinical_Tabular": "临床 EHR、化验、用药、共病、结局与队列问卷表（含 NSRR 8 队列）",
        "Medical_Imaging_Linked": "CXR / 脑 MRI / 心脏 MRI / fMRI 与生理信号联动（含 OpenNeuro 33 套索引）",
        "Audio_Video_Stimulus": "图像/音乐视频/音视频刺激、面部录像与连续情感标注",
        "Eye_Tracking_Gaze": "阅读/凝视/放射科阅片眼动与生理信号/影像联动",
        "Kinematics_Motion_Force": "3D 运动捕捉、手套运动学、力学传感器、RGB-D 深度视频 + sEMG/EEG",
        "Clinical_Annotations_Scoring": "临床睡眠/微结构/发作/伪迹标注套件及开源评测框架",
    }
    for mod in ["EHR_Clinical_Tabular", "Medical_Imaging_Linked", "Audio_Video_Stimulus", "Eye_Tracking_Gaze", "Kinematics_Motion_Force", "Clinical_Annotations_Scoring"]:
        lines.append(f"| `{mod}` | {pm_c.get(mod, 0)} | {pm_desc[mod]} |")
    lines.append("")
    lines.append("### 按 `access_tier` 获取门槛分布")
    lines.append("")
    lines.append("| access_tier | 记录数 | 典型准入机制 |")
    lines.append("|---|---:|---|")
    at_desc = {
        "open_direct": "免注册直下（CC0 / CC BY / ODC-By / ODbL / BSD / MIT / Apache；注意个别含 NC）",
        "open_registration": "注册同意使用条款即可获取（无需 CITI/人工课题审批）",
        "credentialed_dua": "实名认证 + CITI 培训 + 签署 DUA（PhysioNet Credentialed / NSRR / TUH NEDC / HBN 表型）",
        "restricted_application": "逐项课题申请/贡献者审核/付费协议或受限许可（HiRID / AmsterdamUMCdb / UK Biobank / Cam-CAN / PhysioNet Restricted 1.5.0 / DEAP / AMIGOS / MAHNOB / K-EmoCon / DREAMER）",
    }
    for tier in ["open_direct", "open_registration", "credentialed_dua", "restricted_application"]:
        lines.append(f"| `{tier}` | {at_c.get(tier, 0)} | {at_desc[tier]} |")
    lines.append("")
    lines.append("### 2026-12-22 实时核验发现的关键勘误与变化（P0 级提示）")
    lines.append("")
    lines.append("1. **`MIMIC-Eye` 真实 PhysioNet 路径与许可变化**：旧地址 `physionet.org/content/mimic-eye/` 返回 **HTTP 404**，现行权威路径为 [`mimic-eye-multimodal-datasets/1.0.0/`](https://physionet.org/content/mimic-eye-multimodal-datasets/1.0.0/)（**PhysioNet Restricted Health Data License 1.5.0**，不同于 Credentialed 1.5.0）；同时新核验收录 [`REFLACX`](https://physionet.org/content/reflacx-xray-localization/1.0.0/)（3,032 例）与 [`EGD-CXR`](https://physionet.org/content/egd-cxr/1.0.0/)（1,083 例）。")
    lines.append("2. **`MC-MED` 精确就诊量**：PhysioNet v1.0.1 / *Scientific Data* 2025 摘要明确申报 **`118,385` 次成人急诊就诊 / `70,545` 名唯一患者**（2020–2022），而非仅传言的 83,623 次；含 `rads.csv` 影像印象摘要。")
    lines.append("3. **`EEGEyeNet` OpenNeuro 子集陷阱**：OpenNeuro `ds005872`（v1.0.0）**仅含 1 名被试（`EP10`，12 个文件）**！完整 356 人数据集位于 OSF [`osf.io/ktv7m/`](https://osf.io/ktv7m/)。")
    lines.append("4. **`TUH EEG` 2026 政策重大变更**：NEDC 官网逐字声明 *“We no longer distribute reports with our corpora.”*（仅代跑匿名报告关键词检索脚本），且自 **2026 年 1 月**起改用 SSH 密钥 + `rsync` 分发（TUEG `v2.0.2`、TUSZ `v2.0.6`、TUAB/TUAR `v3.0.1`、TUEP `v3.1.0`、TUEV/TUSL `v2.0.1`）。")
    lines.append("5. **`AmsterdamUMCdb` 升级至 v1.5.0**（2024 年 5 月，OMOP CDM v5.4，`23,106` 次成人 ICU/HDU 入院）；**`NSRR WSC` v0.10.0**（**2026-12-02**）刚新增死亡/全因死亡结局；**`MIMIC-IV-Ext-ECG-Glucose` v1.0.0**（**2026-10-06**）正式发布 `437,671` 对 ±240 min 血糖–ECG 配对。")
    lines.append("6. **旧域名迁移/失效与 PoW 门禁**：`NKI-Rockland` 旧 NITRC 页声明 2025 年 7 月起迁移至 `https://rocklandsample.org/`；`DEAP`/`AMIGOS` 旧 QMUL 链接重定向至 EECS 首页；`MAHNOB-HCI` 子页 `/hci-tagging/` 404 但根页存活；`putEMG` 旧官网 404 但 `biolab-put/putemg-downloader` 存活（**CC BY-NC 4.0**）；`CWL` NITRC 页受 Anubis 工作量证明门禁拦截（依规不绕过，诚实标 `paper_only_needs_portal_check`）。")
    lines.append("7. **非商用（NC）许可警示**：`emg2pose`（**CC-BY-NC-SA-4.0**）、`putEMG`（**CC BY-NC 4.0**）、`HBN`（整体 CC BY 4.0，**部分被试子集为 CC BY-NC-SA**）、`NSRR CFS/NCHSDB`（非商用）。")
    lines.append("")

    # Section 1: EHR + Clinical Outcome Matrix
    lines.append("## 1. 临床 EHR、化验、用药与共病伴随表（重点：糖尿病 / 心血管 / ICU 与死亡结局）")
    lines.append("")
    lines.append("> **波形与周期性生命体征辨析（防误用）**：`eICU-CRD`、`HiRID`、`AmsterdamUMCdb` **仅含周期性生命体征趋势与 EHR，不含原始 125–500 Hz 高频波形**；真正与原始高频波形主键直连的临床底座为 **`MIMIC-IV`、`MIMIC-IV-ED`、`MIMIC-III`、`VitalDB`、`MC-MED` 及 `NSRR` 八大队列**。")
    lines.append("")
    lines.append("### 糖尿病/血糖、心血管/CVD 与死亡结局可用表矩阵")
    lines.append("")
    lines.append("| 数据集 | `dataset_id` | 糖尿病/血糖 | 心血管/CVD | 死亡/ICU 结局 | 关键已验证文件/字段证据 |")
    lines.append("|---|---|---|---|---|---|")
    matrix = [
        ("MIMIC-IV v3.1", "physionet_mimiciv_clinical", "是（`labevents.csv` 血糖/HbA1c + ICD + 胰岛素）", "是（ICD-9/10 + 处方 + 生命体征）", "是（院内/随访死亡、`icustays.csv`）", "`admissions.csv`, `labevents.csv`, `diagnoses_icd.csv`, `prescriptions.csv`"),
        ("MIMIC-IV-Ext-ECG-Glucose v1.0.0", "physionet_mimiciv_ext_ecg_glucose", "**直接专库**（437,671 对 ±240 min 血糖-ECG；低血糖 1.6%；含胰岛素/葡萄糖混杂标记）", "关联 12 导联 ECG", "来源 ICU/住院患者", "`mimiciv_ecg_glucose_aligned.csv`, `data_dictionary.csv`"),
        ("MIMIC-IV-ECG-Ext-ICD v1.0.1", "physionet_mimiciv_ecg_ext_icd", "是（ED/住院 ICD-10-CM 编码）", "是（全部心血管 ICD-10-CM）", "可经 `hosp_hadm_id` 回连 MIMIC-IV", "`records_w_diag_icd10.csv`"),
        ("MIMIC-III v1.4", "physionet_mimiciii_clinical", "是（`LABEVENTS` + `DIAGNOSES_ICD`）", "是（含 `NOTEEVENTS` 自由文本）", "是（明确含出院后死亡）", "`LABEVENTS.csv`, `NOTEEVENTS.csv`, `DIAGNOSES_ICD.csv`"),
        ("VitalDB v1.0.0", "vitaldb_clinical_labs", "是（`lab_data.csv` 明确含 `gluc` mg/dL 70–110）", "是（73 围术期临床 + 血液动力学参数）", "是（手术/围术期结局，CC BY 4.0 免审批）", "`clinical_data.csv`, `lab_data.csv`, `track_names.csv`"),
        ("MC-MED v1.0.1", "mc_med_clinical_companion", "是（`labs.csv` + `pmh.csv` ICD-9/10 + `meds.csv`）", "是（急诊波形 + `rads.csv` + 既往史）", "是（急诊 disposition/后续就诊）", "`visits.csv`, `labs.csv`, `meds.csv`, `pmh.csv`, `rads.csv`, `orders.csv`"),
        ("eICU-CRD v2.0", "physionet_eicu_crd", "是（`lab.csv` + `diagnosis.csv`）", "是（208 医院多中心，无原始高频波形）", "是（APACHE 评分与 ICU 死亡）", "`patient.csv`, `vitalPeriodic.csv`, `lab.csv`, `apachePatientResult.csv`"),
        ("HiRID v1.1.1", "physionet_hirid", "是（681 参数化验/用药，无原始高频波形）", "是（高时间分辨率监测）", "是（ICU 死亡，须贡献者审核）", "`hirid_variable_reference.csv`, `ordinal_vars_ref.csv`"),
        ("AmsterdamUMCdb v1.5.0", "amsterdamumcdb", "是（OMOP CDM v5.4 `measurement`）", "是（23,106 入院，无原始高频波形）", "是（欧洲成人 ICU/HDU 结局）", "OMOP CDM v5.4 (`person`, `measurement`, `drug_exposure`)"),
        ("NSRR SHHS v0.21.0", "nsrr_shhs_clinical", "缓存页未命中（须 DUA 后核查 CSV）", "是（冠心病/中风/高血压，随访至 2010）", "是（全因死亡 all-cause mortality）", "`datasets/` CSV, `forms/`, `nsrr_age.json`"),
        ("NSRR MESA v0.8.0", "nsrr_mesa_clinical", "缓存页未命中（须 DUA 后核查 CSV）", "是（亚临床与进展性 CVD）", "缓存页未命中", "`mesa_qs_annotated.json`, `datasets/` CSV"),
        ("NSRR MrOS v0.6.0", "nsrr_mros_clinical", "缓存页未命中", "是（血管疾病）", "是（死亡率/跌倒/骨折）", "`mros1_medical_history_form.json`, `mros2_medical_history_form.json`"),
        ("NSRR SOF v0.8.0", "nsrr_sof_clinical", "缓存页未命中", "是（中风）", "是（全因与死因别死亡 + 用药）", "`datasets/` CSV, `qs_annotated.json`"),
        ("NSRR WSC v0.10.0", "nsrr_wsc_clinical", "提及代谢紊乱（须核查具体字段）", "是（CVD）", "**是（v0.10.0，2026-12-02 新增死亡结局！）**", "`wsc_health_interview_form.json`, `wsc_medications_form.json`"),
        ("NSRR CFS / CHAT / NCHSDB", "nsrr_cfs_clinical / nsrr_chat_clinical / nsrr_nchsdb_clinical", "缓存页未命中（NCHSDB 含纵向儿童 EHR `DIAGNOSIS.csv`）", "儿童/家族 OSA 为主", "非主要终点", "`sf36.json` / `chat_cbc_forms.json` / `DIAGNOSIS.csv`"),
        ("HBN 表型电池 / TDBRAIN / LEMON", "hbn_phenotypic_clinical / tdbrain_clinical_metadata / mpi_lemon_behavioral_metadata", "LEMON 含血液样本（无糖尿病标签）", "LEMON 含血压/心率/呼吸", "非 ICU 死亡结局；主攻**精神/认知/抑郁/ADHD**", "LORIS/COINS 字典 / `TDBRAIN` / `SCID-I/HAMD`"),
    ]
    for tup in matrix:
        lines.append("| " + " | ".join(tup) + " |")
    lines.append("")

    # Section 2: Medical Imaging Linked
    lines.append("## 2. 跨模态医学影像联动（CXR / 脑 MRI / 心脏 MRI / fMRI + 生理信号）")
    lines.append("")
    lines.append(f"- **临床胸片 + ECG/EHR 闭环**：[`MIMIC-CXR`](https://physionet.org/content/mimic-cxr/2.1.0/)（v2.1.0，`377,110` 张 DICOM / `227,835` 检查 + 自由文本报告）、[`MIMIC-CXR-JPG`](https://physionet.org/content/mimic-cxr-jpg/2.1.0/)（CheXpert/NegBio 结构化标签）、[`Symile-MIMIC`](https://physionet.org/content/symile-mimic/1.0.0/)（`11,622` 住院，显式组合 CXR + 12 导联 ECG + 化验，防患者泄漏切分）。")
    lines.append(f"- **大规模人群与发育/老龄脑-心影像队列**：[`HBN MRI+EEG`](https://fcon_1000.projects.nitrc.org/indi/cmi_healthy_brain_network/MRI_EEG.html)（AWS S3 免审批直下，注意子集 CC BY-NC-SA）、[`Cam-CAN CC700`](https://opendata.mrc-cbu.cam.ac.uk/projects/camcan/)（~700 人 MRI+MEG+认知，2027 将释放第 4–5 期）、[`MOUS`](https://data.ru.nl/collections/di/dccn/DSC_3011020.09_236)（204 人 MRI+MEG 语言）、[`UK Biobank`](https://biobank.ndph.ox.ac.uk/showcase/field.cgi?id=20205)（截至 2025-09 仅 12 导联 ECG Field 20205 已达 `95,069` 人 / `109,480` 份，另含脑/心/腹 MRI 与 DXA，付费审批）、[`HCP Young Adult 1200`](https://www.humanconnectome.org/study/hcp-young-adult/document/1200-subjects-data-release) 及已迁址的 [`NKI-Rockland`](https://fcon_1000.projects.nitrc.org/indi/enhanced/)。")
    lines.append(f"- **同步 EEG-fMRI 生态**：母库 `master_datasets.jsonl` 中精确共 **`{on_mri_count}` 套** OpenNeuro EEG+MRI/fMRI 数据集（由 `openneuro_eeg_fmri_pack` 汇总交叉引用，代表作：`ds002336`、`ds002338`、`ds003768`、`ds002725`、`ds004718`、`ds005345`、`ds006040`、`ds003645`、`ds006576`、`ds007181`），叠加独立队列 [`NatView`](https://fcon_1000.projects.nitrc.org/indi/retro/nat_view.html)（N=22，CC BY 4.0，含眼动+ECG+呼吸）、[`NODDI`](https://osf.io/94c5t/)（OSF `94c5t`）及 [`CWL`](https://www.nitrc.org/projects/cwl_eeg_fmri/)（NITRC 受 PoW 门禁）。")
    lines.append("")

    # Section 3: Stimuli / Eye / Kinematics / Clinical Annotations & Harnesses
    lines.append("## 3. 视听刺激、眼动凝视、运动学力学、临床分期标注与评测框架")
    lines.append("")
    lines.append("- **视觉/音视频刺激与连续情感标注**：`THINGS-EEG`（OSF `hd6zk` + OpenNeuro `ds003825` CC0，50 人 / 22,248 图 / 1,854 概念）与 `THINGS-EEG2`（OSF `3jk45`，10 人 / 每人 82,160 试次）；情感视频生态 `CASE`（Figshare CC0 连续操纵杆效价/唤醒度）为免审批直下，其余 `DEAP`、`MAHNOB-HCI`、`AMIGOS`、`K-EmoCon`（Zenodo restricted）、`DREAMER`（Zenodo restricted）均须申请或受限。")
    lines.append("- **眼动/注视与跨模态可解释性**：阅读生态 `ZuCo 1.0`（12 人 / 21,629 词 / 154,173 注视点）与 `ZuCo 2.0`（18 人 / 739 句）；EEG-凝视基准 `EEGEyeNet` 完整 356 人版位于 OSF `ktv7m`（避开仅 1 人的 `ds005872`！）；放射科阅片眼动三角 **`MIMIC-Eye`** + **`REFLACX`**（3,032 例口述转写）+ **`EGD-CXR`**（1,083 例录音+转写+凝视）。")
    lines.append("- **3D 运动学 / 力学 / RGB-D 深度视频**：`WAY-EEG-GAL`（3,936 抓取试次，Figshare 开放）、`Ninapro DB1–DB10`（>180 采集，手套/IMU/力/眼手协调）、`putEMG`（44 人 RGB+深度，**CC BY-NC 4.0**）、`emg2pose`（193 人 / 370 小时 / 25,253 HDF5 / 26 相机动捕，**CC-BY-NC-SA-4.0**）。")
    lines.append("- **临床分期/事件标注与五大开源评测框架**：`CinC 2018`（1,983 PSG，994 训练唤醒标注，266.6 GB，ODC-By）、`CAP`（108 PSG，CAP A1–A3 微结构，40.1 GB，ODC-By）、`TUH NEDC`（2026-01 起 rsync+ssh，**不再随库分发报告**）；评测框架严格与数据集区分（不计入患者数）：`MOABB v1.7.2`（BSD-3）、`Braindecode v2.1.0`（BSD-3）、`TorchEEG v1.1.3`（MIT，`tczhangzhi/torcheeg`）、`EEG-FM-Bench`（Apache-2.0，14 精选数据集，arXiv:2508.17742）与新发现 **`EEG-FM-Compass`**（MIT，arXiv:2601.17883）。")
    lines.append("")

    # Section 4: Access & Join Key Practical Guide
    lines.append("## 4. 获取门槛对比与跨表主键拼接实操指南")
    lines.append("")
    lines.append("| 生态体系 | 核心主键 (`join_key_mechanism`) | 跨表拼接与防泄漏要点 | 准入组合 |")
    lines.append("|---|---|---|---|")
    lines.append("| **MIMIC-IV 全家桶**（Clinical / ED / Note / ECG / Glucose / ICD / CXR / Symile / Eye） | `subject_id` + `hadm_id` + `stay_id` + `study_id` + `dicom_id` | 必须**按 `subject_id` 患者级切分**；`MIMIC-IV` 时间戳已平移脱敏，跨表时间对齐仅在同 `subject_id` 内有效；血糖-ECG 需警惕胰岛素/葡萄糖混杂标记（`insulin_active`）。 | ECG/WDB 开放；Clinical/ED/Note/CXR/Glucose/ICD/Symile/EGD 须 CITI DUA；`MIMIC-Eye`/`REFLACX` 为 Restricted 1.5.0 |")
    lines.append("| **VitalDB** | `caseid` (00001–06388) / `subjectid` | 同 `subjectid` 可能有多例手术 `caseid`，切分按 `subjectid`！`gluc` 等化验为围术期 EMR 时间序列。 | 全部 `open_direct`（CC BY 4.0） |")
    lines.append("| **MC-MED** | `visit`/CSN ID + `patient_id` | 含官方按时间切分（`split_chrono_*.csv`）与随机切分（`split_random_*.csv`），优先推荐时间切分防分布泄漏！ | `credentialed_dua`（CITI） |")
    lines.append("| **NSRR 八大队列** | `nsrrid`（及 CFS 家族 ID） | **`CFS` 必须按家族切分**防亲缘泄漏；各队列共病字段请优先查 GitHub `nsrr/<slug>-data-dictionary` 与 `nsrr_*` 协调变量。 | `credentialed_dua`（NSRR 申请；CFS/NCHSDB 非商用） |")
    lines.append("| **OpenNeuro / BIDS（含 HBN/MOUS/LEMON）** | `sub-*` / `ses-*` + `events.tsv` | BIDS 目录内天然对齐，但跨释放（如 HBN R1–R11）需核对被试去重与 `CC BY-NC-SA` 商用豁免清单。 | 影像/EEG 多为 `open_direct`；HBN 表型须 DUA |")
    lines.append("")

    # Section 5: Complete 60-Row Clickable Master Table
    lines.append(f"## 5. 完整可点击总表（全部 `{len(rows)}` 条核验记录）")
    lines.append("")
    lines.append("| # | `dataset_id` | 名称（含一手链接） | `primary_modality` | 版本/快照 | 被试 / 记录 | `access_tier` | 许可 (`license`) | `has_diagnostic_text` | 伴随类型 (`companion_file_types`) | 主键机制 |")
    lines.append("|---:|---|---|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(rows, 1):
        subj = "null" if r["n_subjects"] is None else f"{r['n_subjects']:,}"
        recn = "null" if r["n_recordings"] is None else f"{r['n_recordings']:,}"
        nm_link = f"[{esc(r['name'])}]({r['primary_url']})"
        lines.append(
            f"| {i} | `{r['dataset_id']}` | {nm_link} | `{r['primary_modality']}` | {esc(r['version_or_snapshot'])} | {subj} / {recn} | `{r['access_tier']}` | {esc(r['license'])} | `{str(r['has_diagnostic_text']).lower()}` | {esc(', '.join(r['companion_file_types']))} | {esc(r['join_key_mechanism'])} |"
        )
    lines.append("")
    lines.append("---")
    lines.append(f"*数据产物：[`companion_ehr_datasets.jsonl`](companion_ehr_datasets.jsonl) · [`companion_ehr_datasets.tsv`](companion_ehr_datasets.tsv) · 缓存与哈希清单：[`_cache/_cache_manifest.json`](_cache/_cache_manifest.json) · 校验脚本：[`audit_companion_ehr.py`](audit_companion_ehr.py) · 核验时间：`{VERIFIED_UTC}`*")
    lines.append("")
    return "\n".join(lines)


def run_negative_controls(
    base_rows: list[dict[str, Any]],
    base_manifest: dict[str, dict[str, str]],
    master_ids: set[str],
) -> tuple[int, int]:
    """Run 16 hostile negative controls proving validator rejects every defect."""
    def expect_fail(name: str, fn) -> bool:
        try:
            errs = fn()
        except Exception as exc:
            print(f"  [NEG PASS - exc] {name}: {exc}")
            return True
        if errs:
            print(f"  [NEG PASS] {name} -> rejected ({errs[0][:95]})")
            return True
        print(f"  [NEG FAIL!] {name} -> FALSE GREEN!")
        return False

    sample = copy.deepcopy(base_rows[:3])
    passed = 0
    tests = []

    def nc_missing_field():
        r = copy.deepcopy(sample); del r[0]["join_key_mechanism"]
        return validate_records(r, base_manifest, master_ids)

    def nc_extra_field():
        r = copy.deepcopy(sample); r[0]["hallucinated_col"] = "oops"
        return validate_records(r, base_manifest, master_ids)

    def nc_nan_subjects():
        r = copy.deepcopy(sample); r[0]["n_subjects"] = float("nan")
        return validate_records(r, base_manifest, master_ids)

    def nc_inf_storage():
        r = copy.deepcopy(sample); r[0]["storage_gb_declared"] = float("inf")
        return validate_records(r, base_manifest, master_ids)

    def nc_null_license():
        r = copy.deepcopy(sample); r[0]["license"] = None
        return validate_records(r, base_manifest, master_ids)

    def nc_fake_l4():
        r = copy.deepcopy(sample); r[0]["sync_evidence_level"] = "L4_waveform_verified_sync"
        return validate_records(r, base_manifest, master_ids)

    def nc_bad_primary_mod():
        r = copy.deepcopy(sample); r[0]["primary_modality"] = "EEG"
        return validate_records(r, base_manifest, master_ids)

    def nc_bad_companion_vocab():
        r = copy.deepcopy(sample); r[0]["companion_file_types"] = ["fake_made_up_type"]
        return validate_records(r, base_manifest, master_ids)

    def nc_bad_linked_master_id():
        r = copy.deepcopy(sample); r[0]["linked_signal_dataset_ids"] = ["nonexistent_master_id_999"]
        return validate_records(r, base_manifest, master_ids)

    def nc_fabricated_excerpt():
        r = copy.deepcopy(sample); r[0]["evidence_excerpt"] = "THIS FABRICATED QUOTE DOES NOT EXIST IN ANY CACHE FILE 999999"
        return validate_records(r, base_manifest, master_ids)

    def nc_bad_access_tier():
        r = copy.deepcopy(sample); r[0]["access_tier"] = "free_for_all"
        return validate_records(r, base_manifest, master_ids)

    def nc_non_utc_ts():
        r = copy.deepcopy(sample); r[0]["verified_utc"] = "2026-12-22T10:00:00+08:00"
        return validate_records(r, base_manifest, master_ids)

    def nc_multimodal_mismatch():
        r = copy.deepcopy(sample); r[0]["modalities_present"] = ["EHR"]; r[0]["is_multimodal"] = True
        return validate_records(r, base_manifest, master_ids)

    def nc_bom():
        with tempfile.TemporaryDirectory() as td:
            fp = pathlib.Path(td) / "bom.txt"
            fp.write_bytes(b"\xef\xbb\xbfhello")
            return check_no_bom_utf8(fp)

    def nc_md_tampered_total():
        with tempfile.TemporaryDirectory() as td:
            md_txt = MD_PATH.read_text(encoding="utf-8")
            bad = re.sub(r"记录总数\*\*：`\d+`", "记录总数**：`999`", md_txt, count=1)
            fp = pathlib.Path(td) / "bad.md"
            fp.write_text(bad, encoding="utf-8")
            return validate_markdown_parity(fp, base_rows)

    def nc_md_broken_link():
        with tempfile.TemporaryDirectory() as td:
            fp = pathlib.Path(td) / "link.md"
            fp.write_text(MD_PATH.read_text(encoding="utf-8") + "\n[bad](does_not_exist_12345.md)\n", encoding="utf-8")
            errs = validate_markdown_parity(fp, base_rows)
            return [e for e in errs if "does_not_exist_12345.md" in e]

    def nc_tsv_drift():
        with tempfile.TemporaryDirectory() as td:
            t_bad = pathlib.Path(td) / "bad.tsv"
            t_txt = TSV_PATH.read_text(encoding="utf-8").replace("PhysioNet", "TAMPERED_REPO", 1)
            t_bad.write_text(t_txt, encoding="utf-8")
            return validate_jsonl_tsv_parity(JSONL_PATH, t_bad)

    tests = [
        ("missing_required_field", nc_missing_field),
        ("extra_unknown_field", nc_extra_field),
        ("nan_n_subjects", nc_nan_subjects),
        ("inf_storage_gb", nc_inf_storage),
        ("null_license", nc_null_license),
        ("fake_L4_waveform_verified_sync", nc_fake_l4),
        ("invalid_primary_modality", nc_bad_primary_mod),
        ("invalid_companion_file_type", nc_bad_companion_vocab),
        ("unknown_linked_master_id", nc_bad_linked_master_id),
        ("fabricated_evidence_excerpt", nc_fabricated_excerpt),
        ("invalid_access_tier", nc_bad_access_tier),
        ("non_utc_timestamp", nc_non_utc_ts),
        ("is_multimodal_inconsistency", nc_multimodal_mismatch),
        ("utf8_bom_detected", nc_bom),
        ("md_tampered_total", nc_md_tampered_total),
        ("md_broken_link", nc_md_broken_link),
        ("tsv_drift", nc_tsv_drift),
    ]
    for nm, fn in tests:
        if expect_fail(nm, fn):
            passed += 1
    return passed, len(tests)


def check_all_dir_utf8(root: pathlib.Path) -> list[str]:
    errs: list[str] = []
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".py", ".jsonl", ".tsv", ".md", ".json", ".txt"}:
            errs.extend(check_no_bom_utf8(p))
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true", help="Read-only validation + 16 hostile negative controls")
    args = ap.parse_args()

    master_rows = [json.loads(ln) for ln in MASTER_JSONL.read_text(encoding="utf-8").splitlines() if ln.strip()]
    master_ids = {mr["dataset_id"] for mr in master_rows}
    on_mri_count = sum(
        1 for mr in master_rows
        if mr.get("source_track") == "openneuro-eeg" and "MRI" in mr.get("modalities_present", [])
    )

    if args.self_test:
        print("=== SELF-TEST (strictly read-only on deliverables) ===")
        jrows = [json.loads(ln) for ln in JSONL_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        e_rec = validate_records(jrows, manifest, master_ids)
        e_par = validate_jsonl_tsv_parity(JSONL_PATH, TSV_PATH)
        e_md = validate_markdown_parity(MD_PATH, jrows)
        e_enc = check_all_dir_utf8(ROOT)
        all_errs = e_rec + e_par + e_md + e_enc
        print(f"Positive checks on {len(jrows)} rows: rec_errs={len(e_rec)}, tsv_parity_errs={len(e_par)}, md_errs={len(e_md)}, utf8_bom_errs={len(e_enc)}")
        for e in all_errs[:30]:
            print("  ERR:", e)
        neg_ok, neg_tot = run_negative_controls(jrows, manifest, master_ids)
        print(f"Negative controls: {neg_ok}/{neg_tot} properly rejected.")
        if all_errs or neg_ok != neg_tot:
            print("SELF-TEST FAILED")
            return 1
        print("SELF-TEST PASSED (exit 0)")
        return 0

    # Build, validate in-memory, export, and re-verify from disk!
    pairs = build_records()
    rows = [r for r, _ in pairs]
    manifest: dict[str, dict[str, str]] = {}
    for r, cf_name in pairs:
        fp = CACHE / cf_name
        sha = hashlib.sha256(fp.read_bytes()).hexdigest() if fp.exists() else ""
        manifest[r["dataset_id"]] = {"cache_file": cf_name, "sha256": sha}

    e_rec = validate_records(rows, manifest, master_ids)
    if e_rec:
        print(f"IN-MEMORY VALIDATION FAILED ({len(e_rec)} errors):")
        for e in e_rec:
            print("  ERR:", e)
        return 1

    # Write manifest (UTF-8 no BOM)
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Write JSONL
    JSONL_PATH.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )
    # Write TSV
    with TSV_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS_36, delimiter="\t", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: _to_tsv_cell(r[k]) for k in FIELDS_36})
    # Write Markdown deterministically from validated rows
    MD_PATH.write_text(render_markdown(rows, len(master_rows), len(master_ids), on_mri_count), encoding="utf-8")

    # Re-read & verify from disk!
    disk_rows = [json.loads(ln) for ln in JSONL_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
    e_par = validate_jsonl_tsv_parity(JSONL_PATH, TSV_PATH)
    e_md = validate_markdown_parity(MD_PATH, disk_rows)
    e_enc = check_all_dir_utf8(ROOT)
    total_errs = e_par + e_md + e_enc
    if total_errs:
        print(f"DISK VERIFICATION FAILED ({len(total_errs)} errors):")
        for e in total_errs:
            print("  ERR:", e)
        return 1

    print(f"BUILD & VERIFY PASSED: {len(disk_rows)} records | JSONL={JSONL_PATH.stat().st_size}B | TSV={TSV_PATH.stat().st_size}B | MD={MD_PATH.stat().st_size}B | 0 errors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
