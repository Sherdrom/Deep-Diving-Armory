// Publisher (NPC) editor and XML exporter for Quests/npcs.xml + optional outpost spawn configs.
let editingNpc = false, creatingNpc = false, pendingNpc = false;

const npcJobChoices = [
    ["securityofficer", "安全官 (securityofficer)"],
    ["captain", "舰长 (captain)"],
    ["mechanic", "机修工 (mechanic)"],
    ["engineer", "工程师 (engineer)"],
    ["medicaldoctor", "医生 (medicaldoctor)"],
    ["watchman", "守望者 (watchman)"],
    ["assistant", "助手 (assistant)"]
];
const npcLocationPresets = {
    all_friendly: "deep_mobile_city_typhoon,outpost,city,research,military,mine,colony,settlement,construction,camp,base,blockade,survey,extraction,study,lab,clinic,hospital,surgery,hydroponics,biosphere,nourishment,factory,shipyard,fusion,MilitaryForces,HuskChurch,SinkingCircus",
    typhoon: "deep_mobile_city_typhoon",
    major_ports: "deep_mobile_city_typhoon,city,military,outpost,colony,settlement,base",
    research: "research,city,deep_mobile_city_typhoon,study,lab,clinic,hospital"
};

function defaultSpawnConfig(npcId, npcIdent) {
    return {
        enabled: false,
        npcIdentifier: npcIdent || ("dda_npc_" + (npcId || "custom")),
        job: "securityofficer",
        healthmultiplier: 5,
        gender: "",
        gear: [],
        locationtype: npcLocationPresets.all_friendly,
        eventFaction: "",
        targetmoduletags: "admin,adminmodule",
        godMode: false,
        eventId: "dda_quest_event_" + (npcId || "custom"),
        setId: "dda_quest_set_" + (npcId || "custom")
    };
}

function gearRow(itemId = "") {
    return '<div class="rule-row" data-row="npcGear">' +
        targetField("穿戴装备", "gearId", itemId, "DeliverItem") +
        '<button type="button" data-remove aria-label="移除此装备">移除</button></div>';
}

