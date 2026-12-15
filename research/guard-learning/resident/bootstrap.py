"""Build a read-only template from the archived N harness and local install. No dispatch."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'probe135'))
import prepare135 as prior

need, pin, write = prior.require, prior.pin, prior.write


def root(s):
    t = Path(s)
    need(t.resolve() == t and t.parent == Path('/private/tmp') and
         re.fullmatch(r'dda-resident\.[A-Za-z0-9]{8}', t.name) and
         t.stat().st_uid == os.getuid() and not t.stat().st_mode & 0o077, 'private workspace')
    return t


def prepare(t):
    """Use the content recipe alone. No historical approval, plan, or managed entry can launch."""
    d, bridge, oldroot = prior.seed(t)
    sys.path[:0] = [str(d/'source'), str(HERE.parent/'probe109')]
    import control as c
    import prepare as recipe
    source = c.read(d/'source.json')
    need(c.key(source['base']) == prior.BASIS and source['base'] == c.baseline(), 'original drift')
    need(shutil.disk_usage(t).free > c.LIMITS['disk'] + 3 * 2**30, 'staging space')
    recipe.prior()
    stage = recipe.stage

    def adapter(code):
        recipe.bridge(t, code)
        return bridge

    stage.adapter = adapter
    stage.n.baseline = c.baseline
    args = stage.b.arguments
    stage.b.arguments = lambda tmp: [*args(tmp), f'-p:PathMap={tmp}=/__DDAProbe109/compile']
    raw = (recipe.OLD/'stage.py').read_text()
    op = raw[raw.index('def prepare(t):'):raw.index("    subprocess.run(['clang'")]
    ns = vars(stage).copy()
    exec(compile(op, 'stage108-source-only', 'exec'), ns)
    write(t/'construction.lock', dict(recipe=hashlib.sha256(op.encode()).hexdigest(), dispatch=False))
    ns['prepare'](t)
    need(c.read(t/'evidence/source.json') == source, '107-122 provenance')
    g = t/'tree'
    j, = [j for j in c.read(g/'jobs.json') if j['seed'] == 27255]
    target, = c.read(d/'jobs.json')
    need(dict(j, episode=target['episode'], lifeRule='n8-single-life/1') == target, 'opening')
    (g/'jobs.json').unlink()
    # A matching LC_ID_DYLIB is required for a byte-for-byte observer. The load path is always local.
    b = c.read(d/'build.json')
    lib = t/'bin'
    lib.mkdir()
    s = d/'source'
    args = ['/usr/bin/clang', '-std=c11', '-D_DARWIN_C_SOURCE', '-O2', '-Wall', '-Werror']
    subprocess.run([*args, '-arch','x86_64','-I',s,s/'host115.c','-o',g/'Probe'], check=True, timeout=60)
    subprocess.run([*args,'-dynamiclib','-install_name',oldroot+'/bin/observe.dylib',s/'observer.c',
                    '-o',lib/'observe.dylib'], check=True, timeout=60)
    need(pin(g/'Probe') == b['host'] and pin(lib/'observe.dylib') == b['observer'], 'host and observer')
    eng = c.read(d/'engine.json')
    del eng['Probe.dll']
    inv = c.inventory(g)
    need(len(inv)==4390 and all(inv[k]==v for k,v in eng.items()), 'static template')
    inv['Probe.dll'] = '7f8584d9f816a880dd8d8201d115e32560ceb6307a91951b381251292c5ee335'
    need(c.key(inv)==c.read(d/'inventory.json')['digest'] and c.baseline()==source['base'], 'normalized tree')
    write(t/'template.json', dict(archives=prior.ARCHIVES, original=prior.BASIS, source=c.key(source),
         inventory=c.key(inv), count=len(inv)-1, host=b['host'], observer=b['observer'],
         sources=c.hashes(s), projected=c.hashes(d/'projected')))
    print('verified private template', pin(t/'template.json'), flush=True)


if __name__=='__main__':
    prepare(root(sys.argv[1]))
