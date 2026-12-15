"""One pure-BCL build/run. Compare its output with the pinned projected() in memory."""
import ast
from collections import Counter, deque
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LIB = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
NATIVE = ROOT.parents[1]/'.AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI'


def pinned(p, digest):
    data = p.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError('source drift ' + p.name)
    return data


def reference():
    # Execute only these definitions. Do not import verify_run, a scheduler or a trainer.
    env = dict(LIB=LIB, contextmanager=contextmanager, zipfile=zipfile, deque=deque,
               json=json, hashlib=__import__('hashlib'))
    for stem, digest, names in (
        ('summary', '2b2b6f26416cbe86b5a42a6a23e40b2a68f082b6eab3fb9c70972b4d51c0efe5',
         'require same subset sha encoded key decode invalid pairs file_hash'),
        ('effect', 'd6472fbc09d918a32838312048dd5fd02553ecd8238c8c7763a4fe9fbbf766e5', 'archive'),
        ('room_features', '8918973946a1bb6433a5558021f548ab555a8e1bc2656258e13cf4afbea74751',
         'distances Layout local_trace load_layouts projected')):
        path = ROOT/'validation_series'/(stem+'.py')
        tree = ast.parse(pinned(path, digest))
        if stem == 'effect':
            env['REFERENCE'], = [ast.literal_eval(n.value) for n in tree.body
                                 if isinstance(n, ast.Assign) and n.targets[0].id == 'REFERENCE']
        defs = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))
                and n.name in names.split()]
        exec(compile(ast.Module(body=defs, type_ignores=[]), str(path), 'exec'), env)
    return env


ref = reference()
archive, require, same, decode, encoded, key = map(ref.get, 'archive require same decode encoded key'.split())


def inputs():
    pinned(NATIVE/'HunterPatrol.cs', '19674d0d0694063d975f81baf50e5af47fa52193a969c8d37c69015ef1746661')
    pinned(NATIVE/'PatrolRoute.cs', '72bd844f7edbde6bba643566f2bd545df33ae345650b04b0f0cd4f2a265c98b5')
    pinned(ROOT/'duties/patrol/route_capture.py', 'aa62a08bdc8644336234d8db7cbfe795340464f55a7690af03023f33ccf24a09')
    pinned(ROOT/'policy110/Residual.cs', 'd108f86db8557e2e98d1cea3a6ebefe04a1c09795326964a421ab307aedd0691')
    with archive(*ref['REFERENCE']) as z:
        waves = decode(z.read('clearance.json'))['archives']
    games, graphs, records, lines = set(), set(), [], []
    for wave in waves:
        with archive(wave['name'], wave['sha256']) as z:
            for component, pin in (
                ('Binding', '69b42ae983218153c0010ac3a9f8f861e7206f38ea7791bbb46ecbf752fb0fb8'),
                ('HotPolicy', '38a3783d8f95aaad0493a7814ec10437b8a4b6a1cc01dadcf04ecfdbb01d4a24')):
                same(ref['sha'](z.read('evidence/run/pending/projected/'+component+'.cs')), pin, component)
            for slot in 'ab':
                base = 'evidence/run/output/'+slot+'/'
                snapshots, tickets = {}, deque()
                with z.open(base+'capture/events.jsonl') as stream:
                    for line in stream:
                        if b'"kind":"graph"' in line:
                            e = decode(line)
                            game, graph = e['game'], e['data']
                            require(e['kind']=='graph' and e['tick']==0 and game not in games, 'graph')
                            games.add(game)
                            snapshots[game] = dict(ids=graph['ids'], links=graph['links'])
                            graphs.add(key(snapshots[game]))
                same(len(snapshots), 2, 'graph count')
                for i, game in enumerate(snapshots):
                    ep = decode(z.read(base+f'decision{i}.json'))['episodeData']
                    same(ep['game'], game, 'episode order')
                    tickets.extend((game, q) for q in ep['requests'])
                seen, active = Counter(), None
                with z.open(base+'capture/runtime.jsonl') as stream:
                    for line in stream:
                        if b'"channel":"route_inputs"' not in line:
                            continue
                        event = decode(line)
                        game, q = tickets.popleft()
                        offer = event['data']
                        wire = decode(offer['wire'])
                        same(offer['binding'], ref['sha'](offer['wire'].encode()), 'binding')
                        c, r = wire['context'], wire['packet']['rows']
                        seat = c['seat']
                        require(seat in ('h0','h1') and event['channel']=='route_inputs', 'channel')
                        seen[game,seat] += 1
                        same([event['episode'],c['game'],seat,c['call'],seen[game,seat]],
                             [game,game,q['seat'],q['call'],q['call']], 'request identity')
                        if active != game:
                            lines.append(encoded(dict(game=key(game), **snapshots[game])))
                            active = game
                        rows = [item['values'] for item in r]
                        same(rows, q['rows'], 'decision rows')
                        lines.append(encoded(dict(game=key(game), origin=c['origin'], legal=c['legal'],
                                                  rowIds=[item['id'] for item in r], rows=rows)))
                        records.append((game, seat, c['call'], q['counter'], rows))
                require(not tickets, 'missing wire')
    same([len(waves),len(games),len(records),sum(len(r[-1]) for r in records)],
         [6,24,624,21233], 'sealed population')
    return b''.join(lines), records, sorted(graphs)


