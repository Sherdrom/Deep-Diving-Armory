"""Small non-training cases. Neither the real trial schedule nor the oracle is replayed."""
from pair import *


def miniature():
    hdr = dict(start=229,parent=PARENT,jobs=['mini-a','mini-b'],batch='mini',namespace=NS)
    def event(i,kind,frame,**kw):
        return dict(slot=i,job=hdr['jobs'][i],kind=kind,frame=frame,**kw)
    def new(i,mask):
        x = event(i,'new',1,seat='h1',k=0,call=1,seq=1,counter=229+i,rows=[[0,0,0,1,0,.2]]*len(mask),
                  mask=mask,legal=list(range(1,1+len(mask))),issued=False if mask else None,consumed=True)
        x['ticket'] = binding(hdr,i,x)
        return x
    a,b = new(0,[True]),new(1,[])
    done = [event(i,'end',3,complete=True,count=1,reward=1) for i in range(2)]
    link = event(0,'cache',2,seat='h1',sourceSeq=1,executionSeq=2,ticket=a['ticket'])
    base = [(0,a),(0,link),(0,done[0]),(1,b),(1,done[1])]
    return hdr,a,b,done,link,base


def check(root,work):
    cp,_ = load(root)
    hdr,a,b,done,link,base = miniature()
    out = work/'small'
    out.mkdir()
    reports = []
    with Port(work,cp['model'],cp['policy']) as port:
        def reject(label,reason,items,header=hdr,start=229):
            path = out/label
            try:
                collect(path,header,start,iter(items),port)
            except ValueError as err:
                need(str(err)==reason and not (path/'batch.json').exists(),label+' rejection '+str(err))
            else:
                raise ValueError('accepted '+label)
            rows = [json.loads(line) for line in (path/'journal.jsonl').read_bytes().splitlines()]
            need(rows[-1]['kind']=='locked','not locked')
            used = [r['data']['counter'] for r in rows if r['kind']=='reserved']
            need(used==[r['data']['response']['counter'] for r in rows if r['kind']=='consumed'],'used')
            reports.append(dict(case=label,reason=reason,used=used,
                                ends=[r['data']['slot'] for r in rows if r['kind']=='end']))
        trial = dict(streams=[[a,link,done[0]],[b,done[1]]])
        passed = collect(out/'pass',hdr,229,schedule(trial,None),port)
        need(passed['status']=='SKIP' and passed['used']==[229,230] and not any(passed['gradient'])
             and same(passed,read(out/'pass/batch.json')) and port.count==2,'tiny E2E')
        reject('one-job','missing terminal',base[:3])
        reject('interrupted','missing terminal',base[:-1])
        pending = (out/'interrupted/journal.jsonl').read_bytes()
        try:
            collect(out/'interrupted',hdr,229,base,port)
            raise ValueError('reopened pending')
        except FileExistsError:
            need((out/'interrupted/journal.jsonl').read_bytes()==pending,'pending changed')
        reject('duplicate','duplicate or seat',[(0,a),(0,a)])
        reject('after-terminal','after end',base[:3]+[(0,a)])
        reject('stale-parent','parent/domain',[],dict(hdr,parent=dict(PARENT,state='f'*64)))
        reject('native','parent/domain',[],dict(hdr,namespace='native'))
        reject('slot','slot/job',[(1,a)])
        reject('boolean','striped index',[(0,dict(a,k=False))])
        reject('counter','striped index',[(0,dict(a,counter=230))])
        reject('overflow','overflow',[(0,a)],dict(hdr,start=2**63-2),2**63-2)
        reject('old-hole','retired range',[],dict(hdr,start=246),247)
        reject('old-ticket','ticket',[(0,dict(a,ticket=b['ticket']))])
        reject('consumed','consumption',[(0,dict(a,consumed=False))])
        reject('link','link',[(0,a),(0,dict(link,seat='h0'))])
        reject('end-count','terminal',[(0,done[0])])
        reject('mask','candidate mask',[(0,dict(a,mask=[False]))])
        reject('seat-seq','seat sequence',[(0,dict(a,call=2))])
        reject('label','terminal',[(0,dict(done[0],reward=True,count=0))])
        reject('missing-end','terminal',base[:-1]+[(1,dict(done[1],complete=False))])
        need(digest(cp)==PARENT['state'],'parent changed')
        return dict(boot=port.boot,forwards=port.count,accepted=passed,rejected=reports,
                    lockedReopen=True,updates=0,cases=len(reports)+2,
                    interrupted=[json.loads(line) for line in pending.splitlines()])


def smoke(root,work,once):
    """Check the previously produced miniature without a second policy call."""
    import inspect126 as audit
    mini = read(root/'checks.json')
    hdr,a,b,done,link,base = miniature()
    path = work/'small/pass'
    trial = dict(header=hdr,streams=[[a,link,done[0]],[b,done[1]]])
    accepted = mini['accepted']
    check = audit.check_batch(path,trial,[0,0,0,1,1],accepted,0)
    need(check['arrival']==[229,230] and check['endOrder']==[0,1],'journal audit')
    errors = []
    for field,value in [('draw',.5),('index',-1),('probability',.9)]:
        changed = read(path/'batch.json')
        changed['episodes'][0]['samples'][0][field] = value
        try:
            audit.check_batch(path,trial,[0,0,0,1,1],changed,0)
        except ValueError as err:
            need(field in str(err),'wrong first difference')
            errors.append(str(err))
        else:
            raise ValueError('missed '+field)
    pending = work/'pending'
    pending.mkdir()
    (pending/'code').mkdir()
    (pending/'ledger').mkdir()
    persist(pending/'checks.json',mini)
    persist(pending/'smoke.json',{})
    stub = dict(programs={},checks=digest(mini),smoke=digest({}))
    persist(pending/'freeze.json',stub)
    try:
        once(pending,work,digest(stub))
    except ValueError as err:
        need(str(err)=='unfinished ledger locked','pending reopen')
    else:
        raise ValueError('accepted pending')
    return dict(readBack=check,firstDifferences=errors,pendingRejected=True,cases=5,updates=0,forwards=0)
