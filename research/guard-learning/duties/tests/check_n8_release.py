"""Independent R100 local ownership and release check. No binds or control calls."""
from patrol.n8_channels import OUT,ROOT,WORK,EMPTY,GAME,read,save,free,prior,dep,need,sha
from patrol.n8_session import servers
from tests.check_n8_channels import verify
import subprocess, sys

def gone(pid):
    p=subprocess.run(['/bin/ps','-p',str(pid),'-o','pid='],capture_output=True,timeout=5)
    return p.returncode==1 and not p.stdout.strip() and not p.stderr

def attest(phase):
    need(phase in ('pre','post') and __debug__,'mode')
    src=read(OUT/'observations.json')
    pids=[src['parent'],src['child']]
    if phase=='post':
        for name in ['stdio','observed','identity']:
            f=WORK/'pack'/(name+'.json')
            if f.is_file():pids.append(read(f)['pid'])
    report=dict(check=phase,gate=verify(OUT)['passed'],absent={str(p):gone(p) for p in set(pids)},
        ports=free(),no_server=not servers(),originals=prior.baseline()==read(OUT/'origin.json'),
        credential_absent=not (GAME/'serversettings.xml').exists(),blank=not any(EMPTY.iterdir()),
        private=WORK.resolve()==WORK and not WORK.stat().st_mode&0o077,
        test_locks_absent=all(not (d/read(OUT/'plan.json')['tag']).exists() for d in dep.SHARED))
    save(OUT/(phase+'-release.json'),report)
    print(report)
    need(all(report.values()) and all(report['ports'].values()) and all(report['absent'].values()),'incomplete release')

if __name__=='__main__':attest(sys.argv[1])
