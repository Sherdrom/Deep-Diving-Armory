"""Offline review of a pinned, independently accepted, W107 two-L diagnostic ZIP."""
import argparse
import hashlib
from pathlib import Path
import re
import stat
import sys
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from alignment import counters, decode, encode, fields, join, key, need, number, same, summarize


SEEDS = [27255, 27262]
ALLOW = '71e266081adf4b885551a35fe909a6368bae89ec1f06adbfdb09c0cf200e3825'
API = '1dbe93f48e10f490189894ef274195a27afd39e5c4b28ebdd727941daec71595'
CONTRACT = 'f58eb1e198d73d102bd75967969abcde576e31762491bcacaec9c342ebb4f417'
DEPLOYED = ['6a0bcbb5495a58b4a2ce4de8f90c6950a6749867190afda13b158ba0fc7d849e',
            '4f630a64abd2b1adb4c2a8c07c029778ef4536b906484ba468e7bd79bada3dd9']
LANES = ('a', 'b')
RUN = 'evidence/run/'


def pin(value):
    need(type(value) is str and re.fullmatch('[a-f0-9]{64}', value), 'SHA-256 format')
    return value


def digest(stream):
    h = hashlib.sha256()
    for piece in iter(lambda: stream.read(1 << 20), b''):
        h.update(piece)
    return h.hexdigest()


def under(hashes, prefix):
    return {k[len(prefix):]: v for k, v in hashes.items() if k.startswith(prefix)}


class Evidence:
    """Names never leave the ZIP. No filesystem extraction, import, shell or eval."""
    def __init__(self, z):
        self.z = z
        hashes = {}
        for info in z.infolist():
            name = info.filename
            need(name.startswith('evidence/') and info.orig_filename == name and '\\' not in name
                 and not any(p in ('', '.', '..') for p in name.rstrip('/').split('/'))
                 and not stat.S_ISLNK(info.external_attr >> 16), 'unsafe member')
            if info.is_dir():
                continue
            need(name not in hashes, 'duplicate member')
            with z.open(info) as f:
                hashes[name] = digest(f)
        manifest = {}
        for line in z.read('evidence/SHA256SUMS').decode().splitlines():
            h, name = line.split('  ', 1)
            need(name not in manifest, 'duplicate inventory')
            manifest[name] = pin(h)
        del hashes['evidence/SHA256SUMS']
        same(under(hashes, 'evidence/'), manifest, 'archive inventory')
        self.outer = hashes
        self.hashes = under(hashes, RUN)
        self.receipt = decode(z.read('evidence/receipt.json'))

    def get(self, path):
        return decode(self.z.read(RUN+path))

    def by_digest(self, folder, expected):
        names = [p for p, h in under(self.hashes, folder).items()
                 if h == expected and '/' not in p and p.endswith('.json')]
        need(len(names) == 1, 'missing or ambiguous worker document')
        value = self.get(folder+names[0])
        same(key(value), expected, 'worker document encoding')
        return value

    def lines(self, path):
        with self.z.open(RUN+path) as stream:
            for i, line in enumerate(stream, 1):
                need(line.endswith(b'\n') and b'\r' not in line, f'torn {path}:{i}')
                yield decode(line)


