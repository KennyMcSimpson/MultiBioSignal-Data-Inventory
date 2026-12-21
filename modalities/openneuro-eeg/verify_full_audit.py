# -*- coding: utf-8 -*-
"""Independent read-only recalculation verifier for the pinned OpenNeuro EEG audit.

Does not import audit_inventory or reuse its classifiers.  Reads the frozen
catalog (筛选证据.json, 补扫证据.json), audit-cache/trees and texts, and — when
present — 完整调研证据.json plus OpenNeuro_EEG_逐记录证据.tsv.gz.

Checks: 488 unique id@tag; 103657 main files by agreed raw path + four
suffixes (recounted from trees); per-record unique keys / id-version / path
sets; mutually exclusive group totals with per-dataset membership and
positive/negative boundaries (shape, extra channels, pairing; missing is not
'none'); object ledger denominator after key-dedup with later-success
remediation; duration and byte attribution.  Distinguishes complete metadata
from unread/unknown.  Does not hard-code group totals.

Exit: 0 pass; 1 failed check or self-test; 2 analyzer outputs not yet written.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'audit-cache'
TREES = CACHE / 'trees'
TEXTS = CACHE / 'texts'
SCREEN = ROOT / '筛选证据.json'
SUPPLEMENT = ROOT / '补扫证据.json'
PROOF = ROOT / '完整调研证据.json'
TSV = ROOT / 'OpenNeuro_EEG_逐记录证据.tsv.gz'

PINNED_DATASETS = 488
PINNED_MAIN = 103656
PINNED_MAIN_LEGACY = 103657
FOUR_FORMATS = frozenset({'edf', 'bdf', 'vhdr', 'set'})
RAW = re.compile(r'^sub-[^/]+/(?:ses-[^/]+/)?eeg/[^/]+$', re.I)
RAW_ANY = re.compile(r'^sub-[^/]+/(?:ses-[^/]+/)?([^/]+)/[^/]+$')
HIDDEN = re.compile(r'(?:^|/)\.[^/]+')
PRIMARY = re.compile(r'_eeg\.(edf|bdf|vhdr|set)$', re.I)
PHYS_FILE = re.compile(r'_physio\.(?:tsv\.gz|tsv)$', re.I)
PHYS_JSON_FILE = re.compile(r'(?:^|_)physio\.json$', re.I)
EEG_JSON_FILE = re.compile(r'(?:^|_)eeg\.json$', re.I)
ANNEX = re.compile(r'SHA256E?-s(\d+)--([0-9a-f]{64})(?:\..+)?')
MD5_ANNEX = re.compile(r'MD5E?-s(\d+)--([0-9a-f]{32})(?:\..+)?')
DID = re.compile(r'^ds\d{6,}$')
MAX_REL_START_TIME_S = 1e8

PHYS_STATES = frozenset({'eeg-linked-metadata', 'eeg-name-match-only', 'ambiguous', 'no-eeg-match'})
NON_EEG_SIGNAL_RE = {
    'mri': ({'anat', 'func', 'func-complex', 'dwi', 'fmap', 'perf'}, re.compile(r'\.nii(?:\.gz)?$', re.I)),
    'meg': ({'meg'}, re.compile(r'_meg\.(?:fif|ds|con|sqd|pdf|raw)$', re.I)),
    'ieeg': ({'ieeg'}, re.compile(r'_ieeg\.(?:edf|bdf|vhdr|set|mefd|nwb|trc)$', re.I)),
    'nirs': ({'nirs', 'fnirs'}, re.compile(r'_(?:nirs|fnirs)\.(?:snirf|mat|nirs)$', re.I)),
    'motion': ({'motion'}, re.compile(r'_motion\.(?:tsv(?:\.gz)?|c3d)$', re.I)),
    'mov': ({'mov'}, re.compile(r'_mov\.edf$', re.I)),
    'pos': ({'pos'}, re.compile(r'_position\.tsv(?:\.gz)?$', re.I)),
    'ecg': ({'ecg'}, re.compile(r'_ecg\.(?:edf|bdf|vhdr|set|tsv(?:\.gz)?)$', re.I)),
    'emg': ({'emg'}, re.compile(r'_emg\.(?:edf|bdf|vhdr|set|tsv\.gz)$', re.I)),
    'eyetrack': ({'eye_tracker', 'eye', 'et', 'eyetrack', 'pupil'}, re.compile(r'\.(?:set|edf|tsv(?:\.gz)?)$', re.I)),
    'biopac': ({'biopac'}, re.compile(r'\.svd$', re.I)),
    'video': ({'video'}, re.compile(r'\.(?:mp4|avi)$', re.I)),
    'pet': ({'pet'}, re.compile(r'_pet\.nii(?:\.gz)?$', re.I)),
    'micr': ({'micr'}, re.compile(r'\.(?:tif|tiff|png|jpg|jpeg)$', re.I)),
}
NON_SIGNAL_EYETRACK = re.compile(r'_(?:channels|events|electrodes|coordsystem|scans)\.tsv(?:\.gz)?$', re.I)

DECLARED_SHAPES = frozenset({'continuous', 'epoched', 'discontinuous'})
SHAPES = DECLARED_SHAPES | {'?'}
CHANNEL_STATES = frozenset({'eeg-only-listed', 'aux-present', 'conflict', 'indeterminate'})
PAIR_STATES = frozenset({'both', 'same-file-only', 'separate-linked-only', 'no-link-established'})
AUX_SOURCES = frozenset({'none', 'typed-channel-table', 'sidecar-only', 'conflict'})
FILTERS = frozenset({'listed', 'none-claimed', 'not-declared'})
UNREAD_GAPS = frozenset({
    'object-not-read', 'object-not-readable', 'not-listed',
    'same-level-ambiguous', 'invalid-json',
})
SHAPE_UNREAD_OR_INVALID = UNREAD_GAPS | {
    'shape-not-declared', 'shape-invalid', 'shape-epochlength-conflict',
}
TSV_FIELDS = (
    'id', 'tag', 'recording_path', 'shape', 'shape_gap', 'channel_state',
    'additional_types', 'aux_evidence_source', 'channel_flags',
    'channel_conflicts', 'channel_gap', 'eeg_json_paths', 'channels_tsv_path',
    'linked_physio_paths', 'declared_seconds', 'sampling_hz', 'software_filters',
    'declared_derivative', 'companions_gap', 'listed_bytes',
)
PROOF_TOP = (
    'frozen_utc', 'audited_utc', 'metadata_ok', 'metadata_errors',
    'datasets', 'duplicates',
)
DATASET_KEYS = (
    'id', 'tag', 'name', 'license', 'derivative', 'scope_tags', 'subjects',
    'main', 'tree_n', 'null_entries', 'tree_checked_utc', 'formats',
    'side_coverage', 'shapes', 'shape_gaps', 'channels', 'channel_gaps',
    'aux_types', 'pair_record', 'aux_evidence_sources', 'channel_flags',
    'same_file_nonconflict', 'physio', 'physio_json_coverage', 'other',
    'other_file_counts', 'software_filters', 'docs_n', 'document_flags',
    'doc_proof_paths', 'paths_outside_raw', 'nonstandard_eeg',
    'structural_flags', 'rates_hz', 'continuous_declared_s',
    'continuous_duration_n', 'known_record_files_bytes',
    'known_record_files_size_n', 'eeg_only_metadata_candidate',
    'shape_examples',
)
DUP_KEYS = (
    'dataset_count', 'shared_payload_objects',
    'shared_complete_unit_signatures', 'pairs',
)


def _issue(code, loc, detail=''):
    loc = loc or '-'
    return f'{code} | {loc} | {detail}' if detail else f'{code} | {loc}'


def load_json(path):
    with path.open(encoding='utf-8') as f:
        return json.load(f)


def entities(path):
    name = path.replace('\\', '/').rsplit('/', 1)[-1]
    out = {}
    for part in name.split('_')[:-1]:
        if '-' in part:
            k, v = part.split('-', 1)
            out[k] = v
    return out


def is_main_file(path, isdir=False, allow_hidden=False):
    """Agreed raw BIDS EEG layout + four suffixes; no desc- entity; hides ._* unless legacy."""
    if isdir or not path:
        return False
    path = path.replace('\\', '/')
    if not allow_hidden and HIDDEN.search(path):
        return False
    if not RAW.fullmatch(path):
        return False
    if 'desc' in entities(path):
        return False
    return PRIMARY.search(path) is not None


def main_ext(path):
    return path.rsplit('.', 1)[-1].lower()


def canonical_id(key):
    m = ANNEX.fullmatch(key or '')
    return 'sha256:' + m.group(2) if m else key


def canonical_sig(key):
    if not isinstance(key, str):
        return None
    m = MD5_ANNEX.fullmatch(key)
    if m:
        return 'md5:' + m.group(2)
    return canonical_id(key)


def parse_num(value):
    if value in (None, ''):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(n) or n <= 0:
        return None
    return n


def split_multi(value, sep):
    if not value:
        return []
    return [p for p in value.split(sep) if p]


def counter_from_dict(d):
    return Counter({k: int(v) for k, v in (d or {}).items()})


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

def load_catalog():
    original = load_json(SCREEN)
    extra = load_json(SUPPLEMENT)
    return original, extra


def merge_catalog(original, extra):
    rows = {r['id']: r for r in original['records']}
    for row in extra.get('records') or ():
        rows[row['id']] = row
    return rows, original.get('started_utc')


def verify_catalog(original, extra):
    issues = []
    records = original.get('records') or []
    pages = original.get('pages') or []
    ids = [r.get('id') for r in records]
    loc = SCREEN.name
    if len(ids) != PINNED_DATASETS:
        issues.append(_issue('catalog-count', loc, f'n={len(ids)} pinned={PINNED_DATASETS}'))
    if len(set(ids)) != len(ids):
        dup = sorted({i for i in ids if ids.count(i) > 1})
        issues.append(_issue('catalog-duplicate-id', loc, ','.join(dup[:12])))
    pairs = [(r.get('id'), r.get('tag')) for r in records]
    if len(set(pairs)) != len(pairs):
        issues.append(_issue('catalog-duplicate-id-tag', loc))
    missing_tag = [r.get('id') for r in records if not r.get('tag')]
    if missing_tag:
        issues.append(_issue('catalog-missing-tag', loc, ','.join(missing_tag[:8])))
    bad_id = [i for i in ids if not (isinstance(i, str) and DID.fullmatch(i))]
    if bad_id:
        issues.append(_issue('catalog-bad-id', loc, ','.join(map(str, bad_id[:8]))))
    page_n = sum(p.get('n') or 0 for p in pages)
    if page_n != len(ids):
        issues.append(_issue('catalog-page-sum', loc, f'sum_n={page_n} records={len(ids)}'))
    for i, p in enumerate(pages):
        if p.get('count') != PINNED_DATASETS:
            issues.append(_issue('catalog-page-count', loc, f'page[{i}] count={p.get("count")}'))
    if pages and pages[-1].get('hasNextPage'):
        issues.append(_issue('catalog-unclosed', loc, 'last page hasNextPage'))
    if extra.get('base_started_utc') != original.get('started_utc'):
        issues.append(_issue('supplement-clock', SUPPLEMENT.name,
                             f'{extra.get("base_started_utc")} != {original.get("started_utc")}'))
    base = {r['id']: r for r in records}
    seen_extra = set()
    for row in extra.get('records') or ():
        did = row.get('id')
        if did in seen_extra:
            issues.append(_issue('supplement-duplicate-id', SUPPLEMENT.name, did))
        seen_extra.add(did)
        if did not in base:
            issues.append(_issue('supplement-unknown-id', SUPPLEMENT.name, did))
        elif row.get('tag') != base[did].get('tag'):
            issues.append(_issue('supplement-tag-drift', did,
                                 f'{row.get("tag")} != {base[did].get("tag")}'))
    merged, _ = merge_catalog(original, extra)
    if len(merged) != PINNED_DATASETS:
        issues.append(_issue('merged-count', '-', f'n={len(merged)} pinned={PINNED_DATASETS}'))
    tags = {(r['id'], r['tag']) for r in merged.values()}
    if len(tags) != len(merged):
        issues.append(_issue('merged-id-tag-not-unique', '-'))
    return issues


# ---------------------------------------------------------------------------
# Trees (independent main-file recount)
# ---------------------------------------------------------------------------

def read_tree(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


def mains_from_tree(tree, allow_hidden=False):
    files = tree.get('files') or []
    out = []
    seen = set()
    for item in files:
        if not isinstance(item, (list, tuple)) or len(item) < 4:
            continue
        path, _obj, _size, isdir = item[0], item[1], item[2], item[3]
        if is_main_file(path, bool(isdir), allow_hidden=allow_hidden):
            if path in seen:
                continue
            seen.add(path)
            out.append(path)
    return out


def load_tree_mains(rows, allow_hidden=False):
    issues = []
    mains = {}
    meta = {}
    pinned = PINNED_MAIN_LEGACY if allow_hidden else PINNED_MAIN
    for did, row in sorted(rows.items()):
        path = TREES / f'{did}.json.gz'
        if not path.exists():
            issues.append(_issue('tree-missing', did))
            mains[did] = []
            meta[did] = None
            continue
        tree = read_tree(path)
        if tree.get('id') != did:
            issues.append(_issue('tree-id-mismatch', did, tree.get('id')))
        if tree.get('tag') != row.get('tag'):
            issues.append(_issue('tree-tag-mismatch', did,
                                 f'{tree.get("tag")} != {row.get("tag")}'))
        mains[did] = mains_from_tree(tree, allow_hidden=allow_hidden)
        meta[did] = tree
        screen_main = row.get('main')
        if allow_hidden:
            if screen_main is not None and int(screen_main) != len(mains[did]):
                issues.append(_issue('screen-main-drift', did,
                                     f'screen={screen_main} tree={len(mains[did])}'))
        else:
            hidden_n = len(mains_from_tree(tree, allow_hidden=True)) - len(mains[did])
            if screen_main is not None and int(screen_main) != len(mains[did]) + hidden_n:
                issues.append(_issue('screen-main-drift', did,
                                     f'screen={screen_main} tree={len(mains[did])}+{hidden_n}'))
    total = sum(len(v) for v in mains.values())
    if total != pinned:
        issues.append(_issue('main-count', 'trees',
                             f'independent={total} pinned={pinned}'))
    extra_fmt = []
    for did, paths in mains.items():
        for p in paths:
            if main_ext(p) not in FOUR_FORMATS:
                extra_fmt.append(f'{did}:{p}')
    if extra_fmt:
        issues.append(_issue('main-format', extra_fmt[0], f'n={len(extra_fmt)}'))
    return mains, meta, issues


# ---------------------------------------------------------------------------
# Object ledger (independent of analyzer output)
# ---------------------------------------------------------------------------

def iter_shards():
    paths = sorted(TEXTS.glob('batch-*.jsonl.gz'))
    if not paths:
        return
    for path in paths:
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def fold_ledger(items):
    """Dedup by key.  A later success remediates an earlier failure for the same key."""
    objects = {}
    for item in items:
        key = item.get('key')
        if not key:
            continue
        prev = objects.get(key)
        if item.get('ok') or not (prev and prev.get('ok')):
            objects[key] = item
    return objects


def ledger_counts(objects):
    ok = Counter(x.get('kind') or '?' for x in objects.values() if x.get('ok'))
    err = Counter(x.get('error') or '?' for x in objects.values() if not x.get('ok'))
    return ok, err


def verify_ledger(objects, proof):
    issues = []
    loc = 'ledger'
    ok, err = ledger_counts(objects)
    reported_ok = counter_from_dict(proof.get('metadata_ok'))
    reported_err = counter_from_dict(proof.get('metadata_errors'))
    if ok != reported_ok:
        issues.append(_issue('ledger-ok-mismatch', loc,
                             f'independent={dict(ok)} reported={dict(reported_ok)}'))
    if err != reported_err:
        issues.append(_issue('ledger-error-mismatch', loc,
                             f'independent={dict(err)} reported={dict(reported_err)}'))
    n = len(objects)
    if n != sum(ok.values()) + sum(err.values()):
        issues.append(_issue('ledger-denominator', loc,
                             f'unique={n} ok={sum(ok.values())} fail={sum(err.values())}'))
    return issues


# ---------------------------------------------------------------------------
# TSV
# ---------------------------------------------------------------------------

def load_tsv(path):
    with gzip.open(path, 'rt', encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t')
        fields = tuple(reader.fieldnames or ())
        rows = list(reader)
    return fields, rows


def pair_bucket(row):
    linkage = row.get('aux_evidence_source') or ''
    linked = split_multi(row.get('linked_physio_paths'), ';')
    has_aux = linkage in ('typed-channel-table', 'sidecar-only')
    if has_aux and linked:
        return 'both'
    if has_aux:
        return 'same-file-only'
    if linked:
        return 'separate-linked-only'
    return 'no-link-established'


def verify_tsv_header(fields):
    issues = []
    if fields != TSV_FIELDS:
        issues.append(_issue('tsv-header', TSV.name,
                             f'got={list(fields)} expected={list(TSV_FIELDS)}'))
    return issues


def verify_record_keys(tsv_rows, rows, mains, allow_hidden=False):
    issues = []
    keys = []
    by_ds = defaultdict(list)
    for i, rec in enumerate(tsv_rows, start=2):
        did, tag, path = rec.get('id'), rec.get('tag'), rec.get('recording_path')
        loc = f'{did}:{path}' if did else f'tsv:{i}'
        keys.append((did, tag, path))
        by_ds[did].append(rec)
        if did not in rows:
            issues.append(_issue('tsv-unknown-id', loc))
            continue
        if tag != rows[did].get('tag'):
            issues.append(_issue('tsv-tag-mismatch', loc,
                                 f'{tag} != {rows[did].get("tag")}'))
        if not is_main_file(path or '', allow_hidden=allow_hidden):
            issues.append(_issue('tsv-path-not-main', loc))
        if mains.get(did) is not None and path not in set(mains[did]):
            issues.append(_issue('tsv-path-not-in-tree', loc))
    if len(keys) != len(set(keys)):
        dup = [k for k, n in Counter(keys).items() if n > 1][:8]
        issues.append(_issue('tsv-duplicate-key', TSV.name, repr(dup)))
    for did, paths in mains.items():
        listed = [r.get('recording_path') for r in by_ds.get(did, ())]
        if set(listed) != set(paths):
            issues.append(_issue('tsv-path-set', did,
                                 f'tsv={len(listed)} tree={len(paths)} '
                                 f'only_tsv={len(set(listed) - set(paths))} '
                                 f'only_tree={len(set(paths) - set(listed))}'))
        elif len(listed) != len(paths):
            issues.append(_issue('tsv-path-multiset', did))
    return issues, by_ds


def verify_boundaries(tsv_rows):
    """Positive/negative edges.  Missing/unread must not be treated as 'none'."""
    issues = []
    unread_n = 0
    complete_n = 0
    for rec in tsv_rows:
        did = rec.get('id')
        path = rec.get('recording_path')
        loc = f'{did}:{path}'
        shape = rec.get('shape')
        gap = rec.get('shape_gap') or ''
        state = rec.get('channel_state')
        ch_gap = rec.get('channel_gap') or ''
        flags = set(split_multi(rec.get('channel_flags'), ';'))
        types = split_multi(rec.get('additional_types'), ',')
        linkage = rec.get('aux_evidence_source') or ''
        eeg_json = split_multi(rec.get('eeg_json_paths'), ';')
        ch_tsv = rec.get('channels_tsv_path') or ''
        filt = rec.get('software_filters') or ''
        deriv = rec.get('declared_derivative') or ''
        companions = rec.get('companions_gap') or ''
        nbytes = rec.get('listed_bytes') or ''
        seconds = rec.get('declared_seconds') or ''

        json_unread = (gap in UNREAD_GAPS) or (not eeg_json)
        ch_unread = (ch_gap in UNREAD_GAPS) or ('tsv-missing' in flags) or (not ch_tsv)
        unread = json_unread or ch_unread
        if unread:
            unread_n += 1
        else:
            complete_n += 1

        if shape not in SHAPES:
            issues.append(_issue('shape-unknown-label', loc, shape))
        if gap and shape != '?':
            issues.append(_issue('shape-gap-not-unknown', loc, f'shape={shape} gap={gap}'))
        if shape in DECLARED_SHAPES and gap:
            issues.append(_issue('shape-declared-with-gap', loc, f'{shape}/{gap}'))
        if gap in SHAPE_UNREAD_OR_INVALID and shape != '?':
            issues.append(_issue('shape-missing-as-declared', loc, f'{shape}/{gap}'))
        if not eeg_json and shape in DECLARED_SHAPES:
            issues.append(_issue('shape-without-json', loc, shape))

        if state not in CHANNEL_STATES:
            issues.append(_issue('channel-unknown-label', loc, state))
        if state == 'eeg-only-listed':
            if ch_gap or 'tsv-missing' in flags or not ch_tsv:
                issues.append(_issue('channel-missing-as-none', loc,
                                     f'state={state} gap={ch_gap or "tsv-missing"}'))
            if types:
                issues.append(_issue('channel-eeg-only-has-aux', loc, ','.join(types)))
            if unread:
                issues.append(_issue('channel-unread-as-eeg-only', loc))
        if state == 'aux-present' and not types:
            issues.append(_issue('channel-aux-without-types', loc))
        if state == 'conflict' and not (rec.get('channel_conflicts') or '').strip():
            issues.append(_issue('channel-conflict-empty', loc))
        if state == 'aux-present' and linkage == 'sidecar-only' and (not eeg_json or gap in UNREAD_GAPS):
            issues.append(_issue('channel-aux-sidecar-unread', loc, gap or 'no-json'))
        if state == 'aux-present' and linkage == 'typed-channel-table' and not ch_tsv:
            issues.append(_issue('channel-aux-table-missing', loc))
        if types and state == 'eeg-only-listed':
            issues.append(_issue('channel-types-vs-eeg-only', loc))
        if linkage not in AUX_SOURCES:
            issues.append(_issue('aux-source-unknown', loc, linkage))
        if linkage == 'none' and state == 'eeg-only-listed' and unread:
            issues.append(_issue('aux-none-from-unread', loc))
        if filt not in FILTERS:
            issues.append(_issue('filter-unknown', loc, filt))
        if json_unread and filt == 'none-claimed':
            issues.append(_issue('filter-missing-as-none', loc))

        bucket = pair_bucket(rec)
        if bucket not in PAIR_STATES:
            issues.append(_issue('pair-unknown', loc, bucket))

        if deriv not in ('', 'yes'):
            issues.append(_issue('derivative-flag', loc, deriv))
        if companions and nbytes:
            issues.append(_issue('bytes-with-companion-gap', loc,
                                 f'gap={companions} bytes={nbytes}'))
        if nbytes not in ('',) and parse_num(nbytes) is None:
            try:
                if int(nbytes) <= 0:
                    issues.append(_issue('bytes-nonpositive', loc, nbytes))
            except (TypeError, ValueError):
                issues.append(_issue('bytes-not-int', loc, nbytes))
        if seconds not in ('',) and parse_num(seconds) is None:
            issues.append(_issue('seconds-not-numeric', loc, seconds))
        if rec.get('shape') != 'continuous' and parse_num(seconds) is not None:
            # allowed on the row; must not later enter continuous totals
            pass
    return issues, complete_n, unread_n


# ---------------------------------------------------------------------------
# JSON contract + group totals + duration/bytes
# ---------------------------------------------------------------------------

def verify_proof_contract(proof):
    issues = []
    loc = PROOF.name
    for k in PROOF_TOP:
        if k not in proof:
            issues.append(_issue('proof-missing-key', loc, k))
    dups = proof.get('duplicates') or {}
    for k in DUP_KEYS:
        if k not in dups:
            issues.append(_issue('duplicates-missing-key', loc, k))
    datasets = proof.get('datasets')
    if not isinstance(datasets, list):
        issues.append(_issue('proof-datasets-type', loc, type(datasets).__name__))
        return issues
    if len(datasets) != PINNED_DATASETS:
        issues.append(_issue('proof-dataset-count', loc,
                             f'n={len(datasets)} pinned={PINNED_DATASETS}'))
    seen = set()
    for spec in datasets:
        did = spec.get('id')
        if did in seen:
            issues.append(_issue('proof-duplicate-id', did))
        seen.add(did)
        if spec.get('tree_error'):
            continue
        missing = [k for k in DATASET_KEYS if k not in spec]
        if missing:
            issues.append(_issue('dataset-missing-key', did, ','.join(missing[:8])))
    return issues


def _sum_counter(d, allowed, loc, name, n_main, issues):
    c = counter_from_dict(d)
    extra = set(c) - allowed
    if extra:
        issues.append(_issue(f'{name}-unexpected', loc, ','.join(sorted(extra))))
    if sum(c.values()) != n_main:
        issues.append(_issue(f'{name}-sum', loc,
                             f'sum={sum(c.values())} main={n_main} {dict(c)}'))
    return c


def unread_for_eeg_only(row):
    # Shape declaration quality is distinct from whether the sidecar was read.
    shape_gap = row.get('shape_gap') or ''
    semantic_gap = {'shape-not-declared','shape-invalid','shape-epochlength-conflict'}
    return bool(row.get('channel_gap') or (shape_gap and shape_gap not in semantic_gap) or
                'tsv-missing' in split_multi(row.get('channel_flags'), ';') or
                not split_multi(row.get('eeg_json_paths'), ';'))


def verify_dataset_groups(spec, tsv_recs, tree_paths, tree, row, pairing_assessed=True):
    issues = []
    did = spec.get('id')
    loc = did
    if spec.get('tree_error'):
        if tree is not None:
            issues.append(_issue('tree-error-but-cached', loc))
        if tsv_recs:
            issues.append(_issue('tree-error-has-tsv', loc, str(len(tsv_recs))))
        return issues
    n_main = int(spec.get('main') or 0)
    if n_main != len(tsv_recs) or n_main != len(tree_paths):
        issues.append(_issue('dataset-main', loc,
                             f'json={n_main} tsv={len(tsv_recs)} tree={len(tree_paths)}'))
    if spec.get('tag') != (row or {}).get('tag'):
        issues.append(_issue('dataset-tag', loc, f'{spec.get("tag")} != {(row or {}).get("tag")}'))
    if tree is not None:
        if spec.get('tree_n') != tree.get('total_paths'):
            issues.append(_issue('dataset-tree-n', loc,
                                 f'{spec.get("tree_n")} != {tree.get("total_paths")}'))
        if spec.get('null_entries') != tree.get('null_entries'):
            issues.append(_issue('dataset-null-entries', loc))
        if spec.get('tag') != tree.get('tag'):
            issues.append(_issue('dataset-tree-tag', loc))

    shapes_t = Counter(r.get('shape') for r in tsv_recs)
    ch_t = Counter(r.get('channel_state') for r in tsv_recs)
    if pairing_assessed:
        pair_t = Counter(pair_bucket(r) for r in tsv_recs)
    else:
        pair_t = Counter({'not-assessed':len(tsv_recs)}) if tsv_recs else Counter()
        if any(r.get('linked_physio_paths') for r in tsv_recs):
            issues.append(_issue('partial-unexpected-physio-link', loc))
        if any(p.get('state') != 'not-assessed' or p.get('candidates') for p in spec.get('physio',())):
            issues.append(_issue('partial-unexpected-physio-decision', loc))
        if spec.get('other'):
            issues.append(_issue('partial-unexpected-other-pairing', loc))
    filt_t = Counter(r.get('software_filters') for r in tsv_recs)
    fmt_t = Counter(main_ext(r.get('recording_path', '')) for r in tsv_recs)
    aux_t = Counter(r.get('aux_evidence_source') for r in tsv_recs)

    shapes_j = _sum_counter(spec.get('shapes'), SHAPES, loc, 'shapes', n_main, issues)
    ch_j = _sum_counter(spec.get('channels'), CHANNEL_STATES, loc, 'channels', n_main, issues)
    pair_labels = PAIR_STATES if pairing_assessed else {'not-assessed'}
    pair_j = _sum_counter(spec.get('pair_record'), pair_labels, loc, 'pair', n_main, issues)
    filt_j = _sum_counter(spec.get('software_filters'), FILTERS, loc, 'filters', n_main, issues)
    aux_j = _sum_counter(spec.get('aux_evidence_sources'), AUX_SOURCES, loc, 'aux-source', n_main, issues)

    if shapes_j != shapes_t:
        issues.append(_issue('shapes-tsv-json', loc, f'tsv={dict(shapes_t)} json={dict(shapes_j)}'))
    if ch_j != ch_t:
        issues.append(_issue('channels-tsv-json', loc, f'tsv={dict(ch_t)} json={dict(ch_j)}'))
    if pair_j != pair_t:
        issues.append(_issue('pair-tsv-json', loc, f'tsv={dict(pair_t)} json={dict(pair_j)}'))
    if filt_j != filt_t:
        issues.append(_issue('filters-tsv-json', loc, f'tsv={dict(filt_t)} json={dict(filt_j)}'))
    if aux_j != aux_t:
        issues.append(_issue('aux-source-tsv-json', loc, f'tsv={dict(aux_t)} json={dict(aux_j)}'))
    if counter_from_dict(spec.get('formats')) != fmt_t:
        issues.append(_issue('formats-tsv-json', loc,
                             f'tsv={dict(fmt_t)} json={spec.get("formats")}'))

    if int(spec.get('same_file_nonconflict') or 0) != ch_t.get('aux-present', 0):
        issues.append(_issue('same-file-nonconflict', loc,
                             f'{spec.get("same_file_nonconflict")} vs aux-present={ch_t.get("aux-present", 0)}'))

    subs = {p.split('/')[0] for p in tree_paths if p}
    if spec.get('subjects') != len(subs):
        issues.append(_issue('subjects', loc, f'{spec.get("subjects")} vs {len(subs)}'))

    deriv = bool(spec.get('derivative'))
    deriv_tsv = {r.get('declared_derivative') or '' for r in tsv_recs}
    if deriv and deriv_tsv and deriv_tsv != {'yes'}:
        issues.append(_issue('derivative-tsv', loc, repr(deriv_tsv)))
    if not deriv and 'yes' in deriv_tsv:
        issues.append(_issue('derivative-tsv-yes', loc))

    if spec.get('eeg_only_metadata_candidate'):
        if deriv or ch_t.get('eeg-only-listed', 0) != n_main:
            issues.append(_issue('pure-candidate-vs-channels', loc, dict(ch_t)))
        if any(unread_for_eeg_only(r) for r in tsv_recs):
            issues.append(_issue('pure-candidate-from-unread', loc))
        if any(split_multi(r.get('additional_types'), ',') for r in tsv_recs):
            issues.append(_issue('pure-candidate-has-aux', loc))

    dur_s, dur_n, size_b, size_n = 0.0, 0, 0, 0
    for r in tsv_recs:
        sec = parse_num(r.get('declared_seconds'))
        if (r.get('shape') == 'continuous' and sec is not None
                and (r.get('declared_derivative') or '') != 'yes'):
            dur_s += sec
            dur_n += 1
        raw_b = r.get('listed_bytes') or ''
        if raw_b != '' and not (r.get('companions_gap') or ''):
            try:
                size_b += int(raw_b)
                size_n += 1
            except (TypeError, ValueError):
                issues.append(_issue('bytes-not-int', f'{did}:{r.get("recording_path")}', raw_b))
    if round(dur_s, 4) != round(float(spec.get('continuous_declared_s') or 0), 4):
        issues.append(_issue('duration-attr', loc,
                             f'tsv={round(dur_s, 4)} json={spec.get("continuous_declared_s")}'))
    if dur_n != int(spec.get('continuous_duration_n') or 0):
        issues.append(_issue('duration-n', loc,
                             f'tsv={dur_n} json={spec.get("continuous_duration_n")}'))
    if size_b != int(spec.get('known_record_files_bytes') or 0):
        issues.append(_issue('bytes-attr', loc,
                             f'tsv={size_b} json={spec.get("known_record_files_bytes")}'))
    if size_n != int(spec.get('known_record_files_size_n') or 0):
        issues.append(_issue('bytes-n', loc,
                             f'tsv={size_n} json={spec.get("known_record_files_size_n")}'))
    return issues


def _is_finite_real(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _valid_timing_dict(val):
    if not isinstance(val, dict) or not val:
        return False
    st = val.get('StartTime')
    sf = val.get('SamplingFrequency')
    cols = val.get('Columns')
    if not _is_finite_real(st) or abs(st) >= MAX_REL_START_TIME_S:
        return False
    if not _is_finite_real(sf) or sf <= 0:
        return False
    if not isinstance(cols, list) or not cols:
        return False
    if not all(isinstance(c, str) and c.strip() for c in cols):
        return False
    if len(set(cols)) != len(cols):
        return False
    return True


def _index_sidecars(tree, kind_re):
    from pathlib import PurePosixPath
    by_parent = defaultdict(list)
    for item in tree.get('files') or ():
        if len(item) < 4 or item[3]:
            continue
        p, obj = item[0], item[1]
        if HIDDEN.search(p):
            continue
        if kind_re.search(PurePosixPath(p).name):
            by_parent[str(PurePosixPath(p).parent)].append((entities(p), p, obj))
    return by_parent


def _merged_sidecar_from_index(by_parent, objects, target_path, json_cache=None):
    """Independently merge BIDS inherited JSON sidecars from a pre-indexed tree."""
    from pathlib import PurePosixPath
    ent = entities(target_path)
    chain = []
    for parent in reversed(PurePosixPath(target_path).parents):
        hits = [(p, obj) for pent, p, obj in by_parent.get(str(parent), ())
                if all(ent.get(k) == v for k, v in pent.items())]
        if len(hits) > 1:
            return None, 'same-level-ambiguous'
        chain.extend(hits)
    if not chain:
        return None, 'not-listed'
    merged = {}
    for _p, obj in chain:
        cid = canonical_id(obj)
        if json_cache is not None and cid in json_cache:
            d = json_cache[cid]
            if d is None:
                return None, 'invalid-json'
            merged.update(d)
            continue
        rec = objects.get(cid)
        if not rec or not rec.get('ok'):
            return None, 'object-not-read'
        try:
            d = json.loads(rec['text'], parse_constant=lambda _: None)
        except ValueError:
            if json_cache is not None:
                json_cache[cid] = None
            return None, 'invalid-json'
        if not isinstance(d, dict):
            if json_cache is not None:
                json_cache[cid] = None
            return None, 'invalid-json'
        if json_cache is not None:
            json_cache[cid] = d
        merged.update(d)
    return merged, None


def _merged_sidecar_from_tree(tree, objects, target_path, kind_re):
    """Convenience wrapper for single-record tests."""
    return _merged_sidecar_from_index(_index_sidecars(tree, kind_re), objects, target_path)


def verify_pure_candidate_tree(spec, tree):
    """Reject eeg_only_metadata_candidate if tree contains any non-EEG signal or physio."""
    issues = []
    if not spec.get('eeg_only_metadata_candidate') or tree is None:
        return issues
    did = spec.get('id')
    for item in tree.get('files') or ():
        if len(item) < 4 or item[3]:
            continue
        p = item[0]
        if HIDDEN.search(p):
            continue
        m = RAW_ANY.fullmatch(p)
        if not m:
            continue
        dtype = m.group(1).lower()
        if dtype == 'eeg':
            if PHYS_FILE.search(p):
                issues.append(_issue('pure-candidate-has-physio', did, p))
            continue
        if PHYS_FILE.search(p):
            issues.append(_issue('pure-candidate-has-physio', did, p))
            continue
        if dtype == 'beh' and p.lower().endswith('_video.mp4'):
            issues.append(_issue('pure-candidate-has-other', did, p))
            continue
        for mod, (dirs, pat) in NON_EEG_SIGNAL_RE.items():
            if dtype in dirs and pat.search(p):
                if mod == 'eyetrack' and NON_SIGNAL_EYETRACK.search(p):
                    continue
                issues.append(_issue('pure-candidate-has-other', did, f'{mod}:{p}'))
                break
    return issues


def verify_physio_full(spec, tsv_recs, tree, objects):
    """Independently verify physio pairing states and timing metadata against tree + texts."""
    from pathlib import PurePosixPath
    issues = []
    did = spec.get('id')
    phys_items = spec.get('physio') or []
    tree_phys = sorted(
        item[0] for item in (tree.get('files') or ())
        if len(item) >= 4 and not item[3] and not HIDDEN.search(item[0])
        and RAW_ANY.fullmatch(item[0]) and PHYS_FILE.search(item[0])
    )
    reported_paths = [x.get('path') for x in phys_items]
    if set(reported_paths) != set(tree_phys) or len(reported_paths) != len(tree_phys):
        issues.append(_issue('physio-path-set', did, f'reported={len(reported_paths)} tree={len(tree_phys)}'))

    raw_eegs = set(mains_from_tree(tree, allow_hidden=False))
    by_dir = defaultdict(list)
    for m in raw_eegs:
        core = {k: v for k, v in entities(m).items() if k != 'recording'}
        by_dir[str(PurePosixPath(m).parent)].append((m, core))

    expected_links = defaultdict(list)
    phys_side_idx = _index_sidecars(tree, PHYS_JSON_FILE) if phys_items else {}
    json_cache = {}
    for entry in phys_items:
        p = entry.get('path') or ''
        st = entry.get('state')
        cands = entry.get('candidates') or []
        loc = f'{did}:{p}'
        if st not in PHYS_STATES:
            issues.append(_issue('physio-unknown-state', loc, str(st)))
            continue
        m = RAW_ANY.fullmatch(p)
        dtype = m.group(1).lower() if m and not HIDDEN.search(p) else ''
        if dtype != 'eeg':
            if st != 'no-eeg-match' or cands:
                issues.append(_issue('physio-non-eeg-linked', loc, f'dir={dtype} state={st} cands={len(cands)}'))
            continue
        p_core = {k: v for k, v in entities(p).items() if k != 'recording'}
        parent = str(PurePosixPath(p).parent)
        exact = sorted(e for e, ec in by_dir.get(parent, ()) if ec == p_core)
        subset = sorted(e for e, ec in by_dir.get(parent, ()) if not exact and p_core and all(ec.get(k) == v for k, v in p_core.items()))
        if st == 'eeg-linked-metadata':
            if len(cands) != 1 or cands[0] not in raw_eegs or exact != cands:
                issues.append(_issue('physio-linked-bad-candidate', loc, f'cands={cands} exact={exact}'))
                continue
            merged, ep = _merged_sidecar_from_index(phys_side_idx, objects, p, json_cache)
            if ep or not _valid_timing_dict(merged):
                issues.append(_issue('physio-linked-bad-timing', loc, f'ep={ep} st={merged.get("StartTime") if merged else None} sf={merged.get("SamplingFrequency") if merged else None}'))
                continue
            expected_links[cands[0]].append(p)
        elif st == 'eeg-name-match-only':
            if len(cands) != 1 or exact != cands:
                issues.append(_issue('physio-name-only-bad-candidate', loc, f'cands={cands} exact={exact}'))
                continue
            merged, ep = _merged_sidecar_from_index(phys_side_idx, objects, p, json_cache)
            if not ep and _valid_timing_dict(merged):
                issues.append(_issue('physio-valid-timing-downgraded', loc))
        elif st == 'ambiguous':
            expected_cands = exact if len(exact) > 1 else subset
            if not expected_cands or sorted(cands) != expected_cands:
                issues.append(_issue('physio-ambiguous-mismatch', loc, f'cands={cands} expected={expected_cands}'))
        elif st == 'no-eeg-match':
            if cands or exact or subset:
                issues.append(_issue('physio-missed-match', loc, f'exact={exact} subset={subset}'))

    for r in tsv_recs:
        epath = r.get('recording_path')
        got_links = sorted(split_multi(r.get('linked_physio_paths'), ';'))
        exp_links = sorted(expected_links.get(epath, ()))
        if got_links != exp_links:
            issues.append(_issue('tsv-physio-link-mismatch', f'{did}:{epath}', f'tsv={got_links} json={exp_links}'))
    return issues


def _indep_file_parts(path, payload):
    prefix, ext = path.rsplit('.', 1)
    main = payload[path]
    data = main
    companions = []
    gap = ''
    if ext.lower() == 'vhdr':
        names = [prefix + '.eeg', prefix + '.vmrk']
        companions = [n for n in names if n in payload]
        data = payload.get(names[0])
        if len(companions) != len(names):
            gap = 'brainvision-companion-not-listed'
    elif ext.lower() == 'set' and (fd := prefix + '.fdt') in payload:
        companions = [fd]
        data = payload[fd]
    sig = canonical_sig(data[0]) if data and isinstance(data[0], str) else None
    if sig and not (sig.startswith(('sha256:', 'md5:')) or re.fullmatch(r'[0-9a-f]{40,64}', sig)):
        sig = None
    ids = [canonical_sig(main[0]), *(canonical_sig(payload[p][0]) for p in companions)]
    comp = tuple(ids) if sig and not gap and all(ids) else None
    sizes = [main[1], *(payload[p][1] for p in companions)]
    size = sum(sizes) if all(type(n) is int and n > 0 for n in sizes) and not gap else None
    return sig, comp, gap, size


def _indep_filter_leaves(v):
    if isinstance(v, dict):
        return [x for sub in v.values() for x in _indep_filter_leaves(sub)] if v else []
    if isinstance(v, list):
        return [x for sub in v for x in _indep_filter_leaves(sub)]
    return [v]


def _indep_filter_class(info):
    v = info.get('SoftwareFilters')
    if v is None:
        return 'not-declared'
    nd = {'', 'n/a', 'na', 'unknown'}
    nn = {'none', 'no', 'no filters', 'no filter', 'not applied'}
    if isinstance(v, (dict, list)):
        leaves = _indep_filter_leaves(v)
        if not leaves:
            return 'not-declared'
        normed = [x.strip().casefold() if isinstance(x, str) else None for x in leaves]
        if all(x in nd for x in normed):
            return 'not-declared'
        if all(x in (nd | nn) for x in normed):
            return 'none-claimed'
        return 'listed'
    if isinstance(v, str):
        s = v.strip().casefold()
        if s in nn:
            return 'none-claimed'
        if s not in nd:
            return 'listed'
    return 'not-declared'


def verify_tree_bytes_and_duplicates(rows, trees, by_ds, proof):
    """Independently recompute listed_bytes, companions_gap, and MD5+SHA256 cross duplicates."""
    from itertools import combinations
    issues = []
    sigs, units = defaultdict(Counter), defaultdict(Counter)
    for did, row in sorted(rows.items()):
        tree = trees.get(did)
        if tree is None:
            continue
        payload = {item[0]: (item[1], item[2]) for item in (tree.get('files') or ()) if len(item) >= 4 and not item[3]}
        deriv = str(row.get('dataset_type')).casefold() == 'derivative'
        for r in by_ds.get(did, ()):
            p = r.get('recording_path')
            if p not in payload:
                continue
            sig, comp, gap, size = _indep_file_parts(p, payload)
            exp_b = '' if size is None else str(size)
            if (r.get('companions_gap') or '') != gap:
                issues.append(_issue('tree-companions-gap', f'{did}:{p}', f'tsv={r.get("companions_gap")} tree={gap}'))
            if (r.get('listed_bytes') or '') != exp_b:
                issues.append(_issue('tree-listed-bytes', f'{did}:{p}', f'tsv={r.get("listed_bytes")} tree={exp_b}'))
            if sig and not deriv:
                sigs[sig][did] += 1
            if comp and not deriv:
                units[comp][did] += 1
    c_sig, c_unit = Counter(), Counter()
    ds_set = set()
    for src, dst in ((sigs, c_sig), (units, c_unit)):
        for ids in src.values():
            if len(ids) > 1:
                ds_set.update(ids)
                dst.update(combinations(sorted(ids), 2))
    dups = proof.get('duplicates') or {}
    exp_ds = len(ds_set)
    exp_sig = sum(len(ids) > 1 for ids in sigs.values())
    exp_unit = sum(len(ids) > 1 for ids in units.values())
    if dups.get('dataset_count') != exp_ds:
        issues.append(_issue('dup-dataset-count', '-', f'reported={dups.get("dataset_count")} indep={exp_ds}'))
    if dups.get('shared_payload_objects') != exp_sig:
        issues.append(_issue('dup-shared-payloads', '-', f'reported={dups.get("shared_payload_objects")} indep={exp_sig}'))
    if dups.get('shared_complete_unit_signatures') != exp_unit:
        issues.append(_issue('dup-shared-units', '-', f'reported={dups.get("shared_complete_unit_signatures")} indep={exp_unit}'))
    rep_pairs = {(p['id1'], p['id2']): (p['payload_objects'], p['complete_listed_units']) for p in dups.get('pairs') or ()}
    exp_pairs = {k: (c_sig[k], c_unit[k]) for k in (c_sig.keys() | c_unit.keys())}
    if rep_pairs != exp_pairs:
        issues.append(_issue('dup-pairs-mismatch', '-', f'reported={len(rep_pairs)} indep={len(exp_pairs)}'))
    return issues


def verify_text_recalc(rows, trees, by_ds, objects):
    """Independently re-read EEG JSON chains from audit-cache/texts to check SoftwareFilters and RecordingDuration."""
    issues = []
    json_cache = {}
    for did in sorted(rows):
        tree = trees.get(did)
        if tree is None:
            continue
        side_idx = _index_sidecars(tree, EEG_JSON_FILE)
        for r in by_ds.get(did, ()):
            p = r.get('recording_path')
            merged, ep = _merged_sidecar_from_index(side_idx, objects, p, json_cache)
            if ep:
                if (r.get('software_filters') or '') != 'not-declared':
                    issues.append(_issue('text-filter-gap-mismatch', f'{did}:{p}', r.get('software_filters')))
                continue
            exp_filt = _indep_filter_class(merged)
            if (r.get('software_filters') or '') != exp_filt:
                issues.append(_issue('text-filter-mismatch', f'{did}:{p}', f'tsv={r.get("software_filters")} indep={exp_filt}'))
            rd = merged.get('RecordingDuration')
            exp_s = parse_num(rd) if type(rd) in (int, float) else None
            got_s = parse_num(r.get('declared_seconds'))
            if (exp_s is None) != (got_s is None) or (exp_s is not None and abs(exp_s - got_s) > 1e-6):
                issues.append(_issue('text-duration-mismatch', f'{did}:{p}', f'tsv={got_s} indep={exp_s}'))
    return issues


def verify_global_groups(tsv_rows, datasets, pairing_assessed=True):
    issues = []
    live = [s for s in datasets if not s.get('tree_error')]
    n_main = sum(int(s.get('main') or 0) for s in live)
    pinned = PINNED_MAIN if pairing_assessed else PINNED_MAIN_LEGACY
    if n_main != len(tsv_rows):
        issues.append(_issue('global-main-tsv', '-', f'json_main={n_main} tsv={len(tsv_rows)}'))
    if n_main != pinned and all(not s.get('tree_error') for s in datasets):
        issues.append(_issue('global-main-pinned', '-', f'json_main={n_main} pinned={pinned}'))

    def add_maps(key, allowed, name):
        total = Counter()
        for s in live:
            total.update(counter_from_dict(s.get(key)))
        extra = set(total) - allowed
        if extra:
            issues.append(_issue(f'global-{name}-unexpected', '-', ','.join(sorted(extra))))
        if sum(total.values()) != n_main:
            issues.append(_issue(f'global-{name}-sum', '-',
                                 f'sum={sum(total.values())} main={n_main}'))
        return total

    add_maps('shapes', SHAPES, 'shapes')
    add_maps('channels', CHANNEL_STATES, 'channels')
    add_maps('pair_record', PAIR_STATES if pairing_assessed else {'not-assessed'}, 'pair')
    return issues


def verify_duplicates(proof, rows):
    issues = []
    dups = proof.get('duplicates') or {}
    catalog_ids = set(rows)
    for i, pair in enumerate(dups.get('pairs') or ()):
        loc = f'duplicates.pairs[{i}]'
        for k in ('id1', 'id2', 'payload_objects', 'complete_listed_units'):
            if k not in pair:
                issues.append(_issue('dup-pair-key', loc, k))
        if pair.get('id1') not in catalog_ids or pair.get('id2') not in catalog_ids:
            issues.append(_issue('dup-pair-unknown-id', loc,
                                 f'{pair.get("id1")}/{pair.get("id2")}'))
        if pair.get('id1') == pair.get('id2'):
            issues.append(_issue('dup-pair-self', loc, pair.get('id1')))
    return issues


# ---------------------------------------------------------------------------
# Self-test: a good miniature fixture plus bad cases that must be rejected
# ---------------------------------------------------------------------------

def _mini_catalog():
    rec = {'id': 'ds000001', 'tag': '1.0.0', 'name': 't', 'license': 'CC0',
           'dataset_type': None, 'main': 2, 'class': 'continuous-all'}
    rec2 = {'id': 'ds000002', 'tag': '2.0.0', 'name': 'u', 'license': 'CC0',
            'dataset_type': None, 'main': 1, 'class': 'continuous-all'}
    original = {
        'started_utc': '2026-01-01T00:00:00+00:00',
        'pages': [{'n': 2, 'count': PINNED_DATASETS, 'hasNextPage': False}],
        'records': [rec, rec2],
    }
    extra = {'base_started_utc': original['started_utc'], 'records': [], 'recovered': []}
    return original, extra, rec, rec2


def _tsv_text(rows):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter='\t', lineterminator='\n')
    w.writerow(TSV_FIELDS)
    for r in rows:
        w.writerow([r.get(k, '') for k in TSV_FIELDS])
    return buf.getvalue()


def _rec(**kw):
    base = {k: '' for k in TSV_FIELDS}
    base.update(
        id='ds000001', tag='1.0.0',
        recording_path='sub-01/eeg/sub-01_task-a_eeg.edf',
        shape='continuous', shape_gap='',
        channel_state='eeg-only-listed', additional_types='',
        aux_evidence_source='none', channel_flags='', channel_conflicts='',
        channel_gap='', eeg_json_paths='sub-01/eeg/sub-01_task-a_eeg.json',
        channels_tsv_path='sub-01/eeg/sub-01_task-a_channels.tsv',
        linked_physio_paths='', declared_seconds='10', sampling_hz='256',
        software_filters='not-declared', declared_derivative='',
        companions_gap='', listed_bytes='100',
    )
    base.update(kw)
    return base


def self_test():
    """Return 0 if bad fixtures are rejected and a good fixture passes."""
    failures = []

    def expect_fail(name, issues):
        if not issues:
            failures.append(f'{name}: expected rejection, got none')

    def expect_ok(name, issues):
        if issues:
            failures.append(f'{name}: {issues[0]}')

    original, extra, rec, rec2 = _mini_catalog()
    original['pages'] = [dict(n=2, count=2, hasNextPage=False)]
    # Call real verify_catalog() to confirm duplicate-id rejection
    bad = json.loads(json.dumps(original))
    bad['records'] = [rec, dict(rec)]
    expect_fail('duplicate-id', verify_catalog(bad, extra))

    # Call real is_main_file() / verify_record_keys() for scope boundaries
    expect_fail('derivatives-not-main',
                verify_record_keys([_rec(recording_path='derivatives/sub-01/eeg/sub-01_task-a_eeg.edf')],
                                   {'ds000001': rec}, {'ds000001': []})[0])
    expect_fail('hidden-appledouble-not-main',
                verify_record_keys([_rec(recording_path='sub-01/eeg/._sub-01_task-a_eeg.vhdr')],
                                   {'ds000001': rec}, {'ds000001': []})[0])
    expect_ok('raw-edf-is-main', [] if is_main_file('sub-01/eeg/sub-01_task-a_eeg.edf') else ['not-main'])
    expect_ok('bdf-is-main', [] if is_main_file('sub-01/ses-01/eeg/sub-01_ses-01_task-a_eeg.bdf') else ['not-main'])
    expect_ok('vhdr-is-main', [] if is_main_file('sub-01/eeg/sub-01_task-a_eeg.vhdr') else ['not-main'])
    expect_ok('set-is-main', [] if is_main_file('sub-01/eeg/sub-01_task-a_eeg.set') else ['not-main'])
    expect_fail('fif-not-main',
                [_issue('main-format', 'fif')] if not is_main_file('sub-01/eeg/sub-01_task-a_eeg.fif') else [])
    expect_fail('desc-not-main',
                [_issue('tsv-path-not-main', 'desc')] if not is_main_file('sub-01/eeg/sub-01_task-a_desc-preproc_eeg.edf') else [])
    expect_fail('sourcedata-not-main',
                [_issue('tsv-path-not-main', 'sourcedata')] if not is_main_file('sourcedata/sub-01/eeg/sub-01_task-a_eeg.edf') else [])

    # Call real verify_boundaries() for auditor blind spots #1 and #2
    expect_fail('conflict-with-empty-conflicts',
                verify_boundaries([_rec(channel_state='conflict', channel_conflicts='')])[0])
    expect_fail('aux-sidecar-with-ambiguous-json',
                verify_boundaries([_rec(channel_state='aux-present', additional_types='EOG',
                                        aux_evidence_source='sidecar-only',
                                        shape='?', shape_gap='same-level-ambiguous',
                                        eeg_json_paths='')])[0])

    # Auditor blind spot #3: func/ physio pretending to be eeg-linked-metadata + tampered bytes/duration
    bad_tree = {
        'id': 'ds000001', 'tag': '1.0.0', 'total_paths': 3, 'null_entries': 0,
        'files': [
            ['sub-01/eeg/sub-01_task-a_eeg.edf', 'SHA256E-s100--' + '1' * 64 + '.edf', 100, False],
            ['sub-01/eeg/sub-01_task-a_eeg.json', 'a' * 40, 20, False],
            ['sub-01/func/sub-01_task-a_physio.tsv.gz', 'b' * 40, 50, False],
        ],
    }
    bad_objs = {
        'a' * 40: {'key': 'a' * 40, 'ok': True, 'kind': 'eeg',
                   'text': json.dumps({'RecordingDuration': 10, 'SoftwareFilters': {'FilterDescription': {'Description': 'none'}}})},
    }
    bad_spec_phys = {
        'id': 'ds000001', 'tag': '1.0.0',
        'physio': [{'path': 'sub-01/func/sub-01_task-a_physio.tsv.gz',
                    'state': 'eeg-linked-metadata',
                    'candidates': ['sub-01/eeg/sub-01_task-a_eeg.edf']}],
    }
    expect_fail('func-physio-as-eeg-linked',
                verify_physio_full(bad_spec_phys, [_rec(linked_physio_paths='sub-01/func/sub-01_task-a_physio.tsv.gz')], bad_tree, bad_objs))
    expect_fail('tampered-bytes',
                verify_tree_bytes_and_duplicates({'ds000001': rec}, {'ds000001': bad_tree}, {'ds000001': [_rec(listed_bytes='123456789')]}, {'duplicates': {}}))
    expect_fail('tampered-duration',
                verify_text_recalc({'ds000001': rec}, {'ds000001': bad_tree}, {'ds000001': [_rec(declared_seconds='999999', software_filters='none-claimed')]}, bad_objs))
    expect_fail('nested-none-filter-as-listed',
                verify_text_recalc({'ds000001': rec}, {'ds000001': bad_tree}, {'ds000001': [_rec(software_filters='listed')]}, bad_objs))

    # Auditor blind spot #4: pure candidate containing eye_tracker/
    eye_tree = {
        'id': 'ds000001', 'tag': '1.0.0', 'total_paths': 2, 'null_entries': 0,
        'files': [
            ['sub-01/eeg/sub-01_task-a_eeg.edf', 'a' * 40, 100, False],
            ['sub-01/eye_tracker/sub-01_task-a_et.set', 'c' * 40, 50, False],
        ],
    }
    expect_fail('pure-candidate-with-eye-tracker',
                verify_pure_candidate_tree({'id': 'ds000001', 'eeg_only_metadata_candidate': True}, eye_tree))

    # Unix-epoch StartTime rejected inside verify_physio_full
    epoch_tree = {
        'id': 'ds000001', 'tag': '1.0.0', 'total_paths': 3, 'null_entries': 0,
        'files': [
            ['sub-01/eeg/sub-01_task-a_eeg.edf', 'a' * 40, 100, False],
            ['sub-01/eeg/sub-01_task-a_recording-GSR_physio.tsv.gz', 'b' * 40, 50, False],
            ['sub-01/eeg/sub-01_task-a_recording-GSR_physio.json', 'd' * 40, 50, False],
        ],
    }
    epoch_objs = {
        'd' * 40: {'key': 'd' * 40, 'ok': True, 'kind': 'physio',
                   'text': json.dumps({'StartTime': 1692513751, 'SamplingFrequency': 40, 'Columns': ['GSR']})},
    }
    expect_fail('unix-epoch-physio-as-linked',
                verify_physio_full(
                    {'id': 'ds000001', 'physio': [{'path': 'sub-01/eeg/sub-01_task-a_recording-GSR_physio.tsv.gz',
                                                   'state': 'eeg-linked-metadata',
                                                   'candidates': ['sub-01/eeg/sub-01_task-a_eeg.edf']}]},
                    [_rec(linked_physio_paths='sub-01/eeg/sub-01_task-a_recording-GSR_physio.tsv.gz')],
                    epoch_tree, epoch_objs))

    # MD5-annex duplicate detection
    md5_key = 'MD5E-s100--' + 'f' * 32 + '.edf'
    md5_t1 = {'files': [['sub-01/eeg/sub-01_task-a_eeg.edf', md5_key, 100, False]]}
    md5_t2 = {'files': [['sub-02/eeg/sub-02_task-a_eeg.edf', md5_key, 100, False]]}
    expect_fail('missed-md5-duplicate',
                verify_tree_bytes_and_duplicates(
                    {'ds000001': rec, 'ds000002': rec2},
                    {'ds000001': md5_t1, 'ds000002': md5_t2},
                    {'ds000001': [_rec()], 'ds000002': [_rec(id='ds000002', tag='2.0.0', recording_path='sub-02/eeg/sub-02_task-a_eeg.edf')]},
                    {'duplicates': {'dataset_count': 0, 'shared_payload_objects': 0, 'shared_complete_unit_signatures': 0, 'pairs': []}}))

    tree = dict(id='ds000001', tag='1.0.0', total_paths=4, null_entries=0, files=[
        ['sub-01/eeg/sub-01_task-a_eeg.edf', 'aa', 100, False],
        ['sub-01/eeg/sub-01_task-b_eeg.edf', 'bb', 100, False],
        ['sub-01/eeg/sub-01_task-a_eeg.json', 'cc', 10, False],
        ['derivatives/sub-01/eeg/sub-01_task-a_eeg.edf', 'dd', 100, False],
    ])
    got = mains_from_tree(tree)
    expect_ok('tree-skips-derivatives',
              [] if got == ['sub-01/eeg/sub-01_task-a_eeg.edf',
                            'sub-01/eeg/sub-01_task-b_eeg.edf'] else [repr(got)])

    good_rows = [
        _rec(),
        _rec(recording_path='sub-01/eeg/sub-01_task-b_eeg.edf',
             eeg_json_paths='sub-01/eeg/sub-01_task-b_eeg.json',
             channels_tsv_path='sub-01/eeg/sub-01_task-b_channels.tsv',
             listed_bytes='50'),
    ]
    b1, complete, unread = verify_boundaries(good_rows)
    expect_ok('good-boundaries', b1)

    bad_shape = [dict(good_rows[0], shape='continuous', shape_gap='object-not-read')]
    expect_fail('unread-shape-as-continuous', verify_boundaries(bad_shape)[0])

    bad_ch = [dict(good_rows[0], channel_state='eeg-only-listed',
                   channel_gap='object-not-read', channels_tsv_path='')]
    expect_fail('unread-channels-as-eeg-only', verify_boundaries(bad_ch)[0])
    no_shape = dict(good_rows[0], shape='?', shape_gap='shape-not-declared')
    expect_ok('readable-sidecar-without-shape-is-not-unread',
              ['misclassified'] if unread_for_eeg_only(no_shape) else [])
    missing_chain = dict(no_shape, shape_gap='object-not-readable')
    expect_fail('partial-readable-chain-does-not-clear-eeg-only',
                ['classified as unread'] if unread_for_eeg_only(missing_chain) else [])

    bad_missing = [dict(good_rows[0], channel_state='eeg-only-listed',
                        channel_flags='tsv-missing', channels_tsv_path='')]
    expect_fail('tsv-missing-as-none', verify_boundaries(bad_missing)[0])

    bad_filt = [dict(good_rows[0], shape='?', shape_gap='object-not-read',
                     eeg_json_paths='', software_filters='none-claimed',
                     channel_state='indeterminate', channels_tsv_path='',
                     channel_flags='tsv-missing')]
    expect_fail('unread-filter-as-none', verify_boundaries(bad_filt)[0])

    # group sum mismatch
    spec = dict(id='ds000001', tag='1.0.0', derivative=False, subjects=1, main=2,
                tree_n=4, null_entries=0, tree_checked_utc='t',
                formats={'edf': 2},
                shapes={'continuous': 1},  # should be 2
                channels={'eeg-only-listed': 2},
                pair_record={'no-link-established': 2},
                aux_evidence_sources={'none': 2},
                software_filters={'not-declared': 2},
                same_file_nonconflict=0,
                continuous_declared_s=20.0, continuous_duration_n=2,
                known_record_files_bytes=150, known_record_files_size_n=2,
                eeg_only_metadata_candidate=True)
    g_issues = []
    _sum_counter(spec['shapes'], SHAPES, 'ds000001', 'shapes', 2, g_issues)
    expect_fail('shapes-not-exclusive-sum', g_issues)

    # duration: epoched seconds must not enter continuous total
    epo = [_rec(shape='epoched', declared_seconds='99',
                recording_path='sub-01/eeg/sub-01_task-a_eeg.edf')]
    dur = 0.0
    n = 0
    for r in epo:
        sec = parse_num(r.get('declared_seconds'))
        if r.get('shape') == 'continuous' and sec is not None:
            dur += sec
            n += 1
    expect_ok('epoched-duration-excluded',
              [] if dur == 0 and n == 0 else [f'dur={dur}'])

    # bytes with companion gap excluded
    gap_row = _rec(companions_gap='brainvision-companion-not-listed', listed_bytes='')
    filled = _rec(companions_gap='brainvision-companion-not-listed', listed_bytes='9')
    expect_fail('bytes-and-gap', verify_boundaries([filled])[0])
    expect_ok('bytes-unknown-not-zero', verify_boundaries([gap_row])[0])

    # ledger: later success remediates
    folded = fold_ledger([
        {'key': 'k1', 'ok': False, 'kind': 'eeg', 'error': 'HTTP 500'},
        {'key': 'k1', 'ok': True, 'kind': 'eeg', 'text': '{}'},
        {'key': 'k2', 'ok': False, 'kind': 'eeg', 'error': 'HTTP 500'},
    ])
    ok, err = ledger_counts(folded)
    expect_ok('ledger-remediate-ok',
              [] if ok == Counter({'eeg': 1}) and err == Counter({'HTTP 500': 1})
              else [f'{dict(ok)} {dict(err)}'])
    proof_bad = {'metadata_ok': {'eeg': 0}, 'metadata_errors': {'HTTP 500': 2}}
    expect_fail('ledger-ignores-remediation', verify_ledger(folded, proof_bad))
    proof_good = {'metadata_ok': {'eeg': 1}, 'metadata_errors': {'HTTP 500': 1}}
    expect_ok('ledger-reports-remediation', verify_ledger(folded, proof_good))

    # Call real verify_record_keys() for TSV duplicate key
    expect_fail('tsv-dup-key',
                verify_record_keys([_rec(), _rec()], {'ds000001': rec}, {'ds000001': ['sub-01/eeg/sub-01_task-a_eeg.edf']})[0])

    # good vs extra-channel membership
    aux_row = _rec(channel_state='aux-present', additional_types='EOG',
                   aux_evidence_source='typed-channel-table',
                   channel_flags='tsv-aux-present')
    expect_ok('aux-present-positive', verify_boundaries([aux_row])[0])
    expect_fail('aux-present-without-types',
                verify_boundaries([_rec(channel_state='aux-present',
                                        additional_types='')])[0])

    pair_both = pair_bucket(_rec(aux_evidence_source='sidecar-only',
                                 linked_physio_paths='sub-01/eeg/x_physio.tsv.gz'))
    expect_ok('pair-both', [] if pair_both == 'both' else [pair_both])
    expect_ok('pair-none-unestablished',
              [] if pair_bucket(_rec()) == 'no-link-established' else ['not-none'])

    if failures:
        print('self-test FAILED:')
        for line in failures:
            print('  ', line)
        return 1
    print('self-test: bad fixtures rejected; good fixtures passed '
          f'(complete/unread distinction and later-success ledger remediation).')
    return 0


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def outputs_ready(proof_path, tsv_path):
    return proof_path.exists() and tsv_path.exists()


def run_full(partial=False):
    proof_path = PROOF.with_name('阶段调研证据_待配对.json') if partial else PROOF
    tsv_path = TSV.with_name('OpenNeuro_EEG_逐记录证据_待配对.tsv.gz') if partial else TSV
    issues = []
    original, extra = load_catalog()
    issues.extend(verify_catalog(original, extra))
    rows, frozen = merge_catalog(original, extra)
    print(f'catalog: {len(rows)} unique id@tag (pinned {PINNED_DATASETS})', flush=True)

    if not outputs_ready(proof_path, tsv_path):
        missing = [p.name for p in (proof_path, tsv_path) if not p.exists()]
        print('WAITING: analyzer outputs not written yet: ' + ', '.join(missing))
        print('Do not start audit_inventory from this verifier. After those files exist, run:')
        print(r'  python -B data-inventory\openneuro-eeg\verify_full_audit.py')
        if issues:
            print('Catalog issues found while waiting:')
            for line in issues:
                print('  ', line)
            return 1
        return 2

    mains, trees, tree_issues = load_tree_mains(rows, allow_hidden=partial)
    issues.extend(tree_issues)
    pinned = PINNED_MAIN_LEGACY if partial else PINNED_MAIN
    print(f'trees: independent main files={sum(len(v) for v in mains.values())} '
          f'(pinned {pinned})', flush=True)

    proof = load_json(proof_path)
    issues.extend(verify_proof_contract(proof))
    if proof.get('pairing_assessed') is not (not partial):
        issues.append(_issue('pair-assessed-scope',proof_path.name))
    if frozen and proof.get('frozen_utc') != frozen:
        issues.append(_issue('frozen-utc', proof_path.name,
                             f'{proof.get("frozen_utc")} != {frozen}'))

    fields, tsv_rows = load_tsv(tsv_path)
    issues.extend(verify_tsv_header(fields))
    key_issues, by_ds = verify_record_keys(tsv_rows, rows, mains, allow_hidden=partial)
    issues.extend(key_issues)
    b_issues, complete_n, unread_n = verify_boundaries(tsv_rows)
    issues.extend(b_issues)
    print(f'tsv: {len(tsv_rows)} rows; complete-metadata≈{complete_n}; '
          f'unread-or-unknown≈{unread_n}', flush=True)

    objects = fold_ledger(iter_shards())
    issues.extend(verify_ledger(objects, proof))
    ok, err = ledger_counts(objects)
    print(f'ledger: unique={len(objects)} ok={sum(ok.values())} fail={sum(err.values())} '
          f'(later success remediates same key)', flush=True)

    datasets = proof.get('datasets') or []
    by_spec = {s.get('id'): s for s in datasets}
    for did, row in sorted(rows.items()):
        spec = by_spec.get(did)
        if spec is None:
            issues.append(_issue('proof-missing-dataset', did))
            continue
        issues.extend(verify_dataset_groups(spec, by_ds.get(did, []),
                                            mains.get(did, []), trees.get(did), row, not partial))
        if not partial:
            issues.extend(verify_physio_full(spec, by_ds.get(did, []), trees.get(did), objects))
            issues.extend(verify_pure_candidate_tree(spec, trees.get(did)))
    issues.extend(verify_global_groups(tsv_rows, datasets, not partial))
    issues.extend(verify_duplicates(proof, rows))
    if not partial:
        issues.extend(verify_tree_bytes_and_duplicates(rows, trees, by_ds, proof))
        issues.extend(verify_text_recalc(rows, trees, by_ds, objects))

    if issues:
        print(f'FAIL: {len(issues)} check(s)')
        for line in issues[:200]:
            print('  ', line)
        if len(issues) > 200:
            print(f'  ... {len(issues) - 200} more')
        return 1
    print('PASS: catalog, independent tree mains, TSV keys/paths, exclusive groups, '
          'boundaries (missing≠none), ledger, duration/bytes'
          + (', physio pairing/timing, MD5+SHA256 duplicates, pure candidates, text filters/durations.' if not partial else '.'))
    print('Scope:', 'interim; all links unassessed (not negatives)' if partial else 'full with metadata pairing')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true',
                    help='synthetic fixtures only; must reject at least one bad case')
    ap.add_argument('--record-metadata-only', action='store_true', help='verify interim output with unassessed links')
    args = ap.parse_args(argv)
    st = self_test()
    if args.self_test:
        return st
    if st != 0:
        print('refusing full verify because self-test failed')
        return st
    return run_full(args.record_metadata_only)


if __name__ == '__main__':
    sys.exit(main())
