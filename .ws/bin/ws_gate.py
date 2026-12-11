#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_gate.py — v3.6 统一收尾门禁 + 用户拍板凭据 + 冷审记录（单链闭环核心）。

子命令：
  approve --task-dir <dir> [--revoke]
      用户拍板签发契约批准凭据（须交互式 TTY 且拒绝 Agent 派生进程）；
      --revoke 作废凭据（契约解冻，修订后重批）。
  record-review --task-dir <dir> --round <N> --verdict-json '<json>|@file'
      主控把只读冷审 bio-reviewer 的 JSON 裁决原子落盘为
      .ws_state/REVIEW_VERDICT.json（自动绑定实时 scripts_sha256）。
  主命令 --task-dir <dir> [--profile bioinfo|engineering] [--legacy] [--skip-review]
      八项确定性检查 → .ws_state/.gate_receipt.json（兼容读旧任务根）。

检查项：meta / contract(approve 凭据哈希) / script_lint / naming_lint /
report(表格对齐) / acceptance(图任务视检结论) / evidence(证据键硬校验) / review。
退出码：0 = ok；1 = 未过（failed_reasons 列明）。fail-soft：单项检查自身异常按未过计。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ws_meta import scripts_fingerprint, parse_meta  # noqa: E402

BIN_DIR = os.path.dirname(os.path.abspath(__file__))
WS_ROOT = os.path.dirname(os.path.dirname(BIN_DIR))   # <ws>/.ws/bin → <ws>（工程卡外部产物双锚定用）
EVIDENCE_KEY_RE = re.compile(r"\[([A-Za-z0-9._\-/]+)#([^\]]*)\]")
TABLE_EXT = {".txt", ".tsv", ".csv"}
FIGURE_EXT = {".png", ".pdf", ".svg"}


def state_dir(task_dir):
    st = os.path.join(task_dir, ".ws_state")
    if not os.path.isdir(st):
        os.makedirs(st, exist_ok=True)
    return st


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


def atomic_write_text(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def load_contract(task_dir):
    path = os.path.join(task_dir, "contract.yaml")
    if not os.path.isfile(path):
        return None, path
    try:
        import yaml
        data = yaml.safe_load(open(path, encoding="utf-8")) or {}
        return (data if isinstance(data, dict) else {}), path
    except Exception:
        return {}, path


def _sub_timeout():
    """BUG-V37-5.3：子检查器超时接配置（harness.gate_sub_timeout_sec；fail-open 120s）。"""
    try:
        sys.path.insert(0, BIN_DIR)
        import ws_config as _wscfg
        return int(_wscfg.get("harness.gate_sub_timeout_sec", default=120) or 120)
    except Exception:
        return 120


def run_sub(script, args):
    """调兄弟检查器，返回 (returncode, stdout)。"""
    try:
        proc = subprocess.run([sys.executable, os.path.join(BIN_DIR, script), *args],
                              capture_output=True, text=True, timeout=_sub_timeout())
        return proc.returncode, proc.stdout
    except Exception as e:
        sys.stderr.write("[ws_gate] sub %s fail-soft: %s\n" % (script, e))
        return 1, ""


def parse_error_count(stdout):
    """从检查器输出 JSON 中尽力提取 error_count；拿不到时返回 None。"""
    try:
        obj = json.loads(stdout)
    except Exception:
        return None

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("error_count"), (int, float)):
                return int(o["error_count"])
            for v in o.values():
                r = walk(v)
                if r is not None:
                    return r
        elif isinstance(o, list):
            for v in o:
                r = walk(v)
                if r is not None:
                    return r
        return None
    return walk(obj)


# ---------------- 各项检查 ----------------

def check_meta(task_dir):
    mp = os.path.join(task_dir, ".meta.yaml")
    if not os.path.isfile(mp):
        return False, ".meta.yaml 不存在"
    meta = parse_meta(mp)
    request = str(meta.get("request") or "").strip()
    if not request or request.upper() == "TODO":
        return False, "META request 为空/TODO"
    methods = [m for m in (meta.get("methods") or []) if str(m).strip()]
    if not methods:
        return False, "META methods 为空（收尾必须回写做了哪些分析）"
    return True, "meta ok"


