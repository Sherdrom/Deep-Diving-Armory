"""Immutable original streams -> verified consumption, using the pinned 130-V reader primitives."""
import hashlib
import io
import os
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

LIB = Path.home() / 'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
BASE = LIB / 'native-pair-130V-S062jZVa.zip'
if hashlib.sha256(BASE.read_bytes()).hexdigest() != '5542fe87a1b332307788e0b0a2ad7bb7ef721c6bf0bd34c171ca154804d9bff5':
    raise ValueError('frozen reader archive')
sys.path.insert(0, str(BASE) + '/' + BASE.stem + '/code')
from frozen import require as need, key, sha, encode, parse, readonly, lines, match
from intake import single, terminal, runtime
from pair import clock, sample

ELIGIBLE = dict(declared=True, sandbox=True, clients=0, manager=True, bots='Normal',
                member=False, mode='outside-crew')


def checked(blob, digest):
    need(sha(blob) == digest, 'pin', digest, sha(blob))
    return blob


def parent(spec):
    ref = spec['parent']
    path = LIB / ref['name']
    with ZipFile(io.BytesIO(checked(path.read_bytes(), ref['zip']))) as z:
        def read(name, tag):
            blob = z.read(ref['root'] + '/' + name + '.json')
            return parse(checked(blob, ref[tag]))
        step = spec['step']
        cp = read('state-' + str(step), 'state')
        model = read('model-' + str(step), 'model')
        read('optimizer-proof', 'proof')
        read('receipt', 'receipt')
    need(key(cp) == ref['state'] and cp['policy'] == key(model) == ref['model']
         and cp['model'] == model and cp['seed'] == 110 and cp['cursor'] == spec['start']
         and cp['step'] == model['step'] == step and 2 <= step < 2**31-1
         and len(model['theta']) == len(cp['velocity']) == 64
         and cp['optimizer'] == dict(rate=.24, momentum=.5, name='momentum-ascent/1', outputOnly=2),
         'parent')
    return cp


def link(events, order, header, i):
    picks = []
    indices = []
    for k, ln in enumerate(order):
        req, res, prop, chose = events[ln-1:ln+3]
        ticket = chose['data']['ticket']
        pos = clock(header['start'], i, k)
        need([x['kind'] for x in (req, res, prop, chose)] ==
             ['life_request', 'reservation', 'proposal', 'choice'] and
             all(x['tick'] == ticket['frame'] for x in (req, res, prop, chose)) and
             res['data'] == dict(batch=header['batch'], slot=i, k=k, counter=pos, ticket=ticket,
                                 **header['parent']), 'reserve before choice', i, k, ln)
        p, c = prop['data'], chose['data']
        s = p['sample']
        need(ticket == p['ticket'] == s['ticket'] and ticket['game'] == header['jobs'][i]
             and ticket['seat'] == 'h'+str(req['data']['slot']) and ticket['seq'] == req['data']['seq']
             and s['counter'] == pos and s['policy'] == header['parent']['model']
             and c['n'] == k+1 and c['source'] == 'sampled-residual'
             and c['target'] == s['target'] and s['index'] == s['evaluation']['index'] == c['index']
             and s['probability'] == s['evaluation']['probability'] and p['mask'] is not None,
             'ticket', i, k, ln)
        indices.extend(range(ln, ln+3))
        picks.append((ticket, s, c, p['mask'], ln+3))
    need(indices == [n for n,x in enumerate(events) if x['kind'] in
                     ('reservation','proposal','choice','reserve','reserved','neural')], 'extra choice')
    return picks


