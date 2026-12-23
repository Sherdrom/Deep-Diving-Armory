"use strict";
const $ = id => document.getElementById(id);
const {quests: originals, packs, items, missions, npcs: initialNpcs, npcFile, npcAssets, files, textures} =
    JSON.parse($("project").textContent);
const storageKey = "dda-quests-v3-" + $("project").dataset.version;
const categories = {main: "主线", chain: "任务链", side: "支线", repeat: "重复委托", bounty: "悬赏"};
const types = {DeliverItem: "交付", KillTag: "击败", ReachLocation: "抵达", CompleteMission: "航道任务", Custom: "事件"};
const langs = ["zh", "en"];
const maxTrust = 100;
const escape = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const xmlText = value => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const key = (q, field) => "dda.quest." + q.id + "." + field;
const npcTextKey = (id, field) => "dda.quest.npc." + id + "." + field;
const charNameKey = ident => "charactername." + ident;
// Draft text and links keep their stable keys when the author renames a quest.
const gameId = q => q.exportId ?? q.id;
const fields = q => [
    ["title", "标题"], ["desc", "委托正文"], ["quote", "引语"], ["location", "地点"],
    ...q.objectives.map(o => ["obj." + o.id, (types[o.type] || o.type) + " · " + o.target + " × " + o.count])
];
const original = new Map(originals.map(q => [q.id, q]));
const originalNpcs = new Map(Object.entries(initialNpcs));
const originalSpawns = new Map(Object.entries(npcAssets?.spawns || {}));
const localTextures = {};
let npcs = {...initialNpcs};
let npcSpawns = {...(npcAssets?.spawns || {})};
let quests = originals;
let currentNpc = Object.keys(npcs)[0] || "";
let quest = quests.find(q => q.npc === currentNpc) || null;
let lang = "zh", mode = "edit";
let drafts = {zh:{}, en:{}, rules:{}, npcs:{}, npcSpawns:{}}, saved = true, draftError = "";
let completed = new Set(), unlocked = new Set(), trust = {}, simDifficulty = 0, simZone = 1;

function npcText(id, field, l = lang) {
    const k = npcTextKey(id, field);
    if (Object.hasOwn(drafts[l], k)) return drafts[l][k];
    if (Object.hasOwn(packs[l].values, k)) return packs[l].values[k];
    const lk = "npc." + id + "." + field;
    if (Object.hasOwn(packs[l].labels, lk)) return packs[l].labels[lk];
    return "";
}
function npcName(id, l = "zh") {
    return npcText(id, "name", l) || (l !== "zh" ? npcText(id, "name", "zh") : "") || id;
}
function npcLabel(id, field, l = lang) {
    const val = npcText(id, field, l);
    if (val) return val;
    if (l !== "zh" && !originalNpcs.has(id) && (field === "name" || field === "role"))
        return npcText(id, field, "zh") || (field === "name" ? id : "");
    return field === "name" ? id : "";
}
function npcEntries() {
    return Object.keys(npcs).map(id => [id, npcName(id, "zh")]);
}
function zoneName(z, l = lang) {
    const label = packs[l].labels["zone." + z] || packs.zh.labels["zone." + z];
    if (label) return label;
    return l === "zh" ? "第 " + z + " 图" : "Zone " + z;
}

function restore() {
    const raw = localStorage.getItem(storageKey);
    if (raw) {
        const data = JSON.parse(raw);
        if (!data.zh || !data.en || !data.rules) throw new Error("草稿结构无效");
        data.npcs = data.npcs || {};
        data.npcSpawns = data.npcSpawns || {};
        drafts = data;
    }
    const npcMap = new Map(originalNpcs);
    for (const [id, n] of Object.entries(drafts.npcs)) {
        if (n) npcMap.set(id, n);
        else npcMap.delete(id);
    }
    npcs = Object.fromEntries(npcMap);
    const spawnMap = new Map(originalSpawns);
    for (const [id, s] of Object.entries(drafts.npcSpawns)) {
        if (s && s.enabled) spawnMap.set(id, s);
        else spawnMap.delete(id);
    }
    npcSpawns = Object.fromEntries(spawnMap);
    const byId = new Map(original);
    for (const q of Object.values(drafts.rules)) byId.set(q.id, q);
    quests = [...byId.values()];
    if (!Object.hasOwn(npcs, currentNpc)) currentNpc = Object.keys(npcs)[0] || "";
    if (quest && byId.has(quest.id) && byId.get(quest.id).npc === currentNpc) quest = byId.get(quest.id);
    else quest = quests.find(q => q.npc === currentNpc) || null;
}
try { restore(); }
catch { saved = false; draftError = "草稿未读取，请在关闭前导出"; }

