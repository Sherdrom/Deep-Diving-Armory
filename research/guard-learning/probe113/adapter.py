"""Generate a research-only 112 entry variant. No installation or startup."""
from pathlib import Path
import hashlib
ROOT=Path(__file__).resolve().parent


def once(s,old,new):
    if s.count(old)!=1:raise ValueError(old)
    return s.replace(old,new)


def bridge(code):
    # Apply after the frozen 109 bridge, to its in-memory source copy only.
    code=once(code,'if (recipient!=null) positions.Add(Position(recipient));',
              'if (recipient!=null && !Ended113(recipient)) positions.Add(Position(recipient));')
    code=once(code,'if (seats.ContainsKey(c)) observations.Add(', 'if (seats.ContainsKey(c) && !Ended113(c)) observations.Add(')
    code=once(code,'private static void Sample()', '''private static bool Ended113(Character c) =>
        System.AppDomain.CurrentDomain.GetData("probe.life113") is System.Func<object,bool> ended && ended(c);
    private static void Sample()''')
    return once(code,'var (opening,geometry) = (openingKey,layoutKey);','''if (Ended113(actor)) throw new InvalidOperationException("posthumous route");
        var (opening,geometry) = (openingKey,layoutKey);''')


def generate(path):
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!='1e95d24dc547592a645267672dde51b20ac4118c95d20d8a46301e7dcf115215':
        raise ValueError('112 source drift')
    s=data.decode()
    s=once(s,'static State[] last;', (ROOT/'Native.cs.in').read_text()+'\n    static State[] last;')
    s=once(s,'Dead.Clear(); Gone.Clear();','Dead.Clear(); Gone.Clear(); life=null;')
    s=once(s,'last=new State[3];','last=new State[3];\n        BeginLife(job,ids);')
    s=once(s,'        var s=Observe(ids,false);','''        if (life!=null) {
                if (PollLife(ids,start-before,Now-start)) break;
                for(int i=0;i<30;i++) {tick++; Step(1); Track(ids);}
                continue;
            }
            var s=Observe(ids,false);''')
    s=once(s,'foreach(var actor in roster) actor.OnDeath-=Death;', '''foreach(var actor in roster) actor.OnDeath-=Death;
        AppDomain.CurrentDomain.SetData("probe.life113",null);''')
    s=once(s,'        Emit("death",new {slot,','''        if(life!=null) {
            Need(slot>=0 && !c.Removed && c.ID==lifeIds[slot] && c.IsDead,"death identity");
            life.Death(slot,tick,c,Entity.FindEntityByID(c.ID),LifeState(c),
                cause==null || cause.Type.ToString()=="Unknown" ? null : cause.Type.ToString(),cause?.Killer?.ID);
            return;
        }
        Emit("death",new {slot,''')
    s=once(s,'static void Track(int[] ids) {','''static void Track(int[] ids) {
        if(life!=null) { TrackLife(ids); return; }''')
    return once(s,'var receipt=port.Choose(','''life?.Request(seat=="h0"?0:seat=="h1"?1:-1,tick,seq);
            var receipt=port.Choose(''')


def sources(entry_path,common,legacy_bridge):
    """Host builder supplies the same frozen 107 common() map and 109 staging closure.
    Only return private build inputs. No edits of mod source, configuration or game state."""
    files=dict(common)
    files['ChoiceBridge']=bridge(legacy_bridge(files['ChoiceBridge']))
    return dict(entry=generate(entry_path),life=(ROOT/'Life.cs').read_text(),dda=files)
