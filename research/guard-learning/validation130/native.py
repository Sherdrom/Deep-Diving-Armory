"""Read the exact engineering capture in memory. No inferred grants or optimizer calls."""
from collections import Counter
import io
import math
from zipfile import ZipFile
from frozen import LIB, PARENT, PLAN, PINS, RAW, require as need, encode, parse, sha, key, lines, match, parent
from intake import decode_slot, single
from pair import sample, merge, prepare_step
from oracle import forward

NAME='probe128-pass-20261214-27RESgwW.zip'
ZIP='5cbaee7d9c6150cd232dd2bab04abf0f1064dbb6968d126710baeab7ac344c39'
FIXED={
    'plan':'544e59fd13661424248d2900b6b064050052a59237500416d981d8bffd112a49',
    'freeze':'278758457f6b4c2f995d7b3709f2c61ea778448ad63bbbbd3acedbba0259ec57',
    'receipt':'f09e6f43d129bd86ae9e6956de06c2db859dcc8190a64bf66efb2073d2d86e0c',
    'bindings':'503de0e9ebe73f6afe5358ce6c49620a5ad6c5a5ecb8c1c22f35ed6122bafc5f',
    'signed':'5257d0a0b975546c1969b057e0b16fd14cce75d64da8f40a0e8c6b64cb34563b'}
RECORD=['d5c21cb75885909a59dceeb216146ca69f644686365c97ef8e149c10418062c1',
        '3f21fde12d1a2f99a90ff995438e370221b3bd0ec0d8fbfe32f2683df464323c']
SOURCE=dict(batch=PLAN['batch'],jobs=PLAN['jobs'],archive=ZIP,records=RECORD,parent=PARENT,**FIXED)
ELIGIBLE=dict(declared=True,sandbox=True,clients=0,manager=True,bots='Normal',member=False,mode='outside-crew')
HOLES=list(range(254,279,2))


