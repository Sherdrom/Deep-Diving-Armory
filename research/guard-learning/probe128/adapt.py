"""Only edit pinned copies in the private build. Keep 127's scheduler, clocks and guards."""
def once(s,a,b):
    if s.count(a)!=1:raise ValueError('anchor '+a[:110])
    return s.replace(a,b)

def span(s,a,b,v):
    i=s.index(a)
    return once(s,s[i:s.index(b,i)],v)

def session(s):
    s=once(s,'using static Residual;','using static Learning.Residual;')
    s=once(s,'    public long Cursor {get; private set;}','    long local;')
    s=once(s,'Start=Cursor=N(cp,"cursor");','Start=N(cp,"cursor");')
    s=once(s,'S(p,"schema")=="probe-plan/118"','S(p,"schema")=="striped-capture/1"')
    s=once(s,'S(p,"job")==Hash(jobs) && S(p,"episode")==game',
'''Hash(jobs)==Trust.Single[Resident.Ordinal] && S(p,"batch")==Trust.Batch &&
              S(p.GetProperty("jobs")[Resident.Ordinal],"episode")==game && Hash(plan)==Trust.Plan''')
    s=s[:s.index('    public DecisionPort.Receipt Choose')]+'''    public DecisionPort.Receipt Choose(string wire,string seat,int seq,int tick,int origin,int[] legal,long counter) {
        Check(checked(Start+2*(local+1))>counter && counter==Start+2*local+Resident.Ordinal,"stripe");
        var r=decisions.Choose(wire,seat,seq,tick,origin,legal,Enumerable.Repeat(true,legal.Length).ToArray(),counter);
        Check(r.counter==counter,"draw cursor");
        local++;
        return r;
    }
}
'''
    return s

def resident(s,source):
    s=once(s,'// Observation only. The real ranker must agree with its own ordered native return.','using Learning;')
    s=span(s,'        foreach(string f in new[]{"model"', '        foreach(var p in new[]{("permit"', '')
    s=once(s,'    readonly string game;', '    readonly string game;\n    readonly Session116 session;')
    s=once(s,'        App.SetData("eval120.learned",false);','''        byte[] Read(string k)=>File.ReadAllBytes(k+".json");
        session=new Session116(Read("model"),Read("state"),Read("original"),game,Read("plan"),Read("parent"),Read("jobs"));
        Check(session.Start==Trust.Start && session.Step==Trust.Step && session.Seed==110 && session.State==Trust.State,"batch parent");
        App.SetData("eval120.learned",true);''')
    s=once(s,'baseline=Trust.Baseline,cursor=0,source="native-route-v6",authorized=false',
'''baseline=Trust.Baseline,cursor=session.Start,source="sampled-residual",authorized=false,
             batch=Trust.Batch,slot=Ordinal,stride=2,seed=session.Seed,step=session.Step,model=Trust.Model,state=session.State''')
    s=span(s,'        publish("proposal"', '    const BindingFlags F=', '''        long counter=checked(session.Start+2L*Count+Ordinal);
        Check(checked(session.Start+2L*(Count+1))>counter,"complete stripe");
        publish("reservation",new {batch=Trust.Batch,slot=Ordinal,k=Count,counter,ticket,model=Trust.Model,state=Trust.State});
        // Publish closes the append stream. Sync that inode before entering the sampler.
        string path=Path.Combine(Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT"),"events.jsonl");
        using(var sync=new FileStream(path,FileMode.Open,FileAccess.Write,FileShare.Read)) sync.Flush(true);
        var sample=session.Choose(wire,seat,seq,frame,origin,legal,counter);
        Check(sample.ticket==new Port.Ticket(game,seat,seq,ticket.call,frame,ticket.binding),"consumption");
        publish("proposal",new {ticket,mask=Enumerable.Repeat(true,legal.Length).ToArray(),sample});
        publish("choice",new {ticket,source="sampled-residual",n=++Count,nIndex=n,original,index=sample.index,target=sample.target});
        return sample.index;
    }
''')
    s=once(s,'GetData("eval120.learned") is false','GetData("eval120.learned") is true')
    s=once(s,'requests,cursor=0,updates=0','requests,cursor=Trust.Start,slot=Ordinal,stride=2,updates=0')
    for f in ('Policy.cs','Residual.cs','Session116.cs'):
        x=source(f)
        s+='\nnamespace Learning {\n'+(session(x) if f=='Session116.cs' else x)+'\n}\n'
    return s

def journal(s):
    s=span(s,"    if j['arm']=='N':","    target=legal[idx]",'''    from policy import check_sample
    need(j['arm']=='L' and rank['pick']['status']=='external','live L')
    idx,err=check_sample(j,model,i,ticket,legal,values,mask,proposal['sample'])
''')
    return once(s,"counter=i if j['arm']=='L' else None","counter=proposal['sample']['counter']")

