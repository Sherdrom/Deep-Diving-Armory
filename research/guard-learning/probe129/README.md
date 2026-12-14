# 129-E · 双槽后继接续

本轮是离线接口验收。可在不改源码的情况下向 128 冻结树追加双局更新，并为两个新进程组装同一父版。仅处理 27255 和 ordered-six-striped/1。当前没有新原生许可。没有读取训练线在写的文件，也没有生成真实第 12 步。不得把包内 fixture 的数字或文件交给真实采集。

## 禁启动复核

本次 ZIP 的内层为 evidence，含原封不动的 128 脱敏 ZIP、126 已钉住的两份合成文件、手写更新包及两代原始夹具。外部核完整 ZIP 摘要后运行以下命令。只读工具不运行组装器的执行入口、不启动 C#、不重算梯度。

    set -eo pipefail
    sh verify.sh | cmp - receipt.json
    python3 -I -B code/resume.py root store | cmp - root.json

复核器从 ZIP 重新生成两代源码和计划、核签收时使用的 4 个进程和逐局前缀、按两流重建整局、重算行为并复核签收。34 项变异拒收结果单列在 negative.json，首次开发错误见 development/first.txt。只读复核不重做带独占写入的负例。

## 最短接续步骤

从仓库根使用下列入口。先取得评审已独立验收的训练 ZIP 及整包、四个成员和父子状态的外部摘要。把 next.example.json 复制成库外 request.json，填入新批键、按槽排列的两局键、更新 ZIP 文件名与 SHA-256 和四个实际 POSIX 成员路径。采集与更新 ZIP 均直接置于同一只读来源库。所有 JSON 请求按 UTF-8、sort_keys=True、separators=(',',':') 和一个 LF 保存。receipt 和 proof 只要求非空 JSON 对象，绑定原始文件字节，允许自定义目录和内部结构。模型和状态须用 110 原始规范格式。

    set -eo pipefail
    R="$PWD/research/guard-learning/probe129"
    Z="$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives"
    python3 -I -B "$R/resume.py" root "$Z"
    python3 -I -B "$R/resume.py" draft "$Z" request.json review.json

draft 只生成未批准清单。review.json 中的 request.pairs 为有序链，每项只含 capture 和 update。capture.path 指向含 plan.json、jobs.json、permit.json、freeze.json、spent.json、signed.json、receipt.json、bindings.json 及 P1、P2 的目录。每个槽位核两流、round1、episode、spent、accepted 和收据。update.paths 四键分别为 model、state、receipt、proof。下一代保留全部历史 pairs 再追加一项，更换顶层新批和两个新局键。首个真实来源只接受 128 的原始 native 目录和独立签收摘要。旧计划和同批、同父重复分派拒绝。

每跳 hops 记录两个来源包的摘要、签收、两份局记录、计数、退役号、四个成员摘要、完整父子状态与模型摘要、旧新动量摘要、优化器、步号、种子、游标及边摘要。根是 110 起三条真实单局边固定到 120-V 第 11 步。后续边的 draws 只计实际新请求，next 按两倍最大槽长计算。Python 和 C# 分别验证 64 项状态、权重与已给子动量的逐项关系、父摘要、同一优化器、下一步和退役序列。无信号跳步不冒充更新。只接受每边恰一次已审核更新。验证器不从训练收据猜测更新次数、不从回报重算子版，训练端的优化证明、同批去重、一次更新和真实子版重载结论必须由评审先独立核对，并把这些结论连同原件摘要绑定在批准的清单上。

评审须独立逐项核 review.json 的根、code、hops、plan、permit 和 lineage，并从可信渠道给出该文件的 SHA-256，以下用 PIN 表示。不能采用待运行目录自行宣称的批准。检查和组装可以在不启动引擎的情况下进行。

    python3 -I -B "$R/resume.py" inspect "$Z" review.json "$PIN" > checked-plan.json
    W=$(mktemp -d /private/tmp/dda-probe129.XXXXXXXX)
    python3 -I -B "$R/resume.py" prepare "$Z" review.json "$PIN" "$W"
    cmp checked-plan.json "$W/evidence/native/plan.json"

## 后续有独立许可时的运行边界

