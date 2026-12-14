"""Handwritten only. No sockets, no host, no real process observations."""
from pathlib import Path
import tempfile
from patrol import n8_listeners as l
from tests.test_n8_session import test_files, test_contract

def test():
    udp='p27\nf3\ntIPv4\nPUDP\nn*:39904\n'
    tcp='p27\nf5\ntIPv4\nPTCP\nn127.0.0.1:39906\nTST=LISTEN\n'
    pair=('f9\ntIPv4\nPTCP\nn127.0.0.1:39906->127.0.0.1:50363\nTST=ESTABLISHED\n'
          'p24\nf3\ntIPv4\nPTCP\nn127.0.0.1:50363->127.0.0.1:39906\nTST=ESTABLISHED\n')
    cases=[(udp,tcp,True),(udp,tcp+pair,True),(udp,tcp+pair.split('p24')[0],False),
           (udp.replace('f3\n',''),tcp,False),(udp.replace('p27','p26'),tcp,False),
           (udp.replace('39904','30904'),tcp,False),(udp.replace('*','127.0.0.1'),tcp,False),
           (udp+udp[4:].replace('f3','f4'),tcp,False),(udp+udp.replace('p27','p26'),tcp,False),
           (udp,tcp.replace('IPv4','IPv6'),False),(udp,tcp.replace('TCP','UDP'),False),
           (udp,tcp.replace('LISTEN','CLOSED'),False),(udp,tcp[:-1],False),
           (udp,tcp+tcp[4:].replace('f5','f8'),False),('p27\nf3\n',tcp,False),
           ('status',tcp,False),(udp,'stderr',False),('exception',tcp,False),('group',tcp,False),
           ('path',tcp,False),(udp,tcp.replace('127.0.0.1','0.0.0.0'),False),
           (udp,tcp+pair.replace('50363','50111',1),False)]
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        for i,(u,t,want) in enumerate(cases):
            def fake(k):
                if u=='exception' and k=='udp':raise RuntimeError()
                return dict(argv=l.command(k),exit=int(u=='status'),err='error' if t=='stderr' else None,
                    fields=(udp if u in ('path','group') else u) if k=='udp' else t)
            def ident(pid,f):
                return dict(pid=pid,path='foreign' if u=='path' else f,session=23,group=1 if u=='group' else 23)
            phase='fixture'+str(i)
            try:
                l.check(root,phase,27,root/'server',24,root/'host',23,query=fake,identify=ident)
                ok=True
            except ValueError:ok=False
            assert ok==want
            expected=dict(server=dict(pid=27,path=str(root.resolve()/'server'),group=23,session=23),
                          host=dict(pid=24,path=str(root.resolve()/'host'),group=23,session=23),peer=None)
            assert all(x['ok'] for x in l.audit(root,phase,expected).values())==want
        names={'BarotraumaMCP':'BarotraumaMCPServer','Deep-Diving-Armory':'Deep-Diving-ArmoryServer',
               'Vanilla_Components_Expanded':'VanillaComponentsExpandedServer'}
        game=root.resolve()
        (game/'core.xml').touch()
        mods=dict(packages=[dict(name='Vanilla',path='core.xml',order=0,core=True)],plugins=[])
        for i,(n,a) in enumerate(names.items(),1):
            base=game/'LocalMods'/n
            base.mkdir(parents=True)
            (base/'filelist.xml').touch()
            mods['packages'].append(dict(name=n,path='LocalMods/'+n+'/filelist.xml',core=False,order=i))
            mods['plugins'].append(dict(package=n,assembly=a,path=str(base)))
        def collect():return l.verify_mods(l.mod_snapshot(mods,game,{k:k for k in names}))
        assert collect()==names
        for source in [mods['plugins'][1],mods['packages'][1]]:
            old=source['path']
            source['path']=str(game)
            try:collect()
            except ValueError:pass
            else:raise AssertionError('accepted wrong path')
            source['path']=old
    test_contract()
    print(dict(parser=len(cases),malformed=len(cases)-2,mods=3,synthetic=test_files()))

if __name__=='__main__':test()
