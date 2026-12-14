"""Check the bound callable before dispatch. The oracle uses raw paths, never reported signs or group helpers."""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from random import Random
import json

from harness.named_report import Book, Panel, Column, Entry, Slot, Evidence, Report, Blocked, validate

FIXTURE = 'de94ee00f9b426d9ce0fc8ace3a0dfce75f8c3e3806804ba6782ca3b2595a710'


def fixture():
    raw = Path(__file__).with_name('report_fixture.json').read_bytes()
    if sha256(raw).hexdigest()!=FIXTURE:
        raise Blocked('fixture.digest')
    return json.loads(raw)


def example(metric='contrasts',order=None,shared=False):
    if order is None:
        order = ('Z','D','F') if metric=='contrasts' else ('A','Q2','QV')
    sides = ('runners','seekers') if metric=='contrasts' else ('seekers',)
    panels = []
    for side in sides:
        columns = tuple(Column(k,side+'/'+k,side+('/D' if shared and k=='F' else '/'+k)) for k in order)
        panels.append(Panel(side,columns,('opponent-1','opponent-2')))
    if metric=='distance':
        return Book(metric,'A','Q2','QV',tuple(panels))
    return Book(metric,'Z','D','F',tuple(panels))


def probe(book,shared=False):
    """Assign a known canary trace to each logical source, even for equal deployment weights."""
    raw = fixture()
    score = {'intercept':1,'escape':-1,'draw':0}
    graph = raw['board']
    rows,graphs = [],{}
    margin = book.metric=='contrasts'
    labels = ('Z','D','F') if margin else ('A','Q2','QV')
    roles = dict(zip((book.reference,book.first,book.second),labels))
    for p in book.panels:
        for j in range(32 if margin else 1):
            name = 'literal-'+str(j)
            graphs[name] = graph
            slots = [(str(r),opp) for r in range(2) for opp in p.opponents] if margin else [
                (str(k),p.opponents[k%len(p.opponents)]) for k in range(len(raw['distance_rows']))]
            for pos,(stream,opp) in enumerate(slots):
                slot = Slot(p.side,'two_cycles' if j<16 else 'many_cycles',name,tuple(graph['start']),stream,opp)
                entries = []
                for c in p.columns:
                    tag = roles[c.name]
                    if shared and tag=='F':
                        tag = 'D'
                    if margin:
                        result = raw['schedules'][p.side][tag][(j*len(slots)+pos)%8]
                        label = raw['own_path'][p.side][result]
                    else:
                        label = raw['distance_rows'][pos][tag]
                    game = (score[raw['outcomes'][label]],raw['paths'][label])
                    entries.append(Entry(c.source,c.content,str(len(rows))+'/'+tag,game))
                rows.append((slot,tuple(entries)))
    return Evidence(graphs,tuple(s for s,_ in rows),tuple(rows))


def adjacency(graph):
    links = {i:set() for i in range(1,graph['n']+1)}
    for i,j in graph['edges']:
        links[i].add(j)
        links[j].add(i)
    return links


def terminal(links,start,trace):
    if not 2<=len(trace)<=13 or tuple(trace[0])!=tuple(start[:2]) or len(set(start))!=3:
        raise Blocked('oracle.opening')
    for turn,((s,r),(u,v)) in enumerate(zip(trace,trace[1:]),1):
        if u not in links[s] or v not in links[r]:
            raise Blocked('oracle.edge')
        end = None
        if u==v or (s==v and r==u):
            end = 'seekers'
        elif v==start[2]:
            end = 'runners'
        elif turn==12:
            end = 'draw'
        if end:
            if turn!=len(trace)-1:
                raise Blocked('oracle.extra_moves')
            return end
    raise Blocked('oracle.truncated')


def shortest(links,goal):
    dist = {goal:0}
    queue = deque([goal])
    while queue:
        v = queue.popleft()
        for neighbor in links[v]:
            if neighbor not in dist:
                dist[neighbor] = dist[v]+1
                queue.append(neighbor)
    return dist


def adjudicated(book,data):
    # Match by source identity independently of the physical order used by the reporter.
    panels = {p.side:p for p in book.panels}
    origins = {side:{c.source:c for c in p.columns} for side,p in panels.items()}
    links = {name:adjacency(g) for name,g in data.graphs.items()}
    result = {}
    for slot,entries in data.rows:
        if slot in result or slot.side not in panels or slot.opponent not in panels[slot.side].opponents:
            raise Blocked('oracle.pair')
        group = {}
        for item in entries:
            binding = origins[slot.side].get(item.source)
            if not binding or binding.name in group or item.content!=binding.content:
                raise Blocked('oracle.identity')
            score,path = item.game
            winner = terminal(links[slot.graph],slot.start,path)
            if score!={'draw':0,'seekers':1,'runners':-1}[winner]:
                raise Blocked('oracle.score')
            value = 0 if winner=='draw' else 1 if winner==slot.side else -1
            group[binding.name] = (value,path)
        if len(group)!=3:
            raise Blocked('oracle.missing')
        result[slot] = group
    if len(result)!=len(data.expected) or set(result)!=set(data.expected):
        raise Blocked('oracle.coverage')
    return result,links


