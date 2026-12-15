# 原生开发评估的只读对账

适用版本为 `235303394861aa6598474a6f4b0bd44cf2d22757`。只接受评审已独立验收的 `native-eval-receipt/1` 成功 ZIP。评审在包外核发布身份、资源监护、独立读者验真和 L/L 谱系，并在看分前固定计分计划。外部清单及两枚 SHA 由评审提供。自算 SHA 不提供真实性、启动、训练或晋级资格。

此版固定评估代码摘要 `dad32efbf6744bee912c07e4cc9e8188be31284036460dc7ff630e30f835d405`。原生评估沿用第 204 批的选路接口，接入严格的转化协程清场检查。两名追猎者按本组编号排序，入侵者始终在第三个角色槽，不假定其编号最大。场景、职责和实际参赛者必须同时匹配。

## 原生历史回归

在本目录运行 `python3 -I -B -S test_history.py -v`。仅从本机长期库读取两份已钉摘要的原件。第 122 轮 N 两局的 11 和 5 次选择、4 次同帧到期送达均可独立核回。第二局有 5 个旧对象存活，入场检查必须拒收。第 204 批四个 L 开局的 118 份原生建议可逐项重算，即使给训练包改挂评估域名，原训练抽数也必须逐项拒绝。测试不改旧判，不签发成绩。

## 输入

每次传一份 `eval_splits/score.py plan` 生成的原文件和一个普通 JSON 数组，两个摘要均为原文件字节的 SHA-256。三种对比分三次执行，不复用任一包。六个几何按 `n8dev01`、`n8dev02`、`n8dev03` 各一包，每包两臂。每个重复覆盖整份计划。选子集时每个 set 的 registry 仍由对应 `openings-0X.json` 完整规范化，实际 seeds 取计划在该 set 内的有序子集。禁止用总表代替分组或在原文件上改写。规范化为 UTF-8、按键排序、无多余空白、默认 ASCII 转义和单 LF。

下面是同一 set 测两次的清单形状。对每个所需 set 各给一组。series 和 repeat 由外钉清单绑定，ZIP 内没有这两个计分字段。childSlot 固定为首次 a、第二次 b。L/L 必须与计划中 A、B 的 model 与 state 分别匹配。

```json
[
  {"repeat":1,"series":"dev01","childSlot":"a","archive":"/absolute/one.zip","sha256":"<ZIP SHA>","receipt":"<receipt.json SHA>","request":"<REQUEST>","approval":"<APPROVAL>"},
  {"repeat":2,"series":"dev01","childSlot":"b","archive":"/absolute/two.zip","sha256":"<ZIP SHA>","receipt":"<receipt.json SHA>","request":"<REQUEST>","approval":"<APPROVAL>"}
]
```

## 复核

从仓库根目录运行。程序只向标准输出返回完整 JSON。失败退出非零并在标准错误报告原因，缺臂、缺组、截断和重复均无分数。默认报告带逐包物理槽、逻辑臂、原行偏移、首终点、死亡、票数、投影摘要和完整 score。offset 为 0 起的已跳过行数，endpoint 为局内 1 起的事件行，原行号是二者相加。

```sh
d=research/guard-learning/eval_review
python3 -I -B -S "$d/test_review.py"
review_evidence() {
  python3 -I -B -S "$d/review.py" --plan "$PLAN" --plan-sha "$PLAN_SHA" \
    --list "$LIST" --list-sha "$LIST_SHA" "$@"
}
review_evidence
```

如需保留投影，由调用方指定全新库外文件。核过报告中的 projection 字段后，用它作为 RESULTS_SHA。再次计分和适配器的 `--emit score` 应逐字节一致。

```sh
set -eo pipefail
review_evidence --emit projection > "$OUT/projection.json"
review_evidence --emit score > "$OUT/score.json"
python3 -I -B -S "$d/../eval_splits/score.py" score --plan "$PLAN" --plan-sha "$PLAN_SHA" \
  --results "$OUT/projection.json" --results-sha "$RESULTS_SHA" | cmp - "$OUT/score.json"
```

## 证据和限制

* `trusted.py` 核 ZIP、全量 SHA256SUMS、评审指定收据、请求封存树、批准摘要绑定和读者身份。仅从固定 SHA 的本地源码加载函数。ZIP 只读字节，既不解包也不运行内含脚本。生产端仅另读长期库 `probe131-stop-20261215-5sfTKl9N.zip` 的构建元数据 `evidence/pending/source.json`，可用 `--build-witness` 换同件路径；固定成员 SHA `eadaaa1b138f408fef917e7873f6c3b01f53835cbdfcfafe0ffbc98952e7d72d`。不使用该批成绩或改变原判。
* build 为 engine 清单中 DDA Server DLL 实际内容 SHA `0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d`，须匹配当局加载模块。profile 为 eval.template.profile 规范 SHA `0f3f5d5477f04f9f4ec5876ab014ce172902ad7eb58a96d962b6db834291b1fa`，逐一对齐实际三人。两份资源来自该 DLL 对应的构建输入清单，核 MacServer.csproj → ServerItems.props → SharedItems.props 嵌入声明的已审版本。巡查权重另有 graph.weights 和原文件交叉核查。通行权重只有构建来源证明，运行时未单独提取资源。不同 DLL、仅有旧 107 DLL 或无此凭据均拒绝。
* `review.py` 从实装、PID 与出生、注册、前缀字节、逐局签收、清场及退出取证。process 绑定请求、槽、冻结、PID、出生和 nonce。raw 取 binding 到 round_end 和 starts 到 positions 两段原字节摘要组成的规范对象 SHA。receipt.sha 取原收据 records[物理槽][局序] 的规范 SHA。外层技术审核仍是前置，计分不重新监护进程。
* `streams.py` 用实测命令、每帧资格、原始 DDARAID 和单命引用核首次终局。只为本地 probe113 单命读者将 proposal 对应到 neural，保持原行号。复核八张旁表、六列、图顺序、N 原分、L 独立域抽数、实际回调与闭合。F 核职责和累计样点，选路诊断为 null。无路由但完整终局仍计一次。只将非空新排名投影为票，未发、恢复及截止不补有效数。由 score.py 再判首终点与有效数，另按逻辑 B→A 重建转移、每几何差和等权总差。
* 测试只用手写行及已冻结的离线模板 `probe134-offline-20261215-aFx8tonJ.zip` 中 jobs.json。双臂、双局、角色反转及错绑、死亡、截断均以合成输入核验，未使用新评估成绩或训练材料。合成测试不构成实机 ZIP 验收。
