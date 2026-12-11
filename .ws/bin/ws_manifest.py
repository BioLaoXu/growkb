#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_manifest.py — v3.6 确定性复现证据层。

capture --task-dir <dir>
    生成 <task>/results/run_manifest.json：契约哈希与参数、Python/R 版本、.kb HEAD、
    input.* 软链目标与大小、scripts/* 哈希、results/ 表（表头/行数/哈希）与图（大小/哈希）。
diff <A.json> <B.json>
    精确比对两次运行：BIT_IDENTICAL / SCHEMA_MATCH_VALUE_DIFF / DIVERGED，
    列出差异文件。退出码：0 一致 / 1 有差异 / 2 用法错误。
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile

TABLE_EXT = {".txt", ".tsv", ".csv"}
FIGURE_EXT = {".png", ".pdf", ".svg"}
MANIFEST_NAME = "run_manifest.json"
WS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_json(path, data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _r_version():
    try:
        # v3.7 Step2：Rscript 路径走统一配置（tools.rscript；fail-open 回落裸命令）
        try:
            import ws_config
            rscript = ws_config.get("tools.rscript", default="Rscript") or "Rscript"
        except Exception:
            rscript = "Rscript"
        r = subprocess.run([rscript, "--version"], capture_output=True,
                           text=True, timeout=15)
        return (r.stderr or r.stdout).strip().splitlines()[-1][:80]
    except Exception:
        return None


def capture(task_dir):
    task_dir = os.path.abspath(task_dir)
    if not os.path.isdir(task_dir):
        print(json.dumps({"ok": False, "error": "任务目录不存在"}, ensure_ascii=False))
        return 1

    # 契约摘要
    contract = {}
    cpath = os.path.join(task_dir, "contract.yaml")
    if os.path.isfile(cpath):
        contract["sha256"] = sha256_file(cpath)
        try:
            import yaml
            c = yaml.safe_load(open(cpath, encoding="utf-8")) or {}
            if isinstance(c, dict):
                contract["mode"] = c.get("mode")
                contract["skill_id"] = c.get("skill_id")
                contract["parameters"] = c.get("parameters")
        except Exception:
            pass

    # 环境
    env = {"python": sys.version.split()[0], "R": _r_version()}
    try:
        # v3.7 修复（BUG-5）：.kb 在工作空间根而非任务目录，任务目录下永远抓不到 HEAD
        # v3.7 Step2：kb 目录名走统一配置（kb.dir）
        try:
            import ws_config
            kb_rel = ws_config.get("kb.dir", default=".kb") or ".kb"
        except Exception:
            kb_rel = ".kb"
        kb_dir = next((p for p in (os.path.join(WS_ROOT, kb_rel),
                                   os.path.join(task_dir, kb_rel))
                       if os.path.isdir(p)), None)
        kb_head = None
        if kb_dir:
            kb_head = subprocess.run(["git", "-C", kb_dir,
                                      "rev-parse", "--short", "HEAD"],
                                     capture_output=True, text=True, timeout=10)
        env["kb_head"] = (kb_head.stdout.strip() if kb_head else "") or None
    except Exception:
        env["kb_head"] = None

    # 输入软链
    inputs = []
    for f in sorted(os.listdir(task_dir)):
        if f.startswith("input."):
            fp = os.path.join(task_dir, f)
            ent = {"name": f}
            if os.path.islink(fp):
                ent["target"] = os.readlink(fp)
            ent["exists"] = os.path.exists(fp)
            try:
                ent["size"] = os.path.getsize(fp) if os.path.exists(fp) else None
            except OSError:
                ent["size"] = None
            inputs.append(ent)

    # scripts / results 指纹
    scripts = {}
    sdir = os.path.join(task_dir, "scripts")
    if os.path.isdir(sdir):
        for root, dirs, files in os.walk(sdir):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in sorted(files):
                fp = os.path.join(root, f)
                rel = os.path.relpath(fp, task_dir).replace(os.sep, "/")
                scripts[rel] = sha256_file(fp)

    results = {}
    rdir = os.path.join(task_dir, "results")
    if os.path.isdir(rdir):
        for root, dirs, files in os.walk(rdir):
            dirs[:] = [d for d in dirs if d != "logs"]
            for f in sorted(files):
                if f == MANIFEST_NAME:
                    continue
                fp = os.path.join(root, f)
                rel = os.path.relpath(fp, task_dir).replace(os.sep, "/")
                ext = os.path.splitext(f)[1].lower()
                ent = {"size": os.path.getsize(fp), "sha256": sha256_file(fp)}
                if ext in TABLE_EXT:
                    try:
                        with open(fp, encoding="utf-8", errors="replace") as fh:
                            lines = [ln.rstrip("\n") for ln in fh if ln.strip()]
                        ent["header"] = lines[0][:200] if lines else None
                        ent["rows"] = max(len(lines) - 1, 0)
                    except OSError:
                        pass
                results[rel] = ent

    manifest = {
        "schema_version": 1,
        "task_dir": os.path.basename(task_dir),
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "contract": contract,
        "env": env,
        "inputs": inputs,
        "scripts": scripts,
        "results": results,
    }
    out = os.path.join(rdir, MANIFEST_NAME)
    os.makedirs(rdir, exist_ok=True)   # v3.7 修复（BUG-5）：无 results/ 的 L1 任务不再崩溃
    atomic_write_json(out, manifest)
    print(json.dumps({"ok": True, "manifest": out,
                      "n_scripts": len(scripts), "n_results": len(results)},
                     ensure_ascii=False))
    return 0


def diff(path_a, path_b):
    try:
        a = json.load(open(path_a, encoding="utf-8"))
        b = json.load(open(path_b, encoding="utf-8"))
    except Exception as e:
        print(json.dumps({"ok": False, "error": "manifest 读取失败：%s" % e},
                         ensure_ascii=False))
        return 2

    sa, sb = a.get("scripts") or {}, b.get("scripts") or {}
    ra, rb = a.get("results") or {}, b.get("results") or {}
    diff_files = []
    for key in sorted(set(sa) | set(sb)):
        if sa.get(key) != sb.get(key):
            diff_files.append("scripts/" + key.split("/", 1)[-1] if "/" in key else key)
    for key in sorted(set(ra) | set(rb)):
        if ra.get(key) != rb.get(key):
            diff_files.append(key)

    # v3.7 修复（BUG-5）：表头/列结构变更属结构级分歧，必须降级为 DIVERGED 并点名
    schema_diff_files = []
    for key in sorted(set(ra) & set(rb)):
        if (ra.get(key) or {}).get("header") != (rb.get(key) or {}).get("header"):
            schema_diff_files.append(key)

    same_sets = (set(sa) == set(sb)) and (set(ra) == set(rb))
    if not diff_files:
        verdict = "BIT_IDENTICAL"
    elif schema_diff_files:
        verdict = "DIVERGED"
    elif same_sets:
        verdict = "SCHEMA_MATCH_VALUE_DIFF"
    else:
        verdict = "DIVERGED"
    print(json.dumps({"ok": True, "verdict": verdict, "diff_files": diff_files[:50],
                      "schema_diff_files": schema_diff_files[:20],
                      "n_diff": len(diff_files)}, ensure_ascii=False, indent=2))
    return 0 if verdict == "BIT_IDENTICAL" else 1


def main():
    ap = argparse.ArgumentParser(description="Workspace run manifest (v3.6)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pc = sub.add_parser("capture", help="生成 results/run_manifest.json")
    pc.add_argument("--task-dir", required=True)
    pd = sub.add_parser("diff", help="比对两次 capture 的 manifest")
    pd.add_argument("a")
    pd.add_argument("b")
    args = ap.parse_args()
    if args.cmd == "capture":
        return capture(args.task_dir)
    return diff(args.a, args.b)


if __name__ == "__main__":
    sys.exit(main())
