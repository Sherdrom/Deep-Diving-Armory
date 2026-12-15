// Metadata only. Never load an assembly or execute a type initializer.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Security.Cryptography;
using System.Text.Json;

if (args.Length != 4) throw new ArgumentException("catalog and three images");
using var catalog = JsonDocument.Parse(File.ReadAllBytes(args[0]));
var targets = catalog.RootElement.EnumerateArray().Select(x => x.GetProperty("root")).ToArray();
var result = new SortedDictionary<int, object>();
foreach (var path in args.Skip(1))
{
    var bytes = File.ReadAllBytes(path);
    using var pe = new PEReader(new MemoryStream(bytes, false));
    var md = pe.GetMetadataReader();
    var assembly = md.GetAssemblyDefinition();
    var name = md.GetString(assembly.Name);
    var mvid = md.GetGuid(md.GetModuleDefinition().Mvid);
    var image = new { name, mvid, version = assembly.Version.ToString(),
                      sha = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant() };
    string TypeName(TypeDefinitionHandle handle)
    {
        var td = md.GetTypeDefinition(handle);
        string ns = md.GetString(td.Namespace);
        string part = md.GetString(td.Name);
        if (td.IsNested) return TypeName(td.GetDeclaringType()) + "+" + part;
        return ns == "" ? part : ns + "." + part;
    }
    var types = md.TypeDefinitions.ToDictionary(TypeName);
    for (int i = 0; i < targets.Length; ++i)
    {
        var root = targets[i];
        if (root.GetProperty("assembly").GetString() != name) continue;
        string owner = root.GetProperty("owner").GetString()!;
        string field = root.GetProperty("field").GetString()!;
        var t = md.GetTypeDefinition(types[owner]);
        var f = t.GetFields().Single(k => md.GetString(md.GetFieldDefinition(k).Name) == field);
        if (!md.GetFieldDefinition(f).Attributes.HasFlag(FieldAttributes.Static))
            throw new InvalidOperationException("not a static root");
        bool cctor = t.GetMethods().Any(m => md.GetString(md.GetMethodDefinition(m).Name) == ".cctor");
        result.Add(i, new { owner, field, image, cctor, token = MetadataTokens.GetToken(f) });
    }
}
if (result.Count != targets.Length || targets.Length != 53) throw new InvalidOperationException("incomplete");
Console.WriteLine(JsonSerializer.Serialize(result.Values));
