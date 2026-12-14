"""Two constructed guard cases only. No runtime/platform calls."""
from patrol.runtime_precheck import BLOCKED, RUNTIME, eligible, parse


def test_missing():
    tag='n95-'+'a'*32
    old=parse(dict(group='prior',tag=tag,clean=True,exit=71,error=BLOCKED,lines=[]),'prior',tag)
    assert old['checks']==0 and old['temp'] is old['mutex'] is None
    assert not eligible(old,{})


def test_outside_write():
    tag='n95-'+'b'*32
    fake=dict(group='candidate',tag=tag,clean=True,exit=0,error='',lines=[
        RUNTIME,'group candidate '+tag,'sentinel allow cleaned','sentinel allow cleaned',
        'temp created 4 unlink=0 close=0 mm-exhelper.dylib.'+tag+'.a1b2c3',
        'mutex owned shm','mutex created released reopened released absent','done'])
    try: parse(fake,'candidate',tag)
    except ValueError as ex: assert str(ex)=='isolation'
    else: raise AssertionError('unexpected permission accepted')


if __name__=='__main__':
    test_missing()
    test_outside_write()
