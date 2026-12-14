#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_delivery_build.py — 确定性交付装配与渲染引擎（蓝图 2.1 stage 4 / SYS-G8~G9）。

职责（纯确定性，零 LLM 参与）：
1. 读 <task>/delivery_manifest.yaml（bio-reporter 产出的声明式清单）；
2. 校验全部 src 存在性 + SHA-256 记录（装配前后 results/ 原样断言的基线）；
3. shutil.copy2 按 target 1:1 建树 <task>/delivery/（严排 scripts/logs/.ws_state）；
4. 调 ws_report_lint.py 质检（ERROR 阻断）；
5. 驱动 /data/InHousePackages/reporter（render_spec，result=delivery）渲染
   delivery/report.html，并校验 rp-style-sci_v1 / rp-engine-lite 标记。

不向 results/ 写任何文件（SYS-G9：镜像已被蓝图 v1.1 复核废除）。
退出码：0 成功；1 失败（fail-fast，无静默兜底）。
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BIN_DIR = os.path.join(WS_ROOT, ".ws", "bin")
FORBIDDEN_TARGET_RE = __import__("re").compile(r"(?:^|/)(?:scripts|results|logs|\.ws_state)(?:/|$)")

try:
    sys.path.insert(0, BIN_DIR)
    import ws_config as _cfg
    REPORTER_PKG_DIR = _cfg.get("paths.reporter_pkg_dir",
                                default="/data/InHousePackages/reporter")
except Exception:
    REPORTER_PKG_DIR = os.environ.get("WS_REPORTER_PKG_DIR",
                                      "/data/InHousePackages/reporter")


def _fail(msg):
    sys.stderr.write("[ws_delivery_build] FAIL: %s\n" % msg)
    print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
    sys.exit(1)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_yaml_file(path):
    try:
        import yaml
    except ImportError:
        _fail("PyYAML 不可用，无法解析 %s" % path)
    try:
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except Exception as e:
        _fail("%s 解析失败: %s" % (os.path.basename(path), e))


def _load_manifest(path):
    try:
        import yaml
    except ImportError:
        _fail("PyYAML 不可用，无法解析 %s" % path)
    try:
        with open(path, encoding="utf-8") as fh:
            mf = yaml.safe_load(fh) or {}
    except Exception as e:
        _fail("delivery_manifest.yaml 解析失败: %s" % e)
    entries = mf
    if isinstance(mf, dict):
        for key in ("delivery", "items", "files", "entries"):
            if isinstance(mf.get(key), list):
                entries = mf[key]
                break
    if not isinstance(entries, list) or not entries:
        _fail("delivery_manifest.yaml 需为非空条目列表（src/target 映射）")
    out = []
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            _fail("manifest 条目[%d] 须为映射" % i)
        src = str(e.get("src") or e.get("source") or e.get("from") or "").strip()
        tgt = str(e.get("target") or e.get("dst") or e.get("to") or "").strip()
        if not src or not tgt:
            _fail("manifest 条目[%d] 缺 src/target" % i)
        # FIX-P1-04：可选分组/说明字段（README_交付说明 按章节分组展示）
        section = str(e.get("section") or e.get("group") or "").strip()
        desc = str(e.get("desc") or e.get("description") or e.get("note") or "").strip()
        out.append({"src": src, "target": tgt, "section": section, "desc": desc})
    return out


def _rscript_bin():
    # FIX-P1-04：Rscript 可配置化（tools.rscript），环境变量兜底
    try:
        v = _cfg.get("tools.rscript", default="Rscript")
        return str(v) if v else "Rscript"
    except Exception:
        return os.environ.get("WS_RSCRIPT", "Rscript")


def _stale_cleanup(delivery, manifest_targets):
    # FIX-P0-03：清理陈旧交付物——已不在 manifest target 集合内的既有文件
    # （托管产物除外）及由此变空的子目录一律删除，杜绝二次构建残留旧版
    managed_names = {"report.html", "README_交付说明.txt", ".delivery_sha256.json"}
    removed = []
    for dp, _dn, fns in os.walk(delivery):
        for fn in fns:
            fp = os.path.join(dp, fn)
            rel = os.path.relpath(fp, delivery).replace(os.sep, "/")
            if rel in manifest_targets or os.path.basename(rel) in managed_names:
                continue
            os.remove(fp)
            removed.append(rel)
    for dp, _dn, _fns in os.walk(delivery, topdown=False):
        if dp != delivery and not os.listdir(dp):
            os.rmdir(dp)
    return removed


