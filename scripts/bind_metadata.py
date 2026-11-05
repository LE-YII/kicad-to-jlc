"""Apply verified supplier/model metadata without replacing devices or geometry."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import tempfile

IGNORED = {'DOCHEAD', 'CANVAS', 'ACTIVE_LAYER', 'LAYER', 'PRIMITIVE', 'PREFERENCE'}
IDENTITY = {'Name', 'Unique ID', 'Value', 'SourceFootprint', 'Reference', 'Footprint', 'Device'}
META = {'Manufacturer', 'Manufacturer Part', 'Supplier', 'Supplier Part', 'Datasheet',
        'LCSC Device UUID', 'LCSC Device Library', 'LCSC Footprint',
        '3D Model', '3D Model Title', '3D Model Transform'}


def records(source):
    result = {}
    for line in source.splitlines():
        if '||' not in line:
            continue
        head, body = line.split('||', 1)
        header = json.loads(head)
        if header['type'] in IGNORED or not body.rstrip('|'):
            continue
        result[header['type'], header.get('id', '')] = json.loads(body.rstrip('|'))
    return result


def plan_bindings(source, matches):
    baseline, plan, seen = records(source), [], set()
    for match in matches:
        ref = match['ref']
        if ref in seen or match.get('verified') is not True:
            raise ValueError('Each match must be unique and electrically/mechanically verified')
        seen.add(ref)
        found = [(i, b) for (t, i), b in baseline.items()
                 if t == 'COMPONENT' and b.get('attrs', {}).get('Reference') == ref]
        if len(found) != 1:
            raise ValueError('Reference must resolve to exactly one current component: '+ref)
        pid, component = found[0]
        metadata = match['metadata']
        if not metadata or set(metadata)-META or set(metadata) & IDENTITY:
            raise ValueError('Only supplier/catalog/model metadata may be patched')
        if any(not isinstance(v, str) for v in metadata.values()):
            raise ValueError('Metadata values must be strings')
        attrs = component['attrs']
        other = {k: v for k, v in attrs.items()
                 if k not in {'Name', 'Unique ID', 'Manufacturer', 'Manufacturer Part', 'Supplier', 'Supplier Part'}}
        other.update({k: v for k, v in metadata.items()
                      if k not in {'Manufacturer', 'Manufacturer Part', 'Supplier', 'Supplier Part'}})
        patch = {'designator': ref, 'name': attrs.get('Name', ''),
                 'uniqueId': attrs.get('Unique ID', ''), 'otherProperty': other}
        for field, key in [('manufacturer', 'Manufacturer'), ('manufacturerId', 'Manufacturer Part'),
                           ('supplier', 'Supplier'), ('supplierId', 'Supplier Part')]:
            if key in metadata or key in attrs:
                patch[field] = metadata.get(key, attrs.get(key))
        plan.append({'id': pid, 'ref': ref, 'patch': patch, 'metadata': metadata})
    return plan


def audit(before_source, after_source, plan):
    before, after = records(before_source), records(after_source)
    if before.keys() != after.keys():
        raise RuntimeError('Unexpected PCB primitive additions/removals')
    targets = {p['id']: p for p in plan}
    for key, old in before.items():
        new = after[key]
        if old == new:
            continue
        kind, pid = key
        if kind != 'COMPONENT' or pid not in targets:
            raise RuntimeError('Protected geometry/pour/network changed: '+str(key))
        if {k: v for k, v in old.items() if k != 'attrs'} != {k: v for k, v in new.items() if k != 'attrs'}:
            raise RuntimeError('Component pose/side/footprint changed: '+pid)
        protected = {k: v for k, v in old['attrs'].items() if k not in META}
        if protected != {k: v for k, v in new['attrs'].items() if k not in META}:
            raise RuntimeError('Protected component identity changed: '+pid)
    for op in plan:
        attrs = after['COMPONENT', op['id']]['attrs']
        for key, value in op['metadata'].items():
            if attrs.get(key) != value:
                raise RuntimeError('Metadata did not persist: '+op['ref']+' / '+key)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('matches', type=Path)
    p.add_argument('--cli', default='easyeda')
    p.add_argument('--project', required=True)
    p.add_argument('--doc', required=True)
    p.add_argument('--out', type=Path, default=Path('work/bindings'))
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--verify', action='store_true')
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    def command(args):
        proc = subprocess.run([a.cli, *args, '--project', a.project, '--doc', a.doc],
                              capture_output=True, encoding='utf8', errors='replace', timeout=90)
        env = json.loads(proc.stdout)
        result = env.get('result', env)
        if proc.returncode or env.get('ok') is False or result.get('partial') or result.get('notApplied'):
            raise RuntimeError('Typed action failed; inspect readback before retrying')
        return result

    def read_source():
        return command(['call', 'project.migration.source', '--payload',
                        json.dumps({'documentUuid': a.doc})])['source']

    before_path, plan_path = a.out/'before.txt', a.out/'plan.json'
    if a.verify:
        audit(before_path.read_text(encoding='utf8'), read_source(),
              json.loads(plan_path.read_text(encoding='utf8')))
        print('Verified: metadata persisted; geometry, networks and pours unchanged')
        return
    if before_path.exists():
        raise RuntimeError('Prior run exists. Verify it, or choose a new --out directory')
    before = read_source()
    plan = plan_bindings(before, json.loads(a.matches.read_text(encoding='utf8')))
    before_path.write_text(before, encoding='utf8')
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf8')
    if not a.apply:
        print('Plan only. To apply, use --apply with a fresh --out directory')
        return
    if records(read_source()) != records(before):
        raise RuntimeError('Board changed since planning')
    for i, op in enumerate(plan):
        patch_file = (a.out/('patch-'+str(i)+'.json')).resolve()
        patch_file.write_text(json.dumps(op['patch'], ensure_ascii=False), encoding='utf8')
        command(['pcb', 'modify', '--id', op['id'], '--patch-file', str(patch_file)])
    command(['pcb', 'save'])
    audit(before, read_source(), plan)
    print('Saved and read back. Reload, then run --verify for persistence')


if __name__ == '__main__':
    main()
