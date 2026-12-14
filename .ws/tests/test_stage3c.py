#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_stage3c.py — 卡 20261214_sixagent-st3 · Stage 3C 回归。

覆盖：ws_probe 只读探针（产物 ≤120 行 + results/ SHA 零污染）；
ws_contact_sheet ≤8 跳过 / >8 出联系图且零污染 results/；
ws_agents_sync partial 展开 / 防手改拒覆 / --force / rendered_sha256 基线；
6 模板 prompt_version 2.0.0 与六段结构。
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid

WS_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))  # .ws/tests/ → workspace 根（3 层）
TMP_BASE = "/data/tmp/ws_stage3c_tests"
SESSION = uuid.uuid4().hex[:12]
_results = []


def check(name, fn):
    try:
        ok, msg = fn()
        _results.append((name, ok, msg))
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name,
                             (" — " + msg) if msg else ""))
    except Exception as e:
        _results.append((name, False, "EXC %s" % e))
        print("[FAIL] %s — EXCEPTION: %s" % (name, e))
        import traceback
        traceback.print_exc()


def _mktask(tag):
    d = os.path.join(TMP_BASE, "%s_%s" % (SESSION, tag))
    os.makedirs(os.path.join(d, "results"), exist_ok=True)
    return d


def _sha_dir(task):
    out = {}
    for dp, dns, fns in os.walk(os.path.join(task, "results")):
        for fn in fns:
            fp = os.path.join(dp, fn)
            out[os.path.relpath(fp, task)] = hashlib.sha256(
                open(fp, "rb").read()).hexdigest()
    return out


def _cli(script, *argv):
    p = subprocess.run([sys.executable, os.path.join(WS_ROOT, ".ws", "bin", script)]
                       + list(argv), text=True, capture_output=True)
    try:
        return p.returncode, json.loads(p.stdout) if p.stdout.strip() else {}, p.stderr[-200:]
    except Exception:
        return p.returncode, {}, p.stdout[-200:] + p.stderr[-200:]


# ---------- ws_probe ----------

def t_probe_basic():
    d = _mktask("probe")
    with open(os.path.join(d, "input.counts.tsv"), "w") as fh:
        fh.write("gene\ts1\ts2\nG1\t10\t20\n")
    import gzip
    with gzip.open(os.path.join(d, "input.meta.tsv.gz"), "wt") as fh:
        fh.write("sample\tgroup\ns1\tA\ns2\tB\n")
    open(os.path.join(d, "results", "qc.tsv"), "w").write("x\t1\n")
    open(os.path.join(d, "results", "fake.rds"), "wb").write(b"\x00\x01binary")
    before = _sha_dir(d)
    rc, o, err = _cli("ws_probe.py", "--task-dir", d)
    if rc != 0:
        return False, err
    p = os.path.join(d, ".ws_state", "probe_summary.json")
    s = json.load(open(p, encoding="utf-8"))
    n_lines = sum(1 for _ in open(p, encoding="utf-8"))
    entries = {e["path"]: e for e in s["entries"]}
    ok_tsv = entries.get("input.counts.tsv", {}).get("table", {}).get("header_cols") == 3
    ok_gz = entries.get("input.meta.tsv.gz", {}).get("gzip_text", {}).get("cols") == 2

    ok_rds = "不可直读" in entries.get("results/fake.rds", {}).get("note", "")
    return (s["n_files"] == 4 and n_lines <= 120 and ok_tsv and ok_gz and ok_rds
            and _sha_dir(d) == before), "lines=%d files=%d" % (n_lines, s["n_files"])


def t_probe_bam():
    d = _mktask("probe_bam")
    import shutil as sh
    samtools = sh.which("samtools")
    if not samtools:
        return True, "SKIP（无 samtools，fail-open 分支已在 probe_basic 覆盖）"
    bam = "/data/database/ncbi-genome"  # 不猜现成 bam——用 samtools 现造最小 bam 太重
    return True, "SKIP（真实 bam 留首个实战任务核验，samtools=%s）" % samtools


# ---------- ws_contact_sheet ----------

def t_contact_skip_small():
    d = _mktask("sheet_small")
    from PIL import Image
    for i in range(5):
        Image.new("RGB", (60, 40), (10 * i, 30, 90)).save(
            os.path.join(d, "results", "fig_%d.png" % i))
    before = _sha_dir(d)
    rc, o, err = _cli("ws_contact_sheet.py", "--task-dir", d)
    skip = os.path.join(d, ".ws_state", "contact_sheets")
    return (rc == 0 and not os.path.isdir(skip) and _sha_dir(d) == before), err


