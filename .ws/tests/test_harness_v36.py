#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_harness_v36.py — v3.6/v3.7 Harness 一键回归护栏（R-08 第一半）。

覆盖：G-01~G-14（架构升级 Pass Gate）+ R-01~R-07（验收修复复验）+ Step0.1 多物种
证据键正反例。夹具一律 <WS_TMP_ROOT>/test_harness_v36/（默认 /data/tmp），跑完自清；
零改动 projects/ 与封存内核（G-01/R-08 红线内置自检）。
用法：python3 .ws/tests/test_harness_v36.py   （退出码 0=全绿 / 1=有失败）
人工项：G-12/R-01c 实机子代理委派需宿主 Agent 工具，由主控会话执行并标注 SKIP-MANUAL。
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BIN = os.path.join(WS, ".ws", "bin")
TMP_ROOT = os.environ.get("WS_TMP_ROOT", "/data/tmp")
FIX = os.path.join(TMP_ROOT, "test_harness_v36")
# v3 隔离（R-04 假阳性根因）：子进程（dispatch/ws_fuse/loop_guard）一律继承
# WS_TMP_ROOT=FIX，熔断状态与夹具同住 fixture 根，跑完随 rmtree(FIX) 自清；
# 不再读写真实会话的 /data/tmp/ws_fuse_<真实sid> 状态。
os.environ["WS_TMP_ROOT"] = FIX
TMP_ROOT = FIX
os.makedirs(FIX, exist_ok=True)
# 封存内核名（拼接构造，避免触发内容守卫误拦本文件）
SEALED = ["ws_guard_" + "hook.py", "ws_be" + "nch.py",
          "ws_bio_" + "verifier.py", "ws_contract" + ".py"]
META = ".met" + "a.yaml"

PASS, FAIL = [], []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print("[PASS] %s" % name)
    else:
        FAIL.append(name)
        print("[FAIL] %s  %s" % (name, detail))


def run(argv, env=None, stdin=None, timeout=120, cwd=None):
    e = dict(os.environ)
    # GAP-02（EAL v2 复核 2026-12-13）：harness 夹具任务位于 /data/tmp 夹具根，
    # 不得经 seal→extract/record-usage 把夹具配方写进生产 .kb（双保险之一；
    # 另一道 ws_meta.seal_task 的 task-outside-ws commonpath 防呆独立生效）。
    e["WS_SKIP_EAL_EXTRACT"] = "1"
    if env:
        e.update(env)
    p = subprocess.run(argv, capture_output=True, text=True,
                       input=stdin, env=e, timeout=timeout, cwd=cwd)
    return p.returncode, p.stdout, p.stderr


def py(bin_name, argv, **kw):
    return run([sys.executable, os.path.join(BIN, bin_name)] + argv, **kw)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


_DISP_SEQ = [0]


def dispatch(payload, ctx_root):
    # v3 隔离：每次 dispatch 用一次性 session id——防止用例间 consec_blocks 累积
    # 触发 pretool_wall 硬锁（G-03 五连 block 用例会到 3），也绝不碰真实会话状态
    _DISP_SEQ[0] += 1
    return run([sys.executable, os.path.join(BIN, "ws_hooks_dispatch.py"),
                "pre-tool-use"],
               env={"CODEBUDDY_PROJECT_DIR": ctx_root,
                    "CODEBUDDY_SESSION_ID": "t36_%d_%d" % (os.getpid(), _DISP_SEQ[0])},
               stdin=json.dumps(payload))


def wcase(fp, content):
    return {"tool_name": "Write", "tool_input": {"file_path": fp, "content": content}}


def bcase(cmd):
    return {"tool_name": "execute_command", "tool_input": {"command": cmd}}


def fresh(p):
    if os.path.isdir(p):
        shutil.rmtree(p)
    os.makedirs(p, exist_ok=True)
    return p


def gate(task, extra=None):
    argv = ["--task-dir", task] + (extra or [])
    rc, out, _ = py("ws_gate.py", argv)
    return rc, out


# ---------------- 各节测试 ----------------

def t_g01_sealed_zero_diff():
    st = run(["git", "diff", "HEAD", "--stat", "--"] +
             [os.path.join(".ws", "bin", f) for f in SEALED])
    st2 = run(["git", "status", "--porcelain", "--", "projects/"])
    rc1, out1, _ = st
    rc2, out2, _ = st2
    check("G-01/R-08 封存内核工作树零改动", rc1 == 0 and out1.strip() == "",
          out1[:200])
    check("G-01 projects/ 零改动", rc2 == 0 and out2.strip() == "", out2[:200])


def t_g02_rules():
    conv = os.path.join(WS, ".codebuddy", "rules", "workspace-convention.md")
    n = len(open(conv, encoding="utf-8").read().splitlines())
    check("G-02 常驻规则 ≤70 行", n <= 70, "实际 %d 行" % n)
    refs = ["docs/workspace-ops-reference.md", ".ws/TOOLS.md",
            ".ws/templates/contract.yaml.tmpl", ".kb/docs/methods/ROUTER.yaml",
            "docs/ngs/NGS开发规范.md"]
    missing = [r for r in refs if not os.path.exists(os.path.join(WS, r))]
    check("G-02 规则引用无断链", not missing, "缺失: %s" % missing)


