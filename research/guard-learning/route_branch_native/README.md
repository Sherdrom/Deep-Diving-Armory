# W107 分支采集与执行检查

当前只通过离线预检。这里没有签发器、训练器或默认许可。两个窗口各自需要全新的外部计划、私有树、请求和独立批准。旧评估、观察、训练、合成票据均不可启动。每窗只有一次两进程、四局机会，两进程至少错峰 4 秒。每个进程顺序执行 27255、27262，零重试。首错沿原门停批。样本永不进入正式训练、留出、排名或晋级。

| 窗口 | 作业标识 | a、b 两槽 | 成功收据 |
|---|---|---|---|
| fit | `fit` 后接 12 个小写十六进制字符 | 两槽均由已发布的原六列头采样，记录同拍第七列，回读逐票核零读出等价 | `FIT_CAPTURE_ONLY` |
| check | `chk` 后接 12 个小写十六进制字符 | a 用 R 快照和真列，b 用 C 快照和常数 0.25，真列仍须完整 | `CHECK_EXECUTION_ONLY` |

fit 的四局仅可在另行独立复核和单独批准后用于一次同数据离线分支研究。check 永不用于训练。两窗采集都没有训练授权、优化、正式抽号或写回。每次新请求只耗一次 `head.unit("route-branch-"+mode+"/1/"+game, counter)`，种子 110。每局从 0 开始，空集与强制也计，缓存和回执不计。游戏随机性未锁定。

## 外部锚

- `resident-finished-0348-bacca8d8af84b586.json` 为 `d16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0`。通过原 load_parent 读取 `resident-wave-0348-bacca8d8af84b586.zip`（`d5a568e8801b40444f5630951fc572f0a39a1a6df57314e39eafe6425cf37474`）与收据 `49c193f5f4bcfeb1306de7c8351916275ca5a50ac3deeed8201ff04fdce76f03`，消费前再核发布和成员。两槽完整发布引用相等。
- 第 219 步模型 `a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e`，父检查点 `ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393`。游标 12441 仅随冻结状态核身份。宽 8 的 `branch.attach(cp, state, 8)` 初始分支 `2914c7f72a2c97c3c8145ca641afcb71ce0bc7880fdbfc5ac96b28e04f356659`。
- 采集源码 `collector = head.digest(collect.IDENTITY)` 为 `ed06be14bded2a421988b12721a7a0af97c5936c959ec1c164cd652ce6b59379`，含两件实现和五个上游锁。eval.json 的 code 保留 native_eval 原值 `dad32efbf6744bee912c07e4cc9e8188be31284036460dc7ff630e30f835d405`。上游继续锁住依赖表、204 的 HotPolicy、DDA 和清场源码。
- 登记 allow 为 `71e266081adf4b885551a35fe909a6368bae89ec1f06adbfdb09c0cf200e3825`。只读 107 的两份原作业声明。先 Wreck 71→40（套装 1），再 BeaconStation 114→142（套装 2）。逐局核图、实装、角色及出生，沿用单命、每 30 帧首终点或 5400 帧、回执和原清场门。

| 私有投影 SHA-256 | fit | check |
|---|---|---|
| observation.api 的规范摘要 | `f9cbbe36ac189e713a1f31dc79f774286c203539ab501a8c5c1564e428cdfd31` | `132383be0096704c144e85064af4bda0e7731e31e52a2c2cc8428a744a66aa7b` |
| evalspec.py | `3efe2f077b175502765781fa1c0361d8e84b5f3daef878ef0026bc2e8664e5f8` | `69b4b6e3b62f741e52148557b95995cc6f67f5ca9360adbd7c8f86a965661f63` |
| evalguard.py | `28df1351a21b9f8ac37f3785888f2d07d6f736721741d84b81146b36bf9c43de` | `d2ac811487172ce780844a47077cb9bf88d8d2aaa8011431298c9dcafd2690f8` |
| run.py | `c91477ad1b2ea8378f0f7102f9a682a15de169f6dcc17db056ec1facc768e078` | `959274c5e3b8e93680af806271f83c028094c4aaf7ab376bfd71fe4fa13a9f44` |
| verify.py | `7bbd72eeb54ddef035d775a30c3fe14b1f02666196f03a50deb5929caee9adbc` | `1532c0e17365f9da75231d985ee2510ce1346b3ce7e962e4e84ad4c7605dc4f1` |
| HotPolicy.cs | `18b0be20cb69b1f2a3b0079779652863eb285b3b8ff36acf78c2e661c6460cc4` | `7b035fc1ac6bcb1d3f1ea09c025e00066baeb57bef8bf1546930f0e336d3a51e` |

## 仅离线复验

在仓库根运行，依赖当地封存库、原版 Roslyn 和静态引用。需要新鲜 Python 解释器。

```sh
s=research/guard-learning/route_branch_native
python3 -I -B -S "$s/test_collect.py"
shasum -a 256 "$s"/*.py
```

两套完整 C# 源只做单核编译，另用原 DDA 选路单元和手写世界运行 BCL。用真实父版、手写非零快照与临时数据测试。每窗 14 次新请求，四局候选数依次为 18、12、18、12。含空集、缓存、恢复、同拍期限、个人死亡、第二局更换图和独立解包读回。另测 C# 零输出 K=0/1/7/64、带掩码和同抽数非零改选 0→1。错槽、跨域、旧许可、缺批准、已消费、错父、错收据、远端边变化、串局及改真列后重封旁表均拒绝。预检替换实装、宿主、指纹和互斥，未写真实许可或锁。合成树在真实部署检查处拒绝。未测试真实训练快照、原生执行、并发、实机清场和正式成功包。

## 给评审的入口

