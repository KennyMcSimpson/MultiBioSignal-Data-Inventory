"""Analyze the pinned OpenNeuro EEG metadata cached by audit_fetch.py; no networking."""
from collections import Counter, defaultdict
import argparse
import csv
from functools import lru_cache
import gzip
from itertools import combinations
import json
import math
from pathlib import Path, PurePosixPath
import re
from tempfile import TemporaryDirectory

from audit_channels import audit_channels
from audit_fetch import CACHE, ROOT, canonical_id, catalog, meta_kind, read_shards, read_tree
import scan

RAW = re.compile(r'^sub-[^/]+/(?:ses-[^/]+/)?([^/]+)/[^/]+$')
PHYS = re.compile(r'_physio\.(?:tsv\.gz|tsv)$', re.I)
PHYS_JSON = re.compile(r'(?:^|_)physio\.json$', re.I)
STIM = re.compile(r'_stim\.tsv(?:\.gz)?$', re.I)
HIDDEN = re.compile(r'(?:^|/)\.[^/]+')
MD5_ANNEX = re.compile(r'MD5E?-s(\d+)--([0-9a-f]{32})(?:\..+)?')
MRI = {'anat', 'func', 'func-complex', 'dwi', 'fmap', 'perf'}
OTHER = {
    'meg': r'_meg\.(?:fif|ds|con|sqd|pdf|raw)$',
    'ieeg': r'_ieeg\.(?:edf|bdf|vhdr|set|mefd|nwb|trc)$',
    'nirs': r'_(?:nirs|fnirs)\.(?:snirf|mat|nirs)$',
    'motion': r'(?:_(?:motion|tracksys)\.(?:tsv(?:\.gz)?|c3d)|_mov\.edf|_position\.tsv(?:\.gz)?)$',
    'ecg': r'_ecg\.(?:edf|bdf|vhdr|set|tsv(?:\.gz)?)$',
    'beh': r'_beh\.(?:tsv(?:\.gz)?|csv|mat)$',
    'pet': r'_pet\.nii(?:\.gz)?$',
    'emg': r'_emg\.(?:edf|bdf|vhdr|set|tsv\.gz)$',
    'eyetrack': r'\.(?:set|edf|tsv(?:\.gz)?)$',
    'biopac': r'\.svd$',
    'video': r'\.(?:mp4|avi)$',
    'micr': r'\.(?:tif|tiff|png|jpg|jpeg)$',
}
OTHER = {k: re.compile(v, re.I) for k, v in OTHER.items()}
OTHER_DIR_MAP = {
    'fnirs': 'nirs',
    'mov': 'motion',
    'pos': 'motion',
    'eye_tracker': 'eyetrack',
    'eye': 'eyetrack',
    'et': 'eyetrack',
    'eyetrack': 'eyetrack',
    'pupil': 'eyetrack',
}
_NON_SIGNAL_EYETRACK = re.compile(r'_(?:channels|events|electrodes|coordsystem|scans)\.tsv(?:\.gz)?$', re.I)
NN = re.compile(r'\b(?:mice|mouse model|rodents?|rats?|wistar|sprague|macaques?|porcine|zebrafish|canine)\b', re.I)
SYN = re.compile(r'\b(?:phantom|synthetic EEG|simulated (?:EEG|signals?|data))\b', re.I)
PROC = re.compile(r'\b(?:preprocessed|pre-processed|re-?referenced|down[- ]?sampled|re[- ]?sampled|artifact removal|artefact removal|cleaned EEG)\b', re.I)
TIMING = re.compile(r'\b(?:simultaneous(?:ly)?|synchroni[sz]\w*|co-record\w*|time[- ]align\w*)\b', re.I)
IGNORE_DOC = re.compile(r'^\s*(?:\[\^|citation|references|https?://)', re.I)