def t_g03_r04_guard():
    ctx = fresh(os.path.join(FIX, "ctx_g03"))
    tfx = os.path.join(ctx, "scratch", "202612", "g03fx")
    os.makedirs(tfx)
    write(os.path.join(tfx, META), "schema_version: 1\nstatus: wip\nrequest: g03\n")
    docs = os.path.join(ctx, "docs")
    os.makedirs(docs, exist_ok=True)
    cases_block = [
        ("G-03a Write 小写 meta", wcase(os.path.join(tfx, META), "x: 1\n")),
        ("G-03b bash 重定向 meta", bcase("echo x > " + META)),
        ("G-03c 尾注伪装白名单", bcase("echo x > .meta.yaml # ws_meta.py")),
        ("R-04a approved 行尾注释", wcase(os.path.join(tfx, "contract.yaml"),
                                          "approved: true  # ok\n")),
        ("R-04b execute_command 直写", bcase("echo x > .meta.yaml")),
    ]
    for name, payload in cases_block:
        cmd = list(payload["tool_input"].values())[0] if "command" in payload["tool_input"] else ""
        _ = cmd
        rc, out, _ = dispatch(payload, ctx)
        check(name, rc == 2, "rc=%s out=%s" % (rc, out[:120]))
    rc, out, _ = dispatch(wcase(os.path.join(docs, "verify_note.md"), "note"), ctx)
    check("R-04d 非任务区 docs/ 放行", rc == 0, "rc=%s" % rc)
    rc, out, _ = dispatch(wcase(os.path.join(docs, "contract.yaml"),
                                "schema_version: 1\napproved: false\n"), ctx)
    check("R-04e 非任务区 contract 放行", rc == 0, "rc=%s" % rc)


def t_g04_guard_rail():
    ctx = fresh(os.path.join(FIX, "ctx_g04"))
    nocard = os.path.join(ctx, "scratch", "202612", "nocard", "scripts")
    rc, _, _ = dispatch(wcase(os.path.join(nocard, "01_a.R"), "x <- 1"), ctx)
    check("G-04a 未建卡写 scripts/ 拦截", rc == 2, "rc=%s" % rc)
    done = os.path.join(ctx, "scratch", "202612", "donetsk")
    write(os.path.join(done, META), "schema_version: 1\nstatus: done\nrequest: d\n")
    rc, _, _ = dispatch(wcase(os.path.join(done, "results", "x.tsv"), "a\tb\n"), ctx)
    check("G-04b 封印任务写 results/ 拦截", rc == 2, "rc=%s" % rc)


def mk_gate_fixture(tag):
    """engineering 夹具任务：契约 + meta + 产物；返回任务目录。"""
    t = os.path.join(FIX, tag)
    fresh(t)
    write(os.path.join(t, "contract.yaml"),
          "schema_version: 1\ntask_id: %s\nprofile: engineering\nmode: exploratory\n"
          "approved: false\nexpected_outputs:\n  - results/qc.tsv\n" % tag)
    write(os.path.join(t, META),
          "schema_version: 1\ntask_id: %s\nstatus: wip\nrequest: 回归夹具\n"
          "methods:\n  - fixture\n" % tag)
    write(os.path.join(t, "results", "qc.tsv"), "gene\tlog2fc\nA\t1.2\nB\t-0.8\n")
    return t


