const catalog = JSON.parse($("targetCatalog").textContent);
const targetIndex = Object.fromEntries(Object.entries(catalog.groups).map(([type, rows]) =>
    [type, new Map(rows.map(r => [r.id.toLowerCase(), r]))]));
const pickerOrder = new Intl.Collator("zh-CN", {numeric:true});

function targetName(type, id) {
    const lookupType = type === "LocationAppend" ? "ReachLocation" : type;
    const key = id?.trim().toLowerCase();
    return targetIndex[lookupType]?.get(key)?.name || (lookupType === "Faction" && packs.zh.labels["faction." + key]) || "";
}
function pickerField(type, labeledControl) {
    return '<div class="target-field" data-type="' + escape(type) + '">' + labeledControl +
        '<button type="button" data-find-target aria-expanded="false">查找</button></div>';
}
function targetField(caption, field, value, type) {
    return pickerField(type, label(caption + ' <small>' + escape(targetName(type, value)) + '</small>',
        textInput(field, value || "", 'autocomplete="off"')));
}
function questCandidates(select) {
    return Array.from(select.options, o => questById(o.value)).filter(Boolean).map(q => {
        const id = gameId(q), publisher = npcName(q.npc, "zh");
        const terms = [id, get(q,"title","zh"), get(q,"title","en"), publisher, q.npc,
            npcName(q.npc, "en")].join(" ").toLowerCase();
        return {id, value:q.id, name:title(q.id), categories:[publisher], source:q.npc, terms};
    });
}
function candidateRows(rawType) {
    const type = rawType === "LocationAppend" ? "ReachLocation" : rawType;
    const used = new Map();
    function markUsed(id) {
        if (!id) return;
        const key = id.toLowerCase();
        if (!used.has(key)) used.set(key, {id, hints:new Set()});
    }
    if (type === "Faction") Object.values(npcs).forEach(n => markUsed(n.faction));
    if (type === "NpcIdent") Object.values(npcs).forEach(n => markUsed(n.npcIdentifier));
    if (type === "NpcTag") Object.values(npcs).forEach(n => (n.tags || "").split(",").forEach(t => markUsed(t.trim())));
    for (const q of quests) {
        for (const o of q.objectives) {
            if (o.type !== type) continue;
            const key = type === "Custom" ? o.target : o.target.toLowerCase();
            const entry = used.get(key) || {id:o.target, hints:new Set()};
            const hint = get(q, "obj." + o.id, "zh");
            if (hint) entry.hints.add(hint);
            used.set(key, entry);
        }
        if (type === "DeliverItem") {
            for (const i of q.items) markUsed(i.id);
            for (const i of q.onAccept || []) markUsed(i.id);
        } else if (type === "Faction") {
            for (const r of q.reputation) markUsed(r.faction);
        }
    }
    const index = new Map(targetIndex[type] || []);
    for (const [key, {id}] of used) {
        if (!index.has(key)) index.set(key, {id, name:targetName(type, id),
            categories:[type === "Faction" ? "委托阵营" : (types[type] || "已使用") + "目标"], source:"委托"});
    }
    return [...index.entries()].map(([id, row]) => {
        const hints = [...(used.get(id)?.hints || [])];
        const terms = [id, row.name, row.source, ...row.categories, ...hints].join(" ").toLowerCase();
        return {...row, used:used.has(id), hint:hints[0], terms};
    }).sort((a,b) => Number(b.used) - Number(a.used) ||
        pickerOrder.compare(a.name || a.id, b.name || b.id) || pickerOrder.compare(a.id,b.id));
}
function closePicker(panel, focus = false) {
    const button = panel.closest(".rule-row").querySelector("[data-find-target]");
    panel.remove();
    button.setAttribute("aria-expanded", "false");
    button.removeAttribute("aria-controls");
    if (focus) button.focus();
}
function openPicker(button) {
    const previous = $("targetPicker");
    if (previous) {
        const sameRow = previous.parentElement.contains(button);
        closePicker(previous);
        if (sameRow) return;
    }
    const row = button.closest(".rule-row");
    const type = button.closest(".target-field").dataset.type;
    const isQuest = type === "Quest";
    const isAppend = type === "LocationAppend" || type === "NpcTag";
    const subject = isQuest ? "委托" : type === "Faction" ? "阵营" : type === "NpcIdent" ? "NPC 标识"
        : type === "NpcTag" ? "NPC 标签" : type === "CompleteMission" ? "航道任务" : "目标";
    const groupBy = isQuest ? "发布者" : "分类";
    const prompt = isQuest ? "搜索委托名称、ID 或发布者" : "搜索中文名、标识或分类";
    const input = row.querySelector(".target-field [name]");
    const rows = isQuest ? questCandidates(input) : candidateRows(type);
    const choices = [...new Set(rows.flatMap(r => r.categories))].sort(pickerOrder.compare);
    const panel = document.createElement("section");
    panel.id = "targetPicker";
    panel.className = "target-picker";
    panel.setAttribute("aria-label", (types[type] || "") + subject + "目录");
    panel.innerHTML = '<div class="picker-filters"><input type="search" aria-label="搜索' + subject + '" placeholder="' + prompt + '">' +
        '<select aria-label="筛选' + groupBy + '">' + option("", "全部" + groupBy, "") + choices.map(c => option(c,c)).join("") +
        '</select></div><div class="picker-scroll"><table><thead><tr>' + (isQuest ? '' : '<th scope="col" class="icon-column">缩略图</th>') +
        '<th scope="col">' + (isQuest ? '委托名称 / ID' : '名称 / 标识') + '</th><th scope="col">' + groupBy +
        '</th></tr></thead><tbody></tbody></table></div><div class="picker-footer">' +
        '<span role="status"></span><button type="button" data-page="-1" aria-label="上一页">上一页</button>' +
        '<button type="button" data-page="1" aria-label="下一页">下一页</button></div>';
    row.append(panel);
    button.setAttribute("aria-expanded", "true");
    button.setAttribute("aria-controls", panel.id);
    const search = panel.querySelector("input"), category = panel.querySelector("select");
    let page = 0;
    const pageSize = 20;
    function draw() {
        const query = search.value.trim().toLowerCase();
        const terms = query.split(/\s+/).filter(Boolean);
        const matches = rows.filter(r => (!category.value || r.categories.includes(category.value)) &&
            terms.every(t => r.terms.includes(t)));
        const exact = r => r.id.toLowerCase() === query || r.name.toLowerCase() === query;
        if (query) matches.sort((a,b) => Number(exact(b)) - Number(exact(a)));
        const start = page * pageSize;
        const current = input.value.trim();
        const currentList = isAppend ? current.split(",").map(s => s.trim().toLowerCase()).filter(Boolean) : [];
        panel.querySelector("tbody").innerHTML = matches.slice(start, start + pageSize).map(r => {
            const image = r.image == null ? '<span class="no-icon" title="无独立图标">—</span>' :
                '<img alt="" width="42" height="36" src="data:image/webp;base64,' + catalog.images[r.image] + '">';
            const value = r.value ?? r.id;
            const selected = isAppend
                ? currentList.includes(value.toLowerCase())
                : (type === "Custom" || isQuest ? value === current : value.toLowerCase() === current.toLowerCase());
            return '<tr data-pick="' + escape(value) + '"' + (selected ? ' class="is-picked"' : '') + '>' +
                (isQuest ? '' : '<td>' + image + '</td>') + '<td><button type="button" class="pick-name" aria-label="选用 ' + escape([r.name, r.id].filter(Boolean).join(" ")) + '">' +
                escape(r.name || r.hint || r.id) + '</button>' + (r.name || r.hint ? '<code>' + escape(r.id) + '</code>' : '') +
                '</td><td>' + escape(r.categories.join(" / ")) + '<small>' + escape(r.source) + '</small></td></tr>';
        }).join("") || '<tr><td colspan="' + (isQuest ? 2 : 3) + '" class="picker-empty">没有匹配的' + subject +
            (isQuest ? '。' : '，可在标识栏直接填写。') + '</td></tr>';
        panel.querySelector('[role="status"]').textContent = matches.length ?
            (start + 1) + '–' + Math.min(start + pageSize, matches.length) + ' / ' + matches.length + ' 项' : '0 项';
        panel.querySelector('[data-page="-1"]').disabled = !page;
        panel.querySelector('[data-page="1"]').disabled = start + pageSize >= matches.length;
        panel.querySelector(".picker-scroll").scrollTop = 0;
    }
    function filter() { page = 0; draw(); }
    search.addEventListener("input", filter);
    category.addEventListener("change", filter);
    panel.addEventListener("keydown", e => {
        if (e.isComposing) return;
        if (e.key === "Escape") { e.preventDefault(); closePicker(panel, true); }
        if (e.key === "Enter" && e.target === search) {
            e.preventDefault();
            panel.querySelector(".pick-name")?.focus();
        }
    });
    panel.addEventListener("click", e => {
        const move = e.target.closest("[data-page]");
        if (move) { page += Number(move.dataset.page); draw(); return; }
        const choice = e.target.closest("[data-pick]");
        if (!choice) return;
        const picked = choice.dataset.pick;
        if (isAppend) {
            const list = input.value.split(",").map(s => s.trim()).filter(Boolean);
            const idx = list.findIndex(s => s.toLowerCase() === picked.toLowerCase());
            if (idx >= 0) list.splice(idx, 1);
            else if (picked !== "*") list.push(picked);
            input.value = list.join(",");
            input.dispatchEvent(new Event("input", {bubbles: true}));
            draw();
            return;
        }
        closePicker(panel, true);
        if (choice.classList.contains("is-picked")) return;
        input.value = picked;
        input.dispatchEvent(new Event("input", {bubbles:true}));
    });
    draw();
    search.focus();
}
$("paper").addEventListener("click", e => {
    const button = e.target.closest("[data-find-target]");
    if (button) openPicker(button);
});
$("paper").addEventListener("input", e => {
    const row = e.target.closest(".rule-row");
    if (!row || (!e.target.closest(".target-field") && e.target.name !== "type")) return;
    const panel = row.querySelector(".target-picker");
    if (panel) closePicker(panel);
    if (e.target.name === "ref") return;
    const field = row.querySelector(".target-field");
    if (!field) return;
    if (e.target.name === "type") field.dataset.type = e.target.value;
    const hint = field.querySelector("small");
    const ctrl = field.querySelector("input");
    if (hint && ctrl) hint.textContent = targetName(field.dataset.type, ctrl.value);
});
