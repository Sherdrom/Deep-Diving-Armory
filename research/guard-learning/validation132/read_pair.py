"""Disposable, read-only native evidence decoder. No access to the transaction writer."""
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
from zipfile import ZipFile

LIB = Path.home() / 'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
READER = ('probe131-pass-20261215-z3hl53ld.zip',
          '6a36fc6bffbd6486d2416053c8214c54db0538cf947aa5a4244a4d533cc7d402')
SRC = '9416a4835990b9a6543a9e164f410a0e22ce0a5492e8c2e5591ca19752e27afa'
PRIMITIVES = dict(frozen='a73a5862e8889b8db1c1d6eb030596bce4d14a7cf054370d9e476ea8cd04e88c',
                  intake='58a9ac6754bc1cb0852e6347fad12eb6dc351bd0af3e9d0521daba666d947881',
                  pair='92d92ff4f68cc1d3f6530c3bd38f8cdea6a52463b66fc94aecca345c65aa2536',
                  oracle='20a84a55b2c7ea1ff39cc7d730602bf10cc36072567e0a6e30d7db4094fa5f2f')


def guard(event, args):
    if ((event == 'open' and args[2] & (3|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        or event.startswith(('socket.', 'subprocess.', 'ctypes.', 'os.system', 'os.posix_spawn',
                             'os.fork', 'os.exec', 'os.mkdir', 'os.remove', 'os.link', 'os.symlink',
                             'os.rename', 'os.kill', 'os.chmod', 'os.truncate'))):
        raise PermissionError('read only')


def need(value, msg):
    if not value:
        raise ValueError(msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def zip_in(name, pin):
    need(Path(name).name == name and not (LIB/name).is_symlink(), 'archive path')
    data = (LIB/name).read_bytes()
    need(sha(data) == pin, 'archive pin '+name)
    z = ZipFile(io.BytesIO(data))
    need(len(z.namelist()) == len(set(z.namelist())), 'duplicate member')
    return z


def readers():
    # Only the audited record reader may add its historical paths, in this worker.
    old = sys.path[:]
    with zip_in(*READER) as z:
        source = z.read('evidence/audit/records.py')
    need(sha(source) == SRC, 'wrong reader')
    scope = {'__name__':'pinned_intake'}
    try:
        exec(compile(source,'<pinned-intake>','exec'),scope)
        from oracle import forward
        base = scope['BASE']
        with ZipFile(base) as z:
            for name,h in PRIMITIVES.items():
                path = base.stem+'/code/'+name+'.py'
                need(sys.modules[name].__file__ == str(base)+'/'+path and sha(z.read(path)) == h,
                     'dependency origin '+name)
        need('step' not in sys.modules and 'protocol' not in sys.modules, 'writer contamination')
    finally:
        sys.path[:] = old
    return scope,forward


def decode(config, api, forward):
    spec = config['scope']
    key, parse, match, lines = (api[n] for n in ('key','parse','match','lines'))
    cp = api['parent'](spec)
    pins = spec['pins']
    prior = config.get('previousStop')
    if prior:
        with zip_in(prior['name'],prior['archive']) as z:
            root = Path(prior['name']).stem+'/'
            report, seal = [z.read(root+f+'.json') for f in ('STOP','design')]
            need(sha(report)==prior['report'] and sha(seal)==prior['seal'], 'prior identity')
            prev, old = parse(report), parse(seal)
            need(prev['status']=='STOP' and prev['updates']==0 and prev['unchangedParent']==key(cp)
                 and prev['capture']==config['capture'][1] and old['binding']==pins['bindings']
                 and old['batch']==spec['batch'] and old['gradient']==config['expected']['gradient'],
                 'prior stop scope')
    with zip_in(*config['capture']) as z:
        def get(f):
            return z.read('evidence/'+f)
        a = api['audit'](get,spec)
        if 'evidence/audit/result.json' in z.namelist():
            need(get('audit/result.json') == api['encode'](a), 'archived audit')
        tree = parse(get('chain/lineage.json'))
        b = parse(get('native/bindings.json'))
        signed = parse(get('native/signed.json'))
        need(signed['claim']==sha(get('native/spent.json')) and tree['links'][-1]['state']==cp and
             tree['links'][-1]['update']['archive']==spec['parent']['zip'], 'lineage')
        terms, stats, alt, err = [], [], [], [0.]
        for i,u in enumerate(a['slots']):
            prefix = 'native/P'+str(i+1)+'/'
            w, f = [parse(get(prefix+k+'.json')) for k in ('watch','finish')]
            need(w['exit']==0 and not w['fault'] and w['gone'] is True and w['waitPid']==w['pid']==f['pid']==u['pid']
                 and w['deleted'] is f['deleted'] is True and f['absent']['procErrno']==3
                 and f['baseline']==parse(get('native/P1/finish.json'))['baseline']
                 and f['baseline']['trust']==w['trust'], 'clean exit')
            ev,rt = [lines(get(prefix+n+'.jsonl')) for n in ('events','runtime')]
            local = []
            for k,t in enumerate(u['terms']):
                c = cp['cursor']+2*k+i
                packet = rt[t['input']-1]['data']
                x = [v['values'] for v in parse(packet['wire'])['packet']['rows']]
                raw = ev[t['choice']-2]['data']
                pick = ev[t['choice']-1]['data']
                out = raw['sample']
                mask = raw['mask']
                need(sha(packet['wire'].encode())==t['binding']==pick['ticket']['binding']
                     and c==out['counter']==t['counter'] and out['policy']==cp['policy']
                     and len(mask)==len(x)==t['candidates'] and all(mask), 'bound input '+str(c))
                y,draw,g = api['sample'](cp['model'], x, mask, c)
                y2,d2,jac = forward(cp['model'], x, mask, c)
                need(draw==out['draw']==d2 and pick['index']==t['index']==y2['index']==y['index'], 'choice '+str(c))
                err.extend([match(y,out['evaluation']),match(y,y2),match(g,jac)])
                terms.append(dict(t,gradient=g))
                local.append(g)
                alt.append([v*u['reward']/2 for v in jac])
            signed_sum = [u['reward']*math.fsum(row[j] for row in local) for j in range(64)]
            stats.append(dict({k:v for k,v in u.items() if k!='terms'},signed=signed_sum))
        gradient = [math.fsum(u['signed'][j] for u in stats)/2 for j in range(64)]
        reference = [math.fsum(row[j] for row in alt) for j in range(64)]
        facts = dict(counts=a['counts'],multi=[s['multi'] for s in stats],candidates=[s['candidates'] for s in stats],
                     ticks=[s['ticks'] for s in stats],rewards=[s['reward'] for s in stats],
                     gradient=key(gradient),censored=[t['counter'] for t in terms if t['outcome']=='censored'])
        for k,v in config.get('expected',{}).items():
            need(v==facts[k], 'reviewed '+k)
        independent = dict(facts=facts, ordered=b['entries'], audit=key(a), eligibility=True, parent=key(cp),
                           source=config['capture'][1], retirement=b['retirement'], maxError=max(err),
                           gradientError=match(reference,gradient), reference=reference, denominator=2)
        full = dict(denominator=2, feedback='SIGNAL' if sum(facts['multi']) else 'SKIP',
                    gradient=gradient,start=cp['cursor'],next=a['next'])
        proof = dict(binding=dict(archive=config['capture'][1],grant=pins['bindings'],batch=spec['batch'],
                     anchor=key(cp),policy=cp['policy'],step=cp['step'],games=spec['games'],records=spec['records'],
                     independent=key(independent),source='native',next=a['next'],**pins),
                     full=full,perEpisode=stats,terms=terms)
        return dict(parent=cp, independent=independent, proof=proof)


if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site, 'isolated mode')
    sys.addaudithook(guard)
    api,forward = readers()
    request = api['parse'](Path(sys.argv[1]).read_bytes())
    need(request['domain']=='native' and len(sys.argv)==2, 'native input only')
    sys.stdout.buffer.write(api['encode'](decode(request,api,forward)))
