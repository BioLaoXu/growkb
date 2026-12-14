#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_six_agents_v11.py — 六角色 v1.1 + ws_flow + R 渲染全链路持久化回归。

FIX-P2-05：聚合固化 SYS-G1~G13 权威验收项（复用既有隔离沙箱套件，避免夹具重复维护）：
  - test_gate_stage2.py   → SYS-G10 图检/枚举/双视图（FIX-P0-01/02, P1-05）
  - test_stage3a.py       → SYS-G8/G9/G10/G12（渲染标记/results 零污染/闭包/独立目录/陈旧清理）
  - test_stage3b.py       → SYS-G13（双轨大纲 + critic 2 轮断路）+ ws_flow 状态转移
  - test_stage3c.py       → 联系图/探针（FIX-P1-09）+ agents_sync 防手改（FIX-P1-08）
  - 内置自检              → convention ≤70、agents_sync --check rc=0、六角色渲染一致性
退出码 0 = 全绿。沙箱隔离由各子套件自持（/data/tmp + 一次性 session id）。
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import urllib.error
import urllib.request
import uuid

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TESTS = os.path.join(WS_ROOT, ".ws", "tests")
TMP_BASE = "/data/tmp/ws_s5fix_tests"
SESSION = uuid.uuid4().hex[:12]
# ws_pack.sh -T 相对 WS_ROOT 解析，打包夹具必须落在工作区内（scratch 已 gitignore）
SCRATCH_FIX = os.path.join(WS_ROOT, "scratch", "202612", ".wsfix_%s" % SESSION)

SYS_MAP = {
    "test_gate_stage2.py": "SYS-G10（图检/枚举/双视图）",
    "test_stage3a.py": "SYS-G8/G9/G10/G12（渲染/零污染/闭包/独立目录）",
    "test_stage3b.py": "SYS-G13 + ws_flow 状态机",
    "test_stage3c.py": "FIX-P1-08/09（提示词工程化/联系图/探针）",
}


def _run_suite(name):
    p = subprocess.run([sys.executable, os.path.join(TESTS, name)],
                       text=True, capture_output=True)
    tail = ""
    for ln in reversed((p.stdout or "").splitlines()):
        if ln.startswith("== "):
            tail = ln.strip()
            break
    return p.returncode, tail or (p.stderr or "")[-200:]


def _static_checks():
    problems = []
    conv = os.path.join(WS_ROOT, ".codebuddy", "rules", "workspace-convention.md")
    with open(conv, encoding="utf-8") as _fh:
        n = sum(1 for _ in _fh)
    if n > 70:
        problems.append("SYS-G2 越界: convention %d 行 > 70" % n)
    r = subprocess.run([sys.executable, os.path.join(WS_ROOT, ".ws", "bin",
                       "ws_agents_sync.py"), "--check"], capture_output=True, text=True)
    if r.returncode != 0:
        problems.append("agents_sync --check rc=%d: %s" % (r.returncode, r.stdout[-200:]))
    for role in ("bio-scout", "bio-planner", "bio-reviewer", "bio-reporter",
                 "bio-executor", "bio-executor-pro"):
        tmpl = os.path.join(WS_ROOT, ".ws", "templates", "agents", "%s.md.tmpl" % role)
        with open(tmpl, encoding="utf-8") as _fh:
            head = _fh.read(200)
        if "prompt_version: 2.0.0" not in head:
            problems.append("SYS-G1: %s 缺 prompt_version 2.0.0" % role)
    return problems


# ---------- Stage 5 返修新增回归（BUG-S5-01 / BUG-S5-02 / board API e2e） ----------

def _mkfile(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)


def _pack_members(tar_path):
    names = []
    with tarfile.open(tar_path, "r:gz") as tf:
        for m in tf.getmembers():
            n = m.name.rstrip("/")
            if n.startswith("./"):
                n = n[2:]
            if n:
                names.append(n)
    return names


def t_pack_delivery_basic():
    """BUG-S5-01：delivery/ 任务真实打包 rc=0，成员正确、无 dotfiles、无 scripts。"""
    task = os.path.join(SCRATCH_FIX, "20261214_packfix")
    _mkfile(os.path.join(task, ".meta.yaml"), "id: packfix\nstatus: done\ncontract: TESTC\n")
    _mkfile(os.path.join(task, "delivery", "report.html"),
            "<html><body>s5 pack fixture</body></html>\n")
    _mkfile(os.path.join(task, "delivery", "01_QC", "qc.tsv"), "sample\tqc\nA1\t0.95\n")
    _mkfile(os.path.join(task, "delivery", ".DS_Store"), "junk")
    _mkfile(os.path.join(task, "scripts", "01_qc.R"), "cat('qc')\n")
    outdir = os.path.join(TMP_BASE, "%s_packout1" % SESSION)
    rel = os.path.relpath(task, WS_ROOT)
    p = subprocess.run(["bash", os.path.join(WS_ROOT, ".ws", "bin", "ws_pack.sh"),
                        "-T", rel, "-o", outdir],
                       cwd=WS_ROOT, text=True, capture_output=True)
    if p.returncode != 0:
        return False, "rc=%d: %s" % (p.returncode, (p.stderr or p.stdout)[-200:])
    tgz = [os.path.join(outdir, f) for f in os.listdir(outdir) if f.endswith(".tar.gz")]
    if len(tgz) != 1:
        return False, "期望 1 个 tar.gz，实得 %d" % len(tgz)
    names = _pack_members(tgz[0])
    base = [os.path.basename(n) for n in names]
    ok = ("report.html" in names and "01_QC/qc.tsv" in names
          and ".DS_Store" not in base
          and not any(n.startswith("scripts/") for n in names))
    return ok, "members=%s" % sorted(names)


