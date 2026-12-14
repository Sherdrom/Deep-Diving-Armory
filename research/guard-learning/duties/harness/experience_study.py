"""R88 offline conversion. No games, fitting or alternate targets."""
import json
import os
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from harness import action_replay as ar,crew_modules as core,wing_increment as wing
from harness.experience import Stream,check,encode,fields,key

ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
N8=ARCH/'n8-timeline-20261213-0jaao89.zip'
RAW='69963737203418f4af2d4bc3660ba34b6fd982e439e8f958b73affe77d35e031'
NET=ARCH/'crew-modules-20261214-epnKD3DY.zip'
ZIP='f7f40aeac1f215aa2584ee2bab0c3431f764d45f4b4c3da958597f7f9684add6'
SEAL='91460c879b01fc9f8dea21a0600157b949df26b9b80e56a87e3f06e3debdcedf'
RECEIPT='78864f5967c399ed071e3a49e932b9618b94d32e180867d78aafa2e65f4631e7'
IMPORTED='d2955eb1b0d3060308de6893d1aaecfa995e4e9d6f91bb8fcbba49f3d82769a8'
FIRST='523ba8e8c69225baa470fce4f4d0de3bf284b1723e97718cee46889aef2b8690'
CREW=Path('archives/crew-opposition-native.zip')
STATION='wing-duty-prefix/1'


def digest(b):
    return sha256(b).hexdigest()


def load(p):
    return json.loads(p.read_bytes())


def put(p,value):
    with p.open('xb') as f:
        f.write(encode(value))
    return key(value)


def network(fixture):
    if fixture is not None:
        return core.Model.import_v1(core.trial_parent(),fixture=True)
    check(digest(NET.read_bytes())==ZIP,'R87 archive')
    with ZipFile(NET) as z:
        seal=z.read('sealed.sha256')
        check(digest(seal)==SEAL and digest(z.read('receipt.json'))==RECEIPT,'R87 seal')
        for line in seal.decode().splitlines():
            h,name=line.split()
            check(digest(z.read(name))==h,'R87 implementation')
        rec=json.loads(z.read('receipt.json'))
        roster=json.loads(z.read('models/index.json'))
        check(rec['accepted'] and not rec['fixture'] and rec['seal']==SEAL and rec['models']==key(roster)
              and rec['parent']==core.PARENT and roster['imported']==IMPORTED,'R87 index')
        raw=z.read('models/imported.json')
        check(digest(raw)==IMPORTED and z.read('crew_modules.py')==Path(core.__file__).read_bytes()
              and digest(Path(core.v1.__file__).read_bytes())=='31654c84df4a37323e9efd9c09eb088d414c62356e6e7bd3dcf5b694e387b903',
              'R87 imported model')
        model=core.Model(json.loads(raw),core.Registry())
        check(key(model.state)==IMPORTED and not model.state['moments'],'network source')
        return model


def timeline(fixture):
    if fixture is not None:
        fields(fixture,'timeline','crew')
        return fixture['timeline']
    check(digest(N8.read_bytes())==RAW,'N8')
    with ZipFile(N8) as z:
        design=json.loads(z.read('design.json'))
        check(design['protocol']==digest(z.read('protocol.md'))==
              '16332ba754f89713509d8b7d5016251e54edae43eb4928874da81b2e8b8a8fc7','protocol')
        return dict(design=design,**{name:list(map(json.loads,z.read(name+'.jsonl').splitlines()))
                    for name in ('episodes','actions','closure','ranks','referee','starts','senses')})


def station_rows(fixture):
    if fixture is not None:
        return fixture['crew']
    with ZipFile(CREW) as z, z.open('train.jsonl') as handle:
        # Physical first 64 lines verified separately. Never iterate the remaining groups.
        raw=b''.join(handle.readline() for _ in range(64))
    check(digest(raw)==FIRST,'station prefix')
    rows=list(map(json.loads,raw.splitlines()))
    grouped=wing.group(rows)
    check(list(grouped)==list(range(16832,16848)) and len(rows)==64,'station groups')
    return [r for batch in grouped.values() for r in batch]


def station_input(task,role,frames):
    """Only this task's private six-frame post-duty contract may cross the v1/v2 boundary."""
    check(task==STATION and role in ('outpost','hunter'),'incompatible task or role')
    check(len(frames)==6,'six samples')
    idx=('outpost','hunter').index(role)
    for j,x in enumerate(frames):
        fields(x,*core.INPUTS)
        core.v1.validate([x[k] for k in core.INPUTS]+[0]*20)
        check(x['role']==idx and (j or not x['changed_room']) and all(x[k]==frames[0][k] for k in core.INPUTS[:3]),
              'identity or sampling')
    return frames


def positive(rows,model):
    out=[]
    session=core.Session(model)
    for r in rows:
        session.start()
        bits=wing.observe(r)
        check(r['trace'][0][0]==0 and r['trace'][-1][0]>300,'prefix time')
        for i,role in enumerate(('outpost','hunter')):
            actor=str(r['ids'][i])
            frames=[]
            last=None
            states={t:s[actor] for t,s in r['trace'] if t<=300}
            for t in range(0,301,30):
                if t in states:
                    check(states[t]['hull'] and not states[t]['removed'],'station sample')
                    room=states[t]['hull']
                if t%60==0:
                    frames.append(dict(role=i,own_bit=int(bits[i]),executed_duty=int(r['arm'][i]),
                                       changed_room=int(last is not None and last!=room)))
                    last=room
            for frame in station_input(STATION,role,frames):
                raw=session.observe(i,frame)
            out.append(dict(input=key(frames),value=session.output(raw,'value',None)))
    return out


