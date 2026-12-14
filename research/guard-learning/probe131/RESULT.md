# 131-E 有限常驻原生对照 · STOP

2026-12-15，上海时间。一次性许可已消费。按既定顺序只执行了 coldA 的一个 Boot、一局原 N，未放行任何后继。预跑、重编、单独 BCL 测试、重启、补局、模型抽数、训练更新均为 0。coldB 和 warm 未启动，未测常驻第二局、正常放行退出及冷暖性能差。此处保留原冻结键 p130-27255-coldA-1-N。

## 首错与回收

批锁及终态落盘时间分别为 01:46:43.332 和 01:47:32.210，按原单调时钟相差 48.877854 秒。coldA 从私有准备至清场 48.004834 秒。原生首终点为第 5400 帧，181 个裁判时点。原 N 在 131 次选择中有 10 次新选、121 次缓存、10 次实发、10 次闭合、8 次本人反馈。两次同拍到期发生在第 431 和 501 帧。事件第 2905 行记录第 1399 帧个人死亡，第 6573 行记录第 3202 帧移除。剩余角色和全局裁判采至第 11054 行。

首错为 ValueError: retained。批内 0 局获放行。首错 01:47:31.129 落盘，随后向 PID 24684 发出 KILL，同一 PID 的 wait4 记录为 -9，首次错误至回收记录约 61 毫秒。两次消失检查均通过，独立清场记录已确认临时运行树删除及原路径指纹一致。没有发放 release 或正常退出回执。父 PID 24636，263 条身份样本的 IP 和派生数均为零，启动事件记录无 peer、无客户端且 Steam 关闭。535 条资源判定全部正常，压力值仅 1，wait4 峰值 756469760 字节，磁盘余量最小值 58070941696 字节。

## 旧对象仍被保留

以下行号均指 output/coldA/capture/events.jsonl，从 1 开始。第 11061 行活动表、订阅、桥和缓存检查归零。第 11062 行全代回收后会话已释放，世界、主艇、h0、h1 和 entrant 仍存活。第 11063–11064 行扫描前后这 5 个对象仍活，分类均为 bounded。清场前、清场后和诊断后托管堆分别为 308463592、273255768、278145272 字节。堆下降不能证明特定对象释放。

5 个活跃程序集实例的映像摘要、名称和 MVID 均与冻结元数据一致。DedicatedServer 与 BarotraumaCore 各有两个同名候选。实际 GameMain.Init 对应实例 2、上下文 1、MVID 367c218b-7f67-4b55-b3bb-d522f824b6d7。DebugConsoleCore.Init 对应实例 3、上下文 1、MVID e0fdf156-7a41-4188-8ba9-98a976ee18c2。DDA 注册钩子对应实例 0、上下文 0。完整身份见该行 data.proof.instances。

196 个计划根中 176 个已绑定，7 组共 103 个字段允许读取。未绑定 LuaCsForBarotraumaPluginServer、MoonSharp.Interpreter 和 VanillaComponentsExpandedServer。dispatch 组的队列达到 150000 节点上限，游标 33043，读取 518415 次。该组含 CrossThread、DebugConsole 和 PluginData 的候选字段。未记录扫描异常，也没有命中可逐跳复验的同对象强引用路径。不能把任何候选字段列为原因，无法区分公共持有链和各自持有。未清除任何未知根，未通过复用门。

## 禁启动复核

解包后在 evidence 根运行。原外置审批记录仅供复读，不包含在 ZIP 中。若已移存，给 verify.sh 传递该文件的绝对路径作为第一个参数。脚本检查全包清单、原预封、原始前缀、首错时序、程序集和回收，再调用冻结的 review131.py。原判由该读者产生。复核不需要引擎或临时构建树。

```sh
set -eo pipefail
sh verify.sh "$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe131-reviews/8bfd61056069ee43307aedbec9af8c474bb91c49d5aeaf9bd713be495c063f53.spent.json" | cmp - review.json
```

- 原始冷 A 负收据 output/coldA/result.json 的 SHA-256 为 bf99332ab9c058ab5e90b9137962dd74d713ad0a564529ab1e5e4d4260eb8a49。
- 独立复读 review.json 的 SHA-256 为 0dff05cd3c702388bbf7bb24623186d9797f78e5643f76ecc4f2f4b87a8c838e。首次禁启动复读耗时 0.320 秒。
- pending 为原始未启动时封存的 97 件记录，状态只描述预封阶段。spent.json 为实际批锁，output/terminal.json 为正式终态。output/coldA/stopped-prefix.json 绑定 11065 行完整事件，gate0.ready 同时绑定 6723 行运行流。first.json、errors.jsonl、observed.json、finish.json 分别保留首错、发信号、回收和清场。所有成员列在 SHA256SUMS，清单自身由外层 ZIP 摘要覆盖。

长期保全的库外证据包 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe131-stop-20261215-5sfTKl9N.zip` SHA-256 为 `df07da167370305746772aa7f1d70f7787396b93ee5aaf354fab31423800e106`。独立解包复读用时 0.608 秒，与首次复读逐字节一致。评审另从长期库解开 148 项，核对原 97 项预封记录和单独存放的已消费审批记录，再次复现相同的 STOP。复核不启动游戏，也不签发新许可。
