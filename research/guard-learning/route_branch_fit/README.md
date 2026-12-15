# 四局配对分支的首步验算

只提供内存数学函数。无启动入口、脚本式训练、文件输出、审批、重入账本或持久状态。加载 fit 时不导入上游，不改搜索路径。调用时复用相邻目录中的 route_context/branch.py 及 policy110/head.py，保留其原始目录关系。head.restore 会核对上游静态迁入配置 probe109/policy.json。使用独立解释器与 `-B`，避免同名模块和缓存写入。

## 接口

调用方提供完整 policy110 检查点字典和独立核准的 `pin = head.digest(parent)`。此层核父摘要和格式，不限定步号。第 348 批的发布身份、第 219 步、游标 12441、采集许可、原始双流、角色、同拍图和第七列、实际抽值来源、终局及重入全部由外层核验。只有新的整批签收件可以进入实际使用。本目录没有读过实局。

```python
import fit

# 外层核对原始来源和完整四局后，先保存并锁定以下对象的规范字节
expected = fit.estimate(parent, pin, games)
# 仅在外层核准一次执行后调用
branches, report = fit.update_pair(parent, pin, games, expected)
# 只读复核可以传入重新解码的这五项，不需要任何更新调用
assert fit.verify_pair(parent, pin, games, expected, branches) == report
```

- games 必须是四个字典的列表，顺序为 (a,27255)、(a,27262)、(b,27255)、(b,27262)。每项严格包含 game、lane、seed、reward 和 tickets。game 是四个不同的非空字符串。reward 是整数 1 或 −1，包括无决定而完整结算的局。
- tickets 每局从 0 连续编号，逐局内两席实际消费次序合并。仅新请求占号，空、单项、已消费未发与终点截尾均保留。缓存执行和回执不另加票。只用 (game,counter) 定位，不使用或推进父游标。
- 每票严格包含 counter、rows、mask、reach、draw 和 chosen。按原序至多 64 项，rows 是符合 head.validate_input 的六列，mask 仅收等长全真布尔列表。reach 为等长浮点列表，逐项在 (0,1]。draw 是 [0,1) 的浮点数，空集也必填。chosen 是从零起的整数下标，空集为 −1。以原 head.pick 逐票核实。若原 JSON 把 1.0 写成整数 1，调用方需先严格核原类型、范围和原始绑定后再转浮点。不能把缺列替换为常数，也不能传入多余的事后标签。
- estimate 的 source 绑定有序四局完整内容，每局 source 绑定该局，票据摘要绑定局键及整张票。返回每票父概率摘要、所选概率、两臂末八项未乘回报的导数、每局未乘回报的尾项之和与整批 gradients.R、gradients.C 各 72 项。外层须封住完整 expected，复核不可只传两条向量。首读以前若两个同号票互换且仍各自满足输入约束，单靠这个精简结构不能独立识别，须由原始局键及票据证据拒绝。封住 expected 后互换内容不同的票会被拒绝。

## 算术与复核

R 读取逐项 reach，C 在原始 reach 通过相同检查后才把每项换为 0.25。两者从同一宽度 8、读出与分支速度全零的 attach 起点出发。逐票核对两臂与父版的初始分数、概率和贪心下标。父版的权重、旧动量、版本、谱系和游标保存在原格式 base 中，不继承为分支优化器的速度。

对多选票，按原抽值选中 a，分支隐藏向量为 h。首步 log π(a) 的前 64 项精确为零，末 8 项按 Σ pᵢ(hₐ−hᵢ) 计算。逐局先累加，乘一次局回报，四局之和除以 4。空和强制均贡献零。没有任何多选时，两臂均显式 SKIP，传 None 给原 apply_gradient，更新数仍为 0，比较均值为 null。存在多选但某臂导数抵消为零时，仍按该臂真实零向量执行一步，报告实际变动项数。

estimate 和 verify_pair 均不调用 log_gradient 或 apply_gradient。另按原顺序逐项累加 (1[i=a]−pᵢ)hᵢ，作为 binary64 一致性对照。独立差值法与顺序法逐票及整批绝对误差上限 2e−12。update_pair 先重建并严格比对完整 expected，再对两臂分别用原 log_gradient 核每票、整批及参数域，两者都通过才各调用一次原 apply_gradient。速度为 0.5 × 初速 + 梯度，权重增加 0.24 × 速度。按顺序法独立计算预期快照，逐项核类型、数值、签名零、父版、previous、特征版本、更新计数及全部权重和速度，再用预期摘要调用 branch.restore 复载。自改后重新算自身摘要不能过关。

report.arms 中 snapshot 为原格式分支摘要，gradient 为顺序法整批梯度摘要；与独立差值法允许末位舍入差。comparison 在同一批多选票上分别给出 parent_to_R、parent_to_C、R_to_C。每票列原选概率、最大概率、首个最大值下标、沿用原抽值的下标、最大概率绝对差、TV 及原选概率差（后者减前者）。TV 为概率差绝对值和的一半。汇总按多选票等权，训练按局等权。没有重放分叉后果，不能推断胜率。

## 手写示例

从仓库根运行，示例用第 2 步手写父版及局内合成抽值，不使用旧候选或实际原生局。

```sh
cd research/guard-learning/route_branch_fit
python3 -I -B -S test_fit.py -v
python3 -I -B -S -c '
import sys
sys.path.insert(0, ".")
import fit, test_fit
p, pin, games = test_fit.example()
e = fit.estimate(p, pin, games)
b, report = fit.update_pair(p, pin, games, e)
assert fit.verify_pair(p, pin, games, e, b) == report
print(report["comparison"]["tickets"][0]["predictions"])
'
```

例中只有 a0 含一票多选。空、强制之后，票 2 的两项旧六列都是 [0,1,0,0.5,1,0.2]，第七列为 [0.75,0.125]，抽值 0.49，选中下标 0，回报 +1。两臂初始所选概率均为 0.5。R 的末八项梯度为 (h₀−h₁)/8，更新后原选概率约 0.5014641691。C 两项完全相同，更新后仍为 0.5。测试还覆盖负回报改选、多局异号、全批无多选、错序、错抽、错父、跨局换票、预期篡改、第二臂梯度异常、旧游标变动及重新封装的单浮点位改动。
