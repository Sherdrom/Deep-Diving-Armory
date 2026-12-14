"""R107: write a redacted console slice BEFORE interpreting any raidstate value."""
from math import isfinite
import re
from harness.experience import check, key

VERSION='DDARAID-slice/1'
DIAG='N8-removed-unanimity/1'
BASE=('id','removed','dead','down','captured','lastattacker','hull')
OPT=('entrantVitalityLoss','demand')
FLAG=('removed','dead','down','captured')


def field(token):
    name,eq,value=token.partition('=')
    stamp=key(token)
    if not eq or name not in BASE+OPT:
        return dict(name=None,type='unrecognized',digest=stamp)
    if name in FLAG and value in ('True','False'):kind='bool'
    elif name in ('id','lastattacker','hull') and re.fullmatch(r'0|[1-9][0-9]{0,4}',value) and int(value)<=65535:kind='uint16'
    elif name=='entrantVitalityLoss' and re.fullmatch(r'-?[0-9]{1,15}\.[0-9]{3}',value):kind='real'
    elif name=='demand' and re.fullmatch(r'[a-zA-Z0-9,._-]+',value):
        return dict(name=name,type='opaque',digest=stamp)
    else:return dict(name=name,type='invalid',digest=stamp)
    return dict(name=name,type=kind,raw=value,digest=stamp)


def capture(result,env):
    data=result if isinstance(result,dict) else {}
    rows=data.get('entries')
    entries=[]
    for j,item in enumerate(rows if isinstance(rows,list) else [],1):
        ent=item if isinstance(item,dict) else {}
        text=ent.get('text')
        lines=(text.splitlines() or ['']) if type(text)==str else []
        safe=[]
        for i,line in enumerate(lines,1):
            if 'DDARAID' not in line:continue
            words=line.split()
            fields=[field(w) for w in words[1:]]
            safe.append(dict(number=i,marker=line.startswith('DDARAID ') and
                 line.count('DDARAID')==1 and len(lines)==1 and len(text)<2048,
                 digest=key(line),tokens=fields,missing=[k for k in BASE if not any(x['name']==k for x in fields)],
                 other=sum(x['name'] is None for x in fields)))
        entries.append(dict(index=j,seq=ent.get('seq') if type(ent.get('seq')) is int else None,
            shape=set(ent)=={'text','level','time','seq'} and type(text)==str and
            type(ent.get('time'))==str and ent.get('level') in ('info','warning','error'),
            lines=len(lines),rows=safe))
    return dict(**env,version=VERSION,entries=entries,entryCount=len(entries),
         lineCount=sum(x['lines'] for x in entries),raidCount=sum(len(x['rows']) for x in entries),
         seq=data.get('seq') if type(data.get('seq')) is int else None,
         truncated=data.get('truncated') if type(data.get('truncated')) is bool else None,
         more=data.get('more') if type(data.get('more')) is bool else None,
         shape=isinstance(rows,list) and set(data)=={'entries','more','truncated','seq'},
         extra=len(set(data)-{'entries','more','truncated','seq'}))


def parse(p,prior):
    ids=p['ids']
    check(p['shape'] and p['seq'] is not None and p['more'] is False and p['truncated'] is False,'console envelope')
    check(len(set(ids))==len(ids)==3 and all(type(i)==int and 0<i<=65535 for i in ids),'role ids')
    check(p['raidCount']==len(ids),'raid line count')
    states={}
    for ent in p['entries']:
        check(ent['shape'] and ent['seq']==p['seq']-p['entryCount']+ent['index'] and ent['seq']>0,
              'entry sequence '+str(ent['index']))
        for line in ent['rows']:
            loc='entry '+str(ent['index'])+' line '+str(line['number'])
            check(line['marker'] and not line['other'],loc+' syntax')
            fields={}
            for tok in line['tokens']:
                k=tok['name']
                check(k not in fields,loc+' duplicate '+k)
                check(tok['type']!='invalid',loc+' type '+k)
                if k=='demand':fields[k]=None
                elif k=='entrantVitalityLoss':fields[k]=float(tok['raw'])
                elif k in FLAG:fields[k]=tok['raw']=='True'
                else:fields[k]=int(tok['raw'])
            i=len(states)
            check(fields.get('id')==ids[i],loc+' role order')
            actor=str(ids[i])
            if list(fields)==['id','removed'] and fields['removed'] is True:
                check(p['phase']=='play' and i<2 and any(q['states'][actor]['dead'] is True for q in prior),
                      loc+' short without dead hunter')
                states[actor]={k:True if k=='removed' else None for k in BASE[1:]}
            else:
                check(not line['missing'],loc+' missing '+' '.join(line['missing']))
                check(not any(q['states'][actor]['dead'] is None for q in prior),loc+' actor reappeared')
                check(not any(q['states'][actor]['dead'] is True for q in prior) or fields['dead'],loc+' identity reuse')
                states[actor]={k:v for k,v in fields.items() if k not in ('id','demand')}
    verdict(states,ids,p['tick'])
    return states


def verdict(states,ids,tick):
    h,k,e=[states[str(i)] for i in ids]
    win=(e['dead'] or e['down']) and e['lastattacker'] in ids[:2]
    check(type(win) is bool and not (h['dead'] is None and k['dead'] is None),'two unknown hunters')
    results=set()
    for trial in (False,True):
        both=all(trial if a['dead'] is None else a['dead'] for a in (h,k))
        results.add((win,win or e['dead'] or both or tick==5400))
    check(len(results)==1,'termination ambiguous')
    return results.pop()
