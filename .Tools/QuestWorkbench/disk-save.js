// Reuse folder permission across builds; write checkpoints belong to a single XML baseline.
const diskProjectKey = [storageKey, location.pathname];
const diskFolderKey = ["directory", location.pathname];
async function diskRecord(value) {
    const db = await new Promise((resolve, reject) => {
        const request = indexedDB.open("dda-quest-directories", 1);
        request.onupgradeneeded = () => request.result.createObjectStore("projects");
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
    try {
        const [project, directory] = await new Promise((resolve, reject) => {
            const tx = db.transaction("projects", value ? "readwrite" : "readonly");
            const store = tx.objectStore("projects");
            const request = value ? store.put(value, diskProjectKey) : store.get(diskProjectKey);
            const folder = value ? store.put(value.directory, diskFolderKey) : store.get(diskFolderKey);
            tx.oncomplete = () => resolve([request.result, folder.result]);
            tx.onabort = () => reject(tx.error || new Error("浏览器未能记录保存进度。"));
        });
        if (value) return;
        if (!directory) return project;
        if (project && await directory.isSameEntry(project.directory)) return project;
        return {directory, hashes:{}};
    } finally { db.close(); }
}

async function digest(bytes) {
    const sum = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(sum), n => n.toString(16).padStart(2,"0")).join("");
}

function suggestedModPath(url) {
    if (url.protocol !== "file:") return "";
    let parts;
    try { parts = url.pathname.split("/").map(decodeURIComponent); }
    catch { return ""; }
    parts.pop();
    const last = parts.length - 1;
    if (parts[last]?.toLowerCase() === "questworkbench" && parts[last-1]?.toLowerCase() === ".tools")
        parts.splice(-2);
    else {
        const localMods = parts.findLastIndex(p => p.toLowerCase() === "localmods");
        if (localMods < 0 || !parts[localMods+1]) return "";
        parts.splice(localMods + 2);
    }
    const path = parts.join("/");
    if (!path || path === "/") return "";
    if (url.hostname) return ("//" + url.hostname + path).replaceAll("/", "\\");
    if (/^\/[A-Za-z]:(\/|$)/.test(path)) {
        const windowsPath = path.slice(1).replaceAll("/", "\\");
        return windowsPath.length === 2 ? windowsPath + "\\" : windowsPath;
    }
    return path;
}

function diskMessage(message, action = "", path = "") {
    $("diskMessage").textContent = message;
    $("diskChoose").hidden = !action;
    $("diskChoose").textContent = action;
    $("diskPathHint").hidden = !path;
    $("diskPath").value = path;
    $("copyDiskPath").textContent = "复制路径";
    $("diskDialog").showModal();
}

function buildWriteTargets() {
    const targets = [];
    targets.push({
        folder: "Quests", name: npcFile.name, baseline: npcFile, isNew: false,
        changed: () => hasNpcFileChanges(), build: () => exportNpcsFile()
    });
    if (npcAssets?.questNpcsFile) {
        targets.push({
            folder: "NPC", name: npcAssets.questNpcsFile.name, baseline: npcAssets.questNpcsFile, isNew: false,
            changed: () => hasSpawnNpcChanges(), build: () => exportQuestNpcsFile()
        });
    }
    if (npcAssets?.questEventsFile) {
        targets.push({
            folder: "Missions", name: npcAssets.questEventsFile.name, baseline: npcAssets.questEventsFile, isNew: false,
            changed: () => hasSpawnEventChanges(), build: () => exportQuestEventsFile()
        });
    }
    for (const fileName of allQuestFiles()) {
        const baseline = files[fileName] || null;
        targets.push({
            folder: "Quests", name: fileName, baseline, isNew: !baseline,
            changed: () => quests.some(q => q.file === fileName && hasRuleChanges(q)),
            build: () => exportRules(baseline || {name: fileName, isNew: true, newline: "\r\n"})
        });
    }
    for (const l of langs) {
        targets.push({
            folder: "text", name: packs[l].name, baseline: packs[l], isNew: false,
            changed: () => Object.keys(changes(l)).length > 0,
            build: () => exportFile(l)
        });
    }
    return targets;
}

async function writeProject(choose, progress, checkDraft) {
    let record = await diskRecord();
    const targets = buildWriteTargets();
    if (!record && !targets.some(t => t.changed())) return;
    if (!record && !choose) {
        const path = suggestedModPath(location);
        let message = "首次保存时，请在系统选择框中选中含有 Quests 和 text 两个文件夹的模组根目录，然后确认选择。浏览器询问写入权限时，请点击「允许」。";
        if (path) message += "\n可复制下方推测的模组路径，在选择框中定位。";
        diskMessage(message, "打开系统目录选择框", path);
        return;
    }
    if (!record || choose) {
        const options = {id:"dda-quest-mod", mode:"readwrite"};
        if (record) options.startIn = record.directory;
        const directory = await window.showDirectoryPicker(options);
        if (!record || !await directory.isSameEntry(record.directory)) record = {directory, hashes:{}};
    } else if (await record.directory.queryPermission({mode:"readwrite"}) !== "granted" &&
               await record.directory.requestPermission({mode:"readwrite"}) !== "granted") {
        throw new Error("浏览器未授予模组目录写入权限。");
    }
    const folders = {};
    try {
        for (const name of ["Quests","text"]) folders[name] = await record.directory.getDirectoryHandle(name);
    } catch (error) {
        if (error.name !== "NotFoundError" && error.name !== "TypeMismatchError") throw error;
        throw new Error("请选择同时包含 Quests 和 text 文件夹的模组根目录。");
    }
    await diskRecord(record);
    const pending = [];
    // Stage all affected files before closing any stream. Closing commits a file.
    try {
        for (const t of targets) {
            const path = t.folder + "/" + t.name;
            const previous = record.hashes[path];
            const changed = t.changed();
            if (!changed && !previous) continue;
            if (!folders[t.folder]) {
                try { folders[t.folder] = await record.directory.getDirectoryHandle(t.folder); }
                catch { throw new Error("模组目录下缺少 " + t.folder + " 文件夹。"); }
            }
            const originalHash = t.baseline ? await digest(decode(t.baseline)) : "";
            const blob = t.build();
            const next = await digest(await blob.arrayBuffer());
            if (next === (previous || originalHash)) continue;
            progress.path = path;
            let handle, existed = true;
            try {
                handle = await folders[t.folder].getFileHandle(t.name);
            } catch (err) {
                if (t.isNew && err.name === "NotFoundError") {
                    existed = false;
                    handle = await folders[t.folder].getFileHandle(t.name, {create: true});
                } else {
                    throw err;
                }
            }
            const stream = await handle.createWritable({mode:"exclusive"});
            const entry = {path, handle, stream, next, originalHash};
            pending.push(entry);
            const currentBytes = await (await handle.getFile()).arrayBuffer();
            const current = await digest(currentBytes);
            if (existed && current === next) {
                await stream.abort();
                entry.stream = null;
            } else {
                const expected = previous || originalHash;
                if (existed && currentBytes.byteLength > 0 && current !== expected) {
                    throw new Error("磁盘内容已更改。请导出 XML 并合并差异。");
                }
                entry.before = current;
                await stream.write(blob);
            }
        }
        for (const entry of pending) {
            progress.path = entry.path;
            checkDraft();
            if (entry.stream) {
                const current = await digest(await (await entry.handle.getFile()).arrayBuffer());
                if (current !== entry.before) throw new Error("保存期间文件已改变。请导出 XML 并合并差异。");
                await entry.stream.close();
                entry.stream = null;
                progress.written.push(entry.path);
            }
            if (entry.originalHash && entry.next === entry.originalHash) delete record.hashes[entry.path];
            else record.hashes[entry.path] = entry.next;
            await diskRecord(record);
        }
        $("diskSave").title = "保存到 " + record.directory.name;
    } finally {
        await Promise.allSettled(pending.filter(e => e.stream).map(e => e.stream.abort()));
    }
}

async function saveToDisk(choose = false) {
    if ($("diskSave").disabled || !flushActiveForms()) return;
    let draftOnDisk;
    if (saved) {
        try { restore(); draftOnDisk = localStorage.getItem(storageKey); }
        catch { diskMessage("无法读取最新草稿，请先核对当前稿件。"); return; }
    }
    const errors = problems();
    if (errors.length) { diskMessage(errors.join("\n")); return; }
    if (!window.showDirectoryPicker) {
        diskMessage("请用桌面 Chrome 或 Edge 打开此工作台以直接写回 XML。当前浏览器可使用「导出 XML」。");
        return;
    }
    const progress = {path:"", written:[]};
    const snapshot = JSON.stringify(drafts);
    function checkDraft() {
        if (JSON.stringify(drafts) !== snapshot || (saved && localStorage.getItem(storageKey) !== draftOnDisk))
            throw new Error("另一窗口已修改草稿，请重新保存。");
    }
    $("diskSave").disabled = true;
    $("export").disabled = true;
    $("save").textContent = "正在保存…";
    document.querySelector(".workspace").inert = true;
    try {
        await navigator.locks.request(storageKey + "-write", () => writeProject(choose, progress, checkDraft));
        if ($("diskDialog").open) showSave();
        else $("save").textContent = progress.written.length ? "已写入 " + progress.written.length + " 个 XML" : "没有待写入的改动";
    } catch (error) {
        showSave();
        if (error.name === "AbortError" && !progress.path) return;
        const done = progress.written.length ? "已写入 " + progress.written.join("、") + "。\n" : "";
        diskMessage(done + (progress.path ? progress.path + "\n" : "") + error.message, "选择其他模组目录并保存");
    } finally {
        document.querySelector(".workspace").inert = false;
        $("diskSave").disabled = false;
        $("export").disabled = false;
    }
}
$("diskSave").onclick = () => saveToDisk();
$("diskClose").onclick = () => $("diskDialog").close();
$("copyDiskPath").onclick = async () => {
    $("diskPath").select();
    try {
        await navigator.clipboard.writeText($("diskPath").value);
        $("copyDiskPath").textContent = "已复制";
    } catch {
        $("copyDiskPath").textContent = "请按系统复制快捷键";
    }
};
$("diskChoose").onclick = () => { $("diskDialog").close(); saveToDisk(true); };
