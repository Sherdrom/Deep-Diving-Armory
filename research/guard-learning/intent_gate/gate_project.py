"""In-memory projection of the eight sealed N8 units. No entrypoint to run a game."""
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = HERE.parent/'intent_port'
SLOT = 'dda.patrol.intent.live/1'
SCHEMA = 'patrol-intent-gate/1'
INTENT = 'baa8f91ab76d85b5d777753b6a2b12b2c0a11bd0561d86a3ccff5a09868e923a'
PINS = {
    'HunterPatrol': 'b78428e628e05f06466d0b93f236c0410115b3f9a5de5988e6464802c93f10f5',
    'ChoiceBridge': 'b65a62f0f67b2aabb65eef446502f6a31d9e2f8600399e7ecb715680d2a8a754',
    'RouteCapture': '8f9f51d209830fbed95d22dcfba5fb97840d01276b4d0d9c4a24e868c9c9d3d4',
    'PatrolRoute': '8da417e9a2610fed5bdf61ec7ac63291dd911662083e71da90ae4be5d1b3f192',
    'PatrolBridge': '779c93556df177d93f2b2a228af78e375c9c2587986ecc4def4a76c38dc2911b',
    'ActionExecutor': 'e2e3b255ec74bac1e199b6d05b6952a938192c9c574e5c771ca613dc9f458095',
    'PatrolChoice': 'cc616b9de3c31811f4b2f0ab9c5084c4a0f66d9c1a20afdf7eb2067f7ab473e9',
    'RuntimeTap': '42b00532054aecb44305ebb6be10eafc6be1cce10d04b7c4a96bc58368ba88ce',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def once(s,old,new):
    if s.count(old)!=1:
        raise ValueError('ambiguous projection '+old)
    return s.replace(old,new)


def project(sources: dict[str,str]) -> dict[str,str]:
    if set(sources)!=set(PINS):
        raise ValueError('expected eight N8 sources')
    for name,h in PINS.items():
        if sha(sources[name].encode())!=h:
            raise ValueError('source drift '+name)
    result = dict(sources)
    raw = (PORT/'Intent.cs').read_bytes()
    if sha(raw)!=INTENT:
        raise ValueError('intent model implementation drift')
    result['Intent'] = raw.decode()
    result['IntentGate'] = (HERE/'IntentGate.cs').read_text()
    p = once(sources['PatrolBridge'],'        episode = key;',
             '        var observer = TakeIntent(key);\n        episode = key;')
    registration = '        for (int i=0;i<crew.Length;i++) seats.Add(crew[i],new(key,"h"+i));'
    p = once(p,registration,registration+'\n        intent = observer;')
    observe = '    internal static void Observe(Character c)\n    {'
    p = once(p,observe,observe+'\n        if (seats.ContainsKey(c)) intent?.ObserveLife(c);')
    result['PatrolBridge'] = once(p,'        EndTrace(); seats.Clear();',
                                  '        EndTrace(); seats.Clear(); StopIntent();')
    tap = sources['RuntimeTap']
    enter = '        Mirror("enter",'
    tap = once(tap,enter,'        LiveIntent.Enter(c,seats[c]);\n'+enter)
    ret = '        Mirror("return",new {seat=Who(c),call=chooseCalls[c==recipient?0:1],target=result?.ID});'
    tap = once(tap,ret,ret+'\n        LiveIntent.Complete(c,seats[c],result?.ID);')
    opened = '''    private static void Opened(Character c,ActionExecutor ex,int origin,int[]? legal) =>
        Mirror("execution",new {seat=Who(c),seq=ex.Active,origin,goal=ex.Target,legal});'''
    tap = once(tap,opened,opened.replace(' =>','\n    {')+'''
        LiveIntent.Opened(c,ex,legal);
    }''')
    sent = '        Mirror(sent?"seek_return":"seek_rejected",scope);'
    result['RuntimeTap'] = once(tap,sent,sent+'\n        LiveIntent.Dispatched(c,id,goal,sent);')
    result['ChoiceBridge'] = once(sources['ChoiceBridge'],'        pending=null;',
                                  '        LiveIntent.Stage(c,pending!,index,legal);\n        pending=null;')
    # Evaluate the original cache predicate once, including its original short-circuit order.
    cache = '''        if (room < 0) return null;
        if (destination >= 0 && (destination != room || survey && !AtWaypoint()) && now < deadline)
            return map!.Rooms[destination];'''
    result['HunterPatrol'] = once(sources['HunterPatrol'],cache,'''        if (room < 0)
        {
            PatrolBridge.OriginalIntent(actor,"no_room",null);
            return null;
        }
        if (destination >= 0 && (destination != room || survey && !AtWaypoint()) && now < deadline)
        {
            var cached = map!.Rooms[destination];
            if (!PatrolBridge.RenewIntent(actor,cached,map.Rooms,room,map.Distance,map.Links)) return cached;
        }
        else PatrolBridge.OriginalIntent(actor,destination < 0 ? "no_goal" : now >= deadline ? "expired" : "arrived",
            destination < 0 ? null : (int?)map!.Rooms[destination].ID);''')
    return result
