# -*- coding: utf-8 -*-
"""Comprehensive unit and boundary tests for compute_estimator.py."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import compute_estimator as ce


class MathAndFormulaTests(unittest.TestCase):
    def test_tokenization_three_schemes_and_overlap_mask(self):
        sh = ce.ModalityShard('EEG', 'ds', 'open_direct', hours=2.0, channels=19, sampling_rate_hz=250.0, raw_storage_tb=0.5)
        t1 = ce.estimate_shard_tokens(sh, ce.TOKENIZATION_SCHEMES['channel_independent_patch'])
        self.assertAlmostEqual(t1['raw_tokens'], 19 * 7200.0)
        self.assertAlmostEqual(t1['samples_per_patch_per_channel'], 250.0)

        t2 = ce.estimate_shard_tokens(sh, ce.TOKENIZATION_SCHEMES['channel_packed_spatiotemporal'])
        self.assertAlmostEqual(t2['raw_tokens'], 7200.0)

        t3 = ce.estimate_shard_tokens(sh, ce.TOKENIZATION_SCHEMES['high_density_high_rate_long_seq'])
        # ceil(19/8) = 3; 7200 / 0.2 = 36000
        self.assertEqual(t3['spatial_groups'], 3)
        self.assertAlmostEqual(t3['raw_tokens'], 3 * 36000.0)

        # Overlapping stride + 50% mask ratio
        custom = {'patch_seconds': 2.0, 'stride_seconds': 0.5, 'channels_per_group': 1, 'mask_ratio': 0.5, 'seq_len_tokens': 512}
        tc = ce.estimate_shard_tokens(sh, custom)
        self.assertAlmostEqual(tc['raw_tokens'], 19 * 14400.0)
        self.assertAlmostEqual(tc['effective_tokens'], 19 * 7200.0)

    def test_flops_decomposition(self):
        fl = ce.estimate_training_flops(
            params=300_000_000, tokens_processed=1e9,
            n_layers=24, d_model=1024, seq_len_tokens=1024,
            include_attention_quadratic=True,
            activation_checkpointing_recompute=True,
        )
        self.assertAlmostEqual(fl['flops_core_6ND'], 1.8e18)
        self.assertAlmostEqual(fl['flops_attn_12LdsD'], 12 * 24 * 1024 * 1024 * 1e9)
        self.assertAlmostEqual(fl['flops_recompute_2ND'], 0.6e18)
        self.assertAlmostEqual(fl['flops_total'], fl['flops_core_6ND'] + fl['flops_attn_12LdsD'] + fl['flops_recompute_2ND'])

    def test_gpu_hours_dense_specs_no_sparsity(self):
        # Verify dense specs (not 2:4 sparsity inflated headline numbers)
        self.assertEqual(ce.GPU_SPECS['H100_80GB_SXM']['dense_bf16_tflops'], 989.0)
        self.assertEqual(ce.GPU_SPECS['A100_80GB_SXM']['dense_bf16_tflops'], 312.0)
        self.assertEqual(ce.GPU_SPECS['RTX_5090_32GB']['dense_bf16_tflops'], 209.5)
        self.assertEqual(ce.GPU_SPECS['RTX_4090_24GB']['dense_bf16_tflops'], 165.2)

        flops = 312.0 * 1e12 * 3600.0  # 1 A100-hour at MFU=1.0
        gh = ce.estimate_gpu_hours(flops, mfu_band=(0.25, 0.35, 0.45))
        self.assertAlmostEqual(gh['A100_80GB_SXM']['by_mfu']['mfu_0.25'], 4.0)
        self.assertGreater(gh['RTX_4090_24GB']['gpu_hours_low_mfu'], gh['RTX_5090_32GB']['gpu_hours_low_mfu'])
        self.assertGreater(gh['RTX_5090_32GB']['gpu_hours_low_mfu'], gh['A100_80GB_SXM']['gpu_hours_low_mfu'])
        self.assertGreater(gh['A100_80GB_SXM']['gpu_hours_low_mfu'], gh['H100_80GB_SXM']['gpu_hours_low_mfu'])

    def test_vram_fit_and_sharding(self):
        v50 = ce.estimate_vram_gb(50_000_000, 12, 512, 1024, 1, True)
        self.assertAlmostEqual(v50['static_model_adamw_gb'], 0.8)
        self.assertTrue(v50['gpu_fit']['RTX_4090_24GB']['single_gpu_fits_with_headroom'])

        v7b = ce.estimate_vram_gb(7_000_000_000, 32, 4096, 4096, 1, True)
        self.assertAlmostEqual(v7b['static_model_adamw_gb'], 112.0)
        self.assertFalse(v7b['gpu_fit']['H100_80GB_SXM']['single_gpu_fits_with_headroom'])
        self.assertGreaterEqual(v7b['gpu_fit']['H100_80GB_SXM']['min_gpus_fsdp_approx'], 2)

    def test_storage_exact_math(self):
        sh = [ce.ModalityShard('ECG', 'g', 'open_direct', hours=10.0, channels=12, sampling_rate_hz=500.0, raw_storage_tb=1.0)]
        st = ce.estimate_storage(sh, scratch_multiplier_resampled=2.0)
        # 10 * 3600 * 500 * 12 = 216,000,000 samples * 2 B = 0.000432 TB
        self.assertEqual(st['total_scalar_samples'], 216_000_000)
        self.assertAlmostEqual(st['resampled_float16_or_int16_tb_decimal'], 0.0004, places=4)
        self.assertAlmostEqual(st['resampled_float32_tb_decimal'], 0.0009, places=4)
        self.assertIn('heuristic_band_not_measured', st['compressed_band_basis'])

    def test_cumulative_access_tiers_exclude_restricted(self):
        shards = [
            ce.ModalityShard('EEG', 'open', 'open_direct', 100.0, 19, 200.0, 0.1),
            ce.ModalityShard('EEG', 'reg', 'open_registration', 200.0, 19, 200.0, 0.2),
            ce.ModalityShard('PSG', 'dua', 'credentialed_dua', 1000.0, 12, 200.0, 1.0),
            ce.ModalityShard('ECG', 'rest', 'restricted_application', 9999.0, 12, 500.0, 5.0),
        ]
        m = ce.run_sizing_matrix(shards, scheme_names=('channel_independent_patch',), model_names=('50M',), multipliers=('1x',))
        self.assertAlmostEqual(m['tiers']['Tier_A_open_direct']['total_hours'], 100.0)
        self.assertAlmostEqual(m['tiers']['Tier_B_plus_registration']['total_hours'], 300.0)
        self.assertAlmostEqual(m['tiers']['Tier_C_plus_credentialed_dua']['total_hours'], 1300.0)

    def test_chinchilla_over_epoch_warning(self):
        b_small = ce.resolve_token_budget(1e9, 1_000_000_000, 'chinchilla_20x')
        self.assertAlmostEqual(b_small['tokens_processed'], 20e9)
        self.assertAlmostEqual(b_small['effective_epochs'], 20.0)
        self.assertTrue(b_small['over_epoch_warning'])

        b_big = ce.resolve_token_budget(10e9, 1_000_000_000, 'chinchilla_20x')
        self.assertAlmostEqual(b_big['effective_epochs'], 2.0)
        self.assertFalse(b_big['over_epoch_warning'])

    def test_file_loader_json_and_jsonl(self):
        item = {'modality': 'EEG', 'dataset_group': 'g1', 'access_tier': 'open_direct',
                'hours': 5.0, 'channels': 16, 'sampling_rate_hz': 200.0, 'raw_storage_tb': 0.05}
        with TemporaryDirectory() as td:
            p_json = Path(td) / 'm.json'
            p_json.write_text(json.dumps({'shards': [item]}), encoding='utf-8')
            self.assertEqual(len(ce.load_shards_from_file(p_json)), 1)
            p_jsonl = Path(td) / 'm.jsonl'
            p_jsonl.write_text(json.dumps(item) + '\n', encoding='utf-8')
            self.assertEqual(len(ce.load_shards_from_file(p_jsonl)), 1)

    def test_negative_controls(self):
        with self.assertRaises(ValueError):
            ce.ModalityShard('EEG', 'g', 'open_direct', math.nan, 1, 100.0, 0.1).validate()
        with self.assertRaises(ValueError):
            ce.ModalityShard('EEG', 'g', 'open_direct', 1.0, True, 100.0, 0.1).validate()  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            ce.ModalityShard('EEG', 'g', 'open_direct', 1.0, 1, 0.0, 0.1).validate()
        with self.assertRaises(ValueError):
            ce.ModalityShard('EEG', 'g', 'open_direct', 1.0, 1, 100.0, -0.1).validate()
        with self.assertRaises(ValueError):
            ce.ModalityShard('EEG', 'g', 'fake_tier', 1.0, 1, 100.0, 0.1).validate()
        with self.assertRaises(ValueError):
            ce.validate_shards([
                ce.ModalityShard('EEG', 'dup', 'open_direct', 1.0, 1, 100.0, 0.1),
                ce.ModalityShard('EEG', 'dup', 'open_direct', 2.0, 1, 100.0, 0.1),
            ])
        with self.assertRaises(ValueError):
            ce.estimate_gpu_hours(1e12, mfu_band=(0.0,))
        with self.assertRaises(ValueError):
            ce.estimate_gpu_hours(1e12, mfu_band=(1.5,))
        with self.assertRaises(ValueError):
            ce.resolve_token_budget(1e6, 1e8, '0x')


class OpenNeuroDryRunIntegrationTest(unittest.TestCase):
    def test_baseline_matches_verified_openneuro_summary(self):
        base = ce.load_openneuro_verified_baseline()
        self.assertEqual(base['datasets'], 488)
        self.assertEqual(base['recordings'], 103656)
        self.assertAlmostEqual(base['hours_continuous_non_derivative_declared'], 22981.161, places=2)
        self.assertAlmostEqual(base['raw_tb_decimal'], 30.0761, places=4)


if __name__ == '__main__':
    unittest.main(verbosity=2)
