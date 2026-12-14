"""Streaming reference on synthetic tickets. No access to a real allocator."""
import math
from contract import B, LIMIT, NS, PARENT, check, digest, encode, sha, unpack


def integer(x):
    return type(x) is int and 0 <= x < LIMIT


def draw(c):
    check(integer(c), 'counter range')
    return (int(sha(f'sample/110/{c}'.encode())[:13], 16)+0.5) / (1 << 52)


def predict(model, rows, mask, u):
    def dot(a, b):
        v = 0.
        for z, x in zip(a, b):
            v += z*x
        return v
    w = model['theta']
    hs = [[math.tanh(dot(w[j:j+6], x)+w[j+6]) for j in range(0, 56, 7)] for x in rows]
    scores = [dot(model['base'], x)+dot(w[56:], h) for x, h in zip(rows, hs)]
    ids = [i for i, b in enumerate(mask) if b]
    best = max(ids, key=scores.__getitem__, default=-1)
    masses = [math.exp(s-scores[best]) if b else 0. for s,b in zip(scores, mask)]
    p = [m/math.fsum(masses) for m in masses]
    a = next((i for i in ids if u < math.fsum(p[:i+1])), ids[-1] if ids else -1)
    g = [0.]*64
    if len(ids)>1:
        for i in ids:
            c = (i == a)-p[i]
            for j, h in enumerate(hs[i]):
                g[56+j] += c*h
                for k, x in enumerate(rows[i]+[1.]):
                    g[7*j+k] += c*w[56+j]*(1-h*h)*x
    return dict(index=a, greedy=best, probabilities=p, probability=p[a] if ids else 0.), g


def binding(header, i, event):
    # No issuance, terminal or subsequent fields in the draw identity.
    fields = {k:v for k,v in event.items() if k not in ('issued', 'ticket', 'consumed')}
    return digest([header, i, fields])


def sum64(rows):
    return [math.fsum(r[j] for r in rows) for j in range(64)]


class Stream:
    def __init__(self, header, i, evaluate):
        self.head, self.i, self.evaluate = header, i, evaluate
        self.job = header['jobs'][i]
        self.new, self.terms, self.links = [], [], []
        self.calls = dict(h0=0,h1=0)
        self.seq = dict(h0=1,h1=1)
        self.frame = 0
        self.end = None
        self.targets = {}
        self.seen = set()

    def feed(self, e, used):
        check(self.end is None, 'after end')
        check(e['job'] == self.job, 'job')
        check(type(e['slot']) is int and e['slot']==self.i, 'slot')
        check(integer(e['frame']) and e['frame']>=max(1,self.frame), 'time')
        self.frame = e['frame']
        kind = e['kind']
        if kind == 'end':
            check(set(e)==set('kind slot job frame count complete reward'.split()), 'end fields')
            check(e['complete'] is True, 'interrupted')
            check(integer(e['count']) and e['count']==len(self.new), 'end count')
            check(type(e['reward']) is int and e['reward'] in (-1,1), 'reward')
            self.end = e
            return
        s = e['seat']
        check(s in self.seq, 'seat')
        t = e['ticket']
        check((kind,t) not in self.seen, 'duplicate ticket')
        self.seen.add((kind,t))
        if kind in ('cache','delivery'):
            check(set(e)==set('kind slot job frame seat ticket sourceSeq executionSeq'.split()), 'link fields')
            check(t in self.targets, 'missing source')
            seat, seq, target = self.targets[t]
            check(seat==s and integer(e['sourceSeq']) and seq==e['sourceSeq'], 'link owner')
            if kind=='cache':
                check(integer(e['executionSeq']) and e['executionSeq']==self.seq[s], 'cache seq')
                self.seq[s] += 1
            else:
                check(e['executionSeq'] is None, 'delivery seq')
            self.links.append(dict(e,target=target))
            return
        check(kind=='new' and set(e)==set(
            'kind job slot frame seat seq call k counter ticket consumed issued rows legal mask'.split()), 'request fields')
        k = len(self.new)
        check(integer(e['k']) and e['k']==k, 'ordinal')
        c = self.head['start']+2*k+self.i
        check(integer(c) and integer(self.head['start']+2*(k+1)), 'boundary overflow')
        check(integer(e['counter']) and e['counter']==c and c not in used, 'counter')
        check(e['consumed'] is True, 'not consumed')
        check(integer(e['call']) and e['call']==self.calls[s]+1 and integer(e['seq'])
              and e['seq']==self.seq[s], 'seat sequence')
        rows, mask, legal = e['rows'], e['mask'], e['legal']
        check(len(rows)==len(mask)==len(legal)<=64 and all(type(b) is bool for b in mask)
              and (not rows or any(mask)) and all(integer(n) and n>0 for n in legal)
              and len(set(legal))==len(legal), 'legal mask')
        check(all(len(x)==6 and all(type(v) in (int,float) and 0<=v<=1 for v in x)
                  and x[3] in [1/j for j in range(1,7)] and x[5] in (.2,.4,.6,.8,1.) for x in rows), 'features')
        check(t==binding(self.head, self.i, e), 'ticket')
        check((type(e['issued']) is bool if rows else e['issued'] is None), 'issue shape')
        used.add(c)  # an exception hereafter cannot restore this number
        u = draw(c)
        out, term = self.evaluate(rows, mask, u)
        a = out['index']
        check(type(a) is int and ((0<=a<len(rows) and mask[a]) if rows else a==-1), 'action')
        target = legal[a] if rows else 0
        self.calls[s] += 1
        if rows:
            self.targets[t] = (s, self.seq[s], target)
            self.seq[s] += 1
        self.new.append(dict(out, k=k, ticket=t, counter=c, draw=u, target=target))
        self.terms.append(term)

    def report(self):
        g = sum64(self.terms)
        return dict(job=self.job, slot=self.i, samples=self.new, links=self.links, terminal=self.end,
                    signed=[v*self.end['reward'] for v in g])