def t_pack_include_scripts():
    """BUG-S5-01：--include-scripts 时 scripts/ 入包且 dotfiles 仍被排除。"""
    task = os.path.join(SCRATCH_FIX, "20261214_packfix")
    outdir = os.path.join(TMP_BASE, "%s_packout2" % SESSION)
    rel = os.path.relpath(task, WS_ROOT)
    p = subprocess.run(["bash", os.path.join(WS_ROOT, ".ws", "bin", "ws_pack.sh"),
                        "-T", rel, "--include-scripts", "-o", outdir],
                       cwd=WS_ROOT, text=True, capture_output=True)
    if p.returncode != 0:
        return False, "rc=%d: %s" % (p.returncode, (p.stderr or p.stdout)[-200:])
    tgz = [os.path.join(outdir, f) for f in os.listdir(outdir) if f.endswith(".tar.gz")]
    if len(tgz) != 1:
        return False, "期望 1 个 tar.gz，实得 %d" % len(tgz)
    names = _pack_members(tgz[0])
    base = [os.path.basename(n) for n in names]
    ok = ("scripts/01_qc.R" in names and ".DS_Store" not in base
          and "report.html" in names)
    return ok, "members=%s" % sorted(names)


def t_sheet_no_overflow():
    """BUG-S5-02：9 张 400×1000 竖图联系图，缩略图不越格、边框不拉穿。"""
    from PIL import Image
    d = os.path.join(TMP_BASE, "%s_sheet" % SESSION)
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    for i in range(9):
        img = Image.new("RGB", (400, 1000), (255, 0, 0) if i == 0 else (0, 0, 255))
        img.save(os.path.join(d, "results", "fig_%02d.png" % i))
    p = subprocess.run([sys.executable,
                        os.path.join(WS_ROOT, ".ws", "bin", "ws_contact_sheet.py"),
                        "--task-dir", d], text=True, capture_output=True)
    sheet = os.path.join(d, ".ws_state", "contact_sheets", "sheet_1.png")
    if p.returncode != 0 or not os.path.isfile(sheet):
        return False, "rc=%d sheet缺失: %s" % (p.returncode, p.stderr[-200:])
    with Image.open(sheet) as im:
        px = im.convert("RGB").load()
        # 3×3：cell_h+title_h=408；行2标题框(150,422)须灰底、行2图区(50,600)须蓝
        checks = {
            "row2_title_gray": px[150, 422] == (235, 235, 235),
            "row2_img_blue": px[50, 600] == (0, 0, 255),
            "row3_title_gray": px[150, 830] == (235, 235, 235),
            "row1_border_at_407": px[240, 407] == (150, 150, 150),
            "row1_no_bleed_below_408": px[240, 415] == (235, 235, 235),
        }
    bad = [k for k, v in checks.items() if not v]
    return not bad, "像素断言: %s" % ("全过" if not bad else "FAIL %s" % bad)


