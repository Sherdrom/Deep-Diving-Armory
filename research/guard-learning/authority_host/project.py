"""Strict additive projection on the frozen G1+G2 DDA. No runtime entry."""
from hashlib import sha256
from pathlib import Path
import runpy
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SRC=ROOT/'intent_modules'
BASE={
    'intent_modules/build.py':'802768a1644e5fff0bafa98baf959cf45b9ad9b0163c22f876cf333a8ac55df2',
    'intent_modules/project.py':'bbee9711854b612a11c2958cd151ddc0f73be9543e36489dfcca023d4f31e21f',
    'intent_modules/ModuleInteraction.cs':'6307edf20ef7703eee9f261699cae2807fb760c751c5966399fe038b1792b9fe',
    'intent_modules/ModuleModel.cs':'a5c0df64bf8645cfc8a56412a8acef65215e4c8566862b5711e2830c8e3b6e16',
    'intent_modules/ModuleTasks.cs':'9e41ad3180adc2aee2b5c6e85454e6c890dd2f9138e9898109089074e1ab5d02',
    'modules_host/GateHost.cs':'460bea12e232ce1931bbf5e7456f4e6fd256b2e3b367f6209f8977373edd3457',
    'modules_host/host_patch.py':'005a703f5f05e329e20b58bda281f96accff1da81374be73b1cf05b630246958',
    'modules_host/issue.py':'d32015085b8a5b8c86183bbe7a29d5e9f4db33b2e198653ff5acc1d0a39d75b9',
    'modules_host/readback.py':'338b91e915ea0839783115f00ef20a4156f37d6a89e674c46c9625133c3c1d54',
    'modules_host/check.py':'bdc07642edf50578bab789e9a5597863270a78716fc9e953dcb97b59df084b4e'}
for name,digest in BASE.items():
    if sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
        raise ValueError('frozen input changed '+name)

g2=SimpleNamespace(**runpy.run_path(str(SRC/'project.py')))
once=g2.once


def project(original):
    src=g2.project(original)
    before=src.copy()
    def edit(a,b,file='IntentGate'):
        src[file]=once(src[file],a,b)

    edit('            modules = ReadModules();','''            modules = ReadModules();
            var app=AppDomain.CurrentDomain;
            var cfg=app.GetData(AuthorityKey);
            app.SetData(AuthorityKey,null);
            if (!Enabled(3) || cfg is not Tuple<Action<string>,Func<int>,Action<Action<int>>> tap)
                throw new FormatException("missing authority channel");
            reportAuthority=tap.Item1;
            jointCount=tap.Item2;
            tap.Item3(Motion);''')
    edit('            native();','''            LiveIntent.BeforeNative(c,goal);
            native();
            LiveIntent.AfterNative(c,goal);''','RuntimeTap')
    edit('                Log(c,"end",new {task=t,reason});',
         '                FinishSamples(c,reason);\n                Log(c,"end",new {task=t,reason});')
    edit('        LiveIntent.CloseModules();','        LiveIntent.CloseModules();\n        LiveIntent.EndAuthority(lost);','PatrolBridge')
    edit('                LiveIntent.SawInteraction(__0,__instance.ID);','''            {
                LiveIntent.TryBegin(__0,__instance);
                LiveIntent.SawInteraction(__0,__instance.ID);
            }''')
    edit('        internal static bool Installed()', '''        private static void Postfix(Item __instance,Character __0,bool __runOriginal,bool __result)
        {
            if (__0!=null && GraphActing(__0) && LiveIntent.Enabled(3))
                LiveIntent.TryEnd(__0,__instance,__runOriginal,__result);
        }

        internal static bool Installed()''')
    edit('            m.Tools.LastInteraction=frame;', '            m.Tools.LastInteraction=frame;\n            Seen(c,id);')
    edit('            void Skip(string reason) => RecordModule(c,3,"skip",new {reason,goal});',
         '''            var t=new Checks();
            void Skip(string reason)
            {
                RecordModule(c,3,"skip",new {reason,goal});
                Gate(c,goal,reason,t);
            }''')
    edit('{ Skip("no_task"); return; }','{ t.NoTask=true; Skip("no_task"); return; }')
    call='Live(c,goal,GameMain.GameSession?.RoundDuration ?? double.NaN,task.Deadline,true)'
    edit(call,'TapLive(t,'+call+')')
    # Preserve actual short circuit. Missing health precludes the separate pure CanClimb snapshot.
    edit('if (c.IsClimbing || !c.CanClimb || c.BothHandsDisabled || c.SelectedItem!=null ||',
         'if (Tap(ref t.Occupied,c.IsClimbing || !c.CanClimb || c.BothHandsDisabled || c.SelectedItem!=null ||')
    edit('c.AnimController==null || c.AnimController.InWater)', 'c.AnimController==null || c.AnimController.InWater))')
    for k,call in [('Current','ReferenceEquals(steering.GetCurrentLadder(),ladder)'),
                   ('Next','ReferenceEquals(steering.GetNextLadder(),ladder)'),
                   ('Interactable','item.IsInteractable(c)'),('Allowed','c.CanInteractWith(item,checkLinked:false)'),
                   ('Installed','InteractionObserver.Installed()')]:
        edit(call,'Tap(ref t.'+k+','+call+')')
    edit('            var health=Health(c,out var status);',
         '            t.CheckedStatus=true;\n            var health=Health(c,out var status);')
    edit('            if (!apply) return;','            Gate(c,goal,null,t);\n            if (!apply) return;')
    edit('            bool accepted=item.TryInteract(c,forceSelectKey:true);',
         '''            var bank=BankFor(c);
            bank.InModule=bank.Last;
            bool accepted=item.TryInteract(c,forceSelectKey:true);
            bank.InModule=null;''')
    src['IntentGate']+='\n'+(HERE/'Authority.cs').read_text()
    for k in src:
        for token in ('native();','.TryInteract(','.CanInteractWith(','.IsInteractable(','.GetCurrentLadder(',
                      '.GetNextLadder(','.Choose(','.Seek(','.Score(','.Forward(','.Dispatch('):
            if src[k].count(token)!=before[k].count(token):
                raise ValueError(k+' changed '+token)
    return src


api=SimpleNamespace(**dict(vars(g2),project=project))


def build(work):
    old=SRC/'build.py'
    text=once(old.read_text(),"g2=SimpleNamespace(**runpy.run_path(str(HERE/'project.py')))","g2=projection")
    text=once(text,"'PatrolBridge/IntentRound.SawInteraction']", """'PatrolBridge/IntentRound.SawInteraction','PatrolBridge/IntentRound.TryBegin'],
        'PatrolBridge/InteractionObserver.Postfix':['PatrolBridge/IntentRound.TryEnd'],
        'PatrolBridge/IntentRound.Motion':['PatrolBridge/IntentRound.FinishSamples']""")
    space=dict(__file__=str(old),__name__='authority_build',projection=api)
    exec(compile(text,str(old),'exec'),space)
    space['build'](work)
