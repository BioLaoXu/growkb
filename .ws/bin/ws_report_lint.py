#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_report_lint.py — 交付口径闭包与风格 Lint（蓝图 2.2 / SYS-G10，2026-12-11）。

由 ws_delivery_build.py 与 ws_pack.sh 共同调用；对任务卡做 5 项检查：
1. ERROR 零服务器绝对路径（DELIVERY_ABS_PATH_LEAK）：扫描 report_spec.yaml /
   delivery/report.html / report.md，命中 /data/ /home/ /volume1/ /opt/ file://；
2. ERROR 交付口径闭包与存在性：delivery_manifest.yaml 全部 src 必须存在、
   target 必须落在 delivery/ 内且禁含 scripts|logs|.ws_state；report_spec.yaml
   内全部文件引用必须落在 delivery/ 内（引用未交付物即阻断）；
3. ERROR Emoji 码点硬拦截（交付报告零装饰表情）；
4. ERROR/WARN AI 腔高频套词：单短语命中 ERROR；"首先/其次/最后" 共现 WARN；
5. WARN 比喻高危句式 + 交付表列释义覆盖率（explain_inline/TableExplain 未覆盖列）。

退出码：0 = 通过（可有 WARN）；1 = 存在 ERROR（阻断装配/打包）。fail-soft：
自身异常以 ERROR 呈现而非静默放行。
"""
import argparse
import json
import os
import re
import sys

try:
    import yaml as _yaml
except ImportError:
    _yaml = None

ABS_PATH_RE = re.compile(r"(?:/data/|/home/|/volume1/|/opt/|file://)", re.I)
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u2B00-\u2BFF\u2934\u2935\u2197\u2198\u2196\u2195]")
# 单短语命中 → ERROR（蓝图 2.2 第 4 项配置化词表）
CLICHE_ERROR_RES = [
    re.compile(r"综上所述"), re.compile(r"值得注意的是"), re.compile(r"赋能"),
    re.compile(r"凸显了?"), re.compile(r"奠定了?坚实基础"),
    re.compile(r"具有重要.{0,10}转化价值"), re.compile(r"总而言之"),
]
CLICHE_WARN_RES = [
    (re.compile(r"首先"), re.compile(r"其次"), re.compile(r"最后")),
]
METAPHOR_RES = [
    re.compile(r"好比"), re.compile(r"就像把"), re.compile(r"宛如"),
    re.compile(r"如同.{1,16}一般"), re.compile(r"就像.{1,16}一样"),
    re.compile(r"仿佛.{1,16}一般"),
]
REF_EXTS = (".png", ".jpg", ".jpeg", ".pdf", ".tsv", ".csv", ".txt",
            ".xlsx", ".xls", ".html", ".md", ".zip", ".rds")
FORBIDDEN_TARGET_RE = re.compile(r"(?:^|/)(?:scripts|results|logs|\.ws_state)(?:/|$)")


def _iter_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _iter_strings(v)


def _load_yaml(path):
    if _yaml is None:
        raise RuntimeError("PyYAML 不可用，无法解析 %s" % path)
    with open(path, encoding="utf-8") as fh:
        return _yaml.safe_load(fh) or {}


def _norm_ref(p):
    return str(p).replace("\\", "/").lstrip("./").strip()


def _line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def lint_task(task_dir, delivery_root=None):
    """返回 (errors, warns)；errors 非空即阻断。"""
    errors, warns = [], []
    task_dir = os.path.abspath(task_dir)
    delivery = os.path.abspath(delivery_root or os.path.join(task_dir, "delivery"))
    spec_p = os.path.join(task_dir, "report_spec.yaml")
    manifest_p = os.path.join(task_dir, "delivery_manifest.yaml")
    html_p = os.path.join(delivery, "report.html")
    md_p = os.path.join(task_dir, "report.md")

    # ---- C1 零服务器绝对路径 ----
    for f, tag in ((spec_p, "report_spec.yaml"), (html_p, "delivery/report.html"),
                   (md_p, "report.md")):
        if os.path.isfile(f):
            text = open(f, encoding="utf-8", errors="replace").read()
            for m in ABS_PATH_RE.finditer(text):
                errors.append("DELIVERY_ABS_PATH_LEAK[%s:L%d] 服务器绝对路径: %s"
                              % (tag, _line_of(text, m.start()), m.group(0)))

    # ---- C2 交付口径闭包与存在性 ----
    if os.path.isfile(manifest_p):
        try:
            mf = _load_yaml(manifest_p)
        except Exception as e:
            errors.append("MANIFEST_UNPARSABLE: %s" % e)
            mf = None
        if mf is not None:
            entries = mf
            if isinstance(mf, dict):
                for key in ("delivery", "items", "files", "entries"):
                    if isinstance(mf.get(key), list):
                        entries = mf[key]
                        break
            if not isinstance(entries, list):
                errors.append("MANIFEST_FORMAT: delivery_manifest.yaml 需为条目列表"
                              "（或含 delivery/items/files 列表键）")
                entries = []
            for i, e in enumerate(entries):
                if not isinstance(e, dict):
                    errors.append("MANIFEST_ENTRY[%d]: 条目须为映射(src/target)" % i)
                    continue
                src = _norm_ref(e.get("src") or e.get("source") or e.get("from") or "")
                tgt = _norm_ref(e.get("target") or e.get("dst") or e.get("to") or "")
                if not src or not tgt:
                    errors.append("MANIFEST_ENTRY[%d]: 缺 src 或 target" % i)
                    continue
                src_abs = src if os.path.isabs(src) else os.path.join(task_dir, src)
                if not os.path.isfile(src_abs):
                    errors.append("MANIFEST_SRC_MISSING[%d]: %s 不存在" % (i, src))
                if os.path.isabs(tgt) or ".." in tgt.split("/"):
                    errors.append("MANIFEST_TARGET[%d]: target 必须是 delivery/ 内相对路径: %s"
                                  % (i, tgt))
                if FORBIDDEN_TARGET_RE.search(tgt):
                    errors.append("MANIFEST_TARGET[%d]: target 禁含 scripts/results/logs/"
                                  ".ws_state: %s" % (i, tgt))

    if os.path.isfile(spec_p):
        try:
            spec = _load_yaml(spec_p)
        except Exception as e:
            errors.append("SPEC_UNPARSABLE: %s" % e)
            spec = {}
        # token 级提取：散文/path_note 里嵌入的文件路径引用也要查闭包（蓝图 2.2）
        ref_token_re = re.compile(
            r"[\w.\-]+(?:/[\w.\-]+)+\.(?:png|jpe?g|pdf|tsv|csv|xlsx?|html?|zip|rds)", re.I)
        for s in _iter_strings(spec):
            if not isinstance(s, str):
                continue
            for m in ref_token_re.finditer(s):
                p = _norm_ref(m.group(0))
                if os.path.isabs(p) or p == "report.html":
                    continue
                if os.path.isfile(os.path.join(delivery, p)):
                    continue
                if os.path.isfile(os.path.join(task_dir, p)):
                    errors.append("DELIVERY_CLOSURE: report_spec 引用了未进 delivery/ 的文件: %s"
                                  "（只准引用随包交付物）" % p)

    # ---- C3 Emoji 硬拦截 ----
    for f, tag in ((html_p, "delivery/report.html"), (md_p, "report.md")):
        if os.path.isfile(f):
            text = open(f, encoding="utf-8", errors="replace").read()
            for m in EMOJI_RE.finditer(text):
                errors.append("EMOJI_FOUND[%s:L%d]: %r（交付报告禁 Emoji）"
                              % (tag, _line_of(text, m.start()), m.group(0)))

    # ---- C4 AI 腔套词 ----
    for f, tag in ((html_p, "delivery/report.html"), (md_p, "report.md")):
        if os.path.isfile(f):
            text = open(f, encoding="utf-8", errors="replace").read()
            for rgx in CLICHE_ERROR_RES:
                m = rgx.search(text)
                if m:
                    errors.append("AI_CLICHE[%s]: 命中禁用套词「%s」（L%d）——打回改写"
                                  % (tag, m.group(0), _line_of(text, m.start())))
            for first, second, last in CLICHE_WARN_RES:
                if first.search(text) and second.search(text) and last.search(text):
                    warns.append("AI_CLICHE_STRUCT[%s]: 「首先…其次…最后」三段式套词共现——"
                                 "建议改写为事实顺序陈述" % tag)

    # ---- C5 比喻句式 + 列释义覆盖率（WARN） ----
    for f, tag in ((html_p, "delivery/report.html"), (md_p, "report.md")):
        if os.path.isfile(f):
            text = open(f, encoding="utf-8", errors="replace").read()
            for rgx in METAPHOR_RES:
                m = rgx.search(text)
                if m:
                    warns.append("METAPHOR[%s]: 疑似比喻句式「%s」（L%d）——请复核改为直白事实陈述"
                                 % (tag, m.group(0), _line_of(text, m.start())))
    explain_keys = set()
    if os.path.isfile(spec_p):
        try:
            for s in _iter_strings(spec):
                pass
            spec2 = _load_yaml(spec_p)
            def _collect_explain(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k in ("explain_inline", "table.explain_inline") and isinstance(v, dict):
                            explain_keys.update(str(x) for x in v.keys())
                        _collect_explain(v)
                elif isinstance(o, list):
                    for v in o:
                        _collect_explain(v)
            _collect_explain(spec2)
        except Exception:
            pass
    tables = []
    if os.path.isdir(delivery):
        for dirpath, _d, files in os.walk(delivery):
            for fn in files:
                if fn.lower().endswith((".tsv", ".csv")):
                    tables.append(os.path.join(dirpath, fn))
    for tb in tables[:60]:
        try:
            with open(tb, encoding="utf-8", errors="replace") as fh:
                header = fh.readline()
            sep = "\t" if tb.endswith(".tsv") else ","
            cols = [c.strip().strip('"') for c in header.rstrip("\n").split(sep) if c.strip()]
            missing = [c for c in cols if c not in explain_keys]
            if missing and explain_keys:
                warns.append("EXPLAIN_COVERAGE[%s]: %d/%d 列无白话释义: %s"
                             % (os.path.relpath(tb, delivery), len(missing), len(cols),
                                ", ".join(missing[:6])))
        except Exception:
            continue
    return errors, warns


def main():
    ap = argparse.ArgumentParser(description="Workspace delivery report lint (SYS-G10)")
    ap.add_argument("--task-dir", required=True)
    ap.add_argument("--delivery-root", default="")
    a = ap.parse_args()
    try:
        errors, warns = lint_task(a.task_dir, a.delivery_root or None)
    except Exception as e:
        errors, warns = ["LINT_CRASH: %s" % e], []
    out = {"ok": not errors, "errors": errors, "warns": warns}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    for e in errors:
        sys.stderr.write("[ws_report_lint] ERROR: %s\n" % e)
    for w in warns:
        sys.stderr.write("[ws_report_lint] WARN: %s\n" % w)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