def life(s):
    s=s.replace("('proposal','choice')","('reservation','proposal','choice')")
    s=once(s,'a,b=events[line:line+2]','reserve,a,b=events[line:line+3]')
    s=once(s,"need(a['kind']=='proposal'","need(reserve['kind']=='reservation' and reserve['tick']==t and reserve['data']['ticket']==ticket and a['kind']=='proposal'")
    return once(s,'proposal=line+1,choice=line+2','reservation=line+1,proposal=line+2,choice=line+3')

def decode(s):
    s=once(s,"need(j['arm']=='N'","need(j['arm']=='L'")
    s=once(s,'    model=None',"    import policy\n    model=parent(p)['model']")
    s=once(s,'    nerr=max(map(evaluate,records)',"    policy.stripe(j,ev,records)\n    nerr=max(map(evaluate,records)")
    s=once(s,"['cursor']==summary['draws']","['requests']==summary['draws']")
    return s.replace('process-diagnostic/127','striped-episode/128').replace('trainingDraws=0','trainingDraws=summary["draws"]')

def unit(s):
    s=once(s,"cursor=0,source='native-route-v6',authorized=False",
           "cursor=START,source='sampled-residual',authorized=False,\n          batch=plan['batch'],slot=ordinal,stride=2,seed=110,step=11,model=MODEL,state=PARENT")
    s=once(s,'requests=n,cursor=0','requests=n,cursor=START,slot=ordinal,stride=2')
    s=once(s,'cursor=0)','cursor=START)')
    return once(s.replace('process-receipt/127','process-receipt/128'),'draws=0,updates=0','draws=record["stats"]["draws"],updates=0')

def controller(s):
    s=s.replace('dda-p127-spent-','dda-p128-spent-')
    s=once(s,"    need(not any((g/k).exists() for k in ('model.json','state.json','original.json')),'no learner')",
'''    for name,src in assets(p,c.test).items():
        need(pin(g/name)==pin(src) and (g/name).stat().st_nlink==1,'learning asset '+name)''')
    s=once(s,"        write(g/'jobs.json',self.deploy)","""        for name,src in assets(self.p,self.test).items():shutil.copyfile(src,g/name)
        write(g/'jobs.json',self.deploy)""")
    s=once(s,"        write(d/'round1.json',record)","""        write(d/'round1.json',record)
        import export
        write(d/'episode.json',export.episode(d,record,self.test))""")
    s=once(s,"        write(f/'receipt.json',receipt)","""        write(f/'receipt.json',receipt)
        import export
        write(f/'bindings.json',export.bind(self_root=p,test=test,receipt=receipt))""")
    s=once(s,"        write(f/'signed.json',dict(hash=sha(actual),end=now(),elapsed=now()-start,claim=pin(marker)))",
"""        end=now()
        write(f/'signed.json',dict(hash=sha(actual),end=end,elapsed=end-start,claim=pin(marker),bindings=pin(f/'bindings.json')))""")
    s=once(s,"    total=len(checks)+count+5+read(p/'offline.json')['cases']","""    import cases
    extra=cases.mutations(p)
    write(f/'mutations.json',extra)
    total=len(checks)+count+5+read(p/'offline.json')['cases']+len(extra)""")
    s=s.replace('count<=14 and total<=60','count<=20 and total<=96')
    return s

def reviewer(s):
    s=once(s,"    o,g,jobs=check(p,test)","    o,g,jobs=check(p,test)\n    parent(p)")
    s=once(s,"'plan125.json','receipt125.json','freeze125.json'","'plan127.json','receipt127.json','freeze127.json'")
    s=once(s,"c['cases']<=60 and c['children']<=14","c['cases']<=96 and c['children']<=20 and (p/'dry/mutations.json').is_file()")
    s=once(s,"rec0['stats']['draws']==0","rec0['stats']['draws']==rec0['stats']['new']==rec['draws']")
    s=once(s,'    return rec,rec0',"""    import export
    rec['record']=key(export.episode(d,rec0,test))
    if (d/'episode.json').exists():need(pin(d/'episode.json')==rec['record'],'record')
    return rec,rec0""")
    s=once(s,"    return dict(schema='staggered-check/127',status=('FIXTURE' if test else 'PASS') if overlap>0 else 'NO_OVERLAP',",
"""    import export
    claim=export.retirement(p,test)
    return dict(schema='striped-receipt/128',status='FIXTURE' if test else 'PASS',retirement=claim,""")
    s=once(s,'technicalPass=not test and overlap>0','technicalPass=not test,overlapObserved=overlap>0')
    s=once(s,'draws=0,updates=0',"draws=sum(claim['counts']),updates=0,trainingEligible=not test,")
    s=s.replace('trainingEligible=not test,,','trainingEligible=not test,')
    s=once(s,"        path=p/sys.argv[1]/'signed.json'","""        import export
        need(key(export.bind(p,test,result))==pin(p/sys.argv[1]/'bindings.json'),'binding set')
        path=p/sys.argv[1]/'signed.json'""")
    return once(s,"sign['elapsed']<900","sign['elapsed']<900 and sign['bindings']==pin(path.parent/'bindings.json')")
