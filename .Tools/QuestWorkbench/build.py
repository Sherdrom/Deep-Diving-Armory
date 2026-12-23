"""Run with Python 3 to build the offline quest editor from this checkout."""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat
from PIL import Image
from catalog import build_catalog

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

PRESET_TEXTURES = [
    "%ModDir%/Missions/icon/pigcat.png",
    "%ModDir%/Missions/icon/destory.png",
    "%ModDir%/Missions/icon/ghost.png",
    "%ModDir%/Missions/icon/grizzlies.png",
    "%ModDir%/misc/ui.png",
]


def is_true(value, default=False):
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true")


def parse_item_amount(node):
    cond = float(node.get("condition", "1"))
    return dict(
        id=node.attrib["id"],
        count=int(node.get("count", 1)),
        condition=1 if abs(cond - 1.0) < 1e-6 else round(cond, 4),
        toship=is_true(node.get("toship"), False),
        incrate=is_true(node.get("incrate"), False),
        perplayer=is_true(node.get("perplayer"), False),
    )


def pack(filename, keys):
    data = (ROOT / "text" / filename).read_bytes()
    root = ET.fromstring(data)
    if root.tag != "infotexts":
        raise ValueError(f"{filename}: expected infotexts")
    # Track quest keys plus existing NPC & charactername keys so edits patch in-place.
    tracked = set(keys)
    for node in root:
        if node.tag.startswith(("dda.quest.npc.", "charactername.")):
            tracked.add(node.tag)
    # Expat reports UTF-8 byte positions. Splice only these ranges at export.
    parser = expat.ParserCreate()
    starts, spans = {}, {}
    depth = 0

    def start(name, attrs):
        nonlocal depth
        depth += 1
        if depth == 2 and name in tracked:
            at = parser.CurrentByteIndex
            opening = ("<" + name + ">").encode()
            if data[at:at + len(opening)] != opening or name in starts:
                raise ValueError(f"{filename}: unsupported or duplicate text entry {name}")
            starts[name] = at + len(opening)

    def end(name):
        nonlocal depth
        if depth == 2 and name in tracked:
            spans[name] = [starts[name], parser.CurrentByteIndex]
        depth -= 1

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(data, True)
    values = {}
    for node in root:
        if node.tag in tracked:
            if len(node):
                raise ValueError(f"{filename}: nested markup in {node.tag}")
            values[node.tag] = node.text or ""
    labels = {n.tag[10:]: (n.text or "") for n in root
              if n.tag.startswith(("dda.quest.ui.", "dda.quest.npc.", "dda.quest.faction.", "dda.quest.zone."))}
    return dict(name=filename, xml=base64.b64encode(data).decode(), values=values, spans=spans, labels=labels,
                insert=data.rindex(b"</infotexts>"), newline="\r\n" if b"\r\n" in data else "\n")


def read_npcs(path):
    raw = path.read_bytes()
    root = ET.fromstring(raw)
    if root.tag != "Npcs":
        raise ValueError(f"{path}: expected Npcs")
    parser = expat.ParserCreate()
    spans = {}
    current = None

    def start(name, attrs):
        nonlocal current
        if name == "Npc":
            current = attrs["id"]
            spans[current] = [parser.CurrentByteIndex]

    def end(name):
        nonlocal current
        if name == "Npc" and current is not None:
            spans[current].append(raw.index(b">", parser.CurrentByteIndex) + 1)
            current = None

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(raw, True)
    npcs = {}
    for node in root.findall("Npc"):
        a = node.attrib
        npcs[a["id"]] = dict(
            id=a["id"],
            npcIdentifier=a.get("npcIdentifier", ""),
            tags=a.get("tags", ""),
            texture=a.get("texture", ""),
            sourcerect=a.get("sourcerect", ""),
            color=a.get("color", ""),
            faction=a["faction"],
        )
    npc_file = dict(name=path.name, xml=base64.b64encode(raw).decode(), spans=spans,
                    insert=raw.rindex(b"</Npcs>"), newline="\r\n" if b"\r\n" in raw else "\n")
    return npcs, npc_file


