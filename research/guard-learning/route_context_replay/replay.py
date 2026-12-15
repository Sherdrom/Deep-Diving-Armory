"""Read-only, zero-readout replay of an independently pinned W107 two-L diagnostic."""
import argparse
from pathlib import Path
import re
import struct
import sys
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT/name) for name in
                ('validation_context', 'route_context', 'route_context_trial', 'native_eval')]
import audit
import alignment as aln
import branch
import diagnostic
import evalspec
from branch import head
from alignment import decode, encode, fields, key, need, same, sha

EXPECTED = {'a': (346, 217), 'b': (348, 219)}
TOL = 2e-12
ARCHIVES = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'


def parents(draft, root):
    """The evaluation packets have no optimizer. Never synthesize it from packet weights."""
    for lane,(number,step) in EXPECTED.items():
        pub = draft['lanes'][lane]['published']
        need(re.fullmatch(r'resident-finished-%04d-[0-9a-f]{16}\.json' % number, pub['file'])
             and pub['step'] == step, 'wrong publication for '+lane)
    # Reuse the original publication/ZIP/member pins and b.previous == a full reference.
    diagnostic.chain(draft, root)
    result = {}
    for lane,(number,step) in EXPECTED.items():
        pub = draft['lanes'][lane]['published']
        f = evalspec.load(root/pub['file'], pub['pin'])
        path = root/f['archive']['file']
        need(path.is_file() and not path.is_symlink(), 'publication path')
        with zipfile.ZipFile(path) as z:
            def read(name, pin):
                need(z.namelist().count(name)==1, 'ambiguous publication member')
                data = z.read(name)
                need(sha(data)==pin, 'publication member digest')
                value = decode(data)
                need(encode(value)==data, 'publication encoding')
                return value
            receipt = read('evidence/receipt.json', pub['receipt'])
            cp = read(f['member'], pub['state'])
        head.restore(cp, pub['state'])
        same(f['head'], dict(state=pub['state'], model=cp['policy'], step=cp['step'],
                             cursor=cp['cursor']), 'published state')
        count = number-f['authorization']['firstBatch']+1
        fields(receipt, 'publication receipt', status='PASS_RESIDENT_TRAINING', request=f['request'],
               parent=f['previous']['state'], authorization=f['authorization'], officialUpdates=count,
               privateHead=pub['state'])
        same(receipt['training']['parent'], f['head'], 'publication receipt head')
        need(cp['step']==step==f['previous']['step']+count and cp['policy']==pub['model']
             and 793<=cp['cursor']<2**44, 'parent identity')
        result[lane] = cp
    return result


def extensions(cp, pin):
    narrow = branch.attach(cp, pin, width=8)
    wide = branch.widen(narrow, 16)
    need(wide['previous']==key(narrow), 'widen lineage')
    versions = {}
    for b in (narrow, wide):
        n = b['width']
        data = encode(b)
        versions[str(n)] = b
        versions[str(n)+'Reloaded'] = branch.restore(data, sha(data), pin)
        for item in (b, versions[str(n)+'Reloaded']):
            need(encode(item)==data and encode(item['base'])==encode(cp) and item['anchor']==pin
                 and item['updates']==0 and not any(item['theta'][8*n:]) and not any(item['velocity']),
                 'nonzero or substituted extension')
    return versions


def bits(scores, probs, best, draw):
    """Compare all binary64 values including signed zero, not rounded display text."""
    chosen, likelihood = head.pick(probs, best, draw)
    numbers = [*scores, *probs, likelihood]
    return struct.pack('>iiii%dd' % len(numbers), len(scores), len(probs), best, chosen, *numbers)


def compare(cp, variants, rows, mask, reach, draw):
    need(reach is not None, 'missing observed column')
    before = encode([rows,mask,reach])
    scores, probs, best, _ = head.forward(cp['model'], rows, mask)
    reference = bits(scores, probs, best, draw)
    hidden = {}
    for name,b in variants.items():
        for supplied in (True, False):
            s,p,g,h = branch.evaluate(b, rows, mask, reach if supplied else None)
            need(bits(s,p,g,draw)==reference, 'Python drift '+name+(' present' if supplied else ' absent'))
            if supplied:
                need(h is not None and len(h)==len(rows) and all(len(v)==b['width'] for v in h),
                     'context path not evaluated')
                hidden[name] = h
            else:
                need(h is None, 'missing-column fallback')
    same(hidden['8'], [r[:8] for r in hidden['16']], 'widened prefix')
    for name in ('8','16'):
        same(hidden[name], hidden[name+'Reloaded'], 'restored hidden values')
    need(before==encode([rows,mask,reach]), 'changed model inputs')
    return best, head.pick(probs,best,draw)[0], sha(reference)


