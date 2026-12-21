# -*- coding: utf-8 -*-
"""Conservative metadata-only pairing adjudicator for OpenNeuro EEG audits.

No network access and no waveform reading.  Separates:
  1. Independent ``*_physio.tsv[.gz]`` files against raw EEG main files:
     - ``eeg-linked-metadata``: strictly inside ``sub-*/[ses-*/]eeg/``,
       exact BIDS entity match (ignoring ``recording-``) to ONE raw EEG main
       file in the same directory, AND merged ``physio.json`` provides a
       finite plausible relative ``StartTime`` (|StartTime| < 1e8 s, rejecting
       Unix-epoch timestamps lacking an EEG clock anchor), a positive finite
       ``SamplingFrequency``, and a non-empty list of unique non-blank string
       ``Columns``.  Does NOT prove waveform overlap, clock drift, or
       sample-level synchronization.
     - ``eeg-name-match-only``: inside ``eeg/`` with exact unique entity match
       to ONE raw EEG main file, but missing/invalid/non-relative timing fields.
     - ``ambiguous``: inside ``eeg/`` with multiple exact matches, OR no exact
       match but one or more subset entity matches (e.g. physio omits ``run-``
       or ``acq-`` present on EEG).
     - ``no-eeg-match``: outside ``eeg/`` (e.g. ``func/``, ``anat/``, ``beh/``,
       ``ecg/`` — never treated as sharing the EEG clock!), hidden/derivative/
       sourcedata/``desc-`` paths, or no matching EEG file in the same ``eeg/``
       directory.  Cross-directory name matches are logged only as informational
       metadata hints with ``candidates=[]``.
  2. Non-EEG modalities (``mri``, ``emg``, ``motion``, ``nirs``, ``meg``,
     ``ieeg``, ``beh``, ``pet``, ``micr``): summarized strictly at naming
     level (same ``sub-``, explicit same ``(sub-, ses-)``, same task tuple,
     same named ``run-``) and NEVER upgraded to sample-level synchronization.

Contract expected by ``audit_inventory.py``:
    assess_pairing(main: list[str], physio: list[dict], other_files: list[tuple[str, str]])
        -> {'physio': list[dict], 'cohort': dict}
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import math
from pathlib import PurePosixPath
import re
import sys

# BIDS StartTime for physio in eeg/ is defined relative to the start of the
# corresponding EEG recording in seconds. Values with |StartTime| >= 1e8 s
# (~3.17 years) indicate absolute epoch timestamps (e.g. Unix time 1.69e9 s in
# ds005540) rather than a relative offset to EEG t=0.
MAX_PLAUSIBLE_RELATIVE_START_TIME_S = 1e8

PHYS_STATES = (
    'eeg-linked-metadata',
    'eeg-name-match-only',
    'ambiguous',
    'no-eeg-match',
)

RAW_DIR_RE = re.compile(r'^(sub-[^/]+)/(?:(ses-[^/]+)/)?([^/]+)/[^/]+$')
HIDDEN_RE = re.compile(r'(?:^|/)\.[^/]+')
PRIMARY_RE = re.compile(r'_eeg\.(?:edf|bdf|vhdr|set)$', re.I)
PHYS_RE = re.compile(r'_physio\.(?:tsv\.gz|tsv)$', re.I)


def _norm_path(path: str) -> str:
    return (path or '').replace('\\', '/')


def _entities(path: str) -> dict[str, str]:
    name = PurePosixPath(_norm_path(path)).name
    out: dict[str, str] = {}
    for part in name.split('_')[:-1]:
        if '-' in part:
            k, v = part.split('-', 1)
            out[k] = v
    return out


def _core_entities(path: str) -> dict[str, str]:
    return {k: v for k, v in _entities(path).items() if k != 'recording'}


def _parse_layout(path: str):
    p = _norm_path(path)
    if not p or HIDDEN_RE.search(p):
        return None
    m = RAW_DIR_RE.fullmatch(p)
    if not m:
        return None
    sub, ses, dtype = m.group(1), m.group(2), m.group(3).lower()
    parent = str(PurePosixPath(p).parent)
    return sub, ses, dtype, parent


def _is_raw_eeg_main(path: str) -> bool:
    p = _norm_path(path)
    info = _parse_layout(p)
    if not info:
        return False
    _, _, dtype, _ = info
    if dtype != 'eeg':
        return False
    if 'desc' in _entities(p):
        return False
    return PRIMARY_RE.search(p) is not None


def _is_finite_real(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _check_physio_timing(meta):
    """Validate merged physio sidecar timing fields.

    Returns (timing_ok, issues, summary_dict).
    """
    if not isinstance(meta, dict) or not meta:
        return False, ['physio-json-missing-or-empty'], {
            'StartTime': None,
            'SamplingFrequency': None,
            'Columns_n': None,
        }
    issues = []
    st = meta.get('StartTime')
    sf = meta.get('SamplingFrequency')
    cols = meta.get('Columns')

    if not _is_finite_real(st):
        issues.append('invalid-StartTime')
    elif abs(st) >= MAX_PLAUSIBLE_RELATIVE_START_TIME_S:
        issues.append('unix-epoch-StartTime-not-relative-offset')

    if not _is_finite_real(sf) or sf <= 0:
        issues.append('invalid-SamplingFrequency')

    cols_n = None
    if not isinstance(cols, list) or len(cols) == 0:
        issues.append('invalid-Columns')
    else:
        cols_n = len(cols)
        if not all(isinstance(c, str) and c.strip() for c in cols):
            issues.append('invalid-Columns-entry')
        elif len(set(cols)) != len(cols):
            issues.append('duplicate-Columns')

    summary = {
        'StartTime': st if _is_finite_real(st) else None,
        'SamplingFrequency': sf if _is_finite_real(sf) else None,
        'Columns_n': cols_n,
    }
    return (len(issues) == 0), issues, summary


def _match_entities(p_core: dict[str, str], entries: list[tuple[str, dict[str, str]]]):
    """Return (exact_matches, subset_matches) sorted deterministically."""
    exact = sorted(m for m, m_core in entries if m_core == p_core)
    if exact:
        return exact, []
    # Subset match catches physio paths omitting run-/acq- when multiple
    # (or even one) more-specific EEG recordings exist in the same dir.
    subset = sorted(
        m for m, m_core in entries
        if p_core and all(m_core.get(k) == v for k, v in p_core.items())
    )
    return [], subset


def _assess_physio_item(item: dict, by_eeg_dir: dict[str, list[tuple[str, dict[str, str]]]]):
    raw_path = item['path']
    p = _norm_path(raw_path)
    meta = item.get('meta')
    timing_ok, timing_issues, timing_summary = _check_physio_timing(meta)

    layout = _parse_layout(p)
    if not layout or not PHYS_RE.search(p):
        return {
            'path': raw_path,
            'state': 'no-eeg-match',
            'candidates': [],
            'reason': 'non-raw-or-hidden-or-non-physio-path',
            'directory': None,
            'timing_valid': timing_ok,
            'timing_issues': timing_issues,
            'timing': timing_summary,
        }

    sub, ses, dtype, parent = layout
    ent = _entities(p)
    if 'desc' in ent:
        return {
            'path': raw_path,
            'state': 'no-eeg-match',
            'candidates': [],
            'reason': 'desc-entity-excluded-from-raw-pairing',
            'directory': dtype,
            'timing_valid': timing_ok,
            'timing_issues': timing_issues,
            'timing': timing_summary,
        }

    p_core = _core_entities(p)

    # Strict rule: physio outside eeg/ (func/, anat/, beh/, ecg/, etc.) MUST NEVER
    # be linked to the EEG clock, even if sub/ses/task/run names happen to match.
    if dtype != 'eeg':
        sib_eeg_dir = f'{sub}/{ses}/eeg' if ses else f'{sub}/eeg'
        sib_exact, sib_subset = _match_entities(p_core, by_eeg_dir.get(sib_eeg_dir, []))
        cross_n = len(sib_exact) if sib_exact else len(sib_subset)
        reason = f'non-eeg-dir:{dtype}'
        if cross_n:
            reason += f' ({cross_n} cross-dir name match(es) in eeg/; not clock-linked)'
        return {
            'path': raw_path,
            'state': 'no-eeg-match',
            'candidates': [],
            'reason': reason,
            'directory': dtype,
            'timing_valid': timing_ok,
            'timing_issues': timing_issues,
            'timing': timing_summary,
            'cross_dir_eeg_name_matches': cross_n,
        }

    exact, subset = _match_entities(p_core, by_eeg_dir.get(parent, []))

    if len(exact) == 1:
        eeg_path = exact[0]
        if timing_ok:
            return {
                'path': raw_path,
                'state': 'eeg-linked-metadata',
                'candidates': [eeg_path],
                'reason': 'unique-eeg-dir-entity-match-with-valid-relative-timing-metadata',
                'directory': dtype,
                'timing_valid': True,
                'timing_issues': [],
                'timing': timing_summary,
            }
        return {
            'path': raw_path,
            'state': 'eeg-name-match-only',
            'candidates': [eeg_path],
            'reason': 'timing-metadata-insufficient:' + ','.join(timing_issues),
            'directory': dtype,
            'timing_valid': False,
            'timing_issues': timing_issues,
            'timing': timing_summary,
        }

    if len(exact) > 1:
        return {
            'path': raw_path,
            'state': 'ambiguous',
            'candidates': exact,
            'reason': f'multiple-exact-eeg-matches:{len(exact)}',
            'directory': dtype,
            'timing_valid': timing_ok,
            'timing_issues': timing_issues,
            'timing': timing_summary,
        }

    if subset:
        reason = (
            f'multiple-entity-subset-matches:{len(subset)}'
            if len(subset) > 1
            else 'incomplete-entity-match:eeg-has-extra-entity'
        )
        return {
            'path': raw_path,
            'state': 'ambiguous',
            'candidates': subset,
            'reason': reason,
            'directory': dtype,
            'timing_valid': timing_ok,
            'timing_issues': timing_issues,
            'timing': timing_summary,
        }

    return {
        'path': raw_path,
        'state': 'no-eeg-match',
        'candidates': [],
        'reason': 'no-matching-eeg-in-same-eeg-dir',
        'directory': dtype,
        'timing_valid': timing_ok,
        'timing_issues': timing_issues,
        'timing': timing_summary,
    }


def _naming_keys(paths: list[str]):
    subs = set()
    sub_ses = set()
    sub_ses_task = set()
    sub_ses_task_run = set()
    for raw in paths:
        p = _norm_path(raw)
        layout = _parse_layout(p)
        if not layout:
            continue
        sub, ses, _, _ = layout
        ent = _entities(p)
        subs.add(sub)
        if ses is not None:
            sub_ses.add((sub, ses))
        task = ent.get('task')
        run = ent.get('run')
        if task is not None:
            sub_ses_task.add((sub, ses, task))
        if run is not None:
            sub_ses_task_run.add((sub, ses, task, run))
    return subs, sub_ses, sub_ses_task, sub_ses_task_run


def _assess_cohort(eeg_mains: list[str], other_files: list[tuple[str, str]]) -> dict:
    by_mod: dict[str, list[str]] = defaultdict(list)
    for mod, path in other_files or ():
        by_mod[str(mod)].append(_norm_path(path))
    if not by_mod:
        return {}

    e_subs, e_ses, e_task, e_run = _naming_keys(eeg_mains)
    cohort = {}
    for mod in sorted(by_mod):
        paths = sorted(set(by_mod[mod]))
        o_subs, o_ses, o_task, o_run = _naming_keys(paths)
        shared_subs = sorted(e_subs & o_subs)
        shared_ses = sorted(e_ses & o_ses)
        shared_task = sorted(e_task & o_task)
        shared_run = sorted(e_run & o_run)
        cohort[mod] = {
            'files': len(by_mod[mod]),
            'unique_paths': len(paths),
            'other_subjects': len(o_subs),
            'shared_subjects': len(shared_subs),
            'eeg_has_sessions': bool(e_ses),
            'other_has_sessions': bool(o_ses),
            'other_subject_sessions': len(o_ses),
            'shared_subject_sessions': len(shared_ses),
            'shared_task_tuples': len(shared_task),
            'shared_named_runs': len(shared_run),
            'sync_level': (
                'L2_same_subject_or_session_name'
                if shared_subs
                else 'L1_same_dataset_unlinked'
            ),
            'sync_claim': 'metadata-naming-only-not-sample-sync',
            'example_shared_subject': shared_subs[0] if shared_subs else None,
            'example_shared_subject_session': (
                f'{shared_ses[0][0]}/{shared_ses[0][1]}' if shared_ses else None
            ),
            'example_shared_named_run': (
                {
                    'sub': shared_run[0][0],
                    'ses': shared_run[0][1],
                    'task': shared_run[0][2],
                    'run': shared_run[0][3],
                }
                if shared_run
                else None
            ),
        }
    return cohort


def assess_pairing(main, physio, other_files):
    """Assess metadata-only pairing for one dataset snapshot.

    Parameters
    ----------
    main : list[str]
        Raw EEG main file paths in the snapshot.
    physio : list[dict]
        Each item must have ``{'path': str, 'meta': dict | None}``.
    other_files : list[tuple[str, str]]
        Pairs of ``(modality, path)`` for non-EEG modalities.
    """
    eeg_mains = sorted({_norm_path(p) for p in main if _is_raw_eeg_main(p)})
    by_eeg_dir: dict[str, list[tuple[str, dict[str, str]]]] = defaultdict(list)
    for m in eeg_mains:
        parent = str(PurePosixPath(m).parent)
        by_eeg_dir[parent].append((m, _core_entities(m)))

    phys_out = [_assess_physio_item(item, by_eeg_dir) for item in (physio or ())]
    cohort = _assess_cohort(eeg_mains, other_files or ())
    return {'physio': phys_out, 'cohort': cohort}


def self_test() -> int:
    valid_meta = {'StartTime': -1.25, 'SamplingFrequency': 1000.0, 'Columns': ['cardiac', 'resp']}

    # 1. Positive: unique exact entity match in eeg/ with valid relative timing
    e1 = 'sub-01/eeg/sub-01_task-rest_run-01_eeg.vhdr'
    p1 = 'sub-01/eeg/sub-01_task-rest_run-01_recording-brainamp_physio.tsv.gz'
    res = assess_pairing([e1], [{'path': p1, 'meta': valid_meta}], [])
    assert res['physio'][0]['state'] == 'eeg-linked-metadata', res
    assert res['physio'][0]['candidates'] == [e1], res

    # 2. Negative: func/ physio must NEVER link to EEG clock
    pf = 'sub-01/func/sub-01_task-rest_run-01_physio.tsv.gz'
    res = assess_pairing([e1], [{'path': pf, 'meta': valid_meta}], [])
    assert res['physio'][0]['state'] == 'no-eeg-match', res
    assert res['physio'][0]['candidates'] == [], res

    # 3. Ambiguous: missing run- on physio matches two EEG runs
    e2 = 'sub-01/eeg/sub-01_task-rest_run-02_eeg.vhdr'
    pa = 'sub-01/eeg/sub-01_task-rest_recording-GSR_physio.tsv.gz'
    res = assess_pairing([e1, e2], [{'path': pa, 'meta': valid_meta}], [])
    assert res['physio'][0]['state'] == 'ambiguous', res
    assert res['physio'][0]['candidates'] == [e1, e2], res

    # 4. Name-match-only: missing SamplingFrequency
    bad_sf = {'StartTime': 0.0, 'SamplingFrequency': None, 'Columns': ['pupil']}
    res = assess_pairing([e1], [{'path': p1, 'meta': bad_sf}], [])
    assert res['physio'][0]['state'] == 'eeg-name-match-only', res
    assert res['physio'][0]['candidates'] == [e1], res

    # 5. Name-match-only: Unix-epoch StartTime rejected as relative offset
    unix_meta = {'StartTime': 1692513751, 'SamplingFrequency': 40, 'Columns': ['GSR']}
    res = assess_pairing([e1], [{'path': p1, 'meta': unix_meta}], [])
    assert res['physio'][0]['state'] == 'eeg-name-match-only', res
    assert 'unix-epoch-StartTime-not-relative-offset' in res['physio'][0]['timing_issues'], res

    # 6. Negative: bool StartTime / SamplingFrequency rejected
    bool_meta = {'StartTime': True, 'SamplingFrequency': True, 'Columns': ['x']}
    res = assess_pairing([e1], [{'path': p1, 'meta': bool_meta}], [])
    assert res['physio'][0]['state'] == 'eeg-name-match-only', res
    assert 'invalid-StartTime' in res['physio'][0]['timing_issues'], res
    assert 'invalid-SamplingFrequency' in res['physio'][0]['timing_issues'], res

    # 7. Other modality cohort stays naming-only (never sample sync)
    o = [('emg', 'sub-01/emg/sub-01_task-rest_run-01_emg.edf')]
    res = assess_pairing([e1], [], o)
    assert res['cohort']['emg']['shared_subjects'] == 1, res
    assert res['cohort']['emg']['shared_subject_sessions'] == 0, res
    assert res['cohort']['emg']['shared_named_runs'] == 1, res
    assert res['cohort']['emg']['sync_level'] == 'L2_same_subject_or_session_name', res
    assert res['cohort']['emg']['sync_claim'] == 'metadata-naming-only-not-sample-sync', res

    # 8. Negative: no shared subjects -> L1_same_dataset_unlinked
    o2 = [('nirs', 'sub-99/nirs/sub-99_task-rest_nirs.snirf')]
    res = assess_pairing([e1], [], o2)
    assert res['cohort']['nirs']['shared_subjects'] == 0, res
    assert res['cohort']['nirs']['sync_level'] == 'L1_same_dataset_unlinked', res

    print('audit_pairing self-test: PASSED (8/8 checks)')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    ap.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