def read_npc_assets(npcs):
    npc_set_path = ROOT / "NPC/QuestNpcs.xml"
    event_path = ROOT / "Missions/quest_npcs_event.xml"
    npc_defs = {}
    npc_set_file = None
    if npc_set_path.is_file():
        raw = npc_set_path.read_bytes()
        root = ET.fromstring(raw)
        parser = expat.ParserCreate()
        spans = {}
        current = None
        depth = 0

        def start(name, attrs):
            nonlocal current, depth
            depth += 1
            if name.lower() == "npc" and depth == 3 and "identifier" in attrs:
                current = attrs["identifier"]
                spans[current] = [parser.CurrentByteIndex]

        def end(name):
            nonlocal current, depth
            if name.lower() == "npc" and depth == 3 and current is not None:
                spans[current].append(raw.index(b">", parser.CurrentByteIndex) + 1)
                current = None
            depth -= 1

        parser.StartElementHandler, parser.EndElementHandler = start, end
        parser.Parse(raw, True)
        for node in root.findall("npcset/npc"):
            ident = node.attrib.get("identifier", "")
            if not ident:
                continue
            char_node = node.find("Character")
            gear = []
            item_set = node.find("ItemSet")
            if item_set is not None:
                for item in item_set.findall("Item"):
                    iid = item.attrib.get("identifier", "")
                    if iid and iid.lower() not in ("idcard", "headset", "divingmask"):
                        gear.append(iid)
            npc_defs[ident] = dict(
                identifier=ident,
                job=node.get("job", "securityofficer"),
                healthmultiplier=float(node.get("healthmultiplier", "5")),
                gender=char_node.get("gender", "") if char_node is not None else "",
                gear=gear,
            )
        npc_set_file = dict(name=npc_set_path.name, folder="NPC", xml=base64.b64encode(raw).decode(),
                            spans=spans, insert=raw.rindex(b"</npcset>"),
                            newline="\r\n" if b"\r\n" in raw else "\n")

    event_defs = {}
    event_file = None
    if event_path.is_file():
        raw = event_path.read_bytes()
        root = ET.fromstring(raw)
        parser = expat.ParserCreate()
        event_spans, set_spans = {}, {}
        cur_event = cur_set = None
        depth = 0

        def start(name, attrs):
            nonlocal cur_event, cur_set, depth
            depth += 1
            if name == "ScriptedEvent" and depth == 3 and "identifier" in attrs:
                cur_event = attrs["identifier"]
                event_spans[cur_event] = [parser.CurrentByteIndex]
            elif name == "EventSet" and depth == 2 and "identifier" in attrs:
                cur_set = attrs["identifier"]
                set_spans[cur_set] = [parser.CurrentByteIndex]

        def end(name):
            nonlocal cur_event, cur_set, depth
            if name == "ScriptedEvent" and depth == 3 and cur_event is not None:
                event_spans[cur_event].append(raw.index(b">", parser.CurrentByteIndex) + 1)
                cur_event = None
            elif name == "EventSet" and depth == 2 and cur_set is not None:
                set_spans[cur_set].append(raw.index(b">", parser.CurrentByteIndex) + 1)
                cur_set = None
            depth -= 1

        parser.StartElementHandler, parser.EndElementHandler = start, end
        parser.Parse(raw, True)
        events_by_id = {}
        for ev in root.findall("EventPrefabs/ScriptedEvent"):
            ev_id = ev.attrib.get("identifier", "")
            spawn = ev.find("SpawnAction")
            if ev_id and spawn is not None:
                events_by_id[ev_id] = dict(
                    eventId=ev_id,
                    npcIdentifier=spawn.get("npcidentifier", ""),
                    targetmoduletags=spawn.get("targetmoduletags", ""),
                    godMode=any(is_true(g.get("enabled"), True) for g in ev.findall("GodModeAction")),
                )
        for es in root.findall("EventSet"):
            set_id = es.attrib.get("identifier", "")
            ref = es.find("ScriptedEvent")
            if ref is None:
                continue
            ev_info = events_by_id.get(ref.get("identifier", ""))
            if ev_info and ev_info["npcIdentifier"]:
                event_defs[ev_info["npcIdentifier"]] = dict(
                    **ev_info,
                    setId=set_id,
                    locationtype=es.get("locationtype", ""),
                    eventFaction=es.get("faction", ""),
                )
        event_file = dict(name=event_path.name, folder="Missions", xml=base64.b64encode(raw).decode(),
                          eventSpans=event_spans, setSpans=set_spans,
                          eventInsert=raw.rindex(b"</EventPrefabs>"), setInsert=raw.rindex(b"</Randomevents>"),
                          newline="\r\n" if b"\r\n" in raw else "\n")

    spawns = {}
    for npc_id, npc in npcs.items():
        ident = npc.get("npcIdentifier", "")
        if ident and (ident in npc_defs or ident in event_defs):
            nd = npc_defs.get(ident, {})
            ed = event_defs.get(ident, {})
            spawns[npc_id] = dict(
                enabled=True,
                npcIdentifier=ident,
                job=nd.get("job", "securityofficer"),
                healthmultiplier=nd.get("healthmultiplier", 5),
                gender=nd.get("gender", ""),
                gear=nd.get("gear", []),
                locationtype=ed.get("locationtype", ""),
                eventFaction=ed.get("eventFaction", ""),
                targetmoduletags=ed.get("targetmoduletags", ""),
                godMode=ed.get("godMode", False),
                eventId=ed.get("eventId", "dda_quest_event_" + npc_id),
                setId=ed.get("setId", "dda_quest_set_" + npc_id),
            )
    return dict(questNpcsFile=npc_set_file, questEventsFile=event_file, spawns=spawns)


