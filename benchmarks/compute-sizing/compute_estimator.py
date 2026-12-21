# -*- coding: utf-8 -*-
"""Reproducible compute and storage sizing engine for MultiBioSignal pretraining.

Pure-Python, deterministic, zero-network, strict UTF-8 (no BOM).

Key design principles (reviewer-auditable):
- Official dense BF16 (FP32 accumulate, NO 2:4 structured sparsity) Tensor Core
  peak TFLOPS only, explicitly cited from NVIDIA vendor documentation.
- Explicit separation of 3 physiological tokenization schemes:
  1. ``channel_independent_patch`` (LaBraM / CBraMod / BIOT style)
  2. ``channel_packed_spatiotemporal`` (channel-grouped / multimodal aligned)
  3. ``high_density_high_rate_long_seq`` (fine patch / high-rate / long seq)
- Explicit closed-form FLOPs decomposition:
  ``6*N*D`` core + optional ``12*L*d*s*D`` self-attention quadratic term
  + optional ``2*N*D`` activation-checkpointing recompute overhead.
- Explicit VRAM breakdown (16 B/param mixed-precision BF16 + FP32 master +
  AdamW m/v) plus static GPU-fit check with 0.85 VRAM safety headroom.
- Explicit cumulative access tiers:
  - ``Tier_A_open_direct``: ``open_direct``
  - ``Tier_B_plus_registration``: ``open_direct + open_registration``
  - ``Tier_C_plus_credentialed_dua``: ``open_direct + open_registration + credentialed_dua``
  (``restricted_application`` is excluded by default unless explicitly requested.)
- Explicit storage breakdown separating exact arithmetic (raw bytes, resampled
  float16/int16/float32) from clearly tagged heuristic compression bands.

Usage:
  python -B compute_estimator.py --self-test
  python -B compute_estimator.py --dry-run-openneuro
  python -B compute_estimator.py --input manifest.json --output results.json
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import json
import math
from pathlib import Path
import sys
from typing import Iterable

ROOT = Path(__file__).resolve().parent
OPENNEURO_SUMMARY = ROOT.parents[1] / 'modalities' / 'openneuro-eeg' / 'openneuro_eeg_summary_for_master.jsonl'

VALID_ACCESS_TIERS = frozenset({
    'open_direct',
    'open_registration',
    'credentialed_dua',
    'restricted_application',
})

TIER_GROUPS = {
    'Tier_A_open_direct': frozenset({'open_direct'}),
    'Tier_B_plus_registration': frozenset({'open_direct', 'open_registration'}),
    'Tier_C_plus_credentialed_dua': frozenset({'open_direct', 'open_registration', 'credentialed_dua'}),
}

# Verified dense BF16 (FP32 accumulate, WITHOUT 2:4 sparsity!) Tensor Core peak specs.
# Sources checked live 2026-12-22:
# - H100 SXM5 80GB: NVIDIA H100 datasheet (1979 TFLOPS w/ sparsity -> 989 TFLOPS dense)
# - A100 SXM4 80GB: NVIDIA A100 datasheet (624 TFLOPS w/ sparsity -> 312 TFLOPS dense)
# - RTX 5090 32GB: NVIDIA RTX Blackwell whitepaper (419 w/ sparsity -> 209.5 dense FP32-acc)
# - RTX 4090 24GB: NVIDIA Ada Lovelace whitepaper (330.4 w/ sparsity -> 165.2 dense FP32-acc)
GPU_SPECS = {
    'H100_80GB_SXM': {
        'dense_bf16_tflops': 989.0,
        'vram_gb': 80.0,
        'note': 'Dense BF16 Tensor Core without 2:4 sparsity (NVIDIA H100 datasheet).',
    },
    'A100_80GB_SXM': {
        'dense_bf16_tflops': 312.0,
        'vram_gb': 80.0,
        'note': 'Dense BF16 Tensor Core without 2:4 sparsity (NVIDIA A100 datasheet).',
    },
    'RTX_5090_32GB': {
        'dense_bf16_tflops': 209.5,
        'vram_gb': 32.0,
        'note': 'Dense BF16/FP16 FP32-accumulate without sparsity (NVIDIA Blackwell whitepaper).',
    },
    'RTX_4090_24GB': {
        'dense_bf16_tflops': 165.2,
        'vram_gb': 24.0,
        'note': 'Dense BF16/FP16 FP32-accumulate without sparsity (NVIDIA Ada whitepaper).',
    },
}

DEFAULT_MFU_BAND = (0.25, 0.35, 0.45)

# Representative dense Transformer configurations paired with nominal target parameter budgets.
# Exact FLOPs use nominal params N for 6*N*D; L & d_model drive the optional 12*L*d*s*D term.
MODEL_CONFIGS = {
    '50M': {'params': 50_000_000, 'n_layers': 12, 'd_model': 512, 'n_heads': 8},
    '300M': {'params': 300_000_000, 'n_layers': 24, 'd_model': 1024, 'n_heads': 16},
    '1B': {'params': 1_000_000_000, 'n_layers': 24, 'd_model': 2048, 'n_heads': 16},
    '3B': {'params': 3_000_000_000, 'n_layers': 32, 'd_model': 2560, 'n_heads': 20},
    '7B': {'params': 7_000_000_000, 'n_layers': 32, 'd_model': 4096, 'n_heads': 32},
}

TOKENIZATION_SCHEMES = {
    'channel_independent_patch': {
        'description': 'Per-channel temporal patches (LaBraM / CBraMod / BIOT style).',
        'patch_seconds': 1.0,
        'stride_seconds': 1.0,
        'channels_per_group': 1,  # 1 channel per token
        'mask_ratio': 0.0,        # 0.0 = full sequence processed; set e.g. 0.5 for MAE encoder-only
        'seq_len_tokens': 1024,
    },
    'channel_packed_spatiotemporal': {
        'description': 'Channel-packed spatial-temporal tokens (aligned multimodal stream).',
        'patch_seconds': 1.0,
        'stride_seconds': 1.0,
        'channels_per_group': None,  # None => pack all channels of the stream into 1 group
        'mask_ratio': 0.0,
        'seq_len_tokens': 512,
    },
    'high_density_high_rate_long_seq': {
        'description': 'High-rate / high-density fine patches with long context (HD-sEMG / 1kHz ECG / dense PSG).',
        'patch_seconds': 0.2,
        'stride_seconds': 0.2,
        'channels_per_group': 8,
        'mask_ratio': 0.0,
        'seq_len_tokens': 4096,
    },
}

DEFAULT_MULTIPLIERS = ('1x', '3x', '10x', 'chinchilla_20x')
VRAM_SAFETY_FACTOR = 0.85
BYTES_PER_PARAM_MIXED_ADAMW = 16.0  # 2B BF16 w + 2B BF16 g + 4B FP32 master + 4B m + 4B v
MUENNIGHOFF_OVER_EPOCH_WARN = 4.0   # Data-constrained diminishing-return threshold (4 epochs)


def _is_finite_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


@dataclass(frozen=True)
class ModalityShard:
    modality: str
    dataset_group: str
    access_tier: str
    hours: float
    channels: int
    sampling_rate_hz: float
    raw_storage_tb: float
    source_label: str = ''
    is_verified_count: bool = True

    def validate(self) -> None:
        if not self.modality or not isinstance(self.modality, str):
            raise ValueError('modality must be a non-empty string')
        if not self.dataset_group or not isinstance(self.dataset_group, str):
            raise ValueError('dataset_group must be a non-empty string')
        if self.access_tier not in VALID_ACCESS_TIERS:
            raise ValueError(f'invalid access_tier: {self.access_tier}')
        if not _is_finite_num(self.hours) or self.hours < 0:
            raise ValueError(f'hours must be finite >= 0, got {self.hours}')
        if not isinstance(self.channels, int) or isinstance(self.channels, bool) or self.channels < 1:
            raise ValueError(f'channels must be int >= 1, got {self.channels}')
        if not _is_finite_num(self.sampling_rate_hz) or self.sampling_rate_hz <= 0:
            raise ValueError(f'sampling_rate_hz must be finite > 0, got {self.sampling_rate_hz}')
        if not _is_finite_num(self.raw_storage_tb) or self.raw_storage_tb < 0:
            raise ValueError(f'raw_storage_tb must be finite >= 0, got {self.raw_storage_tb}')


def validate_token_scheme(scheme: dict) -> None:
    ps = scheme.get('patch_seconds')
    st = scheme.get('stride_seconds')
    cpg = scheme.get('channels_per_group')
    mr = scheme.get('mask_ratio', 0.0)
    sl = scheme.get('seq_len_tokens')
    if not _is_finite_num(ps) or ps <= 0:
        raise ValueError(f'patch_seconds must be finite > 0, got {ps}')
    if not _is_finite_num(st) or st <= 0:
        raise ValueError(f'stride_seconds must be finite > 0, got {st}')
    if cpg is not None and (not isinstance(cpg, int) or isinstance(cpg, bool) or cpg < 1):
        raise ValueError(f'channels_per_group must be int >= 1 or None, got {cpg}')
    if not _is_finite_num(mr) or not (0.0 <= mr < 1.0):
        raise ValueError(f'mask_ratio must be in [0, 1), got {mr}')
    if not isinstance(sl, int) or isinstance(sl, bool) or sl < 1:
        raise ValueError(f'seq_len_tokens must be int >= 1, got {sl}')


def validate_shards(shards: list[ModalityShard]) -> None:
    if not shards:
        raise ValueError('shards must be non-empty')
    seen = set()
    for sh in shards:
        sh.validate()
        key = (sh.modality, sh.dataset_group, sh.access_tier)
        if key in seen:
            raise ValueError(f'duplicate shard key: {key}')
        seen.add(key)


def filter_shards_by_tier(shards: Iterable[ModalityShard], tier_name: str) -> list[ModalityShard]:
    if tier_name not in TIER_GROUPS:
        raise ValueError(f'unknown tier_name: {tier_name}')
    allowed = TIER_GROUPS[tier_name]
    return [s for s in shards if s.access_tier in allowed]


def estimate_shard_tokens(shard: ModalityShard, scheme: dict) -> dict:
    """Compute closed-form token counts for one modality shard.

    Long-recording continuous approximation: ``steps = hours * 3600 / stride_seconds``.
    """
    shard.validate()
    validate_token_scheme(scheme)
    cpg = scheme.get('channels_per_group')
    spatial_groups = 1 if cpg is None else math.ceil(shard.channels / cpg)
    temporal_steps = (shard.hours * 3600.0) / scheme['stride_seconds']
    raw_tokens = spatial_groups * temporal_steps
    effective_tokens = raw_tokens * (1.0 - scheme.get('mask_ratio', 0.0))
    samples_per_patch = scheme['patch_seconds'] * shard.sampling_rate_hz
    return {
        'modality': shard.modality,
        'dataset_group': shard.dataset_group,
        'access_tier': shard.access_tier,
        'hours': shard.hours,
        'channels': shard.channels,
        'spatial_groups': spatial_groups,
        'temporal_steps': temporal_steps,
        'samples_per_patch_per_channel': samples_per_patch,
        'raw_tokens': raw_tokens,
        'effective_tokens': effective_tokens,
    }


def estimate_storage(shards: list[ModalityShard], scratch_multiplier_resampled: float = 2.0) -> dict:
    """Compute exact uncompressed storage and clearly-tagged heuristic compressed bands."""
    validate_shards(shards)
    if not _is_finite_num(scratch_multiplier_resampled) or scratch_multiplier_resampled < 0:
        raise ValueError('scratch_multiplier_resampled must be finite >= 0')
    raw_tb = sum(s.raw_storage_tb for s in shards)
    raw_tib = raw_tb * 1e12 / (1024.0 ** 4)
    total_samples = sum(s.hours * 3600.0 * s.sampling_rate_hz * s.channels for s in shards)
    fp16_tb = (total_samples * 2.0) / 1e12
    fp32_tb = (total_samples * 4.0) / 1e12
    # Heuristic lossless/chunked compression sensitivity band (NOT measured waveform ratio)
    compressed_low_tb = fp16_tb * 0.35
    compressed_high_tb = fp16_tb * 0.70
    scratch_peak_tb = raw_tb + scratch_multiplier_resampled * fp16_tb
    return {
        'raw_download_tb_decimal': round(raw_tb, 4),
        'raw_download_tib_binary': round(raw_tib, 4),
        'total_scalar_samples': round(total_samples),
        'resampled_float16_or_int16_tb_decimal': round(fp16_tb, 4),
        'resampled_float32_tb_decimal': round(fp32_tb, 4),
        'compressed_float16_heuristic_band_tb': [
            round(compressed_low_tb, 4),
            round(compressed_high_tb, 4),
        ],
        'compressed_band_basis': 'heuristic_band_not_measured (0.35x-0.70x of float16)',
        'preprocess_scratch_peak_tb_decimal': round(scratch_peak_tb, 4),
        'scratch_formula': f'raw_download_tb + {scratch_multiplier_resampled} * resampled_float16_tb',
    }


def estimate_training_flops(
    params: int,
    tokens_processed: float,
    n_layers: int,
    d_model: int,
    seq_len_tokens: int,
    include_attention_quadratic: bool = True,
    activation_checkpointing_recompute: bool = False,
) -> dict:
    """Compute fwd+bwd training FLOPs for a dense Transformer.

    - Core dense term: ``6 * N * D`` (Kaplan et al. 2020; Hoffmann et al. 2022).
    - Optional self-attention quadratic term (fwd+bwd): ``12 * L * d_model * s * D``
      (standard PaLM / Megatron-LM decomposition: 4*L*d*s fwd + 8*L*d*s bwd).
    - Optional full activation-checkpointing recompute: ``+2 * N * D`` (1 extra fwd pass).
    """
    if not isinstance(params, int) or isinstance(params, bool) or params < 1:
        raise ValueError(f'params must be int >= 1, got {params}')
    if not _is_finite_num(tokens_processed) or tokens_processed < 0:
        raise ValueError(f'tokens_processed must be finite >= 0, got {tokens_processed}')
    if not isinstance(n_layers, int) or n_layers < 1:
        raise ValueError('n_layers must be int >= 1')
    if not isinstance(d_model, int) or d_model < 1:
        raise ValueError('d_model must be int >= 1')
    if not isinstance(seq_len_tokens, int) or seq_len_tokens < 1:
        raise ValueError('seq_len_tokens must be int >= 1')

    core = 6.0 * params * tokens_processed
    attn = (12.0 * n_layers * d_model * seq_len_tokens * tokens_processed) if include_attention_quadratic else 0.0
    recompute = (2.0 * params * tokens_processed) if activation_checkpointing_recompute else 0.0
    total = core + attn + recompute
    return {
        'flops_core_6ND': core,
        'flops_attn_12LdsD': attn,
        'flops_recompute_2ND': recompute,
        'flops_total': total,
        'attn_share_pct': round((attn / total) * 100.0, 2) if total > 0 else 0.0,
    }


def estimate_vram_gb(
    params: int,
    n_layers: int,
    d_model: int,
    seq_len_tokens: int,
    micro_batch_size: int = 1,
    activation_checkpointing: bool = True,
) -> dict:
    """Estimate static mixed-precision AdamW memory and approximate activation memory (decimal GB)."""
    if params < 1 or n_layers < 1 or d_model < 1 or seq_len_tokens < 1 or micro_batch_size < 1:
        raise ValueError('All VRAM estimator dimensions must be >= 1')
    static_gb = (BYTES_PER_PARAM_MIXED_ADAMW * params) / 1e9
    # Full activation checkpointing retains layer inputs (~2 bytes BF16 * L * d * s * B);
    # without checkpointing, FlashAttention Transformer activations scale roughly ~34 * L * d * s * B bytes.
    act_bytes_per_elem = 2.0 if activation_checkpointing else 34.0
    act_gb = (act_bytes_per_elem * n_layers * d_model * seq_len_tokens * micro_batch_size) / 1e9
    total_single_gpu_gb = static_gb + act_gb
    fit = {}
    for gname, gspec in GPU_SPECS.items():
        usable_gb = gspec['vram_gb'] * VRAM_SAFETY_FACTOR
        min_gpus_sharded = max(1, math.ceil(static_gb / max(usable_gb - act_gb, 0.1))) if total_single_gpu_gb > usable_gb else 1
        fit[gname] = {
            'single_gpu_fits_with_headroom': total_single_gpu_gb <= usable_gb,
            'usable_vram_gb_85pct': round(usable_gb, 2),
            'min_gpus_fsdp_approx': min_gpus_sharded,
        }
    return {
        'static_model_adamw_gb': round(static_gb, 3),
        'activation_approx_gb': round(act_gb, 3),
        'total_single_gpu_approx_gb': round(total_single_gpu_gb, 3),
        'micro_batch_size': micro_batch_size,
        'activation_checkpointing': activation_checkpointing,
        'gpu_fit': fit,
    }


def estimate_gpu_hours(flops_total: float, mfu_band=DEFAULT_MFU_BAND) -> dict:
    if not _is_finite_num(flops_total) or flops_total < 0:
        raise ValueError(f'flops_total must be finite >= 0, got {flops_total}')
    if not mfu_band:
        raise ValueError('mfu_band must be non-empty')
    for mfu in mfu_band:
        if not _is_finite_num(mfu) or not (0.0 < mfu <= 1.0):
            raise ValueError(f'MFU must be in (0, 1], got {mfu}')
    out = {}
    for gname, gspec in GPU_SPECS.items():
        peak_flops = gspec['dense_bf16_tflops'] * 1e12
        by_mfu = {}
        for mfu in mfu_band:
            key = f'mfu_{mfu:.2f}'
            by_mfu[key] = round(flops_total / (peak_flops * mfu * 3600.0), 2)
        out[gname] = {
            'dense_bf16_tflops': gspec['dense_bf16_tflops'],
            'gpu_hours_low_mfu': by_mfu[f'mfu_{min(mfu_band):.2f}'],
            'gpu_hours_mid_mfu': by_mfu[f'mfu_{sorted(mfu_band)[len(mfu_band)//2]:.2f}'],
            'gpu_hours_high_mfu': by_mfu[f'mfu_{max(mfu_band):.2f}'],
            'by_mfu': by_mfu,
        }
    return out


def resolve_token_budget(effective_tokens_1x: float, params: int, multiplier_label: str) -> dict:
    if not _is_finite_num(effective_tokens_1x) or effective_tokens_1x < 0:
        raise ValueError('effective_tokens_1x must be finite >= 0')
    if multiplier_label == 'chinchilla_20x':
        tokens_d = 20.0 * params
        eff_epochs = (tokens_d / effective_tokens_1x) if effective_tokens_1x > 0 else math.inf
    elif multiplier_label.endswith('x'):
        mult = float(multiplier_label[:-1])
        if not math.isfinite(mult) or mult <= 0:
            raise ValueError(f'invalid multiplier: {multiplier_label}')
        tokens_d = effective_tokens_1x * mult
        eff_epochs = mult
    else:
        raise ValueError(f'unknown multiplier_label: {multiplier_label}')
    return {
        'multiplier': multiplier_label,
        'tokens_processed': tokens_d,
        'effective_epochs': round(eff_epochs, 3) if math.isfinite(eff_epochs) else None,
        'over_epoch_warning': (eff_epochs > MUENNIGHOFF_OVER_EPOCH_WARN) if math.isfinite(eff_epochs) else True,
    }


def run_sizing_matrix(
    shards: list[ModalityShard],
    tier_names: Iterable[str] = tuple(TIER_GROUPS),
    scheme_names: Iterable[str] = tuple(TOKENIZATION_SCHEMES),
    model_names: Iterable[str] = tuple(MODEL_CONFIGS),
    multipliers: Iterable[str] = DEFAULT_MULTIPLIERS,
    include_attention_quadratic: bool = True,
    activation_checkpointing_recompute: bool = True,
    mfu_band=DEFAULT_MFU_BAND,
) -> dict:
    validate_shards(shards)
    results = {'tiers': {}, 'gpu_specs': GPU_SPECS, 'model_configs': MODEL_CONFIGS, 'tokenization_schemes': TOKENIZATION_SCHEMES}
    for tname in tier_names:
        sub = filter_shards_by_tier(shards, tname)
        if not sub:
            results['tiers'][tname] = {'empty': True, 'total_hours': 0.0}
            continue
        storage = estimate_storage(sub)
        total_hours = sum(s.hours for s in sub)
        tier_obj = {
            'empty': False,
            'shard_count': len(sub),
            'total_hours': round(total_hours, 4),
            'storage': storage,
            'schemes': {},
        }
        for sname in scheme_names:
            scheme = TOKENIZATION_SCHEMES[sname]
            per_shard = [estimate_shard_tokens(s, scheme) for s in sub]
            raw_tok_1x = sum(x['raw_tokens'] for x in per_shard)
            eff_tok_1x = sum(x['effective_tokens'] for x in per_shard)
            models_out = {}
            for mname in model_names:
                mc = MODEL_CONFIGS[mname]
                vram = estimate_vram_gb(
                    mc['params'], mc['n_layers'], mc['d_model'],
                    scheme['seq_len_tokens'], micro_batch_size=1,
                    activation_checkpointing=activation_checkpointing_recompute,
                )
                runs = {}
                for mult in multipliers:
                    bud = resolve_token_budget(eff_tok_1x, mc['params'], mult)
                    fl = estimate_training_flops(
                        mc['params'], bud['tokens_processed'],
                        mc['n_layers'], mc['d_model'], scheme['seq_len_tokens'],
                        include_attention_quadratic=include_attention_quadratic,
                        activation_checkpointing_recompute=activation_checkpointing_recompute,
                    )
                    gh = estimate_gpu_hours(fl['flops_total'], mfu_band=mfu_band)
                    runs[mult] = {
                        'budget': bud,
                        'flops': {k: round(v, 3) if k == 'attn_share_pct' else v for k, v in fl.items()},
                        'gpu_hours': gh,
                    }
                models_out[mname] = {'vram': vram, 'runs': runs}
            tier_obj['schemes'][sname] = {
                'raw_tokens_1x': round(raw_tok_1x),
                'effective_tokens_1x': round(eff_tok_1x),
                'per_shard': per_shard,
                'models': models_out,
            }
        results['tiers'][tname] = tier_obj
    return results


def load_shards_from_file(path: Path) -> list[ModalityShard]:
    text = path.read_text(encoding='utf-8')
    if path.suffix.lower() == '.jsonl':
        raw_items = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    else:
        payload = json.loads(text)
        raw_items = payload['shards'] if isinstance(payload, dict) and 'shards' in payload else payload
    shards = [ModalityShard(**item) for item in raw_items]
    validate_shards(shards)
    return shards


def load_openneuro_verified_baseline() -> dict:
    """Read exact verified OpenNeuro EEG aggregate facts from openneuro_eeg_summary_for_master.jsonl."""
    rows = [json.loads(ln) for ln in OPENNEURO_SUMMARY.read_text(encoding='utf-8').splitlines() if ln.strip()]
    assert len(rows) == 488, f'Expected 488 OpenNeuro rows, got {len(rows)}'
    total_bytes = sum(r['openneuro_metrics']['known_record_files_bytes'] for r in rows)
    total_hours = sum(r['total_hours_declared'] or 0.0 for r in rows)
    clean_hours = sum(
        (r['total_hours_declared'] or 0.0)
        for r in rows
        if not r['openneuro_metrics']['derivative'] and not r['openneuro_metrics']['license_conflict']
    )
    return {
        'datasets': len(rows),
        'recordings': sum(r['n_recordings'] for r in rows),
        'hours_continuous_non_derivative_declared': round(total_hours, 4),
        'hours_excl_license_conflict': round(clean_hours, 4),
        'bytes_decimal': total_bytes,
        'raw_tb_decimal': round(total_bytes / 1e12, 4),
        'raw_tib_binary': round(total_bytes / (1024.0 ** 4), 4),
        'datasets_with_declared_duration': sum(1 for r in rows if (r['total_hours_declared'] or 0.0) > 0),
    }


def _fmt_tokens(n: float) -> str:
    if n >= 1e12:
        return f'{n/1e12:.2f}T'
    if n >= 1e9:
        return f'{n/1e9:.2f}B'
    if n >= 1e6:
        return f'{n/1e6:.2f}M'
    return f'{n:,.0f}'


def _fmt_hours(x: float) -> str:
    return f'{x:,.2f}' if x < 1.0 else f'{x:,.1f}'


def _fmt_flops(x: float) -> str:
    return f'{x:.2e}'


def render_openneuro_methodology_md(base: dict, by_channel: dict) -> str:
    lines = [
        '# 多模态生理信号基础模型｜算力与存储估算方法说明（含 OpenNeuro 样例干跑）', '',
        '> **状态水印**：**方法与 OpenNeuro 样例干跑，全模态汇总数字待 Phase 2 注入。**',
        '> 本报告中除 OpenNeuro EEG 基线数字（源自已通过 `@verifier` 终审的 `openneuro_eeg_summary_for_master.jsonl`）及 NVIDIA 官方无稀疏稠密 BF16 峰值外，**通道数 `C∈{19, 32, 64}` 与重采样率 `200 Hz` 均为显式参数敏感度假设，并非全库实测中位数**。', '',
        '## 1. 可复现工具与输入接口', '',
        '- 脚本：[compute_estimator.py](compute_estimator.py) · 测试：[test_compute_estimator.py](test_compute_estimator.py) · 干跑结果：[openneuro_dry_run_results.json](openneuro_dry_run_results.json)',
        '- Phase 2 接入命令：`python -B compute_estimator.py --input all_modalities_manifest.json --output all_modalities_compute.json`',
        '- 权限分档（严格累积，默认排除 `restricted_application`）：',
        '  - `Tier_A_open_direct`：仅 `open_direct`（零门槛立即可下）',
        '  - `Tier_B_plus_registration`：`open_direct + open_registration`',
        '  - `Tier_C_plus_credentialed_dua`：`open_direct + open_registration + credentialed_dua`（含 NSRR / PhysioNet 资质审查库）', '',
        '## 2. 硬件规格（稠密 BF16 Tensor Core，**剔除 2:4 稀疏翻倍口径**）', '',
        '| GPU 型号 | 显存 | 稠密 BF16 峰值 (TFLOPS) | 依据（2026-12-22 核验） |',
        '| --- | ---: | ---: | --- |',
    ]
    for g, gs in GPU_SPECS.items():
        lines.append(f"| `{g}` | {gs['vram_gb']:.0f} GB | **{gs['dense_bf16_tflops']:.1f}** | {gs['note']} |")
    lines += [
        '', '- MFU 敏感度区间：**`0.25`**（保守/IO 受限/小批） / **`0.35`**（典型） / **`0.45`**（FlashAttention+FSDP 调优大批）。',
        '- **严禁用稀疏峰值**：官方宣传的 1,979 / 624 / 419 / 330.4 TFLOPS 均含 2:4 结构化稀疏，常规稠密预训练若误用会低估 2× 卡时。', '',
        '## 3. 精确闭式公式', '',
        '1. **三种生理信号 Tokenization 方案**（长连续流近似 $T = \\text{hours} \\times 3600$ 秒）：',
        '   - `channel_independent_patch`（LaBraM / CBraMod / BIOT 风格）：`patch=1.0s, stride=1.0s, channels_per_group=1, seq_len=1024` → $\\text{Tokens}_{1\\times} = C \\times (T / \\text{stride})$。',
        '   - `channel_packed_spatiotemporal`（多模态对齐流打包）：`patch=1.0s, stride=1.0s, channels_per_group=None(全通道打包), seq_len=512` → $\\text{Tokens}_{1\\times} = 1 \\times (T / \\text{stride})$。',
        '   - `high_density_high_rate_long_seq`（高采样率/高密度细粒度）：`patch=0.2s, stride=0.2s, channels_per_group=8, seq_len=4096` → $\\text{Tokens}_{1\\times} = \\lceil C / 8 \\rceil \\times (T / \\text{stride})$。',
        '   - 若启用 MAE 类掩码编码器（仅送可见 Token），`effective_tokens = raw_tokens * (1 - mask_ratio)`；默认 `mask_ratio = 0.0`（全序列保守上界）。',
        '2. **训练 FLOPs（前向+反向，含可选注意力和重计算）**：',
        '   $$\\text{FLOPs}_{\\text{total}} = 6ND + 12 L d_{\\text{model}} s D + 2ND_{\\text{recompute}}$$',
        '   - 核心项 `6ND`（Kaplan 2020 / Chinchilla 2022）；注意力二次项 `12 L d s D`（PaLM / Megatron-LM）；启用全量激活检查点重计算时加 `2ND`（+33.3%）。',
        '   - Epoch 倍率：`1x / 3x / 10x / chinchilla_20x`（$D = 20N$）；当有效 Epoch > 4 时标出 **`over_epoch_warning`**（Muennighoff et al. 2023 数据受限边际递减提示）。',
        '3. **GPU-hours**：$\\text{GPU-hours} = \\text{FLOPs}_{\\text{total}} / (\\text{Peak}_{\\text{dense}} \\times \\text{MFU} \\times 3600)$。',
        '4. **显存（混合精度 BF16 + FP32 主权重 + AdamW m/v）**：静态 `16 B/param` + 近似激活（检查点开 `~2 L d s B` 字节，关 `~34 L d s B` 字节），单卡可用上限按 `0.85 × VRAM` 留余量。',
        '5. **存储预算**：',
        '   - 原始体量 `raw_download_tb`（十进制 TB，另报二进制 TiB）；',
        '   - 重采样无压缩：`float16/int16 = hours × 3600 × fs × C × 2 B`，`float32 = 4 B/sample`；',
        '   - 压缩估算仅标作 **启发式区间 `[0.35×, 0.70×]`**（非实测波形压缩比）；',
        '   - 预处理临时峰值：`raw_download_tb + 2.0 × resampled_float16_tb`。', '',
        '## 4. OpenNeuro EEG 样例干跑（已验真基线：`open_direct`）', '',
        f"- **输入实测基线**（源自 `openneuro_eeg_summary_for_master.jsonl`，488 套 / 103,656 条主记录）：",
        f"  - 声明连续非派生时长：**`{base['hours_continuous_non_derivative_declared']:,.4f} h`**（{base['datasets_with_declared_duration']}/488 套有值；剔除许可冲突后 `{base['hours_excl_license_conflict']:,.4f} h`）",
        f"  - 目录主记录加配套体量：**`{base['raw_tb_decimal']:.4f} TB`**（十进制，`{base['raw_tib_binary']:.4f} TiB` 二进制，`{base['bytes_decimal']:,} B`）",
        '- **参数敏感度假设**：`C ∈ {19, 32, 64}` 通道，统一重采样 `fs = 200 Hz`，开启全量激活检查点重计算（`+2ND`）与自注意力二次项（`+12LdsD`）。', '',
        '### 4.1 存储预算（按 `C` 敏感度，`fs = 200 Hz`）', '',
        '| 通道假设 | 原始下载 (TB / TiB) | 重采样 `float16/int16` (TB) | 启发式压缩区间 (TB) | 预处理峰值 (TB) |',
        '| ---: | ---: | ---: | ---: | ---: |',
    ]
    for c_key in ('C19', 'C32', 'C64'):
        st = by_channel[c_key]['tiers']['Tier_A_open_direct']['storage']
        lines.append(
            f"| {c_key} | {st['raw_download_tb_decimal']:.4f} / {st['raw_download_tib_binary']:.4f} | "
            f"{st['resampled_float16_or_int16_tb_decimal']:.4f} | "
            f"[{st['compressed_float16_heuristic_band_tb'][0]:.4f}, {st['compressed_float16_heuristic_band_tb'][1]:.4f}] | "
            f"{st['preprocess_scratch_peak_tb_decimal']:.4f} |"
        )
    lines += [
        '', '### 4.2 样例：`C = 32, fs = 200 Hz` 下各 Tokenization 方案与模型规模（`1x` 独一无二语料 & `chinchilla_20x`）', '',
        '| 方案 | 1× Tokens | 模型 | `1x` FLOPs | `1x` H100 卡时 (MFU 0.25–0.45) | `Chinchilla 20N` 有效 Epoch | `20N` H100 卡时 (MFU 0.25–0.45) | 静态+激活显存 (GB, `mb=1`) | RTX 5090 单卡可放 (`mb=1`)? |',
        '| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | :---: |',
    ]
    t32 = by_channel['C32']['tiers']['Tier_A_open_direct']['schemes']
    for sname in TOKENIZATION_SCHEMES:
        sc = t32[sname]
        for mname in ('50M', '300M', '1B', '3B', '7B'):
            mo = sc['models'][mname]
            r1 = mo['runs']['1x']
            rc = mo['runs']['chinchilla_20x']
            h1 = r1['gpu_hours']['H100_80GB_SXM']
            hc = rc['gpu_hours']['H100_80GB_SXM']
            ep = rc['budget']['effective_epochs']
            warn = ' ⚠️' if rc['budget']['over_epoch_warning'] else ''
            fit5090 = '是' if mo['vram']['gpu_fit']['RTX_5090_32GB']['single_gpu_fits_with_headroom'] else '否(需分片)'
            lines.append(
                f"| `{sname}` | {_fmt_tokens(sc['effective_tokens_1x'])} | `{mname}` | "
                f"{_fmt_flops(r1['flops']['flops_total'])} | {_fmt_hours(h1['gpu_hours_high_mfu'])}–{_fmt_hours(h1['gpu_hours_low_mfu'])} | "
                f"{ep:.2f}×{warn} | {_fmt_hours(hc['gpu_hours_high_mfu'])}–{_fmt_hours(hc['gpu_hours_low_mfu'])} | "
                f"{mo['vram']['total_single_gpu_approx_gb']:.2f} | {fit5090} |"
            )
    lines += [
        '', '> ⚠️ 注：表中 `1x` / `20N` 卡时区间左端对应 `MFU=0.45`（下界），右端对应 `MFU=0.25`（上界）。',
        '> 当 `20N / Tokens_{1×} > 4` 时标 `⚠️`，说明仅靠 OpenNeuro 单一 EEG 库按该 Tokenization 强行喂到 Chinchilla 最优 Token 会显著重复训练，**必须结合跨库（HBN/TUEG/BDSP/NSRR/MIMIC/ICENTIA11K/emg2pose 等）扩容数据！**', '',
        '### 4.3 样例：`C = 32, 1B 模型, channel_independent_patch, 3x Epoch` 跨卡型卡时对照', '',
        '| GPU 型号 | 稠密 BF16 (TFLOPS) | MFU 0.45 (卡时) | MFU 0.35 (卡时) | MFU 0.25 (卡时) | 单卡显存可放 (`mb=1`, 85% 余量)? |',
        '| --- | ---: | ---: | ---: | ---: | :---: |',
    ]
    ex_mo = t32['channel_independent_patch']['models']['1B']
    ex_gh = ex_mo['runs']['3x']['gpu_hours']
    for gname in GPU_SPECS:
        gd = ex_gh[gname]
        fit = '是' if ex_mo['vram']['gpu_fit'][gname]['single_gpu_fits_with_headroom'] else f"否(约需 ≥{ex_mo['vram']['gpu_fit'][gname]['min_gpus_fsdp_approx']} 卡分片)"
        lines.append(
            f"| `{gname}` | {gd['dense_bf16_tflops']:.1f} | {gd['by_mfu']['mfu_0.45']:,.1f} | "
            f"{gd['by_mfu']['mfu_0.35']:,.1f} | {gd['by_mfu']['mfu_0.25']:,.1f} | {fit} |"
        )
    lines += [
        '', '## 5. 局限与待 Phase 2 补充项', '',
        '- 当前干跑仅含 OpenNeuro EEG 已声明 `RecordingDuration` 的 **313/488** 套；其余 175 套未声明或非连续记录尚未计入小时数，Phase 2 可另建上界敏感度场景。',
        '- 实际 `channels`、`sampling_rate_hz`、丢弃坏道比例、数据清洗损耗率以及 Parquet/Zarr/WebDataset 实测压缩比将在 Phase 2 汇总全部模态（`eeg-other` / `ecg` / `ppg` / `emg` / `multimodal-psg-eog`）后注入替换。',
        '- `flops_total` 未计入数据加载、CPU 预处理、跨节点 NCCL 通信和评估开销；多卡并行请另结合实测 MFU（`0.25–0.45`）区间预留预算。',
    ]
    return '\n'.join(lines) + '\n'


def self_test() -> int:
    # 1. Exact 6*N*D and 12*L*d*s*D check
    fl = estimate_training_flops(100, 1000.0, 2, 10, 8, True, False)
    assert fl['flops_core_6ND'] == 600_000.0
    assert fl['flops_attn_12LdsD'] == 12.0 * 2 * 10 * 8 * 1000.0
    assert fl['flops_recompute_2ND'] == 0.0
    fl_rc = estimate_training_flops(100, 1000.0, 2, 10, 8, False, True)
    assert fl_rc['flops_recompute_2ND'] == 200_000.0
    assert fl_rc['flops_total'] == 800_000.0

    # 2. Exact token math
    sh = ModalityShard('EEG', 'g1', 'open_direct', hours=1.0, channels=32, sampling_rate_hz=200.0, raw_storage_tb=1.0)
    t_ind = estimate_shard_tokens(sh, TOKENIZATION_SCHEMES['channel_independent_patch'])
    assert t_ind['raw_tokens'] == 32 * 3600.0
    t_pack = estimate_shard_tokens(sh, TOKENIZATION_SCHEMES['channel_packed_spatiotemporal'])
    assert t_pack['raw_tokens'] == 3600.0
    t_hd = estimate_shard_tokens(sh, TOKENIZATION_SCHEMES['high_density_high_rate_long_seq'])
    assert t_hd['raw_tokens'] == 4 * (3600.0 / 0.2)

    # 3. Exact GPU-hour & VRAM math
    gh = estimate_gpu_hours(989.0 * 1e12 * 3600.0, mfu_band=(0.5,))
    assert math.isclose(gh['H100_80GB_SXM']['by_mfu']['mfu_0.50'], 2.0, rel_tol=1e-9)
    vr = estimate_vram_gb(1_000_000_000, 24, 2048, 1024, 1, True)
    assert math.isclose(vr['static_model_adamw_gb'], 16.0, rel_tol=1e-9)

    # 4. Negative controls
    for fn in (
        lambda: ModalityShard('EEG', 'g', 'bad_tier', 1.0, 1, 100, 0.1).validate(),
        lambda: ModalityShard('EEG', 'g', 'open_direct', -1.0, 1, 100, 0.1).validate(),
        lambda: ModalityShard('EEG', 'g', 'open_direct', 1.0, 0, 100, 0.1).validate(),
        lambda: estimate_gpu_hours(1e12, mfu_band=(0.0,)),
        lambda: estimate_gpu_hours(1e12, mfu_band=(1.2,)),
        lambda: validate_token_scheme({'patch_seconds': 1.0, 'stride_seconds': 1.0, 'channels_per_group': 1, 'mask_ratio': 1.0, 'seq_len_tokens': 16}),
    ):
        try:
            fn()
        except ValueError:
            pass
        else:
            raise AssertionError('self-test failed to reject invalid input')

    print('compute_estimator self-test: PASSED (exact math + 6 negative controls)')
    return 0


def run_openneuro_dry_run() -> int:
    base = load_openneuro_verified_baseline()
    by_channel = {}
    for c in (19, 32, 64):
        sh = [ModalityShard(
            modality='EEG',
            dataset_group='OpenNeuro_EEG_488_snapshots_continuous_declared',
            access_tier='open_direct',
            hours=base['hours_continuous_non_derivative_declared'],
            channels=c,
            sampling_rate_hz=200.0,
            raw_storage_tb=base['raw_tb_decimal'],
            source_label='openneuro_eeg_summary_for_master.jsonl (channels/fs are sensitivity params)',
            is_verified_count=True,
        )]
        by_channel[f'C{c}'] = run_sizing_matrix(sh, tier_names=('Tier_A_open_direct',))
    payload = {
        'status': 'method_and_openneuro_dry_run_only_awaiting_phase2_all_modalities',
        'openneuro_verified_baseline': base,
        'assumptions': {
            'target_sampling_rate_hz': 200.0,
            'channel_sensitivity_grid': [19, 32, 64],
            'include_attention_quadratic': True,
            'activation_checkpointing_recompute': True,
            'mfu_band': list(DEFAULT_MFU_BAND),
        },
        'scenarios_by_channel_assumption': by_channel,
    }
    out_json = ROOT / 'openneuro_dry_run_results.json'
    out_md = ROOT / '算力与存储估算方法说明.md'
    out_json.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + '\n', encoding='utf-8')
    out_md.write_text(render_openneuro_methodology_md(base, by_channel), encoding='utf-8')
    print(f'Wrote {out_json} ({out_json.stat().st_size} B)')
    print(f'Wrote {out_md} ({out_md.stat().st_size} B)')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--dry-run-openneuro', action='store_true')
    ap.add_argument('--input', type=Path)
    ap.add_argument('--output', type=Path)
    ap.add_argument('--no-attn-quad', action='store_true')
    ap.add_argument('--no-ckpt-recompute', action='store_true')
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.dry_run_openneuro:
        if self_test() != 0:
            return 1
        return run_openneuro_dry_run()
    if args.input:
        shards = load_shards_from_file(args.input)
        res = run_sizing_matrix(
            shards,
            include_attention_quadratic=not args.no_attn_quad,
            activation_checkpointing_recompute=not args.no_ckpt_recompute,
        )
        if args.output:
            args.output.write_text(json.dumps(res, ensure_ascii=False, allow_nan=False, indent=2) + '\n', encoding='utf-8')
            print(f'Wrote {args.output}')
        else:
            print(json.dumps(res, ensure_ascii=False, allow_nan=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