def check_contract(task_dir, profile):
    # v3.7 修复（BUG-6.3）：engineering 不再整项跳过——同样校验 approved + 凭据哈希 + 预期产物
    contract, cpath = load_contract(task_dir)
    if contract is None:
        return False, "contract.yaml 不存在（模板 .ws/templates/contract.yaml.tmpl）"
    if contract.get("approved") is not True:
        return False, "contract.yaml approved != true（须经用户 ws_gate.py approve 批准）"
    st = state_dir(task_dir)
    receipt_p = os.path.join(st, ".contract_approved.json")
    if not os.path.isfile(receipt_p):
        return False, "批准凭据 .ws_state/.contract_approved.json 不存在（须用户终端执行 approve）"
    try:
        receipt = json.load(open(receipt_p, encoding="utf-8"))
    except Exception as e:
        return False, "批准凭据解析失败：%s" % e
    cur_sha = sha256_file(cpath)
    if receipt.get("contract_sha256") != cur_sha:
        return False, ("contract.yaml 哈希与批准凭据不一致（批准后契约被改动）。"
                       "修订流程：ws_gate.py approve --revoke → 改契约 → 重跑 approve 重批。")
    outs = contract.get("expected_outputs") or []
    missing = []

    def _nonempty(p):
        return os.path.isfile(p) and os.path.getsize(p) > 0

    for rel in outs:
        fp = os.path.join(task_dir, str(rel))
        if not _nonempty(fp):
            # v3.7：工程卡契约的外部产物按工作空间根书写（.ws/... 等），补第二锚定；
            # 两个锚都要求文件存在且非空，检查强度不减
            alt = os.path.join(WS_ROOT, str(rel))
            if _nonempty(alt):
                fp = alt
        skip = fp + ".skip.txt" if not str(rel).endswith(".skip.txt") else fp
        if _nonempty(fp) or os.path.isfile(skip):
            continue
        missing.append(str(rel))
    if missing:
        return False, "expected_outputs 缺失/空文件: %s" % ", ".join(missing[:5])
    return True, "contract ok（approved + 凭据哈希一致 + %d 个预期产物）" % len(outs)


def check_script_lint(task_dir):
    sdir = os.path.join(task_dir, "scripts")
    if not os.path.isdir(sdir):
        return True, "无 scripts/ 目录（跳过）"
    rc, out = run_sub("ws_script_lint.py", ["--target-dir", sdir])
    err = parse_error_count(out)
    if rc != 0 or (err is not None and err > 0):
        detail = ""
        try:
            obj = json.loads(out)
            steps = obj.get("next_steps") or []
            detail = "; ".join(steps[:3])
        except Exception:
            pass
        return False, "script_lint 未过 (rc=%s, error_count=%s) %s" % (rc, err, detail)
    return True, "script_lint ok (error=0)"


def check_naming_lint(task_dir, profile):
    if profile != "bioinfo" or not os.path.isdir(os.path.join(task_dir, "results")):
        return True, "非 bioinfo 或无 results/（跳过 naming_lint）"
    rc, out = run_sub("ws_naming_lint.py", ["--task-dir", task_dir])
    err = parse_error_count(out)
    if rc != 0 or (err is not None and err > 0):
        detail = ""
        try:
            obj = json.loads(out)
            steps = obj.get("next_steps") or []
            detail = "; ".join(steps[:3])
        except Exception:
            pass
        return False, "naming_lint 未过 (rc=%s, error_count=%s) %s" % (rc, err, detail)
    return True, "naming_lint ok (error=0)"


def _check_md_tables(report_path):
    """Markdown 表格对齐检查：连续 | 行内 pipe 数必须与表头一致。返回错位描述或 None。"""
    lines = open(report_path, encoding="utf-8", errors="replace").read().splitlines()
    block, start = [], 0
    for i, ln in enumerate(lines + [""]):
        if ln.lstrip().startswith("|"):
            if not block:
                start = i
            block.append(ln)
            continue
        if block:
            counts = [row.replace("\\|", "").count("|") for row in block]
            if len(set(counts)) > 1:
                return "表错位 @L%d：pipe 数 %s 不一致" % (start + 1, sorted(set(counts)))
            block = []
    return None