class Capture:
    def __init__(self):
        data=(LIB/NAME).read_bytes()
        need(sha(data)==ZIP,'source ZIP')
        self.z=ZipFile(io.BytesIO(data))
        need(len(set(self.z.namelist()))==len(self.z.namelist())==314,'members')
        for name,digest in FIXED.items():
            setattr(self,name,parse(self.get('native/'+name+'.json',digest)))
        self.get('receipt.json',FIXED['receipt'])
        self.capacity=parse(self.get('capacity.json'))
        self.jobs=parse(self.get('native/jobs.json',self.bindings['jobs']))

    def get(self,n,h=None):
        b=self.z.read('evidence/'+n)
        need(not h or sha(b)==h,'member',n)
        return b

    def scope(self,cp):
        p,b,s,r,f=self.plan,self.bindings,self.signed,self.receipt,self.freeze
        need(key(cp)==PARENT['state']==b['state']==p['state'] and cp['policy']==b['policy']==p['model']
             and cp['cursor']==p['cursor']==229 and p['seed']==110 and p['step']==11
             and p['parent']==cp['model']['parent'] and p['previous']==cp['previous'],'wrong parent')
        need(self.get('chain/state.json')==encode(cp) and self.get('chain/model.json')==encode(cp['model'])
             and key(parse(self.get('chain/lineage.json',b['lineage'])))==p['lineage'],'parent copies')
        need(p['scope']=='native' and p['batch']==PLAN['batch'] and p['development'] is True
             and not p['training'] and p['waves']==[[0,1]] and f['fixture'] is False and
             b['schema']=='striped-review/1' and b['denominator']==len(b['entries'])==len(p['jobs'])==
             len(self.jobs)==2 and f['deployment']==b['jobs'] and f['plan']==b['plan']==FIXED['plan']
             and r['freeze']==b['freeze']==FIXED['freeze'] and r['permit']==b['permit']==f['permit']
             and s['hash']==b['receipt']==FIXED['receipt'] and s['bindings']==FIXED['bindings'],'binding')
        need(r['technicalPass'] is True and r['status']=='PASS' and r['training'] is False
             and r['accepted']==r['starts']==r['boots']==2 and r['retries']==r['prelaunch']==0
             and all(d['authorized'] is False and d['trainingEligible'] is True and d['updates']==0
                     for d in (b,r)) and len(r['units'])==2 and r['retirement']==b['retirement']
             and self.capacity['receipt']==FIXED['receipt'],'not a signed unused capture')
        for i,e in enumerate(b['entries']):
            name=PLAN['jobs'][i]
            job=p['jobs'][i]
            need(e['slot']==job['ordinal']==i and job['episode']==name==e['episode'] and
                 e['folder']=='P'+str(i+1) and e['record']==RECORD[i] and job['arm']=='L' and
                 job['model']==p['model'] and job['pair']==p['batch'] and job['authorized'] is False
                 and job['stream']==dict(start=229,seed=110,slot=i,stride=2) and
                 self.jobs[i]==dict(p['scenario'],episode=name,build=parse(self.get('build.json',f['build']))['dda']) and self.jobs[i]['seed']==27255,'job',i)

    def unit(self,i):
        e=self.bindings['entries'][i]
        def get(name,pin=None):
            return self.get('native/'+e['folder']+'/'+name,e[pin] if pin else None)
        ep=parse(get('episode.json','record'))
        rd=parse(get('round1.json','round'))
        rc=parse(get('receipt.json','receipt'))
        ack=parse(get('accepted.json','accepted'))
        spent=parse(get('spent.json','spent'))
        events=lines(get('events.jsonl','events'))
        rt=lines(get('runtime.jsonl','runtime'))
        for k in ('route_inputs','ranks','actions','closure','starts','switches','positions','senses'):
            need(lines(get(k+'.jsonl'))==[r['data'] for r in rt if r['channel']==k],'sidecar',i,k)
        game=PLAN['jobs'][i]
        u=self.receipt['units'][i]
        need(u['receipt']==ack['receipt']==e['receipt'] and rc['record']==RECORD[i]
             and rc['batch']==FIXED['freeze'] and rc['plan']==FIXED['plan'] and spent['plan']==rc['plan']
             and rc['process'] is True and rc['ordinal']==i and rc['status']=='PASS'
             and rc['boot']==rc['starts']==1 and rc['activeTablesEmpty'] is True and
             len(rc['episodes'])==1 and rc['episodes'][0]['clearedTables'] is True and
             rc['episodes'][0]['game']==game and rc['episodes'][0]['record']==e['round']
             and all(x['authorized'] is False and x['updates']==0 for x in (ep,rd,rc)),'unit receipt',i)
        need(ep['schema']=='ordered-six-striped/1' and ep['source']=='native-development'
             and ep['checkpoint']==PARENT['state'] and ep['model']==PARENT['model'] and
             ep['step']==11 and ep['stride']==2 and ep['slot']==i and ep['seed']==110 and
             ep['start']==229 and ep['episode']==rd['episode']==game and ep['batch']==rd['pair']==PLAN['batch']
             and ep['pid']==rd['pid']==rc['pid']==events[0]['pid'] and rd['arm']=='L'
             and ep['evidence']=={k:e[k] for k in ('events','round','runtime')},'record',i)
        bound=single(events,'binding')['data']
        need(bound==rd['binding'] and bound['job']==rd['job']==key(self.plan['jobs'][i]) and
             bound['deployment']==key(self.jobs[i]) and bound['plan']==FIXED['plan'] and
             bound['permit']==self.bindings['permit'] and bound['source']=='sampled-residual' and
             bound['ordinal']==i and events[0]['kind']=='boot' and 'fixture' not in events[0]['data'] and
             events[0]['data']['sha']=='75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62'
             and events[0]['data']['entry']==rc['entry'],'loaded',i)
        need(self.jobs[i]['build'] in {m['sha'] for m in single(events,'content')['data']['mods']}
             and rc['entry']==events[0]['data']['entry'] and events[-1]['data']['authorized'] is False
             and events[-1]['data']['updates']==0 and events[-1]['data']['requests']==rc['draws'],'loaded code',i)
        return ep,rd,rc,events,rt


