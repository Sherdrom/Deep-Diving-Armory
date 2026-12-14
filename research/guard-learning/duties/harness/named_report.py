"""Bound comparison reports. All games are archived (seeker score, joint path)."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from random import Random

from harness import bilateral as b

RUN, SEEK = b.RUN, b.SEEK
FAMILIES = ('two_cycles','many_cycles')


class Blocked(ValueError):
    pass


@dataclass(frozen=True)
class Column:
    name: str
    source: str
    content: str


@dataclass(frozen=True)
class Panel:
    side: str
    columns: tuple
    opponents: tuple


@dataclass(frozen=True)
class Book:
    metric: str
    reference: str
    first: str
    second: str
    panels: tuple
    seed: int = 70030


@dataclass(frozen=True)
class Slot:
    side: str
    family: str
    graph: str
    start: tuple
    stream: str
    opponent: str


@dataclass(frozen=True)
class Entry:
    source: str
    content: str
    record: str
    game: tuple


@dataclass(frozen=True)
class Evidence:
    graphs: dict
    expected: tuple
    rows: tuple


def need(condition,field):
    if not condition:
        raise Blocked(field)


def validate(book):
    need(type(book) is Book and type(book.panels) is tuple,'binding.book')
    sides = (RUN,SEEK) if book.metric=='contrasts' else (SEEK,)
    need(book.metric in ('contrasts','distance') and len(book.panels)==len(sides)
         and {p.side for p in book.panels}==set(sides),'binding.roles')
    names = (book.reference,book.first,book.second)
    need(len(set(names))==3 and all(type(x) is str and x for x in names),'binding.names')
    for p in book.panels:
        need(type(p) is Panel and type(p.columns) is tuple and type(p.opponents) is tuple,
             'binding.mutable')
        need(len(p.columns)==3 and {x.name for x in p.columns}==set(names) and
             len({x.source for x in p.columns})==3 and all(type(x) is Column and
             all(type(y) is str and y for y in (x.source,x.content)) for x in p.columns),'binding.identity')
        need(len(set(p.opponents))==len(p.opponents)>0 and all(type(x) is str and x
             for x in p.opponents),'binding.opponents')


@lru_cache(maxsize=4)
def draws(seed,n):
    rng = Random(seed)
    return tuple(tuple(offset+rng.randrange(n) for offset in (0,n) for _ in range(n)) for _ in range(4000))


def bounds(blocks,n,seed):
    ordered = sorted(sum(blocks[k] for k in row) for row in draws(seed,len(blocks)//2))
    return [ordered[i]/n for i in (99,3899)]


def own(side,game):
    return b.d.own(side,game)


def group(board,slot,base,target):
    for x,y in zip(base,target):
        if x[0]!=y[0]:
            dist = board.distance[slot.start[2]]
            diff = dist[y[0]]-dist[x[0]]
            return 'closer' if diff<0 else 'farther' if diff>0 else 'equal'
    need(base==target,'distance.unequal_prefix')
    return 'same_trace'


@dataclass(frozen=True)
class Report:
    book: Book

    def pairs(self):
        first,second,base = self.book.first,self.book.second,self.book.reference
        return ((first,second),(first,base),(second,base))

    def project(self,data):
        panels = {p.side:p for p in self.book.panels}
        need(len(set(data.expected))==len(data.expected)>0,'schedule.duplicate')
        boards = {k:b.a.sg.board(v['n'],v['edges']) for k,v in data.graphs.items()}
        records,events = {},{}
        for slot,row in data.rows:
            need(slot not in events,'pairs.duplicate')
            need(slot.side in panels and slot.opponent in panels[slot.side].opponents,'pairs.role')
            cols = panels[slot.side].columns
            need(len(row)==len(cols),'pairs.incomplete')
            games = {}
            for col,entry in zip(cols,row):
                need((entry.source,entry.content)==(col.source,col.content),'pairs.source.'+col.name)
                key = (slot,entry.content,entry.game)
                need(records.setdefault(entry.record,key)==key,'pairs.shared_record')
                reward,trace = entry.game
                terminal = b.a.duel.referee(boards[slot.graph],slot.start,trace)
                need(type(reward) is int and reward==b.a.gen.NET[terminal],'pairs.terminal')
                games[col.name] = own(slot.side,entry.game)
            events[slot] = games
        need(events.keys()==set(data.expected),'pairs.missing')
        return boards,events

    def distances(self,boards,events):
        out = {}
        for name in (self.book.first,self.book.second):
            rows = {k:Counter() for k in ('closer','farther','equal','same_trace')}
            for slot,lookup in events.items():
                x,u = lookup[self.book.reference]
                y,v = lookup[name]
                b.a.rg.diverged(u,v,0)
                kind = group(boards[slot.graph],slot,u,v)
                count = rows[kind]
                count['n'] += 1
                count['net'] += y-x
                count['better' if y>x else 'worse' if y<x else 'same'] += 1
            out[name] = rows
        return out

    def contrast(self,events,names,target,reference):
        report = {}
        for p in self.book.panels:
            pairs = {k:[] for k in ('total',*FAMILIES,*p.opponents)}
            need(len(pairs)==3+len(p.opponents),'binding.group_collision')
            blocks,changes = [0]*len(names),[0]*len(names)
            cells = Counter()
            for slot,games in events.items():
                if slot.side!=p.side:
                    continue
                i = names[slot.graph]
                cells[i,slot.opponent] += 1
                before,after = games[reference],games[target]
                blocks[i] += after[0]-before[0]
                changes[i] += int(after[0]!=before[0])
                for k in ('total',slot.family,slot.opponent):
                    pairs[k].append((before,after))
            need(len(cells)==len(names)*len(p.opponents) and set(cells.values())=={2},'pairs.denominator')
            report[p.side] = dict(scores={k:b.l.compare(v,p.side) for k,v in pairs.items()},
                                  blocks=blocks,changes=changes,
                                  interval=bounds(blocks,len(pairs['total']),self.book.seed))
        left,right = report[RUN],report[SEEK]
        totals = [x+y for x,y in zip(left['blocks'],right['blocks'])]
        return dict(sides=report,blocks=totals,delta=sum(totals)/len(events),
                    interval=bounds(totals,len(events),self.book.seed),
                    changed_graphs=sum(x+y>0 for x,y in zip(left['changes'],right['changes'])),
                    nonzero_graphs=sum(x!=0 for x in totals))

    def __call__(self,data):
        validate(self.book)
        boards,events = self.project(data)
        if self.book.metric=='distance':
            return {'distance':self.distances(boards,events)}
        strata = [list(dict.fromkeys(s.graph for s in data.expected if s.family==fam)) for fam in FAMILIES]
        names = {name:i for i,name in enumerate(strata[0]+strata[1])}
        need(len(strata[0])==len(strata[1])>0 and len(names)==sum(map(len,strata))==len(boards)
             and len({len(p.opponents) for p in self.book.panels})==1,'schedule.strata')
        return {'contrasts':{t+'-'+r:self.contrast(events,names,t,r) for t,r in self.pairs()}}
