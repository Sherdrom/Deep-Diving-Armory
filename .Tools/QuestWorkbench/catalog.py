"""Build the offline target index from the packages' declared prefabs and sprites."""
import base64
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import re
from xml.etree import ElementTree as ET

try:
    from PIL import Image
except ImportError:
    raise SystemExit("生成缩略图需要 Pillow。请使用装有 Pillow 的 Python 运行 build.py。")


def game_directory(mod):
    manifest = Path("Content/ContentPackages/Vanilla.xml")
    if os.environ.get("BAROTRAUMA_DIR"):
        game = Path(os.environ["BAROTRAUMA_DIR"]).expanduser()
        if not (game / manifest).is_file():
            raise SystemExit(f"BAROTRAUMA_DIR 下找不到 {manifest}")
        return game
    steam = Path.home() / "Library/Application Support/Steam/steamapps/common/Barotrauma"
    for path in (*mod.parents, steam / "Barotrauma.app/Contents/MacOS",
                 Path.home() / ".local/share/Steam/steamapps/common/Barotrauma"):
        if (path / manifest).is_file():
            return path
    print("未找到原版 Content，仅收录当前模组资源。可设置 BAROTRAUMA_DIR 后重新生成。")
    return None


def attrs(node):
    return {k.lower(): v for k, v in node.attrib.items()}


def entries(node):
    for child in node:
        if child.tag.lower() == "override":
            yield from entries(child)
        else:
            yield child


@lru_cache(maxsize=None)
def real_case(path):
    # Some package declarations differ from the checked-in filename only by case.
    if path.exists() or path == path.parent:
        return path
    parent = real_case(path.parent)
    if parent.is_dir():
        return next((p for p in parent.iterdir() if p.name.casefold() == path.name.casefold()), path)
    return path


def asset(name, file, mod, game):
    name = name.replace("\\", "/")
    if name.lower().startswith("%moddir%/"):
        return real_case(mod / name[9:])
    if name.lower().startswith("content/"):
        return real_case(game / name) if game else None
    return real_case(file.parent / name)


def sprite(node, file, mod, game, default_texture=""):
    if node is None:
        return None
    a = attrs(node)
    texture = a.get("texture") or default_texture
    path = asset(texture, file, mod, game) if texture else None
    if not path or not path.is_file():
        return None
    def numbers(key):
        return tuple(int(n.strip()) for n in a[key].split(","))
    if a.get("sourcerect"):
        x, y, w, h = numbers("sourcerect")
    elif a.get("sheetelementsize"):
        w, h = numbers("sheetelementsize")
        sx, sy = numbers("sheetindex") if a.get("sheetindex") else (0, 0)
        x, y = sx * w, sy * h
    else:
        return path, None
    return path, (x, y, x + w, y + h)


def creature_icon(file, mod, game):
    ragdoll = real_case(file.parent / "Ragdolls" / (file.stem + "DefaultRagdoll.xml"))
    if not ragdoll.is_file():
        return None
    root = ET.parse(ragdoll).getroot()
    for limb in root:
        if attrs(limb).get("type", "").lower() == "head":
            for child in limb:
                if child.tag.lower() in ("sprite", "deformablesprite"):
                    return sprite(child, ragdoll, mod, game, attrs(root).get("texture", ""))


def thumbnails(groups):
    images = []
    by_texture = defaultdict(lambda: defaultdict(list))
    for group in groups.values():
        for row in group.values():
            spec = row.pop("sprite", None)
            if spec:
                by_texture[spec[0]][spec[1]].append(row)
    for path, crops in by_texture.items():
        with Image.open(path) as sheet:
            for box, rows in crops.items():
                if box and (box[2] <= box[0] or box[3] <= box[1]):
                    continue
                icon = (sheet.crop(box) if box else sheet).convert("RGBA")
                bounds = icon.getbbox()
                if not bounds:
                    continue
                icon = icon.crop(bounds)
                icon.thumbnail((72, 60), Image.Resampling.LANCZOS)
                out = BytesIO()
                icon.save(out, format="WEBP", quality=82, method=3)
                for row in rows:
                    row["image"] = len(images)
                images.append(base64.b64encode(out.getvalue()).decode())
    return images


