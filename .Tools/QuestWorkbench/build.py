"""Run with Python 3 to build the offline quest editor from this checkout."""
import base64
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat
from catalog import build_catalog

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def pack(filename, keys):
    data = (ROOT / "text" / filename).read_bytes()
    root = ET.fromstring(data)
    if root.tag != "infotexts":
        raise ValueError(f"{filename}: expected infotexts")
    # Expat reports UTF-8 byte positions. Splice only these ranges at export.
    parser = expat.ParserCreate()
    starts, spans = {}, {}
    depth = 0

    def start(name, attrs):
        nonlocal depth
        depth += 1
        if depth == 2 and name in keys:
            at = parser.CurrentByteIndex
            opening = ("<" + name + ">").encode()
            if data[at:at + len(opening)] != opening or name in starts:
                raise ValueError(f"{filename}: unsupported or duplicate text entry {name}")
            starts[name] = at + len(opening)

    def end(name):
        nonlocal depth
        if depth == 2 and name in keys:
            spans[name] = [starts[name], parser.CurrentByteIndex]
        depth -= 1

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(data, True)
    values = {}
    for node in root:
        if node.tag in keys:
            if len(node):
                raise ValueError(f"{filename}: nested markup in {node.tag}")
            values[node.tag] = node.text or ""
    labels = {n.tag[10:]: n.text for n in root
              if n.tag.startswith(("dda.quest.ui.", "dda.quest.npc.", "dda.quest.faction."))}
    return dict(name=filename, xml=base64.b64encode(data).decode(), values=values, spans=spans, labels=labels, insert=data.rindex(b"</infotexts>"),
                newline="\r\n" if b"\r\n" in data else "\n")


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
        objectives = [dict(id=o.attrib["id"], type=o.get("type", o.tag), target=o.attrib["target"],
                           count=int(o.get("count", 1))) for o in node.findall("Objectives/*")]
        trust = {}
        for r in node.findall("Prerequisites/RequireTrust"):
            who = r.get("npc", npc)
            trust[who] = max(trust.get(who, 0), int(r.attrib["count"]))
        quests.append(dict(
            id=node.attrib["id"], npc=npc, file=path.name, category=node.attrib["category"],
            repeat=node.get("repeatable", "false").lower() in ("1", "true"),
            remote=node.get("allowRemoteTurnIn", "false").lower() in ("1", "true"),
            requires=[r.attrib["id"] for r in node.findall("Prerequisites/RequireQuest")],
            trust=trust, objectives=objectives,
            marks=int(reward.get("marks", 0)), gain=int(reward.get("trust", 0)),
            legacyRep=int(reward.get("reputation", 0)),
            reputation=[dict(faction=r.get("faction", npcs[npc]["faction"]), amount=int(r.attrib["amount"]))
                        for r in reward.findall("Reputation")],
            items=[dict(id=i.attrib["id"], count=int(i.get("count", 1))) for i in reward.findall("Item")],
            unlock=[s.strip() for s in reward.get("unlock", "").split(",") if s.strip()]))
    return quests, dict(name=path.name, xml=base64.b64encode(raw).decode(), spans=spans,
                        insert=raw.rindex(b"</Quests>"), newline="\r\n" if b"\r\n" in raw else "\n")


def make_data():
    npcs = {n.attrib["id"]: dict(n.attrib) for n in ET.parse(ROOT / "Quests/npcs.xml").findall("Npc")}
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
    names = {}
    for lang, filename in [("zh", "chinese.xml"), ("en", "English.xml")]:
        names[lang] = {n.tag[11:]: n.text for n in ET.parse(ROOT / "text" / filename).getroot()
                       if n.tag.startswith("entityname.")}
    textures = {}
    for npc in npcs.values():
        texture = npc.get("texture", "")
        if texture.startswith("%ModDir%/") and texture not in textures:
            textures[texture] = base64.b64encode((ROOT / texture[9:]).read_bytes()).decode()
    return dict(quests=quests, packs=packs, items=names, npcs=npcs, files=files, textures=textures)


def main():
    data = json.dumps(make_data(), ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    catalog = json.dumps(build_catalog(ROOT), ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page = (HERE / "page.html").read_text(encoding="utf-8")
    page = (page.replace("/* WORKBENCH_CSS */", (HERE / "style.css").read_text(encoding="utf-8"))
            .replace("/* RULE_FORM */", (HERE / "rules.js").read_text(encoding="utf-8"))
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
