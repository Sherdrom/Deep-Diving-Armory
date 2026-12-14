"""18 small pairs using the frozen handwritten skeleton, with separate process envelopes."""
from sources import locked, rules, need, stream_guard, envelope_pair

NAMES = ('same-id','renamed','reordered','score','same-action','late','missing',
         'fork','salt','suffix','seed','wire','stale','mixed','wrong-game','missing-row',
         'out-of-order','same-pid')
BAD = dict(wire='wire',stale='previous',mixed='join')
BAD.update({'wrong-game':'runtime owner','missing-row':'line gap','out-of-order':'runtime order',
            'same-pid':'independent process'})


def pair(key):
    c = locked('cases')
    a,b=c.inputs('copy-actors' if key in ('same-id','wrong-game','missing-row','out-of-order','same-pid') else key)
    if key=='late':
        # In the old toy, the frame-3 request preceded frame-2 motion in file order.
        ev=b['E']
        ev[9],ev[10],ev[11],ev[12]=ev[12],ev[9],ev[10],ev[11]
        b['meta']['ledger']['h0']['tickets'][0]['request']=10
    proof=[]
    for i,x in enumerate((a,b)):
        p=71+i
        g=x['job']['episode']
        proof.append(dict(game=g,pid=p,exeHash=i,nonceHash=i,jobHash=g,scenario='toy',modules=[]))
        for e in x['E'].values():
            e.update(pid=p,game=g)
        for n,r in x['R'].items():
            r.update(episode=g,ordinal=n)
            if r['channel']=='execution':
                r['data']['origin']=x['R'][2]['data']['origin']  # toy only
            if r['channel']=='actions':
                r['data'].update(reason='toy',outcome='toy')
    if key=='wrong-game': b['R'][5]['episode']='x'
    if key=='missing-row': del b['R'][6]
    if key=='out-of-order': b['R'][5]['frame']=1
    if key=='same-pid': proof[1]['pid']=71
    envelope_pair(*proof)
    for x,z in zip((a,b),proof):
        stream_guard(x['E'],x['R'],z['game'],z['pid'])
    return a,b


def forward():
    import front
    reports={}
    for key in NAMES:
        try:
            p=pair(key)
            rec=front.comparison(p)
        except rules.Fault as exc:
            need(key in BAD and BAD[key]==exc.args[0],'unexpected rejection',key,str(exc))
            reports[key]=dict(rejected=exc.args[0])
            continue
        need(key not in BAD,'false accept',key)
        c=rec['comparison']
        l=c['layers']
        if key in ('same-id','renamed'):
            need(all(x['kind'] in ('missing','same') for x in l.values()) and
                 c['decision']['verdict']=='NO_MATCHED_FORK','role normalization')
        if key in ('score','reordered','same-action'):
            f={'score':'score','reordered':'legal','same-action':'six'}[key]
            need(l[f+'/h0']['kind']=='value' and l['goal/h0']['kind']=='same' and
                 rec['joint']['target']['kind']=='same',key)
        if key=='late':
            need(c['fork'] is None and rec['joint']['execution']['kind']=='time','mismatched clocks')
        if key=='seed':need(l['engineSeed']['kind']=='value','unlocked')
        if key=='missing':need(l['senses/h0']['kind']=='missing','unknown')
        if key in ('fork','suffix'):
            need(c['decision']['verdict']=='REJECT_STRICT' and not c['fork']['sameSix'],'different input')
        if key=='suffix':
            need(c['decision']==reports['fork']['comparison']['decision'] and
                 c['fork']==reports['fork']['comparison']['fork'],'post-fork dependence')
        if key=='salt':
            need(c['fork']['oppositeMarginsWithCommonBase'] and c['fork']['sameSix']
                 and c['decision']['verdict']=='NOT_FALSIFIED_OBSERVED_ONLY','entity tie')
        reports[key]=rec
    return reports


def backward(reports):
    # No call to the forward module in this process.
    import inverse
    need(set(reports)==set(NAMES),'example inventory')
    for key in NAMES:
        if key not in BAD:
            inverse.verify(pair(key),reports[key])
    return {k:(r['rejected'] if k in BAD else r['comparison']['decision']['verdict'])
            for k,r in reports.items()}