def t_board_report_preview():
    """FIX-P2-01 收尾：/api/report-preview delivery 优先、results 回落、X-Report-View 头、越界 400。"""
    import importlib.util
    bin_dir = os.path.join(WS_ROOT, ".ws", "bin")
    if bin_dir not in sys.path:
        sys.path.insert(0, bin_dir)
    spec = importlib.util.spec_from_file_location(
        "ws_board_mod", os.path.join(bin_dir, "ws_board.py"))
    wb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wb)
    root = os.path.join(TMP_BASE, "%s_boardroot" % SESSION)
    task = os.path.join(root, "t1")
    _mkfile(os.path.join(task, "results", "report.html"), "<html>results view</html>")
    _mkfile(os.path.join(task, "delivery_outline.yaml"),
            "approved: false\nsections: [a]\n")
    _mkfile(os.path.join(task, "contract.yaml"), "strict_outline_approval: true\n")
    wb.ROOT = root  # 沙箱 monkeypatch：_resolve_task 仅认 ROOT 子树
    srv = wb.ReusableThreadingHTTPServer(("127.0.0.1", 0), wb.Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    problems = []
    try:
        r = urllib.request.urlopen(base + "/api/report-preview?task=t1", timeout=10)
        body = r.read().decode("utf-8")
        if (r.headers.get("X-Report-View") != "results/report.html"
                or "results view" not in body):
            problems.append("results 回落失败: view=%s" % r.headers.get("X-Report-View"))
        _mkfile(os.path.join(task, "delivery", "report.html"),
                "<html>delivery view</html>")
        r = urllib.request.urlopen(base + "/api/report-preview?task=t1", timeout=10)
        body = r.read().decode("utf-8")
        if (r.headers.get("X-Report-View") != "delivery/report.html"
                or "delivery view" not in body):
            problems.append("delivery 优先失败: view=%s" % r.headers.get("X-Report-View"))
        try:
            urllib.request.urlopen(base + "/api/report-preview?task=../../", timeout=10)
            problems.append("越界路径未被拒绝")
        except urllib.error.HTTPError as e:
            if e.code != 400:
                problems.append("越界返回 %d（期望 400）" % e.code)
    except Exception as e:
        problems.append("EXC %s" % e)
    finally:
        srv.shutdown()
        srv.server_close()
    return not problems, "report-preview: %s" % ("全过" if not problems else problems)


def t_board_approve_outline():
    """FIX-P2-01 收尾：strict 契约下看板 --by board 写 approved: true + flow_audit.jsonl 留痕。"""
    import importlib.util
    bin_dir = os.path.join(WS_ROOT, ".ws", "bin")
    if bin_dir not in sys.path:
        sys.path.insert(0, bin_dir)
    spec = importlib.util.spec_from_file_location(
        "ws_board_mod", os.path.join(bin_dir, "ws_board.py"))
    wb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wb)
    root = os.path.join(TMP_BASE, "%s_boardroot" % SESSION)
    task = os.path.join(root, "t1")
    if not os.path.isfile(os.path.join(task, "delivery_outline.yaml")):
        return False, "前置夹具缺失（t_board_report_preview 未建 root）"
    wb.ROOT = root
    srv = wb.ReusableThreadingHTTPServer(("127.0.0.1", 0), wb.Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    problems = []
    try:
        req = urllib.request.Request(
            base + "/api/approve-outline",
            data=json.dumps({"task": "t1", "note": "s5fix"}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        r = urllib.request.urlopen(req, timeout=30)
        out = json.loads(r.read().decode("utf-8"))
        if not out.get("ok"):
            problems.append("approve-outline 失败: %s" % out)
        else:
            with open(os.path.join(task, "delivery_outline.yaml"),
                      encoding="utf-8") as fh:
                ol = fh.read()
            audit = os.path.join(task, ".ws_state", "flow_audit.jsonl")
            has_audit = False
            if os.path.isfile(audit):
                with open(audit, encoding="utf-8") as fh:
                    has_audit = '"event": "approve-outline"' in fh.read() \
                        or '"event":"approve-outline"' in fh.read()
            if "approved: true" not in ol:
                problems.append("delivery_outline.yaml 未写入 approved: true")
            if not has_audit:
                problems.append("flow_audit.jsonl 未留痕")
    except Exception as e:
        problems.append("EXC %s" % e)
    finally:
        srv.shutdown()
        srv.server_close()
    return not problems, "approve-outline: %s" % ("全过" if not problems else problems)


EXTRA_CHECKS = (
    ("ws_pack delivery 打包（BUG-S5-01）", t_pack_delivery_basic),
    ("ws_pack --include-scripts（BUG-S5-01）", t_pack_include_scripts),
    ("contact_sheet 防越格（BUG-S5-02）", t_sheet_no_overflow),
    ("board report-preview e2e（收尾2）", t_board_report_preview),
    ("board approve-outline e2e（收尾2）", t_board_approve_outline),
)


def _extra_checks():
    os.makedirs(TMP_BASE, exist_ok=True)
    problems = []
    for name, fn in EXTRA_CHECKS:
        try:
            ok, msg = fn()
        except Exception as e:
            ok, msg = False, "EXC %s" % e
        print("[%s] extra — %s%s" % ("PASS" if ok else "FAIL", name,
                                     (" — " + msg) if msg else ""))
        if not ok:
            problems.append(name)
    shutil.rmtree(SCRATCH_FIX, ignore_errors=True)
    for d in os.listdir(TMP_BASE):
        if d.startswith(SESSION):
            shutil.rmtree(os.path.join(TMP_BASE, d), ignore_errors=True)
    return problems


def main():
    fails = []
    print("== test_six_agents_v11：六角色全链路持久化回归 ==")
    for name, sysid in SYS_MAP.items():
        rc, tail = _run_suite(name)
        mark = "PASS" if rc == 0 else "FAIL"
        print("[%s] %-18s %s — %s" % (mark, name, sysid, tail))
        if rc != 0:
            fails.append(name)
    problems = _static_checks()
    for pb in problems:
        print("[FAIL] static — %s" % pb)
    if not problems:
        print("[PASS] static        SYS-G1/G2（prompt_version ×6 + convention ≤70 + 渲染零漂移）")
    extra_problems = _extra_checks()
    total_fail = len(fails) + len(problems) + len(extra_problems)
    print("\n== test_six_agents_v11: %s ==" %
          ("ALL GREEN（0 FAIL）" if total_fail == 0
           else "%d FAIL: %s" % (total_fail, fails + problems + extra_problems)))
    return 1 if total_fail else 0


if __name__ == "__main__":
    sys.exit(main())
