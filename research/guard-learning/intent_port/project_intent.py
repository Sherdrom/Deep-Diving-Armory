"""Pinned, in-memory N8 projection. No runtime, deployment, grant or model loading."""
import hashlib
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CAPTURE = ROOT/'route_context_capture'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pinned(name, digest):
    p = CAPTURE/name
    require(sha(p.read_bytes()) == digest, 'changed helper '+name)
    return str(p)


base = runpy.run_path(pinned('project.py','bc1b9226922216adca93b37561ffd49ceb59a7a748e27efe2f4978e8fb36d7ee'))
once = base['once']


def inputs():
    # Reuse the literal-only N8 recipe without importing a launcher.
    filename = pinned('check.py','11679a4f821058a8b829a86b12c03021192449fe70f9f1f94528af0fa43bdeea')
    paths = sys.path[:]
    previous = sys.modules.pop('project',None)
    try:
        return runpy.run_path(filename)
    finally:
        sys.path[:] = paths
        sys.modules.pop('project',None)
        if previous is not None:
            sys.modules['project'] = previous


def original():
    saved = sys.path[:]
    try:
        sys.path.insert(0,str(ROOT/'duties'))
        return inputs()['original']()
    finally:
        sys.path[:] = saved


def project(sources):
    for name,digest in base['PINS'].items():
        require(sha(sources[name].encode()) == digest,'N8 source drift '+name)
    out = dict(sources)
    for name in ('Intent','IntentHooks'):
        require(name not in out, 'duplicate projection')
        out[name] = (HERE/(name+'.cs')).read_text()
    p = once(out['PatrolBridge'],'        Register();','        Register();\n        StartIntent();')
    p = once(p,'        EndTrace(); seats.Clear();','        StopIntent();\n        EndTrace(); seats.Clear();')
    op = '    internal static void Observe(Character c)\n    {'
    out['PatrolBridge'] = once(p,op,op+'\n        if (shadow != null && seats.ContainsKey(c)) shadow.ObserveDeath(c);')
    enter = '        Mirror("enter",'
    returned = '        Mirror("return",new {seat=Who(c),call=chooseCalls[c==recipient?0:1],target=result?.ID});'
    tap = once(out['RuntimeTap'], enter,'        shadow?.Enter(c);\n'+enter)
    out['RuntimeTap'] = once(tap,returned,returned+'\n        shadow?.Returned(c,result?.ID);')
    out['ChoiceBridge'] = once(out['ChoiceBridge'],'        pending=null;',
        '        shadow?.Stage(c,pending!,index,legal);\n        pending=null;')
    return out


if __name__ == '__main__':
    import json
    print(json.dumps({k:sha(v.encode()) for k,v in project(original()).items()},sort_keys=True))