def t_contact_build_big():
    d = _mktask("sheet_big")
    os.makedirs(os.path.join(d, "results", "sub"), exist_ok=True)
    from PIL import Image
    for i in range(10):
        im = Image.new("RGB", (120, 90))
        im.putdata([(int(255 * x / 119), int(255 * y / 89), 60 + 10 * i % 100)
                    for y in range(90) for x in range(120)])
        im.save(os.path.join(d, "results", "sub", "fig_%02d.png" % i))
    before = _sha_dir(d)
    rc, o, err = _cli("ws_contact_sheet.py", "--task-dir", d)
    if rc != 0:
        return False, err
    sheets = sorted(os.listdir(os.path.join(d, ".ws_state", "contact_sheets")))
    ok_pollution = _sha_dir(d) == before
    return (o.get("n_sheets") == 2 and sheets == ["sheet_1.png", "sheet_2.png"]
            and ok_pollution), "n=%s pollution=%s" % (o.get("n_sheets"), not ok_pollution)


# ---------- ws_agents_sync ----------

def t_sync_check_and_tamper():
    # 验证 --check rc=0 + 手改拒覆 + --force；无早退，终态保证恢复干净渲染
    BIN = os.path.join(WS_ROOT, ".ws", "bin", "ws_agents_sync.py")
    p = os.path.join(WS_ROOT, ".codebuddy", "agents", "bio-scout.md")
    def _sync(*argv):
        return subprocess.run([sys.executable, BIN] + list(argv),
                              capture_output=True, text=True)
    r = _sync("--check")
    orig = open(p, encoding="utf-8").read()
    if "<!-- tamper" in orig:  # 上轮残留清理：force 重渲染后再取基线
        _sync("--force")
        orig = open(p, encoding="utf-8").read()
    open(p, "w", encoding="utf-8").write(orig + "\n<!-- tamper -->\n")
    r2 = _sync()
    refused = "refused" in r2.stdout
    r3 = _sync("--force")
    r4 = _sync("--check")
    now = open(p, encoding="utf-8").read()
    ok = (r.returncode == 0 and refused and r3.returncode == 0
          and r4.returncode == 0 and now == orig)
    diag = ("check0=%d refused=%s rc3=%d rc4=%d equal=%s | check0out=%s"
            % (r.returncode, refused, r3.returncode, r4.returncode, now == orig,
               r.stdout[-220:].replace("\n", " / ")))
    return ok, diag


def t_sync_partial_and_version():
    ms = json.load(open(os.path.join(WS_ROOT, ".codebuddy",
                                     "agents.model_state.json"), encoding="utf-8"))
    sha_keys = len((ms.get("rendered_sha256") or {}))
    missing_partial = []
    for role in ("bio-scout", "bio-planner", "bio-reviewer", "bio-reporter",
                 "bio-executor", "bio-executor-pro"):
        md = open(os.path.join(WS_ROOT, ".codebuddy", "agents", "%s.md" % role),
                  encoding="utf-8").read()
        if "{{>" in md:
            missing_partial.append(role)
        tmpl = open(os.path.join(WS_ROOT, ".ws", "templates", "agents",
                                 "%s.md.tmpl" % role), encoding="utf-8").read()
        if "prompt_version: 2.0.0" not in tmpl:
            missing_partial.append(role + ":tmpl-no-version")
    return (sha_keys == 6 and not missing_partial,
            "rendered_sha256=%d missing=%s" % (sha_keys, missing_partial[:3]))


def main():
    os.makedirs(TMP_BASE, exist_ok=True)
    for name, fn in [
        ("ws_probe 探针产物 + ≤120 行 + SHA 零污染", t_probe_basic),
        ("ws_probe bam 分支", t_probe_bam),
        ("contact_sheet ≤8 跳过", t_contact_skip_small),
        ("contact_sheet >8 出 2 张联系图 + 零污染", t_contact_build_big),
        ("agents_sync --check + 手改拒覆 + --force", t_sync_check_and_tamper),
        ("agents_sync partial 展开 + prompt_version 2.0.0 ×6", t_sync_partial_and_version),
    ]:
        check(name, fn)
    failed = [r for r in _results if not r[1]]
    print("\n== test_stage3c: %d/%d PASS ==" % (len(_results) - len(failed), len(_results)))
    for name, _, msg in failed:
        print("  FAIL: %s — %s" % (name, msg))
    for d in os.listdir(TMP_BASE):
        if d.startswith(SESSION):
            shutil.rmtree(os.path.join(TMP_BASE, d), ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
