"""Allowlisted historical referee inputs. Never enter a game, load a plugin or use action rows."""
from pathlib import Path
import zipfile,hashlib,json,io,re,math
BASE=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PACKS={
112:('probe112-partial-20261214-TXxn0ivh.zip','22d047149230b7bd51adfa70c5926ac4bf926c6badfa4ba0208a0695b8487c31'),
107:('n8-adjudication-20261214-V8P4Knmk.zip','7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825'),
108:('probe108-20261214-uj4IVRne.zip','1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46')}
REV='e02e970ae335b2cc107d1e507a2cee6cf41f6559'
VERSION='first-terminal/113-V.1'
BASE107='research/guard-learning/duties/harness/'
PIN107='ef495aaf10fba752f2af07f9ca002b08d1acdea38d2a08284b6da9177550d81c'
NAMES={107:['n107-v8p4knmk-1-27255','n107-v8p4knmk-2-27262'],
       108:['p108-27255','p108-27262'],112:['p112-27255-01']}
KEYS=['id','removed','dead','down','captured','lastattacker','hull']
FLAGS={'dead','removed','captured','down'}
HERE=Path(__file__).resolve().parent
FILES=['cases.py','evidence.py','terminal113.py','review.py','inspect113.py']


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def sha(x):
    return hashlib.sha256(x).hexdigest()


def encode(o):
    def check(x):
        if type(x) is dict:
            need(all(type(k)==str for k in x),'non-string key')
            for v in x.values():check(v)
        if type(x) in (list,tuple):
            for v in x:check(v)
    check(o)
    return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def digest(o):
    return sha(encode(o))


def strict(x):
    def unique(pairs):
        need(len(pairs)==len(dict(pairs)),'duplicate key')
        return dict(pairs)
    return json.loads(x,object_pairs_hook=unique)


def store(folder,name,x):
    with (folder/name).open('xb') as f:f.write(encode(x))


class Bundle:
    def __init__(self,k):
        self.k=k
        name,h=PACKS[k]
        raw=(BASE/name).read_bytes()
        need(sha(raw)==h,'zip identity')
        self.zip=zipfile.ZipFile(io.BytesIO(raw))
        self.root=name[:-4]+'/' if k==112 else ''
        self.members={}
        self.folder='27255/' if k==112 else 'formal/'
    def raw(self,file):
        key=self.root+file
        need(self.zip.namelist().count(key)==1,'archive path '+file)
        b=self.zip.read(key)
        self.members[file]=sha(b)
        return b
    def get(self,name):
        return strict(self.raw(name))
    def jobs(self):
        jobs=self.get('plan.json')['jobs'] if self.k==107 else self.get('jobs.json')
        need([j['episode'] for j in jobs]==NAMES[self.k],'roster')
        for j,n in zip(jobs,[27255,27262]):
            need(j['mode']=='N' and j['tier']==8 and j['seed']==n and j['opening']==f'dda-duty-{n}'
                 and j['rooms']==([71,71,40] if n==27255 else [114,114,142]),'job')
        return jobs
    def stream(self,job,include_end=False):
        # Skip non-referee channels. Endpoint contents are available only after blind sealing.
        key=self.folder+'events.jsonl'
        scope={'sample','motion','death','removed','stage','loaded'}
        if include_end:scope.add('endpoint')
        for index,line in enumerate(self.raw(key).splitlines(),1):
            if not any(b'"kind":"'+tag.encode()+b'"' in line.replace(b' ',b'') for tag in scope):continue
            e=strict(line)
            if e['game']==job['episode'] and e['kind'] in scope:
                yield index,e


def roster(ids):
    need(len(ids)==len(set(ids))==3 and all(type(i)==int and 0<i<=65535 for i in ids),'unique people')


