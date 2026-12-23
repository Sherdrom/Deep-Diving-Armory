// Zero-dependency browser regression check via Edge/Chrome CDP.
// Build the page first: python .Tools/QuestWorkbench/build.py
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const {pathToFileURL} = require("node:url");

async function findBrowser() {
    const candidates = [
        process.env.CHROMIUM,
        "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
        "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
        "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/chromium",
        "/usr/bin/google-chrome"
    ].filter(Boolean);
    for (const exe of candidates) {
        try { await fs.access(exe); return exe; } catch {}
    }
    throw new Error("未找到 Edge 或 Chrome。可设置环境变量 CHROMIUM 指定浏览器可执行路径。");
}

async function waitForWs(proc) {
    return new Promise((resolve, reject) => {
        let buf = "";
        const timer = setTimeout(() => reject(new Error("等待 DevTools 端口超时:\n" + buf)), 15000);
        proc.stderr.on("data", chunk => {
            buf += chunk.toString();
            const m = buf.match(/DevTools listening on (ws:\/\/[^\s]+)/);
            if (m) { clearTimeout(timer); resolve(m[1]); }
        });
        proc.once("exit", code => { clearTimeout(timer); reject(new Error("浏览器提前退出 " + code + ":\n" + buf)); });
    });
}

class CDP {
    constructor(ws) {
        this.ws = ws;
        this.id = 0;
        this.pending = new Map();
        this.events = [];
        ws.addEventListener("message", ev => {
            const msg = JSON.parse(ev.data);
            if (msg.id && this.pending.has(msg.id)) {
                const {resolve, reject} = this.pending.get(msg.id);
                this.pending.delete(msg.id);
                if (msg.error) reject(new Error(msg.error.message));
                else resolve(msg.result);
            } else if (msg.method) {
                this.events.push(msg);
            }
        });
    }
    send(method, params = {}, sessionId) {
        const id = ++this.id;
        return new Promise((resolve, reject) => {
            this.pending.set(id, {resolve, reject});
            const payload = {id, method, params};
            if (sessionId) payload.sessionId = sessionId;
            this.ws.send(JSON.stringify(payload));
        });
    }
    async eval(expression, sessionId) {
        const res = await this.send("Runtime.evaluate", {
            expression, returnByValue: true, awaitPromise: true
        }, sessionId);
        if (res.exceptionDetails) {
            throw new Error("Page exception: " + (res.exceptionDetails.exception?.description || res.exceptionDetails.text));
        }
        return res.result?.value;
    }
}

