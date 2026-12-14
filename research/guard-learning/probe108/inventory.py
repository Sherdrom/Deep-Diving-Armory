"""Transitive in-tree consumers. Include historical validators and tests, exclude data."""
import ast, hashlib, json
from pathlib import Path

def inventory(root):
    files={'.'.join(p.relative_to(root).with_suffix('').parts):p for p in sorted(root.glob('*/*.py'))}
    deps={}
    for name,path in files.items():
        edges=set()
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node,ast.ImportFrom) and node.module:
                edges.add(node.module)
                edges.update(node.module+'.'+v.name for v in node.names)
            if isinstance(node,ast.Import): edges.update(v.name for v in node.names)
        deps[name]=edges & files.keys()
    dist={'harness.patrol_duel':0}
    for n in range(1,len(files)):
        layer=[k for k,v in deps.items() if k not in dist and v.intersection(dist)]
        if not layer: break
        dist.update(dict.fromkeys(layer,n))
    return {k:dict(distance=d,imports=sorted(deps[k]&dist.keys()),sha256=hashlib.sha256(files[k].read_bytes()).hexdigest())
            for k,d in dist.items()}

if __name__=='__main__':
    print(json.dumps(inventory(Path(__file__).resolve().parent.parent/'duties'),sort_keys=True))