def read_unit(c,cp,i):
    ep,rd,rc,events,rt=c.unit(i)
    name=PLAN['jobs'][i]
    actors=single(events,'stage')['data']['ids']
    polls=[(ln,x) for ln,x in enumerate(events,1) if x['kind']=='eligibility']
    start=single(events,'stage')['worlds']
    need(len(polls)==5401 and all(x['data']==ELIGIBLE and x['tick']==t and x['worlds']==start+t and
         x['game']==name for t,(_,x) in enumerate(polls)),'eligibility',i)
    source=dict(slot=i,episode=name,pid=rc['pid'],actors=actors,batch=PLAN['batch'],parent=PARENT,
        scope=RAW,status=rc['status'],authorized=rc['authorized'],updates=rc['updates'],
        at90=dict(ticks=rd['verdict']['ticks'],win=rd['verdict']['win']),count=rc['draws'],
        exe=events[0]['data']['sha'],graph=key(single(events,'graph')['data']))
    bundle=decode_slot(PLAN,i,source,events,rt)
    proof=bundle['proof']
    last=proof['first']
    offset=next(j for j,x in enumerate(events) if x['kind']=='binding')
    need(last['ticks']==5400 and last['win'] is False and last['line']==ep['terminalLine']
         and rd['verdict']==ep['verdict'] and rd['verdict']['complete'] is True
         and rd['verdict']['line']+offset==last['line'] and offset==ep['eventOffset']
         and [n+offset for n in ep['verdict']['samples']]==last['polls'] and len(last['polls'])==181
         and actors==ep['actors'] and ep['reward']==bundle['items'][-1][0]['reward']==-1,'endpoint',i)
    need(last['lastActive']==({} if i==0 else {'h1':4611}),'life',i)
    new=[(e,r) for e,r in bundle['items'] if e['kind']=='new']
    n=len(new)
    need(n==ep['multi']==ep['count']==len(ep['requests'])==len(ep['executions'])==
         len(proof['ledger'])==[25,12][i] and not any(a['cache'] for a in proof['ledger']),'coverage')
    terms=[]
    errors=[0.]
    for k,((a,resp),q,execution,loc) in enumerate(zip(new,ep['requests'],proof['ledger'],proof['lines'])):
        where=q['lines']
        ch=loc['choiceE']
        r=loc['inputR']
        need(where==dict(choice=ch,proposal=ch-1,reservation=ch-2,input=r,rank=r+1,
             returned=execution['open']+1) and rt[where['returned']-1]['channel']=='return','line',i,k)
        proposal=events[ch-2]['data']
        rank=rt[r]['data']
        ticket=proposal['ticket']
        need(ticket==q['ticket'] and a['counter']==229+i+2*k and polls[a['frame']][0]>ch and
             a['frame']==ticket['frame'] and sum(a['mask'])>1 and a['issued'] is True
             and a['consumed'] is True and all(encode(a[z])==encode(q[z]) for z in
             ('legal','rows','mask','counter','slot','call','k','frame','seat','seq','issued','consumed')),
             'exported request',i,k)
        need(rank['previousSeq']==q['previous'] and rank['room']==q['origin'] and
             rank['original']==q['reference'] and rank['pick']['status']=='external' and
             q['execution']==ep['executions'][k] and q['execution']['source']==r and
             all(q['execution'][f]==v for f,v in execution.items()) and
             q['valid'] is (execution['outcome']!='censored' and a['issued']),'action binding',i,k)
        ev,u,g=sample(cp['model'],a['rows'],a['mask'],a['counter'])
        independent,v,jac=forward(cp['model'],q['rows'],q['mask'],229+i+k*2)
        need(ev['index']==independent['index']==q['index']==resp['consumedIndex']
             and q['target']==resp['actual']==a['legal'][ev['index']] and
             q['draw']==resp['draw']==u==v and q['probability']==resp['evaluation']['probability']
             and q['evaluation']==resp['evaluation'],'sampling',i,k)
        errors.extend((match(ev,q['evaluation']),match(independent,ev),match(g,jac)))
        terms.append(dict(counter=a['counter'],binding=ticket['binding'],gradient=g,seat=q['seat'],k=k,
            slot=i,frame=a['frame'],candidates=sum(a['mask']),choice=ch,input=r,issued=q['issued'],
            close=execution['close'],end=execution['end'],outcome=execution['outcome'],
            received=execution['received'],valid=q['valid'],index=q['index'],probability=q['probability']))
    if i:
        tail=terms[-1]
        need((tail['counter'],tail['seat'],tail['frame'],tail['end'],tail['outcome'],tail['valid'])==
             (252,'h0',5072,5400,'censored',False),'censor')
    report=dict(episode=name,slot=i,pid=rc['pid'],record=RECORD[i],receipt=c.bindings['entries'][i]['receipt'],
           eligibility=len(polls),samples=len(last['polls']),terminal=last['line'],ticks=last['ticks'],
           death=last['lastActive'],reward=-1,draws=n,multi=n,candidates=sum(x['candidates'] for x in terms),
           bySeat=dict(Counter(x['seat'] for x in terms)),issued=sum(x['issued'] for x in terms),
           delivered=proof['delivered'],cache=proof['cacheReturns'],callbacks=proof['callbacks'],
           closed=proof['closed'],valid=sum(x['valid'] for x in terms),maxError=max(errors))
    return bundle,terms,report