def check_report(task_dir, profile):
    if profile != "bioinfo":
        return True, "engineering profile 跳过 report_check"
    rp = os.path.join(task_dir, "report.md")
    hp = os.path.join(task_dir, "results", "report.html")
    if not os.path.isfile(rp):
        return False, "report.md 不存在"
    if not os.path.isfile(hp) or os.path.getsize(hp) == 0:
        return False, "results/report.html 不存在或空（ws_report.sh 渲染）"
    mis = _check_md_tables(rp)
    if mis:
        return False, "report.md %s（见 WARN 必须回改，不带病交付）" % mis
    return True, "report ok"


def check_acceptance(task_dir):
    ap = os.path.join(task_dir, "ACCEPTANCE.md")
    if not os.path.isfile(ap) or os.path.getsize(ap) == 0:
        return False, "ACCEPTANCE.md 不存在或空（ws_acceptance.py 生成）"
    has_fig = False
    for root, dirs, files in os.walk(os.path.join(task_dir, "results")):
        dirs[:] = [d for d in dirs if d != "logs"]
        for f in files:
            if os.path.splitext(f)[1].lower() in FIGURE_EXT:
                has_fig = True
                break
        if has_fig:
            break
    if has_fig:
        text = open(ap, encoding="utf-8", errors="replace").read()
        if not re.search(r"视检|图检|视觉|读图|visual", text, re.I):
            return False, "含图任务但 ACCEPTANCE.md 无图视检结论（bio-reviewer 或人工填写）"
        # v3.7 修复（BUG-2）：模板默认值本身就含"图视检"字样，裸关键词必然自匹配——
        # 必须抽取结论行的值并拒绝占位符（PENDING/TODO/待填）。
        placeholder_re = re.compile(r"\b(?:PENDING|TODO|TBD)\b|待填|待补|未检", re.I)
        m = re.search(r"图视检结论[^：\n:]*[：:]\s*(.+)", text)
        if m:
            val = m.group(1).strip()
            if not val or len(val) < 4 or placeholder_re.search(val):
                return False, "图视检结论为占位/未回填（PENDING 不算通过——逐图读图后回填真实结论）"
        elif re.search(r"PENDING\s*[—\-–]", text, re.I):
            return False, "图视检结论为占位文本（PENDING）"
        # mid-work gate 行同为模板 PENDING 默认值，一并拦截
        if re.search(r"(中途停顿|mid[- ]?work)[^\n]*\bPENDING\b", text, re.I):
            return False, "Mid-Work Gate 结论为占位文本（PENDING）——复核后回填"
    return True, "acceptance ok"


def _result_tables(task_dir):
    """收集 results/** 与 tables/ 下的表（排除 logs/、skip、run_manifest）。"""
    out = []
    bases = [os.path.join(task_dir, "results"), os.path.join(task_dir, "tables")]
    for base in bases:
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d != "logs"]
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext not in TABLE_EXT or f.endswith(".skip.txt") or f == "run_manifest.json":
                    continue
                out.append(os.path.join(root, f))
    return out


