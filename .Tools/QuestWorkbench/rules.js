// Rule edits are applied together so the preview never sees a half-edited objective.
let editingRule, creatingRule = false, pendingRules = false;
const maxInt = 2147483647;
const invalidXml = /[^\u0009\u000a\u000d\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/u;
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
const option = (v, text, current) =>
    '<option value="' + escape(v) + '"' + (v === current ? ' selected' : '') + '>' + escape(text) + '</option>';
const selectField = (name, choices, selected) =>
    '<select name="' + name + '" required>' + choices.map(([v,t]) => option(v,t,selected)).join("") + '</select>';
const numberInput = (name, value, min, max) =>
    '<input name="' + name + '" type="number" required step="1" min="' + min + '" max="' + max + '" value="' + escape(value) + '">';
const textInput = (name, value, attributes = "") =>
    '<input name="' + name + '" required value="' + escape(value) + '" ' + attributes + '>';
const label = (caption, control, wide = false) =>
    '<label' + (wide ? ' class="wide"' : '') + '>' + caption + control + '</label>';
const rewardTypes = {marks:"马克", gain:"发布者信任度", items:"物品", reputation:"阵营声望", unlock:"解锁后续委托"};
const singleReward = group => group === "marks" || group === "gain";

function ruleRow(group, row = {}) {
    let inputs = "";
    if (group === "requires" || group === "unlock") {
        const choices = quests.filter(q => q.id !== editingRule.id)
            .map(q => [q.id, people[q.npc] + " / " + title(q.id)]);
        inputs = pickerField("Quest", label(group === "requires" ? "须完成的委托" : "委托",
            selectField("ref", [["", "选择委托"], ...choices], row.id || "")));
    } else if (group === "trust") {
        inputs = label("发布者", selectField("npc", Object.entries(people), row.npc || editingRule.npc), true) +
            label("信任至少", numberInput("count", row.count ?? 1, 1, maxInt));
    } else if (group === "objectives") {
        const id = row.id || nextObjectiveId();
        const copy = row.id ? get(editingRule, "obj." + id) : "";
        const options = 'pattern="[A-Za-z0-9_]+" data-saved-id="' + escape(row.id || "") +
            '" title="委托内唯一，可用字母、数字和下划线。已发布的目标改名后，进行中的旧存档会按新 ID 计数。"';
        inputs = '<label class="goal-copy">目标文案<textarea rows="1" data-field="obj.' + escape(id) + '">' +
            '\n' + escape(copy) + '</textarea></label>' + label("目标 ID", textInput("id", id, options)) +
            label("类型", selectField("type", Object.entries(types), row.type || "DeliverItem")) +
            targetField("目标标识", "target", row.target, row.type || "DeliverItem") +
            label("数量", numberInput("count", row.count ?? 1, 1, 65535));
    } else if (singleReward(group)) {
        inputs = label(group === "marks" ? "金额" : "增加点数", numberInput(group, row.amount ?? "", 1, maxInt));
    } else if (group === "legacyRep") {
        inputs = label("声望增减", numberInput(group, row.amount, -2147483648, maxInt));
    } else if (group === "items") {
        inputs = targetField("物品标识", "id", row.id, "DeliverItem") +
            label("数量", numberInput("count", row.count ?? 1, 1, 255));
    } else if (group === "reputation") {
        inputs = targetField("阵营", "faction", row.faction || npcs[editingRule.npc].faction, "Faction") +
            label("声望增减", numberInput("amount", row.amount ?? 1, -100, 100));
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
    return '<fieldset data-group="objectives"><legend>任务目标</legend><div class="rows">' +
        q.objectives.map(o => ruleRow("objectives",o)).join("") +
        '</div><button type="button" data-add="objectives">＋ 添加任务目标</button></fieldset>';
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
function blankQuest() {
    return {
        id:quest.npc + "_" + crypto.randomUUID().slice(0,8), npc:quest.npc, file:quest.file,
        category:"chain", repeat:false, remote:false, requires:[], trust:{}, objectives:[],
        marks:0, gain:0, legacyRep:0, reputation:[], items:[], unlock:[]
    };
}
function questSetup(q) {
    return '<fieldset data-group="prerequisites"><legend>任务前置</legend><div class="rows">' +
        q.requires.map(id => ruleRow("requires",{id})).join("") +
        Object.entries(q.trust).map(([npc,count]) => ruleRow("trust",{npc,count})).join("") +
        '</div><button type="button" data-add="requires">＋ 添加前置委托</button> ' +
        '<button type="button" data-add="trust">＋ 添加 NPC 信任门槛</button></fieldset>' +
        '<fieldset><legend>任务属性</legend>' +
        '<div class="rule-grid">' + label("委托 ID", textInput("questId",gameId(q),
            'pattern="[A-Za-z0-9_]+" title="全局唯一，可用字母、数字和下划线。改名会更新任务链和双语文案。旧战役的接取、完成和解锁记录仍使用旧 ID。"'), true) +
        label("分类", selectField("category", Object.entries(categories), q.category)) + '</div>' +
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
    if (creatingRule || !flushRules()) return;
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
    $("ruleActions").hidden = false;
    showSave();
}
$("paper").addEventListener("click", e => {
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
$("paper").addEventListener("submit", e => {
    e.preventDefault();
    flushRules();
});
window.addEventListener("beforeunload", e => {
    if (pendingRules) { e.preventDefault(); e.returnValue = ""; }
});

function readRows(group) {
    return [...$("paper").querySelectorAll('[data-row="' + group + '"]')].map(row => {
        const values = {};
        for (const input of row.querySelectorAll("[name]")) {
            values[input.name] = input.type === "number" ? input.valueAsNumber : input.value.trim();
        }
        return values;
    });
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
function unique(values, label) {
    if (new Set(values).size !== values.length) throw new Error(label + "重复");
}
function flushRules(report = true) {
    if (!creatingRule && !pendingRules) return true;
    const node = $("ruleForm");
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
        // A released game ID may still be the stable draft key of a renamed quest.
        let id = editingRule.id;
        if (creatingRule) id = questById(newId) || newId in Object.prototype ? crypto.randomUUID() : newId;
        if (!creatingRule && !same(editingRule,questById(id))) throw new Error("另一窗口已修改此委托，请放弃本页待保存的规则后重试。");
        const trustRows = readRows("trust");
        unique(trustRows.map(r => r.npc), "信任门槛发布者");
        const q = {...editingRule, id, category:form.category.value, repeat:form.repeat.checked, remote:form.remote.checked,
            requires:readRows("requires").map(r => r.ref), trust:Object.fromEntries(trustRows.map(r => [r.npc,r.count])),
            objectives:readRows("objectives"), marks:form.marks?.valueAsNumber ?? 0, gain:form.gain?.valueAsNumber ?? 0,
            legacyRep:form.legacyRep?.valueAsNumber ?? 0, items:readRows("items"), reputation:readRows("reputation"),
            unlock:readRows("unlock").map(r => r.ref)};
        if (newId !== id) q.exportId = newId;
        else delete q.exportId;
        if (fields(q).some(([f]) => langs.some(l => Object.hasOwn(packs[l].labels, newId.toLowerCase() + "." + f.toLowerCase()))))
            throw new Error("委托 ID 与已有的界面翻译键冲突，请换一个。");
        if (!q.objectives.length) throw new Error("请至少添加一个任务目标。");
        unique(q.objectives.map(o => o.id.toLowerCase()),"目标 ID");
        unique(q.requires,"前置委托");
        unique(q.unlock,"后续委托");
        for (const value of [...q.objectives.map(o => o.target), ...q.items.map(i => i.id), ...q.reputation.map(r => r.faction)]) {
            if (!value || invalidXml.test(value)) throw new Error("目标、物品或阵营标识为空，或含 XML 禁用字符。");
        }
        for (const ref of [...q.requires, ...q.unlock]) {
            if (ref === q.id || !questById(ref)) throw new Error("委托不能引用自身或不存在的委托。");
        }
        if (q.reputation.some(r => r.amount === 0)) throw new Error("阵营声望增减不能为 0。");
        const totals = new Map([[npcs[q.npc].faction.toLowerCase(),q.legacyRep]]);
        for (const r of q.reputation) {
            const faction = r.faction.toLowerCase();
            totals.set(faction,(totals.get(faction) || 0) + r.amount);
        }
        if ([...totals.values()].some(n => n > maxInt || n < -2147483648)) throw new Error("同阵营累计声望超过整数范围。");
        const catalog = creatingRule ? [...quests,q] : quests.map(old => old.id === id ? q : old);
        const accessible = reachable(catalog);
        const lost = [...reachable(quests), ...(creatingRule ? [id] : [])].find(key => !accessible.has(key));
        if (lost) throw new Error("前置或开启关系形成死锁，无法接取 " + (questById(lost) ? title(lost) : lost));
        const textChanges = {zh:{}, en:{}};
        if (creatingRule) {
            for (const field of node.querySelectorAll("[data-field]:not(.goal-copy textarea)"))
                textChanges[lang][field.dataset.field] = field.value;
            if (!textChanges[lang].title.trim() || !textChanges[lang].desc.trim()) throw new Error("请填写中文标题和正文。");
        }
        const idInputs = [...node.querySelectorAll('[data-row="objectives"] input[name="id"]')];
        const baseIds = new Set(original.get(id)?.objectives.map(o => o.id));
        // Snapshot both languages before modifying any key, including when two rows exchange IDs.
        for (const [i,input] of idInputs.entries()) {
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
            for (const [f,value] of Object.entries(textChanges[l])) {
                const k = key(q,f);
                if (value === (packs[l].values[k] ?? "")) delete drafts[l][k];
                else drafts[l][k] = value;
            }
        }
        if (same(original.get(id),q)) delete drafts.rules[id];
        else drafts.rules[id] = q;
        for (const o of editingRule.objectives) {
            if (!q.objectives.some(current => current.id === o.id)) {
                for (const l of langs) delete drafts[l][key(q,"obj." + o.id)];
            }
        }
        quests = catalog;
        quest = q;
        mode = "edit";
        if (!same(editingRule,q)) { completed.clear(); unlocked.clear(); trust = {}; }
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
            $("paper").querySelector(".tag").textContent = categories[q.category];
        }
        return true;
    } catch (error) {
        $("ruleError").textContent = error.message;
        if (report) $("ruleError").scrollIntoView({block:"nearest"});
        return false;
    }
}

function hasRuleChanges(q) {
    return Object.hasOwn(drafts.rules,q.id) || [...q.requires,...q.unlock].some(id => questById(id)?.exportId);
}
function exportRules(file) {
    const bytes = decode(file), patches = [], additions = [];
    for (const q of quests.filter(row => row.file === file.name && hasRuleChanges(row))) {
        const span = file.spans[q.id];
        const fragment = span ? new TextDecoder().decode(bytes.subarray(...span)) : "<Quest/>";
        const text = writeRule(q, fragment).replaceAll("\n", file.newline);
        if (span) patches.push([...span,text]);
        else additions.push("  " + text + file.newline);
    }
    if (additions.length) patches.push([file.insert,file.insert,additions.join(file.newline)]);
    return patchedFile(bytes,patches);
}
function writeRule(stored, fragment) {
    const doc = new DOMParser().parseFromString(fragment,"application/xml");
    const node = doc.documentElement, base = original.get(stored.id);
    const resolve = id => gameId(questById(id));
    const q = {...stored, id:gameId(stored), requires:stored.requires.map(resolve), unlock:stored.unlock.map(resolve)};
    function append(parent, tag, depth) {
        const child = doc.createElement(tag);
        let tail = parent.lastChild;
        if (!tail || tail.nodeType !== Node.TEXT_NODE || tail.textContent.trim()) {
            tail = parent.appendChild(doc.createTextNode("\n" + "  ".repeat(depth-1)));
        }
        parent.insertBefore(doc.createTextNode("\n" + "  ".repeat(depth)),tail);
        parent.insertBefore(child,tail);
        return child;
    }
    function group(tag) { return node.querySelector(":scope > " + tag) || append(node,tag,2); }
    function rows(parent, selector, tag, values) {
        const matching = () => [...parent.children].filter(n => selector === "*" || n.tagName === selector);
        const remaining = matching(), ordered = [];
        // Match IDs first to retain attributes and comments on surviving objectives/items.
        for (const value of values) {
            const identity = ["id","npc","faction"].find(k => k in value);
            const index = remaining.findIndex(el => el.getAttribute(identity) === String(value.sourceId ?? value[identity]));
            const el = index >= 0 ? remaining.splice(index,1)[0] : append(parent,tag,3);
            for (const [attr,v] of Object.entries(value)) {
                if (attr !== "sourceId") el.setAttribute(attr,v);
            }
            ordered.push(el);
        }
        for (const el of remaining) {
            const previous = el.previousSibling;
            if (previous?.nodeType === Node.TEXT_NODE && !previous.textContent.trim()) previous.remove();
            el.remove();
        }
        // A removed and re-added ID may now occupy a different position in the form.
        const slots = matching();
        if (slots.some((el,i) => el !== ordered[i])) {
            const markers = slots.map(el => {
                const marker = doc.createComment("");
                el.replaceWith(marker);
                return marker;
            });
            markers.forEach((marker,i) => marker.replaceWith(ordered[i]));
        }
    }
    for (const [attr,prop] of Object.entries({id:"id",npc:"npc",category:"category",repeatable:"repeat",allowRemoteTurnIn:"remote"})) {
        if (!base || q[prop] !== base[prop]) node.setAttribute(attr,q[prop]);
    }
    if (!same(q.requires,base?.requires) && (q.requires.length || base?.requires.length))
        rows(group("Prerequisites"),"RequireQuest","RequireQuest",q.requires.map((id,i) => ({id, sourceId:stored.requires[i]})));
    if (!same(q.trust,base?.trust) && (Object.keys(q.trust).length || Object.keys(base?.trust || {}).length))
        rows(group("Prerequisites"),"RequireTrust","RequireTrust",Object.entries(q.trust).map(([npc,count]) => ({npc,count})));
    if (!same(q.objectives,base?.objectives)) rows(group("Objectives"),"*","Objective",q.objectives);
    for (const [attr,prop] of Object.entries({marks:"marks",trust:"gain",reputation:"legacyRep",unlock:"unlock"})) {
        if (same(q[prop],base?.[prop])) continue;
        const value = prop === "unlock" ? q.unlock.join(",") : q[prop];
        if (value) group("Rewards").setAttribute(attr,value);
        else node.querySelector("Rewards")?.removeAttribute(attr);
    }
    for (const [tag,prop] of [["Reputation","reputation"],["Item","items"]]) {
        if (!same(q[prop],base?.[prop]) && (q[prop].length || base?.[prop].length))
            rows(group("Rewards"),tag,tag,q[prop]);
    }
    return new XMLSerializer().serializeToString(node);
}
