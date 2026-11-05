"""Run one read-only library query, cache success, and wait >=6s after completion."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time


def query(cli, args, cache, target):
    if not (args[:2] == ['lib', 'search'] or args[:3] == ['lib', 'device', 'get']):
        raise ValueError('Only lib search / lib device get are allowed')
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(json.dumps([args, target], sort_keys=True).encode()).hexdigest()
    result_file, state_file = cache/(key+'.json'), cache/'last-query.json'
    lock = cache/'query.lock'
    # Exclusive creation prevents a second process from issuing an in-flight query.
    with lock.open('x', encoding='utf8') as owner:
        owner.write(str(time.time()))
    try:
        if result_file.exists():
            return json.loads(result_file.read_text(encoding='utf8'))
        if state_file.exists():
            finished = json.loads(state_file.read_text(encoding='utf8'))['finished']
            time.sleep(max(0, 6-(time.time()-finished)))
        try:
            process = subprocess.run([cli, *args, *target], capture_output=True,
                                     encoding='utf8', errors='replace', timeout=110)
        finally:
            state_file.write_text(json.dumps({'finished': time.time()}), encoding='utf8')
        envelope = json.loads(process.stdout)
        if process.returncode or envelope.get('ok') is False:
            raise RuntimeError('Library query failed; inspect the app, do not retry in a loop')
        result_file.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding='utf8')
        return envelope
    finally:
        lock.unlink()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cli', default='easyeda')
    p.add_argument('--cache', type=Path, default=Path('.cache/library'))
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument('--project')
    target.add_argument('--window')
    p.add_argument('query', nargs=argparse.REMAINDER)
    a = p.parse_args()
    args = a.query[1:] if a.query[:1] == ['--'] else a.query
    route = ['--project', a.project] if a.project else ['--window', a.window]
    print(json.dumps(query(a.cli, args, a.cache, route), ensure_ascii=False, indent=2))