def replay_round(job, packet, cp, variants, events, raw, side, approved):
    """Join the exact call, source line, sampled action and side row the independent audit accepted."""
    game = job['episode']
    ids, graph, calls, end, seal = aln.host(game, events)
    layout = aln.Graph(graph)
    stats = {seat:aln.counters() for seat in aln.SEATS}
    ranks = aln.runtime(game, ids, raw, end, stats)
    need(len(calls)==len(ranks)==len(side)==approved['totals']['requests'], 'ticket coverage')
    same(approved['episode'], game, 'wrong audited round')
    same(packet, evalspec.packet(game, job['ordinal'], dict(model=cp['policy'],step=cp['step']),
                                 cp['model']), 'not the published six-column packet')
    same(key(packet),job['packet'],'packet pin')
    joined, trace = [], []
    for n,(rank,call,item) in enumerate(zip(ranks,calls,side)):
        ticket, rows, legal = rank['ticket'],rank['rows'],rank['legal']
        mask, sample = call['mask'],call['sample']
        link = dict(line=n+1, input=rank['line'], proposal=call['proposal'], choice=call['choice'],
                    ticket=ticket, sample=key(sample), column=key(item))
        tag = f'{game} reach:{n+1} runtime:{rank["line"]} proposal:{call["proposal"]}'
        try:
            same(call['ticket'], ticket, 'host ticket')
            same(mask, [True]*len(rows), 'legal mask')
            reach = list(map(float,item['reach']))
            same(dict(item,reach=reach),dict(ticket,schema='route-reach6-side/1',ordinal=n+1,
                 graph=layout.stamp,reach=layout.column(rank['origin'],legal,rows)), 'same-tick context')
            need('scores' in sample and 'probabilities' in sample, 'missing native scores or probabilities')
            need(sample['draw']==aln.draw_at(game,n), 'wrong evaluation draw')
            actual, errors = evalspec.score(packet,n,rows,mask,sample)
            need(max(errors)<=TOL, 'native tolerance')
            greedy, selected, digest = compare(cp, variants, rows, mask, reach, sample['draw'])
            # Residual.Evaluate uses the first strict maximum. HotPolicy only emits
            # the sampled index, never the scorer's greedy field.
            inferred = max((i for i,ok in enumerate(mask) if ok),
                           key=sample['scores'].__getitem__, default=-1)
            same(greedy, inferred, 'greedy from native scores')
            same(selected, actual, 'sampled action')
            target = legal[selected] if selected>=0 else 0
            same([rank['target'],call['target']], [target,target], 'native target')
        except (KeyError, IndexError, TypeError, ValueError, OverflowError) as err:
            raise ValueError(f'{tag}: {err}') from err
        joined.append(link)
        trace.append(dict(**link, k=len(rows), mask=key(mask), counter=n, draw=sample['draw'],
                          greedy=greedy, sampled=selected, target=target, pythonBits=digest,
                          scoreError=errors[0], probabilityError=errors[1]))
    same(key(joined),approved['joined'],'different audited ticket sequence')
    same(sum(r['k'] for r in trace),approved['totals']['candidates'],'candidate coverage')
    return dict(episode=game, seed=approved['seed'], domain=packet['domain'], packet=key(packet),
                graph=layout.stamp, side=seal['sha'], joined=key(joined), tickets=trace,
                **{k:approved['totals'][k] for k in ('requests','candidates','empty','forced','multi',
                                                   'noRankReturns','resumed')})


