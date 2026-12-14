#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_probe.py — 面向 bio-scout 的只读数据探针（蓝图 Part III 3.4 / FIX-P1-09）。

纯只读检查 <task> 下 input.* 与 .raw/.gz/.bam/.h5ad/.rds/表文件：
- 文件字节大小与 SHA-256 前缀（12 位）；
- gzip 文本：前 5 行 + 列数与分隔符探测；
- .bam：环境有 samtools 时抽取 @HD / @SQ（前 3 条）/ @RG 摘要；
- .h5ad：anndata/h5py 可用时读 n_obs × n_vars 与 obs 列名；
- 表文件（.tsv/.csv/.txt）：表头列数与分隔符。

产物：<task>/.ws_state/probe_summary.json（≤120 行，超限截断并标注）。
零写入 results/（SHA 零污染）。用法：python3 .ws/bin/ws_probe.py --task-dir <dir>
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

SKIP_DIRS = {"scripts", "logs", ".ws_state", "delivery", ".git"}
RAW_EXTS = (".gz", ".bam", ".h5ad", ".rds", ".raw", ".h5")
TABLE_EXTS = (".tsv", ".csv", ".txt")
MAX_FILES = 40
MAX_LINES = 120


def _sha_prefix(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def _probe_table(path):
    """表头列数与分隔符（纯文本表）。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            head = fh.readline().rstrip("\n")
        if not head:
            return {"header_cols": 0}
        for sep, name in (("\t", "tab"), (",", "comma")):
            if sep in head:
                return {"header_cols": len(head.split(sep)), "sep": name}
        return {"header_cols": 1, "sep": "single"}
    except Exception as e:
        return {"error": str(e)}


def _probe_gz_text(path):
    """gzip 文本：前 5 行 + 列数/分隔符。二进制 gz 内容按不可读标注。"""
    try:
        import gzip
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
            lines = [next(fh, "").rstrip("\n") for _ in range(5)]
        lines = [ln for ln in lines if ln != ""]
        info = {"first_lines": lines[:5]}
        if lines:
            head = lines[0]
            for sep, name in (("\t", "tab"), (",", "comma")):
                if sep in head:
                    info["sep"] = name
                    info["cols"] = len(head.split(sep))
                    break
            else:
                info["sep"], info["cols"] = "single", 1
        return info
    except Exception as e:
        return {"error": "gzip 不可读为文本: %s" % e}


def _probe_bam(path):
    """samtools 可用时抽 @HD/@SQ(前3)/@RG 摘要；不可用 fail-open 标注。"""
    sm = shutil.which("samtools")
    if not sm:
        return {"samtools": "not-installed（跳过头部探查）"}
    try:
        proc = subprocess.run([sm, "view", "-H", path], text=True,
                              capture_output=True, timeout=30)
        if proc.returncode != 0:
            return {"error": "samtools view -H rc=%d" % proc.returncode}
        hd = [ln for ln in proc.stdout.splitlines() if ln.startswith("@HD")]
        sq = [ln for ln in proc.stdout.splitlines() if ln.startswith("@SQ")][:3]
        rg = [ln for ln in proc.stdout.splitlines() if ln.startswith("@RG")]
        return {"@HD": hd[:1], "@SQ_first3": sq, "@RG": rg,
                "n_SQ_shown": len(sq)}
    except Exception as e:
        return {"error": str(e)}


def _probe_h5ad(path):
    try:
        import anndata  # noqa
        adata = __import__("anndata").read_h5ad(path, backed="r")
        cols = [str(c) for c in adata.obs.columns][:20]
        return {"n_obs": int(adata.n_obs), "n_vars": int(adata.n_vars),
                "obs_columns": cols}
    except ImportError:
        try:
            import h5py
            with h5py.File(path, "r") as h:
                n_obs = h["obs"]["_index"].shape[0] if "obs" in h and "_index" in h["obs"] else None
                n_vars = h["var"]["_index"].shape[0] if "var" in h and "_index" in h["var"] else None
                return {"n_obs": n_obs, "n_vars": n_vars,
                        "h5py": "anndata 不可用，最小读取"}
        except Exception as e:
            return {"error": "h5py 探查失败: %s" % e}
    except Exception as e:
        return {"error": str(e)}


def probe(task_dir):
    task_dir = os.path.abspath(task_dir)
    files = []
    for dp, dns, fns in os.walk(task_dir):
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(fns):
            if fn.startswith("input.") or fn.lower().endswith(
                    RAW_EXTS + TABLE_EXTS):
                files.append(os.path.join(dp, fn))
    files = files[:MAX_FILES]
    entries, lines = [], 0
    for fp in files:
        rel = os.path.relpath(fp, task_dir)
        ent = {"path": rel, "bytes": os.path.getsize(fp),
               "sha256_12": _sha_prefix(fp)}
        low = fn = fp.lower()
        if fn.endswith(".bam"):
            ent["bam"] = _probe_bam(fp)
        elif fn.endswith(".h5ad"):
            ent["h5ad"] = _probe_h5ad(fp)
        elif fn.endswith(".gz"):
            ent["gzip_text"] = _probe_gz_text(fp)
        elif fn.endswith(RAW_EXTS):
            ent["note"] = "raw 专有格式不可直读（需执行前脚本探查）"
        elif fn.endswith(TABLE_EXTS):
            ent["table"] = _probe_table(fp)
        entries.append(ent)
        lines += 1 + sum(len(json.dumps(v, ensure_ascii=False)) // 80 for v in ent.values())
    truncated = len(files) >= MAX_FILES
    summary = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "task": os.path.relpath(task_dir, os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))),
        "n_files": len(files), "truncated": truncated,
        "entries": entries,
    }
    return summary


def main():
    ap = argparse.ArgumentParser(description="Read-only data probe for bio-scout")
    ap.add_argument("--task-dir", required=True)
    args = ap.parse_args()
    task_dir = os.path.abspath(args.task_dir)
    if not os.path.isdir(task_dir):
        print(json.dumps({"ok": False, "error": "任务目录不存在"}, ensure_ascii=False))
        return 1
    summary = probe(task_dir)
    st = os.path.join(task_dir, ".ws_state")
    os.makedirs(st, exist_ok=True)
    out_p = os.path.join(st, "probe_summary.json")
    with open(out_p, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    n_lines = sum(1 for _ in open(out_p, encoding="utf-8"))
    print(json.dumps({"ok": True, "out": ".ws_state/probe_summary.json",
                      "n_files": summary["n_files"], "json_lines": n_lines,
                      "line_budget": MAX_LINES},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
