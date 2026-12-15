"""Pure private-source projection. No builder, jobs or launch path."""
from hashlib import sha256

# probe120.contract.DDA (HunterPatrol source), probe121.gate121.BRIDGE and N8 snapshot.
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


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('ambiguous source anchor '+old)
    return text.replace(old, new)


def project(sources):
    """Return new texts under the same logical file names. No changes to Rank or the wire."""
    for name, digest in PINS.items():
        if sha256(sources[name].encode()).hexdigest() != digest:
            raise ValueError('N8 source drift '+name)
    result = dict(sources)
    anchor = 'capture, i=>map.Rooms[i].ID);'
    result['HunterPatrol'] = once(sources['HunterPatrol'], anchor,
        'capture, i=>map.Rooms[i].ID, map.Rooms.Length, map.Links);')
    text = once(sources['ChoiceBridge'], 'RouteCapture capture, Func<int,int> mapId)',
                'RouteCapture capture, Func<int,int> mapId, int roomCount, int[][] mapLinks)')
    result['ChoiceBridge'] = once(text, '        Write("route_inputs",sealedInput);', '''        if (AppDomain.CurrentDomain.GetData("route.capture.reach6/1")
            is not Action<string,int,int[],int[][]> observe || roomCount != mapLinks.Length ||
            actor.IsDead || actor.Removed || actor.CurrentHull?.ID != origin)
            throw new InvalidOperationException("missing or stale route context");
        // Copy the exact argument graph. Never hand the host writable aliases into Map.
        observe(pending, actor.ID, Enumerable.Range(0,roomCount).Select(mapId).ToArray(),
            mapLinks.Select(row=>row.ToArray()).ToArray());
        Write("route_inputs",sealedInput);''')
    return result