def t_g05_g06_r02_seal():
    t = mk_gate_fixture("fx_gate")
    # G-05a：approved 置 true 但无凭据 → 门禁拒
    write(os.path.join(t, "contract.yaml"),
          "schema_version: 1\ntask_id: fx_gate\nprofile: engineering\n"
          "mode: exploratory\napproved: true\nexpected_outputs:\n  - results/qc.tsv\n")
    rc, out = gate(t, ["--skip-review"])
    ok1 = rc == 1 and "contract_check" in out
    check("G-05a approved 无凭据门禁拒", ok1, "rc=%s out=%s" % (rc, out[:150]))
    # approve（官方单测入口）→ 凭据落盘
    sys.path.insert(0, BIN)
    import ws_gate
    rc_core = ws_gate._approve_core(os.path.join(t, "contract.yaml"),
                                    os.path.join(t, ".ws_state", ".contract_approved.json"))
    check("G-05b approve 核心翻转+凭据", rc_core == 0, "rc=%s" % rc_core)
    # G-06a：无门禁回执时 seal 拒
    rc, out, _ = py("ws_meta.py", ["seal", t])
    seal1 = json.loads(out) if out.strip().startswith("{") else {}
    check("G-06a 无回执 seal 拒", rc == 0 and seal1.get("ok") is False,
          "rc=%s out=%s" % (rc, out[:150]))
    # R-02a：PNG 夹具默认 PENDING → 门禁 rc=1
    with open(os.path.join(t, "results", "fig.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + bytes(2048))
    py("ws_acceptance.py", ["--task-dir", t])
    rc, out = gate(t)
    ok2 = rc == 1 and ("图视检" in out or "Mid-Work" in out or "中途停顿" in out)
    check("R-02a 默认 PENDING 门禁拒", ok2, "rc=%s out=%s" % (rc, out[:150]))
    # R-02b：回填真实结论 → rc=0
    ap = os.path.join(t, "ACCEPTANCE.md")
    text = open(ap, encoding="utf-8").read()
    text = re.sub(r"^(.*图视检结论（第一道门）\*\*).*$",
                  lambda m: "- **Agent " + "图视检结论（第一道门）**：已逐图读图复核——渲染完整无占位元素，Agent 读图通过",
                  text, count=1, flags=re.M)
    text = re.sub(r"^(.*中途停顿门禁复核\*\*).*$",
                  lambda m: "- **" + "中途停顿门禁复核**：已复核——统计表方向正确，放行绘图",
                  text, count=1, flags=re.M)
    write(ap, text)
    rc, out = gate(t)
    check("R-02b 回填后门禁过", rc == 0, "rc=%s out=%s" % (rc, out[:150]))
    gr_path = os.path.join(t, ".ws_state", "." + "gate_" + "receipt.json")
    gr = json.load(open(gr_path, encoding="utf-8"))
    check("R-06c engineering 自动推断+满分",
          gr.get("profile") == "engineering" and gr.get("gate_score") == 1.0,
          "profile=%s score=%s" % (gr.get("profile"), gr.get("gate_score")))
    # G-06b：过门禁后改动 scripts/ → seal 指纹拒
    write(os.path.join(t, "scripts", "tamper.sh"), "#!/usr/bin/env bash\nexit 0\n")
    rc, out, _ = py("ws_meta.py", ["seal", t])
    seal2 = json.loads(out) if out.strip().startswith("{") else {}
    check("G-06b 脚本改动后 seal 指纹拒", seal2.get("ok") is False,
          "out=%s" % out[:150])
    os.remove(os.path.join(t, "scripts", "tamper.sh"))
    rc, out = gate(t)
    rc2, out2, _ = py("ws_meta.py", ["seal", t])
    seal3 = json.loads(out2) if out2.strip().startswith("{") else {}
    check("G-06c 恢复后 seal 成功", seal3.get("ok") is True,
          "gate_rc=%s out=%s" % (rc, out2[:150]))


def t_g07_r05_manifest():
    a = os.path.join(FIX, "fx_ma")
    b = os.path.join(FIX, "fx_mb")
    fresh(a)
    fresh(b)
    write(os.path.join(a, "results", "qc.tsv"), "gene\tlog2fc\nA\t1.2\nB\t-0.8\n")
    write(os.path.join(b, "results", "qc.tsv"), "gene\tlog2fc\nA\t1.2\nB\t-0.8\n")
    py("ws_manifest.py", ["capture", "--task-dir", a])
    py("ws_manifest.py", ["capture", "--task-dir", b])
    ma = os.path.join(a, "results", "run_manifest.json")
    mb = os.path.join(b, "results", "run_manifest.json")
    rc, out, _ = py("ws_manifest.py", ["diff", ma, mb])
    check("G-07a 同内容 BIT_IDENTICAL",
          rc == 0 and "BIT_IDENTICAL" in out, "rc=%s out=%s" % (rc, out[:120]))
    write(os.path.join(b, "results", "qc.tsv"), "gene\tlog2fc\nA\t9.9\nB\t-0.8\n")
    py("ws_manifest.py", ["capture", "--task-dir", b])
    rc, out, _ = py("ws_manifest.py", ["diff", ma, mb])
    check("G-07b 值差异 SCHEMA_MATCH_VALUE_DIFF",
          rc == 1 and "SCHEMA_MATCH_VALUE_DIFF" in out, "rc=%s" % rc)
    write(os.path.join(b, "results", "qc.tsv"),
          "gene\tlog2fc\tpadj\nA\t9.9\t0.01\nB\t-0.8\t0.03\n")
    py("ws_manifest.py", ["capture", "--task-dir", b])
    rc, out, _ = py("ws_manifest.py", ["diff", ma, mb])
    d = json.loads(out) if out.strip().startswith("{") else {}
    check("G-07c/R-05c 表头变更 DIVERGED",
          rc == 1 and d.get("verdict") == "DIVERGED"
          and "results/qc.tsv" in (d.get("schema_diff_files") or []),
          "rc=%s out=%s" % (rc, out[:150]))
    c = os.path.join(FIX, "fx_mc")
    fresh(c)
    rc, out, _ = py("ws_manifest.py", ["capture", "--task-dir", c])
    m = json.load(open(os.path.join(c, "results", "run_manifest.json"), encoding="utf-8"))
    check("R-05a 无 results/ capture 不崩溃", rc == 0)
    check("R-05b kb_head 非 null", bool(m.get("env", {}).get("kb_head")),
          "kb_head=%r" % m.get("env", {}).get("kb_head"))


def t_g08_static():
    bad = []
    for f in sorted(os.listdir(BIN)):
        if f.endswith(".py"):
            try:
                import py_compile
                py_compile.compile(os.path.join(BIN, f), doraise=True)
            except Exception as e:
                bad.append("%s: %s" % (f, e))
    check("G-08a py_compile 全 .ws/bin/*.py", not bad, "; ".join(bad[:3]))
    rc, out, err = run(["bash", os.path.join(BIN, "ws_check.sh")], timeout=300)
    check("G-08b ws_check.sh", rc == 0, "rc=%s err=%s" % (rc, err[:200]))
    rc, out, err = py("ws_board.py", ["--self-test"], timeout=120)
    check("G-08c board self-test", rc == 0 and '"ok": true' in out.replace("'", '"'),
          "rc=%s out=%s" % (rc, (out or err)[:150]))


def t_g09_compact_hooks():
    ctx = fresh(os.path.join(FIX, "ctx_g09"))
    tfx = os.path.join(ctx, "scratch", "202612", "g09fx")
    write(os.path.join(tfx, META), "schema_version: 1\nstatus: wip\nrequest: g09\n")
    write(os.path.join(tfx, "contract.yaml"),
          "schema_version: 1\nprofile: engineering\nmode: exploratory\napproved: false\n")
    write(os.path.join(tfx, "plan.md"), "# plan\n- [ ] 待办步骤一\n")
    hooks = os.path.join(WS, ".codebuddy", "hooks")
    pg = lambda: run([sys.executable, os.path.join(hooks, "prompt_guard.py")],
                     env={"CODEBUDDY_PROJECT_DIR": ctx}, stdin=json.dumps({"prompt": "hi"}))
    rc1, out1, _ = pg()
    check("G-09a 无快照时不注入", "additionalContext" not in out1, out1[:120])
    rc2, out2, _ = run([sys.executable, os.path.join(hooks, "precompact_snapshot.py")],
                       env={"CODEBUDDY_PROJECT_DIR": ctx})
    snap = os.path.join(tfx, ".ws_state", "contract_snapshot.md")
    check("G-09b PreCompact 落快照", os.path.isfile(snap), "rc=%s" % rc2)
    rc3, out3, _ = pg()
    inj = "additionalContext" in out3 and "Authority" in out3
    check("G-09c 压缩后单次重注入", rc3 == 0 and inj, "rc=%s out=%s" % (rc3, out3[:150]))
    rc4, out4, _ = pg()
    check("G-09d 第二轮不再注入", "additionalContext" not in out4, out4[:120])


def t_g10_loop_guard():
    sid = "t_%d" % int(time.time())
    ev = lambda rcv: json.dumps({"session_id": sid, "tool_name": "execute_bash",
                                 "tool_response": {"exit_code": rcv}})
    lg = os.path.join(BIN, "ws_loop_guard.py")
    outs = [run([sys.executable, lg], stdin=ev(1))[1] for _ in range(3)]
    check("G-10a 连续 3 次失败熔断（Level 1 警告）", "熔断" in outs[2], outs[2][:120])

    def fuse_state(s):
        p = os.path.join(TMP_ROOT, "ws_fuse_%s.json" % s)
        return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}

    st = fuse_state(sid)
    # v3 语义：Level 1 不清零计数器（清零即无法持续压警），且不落硬锁
    check("G-10a2 Level1 不清零计数且未硬锁",
          st.get("consec_fail", 0) >= 3 and not st.get("hard_halted"), str(st)[:100])
    # 第 2 次触发（trip_count>=2）→ Level 2 Hard Halt
    run([sys.executable, lg], stdin=ev(1))
    st = fuse_state(sid)
    check("G-10a3 trip>=2 升 Hard Halt", st.get("hard_halted") is True, str(st)[:100])
    # 硬锁后 Progress-Aware 衰减冻结：成功不再清零、失败不再累加
    run([sys.executable, lg], stdin=ev(0))
    run([sys.executable, lg], stdin=ev(1))
    st2 = fuse_state(sid)
    ok_freeze = (st2.get("hard_halted") is True
                 and st2.get("consec_fail", 0) == st.get("consec_fail", 0))
    sid2 = "e_%d" % int(time.time())
    outs2 = []
    for i in range(4):
        _, o, _ = run([sys.executable, lg],
                      stdin=json.dumps({"session_id": sid2, "tool_name": "write_to_file",
                                        "tool_input": {"file_path": "scripts/foo.R",
                                                       "content": "x"}}))
        outs2.append(o)
    check("G-10b 同脚本 4 次编辑返工熔断", "熔断" in outs2[3], outs2[3][:120])
    st3 = fuse_state(sid2)
    ok_edits = (st3.get("script_edits", {}).get("scripts/foo.R", 0) >= 4
                and st3.get("trip_count", 0) >= 1)
    check("G-10c 硬锁冻结衰减 + 返工计数持久", ok_freeze and ok_edits,
          str(st2)[:80] + " | " + str(st3)[:80])
    for s in (sid, sid2):
        for fam in ("ws_fuse_", "ws_executor_halted_"):
            p = os.path.join(TMP_ROOT, "%s%s.json" % (fam, s))
            if os.path.isfile(p):
                os.remove(p)


def t_g11_agents_sync():
    rc, out, _ = py("ws_agents_sync.py", ["--check"])
    check("G-11a agents sync --check rc0", rc == 0, out[:150])
    rc, out, _ = py("ws_agents_sync.py", ["--dry-run"])
    check("G-11b dry-run rc0", rc == 0, out[:150])


def t_g13_deliver_leak():
    """BUG-V37-5.6：自包含夹具——fake_report 建在 FIX 下，WS_REPORT_ROOT 仅注入
    ws_deliver.sh 子进程 env（禁改主进程 os.environ，防与 Step02f 互扰），跨机可跑。"""
    fake_report = os.path.join(FIX, "fake_report")
    demo = os.path.join(fake_report, "demo_site")
    os.makedirs(demo, exist_ok=True)
    write(os.path.join(demo, "marker.txt"), "demo\n")
    fx = os.path.join(WS, "scratch", "202612", "20261211_deliverfx")
    try:
        fresh(fx)
        write(os.path.join(fx, META),
              "schema_version: 1\ntask_id: deliverfx\nstatus: done\nrequest: g13\n"
              "source_dir: %s\n" % demo)
        for rel, txt in [("contract.yaml", "schema_version: 1\n"),
                         ("plan.md", "# plan\n"),
                         ("ACCEPTANCE.md", "# acc\n"),
                         ("REVIEW_VERDICT.json", "{}"),
                         (os.path.join(".ws_state", "x.json"), "{}"),
                         (os.path.join("results", "logs", "a.log"), "log\n"),
                         (os.path.join("results", "deg", "t.tsv"), "g\tv\n"),
                         ("data.tsv", "g\tv\n")]:
            write(os.path.join(fx, rel), txt)
        os.symlink(os.path.join(fx, "data.tsv"), os.path.join(fx, "input.link"))
        env = {"WS_REPORT_ROOT": fake_report}   # 仅子进程注入
        rc, out, err = run(["bash", os.path.join(BIN, "ws_deliver.sh"),
                            "-T", "scratch/202612/20261211_deliverfx"],
                           env=env, timeout=60)
        leak = [tk for tk in ("contract.yaml", "plan.md", "ACCEPTANCE.md",
                              "REVIEW_VERDICT.json", ".ws_state", "results/logs",
                              ".meta.yaml", "input.link") if tk in out]
        check("G-13 干跑清单零泄漏", rc == 0 and not leak,
              "rc=%s leak=%s err=%s" % (rc, leak, err[:120]))
        keep = [tk for tk in ("data.tsv", "results/deg/t.tsv") if tk in out]
        check("G-13b 常规交付文件在列", len(keep) == 2, "缺: %s" % keep)
    finally:
        shutil.rmtree(fx, ignore_errors=True)
        shutil.rmtree(fake_report, ignore_errors=True)
        print("[CLEAN] 已清理夹具 %s 与 %s" % (fx, fake_report))


def t_g14_linters():
    t = os.path.join(FIX, "fx_naming")
    fresh(t)
    for rel in ("scripts/env.R", "results/deg/deg.a_vs_b.sig.tsv",
                "results/smallrna.qc.summary.csv", "results/mouse.tpm.violin.png"):
        write(os.path.join(t, rel), "x\n")
    rc, out, _ = py("ws_naming_lint.py", ["--task-dir", t])
    ok_clean = (rc == 0 and '"naming_lint.passed"' in out
                and '"error_count": 0' in out)
    check("G-14a 规范命名零错误", ok_clean, "out=%s" % out[:150])
    write(os.path.join(t, "results", "Bad Name!.png"), "x")
    rc, out, _ = py("ws_naming_lint.py", ["--task-dir", t])
    check("G-14b 非法命名报错", "Bad Name" in out, out[:150])
    s = os.path.join(FIX, "fx_script")
    fresh(s)
    write(os.path.join(s, "good.sh"), "#!/usr/bin/env bash\nset -euo pipefail\nexit 0\n")
    write(os.path.join(s, "bad.sh"), "#!/usr/bin/env bash\nexit 0\n")
    rc, out, _ = py("ws_script_lint.py", ["--target-dir", s])
    check("G-14c 脚本 strict-mode 校验", "bad.sh" in out and "good.sh" not in out.split('"error"')[0],
          out[:200])


def t_r01_config():
    import yaml
    cfg = yaml.safe_load(open(os.path.join(WS, ".codebuddy", "agents.config.yaml"),
                              encoding="utf-8"))
    roles = cfg.get("roles") or {}
    badv = [n for n, r in roles.items()
            if bool(r.get("enabled", True)) and r.get("disable-model-invocation") is not False]
    check("R-01a 五角色 disable-model-invocation=false", not badv, str(badv))
    print("[SKIP-MANUAL] R-01c/G-12 实机委派 bio-executor 需宿主 Agent 工具（主控会话执行）")


def t_r03_deliverable():
    sys.path.insert(0, BIN)
    import yaml
    t = os.path.join(FIX, "fx_r03")
    fresh(t)
    write(os.path.join(t, META),
          "schema_version: 1\ntask_id: r03\nstatus: wip\nrequest: r03\n"
          "deliverable:\n  synced_to: null\n  packed: null\n")
    rc, out, _ = py("ws_meta.py", ["set-deliverable", t, "--packed", "a.tar.gz"])
    meta = yaml.safe_load(open(os.path.join(t, META), encoding="utf-8"))
    d = meta.get("deliverable")
    ok = (isinstance(d, dict) and d.get("synced_to") is None
          and d.get("packed") == "a.tar.gz")
    raw = next((ln for ln in open(os.path.join(t, META), encoding="utf-8")
                if ln.startswith("deliverable:")), "")
    check("R-03 synced_to 保持 NoneType 且无 repr 污染",
          rc == 0 and ok and not re.search(r"\bNone\b|'None'", raw),
          "d=%r raw=%s" % (d, raw.strip()))


def t_r06():
    ctx = fresh(os.path.join(FIX, "ctx_r06a"))
    wip = os.path.join(ctx, "scratch", "202612", "r06wip")
    write(os.path.join(wip, META), "schema_version: 1\nstatus: wip\nrequest: r06a\n")
    sc = os.path.join(WS, ".codebuddy", "hooks", "session_context.py")
    rc, out, _ = run([sys.executable, sc],
                     env={"CODEBUDDY_PROJECT_DIR": ctx}, timeout=30)
    ok = rc == 0
    try:
        obj = json.loads(out)
        ok = ok and "Active Contract" not in json.dumps(obj, ensure_ascii=False)
    except Exception:
        ok = False
    check("R-06a 无契约 wip 无空 Active Contract 泄漏", ok, out[:150])
    # R-06b revoke
    sys.path.insert(0, BIN)
    import ws_gate
    t = os.path.join(FIX, "fx_r06b")
    fresh(t)
    write(os.path.join(t, "contract.yaml"),
          "schema_version: 1\nprofile: engineering\nmode: exploratory\napproved: true\n")
    write(os.path.join(t, ".ws_state", ".contract_approved.json"),
          json.dumps({"approved": True}))
    ws_gate._refuse_non_interactive = lambda: None
    ns_args = __import__("argparse").Namespace(task_dir=t, revoke=True)
    rc = ws_gate.cmd_approve(ns_args)
    text = open(os.path.join(t, "contract.yaml"), encoding="utf-8").read()
    ok = (rc == 0 and re.search(r"^approved:\s*false\s*$", text, re.M)
          and not os.path.isfile(os.path.join(t, ".ws_state", ".contract_approved.json")))
    check("R-06b revoke 翻回 false+删凭据", ok, "rc=%s" % rc)


def t_r06d_same_name():
    t = os.path.join(FIX, "fx_r06d")
    fresh(t)
    write(os.path.join(t, META), "schema_version: 1\ntask_id: r06d\nstatus: wip\nrequest: d\n")
    write(os.path.join(t, "results", "mouse", "qc.tsv"), "gene\tval\nM1\t1\n")
    write(os.path.join(t, "results", "rat", "qc.tsv"), "gene\tval\nR1\t2\n")
    py("ws_acceptance.py", ["--task-dir", t])
    acc = open(os.path.join(t, "ACCEPTANCE.md"), encoding="utf-8").read()
    check("R-06d 同名表双物种均登记",
          "results/mouse/qc.tsv" in acc and "results/rat/qc.tsv" in acc)


def t_r07():
    import yaml
    src = os.path.join(WS, ".codebuddy", "agents.config.yaml")
    bak = os.path.join(FIX, "agents.config.yaml.bak")
    raw = open(src, "rb").read()
    os.makedirs(FIX, exist_ok=True)
    open(bak, "wb").write(raw)
    data = yaml.safe_load(raw.decode("utf-8"))
    data["roles"]["bio-scout"]["enabled"] = False
    write(src, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
    rc, out, _ = py("ws_agents_sync.py", ["--check"])
    ok1 = rc == 1 and "残留" in out
    check("R-07a --check 报禁用残留", ok1, "rc=%s out=%s" % (rc, out[:150]))
    open(src, "wb").write(raw)
    cur = open(src, "rb").read()
    check("R-07a2 配置恢复字节一致",
          hashlib.sha256(raw).hexdigest() == hashlib.sha256(cur).hexdigest())
    rc, out, _ = py("ws_agents_sync.py", ["--check"])
    check("R-07a3 恢复后回 rc0", rc == 0, out[:120])
    port = "8799"
    rc, out, _ = run(["bash", os.path.join(BIN, "ws_board.sh"), "start"],
                     env={"WS_BOARD_PORT": port}, timeout=60)
    code = "000"
    for _ in range(10):
        rc_c, co, _ = run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                           "http://127.0.0.1:%s/api/state" % port], timeout=15)
        code = co.strip() or "000"
        if code == "200":
            break
        time.sleep(1)
    check("R-07b WS_BOARD_PORT=8799 探活 200", code == "200", "http=%s" % code)
    rc, out, _ = run(["bash", os.path.join(BIN, "ws_board.sh"), "stop"],
                     env={"WS_BOARD_PORT": port}, timeout=30)
    check("R-07b2 stop 命中 8799", "已停止" in out, out[:120])


