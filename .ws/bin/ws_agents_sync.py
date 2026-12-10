#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_agents_sync.py — v3.6 多智能体单一配置中心同步器。

读取 .codebuddy/agents.config.yaml 与 .ws/templates/agents/<role>.md.tmpl，
按 CodeBuddy 5.0 Subagents 规范渲染 .codebuddy/agents/<role>.md（frontmatter
由配置程序化生成，正文取模板——杜绝手工改 .md 造成的漂移）。

用法：
    python3 .ws/bin/ws_agents_sync.py                     # 默认 --scope project 渲染
    python3 .ws/bin/ws_agents_sync.py --scope user        # 同步到 ~/.codebuddy/agents/（跨项目复用）
    python3 .ws/bin/ws_agents_sync.py --dry-run           # 只打印计划不落盘
    python3 .ws/bin/ws_agents_sync.py --check             # 校验已渲染文件与配置一致（退出码 0/1）

规则：
- enabled: false 的角色 → 删除目标 .md（5.0 不支持 frontmatter enabled 字段，移出目录即禁用）；
- tools 白名单、model（inherit/lite/reasoning/具体 ID）、permissionMode、
  disable-model-invocation 均按配置生成 PascalCase frontmatter；
- --check 发现未替换占位符（{{...}}）或内容漂移 → 报告并退出 1。
"""
import argparse
import os
import sys

try:
    import yaml
except ImportError:
    yaml = None

WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG = os.path.join(WS_ROOT, ".codebuddy", "agents.config.yaml")
TMPL_DIR = os.path.join(WS_ROOT, ".ws", "templates", "agents")

# 需要写进 frontmatter 的可选字段（按配置存在才写）
OPTIONAL_FIELDS = ("permissionMode", "disable-model-invocation")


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


def render_frontmatter(role, cfg):
    lines = ["---",
             "name: %s" % role,
             "description: %s" % cfg.get("description", "").replace("\n", " "),
             "mode: %s" % cfg.get("mode", "agentic")]
    model = cfg.get("model") or "inherit"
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


def load_body(role):
    path = os.path.join(TMPL_DIR, "%s.md.tmpl" % role)
    if not os.path.isfile(path):
        raise SystemExit("[config-error] 缺少模板：%s" % path)
    return open(path, encoding="utf-8").read().strip() + "\n"


def target_dir(scope):
    if scope == "user":
        return os.path.expanduser("~/.codebuddy/agents")
    return os.path.join(WS_ROOT, ".codebuddy", "agents")


def main():
    ap = argparse.ArgumentParser(description="Render agents/*.md from single config (v3.6)")
    ap.add_argument("--scope", default="project", choices=["project", "user"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    data, roles = load_config()
    tdir = target_dir(args.scope)
    actions, drifts = [], []

    for role, cfg in sorted(roles.items()):
        target = os.path.join(tdir, "%s.md" % role)
        enabled = bool(cfg.get("enabled", True))
        if not enabled:
            if os.path.isfile(target):
                actions.append(("remove", target))
            continue
        content = render_frontmatter(role, cfg) + "\n\n" + load_body(role)
        if "{{" in content and "}}" in content:
            drifts.append("%s: 存在未替换占位符" % target)
        if os.path.isfile(target):
            current = open(target, encoding="utf-8").read()
            if current == content:
                actions.append(("same", target))
            else:
                actions.append(("update", target))
        else:
            actions.append(("create", target))

    if args.check:
        problems = [m for act, tgt in actions for m in
                    (["%s: 内容与配置漂移（需重跑 sync）" % tgt] if act == "update" else [])]
        problems += [m for m in drifts]
        missing = [tgt for act, tgt in actions if act == "create"]
        problems += ["%s: 缺失（需重跑 sync）" % t for t in missing]
        print("\n".join(problems) if problems else "agents config in sync (%s)" % tdir)
        return 1 if problems else 0

    if args.dry_run:
        for act, tgt in actions:
            print("[%s] %s" % (act, tgt))
        return 0

    os.makedirs(tdir, exist_ok=True)
    for act, tgt in actions:
        if act == "remove":
            os.remove(tgt)
            print("[removed] %s" % tgt)
        elif act in ("create", "update"):
            role = os.path.basename(tgt)[:-3]
            cfg = roles[role]
            content = render_frontmatter(role, cfg) + "\n\n" + load_body(role)
            with open(tgt, "w", encoding="utf-8") as fh:
                fh.write(content)
            print("[%s] %s" % (act, tgt))
    return 0


if __name__ == "__main__":
    sys.exit(main())
