#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_fuse.py — Fuse v3 统一熔断状态后端（§6.4 权威规格，卡 20261212_fuse-v3-st1）。

三类失控分治：
- Track 1 预算失控 → 单轮滑动预算（turn_calls），触及 turn_max 仅 Turn Pause 软暂停
  （不写 .executor_halted.json），用户下轮发言由 prompt_guard 调 on-user-prompt 自动恢复；
- Track 2 不收敛失控 → Level 1 警告（trip_count）+ Progress-Aware 衰减；连续未恢复
  trip_count>=2 升 Level 2 Hard Halt（reason_type=non_converging / pretool_wall）；
- Track 3 环境致命 → Fast-Fail 首次即 Hard Halt（reason_type=env_fatal）。

单一状态文件：$WS_TMP_ROOT/ws_fuse_<sid>.json + .lock（fcntl.flock 全程互斥）。
会话 id：宿主传入 > $CODEBUDDY_SESSION_ID > pid_<getppid()>（不再共用 anonymous）。
reason_type 枚举：budget_pause | pretool_wall | non_converging | env_fatal。

严格 fail-open：任何自身异常不阻塞工具返回。
CLI：turn-bump / block-bump / block-reset / hard-halt / progress / on-user-prompt /
     snapshot / migration-notice
"""
import datetime
import fcntl
import json
import os
import re
import sys

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_config as _cfg
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT") or _cfg.get("paths.tmp_root",
                                                            default="/data/tmp")
    TURN_WARN = int(_cfg.get("harness.turn_warn_tool_calls", default=30) or 30)
    TURN_MAX = int(_cfg.get("harness.turn_max_tool_calls", default=40) or 40)
    SESSION_WARN = int(_cfg.get("harness.session_warn_tool_calls", default=200) or 200)
    MAX_CONSEC_FAIL = int(_cfg.get("harness.loop_guard_max_failures", default=3) or 3)
    MAX_SCRIPT_EDITS = int(_cfg.get("harness.loop_guard_max_script_edits", default=4) or 4)
    MAX_CONSEC_BLOCKS = int(_cfg.get("harness.pretool_max_consecutive_blocks",
                                     default=3) or 3)
    _legacy = _cfg.get("harness.executor_max_tool_calls")
except Exception:                                    # noqa: BLE001 — fail-open 默认
    WS_TMP_ROOT = os.environ.get("WS_TMP_ROOT", "/data/tmp")
    TURN_WARN, TURN_MAX, SESSION_WARN = 30, 40, 200
    MAX_CONSEC_FAIL, MAX_SCRIPT_EDITS = 3, 4
    MAX_CONSEC_BLOCKS = 3
    _legacy = None

MAX_TRIP_FOR_HALT = 2
MAX_ERR_FP_REPEAT = 3

REASON_TYPES = ("budget_pause", "pretool_wall", "non_converging", "env_fatal")
FATAL_PATTERNS = (
    "no space left on device",
    "cannot allocate memory",
    "read-only file system",
    "out of memory",
    "input file missing",
    "no such file or directory: input",
)

TURN_PAUSE_MSG = ("⏸️ 本轮自治步数已达上限（%d 步），请向用户汇报当前已产出成果与下一步计划；"
                  "用户回复任意消息后本轮预算将自动恢复（无需终端 reset）。" % TURN_MAX)


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def safe_sid(raw):
    sid = re.sub(r"[^\w-]", "", str(raw or ""))[:80]
    return sid or ""


def session_id(obj=None):
    """宿主传入 > env CODEBUDDY_SESSION_ID > pid_<ppid()>（不再共用 anonymous）。"""
    obj = obj or {}
    sid = (obj.get("session_id") or obj.get("sessionId")
           or obj.get("conversation_id")
           or os.environ.get("CODEBUDDY_SESSION_ID") or "")
    sid = safe_sid(sid)
    if not sid:
        sid = "pid_%d" % os.getppid()
    return sid


def state_path(sid):
    return os.path.join(WS_TMP_ROOT, "ws_fuse_%s.json" % sid)


def _default_state(sid):
    return {"schema_version": 3, "session": sid,
            "turn_calls": 0, "session_calls": 0,
            "turn_paused": False, "turn_warned": False,
            "consec_fail": 0, "script_edits": {},
            "err_fp_repeat": 0, "last_err_fp": "",
            "consec_blocks": 0, "trip_count": 0,
            "hard_halted": False, "halt_reason": "", "reason_type": "",
            "last_task_dir": "", "updated_at": _now()}


class fuse_state(object):
    """flock 保护的读-改-写上下文管理器：with fuse_state(sid) as st: ..."""

    def __init__(self, sid, create=True):
        self.sid = sid
        self.path = state_path(sid)
        self.create = create
        self._lf = None
        self.state = None

    def __enter__(self):
        os.makedirs(WS_TMP_ROOT, exist_ok=True)
        self._lf = open(self.path + ".lock", "w")
        fcntl.flock(self._lf.fileno(), fcntl.LOCK_EX)
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        st = _default_state(self.sid)
        st.update({k: v for k, v in data.items() if k in st})
        st["session"] = self.sid
        if not self.create and not data:
            self.state = None
            self._lf.close()
            self._lf = None
            return None
        self.state = st
        return st

    def __exit__(self, *exc):
        try:
            if self.state is not None:
                self.state["updated_at"] = _now()
                with open(self.path, "w", encoding="utf-8") as fh:
                    json.dump(self.state, fh, ensure_ascii=False)
        finally:
            if self._lf:
                fcntl.flock(self._lf.fileno(), fcntl.LOCK_UN)
                self._lf.close()
        return False


def read_state(sid):
    """无锁快照读取（只读场景）。"""
    with fuse_state(sid, create=False) as st:
        return st


def infer_task_dir_ex(*texts):
    """从工具输入文本推断任务目录，返回 (task_dir, provenance)。
    provenance: "path"=文本显式路径命中（含 .meta.yaml 祖先上溯，最多 8 层）；
    "fallback"=R-17 兜底扫描（无路径命中时取最新 wip 任务）；""=两者皆无。
    R-17 事故单（2026-12-13 实录）：fallback 命中曾与显式路径同权——任何无路径
    命令（含 `echo hello`）都路由到最新 wip 任务，残留任务锁即全拦会话。
    拆分 provenance 供调用方降级处置（fallback 任务不写任务级硬锁）。"""
    cand = []
    for t in texts:
        if not t:
            continue
        cand.extend(re.findall(r"(?:/[\w.-]+){2,}", str(t)))
        cand.extend(re.findall(r"[\w.-]+/[\w.-]+(?:/[\w.-]+)*", str(t)))
    ws_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for p in cand:
        p = p.rstrip("/")
        probes = [p] if p.startswith("/") else [os.path.join(ws_root, p)]
        for base in probes:
            cur = base
            while cur and not os.path.exists(cur):
                parent = os.path.dirname(cur)
                if parent == cur:
                    cur = None
                    break
                cur = parent
            if not cur:
                continue
            cur = cur if os.path.isdir(cur) else os.path.dirname(cur)
            for _ in range(8):
                if os.path.isfile(os.path.join(cur, ".meta.yaml")):
                    return cur, "path"
                parent = os.path.dirname(cur)
                if parent == cur:
                    break
                cur = parent
    # R-17（EAL-FIX-12）：无路径命中时兜底扫描——取 CODEBUDDY_PROJECT_DIR/ws_root 下
    # 最新 wip 的 .meta.yaml 任务目录（优先含 contract.yaml），无路径 Bash 熔断可落证据
    fb = _fallback_scan_task_dir(ws_root)
    return fb, ("fallback" if fb else "")


def infer_task_dir(*texts):
    """兼容薄包装：只取任务目录（provenance 见 infer_task_dir_ex）。"""
    return infer_task_dir_ex(*texts)[0]


def _fallback_scan_task_dir(ws_root):
    """R-17：兜底扫描工作区最新 wip 任务目录；score=mtime，contract.yaml 加权优先。
    FUSE-FIX-03 子项：CODEBUDDY_PROJECT_DIR 存在且为目录时仅扫该根——生产环境两者
    同值行为不变；沙箱/夹具请求不再外溢扫描真实工作区（跨环境互染根因）。"""
    best_dir, best_score = "", 0.0
    env_root = os.environ.get("CODEBUDDY_PROJECT_DIR")
    if env_root and os.path.isdir(env_root):
        roots = [env_root]
    else:
        roots = [ws_root] if os.path.isdir(ws_root) else []
    skip_dirs = {".git", ".kb", ".ws", ".codebuddy", "node_modules", ".snakemake", ".trash"}
    for base in roots:
        for dirpath, dirnames, files in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            if ".meta.yaml" not in files:
                continue
            mp = os.path.join(dirpath, ".meta.yaml")
            try:
                with open(mp, encoding="utf-8", errors="ignore") as _fh:
                    blob = _fh.read()
            except Exception:
                continue
            if not re.search(r"^status:\s*wip\b", blob, re.M):
                continue
            try:
                score = os.path.getmtime(mp)
            except OSError:
                continue
            if "contract.yaml" in files:
                score += 1e6
            if score > best_score:
                best_dir, best_score = dirpath, score
    return best_dir


def _task_lock_path(task_dir):
    return os.path.join(task_dir, ".ws_state", ".executor_halted.json")


def write_task_lock(task_dir, sid, reason, reason_type):
    payload = {"halted": True, "reason": reason, "reason_type": reason_type,
               "ts": _now(), "session": sid}
    if not task_dir:
        return payload
    try:
        os.makedirs(os.path.join(task_dir, ".ws_state"), exist_ok=True)
        with open(_task_lock_path(task_dir), "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return payload


def append_event_idempotent(task_dir, event, detail):
    """loop_events.jsonl 幂等追加：末条事件同 event+reason_type+reason 时跳过（根治刷屏）；
    R-17：读判与追加全程 fcntl.flock 串行化，并发 PostToolUse 不丢事件不交错。"""
    if not task_dir:
        return
    try:
        st = os.path.join(task_dir, ".ws_state")
        os.makedirs(st, exist_ok=True)
        path = os.path.join(st, "loop_events.jsonl")
        with open(path + ".lock", "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                if os.path.isfile(path):
                    with open(path, "r", encoding="utf-8") as fh:
                        lines = [ln for ln in fh.read().splitlines() if ln.strip()]
                    if lines:
                        try:
                            last = json.loads(lines[-1])
                            d = last.get("detail") or {}
                            if (last.get("event") == event
                                    and d.get("reason_type") == detail.get("reason_type")
                                    and d.get("reason") == detail.get("reason")):
                                return
                        except Exception:
                            pass
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"ts": _now(), "event": event, "detail": detail},
                                        ensure_ascii=False) + "\n")
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass


def hard_halt(sid, task_dir, reason, reason_type):
    """Level 2：ws_fuse 状态 + 任务级锁 + 会话级兼容锁 + 幂等事件，四落盘。"""
    if reason_type not in REASON_TYPES:
        reason_type = "non_converging"
    with fuse_state(sid) as st:
        st["hard_halted"] = True
        st["halt_reason"] = reason
        st["reason_type"] = reason_type
        st["last_task_dir"] = task_dir or st.get("last_task_dir", "")
        # 兼容旧 PreToolUse _check_halt：会话级锁文件保留旧命名
        try:
            os.makedirs(WS_TMP_ROOT, exist_ok=True)
            payload = {"halted": True, "reason": reason, "reason_type": reason_type,
                       "ts": _now(), "session": sid}
            with open(os.path.join(WS_TMP_ROOT,
                                   "ws_executor_halted_%s.json" % sid), "w",
                      encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=1)
        except Exception:
            pass
    write_task_lock(task_dir, sid, reason, reason_type)
    append_event_idempotent(task_dir, "level2_halt",
                            {"session": sid, "reason": reason,
                             "reason_type": reason_type})


def hard_halt_smart(sid, task_dir, task_src, reason, reason_type):
    """R-17 provenance 处置：显式路径（task_src="path"）照旧任务级四落盘；
    fallback 推断的任务只落会话级锁 + loop_events 证据，不写任务级硬锁——
    根治「无路径命令被残留任务锁全拦会话」的自锁闭环。强度不减：会话级
    ws_executor_halted_<sid>.json 与 fuse hard_halted 状态照常生效。"""
    lock_dir = task_dir if task_src == "path" else ""
    hard_halt(sid, lock_dir, reason, reason_type)
    if task_dir and not lock_dir:
        append_event_idempotent(
            task_dir, "level2_halt",
            {"session": sid, "reason": reason, "reason_type": reason_type,
             "task_provenance": "fallback"})


def turn_bump(sid):
    """Track 1：单轮步数 +1（PreToolUse 写类调用）。返回 (action, hint)。
    action: "allow" | "warn" | "pause"；永不写硬锁。"""
    with fuse_state(sid) as st:
        st["turn_calls"] = int(st.get("turn_calls", 0)) + 1
        st["session_calls"] = int(st.get("session_calls", 0)) + 1
        hint = ""
        # 会话级软提醒：阈值首中 + 此后每 100 步（FUSE-T2：仅提醒，永不锁）
        if int(st["session_calls"]) >= SESSION_WARN and (
                int(st["session_calls"]) == SESSION_WARN
                or int(st["session_calls"]) % 100 == 0):
            hint = ("💬 会话累计 %d 步：建议 /compact 压缩上下文（仅提醒，永不锁）。"
                    % st["session_calls"])
        if st.get("turn_paused"):
            return "pause", TURN_PAUSE_MSG
        # 权威语义（§6.4 FUSE-T1）：前 TURN_MAX 步全部放行，拦第 TURN_MAX+1 次
        if int(st["turn_calls"]) > TURN_MAX:
            st["turn_paused"] = True
            return "pause", TURN_PAUSE_MSG
        if int(st["turn_calls"]) >= TURN_WARN and not st.get("turn_warned"):
            st["turn_warned"] = True
            return "warn", ("⏳ 本轮自治步数 %d/%d：接近单轮上限，请开始收束、"
                            "准备向用户汇报进展。" % (st["turn_calls"], TURN_MAX))
        return "allow", hint


def block_bump(sid, task_dir, task_src=""):
    """Track 2（PreToolUse 连撞）：consec_blocks+1；>=3 升 Level 2（pretool_wall）。
    返回 "allow" | "halt"。task_src 透传 hard_halt_smart（fallback 任务不写任务级锁）。
    注意：hard_halt 内部会再次打开 fuse 锁，必须在 with 块释放之后执行，
    否则同进程嵌套 flock 死锁（v3 修复：G-03c 连续第 3 次 block 挂死根因）。"""
    need_halt = False
    with fuse_state(sid) as st:
        st["consec_blocks"] = int(st.get("consec_blocks", 0)) + 1
        need_halt = int(st["consec_blocks"]) >= MAX_CONSEC_BLOCKS
    if need_halt:
        hard_halt_smart(sid, task_dir, task_src,
                        "pretool_consecutive_blocks>=%d" % MAX_CONSEC_BLOCKS,
                        "pretool_wall")
        return "halt"
    return "allow"


def block_reset(sid):
    with fuse_state(sid) as st:
        st["consec_blocks"] = 0


def progress(sid):
    """Progress-Aware 衰减：有效进展（真实成功/换轮）且未硬锁时清空不收敛计数。"""
    with fuse_state(sid) as st:
        if st.get("hard_halted"):
            return
        st["trip_count"] = 0
        st["consec_fail"] = 0
        st["err_fp_repeat"] = 0


def on_user_prompt(sid):
    """UserPromptSubmit：单轮预算归零 + 软暂停解除；未硬锁时跨轮 trip_count 衰减。"""
    with fuse_state(sid, create=False) as st:
        if st is None:
            return
        st["turn_calls"] = 0
        st["turn_paused"] = False
        st["turn_warned"] = False
        if not st.get("hard_halted"):
            st["trip_count"] = 0


def migration_notice():
    """旧配置迁移提示（executor_max_tool_calls 已不再是硬锁主键）。"""
    if _legacy is not None:
        return ("[ws_fuse] 迁移提示：harness.executor_max_tool_calls=%s 已不再是硬锁主键，"
                "单轮预算由 harness.turn_max_tool_calls=%s 接管；"
                "建议整理 config 并运行 ws_check.sh 确认。" % (_legacy, TURN_MAX))
    return ""


def _cli(argv):
    sub = argv[0] if argv else ""
    args = {}
    i = 1
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv):
            args[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            i += 1
    sid = safe_sid(args.get("session")) or session_id()
    if sub == "snapshot":
        print(json.dumps(read_state(sid) or {}, ensure_ascii=False))
        return 0
    if sub == "migration-notice":
        msg = migration_notice()
        if msg:
            sys.stderr.write(msg + "\n")
        return 0
    if sub == "on-user-prompt":
        on_user_prompt(sid)
        print(json.dumps({"ok": True}, ensure_ascii=False))
        return 0
    if sub == "turn-bump":
        action, hint = turn_bump(sid)
        print(json.dumps({"ok": True, "action": action, "hint": hint},
                         ensure_ascii=False))
        return 0
    if sub == "block-bump":
        action = block_bump(sid, args.get("task-dir", ""))
        print(json.dumps({"ok": True, "action": action}, ensure_ascii=False))
        return 0
    if sub == "block-reset":
        block_reset(sid)
        print(json.dumps({"ok": True}, ensure_ascii=False))
        return 0
    if sub == "progress":
        progress(sid)
        print(json.dumps({"ok": True}, ensure_ascii=False))
        return 0
    if sub == "hard-halt":
        hard_halt(sid, args.get("task-dir", ""), args.get("reason", ""),
                  args.get("reason-type", "non_converging"))
        print(json.dumps({"ok": True}, ensure_ascii=False))
        return 0
    sys.stderr.write("[ws_fuse] unknown subcommand: %s\n" % sub)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(_cli(sys.argv[1:]))
    except Exception as exc:                             # noqa: BLE001 — fail-open
        sys.stderr.write("[ws_fuse] fail-open: %s\n" % exc)
        print(json.dumps({"ok": False, "fail_open": True}, ensure_ascii=False))
        sys.exit(0)