def convert(dest,source,fixture):
    with (dest/'events.jsonl').open('xb') as log,(dest/'personal.jsonl').open('xb') as inputs:
        writer=Stream(log)
        episodes=ar.assemble(source['episodes'],source['actions'])
        for game,job in zip(episodes,source['design']['jobs']):
            writer.begin(game.episode,str(job['seed']),game.layout,RAW if fixture is None else 'fixture',24)
            original=ar.Replay(game)
            counts={who:0 for who in game.actors}
            while not original.done:
                local,verdict=original.step()
                t=original.frame
                for who,events in local.items():
                    for e in events:
                        seq=e.seq
                        if e.kind=='decide':
                            view=e.view
                            if view.obs.previous is not None:
                                writer.deliver(t,who,seq,seq-1,view.obs.previous)
                            seen=writer.observe(t,who,seq,view.obs.origin,view.obs.legal)
                            check(seen['view']==view,'personal contract')
                            inputs.write(encode(dict(ticket=seen['ticket'],tensor=seen['tensor'])))
                            writer.choose(t,who,seq,seen['ticket'],view.obs.legal.index(e.target),e.target)
                            counts[who]+=1
                        elif e.kind=='issue':
                            writer.issue(t,who,seq,e.target)
                        else:
                            writer.close(t,who,seq,e.target,e.result.outcome,e.result.reason)
                if verdict is not None:
                    writer.finish(t,verdict.won,verdict.truncated,counts)
        writer.eof()


def audit(root,fixture,index):
    req=dict(directory=str(root),fixture=fixture,index=index)
    proc=subprocess.run([sys.executable,'-B','-m','harness.experience_audit'],input=encode(req),capture_output=True)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode())
    report=json.loads(proc.stdout)
    fields(report,'status','coverage','episodes','heads','positive','isolation','index')
    check(report['status']==[True]*3 and report['index']==index,'audit failed')
    return report


def manifest(root):
    return {k:digest((root/k).read_bytes()) for k in ('events.jsonl','personal.jsonl','station.json')}


def verify_seal(root,seal):
    check(__debug__ and digest((root/'sealed.sha256').read_bytes())==seal,'seal')
    for file,base in [('sealed.sha256',root),('source.sha256',Path.cwd())]:
        for row in (root/file).read_text().splitlines():
            h,name=row.split(maxsplit=1)
            check(digest((base/name).read_bytes())==h,'identity '+name)


def sign(root,seal,fixture):
    index=manifest(root)
    report=audit(root,fixture,index)
    return report,dict(index=index,audit=key(report),seal=seal,accepted=True,fixture=fixture is not None,
         raw=RAW if fixture is None else 'fixture',positive=FIRST if fixture is None else 'fixture',
         model=IMPORTED if fixture is None else 'fixture',training=0,new_games=0,deploy=False)


def controller(root,mode,seal,fixture):
    if mode.endswith('verify'):
        if fixture is None:
            verify_seal(root,seal)
        report,rec=sign(root,seal,fixture)
        check(not (root/'STOP.json').exists() and rec==load(root/'receipt.json') and
              report==load(root/'audit.json'),'signed evidence')
        return key(rec)
    put(root/'started.json',dict(seal=seal,fixture=fixture is not None))
    try:
        if fixture is None:
            verify_seal(root,seal)
        model=network(fixture)
        convert(root,timeline(fixture),fixture)
        put(root/'station.json',positive(station_rows(fixture),model))
        report,rec=sign(root,seal,fixture)
        put(root/'audit.json',report)
        return put(root/'receipt.json',rec)
    except Exception as e:
        put(root/'STOP.json',dict(reason=str(e),seal=seal))
        raise


def guard(readonly):
    def offline(event,args):
        if event.startswith('socket.') or event=='os.system':
            raise RuntimeError('offline')
        if event=='import' and args[0] in ('harness.native','harness.crew_train'):
            raise RuntimeError('no training or launch')
        if event=='subprocess.Popen':
            check(args[1]==[sys.executable,'-B','-m','harness.experience_audit'],'child')
        if readonly and event=='open' and not isinstance(args[0],int) and args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC):
            raise RuntimeError('read only')
    def block(frame,event,arg):
        if event=='call' and frame.f_code in (core.v1.train.__code__,core.v1.gradient.__code__,ar.ExecutionModel.__init__.__code__):
            raise RuntimeError('training disabled')
    sys.addaudithook(offline)
    sys.setprofile(block)


if __name__=='__main__':
    directory,mode,seal=sys.argv[1:]
    check(mode in ('fixture','run','fixture-verify','verify'),'mode')
    guard(mode.endswith('verify'))
    fixture=json.load(sys.stdin) if mode.startswith('fixture') else None
    check(mode.startswith('fixture')==(fixture is not None),'source mode')
    print(controller(Path(directory),mode,seal,fixture))
