"""Retry only the original audit's missing allowlisted metadata objects, by identity."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import PurePosixPath
import re
from urllib.parse import quote

import audit_fetch as fetch
import scan

# Public OpenNeuro mirror tags and bucket paths are retrieval hints only.
# A body is accepted only when its identity matches the fixed tree entry.
MD5_KEY = re.compile(r'MD5E?-s(\d+)--([0-9a-f]{32})(?:\..+)?')
BARE_README_KEY = re.compile(r'SHA256E-s(\d+)--([0-9a-f]{64})README')


def verified(raw, object_id, size):
    if type(size) is int and size != len(raw):
        return False
    if match := fetch.ANNEX.fullmatch(object_id) or BARE_README_KEY.fullmatch(object_id):
        return len(raw) == int(match[1]) and hashlib.sha256(raw).hexdigest() == match[2]
    if match := MD5_KEY.fullmatch(object_id):
        # Legacy annex identity, not a security/authenticity claim.
        return len(raw) == int(match[1]) and hashlib.md5(raw).hexdigest() == match[2]
    if fetch.HEX.fullmatch(object_id):
        h = hashlib.sha1 if len(object_id) == 40 else hashlib.sha256
        return h(f'blob {len(raw)}\0'.encode('ascii') + raw).hexdigest() == object_id
    return False


def recover(item, rows):
    key, choices = item
    did0, path0, _, _, kind0 = choices[0]
    errors = []
    for did, path, oid, size, kind in choices:
        p = PurePosixPath(path)
        if (not scan.DID.fullmatch(did) or p.is_absolute() or '..' in p.parts
                or any(part.startswith('.') for part in p.parts)
                or fetch.meta_kind(path) != kind or kind == 'scans'):
            errors.append('outside recovery text scope')
            continue
        if type(size) is int and size > fetch.MAX:
            errors.append('metadata-size-limit')
            continue
        if not (fetch.HEX.fullmatch(oid) or fetch.ANNEX.fullmatch(oid) or MD5_KEY.fullmatch(oid)
                or kind == 'docs' and BARE_README_KEY.fullmatch(oid)):
            errors.append('unsupported object identity')
            continue
        tag = quote(rows[did]['tag'], safe='')
        relative = quote(path, safe='/')
        urls = [f'https://raw.githubusercontent.com/OpenNeuroDatasets/{did}/{tag}/{relative}',
                f'https://s3.amazonaws.com/openneuro.org/{did}/{relative}']
        if fetch.HEX.fullmatch(oid):
            urls.append(f'{scan.BASE}/crn/datasets/{did}/objects/{oid}')
        for url in urls:
            try:
                raw = scan.request('GET', url, fetch.MAX)
                if not verified(raw, oid, size):
                    raise ValueError('fixed-object identity mismatch')
                encoding = 'utf-8-sig'
                try:
                    text = raw.decode(encoding)
                except UnicodeDecodeError:
                    if kind not in ('docs', 'channels'):
                        raise
                    # This identifies an interpretation of legacy text, not its declared encoding.
                    encoding = 'cp1252'
                    try:
                        text = raw.decode(encoding)
                    except UnicodeDecodeError:
                        if kind != 'docs':
                            raise
                        encoding = 'mixed-utf8-cp1252'
                        text = ''.join(bytes([ord(c)-0xDC00]).decode('cp1252')
                                       if 0xDC80 <= ord(c) <= 0xDCFF else c
                                       for c in raw.decode('utf-8', 'surrogateescape'))
                    controls = [c for c in text if ord(c) < 32 and c not in '\t\r\n\f']
                    if kind == 'docs' and controls == ['\0']:
                        encoding += '+single-nul-marked'
                        text = text.replace('\0', '\uFFFD')
                    elif controls:
                        raise ValueError('legacy text contains binary control bytes')
                return dict(key=key, ok=True, kind=kind0, source=[did, path, url], text=text, encoding=encoding)
            except (ValueError, UnicodeError) as exc:
                errors.append(f'{url.split("/")[2]}: {exc}')
    return dict(key=key, ok=False, kind=kind0, source=[did0, path0],
                error='; '.join(dict.fromkeys(errors)))


def main():
    rows, _ = fetch.catalog()
    plan, _, _ = fetch.make_queue(rows)
    if not plan:
        print('No unread objects in the frozen text scope')
        return 0
    if len(plan) > 16:
        raise RuntimeError(f'Refusing broad retry ({len(plan)} objects, expected at most 16)')
    # A wrong body (even with the same length) must not pass verification.
    sample = b'a\n'
    oid = hashlib.sha1(b'blob 2\0' + sample).hexdigest()
    assert verified(sample, oid, 2) and not verified(b'b\n', oid, 2)
    assert not verified(sample, oid, 3)
    with ThreadPoolExecutor(8) as pool:
        result = list(pool.map(lambda i: recover(i, rows), sorted(plan.items())))
    existing = list((fetch.CACHE / 'texts').glob('batch-*.jsonl.gz'))
    ix = max([int(p.name[6:12]) for p in existing], default=0) + 1
    fetch.save_batch(result, ix)
    for entry in result:
        print(entry['kind'], *entry['source'][:2], 'verified' if entry['ok'] else entry['error'])
    print('recovery', len(result), 'objects:', dict(Counter('verified' if e['ok'] else 'unread' for e in result)))
    return 0 if all(e['ok'] for e in result) else 3


if __name__ == '__main__':
    raise SystemExit(main())