def read_rules(path, npcs):
    raw = path.read_bytes()
    root = ET.fromstring(raw)
    if root.tag != "Quests":
        raise ValueError(f"{path}: expected Quests")
    parser = expat.ParserCreate()
    spans = {}
    current = None

    def start(name, attrs):
        nonlocal current
        if name == "Quest":
            current = attrs["id"]
            spans[current] = [parser.CurrentByteIndex]

    def end(name):
        if name == "Quest":
            spans[current].append(raw.index(b">", parser.CurrentByteIndex) + 1)

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(raw, True)
    quests = []
    for node in root.findall("Quest"):
        npc = node.attrib["npc"]
        reward = node.find("Rewards")
        if reward is None:
            reward = ET.Element("Rewards")
        objectives = []
        for o in node.findall("Objectives/*"):
            raw_type = o.get("type", o.tag)
            canonical = {
                "deliveritem": "DeliverItem",
                "killtag": "KillTag",
                "reachlocation": "ReachLocation",
                "custom": "Custom",
                "completemission": "CompleteMission",
            }.get(raw_type.lower(), raw_type)
            entry = dict(id=o.attrib["id"], type=canonical, target=o.attrib["target"], count=int(o.get("count", 1)))
            if canonical == "CompleteMission":
                entry["dispatch"] = is_true(o.get("dispatch"), True)
            objectives.append(entry)
        trust = {}
        for r in node.findall("Prerequisites/RequireTrust"):
            who = r.get("npc", npc)
            trust[who] = max(trust.get(who, 0), int(r.attrib["count"]))
        diff_node = node.find("Prerequisites/RequireDifficulty")
        zone_node = node.find("Prerequisites/RequireZone")
        min_difficulty = int(diff_node.get("min", 0)) if diff_node is not None else 0
        min_zone = int(zone_node.get("min", 0)) if zone_node is not None else 0
        on_accept = [parse_item_amount(i) for i in node.findall("OnAccept/Item")]
        quests.append(dict(
            id=node.attrib["id"], npc=npc, file=path.name, category=node.attrib["category"],
            repeat=is_true(node.get("repeatable"), False),
            remote=is_true(node.get("allowRemoteTurnIn"), False),
            requires=[r.attrib["id"] for r in node.findall("Prerequisites/RequireQuest")],
            trust=trust, minDifficulty=min_difficulty, minZone=min_zone,
            onAccept=on_accept, objectives=objectives,
            marks=int(reward.get("marks", 0)), gain=int(reward.get("trust", 0)),
            legacyRep=int(reward.get("reputation", 0)),
            reputation=[dict(faction=r.get("faction", npcs[npc]["faction"]),
                             amount=int(r.attrib["amount"]),
                             opposing=int(r.get("amountforopposingfaction", 0)))
                        for r in reward.findall("Reputation")],
            items=[parse_item_amount(i) for i in reward.findall("Item")],
            unlock=[s.strip() for s in reward.get("unlock", "").split(",") if s.strip()]))
    return quests, dict(name=path.name, xml=base64.b64encode(raw).decode(), spans=spans,
                        insert=raw.rindex(b"</Quests>"), newline="\r\n" if b"\r\n" in raw else "\n")