def lane_report(z, request, draft, lane, cp, approved):
    folder = f'output/{lane}/'
    pub = draft['lanes'][lane]['published']
    table = request['table'][lane]
    jobs = z.by_digest(folder,table['plan'])['jobs']
    names = table['keys']
    pid = z.get(folder+'result.json')['decisions'][0]['evaluation']['pid']
    streams = audit.raw_rounds(z.lines(folder+'capture/runtime.jsonl'),names)
    hosts = audit.host_rounds(z.lines(folder+'capture/events.jsonl'),names,pid)
    before = encode(cp)
    variants = extensions(cp,pub['state'])
    seals = {k:key(b) for k,b in variants.items()}
    rounds = []
    for i,j in enumerate(jobs):
        packet = z.get(folder+f'packet{i}.json')
        rounds.append(replay_round(j,packet,cp,variants,next(hosts),next(streams),
                      list(z.lines(folder+f'capture/reach{i}.jsonl')),approved['rounds'][i]))
    need(len(rounds)==2 and next(hosts,None) is None and next(streams,None) is None, 'round coverage')
    need(encode(cp)==before and sha(before)==pub['state'] and all(
        encode(b['base'])==before and key(b)==seals[name] for name,b in variants.items()), 'changed state')
    return dict(publication=pub, batch=EXPECTED[lane][0], stateAfter=key(cp), velocity=key(cp['velocity']),
                optimizer=key(cp['optimizer']), cursorBefore=decode(before)['cursor'], cursorAfter=cp['cursor'],
                extensionPins=seals, rounds=rounds,
                multi=sum(rd['multi'] for rd in rounds), candidates=sum(rd['candidates'] for rd in rounds))


def run(path, archive_sha, request, approval, validation, validation_sha, publications):
    for p in (path,validation):
        need(p.is_file() and not p.is_symlink(), 'regular pinned file required')
    supplied = validation.read_bytes()
    need(sha(supplied)==audit.pin(validation_sha),'independent validation SHA')
    with path.open('rb') as stream:
        report = audit.review(stream,archive_sha,request,approval)
        need(encode(report)==supplied, 'independent validation bytes')
        stream.seek(0)
        with zipfile.ZipFile(stream) as bundle:
            z = audit.Evidence(bundle)
            v,e,_,_,_ = audit.check_release(z,request,approval)
            same(z.outer['evidence/receipt.json'],report['receipt'],'changed diagnostic receipt')
            cps = parents(e,publications.resolve(strict=True))
            lanes = {k:lane_report(z,v,e,k,cps[k],report['lanes'][k]) for k in audit.LANES}
        stream.seek(0)
        need(audit.digest(stream)==archive_sha, 'archive changed during replay')
    tickets = [t for l in lanes.values() for r in l['rounds'] for t in r['tickets']]
    need(len(tickets)==report['totals']['requests'], 'total requests')
    covered = all(lane['candidates'] for lane in lanes.values())
    sources = [Path(m.__file__).resolve() for m in (audit,aln,branch,head,diagnostic,evalspec)]
    sources.append(HERE/'replay.py')
    return dict(schema='route-context-replay/1', status='MATCH' if covered else 'INSUFFICIENT_COVERAGE',
                scope='OBSERVATION_ONLY', zip=archive_sha, request=request, approval=approval,
                validation=validation_sha, receipt=report['receipt'], api=report['api'], lanes=lanes,
                sources={str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in sources},
                requests=len(tickets), candidates=report['totals']['candidates'], multi=report['totals']['multi'],
                sampledDifferentFromGreedy=sum(t['sampled']!=t['greedy'] for t in tickets),
                python=dict(binary64Exact=True if tickets else None, widths=[8,16], modes=['observed','absent'],
                            reloaded=True, comparisons=8*len(tickets)),
                native=dict(tolerance=TOL, maskExact=True if tickets else None, sampledIndexExact=True if tickets else None,
                            greedyRecorded=False, greedyCheck='first maximum from recorded scores and mask',
                            maxScoreError=max((t['scoreError'] for t in tickets if t['k']),default=None),
                            maxProbabilityError=max((t['probabilityError'] for t in tickets if t['k']),default=None)),
                trainingDraws=0, updates=0, training=False, authorized=False, trainable=False,
                trainingEligible=False, holdout=False)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ('zip','sha256','request','approval','validation','validation_sha'):
        cli.add_argument(name,type=Path if name in ('zip','validation') else str)
    cli.add_argument('--publications', type=Path, default=ARCHIVES, help='root of both pinned resident publications')
    a = cli.parse_args(argv)
    try:
        result = run(a.zip,a.sha256,a.request,a.approval,a.validation,a.validation_sha,a.publications)
        sys.stdout.buffer.write(encode(result))
        return 0 if result['status']=='MATCH' else 2
    except (ValueError,TypeError,KeyError,IndexError,StopIteration,OverflowError,RuntimeError,
            zipfile.BadZipFile,OSError) as exc:
        cli.exit(1,f'REJECT {type(exc).__name__}: {exc}\n')


if __name__ == '__main__':
    sys.exit(main())
