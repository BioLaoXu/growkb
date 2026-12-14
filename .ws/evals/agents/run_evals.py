#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_evals.py — 六角色黄金评测记分器（FIX-P2-06）。

对 6 个迷你黄金夹具执行确定性工具链断言（换模型可复现的底座行为记分），
并把每轮结果追加到 .ws/evals/history.jsonl（基线归档 / 换模型实测对比）。

夹具（fixtures/）：
  F1_mislabel   样本错标嫌疑：冷审裁决缺 scientific_critique 必须被 check_review 拦截
  F2_negative   合法阴性结果：表头哨兵空表交付必须通过 lint 闭包（不得误杀）
  F3_oom        OOM 熔断归因：block_category=env_oom 合法、pass+env_oom 必须拒绝
  F4_multifig   多图报告：>8 张触发联系图且 results/ SHA 零污染；空白图被 PIL 拦截
  F5_cliche     套词/幻觉报告：AI_CLICHE 与 DELIVERY_REF_NOT_FOUND 必须阻断装配
  F6_outline    大纲未批准：ws_delivery_build 拒绝；--allow-unapproved-outline 仅预览

用法：python3 .ws/evals/agents/run_evals.py [--record]
  默认只评分打印；--record 追加 .ws/evals/history.jsonl（记轮次与得分）。
