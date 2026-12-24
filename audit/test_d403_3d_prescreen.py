"""Unit and read-only real-EEG integration tests for `d403_3d_prescreen`.

Zero hardcoded filesystem paths:
  - Pure synthetic tests (100% deterministic, zero external files) always run:
      1. 3D planar traveling-wave exact cancellation (naive fooled -> D4-03-3D CLEAN);
      2. Exact 1-slot hardware MUX recovery on top of a strong 3D traveling wave;
      3. VIF collinearity diagnostics (`VIF = 114.58` raster warning vs low-VIF interleaved);
      4. `SlotRaw` interception of a `VIF = 114.58` noise-amplified false positive (mimics A03);
      5. Optional `Quad-3D` basis toggle, fast `include_pairwise=False` mode, validation & JSON round-trip.
  - Real public zero-DUA EEG read-only integration tests (`S089` EDF -> FLAGGED & `A01T` MAT -> CLEAN):
      Controlled via environment variable `D403_EEG_BENCH_ROOT` pointing to a directory containing
      `physiomi/S089/*.edf` and `bcic2a/A01T.mat`. Skipped cleanly when `D403_EEG_BENCH_ROOT` is unset.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np

PKG_DIR = Path(__file__).resolve().parent
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from d403_3d_prescreen import (  # noqa: E402
    BCIC2A_CH_NAMES,
    D403Config,
    MontageGeometry,
    apply_fourier_channel_shift,
    build_montage_geometry,
    load_bcic2a_mat_runs,
    load_edf_eeg,
    prescreen_recording,
    prescreen_subject_runs,
)

HAS_MNE = importlib.util.find_spec("mne") is not None
BENCH_ROOT_ENV = os.environ.get("D403_EEG_BENCH_ROOT", "").strip()


def _synthetic_raster_22ch_coords() -> np.ndarray:
    """Fallback analytic 22-ch anterior-to-posterior raster cap (used only if MNE is absent)."""
    rows = [
        (0.065, [0.0]),
        (0.042, [-0.055, -0.028, 0.0, 0.028, 0.055]),
        (0.005, [-0.075, -0.052, -0.026, 0.0, 0.026, 0.052, 0.075]),
        (-0.032, [-0.055, -0.028, 0.0, 0.028, 0.055]),
        (-0.065, [-0.030, 0.0, 0.030]),
        (-0.088, [0.0]),
    ]
    pts: list[list[float]] = []
    for y_val, xs in rows:
        for x_val in xs:
            z_val = float(np.sqrt(max(0.001, 0.095 ** 2 - x_val ** 2 - y_val ** 2)))
            pts.append([x_val, y_val, z_val])
    return np.asarray(pts, dtype=np.float64)


def _get_bcic2a_geometry() -> MontageGeometry:
    if HAS_MNE:
        return build_montage_geometry(ch_names=BCIC2A_CH_NAMES)
    return build_montage_geometry(coords=_synthetic_raster_22ch_coords())


def _apply_per_channel_delays(x: np.ndarray, fs: float, delays_sec: np.ndarray) -> np.ndarray:
    """Apply exact per-channel Fourier phase lag `exp(-i * 2pi * f * delay_c)`."""
    t_len = x.shape[0]
    freqs = np.fft.rfftfreq(t_len, d=1.0 / fs)
    return np.fft.irfft(
        np.fft.rfft(x, axis=0) * np.exp(-2j * np.pi * freqs[:, None] * delays_sec[None, :]),
        n=t_len,
        axis=0,
    )


class TestD403ThreeDPrescreen(unittest.TestCase):
    """Comprehensive synthetic + real-EEG verification suite for D4-03-3D + SlotRaw."""

    def test_01_vif_collinearity_diagnostics_and_warning(self) -> None:
        """Raster-ordered BCIC-2a triggers high-VIF warning (114.58 with MNE); shuffled montage does not."""
        geom_raster = _get_bcic2a_geometry()
        self.assertTrue(geom_raster.high_vif_warning)
        self.assertGreater(geom_raster.vif_linear_3d, 50.0)
        self.assertTrue(any("HIGH_VIF_RASTER_MONTAGE" in w for w in geom_raster.warnings))
        if HAS_MNE:
            self.assertAlmostEqual(geom_raster.r2_linear_3d, 0.9913, places=4)
            self.assertAlmostEqual(geom_raster.vif_linear_3d, 114.58, places=2)
            self.assertAlmostEqual(geom_raster.se_inflation_sqrt_vif, 10.70, places=2)
            self.assertAlmostEqual(geom_raster.orth_sd_fraction, 0.0934, places=4)
            self.assertAlmostEqual(geom_raster.vif_quad_3d, 149.06, places=2)

        # Shuffled channel order breaks spatial-index collinearity -> low VIF, zero warnings
        rng = np.random.default_rng(42)
        perm = rng.permutation(geom_raster.n_ch)
        geom_interleaved = build_montage_geometry(coords=geom_raster.coords[perm])
        self.assertFalse(geom_interleaved.high_vif_warning)
        self.assertLess(geom_interleaved.vif_linear_3d, 5.0)
        self.assertEqual(geom_interleaved.warnings, ())

    def test_02_pure_3d_planar_traveling_wave_cancelled_to_zero(self) -> None:
        """Pure anterior-to-posterior 3D traveling wave (0 hardware skew) yields CLEAN & ~0 residual slope."""
        geom = _get_bcic2a_geometry()
        fs = 250.0
        t_len = 8000
        rng = np.random.default_rng(0)
        src = rng.standard_normal((t_len, 1))
        x0 = np.repeat(src, geom.n_ch, axis=1) + 0.25 * rng.standard_normal((t_len, geom.n_ch))
        # Strong 15 ms/m anterior->posterior wave creates ~+0.095 ms/ch apparent raw slope!
        delays_phys = -0.015 * geom.coords[:, 1]
        x_phys = _apply_per_channel_delays(x0, fs, delays_phys)

        res = prescreen_recording(x_phys, fs, geometry=geom, config=D403Config(rng_seed=0))
        self.assertGreater(abs(res.slope_raw_beta_ms), 0.05)  # Naive sees strong apparent skew
        self.assertGreater(res.fl_lin.p_fl, 0.10)
        self.assertIsNotNone(res.pairwise_p)
        assert res.pairwise_p is not None
        self.assertGreater(res.pairwise_p, 0.10)
        self.assertLess(abs(res.fl_lin.slope_ms), 0.015)
        self.assertEqual(res.status, "CLEAN")
        self.assertFalse(res.flagged)
        self.assertFalse(res.flagged_pairwise_slot_raw)

    def test_03_exact_1slot_mux_recovery_on_top_of_3d_wave(self) -> None:
        """Exact -1.0 * T_slot sequential MUX skew superimposed on 3D planar wave is unbiasedly recovered."""
        geom = _get_bcic2a_geometry()
        fs = 250.0
        t_len = 8000
        t_slot_ms = 1e3 / (float(geom.n_ch) * fs)  # 0.18182 ms/ch
        rng = np.random.default_rng(0)
        src = rng.standard_normal((t_len, 1))
        x0 = np.repeat(src, geom.n_ch, axis=1) + 0.25 * rng.standard_normal((t_len, geom.n_ch))
        x_phys = _apply_per_channel_delays(x0, fs, -0.015 * geom.coords[:, 1])
        x_mux = apply_fourier_channel_shift(x_phys, fs, +t_slot_ms)  # injects -t_slot_ms per channel

        res = prescreen_recording(x_mux, fs, geometry=geom, config=D403Config(rng_seed=1))
        self.assertLess(abs(res.fl_lin.slope_ms - (-t_slot_ms)), 0.015)
        self.assertIsNotNone(res.pairwise_slope_ms)
        assert res.pairwise_slope_ms is not None
        self.assertLess(abs(res.pairwise_slope_ms - (-t_slot_ms)), 0.015)
        self.assertLessEqual(res.fl_lin.p_fl, 0.01)
        assert res.pairwise_p is not None
        self.assertLessEqual(res.pairwise_p, 0.01)
        self.assertTrue(res.slot_raw_passed)
        self.assertTrue(res.sign_agree_raw_3d)
        self.assertEqual(res.status, "FLAGGED")
        self.assertTrue(res.flagged)
        self.assertTrue(res.flagged_pairwise_slot_raw)
        self.assertEqual(res.recommended_action, "QUARANTINE_OR_DEPHASE_SEQUENTIAL_MUX")

    def test_04_slot_raw_intercepts_vif114_amplified_false_positive(self) -> None:
        """Reproduces A03 VIF-trap: tiny non-planar residual fools pure-3D & Slot3D, blocked by SlotRaw!"""
        geom = _get_bcic2a_geometry()
        fs = 250.0
        t_len = 10000
        t_slot_ms = 1e3 / (float(geom.n_ch) * fs)  # 0.18182 ms/ch; 0.25*T_slot = 0.04545 ms/ch
        rng = np.random.default_rng(7)
        src = rng.standard_normal((t_len, 1))
        x0 = np.repeat(src, geom.n_ch, axis=1) + 0.12 * rng.standard_normal((t_len, geom.n_ch))

        # Construct a tiny purely 3D-orthogonal channel delay: tau = -0.10 ms/ch * k_perp_lin.
        # Because ||k_perp||^2 / ||k - mean(k)||^2 = 1/VIF = 1/114.58 = 0.00873:
        #   - True 3D partial slope = -0.10 ms/ch  (>> 0.04545 ms/ch, p_fl <= 0.01 -> fools Slot3D!)
        #   - True raw slope        = -0.10 / VIF = -0.00087 ms/ch (0.5% slot -> blocked by SlotRaw!)
        # Note sign convention: negative Fourier delay (+delay_sec in exp(-i w tau)) yields +tau lag.
        # To match negative raw & negative 3D slope (same sign as real A03), add tiny negative raw trend
        # -0.005 ms/ch (2.75% slot, still << 25% slot) along y plus -0.09 ms/ch along k_perp.
        target_3d_slope_ms = -0.095
        delays_ms = (-target_3d_slope_ms) * geom.k_perp_lin  # delay +0.095*k_perp -> phase slope -0.095
        x_trap = _apply_per_channel_delays(x0, fs, delays_ms * 1e-3)

        res = prescreen_recording(x_trap, fs, geometry=geom, config=D403Config(rng_seed=7))
        # Confirm the VIF-amplified trap DID fool BOTH pure 3D AND the dangerous Slot3D gate!
        self.assertTrue(res.flagged_pure_3d_no_slot)
        self.assertLessEqual(res.fl_lin.p_fl, 0.01)
        self.assertGreaterEqual(abs(res.fl_lin.slope_ms), 0.25 * t_slot_ms)
        self.assertTrue(res.flagged_slot3d_vif_trap_diagnostic)
        # Confirm SlotRaw catches the tiny raw effect size (< 0.25 * T_slot) and returns CLEAN!
        self.assertLess(abs(res.slope_raw_beta_ms), 0.25 * t_slot_ms)
        self.assertFalse(res.slot_raw_passed)
        self.assertFalse(res.flagged)
        self.assertEqual(res.status, "CLEAN")
        self.assertTrue(any("VIF_TRAP_INTERCEPTED_BY_SLOTRAW" in w for w in res.warnings))

    def test_05_optional_quad_3d_fast_mode_and_validation(self) -> None:
        """Verify optional Quad-3D toggle, fast no-pairwise mode, JSON serialization & input guards."""
        geom = _get_bcic2a_geometry()
        fs = 250.0
        rng = np.random.default_rng(11)
        x = rng.standard_normal((4000, geom.n_ch))

        fast_cfg = D403Config(include_pairwise=False, include_quad_3d=False, n_perm_fl=200, rng_seed=11)
        res_fast = prescreen_recording(x, fs, geometry=geom, config=fast_cfg)
        self.assertIsNone(res_fast.fl_quad)
        self.assertIsNone(res_fast.flagged_quad_slot_raw)
        self.assertIsNone(res_fast.pairwise_p)
        self.assertIsNone(res_fast.flagged_pairwise_slot_raw)
        payload = json.loads(json.dumps(res_fast.to_dict()))
        self.assertEqual(payload["status"], res_fast.status)
        self.assertEqual(payload["n_ch"], geom.n_ch)

        # Subject-level aggregation on 2 synchronous white-noise runs -> CLEAN
        subj = prescreen_subject_runs([x, rng.standard_normal((4000, geom.n_ch))], fs, geometry=geom, config=fast_cfg)
        self.assertEqual(subj.n_runs, 2)
        self.assertEqual(subj.status, "CLEAN")
        subj_payload = json.loads(json.dumps(subj.to_dict()))
        self.assertEqual(len(subj_payload["per_run_results"]), 2)

        # Input validation guards
        with self.assertRaises(ValueError):
            prescreen_recording(x[:, :-1], fs, geometry=geom)
        with self.assertRaises(ValueError):
            prescreen_recording(x, -10.0, geometry=geom)
        x_nan = x.copy()
        x_nan[0, 0] = np.nan
        with self.assertRaises(ValueError):
            prescreen_recording(x_nan, fs, geometry=geom)

    @unittest.skipIf(
        (not BENCH_ROOT_ENV) or (not HAS_MNE),
        "Set D403_EEG_BENCH_ROOT (with MNE installed) to run read-only real human EEG integration tests.",
    )
    def test_06_readonly_real_human_eeg_s089_flagged_and_a01t_clean(self) -> None:
        """End-to-end strictly read-only check on real PhysioNet S089 EDF (FLAGGED) & BNCI A01T MAT (CLEAN)."""
        bench_root = Path(BENCH_ROOT_ENV)
        s089_edfs = sorted((bench_root / "physiomi" / "S089").glob("*.edf"))
        a01t_mat = bench_root / "bcic2a" / "A01T.mat"
        self.assertGreaterEqual(len(s089_edfs), 3, f"Expected >=3 S089 EDFs under {bench_root}")
        self.assertTrue(a01t_mat.is_file(), f"Missing A01T.mat under {bench_root}")

        # --- (A) Real PhysioNet EEGBCI S089 (64 ch @ 160 Hz, sequential BCI2000 ADC MUX -> FLAGGED) ---
        s089_runs: list[np.ndarray] = []
        fs_eeg = 0.0
        ch_eeg: list[str] = []
        for edf_p in s089_edfs[:3]:
            x_e, fs_e, labels_e = load_edf_eeg(edf_p)
            fs_eeg = fs_e
            ch_eeg = labels_e
            s089_runs.append(x_e)
        self.assertAlmostEqual(fs_eeg, 160.0, places=2)
        self.assertEqual(len(ch_eeg), 64)

        geom_eeg = build_montage_geometry(ch_names=ch_eeg)
        self.assertAlmostEqual(geom_eeg.vif_linear_3d, 2.38, places=2)
        self.assertFalse(geom_eeg.high_vif_warning)

        res_s089_r1 = prescreen_recording(s089_runs[0], fs_eeg, geometry=geom_eeg, config=D403Config(rng_seed=0))
        self.assertEqual(res_s089_r1.status, "FLAGGED")
        self.assertTrue(res_s089_r1.flagged)
        self.assertTrue(res_s089_r1.flagged_pairwise_slot_raw)
        self.assertLessEqual(res_s089_r1.fl_lin.p_fl, 0.01)
        self.assertTrue(res_s089_r1.slot_raw_passed)
        # Recovered 3D hardware slope closely tracks BCI2000 1-slot quantum (-0.09766 ms/ch)
        t_slot_eeg = 1e3 / (64.0 * 160.0)
        self.assertLess(abs(res_s089_r1.fl_lin.slope_ms - (-t_slot_eeg)), 0.025)

        subj_s089 = prescreen_subject_runs(s089_runs, fs_eeg, geometry=geom_eeg, config=D403Config(rng_seed=0))
        self.assertEqual(subj_s089.status, "FLAGGED")
        self.assertTrue(subj_s089.flagged)
        self.assertAlmostEqual(subj_s089.run_flag_rate_b2, 1.0, places=4)

        # --- (B) Real BNCI BCIC-2a A01T (22 ch @ 250 Hz, synchronous g.USBamp -> CLEAN) ---
        a01t_all = load_bcic2a_mat_runs(a01t_mat)
        a01t_sel = [a01t_all[i][0] for i in (0, 1, 3, 4)]
        fs_bcic = a01t_all[0][1]
        self.assertAlmostEqual(fs_bcic, 250.0, places=2)

        geom_bcic = build_montage_geometry(ch_names=BCIC2A_CH_NAMES)
        self.assertAlmostEqual(geom_bcic.vif_linear_3d, 114.58, places=2)
        self.assertTrue(geom_bcic.high_vif_warning)

        res_a01_r0 = prescreen_recording(a01t_sel[0], fs_bcic, geometry=geom_bcic, config=D403Config(rng_seed=5100))
        self.assertEqual(res_a01_r0.status, "CLEAN")
        self.assertFalse(res_a01_r0.flagged)
        self.assertFalse(res_a01_r0.flagged_pairwise_slot_raw)

        subj_a01 = prescreen_subject_runs(a01t_sel, fs_bcic, geometry=geom_bcic, config=D403Config(rng_seed=5100))
        self.assertEqual(subj_a01.status, "CLEAN")
        self.assertFalse(subj_a01.flagged)
        self.assertFalse(subj_a01.flagged_quad_slot_raw)
        self.assertEqual(subj_a01.recommended_action, "PASS_SYNCHRONOUS")

        # --- (C) In-memory +1-slot Fourier injection into real A01T run 0 -> FLAGGED ---
        t_slot_bcic = 1e3 / (22.0 * fs_bcic)
        x_a01_inj = apply_fourier_channel_shift(a01t_sel[0], fs_bcic, +t_slot_bcic)
        res_a01_inj = prescreen_recording(x_a01_inj, fs_bcic, geometry=geom_bcic, config=D403Config(rng_seed=5101))
        self.assertEqual(res_a01_inj.status, "FLAGGED")
        self.assertTrue(res_a01_inj.flagged)
        self.assertLessEqual(res_a01_inj.fl_lin.p_fl, 0.01)


if __name__ == "__main__":
    unittest.main(verbosity=2)