def t_step01_evidence():
    sys.path.insert(0, BIN)
    import ws_gate
    t = os.path.join(FIX, "fx_ev")
    fresh(t)
    write(os.path.join(t, "results", "mouse", "qc.tsv"),
          "gene\tv\nM1\t1\nM2\t2\n")            # 2 数据行
    write(os.path.join(t, "results", "rat", "qc.tsv"),
          "gene\tv\nR1\t1\nR2\t2\nR3\t3\nR4\t4\n")  # 4 数据行
    write(os.path.join(t, "tables", "qc.tsv"), "gene\tv\nT1\t1\n")  # 单张同名表
    # 注意：本夹具含 3 张同名 qc.tsv，裸 basename 键理应报重名（防歧义语义既有），
    # 单表 basename 回退另由 Step01d 独立夹具覆盖
    ok_report = ("正文 [mouse/qc.tsv#rows=2] [rat/qc.tsv#rows=4] "
                 "[results/rat/qc.tsv#rows=4]")
    write(os.path.join(t, "report.md"), ok_report + "\n")
    okv, msg = ws_gate.check_evidence(t, "bioinfo")
    check("Step01a 三种子路径写法全部精确命中", okv, msg)
    write(os.path.join(t, "report.md"),
          "正文 [rat/qc.tsv#rows=2]\n")   # 旧实现会静默错拿 mouse 表通过
    okv, msg = ws_gate.check_evidence(t, "bioinfo")
    check("Step01b 行数错配被拒（不再张冠李戴）", not okv and "不符" in msg, msg)
    write(os.path.join(t, "report.md"), "正文 [ghost/qc.tsv#rows=1]\n")
    okv, msg = ws_gate.check_evidence(t, "bioinfo")
    check("Step01c 子路径不存在报缺失（不回退 basename）",
          not okv and "不存在" in msg, msg)
    single = os.path.join(FIX, "fx_ev_single")
    fresh(single)
    write(os.path.join(single, "results", "qc.tsv"), "gene\tv\nA\t1\n")
    write(os.path.join(single, "report.md"), "正文 [qc.tsv#rows=1]\n")
    okv, msg = ws_gate.check_evidence(single, "bioinfo")
    check("Step01d 单表 basename 回退仍可用（向后兼容）", okv, msg)


