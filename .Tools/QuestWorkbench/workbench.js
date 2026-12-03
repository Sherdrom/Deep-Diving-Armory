"use strict";
const $ = id => document.getElementById(id);
const {quests: originals, packs, items, npcs, files, textures} = JSON.parse($("project").textContent);
const storageKey = "dda-quests-v2-" + $("project").dataset.version;
const categories = {main: "主线", chain: "任务链", repeat: "重复委托", bounty: "悬赏"};
const types = {DeliverItem: "交付", KillTag: "击败", ReachLocation: "抵达", Custom: "事件"};
const people = Object.fromEntries(Object.keys(npcs).map(id => [id, packs.zh.labels["npc." + id + ".name"] || id]));
function npcLabel(id, field) { return packs[lang].labels["npc." + id + "." + field] || id; }
const langs = ["zh", "en"];
const escape = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const xmlText = value => value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const key = (q, field) => "dda.quest." + q.id + "." + field;
// Draft text and links keep their stable keys when the author renames a quest.
const gameId = q => q.exportId ?? q.id;
const fields = q => [
    ["title", "标题"], ["desc", "委托正文"], ["quote", "引语"], ["location", "地点"],
    ...q.objectives.map(o => ["obj." + o.id, types[o.type] + " · " + o.target + " × " + o.count])
];
const original = new Map(originals.map(q => [q.id, q]));
let quests = originals;
let quest = quests.find(q => q.npc === Object.keys(npcs)[0]) || quests[0], lang = "zh", mode = "edit";
let drafts = {zh:{}, en:{}, rules:{}}, saved = true, draftError = "";
let completed = new Set(), unlocked = new Set(), trust = {};

