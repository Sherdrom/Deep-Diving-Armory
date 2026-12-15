"""Reproduce only the n8dev01 scope rejection and verify isolation. No verdict or re-signing."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

REQUEST='06f3a61751983e6354b563759a2dd4dd8880897a2bf9168aa48455512dfbaf98'
GRANT='c3772026d21bde16e54eb2ad45a0b402f60689cfef3297a21ba4cd33cad8400a'
READER='151d3e02baa49e417ef526422a73850de13a32b4ea8f02845fce828421c81dc8'
SUMMARY='2f8b675d690801330964ba30a487919c1d86dac8bd46ee016b6800ee7929c440'


def need(ok,why):
    if not ok:
        raise ValueError(why)


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def reject(t):
    pending=t/'pending'
    verifier=pending/'source/verify.py'
    need(digest(verifier)==READER and digest(pending/'request.json')==REQUEST and
         digest(t/'summary.json')==SUMMARY, 'unrecognized window')
    fail=subprocess.run([sys.executable,'-I','-B','-S',verifier,'native',t,REQUEST,GRANT],
                        capture_output=True,timeout=60)
    need(fail.returncode==1 and not fail.stdout and
         fail.stderr.splitlines()[-1]==b'ValueError: observation scope', 'did not reproduce refusal')
    plan,obs,e=map(read,(pending/'request.json',pending/'observation.json',pending/'eval.json'))
    claim=read(t/'ist-claim.json')
    need(claim['approval']==GRANT and claim['request']==REQUEST and
         claim['run']==e['run']=='ist39b1a2a1e6a3', 'claim')
    need(obs['schema']=='patrol-stability-source/1' and obs['fixture'] is False and
         obs['authorized'] is obs['training'] is False and obs['updates']==0 and
         obs['evaluation']==plan['evaluation']==digest(pending/'eval.json') and
         e['code']==obs['api']['upstream'] and e['seeds']==[210058,210398] and
         all(e['lanes'][k]['role']=='L' for k in 'ab'), 'another scope difference')
    need(e['registry']['set']=='n8dev01' and
         "e['registry']['set'].startswith('ctxdev-')" in verifier.read_text().splitlines()[63],
         'different membership predicate')
    processes=[]
    for lane in 'ab':
        folder=t/'output'/lane
        finish,obs,freeze=map(read,(folder/'finish.json',folder/'observed.json',folder/'freeze.json'))
        pid=finish['pid']
        need(obs['gone'] and obs['exit']==0 and not obs['fault'] and finish['absent']['code']==1
             and obs['waitPid']==obs['pid']==pid and finish['deleted'] and
             finish['base']==freeze['base'],'retirement')
        events=list(map(json.loads,(folder/'boundary.jsonl').read_bytes().splitlines()))
        samples=[x['data'] for x in events if x['kind']=='sample']
        need(samples and all(s['pid']==pid and s['children']==s['ip']==0 for s in samples) and
             events[-2]['kind']=='wait' and events[-2]['data']['exit']==0 and
             events[-1]==dict(kind='gone',data=dict(pid=pid,gone=True)), 'isolation')
        processes.append(dict(pid=pid,exit=0,gone=True,samples=len(samples)))
    summary=read(t/'summary.json')
    need(summary['workers']==[x['pid'] for x in processes] and summary['jobs']==4 and
         summary['status']=='PASS' and not summary['training'] and summary['updates']==0,'host')
    return dict(status='STOP',failure='observation scope',reader=READER,line=64,
                expectedPrefix='ctxdev-',found='n8dev01',run=e['run'],request=REQUEST,grant=GRANT,
                processes=processes,hostJobs=4,accepted=0,results=None,updates=0)


if __name__=='__main__':
    print(json.dumps(reject(Path(sys.argv[1]).resolve()),sort_keys=True,separators=(',',':')))