def convert(key,raw):
    if key in FLAGS:
        need(raw in ('True','False'),'boolean')
        return raw=='True'
    if key in ('id','lastattacker','hull'):
        need(re.fullmatch(r'0|[1-9][0-9]{0,4}',raw) and int(raw)<65536,'uint')
        return int(raw)
    if key=='entrantVitalityLoss':
        need(re.fullmatch(r'-?[0-9]{1,15}\.[0-9]{3}',raw),'loss')
        return float(raw)
    need(key=='demand','unknown field')
    return None


def normalize(row,i):
    need(row['id']==i,'actor id')
    if list(row)==['id','removed'] and row['removed'] is True:
        return None
    need(set(row)>=set(KEYS) and row['removed'] is False,'incomplete/ambiguous row')
    return row


def project(t,ids,states):
    h,k,e=states
    need(e is not None,'entrant missing')
    return [t,None if h is None else h['dead'],None if k is None else k['dead'],
            e['dead'],e['down'],e['lastattacker'] in ids[:2]]


def rpc(b,j):
    name=j['episode']
    g=b.get(name+'/registration.json')
    ids=g['hunters']+[g['entrant']]
    roster(ids)
    need(g['source']=='native-development' and g['version']=='N8-native/1' and
         g['geometry']==j['geometry'] and g['opening']==j['opening'] and g['game']==name and
         g['job']==digest(j) and ids[:2]==sorted(ids[:2]),'registration')
    polls=[strict(l) for l in b.raw(name+'/polls.jsonl').splitlines()]
    data=[]
    call=seq=0
    setup=0
    for k,line in enumerate(b.raw(name+'/slices.jsonl').splitlines(),1):
        x=strict(line)
        need(x['version']=='DDARAID-slice/1' and x['rpc']>call and x['source']==g['source']
             and x['episode']==name and x['job']==g['job'] and x['pid']==g['pid']
             and x['command']==digest({'command':'ddaai raidstate '+' '.join(map(str,ids))})
             and x['ids']==ids and x['shape'] and not x['extra'] and
             x['truncated'] is x['more'] is False,'slice binding')
        entries=x['entries']
        need(x['seq']-len(entries)>=seq and len(entries)==x['entryCount']
             and sum(y['lines'] for y in entries)==x['lineCount'],'sequence')
        call,seq=x['rpc'],x['seq']
        states=[]
        for n,ent in enumerate(entries,1):
            need(ent['shape'] and ent['index']==n and ent['seq']==seq-len(entries)+n,'entry')
            for row in ent['rows']:
                need(row['number']==ent['lines']==1 and row['marker'] and row['other']==0,'line')
                f={}
                for token in row['tokens']:
                    key=token['name']
                    need(key not in f,'repeated key')
                    if key=='demand':
                        need(token['type']=='opaque' and len(token['digest'])==64,'opaque')
                        f[key]=None
                        continue
                    typ='bool' if key in FLAGS else ('real' if key=='entrantVitalityLoss' else 'uint16')
                    need(token['type']==typ and token['digest']==digest(key+'='+token['raw']),'field digest')
                    f[key]=convert(key,token['raw'])
                need(row['missing']==[u for u in KEYS if u not in f],'missing mask')
                f.pop('demand',None)
                states.append(normalize(f,ids[len(states)]))
        need(len(states)==x['raidCount']==3 and all(states),'107 full control only')
        if x['phase']=='setup':
            need(not data and x['tick'] is None,'setup time')
            setup+=1
            continue
        pos=len(data)
        t=pos*30
        y=polls[pos]
        need(x['phase']=='play' and t==x['tick']==y['ticks'] and y['pid']==g['pid'] and
             y['episode']==name and abs(y['seconds']-t/60)<.015,'107 clock')
        need(encode(y['states'])==encode({str(a):{u:v for u,v in item.items() if u!='id'}
                    for a,item in zip(ids,states)}),'107 poll correspondence')
        if not pos:need([s['hull'] for s in states]==j['rooms'],'107 start')
        data.append(project(t,ids,states))
    need(setup and len(polls)==len(data),'107 coverage')
    return data,dict(binding=digest(g),source='full-poll-control',motion=0,events=[])


