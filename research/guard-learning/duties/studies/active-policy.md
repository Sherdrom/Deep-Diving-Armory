# 离线移动方候选网络

此接口只接受 `room-duel/1` 的 Board 与本人拍前 View。任务适配和候选头的完整名称是 `room-duel/1:runner-residual-tanh/1`。没有原生任务适配、GRU、记忆训练或联赛写回。第 86、87 轮哨站模型、第 88 轮本人回放、第 89 轮六列描述均不能载入本头。

## 执行

每拍每个合法邻点独立通过同一 8→8→1 网络。输入依次为可见搜寻方合法移动中同点或交换的比例、当前到出口距离减候选到出口距离、此前到访次数除 12、度数除以度数加一、是否出口、对方是否可见、候选到可见对手的距离除 3、含当拍的剩余拍数除 12。看不见时第一项和第七项为零，第六项区分不可见。房间标识只查图和本人轨迹，绝对编号、图名、席位、对方私有抽数和未来信息不进入网络。

冻结起点 A 为 avoid/1。每拍按其原三元成本升序，有几种严格更小的不同成本，基础分就取该数量乘 −0.5。相同成本保持相同分。加上带偏置的 tanh 隐层和无偏置线性读出的残差。隐层参数按种子确定，读出初值全零。贪心取最大，精确并列用原顺序和本拍唯一私有抽数。这个等序变换只保证初始贪心动作相同。训练时按分数的稳定 softmax 抽样，和贪心行为有区别。

整批同一版参数，原生于离线模拟器的对手独立行动。双方选择一起进入下个状态，原裁判次序为同点、交换、出口、12 拍超时。T 的每局信用为逃脱 1，否则 0。P 仅将自己 32 个终局信用按预定索引在同对手内重排。每局各拍 log 选择概率的梯度相加，乘指派信用，全批平均后乘 0.6 加到参数上。一步中使用的图位置始终来自本臂当前策略，绝不借另一臂后续。各种子各臂只交付第八批末模型。

## 使用冻结参数

从 `research/guard-learning/duties` 运行。下面示例要求先核对包外提供的收据和包哈希，root 指向本轮解包目录。加载器不另开局。

```python
from pathlib import Path
from harness import escape_study as lab, escape_head as head

def load_runner(root: Path, arm="T", seed=90001):
    receipt = lab.read(root / "receipt.json")
    bank = lab.read(root / "main/models.json")
    head.require(receipt["experiment"] == "formal" and
                 head.sha(bank) == receipt["per_track"]["models.json"], "model bank")
    name = f"{arm}/{seed}"
    proof = lab.read(root / "main/train-proof.json")
    head.require(proof["models"] == head.sha(bank), "unaudited bank")
    return head.restore(bank[name], head.sha(bank[name]), arm, seed)
```

得到的 Policy 通过 `choose(board, view, draw)` 选出一个合法动作。检查点包含执行契约、字段顺序、父行为摘要、种子、臂、末版参数和八次训练更新的来源摘要。基准与诊断列固定，不能将诊断在位当作起点或替换候选。

## 复核

```sh
PYTHONPATH=. python3 -B tests/test_escape_study.py -v
bash /path/to/unpacked/verify.sh
```

第一条仅用于另行开发测试，运行小型隔离夹具。第二条才是本轮只读核验，禁止训练和开局。需要原本机 ResearchArchives 下第 69、82、89 轮归档和本轮源码。核验按原记录逐拍重建视野、私有流、动作、最终判分和梯度，核对实际指派、冻结身份、各图配对及整图区间。报告的 transitions 为参照分数到目标分数，−1 被截、0 平、1 逃脱。paths 为完整轨迹有差异的对数，scores 为终局净分有差异的对数。不同轨迹可以有相同结果。两种子合并时同一 A 或 I 位置只实跑一次，分别配给两颗种子，不把重复参照当成新图样本。