class Meta:
    def __init__(self):
        self.objects = {}
        for item in read_shards():
            if item['ok'] or not self.objects.get(item['key'], {}).get('ok'):
                self.objects[item['key']] = item

    def get(self, entry):
        return self.objects.get(canonical_id(entry[1]), None)

    @lru_cache(maxsize=16384)
    def decode(self, key):
        item = self.objects.get(key)
        if not item or not item.get('ok'):
            return None
        try:
            data = json.loads(item['text'], parse_constant=lambda _: None)
            return data if isinstance(data, dict) else None
        except ValueError:
            return None


def index_side(files):
    out = defaultdict(list)
    for p, obj, size, isdir in files:
        if not isdir and not HIDDEN.search(p) and (kind := meta_kind(p)) in ('eeg', 'channels', 'physio'):
            out[kind, str(PurePosixPath(p).parent)].append((scan.entities(p), (p, obj, size)))
    return out


def lookup(index, p, kind):
    entities = scan.entities(p)
    result = []
    for parent in reversed(PurePosixPath(p).parents):
        level = [entry for ent, entry in index.get((kind, str(parent)), ())
                 if all(entities.get(k) == v for k, v in ent.items())]
        if len(level) > 1:
            return [], 'same-level-ambiguous'
        result.extend(level)
    if kind == 'channels':
        result = result[-1:]
    return result, None if result else 'not-listed'


def merge_metadata(meta, chain, ep):
    if ep:
        return {}, [], ep
    result = {}
    evidence = []
    for entry in chain:
        item = meta.get(entry)
        if not item:
            return {}, evidence, 'object-not-read'
        if not item.get('ok'):
            return {}, evidence, 'object-not-readable'
        value = meta.decode(canonical_id(entry[1]))
        if value is None:
            return {}, evidence, 'invalid-json'
        result.update(value)
        evidence.append(entry[0])
    return result, evidence, None


def classify_shape(info, gap):
    if gap:
        return '?', gap
    value = info.get('RecordingType')
    if value not in scan.TYPES:
        return '?', 'shape-invalid' if value not in (None, '', 'n/a') else 'shape-not-declared'
    if value != 'epoched' and info.get('EpochLength') not in (None, '', 'n/a'):
        return '?', 'shape-epochlength-conflict'
    return value, ''


def num(value):
    return value if type(value) in (float, int) and math.isfinite(value) and value > 0 else None


def canonical_sig(key):
    if not isinstance(key, str):
        return None
    if (m := MD5_ANNEX.fullmatch(key)):
        return 'md5:' + m.group(2)
    return canonical_id(key)


def classify_other(p, isdir):
    m = RAW.fullmatch(p) if not HIDDEN.search(p) else None
    if not m:
        return None
    raw_dir = m[1].lower()
    if raw_dir in MRI and not isdir and p.lower().endswith(('.nii', '.nii.gz')):
        return 'mri'
    if raw_dir == 'beh' and not isdir and p.lower().endswith('_video.mp4'):
        return 'video'
    typ = OTHER_DIR_MAP.get(raw_dir, raw_dir)
    if typ in OTHER and OTHER[typ].search(p) and (not isdir or p.lower().endswith('.ds')):
        if typ == 'motion' and '_tracksys.' in p:
            return None
        if typ == 'eyetrack' and _NON_SIGNAL_EYETRACK.search(p):
            return None
        return typ
    return None


def document_signals(name, docs):
    flags = set()
    clues = defaultdict(list)
    for label, regex in [('species-review', NN), ('synthetic-review', SYN), ('processing-review', PROC), ('timing-review', TIMING)]:
        for source, s in [('title', name), *docs]:
            if any(regex.search(line) for line in s.splitlines() if not IGNORE_DOC.search(line)):
                flags.add(label)
                clues[label].append(source)
    return sorted(flags), dict(clues)