function restore() {
    const raw = localStorage.getItem(storageKey);
    if (raw) {
        const data = JSON.parse(raw);
        if (!data.zh || !data.en || !data.rules) throw new Error("草稿结构无效");
        drafts = data;
    }
    const byId = new Map(original);
    for (const q of Object.values(drafts.rules)) byId.set(q.id, q);
    quests = [...byId.values()];
    quest = byId.get(quest.id) || quests[0];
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
const title = (id, l = lang) => get(questById(id), "title", l) || get(questById(id), "title", "zh") || id;
function changes(l) {
    const entries = {};
    const other = l === "zh" ? "en" : "zh";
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
    return entries;
}
function missing(q) {
    const reasons = [];
    const sources = quests.filter(source => source.unlock.includes(q.id));
    if (sources.length && !unlocked.has(q.id)) reasons.push("等待开启：" + sources.map(source => title(source.id)).join(" / "));
    for (const id of q.requires) if (!completed.has(id)) reasons.push("须完成《" + title(id) + "》");
    for (const [npc, min] of Object.entries(q.trust)) {
        if ((trust[npc] || 0) < min) reasons.push(people[npc] + "信任 " + (trust[npc] || 0) + " / " + min);
    }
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
function showSave() {
    const count = langs.reduce((n, l) => n + Object.keys(drafts[l]).length, Object.keys(drafts.rules).length);
    const el = $("save");
    el.textContent = draftError || (pendingRules ? "有待保存的改动" : count ? "已存草稿 · " + count + " 处" : "原稿");
    el.dataset.status = draftError ? "error" : pendingRules ? "pending" : count ? "draft" : "clean";
}
function nav() {
    const visible = quests.filter(q => q.npc === quest.npc);
    $("total").textContent = visible.length + " 篇";
    $("quests").innerHTML = visible.map(q => {
        const edited = hasRuleChanges(q) || fields(q).some(([f]) => langs.some(l => key(q,f) in drafts[l]));
        return '<button data-quest="' + escape(q.id) + '" aria-current="' + (!creatingRule && q === quest) + '">' +
            escape(title(q.id)) + (mode === "preview" ? '<small class="navstate">' + state(q) + '</small>' :
            edited ? '<span class="dot" aria-label="已修改">●</span>' : '') + '</button>';
    }).join("");
}
function editor() {
    editingRule = creatingRule ? blankQuest() : quest;
    const q = editingRule;
    const html = fields(q).filter(([f]) => !f.startsWith("obj.")).map(([f, label]) => {
        const value = escape(get(q, f)), name = escape(label), id = escape(f);
        if (f === "title") return '<label class="field titlefield"><span>委托标题</span><input data-field="title" value="' + value + '"' + (creatingRule ? ' required' : '') + '></label>';
        return '<label class="field ' + id + '"><span>' + name + '</span>' +
            '<textarea rows="' + (f === "desc" ? 5 : f === "quote" ? 2 : 1) + '" data-field="' + id + '"' +
            (creatingRule && f === "desc" ? ' required' : '') + '>\n' + value + '</textarea></label>';
    }).join("");
    const other = lang === "zh" ? "en" : "zh";
    const reference = fields(q).filter(([f]) => get(q,f,other)).map(([f,label]) =>
        '<p class="field readfield"><b>' + escape(label) + '</b><br>' + escape(get(q,f,other)) + '</p>').join("");
    const compare = !creatingRule ? '<details><summary>' + (lang === "zh" ? '查看英文对照' : '查看中文原稿') + '</summary>' + reference + '</details>' : "";
    return '<form id="ruleForm">' + questSetup(q) + html + compare + objectiveSection(q) + rewardSection(q) +
        '<div id="ruleActions" class="rule-footer"' + (creatingRule ? '' : ' hidden') + '><p id="ruleError" role="alert" class="warn"></p>' +
        '<button type="button" id="discardRule">' + (creatingRule ? '取消新建' : '放弃待保存的规则') + '</button> ' +
        '<button class="primary" type="submit">' + (creatingRule ? '创建委托' : '保存规则') + '</button></div></form>';

}
function player() {
    const labels = packs[lang].labels;
    const loc = get(quest, "location") || npcLabel(quest.npc, "location");
    const quote = get(quest, "quote");
    const objectives = quest.objectives.map(o => {
        const target = o.type === "DeliverItem" ? itemLabel(o.target) : o.target;
        const fallback = labels["ui.obj." + o.type.toLowerCase()].replace("[target]", target);
        return '<li>' + escape(get(quest, "obj." + o.id) || fallback) + ' × ' + o.count + '</li>';
    }).join("");
    return '<div class="player"><h1>' + escape(title(quest.id)) + '</h1><small>' + escape(npcLabel(quest.npc, "name")) + ' · ' + escape(loc) + '</small>' +
        '<p class="bodycopy">' + escape(get(quest,"desc") || (!original.has(quest.id) ? get(quest,"desc","zh") : "")) + '</p>' + (quote ? '<blockquote>' + escape(quote) + '</blockquote>' : '') +
        '<h2 class="sectiontitle">' + escape(labels["ui.objectives"]) + '</h2><ul>' + objectives + '</ul>' +
        '<h2 class="sectiontitle">' + escape(labels["ui.rewards"]) + '</h2><p>' + rewards() + '</p></div>';
}
function rewards() {
    const labels = packs[lang].labels;
    return [quest.marks && quest.marks.toLocaleString() + ' ' + escape(labels["ui.marks"]),
        quest.gain && escape(labels["ui.trust"]) + ' +' + quest.gain,
        ...[...(quest.legacyRep ? [{faction:npcs[quest.npc].faction, amount:quest.legacyRep}] : []), ...quest.reputation]
            .map(r => escape(labels["faction." + r.faction.toLowerCase()] || (lang === "zh" && targetName("Faction", r.faction)) || r.faction) +
                " " + (r.amount > 0 ? "+" : "") + r.amount),
        ...quest.items.map(i => escape(itemLabel(i.id)) + ' × ' + i.count),
        ...quest.unlock.map(id => escape(labels["ui.unlock"]) + ' ' + links([id]))
    ].filter(Boolean).join(' · ') || (lang === "zh" ? "无奖励" : "No rewards");
}
function itemLabel(id) {
    return (lang === "zh" && targetName("DeliverItem", id)) || items[lang][id] || id;
}
function links(ids) {
    return ids.map(id => '<button class="link" data-quest="' + escape(id) + '">' + escape(title(id)) + '</button>').join('<br>');
}
function sidebar() {
    if (creatingRule) {
        $("context").innerHTML = '<section><h2>新建委托</h2><p>' + escape(people[quest.npc]) + '</p><small>Quests/' + escape(quest.file) + '</small></section>';
        return;
    }
    let html = '';
    if (mode === "preview") {
        const currentState = state(quest);
        const stateCode = currentState === "已完成" ? "done" : currentState === "可接" ? "ready" : "locked";
        html += '<section><h2>任务链试走</h2><div class="simstate" data-state="' + stateCode + '">' + currentState + '</div>' +
            '<ul>' + missing(quest).map(s => '<li>' + escape(s) + '</li>').join('') + '</ul>' +
            Object.keys(npcs).filter(id => id === quest.npc || id in quest.trust).map(id =>
                '<label class="row"><span>' + escape(people[id]) + '信任</span><input data-trust="' + escape(id) +
                '" type="number" min="0" max="2147483647" step="1" value="' + (trust[id] || 0) + '"></label>').join('') +
            '<div class="sim-actions"><button id="finish" class="primary"' + (state(quest) === "可接" ? '' : ' disabled') + '>模拟完成</button>' +
            '<button id="reset">重新试走</button></div></section>';
    }
    const req = quest.requires.length ? links(quest.requires) : "";
    const gates = Object.entries(quest.trust).map(([npc, n]) => people[npc] + '信任 ≥ ' + n).join('<br>');
    html += '<section><h2>任务前置</h2><p>' + ([req,gates, inbound(quest)].filter(Boolean).join('<br>') || '初始可接') + '</p></section>' +
        '<section><h2>任务属性</h2><p class="row"><span>交付方式</span>' + (quest.remote ? '允许远程' : '当面交付') +
        '</p><p class="row"><span>可重复</span>' + (quest.repeat ? '是' : '否') + '</p>' +
        '</section>' +
        '<section><h2>委托奖励</h2><p>' + rewards() + '</p></section>';
    $("context").innerHTML = html;
}
function inbound(q) {
    const sources = quests.filter(other => other.unlock.includes(q.id));
    return sources.length ? "由以下任一委托开启<br>" + links(sources.map(s => s.id)) : "";
}
let shownPortrait = "";
function publisher() {
    $("publisher").value = quest.npc;
    $("role").textContent = npcLabel(quest.npc, "role");
    document.documentElement.style.setProperty("--npc-accent", npcs[quest.npc]?.color || "#C2661A");
    if (shownPortrait === quest.npc) return;
    const npc = npcs[quest.npc], canvas = $("portrait"), ctx = canvas.getContext("2d");
    shownPortrait = quest.npc;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!textures[npc.texture]) return;
    const img = new Image();
    img.onload = () => {
        if (shownPortrait !== npc.id) return;
        const [x,y,w,h] = npc.sourcerect ? npc.sourcerect.split(",").map(Number) : [0,0,img.width,img.height];
        const scale = Math.min(canvas.width/w, canvas.height/h);
        ctx.drawImage(img,x,y,w,h,(canvas.width-w*scale)/2,(canvas.height-h*scale)/2,w*scale,h*scale);
    };
    img.src = "data:image/png;base64," + textures[npc.texture];
}
$("publisher").innerHTML = Object.entries(people).map(([id,name]) =>
    '<option value="' + escape(id) + '">' + escape(name) + '</option>').join("");
$("publisher").onchange = e => {
    const id = e.target.value;
    if (!flushRules()) { e.target.value = quest.npc; return; }
    quest = quests.find(q => q.npc === id);
    render();
};
function render() {
    publisher();
    nav();
    showSave();
    $("edit").setAttribute("aria-pressed", mode === "edit");
    $("preview").setAttribute("aria-pressed", mode === "preview");
    $("paper").innerHTML = '<div class="meta"><span class="tag">' + (creatingRule ? "新建委托" : categories[quest.category]) +
        '</span><span>' + escape(npcLabel(quest.npc, 'name')) + '</span></div>' + (mode === "edit" ? editor() : player());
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
    const link = e.target.closest("button[data-quest]");
    if (link) {
        if (!flushRules()) return;
        quest = questById(link.dataset.quest);
        render();
        if (window.scrollY > 120) $("paper").scrollIntoView();
    }
});
$("edit").onclick = () => { if (mode !== "edit") { mode = "edit"; render(); } };
$("preview").onclick = () => { if (flushRules()) { mode = "preview"; render(); } };
$("language").onchange = e => {
    const requested = e.target.value;
    if (!flushRules()) { e.target.value = lang; return; }
    lang = requested; e.target.value = lang; render();
};
$("context").onclick = e => {
    if (e.target.id === "finish" && state(quest) === "可接") {
        completed.add(quest.id);
        quest.unlock.forEach(id => unlocked.add(id));
        trust[quest.npc] = Math.min(2147483647, (trust[quest.npc] || 0) + quest.gain);
        render();
    }
    if (e.target.id === "reset") {
        completed.clear(); unlocked.clear(); trust = {}; render();
    }
};
$("context").onchange = e => {
    if (e.target.dataset.trust) {
        const value = e.target.valueAsNumber;
        if (Number.isSafeInteger(value) && e.target.validity.valid) trust[e.target.dataset.trust] = value;
        render();
    }
};