每窗由评审选定 MODE 和 RUN，另取全新私有路径。JSON 统一按 head.encode 规范，排序紧凑 UTF-8，末尾一个 LF。外部摘要均为小写 SHA-256。以下 prepare 和 run 只供后续另行安排。

```sh
set -euo pipefail
umask 077
s=research/guard-learning/route_branch_native
d=$(mktemp -d /private/tmp/branch-review.XXXXXXXX)
if [ "$MODE" = fit ]; then
  python3 -I -B -S "$s/collect.py" fit draft "$RUN" "$d/draft.json"
else
  python3 -I -B -S "$s/collect.py" check draft "$RUN" "$d/draft.json" \
    "$UPDATE_RECEIPT" "$UPDATE_SHA" "$R_FILE" "$R_SHA" "$C_FILE" "$C_SHA"
fi
```

check 六个额外参数均必需。两个分支文件使用 branch.restore 的规范整份快照。训练侧交付一个独立钉定的规范收据，其完整结构如下。rate 为本次实际学习率，范围 (0,1]。下例尖括号须由外部事实替换。fit 中六项逐一指向已核的收集批和独立报告，updateApproval 是独立离线更新批准的摘要。评审在签发 check 前须亲核这些外部原件、更新算式和 R/C 归属。采集器只验证收据字节、结构、两槽绑定、父链、隐藏层和首次读出与动量关系，不重训或从摘要自行断言外部批准。

```json
{
  "schema":"route-branch-update/1",
  "fit":{"run":"<fitID>","zip":"<ZIP SHA>","request":"<REQUEST>","approval":"<APPROVAL>","receipt":"<fit receipt SHA>","audit":"<independent SHA>"},
  "updateApproval":"<offline update approval SHA>",
  "parent":"<state SHA>","initial":"<initial SHA>","width":8,"updates":1,
  "games":4,"constant":0.25,"rate":0.1,"officialUpdates":0,
  "arms":{"a":{"input":"R","branch":"<R_SHA>"},"b":{"input":"C","branch":"<C_SHA>"}}
}
```

核回 DRAFT 后准备。prepare 取原全局互斥，拒绝未结训练和旧消费。inspect 在新解释器按 REQUEST 核树、模板、发布来源和入口，独立从锁定源重建投影对照 observation.json。整套镜像、实装、审批、原机指纹须由评审另核。两个窗口的 DRAFT、REQUEST、APPROVAL、ZIP 和收据摘要均随实装确定。

```sh
w=$(mktemp -d /private/tmp/dda-resident.XXXXXXXX)
t="$w/$RUN"
python3 -I -B -S "$s/collect.py" "$MODE" prepare "$w" "$d/draft.json" "$DRAFT"
python3 -I -B -S "$s/collect.py" "$MODE" inspect "$t" "$REQUEST"
```

令 TAG 为 `route-branch-fit` 或 `route-branch-check`。外部批准专用路径为 `ResearchArchives/$TAG-approvals/$RUN.json`，文件 0600、本机本人所有、非链接。只允许以下字段。

- schema 为 `$TAG-approval/1`。run 为 RUN，request 为 REQUEST。evaluation 和 observation 取自 pending/request.json 对应两份文件的摘要。
- allow、seeds、lanes、collector、study 从独立审定的 pending/eval.json 同名值逐字复制。study 钉抽数域、种子、起点、父版、初始分支、两槽输入和快照、常数及更新收据摘要。
- engineStarts=2，games=4，delay=4，retries=0，updates=0，training=false，holdout=false。expires 为 UTC Unix 截止整秒。

批准文件的外部 SHA 为 APPROVAL。执行时继续核外部许可和撤销、原互斥、压力和 RSS、禁网禁派生、同 PID 退出及独立清场。一次消费记录在 `ResearchArchives/$TAG-claims/$RUN.json` 和运行根的 fit-claim.json 或 chk-claim.json，另有原 spent.json 和每槽 claim。拒绝后保全首错和原始前缀，不补跑。以下唯一启动命令只由评审执行。

```sh
python3 -I -B -S "$t/pending/source/run.py" "$REQUEST" "$APPROVAL"
```

## 原始位置与打包

压缩包根为 evidence，运行目录为 evidence/run。保留 pending/eval.json、observation.json、request.json 和 output/{a,b}/ 下的 jobs、plan、permit、packet0/1、freeze、result。capture 下 events.jsonl、runtime.jsonl、reach0/1.jsonl 的票据、route_inputs、proposal、choice 和逐帧裁判字段沿用原契约。fit 的 source 为 frozen-six/1。check 为 frozen-branch/1，packet 另有 branch、column、snapshot。model 仍标识六列基底。check 从同拍 pending 取已核绑定的列副本，只将候选六列、掩码、标量和原抽数用于前向；C 只覆盖副本，原始真列照常入账。读者重新核完整 Links、所有候选和同拍列，再核抽号、抽数、下标精确、分数与概率绝对误差不超过 2e−12。空局不丢弃。

仅成功清场后执行。打包会先复核，再按原白名单写脱敏 ZIP，重解包复读签收后才交付。迁移后先核外部 ZIP 与 verify.py 摘要，使用原 REQUEST 和 APPROVAL 复读，无须原运行树或长期库。

```sh
z="$d/route-branch-$MODE-$RUN.zip"
python3 -I -B -S "$s/collect.py" "$MODE" verify "$t" "$REQUEST" "$APPROVAL"
python3 -I -B -S "$s/collect.py" "$MODE" pack "$t" "$REQUEST" "$APPROVAL" "$z"
shasum -a 256 "$z"
unzip -q "$z" -d "$d/readback"
(cd "$d/readback/evidence" && shasum -a 256 -c SHA256SUMS && \
  python3 -I -B -S verify.py native run "$REQUEST" "$APPROVAL" | cmp - receipt.json)
```
