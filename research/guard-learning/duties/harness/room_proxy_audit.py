"""Independent dense clock reconstruction and opening-level counts. No experiment imports."""
from collections import Counter
from fractions import Fraction
from math import comb


def station(row,rooms):
    ids = row['ids']
    party,visitors = ids[:2]+[ids[3]],row['entrants']
    assert sorted(party+visitors)==sorted(ids) and len(set(ids))==5
    field = rooms-{row['exit']}
    saved = {t:d for t,d in row['trace']}
    assert sorted(saved)==[t for t,d in row['trace']] and 0 in saved and max(saved)<=1800
    joined = set()
    wipe = retreat = 0
    hits = []
    for tick in range(0,1801,30):
        if tick in saved:
            state = {int(k):s for k,s in saved[tick].items()}
        assert set(state)==set(ids)
        present = {i:s['hull'] for i,s in state.items() if not s['removed'] and s['hull'] in field}
        if any(present[i]==present[j] for i in party if i in present for j in visitors if j in present):
            hits.append(tick)
        joined.update(set(present).intersection(visitors))
        active = [i for i in joined if not any(state[i][k] for k in ('dead','down','removed'))]
        wipe = wipe+1 if joined and not active else 0
        retreat = retreat+1 if active and not any(i in present for i in active) else 0
        if all(any(state[i][k] for k in ('captured','removed','dead')) for i in row['requiredIds']):
            label = 'cleared'
        elif wipe>=5:  # 0,30,60,90,120
            label = 'wipe'
        elif retreat>=9:
            label = 'withdraw'
        elif tick==1800:
            label = 'draw'
        else:
            continue
        assert tick==max(saved) and label==row['end']
        return tick,label in ('wipe','withdraw'),hits,len(saved)


def hunt(row,rooms,short):
    h = row['hunters']
    op = row['entrant']
    keys = h+[op]
    assert len(set(keys))==len(keys)==row['fixture']['hunters']+1
    outcome = row if short else row['at90']
    end,final = outcome['ticks'],outcome['final']
    target = final[str(op)]
    assert len(final)==len(keys)
    credited = target['lastattacker'] in h and any(target[k] for k in ('down','dead'))
    assert (end==(1800 if short else 5400) or credited or target['dead'] or
            not any(not final[str(i)]['dead'] for i in h))
    assert credited==outcome['win']
    events = {}
    last = None
    for t,*v in row['movement']:
        assert len(v)==len(keys) and t not in events and t%30==0 and v!=last
        last = events[t] = v
    assert min(events)==0 and max(events)<=row['at90']['ticks']
    hits = []
    for tick in range(0,end+1,30):
        if tick in events:
            current = events[tick]
        if current[-1] in rooms and current[-1] in current[:-1]:
            hits.append(tick)
    assert current==[final[str(i)]['hull'] for i in keys]
    return end,credited,hits,sum(t<=end for t in events)


def validate(task,row,rooms,z):
    if task=='test':
        end,y,hits,n = station(row,rooms)
        assert z['kind']==row['end']
    else:
        end,y,hits,n = hunt(row,rooms,task=='hunt30')
        assert z['kind']==('credited' if y else 'other')
    assert (z['x'],z['y'],z['ticks'],z['stored'])==(int(bool(hits)),int(y),end,n)
    assert z['first']==(min(hits) if hits else None)
    assert z['timing']==('none' if not hits else 'terminal' if hits[0]==end else 'early')
    return end//30+1


def cross(rows,res,ref='patrol',alt=None):
    count = Counter()
    ids = []
    for seed,g in sorted(rows.items()):
        b = alt[seed] if alt else g
        x = 'y' if alt else 'x'
        if None in (b['wing'][x],b[ref][x],g['wing']['y'],g[ref]['y']):
            continue
        a = b['wing'][x]-b[ref][x]
        c = g['wing']['y']-g[ref]['y']
        ids.append([g['wing']['line'],g[ref]['line'],a,c])
        count[a,c]+=1
    n = sum(count.values())
    assert n==res['denom'] and res['missing']==len(rows)-n and ids==res['lines']
    assert res['grid']==[[count[a,c] for c in (-1,0,1)] for a in (-1,0,1)]
    assert res['same']==count[1,1]+count[-1,-1] and res['ties']==count[0,0]
    assert res['opposite']==sum(v for (x,y),v in count.items() if x*y<0)
    assert res['xOnlyTie']==sum(v for (x,y),v in count.items() if not x and y)
    assert res['yOnlyTie']==sum(v for (x,y),v in count.items() if x and not y)
    assert res['mismatch']==sum(v for (x,y),v in count.items() if x!=y)
    xp,yp = [sum(t[j]*v for t,v in count.items()) for j in (0,1)]
    assert (xp,yp)==(res['xNet'],res['yNet'])
    assert res['order']==('missing' if not n else 'zero' if not (xp and yp) else 'same' if (xp>0)==(yp>0) else 'reversed')
    u,d = [sum(v for (x,y),v in count.items() if y==k) for k in (1,-1)]
    assert u==res['gains'] and d==res['losses']
    if n:
        prob = Fraction(sum(comb(u+d,j) for j in range(u+d+1) if abs(u+d-2*j)>=abs(u-d)),2**(u+d))
        assert prob==Fraction(res['p'])


def totals(rows,table):
    by = {}
    for z in rows:
        group = by.setdefault(z['seed'],{})
        assert z['arm'] not in group
        group[z['arm']] = z
    for k in ('all','opening','later','A','B'):
        subset = {s:g for s,g in by.items() if k=='all' or k==g['patrol']['map'] or
                  k==('opening' if g['patrol']['first']==0 else 'later')}
        for a in ('patrol','wing','station'):
            col = [g[a] for g in subset.values()]
            m = table[k]['arms'][a]
            pairs = Counter((z['x'],z['y']) for z in col if z['x'] is not None)
            assert m['grid']==[[pairs[i,j] for j in (0,1)] for i in (0,1)]
            assert m['error']==sum(v for (i,j),v in pairs.items() if i!=j)
            assert m['n']==sum(pairs.values()) and m['unknown']==len(col)-m['n']
            assert m['opening']==sum(z['first']==0 for z in col)
            assert m['x']==pairs[1,0]+pairs[1,1] and m['y']==sum(z['y'] for z in col)
            assert m['details']==Counter(z['kind'] for z in col) and m['timing']==Counter(z['timing'] for z in col)
        cross(subset,table[k]['paired'])
        cross(subset,table[k]['formal'],'station')
    return by