def file_parts(path, payload):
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
    signature = canonical_sig(data[0]) if data and isinstance(data[0], str) else None
    if signature and not (
        signature.startswith(('sha256:', 'md5:'))
        or re.fullmatch(r'[0-9a-f]{40,64}', signature)
    ):
        signature = None
    ids = [main[0], *(payload[p][0] for p in companions)]
    canon_ids = [canonical_sig(k) for k in ids]
    composite = tuple(canon_ids) if signature and not gap and all(canon_ids) else None
    sizes = [main[1], *(payload[p][1] for p in companions)]
    size = sum(sizes) if all(type(n) is int and n > 0 for n in sizes) and not gap else None
    return signature, composite, gap, size


def _filter_leaves(value):
    if isinstance(value, dict):
        if not value:
            return []
        leaves = []
        for sub in value.values():
            leaves.extend(_filter_leaves(sub))
        return leaves
    if isinstance(value, list):
        leaves = []
        for sub in value:
            leaves.extend(_filter_leaves(sub))
        return leaves
    return [value]


_FILTER_NOT_DECLARED = frozenset({'', 'n/a', 'na', 'unknown'})
_FILTER_NONE = frozenset({'none', 'no', 'no filters', 'no filter', 'not applied'})


def signal_filter(info):
    v = info.get('SoftwareFilters')
    if v is None:
        return 'not-declared'
    if isinstance(v, (dict, list)):
        leaves = _filter_leaves(v)
        if not leaves:
            return 'not-declared'
        normed = [
            x.strip().casefold() if isinstance(x, str) else None
            for x in leaves
        ]
        if all(x in _FILTER_NOT_DECLARED for x in normed):
            return 'not-declared'
        if all(x in _FILTER_NONE for x in normed):
            return 'none-claimed'
        if all(x in (_FILTER_NOT_DECLARED | _FILTER_NONE) for x in normed):
            return 'none-claimed'
        return 'listed'
    if isinstance(v, str):
        s = v.strip().casefold()
        if s in _FILTER_NONE:
            return 'none-claimed'
        if s not in _FILTER_NOT_DECLARED:
            return 'listed'
    return 'not-declared'


def _has_physio_json_in_tree(files, physio_path):
    ent = scan.entities(physio_path)
    parents = list(reversed(PurePosixPath(physio_path).parents))
    parent_strs = {str(x) for x in parents}
    for p, _obj, _size, isdir in files:
        if isdir or HIDDEN.search(p) or not PHYS_JSON.search(PurePosixPath(p).name):
            continue
        par = str(PurePosixPath(p).parent)
        if par not in parent_strs:
            continue
        pent = scan.entities(p)
        if all(ent.get(k) == v for k, v in pent.items()):
            return True
    return False