def bcl(data):
    dotnet = Path('/usr/local/share/dotnet/dotnet')
    compiler = dotnet.parent/'sdk/11.0.101/Roslyn/bincore/csc.dll'
    refs = Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'
    with tempfile.TemporaryDirectory(dir='/private/tmp', prefix='route-column-') as path:
        env = dict(HOME=path, TMPDIR=path, DOTNET_CLI_HOME=path, PATH='/usr/bin:/bin',
                   DOTNET_PROCESSOR_COUNT='1', DOTNET_EnableDiagnostics='0', DOTNET_NOLOGO='1',
                   DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_gcServer='0')
        subprocess.run([dotnet,compiler,'-nologo','-noconfig','-nostdlib+','-optimize+',
                        '-deterministic+','-langversion:latest','-parallel-','-target:exe','-out:Check.dll',
                        *('-r:'+str(f) for f in sorted(refs.glob('*.dll'))),
                        HERE/'RouteContextPort.cs',HERE/'Check.cs'], cwd=path,env=env,check=True,timeout=45)
        runtime = dict(tfm='net11.0', framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))
        (Path(path)/'Check.runtimeconfig.json').write_bytes(encoded(dict(runtimeOptions=runtime)))
        result = subprocess.run([dotnet,'Check.dll'],input=data,cwd=path,env=env,timeout=45,
                                stdout=subprocess.PIPE,check=True)
        return list(map(decode, result.stdout.splitlines()))


def main():
    data, calls, graphs = inputs()
    fixtures, *actual = bcl(data)
    same(len(actual),len(calls),'output count')
    # The reference runs after C# has exited. No expected column, action or feedback goes to C#.
    expected = iter(ref['projected']())
    audit, sizes = [], Counter()
    for i, ((game, seat, call, counter, rows), out) in enumerate(zip(calls,actual)):
        (g, n, x, _), _, column, _ = next(expected)
        label = f'call {i} {seat} #{call}'
        same([game,counter,rows],[g,n,x],label)
        same([out['game'],out['order'],len(out['bits'])],[key(game),i,len(rows)],label)
        same(len(column),len(rows),label)
        for j, value in enumerate(column):
            bits, = struct.unpack('<q',struct.pack('<d',value))
            same(out['bits'][j],bits,f'{label} row {j}')
        sizes[len(rows)] += 1
        audit.append([game,seat,call,counter,out['bits']])
    require(next(expected,None) is None, 'reference tail')
    print(encoded(dict(fixtures=fixtures,graphs=graphs,games=24,requests=len(calls),
                       positions=sum(k*v for k,v in sizes.items()),K=sizes,bitMismatches=0,
                       inputs=ref['sha'](data),audit=key(audit))).decode(),end='')


if __name__ == '__main__':
    main()
