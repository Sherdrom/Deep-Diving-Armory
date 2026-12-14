"""Check supplied postorder certificates bottom-up. No search, action sampling or game creation."""
from collections import Counter
from random import Random
from harness import cutpoints as cp
from harness.cutpoints import duel,pre,require,encode,sha,read,SIDES,LIMITS,CAP


def verify_case(meta,b,actor,proof,limits=LIMITS):
    nodes,cuts = proof['nodes'],proof['cuts']
    require(proof['line']==meta['line'] and cuts,'Wrong case')
    k,side = meta['k'],meta['side']
    mine = 0 if side=='seekers' else 1
    seed = Random(meta['stream']+('/r' if mine==0 else '/s'))
    draws = {i:seed.random() for i in range(1,13)}
    goal = meta['start'][2]
    def respond(history,current):
        last = history[-1]
        seen = current if b.distance[last][current]<=2 else None
        view = duel.View(tuple(history),b.links[last],goal,seen)
        return actor.choose(b,view,draws[len(history)])
    def equivalent(index,pos,trail):
        a,h,_,_ = nodes[index]
        return a==pos and len(h)==len(trail) and h[-1]==trail[-1] and (mine==1 or h==trail)
    def witness(trace,t):
        require(trace[:t]==meta['prefix'][:t] and pre.terminal(b.links,meta['start'],trace)==side,
                'Invalid witness prefix or winner')
        result = duel.referee(b,tuple(meta['start']),trace)
        history = []
        for q,(before,after) in enumerate(zip(trace,trace[1:]),1):
            history.append(before[1-mine])
            require(respond(history,before[mine])==after[1-mine],'Witness action or clock')
        return result

    outcomes,keys = [],set()
    offset = 0
    budgets = list(limits)
    charged = set()
    for num,cut in enumerate(cuts):
        t,root = cut['t'],cut['root']
        phase = int(num>0)
        require(t==k-num and t>=1 and (not num or cuts[num-1]['status']=='no'),'Unjustified earlier cut')
        if root=='cut':
            require(not budgets[phase] and cut==dict(t=t,root='cut',status='unknown',edges=0,expanded=0,
                    reuse=0,cross=0),'Unjustified truncation')
            continue
        require(type(root) is int and offset<=root<len(nodes),'Bad root index')
        prefix = meta['prefix'][:t]
        require(nodes[root][:2]==[prefix[-1][mine],[p[1-mine] for p in prefix]],'Root state')
        edges = reused = cross = 0
        for i in range(offset,root+1):
            pos,h,y,arcs = nodes[i]
            turn,other = len(h),h[-1]
            key = (turn,pos,other if mine else tuple(h))
            require(t<=turn<=12 and key not in keys and y in b.links[other] and type(y) is int
                    and respond(h,pos)==y,'Duplicate, illegal or wrongly timed decision')
            keys.add(key)
            moves = list(b.links[pos])
            if i==root and num==0:
                moves = [x for x in moves if x in meta['tried']]+[x for x in moves if x not in meta['tried']]
            require(0<len(arcs)<=len(moves) and [edge[0] for edge in arcs]==moves[:len(arcs)],'Wrong edge order')
            final = 'no'
            for x,dst in arcs:
                require(final=='no' and type(x) is int,'Continued after unresolved edge')
                edges += 1
                seeker,runner = (y,x) if mine else (x,y)
                if x==y:
                    result = 'meet'
                elif x==other and y==pos:
                    result = 'swap'
                elif runner==goal:
                    result = 'escape'
                else:
                    result = 'timeout' if turn==12 else None
                if result:
                    require(dst==result,'Wrong terminal priority')
                    if (mine and result=='escape') or (not mine and result in ('meet','swap')):
                        final = 'yes'
                elif dst=='cut':
                    final = 'unknown'
                else:
                    require(type(dst) is int and 0<=dst<i and equivalent(dst,x,h+[y]),'Mismatched nonterminal edge')
                    if dst in charged:
                        require(outcomes[dst]=='no','Nonnegative reuse')
                        reused += 1
                        cross += dst<offset
                    else:
                        require(dst>=offset and nodes[dst][:2]==[x,h+[y]],'Unattached history')
                        charged.add(dst)
                    final = outcomes[dst]
            if final=='no' and len(arcs)<len(moves):
                final = 'unknown'
            outcomes.append(final)
        charged.add(root)
        require(len(charged)==root+1,'Orphan evidence')
        budgets[phase] -= edges
        verdict = outcomes[root]
        require(budgets[phase]>=0 and (verdict!='unknown' or not budgets[phase]),'Missing edge or invalid cap')
        expected = dict(t=t,root=root,status=verdict,edges=edges,expanded=root-offset+1,reuse=reused,cross=cross)
        if verdict=='yes':
            trace = prefix.copy()
            cursor = root
            while type(cursor) is int:
                _,_,y,arcs = nodes[cursor]
                x,cursor = arcs[-1]
                trace.append([y,x] if mine else [x,y])
            require(witness(trace,t)==cursor,'Wrong witness end')
            expected['witness'] = trace
        require(cut==expected,'Cut summary mismatch')
        offset = root+1
    require(offset==len(nodes) and (cuts[-1]['status']!='no' or cuts[-1]['t']==1),'Incomplete descent')
    main = cuts[0]
    if main['status']=='yes':
        tag = 'tried' if main['witness'][k][mine] in meta['tried'] else 'untried_only'
    elif main['status']=='no':
        tag = {'no':'from_start_no','unknown':'earlier_unknown','yes':'earlier'}[cuts[-1]['status']]
    else:
        tag = 'unknown'
    latest = cuts[-1]
    lead = k-latest['t'] if latest['status']=='yes' else None
    if main['status']=='unknown':
        arcs = nodes[main['root']][3] if main['root']!='cut' else []
        finished = len(arcs)>len(meta['tried']) or (len(arcs)==len(meta['tried']) and all(
            (type(x) is int and outcomes[x]=='no') or (type(x) is str and x!='cut') for _,x in arcs))
        reason = 'trigger limit: untried' if finished else 'trigger limit: tried'
    else:
        reason = 'earlier limit' if tag=='earlier_unknown' else None
    return dict(**meta,category=tag,at_trigger=main['status'],lead=lead,reason=reason,cuts=cuts)


