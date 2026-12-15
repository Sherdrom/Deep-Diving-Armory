"""Read-only G3 measurements. The preflight CLI accepts synthetic batches only."""
import argparse
import codecs
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import core as c
    import replay
else:
    from . import core as c, replay


def identity():
    cfg,_ = c.parents()
    paths = [Path(__file__),Path(__file__).with_name('native.py'),Path(c.__file__),
             Path(replay.__file__),Path(c.ref.__file__),Path(replay.observation.__code__.co_filename)]
    files = {p.resolve().relative_to(c.ROOT).as_posix():c.sha(p.read_bytes()) for p in paths}
    c.require(len(files)==6,'implementation sources')
    return dict(contract=c.PIN,graphModel=cfg['graphModel'],modulesModel=cfg['modulesModel'],
                program=c.sha(c.encode(files)),files=files)


def envelope(cfg,archive):
    if archive is not None:
        c.require(isinstance(archive,str) and replay.HEX.fullmatch(archive),'native archive')
    return dict(schema=cfg['trajectory']['schema'],batch=c.BATCH,contract=c.PIN,
                graphModel=cfg['graphModel'],modulesModel=cfg['modulesModel'],
                source='synthetic' if archive is None else 'native',archive=archive,games=[])


def game_stream(fp,expected,cfg,archive=None,block=65536):
    """One canonical UTF-8 JSON document, incrementally decoded at game boundaries.

    File inputs are pinned before inference and rehashed as consumed. Pipes (synthetic
    preflight only) are checked at EOF. No report escapes before suffix and SHA match.
    """
    c.require(isinstance(expected,str) and replay.HEX.fullmatch(expected),'batch digest')
    if fp.seekable():
        initial = sha256()
        for part in iter(lambda:fp.read(1<<20),b''):
            initial.update(part)
        c.require(initial.hexdigest()==expected,'batch digest')
        fp.seek(0)
    reader = codecs.getreader('utf-8')(fp)
    digest = sha256()

    def read(n):
        data = reader.read(n)
        digest.update(data.encode('utf-8'))
        return data

    header,tail = c.encode(envelope(cfg,archive)).decode().split('"games":[]')
    header += '"games":['
    tail = ']'+tail
    pre = read(len(header))
    if pre!=header:
        c.require(pre.startswith('{"archive":'),'batch fields or duplicate key')
        c.require(pre.startswith(header.split(',"batch"')[0]),
                  'synthetic only' if archive is None else 'native archive')
        raise ValueError('batch fields, batch identity or contract')
    decoder = json.JSONDecoder()
    rest = ''
    names = set()
    for i,tag in enumerate(c.TAGS):
        if len(rest)<2:
            rest += read(block)
        if i:
            c.require(rest.startswith(','),f'missing game {tag}')
            rest = rest[1:]
        c.require(rest.startswith('{'),f'game object {tag}')
        while True:
            try:
                game,end = decoder.raw_decode(rest)
                break
            except json.JSONDecodeError as error:
                # Avoid reparsing every short chunk of a large game.
                extra = read(max(block,len(rest)))
                if not extra or '\n' in rest:
                    raise ValueError(f'invalid game {tag}: {error}') from error
                rest += extra
        c.require(rest[:end]==c.encode(game)[:-1].decode(),'noncanonical game or duplicate key '+tag)
        rest = rest[end:]
        c.require(game.get('tag')==tag,'game tag '+tag)
        name = game.get('game')
        c.require(type(name) is str and name not in names,'duplicate or missing game '+tag)
        names.add(name)
        yield game
        del game
    rest += read(len(tail)+1)
    if rest!=tail:
        c.require(rest.startswith(']'),'extra game or unclosed array')
        other = c.ref.strict(header+rest)
        replay.keys(other,cfg['trajectory']['fields'],'batch fields')
        for key,value in envelope(cfg,archive).items():
            c.exact(other[key],value,key)
        raise ValueError('batch suffix must be canonical UTF-8 LF')
    c.require(digest.hexdigest()==expected,'batch digest')


def check_batch(raw,expected,cfg,*,native_archive=None):
    """In-memory convenience wrapper for small synthetic fixtures."""
    return list(game_stream(BytesIO(raw),expected,cfg,native_archive))


