"""Separate process. Read the new state by externally sealed digests, then invoke the 110 C# caller once."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from whole import Anchor,read,write,sha,need
import client,task

if __name__=='__main__':
    p=Path.cwd()
    root=p/'primary'
    cp=read(root/'state.json')
    model=Anchor(sys.argv[1],sys.argv[2],179).restore(cp)
    need(sha((root/'model.json').read_bytes())==sys.argv[2],'model file')
    names=list(task.CASES)
    requests=[task.request(name,'check-'+name+'-1',1,10000+i) for i,name in enumerate(names)]
    need(len(requests)==10,'matrix budget')
    responses=client.invoke(Path(sys.argv[3]),root/'model.json',requests,expected=sys.argv[2])
    write(p/'reload.json',dict(state=sys.argv[1],model=sys.argv[2],names=names,requests=requests,responses=responses))
    errors={}
    for name,req,res in zip(names,requests,responses):task.bound(name,req,res,model,errors)
    print('C#',len(names),errors)
