#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_naming_lint.py — 交付命名语义充分性 L0 检查器（workspace-convention 七C）

判定：
- FAIL：无语义标签（A/A1/AAA/foo/bar 或纯数字）或结构不符合契约；
- WARN：弱语义词（tmp/test/demo/output/fig 等）或未登记分析域；
- PASS：有分析域 + 范围/动作/层级。

用法：
    python3 ws_naming_lint.py --task-dir <任务目录>
"""
import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ws_contract import emit_error, emit_success  # noqa: E402

WEAK_TOKENS = {
    "example", "test", "demo", "tmp", "temp", "draft", "copy", "new", "final",
    "output", "result", "data", "script", "fig", "figure", "table", "plot",
    "intersect", "merge", "filter", "parse", "run", "check",
}
DOMAINS = {
    "qc_fastq", "qc_bam", "qc_frip", "frag_dist",
    "peak_macs2", "peak_idr", "peak_overlap", "peak_anno", "peak_seq", "promoter_ratio",
    "deg", "dar", "dmr", "dge",
    "enrich_go", "enrich_kegg", "gsea",
    "motif_homer", "footprint_tobias", "grn_net",
    "contam_check", "report_html", "protocol_eval",
    # v3.6 扩充（N-05）：smallRNA / 可视化 / 通用统计域 / 多组学产品线
    "smallrna", "mirna", "cfrna", "rfam", "seqlen", "complexity", "replicate",
    "igv", "pca", "cor", "volcano", "heatmap", "venn",
    "tpm", "count", "timeseries", "blast", "hcc", "ppi",
    "chip", "cuttag", "atac", "rna", "m6a",
}
# 外部扩展词表（可选）：.ws/naming_domains.yaml 一行一词或 YAML 列表
try:
    from pathlib import Path as _P
    _ext = _P(__file__).resolve().parent.parent / "naming_domains.yaml"
    if _ext.is_file():
        try:
            import yaml as _yaml
            _extra = _yaml.safe_load(_ext.read_text(encoding="utf-8")) or []
            if isinstance(_extra, list):
                DOMAINS |= {str(x).strip().lower() for x in _extra if str(x).strip()}
            else:
                for _ln in _ext.read_text(encoding="utf-8").splitlines():
                    _w = _ln.strip().lower()
                    if _w and not _w.startswith("#"):
                        DOMAINS.add(_w)
        except Exception:
            pass
except Exception:
    pass
TIERS = {"total", "sig", "summary", "matrix", "stats", "counts"}
EXPLICIT_LABELS = {"foo", "bar", "baz", "qux"}

SCRIPT_RE = re.compile(
    r"^(?:run_all\.sh|\d{2}_[a-z][a-z0-9]*(?:_[a-z0-9]+)+\.(?:sh|R|r|py))$")
TABLE_RE = re.compile(
    r"^[a-z][a-z0-9_]*(?:\.[A-Za-z0-9_]+){1,4}\.(?:txt|tsv|csv)$")
FIGURE_RE = re.compile(
    r"^[a-z][a-z0-9_]*(?:[._][A-Za-z0-9_]+){0,4}\.(?:png|pdf|svg)$")
DIR_RE = re.compile(r"^[a-z][a-z0-9_]*(?:\.[A-Za-z0-9_]+)*$")
DIGITS_RE = re.compile(r"^\d+$")
LABEL_SINGLE_RE = re.compile(r"^[A-Za-z]\d*$")
LABEL_REPEAT_RE = re.compile(r"^([A-Za-z])\1{1,2}\d*$")


def split_tokens(name: str, is_script: bool = False) -> List[str]:
    toks = [t for t in re.split(r"[._-]+", name) if t]
    if is_script and toks and DIGITS_RE.match(toks[0]):
        toks = toks[1:]
    return toks


def normalize(token: str) -> str:
    return re.sub(r"\d+$", "", token.lower())


def is_label(token: str) -> bool:
    t = token.lower()
    return bool(DIGITS_RE.match(t) or LABEL_SINGLE_RE.match(token)
                or LABEL_REPEAT_RE.match(token) or t in EXPLICIT_LABELS)


def weak_hits(name: str, is_script: bool = False) -> List[str]:
    return [t for t in split_tokens(name, is_script) if normalize(t) in WEAK_TOKENS]


def semantic_tokens(name: str, is_script: bool = False) -> List[str]:
    return [t for t in split_tokens(name, is_script) if not DIGITS_RE.match(t)]


def no_semantics(name: str, is_script: bool = False) -> bool:
    toks = semantic_tokens(name, is_script)
    return not toks or all(is_label(t) for t in toks)


def weak_only(name: str, is_script: bool = False) -> bool:
    toks = semantic_tokens(name, is_script)
    return bool(toks) and all(normalize(t) in WEAK_TOKENS for t in toks)


def has_domain(name: str) -> bool:
    low = name.lower()
    return any(d in low for d in DOMAINS)


def add_error(errors: List[Dict[str, str]], rel: str, rule: str, msg: str) -> None:
    errors.append({"path": rel, "rule": rule, "msg": msg})


def add_warning(warnings: List[Dict[str, str]], rel: str, rule: str, msg: str) -> None:
    warnings.append({"path": rel, "rule": rule, "msg": msg})


def check_semantics(rel: str, stem: str, errors: List[Dict[str, str]],
                    warnings: List[Dict[str, str]], is_script: bool = False,
                    domain_hint: str = "") -> None:
    domain = has_domain(stem) or has_domain(domain_hint)
    if no_semantics(stem, is_script) or (weak_only(stem, is_script) and not domain):
        add_error(errors, rel, "NO_SEMANTICS",
                  f"'{stem}' has no analytical semantics. Use <domain>.<scope>.<content>.<tier>.")
        return
    w = weak_hits(stem, is_script)
    if w:
        add_warning(warnings, rel, "WEAK_SEMANTIC_TOKEN",
                    f"Contains weak token(s) {w}; allowed but prefer a domain-specific name.")
    if not domain:
        add_warning(warnings, rel, "DOMAIN_NOT_REGISTERED",
                    f"No registered analysis domain found in '{rel}'; register it in ws_naming_lint.py.")


def lint_task_naming(task_dir: Path) -> Dict[str, Any]:
    errors: List[Dict[str, str]] = []
    warnings: List[Dict[str, str]] = []
    checked = 0
    # v3.6（N-05）：deliver_pdf 契约声明控制 PDF/PNG 配对告警
    deliver_pdf = False
    try:
        import yaml as _yaml
        _cpath = task_dir / "contract.yaml"
        if _cpath.is_file():
            _c = _yaml.safe_load(_cpath.read_text(encoding="utf-8")) or {}
            deliver_pdf = bool(isinstance(_c, dict) and _c.get("deliver_pdf"))
    except Exception:
        deliver_pdf = False

    scripts_dir = task_dir / "scripts"
    if scripts_dir.is_dir():
        for f in sorted(p for p in scripts_dir.rglob("*")
                        if p.is_file() and p.suffix.lower() in {".sh", ".r", ".py"}):
            rel = f.relative_to(task_dir).as_posix()
            checked += 1
            if f.name == "run_all.sh":
                continue
            # v3.6（N-04）：R 环境单源基础设施脚本白名单（与 ws_script_lint 的 env.R 豁免对齐）
            if f.name.lower() in ("env.r", "common.r"):
                continue
            check_semantics(rel, f.stem, errors, warnings, is_script=True,
                            domain_hint=f.parent.name)
            if not SCRIPT_RE.match(f.name):
                add_error(errors, rel, "SCRIPT_NAME_FORMAT",
                          "Must be 'NN_<domain>_<action>[_<scope>].{sh,R,py}' or 'run_all.sh'.")

    results_dir = task_dir / "results"
    pair_groups: Dict[str, Dict[str, set]] = {}
    if results_dir.is_dir():
        for d in sorted(p for p in results_dir.rglob("*") if p.is_dir() and p.name != "logs"):
            rel = d.relative_to(task_dir).as_posix()
            checked += 1
            check_semantics(rel, d.name, errors, warnings)
            if not DIR_RE.match(d.name):
                add_error(errors, rel, "DIR_NAME_FORMAT",
                          "Result directory must be lowercase snake_case <domain>[.<scope>].")

        for f in sorted(p for p in results_dir.rglob("*") if p.is_file()):
            rel = f.relative_to(task_dir).as_posix()
            if "logs" in f.relative_to(results_dir).parts:
                continue
            ext = f.suffix.lower()
            if ext in {".txt", ".tsv", ".csv"}:
                if f.name.endswith(".skip.txt"):
                    continue
                checked += 1
                stem = f.name[:-4] if ext == ".txt" else f.stem
                check_semantics(rel, stem, errors, warnings, domain_hint=f.parent.name)
                if not TABLE_RE.match(f.name):
                    add_error(errors, rel, "TABLE_NAME_FORMAT",
                              "Must be '<domain>[.<scope>][.<method>].<tier or artifact>.{txt,tsv,csv}'; "
                              f"recommended tiers: {sorted(TIERS)}.")
            elif ext in {".png", ".pdf", ".svg"}:
                checked += 1
                check_semantics(rel, f.stem, errors, warnings, domain_hint=f.parent.name)
                if not FIGURE_RE.match(f.name):
                    add_error(errors, rel, "FIGURE_NAME_FORMAT",
                              "Must be '<domain>[.<scope>.<plot_type>][_modifier].{png,pdf,svg}'.")
                key = f.relative_to(task_dir).parent.as_posix()
                pair_groups.setdefault(key, {}).setdefault(f.stem, set()).add(ext)

    for parent, stems in pair_groups.items():
        for stem, exts in stems.items():
            # v3.6（N-05）：向量 PDF 配对告警降噪——仅当 contract.yaml 声明 deliver_pdf: true 才报 WARN
            if ".png" in exts and ".pdf" not in exts and deliver_pdf:
                add_warning(warnings, f"{parent}/{stem}.png", "MISSING_VECTOR_PDF",
                            "Delivery figure should pair PNG with vector PDF (deliver_pdf=true).")
            if ".pdf" in exts and ".png" not in exts and deliver_pdf:
                add_warning(warnings, f"{parent}/{stem}.pdf", "MISSING_RASTER_PNG",
                            "Delivery figure should pair PDF with PNG preview (deliver_pdf=true).")

    kb_code = task_dir / ".kb" / "code"
    if kb_code.is_dir():
        for f in sorted(p for p in kb_code.rglob("*")
                        if p.is_file() and p.suffix.lower() in {".sh", ".r", ".py"}):
            rel = f.relative_to(task_dir).as_posix()
            checked += 1
            check_semantics(rel, f.stem, errors, warnings, domain_hint=f.parent.name)

    return {"checked": checked, "error_count": len(errors), "warn_count": len(warnings),
            "errors": errors, "warnings": warnings}


def main() -> None:
    parser = argparse.ArgumentParser(description="L0 naming semantics linter for delivery tasks")
    parser.add_argument("--task-dir", required=True, help="Task directory to scan")
    args = parser.parse_args()

    tdir = Path(args.task_dir).resolve()
    if not tdir.is_dir():
        emit_error("naming_lint", f"Task dir '{tdir}' does not exist.", retriable=False)

    res = lint_task_naming(tdir)
    if res["error_count"]:
        emit_error(
            "naming_lint.failed",
            f"Found {res['error_count']} naming error(s) across {res['checked']} item(s).",
            retriable=True,
            next_steps=[f"[{e['path']}] {e['rule']}: {e['msg']}" for e in res["errors"][:8]],
            data=res,
            task_dir=tdir,
        )
    emit_success("naming_lint.passed", res, task_dir=tdir)


if __name__ == "__main__":
    main()