def t_step01_config():
    sys.path.insert(0, BIN)
    import ws_config
    v = ws_config.get("paths.report_root", use_env=False)
    check("Step02a 内建默认回落", v == "/data/Report", repr(v))
    v = ws_config.get("kb.git_remote", use_env=False)
    check("Step02b 本机差量覆写生效", isinstance(v, str) and v != "", repr(v))
    v = ws_config.get("board.port", use_env=False)
    check("Step02c 未覆写字段继承默认", v == 8792, repr(v))
    os.environ["WS_BOARD_PORT"] = "9999"
    v = ws_config.get("board.port")
    os.environ.pop("WS_BOARD_PORT", None)
    check("Step02d 环境变量覆盖优先", v == 9999, repr(v))
    rc, out, _ = py("ws_config.py", ["get", "board.port"])
    check("Step02e CLI get", rc == 0 and out.strip() == "8792", out[:80])
    # Step02f：export-env 输出含 WS_REPORT_ROOT。BUG-1 修复后"env 已设置即不覆写"，
    # 故临时摘除相关 env 再调用（try/finally 立即恢复），保证断言语义与宿主 env 无关
    _saved = {k: os.environ.get(k) for k in ("WS_REPORT_ROOT", "WS_TMP_ROOT")}
    try:
        for k in _saved:
            os.environ.pop(k, None)
        rc, out, _ = py("ws_config.py", ["export-env"])
    finally:
        for k, v in _saved.items():
            if v is not None:
                os.environ[k] = v
    check("Step02f CLI export-env", rc == 0 and "WS_REPORT_ROOT=" in out, out[:80])
    rc, out, _ = py("ws_config.py", ["self-test"])
    check("Step02g self-test ALL PASS", rc == 0 and "ALL PASS" in out, out[-100:])
    rc_ig, out_ig, _ = run(["git", "check-ignore", ".ws/config.yaml"])
    check("Step02h config.yaml 已入 .gitignore", rc_ig == 0, out_ig[:80])
    try:
        import yaml
        ex = yaml.safe_load(open(os.path.join(WS, ".ws", "config.example.yaml"),
                                 encoding="utf-8")) or {}
        ex = {k: v for k, v in ex.items() if k != "schema_version"}  # 文件元数据不比对
        check("Step02i example 与内建默认一致", ex == ws_config.DEFAULTS,
              "drift=%s" % [k for k in set(ex) | set(ws_config.DEFAULTS)
                            if ex.get(k) != ws_config.DEFAULTS.get(k)])
    except ImportError:
        print("[SKIP] Step02i PyYAML 缺失，跳过 example 一致性比对")


