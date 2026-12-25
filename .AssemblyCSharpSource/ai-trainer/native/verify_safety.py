"""Exercise known native emergencies separately from competitive matches."""
import argparse
import json
from pathlib import Path
import signal
import tempfile
import time

from evaluate import fixture, run, save, snapshot, MAPS
from stage import ROOT, build, check, compile_probe, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',choices=('native_eval.json','native_reroute.json'),default='native_eval.json')
    path = ROOT/'runs'/parser.parse_args().report
    original = sha(path)
    report = json.loads(path.read_bytes())
    check(not report['before'] and report['clean'], 'need a completed post-fix report')
    job = dict(fixture(MAPS[2],27255), arm='parent', g2=True, safetyCheck=True)
    initial = snapshot()
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='dda-safety-') as folder:
        tmp = Path(folder).resolve()
        engine = compile_probe(tmp)
        check(engine==report['engine'], 'engine changed')
        old, new = build(tmp,True,safety=True), build(tmp,safety=True)
        rows, processes = run(tmp,[(old,[job]),(new,[job])],90)
    check(not tmp.exists() and initial==snapshot(), 'cleanup')
    check(rows[0]['positions']==rows[1]['positions'], 'different initial positions')
    for r in rows:
        check(r['frames']==360 and r['outcome']=='safetyCheck','early terminal')
        print(r['metrics'])
    a,b = [r['metrics']['counts'] for r in rows]
    check(a['sameFrameSafetyYield']>0 and b['preUrgentSkipped']>0 and
          b['sameFrameSafetyYield']==0, 'safety intervention not demonstrated')
    report['safetyCheck'] = dict(description='Injected FindSafety priority before Tick on frames 1-180, then normal play through frame 360. Excluded from scores.',
                                 beforeRevision='b5a034bd',before=rows[0],after=rows[1],processes=processes,
                                 wall=time.monotonic()-start,clean=True)
    check(sha(path)==original, 'report changed')
    save(path,report)


if __name__=='__main__':
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupt)
    main()
