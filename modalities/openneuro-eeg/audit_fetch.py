"""Fetch pinned OpenNeuro file lists and allowlisted text metadata; no waveform requests."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import parse_qs, unquote, urlsplit

import scan

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'audit-cache'
HEX = re.compile(r'[0-9a-f]{40}|[0-9a-f]{64}')
ANNEX = re.compile(r'SHA256E?-s(\d+)--([0-9a-f]{64})(?:\..+)?')
ROOT_TEXT = re.compile(r'(README(?:\.(?:md|txt|rst))?|CHANGES(?:\.(?:md|txt|rst))?)$', re.I)
META_SUFFIXES = {
    'eeg': re.compile(r'(?:^|_)eeg\.json$', re.I),
    'channels': re.compile(r'(?:^|_)channels\.tsv$', re.I),
    'physio': re.compile(r'(?:^|_)physio\.json$', re.I),
}
SCANS = re.compile(r'^sub-[^/]+(?:_ses-[^/]+)?_scans\.tsv$')
MAX = 256 * 1024
TREE_URLS = scan.TREE.replace('filename id directory size', 'filename id directory size urls')


def load(path):
    with path.open(encoding='utf-8') as f:
        return json.load(f)


def catalog():
    original = load(ROOT / '筛选证据.json')
    extra = load(ROOT / '补扫证据.json')
    rows = {r['id']: r for r in original['records']}
    if len(rows) != len(original['records']) or len(rows) != sum(p['n'] for p in original['pages']):
        raise ValueError('catalog source is incomplete or has duplicate IDs')
    if extra['base_started_utc'] != original['started_utc']:
        raise ValueError('supplement is from a different catalog')
    for row in extra['records']:
        if row['tag'] != rows[row['id']]['tag']:
            raise ValueError('supplement redefined snapshot tag')
        rows[row['id']] = row
    return rows, original['started_utc']


def meta_kind(path):
    parts = PurePosixPath(path).parts
    if len(parts) == 1 and ROOT_TEXT.fullmatch(parts[0]):
        return 'docs'
    dirs = parts[:-1]
    if dirs and not (dirs[0].startswith('sub-') and len(dirs) <= 3
                     and all(x in ('eeg', 'func', 'nirs', 'meg', 'ieeg', 'motion', 'beh')
                             or x.startswith('ses-') for x in dirs[1:])):
        return None
    for kind, suffix in META_SUFFIXES.items():
        if suffix.search(parts[-1]):
            if kind in ('eeg', 'channels') and not scan.allowed_side(path.replace('_channels.tsv', '_eeg.json').replace('channels.tsv', 'eeg.json')):
                return None
            return kind
    if dirs and SCANS.fullmatch(parts[-1]):
        return 'scans'
    return None


def read_tree(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


def list_one(row):
    did, tag = row['id'], row['tag']
    path = CACHE / 'trees' / (did + '.json.gz')
    if path.exists():
        old = read_tree(path)
        if old['tag'] != tag or old['total_paths'] != row.get('tree_paths'):
            raise ValueError(f'incompatible cached tree {did}')
        return did, len(old['files']), None
    try:
        raw = scan.graphql(scan.TREE, {'id': did, 'tag': tag}, cap=72 * 1024**2)['snapshot']
        if raw['tag'] != tag or not isinstance(raw['files'], list):
            raise ValueError('snapshot version/file listing unavailable')
        obj = {f['filename']: f for f in raw['files'] if f and f.get('filename')}
        if len(obj) != row.get('tree_paths'):
            raise ValueError(f'path count changed: {row.get("tree_paths")} -> {len(obj)}')
        files = []
        for p, f in obj.items():
            pp = PurePosixPath(p)
            if pp.is_absolute() or '..' in pp.parts:
                continue
            if (pp.parts[0].startswith('sub-') or meta_kind(p) or
                    pp.parts[0] in ('sourcedata', 'derivatives') and
                    ('eeg' in pp.parts or re.search(r'_eeg\.', pp.name, re.I))):
                files.append([p, f['id'], f['size'], bool(f['directory'])])
        data = {'id': did, 'tag': tag, 'checked_utc': scan.now(), 'total_paths': len(obj),
                'null_entries': sum(not f for f in raw['files']), 'files': sorted(files)}
    except (ValueError, TypeError, KeyError) as exc:
        return did, 0, str(exc)[:220]
    with path.open('xb') as target, gzip.GzipFile(fileobj=target, mode='wb', compresslevel=1) as zipf:
        zipf.write(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    return did, len(files), None


def canonical_id(key):
    return 'sha256:' + a.group(2) if (a := ANNEX.fullmatch(key)) else key


def read_shards():
    for path in sorted((CACHE / 'texts').glob('batch-*.jsonl.gz')):
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            for line in f:
                yield json.loads(line)


def make_queue(rows, with_scans=False):
    known = set()
    for entry in read_shards():
        if entry.get('ok'):
            known.add(entry['key'])
    plan = defaultdict(list)
    path_counts = Counter()
    for did in sorted(rows):
        p = CACHE / 'trees' / (did + '.json.gz')
        if not p.exists():
            continue
        tree = read_tree(p)
        for f, id_, size, isdir in tree['files']:
            k = meta_kind(f)
            if isdir or not k or k == 'scans' and not with_scans:
                continue
            path_counts[k] += 1
            key = canonical_id(id_)
            if key in known:
                continue
            refs = plan[key]
            if len(refs) < 3:
                refs.append((did, f, id_, size, k))
    return plan, path_counts, len(known)


def versioned_urls(did, tag, wanted):
    raw = scan.graphql(TREE_URLS, {'id': did, 'tag': tag}, cap=128 * 1024**2)['snapshot']
    if raw['tag'] != tag:
        raise ValueError('annex route did not return pinned tag')
    result = {}
    for f in raw['files']:
        if not f or (f['filename'], f['id']) not in wanted:
            continue
        for url in f.get('urls') or ():
            u = urlsplit(url)
            physical = unquote(u.path)
            if (u.scheme == 'https' and u.netloc == 's3.amazonaws.com' and
                    physical.startswith(f'/openneuro.org/{did}/') and
                    meta_kind(physical.split('/', 3)[-1]) and list(parse_qs(u.query)) == ['versionId']):
                result[(did, f['filename'], f['id'])] = url
                break
    return result


def fetch_text(key, choices, locations):
    errors = []
    for did, path, id_, size, kind in choices:
        if not meta_kind(path) or not scan.DID.fullmatch(did):
            return {'key':key, 'ok':False, 'error':'not an allowlisted metadata path'}
        if type(size) is int and size > MAX:
            errors.append('metadata-size-limit')
            continue
        url = locations.get((did, path, id_))
        if not url and HEX.fullmatch(id_):
            url = f'{scan.BASE}/crn/datasets/{did}/objects/{id_}?filename={scan.quote(PurePosixPath(path).name)}'
        if not url:
            errors.append('no version-pinned metadata URL')
            continue
        try:
            raw = scan.request('GET', url, MAX)
            if m := ANNEX.fullmatch(id_):
                if len(raw) != int(m[1]) or hashlib.sha256(raw).hexdigest() != m[2]:
                    raise ValueError('annex content digest mismatch')
            else:
                h = hashlib.sha1 if len(id_) == 40 else hashlib.sha256
                if h(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest() != id_:
                    raise ValueError('Git blob content digest mismatch')
            text = raw.decode('utf-8-sig')
            return {'key':key, 'ok':True, 'kind':kind, 'source':[did, path, url], 'text':text}
        except (ValueError, UnicodeError) as exc:
            errors.append(str(exc)[:160])
    return {'key':key, 'ok':False, 'kind':choices[0][-1], 'source':list(choices[0][:2]),
            'error':'; '.join(dict.fromkeys(errors))}


def feed(pool, iterator, submit, workers):
    pending = set()
    for job in iterator:
        pending.add(submit(pool, job))
        if len(pending) >= workers * 3:
            ready, pending = wait(pending, return_when=FIRST_COMPLETED)
            for f in ready:
                yield f.result()
    while pending:
        ready, pending = wait(pending, return_when=FIRST_COMPLETED)
        for f in ready:
            yield f.result()


def save_batch(rows, i):
    path = CACHE / 'texts' / f'batch-{i:06}.jsonl.gz'
    with path.open('xb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', compresslevel=1) as out:
        for row in rows:
            out.write((json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('trees', 'queue', 'texts'))
    parser.add_argument('--workers', type=int, default=12, choices=range(1, 33))
    parser.add_argument('--include-scans', action='store_true')
    parser.add_argument('--restrict', nargs='+')
    args = parser.parse_args()
    assert meta_kind('sub-a/eeg/sub-a_task-x_eeg.json') == 'eeg'
    assert meta_kind('sub-a/eeg/sub-a_task-x_channels.tsv') == 'channels'
    assert meta_kind('sub-a/func/sub-a_task-x_physio.json') == 'physio'
    assert not meta_kind('sub-a/eeg/sub-a_task-x_eeg.edf')
    assert not meta_kind('sub-a/eeg/sub-a_task-x_physio.tsv.gz')
    assert not meta_kind('derivatives/sub-a/eeg/sub-a_task-x_eeg.json')
    (CACHE / 'trees').mkdir(parents=True, exist_ok=True)
    (CACHE / 'texts').mkdir(parents=True, exist_ok=True)
    rows, date = catalog()
    if args.restrict:
        rows = {did: rows[did] for did in args.restrict}
    if args.stage == 'trees':
        successes, failed, total = 0, {}, 0
        with ThreadPoolExecutor(args.workers) as pool:
            for did, count, error in feed(pool, rows.values(), lambda p, r: p.submit(list_one, r), args.workers):
                if error:
                    failed[did] = error
                    print(f'{did}: {error}', flush=True)
                else:
                    successes += 1
                    total += count
                if (successes + len(failed)) % 50 == 0:
                    print(f'trees {successes}/{len(rows)}; errors {len(failed)}', flush=True)
        print(f'{date}; trees {successes}/{len(rows)}; retained paths {total}; errors {failed}', flush=True)
        return 0 if not failed else 2
    queue, paths, reused = make_queue(rows, args.include_scans)
    print(f'{date}; metadata paths {dict(paths)}; unique unfilled {len(queue)}; '
          f'already verified {reused}; queue by first kind {dict(Counter(v[0][-1] for v in queue.values()))}', flush=True)
    if args.stage == 'queue' or not queue:
        return 0
    annex = defaultdict(set)
    for candidates in queue.values():
        for did, f, id_, size, kind in candidates:
            if ANNEX.fullmatch(id_) and (not isinstance(size, int) or size <= MAX):
                annex[did].add((f, id_))
    urls = {}
    def resolve(item):
        did, wanted = item
        try:
            return versioned_urls(did, rows[did]['tag'], wanted)
        except (ValueError, TypeError, KeyError) as exc:
            print(f'annex URL lookup {did}: {exc}', flush=True)
            return {}
    batch = []
    progress = list((CACHE / 'texts').glob('batch-*.jsonl.gz'))
    ix = max([int(p.name.split('-')[1].split('.')[0]) for p in progress], default=0) + 1
    count, failures = 0, Counter()
    priority = {'docs':0, 'physio':1, 'channels':2, 'eeg':3, 'scans':4}
    work = sorted(queue.items(), key=lambda item: (priority[item[1][0][-1]], item[1][0][0]))
    with ThreadPoolExecutor(args.workers) as pool:
        for found in pool.map(resolve, annex.items()):
            urls.update(found)
        print(f'versioned annex metadata routes {len(urls)} across {len(annex)} datasets', flush=True)
        for attempt in feed(pool, work, lambda p, job: p.submit(fetch_text, *job, urls), args.workers):
            count += 1
            if not attempt['ok']:
                failures[attempt['error']] += 1
            batch.append(attempt)
            if len(batch) == 400:
                save_batch(batch, ix)
                ix += 1
                batch.clear()
            if count % 2000 == 0:
                print(f'text {count}/{len(queue)}; errors {sum(failures.values())}', flush=True)
        if batch:
            save_batch(batch, ix)
    print(f'text {count}/{len(queue)}; success {count-sum(failures.values())}; errors {dict(failures)}', flush=True)
    return 0 if not failures else 3


if __name__ == '__main__':
    sys.exit(main())
