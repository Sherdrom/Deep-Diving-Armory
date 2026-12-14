"""Hand-labelled decision tables only. No game trajectory or fabricated raw state."""
from itertools import product

# Row = (sample tick, h0, h1, entrant). h: a live, d dead, x short removed.
# entrant: a normal, u down/uncredited, w down/credited, d dead/uncredited,
# k dead/credited, ? missing. Each fixture begins at a known healthy t=0.
# End set uses W,L and OPEN. 'span' is a symbolic already-checked interior
# with no possible terminal or change, never extra rows passed to the oracle.
CASES=[
 ('hunter-down-only',[(30,'u','a','a'),(60,'x','a','w')],{},['60W'],'NO_PRIOR_DEATH'),
 ('no-latch-with-respawn',[(30,'d','a','a'),(60,'x','a','d')],{'respawn':True},['60L'],'ROBUST'),
 ('both-first',[(30,'d','d','a')],{},['30L'],'FULL'),
 ('same-tick',[(30,'d','d','k')],{},['30W'],'FULL'),
 ('down-no-credit',[(30,'a','a','u'),(60,'a','a','k')],{},['60W'],'FULL'),
 ('deadline',[(5400,'a','a','a')],{'span':5400},['5400L'],'FULL'),
 ('deadline-tie',[(5400,'d','d','w')],{'span':5400},['5400W'],'FULL'),
 ('open',[(30,'a','a','a')],{},['OPEN'],'UNFINISHED'),
 ('paired-full',[(30,'d','a','a'),(60,'d','a','a'),(90,'d','a','k')],{},['90W'],'FULL'),
 ('delete-alive',[(30,'d','a','a'),(60,'x','a','a'),(90,'x','a','k')],{},['90W'],'ROBUST'),
 ('paired-full-loss',[(30,'d','a','a'),(60,'d','d','a')],{},['60L'],'FULL'),
 ('different-first-same-loss',[(30,'d','a','a'),(60,'x','d','a'),(90,'x','d','d')],{},['60L','90L'],'AMBIGUOUS'),
 ('later-win',[(30,'d','a','a'),(60,'x','d','a'),(90,'x','d','w')],{},['60L','90W'],'AMBIGUOUS'),
 ('early-or-open',[(30,'d','a','a'),(60,'x','d','a')],{},['60L','OPEN'],'AMBIGUOUS'),
 ('deadline-removal',[(30,'a','d','a'),(5400,'d','x','a')],{'span':5400},['5400L'],'ROBUST'),
 ('same-tick-removal',[(30,'a','d','a'),(60,'d','x','k')],{},['60W'],'ROBUST'),
 ('unproved-short',[(30,'x','a','a'),(60,'x','a','w')],{},['60W'],'NO_PRIOR_DEATH'),
 ('no-trace',[(30,'d','a','a'),(60,'x','a','w')],{'noChain':True},['60W'],'NO_REMOVAL_CHAIN'),
 ('reappearance',[(30,'d','a','a'),(60,'x','a','a'),(90,'d','a','w')],{},['90W'],'REAPPEARANCE'),
 ('entrant-missing',[(30,'a','a','?')],{},None,'ENTRANT_MISSING'),
 ('gap',[(60,'a','a','k')],{},None,'CLOCK_GAP'),
 ('reuse',[(30,'d','a','a'),(60,'a','a','k')],{},['60W'],'REVIVAL'),
 ('wrong-person',[(30,'a','a','k')],{'identity':False},None,'IDENTITY'),
 ('truncated',[(30,'d','a','a'),(60,'x','a','a')],{},['OPEN'],'UNFINISHED')
]


def unpack(example):
    name,items,extra,labels,status=example
    rows=[(0,False,False,False,False,False)]
    if extra.get('identity') is False:
        return None,'IDENTITY'
    for t,h,k,e in items:
        if t!=rows[-1][0]+30 and t!=extra.get('span'):
            return None,'CLOCK_GAP'
        if e=='?':
            return None,'ENTRANT_MISSING'
        states={'a':False,'d':True,'x':None,'u':False}
        rows.append((t,states[h],states[k],e in 'dk',e in 'uw',e in 'wk'))
    return rows,None


def truth():
    # 9 x 2^4 = 144 abstract cells including the 64 complete cells.
    for left,right in product((False,True,None),repeat=2):
        for dead,down,credit,limit in product((False,True),repeat=4):
            yield (5400 if limit else 30,left,right,dead,down,credit)

# A separate candidate only under an explicitly guaranteed no-respawn contract.
# Per-person stop does not itself terminate the team episode. No repaired rows.
EXPECTED_LATCH={'delete-alive':'90W','different-first-same-loss':'60L',
                'later-win':'60L','early-or-open':'60L','deadline-removal':'5400L',
                'same-tick-removal':'60W','truncated':'OPEN'}