def check_evidence(task_dir, profile):
    """证据键硬校验（补齐封存 verifier 盲区）：报告中的 [表#rows=N] 锚点必须
    指向真实存在的 results/tables 表且行数一致；自由文本语义核验不做硬门禁。"""
    if profile != "bioinfo":
        return True, "engineering profile 跳过 evidence_check"
    rp = os.path.join(task_dir, "report.md")
    if not os.path.isfile(rp):
        return True, "无 report.md（跳过）"
    # v3.7 修复（BUG-6.4）：同名 basename 表不再静默覆盖——同时登记相对路径键，
    # 证据键可写 mouse/qc.summary.tsv 精确定位；裸 basename 命中多条时报错提示补子路径
    # v3.7（Step0.1）：补登记去 results//tables/ 前缀的子路径键，使
    # [rat/qc.tsv#rows=4] 与 [results/rat/qc.tsv#rows=4] 两种写法均可精确命中
    tables = {}
    for p in _result_tables(task_dir):
        rel = os.path.relpath(p, task_dir).replace(os.sep, "/")
        tables.setdefault(os.path.basename(p), []).append(p)
        tables.setdefault(rel, []).append(p)
        stripped = re.sub(r"^(?:results|tables)/", "", rel)
        if stripped != rel and stripped != os.path.basename(p):
            tables.setdefault(stripped, []).append(p)  # 与 basename 同名时勿重复登记
    text = open(rp, encoding="utf-8", errors="replace").read()
    keys = EVIDENCE_KEY_RE.findall(text)
    fails = []
    for name, attrs in keys:
        base = os.path.basename(name)
        # v3.7 修复（Step0.1）：显式子路径（name != base）禁回退 basename——
        # 防多物种同名表 results/mouse/qc.tsv vs results/rat/qc.tsv 静默错拿 walk 序第一张
        cands = tables.get(name)
        if not cands and name == base:
            cands = tables.get(base) or []
        if not cands:
            fails.append("证据表不存在: %s" % name)
            continue
        if len(cands) > 1 and name == base:
            fails.append("证据表重名: %s（%d 张，证据键须写子路径如 %s）"
                         % (base, len(cands), cands[0][len(task_dir) + 1:]))
            continue
        fp = cands[0]
        m = re.search(r"rows=(\d+)", attrs)
        if m:
            with open(fp, encoding="utf-8", errors="replace") as fh:
                rows = sum(1 for ln in fh if ln.strip())
            data_rows = max(rows - 1, 0)  # 表头一行
            if int(m.group(1)) != data_rows:
                fails.append("%s rows=%s 与实际 %d 不符" % (name, m.group(1), data_rows))
    if fails:
        return False, "; ".join(fails[:4])
    return True, "evidence ok（%d 个证据键）" % len(keys)


def check_review(task_dir, profile, mode):
    if profile == "engineering":
        return True, "engineering profile 跳过 review_check"
    if not (profile == "bioinfo" and mode == "exploratory"):
        return True, "locked_skill / 非 bioinfo 冷审可选（跳过）"
    rp = os.path.join(state_dir(task_dir), "REVIEW_VERDICT.json")
    if not os.path.isfile(rp):
        return False, ("独立冷审裁决缺失：先由 bio-reviewer 只读冷审，"
                       "再 ws_gate.py record-review 落盘")
    try:
        verdict = json.load(open(rp, encoding="utf-8"))
    except Exception as e:
        return False, "REVIEW_VERDICT.json 解析失败：%s" % e
    if verdict.get("verdict") != "pass":
        return False, "冷审裁决 verdict=%s（非 pass）" % verdict.get("verdict")
    cur = scripts_fingerprint(task_dir)
    # v3.7 修复（BUG-6.4）：指纹强制比对——缺失或被改成 ""/null 也一律拒绝（防绕过）
    if verdict.get("scripts_sha256") != cur:
        return False, "冷审后 scripts/ 被改动（指纹不一致）——重新冷审或重跑 record-review"
    return True, "review ok（round=%s 指纹一致）" % verdict.get("round")


# ---------------- 子命令 ----------------

def _refuse_non_interactive():
    if os.environ.get("CODEBUDDY_SESSION_ID"):
        return "检测到 CODEBUDDY_SESSION_ID（Agent 派生进程）——approve 必须由用户在终端执行。"
    if not sys.stdin.isatty():
        return "approve 需要交互式 TTY 确认——请由用户在终端直接执行本命令。"
    return None