def encode_texture(rel_path):
    disk = ROOT / rel_path[9:]
    if not disk.is_file():
        return None
    with Image.open(disk) as img:
        out = BytesIO()
        img.convert("RGBA").save(out, format="WEBP", quality=88, method=3)
        return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode()


def make_data():
    npcs, npc_file = read_npcs(ROOT / "Quests/npcs.xml")
    npc_assets = read_npc_assets(npcs)
    quests, files = [], {}
    paths = sorted((ROOT / "Quests").iterdir(), key=lambda p: (p.name.lower(), p.name))
    for path in paths:
        name = path.name.lower()
        if name == "quests.xml" or (name.startswith("quests_") and name.endswith(".xml")):
            rows, files[path.name] = read_rules(path, npcs)
            quests.extend(rows)
    if len({q["id"] for q in quests}) != len(quests):
        raise ValueError("Duplicate quest ID in quest catalog")
    keys = {"dda.quest." + q["id"] + "." + field for q in quests
            for field in ["title", "desc", "quote", "location", *["obj." + o["id"] for o in q["objectives"]]]}
    packs = {lang: pack(name + "Quests.xml", keys) for lang, name in [("zh", "Chinese"), ("en", "English")]}
    for q in quests:
        for p in packs.values():
            for field in ["title", "desc"]:
                if not p["values"].get("dda.quest." + q["id"] + "." + field):
                    raise ValueError(f"{p['name']}: missing {q['id']}.{field}")
    names, mission_names = {}, {}
    for lang, filename in [("zh", "Chinese.xml"), ("en", "English.xml")]:
        root = ET.parse(ROOT / "text" / filename).getroot()
        names[lang] = {n.tag[11:]: n.text for n in root if n.tag.startswith("entityname.") and n.text}
        mission_names[lang] = {n.tag[12:]: n.text for n in root if n.tag.startswith("missionname.") and n.text}
    textures = {}
    texture_paths = list(dict.fromkeys([*(npc.get("texture", "") for npc in npcs.values()), *PRESET_TEXTURES]))
    for texture in texture_paths:
        if texture.startswith("%ModDir%/") and texture not in textures:
            encoded = encode_texture(texture)
            if encoded:
                textures[texture] = encoded
    return dict(quests=quests, packs=packs, items=names, missions=mission_names,
                npcs=npcs, npcFile=npc_file, npcAssets=npc_assets, files=files, textures=textures)


def main():
    data = json.dumps(make_data(), ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    catalog = json.dumps(build_catalog(ROOT), ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page = (HERE / "page.html").read_text(encoding="utf-8")
    page = (page.replace("/* WORKBENCH_CSS */", (HERE / "style.css").read_text(encoding="utf-8"))
            .replace("/* RULE_FORM */", (HERE / "rules.js").read_text(encoding="utf-8"))
            .replace("/* NPC_FORM */", (HERE / "npc.js").read_text(encoding="utf-8"))
            .replace("/* IMPORT_XML */", (HERE / "import.js").read_text(encoding="utf-8"))
            .replace("/* TARGET_PICKER */", (HERE / "picker.js").read_text(encoding="utf-8"))
            .replace("/* DISK_SAVE */", (HERE / "disk-save.js").read_text(encoding="utf-8"))
            .replace("/* WORKBENCH_JS */", (HERE / "workbench.js").read_text(encoding="utf-8"))
            .replace("DATA_HASH", hashlib.sha256(data.encode()).hexdigest()[:20])
            .replace("TARGET_CATALOG", catalog).replace("PROJECT_DATA", data))
    path = HERE / "DDA剧情工作台.html"
    path.write_bytes(page.encode())
    print(path)


if __name__ == "__main__":
    main()