def parse_raw(raw,person):
    need(raw.startswith('DDARAID '),'raw marker')
    f={}
    for pair in raw.split()[1:]:
        key,s,value=pair.partition('=')
        need(s and key not in f,'raw field')
        f[key]=convert(key,value)
    return normalize(f,person)


def probe(b,j):
    linked=b.k==112
    pid=b.get(b.folder+'watch.json')['pid']
    samples=[]
    events=[]
    dead=set()
    gone=set()
    last=None
    motion=0
    stage=None
    ids=[]
    loaded=False
    prev=-1
    for ln,e in b.stream(j):
        t=e['tick']
        d=e['data']
        kind=e['kind']
        need(e['pid']==pid,'wrong PID')
        if kind=='loaded':
            need(not loaded and d['level']==j['start']['level_seed'] and d['sub']==j['fixture']['layout'],'load')
            loaded=True
            continue
        if kind=='stage':
            need(loaded and stage is None and t==0,'stage')
            stage=d
            ids=d['ids']
            roster(ids)
            need([int(x['id']) for x in d['profile']]==ids and
                 [{u:v for u,v in a.items() if u!='id'} for a in d['profile']]==j['profile'],'profile')
            zero=e['worlds']
            continue
        need(stage and t>=prev and e['worlds']==zero+t and t<=5400,'timeline')
        prev=t
        if kind in ('death','removed'):
            i=d['slot']
            need(linked and type(i)==int and 0<=i<=2 and t==motion,'lifecycle order')
            if kind=='death':
                need(i not in dead and i not in gone and d['same'] is True and d['state']['id']==ids[i]
                     and d['state']['dead'] is True and d['state']['removed'] is False,'death identity')
                dead.add(i)
            else:
                need(i in dead and i not in gone and i<2 and t>0 and d['id']==d['prior']['id']==ids[i]
                     and d['lastTick']==t-1 and d['removed'] is True and d['registered'] is d['listed'] is False
                     and last[i]['dead'] is d['prior']['dead'] is True and not d['prior']['removed']
                     and d['prior']['hull']==last[i]['hull'],'removal order')
                gone.add(i)
            events.append([kind,ln,t,i])
        elif kind=='motion':
            need(linked and t==motion and len(d['positions'])==3,'world coverage')
            last=d['positions']
            for i,p in enumerate(last):
                need((p is None and i in gone) or (p is not None and i not in gone and p['id']==ids[i]
                     and p['dead'] is (i in dead)),'identity/revival')
            motion+=1
        else:
            need(kind=='sample' and t==len(samples)*30 and (not linked or motion==t+1)
                 and len(d['positions'])==len(d['raw'])==3,'poll clock')
            for u,tol in [('round',.015),('global',1e-7),('physics',1e-5)]:
                need(abs(d[u]-stage[u]-t/60)<tol,'clock '+u)
            states=[parse_raw(txt,person) for txt,person in zip(d['raw'],ids)]
            for i,(s,p) in enumerate(zip(states,d['positions'])):
                if s is None:
                    need(i<2 and p is None and (not linked or i in gone),'missing without short row')
                else:
                    need(p and [p[u] for u in ['id','dead','down','last','hull']]==
                         [s[u] for u in ['id','dead','down','lastattacker','hull']],'direct state')
                    if linked:
                        need(i not in gone and all(p[u]==last[i][u] for u in ('id','hull','dead')) and
                             p['removed']==s['removed'] and p['captured']==s['captured'],'sample vs motion')
            if not t:need([x['hull'] for x in states]==j['rooms'],'initial rooms')
            samples.append(project(t,ids,states))
    need(samples and (not linked or motion==samples[-1][0]+1),'trace coverage')
    return samples,dict(binding=digest([j['episode'],pid,ids,digest(j)]),
           source='step-lifecycle' if linked else 'sample-only/frozen-rejected',motion=motion,events=events)
