"""No-signal branch only. No successor edge is created."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path.cwd()/'code'))
from recheck import stop_writes, read, inputs, reload, need, enc, h
sys.addaudithook(stop_writes)
data=json.load(sys.stdin)
config=read('request')
rc=read('receipt')
need(data==inputs() and data['proof']['full']['feedback']=='SKIP' and
     rc['updates']==rc['reentryUpdates']==0 and rc['status']=='SKIP' and
     rc['model']==data['parent']['policy'] and rc['checkpoint']==h(dict(data['parent'],cursor=rc['cursor'])) and
     rc['reload']==reload(config,data)==read('reload'),'skip')
sys.stdout.buffer.write(enc(rc))