def check_release(z, request, approval):
    r, files = z.receipt, z.hashes
    need(not any(p.startswith(('unit-', 'bcl/', 'eval-claim.json', 'failed.json',
                               'pending/offline.json')) for p in files), 'mixed scope')
    pending = under(files, 'pending/')
    same(pending.pop('request.json'), request, 'external REQUEST')
    v, e, m, build, engine = (z.get('pending/'+name+'.json') for name in
                              ('request', 'eval', 'observation', 'build', 'engine'))
    fields(v, 'request scope', schema='route-context-release/1', training=False, updates=0,
           mode='pair', cap=2, delay=4, groups=[['a', 'b']], model='frozen-eval/1',
           files=pending, observation=key(m), evaluation=key(e))
    need(key(v) == request and pending['eval.json'] == key(e) and
         pending['observation.json'] == key(m), 'noncanonical release')
    fields(e, 'draft', schema='route-context-draft/1', seeds=SEEDS, allow=ALLOW, training=False,
           updates=0, holdout=False, engineRandomnessLocked=False, code=m['api']['upstream'])
    need(key(e['registry']) == ALLOW and re.fullmatch('ctx[0-9a-f]{12}', e['run']), 'opening registry')
    fields(m, 'observer scope', schema='route-context-source/1', evaluation=key(e), fixture=False,
           authorized=False, training=False, updates=0, readers=under(pending, 'source/'),
           managed=under(pending, 'projected/'))
    need(key(m['api']) == API and m['readers']['evalspec.py'] == CONTRACT and
         z.outer['evidence/verify.py'] == m['api']['observer']['verify.py'], 'observer version')
    need('fixture' not in build and e['template']['build'] == m['api']['dda'], 'build origin')
    fields(build, 'build binding', entry=engine['Probe.dll'], registered=m['managed'], observer=v['helper'])
    for src in (e['lanes'], v['table'], m['workers'], r['arms']):
        need(set(src) == set(LANES), 'two lanes required')
    for lane in LANES:
        pub = e['lanes'][lane]['published']
        need(e['lanes'][lane]['role'] == 'L' and type(pub['step']) is int and pub['step'] > 0
             and re.fullmatch(r'resident-finished-\d{4,}-[a-f0-9]{16}\.json', pub['file']), 'L publication')
        for k in ('model', 'state', 'receipt', 'pin'):
            pin(pub[k])
    a, b = (e['lanes'][k]['published'] for k in LANES)
    need(b['step'] - a['step'] in (1, 2) and b['model'] != a['model'], 'publication order')
    claim = z.get('context-claim.json')
    expires, at = claim['expires'], claim['at']
    need(type(expires) is int and number(at) and 0 < at < expires, 'claim window')
    same(claim, dict(schema='route-context-consumption/1', run=e['run'], request=request,
                     approval=approval, at=at, expires=expires), 'claim binding')
    scope = dict(schema='route-context-approval/1', run=e['run'], request=request,
                 observation=key(m), evaluation=key(e), allow=ALLOW, seeds=SEEDS, lanes=e['lanes'],
                 engineStarts=2, games=4, delay=4, retries=0, training=False, holdout=False,
                 updates=0, expires=expires)
    same(key(scope), approval, 'external APPROVAL')
    fields(r, 'diagnostic only', schema='route-context-audit/1', status='DIAGNOSTIC_ONLY',
           request=request, observation=key(m), api=API, authorized=False, trainable=False,
           trainingEligible=False, holdout=False, updates=0, trainingDraws=0)
    fields(r['native'], 'native binding', claim=key(claim), approval=approval, entry=build['entry'])
    pin(r['native']['summary'])
    return v, e, m, build, engine


def host_rounds(stream, names, pid):
    """Preserve local line numbers, including the binding and unselected intervening events."""
    inside = None
    index = 0
    for ev in stream:
        kind = ev['kind']
        if kind == 'binding':
            need(inside is None and index < len(names), 'overlapping episode')
            inside = []
        if inside is None:
            need(kind not in {'graph', 'life_start', 'life_request', 'proposal', 'choice', 'life_end',
                              'life_endpoint', 'reach_seal', 'before_clear', 'round_end'}, 'orphan host row')
            continue
        fields(ev, 'event owner', game=names[index], pid=pid)
        inside.append(ev)
        if kind == 'round_end':
            yield inside
            inside = None
            index += 1
    need(index == len(names) and inside is None, 'host truncation')


def raw_rounds(stream, names):
    for name in names:
        part = []
        for row in stream:
            same(row['episode'], name, 'runtime episode')
            part.append(row)
            if row['channel'] == 'positions':
                break
        need(part and part[-1]['channel'] == 'positions', 'runtime truncation')
        yield part
    need(next(stream, None) is None, 'trailing runtime')


def snapshot(z, p, job, pub):
    packet = z.get(p+'packet%d.json' % job['ordinal'])
    same(key(packet), job['packet'], 'packet identity')
    model = decode(packet['weights'])
    need(key(model) == pub['model'] and model['step'] == pub['step'], 'published model')
    domain = 'native-eval/1/' + job['episode']
    fields(packet, 'packet identity', schema='eval-weights/1', game=job['episode'],
           index=job['ordinal'], model=key(model), step=pub['step'], domain=domain)
    same(job['stream'], dict(domain=domain, start=0), 'evaluation stream')
    need(len(model['theta']) == 64 and all(number(x) for x in model['theta'])
         and len(model['base']) == 6 and all(number(x) for x in model['base']), 'model shape')
    return model


