from fractions import Fraction
from math import prod
import unittest

from patrol import choice_review as audit, patrol_choice as trial
from patrol import patrol_resume as resume
from patrol import failure_timeline as trace


class TimelineTests(unittest.TestCase):
    def test_personal_clock_and_ineligible_actions(self):
        records=[]
        for i in range(1,6):
            records.append(dict(actor="h0",seq=i,start=i,issued=i,end=i+1,origin=4,target=6,
                                previousSeq=i-1 if i>1 else None,requests=1,legal=[5,6],
                                outcome="interrupted",reason="policy_change"))
        records[2].update(legal=None,previousSeq=None)
        records[3].update(issued=None,requests=0)
        records[4].update(outcome="censored",reason="episode_end")
        ranks=[dict(seat="h0",seq=a["seq"],original=6,received=0,legal=a["legal"])
               for a in records if a["legal"]]
        snapshots=[[1,9,"LastSeen",True]]+[[i,8,"None" if i==1 else "LastSeen",i==2] for i in range(1,7)]
        s=trace.timeline("h0",8,6,records,ranks,[],snapshots)
        self.assertEqual((s["valid"],s["beforeContact"],s["closedBeforeContact"]),(2,1,0))
        self.assertEqual((s["cache"],s["unissued"],s["censored"]),(1,1,1))
        self.assertTrue(s["feedbackPair"])
        records[1]["previousSeq"]=None
        self.assertFalse(trace.timeline("h0",8,6,records,ranks,[],snapshots)["feedbackPair"])
        empty=trace.timeline("h1",10,6,records,ranks,[],snapshots)
        self.assertEqual((empty["valid"],empty["beforeContact"]),(0,None))

    def test_reference_must_be_distinct_and_paired(self):
        def game(seed,won):
            return dict(seed=seed,won=won,complete=True,comparable=True,
                        seats=[dict(valid=2,feedbackPair=True) for _ in range(2)])
        a,b,c=trace.SEEDS[:3]
        games=[game(a,False),game(a,True),game(b,False),game(b,False),game(c,True)]
        self.assertFalse(trace.decide(games)["passed"])
        games.append(game(c,True))
        self.assertTrue(trace.decide(games)["passed"])
        games[1]["seats"][0]["valid"]=0
        self.assertFalse(trace.decide(games)["passed"])


class ResumeTests(unittest.TestCase):
    def test_common_endpoint_and_separate_attempt(self):
        rect=(5,10,10,10)
        a=dict(issued=2,seq=1,target=8)
        b=dict(issued=42,seq=2,previousSeq=1,target=8,lastRoom=8,end=55,outcome="completed",reason="entered")
        trace=[[55,8,8,8,1]]
        def hits(reason,terminal=5400):
            return resume.arrival(a,b,dict(result=reason,parent=1),trace,rect,terminal)
        self.assertEqual(hits("natural"),(trace[0],None))
        self.assertEqual(hits("resume"),(trace[0],trace[0]))
        self.assertEqual(hits("resume",54),(None,None))
        b.update(end=45,outcome="interrupted")
        self.assertEqual(hits("resume"),(trace[0],None))
        trace[0][0]=362
        self.assertEqual(hits("control"),(trace[0],None))
        trace[0][0]=363
        self.assertEqual(hits("control"),(None,None))

    def test_both_geometries_and_sham(self):
        games=[dict(**j,initial=[[0,1,2,9,1]]*3,pos=[2,1,2,9,1],config="same",frame=2,
                    valid=True,hit=False,stop=None,released=True,bound=j["mode"]=="B",
                    physical=j["mode"]=="B") for j in resume.schedule()]
        self.assertTrue(resume.summarize(games)["passed"])
        games[0]["released"]=False
        self.assertFalse(resume.summarize(games)["passed"])
        games[0]["released"]=True
        for r in games:
            if not r["group"]: r["physical"]=r["label"]=="B"
        self.assertFalse(resume.summarize(games)["passed"])


class PatrolChoiceTests(unittest.TestCase):
    def test_balanced_not_independent(self):
        schedule=list(trial.schedule())
        self.assertEqual(len({s["tag"] for s in schedule}),16)
        for key in trial.GROUPS:
            block=[s for s in schedule if s["group"]==key]
            self.assertEqual(sorted(s["label"] for s in block),list("AABB"))
            self.assertEqual(len(set(s["mode"] for s in block)),2 if key else 1)
            self.assertAlmostEqual(prod(j["conditional"] for j in block),float(Fraction(1,6)))
            self.assertEqual(block[-1]["conditional"],1)

    def test_original_interval(self):
        rect=(5,10,10,10)
        samples=[[1,8,8,7,1],[3,8,8,7,0],[7,8,8,7,1]]
        row=dict(issued=2,end=6)
        self.assertIsNone(audit.witness(row,samples,rect))
        row["end"]=7
        self.assertEqual(audit.witness(row,samples,rect),samples[-1])
        row["issued"]=None
        self.assertIsNone(audit.witness(row,samples,rect))

    def test_require_complete_repeats_and_alignment(self):
        games=[dict(group=1,initial=[[0,1,2,9,1]]*3,pos=[2,1,2,9,1],config="same",frame=2,
                    label=k,valid=True,hit=True,target=1 if k=="A" else 2,stop=None) for k in "ABBA"]
        self.assertTrue(audit.panel(games)["split"])
        games[-1]["target"]=3
        self.assertFalse(audit.panel(games)["split"])
        games[-1].update(target=1,pos=[2,20,2,9,1])
        self.assertFalse(audit.panel(games)["aligned"])
        games[-1]=dict(group=1,label="A",valid=False,hit=False,stop="not_triggered")
        self.assertFalse(audit.panel(games)["split"])

    def test_require_two_layouts_and_complete_negative_control(self):
        panels=[dict(group=k,split=i<2,valid=True) for i,k in enumerate(trial.GROUPS)]
        self.assertEqual(audit.verdict(panels),(2,True))
        panels[-1]["split"]=True
        self.assertEqual(audit.verdict(panels),(2,False))
        panels[-1].update(valid=False,split=False)
        self.assertEqual(audit.verdict(panels),(2,False))
        panels[-1]["valid"]=True
        panels[1]["split"]=False
        self.assertEqual(audit.verdict(panels),(1,False))

    def test_reject_peer_or_later_change(self):
        j=dict(seat="h1",seq=1,frame=2,id=22,legal=[11,13],scores=[2.0,1.0],original=11,
               room=10,pick=dict(actual=13,status="peer"),prefix=None,previousSeq=None)
        r=dict(actor="h1",seq=1,start=2,origin=10,target=13,legal=j["legal"],previousSeq=None)
        with self.assertRaises(AssertionError):
            audit.order_check([j],[r],[21,22])
        j["pick"]["actual"]=r["target"]=11
        audit.order_check([j],[r],[21,22])
        with self.assertRaises(AssertionError):
            audit.order_check([],[r],[21,22])