def snapshot_result(row, tree, meta, output, signatures, full_units, assessor):
    did, tag = row['id'], row['tag']
    files = tree['files']
    payload = {p: (key, size) for p, key, size, isdir in files if not isdir}
    hidden_main = sorted(p for p in payload if scan.PRIMARY.search(p) and scan.raw_path(p) and HIDDEN.search(p))
    main = [p for p in payload if scan.PRIMARY.search(p) and scan.raw_path(p) and not HIDDEN.search(p)]
    if len(main) + len(hidden_main) != row['main']:
        raise ValueError(f'EEG main-file scope drift at {did}: {row["main"]} -> {len(main)}+{len(hidden_main)}')
    deriv = str(row.get('dataset_type')).casefold() == 'derivative'
    index = index_side(files)
    choose_types = defaultdict(list)
    physio = []
    docs = []
    found_physio_json = Counter()
    text_paths, read_text_paths = Counter(), Counter()
    phys_proofs = {}
    for p, obj, size, isdir in files:
        kind = meta_kind(p) if not isdir else None
        if kind and kind != 'scans':
            text_paths[kind] += 1
            if (meta.get((p, obj, size)) or {}).get('ok'):
                read_text_paths[kind] += 1
        t = classify_other(p, isdir)
        if t:
            choose_types[t].append(p)
        if not isdir and RAW.fullmatch(p) and PHYS.search(p) and not HIDDEN.search(p):
            val, sources, ep = merge_metadata(meta, *lookup(index, p, 'physio'))
            if ep == 'not-listed' and _has_physio_json_in_tree(files, p):
                ep = 'outside-fetch-allowlist'
            found_physio_json[ep or 'valid-json'] += 1
            phys_proofs[p] = sources
            physio.append(dict(path=p, meta=val or None))
        if kind == 'docs':
            ref = meta.get((p, obj, size))
            if ref and ref.get('ok'):
                docs.append((p, ref['text']))
    if assessor is None:
        pairing = {'physio':[dict(path=p['path'],state='not-assessed',candidates=[],
                                  reason='pairing stage not run') for p in physio], 'cohort':{}}
    else:
        pairing = assessor(main, physio, [(name, p) for name, ps in choose_types.items() for p in ps])
    paired = defaultdict(list)
    for p in pairing['physio']:
        p['sidecars'] = phys_proofs[p['path']]
        if p['state'] == 'eeg-linked-metadata':
            assert len(p['candidates']) == 1
            paired[p['candidates'][0]].append(p['path'])
    looking = Counter()
    channels, shapes, cross, aux = Counter(), Counter(), Counter(), Counter()
    aux_sources = Counter()
    channel_by_shape, cross_by_shape = defaultdict(Counter), defaultdict(Counter)
    aux_type_by_shape = defaultdict(lambda: defaultdict(Counter))
    state_flags = Counter()
    conflict_categories = Counter()
    shape_gap, ch_gap, flags = Counter(), Counter(), Counter()
    intra_sigs = Counter()
    rates, samples = set(), []
    subjects = {p.split('/')[0] for p in main}
    sessions = {tuple(p.split('/')[:2]) for p in main if p.split('/')[1].startswith('ses-')}
    named_run_paths = sum('run' in scan.entities(p) for p in main)
    duration_s = 0.0
    duration_n = size_n = size_b = 0
    record_meta_ok = Counter()
    for p in main:
        eeg_info, eeg_proof, eeg_gap = merge_metadata(meta, *lookup(index, p, 'eeg'))
        shape, why_shape = classify_shape(eeg_info, eeg_gap)
        shapes[shape] += 1
        if why_shape:
            shape_gap[why_shape] += 1
        if not eeg_gap:
            record_meta_ok['EEG JSON'] += 1
        ch_chain, why_ch = lookup(index, p, 'channels')
        ch_text = None
        ch_source = ''
        ch_encoding = None
        if ch_chain:
            ch_source = ch_chain[0][0]
            obj = meta.get(ch_chain[0])
            if obj and obj.get('ok'):
                ch_text = obj['text']
                ch_encoding = obj.get('encoding')
                record_meta_ok['channels.tsv'] += 1
            else:
                why_ch = 'object-not-readable' if obj else 'object-not-read'
        if why_ch:
            ch_gap[why_ch] += 1
        decision = audit_channels(eeg_info, ch_text)
        state = decision['state']
        if not ch_text and state == 'eeg-only-listed':
            raise ValueError('channel classifier treated missing TSV as EEG-only')
        if state == 'eeg-only-listed' and (eeg_gap not in (None, 'not-listed') or why_ch):
            state = 'indeterminate'
        proofs = decision['types']
        channels[state] += 1
        aux.update(proofs)
        linkage = 'none'
        if state == 'conflict':
            linkage = 'conflict'
        elif state == 'aux-present':
            reported = decision.get('tsv', {}).get('type_counts', {})
            linkage = 'typed-channel-table' if any(reported.get(t, 0) for t in proofs) else 'sidecar-only'
        aux_sources[linkage] += 1
        channel_by_shape[shape][state] += 1
        if proofs:
            declared_types = decision['tsv']['type_counts']
            for code in proofs:
                layer = ('conflict' if state == 'conflict' else
                         'typed-channel-table' if declared_types.get(code, 0) else 'sidecar-only')
                aux_type_by_shape[shape][code][layer] += 1
        tsv_flags = list(decision['flags'])
        if ch_encoding == 'cp1252':
            tsv_flags.append('tsv-legacy-encoding')
        state_flags.update(tsv_flags)
        if state == 'conflict':
            c_list = decision.get('conflicts', [])
            if c_list and all(c.startswith('count-mismatch:EEG ') for c in c_list):
                conflict_categories['eeg-count-only'] += 1
            elif any(any(c.startswith(pfx) for pfx in (
                'count-mismatch:EOG ', 'count-mismatch:ECG ', 'count-mismatch:EMG ',
                'count-mismatch:GSR ', 'count-mismatch:PPG ',
                'json-positive-tsv-zero:', 'json-zero-tsv-positive:',
            )) for c in c_list):
                conflict_categories['aux-count-involved'] += 1
            else:
                conflict_categories['other'] += 1
        linked = paired.get(p, [])
        if assessor is None:
            cross_state = 'not-assessed'
        elif linkage in ('typed-channel-table', 'sidecar-only') and linked:
            cross_state = 'both'
        elif linkage in ('typed-channel-table', 'sidecar-only'):
            cross_state = 'same-file-only'
        elif linked:
            cross_state = 'separate-linked-only'
        else:
            cross_state = 'no-link-established'
        cross[cross_state] += 1
        cross_by_shape[shape][cross_state] += 1
        sig, full_sig, missing, size = file_parts(p, payload)
        if sig and not deriv:
            signatures[sig][did] += 1
            intra_sigs[sig] += 1
        if full_sig and not deriv:
            full_units[full_sig][did] += 1
        if missing:
            flags[missing] += 1
        if size is not None:
            size_b += size
            size_n += 1
        period, rate = num(eeg_info.get('RecordingDuration')), num(eeg_info.get('SamplingFrequency'))
        if shape == 'continuous' and period is not None and not deriv:
            duration_s += period
            duration_n += 1
        if rate:
            rates.add(rate)
        sw = signal_filter(eeg_info)
        looking[sw] += 1
        evidence = (shape, state, bool(linked))
        if len(samples) < 12 and evidence not in {(v[0], v[1], v[2]) for v in samples}:
            samples.append([*evidence, p, eeg_proof[-1] if eeg_proof else '', ch_source, proofs])
        output.writerow((did, tag, p, shape, why_shape, state, ','.join(proofs), linkage,
                         ';'.join(tsv_flags), ';'.join(decision.get('conflicts', [])),
                         why_ch or '', ';'.join(eeg_proof), ch_source, ';'.join(linked),
                         period if period is not None else '', rate if rate is not None else '',
                         sw, 'yes' if deriv else '', missing, size if size is not None else ''))
    assert sum(channels.values()) == sum(shapes.values()) == sum(cross.values()) == len(main)
    name = row.get('name') or ''
    doc_flags, docs_proof = document_signals(name, docs)
    tagset = set(row.get('modalities') or [])
    actual_other = set(choose_types) - {'beh'}
    # Data-types are derived only from recognized file extensions/suffixes, never from metadata names.
    pure_candidates = (bool(main) and not deriv and not actual_other and not physio
                       and 'eeg' in tagset and not (tagset - {'eeg','beh','events','channels','electrodes'})
                       and channels.get('eeg-only-listed') == len(main)
                       and not (row.get('extra_main') or row.get('outside_main')))
    return {
        'id':did, 'tag':tag, 'name':name, 'license':row.get('license'), 'derivative':deriv,
        'scope_tags': sorted(tagset), 'subjects':len(subjects), 'main':len(main), 'tree_n':tree['total_paths'],
        'explicit_subject_sessions':len(sessions), 'paths_with_run_entity':named_run_paths,
        'catalog_subjects':row.get('index_subjects'),
        'null_entries':tree['null_entries'], 'tree_checked_utc':tree['checked_utc'],
        'formats':dict(Counter(p.rsplit('.',1)[1].lower() for p in main)),
        'side_coverage':dict(record_meta_ok), 'shapes':dict(shapes), 'shape_gaps':dict(shape_gap),
        'channels':dict(channels), 'channel_gaps':dict(ch_gap), 'aux_types':dict(aux), 'pair_record':dict(cross),
        'channels_by_shape':{shape:dict(c) for shape,c in channel_by_shape.items()},
        'pair_by_shape':{shape:dict(c) for shape,c in cross_by_shape.items()},
        'aux_type_by_shape':{shape:{code:dict(c) for code,c in d.items()}
                             for shape,d in aux_type_by_shape.items()},
        'aux_evidence_sources':dict(aux_sources), 'channel_flags':dict(state_flags),
        'channel_conflict_categories':dict(conflict_categories),
        'same_file_nonconflict':sum(channels.get(k,0) for k in ('aux-present',)),
        'hidden_excluded_main':hidden_main,
        'intra_duplicate_groups':sum(n > 1 for n in intra_sigs.values()),
        'intra_duplicate_extra_files':sum(n - 1 for n in intra_sigs.values() if n > 1),
        'physio':pairing['physio'], 'physio_json_coverage':dict(found_physio_json),
        'other':pairing['cohort'], 'other_file_counts':{name:len(ps) for name, ps in choose_types.items()},
        'software_filters':dict(looking), 'docs_n':len(docs), 'document_flags':doc_flags,
        'docs_read_paths':[p for p,_ in docs],
        'metadata_paths':dict(text_paths), 'metadata_paths_read':dict(read_text_paths),
        'stim_table_paths':sum(not d and bool(RAW.fullmatch(p) and STIM.search(p) and not HIDDEN.search(p))
                               for p, _, _, d in files),
        'doc_proof_paths':docs_proof, 'paths_outside_raw':row.get('outside_main', 0),
        'nonstandard_eeg':row.get('extra_main',0), 'structural_flags':dict(flags),
        'rates_hz':sorted(rates), 'continuous_declared_s':round(duration_s,4), 'continuous_duration_n':duration_n,
        'known_record_files_bytes':size_b, 'known_record_files_size_n':size_n,
        'eeg_only_metadata_candidate':pure_candidates, 'shape_examples':samples,
    }


