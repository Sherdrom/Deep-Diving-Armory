"""Offline timing diagnostics. Never imports a worker, grant, broker or optimizer."""
import hashlib
import json
from pathlib import Path
import statistics as st
import sys
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from setup_audit import KINDS, check, phases, need

ROOT = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PAST = (
    ('A-en2b1fd1fad719','5c7c0fbdc452b7760e8944e50a778989b26294ac941111119568cf2eb40acd3c',
     '31fb0b7eac9566c6d465894bd7262d68017c744d06cd16b57667fd858d4994f7'),
    ('B-en8d52a510ae08','23d8d4e4eab79e2a4866d86be35912003ecd44cd3ac3ec14707c43c10e90f6f5',
     '404c38f97b3c8900cad638851366ee603326da63ca3f6b385f9fdcc6722f66b3'))
PREFIXES = tuple(('{"kind":"'+kind+'"').encode() for kind in KINDS)
METRICS = ('setup','script','selection','mapLoad','stage')
DETAILS = ('vessel','native','firstGC','finalizers','secondWindow','gcWindow','other',
           'prePlacement','placement')


def archive(i):
    label, pin, _ = PAST[i]
    fn = ROOT/('resident-quad-'+label+'.zip')
    h = hashlib.sha256()
    with fn.open('rb') as f:
        for block in iter(lambda:f.read(1 << 20),b''):
            h.update(block)
    need(h.hexdigest() == pin,'archive '+label)
    return ZipFile(fn)


def timing_rows(f, count):
    # Emit writes compact kind-first JSON. Reject missing or surplus phase records.
    selected = [(n,json.loads(line)) for n,line in enumerate(f,1) if line.startswith(PREFIXES)]
    need(len(selected) == len(KINDS)*count, 'incomplete timing stream')
    for i in range(count):
        rows = selected[len(KINDS)*i:len(KINDS)*(i+1)]
        yield [r for _,r in rows], {r['kind']:n for n,r in rows}


def stats(rows, metrics):
    need(rows,'empty sample')
    return dict(n=len(rows), **{k:dict(mean=round(st.mean(r[k] for r in rows),6),
                median=round(st.median(r[k] for r in rows),6)) for k in metrics})


def baseline():
    all_rows = []
    for i, (tag,_,receipt) in enumerate(PAST):
        with archive(i) as z:
            raw = z.read('evidence/receipt.json')
            need(hashlib.sha256(raw).hexdigest() == receipt,'receipt '+tag)
            r = json.loads(raw)
            workers = r['measurements']['workers']
            need(r['status'] == 'PASS_PRIVATE_ENDURANCE' and
                 [w['slot'] for w in workers] == ['a','b'],'old verdict')
            for w in workers:
                games = w['games']
                need(len(games) == 25,'old count')
                with z.open('evidence/run/output/'+w['slot']+'/capture/events.jsonl') as f:
                    for j,(events,lines) in enumerate(timing_rows(f,25)):
                        t = phases(events,j)
                        g = games[j]
                        need(g['index'] == j and g['game'] == t['game'] and w['pid'] == t['pid']
                             and all(g['mono'][e['kind']] == e['mono'] and
                             g['lines'][e['kind']] == lines[e['kind']] for e in events
                             if e['kind'] != 'script_open') and
                             all(abs(t[k]-g[k]) < 1e-9 for k in ('setup','mapLoad')), 'receipt clocks')
                        all_rows.append(t)
    need(len({t['game'] for t in all_rows}) == 100,'game count')
    return dict(all=stats(all_rows,METRICS), first=stats(all_rows[::25],METRICS),
                later=stats([t for t in all_rows if t['index']],METRICS),
                pumps=sorted({r['pumps'] for r in all_rows}),
                stageWorlds=sorted({r['worlds'] for r in all_rows}))


def comparison(samples):
    need(len(samples)==20 and len({r['game'] for r in samples}) == 20 and
         len({r['pid'] for r in samples}) == 4,'unique twenty')
    for pid in {r['pid'] for r in samples}:
        worker = [r for r in samples if r['pid']==pid]
        need([r['index'] for r in worker] == list(range(5)) and
             len({(r['phase'],r['slot'],r['game'].rsplit('-',2)[0]) for r in worker}) == 1,
             'worker series')
    keys = METRICS+DETAILS
    diffs = []
    for i in range(5):
        turns = [r for r in samples if r['index']==i]
        test = [r for r in turns if r['assignedFast']]
        control = [r for r in turns if not r['assignedFast']]
        need(len(test)==len(control)==2,'two per arm')
        diffs.append(dict(index=i,**{k:round(st.mean(t[k] for t in test)-
                           st.mean(t[k] for t in control),6) for k in keys}))
    def by_arm(rows):
        return dict(assignedSingle=stats([r for r in rows if r['assignedFast']],keys),
                    assignedDouble=stats([r for r in rows if not r['assignedFast']],keys))
    return dict(first=by_arm([r for r in samples if not r['index']]),
                later=by_arm([r for r in samples if r['index']]),
                fallbacks=sum(r['assignedFast'] and not r['single'] for r in samples),
                singleMinusDoubleByIndex=diffs, samples=samples)


def compare(args):
    need(len(args) in (2,4), 'one quad or two pairs')
    samples = []
    for mode, root in zip(args[::2],args[1::2]):
        need(mode in ('0','1'), 'phase')
        for slot in ('abcd' if len(args)==2 else 'ab'):
            with (Path(root)/'output'/slot/'capture/events.jsonl').open('rb') as f:
                for i,(ev,lines) in enumerate(timing_rows(f,5)):
                    row = check(ev,i,int(mode))
                    need(row['slot'] == slot,'worker slot')
                    samples.append(dict(row,lines=lines))
    return comparison(samples)


if __name__ == '__main__':
    if sys.argv[1:] == ['baseline']:
        result = baseline()
    elif sys.argv[1:2] == ['compare']:
        result = compare(sys.argv[2:])
    else:
        raise SystemExit('baseline | compare PHASE RUN [PHASE OTHER_RUN]')
    print(json.dumps(result,sort_keys=True,allow_nan=False,indent=2))
