"""Unscored native access survey for a staged hunter. Never used as policy input."""
import argparse
from pathlib import Path
import signal
import tempfile

from evaluate import fixture, OPENINGS, run, save, snapshot
from stage import ROOT, build, check, compile_probe


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('maps',nargs='+',choices=OPENINGS)
    args = p.parse_args()
    jobs = [dict(fixture(name,27255),arm='handwritten',g2=False,survey=True) for name in args.maps]
    initial = snapshot()
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='dda-survey-') as folder:
        tmp = Path(folder).resolve()
        engine = compile_probe(tmp)
        dll = build(tmp,paths=True)
        rows, processes = run(tmp,[(dll,jobs)],90)
    check(not tmp.exists() and initial==snapshot(),'cleanup')
    for row in rows:
        name = row['job']['map']
        scene = row['metrics']['paths']['survey']
        check(scene and scene['nodes']>0,'no patrol search '+name)
        print(name,scene['nodes'],len(scene['gates']),[d['door'] for d in scene['gates'] if d['rejected']])
        save(ROOT/f'runs/native_survey_{name}.json',dict(engine=engine,job=row['job'],missingItem=row['missingItem'],
             survey=scene,processes=processes,clean=True))


if __name__=='__main__':
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupt)
    main()