function persist() {
    try {
        localStorage.setItem(storageKey, JSON.stringify(drafts));
        saved = true;
        draftError = "";
    } catch { saved = false; draftError = "草稿仅在本页，请在关闭前导出"; }
}
const get = (q, f, l = lang) => drafts[l][key(q,f)] ?? packs[l].values[key(q,f)] ?? "";
const questById = id => quests.find(q => q.id === id);
const title = (id, l = lang) => {
    const q = questById(id);
    return q ? (get(q, "title", l) || get(q, "title", "zh") || id) : id;
};
function allQuestFiles() {
    const names = new Set(Object.keys(files));
    for (const q of quests) if (q.file) names.add(q.file);
    return [...names].sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()) || a.localeCompare(b));
}
function changes(l) {
    const entries = {};
    const other = l === "zh" ? "en" : "zh";
    // Quest texts
    for (const q of quests) {
        for (const [f] of fields(q)) {
            const k = key(q, f);
            if (Object.hasOwn(drafts[l], k)) entries[k] = drafts[l][k];
            else if (q.exportId && k in packs[l].spans) entries[k] = packs[l].values[k];
            if (!(k in packs[l].values) && !(k in entries) && Object.hasOwn(drafts[other], k))
                entries[k] = "";
            if (l === "en" && !original.has(q.id) && ["title", "desc"].includes(f) && !get(q,f,l).trim())
                entries[k] = get(q,f,"zh");
        }
        const ids = new Set(q.objectives.map(o => o.id));
        for (const o of original.get(q.id)?.objectives || []) {
            const k = key(q,"obj." + o.id);
            if (!ids.has(o.id) && k in packs[l].spans) entries[k] = null;
        }
    }
    // NPC texts (name, role, faction, location) and charactername for spawned NPCs
    for (const [id, npc] of Object.entries(npcs)) {
        const isNew = !originalNpcs.has(id);
        for (const f of ["name", "role", "faction", "location"]) {
            const k = npcTextKey(id, f);
            if (Object.hasOwn(drafts[l], k)) entries[k] = drafts[l][k];
            const inPack = k in packs[l].values;
            const otherHas = Object.hasOwn(drafts[other], k) || (isNew && (f === "name" || f === "role"));
            if (!inPack && !(k in entries) && otherHas) entries[k] = "";
            if (l === "en" && isNew && (f === "name" || f === "role") && !npcText(id, f, l).trim())
                entries[k] = npcText(id, f, "zh");
        }
        const sp = npcSpawns[id];
        if (sp?.enabled && npc.npcIdentifier) {
            const ck = charNameKey(npc.npcIdentifier);
            if (Object.hasOwn(drafts[l], ck)) entries[ck] = drafts[l][ck];
            else if (!(ck in packs[l].values)) {
                entries[ck] = npcText(id, "name", l) || npcText(id, "name", "zh") || id;
            }
        }
    }
    return entries;
}
function missing(q) {
    const reasons = [];
    const sources = quests.filter(source => source.unlock.includes(q.id));
    if (sources.length && !unlocked.has(q.id)) reasons.push("等待开启：" + sources.map(source => title(source.id)).join(" / "));
    for (const id of q.requires) if (!completed.has(id)) reasons.push("须完成《" + title(id) + "》");
    for (const [npc, min] of Object.entries(q.trust)) {
        if ((trust[npc] || 0) < min) reasons.push(npcName(npc) + "信任 " + (trust[npc] || 0) + " / " + min);
    }
    if ((q.minDifficulty || 0) > 0 && simDifficulty < q.minDifficulty)
        reasons.push("地图难度 " + simDifficulty + " / " + q.minDifficulty);
    if ((q.minZone || 0) > 0 && simZone < q.minZone)
        reasons.push("海域区域 " + zoneName(simZone, "zh") + " / 需" + zoneName(q.minZone, "zh"));
    return reasons;
}
function state(q) {
    if (completed.has(q.id) && !q.repeat) return "已完成";
    return missing(q).length ? "未解锁" : "可接";
}
function saveInput(field, value) {
    const k = key(quest, field);
    try { if (saved) restore(); } catch { saved = false; }
    if (value === (packs[lang].values[k] ?? "")) delete drafts[lang][k];
    else drafts[lang][k] = value;
    persist();
    nav();
    showSave();
}
function draftCount() {
    return langs.reduce((n, l) => n + Object.keys(drafts[l]).length,
        Object.keys(drafts.rules).length + Object.keys(drafts.npcs).length + Object.keys(drafts.npcSpawns).length);
}
function showSave() {
    const count = draftCount();
    const pending = pendingRules || (typeof pendingNpc !== "undefined" && pendingNpc);
    const el = $("save");
    el.textContent = draftError || (pending ? "有待保存的改动" : count ? "已存草稿 · " + count + " 处" : "原稿");
    el.dataset.status = draftError ? "error" : pending ? "pending" : count ? "draft" : "clean";
}
function nav() {
    const visible = quests.filter(q => q.npc === currentNpc);
    $("total").textContent = visible.length + " 篇";
    if (!visible.length) {
        $("quests").innerHTML = '<p class="nav-empty">暂无委托</p>';
        return;
    }
    $("quests").innerHTML = visible.map(q => {
        const edited = hasRuleChanges(q) || fields(q).some(([f]) => langs.some(l => key(q,f) in drafts[l]));
        return '<button data-quest="' + escape(q.id) + '" aria-current="' + (!creatingRule && !editingNpc && q === quest) + '">' +
            escape(title(q.id)) + (mode === "preview" ? '<small class="navstate">' + state(q) + '</small>' :
            edited ? '<span class="dot" aria-label="已修改">●</span>' : '') + '</button>';
    }).join("");
}
function editor() {
    editingRule = creatingRule ? blankQuest() : quest;
    const q = editingRule;
    const html = fields(q).filter(([f]) => !f.startsWith("obj.")).map(([f, labelText]) => {
        const value = escape(get(q, f)), name = escape(labelText), id = escape(f);
        if (f === "title") return '<label class="field titlefield"><span>委托标题</span><input data-field="title" value="' + value + '"' + (creatingRule ? ' required' : '') + '></label>';
        return '<label class="field ' + id + '"><span>' + name + '</span>' +
            '<textarea rows="' + (f === "desc" ? 5 : f === "quote" ? 2 : 1) + '" data-field="' + id + '"' +
            (creatingRule && f === "desc" ? ' required' : '') + '>\n' + value + '</textarea></label>';
    }).join("");
    const other = lang === "zh" ? "en" : "zh";
    const reference = fields(q).filter(([f]) => get(q,f,other)).map(([f,labelText]) =>
        '<p class="field readfield"><b>' + escape(labelText) + '</b><br>' + escape(get(q,f,other)) + '</p>').join("");
    const compare = !creatingRule ? '<details><summary>' + (lang === "zh" ? '查看英文对照' : '查看中文原稿') + '</summary>' + reference + '</details>' : "";
    return '<form id="ruleForm">' + questSetup(q) + html + compare + objectiveSection(q) + onAcceptSection(q) + rewardSection(q) +
        '<div id="ruleActions" class="rule-footer"' + (creatingRule ? '' : ' hidden') + '><p id="ruleError" role="alert" class="warn"></p>' +
        '<button type="button" id="discardRule">' + (creatingRule ? '取消新建' : '放弃待保存的规则') + '</button> ' +
        '<button class="primary" type="submit">' + (creatingRule ? '创建委托' : '保存规则') + '</button></div></form>';
}
function formatItemDetail(i) {
    const parts = [];
    if (i.condition != null && i.condition < 1) parts.push(Math.round(i.condition * 100) + "%");
    if (i.toship) parts.push(i.incrate ? (lang === "zh" ? "回收箱送至货舱" : "cargo crate") : (lang === "zh" ? "送至货舱" : "to cargo"));
    if (i.perplayer) parts.push(lang === "zh" ? "按人数发放" : "per player");
    return escape(itemLabel(i.id)) + " × " + i.count + (parts.length ? ' <span class="badge-note">' + escape(parts.join(" · ")) + '</span>' : "");
}
function missionLabel(id) {
    return (lang === "zh" && targetName("CompleteMission", id)) || missions?.[lang]?.[id] || missions?.zh?.[id] || id;
}
function player() {
    const labels = packs[lang].labels;
    const loc = get(quest, "location") || npcLabel(quest.npc, "location");
    const quote = get(quest, "quote");
    let objectivesHtml;
    if (!quest.objectives.length) {
        objectivesHtml = '<p class="empty-obj">' + escape(labels["ui.no_objectives"] || (lang === "zh" ? "无额外条件，接取后可直接交付" : "No objectives required")) + '</p>';
    } else {
        objectivesHtml = '<ul>' + quest.objectives.map(o => {
            const target = o.type === "DeliverItem" ? itemLabel(o.target)
                : o.type === "CompleteMission" ? missionLabel(o.target) : o.target;
            const fallback = (labels["ui.obj." + o.type.toLowerCase()] || "[target]").replace("[target]", target);
            const dispatchNote = o.type === "CompleteMission"
                ? ' <span class="badge-note">' + escape(labels[o.dispatch === false ? "ui.mission.manual_accept" : "ui.mission.onaccept"] || (o.dispatch === false ? "手动接取" : "自动派发")) + '</span>'
                : "";
            return '<li>' + escape(get(quest, "obj." + o.id) || fallback) + ' × ' + o.count + dispatchNote + '</li>';
        }).join("") + '</ul>';
    }
    const onAcceptHtml = quest.onAccept?.length
        ? '<h2 class="sectiontitle">' + escape(labels["ui.onaccept_tag"] || (lang === "zh" ? "接取发放道具" : "Task Items")) + '</h2><ul>' +
            quest.onAccept.map(i => '<li>' + formatItemDetail(i) + '</li>').join("") + '</ul>'
        : "";
    return '<div class="player"><h1>' + escape(title(quest.id)) + '</h1><small>' + escape(npcLabel(quest.npc, "name")) +
        (loc ? ' · ' + escape(loc) : '') + '</small>' +
        '<p class="bodycopy">' + escape(get(quest,"desc") || (!original.has(quest.id) ? get(quest,"desc","zh") : "")) + '</p>' +
        (quote ? '<blockquote>' + escape(quote) + '</blockquote>' : '') +
        '<h2 class="sectiontitle">' + escape(labels["ui.objectives"]) + '</h2>' + objectivesHtml + onAcceptHtml +
        '<h2 class="sectiontitle">' + escape(labels["ui.rewards"]) + '</h2><p>' + rewards() + '</p></div>';
}
function rewards() {
    const labels = packs[lang].labels;
    const npcFaction = npcs[quest.npc]?.faction || "location";
    const curTrust = Math.min(maxTrust, trust[quest.npc] || 0);
    const trustBonusPct = Math.round(curTrust / maxTrust * 20);
    const marksText = quest.marks
        ? quest.marks.toLocaleString() + ' ' + escape(labels["ui.marks"]) +
            (mode === "preview" && trustBonusPct > 0 ? ' <span class="badge-note">+' + trustBonusPct + '% ' + escape(labels["ui.trust"]) + '</span>' : '')
        : '';
    const repRows = [...(quest.legacyRep ? [{faction:npcFaction, amount:quest.legacyRep, opposing:0}] : []), ...quest.reputation];
    return [marksText,
        quest.gain && escape(labels["ui.trust"]) + ' +' + quest.gain,
        ...repRows.map(r => {
            const fname = labels["faction." + r.faction.toLowerCase()] || (lang === "zh" && targetName("Faction", r.faction)) || r.faction;
            const opp = r.opposing ? "（" + escape(labels["ui.opposing_faction"] || "对立阵营") + " " + (r.opposing > 0 ? "+" : "") + r.opposing + "）" : "";
            return escape(fname) + " " + (r.amount > 0 ? "+" : "") + r.amount + opp;
        }),
        ...quest.items.map(i => formatItemDetail(i)),
        ...quest.unlock.map(id => escape(labels["ui.unlock"]) + ' ' + links([id]))
    ].filter(Boolean).join(' · ') || (lang === "zh" ? "无奖励" : "No rewards");
}
function itemLabel(id) {
    return (lang === "zh" && targetName("DeliverItem", id)) || items[lang]?.[id] || items.zh?.[id] || id;
}
function links(ids) {
    return ids.map(id => '<button class="link" data-quest="' + escape(id) + '">' + escape(title(id)) + '</button>').join('<br>');
}
function sidebar() {
    if (editingNpc) {
        npcSidebar();
        return;
    }
    if (creatingRule) {
        $("context").innerHTML = '<section><h2>新建委托</h2><p>' + escape(npcName(currentNpc)) + '</p><small>Quests/' + escape(editingRule.file) + '</small></section>';
        return;
    }
    if (!quest) {
        const npc = npcs[currentNpc];
        if (!npc) { $("context").innerHTML = ""; return; }
        $("context").innerHTML = '<section><h2>发布者资料</h2>' +
            '<p class="row"><span>ID</span>' + escape(npc.id) + '</p>' +
            '<p class="row"><span>默认阵营</span>' + escape(targetName("Faction", npc.faction) || npc.faction) + '</p>' +
            (npc.npcIdentifier ? '<p class="row"><span>NPC 标识</span>' + escape(npc.npcIdentifier) + '</p>' : '') +
            (npc.tags ? '<p class="row"><span>标签</span>' + escape(npc.tags) + '</p>' : '') +
            '</section>';
        return;
    }
    let html = '';
    if (mode === "preview") {
        const currentState = state(quest);
        const stateCode = currentState === "已完成" ? "done" : currentState === "可接" ? "ready" : "locked";
        const zoneOpts = [1,2,3,4,5].map(z => '<option value="' + z + '"' + (simZone === z ? ' selected' : '') + '>' + escape(zoneName(z, "zh")) + '</option>').join("");
        const needsMapGate = (quest.minDifficulty || 0) > 0 || (quest.minZone || 0) > 0;
        html += '<section><h2>任务链试走</h2><div class="simstate" data-state="' + stateCode + '">' + currentState + '</div>' +
            '<ul>' + missing(quest).map(s => '<li>' + escape(s) + '</li>').join('') + '</ul>' +
            Object.keys(npcs).filter(id => id === quest.npc || id in quest.trust).map(id =>
                '<label class="row"><span>' + escape(npcName(id)) + '信任 (≤100)</span><input data-trust="' + escape(id) +
                '" type="number" min="0" max="' + maxTrust + '" step="1" value="' + (trust[id] || 0) + '"></label>').join('') +
            (needsMapGate ? '<label class="row"><span>当前海域</span><select data-sim-zone>' + zoneOpts + '</select></label>' +
                '<label class="row"><span>地图难度</span><input data-sim-diff type="number" min="0" max="100" step="1" value="' + simDifficulty + '"></label>' : '') +
            '<div class="sim-actions"><button id="finish" class="primary"' + (state(quest) === "可接" ? '' : ' disabled') + '>模拟完成</button>' +
            '<button id="reset">重新试走</button></div></section>';
    }
    const req = quest.requires.length ? links(quest.requires) : "";
    const gates = Object.entries(quest.trust).map(([npc, n]) => escape(npcName(npc)) + '信任 ≥ ' + n).join('<br>');
    const mapGates = [
        (quest.minZone || 0) > 0 ? '区域 ≥ ' + escape(zoneName(quest.minZone, "zh")) : '',
        (quest.minDifficulty || 0) > 0 ? '地图难度 ≥ ' + quest.minDifficulty : ''
    ].filter(Boolean).join('<br>');
    const onAcceptList = quest.onAccept?.length
        ? '<section><h2>接取发放道具</h2><p>' + quest.onAccept.map(i => formatItemDetail(i)).join('<br>') + '</p></section>'
        : '';
    html += '<section><h2>任务前置</h2><p>' + ([req, gates, mapGates, inbound(quest)].filter(Boolean).join('<br>') || '初始可接') + '</p></section>' +
        '<section><h2>任务属性</h2><p class="row"><span>文件</span>Quests/' + escape(quest.file) + '</p>' +
        '<p class="row"><span>交付方式</span>' + (quest.remote ? '允许远程' : '当面交付') +
        '</p><p class="row"><span>可重复</span>' + (quest.repeat ? '是' : '否') + '</p>' +
        '</section>' + onAcceptList +
        '<section><h2>委托奖励</h2><p>' + rewards() + '</p></section>';
    $("context").innerHTML = html;
}
function inbound(q) {
    const sources = quests.filter(other => other.unlock.includes(q.id));
    return sources.length ? "由以下任一委托开启<br>" + links(sources.map(s => s.id)) : "";
}
function drawPortrait(canvas, npc) {
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const src = textures[npc?.texture] || localTextures[npc?.texture];
    if (!src) return;
    const img = new Image();
    img.onload = () => {
        const parts = npc.sourcerect ? npc.sourcerect.split(",").map(Number) : [];
        const [x, y, w, h] = parts.length === 4 && parts.every(Number.isFinite) && parts[2] > 0 && parts[3] > 0
            ? parts : [0, 0, img.width, img.height];
        const scale = Math.min(canvas.width / w, canvas.height / h);
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, x, y, w, h, (canvas.width - w * scale) / 2, (canvas.height - h * scale) / 2, w * scale, h * scale);
    };
    img.src = src.startsWith("data:") ? src : "data:image/png;base64," + src;
}
let shownPortraitKey = "";
function publisher() {
    $("publisher").innerHTML = npcEntries().map(([id, name]) =>
        '<option value="' + escape(id) + '">' + escape(name) + '</option>').join("");
    $("publisher").value = currentNpc;
    const npc = npcs[currentNpc];
    $("role").textContent = npc ? npcLabel(currentNpc, "role") : "";
    document.documentElement.style.setProperty("--npc-accent", npc?.color || "#C2661A");
    $("editNpc").setAttribute("aria-pressed", editingNpc && !creatingNpc);
    $("newNpc").setAttribute("aria-pressed", editingNpc && creatingNpc);
    const keyNow = npc ? [npc.id, npc.texture, npc.sourcerect, Boolean(localTextures[npc.texture])].join("|") : "";
    if (shownPortraitKey === keyNow) return;
    shownPortraitKey = keyNow;
    drawPortrait($("portrait"), npc);
}
$("publisher").onchange = e => {
    const id = e.target.value;
    if (!flushActiveForms()) { e.target.value = currentNpc; return; }
    editingNpc = false;
    creatingNpc = false;
    creatingRule = false;
    currentNpc = id;
    quest = quests.find(q => q.npc === id) || null;
    render();
};
function flushActiveForms() {
    if (editingNpc) return flushNpc();
    return flushRules();
}
function render() {
    publisher();
    nav();
    showSave();
    $("edit").setAttribute("aria-pressed", !editingNpc && mode === "edit");
    $("preview").setAttribute("aria-pressed", !editingNpc && mode === "preview");
    if (editingNpc) {
        $("paper").innerHTML = '<div class="meta"><span class="tag">' + (creatingNpc ? "添加 NPC" : "编辑发布者") +
            '</span><span>' + escape(creatingNpc ? "新任务发布者" : npcLabel(currentNpc, "name")) + '</span></div>' + npcEditor();
        bindNpcPreview();
    } else if (!creatingRule && !quest) {
        $("paper").innerHTML = '<div class="meta"><span class="tag">发布者</span><span>' + escape(npcLabel(currentNpc, "name")) + '</span></div>' +
            '<div class="empty-state"><h2>' + escape(npcLabel(currentNpc, "name")) + ' 暂无委托</h2>' +
            '<p>这位发布者还没有编写任何委托。点击下方按钮立刻为他创建第一份委托。</p>' +
            '<button type="button" class="primary" id="emptyNewQuest">＋ 新建委托</button></div>';
    } else {
        const tag = creatingRule ? "新建委托" : (categories[quest.category] || quest.category);
        $("paper").innerHTML = '<div class="meta"><span class="tag">' + escape(tag) +
            '</span><span>' + escape(npcLabel(currentNpc, "name")) + '</span></div>' + (mode === "edit" ? editor() : player());
    }
    sidebar();
}
$("paper").addEventListener("input", e => {
    const input = e.target;
    if (!input.closest("#ruleForm") || input.closest(".target-picker")) return;
    const row = input.closest('.rule-row');
    const objectiveId = row?.querySelector("input[data-saved-id]");
    if (input === objectiveId)
        row.querySelector("textarea").dataset.field = "obj." + input.value.trim();
    if (!creatingRule && input.dataset.field && (!row || objectiveId?.dataset.savedId)) {
        saveInput(row ? "obj." + objectiveId.dataset.savedId : input.dataset.field, input.value);
        return;
    }
    markPending();
    if (!creatingRule) flushRules(false);
});
document.addEventListener("click", e => {
    if (e.target.id === "emptyNewQuest") { $("newQuest").click(); return; }
    const link = e.target.closest("button[data-quest]");
    if (link) {
        if (!flushActiveForms()) return;
        editingNpc = false;
        creatingNpc = false;
        creatingRule = false;
        quest = questById(link.dataset.quest);
        if (quest) currentNpc = quest.npc;
        render();
        if (window.scrollY > 120) $("paper").scrollIntoView();
    }
});
$("edit").onclick = () => {
    if (editingNpc) { if (!flushNpc()) return; editingNpc = false; creatingNpc = false; }
    mode = "edit";
    render();
};
$("preview").onclick = () => {
    if (!flushActiveForms()) return;
    editingNpc = false;
    creatingNpc = false;
    mode = "preview";
    render();
};
$("language").onchange = e => {
    const requested = e.target.value;
    if (!flushActiveForms()) { e.target.value = lang; return; }
    lang = requested; e.target.value = lang; render();
};
$("context").onclick = e => {
    if (e.target.id === "finish" && quest && state(quest) === "可接") {
        completed.add(quest.id);
        quest.unlock.forEach(id => unlocked.add(id));
        trust[quest.npc] = Math.min(maxTrust, (trust[quest.npc] || 0) + quest.gain);
        render();
    }
    if (e.target.id === "reset") {
        completed.clear(); unlocked.clear(); trust = {}; simDifficulty = 0; simZone = 1; render();
    }
};
$("context").onchange = e => {
    if (e.target.dataset.trust) {
        const value = e.target.valueAsNumber;
        if (Number.isSafeInteger(value) && e.target.validity.valid) trust[e.target.dataset.trust] = Math.min(maxTrust, value);
        render();
    } else if (e.target.hasAttribute("data-sim-zone")) {
        simZone = Number(e.target.value) || 1;
        render();
    } else if (e.target.hasAttribute("data-sim-diff")) {
        const value = e.target.valueAsNumber;
        if (Number.isSafeInteger(value) && e.target.validity.valid) simDifficulty = value;
        render();
    }
};

