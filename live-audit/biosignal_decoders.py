# -*- coding: utf-8 -*-
"""Production-grade pure-Python/NumPy/SciPy/h5py/pandas/pyarrow binary biosignal decoders.

Zero dependency on mne, wfdb, or pyedflib. Designed for MultiBioSignal Round 3
live download & waveform verification audit.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import struct
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import h5py
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import scipy.io
import scipy.io.wavfile

__all__ = [
    "PHYSIOLOGICAL_MODALITIES",
    "classify_channel_modality",
    "compute_signal_qc",
    "decode_edf_bdf",
    "decode_brainvision",
    "decode_eeglab_set",
    "decode_wfdb_hea",
    "decode_hdf5",
    "decode_mat",
    "decode_fif_header",
    "decode_gdf",
    "decode_wav",
    "decode_tabular_or_text",
    "decode_any",
    "verify_l4_waveform_sync",
]

INT24_MIN = -(1 << 23)  # -8388608
INT24_MAX = (1 << 23) - 1  # 8388607
MAX_DECODE_BYTES = 30 * 1024 * 1024  # 30 MB per file stratified decode cap
MAX_EDF_RECORDS = 60

PHYSIOLOGICAL_MODALITIES = frozenset(
    {
        "EEG",
        "ECG",
        "EMG",
        "EOG",
        "EYE_TRACK",
        "MEG",
        "FNIRS",
        "PPG",
        "RESP",
        "GSR_EDA",
        "TEMP",
        "ACC_IMU",
        "ABP_BP",
        "SPO2",
        "AUDIO",
    }
)


# ---------------------------------------------------------------------------
# Helpers: hashing, JSON safety, stratified slicing
# ---------------------------------------------------------------------------


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return f


def _base_result(
    path: Path,
    fmt: str,
    *,
    ok: bool = False,
    error: Optional[str] = None,
    file_bytes: Optional[int] = None,
    sha256: Optional[str] = None,
) -> Dict[str, Any]:
    if file_bytes is None:
        file_bytes = path.stat().st_size if path.exists() and path.is_file() else 0
    if sha256 is None:
        sha256 = _sha256_file(path) if path.exists() and path.is_file() else ""
    return {
        "ok": bool(ok),
        "format": fmt,
        "file_bytes": int(file_bytes),
        "sha256": sha256,
        "n_channels": 0,
        "channel_names": [],
        "sampling_rate_hz": None,
        "n_samples": 0,
        "duration_sec": None,
        "signal_qc": None,
        "modalities_detected": [],
        "warnings": [],
        "error": error,
        "metadata": {},
    }


def _stratified_spans(total: int, max_items: int) -> List[Tuple[int, int]]:
    """Return sorted non-overlapping (start, count) spans covering start/middle/end."""
    if total <= 0 or max_items <= 0:
        return []
    if total <= max_items:
        return [(0, total)]
    if max_items < 3:
        return [(0, max_items)]
    c1 = max_items // 3
    c2 = max_items // 3
    c3 = max_items - c1 - c2
    mid_start = max(c1, (total // 2) - (c2 // 2))
    end_start = max(mid_start + c2, total - c3)
    spans = [
        (0, c1),
        (mid_start, min(c2, end_start - mid_start)),
        (end_start, total - end_start),
    ]
    # Merge adjacent/overlapping and drop empty
    merged: List[Tuple[int, int]] = []
    for s, cnt in spans:
        if cnt <= 0:
            continue
        if merged and s <= merged[-1][0] + merged[-1][1]:
            prev_s, prev_c = merged[-1]
            new_end = max(prev_s + prev_c, s + cnt)
            merged[-1] = (prev_s, new_end - prev_s)
        else:
            merged.append((s, cnt))
    return merged


def _decode_int24_le(raw: bytes) -> np.ndarray:
    """Decode packed 24-bit signed little-endian integers (exact two's complement)."""
    if len(raw) == 0:
        return np.empty(0, dtype=np.int32)
    if len(raw) % 3 != 0:
        raise ValueError(f"24-bit buffer length {len(raw)} is not a multiple of 3")
    b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
    vals = (
        b[:, 0].astype(np.int32)
        | (b[:, 1].astype(np.int32) << 8)
        | (b[:, 2].astype(np.int32) << 16)
    )
    return np.where(vals >= 0x800000, vals - 0x1000000, vals).astype(np.int32)


def _modalities_from_names(channel_names: Sequence[str]) -> List[str]:
    mods = {classify_channel_modality(ch) for ch in channel_names}
    phys = sorted(m for m in mods if m in PHYSIOLOGICAL_MODALITIES)
    if phys:
        return phys
    return sorted(mods)


# ---------------------------------------------------------------------------
# Channel Modality Classification
# ---------------------------------------------------------------------------

_RE_TRIG = re.compile(
    r"(?:^|[\s_\-/])(edf\s*annotations?|bdf\s*annotations?|annotations?|status|sti\s*\d*|trig(?:ger)?\w*|marker\w*|event(?:\s*marker)?|sync\w*|din\d*|digital\w*|pulse[_\s-]?sync)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_MEG = re.compile(
    r"(?:^|[\s_\-/])(meg[\s_\-]?\d+\w*|meg|m[lrz][cfopt]\d{2,3}|grad[\s_\-]?\d+|opm[\s_\-]?\d+)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_FNIRS = re.compile(
    r"(?:^|[\s_\-/])(f?nirs\w*|hbo\d*|hbr\d*|hbt\d*|oxy[\s_\-]?hb\w*|deoxy[\s_\-]?hb\w*|s\d{1,2}[_\-]d\d{1,2}(?:[\s_\-]?(?:hbo|hbr|\d{3}nm?))?)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_EYE_TRACK = re.compile(
    r"(?:^|[\s_\-/])("
    r"[lr][-_]?gaze(?:[-_]?[xy0-9a-z]*)?|"
    r"gaze(?:[-_\s]?[xy0-9a-z]*)?|"
    r"pupil(?:[-_\s]?[0-9a-z_]*)?|"
    r"eye[-_\s]?track\w*|"
    r"eye[-_\s]?[xy]|"
    r"[xy]pos[-_](?:left|right|l|r)|"
    r"(?:left|right)[-_][xy]pos|"
    r"[lr][-_]area"
    r")(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_EOG = re.compile(
    r"(?:^|[\s_\-/])(h?eog\w*|v?eog\w*|l?eog\w*|r?eog\w*|eog[0-9a-z_-]*|loc|roc|e1[\-_/]m[12]|e2[\-_/]m[12]|e1[\-_/]a[12]|e2[\-_/]a[12]|eye[\s_\-]?mov\w*)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_EMG = re.compile(
    r"(?:^|[\s_\-/])(s?emg\w*|chin\d*|submental|tibialis|tib\d*|lat\d*|rat\d*|leg[\-_\s]?[lr12]?|myo\w*|biceps|triceps|flexor|extensor|masseter|deltoid|forearm|zygomatic\w*|corrugator|trapezius)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_SPO2 = re.compile(
    r"(?:^|[\s_\-/])(spo2|sao2|o2sat|osat|oxygen(?:\s*sat\w*)?|sat(?:uration)?)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_ECG = re.compile(
    r"(?:^|[\s_\-/])(ecg\w*|ekg\w*|mlii|mliii|mcl1|avr|avl|avf|v[1-6]r?|ii|iii|lead[\s_\-]?(?:i|ii|iii|1|2|3|v[1-6])|cardiac|heart[\s_\-]?rate)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_PPG = re.compile(
    r"(?:^|[\s_\-/])(ppg\w*|pleth\w*|bvp\w*|photopleth\w*|pulse(?:[\s_\-]?ox\w*)?|finger[\s_\-]?ppg|wrist[\s_\-]?ppg|ear[\s_\-]?ppg)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_ABP = re.compile(
    r"(?:^|[\s_\-/])(abp\w*|art\d*|ibp\w*|nibp\w*|sbp|dbp|mbp|map|cvp|pap|icp|blood[\s_\-]?pressure|arterial|radial|femoral|aorta)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_RESP = re.compile(
    r"(?:^|[\s_\-/])(resp\w*|airflow|flow|nasal|oral|oro[\-\s]?nasal|thermistor|thorax|thor\d*|abdomen|abdo\d*|abd\d*|chest|belt|effort|rip|pflow|cannula|co2|etco2|capno\w*|breath\w*)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_GSR = re.compile(
    r"(?:^|[\s_\-/])(gsr\w*|eda\w*|scl|scr|skin[\s_\-]?cond\w*|galvanic|electrodermal)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_TEMP = re.compile(
    r"(?:^|[\s_\-/])(temp\w*|tmp\d*|tskin|tcore|tbody|temperature|rectal|skin[\s_\-]?temp\w*|body[\s_\-]?temp\w*)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_ACC = re.compile(
    r"(?:^|[\s_\-/])(acc(?:el\w*)?[xyz0-9_-]*|gyro\w*|imu\w*|mag(?:net\w*)?[xyz0-9_-]*|ax|ay|az|gx|gy|gz|actigraph\w*|linear[\s_\-]?acc\w*)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_AUDIO = re.compile(
    r"(?:^|[\s_\-/])(audio\w*|mic(?:rophone)?\d*|speech|voice|sound\d*|snore\w*|pcg\w*|phono\w*|stethoscope|acoustic\w*)(?:$|[\s_\-/])",
    re.IGNORECASE,
)

_RE_EEG_PREFIX = re.compile(
    r"^\s*(?:eeg|seeg|ieeg|ecog)(?:[\s_\-:/].*|\d.*|$)",
    re.IGNORECASE,
)

# Standard 10-20 / 10-10 / 10-5 EEG electrode labels (unipolar or bipolar montage)
_EEG_ELECTRODE_ATOM = (
    r"(?:fp[12z]|af[1-8z]|f[1-9z]|f10|ft[7-9]|ft10|fc[1-6z]|"
    r"c[1-6z]|t[3-9]|t10|tp[7-9]|tp10|cp[1-6z]|"
    r"p[1-9z]|p10|po[1-9z]|po10|o[12z]|iz|a[12]|m[12]|"
    r"aff\w*|ffc\w*|fcc\w*|ccp\w*|cpp\w*|ppo\w*|oi[12]|nfp\w*|cz|fz|pz|oz)"
)
_RE_EEG_ELECTRODE = re.compile(
    rf"^\s*(?:eeg[\s_\-]*)?{_EEG_ELECTRODE_ATOM}(?:[\s_\-/]+(?:{_EEG_ELECTRODE_ATOM}|ref|avg|gnd|le|ar|car))?\s*$",
    re.IGNORECASE,
)
_RE_EEG_BIPOLAR_GENERIC = re.compile(
    r"(?:^|[\s_\-/])(eeg\w*|seeg\w*|ieeg\w*|ecog\w*)(?:$|[\s_\-/])",
    re.IGNORECASE,
)


def classify_channel_modality(ch_name: str) -> str:
    """Reliably classify a biosignal channel name into a standard modality enum."""
    if not ch_name or not isinstance(ch_name, str):
        return "OTHER"
    raw = ch_name.strip()
    if not raw:
        return "OTHER"

    # 1. Explicit annotation / trigger / marker tracks first
    if _RE_TRIG.search(raw):
        return "TRIG_MARKER"

    # 2. Explicit EEG/iEEG/sEEG/ECoG prefix (e.g. "EEG T4-T6", "EEG Fpz-Cz")
    if _RE_EEG_PREFIX.match(raw):
        return "EEG"

    # 3. MEG / fNIRS / Eye-tracking / EOG / other physiological modalities
    if _RE_MEG.search(raw):
        return "MEG"
    if _RE_FNIRS.search(raw):
        return "FNIRS"
    if _RE_EYE_TRACK.search(raw):
        return "EYE_TRACK"
    if _RE_EOG.search(raw):
        return "EOG"
    if _RE_EMG.search(raw):
        return "EMG"
    if _RE_SPO2.search(raw):
        return "SPO2"
    if _RE_PPG.search(raw):
        return "PPG"
    if _RE_ABP.search(raw):
        return "ABP_BP"
    if _RE_RESP.search(raw):
        return "RESP"
    if _RE_GSR.search(raw):
        return "GSR_EDA"
    if _RE_TEMP.search(raw):
        return "TEMP"
    if _RE_ACC.search(raw):
        return "ACC_IMU"
    if _RE_AUDIO.search(raw):
        return "AUDIO"

    # 4. ECG (include exact Lead "I" plus standard 12-lead / Holter / ECG / EKG names)
    if raw == "I" or _RE_ECG.search(raw):
        return "ECG"

    # 5. Standard EEG electrodes (10-20 / 10-10 / 10-5) or embedded EEG token (e.g. BIS/EEG1_WAV)
    if _RE_EEG_ELECTRODE.match(raw) or _RE_EEG_BIPOLAR_GENERIC.search(raw):
        return "EEG"

    return "OTHER"


# ---------------------------------------------------------------------------
# Signal Quality Control
# ---------------------------------------------------------------------------


def _as_channel_list(
    data: Union[np.ndarray, Sequence[np.ndarray]],
) -> List[np.ndarray]:
    if isinstance(data, np.ndarray):
        if data.ndim == 0:
            return []
        if data.ndim == 1:
            return [data]
        if data.ndim == 2:
            return [data[i] for i in range(data.shape[0])]
        # Flatten trailing axes into samples: (C, ...)
        return [data[i].reshape(-1) for i in range(data.shape[0])]
    return [np.asarray(ch).reshape(-1) for ch in data]


def compute_signal_qc(
    data_2d: Union[np.ndarray, Sequence[np.ndarray]],
    channel_names: Sequence[str],
    dig_data: Optional[Union[np.ndarray, Sequence[np.ndarray]]] = None,
    dig_min: Optional[Union[float, Sequence[Optional[float]]]] = None,
    dig_max: Optional[Union[float, Sequence[Optional[float]]]] = None,
    per_channel_fs: Optional[Sequence[Optional[float]]] = None,
    per_channel_duration: Optional[Sequence[Optional[float]]] = None,
) -> Dict[str, Any]:
    """Compute comprehensive per-channel and aggregate biosignal QC metrics."""
    ch_arrays = _as_channel_list(data_2d)
    n_ch = len(ch_arrays)
    names = list(channel_names)
    if len(names) < n_ch:
        names.extend(f"Ch{i + 1}" for i in range(len(names), n_ch))
    names = names[:n_ch]

    dig_arrays: Optional[List[np.ndarray]] = (
        _as_channel_list(dig_data) if dig_data is not None else None
    )

    def _bound_for(bound: Any, idx: int) -> Optional[float]:
        if bound is None:
            return None
        if isinstance(bound, (int, float, np.number)):
            return float(bound)
        if idx < len(bound) and bound[idx] is not None:
            return float(bound[idx])
        return None

    total_samples = 0
    total_nan_inf = 0
    total_clip_checked = 0
    total_clipped = 0
    flatline_channels: List[str] = []
    all_zero_channels: List[str] = []
    int24_min_sentinel_detected = False
    rms_values: List[float] = []
    ptp_values: List[float] = []
    non_trivial_channels_count = 0
    per_channel: List[Dict[str, Any]] = []

    for i in range(n_ch):
        ch_name = str(names[i])
        arr = np.asarray(ch_arrays[i], dtype=np.float64).reshape(-1)
        n_samp = int(arr.size)
        total_samples += n_samp

        if n_samp == 0:
            per_channel.append(
                {
                    "name": ch_name,
                    "modality": classify_channel_modality(ch_name),
                    "n_samples": 0,
                    "fs_hz": _safe_float(per_channel_fs[i]) if per_channel_fs and i < len(per_channel_fs) else None,
                    "duration_sec": _safe_float(per_channel_duration[i]) if per_channel_duration and i < len(per_channel_duration) else None,
                    "nan_inf_frac": 1.0,
                    "clipped_frac": 0.0,
                    "is_flatline": True,
                    "is_all_zero": False,
                    "int24_min_sentinel": False,
                    "rms": 0.0,
                    "ptp": 0.0,
                    "active": False,
                }
            )
            flatline_channels.append(ch_name)
            continue

        finite_mask = np.isfinite(arr)
        n_finite = int(np.count_nonzero(finite_mask))
        n_bad = n_samp - n_finite
        total_nan_inf += n_bad
        ch_nan_frac = float(n_bad / n_samp)

        ch_int24 = False
        if dig_arrays is not None and i < len(dig_arrays):
            d_arr = np.asarray(dig_arrays[i]).reshape(-1)
            if d_arr.size > 0 and np.any(d_arr == INT24_MIN):
                ch_int24 = True
        else:
            d_arr = None

        if not ch_int24 and n_finite > 0:
            if np.any(arr[finite_mask] == float(INT24_MIN)):
                ch_int24 = True

        if ch_int24:
            int24_min_sentinel_detected = True

        # Clipping computation
        dmin = _bound_for(dig_min, i)
        dmax = _bound_for(dig_max, i)
        ch_clipped = 0
        ch_clip_denom = 0
        if d_arr is not None and d_arr.size > 0:
            ch_clip_denom = int(d_arr.size)
            clip_mask = np.zeros(d_arr.size, dtype=bool)
            if dmin is not None and dmax is not None and dmax > dmin:
                clip_mask |= (d_arr <= dmin) | (d_arr >= dmax)
            clip_mask |= d_arr == INT24_MIN
            ch_clipped = int(np.count_nonzero(clip_mask))
        elif dmin is not None and dmax is not None and dmax > dmin and n_finite > 0:
            fin_vals = arr[finite_mask]
            ch_clip_denom = n_finite
            clip_mask = (fin_vals <= dmin) | (fin_vals >= dmax) | (fin_vals == float(INT24_MIN))
            ch_clipped = int(np.count_nonzero(clip_mask))
        elif ch_int24 and n_finite > 0:
            fin_vals = arr[finite_mask]
            ch_clip_denom = n_finite
            ch_clipped = int(np.count_nonzero(fin_vals == float(INT24_MIN)))

        total_clipped += ch_clipped
        total_clip_checked += ch_clip_denom if ch_clip_denom > 0 else n_samp
        ch_clip_frac = float(ch_clipped / ch_clip_denom) if ch_clip_denom > 0 else 0.0

        if n_finite == 0:
            ch_std = 0.0
            ch_ptp = 0.0
            ch_rms = 0.0
            is_zero = False
            is_flat = True
        else:
            fin_vals = arr[finite_mask]
            ch_std = float(np.std(fin_vals))
            ch_ptp = float(np.max(fin_vals) - np.min(fin_vals))
            ch_rms = float(np.sqrt(np.mean(fin_vals * fin_vals)))
            if not math.isfinite(ch_rms):
                ch_rms = 0.0
            if not math.isfinite(ch_ptp):
                ch_ptp = 0.0
            is_zero = bool(np.all(fin_vals == 0.0))
            is_flat = bool(n_finite < 2 or ch_std == 0.0 or ch_ptp < 1e-12)
            rms_values.append(ch_rms)
            ptp_values.append(ch_ptp)

        if is_flat:
            flatline_channels.append(ch_name)
        if is_zero:
            all_zero_channels.append(ch_name)

        is_active = bool(
            n_finite >= 2
            and not is_flat
            and not is_zero
            and ch_nan_frac < 0.5
            and ch_clip_frac < 0.5
            and ch_rms > 0.0
        )
        if is_active:
            non_trivial_channels_count += 1

        per_channel.append(
            {
                "name": ch_name,
                "modality": classify_channel_modality(ch_name),
                "n_samples": n_samp,
                "fs_hz": _safe_float(per_channel_fs[i]) if per_channel_fs and i < len(per_channel_fs) else None,
                "duration_sec": _safe_float(per_channel_duration[i]) if per_channel_duration and i < len(per_channel_duration) else None,
                "nan_inf_frac": round(ch_nan_frac, 6),
                "clipped_frac": round(ch_clip_frac, 6),
                "is_flatline": is_flat,
                "is_all_zero": is_zero,
                "int24_min_sentinel": ch_int24,
                "rms": round(ch_rms, 6),
                "ptp": round(ch_ptp, 6),
                "active": is_active,
            }
        )

    nan_inf_frac = float(total_nan_inf / total_samples) if total_samples > 0 else 1.0
    clipped_frac = float(total_clipped / total_clip_checked) if total_clip_checked > 0 else 0.0

    if rms_values:
        rms_min = float(np.min(rms_values))
        rms_median = float(np.median(rms_values))
        rms_max = float(np.max(rms_values))
        ptp_min = float(np.min(ptp_values))
        ptp_median = float(np.median(ptp_values))
        ptp_max = float(np.max(ptp_values))
    else:
        rms_min = rms_median = rms_max = 0.0
        ptp_min = ptp_median = ptp_max = 0.0

    # Determine overall qc_status
    if n_ch == 0 or total_samples == 0 or non_trivial_channels_count == 0 or nan_inf_frac >= 0.5:
        qc_status = "unusable_empty_or_corrupt"
    elif (
        nan_inf_frac >= 0.1
        or clipped_frac >= 0.1
        or int24_min_sentinel_detected
        or (len(flatline_channels) / n_ch >= 0.5)
        or (len(all_zero_channels) / n_ch >= 0.5)
    ):
        qc_status = "severe_artifacts"
    elif (
        nan_inf_frac > 0.0
        or clipped_frac > 0.005
        or len(flatline_channels) > 0
        or len(all_zero_channels) > 0
    ):
        qc_status = "minor_warnings"
    else:
        qc_status = "clean"

    return {
        "n_channels_checked": n_ch,
        "total_samples_checked": int(total_samples),
        "nan_inf_frac": round(nan_inf_frac, 6),
        "flatline_channels": flatline_channels,
        "all_zero_channels": all_zero_channels,
        "clipped_frac": round(clipped_frac, 6),
        "int24_min_sentinel_detected": bool(int24_min_sentinel_detected),
        "rms_min": round(rms_min, 6),
        "rms_median": round(rms_median, 6),
        "rms_max": round(rms_max, 6),
        "ptp_min": round(ptp_min, 6),
        "ptp_median": round(ptp_median, 6),
        "ptp_max": round(ptp_max, 6),
        "non_trivial_channels_count": int(non_trivial_channels_count),
        "qc_status": qc_status,
        "per_channel": per_channel,
    }


# ---------------------------------------------------------------------------
# 1. EDF / EDF+ / BDF / BDF+ Decoder
# ---------------------------------------------------------------------------


def _parse_edf_num(raw: bytes, kind: str = "float") -> float:
    s = raw.decode("latin-1", errors="replace").strip()
    if not s:
        raise ValueError("empty numeric header field")
    return float(int(s)) if kind == "int" else float(s)


def decode_edf_bdf(path: Union[str, Path]) -> Dict[str, Any]:
    """Decode EDF, EDF+, BDF, and BDF+ files with full header parsing & stratified signal QC."""
    p = Path(path)
    res = _base_result(p, "EDF")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res

    file_bytes = res["file_bytes"]
    if file_bytes < 256:
        res["error"] = f"Truncated EDF/BDF main header ({file_bytes} < 256 bytes)"
        return res

    try:
        with p.open("rb") as f:
            hdr = f.read(256)
            version_raw = hdr[0:8]
            is_bdf = version_raw == b"\xffBIOSEMI"
            is_edf = version_raw.startswith(b"0") and version_raw.strip() == b"0"
            if not (is_edf or is_bdf):
                res["error"] = f"Invalid EDF/BDF magic bytes: {version_raw!r}"
                return res

            reserved = hdr[192:236].decode("latin-1", errors="replace").strip()
            if is_bdf:
                fmt = "BDF+" if reserved.upper().startswith("BDF+") else "BDF"
            else:
                fmt = "EDF+" if reserved.upper().startswith("EDF+") else "EDF"
            res["format"] = fmt

            try:
                header_bytes = int(hdr[184:192].decode("latin-1").strip())
                num_records = int(hdr[236:244].decode("latin-1").strip())
                rec_dur = float(hdr[244:252].decode("latin-1").strip())
                ns = int(hdr[252:256].decode("latin-1").strip())
            except Exception as exc:
                res["error"] = f"Corrupt EDF/BDF numeric main header field: {exc}"
                return res

            if ns <= 0 or ns > 10000:
                res["error"] = f"Invalid EDF/BDF signal count ns={ns}"
                return res
            if rec_dur < 0 or not math.isfinite(rec_dur):
                res["error"] = f"Invalid EDF/BDF record duration: {rec_dur}"
                return res

            expected_hdr_bytes = 256 + ns * 256
            if header_bytes < expected_hdr_bytes:
                res["error"] = (
                    f"Corrupt EDF/BDF header_bytes={header_bytes} < expected {expected_hdr_bytes}"
                )
                return res
            if header_bytes != expected_hdr_bytes:
                res["warnings"].append(
                    f"header_bytes_nonstandard:{header_bytes}!={expected_hdr_bytes}"
                )
            if file_bytes < header_bytes:
                res["error"] = f"Truncated EDF/BDF signal header ({file_bytes} < {header_bytes} bytes)"
                return res

            sig_hdr = f.read(ns * 256)
            if len(sig_hdr) != ns * 256:
                res["error"] = "Truncated EDF/BDF signal header bytes"
                return res

            pos = 0

            def _take_fields(width: int) -> List[str]:
                nonlocal pos
                out = [
                    sig_hdr[pos + i * width : pos + (i + 1) * width]
                    .decode("latin-1", errors="replace")
                    .strip()
                    for i in range(ns)
                ]
                pos += ns * width
                return out

            labels = _take_fields(16)
            transducers = _take_fields(80)
            phys_dims = _take_fields(8)
            phys_min_raw = _take_fields(8)
            phys_max_raw = _take_fields(8)
            dig_min_raw = _take_fields(8)
            dig_max_raw = _take_fields(8)
            prefilters = _take_fields(80)
            spr_raw = _take_fields(8)
            _take_fields(32)  # reserved per signal

            try:
                phys_mins = [float(x) for x in phys_min_raw]
                phys_maxs = [float(x) for x in phys_max_raw]
                dig_mins = [float(x) for x in dig_min_raw]
                dig_maxs = [float(x) for x in dig_max_raw]
                sprs = [int(x) for x in spr_raw]
            except Exception as exc:
                res["error"] = f"Corrupt EDF/BDF signal header numeric field: {exc}"
                return res

            if any(s < 0 for s in sprs) or sum(sprs) <= 0:
                res["error"] = f"Invalid samples_per_record in EDF/BDF header: {sprs[:10]}"
                return res

            bps = 3 if is_bdf else 2
            record_bytes = sum(sprs) * bps
            data_bytes_actual = file_bytes - header_bytes

            if num_records == -1:
                inferred = data_bytes_actual // record_bytes
                if inferred <= 0:
                    res["error"] = (
                        f"EDF/BDF num_records=-1 and data payload ({data_bytes_actual} B) < 1 record ({record_bytes} B)"
                    )
                    return res
                rem = data_bytes_actual % record_bytes
                num_records = int(inferred)
                res["warnings"].append(f"num_records_inferred_from_file_size:{num_records}")
                if rem != 0:
                    res["warnings"].append(f"trailing_partial_record_bytes:{rem}")
            elif num_records < -1 or num_records == 0:
                res["error"] = f"Invalid EDF/BDF num_records={num_records}"
                return res
            else:
                expected_data_bytes = num_records * record_bytes
                if data_bytes_actual < expected_data_bytes:
                    res["error"] = (
                        f"Truncated EDF/BDF data payload: actual {data_bytes_actual} B < expected {expected_data_bytes} B ({num_records} records)"
                    )
                    return res
                if data_bytes_actual > expected_data_bytes:
                    res["warnings"].append(
                        f"trailing_extra_bytes:{data_bytes_actual - expected_data_bytes}"
                    )

            # Separate EDF/BDF Annotation channels from signal channels
            sig_indices: List[int] = []
            annot_channels: List[str] = []
            for idx, lbl in enumerate(labels):
                low = lbl.strip().lower()
                if low in ("edf annotations", "bdf annotations") or "annotations" in low:
                    annot_channels.append(lbl)
                else:
                    sig_indices.append(idx)

            res["metadata"] = {
                "patient_id": hdr[8:88].decode("latin-1", errors="replace").strip(),
                "recording_id": hdr[88:168].decode("latin-1", errors="replace").strip(),
                "start_date": hdr[168:176].decode("latin-1", errors="replace").strip(),
                "start_time": hdr[176:184].decode("latin-1", errors="replace").strip(),
                "reserved": reserved,
                "num_records": num_records,
                "record_duration_sec": rec_dur,
                "record_bytes": record_bytes,
                "annotation_channels": annot_channels,
                "phys_dims": [phys_dims[i] for i in sig_indices],
                "transducers": [transducers[i] for i in sig_indices],
                "prefilters": [prefilters[i] for i in sig_indices],
            }

            # Annotations-only EDF+ (e.g. Sleep-EDF Hypnogram.edf)
            if not sig_indices:
                res["ok"] = True
                res["format"] = f"{fmt}_ANNOTATIONS"
                res["n_channels"] = 0
                res["channel_names"] = []
                res["duration_sec"] = round(num_records * rec_dur, 6) if rec_dur > 0 else 0.0
                res["warnings"].append("annotations_only_file")
                return res

            # Stratified record sampling (up to 60 records AND <= 30 MB decoded)
            max_recs_by_bytes = max(1, MAX_DECODE_BYTES // record_bytes)
            target_recs = min(num_records, MAX_EDF_RECORDS, max_recs_by_bytes)
            spans = _stratified_spans(num_records, target_recs)
            recs_decoded = sum(cnt for _, cnt in spans)

            # Pre-compute byte offsets of each signal within a single record
            sig_byte_offsets: List[int] = []
            off = 0
            for s in sprs:
                sig_byte_offsets.append(off)
                off += s * bps

            dig_chunks: List[List[np.ndarray]] = [[] for _ in sig_indices]
            for start_rec, count_rec in spans:
                f.seek(header_bytes + start_rec * record_bytes)
                raw_block = f.read(count_rec * record_bytes)
                if len(raw_block) != count_rec * record_bytes:
                    res["error"] = "Unexpected EOF while reading EDF/BDF records"
                    return res
                mv = memoryview(raw_block)
                for r_i in range(count_rec):
                    rec_base = r_i * record_bytes
                    for out_idx, sig_idx in enumerate(sig_indices):
                        s_off = rec_base + sig_byte_offsets[sig_idx]
                        s_len = sprs[sig_idx] * bps
                        seg = bytes(mv[s_off : s_off + s_len])
                        if is_bdf:
                            dig_chunks[out_idx].append(_decode_int24_le(seg))
                        else:
                            dig_chunks[out_idx].append(np.frombuffer(seg, dtype="<i2"))

        dig_list: List[np.ndarray] = [
            np.concatenate(chunks) if chunks else np.empty(0, dtype=np.int32)
            for chunks in dig_chunks
        ]
        phys_list: List[np.ndarray] = []
        sig_names: List[str] = []
        sig_dmins: List[float] = []
        sig_dmaxs: List[float] = []
        per_ch_fs: List[Optional[float]] = []
        per_ch_dur: List[Optional[float]] = []

        total_dur = float(num_records * rec_dur) if rec_dur > 0 else None
        for out_idx, sig_idx in enumerate(sig_indices):
            lbl = labels[sig_idx]
            sig_names.append(lbl)
            dmin = dig_mins[sig_idx]
            dmax = dig_maxs[sig_idx]
            pmin = phys_mins[sig_idx]
            pmax = phys_maxs[sig_idx]
            sig_dmins.append(dmin)
            sig_dmaxs.append(dmax)

            dig_arr = dig_list[out_idx]
            if dmax == dmin:
                res["warnings"].append(
                    f"channel_{lbl}_dig_max_equals_dig_min:{dmin}"
                )
                phys_arr = dig_arr.astype(np.float64)
            else:
                scale = (pmax - pmin) / (dmax - dmin)
                offset = pmin - scale * dmin
                phys_arr = dig_arr.astype(np.float64) * scale + offset
            phys_list.append(phys_arr)

            fs_i = (sprs[sig_idx] / rec_dur) if rec_dur > 0 else None
            per_ch_fs.append(fs_i)
            per_ch_dur.append(total_dur)

        # Representative sampling rate: prefer mode among EEG channels if present, else mode of all signal channels
        valid_fs = [round(fs, 6) for fs in per_ch_fs if fs is not None and fs > 0]
        eeg_fs = [
            round(per_ch_fs[i], 6)
            for i, name in enumerate(sig_names)
            if per_ch_fs[i] is not None
            and per_ch_fs[i] > 0
            and classify_channel_modality(name) == "EEG"
        ]
        pool_fs = eeg_fs if eeg_fs else valid_fs
        if pool_fs:
            counts: Dict[float, int] = {}
            for val in pool_fs:
                counts[val] = counts.get(val, 0) + 1
            primary_fs = max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
        else:
            primary_fs = None

        primary_spr = max(
            (sprs[sig_indices[i]] for i in range(len(sig_indices))),
            default=0,
        )
        if primary_fs is not None and rec_dur > 0:
            matching_sprs = [
                sprs[sig_indices[i]]
                for i in range(len(sig_indices))
                if per_ch_fs[i] is not None and abs(per_ch_fs[i] - primary_fs) < 1e-4
            ]
            if matching_sprs:
                primary_spr = matching_sprs[0]

        qc = compute_signal_qc(
            phys_list,
            sig_names,
            dig_data=dig_list,
            dig_min=sig_dmins,
            dig_max=sig_dmaxs,
            per_channel_fs=per_ch_fs,
            per_channel_duration=per_ch_dur,
        )

        res["ok"] = True
        res["n_channels"] = len(sig_names)
        res["channel_names"] = sig_names
        res["sampling_rate_hz"] = _safe_float(primary_fs)
        res["n_samples"] = int(num_records * primary_spr)
        res["duration_sec"] = round(total_dur, 6) if total_dur is not None else None
        res["signal_qc"] = qc
        res["modalities_detected"] = _modalities_from_names(sig_names)
        res["metadata"]["records_decoded"] = recs_decoded
        res["metadata"]["per_channel_fs"] = {
            sig_names[i]: _safe_float(per_ch_fs[i]) for i in range(len(sig_names))
        }
        return res
    except Exception as exc:
        res["error"] = f"EDF/BDF decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 2. BrainVision (.vhdr + .eeg + .vmrk) Decoder
# ---------------------------------------------------------------------------


def _parse_brainvision_ini(text: str) -> Dict[str, Dict[str, str]]:
    """Case-insensitive INI parser tolerant of BrainVision banner lines & ';' comments."""
    sections: Dict[str, Dict[str, str]] = {}
    current: Optional[str] = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip().lower()
            sections.setdefault(current, {})
            continue
        if current is None:
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            sections[current][k.strip().lower()] = v.strip()
    return sections


def _resolve_companion_in_dir(parent: Path, declared_name: str) -> Tuple[Optional[Path], bool]:
    """Resolve a BrainVision/EEGLAB companion strictly inside parent directory."""
    if not declared_name:
        return None, False
    # Clean Windows/POSIX path separators to stay strictly inside parent
    base = declared_name.replace("\\", "/").split("/")[-1].strip()
    if not base or base in (".", ".."):
        return None, False
    exact = parent / base
    if exact.exists() and exact.is_file():
        return exact, False
    # Case-insensitive match inside parent (common across Linux/Windows BIDS exports)
    low = base.lower()
    for child in parent.iterdir():
        if child.is_file() and child.name.lower() == low:
            return child, True
    return None, False


def decode_brainvision(vhdr_path: Union[str, Path]) -> Dict[str, Any]:
    """Decode BrainVision .vhdr + companion .eeg + .vmrk with strict integrity & signal QC."""
    p = Path(vhdr_path)
    res = _base_result(p, "BrainVision")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res

    try:
        raw_bytes = p.read_bytes()
        if not raw_bytes:
            res["error"] = "Empty .vhdr file"
            return res
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("cp1252", errors="replace")
            res["warnings"].append("vhdr_decoded_cp1252")

        sections = _parse_brainvision_ini(text)
        common = sections.get("common infos", {})
        if not common:
            res["error"] = "Missing [Common Infos] section in .vhdr"
            return res

        data_file_decl = common.get("datafile", "")
        marker_file_decl = common.get("markerfile", "")
        data_format = common.get("dataformat", "BINARY").upper()
        data_orient = common.get("dataorientation", "MULTIPLEXED").upper()

        try:
            n_channels = int(common["numberofchannels"])
            sampling_interval_us = float(common["samplinginterval"])
        except Exception as exc:
            res["error"] = f"Missing/invalid NumberOfChannels or SamplingInterval in .vhdr: {exc}"
            return res

        if n_channels <= 0 or sampling_interval_us <= 0 or not math.isfinite(sampling_interval_us):
            res["error"] = (
                f"Invalid BrainVision geometry: NumberOfChannels={n_channels}, SamplingInterval={sampling_interval_us}"
            )
            return res

        fs_hz = 1e6 / sampling_interval_us

        # Verify companion .eeg (DataFile), with stem fallback + explicit warning for renamed BIDS files
        if not data_file_decl:
            res["error"] = "Missing DataFile key in BrainVision [Common Infos]"
            return res
        eeg_path, ci_eeg = _resolve_companion_in_dir(p.parent, data_file_decl)
        if eeg_path is None:
            stem_eeg = p.with_suffix(".eeg")
            if stem_eeg.exists() and stem_eeg.is_file():
                eeg_path = stem_eeg
                res["warnings"].append(
                    f"vhdr_pointer_mismatch_fallback_to_stem:{data_file_decl}->{stem_eeg.name}"
                )
            else:
                res["error"] = f"Missing companion BrainVision DataFile (.eeg): {data_file_decl}"
                return res
        elif ci_eeg:
            res["warnings"].append(f"datafile_case_mismatch:{data_file_decl}->{eeg_path.name}")

        # Verify companion .vmrk (MarkerFile), with stem fallback + explicit warning
        vmrk_path = None
        if marker_file_decl:
            vmrk_path, ci_vmrk = _resolve_companion_in_dir(p.parent, marker_file_decl)
            if vmrk_path is None:
                stem_vmrk = p.with_suffix(".vmrk")
                if stem_vmrk.exists() and stem_vmrk.is_file():
                    vmrk_path = stem_vmrk
                    res["warnings"].append(
                        f"vhdr_pointer_mismatch_fallback_to_stem:{marker_file_decl}->{stem_vmrk.name}"
                    )
                else:
                    res["error"] = f"Missing companion BrainVision MarkerFile (.vmrk): {marker_file_decl}"
                    return res
            elif ci_vmrk:
                res["warnings"].append(f"markerfile_case_mismatch:{marker_file_decl}->{vmrk_path.name}")
        else:
            res["warnings"].append("no_markerfile_declared_in_vhdr")

        # Parse [Channel Infos] with \1 -> , unescape AFTER splitting
        ch_infos = sections.get("channel infos", {})
        channel_names: List[str] = []
        resolutions: List[float] = []
        units: List[str] = []
        for idx in range(1, n_channels + 1):
            val = ch_infos.get(f"ch{idx}")
            if val is None:
                channel_names.append(f"Ch{idx}")
                resolutions.append(1.0)
                units.append("")
                continue
            parts = val.split(",")
            name = parts[0].replace(r"\1", ",").strip() or f"Ch{idx}"
            res_str = parts[2].strip() if len(parts) >= 3 else ""
            unit_str = parts[3].replace(r"\1", ",").strip() if len(parts) >= 4 else ""
            try:
                resolution = float(res_str) if res_str else 1.0
            except ValueError:
                resolution = 1.0
                res["warnings"].append(f"channel_{name}_invalid_resolution:{res_str}")
            channel_names.append(name)
            resolutions.append(resolution)
            units.append(unit_str)

        eeg_size = eeg_path.stat().st_size
        res["metadata"] = {
            "data_file": eeg_path.name,
            "data_file_bytes": eeg_size,
            "data_file_sha256": _sha256_file(eeg_path),
            "marker_file": vmrk_path.name if vmrk_path else None,
            "marker_file_exists": vmrk_path is not None,
            "data_format": data_format,
            "data_orientation": data_orient,
            "units": units,
        }

        if data_format == "BINARY":
            bin_infos = sections.get("binary infos", {})
            bin_fmt = bin_infos.get("binaryformat", "INT_16").upper()
            fmt_map = {
                "INT_16": (np.dtype("<i2"), 2, -32768.0, 32767.0),
                "UINT_16": (np.dtype("<u2"), 2, 0.0, 65535.0),
                "IEEE_FLOAT_32": (np.dtype("<f4"), 4, None, None),
            }
            if bin_fmt not in fmt_map:
                res["error"] = f"Unsupported BrainVision BinaryFormat: {bin_fmt}"
                return res
            dtype, itemsize, dmin, dmax = fmt_map[bin_fmt]
            res["metadata"]["binary_format"] = bin_fmt

            frame_bytes = n_channels * itemsize
            if eeg_size <= 0 or (eeg_size % frame_bytes) != 0:
                res["error"] = (
                    f"BrainVision .eeg byte size ({eeg_size}) not divisible by n_channels*itemsize ({frame_bytes})"
                )
                return res

            n_samples = eeg_size // frame_bytes
            declared_pts = common.get("datapoints")
            if declared_pts:
                try:
                    dp = int(declared_pts)
                    if dp > 0 and dp != n_samples:
                        res["warnings"].append(f"datapoints_mismatch:hdr={dp},actual={n_samples}")
                except ValueError:
                    pass

            max_frames = max(1, MAX_DECODE_BYTES // frame_bytes)
            spans = _stratified_spans(n_samples, max_frames)
            frames_decoded = sum(cnt for _, cnt in spans)

            with eeg_path.open("rb") as ef:
                if data_orient == "MULTIPLEXED":
                    parts_arr: List[np.ndarray] = []
                    for s_idx, cnt in spans:
                        ef.seek(s_idx * frame_bytes)
                        raw_buf = ef.read(cnt * frame_bytes)
                        if len(raw_buf) != cnt * frame_bytes:
                            res["error"] = "Unexpected EOF reading BrainVision MULTIPLEXED .eeg"
                            return res
                        chunk = np.frombuffer(raw_buf, dtype=dtype).reshape(cnt, n_channels).T
                        parts_arr.append(chunk)
                    raw_2d = np.concatenate(parts_arr, axis=1)
                elif data_orient == "VECTORIZED":
                    ch_rows: List[np.ndarray] = []
                    ch_stride = n_samples * itemsize
                    for ch_i in range(n_channels):
                        ch_base = ch_i * ch_stride
                        ch_parts: List[np.ndarray] = []
                        for s_idx, cnt in spans:
                            ef.seek(ch_base + s_idx * itemsize)
                            raw_buf = ef.read(cnt * itemsize)
                            if len(raw_buf) != cnt * itemsize:
                                res["error"] = "Unexpected EOF reading BrainVision VECTORIZED .eeg"
                                return res
                            ch_parts.append(np.frombuffer(raw_buf, dtype=dtype))
                        ch_rows.append(np.concatenate(ch_parts))
                    raw_2d = np.vstack(ch_rows)
                else:
                    res["error"] = f"Unsupported BrainVision DataOrientation: {data_orient}"
                    return res

            scale_vec = np.asarray(resolutions, dtype=np.float64)[:, None]
            phys_2d = raw_2d.astype(np.float64) * scale_vec
            dig_arg = raw_2d if dmin is not None else None
            duration_sec = n_samples / fs_hz
            qc = compute_signal_qc(
                phys_2d,
                channel_names,
                dig_data=dig_arg,
                dig_min=dmin,
                dig_max=dmax,
                per_channel_fs=[fs_hz] * n_channels,
                per_channel_duration=[duration_sec] * n_channels,
            )
            res["metadata"]["samples_decoded"] = frames_decoded

        elif data_format == "ASCII":
            ascii_infos = sections.get("ascii infos", {})
            dec_sym = ascii_infos.get("decimalsymbol", ".")
            skip_lines = int(ascii_infos.get("skiplines", "0") or 0)
            skip_cols = int(ascii_infos.get("skipcolumns", "0") or 0)
            raw_txt = eeg_path.read_text(encoding="latin-1", errors="replace")
            if dec_sym != ".":
                raw_txt = raw_txt.replace(dec_sym, ".")
            lines = [ln.strip() for ln in raw_txt.splitlines()[skip_lines:] if ln.strip()]
            if not lines:
                res["error"] = "Empty BrainVision ASCII .eeg file"
                return res
            rows: List[List[float]] = []
            max_ascii_lines = 100000
            for ln in lines[:max_ascii_lines]:
                toks = re.split(r"[\s,;]+", ln)[skip_cols:]
                if not toks:
                    continue
                rows.append([float(t) for t in toks])
            arr = np.asarray(rows, dtype=np.float64)
            if data_orient == "MULTIPLEXED":
                if arr.ndim != 2 or arr.shape[1] != n_channels:
                    res["error"] = f"ASCII MULTIPLEXED shape {arr.shape} != (*, {n_channels})"
                    return res
                n_samples = len(lines)
                phys_2d = arr.T * np.asarray(resolutions, dtype=np.float64)[:, None]
            elif data_orient == "VECTORIZED":
                if arr.ndim != 2 or arr.shape[0] != n_channels:
                    res["error"] = f"ASCII VECTORIZED shape {arr.shape} != ({n_channels}, *)"
                    return res
                n_samples = arr.shape[1]
                phys_2d = arr * np.asarray(resolutions, dtype=np.float64)[:, None]
            else:
                res["error"] = f"Unsupported BrainVision DataOrientation: {data_orient}"
                return res
            duration_sec = n_samples / fs_hz
            qc = compute_signal_qc(
                phys_2d,
                channel_names,
                per_channel_fs=[fs_hz] * n_channels,
                per_channel_duration=[duration_sec] * n_channels,
            )
        else:
            res["error"] = f"Unsupported BrainVision DataFormat: {data_format}"
            return res

        res["ok"] = True
        res["n_channels"] = n_channels
        res["channel_names"] = channel_names
        res["sampling_rate_hz"] = round(fs_hz, 6)
        res["n_samples"] = int(n_samples)
        res["duration_sec"] = round(duration_sec, 6)
        res["signal_qc"] = qc
        res["modalities_detected"] = _modalities_from_names(channel_names)
        return res
    except Exception as exc:
        res["error"] = f"BrainVision decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 3. EEGLAB .set (MATLAB v5 & v7.3 HDF5) + external .fdt Decoder
# ---------------------------------------------------------------------------


def _h5_read_matlab_string(obj: Any, h5file: h5py.File) -> str:
    if isinstance(obj, h5py.Reference):
        if not obj:
            return ""
        obj = h5file[obj]
    if isinstance(obj, h5py.Dataset):
        val = obj[()]
    else:
        val = obj
    if isinstance(val, (bytes, np.bytes_)):
        return val.decode("utf-8", errors="replace").strip("\x00 ")
    if isinstance(val, str):
        return val.strip("\x00 ")
    arr = np.asarray(val)
    if arr.dtype == np.uint16 or arr.dtype == np.uint8:
        flat = arr.flatten(order="F")
        chars = [chr(int(c)) for c in flat if int(c) != 0]
        return "".join(chars).strip()
    if arr.size == 1:
        item = arr.item()
        if isinstance(item, h5py.Reference):
            return _h5_read_matlab_string(item, h5file)
        if isinstance(item, bytes):
            return item.decode("utf-8", errors="replace").strip("\x00 ")
        return str(item).strip()
    return ""


def _h5_read_scalar(group: Any, key: str, default: Any = None) -> Any:
    if key not in group:
        return default
    val = group[key][()]
    arr = np.asarray(val)
    if arr.size == 0:
        return default
    return arr.flat[0].item()


def _extract_v5_chanlocs(chanlocs: Any, nbchan: int) -> List[str]:
    names: List[str] = []
    if chanlocs is None:
        return [f"Ch{i + 1}" for i in range(nbchan)]
    if isinstance(chanlocs, np.ndarray):
        items = list(chanlocs.flat)
    else:
        items = [chanlocs]
    for idx, item in enumerate(items):
        lbl = getattr(item, "labels", None)
        if lbl is None and isinstance(item, dict):
            lbl = item.get("labels")
        if isinstance(lbl, np.ndarray):
            lbl = str(lbl.flat[0]) if lbl.size > 0 else ""
        lbl_s = str(lbl).strip() if lbl is not None else ""
        names.append(lbl_s or f"Ch{idx + 1}")
    if len(names) < nbchan:
        names.extend(f"Ch{i + 1}" for i in range(len(names), nbchan))
    return names[:nbchan]


def _decode_external_fdt(
    set_path: Path,
    fdt_name: str,
    nbchan: int,
    pnts: int,
    trials: int,
    res: Dict[str, Any],
) -> Optional[np.ndarray]:
    fdt_path, ci = _resolve_companion_in_dir(set_path.parent, fdt_name)
    if fdt_path is None:
        stem_fdt = set_path.with_suffix(".fdt")
        if stem_fdt.exists() and stem_fdt.is_file():
            fdt_path = stem_fdt
            res["warnings"].append(f"fdt_name_fallback_to_stem:{fdt_name}->{stem_fdt.name}")
        else:
            res["error"] = f"Missing external EEGLAB .fdt file: {fdt_name}"
            return None
    elif ci:
        res["warnings"].append(f"fdt_case_mismatch:{fdt_name}->{fdt_path.name}")

    expected_bytes = nbchan * pnts * trials * 4
    actual_bytes = fdt_path.stat().st_size
    res["metadata"]["fdt_file"] = fdt_path.name
    res["metadata"]["fdt_bytes"] = actual_bytes
    res["metadata"]["fdt_sha256"] = _sha256_file(fdt_path)

    if actual_bytes != expected_bytes:
        res["error"] = (
            f"EEGLAB .fdt byte size mismatch: actual {actual_bytes} != expected nbchan*pnts*trials*4 = {expected_bytes}"
        )
        return None

    total_frames = pnts * trials
    frame_bytes = nbchan * 4
    max_frames = max(1, MAX_DECODE_BYTES // frame_bytes)
    spans = _stratified_spans(total_frames, max_frames)
    parts: List[np.ndarray] = []
    with fdt_path.open("rb") as ff:
        for s_idx, cnt in spans:
            ff.seek(s_idx * frame_bytes)
            buf = ff.read(cnt * frame_bytes)
            if len(buf) != cnt * frame_bytes:
                res["error"] = "Unexpected EOF reading EEGLAB .fdt"
                return None
            # EEGLAB stores float32 LE in MATLAB column-major order: (nbchan, pnts, trials)
            chunk = np.frombuffer(buf, dtype="<f4").reshape(cnt, nbchan).T
            parts.append(chunk.astype(np.float64))
    res["metadata"]["samples_decoded"] = sum(cnt for _, cnt in spans)
    return np.concatenate(parts, axis=1)


def decode_eeglab_set(set_path: Union[str, Path]) -> Dict[str, Any]:
    """Decode EEGLAB .set files (MATLAB v5 and v7.3 HDF5), embedded or external .fdt."""
    p = Path(set_path)
    res = _base_result(p, "EEGLAB_SET")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res
    if res["file_bytes"] < 64:
        res["error"] = f"Truncated EEGLAB .set file ({res['file_bytes']} bytes)"
        return res

    try:
        if h5py.is_hdf5(str(p)):
            res["format"] = "EEGLAB_SET_V73"
            with h5py.File(str(p), "r") as hf:
                root = hf["EEG"] if "EEG" in hf and isinstance(hf["EEG"], h5py.Group) else hf
                srate = _safe_float(_h5_read_scalar(root, "srate"))
                nbchan_v = _h5_read_scalar(root, "nbchan")
                pnts_v = _h5_read_scalar(root, "pnts")
                trials_v = _h5_read_scalar(root, "trials", 1)
                if srate is None or srate <= 0 or nbchan_v is None or pnts_v is None:
                    res["error"] = "Missing/invalid srate, nbchan, or pnts in v7.3 .set"
                    return res
                nbchan = int(round(float(nbchan_v)))
                pnts = int(round(float(pnts_v)))
                trials = max(1, int(round(float(trials_v))))
                if nbchan <= 0 or pnts <= 0:
                    res["error"] = f"Invalid EEGLAB dimensions: nbchan={nbchan}, pnts={pnts}"
                    return res

                # Extract channel names from chanlocs/labels
                channel_names: List[str] = []
                if "chanlocs" in root and isinstance(root["chanlocs"], h5py.Group) and "labels" in root["chanlocs"]:
                    lbl_ds = root["chanlocs"]["labels"]
                    raw_refs = lbl_ds[()]
                    if isinstance(raw_refs, np.ndarray) and raw_refs.dtype == h5py.ref_dtype:
                        for ref in raw_refs.flat:
                            channel_names.append(_h5_read_matlab_string(ref, hf))
                    else:
                        single = _h5_read_matlab_string(lbl_ds, hf)
                        if single:
                            channel_names.append(single)
                if len(channel_names) < nbchan:
                    channel_names.extend(f"Ch{i + 1}" for i in range(len(channel_names), nbchan))
                channel_names = [c or f"Ch{i + 1}" for i, c in enumerate(channel_names[:nbchan])]

                if "data" not in root:
                    res["error"] = "Missing 'data' field in EEGLAB v7.3 .set"
                    return res
                data_ds = root["data"]
                # Check if external .fdt string (MATLAB v7.3 char vector, avoiding 2D uint16 waveforms)
                is_char = (
                    data_ds.dtype.kind in ("S", "U", "O")
                    or (data_ds.attrs.get("MATLAB_class") in (b"char", "char"))
                    or (
                        data_ds.dtype == np.uint16
                        and data_ds.ndim <= 2
                        and min(data_ds.shape or (0,)) == 1
                        and data_ds.size <= 512
                        and data_ds.size != nbchan * pnts * trials
                    )
                )
                if is_char:
                    fdt_name = _h5_read_matlab_string(data_ds, hf)
                    res["metadata"]["storage"] = "external_fdt"
                    data_2d = _decode_external_fdt(p, fdt_name, nbchan, pnts, trials, res)
                    if data_2d is None:
                        return res
                else:
                    res["metadata"]["storage"] = "embedded_v73"
                    shape = data_ds.shape
                    total_samples = pnts * trials
                    if len(shape) == 1:
                        max_s = max(1, MAX_DECODE_BYTES // 8)
                        spans = _stratified_spans(shape[0], max_s)
                        arr_1d = np.concatenate([np.asarray(data_ds[s : s + c], dtype=np.float64) for s, c in spans])
                        data_2d = arr_1d.reshape(1, -1)
                    elif len(shape) == 2:
                        # MATLAB (nbchan, pnts) is stored transposed as (pnts, nbchan) in HDF5
                        if shape[1] == nbchan:
                            max_s = max(1, MAX_DECODE_BYTES // (nbchan * 8))
                            spans = _stratified_spans(shape[0], max_s)
                            data_2d = np.concatenate(
                                [np.asarray(data_ds[s : s + c, :], dtype=np.float64).T for s, c in spans],
                                axis=1,
                            )
                        elif shape[0] == nbchan:
                            max_s = max(1, MAX_DECODE_BYTES // (nbchan * 8))
                            spans = _stratified_spans(shape[1], max_s)
                            data_2d = np.concatenate(
                                [np.asarray(data_ds[:, s : s + c], dtype=np.float64) for s, c in spans],
                                axis=1,
                            )
                        else:
                            res["error"] = f"Embedded v7.3 data shape {shape} incompatible with nbchan={nbchan}"
                            return res
                    elif len(shape) == 3:
                        # MATLAB (nbchan, pnts, trials) -> HDF5 (trials, pnts, nbchan)
                        if shape[2] == nbchan:
                            max_ep = max(1, MAX_DECODE_BYTES // (nbchan * shape[1] * 8))
                            spans = _stratified_spans(shape[0], max_ep)
                            chunks = []
                            for s, c in spans:
                                block = np.asarray(data_ds[s : s + c, :, :], dtype=np.float64)
                                # (c, pnts, nbchan) -> (nbchan, c*pnts)
                                chunks.append(block.reshape(-1, nbchan).T)
                            data_2d = np.concatenate(chunks, axis=1)
                        elif shape[0] == nbchan:
                            max_ep = max(1, MAX_DECODE_BYTES // (nbchan * shape[1] * 8))
                            spans = _stratified_spans(shape[2], max_ep)
                            chunks = [
                                np.asarray(data_ds[:, :, s : s + c], dtype=np.float64).reshape(nbchan, -1)
                                for s, c in spans
                            ]
                            data_2d = np.concatenate(chunks, axis=1)
                        else:
                            res["error"] = f"Embedded v7.3 3D data shape {shape} incompatible with nbchan={nbchan}"
                            return res
                    else:
                        res["error"] = f"Unsupported embedded v7.3 data ndim={len(shape)}"
                        return res
        else:
            res["format"] = "EEGLAB_SET_V5"
            mat = scipy.io.loadmat(str(p), squeeze_me=True, struct_as_record=False)
            if "EEG" in mat and hasattr(mat["EEG"], "srate"):
                eeg_obj = mat["EEG"]
                get_f = lambda k, d=None: getattr(eeg_obj, k, d)
            else:
                get_f = lambda k, d=None: mat.get(k, d)

            srate = _safe_float(get_f("srate"))
            nbchan_v = get_f("nbchan")
            pnts_v = get_f("pnts")
            trials_v = get_f("trials", 1)
            if srate is None or srate <= 0 or nbchan_v is None or pnts_v is None:
                res["error"] = "Missing/invalid srate, nbchan, or pnts in v5 .set"
                return res
            nbchan = int(round(float(nbchan_v)))
            pnts = int(round(float(pnts_v)))
            trials = max(1, int(round(float(trials_v))))
            if nbchan <= 0 or pnts <= 0:
                res["error"] = f"Invalid EEGLAB dimensions: nbchan={nbchan}, pnts={pnts}"
                return res

            channel_names = _extract_v5_chanlocs(get_f("chanlocs"), nbchan)
            raw_data = get_f("data")
            if raw_data is None:
                res["error"] = "Missing 'data' field in EEGLAB v5 .set"
                return res

            if isinstance(raw_data, str) or (isinstance(raw_data, np.ndarray) and raw_data.dtype.kind in ("U", "S")):
                fdt_name = raw_data if isinstance(raw_data, str) else str(raw_data.flat[0])
                res["metadata"]["storage"] = "external_fdt"
                data_2d = _decode_external_fdt(p, fdt_name, nbchan, pnts, trials, res)
                if data_2d is None:
                    return res
            elif isinstance(raw_data, np.ndarray) and np.issubdtype(raw_data.dtype, np.number):
                res["metadata"]["storage"] = "embedded_v5"
                if raw_data.ndim == 1:
                    if nbchan != 1:
                        res["error"] = f"1D embedded data incompatible with nbchan={nbchan}"
                        return res
                    data_2d = raw_data.astype(np.float64).reshape(1, -1)
                elif raw_data.ndim == 2:
                    if raw_data.shape[0] == nbchan:
                        arr = raw_data
                    elif raw_data.shape[1] == nbchan:
                        arr = raw_data.T
                    else:
                        res["error"] = f"Embedded 2D shape {raw_data.shape} incompatible with nbchan={nbchan}"
                        return res
                    max_s = max(1, MAX_DECODE_BYTES // (nbchan * 8))
                    spans = _stratified_spans(arr.shape[1], max_s)
                    data_2d = np.concatenate(
                        [arr[:, s : s + c].astype(np.float64) for s, c in spans], axis=1
                    )
                elif raw_data.ndim == 3:
                    if raw_data.shape[0] != nbchan:
                        res["error"] = f"Embedded 3D shape {raw_data.shape} incompatible with nbchan={nbchan}"
                        return res
                    flat = raw_data.reshape(nbchan, -1, order="F")
                    max_s = max(1, MAX_DECODE_BYTES // (nbchan * 8))
                    spans = _stratified_spans(flat.shape[1], max_s)
                    data_2d = np.concatenate(
                        [flat[:, s : s + c].astype(np.float64) for s, c in spans], axis=1
                    )
                else:
                    res["error"] = f"Unsupported embedded data ndim={raw_data.ndim}"
                    return res
            else:
                res["error"] = f"Unsupported EEGLAB 'data' type: {type(raw_data).__name__}"
                return res

        total_samples = pnts * trials
        duration_sec = total_samples / srate
        qc = compute_signal_qc(
            data_2d,
            channel_names,
            per_channel_fs=[srate] * nbchan,
            per_channel_duration=[duration_sec] * nbchan,
        )
        res["ok"] = True
        res["n_channels"] = nbchan
        res["channel_names"] = channel_names
        res["sampling_rate_hz"] = round(srate, 6)
        res["n_samples"] = int(total_samples)
        res["duration_sec"] = round(duration_sec, 6)
        res["signal_qc"] = qc
        res["modalities_detected"] = _modalities_from_names(channel_names)
        res["metadata"]["pnts"] = pnts
        res["metadata"]["trials"] = trials
        return res
    except Exception as exc:
        res["error"] = f"EEGLAB .set decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 4. WFDB (.hea + .dat) Single-Segment & Multi-Segment Decoder
# ---------------------------------------------------------------------------

_RE_WFDB_FMT = re.compile(
    r"^(\d+)(?:x(\d+))?(?:(?::(\d+))(?:\+(\d+))?|(?:\+(\d+))(?::(\d+))?)?$"
)
_RE_WFDB_GAIN = re.compile(
    r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)(?:\(([+-]?\d+)\))?(?:/(.*))?$"
)

_WFDB_SENTINELS = {
    16: -32768,
    61: -32768,
    212: -2048,
    80: -128,
    24: INT24_MIN,
    32: -(1 << 31),
    310: -512,
    311: -512,
}


def _decode_wfdb_fmt212(raw: bytes, n_total_samples: int) -> np.ndarray:
    """Decode WFDB format 212 packed 12-bit signed little-endian pairs."""
    if n_total_samples <= 0:
        return np.empty(0, dtype=np.int32)
    n_pairs = n_total_samples // 2
    rem = n_total_samples % 2
    needed_bytes = n_pairs * 3 + (2 if rem else 0)
    if len(raw) < needed_bytes:
        raise ValueError(f"Format 212 buffer too short: {len(raw)} < {needed_bytes}")
    out = np.empty(n_total_samples, dtype=np.int32)
    if n_pairs > 0:
        b = np.frombuffer(raw[: n_pairs * 3], dtype=np.uint8).reshape(n_pairs, 3)
        b0 = b[:, 0].astype(np.int32)
        b1 = b[:, 1].astype(np.int32)
        b2 = b[:, 2].astype(np.int32)
        s0 = b0 | ((b1 & 0x0F) << 8)
        s1 = b2 | (((b1 >> 4) & 0x0F) << 8)
        s0 = np.where(s0 >= 0x800, s0 - 0x1000, s0)
        s1 = np.where(s1 >= 0x800, s1 - 0x1000, s1)
        out[0 : 2 * n_pairs : 2] = s0
        out[1 : 2 * n_pairs : 2] = s1
    if rem:
        off = n_pairs * 3
        b0 = int(raw[off])
        b1 = int(raw[off + 1])
        s_last = b0 | ((b1 & 0x0F) << 8)
        if s_last >= 0x800:
            s_last -= 0x1000
        out[-1] = s_last
    return out


def _decode_wfdb_fmt310(raw: bytes, n_total_samples: int) -> np.ndarray:
    """Decode WFDB format 310 packed 10-bit signed samples (3 samples per 4 bytes)."""
    if n_total_samples <= 0:
        return np.empty(0, dtype=np.int32)
    n_groups = (n_total_samples + 2) // 3
    needed_bytes = n_groups * 4
    if len(raw) < needed_bytes:
        raise ValueError(f"Format 310 buffer too short: {len(raw)} < {needed_bytes}")
    b = np.frombuffer(raw[:needed_bytes], dtype=np.uint8).reshape(n_groups, 4)
    b0 = b[:, 0].astype(np.int32)
    b1 = b[:, 1].astype(np.int32)
    b2 = b[:, 2].astype(np.int32)
    b3 = b[:, 3].astype(np.int32)
    s0 = ((b0 >> 1) & 0x7F) | ((b1 & 0x07) << 7)
    s1 = ((b2 >> 1) & 0x7F) | ((b3 & 0x07) << 7)
    s2 = ((b1 >> 3) & 0x1F) | (((b3 >> 3) & 0x1F) << 5)
    stacked = np.stack([s0, s1, s2], axis=1).reshape(-1)[:n_total_samples]
    return np.where(stacked >= 0x200, stacked - 0x400, stacked).astype(np.int32)


def _decode_wfdb_fmt311(raw: bytes, n_total_samples: int) -> np.ndarray:
    """Decode WFDB format 311 packed 10-bit signed samples (3 samples per 32-bit LE word)."""
    if n_total_samples <= 0:
        return np.empty(0, dtype=np.int32)
    n_groups = (n_total_samples + 2) // 3
    needed_bytes = n_groups * 4
    if len(raw) < needed_bytes:
        raise ValueError(f"Format 311 buffer too short: {len(raw)} < {needed_bytes}")
    w = np.frombuffer(raw[:needed_bytes], dtype="<u4")
    s0 = (w & 0x3FF).astype(np.int32)
    s1 = ((w >> 10) & 0x3FF).astype(np.int32)
    s2 = ((w >> 20) & 0x3FF).astype(np.int32)
    stacked = np.stack([s0, s1, s2], axis=1).reshape(-1)[:n_total_samples]
    return np.where(stacked >= 0x200, stacked - 0x400, stacked).astype(np.int32)


def _wfdb_bytes_for_samples(fmt: int, n_samples: int) -> int:
    if fmt in (16, 61):
        return n_samples * 2
    if fmt == 80:
        return n_samples
    if fmt == 24:
        return n_samples * 3
    if fmt == 32:
        return n_samples * 4
    if fmt == 212:
        return (n_samples // 2) * 3 + (2 if (n_samples % 2) else 0)
    if fmt in (310, 311):
        return ((n_samples + 2) // 3) * 4
    raise ValueError(f"Unsupported WFDB format: {fmt}")


def _wfdb_samples_from_bytes(fmt: int, n_bytes: int) -> int:
    if fmt in (16, 61):
        return n_bytes // 2
    if fmt == 80:
        return n_bytes
    if fmt == 24:
        return n_bytes // 3
    if fmt == 32:
        return n_bytes // 4
    if fmt == 212:
        pairs = n_bytes // 3
        rem = n_bytes % 3
        return pairs * 2 + (1 if rem >= 2 else 0)
    if fmt in (310, 311):
        return (n_bytes // 4) * 3
    raise ValueError(f"Unsupported WFDB format: {fmt}")


def _wfdb_decode_raw_samples(fmt: int, raw: bytes, n_samples: int) -> np.ndarray:
    if fmt == 16:
        return np.frombuffer(raw[: n_samples * 2], dtype="<i2").astype(np.int32)
    if fmt == 61:
        return np.frombuffer(raw[: n_samples * 2], dtype=">i2").astype(np.int32)
    if fmt == 80:
        return np.frombuffer(raw[:n_samples], dtype=np.uint8).astype(np.int32) - 128
    if fmt == 24:
        return _decode_int24_le(raw[: n_samples * 3])
    if fmt == 32:
        return np.frombuffer(raw[: n_samples * 4], dtype="<i4").astype(np.int64)
    if fmt == 212:
        return _decode_wfdb_fmt212(raw, n_samples)
    if fmt == 310:
        return _decode_wfdb_fmt310(raw, n_samples)
    if fmt == 311:
        return _decode_wfdb_fmt311(raw, n_samples)
    raise ValueError(f"Unsupported WFDB format: {fmt}")


def _parse_wfdb_freq(token: str) -> Tuple[float, Optional[float], Optional[float]]:
    """Parse '<fs>[/<counter_freq>][(<base_counter>)]'."""
    base_counter = None
    counter_freq = None
    s = token.strip()
    m_base = re.search(r"\(([^)]+)\)$", s)
    if m_base:
        base_counter = float(m_base.group(1))
        s = s[: m_base.start()]
    if "/" in s:
        fs_s, cf_s = s.split("/", 1)
        fs = float(fs_s)
        counter_freq = float(cf_s)
    else:
        fs = float(s)
    return fs, counter_freq, base_counter


def _decode_wfdb_single_segment(
    hea_path: Path,
    rec_name: str,
    n_signals: int,
    base_fs: float,
    declared_n_frames: int,
    sig_lines: List[str],
    comments: List[str],
    res: Dict[str, Any],
) -> Dict[str, Any]:
    if len(sig_lines) < n_signals:
        res["error"] = f"WFDB header has {len(sig_lines)} signal lines < declared {n_signals}"
        return res

    signals: List[Dict[str, Any]] = []
    for i in range(n_signals):
        toks = sig_lines[i].split()
        if len(toks) < 2:
            res["error"] = f"Malformed WFDB signal line {i}: {sig_lines[i]!r}"
            return res
        dat_file = toks[0]
        if dat_file == "~":
            desc = " ".join(toks[8:]).strip() if len(toks) >= 9 else f"sig_{i}"
            signals.append(
                {
                    "index": i,
                    "dat_file": "~",
                    "fmt": 0,
                    "spp": 1,
                    "skew": 0,
                    "byte_offset": 0,
                    "gain": 200.0,
                    "baseline": 0,
                    "units": "",
                    "adc_res": 0,
                    "adc_zero": 0,
                    "description": desc,
                }
            )
            res["warnings"].append(f"wfdb_null_signal_channel:{desc}")
            continue
        m_fmt = _RE_WFDB_FMT.match(toks[1])
        if not m_fmt:
            res["error"] = f"Invalid WFDB format token {toks[1]!r} on signal {i}"
            return res
        fmt = int(m_fmt.group(1))
        spp = int(m_fmt.group(2)) if m_fmt.group(2) else 1
        skew_str = m_fmt.group(3) or m_fmt.group(6)
        off_str = m_fmt.group(4) or m_fmt.group(5)
        skew = int(skew_str) if skew_str else 0
        byte_offset = int(off_str) if off_str else 0
        if fmt not in _WFDB_SENTINELS:
            res["error"] = f"Unsupported WFDB signal format {fmt} on signal {i}"
            return res
        if spp <= 0:
            res["error"] = f"Invalid WFDB xSPP={spp} on signal {i}"
            return res

        gain = 200.0
        baseline: Optional[int] = None
        units = "mV"
        if len(toks) >= 3:
            m_g = _RE_WFDB_GAIN.match(toks[2])
            if not m_g:
                res["error"] = f"Invalid WFDB gain token {toks[2]!r} on signal {i}"
                return res
            g_val = float(m_g.group(1))
            gain = 200.0 if g_val == 0.0 else g_val
            if m_g.group(2) is not None:
                baseline = int(m_g.group(2))
            if m_g.group(3) is not None and m_g.group(3) != "":
                units = m_g.group(3)

        adc_res = int(toks[3]) if len(toks) >= 4 else 12
        adc_zero = int(toks[4]) if len(toks) >= 5 else 0
        if baseline is None:
            baseline = adc_zero
        desc = " ".join(toks[8:]).strip() if len(toks) >= 9 else f"sig_{i}"
        signals.append(
            {
                "index": i,
                "dat_file": dat_file,
                "fmt": fmt,
                "spp": spp,
                "skew": skew,
                "byte_offset": byte_offset,
                "gain": gain,
                "baseline": baseline,
                "units": units,
                "adc_res": adc_res,
                "adc_zero": adc_zero,
                "description": desc,
            }
        )

    # Group signals by dat_file preserving order
    file_groups: Dict[str, List[Dict[str, Any]]] = {}
    for s in signals:
        file_groups.setdefault(s["dat_file"], []).append(s)

    phys_by_idx: List[Optional[np.ndarray]] = [None] * n_signals
    dig_by_idx: List[Optional[np.ndarray]] = [None] * n_signals
    inferred_frames_list: List[int] = []
    dat_meta: Dict[str, Dict[str, Any]] = {}

    for dat_name, grp in file_groups.items():
        if dat_name == "~":
            for s in grp:
                n_null = max(1, declared_n_frames) if declared_n_frames > 0 else 1
                phys_by_idx[s["index"]] = np.full(n_null, np.nan, dtype=np.float64)
                dig_by_idx[s["index"]] = np.zeros(n_null, dtype=np.int32)
            continue
        dat_path, ci = _resolve_companion_in_dir(hea_path.parent, dat_name)
        if dat_path is None:
            res["error"] = f"Missing WFDB companion .dat file: {dat_name}"
            return res
        if ci:
            res["warnings"].append(f"dat_case_mismatch:{dat_name}->{dat_path.name}")

        fmts = {s["fmt"] for s in grp}
        if len(fmts) != 1:
            res["error"] = f"Mixed WFDB formats {fmts} in single .dat file {dat_name}"
            return res
        fmt = grp[0]["fmt"]
        byte_offset = grp[0]["byte_offset"]
        dat_size = dat_path.stat().st_size
        if dat_size <= byte_offset:
            res["error"] = f"Empty or truncated WFDB .dat file {dat_name} ({dat_size} <= offset {byte_offset})"
            return res

        avail_bytes = dat_size - byte_offset
        frame_samples = sum(s["spp"] for s in grp)
        max_avail_samples = _wfdb_samples_from_bytes(fmt, avail_bytes)
        avail_frames = max_avail_samples // frame_samples

        if declared_n_frames > 0:
            expected_bytes = _wfdb_bytes_for_samples(fmt, declared_n_frames * frame_samples)
            if avail_bytes < expected_bytes:
                res["error"] = (
                    f"Truncated WFDB .dat file {dat_name}: actual {avail_bytes} B < expected {expected_bytes} B for {declared_n_frames} frames"
                )
                return res
            n_frames = declared_n_frames
        else:
            if avail_frames <= 0:
                res["error"] = f"WFDB .dat file {dat_name} contains 0 complete frames"
                return res
            n_frames = avail_frames
        inferred_frames_list.append(n_frames)

        # Stratified frame selection keeping sample-alignment for packed formats (212: 2 samples/3B, 310/311: 3 samples/4B)
        pack_unit = 1
        if fmt == 212 and (frame_samples % 2) != 0:
            pack_unit = 2
        elif fmt in (310, 311) and (frame_samples % 3) != 0:
            pack_unit = 3

        bytes_per_frame_est = max(1.0, _wfdb_bytes_for_samples(fmt, frame_samples * pack_unit) / pack_unit)
        max_frames = max(pack_unit, int(MAX_DECODE_BYTES // bytes_per_frame_est))
        max_frames = (max_frames // pack_unit) * pack_unit or pack_unit

        n_units = n_frames // pack_unit
        if n_units <= 0:
            spans_frames = [(0, n_frames)]
        else:
            unit_spans = _stratified_spans(n_units, max(1, max_frames // pack_unit))
            spans_frames = [(u_s * pack_unit, u_c * pack_unit) for u_s, u_c in unit_spans]
            # Include tail if reading whole file and n_frames not divisible by pack_unit
            if n_frames <= max_frames:
                spans_frames = [(0, n_frames)]

        grp_dig_chunks: List[List[np.ndarray]] = [[] for _ in grp]
        with dat_path.open("rb") as df:
            for f_start, f_cnt in spans_frames:
                if f_cnt <= 0:
                    continue
                samp_start = f_start * frame_samples
                samp_cnt = f_cnt * frame_samples
                b_start = byte_offset + _wfdb_bytes_for_samples(fmt, samp_start)
                b_len = _wfdb_bytes_for_samples(fmt, samp_cnt)
                df.seek(b_start)
                raw_buf = df.read(b_len)
                if len(raw_buf) < b_len:
                    res["error"] = f"Unexpected EOF reading WFDB .dat file {dat_name}"
                    return res
                decoded_flat = _wfdb_decode_raw_samples(fmt, raw_buf, samp_cnt)
                mat_frames = decoded_flat.reshape(f_cnt, frame_samples)
                col_off = 0
                for g_i, s in enumerate(grp):
                    s_spp = s["spp"]
                    grp_dig_chunks[g_i].append(mat_frames[:, col_off : col_off + s_spp].reshape(-1))
                    col_off += s_spp

        sentinel = _WFDB_SENTINELS[fmt]
        for g_i, s in enumerate(grp):
            dig = np.concatenate(grp_dig_chunks[g_i]) if grp_dig_chunks[g_i] else np.empty(0, dtype=np.int32)
            # Apply skew (skip leading skew*spp samples if full contiguous or single span)
            if s["skew"] > 0 and len(spans_frames) == 1 and spans_frames[0][0] == 0:
                skip_s = s["skew"] * s["spp"]
                if skip_s < dig.size:
                    dig = dig[skip_s:]
            phys = (dig.astype(np.float64) - float(s["baseline"])) / float(s["gain"])
            phys[dig == sentinel] = np.nan
            dig_by_idx[s["index"]] = dig
            phys_by_idx[s["index"]] = phys

        dat_meta[dat_name] = {
            "bytes": dat_size,
            "sha256": _sha256_file(dat_path),
            "format": fmt,
            "frames_decoded": sum(c for _, c in spans_frames),
        }

    total_frames = declared_n_frames if declared_n_frames > 0 else (min(inferred_frames_list) if inferred_frames_list else 0)
    duration_sec = total_frames / base_fs if base_fs > 0 else None
    ch_names = [s["description"] for s in signals]
    per_ch_fs = [base_fs * s["spp"] for s in signals]
    per_ch_dur = [duration_sec] * n_signals

    # Pass digital bounds (note: sentinel already masked to NaN; do not double-count valid int16 range unless hitting rails)
    phys_list = [arr if arr is not None else np.empty(0, dtype=np.float64) for arr in phys_by_idx]
    dig_list = [arr if arr is not None else np.empty(0, dtype=np.int32) for arr in dig_by_idx]

    # Only flag INT24_MIN clipping if format 24; for other WFDB formats, invalid sentinels are already masked to NaN
    dmins = [INT24_MIN if s["fmt"] == 24 else None for s in signals]
    dmaxs = [INT24_MAX if s["fmt"] == 24 else None for s in signals]

    qc = compute_signal_qc(
        phys_list,
        ch_names,
        dig_data=dig_list,
        dig_min=dmins,
        dig_max=dmaxs,
        per_channel_fs=per_ch_fs,
        per_channel_duration=per_ch_dur,
    )

    res["ok"] = True
    res["format"] = "WFDB_SINGLE"
    res["n_channels"] = n_signals
    res["channel_names"] = ch_names
    res["sampling_rate_hz"] = round(base_fs, 6)
    res["n_samples"] = int(total_frames)
    res["duration_sec"] = round(duration_sec, 6) if duration_sec is not None else None
    res["signal_qc"] = qc
    res["modalities_detected"] = _modalities_from_names(ch_names)
    res["metadata"] = {
        "record_name": rec_name,
        "dat_files": dat_meta,
        "units": [s["units"] for s in signals],
        "formats": [s["fmt"] for s in signals],
        "spp": [s["spp"] for s in signals],
        "comments": comments[:20],
    }
    return res


def decode_wfdb_hea(hea_path: Union[str, Path]) -> Dict[str, Any]:
    """Decode single-segment and multi-segment WFDB .hea + .dat recordings."""
    p = Path(hea_path)
    res = _base_result(p, "WFDB")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res

    try:
        raw_text = p.read_text(encoding="latin-1", errors="replace")
        comments: List[str] = []
        data_lines: List[str] = []
        for raw_ln in raw_text.splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            if ln.startswith("#"):
                comments.append(ln[1:].strip())
            else:
                data_lines.append(ln)

        if not data_lines:
            res["error"] = "Empty WFDB .hea file"
            return res

        rec_toks = data_lines[0].split()
        if len(rec_toks) < 2:
            res["error"] = f"Malformed WFDB record line: {data_lines[0]!r}"
            return res

        rec_field = rec_toks[0]
        is_multi = "/" in rec_field
        n_segments = 0
        if is_multi:
            rec_name, nseg_str = rec_field.split("/", 1)
            n_segments = int(nseg_str)
            if n_segments <= 0:
                res["error"] = f"Invalid WFDB segment count: {n_segments}"
                return res
        else:
            rec_name = rec_field

        n_signals = int(rec_toks[1])
        if n_signals <= 0:
            res["error"] = f"Invalid WFDB n_signals={n_signals}"
            return res

        base_fs = 250.0
        counter_freq = None
        base_counter = None
        if len(rec_toks) >= 3:
            base_fs, counter_freq, base_counter = _parse_wfdb_freq(rec_toks[2])
        if base_fs <= 0 or not math.isfinite(base_fs):
            res["error"] = f"Invalid WFDB sampling frequency: {base_fs}"
            return res

        declared_n_frames = int(rec_toks[3]) if len(rec_toks) >= 4 else 0

        if not is_multi:
            out = _decode_wfdb_single_segment(
                p, rec_name, n_signals, base_fs, declared_n_frames, data_lines[1:], comments, res
            )
            if counter_freq is not None:
                out["metadata"]["counter_freq"] = counter_freq
            if base_counter is not None:
                out["metadata"]["base_counter"] = base_counter
            return out

        # Multi-segment WFDB record
        res["format"] = "WFDB_MULTI"
        seg_lines = data_lines[1 : 1 + n_segments]
        if len(seg_lines) < n_segments:
            res["error"] = f"Multi-segment WFDB has {len(seg_lines)} lines < declared {n_segments}"
            return res

        segments: List[Tuple[str, int]] = []
        layout_seg: Optional[str] = None
        total_seg_samples = 0
        for s_ln in seg_lines:
            st = s_ln.split()
            if len(st) < 2:
                res["error"] = f"Malformed WFDB segment line: {s_ln!r}"
                return res
            seg_name = st[0]
            seg_len = int(st[1])
            segments.append((seg_name, seg_len))
            total_seg_samples += max(0, seg_len)
            if seg_len == 0 and seg_name != "~":
                layout_seg = seg_name

        # Parse optional *_layout.hea for canonical channel list
        layout_channels: List[str] = []
        if layout_seg:
            layout_path, _ = _resolve_companion_in_dir(p.parent, f"{layout_seg}.hea")
            if layout_path is not None:
                l_lines = [
                    ln.strip()
                    for ln in layout_path.read_text(encoding="latin-1", errors="replace").splitlines()
                    if ln.strip() and not ln.strip().startswith("#")
                ]
                for ln in l_lines[1:]:
                    lt = ln.split()
                    layout_channels.append(" ".join(lt[8:]).strip() if len(lt) >= 9 else f"sig_{len(layout_channels)}")

        # Locate locally available non-null segments
        avail_segs: List[Tuple[str, int, Path]] = []
        for seg_name, seg_len in segments:
            if seg_name == "~" or seg_len <= 0:
                continue
            seg_hea, _ = _resolve_companion_in_dir(p.parent, f"{seg_name}.hea")
            if seg_hea is not None:
                avail_segs.append((seg_name, seg_len, seg_hea))

        if not avail_segs:
            res["error"] = (
                f"Multi-segment WFDB record {rec_name} has no locally decodable segment .hea files (listed {len(segments)} segments)"
            )
            return res

        # Pick up to 3 stratified local segments (first, middle, last)
        if len(avail_segs) <= 3:
            chosen = avail_segs
        else:
            chosen = [avail_segs[0], avail_segs[len(avail_segs) // 2], avail_segs[-1]]

        seg_results: List[Dict[str, Any]] = []
        seg_errors: List[str] = []
        for seg_name, seg_len, seg_hea in chosen:
            sub = decode_wfdb_hea(seg_hea)
            if sub["ok"]:
                seg_results.append({"segment": seg_name, "samples": seg_len, "decoded": sub})
            else:
                seg_errors.append(f"{seg_name}: {sub['error']}")

        if not seg_results:
            res["error"] = f"All local multi-segment WFDB segments failed: {'; '.join(seg_errors)}"
            return res

        # Select best decoded segment (most active channels, tie-break by total channels)
        # and synchronize ALL channel metadata + signal_qc from that exact selected segment!
        best_seg = max(
            seg_results,
            key=lambda sr: (
                (sr["decoded"]["signal_qc"] or {}).get("non_trivial_channels_count", 0),
                sr["decoded"].get("n_channels", 0),
            ),
        )
        primary = best_seg["decoded"]
        best_qc = primary["signal_qc"]
        total_samples = declared_n_frames if declared_n_frames > 0 else total_seg_samples
        duration_sec = total_samples / base_fs if base_fs > 0 else primary["duration_sec"]

        ch_names = primary["channel_names"] or layout_channels
        res["ok"] = True
        res["n_channels"] = len(ch_names)
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = round(base_fs, 6)
        res["n_samples"] = int(total_samples)
        res["duration_sec"] = round(duration_sec, 6) if duration_sec is not None else None
        res["signal_qc"] = best_qc
        res["modalities_detected"] = _modalities_from_names(ch_names)
        res["warnings"].extend(seg_errors)
        res["metadata"] = {
            "record_name": rec_name,
            "n_segments_declared": n_segments,
            "layout_segment": layout_seg,
            "layout_channels": layout_channels,
            "selected_segment": best_seg["segment"],
            "decoded_segments": [
                {
                    "segment": sr["segment"],
                    "samples": sr["samples"],
                    "n_channels": sr["decoded"]["n_channels"],
                    "qc_status": (sr["decoded"]["signal_qc"] or {}).get("qc_status"),
                }
                for sr in seg_results
            ],
            "comments": comments[:20],
        }
        return res
    except Exception as exc:
        res["error"] = f"WFDB decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 5. HDF5 (.h5 / .hdf5 / .snirf / .nwb) Decoder
# ---------------------------------------------------------------------------

_FS_ATTR_KEYS = (
    "sampling_rate",
    "sampling_frequency",
    "sample_rate",
    "srate",
    "sfreq",
    "fs",
    "rate",
    "hz",
    "frequency",
)
_CH_ATTR_KEYS = (
    "channel_names",
    "ch_names",
    "channels",
    "labels",
    "electrodes",
    "sensor_names",
)


def _decode_str_list(raw: Any) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, (bytes, np.bytes_)):
        return [raw.decode("utf-8", errors="replace").strip()]
    if isinstance(raw, str):
        return [raw.strip()]
    if isinstance(raw, np.ndarray):
        out: List[str] = []
        for x in raw.flat:
            if isinstance(x, (bytes, np.bytes_)):
                out.append(x.decode("utf-8", errors="replace").strip())
            else:
                out.append(str(x).strip())
        return [s for s in out if s]
    if isinstance(raw, (list, tuple)):
        return [
            x.decode("utf-8", errors="replace").strip() if isinstance(x, bytes) else str(x).strip()
            for x in raw
        ]
    return []


def _slice_h5_dataset_to_2d(
    ds: h5py.Dataset,
    force_time_first: bool = False,
) -> Tuple[np.ndarray, int, int]:
    """Read stratified start/middle/end slices from HDF5 dataset -> (data_2d, n_ch, total_samples)."""
    shape = ds.shape
    if len(shape) == 1:
        total_s = int(shape[0])
        max_s = max(1, MAX_DECODE_BYTES // 8)
        spans = _stratified_spans(total_s, max_s)
        arr = np.concatenate([np.asarray(ds[s : s + c], dtype=np.float64) for s, c in spans])
        return arr.reshape(1, -1), 1, total_s
    if len(shape) == 2:
        a, b = int(shape[0]), int(shape[1])
        if force_time_first or (b <= 512 and a > b):
            # (time, channels)
            n_ch, total_s = b, a
            max_s = max(1, MAX_DECODE_BYTES // max(1, n_ch * 8))
            spans = _stratified_spans(total_s, max_s)
            data_2d = np.concatenate(
                [np.asarray(ds[s : s + c, :], dtype=np.float64).T for s, c in spans], axis=1
            )
            return data_2d, n_ch, total_s
        else:
            # (channels, time)
            n_ch, total_s = a, b
            max_s = max(1, MAX_DECODE_BYTES // max(1, n_ch * 8))
            spans = _stratified_spans(total_s, max_s)
            data_2d = np.concatenate(
                [np.asarray(ds[:, s : s + c], dtype=np.float64) for s, c in spans], axis=1
            )
            return data_2d, n_ch, total_s
    # 3D+: treat smallest dim <= 512 as channels or axis 1
    dims = list(shape)
    if len(dims) == 3:
        # Common shapes: (trials, channels, time) or (trials, time, channels)
        if dims[1] <= 512 and dims[2] >= dims[1]:
            n_ep, n_ch, n_t = dims
            max_ep = max(1, MAX_DECODE_BYTES // max(1, n_ch * n_t * 8))
            spans = _stratified_spans(n_ep, max_ep)
            chunks = [
                np.asarray(ds[s : s + c, :, :], dtype=np.float64)
                .transpose(1, 0, 2)
                .reshape(n_ch, -1)
                for s, c in spans
            ]
            return np.concatenate(chunks, axis=1), n_ch, n_ep * n_t
        else:
            n_ep, n_t, n_ch = dims
            max_ep = max(1, MAX_DECODE_BYTES // max(1, n_ch * n_t * 8))
            spans = _stratified_spans(n_ep, max_ep)
            chunks = [
                np.asarray(ds[s : s + c, :, :], dtype=np.float64).reshape(-1, n_ch).T
                for s, c in spans
            ]
            return np.concatenate(chunks, axis=1), n_ch, n_ep * n_t
    # Higher rank fallback: take first slice down to 2D
    idx = (0,) * (len(shape) - 2) + (slice(None), slice(None))
    sub = np.asarray(ds[idx], dtype=np.float64)
    if sub.shape[1] <= 512 and sub.shape[0] > sub.shape[1]:
        return sub.T, sub.shape[1], sub.shape[0]
    return sub, sub.shape[0], sub.shape[1]


def decode_hdf5(path: Union[str, Path], fmt_override: Optional[str] = None) -> Dict[str, Any]:
    """Decode HDF5 / SNIRF / NWB / MAT v7.3 waveform files via h5py."""
    p = Path(path)
    ext = p.suffix.lower()
    default_fmt = fmt_override or (
        "SNIRF" if ext == ".snirf" else "NWB" if ext == ".nwb" else "HDF5"
    )
    res = _base_result(p, default_fmt)
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res
    if not h5py.is_hdf5(str(p)):
        res["error"] = f"Not a valid HDF5 file: {p.name}"
        return res

    try:
        with h5py.File(str(p), "r") as hf:
            candidates: List[Tuple[str, h5py.Dataset]] = []
            fs_found: Optional[float] = None
            ch_names_found: List[str] = []
            time_arrays: Dict[str, h5py.Dataset] = {}

            # Detect SNIRF / NWB automatically from content
            if fmt_override is None:
                if "nwb_version" in hf.attrs or "acquisition" in hf:
                    res["format"] = "NWB"
                elif "nirs" in hf or "formatVersion" in hf:
                    res["format"] = "SNIRF"

            def _scan_attrs(obj: Any) -> None:
                nonlocal fs_found, ch_names_found
                for k, v in obj.attrs.items():
                    kl = str(k).lower()
                    if fs_found is None and kl in _FS_ATTR_KEYS:
                        fv = _safe_float(np.asarray(v).flat[0] if isinstance(v, np.ndarray) else v)
                        if fv is not None and fv > 0:
                            fs_found = fv
                    if not ch_names_found and kl in _CH_ATTR_KEYS:
                        ch_names_found = _decode_str_list(v)

            _scan_attrs(hf)

            def _visitor(name: str, obj: Any) -> None:
                nonlocal fs_found, ch_names_found
                _scan_attrs(obj)
                if not isinstance(obj, h5py.Dataset):
                    return
                base = name.split("/")[-1].lower()
                if base in _FS_ATTR_KEYS and obj.size == 1 and np.issubdtype(obj.dtype, np.number):
                    fv = _safe_float(obj[()].flat[0] if isinstance(obj[()], np.ndarray) else obj[()])
                    if fv is not None and fv > 0:
                        fs_found = fv
                    return
                if base in _CH_ATTR_KEYS and obj.ndim <= 2:
                    names = _decode_str_list(obj[()])
                    if names and not ch_names_found:
                        ch_names_found = names
                    return
                if base in ("time", "timestamps", "t", "times") and obj.ndim == 1 and obj.size >= 2 and np.issubdtype(obj.dtype, np.number):
                    time_arrays[name] = obj
                    return
                if np.issubdtype(obj.dtype, np.number) and obj.ndim >= 1 and obj.size >= 16:
                    # Skip obvious coordinate/index/label metadata arrays
                    if any(tok in base for tok in ("coord", "pos3d", "pos2d", "index", "indices", "mask")):
                        return
                    candidates.append((name, obj))

            hf.visititems(_visitor)

            if not candidates:
                res["error"] = "No numeric waveform datasets (size >= 16) found in HDF5 file"
                return res

            # Sort candidates: prioritize SNIRF dataTimeSeries, NWB acquisition/*/data, or largest numeric dataset
            def _cand_score(item: Tuple[str, h5py.Dataset]) -> Tuple[int, int]:
                name, ds = item
                low = name.lower()
                prio = 0
                if "datatimeseries" in low:
                    prio = 5
                elif "acquisition/" in low and low.endswith("/data"):
                    prio = 4
                elif any(k in low for k in ("eeg", "ecg", "emg", "ppg", "signal", "waveform", "data", "timeseries")):
                    prio = 3
                elif ds.ndim == 2:
                    prio = 2
                else:
                    prio = 1
                return (prio, int(ds.size))

            candidates.sort(key=_cand_score, reverse=True)
            chosen_name, chosen_ds = candidates[0]

            # Check sampling rate from chosen dataset / parent group attrs or sibling time array
            _scan_attrs(chosen_ds)
            if chosen_ds.parent is not None:
                _scan_attrs(chosen_ds.parent)
                if fs_found is None and "starting_time" in chosen_ds.parent:
                    st_ds = chosen_ds.parent["starting_time"]
                    if "rate" in st_ds.attrs:
                        fv = _safe_float(st_ds.attrs["rate"])
                        if fv is not None and fv > 0:
                            fs_found = fv
            if fs_found is None and time_arrays:
                # Prefer time array in same group as chosen_ds
                parent_prefix = chosen_name.rsplit("/", 1)[0] + "/" if "/" in chosen_name else ""
                t_ds = next(
                    (ds for k, ds in time_arrays.items() if k.startswith(parent_prefix)),
                    next(iter(time_arrays.values())),
                )
                n_t_probe = min(int(t_ds.size), 1000)
                t_vec = np.asarray(t_ds[:n_t_probe], dtype=np.float64)
                diffs = np.diff(t_vec)
                diffs = diffs[np.isfinite(diffs) & (diffs > 0)]
                if diffs.size > 0:
                    dt = float(np.median(diffs))
                    if dt > 0:
                        fs_found = 1.0 / dt

            force_tf = res["format"] in ("SNIRF", "NWB")
            data_2d, n_ch, total_samples = _slice_h5_dataset_to_2d(chosen_ds, force_time_first=force_tf)

            dset_leaf = chosen_name.split("/")[-1]
            if len(ch_names_found) == n_ch:
                ch_names = ch_names_found
            else:
                prefix = dset_leaf if classify_channel_modality(dset_leaf) != "OTHER" else chosen_name.replace("/", "_")
                ch_names = [f"{prefix}_ch{i + 1}" for i in range(n_ch)]

            duration_sec = (total_samples / fs_found) if (fs_found and fs_found > 0) else None
            qc = compute_signal_qc(
                data_2d,
                ch_names,
                per_channel_fs=[fs_found] * n_ch,
                per_channel_duration=[duration_sec] * n_ch,
            )

            res["ok"] = True
            res["n_channels"] = int(n_ch)
            res["channel_names"] = ch_names
            res["sampling_rate_hz"] = round(fs_found, 6) if fs_found is not None else None
            res["n_samples"] = int(total_samples)
            res["duration_sec"] = round(duration_sec, 6) if duration_sec is not None else None
            res["signal_qc"] = qc
            res["modalities_detected"] = _modalities_from_names(ch_names)
            res["metadata"] = {
                "selected_dataset": chosen_name,
                "selected_shape": list(chosen_ds.shape),
                "selected_dtype": str(chosen_ds.dtype),
                "all_numeric_datasets": [
                    {"path": n, "shape": list(d.shape), "dtype": str(d.dtype)}
                    for n, d in candidates[:25]
                ],
            }
            return res
    except Exception as exc:
        res["error"] = f"HDF5 decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 6. MATLAB .mat (v5 & v7.3) Decoder
# ---------------------------------------------------------------------------


def decode_mat(path: Union[str, Path]) -> Dict[str, Any]:
    """Decode MATLAB .mat files (v5 via scipy.io.loadmat and v7.3 via h5py)."""
    p = Path(path)
    res = _base_result(p, "MAT")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res
    if res["file_bytes"] < 32:
        res["error"] = f"Truncated .mat file ({res['file_bytes']} bytes)"
        return res

    if h5py.is_hdf5(str(p)):
        return decode_hdf5(p, fmt_override="MAT_V73")

    try:
        mat = scipy.io.loadmat(str(p), squeeze_me=True, struct_as_record=False)
    except Exception as exc:
        res["error"] = f"MATLAB v5 loadmat failure: {type(exc).__name__}: {exc}"
        return res

    res["format"] = "MAT_V5"
    arrays: List[Tuple[str, np.ndarray]] = []
    fs_found: Optional[float] = None
    ch_names_found: List[str] = []

    def _walk(obj: Any, prefix: str, depth: int) -> None:
        nonlocal fs_found, ch_names_found
        if depth > 4:
            return
        if isinstance(obj, dict):
            items = [(k, v) for k, v in obj.items() if not str(k).startswith("__")]
        elif hasattr(obj, "_fieldnames"):
            items = [(fn, getattr(obj, fn, None)) for fn in obj._fieldnames]
        else:
            return

        for k, v in items:
            kl = str(k).lower()
            full_k = f"{prefix}.{k}" if prefix else str(k)
            if fs_found is None and kl in _FS_ATTR_KEYS:
                fv = _safe_float(v.flat[0] if isinstance(v, np.ndarray) and v.size == 1 else v)
                if fv is not None and fv > 0:
                    fs_found = fv
                continue
            if not ch_names_found and kl in _CH_ATTR_KEYS + ("clab",):
                names = _decode_str_list(v)
                if names:
                    ch_names_found = names
                continue
            if isinstance(v, np.ndarray) and np.issubdtype(v.dtype, np.number):
                if v.ndim >= 1 and v.size >= 16:
                    arrays.append((full_k, v))
            elif isinstance(v, np.ndarray) and v.dtype == object and v.size <= 32:
                for idx, elem in enumerate(v.flat):
                    _walk(elem, f"{full_k}[{idx}]", depth + 1)
            elif hasattr(v, "_fieldnames") or isinstance(v, dict):
                _walk(v, full_k, depth + 1)

    _walk(mat, "", 0)

    if not arrays:
        res["error"] = "No numeric waveform arrays (size >= 16) found in .mat file"
        return res

    arrays.sort(key=lambda kv: (1 if kv[1].ndim == 2 else 0, int(kv[1].size)), reverse=True)
    chosen_name, arr = arrays[0]

    if arr.ndim == 1:
        n_ch, total_s = 1, int(arr.size)
        max_s = max(1, MAX_DECODE_BYTES // 8)
        spans = _stratified_spans(total_s, max_s)
        data_2d = np.concatenate([arr[s : s + c].astype(np.float64) for s, c in spans]).reshape(1, -1)
    elif arr.ndim == 2:
        a, b = arr.shape
        if b <= 512 and a > b:
            arr_2d = arr.T
        else:
            arr_2d = arr
        n_ch, total_s = arr_2d.shape
        max_s = max(1, MAX_DECODE_BYTES // max(1, n_ch * 8))
        spans = _stratified_spans(total_s, max_s)
        data_2d = np.concatenate([arr_2d[:, s : s + c].astype(np.float64) for s, c in spans], axis=1)
    else:
        # 3D+: flatten into (n_ch, total_s)
        dims = arr.shape
        if dims[0] <= 512:
            flat = arr.reshape(dims[0], -1)
        elif dims[1] <= 512:
            flat = arr.transpose(1, 0, *range(2, arr.ndim)).reshape(dims[1], -1)
        else:
            flat = arr.reshape(-1, dims[-1]).T
        n_ch, total_s = flat.shape
        max_s = max(1, MAX_DECODE_BYTES // max(1, n_ch * 8))
        spans = _stratified_spans(total_s, max_s)
        data_2d = np.concatenate([flat[:, s : s + c].astype(np.float64) for s, c in spans], axis=1)

    if len(ch_names_found) == n_ch:
        ch_names = ch_names_found
    else:
        base_lbl = chosen_name.split(".")[-1]
        ch_names = [f"{base_lbl}_ch{i + 1}" for i in range(n_ch)]

    duration_sec = (total_s / fs_found) if (fs_found and fs_found > 0) else None
    qc = compute_signal_qc(
        data_2d,
        ch_names,
        per_channel_fs=[fs_found] * n_ch,
        per_channel_duration=[duration_sec] * n_ch,
    )

    res["ok"] = True
    res["n_channels"] = int(n_ch)
    res["channel_names"] = ch_names
    res["sampling_rate_hz"] = round(fs_found, 6) if fs_found is not None else None
    res["n_samples"] = int(total_s)
    res["duration_sec"] = round(duration_sec, 6) if duration_sec is not None else None
    res["signal_qc"] = qc
    res["modalities_detected"] = _modalities_from_names(ch_names)
    res["metadata"] = {
        "selected_var": chosen_name,
        "selected_shape": list(arr.shape),
        "all_numeric_vars": [
            {"name": n, "shape": list(a.shape), "dtype": str(a.dtype)} for n, a in arrays[:20]
        ],
    }
    return res


# ---------------------------------------------------------------------------
# 7. Pure-Python FIFF (.fif) Binary Tag-Stream Reader (Zero MNE!)
# ---------------------------------------------------------------------------

FIFF_FILE_ID = 100
FIFF_NCHAN = 200
FIFF_SFREQ = 201
FIFF_CH_INFO = 203
FIFF_DATA_BUFFER = 300
FIFF_DATA_SKIP = 301

FIFFT_SHORT = 2
FIFFT_INT = 3
FIFFT_FLOAT = 4
FIFFT_DOUBLE = 5
FIFFT_DAU_PACK16 = 16


def decode_fif_header(path: Union[str, Path]) -> Dict[str, Any]:
    """Pure-Python FIFF binary tag-stream reader verifying magic, sfreq, nchan, ch_info & raw buffers."""
    p = Path(path)
    res = _base_result(p, "FIFF")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res

    file_bytes = res["file_bytes"]
    if file_bytes < 36:
        res["error"] = f"Truncated FIFF file ({file_bytes} < 36 bytes)"
        return res

    try:
        nchan: Optional[int] = None
        sfreq: Optional[float] = None
        ch_names: List[str] = []
        ch_scales: List[float] = []
        ch_kinds: List[int] = []
        raw_buffers: List[Tuple[int, int, int]] = []  # (payload_offset, size, fiff_type)
        tag_count = 0
        max_tags = 500000

        with p.open("rb") as f:
            # Verify FIFF magic: first tag MUST be FIFF_FILE_ID (kind=100, size=20)
            first_hdr = f.read(16)
            kind0, type0, size0, next0 = struct.unpack(">iiii", first_hdr)
            if kind0 != FIFF_FILE_ID or size0 != 20 or (16 + size0) > file_bytes:
                res["error"] = (
                    f"Invalid FIFF magic tag: kind={kind0}, type={type0}, size={size0} (expected kind=100, size=20)"
                )
                return res

            offset = 0
            visited: set[int] = set()
            while 0 <= offset <= file_bytes - 16 and tag_count < max_tags:
                if offset in visited:
                    res["warnings"].append(f"fiff_tag_cycle_detected_at:{offset}")
                    break
                visited.add(offset)
                f.seek(offset)
                hdr = f.read(16)
                if len(hdr) < 16:
                    break
                kind, ttype, size, nxt = struct.unpack(">iiii", hdr)
                if size < 0 or offset + 16 + size > file_bytes:
                    res["error"] = (
                        f"Truncated/corrupt FIFF tag at offset {offset}: kind={kind}, size={size}, file_bytes={file_bytes}"
                    )
                    return res
                tag_count += 1
                payload_off = offset + 16

                if kind == FIFF_NCHAN and size >= 4:
                    nchan = struct.unpack(">i", f.read(4))[0]
                elif kind == FIFF_SFREQ and size >= 4:
                    if ttype == FIFFT_DOUBLE and size >= 8:
                        sfreq = struct.unpack(">d", f.read(8))[0]
                    else:
                        sfreq = struct.unpack(">f", f.read(4))[0]
                elif kind == FIFF_CH_INFO and size >= 96:
                    buf = f.read(96)
                    _scanno, _logno, ch_kind, ch_range, ch_cal = struct.unpack(">iiiff", buf[0:20])
                    name_raw = buf[80:96].split(b"\x00", 1)[0].decode("latin-1", errors="replace").strip()
                    ch_names.append(name_raw or f"CH{len(ch_names) + 1}")
                    scale = float(ch_range * ch_cal)
                    ch_scales.append(scale if (math.isfinite(scale) and scale != 0.0) else 1.0)
                    ch_kinds.append(ch_kind)
                elif kind == FIFF_DATA_BUFFER and size > 0:
                    raw_buffers.append((payload_off, size, ttype))

                if nxt == -1:
                    break
                elif nxt == 0:
                    offset = payload_off + size
                elif nxt > 0:
                    offset = nxt
                else:
                    break

            if nchan is None or nchan <= 0:
                res["error"] = f"Missing or invalid FIFF_NCHAN (200) tag: {nchan}"
                return res
            if sfreq is None or sfreq <= 0 or not math.isfinite(sfreq):
                res["error"] = f"Missing or invalid FIFF_SFREQ (201) tag: {sfreq}"
                return res

            if len(ch_names) < nchan:
                ch_names.extend(f"CH{i + 1}" for i in range(len(ch_names), nchan))
                ch_scales.extend([1.0] * (nchan - len(ch_scales)))
            ch_names = ch_names[:nchan]
            ch_scales = ch_scales[:nchan]

            # Count total samples across FIFF_DATA_BUFFER tags & decode stratified start/mid/end buffers
            type_map = {
                FIFFT_SHORT: (np.dtype(">i2"), 2),
                FIFFT_DAU_PACK16: (np.dtype(">i2"), 2),
                FIFFT_INT: (np.dtype(">i4"), 4),
                FIFFT_FLOAT: (np.dtype(">f4"), 4),
                FIFFT_DOUBLE: (np.dtype(">f8"), 8),
            }
            total_samples = 0
            valid_bufs: List[Tuple[int, int, np.dtype, int]] = []
            for p_off, sz, tt in raw_buffers:
                base_t = tt & 0xFFFF
                if base_t not in type_map:
                    continue
                dt, itemsize = type_map[base_t]
                frame_b = nchan * itemsize
                if sz % frame_b != 0:
                    res["warnings"].append(f"fiff_buffer_nondivisible:{sz}%{frame_b}")
                    continue
                n_s = sz // frame_b
                total_samples += n_s
                valid_bufs.append((p_off, sz, dt, n_s))

            qc = None
            if valid_bufs:
                # Choose stratified buffers up to MAX_DECODE_BYTES
                avg_buf_bytes = max(1, sum(b[1] for b in valid_bufs) // len(valid_bufs))
                max_bufs = max(1, MAX_DECODE_BYTES // avg_buf_bytes)
                spans = _stratified_spans(len(valid_bufs), max_bufs)
                parts: List[np.ndarray] = []
                for s_i, cnt in spans:
                    for b_idx in range(s_i, s_i + cnt):
                        p_off, sz, dt, n_s = valid_bufs[b_idx]
                        f.seek(p_off)
                        raw_b = f.read(sz)
                        arr = np.frombuffer(raw_b, dtype=dt).reshape(n_s, nchan).T.astype(np.float64)
                        parts.append(arr)
                if parts:
                    data_2d = np.concatenate(parts, axis=1) * np.asarray(ch_scales, dtype=np.float64)[:, None]
                    dur = total_samples / sfreq
                    qc = compute_signal_qc(
                        data_2d,
                        ch_names,
                        per_channel_fs=[sfreq] * nchan,
                        per_channel_duration=[dur] * nchan,
                    )
            else:
                res["warnings"].append("no_raw_data_buffer_300_tags")

        duration_sec = (total_samples / sfreq) if total_samples > 0 else 0.0
        res["ok"] = True
        res["n_channels"] = int(nchan)
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = round(float(sfreq), 6)
        res["n_samples"] = int(total_samples)
        res["duration_sec"] = round(float(duration_sec), 6)
        res["signal_qc"] = qc
        res["modalities_detected"] = _modalities_from_names(ch_names)
        res["metadata"] = {
            "tags_scanned": tag_count,
            "raw_buffer_count": len(raw_buffers),
            "ch_info_count": len(ch_kinds),
        }
        return res
    except Exception as exc:
        res["error"] = f"FIFF decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 8. GDF (v1 / v2) & WAV Bonus Binary Biosignal Decoders
# ---------------------------------------------------------------------------

_GDF_DTYPES = {
    1: np.dtype("<i1"),
    2: np.dtype("<u1"),
    3: np.dtype("<i2"),
    4: np.dtype("<u2"),
    5: np.dtype("<i4"),
    6: np.dtype("<u4"),
    16: np.dtype("<f4"),
    17: np.dtype("<f8"),
}


def decode_gdf(path: Union[str, Path]) -> Dict[str, Any]:
    """Decode GDF v1/v2 General Data Format for Biosignals (common in BNCI Horizon 2020)."""
    p = Path(path)
    res = _base_result(p, "GDF")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res
    file_bytes = res["file_bytes"]
    if file_bytes < 256:
        res["error"] = f"Truncated GDF header ({file_bytes} < 256 bytes)"
        return res
    try:
        with p.open("rb") as f:
            hdr = f.read(256)
            magic = hdr[0:8].decode("latin-1", errors="replace")
            if not magic.startswith("GDF "):
                res["error"] = f"Invalid GDF magic: {magic!r}"
                return res
            ver = float(magic[4:8].strip() or 0.0)
            if ver >= 2.0:
                hdr_blocks = struct.unpack("<h", hdr[184:186])[0]
                header_bytes = int(hdr_blocks) * 256
                num_records = struct.unpack("<q", hdr[236:244])[0]
                dur_num, dur_den = struct.unpack("<II", hdr[244:252])
                rec_dur = (dur_num / dur_den) if dur_den > 0 else 0.0
                ns = struct.unpack("<H", hdr[252:254])[0]
            else:
                header_bytes = int(hdr[184:192].decode("latin-1").strip())
                num_records = struct.unpack("<q", hdr[236:244])[0]
                rec_dur = struct.unpack("<d", hdr[244:252])[0]
                ns = struct.unpack("<I", hdr[252:256])[0]

            if ns <= 0 or header_bytes < 256 + ns * 256 or file_bytes < header_bytes:
                res["error"] = f"Invalid/truncated GDF header: ns={ns}, header_bytes={header_bytes}"
                return res
            sig_hdr = f.read(ns * 256)
            labels = [sig_hdr[i * 16 : (i + 1) * 16].decode("latin-1", errors="replace").strip() for i in range(ns)]
            # Offsets in GDF signal header: labels(16), transducer(80), physdim(6+2=8), physmin(8 f8), physmax(8 f8), digmin(8 f8), digmax(8 f8), prefilter(68+12? varies slightly v1/v2)
            # In GDF v2: physmin@104*ns (f8), physmax@112*ns (f8), digmin@120*ns (f8), digmax@128*ns (f8), spr@216*ns (u4), gdf_type@220*ns (u4)
            p_mins = struct.unpack(f"<{ns}d", sig_hdr[104 * ns : 112 * ns])
            p_maxs = struct.unpack(f"<{ns}d", sig_hdr[112 * ns : 120 * ns])
            d_mins = struct.unpack(f"<{ns}d", sig_hdr[120 * ns : 128 * ns])
            d_maxs = struct.unpack(f"<{ns}d", sig_hdr[128 * ns : 136 * ns])
            sprs = struct.unpack(f"<{ns}I", sig_hdr[216 * ns : 220 * ns])
            gtypes = struct.unpack(f"<{ns}I", sig_hdr[220 * ns : 224 * ns])

            dtypes = []
            for gt in gtypes:
                if gt not in _GDF_DTYPES:
                    res["error"] = f"Unsupported GDF channel dtype code: {gt}"
                    return res
                dtypes.append(_GDF_DTYPES[gt])

            record_bytes = sum(sprs[i] * dtypes[i].itemsize for i in range(ns))
            if record_bytes <= 0:
                res["error"] = "Invalid GDF record_bytes=0"
                return res
            data_avail = file_bytes - header_bytes
            if num_records == -1:
                num_records = data_avail // record_bytes
                res["warnings"].append(f"gdf_num_records_inferred:{num_records}")
            if num_records <= 0 or data_avail < num_records * record_bytes:
                res["error"] = f"Truncated GDF data payload ({data_avail} < {num_records * record_bytes})"
                return res

            max_recs = max(1, min(MAX_EDF_RECORDS, MAX_DECODE_BYTES // record_bytes))
            spans = _stratified_spans(num_records, max_recs)
            ch_chunks: List[List[np.ndarray]] = [[] for _ in range(ns)]
            for s_rec, cnt in spans:
                f.seek(header_bytes + s_rec * record_bytes)
                raw = f.read(cnt * record_bytes)
                mv = memoryview(raw)
                for r_i in range(cnt):
                    off = r_i * record_bytes
                    for ch_i in range(ns):
                        sz = sprs[ch_i] * dtypes[ch_i].itemsize
                        arr = np.frombuffer(mv[off : off + sz], dtype=dtypes[ch_i]).astype(np.float64)
                        if d_maxs[ch_i] != d_mins[ch_i] and gtypes[ch_i] < 16:
                            sc = (p_maxs[ch_i] - p_mins[ch_i]) / (d_maxs[ch_i] - d_mins[ch_i])
                            arr = (arr - d_mins[ch_i]) * sc + p_mins[ch_i]
                        ch_chunks[ch_i].append(arr)
                        off += sz

        phys_list = [np.concatenate(c) for c in ch_chunks]
        per_ch_fs = [(sprs[i] / rec_dur) if rec_dur > 0 else None for i in range(ns)]
        dur = num_records * rec_dur if rec_dur > 0 else None
        qc = compute_signal_qc(
            phys_list,
            labels,
            per_channel_fs=per_ch_fs,
            per_channel_duration=[dur] * ns,
        )
        res["ok"] = True
        res["format"] = f"GDF_{magic[4:8].strip()}"
        res["n_channels"] = ns
        res["channel_names"] = labels
        res["sampling_rate_hz"] = _safe_float(per_ch_fs[0])
        res["n_samples"] = int(num_records * sprs[0])
        res["duration_sec"] = round(dur, 6) if dur is not None else None
        res["signal_qc"] = qc
        res["modalities_detected"] = _modalities_from_names(labels)
        return res
    except Exception as exc:
        res["error"] = f"GDF decode failure: {type(exc).__name__}: {exc}"
        return res


def decode_wav(path: Union[str, Path]) -> Dict[str, Any]:
    """Decode PCM/float WAV biosignal/PCG audio files."""
    p = Path(path)
    res = _base_result(p, "WAV")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res
    try:
        sr, data = scipy.io.wavfile.read(str(p))
        if sr <= 0:
            res["error"] = f"Invalid WAV sample rate: {sr}"
            return res
        if data.ndim == 1:
            n_ch = 1
            n_samples = int(data.shape[0])
            data_2d = data.astype(np.float64).reshape(1, -1)
        else:
            n_samples, n_ch = int(data.shape[0]), int(data.shape[1])
            data_2d = data.T.astype(np.float64)
        max_s = max(1, MAX_DECODE_BYTES // max(1, n_ch * 8))
        spans = _stratified_spans(n_samples, max_s)
        sliced = np.concatenate([data_2d[:, s : s + c] for s, c in spans], axis=1)
        ch_names = [f"AUDIO_{i + 1}" for i in range(n_ch)]
        dur = n_samples / float(sr)
        qc = compute_signal_qc(
            sliced,
            ch_names,
            per_channel_fs=[float(sr)] * n_ch,
            per_channel_duration=[dur] * n_ch,
        )
        res["ok"] = True
        res["n_channels"] = n_ch
        res["channel_names"] = ch_names
        res["sampling_rate_hz"] = float(sr)
        res["n_samples"] = n_samples
        res["duration_sec"] = round(dur, 6)
        res["signal_qc"] = qc
        res["modalities_detected"] = ["AUDIO"]
        return res
    except Exception as exc:
        res["error"] = f"WAV decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 9. Tabular / Text / BIDS Physio / Parquet / JSON / VitalDB Decoder
# ---------------------------------------------------------------------------


def _detect_text_encoding(raw_sample: bytes) -> Tuple[str, bool]:
    """Detect utf-8-sig / utf-8 / cp1252 and flag binary garbage."""
    if not raw_sample:
        return "utf-8", False
    nul_frac = raw_sample.count(b"\x00") / len(raw_sample)
    if nul_frac > 0.05:
        return "binary", True
    if raw_sample.startswith(b"\xef\xbb\xbf"):
        try:
            raw_sample.decode("utf-8-sig")
            return "utf-8-sig", False
        except UnicodeDecodeError:
            pass
    try:
        raw_sample.decode("utf-8")
        return "utf-8", False
    except UnicodeDecodeError:
        return "cp1252", False


def _compute_text_stats_from_df(df: pd.DataFrame) -> Dict[str, Any]:
    text_stats: Dict[str, Dict[str, Any]] = {}
    for col in df.columns:
        ser = df[col]
        if ser.dtype == object or pd.api.types.is_string_dtype(ser):
            non_null = ser.dropna().astype(str).str.strip()
            non_empty = non_null[(non_null != "") & (non_null.str.lower() != "n/a") & (non_null.str.lower() != "nan")]
            if len(non_empty) == 0:
                text_stats[str(col)] = {
                    "non_empty_count": 0,
                    "median_len": 0.0,
                    "min_len": 0,
                    "max_len": 0,
                }
            else:
                lens = non_empty.str.len()
                text_stats[str(col)] = {
                    "non_empty_count": int(len(non_empty)),
                    "median_len": round(float(lens.median()), 2),
                    "min_len": int(lens.min()),
                    "max_len": int(lens.max()),
                }
    return text_stats


def _df_missingness_rate(df: pd.DataFrame) -> float:
    total = int(df.size)
    if total == 0:
        return 0.0
    missing = int(df.isna().sum().sum())
    # Also count literal "n/a" or "" in object/string columns
    for col in df.columns:
        if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
            s = df[col].dropna().astype(str).str.strip().str.lower()
            missing += int(((s == "") | (s == "n/a") | (s == "na") | (s == "null")).sum())
    return round(min(1.0, missing / total), 6)


def _load_sidecar_json(
    path: Path, sidecar_json: Optional[Union[Dict[str, Any], str, Path]]
) -> Optional[Dict[str, Any]]:
    if isinstance(sidecar_json, dict):
        return sidecar_json
    if isinstance(sidecar_json, (str, Path)):
        sp = Path(sidecar_json)
        if sp.exists() and sp.is_file():
            return json.loads(sp.read_text(encoding="utf-8-sig"))
        return None
    # Auto-discover *_physio.json sibling if path looks like *_physio.tsv(.gz)
    low = path.name.lower()
    if "_physio.tsv" in low:
        stem = re.sub(r"\.tsv(\.gz)?$", "", path.name, flags=re.IGNORECASE)
        cand = path.parent / f"{stem}.json"
        if cand.exists() and cand.is_file():
            return json.loads(cand.read_text(encoding="utf-8-sig"))
    return None


def decode_tabular_or_text(
    path: Union[str, Path],
    sidecar_json: Optional[Union[Dict[str, Any], str, Path]] = None,
) -> Dict[str, Any]:
    """Decode CSV/TSV/gz/Parquet/JSON/JSONL/TXT/VitalDB & BIDS *_physio.tsv.gz with QC."""
    p = Path(path)
    res = _base_result(p, "TABULAR")
    if not p.exists() or not p.is_file():
        res["error"] = f"File not found: {p}"
        return res
    if res["file_bytes"] == 0:
        res["error"] = "Empty file (0 bytes)"
        return res

    low_name = p.name.lower()

    # 1. VitalDB .vital (gzip + VITA binary header verification)
    if low_name.endswith(".vital"):
        res["format"] = "VITAL"
        try:
            with gzip.open(str(p), "rb") as gz:
                head = gz.read(64)
                if len(head) < 10 or head[0:4] != b"VITA":
                    res["error"] = f"Invalid VitalDB .vital header magic: {head[:8]!r}"
                    return res
                ver = head[4:8].decode("latin-1", errors="replace").strip("\x00")
                # Stream verify gzip integrity up to 20 MB decompressed
                decomp_bytes = len(head)
                while decomp_bytes < 20 * 1024 * 1024:
                    chunk = gz.read(65536)
                    if not chunk:
                        break
                    decomp_bytes += len(chunk)
            res["ok"] = True
            res["metadata"] = {
                "vital_magic": "VITA",
                "vital_version": ver,
                "decompressed_bytes_verified": decomp_bytes,
            }
            return res
        except Exception as exc:
            res["error"] = f"VitalDB .vital gzip/header failure: {type(exc).__name__}: {exc}"
            return res

    # 2. Parquet
    if low_name.endswith(".parquet"):
        res["format"] = "PARQUET"
        try:
            pf = pq.ParquetFile(str(p))
            n_rows = int(pf.metadata.num_rows)
            col_names = list(pf.schema_arrow.names)
            # Read up to 50,000 rows via iter_batches
            dfs = []
            read_rows = 0
            for batch in pf.iter_batches(batch_size=10000):
                dfs.append(batch.to_pandas())
                read_rows += batch.num_rows
                if read_rows >= 50000:
                    break
            df = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame(columns=col_names)
            res["ok"] = True
            res["n_channels"] = len(col_names)
            res["channel_names"] = [str(c) for c in col_names]
            res["n_samples"] = n_rows
            res["metadata"] = {
                "tabular_qc": {
                    "encoding": "parquet_binary",
                    "n_rows": n_rows,
                    "n_cols": len(col_names),
                    "sampled_rows": len(df),
                    "column_names": [str(c) for c in col_names],
                    "missingness_rate": _df_missingness_rate(df),
                    "text_columns_stats": _compute_text_stats_from_df(df),
                    "num_row_groups": pf.num_row_groups,
                }
            }
            return res
        except Exception as exc:
            res["error"] = f"Parquet decode failure: {type(exc).__name__}: {exc}"
            return res

    # 3. JSON / JSONL / JSONL.GZ
    if low_name.endswith((".json", ".jsonl", ".jsonl.gz", ".ndjson")):
        is_gz = low_name.endswith(".gz")
        is_jsonl = low_name.endswith((".jsonl", ".jsonl.gz", ".ndjson"))
        res["format"] = "JSONL" if is_jsonl else "JSON"
        try:
            opener = (lambda: gzip.open(str(p), "rb")) if is_gz else (lambda: p.open("rb"))
            with opener() as bf:
                sample = bf.read(65536)
            enc, is_bin = _detect_text_encoding(sample)
            if is_bin:
                res["error"] = "Binary garbage detected in JSON/JSONL file"
                return res
            if enc == "cp1252":
                res["warnings"].append("fallback_encoding_cp1252")

            if is_jsonl:
                rows_sample: List[Dict[str, Any]] = []
                n_rows = 0
                keys_set: List[str] = []
                seen_k: set[str] = set()
                with opener() as bf:
                    with io.TextIOWrapper(bf, encoding=enc, errors="replace") as tf:
                        for ln in tf:
                            s = ln.strip()
                            if not s:
                                continue
                            obj = json.loads(s)
                            n_rows += 1
                            if len(rows_sample) < 20000:
                                if isinstance(obj, dict):
                                    rows_sample.append(obj)
                                    for k in obj.keys():
                                        if k not in seen_k:
                                            seen_k.add(k)
                                            keys_set.append(str(k))
                                else:
                                    rows_sample.append({"value": obj})
                df = pd.DataFrame(rows_sample) if rows_sample else pd.DataFrame()
                res["ok"] = True
                res["n_samples"] = n_rows
                res["n_channels"] = len(keys_set)
                res["channel_names"] = keys_set
                res["metadata"] = {
                    "tabular_qc": {
                        "encoding": enc,
                        "n_rows": n_rows,
                        "n_cols": len(keys_set),
                        "sampled_rows": len(rows_sample),
                        "column_names": keys_set,
                        "missingness_rate": _df_missingness_rate(df) if not df.empty else 0.0,
                        "text_columns_stats": _compute_text_stats_from_df(df) if not df.empty else {},
                    }
                }
                return res
            else:
                with opener() as bf:
                    raw_text = bf.read().decode(enc, errors="replace")
                data = json.loads(raw_text)
                if isinstance(data, list):
                    n_rows = len(data)
                    sample_list = data[:20000]
                    if sample_list and isinstance(sample_list[0], dict):
                        df = pd.DataFrame(sample_list)
                        cols = [str(c) for c in df.columns]
                    else:
                        df = pd.DataFrame({"value": sample_list})
                        cols = ["value"]
                    res["ok"] = True
                    res["n_samples"] = n_rows
                    res["n_channels"] = len(cols)
                    res["channel_names"] = cols
                    res["metadata"] = {
                        "tabular_qc": {
                            "encoding": enc,
                            "json_root_type": "list",
                            "n_rows": n_rows,
                            "n_cols": len(cols),
                            "column_names": cols,
                            "missingness_rate": _df_missingness_rate(df),
                            "text_columns_stats": _compute_text_stats_from_df(df),
                        }
                    }
                    return res
                elif isinstance(data, dict):
                    keys = [str(k) for k in data.keys()]
                    res["ok"] = True
                    res["n_samples"] = 1
                    res["n_channels"] = len(keys)
                    res["channel_names"] = keys
                    res["metadata"] = {
                        "tabular_qc": {
                            "encoding": enc,
                            "json_root_type": "dict",
                            "n_rows": 1,
                            "n_cols": len(keys),
                            "column_names": keys,
                            "missingness_rate": 0.0,
                            "text_columns_stats": {},
                        }
                    }
                    return res
                else:
                    res["ok"] = True
                    res["n_samples"] = 1
                    res["metadata"] = {"tabular_qc": {"encoding": enc, "json_root_type": type(data).__name__}}
                    return res
        except Exception as exc:
            res["error"] = f"JSON/JSONL decode failure: {type(exc).__name__}: {exc}"
            return res

    # 4. CSV / TSV / CSV.GZ / TSV.GZ / TXT
    is_gz = low_name.endswith(".gz")
    is_tsv = low_name.endswith((".tsv", ".tsv.gz"))
    is_csv = low_name.endswith((".csv", ".csv.gz"))
    is_txt = not (is_tsv or is_csv)

    try:
        opener = (lambda: gzip.open(str(p), "rb")) if is_gz else (lambda: p.open("rb"))
        with opener() as bf:
            sample = bf.read(65536)
        enc, is_bin = _detect_text_encoding(sample)
        if is_bin:
            res["error"] = "Binary garbage detected in text/tabular file"
            return res
        if enc == "cp1252":
            res["warnings"].append("fallback_encoding_cp1252")

        # 4a. Plain text (.txt)
        if is_txt:
            res["format"] = "TEXT"
            n_lines = 0
            non_empty = 0
            line_lens: List[int] = []
            total_chars = 0
            total_words = 0
            with opener() as bf:
                with io.TextIOWrapper(bf, encoding=enc, errors="replace") as tf:
                    for ln in tf:
                        n_lines += 1
                        s = ln.strip()
                        if s:
                            non_empty += 1
                            total_chars += len(s)
                            total_words += len(s.split())
                            if len(line_lens) < 50000:
                                line_lens.append(len(s))
            res["ok"] = True
            res["n_samples"] = n_lines
            res["metadata"] = {
                "tabular_qc": {
                    "encoding": enc,
                    "n_rows": n_lines,
                    "non_empty_lines": non_empty,
                    "total_words": total_words,
                    "total_chars": total_chars,
                    "median_line_len": round(float(np.median(line_lens)), 2) if line_lens else 0.0,
                    "min_line_len": int(min(line_lens)) if line_lens else 0,
                    "max_line_len": int(max(line_lens)) if line_lens else 0,
                }
            }
            return res

        # 4b. Check BIDS *_physio.tsv.gz / *_physio.tsv with sidecar_json
        sidecar = _load_sidecar_json(p, sidecar_json)
        if sidecar is not None and ("SamplingFrequency" in sidecar or "Columns" in sidecar):
            res["format"] = "BIDS_PHYSIO_TSV"
            fs_hz = _safe_float(sidecar.get("SamplingFrequency"))
            cols_decl = sidecar.get("Columns")
            start_time = sidecar.get("StartTime")
            if fs_hz is None or fs_hz <= 0:
                res["error"] = f"Invalid BIDS physio SamplingFrequency: {sidecar.get('SamplingFrequency')!r}"
                return res
            if not isinstance(cols_decl, list) or not cols_decl or not all(isinstance(c, str) and c.strip() for c in cols_decl):
                res["error"] = f"Invalid BIDS physio Columns in sidecar JSON: {cols_decl!r}"
                return res

            col_names = [c.strip() for c in cols_decl]
            n_cols = len(col_names)
            sep = "\t" if is_tsv else ","

            # Stream-parse numeric rows (count all rows, keep stratified/bounded sample for QC if huge)
            all_rows_head: List[List[float]] = []
            n_rows = 0
            max_keep = max(1000, MAX_DECODE_BYTES // max(1, n_cols * 8))
            with opener() as bf:
                with io.TextIOWrapper(bf, encoding=enc, errors="replace") as tf:
                    reader = csv.reader(tf, delimiter=sep)
                    for row_idx, row in enumerate(reader):
                        if not row or all(cell.strip() == "" for cell in row):
                            continue
                        # Detect accidental header row matching Columns
                        if row_idx == 0 and [c.strip().lower() for c in row[:n_cols]] == [c.lower() for c in col_names]:
                            res["warnings"].append("bids_physio_unexpected_header_row_skipped")
                            continue
                        n_rows += 1
                        if len(all_rows_head) < max_keep:
                            vals: List[float] = []
                            for ci in range(n_cols):
                                cell = row[ci].strip() if ci < len(row) else ""
                                if not cell or cell.lower() in ("n/a", "na", "nan", "null"):
                                    vals.append(float("nan"))
                                else:
                                    try:
                                        vals.append(float(cell))
                                    except ValueError:
                                        vals.append(float("nan"))
                            all_rows_head.append(vals)

            if n_rows == 0:
                res["error"] = "Empty BIDS physio data file (0 numeric rows)"
                return res

            data_2d = np.asarray(all_rows_head, dtype=np.float64).T  # (n_cols, n_kept)
            duration_sec = n_rows / fs_hz
            qc = compute_signal_qc(
                data_2d,
                col_names,
                per_channel_fs=[fs_hz] * n_cols,
                per_channel_duration=[duration_sec] * n_cols,
            )
            res["ok"] = True
            res["n_channels"] = n_cols
            res["channel_names"] = col_names
            res["sampling_rate_hz"] = round(fs_hz, 6)
            res["n_samples"] = n_rows
            res["duration_sec"] = round(duration_sec, 6)
            res["signal_qc"] = qc
            res["modalities_detected"] = _modalities_from_names(col_names)
            res["metadata"] = {
                "sidecar_json": sidecar,
                "start_time": start_time,
                "tabular_qc": {
                    "encoding": enc,
                    "n_rows": n_rows,
                    "n_cols": n_cols,
                    "sampled_rows": len(all_rows_head),
                    "column_names": col_names,
                    "missingness_rate": qc["nan_inf_frac"],
                },
            }
            return res

        # 4c. Regular CSV / TSV tabular file
        res["format"] = "TABULAR_TSV" if is_tsv else "TABULAR_CSV"
        sep = "\t" if is_tsv else ","

        # Count exact total rows (excluding header) & read bounded DataFrame for stats
        with opener() as bf:
            with io.TextIOWrapper(bf, encoding=enc, errors="replace") as tf:
                df = pd.read_csv(
                    tf,
                    sep=sep,
                    nrows=50000,
                    keep_default_na=True,
                    na_values=["n/a", "N/A", "NA", "null", "NULL"],
                    low_memory=False,
                    on_bad_lines="warn",
                )

        # Exact row count via fast line scan
        exact_rows = 0
        with opener() as bf:
            with io.TextIOWrapper(bf, encoding=enc, errors="replace") as tf:
                first = True
                for ln in tf:
                    if not ln.strip():
                        continue
                    if first:
                        first = False
                        continue
                    exact_rows += 1

        col_names = [str(c).strip() for c in df.columns]
        miss_rate = _df_missingness_rate(df)
        text_stats = _compute_text_stats_from_df(df)

        res["ok"] = True
        res["n_channels"] = len(col_names)
        res["channel_names"] = col_names
        res["n_samples"] = exact_rows
        res["metadata"] = {
            "tabular_qc": {
                "encoding": enc,
                "n_rows": exact_rows,
                "n_cols": len(col_names),
                "sampled_rows": len(df),
                "column_names": col_names,
                "missingness_rate": miss_rate,
                "text_columns_stats": text_stats,
            }
        }

        # Bonus: if pure biosignal waveform CSV (e.g. BIDMC *_Signals.csv with PLETH/RESP/II + Time), compute signal_qc!
        if len(df) >= 32 and len(col_names) >= 2:
            sig_cols: List[str] = []
            time_col: Optional[str] = None
            for c in col_names:
                cl = c.lower()
                if cl.startswith("time") or cl in ("t", "timestamp", "seconds", "sec"):
                    if pd.api.types.is_numeric_dtype(df[c]):
                        time_col = c
                    continue
                if pd.api.types.is_numeric_dtype(df[c]) and classify_channel_modality(c) in PHYSIOLOGICAL_MODALITIES:
                    sig_cols.append(c)
            if sig_cols:
                fs_est = None
                if time_col is not None:
                    tv = df[time_col].to_numpy(dtype=np.float64)
                    diffs = np.diff(tv[np.isfinite(tv)])
                    diffs = diffs[diffs > 0]
                    if diffs.size > 0:
                        fs_est = 1.0 / float(np.median(diffs))
                dur_est = (exact_rows / fs_est) if (fs_est and fs_est > 0) else None
                arr_2d = np.vstack([df[c].to_numpy(dtype=np.float64) for c in sig_cols])
                res["signal_qc"] = compute_signal_qc(
                    arr_2d,
                    sig_cols,
                    per_channel_fs=[fs_est] * len(sig_cols),
                    per_channel_duration=[dur_est] * len(sig_cols),
                )
                res["sampling_rate_hz"] = round(fs_est, 6) if fs_est else None
                res["duration_sec"] = round(dur_est, 6) if dur_est else None
                res["modalities_detected"] = _modalities_from_names(sig_cols)

        return res
    except Exception as exc:
        res["error"] = f"Tabular/text decode failure: {type(exc).__name__}: {exc}"
        return res


# ---------------------------------------------------------------------------
# 10. Auto-Dispatch Decoder
# ---------------------------------------------------------------------------


def decode_any(
    path: Union[str, Path],
    sidecar_json: Optional[Union[Dict[str, Any], str, Path]] = None,
) -> Dict[str, Any]:
    """Auto-dispatch binary or tabular biosignal decoding by extension & magic bytes."""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return _base_result(p, "UNKNOWN", ok=False, error=f"File not found: {p}")

    low = p.name.lower()
    if low.endswith((".edf", ".edf+", ".bdf", ".bdf+", ".rec")):
        return decode_edf_bdf(p)
    if low.endswith(".vhdr"):
        return decode_brainvision(p)
    if low.endswith(".set"):
        return decode_eeglab_set(p)
    if low.endswith(".hea"):
        return decode_wfdb_hea(p)
    if low.endswith((".h5", ".hdf5", ".snirf", ".nwb")):
        return decode_hdf5(p)
    if low.endswith(".mat"):
        return decode_mat(p)
    if low.endswith((".fif", ".fif.gz")):
        if low.endswith(".fif.gz"):
            res = _base_result(p, "FIFF")
            res["error"] = "Compressed .fif.gz must be extracted before decode_fif_header"
            return res
        return decode_fif_header(p)
    if low.endswith(".gdf"):
        return decode_gdf(p)
    if low.endswith(".wav"):
        return decode_wav(p)
    if low.endswith(
        (".csv", ".tsv", ".csv.gz", ".tsv.gz", ".parquet", ".json", ".jsonl", ".jsonl.gz", ".ndjson", ".txt", ".vital")
    ):
        return decode_tabular_or_text(p, sidecar_json=sidecar_json)

    # Magic-byte fallback for extensionless files
    try:
        with p.open("rb") as f:
            head = f.read(16)
    except Exception as exc:
        return _base_result(p, "UNKNOWN", ok=False, error=f"Cannot read magic bytes: {exc}")

    if head.startswith(b"\xffBIOSEMI") or head[0:8] == b"0       ":
        return decode_edf_bdf(p)
    if head.startswith(b"\x89HDF\r\n\x1a\n"):
        return decode_hdf5(p)
    if head.startswith(b"GDF "):
        return decode_gdf(p)
    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        return decode_wav(p)
    if head.startswith(b"PAR1"):
        return decode_tabular_or_text(p, sidecar_json=sidecar_json)
    if len(head) >= 12 and struct.unpack(">iii", head[0:12])[0] == FIFF_FILE_ID and struct.unpack(">iii", head[0:12])[2] == 20:
        return decode_fif_header(p)

    return _base_result(p, "UNKNOWN", ok=False, error=f"Unsupported file extension/magic: {p.name}")


# ---------------------------------------------------------------------------
# 11. Strict L4 Waveform Synchronization Verifier
# ---------------------------------------------------------------------------


def _extract_active_modalities(
    item: Dict[str, Any],
) -> Tuple[Dict[str, Dict[str, Any]], Optional[float]]:
    """Extract per-modality active channel summaries & item duration from a decoded dict."""
    if not isinstance(item, dict) or not item.get("ok"):
        return {}, None
    qc = item.get("signal_qc")
    if not isinstance(qc, dict):
        return {}, _safe_float(item.get("duration_sec"))

    item_dur = _safe_float(item.get("duration_sec"))
    per_ch = qc.get("per_channel")
    mod_summary: Dict[str, Dict[str, Any]] = {}

    if isinstance(per_ch, list) and per_ch:
        for ch in per_ch:
            mod = str(ch.get("modality") or classify_channel_modality(str(ch.get("name", ""))))
            if mod not in PHYSIOLOGICAL_MODALITIES:
                continue
            ch_active = bool(
                ch.get("active", False)
                and not ch.get("is_flatline", True)
                and not ch.get("is_all_zero", True)
                and (_safe_float(ch.get("nan_inf_frac")) or 0.0) < 0.5
                and (_safe_float(ch.get("clipped_frac")) or 0.0) < 0.5
                and (_safe_float(ch.get("rms")) or 0.0) > 0.0
            )
            ch_dur = _safe_float(ch.get("duration_sec"))
            if ch_dur is None:
                ch_dur = item_dur
            entry = mod_summary.setdefault(
                mod,
                {
                    "total_channels": 0,
                    "active_channels": 0,
                    "max_rms": 0.0,
                    "duration_sec": ch_dur,
                },
            )
            entry["total_channels"] += 1
            if ch_active:
                entry["active_channels"] += 1
                entry["max_rms"] = max(entry["max_rms"], float(_safe_float(ch.get("rms")) or 0.0))
                if ch_dur is not None:
                    entry["duration_sec"] = ch_dur
        return mod_summary, item_dur

    # Fallback for minimal synthetic test dicts without per_channel
    ch_names = item.get("channel_names") or []
    flat_set = set(qc.get("flatline_channels") or [])
    zero_set = set(qc.get("all_zero_channels") or [])
    nan_frac = _safe_float(qc.get("nan_inf_frac"))
    clip_frac = _safe_float(qc.get("clipped_frac"))
    rms_med = _safe_float(qc.get("rms_median"))
    global_ok = (
        (nan_frac is not None and nan_frac < 0.5)
        and (clip_frac is None or clip_frac < 0.5)
        and (rms_med is not None and rms_med > 0.0)
    )
    for name in ch_names:
        mod = classify_channel_modality(str(name))
        if mod not in PHYSIOLOGICAL_MODALITIES:
            continue
        entry = mod_summary.setdefault(
            mod,
            {"total_channels": 0, "active_channels": 0, "max_rms": rms_med or 0.0, "duration_sec": item_dur},
        )
        entry["total_channels"] += 1
        if global_ok and name not in flat_set and name not in zero_set:
            entry["active_channels"] += 1
    return mod_summary, item_dur


def verify_l4_waveform_sync(
    decoded_items: Sequence[Dict[str, Any]],
    bids_physio_pairs: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Strictly verify L4 waveform-level multimodal synchronization.

    Requires:
    - >= 2 distinct physiological modalities genuinely decoded (ok=True),
    - each having >= 1 active non-flatline, non-all-zero, <50% NaN/clipped channel (rms > 0),
    - AND verified timing:
        (A) Same binary container / paired streams with
            |dur_A - dur_B| <= max(1.0, 0.005 * max(dur_A, dur_B)) and dur > 0, OR
        (B) BIDS eeg/ + physio pair with finite relative StartTime (|StartTime| <= 1e7,
            rejecting Unix Epoch timestamps!), positive SamplingFrequency, valid Columns,
            and actual decoded overlap_sec > 0.
    """
    per_modality_qc: Dict[str, Dict[str, Any]] = {}
    verified_mods_same: Dict[str, float] = {}
    best_timing_delta: Optional[float] = None
    best_overlap: float = 0.0
    reasons: List[str] = []

    # --- Path A: Same-container verification (STRICTLY per individual container, NEVER stitching across separate files!) ---
    ok_items = [it for it in (decoded_items or []) if isinstance(it, dict) and it.get("ok")]
    if not ok_items and not bids_physio_pairs:
        return {
            "l4_verified": False,
            "verified_modalities": [],
            "timing_delta_sec": None,
            "overlap_sec": 0.0,
            "reason": "no_ok_decoded_items",
            "per_modality_qc": {},
        }

    best_container_qc: Dict[str, Dict[str, Any]] = {}
    for item in ok_items:
        mods_info, item_dur = _extract_active_modalities(item)
        item_mod_durs: Dict[str, float] = {}
        for mod, info in mods_info.items():
            prev = per_modality_qc.get(mod)
            if prev is None or info["active_channels"] > prev["active_channels"]:
                per_modality_qc[mod] = dict(info)
            if info["active_channels"] >= 1:
                dur = info.get("duration_sec") if info.get("duration_sec") is not None else item_dur
                if dur is not None and math.isfinite(dur) and dur > 0:
                    if mod not in item_mod_durs or dur > item_mod_durs[mod]:
                        item_mod_durs[mod] = float(dur)

        if len(item_mod_durs) < 2:
            continue

        # Evaluate timing agreement strictly INSIDE this single container
        durs = list(item_mod_durs.values())
        max_d = max(durs)
        min_d = min(durs)
        delta = max_d - min_d
        tol = max(1.0, 0.005 * max_d)
        cand_mods: Dict[str, float] = {}
        cand_delta: Optional[float] = None
        cand_overlap: float = 0.0

        if delta <= tol:
            cand_mods = dict(item_mod_durs)
            cand_delta = round(delta, 6)
            cand_overlap = round(min_d, 6)
        else:
            best_subset: Dict[str, float] = {}
            mod_items = sorted(item_mod_durs.items(), key=lambda kv: kv[1])
            for i in range(len(mod_items)):
                anchor_m, anchor_d = mod_items[i]
                grp = {anchor_m: anchor_d}
                for j in range(i + 1, len(mod_items)):
                    m2, d2 = mod_items[j]
                    if abs(d2 - anchor_d) <= max(1.0, 0.005 * max(d2, anchor_d)):
                        grp[m2] = d2
                if len(grp) > len(best_subset):
                    best_subset = grp
            if len(best_subset) >= 2:
                cand_mods = best_subset
                cand_delta = round(max(best_subset.values()) - min(best_subset.values()), 6)
                cand_overlap = round(min(best_subset.values()), 6)
                reasons.append("partial_modality_duration_mismatch_excluded")
            else:
                reasons.append(f"duration_mismatch:delta={delta:.3f}s>tol={tol:.3f}s")

        if len(cand_mods) >= 2:
            if (len(cand_mods), cand_overlap) > (len(verified_mods_same), best_overlap):
                verified_mods_same = cand_mods
                best_timing_delta = cand_delta
                best_overlap = cand_overlap
                best_container_qc = {m: dict(mods_info[m]) for m in cand_mods if m in mods_info}

    if not verified_mods_same and ok_items and not any("duration_mismatch" in r for r in reasons):
        reasons.append("no_single_container_with_2_active_physiological_modalities")

    # --- Path B: BIDS eeg/ + physio pairs ---
    verified_mods_bids: set[str] = set()
    bids_delta: Optional[float] = None
    bids_overlap: float = 0.0
    bids_fail_reasons: List[str] = []

    for pair in (bids_physio_pairs or []):
        primary = pair.get("primary") or pair.get("eeg")
        physio = pair.get("physio")
        if not isinstance(primary, dict) or not primary.get("ok"):
            bids_fail_reasons.append("bids_primary_not_ok")
            continue
        if not isinstance(physio, dict) or not physio.get("ok"):
            bids_fail_reasons.append("bids_physio_not_ok")
            continue

        p_json = pair.get("physio_json") or (physio.get("metadata") or {}).get("sidecar_json") or {}
        if not isinstance(p_json, dict):
            bids_fail_reasons.append("bids_physio_missing_sidecar_json")
            continue

        fs_val = _safe_float(p_json.get("SamplingFrequency"))
        cols = p_json.get("Columns")
        st_raw = p_json.get("StartTime")
        st_val = _safe_float(st_raw)

        if fs_val is None or fs_val <= 0:
            bids_fail_reasons.append("bids_physio_invalid_sampling_frequency")
            continue
        if not isinstance(cols, list) or not cols or not all(isinstance(c, str) and c.strip() for c in cols):
            bids_fail_reasons.append("bids_physio_invalid_columns")
            continue
        if st_raw is None or st_val is None:
            bids_fail_reasons.append("bids_physio_missing_or_nonfinite_starttime")
            continue
        if abs(st_val) > 1e7:
            bids_fail_reasons.append(f"unix_epoch_starttime_rejected:{st_val}")
            continue

        prim_start = _safe_float(pair.get("primary_start_time", 0.0))
        if prim_start is None or abs(prim_start) > 1e7:
            bids_fail_reasons.append("bids_primary_invalid_starttime")
            continue

        prim_mods, prim_dur = _extract_active_modalities(primary)
        phys_mods, phys_dur = _extract_active_modalities(physio)
        for m, info in {**prim_mods, **phys_mods}.items():
            prev = per_modality_qc.get(m)
            if prev is None or info["active_channels"] > prev["active_channels"]:
                per_modality_qc[m] = dict(info)

        if prim_dur is None or prim_dur <= 0 or phys_dur is None or phys_dur <= 0:
            bids_fail_reasons.append("bids_nonpositive_duration")
            continue

        prim_active = {m for m, info in prim_mods.items() if info["active_channels"] >= 1}
        phys_active = {m for m, info in phys_mods.items() if info["active_channels"] >= 1}
        if not prim_active:
            bids_fail_reasons.append("bids_primary_no_active_physiological_modality")
            continue
        if not phys_active:
            bids_fail_reasons.append("bids_physio_channels_inactive_or_flatline")
            continue
        combined = prim_active | phys_active
        if len(combined) < 2:
            bids_fail_reasons.append("bids_pair_fewer_than_2_distinct_modalities")
            continue

        p0, p1 = prim_start, prim_start + prim_dur
        q0, q1 = st_val, st_val + phys_dur
        ov = max(0.0, min(p1, q1) - max(p0, q0))
        if ov <= 0.0:
            bids_fail_reasons.append(
                f"no_temporal_overlap:primary=[{p0:.2f},{p1:.2f}],physio=[{q0:.2f},{q1:.2f}]"
            )
            continue

        verified_mods_bids |= combined
        delta_pair = abs(st_val - prim_start)
        if bids_overlap == 0.0 or ov > bids_overlap:
            bids_overlap = round(ov, 6)
            bids_delta = round(delta_pair, 6)

    # Combine Path A and Path B results (strictly from verified container / verified BIDS pairs)
    all_verified = sorted(set(verified_mods_same.keys()) | verified_mods_bids)
    if len(all_verified) >= 2:
        if verified_mods_same and verified_mods_bids:
            final_delta = best_timing_delta if best_timing_delta is not None else bids_delta
            final_overlap = max(best_overlap, bids_overlap)
            reason = "verified_same_container_and_bids_physio"
            verified_qc = {**per_modality_qc, **best_container_qc}
        elif verified_mods_bids:
            final_delta = bids_delta
            final_overlap = bids_overlap
            reason = "verified_bids_physio_overlap"
            verified_qc = {m: per_modality_qc[m] for m in all_verified if m in per_modality_qc}
        else:
            final_delta = best_timing_delta
            final_overlap = best_overlap
            reason = "verified_same_container_sync"
            verified_qc = best_container_qc
        return {
            "l4_verified": True,
            "verified_modalities": all_verified,
            "timing_delta_sec": final_delta,
            "overlap_sec": round(float(final_overlap), 6),
            "reason": reason,
            "per_modality_qc": verified_qc,
        }

    # Not verified: prioritize explicit BIDS failure reason if BIDS pairs were tested
    all_reasons = bids_fail_reasons + reasons
    return {
        "l4_verified": False,
        "verified_modalities": [],
        "timing_delta_sec": None,
        "overlap_sec": 0.0,
        "reason": "; ".join(all_reasons) if all_reasons else "l4_criteria_not_met",
        "per_modality_qc": per_modality_qc,
    }
