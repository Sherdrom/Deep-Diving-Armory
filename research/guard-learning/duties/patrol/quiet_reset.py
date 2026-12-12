"""Bounded reset for quiet sandbox movement probes, never for mission scoring."""
from time import monotonic


def changed_doors(before, after):
    def opened(scene):
        return {int(x) for x in scene["doors"].split(",") if x}
    return sorted(opened(after) - opened(before))


def settle(server, baseline, actor, read_scene, *, max_steps=12):
    return settle_fixtures(server, baseline, [actor], read_scene, max_steps=max_steps)


def settle_fixtures(server, baseline, actors, read_scene, *, max_steps=12):
    """Return evidence for two successive matching checks, or tell the caller to end the round."""
    ids = list(actors)
    if (len(ids) not in (1, 2) or any(type(k) != int or k <= 0 for k in ids)
            or len(set(ids)) != len(ids) or baseline["chars"] or read_scene(server)["chars"] != len(ids)):
        raise ValueError("Expected one or two distinct fixtures in an otherwise empty sandbox")
    start = monotonic()
    queued = server.call("cleanup_entities", ids=ids)
    if sorted(queued["queuedIds"]) != sorted(ids):
        raise RuntimeError("Unexpected removal receipt")
    history = []
    restored = []
    matches = 0
    for step in range(max_steps):
        server.step(10)
        scene = read_scene(server)
        history.append(scene)
        if not scene["chars"] and not restored:
            for item in changed_doors(baseline, scene):
                reply = server.call("set_component_field", entityId=item, component="Door",
                                    field="ShouldBeOpen", value=False)
                if reply["entityId"] != item or reply["newValue"] is not False:
                    raise RuntimeError("Unexpected door response")
                restored.append(item)
        matches = matches + 1 if scene == baseline else 0
        if matches == 2:
            break
    return dict(ready=matches == 2, checks=history, closed=restored,
                elapsed=monotonic()-start, frames=len(history)*10)
