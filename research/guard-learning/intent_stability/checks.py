"""Build a standalone reader compatible with sealed source/ and a preflight using that same reader."""


def reader(change,schema):
    return change('verify_gate.py',
        ("    need(pins['intent_control/RELEASE.md']", """    need(pins['intent_stability/PLAN.md']==e['study']['stability']
         and active==e['study']['guarded'] and e['study']['other']=='open','wrong gate variant')
    need(pins['intent_control/RELEASE.md']"""),
        ('patrol-intent-gate/1',schema),
        ('actor, model, seen, domain):','actor, model, seen, domain, renewed):'),
        ('eligible suggested applied ranked','eligible suggested protectedRank veto applied ranked'),
        ("    apply = suggest and mode=='active'", """    need(mode in ('open','guarded'), 'unknown authority')
    protected = bool(previous and previous['ticket']['binding'] in renewed)
    veto = suggest and mode=='guarded' and protected
    need(row['protectedRank'] is protected and row['veto'] is veto, 'wrong source or veto')
    apply = suggest and not veto"""),
        ("""old=previous, oldGoal=row['oldGoal'], suggested=row['suggested'], applied=row['applied'],""",
         """old=previous, oldGoal=row['oldGoal'], suggested=row['suggested'], applied=row['applied'],
                protectedRank=row['protectedRank'], veto=row['veto'],"""),
        ('    pending = []',"""    pending = []
    renewed = set()"""),
        ('ids[who], model, seen, domain)','ids[who], model, seen, domain, renewed)'),
        ('                prior[who]=record',"""                # Derive provenance from the actual cache -> request edge and signed wire.
                if row['branch']=='cache':
                    renewed.add(record['ticket']['binding'])
                prior[who]=record"""),
        ("mode='active' if p.name==e['study']['active'] else 'shadow'",
         "mode='guarded' if p.name==e['study']['guarded'] else 'open'"))


def preflight(change):
    return change('preflight.py',
        ('G = Path(__file__).resolve().parents[1]',"""G=Path.cwd()
sys.path.insert(0,str(G/'intent_stability'))
import policy"""),
        ("    sys.path.insert(0, str(d/'source'))", """    (tmp/'Fixture.cs').write_text(policy.fixture())
    harness['exercise'].__globals__.update(project=policy.project,HERE=tmp)
    sys.path.insert(0, str(d/'source'))"""),
        ("str(G/'intent_control/fieldmeta.py')","str(Path(__file__).with_name('fieldmeta.py'))"),
        ("e['seeds']==[27255,27262]","e['seeds']==release.MATRIX[e['run']]['seeds']"),
        ("'accept', 'active') for k in","'accept', 'open') for k in"),
        ("('active','shadow')","('open','guarded')"),
        ("    cases += [('check_shadow_zero', 'duo', 'accept', 'shadow')]", """    cases += [('long_'+m,'long','accept',m) for m in ('open','guarded')]
    cases += [('guard_'+k,k,'accept','guarded') for k in
              ('duo','expire','interrupt','late','arrive','forced','isolated','empty','noroom','death','zero')]
    cases += [('learn_'+m,'long','learned',m) for m in ('open','guarded')]
    long_cases={}"""),
        ("if layout=='duo' and model=='accept' and mode=='active':", """if layout=='long':
            long_cases[mode,model]=got
        if game=='long_guarded':
            idx=next(i for i,r in enumerate(rows) if r['veto'])
            for field,value in [('veto',False),('protectedRank',False),('applied',True),
                                ('ranked',True),('goal',999),('options',3)]:
                bad=deepcopy(rows)
                bad[idx][field]=value
                try:
                    replay(bad)
                except ValueError:
                    totals['denied']+=1
                else:
                    raise AssertionError('accepted veto tampering '+field)
        if layout=='duo' and model=='accept' and mode=='open':"""),
        ("('mode','shadow')","('mode','guarded')"),
        ("    need(totals['denied']==13 and totals['changed'] and learn['shadow'] and not any(learn['shadow']), 'coverage')",
         """    unguarded=long_cases['open','accept']['choices']
    guarded=long_cases['guarded','accept']['choices']
    need(any(r['protectedRank'] and r['applied'] for r in unguarded) and
         any(r['veto'] for r in guarded) and not any(r['applied'] and r['protectedRank'] for r in guarded)
         and {r['seat'] for r in guarded if r['veto']}=={'h0','h1'}
         and any(r['applied'] and r['frame']>422 for r in guarded)
         and totals['denied']==19 and totals['changed'] and set(learn)=={'open','guarded'}, 'coverage')
    totals['vetoes']={model:sum(r['veto'] for r in long_cases['guarded',model]['choices'])
                      for model in ('learned','accept')}"""))
