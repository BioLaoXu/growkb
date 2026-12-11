# `/data/InHousePackages/reporter` 声明式 Spec 引擎源码问题诊断与修复方案（2026-12-11）

> **审查对象**：`/data/InHousePackages/reporter`（v0.2.0）之 [R/spec.R](file:///data/InHousePackages/reporter/R/spec.R)、[R/primitives.R](file:///data/InHousePackages/reporter/R/primitives.R)、[R/context.R](file:///data/InHousePackages/reporter/R/context.R)、[R/theme.R](file:///data/InHousePackages/reporter/R/theme.R)、[R/report.R](file:///data/InHousePackages/reporter/R/report.R)  
> **审查背景**：为使 `bio-reporter` 智能体能通过声明式 `report_spec.yaml` 稳定驱动该包输出统一样式（`sci_v1` + `lite`）的交付报告，对包源码进行逐行核查，除原先发现的 YAML `blocks` 原语缺口（`GAP-R1`）外，另实证检出 **4 个潜伏代码 Bug（`BUG-R1` ~ `BUG-R4`）**——其中 3 个属于高危静默失效或路径泄漏缺陷。

---

## 一、问题总览（实盘源码审计汇总表）

| 编号 | 严重度 | 源码精确位置 | 一句话问题本质 | 会引发什么异常 / 后果 |
|---|---|---|---|---|
| **`BUG-R1`** | 🔴 **严重** | [R/spec.R#L533-L544,L583-L592](file:///data/InHousePackages/reporter/R/spec.R#L533-L544)<br>[R/theme.R#L63-L76](file:///data/InHousePackages/reporter/R/theme.R#L63-L76)<br>[R/report.R#L298-L300](file:///data/InHousePackages/reporter/R/report.R#L298-L300) | `render_spec()` 忽略顶层 `style:` 且未向 `reporter_theme()` 透传 `cover_mode` / `caption_lang` / `footer_note` / `logo_file` / `extra_css`；且未透传 `qc_pill` / `print_html` / `json_sidecar` | 在 spec 顶层写 `style: sci_v1` **静默退回 `classic`**；写 `caption_lang: zh` 在 `R/report.R#L298-L300` **被主题默认 `"en"` 强行覆盖失效**；写 `theme.cover_mode: banner` 也完全无效。 |
| **`BUG-R2`** | 🔴 **严重** | [R/spec.R#L300-L338,L511](file:///data/InHousePackages/reporter/R/spec.R#L300-L338)<br>[R/primitives.R#L390-L400](file:///data/InHousePackages/reporter/R/primitives.R#L390-L400)<br>[R/report.R#L417](file:///data/InHousePackages/reporter/R/report.R#L417) | 双重服务器路径泄漏：① `ctx_dir_hint()` 把服务器绝对路径 `sp$result` 拼成 `href="file:///data/..."`；② `R/report.R#L417` 直接把 `data_root = ctx$meta$result_path` 写入 `<script id="rp-schema">` | **向客户交付的 HTML 两处暴露服务器内网绝对路径**，且客户本机点击目录胶囊 100% 死链/被浏览器拦截。 |
| **`BUG-R3`** | 🔴 **严重** | [R/spec.R#L433-L442](file:///data/InHousePackages/reporter/R/spec.R#L433-L442)<br>[R/primitives.R#L266-L271](file:///data/InHousePackages/reporter/R/primitives.R#L266-L271) | `spec_layer_module()` 把 `list` 直接作为单参数传给 `kpi_row(items)` 而未展开 `...` | **`kpi:` 块在 YAML Spec 中静默渲染为空 `tagList()`**，页面上完全不显示任何 KPI 卡片且不报任何错。 |
| **`BUG-R4`** | 🟡 **中等** | [R/primitives.R#L214-L219](file:///data/InHousePackages/reporter/R/primitives.R#L214-L219)<br>[R/primitives.R#L583-L597](file:///data/InHousePackages/reporter/R/primitives.R#L583-L597) | `callout()` 图标查找把 `"tip"` 错写成 `"bulb"`，且 `switch()` 缺 `"key"` 和 `"guardrail"` 分支 | `tip` 提示框退化成普通 `info` 图标；`sci_v1` 专属 `callout(type="key")` / `callout(type="guardrail")` 图标位返回 `NULL` 导致布局空白。 |
| **`GAP-R1`** | 🔴 **核心缺口** | [R/spec.R#L361-L455](file:///data/InHousePackages/reporter/R/spec.R#L361-L455)<br>[R/context.R#L226-L275](file:///data/InHousePackages/reporter/R/context.R#L226-L275) | 包已导出众多组件，但 YAML `blocks` 编译器仅接入 4 种弱功能块 | 无法在 `report_spec.yaml` 中编排 `subsection`、`callout`、`details`、`kv_table`、精准单图 `figure.file`、静态指标 `kpi.items` 与自定义表白话列解释 `explain_inline`。 |

---

## 二、逐项根因分析、引发异常与精确修复方案

---

### `BUG-R1`：`render_spec()` 静默忽略顶层 `style:` 并丢弃 `cover_mode` 等主题参数

#### 【源码定位与问题机制】
在 [R/spec.R#L533-L544](file:///data/InHousePackages/reporter/R/spec.R#L533-L544)：
```r
  th <- theme %||% {
    t <- sp$theme %||% list()
    ev <- t$extra_variables %||% list()
    reporter_theme(
      preset = rp_char1(t$preset) %||% "blank",
      primary = rp_char1(t$primary),
      style = rp_char1(t$style) %||% "classic",
      company = rp_char1(t$company),
      phonenum = rp_char1(t$phonenum),
      extra_variables = as.list(ev)
    )
  }
```
- [R/spec.R#L13](file:///data/InHousePackages/reporter/R/spec.R#L13) 文件头注释及 [docs/功能速查.md#L667](file:///data/InHousePackages/reporter/docs/%E5%8A%9F%E8%83%BD%E9%80%9F%E6%9F%A5.md#L667) 都把 `style: sci_v1` 作为**顶层键**文档化，但第 539 行只查 `t$style`，完全忽略 `sp$style`；
- 核查 [R/theme.R#L63-L76](file:///data/InHousePackages/reporter/R/theme.R#L63-L76)，`reporter_theme()` 明确定义了 `cover_mode = "first_block"`、`caption_lang`、`footer_note`、`logo_file`、`extra_css` 等形参，但 `R/spec.R#L536-L543` 一个都未透传；
- 更隐蔽的是 `caption_lang: zh` 陷阱：`R/spec.R#L552` 把 `sp$caption_lang` 传给了 `ctx`，但因为 `reporter_theme()` 没收到 `caption_lang`，[R/report.R#L298-L300](file:///data/InHousePackages/reporter/R/report.R#L298-L300) 用 `theme$caption_lang`（默认 `"en"`）覆盖了 `ctx$meta$caption_lang`！同时 `sp$qc_pill`、`sp$print_html`、`sp$json_sidecar` 也未从 spec 透传到 `render_report()`（[#L583-L592](file:///data/InHousePackages/reporter/R/spec.R#L583-L592)）。

#### 【会引起什么异常 / 业务后果】
1. 在 `report_spec.yaml` 顶层写 `style: sci_v1` 后，`render_spec()` 不报错却**静默渲染成旧版 `classic` 紫蓝渐变风格**，导致交付报告排版不统一；
2. YAML 中设置 **`caption_lang: zh` 完全失效**（图注永远显示 `Figure 1 / Table 1` 而非 `图 1 / 表 1`）；
3. `cover_mode: banner`、`footer_note`、`logo_file`、`extra_css`、`qc_pill` 全部被静默忽略。

#### 【精确修复代码】
已对照 [R/theme.R#L63-L76](file:///data/InHousePackages/reporter/R/theme.R#L63-L76) 形参签名核实完毕，修改 [R/spec.R#L533-L544](file:///data/InHousePackages/reporter/R/spec.R#L533-L544) 与 [#L583-L592](file:///data/InHousePackages/reporter/R/spec.R#L583-L592)：
```r
  th <- theme %||% {
    t <- sp$theme %||% list()
    ev <- t$extra_variables %||% list()
    ec <- rp_char1(t$extra_css) %||% rp_char1(sp$extra_css)
    if (!is.null(ec) && !grepl("[\\{\\}]", ec)) ec <- rp_spec_path(sp, ec)
    reporter_theme(
      preset = rp_char1(t$preset) %||% rp_char1(sp$logo) %||% "blank",
      primary = rp_char1(t$primary),
      style = rp_char1(t$style) %||% rp_char1(sp$style) %||% "classic",
      cover_mode = rp_char1(t$cover_mode) %||% rp_char1(sp$cover_mode) %||% "first_block",
      company = rp_char1(t$company),
      phonenum = rp_char1(t$phonenum),
      logo_file = rp_char1(t$logo_file),
      caption_lang = rp_char1(t$caption_lang) %||% rp_char1(sp$caption_lang) %||% "en",
      footer_note = rp_char1(t$footer_note) %||% rp_char1(sp$footer_note),
      extra_css = ec,
      extra_variables = as.list(ev)
    )
  }
```
并在 [#L583-L592](file:///data/InHousePackages/reporter/R/spec.R#L583-L592) 补充透传 `qc_pill = qc_pill %||% rp_char1(sp$qc_pill)`、`print_html = isTRUE(print_html) || isTRUE(sp$print_html)`、`json_sidecar = isTRUE(sp$json_sidecar)`。

---

### `BUG-R2`：双重服务器绝对路径泄漏（`file://` 死链 + `#rp-schema` 暴露 `data_root`）

#### 【源码定位与问题机制】
1. [R/spec.R#L511](file:///data/InHousePackages/reporter/R/spec.R#L511) 将解析后的 `result_path`（服务器绝对路径 `/data/Agent/...`）回写到 `sp$result`；
2. [R/spec.R#L300-L302,L335-L338](file:///data/InHousePackages/reporter/R/spec.R#L300-L302) 中 `ctx_dir_hint(sp, layer)` 拼接出服务器绝对路径作为 `header_link`，经 [R/primitives.R#L390-L395](file:///data/InHousePackages/reporter/R/primitives.R#L390-L395) 渲染成 `href="file:///data/..."`；
3. **新增实证发现（第二处泄漏点）**：[R/report.R#L417](file:///data/InHousePackages/reporter/R/report.R#L417) 直接把 `data_root = ctx$meta$result_path` 写入 `<script id="rp-schema">` JSON，导致即使模块不写 `path_note`，整份交付 HTML 里也必定内嵌服务器物理根路径。

#### 【会引起什么异常 / 业务后果】
1. 客户打开收到的单文件 HTML，无论是点击模块标题路径胶囊还是查看页面源码 `#rp-schema`，都会直接看到 `/data/Agent/xufa/...` 或 `/data/Report/...` 服务器内网目录；
2. 客户在自己电脑点击 `file:///data/...` 100% 是无效死链或被浏览器拦截。

#### 【精确修复设计】
1. 在 `R/spec.R#L300-L340`：默认设 `header_link <- NULL`，绝不把服务器 `sp$result` 拼入链接；仅保留相对路径文本 `header_note`；
2. 在 `R/primitives.R#L390-L400` (`file_path_note`)：若 `link` 以 `/` 开头或含 `file://`，默认降级为纯 `<code>path</code>` 文本展示（除非显式 `allow_abs = TRUE`）；
3. 在 [R/report.R#L417](file:///data/InHousePackages/reporter/R/report.R#L417)：改为 `data_root = if (isTRUE(ctx$meta$dev_mode)) ctx$meta$result_path else "."`（仅开发模式输出物理路径，默认对外交付只记 `"."`），彻底封死 HTML 绝对路径泄漏。

---

### `BUG-R3`：现行 YAML `kpi:` 块把 `list` 当单参数传给 `kpi_row(...)` 导致静默渲染为空

#### 【源码定位与问题机制】
在 [R/spec.R#L433-L442](file:///data/InHousePackages/reporter/R/spec.R#L433-L442)：
```r
        items <- lapply(fld$metrics, function(m) {
          ...
          kpi(...)
        })
        content <- kpi_row(items)
```
而 [R/primitives.R#L266-L271](file:///data/InHousePackages/reporter/R/primitives.R#L266-L271) 的定义为：
```r
kpi_row <- function(...) {
  items <- list(...)
  items <- items[vapply(items, function(x) inherits(x, "shiny.tag"), logical(1L))]
  if (!length(items)) return(tagList())
  tagList(tags$div(class = "rp-kpi-row", tagList(items)))
}
```
由于调用时没有用 `do.call(kpi_row, items)`，`items` 作为一个普通 R `list` 被 `list(...)` 包成单元素列表；`inherits(items, "shiny.tag")` 返回 `FALSE`，于是 `items` 被过滤为空，**`kpi_row(items)` 直接静默返回空 `tagList()`！**（同样隐患也存在于 `kpi_strip(...)` [#L633-L635](file:///data/InHousePackages/reporter/R/primitives.R#L633-L635)）。

#### 【会引起什么异常 / 业务后果】
任何 YAML Spec 中写了 `- kpi:` 块都不会报错，但渲染出的 HTML 里**根本没有 KPI 指标行**。

#### 【精确修复代码】
**双端同时加固**（既修调用方，也让 `kpi_row`/`kpi_strip` 原语本身对 `list` 传参免疫）：
1. 在 [R/primitives.R#L266-L271](file:///data/InHousePackages/reporter/R/primitives.R#L266-L271) 与 [#L633-L635](file:///data/InHousePackages/reporter/R/primitives.R#L633-L635) 统一抽取内部小辅助（如扁平化一层非 `shiny.tag` 的 `list`）：
```r
rp_flatten_tags <- function(args) {
  out <- list()
  for (x in args) {
    if (inherits(x, "shiny.tag")) {
      out[[length(out) + 1L]] <- x
    } else if (is.list(x) && !inherits(x, "shiny.tag.list")) {
      for (y in x) if (inherits(y, "shiny.tag")) out[[length(out) + 1L]] <- y
    }
  }
  out
}

kpi_row <- function(...) {
  items <- rp_flatten_tags(list(...))
  if (!length(items)) return(tagList())
  tagList(tags$div(class = "rp-kpi-row", tagList(items)))
}

kpi_strip <- function(...) {
  items <- rp_flatten_tags(list(...))
  if (!length(items)) return(tagList())
  tagList(tags$div(class = "rp-kpi-strip", tagList(items)))
}
```
2. 同时在 `R/spec.R` 中改用 `do.call(...)` 调用，彻底消除语义歧义。

---

### `BUG-R4`：`callout()` 图标查找错名及 `sci_v1` 新增变体缺少图标分支

#### 【源码定位与问题机制】
在 [R/primitives.R#L205-L220](file:///data/InHousePackages/reporter/R/primitives.R#L205-L220)：
```r
callout <- function(..., type = c("note", "tip", "warning", "danger",
                                  "key", "guardrail"),
                    title = NULL) {
  ...
  icon <- switch(type,
    note = rp_icon("info"),
    tip = rp_icon("bulb"),
    warning = rp_icon("warn"),
    danger = rp_icon("alert")
  )
```
对照 [R/primitives.R#L583-L597](file:///data/InHousePackages/reporter/R/primitives.R#L583-L597) 的 `rp_icon()` 字典：
- 字典里灯泡图标的键名是 **`"tip"`**，根本没有 `"bulb"`（导致 `callout(type="tip")` 触发 `icons[["bulb"]] %||% icons$info`，意外显示成感叹号 `info`）；
- `switch(type, ...)` 漏掉了函数签名里新增的 `"key"` 与 `"guardrail"` 分支，命中时 `switch()` 返回 `NULL`，导致 `<span class="rp-callout-icon">` 内容为空。

#### 【精确修复代码】
补齐 [R/primitives.R#L214-L219](file:///data/InHousePackages/reporter/R/primitives.R#L214-L219) 的全部分支：
```r
  icon <- switch(type,
    note = rp_icon("info"),
    tip = rp_icon("tip"),
    warning = rp_icon("warn"),
    danger = rp_icon("alert"),
    key = rp_icon("tip"),
    guardrail = rp_icon("warn"),
    rp_icon("info")
  )
```

---

### `GAP-R1`：`R/spec.R` YAML `blocks` 编译器缺失的 7 项核心原语

#### 【源码定位与问题机制】
核查 [R/spec.R#L361-L455](file:///data/InHousePackages/reporter/R/spec.R#L361-L455)：目前 `blocks` 循环只识别 `what %in% c("text", "table", "figure", "kpi")`，如果 YAML 里写了任何其它块类型，既不校验也不报错——**`content` 为 `NULL`，在第 444 行 `if (is.null(content)) return(NULL)` 被静默吞掉！**

#### 【会引起什么异常 / 业务后果】
1. 无法用声明式 YAML 组织复杂多组学分析报告的层级（缺少 `subsection`、`callout`、`details`、`kv_table`）；
2. 一个目录下有多张图（例如 `deg/volcano.png`、`deg/ma.png`、`deg/heatmap.png`）且每张图需要独立标题和“给小白看懂图”的长段说明时，现行 `figure` 只支持 `dir + pattern` 并默认塞进单一 `gallery`，无法分别针对每张图单独撰稿解读；
3. 通用非百分比指标（差异基因数、峰值总数、细胞数）无法用 `kpi:` 呈现；
4. `TableExplain.xlsx` 仅收录传统固定流程 22 个 sheet 的列名，遇到新分析或自定义表列名时，要么留着尴尬的 `"待更新"`，要么完全没有列解释。

#### 【7 项精确修复与实现规格】

##### 扩展 1 · `subsection`（章节内三级子标题 + 自动进侧栏目录）
- **YAML 语法**：
  ```yaml
  - subsection:
      title: "2.1 差异表达总体概览"
      desc: "以下展示经过滤与模型拟合后的显著基因规模。"
  ```
- **编译器实现**（`R/spec.R`）：
  ```r
  } else if (identical(what, "subsection")) {
    stitle <- rp_char1(fld$title) %||% rp_char1(b$subsection)
    sdesc <- rp_char1(fld$desc)
    if (!is.null(stitle)) {
      content <- ctx$subsection(
        title = as.character(HTML(rp_inline_md(stitle))),
        description = if (!is.null(sdesc)) as.character(HTML(rp_inline_md(sdesc)))
      )
    }
  ```

##### 扩展 2 · `callout`（首页核心结论盒 / 异常样本警示框）
- **YAML 语法**：
  ```yaml
  - callout:
      type: key          # note | tip | warning | danger | key | guardrail
      title: "本次核心发现"
      text: "处理组共有 **342** 个基因显著变化，但样本 S4 比对率偏低，建议关注。"
  ```
- **编译器实现**（`R/spec.R`）：
  ```r
  } else if (identical(what, "callout")) {
    ctext <- rp_char1(fld$text) %||% if (is.character(b$callout)) rp_char1(b$callout) else NULL
    ctitle <- rp_char1(fld$title)
    ctype <- rp_char1(fld$type) %||% "note"
    if (!is.null(ctext) || !is.null(ctitle)) {
      content <- callout(
        if (!is.null(ctext)) HTML(rp_inline_md(ctext)) else "",
        type = ctype,
        title = if (!is.null(ctitle)) as.character(HTML(rp_inline_md(ctitle)))
      )
    }
  ```

##### 扩展 3 · `details`（折叠块：把冗长技术参数/底层细节收进折叠区）
- **YAML 语法**（支持纯 Markdown 文本、段落列表，或可选嵌套子 `blocks`）：
  ```yaml
  - details:
      summary: "点击展开：具体软件版本、参数设置与过滤前后保留明细"
      content: |
        - 过滤阈值：至少 3 个样本 counts >= 10
        - 差异方法：DESeq2 v1.42.0，BH 多重检验校正
  ```
- **编译器实现**（`R/spec.R`）：抽取可复用的单块渲染 helper `rp_render_spec_block(b, layer, sp, ctx)`，使 `details` 既可渲染 Markdown 文本/列表（`text_block` + `rp_inline_md`），也能递归支持可选 `blocks:` 子列表。

##### 扩展 4 · `kv_table`（双列键值对概况表）
- **YAML 语法**：
  ```yaml
  - kv_table:
      title: "分析参数与样本对照设定"
      key_title: "参数项"
      value_title: "本次设定"
      items:
        对照方向: "处理组 (Treat) vs 对照组 (Ctrl)"
        显著阈值: "FDR < 0.05 且 |log2FC| >= 1"
  ```
- **编译器实现**（`R/spec.R`）：支持 YAML 命名映射（`items` 为 named list）或 `[[k, v], ...]` 列表，转为两列 `data.frame` 传入 `kv_table()`，可选加标题段落。

##### 扩展 5 · `figure.file`（精准单图路径，彻底兼容原 `dir + pattern`）
- **YAML 语法**：
  ```yaml
  - figure:
      file: 02_DiffAnalysis/volcano.png
      title: "处理组共检出 210 个显著上调与 132 个下调基因"
      desc: "横轴代表变化倍数，纵轴代表显著性..."
      width: 75%
  ```
- **编译器实现**（`R/spec.R#L407-L427`）：
  - 在原有 `dir + pattern` 分支前增加判定：若 `rp_char1(fld$file)` 非空，则直接构造 `fpath <- file.path(ctx$meta$result_path, rp_char1(layer$dir) %||% "", rp_char1(fld$file))`（若不存在则回退仅 `file.path(ctx$meta$result_path, rp_char1(fld$file))`）；
  - 校验存在性与非空后调用 `ctx$figure(fpath, title = rp_char1(fld$title), width = rp_char1(fld$width))`；不存在时降级为 `empty_block(paste0("未找到指定的图：", rp_char1(fld$file)))`。
  - 未传 `fld$file` 时 100% 走回原有 `dir + pattern` + `rp_scope_keep()` 批量抓图进 `gallery` 逻辑，零回归风险。

##### 扩展 6 · `kpi.items` + `kpi.variant`（支持任意数值/文本指标卡与 `sci_v1` 顶部色条卡片）
- **YAML 语法**：
  ```yaml
  - kpi:
      variant: strip     # 可选：strip（sci_v1 顶色条卡）| row（横排）；sci_v1 皮肤默认 strip
      items:
        - {value: "12 / 12", label: "质控合格样本", sub: "全部高于 Q30 85%", status: ok}
        - {value: "342", label: "显著差异基因", sub: "上调 210 · 下调 132", status: up}
  ```
- **编译器实现**（`R/spec.R#L428-L443`）：
  - 当 `!is.null(fld$items)` 时，直接映射为指标卡列表（不强求读 `fld$table`）；
  - 判断渲染形态：若 `identical(rp_char1(fld$variant), "strip")` 或（未显式指定时）当前主题 `style == "sci_v1"`，则使用 `kpi_strip_item(value, label, sub, status)` + `do.call(kpi_strip, cards)`（注意状态映射：`warn`/`bad` 若传给 `kpi_strip_item` 须映射为其支持的 `"none"/"ok"/"up"/"down"`，或在 `kpi_strip_item()` 补齐 `warn`/`bad` 语义支持）；否则用 `kpi()` + `do.call(kpi_row, cards)`；
  - 若无 `fld$items` 而传了 `fld$table` + `fld$metrics`，保留原有 `rp_pct_mean()` 动态表列均值计算（并因 `BUG-R3` 修复而恢复正常渲染）。

##### 扩展 7 · `table.explain_inline`（自定义/新增表白话列字典叠加）
- **YAML 语法**：
  ```yaml
  - table:
      file: 02_DiffAnalysis/Treat_vs_Ctrl.deg.tsv
      title: "差异表达基因结果汇总（前 50 行）"
      explain: DEG             # 可选：先命中 TableExplain.xlsx
      explain_inline:          # 自定义白话覆盖/补充（未匹配到的新列也能完全解释）
        log2FoldChange: "处理组相对对照组的以 2 为底对数变化倍数；正值表示处理组更高，例如 +1 表示升高为对照组 2 倍"
        padj: "经多重检验校正后的假阳性概率（FDR），小于 0.05 视为显著差异"
  ```
- **编译器与上下文实现**（**注意 `R/context.R` 的关键逻辑坑**）：
  核查 [R/context.R#L226-L275](file:///data/InHousePackages/reporter/R/context.R#L226-L275)：
  - 目前 `ctx$data_table()` 仅在 `if (isTRUE(explain))` 分支内部去查 `TableExplain.xlsx` 构建 `ex_map`；而在 [R/spec.R#L401](file:///data/InHousePackages/reporter/R/spec.R#L401) 只有写了 `explain: <sheet>` 时 `explain` 才为 `TRUE`。如果这是一张全新自定义分析表（没有对应 `TableExplain` sheet），但写了 `explain_inline`，把叠加逻辑放进 `if (isTRUE(explain))` 里就会被跳过！
  - **正确改法**：
    1. 在 `R/context.R#L226` `ctx$data_table()` 形参中新增 **`explain_inline = NULL`**；
    2. 在 `if (isTRUE(explain))` **之后**，独立判断 `if (length(explain_inline))`：过滤出属于 `names(data)` 的键，将其叠加覆盖到 `ex_map`（`explain_inline` 优先级高于默认表或 `"待更新"` 占位）；若 `ex_map` 本来是 `NULL` 则直接以 `explain_inline` 建新映射，其余未在 `explain_inline` 覆盖到的列按 `explain_fill` 补齐或保留；
    3. 这样一来，无论使用 `lite` 网格（三合一字段字典弹窗/悬停/底部状态条）、`reactable` 表头还是 `rp-schema` 机器索引，`explain_inline` 的白话解释都能 **100% 自动生效**。
  - 同时，若需完全禁止某未知块被静默跳过，对 `what` 不在受支持集合内的情况发出清晰 `warning("reporter: unknown spec block type: ", what)`。
  - **规划分层说明（`workbench_block()` 刻意留作 P2 可选扩展）**：包内另导出有交互热图工作台 `workbench_block(matrix_df, stats_df, gene_col, module_col, groups)`，因其依赖多张矩阵联动且主要服务特定共表达模块场景，本轮不绑入 P0/P1 核心修包以免拖慢交付；待核心 7 原语落地稳固后，再按 P2 需求增量补充 `- workbench: {matrix_file, stats_file, ...}` 映射即可。

---

## 三、修复完成后的完整目标 YAML Spec 示例（含全扩展特性）

```yaml
title: "多组学整合差异分析交付报告"
project: "示例交付项目"
code: "PROJECT_DEMO"
species: "Homo_sapiens"
ref_version: "GRCh38"
style: sci_v1               # BUG-R1 修复后顶层 style 直接生效
engine: lite
cover_mode: first_block
theme:
  preset: blank
  primary: "#0D6E8C"

layers:
  - id: summary
    title: 核心发现与数据概况
    blocks:
      - kpi:
          variant: strip
          items:
            - {value: "12 / 12", label: "质控合格样本", sub: "Q30 均高于 90%", status: ok}
            - {value: "342", label: "显著差异基因", sub: "上调 210 · 下调 132", status: up}
      - callout:
          type: key
          title: 本次分析主要结论
          text: "与对照组相比，处理组共有 342 个基因发生显著变化。样本间聚类清楚分开，但 S4 样本数据利用率为 48.2%，略低于其余样本。"
      - kv_table:
          title: 分析口径设定
          key_title: 设定项
          value_title: 本次标准
          items:
            比较方向: "处理组 (Treat) 对比 对照组 (Ctrl)"
            显著门槛: "校正后假阳性率 FDR < 0.05 且变化倍数 >= 2 倍"

  - id: deg
    title: 组间基因差异分析
    intro:
      paras:
        - "本节评估处理组与对照组在基因表达水平上的整体差异。"
      steps:
        - "低表达过滤：保留在至少 3 个样本中原始计数 >= 10 的基因（保留 15,820 个）。"
        - "模型拟合与校正：使用 DESeq2 计算变化倍数并做多重检验 FDR 校正。"
    blocks:
      - subsection:
          title: "差异基因结果表"
          desc: "下表展示显著性排名前 50 的基因，完整列表见交付目录 `02_DiffAnalysis/Treat_vs_Ctrl.deg.tsv`。"
      - table:
          file: 02_DiffAnalysis/Treat_vs_Ctrl.deg.tsv
          title: 差异基因汇总表
          explain: DEG
          explain_inline:
            log2FoldChange: "处理组相对于对照组的以 2 为底对数变化倍数；正值表示处理组升高，+1 即为对照组的 2 倍"
            padj: "多重检验校正后假阳性率（FDR）；小于 0.05 判定为差异显著"
          path_note: "02_DiffAnalysis/Treat_vs_Ctrl.deg.tsv"
      - figure:
          file: 02_DiffAnalysis/volcano.png
          title: 处理组共检出 210 个显著上调基因与 132 个下调基因
          desc: "横轴代表基因表达变化倍数，越向右处理组升高越明显；纵轴代表差异统计学可信度，越向上越可靠。红色散点为显著上调基因，蓝色散点为显著下调基因。"
          width: "72%"
      - details:
          summary: "点击展开：软件版本与过滤前后明细"
          content: |
            - 分析环境：DESeq2 v1.42.0（固定随机种子 42）
            - 过滤前总基因数：28,410；过滤后保留：15,820（保留率 55.7%）
```

---

## 四、施工顺序与 `testthat` 验收标准

### 4.1 推荐修改顺序（仅改动 `/data/InHousePackages/reporter` 内部 5 个文件 + 1 个测试文件）
1. **[R/primitives.R](file:///data/InHousePackages/reporter/R/primitives.R)**：`rp_flatten_tags()` 统一修复 `kpi_row` / `kpi_strip`（`BUG-R3`）；修复 `callout` 的 `tip`/`key`/`guardrail` 图标分发（`BUG-R4`）；`file_path_note` 禁用未授权服务器绝对路径链接（`BUG-R2`）。
2. **[R/context.R](file:///data/InHousePackages/reporter/R/context.R)**：`ctx$data_table()` 新增 `explain_inline = NULL` 参数并独立覆盖/补齐 `ex_map`（`GAP-R1.7`）。
3. **[R/report.R](file:///data/InHousePackages/reporter/R/report.R)**：第 417 行 `rp-schema` 的 `data_root` 在非 `dev_mode` 下收敛为 `"."`，消除服务器绝对路径泄漏（`BUG-R2`）。
4. **[R/spec.R](file:///data/InHousePackages/reporter/R/spec.R)**：修 `render_spec()` 顶层 `style:` 与 `cover_mode`/`caption_lang`/`footer_note`/`logo_file`/`extra_css`/`qc_pill`/`print_html`/`json_sidecar` 透传（`BUG-R1`）；移除 `header_link` 对 `sp$result` 绝对路径拼接（`BUG-R2`）；提取 `rp_render_spec_block()` 并完整实现 `subsection`/`callout`/`details`/`kv_table`/`figure.file`/`kpi.items`/`table.explain_inline`（`GAP-R1`）及未知块 `warning`。
5. **[docs/功能速查.md](file:///data/InHousePackages/reporter/docs/%E5%8A%9F%E8%83%BD%E9%80%9F%E6%9F%A5.md)**：补录上述 7 项 YAML `blocks` 新字段文档，保持文档与代码 100% 同步。
6. **重装私有库并跑全套 `testthat`**（命令见下）。

### 4.2 验收命令与 `testthat` 用例清单

重装并运行既有 + 新增测试（[README.md#L216-L219](file:///data/InHousePackages/reporter/README.md#L216-L219)）：
```bash
cd /data/InHousePackages/reporter
R CMD INSTALL --library=/data/InHousePackages/reporter/library /data/InHousePackages/reporter
Rscript -e '.libPaths(c("library","/data/softwares/R/library")); library(testthat); library(reporter); test_dir("tests/testthat")'
```

在新增 `tests/testthat/test-spec-primitives.R` 中必须覆盖以下 **8 条硬断言**：
1. **T1（`BUG-R1` 回归）**：YAML 顶层写 `style: sci_v1`、`cover_mode: first_block`、`caption_lang: zh` 时，渲染输出 HTML 含 `rp-style-sci_v1`，且图表前缀实际输出中文 `图 1` / `表 1`（不再被默认 `"en"` 覆盖）。
2. **T2（`BUG-R2` 全量脱敏回归）**：传任意绝对路径 `result_path = "/tmp/secret_abs_dir/..."`（默认 `dev_mode = FALSE`）渲染后，整份产物 HTML（包含 `#rp-schema` 与路径胶囊）中**零命中** `/tmp/secret_abs_dir` 及 `file:///tmp/secret_abs_dir`！
3. **T3（`BUG-R3` 动态 `kpi` 修复）**：现行 `- kpi: {table: ..., metrics: ...}` 写法不再返回空壳，HTML 中实际存在 `.rp-kpi` 节点；
4. **T4（`BUG-R4` `callout` 图标）**：`callout("x", type = "tip")` 输出含正确灯泡 SVG、`type = "key"` 与 `type = "guardrail"` 均含非空 `<svg>` 图标；
5. **T5（`figure.file` 精准单图）**：同目录放 3 张图时，`figure: {file: "fig_b.png"}` 只渲染指定的那 1 张图，不会误入其余图进 `gallery`；
6. **T6（`kpi.items` + `subsection` + `kv_table` + `details`）**：全部在 `sci_v1` + `lite` 下正常渲染，且 `subsection` 标题同步进入侧边栏 TOC 与 `rp-schema`；
7. **T7（`table.explain_inline` 叠加）**：无 `explain:` sheet 的全新自定义表配置 `explain_inline` 后，字段字典与 `rp-schema` 中 `explanations` 精准呈现白话解释；
8. **T8（全量兼容性）**：原有测试套 + `inst/examples/atac_qc_spec_sci_v1.yaml` 全绿通过，无任何回归告警。

---

## 五、下游工作区衔接规划（修完包后的配套接入，不阻塞本轮修包）

当上述 `/data/InHousePackages/reporter` 补丁修复并重装私有库验收通过后，工作区侧只需衔接 2 处轻量集成（完整细节已收口至 [bio-six-agents-master-blueprint-20261211.md](file:///data/Agent/xufa/workspace/docs/bio-six-agents-master-blueprint-20261211.md) Part II）：
1. **[ws_report.sh](file:///data/Agent/xufa/workspace/.ws/bin/ws_report.sh) 双轨识别**：检测到任务目录存在 `report_spec.yaml` 时，读取可配置项 `paths.reporter_pkg_dir`（默认 `/data/InHousePackages/reporter`）激活 R 环境运行 `reporter::render_spec()`，以 `<task>/delivery` 为 `result:` 产出统一 `sci_v1 + lite` 交付 HTML；历史无 `report_spec.yaml` 任务继续走原 Python 渲染保持向后兼容。
2. **[ws_pack.sh](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh) 交付闭环硬拦截**：若存在 `<task>/delivery/` 则优先只打 `delivery/` 客户压缩包，并在打包前硬检：`report_spec.yaml` 与 `delivery/report.html` 零服务器绝对路径泄漏、且所有报告内引用的相对文件在 `delivery/` 下 100% 物理存在。
