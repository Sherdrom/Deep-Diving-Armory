"""Post-only cross-check from recorded lanes. No simulator or policy imports."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

import numpy as np

from hunt_review import check, read, reward

METRICS = ('wins','losses','timeouts','remnants','missing','seconds','freeFavoredWin','freeFavored',
           'seenFavoredWins','seenFavored')
NORMALIZE = np.array([100.,100.,100.,100.,1.,1.])
MODES = ('standard','fastLight','slowHeavy')


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def one_game(g):
    y = reward(g,False)
    check(0<g['seconds']<=120 and (y or g['seconds']==120),'terminal clock')
    seen = None not in (g['attackSight'],g['favored']) and g['attackSight']<=g['favored']
    free = g['freeFavored'] is not None
    rem = not y and g['sight'] is not None and min(g['alive0'],g['alive1'])<=2
    return (y==1,y==-1,y==0,rem,5-g['alive1'],g['seconds'],free and y>0,free,seen and y>0,seen)


def jobs(folder,stamp):
    for k,expected in stamp['files'].items():
        p = folder/k
        check(digest(p)==expected,'job changed '+str(p))
        r = read(p)['row']
        check(len(r['games'])==24 and [g['game'] for g in r['games']]==list(range(24)) and
              r['opening']==stamp['openings'][str(r['seed'])],'lanes')
        yield r


def pairs(stage,has_c):
    if stage=='b-test':
        p = {'joint-control':[('control','joint')],'joint-start':[('start','joint')],
             'control-start':[('start','control')]}
        if has_c:
            p.update({'deep-joint':[('joint','deep')],'deep-shallow':[('shallow','deep')]})
        return p
    p = {'all/anchor-vs-champion':[('champion','anchor')]}
    for a,b in [('basic-8','basic-32'),('hunt-8','hunt-32'),('basic-32','hunt-32')]+[
            (x,y) for x in ('anchor','champion') for y in ('basic-32','hunt-32')]:
        name = b+'-vs-'+a
        p['all/'+name] = []
        for s in range(3):
            pair = (a if a in ('anchor','champion') else str(s)+'-'+a,str(s)+'-'+b)
            p['all/'+name].append(pair)
            p[str(s)+'/'+name] = [pair]
    return p


def same(a,b,msg):
    check((a is None and b is None) or (a is not None and b is not None and
          np.allclose(a,b,atol=1e-10,rtol=0)),msg)


def contrast(panel,weights,report):
    n = report['perStreamGames']*report['streams']
    for x,k in zip(panel,('baseline','candidate'),strict=True):
        total = x.sum(0)
        check(total[:3].sum()==n,'denominator')
        for j,name in enumerate(METRICS):
            same(total[j]/n if j in (4,5) else total[j],report[k][name],name+' raw')
    delta = panel[1,:,:6]-panel[0,:,:6]
    samples = weights@delta
    ci = np.quantile(samples,[.025,.975],axis=0).T*(NORMALIZE/n)[:,None]
    for i,name in enumerate(METRICS[:6]):
        same(report['delta'][name],delta[:,i].sum()*NORMALIZE[i]/n,name+' effect')
        same(report['ci95'][name],ci[i],name+' bounds')
    for j,key in [(6,'freeConversion'),(8,'seenConversion')]:
        cols = panel[:,:,j:j+2]
        def diff(r):
            return None if (r[...,1]==0).any() else np.diff(100*r[...,0]/r[...,1],axis=0)[0]
        values = diff(weights@cols)
        same(report['delta'][key],diff(cols.sum(1)),key)
        same(report['ci95'][key],None if values is None else np.quantile(values,[.025,.975]),key+' bounds')


def holdout(root,stage):
    path = root/stage
    a = stage=='a-test'
    cfg = read(root/('plan.json' if a else 'flow.json'))
    starts = cfg['test' if a else 'jointTest']
    maps = list(dict.fromkeys(x['layout'] for x in starts))
    order = [(b,m,sorted(x['seed'] for x in starts if x['batch']==b and x['layout']==m))
             for b,m in product(range(2),maps)]
    seed = cfg['bootstrapSeed' if a else 'jointBootstrap']
    rng = np.random.default_rng(seed)
    draws = [rng.multinomial(3,[1/3]*3,size=20000) for _ in order]
    seal = read(path/'sealed.json')
    check(digest(path/'report.json')==seal['report'],'holdout report')
    reported = read(path/'report.json')['groups']
    values,results = {},{}
    for r in jobs(path/'jobs',seal):
        key = r['seed'],r['domain'],r['arm']
        check(key not in values and r['side']==1 and
              any(b==r['batch'] and m==r['layout'] and r['seed'] in ids for b,m,ids in order),'wrong panel')
        values[key] = np.array([one_game(g) for g in r['games']]).sum(0)
        results[key] = np.array([{1:0,-1:1,0:2}[g['outcome']] for g in r['games']])
    comparisons = pairs(stage,read(root/'c-decision.json')['trigger'])
    check(set(reported)==set(comparisons),'contrasts')
    check(len(values)==54*len({arm for ps in comparisons.values() for pair in ps for arm in pair}),'job budget')
    transitions,checks = {},0
    references = {}
    for d in (*MODES,'held'):
        domains = MODES[1:] if d=='held' else [d]
        for b,m in [('all','all'),(0,'all'),(1,'all')]+[('all',u) for u in maps]:
            use = [i for i,(batch,layout,_) in enumerate(order) if b in ('all',batch) and m in ('all',layout)]
            w = np.column_stack([draws[i] for i in use])
            ids = [s for i in use for s in order[i][2]]
            label = f'{d}/{b}/{m}'
            # Additional per-model reference comparisons from the very same
            # sealed lanes and draw multiplicities. No selection or retraining.
            if a and m==b=='all' and d in ('standard','held'):
                references[d] = {}
                def pooled(actor):
                    return np.array([sum(values[s,u,actor] for u in domains) for s in ids])
                for actor in sorted({k[2] for k in values}-{'anchor','champion'}):
                    references[d][actor] = {}
                    for ref in ('anchor','champion'):
                        diff = pooled(actor)-pooled(ref)
                        mult = NORMALIZE/(len(ids)*len(domains)*24)
                        dist = w@diff[:,:6]*mult
                        result = dict(delta=dict(zip(METRICS[:6],(diff[:,:6].sum(0)*mult).tolist())),
                                      ci95=dict(zip(METRICS[:6],np.quantile(dist,[.025,.975],axis=0).T.tolist())))
                        references[d][actor][ref] = result
                        if actor.endswith('-32'):
                            orig = reported[actor[0]+'/'+actor[2:]+'-vs-'+ref][label]
                            for field in ('delta','ci95'):
                                for key,val in result[field].items():
                                    same(orig[field][key],val,'reference pair '+field+' '+key)
            for name,ps in comparisons.items():
                raw = np.array([[[[values[s,mode,k] for k in pair] for s in ids]
                                 for mode in domains] for pair in ps])
                panel = raw.sum((0,1)).transpose(1,0,2)
                model = reported[name][label]
                check(len(ids)==model['independentGroups'] and len(ps)==model['streams'],'effective sample')
                contrast(panel,w,model)
                checks += 1
                matrix = np.zeros((3,3),int)
                for s,mode,(x,y) in product(ids,domains,ps):
                    np.add.at(matrix,(results[s,mode,x],results[s,mode,y]),1)
                check(np.array_equal(matrix.sum(1),panel[0,:,:3].sum(0)) and
                      np.array_equal(matrix.sum(0),panel[1,:,:3].sum(0)),'matrix alignment')
                transitions.setdefault(name,{})[label] = matrix.tolist()
    return dict(games=24*len(values),contrasts=checks,checkedMetrics=list(METRICS[:6])+['seenConversion','freeConversion'],
                transitions=transitions,references=references)


def vector(p):
    t = p['graph']['layers']
    return np.r_[t['score'][0][:-1],p['space']['heads']['space']['score'][0][:-1],
                 np.ravel(p['combat']['layers']['logits']),np.array(t['proposal'])[:,-1],
                 np.array(t['graphContext'])[:,-1]]


def search(out,plan):
    # Round-trip untrained coordinates and replay all bounded parameter updates.
    seal = read(out/'locked.json')
    opening = read(out/'opened.json')
    base = read(out/'start.json')
    start = vector(base)
    parents = {a:start.copy() for a in opening['arms']}
    size = [32,16,198,64,16]
    rates = np.repeat([.075,.09,.012,.008,.008],size)
    radius = np.repeat([.27,.32,.045,.025,.025],size)
    changed = {}
    for i,h in enumerate(seal['steps']):
        file = out/f'step-{i+1:02}.json'
        check(digest(file)==h,'step hash')
        step = read(file)
        records = {(r['seed'],r['arm'],r['sign']):r for r in jobs(out/f'train-{i+1:02}',step)}
        for a,parent in parents.items():
            u = step['updates'][a]
            same(parent,u['parent'],'joint parent')
            returns = np.array([[[round(100*reward(g,True)) for g in records[p['seed'],a,v]['games']]
                                 for v in (1,-1)] for p in plan['training'][i]])
            same(returns/100,u['returns'],'joint rewards')
            gap = (returns[:,0]-returns[:,1]).sum()/19200
            same(gap,u['gap'],'joint gap')
            k = (246 if a=='control' else 326) if opening['stage']=='C' else (32 if a=='control' else 246)
            inc = rates*np.tanh(gap/.05)*plan['directions'][i]
            inc[k:] = 0
            parents[a] = np.clip(parent+inc,start-radius,start+radius)
            same(parents[a],u['weights'],'joint update')
    for a,w in parents.items():
        pack = read(out/(a+'.json'))
        same(w,vector(pack),'wrong snapshot')
        offset = vector(pack)-start
        changed[a] = [dict(changed=int((abs(x)>1e-10).sum()),norm=float(np.linalg.norm(x)))
                      for x in np.split(offset,[32,48,246,310])]
        for head in ('score','proposal','graphContext'):
            for row,ref in zip(pack['graph']['layers'][head],base['graph']['layers'][head],strict=True):
                if head=='score':
                    row[:-1] = ref[:-1]
                else:
                    row[-1] = ref[-1]
        pack['space']['heads']['space']['score'][0][:-1] = base['space']['heads']['space']['score'][0][:-1]
        pack['combat']['layers']['logits'] = base['combat']['layers']['logits']
        check(pack==base,'non-search parameters changed')
    return dict(games=len(parents)*len(seal['steps'])*384,changed=changed)


def league(root,plan):
    previous = None
    results = []
    for p in plan:
        path = root/'league'/('round-'+str(p['round']))
        before,entry = read(path/'before.json'),read(path/'entry.json')
        check(previous==before['previous'],'broken lineage')
        previous = digest(path/'entry.json')
        report = read(path/'report.json')
        data = {}
        for r in jobs(path/'match',entry):
            data[r['layout'],r['opponent'],r['batch'],r['arm']] = sum(g['outcome']==1 for g in r['games'])
        maps = sorted({x[0] for x in data})
        opp = ('g78','archive42','reserve')
        rng = np.random.default_rng(p['bootstrap'])
        samples = np.zeros(20000)
        for m,o in product(maps,opp):
            margin = np.array([data[m,o,b,'challenger']-data[m,o,b,'incumbent'] for b in (0,1)])
            samples += rng.multinomial(2,[.5,.5],size=20000)@margin
        same(np.percentile(samples*100/432,[2.5,97.5]),report['overall']['ci95']['wins'],'league win CI')
        promote = report['verdict']['promote']
        check(promote==all(report['verdict']['checks'].values()),'decision drift')
        label = 'challenger' if promote else 'incumbent'
        for k,v in read(path/'incumbent.json').items():
            raw = (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()
            check(sha256(raw).hexdigest()==before[label][k],'wrong retained model')
        results.append(dict(action=entry['action'],origin=before['origin'],games=len(data)*24,
                            search=search(path/'search',p['evolution']) if p['evolution'] else None))
    check(read(root/'league/finished.json')['head']==previous,'ledger head')
    return results


def audit(root):
    flow = read(root/'flow.json')
    result = dict(B=search(root/'B',flow['B']),league=league(root,flow['league']),
                  matrix='Rows reference and columns candidate. Both W/L/T. Combined contrasts count one pair per stream.',
                  blocks=['G1','space','combat','proposal','graphContext'])
    if read(root/'c-decision.json')['trigger']:
        result['C'] = search(root/'C',flow['C'])
    for stage in ('a-test','b-test'):
        result[stage] = holdout(root,stage)
    return result


if __name__=='__main__':
    print(json.dumps(audit(Path(sys.argv[1])),indent=2,allow_nan=False))