以下流程留给下一次获批执行，不属于本轮复核。评审另行提供独立批准记录，位于来源库固定的 probe129-approvals 目录，以审核过的清单摘要加 .json 命名。严格内容为 resume.approval(review) 的规范字节，键为 schema=pair-approval/1、scope=native、review、plan、permit、code（清单 code 对象的规范摘要）、training=false、engineStarts=2、retries=0。工具不会写入批准库。这里是本机受信文件边界，无公钥签名机制。审批目录须由评审管理，不能交给来源包或待运行进程写入。

    python3 -I -B "$W/evidence/source/offline.py" > "$W/evidence/offline.json"
    python3 -I -B "$R/resume.py" build "$Z" review.json "$PIN" "$W"
    python3 -I -B "$R/resume.py" dry "$Z" review.json "$PIN" "$W"
    python3 -I -B "$R/resume.py" native "$Z" review.json "$PIN" "$W"

仅真实域具备生产构建路径。每阶段复核原件及源码，build 使用原 124 编译器和 128 私有副本配方，dry 走原 128 双进程全链预检，native 须在正式机审前和封印后两次核批准。引擎开局前为父状态、批键和两个局键独占建锁，另保留批锁与单槽锁，失败不重开。保留 127 资源和压力门、4 秒错峰、单命、首终点、先同步预约再采样、回收握手与清场。未来批次复核在该批 evidence 目录内执行以下命令，再将独立签收、绑定和整包交评审。

    set -eo pipefail
    python3 -I -B source/check128.py dry | cmp - dry/receipt.json
    for slot in P1 P2; do
        python3 -I -B source/check128.py native "$slot" | cmp - "native/$slot/receipt.json"
    done
    python3 -I -B source/check128.py native | cmp - native/receipt.json

## 本轮实测与限制

- 128 原包、整批复核和产能复核通过。重读 25/12 个新多选，229→279，13 个未用号退役。本轮未消费真实抽号。126 的 0A 非对称合成例按 9/4 核回 229→247，隔号退役 5 个，未调用优化器。
- 两个手写过渡从 128 的 dry 夹具分叉，首个测试输入位于 237，未用 128 原生结果构造后继。两次装配都使用同一份代码，每次两槽各独立启动纯 BCL 测试进程。第一批手写步 12、深度 4，237→245。第二批手写步 13、深度 5，245→253。每槽 4 次新多选、3 次缓存、390 帧。合计 16 个模拟新请求，分数、概率及原 N 校验最大绝对误差均为 0。每槽包含同拍到期、个人终止及后续首终点。
- 夹具沿用冻结 C# 决策、选路和事件发端以及 Python 双流读者。测试驱动移除面向隔离宿主的哨兵探测和错峰等待，明确标为 harnessOnly。两个批次的槽位为串行独立进程。保留真实退出码和前缀握手，不证明本轮运行了正式监护。生产源保留原哨兵和错峰逻辑。合成树只能编译测试入口，生产编译显式拒绝。
- 初次开发夹具两个进程退出后未给导出器留 finish.json，被拒收为 unsigned。后续新夹具保存真实退出码，不改首错。禁启动复核器开发时首次导入 watch 所用的标准库 ctypes 被只读钩子拒绝，现先初始化标准库，随后拒绝新动态加载、派生、网络和写入。未修改原始收据。
- 预算从严计入 23 个无实压保护例、34 个变异、1 个重封正控、2 批接续、1 个开发拒收、1 个 126 非对称例和 1 个历史根核对，共 63/64 组。受测进程按 6 个 BCL、3 个夹具控制器、3 个手写输入生成器、1 个离线压力读者及 1 个变异驱动计 14/16，离线编译及禁启动复核另列。真实局、引擎启动、训练更新和授权均为 0。
- 真实下一步整包尚未接入，生产构建、原生进程、资源峰值和吞吐均未在本轮验证。真实训练线保有优化及写回职责。

本轮新增清单为 README.md、next.example.json、bridge.py、runtime.py、resume.py、stripe.cs、examples.py、fixture.py、reject.py、audit.py、verify.sh。采集执行路径只依赖前述四个工程核心文件和已钉定历史源，不依赖测试输出。测试包内代码位于 code/，first/、second/ 为各代私有只读证据，不含游戏资源和可执行成品。
