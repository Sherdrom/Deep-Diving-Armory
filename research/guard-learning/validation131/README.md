# 131-V 真实第 12 步双槽接续

**采集 PASS，训练 STOP。** 未生成第 13 步或新检查点。采集许可已消费，计划、父版、双槽和全批锁均保留。失败封存后未重试，不把本包当成续批凭据。本批为同一个已见开发开局，不作胜率、晋级或持续产能结论。

## 操作范围与只读入口

冻结工程 b712539e，交接 d8906a4c，采集审查 ee32749cbfeb35110b162dbfb33974862622e63c6d625475e847b6028ee42523。操作顺序是冻结入口 inspect、prepare、offline、build、dry、native 各一批，真实两进程每进程一局，无联网、服务或预跑。23 项离线检查及 8 项训练侧小检查通过。scope.json 列明原批和父链。固定依赖为本机长期库的 native-pair-130V-S062jZVa.zip。

两份 ZIP 放同一父目录，均从该目录直接解包。采集 ZIP 也可在同名长期库中。只执行以下只读命令。

```sh
set -eo pipefail
(cd evidence && sh verify.sh | cmp - receipt.json)
(cd native-pair-131V-z3hl53ld && sh verify-stop.sh | cmp - STOP.json)
```

采集包 probe131-pass-20261215-z3hl53ld.zip 的 SHA-256 为 6a36fc6bffbd6486d2416053c8214c54db0538cf947aa5a4244a4d533cc7d402。收据 86300f7a9d12dd8287097150d2a7810da8543ec5b6cb82dcbab804d510cadc8f。支持作为固定采集证据传入既有读取接口，成员前缀为 evidence/native。没有匹配的子版，不可构造下一跳。采集目录在原始流外附带 audit/scope.json、audit/result.json、audit/records.py，行号从 1 起。采集读者先重核 dry、逐槽及整批，再从本人输入流、选择、闭合与首次原裁判终点复建。失败包的 verify.sh 是预封成功路径，缺少子版时不适用。禁止调用 run、seal、step、启动器或优化器。verify-stop.sh 不导入上述程序。

## 本批证据

- P1 的事件终点在 events.jsonl 第 10023 行，4830 帧，162 采样，4831 资格位。40 张多选分为 h0 的 18 张和 h1 的 22 张，共 1385 候选，40 发出、40 闭合、38 送达，旧有效 39。357 截尾已消费。本局回报 +1。
- P2 的事件终点在第 11039 行，5400 帧，181 采样，5401 资格位。4 张多选分为 1 张及 3 张，共 136 候选，4 发出、4 闭合、2 送达，旧有效 4。回报 −1。
- 逐局求和再按局等权，分母二。两种预检算法对整批 64 维梯度的最大绝对差为 2.45e−15 以内。审计、梯度、预期证明的预检摘要见 design.json，最终更新凭证未写成。实际占用 279+2k+i，各槽分别 40、4 次，288 至 358 的 36 个偶数退役，预留边界 359。旧检查点游标仍为 279，不可由此复用已领取号。
- 私有准备 5.392 秒，构建 1.308 秒。首份准备至双签 52.411 秒，其中采集窗 50.610 秒，实测错峰 4.021 秒。按采集窗折算 142.26 局/小时、3129.79 多选/小时、202.13 帧/秒。独立核流 0.547 秒，采集包只读入口 2.737 秒。压力 1065 次正常，监护合计峰值上界 1381675008 字节。两 PID 均退出码 0，已回收且原指纹核回。原始记录在 native/receipt.json、signed.json、各槽 watch.json 和 finish.json。更新、重载和成功闭环吞吐均缺测。

## 更新阶段首错

封印 086d7ad968f6b00d021876f984861a916e58a770b608377d781aac9f22da01d3。records.py 第 14 行将既有 ZIP 的 code 放至搜索路径首位。run.py 第 10 行的同名 step 导入因而选中了旧包模块，其 write 来自旧 protocol.py。第 32 行保存 independent.json 时目标落入 ZIP 文件下的虚拟路径，得到 NotADirectoryError 20。第 90 行自动保存 STOP 时再次发生同一错误。退出码 1。未进入第 38 行更新调用，未申请更新锁，无更新、重入或复载，旧 ZIP 摘要不变。failure.json 是退出后的脱敏现场记录，STOP.json 是随后独立整理的负报告。只读检查可核代码、父包、双签、锁摘要和缺件，无法仅凭文件证明全部运行历史。需要独立命名空间和写入器来源检查，不能据此次失败自行重启或重用授权。

## 文件

采集侧 records.py、scope.json、check-capture.sh。预封更新侧 paircheck.py、checks.py、seal.py、run.py、step.py、verify.sh。独立停机核验 review_stop.py、verify-stop.sh 及本说明。交付包把预封代码保存在 code/，只读适配所需原版文件在 deps/。所有模型和证据留库外。
