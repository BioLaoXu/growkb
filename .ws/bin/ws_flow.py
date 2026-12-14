#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_flow.py — L2 bioinfo 确定性编排状态机（蓝图 Part II / FIX-P0-05 + FIX-P1-06 SYS-G13）。

子命令（doc 2.2 权威契约）：
  init        --task-dir <d> [--flow bio_pipeline|engineering_lite] [--reset]
  next        --task-dir <d>            输出确定性派发指令 JSON（read-only）
  advance     --task-dir <d> [--out <path>] [--outcome <key>]   校验产物并推进状态
  approve-outline --task-dir <d> --by <user_chat|user_tty|board> [--note "..."]
                                          SYS-G13 双轨大纲批准门禁
  checkpoint  --task-dir <d> --step <name> --status <ok|failed> [--artifacts a,b] [--note "..."]
  check-health --task-dir <d>           读 results/data_health.json 判 ok/anomaly
  status      --task-dir <d>            打印当前阶段/链路/轮次/断点

状态表：.ws/flow/{bio_pipeline,engineering_lite}.yaml；产物 Schema：.ws/schemas/*.schema.json。
零外部依赖 JSON Schema 校验器（required/type/enum/const/items/minItems/maxItems/
properties/allOf/if/then/not）。退出码 0=成功，1=拒绝推进（附原因）。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FLOW_DIR = os.path.join(WS_ROOT, ".ws", "flow")
SCHEMA_DIR = os.path.join(WS_ROOT, ".ws", "schemas")

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_config as _wscfg
except Exception:
    _wscfg = None

SESSION_ENV_VARS = ["CODEBUDDY_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID"]


def _fail(data):
    print(json.dumps(data, ensure_ascii=False))
    sys.exit(1)


def _ok(data):
    print(json.dumps(data, ensure_ascii=False))
    sys.exit(0)


def _state_dir(task_dir):
    return os.path.join(task_dir, ".ws_state")


def _flow_p(task_dir):
    return os.path.join(_state_dir(task_dir), "flow.json")


def _audit_p(task_dir):
    return os.path.join(_state_dir(task_dir), "flow_audit.jsonl")


def _checkpoint_p(task_dir):
    return os.path.join(_state_dir(task_dir), "checkpoint.json")


def _critic_p(task_dir):
    return os.path.join(_state_dir(task_dir), "report_critic_rounds.json")


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_yaml(path):
    try:
        import yaml
    except ImportError:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except Exception:
        return None


def _append_audit(task_dir, entry):
    entry = dict(entry)
    entry["at"] = _now()
    os.makedirs(_state_dir(task_dir), exist_ok=True)  # 未 init 的任务也能留痕
    with open(_audit_p(task_dir), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _load_flow_state(task_dir):
    p = _flow_p(task_dir)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception as e:
        _fail({"ok": False, "error": "flow.json 解析失败: %s" % e})


def _save_flow_state(task_dir, fs):
    tmp = _flow_p(task_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(fs, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _flow_p(task_dir))


def _flow_table(flow_name):
    p = os.path.join(FLOW_DIR, "%s.yaml" % flow_name)
    if not os.path.isfile(p):
        _fail({"ok": False, "error": "状态表不存在: %s" % p})
    t = _load_yaml(p)
    if not isinstance(t, dict) or not isinstance(t.get("states"), dict):
        _fail({"ok": False, "error": "状态表格式非法: %s" % p})
    return t


def _task_rel(task_dir):
    try:
        return os.path.relpath(task_dir, WS_ROOT)
    except ValueError:
        return task_dir


def _contract(task_dir):
    p = os.path.join(task_dir, "contract.yaml")
    if os.path.isfile(p):
        return _load_yaml(p) or {}
    return {}


# ---------------- 零依赖 JSON Schema 校验器 ----------------

def _type_ok(inst, t):
    m = {"object": dict, "array": list, "string": str,
         "boolean": bool, "null": type(None)}
    if t == "number":
        return isinstance(inst, (int, float)) and not isinstance(inst, bool)
    if t == "integer":
        return isinstance(inst, int) and not isinstance(inst, bool)
    if isinstance(t, list):
        return any(_type_ok(inst, x) for x in t)
    return isinstance(inst, m[t]) if t in m else True


def _validate(inst, schema, path="$", errors=None):
    """返回错误列表；支持 required/type/enum/const/items/minItems/maxItems/
    properties/allOf/if/then/not（零外部依赖）。"""
    if errors is None:
        errors = []
    if not isinstance(schema, dict):
        return errors
    if "const" in schema and inst != schema["const"]:
        errors.append("%s: 应为 const %r，实为 %r" % (path, schema["const"], inst))
    if "enum" in schema and inst not in schema["enum"]:
        errors.append("%s: %r 不在枚举 %s" % (path, inst, schema["enum"]))
    if "type" in schema and not _type_ok(inst, schema["type"]):
        errors.append("%s: 类型应为 %s，实为 %s"
                      % (path, schema["type"], type(inst).__name__))
    if isinstance(inst, dict):
        for k in schema.get("required", []):
            if k not in inst:
                errors.append("%s: 缺必填键 %s" % (path, k))
        props = schema.get("properties", {})
        for k, sub in props.items():
            if k in inst:
                _validate(inst[k], sub, "%s.%s" % (path, k), errors)
    if isinstance(inst, list) and "items" in schema:
        for i, item in enumerate(inst):
            _validate(item, schema["items"], "%s[%d]" % (path, i), errors)
    if "minItems" in schema and isinstance(inst, list) and len(inst) < schema["minItems"]:
        errors.append("%s: 元素数 %d < minItems %d"
                      % (path, len(inst), schema["minItems"]))
    if "maxItems" in schema and isinstance(inst, list) and len(inst) > schema["maxItems"]:
        errors.append("%s: 元素数 %d > maxItems %d"
                      % (path, len(inst), schema["maxItems"]))
    for sub in schema.get("allOf", []):
        _validate(inst, sub, path, errors)
    if "if" in schema:
        if_errors = []
        _validate(inst, schema["if"], path, if_errors)
        if not if_errors and "then" in schema:
            _validate(inst, schema["then"], path, errors)
        if if_errors and "else" in schema:
            _validate(inst, schema["else"], path, errors)
    if "not" in schema:
        not_errors = []
        _validate(inst, schema["not"], path, not_errors)
        if not not_errors:
            errors.append("%s: 命中禁止 schema（not）" % path)
    return errors


def validate_output(out_path, schema_path):
    """加载 out JSON 并按 Schema 校验。返回 (data, errors)。"""
    if not os.path.isfile(out_path):
        return None, ["输出文件不存在: %s" % out_path]
    try:
        with open(out_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as e:
        return None, ["输出 JSON 解析失败: %s" % e]
    if not schema_path or not os.path.isfile(schema_path):
        return data, []  # 无 Schema 态不阻断
    try:
        with open(schema_path, encoding="utf-8") as fh:
            schema = json.load(fh)
    except Exception as e:
        return data, ["Schema 解析失败 %s: %s" % (schema_path, e)]
    return data, _validate(data, schema)


# ---------------- 熔断联动：critic 断路器 ----------------

def _critic_load(task_dir):
    p = _critic_p(task_dir)
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return {"round": 0, "max_rounds": 2, "circuit_open": False, "history": []}


def _critic_save(task_dir, cr):
    tmp = _critic_p(task_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cr, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _critic_p(task_dir))


def _circuit_guard(task_dir, fs):
    cr = _critic_load(task_dir)
    if cr.get("circuit_open") and fs.get("state") != "await_user_decision":
        _fail({"ok": False,
               "error": ("SYS-G13 断路器已打开（critic_b 第 %d 轮仍未 approved）——"
                         "交付流程已停止，转人工定夺；处置后请人工修订 flow.json"
                         % cr.get("round", 0)),
               "circuit_open": True, "critic_rounds": cr})


# ---------------- 子命令 ----------------

def cmd_init(args):
    task_dir = os.path.abspath(args.task_dir)
    os.makedirs(_state_dir(task_dir), exist_ok=True)
    fs = _load_flow_state(task_dir)
    if fs is not None and not args.reset:
        _ok({"ok": True, "skipped": True, "state": fs.get("state"),
             "note": "flow.json 已存在（幂等不覆写；--reset 强制重建）"})
    flow_name = args.flow
    table = _flow_table(flow_name)
    fs = {"flow": flow_name, "state": "init",
          "round_counts": {}, "history": []}
    _save_flow_state(task_dir, fs)
    cp = {"step": "init", "status": "ok", "updated_at": _now(),
          "artifacts_sha256": {}, "next_state": table["states"]["init"].get("next")}
    with open(_checkpoint_p(task_dir), "w", encoding="utf-8") as fh:
        json.dump(cp, fh, ensure_ascii=False, indent=1)
    _append_audit(task_dir, {"event": "init", "flow": flow_name})
    _ok({"ok": True, "flow": flow_name, "state": "init",
         "next": cp["next_state"]})


def cmd_next(args):
    task_dir = os.path.abspath(args.task_dir)
    fs = _load_flow_state(task_dir)
    if fs is None:
        _fail({"ok": False, "error": "flow.json 不存在——先 ws_flow.py init"})
    _circuit_guard(task_dir, fs)
    table = _flow_table(fs["flow"])
    state = fs["state"]
    sdef = table["states"].get(state)
    if sdef is None:
        _fail({"ok": False, "error": "状态 %s 不在状态表" % state})
    contract = _contract(task_dir)
    strict = bool(contract.get("strict_outline_approval"))
    task_rel = _task_rel(task_dir)
    stype = sdef.get("type")
    ins = {
        "state": state, "flow": fs["flow"], "strict_outline_approval": strict,
        "round": fs.get("round_counts", {}).get(state, 0) + 1,
        "brief_header": "TASK_DIR=%s MODE=%s ROUND=%d"
                        % (task_rel, sdef.get("mode") or sdef.get("agent") or stype,
                           fs.get("round_counts", {}).get(state, 0) + 1),
    }
    if stype == "agent":
        ins.update({
            "action": "delegate", "agent": sdef.get("agent"),
            "mode": sdef.get("mode"),
            "pre_hook": (sdef.get("pre_hook") or "").replace("{task_dir}", task_dir) or None,
            "expected_output_path": sdef.get("output"),
            "schema_path": sdef.get("schema"),
            "human_action": None,
        })
    elif stype == "script":
        ins.update({
            "action": "run_script",
            "cmd": (sdef.get("cmd") or "").replace(
                "{task_dir}", task_dir).replace("{task_rel}", task_rel),
            "on": sdef.get("on"),
            "human_action": None,
        })
    elif stype == "human_or_preapprove":
        # PA-GAP-01：先只读探测双轨授权（对齐 outline_gate 先探测后放行范式）；
        # write_receipt=False——探测绝不落凭据、绝不记 usage
        try:
            import ws_gate
        except Exception as _e:
            ins.update({"action": "ask_user", "check": sdef.get("check"),
                        "human_action": "ws_gate 导入失败（授权门禁不可 fail-open）：%s" % _e})
        else:
            ok_a, msg_a, info_a = ws_gate.check_contract_approval(
                task_dir, write_receipt=False)
            if ok_a:
                ins.update({
                    "action": "run_script",
                    "cmd": "python3 .ws/bin/ws_flow.py advance --task-dir %s" % task_dir,
                    "human_action": None,
                    "approval_mode": info_a.get("mode"),
                    "note": "契约已批准或命中预授权台账——advance 自动落盘凭据并推入 execute_stats",
                })
            else:
                ins.update({
                    "action": "ask_user",
                    "check": sdef.get("check"),
                    "human_action": ("等待用户批准契约（终端执行 ws_gate.py approve --task-dir %s）；"
                                     "当前未放行：%s" % (task_dir, msg_a)),
                })
    elif stype == "human":
        ins.update({
            "action": "ask_user",
            "check": sdef.get("check"),
            "human_action": "等待用户决策（展示证据与候选方案，严禁私自代签）",
        })
    elif stype == "outline_gate":
        outline_p = os.path.join(task_dir, "delivery_outline.yaml")
        ol = _load_yaml(outline_p) if os.path.isfile(outline_p) else None
        approved = isinstance(ol, dict) and ol.get("approved") is True
        if approved:
            ins.update({"action": "run_script",
                        "cmd": "python3 .ws/bin/ws_flow.py advance --task-dir %s"
                               % task_dir,
                        "human_action": None,
                        "note": "大纲已批准——advance 推入 report_draft"})
        elif strict:
            ins.update({"action": "wait_tty", "human_action":
                        ("strict_outline_approval=true：须交互式非 Agent 终端执行 "
                         "ws_flow.py approve-outline --by user_tty，或看板 --by board"
                         )})
        else:
            ins.update({"action": "ask_user", "human_action":
                        ("Option B（默认）：主控对话确认后执行 "
                         "ws_flow.py approve-outline --task-dir <d> --by user_chat")})
    else:
        if sdef.get("next"):
            ins.update({"action": "run_script",
                        "cmd": "python3 .ws/bin/ws_flow.py advance --task-dir %s"
                               % task_dir,
                        "human_action": None,
                        "note": "自动推进态（state=%s → %s）"
                                % (state, sdef["next"])})
        else:
            ins.update({"action": "done", "human_action": None})
    ins["ok"] = True
    print(json.dumps(ins, ensure_ascii=False, indent=1))
    sys.exit(0)


def _derive_outcome(sdef, data, explicit):
    if explicit:
        return explicit, None
    on = sdef.get("on") or {}
    if not isinstance(data, dict):
        return None, "输出非 JSON 对象"
    if sdef.get("mode") == "B" and sdef.get("agent") == "bio-reviewer":
        return ("approved" if data.get("approved") is True else "revise"), None
    if "verdict" in data and str(data["verdict"]) in on:
        return str(data["verdict"]), None
    st = data.get("status")
    if isinstance(st, str) and st in on:
        return st, None
    if not on and sdef.get("next"):
        return None, None  # 无分支表、有固定 next 的 agent 态：校验通过即推进
    return None, ("无法从输出推导 outcome（on=%s）——请用 --outcome 显式指定"
                  % sorted(on))


def cmd_advance(args):
    task_dir = os.path.abspath(args.task_dir)
    approval_info = None  # PA-GAP-01：human_or_preapprove 授权留痕（mode/entry_id）
    fs = _load_flow_state(task_dir)
    if fs is None:
        _fail({"ok": False, "error": "flow.json 不存在——先 ws_flow.py init"})
    _circuit_guard(task_dir, fs)
    table = _flow_table(fs["flow"])
    state = fs["state"]
    sdef = table["states"].get(state)
    if sdef is None:
        _fail({"ok": False, "error": "状态 %s 不在状态表" % state})
    stype = sdef.get("type")

    outcome = None
    data = None
    reported_outcome = None
    if stype == "agent":
        out_path = args.out or sdef.get("output")
        if not out_path:
            _fail({"ok": False, "error": "状态缺 output 配置"})
        out_abs = out_path if os.path.isabs(out_path) else os.path.join(task_dir, out_path)
        data, errs = validate_output(out_abs, sdef.get("schema"))
        if errs:
            _fail({"ok": False, "error": "Schema 校验失败（拒绝推进）: %s"
                   % "; ".join(errs[:6]), "errors": errs})
        outcome, err = _derive_outcome(sdef, data, args.outcome)
        if err:
            _fail({"ok": False, "error": err})
    elif stype == "script":
        on = sdef.get("on") or {}
        reported_outcome = args.outcome or None
        if reported_outcome and reported_outcome in on:
            outcome = reported_outcome
        elif sdef.get("next"):
            outcome = None  # 固定 next 的 script 态：显式 outcome 仅作汇报留痕
        else:
            _fail({"ok": False, "error": "script 态 advance 须 --outcome ∈ %s"
                   % sorted(on)})
    elif stype == "human_or_preapprove":
        # PA-GAP-01/02：双轨授权统一校验（懒导入防模块级副作用；分支 A 强制哈希核验
        # 封死伪 {} 凭据；分支 B 预授权此刻签发 .contract_preapproved.json
        # → 立即触发 ws_meta_guard 执行期契约冻结）
        try:
            import ws_gate
        except Exception as _e:
            _fail({"ok": False, "error": "ws_gate 导入失败（授权门禁不可 fail-open）：%s" % _e})
        ok_a, msg_a, approval_info = ws_gate.check_contract_approval(
            task_dir, write_receipt=True)
        if not ok_a:
            _fail({"ok": False, "error": "契约授权未通过：%s" % msg_a})
        outcome = None
    elif stype == "human":
        _fail({"ok": False, "error": "状态 %s 为人工决策态——按 next 返回的 "
               "human_action 展示证据与候选方案，处置后人工修订 flow.json（禁私自代签）"
               % state})
    elif stype == "outline_gate":
        outline_p = os.path.join(task_dir, "delivery_outline.yaml")
        ol = _load_yaml(outline_p) if os.path.isfile(outline_p) else None
        if not (isinstance(ol, dict) and ol.get("approved") is True):
            _fail({"ok": False, "error": "delivery_outline.yaml 尚未批准"
                   "（approved: true 缺失）——先 approve-outline"})
        outcome = None
    elif stype == "done":
        _ok({"ok": True, "state": "done", "note": "流程已结束"})

    on = sdef.get("on") or {}
    if outcome is not None:
        if outcome not in on:
            _fail({"ok": False, "error": "outcome %r 不在状态转移表 on=%s"
                   % (outcome, sorted(on))})
        nxt = on[outcome]
    else:
        nxt = sdef.get("next")
    if not nxt:
        _fail({"ok": False, "error": "状态 %s 无可用转移（outcome=%r）" % (state, outcome)})

    # 轮次记账 + 超限路由
    round_counts = fs.setdefault("round_counts", {})
    round_counts[state] = round_counts.get(state, 0) + 1
    cur_round = round_counts[state]
    routed = None
    mrk = sdef.get("max_rounds_key")
    if mrk:
        max_r = table.get(mrk, 1)
        if cur_round > max_r:
            routed = sdef.get("on_max_rounds")
            if routed:
                nxt = routed

    # SYS-G13 critic 断路器：critic_b 第 2 轮仍未 approved → circuit_open
    critic_event = None
    if state == "critic_b":
        cr = _critic_load(task_dir)
        cr["max_rounds"] = int(table.get("max_critic_rounds", 2))
        cr["round"] = cur_round
        approved_now = (outcome == "approved")
        cr["history"].append({"at": _now(), "round": cur_round,
                              "approved": approved_now,
                              "verdict_sha256": (
                                  _sha256_file(args.out or sdef.get("output"))
                                  if os.path.isfile(args.out or sdef.get("output") or "")
                                  else None)})
        if not approved_now and cur_round >= cr["max_rounds"]:
            cr["circuit_open"] = True
            nxt = sdef.get("on_max_rounds") or "await_user_decision"
            routed = "circuit_open"
        _critic_save(task_dir, cr)
        critic_event = {"round": cr["round"], "circuit_open": cr["circuit_open"]}

    fs["history"].append({"at": _now(), "from": state, "outcome": outcome,
                          "to": nxt, "round": cur_round})
    if stype == "human_or_preapprove" and approval_info is not None:
        fs["history"][-1].update({"approval_mode": approval_info.get("mode"),
                                  "entry_id": approval_info.get("entry_id")})
        _append_audit(task_dir, {"event": "contract-approval",
                                 "mode": approval_info.get("mode"),
                                 "entry_id": approval_info.get("entry_id"),
                                 "to_state": nxt})
    fs["state"] = nxt
    _save_flow_state(task_dir, fs)

    out_rel = sdef.get("output")
    artifacts = {}
    if out_rel:
        ap = out_rel if os.path.isabs(out_rel) else os.path.join(task_dir, out_rel)
        if os.path.isfile(ap):
            artifacts[out_rel] = _sha256_file(ap)
    cp = {"step": nxt, "status": "ok", "updated_at": _now(),
          "artifacts_sha256": artifacts, "next_state": nxt,
          "last_transition": {"from": state, "outcome": outcome}}
    tmp = _checkpoint_p(task_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cp, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _checkpoint_p(task_dir))
    _append_audit(task_dir, {"event": "advance", "from": state,
                             "outcome": outcome, "reported_outcome": reported_outcome,
                             "to": nxt, "round": cur_round, "routed": routed})
    _ok({"ok": True, "from": state, "outcome": outcome, "to": nxt,
         "round": cur_round, "routed": routed, "critic": critic_event})


def _is_agent_process():
    for env in SESSION_ENV_VARS:
        if os.environ.get(env):
            return True
    return not sys.stdin.isatty()


def cmd_approve_outline(args):
    task_dir = os.path.abspath(args.task_dir)
    outline_p = os.path.join(task_dir, "delivery_outline.yaml")
    if not os.path.isfile(outline_p):
        _fail({"ok": False, "error": "delivery_outline.yaml 不存在（bio-reporter 先出大纲）"})
    contract = _contract(task_dir)
    strict = bool(contract.get("strict_outline_approval"))
    by = args.by
    if strict and by == "user_chat":
        _fail({"ok": False, "error": "strict_outline_approval=true 禁止 --by user_chat——"
               "须 Option A：交互式非 Agent 终端 --by user_tty，或看板 --by board"})
    if by == "user_tty" and _is_agent_process():
        _fail({"ok": False, "error": "--by user_tty 须由用户在交互式终端执行"
               "（检测到 Agent 派生进程/非 TTY）"})
    if by not in ("user_chat", "user_tty", "board"):
        _fail({"ok": False, "error": "--by 须为 user_chat|user_tty|board"})

    ol_raw = _load_yaml(outline_p)
    if not isinstance(ol_raw, dict):
        _fail({"ok": False, "error": "delivery_outline.yaml 解析失败或非映射"})
    if ol_raw.get("approved") is True:
        _ok({"ok": True, "already_approved": True})
    with open(outline_p, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    if any(ln.strip().startswith("approved:") for ln in lines):
        lines = ["approved: true" if ln.strip().startswith("approved:") else ln
                 for ln in lines]
    else:
        lines.insert(0, "approved: true")
    tmp = outline_p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, outline_p)

    outline_sha = _sha256_file(outline_p)
    _append_audit(task_dir, {"event": "approve-outline", "by": by,
                             "note": args.note or "",
                             "outline_sha256": outline_sha})
    fs = _load_flow_state(task_dir)
    pushed = None
    if fs and fs.get("state") == "await_outline_approve":
        fs["state"] = "report_draft"
        fs.setdefault("history", []).append(
            {"at": _now(), "from": "await_outline_approve",
             "outcome": "approved_outline", "to": "report_draft", "round": 0})
        _save_flow_state(task_dir, fs)
        pushed = "report_draft"
    _ok({"ok": True, "approved_by": by, "outline_sha256": outline_sha,
         "flow_pushed_to": pushed, "strict": strict})


def cmd_checkpoint(args):
    task_dir = os.path.abspath(args.task_dir)
    cp = {"step": args.step, "status": args.status, "updated_at": _now(),
          "artifacts_sha256": {}, "note": args.note or ""}
    for a in (args.artifacts or "").split(","):
        a = a.strip()
        if not a:
            continue
        ap = a if os.path.isabs(a) else os.path.join(task_dir, a)
        if os.path.isfile(ap):
            cp["artifacts_sha256"][a] = _sha256_file(ap)
        else:
            cp["artifacts_sha256"][a] = None
    if os.path.isfile(_checkpoint_p(task_dir)):
        try:
            with open(_checkpoint_p(task_dir), encoding="utf-8") as fh:
                prev = json.load(fh)
            cp.setdefault("artifacts_sha256", {}).update(
                {k: v for k, v in prev.get("artifacts_sha256", {}).items()
                 if k not in cp["artifacts_sha256"]})
        except Exception:
            pass
    tmp = _checkpoint_p(task_dir) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cp, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _checkpoint_p(task_dir))
    _append_audit(task_dir, {"event": "checkpoint", "step": args.step,
                             "status": args.status})
    _ok({"ok": True, "checkpoint": cp})


def cmd_check_health(args):
    task_dir = os.path.abspath(args.task_dir)
    p = os.path.join(task_dir, "results", "data_health.json")
    if not os.path.isfile(p):
        _fail({"ok": False, "outcome": "missing",
               "error": "results/data_health.json 不存在（统计步必须产出）"})
    try:
        with open(p, encoding="utf-8") as fh:
            dh = json.load(fh)
    except Exception as e:
        _fail({"ok": False, "outcome": "unparsable", "error": str(e)})
    anomaly = bool(dh.get("anomaly"))
    severe = [k for k, v in dh.items()
              if isinstance(v, str) and v.strip().lower() in ("fatal", "severe")]
    if anomaly or severe:
        _ok({"ok": False, "outcome": "anomaly", "anomaly": anomaly,
             "severe_flags": severe})
    missing = []
    joined = json.dumps(dh, ensure_ascii=False).lower()
    if not re.search(r"(keep|retention|intersect|保留率)", joined):
        missing.append("交集保留率")
    if not re.search(r"(coverage|覆盖|n_samples|样本覆盖)", joined):
        missing.append("样本覆盖")
    _ok({"ok": not missing, "outcome": "ok" if not missing else "incomplete",
         "missing_dimensions": missing, "anomaly": anomaly})


def cmd_status(args):
    task_dir = os.path.abspath(args.task_dir)
    fs = _load_flow_state(task_dir)
    if fs is None:
        _fail({"ok": False, "error": "flow.json 不存在"})
    cp = None
    if os.path.isfile(_checkpoint_p(task_dir)):
        with open(_checkpoint_p(task_dir), encoding="utf-8") as fh:
            cp = json.load(fh)
    critic = _critic_load(task_dir)
    _ok({"ok": True, "flow": fs.get("flow"), "state": fs.get("state"),
         "round_counts": fs.get("round_counts", {}),
         "history": fs.get("history", [])[-10:],
         "last_checkpoint": cp, "critic_rounds": critic})


def main():
    ap = argparse.ArgumentParser(description="Deterministic six-agent flow orchestrator")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init")
    p.add_argument("--task-dir", required=True)
    p.add_argument("--flow", default="bio_pipeline",
                   choices=["bio_pipeline", "engineering_lite"])
    p.add_argument("--reset", action="store_true")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("next")
    p.add_argument("--task-dir", required=True)
    p.set_defaults(fn=cmd_next)

    p = sub.add_parser("advance")
    p.add_argument("--task-dir", required=True)
    p.add_argument("--out", default="")
    p.add_argument("--outcome", default="")
    p.set_defaults(fn=cmd_advance)

    p = sub.add_parser("approve-outline")
    p.add_argument("--task-dir", required=True)
    p.add_argument("--by", required=True,
                   choices=["user_chat", "user_tty", "board"])
    p.add_argument("--note", default="")
    p.set_defaults(fn=cmd_approve_outline)

    p = sub.add_parser("checkpoint")
    p.add_argument("--task-dir", required=True)
    p.add_argument("--step", required=True)
    p.add_argument("--status", required=True, choices=["ok", "failed"])
    p.add_argument("--artifacts", default="")
    p.add_argument("--note", default="")
    p.set_defaults(fn=cmd_checkpoint)

    p = sub.add_parser("check-health")
    p.add_argument("--task-dir", required=True)
    p.set_defaults(fn=cmd_check_health)

    p = sub.add_parser("status")
    p.add_argument("--task-dir", required=True)
    p.set_defaults(fn=cmd_status)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
