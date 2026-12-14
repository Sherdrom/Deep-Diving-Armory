"""Only synthetic data, dotnet pure policy and /bin/sleep. Never starts the game."""
from pathlib import Path
import json, os, subprocess, sys, tempfile, unittest
from boundary import classify,verify_watch
from supervise import supervise,absent,journal
from unittest.mock import patch
from types import SimpleNamespace
from prepare import HERE, b, root, put

def pure(t):
    dest=t/'fixture'
    dest.mkdir(exist_ok=True)
    refs=Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0')
    subprocess.run([b.old.DOTNET,b.old.CSC,'-nologo','-target:exe','-out:fixture.dll',
                    *['-r:'+str(p) for p in refs.glob('*.dll')],HERE/'Policy.cs',HERE/'fixtures.cs'],check=True,cwd=dest)
    put(dest/'fixture.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))
    return subprocess.check_output([b.old.DOTNET,'fixture.dll',HERE/'policy.json'],text=True,cwd=dest).strip()

class Boundary(unittest.TestCase):
    def test_signal_failure_preserves_first_error(self):
        with tempfile.TemporaryDirectory() as temp:
            f=Path(temp)/'journal'
            p=SimpleNamespace(pid=9301,returncode=None)
            def fail(_):raise RuntimeError('original')
            with patch('supervise.subprocess.Popen',return_value=p), patch('supervise.absent',return_value=True), \
                    patch('supervise.os.wait4',side_effect=[(0,0,None),(0,0,None),(9301,0,SimpleNamespace(ru_maxrss=1))]), \
                    patch('supervise.os.kill',side_effect=PermissionError('denied')):
                result=supervise(['fixture'],'fixture',temp,{},None,3,fail,record=journal(f))
            self.assertEqual(result['fault'],'RuntimeError: original')
            self.assertEqual(result['waitPid'],9301)
            self.assertEqual([json.loads(x)['kind'] for x in f.read_text().splitlines()],
                             ['spawn','first','signalError','wait','gone'])
            with self.assertRaises(ValueError):verify_watch(result,'fixture')

    def test_fail_closed(self):
        r=dict(probe=[1,0,0],exe='/bin/sleep',children=[],ip=0,rssKiB=21,state='S')
        for diff in [dict(ip=None),dict(children=[7]),dict(probe=[1,0,2]),dict(state='?'),dict(rssKiB=0),
                     dict(exe='(sleep)'),dict(exe='/foreign')]:
            with self.assertRaises(ValueError):classify(dict(r,**diff),'/bin/sleep',True)
        z=dict(r,exe='(sleep)',state='Z',rssKiB=0)
        with self.assertRaises(ValueError):classify(z,'/bin/sleep',False)
        self.assertEqual(classify(z,'/bin/sleep',True),'exited')

def exercise(t):
    def child(mode):
        with tempfile.TemporaryDirectory(dir=t) as d, open(os.devnull,'wb') as log:
            def progress(_):
                if mode=='fault':raise RuntimeError('synthetic')
            w=supervise(['/bin/sleep','.45' if mode=='normal' else '5'],'/bin/sleep',d,{},log,
                        .55 if mode=='timeout' else 4,progress,.02)
        assert not Path(d).exists() and absent(w['pid']) and w['waitPid']==w['pid']
        if mode=='normal':verify_watch(w,'/bin/sleep')
        else:assert w['fault'].startswith('RuntimeError' if mode=='fault' else 'TimeoutError') and w['exit']==-9
        return w
    # Deliberately leave a real exited child unreaped while taking the last ps observation.
    from supervise import measure
    import time
    start=time.monotonic()
    with subprocess.Popen(['/bin/sleep','.04']) as p:
        time.sleep(.16)
        edge=measure(p.pid,start)
        print("edge",edge,flush=True)
        pid,status,usage=os.wait4(p.pid,0)
        p.returncode=os.waitstatus_to_exitcode(status)
        assert pid==p.pid and p.returncode==0 and absent(pid)
        assert classify(edge,'/bin/sleep',True)=='exited'
    result={k:child(k) for k in ['normal','fault','timeout']}
    result.update(edge=dict(sample=edge,waitPid=pid,exit=p.returncode,gone=True),pure=pure(t))
    put(t/'evidence/fixtures.json',result)
    print(result['pure'],edge)
if __name__=='__main__':
    if len(sys.argv)==2:exercise(root(sys.argv[1]))
    else:unittest.main()
