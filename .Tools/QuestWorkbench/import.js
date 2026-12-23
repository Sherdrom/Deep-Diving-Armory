// Import previously exported XML files back into local drafts so writers can resume offline.
function normalizeXmlName(name) {
    return name.replace(/\s*\(\d+\)(?=\.xml$)/i, "");
}
function xmlBool(val, fallback = false) {
    if (val == null || val === "") return fallback;
    return /^(1|true)$/i.test(val.trim());
}
function parseItemNode(el) {
    const id = (el.getAttribute("id") || "").trim();
    const count = Number.parseInt(el.getAttribute("count") || "1", 10);
    const condRaw = el.getAttribute("condition");
    const cond = condRaw == null || condRaw === "" ? 1 : Number.parseFloat(condRaw);
    if (!id || !Number.isInteger(count) || count < 1 || count > 255)
        throw new Error("无效物品节点：" + (id || "(空 ID)"));
    if (!Number.isFinite(cond) || cond <= 0 || cond > 1)
        throw new Error("物品 " + id + " 耐久超出 (0, 1] 范围");
    return {
        id, count,
        condition: Math.abs(cond - 1) < 1e-6 ? 1 : Math.round(cond * 10000) / 10000,
        toship: xmlBool(el.getAttribute("toship"), false),
        incrate: xmlBool(el.getAttribute("incrate"), false),
        perplayer: xmlBool(el.getAttribute("perplayer"), false)
    };
}
function parseQuestNode(node, fileName, npcMap) {
    const id = (node.getAttribute("id") || "").trim();
    const npc = (node.getAttribute("npc") || "").trim();
    const category = (node.getAttribute("category") || "").trim();
    if (!id || !npc || !category) throw new Error("Quest 缺少 id、npc 或 category");
    if (!Object.hasOwn(categories, category)) throw new Error("委托 " + id + " 分类无效：" + category);
    if (!npcMap.has(npc)) return {missingNpc: npc, id};
    const pre = node.querySelector(":scope > Prerequisites");
    const requires = pre ? [...pre.querySelectorAll(":scope > RequireQuest")].map(e => (e.getAttribute("id") || "").trim()).filter(Boolean) : [];
    const trustMap = {};
    if (pre) {
        for (const r of pre.querySelectorAll(":scope > RequireTrust")) {
            const who = (r.getAttribute("npc") || npc).trim();
            const cnt = Number.parseInt(r.getAttribute("count") || "0", 10);
            if (!who || !Number.isInteger(cnt) || cnt < 1) throw new Error("委托 " + id + " 的 RequireTrust 无效");
            trustMap[who] = Math.max(trustMap[who] || 0, cnt);
        }
    }
    const diffEl = pre?.querySelector(":scope > RequireDifficulty");
    const zoneEl = pre?.querySelector(":scope > RequireZone");
    const minDifficulty = diffEl ? Number.parseInt(diffEl.getAttribute("min") || "0", 10) : 0;
    const minZone = zoneEl ? Number.parseInt(zoneEl.getAttribute("min") || "0", 10) : 0;
    const onAccept = [...node.querySelectorAll(":scope > OnAccept > Item")].map(parseItemNode);
    const objGroup = node.querySelector(":scope > Objectives");
    const objectives = objGroup ? [...objGroup.children].map(o => {
        const rawType = (o.getAttribute("type") || o.tagName).trim();
        const canonical = {
            deliveritem: "DeliverItem", killtag: "KillTag", reachlocation: "ReachLocation",
            custom: "Custom", completemission: "CompleteMission"
        }[rawType.toLowerCase()];
        if (!canonical) throw new Error("委托 " + id + " 包含未知目标类型：" + rawType);
        const oid = (o.getAttribute("id") || "").trim();
        const target = (o.getAttribute("target") || "").trim();
        const count = Number.parseInt(o.getAttribute("count") || "1", 10);
        if (!oid || !target || !Number.isInteger(count) || count < 1 || count > 65535)
            throw new Error("委托 " + id + " 的目标 " + (oid || "(空)") + " 无效");
        const entry = {id: oid, type: canonical, target, count};
        if (canonical === "CompleteMission") entry.dispatch = xmlBool(o.getAttribute("dispatch"), true);
        return entry;
    }) : [];
    const reward = node.querySelector(":scope > Rewards");
    const defFaction = npcMap.get(npc).faction;
    const reputation = reward ? [...reward.querySelectorAll(":scope > Reputation")].map(r => {
        const faction = (r.getAttribute("faction") || defFaction).trim();
        const amount = Number.parseInt(r.getAttribute("amount") || "0", 10);
        const oppRaw = r.getAttribute("amountforopposingfaction");
        const opposing = oppRaw == null || oppRaw === "" ? 0 : Number.parseInt(oppRaw, 10);
        if (!faction || !Number.isInteger(amount) || amount === 0 || amount < -100 || amount > 100)
            throw new Error("委托 " + id + " 声望奖励无效");
        if (!Number.isInteger(opposing) || opposing < -100 || opposing > 100)
            throw new Error("委托 " + id + " 对立阵营声望无效");
        return {faction, amount, opposing};
    }) : [];
    const rewardItems = reward ? [...reward.querySelectorAll(":scope > Item")].map(parseItemNode) : [];
    const unlock = reward ? (reward.getAttribute("unlock") || "").split(",").map(s => s.trim()).filter(Boolean) : [];
    const targetFile = original.has(id)
        ? original.get(id).file
        : (/^quests(?:_.+)?\.xml$/i.test(fileName) ? fileName : defaultQuestFile(npc));
    return {
        quest: {
            id, npc, file: targetFile, category,
            repeat: xmlBool(node.getAttribute("repeatable"), false),
            remote: xmlBool(node.getAttribute("allowRemoteTurnIn"), false),
            requires, trust: trustMap,
            minDifficulty: Number.isInteger(minDifficulty) && minDifficulty > 0 ? minDifficulty : 0,
            minZone: Number.isInteger(minZone) && minZone > 0 ? minZone : 0,
            onAccept, objectives,
            marks: reward ? (Number.parseInt(reward.getAttribute("marks") || "0", 10) || 0) : 0,
            gain: reward ? (Number.parseInt(reward.getAttribute("trust") || "0", 10) || 0) : 0,
            legacyRep: reward ? (Number.parseInt(reward.getAttribute("reputation") || "0", 10) || 0) : 0,
            reputation, items: rewardItems, unlock
        }
    };
}

