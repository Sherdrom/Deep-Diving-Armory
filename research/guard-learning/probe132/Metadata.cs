// Data-only input. No assembly resolution, activation, methods or executable output from either PE.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Security.Cryptography;

static class Metadata {
    static string TypeName(MetadataReader md,EntityHandle h) {
        if(h.Kind==HandleKind.TypeDefinition) {
            var t=md.GetTypeDefinition((TypeDefinitionHandle)h);
            if(t.IsNested)return TypeName(md,t.GetDeclaringType())+"+"+md.GetString(t.Name);
            return (md.GetString(t.Namespace)+"."+md.GetString(t.Name)).TrimStart('.');
        }
        if(h.Kind==HandleKind.TypeReference) {
            var t=md.GetTypeReference((TypeReferenceHandle)h);
            return (md.GetString(t.Namespace)+"."+md.GetString(t.Name)).TrimStart('.');
        }
        return "other";
    }
    static string Sig(MetadataReader md,ref BlobReader sig) {
        var code=sig.ReadSignatureTypeCode();
        if(code==SignatureTypeCode.TypeHandle)return TypeName(md,sig.ReadTypeHandle());
        if(code==SignatureTypeCode.SZArray)return Sig(md,ref sig)+"[]";
        if(code==SignatureTypeCode.GenericTypeInstance)return Sig(md,ref sig);
        return code.ToString();
    }
    internal static object Describe(string path,string expected) {
        using var f=File.OpenRead(path);
        string sha=Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant();
        if(sha!=expected)throw new InvalidDataException("image pin");
        f.Position=0;
        using var pe=new PEReader(f,PEStreamOptions.PrefetchMetadata);
        var md=pe.GetMetadataReader();
        var name=md.GetString(md.GetAssemblyDefinition().Name);
        var mvid=md.GetGuid(md.GetModuleDefinition().Mvid);
        var wanted=Catalog.Roots.Where(r=>r.assembly==name).ToLookup(r=>r.owner);
        var fields=new List<object>();
        foreach(var h in md.TypeDefinitions) {
            var t=md.GetTypeDefinition(h);
            var owner=TypeName(md,h);
            if(!wanted.Contains(owner))continue;
            bool cctor=t.GetMethods().Any(m=>md.GetString(md.GetMethodDefinition(m).Name)==".cctor");
            foreach(var v in t.GetFields()) {
                var field=md.GetFieldDefinition(v);
                string id=md.GetString(field.Name);
                if(!wanted[owner].Any(x=>x.field==id))continue;
                var b=md.GetBlobReader(field.Signature);
                if(b.ReadSignatureHeader().Kind!=SignatureKind.Field)throw new InvalidDataException("field");
                var prefix=b;
                bool valueType=prefix.ReadByte()==0x11; // ELEMENT_TYPE_VALUETYPE on the declared field itself
                fields.Add(new {owner,field=id,token=MetadataTokens.GetToken(v),cctor,valueType,
                    isStatic=(field.Attributes&FieldAttributes.Static)!=0,
                    isPublic=(field.Attributes&FieldAttributes.FieldAccessMask)==FieldAttributes.Public,
                    shape=Sig(md,ref b)});
            }
        }
        return new {name,mvid,sha,fields};
    }
}
