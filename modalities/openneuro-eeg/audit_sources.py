"""Read the pinned root *text* metadata on documented license discrepancies."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import PurePosixPath
import re
from urllib.parse import quote

from audit_fetch import ROOT, MAX, catalog
from audit_recover import verified
import scan

REVIEW = {
    'ds001971','ds002721','ds002723','ds003620','ds003751','ds005021','ds005170',
    'ds005305','ds005383','ds005620','ds005688','ds005815','ds005946','ds006563',
    'ds006801','ds006850','ds007221','ds007609','ds007720','ds007827','ds008809','ds008878',
}
ROOT_QUERY = scan.TREE.replace('recursive:true','recursive:false')
ROOT_LICENSE = re.compile(r'(?:LICENSE|LICENCE|COPYING)(?:\.(?:txt|md|rst))?$', re.I)
DESC = 'dataset_description.json'


def root_text(did, tag, f):
    name, oid, size = f['filename'], f['id'], f['size']
    if not (name == DESC or ROOT_LICENSE.fullmatch(name)) or len(PurePosixPath(name).parts) != 1 or f['directory']:
        raise ValueError('only named root metadata text is allowed')
    if type(size) is int and size > MAX:
        raise ValueError('metadata-size-limit')
    p = quote(name,safe='')
    urls = [f'{scan.BASE}/crn/datasets/{did}/objects/{oid}?filename={p}',
            f'https://raw.githubusercontent.com/OpenNeuroDatasets/{did}/{quote(tag,safe="")}/{p}',
            f'https://s3.amazonaws.com/openneuro.org/{did}/{p}']
    errors = []
    for url in urls:
        try:
            raw = scan.request('GET',url,MAX)
            if not verified(raw,oid,size):
                raise ValueError('fixed-object identity mismatch')
            text = raw.decode('utf-8-sig')
            return text,url
        except (ValueError,UnicodeError) as exc:
            errors.append(str(exc))
    raise ValueError('; '.join(dict.fromkeys(errors)))


def read_one(row):
    did, tag = row['id'], row['tag']
    out = dict(id=did,tag=tag,catalog_license=row.get('license'),metadata=[])
    try:
        snapshot = scan.graphql(ROOT_QUERY,dict(id=did,tag=tag))['snapshot']
        if snapshot['tag'] != tag or not isinstance(snapshot['files'],list):
            raise ValueError('pinned root listing not available')
    except (ValueError,TypeError,KeyError) as exc:
        out['tree_error'] = str(exc)
        return out
    named = [f for f in snapshot['files'] if f and not f['directory'] and
             (f['filename'] == DESC or ROOT_LICENSE.fullmatch(f['filename']))]
    out['listed_names'] = sorted(f['filename'] for f in named)
    for f in named:
        name=f['filename']
        entry=dict(path=name,object=f['id'],size=f['size'])
        try:
            body,url=root_text(did,tag,f)
            entry['source']=url
            if name == DESC:
                j=json.loads(body)
                if not isinstance(j,dict):
                    raise ValueError('description not a JSON object')
                fields=('Name','License','DatasetDOI','DatasetType','ReferencesAndLinks','SourceDatasets','GeneratedBy')
                entry['fields']={k:j[k] for k in fields if k in j}
            else:
                entry['opening_lines']=[line for line in body.splitlines() if line.strip()][:5]
                entry['opening_lines']=[s[:240] for s in entry['opening_lines']]
        except (ValueError,TypeError,KeyError) as exc:
            entry['error']=str(exc)
        out['metadata'].append(entry)
    return out


def main():
    rows,frozen=catalog()
    ids = sorted(REVIEW | {k for k,r in rows.items() if not r.get('license')})
    out=ROOT / '来源与许可复核证据.json'
    if out.exists():
        raise FileExistsError(out)
    with ThreadPoolExecutor(8) as pool:
        results=list(pool.map(read_one,(rows[k] for k in ids)))
    data=dict(frozen_utc=frozen,checked_utc=scan.now(),scope='selected pinned roots (README discrepancy or missing license)',datasets=results)
    with out.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(data,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write('\n')
    failed=sum('tree_error' in r or any('error' in m for m in r['metadata']) for r in results)
    for r in results:
        desc=next((m['fields'].get('License') for m in r['metadata'] if m.get('fields') is not None),None)
        print(r['id'],r['tag'],repr(r['catalog_license']),repr(desc),r.get('listed_names'),
              r.get('tree_error') or '; '.join(m.get('error','') for m in r['metadata'] if m.get('error')))
    print('pinned root scopes',len(results),'with errors',failed)
    return 3 if failed else 0


if __name__=='__main__':
    raise SystemExit(main())
