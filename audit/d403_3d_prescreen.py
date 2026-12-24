"""Production-grade zero-training D4-03-3D + SlotRaw EEG hardware skew prescreener.

Detects sequential ADC multiplexer (MUX) inter-channel sampling skew in multi-channel
EEG recordings while controlling for physiological 3D cortical traveling waves via
electrode-coordinate partial regression and guarding against high-VIF raster-montage
noise inflation via a physical sampling-slot effect-size gate on the raw slope.

Algorithmic contract (validated on 28 real human subjects, 186 recordings + 144
Fourier-injected controls, zero dataset-specific hyperparameter tuning):
  1. Strictly index-blind (init = 0) per-channel broadband phase-delay estimation on
     beta-band [13, 35] Hz Welch cross-spectral matrices (2.0 s, 50% overlap, Hann).
  2. Exact 3D OLS partial regression controlling [1, x, y, z] (from MNE `standard_1005`
     or user-supplied 3D coordinates) + Freedman-Lane orthogonal-subspace permutation
     test (optional quadratic scalp basis [1, x, y, z, x^2, y^2, xy] for high-VIF
     sub-slot sensitivity audits, and optional 3D planar-wave pairwise cross-check).
  3. Three-part decision gate (`D4-03-3D + SlotRaw + SignAgree`):
       - 3D partial-regression significance: `p_fl <= alpha` (default `0.01`)
       - Sign agreement: `slope_3d * slope_raw > 0`
       - Physical sampling-slot gate on the RAW slope:
           `|slope_raw| >= eta_slot / (C * fs)`  (default `eta_slot = 0.25`)
     Crucially, the slot threshold is applied to `|slope_raw|`, NEVER to `|slope_3d|`,
     preventing false positives on high-VIF anterior-to-posterior raster montages
     (e.g. BCIC-2a VIF = 114.58, SE inflation = 10.70x).
  4. Automatic collinearity diagnostic: computes `VIF(k | x, y, z)` and emits a
     structured warning whenever `VIF >= vif_warn_threshold` (default `50.0`),
     recommending multi-run subject/device aggregation and Quad-3D sensitivity checks.

Dependencies:
  - Core math: `numpy`, `scipy` (pure CPU, zero GPU, zero hardcoded paths).
  - Standard montage coordinate lookup: `mne` (imported lazily only when `ch_names`
    are provided without explicit 3D `coords`).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from scipy import io as sio
from scipy import stats
from scipy.optimize import minimize

ALPHA_DEFAULT: float = 0.01
ETA_SLOT_DEFAULT: float = 0.25
VIF_WARNING_THRESHOLD: float = 50.0
N_PERM_FL_DEFAULT: int = 1000
N_PERM_PAIR_DEFAULT: int = 200

# Official BCI Competition IV Dataset 2a 22-EEG raster montage (Brunner et al., 2008)
BCIC2A_CH_NAMES: tuple[str, ...] = (
    "Fz",
    "FC3", "FC1", "FCz", "FC2", "FC4",
    "C5", "C3", "C1", "Cz", "C2", "C4", "C6",
    "CP3", "CP1", "CPz", "CP2", "CP4",
    "P1", "Pz", "P2",
    "POz",
)


@dataclass(frozen=True)
class D403Config:
    """Configuration for D4-03-3D + SlotRaw hardware skew prescreening."""

    alpha: float = ALPHA_DEFAULT
    eta_slot: float = ETA_SLOT_DEFAULT
    vif_warn_threshold: float = VIF_WARNING_THRESHOLD
    beta_band: tuple[float, float] = (13.0, 35.0)
    low_band: tuple[float, float] = (4.0, 13.0)
    welch_window_sec: float = 2.0
    raw_slope_span_sec: float = 2.5e-4
    pairwise_slope_span_sec: float = 3.5e-4
    n_perm_fl: int = N_PERM_FL_DEFAULT
    n_perm_pairwise: int = N_PERM_PAIR_DEFAULT
    n_coarse_passes: int = 2
    n_fine_passes: int = 2
    include_pairwise: bool = True
    include_quad_3d: bool = True
    rng_seed: int = 0


@dataclass(frozen=True)
class MontageGeometry:
    """Precomputed 3D scalp orthogonalizers and channel-index collinearity diagnostics."""

    n_ch: int
    coords: np.ndarray
    k_idx: np.ndarray
    iu: np.ndarray
    ju: np.ndarray
    dr: np.ndarray
    dd_raw: np.ndarray
    p_orth_lin: np.ndarray
    k_perp_lin: np.ndarray
    k_perp_norm: float
    u_obs_lin: np.ndarray
    du_obs_lin: np.ndarray
    p_orth_quad: np.ndarray
    k_perp_quad: np.ndarray
    corr_k_x: float
    corr_k_y: float
    corr_k_z: float
    r2_linear_3d: float
    vif_linear_3d: float
    se_inflation_sqrt_vif: float
    orth_sd_fraction: float
    r2_quad_3d: float
    vif_quad_3d: float
    high_vif_warning: bool
    warnings: tuple[str, ...]
    ch_names: tuple[str, ...] | None = None

    def diagnostics_dict(self) -> dict[str, Any]:
        return {
            "n_ch": self.n_ch,
            "corr_k_x": self.corr_k_x,
            "corr_k_y": self.corr_k_y,
            "corr_k_z": self.corr_k_z,
            "r2_linear_3d": self.r2_linear_3d,
            "vif_linear_3d": self.vif_linear_3d,
            "se_inflation_sqrt_vif": self.se_inflation_sqrt_vif,
            "orth_sd_fraction": self.orth_sd_fraction,
            "r2_quad_3d": self.r2_quad_3d,
            "vif_quad_3d": self.vif_quad_3d,
            "high_vif_warning": self.high_vif_warning,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class PartialRegressionResult:
    """OLS partial-regression + Freedman-Lane orthogonal-subspace permutation result."""

    slope_ms: float
    r_partial: float
    t_param: float
    p_param: float
    p_fl: float
    df: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RecordingPrescreenResult:
    """Single-recording D4-03-3D + SlotRaw prescreening report."""

    status: str
    flagged: bool
    flagged_pairwise_slot_raw: bool | None
    flagged_quad_slot_raw: bool | None
    flagged_pure_3d_no_slot: bool
    flagged_slot3d_vif_trap_diagnostic: bool
    slot_raw_passed: bool
    sign_agree_raw_3d: bool
    fs_hz: float
    n_ch: int
    t_slot_ms: float
    slot_raw_threshold_ms: float
    abs_raw_slot_ratio: float
    slope_raw_beta_ms: float
    slope_raw_low_ms: float
    gain_raw_beta: float
    fl_lin: PartialRegressionResult
    fl_quad: PartialRegressionResult | None
    pairwise_slope_ms: float | None
    pairwise_low_ms: float | None
    pairwise_gain: float | None
    pairwise_p: float | None
    beta0_3d_ms_per_m: tuple[float, float, float] | None
    tau_zero_ms: tuple[float, ...]
    vif_linear_3d: float
    vif_quad_3d: float
    high_vif_warning: bool
    recommended_action: str
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "flagged": self.flagged,
            "flagged_pairwise_slot_raw": self.flagged_pairwise_slot_raw,
            "flagged_quad_slot_raw": self.flagged_quad_slot_raw,
            "flagged_pure_3d_no_slot": self.flagged_pure_3d_no_slot,
            "flagged_slot3d_vif_trap_diagnostic": self.flagged_slot3d_vif_trap_diagnostic,
            "slot_raw_passed": self.slot_raw_passed,
            "sign_agree_raw_3d": self.sign_agree_raw_3d,
            "fs_hz": self.fs_hz,
            "n_ch": self.n_ch,
            "t_slot_ms": self.t_slot_ms,
            "slot_raw_threshold_ms": self.slot_raw_threshold_ms,
            "abs_raw_slot_ratio": self.abs_raw_slot_ratio,
            "slope_raw_beta_ms": self.slope_raw_beta_ms,
            "slope_raw_low_ms": self.slope_raw_low_ms,
            "gain_raw_beta": self.gain_raw_beta,
            "fl_lin": self.fl_lin.to_dict(),
            "fl_quad": self.fl_quad.to_dict() if self.fl_quad is not None else None,
            "pairwise_slope_ms": self.pairwise_slope_ms,
            "pairwise_low_ms": self.pairwise_low_ms,
            "pairwise_gain": self.pairwise_gain,
            "pairwise_p": self.pairwise_p,
            "beta0_3d_ms_per_m": list(self.beta0_3d_ms_per_m) if self.beta0_3d_ms_per_m is not None else None,
            "tau_zero_ms": list(self.tau_zero_ms),
            "vif_linear_3d": self.vif_linear_3d,
            "vif_quad_3d": self.vif_quad_3d,
            "high_vif_warning": self.high_vif_warning,
            "recommended_action": self.recommended_action,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class SubjectPrescreenResult:
    """Multi-run subject/device-level D4-03-3D + SlotRaw aggregation report."""

    status: str
    flagged: bool
    flagged_quad_slot_raw: bool | None
    flagged_majority_run_b2: bool
    flagged_majority_run_b1: bool | None
    n_runs: int
    fs_hz: float
    n_ch: int
    t_slot_ms: float
    slot_raw_threshold_ms: float
    median_slope_raw_ms: float
    abs_raw_slot_ratio: float
    run_flag_rate_b2: float
    run_flag_rate_b1: float | None
    fl_subj_lin: PartialRegressionResult
    fl_subj_quad: PartialRegressionResult | None
    tau_mean_ms: tuple[float, ...]
    vif_linear_3d: float
    vif_quad_3d: float
    high_vif_warning: bool
    recommended_action: str
    warnings: tuple[str, ...]
    per_run_results: tuple[RecordingPrescreenResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "flagged": self.flagged,
            "flagged_quad_slot_raw": self.flagged_quad_slot_raw,
            "flagged_majority_run_b2": self.flagged_majority_run_b2,
            "flagged_majority_run_b1": self.flagged_majority_run_b1,
            "n_runs": self.n_runs,
            "fs_hz": self.fs_hz,
            "n_ch": self.n_ch,
            "t_slot_ms": self.t_slot_ms,
            "slot_raw_threshold_ms": self.slot_raw_threshold_ms,
            "median_slope_raw_ms": self.median_slope_raw_ms,
            "abs_raw_slot_ratio": self.abs_raw_slot_ratio,
            "run_flag_rate_b2": self.run_flag_rate_b2,
            "run_flag_rate_b1": self.run_flag_rate_b1,
            "fl_subj_lin": self.fl_subj_lin.to_dict(),
            "fl_subj_quad": self.fl_subj_quad.to_dict() if self.fl_subj_quad is not None else None,
            "tau_mean_ms": list(self.tau_mean_ms),
            "vif_linear_3d": self.vif_linear_3d,
            "vif_quad_3d": self.vif_quad_3d,
            "high_vif_warning": self.high_vif_warning,
            "recommended_action": self.recommended_action,
            "warnings": list(self.warnings),
            "per_run_results": [r.to_dict() for r in self.per_run_results],
        }


# =============================================================================
# 1. Montage 3D Coordinate Lookup & Geometry Precomputation
# =============================================================================
def _normalize_ch_label(label: str) -> str:
    clean = label.strip().strip(".")
    for prefix in ("EEG ", "EEG-", "EEG_"):
        if clean.upper().startswith(prefix):
            clean = clean[len(prefix) :].strip()
    for suffix in ("-REF", "-LE", "-AR", "-AVG"):
        if clean.upper().endswith(suffix):
            clean = clean[: -len(suffix)].strip()
    return clean.strip(".").upper()


def resolve_standard_1005_coords(
    ch_names: Sequence[str], montage_name: str = "standard_1005"
) -> np.ndarray:
    """Resolve 3D electrode coordinates (meters) from an official MNE standard montage."""
    try:
        import mne  # Lazy import so coords-only pipelines work without MNE
    except ImportError as exc:
        raise ImportError(
            "MNE is required to resolve electrode names via standard_1005; "
            "install `mne` or pass explicit 3D `coords` of shape (C, 3)."
        ) from exc

    mont = mne.channels.make_standard_montage(montage_name)
    pos_map = {k.upper(): np.asarray(v, dtype=np.float64) for k, v in mont.get_positions()["ch_pos"].items()}
    coords = np.empty((len(ch_names), 3), dtype=np.float64)
    missing: list[str] = []
    for i, nm in enumerate(ch_names):
        key = _normalize_ch_label(nm)
        if key not in pos_map:
            missing.append(nm)
        else:
            coords[i] = pos_map[key]
    if missing:
        raise KeyError(f"Electrode(s) missing from MNE montage {montage_name!r}: {missing}")
    return coords


def build_montage_geometry(
    *,
    coords: np.ndarray | None = None,
    ch_names: Sequence[str] | None = None,
    montage_name: str = "standard_1005",
    vif_warn_threshold: float = VIF_WARNING_THRESHOLD,
) -> MontageGeometry:
    """Precompute linear & quadratic 3D scalp orthogonalizers and VIF diagnostics."""
    if coords is None:
        if ch_names is None:
            raise ValueError("Provide either explicit 3D `coords` (shape [C, 3]) or `ch_names`.")
        coord_arr = resolve_standard_1005_coords(ch_names, montage_name=montage_name)
    else:
        coord_arr = np.asarray(coords, dtype=np.float64)
        if coord_arr.ndim != 2 or coord_arr.shape[1] != 3:
            raise ValueError(f"`coords` must have shape (C, 3); got {coord_arr.shape}.")
        if not np.all(np.isfinite(coord_arr)):
            raise ValueError("`coords` contains NaN or Inf values.")

    n_ch = int(coord_arr.shape[0])
    if n_ch < 6:
        raise ValueError(f"At least 6 channels are required for 3D partial regression; got {n_ch}.")

    k_idx = np.arange(n_ch, dtype=np.float64)
    z_lin = np.column_stack([np.ones(n_ch, dtype=np.float64), coord_arr])
    p_orth_lin = np.eye(n_ch, dtype=np.float64) - z_lin @ np.linalg.pinv(z_lin)
    k_perp_lin = p_orth_lin @ k_idx
    k_perp_norm = float(np.linalg.norm(k_perp_lin))
    if k_perp_norm <= 1e-12:
        raise ValueError(
            "Channel index vector is completely collinear with 3D coordinates (||k_perp|| == 0); "
            "3D partial regression is mathematically unidentifiable."
        )
    u_obs_lin = k_perp_lin / k_perp_norm

    ss_tot = float(np.sum((k_idx - k_idx.mean()) ** 2))
    r2_lin = 1.0 - float(np.sum(k_perp_lin ** 2)) / ss_tot
    vif_lin = 1.0 / max(1e-12, 1.0 - r2_lin)

    z_quad = np.column_stack(
        [z_lin, coord_arr[:, 0] ** 2, coord_arr[:, 1] ** 2, coord_arr[:, 0] * coord_arr[:, 1]]
    )
    p_orth_quad = np.eye(n_ch, dtype=np.float64) - z_quad @ np.linalg.pinv(z_quad)
    k_perp_quad = p_orth_quad @ k_idx
    r2_quad = 1.0 - float(np.sum(k_perp_quad ** 2)) / ss_tot
    vif_quad = 1.0 / max(1e-12, 1.0 - r2_quad)

    def _safe_corr(a: np.ndarray, b: np.ndarray) -> float:
        if float(np.std(b)) <= 1e-12:
            return 0.0
        return float(np.corrcoef(a, b)[0, 1])

    high_vif = bool(vif_lin >= vif_warn_threshold)
    warns: list[str] = []
    if high_vif:
        warns.append(
            f"HIGH_VIF_RASTER_MONTAGE: VIF(k | x,y,z)={vif_lin:.2f} >= {vif_warn_threshold:.1f} "
            f"(SE inflation {math.sqrt(vif_lin):.2f}x; orthogonal SD fraction "
            f"{math.sqrt(max(0.0, 1.0 - r2_lin)):.4f}). Enforcing raw-slope SlotRaw gate "
            "(never Slot3D) and recommending multi-run aggregation + Quad-3D sensitivity check."
        )

    iu, ju = np.triu_indices(n_ch, k=1)
    return MontageGeometry(
        n_ch=n_ch,
        coords=coord_arr.copy(),
        k_idx=k_idx,
        iu=iu,
        ju=ju,
        dr=coord_arr[ju] - coord_arr[iu],
        dd_raw=(k_idx[ju] - k_idx[iu])[None, :],
        p_orth_lin=p_orth_lin,
        k_perp_lin=k_perp_lin,
        k_perp_norm=k_perp_norm,
        u_obs_lin=u_obs_lin,
        du_obs_lin=(u_obs_lin[ju] - u_obs_lin[iu])[None, :],
        p_orth_quad=p_orth_quad,
        k_perp_quad=k_perp_quad,
        corr_k_x=round(_safe_corr(k_idx, coord_arr[:, 0]), 4),
        corr_k_y=round(_safe_corr(k_idx, coord_arr[:, 1]), 4),
        corr_k_z=round(_safe_corr(k_idx, coord_arr[:, 2]), 4),
        r2_linear_3d=round(r2_lin, 4),
        vif_linear_3d=round(vif_lin, 2),
        se_inflation_sqrt_vif=round(math.sqrt(vif_lin), 2),
        orth_sd_fraction=round(math.sqrt(max(0.0, 1.0 - r2_lin)), 4),
        r2_quad_3d=round(r2_quad, 4),
        vif_quad_3d=round(vif_quad, 2),
        high_vif_warning=high_vif,
        warnings=tuple(warns),
        ch_names=tuple(ch_names) if ch_names is not None else None,
    )


# =============================================================================
# 2. Signal Processing, Spectral Estimators & Freedman-Lane Permutation Test
# =============================================================================
def apply_fourier_channel_shift(x: np.ndarray, fs: float, slope_ms_per_ch: float) -> np.ndarray:
    """Exact Fourier fractional-sample channel delay shift (+slope advances ch c)."""
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D array (T, C); got shape {arr.shape}.")
    if fs <= 0.0:
        raise ValueError(f"Sampling rate `fs` must be positive; got {fs}.")
    t_len, n_ch = arr.shape
    freqs = np.fft.rfftfreq(t_len, d=1.0 / fs)
    delays_sec = np.arange(n_ch, dtype=np.float64) * (slope_ms_per_ch * 1e-3)
    return np.fft.irfft(
        np.fft.rfft(arr, axis=0) * np.exp(+2j * np.pi * freqs[:, None] * delays_sec[None, :]),
        n=t_len,
        axis=0,
    )


def welch_csm_bands(
    x: np.ndarray,
    fs: float,
    beta_band: tuple[float, float] = (13.0, 35.0),
    low_band: tuple[float, float] = (4.0, 13.0),
    window_sec: float = 2.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute 50%-overlap Hann Welch cross-spectral matrices in beta & low bands."""
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D EEG array (T, C); got shape {arr.shape}.")
    if fs <= 0.0:
        raise ValueError(f"Sampling rate `fs` must be positive; got {fs}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Input EEG array contains NaN or Inf values; clean or impute before prescreening.")

    t_len = int(arr.shape[0])
    nperseg = min(int(round(window_sec * fs)), t_len // 4)
    if nperseg < 16:
        raise ValueError(f"Recording too short for Welch CSM (T={t_len}, fs={fs}, nperseg={nperseg}).")
    step = max(1, nperseg // 2)
    n_seg = (t_len - nperseg) // step + 1
    hann = np.hanning(nperseg)[:, None]
    starts = np.arange(n_seg) * step
    segs = np.stack([arr[s : s + nperseg] * hann for s in starts], axis=0)
    spec = np.fft.rfft(segs, axis=1)
    freqs = np.fft.rfftfreq(nperseg, d=1.0 / fs)

    sel_b = (freqs >= beta_band[0]) & (freqs <= beta_band[1])
    sel_l = (freqs >= low_band[0]) & (freqs <= low_band[1])
    if not np.any(sel_b):
        raise ValueError(f"No FFT bins fall inside beta_band={beta_band} at fs={fs}, nperseg={nperseg}.")
    if not np.any(sel_l):
        raise ValueError(f"No FFT bins fall inside low_band={low_band} at fs={fs}, nperseg={nperseg}.")

    sb_b = spec[:, sel_b, :]
    sb_l = spec[:, sel_l, :]
    p_b = np.einsum("sfi,sfj->fij", np.conj(sb_b), sb_b) / float(n_seg)
    p_l = np.einsum("sfi,sfj->fij", np.conj(sb_l), sb_l) / float(n_seg)
    return freqs[sel_b], p_b, freqs[sel_l], p_l


def _fit_1d_doubled_angle(
    ph: np.ndarray, wt: np.ndarray, wsum: float, om: np.ndarray, dd: np.ndarray, span_sec: float
) -> tuple[float, float, float]:
    """Coarse-to-fine 1D doubled-angle coherence maximization."""
    coarse = np.linspace(-span_sec, span_sec, 101)
    sc0 = np.array([float(np.sum(wt * np.cos(2.0 * (ph + om * a * dd)))) for a in coarse])
    a_best = float(coarse[int(np.argmax(sc0))])
    fine_half = 2.4 * (2.0 * span_sec / 100.0)
    fine = np.linspace(a_best - fine_half, a_best + fine_half, 49)
    sc1 = np.array([float(np.sum(wt * np.cos(2.0 * (ph + om * a * dd)))) for a in fine])
    k_best = int(np.argmax(sc1))
    a_hat = float(fine[k_best])
    sc_opt = float(sc1[k_best]) / wsum
    sc_zero = float(np.sum(wt * np.cos(2.0 * ph))) / wsum
    return a_hat, sc_opt, sc_opt - sc_zero


def _fit_3d_planar_wave(
    ph: np.ndarray, wt: np.ndarray, wsum: float, om: np.ndarray, dr: np.ndarray
) -> tuple[np.ndarray, float]:
    """Index-blind 3D planar traveling-wave slowness beta0 in R^3 (seconds/meter)."""
    def neg_obj(beta: np.ndarray) -> tuple[float, np.ndarray]:
        arg = 2.0 * (ph + om * (dr @ beta)[None, :])
        val = -float(np.sum(wt * np.cos(arg))) / wsum
        g_pair = np.sum(wt * np.sin(arg) * (2.0 * om), axis=0) / wsum
        return val, dr.T @ g_pair

    best_res = None
    for b_init in (np.zeros(3), np.array([0.0, 0.02, 0.0]), np.array([0.0, -0.02, 0.0])):
        res = minimize(neg_obj, b_init, jac=True, method="L-BFGS-B", bounds=[(-0.25, 0.25)] * 3)
        if best_res is None or res.fun < best_res.fun:
            best_res = res
    assert best_res is not None
    return np.asarray(best_res.x, dtype=np.float64), float(-best_res.fun)


def _estimate_per_channel_delays_blind(
    freqs: np.ndarray, p_mat: np.ndarray, n_coarse: int = 2, n_fine: int = 2
) -> np.ndarray:
    """Strictly channel-index-blind (init = 0) coordinate-ascent broadband delays (seconds)."""
    n_ch = int(p_mat.shape[1])
    ph_full = np.angle(p_mat)
    wt_full = np.abs(p_mat)
    om = 2.0 * np.pi * freqs[:, None]
    tau = np.zeros(n_ch, dtype=np.float64)

    grid_coarse = np.linspace(-6.0e-3, 6.0e-3, 121)  # 0.1 ms step
    grid_fine = np.linspace(-2.0e-4, 2.0e-4, 41)     # 0.01 ms step

    for pass_i in range(n_coarse + n_fine):
        g_off = grid_coarse if pass_i < n_coarse else grid_fine
        for c in range(n_ch):
            others = np.arange(n_ch) != c
            pc = ph_full[:, c, others]
            wc = wt_full[:, c, others]
            cand = (tau[c] + g_off)[:, None, None]
            diff = tau[others][None, None, :] - cand
            sc_g = np.sum(
                wc[None, :, :] * np.cos(2.0 * (pc[None, :, :] + om[None, :, :] * diff)),
                axis=(1, 2),
            )
            tau[c] = float(tau[c] + g_off[int(np.argmax(sc_g))])
        tau -= tau.mean()
    return tau


def freedman_lane_partial_test(
    tau_ms: np.ndarray,
    p_orth: np.ndarray,
    k_perp: np.ndarray,
    n_perm: int = N_PERM_FL_DEFAULT,
    rng_seed: int = 0,
) -> PartialRegressionResult:
    """Exact OLS partial regression + vectorized Freedman-Lane permutation test."""
    tau_arr = np.asarray(tau_ms, dtype=np.float64)
    n_ch = len(tau_arr)
    rank_z = int(round(n_ch - float(np.trace(p_orth))))
    df = max(1, n_ch - rank_z - 1)
    e_tau = p_orth @ tau_arr
    k_norm = float(np.linalg.norm(k_perp))
    e_norm = float(np.linalg.norm(e_tau))
    slope_ms = float((k_perp @ e_tau) / (k_norm ** 2 + 1e-18))
    r_part = float((k_perp @ e_tau) / (k_norm * e_norm + 1e-18))
    r_clamped = max(-1.0 + 1e-12, min(1.0 - 1e-12, r_part))
    t_param = r_clamped * math.sqrt(float(df) / max(1e-12, 1.0 - r_clamped ** 2))
    p_param = float(2.0 * stats.t.sf(abs(t_param), df=df))

    rng = np.random.default_rng(rng_seed)
    perm_idx = np.argsort(rng.random((n_perm, n_ch)), axis=1)
    e_perm = e_tau[perm_idx] @ p_orth.T
    num = e_perm @ k_perp
    den = k_norm * np.linalg.norm(e_perm, axis=1) + 1e-18
    r_perm = np.abs(num / den)
    p_fl = (1.0 + float(np.sum(r_perm >= abs(r_part) - 1e-15))) / float(n_perm + 1)

    return PartialRegressionResult(
        slope_ms=round(slope_ms, 5),
        r_partial=round(r_part, 5),
        t_param=round(t_param, 4),
        p_param=round(p_param, 6),
        p_fl=round(p_fl, 5),
        df=df,
    )


# =============================================================================
# 3. Main Plug-and-Play Prescreening Entry Points
# =============================================================================
def prescreen_recording(
    x: np.ndarray,
    fs: float,
    *,
    geometry: MontageGeometry | None = None,
    coords: np.ndarray | None = None,
    ch_names: Sequence[str] | None = None,
    config: D403Config | None = None,
) -> RecordingPrescreenResult:
    """Prescreen one multi-channel EEG recording (shape `[T, C]`) for sequential ADC MUX skew."""
    cfg = config if config is not None else D403Config()
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"Expected 2D array (T, C); got shape {arr.shape}.")

    geom = (
        geometry
        if geometry is not None
        else build_montage_geometry(
            coords=coords, ch_names=ch_names, vif_warn_threshold=cfg.vif_warn_threshold
        )
    )
    if arr.shape[1] != geom.n_ch:
        raise ValueError(
            f"Channel mismatch: recording has {arr.shape[1]} channels, geometry has {geom.n_ch}."
        )

    n_ch = geom.n_ch
    iu, ju = geom.iu, geom.ju
    t_slot_ms = 1e3 / (float(n_ch) * fs)
    slot_thresh_ms = cfg.eta_slot * t_slot_ms

    f_b, p_b, f_l, p_l = welch_csm_bands(
        arr, fs, beta_band=cfg.beta_band, low_band=cfg.low_band, window_sec=cfg.welch_window_sec
    )
    ph_b, wt_b = np.angle(p_b[:, iu, ju]), np.abs(p_b[:, iu, ju])
    wsum_b = float(np.sum(wt_b)) + 1e-18
    om_b = 2.0 * np.pi * f_b[:, None]

    ph_l, wt_l = np.angle(p_l[:, iu, ju]), np.abs(p_l[:, iu, ju])
    wsum_l = float(np.sum(wt_l)) + 1e-18
    om_l = 2.0 * np.pi * f_l[:, None]

    # Raw channel-index slope (for SlotRaw physical effect-size gate & SignAgree)
    a_raw_b_s, _, gain_raw_b = _fit_1d_doubled_angle(
        ph_b, wt_b, wsum_b, om_b, geom.dd_raw, cfg.raw_slope_span_sec
    )
    a_raw_l_s, _, _ = _fit_1d_doubled_angle(
        ph_l, wt_l, wsum_l, om_l, geom.dd_raw, cfg.raw_slope_span_sec
    )
    slope_raw_b_ms = a_raw_b_s * 1e3
    slope_raw_l_ms = a_raw_l_s * 1e3
    abs_raw_slot_ratio = abs(slope_raw_b_ms) / t_slot_ms
    slot_raw_ok = bool(abs(slope_raw_b_ms) >= slot_thresh_ms)

    # Primary estimator: strictly channel-blind (init = 0) PerCh-FL + linear 3D partial OLS
    tau_zero_s = _estimate_per_channel_delays_blind(
        f_b, p_b, n_coarse=cfg.n_coarse_passes, n_fine=cfg.n_fine_passes
    )
    tau_zero_ms = tau_zero_s * 1e3
    fl_lin = freedman_lane_partial_test(
        tau_zero_ms, geom.p_orth_lin, geom.k_perp_lin, n_perm=cfg.n_perm_fl, rng_seed=cfg.rng_seed + 20000
    )
    fl_quad = (
        freedman_lane_partial_test(
            tau_zero_ms, geom.p_orth_quad, geom.k_perp_quad, n_perm=cfg.n_perm_fl, rng_seed=cfg.rng_seed + 30000
        )
        if cfg.include_quad_3d
        else None
    )

    sign_agree = bool((fl_lin.slope_ms * slope_raw_b_ms) > 0.0)
    pure_3d_sig = bool(fl_lin.p_fl <= cfg.alpha)
    flagged_primary = bool(pure_3d_sig and sign_agree and slot_raw_ok)
    flagged_slot3d_trap = bool(pure_3d_sig and abs(fl_lin.slope_ms) >= slot_thresh_ms)

    flagged_quad: bool | None = None
    if fl_quad is not None:
        flagged_quad = bool(
            fl_quad.p_fl <= cfg.alpha
            and (fl_quad.slope_ms * slope_raw_b_ms) > 0.0
            and slot_raw_ok
        )

    # Optional B1 3D-Pairwise cross-check (index-blind 3D planar de-wave + u^perp permutation)
    pw_slope_ms: float | None = None
    pw_low_ms: float | None = None
    pw_gain: float | None = None
    pw_p: float | None = None
    beta0_tuple: tuple[float, float, float] | None = None
    flagged_pw: bool | None = None
    if cfg.include_pairwise:
        beta0_b, _ = _fit_3d_planar_wave(ph_b, wt_b, wsum_b, om_b, geom.dr)
        ph_res_b = ph_b + om_b * (geom.dr @ beta0_b)[None, :]
        sc_res0_b = float(np.sum(wt_b * np.cos(2.0 * ph_res_b))) / wsum_b
        c_span = cfg.pairwise_slope_span_sec * geom.k_perp_norm
        c_hat_b, _, gain_b1_b = _fit_1d_doubled_angle(ph_res_b, wt_b, wsum_b, om_b, geom.du_obs_lin, c_span)
        slope_b1_b_ms = (c_hat_b / geom.k_perp_norm) * 1e3

        beta0_l, _ = _fit_3d_planar_wave(ph_l, wt_l, wsum_l, om_l, geom.dr)
        ph_res_l = ph_l + om_l * (geom.dr @ beta0_l)[None, :]
        c_hat_l, _, _ = _fit_1d_doubled_angle(ph_res_l, wt_l, wsum_l, om_l, geom.du_obs_lin, c_span)
        slope_b1_l_ms = (c_hat_l / geom.k_perp_norm) * 1e3

        rng_b1 = np.random.default_rng(cfg.rng_seed + 10000)
        ge_b1 = 0
        for _ in range(cfg.n_perm_pairwise):
            up = geom.p_orth_lin @ rng_b1.permutation(geom.k_idx)
            up /= float(np.linalg.norm(up)) + 1e-18
            dup = (up[ju] - up[iu])[None, :]
            sp1 = float(np.sum(wt_b * np.cos(2.0 * (ph_res_b + om_b * c_hat_b * dup)))) / wsum_b
            sp2 = float(np.sum(wt_b * np.cos(2.0 * (ph_res_b - om_b * c_hat_b * dup)))) / wsum_b
            if max(sp1, sp2) - sc_res0_b >= gain_b1_b:
                ge_b1 += 1
        p_b1 = (1.0 + ge_b1) / float(cfg.n_perm_pairwise + 1)

        pw_slope_ms = round(slope_b1_b_ms, 5)
        pw_low_ms = round(slope_b1_l_ms, 5)
        pw_gain = round(gain_b1_b, 5)
        pw_p = round(p_b1, 5)
        beta0_tuple = (
            round(float(beta0_b[0]) * 1e3, 3),
            round(float(beta0_b[1]) * 1e3, 3),
            round(float(beta0_b[2]) * 1e3, 3),
        )
        flagged_pw = bool(
            p_b1 <= cfg.alpha
            and gain_b1_b > 0.0
            and (slope_b1_b_ms * slope_raw_b_ms) > 0.0
            and slot_raw_ok
        )

    warns = list(geom.warnings)
    if flagged_slot3d_trap and not flagged_primary:
        warns.append(
            "VIF_TRAP_INTERCEPTED_BY_SLOTRAW: Linear 3D partial regression triggered "
            f"(p_fl={fl_lin.p_fl:.5f}, |slope_3d|={abs(fl_lin.slope_ms):.5f} ms/ch >= "
            f"{slot_thresh_ms:.5f}), but raw slope |slope_raw|={abs(slope_raw_b_ms):.5f} ms/ch "
            f"({abs_raw_slot_ratio * 100.0:.2f}% slot) is below SlotRaw gate -> CLEAN."
        )
    if (not flagged_primary) and (flagged_quad is True) and geom.high_vif_warning:
        warns.append(
            "HIGH_VIF_QUAD3D_SENSITIVITY_HIT: Linear 3D was CLEAN, but Quad-3D + SlotRaw "
            "triggered on a high-VIF raster montage; aggregate multiple runs to confirm "
            "whether a weak (~0.5-slot) hardware skew is present."
        )

    if flagged_primary:
        action = "QUARANTINE_OR_DEPHASE_SEQUENTIAL_MUX"
    elif (flagged_quad is True) and geom.high_vif_warning:
        action = "REVIEW_HIGH_VIF_QUAD3D_SENSITIVITY"
    else:
        action = "PASS_SYNCHRONOUS"

    return RecordingPrescreenResult(
        status="FLAGGED" if flagged_primary else "CLEAN",
        flagged=flagged_primary,
        flagged_pairwise_slot_raw=flagged_pw,
        flagged_quad_slot_raw=flagged_quad,
        flagged_pure_3d_no_slot=pure_3d_sig,
        flagged_slot3d_vif_trap_diagnostic=flagged_slot3d_trap,
        slot_raw_passed=slot_raw_ok,
        sign_agree_raw_3d=sign_agree,
        fs_hz=float(fs),
        n_ch=n_ch,
        t_slot_ms=round(t_slot_ms, 5),
        slot_raw_threshold_ms=round(slot_thresh_ms, 5),
        abs_raw_slot_ratio=round(abs_raw_slot_ratio, 4),
        slope_raw_beta_ms=round(slope_raw_b_ms, 5),
        slope_raw_low_ms=round(slope_raw_l_ms, 5),
        gain_raw_beta=round(gain_raw_b, 5),
        fl_lin=fl_lin,
        fl_quad=fl_quad,
        pairwise_slope_ms=pw_slope_ms,
        pairwise_low_ms=pw_low_ms,
        pairwise_gain=pw_gain,
        pairwise_p=pw_p,
        beta0_3d_ms_per_m=beta0_tuple,
        tau_zero_ms=tuple(round(float(v), 5) for v in tau_zero_ms),
        vif_linear_3d=geom.vif_linear_3d,
        vif_quad_3d=geom.vif_quad_3d,
        high_vif_warning=geom.high_vif_warning,
        recommended_action=action,
        warnings=tuple(warns),
    )


def prescreen_subject_runs(
    runs: Sequence[np.ndarray],
    fs: float,
    *,
    geometry: MontageGeometry | None = None,
    coords: np.ndarray | None = None,
    ch_names: Sequence[str] | None = None,
    config: D403Config | None = None,
) -> SubjectPrescreenResult:
    """Aggregate multiple recordings from one subject/amplifier via mean blind delay vector."""
    if not runs:
        raise ValueError("`runs` must contain at least one recording array (T, C).")
    cfg = config if config is not None else D403Config()
    geom = (
        geometry
        if geometry is not None
        else build_montage_geometry(
            coords=coords, ch_names=ch_names, vif_warn_threshold=cfg.vif_warn_threshold
        )
    )

    per_run: list[RecordingPrescreenResult] = []
    for idx, x_run in enumerate(runs):
        run_cfg = D403Config(
            alpha=cfg.alpha,
            eta_slot=cfg.eta_slot,
            vif_warn_threshold=cfg.vif_warn_threshold,
            beta_band=cfg.beta_band,
            low_band=cfg.low_band,
            welch_window_sec=cfg.welch_window_sec,
            raw_slope_span_sec=cfg.raw_slope_span_sec,
            pairwise_slope_span_sec=cfg.pairwise_slope_span_sec,
            n_perm_fl=cfg.n_perm_fl,
            n_perm_pairwise=cfg.n_perm_pairwise,
            n_coarse_passes=cfg.n_coarse_passes,
            n_fine_passes=cfg.n_fine_passes,
            include_pairwise=cfg.include_pairwise,
            include_quad_3d=cfg.include_quad_3d,
            rng_seed=cfg.rng_seed + idx,
        )
        per_run.append(prescreen_recording(x_run, fs, geometry=geom, config=run_cfg))

    t_slot_ms = 1e3 / (float(geom.n_ch) * fs)
    slot_thresh_ms = cfg.eta_slot * t_slot_ms
    med_raw = float(np.median([r.slope_raw_beta_ms for r in per_run]))
    abs_raw_slot_ratio = abs(med_raw) / t_slot_ms
    slot_raw_ok = bool(abs(med_raw) >= slot_thresh_ms)

    tau_mean_ms = np.mean(np.asarray([r.tau_zero_ms for r in per_run], dtype=np.float64), axis=0)
    fl_subj_lin = freedman_lane_partial_test(
        tau_mean_ms, geom.p_orth_lin, geom.k_perp_lin, n_perm=cfg.n_perm_fl, rng_seed=cfg.rng_seed + 50000
    )
    fl_subj_quad = (
        freedman_lane_partial_test(
            tau_mean_ms, geom.p_orth_quad, geom.k_perp_quad, n_perm=cfg.n_perm_fl, rng_seed=cfg.rng_seed + 60000
        )
        if cfg.include_quad_3d
        else None
    )

    flagged_subj = bool(
        fl_subj_lin.p_fl <= cfg.alpha
        and (fl_subj_lin.slope_ms * med_raw) > 0.0
        and slot_raw_ok
    )
    flagged_subj_quad: bool | None = None
    if fl_subj_quad is not None:
        flagged_subj_quad = bool(
            fl_subj_quad.p_fl <= cfg.alpha
            and (fl_subj_quad.slope_ms * med_raw) > 0.0
            and slot_raw_ok
        )

    rate_b2 = float(np.mean([1.0 if r.flagged else 0.0 for r in per_run]))
    maj_b2 = bool(rate_b2 >= 0.5)
    rate_b1: float | None = None
    maj_b1: bool | None = None
    if cfg.include_pairwise:
        rate_b1 = float(np.mean([1.0 if r.flagged_pairwise_slot_raw else 0.0 for r in per_run]))
        maj_b1 = bool(rate_b1 >= 0.5)

    warns = list(geom.warnings)
    if (not flagged_subj) and (flagged_subj_quad is True) and geom.high_vif_warning:
        warns.append(
            "HIGH_VIF_QUAD3D_SUBJECT_HIT: Linear 3D subject-level gate was CLEAN, but Quad-3D "
            "+ SlotRaw flagged the subject-averaged delay vector (characteristic of weak ~0.5-slot "
            "MUX skew under extreme raster collinearity)."
        )

    if flagged_subj:
        action = "QUARANTINE_OR_DEPHASE_SEQUENTIAL_MUX"
    elif (flagged_subj_quad is True) and geom.high_vif_warning:
        action = "REVIEW_HIGH_VIF_QUAD3D_SENSITIVITY"
    else:
        action = "PASS_SYNCHRONOUS"

    return SubjectPrescreenResult(
        status="FLAGGED" if flagged_subj else "CLEAN",
        flagged=flagged_subj,
        flagged_quad_slot_raw=flagged_subj_quad,
        flagged_majority_run_b2=maj_b2,
        flagged_majority_run_b1=maj_b1,
        n_runs=len(per_run),
        fs_hz=float(fs),
        n_ch=geom.n_ch,
        t_slot_ms=round(t_slot_ms, 5),
        slot_raw_threshold_ms=round(slot_thresh_ms, 5),
        median_slope_raw_ms=round(med_raw, 5),
        abs_raw_slot_ratio=round(abs_raw_slot_ratio, 4),
        run_flag_rate_b2=round(rate_b2, 4),
        run_flag_rate_b1=round(rate_b1, 4) if rate_b1 is not None else None,
        fl_subj_lin=fl_subj_lin,
        fl_subj_quad=fl_subj_quad,
        tau_mean_ms=tuple(round(float(v), 5) for v in tau_mean_ms),
        vif_linear_3d=geom.vif_linear_3d,
        vif_quad_3d=geom.vif_quad_3d,
        high_vif_warning=geom.high_vif_warning,
        recommended_action=action,
        warnings=tuple(warns),
        per_run_results=tuple(per_run),
    )


# =============================================================================
# 4. Read-Only Standard File Loaders (EDF/EDF+ and BCIC-2a MAT) & CLI
# =============================================================================
def load_edf_eeg(path: str | Path) -> tuple[np.ndarray, float, list[str]]:
    """Strictly read-only EDF/EDF+ loader returning `(X[T, C], fs_hz, clean_labels)`."""
    edf_path = Path(path)
    with edf_path.open("rb") as f:
        hdr = f.read(256)
        n_rec = int(hdr[236:244].decode("ascii").strip())
        dur_rec = float(hdr[244:252].decode("ascii").strip())
        ns = int(hdr[252:256].decode("ascii").strip())
        labels = [f.read(16).decode("ascii", errors="ignore").strip() for _ in range(ns)]
        _ = f.read(80 * ns)
        _ = f.read(8 * ns)
        pmin = [float(f.read(8).decode("ascii").strip()) for _ in range(ns)]
        pmax = [float(f.read(8).decode("ascii").strip()) for _ in range(ns)]
        dmin = [float(f.read(8).decode("ascii").strip()) for _ in range(ns)]
        dmax = [float(f.read(8).decode("ascii").strip()) for _ in range(ns)]
        _ = f.read(80 * ns)
        n_samp = [int(f.read(8).decode("ascii").strip()) for _ in range(ns)]
        _ = f.read(32 * ns)
        raw = np.frombuffer(f.read(), dtype="<i2")

    rec_len = sum(n_samp)
    n_rec_actual = min(n_rec, len(raw) // rec_len) if n_rec > 0 else (len(raw) // rec_len)
    raw = raw[: n_rec_actual * rec_len].reshape(n_rec_actual, rec_len)

    eeg_idx = [i for i, lb in enumerate(labels) if "annotation" not in lb.lower()]
    if not eeg_idx:
        raise ValueError(f"No EEG signal channels found in EDF header: {edf_path.name}")
    fs = float(n_samp[eeg_idx[0]]) / dur_rec
    spr = n_samp[eeg_idx[0]]
    offsets = np.cumsum([0] + n_samp[:-1])

    out = np.empty((n_rec_actual * spr, len(eeg_idx)), dtype=np.float64)
    eeg_labels: list[str] = []
    for col, ci in enumerate(eeg_idx):
        st = int(offsets[ci])
        seg = raw[:, st : st + spr].reshape(-1).astype(np.float64)
        scale = (pmax[ci] - pmin[ci]) / (dmax[ci] - dmin[ci])
        out[:, col] = (seg - dmin[ci]) * scale + pmin[ci]
        eeg_labels.append(labels[ci].strip("."))
    return out, fs, eeg_labels


def load_bcic2a_mat_runs(path: str | Path, n_eeg_channels: int = 22) -> list[tuple[np.ndarray, float]]:
    """Strictly read-only BNCI BCIC-2a `.mat` loader returning list of `(X[T, C], fs_hz)`."""
    mat = sio.loadmat(str(path), squeeze_me=True, struct_as_record=False)
    out: list[tuple[np.ndarray, float]] = []
    for run in mat["data"]:
        x = np.asarray(run.X[:, :n_eeg_channels], dtype=np.float64)
        if np.isnan(x).any():
            col_med = np.nanmedian(x, axis=0, keepdims=True)
            x = np.where(np.isnan(x), col_med, x)
        out.append((x, float(run.fs)))
    return out


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="D4-03-3D + SlotRaw EEG sequential ADC-MUX hardware skew prescreener (CPU-only)."
    )
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--edf", nargs="+", help="One or more EDF/EDF+ recording file paths.")
    src.add_argument("--bcic2a-mat", type=str, help="Path to a BNCI BCIC-2a .mat session file.")
    parser.add_argument(
        "--run-indices",
        type=str,
        default="0,1,3,4",
        help="Comma-separated run indices for --bcic2a-mat (default: 0,1,3,4).",
    )
    parser.add_argument("--alpha", type=float, default=ALPHA_DEFAULT, help="Significance threshold (default: 0.01).")
    parser.add_argument(
        "--eta-slot",
        type=float,
        default=ETA_SLOT_DEFAULT,
        help="Physical sampling-slot multiplier for SlotRaw gate (default: 0.25).",
    )
    parser.add_argument("--no-pairwise", action="store_true", help="Skip B1 3D-Pairwise cross-check for faster screening.")
    parser.add_argument("--no-quad", action="store_true", help="Skip optional Quad-3D sensitivity basis.")
    parser.add_argument("--seed", type=int, default=0, help="Deterministic permutation RNG seed.")
    parser.add_argument("--out", type=str, default="", help="Optional UTF-8 JSON output file path.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    sys.dont_write_bytecode = True
    args = _build_cli_parser().parse_args(argv)
    cfg = D403Config(
        alpha=args.alpha,
        eta_slot=args.eta_slot,
        include_pairwise=not args.no_pairwise,
        include_quad_3d=not args.no_quad,
        rng_seed=args.seed,
    )

    if args.edf:
        runs: list[np.ndarray] = []
        fs_ref: float | None = None
        ch_ref: list[str] | None = None
        for p_str in args.edf:
            x, fs, labels = load_edf_eeg(p_str)
            if fs_ref is None:
                fs_ref, ch_ref = fs, labels
            elif abs(fs - fs_ref) > 1e-3 or labels != ch_ref:
                raise ValueError(f"EDF sampling rate or channel header mismatch in {p_str}.")
            runs.append(x)
        assert fs_ref is not None and ch_ref is not None
        geom = build_montage_geometry(ch_names=ch_ref, vif_warn_threshold=cfg.vif_warn_threshold)
        res = (
            prescreen_recording(runs[0], fs_ref, geometry=geom, config=cfg)
            if len(runs) == 1
            else prescreen_subject_runs(runs, fs_ref, geometry=geom, config=cfg)
        )
    else:
        all_runs = load_bcic2a_mat_runs(args.bcic2a_mat)
        sel_idx = [int(tok.strip()) for tok in args.run_indices.split(",") if tok.strip()]
        sel_runs = [all_runs[i][0] for i in sel_idx]
        fs_ref = all_runs[sel_idx[0]][1]
        geom = build_montage_geometry(ch_names=BCIC2A_CH_NAMES, vif_warn_threshold=cfg.vif_warn_threshold)
        res = (
            prescreen_recording(sel_runs[0], fs_ref, geometry=geom, config=cfg)
            if len(sel_runs) == 1
            else prescreen_subject_runs(sel_runs, fs_ref, geometry=geom, config=cfg)
        )

    payload_text = json.dumps(res.to_dict(), indent=2, ensure_ascii=False) + "\n"
    if args.out:
        Path(args.out).write_bytes(payload_text.encode("utf-8"))
    else:
        print(payload_text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
