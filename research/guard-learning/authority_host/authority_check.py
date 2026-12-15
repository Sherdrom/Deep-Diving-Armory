"""Portable envelope checks. Semantic reconstruction belongs to the independent reader."""
from pathlib import Path
import sys

READER='validation_authority/authority_reader.py'


def envelope(folder,original,mode,columns,need,same):
    i=original['index']
    name='authority%d.jsonl'%i
    rows,sha=columns(folder/name)
    seals,_=columns(folder/('authseal%d.jsonl'%i))
    game=original['episode']
    actors=original['actors']
    expected=dict(schema='intent-authority-seal/1',game=game,job=original['job'],index=i,mode=mode,
                  actors=actors,name=name,rows=len(rows),sha=sha,joint=original['joint']['sha'])
    same(seals,[expected],'independent authority seal')
    streams={}
    for k in ('graph','modules','joint'):
        src=original[k]
        text,pin=columns(folder/src['name'])
        need(len(text)==src['rows'] and pin==src['sha'],'changed joint input '+k)
        streams[k]=text
    for n,r in enumerate(rows,1):
        need(r['schema']=='intent-authority/1' and r['game']==game and type(r['ordinal']) is int and
             r['ordinal']==n and r['seat'] in ('h0','h1') and r['actor']==actors[int(r['seat'][1])],
             'authority envelope')
    return expected,dict(game=game,actors=actors,mode=mode,authority=rows,**streams)


def resolve():
    import evalspec as spec
    import intent_spec as gate
    here=Path(__file__).resolve().parent
    path=here/'authority_reader.py'
    spec.need(READER in gate.READERS and path.resolve()==path and
              spec.sha(path.read_bytes())==gate.READERS[READER],'independent reader required')
    saved=sys.path[:]
    try:
        sys.path.insert(0,str(here))
        import authority_reader
        spec.need(Path(authority_reader.__file__).resolve()==path,'wrong authority reader')
        return authority_reader.review_authority
    finally:
        sys.path[:]=saved


def check(p,job,events,runtime,records,original):
    import evalspec as spec
    from reconcile import columns
    mode=original['modules']['mode']
    seal,params=envelope(p/'capture',original,mode,columns,spec.need,spec.exact)
    spec.need(job['episode']==seal['game'] and spec.key(job)==seal['job'] and
              type(records) is list,'authority job')
    result=resolve()(runtime=runtime,events=events,records=records,**params)
    spec.need(type(result) is dict and result.get('game')==seal['game'] and result.get('mode')==mode
              and type(result.get('rows')) is int and result['rows']==seal['rows'],'authority result')
    return dict(seal=seal,review=result)
