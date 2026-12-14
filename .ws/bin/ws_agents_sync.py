#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_agents_sync.py — v3.6 多智能体单一配置中心同步器（v3.7 增补 model 候选 List）。

读取 .codebuddy/agents.config.yaml 与 .ws/templates/agents/<role>.md.tmpl，
按 CodeBuddy 5.0 Subagents 规范渲染 .codebuddy/agents/<role>.md（frontmatter
由配置程序化生成，正文取模板——杜绝手工改 .md 造成的漂移）。

model 字段两种形态（向后兼容）：
- 单值字符串（"inherit"/"lite"/具体 ID）→ 行为与 v3.6 完全一致；
- 候选 List（从左到右为优先级）→ 渲染时只写"当前激活位"那个模型进 .md
  （宿主 model 字段是单值，无法自动回退），激活指针存
  .codebuddy/agents.model_state.json（本地态，不入库）。

用法：
    python3 .ws/bin/ws_agents_sync.py                          # 默认 --scope project 渲染
    python3 .ws/bin/ws_agents_sync.py --scope user             # 同步到 ~/.codebuddy/agents/
    python3 .ws/bin/ws_agents_sync.py --dry-run                # 只打印计划不落盘
    python3 .ws/bin/ws_agents_sync.py --check                  # 校验渲染一致性 + 候选/巡检状态
    python3 .ws/bin/ws_agents_sync.py --model-failed bio-planner
              # 该角色激活指针右移一位并重渲染（委派失败/额度用尽时由主控调用）
    python3 .ws/bin/ws_agents_sync.py --model-reset bio-planner
              # 指针归零回到首选并重渲染（临时故障恢复后）
    python3 .ws/bin/ws_agents_sync.py --record-check @file     # 落盘主控巡检结果
              # JSON：{"available": ["glm-5.3", ...], "missing": ["xxx"], "source": "ListModels"}
              # （由主控 Agent 用 ListModels 与配置候选做差集后调用；bash 无法探测模型可用性）

规则：
- enabled: false 的角色 → 删除目标 .md（5.0 不支持 frontmatter enabled 字段，移出目录即禁用）；
- tools 白名单、model、permissionMode、disable-model-invocation 均按配置生成 PascalCase frontmatter；
- 候选耗尽：--model-failed 在末位再调用 → 停在末位并告警（禁止自动回绕震荡）；
- 模型下架（巡检 missing）只提醒用户重新配置，不自动切换——配置问题须人来拍板。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

try:
    import yaml
except ImportError:
    yaml = None

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG = os.path.join(WS_ROOT, ".codebuddy", "agents.config.yaml")
TMPL_DIR = os.path.join(WS_ROOT, ".ws", "templates", "agents")
STATE = os.path.join(WS_ROOT, ".codebuddy", "agents.model_state.json")
# v3.7 Step2：巡检阈值接配置（harness.model_check_stale_days；fail-open 回落内建默认）
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ws_config as _wscfg
    CHECK_STALE_DAYS = int(_wscfg.get('harness.model_check_stale_days', default=7) or 7)
except Exception:
    _wscfg = None
    CHECK_STALE_DAYS = 7

# 需要写进 frontmatter 的可选字段（按配置存在才写）
OPTIONAL_FIELDS = ("permissionMode", "disable-model-invocation")


