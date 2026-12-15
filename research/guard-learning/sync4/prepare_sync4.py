"""Build one isolated synchronous four-worker experiment from a signed parent.

No launcher, approval writer, production queue or promotion interface.
"""
from functools import partial
from pathlib import Path
import sys
import tempfile
from types import FunctionType, SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE),str(ROOT/'endurance'),str(ROOT/'map_setup')]
import project_setup
import wave as base
from projection import old, derive, edits, amend, key, need, sha
from controller import read, save, digest, encode
import cohort

BASE = 'ba3e874b4844a47e55cea10a4c05f2242617e5489b66e7cf4c5941c94450b9ee'
SCHEMA = 'sync-four/1'
CAP = 5


def inputs():
    need(key(base.inputs()) == BASE, 'unreviewed endurance inputs')
    return dict(base=BASE, **project_setup.sources(),
                **{f:sha(HERE/f) for f in ('prepare_sync4.py','cohort.py','trial.py','PRESET.md')},
                **{f:sha(ROOT/f) for f in ('quad/limits.py','prefix_delta/phase_time.py')})


SOURCE = inputs()
checked = derive(old.verify.checked,[("'long-wave/1'",repr(SCHEMA))])


def verifier():
    return edits(base.verifier(), ("'endurance/1'", repr(SCHEMA)))


class Projection(base.Projection):
    def gate_source(self):
        need(type(self.cap) is int and self.cap == CAP, 'five games per worker only')
        self.limits.update(combinedSamples=4*self.samples)
        return edits(super().gate_source(),
            ('isolated-endurance','isolated-sync-four'),
            ('endurance/1','sync-four/1',2),
            ('endurance-study/1','sync-four-study/1'),
            ('endurance-claim/1','sync-four-claim/1'),
            ('endurance-approval/1','sync-four-approval/1'),
            ("'en[0-9a-f]", "'sf[0-9a-f]"),
            ("[['a', 'b']]", "[['a', 'b', 'c', 'd']]"),
            ("{'a', 'b'}", "set(GROUPS[0])"),
            ('engineStarts=2','engineStarts=4',2),
            ('games=10,','games=20,',2))

    def plans(self,d,t,domain):
        jobs = derive(old.proj.plans, [
            ('long-wave-worker/1','sync-four-worker/1'),
            ('return make(d, t, gate.GROUPS, 4)','return make(d, t, gate.GROUPS, 5)')],gate=self.gate)
        return jobs(d,t,domain)

    def native(self,d,t,trust,domain):
        src = super().native(d,t,trust,domain)
        amend(src/'HotPolicy.cs',('slot<2','slot<4'),('ordinal*2L+slot','ordinal*4L+slot'))
        project_setup.native(src, phase=0)
        return src

    def finish(self,s):
        super().finish(s)
        (s/'verify.py').write_text(verifier())
        cohort.workers(s)
        cohort.optimizer(s)
        cohort.replay(s)
        project_setup.reader(s, phase=0)
        for p in s.glob('*.py'):
            compile(p.read_text(),str(p),'exec')


def bind(fn):
    """Give the pinned builder its own globals; leave the historical module untouched."""
    return FunctionType(fn.__code__,dict(fn.__globals__, Projection=Projection, SOURCE=SOURCE,
                        SCHEMA=SCHEMA, inputs=inputs, checked=checked, verifier=verifier),
                        fn.__name__,fn.__defaults__,fn.__closure__)


class Case:
    def __init__(self, cap):
        bind(base.Case.__init__)(self,cap)
        # The second projection is also private. Never patch the shared tempfile module.
        self.reconstruct.__globals__['tempfile'] = SimpleNamespace(
            TemporaryDirectory=partial(tempfile.TemporaryDirectory,dir='/private/tmp'))


review = bind(base.review)
pack = derive(base.pack, [("'wave-a-b'","'wave-a-b-c-d'")], Projection=Projection,
              checked=checked, verifier=verifier)
main = derive(base.main, [
    ("len(args) in (3,4)", "len(args)==3"),
    ("Case(int(args[3]) if len(args)==4 else 20)", "Case(CAP)"),
    ("draft TAG FILE [25|20|10|5]", "draft TAG FILE")],
    Case=Case, CAP=CAP, SOURCE=SOURCE, checked=checked, review=review, pack=pack)


if __name__ == '__main__':
    main(sys.argv[1:])
