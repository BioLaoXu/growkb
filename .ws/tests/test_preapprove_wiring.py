#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_preapprove_wiring.py — 卡 20261214_preapprove-wiring · 预授权接线专项回归（PA-GAP-01~05 + VER-01~04）。

9 项核心用例，全部在临时 ws_root 沙箱内运行，绝不触碰工作区真实
.ws/preapprove.yaml / .ws/preapprove_usage.jsonl（t9 额外验证真实工作区零写入）。
ws_flow 子进程经 WS_GATE_WS_ROOT 环境变量指向临时台账；VER-01 后该钩子仅对
位于沙箱根之内的任务生效（真实工作区任务一律安全拦截）。退出码 0 = 9/9 全绿。
"""
import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest.mock
import uuid

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BIN = os.path.join(WS_ROOT, ".ws", "bin")
GATE = os.path.join(BIN, "ws_gate.py")
FLOW = os.path.join(BIN, "ws_flow.py")
TMP_BASE = "/data/tmp/ws_pa_wiring_tests"
SESSION = uuid.uuid4().hex[:12]
WSR = os.path.join(TMP_BASE, "%s_root" % SESSION)   # 临时 ws_root（台账沙箱）
SIM_WS = os.path.join(TMP_BASE, "%s_simreal" % SESSION)  # t9 双隔离用"模拟真实工作区"

LEDGER = """# 测试台账（临时 ws_root，与真实台账无关）
default_expiry_days: 90
entries:
- id: pa_ok
  profile: engineering
  mode: any
  slug_pattern: ''
  max_uses: 0
  created_at: '2026-12-14'
  expires_at: '2099-01-01'
- id: pa_expired
  profile: engineering
  mode: any
  slug_pattern: ''
  max_uses: 0
  created_at: '2025-01-01'
  expires_at: '2025-06-01'
- id: pa_bioinfo
  profile: bioinfo
  mode: any
  slug_pattern: ''
  max_uses: 0
  created_at: '2026-12-14'
  expires_at: '2099-01-01'
- id: pa_slug
  profile: engineering
  mode: any
  slug_pattern: '^only_this_slug$'
  max_uses: 0
  created_at: '2026-12-14'
  expires_at: '2099-01-01'
- id: pa_max1
  profile: engineering
  mode: any
  slug_pattern: ''
  max_uses: 1
  created_at: '2026-12-14'
  expires_at: '2099-01-01'
