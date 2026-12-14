# 122-V 常驻跨局取证

版本 resident-boundary/1。只核两份外部钉住的旧记录，108 formal 两局与 121 native/N 一局。既有 PARTIAL 和 STOP 不变。工具不产生运行、训练或验收许可。

## 复核

解开交付 ZIP，进入含 plan.json 的内层目录。保留两份原包在 `$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/`。用 Python 3.9+ 在该目录运行

```sh
set -o pipefail
sh code/verify.sh | cmp - receipt.json
```

只读子进程直接从两份 ZIP 按名取证，核对程序版本、原收据及材料摘要，禁写、禁开子进程和套接字。它按闭合反查原始执行、回调与前次可见性，独立找首终点和边界，核对主核的逐条索引。原包自带的只读回执另行比对，未用其计数替代取证。两个主报告的 eventChoice、phase、sampleRows 是 events.jsonl 的一基行号。enter、before、descriptor、rank、execution、closed、firstCallback、lastCallback、closure 为 runtime.jsonl 的一基文件行号，第二局不折回。delivered 为后一次 before 的行号和帧，空值仅表示无后续可见证据。cache 每项为 enter 行、帧和本局执行序号。

## 后续适配

在独立受信调用方把同一进程已冻结的材料以字典传给 `boundary.audit(bundle, expected)`，再让单独的只读进程用 `reverse.compare(bundle, report)` 核对。expected 是外部固定的 `intake.pin(bundle)`，不能让提交方自授。新归档须先独立验证进程身份、启动归属、部署和身份清单，再新增只读适配，勿把新来源冒充上述两批。字段见 intake.frozen 的返回值和 cases.pair 的最小手写样例。顶层为 schema、source、tracking、pid、jobs、events、runtime、sidecars。任务按执行序登记，每局有唯一 episode、模式、开局、几何、布局、角色、起始房间。保留有序原始日志，八个旁表须逐行一致。拒绝未知协议，不为未覆盖的空列表调用、无排名重启执行、同帧未闭合替换或 life 死亡分支猜测映射。无决定但具备终点、closure 和清场可审计。

进程与局键分层，局内再按席位关联 call、排名、执行 seq。缓存只许复用仍在本局本人活动表的目标。紧邻 enter 的明确 native_deadline 同帧闭合可在 before 时被看见，须与本局已闭合原件全等，且排名 previousSeq 对应。空窗和上一局末条回执不得带入。108 的 choice 只有包摘要、次序、帧和目标，依赖与具名 runtime 内唯一顺序绑定，强度低于 121 直接记录的具名 ticket。表面等值且所有来源均被重新编造不在可检出范围。报告不推断未记录的内存或引擎状态。

## 时钟与资源

readyElapsed 是程序计时器读数，bootToReady 为两条事件墙钟差，external elapsed 包括宿主外围开销。loadToLoaded 只到加载完成，loadedToStage 包含布置，loadReported 从 Reset 前到正式推进前，不能与分段相加。simReported 和 stageToEndpoint 分列，108 在末采样后读 sim，121 在末次 PollLife 前传值。clearReported 覆盖 EndGame 至清理测点，endpointToClear 还含 actionend 等。任务从 stage 起按 60 Hz，30 帧取样至首终点。局内 tick、ordinal、角色回执和新选计数重置，worlds 与物理时钟跨局，global 还含不推世界的加载泵。三时钟误差界见 plan.json。

108 source/Probe.cs 的 Reset、Stage、Play、Clear 和 121 source/Entry.cs 同名方法是时点依据。pending 在 EndGame 后、事件表 Clear 前读取。活动表见 clear，和后续弱引用是否仍可达分判。108 每局按会话、世界、主艇、两席、入侵者顺序登记六项。121 没有相同跟踪，空数组记未知。121 seam/HunterPatrol.cs 和 PatrolBridge.cs 所示到期检查先于本人取回执。单次业务边界、堆字节和冷暖时间不能证明无泄漏、吞吐因果、同图实测隔离、策略强弱或新工程结果。