def distance_oracle(book,events,links):
    groups = {}
    for target in (book.first,book.second):
        bins = {tag:Counter() for tag in ('same_trace','equal','closer','farther')}
        for slot,games in events.items():
            ref,old = games[book.reference]
            new,path = games[target]
            cut = next((k for k in range(min(len(old),len(path))) if path[k]!=old[k]),None)
            if cut is None:
                if old!=path:
                    raise Blocked('oracle.prefix')
                category = 'same_trace'
            else:
                if path[cut][1]!=old[cut][1] or cut==0:
                    raise Blocked('oracle.opponent_before_divergence')
                dist = shortest(links[slot.graph],slot.start[2])
                here,there = dist[path[cut][0]],dist[old[cut][0]]
                category = 'equal' if here==there else 'farther' if here>there else 'closer'
            bucket = bins[category]
            bucket['n'] += 1
            bucket['net'] += new-ref
            bucket['same' if ref==new else 'better' if ref<new else 'worse'] += 1
        groups[target] = bins
    return {'distance':groups}


@lru_cache(maxsize=4)
def resample(seed,size):
    rng = Random(seed)
    families = (range(size),range(size,2*size))
    return [[rng.choice(g) for g in families for _ in range(size)] for _ in range(4000)]


@lru_cache(maxsize=128)
def ci(blocks,count,seed):
    totals = sorted(sum(blocks[j] for j in ix) for ix in resample(seed,len(blocks)//2))
    return [totals[99]/count,totals[3899]/count]


def score_oracle(book,events,schedule):
    def tally(values):
        c = Counter(values)
        return dict(wins=c[1],losses=c[-1],draws=c[0],net=c[1]-c[-1],success=c[1]/len(values))
    def summary(pairs):
        old = tally([p[0][0] for p in pairs])
        new = tally([p[1][0] for p in pairs])
        return dict(before=old,after=new,delta=(new['net']-old['net'])/len(pairs),
                    success_delta=(new['wins']-old['wins'])/len(pairs),
                    changed=sum(x[1]!=y[1] for x,y in pairs),outcomes=sum(x[0]!=y[0] for x,y in pairs))
    ordered = []
    for family in ('two_cycles','many_cycles'):
        for s in schedule:
            if s.family==family and s.graph not in ordered:
                ordered.append(s.graph)
    result = {}
    # Derive the directed comparisons by precedence, without the reporter's pair list.
    priority = [book.first,book.second,book.reference]
    for index,target in enumerate(priority):
        for base in priority[index+1:]:
            sides = {}
            combined,changed = Counter(),set()
            for side in ('runners','seekers'):
                bins = defaultdict(list)
                score,flips = Counter(),Counter()
                for slot,row in events.items():
                    if slot.side!=side:
                        continue
                    old,new = row[base],row[target]
                    for group in ('total',slot.family,slot.opponent):
                        bins[group].append((old,new))
                    score[slot.graph] += new[0]-old[0]
                    combined[slot.graph] += new[0]-old[0]
                    if old[0]!=new[0]:
                        changed.add(slot.graph)
                        flips[slot.graph] += 1
                xs = [score[k] for k in ordered]
                sides[side] = dict(scores={k:summary(v) for k,v in bins.items()},
                                   blocks=xs,changes=[flips[k] for k in ordered],
                                   interval=ci(tuple(xs),len(bins['total']),book.seed))
            xs = [combined[k] for k in ordered]
            result[target+'-'+base] = dict(sides=sides,blocks=xs,delta=sum(xs)/len(events),
                    changed_graphs=len(changed),nonzero_graphs=sum(x!=0 for x in xs),
                    interval=ci(tuple(xs),len(events),book.seed))
    return {'contrasts':result}


def independent(book,data):
    events,links = adjudicated(book,data)
    if book.metric=='distance':
        return distance_oracle(book,events,links)
    return score_oracle(book,events,data.expected)


def mismatches(actual,expected):
    # Normalize Counter dictionaries, including the explicit zero fields of a tie.
    a,e = [json.loads(json.dumps(t,allow_nan=False)) for t in (actual,expected)]
    issues = []
    for metric,table in e.items():
        for name,fields in table.items():
            got = a.get(metric,{}).get(name)
            if got==fields:
                continue
            prefix = metric+'.'+name
            if metric=='distance' and isinstance(got,dict):
                issues.extend(prefix+'.'+k for k in sorted(set(got)|set(fields)) if got.get(k)!=fields.get(k))
            else:
                issues.append(prefix)
    if not issues and a!=e:
        issues.append('report.unexpected_fields')
    return issues


def ensure(actual,expected):
    issues = mismatches(actual,expected)
    if issues:
        raise Blocked(','.join(issues))


@dataclass(frozen=True)
class Checked:
    engine: Report

    def __call__(self,data):
        result = self.engine(data)
        ensure(result,independent(self.engine.book,data))
        return result


def before(book,callback,*,sources,implementation=Report):
    """The exact same frozen instance and physical binding are handed to the callback."""
    validate(book)
    # sources must be resolved from the authoritative roster, separately from column order.
    supplied = {(side,name):(identity,content) for side,name,identity,content in sources}
    bound_ids = {(p.side,c.name):(c.source,c.content) for p in book.panels for c in p.columns}
    if len(sources)!=len(supplied) or supplied!=bound_ids:
        raise Blocked('binding.sources')
    engine = implementation(book)
    if engine.book is not book:
        raise Blocked('binding.substitution')
    bound = Checked(engine)
    bound(probe(book))
    return callback(bound)