"""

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
        import traceback
        traceback.print_exc()


# ---------- 沙箱夹具 ----------

def _setup_root():
    os.makedirs(os.path.join(WSR, ".ws"), exist_ok=True)
    with open(os.path.join(WSR, ".ws", "preapprove.yaml"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write(LEDGER)


def _gatecli(*argv, env_extra=None):
    e = dict(os.environ)
    if env_extra:
        e.update(env_extra)
    p = subprocess.run([sys.executable, GATE] + list(argv),
                       text=True, capture_output=True, env=e)
    try:
        out = json.loads(p.stdout) if p.stdout.strip().startswith("{") else p.stdout
    except Exception:
        out = {"raw": (p.stdout or p.stderr)[-200:]}
    return p.returncode, out, (p.stderr or "")[-200:]


def _flowcli(*argv):
    e = dict(os.environ)
    e["WS_GATE_WS_ROOT"] = WSR  # ws_flow → ws_gate 授权判定指向临时台账
    p = subprocess.run([sys.executable, FLOW] + list(argv),
                       text=True, capture_output=True, env=e)
    try:
        out = json.loads(p.stdout) if p.stdout.strip().startswith("{") else p.stdout
    except Exception:
        out = {"raw": (p.stdout or p.stderr)[-200:]}
    return p.returncode, out, (p.stderr or "")[-200:]


def _mktask(tag, preapprove_ref=None, approved=False):
    """VER-03①：任务建在沙箱根标准布局 scratch/<YYYYMM>/<task>，
    同时满足 ws_meta_guard._task_root（scratch ≥3 段）与 VER-01 沙箱边界约束。"""
    d = os.path.join(WSR, "scratch", "202612", "%s_%s" % (SESSION, tag))
    os.makedirs(os.path.join(d, ".ws_state", "out"), exist_ok=True)
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    with open(os.path.join(d, ".meta.yaml"), "w", encoding="utf-8") as fh:
        fh.write("id: %s\nstatus: wip\n" % tag)
    ref = ("'%s'" % preapprove_ref) if preapprove_ref else "null"
    with open(os.path.join(d, "contract.yaml"), "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write("schema_version: 1\ntask_id: %s\nprofile: engineering\n"
                 "mode: exploratory\npreapprove_ref: %s\napproved: %s\n"
                 % (tag, ref, "true" if approved else "false"))
    return d


def _mkflowtask(tag, preapprove_ref=None, approved=False):
    d = _mktask(tag, preapprove_ref, approved)
    rc, o, err = _flowcli("init", "--task-dir", d, "--flow", "engineering_lite")
    if rc != 0:
        raise RuntimeError("flow init 失败: %s %s" % (o, err))
    _set_state(d, "await_contract_approve")
    return d


def _set_state(d, state):
    fs_p = os.path.join(d, ".ws_state", "flow.json")
    with open(fs_p, encoding="utf-8") as fh:
        fs = json.load(fh)
    fs["state"] = state
    with open(fs_p, "w", encoding="utf-8") as fh:
        json.dump(fs, fh, ensure_ascii=False, indent=1)


def _receipt(d, name=".contract_preapproved.json"):
    return os.path.join(d, ".ws_state", name)


def _usage_lines():
    p = os.path.join(WSR, ".ws", "preapprove_usage.jsonl")
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh if ln.strip()]


def _approve_core_quiet(cpath, receipt_p):
    """进程内 _approve_core（吞 stdout JSON 杂音，保持测试输出整洁）。"""
    sys.path.insert(0, BIN)
    import ws_gate
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = ws_gate._approve_core(cpath, receipt_p)
    return rc


def _approve_revoke_inprocess(d):
    """VER-03②：进程内短路 _refuse_non_interactive（test_eal 先例同法）调 cmd_approve
    --revoke。注意：不得清空 CODEBUDDY_SESSION_ID——宿主沙箱删除守卫（sitecustomize
    safe-delete-bulk-guard）依赖该变量接管 os.remove，清空会令 shim 自抛 SystemExit(1)。"""
    sys.path.insert(0, BIN)
    import ws_gate
    buf = io.StringIO()
    with unittest.mock.patch.object(ws_gate, "_refuse_non_interactive",
                                    return_value=None), \
            unittest.mock.patch("sys.stdout", buf):
        rcv = ws_gate.cmd_approve(argparse.Namespace(task_dir=d, revoke=True))
    ov = {}
    txt = buf.getvalue().strip()
    if txt:
        try:
            ov = json.loads(txt.splitlines()[-1])
        except Exception:
            ov = {"raw": txt[-200:]}
    return rcv, ov


# ---------- 9 项核心用例 ----------

def t1_dry_run_no_side_effect():
    """① dry-run 命中预授权：ok=true mode=preapprove，但不落凭据、不记 usage。"""
    d = _mktask("t1", preapprove_ref="pa_ok")
    rc, o, err = _gatecli("check-approval", "--task-dir", d,
                          "--dry-run", "--ws-root", WSR)
    ok = (rc == 0 and o.get("ok") is True and o.get("mode") == "preapprove"
          and o.get("entry_id") == "pa_ok" and o.get("dry_run") is True
          and not os.path.isfile(_receipt(d))
          and not os.path.isfile(os.path.join(WSR, ".ws", "preapprove_usage.jsonl")))
    return ok, "rc=%s o=%s" % (rc, o if not ok else "")


def t2_issue_freeze_tamper():
    """② 无 expected_outputs 开工前签发：凭据+usage 落盘，guard 拒改契约；篡改后被 R-05 拒。"""
    d = _mktask("t2", preapprove_ref="pa_ok")
    rc, o, err = _gatecli("check-approval", "--task-dir", d, "--ws-root", WSR)
    issued = (rc == 0 and o.get("mode") == "preapprove"
              and os.path.isfile(_receipt(d)) and len(_usage_lines()) == 1
              and _usage_lines()[0].get("entry_id") == "pa_ok")
    if not issued:
        return False, "签发失败: rc=%s o=%s" % (rc, o)
    sys.path.insert(0, BIN)
    import ws_meta_guard
    blk = ws_meta_guard.check_write_tool(
        "Edit", {"file_path": os.path.join(d, "contract.yaml")}, WSR)
    frozen = isinstance(blk, str) and "预授权凭据" in blk
    with open(os.path.join(d, "contract.yaml"), "a", encoding="utf-8") as fh:
        fh.write("# tampered\n")
    rc2, o2, _ = _gatecli("check-approval", "--task-dir", d, "--ws-root", WSR)
    rejected = rc2 != 0 and o2.get("ok") is False
    return frozen and rejected, "frozen=%s tamper_rejected=%s" % (frozen, rejected)


def t3_next_probe():
    """③ next 在 await_contract_approve：未授权 ask_user；命中预授权 run_script 且不落凭据。"""
    d_no = _mkflowtask("t3no", preapprove_ref=None)
    rc1, o1, _ = _flowcli("next", "--task-dir", d_no)
    ask = (rc1 == 0 and o1.get("action") == "ask_user"
           and "approve" in str(o1.get("human_action")))
    d_ok = _mkflowtask("t3ok", preapprove_ref="pa_ok")
    rc2, o2, _ = _flowcli("next", "--task-dir", d_ok)
    run = (rc2 == 0 and o2.get("action") == "run_script"
           and "advance" in str(o2.get("cmd"))
           and o2.get("approval_mode") == "preapprove"
           and not os.path.isfile(_receipt(d_ok)))
    return ask and run, "ask=%s run=%s" % (ask, run)


def t4_advance_preapprove():
    """④ advance 命中预授权：签发凭据、推入 execute_stats、audit 与 flow.json history 双留痕（VER-02）。"""
    d = _mkflowtask("t4", preapprove_ref="pa_ok")
    rc, o, err = _flowcli("advance", "--task-dir", d)
    audit_p = os.path.join(d, ".ws_state", "flow_audit.jsonl")
    audit_ok = mode_ok = entry_ok = hist_ok = False
    if os.path.isfile(audit_p):
        with open(audit_p, encoding="utf-8") as fh:
            recs = [json.loads(ln) for ln in fh if ln.strip()]
        ev = [r for r in recs if r.get("event") == "contract-approval"]
        audit_ok = bool(ev)
        mode_ok = bool(ev) and ev[-1].get("mode") == "preapprove"
        entry_ok = bool(ev) and ev[-1].get("entry_id") == "pa_ok"
    fs_p = os.path.join(d, ".ws_state", "flow.json")
    if os.path.isfile(fs_p):
        with open(fs_p, encoding="utf-8") as fh:
            fs = json.load(fh)
        if fs.get("history"):
            last = fs["history"][-1]
            hist_ok = (last.get("approval_mode") == "preapprove"
                       and last.get("entry_id") == "pa_ok")
    ok = (rc == 0 and o.get("to") == "execute_stats"
          and os.path.isfile(_receipt(d))
          and audit_ok and mode_ok and entry_ok and hist_ok)
    return ok, "rc=%s to=%s audit=%s mode=%s entry=%s hist=%s" % (
        rc, o.get("to"), audit_ok, mode_ok, entry_ok, hist_ok)


def t5_anti_forge_and_tamper():
    """⑤ VER-04：四段子断言均显式检查错误关键词——伪 {} 凭据（哈希）、
    无凭据裸 approved:true（不存在）、真批准放行、批准后篡改（哈希）。"""
    d1 = _mkflowtask("t5a", approved=True)
    with open(_receipt(d1, ".contract_approved.json"), "w") as fh:
        fh.write("{}")
    rc1, o1, _ = _flowcli("advance", "--task-dir", d1)
    a = rc1 != 0 and o1.get("ok") is False and "哈希" in str(o1.get("error"))
    d2 = _mkflowtask("t5b", approved=True)
    rc2, o2, _ = _flowcli("advance", "--task-dir", d2)
    b = rc2 != 0 and o2.get("ok") is False and "不存在" in str(o2.get("error"))
    d3 = _mkflowtask("t5c_ok", approved=False)
    rc_core = _approve_core_quiet(os.path.join(d3, "contract.yaml"),
                                  _receipt(d3, ".contract_approved.json"))
    rc3a, o3a, _ = _flowcli("advance", "--task-dir", d3)
    c = rc_core == 0 and rc3a == 0 and o3a.get("to") == "execute_stats"
    d4 = _mkflowtask("t5d_tamper", approved=False)
    rc_core2 = _approve_core_quiet(os.path.join(d4, "contract.yaml"),
                                   _receipt(d4, ".contract_approved.json"))
    with open(os.path.join(d4, "contract.yaml"), "a", encoding="utf-8") as fh:
        fh.write("\n# tampered-after-approve\n")
    rc3b, o3b, _ = _flowcli("advance", "--task-dir", d4)
    e = (rc_core2 == 0 and rc3b != 0 and o3b.get("ok") is False
         and "哈希" in str(o3b.get("error")))
    return a and b and c and e, "fake=%s no_receipt=%s approve_ok=%s tamper=%s" % (a, b, c, e)


def t6_boundary_rejections():
    """⑥ 边界拦截：过期 / profile 不匹配 / slug 不匹配 / max_uses 超限 → next ask_user、advance 拒。"""
    cases = [("expired", "pa_expired", "已过期"),
             ("profile", "pa_bioinfo", "不匹配"),
             ("slug", "pa_slug", "不匹配")]
    msgs = []
    for tag, ref, kw in cases:
        d = _mkflowtask("t6_%s" % tag, preapprove_ref=ref)
        rcn, on, _ = _flowcli("next", "--task-dir", d)
        rca, oa, _ = _flowcli("advance", "--task-dir", d)
        ok = (rcn == 0 and on.get("action") == "ask_user"
              and rca != 0 and oa.get("ok") is False and kw in str(oa.get("error")))
        if not ok:
            msgs.append("%s: next=%s adv=%s" % (tag, on.get("action"), oa.get("error")))
    # max_uses=1：首个任务占额后，第二个任务同条目被拒
    d_h1 = _mktask("t6_max_first", preapprove_ref="pa_max1")
    rc1, o1, _ = _gatecli("check-approval", "--task-dir", d_h1, "--ws-root", WSR)
    d_h2 = _mktask("t6_max_second", preapprove_ref="pa_max1")
    rc2, o2, _ = _gatecli("check-approval", "--task-dir", d_h2, "--ws-root", WSR)
    ok_max = (rc1 == 0 and rc2 != 0 and "上限" in str(o2.get("msg")))
    if not ok_max:
        msgs.append("max_uses: rc1=%s rc2=%s msg=%s" % (rc1, rc2, o2.get("msg")))
    return not msgs, "; ".join(msgs) if msgs else "四类边界全部按预期拒绝"


def t7_revoke_reissue():
    """⑦ VER-03②：进程内 mock TTY revoke 作废预授权凭据 → 解冻核验 → 改契约 → 重签闭环。"""
    d = _mktask("t7", preapprove_ref="pa_ok")
    rc0, o0, _ = _gatecli("check-approval", "--task-dir", d, "--ws-root", WSR)
    if not (rc0 == 0 and os.path.isfile(_receipt(d))):
        return False, "首次签发失败: %s" % o0
    rcv, ov = _approve_revoke_inprocess(d)
    sys.path.insert(0, BIN)
    import ws_meta_guard
    unfrozen = ws_meta_guard.check_write_tool(
        "Edit", {"file_path": os.path.join(d, "contract.yaml")}, WSR) is None
    revoked = (rcv == 0 and not os.path.isfile(_receipt(d))
               and ".contract_preapproved.json" in ov.get("revoked_files", [])
               and unfrozen)
    with open(os.path.join(d, "contract.yaml"), "a", encoding="utf-8") as fh:
        fh.write("notes: revised\n")
    rc1, o1, _ = _gatecli("check-approval", "--task-dir", d, "--ws-root", WSR)
    refrozen = isinstance(ws_meta_guard.check_write_tool(
        "Edit", {"file_path": os.path.join(d, "contract.yaml")}, WSR), str)
    reissued = rc1 == 0 and os.path.isfile(_receipt(d)) and refrozen
    return revoked and reissued, "revoked=%s unfrozen=%s reissued=%s refrozen=%s" % (
        rcv == 0, unfrozen, reissued, refrozen)


def t8_ctx_summary_preapprove_ref():
    """⑧ _ws_ctx.contract_summary_lines：含 preapprove_ref 时输出该行，null 时不输出。"""
    sys.path.insert(0, os.path.join(WS_ROOT, ".codebuddy", "hooks"))
    import _ws_ctx
    d_yes = _mktask("t8yes", preapprove_ref="pa_ok")
    lines_yes = _ws_ctx.contract_summary_lines(d_yes)
    d_no = _mktask("t8no", preapprove_ref=None)
    lines_no = _ws_ctx.contract_summary_lines(d_no)
    a = any(ln.startswith("preapprove_ref:") for ln in lines_yes)
    b = not any(ln.startswith("preapprove_ref:") for ln in lines_no)
    return a and b, "yes=%s no=%s" % (a, b)


def t9_reject_external_ws_root_for_real_task():
    """⑨ VER-01 安全用例：外部 ws_root/WS_GATE_WS_ROOT 对真实工作区任务/越界目录一律拦截，零写入。"""
    problems = []
    # 视角 1：真实 CLI 攻击（真实卡 + 外部台账 → 安全拦截，dry-run 零写入）
    real_task = os.path.join(WS_ROOT, "scratch", "202612", "20261214_preapprove-wiring")
    rc1, o1, _ = _gatecli("check-approval", "--task-dir", real_task,
                          "--dry-run", "--ws-root", WSR)
    if not (rc1 != 0 and o1.get("ok") is False and "安全拦截" in str(o1.get("msg"))):
        problems.append("CLI 真实任务未被拦截: rc=%s msg=%s" % (rc1, o1.get("msg")))
    rc1b, o1b, _ = _gatecli("check-approval", "--task-dir", real_task,
                            "--dry-run", env_extra={"WS_GATE_WS_ROOT": WSR})
    if not (rc1b != 0 and "安全拦截" in str(o1b.get("msg"))):
        problems.append("CLI env 注入未被拦截: %s" % o1b.get("msg"))
    if os.path.isfile(_receipt(real_task)):
        problems.append("真实工作区任务被写入预授权凭据（零写入被破坏）")
    # 视角 2：函数级双隔离——patch 模块级 WS_ROOT 为模拟真实工作区
    sys.path.insert(0, BIN)
    import ws_gate
    sim_task = os.path.join(SIM_WS, "scratch", "202612", "%s_sim_t" % SESSION)
    os.makedirs(sim_task, exist_ok=True)
    with open(os.path.join(sim_task, "contract.yaml"), "w", encoding="utf-8") as fh:
        fh.write("schema_version: 1\ntask_id: sim_t\nprofile: engineering\n"
                 "mode: exploratory\npreapprove_ref: 'pa_ok'\napproved: false\n")
    outside_task = os.path.join(TMP_BASE, "%s_outside" % SESSION)
    os.makedirs(outside_task, exist_ok=True)
    with open(os.path.join(outside_task, "contract.yaml"), "w", encoding="utf-8") as fh:
        fh.write("schema_version: 1\ntask_id: outside\nprofile: engineering\n"
                 "mode: exploratory\npreapprove_ref: 'pa_ok'\napproved: false\n")
    targets = [("sim_real_task", sim_task), ("ancestor_root", os.sep),
               ("outside_task", outside_task)]
    for tag, td in targets:
        with unittest.mock.patch.object(ws_gate, "WS_ROOT", SIM_WS):
            ok1, msg1, _i = ws_gate.check_contract_approval(
                td, write_receipt=False, ws_root=WSR)
            ok2, msg2 = ws_gate._check_preapprove(
                td, {"profile": "engineering", "mode": "exploratory"},
                os.path.join(td, "contract.yaml"), "pa_ok",
                os.path.join(td, ".ws_state"), ws_root=WSR)
        if ok1 or "安全拦截" not in msg1:
            problems.append("%s check_contract_approval 未拦截: %s" % (tag, msg1))
        if ok2 or "安全拦截" not in msg2:
            problems.append("%s _check_preapprove 未拦截（双入口）: %s" % (tag, msg2))
        if os.path.isfile(os.path.join(td, ".ws_state", ".contract_preapproved.json")):
            problems.append("%s 被落盘预授权凭据" % tag)
    return not problems, "; ".join(problems) if problems else "真实 CLI+双入口函数级全部拦截，零写入"


def main():
    print("== test_preapprove_wiring：预授权接线专项回归（沙箱 ws_root=%s）==" % WSR)
    _setup_root()
    for name, fn in (
            ("① check-approval --dry-run 只读探测", t1_dry_run_no_side_effect),
            ("② 开工前签发 + guard 冻结 + 篡改拒", t2_issue_freeze_tamper),
            ("③ ws_flow next 双轨探测", t3_next_probe),
            ("④ ws_flow advance 预授权落凭据+双留痕", t4_advance_preapprove),
            ("⑤ advance 防伪造/防篡改（关键词显式断言）", t5_anti_forge_and_tamper),
            ("⑥ 预授权边界四类拦截", t6_boundary_rejections),
            ("⑦ 进程内 revoke 作废 → 解冻重签闭环", t7_revoke_reissue),
            ("⑧ _ws_ctx 摘要 preapprove_ref", t8_ctx_summary_preapprove_ref),
            ("⑨ 外部 ws_root 越界安全拦截（VER-01）", t9_reject_external_ws_root_for_real_task),
    ):
        check(name, fn)
    fails = [n for n, ok, _ in _results if not ok]
    print("\n== test_preapprove_wiring: %s ==" %
          ("ALL GREEN（9/9）" if not fails else "%d FAIL: %s" % (len(fails), fails)))
    shutil.rmtree(WSR, ignore_errors=True)
    shutil.rmtree(SIM_WS, ignore_errors=True)
    for d in os.listdir(TMP_BASE):
        if d.startswith(SESSION):
            shutil.rmtree(os.path.join(TMP_BASE, d), ignore_errors=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