def zero(cfg,data_pin):
    return dict(schema='g3-synthetic-zero/1',batch=cfg['batch'],source='synthetic',archive=None,
                contract=c.PIN,graphModel=cfg['graphModel'],modulesModel=cfg['modulesModel'],
                program=identity()['program'],data=data_pin,step=0,optimizerState=None,
                cursor=None,outputs=[],authorized=False,committed=False)


def measure(cfg,w,games,*,detail=False):
    results,totals,bindings = [],[],set()
    terms = [] if detail else None
    digest = sha256(b'[')
    count = 0
    for i,g in enumerate(games):
        c.require(i<len(c.TAGS),'extra game')
        game,items = replay.game_rows(cfg,w,g,c.TAGS[i],bindings)
        results.append(game)
        totals.append(c.contribution(items))
        for t in items:
            if count:
                digest.update(b',')
            digest.update(c.encode(t)[:-1])
            count+=1
        if detail:
            terms.extend(items)
        del g,items
    digest.update(b']\n')
    c.require(count==sum(s['samples'] for r in results for s in r['seats'].values()),'accounting')
    sums = c.combine(totals,count)
    sums.update(games=results,termsSha256=digest.hexdigest())
    if detail:
        sums.update(terms=terms)
    return sums


def measure_file(path,data_sha256,*,archive_sha256=None):
    """Arithmetic only. A named archive hash here is not an admission decision."""
    cfg,w = c.parents()
    path = Path(path)
    c.require(path.is_file() and not path.is_symlink(),'batch file')
    with path.open('rb') as fp:
        return measure(cfg,w,game_stream(fp,data_sha256,cfg,archive_sha256))


def preflight(raw,expected,*,detail=False,resume=None):
    cfg,w = c.parents()
    state = zero(cfg,expected)
    if resume is not None:
        c.exact(resume,state,'zero-step checkpoint')
    fp = BytesIO(raw) if isinstance(raw,bytes) else raw
    sums = measure(cfg,w,game_stream(fp,expected,cfg),detail=detail)
    grad = sums.pop('gradient')
    clipped = sums.pop('clipped')
    report = dict(schema='g3-preflight/1',status='SYNTHETIC_PREFLIGHT_ONLY',source='synthetic',
                  batch=cfg['batch'],trainable=False,authorized=False,readiness=cfg['readiness'],
                  checkpoint=state,checkpointSha256=c.sha(c.encode(state)),
                  gradientSha256=c.sha(c.encode(grad)),clippedSha256=c.sha(c.encode(clipped)),**sums)
    if detail:
        report.update(gradient=grad,clipped=clipped)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['preflight','identity'])
    p.add_argument('batch',type=Path,nargs='?')
    p.add_argument('--sha256')
    p.add_argument('--detail',action='store_true')
    p.add_argument('--resume-report',type=Path)
    p.add_argument('--report-sha256')
    a = p.parse_args()
    if a.command=='identity':
        if a.batch or a.sha256 or a.resume_report or a.report_sha256 or a.detail:
            p.error('identity takes no arguments')
        sys.stdout.buffer.write(c.encode(identity()))
        return
    if not (a.batch and a.sha256):
        p.error('preflight needs batch and --sha256')
    if bool(a.resume_report)!=bool(a.report_sha256):
        p.error('resume needs report and digest')
    if a.batch==a.resume_report==Path('-'):
        p.error('standard input may supply only one file')
    try:
        prior = None
        if a.resume_report:
            report = (sys.stdin.buffer.read() if str(a.resume_report)=='-' else a.resume_report.read_bytes())
            c.require(c.sha(report)==a.report_sha256,'prior report digest')
            prior = c.ref.strict(report)
        options = dict(detail=a.detail,resume=prior['checkpoint'] if prior is not None else None)
        if str(a.batch)=='-':
            result = preflight(sys.stdin.buffer,a.sha256,**options)
        else:
            with a.batch.open('rb') as fp:
                result = preflight(fp,a.sha256,**options)
        if prior is not None:
            c.exact(prior,result,'recomputed preflight differs')
        sys.stdout.buffer.write(c.encode(result))
    except (OSError,KeyError,IndexError,ValueError,OverflowError,TypeError) as ex:
        raise SystemExit('REJECT '+str(ex))


if __name__=='__main__':
    main()
