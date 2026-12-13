#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_eal.py — EAL 自学习链路一致性自检（EAL-G1 ~ G11 可自动化子集）。

R-16（EAL-FIX-11）：把 v2.1 工单的 EAL 验收门禁固化为 unittest，全部在临时沙箱
（tempfile 目录，整副本 .ws/bin + 最小 .kb 骨架）内运行，绝不触生产 .kb/.kb.git。
运行：python3 -m unittest discover -s .ws/tests -p 'test_eal*.py' -v
或：python3 .ws/tests/test_eal.py

覆盖映射：
  G1 只读纪律 / G2 scope 归一化 / G3 抽离与脱敏 / G4 建议预算
  G5 (task,outcome) 去重与 promote_ready / G7 audit 盘点
  G9 只读文件系统 fail-open / G10 账本并发写压测 / G11 归档零断链
（G6 归档迁移与 G8 端到端建卡属重型实盘演练，由工单 6.2 通关命令集人工执行）
"""
import json
import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BIN = os.path.join(SRC, ".ws", "bin")
PY = sys.executable


def sh(script, *args, cwd=None):
    """在沙箱内运行 CLI，返回 (rc, stdout, stderr)。"""
    p = subprocess.run([PY, os.path.join(WS, ".ws", "bin", script)] + list(args),
                       capture_output=True, text=True, cwd=cwd or WS, timeout=90)
    return p.returncode, p.stdout, p.stderr


def last_json(stdout):
    for line in reversed(stdout.strip().splitlines()):
        try:
            return json.loads(line)
        except Exception:
            continue
    return {}


WS = ""


def setUpModule():
    global WS
    # 全局规则：临时产物优先 /data/tmp（禁默认 /tmp）
    WS = tempfile.mkdtemp(prefix="eal_g_test_", dir="/data/tmp")
    os.environ["WS_TMP_ROOT"] = os.path.join(WS, "tmproot")
    os.makedirs(os.environ["WS_TMP_ROOT"], exist_ok=True)
    os.makedirs(os.path.join(WS, ".ws", "bin"))
    for f in os.listdir(BIN):
        if f.endswith((".py", ".sh")):
            shutil.copy2(os.path.join(BIN, f), os.path.join(WS, ".ws", "bin", f))
    os.makedirs(os.path.join(WS, ".kb", "memory", ".staging"))
    os.makedirs(os.path.join(WS, ".kb", "recipes"))
    open(os.path.join(WS, ".ws", "config.yaml"), "w").write(
        "tools:\n  python: python3\n  rscript: Rscript\nharness:\n  min_seal_grade: 0.8\n")
    _write_mem("mem-cuttag-old", "cuttag,global", "promoter", "old aliased scope memory")
    _write_mem("mem-harness-g", "harness", "guard hook", "harness domain memory")


def tearDownModule():
    if os.path.isdir(WS):
        shutil.rmtree(WS, ignore_errors=True)


def _write_mem(mid, scope, trigger, content, staging=False, created_at="2026-12-01",
               expiration="2099-12-31", extra=""):
    d = os.path.join(WS, ".kb", "memory", ".staging" if staging else "")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "%s.yaml" % mid), "w", encoding="utf-8").write(
        "id: %s\ntype: gotcha\nscope: %s\ntask: t_prev\ntrigger: [%s]\ncontent: %s\n"
        "applied_tasks: [t_prev]\nmemory_strength: 1.0\nhalf_life_days: 90\n"
        "created_epoch: 1767200000.0\nstatus: %s\ncreated_at: %s\nexpiration: %s\n%s" % (
            mid, scope, trigger, content, "staging" if staging else "formal",
            created_at, expiration, extra))


def _make_task(name, profile="engineering", mode="exploratory", based_on="",
               verdict=None, loop_events=None):
    td = os.path.join(WS, "scratch", "202612", name)
    os.makedirs(os.path.join(td, "scripts"))
    os.makedirs(os.path.join(td, ".ws_state"))
    open(os.path.join(td, ".meta.yaml"), "w").write(
        "id: g-%s\nstatus: wip\nrequest: eal g-test %s\nmethods:\n  - unit\n" % (name, name))
    open(os.path.join(td, "contract.yaml"), "w").write(
        "profile: %s\nmode: %s\n%s" % (profile, mode,
                                       ("based_on_recipe: %s\n" % based_on) if based_on else ""))
    open(os.path.join(td, "scripts", "step1.py"), "w").write("print('g')\n")
    fp = subprocess.run(
        [PY, "-c",
         "import sys; sys.path.insert(0, %r); import ws_meta; "
         "print(ws_meta.scripts_fingerprint(%r))" % (os.path.join(WS, ".ws", "bin"), td)],
        capture_output=True, text=True).stdout.strip()
    open(os.path.join(td, ".ws_state", ".gate_receipt.json"), "w").write(json.dumps(
        {"ok": True, "gate_score": 0.9, "scripts_sha256": fp}))
    if verdict:
        open(os.path.join(td, ".ws_state", "REVIEW_VERDICT.json"), "w").write(
            json.dumps({"verdict": verdict, "round": 1}))
    if loop_events:
        open(os.path.join(td, ".ws_state", "loop_events.jsonl"), "w").write(loop_events)
    return td


def _cli_json(stdout):
    """emit_success/out_json 均为整块 JSON（多行缩进或单行）。"""
    try:
        return json.loads(stdout)
    except Exception:
        return last_json(stdout)


class EALG1ReadOnly(unittest.TestCase):
    """G1：search/advise 100% 纯只读——知识目录零改动，统计只进账本。"""

    def test_search_advise_leave_knowledge_dirs_untouched(self):
        def snap():
            out = {}
            for sub in (".kb/memory", ".kb/recipes"):
                root = os.path.join(WS, sub)
                out[sub] = sorted(
                    (f, os.path.getmtime(os.path.join(dirpath, f)))
                    for dirpath, _d, files in os.walk(root) for f in files)
            return out
        before = snap()
        for _ in range(3):
            rc, _o, _e = sh("ws_memory.py", "search", "--ws-root", WS, "--query", "promoter")
            self.assertEqual(rc, 0)
            rc, _o, _e = sh("ws_learn.py", "advise", "--product", "cut_tag",
                            "--query", "promoter", "--dry-run")
            self.assertEqual(rc, 0)
        self.assertEqual(snap(), before)
        rc, o, _e = sh("ws_memory.py", "search", "--ws-root", WS, "--query", "promoter")
        self.assertEqual(rc, 0)


class EALG2ScopeAlias(unittest.TestCase):
    """G2：scope 归一化——旧 cuttag 经验可被 --scope cut_tag 命中。"""

    def test_aliased_scope_searchable(self):
        rc, o, _e = sh("ws_memory.py", "search", "--ws-root", WS,
                       "--query", "promoter", "--scope", "cut_tag")
        self.assertEqual(rc, 0)
        payload = _cli_json(o)
        hits = ((payload.get("data") or {}).get("hits")) or []
        self.assertIn("mem-cuttag-old", [h.get("id") for h in hits],
                      json.dumps(hits, ensure_ascii=False)[:200])


class EALG3Extract(unittest.TestCase):
    """G3：过关抽离（配方 ≤40 行、零泄漏）+ 阻力信号自动起草 .staging。"""

    def test_extract_pass_and_resistance(self):
        td = _make_task("g3_pass", profile="bioinfo", verdict="pass")
        rc, o, _e = sh("ws_learn.py", "extract", "--task-dir", td)
        self.assertEqual(rc, 0)
        x = last_json(o)
        self.assertTrue(x.get("ok") and not x.get("skipped"), x)
        rfile = os.path.join(WS, ".kb", "recipes", "global-g3-pass.yaml")
        self.assertTrue(os.path.isfile(rfile), os.listdir(os.path.join(WS, ".kb", "recipes")))
        text = open(rfile, encoding="utf-8").read()
        self.assertLessEqual(len(text.splitlines()), 40)
        for leak in ("SP2026", "/data/", "2026121"):
            self.assertNotIn(leak, text)

        td2 = _make_task("g3_resist", profile="bioinfo", verdict="pass",
                         loop_events='{"reason":"fast_fail"}\n')
        rc, o, _e = sh("ws_learn.py", "extract", "--task-dir", td2)
        self.assertEqual(rc, 0)
        staging = os.listdir(os.path.join(WS, ".kb", "memory", ".staging"))
        self.assertTrue(any("g3-resist" in f or "g3_resist" in f for f in staging), staging)


class EALG4AdviceBudget(unittest.TestCase):
    """G4：advise 输出 ≤ 25 行。"""

    def test_advice_line_budget(self):
        rc, o, _e = sh("ws_learn.py", "advise", "--product", "cut_tag",
                       "--query", "promoter heatmap 启动子", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertLessEqual(len(o.strip().splitlines()), 25)


class EALG5UsageDedup(unittest.TestCase):
    """G5：(task,outcome) 去重 + 连续 pass 触发 promote_ready。"""

    def test_dedup_and_promote_ready(self):
        ledger_p = os.path.join(WS, ".kb", ".eal_usage.json")
        # 3 个不同任务各 pass 1 次 → reused_pass_count=3 且触发 promote_ready
        for i in range(3):
            td = _make_task("g5_use_%d" % i, based_on="rec-g5")
            rc, _o, _e = sh("ws_learn.py", "record-usage", "--task-dir", td,
                            "--outcome", "pass")
            self.assertEqual(rc, 0)
        # (task,outcome) 去重：同任务重复 pass 不再累计
        td0 = os.path.join(WS, "scratch", "202612", "g5_use_0")
        rc, _o, _e = sh("ws_learn.py", "record-usage", "--task-dir", td0, "--outcome", "pass")
        self.assertEqual(rc, 0)
        data = json.load(open(ledger_p))
        rec = data["recipes"]["rec-g5"]
        self.assertEqual(rec["reused_pass_count"], 3)
        self.assertEqual(rec["status"], "promote_ready")


class EALG7Audit(unittest.TestCase):
    """G7：audit 准确盘点 staging/碎片 scope。"""

    def test_audit_inventory(self):
        rc, o, _e = sh("ws_learn.py", "audit")
        self.assertEqual(rc, 0)
        payload = _cli_json(o)
        self.assertTrue(payload.get("ok"))
        self.assertIsInstance(payload.get("memory_staging"), list)
        # G3 用例遗留的阻力草稿应被盘点到
        self.assertTrue(any("g3-resist" in s for s in payload["memory_staging"]),
                        payload["memory_staging"])
        self.assertIsInstance(payload.get("scope_fragments"), list)


class EALG9ReadOnlyFS(unittest.TestCase):
    """G9：只读文件系统 fail-open——只读副本 search/advise 退出码 0。"""

    def test_readonly_copy_fail_open(self):
        ro = os.path.join(WS, "..", os.path.basename(WS) + "_ro")
        ro = os.path.abspath(ro)
        shutil.rmtree(ro, ignore_errors=True)
        shutil.copytree(os.path.join(WS, ".kb"), os.path.join(ro, ".kb"))
        os.makedirs(os.path.join(ro, ".ws"))
        shutil.copy2(os.path.join(WS, ".ws", "config.yaml"),
                     os.path.join(ro, ".ws", "config.yaml"))
        for dirpath, _d, files in os.walk(ro):
            for f in files:
                os.chmod(os.path.join(dirpath, f), 0o444)
            os.chmod(dirpath, 0o555)
        try:
            rc, _o, _e = sh("ws_memory.py", "search", "--ws-root", ro, "--query", "promoter")
            self.assertEqual(rc, 0)
            rc, _o, _e = sh("ws_learn.py", "advise", "--product", "cut_tag",
                            "--query", "promoter", "--ws-root", ro, "--dry-run")
            self.assertEqual(rc, 0)
        finally:
            for dirpath, _d, files in os.walk(ro):
                os.chmod(dirpath, 0o755)
                for f in files:
                    os.chmod(os.path.join(dirpath, f), 0o644)
            shutil.rmtree(ro, ignore_errors=True)


class EALG10ConcurrentLedger(unittest.TestCase):
    """G10：8 进程并发写账本——合法 JSON 且 0 丢失。"""

    def test_eight_writers_no_loss(self):
        ledger_p = os.path.join(WS, ".kb", ".eal_usage.json")
        # 8 个不同任务并发 pass（同任务会被 (task,outcome) 去重，压测须多任务）
        tasks = [_make_task("g10_use_%d" % i, based_on="rec-g10") for i in range(8)]
        procs = [subprocess.Popen(
            [PY, os.path.join(WS, ".ws", "bin", "ws_learn.py"), "record-usage",
             "--task-dir", t, "--outcome", "pass"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=WS)
            for t in tasks]
        for p in procs:
            self.assertEqual(p.wait(timeout=90), 0)
        data = json.load(open(ledger_p))
        rec = data["recipes"]["rec-g10"]
        self.assertEqual(rec["reused_pass_count"], 8)


class EALG11NoDanglingRefs(unittest.TestCase):
    """G11：归档后全仓零断链——.ws/bin 与 settings 无已归档脚本的可执行调用。"""

    def test_no_dangling_archived_refs(self):
        gone = ("ws_rrsi.py", "ws_disco_distill.py", "ws_embodied_plan.py",
                "ws_rsiflow_diag.py", "ws_open_science_wal.py")
        offenders = []
        files = [f for f in os.listdir(BIN) if f.endswith((".py", ".sh"))]
        settings = os.path.join(SRC, ".codebuddy", "settings.json")
        if os.path.isfile(settings):
            files.append(settings)
        for f in files:
            path = f if os.path.isabs(f) else os.path.join(BIN, f)
            with open(path, encoding="utf-8", errors="ignore") as fh:
                for i, line in enumerate(fh, 1):
                    s = line.strip()
                    if not s or s.startswith("#"):
                        continue
                    if "归档" in s or "archive" in s.lower() or "已退役" in s:
                        continue
                    for g in gone:
                        if g in s and not s.startswith(g):
                            offenders.append("%s:%d %s" % (f, i, s[:100]))
        self.assertEqual(offenders, [], "dangling refs: %s" % offenders[:5])


class EALG12GuardSelfRescue(unittest.TestCase):
    """G12：守卫自锁事故回归（2026-12-13 实录双缺陷）。
    缺陷 A：ws_hooks_dispatch.py 缺 import re → reset 白名单 NameError 被裸
    except 吞掉 → 熔断后连官方解锁命令都被拦，永续自锁闭环。
    缺陷 B：fuse fallback 推断与显式路径同权 → 无路径命令把任务级硬锁写进
    任意最新 wip 任务 → 残留锁全拦会话。"""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, BIN)
        import ws_hooks_dispatch as D
        import ws_fuse
        cls.D, cls.fuse = D, ws_fuse
        cls.task = _make_task("g12_halt_task")
        cls.tlock = os.path.join(cls.task, ".ws_state", ".executor_halted.json")

    @staticmethod
    def _write_lock(path):
        with open(path, "w") as fh:
            json.dump({"halted": True, "reason": "t", "reason_type": "non_converging",
                       "ts": "2026-12-13T00:00:00", "session": "t_g12"}, fh)

    def test_a1_import_re_present(self):
        # 缺陷 A 根因回归：模块必须真实导入 re（缺 import 则 re.search 抛 NameError）
        import re as _re
        src = open(os.path.join(BIN, "ws_hooks_dispatch.py"), encoding="utf-8").read()
        self.assertRegex(src, r"(?m)^import re$")
        self.assertIs(self.D.re, _re)

    def test_a2_reset_cmd_blocked_zero_backdoor(self):
        # FUSE-FIX-01（2026-12-13 复核裁定，方案 B 否决维持）：硬锁零后门——
        # 熔断锁在场时，任何命令（含官方解锁命令 reset）都必须被 _check_halt
        # 拦截。旧版子串白名单曾被 "echo x # ws_loop_guard.py reset" 100% 穿透。
        # 解锁唯一入口 = 用户终端 ws_loop_guard.py reset / 看板 POST /api/unhalt。
        self._write_lock(self.tlock)
        try:
            rc = self.D._check_halt(
                "t_g12", {"command": "python3 .ws/bin/ws_loop_guard.py reset "
                                    "--task-dir %s" % self.task})
            self.assertTrue(rc, "reset 后门回归：硬锁下的 reset 被放行")
        finally:
            os.remove(self.tlock)

    def test_a3_plain_cmd_blocked_with_lock(self):
        # 强度不减：显式路径命中带锁任务时，普通命令必须被拦
        self._write_lock(self.tlock)
        try:
            rc = self.D._check_halt(
                "t_g12", {"command": "cat %s/x.txt" % self.task})
            self.assertTrue(rc)
        finally:
            os.remove(self.tlock)

    def test_b1_provenance_contract(self):
        with unittest.mock.patch.dict(os.environ,
                                      {"CODEBUDDY_PROJECT_DIR": WS}):
            d, s = self.fuse.infer_task_dir_ex(self.task)
            self.assertEqual(s, "path")
            self.assertEqual(os.path.realpath(d), os.path.realpath(self.task))
            d2, s2 = self.fuse.infer_task_dir_ex("echo hello")
            self.assertEqual(s2, "fallback")
            self.assertTrue(d2)                      # 沙箱内存在 wip 任务
            self.assertEqual(self.fuse.infer_task_dir("echo hello"), d2)

    def test_b2_fallback_halt_no_task_lock(self):
        # 缺陷 B 回归：fallback 命中任务硬锁时，任务级锁不得落盘
        sid = "t_g12_fb"
        with unittest.mock.patch.dict(os.environ,
                                      {"CODEBUDDY_PROJECT_DIR": WS}):
            self.fuse.hard_halt_smart(sid, self.task, "fallback",
                                      "test reason", "env_fatal")
        self.assertFalse(os.path.isfile(self.tlock),
                         "fallback 不得写任务级硬锁")
        sess = os.path.join(os.environ["WS_TMP_ROOT"],
                            "ws_executor_halted_%s.json" % sid)
        self.assertTrue(os.path.isfile(sess), "会话级锁必须照写（强度不减）")
        events = os.path.join(self.task, ".ws_state", "loop_events.jsonl")
        last = open(events).read().strip().splitlines()[-1]
        self.assertIn('"event": "level2_halt"', last)
        self.assertIn("fallback", last)

    def test_b3_path_halt_writes_task_lock(self):
        # 强度不减：显式路径任务照旧任务级四落盘
        sid = "t_g12_path"
        self.fuse.hard_halt_smart(sid, self.task, "path", "test reason", "env_fatal")
        self.assertTrue(os.path.isfile(self.tlock))
        sess = os.path.join(os.environ["WS_TMP_ROOT"],
                            "ws_executor_halted_%s.json" % sid)
        self.assertTrue(os.path.isfile(sess))

    @classmethod
    def tearDownClass(cls):
        # 清理测试进程内 fuse 状态与锁（全部位于沙箱 tmproot / 沙箱任务内）
        for f in os.listdir(os.environ["WS_TMP_ROOT"]):
            if f.startswith("ws_fuse_t_g12") or f.startswith("ws_executor_halted_t_g12"):
                os.remove(os.path.join(os.environ["WS_TMP_ROOT"], f))
        if os.path.isfile(cls.tlock):
            os.remove(cls.tlock)


class EALG13PreapproveRevoke(unittest.TestCase):
    """G13（GAP-01 回归）：approve --revoke 对纯预授权任务（仅 .contract_preapproved.json）
    必须解冻契约；双凭据任务两份全清；无凭据报错 exit 1。进程内驱动，
    patch 掉 TTY/会话烙印判定（仅测试进程内，不影响 CLI 真实门禁）。"""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, BIN)
        import ws_gate
        cls.gate = ws_gate

    def _run_revoke(self, task):
        ns = argparse.Namespace(task_dir=task, revoke=True)
        # 会话烙印/TTY 门禁不在本测范围（且沙箱防删守卫要求 CODEBUDDY_SESSION_ID
        # 必须在位，不能清空）——仅豁免交互确认，聚焦 revoke 凭据处理逻辑。
        out = io.StringIO()
        with unittest.mock.patch.object(self.gate, "_refuse_non_interactive",
                                        return_value=None), \
                unittest.mock.patch("sys.stdout", out):
            rc = self.gate.cmd_approve(ns)
        return rc, out.getvalue()

    def test_a_pure_preapproved_revoke_unfreezes(self):
        task = _make_task("g13_pure_ppr")
        st = os.path.join(task, ".ws_state")
        open(os.path.join(st, ".contract_preapproved.json"), "w").write(
            json.dumps({"ok": True, "via": "preapprove"}))
        with open(os.path.join(task, "contract.yaml"), "a") as fh:
            fh.write("approved: true\n")
        rc, out = self._run_revoke(task)
        data = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(rc, 0, out)
        self.assertTrue(data.get("revoked"))
        self.assertIn(".contract_preapproved.json", data.get("revoked_files", []))
        self.assertFalse(os.path.exists(os.path.join(st, ".contract_preapproved.json")))
        self.assertIn("approved: false",
                      open(os.path.join(task, "contract.yaml")).read())

    def test_b_both_credentials_both_revoked(self):
        task = _make_task("g13_both")
        st = os.path.join(task, ".ws_state")
        for name in (".contract_approved.json", ".contract_preapproved.json"):
            open(os.path.join(st, name), "w").write(json.dumps({"ok": True}))
        rc, out = self._run_revoke(task)
        data = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(data.get("revoked_files", [])),
                         [".contract_approved.json", ".contract_preapproved.json"])
        for name in (".contract_approved.json", ".contract_preapproved.json"):
            self.assertFalse(os.path.exists(os.path.join(st, name)))

    def test_c_no_credentials_refused(self):
        task = _make_task("g13_none")
        rc, out = self._run_revoke(task)
        data = json.loads(out.strip().splitlines()[-1])
        self.assertEqual(rc, 1)
        self.assertFalse(data.get("ok"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
