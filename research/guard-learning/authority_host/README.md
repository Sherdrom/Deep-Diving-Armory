# 原生处理顺序只读取证

离线适配版。两槽仍是 27255、27262，a 旁观→执行，b 执行→旁观，原 G1/空间主动，G2 四头共用原开关，219 步父抽数零。唯一新批名 `iatf9af594abd1e`，新域 `patrol-authority`，只读状态 `AUTHORITY_DEVELOPMENT_ONLY`。原批名、签发、消耗和收据不通用。终审读者与预案必须同时匹配 issue.py 的 FINAL_PAIR，生成时逐文件重算字节摘要，投影内的 prepare 和外置批准核验也核对同一对摘要及新域。旧读者、缺省和任意新摘要一律拒收。仍须由评审另签实际新请求及部署，双摘要只标识工程内容。旧版 d1962552 的原离线备份为 f9378a8ca9105fbf5df5b52e941ad49b31766e028f5f4192e06247f7aa3e1e74，保持原封。此处不生成批准或登记任何真实任务。

## 便携复核

核外部 ZIP 摘要后解包，进入 evidence。执行 `sh verify.sh | cmp - receipt.json`。只需 Python 3.9+ 标准库。该步骤独立读取 80＋12 例和模型，核 80 例所有原流字节与原始 G2 手写 ZIP 一致，按原 review_game 后 review_authority 逐例复读，运行独立反例。样例目录为 samples，原始标准集在 active 和 shadow，额外 6×2 在 extra。模型导出只读。测试适配器补的合成位置和死亡事件只用于验证接线，未取得物理证据。校验包没有可执行游戏文件、批准或私有树。

## 从空目录离线复建

在仓库 research/guard-learning 执行，需要同版只读依赖和历史输入。下例 E 是解包后的 evidence 绝对路径，读者须与本例完全相同。若工作树已更新，旧版本可直接在包内复核。工程重建时应使用匹配的只读历史版本，不能回写冻结文件。

```sh
set -eu
RDR=97c53ce0270bd4e3d57e91a4a52997e7d86fc65280f1919bb8d676d7aa6d7989
D=$(mktemp -d /private/tmp/dda-auth-samples.XXXXXXXX)
W=$(mktemp -d /private/tmp/dda-auth-kit.XXXXXXXX)
python3 -I -B -S authority_host/harmony.py
python3 -I -B -S authority_host/check.py "$D" "$E/g2-bcl.zip"
python3 -I -B -S validation_authority/bcl.py "$D"
python3 -I -B -S validation_authority/test_reader.py "$D"
python3 -I -B -S authority_host/issue.py "$W" "$RDR"
python3 -I -B -S "$W/kit/window.py" "$W" draft "$W/draft.json"
python3 -I -B -S "$W/check_host.py" "$W" "$E/g2-bcl.zip" "$D" > "$W/offline.json"
```

check.py 复建时兼容首版评审的 44×2 目录，额外两项放 extra。包内保留评审较新的 40×2＋6×2 布局，按模式、案例、原文件名逐字节相等。check_host.py 仅生成无 apphost 的编译临时树，退出即删。仅该测试程序载入 offline.py 的合成封印夹具。实际读者没有补字段入口。配套评审预案 SHA-256 为 f7c1a8ff118e4148097e3985bcbd9db9bdac5825d8109ba0837c8d7f602210f4。未做 prepare、签发或启动。保留原有 180 秒单局父审、600 秒整窗、5400 帧、4 秒错峰、联停和监护。

## 时间线和边界

* project.py 对冻结源逐文件钉住，Authority.cs 只读观察。没有新排名、抽样、尝试、查路或补调 getter。仅对原 Dispatch 回调建立链，原 CanSeek 拒绝、终段微调和外部尝试不补回调。实际 task、proposal 与已发 joint 的绑定和逐字段定义见 ABI.md。
* GateHost 在 ObserveRound 前注册，原 Entry 的 Stage 先完成 Step，再同步 stage actions 触发 Start，frame 归零，此后无 Step 即进入 BeginLife、首次 Track(0)。每次 life.Track 返回后立刻通知。下一拍位置只在同主艇同任务时实记。死亡、移除、切任务及截止在 G1 end 前截尾。原 actionend、退订、Detach 完成后将回调清空，再封原五流和新增独立双文件。原始流结构不变。核验时先走旧重建，再由 authority_check 校验身份、行数和 joint 原字节、调用平铺读者。镜像和文件白名单内包含新文件。
* 本机 .NET 11 不支持该版 MonoMod。harmony.py 在独立临时根只取 x64 .NET 8 运行库、HarmonyX、Cecil 和 MonoMod，HarmonyCheck.cs 只对自有同签名假类型测试真、假、前缀截停。没有运行游戏程序集。此证据不覆盖实局其他补丁、真实回调时序或真实物理。
* 终审版离线草案 SHA-256 为 3ee8e4905be973d95ae1656ab0b9e4471674a6891089248b0576dea41c044d10，collector 为 ef250b0be7bf00bb18529bfd3d99f15338ac11f892c66af4511e4294021bab42。DDA 两次相同，f9af594abd1e76b38ac24387e500bb8f1d631ab9c0d8a8e2272d92ccf931bc12。build/offline.json 含源、托管投影、平铺读者、PE 及耗时。无 apphost 编译的 Probe 摘要只供本次检测，禁止代签。对照交互来源限定到真实回调作用域，不能推断引擎内部具体调用点或后续其他补丁结果。