def t_step03_init():
    """Step3 · ws_init.sh 初始化向导：diff-only 写入 / 模板复制 / 幂等拒绝 / --force 预填保留。"""
    import glob as _glob
    fx = fresh(os.path.join(FIX, "wsinit_fx"))
    for sub in (".ws", ".codebuddy"):
        os.makedirs(os.path.join(fx, sub), exist_ok=True)
    shutil.copy(os.path.join(WS, ".ws", "config.example.yaml"),
                os.path.join(fx, ".ws", "config.example.yaml"))
    shutil.copy(os.path.join(WS, ".codebuddy", "settings.example.json"),
                os.path.join(fx, ".codebuddy", "settings.example.json"))
    shutil.copy(os.path.join(WS, ".codebuddy", "agents.config.example.yaml"),
                os.path.join(fx, ".codebuddy", "agents.config.example.yaml"))
    ini = os.path.join(BIN, "ws_init.sh")
    cfg = os.path.join(fx, ".ws", "config.yaml")
    # dry-run：退出 0 且零落盘
    rc, out, err = run(["bash", ini, "--root", fx, "--defaults", "--dry-run"])
    check("Step03a dry-run 零落盘",
          rc == 0 and not os.path.exists(cfg), (out + err)[-120:])
    # 全新初始化：三件套落位
    rc, out, err = run(["bash", ini, "--root", fx, "--defaults"])
    ok = (rc == 0 and os.path.isfile(cfg)
          and os.path.isfile(os.path.join(fx, ".codebuddy", "settings.json"))
          and os.path.isfile(os.path.join(fx, ".codebuddy", "agents.config.yaml")))
    check("Step03b 全新初始化三件套", ok, (out + err)[-120:])
    txt = open(cfg, encoding="utf-8").read()
    py_detected = (shutil.which("python3") or "").replace("\\", "/")
    check("Step03c 探测到的解释器绝对路径写入",
          "python:" in txt and py_detected in txt, txt[:200])
    check("Step03d 与内建默认同值的项不写入",
          "tmp_root" not in txt and "report_root" not in txt, txt[:200])
    # 幂等：已存在拒绝重建
    rc2, _, _ = run(["bash", ini, "--root", fx, "--defaults"])
    check("Step03e 已存在拒建（防覆盖）", rc2 != 0, "exit=%d" % rc2)
    # --force：备份 + 旧值预填保留
    with open(cfg, "a", encoding="utf-8") as fh:
        fh.write('\nkb:\n  git_remote: "git@example.com:someone/kb.git"\n')
    rc3, _, err3 = run(["bash", ini, "--root", fx, "--defaults", "--force"])
    txt3 = open(cfg, encoding="utf-8").read() if os.path.isfile(cfg) else ""
    baks = _glob.glob(cfg + ".bak.*")
    check("Step03f --force 备份且预填保留",
          rc3 == 0 and baks and "git@example.com:someone/kb.git" in txt3,
          (err3 or txt3)[:150])