def cross_duplicates(signatures, full_units, datasets=None):
    signals, units = Counter(), Counter()
    comp_datasets = set()
    for src, dest in [(signatures, signals), (full_units, units)]:
        for ids in src.values():
            if len(ids) > 1:
                comp_datasets.update(ids)
                dest.update(combinations(sorted(ids), 2))
    all_pairs = signals.keys() | units.keys()
    pairs = [{'id1':a, 'id2':b, 'payload_objects':signals[a,b], 'complete_listed_units':units[a,b]}
             for a,b in sorted(all_pairs, key=lambda t:(-signals[t],-units[t],t))]
    intra_ds = [
        {'id': r['id'], 'tag': r['tag'], 'groups': r['intra_duplicate_groups'],
         'extra_files': r['intra_duplicate_extra_files']}
        for r in (datasets or ()) if r.get('intra_duplicate_groups', 0) > 0
    ]
    return {'dataset_count':len(comp_datasets),
            'shared_payload_objects':sum(len(ids) > 1 for ids in signatures.values()),
            'shared_complete_unit_signatures':sum(len(ids) > 1 for ids in full_units.values()),
            'pairs':pairs,
            'intra_dataset': {
                'dataset_count': len(intra_ds),
                'duplicate_groups': sum(x['groups'] for x in intra_ds),
                'extra_files': sum(x['extra_files'] for x in intra_ds),
                'datasets': sorted(intra_ds, key=lambda x: (-x['groups'], x['id'])),
            }}


