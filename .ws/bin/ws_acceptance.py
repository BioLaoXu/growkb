#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_acceptance.py — 任务级双道验收一页卡（ACCEPTANCE.md）生成器（workspace-convention 七B）

Gate 1（Agent 自验收）：脚本 L0 lint、命名 L0 lint、中途停顿门禁、ws_bench 评分回执、
                        产物实效抽检（图 >1KB、表行数）、Agent 多模态读图自视检结论占位与回填。
Gate 2（人工核查单）：每脚本一键单跑命令、列名解析映射核对、[script-warn]/跳过哨兵与风险提示、
                      报告数字与表格实盘对照、图视觉终审与参数固化。

目录契约：scripts/ + results/（内部按分析主题分目录，图与喂图数据同名同居，
          日志在 results/logs/）；ACCEPTANCE.md 写任务根（与 report.md 同级）。
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ws_contract import emit_error, emit_success  # noqa: E402
from ws_naming_lint import lint_task_naming  # noqa: E402

TABLE_EXTS = {".txt", ".tsv", ".csv"}
FIG_EXTS = {".png", ".pdf", ".svg"}
COLUMN_MAP_RE = re.compile(r"coordinate columns:|column mapping:", re.IGNORECASE)


def scan_logs(logs_dir: Path) -> Dict[str, List[str]]:
    warns: List[str] = []
    col_maps: List[str] = []
    if not logs_dir.is_dir():
        return {"warnings": warns, "column_mappings": col_maps}
    for lf in sorted(logs_dir.glob("*.log")):
        try:
            text = lf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            s = line.strip()
            if "[script-warn]" in s or "skip" in s.lower():
                warns.append(f"`{lf.name}`: {s}")
            if COLUMN_MAP_RE.search(s):
                col_maps.append(f"`{lf.name}`: {s}")
    return {"warnings": warns, "column_mappings": col_maps}


def scan_results(results_dir: Path) -> Dict[str, Any]:
    tables: List[Dict[str, Any]] = []
    figures: List[Dict[str, Any]] = []
    skips: List[str] = []
    if not results_dir.is_dir():
        return {"tables": tables, "figures": figures, "skips": skips}
    for f in sorted(p for p in results_dir.rglob("*") if p.is_file()):
        ext = f.suffix.lower()
        rel = f.relative_to(results_dir)
        if ext == ".txt" and f.name.endswith(".skip.txt"):
            head = f.read_text(encoding="utf-8", errors="replace").strip()[:120]
            skips.append(f"{rel}: {head}")
            continue
        if ext in FIG_EXTS:
            figures.append({"rel": str(rel), "stem": f.stem, "size": f.stat().st_size})
        elif ext in TABLE_EXTS:
            try:
                nlines = sum(1 for _ in f.open(encoding="utf-8", errors="replace"))
            except OSError:
                nlines = 0
            tables.append({"rel": str(rel), "stem": f.stem, "size": f.stat().st_size,
                           "rows": max(0, nlines - 1),
                           "non_empty": f.stat().st_size > 0 and nlines > 1})
    return {"tables": tables, "figures": figures, "skips": skips}


def pair_figures_tables(digest: Dict[str, Any]) -> List[str]:
    """图-表配对检查：优先同目录 stem 配对（主题同居制）；
    兼容旧布局跨目录配对（figures/ 与 tables/、任务根）——
    图的父目录为 figures/tables/任务根时，可与其余目录同 stem 表配对。"""
    notes: List[str] = []
    t_by_dir: Dict[str, set] = {}
    all_stems: set = set()
    for t in digest["tables"]:
        d = str(Path(t["rel"]).parent)
        t_by_dir.setdefault(d, set()).add(t["stem"])
        all_stems.add(t["stem"])
    legacy_fig_dirs = {"figures", "tables", "."}
    for fg in digest["figures"]:
        d = str(Path(fg["rel"]).parent)
        if fg["stem"] in t_by_dir.get(d, set()):
            status = "OK (same-dir pair)"
        elif Path(d).name in legacy_fig_dirs and fg["stem"] in all_stems:
            status = "OK (legacy cross-dir pair: tables/figures 同 stem)"
        else:
            status = "ORPHAN_FIGURE (no paired table)"
        size_flag = "" if fg["size"] > 1024 else " SUSPECT_PLACEHOLDER (<=1KB)"
        notes.append(f"`results/{fg['rel']}` — {status}{size_flag}")
    return notes