function exportFile(l) {
    const p = packs[l], edits = changes(l), patches = [], inserts = new Map();
    const bytes = decode(p);
    for (const [k,value] of Object.entries(edits)) {
        if (value === null) {
            const [start,end] = p.spans[k];
            let from = start - k.length - 2, to = end + k.length + 3;
            while (from && bytes[from-1] === 32) from--;
            if (bytes[to] === 13) to++;
            if (bytes[to] === 10) to++;
            patches.push([from,to,""]);
            continue;
        }
        const q = quests.find(row => fields(row).some(([f]) => key(row,f) === k));
        const outputKey = "dda.quest." + gameId(q) + k.slice(("dda.quest." + q.id).length);
        const text = xmlText(value).replaceAll("\n", p.newline);
        if (k in p.spans) {
            const [start,end] = p.spans[k];
            if (outputKey !== k) {
                patches.push([start-k.length-1,start-1,outputKey], [end+2,end+2+k.length,outputKey]);
            }
            if (value !== p.values[k]) patches.push([start,end,text]);
        } else {
            const anchor = key(q, "desc");
            const existing = p.spans[anchor];
            const at = existing ? existing[1] + anchor.length + 3 : p.insert;
            const line = "  <" + outputKey + ">" + text + "</" + outputKey + ">";
            inserts.set(at, (inserts.get(at) || "") + (existing ? p.newline + line : line + p.newline));
        }
    }
    for (const [at,text] of inserts) patches.push([at,at,text]);
    return patchedFile(bytes, patches);
}
const decode = file => Uint8Array.from(atob(file.xml), c => c.charCodeAt(0));
function patchedFile(bytes, patches) {
    const parts = [];
    let last = 0;
    for (const [start,end,text] of patches.sort((a,b) => a[0] - b[0])) {
        parts.push(bytes.subarray(last,start), text);
        last = end;
    }
    parts.push(bytes.subarray(last));
    return new Blob(parts, {type:"application/xml;charset=utf-8"});
}
function problems() {
    const errors = [];
    for (const l of langs) {
        for (const q of quests) {
            for (const [f, label] of fields(q)) {
                const text = get(q,f,l) || (l === "en" && !original.has(q.id) ? get(q,f,"zh") : "");
                if ((f === "title" || f === "desc") && !text.trim())
                    errors.push(packs[l].name + " · " + gameId(q) + " 的" + label + "为空");
                if (/[^\u0009\u000a\u000d\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/u.test(text))
                    errors.push(packs[l].name + " · " + gameId(q) + " 的" + label + "含 XML 禁用字符");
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
    for (const file of Object.values(files)) {
        const changed = quests.filter(q => q.file === file.name && hasRuleChanges(q));
        if (!changed.length) continue;
        const rows = changed.map(q => '<li>' + (original.has(q.id) ? "修改" : "新建") + ' · ' + escape(title(q.id,"zh")) + '</li>').join("");
        html += downloadButton(file.name, "Quests/" + file.name, errors) + '<ul>' + rows + '</ul>';
    }
    for (const l of langs) {
        const edits = changes(l);
        if (!Object.keys(edits).length) continue;
        const list = quests.map(q => {
            const labels = fields(q).filter(([f]) => key(q,f) in edits).map(([f,label]) =>
                escape(label) + (!(key(q,f) in packs[l].values) && !get(q,f,l) ? (edits[key(q,f)] ? '（暂用另一语言原稿）' : '（待翻译）') : ''));
            for (const o of original.get(q.id)?.objectives || []) {
                if (edits[key(q,"obj." + o.id)] === null) labels.push("移除目标文案 " + escape(o.id));
            }
            return labels.length ? '<li>' + escape(title(q.id,"zh")) + ' · ' + labels.join('、') + '</li>' : '';
        }).join("");
        html += downloadButton(l, "text/" + packs[l].name, errors) + '<ul>' + list + '</ul>';
    }
    $("summary").innerHTML = html ? '<p>请下载下列全部文件，按所示目录一并合入。文件基于生成工作台时的原稿。</p>' + html : '<p>稿件与原稿相同，暂无改动可导出。</p>';
    $("delivery").showModal();
}
$("export").onclick = () => { if (flushRules()) exportDialog(); };
$("close").onclick = () => $("delivery").close();
$("summary").onclick = e => {
    const l = e.target.dataset.download;
    if (!(Object.hasOwn(files,l) || langs.includes(l)) || problems().length) return;
    const url = URL.createObjectURL(langs.includes(l) ? exportFile(l) : exportRules(files[l]));
    const a = document.createElement("a");
    a.href = url; a.download = packs[l]?.name || l; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
};
window.addEventListener("storage", e => {
    if (e.key === storageKey) {
        try { restore(); } catch { return; }
        if (creatingRule || pendingRules) return;
        render();
        if ($("delivery").open) { $("delivery").close(); exportDialog(); }
    }
});
