"""Compile the same ten source units with a miniature clock, two players and hand paths."""
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from project_resume import project, policy
from policy import G, need


def shared(original):
    """Supply the Listen enum and explicit observations in the stub only."""
    result=dict(original)
    text=result['WorldTypes']
    once=policy.adapter()['once']
    for a,b in [
        ('enum GuardAction { Guard, Patrol }','enum GuardAction { Guard, Patrol, Listen }'),
        ('public bool IsIncapacitated => false;', 'public bool IsIncapacitated { get; set; }'),
        ('public object? AIController => null;', 'public HumanAIController? AIController { get; set; }'),
        ('public SyntheticPath? CurrentPath => null;', 'public SyntheticPath? CurrentPath { get; set; }'),
        ('public object? SteeringManager => null;', '''public IndoorsSteeringManager SteeringManager { get; } = new();
        public SyntheticPath? Path { set => SteeringManager.CurrentPath=value; }
        public HumanAIController() { Path=new(false,false); }''')]:
        text=once(text,a,b)
    result['WorldTypes']=text
    return result


def fixture():
    once=policy.adapter()['once']
    body=policy.fixture().replace('"open"','"single"')
    body=once(body,'int end=layout=="long"', 'int end=layout=="pause_deadline" ? 375 : layout=="long"')
    body=once(body,'false,GuardAction.Guard,false);',
              '''false,layout.StartsWith("pause_") && tick>1 && layout!="pause_prior"
                ? GuardAction.Listen : GuardAction.Guard,false);''')
    return once(body,'if(layout=="long")', (HERE/'Trials.cs').read_text()+'            else if(layout=="long")')


def configure(loader, directory):
    exercise=loader['exercise']
    original=exercise.__globals__['inputs']
    def inputs():
        data=original()
        source=data['fixture_sources']
        return dict(data,fixture_sources=lambda:shared(source()))
    exercise.__globals__.update(HERE=directory, project=project, inputs=inputs)
    return exercise


ALLOW={'short','duo','twice','edge','renew'}
REJECT={'deadline','late','badpath','unknown','other','emergency','contact','disturbed','replaced',
        'prior','moved','leave','stun'}


def cases():
    return [(case+'_'+mode,'pause_'+case,'accept' if case=='renew' else 'learned',mode)
            for case in sorted(ALLOW | REJECT) for mode in ('single','resume')]


def lines(p):
    return list(map(json.loads,p.read_bytes().splitlines()))


def inspect(folder,case,mode):
    decisions=lines(folder/'intent.jsonl')
    raw=lines(folder/'runtime.jsonl')
    pending=[d for d in decisions if d['pauseAt'] is not None]
    taken=[d for d in decisions if d['restored']]
    expected=int(case in ALLOW)*(2 if case=='duo' else 1)
    # The baseline re-ranked at frame 36, so its second switch interrupts a fresh ranked action.
    if case=='twice' and mode=='single':
        expected=2
    need(len(pending)==expected and len(taken)==expected*int(mode=='resume'),
         'wrong pause gating '+case+' '+mode)
    def events(channel):
        return [x['data'] for x in raw if x['channel']==channel]
    issue=events('execution')
    closed=events('actions')
    returned=events('return')
    need(len(returned)==len(decisions) and len(issue)==len(closed),'missing end')
    need(len([x for x in issue if x['legal'] is None])==len(taken),'resume did not reach execution')
    for d in pending:
        if mode=='single':
            need(d['ranked'] and d['branch']=='no_goal','baseline suppressed')
            continue
        need(not d['ranked'] and not d['eligible'] and not d['applied'] and
             d['branch']=='cache' and d['reason']=='interrupted' and d['goal']==d['rankGoal'] and
             0 < d['frame']-d['pauseAt']<=60 and not d['options'], 'bad restore')
        post=[x for x in issue if x['seat']==d['seat'] and x['seq']==d['rankSeq']+1]
        need(len(post)==1 and post[0]['legal'] is None and post[0]['goal']==d['goal'],'wrong destination')
        final=next(x for x in closed if x['actor']==d['seat'] and x['seq']==post[0]['seq'])
        need(final['issued']==d['frame'] and final['requests']>0,'missing actual dispatch')
        follow=next(x for x in decisions if x['frame']==d['frame']+1 and x['seat']==d['seat'])
        need(follow['reason']=='unranked_resume' and not follow['ranked'],'new authority on resume')
    if case=='twice':
        need(decisions[-1]['frame']==68 and decisions[-1]['ranked'], 'chained suspension')
    if case=='renew':
        need(any(x['applied'] for x in decisions), 'no prior voluntary goal')
    return dict(calls=len(decisions), ranks=len(events('ranks')), recovered=len(taken))


def run(parent):
    helper=runpy.run_path(str(G/'intent_commitment/check.py'))
    models,low=helper['models'](parent)
    with TemporaryDirectory(dir='/private/tmp',prefix='patrol-pause-') as tmp:
        root=Path(tmp)
        loader=runpy.run_path(str(G/'intent_gate/check.py'))
        (root/'Fixture.cs').write_text(fixture())
        out=configure(loader,root)(root,loader['original'](),cases(),models,low,helper['encode'],True)
        results={}
        for name,layout,_,mode in cases():
            results[name]=inspect(out/name,layout[6:],mode)
        for case in REJECT:
            a,b=[out/(case+'_'+name) for name in ('single','resume')]
            # Episode IDs and evaluation draws are distinct. Compare structure, not random choices.
            need(results[a.name] == results[b.name] and results[a.name]['recovered']==0, 'fallback')
        return dict(status='BCL_ONLY', cases=results, starts=0, training=False)


if __name__=='__main__':
    print(json.dumps(run(Path(sys.argv[1])),sort_keys=True,separators=(',',':')))
