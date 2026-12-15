using System;
using System.IO;
using System.Text.Json;

// BCL only. Exercise the projected Life.cs at and after a confirmed removal.
internal static class IdentityCases
{
    static void Need(bool value) {
        if (!value) throw new Exception("identity witness fixture");
    }

    static void Case(bool died, bool removed, bool listed, int registration, bool ioError=false) {
        object actor = new object();
        object current = registration==0 ? null : registration==1 ? actor : new MemoryStream();
        int notes=0, removals=0;
        JsonElement note=default;
        var life=new Life("fixture",new[]{actor,new object(),new object()},new[]{7,8,9},"outside-crew",
            (kind, data) => {
                if (kind=="life_removed") removals++;
                if (kind!="life_identity_fault") return;
                notes++;
                if (ioError) throw new IOException("synthetic write error");
                note=JsonSerializer.SerializeToElement(data);
            });
        life.Track(0, _=>new {});
        if (died) life.Death(0,1,actor,actor,new Life.State(7,true,true,false,0,0),"fixture",null);
        if (removed) {
            life.CheckIdentity(0,1,actor,null,false,true,true,true);
            life.Track(1, _=>new {});
        }
        int frame=removed ? 2 : 1;
        try {
            life.CheckIdentity(0,frame,actor,current,listed,true,died,true);
            Need(died && current==null && !listed && removals==1 && notes==0);
        } catch(InvalidOperationException e) {
            Need(e.Message=="unproved disappearance" && notes==1 && removals==(removed ? 1 : 0));
            Need(!died || listed || current!=null);
            if (ioError) return;
            Need(note.GetProperty("frame").GetInt32()==frame && note.GetProperty("slot").GetInt32()==0
                && note.GetProperty("id").GetInt32()==7 && note.GetProperty("live").GetBoolean()==!died
                && note.GetProperty("listed").GetBoolean()==listed && note.GetProperty("dead").GetBoolean()==died
                && note.GetProperty("previouslyRemoved").GetBoolean()==removed
                && note.GetProperty("occupied").GetBoolean()==(current!=null)
                && note.GetProperty("same").GetBoolean()==ReferenceEquals(current,actor)
                && note.GetProperty("registeredType").GetString()==current?.GetType().FullName);
        }
    }

    public static void Run() {
        Case(true,false,false,0);
        Case(true,true,false,0);
        Case(false,false,false,0);
        Case(true,false,true,0);
        Case(true,true,true,0);
        Case(true,true,false,1);
        Case(true,true,false,2);
        Case(true,true,false,2,true);
    }
}
