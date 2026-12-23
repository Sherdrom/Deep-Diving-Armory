// Rule edits are applied together so the preview never sees a half-edited objective.
let editingRule, creatingRule = false, pendingRules = false;
const maxInt = 2147483647;
const invalidXml = /[^\u0009\u000a\u000d\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/u;
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
const option = (v, text, current) =>
    '<option value="' + escape(v) + '"' + (String(v) === String(current) ? ' selected' : '') + '>' + escape(text) + '</option>';
const selectField = (name, choices, selected) =>
    '<select name="' + name + '" required>' + choices.map(([v,t]) => option(v,t,selected)).join("") + '</select>';
const optionalSelectField = (name, choices, selected) =>
    '<select name="' + name + '">' + choices.map(([v,t]) => option(v,t,selected)).join("") + '</select>';
const numberInput = (name, value, min, max, extra = "") =>
    '<input name="' + name + '" type="number" required step="1" min="' + min + '" max="' + max + '" value="' + escape(value) + '" ' + extra + '>';
const textInput = (name, value, attributes = "") =>
    '<input name="' + name + '" required value="' + escape(value) + '" ' + attributes + '>';
const label = (caption, control, wide = false) =>
    '<label' + (wide ? ' class="wide"' : '') + '>' + caption + control + '</label>';
const rewardTypes = {marks:"马克", gain:"发布者信任度", items:"物品", reputation:"阵营声望", unlock:"解锁后续委托"};
const singleReward = group => group === "marks" || group === "gain";

function itemFlagsHtml(row = {}) {
    const cond = row.condition ?? 1;
    return '<div class="row-flags">' +
        '<label>耐久 (0.01–1) <input name="condition" type="number" required min="0.01" max="1" step="any" value="' + escape(cond) + '"></label>' +
        '<label><input name="toship" type="checkbox"' + (row.toship ? ' checked' : '') + '> 送至货舱</label>' +
        '<label><input name="incrate" type="checkbox"' + (row.incrate ? ' checked' : '') + '> 装入回收箱</label>' +
        '<label><input name="perplayer" type="checkbox"' + (row.perplayer ? ' checked' : '') + '> 按玩家人数发放</label>' +
        '</div>';
}

function ruleRow(group, row = {}) {
    let inputs = "";
    if (group === "requires" || group === "unlock") {
        const choices = quests.filter(q => q.id !== editingRule.id)
            .map(q => [q.id, npcName(q.npc) + " / " + title(q.id)]);
        inputs = pickerField("Quest", label(group === "requires" ? "须完成的委托" : "委托",
            selectField("ref", [["", "选择委托"], ...choices], row.id || "")));
    } else if (group === "trust") {
        inputs = label("发布者", selectField("npc", npcEntries(), row.npc || editingRule.npc), true) +
            label("信任至少", numberInput("count", row.count ?? 1, 1, maxInt));
    } else if (group === "objectives") {
        const id = row.id || nextObjectiveId();
        const type = row.type || "DeliverItem";
        const copy = row.id ? get(editingRule, "obj." + id) : "";
        const options = 'pattern="[A-Za-z0-9_]+" data-saved-id="' + escape(row.id || "") +
            '" title="委托内唯一，可用字母、数字和下划线。已发布的目标改名后，进行中的旧存档会按新 ID 计数。"';
        const dispatchChecked = row.dispatch !== false;
        inputs = '<label class="goal-copy">目标文案<textarea rows="1" data-field="obj.' + escape(id) + '">' +
            '\n' + escape(copy) + '</textarea></label>' + label("目标 ID", textInput("id", id, options)) +
            label("类型", selectField("type", Object.entries(types), type)) +
            targetField("目标标识", "target", row.target, type) +
            label("数量", numberInput("count", row.count ?? 1, 1, 65535)) +
            '<div class="row-flags dispatch-opt"' + (type === "CompleteMission" ? '' : ' hidden') + '>' +
            '<label><input name="dispatch" type="checkbox"' + (dispatchChecked ? ' checked' : '') + '> 接取委托时自动派发该航道任务到当前前哨站</label></div>';
    } else if (group === "onAccept") {
        inputs = targetField("物品标识", "id", row.id, "DeliverItem") +
            label("数量", numberInput("count", row.count ?? 1, 1, 255)) +
            itemFlagsHtml(row);
    } else if (singleReward(group)) {
        inputs = label(group === "marks" ? "金额" : "增加点数", numberInput(group, row.amount ?? "", 1, maxInt));
    } else if (group === "legacyRep") {
        inputs = label("声望增减", numberInput(group, row.amount, -2147483648, maxInt));
    } else if (group === "items") {
        inputs = targetField("物品标识", "id", row.id, "DeliverItem") +
            label("数量", numberInput("count", row.count ?? 1, 1, 255)) +
            itemFlagsHtml(row);
    } else if (group === "reputation") {
        const defFaction = npcs[editingRule.npc]?.faction || "location";
        inputs = targetField("阵营", "faction", row.faction || defFaction, "Faction") +
            label("声望增减", numberInput("amount", row.amount ?? 1, -100, 100)) +
            label("对立阵营声望", numberInput("opposing", row.opposing ?? 0, -100, 100));
    }
    const kind = group === "legacyRep" ? "发布者阵营声望" : rewardTypes[group];
    return '<div class="rule-row" data-row="' + group + '">' + (kind ? '<b class="reward-kind">' + kind + '</b>' : '') +
        inputs + '<button type="button" data-remove aria-label="移除此行">移除</button></div>';
}
function nextObjectiveId() {
    const used = [...$("paper").querySelectorAll('[data-group="objectives"] input[name="id"]')].map(i => i.value);
    let n = 1;
    while (used.includes("goal_" + n)) n++;
    return "goal_" + n;
}
function objectiveSection(q) {
    return '<fieldset data-group="objectives"><legend>任务目标（可留空，接取后可直接交付）</legend><div class="rows">' +
        q.objectives.map(o => ruleRow("objectives", o)).join("") +
        '</div><button type="button" data-add="objectives">＋ 添加任务目标</button></fieldset>';
}
function onAcceptSection(q) {
    return '<fieldset data-group="onAccept"><legend>接取发放道具（OnAccept，仅限一次）</legend><div class="rows">' +
        (q.onAccept || []).map(item => ruleRow("onAccept", item)).join("") +
        '</div><button type="button" data-add="onAccept">＋ 添加接取道具</button></fieldset>';
}
function rewardSection(q) {
    const rows = [
        ...["marks", "gain", "legacyRep"].filter(k => q[k]).map(k => ruleRow(k,{amount:q[k]})),
        ...q.items.map(item => ruleRow("items",item)),
        ...q.reputation.map(rep => ruleRow("reputation",rep)),
        ...q.unlock.map(id => ruleRow("unlock",{id}))
    ];
    const choices = Object.entries(rewardTypes).map(([kind,caption]) =>
        '<button type="button" data-add="' + kind + '"' + (singleReward(kind) && q[kind] ? ' disabled' : '') + '>' + caption + '</button>');
    return '<fieldset id="rewardList"><legend>委托奖励</legend><div class="rows">' + rows.join("") +
        '</div><details class="add-reward"><summary>＋ 添加奖励</summary><div>' + choices.join("") + '</div></details></fieldset>';
}
function defaultQuestFile(npcId) {
    const existing = quests.find(q => q.npc === npcId);
    if (existing) return existing.file;
    const candidate = "quests_" + npcId + ".xml";
    if (Object.hasOwn(files, candidate)) return candidate;
    return candidate;
}
function blankQuest() {
    return {
        id: currentNpc + "_" + crypto.randomUUID().slice(0, 8), npc: currentNpc, file: defaultQuestFile(currentNpc),
        category: "chain", repeat: false, remote: false, requires: [], trust: {}, minDifficulty: 0, minZone: 0,
        onAccept: [], objectives: [], marks: 0, gain: 0, legacyRep: 0, reputation: [], items: [], unlock: []
    };
}
function questFileChoices(currentFile, npcId) {
    const names = new Set(allQuestFiles());
    names.add("quests_" + npcId + ".xml");
    names.add(currentFile);
    return [...names].sort((a,b) => a.toLowerCase().localeCompare(b.toLowerCase()) || a.localeCompare(b))
        .map(name => [name, "Quests/" + name + (Object.hasOwn(files, name) ? "" : "（新建）")]);
}
function questSetup(q) {
    const zoneChoices = [[0, "不限制区域"], [1, "1 · " + zoneName(1, "zh")], [2, "2 · " + zoneName(2, "zh")],
        [3, "3 · " + zoneName(3, "zh")], [4, "4 · " + zoneName(4, "zh")], [5, "5 · " + zoneName(5, "zh")]];
    if ((q.minZone || 0) > 5) zoneChoices.push([q.minZone, q.minZone + " · 第 " + q.minZone + " 图"]);
    const canPickFile = creatingRule || !original.has(q.id);
    const fileField = canPickFile
        ? label("规则文件", selectField("questFile", questFileChoices(q.file, q.npc), q.file))
        : label("规则文件", '<input value="Quests/' + escape(q.file) + '" readonly>');
    return '<fieldset data-group="prerequisites"><legend>任务前置</legend><div class="rows">' +
        q.requires.map(id => ruleRow("requires",{id})).join("") +
        Object.entries(q.trust).map(([npc,count]) => ruleRow("trust",{npc,count})).join("") +
        '</div><button type="button" data-add="requires">＋ 添加前置委托</button> ' +
        '<button type="button" data-add="trust">＋ 添加 NPC 信任门槛</button>' +
        '<div class="rule-grid compact-gates">' +
        label("最低海域区域（RequireZone）", optionalSelectField("minZone", zoneChoices, q.minZone || 0)) +
        label("最低地图难度（0=不限，0–100）", numberInput("minDifficulty", q.minDifficulty || 0, 0, 100)) +
        '</div></fieldset>' +
        '<fieldset><legend>任务属性</legend>' +
        '<div class="rule-grid">' + label("委托 ID", textInput("questId",gameId(q),
            'pattern="[A-Za-z0-9_]+" title="全局唯一，可用字母、数字和下划线。改名会更新任务链和双语文案。旧战役的接取、完成和解锁记录仍使用旧 ID。"'), true) +
        label("分类", selectField("category", Object.entries(categories), q.category)) + fileField + '</div>' +
        '<div class="rule-grid"><label><input name="repeat" type="checkbox"' + (q.repeat ? ' checked' : '') + '> 可重复接取</label>' +
        '<label><input name="remote" type="checkbox"' + (q.remote ? ' checked' : '') + '> 允许远程交付</label></div>' +
        '</fieldset>';
}
function addRow(group) {
    const container = $("ruleForm").querySelector('[data-add="' + group + '"]').closest("fieldset");
    const rows = container.querySelector(".rows");
    rows.insertAdjacentHTML("beforeend", ruleRow(group));
    if (rewardTypes[group]) {
        container.querySelector("details").open = false;
        if (singleReward(group)) container.querySelector('[data-add="' + group + '"]').disabled = true;
        rows.lastElementChild.querySelector("input,select").focus();
    }
}
$("newQuest").onclick = () => {
    if (!currentNpc || creatingRule || !flushActiveForms()) return;
    editingNpc = false;
    creatingNpc = false;
    creatingRule = true;
    mode = "edit";
    lang = "zh";
    $("language").value = lang;
    render();
    addRow("objectives");
    $("ruleForm").elements.questId.focus({preventScroll:true});
    $("paper").scrollIntoView({block:"start"});
};
function markPending() {
    pendingRules = true;
    if ($("ruleActions")) $("ruleActions").hidden = false;
    showSave();
}
$("paper").addEventListener("click", e => {
    if (!e.target.closest("#ruleForm")) return;
    if (e.target.id === "discardRule") {
        creatingRule = false;
        pendingRules = false;
        render();
    } else if (e.target.dataset.add) {
        addRow(e.target.dataset.add);
        markPending();
        if (!creatingRule) flushRules(false);
    } else if (e.target.hasAttribute("data-remove")) {
        const row = e.target.closest(".rule-row");
        const group = row.dataset.row;
        row.remove();
        if (singleReward(group)) $("rewardList").querySelector('[data-add="' + group + '"]').disabled = false;
        if (rewardTypes[group] || group === "legacyRep") $("rewardList").querySelector("summary").focus();
        markPending();
        if (!creatingRule) flushRules(false);
    }
});
$("paper").addEventListener("change", e => {
    const form = e.target.closest("#ruleForm");
    if (!form || e.target.closest(".target-picker")) return;
    if (e.target.name === "type") {
        const opt = e.target.closest(".rule-row")?.querySelector(".dispatch-opt");
        if (opt) opt.hidden = e.target.value !== "CompleteMission";
    }
    if (e.target.name === "questFile" && creatingRule) {
        editingRule.file = e.target.value;
        sidebar();
    }
});
$("paper").addEventListener("submit", e => {
    if (e.target.getAttribute("id") !== "ruleForm") return;
    e.preventDefault();
    flushRules();
});
window.addEventListener("beforeunload", e => {
    if (pendingRules || pendingNpc) { e.preventDefault(); e.returnValue = ""; }
});

function readRows(group) {
    return [...$("paper").querySelectorAll('#ruleForm [data-row="' + group + '"]')].map(row => {
        const values = {};
        for (const input of row.querySelectorAll("[name]")) {
            if (input.type === "checkbox") values[input.name] = input.checked;
            else if (input.type === "number") values[input.name] = input.valueAsNumber;
            else values[input.name] = input.value.trim();
        }
        return values;
    });
}
function normalizeItemRow(r) {
    const cond = Number.isFinite(r.condition) ? Math.round(r.condition * 10000) / 10000 : 1;
    return {
        id: r.id,
        count: r.count,
        condition: Math.abs(cond - 1) < 1e-6 ? 1 : cond,
        toship: Boolean(r.toship),
        incrate: Boolean(r.incrate),
        perplayer: Boolean(r.perplayer)
    };
}
// A reward gate can be opened by any source, while every explicit prerequisite is required.
function reachable(catalog) {
    const gated = new Set(catalog.flatMap(q => q.unlock));
    const reached = new Set(), opened = new Set();
    let before;
    do {
        before = reached.size;
        for (const q of catalog) {
            if (reached.has(q.id) || (gated.has(q.id) && !opened.has(q.id)) || !q.requires.every(id => reached.has(id))) continue;
            reached.add(q.id);
            for (const id of q.unlock) opened.add(id);
        }
    } while (before !== reached.size);
    return reached;
}
function unique(values, labelText) {
    if (new Set(values).size !== values.length) throw new Error(labelText + "重复");
}
function flushRules(report = true) {
    if (!creatingRule && !pendingRules) return true;
    const node = $("ruleForm");
    if (!node) return true;
    if (!(report ? node.reportValidity() : node.checkValidity())) {
        $("ruleError").textContent = "请补全标记的字段。";
        return false;
    }
    const form = node.elements;
    try {
        if (saved) restore();
        const newId = form.questId.value.trim();
        if (quests.some(q => (creatingRule || q.id !== editingRule.id) && gameId(q).toLowerCase() === newId.toLowerCase()))
            throw new Error("委托 ID 已被使用，请换一个。");
        let id = editingRule.id;
        if (creatingRule) id = questById(newId) || newId in Object.prototype ? crypto.randomUUID() : newId;
        if (!creatingRule && !same(editingRule, questById(id))) throw new Error("另一窗口已修改此委托，请放弃本页待保存的规则后重试。");
        const trustRows = readRows("trust");
        unique(trustRows.map(r => r.npc), "信任门槛发布者");
        const rawObjectives = readRows("objectives").map(o => {
            const out = {id: o.id, type: o.type, target: o.target, count: o.count};
            if (o.type === "CompleteMission") out.dispatch = o.dispatch !== false;
            return out;
        });
        const onAccept = readRows("onAccept").map(normalizeItemRow);
        const rewardItems = readRows("items").map(normalizeItemRow);
        const repRows = readRows("reputation").map(r => ({
            faction: r.faction, amount: r.amount, opposing: Number.isFinite(r.opposing) ? r.opposing : 0
        }));
        const fileChoice = form.questFile ? form.questFile.value.trim() : editingRule.file;
        const q = {
            ...editingRule, id, file: fileChoice, category: form.category.value,
            repeat: form.repeat.checked, remote: form.remote.checked,
            requires: readRows("requires").map(r => r.ref),
            trust: Object.fromEntries(trustRows.map(r => [r.npc, r.count])),
            minDifficulty: form.minDifficulty ? (form.minDifficulty.valueAsNumber || 0) : 0,
            minZone: form.minZone ? (Number(form.minZone.value) || 0) : 0,
            onAccept, objectives: rawObjectives,
            marks: form.marks?.valueAsNumber ?? 0, gain: form.gain?.valueAsNumber ?? 0,
            legacyRep: form.legacyRep?.valueAsNumber ?? 0, items: rewardItems, reputation: repRows,
            unlock: readRows("unlock").map(r => r.ref)
        };
        if (newId !== id) q.exportId = newId;
        else delete q.exportId;
        if (fields(q).some(([f]) => langs.some(l => Object.hasOwn(packs[l].labels, newId.toLowerCase() + "." + f.toLowerCase()))))
            throw new Error("委托 ID 与已有的界面翻译键冲突，请换一个。");
        unique(q.objectives.map(o => o.id.toLowerCase()), "目标 ID");
        unique(q.requires, "前置委托");
        unique(q.unlock, "后续委托");
        for (const value of [...q.objectives.map(o => o.target), ...q.onAccept.map(i => i.id), ...q.items.map(i => i.id), ...q.reputation.map(r => r.faction)]) {
            if (!value || invalidXml.test(value)) throw new Error("目标、物品或阵营标识为空，或含 XML 禁用字符。");
        }
        for (const item of [...q.onAccept, ...q.items]) {
            if (!Number.isFinite(item.condition) || item.condition <= 0 || item.condition > 1)
                throw new Error("物品耐久必须在 (0, 1] 范围内。");
        }
        for (const ref of [...q.requires, ...q.unlock]) {
            if (ref === q.id || !questById(ref)) throw new Error("委托不能引用自身或不存在的委托。");
        }
        if (q.reputation.some(r => r.amount === 0)) throw new Error("阵营声望增减不能为 0。");
        if (q.reputation.some(r => !Number.isInteger(r.opposing) || r.opposing < -100 || r.opposing > 100))
            throw new Error("对立阵营声望必须在 -100 到 100 之间。");
        const npcFaction = (npcs[q.npc]?.faction || "location").toLowerCase();
        const totals = new Map([[npcFaction, q.legacyRep]]);
        const oppTotals = new Map();
        for (const r of q.reputation) {
            const faction = r.faction.toLowerCase();
            totals.set(faction, (totals.get(faction) || 0) + r.amount);
            if (r.opposing) oppTotals.set(faction, (oppTotals.get(faction) || 0) + r.opposing);
        }
        if ([...totals.values(), ...oppTotals.values()].some(n => n > maxInt || n < -2147483648))
            throw new Error("同阵营累计声望超过整数范围。");
        const catalog = creatingRule ? [...quests, q] : quests.map(old => old.id === id ? q : old);
        const accessible = reachable(catalog);
        const lost = [...reachable(quests), ...(creatingRule ? [id] : [])].find(keyId => !accessible.has(keyId));
        if (lost) throw new Error("前置或开启关系形成死锁，无法接取 " + (questById(lost) ? title(lost) : lost));
        const textChanges = {zh:{}, en:{}};
        if (creatingRule) {
            for (const field of node.querySelectorAll("[data-field]:not(.goal-copy textarea)"))
                textChanges[lang][field.dataset.field] = field.value;
            if (!textChanges[lang].title.trim() || !textChanges[lang].desc.trim()) throw new Error("请填写中文标题和正文。");
        }
        const idInputs = [...node.querySelectorAll('[data-row="objectives"] input[name="id"]')];
        const baseIds = new Set(original.get(id)?.objectives.map(o => o.id));
        for (const [i, input] of idInputs.entries()) {
            const objective = q.objectives[i], previous = input.dataset.savedId;
            const old = editingRule.objectives.find(o => o.id === previous);
            const source = old?.sourceId ?? (baseIds.has(previous) ? previous : "");
            if (source !== objective.id && (source || baseIds.has(objective.id))) objective.sourceId = source;
            if (previous === objective.id) continue;
            const field = "obj." + objective.id;
            const other = lang === "zh" ? "en" : "zh";
            textChanges[lang][field] = previous ? get(q,"obj." + previous,lang) : input.closest(".rule-row").querySelector("textarea").value;
            textChanges[other][field] = previous ? get(q,"obj." + previous,other) : "";
        }
        for (const l of langs) {
            for (const [f, value] of Object.entries(textChanges[l])) {
                const k = key(q, f);
                if (value === (packs[l].values[k] ?? "")) delete drafts[l][k];
                else drafts[l][k] = value;
            }
        }
        if (same(original.get(id), q)) delete drafts.rules[id];
        else drafts.rules[id] = q;
        for (const o of editingRule.objectives) {
            if (!q.objectives.some(current => current.id === o.id)) {
                for (const l of langs) delete drafts[l][key(q,"obj." + o.id)];
            }
        }
        quests = catalog;
        quest = q;
        currentNpc = q.npc;
        mode = "edit";
        if (!same(editingRule, q)) { completed.clear(); unlocked.clear(); trust = {}; }
        persist();
        pendingRules = false;
        editingRule = q;
        if (creatingRule) {
            creatingRule = false;
            render();
        } else {
            idInputs.forEach(input => { input.dataset.savedId = input.value; });
            $("ruleActions").hidden = true;
            $("ruleError").textContent = "";
            nav(); sidebar(); showSave();
            $("paper").querySelector(".tag").textContent = categories[q.category] || q.category;
        }
        return true;
    } catch (error) {
        $("ruleError").textContent = error.message;
        if (report) $("ruleError").scrollIntoView({block:"nearest"});
        return false;
    }
}

function hasRuleChanges(q) {
    return Object.hasOwn(drafts.rules, q.id) || [...q.requires, ...q.unlock].some(id => questById(id)?.exportId);
}
function exportRules(file) {
    const nl = file.newline || "\r\n";
    if (file.isNew || !file.xml) {
        const added = quests.filter(row => row.file === file.name && hasRuleChanges(row))
            .map(q => "  " + writeRule(q, "<Quest/>").replaceAll("\n", nl));
        const body = '<?xml version="1.0" encoding="utf-8"?>' + nl + '<Quests>' + nl +
            added.join(nl + nl) + nl + '</Quests>' + nl;
        return new Blob([body], {type:"application/xml;charset=utf-8"});
    }
    const bytes = decode(file), patches = [], additions = [];
    for (const q of quests.filter(row => row.file === file.name && hasRuleChanges(row))) {
        const span = file.spans[q.id];
        const fragment = span ? new TextDecoder().decode(bytes.subarray(...span)) : "<Quest/>";
        const text = writeRule(q, fragment).replaceAll("\n", nl);
        if (span) patches.push([...span, text]);
        else additions.push("  " + text + nl);
    }
    if (additions.length) patches.push([file.insert, file.insert, additions.join(nl)]);
    return patchedFile(bytes, patches);
}
function writeRule(stored, fragment) {
    const doc = new DOMParser().parseFromString(fragment, "application/xml");
    const node = doc.documentElement, base = original.get(stored.id);
    const resolve = id => gameId(questById(id));
    const q = {...stored, id: gameId(stored), requires: stored.requires.map(resolve), unlock: stored.unlock.map(resolve)};
    function append(parent, tag, depth) {
        const child = doc.createElement(tag);
        let tail = parent.lastChild;
        if (!tail || tail.nodeType !== Node.TEXT_NODE || tail.textContent.trim()) {
            tail = parent.appendChild(doc.createTextNode("\n" + "  ".repeat(depth - 1)));
        }
        parent.insertBefore(doc.createTextNode("\n" + "  ".repeat(depth)), tail);
        parent.insertBefore(child, tail);
        return child;
    }
    function removeNode(el) {
        if (!el) return;
        const previous = el.previousSibling;
        if (previous?.nodeType === Node.TEXT_NODE && !previous.textContent.trim()) previous.remove();
        el.remove();
    }
    function group(tag) { return node.querySelector(":scope > " + tag) || append(node, tag, 2); }
    function rows(parent, selector, tag, values, serializer) {
        const matching = () => [...parent.children].filter(n => selector === "*" || n.tagName === selector);
        const remaining = matching(), ordered = [];
        for (const value of values) {
            const identity = ["id","npc","faction"].find(k => k in value);
            const index = remaining.findIndex(el => el.getAttribute(identity) === String(value.sourceId ?? value[identity]));
            const el = index >= 0 ? remaining.splice(index, 1)[0] : append(parent, tag, 3);
            if (serializer) {
                serializer(el, value);
            } else {
                for (const [attr, v] of Object.entries(value)) {
                    if (attr !== "sourceId") el.setAttribute(attr, v);
                }
            }
            ordered.push(el);
        }
        for (const el of remaining) removeNode(el);
        const slots = matching();
        if (slots.some((el, i) => el !== ordered[i])) {
            const markers = slots.map(el => {
                const marker = doc.createComment("");
                el.replaceWith(marker);
                return marker;
            });
            markers.forEach((marker, i) => marker.replaceWith(ordered[i]));
        }
    }
    function writeItemAttrs(el, v) {
        el.setAttribute("id", v.id);
        el.setAttribute("count", v.count);
        if (v.condition != null && Math.abs(v.condition - 1) > 1e-6) el.setAttribute("condition", String(v.condition));
        else el.removeAttribute("condition");
        for (const flag of ["toship", "incrate", "perplayer"]) {
            if (v[flag]) el.setAttribute(flag, "true");
            else el.removeAttribute(flag);
        }
    }
    function writeObjectiveAttrs(el, v) {
        el.setAttribute("id", v.id);
        el.setAttribute("type", v.type);
        el.setAttribute("target", v.target);
        el.setAttribute("count", v.count);
        if (v.type === "CompleteMission" && v.dispatch === false) el.setAttribute("dispatch", "false");
        else el.removeAttribute("dispatch");
    }
    function writeRepAttrs(el, v) {
        el.setAttribute("faction", v.faction);
        el.setAttribute("amount", v.amount);
        if (v.opposing) el.setAttribute("amountforopposingfaction", v.opposing);
        else el.removeAttribute("amountforopposingfaction");
    }

    for (const [attr, prop] of Object.entries({id:"id", npc:"npc", category:"category", repeatable:"repeat", allowRemoteTurnIn:"remote"})) {
        if (!base || q[prop] !== base[prop]) node.setAttribute(attr, q[prop]);
    }
    if (!same(q.requires, base?.requires) && (q.requires.length || base?.requires.length))
        rows(group("Prerequisites"), "RequireQuest", "RequireQuest", q.requires.map((id, i) => ({id, sourceId: stored.requires[i]})));
    if (!same(q.trust, base?.trust) && (Object.keys(q.trust).length || Object.keys(base?.trust || {}).length))
        rows(group("Prerequisites"), "RequireTrust", "RequireTrust", Object.entries(q.trust).map(([npc, count]) => ({npc, count})));
    if ((q.minDifficulty || 0) !== (base?.minDifficulty || 0)) {
        const existing = node.querySelector(":scope > Prerequisites > RequireDifficulty");
        if (q.minDifficulty > 0) (existing || append(group("Prerequisites"), "RequireDifficulty", 3)).setAttribute("min", q.minDifficulty);
        else removeNode(existing);
    }
    if ((q.minZone || 0) !== (base?.minZone || 0)) {
        const existing = node.querySelector(":scope > Prerequisites > RequireZone");
        if (q.minZone > 0) (existing || append(group("Prerequisites"), "RequireZone", 3)).setAttribute("min", q.minZone);
        else removeNode(existing);
    }
    const preNode = node.querySelector(":scope > Prerequisites");
    if (preNode && !preNode.children.length) removeNode(preNode);

    if (!same(q.onAccept || [], base?.onAccept || [])) {
        if (q.onAccept?.length) rows(group("OnAccept"), "Item", "Item", q.onAccept, writeItemAttrs);
        else removeNode(node.querySelector(":scope > OnAccept"));
    }

    if (!same(q.objectives, base?.objectives) || !base) {
        const objGroup = group("Objectives");
        rows(objGroup, "*", "Objective", q.objectives, writeObjectiveAttrs);
        if (!objGroup.children.length) objGroup.textContent = "";
    }

    for (const [attr, prop] of Object.entries({marks:"marks", trust:"gain", reputation:"legacyRep", unlock:"unlock"})) {
        if (same(q[prop], base?.[prop])) continue;
        const value = prop === "unlock" ? q.unlock.join(",") : q[prop];
        if (value) group("Rewards").setAttribute(attr, value);
        else node.querySelector(":scope > Rewards")?.removeAttribute(attr);
    }
    if (!same(q.reputation, base?.reputation) && (q.reputation.length || base?.reputation.length))
        rows(group("Rewards"), "Reputation", "Reputation", q.reputation, writeRepAttrs);
    if (!same(q.items, base?.items) && (q.items.length || base?.items.length))
        rows(group("Rewards"), "Item", "Item", q.items, writeItemAttrs);
    return new XMLSerializer().serializeToString(node);
}
