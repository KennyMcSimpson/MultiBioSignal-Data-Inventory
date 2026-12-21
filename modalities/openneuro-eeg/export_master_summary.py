# -*- coding: utf-8 -*-
"""Export the verified 488 OpenNeuro EEG snapshots to master-synthesis JSONL.

Strict UTF-8 without BOM.  Reads 完整调研证据.json and 来源与许可复核证据.json
read-only and emits openneuro_eeg_summary_for_master.jsonl using the unified
30-field MultiBioSignal schema plus OpenNeuro-specific structured metrics.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

ACCESS_TIERS = frozenset({'open_direct', 'open_registration', 'credentialed_dua', 'restricted_application'})
RECORDING_TYPES = frozenset({'continuous', 'epoched', 'mixed', 'short_snapshot', 'unknown'})
RAW_OR_PROCESSED = frozenset({'raw_declared', 'preprocessed_declared', 'mixed', 'derivative_declared', 'unknown'})
SYNC_LEVELS = frozenset({
    'L0_single_modality',
    'L1_same_dataset_unlinked',
    'L2_same_subject_or_session_name',
    'L3_shared_container_or_hardware_clock',
    'L4_waveform_verified_sync',
})
ACCESS_CONFLICTS = {
    'ds005385': 'readme_dua_and_36m_grace_period',
    'ds008878': 'readme_not_authorized_public_release',
}

ROOT = Path(__file__).resolve().parent
PROOF = ROOT / '完整调研证据.json'
SOURCES = ROOT / '来源与许可复核证据.json'
OUT = ROOT / 'openneuro_eeg_summary_for_master.jsonl'

KNOWN_LICENSE_CONFLICTS = {
    'ds003620': 'catalog CC0 vs root LICENSE/README ODbL',
    'ds003751': 'catalog CC0 vs root LICENSE/README ODbL',
    'ds002720': 'catalog CC0 vs README L44 CC BY 4.0',
    'ds002721': 'catalog CC0 vs README L49 CC BY 4.0',
    'ds002722': 'catalog CC0 vs README L54 CC BY 4.0',
    'ds002724': 'catalog CC0 vs README L51 CC BY 4.0',
    'ds005385': 'catalog CC0 vs README L5-L7 DUA + 36-month grace period',
    'ds005620': 'catalog CC0 vs README.txt L19 CC-BY-4.0',
    'ds005688': 'catalog CC0 vs README.txt L11-L16 academic/non-commercial only (mouse ECoG)',
    'ds005946': 'catalog CC0 vs README L7-L9 proprietary IUSS Pavia / CC-BY-NC-SA (derivative)',
    'ds006850': 'catalog CC0 vs README L7 CC BY 4.0',
    'ds008878': 'catalog CC0 vs README.md L5 not an authorized public release',
}
CROSS_REPO_NOTES = {
    'ds004362': 'Mirror of PhysioNet eegmmidb/1.0.0 (README L4); DO NOT double-count against eeg-other.',
    'ds005872': '1-subject BIDS example extracted from EEGEYENET (OSF ktv7m).',
    'ds007338': '1-subject BIDS example extracted from EEGEYENET (OSF ktv7m).',
}
HBN_IDS = {f'ds00{n}' for n in range(5505, 5517)}


def _recording_type(r):
    n = r['main']
    sh = r['shapes']
    if not n:
        return 'unknown'
    active = sum(bool(sh.get(k)) for k in ('continuous', 'epoched', 'discontinuous'))
    if active >= 2:
        return 'mixed'
    if sh.get('continuous'):
        return 'continuous'
    if sh.get('epoched'):
        return 'epoched'
    # Pure discontinuous BIDS records map to 'unknown' in the unified 5-value enum;
    # exact BIDS shape stays in openneuro_metrics.shapes and duration_basis.
    return 'unknown'


def _sync_level(r, phys_counts):
    has_same_file_nonconflict = r['channels'].get('aux-present', 0) > 0
    has_linked_phys = phys_counts.get('eeg-linked-metadata', 0) > 0
    if has_same_file_nonconflict or has_linked_phys:
        return 'L3_shared_container_or_hardware_clock'
    cohort = r.get('other') or {}
    non_beh_cohort = {k: v for k, v in cohort.items() if k != 'beh'}
    has_shared_sub = any(v.get('shared_subjects', 0) > 0 for v in non_beh_cohort.values())
    has_name_or_ambig_phys = (
        phys_counts.get('eeg-name-match-only', 0) > 0
        or phys_counts.get('ambiguous', 0) > 0
    )
    if has_shared_sub or has_name_or_ambig_phys:
        return 'L2_same_subject_or_session_name'
    non_beh_other = set(r.get('other_file_counts') or {}) - {'beh'}
    if non_beh_other or phys_counts:
        return 'L1_same_dataset_unlinked'
    return 'L0_single_modality'


def build_records():
    proof = json.load(PROOF.open(encoding='utf-8'))
    assert proof.get('pairing_assessed') is True, 'Full pairing evidence required'
    dup_map = defaultdict(list)
    for p in proof['duplicates']['pairs']:
        dup_map[p['id1']].append(f"{p['id2']}(payload={p['payload_objects']},unit={p['complete_listed_units']})")
        dup_map[p['id2']].append(f"{p['id1']}(payload={p['payload_objects']},unit={p['complete_listed_units']})")

    out = []
    for r in sorted(proof['datasets'], key=lambda x: x['id']):
        did = r['id']
        tag = r['tag']
        phys_counts = Counter(x['state'] for x in r['physio'])
        non_beh_other = {k: v for k, v in (r.get('other_file_counts') or {}).items() if k != 'beh'}
        aux_types = sorted((r.get('aux_types') or {}).keys())
        aux_nonconflict_types = sorted({
            code
            for sh in (r.get('aux_type_by_shape') or {}).values()
            for code, layers in sh.items()
            if layers.get('typed-channel-table', 0) or layers.get('sidecar-only', 0)
        })
        mods = {'EEG'}
        mods.update(k.upper() for k in non_beh_other)
        mods.update(aux_nonconflict_types)
        if phys_counts.get('eeg-linked-metadata', 0) or phys_counts.get('eeg-name-match-only', 0) or phys_counts.get('ambiguous', 0):
            mods.add('PHYSIO')
        if phys_counts.get('no-eeg-match', 0):
            mods.add('PHYSIO_UNLINKED')
        is_mm = bool(
            non_beh_other
            or aux_nonconflict_types
            or phys_counts
        )
        sync_level = _sync_level(r, phys_counts)
        note_parts = []
        if aux_nonconflict_types:
            note_parts.append(f"same-file non-conflict aux={aux_nonconflict_types} ({r['channels'].get('aux-present', 0)} recs)")
        if r.get('channels', {}).get('conflict', 0):
            note_parts.append(f"conflict={r['channels']['conflict']} ({dict(r.get('channel_conflict_categories', {}))})")
        if phys_counts:
            note_parts.append(f"physio={dict(sorted(phys_counts.items()))}")
        if non_beh_other:
            ov = {k: r['other'][k]['shared_subjects'] for k in sorted(non_beh_other) if k in r.get('other', {})}
            note_parts.append(f"other_dirs={dict(sorted(non_beh_other.items()))} shared_sub={ov}")
        note_parts.append('metadata-only; zero waveform-level sync verification')

        overlap_parts = []
        if did in dup_map:
            overlap_parts.append('cross-dataset dup: ' + ', '.join(sorted(dup_map[did])))
        if r.get('intra_duplicate_groups', 0):
            overlap_parts.append(f"intra-dataset dup: {r['intra_duplicate_groups']} group(s) / {r['intra_duplicate_extra_files']} extra file(s)")
        if did in CROSS_REPO_NOTES:
            overlap_parts.append(CROSS_REPO_NOTES[did])
        if did in HBN_IDS:
            overlap_parts.append('HBN-EEG Releases 1-11 (CC BY SA 4.0); README notes separate Release NC (CC-BY-NC-SA-4.0) not hosted on OpenNeuro/NEMAR.')
        if did in KNOWN_LICENSE_CONFLICTS:
            overlap_parts.append('LICENSE CONFLICT: ' + KNOWN_LICENSE_CONFLICTS[did])

        lic = r.get('license') or 'not_reported'
        if did in KNOWN_LICENSE_CONFLICTS:
            lic_display = f"{lic} [CONFLICT: {KNOWN_LICENSE_CONFLICTS[did]}]"
        else:
            lic_display = lic

        access_tier = 'open_direct'

        cont_n = r.get('continuous_duration_n', 0) or 0
        cont_s = r.get('continuous_declared_s', 0.0) or 0.0
        cont_total = (r.get('shapes') or {}).get('continuous', 0)
        size_n = r.get('known_record_files_size_n', 0) or 0
        size_b = r.get('known_record_files_bytes', 0) or 0

        basis_parts = [
            f'continuous_non_derivative_RecordingDuration ({cont_n}/{cont_total} continuous records)'
            if cont_n > 0 else 'not_reported'
        ]
        if (r.get('shapes') or {}).get('discontinuous', 0) > 0:
            basis_parts.append(f"bids_shapes={r['shapes']}")
        if r['derivative']:
            basis_parts.append('derivative_declared')

        rec = {
            # Unified 30 fields
            'dataset_id': did,
            'name': r.get('name') or '',
            'repository': 'OpenNeuro',
            'version_or_snapshot': tag,
            'primary_url': f'https://openneuro.org/datasets/{did}/versions/{tag}',
            'paper_doi_or_url': None,
            'primary_modality': 'EEG',
            'modalities_present': sorted(mods),
            'is_multimodal': is_mm,
            'sync_evidence_level': sync_level,
            'sync_evidence_notes': '; '.join(note_parts),
            'recording_type': _recording_type(r),
            'raw_or_processed': 'derivative_declared' if r['derivative'] else 'unknown',
            'n_subjects': r['subjects'],
            'n_recordings': r['main'],
            'total_hours_declared': round(cont_s / 3600.0, 4) if cont_n > 0 else None,
            'duration_basis': '; '.join(basis_parts),
            'storage_gb_declared': round(size_b / 1e9, 4) if size_n > 0 else None,
            'sampling_rate_hz': r.get('rates_hz') or [],
            'channel_count': None,
            'file_formats': sorted((r.get('formats') or {}).keys()),
            'access_tier': access_tier,
            'license': lic_display,
            'clinical_or_task_labels': [],
            'has_diagnostic_text': False,
            'population_species': (
                'needs_review_doc_flag'
                if 'species-review' in (r.get('document_flags') or [])
                else 'not_verified_from_metadata'
            ),
            'overlap_or_dedup_notes': '; '.join(overlap_parts) if overlap_parts else '',
            'verification_status': 'api_tree_verified',
            'verified_utc': proof['audited_utc'],
            'evidence_excerpt': (
                f"tree_n={r['tree_n']}; main={r['main']}; shapes={r['shapes']}; "
                f"channels={r['channels']}; software_filters={r['software_filters']}; "
                f"physio_states={dict(sorted(phys_counts.items()))}; docs={r['docs_read_paths']}"
            ),
            # Structured OpenNeuro audit extras
            'openneuro_metrics': {
                'derivative': bool(r['derivative']),
                'eeg_only_metadata_candidate': bool(r['eeg_only_metadata_candidate']),
                'catalog_subjects': r.get('catalog_subjects'),
                'explicit_subject_sessions': r.get('explicit_subject_sessions', 0),
                'paths_with_run_entity': r.get('paths_with_run_entity', 0),
                'shapes': r['shapes'],
                'channels': r['channels'],
                'channel_conflict_categories': r.get('channel_conflict_categories', {}),
                'aux_types': r.get('aux_types', {}),
                'pair_record': r.get('pair_record', {}),
                'physio_state_counts': dict(sorted(phys_counts.items())),
                'physio_json_coverage': r.get('physio_json_coverage', {}),
                'other_file_counts': r.get('other_file_counts', {}),
                'cohort_overlap': r.get('other', {}),
                'software_filters': r.get('software_filters', {}),
                'known_record_files_bytes': size_b,
                'known_record_files_size_n': size_n,
                'document_flags': r.get('document_flags', []),
                'license_conflict': KNOWN_LICENSE_CONFLICTS.get(did),
                'access_conflict': ACCESS_CONFLICTS.get(did),
                'cross_dup_partners': sorted(dup_map.get(did, ())),
                'intra_duplicate_groups': r.get('intra_duplicate_groups', 0),
                'hidden_excluded_main': r.get('hidden_excluded_main', []),
            },
        }
        out.append(rec)
    return out


def validate_records(records):
    required = {
        'dataset_id', 'name', 'repository', 'version_or_snapshot', 'primary_url',
        'paper_doi_or_url', 'primary_modality', 'modalities_present', 'is_multimodal',
        'sync_evidence_level', 'sync_evidence_notes', 'recording_type', 'raw_or_processed',
        'n_subjects', 'n_recordings', 'total_hours_declared', 'duration_basis',
        'storage_gb_declared', 'sampling_rate_hz', 'channel_count', 'file_formats',
        'access_tier', 'license', 'clinical_or_task_labels', 'has_diagnostic_text',
        'population_species', 'overlap_or_dedup_notes', 'verification_status',
        'verified_utc', 'evidence_excerpt',
    }
    for r in records:
        did = r.get('dataset_id', '?')
        missing = required - set(r)
        assert not missing, f'{did} missing {missing}'
        assert r['access_tier'] in ACCESS_TIERS, f"{did} bad access_tier: {r['access_tier']}"
        assert r['recording_type'] in RECORDING_TYPES, f"{did} bad recording_type: {r['recording_type']}"
        assert r['raw_or_processed'] in RAW_OR_PROCESSED, f"{did} bad raw_or_processed: {r['raw_or_processed']}"
        assert r['sync_evidence_level'] in SYNC_LEVELS, f"{did} bad sync_evidence_level: {r['sync_evidence_level']}"
        assert r['sync_evidence_level'] != 'L4_waveform_verified_sync', f'{did} overclaimed L4'
        assert isinstance(r['is_multimodal'], bool), f'{did} is_multimodal not bool'
        assert r['is_multimodal'] == (r['sync_evidence_level'] != 'L0_single_modality'), (
            f"{did} mismatch is_multimodal={r['is_multimodal']} vs sync={r['sync_evidence_level']}"
        )
        assert (not r['is_multimodal']) == (r['modalities_present'] == ['EEG']), (
            f"{did} mismatch is_multimodal={r['is_multimodal']} vs mods={r['modalities_present']}"
        )


def self_test():
    base = {
        'dataset_id': 'ds000001', 'name': 't', 'repository': 'OpenNeuro',
        'version_or_snapshot': '1.0.0', 'primary_url': 'https://example.org',
        'paper_doi_or_url': None, 'primary_modality': 'EEG',
        'modalities_present': ['EEG'], 'is_multimodal': False,
        'sync_evidence_level': 'L0_single_modality', 'sync_evidence_notes': 'n',
        'recording_type': 'continuous', 'raw_or_processed': 'unknown',
        'n_subjects': 1, 'n_recordings': 1, 'total_hours_declared': 1.0,
        'duration_basis': 'd', 'storage_gb_declared': 0.1, 'sampling_rate_hz': [250],
        'channel_count': None, 'file_formats': ['edf'], 'access_tier': 'open_direct',
        'license': 'CC0', 'clinical_or_task_labels': [], 'has_diagnostic_text': False,
        'population_species': 'not_verified_from_metadata', 'overlap_or_dedup_notes': '',
        'verification_status': 'api_tree_verified', 'verified_utc': '2026-12-22T00:00:00+00:00',
        'evidence_excerpt': 'ok',
    }
    validate_records([base])
    for name, bad in [
        ('bad_access_tier', dict(base, access_tier='open_direct_with_readme_dua_conflict')),
        ('bad_recording_type', dict(base, recording_type='derivative')),
        ('bad_discontinuous', dict(base, recording_type='discontinuous')),
        ('bad_l4', dict(base, is_multimodal=True, modalities_present=['ECG', 'EEG'], sync_evidence_level='L4_waveform_verified_sync')),
        ('bad_mm_l2', dict(base, is_multimodal=False, sync_evidence_level='L2_same_subject_or_session_name')),
        ('bad_mm_mods', dict(base, is_multimodal=True, modalities_present=['EEG'], sync_evidence_level='L2_same_subject_or_session_name')),
    ]:
        try:
            validate_records([bad])
        except AssertionError:
            pass
        else:
            raise AssertionError(f'self-test failed to reject {name}')
    print('export_master_summary self-test: PASSED (1 positive + 6 negative controls)')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    self_test()
    records = build_records()
    assert len(records) == 488, f'Expected 488 records, got {len(records)}'
    assert len({r['dataset_id'] for r in records}) == 488
    assert sum(r['n_recordings'] for r in records) == 103656
    validate_records(records)
    with OUT.open('w', encoding='utf-8', newline='\n') as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, allow_nan=False) + '\n')
    levels = Counter(r['sync_evidence_level'] for r in records)
    rtypes = Counter(r['recording_type'] for r in records)
    tiers = Counter(r['access_tier'] for r in records)
    print(f'Wrote {OUT} ({len(records)} rows, {sum(r["n_recordings"] for r in records)} recordings)')
    print('sync_evidence_level:', dict(sorted(levels.items())))
    print('recording_type:', dict(sorted(rtypes.items())))
    print('access_tier:', dict(sorted(tiers.items())))


if __name__ == '__main__':
    main()