function exportFile(l) {
    const p = packs[l], edits = changes(l), patches = [], inserts = new Map();
    const bytes = decode(p);
    for (const [k, value] of Object.entries(edits)) {
        if (value === null) {
            const [start, end] = p.spans[k];
            let from = start - k.length - 2, to = end + k.length + 3;
            while (from && bytes[from - 1] === 32) from--;
            if (bytes[to] === 13) to++;
            if (bytes[to] === 10) to++;
            patches.push([from, to, ""]);
            continue;
        }
        const q = k.startsWith("dda.quest.") && !k.startsWith("dda.quest.npc.")
            ? quests.find(row => fields(row).some(([f]) => key(row, f) === k))
            : null;
        const outputKey = q ? "dda.quest." + gameId(q) + k.slice(("dda.quest." + q.id).length) : k;
        const text = xmlText(value).replaceAll("\n", p.newline);
        if (k in p.spans) {
            const [start, end] = p.spans[k];
            if (outputKey !== k) {
                patches.push([start - k.length - 1, start - 1, outputKey], [end + 2, end + 2 + k.length, outputKey]);
            }
            if (value !== p.values[k]) patches.push([start, end, text]);
        } else {
            const anchor = q ? key(q, "desc") : "";
            const existing = anchor ? p.spans[anchor] : null;
            const at = existing ? existing[1] + anchor.length + 3 : p.insert;
            const line = "  <" + outputKey + ">" + text + "</" + outputKey + ">";
            inserts.set(at, (inserts.get(at) || "") + (existing ? p.newline + line : line + p.newline));
        }
    }
    for (const [at, text] of inserts) patches.push([at, at, text]);
    return patchedFile(bytes, patches);
}
const decode = file => Uint8Array.from(atob(file.xml), c => c.charCodeAt(0));
function patchedFile(bytes, patches) {
    const parts = [];
    let last = 0;
    for (const [start, end, text] of patches.sort((a, b) => a[0] - b[0])) {
        parts.push(bytes.subarray(last, start), text);
        last = end;
    }
    parts.push(bytes.subarray(last));
    return new Blob(parts, {type:"application/xml;charset=utf-8"});
}
function problems() {
    const errors = [];
    for (const l of langs) {
        for (const [id, npc] of Object.entries(npcs)) {
            const nameVal = npcText(id, "name", l) || (l === "en" && !originalNpcs.has(id) ? npcText(id, "name", "zh") : "");
            const roleVal = npcText(id, "role", l) || (l === "en" && !originalNpcs.has(id) ? npcText(id, "role", "zh") : "");
            if (!nameVal.trim()) errors.push(packs[l].name + " · 发布者 " + id + " 的名称为空");
            if (!roleVal.trim()) errors.push(packs[l].name + " · 发布者 " + id + " 的头衔为空");
            for (const f of ["name", "role", "faction", "location"]) {
                const t = npcText(id, f, l);
                if (invalidXml.test(t)) errors.push(packs[l].name + " · 发布者 " + id + " 的 " + f + " 含 XML 禁用字符");
            }
            if (!npc.npcIdentifier && !npc.tags) errors.push("npcs.xml · 发布者 " + id + " 缺少 npcIdentifier 或 tags");
        }
        for (const q of quests) {
            for (const [f, labelText] of fields(q)) {
                const text = get(q, f, l) || (l === "en" && !original.has(q.id) ? get(q, f, "zh") : "");
                if ((f === "title" || f === "desc") && !text.trim())
                    errors.push(packs[l].name + " · " + gameId(q) + " 的" + labelText + "为空");
                if (invalidXml.test(text))
                    errors.push(packs[l].name + " · " + gameId(q) + " 的" + labelText + "含 XML 禁用字符");
            }
        }
    }
    return errors;
}
function downloadButton(id, path, errors) {
    return '<button class="download primary" data-download="' + escape(id) + '"' + (errors.length ? ' disabled' : '') + '>下载 ' + escape(path) + '</button>';
}
function exportDialog() {
    const errors = problems();
    let html = errors.map(s => '<p class="warn">' + escape(s) + '</p>').join("");
    if (hasNpcFileChanges()) {
        const rows = Object.keys(npcs).filter(id => hasNpcChange(id))
            .map(id => '<li>' + (originalNpcs.has(id) ? "修改" : "新增") + ' · ' + escape(npcName(id, "zh")) + ' (' + escape(id) + ')</li>').join("");
        html += downloadButton("npcs.xml", "Quests/npcs.xml", errors) + '<ul>' + rows + '</ul>';
    }
    if (hasSpawnNpcChanges()) {
        const rows = Object.keys(npcSpawns).filter(id => hasSpawnChange(id))
            .map(id => '<li>' + (originalSpawns.has(id) ? "更新" : "新增") + ' · ' + escape(npcs[id]?.npcIdentifier || id) + '</li>').join("");
        html += downloadButton("QuestNpcs.xml", "NPC/QuestNpcs.xml", errors) + '<ul>' + rows + '</ul>';
    }
    if (hasSpawnEventChanges()) {
        const rows = Object.keys(npcSpawns).filter(id => hasSpawnChange(id))
            .map(id => '<li>' + (originalSpawns.has(id) ? "更新" : "新增") + ' · ' + escape(npcSpawns[id].eventId) + '</li>').join("");
        html += downloadButton("quest_npcs_event.xml", "Missions/quest_npcs_event.xml", errors) + '<ul>' + rows + '</ul>';
    }
    for (const fileName of allQuestFiles()) {
        const changed = quests.filter(q => q.file === fileName && hasRuleChanges(q));
        if (!changed.length) continue;
        const rows = changed.map(q => '<li>' + (original.has(q.id) ? "修改" : "新建") + ' · ' + escape(title(q.id,"zh")) + '</li>').join("");
        html += downloadButton("quest:" + fileName, "Quests/" + fileName + (Object.hasOwn(files, fileName) ? "" : "（新文件）"), errors) + '<ul>' + rows + '</ul>';
    }
    for (const l of langs) {
        const edits = changes(l);
        if (!Object.keys(edits).length) continue;
        const itemsHtml = [];
        for (const [id, npc] of Object.entries(npcs)) {
            const labels = [];
            for (const [f, cap] of [["name","名称"],["role","头衔"],["faction","组织"],["location","地点"]]) {
                const k = npcTextKey(id, f);
                if (k in edits) labels.push(cap + (!(k in packs[l].values) && !npcText(id, f, l) ? (edits[k] ? '（暂用中文）' : '（待翻译）') : ''));
            }
            if (npc.npcIdentifier && charNameKey(npc.npcIdentifier) in edits) labels.push("角色名");
            if (labels.length) itemsHtml.push('<li>发布者 · ' + escape(npcName(id, "zh")) + ' · ' + labels.join('、') + '</li>');
        }
        for (const q of quests) {
            const labels = fields(q).filter(([f]) => key(q,f) in edits).map(([f,labelText]) =>
                escape(labelText) + (!(key(q,f) in packs[l].values) && !get(q,f,l) ? (edits[key(q,f)] ? '（暂用另一语言原稿）' : '（待翻译）') : ''));
            for (const o of original.get(q.id)?.objectives || []) {
                if (edits[key(q,"obj." + o.id)] === null) labels.push("移除目标文案 " + escape(o.id));
            }
            if (labels.length) itemsHtml.push('<li>' + escape(title(q.id,"zh")) + ' · ' + labels.join('、') + '</li>');
        }
        html += downloadButton(l, "text/" + packs[l].name, errors) + '<ul>' + itemsHtml.join("") + '</ul>';
    }
    $("summary").innerHTML = html ? '<p>请下载下列全部文件，按所示目录一并合入。文件基于生成工作台时的原稿。</p>' + html : '<p>稿件与原稿相同，暂无改动可导出。</p>';
    $("delivery").showModal();
}
$("export").onclick = () => { if (flushActiveForms()) exportDialog(); };
$("close").onclick = () => $("delivery").close();
$("summary").onclick = e => {
    const id = e.target.dataset.download;
    if (!id || problems().length) return;
    let blob = null, filename = id;
    if (langs.includes(id)) { blob = exportFile(id); filename = packs[id].name; }
    else if (id === "npcs.xml") { blob = exportNpcsFile(); filename = "npcs.xml"; }
    else if (id === "QuestNpcs.xml") { blob = exportQuestNpcsFile(); filename = "QuestNpcs.xml"; }
    else if (id === "quest_npcs_event.xml") { blob = exportQuestEventsFile(); filename = "quest_npcs_event.xml"; }
    else if (id.startsWith("quest:")) {
        filename = id.slice(6);
        blob = exportRules(files[filename] || {name: filename, isNew: true, newline: "\r\n"});
    }
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
};
window.addEventListener("storage", e => {
    if (e.key === storageKey) {
        try { restore(); } catch { return; }
        if (creatingRule || pendingRules || editingNpc) return;
        render();
        if ($("delivery").open) { $("delivery").close(); exportDialog(); }
    }
});
