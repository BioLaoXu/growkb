#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_stage3a.py — 卡 20261214_sixagent-st3 · Stage 3A 回归。

覆盖：ws_report_lint 结构化闭包/幻觉引用/.txt token/spec 扫描/explain 修复；
ws_delivery_build 陈旧清理/README/--standalone/大纲门禁/src 越界/渲染后终检；
真实 Rscript render_spec 接线（Checkpoint 第 3 条）。
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
import uuid

WS_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))  # .ws/tests/ → workspace 根（3 层）
sys.path.insert(0, os.path.join(WS_ROOT, ".ws", "bin"))

import ws_report_lint  # noqa: E402

TMP_BASE = "/data/tmp/ws_stage3a_tests"
SESSION = uuid.uuid4().hex[:12]
_results = []


def check(name, fn):
    try:
        ok, msg = fn()
        _results.append((name, ok, msg))
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name,
                             (" — " + msg) if msg else ""))
    except Exception as e:
        _results.append((name, False, "EXC %s" % e))
        print("[FAIL] %s — EXCEPTION: %s" % (name, e))
        traceback.print_exc()


def _mktask(tag, with_meta=True):
    d = os.path.join(TMP_BASE, "%s_%s" % (SESSION, tag))
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    os.makedirs(os.path.join(d, "delivery"), exist_ok=True)
    if with_meta:
        with open(os.path.join(d, ".meta.yaml"), "w", encoding="utf-8") as fh:
            fh.write("task_id: t\nstatus: wip\n")
    return d


def _put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _base_spec(extra=""):
    return ("title: Demo\ntheme: {style: sci_v1}\nlayers:\n"
            "  - id: qc\n    title: QC layer\n"
            "    blocks:\n"
            "      - table: {file: %s, title: QC summary}\n%s"
            % (extra or "qc.tsv", ""))


def _tsv(path):
    _put(path, "sample\tpadj\tlog2FC\ns1\t0.01\t1.2\n")


# ---------- lint ----------

def t_closure_missing():
    d = _mktask("lint_cm")
    _tsv(os.path.join(d, "results", "qc.tsv"))       # 存在于任务但未进 delivery
    _put(os.path.join(d, "report_spec.yaml"), _base_spec())
    errs, _ = ws_report_lint.lint_task(d)
    return any("DELIVERY_CLOSURE_MISSING" in e for e in errs), "; ".join(errs[:2])


def t_structured_with_required_dir():
    d = _mktask("lint_rdir")
    _tsv(os.path.join(d, "delivery", "Summary", "qc.tsv"))  # required_dir 组合命中
    _put(os.path.join(d, "report_spec.yaml"),
         "title: D\nlayers:\n  - id: qc\n    title: T\n    required_dir: Summary\n"
         "    blocks:\n      - table: {file: qc.tsv, title: T}\n")
    errs, _ = ws_report_lint.lint_task(d)
    return not errs, "errs=%s" % errs[:2]


def t_ghost_ref():
    d = _mktask("lint_ghost")
    _put(os.path.join(d, "report_spec.yaml"),
         "title: D\nintro: [\"效果见 assets/ghost_fig.png\"]\n"
         "layers:\n  - id: k\n    title: T\n"
         "    blocks:\n      - table: {file: no_such_table.tsv, title: T}\n")
    errs, _ = ws_report_lint.lint_task(d)
    n_notfound = sum(1 for e in errs if "DELIVERY_REF_NOT_FOUND" in e)
    return n_notfound >= 2, "%d not-found: %s" % (n_notfound, errs[:2])


def t_txt_token():
    d = _mktask("lint_txt")
    _put(os.path.join(d, "results", "summary.txt"), "x\n")
    _put(os.path.join(d, "report_spec.yaml"),
         "title: D\nintro: [\"原始汇总见 results/summary.txt\"]\n")
    errs, _ = ws_report_lint.lint_task(d)
    return any("DELIVERY_CLOSURE" in e and "summary.txt" in e
               for e in errs), "; ".join(errs[:2])