def self_test():
    path = 'sub-A/eeg/sub-A_task-rest_eeg.edf'
    f = lambda name: (name, name, 0, False)
    i = index_side([f('task-rest_eeg.json'), f('task-other_eeg.json'), f(path[:-3]+'json'),
                    f('sub-A/eeg/sub-A_task-rest_channels.tsv'), f('task-rest_channels.tsv')])
    assert [e[0] for e in lookup(i,path,'eeg')[0]] == ['task-rest_eeg.json',path[:-3]+'json']
    assert [e[0] for e in lookup(i,path,'channels')[0]] == ['sub-A/eeg/sub-A_task-rest_channels.tsv']
    x = index_side([f('eeg.json'), f('task-rest_eeg.json')])
    assert lookup(x,path,'eeg')[1] == 'same-level-ambiguous'
    hidden = 'sub-A/eeg/._sub-A_task-rest_eeg.json'
    h = index_side([f(path[:-3]+'json'), f(hidden)])
    assert [e[0] for e in lookup(h,path,'eeg')[0]] == [path[:-3]+'json']
    assert classify_shape({'RecordingType':'continuous','EpochLength':4},None)[1] == 'shape-epochlength-conflict'
    assert classify_shape({'RecordingType':'epoched'},None)[0] == 'epoched'
    assert classify_shape({},'not-listed')[0] == '?'
    assert classify_other('sub-A/ses-01/func/sub-A_ses-01_task-rest_bold.nii.gz',False) == 'mri'
    assert classify_other('sub-A/eeg/sub-A_task-rest_events.tsv',False) is None
    assert classify_other('sub-A/func/sub-A_task-rest_physio.tsv.gz',False) is None
    assert classify_other('sub-A/eye_tracker/sub-A_task-x_et.set',False) == 'eyetrack'
    assert classify_other('sub-A/et/sub-A_eyetracking.tsv',False) == 'eyetrack'
    assert classify_other('sub-A/pupil/sub-A_pupil.tsv',False) == 'eyetrack'
    assert classify_other('sub-A/ecg/sub-A_ecg.set',False) == 'ecg'
    assert classify_other('sub-A/ecg/sub-A_recording-ecg_physio.tsv',False) is None
    assert classify_other('sub-A/fnirs/sub-A_nirs.mat',False) == 'nirs'
    assert classify_other('sub-A/ieeg/sub-A_ieeg.TRC',False) == 'ieeg'
    assert classify_other('sub-A/mov/sub-A_mov.edf',False) == 'motion'
    assert classify_other('sub-A/func-complex/sub-A_bold.nii.gz',False) == 'mri'
    assert classify_other('sub-A/biopac/sub-A.svd',False) == 'biopac'
    assert classify_other('sub-A/video/sub-A.mp4',False) == 'video'
    assert classify_other('sub-A/beh/sub-A_video.mp4',False) == 'video'
    assert classify_other('sub-A/headmodel/sub-A.mat',False) is None
    assert canonical_sig('MD5E-s100--' + 'a' * 32 + '.set') == 'md5:' + 'a' * 32
    assert signal_filter({'SoftwareFilters': {'FilterDescription': {'Description': 'none'}}}) == 'none-claimed'
    assert signal_filter({'SoftwareFilters': {'FilterDescription': {'Description': 'n/a'}}}) == 'not-declared'
    assert signal_filter({'SoftwareFilters': {'FilterDescription': {'Description': 'NA'}}}) == 'not-declared'
    assert signal_filter({'SoftwareFilters': {}}) == 'not-declared'
    assert signal_filter({'SoftwareFilters': {'Highpass': {'cutoff': 0.5}}}) == 'listed'
    assert file_parts(path, {path:('a'*40,10)}) == ('a'*40, ('a'*40,), '', 10)
    assert file_parts(path, {path:('MD5E-s10--' + 'b'*32 + '.edf',10)}) == ('md5:'+'b'*32, ('md5:'+'b'*32,), '', 10)
    assert file_parts(path[:-3]+'vhdr', {path[:-3]+'vhdr':('a'*40,10)})[-2] == 'brainvision-companion-not-listed'
    print('self-test: inheritance, unrelated task, same-level conflict, shape, other modalities, MD5-annex, SoftwareFilters, BrainVision companion')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--preview', nargs='+')
    ap.add_argument('--record-metadata-only', action='store_true', help='write interim evidence; all pairing unassessed')
    args = ap.parse_args()
    self_test()
    if args.self_test:
        return
    assessor = None
    if not args.record_metadata_only:
        from audit_pairing import assess_pairing
        assessor = assess_pairing
    rows, frozen = catalog()
    if args.preview:
        rows = {k:rows[k] for k in args.preview}
    index = Meta()
    print('Verified metadata objects:', sum(x['ok'] for x in index.objects.values()),
          'read failed:', sum(not x['ok'] for x in index.objects.values()), flush=True)
    specimens = []
    signatures, full_units = defaultdict(Counter), defaultdict(Counter)
    facts = ('id tag recording_path shape shape_gap channel_state additional_types aux_evidence_source '
             'channel_flags channel_conflicts channel_gap eeg_json_paths channels_tsv_path linked_physio_paths '
             'declared_seconds sampling_hz software_filters declared_derivative companions_gap listed_bytes').split()
    if args.preview:
        sink = csv.writer(__import__('io').StringIO(), delimiter='\t')
        for did, r in rows.items():
            tree = read_tree(CACHE / 'trees' / (did + '.json.gz'))
            result = snapshot_result(r, tree, index, sink, signatures, full_units, assessor)
            result['physio'] = result['physio'][:8]
            print(json.dumps(result, ensure_ascii=True))
        return
    label = '_待配对' if assessor is None else ''
    proof = ROOT / ('阶段调研证据_待配对.json' if label else '完整调研证据.json')
    output = ROOT / f'OpenNeuro_EEG_逐记录证据{label}.tsv.gz'
    if proof.exists() or output.exists():
        raise FileExistsError('Audit output exists; refusing to overwrite')
    with TemporaryDirectory(prefix='analyze-', dir=CACHE) as temp:
        tmpdir = Path(temp)
        stage_out, stage_proof = tmpdir / output.name, tmpdir / proof.name
        with gzip.open(stage_out, 'wt', encoding='utf-8', newline='') as f:
            sink = csv.writer(f, delimiter='\t', lineterminator='\n')
            sink.writerow(facts)
            for did, r in sorted(rows.items()):
                tree = read_tree(CACHE / 'trees' / (did + '.json.gz'))
                if (tree['id'], tree['tag']) != (did, r['tag']):
                    raise ValueError('tree identity is not the frozen dataset version: ' + did)
                specimens.append(snapshot_result(r, tree, index, sink, signatures, full_units, assessor))
        with stage_proof.open('x', encoding='utf-8', newline='\n') as f:
            unique = Counter(x['kind'] for x in index.objects.values() if x['ok'])
            missing = [x for x in index.objects.values() if not x['ok']]
            legacy = [x for x in index.objects.values() if x.get('encoding') not in (None, 'utf-8-sig') and x['ok']]
            details = lambda entries: [{k:v for k,v in x.items() if k != 'text'} for x in entries]
            hidden_all = [
                {'id': r['id'], 'tag': r['tag'], 'path': hp}
                for r in specimens for hp in r.get('hidden_excluded_main', ())
            ]
            json.dump(dict(frozen_utc=frozen, audited_utc=scan.now(), metadata_ok=unique,
                           pairing_assessed=assessor is not None,
                           hidden_excluded_main=hidden_all,
                           metadata_errors=Counter(x['error'] for x in missing), metadata_unread=details(missing),
                           metadata_legacy_encoding=details(legacy), datasets=specimens,
                           duplicates=cross_duplicates(signatures, full_units, specimens)),
                      f, ensure_ascii=False, allow_nan=False, indent=2)
            f.write('\n')
        stage_out.rename(output)
        stage_proof.rename(proof)
    print('Audit evidence:', proof, 'datasets:', len(specimens), 'listed EEG units:', sum(r.get('main',0) for r in specimens))


if __name__ == '__main__':
    main()
