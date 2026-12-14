# 六角色 Stage 5 验收真实 Bug 机制分析与修复规范（2026-12-14）

> **定位**：总设计师 & 项目验收官基于 `4691de7`（Stage 3）+ 当前工作树未提交 Stage 5 改动（`ws_pack.sh`、`ws_contact_sheet.py`、`ws_delivery_build.py`、`ws_board.py`、`app.js`、`ws_flow.py`、`contract.yaml.tmpl`、`test_six_agents_v11.py`、`.ws/evals/agents/`）的源码审计与沙箱实测输出生成。  
> **裁决**：整体质量良好，但提交 Stage 5 前必须先修复以下 **2 个真实 Bug（1 个 P0 + 1 个 P1）**，并建议顺手完成第 3 节 3 项非阻断收尾项及第 4 节全量复验。本文档未改动任何代码或配置文件。

---

## 1. Bug 1（🔴 P0 · `BUG-S5-01`）：`ws_pack.sh` `_find_targets` 错放进 `while` 循环体，导致 `delivery/` 任务打包 100% 瘫痪并触发全仓递归扫描

### 1.1 定位与故障现状代码

- **位置**：[.ws/bin/ws_pack.sh#L134-L152](file:///data/Agent/xufa/workspace/.ws/bin/ws_pack.sh#L134-L152)

```bash
  if [[ -d "$t/delivery" ]]; then
    # 蓝图 2.1 stage 5：delivery/ 为包根；-S 时显式另附 scripts/ 源码
    while IFS= read -r -d '' f; do
      rel="${f#"$t"/}"
      if [[ "$rel" == delivery/* ]]; then
        dest_rel="${rel#delivery/}"
      elif [[ "$include_scripts" -eq 1 && "$rel" == scripts/* ]]; then
        dest_rel="$rel"
      else
        continue
      fi
      mkdir -p "$prefix/$(dirname "$dest_rel")"
      cp -p "$f" "$prefix/$dest_rel"
      printf '%s\0' "$rel" >> "$list"
    # FIX-P2-03：排除隐藏文件；仅 --include-scripts/-S 时追加扫 scripts/
    _find_targets=("$t/delivery")
    [[ "$include_scripts" -eq 1 && -d "$t/scripts" ]] && _find_targets+=("$t/scripts")
    done < <(find "${_find_targets[@]}" -type f \
        ! -name '.*' ! -name '*.tar.gz' ! -name '*.zip' -print0 2>/dev/null)
```

### 1.2 底层触发机制（含 Bash 实测验证）

1. **Bash 求值时序**：`while ... done < <(find "${_find_targets[@]}" ...)` 是一个带进程替换输入重定向的循环语句。Bash **必须在进入 `while` 第 1 次迭代之前**，先展开重定向表达式并启动 `< <(find ...)` 子进程。
2. **未初始化数组退化为当前目录全盘扫描**：进入第 1 轮循环前，`_find_targets` 定义语句（第 149–150 行）尚未执行！在当前宿主 Bash 下，未定义数组 `"${_find_targets[@]}"` 展开为空（0 个路径参数），于是执行命令实际变成 `find -type f ! -name '.*' ! -name '*.tar.gz' ! -name '*.zip' -print0`——`find` 默认把 **当前工作目录 `.`（整个 workspace，含全部 `projects/`）** 当作搜索根全盘递归（已实测复现全仓扫描耗时约 **48 秒**）。
3. **100% 阻塞新交付打包 & 跨任务串台隐患**：
   - 单任务 `-T` 时，全仓扫描出的路径是 `./...` 而非 `"$t/delivery/..."`，循环内 `if [[ "$rel" == delivery/* ]]` 与 `elif ... scripts/*` 全部不命中，全部 `continue` 跳过；循环结束后包内文件数 `nfile=0`，触发后续 `[[ "$nfile" -gt 0 ]] || die "待打包任务里没有常规文件..."`，**所有带 `delivery/` 的新流程任务 100% 打包失败**。
   - 若多任务 `-P` 批量打包且 `_find_targets` 在前一个任务侥幸被赋值过，后续循环还会把上一个任务的目录当成本次 `find` 目标继续打包，导致跨任务产物错乱污染。

### 1.3 精确修复方案

将 `_find_targets` 初始化（原第 148–150 行）移至 `while` 循环**之前**（第 135 行与第 136 行之间）：

```bash
  if [[ -d "$t/delivery" ]]; then
    # 蓝图 2.1 stage 5：delivery/ 为包根；-S / --include-scripts 时显式另附 scripts/ 源码
    # FIX-P2-03：排除隐藏文件；仅 --include-scripts/-S 时追加扫 scripts/
    _find_targets=("$t/delivery")
    [[ "$include_scripts" -eq 1 && -d "$t/scripts" ]] && _find_targets+=("$t/scripts")
    while IFS= read -r -d '' f; do
      rel="${f#"$t"/}"
      if [[ "$rel" == delivery/* ]]; then
        dest_rel="${rel#delivery/}"
      elif [[ "$include_scripts" -eq 1 && "$rel" == scripts/* ]]; then
        dest_rel="$rel"
      else
        continue
      fi
      mkdir -p "$prefix/$(dirname "$dest_rel")"
      cp -p "$f" "$prefix/$dest_rel"
      printf '%s\0' "$rel" >> "$list"
    done < <(find "${_find_targets[@]}" -type f \
        ! -name '.*' ! -name '*.tar.gz' ! -name '*.zip' -print0 2>/dev/null)
```

### 1.4 必加回归测试用例

在 [test_six_agents_v11.py](file:///data/Agent/xufa/workspace/.ws/tests/test_six_agents_v11.py)（或独立沙箱单测函数）新增 `ws_pack.sh` 真实打包用例：
1. 在临时目录构建隔离测试卡（含 `delivery/report.html`、`delivery/01_QC/qc.tsv`、`delivery/.DS_Store`、`scripts/01_qc.R`）；
2. 执行 `bash .ws/bin/ws_pack.sh -T <rel> -o <tmp_out>`：**断言 `rc == 0`**，解压检查 `.tar.gz` 成员列表：必须包含 `report.html` 与 `01_QC/qc.tsv`，**严禁包含 `.DS_Store`（dotfiles）或 `scripts/01_qc.R`**；
3. 另测 `bash .ws/bin/ws_pack.sh -T <rel> --include-scripts -o <tmp_out2>`：**断言 `rc == 0`**，成员列表必须包含 `scripts/01_qc.R`，且**依然不包含 `.DS_Store`**。

---

## 2. Bug 2（🟠 P1 · `BUG-S5-02`）：`ws_contact_sheet.py` `_draw_cell` 误用整页画布高度 `canvas.height`，导致竖图覆盖下方行并拉穿边框

### 2.1 定位与故障现状代码

- **位置**：[.ws/bin/ws_contact_sheet.py#L24-L32](file:///data/Agent/xufa/workspace/.ws/bin/ws_contact_sheet.py#L24-L32) 及 [#L66](file:///data/Agent/xufa/workspace/.ws/bin/ws_contact_sheet.py#L66)

```python
def _draw_cell(canvas, img, rel, x0, y0, cell_w, title_h):
    from PIL import Image, ImageDraw
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([x0, y0, x0 + cell_w, y0 + title_h], fill=(235, 235, 235))
    draw.text((x0 + 6, y0 + 6), rel, fill=(20, 20, 20))
    th = _fit(img.convert("RGB"), cell_w - 12, canvas.height - title_h - 24)
    canvas.paste(th, (x0 + 6, y0 + title_h + 6))
    draw.rectangle([x0, y0, x0 + cell_w, y0 + canvas.height - y0 - 1],
                   outline=(150, 150, 150))
```

### 2.2 底层触发机制

1. **缩略图高度限制错用整页高度**：`build_sheets()` 构造的整页 `canvas` 高度为 `rows * (cell_h + title_h)`——对于 3×3 联系图，`canvas.height = 3 * (380 + 28) = 1224px`，而单个格子的图像区高度只有 **`cell_h = 380px`**。
   `_draw_cell` 第 29 行把最大高度写成 `canvas.height - title_h - 24`（`1172px`）而非 `cell_h - 12`（`368px`）。
   - 当遇到生信高频率出现的竖图或高宽比 > 0.8 的图（如 `400×900` 聚类热图、GO/KEGG 纵向条形图、森林图）时，`_fit()` 以 `1172px` 为高上限进行等比缩放，输出 `th.height` 仍可达 `468px ~ 1050px`（远超单格 `380px`）；
   - `canvas.paste(th, ...)` 直接覆盖第 2 行甚至第 3 行的灰底文件名标题条与下方格子的图片内容，导致 `bio-reviewer` 无法看清标题与下方图表。
2. **单元格底边框全画布拉穿**：第 31 行的底边 Y 坐标为 `y0 + canvas.height - y0 - 1`（简化后恒等于 `canvas.height - 1`），把第 0 行每个单元格的左右边框直线拉穿到整页最底部，并在第 1/2 行重复叠加错误框线。

### 2.3 精确修复方案

为 `_draw_cell` 显式传入单格高度 `cell_h`，收紧缩略图边界与单格边框底边，并在 `build_sheets` 中使用 `with Image.open(...) as img:` 避免文件句柄泄漏：

```python
def _draw_cell(canvas, img, rel, x0, y0, cell_w, cell_h, title_h):
    from PIL import ImageDraw
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([x0, y0, x0 + cell_w, y0 + title_h], fill=(235, 235, 235))
    draw.text((x0 + 6, y0 + 6), rel, fill=(20, 20, 20))
    th = _fit(img.convert("RGB"), cell_w - 12, cell_h - 12)
    canvas.paste(th, (x0 + 6, y0 + title_h + 6))
    draw.rectangle([x0, y0, x0 + cell_w, y0 + title_h + cell_h - 1],
                   outline=(150, 150, 150))
```

同时修改 [ws_contact_sheet.py#L62-L66](file:///data/Agent/xufa/workspace/.ws/bin/ws_contact_sheet.py#L62-L66)：

```python
            try:
                with Image.open(os.path.join(task_dir, rel)) as img:
                    _draw_cell(canvas, img, rel, x0, y0, cell_w - 1, cell_h, title_h)
            except Exception:
                fallback_img = Image.new("RGB", (cell_w - 12, cell_h - 12), (250, 210, 210))
                _draw_cell(canvas, fallback_img, rel, x0, y0, cell_w - 1, cell_h, title_h)
```

### 2.4 必加回归测试用例

在 [test_stage3c.py](file:///data/Agent/xufa/workspace/.ws/tests/test_stage3c.py) 或 [test_six_agents_v11.py](file:///data/Agent/xufa/workspace/.ws/tests/test_six_agents_v11.py) 新增联系图防越格用例：
- 构造 9 张 `400×1000` 竖图（第 1 张全红 `(255, 0, 0)`，其余全蓝 `(0, 0, 255)`），调用 `build_sheets(task_dir, cols=3)` 生成 `sheet_1.png`；
- 打开 `sheet_1.png` 验证第 2 行第 1 列标题框内部像素（如 `(150, 408 + 14)`，即 `cell_h + title_h + 14`）为灰底 `(235, 235, 235)` 而非红色 `(255, 0, 0)`，且第 2 行第 1 列图区内为蓝色而非被第 1 行红图覆盖。

---

## 3. 建议顺手处理的 3 项 Stage 5 收尾项（非阻断）

1. **修正过时 CLI 报错提示**：[ws_delivery_build.py#L180](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L180) 中报错文案提示 `ws_gate.py approve-outline`，但 `approve-outline` 实际统一位于 [ws_flow.py#L515](file:///data/Agent/xufa/workspace/.ws/bin/ws_flow.py#L515)（`ws_gate.py` 无该子命令），应改为 `ws_flow.py approve-outline --by user_tty`。
2. **补齐看板预览与审批端到端单测**：在 [test_six_agents_v11.py](file:///data/Agent/xufa/workspace/.ws/tests/test_six_agents_v11.py) 增补对 [ws_board.py](file:///data/Agent/xufa/workspace/.ws/bin/ws_board.py) `/api/report-preview`（验证 `delivery/` 优先、回落 `results/` 与 `X-Report-View` 头）和 `/api/approve-outline`（验证 `strict_outline_approval: true` 时 `--by board` 成功写入 `approved: true` 并留存 `flow_audit.jsonl`）的沙箱断言，连同上方 `ws_pack.sh` 测试一起实现 Stage 5 100% 回归覆盖。
3. **清理裸 `open()`（延续 `0 ResourceWarning` 纪律）**：把 [ws_delivery_build.py#L306](file:///data/Agent/xufa/workspace/.ws/bin/ws_delivery_build.py#L306)、[ws_report_lint.py#L128](file:///data/Agent/xufa/workspace/.ws/bin/ws_report_lint.py#L128)、[ws_agents_sync.py#L145,#L152,#L180](file:///data/Agent/xufa/workspace/.ws/bin/ws_agents_sync.py#L145) 与 [test_six_agents_v11.py#L42,#L52](file:///data/Agent/xufa/workspace/.ws/tests/test_six_agents_v11.py#L42) 替换为 `with open(...)` 上下文管理器。

---

## 4. 修复后硬复验命令（提交 Stage 5 前必须全部 0 FAIL）

请在**宿主机正常环境**（确保 `/data/InHousePackages/reporter` 可访问，使 `test_stage3a.py` 的真实 `Rscript render_spec` 一并跑通为 `12/12 PASS`）依次运行以下全部命令：

```bash
# 1. 六角色全链路持久化回归（必须 ALL GREEN，0 FAIL，且含 ws_pack / contact_sheet / board 新增用例）
python3 .ws/tests/test_six_agents_v11.py

# 2. 六角色黄金评测基线（6/6 PASS，可带 --record 归档首轮基线）
python3 .ws/evals/agents/run_evals.py

# 3. 既有全系统回归全绿
python3 .ws/tests/test_harness_v36.py
python3 .ws/tests/test_fuse_v3.py
python3 .ws/tests/test_eal.py

# 4. 工具、同步、规则行数与看板自检
wc -l .codebuddy/rules/workspace-convention.md
python3 .ws/bin/ws_agents_sync.py --check
python3 .ws/bin/ws_script_snapshot.py selftest
python3 .ws/bin/ws_config.py self-test
python3 .ws/bin/ws_board.py --self-test
bash .ws/bin/ws_check.sh
```
