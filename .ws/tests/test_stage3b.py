#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_stage3b.py — 卡 20261214_sixagent-st3 · Stage 3B 回归。

覆盖（doc 2.2 / SYS-G13 / Checkpoint 第 4 条）：
  ws_flow init→next→advance 全链路（engineering_lite 精简流 + bio_pipeline 局部）
  Schema 校验拒绝推进；双轨大纲门禁（Option B user_chat / strict 拒 user_chat /
  user_tty 拒 Agent 进程）；critic 2 轮断路器（SYS-G13）；check-health；
  checkpoint/status；convention ≤70 行。
"""
import io
import json
import os
import shutil
import subprocess
import sys
import uuid

WS_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))  # .ws/tests/ → workspace 根（3 层）
FLOW = os.path.join(WS_ROOT, ".ws", "bin", "ws_flow.py")

TMP_BASE = "/data/tmp/ws_stage3b_tests"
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
        import traceback
        traceback.print_exc()


def _flowcli(*argv):
    p = subprocess.run([sys.executable, FLOW] + list(argv),
                       text=True, capture_output=True)
    try:
        return p.returncode, json.loads(p.stdout) if p.stdout.strip() else {}, p.stderr[-300:]
    except Exception:
        return p.returncode, {"raw": p.stdout[-300:]}, p.stderr[-300:]


def _mktask(tag, contract_extra=""):
    d = os.path.join(TMP_BASE, "%s_%s" % (SESSION, tag))
    os.makedirs(os.path.join(d, ".ws_state", "out"), exist_ok=True)
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    with open(os.path.join(d, "contract.yaml"), "w", encoding="utf-8") as fh:
        fh.write("schema_version: 1\ntask_id: t\nprofile: engineering\n"
                 "mode: exploratory\napproved: false\n" + contract_extra)
    return d


def _out(task, rel, obj):
    p = os.path.join(task, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def _set_state(task, state):
    p = os.path.join(task, ".ws_state", "flow.json")
    with open(p, encoding="utf-8") as fh:
        fs = json.load(fh)
    fs["state"] = state
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(fs, fh, ensure_ascii=False)


PLANNER_A = {"status": "done", "mode": "A", "deliverables_mode": "client",
             "contract_path": "contract.yaml", "plan_path": "PLAN.md",
             "based_on_recipe": None, "applied_memories": [],
             "midwork_gates": [{"metric": "keep_rate", "threshold": 0.8, "action": "halt"}],
             "client_deliverables": ["report"], "open_questions": []}
EXEC_DONE = {"status": "done", "mode": "stats", "scripts_run": ["scripts/01_x.sh"],
             "artifacts": [], "data_health_path": "results/data_health.json",
             "figures_reviewed": [], "lineage_summary": "ok", "escape_report": {}}


def t_e2e_lite():
    d = _mktask("e2e")
    rc, o, _ = _flowcli("init", "--task-dir", d, "--flow", "engineering_lite")
    if not (rc == 0 and o.get("state") == "init"):
        return False, "init: %s" % o
    rc, o, _ = _flowcli("next", "--task-dir", d)
    if not (rc == 0 and o.get("state") == "init" and o.get("action") == "run_script"):
        return False, "next(init) 应给 advance 指令: %s" % o.get("action")
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    if not (rc == 0 and o.get("to") == "plan_a"):
        return False, "advance init→plan_a: %s" % o
    rc, o, _ = _flowcli("next", "--task-dir", d)
    if not (rc == 0 and o.get("action") == "delegate" and o.get("agent") == "bio-planner"):
        return False, "next(plan_a): %s" % o
    # Schema 拒绝：缺 midwork_gates
    _out(d, ".ws_state/out/bio-planner.json",
         {k: v for k, v in PLANNER_A.items() if k != "midwork_gates"})
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    if rc == 0:
        return False, "缺必填键未拒绝"
    # Schema 通过
    _out(d, ".ws_state/out/bio-planner.json", PLANNER_A)
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    if not (rc == 0 and o.get("to") == "await_contract_approve"):
        return False, "advance plan_a: %s" % o
    # 契约未批准拒绝推进
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    if rc == 0:
        return False, "契约未批准仍放行"
    # PA-GAP-01 收紧后 advance 强制哈希核验——空 {} 伪凭据按预期被拒；
    # 改用官方 _approve_core 签发真凭据（approved 翻转 + sha256 绑定，与 test_harness_v36 G-05b 同法）
    sys.path.insert(0, os.path.join(WS_ROOT, ".ws", "bin"))
    import ws_gate
    rc_core = ws_gate._approve_core(
        os.path.join(d, "contract.yaml"),
        os.path.join(d, ".ws_state", ".contract_approved.json"))
    if rc_core != 0:
        return False, "_approve_core rc=%s" % rc_core
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    if not (rc == 0 and o.get("to") == "execute_stats"):
        return False, "advance gate: %s" % o
    _out(d, ".ws_state/out/bio-executor.json", EXEC_DONE)
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    if not (rc == 0 and o.get("to") == "final_gate"):
        return False, "advance execute_stats: %s" % o
    rc, o, _ = _flowcli("advance", "--task-dir", d, "--outcome", "ok")
    if not (rc == 0 and o.get("to") == "done"):
        return False, "advance final_gate→done: %s" % o
    rc, o, _ = _flowcli("status", "--task-dir", d)
    return rc == 0 and o.get("state") == "done", json.dumps(o.get("round_counts"))


def t_bad_outcome_refused():
    d = _mktask("bad_oc")
    _flowcli("init", "--task-dir", d, "--flow", "engineering_lite")
    _flowcli("advance", "--task-dir", d)  # init→plan_a
    _out(d, ".ws_state/out/bio-planner.json", PLANNER_A)
    rc, o, err = _flowcli("advance", "--task-dir", d, "--outcome", "banana")
    return rc != 0, o.get("error") or err


def t_outline_option_b():
    d = _mktask("outline_b")
    _flowcli("init", "--task-dir", d, "--flow", "bio_pipeline")
    _set_state(d, "await_outline_approve")
    _put_outline(d, approved=False)
    rc, o, _ = _flowcli("next", "--task-dir", d)
    if o.get("action") != "ask_user":
        return False, "非 strict 应 ask_user(Option B): %s" % o.get("action")
    rc, o, _ = _flowcli("approve-outline", "--task-dir", d, "--by", "user_chat",
                        "--note", "对话确认")
    if rc != 0:
        return False, o.get("error")
    txt = open(os.path.join(d, "delivery_outline.yaml"), encoding="utf-8").read()
    if "approved: true" not in txt:
        return False, "approved 未写入"
    fs = json.load(open(os.path.join(d, ".ws_state", "flow.json")))
    return fs["state"] == "report_draft", "flow 推进: %s" % fs["state"]


def t_strict_rejects_user_chat():
    d = _mktask("strict", contract_extra="strict_outline_approval: true\n")
    _flowcli("init", "--task-dir", d, "--flow", "bio_pipeline")
    _set_state(d, "await_outline_approve")
    _put_outline(d, approved=False)
    rc, o, _ = _flowcli("approve-outline", "--task-dir", d, "--by", "user_chat")
    if rc == 0:
        return False, "strict 下 user_chat 未拒"
    rc, o, _ = _flowcli("approve-outline", "--task-dir", d, "--by", "user_tty")
    return rc != 0 and "Agent" in (o.get("error") or ""), o.get("error")


def _put_outline(d, approved):
    with open(os.path.join(d, "delivery_outline.yaml"), "w", encoding="utf-8") as fh:
        fh.write("title: T\napproved: %s\nsections: []\n" % ("true" if approved else "false"))


def t_critic_circuit():
    d = _mktask("critic")
    _flowcli("init", "--task-dir", d, "--flow", "bio_pipeline")
    _set_state(d, "critic_b")
    critic_reject = {"mode": "B", "approved": False, "issues": [
        {"type": "style", "severity": "major", "location": "s1", "fix": "改写"}]}
    _out(d, ".ws_state/out/bio-reviewer-critic.json", critic_reject)
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    if not (rc == 0 and o.get("outcome") == "revise" and o.get("to") == "report_draft"):
        return False, "第1轮 revise: %s" % o
    cr = json.load(open(os.path.join(d, ".ws_state", "report_critic_rounds.json")))
    if cr.get("circuit_open") or cr.get("round") != 1:
        return False, "第1轮记账异常: %s" % cr
    # 第 2 轮仍否 → 断路
    _set_state(d, "critic_b")
    _out(d, ".ws_state/out/bio-reviewer-critic.json", critic_reject)
    rc, o, _ = _flowcli("advance", "--task-dir", d)
    cr = json.load(open(os.path.join(d, ".ws_state", "report_critic_rounds.json")))
    if not (cr.get("circuit_open") and cr.get("round") == 2 and o.get("to") == "await_user_decision"):
        return False, "断路未打开: %s / %s" % (cr, o)
    # 断路后停在 await_user_decision：next 成功且返回 ask_user（等待人工）
    rc, o, _ = _flowcli("next", "--task-dir", d)
    return (rc == 0 and o.get("state") == "await_user_decision"
            and o.get("action") == "ask_user"), json.dumps(o)[:120]


def t_check_health():
    d = _mktask("health")
    _put_health(d, {"anomaly": False, "keep_rate": 0.92, "sample_coverage": 6})
    rc, o, _ = _flowcli("check-health", "--task-dir", d)
    ok1 = rc == 0 and o.get("outcome") == "ok"
    _put_health(d, {"anomaly": True, "keep_rate": 0.3, "sample_coverage": 6})
    rc, o, _ = _flowcli("check-health", "--task-dir", d)
    ok2 = rc == 0 and o.get("outcome") == "anomaly"
    return ok1 and ok2, json.dumps(o)


def _put_health(d, obj):
    with open(os.path.join(d, "results", "data_health.json"), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)


def t_checkpoint():
    d = _mktask("cp")
    _flowcli("init", "--task-dir", d, "--flow", "engineering_lite")
    _out(d, "results/step1.tsv", "a\tb\n")
    _flowcli("checkpoint", "--task-dir", d, "--step", "stats1", "--status", "ok",
             "--artifacts", "results/step1.tsv", "--note", "统计步断点")
    cp = json.load(open(os.path.join(d, ".ws_state", "checkpoint.json")))
    sha = cp.get("artifacts_sha256", {}).get("results/step1.tsv")
    return cp.get("step") == "stats1" and bool(sha), json.dumps(cp)[:120]


def t_convention_lines():
    n = sum(1 for _ in open(os.path.join(WS_ROOT, ".codebuddy", "rules",
                                         "workspace-convention.md")))
    return n <= 70, "%d 行（须 ≤70）" % n


def main():
    os.makedirs(TMP_BASE, exist_ok=True)
    for name, fn in [
        ("端到端 lite 流（init→…→done）+ Schema 拒绝 + 契约门禁", t_e2e_lite),
        ("非法 outcome 拒绝", t_bad_outcome_refused),
        ("大纲 Option B（user_chat）+ flow 自动推进", t_outline_option_b),
        ("strict 拒 user_chat + user_tty 拒 Agent 进程", t_strict_rejects_user_chat),
        ("critic 2 轮断路器（SYS-G13）", t_critic_circuit),
        ("check-health ok/anomaly", t_check_health),
        ("checkpoint 断点落盘", t_checkpoint),
        ("convention ≤70 行", t_convention_lines),
    ]:
        check(name, fn)
    failed = [r for r in _results if not r[1]]
    print("\n== test_stage3b: %d/%d PASS ==" % (len(_results) - len(failed), len(_results)))
    for name, _, msg in failed:
        print("  FAIL: %s — %s" % (name, msg))
    for d in os.listdir(TMP_BASE):
        if d.startswith(SESSION):
            shutil.rmtree(os.path.join(TMP_BASE, d), ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