def cmd_approve(args):
    task_dir = os.path.abspath(args.task_dir)
    cpath = os.path.join(task_dir, "contract.yaml")
    deny = _refuse_non_interactive()
    if deny:
        print(json.dumps({"ok": False, "error": deny}, ensure_ascii=False))
        return 1
    st = state_dir(task_dir)
    receipt_p = os.path.join(st, ".contract_approved.json")
    if args.revoke:
        if os.path.isfile(receipt_p):
            os.remove(receipt_p)
            # v3.7 修复（BUG-6.2）：凭据作废的同时把 approved 翻回 false——否则解冻后
            # Agent 全量覆写修订契约时残留 approved: true 会被自批守卫拦死
            try:
                text = open(cpath, encoding="utf-8").read()
                new_text, n = re.subn(r"^approved:\s*(?:true|yes|1)(\s+#.*)?\s*$",
                                      "approved: false", text, count=1, flags=re.M)
                if n:
                    atomic_write_text(cpath, new_text)
            except Exception:
                pass
            print(json.dumps({"ok": True, "revoked": True,
                              "hint": "凭据已作废，契约解冻（approved 已翻回 false）；修订后重跑 approve 重批"},
                             ensure_ascii=False))
            return 0
        print(json.dumps({"ok": False, "error": "无批准凭据可作废"}, ensure_ascii=False))
        return 1
    if not os.path.isfile(cpath):
        print(json.dumps({"ok": False, "error": "contract.yaml 不存在"}, ensure_ascii=False))
        return 1
    return _approve_core(cpath, receipt_p)


def _approve_core(cpath, receipt_p):
    """approve 核心逻辑（可单测）：先翻转 approved（容忍行尾注释）→ 再算哈希 → 再写凭据。

    v3.7 修复（2026-12-10）：旧实现两 bug——正则 ^approved:\s*false\s*$ 不容忍行尾注释，
    模板契约静默翻不转且仍报 ok:true；哈希在翻转前计算，翻转成功后文件哈希必变，
    凭据与门禁现算哈希必不一致。CLI 入口的 TTY/会话烙印守卫不在此函数内。
    """
    text = open(cpath, encoding="utf-8").read()
    new_text, n = re.subn(r"^approved:\s*false(\s+#.*)?\s*$", "approved: true", text,
                          count=1, flags=re.M)
    flipped = bool(n)
    if flipped:
        atomic_write_text(cpath, new_text)
    elif not re.search(r"^approved:\s*true\b", text, flags=re.M):
        print(json.dumps({"ok": False, "error":
            "contract.yaml 未找到 approved: false/true 行，格式异常，请人工检查"},
            ensure_ascii=False))
        return 1
    csha = sha256_file(cpath)   # 翻转（或幂等）后现算哈希——与 check_contract 校验语义对齐
    atomic_write_json(receipt_p, {
        "approved": True, "approved_by": "user", "contract_sha256": csha,
        "approved_at": datetime.datetime.now().isoformat(timespec="seconds"),
    })
    print(json.dumps({"ok": True, "approved": True, "yaml_flipped": flipped,
                      "contract_sha256": csha, "receipt": receipt_p}, ensure_ascii=False))
    return 0


def cmd_record_review(args):
    task_dir = os.path.abspath(args.task_dir)
    raw = args.verdict_json
    if raw.startswith("@"):
        raw = open(raw[1:], encoding="utf-8").read()
    try:
        verdict = json.loads(raw)
        if not isinstance(verdict, dict):
            raise ValueError("verdict JSON 不是对象")
    except Exception as e:
        print(json.dumps({"ok": False, "error": "verdict-json 解析失败：%s" % e},
                         ensure_ascii=False))
        return 1
    if verdict.get("verdict") not in ("pass", "block"):
        print(json.dumps({"ok": False, "error": "verdict 必须为 pass|block"},
                         ensure_ascii=False))
        return 1
    payload = {
        "verdict": verdict["verdict"],
        "round": args.round,
        "scripts_sha256": scripts_fingerprint(task_dir),
        "recorded_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "raw": verdict,
    }
    atomic_write_json(os.path.join(state_dir(task_dir), "REVIEW_VERDICT.json"), payload)
    print(json.dumps({"ok": True, "verdict": payload["verdict"],
                      "scripts_sha256": payload["scripts_sha256"]}, ensure_ascii=False))
    return 0


# ---------------- 主命令 ----------------

