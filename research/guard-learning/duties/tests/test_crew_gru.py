"""Synthetic-only, including controller, actual worker interpreters, audit and receipt."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from harness import sequence_study as c, crew_gru as n


def example():
    groups=[]
    for s,flags in enumerate(('1101','0101','1011','0010')):
        rows=[]
        for a,win in zip(('00','01','10','11'),flags):
            receipts={}
            for j,seat in enumerate(('resident','hunter')):
                receipts[seat]='DDAWING id={} role={} bit={} bias={} weight=0 patrol={}'.format(
                    j+1,('outpost','hunter')[j],(s+j)%2,a[j],a[j])
            trace=[]
            for t in (0,30,90,210,300,420):
                state={str(i):dict(hull=1,dead=False,down=False,removed=False,captured=False) for i in range(1,6)}
                state['1']['hull']=2 if (t>=30 and a[0]=='1') or t>=210 else 1
                state['2']['hull']=2 if (t>=90 and s%2) else 1
                if t>=300 and win=='1':
                    state['3']['down']=state['5']['down']=True
                if t==420 and win=='0':
                    state['1']['captured']=state['4']['captured']=True
                if not trace or state!=trace[-1][1] or t==420:
                    trace.append([t,state])
            rows.append(dict(seed=s,arm=a,fixture=dict(layout='AB'[s%2]),receipts=receipts,
                ids=[1,2,3,4,5],entrants=[3,5],requiredIds=[1,4],exit=3,trace=trace,
                end='wipe' if win=='1' else 'cleared'))
        groups.append(rows)
    return dict(rows=groups,split=2,compat=dict(parent='fixture',tables=['01','10']))


def control(root,fixture,mode='fixture'):
    return subprocess.run([sys.executable,'-B','-m','harness.sequence_study',str(root),mode,'sample'],
                         input=n.dump(fixture),capture_output=True)


class Crew(unittest.TestCase):
    def test_process_path_and_receipt(self):
        fixture=example()
        with TemporaryDirectory() as folder:
            root=Path(folder)
            ran=control(root,fixture)
            self.assertEqual(ran.returncode,0,ran.stderr.decode()[-2200:])
            report=c.read(root/'audit.json')
            self.assertTrue(report['engineering'])
            self.assertEqual(report['data']['training']['wins'],5)
            self.assertEqual(report['temporal']['rate'],5/8)
            self.assertEqual(report['temporal']['all']['wins'],4)
            verify=control(root,fixture,'fixture-verify')
            self.assertEqual((verify.returncode,verify.stdout),(0,ran.stdout),verify.stderr.decode()[-1200:])
            f=root/'predictions.json'
            old=c.read(f)
            old['predictions']['future']=[1]
            f.write_bytes(n.dump(old))
            stop=control(root,fixture,'fixture-verify')
            self.assertNotEqual(stop.returncode,0)
            self.assertIn(b'unexpected fields',stop.stderr)

    def test_private_memory_and_options(self):
        w=n.initialize()
        m=n.Memory(w)
        inputs=[[j,1,j,0]+[0]*20 for j in range(2)]
        first=[m.observe(j,x) for j,x in enumerate(inputs)]
        second=[m.observe(j,x) for j,x in enumerate(inputs)]
        self.assertTrue(all(a!=b for a,b in zip(first,second)))
        m.start()
        for j in (1,0):
            self.assertEqual(m.observe(j,inputs[j]),first[j])
            self.assertEqual(m.observe(j,inputs[j]),second[j])
        out=m.observe(1,inputs[1],[([0]*6,True),([1]*6,False),([1]*6,True)])
        self.assertEqual(out['enabled'],['value'])
        self.assertEqual(out['correction'],0)
        self.assertEqual(len(out['coordination']),4)
        for branch in ('correction','coordination','candidate'):
            self.assertEqual(n.output(out,branch,'original'),'original')
        self.assertEqual(n.output(out,'value',None),out['value'])
        self.assertIsNone(out['candidate'][1])
        self.assertNotEqual(out['candidate'][0],out['candidate'][2])
        self.assertEqual(len(m.observe(0,inputs[0],[([0]*6,True)])['candidate']),1)
        self.assertEqual(first[1]['candidate'],[])
        self.assertEqual(n.duty('10',1,0),n.duty('10',1,0,extended=True,weights=w))
        with self.assertRaisesRegex(ValueError,'role'):
            m.observe(1,inputs[0])
        opts=dict(n.CONFIG,widths=[24,9,8,6,5])
        tiny=n.Memory(n.initialize(opts),opts)
        self.assertEqual(len(tiny.observe(0,inputs[0])['coordination']),4)

    def test_leakage_blocked(self):
        data=example()
        x=c.prefixes(data['rows'][:2])
        y=[0]*len(x)
        with self.assertRaisesRegex(ValueError,'fields'):
            c.invoke('fit',x=x,y=y,prior=data['compat'])
        with self.assertRaisesRegex(ValueError,'fields'):
            c.invoke('infer',model={},x=x,identity='bad',y=y)
        with self.assertRaisesRegex(ValueError,'reload'):
            c.invoke('infer',model={},x=x,identity='bad')
        x[0][0][-1]=1
        with self.assertRaisesRegex(ValueError,'mask'):
            c.invoke('fit',x=x,y=y)
        with TemporaryDirectory() as folder:
            data['future']=True
            res=control(Path(folder),data)
            self.assertNotEqual(res.returncode,0)
            self.assertIn(b'unexpected fields',res.stderr)
            self.assertFalse((Path(folder)/'model.json').exists())

    def test_sparse_prefix(self):
        rows=example()['rows']
        x=c.prefixes(rows)
        self.assertEqual([t[3] for t in x[0]],[0,0,0,0,1,0])
        rows[0][0]['trace'][-1][1]['1']['hull']=3
        rows[0][0]['end']='draw'
        self.assertEqual(x,c.prefixes(rows))


if __name__=='__main__':
    unittest.main()
