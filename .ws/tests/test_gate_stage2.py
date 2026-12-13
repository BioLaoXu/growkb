#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_gate_stage2.py — 卡 20261213_sixagent-st2 回归：ws_gate.py Stage 2 残余修复。

覆盖（docs/bio-six-agents-audit-recheck-and-prompt-engineering-20261212.md）：
  FIX-P0-01  check_review 7 值 block_category 枚举 + 裸 basename 碰撞收紧 + 0 图支持
  FIX-P0-02  check_report 双视图（delivery/report.html 强制/优先，results/ 回退）
  FIX-P1-05  _check_images_sanity（PIL：0 字节/尺寸<10/纯单色空白；fail-open：魔数头）

夹具：/data/tmp 下独立临时任务卡，一次性 session id，互不共享状态。
"""
import io
import json
import os
import shutil
import sys
import tempfile
import traceback
import uuid

WS_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))  # .ws/tests/ → workspace 根（3 层）
sys.path.insert(0, os.path.join(WS_ROOT, ".ws", "bin"))

import ws_gate  # noqa: E402
from ws_meta import scripts_fingerprint  # noqa: E402

try:
    from PIL import Image
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False

TMP_BASE = "/data/tmp/ws_gate_stage2_tests"
SESSION = uuid.uuid4().hex[:12]
_results = []


def _make_task(tag, scripts=(), results_files=(), delivery_files=(),
               spec=False, report=True):
    d = os.path.join(TMP_BASE, "%s_%s" % (SESSION, tag))
    os.makedirs(os.path.join(d, ".ws_state"), exist_ok=True)
    os.makedirs(os.path.join(d, "scripts"), exist_ok=True)
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    for name, content in scripts:
        p = os.path.join(d, "scripts", name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(content)
    if report:
        with open(os.path.join(d, "report.md"), "w", encoding="utf-8") as fh:
            fh.write("# report\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n")
    if spec:
        with open(os.path.join(d, "report_spec.yaml"), "w", encoding="utf-8") as fh:
            fh.write("title: t\nfigures: []\n")
    for rel, content in results_files:
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if isinstance(content, bytes):
            with open(p, "wb") as fh:
                fh.write(content)
        else:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(content)
    for rel, content in delivery_files:
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(content)
    return d


def _verdict_fp(task_dir, checked, block_category="none", verdict="pass",
                critique=True):
    v = {
        "verdict": verdict,
        "round": 1,
        "scripts_sha256": scripts_fingerprint(task_dir),
        "raw": {
            "scientific_critique": (
                {"hypothesis": "质疑1：样本标签是否错位？", "alternative": "x",
                 "falsify": "y", "residual_risk": "z"} if critique else {}),
            "block_category": block_category,
            "visual_assets_checked": checked,
        },
    }
    p = os.path.join(task_dir, ".ws_state", "REVIEW_VERDICT.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(v, fh, ensure_ascii=False)
    return v


def _png_bytes(w, h, color=(255, 0, 0), gradient=False):
    buf = io.BytesIO()
    if gradient:
        im = Image.new("RGB", (w, h))
        im.putdata([(int(255 * x / max(w - 1, 1)), int(255 * y / max(h - 1, 1)), 128)
                    for y in range(h) for x in range(w)])
    else:
        im = Image.new("RGB", (w, h), color)
    im.save(buf, format="PNG")
    return buf.getvalue()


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


# ---------- FIX-P0-01: check_review ----------

def t_enum_reject():
    d = _make_task("enum_bad")
    _verdict_fp(d, [], block_category="banana")
    ok, msg = ws_gate.check_review(d, "bioinfo", "exploratory")
    return (not ok) and "7 值枚举" in msg, msg or "非法枚举未被拦截"


def t_zero_image_pass():
    d = _make_task("zero_img")
    _verdict_fp(d, [])
    ok, msg = ws_gate.check_review(d, "bioinfo", "exploratory")
    return ok, msg


def t_same_name_collision_blocked():
    # results/mouse/qc.png + results/rat/qc.png：裸 basename 非唯一 → 必须全路径
    d = _make_task("collide",
                   results_files=[("results/mouse/qc.png", "x"),
                                  ("results/rat/qc.png", "x")])
    _verdict_fp(d, ["qc.png"])
    ok, msg = ws_gate.check_review(d, "bioinfo", "exploratory")
    if ok:
        return False, "裸 basename 非唯一仍放行（多物种同名图绕过）"
    # 只登记一张全路径：另一张必报漏图
    _verdict_fp(d, ["results/mouse/qc.png"])
    ok2, msg2 = ws_gate.check_review(d, "bioinfo", "exploratory")
    if ok2:
        return False, "仅登记 1/2 张仍放行"
    _verdict_fp(d, ["results/mouse/qc.png", "results/rat/qc.png"])
    ok3, msg3 = ws_gate.check_review(d, "bioinfo", "exploratory")
    return ok3, msg3


def t_unique_basename_ok():
    # 唯一 basename 的裸文件名匹配仍允许（规格保留的唯一例外）
    d = _make_task("uniq_bn", results_files=[("results/uniq_volcano.png", "x")])
    _verdict_fp(d, ["uniq_volcano.png"])
    ok, msg = ws_gate.check_review(d, "bioinfo", "exploratory")
    return ok, msg


def t_boundary_no_confusion():
    # "xrat/qc.png" 不得命中 "results/rat/qc.png"（endsWith 无边界误放行已收紧）
    d = _make_task("boundary", results_files=[("results/rat/qc.png", "x")])
    _verdict_fp(d, ["xrat/qc.png"])
    ok, msg = ws_gate.check_review(d, "bioinfo", "exploratory")
    return (not ok), msg or "边界前缀路径仍误命中"


# ---------- FIX-P0-02: check_report ----------

def t_delivery_only_with_spec():
    d = _make_task("dv_spec", spec=True,
                   delivery_files=[("delivery/report.html", "<html/>")])
    ok, msg = ws_gate.check_report(d, "bioinfo")
    return ok and "delivery" in msg, msg


def t_spec_but_no_delivery_fail():
    d = _make_task("dv_spec_miss", spec=True,
                   results_files=[("results/report.html", "<html/>")])
    ok, msg = ws_gate.check_report(d, "bioinfo")
    return (not ok) and "delivery/report.html" in msg, msg or "spec 分支未强制 delivery"


def t_delivery_preferred_without_spec():
    d = _make_task("dv_pref",
                   results_files=[("results/report.html", "<html/>")],
                   delivery_files=[("delivery/report.html", "<html/>")])
    ok, msg = ws_gate.check_report(d, "bioinfo")
    return ok and "delivery/report.html" in msg, msg


def t_results_fallback_without_spec():
    d = _make_task("dv_fb", results_files=[("results/report.html", "<html/>")])
    ok, msg = ws_gate.check_report(d, "bioinfo")
    return ok and "results/report.html" in msg, msg


def t_both_missing_fail():
    d = _make_task("dv_none")
    ok, msg = ws_gate.check_report(d, "bioinfo")
    return (not ok), msg or "双视图全缺未拦截"


# ---------- FIX-P1-05: _check_images_sanity ----------

def t_blank_png_blocked():
    if not HAVE_PIL:
        return True, "SKIP（无 Pillow，fail-open 语义下不适用纯色判定）"
    d = _make_task("img_blank",
                   results_files=[("results/blank.png", _png_bytes(50, 40))])
    ok, msg = ws_gate._check_images_sanity(d)
    return (not ok) and "纯单色" in msg, msg or "空白纯色图未被拦截"


def t_tiny_png_blocked():
    if not HAVE_PIL:
        return True, "SKIP（无 Pillow）"
    d = _make_task("img_tiny",
                   results_files=[("results/tiny.png", _png_bytes(5, 5))])
    ok, msg = ws_gate._check_images_sanity(d)
    return (not ok) and "尺寸" in msg, msg or "尺寸<10 未拦截"


def t_zero_byte_blocked():
    d = _make_task("img_zero", results_files=[("results/empty.png", "")])
    ok, msg = ws_gate._check_images_sanity(d)
    return (not ok) and "0 字节" in msg, msg or "空文件未拦截"


def t_valid_images_pass():
    if not HAVE_PIL:
        return True, "SKIP（无 Pillow）"
    d = _make_task("img_ok",
                   results_files=[("results/a.png",
                                   _png_bytes(30, 20, gradient=True))],
                   delivery_files=[("delivery/b.jpg", "")])
    # jpg 用 PIL 生成真渐变图（二进制）
    p = os.path.join(d, "delivery", "b.jpg")
    g = Image.new("RGB", (40, 30))
    g.putdata([(int(255 * x / 39), int(255 * y / 29), 90)
               for y in range(30) for x in range(40)])
    g.save(p, format="JPEG")
    ok, msg = ws_gate._check_images_sanity(d)
    return ok, msg


def t_delivery_dir_also_scanned():
    if not HAVE_PIL:
        return True, "SKIP（无 Pillow）"
    d = _make_task("img_dlv",
                   results_files=[("results/good.png",
                                   _png_bytes(30, 20, gradient=True))],
                   delivery_files=[("delivery/bad.png", "")])
    ok, msg = ws_gate._check_images_sanity(d)
    return (not ok) and "bad.png" in msg, msg or "delivery/ 未纳入扫描"


def main():
    os.makedirs(TMP_BASE, exist_ok=True)
    os.environ["WS_TMP_ROOT"] = os.path.join(TMP_BASE, "ws_tmp_%s" % SESSION)
    for name, fn in [
        ("P0-01 枚举非法值拦截", t_enum_reject),
        ("P0-01 0 图纯表任务通过", t_zero_image_pass),
        ("P0-01 同名图跨目录碰撞拦截+全路径修复", t_same_name_collision_blocked),
        ("P0-01 唯一 basename 裸匹配放行", t_unique_basename_ok),
        ("P0-01 边界前缀不误命中", t_boundary_no_confusion),
        ("P0-02 spec 存在强制 delivery 视图", t_delivery_only_with_spec),
        ("P0-02 spec 存在但 delivery 缺失拦截", t_spec_but_no_delivery_fail),
        ("P0-02 无 spec 时 delivery 优先", t_delivery_preferred_without_spec),
        ("P0-02 无 spec 时 results 回退", t_results_fallback_without_spec),
        ("P0-02 双视图全缺拦截", t_both_missing_fail),
        ("P1-05 空白纯色 PNG 拦截", t_blank_png_blocked),
        ("P1-05 尺寸<10 拦截", t_tiny_png_blocked),
        ("P1-05 0 字节拦截", t_zero_byte_blocked),
        ("P1-05 合法图通过", t_valid_images_pass),
        ("P1-05 delivery/ 同样扫描", t_delivery_dir_also_scanned),
    ]:
        check(name, fn)
    failed = [r for r in _results if not r[1]]
    print("\n== test_gate_stage2: %d/%d PASS ==" %
          (len(_results) - len(failed), len(_results)))
    if failed:
        for name, _, msg in failed:
            print("  FAIL: %s — %s" % (name, msg))
    base = os.path.join(TMP_BASE, "ws_tmp_%s" % SESSION)
    shutil.rmtree(base, ignore_errors=True)
    for d in os.listdir(TMP_BASE):
        if d.startswith(SESSION):
            shutil.rmtree(os.path.join(TMP_BASE, d), ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