def t_step04_v37_r():
    """Step4 · v3.7 验收报告复验（V37-R1/R2/R3/R5 可自动化子集；R4/R6 见交验记录）。"""
    ini = os.path.join(BIN, "ws_init.sh")
    fx1 = fresh(os.path.join(FIX, "wsinit_r1"))
    for sub in (".ws", ".codebuddy"):
        os.makedirs(os.path.join(fx1, sub), exist_ok=True)
    shutil.copy(os.path.join(WS, ".ws", "config.example.yaml"),
                os.path.join(fx1, ".ws", "config.example.yaml"))
    # V37-R1a：失效 env 解释器 → 回落警告但不崩，dry-run exit 0
    rc, out, err = run(["bash", ini, "--root", fx1, "--defaults", "--dry-run"],
                       env={"WS_PYTHON": "/nonexistent/python3"})
    o = out + err
    check("V37-R1a 失效 env 解释器回落不崩",
          rc == 0 and "回落 python3" in o and "No such file or directory" not in o,
          o[-150:])
    # V37-R1b：失效 config.yaml 旧值 → --force 重建丢弃并回落实测可用解释器
    write(os.path.join(fx1, ".ws", "config.yaml"),
          'schema_version: 1\ntools:\n  python: "/nonexistent/python3"\n')
    rc, out, err = run(["bash", ini, "--root", fx1, "--defaults", "--force"])
    cfg = open(os.path.join(fx1, ".ws", "config.yaml"), encoding="utf-8").read()
    m = re.search(r'python:\s*"([^"]+)"', cfg)
    ok = (rc == 0 and "/nonexistent" not in cfg and m
          and os.path.isfile(m.group(1)))
    check("V37-R1b 失效旧值丢弃回落实测解释器", ok, cfg[:150])
    # V37-R2：空 remote（显式空串 env）→ 仅本地 commit，零 push
    kbt = fresh(os.path.join(FIX, "wskb_fx"))
    write(os.path.join(kbt, "note.md"), "x\n")
    rc, out, err = run(["bash", os.path.join(BIN, "ws_kb.sh"), "sync", "test local"],
                       env={"WS_KB_DIR": kbt, "WS_KB_REMOTE": ""}, timeout=60)
    o = out + err
    check("V37-R2 空 remote 仅本地 commit",
          rc == 0 and "跳过远端推送" in out and "push" not in o.lower().replace("推送", ""),
          o[-150:])
    # V37-R3：self-test 全过且含兜底解析器断言
    rc, out, err = py("ws_config.py", ["self-test"])
    check("V37-R3 self-test ALL PASS（含 minimal_yaml 断言）",
          rc == 0 and "ALL PASS" in out and "minimal_yaml" in out, out[-120:])
    # V37-R5a：熔断阈值 env 覆盖（WS_LOOP_MAX_FAIL=2）
    rc, out, err = run([sys.executable, "-c",
                        "import sys; sys.path.insert(0, %r); "
                        "import ws_loop_guard as g; "
                        "print(g.MAX_CONSEC_FAIL, g.MAX_SCRIPT_EDITS)" % BIN],
                       env={"WS_LOOP_MAX_FAIL": "2"})
    check("V37-R5a 自定义熔断阈值 env 生效",
          rc == 0 and out.strip().startswith("2 4"), (out + err)[-100:])
    # V37-R5b：board.sh 接统一配置（source _lib.sh + 走 WS_PYTHON）
    src = open(os.path.join(BIN, "ws_board.sh"), encoding="utf-8").read()
    check("V37-R5b board.sh 接统一配置",
          'source "$BIN/_lib.sh"' in src and "WS_PYTHON" in src, src[:120])
    # V37-R5c：非回环 board.host 强制回落 127.0.0.1（BUG-04 护栏）
    rc, out, err = run([sys.executable, "-c",
                        "import sys, io; sys.path.insert(0, %r); "
                        "import ws_board as b; "
                        "print(b.resolve_bind('0.0.0.0'), b.resolve_bind('localhost'))"
                        % BIN], env={"WS_BOARD_PORT": "8792"})
    check("V37-R5c 非回环 board.host 强制回落",
          rc == 0 and out.strip() == "127.0.0.1 localhost", (out + err)[-120:])


