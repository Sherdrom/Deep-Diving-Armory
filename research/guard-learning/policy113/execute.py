"""Single-use numerical job. No oracle import, path or reference coefficients."""
import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import whole as w
from checks import STATE,MODEL,FORK
from whole import Anchor,digest,read,write,encode,sha,need

def run(p):
    cp=read(p/'state.json')
    doc=read(p/'input.json')
    initial=Anchor(STATE,MODEL,160)
    primary=w.update(cp,initial,doc,source='synthetic',expected=w.INPUT)
    w.export(primary,p/'primary')
    candidate=dict(schema=w.VERSION,policy=MODEL,state=STATE,perEpisode=primary['perEpisode'],
                   full=primary['full'],noSignal=w.aggregate(primary['perEpisode'][-2:]))
    write(p/'candidate.json',candidate)
    need(primary['full']['next']==179 and primary['full']['denominator']==4,'primary count')
    print('primary',digest(primary['state']),primary['state']['policy'],digest(candidate),flush=True)


def review(p):
    initial=Anchor(STATE,MODEL,160)
    replay=w.update(read(p/'state.json'),initial,read(p/'input.json'),source='synthetic',expected=w.INPUT)
    w.export(replay,p/'replica')
    for item in replay:
        need(encode(replay[item])==(p/'primary'/(item+'.json')).read_bytes(),'determinism '+item)
    candidate=read(p/'candidate.json')
    fork=read(p/'fork.json')
    tail=read(p/'tail.json')
    skip=w.update(fork,Anchor(FORK,MODEL,175),tail,source='synthetic',expected=w.SKIP)
    w.export(skip,p/'skip')
    need(encode(skip['full'])==encode(candidate['noSignal']) and skip['state']==dict(fork,cursor=179,previous=FORK),'skip')
    after=skip['state']
    resume=Anchor(digest(after),MODEL,179)
    resume.restore(after)
    try:w.synthetic(after,resume,tail,w.SKIP)
    except ValueError as e:
        need(str(e)=='batch start','replay rejection')
        write(p/'replay-rejected.json',dict(reason=str(e),start=175,current=179))
    else:raise ValueError('double consumption')
    print('reproduced',digest(replay['state']),digest(after),flush=True)


if __name__=='__main__':
    p=Path.cwd()
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    need(sha((p/'freeze.json').read_bytes())==sys.argv[1],'wrong release')
    for name,h in read(p/'freeze.json')['files'].items():
        need(sha((p/name).read_bytes())==h,name)
    # All imports completed. Only the four input files and 109 base may be read.
    allowed={p/name for name in ('input.json','state.json','fork.json','tail.json','probe109/policy.json')}
    def isolate(name,args):
        if name=='open' and type(args[0])!=int:
            path=Path(args[0]).resolve()
            if args[2]&3:need(p in path.parents,'outside write')
            else:need(path in allowed,'unsealed read')
        if name.startswith(('socket.','subprocess.','ctypes.','os.exec','os.spawn','os.posix_spawn')) or name in ('os.system','os.fork'):
            raise RuntimeError('isolated execution')
    phase=sys.argv[2]
    need(phase in ('main','review') and not (p/'STOP.json').exists(),'phase')
    if phase=='review':
        allowed.add(p/'candidate.json')
        allowed.update((p/'primary').glob('*.json'))
    (p/(phase+'.lock')).touch(exist_ok=False)
    sys.addaudithook(isolate)
    try:(run if phase=='main' else review)(p)
    except BaseException:
        exc=sys.exc_info()[1]
        frames=[]
        tb=exc.__traceback__
        while tb:
            frames.append([Path(tb.tb_frame.f_code.co_filename).name,tb.tb_lineno])
            tb=tb.tb_next
        write(p/'STOP.json',dict(phase=phase,first=str(exc),frames=frames))
        raise