def unit(read, cp, plan, jobs, receipt, bindings, h, i):
    game = h['jobs'][i]
    e = bindings['entries'][i]
    u = receipt['units'][i]
    name = 'P'+str(i+1)
    need(e['folder'] == name and e['slot'] == i and e['episode'] == game, 'folder', i)
    def file(k, path):
        return checked(read('native/'+name+'/'+path), e[k])
    ep, rd, rc, ack = [parse(file(k, f+'.json')) for k,f in
                       [('record','episode'), ('round','round1'), ('receipt','receipt'), ('accepted','accepted')]]
    ev = lines(file('events', 'events.jsonl'))
    rt = lines(file('runtime', 'runtime.jsonl'))
    for channel in ('route_inputs','ranks','actions','closure','starts','switches','positions','senses'):
        need(lines(read('native/'+name+'/'+channel+'.jsonl')) ==
             [x['data'] for x in rt if x['channel'] == channel], 'sidecar',i,channel)
    spent = parse(file('spent','spent.json'))
    pid = rc['pid']
    need(u['receipt'] == ack['receipt'] == e['receipt'] and rc['record'] == e['record']
         and rc['batch'] == receipt['freeze'] and rc['plan'] == spent['plan'] == key(plan)
         and rc['process'] is True and rc['ordinal'] == i and rc['status'] == 'PASS'
         and rc['boot'] == rc['starts'] == 1 and rc['activeTablesEmpty'] is True
         and len(rc['episodes']) == 1 and rc['episodes'][0]['clearedTables'] is True
         and rc['episodes'][0]['game'] == game and rc['episodes'][0]['record'] == e['round']
         and all(x['authorized'] is False and x['updates'] == 0 for x in (ep, rd, rc)), 'signed unit', i)
    need(ep['schema'] == 'ordered-six-striped/1' and ep['source'] == 'native-development'
         and ep['checkpoint'] == key(cp) and ep['model'] == cp['policy'] and ep['step'] == cp['step']
         and ep['stride'] == 2 and ep['slot'] == i and ep['seed'] == 110 and ep['start'] == cp['cursor']
         and ep['episode'] == rd['episode'] == game and ep['batch'] == rd['pair'] == plan['batch']
         and pid == ep['pid'] == rd['pid'] == ev[0]['pid'] == receipt['schedule']['created'][i]['pid']
         and rd['arm'] == 'L' and ep['evidence'] == {k:e[k] for k in ('events','round','runtime')},
         'record', i)
    bound = single(ev,'binding')['data']
    need(bound == rd['binding'] and bound['job'] == rd['job'] == key(plan['jobs'][i])
         and bound['deployment'] == key(jobs[i]) and bound['plan'] == key(plan)
         and bound['permit'] == bindings['permit'] and bound['source'] == 'sampled-residual'
         and bound['ordinal'] == bound['slot'] == i and bound['step'] == cp['step']
         and bound['state'] == key(cp) and bound['model'] == cp['policy'] and bound['cursor'] == cp['cursor']
         and bound['episode'] == game and bound['batch'] == plan['batch'] and not bound['authorized']
         and ev[0]['kind'] == 'boot' and 'fixture' not in ev[0]['data']
         and ev[0]['data']['sha'] == '75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62'
         and ev[0]['data']['entry'] == rc['entry'] and jobs[i]['build'] in
         {m['sha'] for m in single(ev,'content')['data']['mods']} and ev[-1]['kind'] == 'done'
         and ev[-1]['data']['authorized'] is False and ev[-1]['data']['updates'] == 0
         and ev[-1]['data']['requests'] == rc['draws'], 'loaded identities', i)
    stage = single(ev,'stage')
    ids = stage['data']['ids']
    last, order = terminal(ev, pid, game, ids)
    T = last['ticks']
    polls = [(ln,x) for ln,x in enumerate(ev,1) if x['kind'] == 'eligibility']
    need(len(polls) == T+1 and all(x['data'] == ELIGIBLE and x['tick'] == t and
         x['worlds'] == stage['worlds']+t and x['game'] == game for t,(_,x) in enumerate(polls)),
         'eligibility', i)
    off = next(j for j,x in enumerate(ev) if x['kind']=='binding')
    reward = 1 if last['win'] else -1
    need(last['line'] == ep['terminalLine'] and rd['verdict'] == ep['verdict']
         and rd['verdict']['complete'] is True and rd['verdict']['line']+off == last['line']
         and rd['verdict']['ticks'] == T and rd['verdict']['win'] is last['win'] and off == ep['eventOffset']
         and [n+off for n in ep['verdict']['samples']] == last['polls'] and ids == ep['actors']
         and ep['reward'] == reward, 'first endpoint', i)
    decisions = link(ev, order, h, i)
    items, proof = runtime(h, i, ids, rt, decisions, last, single(ev,'graph')['data'])
    new = [(a,r) for a,r in items if a['kind']=='new']
    n = len(new)
    need(n == rc['draws'] == ep['count'] == len(ep['requests']) == len(decisions) == len(proof['lines'])
         and len(ep['executions']) == len(proof['ledger']) and all(
             all(x[f] == v for f,v in z.items()) for x,z in zip(ep['executions'],proof['ledger'])),
         'execution ledger', i)
    idx = {(x['seat'], x['seq']): x for x in ep['executions']}
    terms, errors = [], [0.]
    for k, ((a,r), q, loc) in enumerate(zip(new, ep['requests'], proof['lines'])):
        ch, row = loc['choiceE'], loc['inputR']
        rank = rt[row]['data']
        action = idx.get((a['seat'], a['seq'])) if a['legal'] else None
        need(decisions[k][0] == q['ticket'] and a['counter'] == cp['cursor']+i+2*k
             and polls[a['frame']][0] > ch and a['consumed'] is True and all(encode(a[z]) == encode(q[z])
             for z in ('legal','rows','mask','counter','slot','call','k','frame','seat','seq','issued','consumed'))
             and rank['previousSeq'] == q['previous'] and rank['room'] == q['origin']
             and q['execution'] == action and (not action or action['source'] == row)
             and q['lines']['input'] == row and q['lines']['choice'] == ch and q['lines']['rank'] == row+1
             and q['lines']['proposal'] == ch-1 and q['lines']['reservation'] == ch-2
             and rt[q['lines']['returned']-1]['channel'] == 'return', 'exported request', i, k)
        result, draw, _ = sample(cp['model'], a['rows'], a['mask'], a['counter'])
        need(q['index'] == result['index'] == r['consumedIndex'] and q['draw'] == r['draw'] == draw
             and q['target'] == r['actual'] == (a['legal'][result['index']] if a['legal'] else 0)
             and q['evaluation'] == r['evaluation'] and q['probability'] == r['evaluation']['probability']
             and q['valid'] is bool(action and action['outcome'] != 'censored' and a['issued']), 'sample', i,k)
        errors.append(match(result, r['evaluation']))
        terms.append(dict(k=k, seat=a['seat'], counter=a['counter'], slot=i, input=row, choice=ch,
                          candidates=sum(a['mask']), index=q['index'], frame=a['frame'], issued=a['issued'],
                          received=action and action['received'], close=action and action['close'],
                          outcome=action and action['outcome'], valid=q['valid'], binding=loc['wire']))
    multi = sum(t['candidates'] > 1 for t in terms)
    need(multi == ep['multi'], 'multis')
    return dict(game=game, pid=pid, slot=i, record=e['record'], receipt=e['receipt'], actors=ids, ticks=T,
                reward=reward, eligibility=T+1, samples=len(last['polls']), endpoint=last['line'],
                draws=n, multi=multi, candidates=sum(t['candidates'] for t in terms),
                bySeat=dict(Counter(x['seat'] for x in terms)), delivered=proof['delivered'],
                issued=sum(bool(x['issued']) for x in terms), closed=proof['closed'], cache=proof['cacheReturns'],
                callbacks=proof['callbacks'], valid=sum(t['valid'] for t in terms), maxError=max(errors),
                terms=terms, peakRSS=rc['peakRSS'])