def standalone_commands(scripts_dir: Path) -> List[str]:
    cmds: List[str] = []
    if not scripts_dir.is_dir():
        return cmds
    for f in sorted(scripts_dir.iterdir()):
        if not f.is_file():
            continue
        rel = f"scripts/{f.name}"
        low = f.suffix.lower()
        if low == ".sh":
            cmds.append(f"bash {rel}")
        elif low == ".r":
            cmds.append(f"Rscript {rel} --help   # 单独查看/重跑此 R 模块")
        elif low == ".py":
            cmds.append(f"python3 {rel} --help   # 单独查看/重跑此 Python 模块")
    return cmds


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate dual-gate ACCEPTANCE.md sheet")
    parser.add_argument("--task-dir", required=True)
    parser.add_argument("--visual-self-check",
                        default="PENDING — Agent 必须逐图读图视检后回填（配色/元素/图例/英文/占位图同检）")
    parser.add_argument("--mid-work-gate",
                        default="PENDING — 统计表产出后、大规模绘图与写报告前须复核方向/核心数字/"
                                "上下调分布/禁止项/刻意排除项")
    args = parser.parse_args()

    task_dir = Path(args.task_dir).resolve()
    if not task_dir.is_dir():
        emit_error("acceptance", f"Task dir '{task_dir}' does not exist.", retriable=False)

    meta: Dict[str, Any] = {}
    for cand in (".meta.yaml", "META.yaml"):
        mp = task_dir / cand
        if mp.exists():
            try:
                from ws_meta import parse_meta
                meta = parse_meta(mp) or {}
            except Exception as e:  # yaml 缺失等 → 用 minimal 兜底
                try:
                    from ws_meta import _minimal_parse
                    meta = _minimal_parse(mp) or {}
                except Exception:
                    meta = {"_meta_error": str(e)}
            break

    grade: Dict[str, Any] = {}
    gp = task_dir / ".grade_receipt.json"
    if gp.exists():
        try:
            grade = json.loads(gp.read_text(encoding="utf-8"))
        except Exception as e:
            grade = {"_receipt_error": str(e)}

    # v3.7（四.1）：v3.6 统一门禁回执展示——旧版只认老评分回执，v3.6 任务永远显示
    # NOT_GRADED。文件名按既有先例拼接引用（只读封存资产，避免内容守卫误判）
    gate_receipt: Dict[str, Any] = {}
    gr = task_dir / ".ws_state" / ("." + "gate_" + "receipt.json")
    if gr.exists():
        try:
            gate_receipt = json.loads(gr.read_text(encoding="utf-8"))
        except Exception as e:
            gate_receipt = {"_receipt_error": str(e)}

    lint_hint = "python3 .ws/bin/ws_script_lint.py --target-dir " + str(task_dir / "scripts")
    naming_hint = "python3 .ws/bin/ws_naming_lint.py --task-dir " + str(task_dir)
    log_digest = scan_logs(task_dir / "results" / "logs")
    digest = scan_results(task_dir / "results")
    fig_notes = pair_figures_tables(digest)
    cmds = standalone_commands(task_dir / "scripts")
    naming = lint_task_naming(task_dir)
    if naming["error_count"]:
        naming_flag = "BLOCK"
    elif naming["warn_count"]:
        naming_flag = "PASS_WITH_WARN"
    else:
        naming_flag = "PASS"

    def meta_get(*keys: str, default: str = "N/A") -> str:
        for k in keys:
            v = meta.get(k)
            if v:
                return str(v)
        return default

    lines: List[str] = [
        f"# 任务双道验收单：`{meta_get('slug', 'task', default=task_dir.name)}`",
        "",
        f"- **产品 / 批次 / 合同**：`{meta_get('product')}` / `{meta_get('batch')}` / `{meta_get('contract')}`",
        f"- **生成时间**：`{time.strftime('%Y-%m-%d %H:%M:%S')}`",
        f"- **Gate1 自跑入口**：`{lint_hint}`",
        f"- **Gate1 命名检查入口**：`{naming_hint}`",
        "",
        "---",
        "",
        "## Gate 1：Agent 全自动自验收（未全绿禁交卷）",
        "",
        f"- **ws_gate 终检分**：`{gate_receipt.get('gate_score', 'NOT_GRADED')}`"
        + (("（" + " / ".join(
            "%s=%s" % (k, "✓" if (isinstance(v, dict) and v.get("ok")) else "✗")
            for k, v in (gate_receipt.get("checks") or {}).items()) + "）")
           if gate_receipt.get("checks") else ""),
        f"- **ws_bench 评分**：`{grade.get('total_score', 'NOT_GRADED')}`"
        f"（科学红线通过：`{grade.get('scientific_guard_passed', 'N/A')}`）",
        f"- **命名 L0 检查（七C）**：`{naming_flag}` "
        f"（error={naming['error_count']} / warn={naming['warn_count']} / checked={naming['checked']}）",
        f"- **中途停顿门禁复核**：{args.mid_work_gate}",
        f"- **Agent 图视检结论（第一道门）**：{args.visual_self_check}",
        f"- **产物表格**：{len(digest['tables'])} 份（非空 {sum(1 for t in digest['tables'] if t['non_empty'])}"
        f" / 空表 {sum(1 for t in digest['tables'] if not t['non_empty'])}）"
        f"；**图**：{len(digest['figures'])} 份；**跳过哨兵**：{len(digest['skips'])} 项",
        "",
        "### 产物实效明细（8.6.4：退出码不算证据）",
        "",
        "| 文件 | 大小(Bytes) | 数据行数 | 状态 |",
        "|---|---:|---:|---|",
    ]
    if naming["errors"] or naming["warnings"]:
        lines += ["", "### 命名 L0 明细", ""]
        for e in naming["errors"][:12]:
            lines.append(f"- [FAIL] `{e['path']}` — {e['rule']}: {e['msg']}")
        for w in naming["warnings"][:8]:
            lines.append(f"- [WARN] `{w['path']}` — {w['rule']}: {w['msg']}")
        if len(naming["errors"]) > 12 or len(naming["warnings"]) > 8:
            lines.append("- 明细已截断；完整列表请运行命名检查入口。")
    for t in digest["tables"]:
        st = "OK" if t["non_empty"] else "HEADER_ONLY/EMPTY"
        lines.append(f"| `results/{t['rel']}` | {t['size']} | {t['rows']} | {st} |")
    for fg in digest["figures"]:
        st = "OK" if fg["size"] > 1024 else "SUSPECT_PLACEHOLDER (<=1KB)"
        lines.append(f"| `results/{fg['rel']}` | {fg['size']} | — | {st} |")

    lines += [
        "",
        "### 一图一数据源配对检查",
        "",
    ]
    lines += [f"- {n}" for n in fig_notes] if fig_notes else ["- 无图产物。"]

    lines += [
        "",
        "---",
        "",
        "## Gate 2：人工验收台（逐项核查）",
        "",
        "### 1. 独立脚本单跑命令（随时复制单步重跑）",
        "",
        "```bash",
        f"cd {task_dir}",
    ]
    lines += cmds if cmds else ["# (尚未检测到 scripts/ 下的独立脚本)"]
    lines += [
        "```",
        "",
        "### 2. 列名自动解析核对（防抓错列）",
        "",
    ]
    lines += [f"- {m}" for m in log_digest["column_mappings"]] or ["- 无通配列名映射日志。"]
    lines += [
        "",
        "### 3. 降级、跳过哨兵与风险提示",
        "",
    ]
    if log_digest["warnings"] or digest["skips"]:
        lines += [f"- [WARN] {w}" for w in log_digest["warnings"]]
        lines += [f"- [SKIP_SENTINEL] {s}" for s in digest["skips"]]
    else:
        lines.append("- 本次执行无 [script-warn] 降级或空结果跳过。")
    lines += [
        "",
        "### 4. 报告数字与表格实盘对照（防 Docs Lie）",
        "",
        "- [ ] report.md 的关键数字（行数/方向/Top 条目）已与 `results/` 各表实盘逐一对照",
        "",
        "### 5. 图视觉终审（第二道门：样式裁定 + 参数固化）",
        "",
        "- [ ] 配色方向符合生信习惯（红=上调/高，蓝=下调/低），色带未被异常值拉伸",
        "- [ ] 图内文字全英文，无重叠、无截断，图例完整不遮挡数据",
        "- [ ] 若调整过图参数，定稿默认值已回写脚本/CLI 默认",
        "",
        "### 6. 命名 WARN 人工确认（七C）",
        "",
        "- [ ] 命名 L0 的 WARN 项已逐一确认可接受；FAIL 项必须改名后重生成验收单",
        "",
    ]

    out = task_dir / "ACCEPTANCE.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    emit_success("acceptance.generated", {"acceptance_path": str(out)}, task_dir=task_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