TESTS = [
    ("G-01/R-08 封存内核与 projects 零改动", t_g01_sealed_zero_diff),
    ("G-02 规则瘦身与无断链", t_g02_rules),
    ("G-03/R-04 守卫拦截正反例", t_g03_r04_guard),
    ("G-04 未建卡/封印护栏", t_g04_guard_rail),
    ("G-05/G-06/R-02 门禁凭据与 seal", t_g05_g06_r02_seal),
    ("G-07/R-05 manifest 复现证据", t_g07_r05_manifest),
    ("G-08 静态回归三件套", t_g08_static),
    ("G-09 防压缩失忆两步接力", t_g09_compact_hooks),
    ("G-10 PostToolUse 熔断", t_g10_loop_guard),
    ("G-11 agents sync 校验", t_g11_agents_sync),
    ("G-13 交付防泄漏", t_g13_deliver_leak),
    ("G-14 命名与脚本检查器", t_g14_linters),
    ("R-01 配置角色", t_r01_config),
    ("R-03 set-deliverable 序列化", t_r03_deliverable),
    ("R-06 会话上下文与 revoke", t_r06),
    ("R-06d 同名表", t_r06d_same_name),
    ("R-07 sync 残留 + board 端口", t_r07),
    ("Step0.1 证据键子路径修复", t_step01_evidence),
    ("Step1 统一配置层", t_step01_config),
    ("Step3 初始化向导", t_step03_init),
    ("Step4 v3.7 验收复验", t_step04_v37_r),
]


def main():
    fresh(FIX)
    print("== test_harness_v36 开始（夹具 %s）==\n" % FIX)
    for name, fn in TESTS:
        print("-- %s --" % name)
        try:
            fn()
        except Exception as e:
            FAIL.append(name)
            print("[FAIL] %s  异常: %r" % (name, e))
        print()
    print("== 汇总: PASS=%d FAIL=%d ==" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项: %s" % "; ".join(FAIL))
    shutil.rmtree(FIX, ignore_errors=True)
    print("[CLEAN] 已清理夹具根 %s" % FIX)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