def load_state():
    try:
        with open(STATE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def candidates(cfg):
    """model 字段规范化为候选列表（str→[str]；list→逐项 str；空→inherit）。"""
    m = cfg.get("model")
    if m is None:
        return ["inherit"]
    if isinstance(m, str):
        return [m]
    if isinstance(m, list) and m and all(isinstance(x, str) and x.strip() for x in m):
        return [x.strip() for x in m]
    raise SystemExit("[config-error] model 必须是非空字符串或非空字符串列表（候选从左到右）")


def pointer_of(state, role):
    return int(state.get("pointers", {}).get(role, 0))


def active_model(state, role, cfg):
    cands = candidates(cfg)
    p = min(max(pointer_of(state, role), 0), len(cands) - 1)
    return cands[p], p, cands


def load_config():
    if yaml is not None:
        with open(CONFIG, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    else:
        data = {}
    roles = data.get("roles") or {}
    if not isinstance(roles, dict):
        raise SystemExit("[config-error] roles 必须为映射")
    return data, roles


def render_frontmatter(role, cfg, state):
    lines = ["---",
             "name: %s" % role,
             "description: %s" % cfg.get("description", "").replace("\n", " "),
             "mode: %s" % cfg.get("mode", "agentic")]
    model, _, _ = active_model(state, role, cfg)
    lines.append("model: %s" % model)
    tools = cfg.get("tools") or []
    lines.append("tools:")
    for t in tools:
        lines.append("  - %s" % t)
    for field in OPTIONAL_FIELDS:
        if field in cfg:
            v = cfg[field]
            if isinstance(v, bool):
                lines.append("%s: %s" % (field, "true" if v else "false"))
            else:
                lines.append("%s: %s" % (field, v))
    lines.append("---")
    return "\n".join(lines)


PARTIAL_RE = re.compile(r"\{\{>\s*([A-Za-z0-9_\-]+)\s*\}\}")
PARTIALS_DIR = os.path.join(TMPL_DIR, "_partials")


def _load_partial(name):
    p = os.path.join(PARTIALS_DIR, "%s.md" % name)
    if not os.path.isfile(p):
        raise SystemExit("[config-error] 缺少共享片段：%s" % p)
    with open(p, encoding="utf-8") as _fh:
        return _fh.read().strip()


def load_body(role):
    path = os.path.join(TMPL_DIR, "%s.md.tmpl" % role)
    if not os.path.isfile(path):
        raise SystemExit("[config-error] 缺少模板：%s" % path)
    with open(path, encoding="utf-8") as _fh:
        body = _fh.read().strip()
    # FIX-P1-08：{{> partial}} 展开（未替换残留由 --check 的 {{ 检查兜底防断链）
    body = PARTIAL_RE.sub(lambda m: _load_partial(m.group(1)), body)
    return body + "\n"


def target_dir(scope):
    if scope == "user":
        try:
            # v3.7 Step2：用户级目录接配置（host.user_agents_dir）
            return os.path.expanduser(
                _wscfg.get('host.user_agents_dir', default='~/.codebuddy/agents')
                or '~/.codebuddy/agents')
        except Exception:
            return os.path.expanduser("~/.codebuddy/agents")
    return os.path.join(WS_ROOT, ".codebuddy", "agents")


def render_all(roles, state, tdir):
    """返回 [(role, cfg, target, content, action)]；enabled=false 角色给 remove。"""
    out = []
    for role, cfg in sorted(roles.items()):
        target = os.path.join(tdir, "%s.md" % role)
        if not bool(cfg.get("enabled", True)):
            out.append((role, cfg, target, None, "remove" if os.path.isfile(target) else None))
            continue
        content = render_frontmatter(role, cfg, state) + "\n\n" + load_body(role)
        if os.path.isfile(target):
            with open(target, encoding="utf-8") as _fh:
                current = _fh.read()
            act = "same" if current == content else "update"
        else:
            act = "create"
        out.append((role, cfg, target, content, act))
    return out


def _tampered(state, role, target, content):
    """FIX-P1-08 防手改：磁盘内容既不等于本次拟写入内容、也不等于上次
    rendered_sha256 → 判定渲染产物被手改（正常改 .tmpl/切模型时磁盘哈希
    与上次一致，无需 --force 直接更新）。无基线（首次接管）不强判。"""
    if not os.path.isfile(target) or content is None:
        return False
    try:
        with open(target, encoding="utf-8") as fh:
            disk = fh.read()
    except Exception:
        return True
    if disk == content:
        return False
    prev_sha = (state.get("rendered_sha256") or {}).get(role)
    if not prev_sha:
        return False
    disk_sha = hashlib.sha256(disk.encode("utf-8")).hexdigest()
    return disk_sha != prev_sha


def write_targets(plan, roles, state, tdir, force=False):
    os.makedirs(tdir, exist_ok=True)
    refused, wrote = [], False
    for role, cfg, target, content, act in plan:
        if act == "remove":
            os.remove(target)
            print("[removed] %s" % target)
            wrote = True
            continue
        if act not in ("create", "update"):
            continue
        if _tampered(state, role, target, content) and not force:
            refused.append(
                "%s: 渲染产物被手改（磁盘内容与上次 rendered_sha256 均不一致）——"
                "请把修改合并回 .tmpl/agents.config.yaml 后重跑 sync；确要覆盖加 --force"
                % target)
            continue
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(content)
        state.setdefault("rendered_sha256", {})[role] = hashlib.sha256(
            content.encode("utf-8")).hexdigest()
        print("[%s]%s %s" % (act, " (--force)" if force else "", target))
        wrote = True
    if wrote:
        save_state(state)
    return refused


def check_status(plan, state, roles):
    """--check：渲染漂移 + 防手改 + 候选状态 + 巡检新鲜度。返回问题列表。"""
    problems = []
    for role, cfg, target, content, act in plan:
        if act == "update":
            problems.append("%s: 内容与配置漂移（需重跑 sync）" % target)
        elif act == "create":
            problems.append("%s: 缺失（需重跑 sync）" % target)
        elif act == "remove":
            # v3.7 修复（BUG-6.6）：--check 漏检 enabled:false 残留 .md
            problems.append("%s: 角色已禁用但残留旧 .md（需重跑 sync 清理）" % target)
        if content and act == "update" and _tampered(state, role, target, content):
            problems.append("%s: 渲染产物被手改（合并回 .tmpl/agents.config.yaml，或加 --force）"
                            % target)
        if content and "{{" in content and "}}" in content:
            problems.append("%s: 存在未替换占位符（partial 断链）" % target)
    print("== 候选模型状态 ==")
    chk = state.get("model_check") or {}
    checked_at = chk.get("checked_at")
    avail = set(chk.get("available") or [])
    for role, cfg in sorted(roles.items()):
        if not bool(cfg.get("enabled", True)):
            continue
        model, p, cands = active_model(state, role, cfg)
        marks = []
        for i, c in enumerate(cands):
            if chk:
                marks.append("%s%s" % (c, "" if c in avail else "[?]"))
            else:
                marks.append(c)
        print("%-18s 激活[%d/%d]=%s  候选: %s" % (role, p + 1, len(cands), model, " > ".join(marks)))
    if checked_at:
        age = (datetime.datetime.now() - datetime.datetime.fromisoformat(checked_at)).days
        fresh = "新鲜" if age <= CHECK_STALE_DAYS else "已过期(%d 天> %d)" % (age, CHECK_STALE_DAYS)
        print("巡检: %s（%s）来源=%s" % (checked_at, fresh, chk.get("source", "?")))
        missing = [m for m in sorted(set(chk.get("missing") or []))]
        if missing:
            problems.append("巡检发现不可用模型（须人工重新配置，不自动切换）: %s" % ", ".join(missing))
        if age > CHECK_STALE_DAYS:
            problems.append("候选模型巡检已 %d 天未更新（阈值 %d 天）" % (age, CHECK_STALE_DAYS))
    else:
        print("巡检: 尚未执行（建议主控用 ListModels 做差集巡检后 --record-check 落盘）")
    return problems


def cmd_model_failed(args, roles, state, tdir):
    rc = 0
    for role in args.model_failed:
        cfg = roles.get(role)
        if cfg is None:
            print("[error] 未知角色: %s" % role)
            rc = 1
            continue
        cands = candidates(cfg)
        p = pointer_of(state, role)
        if p >= len(cands) - 1:
            print("[WARN] %s 候选已耗尽（共 %d 个），停留在末位 %s —— 请人工补充候选或恢复首选"
                  % (role, len(cands), cands[-1]))
            continue
        state.setdefault("pointers", {})[role] = p + 1
        print("%s 激活模型: %s -> %s" % (role, cands[p], cands[p + 1]))
    if rc == 0:
        save_state(state)
        refused = write_targets(render_all(roles, state, tdir), roles, state, tdir,
                                force=args.force)
        rc = 1 if refused else 0
    return rc


def cmd_model_reset(args, roles, state, tdir):
    for role in args.model_reset:
        if role not in roles:
            print("[error] 未知角色: %s" % role)
            return 1
        cands = candidates(roles[role])
        # v3.7 修复（BUG-6.6）：候选列表缩短后旧指针可能越界，钳位到末位防 IndexError
        old = min(pointer_of(state, role), len(cands) - 1)
        state.setdefault("pointers", {})[role] = 0
        print("%s 指针归零: [%d] %s -> [0] %s" % (role, old, cands[old], cands[0]))
    save_state(state)
    refused = write_targets(render_all(roles, state, tdir), roles, state, tdir,
                            force=args.force)
    return 1 if refused else 0


def cmd_record_check(args, roles, state, tdir):
    raw = args.record_check
    if raw.startswith("@"):
        with open(raw[1:], encoding="utf-8") as _fh:
            raw = _fh.read()
    try:
        payload = json.loads(raw)
    except Exception as e:
        print("[error] 巡检 JSON 解析失败: %s" % e)
        return 1
    avail = payload.get("available") or []
    missing = payload.get("missing") or []
    state["model_check"] = {
        "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "source": payload.get("source", "ListModels"),
        "available": avail,
        "missing": missing,
    }
    save_state(state)
    print("巡检结果已落盘: available=%d missing=%d" % (len(avail), len(missing)))
    if missing:
        print("[WARN] 不可用模型（请人工重新配置候选清单）: %s" % ", ".join(missing))
    refused = write_targets(render_all(roles, state, tdir), roles, state, tdir,
                            force=args.force)
    return 1 if refused else 0


def main():
    ap = argparse.ArgumentParser(description="Render agents/*.md from single config (v3.6+)")
    ap.add_argument("--scope", default="project", choices=["project", "user"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--model-failed", action="append", default=[],
                    help="角色激活指针右移一位（委派失败/额度用尽时由主控调用）")
    ap.add_argument("--model-reset", action="append", default=[],
                    help="角色指针归零回首选")
    ap.add_argument("--record-check", metavar="JSON|@file",
                    help="落盘主控巡检结果 {available:[],missing:[],source}")
    ap.add_argument("--force", action="store_true",
                    help="渲染产物被手改时强制覆盖（修改须先合并回 .tmpl）")
    args = ap.parse_args()

    data, roles = load_config()
    state = load_state()
    tdir = target_dir(args.scope)
    plan = render_all(roles, state, tdir)

    if args.model_failed:
        return cmd_model_failed(args, roles, state, tdir)
    if args.model_reset:
        return cmd_model_reset(args, roles, state, tdir)
    if args.record_check:
        return cmd_record_check(args, roles, state, tdir)

    if args.check:
        problems = check_status(plan, state, roles)
        print("\n".join(problems) if problems else "agents config in sync (%s)" % tdir)
        return 1 if problems else 0

    if args.dry_run:
        for role, cfg, target, content, act in plan:
            if act:
                print("[%s] %s" % (act, target))
        return 0

    refused = write_targets(plan, roles, state, tdir, force=args.force)
    for msg in refused:
        print("[refused] %s" % msg)
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