def audit(read, spec):
    cp = parent(spec)
    pins = spec['pins']
    docs = {k:parse(checked(read('native/'+k+'.json'), digest)) for k,digest in pins.items()}
    p,b,s,r,f = [docs[k] for k in ('plan','bindings','signed','receipt','freeze')]
    approved = docs['approval']
    need(sha(read('source/review.json')) == spec['review'] == approved['review']
         and approved['training'] is False and approved['plan'] == pins['plan']
         and approved['permit'] == pins['permit'] and approved['engineStarts'] == 2
         and approved['retries'] == 0, 'capture approval')
    need(key(cp) == b['state'] == p['state'] and cp['policy'] == b['policy'] == p['model']
         and cp['cursor'] == p['cursor'] and p['seed'] == 110 and p['step'] == cp['step']
         and p['parent'] == cp['model']['parent'] and p['previous'] == cp['previous']
         and read('chain/state.json') == encode(cp) and read('chain/model.json') == encode(cp['model'])
         and sha(read('chain/lineage.json')) == b['lineage'] == p['lineage'], 'loaded parent')
    jobs = parse(checked(read('native/jobs.json'),b['jobs']))
    build = parse(checked(read('build.json'),f['build']))
    need(p['scope'] == 'native' and p['batch'] == spec['batch'] and p['development'] is True
         and p['source'] == 'native-reviewed' and not p['training'] and p['waves'] == [[0,1]]
         and p['delayMs'] == 4000 and f['fixture'] is False and b['schema'] == 'striped-review/1'
         and b['denominator'] == len(b['entries']) == len(p['jobs']) == len(jobs) == 2
         and f['deployment'] == b['jobs'] and f['plan'] == b['plan'] == r['plan'] == pins['plan']
         and r['freeze'] == b['freeze'] == pins['freeze'] and r['permit'] == b['permit'] == f['permit'] == pins['permit']
         and s['hash'] == b['receipt'] == pins['receipt'] and s['bindings'] == pins['bindings'], 'binding')
    need(r['technicalPass'] is True and r['status'] == 'PASS' and r['training'] is False
         and r['accepted'] == r['starts'] == r['boots'] == 2 and r['retries'] == r['prelaunch'] == 0
         and all(d['authorized'] is False and d['trainingEligible'] is True and d['updates'] == 0 for d in (b,r))
         and len(r['units']) == 2 and r['retirement'] == b['retirement']
         and r['schedule']['delta'] >= 4 and len(set(spec['games'])) == 2, 'pair status')
    h = dict(batch=p['batch'], start=p['cursor'], jobs=spec['games'], namespace='striped-audit/1',
             parent=dict(state=key(cp),model=cp['policy']))
    for i,job in enumerate(p['jobs']):
        need(job['episode'] == spec['games'][i] and job['ordinal'] == i and job['arm'] == 'L'
             and b['entries'][i]['record'] == spec['records'][i] and job['model'] == cp['policy']
             and job['pair'] == p['batch'] and job['authorized'] is False
             and job['stream'] == dict(start=p['cursor'],seed=110,slot=i,stride=2)
             and jobs[i] == dict(p['scenario'], episode=job['episode'], build=build['dda'])
             and jobs[i]['seed'] == 27255, 'slot',i)
    slots = [unit(read,cp,p,jobs,r,b,h,i) for i in range(2)]
    counts = [u['draws'] for u in slots]
    used = sorted(t['counter'] for u in slots for t in u['terms'])
    boundary = cp['cursor']+2*max(counts)
    holes = sorted(set(range(cp['cursor'],boundary))-set(used))
    retire = b['retirement']
    need(len(set(used)) == len(used) == r['draws'] and slots[0]['pid'] != slots[1]['pid']
         and retire['committed'] is False and retire['start'] == p['cursor'] and retire['batch'] == p['batch']
         and retire['used'] == used and retire['skipped'] == holes and retire['next'] == boundary
         and retire['counts'] == counts and retire['multi'] == [x['multi'] for x in slots]
         and sum(u['ticks'] for u in slots) == r['frames'], 'striped cursor')
    return dict(schema='native-pair-audit/1', source=key(spec), batch=p['batch'], parent=h['parent'],
                slots=slots, denominator=2, counts=counts, used=used, skipped=holes, next=boundary,
                collection=dict(stage=parse(read('stageCost.json'))['seconds'], build=parse(read('buildCost.json'))['seconds'],
                                seconds=r['seconds'], throughReview=s['elapsed'], peakUpper=r['meters']['peakUpper'],
                                samplePeak=r['meters']['samplePeak'], pressure=r['meters']['decisions'],
                                stagger=r['schedule']['delta'], overlap=r['advanceOverlap']))


if __name__ == '__main__':
    sys.addaudithook(readonly)
    root = Path(sys.argv[1])
    sys.stdout.buffer.write(encode(audit(lambda f:(root/f).read_bytes(),parse(Path(sys.argv[2]).read_bytes()))))
