"""Pure source projection from the pinned STOP. No image, process, licence or native job."""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
OLD = 'df07da167370305746772aa7f1d70f7787396b93ee5aaf354fab31423800e106'
EVENTS = 'b3352ed97e1423b6b2bc51de3dc161248ad23e8f55bfb912104d42df01b9c5ab'
REVIEW = '0dff05cd3c702388bbf7bb24623186d9797f78e5643f76ecc4f2f4b87a8c838e'
RESULT = 'bf99332ab9c058ab5e90b9137962dd74d713ad0a564529ab1e5e4d4260eb8a49'
ARCHIVE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe131-stop-20261215-5sfTKl9N.zip'


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)+'\n').encode()


def history(z):
    need(digest(z.read_bytes()) == OLD, 'wrong predecessor')
    with zipfile.ZipFile(z) as a:
        def get(f):
            return a.read('evidence/'+f)
        p = 'output/coldA/'
        e = get(p+'capture/events.jsonl')
        need(digest(get('review.json')) == REVIEW and digest(get(p+'result.json')) == RESULT and
             digest(e) == EVENTS == json.loads(get(p+'gate0.ready'))['events'] and
             json.loads(get('review.json'))['status'] == 'STOP', 'old receipt or prefix')
        rows = e.splitlines()
        s, t = [json.loads(rows[i-1]) for i in (11058, 11064)]
        need(len(rows) == 11065 and s['kind'] == 'scratch' and t['kind'] == 'retention' and
             s['pid'] == t['pid'] and s['game'] == t['game'] and
             t['data']['alive'] == t['data']['after'] == [False]+[True]*5, 'anchors')
        src = {n: get('pending/source/'+n+'.cs').decode() for n in
               'Entry Cleanup Cycle Paths NativeCatalog Identity Resident'.split()}
        return src, s['data'], t['data'], json.loads(get('pending/build.json'))['metadata']


def edit(text, old, new, count=1):
    need(text.count(old) == count, 'source drift '+old)
    return text.replace(old, new)


def project(src):
    s = dict(src)
    p = edit(s['Paths'], 'static class Paths', 'static partial class Paths')
    p = edit(p, 'Reads=1000000', 'ReadsLimit=1000000')
    p = p[:p.index('    static bool Permitted(')]+p[p.index('    static FieldInfo[] Members('):]
    p = p[:p.index('    // This frame')]+p[p.index('    // A new stack'):]
    p = edit(p, '!Permitted(t,r) || ', '')  # Replay still calls Lookup -> Inspect.
    p = p[:p.index('    [MethodImpl', p.index('    static Evidence Replay'))].rstrip()+'\n}\n'
    s['Paths'] = p
    for k in ['Fair', 'Reads']:
        s[k] = (BASE/(k+'.cs')).read_text()
    for f, old, new, n in [
        ('Entry', 't.GetField(field[(dot+1)..],Flags).GetValue(null)',
         'Reads.Read(t.GetField(field[(dot+1)..],Flags),null,"DropScratch")', 1),
        ('Entry', 'DebugType.GetField("MessageHandler",Flags).GetValue(null)',
         'Reads.Read(DebugType.GetField("MessageHandler",Flags),null,"Boot.MessageHandler")', 1),
        ('Entry', 'typeof(CoroutineManager).GetField("Coroutines",Flags).GetValue(null)',
         'Reads.Read(typeof(CoroutineManager).GetField("Coroutines",Flags),null,"Coroutines")', 1),
        ('Cleanup', 'type.GetField(name,Flags).GetValue(target)',
         'Reads.Read(type.GetField(name,Flags),target,"Cleanup.Field")', 1),
        ('Resident', 'bridge.GetField(k,F).GetValue(null)',
         'Reads.Read(bridge.GetField(k,F),null,"Resident.Tables")', 2),
        ('Cleanup', '        Boot("");', '        Reads.Begin(0);\n        Boot("");', 1),
        ('Cleanup', 'if(i==1) Boundary("between");',
         'if(i==1) { Boundary("between"); Reads.Begin(i); }', 1),
        ('Cleanup', '["characters"]=Character.CharacterList.Count',
         '["characters"]=Reads.CharacterCount()', 1)]:
        s[f] = edit(s[f], old, new, n)
    # Only the originally executed field access can issue this stamp. No inferred base types.
    s['ReadCharacter'] = '''using Barotrauma;
using System.Reflection;

static partial class Reads {
    internal static int CharacterCount() {
        int count=Character.CharacterList.Count;
        Note(typeof(Character).GetField(nameof(Character.CharacterList),
            BindingFlags.Static|BindingFlags.Public|BindingFlags.DeclaredOnly),"Counts.characters");
        return count;
    }
}
'''
    need(s['Cycle'] == src['Cycle'] and s['Identity'] == src['Identity'] and
         s['NativeCatalog'] == src['NativeCatalog'], 'preserve boundary and anchors')
    return s


def project_hashes(files):
    return {k+'.cs': digest(v.encode()) for k, v in files.items()}


def unit_sources(src, projected):
    # Two namespaces, one BCL test executable. The old FIFO and identity registry are verbatim.
    out = {k: projected[k] for k in ['Paths', 'Fair', 'Reads', 'Identity', 'NativeCatalog']}
    for k in ['Paths', 'Identity']:
        out['Previous'+k] = 'namespace Previous {\n'+src[k]+'\n}\n'
    r = src['Resident']
    out['Collect'] = 'using System;\nstatic class Resident {\n'+r[r.index('    internal static void Collect()'):r.index('    internal static object Memory()')]+'}\n'
    out['ReadCharacter'] = projected['ReadCharacter'].replace('using Barotrauma;', 'using Synthetic;')
    for k in ['Cases', 'Metadata']:
        out[k] = (BASE/(k+'.cs')).read_text()
    return out


def declarations(src):
    rows = []
    for n, line in enumerate(src['NativeCatalog'].splitlines(), 1):
        m = re.fullmatch(r'\s*new\(("[^"]+",){4}"[^"]+"\),', line)
        if m:
            values = re.findall(r'"([^"]+)"', line)
            rows.append(dict(zip(('group','assembly','owner','field','basis'), values), line=n))
    need(len(rows) == 196, 'catalog')
    return rows


if __name__ == '__main__':
    need(len(sys.argv) == 3, 'project.py original-131.zip empty-new-directory')
    dest = Path(sys.argv[2])
    changed = project(history(Path(sys.argv[1]))[0])
    dest.mkdir(mode=0o700)
    for k,v in changed.items():
        (dest/(k+'.cs')).write_bytes(v.encode())
    sys.stdout.buffer.write(encode(project_hashes(changed)))
