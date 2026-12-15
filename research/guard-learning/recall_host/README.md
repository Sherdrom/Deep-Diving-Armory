# 个人线索记忆的纯库对照

工程目录仅供离线复算。没有原生宿主、游戏对象、行动调用、消息发送、训练、采集、审批或许可入口。与 authority_host 的版本、目录和收据完全分离。候选默认按 read_policy.json 的 guarded 规则读取。raw 是保留的无约束反例。

## 复建

在 research/guard-learning 下执行。依赖本机已安装的 intent_port/build.py 所列 Roslyn 和 .NET 8 引用包，单线程编译，无还原。脚本只读钉住的输入，在独立空目录中编译并运行。只需要驱动时，用 build.py 代替 check.py，下列 audit 和 cmp 仅用于 check.py 生成的样本。

```sh
set -eu
set -o pipefail
umask 077
W=$(mktemp -d /private/tmp/dda-recall.XXXXXXXX)
python3 -I -B -S recall_host/check.py "$W" > "$W.report"
cmp "$W.report" "$W/receipt.json"
python3 -I -B -S recall_host/audit.py "$W"
SHA=f0f2230c4ffe9fcbf96063cf0ffbb09a560bbe155300b692a95dd6ec87b66b9f
DOTNET_EnableDiagnostics=0 DOTNET_PROCESSOR_COUNT=1 /usr/local/share/dotnet/dotnet "$W/Recall.dll" \
  intent_graph/model.json intent_modules/model.json intent_recall/model.json "$SHA" \
  < "$W/input.jsonl" | cmp - "$W/vectors.jsonl"
```

单独运行 C# 用例时，在 SHA 后加 `--self-test`，不传标准输入。包内 `evidence` 为同样的目录结构。禁启动复算只执行 `python3 -I -B -S recall_host/audit.py sample | cmp - sample/audit.json`。同版编译器下可在空目录重建。输出浮点字节跨运行库或架构可能不同，数值核验按每个数绝对误差 2e−11 及选项精确相等。

## 向量接口

UTF-8 JSONL，每行一次前向，输出逐行同序。标准输入第一行实例见 sample/input.jsonl。模型与契约完整摘要见 build.py 的 PINS，启动时三个实际模型的字节均硬核。每条输入必须包含下列字段。

* `scope` 为 [game,seat,actor,life]。非空字符串和整数按类型分离。每生命独立。确证终止传 `{"op":"release","scope":["game","h0",31,1]}`，同身份不能复活。跨局需更换身份。
* `now` 为模拟秒。`ids` 是本拍有序正整数舱号，`at` 是本人下标，`own` 是对齐的原始到访年龄秒数或 null。`signal` 为 null 或仅含 goal、age、confirmed、covered 的本人观察。goal 使用舱号。成员属性严格匹配。
* `x,links,scene,extra` 是原 G1 节点、邻接表和原观察。图顺序与 ids 相同。`old` 为 null 时只用本人上次已提交的 Hidden，初始零。独立数值校对可显式传 64 个数替代该次旧向量，其来源需由调用者保证。提供的全部序列均使用 null。
* `legal,mask,keep` 取本人原生有序新目标域、同序布尔掩码、保持项或 null。links、at、keep、legal、probes.node、输出 choice 均用零基节点下标。缺授权域显式传 legal 或 mask 为 null，整图关闭读、choice=null、commit=false。已知空域为两个空数组，与缺测分开。原有效目标和当前线索标记必须与真实所在行和场景一致。六跳用 G1 实际 inverseHops，不独立探路或授予资格。
* `probes` 是只读数组，可空。每项 `{node,local}` 中 local 为四行八列，顺序 space、cooperation、state、interaction。可用多项在同一目标上对照不同本地特征。四分数仅供数值检查，没有额外行动许可。
* 可选 `mode` 为 guarded、off、raw，省略用 guarded。也可只传 `enabled` 布尔值代表 guarded 或 off。可选 `commit` 默认 true。false 丢弃预览和本次新 Hidden，便于同已提交前缀分叉复算。有效的返回才可提交。无效输入拒收退出。任何读取模式下均按相同规则存储已确证观测。
* 输出 `rows` 是按舱号取回的旧记录，当前同舱新鲜信号已经去重。`readable` 是通道是否开放，不等于该舱已有记忆或可行动。`used` 为实际投影输入。`encoded,u,addition,first,nodes,after,fused,scores,value,choice,modules` 分别给出共享编码、原首层线性值、增量、第一层 tanh、第二层、GRU、融合、全节点 Actor 分数、Critic、选择及同一目标的四个 G2 分数。modules 逐项保留 node 与四个具名头。choice=null 时从 hasDomain 区分未知与空域。

## 检查范围

* build.py 在按摘要核回原件后保留原 GraphModel 作逐位基准，仅对独立 RecallGraph 作一次性源码投影。插入点位于 neighbor1 偏置之后、tanh 之前，32×2 无偏置。原 GraphNavigation 的选择循环和 ModuleModel 原样取用。G1 的 GRU、当前线索、候选次序、动态掩码均不改。没有注入额外 GRU。
* PersonalRecall.Read 创建一次只读快照。按生命与舱号保留发生时刻及 covered，提交前不可见。新预览淘汰旧票据，Commit、Discard 只能消费原实例一次。到访、换图消失、过期在新快照中清理，丢弃不写。临时屏蔽不删除记录。Release 清空并禁用本生命。
* Cases.cs 有 68 项断言，包括跨身份、同值异票、死亡释放、预留、访问容差、过期、局间、重排、无合法目标、门控和原 G1/G2 逐位回退。check.py 按摘要从合成输入代码中只提取指定类和函数，不加载 torch、训练或优化器。用同一前缀的 off、raw、guarded 对照，条件查询全部丢弃，在首次自由决定处截止。全量统计与摘要见 receipt.json，64 对另加三舱例见 pairs.json。保留 3 舱、15 舱、covered 和不同节奏共 234 行，含 6 次释放。其余全量流只存汇总摘要，可用 check.py 重建。
* 样本第 40–42 和 83–85 行是同末拍、之前分别听到 202 或 303 的首次自由决定。off 均取 202，guarded 分别取 202 和 303。第 19–21 和 62–64 行在同一前缀提供新的确证线索，guarded 回到 off。独立 audit.py 按记录时刻和掩码重建记忆，用 Python 标量公式逐项核保留样本及同目标的四个头。
* 64 对的 128 个新确证竞争方向中，raw 有 114 次从新地点改去旧地点，guarded 为 0。只有旧线索时 64 对的首次自由决定都能区分此前地点。这是固定合成条件下的读取通路与反例复现。未接原生时钟、消息送达、执行、任务收益或胜率。部分行置零时，其他节点仍可通过聚合改变分数。
