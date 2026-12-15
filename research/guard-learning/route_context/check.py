"""Independent migration checks. Never optimize on game records or touch a training cursor."""
import json
import math
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/'validation_series')]
import branch
from branch import head,require
import effect
from room_features import projected

PUBLICATION=('resident-finished-0220-fdd8950f2366b135.json',
             '9d451f9ccd04c9422805cb9e83e2fecae0cced295aa68c273e9756d7be104d1b')
ANCHOR='13b5d65c7c5e91d0e2ec44fca10285efedff105e33d5777b1eecac9e95192525'


def hand_example():
    # Two otherwise identical choices. The second has more rooms reachable beyond the first hop.
    row=[0.,0.,0.,1.,0.,.4]
    return [row,row.copy()],[True,True],[.35,.72]


def hand_update(b):
    rows,mask,z=hand_example()
    start=branch.evaluate(b,rows,mask,z)
    require(start[2]==0 and start[1]==[.5,.5],'fixture tie')
    fixed=head.encode(b['base'])
    losses=[]
    for _ in range(6):
        grad=branch.log_gradient(b,rows,mask,z,1)
        b=branch.apply_gradient(b,grad,rate=.2,momentum=.5)
        require(head.encode(b['base'])==fixed,'changed base')
        losses.append(-math.log(branch.evaluate(b,rows,mask,z)[1][1]))
    require(losses[-1]<losses[0] and branch.evaluate(b,rows,mask,z)[2]==1,'fixture gain')
    require(branch.evaluate(b,rows,mask,None)[:3]==start[:3],'missing context')
    return b,losses


def forward(b,rows,mask,z,draw):
    scores,p,best,_=branch.evaluate(b,rows,mask,z)
    return scores,p,best,head.pick(p,best,draw)


def child():
    item=json.loads(sys.stdin.buffer.read(),object_pairs_hook=head.strict)
    b=branch.restore(head.encode(item['snapshot']),item['pin'],item['anchor'])
    sys.stdout.buffer.write(head.encode(forward(b,*hand_example(),.515)))


def run():
    parent=effect.published(*PUBLICATION)
    b=branch.attach(parent,ANCHOR)
    w=branch.widen(b,16)
    sample,losses=hand_update(b)
    wider=branch.widen(sample,16)
    require(head.encode(sample['base'])==head.encode(wider['base'])==head.encode(parent),'frozen state')
    for snapshot in (b,w,sample,wider):
        packet=dict(snapshot=snapshot,pin=head.digest(snapshot),anchor=ANCHOR)
        raw=subprocess.check_output([sys.executable,'-I','-B','-S',__file__,'child'],input=head.encode(packet))
        require(raw==head.encode(forward(snapshot,*hand_example(),.515)),'new process replay')
    bank,_=effect.bank()
    by_draw={item[1]:item for item in bank}
    columns={}
    n=positions=0
    for item,_,reach,trace in projected():
        game,counter,x,u=item
        require(counter not in columns and item==by_draw[counter],'foreign option or draw')
        columns[counter]=(reach,trace)
        mask=[True]*len(x)
        raw,p,top,_=head.forward(parent['model'],x,mask)
        old=(raw,p,top,head.pick(p,top,u))
        for v,col in ((b,reach),(w,reach),(sample,None),(wider,None)):
            require(head.encode(forward(v,x,mask,col,u))==head.encode(old),'drift')
        require(head.encode(forward(sample,x,mask,reach,u))==head.encode(forward(wider,x,mask,reach,u)),
                'changed when widened')
        n+=1
        positions+=len(x)
    features=head.digest([columns[q[1]] for q in bank])
    require(features=='43571f607373dd7ccd8c2bd13d6fc118100e22b6712a4c24164b0618395c8cd4'
            and n==624 and positions==21233 and head.digest(parent)==ANCHOR,'bank coverage')
    return dict(status='OFFLINE_ONLY',core=ANCHOR,inputs=head.digest(bank),context=features,
                games=len({r[0] for r in bank}),requests=n,positions=positions,
                oldParameterCount=64,optionalParameterCount=[len(b['theta']),len(w['theta'])],
                unchangedAtImport=n,unchangedWithoutContext=n,unchangedAtWidening=n,reloads=4,
                syntheticChoiceBefore=0,syntheticChoiceAfter=1,syntheticLoss=losses,
                nativeOptimization=0,trainingDraws=0)


if __name__=='__main__':
    if sys.argv[1:]==['child']:
        child()
    else:
        require(len(sys.argv)==1,'unexpected arguments')
        sys.stdout.buffer.write(head.encode(run()))
