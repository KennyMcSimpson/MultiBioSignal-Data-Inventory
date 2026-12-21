# -*- coding: utf-8 -*-
"""Comprehensive unit and real-cache integration tests for audit_pairing.py."""
from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import audit_fetch as af
import audit_inventory as ai
from audit_pairing import (
    MAX_PLAUSIBLE_RELATIVE_START_TIME_S,
    PHYS_STATES,
    assess_pairing,
)
import scan


def _load_real_dataset(did: str, meta: ai.Meta):
    tree = af.read_tree(af.CACHE / 'trees' / f'{did}.json.gz')
    files = tree['files']
    index = ai.index_side(files)
    main = [p for p, k, s, isdir in files if not isdir and scan.PRIMARY.search(p) and scan.raw_path(p)]
    physio = []
    other_files = []
    for p, obj, sz, isdir in files:
        t = ai.classify_other(p, isdir)
        if t:
            other_files.append((t, p))
        if not isdir and ai.RAW.fullmatch(p) and ai.PHYS.search(p) and not ai.HIDDEN.search(p):
            val, _, _ = ai.merge_metadata(meta, *ai.lookup(index, p, 'physio'))
            physio.append({'path': p, 'meta': val or None})
    return main, physio, other_files


class SyntheticPairingTests(unittest.TestCase):
    def setUp(self):
        self.valid = {'StartTime': 0.0, 'SamplingFrequency': 500.0, 'Columns': ['cardiac', 'resp']}

    def test_unique_valid_negative_and_zero_starttime(self):
        eeg = ['sub-01/ses-01/eeg/sub-01_ses-01_task-rest_run-01_eeg.vhdr']
        phys = [{
            'path': 'sub-01/ses-01/eeg/sub-01_ses-01_task-rest_run-01_recording-bp_physio.tsv.gz',
            'meta': {'StartTime': -3.51, 'SamplingFrequency': 1000, 'Columns': ['cardiac']},
        }]
        out = assess_pairing(eeg, phys, [])
        self.assertEqual(out['physio'][0]['state'], 'eeg-linked-metadata')
        self.assertEqual(out['physio'][0]['candidates'], eeg)

        # Negative zero (-0.0) and positive relative StartTime also pass
        for st in (-0.0, 0, 12.5, 565.17):
            phys[0]['meta'] = {'StartTime': st, 'SamplingFrequency': 250.5, 'Columns': ['a']}
            out = assess_pairing(eeg, phys, [])
            self.assertEqual(out['physio'][0]['state'], 'eeg-linked-metadata')

    def test_multiple_physio_streams_for_one_eeg_both_link(self):
        eeg = ['sub-01/eeg/sub-01_task-det_run-01_eeg.vhdr']
        phys = [
            {'path': 'sub-01/eeg/sub-01_task-det_run-01_recording-brainamp_physio.tsv.gz', 'meta': self.valid},
            {'path': 'sub-01/eeg/sub-01_task-det_run-01_recording-eyetracking_physio.tsv.gz', 'meta': self.valid},
        ]
        out = assess_pairing(eeg, phys, [])
        self.assertEqual([x['state'] for x in out['physio']], ['eeg-linked-metadata', 'eeg-linked-metadata'])
        self.assertEqual([x['candidates'] for x in out['physio']], [eeg, eeg])

    def test_same_name_multi_candidate_ambiguity(self):
        eeg = [
            'sub-01/eeg/sub-01_task-emo_run-01_eeg.edf',
            'sub-01/eeg/sub-01_task-emo_run-02_eeg.edf',
        ]
        phys = [{'path': 'sub-01/eeg/sub-01_task-emo_recording-GSR_physio.tsv.gz', 'meta': self.valid}]
        out = assess_pairing(eeg, phys, [])
        self.assertEqual(out['physio'][0]['state'], 'ambiguous')
        self.assertEqual(out['physio'][0]['candidates'], sorted(eeg))

    def test_two_formats_exact_entity_ambiguity(self):
        eeg = [
            'sub-01/eeg/sub-01_task-emo_eeg.edf',
            'sub-01/eeg/sub-01_task-emo_eeg.vhdr',
        ]
        phys = [{'path': 'sub-01/eeg/sub-01_task-emo_physio.tsv.gz', 'meta': self.valid}]
        out = assess_pairing(eeg, phys, [])
        self.assertEqual(out['physio'][0]['state'], 'ambiguous')
        self.assertEqual(out['physio'][0]['candidates'], sorted(eeg))

    def test_incomplete_subset_single_eeg_not_upgraded_to_linked(self):
        eeg = ['sub-01/eeg/sub-01_task-emo_run-01_eeg.edf']
        phys = [{'path': 'sub-01/eeg/sub-01_task-emo_recording-GSR_physio.tsv.gz', 'meta': self.valid}]
        out = assess_pairing(eeg, phys, [])
        self.assertEqual(out['physio'][0]['state'], 'ambiguous')
        self.assertIn('incomplete-entity-match', out['physio'][0]['reason'])

    def test_exact_match_wins_when_no_run_and_run_both_exist(self):
        eeg = [
            'sub-01/eeg/sub-01_task-emo_eeg.edf',
            'sub-01/eeg/sub-01_task-emo_run-01_eeg.edf',
        ]
        phys = [{'path': 'sub-01/eeg/sub-01_task-emo_recording-GSR_physio.tsv.gz', 'meta': self.valid}]
        out = assess_pairing(eeg, phys, [])
        self.assertEqual(out['physio'][0]['state'], 'eeg-linked-metadata')
        self.assertEqual(out['physio'][0]['candidates'], ['sub-01/eeg/sub-01_task-emo_eeg.edf'])

    def test_invalid_timing_fields_downgrade_to_name_match_only(self):
        eeg = ['sub-01/eeg/sub-01_task-rest_eeg.edf']
        p = 'sub-01/eeg/sub-01_task-rest_recording-eye1_physio.tsv.gz'
        bad_metas = [
            (None, 'physio-json-missing-or-empty'),
            ({}, 'physio-json-missing-or-empty'),
            ({'StartTime': None, 'SamplingFrequency': 100, 'Columns': ['a']}, 'invalid-StartTime'),
            ({'StartTime': '0.0', 'SamplingFrequency': 100, 'Columns': ['a']}, 'invalid-StartTime'),
            ({'StartTime': math.nan, 'SamplingFrequency': 100, 'Columns': ['a']}, 'invalid-StartTime'),
            ({'StartTime': math.inf, 'SamplingFrequency': 100, 'Columns': ['a']}, 'invalid-StartTime'),
            ({'StartTime': -math.inf, 'SamplingFrequency': 100, 'Columns': ['a']}, 'invalid-StartTime'),
            ({'StartTime': True, 'SamplingFrequency': 100, 'Columns': ['a']}, 'invalid-StartTime'),
            ({'StartTime': 1692513751, 'SamplingFrequency': 40, 'Columns': ['GSR']}, 'unix-epoch-StartTime-not-relative-offset'),
            ({'StartTime': -MAX_PLAUSIBLE_RELATIVE_START_TIME_S, 'SamplingFrequency': 40, 'Columns': ['GSR']}, 'unix-epoch-StartTime-not-relative-offset'),
            ({'StartTime': 0, 'SamplingFrequency': 0, 'Columns': ['a']}, 'invalid-SamplingFrequency'),
            ({'StartTime': 0, 'SamplingFrequency': -10, 'Columns': ['a']}, 'invalid-SamplingFrequency'),
            ({'StartTime': 0, 'SamplingFrequency': None, 'Columns': ['a']}, 'invalid-SamplingFrequency'),
            ({'StartTime': 0, 'SamplingFrequency': math.nan, 'Columns': ['a']}, 'invalid-SamplingFrequency'),
            ({'StartTime': 0, 'SamplingFrequency': math.inf, 'Columns': ['a']}, 'invalid-SamplingFrequency'),
            ({'StartTime': 0, 'SamplingFrequency': '100', 'Columns': ['a']}, 'invalid-SamplingFrequency'),
            ({'StartTime': 0, 'SamplingFrequency': False, 'Columns': ['a']}, 'invalid-SamplingFrequency'),
            ({'StartTime': 0, 'SamplingFrequency': 100, 'Columns': []}, 'invalid-Columns'),
            ({'StartTime': 0, 'SamplingFrequency': 100, 'Columns': None}, 'invalid-Columns'),
            ({'StartTime': 0, 'SamplingFrequency': 100, 'Columns': 'a,b'}, 'invalid-Columns'),
            ({'StartTime': 0, 'SamplingFrequency': 100, 'Columns': ['a', '']}, 'invalid-Columns-entry'),
            ({'StartTime': 0, 'SamplingFrequency': 100, 'Columns': ['a', '   ']}, 'invalid-Columns-entry'),
            ({'StartTime': 0, 'SamplingFrequency': 100, 'Columns': ['a', 123]}, 'invalid-Columns-entry'),
            ({'StartTime': 0, 'SamplingFrequency': 100, 'Columns': ['a', 'a']}, 'duplicate-Columns'),
        ]
        for meta, expected_issue in bad_metas:
            with self.subTest(meta=meta):
                out = assess_pairing(eeg, [{'path': p, 'meta': meta}], [])
                item = out['physio'][0]
                self.assertEqual(item['state'], 'eeg-name-match-only')
                self.assertEqual(item['candidates'], eeg)
                self.assertIn(expected_issue, item['timing_issues'])

    def test_non_eeg_dirs_never_link_to_eeg_clock(self):
        eeg = ['sub-01/ses-01/eeg/sub-01_ses-01_task-rest_run-01_eeg.vhdr']
        for dtype in ('func', 'anat', 'beh', 'ecg', 'meg', 'nirs', 'ieeg', 'motion'):
            p = f'sub-01/ses-01/{dtype}/sub-01_ses-01_task-rest_run-01_physio.tsv.gz'
            out = assess_pairing(eeg, [{'path': p, 'meta': self.valid}], [])
            item = out['physio'][0]
            self.assertEqual(item['state'], 'no-eeg-match', dtype)
            self.assertEqual(item['candidates'], [], dtype)
            self.assertIn(f'non-eeg-dir:{dtype}', item['reason'])
            self.assertEqual(item['cross_dir_eeg_name_matches'], 1)

    def test_ses_run_acq_and_recording_entity_handling(self):
        eeg = ['sub-01/ses-01/eeg/sub-01_ses-01_task-a_acq-hi_run-01_eeg.edf']
        cases = [
            # ses mismatch
            ('sub-01/ses-02/eeg/sub-01_ses-02_task-a_acq-hi_run-01_physio.tsv.gz', 'no-eeg-match'),
            # run mismatch
            ('sub-01/ses-01/eeg/sub-01_ses-01_task-a_acq-hi_run-02_physio.tsv.gz', 'no-eeg-match'),
            # acq mismatch
            ('sub-01/ses-01/eeg/sub-01_ses-01_task-a_acq-lo_run-01_physio.tsv.gz', 'no-eeg-match'),
            # extra run- entity not on EEG -> no-eeg-match
            ('sub-01/ses-01/eeg/sub-01_ses-01_task-a_acq-hi_run-01_split-01_physio.tsv.gz', 'no-eeg-match'),
            # matching acq + run + arbitrary recording label -> linked
            ('sub-01/ses-01/eeg/sub-01_ses-01_task-a_acq-hi_run-01_recording-ppg_physio.tsv.gz', 'eeg-linked-metadata'),
            # missing acq- entity (subset match) -> ambiguous, never linked
            ('sub-01/ses-01/eeg/sub-01_ses-01_task-a_run-01_recording-ppg_physio.tsv.gz', 'ambiguous'),
        ]
        for p, expected in cases:
            with self.subTest(path=p):
                out = assess_pairing(eeg, [{'path': p, 'meta': self.valid}], [])
                self.assertEqual(out['physio'][0]['state'], expected)

    def test_hidden_derivative_and_desc_excluded(self):
        eeg = ['sub-01/eeg/sub-01_task-rest_eeg.edf']
        bad_paths = [
            'sub-01/eeg/._sub-01_task-rest_physio.tsv.gz',
            'derivatives/p/sub-01/eeg/sub-01_task-rest_physio.tsv.gz',
            'sourcedata/sub-01/eeg/sub-01_task-rest_physio.tsv.gz',
            'sub-01/eeg/sub-01_task-rest_desc-clean_physio.tsv.gz',
        ]
        for p in bad_paths:
            with self.subTest(path=p):
                out = assess_pairing(eeg, [{'path': p, 'meta': self.valid}], [])
                self.assertEqual(out['physio'][0]['state'], 'no-eeg-match')
                self.assertEqual(out['physio'][0]['candidates'], [])

    def test_other_modality_cohort_levels(self):
        eeg = [
            'sub-01/ses-01/eeg/sub-01_ses-01_task-t_run-01_eeg.edf',
            'sub-02/ses-01/eeg/sub-02_ses-01_task-t_run-01_eeg.edf',
        ]
        other = [
            ('mri', 'sub-01/ses-mri/anat/sub-01_ses-mri_T1w.nii.gz'),
            ('emg', 'sub-01/ses-01/emg/sub-01_ses-01_task-t_run-01_emg.edf'),
            ('nirs', 'sub-99/ses-01/nirs/sub-99_ses-01_task-t_nirs.snirf'),
        ]
        out = assess_pairing(eeg, [], other)
        c = out['cohort']
        self.assertEqual(c['mri']['shared_subjects'], 1)
        self.assertEqual(c['mri']['shared_subject_sessions'], 0)
        self.assertEqual(c['mri']['shared_named_runs'], 0)
        self.assertEqual(c['mri']['sync_level'], 'L2_same_subject_or_session_name')
        self.assertEqual(c['mri']['sync_claim'], 'metadata-naming-only-not-sample-sync')

        self.assertEqual(c['emg']['shared_subjects'], 1)
        self.assertEqual(c['emg']['shared_subject_sessions'], 1)
        self.assertEqual(c['emg']['shared_named_runs'], 1)
        self.assertEqual(c['emg']['sync_claim'], 'metadata-naming-only-not-sample-sync')

        self.assertEqual(c['nirs']['shared_subjects'], 0)
        self.assertEqual(c['nirs']['sync_level'], 'L1_same_dataset_unlinked')


class RealCacheIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = ai.Meta()

    def _counts(self, did):
        main, physio, other = _load_real_dataset(did, self.meta)
        out = assess_pairing(main, physio, other)
        from collections import Counter
        st = Counter(x['state'] for x in out['physio'])
        self.assertTrue(set(st) <= set(PHYS_STATES))
        return st, out

    def test_ds006374_all_linked_dual_physio(self):
        st, out = self._counts('ds006374')
        self.assertEqual(dict(st), {'eeg-linked-metadata': 705})
        linked_eegs = {x['candidates'][0] for x in out['physio']}
        self.assertEqual(len(linked_eegs), 358)

    def test_ds006768_all_linked(self):
        st, _ = self._counts('ds006768')
        self.assertEqual(dict(st), {'eeg-linked-metadata': 203})

    def test_ds005872_and_ds007338_linked(self):
        self.assertEqual(dict(self._counts('ds005872')[0]), {'eeg-linked-metadata': 1})
        self.assertEqual(dict(self._counts('ds007338')[0]), {'eeg-linked-metadata': 1})

    def test_ds008257_missing_sf_downgraded(self):
        st, out = self._counts('ds008257')
        self.assertEqual(dict(st), {'eeg-name-match-only': 768})
        self.assertTrue(all('invalid-SamplingFrequency' in x['timing_issues'] for x in out['physio']))

    def test_ds005540_unix_epoch_and_ambiguity_and_missing(self):
        st, out = self._counts('ds005540')
        self.assertEqual(dict(st), {
            'eeg-name-match-only': 20,
            'ambiguous': 72,
            'no-eeg-match': 2,
        })
        for x in out['physio']:
            if x['state'] == 'eeg-name-match-only':
                self.assertIn('unix-epoch-StartTime-not-relative-offset', x['timing_issues'])
            if x['state'] == 'ambiguous':
                self.assertEqual(len(x['candidates']), 2)

    def test_non_eeg_dir_datasets_never_link(self):
        expected_no_match = {
            'ds004511': 136,
            'ds004582': 73,
            'ds004587': 202,
            'ds005185': 192,
            'ds005530': 17,
            'ds005795': 71,
            'ds007169': 18,
            'ds007262': 18,
            'ds007537': 60,
            'ds007554': 781,
            'ds008302': 692,
            'ds008322': 20,
        }
        for did, n in expected_no_match.items():
            with self.subTest(did=did):
                st, out = self._counts(did)
                self.assertEqual(dict(st), {'no-eeg-match': n})
                self.assertTrue(all(x['candidates'] == [] for x in out['physio']))

    def test_other_modality_real_edge_cases(self):
        # ds005873: 124 shared sub/ses and 2804 shared runs, still naming-only
        _, out_emg = self._counts('ds005873')
        self.assertEqual(out_emg['cohort']['emg']['shared_subjects'], 124)
        self.assertEqual(out_emg['cohort']['emg']['shared_subject_sessions'], 124)
        self.assertEqual(out_emg['cohort']['emg']['shared_named_runs'], 2804)
        self.assertEqual(out_emg['cohort']['emg']['sync_claim'], 'metadata-naming-only-not-sample-sync')

        # ds008892: disjoint subjects -> L1_same_dataset_unlinked
        _, out_nirs = self._counts('ds008892')
        self.assertEqual(out_nirs['cohort']['nirs']['shared_subjects'], 0)
        self.assertEqual(out_nirs['cohort']['nirs']['sync_level'], 'L1_same_dataset_unlinked')

        # ds007353: ses-eeg vs ses-meg -> shared_subjects=27, shared_subject_sessions=0
        _, out_meg = self._counts('ds007353')
        self.assertEqual(out_meg['cohort']['meg']['shared_subjects'], 27)
        self.assertEqual(out_meg['cohort']['meg']['shared_subject_sessions'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
