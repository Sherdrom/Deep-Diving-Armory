"""Read-only pair admission, counter accounting, and independent gradient verification."""
import math
import sys
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from records import LIB, parent, audit, need, key, sha, checked, encode, parse, readonly, match, lines, sample
from oracle import forward


def read(name):
    return parse((ROOT/(name+'.json')).read_bytes())


def sealed():
    design = read('design')
    for name,pin in design['fixed'].items():
        checked((ROOT/name).read_bytes(),pin)
    return design


def package(design):
    name = design['name']
    paths = [ROOT.parent/name, LIB/name]
    src = next((x for x in paths if x.is_file() and not x.is_symlink()), None)
    need(src is not None, 'capture missing',name)
    checked(src.read_bytes(), design['zip'])
    return src


def inspect_pair(design):
    spec = read('code/scope')
    cp = parent(spec)
    src = package(design)
    with ZipFile(src) as z:
        need(len(set(z.namelist())) == len(z.namelist()), 'duplicate')
        def get(path):
            return z.read('evidence/'+path)
        need(get('audit/scope.json') == (HERE/'scope.json').read_bytes()
             and get('audit/records.py') == (HERE/'records.py').read_bytes(), 'different scope or reader')
        for f in ('source/bridge.py','policy110/head.py','probe109/policy.json'):
            need(get(f) == (ROOT/'deps'/f).read_bytes(), 'bridge provenance', f)
        sys.path.insert(0,str(ROOT/'deps/source'))
        import bridge
        data = audit(get, spec)
        need(get('audit/result.json') == encode(data), 'pre-archive vs ZIP')
        bind = parse(get('native/bindings.json'))
        tree = parse(get('chain/lineage.json'))
        need(tree['links'][-1]['state'] == cp and
             tree['links'][-1]['update']['archive'] == spec['parent']['zip'], 'ancestor')
        stats, terms, per, alt, errs = [], [], [], [], [0.]
        for i,u in enumerate(data['slots']):
            unit = 'native/P'+str(i+1)+'/'
            w, end = [parse(get(unit+f+'.json')) for f in ('watch','finish')]
            need(w['exit'] == 0 and not w['fault'] and w['gone'] is True and
                 w['waitPid'] == w['pid'] == end['pid'] == u['pid'] and w['deleted'] is end['deleted'] is True
                 and end['absent']['procErrno'] == 3 and end['baseline'] == parse(get('native/P1/finish.json'))['baseline']
                 and w['trust'] == end['baseline']['trust'], 'cleanup',i)
            ev = lines(get(unit+'events.jsonl'))
            rt = lines(get(unit+'runtime.jsonl'))
            local = []
            for k,t in enumerate(u['terms']):
                # Jointly consumed at the raw choice. Never filter on closure or later delivery.
                pos = cp['cursor']+k*2+i
                env = rt[t['input']-1]['data']
                rows = parse(env['wire'])['packet']['rows']
                xs = [x['values'] for x in rows]
                proposal = ev[t['choice']-2]['data']
                action = ev[t['choice']-1]['data']
                mask = proposal['mask']
                obs = proposal['sample']
                need(t['binding'] == sha(env['wire'].encode()) == action['ticket']['binding'] and
                     pos == obs['counter'] == t['counter'] and obs['policy'] == cp['policy'] and
                     all(mask) and len(mask) == len(xs), 'gradient inputs',i,k)
                first, draw, gradient = sample(cp['model'], xs, mask, pos)
                other, draw2, jac = forward(cp['model'], xs, mask, pos)
                need(first['index'] == other['index'] == t['index'] == action['index'] and
                     draw == draw2 == obs['draw'], 'behavior',pos)
                errs.extend([match(first,obs['evaluation']),match(other,first),match(jac,gradient)])
                local.append(gradient)
                alt.append([u['reward']*g/2 for g in jac])
                terms.append(dict(t, gradient=gradient))
            signed = [u['reward']*math.fsum(g[d] for g in local) for d in range(64)]
            stats.append({k:v for k,v in u.items() if k!='terms'})
            per.append(dict(stats[-1],signed=signed,start=cp['cursor'],next=data['next'],stride=2,
                            empty=sum(t['candidates']==0 for t in u['terms']),
                            forced=sum(t['candidates']==1 for t in u['terms']),unissued=u['draws']-u['issued']))
        grad = [math.fsum(e['signed'][j] for e in per)/2 for j in range(64)]
        ref = [math.fsum(x[j] for x in alt) for j in range(64)]
        match(ref,grad)
        signal = any(x['multi'] for x in stats)
        need(signal or not any(grad), 'no multi')
        source = (bridge.source(lambda f:get('native/'+f),cp,tree,design['zip'],False) if signal else None)
        anchors = dict(archive=design['zip'],batch=spec['batch'],step=cp['step'],policy=cp['policy'],
                       source='native',anchor=key(cp),records=spec['records'],games=spec['games'],
                       next=data['next'],grant=spec['pins']['bindings'],**spec['pins'])
        independent = dict(source=source, ordered=bind['entries'], stats=stats,
                           retirement=bind['retirement'], audit=key(data), collection=data['collection'],
                           jacobianError=max(errs), reference=ref, gradientError=match(ref,grad), denominator=2)
        full = dict(denominator=2,feedback='SIGNAL' if signal else 'SKIP',gradient=grad,
                    start=cp['cursor'],next=data['next'])
        proof = dict(binding=dict(anchors,independent=key(independent)),full=full,terms=terms,perEpisode=per)
    return cp, independent, proof, ref