async function main() {
    const exe = await findBrowser();
    const htmlFile = path.join(__dirname, "DDA剧情工作台.html");
    const profileDir = await fs.mkdtemp(path.join(os.tmpdir(), "dda-wb-check-"));
    const proc = spawn(exe, [
        "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        "--remote-debugging-port=0", "--user-data-dir=" + profileDir, "about:blank"
    ], {stdio: ["ignore", "pipe", "pipe"]});
    let ws;
    try {
        const browserWsUrl = await waitForWs(proc);
        ws = new WebSocket(browserWsUrl);
        await new Promise((res, rej) => { ws.addEventListener("open", res); ws.addEventListener("error", rej); });
        const cdp = new CDP(ws);
        const {targetId} = await cdp.send("Target.createTarget", {url: "about:blank"});
        const {sessionId} = await cdp.send("Target.attachToTarget", {targetId, flatten: true});
        await cdp.send("Page.enable", {}, sessionId);
        await cdp.send("Runtime.enable", {}, sessionId);
        const waitLoad = () => new Promise(res => {
            const tick = () => {
                const idx = cdp.events.findIndex(e => e.method === "Page.loadEventFired");
                if (idx >= 0) { cdp.events.splice(idx, 1); res(); }
                else setTimeout(tick, 50);
            };
            tick();
        });

        await cdp.send("Page.navigate", {url: pathToFileURL(htmlFile).href}, sessionId);
        await waitLoad();

        // 1. Initial load & existing quest features (0-objective, OnAccept, CompleteMission, RequireZone, opposing rep)
        const init = await cdp.eval(`(() => {
            const data = JSON.parse(document.getElementById('project').textContent);
            return {
                npcs: Object.keys(data.npcs),
                questCount: data.quests.length,
                navCount: document.querySelectorAll('#quests button').length,
                save: document.getElementById('save').textContent,
                firstId: quest?.id,
                firstObjs: document.querySelectorAll('[data-group="objectives"] .rule-row').length
            };
        })()`, sessionId);
        assert(init.npcs.length >= 1, "at least one active NPC");
        assert.equal(init.save, "原稿");
        assert(init.questCount >= 12, "loaded active quests");
        assert.equal(init.firstId, "dda_new_deep_diver");
        assert.equal(init.firstObjs, 0);

        const fb = await cdp.eval(`(() => {
            document.querySelector('nav [data-quest="dda_first_blood"]').click();
            return {
                onAccept: [...document.querySelectorAll('[data-row="onAccept"] input[name="id"]')].map(i => i.value),
                objType: document.querySelector('[data-row="objectives"] select[name="type"]').value,
                dispatch: document.querySelector('[data-row="objectives"] input[name="dispatch"]').checked,
                incrate: document.querySelector('#rewardList [data-row="items"] input[name="incrate"]').checked,
                perplayer: document.querySelector('#rewardList [data-row="items"] input[name="perplayer"]').checked
            };
        })()`, sessionId);
        assert.deepEqual(fb.onAccept, ["deep_f1"]);
        assert.equal(fb.objType, "CompleteMission");
        assert.equal(fb.dispatch, false);
        assert.equal(fb.incrate, true);
        assert.equal(fb.perplayer, true);

        // 2. Preview simulation for RequireZone
        const ruin = await cdp.eval(`(() => {
            document.querySelector('nav [data-quest="op_clear_husk_ruin"]').click();
            document.getElementById('preview').click();
            const before = document.querySelector('.simstate').textContent;
            const z = document.querySelector('[data-sim-zone]');
            z.value = '2';
            z.dispatchEvent(new Event('change', {bubbles:true}));
            const after = document.querySelector('.simstate').textContent;
            document.getElementById('edit').click();
            return {before, after};
        })()`, sessionId);
        assert.equal(ruin.before, "未解锁");
        assert.equal(ruin.after, "可接");

        // 3. Create new NPC (with spawn config) + new quest in new file + reload + export check
        const created = await cdp.eval(`(() => {
            document.getElementById('newNpc').click();
            const nf = document.getElementById('npcForm');
            const set = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); };
            set(nf.elements.npcId, 'check_npc');
            set(nf.elements.faction, 'location');
            set(nf.elements.zhName, '测试联络员');
            set(nf.elements.zhRole, '港口技师');
            nf.elements.spawnEnabled.checked = true;
            nf.elements.spawnEnabled.dispatchEvent(new Event('change', {bubbles:true}));
            nf.querySelector('[data-loc-preset="typhoon"]').click();
            nf.requestSubmit();

            document.getElementById('newQuest').click();
            const qf = document.getElementById('ruleForm');
            set(qf.elements.questId, 'check_npc_job');
            set(qf.elements.category, 'side');
            set(qf.elements.minZone, '2');
            set(qf.elements.minDifficulty, '10');
            set(qf.querySelector('[data-field="title"]'), '检查任务');
            set(qf.querySelector('[data-field="desc"]'), '用于回归测试的任务。');
            const obj = qf.querySelector('[data-row="objectives"]');
            set(obj.querySelector('[name="type"]'), 'CompleteMission');
            set(obj.querySelector('[name="target"]'), 'deep_clear_wreck');
            obj.querySelector('[name="dispatch"]').checked = false;
            qf.querySelector('[data-add="onAccept"]').click();
            set(qf.querySelector('[data-row="onAccept"] [name="id"]'), 'deep_f1');
            qf.querySelector('#rewardList details').open = true;
            qf.querySelector('[data-add="reputation"]').click();
            set(qf.querySelector('[data-row="reputation"] [name="amount"]'), '3');
            set(qf.querySelector('[data-row="reputation"] [name="opposing"]'), '-2');
            qf.requestSubmit();
            return {problems: problems(), questId: quest?.id, file: quest?.file, npc: currentNpc};
        })()`, sessionId);
        assert.deepEqual(created.problems, []);
        assert.equal(created.questId, "check_npc_job");
        assert.equal(created.file, "quests_check_npc.xml");
        assert.equal(created.npc, "check_npc");

        await cdp.send("Page.reload", {}, sessionId);
        await waitLoad();
        const exported = await cdp.eval(`(async () => {
            document.getElementById('export').click();
            const buttons = [...document.querySelectorAll('#summary [data-download]')].map(b => b.dataset.download).sort();
            const xml = {
                npcs: await exportNpcsFile().text(),
                questNpcs: await exportQuestNpcsFile().text(),
                questEvents: await exportQuestEventsFile().text(),
                rules: await exportRules({name:'quests_check_npc.xml', isNew:true, newline:'\\r\\n'}).text(),
                zh: await exportFile('zh').text(),
                en: await exportFile('en').text()
            };
            document.getElementById('close').click();
            return {buttons, xml};
        })()`, sessionId);
        assert.deepEqual(exported.buttons, [
            "QuestNpcs.xml", "en", "npcs.xml", "quest:quests_check_npc.xml", "quest_npcs_event.xml", "zh"
        ]);
        assert.match(exported.xml.npcs, /id="check_npc"[^>]*npcIdentifier="dda_npc_check_npc"/);
        assert.match(exported.xml.questNpcs, /identifier="dda_npc_check_npc"/);
        assert.match(exported.xml.questEvents, /identifier="dda_quest_event_check_npc"/);
        assert.match(exported.xml.rules, /category="side"/);
        assert.match(exported.xml.rules, /<RequireZone min="2"\/>/);
        assert.match(exported.xml.rules, /<RequireDifficulty min="10"\/>/);
        assert.match(exported.xml.rules, /<OnAccept>/);
        assert.match(exported.xml.rules, /type="CompleteMission"[^>]*dispatch="false"/);
        assert.match(exported.xml.rules, /amountforopposingfaction="-2"/);
        assert.match(exported.xml.zh, /<dda\.quest\.npc\.check_npc\.name>测试联络员</);
        assert.match(exported.xml.en, /<dda\.quest\.npc\.check_npc\.name>测试联络员</);

        // 4. Clear localStorage completely, reload fresh, then import all 6 exported XMLs back!
        await cdp.eval(`localStorage.clear()`, sessionId);
        await cdp.send("Page.reload", {}, sessionId);
        await waitLoad();
        const freshCheck = await cdp.eval(`({npcCount: Object.keys(npcs).length, hasCheck: Boolean(npcs.check_npc)})`, sessionId);
        assert.equal(freshCheck.hasCheck, false, "fresh state has no check_npc");

        const reimported = await cdp.eval(`(async (xml) => {
            const mk = (name, content) => new File([content], name, {type: 'application/xml'});
            await importXmlFiles([
                mk('ChineseQuests (1).xml', xml.zh),
                mk('EnglishQuests (1).xml', xml.en),
                mk('quests_check_npc (2).xml', xml.rules),
                mk('quest_npcs_event.xml', xml.questEvents),
                mk('QuestNpcs.xml', xml.questNpcs),
                mk('npcs.xml', xml.npcs)
            ]);
            const summary = document.getElementById('importSummary').innerText;
            document.getElementById('importClose').click();
            return {
                summary,
                currentNpc,
                hasNpc: Boolean(npcs.check_npc),
                npcNameZh: npcName('check_npc', 'zh'),
                npcRoleZh: npcLabel('check_npc', 'role', 'zh'),
                spawnJob: npcSpawns.check_npc?.job,
                spawnLoc: npcSpawns.check_npc?.locationtype,
                questId: quest?.id,
                questFile: quest?.file,
                questTitle: title('check_npc_job', 'zh'),
                minZone: quest?.minZone,
                minDifficulty: quest?.minDifficulty,
                dispatch: quest?.objectives?.[0]?.dispatch,
                onAcceptId: quest?.onAccept?.[0]?.id,
                opposing: quest?.reputation?.[0]?.opposing,
                problems: problems()
            };
        })(${JSON.stringify(exported.xml)})`, sessionId);
        assert.equal(reimported.hasNpc, true);
        assert.equal(reimported.currentNpc, "check_npc");
        assert.equal(reimported.npcNameZh, "测试联络员");
        assert.equal(reimported.npcRoleZh, "港口技师");
        assert.equal(reimported.spawnJob, "securityofficer");
        assert.equal(reimported.spawnLoc, "deep_mobile_city_typhoon");
        assert.equal(reimported.questId, "check_npc_job");
        assert.equal(reimported.questFile, "quests_check_npc.xml");
        assert.equal(reimported.questTitle, "检查任务");
        assert.equal(reimported.minZone, 2);
        assert.equal(reimported.minDifficulty, 10);
        assert.equal(reimported.dispatch, false);
        assert.equal(reimported.onAcceptId, "deep_f1");
        assert.equal(reimported.opposing, -2);
        assert.deepEqual(reimported.problems, []);
        assert.match(reimported.summary, /新增发布者 1 位/);
        assert.match(reimported.summary, /新增委托 1 篇/);

        const errors = cdp.events.filter(e => e.method === "Runtime.exceptionThrown");
        assert.equal(errors.length, 0, "Zero runtime exceptions: " + JSON.stringify(errors));
        console.log("PASS QuestWorkbench regression: new quest schema, CompleteMission/OnAccept/RequireZone/RequireDifficulty/item flags/opposing rep, NPC creation, spawn XML export & multi-file XML re-import");
    } finally {
        try { ws?.close(); } catch {}
        proc.kill();
        await fs.rm(profileDir, {recursive: true, force: true}).catch(() => {});
    }
}

main().catch(e => { console.error(e); process.exitCode = 1; });