class Ledger:
    """Single synthetic namespace. A claimed, unclosed batch poisons the ledger."""
    def __init__(self, registry, evaluate, start=B):
        check(integer(start), 'start range')
        self.registry = registry
        self.evaluate = evaluate
        self.next = start
        self.saved = {}
        self.claimed = set()
        self.pending = None

    def enter(self, header):
        check(self.pending is None, 'locked')
        check(set(header)==set('namespace parent batch start jobs'.split()) and
              header['namespace']==NS, 'namespace')
        check(header['parent']==PARENT, 'parent')
        key = header['batch']
        check(key in self.registry and self.registry[key][0]==header['jobs'], 'registration')
        check(key not in self.saved, 'already closed')
        check(self.registry[key][2]==len(self.saved), 'batch order')
        check(integer(header['start']) and self.next==header['start'], 'start mismatch')
        jobs = header['jobs']
        check(len(jobs)==len(set(jobs))==2 and not self.claimed.intersection(jobs), 'job reuse')
        self.claimed.update(jobs)
        self.pending = (header, [Stream(header,i,self.evaluate) for i in (0,1)], set())

    def play(self, trial, order):
        check(self.pending is None, 'locked')
        h = trial['header']
        key = h['batch']
        if key in self.saved:
            signature, raw = self.saved[key]
            check(digest(trial)==signature, 'replay mismatch')
            return unpack(raw)
        self.enter(h)
        check(len(trial['streams'])==2, 'missing job')
        _, pair, spent = self.pending
        self.trace = dict(finish=[],arrival=[])
        pos = [0,0]
        for i in order:
            check(type(i) is int and i in (0,1), 'schedule')
            check(pos[i]<len(trial['streams'][i]), 'schedule overrun')
            event = trial['streams'][i][pos[i]]
            pair[i].feed(event, spent)
            if event['kind']=='new':
                self.trace['arrival'].append(event['counter'])
            if event['kind']=='end':
                self.trace['finish'].append(i)
            pos[i] += 1
        check(len(trial['streams'])==2 and all(p.end for p in pair) and
              pos==list(map(len,trial['streams'])), 'incomplete')
        check(digest(trial)==self.registry[key][1], 'stream pin')
        n = [len(p.new) for p in pair]
        boundary = self.next+2*max(n)
        check(integer(boundary), 'boundary overflow')
        skipped = sorted(set(range(self.next,boundary))-spent)
        check(len(spent)==sum(n) and len(skipped)==abs(n[0]-n[1]), 'partition')
        items = [p.report() for p in pair]
        g = [v/2 for v in sum64([item['signed'] for item in items])]
        result = dict(batch=key,start=self.next,next=boundary,counts=n,used=sorted(spent),skipped=skipped,
                      denominator=2, episodes=items, gradient=g, status='SIGNAL' if any(g) else 'SKIP')
        self.saved[key] = digest(trial), encode(result)
        self.next, self.pending = boundary, None
        return result