async function importXmlFiles(fileList) {
    if (!fileList?.length) return;
    if (!flushActiveForms()) return;
    if (saved) {
        try { restore(); } catch {}
    }
    const parsed = {npcs: [], npcSets: [], events: [], quests: [], texts: []};
    const warnings = [];
    for (const file of fileList) {
        const raw = await file.text();
        const doc = new DOMParser().parseFromString(raw, "application/xml");
        if (doc.querySelector("parsererror")) {
            warnings.push(file.name + "：XML 语法错误，已跳过。");
            continue;
        }
        const root = doc.documentElement;
        const tag = root.tagName.toLowerCase();
        const cleanName = normalizeXmlName(file.name);
        if (tag === "npcs") parsed.npcs.push({name: cleanName, root});
        else if (tag === "npcsets") parsed.npcSets.push({name: cleanName, root});
        else if (tag === "randomevents") parsed.events.push({name: cleanName, root});
        else if (tag === "quests") parsed.quests.push({name: cleanName, root});
        else if (tag === "infotexts") parsed.texts.push({name: cleanName, root});
        else warnings.push(file.name + "：无法识别的根节点 <" + root.tagName + ">，已跳过。");
    }

    const nextNpcs = new Map(Object.entries(npcs));
    const nextSpawns = new Map(Object.entries(npcSpawns));
    const nextQuests = new Map(quests.map(q => [q.id, q]));
    const stats = {npcAdded: 0, npcUpdated: 0, spawnUpdated: 0, questAdded: 0, questUpdated: 0, zh: 0, en: 0};
    let focusNpc = "", focusQuest = "";

    // 1. Npcs
    for (const {name, root} of parsed.npcs) {
        for (const node of root.querySelectorAll(":scope > Npc")) {
            const id = (node.getAttribute("id") || "").trim();
            const npcIdentifier = (node.getAttribute("npcIdentifier") || "").trim();
            const tags = (node.getAttribute("tags") || "").trim();
            const faction = (node.getAttribute("faction") || "").trim();
            if (!id || !faction || (!npcIdentifier && !tags)) {
                warnings.push(name + "：跳过无效发布者 " + (id || "(空 ID)"));
                continue;
            }
            const npcObj = {
                id, npcIdentifier, tags,
                texture: (node.getAttribute("texture") || "").trim(),
                sourcerect: (node.getAttribute("sourcerect") || "").trim(),
                color: (node.getAttribute("color") || "").trim(),
                faction
            };
            const existed = nextNpcs.has(id);
            const changed = !same(nextNpcs.get(id), npcObj);
            nextNpcs.set(id, npcObj);
            if (!existed) { stats.npcAdded++; if (!focusNpc) focusNpc = id; }
            else if (changed) stats.npcUpdated++;
        }
    }

    // 2. QuestNpcs.xml & quest_npcs_event.xml (optional spawn configs)
    const npcDefByIdent = new Map();
    for (const {root} of parsed.npcSets) {
        for (const node of root.querySelectorAll("npcset > npc")) {
            const ident = (node.getAttribute("identifier") || "").trim();
            if (!ident) continue;
            const charNode = node.querySelector(":scope > Character");
            const gear = [...node.querySelectorAll(":scope > ItemSet > Item")]
                .map(i => (i.getAttribute("identifier") || "").trim())
                .filter(id => id && !["idcard", "headset", "divingmask"].includes(id.toLowerCase()));
            npcDefByIdent.set(ident, {
                job: (node.getAttribute("job") || "securityofficer").trim(),
                healthmultiplier: Number.parseFloat(node.getAttribute("healthmultiplier") || "5") || 5,
                gender: (charNode?.getAttribute("gender") || "").trim(),
                gear
            });
        }
    }
    const eventDefByIdent = new Map();
    for (const {root} of parsed.events) {
        const evById = new Map();
        for (const ev of root.querySelectorAll("EventPrefabs > ScriptedEvent")) {
            const evId = (ev.getAttribute("identifier") || "").trim();
            const spawn = ev.querySelector(":scope > SpawnAction");
            if (!evId || !spawn) continue;
            evById.set(evId, {
                eventId: evId,
                npcIdentifier: (spawn.getAttribute("npcidentifier") || "").trim(),
                targetmoduletags: (spawn.getAttribute("targetmoduletags") || "").trim(),
                godMode: [...ev.querySelectorAll(":scope > GodModeAction")].some(g => xmlBool(g.getAttribute("enabled"), true))
            });
        }
        for (const es of root.querySelectorAll(":scope > EventSet")) {
            const setId = (es.getAttribute("identifier") || "").trim();
            const ref = es.querySelector(":scope > ScriptedEvent");
            const evInfo = ref ? evById.get((ref.getAttribute("identifier") || "").trim()) : null;
            if (!evInfo || !evInfo.npcIdentifier) continue;
            eventDefByIdent.set(evInfo.npcIdentifier, {
                ...evInfo,
                setId,
                locationtype: (es.getAttribute("locationtype") || "").trim(),
                eventFaction: (es.getAttribute("faction") || "").trim()
            });
        }
    }
    if (npcDefByIdent.size || eventDefByIdent.size) {
        for (const [id, npc] of nextNpcs) {
            const ident = npc.npcIdentifier;
            if (!ident || (!npcDefByIdent.has(ident) && !eventDefByIdent.has(ident))) continue;
            const base = nextSpawns.get(id) || defaultSpawnConfig(id, ident);
            const nd = npcDefByIdent.get(ident) || {};
            const ed = eventDefByIdent.get(ident) || {};
            const merged = {
                ...base, ...nd, ...ed,
                enabled: true,
                npcIdentifier: ident,
                eventId: ed.eventId || base.eventId || ("dda_quest_event_" + id),
                setId: ed.setId || base.setId || ("dda_quest_set_" + id)
            };
            if (!same(nextSpawns.get(id), merged)) {
                nextSpawns.set(id, merged);
                stats.spawnUpdated++;
            }
        }
    }

    // 3. Quests
    const importedQuests = [];
    for (const {name, root} of parsed.quests) {
        for (const node of root.querySelectorAll(":scope > Quest")) {
            try {
                const res = parseQuestNode(node, name, nextNpcs);
                if (res.missingNpc) {
                    warnings.push(name + "：跳过委托 " + res.id + "（缺少发布者 " + res.missingNpc + "，请连同 npcs.xml 一起导入）。");
                    continue;
                }
                importedQuests.push({name, quest: res.quest});
            } catch (err) {
                warnings.push(name + "：" + err.message);
            }
        }
    }
    const candidateIds = new Set([...nextQuests.keys(), ...importedQuests.map(x => x.quest.id)]);
    for (const {name, quest: q} of importedQuests) {
        const badRef = [...q.requires, ...q.unlock].find(ref => ref === q.id || !candidateIds.has(ref));
        if (badRef) {
            warnings.push(name + "：跳过委托 " + q.id + "（引用了不存在或自身的委托 " + badRef + "）。");
            continue;
        }
        const badTrust = Object.keys(q.trust).find(who => !nextNpcs.has(who));
        if (badTrust) {
            warnings.push(name + "：跳过委托 " + q.id + "（信任门槛引用了不存在的发布者 " + badTrust + "）。");
            continue;
        }
        const existed = nextQuests.has(q.id);
        const changed = !same(nextQuests.get(q.id), q);
        nextQuests.set(q.id, q);
        if (!existed) { stats.questAdded++; if (!focusQuest) focusQuest = q.id; }
        else if (changed) { stats.questUpdated++; if (!focusQuest) focusQuest = q.id; }
    }

    // Commit NPCs, Spawns, Quests into drafts
    for (const [id, npc] of nextNpcs) {
        if (same(originalNpcs.get(id), npc)) delete drafts.npcs[id];
        else drafts.npcs[id] = npc;
    }
    for (const [id, sp] of nextSpawns) {
        if (same(originalSpawns.get(id), sp)) delete drafts.npcSpawns[id];
        else drafts.npcSpawns[id] = sp;
    }
    for (const [id, q] of nextQuests) {
        if (same(original.get(id), q)) delete drafts.rules[id];
        else drafts.rules[id] = q;
    }

    // 4. Localization packs (ChineseQuests.xml / EnglishQuests.xml)
    const validTextKeys = new Set();
    for (const [id, npc] of nextNpcs) {
        for (const f of ["name", "role", "faction", "location"]) validTextKeys.add(npcTextKey(id, f));
        if (npc.npcIdentifier) validTextKeys.add(charNameKey(npc.npcIdentifier));
    }
    for (const q of nextQuests.values()) {
        for (const [f] of fields(q)) validTextKeys.add(key(q, f));
    }
    for (const {name, root} of parsed.texts) {
        const langAttr = (root.getAttribute("language") || "").toLowerCase();
        const l = langAttr.includes("chinese") || /chinese/i.test(name) ? "zh"
            : langAttr.includes("english") || /english/i.test(name) ? "en" : "";
        if (!l) {
            warnings.push(name + "：无法判断语言（请保留 language 属性或文件名中的 Chinese / English）。");
            continue;
        }
        for (const node of root.children) {
            const k = node.tagName;
            if (!validTextKeys.has(k)) continue;
            const value = node.textContent || "";
            const current = drafts[l][k] ?? packs[l].values[k] ?? "";
            if (value === (packs[l].values[k] ?? "")) {
                if (Object.hasOwn(drafts[l], k)) { delete drafts[l][k]; stats[l]++; }
            } else if (value !== current) {
                drafts[l][k] = value;
                stats[l]++;
            }
        }
    }

    completed.clear(); unlocked.clear(); trust = {};
    persist();
    restore();
    editingNpc = false; creatingNpc = false; pendingNpc = false;
    creatingRule = false; pendingRules = false;
    if (focusNpc && Object.hasOwn(npcs, focusNpc)) {
        currentNpc = focusNpc;
        quest = (focusQuest && questById(focusQuest)?.npc === focusNpc)
            ? questById(focusQuest) : (quests.find(q => q.npc === focusNpc) || null);
    } else if (focusQuest && questById(focusQuest)) {
        quest = questById(focusQuest);
        currentNpc = quest.npc;
    }
    shownPortraitKey = "";
    render();

    const summary = [];
    if (stats.npcAdded) summary.push("新增发布者 " + stats.npcAdded + " 位");
    if (stats.npcUpdated) summary.push("更新发布者 " + stats.npcUpdated + " 位");
    if (stats.spawnUpdated) summary.push("导入前哨刷新配置 " + stats.spawnUpdated + " 项");
    if (stats.questAdded) summary.push("新增委托 " + stats.questAdded + " 篇");
    if (stats.questUpdated) summary.push("更新委托 " + stats.questUpdated + " 篇");
    if (stats.zh) summary.push("更新中文文案 " + stats.zh + " 条");
    if (stats.en) summary.push("更新英文文案 " + stats.en + " 条");
    let html = summary.length
        ? '<p>已成功导入到当前工作台草稿，可继续编辑、预览或再次导出：</p><ul>' +
            summary.map(s => '<li>' + escape(s) + '</li>').join("") + '</ul>'
        : '<p>所选 XML 与当前稿件相比没有新增或变更项。</p>';
    if (warnings.length) {
        html += '<p class="warn">以下条目需注意：</p><ul>' +
            warnings.map(w => '<li class="warn">' + escape(w) + '</li>').join("") + '</ul>';
    }
    $("importSummary").innerHTML = html;
    $("importDialog").showModal();
}

$("importXml").onclick = () => {
    if (!flushActiveForms()) return;
    $("importInput").value = "";
    $("importInput").click();
};
$("importInput").onchange = e => {
    importXmlFiles([...(e.target.files || [])]).catch(err => {
        $("importSummary").innerHTML = '<p class="warn">导入失败：' + escape(err.message) + '</p>';
        $("importDialog").showModal();
    });
};
$("importClose").onclick = () => $("importDialog").close();
