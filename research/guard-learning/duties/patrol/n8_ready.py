"""R106: native server configuration and status contract. No transport in this module."""
import json
import re
from xml.etree import ElementTree as ET

POLICY = dict(IsPublic='False', RequireAuthentication='False', enableupnp='false', AutoRestart='False',
              SaveServerLogs='False', AllowModDownloads='False', AllowFileTransfers='False',
              port='39904', queryport='39905')
COMMON = {'running','pids','online','buildApprovalForm'}
OUTER = COMMON | {'health','reason','approvalStatus'}
HEALTH = set('alive pid screen inRound isMultiplayer connected connecting localCharacterId clientCount mainMenu pendingLogs seq'.split())
WAIT = ('update-timeout','loopback-refused','initializing')
MAX_QUERIES, MAX_SECONDS = 60, 120


def require(value, reason):
    if not value: raise ValueError(reason)


def settings(xml, secret=None):
    """Check exact keys plus case/namespace duplicates; never return the secret."""
    root = ET.fromstring(xml)
    require(root.tag=='serversettings','settings root')
    canonical = {k.casefold():k for k in [*POLICY,'password']}
    require(len(canonical)==len(POLICY)+1,'setting names')
    for item in root.iter():
        for k in item.attrib:
            exact=canonical.get(k.split('}')[-1].casefold())
            require(not exact or (item is root and k==exact),'ambiguous setting')
        require(item.tag.split('}')[-1].casefold() not in canonical,'nested setting')
    require(all(root.get(k)==v for k,v in POLICY.items()),'configuration override or missing')
    password=root.get('password')
    require(password==('' if secret is None else secret) and
            (secret is None or re.fullmatch('[a-f0-9]{64}',secret)),'password binding')
    return dict(POLICY,unique=True,strong=secret is not None)


def strict_json(data):
    def consume(pairs):
        obj=dict(pairs)
        require(len(pairs)==len(obj),'duplicate key')
        return obj
    return json.loads(data,object_pairs_hook=consume)


def offline_reason(status,reason):
    if status in ('Missing','Disabled'):return 'plugin-'+status.lower()
    if not isinstance(reason,str):return 'invalid-reason'
    if status is None and reason.startswith('Game 504: '):
        try:body=strict_json(reason[10:])
        except ValueError:return 'invalid-reason'
        if body=={'error':'Game update timed out after 3 seconds.'}:return 'update-timeout'
    prefix='DedicatedServer loads enabled packages without an approval window. '
    if status=='Enabled' and reason.startswith(prefix):
        tail=reason[len(prefix):]
        if tail=='Game plugin offline at 127.0.0.1:39906: Connection refused (127.0.0.1:39906)':
            return 'loopback-refused'
    return 'unclassified'


def integer(x):
    return type(x) is int and x>=0


def redact(raw):
    """Presence and a closed vocabulary, including explicit nulls, not raw status/error text."""
    status=raw if isinstance(raw,dict) else {}
    body=status.get('health')
    h=body if isinstance(body,dict) else {}
    approval=status.get('approvalStatus')
    screen=h.get('screen')
    safe=dict(fields=sorted(OUTER.intersection(status)),healthFields=sorted(HEALTH.intersection(h)),
        extra=bool(status.keys()-OUTER or h.keys()-HEALTH),
        approval=approval if approval in (None,'Enabled','Missing','Disabled') else 'other',
        reason=offline_reason(approval,status.get('reason')) if 'reason' in status else None,
        screen=None if screen is None else 'lobby' if screen=='NetLobbyScreen' else
             'other' if isinstance(screen,str) and screen else 'invalid',
        local='none' if h.get('localCharacterId') is None else 'present')
    for obj,src,dst,typ in [(status,'running','running',bool),(status,'online','online',bool),
            (status,'buildApprovalForm','form',bool),(h,'pid','pid',int),(h,'clientCount','clients',int),
            (h,'seq','seq',int),(h,'pendingLogs','pending',int),
            *((h,k,k,bool) for k in ('alive','inRound','isMultiplayer','connected','connecting','mainMenu'))]:
        v=obj.get(src)
        safe[dst]=v if type(v) is typ else None
    p=status.get('pids')
    safe['pids']=p if type(p) is list and all(integer(k) for k in p) else None
    return safe


LOAD_SECONDS=180


def acceptance(reply,job,root):
    # Only the private, hash-checked sub path from the exact in-flight request is accepted.
    fields={'submarine','file_path','mode','level_seed','startRequested','inRound'}
    x=reply if isinstance(reply,dict) else {}
    start=job['start']
    return dict(fields=sorted(fields.intersection(x)),schema=set(x)==fields,
        requested=x.get('startRequested') is True,
        mode=x.get('mode')==start['mode']=='sandbox',
        seed=x.get('level_seed')==start['level_seed']==job['opening'],
        path=x.get('file_path') in (start['sub_path'],str(root/start['sub_path'])),
        sub=x.get('submarine')==job['fixture']['layout'],
        inRound=x.get('inRound') if type(x.get('inRound')) is bool else None)


def check_ack(a):
    for k in ('schema','requested','mode','seed','path','sub'):
        require(a[k] is True,'start '+k)
    require(type(a['inRound']) is bool,'start inRound')


def classify(row,pid,binding,seen_online,loading=False):
    require(integer(pid) and pid>0 and row['pids']==[pid] and row['running'] is True,'process mismatch')
    require(not row['extra'] and type(row['online']) is bool and type(row['form']) is bool,'status schema')
    if not row['online']:
        require((binding and not seen_online) or (loading and seen_online and not binding),'lost health')
        require(set(row['fields'])==COMMON|{'approvalStatus','reason'} and not row['healthFields'],'offline schema')
        if loading:
            require(row['approval'] is None and row['reason']=='update-timeout' and row['form'] is False,
                    'loading offline')
        else:
            require(row['reason'] in WAIT[:2], 'offline '+row['reason'])
        return row['reason']
    require(set(row['fields'])==COMMON|{'health'} and set(row['healthFields'])==HEALTH,'health shape')
    require(row['pid']==pid and row['alive'] is True and row['screen']!='invalid' and
            integer(row['seq']) and integer(row['pending']) and type(row['inRound']) is bool and
            type(row['mainMenu']) is bool and type(row['connected']) is bool and
            row['isMultiplayer'] is row['connected'],'health identity')
    require(row['clients']==0 and row['connecting'] is False and row['local']=='none','client or missing count')
    require(not (row['inRound'] and row['mainMenu']),'contradictory state')
    if binding:require(not row['inRound'],'unexpected round')
    if row['mainMenu']:
        require(row['connected'] and row['screen']=='lobby','false lobby')
        return 'lobby'
    if binding:
        require(row['screen']!='lobby','incomplete lobby')
        return 'initializing'
    require(row['connected'] and row['screen'] is not None,'server disconnected')
    return 'active' if row['inRound'] else 'transition'