def t_spec_emoji_cliche():
    d = _mktask("lint_style")
    _put(os.path.join(d, "report_spec.yaml"),
         'title: "Demo ✅"\nintro: ["综上所述，结果稳健。"]\n')
    errs, _ = ws_report_lint.lint_task(d)
    has_emoji = any("EMOJI_FOUND[report_spec.yaml" in e for e in errs)
    has_cliche = any("AI_CLICHE[report_spec.yaml" in e for e in errs)
    return has_emoji and has_cliche, "; ".join(errs[:3])


def t_explain_standard_cols_exempt():
    d = _mktask("lint_explain")
    _tsv(os.path.join(d, "delivery", "qc.tsv"))
    _put(os.path.join(d, "report_spec.yaml"), "title: D\n")  # 空 explain_inline
    _errs, warns = ws_report_lint.lint_task(d)
    cov = [w for w in warns if "EXPLAIN_COVERAGE" in w]
    # padj/log2FC 为内置标准列豁免；表内其余列（sample 也是标准列）→ 无告警
    return not cov, "warns=%s" % cov[:1]


def t_explain_custom_col_warns():
    d = _mktask("lint_explain2")
    _put(os.path.join(d, "delivery", "qc.tsv"), "sample\tmycustomscore\treal\n1\t2\t3\n")
    _put(os.path.join(d, "report_spec.yaml"), "title: D\n")
    _errs, warns = ws_report_lint.lint_task(d)
    cov = [w for w in warns if "EXPLAIN_COVERAGE" in w and "mycustomscore" in w]
    return bool(cov), cov[0] if cov else "自定义列未告警"


# ---------- delivery_build ----------

def _build_cli(task, *flags):
    p = subprocess.run([sys.executable, os.path.join(WS_ROOT, ".ws", "bin",
                        "ws_delivery_build.py"), "--task-dir", task] + list(flags),
                       text=True, capture_output=True)
    return p.returncode, p.stderr[-400:], p.stdout


def t_stale_cleanup_readme():
    d = _mktask("build_stale")
    _tsv(os.path.join(d, "results", "qc.tsv"))
    _put(os.path.join(d, "delivery", "stale_old.txt"), "old")
    _put(os.path.join(d, "delivery", "sub", "old_fig.png"), "old")
    _put(os.path.join(d, "delivery_manifest.yaml"),
         "delivery:\n  - {src: results/qc.tsv, target: qc.tsv, section: QC,\n"
         "     desc: QC 汇总表}\n")
    _put(os.path.join(d, "report_spec.yaml"), _base_spec())
    rc, err, out = _build_cli(d, "--skip-render")
    if rc != 0:
        return False, err
    stale_gone = not os.path.exists(os.path.join(d, "delivery", "stale_old.txt"))
    subdir_gone = not os.path.exists(os.path.join(d, "delivery", "sub"))
    readme_ok = os.path.isfile(os.path.join(d, "delivery", "README_交付说明.txt"))
    copied = os.path.isfile(os.path.join(d, "delivery", "qc.tsv"))
    rm = json.loads(out).get("stale_removed", [])
    return (stale_gone and subdir_gone and readme_ok and copied
            and "stale_old.txt" in rm), "rm=%s" % rm


def t_standalone_no_meta():
    d = _mktask("build_sa", with_meta=False)
    _tsv(os.path.join(d, "results", "qc.tsv"))
    _put(os.path.join(d, "delivery_manifest.yaml"), "delivery:\n  - {src: results/qc.tsv, target: qc.tsv}\n")
    rc, err, _ = _build_cli(d, "--skip-render")
    ws_state_absent = not os.path.exists(os.path.join(d, ".ws_state"))
    return rc == 0 and ws_state_absent, err


def t_outline_gate():
    d = _mktask("build_outline")
    _tsv(os.path.join(d, "results", "qc.tsv"))
    _put(os.path.join(d, "delivery_manifest.yaml"), "delivery:\n  - {src: results/qc.tsv, target: qc.tsv}\n")
    _put(os.path.join(d, "report_spec.yaml"), _base_spec())
    _put(os.path.join(d, "delivery_outline.yaml"), "title: T\napproved: false\n")
    rc1, err1, _ = _build_cli(d, "--skip-render")
    blocked = rc1 != 0 and "approved" in err1
    rc2, _, out2 = _build_cli(d, "--skip-render", "--allow-unapproved-outline")
    preview_ok = rc2 == 0 and json.loads(out2).get("outline_approved") is False
    _put(os.path.join(d, "delivery_outline.yaml"), "title: T\napproved: true\n")
    rc3, err3, out3 = _build_cli(d, "--skip-render")
    ok3 = rc3 == 0 and json.loads(out3).get("outline_approved") is True
    return blocked and preview_ok and ok3, "rc=%d,%d,%d %s" % (rc1, rc2, rc3, err1[:120])


