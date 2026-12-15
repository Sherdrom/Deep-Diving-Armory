"""Synthetic-only G3 preflight. No optimizer, weight output, training grant or cursor."""
import argparse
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


def check_batch(raw, expected, cfg, *, native_archive=None):
    c.require(c.sha(raw)==expected,'batch digest')
    c.require(raw.endswith(b'\n') and not raw.endswith(b'\n\n') and b'\r' not in raw,'UTF-8 LF')
    batch = c.ref.strict(raw.decode('utf-8'))
    spec = cfg['trajectory']
    replay.keys(batch,spec['fields'],'batch fields')
    if native_archive is None:
        c.require(batch['source']=='synthetic' and batch['archive'] is None,'synthetic only')
    else:
        c.require(batch['source']=='native' and batch['archive']==native_archive and
                  replay.HEX.fullmatch(native_archive),'native archive')
    for key,value in dict(schema=spec['schema'],batch=cfg['batch'],contract=c.PIN,
                          graphModel=cfg['graphModel'],modulesModel=cfg['modulesModel']).items():
        c.exact(batch[key],value,key)
    games = batch['games']
    c.require(type(games) is list and len(games)==4 and len({g['game'] for g in games})==4,
              'four different games')
    return games


def zero(cfg,data_pin):
    return dict(schema='g3-synthetic-zero/1',batch=cfg['batch'],source='synthetic',archive=None,
                contract=c.PIN,graphModel=cfg['graphModel'],modulesModel=cfg['modulesModel'],
                program=identity()['program'],data=data_pin,step=0,optimizerState=None,
                cursor=None,outputs=[],authorized=False,committed=False)


def measure(cfg,w,games):
    results,terms,bindings = [],[],set()
    for g,tag in zip(games,c.TAGS):
        game,items = replay.game_rows(cfg,w,g,tag,bindings)
        results.append(game)
        terms.extend(items)
    c.require(len(terms)==sum(s['samples'] for r in results for s in r['seats'].values()),'accounting')
    return results,terms,c.reduce_terms(terms)


def preflight(raw,expected,*,detail=False,resume=None):
    cfg,w = c.parents()
    games = check_batch(raw,expected,cfg)
    state = zero(cfg,expected)
    if resume is not None:
        # Only replay from the untouched batch boundary. A partial or nonzero
        # checkpoint, even rehashed by the caller, cannot enter this path.
        c.exact(resume,state,'zero-step checkpoint')
    results,terms,sums = measure(cfg,w,games)
    grad = sums.pop('gradient')
    clipped = sums.pop('clipped')
    report = dict(schema='g3-preflight/1',status='SYNTHETIC_PREFLIGHT_ONLY',source='synthetic',
                  batch=cfg['batch'],trainable=False,authorized=False,readiness=cfg['readiness'],
                  checkpoint=state,checkpointSha256=c.sha(c.encode(state)),games=results,
                  termsSha256=c.sha(c.encode(terms)),gradientSha256=c.sha(c.encode(grad)),
                  clippedSha256=c.sha(c.encode(clipped)),**sums)
    if detail:
        report.update(terms=terms,gradient=grad,clipped=clipped)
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
        raw = sys.stdin.buffer.read() if str(a.batch)=='-' else a.batch.read_bytes()
        result = preflight(raw,a.sha256,detail=a.detail,
                           resume=prior['checkpoint'] if prior is not None else None)
        if prior is not None:
            c.exact(prior,result,'recomputed preflight differs')
        sys.stdout.buffer.write(c.encode(result))
    except (OSError,KeyError,IndexError,ValueError,OverflowError,TypeError) as ex:
        raise SystemExit('REJECT '+str(ex))


if __name__=='__main__':
    main()