function npcEditor() {
    const npc = creatingNpc
        ? {id: "", npcIdentifier: "", tags: "", texture: "%ModDir%/Missions/icon/pigcat.png", sourcerect: "", color: "#D2B682", faction: "location"}
        : npcs[currentNpc];
    const sp = creatingNpc
        ? defaultSpawnConfig("", "")
        : (npcSpawns[npc.id] ? {...npcSpawns[npc.id]} : defaultSpawnConfig(npc.id, npc.npcIdentifier));
    const zhName = creatingNpc ? "" : npcText(npc.id, "name", "zh");
    const enName = creatingNpc ? "" : npcText(npc.id, "name", "en");
    const zhRole = creatingNpc ? "" : npcText(npc.id, "role", "zh");
    const enRole = creatingNpc ? "" : npcText(npc.id, "role", "en");
    const zhOrg = creatingNpc ? "" : npcText(npc.id, "faction", "zh");
    const enOrg = creatingNpc ? "" : npcText(npc.id, "faction", "en");
    const zhLoc = creatingNpc ? "" : npcText(npc.id, "location", "zh");
    const enLoc = creatingNpc ? "" : npcText(npc.id, "location", "en");
    const hexColor = /^#[0-9a-fA-F]{6}$/.test(npc.color || "") ? npc.color : "#D2B682";
    const texChoices = [["", "自定义路径（下方填写）"], ...Object.keys(textures).map(t => [t, t.replace("%ModDir%/", "")])];
    const canDelete = !creatingNpc && !originalNpcs.has(npc.id) && !quests.some(q => q.npc === npc.id);
    const hasAssets = Boolean(npcAssets?.questNpcsFile && npcAssets?.questEventsFile);

    return '<form id="npcForm">' +
        '<div class="npc-portrait-bar" id="npcPreviewBar" style="--npc-preview-color:' + escape(hexColor) + '">' +
        '<canvas id="npcPortraitPreview" width="100" height="80" aria-hidden="true"></canvas>' +
        '<div class="npc-portrait-meta"><strong id="npcPreviewName">' + escape(zhName || "新发布者") + '</strong>' +
        '<small id="npcPreviewSub">' + escape([zhRole || "头衔未填", npc.id || "id 未填"].join(" · ")) + '</small></div></div>' +

        '<fieldset><legend>发布者基础配置（Quests/npcs.xml）</legend>' +
        '<div class="rule-grid">' +
        label("发布者 ID", '<input name="npcId" required pattern="[A-Za-z0-9_]+" value="' + escape(npc.id) + '"' +
            (creatingNpc ? ' placeholder="例如 mechanic_lin"' : ' readonly') + '>', true) +
        '</div>' +
        '<div class="rule-row npc-inline">' + targetField("默认阵营（faction）", "faction", npc.faction || "location", "Faction") + '</div>' +
        '<div class="rule-row npc-inline">' +
        pickerField("NpcIdent", label('NPC 标识（npcIdentifier） <small>' + escape(targetName("NpcIdent", npc.npcIdentifier)) + '</small>',
            '<input name="npcIdentifier" value="' + escape(npc.npcIdentifier || "") + '" placeholder="如 dda_npc_xxx 或 merchantcity" autocomplete="off">')) +
        '</div>' +
        '<div class="rule-row npc-inline">' +
        pickerField("NpcTag", label('NPC 标签（tags，逗号分隔） <small>' + escape(targetName("NpcTag", npc.tags)) + '</small>',
            '<input name="tags" value="' + escape(npc.tags || "") + '" placeholder="与 npcIdentifier 至少填一个" autocomplete="off">')) +
        '</div>' +
        '<div class="rule-grid">' +
        label("主题强调色（color）", '<div class="color-pair"><input name="colorPicker" type="color" value="' + escape(hexColor) + '">' +
            '<input name="color" type="text" value="' + escape(npc.color || hexColor) + '" placeholder="#D2B682"></div>') +
        label("内置贴图预设", optionalSelectField("texturePreset", texChoices, Object.hasOwn(textures, npc.texture) ? npc.texture : "")) +
        '</div>' +
        '<div class="rule-grid">' +
        label("头像贴图路径（texture）", '<input name="texture" value="' + escape(npc.texture || "") + '" placeholder="%ModDir%/Missions/icon/pigcat.png">', true) +
        label("裁剪区域（sourcerect）", '<input name="sourcerect" value="' + escape(npc.sourcerect || "") + '" placeholder="x,y,w,h（留空用整图）">') +
        '</div>' +
        '<p class="field-hint">可选择本地图片仅作离线预览：<input id="localTextureFile" type="file" accept="image/png,image/webp,image/jpeg">（实际路径仍按上方 %ModDir%/... 写入）</p>' +
        '</fieldset>' +

        '<fieldset><legend>双语显示文案（text/ChineseQuests.xml &amp; EnglishQuests.xml）</legend>' +
        '<div class="rule-grid">' +
        label("中文名称 *", textInput("zhName", zhName, 'placeholder="例如：老林"')) +
        label("英文名称（留空暂用中文）", '<input name="enName" value="' + escape(enName) + '" placeholder="e.g. Old Lin">') +
        '</div><div class="rule-grid">' +
        label("中文头衔 *", textInput("zhRole", zhRole, 'placeholder="例如：船坞机修长"')) +
        label("英文头衔（留空暂用中文）", '<input name="enRole" value="' + escape(enRole) + '" placeholder="e.g. Dock Chief Mechanic">') +
        '</div><div class="rule-grid">' +
        label("中文所属组织", '<input name="zhOrg" value="' + escape(zhOrg) + '" placeholder="例如：独立船坞">') +
        label("英文所属组织", '<input name="enOrg" value="' + escape(enOrg) + '" placeholder="e.g. Independent Dockyard">') +
        '</div><div class="rule-grid">' +
        label("中文默认地点", '<input name="zhLoc" value="' + escape(zhLoc) + '" placeholder="例如：前哨站 · 行政区">') +
        label("英文默认地点", '<input name="enLoc" value="' + escape(enLoc) + '" placeholder="e.g. Outpost · Admin">') +
        '</div></fieldset>' +

        (hasAssets ? '<fieldset><legend>独立前哨 NPC 刷新配置（可选：NPC/QuestNpcs.xml + Missions/quest_npcs_event.xml）</legend>' +
        '<div class="rule-grid"><label><input name="spawnEnabled" type="checkbox"' + (sp.enabled ? ' checked' : '') +
        (!creatingNpc && originalSpawns.has(npc.id) ? ' disabled' : '') +
        '> 在前哨站自动刷出该独立 NPC（按 E 直开委托界面，带绿色追踪图标）</label></div>' +
        '<p class="field-hint">若绑定游戏里已有的原版/模组 NPC（如 merchantcity、outpostmanager），请不要勾选此项。</p>' +
        '<div id="npcSpawnPanel"' + (sp.enabled ? '' : ' hidden') + '>' +
        '<div class="rule-grid">' +
        label("角色职业（job）", optionalSelectField("job", npcJobChoices, sp.job || "securityofficer")) +
        label("性别（gender）", optionalSelectField("gender", [["", "随机"], ["male", "男 (male)"], ["female", "女 (female)"]], sp.gender || "")) +
        label("生命倍率", '<input name="healthmultiplier" type="number" min="0.5" max="100" step="0.5" value="' + escape(sp.healthmultiplier ?? 5) + '">') +
        '</div><div class="rule-grid">' +
        label("生成模块标签（targetmoduletags）", '<input name="targetmoduletags" value="' + escape(sp.targetmoduletags || "") + '" placeholder="admin,adminmodule（留空全站随机）">', true) +
        label("限定站点阵营", optionalSelectField("eventFaction", [["", "不限阵营"], ["coalition", "仅木卫二联盟"], ["separatists", "仅木星分离派"]], sp.eventFaction || "")) +
        '</div>' +
        '<div class="rule-grid"><label><input name="godMode" type="checkbox"' + (sp.godMode ? ' checked' : '') + '> 开启无敌保护（不勾选则可被击杀并扣信任度）</label></div>' +
        '<div class="preset-chips"><span>站点预设：</span>' +
        '<button type="button" data-loc-preset="all_friendly">全部友好前哨</button>' +
        '<button type="button" data-loc-preset="typhoon">仅台风移动城市</button>' +
        '<button type="button" data-loc-preset="major_ports">城市/军事/前哨</button>' +
        '<button type="button" data-loc-preset="research">科研站与城市</button></div>' +
        '<div class="rule-row npc-inline">' +
        pickerField("LocationAppend", label("刷出站点类型（locationtype，逗号分隔）",
            '<input name="locationtype" value="' + escape(sp.locationtype || "") + '" placeholder="outpost,city,deep_mobile_city_typhoon">')) +
        '</div>' +
        '<div class="rows" id="npcGearRows">' + (sp.gear || []).map(id => gearRow(id)).join("") + '</div>' +
        '<button type="button" data-add="npcGear">＋ 添加穿戴服装/装备</button>' +
        '<p class="field-hint">默认自带身份证、耳机与含氧气罐的潜水呼吸面罩；上方仅需添加额外服装或配饰。</p>' +
        '</div></fieldset>' : '') +

        '<div class="rule-footer split-footer">' +
        '<p id="npcError" role="alert" class="warn"></p>' +
        (canDelete ? '<button type="button" id="deleteDraftNpc" class="danger-btn">删除此草稿 NPC</button>' : '') +
        '<button type="button" id="cancelNpc">取消</button>' +
        '<button class="primary" type="submit">' + (creatingNpc ? "创建 NPC" : "保存发布者") + '</button>' +
        '</div></form>';
}

