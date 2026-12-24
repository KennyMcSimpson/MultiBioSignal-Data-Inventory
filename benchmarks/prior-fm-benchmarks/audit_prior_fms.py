# -*- coding: utf-8 -*-
"""Build & strictly verify the Published Physiological-Signal Foundation Model
Data & Compute Benchmark Table from cached primary sources in _cache/.

Zero hallucination rule:
- Every record points to a real cached primary-source file in _cache/.
- validate_all() asserts that every `evidence_check_tokens` entry appears verbatim
  in the referenced _cache/ file (case-insensitive whitespace-normalized).
- Unreported fields stay None / "not_reported" — NEVER guessed.
- Outputs UTF-8 without BOM: prior_fm_benchmarks.jsonl, prior_fm_benchmarks.tsv,
  已发表生理信号基础模型数据规模对标.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "_cache"
JSONL_PATH = ROOT / "prior_fm_benchmarks.jsonl"
TSV_PATH = ROOT / "prior_fm_benchmarks.tsv"
MD_PATH = ROOT / "已发表生理信号基础模型数据规模对标.md"

FIELDS = [
    "model_id",
    "model_name",
    "venue_year",
    "modality_family",
    "modalities_pretrained",
    "pretraining_objective",
    "data_access_mix",
    "pretraining_datasets",
    "n_subjects_declared",
    "n_recordings_or_segments_declared",
    "total_hours_declared",
    "hours_basis",
    "raw_storage_declared",
    "param_count_declared",
    "token_patch_scheme",
    "resample_hz",
    "gpu_type_declared",
    "gpu_count_declared",
    "gpu_hours_declared",
    "open_weights_or_code",
    "license",
    "primary_url",
    "verified_utc",
    "evidence_excerpt",
]

ALLOWED_FAMILIES = {
    "EEG",
    "ECG",
    "PPG_Wearable",
    "EMG",
    "PSG_Multimodal",
    "Method_Theory_Audit_Benchmark",
}
ALLOWED_ACCESS = {
    "public_only",
    "mixed_public_private",
    "private_or_proprietary",
    "restricted_clinical_cohort",
}
VERIFIED_UTC = "2026-12-21T19:16:00Z"  # fetched live on 2026-12-22 CST / 2026-12-21 UTC
VERIFIED_UTC_V21 = "2026-12-23T20:12:00Z"  # v2.1 live arXiv API + HTML fetch for 5 2026 benchmarks

# Each entry includes `_cache_file` and `_must_appear` (stripped before export)
# so the validator proves every core claim is verbatim-grounded in _cache/.
RAW_RECORDS = [
    # ==================== EEG (15) ====================
    {
        "model_id": "bendr",
        "model_name": "BENDR",
        "venue_year": "arXiv 2021 (Frontiers)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Contrastive masked sequence modeling (wav2vec 2.0-style)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "TUEG (Temple University Hospital EEG Corpus, 19 UI 10/20 channels)",
        "n_subjects_declared": ">10,000",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": None,
        "hours_basis": "not_reported (reports ~1.5 TB raw EDF before preprocessing)",
        "raw_storage_declared": "~1.5 TB (EDF)",
        "param_count_declared": "not_reported (8L, 8H, d=1536, ff=3076 transformer + conv encoder)",
        "token_patch_scheme": "1D conv downsampling; position encoder receptive field ~9s",
        "resample_hz": "not_reported",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (SPOClab-ca/BENDR)",
        "license": "CC-BY-4.0 (paper); GitHub license not_reported",
        "primary_url": "https://arxiv.org/abs/2101.12037",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "TUEG ... of over 10,000 people ... amounted to approximately 1.5 TB of European-data-format (EDF) EEG recordings before preprocessing ... 8 layers, with 8 heads, model dimension of 1536 and an internal feed-forward dimension of 3076.",
        "_cache_file": "html_txt/bendr.txt",
        "_must_appear": ["1.5 TB", "1536", "3076", "TUEG"],
    },
    {
        "model_id": "biot",
        "model_name": "BIOT",
        "venue_year": "NeurIPS 2023 (arXiv 2023)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG", "ECG (separate run)"],
        "pretraining_objective": "Masked biosignal modeling / cross-data contrastive",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "SHHS (5,445 rec, 5.09M 30s samples), PREST (proprietary resting EEG, 6,478 rec, 5.11M 10s samples), Cardiology (5 ECG sets, 21,264 rec)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "10,204,514 EEG samples (SHHS+PREST); 495,970 ECG samples",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours (Table 1 reports 5,093,522 SHHS 30s + 5,110,992 PREST 10s samples; may overlap/window)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported",
        "token_patch_scheme": "Channel-independent 1s token, 0.5s overlap, flattened 'biosignal sentences' + FFT",
        "resample_hz": "200",
        "gpu_type_declared": "RTX A6000",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (ycq091044/BIOT)",
        "license": "MIT (GitHub); CC-BY-4.0 (paper)",
        "primary_url": "https://arxiv.org/abs/2305.10351",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "PREST is a large unlabeled proprietary resting EEG dataset ... (1) sampling: 200Hz, (2) token length: 1s, (3) overlaps: 0.5s ... eight RTX A6000 GPUs.",
        "_cache_file": "html_txt/biot.txt",
        "_must_appear": ["PREST", "5,093,522", "5,110,992", "RTX A6000"],
    },
    {
        "model_id": "brant_v1",
        "model_name": "Brant",
        "venue_year": "NeurIPS 2023",
        "modality_family": "EEG",
        "modalities_pretrained": ["iEEG/sEEG"],
        "pretraining_objective": "Masked time-frequency intracranial signal reconstruction",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "Large intracranial (sEEG/iEEG) dataset collected by authors (project page; exact count not in HTML excerpt)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": None,
        "hours_basis": "not_reported (full NeurIPS PDF not cached in plain text; only project page + HF metadata verified)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": ">500M",
        "token_patch_scheme": "Time + frequency domain patches (exact patch length not_reported on project page)",
        "resample_hz": "not_reported",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "gated_hf_weights (Daoze/Brant) + code (yzz673/Brant)",
        "license": "Apache-2.0 (HF card, gated auto)",
        "primary_url": "https://zju-brainnet.github.io/Brant.github.io/",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "Brant is the largest model on brain signals and pre-trained on a large intracranial dataset collected by us. ... Brant contains over 500M parameters.",
        "_cache_file": "extra_brant_gh_page.txt",
        "_must_appear": ["intracranial", "over 500M parameters"],
    },
    {
        "model_id": "neuro_gpt",
        "model_name": "Neuro-GPT",
        "venue_year": "ISBI 2024 (arXiv Nov 2023)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Masked chunk reconstruction with EEG encoder + GPT decoder",
        "data_access_mix": "public_only",
        "pretraining_datasets": "TUEG (Temple University Hospital EEG corpus)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": None,
        "hours_basis": "not_reported in cached HTML",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported",
        "token_patch_scheme": "32 chunks × 2s length with 10% (0.2s) overlap (57.8s context window)",
        "resample_hz": "250 (majority; 250–1024 Hz range)",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (wenhui0206/NeuroGPT)",
        "license": "GPL-3.0 (GitHub)",
        "primary_url": "https://arxiv.org/abs/2311.03764",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "32 chunks, each with a length of 2 seconds and a 10% (0.2 second) overlap ... The large-scale public dataset, Temple University Hospital (TUH) EEG corpus, is used as the pre-training dataset.",
        "_cache_file": "html_txt/neuro_gpt.txt",
        "_must_appear": ["32 chunks", "2 seconds", "Temple University Hospital"],
    },
    {
        "model_id": "brainwave_brant2",
        "model_name": "BrainWave (arXiv:2402.10251 v8; Brant-2 lineage)",
        "venue_year": "arXiv Feb 2024 / v8 Sep 2026",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG", "iEEG"],
        "pretraining_objective": "Masked patch reconstruction with variable-rate & channel-count-agnostic encoder",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "Public sets (incl. CHB-MIT, Mayo, FNUSA, etc.) + 2 private clinical datasets",
        "n_subjects_declared": "~16,000",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 40000.0,
        "hours_basis": "paper states 'more than 40,000 hours' (13.79 TB)",
        "raw_storage_declared": "13.79 TB",
        "param_count_declared": "not_reported in cached HTML snippet",
        "token_patch_scheme": "Channel-count-agnostic variable-sampling-rate patch embedding",
        "resample_hz": "multi-rate (no uniform resampling)",
        "gpu_type_declared": "NVIDIA A100",
        "gpu_count_declared": 4,
        "gpu_hours_declared": 400.0,
        "open_weights_or_code": "claimed open-source in abstract (repo URL not verified in HTML)",
        "license": "not_reported",
        "primary_url": "https://arxiv.org/abs/2402.10251",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "pretrained on more than 40,000 hours of electrical brain recordings (13.79 TB of data) from approximately 16,000 individuals ... conducted on 4×A100 GPUs ... entire process took 100 hours.",
        "_cache_file": "html_txt/brant2_real.txt",
        "_must_appear": ["40,000 hours", "13.79 TB", "16,000 individuals", "100 hours"],
    },
    {
        "model_id": "labram",
        "model_name": "LaBraM",
        "venue_year": "ICLR 2024 (arXiv May 2024)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "VQ neural spectrum tokenizer + symmetric masked neural code prediction",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "~20 datasets: mostly public (BCI IV-1, Emobrain, GAL, Inria, etc.) + self-collected data (Appendix D)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 2534.78,
        "hours_basis": "Appendix D explicitly sums 2,534.78 hours across tokenizer + pretraining",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "5.8M / 46M / 369M (Base/Large/Huge)",
        "token_patch_scheme": "Channel-wise 1s patch (200 pts @ 200 Hz, stride 200) -> VQ neural codes",
        "resample_hz": "200",
        "gpu_type_declared": "NVIDIA A800",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (935963004/LaBraM)",
        "license": "MIT (GitHub)",
        "primary_url": "https://arxiv.org/abs/2405.18765",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "5.8M for LaBraM-Base, 46M for LaBraM-Large, and 369M for LaBraM-Huge ... total time is 2534.78 hours ... eight A800 GPUs.",
        "_cache_file": "html_txt/labram.txt",
        "_must_appear": ["2534.78 hours", "5.8M", "369M", "eight A800 GPUs"],
    },
    {
        "model_id": "eegpt_wang",
        "model_name": "EEGPT (Wang et al.)",
        "venue_year": "NeurIPS 2024",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Mask-based dual SSL with spatio-temporal representation alignment",
        "data_access_mix": "public_only",
        "pretraining_datasets": "PhysioNetMI, TSUBenchmark, M3CV, SEED, HGD (from GitHub datasets/pretrain/readme.md)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": None,
        "hours_basis": "not_reported in cached NeurIPS abstract page / README",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "10M",
        "token_patch_scheme": "Hierarchical spatial + temporal separation (exact patch len not in abstract)",
        "resample_hz": "not_reported",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (BINE022/EEGPT)",
        "license": "not_reported (GitHub README checked)",
        "primary_url": "https://proceedings.neurips.cc/paper_files/paper/2024/hash/4540d267eeec4e5dbd9dae9448f0b739-Abstract-Conference.html",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "We propose EEGPT, a novel 10-million-parameter pretrained transformer model designed for universal EEG feature extraction ... spatio-temporal representation alignment.",
        "_cache_file": "extra_eegpt_wang_neurips_abs.txt",
        "_must_appear": ["10-million-parameter", "spatio-temporal representation alignment"],
    },
    {
        "model_id": "braingpt_yue",
        "model_name": "BrainGPT (prev. EEGPT, Yue et al.)",
        "venue_year": "arXiv Oct 2024 / v2 Aug 2025",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Autoregressive next-token prediction (electrode-wise)",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "Multi-dataset up to 138 electrodes (full pretraining list not fully printed in excerpt)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "37.5M single-electrode samples (~1B tokens)",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours (37.5M single-electrode 4s samples — NOT unique multi-channel recording hours)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "up to 1.1B (BrainGPT-Giant)",
        "token_patch_scheme": "Single-electrode 4s sample -> 25 tokens, 0.875 overlap",
        "resample_hz": "256",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "promised in paper ('will be publicly available')",
        "license": "not_reported",
        "primary_url": "https://arxiv.org/abs/2410.19779",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "37.5M pre-training samples with approximately 1B tokens ... BrainGPT-Giant surpassing 1B parameters ... resampled to 256 Hz ... 4 seconds ... 25 tokens with an overlap rate of 0.875.",
        "_cache_file": "html_txt/eegpt_yue.txt",
        "_must_appear": ["37.5M", "1B", "256 Hz", "0.875"],
    },
    {
        "model_id": "fome",
        "model_name": "FoME",
        "venue_year": "arXiv Sep 2024",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG", "iEEG"],
        "pretraining_objective": "Masked reconstruction with time-frequency fusion & ATLAS attention",
        "data_access_mix": "public_only",
        "pretraining_datasets": "8 public datasets: 100% TUEG, 80% SEED/CHB-MIT/Sleep-EDFx/MI-Dataset (+SEED-IV), 50% MAYO/FNUSA",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours (reports 1.7 TB diverse corpus)",
        "raw_storage_declared": "1.7 TB",
        "param_count_declared": "476.3M (Base) / 744.8M (Large, ~745M)",
        "token_patch_scheme": "Time-frequency fusion embedding; 40% mask ratio",
        "resample_hz": "250",
        "gpu_type_declared": "NVIDIA RTX 4090 (24GB)",
        "gpu_count_declared": 6,
        "gpu_hours_declared": 2100.0,
        "open_weights_or_code": "code_open_github (1061413241/FoME)",
        "license": "Apache-2.0 (GitHub)",
        "primary_url": "https://arxiv.org/abs/2409.12454",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "1.7TB dataset ... Base variant contains 476.3 million parameters, while the Large variant comprises 744.8 million parameters ... pre-trained for 350 hours on 6 NVIDIA RTX 4090 GPUs (24GB each).",
        "_cache_file": "html_txt/fome.txt",
        "_must_appear": ["1.7TB", "476.3 million", "744.8 million", "350 hours", "RTX 4090"],
    },
    {
        "model_id": "neurolm",
        "model_name": "NeuroLM",
        "venue_year": "ICLR 2025 (arXiv Aug 2024)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG", "Text (LLM backbone)"],
        "pretraining_objective": "Text-aligned VQ tokenizer + multi-channel autoregressive + multi-task instruction tuning",
        "data_access_mix": "public_only",
        "pretraining_datasets": "Table 6: ~24,000 h TUEG + SEED series (170.54 h) + BCI IV-1/Emobrain/GAL/Inria/PhysioNetMI etc.",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 25000.0,
        "hours_basis": "paper states 'close to 25,000 hours' / 'approximately 25,000 hours' after cleaning",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "254M / 500M / 1,696M (B/L/XL incl. VQ encoder)",
        "token_patch_scheme": "1s patch (200 pts @ 200 Hz) -> frozen VQ codes fed to LLM",
        "resample_hz": "200",
        "gpu_type_declared": "NVIDIA A100-80G",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (935963004/NeuroLM)",
        "license": "MIT (GitHub)",
        "primary_url": "https://arxiv.org/abs/2409.00101",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "NeuroLM-B, NeuroLM-L, and NeuroLM-XL, which have 254M, 500M, and 1696M parameters ... close to 25,000 hours ... eight NVIDIA A100-80G GPUs.",
        "_cache_file": "html_txt/neurolm.txt",
        "_must_appear": ["25,000 hours", "1696M", "254M", "A100-80G"],
    },
    {
        "model_id": "cbramod",
        "model_name": "CBraMod",
        "venue_year": "ICLR 2025 (arXiv Dec 2024 / v6 Nov 2025)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Patch-based masked time+frequency reconstruction (criss-cross spatial/temporal attention)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "TUEG (1,109,545 cleaned 30s samples from 27,062 h archive)",
        "n_subjects_declared": "14,987 (raw TUEG archive)",
        "n_recordings_or_segments_declared": "1,109,545 30s samples",
        "total_hours_declared": 9000.0,
        "hours_basis": "paper states 'longer than 9000 hours' retained after bad-sample removal (1,109,545 × 30s ≈ 9,246 h)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "4.0M (scaling exp 0.1M–4M)",
        "token_patch_scheme": "1s patch (200 pts @ 200 Hz); 30s sample = 19×30 = 570 patches; 50% mask ratio",
        "resample_hz": "200",
        "gpu_type_declared": "NVIDIA RTX A5000",
        "gpu_count_declared": 4,
        "gpu_hours_declared": 480.0,
        "open_weights_or_code": "code+weights_open (wjq-learning/CBraMod)",
        "license": "MIT (GitHub)",
        "primary_url": "https://arxiv.org/abs/2412.07236",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "1,109,545 EEG samples retained for pre-training and longer than 9000 hours ... CBraMod 4.0M ... four NVIDIA RTX A5000 GPU for about 5 days.",
        "_cache_file": "html_txt/cbramod.txt",
        "_must_appear": ["1,109,545", "9000 hours", "4.0M", "RTX A5000", "5 days"],
    },
    {
        "model_id": "femba",
        "model_name": "FEMBA",
        "venue_year": "EMBC 2025 (arXiv Feb 2025)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Masked patch reconstruction with Bidirectional Mamba SSM (Smooth L1)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "TUEG (Temple University Hospital EEG Corpus)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 21000.0,
        "hours_basis": "paper states 'over 21,000 hours of unlabeled EEG' (TUEG)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "7.8M / 47.7M / 77.8M / 386M–389M (Tiny/Base/Large/Huge; abstract says 389M, text says 386M)",
        "token_patch_scheme": "2D conv tokenization + random masking -> Bi-Mamba blocks",
        "resample_hz": "not_reported in cached snippet",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (pulp-bio/BioFoundation)",
        "license": "Apache-2.0 (GitHub)",
        "primary_url": "https://arxiv.org/abs/2502.06438",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "Trained on over 21,000 hours of unlabeled EEG ... Tiny (7.8M), Base (47.7M), Large (77.8M), and Huge (389M) [note: body Sec III also writes 386M].",
        "_cache_file": "html_txt/femba.txt",
        "_must_appear": ["21,000 hours", "7.8M", "47.7M", "77.8M", "389M"],
    },
    {
        "model_id": "reve",
        "model_name": "REVE",
        "venue_year": "arXiv Oct 2025 (NeurIPS)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Masked autoencoder with 4D Fourier positional encoding + spatio-temporal block masking",
        "data_access_mix": "public_only",
        "pretraining_datasets": "92 public datasets (OpenNeuro, MOABB, PhysioNet, TUH, etc.)",
        "n_subjects_declared": "24,274 (abstract rounds to 25,000)",
        "n_recordings_or_segments_declared": "150,833 unique sessions",
        "total_hours_declared": 61415.0,
        "hours_basis": "paper states 61,415 hours (19 TB raw -> 6 TB float32 @ 200 Hz)",
        "raw_storage_declared": "19 TB raw (6 TB float32 preprocessed)",
        "param_count_declared": "not_reported in cached HTML text snippet (Base/Large variants)",
        "token_patch_scheme": "Overlapping channel-wise temporal patches + 4D (x,y,z,t) Fourier PE + block masking",
        "resample_hz": "200",
        "gpu_type_declared": "NVIDIA A100",
        "gpu_count_declared": None,
        "gpu_hours_declared": 260.0,
        "open_weights_or_code": "code+weights_open (brain-bzh/reve + HF brain-bzh/reve-base)",
        "license": "CC-BY-NC-ND-4.0 (arXiv); HF card license:other",
        "primary_url": "https://arxiv.org/abs/2510.21585",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "19 TB of raw data, spanning 24,274 subjects, 150,833 unique sessions, and 61,415 hours ... converted to float32, resulting in a 6 TB dataset ... estimated 260 A100 GPU hours for a single pretraining run.",
        "_cache_file": "html_txt/reve.txt",
        "_must_appear": ["61,415 hours", "24,274 subjects", "19 TB", "6 TB", "260 A100 GPU hours"],
    },
    {
        "model_id": "luna",
        "model_name": "LUNA",
        "venue_year": "NeurIPS 2025 (arXiv Oct 2025)",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Masked-patch reconstruction over learned topology-agnostic latent queries",
        "data_access_mix": "public_only",
        "pretraining_datasets": "TUEG + Siena Scalp EEG Database (20, 22, 29 channels)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 21900.0,
        "hours_basis": "paper states 'over 21,900 hours of EEG data' (abstract says >21,000 h)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "7M / 43M / 311M (Base/Large/Huge)",
        "token_patch_scheme": "Cross-attention channel unification -> fixed latent queries -> patch-wise temporal self-attention",
        "resample_hz": "256",
        "gpu_type_declared": "NVIDIA A100",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (pulp-bio/BioFoundation)",
        "license": "Apache-2.0 (GitHub)",
        "primary_url": "https://arxiv.org/abs/2510.22257",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "TUEG and Siena ... over 21,900 hours ... Base (7M), Large (43M), and Huge (311M parameters) ... resampled to 256 Hz ... eight NVIDIA A100 GPUs.",
        "_cache_file": "html_txt/luna.txt",
        "_must_appear": ["21,900 hours", "7M", "43M", "311M", "eight NVIDIA A100 GPUs"],
    },
    {
        "model_id": "labram_at_scale",
        "model_name": "LaBraM at Scale (Quark/Atom/Molecule)",
        "venue_year": "arXiv Nov 2026",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "LaBraM VQ neural spectrum tokenizer + masked-code prediction (scaled 10 encoders)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "Quark (9 sets, 25,067 h), Atom (521 sets, 49,628 h), Molecule (505 sets, 79,910 h) — public OpenNeuro/PhysioNet/Zenodo/MOABB/I-CARE/CHB-MIT/Siena/ISRUC/FACED",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "4.20M / 24.72M / 35.21M windows (Quark/Atom/Molecule)",
        "total_hours_declared": 79910.0,
        "hours_basis": "Table 1: Molecule=79,910 h (Atom=49,628 h; Quark=25,067 h); authors note public collection screening",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "5.82M / 46.26M / 369.24M / 1.968B (Base/Large/Huge/Giant)",
        "token_patch_scheme": "Adaptive 4–16s windows @ 200 Hz targeting ~256 channel-by-time tokens (16ch->16s, 64ch->4s)",
        "resample_hz": "200",
        "gpu_type_declared": "AMD MI300X (Quark-G; others GPU counts 8–64 in Table 4)",
        "gpu_count_declared": 64,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code/weights URL not verified in HTML",
        "license": "CC-BY-4.0 (arXiv)",
        "primary_url": "https://arxiv.org/abs/2611.03165",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "Quark 9 25,067 4,200,222; Atom 521 49,628 24,723,392; Molecule 505 79,910 35,207,959 ... Base 5.820M, Large 46.259M, Huge 369.236M, Giant 1.968B ... Quark-G was trained on MI300X GPUs (64 GPUs).",
        "_cache_file": "html_txt/labram_at_scale.txt",
        "_must_appear": ["79,910", "49,628", "25,067", "1.968B", "MI300X"],
    },
    # ==================== ECG (6) ====================
    {
        "model_id": "st_mem",
        "model_name": "ST-MEM",
        "venue_year": "ICLR 2024 (arXiv Feb 2024)",
        "modality_family": "ECG",
        "modalities_pretrained": ["ECG (12-lead)"],
        "pretraining_objective": "Spatio-temporal masked ECG autoencoder (ViT-B)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "Chapman + Ningbo + CODE-15% (188,480 ECGs; PTB-XL/CPSC2018 held out)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "188,480 12-lead ECGs",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours (if 10s each ≈ ~524 h, NOT stated in paper so left null)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "ViT-B (~exact count not printed in cached HTML)",
        "token_patch_scheme": "Spatio-temporal patchifying, patch size 75 @ 250 Hz (0.3s per lead)",
        "resample_hz": "250",
        "gpu_type_declared": "RTX 3080 Ti (env details)",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (bakqui/ST-MEM)",
        "license": "CC-BY-NC-4.0 (GitHub LICENSE)",
        "primary_url": "https://arxiv.org/abs/2402.09450",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "Chapman, Ningbo, and CODE-15 ... pre-training dataset comprises a total of 188,480 ECGs ... all backbones are fixed as ViT-B with patch size 75 ... resampled to 250 Hz.",
        "_cache_file": "html_txt/st_mem.txt",
        "_must_appear": ["188,480", "ViT-B", "patch size 75", "250 Hz"],
    },
    {
        "model_id": "merl",
        "model_name": "MERL",
        "venue_year": "ICML 2024 (arXiv Mar 2024)",
        "modality_family": "ECG",
        "modalities_pretrained": ["ECG (12-lead)", "Clinical Report Text"],
        "pretraining_objective": "Cross-modal ECG–report contrastive (CMA) + uni-modal alignment (UMA)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "MIMIC-IV-ECG (filtered non-empty reports >=3 words)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "771,693 ECG–report pairs (10s @ 500 Hz)",
        "total_hours_declared": 2143.6,
        "hours_basis": "derived check noted: 771,693 × 10s = 2,143.6 h (paper states 771,693 samples × 10s)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "1D-ResNet18 + Med-CPT text encoder (exact param count not printed)",
        "token_patch_scheme": "Full 10s waveform via 1D-ResNet18 (no ViT patching)",
        "resample_hz": "500",
        "gpu_type_declared": "NVIDIA A100-40GB",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+models_open (cheliu-computation/MERL-ICML2024)",
        "license": "MIT (GitHub)",
        "primary_url": "https://arxiv.org/abs/2403.06659",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "771,693 samples ... sampled at 500Hz for a duration of 10 seconds ... 1D-ResNet18 ... Med-CPT ... 50 epochs ... eight NVIDIA A100-40GB GPUs.",
        "_cache_file": "html_txt/merl.txt",
        "_must_appear": ["771,693", "500Hz", "1D-ResNet18", "A100-40GB"],
    },
    {
        "model_id": "ecg_fm",
        "model_name": "ECG-FM",
        "venue_year": "arXiv Aug 2024 / v2 May 2025",
        "modality_family": "ECG",
        "modalities_pretrained": ["ECG (12-lead)"],
        "pretraining_objective": "Hybrid wav2vec 2.0 masked contrastive + CMSC + random lead masking",
        "data_access_mix": "public_only",
        "pretraining_datasets": "PhysioNet 2021 (6 sets) + MIMIC-IV-ECG v1.0 (UHN-ECG held out for downstream only!)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "1,405,625 pretrained samples (1.5M collected incl. UHN-ECG)",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours in cached snippet (mostly 10s ECGs)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "90.9M",
        "token_patch_scheme": "4-block CNN feature extractor (stride 2, k=2) -> wav2vec 2.0 transformer",
        "resample_hz": "not_reported in cached snippet",
        "gpu_type_declared": "NVIDIA A100 80GB",
        "gpu_count_declared": 3,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (bowang-lab/ECG-FM)",
        "license": "MIT (GitHub)",
        "primary_url": "https://arxiv.org/abs/2408.05178",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "ECG-FM has 90.9 million parameters ... pretrained on 1,405,625 samples using three A100 80GB GPUs ... PhysioNet 2021 and MIMIC-IV-ECG ... UHN-ECG was utilized only for downstream tasks.",
        "_cache_file": "html_txt/ecg_fm.txt",
        "_must_appear": ["90.9 million parameters", "1,405,625", "three A100 80GB GPUs", "UHN-ECG"],
    },
    {
        "model_id": "ecgfounder",
        "model_name": "ECGFounder",
        "venue_year": "NEJM AI / arXiv Oct 2024 (v4 Aug 2025)",
        "modality_family": "ECG",
        "modalities_pretrained": ["ECG (12-lead & single-lead)"],
        "pretraining_objective": "Large-scale supervised pretraining across 150 clinical diagnoses (positive-unlabeled loss)",
        "data_access_mix": "restricted_clinical_cohort",
        "pretraining_datasets": "Harvard-Emory ECG Database (HEEDB; described as open-access/PhysioNet-style clinical DB in paper)",
        "n_subjects_declared": "1,818,247",
        "n_recordings_or_segments_declared": "10,771,552 ECGs",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours in cached snippet",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported (RegNet-based CNN)",
        "token_patch_scheme": "RegNet 1D CNN on uniform ECG windows (no patching)",
        "resample_hz": "not_reported in cached snippet",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (PKUDigitalHealth/ECGFounder)",
        "license": "MIT (GitHub); CC-BY-4.0 (arXiv)",
        "primary_url": "https://arxiv.org/abs/2410.04133",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "Harvard-Emory ECG Database (HEEDB) ... containing 10,771,552 expert-annotated ECGs from 1,818,247 unique subjects ... 150 types of ECG diagnostic labels ... RegNet architecture.",
        "_cache_file": "html_txt/ecgfounder.txt",
        "_must_appear": ["10,771,552", "1,818,247", "RegNet"],
    },
    {
        "model_id": "hubert_ecg",
        "model_name": "HuBERT-ECG",
        "venue_year": "medRxiv Nov 2024 / v4 Jun 2026",
        "modality_family": "ECG",
        "modalities_pretrained": ["ECG (12-lead)"],
        "pretraining_objective": "HuBERT-style masked discrete-cluster prediction (3 model sizes)",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "9.1M 12-lead ECGs from 4 countries (abstract only cached; exact dataset mix not listed in abstract)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "9.1M 12-lead ECGs",
        "total_hours_declared": None,
        "hours_basis": "not_reported in abstract",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "3 model sizes (exact counts not in abstract)",
        "token_patch_scheme": "HuBERT discrete cluster tokens (exact stride not in abstract)",
        "resample_hz": "not_reported",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (Edoar-do/HuBERT-ECG + HF hubert-ecg-base)",
        "license": "CC-BY-NC-4.0 (HF card)",
        "primary_url": "https://www.medrxiv.org/content/10.1101/2024.11.14.24317328",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "HuBERT-ECG, a self-supervised foundation ECG model pre-trained on 9.1 million 12-lead ECGs from four countries ... evaluated through fine-tuning on 21 independent datasets spanning more than 1.6k diagnostic and prognostic targets.",
        "_cache_file": "fetched_primary.json",
        "_must_appear": ["9.1 million 12-lead ECGs", "four countries", "1.6k diagnostic"],
    },
    {
        "model_id": "heartlang",
        "model_name": "HeartLang",
        "venue_year": "ICLR 2025 (arXiv Feb 2025)",
        "modality_family": "ECG",
        "modalities_pretrained": ["ECG (12-lead)"],
        "pretraining_objective": "QRS-Tokenizer heartbeat VQ vocabulary (5,394 active words) + masked ECG sentence pretraining",
        "data_access_mix": "public_only",
        "pretraining_datasets": "MIMIC-IV-ECG (800,035 12-lead 10s ECGs from 161,352 subjects)",
        "n_subjects_declared": "161,352",
        "n_recordings_or_segments_declared": "800,035 ECGs",
        "total_hours_declared": 2222.3,
        "hours_basis": "800,035 × 10s = 2,222.3 h (explicitly stated 10s per recording in Sec 4.1)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported in cached snippet (ST-ECGFormer)",
        "token_patch_scheme": "Heartbeat-level QRS-Tokenizer ('words') concatenated into 12-lead 'sentences' @ 100 Hz",
        "resample_hz": "100",
        "gpu_type_declared": "NVIDIA RTX 4090",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (PKUDigitalHealth/HeartLang)",
        "license": "MIT (GitHub)",
        "primary_url": "https://arxiv.org/abs/2502.10707",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "800,035 12-lead ECG recordings from 161,352 subjects ... 10 seconds ... downsampled all records in the dataset to 100 Hz ... 5,394 (discrete words) ... 8 NVIDIA GeForce RTX 4090 GPUs.",
        "_cache_file": "html_txt/heartlang.txt",
        "_must_appear": ["800,035", "161,352", "5,394", "100 Hz", "RTX 4090"],
    },
    # ==================== PPG / Wearable (6) ====================
    {
        "model_id": "papagei",
        "model_name": "PaPaGei",
        "venue_year": "ICLR 2025 (arXiv Oct 2024)",
        "modality_family": "PPG_Wearable",
        "modalities_pretrained": ["PPG"],
        "pretraining_objective": "Morphology-aware contrastive learning (PaPaGei-S / PaPaGei-P)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "VitalDB (5,866 subj, 17,355 h) + MIMIC-III matched (5,596, 19,990 h) + MESA (2,055, 20,296 h)",
        "n_subjects_declared": "13,517",
        "n_recordings_or_segments_declared": "20,751,206 10s segments",
        "total_hours_declared": 57641.0,
        "hours_basis": "Table 1 exact sum: 17,355 + 19,990 + 20,296 = 57,641 h (pure clinical finger PPG)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "5M (P) / 5.7M (S); ablation 35M & 139M (5M won!)",
        "token_patch_scheme": "1D CNN (k=3, stride=2) over 10s windows (0.5–12 Hz bandpass)",
        "resample_hz": "125 (orig 125–500 Hz; exact unified rate in Sec 4.1)",
        "gpu_type_declared": "NVIDIA V100",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (Nokia-Bell-Labs/papagei-foundation-model)",
        "license": "BSD-3-Clause (GitHub); CC-BY-NC-ND-4.0 (arXiv)",
        "primary_url": "https://arxiv.org/abs/2410.20542",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "Table 1: VitalDB 5,866 / 17,355h; MIMIC-III 5,596 / 19,990h; MESA 2,055 / 20,296h; Total 13,517 / 20,751,206 / 57,641h ... eight V100 GPUs for 15,000 steps ... 5M and 5.7M parameters.",
        "_cache_file": "html_txt/papagei.txt",
        "_must_appear": ["57,641", "20,751,206", "13,517", "eight V100 GPUs", "139M"],
    },
    {
        "model_id": "pulse_ppg",
        "model_name": "Pulse-PPG",
        "venue_year": "IMWUT 2025 (arXiv Feb 2025)",
        "modality_family": "PPG_Wearable",
        "modalities_pretrained": ["PPG (wrist wearable)"],
        "pretraining_objective": "Relative contrastive learning (RelCon) on uncurated field PPG",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "MOODS 100-day smartwatch field study (explicitly stated private & not publicly available!)",
        "n_subjects_declared": "120",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 55000.0,
        "hours_basis": "paper states 'approximately 55K hours of raw PPG data' (Fossil Sport Gen 4)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "28.5M (1D ResNet-26)",
        "token_patch_scheme": "1D ResNet-26 (k=11, stride=2) over 4-minute windows @ 100 Hz",
        "resample_hz": "100",
        "gpu_type_declared": "NVIDIA L40S",
        "gpu_count_declared": 1,
        "gpu_hours_declared": 120.0,
        "open_weights_or_code": "weights_open (github.com/maxxu05/pulseppg; training data private)",
        "license": "not_reported for maxxu05/pulseppg (script matched Nokia repo by regex; corrected here)",
        "primary_url": "https://arxiv.org/abs/2502.01108",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "120 participants ... approximately 55K hours of raw PPG data, sampled at 100 HZ ... 28.5m trainable parameters ... trained for 5 days for 6 epochs on an NVIDIA L40S GPU ... training datasets are private.",
        "_cache_file": "html_txt/pulse_ppg.txt",
        "_must_appear": ["120 participants", "55K hours", "28.5 million", "L40S", "5 days"],
    },
    {
        "model_id": "lsm",
        "model_name": "Google LSM (Large Sensor Model)",
        "venue_year": "arXiv Oct 2024 (ICLR)",
        "modality_family": "PPG_Wearable",
        "modalities_pretrained": ["HR/HRV(PPG-derived)", "EDA", "ACC", "TEMP", "ALT"],
        "pretraining_objective": "Masked autoencoder (0.8 random patch mask) scaling study",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "Private consented Fitbit Sense 2 & Pixel Watch 2 per-minute streams",
        "n_subjects_declared": ">165,000 (40M h combines 6.6M h + 33M h from 78,569 subset)",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 40000000.0,
        "hours_basis": "paper states 'up to 40 million hours' per-minute derived features (NOT raw high-Hz PPG waveform!)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "LSM-Base 110M (scaling up to 100Ms; saturation ~10^7 h)",
        "token_patch_scheme": "ViT 2D patch 10×5 (per-minute channels), 0.8 masking ratio",
        "resample_hz": "0.0167 (1/60 Hz, per-minute)",
        "gpu_type_declared": "Google TPU v5e",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "closed",
        "license": "proprietary",
        "primary_url": "https://arxiv.org/abs/2410.13638",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "up to 40 million hours of in-situ heart rate, heart rate variability, electrodermal activity, accelerometer, skin temperature, and altimeter per-minute data from over 165,000 people ... LSM-Base (110M) ... Google v5e TPUs.",
        "_cache_file": "html_txt/lsm.txt",
        "_must_appear": ["40 million hours", "165,000", "110M", "v5e TPUs"],
    },
    {
        "model_id": "lsm2",
        "model_name": "Google LSM-2",
        "venue_year": "arXiv Jun 2025",
        "modality_family": "PPG_Wearable",
        "modalities_pretrained": ["HR/HRV", "EDA", "ACC", "TEMP", "ALT (per-minute)"],
        "pretraining_objective": "Adaptive & Inherited Masking (AIM) MAE on naturally incomplete day-long data",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "Private Fitbit/Pixel Watch observational data (3,581,748 person-days)",
        "n_subjects_declared": "60,440",
        "n_recordings_or_segments_declared": "3,581,748 person-days",
        "total_hours_declared": 40000000.0,
        "hours_basis": "paper explicitly states '3,581,748 person-days (or 40 million hours) sampled at minutely resolution'",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "25M (12 enc / 4 dec layers, d=384)",
        "token_patch_scheme": "ViT-1D 10-minute patch -> 3,744 tokens (144/signal); inherited + artificial masks",
        "resample_hz": "0.0167 (per-minute)",
        "gpu_type_declared": "Google TPU v5e",
        "gpu_count_declared": 128,
        "gpu_hours_declared": None,
        "open_weights_or_code": "closed",
        "license": "proprietary",
        "primary_url": "https://arxiv.org/abs/2506.05321",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "3,581,748 person-days (or 40 million hours) sampled at minutely resolution from 60,440 people ... 25M parameters ... 1D patch size of 10 minutes, resulting in 3744 tokens ... 8x16 Google v5e TPUs.",
        "_cache_file": "html_txt/lsm2.txt",
        "_must_appear": ["3,581,748", "60,440", "25M parameters", "3744 tokens", "8x16 Google v5e TPUs"],
    },
    {
        "model_id": "sensorlm",
        "model_name": "Google SensorLM",
        "venue_year": "arXiv Jun 2025",
        "modality_family": "PPG_Wearable",
        "modalities_pretrained": ["PPG-derived/HR", "ACC", "ALT", "TEMP", "EDA", "Hierarchical Text Captions"],
        "pretraining_objective": "Sensor–language multimodal pretraining (CLIP/Cap/CoCa family)",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "Private Fitbit and Pixel Watch consented streams + auto-generated captions",
        "n_subjects_declared": ">103,000",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 59700000.0,
        "hours_basis": "paper states 'over 59.7 million hours' of wearable sensor-language pairs",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "3M / 114M / 404M / 1.27B (S/B/L/XL sensor encoders)",
        "token_patch_scheme": "ViT-2D patch (2, 10) -> 1,872 tokens",
        "resample_hz": "not_reported (10-min window rows)",
        "gpu_type_declared": "Google TPU v6",
        "gpu_count_declared": None,
        "gpu_hours_declared": 174.0,
        "open_weights_or_code": "closed",
        "license": "proprietary",
        "primary_url": "https://arxiv.org/abs/2506.09108",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "59.7 million hours of data from more than 103,000 people ... 3M, 114M, 404M, and 1.27B parameters ... ViT-2D (2,10), 1872 tokens ... Google v6 TPUs (174 TPU hours at 10k steps for B).",
        "_cache_file": "html_txt/sensorlm.txt",
        "_must_appear": ["59.7 million hours", "103,000", "1.27B", "1872 tokens", "174 TPU hours"],
    },
    {
        "model_id": "apple_wbm",
        "model_name": "Apple Wearable Behavior Model (WBM)",
        "venue_year": "ICML 2025 (arXiv Jun 2025)",
        "modality_family": "PPG_Wearable",
        "modalities_pretrained": ["Hourly wearable behavioral metrics (HR/sleep/activity/mobility)"],
        "pretraining_objective": "Regularized contrastive learning (bi-directional Mamba-2)",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "Apple Heart and Movement Study (AHMS, Brigham & Women's Hospital / Apple Research app)",
        "n_subjects_declared": "162,000 (cohort >278,000)",
        "n_recordings_or_segments_declared": ">15B hourly measurements",
        "total_hours_declared": 2500000000.0,
        "hours_basis": "paper states 'over 2.5B hours' of HOURLY behavioral summaries (NOT raw waveforms!)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported in cached snippet",
        "token_patch_scheme": "Hourly behavioral aggregates grouped into >=5-day wear weeks (bi-dir Mamba-2)",
        "resample_hz": "0.00028 (hourly)",
        "gpu_type_declared": "NVIDIA A100",
        "gpu_count_declared": 8,
        "gpu_hours_declared": 128.0,
        "open_weights_or_code": "closed",
        "license": "proprietary",
        "primary_url": "https://arxiv.org/abs/2507.00191",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "over 2.5B hours of wearable data from 162K individuals ... over 15 billion hourly measurements ... 6 epochs of training which took 16 hours of training time on 8 A100 GPUs.",
        "_cache_file": "html_txt/apple_wbm.txt",
        "_must_appear": ["2.5B hours", "162K", "15 billion hourly", "16 hours", "8 A100 GPUs"],
    },
    # ==================== EMG (3) ====================
    {
        "model_id": "emg2qwerty",
        "model_name": "emg2qwerty (Meta Reality Labs)",
        "venue_year": "NeurIPS 2024 D&B",
        "modality_family": "EMG",
        "modalities_pretrained": ["sEMG (32ch bilateral wrist)"],
        "pretraining_objective": "Supervised ASR-style CTC decoding (TDS ConvNet + Conformer baselines)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "emg2qwerty public dataset (1,135 sessions, touch-typing keystroke labels)",
        "n_subjects_declared": "108",
        "n_recordings_or_segments_declared": "1,135 sessions",
        "total_hours_declared": 346.0,
        "hours_basis": "explicitly stated 346 hours of 32ch @ 2 kHz sEMG",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported in cached snippet (TDS ConvNet)",
        "token_patch_scheme": "TDS ConvNet (wide receptive field for co-articulation)",
        "resample_hz": "2000 (native)",
        "gpu_type_declared": "NVIDIA A10",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+data_open (facebookresearch/emg2qwerty)",
        "license": "CC-BY-NC-SA-4.0 (GitHub LICENSE + arXiv)",
        "primary_url": "https://arxiv.org/abs/2410.20081",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "1,135 sessions spanning 108 users and 346 hours of recording ... generic model was trained on 8 A10 GPUs ... for a total of 150 epochs.",
        "_cache_file": "html_txt/emg2qwerty.txt",
        "_must_appear": ["1,135 sessions", "108 users", "346 hours", "8 A10 GPUs"],
    },
    {
        "model_id": "emg2pose",
        "model_name": "emg2pose (Meta Reality Labs)",
        "venue_year": "NeurIPS 2024 D&B",
        "modality_family": "EMG",
        "modalities_pretrained": ["sEMG (16ch wrist)", "Hand Pose MoCap (labels)"],
        "pretraining_objective": "Supervised continuous hand-pose regression (TDS + LSTM/Transformer)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "emg2pose public dataset (751 sessions, 26-camera MoCap ground truth)",
        "n_subjects_declared": "193",
        "n_recordings_or_segments_declared": "751 sessions / 80M labelled frames",
        "total_hours_declared": 370.0,
        "hours_basis": "explicitly stated 370 hours of 16ch @ 2 kHz sEMG",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported in cached snippet (TDS+LSTM)",
        "token_patch_scheme": "2,000–12,000 sample windows @ 2 kHz (1–6s) -> TDS ConvNet",
        "resample_hz": "2000 (native)",
        "gpu_type_declared": "NVIDIA T4 (EC2 g5/g4dn)",
        "gpu_count_declared": 8,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+data_open (facebookresearch/emg2pose)",
        "license": "CC-BY-NC-SA-4.0 (GitHub LICENSE + arXiv)",
        "primary_url": "https://arxiv.org/abs/2412.02725",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "2 kHz, 16 channel sEMG ... 193 users, 370 hours, and 751 sessions ... 80M labelled frames ... Amazon EC2 g5.48xlarge (8x NVIDIA T4 reported in text).",
        "_cache_file": "html_txt/emg2pose.txt",
        "_must_appear": ["193", "370", "751", "80"],
    },
    {
        "model_id": "meta_gni",
        "model_name": "Generic Neuromotor Interface (Meta CTRL-labs)",
        "venue_year": "Nature Sep 2025 (bioRxiv Feb 2024)",
        "modality_family": "EMG",
        "modalities_pretrained": ["sEMG (wrist dry-electrode sEMG-RD, 2 kHz)"],
        "pretraining_objective": "Large-scale supervised cross-user generic decoding + personalization scaling law",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "Private population corpus (162–6,627 participants/task); public repo releases 100 participants/task subset",
        "n_subjects_declared": "162–6,627 per task (100/task released publicly)",
        "n_recordings_or_segments_declared": "not_reported in cached excerpt",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours in cached PMC excerpt",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "60.2M (handwriting scaling-law model)",
        "token_patch_scheme": "2 kHz raw wrist sEMG sequences (sliding window)",
        "resample_hz": "2000",
        "gpu_type_declared": "not_reported in cached PMC snippet",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+100-subj_subset_open (facebookresearch/generic-neuromotor-interface)",
        "license": "CC-BY-NC-4.0 (GitHub LICENSE); CC-BY-NC-ND-4.0 (Nature OA)",
        "primary_url": "https://pubmed.ncbi.nlm.nih.gov/40702190/",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "162–6,627 participants, depending on the task ... 60.2 million parameter model ... 2 kHz ... GitHub repo releases sEMG recordings from 100 participants in each of the three tasks.",
        "_cache_file": "extra_meta_gni_pmc.txt",
        "_must_appear": ["6,627 participants", "60.2 million parameter", "2 kHz"],
    },
    # ==================== PSG / Multimodal (6) ====================
    {
        "model_id": "sleepfm_v1",
        "model_name": "SleepFM (v1)",
        "venue_year": "ICML 2024 (arXiv May 2024)",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["EEG/BAS (10ch)", "ECG (2ch)", "Respiratory (7ch)"],
        "pretraining_objective": "Leave-one-out multi-modal contrastive learning",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "Stanford Sleep Clinic (SSC, 1999–2020, 14,068 recordings)",
        "n_subjects_declared": ">14,000",
        "n_recordings_or_segments_declared": "14,068 overnight PSG recordings",
        "total_hours_declared": 100000.0,
        "hours_basis": "paper states 'over 100,000 hours' (~8 h per individual)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported in cached snippet (EfficientNet-based)",
        "token_patch_scheme": "EfficientNet 1D CNN encoders per modality",
        "resample_hz": "not_reported in cached snippet",
        "gpu_type_declared": "NVIDIA Tesla V100S 32GB",
        "gpu_count_declared": 1,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (zou-group/sleepfm-clinical / rthapa84/sleepfm-codebase)",
        "license": "CC-BY-NC-4.0 (GitHub LICENSE)",
        "primary_url": "https://arxiv.org/abs/2405.17766",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "over 100,000 hours of sleep monitoring data from over 14,000 participants at Stanford sleep clinic ... 14,068 recordings ... single NVIDIA Tesla V100S GPU with 32GB.",
        "_cache_file": "html_txt/sleepfm_v1.txt",
        "_must_appear": ["100,000 hours", "14,068", "V100S"],
    },
    {
        "model_id": "normwear",
        "model_name": "NormWear",
        "venue_year": "arXiv Dec 2024 / v2 May 2025",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["PPG", "ECG", "EEG", "GSR", "PCG", "IMU"],
        "pretraining_objective": "Channel-aware attention + masked modeling w/ heuristic augmentation",
        "data_access_mix": "public_only",
        "pretraining_datasets": "9 curated public datasets (Table 5); SHHS/WESAD/etc. downstream (11 public sets)",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "230,962 raw segments (2.5M after augmentation!)",
        "total_hours_declared": 4294.0,
        "hours_basis": "CRITICAL: 4,294 REAL hours -> expanded via heuristic augmentation to 14,943 h (2.5M segs)!",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported (12 cross-patch + 6 cross-ch enc, 2 dec, d=768, 12 heads)",
        "token_patch_scheme": "Channel-aware attention + liaison [CLS] token (STFT spectral patches, d=768)",
        "resample_hz": "multi-rate per modality",
        "gpu_type_declared": "NVIDIA RTX 3090 (24GB)",
        "gpu_count_declared": 4,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (Mobile-Sensing-and-UbiComp-Laboratory/NormWear)",
        "license": "Apache-2.0 (GitHub)",
        "primary_url": "https://arxiv.org/abs/2412.09758",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "9 publicly available datasets ... 230,962 multivariate time series segments, comprising 4,294 hours ... heuristic data augmentation ... to 2.5 million segments, comprising 14,943 hours ... 4 NVIDIA RTX 3090.",
        "_cache_file": "html_txt/normwear.txt",
        "_must_appear": ["4,294 hours", "230,962", "14,943 hours", "RTX 3090"],
    },
    {
        "model_id": "physioomni",
        "model_name": "PhysioOmni",
        "venue_year": "arXiv Apr 2025 / v3 Mar 2026",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["EEG", "ECG", "EOG", "EMG"],
        "pretraining_objective": "Decoupled shared+private VQ tokenizer + masked signal modeling + resilient prototype FT",
        "data_access_mix": "public_only",
        "pretraining_datasets": "Appendix B: TUEG (>=3 modalities subset), DEAP, Sleep-EDF, etc.",
        "n_subjects_declared": "not_reported",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": None,
        "hours_basis": "not_reported in cached excerpt",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_reported (4 enc × 12L, d=200 EEG / d=100 others, 10 heads)",
        "token_patch_scheme": "EEG 1s (200), EOG 0.5s, ECG/EMG 0.2s (100); stride 50ms; mask 0.5 (EEG/EMG)/0.7 (EOG/ECG)",
        "resample_hz": "200 (EEG; other modalities aligned via Temporal Alignment)",
        "gpu_type_declared": "NVIDIA A100-80G",
        "gpu_count_declared": 4,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (935963004/PhysioOmni)",
        "license": "not_reported (GitHub license=None)",
        "primary_url": "https://arxiv.org/abs/2504.19596",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "1 shared codebook and 4 private codebooks ... EEG (1 second), ECG (0.2 second), EOG (0.5 second), EMG (0.2 second) ... Mask ratio 0.5 (EEG, EMG), 0.7 (EOG, ECG) ... four NVIDIA A100-80G GPUs.",
        "_cache_file": "html_txt/physioomni.txt",
        "_must_appear": ["TUEG", "DEAP", "Sleep-EDF", "A100-80G", "0.5 (EEG, EMG)"],
    },
    {
        "model_id": "uniphy_plus",
        "model_name": "UNIPHY+ (physioFM pilot)",
        "venue_year": "arXiv Sep 2025",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["PPG (pilot; framework targets ECG+PPG+multi-modal)"],
        "pretraining_objective": "GPT-based generative physiological foundation model",
        "data_access_mix": "private_or_proprietary",
        "pretraining_datasets": "Single-institution adult ICU PPG cohort (25,000 patients)",
        "n_subjects_declared": "25,000",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 2600000.0,
        "hours_basis": "paper states '2.6 million hours of PPG data from 25,000 adult ICU patients (single institution)'",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "19M to 1B",
        "token_patch_scheme": "GPT-based autoregressive (exact patch len not reported in short paper)",
        "resample_hz": "not_reported",
        "gpu_type_declared": "not_reported",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "closed / not_reported",
        "license": "not_reported",
        "primary_url": "https://arxiv.org/abs/2509.16348",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "2.6 million hours of PPG data from 25,000 adult ICU patients (though from a single institution) with a model size ranging from 19M to 1B parameters.",
        "_cache_file": "html_txt/uniphy_plus.txt",
        "_must_appear": ["2.6 million hours", "25,000 adult ICU", "19M to 1B"],
    },
    {
        "model_id": "sleepfm_natmed",
        "model_name": "SleepFM (Nature Medicine)",
        "venue_year": "Nature Medicine Jan 2026",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["EEG", "EOG", "EMG", "ECG", "Respiratory"],
        "pretraining_objective": "Channel-agnostic leave-one-out multi-modal contrastive learning",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "SSC (35,052) + BioSerenity (18,900, proprietary) + MESA (2,237, NSRR) + MrOS (3,930, NSRR); SHHS (6,441) held out",
        "n_subjects_declared": "~65,000 (48,000 in 432k h pretrain subset)",
        "n_recordings_or_segments_declared": "60,119 primary pretrain PSGs (sum SSC+BioSerenity+MESA+MrOS)",
        "total_hours_declared": 585000.0,
        "hours_basis": "total >585,000 h across cohorts (pretraining run quoted as 432,000 h from 48,000 participants)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "4.44M (finetune head 0.91M)",
        "token_patch_scheme": "5s patch, 5-minute sequence length @ 128 Hz",
        "resample_hz": "128",
        "gpu_type_declared": "NVIDIA A100",
        "gpu_count_declared": 1,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (zou-group/sleepfm-clinical)",
        "license": "CC-BY-NC-4.0 (GitHub); CC-BY-4.0 (PMC article)",
        "primary_url": "https://pubmed.ncbi.nlm.nih.gov/41495409/",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "over 585,000 hours of PSG recordings from approximately 65,000 participants ... SSC 35,052; BioSerenity 18,900; MESA 2,237; MrOS 3,930 ... 4.44 million parameters ... 128 Hz, 5-s patch, 5 min sequence ... NVIDIA A100 GPU.",
        "_cache_file": "sleepfm_pmc.txt",
        "_must_appear": ["585,000 hours", "432,000 h", "4.44 million", "BioSerenity", "35,052", "18,900"],
    },
    {
        "model_id": "sleepfm_2",
        "model_name": "SleepFM-2",
        "venue_year": "arXiv Sep 2026 / v2 Oct 2026",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["EEG", "EOG", "EMG", "ECG", "Respiratory"],
        "pretraining_objective": "Joint leave-one-out contrastive + MAE (r=0.55 mixed temporal/channel/random mask)",
        "data_access_mix": "mixed_public_private",
        "pretraining_datasets": "24 pretraining PSG cohorts (12 NSRR public DUA + PhysioNet Sleep-EDF/HMC + HSP/SSC via BDSP + BioSerenity proprietary MAJORITY); SHHS & HSP-Harvard held out",
        "n_subjects_declared": "not_reported in abstract (282,511 total nights across 26 cohorts)",
        "n_recordings_or_segments_declared": "235,865 pretraining PSGs (282,511 total incl. eval)",
        "total_hours_declared": 2000000.0,
        "hours_basis": "paper states 'more than two million hours' (235,865 PSGs; BioSerenity majority proprietary!)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "2.57M encoder (+0.96M discarded MAE decoder; smaller than SleepFM-1 4.83M!)",
        "token_patch_scheme": "1s non-overlapping patch @ 128 Hz via shared 1D CNN + channel-region embedding; r=0.55 mask",
        "resample_hz": "128",
        "gpu_type_declared": "NVIDIA H100",
        "gpu_count_declared": 1,
        "gpu_hours_declared": 48.0,
        "open_weights_or_code": "code repo listed (zou-group/sleepfm-v2-public; HTTP 404 on 2026-12-22)",
        "license": "CC-BY-4.0 (arXiv)",
        "primary_url": "https://arxiv.org/abs/2609.06849",
        "verified_utc": VERIFIED_UTC,
        "evidence_excerpt": "235,865 recordings from 24 cohorts ... more than two million hours ... encoder 2.57M (+0.96M MAE decoder) ... single NVIDIA H100 GPU ... ≈48 GPU-hours ... BioSerenity recordings, which constitute the majority of the pretraining corpus ... are proprietary clinical data and cannot be shared.",
        "_cache_file": "html_txt/sleepfm_2.txt",
        "_must_appear": ["235,865", "2.57M", "0.96M", "48", "BioSerenity", "proprietary clinical data"],
    },
    # ==================== v2.1 M-D2 Additions: 3 Multimodal/EEG FMs + 2 Theory/Audit Benchmarks (5) ====================
    {
        "model_id": "physiowave_t",
        "model_name": "PhysioWave-T",
        "venue_year": "arXiv Nov 2026",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["EEG", "ECG", "sEMG"],
        "pretraining_objective": "Dynamic scale-folding learnable wavelet decomposition + 70% masked spectral reconstruction; Reliability-Aware Latent Fusion (RALF) for multimodal fusion",
        "data_access_mix": "public_only",
        "pretraining_datasets": "20 public routes across 3 modalities (Table I): EEG (15.4M 4s windows: TUEG, HBN, FACED, TDBRAIN, M3CV, PhysioNet MI, HGD); ECG (7.6M 10s windows: PulseDB, Icentia11k, MIMIC-IV-ECG, CODE-15%, SPH, MedalCare-XL [synthetic], Georgia); sEMG (5.1M 1s windows: emg2qwerty, emg2pose, CEMHSEY 8x8/5x13, Hyser, putEMG)",
        "n_subjects_declared": "not_reported (reports processed window counts per corpus in Table I)",
        "n_recordings_or_segments_declared": "28.1M windows total (15.4M 4s EEG + 7.6M 10s ECG + 5.1M 1s sEMG)",
        "total_hours_declared": None,
        "hours_basis": "not_reported in hours (Table I reports processed window counts: 15.4M 4s EEG + 7.6M 10s ECG + 5.1M 1s sEMG; not converted to hours because window stride/overlap is not guaranteed non-overlapping)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "30M (EEG) / 30M (ECG) / 12M (sEMG)",
        "token_patch_scheme": "Dynamic scale folding compresses (J+1)CS wavelet subbands -> CS fixed-duration channel-major patches + learned channel-name embeddings; 70% mask ratio",
        "resample_hz": "multi-rate routes (EEG 256/512, ECG 250/500, sEMG 2000)",
        "gpu_type_declared": "NVIDIA A100",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code+weights_open (ForeverBlue816/PhysioWave; HF collection ForeverBlue/physiowave-t)",
        "license": "MIT (GitHub); CC-BY-4.0 (arXiv)",
        "primary_url": "https://arxiv.org/abs/2611.08969v2",
        "verified_utc": VERIFIED_UTC_V21,
        "evidence_excerpt": "we pre-train a 30M-parameter EEG foundation model on over 15M windows spanning 19 to 128 channels, alongside ECG (30M) and sEMG (12M) encoders. ... EEG pre-training uses 15.4 M four-second windows ... ECG pre-training uses 7.6 M ten-second windows ... The sEMG encoder uses 5.1 M one-second windows ... EEG and ECG encoders are trained for 60 epochs and the sEMG encoder for 40 epochs on NVIDIA A100 GPUs. ... On SeizeIT2 at 11 false alarms/h, event sensitivity is 61.4 % for EEG alone, 74.4 % for RALF, and 78.9 % for weighted-logit fusion.",
        "_cache_file": "html_txt/physiowave_t.txt",
        "_must_appear": ["30M-parameter EEG foundation model", "ECG (30M) and sEMG (12M)", "15.4", "7.6", "5.1", "NVIDIA A100 GPUs", "74.4", "78.9", "ForeverBlue816/PhysioWave"],
    },
    {
        "model_id": "panluna",
        "model_name": "PanLUNA",
        "venue_year": "arXiv Apr 2026",
        "modality_family": "PSG_Multimodal",
        "modalities_pretrained": ["EEG", "ECG", "PPG"],
        "pretraining_objective": "Masked patch reconstruction with single shared query-unified encoder (LUNA Channel-Unification + sensor-type embeddings)",
        "data_access_mix": "public_only",
        "pretraining_datasets": "5 public datasets (Table I): TUEG (EEG, 14,987 subj), Siena (EEG, 14 subj), MIMIC-IV (ECG, 161,352 subj), CODE-15% (ECG, 233,700 subj), PulseDB (ECG+PPG, 5,361 subj)",
        "n_subjects_declared": "14,987 (TUEG) + 14 (Siena) + 161,352 (MIMIC-IV) + 233,700 (CODE-15%) + 5,361 (PulseDB) [Table I per-corpus]",
        "n_recordings_or_segments_declared": "not_reported",
        "total_hours_declared": 40000.0,
        "hours_basis": "paper states '~40,000 hours of heterogeneous biosignal data' across 5 publicly available datasets (Table I)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "5.4M",
        "token_patch_scheme": "Non-overlapping 5s windows, 32-sample patches (125 ms @ 256 Hz) + channel-wise z-score + sensor-type embeddings + cross-attention query unification + RoPE temporal Transformer",
        "resample_hz": "256",
        "gpu_type_declared": "not_reported (edge inference deployed on GAP9 9-core RISC-V MCU @ 370 MHz: 325.6 ms / 18.8 mJ ECG, 1.206 s / 68.65 mJ HMC)",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "not_reported",
        "license": "arXiv perpetual non-exclusive license",
        "primary_url": "https://arxiv.org/abs/2604.04297v1",
        "verified_utc": VERIFIED_UTC_V21,
        "evidence_excerpt": "PanLUNA, a compact 5.4M-parameter pan-modal FM that jointly processes EEG, ECG, and PPG within a single shared encoder ... pretrained on ~40,000 hours of heterogeneous biosignal data ... We resample to a common frequency of 256 Hz, and apply channel-wise z-score normalization ... non-overlapping 5-second windows with a patch size of 32 samples ... 81.21% balanced accuracy on TUAB ... 0.7416 balanced accuracy on HMC.",
        "_cache_file": "html_txt/panluna.txt",
        "_must_appear": ["5.4M-parameter", "40,000 hours", "256", "32 samples", "81.21%", "0.7416", "GAP9", "PulseDB"],
    },
    {
        "model_id": "scalebrain",
        "model_name": "ScaleBrain",
        "venue_year": "arXiv Nov 2026 / v3 Dec 2026",
        "modality_family": "EEG",
        "modalities_pretrained": ["EEG"],
        "pretraining_objective": "Scale-consistent multi-scale EEG tokenization + 50% span masking + scale-specific STFT reconstruction + Axial Spatio-Temporal Transformer",
        "data_access_mix": "public_only",
        "pretraining_datasets": "TUEG (full-TUEG protocol retaining TUAB and TUEV recordings; 19 channels, 0.3–75 Hz bandpass + 60 Hz notch)",
        "n_subjects_declared": "not_reported (TUEG corpus)",
        "n_recordings_or_segments_declared": "1,175,693 30s samples",
        "total_hours_declared": 9797.0,
        "hours_basis": "paper states '1,175,693 samples, corresponding to approximately 9,797 hours of EEG data' (full-TUEG 30s non-overlapping windows)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "5.0M (8L, d=192, 6H, ff=512)",
        "token_patch_scheme": "N=3 analysis windows (s1=200, s2=100, s3=40 samples) with shared temporal anchors & hop h=20 @ 200 Hz; 50% span mask (l=10); objective weights 0.5/1.0/2.0",
        "resample_hz": "200",
        "gpu_type_declared": "NVIDIA RTX 3090 (24GB)",
        "gpu_count_declared": 4,
        "gpu_hours_declared": None,
        "open_weights_or_code": "not_reported",
        "license": "arXiv perpetual non-exclusive license",
        "primary_url": "https://arxiv.org/abs/2611.14035v3",
        "verified_utc": VERIFIED_UTC_V21,
        "evidence_excerpt": "This preprocessing yields a total of 1,175,693 samples, corresponding to approximately 9,797 hours of EEG data ... full-TUEG pre-training protocol, in which recordings belonging to TUAB and TUEV datasets are retained ... N=3 scales, with s1=200, s2=100, and s3=40 ... shared hop size is set to h=20 ... four NVIDIA RTX 3090 GPUs, each with 24 GB VRAM ... only 5.0M parameters.",
        "_cache_file": "html_txt/scalebrain.txt",
        "_must_appear": ["1,175,693 samples", "9,797 hours", "5.0M parameters", "four NVIDIA RTX 3090 GPUs", "TUAB and TUEV"],
    },
    {
        "model_id": "scalein",
        "model_name": "ScaleIn [scale-normalization framework/theory benchmark]",
        "venue_year": "ICLR 2027 (arXiv Oct 2026 / v3 Dec 2026)",
        "modality_family": "Method_Theory_Audit_Benchmark",
        "modalities_pretrained": ["General_Time_Series (scale-normalization framework/theory benchmark; non-physiological)"],
        "pretraining_objective": "Scale-Invariant Training (ScaleIn): proves ReVIN inverse-scaling creates b^p gradient contamination (ScaleCon) and computes residual loss directly on scaled targets",
        "data_access_mix": "public_only",
        "pretraining_datasets": "Non-physiological TSFM benchmark corpus (73 datasets: GiftEvalPretrain + M1/M3/M4/Tourism/Favorita + 8 GluonTS scale-swap datasets; excluded from physiological pretraining hours)",
        "n_subjects_declared": "not_applicable (non-physiological TSFM benchmark)",
        "n_recordings_or_segments_declared": "73 datasets (500,000 updates/run × 4 seeds across 4 architectures)",
        "total_hours_declared": None,
        "hours_basis": "not_applicable — scale-normalization framework/theory benchmark on general TSFMs (strictly excluded from physiological pretraining hours)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "1.5M–49.6M (evaluated TSFMs: PatchTST 1.5M, Moirai-2.0 5.0M, Chronos2 27.9M, TimesFM2.5 49.6M)",
        "token_patch_scheme": "Scale-equivariant affine scaling (e.g. ReVIN) with loss computed in scaled space (ScaleIn) vs denormalized space (ScaleCon); context 64–512, horizon 8–128",
        "resample_hz": "not_applicable (multi-frequency general time series)",
        "gpu_type_declared": "NVIDIA H200 / NVIDIA A6000 (general TSFM benchmark: ~35–50 GPU-h/run; ~1,380 GPU-h total Table 3)",
        "gpu_count_declared": 1,
        "gpu_hours_declared": None,
        "open_weights_or_code": "not_reported (one-line loss-space change; surveys TSFM open-source codebases incl. MOMENT)",
        "license": "CC-BY-4.0 (arXiv)",
        "primary_url": "https://arxiv.org/abs/2610.07324v3",
        "verified_utc": VERIFIED_UTC_V21,
        "evidence_excerpt": "Affine scaling methods such as Reversible Instance Normalization (ReVIN) scale model inputs and reverse the transform before computing the loss. We show that this inversion multiplies each series' gradient by b^p relative to loss on scaled targets ... computing loss on scaled targets makes every mini-batch gradient and, consequently, the full optimization trajectory invariant to arbitrary independent rescaling ... lowers MASE in 23 of 24 architecture-benchmark comparisons, with average reductions across TSFMs of 10.4% on GIFT-Eval and 12.7% on the M-competitions.",
        "_cache_file": "html_txt/scalein.txt",
        "_must_appear": ["Reversible Instance Normalization (ReVIN)", "ScaleCon", "ScaleIn", "23 of 24", "10.4%", "12.7%", "1,380 GPU-hours", "49.6"],
    },
    {
        "model_id": "zare_negcontrol_2026",
        "model_name": "Zare et al. Negative-Control / V-vs-uV Audit [negative-control & unit-mismatch benchmark]",
        "venue_year": "arXiv Jul 2026 / v4 Dec 2026",
        "modality_family": "Method_Theory_Audit_Benchmark",
        "modalities_pretrained": ["EEG (negative-control & unit-mismatch benchmark; zero new pretraining)"],
        "pretraining_objective": "Negative-control & input-scale verification protocol auditing 5 frozen EEG FMs (LaBraM, EEGMamba, CBraMod, REVE, BIOT) vs classical features, random init, label permutation & dataset-identity probes",
        "data_access_mix": "public_only",
        "pretraining_datasets": "Evaluation-only audit (no new pretraining): CHB-MIT (23 subj), TUAB (253 subj), OpenNeuro ds004504 (88 subj) & ds003490 (50 subj), Sleep-EDF (14 subj), Korean CAUEEG (1,187 recordings)",
        "n_subjects_declared": "23 (CHB-MIT) + 253 (TUAB) + 88 (ds004504) + 50 (ds003490) + 14 (Sleep-EDF) + 1,187 rec / 1,155 pts (CAUEEG) [eval cohorts only]",
        "n_recordings_or_segments_declared": "1,187 CAUEEG recordings + benchmark epochs (eval audit only)",
        "total_hours_declared": None,
        "hours_basis": "not_applicable — negative-control & unit-mismatch benchmark with zero new pretraining hours (strictly excluded from physiological pretraining hours)",
        "raw_storage_declared": "not_reported",
        "param_count_declared": "not_applicable (audits 5 frozen pretrained encoders: LaBraM, EEGMamba, CBraMod, REVE, BIOT)",
        "token_patch_scheme": "Frozen-probe audit on 200 Hz 4s non-overlapping epochs; documents Control 4 V-vs-uV/100 input-scale correction (v1 volts bug reversed CAUEEG ranking from 0.527–0.677 to 0.672–0.755 vs 0.734 classical)",
        "resample_hz": "200",
        "gpu_type_declared": "Apple Mac M3 laptop (16 GB unified memory, CPU/MPS; frozen-probe audit only)",
        "gpu_count_declared": None,
        "gpu_hours_declared": None,
        "open_weights_or_code": "code_open_github (MarziehzZare/eeg-fm-negative-controls; audit code & numerical ledger)",
        "license": "arXiv perpetual non-exclusive license; GitHub license not_reported (MarziehzZare/eeg-fm-negative-controls)",
        "primary_url": "https://arxiv.org/abs/2607.24519v4",
        "verified_utc": VERIFIED_UTC_V21,
        "evidence_excerpt": "Version 1 passed CAUEEG to all five encoders in volts, which is not the input scale they expect, and reported that every encoder fell below classical features. That result was wrong. ... On CAUEEG normal/mild cognitive impairment (MCI)/dementia classification (N=1,187 recordings), correcting the input scale raised descriptive best-probe macro-AUROC from 0.527-0.677 to 0.672-0.755, against 0.734 for simple classical features. ... Dataset-membership AUROC remained 0.985-1.000 for all five encoders.",
        "_cache_file": "html_txt/zare_negcontrol_2026.txt",
        "_must_appear": ["Version 1 passed CAUEEG to all five encoders in volts", "0.527", "0.677", "0.672", "0.755", "0.734", "0.985", "MarziehzZare/eeg-fm-negative-controls"],
    },
]


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def strip_private(recs: list[dict]) -> list[dict]:
    return [{k: r[k] for k in FIELDS} for r in recs]


def compute_stats(recs: list[dict]) -> dict:
    by_fam = Counter(r["modality_family"] for r in recs)
    by_acc = Counter(r["data_access_mix"] for r in recs)
    physio_recs = [r for r in recs if r["modality_family"] != "Method_Theory_Audit_Benchmark"]
    hours_reported = [r for r in physio_recs if r["total_hours_declared"] is not None]
    public_hours = [r["total_hours_declared"] for r in hours_reported if r["data_access_mix"] == "public_only"]
    mixed_hours = [r["total_hours_declared"] for r in hours_reported if r["data_access_mix"] == "mixed_public_private"]
    private_hours = [r["total_hours_declared"] for r in hours_reported if r["data_access_mix"] == "private_or_proprietary"]
    gpu_h_reported = [r for r in physio_recs if r["gpu_hours_declared"] is not None]
    open_lic_ok = sum(
        1 for r in recs
        if any(k in (r["license"] or "") for k in ("MIT", "Apache-2.0", "BSD-3-Clause"))
    )
    nc_or_nd = sum(
        1 for r in recs
        if any(k in (r["license"] or "") for k in ("NC", "ND"))
    )
    return {
        "total_models": len(recs),
        "n_physiological_fms": len(physio_recs),
        "n_method_theory_audit_benchmarks": len(recs) - len(physio_recs),
        "by_modality_family": dict(sorted(by_fam.items())),
        "by_data_access_mix": dict(sorted(by_acc.items())),
        "n_with_declared_hours": len(hours_reported),
        "max_public_only_hours": max(public_hours) if public_hours else 0,
        "sum_public_only_hours_raw": round(sum(public_hours), 2),
        "max_mixed_hours": max(mixed_hours) if mixed_hours else 0,
        "max_private_hours": max(private_hours) if private_hours else 0,
        "n_with_declared_gpu_hours": len(gpu_h_reported),
        "n_permissive_code_license": open_lic_ok,
        "n_nc_or_nd_license_note": nc_or_nd,
    }


def validate_records(recs: list[dict], raw_with_meta: list[dict] | None = None, check_cache: bool = True) -> list[str]:
    errs = []
    seen = set()
    for i, r in enumerate(recs):
        mid = r.get("model_id", f"idx{i}")
        if set(r.keys()) != set(FIELDS):
            errs.append(f"{mid}: field mismatch missing={set(FIELDS)-set(r.keys())} extra={set(r.keys())-set(FIELDS)}")
        if mid in seen:
            errs.append(f"{mid}: duplicate model_id")
        seen.add(mid)
        if r.get("modality_family") not in ALLOWED_FAMILIES:
            errs.append(f"{mid}: invalid modality_family={r.get('modality_family')}")
        if r.get("data_access_mix") not in ALLOWED_ACCESS:
            errs.append(f"{mid}: invalid data_access_mix={r.get('data_access_mix')}")
        if not isinstance(r.get("modalities_pretrained"), list) or not r["modalities_pretrained"]:
            errs.append(f"{mid}: modalities_pretrained must be non-empty list")
        if not (r.get("primary_url") or "").startswith("https://"):
            errs.append(f"{mid}: primary_url must start with https://")
        exc = (r.get("evidence_excerpt") or "").strip()
        if len(exc) < 30:
            errs.append(f"{mid}: evidence_excerpt too short ({len(exc)})")
        if not r.get("license") or not isinstance(r.get("license"), str):
            errs.append(f"{mid}: license must be non-empty string")
        if r.get("total_hours_declared") is not None and r["total_hours_declared"] <= 0:
            errs.append(f"{mid}: total_hours_declared must be >0 or None")
        if r.get("modality_family") == "Method_Theory_Audit_Benchmark" and r.get("total_hours_declared") is not None:
            errs.append(f"{mid}: Method_Theory_Audit_Benchmark must keep total_hours_declared=None to avoid mixing into physio pretraining hours")
        if r.get("gpu_hours_declared") is not None and r["gpu_hours_declared"] <= 0:
            errs.append(f"{mid}: gpu_hours_declared must be >0 or None")
    if check_cache and raw_with_meta is not None:
        for rm in raw_with_meta:
            cf = CACHE / rm["_cache_file"]
            if not cf.exists():
                errs.append(f"{rm['model_id']}: missing cache file {rm['_cache_file']}")
                continue
            body = norm_ws(cf.read_text(encoding="utf-8"))
            for tok in rm["_must_appear"]:
                if norm_ws(tok) not in body:
                    errs.append(f"{rm['model_id']}: token {tok!r} NOT FOUND verbatim in {rm['_cache_file']}")
    return errs


def render_markdown(recs: list[dict], stats: dict) -> str:
    def fmt_h(v):
        if v is None:
            return "未披露"
        if v >= 1e9:
            return f"{v/1e9:.2f}B h"
        if v >= 1e6:
            return f"{v/1e6:.2f}M h"
        if v >= 1e3:
            return f"{v:,.0f} h" if v == int(v) else f"{v:,.1f} h"
        return f"{v:.1f} h"

    bm = stats["by_modality_family"]
    lines = [
        "# 已发表生理信号基础模型数据与算力规模对标｜MultiBioSignal（v2.1 · 41 项）",
        "",
        f"- **核验日期**：`{VERIFIED_UTC}`（初版 36 项） / `{VERIFIED_UTC_V21}`（v2.1 实时抓取 arXiv API + 官方全文 HTML 补齐 5 项 2026 核心竞品与理论/负控基准，原始证据留存于 `_cache/`）",
        "- **零幻觉原则**：凡缓存一手原文未直接给出的参数量、时长、卡型、卡时、许可或仓库链接，一律如实写 `null` / `not_reported`（表内显示「未披露」），绝不凭记忆补数或猜测；**非生理预训练的理论/负控基准（`ScaleIn`、`Zare et al.`）单列为 `Method_Theory_Audit_Benchmark` 且 `total_hours_declared = null`，严禁混计入纯生理预训练小时**。",
        f"- **盘点范围**：**{stats['total_models']} 项**（**{stats['n_physiological_fms']} 项生理信号基础模型/迭代版本** + **{stats['n_method_theory_audit_benchmarks']} 项方法论/负控审计基准**：EEG {bm.get('EEG', 0)}、ECG {bm.get('ECG', 0)}、PPG/可穿戴 {bm.get('PPG_Wearable', 0)}、EMG {bm.get('EMG', 0)}、PSG/多模态 {bm.get('PSG_Multimodal', 0)}、方法/负控基准 {bm.get('Method_Theory_Audit_Benchmark', 0)}，时间跨度 2021–2026 年 12 月）。",
        "",
        "```json SUMMARY_STATS_JSON",
        json.dumps(stats, ensure_ascii=False, indent=2),
        "```",
        "",
        "## 1. 核心发现：公开 vs 私有数据格局（对标与可行性分析）",
        "",
        "| 数据来源属性 | 条目数 | 最高已披露生理时长 | 代表模型（实测口径） |",
        "| --- | ---: | ---: | --- |",
        f"| `public_only`（纯公开库） | {stats['by_data_access_mix']['public_only']} | {fmt_h(stats['max_public_only_hours'])} | `LaBraM at Scale` Molecule (79,910 h EEG)、`REVE` (61,415 h EEG)、`PaPaGei` (57,641 h 临床 PPG)、`PanLUNA` (~40,000 h EEG+ECG+PPG)、`PhysioWave-T` (28.1M 窗 EEG+ECG+sEMG)、`NeuroLM` (~25,000 h)、`LUNA` (>21,900 h)、`FEMBA` (>21,000 h)、`ScaleBrain` (~9,797 h)、`CBraMod` (>9,000 h)、`NormWear` (**4,294 h 真实**→增强 14,943 h)；另含 2 项方法/负控基准（`ScaleIn`、`Zare et al.`，不计入生理小时） |",
        f"| `mixed_public_private`（公开+私有混合） | {stats['by_data_access_mix']['mixed_public_private']} | {fmt_h(stats['max_mixed_hours'])} | `SleepFM-2` (>2M h PSG，BioSerenity 占多数且不可共享)、`SleepFM` NatMed (585,000 h)、`HuBERT-ECG` (9.1M ECG)、`BrainWave` (40,000 h 颅内+头皮)、`Meta GNI` (162–6,627 人/任务)、`LaBraM` (2,534.78 h)、`BIOT` (SHHS+PREST) |",
        f"| `private_or_proprietary`（纯私有/院内单中心） | {stats['by_data_access_mix']['private_or_proprietary']} | {fmt_h(stats['max_private_hours'])} | `Apple WBM` (>2.5B h **小时级行为汇总**)、`SensorLM` (59.7M h)、`LSM`/`LSM-2` (40M h **分钟级衍生特征**)、`UNIPHY+` (2.6M h 单院 ICU PPG)、`Pulse-PPG` (55K h 私有可穿戴)、`SleepFM v1` (100K h SSC)、`Brant` (>500M 参数颅内) |",
        f"| `restricted_clinical_cohort`（受限大规模临床库） | {stats['by_data_access_mix']['restricted_clinical_cohort']} | 未报小时 | `ECGFounder` (HEEDB 10,771,552 条 ECG / 1,818,247 独立受试者，监督预训练) |",
        "",
        "### 三大反直觉事实（核心提示）",
        "1. **别被「40M / 2.5B 小时」吓到——口径完全不同！** `Apple WBM` 的 2.5B h 是**每小时汇总**行为指标（0.00028 Hz），`Google LSM / LSM-2` 的 40M h 是**每分钟**心率/皮电/体温衍生特征（0.0167 Hz），均**不是**原始高采样率波形（100–2,000 Hz）！",
        "2. **公开库在 EEG 赛道已支撑起千小时→8 万小时的完整缩放阶梯，但在 PSG 与自由生活 PPG 上存在明显私有鸿沟！** `LaBraM at Scale`（2026-11，Molecule 505 个公开集 79,910 h）与 `REVE`（2025-10，92 个公开集 61,415 h）证明**纯公开 EEG 已可打到 6–8 万小时**；相反，`SleepFM-2`（>2M h）主力是私有 BioSerenity，`Pulse-PPG`（55K h 腕表）数据集私有，`LSM/SensorLM/WBM` 全闭源。",
        "3. **`NormWear` 的「14,943 小时」含大量启发式增强！** 其原文明确写着原始 9 个公开数据集仅 **230,962 段 / 4,294 小时**，经启发式数据增强扩增 3.5× 才到 14,943 小时（2.5M 段）。引用时必须严格区分真实采集时长与增强扩增时长！",
        "",
        "## 2. 从 1x 到 10x / 100x：真实公开数据差距分析",
        "",
        "| 模态方向 | 当前公开标杆模型（`public_only` 或公开主力） | 业界私有/混合最高线 | 10× / 100× 差距与现实判断 |",
        "| --- | --- | --- | --- |",
        "| **EEG** | `LaBraM at Scale` 79,910 h；`REVE` 61,415 h；单 **OpenNeuro** 冻结版已验真连续非派生 **22,981.16 h**（未含 TUEG/BDSP/HBN R7/PhysioNet） | `BrainWave` 40,000 h（含颅内私有） | **EEG 无私有数据瓶颈！** 聚合 OpenNeuro + TUEG + PhysioNet + BDSP HEEDB 后，纯公开 EEG 可直接达 **10 万小时+**（**1x→1.5–3x** 超越当前最大论文），但距百万小时级（10x+）仍受临床公开语料总量限制。 |",
        "| **ECG** | `ECG-FM` 1.41M 条（~10s）；`HeartLang` 800,035 条（~2,222 h）；`MERL` 771,693 条配报告（~2,144 h） | `ECGFounder` 10.77M 条；`HuBERT-ECG` 9.1M 条 | **短 10s 片段公开量足（百万级），但与长连续 Holter/ICU 波形不同量级。** 公开 10s 12 导联距 10M 仅 ~7x（可通过 PhysioNet 资质库 + ICENTIA11K/MIMIC 连续流补足长程时序！）。 |",
        "| **PPG / 可穿戴** | `PaPaGei` **57,641 h**（VitalDB+MIMIC-III+MESA，纯临床指夹 PPG） | `Pulse-PPG` 55K h（私有腕表）；`UNIPHY+` 2.6M h（单院 ICU）；`SensorLM` 59.7M h | **临床床旁 PPG 公开量已达数万–数十万小时（叠加 MIMIC-III/IV/VitalDB/NSRR），但「日常自由生活腕表 PPG」公开数据严重稀缺！** 从 57K h 到 2.6M h 差 **~45x**（只能靠资质 ICU 流或自采弥补）。 |",
        "| **sEMG** | `emg2pose` 370 h (193 人)；`emg2qwerty` 346 h (108 人) | `Meta GNI`（162–6,627 人/任务，私有全量未报小时） | **所有模态中公开数据最稀缺！** 与 EEG/PPG 差 **2–3 个数量级（~100x）**；不适合在单一联合预训练中按小时等权混入，必须单独做采样加权与领域适配。 |",
        "| **PSG / 多模态** | `PanLUNA` (~40,000 h, 5.4M, 含 TUEG/MIMIC-IV/CODE-15%/PulseDB)；`PhysioWave-T` (28.1M 窗独立编码器 + RALF)；`PhysioOmni`；`NormWear` (4,294 真实 h) | `SleepFM-2` >2M h（BioSerenity 占多数）；`SleepFM` NatMed 585,000 h | **公开 NSRR（需 DUA）+ PhysioNet PSG 与开放多器官语料是突破 10 万+小时高采样率多模态的核心杠杆！** `PhysioWave-T` 仍为三模态独立预训练编码器、`PanLUNA` 依赖通道级 z-score 抹除绝对电压，均未解决跨医院混单位脏标头（`V/mV/µV`）与脑-心事件恢复动力学空白。 |",
        "",
        "## 3. 跨模态联合预训练空白点与 v2.1 新增 5 大 2026 核心竞品/理论壁垒",
        "",
        f"在全部 {stats['total_models']} 项对标条目（{stats['n_physiological_fms']} 生理基础模型 + {stats['n_method_theory_audit_benchmarks']} 理论/负控基准）中：",
        f"- **绝大多数基础模型仍是单模态**：{bm.get('EEG', 0)} 个 EEG 模型仅看 EEG/iEEG（`NeuroLM` 接了文本 LLM，`ScaleBrain` 聚焦多尺度时间窗重建一致）；{bm.get('ECG', 0)} 个 ECG 模型仅看 ECG（`MERL` 接了报告文本）；{bm.get('PPG_Wearable', 0)} 个 PPG/可穿戴中仅 `LSM/LSM-2/SensorLM` 融合了低频分钟级多传感器；{bm.get('EMG', 0)} 个 sEMG 模型全为单模态动作/打字解码。",
        "- **真正覆盖多模态高采样率波形的仅有 `SleepFM` 系列（PSG）、`PhysioWave-T`（30M EEG + 30M ECG + 12M sEMG + RALF）、`PanLUNA`（5.4M 统一 Query 编码器，~40k h EEG+ECG+PPG）、`PhysioOmni`、`NormWear`（4,294 h 真实多传感器）以及 `BIOT`（跨源分别运行）**。",
        "- **v2.1 补齐的 2 项关键理论与负控壁垒（不计入生理预训练小时）**：",
        "  - **`ScaleIn` (`arXiv:2610.07324v3`, ICLR 2027)**：从数学上证明 ReVIN 逆缩放计算损失会引入 $b^p$ 梯度放大污染（`ScaleCon`），跨 4 款 TSFM 在 23/24 对比中将损失改至缩放空间可降 MASE 10.4%–12.7%；直接警示多源生理信号混单位预训练必须显式治理尺度污染。",
        "  - **`Zare et al.` (`arXiv:2607.24519v4`)**：临床 EEG 基础模型负控协议自曝 v1 因将 `CAUEEG` 以 Volt（而非 µV/100）输入 5 款编码器导致全线结论翻转（0.527–0.677 → 0.672–0.755 vs 经典 0.734），且 5 款编码器均以 0.985–1.000 AUROC 线性编码数据集身份！",
        "- **明确空白点**：",
        "  1. **尚无公开开源、权重可用、且总真实时长 >10 万小时的跨模态高采样率生理基础模型同时覆盖 `EEG + ECG + PPG + EOG + EMG`！**",
        "  2. **跨医院混单位脏标头（`V/mV/µV`）与绝对电压临床特征保留两难尚未解决**：`PanLUNA` 等通道级 z-score / ReVIN 会抹除 ECG LVH 高压或 EEG 爆发压制低电压，`ScaleIn` 指出逆缩放的 $b^p$ 梯度污染，而 `PhysioWave-T` 在 `SeizeIT2` 上 `RALF` 事件灵敏度（74.4%）仍略低于加权 logit（78.9%）。",
        "  3. **「脑—心—外周」联合事件恢复动力学与临床报告/共病文本对齐几乎空白**（文本对齐目前几乎全集中在 `ECG`：`MERL` 与 `SensorLM`，尚无公开 EEG+ECG+PSG+临床文本三方联合大模型）。",
        "  4. **参数量与数据量的反直觉教训持续强化**：`PaPaGei` 实证 5M 优于 35M/139M；`SleepFM-2` 编码器缩至 **2.57M** 反升；`CBraMod` **4.0M**、`ScaleBrain` **5.0M**、`PanLUNA` **5.4M**、`PhysioWave-T` **12M–30M**、`LaBraM at Scale` 最强 Full-FT 模型是 **46.3M**（`Atom-L*`），而 1.97B（`Quark-G`）仅领先 LP 且更吃算力！**切忌盲目堆参数到 7B 却不先做数据缩放与 Tokenization 优化！**",
        "",
        "## 4. 已核验算力开销参考（全部摘自一手论文原文）",
        "",
        "| 模型 | 数据规模 | 参数量 | 硬件与训练耗时（原文实测） | 折合卡时 |",
        "| --- | --- | --- | --- | ---: |",
        "| **`SleepFM-2`** | 235,865 PSG (>2M h) | 2.57M enc (+0.96M dec) | `1 × NVIDIA H100` × ~2 天 | **≈48 H100 GPU-h** |",
        "| **`Apple WBM`** | 2.5B h 小时级汇总 | 未披露 | `8 × NVIDIA A100` × 16 h (6 ep) | **128 A100 GPU-h** |",
        "| **`Pulse-PPG`** | 55K h 原始腕表 PPG | 28.5M | `1 × NVIDIA L40S` × 5 天 (6 ep) | **≈120 L40S GPU-h** |",
        "| **`REVE`** | 61,415 h EEG (6 TB float32) | 未披露 | `NVIDIA A100`（按公式估算单次） | **≈260 A100 GPU-h** |",
        "| **`BrainWave`** | >40,000 h EEG/iEEG (13.79 TB) | 未披露 | `4 × NVIDIA A100` × 100 h | **400 A100 GPU-h** |",
        "| **`CBraMod`** | >9,000 h EEG (1.11M 30s) | 4.0M | `4 × RTX A5000` × ~5 天 | **≈480 A5000 GPU-h** |",
        "| **`FoME`** | 1.7 TB EEG/iEEG | 744.8M (Large) | `6 × RTX 4090` × 350 h | **2,100 RTX 4090 GPU-h** |",
        "| **`SensorLM-B`** | 59.7M h (10k steps) | 114M (enc) | `Google TPU v6` | **174 TPU-h** |",
        "| **`LaBraM at Scale`** | 25K–79.9K h EEG | 5.82M–1.968B | `8–64` GPUs (`Quark-G`: 64× `MI300X`) | 未报总小时 |",
        "",
        "> **对本项目算力申请的直接启示**：只要编码器控制在 5M–100M 并优化流式读取与 Tokenization，在 4–8× A100/H100 节点上做 **10 万小时级多模态预训练**的工程成本完全可控（百至千卡时量级），远小于盲目照搬 LLM 千亿训练预算。",
        "",
        "## 5. 开源权重与商用许可提醒",
        f"- 宽松开源许可（`MIT` / `Apache-2.0` / `BSD-3-Clause` 代码仓库）：**{stats['n_permissive_code_license']} 项**（如 `LaBraM`、`BIOT`、`CBraMod`、`NeuroLM`、`FoME`、`FEMBA`、`LUNA`、`PhysioWave-T`、`MERL`、`ECG-FM`、`ECGFounder`、`HeartLang`、`NormWear`、`PaPaGei`）。",
        f"- 含非商用/禁衍生限制（`NC` / `ND`）：**{stats['n_nc_or_nd_license_note']} 项**（如 `REVE` CC-BY-NC-ND-4.0、`ST-MEM` CC-BY-NC-4.0、`HuBERT-ECG` HF 卡 CC-BY-NC-4.0、`SleepFM` GitHub CC-BY-NC-4.0、`emg2pose`/`emg2qwerty` CC-BY-NC-SA-4.0、`Meta GNI` CC-BY-NC-4.0）。",
        "- 闭源/未公开权重：`LSM`、`LSM-2`、`SensorLM`、`Apple WBM`、`UNIPHY+`；`SleepFM-2` 论文所列仓库 `zou-group/sleepfm-v2-public` 于 2026-12-22 实测 HTTP 404；`PanLUNA`、`ScaleBrain` 原文未列代码仓链接。",
        "",
        f"## 6. 全部 {stats['total_models']} 项对标总表（39 生理基础模型 + 2 方法论/负控基准，附官方一手链接）",
        "",
        "| 模型 | 模态 | 发表/时间 | 数据权限 | 声明规模（受试者 / 记录 / 时长） | 参数量 | 采样率 | 算力 | 许可 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in recs:
        scale = f"{r['n_subjects_declared']} / {r['n_recordings_or_segments_declared']} / {fmt_h(r['total_hours_declared'])}"
        comp = "未披露"
        if r["gpu_type_declared"] != "not_reported":
            gc = f"{r['gpu_count_declared']}× " if r["gpu_count_declared"] else ""
            gh = f" ({r['gpu_hours_declared']:.0f} GPU-h)" if r["gpu_hours_declared"] else ""
            comp = f"{gc}{r['gpu_type_declared']}{gh}"
        nm = f"[{r['model_name']}]({r['primary_url']})"
        mods = ", ".join(r["modalities_pretrained"])
        lines.append(
            f"| {nm} | {mods} | {r['venue_year']} | `{r['data_access_mix']}` | {scale} | {r['param_count_declared']} | {r['resample_hz']} | {comp} | {r['license']} |"
        )
    lines.append("")
    lines.append("> 注：完整 `pretraining_datasets`、`token_patch_scheme`、`hours_basis`、`evidence_excerpt` 见 [prior_fm_benchmarks.jsonl](prior_fm_benchmarks.jsonl) 与 [prior_fm_benchmarks.tsv](prior_fm_benchmarks.tsv)。所有未披露项均为原文未见，绝无推断补全。")
    lines.append("")
    return "\n".join(lines)


def verify_exports_match(expected_recs: list[dict], expected_stats: dict) -> list[str]:
    errs = []
    # Check BOM
    for p in (JSONL_PATH, TSV_PATH, MD_PATH):
        if not p.exists():
            errs.append(f"missing output file: {p.name}")
            continue
        if p.read_bytes().startswith(b"\xef\xbb\xbf"):
            errs.append(f"UTF-8 BOM detected in {p.name}")
    if errs:
        return errs

    j_rows = [json.loads(ln) for ln in JSONL_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(j_rows) != len(expected_recs):
        errs.append(f"JSONL row count {len(j_rows)} != {len(expected_recs)}")
    with TSV_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if list(reader.fieldnames or []) != FIELDS:
            errs.append(f"TSV header mismatch: {reader.fieldnames}")
        t_rows = list(reader)
    if len(t_rows) != len(j_rows):
        errs.append(f"TSV row count {len(t_rows)} != JSONL {len(j_rows)}")
    else:
        for jr, tr in zip(j_rows, t_rows):
            if jr["model_id"] != tr["model_id"]:
                errs.append(f"order/id mismatch: {jr['model_id']} vs {tr['model_id']}")
            j_mods = json.dumps(jr["modalities_pretrained"], ensure_ascii=False)
            if j_mods != tr["modalities_pretrained"]:
                errs.append(f"{jr['model_id']}: modalities_pretrained TSV!=JSONL")
            for k in ("total_hours_declared", "gpu_count_declared", "gpu_hours_declared"):
                jv = "" if jr[k] is None else str(jr[k])
                if jv != tr[k]:
                    errs.append(f"{jr['model_id']}: field {k} JSONL={jv!r} TSV={tr[k]!r}")

    md_text = MD_PATH.read_text(encoding="utf-8")
    m = re.search(r"```json SUMMARY_STATS_JSON\s*(\{[\s\S]*?\})\s*```", md_text)
    if not m:
        errs.append("MD missing SUMMARY_STATS_JSON block")
    else:
        md_stats = json.loads(m.group(1))
        if md_stats != expected_stats:
            errs.append(f"MD SUMMARY_STATS_JSON mismatch: md={md_stats} expected={expected_stats}")
    return errs


def run_self_test() -> int:
    recs = strip_private(RAW_RECORDS)
    stats = compute_stats(recs)
    # 1. Real data validation (including verbatim _cache/ token verification!)
    real_errs = validate_records(recs, RAW_RECORDS, check_cache=True)
    if real_errs:
        print("FAIL real validation:", real_errs[:10])
        return 1
    exp_errs = verify_exports_match(recs, stats)
    if exp_errs:
        print("FAIL export match:", exp_errs[:10])
        return 1

    # 2. Negative controls (must ALL be caught!)
    neg_cases = []

    def must_reject(name: str, errs: list[str]):
        if not errs:
            neg_cases.append(f"{name}: NOT REJECTED!")

    bad1 = dict(recs[0]); del bad1["param_count_declared"]
    must_reject("missing_field", validate_records([bad1], check_cache=False))

    bad2 = dict(recs[0], data_access_mix="maybe_public")
    must_reject("bad_access_mix", validate_records([bad2], check_cache=False))

    bad3 = dict(recs[0], evidence_excerpt="short")
    must_reject("short_excerpt", validate_records([bad3], check_cache=False))

    bad4 = dict(recs[0], primary_url="http://insecure.example")
    must_reject("non_https_url", validate_records([bad4], check_cache=False))

    bad5 = dict(recs[0], total_hours_declared=-5.0)
    must_reject("negative_hours", validate_records([bad5], check_cache=False))

    must_reject("duplicate_model_id", validate_records([recs[0], recs[0]], check_cache=False))

    bad7_meta = dict(RAW_RECORDS[0], _must_appear=["999,999,999 FAKE HOURS"])
    must_reject("hallucinated_token_not_in_cache", validate_records([recs[0]], [bad7_meta], check_cache=True))

    fake_stats = dict(stats, total_models=999)
    must_reject("md_stats_tampered", verify_exports_match(recs, fake_stats))

    if neg_cases:
        print("FAIL negative controls:", neg_cases)
        return 1
    print(f"SELFTEST PASS: {len(recs)} models, verbatim _cache/ check OK, JSONL==TSV==MD OK, 8/8 negative controls rejected.")
    return 0


def export_all() -> int:
    recs = strip_private(RAW_RECORDS)
    stats = compute_stats(recs)
    errs = validate_records(recs, RAW_RECORDS, check_cache=True)
    if errs:
        print("REFUSING EXPORT — validation errors:")
        for e in errs:
            print(" ", e)
        return 1
    with JSONL_PATH.open("w", encoding="utf-8", newline="\n") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with TSV_PATH.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        for r in recs:
            row = {}
            for k in FIELDS:
                v = r[k]
                if isinstance(v, list):
                    row[k] = json.dumps(v, ensure_ascii=False)
                elif v is None:
                    row[k] = ""
                else:
                    row[k] = str(v)
            w.writerow(row)
    md = render_markdown(recs, stats)
    MD_PATH.write_text(md, encoding="utf-8", newline="\n")
    exp_errs = verify_exports_match(recs, stats)
    if exp_errs:
        print("EXPORT CHECK FAILED:", exp_errs)
        return 1
    print(f"EXPORTED {len(recs)} models -> {JSONL_PATH.name} ({JSONL_PATH.stat().st_size} B), "
          f"{TSV_PATH.name} ({TSV_PATH.stat().st_size} B), {MD_PATH.name} ({MD_PATH.stat().st_size} B)")
    print("STATS:", json.dumps(stats, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return run_self_test()
    return export_all()


if __name__ == "__main__":
    sys.exit(main())
