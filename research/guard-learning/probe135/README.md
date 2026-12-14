# 135-E 单冷进程部署待签

仅适用于 p134-27255-01-N，原生 N / 27255，单命。最多一进程一局，零重试、零复用、零训练。当前没有启动权限。原 131 许可已耗，134 内容收据与本次部署请求都不构成批准。

## 禁启动核验

先按外部发布的 ZIP 摘要检查脱敏包，解包进入 pending。保留原长期库 131 STOP 和 134 离线 ZIP。REQUEST_SHA 必须从工程答复独立取得。包内的复核不访问游戏目录，不导入调度器。第二条仅供同机评审核私有副本和原机只读指纹，须在签发前执行。它不构造 Host、不加载观察库、不读取客户端进程。

```sh
set -eo pipefail
sh verify.sh "$REQUEST_SHA" | cmp - receipt.json
p=/private/tmp/dda-probe135.QKLh40Qk/pending
python3 -I -B "$p/code/seal135.py" private "$REQUEST_SHA" | cmp - receipt.json
```

内容冻结在 content/freeze.json。独立的部署冻结 freeze.json 另绑路径、入口、host、observer、原路径指纹、保护、代码、接线和预检。request.json 只有一个六元组，按 proposal、plan、jobs、permit、部署 freeze、entry 排列。第一、二、三、四、六项与 134 一致。134 内容冻结不能替代第五项。

engine.json 的 587 项是引擎及其指定内容的逐文件核验。实际不含局文件的私有树共 4391 项，built.json 的 full 记录全量原始摘要。只有当逐项和实际全树都通过后，才在内存中将新版 Probe.dll 摘要代回 131 旧值，检查原总清单摘要。运行副本另核 plan、jobs 和 permit 后扣除这三项。磁盘上的新入口不被替换。观察库新编译时保留旧 Mach-O 安装标识来复现原字节，实际装载路径固定为本次 bin/observe.dylib。旧目录不参与装载。

transport.sb 保留 $HOME 占位。policy.json 的 transport 对应传输字节，original 对应按本机用户目录还原后的字节。沙箱沿用 134 代码，保留禁止网络、派生、读正式目录及批准文件等限制。原机安装只读制作副本、核指纹，未接触客户端进程。脱敏包不含实际树、二进制、批准或私人日志。

## 签发与未来操作

本次不写入批准文件。后续评审须独立核准完整六元组及部署请求，再外置单个规范 JSON。路径为 /private/tmp/dda-review134.QKLh40Qk.json，沿用冻结 134 沙箱明确拒读的文件名。文件要求本用户所有、无链接、权限 0600，按键排序、紧凑、ASCII 转义、末尾 LF。唯一允许字段如下。

| 字段 | 条件 |
|---|---|
| schema | review-135/1 |
| issuer | seal135.py 内的固定评审线程标识 |
| request | 经独立核准的部署请求 SHA-256 |
| tuples | 完整 request.json.tuples 数组，恰一项 |
| batches | 整数 1 |
| training | false |
| expiresUTC | 评审指定的有效期截止时间，整型 Unix 秒，过期即拒 |

只有另派原生窗口并取得外部批准原件的 SHA-256 后，才可使用以下命令。不能由待运行材料生成认可摘要。

```sh
python3 -I -B "$p/code/launch135.py" run "$REQUEST_SHA" "$EXTERNAL_SHA"
```

先核树、原路径、外置授权，再排他创建 exclusive、全局许可消费标记及 spent.json。三者任何冲突均拒绝，运行失败不清锁。撤销方式为外部评审撤下批准或设置部署根的 revoked 标记，后续监护采样与放行前复核会拒绝。保留原监护的 177 秒加载、24 秒放行、565 秒监护、600 秒含回收上限及 macOS 压力策略。

尚未消费的树过期后，由拥有者先撤下批准文件，在无调度并发时显式执行下列命令。它与启动争用同一个排他入口，永久标记过期，仅移除本轮 tree、bin，保留 pending 和标记。已消费的树不可走此入口。

```sh
python3 -I -B "$p/code/launch135.py" expire "$REQUEST_SHA"
```

## 证据边界

保持原 134 托管入口不变。新宿主在门前先核本局、PID、随机令牌、原始双流摘要，独立写 diagnosis-before-review.json，再调用原审查。活动表非零、任何最初存活、断链、缺证或截断均不得放行。拒收时原始流、首错与回收分开留存。若托管入口未产生完整诊断，最多保全有效前缀，不补造路径。原 131 的实际 gate、退出握手、wait4、清理和首终局核验仍在正式路径。预检采用 134 的封存 BCL 合成流和测试目录，只触发观察及拒收分支，没有签发正向授权，没有进程实测或常驻结论。

prepare135.py 为已经执行过的一次性库外组装工具，先按 131 制作隔离 DDA 和内容树，再以冻结参数构建生产入口和两项本机组件。preflight135.py 只供首封使用。复核不重建、不生成额外副本、不重跑预检。