function npcSidebar() {
    const isNew = creatingNpc;
    $("context").innerHTML = '<section><h2>' + (isNew ? "添加新发布者" : "编辑发布者") + '</h2>' +
        '<p>' + (isNew
            ? "新建后将立即出现在左侧「任务发布者」列表中，并可为其新建委托。"
            : "修改会同步反映到左侧目录、所有引用该发布者的委托与玩家预览。") + '</p></section>' +
        '<section><h2>关联文件</h2><ul>' +
        '<li><code>Quests/npcs.xml</code>（必选）</li>' +
        '<li><code>text/ChineseQuests.xml</code> 与 <code>EnglishQuests.xml</code></li>' +
        '<li>勾选刷出配置时同步更新 <code>NPC/QuestNpcs.xml</code> 与 <code>Missions/quest_npcs_event.xml</code></li>' +
        '</ul></section>';
}

function bindNpcPreview() {
    const form = $("npcForm");
    if (!form) return;
    function refreshPreview() {
        const color = form.elements.color.value.trim() || "#D2B682";
        $("npcPreviewBar").style.setProperty("--npc-preview-color", color);
        $("npcPreviewName").textContent = form.elements.zhName.value.trim() || "新发布者";
        $("npcPreviewSub").textContent = [
            form.elements.zhRole.value.trim() || "头衔未填",
            form.elements.npcId.value.trim() || "id 未填"
        ].join(" · ");
        drawPortrait($("npcPortraitPreview"), {
            texture: form.elements.texture.value.trim(),
            sourcerect: form.elements.sourcerect.value.trim()
        });
    }
    refreshPreview();
    form.addEventListener("input", e => {
        if (e.target.closest(".target-picker")) return;
        pendingNpc = true;
        showSave();
        if (e.target.name === "colorPicker") form.elements.color.value = e.target.value.toUpperCase();
        else if (e.target.name === "color" && /^#[0-9a-fA-F]{6}$/.test(e.target.value.trim()))
            form.elements.colorPicker.value = e.target.value.trim();
        else if (e.target.name === "npcId" && creatingNpc && form.elements.spawnEnabled?.checked) {
            const cur = form.elements.npcIdentifier.value.trim();
            if (!cur || cur.startsWith("dda_npc_")) form.elements.npcIdentifier.value = "dda_npc_" + e.target.value.trim();
        }
        refreshPreview();
    });
    form.addEventListener("change", e => {
        if (e.target.name === "texturePreset" && e.target.value) {
            form.elements.texture.value = e.target.value;
            pendingNpc = true;
            showSave();
            refreshPreview();
        } else if (e.target.name === "spawnEnabled") {
            $("npcSpawnPanel").hidden = !e.target.checked;
            if (e.target.checked && !form.elements.npcIdentifier.value.trim()) {
                const nid = form.elements.npcId.value.trim();
                if (nid) form.elements.npcIdentifier.value = "dda_npc_" + nid;
            }
            pendingNpc = true;
            showSave();
        } else if (e.target.id === "localTextureFile" && e.target.files?.[0]) {
            const reader = new FileReader();
            reader.onload = () => {
                const keyPath = form.elements.texture.value.trim() || ("%ModDir%/Missions/icon/" + e.target.files[0].name);
                form.elements.texture.value = keyPath;
                localTextures[keyPath] = reader.result;
                shownPortraitKey = "";
                refreshPreview();
            };
            reader.readAsDataURL(e.target.files[0]);
        }
    });
}

$("newNpc").onclick = () => {
    if (editingNpc && creatingNpc) return;
    if (!flushActiveForms()) return;
    creatingRule = false;
    editingNpc = true;
    creatingNpc = true;
    pendingNpc = false;
    render();
    $("npcForm")?.elements.npcId.focus({preventScroll: true});
    $("paper").scrollIntoView({block: "start"});
};

$("editNpc").onclick = () => {
    if (!currentNpc || (editingNpc && !creatingNpc)) return;
    if (!flushActiveForms()) return;
    creatingRule = false;
    editingNpc = true;
    creatingNpc = false;
    pendingNpc = false;
    render();
    $("paper").scrollIntoView({block: "start"});
};

$("paper").addEventListener("click", e => {
    if (!e.target.closest("#npcForm")) return;
    if (e.target.id === "cancelNpc") {
        editingNpc = false;
        creatingNpc = false;
        pendingNpc = false;
        render();
    } else if (e.target.id === "deleteDraftNpc") {
        const id = currentNpc;
        if (originalNpcs.has(id) || quests.some(q => q.npc === id)) return;
        const oldIdent = npcs[id]?.npcIdentifier;
        delete drafts.npcs[id];
        delete drafts.npcSpawns[id];
        for (const l of langs) {
            for (const f of ["name", "role", "faction", "location"]) delete drafts[l][npcTextKey(id, f)];
            if (oldIdent) delete drafts[l][charNameKey(oldIdent)];
        }
        editingNpc = false;
        creatingNpc = false;
        pendingNpc = false;
        persist();
        restore();
        render();
    } else if (e.target.dataset.add === "npcGear") {
        $("npcGearRows").insertAdjacentHTML("beforeend", gearRow());
        pendingNpc = true;
        showSave();
    } else if (e.target.hasAttribute("data-remove")) {
        e.target.closest(".rule-row").remove();
        pendingNpc = true;
        showSave();
    } else if (e.target.dataset.locPreset) {
        const input = $("npcForm").elements.locationtype;
        input.value = npcLocationPresets[e.target.dataset.locPreset] || "";
        pendingNpc = true;
        showSave();
    }
});

$("paper").addEventListener("submit", e => {
    if (e.target.getAttribute("id") !== "npcForm") return;
    e.preventDefault();
    flushNpc(true);
});

function setTextDraft(l, k, val) {
    if (val === (packs[l].values[k] ?? "")) delete drafts[l][k];
    else drafts[l][k] = val;
}

function flushNpc(report = true) {
    if (!editingNpc) return true;
    const node = $("npcForm");
    if (!node) return true;
    if (!pendingNpc && !creatingNpc) return true;
    if (!(report ? node.reportValidity() : node.checkValidity())) {
        $("npcError").textContent = "请补全标记的必填字段。";
        return false;
    }
    const f = node.elements;
    try {
        if (saved) restore();
        const id = f.npcId.value.trim();
        if (!/^[A-Za-z0-9_]+$/.test(id)) throw new Error("发布者 ID 仅支持字母、数字和下划线。");
        if (creatingNpc && (Object.keys(npcs).some(k => k.toLowerCase() === id.toLowerCase()) || id in Object.prototype))
            throw new Error("发布者 ID 已被使用，请换一个。");
        const npcIdentifier = f.npcIdentifier.value.trim();
        const tags = f.tags.value.trim();
        const faction = f.faction.value.trim();
        const texture = f.texture.value.trim();
        const sourcerect = f.sourcerect.value.trim();
        const color = f.color.value.trim();
        if (!npcIdentifier && !tags) throw new Error("NPC 标识（npcIdentifier）与标签（tags）至少填写一个。");
        if (!faction || invalidXml.test(faction)) throw new Error("请填写有效的默认阵营。");
        if (sourcerect) {
            const parts = sourcerect.split(",").map(s => s.trim());
            const nums = parts.map(Number);
            if (parts.length !== 4 || nums.some(n => !Number.isInteger(n)) || nums[2] <= 0 || nums[3] <= 0)
                throw new Error("裁剪区域（sourcerect）格式应为 4 个整数 x,y,w,h，且宽和高必须大于 0。");
        }
        const texts = {
            zh: {name: f.zhName.value.trim(), role: f.zhRole.value.trim(), faction: f.zhOrg.value.trim(), location: f.zhLoc.value.trim()},
            en: {name: f.enName.value.trim(), role: f.enRole.value.trim(), faction: f.enOrg.value.trim(), location: f.enLoc.value.trim()}
        };
        if (!texts.zh.name || !texts.zh.role) throw new Error("请填写发布者的中文名称和中文头衔。");
        for (const v of [npcIdentifier, tags, texture, color, ...Object.values(texts.zh), ...Object.values(texts.en)]) {
            if (invalidXml.test(v)) throw new Error("字段中含有 XML 禁用字符。");
        }
        const npcObj = {id, npcIdentifier, tags, texture, sourcerect, color, faction};
        if (same(originalNpcs.get(id), npcObj)) delete drafts.npcs[id];
        else drafts.npcs[id] = npcObj;

        for (const l of langs) {
            for (const field of ["name", "role", "faction", "location"]) {
                const k = npcTextKey(id, field);
                if (creatingNpc && l === "en" && !texts.en[field] && (k in packs.en.values)) delete drafts.en[k];
                else setTextDraft(l, k, texts[l][field]);
            }
        }

        if (f.spawnEnabled) {
            const prevSpawn = originalSpawns.get(id);
            if (f.spawnEnabled.checked) {
                if (!npcIdentifier || !/^[A-Za-z0-9_]+$/.test(npcIdentifier))
                    throw new Error("启用独立刷出配置时，NPC 标识（npcIdentifier）必填且仅含字母、数字或下划线。");
                const locTypes = f.locationtype.value.trim();
                if (!locTypes) throw new Error("启用独立刷出配置时，请至少填写一个刷出站点类型（locationtype）。");
                const hp = Number(f.healthmultiplier.value);
                if (!Number.isFinite(hp) || hp <= 0) throw new Error("生命倍率必须大于 0。");
                const gear = [...node.querySelectorAll('[data-row="npcGear"] input[name="gearId"]')]
                    .map(i => i.value.trim()).filter(Boolean);
                if (gear.some(g => invalidXml.test(g))) throw new Error("装备标识含 XML 禁用字符。");
                const spObj = {
                    enabled: true,
                    npcIdentifier,
                    job: f.job.value,
                    healthmultiplier: hp,
                    gender: f.gender.value,
                    gear,
                    locationtype: locTypes,
                    eventFaction: f.eventFaction.value,
                    targetmoduletags: f.targetmoduletags.value.trim(),
                    godMode: f.godMode.checked,
                    eventId: prevSpawn?.eventId || ("dda_quest_event_" + id),
                    setId: prevSpawn?.setId || ("dda_quest_set_" + id)
                };
                if (same(prevSpawn, spObj)) delete drafts.npcSpawns[id];
                else drafts.npcSpawns[id] = spObj;
                setTextDraft("zh", charNameKey(npcIdentifier), texts.zh.name);
                setTextDraft("en", charNameKey(npcIdentifier), texts.en.name || texts.zh.name);
            } else if (!prevSpawn) {
                delete drafts.npcSpawns[id];
            }
        }

        persist();
        restore();
        currentNpc = id;
        quest = quests.find(q => q.npc === id) || null;
        editingNpc = false;
        creatingNpc = false;
        pendingNpc = false;
        shownPortraitKey = "";
        render();
        return true;
    } catch (error) {
        $("npcError").textContent = error.message;
        if (report) $("npcError").scrollIntoView({block: "nearest"});
        return false;
    }
}

function hasNpcChange(id) {
    return Object.hasOwn(drafts.npcs, id) && !same(originalNpcs.get(id), npcs[id]);
}
function hasNpcFileChanges() {
    return Object.keys(npcs).some(hasNpcChange);
}
function hasSpawnChange(id) {
    return Object.hasOwn(drafts.npcSpawns, id) && Boolean(npcSpawns[id]?.enabled) && !same(originalSpawns.get(id), npcSpawns[id]);
}
function hasSpawnNpcChanges() {
    return Boolean(npcAssets?.questNpcsFile) && Object.keys(npcSpawns).some(hasSpawnChange);
}
function hasSpawnEventChanges() {
    return Boolean(npcAssets?.questEventsFile) && Object.keys(npcSpawns).some(hasSpawnChange);
}

function formatNpcElement(npc) {
    const attrs = [["id", npc.id]];
    if (npc.npcIdentifier) attrs.push(["npcIdentifier", npc.npcIdentifier]);
    if (npc.tags) attrs.push(["tags", npc.tags]);
    if (npc.texture) attrs.push(["texture", npc.texture]);
    if (npc.sourcerect) attrs.push(["sourcerect", npc.sourcerect]);
    if (npc.color) attrs.push(["color", npc.color]);
    attrs.push(["faction", npc.faction]);
    return "<Npc " + attrs.map(([k, v]) => k + '="' + escape(v) + '"').join(" ") + " />";
}

function exportNpcsFile() {
    const bytes = decode(npcFile), patches = [], additions = [];
    for (const [id, npc] of Object.entries(npcs)) {
        if (!hasNpcChange(id)) continue;
        const text = formatNpcElement(npc);
        const span = npcFile.spans[id];
        if (span) patches.push([...span, text]);
        else additions.push("  " + text + npcFile.newline);
    }
    if (additions.length) patches.push([npcFile.insert, npcFile.insert, additions.join("")]);
    return patchedFile(bytes, patches);
}

function formatQuestNpcPrefab(id, sp, nl) {
    const lines = [
        '<npc identifier="' + escape(sp.npcIdentifier) + '" job="' + escape(sp.job) +
            '" tags="dda_quest_npc,' + escape(sp.npcIdentifier) + '" healthmultiplier="' + escape(sp.healthmultiplier) +
            '" behavior="StayInHull">'
    ];
    if (sp.gender) {
        lines.push('      <Character speciesname="human" gender="' + escape(sp.gender) + '">');
        lines.push('        <Job identifier="' + escape(sp.job) + '" />');
        lines.push('      </Character>');
    }
    lines.push('      <ItemSet commonness="1">');
    lines.push('        <Item identifier="idcard" equip="true" />');
    lines.push('        <Item identifier="headset" equip="true" />');
    for (const item of sp.gear || []) {
        lines.push('        <Item identifier="' + escape(item) + '" equip="true" />');
    }
    lines.push('        <Item identifier="divingmask">');
    lines.push('          <Item identifier="oxygentank" />');
    lines.push('        </Item>');
    lines.push('      </ItemSet>');
    lines.push('    </npc>');
    return lines.join(nl);
}

function exportQuestNpcsFile() {
    const file = npcAssets.questNpcsFile;
    const bytes = decode(file), patches = [], additions = [];
    const nl = file.newline;
    for (const [id, sp] of Object.entries(npcSpawns)) {
        if (!hasSpawnChange(id)) continue;
        const xml = formatQuestNpcPrefab(id, sp, nl);
        const span = file.spans[sp.npcIdentifier];
        if (span) patches.push([...span, xml]);
        else additions.push(nl + "    <!-- " + xmlText(npcName(id, "zh")) + " -->" + nl + "    " + xml + nl + "  ");
    }
    if (additions.length) patches.push([file.insert, file.insert, additions.join("")]);
    return patchedFile(bytes, patches);
}

function formatQuestEvent(id, sp, nl) {
    const spawnAttrs = 'npcsetidentifier="dda_quest_npcs" npcidentifier="' + escape(sp.npcIdentifier) +
        '" targettag="' + escape(sp.npcIdentifier) + '" spawnlocation="Outpost" spawnpointtype="Path"' +
        (sp.targetmoduletags ? ' targetmoduletags="' + escape(sp.targetmoduletags) + '"' : '');
    const lines = [
        '<ScriptedEvent identifier="' + escape(sp.eventId) + '">',
        '      <SpawnAction ' + spawnAttrs + ' />'
    ];
    if (sp.godMode) lines.push('      <GodModeAction targettag="' + escape(sp.npcIdentifier) + '" enabled="true" />');
    lines.push('      <NPCFollowAction npctag="' + escape(sp.npcIdentifier) + '" targettag="' + escape(sp.npcIdentifier) + '" abandononreset="false" />');
    lines.push('    </ScriptedEvent>');
    return lines.join(nl);
}

function formatQuestEventSet(id, sp, nl) {
    const factionAttr = sp.eventFaction ? ' faction="' + escape(sp.eventFaction) + '"' : '';
    return [
        '<EventSet identifier="' + escape(sp.setId) + '" leveltype="outpost"' + factionAttr +
            ' locationtype="' + escape(sp.locationtype) +
            '" allowatstart="true" minleveldifficulty="0" maxleveldifficulty="100" additive="true" selectalways="true" chooserandom="false" ignorecooldown="true" triggereventcooldown="false">',
        '    <ScriptedEvent identifier="' + escape(sp.eventId) + '" commonness="100" probability="1" />',
        '  </EventSet>'
    ].join(nl);
}

function exportQuestEventsFile() {
    const file = npcAssets.questEventsFile;
    const bytes = decode(file), patches = [], addEvents = [], addSets = [];
    const nl = file.newline;
    for (const [id, sp] of Object.entries(npcSpawns)) {
        if (!hasSpawnChange(id)) continue;
        const evXml = formatQuestEvent(id, sp, nl);
        const setXml = formatQuestEventSet(id, sp, nl);
        if (file.eventSpans[sp.eventId]) patches.push([...file.eventSpans[sp.eventId], evXml]);
        else addEvents.push(nl + "    <!-- " + xmlText(npcName(id, "zh")) + " -->" + nl + "    " + evXml + nl + "  ");
        if (file.setSpans[sp.setId]) patches.push([...file.setSpans[sp.setId], setXml]);
        else addSets.push(nl + "  <!-- " + xmlText(npcName(id, "zh")) + " -->" + nl + "  " + setXml + nl);
    }
    if (addEvents.length) patches.push([file.eventInsert, file.eventInsert, addEvents.join("")]);
    if (addSets.length) patches.push([file.setInsert, file.setInsert, addSets.join("")]);
    return patchedFile(bytes, patches);
}
