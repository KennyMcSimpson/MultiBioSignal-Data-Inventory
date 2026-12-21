"""Read-only OpenNeuro EEG metadata screen. Never request signal payloads."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import math
from pathlib import Path, PurePosixPath
import re
import threading
import time
from urllib.parse import quote

import requests

BASE = 'https://openneuro.org'
API = BASE + '/crn/graphql'
HERE = Path(__file__).resolve().parent
RAW = re.compile(r'^sub-[^/]+/(?:ses-[^/]+/)?eeg/[^/]+$', re.I)
PRIMARY = re.compile(r'_eeg\.(edf|bdf|vhdr|set)$', re.I)
EXTRA = re.compile(r'_eeg\.(edf\.gz|bdf\.gz|gdf|cnt|fif|mff|nwb|mat|xdf|eeg\.gz)$', re.I)
SIDE = re.compile(r'(?:^|_)eeg\.json$', re.I)
DID = re.compile(r'ds\d{6,}')
BLOB = re.compile(r'[0-9a-f]{40,64}')
TYPES = ('continuous', 'epoched', 'discontinuous')
FIELDS = ('RecordingType', 'EpochLength', 'RecordingDuration', 'SamplingFrequency',
          'EEGChannelCount', 'ECGChannelCount', 'EMGChannelCount', 'EOGChannelCount',
          'SoftwareFilters')
LOCAL = threading.local()
MAX_JSON = 256 * 1024
LIST = '''query Candidates($first: Int!, $after: String) {
  datasets(first: $first, after: $after, modality: "EEG") {
    pageInfo { count hasNextPage endCursor }
    edges { node { id name public latestSnapshot { tag created size
      summary { modalities subjects }
      description { Name License DatasetType }
    } } }
  }
}'''
TREE = '''query Tree($id: ID!, $tag: String!) {
  snapshot(datasetId: $id, tag: $tag) {
    tag files(recursive:true) { filename id directory size }
  }
}'''


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def session():
    if not hasattr(LOCAL, 'session'):
        s = requests.Session()
        s.headers['User-Agent'] = 'MultiBioSignal-OpenNeuro-EEG-metadata-inventory/1.0'
        LOCAL.session = s
    return LOCAL.session


def request(method, url, cap, **kwargs):
    for i in range(3):
        try:
            with session().request(method, url, timeout=(10, 42), stream=True,
                                   allow_redirects=False, **kwargs) as r:
                if r.status_code == 429 or r.status_code >= 500:
                    if i < 2:
                        delay = r.headers.get('Retry-After', '')
                        time.sleep(min(30, max(2 ** i, int(delay) if delay.isdecimal() else 0)))
                        continue
                if r.status_code != 200:
                    raise ValueError(f'HTTP {r.status_code}')
                length = r.headers.get('Content-Length', '')
                if length.isdecimal() and int(length) > cap:
                    raise ValueError('response-size-limit')
                data = bytearray()
                for chunk in r.iter_content(chunk_size=65536):
                    data.extend(chunk)
                    if len(data) > cap:
                        raise ValueError('response-size-limit')
                return bytes(data)
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as exc:
            if i == 2:
                raise ValueError(type(exc).__name__) from exc
            time.sleep(2 ** i)
    raise RuntimeError('retries exhausted')


def graphql(query, variables, cap=32 * 1024 * 1024):
    obj = json.loads(request('POST', API, cap, json={'query': query, 'variables': variables}))
    if obj.get('errors'):
        raise ValueError('; '.join(str(e.get('message', 'GraphQL error')) for e in obj['errors'])[:380])
    return obj['data']


def enumerate_catalog():
    after = None
    count = None
    rows = {}
    pages = []
    cursors = set()
    while True:
        page = graphql(LIST, {'first': 100, 'after': after})['datasets']
        info = page['pageInfo']
        if count is not None and info['count'] != count:
            raise ValueError('catalog count changed during pagination')
        count = info['count']
        for e in page['edges']:
            n = e['node']
            did = n['id']
            if not DID.fullmatch(did) or did in rows or n['public'] is not True:
                raise ValueError(f'duplicate/wrong-scope dataset: {did}')
            s = n['latestSnapshot'] or {}
            d = s.get('description') or {}
            summ = s.get('summary') or {}
            ids = summ.get('subjects')
            rows[did] = dict(id=did, tag=s.get('tag'), released=s.get('created'),
                             name=d.get('Name') or n['name'], license=d.get('License'),
                             dataset_type=d.get('DatasetType'), snapshot_size=s.get('size'),
                             modalities=summ.get('modalities') or [],
                             index_subjects=len(set(ids)) if ids is not None else None)
        pages.append(dict(n=len(page['edges']), **info))
        if not info['hasNextPage']:
            break
        after = info['endCursor']
        if not page['edges'] or not after or after in cursors:
            raise ValueError('pagination stopped advancing')
        cursors.add(after)
    if count != len(rows) or not rows:
        raise ValueError(f'catalog expected {count}, got {len(rows)} unique datasets')
    return list(rows.values()), pages


def side_parent(path):
    return str(PurePosixPath(path).parent)


def entities(path):
    return dict(part.split('-', 1) for part in PurePosixPath(path).name.split('_')[:-1]
                if '-' in part)


def raw_path(path):
    return RAW.fullmatch(path) is not None and 'desc' not in entities(path)


def allowed_side(path):
    parts = PurePosixPath(path).parts
    if len(parts) == 1:
        return SIDE.search(parts[-1]) and 'desc' not in entities(path)
    if parts[0].startswith('sub-') and all(p == 'eeg' or p.startswith('ses-') for p in parts[1:-1]):
        return SIDE.search(parts[-1]) and 'desc' not in entities(path)
    return False


def plan_tree(files):
    paths = {v['filename']: v for v in files if v and v.get('filename')}
    sides = defaultdict(list)
    records, outside, extras, physio, partial_triplets = [], [], [], [], []
    for path, f in sorted(paths.items()):
        if not f['directory'] and allowed_side(path):
            sides[side_parent(path)].append((entities(path), path, f['id']))
        if f['directory']:
            if EXTRA.search(path) and raw_path(path):
                extras.append(path)
            continue
        if PRIMARY.search(path) and raw_path(path):
            records.append(path)
            if path.lower().endswith('.vhdr'):
                names = {path.rsplit('.', 1)[0] + ext for ext in ('.eeg', '.vmrk')}
                if not names.issubset(paths):
                    partial_triplets.append(path)
        elif PRIMARY.search(path) and path.startswith(('derivatives/', 'sourcedata/')):
            outside.append(path)
        elif EXTRA.search(path) and raw_path(path):
            extras.append(path)
        if raw_path(path) and path.lower().endswith('_physio.tsv.gz'):
            physio.append(path)
    plans = []
    for path in records:
        ent = entities(path)
        chain = []
        clash = False
        for parent in reversed(PurePosixPath(path).parents):
            hits = [(name, blob) for tags, name, blob in sides[str(parent)]
                    if all(ent.get(k) == v for k, v in tags.items())]
            clash |= len(hits) > 1
            chain.extend(hits)
        ext = path.rsplit('.', 1)[-1].lower()
        variant = tuple(ent.get(k, '') for k in ('task', 'acq', 'recording')) + (ext,)
        plans.append((path, variant, tuple(chain), clash))
    return paths, plans, outside, extras, physio, partial_triplets


def spread(entries):
    if entries:
        yield entries[0]
    if len(entries) > 1:
        yield entries[-1]
    ranges = [(1, len(entries) - 2)]
    for lo, hi in ranges:
        if lo <= hi:
            mid = (lo + hi) // 2
            yield entries[mid]
            ranges.extend(((lo, mid - 1), (mid + 1, hi)))


def pick(plans, cap):
    eligible = {blob: path for _, _, chain, clash in plans if not clash for path, blob in chain}
    if len(eligible) <= cap:
        return eligible, len(eligible)
    variants = defaultdict(dict)
    for _, variant, chain, clash in plans:
        if chain and not clash:
            variants[variant].setdefault(tuple(blob for _, blob in chain), chain)
    order = [iter(spread(list(by_chain.values()))) for _, by_chain in sorted(variants.items())]
    selected = {}
    while order and len(selected) < cap:
        remaining = []
        for stream in order:
            chain = next(stream, None)
            if chain is None:
                continue
            batch = {blob: path for path, blob in chain}
            if len(selected.keys() | batch.keys()) <= cap:
                selected.update(batch)
            remaining.append(stream)
        order = remaining
    return selected, len(eligible)


def object_url(did, path, blob):
    if not DID.fullmatch(did) or not BLOB.fullmatch(blob) or not allowed_side(path):
        raise ValueError('unrecognized EEG metadata object')
    return f'{BASE}/crn/datasets/{did}/objects/{blob}?filename={quote(PurePosixPath(path).name)}'


def read_side(did, path, blob):
    url = object_url(did, path, blob)
    data = json.loads(request('GET', url, MAX_JSON).decode('utf-8-sig'),
                      parse_constant=lambda value: None)
    if not isinstance(data, dict):
        raise ValueError('sidecar is not a JSON object')
    keep = {k: data[k] for k in FIELDS if k in data}
    for k, value in list(keep.items()):
        if k == 'SoftwareFilters' and isinstance(value, dict):
            keep[k] = {'reported_filter_names': list(value)[:20]}
    return url, keep


def gt0(v):
    return type(v) in (int, float) and math.isfinite(v) and v > 0


def resolve(chain, clash, readings):
    if clash:
        return None, 'same-level-sidecar-clash', {}, None
    if not chain:
        return None, 'no-applicable-json', {}, None
    if any(blob not in readings for _, blob in chain):
        return None, 'not-sampled', {}, None
    if any(not readings[blob].get('ok') for _, blob in chain):
        return None, 'sidecar-read-error', {}, None
    merged = {}
    evidence = None
    for path, blob in chain:
        fields = readings[blob]['fields']
        merged.update(fields)
        if 'RecordingType' in fields:
            evidence = {'path': path, 'url': readings[blob]['url']}
    t = merged.get('RecordingType')
    if t not in TYPES:
        return None, ('no-recording-type' if t in (None, '', 'n/a') else 'bad-recording-type'), merged, evidence
    if t != 'epoched' and merged.get('EpochLength') not in (None, '', 'n/a'):
        return None, 'type-epochlength-clash', merged, evidence
    return t, None, merged, evidence


def category(n, types):
    c, e, d = (types.get(t, 0) for t in TYPES)
    if not n:
        return 'no-main'
    if c and (e or d):
        return 'mixed'
    if c:
        return 'continuous-all' if c == n else 'continuous-some'
    if e or d:
        return ('epoched-all' if e == n else 'discontinuous-all' if d == n else
                'segmented-all' if e + d == n else 'segmented-some')
    return 'unresolved'


def screen(row, cap):
    did, tag = row['id'], row['tag']
    if not tag:
        return {**row, 'class': 'tree-error', 'error': 'no latest public snapshot tag'}
    try:
        snap = graphql(TREE, {'id': did, 'tag': tag})['snapshot']
        if snap['tag'] != tag or not isinstance(snap['files'], list):
            raise ValueError('bad snapshot file-list response')
        paths, plans, outside, extras, physio, partial_triplets = plan_tree(snap['files'])
    except (ValueError, KeyError, TypeError) as exc:
        return {**row, 'class': 'tree-error', 'error': str(exc)[:400]}
    planned, unique = pick(plans, cap)
    readings = {}
    for blob, path in sorted(planned.items(), key=lambda item: item[1]):
        try:
            url, fields = read_side(did, path, blob)
            readings[blob] = {'ok': True, 'path': path, 'url': url, 'fields': fields}
        except (ValueError, TypeError) as exc:
            readings[blob] = {'ok': False, 'path': path, 'error': str(exc)[:200]}
    types, gaps = Counter(), Counter()
    examples, sync = {}, Counter()
    rates, ch_counts, task_names = set(), set(), set()
    duration_s = 0.0
    duration_n = 0
    for path, variant, chain, clash in plans:
        if variant[0]:
            task_names.add(variant[0])
        t, gap, m, proof = resolve(chain, clash, readings)
        if gap:
            gaps[gap] += 1
        if not t:
            continue
        types[t] += 1
        if t not in examples:
            examples[t] = {**proof, 'record': path}
        if t == 'continuous':
            if gt0(m.get('RecordingDuration')):
                duration_s += m['RecordingDuration']
                duration_n += 1
            if gt0(m.get('SamplingFrequency')):
                rates.add(m['SamplingFrequency'])
            if gt0(m.get('EEGChannelCount')):
                ch_counts.add(m['EEGChannelCount'])
            for k in ('ECG', 'EMG', 'EOG'):
                if gt0(m.get(k + 'ChannelCount')):
                    sync[k] += 1
    cls = category(len(plans), types)
    if str(row['dataset_type']).casefold() == 'derivative':
        cls = 'declared-derivative'
    return {**row, 'class': cls, 'tree_paths': len(paths),
            'null_tree_entries': sum(not v for v in snap['files']),
            'main': len(plans), 'eeg_subjects': len({p[0].split('/')[0] for p in plans}),
            'formats': dict(Counter(p[1][-1] for p in plans)), 'tasks': sorted(task_names),
            'outside_main': len(outside), 'outside_examples': outside[:2],
            'extra_main': len(extras), 'extra_examples': extras[:2],
            'physio': len(physio), 'physio_examples': physio[:2],
            'brainvision_unmatched': len(partial_triplets),
            'brainvision_examples': partial_triplets[:2],
            'types': dict(types), 'gaps': dict(gaps), 'examples': examples,
            'sidecar_objects': unique, 'objects_ok': sum(v['ok'] for v in readings.values()),
            'objects_read': readings, 'continuous_declared_seconds': round(duration_s, 4),
            'continuous_duration_n': duration_n, 'continuous_hz': sorted(rates),
            'continuous_eeg_channels': sorted(ch_counts), 'same_record_channel_clues': dict(sync)}


def self_test():
    p = 'sub-01/eeg/sub-01_task-rest_eeg'
    f = lambda path, blob: {'filename': path, 'id': blob, 'directory': False}
    files = [f(p + '.edf', 'wave'), f('task-rest_eeg.json', 'root'),
             f(p + '.json', 'local'), f('task-other_eeg.json', 'wrong-task'),
             f('derivatives/pipe/' + p + '.edf', 'not-raw'),
             f('sub-02/eeg/sub-02_task-rest_run-1_eeg.vhdr', 'partial'),
             f('sub-02/eeg/sub-02_task-rest_run-1_eeg.vmrk', 'marker')]
    _, plans, outside, _, _, partial = plan_tree(files)
    assert len(plans) == 2 and len(outside) == len(partial) == 1
    _, _, chain, clash = plans[0]
    assert [blob for _, blob in chain] == ['root', 'local'] and not clash
    root = {'fields': {'RecordingType': 'continuous', 'SamplingFrequency': 500}, 'ok': True, 'url': 'root'}
    local = {'fields': {'RecordingType': 'epoched'}, 'ok': True, 'url': 'local'}
    got = resolve(chain, False, {'root': root, 'local': local})
    assert got[0] == 'epoched' and got[2]['SamplingFrequency'] == 500 and got[3]['url'] == 'local'
    assert resolve(chain, False, {'root': root})[1] == 'not-sampled'
    assert resolve(chain, True, {'root': root})[1] == 'same-level-sidecar-clash'
    local['fields'] = {'RecordingType': 'continuous', 'EpochLength': 1}
    assert resolve(chain, False, {'root': root, 'local': local})[1] == 'type-epochlength-clash'
    assert category(2, {'continuous': 1}) == 'continuous-some'
    assert category(2, {'continuous': 1, 'discontinuous': 1}) == 'mixed'
    assert category(2, {'epoched': 2}) == 'epoched-all'
    assert len(pick(plans, 1)[0]) <= 1
    try:
        object_url('ds000001', p + '.edf', 'a' * 40)
    except ValueError:
        pass
    else:
        raise AssertionError('waveform path accepted by metadata requester')
    print('self-test: inheritance, ambiguity, partial coverage, format companions, metadata allowlist', flush=True)


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--self-test', action='store_true')
    a.add_argument('--probe', nargs='+')
    a.add_argument('--workers', type=int, default=8, choices=range(1, 13))
    a.add_argument('--cap', type=int, default=12, choices=range(1, 41))
    args = a.parse_args()
    self_test()
    if args.self_test:
        return
    dst = HERE / '筛选证据.json'
    journal = HERE / 'scan-progress.jsonl'
    if not args.probe and (dst.exists() or journal.exists()):
        raise SystemExit('Output already exists; will not overwrite previous evidence')
    start = now()
    rows, pages = enumerate_catalog()
    print(f'{start}: {len(rows)} public EEG IDs; pages={[p["n"] for p in pages]}; '
          f'sum of available catalog subject counts={sum(r["index_subjects"] or 0 for r in rows)}', flush=True)
    if args.probe:
        by_id = {r['id']: r for r in rows}
        for did in args.probe:
            r = screen(by_id[did], args.cap)
            r.pop('objects_read', None)
            print(json.dumps(r, ensure_ascii=True), flush=True)
        return
    done = []
    with journal.open('x', encoding='utf-8', newline='\n') as log, ThreadPoolExecutor(args.workers) as pool:
        futures = {pool.submit(screen, row, args.cap): row['id'] for row in rows}
        for job in as_completed(futures):
            out = job.result()
            done.append(out)
            log.write(json.dumps(out, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n')
            log.flush()
            if len(done) % 25 == 0 or len(done) == len(rows):
                print(f'{len(done)}/{len(rows)}: {dict(Counter(r["class"] for r in done))}', flush=True)
    final = dict(started_utc=start, finished_utc=now(), api=API, query=LIST, tree_query=TREE,
                 pages=pages, cap_per_dataset=args.cap, workers=args.workers,
                 records=sorted(done, key=lambda r: r['id']))
    with dst.open('x', encoding='utf-8', newline='\n') as out:
        json.dump(final, out, ensure_ascii=False, allow_nan=False, indent=2)
        out.write('\n')
    print(dst, flush=True)


if __name__ == '__main__':
    main()