def expected(cp, full):
    # Non-executable predictions, independently checked against the one admitted step.
    if full['feedback'] == 'SKIP':
        return dict(step=cp['step'],cursor=full['next'],velocity=cp['velocity'],theta=cp['model']['theta'],
                    checkpoint=key(dict(cp,cursor=full['next'])),model=cp['policy'])
    velocity = [math.fsum([g, v*.5]) for v,g in zip(cp['velocity'],full['gradient'])]
    theta = [math.fsum([v*.24,w]) for v,w in zip(velocity,cp['model']['theta'])]
    m = dict(cp['model'],step=cp['step']+1,parent=cp['policy'],theta=theta)
    new = dict(cp,model=m,step=m['step'],previous=key(cp),policy=key(m),velocity=velocity,cursor=full['next'])
    return dict(step=m['step'],cursor=full['next'],velocity=velocity,theta=theta,model=key(m),checkpoint=key(new))


def intent(design, independent, proof, exp):
    return dict(design=key(design), ordered=independent['ordered'], proof=key(proof),
                audit=key(independent),binding=proof['binding'],expected=key(exp),
                gradient=key(proof['full']['gradient']),velocity=key(exp['velocity']),theta=key(exp['theta']),
                model=exp['model'],checkpoint=exp['checkpoint'],cursor=exp['cursor'],step=exp['step'])


def load_child(cp, full, exp, ref):
    n = exp['step']
    m = read('model-'+str(n))
    child = read('state-'+str(n))
    need(key(m)==child['policy']==exp['model'] and child['model']==m and key(child)==exp['checkpoint']
         and child['step']==m['step']==n and child['cursor']==full['next']==exp['cursor']
         and cp['optimizer']==child['optimizer'] and child['seed']==110 and cp['model']['base']==m['base'],
         'child identity')
    sys.path.insert(0,str(ROOT/'deps/source'))
    import bridge
    bridge.head.restore(child,key(child))
    if full['feedback']=='SKIP':
        need(child==dict(cp,cursor=full['next']), 'SKIP momentum')
        return dict(changed=0,step=n,model=key(m),state=key(child),cursor=child['cursor'])
    need(child['previous']==key(cp) and m['parent']==cp['policy'] and n==cp['step']+1, 'two parents')
    per = [x/2+y for x,y in zip(cp['velocity'],ref)]
    check = [x+y*.24 for x,y in zip(cp['model']['theta'],per)]
    delta = [a-b for a,b in zip(m['theta'],cp['model']['theta'])]
    return dict(changed=sum(d!=0 for d in delta),step=n,model=key(m),state=key(child),cursor=child['cursor'],
                gradientError=match(ref,full['gradient']),velocityError=match(per,child['velocity']),
                thetaError=match(check,m['theta']),l2=math.sqrt(math.fsum(d*d for d in delta)),
                maximum=max(map(abs,delta)),oldVelocity=key(cp['velocity']),velocity=key(child['velocity']))


def verify():
    design = sealed()
    cp, independent, proof, ref = inspect_pair(design)
    exp = expected(cp,proof['full'])
    match(independent,read('independent'))
    match(proof,read('optimizer-proof'))
    need(exp==read('expected') and intent(design,independent,proof,exp)==read('intent'), 'precommit')
    result = load_child(cp,proof['full'],exp,ref)
    need(result==read('reload'), 'reload proof')
    checked_output(design, result)
    return (ROOT/'receipt.json').read_bytes()


def checked_output(design,result):
    receipt = read('receipt')
    claim, spent, repeat = read('claim'),read('spent'),read('reentry')
    spec = read('code/scope')
    for f,h in receipt['files'].items():
        checked((ROOT/f).read_bytes(),h)
    need(claim['intent']==key(read('intent')) and claim['design']==key(design)
         and claim['batch']==spec['batch'] and claim['binding']==read('intent')['binding']
         and spent['claim']==key(claim) and repeat==dict(cached=key(spent),updates=0,consumed=0,forwards=0)
         and receipt['reentryUpdates']==0 and receipt['activeAuthorization'] is False, 'duplicate guard')
    need(receipt['model']==spent['model']==result['model'] and receipt['checkpoint']==spent['checkpoint']==result['state']
         and receipt['cursor']==result['cursor']==spent['cursor'] and receipt['updates']==spent['updates']==int(
             read('optimizer-proof')['full']['feedback']=='SIGNAL') and receipt['source']==design['zip']
         and receipt['plan']==spec['pins']['plan'] and receipt['grant']==spec['pins']['bindings']
         and receipt['proof']==key(read('optimizer-proof')) and receipt['previous']==spec['parent']['state']
         and receipt['parent']==spec['parent']['model'] and receipt['stats']==read('independent')['stats']
         and receipt['denominator']==2, 'receipt')


if __name__ == '__main__':
    sys.addaudithook(readonly)
    if sys.argv[1:] == ['reload']:
        cp = parent(read('code/scope'))
        full = read('optimizer-proof')['full']
        ref = read('independent')['reference']
        sys.stdout.buffer.write(encode(load_child(cp,full,read('expected'),ref)))
    else:
        need(not sys.argv[1:], 'verify arguments')
        sys.stdout.buffer.write(verify())
