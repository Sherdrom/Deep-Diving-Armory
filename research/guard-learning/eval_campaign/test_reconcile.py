"""Checks the boundary between the precommitted panel and the independent reader."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import reconcile as r


class Grid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.path=Path(cls.tmp.name).resolve()
        cli=[sys.executable,'-I','-B','-S',HERE/'plan.py']
        pin=subprocess.check_output(cli+['design','--tag','temporary','--parent',
             'resident-finished-0220-fdd8950f2366b135.json','--pin',
             '9d451f9ccd04c9422805cb9e83e2fecae0cced295aa68c273e9756d7be104d1b',
             '--last','resident-finished-0223-2d4891e156208aaa.json','--plan',
             '2d4891e156208aaa312caf48aa60e7a3cdc843de3514b35dd30f389057af9ae2',
             '--updates','2','--out',cls.path/'draft.json']).decode().strip()
        cls.folder=cls.path/'panel'
        cls.index=subprocess.check_output(cli+['freeze','--design',cls.path/'draft.json',
             '--pin',pin,'--child-pin','e0bef495011f1cb685eff4c2f836d6a9b17ca217dff436b7deefbefdf1f72e57',
             '--out',cls.folder]).decode().strip()
        cls.docs=r.load(cls.folder,cls.index)
        cls.jobs=cls.docs['design.json']['jobs']
        cls.rows=[]
        for j in cls.jobs:
            run=j['run']
            x=dict(repeat=j['repeat'],series=j['series'],childSlot=j['childSlot'],archive='/moved/'+run+'.zip')
            x.update({k:r.key((k,run)) for k in ('sha256','receipt','request','approval')})
            (cls.path/(run+'.zip')).touch()
            (cls.path/(run+'.json')).write_bytes(r.encode(x))
            cls.rows.append(r.entry(j,cls.path))

    def test_pinned(self):
        with self.assertRaisesRegex(ValueError,'digest'):
            r.load(self.folder,'0'*64)
        for job,row in zip(self.jobs,self.rows):
            self.assertEqual(row['archive'],str(self.path/(job['run']+'.zip')))
        groups=r.joint(self.docs,self.rows)
        self.assertEqual([len(x) for x in groups.values()],[6]*3)
        with self.assertRaisesRegex(ValueError,'archive digest'):
            r.complete(self.docs,self.path,None)

    def test_relocated_output(self):
        listing=r.report_archives(self.rows)
        old=[dict(x,archive='/previous/'+Path(x['archive']).name) for x in self.rows]
        self.assertEqual(r.encode(listing),r.encode(r.report_archives(old)))
        self.assertTrue(all(Path(x['archive']).is_absolute() for x in self.rows))
        self.assertEqual([x['archive'] for x in listing],[j['run']+'.zip' for j in self.jobs])
        for k in ('archive','receipt','sha256','request','approval'):
            moved=[dict(x) for x in old]
            moved[0][k]+='0'
            self.assertNotEqual(r.key(listing),r.key(r.report_archives(moved)))

    def test_missing_duplicate_or_reversed(self):
        with self.assertRaisesRegex(ValueError,'missing runs'):
            r.joint(self.docs,self.rows[:-1])
        with self.assertRaisesRegex(ValueError,'run order'):
            r.joint(self.docs,self.rows[::-1])
        for field in ('receipt','approval','request','sha256'):
            swapped=dict(self.rows[0],**{field:self.rows[1][field]})
            with self.assertRaisesRegex(ValueError,'reused '+field):
                r.joint(self.docs,[swapped]+self.rows[1:])

    def test_wrong_label(self):
        j=self.jobs[0]
        for changed in (dict(series='other'),dict(repeat=2),dict(childSlot='b')):
            with self.assertRaisesRegex(ValueError,'wrong'):
                r.entry(dict(j,**changed),self.path)
        bad=dict(self.rows[-1],childSlot='a')
        with self.assertRaisesRegex(ValueError,'orientation'):
            r.joint(self.docs,self.rows[:-1]+[bad])


if __name__=='__main__':
    unittest.main()