def run_gate(args):
    task_dir = os.path.abspath(args.task_dir)
    if not os.path.isdir(task_dir):
        print(json.dumps({"ok": False, "error": "任务目录不存在：%s" % task_dir},
                         ensure_ascii=False))
        return 1
    mode = "exploratory"
    contract, _ = load_contract(task_dir)
    if isinstance(contract, dict) and contract.get("mode"):
        mode = str(contract["mode"])
    # v3.7 修复（BUG-6.3）：未显式传 --profile 时按 contract.yaml 的 profile 自动推断，
    # L1 engineering 任务不再被默认 bioinfo 误报缺 report.html
    profile = args.profile
    if profile is None and isinstance(contract, dict) and \
            contract.get("profile") in ("bioinfo", "engineering"):
        profile = contract["profile"]
    if profile is None:
        profile = "bioinfo"

    checks, failed = {}, []
    results = [
        ("meta_check", check_meta(task_dir)),
        ("contract_check", (True, "legacy 模式跳过 contract_check") if args.legacy
         else check_contract(task_dir, profile)),
        ("script_lint", check_script_lint(task_dir)),
        ("naming_lint", check_naming_lint(task_dir, profile)),
        ("report_check", check_report(task_dir, profile)),
        ("acceptance_check", check_acceptance(task_dir)),
        ("evidence_check", (True, "legacy 模式跳过 evidence_check") if args.legacy
         else check_evidence(task_dir, profile)),
        ("review_check", (True, "--skip-review 跳过") if args.skip_review
         else check_review(task_dir, profile, mode)),
    ]
    for name, (ok, msg) in results:
        checks[name] = {"ok": bool(ok), "msg": msg}
        if not ok:
            failed.append("%s: %s" % (name, msg))

    ok = not failed
    total = len(results)
    passed = sum(1 for _, (o, _) in results if o)
    receipt = {
        "ok": ok,
        "profile": profile,
        "mode": mode,
        "gate_score": round(passed / total, 3),
        "scripts_sha256": scripts_fingerprint(task_dir),
        "review_sha256": None,
        "checks": checks,
        "failed_reasons": failed,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    rp = os.path.join(state_dir(task_dir), "REVIEW_VERDICT.json")
    if os.path.isfile(rp):
        try:
            receipt["review_sha256"] = json.load(open(rp, encoding="utf-8")).get("scripts_sha256")
        except Exception:
            pass
    atomic_write_json(os.path.join(state_dir(task_dir), ".gate_receipt.json"), receipt)
    print(json.dumps({"ok": ok, "gate_score": receipt["gate_score"],
                      "failed_reasons": failed,
                      "receipt": os.path.join(".ws_state", ".gate_receipt.json")},
                     ensure_ascii=False, indent=2))
    return 0 if ok else 1


def main():
    argv = sys.argv[1:]
    head = argv[0] if argv else ""

    if head in ("approve", "record-review"):
        ap = argparse.ArgumentParser(description="Workspace unified gate (v3.6)")
        sub = ap.add_subparsers(dest="cmd", required=True)

        pa = sub.add_parser("approve", help="用户拍板：签发契约批准凭据（终端执行）")
        pa.add_argument("--task-dir", required=True)
        pa.add_argument("--revoke", action="store_true", help="作废批准凭据（契约解冻）")

        pr = sub.add_parser("record-review", help="落盘只读冷审裁决（绑定 scripts_sha256）")
        pr.add_argument("--task-dir", required=True)
        pr.add_argument("--round", type=int, default=1)
        pr.add_argument("--verdict-json", required=True, help="JSON 字符串或 @file")

        args = ap.parse_args(argv)
        if args.cmd == "approve":
            return cmd_approve(args)
        return cmd_record_review(args)

    # 主命令形态：ws_gate.py --task-dir <dir> [--profile ...] [--legacy] [--skip-review]
    ap2 = argparse.ArgumentParser(description="Workspace unified gate (v3.6)")
    ap2.add_argument("--task-dir", required=True)
    ap2.add_argument("--profile", default=None, choices=["bioinfo", "engineering"])
    ap2.add_argument("--legacy", action="store_true", help="历史任务：跳过 contract/evidence 检查")
    ap2.add_argument("--skip-review", action="store_true", help="跳过冷审裁决校验（免费预检）")
    return run_gate(ap2.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
