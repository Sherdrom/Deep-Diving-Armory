"""Assemble one BCL-only reference executable. Never loads a game assembly."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PINS = {
    'intent_recall/read_policy.json': 'b5fe40d3678c3f74889c2bb6574478b25f733666eba883d9a7a04d0663b588d1',
    'intent_recall/READ.md': 'f419a5e611d8e6ec8a23cd718dec7b6117a83bd9f7043934cc5b08750d03c938',
    'intent_recall/architecture.json': 'f25ef4f84688b48775ba8d70813c67d629721e79417d33782402a3e88a74e79a',
    'intent_recall/DESIGN.md': '80ff876d245ffa8d55e696fc835ee0d95c412fa38ffa620f2a52a111716c61bf',
    'intent_recall/model.json': 'f0f2230c4ffe9fcbf96063cf0ffbb09a560bbe155300b692a95dd6ec87b66b9f',
    'intent_graph/model.json': '2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688',
    'intent_modules/model.json': '4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd',
    'intent_port/Intent.cs': 'baa8f91ab76d85b5d777753b6a2b12b2c0a11bd0561d86a3ccff5a09868e923a',
    'intent_port/build.py': 'dd30e3d1051030d71dae7ecabd178df2da0e2a6a1876be85cb6f64fb666764d0',
    'intent_graph/GraphModel.cs': 'f821a45fa1c7b5f3629594e1fe33ad2a7b1b353e6647f104208a4fc43e2d4f00',
    'intent_graph/GraphNavigation.cs': 'df94e8345fcad2540a391037b32ff5da6e20f2a88915de0dcca0b99371fd7c0e',
    'intent_modules/ModuleModel.cs': 'a5c0df64bf8645cfc8a56412a8acef65215e4c8566862b5711e2830c8e3b6e16',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def project(blobs):
    def read(name):
        return blobs[name].decode('utf8')
    wire = read('intent_port/Intent.cs').split('// Immutable parameters shared', 1)[0]
    g1 = read('intent_graph/GraphModel.cs')
    g2 = read('intent_modules/ModuleModel.cs')
    nav = read('intent_graph/GraphNavigation.cs')
    pick = nav[nav.index('            int index = -1;', nav.index('var result = graph!.Model.Forward')):
               nav.index('            int? goal = hold ?')]
    transformed = g1
    for old, new in [
        ('class GraphModel', 'class RecallGraph'),
        ('internal GraphModel(', 'internal RecallGraph('),
        ('double[][] G);', 'double[][] G,double[] Encoded,double[][] U,double[][] First);'),
        ('double[] previous)', 'double[] previous,double[][] addition)'),
        ('var g = Aggregate(neighbor2,Aggregate(neighbor1,nodes,links),links);',
         '''Wire.Require(addition.Length==n,"wrong node count");
        var u = new double[n][];
        var first = new double[n][];
        for (int i=0;i<n;i++)
        {
            u[i] = neighbor1.Run(Join(nodes[i],Mean(nodes,links[i])),linear:true);
            Wire.Require(addition[i].Length==32 && addition[i].All(double.IsFinite),"recall width");
            first[i] = new double[32];
            for (int j=0;j<32;j++)
            {
                double delta = addition[i][j], s = u[i][j];
                first[i][j] = Math.Tanh(delta==0 ? s : s+delta);
            }
        }
        var g = Aggregate(neighbor2,first,links);'''),
        ('new Output(scores,h,v,fused,g)', 'new Output(scores,h,v,fused,g,enc,u,first)'),
    ]:
        if transformed.count(old) != 1:
            raise ValueError('G1 projection drift: '+old)
        transformed = transformed.replace(old, new)
    # Retain the literal production tie break. There is no call, dispatch, or binding API.
    chooser = '''
internal static class Selector
{
    internal static int? Pick(RecallGraph.Output result,int[] legal,bool[] mask,int? keep)
    {
        int[] domain=legal;
        bool canKeep=keep.HasValue;
        int dest=keep ?? -1;
''' + pick + '''
        return hold ? dest : index<0 ? null : domain[index];
    }
}
'''
    return wire + g1 + g2 + transformed + chooser


def build(work):
    if not work.is_absolute() or work.resolve()!=work or not work.is_dir() or any(work.iterdir()):
        raise ValueError('provide an empty absolute temporary directory')
    blobs = {name: (ROOT/name).read_bytes() for name in PINS}
    if {key:sha(data) for key,data in blobs.items()} != PINS:
        raise ValueError('frozen inputs changed')
    code = work/'Frozen.cs'
    code.write_text(project(blobs))
    sources = [code]
    for name in ('Recall.cs', 'Driver.cs', 'Cases.cs'):
        f = work/name
        f.write_bytes((HERE/name).read_bytes())
        sources.append(f)
    api = runpy.run_path(str(ROOT/'intent_port/build.py'))
    dll = work/'Recall.dll'
    api['compile_bcl'](dll,sources,['-warnaserror+','-pathmap:'+str(work)+'=/recall'])
    outputs = {p.name:sha(p.read_bytes()) for p in sources+[dll,dll.with_suffix('.runtimeconfig.json'),HERE/'build.py']}
    manifest = dict(schema='offline-recall-bcl/1',inputs=PINS,outputs=outputs)
    (work/'build.json').write_text(json.dumps(manifest,sort_keys=True,separators=(',',':'))+'\n')
    return dll


if __name__ == '__main__':
    os.umask(0o077)
    print(build(Path(sys.argv[1])))