def read_native():
    c=Capture()
    cp=parent()
    c.scope(cp)
    units=[read_unit(c,cp,i) for i in range(2)]
    jobs,terms,stats=zip(*units)
    b=merge(cp,PLAN,list(reversed(jobs)))
    allterms=terms[0]+terms[1]
    need(len(set(x['pid'] for x in stats))==2 and sum(x['candidates'] for x in stats)==1263 and
         len(allterms)==37 and b['status']=='SIGNAL' and b['denominator']==2,'joint')
    retirement=c.bindings['retirement']
    need(retirement['committed'] is False and b['counts']==[25,12] and b['next']==279 and b['skipped']==HOLES
         and all(b[k]==retirement[k] for k in ('used','counts','next','skipped','start','batch')),'retirement')
    match(b['gradient'],[-.5*math.fsum(x['gradient'][j] for x in allterms) for j in range(64)])
    packet=prepare_step(cp,PLAN,b,[key(x) for x in c.bindings['entries']])
    audit=dict(scope='native-pair/130-V',source=SOURCE,ordered=c.bindings['entries'],prepared=packet,
               stats=stats,retirement=retirement,capacity=c.capacity)
    proof=dict(binding=dict(archive=ZIP,grant=FIXED['bindings'],receipt=FIXED['receipt'],policy=PARENT['model'],
               anchor=PARENT['state'],step=11,next=279,source='native',batch=PLAN['batch'],independent=key(audit),
               games=PLAN['jobs'],records=RECORD,signed=FIXED['signed'],freeze=FIXED['freeze'],plan=FIXED['plan']),
               full=dict(denominator=2,feedback='SIGNAL',gradient=b['gradient'],start=229,next=279),
               perEpisode=[dict(s,start=229,next=279,stride=2,empty=0,forced=0,unissued=s['draws']-s['issued'],
                              opposite=[-g for g in v['signed']],signed=v['signed']) for s,v in zip(stats,b['episodes'])],terms=allterms)
    return cp,audit,proof