def aggregate(rows):
    by = Counter(x['category'] for x in rows)
    count = Counter(x['at_trigger'] for x in rows)
    usage = {}
    for name,span in [('trigger',slice(0,1)),('earlier',slice(1,None))]:
        usage[name] = {field:sum(c[field] for x in rows for c in x['cuts'][span])
                       for field in ('edges','expanded','reuse','cross')}
    return dict(n=len(rows),graphs=len({x['graph'] for x in rows}),outcomes=count,categories=by,
        bounds=[count['yes'],count['yes']+count['unknown']],usage=usage,
        earlier_by=Counter(str(x['lead']) for x in rows if x['category']=='earlier'))


def verify(root,cases):
    dest = root/'evidence'
    files,results = {},[]
    require({p.name for p in dest.iterdir()}=={str(m['line'])+'.json' for m,_,_ in cases},'Coverage')
    for meta,b,opp in cases:
        name = str(meta['line'])+'.json'
        proof = read(dest/name)
        results.append(verify_case(meta,b,opp,proof))
        require(encode(proof)==(dest/name).read_bytes(),'Noncanonical evidence')
        files[name] = sha(proof)
    summary = {}
    for side in SIDES:
        rows = [x for x in results if x['side']==side]
        summary[side] = {'all':aggregate(rows)}
        for key in ('family','opponent','result','graph','k'):
            summary[side][key] = {str(value):aggregate([x for x in rows if x[key]==value])
                                 for value in sorted({x[key] for x in rows})}
    edges = sum(cut['edges'] for x in results for cut in x['cuts'])
    require(edges<=CAP,'Global cap')
    return dict(edges=edges,sides=summary,conditions=results),files
