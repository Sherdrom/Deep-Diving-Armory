"""Included only in the no-apphost unit runner. No simulation code in the kit or the evidence reader."""
def stage_samples(worker,mode,case):
    src=Path(sys.argv[3])/mode/case
    need(src.is_dir() and (src/'runtime.jsonl').is_file(),'BCL samples required')
    file=src/'authority.jsonl'
    side=worker/'authority0.jsonl'
    side.write_bytes(file.read_bytes() if file.is_file() else b'')
    def encode(d):
        return (json.dumps(d,sort_keys=True,separators=(',',':'))+'\n').encode()
    game='bcl_'+case
    meta=dict(schema='intent-authority-seal/1',game=game,job=hashlib.sha256(encode(dict(episode=game,ordinal=0))).hexdigest(),
              index=0,actors=[31,52],mode=mode,name=side.name,rows=len(side.read_bytes().splitlines()),
              sha=sha(side),joint=sha(worker/'joint0.jsonl'))
    (worker/'authseal0.jsonl').write_bytes(encode(meta))


def envelope_test(worker,job,records,raw,original,mode):
    import authority_check as ac, intent_spec, evalspec, reconcile
    folder=worker/'capture'
    def verify(columns):
        return ac.envelope(folder,original,mode,columns,need,evalspec.exact)
    seal,payload=verify(reconcile.columns)
    # Synthetic motion join ONLY in the no-apphost test. Never sent to the host reader as game evidence.
    motion=[]
    for r in payload['authority']:
        if r['kind']=='next' and r['data']['body']:
            b=r['data']['body']
            motion.append(dict(kind='life_motion',tick=r['frame'],game=job['episode'],
                               data=dict(positions=[dict(id=r['actor'],x=b['x'],y=b['y'],hull=b['hull'] or 0)])))
    if ac.READER in intent_spec.READERS:
        check=ac.check(worker,job,motion,raw,records,original)
        need(check['seal']==seal and check['review']['rows']==seal['rows'],'independent review')
        if motion:
            motion[0]['data']['positions'][0]['x']+=1
            rejected(lambda:ac.check(worker,job,motion,raw,records,original))
    else:
        rejected(ac.resolve)
    for field in ('sha','rows','job','actors','joint','mode','index','game'):
        def bad(file):
            rows,pin=reconcile.columns(file)
            if file.name=='authseal0.jsonl':
                rows[0][field]=None
            return rows,pin
        rejected(lambda:verify(bad))
