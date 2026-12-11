# `bio-reviewer` 审查体系科学性评估与执行层（`bio-executor`）容错免疫设计

> **定位**：总设计师 & 项目验收官独立审查与架构设计文档（可独立交由其他 Agent 评估、讨论与分步施工）  
> **审查对象**：  
> 1. **冷审检验员**：[.codebuddy/agents/bio-reviewer.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md)、[.ws/templates/agents/bio-reviewer.md.tmpl](file:///data/Agent/xufa/workspace/.ws/templates/agents/bio-reviewer.md.tmpl)、[.ws/bin/ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py)、[REVIEW.md](file:///data/Agent/xufa/workspace/REVIEW.md)  
> 2. **执行层智能体与运行时护栏**：[.codebuddy/agents/bio-executor.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-executor.md)、[.codebuddy/agents/bio-executor-pro.md](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-executor-pro.md)、[.codebuddy/agents.config.yaml](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml)、[.codebuddy/settings.json](file:///data/Agent/xufa/workspace/.codebuddy/settings.json)、[.ws/bin/ws_loop_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py)、[.ws/bin/ws_hooks_dispatch.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py)

---

## Part I · `bio-reviewer` 审查体系科学性评估与全景生信审查设计

### 一、实盘现状核查：现有 `bio-reviewer` 合不合理、科不科学？

#### 1. 总体评价：架构方向科学，但“防作弊深水区”存在明确盲区
- **合理之处（值得保留）**：
  1. **确定性硬门禁 + 纯只读强模型冷审分工清晰**：格式/命名/表对齐/证据键行数核验已下沉给确定性脚本 [ws_gate.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_gate.py#L125-L371)（8 项检查 + `scripts_sha256` 篡改指纹锁定），让强模型 `bio-reviewer`（`model: glm-5.3`，仅授权 `[Read, Grep, Glob, ViewImage]`）专注于科学语义、视觉审图与跨文件核对。
  2. **零创作上下文隔离**：`bio-reviewer` 与 `bio-executor` 上下文隔离，不会因为写脚本时的沉没成本替自己找借口。

#### 2. 逐维实证核查（直接回答你最关心的 4 个点）

| 审查维度 | 当前实测状态 | 源码实证定位与发现的真实盲区 |
|---|---|---|
| **① 结果科学性**（方法与输入匹配、统计校验） | ✅ **已覆盖（较强）** | [bio-reviewer.md#L17](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L17) 明确核查“分析方法与输入语义匹配（`raw count vs TPM`、物种/基因组、重复数）”；[#L20](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L20) 明确阻断“未校正 `pvalue` 冒充 `FDR`、跨契约制造假象、合法空结果未物化哨兵、日志 `error` 但退出 0”。 |
| **② 端到端逻辑链与溯源性**（从第 1 步到最后 1 步是否连贯，还是数字凭空跳出） | ❌ **存在盲区（未显式追链）** | [#L18](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L18) 只查 **`report.md` 关键数字与 `results/` 实盘表格逐一对照（禁止 Docs Lie）**；[#L23](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L23) 泛泛授权读取 `scripts/` 与 `run_manifest.json`。<br>**核心漏洞**：清单**从未命令它把整条计算血缘逐段串起来验**（`input.*` → `scripts/run_all.sh` 依次调用的 `01..NN` 脚本 → 中间汇总表 → 下游绘图/汇总脚本 → `report.md`）。若下游绘图/报告脚本硬编码了数字、或消费了一个未进 `run_all.sh` 的手工陈旧文件，只要报告数字恰好抄对了 `results/` 里那张旧表，现行检查就可能放行。 |
| **③ 图表视觉质量与完整性**（越界、字号、遮盖、图例、漏图） | ⚠️ **有框架但有 2 个高危漏洞** | [#L10](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L10) 配有 `ViewImage`，[#L19](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L19) 写了配色方向（红=up/高、蓝=down/低）、不重叠不截断、图例齐全、全英文、占位图同检；`ws_gate.py#L251-L281` 也检查 `ACCEPTANCE.md` 非 `PENDING`。<br>**漏洞 A（多模态降级静默放行）**：当模型配置被切换（或当前模型不支持视觉/读图报错）时，提示词**未规定“看不了图严禁猜测”**，模型可能只读绘图 R/Py 代码就臆测出漂亮的 `visual_check`！<br>**漏洞 B（排版细则与全图覆盖缺漏）**：未明确要求 **字号可读性 / 密集坐标轴标签挤叠 / 多面板对比坐标范围一致（如 `fixed` vs `free` track） / 核对 `results/` 全量交付图零跳过**（且 `ws_gate.py#L351-L370` 当前也不校验冷审 JSON 是否覆盖了全部图片路径）。 |
| **④ 代码与项目规范合规性** | ⚠️ **半覆盖（偏依赖 lint）** | 脚本头/注释/命名由 `ws_gate.py` 调 `ws_script_lint.py` + `ws_naming_lint.py` 自动检查；但 `bio-reviewer.md#L16-L21` 的 5 条核心清单里**没有显式代码工程规范条目**，仅靠 [#L23](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-reviewer.md#L23) 笼统引用 `REVIEW.md`，难以稳定抓出“统计与绘图混写、静默 `try/except pass`、脚本硬编码阈值/绝对路径、大日志未写 `logs/`”等语义级违规。 |

---

### 二、真实科研与生信数据分析还需要审什么？——六大必查维度补全

站在真实生物信息学交付与科研严谨性角度，仅有上述 4 项仍然不够。真实分析翻车最高发的是**“代码没报错、图也挺好看，但生物学结论是错的”**。完整科学审查还必须补充以下盲区：

#### 维度 1 · 实验设计与统计学前提严谨性
1. **重复性质误判**：把同一文库的多次测序（技术重复）或单样本分块当成独立生物学重复跑 `DESeq2`/`t.test`；或组内 `n < 3` 时未降级/注明统计效力不足；
2. **混杂因子与批次共线性**：实验设计中分组与测序批次完全共线（Batch 与 Condition 不可分）时，强行跑去批次矫正会把真实生物差异一起抹掉；
3. **多重检验校正域（FDR family）**：全基因组筛完之后自己挑几个通路重算局部 FDR、或拿 `pvalue < 0.05` 当作“显著差异”；
4. **比较方向颠倒**：`A vs B` 到底是 `log2(A/B)` 还是 `log2(B/A)`？报告正文写“A 组高表达”，火山图/热图红色块在右边还是左边、样本标签和颜色方向是否完全一致？

#### 维度 2 · 生信领域“静默杀手（Bioinfo Silent Killers）”专项核查
这一类错误**不会抛任何 R/Python 异常**，却是生信翻车第一大户：
1. **基因组版本与坐标偏移**：`hg19` vs `hg38`、`mm10` vs `mm39` 混用；`BED`（0-based 半开区间）与 `GTF/GFF`（1-based 闭区间）直接拼接不转换导致全部特征偏移 `1 bp`；
2. **链方向（Strandness）**：非链特异 vs 链特异 RNA-seq 选错参数；启动子取 TSS 上下游时负链基因方向未取反（`+` 链减上游、`−` 链反过来减导致拿成基因内部区域）；
3. **基因 ID 映射损耗与静默丢行**：`bitr` / `biomaRt` 映射丢掉 30%+ 非编码/版本后缀基因（如 `ENSG0000012345.12` 未去版本号导致匹配率为 0）；一对多映射不做去重直接 `merge` 导致样本计数或表达矩阵行数静默膨胀；经典 Excel 日期化基因名污染（如 `MARCH1`、`SEPT2`）；
4. **背景基因集（Universe）错配**：做 GO/KEGG 富集时默认用全物种背景，而不是当前实验**实际检出基因集（expressed background）**，导致组织特异性基因被虚假显著富集；
5. **表观遗传（CUT&Tag / ATAC / ChIP）合理性基线**：IGV 可视化 `fixed`（同标尺比高低）与 `free`（各自归一化看峰形）标尺必须明确区分且不能混用下结论；MACS2 `--broad` vs `--narrow` 与目标蛋白特性（如 `H3K27me3` vs `CTCF`）必须匹配；IgG 阴性对照若信号高于实验组（`FRiP` 倒挂），禁止直接输出“显著富集”结论。

#### 维度 3 · 样本质控与“反挑选性汇报（Anti-Cherry-Picking）”
1. **静默剔除离群样本**：是否在未经 `contract.yaml` 授权和用户确认的情况下，以“比对率低/PCA 偏离”为由偷偷删掉某个不听话的样本？
2. **阴性结果诚实性**：当某个比较组 0 个差异基因或某条关注通路未富集时，是否按规范输出合法空哨兵并如实写明“未检测到显著差异”，而不是不断调宽阈值（如降到 `pvalue < 0.1, |log2FC| > 0.25`）强凑阳性图？
3. **相关性不等价因果**：观察性/时序聚类结论是否把“共表达/共开放”写成了“上游调控下游”的过强因果断言。

#### 维度 4 · 端到端血缘（Provenance）与计算可复现性（Reproducibility）
1. **脚本链条与产物对齐**：`scripts/run_all.sh` 从上到下删空重跑能否完整复现 `results/` 中的每一个表与图？是否存在只在交互调试时手写生成、未进入 `run_all.sh` 的孤儿表/孤儿图？
2. **输入-中间产物-终表单调一致性**：样本数（`n`）、总特征数、过滤后基因数、差异上下调计数在每一步交接中是否守恒或有合理解释的损耗说明？
3. **随机性与版本锁死**：UMAP/t-SNE/GSEA 置换检验/随机抽样是否全部显式固定了 `seed`？R 包/注释库版本是否记录在 `run_manifest.json` 或日志中？

#### 维度 5 · 出版级多模态视觉完整性（不仅是“不报错”）
1. **全量逐图核查（零跳过）**：`results/` 中交付图清单必须与逐张 `ViewImage` 检查记录 1:1 匹配；
2. **微小排版瑕疵筛查**：字号在缩放后是否过小无法辨认、长通路名是否被画布截断、热图样本名重叠、小数位数或科学计数法混乱、图例颜色条刻度与数值范围自相矛盾；
3. **图文数字一致**：图副标题/标注的 `n=xxx`、`r=0.xx`、`FDR` 星号必须与对应的统计表与 `report.md` 完全对等。

#### 维度 6 · 交付物卫生与敏感信息防泄漏
1. **客户视角脱敏**：交付报告、图标题与表列名不得暴露服务器内部绝对路径（`/data/...`）、测试用临时变量名或内部沟通笔记；
2. **产物对齐契约**：`contract.yaml` 的 `expected_outputs` 齐备，同时 `out_of_scope` 中被刻意排除的内容没有被“好心办坏事”偷偷实现。

---

### 三、科学分权架构：三层责任划分（避免把一切塞给 LLM 导致审查崩塌）

如果把上面 6 大类全部写成一条 80 行的超长 Prompt 全丢给 `bio-reviewer`，LLM 会出现明显的“**注意力稀释（Lost in the Middle）**”——顾了检查代码行数就忘了对照基因组版本。科学的治理方式是**“确定性规则归脚本，语义与视觉归 `bio-reviewer`，科学假设取舍归人类专家”**：

| 审查层次 | 承担者 | 具体负责的检查项（高效不重复） |
|---|---|---|
| **Layer 1 · 确定性硬校验**<br>（0 Token · 100% 稳定） | `ws_gate.py` 扩展<br>+ `ws_script_lint.py`<br>+ `ws_naming_lint.py` | 1. 契约批准哈希校验、`expected_outputs` 非空与刻意排除检查；<br>2. Markdown 表格对齐、证据键 `[表#rows=N]` 精确行数匹配；<br>3. 脚本命名/头注释/日志分流/绝对路径泄漏静态扫描；<br>4. **建议新增轻量图像体检**：用 Python PIL 检查每张 PNG 的分辨率、宽高比与非纯白/纯黑空白占位符；<br>5. **建议新增冷审完整度校验**：`ws_gate.py check_review` 校验 `REVIEW_VERDICT.json` 的 `visual_assets_checked` 覆盖 `results/` 所有图片，且**禁止含 `VISUAL_UNVERIFIED`**。 |
| **Layer 2 · 独立冷审检验员**<br>（强多模态模型 · 纯只读） | `bio-reviewer` | 聚焦 **确定性脚本算不出来的 4 类高价值语义工作**：<br>1. **端到端因果溯源**：从 `input.*` → `run_all.sh` → 中间表 → 下游脚本 → 报告结论逐段追踪；<br>2. **生信静默杀手 & 统计逻辑核验**：基因组/坐标/链方向/背景集/对比方向/样本异常处理；<br>3. **全图多模态精审**：逐张调用 `ViewImage` 检查排版可读性、标签遮盖、配色语义与坐标尺度一致性；<br>4. **语义级代码规范抽查**：统计绘图分离、硬编码魔数、可疑静默删样本或吞错模式。 |
| **Layer 3 · 领域专家最终裁决** | 用户本人（科学 PI） | 1. 审批 `contract.yaml` 中的科学口径与分组假设；<br>2. 决定真实离群样本是否剔除、争议边缘峰/通路的生物学解释取舍。 |

### 四、`bio-reviewer` 升级落地规格（直接对应 `bio-reviewer.md.tmpl` 改造）

1. **在 `.ws/templates/agents/bio-reviewer.md.tmpl` 中升级 6 条精炼清单**：
   - 第 1 条：**实验设计与生信硬坑**（方法与 `raw count vs TPM`、物种/基因组、`0/1-based` 坐标、链方向、背景基因集、对比方向、重复数及 `IgG`/对照合理性一致）；
   - 第 2 条：**端到端血缘溯源（强制追链）**：对照 `run_all.sh` 与 `scripts/` 调用顺序，确认从 `input.*` → 中间统计表 → 绘图脚本 → `report.md` 关键数字无断链、无手工孤儿表、无硬编码写死结果；
   - 第 3 条：**全量多模态图审与禁猜红线**：对 `results/` 与 `report.md` 引用的**全部**图逐张调用 `ViewImage`，核查红高蓝低方向、字号可读、不遮盖不越界、图例完整、全英文、`fixed vs free` 标尺标注一致、图数与表一致；**若当前模型不具备读图能力或读图失败，严禁推测，必须在 `visual_check` 写入 `VISUAL_UNVERIFIED:<path>` 并直接判 `verdict: "block"`**；
   - 第 4 条：**统计与逻辑阻断项**：`pvalue` 冒充 `FDR`、无依据私自剔除异常样本、阴性空结果未物化哨兵、日志含 error 但退出码 0、越过 `out_of_scope` 偷实现；
   - 第 5 条：**代码工程规范抽查**：统计与绘图分离、随机种子固定、无隐蔽 `try/except pass` 或 `|| true` 吞错、无硬编码用户路径或私改阈值；
   - 第 6 条：**整理与脱敏基线**：表对齐、证据键锚点、交付文本无服务器绝对路径。
2. **扩充结构化裁决 JSON 输出**：
   ```json
   {
     "verdict": "pass|block",
     "blocking": [{"file": "...", "line": "...", "issue": "...", "fix": "..."}],
     "nits": ["..."],
     "lineage_check": "input -> run_all.sh -> results -> report.md 逐段血缘结论",
     "bioinfo_sanity_check": "坐标系/链方向/版本/背景集/样本质控检查结论",
     "visual_assets_checked": ["results/.../fig1.png"],
     "visual_check": "逐图字号/配色/越界/坐标尺度结论；无法看图填 VISUAL_UNVERIFIED:<path>",
     "code_norm_check": "统计绘图分离/种子/吞错/路径硬编码抽查结论",
     "summary": "一句话总评"
   }
   ```

---

## Part II · 执行层智能体（`bio-executor` / `bio-executor-pro`）死循环与运行时意外全景诊断

> **直接回答你的问题**：“执行层智能体如果调用工具出现死循环或其他意外怎么办？当前系统有没有处理？”  
> **实盘结论**：**有初步处理（第 1 代基础熔断 + 升档角色配置），但目前只是“软提示提醒 + 纸面升档”，面对真实弱模型死循环、退出码为 0 的逻辑死循环、OOM/磁盘满等意外，存在 8 处实证防不住的漏洞。**

### 一、现状实盘体检：目前到底防住了什么、防不住什么？

先肯定当前已建好的基础防线：
- **Prompt 纪律**（[bio-executor.md#L24-L26](file:///data/Agent/xufa/workspace/.codebuddy/agents/bio-executor.md#L24-L26)）：要求“连续报错 ≥3 次或同脚本连改 ≥4 次未通 → 立即停手汇报”；
- **Hook 计数守卫**（[.codebuddy/settings.json#L51-L61](file:///data/Agent/xufa/workspace/.codebuddy/settings.json#L51-L61) + [ws_loop_guard.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py)）：每次 `PostToolUse` 用 `fcntl.flock` 记状态到 `/data/tmp/ws_loop_state_<sid>.json`，默认连错 3 次或同脚本连改 4 次会通过 `additionalContext` 注入警告；
- **升档角色预备**（[agents.config.yaml#L14-L16,L37-L50](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L14-L16)）：配置了 `bio-executor`（默认 `hy4flash-free`）与强模型 `bio-executor-pro`（默认 `glm-5.3`）及 `ws_agents_sync.py --model-failed`。

**但逐行源码核查后，以下 8 类现实死循环和意外目前完全防不住：**

| 编号 | 漏洞与失效场景 | 代码实证定位 | 后果 |
|---|---|---|---|
| **EX-1** | **软告警非硬熔断 + 触发即刻失忆** | [ws_loop_guard.py#L151-L173](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L151-L173) | 触发阈值后 `ws_loop_guard.py` 永远返回 `{"continue": True}`（仅注入文字提示），且第 152–153 行立即执行 `consec_fail = 0; script_edits = {}` **清零重置**！实测轻量模型（如 `hy4flash-free`）经常无视警告继续死磕下一轮，且状态写在 `/data/tmp/` 而不写任务 `.ws_state/`，后续审计查不到它一共熔断过几次。 |
| **EX-2** | **任意 `rc=0` 全局清零，导致“交叉工具死循环”漏防** | [ws_loop_guard.py#L134-L136](file:///data/Agent/xufa/workspace/.ws/bin/ws_loop_guard.py#L134-L136) | 只要执行任何返回 0 的 Bash 命令（比如 `ls`、`pwd`、`head`、`cat` 查看文件），第 136 行就把 `state["script_edits"] = {}` **全部清空**！Agent 只要“改 1 次脚本 → `head` 看一眼报错日志 → 再改 1 次脚本”，哪怕改同一个脚本 30 遍也永远不会触发 ≥4 次修改熔断！ |
| **EX-3** | **逻辑错但 `rc=0` 死循环完全盲区** | 同上（只看退出码） | 生信脚本常见“R/Python 正常退出 0，但产出 0 行空表/全 NA/`No genes mapped`”，Executor 反复调整参数重新跑每次都 `rc=0`，永远不会累计 `consec_fail`。 |
| **EX-4** | **只读复读死循环 & `PreToolUse` 连撞南墙完全漏检** | [settings.json#L53](file:///data/Agent/xufa/workspace/.codebuddy/settings.json#L53)<br>[ws_hooks_dispatch.py#L95-L115](file:///data/Agent/xufa/workspace/.ws/bin/ws_hooks_dispatch.py#L95-L115) | ① `PostToolUse` matcher 仅匹配 `Bash|Write|Edit|...`，不含 `Read|Grep|Glob`，对“死循环重复读同一个文件 20 遍”零感知；<br>② 若 Executor 一直尝试越权修改 `.meta.yaml`/`contract.yaml` 被 `ws_meta_guard.py` 在 `PreToolUse` 连续 `block`，`PostToolUse` 根本不会执行，同样可以无限撞墙烧光上下文。 |
| **EX-5** | **无总调用步数上限与“同类报错指纹”识别** | `ws_loop_guard.py` 全文 | 缺失 `executor_max_tool_calls` 总步数天花板；如果 Agent 轮流修改 `01_a.R`、`02_b.R`、`03_c.R` 并交替报同样的 `ModuleNotFoundError` / 缺失列名，单脚本编辑计数永远不超 4。 |
| **EX-6** | **致命系统意外无“第 1 次即停（Fast-Fail）”** | `ws_loop_guard.py` 全文 | 遇到生信高危意外——**OOM 被杀（`137`）、段错误（`139`）、磁盘空间满（`No space left on device`）、只读目录或关键输入软链失效**——现行机制还要傻等它重试 3 次（甚至连续 3 次 OOM 把宿主机内存拖垮）才提醒。 |
| **EX-7** | **重计算命令卡死/交互式提示无硬超时护栏** | `bio-executor.md` 全文 | 调用 `bwa`/`bowtie2`/`R`/`pip` 等忘记加非交互参数（如等待 `[y/N]` 输入或无限挂起），会耗尽整个会话等待窗口且可能留下孤儿后台重进程。 |
| **EX-8** | **“自动升档”和“模型挂了断点续跑”停留在配置注释里** | [agents.config.yaml#L14-L16](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L14-L16) | 虽然写了 `auto_escalate_after_failures: 3` 与 `auto_escalate_on_review_round: 2`，但无脚本状态机或主控强约束自动执行；且中途遇到 API 限流、超时断线换新模型接手时，缺少标准 `checkpoint.json` 与修改前脚本快照，容易“新模型从头乱覆盖一遍”。 |

---

### 二、执行层五道“免疫防线”系统加固设计

```text
  [bio-executor 工具调用]
           │
           ▼
  [防线 1A · PreToolUse] ws_hooks_dispatch.py
    ├── 检查 .ws_state/.executor_halted.json → 存在则物理 block (exit 2) 全部写/运行
    ├── 统计 PreToolUse 连续被拦截次数（>=3 次同样写锁死锁状态）
    └── 统计单会话总工具步数（>=40 预警 / >=50 硬熔断）
           │ (允许执行)
           ▼
  [工具执行（防线 3 · 非交互参数 + timeout 护栏 + 日志卸载）]
           │
           ▼
  [防线 1B & 2 · PostToolUse] ws_loop_guard.py v2
    ├── 致命快熔断信号？（exit 137/139/124、磁盘满、OOM、原始输入断链）→ 直达 Level 2 硬熔断
    ├── 相同报错指纹重复 >=3 次，或连续失败 >=3 次，或同脚本无成功自测连改 >=4 次？
    │     ├── 首次（Level 1）：写入 .ws_state/loop_events.jsonl，trip_count=1，注入停手警告
    │     └── 第2次（Level 2）：写入 .ws_state/.executor_halted.json → 下一轮 PreToolUse 物理锁死！
    └── 成功校验清零规则：只有“被改脚本自己被执行且 rc==0”才清该脚本计数（ls/head 不清零）
           │
           ▼
  [防线 4 & 5 · 主控接管决策]
    ├── 平台限流/超时/断线 → ws_agents_sync.py --model-failed + 读 checkpoint.json 断点续跑
    ├── Level 2 逻辑熔断 / 冷审打回第 2 轮 → 自动升档 bio-executor-pro 接管
    └── 致命资源/输入缺失 / pro 再熔断 → 交还人类专家拍板
```

#### 防线 1 · `ws_loop_guard.py` v2 分级硬熔断 + `PreToolUse` 物理锁
1. **引入两级熔断与持久化状态**：
   - 将关键熔断日志同步写入任务目录 **`<task>/.ws_state/loop_events.jsonl`**（即使会话切换、断线或交由 `bio-reviewer`/`ws_learn.py` 复盘也能查到确凿证据）。
   - **Level 1（首次告警）**：连续失败 ≥3 次、同脚本连改 ≥4 次、或相同 `(命令骨架 + 错误摘要)` 指纹重复 ≥3 次 → 记 `trip_count += 1`，注入严厉停手指令（**不清空 `trip_count`**）。
   - **Level 2（硬熔断物理锁）**：`trip_count >= 2`、或触发防线 2 致命快熔断、或触发步数预算天花板、或 `PreToolUse` 连撞南墙 ≥3 次 → 写入 **`<task>/.ws_state/.executor_halted.json`**（记录熔断原因、最后报错行、快照引用）。
2. **`PreToolUse` 物理强制停机**（在 `ws_hooks_dispatch.py` 中新增前置检查）：
   - 一旦目标任务存在 `.ws_state/.executor_halted.json`，所有 `Write|Edit|Bash`（除只读查看与指定解锁命令外）直接返回 `decision: "block"`（`exit 2`），从系统层面**彻底剥夺失控执行员继续盲改的能力**；
   - 仅当主控完成升档切到 `bio-executor-pro` 或由用户人工核查后执行 `python3 .ws/bin/ws_loop_guard.py reset --task-dir <dir>` 时才清理锁文件。
3. **修复 `rc=0` 误清零与新增 3 类盲区检测**：
   - **精准清零**：只有当 Bash 命令确实执行了 `script_edits` 中某脚本（如 `Rscript scripts/02_deg.R`、`bash scripts/run_all.sh`）且 `rc == 0` 时，才清除对应脚本计数；`ls`、`head`、`cat`、`ws_table_peek.py` 等只读探测命令**绝不重置编辑计数**；
   - **同类报错指纹去重**：对非零输出的末尾关键报错提取规范化哈希（剥离行号与时间戳），同一错误反复出现 ≥3 次直接熔断；
   - **`PreToolUse` 连撞拦截**：`ws_hooks_dispatch.py` 记录连续被守卫 `block` 的 `(tool, target)`，连撞 3 次写入同一 `.executor_halted.json`；
   - **总步数天花板**（可在 `.ws/config.yaml` 配置 `harness.executor_max_tool_calls`，默认 `50`）：第 40 次工具调用注入“预算收尾提醒”，第 50 次强制硬熔断防无限上下文燃烧。

#### 防线 2 · 致命意外“即时快熔断（Fast-Fail on Fatal Signals）”
`ws_loop_guard.py` 对以下高危信号**零容忍（第 1 次命中直接写入 Level 2 `.executor_halted.json`）**，禁止 Agent 靠“多试几遍”碰运气：
- **内存溢出（OOM）**：`exit_code in (137, -9)` 或 stderr 命中 `Killed` / `Cannot allocate memory` / `std::bad_alloc`；
- **段错误/核心转储**：`exit_code == 139` 或命中 `Segmentation fault`；
- **命令超时杀停**：`exit_code == 124`（配合防线 3 `timeout`）；
- **基础设施硬故障**：输出命中 `No space left on device`、`Read-only file system`、`Input/output error`、或指向 `input.*` 的 `No such file or directory` 断链。

#### 防线 3 · 生信长命令防卡死与非交互护栏
在 `.ws/templates/agents/bio-executor.md.tmpl`（及 `bio-executor-pro.md.tmpl`）固化运行时命令规约：
1. **强制非交互标志**：所有工具调用禁待用户输入（如 `yes`/`--yes`/`-y`/`--batch`/`export DEBIAN_FRONTEND=noninteractive`）；
2. **重计算硬超时包裹**：耗时比对/定量/矩阵运算推荐外包 `timeout <sec>`（如 `timeout 1800`）并将全量日志卸载至 `results/logs/<step>.log`，禁止直接把百兆日志刷进上下文；
3. **开工资源前检**：运行占磁盘/内存步骤前强制先执行 `df -h` 与 `ls -lh` 验证输入大小。

#### 防线 4 · 轻量断点（`checkpoint.json`）与脚本防毁坏快照（`.ws_state/backups/`）
解决“模型中途崩溃/换模型重来把已通脚本改烂”的痛点：
1. **步骤断点记录**：每完成并验证 `plan.md` 中的一个步骤，由脚本/执行员更新 `<task>/.ws_state/checkpoint.json`：
   ```json
   {
     "completed_steps": ["01_qc", "02_deg"],
     "verified_outputs": {"results/deg/deg.tsv": "sha256:..."},
     "next_step": "03_enrichment",
     "last_blocker": null,
     "updated_at": "2026-12-11T15:30:00"
   }
   ```
2. **覆写前单份历史快照**：当修改已验证通过的 `scripts/NN_*` 时，保留 1 份最近可运行快照到 `.ws_state/backups/<script>.bak`，使新模型/回滚操作 10 秒可逆。

#### 防线 5 · 主控自动化升档与故障切换决策树（落地 `agents.config.yaml`）
把 [agents.config.yaml#L14-L16](file:///data/Agent/xufa/workspace/.codebuddy/agents.config.yaml#L14-L16) 目前仅作说明的字段真正变成主控硬规程（写入工作空间流程规范）：

| 意外类型 | 判定信号 | 主控标准处理动作 |
|---|---|---|
| **平台限流 / 网络超时 / 空返回** | 子代理调用报错或返回空且无熔断锁 | **同档切换**：执行 `ws_agents_sync.py --model-failed bio-executor` 右移模型，带 `<task>/.ws_state/checkpoint.json` 启动新会话断点续跑。 |
| **逻辑报错 / Level 2 硬熔断** | 任务存在 `.ws_state/.executor_halted.json`（非 OOM/磁盘满） | **自动升档**：读取 `loop_events.jsonl` 与 `checkpoint.json` 生成交接摘要，调用 `ws_loop_guard.py reset` 解锁后**强制换派 `bio-executor-pro` 攻坚**。 |
| **冷审第 1 轮未改通** | `REVIEW_VERDICT.json` `round >= 2` 仍 `block` | 对齐 `auto_escalate_on_review_round: 2`，后续修复自动升档由 `bio-executor-pro` 接手，严禁廉价模型反复试错消耗 3 轮上限。 |
| **致命资源故障 / `pro` 也熔断** | Fast-Fail（OOM/磁盘满/数据断链）或 `pro` 再触发 Level 2 | **彻底停机交还人类**：停止一切自动委派，向用户呈报完整事故现场与人工决策选项。 |

---

### 三、改造优先级路线图与验证门禁（`RES-G1` ~ `RES-G6`）

#### 实施优先级排序
1. **P0（最先修复 · 堵住最高危失效面）**：
   - 改造 `ws_loop_guard.py`（实现分级熔断、`.executor_halted.json` 锁、`loop_events.jsonl` 落盘、精准清零修复、`rc=137/139/124` 与磁盘/OOM Fast-Fail）+ 改造 `ws_hooks_dispatch.py` 在 `PreToolUse` 拦截 `.executor_halted.json`；
   - 改造 `.ws/templates/agents/bio-reviewer.md.tmpl`（补端到端血缘追链、全图逐张 `ViewImage` + `VISUAL_UNVERIFIED` 强阻断、生信静默杀手与脚本工程规范）并同步 `bio-reviewer.md`。
2. **P1（随后加固 · 完整性与防盲区）**：
   - `ws_hooks_dispatch.py` 增加 `PreToolUse` 连续撞墙计数 & `executor_max_tool_calls` 步数预算；
   - `ws_gate.py check_review` 增加对 `VISUAL_UNVERIFIED` 硬拒绝与 `visual_assets_checked` 覆盖 `results/` 全图校验；增加轻量 PIL 图像空白/极端异常体检；
   - 在 `bio-executor.md.tmpl` / `bio-executor-pro.md.tmpl` 与主控工作流规范中加入 `checkpoint.json`、非交互与 `timeout` 护栏及自动升档决策树。
3. **P2（体验增强）**：
   - 脚本覆写前自动存 `.ws_state/backups/` 单份快照；在 ControlTower 看板展示任务 `.executor_halted.json` 红标与一键人工复核解锁。

#### 验收门禁清单（`RES-G1` ~ `RES-G6`）

| 门禁 | 验证内容 | 实测通过标准 |
|---|---|---|
| **`RES-G1`** | 硬熔断物理拦截生效 | 模拟连续失败/双轮触发写入 `.executor_halted.json` 后，`ws_hooks_dispatch.py pre-tool-use` 对 `Write/Edit/Bash` 返回 `exit 2` + `decision: "block"`；执行 `ws_loop_guard.py reset` 后恢复允许。 |
| **`RES-G2`** | `ls`/`head` 不再误清脚本编辑计数 | 连改同一 `scripts/01_x.R` 2 次 → 跑 `ls`/`head` (`rc=0`) → 再改同一脚本 2 次，**仍准确触发 ≥4 次修改熔断**；只有真正运行该脚本且 `rc=0` 才清零。 |
| **`RES-G3`** | Fast-Fail 致命码第 1 次即停 | 构造 `exit_code=137` 或 stderr 含 `No space left on device` 的 PostToolUse 输入，**第 1 次调用**即直接生成 `.executor_halted.json` 并落盘 `loop_events.jsonl`。 |
| **`RES-G4`** | `PreToolUse` 连撞南墙与步数预算 | 连续 3 次被 `ws_meta_guard.py` 拦截自动触发硬锁；工具计数达配置上限后同样拦截继续盲试。 |
| **`RES-G5`** | `bio-reviewer` 五维输出与门禁拒收 | `.codebuddy/agents/bio-reviewer.md` 包含血缘追链、`VISUAL_UNVERIFIED` 硬阻断与生信陷阱条目；`ws_gate.py check_review` 收到含 `VISUAL_UNVERIFIED` 或漏检 `results/` 交付图的裁决 JSON 时明确返回未过。 |
| **`RES-G6`** | 断点 `checkpoint.json` 与升档流可用 | 中途暂停任务存在有效 `.ws_state/checkpoint.json` 且新派 `bio-executor-pro` 可从 `next_step` 接着跑通，不再从头破坏已完成产出。 |
