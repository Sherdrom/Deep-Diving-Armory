"""Only the sealed offline pair may be checked; no launch or archive execution."""
import sys
import subprocess
import traceback
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from sources import BASE,ENGINE,RULE,FREEZE,PINS,FILES,digest,sha,enc,parse,need,rules


def put(key,data):
    with (ROOT/key).open('xb') as fp:
        fp.write(enc(data))


def get(key):
    return parse((ROOT/key).read_bytes())


def child(mode,data=b''):
    p=subprocess.run([sys.executable,'-I','-B',str(HERE/'audit.py'),mode],
                     input=data,capture_output=True,cwd=ROOT)
    need(p.returncode==0,'inverse process',p.stderr.decode()[-1800:])
    return parse(p.stdout)


def design():
    return dict(schema='N-prefix/S1S2/126-V.1',base=BASE,engine=ENGINE,algorithms=RULE,freeze=FREEZE,
                approvals=PINS,scope=['S1','S2'],units='1-based local files, integer task frames, 60 Hz',
                layers=rules.ALL,scoreTolerance=rules.TOL,matching='frame,seat,occurrence in S1 order',
                expectation='exact prefix, locators, timing, verdict; STOP retained; no missing imputation',
                joint='target decision ordinal execution dispatch calls returns close'.split(),
                synthetic=digest(get('fixtures.json')),source={x:sha((HERE/x).read_bytes()) for x in FILES},
                budget=dict(pairs=1,examples=18,forward=1,inverse=1))


def receipt():
    need('front' not in sys.modules and 'prefix' not in sys.modules,'not independent')
    d=design()
    need(enc(d)==(ROOT/'design.json').read_bytes() and (ROOT/'design.sha256').read_text().strip()==digest(d)
         and get('once.json')==dict(seal=digest(d)),'seal')
    if (ROOT/'STOP.json').exists():
        return dict(status='STOP',incident=digest(get('STOP.json')),seal=digest(d))
    import inverse
    report=get('prefix.json')
    verdict=inverse.run(report)
    c=report['comparison']
    f=c['fork']
    return dict(status='AUDIT_MATCH',strict=verdict,counterexamples=c['decision']['counterexamples'],
                engineStatus='STOP',unitStatus=['PASS','PASS'],layers=len(c['layers']),
                jointLayers=len(report['joint']),pair=digest(report),seal=digest(d),
                first=[dict(seat=x['s'],frame=x['t'],rank=x['n'],goal=x['goal']) for x in f['split']] if f else None,
                scoreTermSufficient=f['oppositeMarginsWithCommonBase'] if f else None,
                examples=len(get('fixtures.json')),realStarts=0,training=False)


def main():
    mode=sys.argv[1]
    if mode in ('verify','toy-inverse'):
        sys.addaudithook(rules.readonly)
        if mode=='verify':
            output=receipt()
        else:
            import fixtures
            output=fixtures.backward(parse(sys.stdin.buffer.read()))
        sys.stdout.buffer.write(enc(output))
        return
    need(HERE.name=='code' and ROOT.name.startswith('prefix-126V-'),'external evidence only')
    if mode=='seal':
        import fixtures
        toy=fixtures.forward()
        result=child('toy-inverse',enc(toy))
        need(len(result)==len(toy)==18,'toy budget')
        put('fixtures.json',result)
        d=design()
        put('design.json',d)
        with (ROOT/'design.sha256').open('x') as f:
            f.write(digest(d)+'\n')
        print('sealed',digest(d),len(toy))
        return
    need(mode=='once','bad mode')
    put('once.json',dict(seal=digest(get('design.json'))))
    step='sealed'
    try:
        need((ROOT/'design.json').read_bytes()==enc(design()) and
             (ROOT/'design.sha256').read_text().strip()==digest(design()),'sealed design')
        step='forward'
        import front
        report=front.run()
        put('prefix.json',report)
        step='independent'
        result=child('verify')
        need(result['status']=='AUDIT_MATCH' and result['pair']==digest(report),'receipt')
    except Exception:
        t=traceback.format_exc().replace(str(ROOT),'$OUT').replace(str(Path.home()),'$HOME')
        put('STOP.json',dict(stage=step,first=t))
        result=dict(status='STOP',incident=digest(get('STOP.json')),seal=digest(get('design.json')))
    put('receipt.json',result)
    print(enc(result).decode(),end='')


if __name__=='__main__':
    main()
