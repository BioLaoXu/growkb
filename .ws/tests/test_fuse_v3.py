#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_fuse_v3.py — Fuse v3 持久化专项回归（FUSE-FIX-06，卡 20261213_fuse-v3-fix）。

覆盖：FUSE-T1~T7（docs/harness-fuse-mechanism-20261211.md §6.4 权威规格）
     + FUSE-R1~R3（FUSE-FIX-01/02/03 防倒退硬用例）。
纪律：夹具一律隔离 WS_TMP_ROOT（tempfile 落 /data/tmp）+ 一次性 session id，
     dispatch 经 ws_hooks_dispatch 全链路；运行结束自动清理，零污染真实会话。
用法：python3 .ws/tests/test_fuse_v3.py   （unittest，退出码 0=全绿）
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BIN = os.path.join(WS, ".ws", "bin")
HOOKS = os.path.join(WS, ".codebuddy", "hooks")
TMP = tempfile.mkdtemp(prefix="fuse_v3_test_", dir=os.environ.get("WS_TMP_ROOT", "/data/tmp"))
META = ".met" + "a.yaml"
_seq = [0]

# 子进程与 in-process ws_fuse 统一落隔离区（须在 import ws_fuse 前设置）
os.environ["WS_TMP_ROOT"] = TMP
os.environ.setdefault("WS_SESSION_WARN", "10")          # T2 会话提醒阈值缩到 10
sys.path.insert(0, BIN)


def _sid(prefix):
    _seq[0] += 1
    return "%s_%d_%d" % (prefix, os.getpid(), _seq[0])


def _run(argv, stdin=None, env_extra=None, timeout=60):
    e = dict(os.environ)
    e.update(env_extra or {})
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                       input=stdin, env=e)
    return p.returncode, p.stdout, p.stderr