def _write_readme(delivery, entries, rendered_rel):
    # FIX-P1-04：生成 delivery/README_交付说明.txt（按章节分组，纯相对路径）
    groups = {}
    order = []
    for e in entries:
        g = e["section"] or "交付文件"
        if g not in groups:
            groups[g] = []
            order.append(g)
        groups[g].append(e)
    lines = ["交付说明（ws_delivery_build 自动生成）",
             "说明：以下路径均为交付包内相对路径；随包报告见 delivery/report.html。",
             ""]
    for g in order:
        lines.append("== %s ==" % g)
        for e in groups[g]:
            lines.append("  - %s" % e["target"])
            if e["desc"]:
                lines.append("      %s" % e["desc"])
        lines.append("")
    if rendered_rel:
        lines.append("== 报告 ==")
        lines.append("  - %s（由 report_spec.yaml 声明式渲染）" % rendered_rel)
        lines.append("")
    with open(os.path.join(delivery, "README_交付说明.txt"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def build(task_dir, skip_lint=False, skip_render=False, standalone=False,
          allow_external_src=False, allow_unapproved_outline=False):
    task_dir = os.path.abspath(task_dir)
    # FIX-P1-04 / SYS-G12：无 .meta.yaml 的外部独立目录自动降级——跳过 .ws_state/
    # 回执落盘，构建流程照常（满足独立交付目录 rc=0）
    has_meta = os.path.isfile(os.path.join(task_dir, ".meta.yaml"))
    standalone_mode = standalone or not has_meta
    if not has_meta and not standalone:
        sys.stderr.write("[ws_delivery_build] NOTE: 无 .meta.yaml，自动降级 "
                         "standalone 模式（跳过 .ws_state 回执）\n")
    manifest_p = os.path.join(task_dir, "delivery_manifest.yaml")
    if not os.path.isfile(manifest_p):
        _fail("缺少 delivery_manifest.yaml（由 bio-reporter 产出声明式清单）")
    delivery = os.path.join(task_dir, "delivery")

    # ---- 0. 大纲批准门禁（FIX-P1-06.1 / SYS-G13） ----
    outline_p = os.path.join(task_dir, "delivery_outline.yaml")
    outline_approved = True
    if os.path.isfile(outline_p):
        ol = _load_yaml_file(outline_p)
        if not isinstance(ol, dict) or ol.get("approved") is not True:
            outline_approved = False
            if not allow_unapproved_outline:
                _fail("delivery_outline.yaml 未批准（顶层 approved: true 缺失）——"
                      "交 bio-reporter 出稿前须走 ws_flow.py approve-outline "
                      "--by user_tty（Option B user_chat），或 strict 契约下走 "
                      "看板 --by board（Option A）；--allow-unapproved-outline 仅限预览")
            sys.stderr.write("[ws_delivery_build] WARN: 大纲未批准，本次为预览构建"
                             "（不得作正式交付）\n")

    entries = _load_manifest(manifest_p)

    # ---- 1/2. 源存在性 + 越界校验 + 预读 SHA ----
    pre_sha = {}
    task_real = os.path.realpath(task_dir)
    for e in entries:
        src = e["src"]
        src_abs = src if os.path.isabs(src) else os.path.join(task_dir, src)
        if not os.path.isfile(src_abs):
            _fail("清单 src 不存在: %s" % src)
        # FIX-P1-04：src realpath 必须处于 task_dir 之下（防越界读盘外文件）
        src_real = os.path.realpath(src_abs)
        if not src_real.startswith(task_real + os.sep) and not allow_external_src:
            _fail("manifest src 越界（task_dir 之外）: %s"
                  "（如确需外部源，加 --allow-external-src 并留痕）" % src)
        if FORBIDDEN_TARGET_RE.search(e["target"]) or os.path.isabs(e["target"]) \
                or ".." in e["target"].split("/"):
            _fail("manifest target 非法（须为 delivery/ 内相对路径）: %s" % e["target"])
        e["_src_abs"] = src_abs
        pre_sha[src] = _sha256(src_abs)

    # ---- 3. 装配前基线：results/ 全量 SHA（SYS-G9 断言基线） ----
    results_sha_before = {}
    results_dir = os.path.join(task_dir, "results")
    if os.path.isdir(results_dir):
        for dp, _dn, fns in os.walk(results_dir):
            for fn in fns:
                fp = os.path.join(dp, fn)
                rel = os.path.relpath(fp, task_dir)
                results_sha_before[rel] = _sha256(fp)

    # ---- 4. 陈旧清理 + copy2 建树 ----
    os.makedirs(delivery, exist_ok=True)
    removed = _stale_cleanup(delivery, {e["target"] for e in entries})
    copied = 0
    for e in entries:
        dst = os.path.join(delivery, e["target"])
        os.makedirs(os.path.dirname(dst) or delivery, exist_ok=True)
        shutil.copy2(e["_src_abs"], dst)
        copied += 1
        dst_sha = _sha256(dst)
        if dst_sha != pre_sha[e["src"]]:
            _fail("拷贝后 SHA 不一致（源盘异常？）: %s" % e["target"])
        e["_dst_sha"] = dst_sha

    # 装配证据落 .ws_state（含 results/ 前后 SHA 断言；standalone 独立目录跳过）
    record = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "task": os.path.relpath(task_dir, WS_ROOT),
        "copied": copied,
        "stale_removed": removed,
        "outline_approved": outline_approved,
        "standalone": standalone_mode,
        "entries": [{"src": e["src"], "target": e["target"],
                     "sha256": pre_sha[e["src"]]} for e in entries],
        "results_sha256": results_sha_before,
    }
    if not standalone_mode:
        st = os.path.join(task_dir, ".ws_state")
        os.makedirs(st, exist_ok=True)
        with open(os.path.join(st, "delivery_build_receipt.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(record, fh, ensure_ascii=False, indent=1)

    # ---- 5. Lint 质检（ERROR 阻断） ----
    if not skip_lint:
        proc = subprocess.run(
            [sys.executable, os.path.join(BIN_DIR, "ws_report_lint.py"),
             "--task-dir", task_dir],
            text=True, capture_output=True)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            _fail("ws_report_lint 未通过（ERROR 见上），装配中止；"
                  "由 bio-reporter 修订 report_spec/report.md 后重跑")

    # ---- 6. 渲染（reporter::render_spec，result=delivery） ----
    rendered = ""
    spec_p = os.path.join(task_dir, "report_spec.yaml")
    if not skip_render and os.path.isfile(spec_p):
        if not os.path.isdir(REPORTER_PKG_DIR):
            _fail("reporter 包目录不存在: %s（检查 .ws/config.yaml paths.reporter_pkg_dir）"
                  % REPORTER_PKG_DIR)
        # R 调用契约：包内自带 library/ 优先入 .libPaths（FIX-P1-04），再按
        # DESCRIPTION Imports 预载依赖（规避 OXM 命名空间下 ggplot_add 方法
        # 注册顺序问题），最后 requireNamespace→reporter:: 或 pkgload::load_all 双轨渲染
        rcode = r'''
pkg <- Sys.getenv("WS_REPORTER_PKG")
spec <- Sys.getenv("WS_REPORTER_SPEC")
result_path <- Sys.getenv("WS_REPORTER_RESULT")
lib_local <- file.path(pkg, "library")
if (dir.exists(lib_local)) .libPaths(c(lib_local, .libPaths()))
imps <- strsplit(as.character(read.dcf(file.path(pkg, "DESCRIPTION"), "Imports")), ",")[[1]]
imps <- trimws(imps); imps <- imps[nzchar(imps)]
imps <- sub("\\s*\\(.*$", "", imps)   # FIX-P2-04：剥离版本括号（如 "ggplot2 (>= 3.4)"）
for (p in imps) try(suppressPackageStartupMessages(suppressWarnings(
    library(p, character.only=TRUE))), silent=TRUE)
ok <- requireNamespace("reporter", quietly=TRUE)
if (!ok) {
  pkgload::load_all(pkg, quiet=TRUE)
  render_spec(spec, result_path=result_path, output="report.html")
} else {
  reporter::render_spec(spec, result_path=result_path, output="report.html")
}
'''
        renv = dict(os.environ)
        renv.update({"WS_REPORTER_PKG": REPORTER_PKG_DIR, "WS_REPORTER_SPEC": spec_p,
                     "WS_REPORTER_RESULT": delivery})
        proc = subprocess.run([_rscript_bin(), "-e", rcode], text=True,
                              capture_output=True, cwd=task_dir, env=renv)
        sys.stderr.write(proc.stdout[-2000:] if proc.stdout else "")
        if proc.returncode != 0:
            sys.stderr.write(proc.stderr[-2000:])
            _fail("reporter::render_spec 渲染失败（rc=%d）" % proc.returncode)
        cand = os.path.join(delivery, "report.html")
        if not os.path.isfile(cand):
            cand2 = os.path.join(task_dir, "report.html")
            if os.path.isfile(cand2):
                shutil.move(cand2, cand)
            else:
                _fail("渲染产物 delivery/report.html 未生成")
        with open(cand, encoding="utf-8", errors="replace") as _fh:
            html = _fh.read()
        for marker in ("rp-style-sci_v1", "rp-engine-lite"):
            if marker not in html:
                _fail("report.html 缺统一版式标记 %s（SYS-G8）" % marker)
        rendered = os.path.relpath(cand, task_dir)

    # ---- 6.5 README_交付说明 + 渲染后 Lint 终检（FIX-P1-04 / FIX-P1-01） ----
    _write_readme(delivery, entries, rendered)
    if rendered and not skip_lint:
        # 渲染会注入正文/表格，必须在 report.html 生成后再跑一次终检
        #（装配前那次只覆盖 spec/manifest 口径）
        proc = subprocess.run(
            [sys.executable, os.path.join(BIN_DIR, "ws_report_lint.py"),
             "--task-dir", task_dir],
            text=True, capture_output=True)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            _fail("渲染后 ws_report_lint 终检未通过（报告正文/图表口径问题见上），"
                  "由 bio-reporter 修订 report_spec/report.md 后重跑")

    # ---- 7. SYS-G9 断言：results/ 装配前后 SHA 100% 不变 ----
    if os.path.isdir(results_dir):
        for dp, _dn, fns in os.walk(results_dir):
            for fn in fns:
                fp = os.path.join(dp, fn)
                rel = os.path.relpath(fp, task_dir)
                cur = _sha256(fp)
                if results_sha_before.get(rel) != cur:
                    _fail("SYS-G9 违规：results/ 在装配过程中被改动: %s" % rel)

    print(json.dumps({"ok": True, "copied": copied, "rendered": rendered,
                      "stale_removed": removed,
                      "outline_approved": outline_approved,
                      "standalone": standalone_mode,
                      "receipt": None if standalone_mode
                      else ".ws_state/delivery_build_receipt.json"},
                     ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Deterministic delivery assembly & render")
    ap.add_argument("--task-dir", required=True)
    ap.add_argument("--skip-lint", action="store_true")
    ap.add_argument("--skip-render", action="store_true")
    ap.add_argument("--standalone", action="store_true",
                    help="外部独立目录：跳过 .ws_state 回执落盘（SYS-G12）")
    ap.add_argument("--allow-external-src", action="store_true",
                    help="允许 manifest src 位于 task_dir 之外（须留痕审计）")
    ap.add_argument("--allow-unapproved-outline", action="store_true",
                    help="大纲未批准时仅作预览构建（不得作正式交付）")
    a = ap.parse_args()
    return build(a.task_dir, skip_lint=a.skip_lint, skip_render=a.skip_render,
                 standalone=a.standalone,
                 allow_external_src=a.allow_external_src,
                 allow_unapproved_outline=a.allow_unapproved_outline)


if __name__ == "__main__":
    sys.exit(main())