def build_catalog(mod):
    game = game_directory(mod)
    manifests = [(mod / "filelist.xml", "模组")]
    if game:
        manifests.insert(0, (game / "Content/ContentPackages/Vanilla.xml", "原版"))
    labels, item_defs, creatures = {}, {}, {}
    groups = {key: {} for key in ("DeliverItem", "ReachLocation", "KillTag", "CompleteMission", "Custom", "Faction", "NpcIdent", "NpcTag")}

    def add(kind, ident, name, categories, source, icon=None):
        groups[kind][ident.lower()] = dict(id=ident, name=name, categories=categories, source=source, sprite=icon)

    def tags(raw, category, source, kinds=("KillTag",)):
        for tag in (s.strip() for s in raw.split(",")):
            if not tag:
                continue
            for kind in kinds:
                if tag.lower() not in groups[kind]:
                    add(kind, tag, "", [category], source)

    files = []
    for manifest, source in manifests:
        for entry in ET.parse(manifest).getroot():
            kind = entry.tag.lower()
            if kind not in ("item", "locationtypes", "character", "npcsets", "factions", "missions", "text"):
                continue
            file = asset(entry.get("file"), manifest, mod, game)
            if not file or not file.is_file():
                continue
            if kind != "text":
                files.append((kind, file, source))
            else:
                with file.open("rb") as stream:
                    events = ET.iterparse(stream, events=("start", "end"))
                    _, root = next(events)
                    if root.get("language", "").lower() == "simplified chinese":
                        for event, n in events:
                            if event == "end" and n.text:
                                labels[n.tag.lower()] = re.sub(r"‖[^‖]*‖", "", n.text).strip()

    def translated(prefix, name):
        return labels.get(prefix + name.lower(), "") if name else ""

    for kind, file, source in files:
        root = ET.parse(file).getroot()
        if kind == "character":
            a = attrs(root)
            ident = a["speciesname"]
            creatures[ident.lower()] = (a, file, source)
            tags(a.get("group", ""), "生物群组", source)
            tags(a.get("tags", ""), "生物标签", source)
        elif kind == "npcsets":
            for n in root.iter():
                if n.tag.lower() == "npc":
                    na = attrs(n)
                    npc_id = na.get("identifier", "")
                    if npc_id:
                        job = na.get("job", "")
                        job_label = translated("jobname.", job) or job or "NPC"
                        npc_name = translated("charactername.", npc_id) or translated("npcname.", npc_id)
                        add("NpcIdent", npc_id, npc_name, [job_label], source)
                    tags(na.get("tags", ""), "NPC 标签", source, ("KillTag", "NpcTag"))
        elif kind == "missions":
            nodes = entries(root) if root.tag.lower() in ("missions", "override") else [root]
            for n in nodes:
                a = attrs(n)
                ident = a.get("identifier", "")
                if not ident:
                    continue
                children = {c.tag.lower(): c for c in reversed(list(n))}
                text_id = a.get("textidentifier") or ident
                name = translated("missionname.", ident) or translated("missionname.", text_id)
                mtype = a.get("type") or n.tag
                add("CompleteMission", ident, name, [mtype], source, sprite(children.get("icon"), file, mod, game))
        else:
            nodes = entries(root) if root.tag.lower() in ("items", "locationtypes", "factions", "override") else [root]
            for n in nodes:
                a = attrs(n)
                ident = a.get("identifier", n.tag)
                children = {c.tag.lower(): c for c in reversed(list(n))}
                if kind == "factions":
                    if n.tag.lower() == "faction" and a.get("identifier"):
                        name = translated("faction.", ident) or translated("dda.quest.faction.", ident)
                        add("Faction", ident, name, ["战役阵营"], source, sprite(children.get("icon"), file, mod, game))
                elif kind == "locationtypes":
                    name = translated("locationname.", ident) or labels.get(a.get("forcelocationname", "").lower(), "")
                    add("ReachLocation", ident, name, ["地点"], source, sprite(children.get("symbol"), file, mod, game))
                else:
                    icon = (sprite(children.get("inventoryicon"), file, mod, game)
                            or sprite(children.get("sprite"), file, mod, game))
                    item_defs[ident.lower()] = (ident, a, icon, source)

    for ident, a, icon, source in item_defs.values():
        seen = {ident.lower()}
        base = a
        while base.get("variantof", "").lower() in item_defs:
            parent = base["variantof"].lower()
            if parent in seen:
                break
            seen.add(parent)
            _, base, inherited, _ = item_defs[parent]
            a = {**base, **a}
            icon = icon or inherited
        name = (translated("entityname.", a.get("nameidentifier") or ident) or translated("entityname.", ident)
                or translated("entityname.", a.get("fallbacknameidentifier")) or a.get("name", ""))
        cats = [translated("mapentitycategory.", k.strip()) or k.strip() for k in a.get("category", "").split(",") if k.strip()]
        sub = a.get("subcategory")
        if sub:
            cats.append((translated("subcategory.", sub) or sub).split(r"\n")[-1].strip())
        add("DeliverItem", ident, name, list(dict.fromkeys(cats)) or ["其他物品"], source, icon)

    for ident, (a, file, source) in creatures.items():
        icon = creature_icon(file, mod, game)
        parent = creatures.get(a.get("inherit", "").lower())
        if not icon and parent:
            icon = creature_icon(parent[1], mod, game)
            if icon and a.get("texture"):
                tex = asset(a["texture"], file, mod, game)
                icon = (tex, icon[1]) if tex and tex.is_file() else None
        name = translated("character.", a.get("speciestranslationoverride") or ident)
        add("KillTag", a["speciesname"], name, ["生物"], source, icon)
    add("ReachLocation", "*", "任意地点", ["通配符"], "规则")
    add("Faction", "location", translated("dda.quest.faction.", "location") or "当地阵营", ["当地阵营"], "规则")
    images = thumbnails(groups)
    return dict(groups={k: list(v.values()) for k, v in groups.items()}, images=images)