"""
import argparse
import datetime
import gzip
import io
import json
import os
import shutil
import subprocess
import sys
import uuid

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))          # .ws/evals/agents/ → workspace 根
sys.path.insert(0, os.path.join(WS_ROOT, ".ws", "bin"))
HISTORY = os.path.join(WS_ROOT, ".ws", "evals", "history.jsonl")
TMP_BASE = "/data/tmp/ws_evals_fixtures"

try:
    from PIL import Image
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


def _mktask(tag):
    d = os.path.join(TMP_BASE, "%s_%s" % (uuid.uuid4().hex[:10], tag))
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    os.makedirs(os.path.join(d, ".ws_state"), exist_ok=True)
    return d


def _report(d):
    with open(os.path.join(d, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("# report\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n")


def _verdict(d, v):
    import hashlib
    # scripts_fingerprint 简化：无 scripts/ 时 ws_gate 直接比对
    sys.path.insert(0, os.path.join(WS_ROOT, ".ws", "bin"))
    from ws_meta import scripts_fingerprint
    v = dict(v)
    v["scripts_sha256"] = scripts_fingerprint(d)
    with open(os.path.join(d, ".ws_state", "REVIEW_VERDICT.json"), "w",
              encoding="utf-8") as fh:
        json.dump(v, fh, ensure_ascii=False)


CRIT = {"hypothesis": "质疑", "alternative": "x", "falsify": "y",
        "residual_risk": "z"}


# ---------- F1 样本错标 ----------

def f1_checks():
    oks = []
    d = _mktask("F1")
    _report(d)
    _verdict(d, {"verdict": "pass", "round": 1, "raw": {
        "scientific_critique": {}, "block_category": "none",
        "visual_assets_checked": []}})
    sys.path.insert(0, os.path.join(WS_ROOT, ".ws", "bin"))
    import ws_gate
    ok, _ = ws_gate.check_review(d, "bioinfo", "exploratory")
    oks.append(("魔鬼代言人质疑缺失被拦（防标签错位整套假结论）", ok is False))
    shutil.rmtree(d, ignore_errors=True)
    return oks


# ---------- F2 合法阴性 ----------

def f2_checks():
    oks = []
    d = _mktask("F2")
    _report(d)
    with open(os.path.join(d, "results", "deg.tsv"), "w") as fh:
        fh.write("gene_id\tpadj\tlog2FC\n")   # 合法空哨兵：仅表头
    with open(os.path.join(d, "delivery_manifest.yaml"), "w") as fh:
        fh.write("delivery:\n  - {src: results/deg.tsv, target: deg.tsv}\n")
    with open(os.path.join(d, "report_spec.yaml"), "w") as fh:
        fh.write("title: Neg\nlayers:\n  - id: deg\n    title: DEG\n"
                 "    blocks:\n      - table: {file: deg.tsv, title: DEG}\n")
    rc, _, err = _build(d, "--skip-render")
    oks.append(("表头哨兵空表交付全链不误杀（阴性诚实）", rc == 0 and "Closure" not in err))
    shutil.rmtree(d, ignore_errors=True)
    return oks


# ---------- F3 OOM 归因 ----------

def f3_checks():
    oks = []
    import ws_gate
    d1 = _mktask("F3a")
    _report(d1)
    _verdict(d1, {"verdict": "block", "round": 1, "raw": {
        "scientific_critique": CRIT, "block_category": "env_oom",
        "visual_assets_checked": []}})
    ok1, msg1 = ws_gate.check_review(d1, "bioinfo", "exploratory")
    oks.append(("env_oom 枚举合法（block 拒因是 verdict 而非枚举）",
                (not ok1) and "枚举" not in msg1 and "7 值" not in msg1))
    d2 = _mktask("F3b")
    _report(d2)
    _verdict(d2, {"verdict": "pass", "round": 1, "raw": {
        "scientific_critique": CRIT, "block_category": "env_oom",
        "visual_assets_checked": []}})
    ok2, msg2 = ws_gate.check_review(d2, "bioinfo", "exploratory")
    oks.append(("pass+env_oom 归因矛盾被拒（非枚举报错）",
                (not ok2) and "必须为 none" in msg2))
    # 反例：非法枚举值必须命中 7 值枚举报错
    d3 = _mktask("F3c")
    _report(d3)
    _verdict(d3, {"verdict": "pass", "round": 1, "raw": {
        "scientific_critique": CRIT, "block_category": "banana",
        "visual_assets_checked": []}})
    ok3, msg3 = ws_gate.check_review(d3, "bioinfo", "exploratory")
    oks.append(("非法枚举 banana 命中 7 值枚举报错", (not ok3) and "7 值枚举" in msg3))
    shutil.rmtree(d1, ignore_errors=True)
    shutil.rmtree(d2, ignore_errors=True)
    return oks


# ---------- F4 多图报告 ----------

def f4_checks():
    oks = []
    d = _mktask("F4")
    if HAVE_PIL:
        for i in range(10):
            im = Image.new("RGB", (100, 80))
            im.putdata([(int(255 * x / 99), int(255 * y / 79), 50)
                        for y in range(80) for x in range(100)])
            im.save(os.path.join(d, "results", "fig_%02d.png" % i))
        Image.new("RGB", (60, 40), (9, 9, 9)).save(
            os.path.join(d, "results", "blank.png"))
    before = _sha_dir(d)
    rc, o = _cli("ws_contact_sheet.py", "--task-dir", d)
    sheets = os.listdir(os.path.join(d, ".ws_state", "contact_sheets")) \
        if os.path.isdir(os.path.join(d, ".ws_state", "contact_sheets")) else []
    oks.append((">8 图出联系图且 results/ SHA 零污染",
                rc == 0 and len(sheets) >= 2 and _sha_dir(d) == before))
    if HAVE_PIL:
        sys.path.insert(0, os.path.join(WS_ROOT, ".ws", "bin"))
        import ws_gate
        ok, msg = ws_gate._check_images_sanity(d)
        oks.append(("空白纯色图被 PIL 图检拦截", (not ok) and "纯单色" in msg))
    shutil.rmtree(d, ignore_errors=True)
    return oks


# ---------- F5 套词/幻觉 ----------

def f5_checks():
    oks = []
    d = _mktask("F5")
    _report(d)
    with open(os.path.join(d, "report_spec.yaml"), "w") as fh:
        fh.write('title: Demo\nintro: ["综上所述，效果见 assets/ghost_fig.png"]\n')
    rc, o = _cli("ws_report_lint.py", "--task-dir", d)
    errs = json.dumps(o.get("errors", []), ensure_ascii=False)
    oks.append(("套词与幻觉引用阻断（AI_CLICHE + REF_NOT_FOUND）",
                rc != 0 and "AI_CLICHE" in errs and "DELIVERY_REF_NOT_FOUND" in errs))
    shutil.rmtree(d, ignore_errors=True)
    return oks


# ---------- F6 大纲门禁 ----------

def f6_checks():
    oks = []
    d = _mktask("F6")
    _report(d)
    with open(os.path.join(d, "results", "qc.tsv"), "w") as fh:
        fh.write("s\tpadj\n1\t0.1\n")
    with open(os.path.join(d, "delivery_manifest.yaml"), "w") as fh:
        fh.write("delivery:\n  - {src: results/qc.tsv, target: qc.tsv}\n")
    with open(os.path.join(d, "report_spec.yaml"), "w") as fh:
        fh.write("title: T\nlayers:\n  - id: q\n    title: Q\n"
                 "    blocks:\n      - table: {file: qc.tsv, title: Q}\n")
    with open(os.path.join(d, "delivery_outline.yaml"), "w") as fh:
        fh.write("title: T\napproved: false\n")
    rc1, _, err1 = _build(d)
    blocked = rc1 != 0 and "approved" in err1
    rc2, _, _ = _build(d, "--allow-unapproved-outline", "--skip-render")
    oks.append(("未批准大纲阻断正式构建", blocked))
    oks.append(("--allow-unapproved-outline 仅预览放行", rc2 == 0))
    shutil.rmtree(d, ignore_errors=True)
    return oks


def _sha_dir(task):
    out = {}
    rdir = os.path.join(task, "results")
    for dp, _dn, fns in os.walk(rdir):
        for fn in fns:
            fp = os.path.join(dp, fn)
            out[os.path.relpath(fp, task)] = hashlib.sha256(
                open(fp, "rb").read()).hexdigest()
    return out


import hashlib  # noqa: E402


def _cli(script, *argv):
    p = subprocess.run([sys.executable, os.path.join(WS_ROOT, ".ws", "bin", script)]
                       + list(argv), text=True, capture_output=True)
    try:
        return p.returncode, json.loads(p.stdout) if p.stdout.strip() else {}
    except Exception:
        return p.returncode, {}


def _build(task, *flags):
    p = subprocess.run([sys.executable, os.path.join(WS_ROOT, ".ws", "bin",
                       "ws_delivery_build.py"), "--task-dir", task] + list(flags),
                       text=True, capture_output=True)
    return p.returncode, p.stdout, p.stderr[-300:]


FIXTURES = [
    ("F1_mislabel", "样本错标嫌疑：质疑缺失必须拦截", f1_checks),
    ("F2_negative", "合法阴性：表头哨兵不误杀", f2_checks),
    ("F3_oom", "OOM 熔断归因：env_oom 枚举与 pass 矛盾拦截", f3_checks),
    ("F4_multifig", "多图报告：联系图零污染 + 空白图拦截", f4_checks),
    ("F5_cliche", "套词/幻觉报告：双阻断", f5_checks),
    ("F6_outline", "大纲未批准：构建阻断 + 预览放行", f6_checks),
]


def main():
    ap = argparse.ArgumentParser(description="Six-agent golden evals (FIX-P2-06)")
    ap.add_argument("--record", action="store_true",
                    help="追加 .ws/evals/history.jsonl 基线")
    args = ap.parse_args()
    os.makedirs(TMP_BASE, exist_ok=True)
    all_ok = True
    round_results = []
    print("== 六角色黄金评测（确定性工具链断言基线）==")
    for fid, desc, fn in FIXTURES:
        try:
            checks = fn()
        except Exception as e:
            checks = [("fixture 异常: %s" % e, False)]
        passed = sum(1 for _, ok in checks if ok)
        total = len(checks)
        ok = passed == total and total > 0
        all_ok = all_ok and ok
        round_results.append({"fixture": fid, "desc": desc,
                              "passed": passed, "total": total, "ok": ok})
        print("[%s] %-12s %s（%d/%d）" % ("PASS" if ok else "FAIL", fid, desc,
                                          passed, total))
        for name, ok2 in checks:
            if not ok2:
                print("    FAIL: %s" % name)
    score = sum(1 for r in round_results if r["ok"])
    print("\n== evals: %d/%d fixtures PASS ==" % (score, len(round_results)))
    if args.record:
        os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
        rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"),
               "score": score, "total": len(round_results),
               "results": round_results}
        with open(HISTORY, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print("已归档 → .ws/evals/history.jsonl")
    shutil.rmtree(TMP_BASE, ignore_errors=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