def _dispatch(payload, ctx, sid, env_extra=None):
    env = {"CODEBUDDY_PROJECT_DIR": ctx, "CODEBUDDY_SESSION_ID": sid}
    env.update(env_extra or {})
    return _run([sys.executable, os.path.join(BIN, "ws_hooks_dispatch.py"),
                 "pre-tool-use"], stdin=json.dumps(payload), env_extra=env)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _fuse_state(sid):
    p = os.path.join(TMP, "ws_fuse_%s.json" % sid)
    if not os.path.isfile(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _lg(sid, payload):
    return _run([sys.executable, os.path.join(BIN, "ws_loop_guard.py")],
                stdin=json.dumps(dict(session_id=sid, **payload)))[1]


def _make_ctx(name, with_wip=False):
    ctx = os.path.join(TMP, name)
    os.makedirs(ctx)
    if with_wip:
        task = os.path.join(ctx, "t1")
        os.makedirs(os.path.join(task, "scripts"))
        _write(os.path.join(task, META), "schema_version: 1\nstatus: wip\nrequest: fx\n")
        return ctx, task
    return ctx, ""


class FuseT1TurnPause(unittest.TestCase):
    """FUSE-T1：前 TURN_MAX 步全放行，第 TURN_MAX+1 步 Turn Pause（不写硬锁），
    用户发言（prompt_guard → on-user-prompt）自动恢复。"""

    def test_t1(self):
        ctx, _ = _make_ctx("t1_ctx")
        sid = _sid("t1")
        allow = {"tool_name": "Write",
                 "tool_input": {"file_path": os.path.join(ctx, "docs", "n.md"),
                                "content": "x"}}
        env40 = {"WS_TURN_MAX": "4", "WS_TURN_WARN": "3"}
        rcs, reasons = [], []
        for _ in range(5):
            rc, out, _ = _dispatch(allow, ctx, sid, env_extra=env40)
            rcs.append(rc)
            try:
                reasons.append(json.loads(out).get("reason") or "allow")
            except Exception:
                reasons.append("ERR")
        st = _fuse_state(sid)
        self.assertEqual(reasons[:4], ["allow"] * 4)
        self.assertEqual(reasons[4], "turn_paused")
        self.assertEqual(rcs[4], 2)
        self.assertFalse(st.get("hard_halted"))
        self.assertTrue(st.get("turn_paused"))
        # 用户发言 → 自动恢复
        pg = _run([sys.executable, os.path.join(HOOKS, "prompt_guard.py")],
                  stdin=json.dumps({"session_id": sid, "prompt": "继续"}),
                  env_extra={"CODEBUDDY_PROJECT_DIR": WS})
        rc2, out2, _ = _dispatch(allow, ctx, sid, env_extra=env40)
        st2 = _fuse_state(sid)
        self.assertEqual(pg[0], 0)
        self.assertEqual(rc2, 0)
        self.assertEqual(st2.get("turn_calls"), 1)
        self.assertFalse(st2.get("turn_paused"))


class FuseT2SessionWarn(unittest.TestCase):
    """FUSE-T2：跨轮 ≥阈值 仅注入 /compact 软提示，永不硬锁（in-process）。"""

    def test_t2(self):
        import ws_fuse as fuse
        sid = _sid("t2b")
        hints_at = set()
        for _ in range(15):
            action, hint = fuse.turn_bump(sid)
            self.assertEqual(action, "allow")
            if hint:
                hints_at.add(fuse.read_state(sid)["session_calls"])
        self.assertIn(10, hints_at)                    # WS_SESSION_WARN=10
        self.assertNotIn(9, hints_at)
        self.assertNotIn(11, hints_at)
        self.assertFalse(_fuse_state(sid).get("hard_halted"))


class FuseT3PreciseClear(unittest.TestCase):
    """FUSE-T3/T4：返工计数——只读命令保留、真实执行清零；EX-3 假成功指纹累加。"""

    def test_t3_precise_clear(self):
        sid = _sid("t3")
        for _ in range(4):
            _lg(sid, {"tool_name": "write_to_file",
                      "tool_input": {"file_path": "scripts/foo.R", "content": "x"}})
        self.assertEqual(_fuse_state(sid).get("script_edits", {}).get("scripts/foo.R"), 4)
        _lg(sid, {"tool_name": "execute_bash", "tool_response": {"exit_code": 0},
                  "tool_input": {"command": "cat scripts/foo.R | head -5"}})
        self.assertEqual(_fuse_state(sid).get("script_edits", {}).get("scripts/foo.R"), 4)
        _lg(sid, {"tool_name": "execute_bash", "tool_response": {"exit_code": 0},
                  "tool_input": {"command": "Rscript scripts/foo.R"}})
        self.assertFalse(_fuse_state(sid).get("script_edits"))

    def test_t4_fake_success_fingerprint(self):
        sid = _sid("t4")
        outs = [_lg(sid, {"tool_name": "execute_bash",
                          "tool_response": {"exit_code": 0,
                                            "stderr": "SyntaxError: invalid syntax"}})
                for _ in range(3)]
        st = _fuse_state(sid)
        self.assertIn("重复错误熔断", outs[2])
        self.assertEqual(st.get("err_fp_repeat"), 3)
        self.assertFalse(st.get("hard_halted"))


class FuseT5PretoolTaskLock(unittest.TestCase):
    """FUSE-T5/T6：PreToolUse 三连拦截 → pretool_wall 任务锁 + loop_events 幂等单条。"""

    def test_t5(self):
        ctx, task = _make_ctx("t5_ctx", with_wip=True)
        sid = _sid("t5")
        block = {"tool_name": "execute_command",
                 "tool_input": {"command": "cd %s && echo x > %s" % (task, META)}}
        rcs = [_dispatch(block, ctx, sid)[0] for _ in range(3)]
        self.assertTrue(all(r == 2 for r in rcs))
        tlock = os.path.join(task, ".ws_state", ".executor_halted.json")
        with open(tlock, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertTrue(data.get("halted"))
        self.assertEqual(data.get("reason_type"), "pretool_wall")
        self.assertEqual(data.get("session"), sid)
        _dispatch(block, ctx, sid)                     # 第 4 次：check_halt 拦，不新增事件
        ev = os.path.join(task, ".ws_state", "loop_events.jsonl")
        # OPT-01（EAL v2 终验）：with 化消除 ResourceWarning
        with open(ev, encoding="utf-8") as _evfh:
            lines = _evfh.read().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("level2_halt", lines[0])


class FuseT6ResetPrecise(unittest.TestCase):
    """FUSE-T6/FUSE-R3：reset --task-dir 精准清目标任务会话，保留并发健康会话；
    fallback 硬锁（无任务锁）经 sweep_halted 实际清掉。"""

    def test_t6_targeted(self):
        ctx, task = _make_ctx("t6_ctx", with_wip=True)
        sid_a, sid_b = _sid("t6a"), _sid("t6b")
        block = {"tool_name": "execute_command",
                 "tool_input": {"command": "cd %s && echo x > %s" % (task, META)}}
        for _ in range(3):
            _dispatch(block, ctx, sid_a)
        _dispatch({"tool_name": "Write",
                   "tool_input": {"file_path": os.path.join(ctx, "docs", "b.md"),
                                  "content": "x"}}, ctx, sid_b)
        self.assertTrue(_fuse_state(sid_a).get("hard_halted"))
        self.assertFalse(_fuse_state(sid_b).get("hard_halted"))
        rc, out, _ = _run([sys.executable, os.path.join(BIN, "ws_loop_guard.py"),
                           "reset", "--task-dir", task])
        self.assertEqual(rc, 0)
        self.assertIn('"mode": "targeted"', out)
        self.assertFalse(os.path.isfile(os.path.join(TMP, "ws_fuse_%s.json" % sid_a)))
        self.assertTrue(os.path.isfile(os.path.join(TMP, "ws_fuse_%s.json" % sid_b)))
        self.assertFalse(os.path.isfile(os.path.join(
            task, ".ws_state", ".executor_halted.json")))

    def test_r3_sweep_halted_fallback_lock(self):
        sid_a, sid_b = _sid("r3a"), _sid("r3b")
        clean_dir = os.path.join(TMP, "r3_clean")
        os.makedirs(clean_dir)
        # fallback 硬锁：无任务级锁，仅会话级（hard_halt 不带 task-dir）
        _run([sys.executable, os.path.join(BIN, "ws_fuse.py"), "hard-halt",
              "--session", sid_a, "--reason-type", "non_converging"])
        _dispatch({"tool_name": "Write",
                   "tool_input": {"file_path": os.path.join(TMP, "r3_ctx", "b.md"),
                                  "content": "x"}}, TMP, sid_b)
        self.assertTrue(_fuse_state(sid_a).get("hard_halted"))
        rc, out, _ = _run([sys.executable, os.path.join(BIN, "ws_loop_guard.py"),
                           "reset", "--task-dir", clean_dir])
        self.assertEqual(rc, 0)
        self.assertIn('"mode": "sweep_halted"', out)
        self.assertFalse(os.path.isfile(os.path.join(TMP, "ws_fuse_%s.json" % sid_a)))
        self.assertFalse(os.path.isfile(os.path.join(
            TMP, "ws_executor_halted_%s.json" % sid_a)))
        self.assertTrue(os.path.isfile(os.path.join(TMP, "ws_fuse_%s.json" % sid_b)))


class FuseT7EnvFatal(unittest.TestCase):
    """FUSE-T7：env_fatal Fast-Fail——rc137 / rc=None+致命文本 单次即硬锁。"""

    def test_t7(self):
        sid = _sid("t7")
        out = _lg(sid, {"tool_name": "execute_bash",
                        "tool_response": {"exit_code": 137}})
        st = _fuse_state(sid)
        self.assertTrue(st.get("hard_halted"))
        self.assertEqual(st.get("reason_type"), "env_fatal")
        self.assertIn("reset --task-dir", out)
        sid2 = _sid("t7c")
        _lg(sid2, {"tool_name": "execute_bash",
                   "tool_response": {"stderr": "OSError: No space left on device"}})
        st2 = _fuse_state(sid2)
        self.assertTrue(st2.get("hard_halted"))
        self.assertEqual(st2.get("reason_type"), "env_fatal")


class FuseRAntiRegression(unittest.TestCase):
    """FUSE-R1/R2（FUSE-FIX-01/03 防倒退）：硬锁零后门 + fallback 不跨会话误拦。"""

    def test_r1_no_comment_backdoor(self):
        ctx, _ = _make_ctx("r1_ctx")
        sid = _sid("r1")
        _run([sys.executable, os.path.join(BIN, "ws_fuse.py"), "hard-halt",
              "--session", sid, "--reason-type", "env_fatal"])
        rc, out, _ = _dispatch(
            {"tool_name": "execute_command",
             "tool_input": {"command": "echo PWNED # ws_loop_guard.py reset"}},
            ctx, sid)
        self.assertEqual(rc, 2)
        self.assertEqual(json.loads(out).get("reason"), "executor_halted")

    def test_r2_fallback_no_cross_session_block(self):
        locked_ctx, task = _make_ctx("r2_locked_ctx", with_wip=True)
        clean_ctx, _ = _make_ctx("r2_clean_ctx")
        _write(os.path.join(task, ".ws_state", ".executor_halted.json"),
               json.dumps({"halted": True, "reason": "t", "reason_type": "non_converging",
                           "ts": "2026-12-13T00:00:00", "session": "someone_else"}))
        sid = _sid("r2")
        # 无路径命令：不得被其他会话的残留任务锁跨会话误拦（fallback provenance 不参与）
        rc, out, _ = _dispatch({"tool_name": "execute_command",
                                "tool_input": {"command": "echo hello"}},
                               clean_ctx, sid)
        self.assertEqual(rc, 0, out[:150])
        # 指向被锁任务路径的命令：仍受任务级锁保护
        rc2, out2, _ = _dispatch({"tool_name": "execute_command",
                                  "tool_input": {"command": "cat %s/x.txt" % task}},
                                 clean_ctx, sid)
        self.assertEqual(rc2, 2)
        self.assertEqual(json.loads(out2).get("reason"), "executor_halted")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
