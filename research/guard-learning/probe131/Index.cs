// Metadata only. The CLI never loads code from any of these images.
using System;
using System.IO;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using System.Text.Json;
foreach(var path in args) {
    using var stream=File.OpenRead(path);
    using var pe=new PEReader(stream);
    var r=pe.GetMetadataReader();
    var f=r.GetAssemblyDefinition();
    Console.WriteLine(JsonSerializer.Serialize(new {name=r.GetString(f.Name),
        mvid=r.GetGuid(r.GetModuleDefinition().Mvid),version=f.Version.ToString()}));
}
