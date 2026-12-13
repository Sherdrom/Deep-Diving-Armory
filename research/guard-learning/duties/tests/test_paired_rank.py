from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from patrol import action_smoke as smoke, paired_rank


class PairedRankTests(unittest.TestCase):
    def test_build_scope(self):
        for seed in (-1, 2**32, True, "0", 1.5):
            with self.assertRaises(ValueError):
                paired_rank.instrument(smoke.MOD, smoke.D, seed=seed)
        with self.assertRaises(ValueError):
            paired_rank.instrument(smoke.MOD, smoke.D)

    def test_native_route(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            shutil.copy(smoke.MOD/smoke.CODE/"PatrolRoute.cs", p)
            shutil.copy(smoke.D/"training/PatrolSalt.cs", p)
            (p/"test.csproj").write_text("""<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
            <OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework>
            <ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable>
            <NuGetAudit>false</NuGetAudit></PropertyGroup></Project>""")
            (p/"Program.cs").write_text("""
using DDA.EnemyAI;
static void Check(bool ok) { if (!ok) throw new Exception("rank invariant"); }
var links = Enumerable.Range(0,11).Select(_ => Array.Empty<int>()).ToArray();
links[0]=[5]; links[5]=[0,10]; links[10]=[5];
var distances = PatrolRoute.Distances(links);
var route = new PatrolRoute(links.Length);
int Pick(int salt, float gap) => route.Choose(0,links,distances,0,salt,[0,0,0,gap,0,0]);
foreach (uint seed in new uint[] {0, 42, uint.MaxValue})
{
    var first = PatrolSalt.Resolve("h0",1,seed);
    var second = PatrolSalt.Resolve("h1",2,seed);
    Check(first.Salt != second.Salt && second.Mode=="paired");
    foreach (int id in new[] {6235,6252,6235})
    {
        var original = PatrolSalt.Resolve("h1",id);
        Check(original.Salt==id && original.Mode=="native");
        Check(PatrolSalt.Resolve("unknown",id,seed).Salt==id);
        var fixedInput = PatrolSalt.Resolve("h1",id,seed);
        Check(fixedInput.Salt==second.Salt && fixedInput.ActualId==id);
        foreach (float gap in new[] {0f,1e-8f,1f})
        {
            Check(Pick(id,gap)==Pick(original.Salt,gap));
            Check(Pick(fixedInput.Salt,gap)==Pick(second.Salt,gap));
        }
        Check(Pick(id,1)==5 && Pick(fixedInput.Salt,1)==5);
    }
}
// At one vs two hops the base margin is half the coefficient.
Check(Pick(6235,0)!=Pick(6252,0));
Check(Pick(6235,1e-8f)!=Pick(6252,1e-8f));
""")
            subprocess.run(["dotnet","build","-c","Release","--disable-build-servers","-v:q"],cwd=p,check=True)
            subprocess.run(["dotnet","--roll-forward","Major","bin/Release/net8.0/test.dll"],cwd=p,check=True)