def lane_data(z, release, lane, seen, totals):
    v, e, m, build, engine = release
    p = f'output/{lane}/'
    cap = p+'capture/'
    table = v['table'][lane]
    docs = {k: z.by_digest(p, table[k]) for k in ('plan', 'jobs', 'permit', 'freeze')}
    jobs, deployed = docs['plan']['jobs'], docs['jobs']
    names = [j['episode'] for j in jobs]
    need(len(jobs) == len(deployed) == 2 and all(type(g) is str and g for g in names)
         and len(set(names)) == 2 and not seen.intersection(names), 'episode keys')
    seen.update(names)
    worker = dict(keys=names, **{k: key(docs[k]) for k in ('plan', 'jobs', 'permit')})
    same(worker, m['workers'][lane], 'lane identity')
    same(dict(worker, freeze=key(docs['freeze'])), table, 'worker freeze')
    fields(docs['freeze'], 'image binding', name=lane, engineStarts=1, engine=key(engine),
           **{k: build[k] for k in ('host', 'entry', 'observer')})
    decisions = z.get(p+'result.json')['decisions']
    arm = z.receipt['arms'][lane]
    need(len(decisions) == len(arm['rounds']) == 2, 'incomplete lane')
    pid = decisions[0]['evaluation']['pid']
    need(type(pid) is int and pid > 0, 'worker PID')
    raw = under(z.hashes, cap)
    same(raw, arm['raw'], 'raw hashes')
    need({k for k in raw if k.startswith('reach')} == {'reach0.jsonl', 'reach1.jsonl'}, 'side inventory')
    hosts = host_rounds(z.lines(cap+'events.jsonl'), names, pid)
    streams = raw_rounds(z.lines(cap+'runtime.jsonl'), names)
    pub = e['lanes'][lane]['published']
    counts, rounds = counters(), []
    for i, j in enumerate(jobs):
        game = names[i]
        fields(j, 'job identity', schema='route-context-job/1', ordinal=i, arm='L',
               source='frozen-six/1', trainable=False, authorized=False)
        dep = deployed[i]
        fields(dep, 'deployment', seed=SEEDS[i], episode=game, opening=j['opening'], geometry=j['geometry'])
        need(key(dict(dep, episode=None)) == DEPLOYED[i] and
             engine[dep['start']['sub_path']] == dep['sub'], 'W107 deployment')
        d = decisions[i]
        fields(d, 'result episode', index=i, job=game)
        need(d['evaluation']['pid'] == pid and not d['retained'] and not d['guard']['fault'], 'clearance')
        ev = next(hosts)
        fields(ev[0]['data'], 'episode binding', episode=game, index=i, job=key(j), deployment=key(dep),
               permit=worker['permit'], plan=worker['plan'], cursor=0, source=j['source'],
               packet=j['packet'], authorized=False)
        side = f'reach{i}.jsonl'
        proof, local, seats = join(j, ev, next(streams), list(z.lines(cap+side)), raw[side], API,
                                   snapshot(z, p, j, pub))
        same(proof, d['reach'], game+' decision join')
        same(proof, arm['rounds'][i], game+' receipt join')
        counts.update(local)
        totals[i].update(local)
        rounds.append(dict(seed=SEEDS[i], episode=game, joined=proof['joined'],
                           totals=summarize(local), seats=seats))
    need(next(hosts, None) is None and next(streams, None) is None, 'trailing rounds')
    return pid, counts, dict(step=pub['step'], model=pub['model'], rounds=rounds, totals=summarize(counts))


def review(stream, archive_sha, request, approval):
    need(digest(stream) == pin(archive_sha), 'external ZIP SHA')
    stream.seek(0)
    with zipfile.ZipFile(stream) as z:
        evidence = Evidence(z)
        checked = check_release(evidence, pin(request), pin(approval))
        all_counts, slots, episodes, pids = counters(), {}, set(), set()
        totals = [counters(), counters()]
        for lane in LANES:
            pid, local, slots[lane] = lane_data(evidence, checked, lane, episodes, totals)
            need(pid not in pids, 'shared worker')
            pids.add(pid)
            all_counts.update(local)
        return dict(schema='validation-context/1', scope='OBSERVATION_ONLY',
                    drawCheck='counter+SHA256+sampleDigest+inverseCDF', prngRegenerated=True,
                    zip=archive_sha, request=request, approval=approval,
                    receipt=evidence.outer['evidence/receipt.json'], api=API, lanes=slots,
                    openings=[dict(seed=k, totals=summarize(t)) for k, t in zip(SEEDS, totals)],
                    totals=summarize(all_counts), authorized=False, training=False)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('zip', type=Path)
    cli.add_argument('sha256')
    cli.add_argument('request')
    cli.add_argument('approval')
    args = cli.parse_args()
    try:
        need(args.zip.is_file() and not args.zip.is_symlink(), 'regular file required')
        with args.zip.open('rb') as f:
            result = review(f, args.sha256, args.request, args.approval)
        sys.stdout.buffer.write(encode(result))
    except (ValueError, KeyError, IndexError, TypeError, StopIteration, OSError,
            zipfile.BadZipFile, RuntimeError, OverflowError) as exc:
        cli.exit(1, f'REJECT {type(exc).__name__}: {exc}\n')


if __name__ == '__main__':
    main()