def t_src_boundary():
    d = _mktask("build_src")
    ext = os.path.join(TMP_BASE, "ext_src_%s.txt" % SESSION)
    _put(ext, "external\n")
    _put(os.path.join(d, "delivery_manifest.yaml"),
         "delivery:\n  - {src: %s, target: ext.txt}\n" % ext)
    rc1, err1, _ = _build_cli(d, "--skip-render")
    blocked = rc1 != 0 and "越界" in err1
    rc2, err2, _ = _build_cli(d, "--skip-render", "--allow-external-src")
    return blocked and rc2 == 0, "rc=%d,%d %s" % (rc1, rc2, err1[:120])


def t_real_render():
    d = _mktask("build_render")
    _tsv(os.path.join(d, "results", "qc.tsv"))
    try:
        from PIL import Image
        buf = io.BytesIO()
        im = Image.new("RGB", (120, 90))
        im.putdata([(int(255 * x / 119), int(255 * y / 89), 100)
                    for y in range(90) for x in range(120)])
        im.save(os.path.join(d, "results", "plot.png"), format="PNG")
    except ImportError:
        return True, "SKIP（无 Pillow，造不了合法 PNG）"
    _put(os.path.join(d, "delivery_manifest.yaml"),
         "delivery:\n  - {src: results/qc.tsv, target: qc.tsv}\n"
         "  - {src: results/plot.png, target: plot.png}\n")
    _put(os.path.join(d, "report_spec.yaml"),
         "title: Demo report\ntheme: {style: sci_v1}\n"
         "layers:\n  - id: qc\n    title: QC\n"
         "    blocks:\n"
         "      - table: {file: qc.tsv, title: QC summary}\n"
         "      - figure: {file: plot.png, title: QC plot}\n")
    rc, err, out = _build_cli(d)
    html = os.path.join(d, "delivery", "report.html")
    if rc != 0 or not os.path.isfile(html):
        return False, "rc=%d %s" % (rc, err[-250:])
    with open(html, encoding="utf-8", errors="replace") as fh:
        h = fh.read()
    markers = ("rp-style-sci_v1" in h, "rp-engine-lite" in h)
    readme = os.path.isfile(os.path.join(d, "delivery", "README_交付说明.txt"))
    return all(markers) and readme, "markers=%s readme=%s" % (markers, readme)


def main():
    os.makedirs(TMP_BASE, exist_ok=True)
    for name, fn in [
        ("lint 结构化闭包缺失拦截", t_closure_missing),
        ("lint required_dir 组合命中", t_structured_with_required_dir),
        ("lint 幻觉引用 DELIVERY_REF_NOT_FOUND", t_ghost_ref),
        ("lint token 补 .txt", t_txt_token),
        ("lint spec Emoji/套词扫描", t_spec_emoji_cliche),
        ("lint 标准列豁免（空 explain 不误报）", t_explain_standard_cols_exempt),
        ("lint 自定义列无释义告警", t_explain_custom_col_warns),
        ("build 陈旧清理+README", t_stale_cleanup_readme),
        ("build standalone 无 meta 降级", t_standalone_no_meta),
        ("build 大纲双轨门禁", t_outline_gate),
        ("build src 越界校验", t_src_boundary),
        ("build 真实 Rscript 渲染接线", t_real_render),
    ]:
        check(name, fn)
    failed = [r for r in _results if not r[1]]
    print("\n== test_stage3a: %d/%d PASS ==" % (len(_results) - len(failed), len(_results)))
    for name, _, msg in failed:
        print("  FAIL: %s — %s" % (name, msg))
    for d in os.listdir(TMP_BASE):
        if d.startswith(SESSION):
            shutil.rmtree(os.path.join(TMP_BASE, d), ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
