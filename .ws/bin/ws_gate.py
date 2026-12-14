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
      九项确定性检查 → .ws_state/.gate_receipt.json（兼容读旧任务根）。
  preapprove add|list|remove — EAL 选项 B 分级预授权台账维护（用户终端执行，
      Agent 禁改 .ws/preapprove.yaml；契约 preapprove_ref 命中台账 → check_contract
      免逐卡 approve，走 .contract_preapproved.json 独立回执，不伪造 approve 凭据）。

检查项：meta / contract(approve 凭据哈希) / script_lint / naming_lint /
report(双视图+表格对齐) / images_sanity(PIL 图完整性) / acceptance(图任务视检结论) /
evidence(证据键硬校验) / review。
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
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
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


def _preapprove_ledger_path(ws_root=None):
    return os.path.join(ws_root or WS_ROOT, ".ws", "preapprove.yaml")


def _load_preapprove_ledger(ws_root=None):
    """加载预授权台账（用户所有，此处纯只读）。返回 (dict, None) 或 (None, 错误消息)。"""
    root = ws_root or WS_ROOT
    p = _preapprove_ledger_path(root)
    if not os.path.isfile(p):
        return None, "预授权台账 %s 不存在（须由用户创建/维护）" % os.path.relpath(p, root)
    try:
        import yaml
        with open(p, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except Exception as e:
        return None, "预授权台账解析失败：%s" % e
    if not isinstance(data, dict):
        return None, "预授权台账顶层必须是映射"
    data.setdefault("entries", [])
    if not isinstance(data["entries"], list):
        return None, "预授权台账 entries 必须是列表"
    return data, None


def _preapprove_usage_count(entry_id, ws_root=None):
    """统计台账条目已预授权的不同任务数（usage 记录由 gate 写入 .ws/preapprove_usage.jsonl）。"""
    p = os.path.join(ws_root or WS_ROOT, ".ws", "preapprove_usage.jsonl")
    seen = set()
    try:
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("entry_id") == entry_id and rec.get("task_id"):
                    seen.add(str(rec["task_id"]))
    except FileNotFoundError:
        pass
    except Exception as e:
        sys.stderr.write("[ws_gate] preapprove usage read fail-open: %s\n" % e)
    return seen


def _record_preapprove_usage(entry_id, task_id, contract_sha256, ws_root=None):
    """追加预授权使用记录（fail-open：写失败不阻断门禁，仅 stderr）。"""
    p = os.path.join(ws_root or WS_ROOT, ".ws", "preapprove_usage.jsonl")
    rec = {"entry_id": entry_id, "task_id": task_id,
           "contract_sha256": contract_sha256,
           "at": datetime.datetime.now().isoformat(timespec="seconds")}
    try:
        import tempfile as _tf
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        try:
            with open(p, "a", encoding="utf-8") as fh:
                fh.write(line)
        except FileNotFoundError:
            fd, tmp = _tf.mkstemp(dir=os.path.dirname(p), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(line)
            os.replace(tmp, p)
    except Exception as e:
        sys.stderr.write("[ws_gate] preapprove usage append fail-open: %s\n" % e)


def _is_same_or_below(path, root):
    p = os.path.realpath(path)
    r = os.path.realpath(root)
    return p == r or p.startswith(r + os.sep)


def _resolve_safe_ws_root(task_dir, ws_root=None):
    """解析预授权台账根目录并强制沙箱隔离（VER-01 安全守卫）。
    - 未指定外部 root 或与真实 WS_ROOT 同一目录 → 返回 (WS_ROOT, None)；
    - 指定了外部 ws_root（参数或 WS_GATE_WS_ROOT）→ 仅允许用于完全隔离的沙箱测试，
      必须同时满足：
        ① task_dir 不在真实 WS_ROOT 之下（禁止外部台账覆盖真实工作区任务）；
        ② task_dir 严格位于外部 custom_ws_root 之下（任务归属该沙箱根）；
        ③ 真实 WS_ROOT 不在 custom_ws_root 之下（禁止传 / 或 /data 等祖先目录作伪根）。
    """
    raw_custom = ws_root or os.environ.get("WS_GATE_WS_ROOT") or None
    real_ws = os.path.realpath(WS_ROOT)
    if not raw_custom:
        return WS_ROOT, None
    real_custom = os.path.realpath(raw_custom)
    if real_custom == real_ws:
        return WS_ROOT, None
    real_task = os.path.realpath(task_dir)
    if _is_same_or_below(real_task, real_ws) \
            or not _is_same_or_below(real_task, real_custom) \
            or _is_same_or_below(real_ws, real_custom):
        return None, ("安全拦截：禁止为真实工作区任务或越界目录指定外部 "
                      "ws_root/WS_GATE_WS_ROOT 覆盖预授权台账")
    return raw_custom, None


def _check_preapprove(task_dir, contract, cpath, ref, st,
                      write_receipt=True, ws_root=None):
    """EAL 选项 B：预授权台账匹配分支。命中 → 视 write_receipt 决定是否写独立预授权回执；
    未命中 → 明确原因（回落 approve）。
    write_receipt=False（只读探测，供 ws_flow next / check-approval --dry-run）：
    全量校验通过立即返回，绝不新建 .contract_preapproved.json、绝不追加 usage。"""
    safe_root, root_err = _resolve_safe_ws_root(task_dir, ws_root)
    if root_err:
        return False, root_err
    ledger, err = _load_preapprove_ledger(safe_root)
    if ledger is None:
        return False, "预授权引用 preapprove_ref=%s 校验失败：%s（可改走 ws_gate.py approve）" % (ref, err)
    entry = None
    for e in ledger["entries"]:
        if isinstance(e, dict) and str(e.get("id") or "").strip() == ref:
            entry = e
            break
    if entry is None:
        return False, ("预授权引用 preapprove_ref=%s 在台账中不存在（可用条目：%s）。"
                       "请用户在终端维护台账或改走 ws_gate.py approve"
                       % (ref, ", ".join(str(e.get("id")) for e in ledger["entries"] if isinstance(e, dict)) or "无"))
    today = datetime.date.today()
    exp_raw = entry.get("expires_at")
    if exp_raw is None:
        created = entry.get("created_at")
        try:
            base = datetime.date.fromisoformat(str(created)[:10]) if created else today
            exp = base + datetime.timedelta(days=int(ledger.get("default_expiry_days") or 90))
        except Exception:
            return False, "预授权条目 %s 缺有效 expires_at/created_at，视为未授权（改走 approve）" % ref
    else:
        try:
            exp = datetime.date.fromisoformat(str(exp_raw)[:10])
        except Exception:
            return False, "预授权条目 %s expires_at 格式非法（须 YYYY-MM-DD）" % ref
    if today > exp:
        return False, "预授权条目 %s 已过期（expires_at=%s）。请用户续期或改走 ws_gate.py approve" % (ref, exp)
    eprof = str(entry.get("profile") or "any").strip().lower()
    if eprof not in ("any", str(contract.get("profile") or "").strip().lower()):
        return False, ("预授权条目 %s 限定 profile=%s，与契约 profile=%s 不匹配"
                       % (ref, eprof, contract.get("profile")))
    emode = str(entry.get("mode") or "any").strip().lower()
    if emode not in ("any", str(contract.get("mode") or "").strip().lower()):
        return False, ("预授权条目 %s 限定 mode=%s，与契约 mode=%s 不匹配"
                       % (ref, emode, contract.get("mode")))
    pat = str(entry.get("slug_pattern") or "").strip()
    if pat:
        try:
            if not re.match(pat, os.path.basename(task_dir.rstrip(os.sep))):
                return False, ("预授权条目 %s slug_pattern=%s 不匹配任务 %s"
                               % (ref, pat, os.path.basename(task_dir.rstrip(os.sep))))
        except re.error as e:
            return False, "预授权条目 %s slug_pattern 正则非法：%s" % (ref, e)
    max_uses = int(entry.get("max_uses") or 0)
    tid = os.path.basename(task_dir.rstrip(os.sep))
    if max_uses > 0:
        used = _preapprove_usage_count(ref, safe_root)
        if tid not in used and len(used) >= max_uses:
            return False, ("预授权条目 %s 已达次数上限（max_uses=%d，已用 %d 个任务）。"
                           "请用户上调/续期或改走逐卡 approve" % (ref, max_uses, len(used)))
    # R-05（EAL v2）：已签发预授权回执防篡改校验——哈希或条目不一致一律拒绝（引导 --revoke 重审）；
    # 完全一致时幂等放行，不覆写回执、不重复追加 usage 记录。
    csha = sha256_file(cpath)
    receipt_path = os.path.join(st, ".contract_preapproved.json")
    if os.path.isfile(receipt_path):
        try:
            with open(receipt_path, encoding="utf-8") as fh:
                existing = json.load(fh)
        except Exception:
            existing = None
        if isinstance(existing, dict):
            if existing.get("contract_sha256") != csha or \
                    str(existing.get("entry_id") or "") != ref:
                return False, ("contract.yaml 哈希或 preapprove_ref 与已签发预授权凭据不一致"
                               "（疑似批准后篡改）。请用户终端执行 ws_gate.py approve --revoke 后重审。")
            return True, ("contract ok（预授权命中：%s，expires=%s；幂等复验不覆写凭据）"
                          % (ref, existing.get("expires_at")))
    if not write_receipt:
        return True, ("contract ok（预授权命中：%s，expires=%s；dry-run 只读探测，未落凭据）"
                      % (ref, exp.isoformat()))
    atomic_write_json(receipt_path, {
        "preapproved": True, "entry_id": ref, "task_id": tid,
        "profile": contract.get("profile"), "mode": contract.get("mode"),
        "expires_at": exp.isoformat(), "contract_sha256": csha,
        "checked_at": datetime.datetime.now().isoformat(timespec="seconds"),
    })
    _record_preapprove_usage(ref, tid, csha, safe_root)
    return True, "contract ok（预授权命中：%s，expires=%s；approved 凭据路径不涉及）" % (ref, exp.isoformat())


def check_contract_approval(task_dir, write_receipt=True, ws_root=None):
    """双轨契约授权统一校验（PA-GAP-01/02 修复）：
    分支 A：approved: true → 必须存在 .contract_approved.json 且 contract_sha256 一致
            （封死伪 {} 凭据与批准后篡改）；
    分支 B：approved 非 true → preapprove_ref 命中只读台账（write_receipt=False 时
            只探测不落凭据；True 时签发 .contract_preapproved.json 触发执行期冻结）。
    返回 (ok, msg, info)；info = {mode, entry_id, receipt, contract, cpath}。"""
    contract, cpath = load_contract(task_dir)
    info = {"mode": None, "entry_id": None, "receipt": None,
            "contract": contract, "cpath": cpath}
    # VER-01：入口先行边界校验——非空外部 ws_root/WS_GATE_WS_ROOT 时，
    # 对任何分支（含契约缺失）都第一时间拒绝跨区伪造，再进入常规流程
    if ws_root or os.environ.get("WS_GATE_WS_ROOT"):
        _entry_safe, entry_err = _resolve_safe_ws_root(task_dir, ws_root)
        if entry_err:
            return False, entry_err, info
    if contract is None:
        return False, "contract.yaml 不存在（模板 .ws/templates/contract.yaml.tmpl）", info
    st = state_dir(task_dir)
    if contract.get("approved") is True:
        receipt_p = os.path.join(st, ".contract_approved.json")
        if not os.path.isfile(receipt_p):
            return False, ("approved: true 但批准凭据 .ws_state/.contract_approved.json "
                           "不存在（须用户终端执行 approve，禁止手写凭据）"), info
        try:
            with open(receipt_p, encoding="utf-8") as fh:
                receipt = json.load(fh)
        except Exception as e:
            return False, "批准凭据解析失败：%s" % e, info
        if not isinstance(receipt, dict) or \
                receipt.get("contract_sha256") != sha256_file(cpath):
            return False, ("contract.yaml 哈希与批准凭据不一致（批准后契约被改动或凭据被伪造）。"
                           "修订流程：ws_gate.py approve --revoke → 改契约 → 重跑 approve 重批。"), info
        info["mode"] = "user_approve"
        info["receipt"] = receipt_p
        return True, "contract ok（user_approve：approved + 凭据哈希一致）", info
    ref = str(contract.get("preapprove_ref") or "").strip()
    if not ref:
        return False, ("contract.yaml approved != true（须经用户 ws_gate.py approve 批准；"
                       "例行类任务可由用户在 .ws/preapprove.yaml 台账登记预授权并在此契约登记 preapprove_ref）"), info
    ok_p, msg_p = _check_preapprove(task_dir, contract, cpath, ref, st,
                                    write_receipt=write_receipt, ws_root=ws_root)
    if not ok_p:
        return False, msg_p, info
    info["mode"] = "preapprove"
    info["entry_id"] = ref
    if write_receipt:
        info["receipt"] = os.path.join(st, ".contract_preapproved.json")
    return True, msg_p, info


def check_contract(task_dir, profile):
    # v3.7 修复（BUG-6.3）：engineering 不再整项跳过——同样校验 approved + 凭据哈希 + 预期产物
    # PA-GAP-02：授权判定复用 check_contract_approval（双轨 + 哈希核验），本函数只保留
    # R-03 expected_outputs 存在性/非空校验（收尾全量门禁语义 100% 保留）
    ok_a, msg_a, info = check_contract_approval(task_dir, write_receipt=True)
    if not ok_a:
        return False, msg_a
    contract = info["contract"] or {}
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
    return True, "contract ok（%s + %d 个预期产物）" % (msg_a, len(outs))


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
    if not os.path.isfile(rp):
        return False, "report.md 不存在"
    # FIX-P0-02：双视图——①有 report_spec.yaml（声明式交付）时 delivery/report.html
    # 为强制唯一校验目标；②否则 delivery/ 优先、results/ 回退。
    # 两种分支都绝不向 results/ 回写镜像（守护 results/ SHA 不变断言，SYS-G9）。
    spec_p = os.path.join(task_dir, "report_spec.yaml")
    dp = os.path.join(task_dir, "delivery", "report.html")
    if os.path.isfile(spec_p):
        if not os.path.isfile(dp) or os.path.getsize(dp) == 0:
            return False, ("report_spec.yaml 存在但 delivery/report.html 缺失或空"
                           "（ws_delivery_build.py 渲染声明式交付）")
        html_p = dp
    elif os.path.isfile(dp) and os.path.getsize(dp) > 0:
        html_p = dp
    else:
        hp = os.path.join(task_dir, "results", "report.html")
        if not os.path.isfile(hp) or os.path.getsize(hp) == 0:
            return False, "delivery/report.html 与 results/report.html 均缺失或空"
        html_p = hp
    mis = _check_md_tables(rp)
    if mis:
        return False, "report.md %s（见 WARN 必须回改，不带病交付）" % mis
    return True, "report ok（视图：%s）" % os.path.relpath(html_p, task_dir)


def _check_images_sanity(task_dir):
    """FIX-P1-05：交付图完整性硬校验（results/ 与 delivery/ 下全部 PNG/JPG）。
    有 Pillow：verify() 完整性 + 尺寸 >= 10 + convert("RGB").getextrema()
    非纯单色空白图；无 Pillow 环境 fail-open：仅校验魔数头（PNG/JPEG）
    与最小字节门槛。返回 (ok, msg)。"""
    try:
        from PIL import Image  # noqa: F401
        have_pil = True
    except Exception:
        have_pil = False
    problems, seen = [], 0
    for sub in ("results", "delivery"):
        base = os.path.join(task_dir, sub)
        if not os.path.isdir(base):
            continue
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d != "logs"]
            for f in sorted(files):
                ext = os.path.splitext(f)[1].lower()
                if ext not in (".png", ".jpg", ".jpeg"):
                    continue
                fp = os.path.join(dirpath, f)
                rel = os.path.relpath(fp, task_dir)
                seen += 1
                try:
                    size = os.path.getsize(fp)
                except OSError as e:
                    problems.append("%s: 不可读（%s）" % (rel, e))
                    continue
                if size == 0:
                    problems.append("%s: 空文件（0 字节）" % rel)
                    continue
                if have_pil:
                    try:
                        with Image.open(fp) as im:
                            im.verify()
                        # verify() 后文件指针失效，重开取像素与尺寸
                        with Image.open(fp) as im:
                            w, h = im.size
                            if w < 10 or h < 10:
                                problems.append("%s: 尺寸 %dx%d 低于最小 10x10" % (rel, w, h))
                                continue
                            extrema = im.convert("RGB").getextrema()
                            if all(lo == hi for lo, hi in extrema):
                                problems.append("%s: 纯单色空白图（%dx%d）" % (rel, w, h))
                    except Exception as e:
                        problems.append("%s: 图像损坏或不可解码（%s）" % (rel, e))
                else:
                    try:
                        with open(fp, "rb") as fh:
                            head = fh.read(8)
                    except OSError as e:
                        problems.append("%s: 不可读（%s）" % (rel, e))
                        continue
                    magic_ok = head.startswith(b"\x89PNG") or head.startswith(b"\xff\xd8\xff")
                    if not magic_ok:
                        problems.append("%s: 魔数头异常（疑似损坏或伪装扩展名）" % rel)
                    elif size < 200:
                        problems.append("%s: 仅 %d 字节，低于可信图最小门槛" % (rel, size))
    if not seen:
        return True, "无 PNG/JPG 交付图（跳过）"
    if problems:
        tail = "（共 %d 处）" % len(problems) if len(problems) > 1 else ""
        return False, "; ".join(problems[:4]) + tail
    return True, "images ok（%d 张，%s）" % (seen, "PIL" if have_pil else "magic-only fail-open")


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
    with open(rp, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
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
        with open(rp, encoding="utf-8") as fh:
            verdict = json.load(fh)
    except Exception as e:
        return False, "REVIEW_VERDICT.json 解析失败：%s" % e
    if verdict.get("verdict") != "pass":
        return False, "冷审裁决 verdict=%s（非 pass）" % verdict.get("verdict")
    cur = scripts_fingerprint(task_dir)
    # v3.7 修复（BUG-6.4）：指纹强制比对——缺失或被改成 ""/null 也一律拒绝（防绕过）
    if verdict.get("scripts_sha256") != cur:
        return False, "冷审后 scripts/ 被改动（指纹不一致）——重新冷审或重跑 record-review"
    # R-02（EAL v2）：record-review 将原裁决包进 payload["raw"]，四项强校验必须解包读取；
    # 顶层仅保证 verdict/round/指纹。VISUAL_UNVERIFIED 收紧为冒号形式，避免否定句文本误伤。
    raw = verdict.get("raw") if isinstance(verdict.get("raw"), dict) else verdict
    blob = json.dumps(verdict, ensure_ascii=False)
    if "VISUAL_UNVERIFIED:" in blob:
        return False, ("冷审含 VISUAL_UNVERIFIED（无看图证据）——"
                       "禁止凭代码猜图过关，须由多模态 Reviewer 重新冷审")
    crit = raw.get("scientific_critique")
    if not isinstance(crit, dict) or not any(
            isinstance(v, str) and v.strip() for v in crit.values()):
        return False, "scientific_critique 缺失或全空（魔鬼代言人质疑为模式A必答项）"
    bc = raw.get("block_category")
    # FIX-P0-01：EAL 归因必填且必须落在 7 值枚举内（与 ws_flow advance / schemas 同源）
    BLOCK_CATEGORIES = ("none", "recipe_premise_mismatch", "method_failed",
                        "coding_bug", "visual_issue", "env_oom", "other")
    if not isinstance(bc, str) or not bc.strip():
        return False, "block_category 缺失（EAL 归因必填：%s）" % "|".join(BLOCK_CATEGORIES)
    if bc.strip().lower() not in BLOCK_CATEGORIES:
        return False, ("block_category 非法值 %r（7 值枚举：%s）"
                       % (bc, "|".join(BLOCK_CATEGORIES)))
    if verdict.get("verdict") == "pass" and str(bc).strip().lower() != "none":
        return False, ("pass 裁决的 block_category 必须为 none（与 stage_report.md 枚举一致；"
                       "当前为 %s——打回归因请提交 block 裁决）" % bc)
    checked = raw.get("visual_assets_checked")
    imgs = []
    root = os.path.join(task_dir, "results")
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if f.lower().endswith((".png", ".jpg", ".jpeg")):
                imgs.append(os.path.relpath(os.path.join(dirpath, f), task_dir))
    # 无图任务（len(imgs)==0）允许 visual_assets_checked 为空列表；有图必须逐张覆盖
    if not isinstance(checked, list):
        return False, "visual_assets_checked 缺失（必须列出亲看过的交付图；无图任务传 []）"
    if imgs and not checked:
        return False, ("results/ 有 %d 张交付图但 visual_assets_checked 为空——"
                       "全量图审漏图裁决不予通过" % len(imgs))
    norm_checked = [str(p).replace("\\", "/").lstrip("./") for p in checked]
    # FIX-P0-01：杜绝多物种同名图绕过——basename 短匹配仅当
    # ①该条 checked 不含 "/"（纯裸文件名）且 ②该 basename 在全 imgs 中唯一时放行；
    # 其余一律按 POSIX 相对路径精确比对（含 endsWith 兼容前缀目录写法）
    from collections import Counter as _Counter
    _bn_count = _Counter(os.path.basename(rel) for rel in imgs)
    def _covered(rel):
        base = os.path.basename(rel)
        for c in norm_checked:
            if c == rel or c.endswith("/" + rel):
                return True
            if "/" not in c and c == base and _bn_count.get(base, 0) == 1:
                return True
        return False
    missing = [rel for rel in imgs if not _covered(rel)]
    if missing:
        return False, ("visual_assets_checked 未覆盖 %d 张交付图（示例：%s）——"
                       "全量图审漏图裁决不予通过" % (len(missing), "; ".join(missing[:3])))
    return True, ("review ok（round=%s 指纹一致；VISUAL_UNVERIFIED/critique/"
                  "block_category/全图覆盖 %d 张 均过）"
                  % (verdict.get("round"), len(imgs)))


# ---------------- 子命令 ----------------

def _refuse_non_interactive():
    # R-04（EAL v2）：遍历 host.session_env_vars（含 ANTIGRAVITY_CONVERSATION_ID 等），
    # 不再只认 CODEBUDDY_SESSION_ID 单一烙印；配置缺失时回落双默认。
    env_vars = None
    try:
        import ws_config as _wscfg
        env_vars = _wscfg.get("host.session_env_vars", default=None)
    except Exception:
        env_vars = None
    if not env_vars:
        env_vars = ["CODEBUDDY_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID"]
    for _env in env_vars:
        if os.environ.get(str(_env)):
            return ("检测到 %s（Agent 派生进程）——approve 必须由用户在终端执行。" % _env)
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
        # GAP-01（EAL v2 复核 2026-12-13）：两凭据独立检查——纯预授权任务只有
        # .contract_preapproved.json，此前嵌套在 isfile(receipt_p) 内导致 revoke
        # 返回"无批准凭据可作废"、预授权契约死锁。任一删除即视为成功。
        revoked_files = []
        for _cred in (receipt_p,
                      os.path.join(st, ".contract_preapproved.json")):
            if os.path.isfile(_cred):
                os.remove(_cred)
                revoked_files.append(os.path.basename(_cred))
        if revoked_files:
            # v3.7 修复（BUG-6.2）：凭据作废的同时把 approved 翻回 false——否则解冻后
            # Agent 全量覆写修订契约时残留 approved: true 会被自批守卫拦死
            try:
                with open(cpath, encoding="utf-8") as fh:
                    text = fh.read()
                new_text, n = re.subn(r"^approved:\s*(?:true|yes|1)(\s+#.*)?\s*$",
                                      "approved: false", text, count=1, flags=re.M)
                if n:
                    atomic_write_text(cpath, new_text)
            except Exception:
                pass
            print(json.dumps({"ok": True, "revoked": True,
                              "revoked_files": revoked_files,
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
    with open(cpath, encoding="utf-8") as fh:
        text = fh.read()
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


LEDGER_HEADER = """# .ws/preapprove.yaml — 分级预授权台账（EAL 选项 B）
# 所有权：用户。Agent 禁改本文件（契约红线）；仅经用户在终端执行
#   ws_gate.py preapprove add/list/remove
# 或用户手工编辑落盘。条目字段：id / profile(any|engineering|bioinfo) /
#   mode(any|exploratory|locked_skill) / slug_pattern(正则) / max_uses(0=不限) /
#   expires_at(YYYY-MM-DD，缺省=created_at+default_expiry_days) / created_at / note
# 预授权不豁免 global-safety 高危命令红线（rm -rf/chmod/覆盖数据/重活/批量替换仍逐条确认）。
"""


def _dump_preapprove_ledger(data):
    """整表原子重写台账（仅 preapprove 子命令在用户终端调用）。保留头注释。"""
    import yaml
    body = yaml.safe_dump(
        {"default_expiry_days": data.get("default_expiry_days", 90),
         "entries": data.get("entries", [])},
        allow_unicode=True, sort_keys=False)
    atomic_write_text(_preapprove_ledger_path(), LEDGER_HEADER + body)


def cmd_preapprove(args):
    deny = _refuse_non_interactive()
    if deny:
        deny = deny.replace("approve", "preapprove")
        print(json.dumps({"ok": False, "error": deny}, ensure_ascii=False))
        return 1
    ledger, err = _load_preapprove_ledger()
    if ledger is None:
        # 台账不存在时 add 需要可创建：初始化骨架（条目仍只能由 add 逐条写入）
        if args.pre_cmd == "add":
            ledger = {"default_expiry_days": 90, "entries": []}
        else:
            print(json.dumps({"ok": False, "error": err}, ensure_ascii=False))
            return 1
    entries = ledger.setdefault("entries", [])
    if args.pre_cmd == "add":
        if not str(args.id or "").strip():
            print(json.dumps({"ok": False, "error": "--id 必填（台账条目引用名）"}, ensure_ascii=False))
            return 1
        eid = str(args.id).strip()
        entry = {"id": eid,
                 "profile": args.profile or "any",
                 "mode": args.mode or "any",
                 "slug_pattern": args.slug_pattern or "",
                 "max_uses": int(args.max_uses or 0),
                 "note": args.note or ""}
        entries[:] = [e for e in entries if not (isinstance(e, dict) and e.get("id") == eid)]
        entries.append(entry)
        if not entry["note"]:
            entry["note"] = "(无)"
        if not entry["slug_pattern"]:
            entry["slug_pattern"] = "(不限)"
        days = int(args.expiry_days or ledger.get("default_expiry_days") or 90)
        today = datetime.date.today()
        entry["created_at"] = today.isoformat()
        entry["expires_at"] = (today + datetime.timedelta(days=days)).isoformat()
        entry["slug_pattern"] = "" if entry["slug_pattern"] == "(不限)" else entry["slug_pattern"]
        _dump_preapprove_ledger(ledger)
        print(json.dumps({"ok": True, "action": "add", "entry": entry,
                          "ledger": os.path.relpath(_preapprove_ledger_path(), WS_ROOT)},
                         ensure_ascii=False))
        return 0
    if args.pre_cmd == "remove":
        eid = str(args.id or "").strip()
        before = len(entries)
        entries[:] = [e for e in entries if not (isinstance(e, dict) and e.get("id") == eid)]
        if len(entries) == before:
            print(json.dumps({"ok": False, "error": "台账中不存在 id=%s 的条目" % eid},
                             ensure_ascii=False))
            return 1
        _dump_preapprove_ledger(ledger)
        print(json.dumps({"ok": True, "action": "remove", "removed": eid}, ensure_ascii=False))
        return 0
    # list
    print(json.dumps({"ok": True, "default_expiry_days": ledger.get("default_expiry_days", 90),
                      "entries": entries}, ensure_ascii=False, indent=2))
    return 0


def _pa_slug(task_id):
    """任务模式归一：去 8 位日期前缀与 -vN 返工尾缀。"""
    slug = re.sub(r"^\d{8}_", "", task_id)
    slug = re.sub(r"-v\d+$", "", slug)
    return slug or task_id


def cmd_preapprove_suggest(args):
    """只读盘点：同模式（slug 归一后）任务成功完成 >=min_pass 次 → 输出预授权候选与 ready add 命令行。

    Agent 可直调（无 TTY 门槛、零写入）；台账仍仅用户终端可写。slug 覆盖判断与
    _check_preapprove 的 re.match 语义完全一致。任何读取异常 fail-open 放行空结果。
    """
    ws_root = os.path.abspath(args.ws_root) if getattr(args, "ws_root", None) else WS_ROOT
    min_pass = int(args.min_pass or 3)
    groups = {}
    scanned = 0
    for base in ("projects", "scratch"):
        basep = os.path.join(ws_root, base)
        if not os.path.isdir(basep):
            continue
        for dirpath, _dirs, files in os.walk(basep):
            if ".meta.yaml" not in files:
                continue
            scanned += 1
            try:
                mtext = open(os.path.join(dirpath, ".meta.yaml"), encoding="utf-8").read()
            except Exception:
                continue
            m = re.search(r"^status:\s*(\S+)", mtext, re.M)
            status = (m.group(1) if m else "").strip().lower()
            if status not in ("done", "delivered"):
                continue
            tid = os.path.basename(dirpath.rstrip(os.sep))
            g = groups.setdefault(_pa_slug(tid), {"tasks": [], "profiles": set(), "modes": set()})
            if tid not in g["tasks"]:   # 同 id 目录可能在 projects/ 与 scratch/ 双份，去重防计数虚高
                g["tasks"].append(tid)
            cpath = os.path.join(dirpath, "contract.yaml")
            if os.path.isfile(cpath):
                try:
                    with open(cpath, encoding="utf-8") as fh:
                        ctext = fh.read()
                    pm = re.search(r"^profile:\s*(\S+)", ctext, re.M)
                    if pm:
                        g["profiles"].add(pm.group(1).strip().strip("'\""))
                    mm = re.search(r"^mode:\s*(\S+)", ctext, re.M)
                    if mm:
                        g["modes"].add(mm.group(1).strip().strip("'\""))
                except Exception:
                    pass
    # 台账已覆盖判断（re.match on task_id，与 _check_preapprove 同语义）
    entries = []
    lp = os.path.join(ws_root, ".ws", "preapprove.yaml")
    if os.path.isfile(lp):
        try:
            import yaml as _yaml
            with open(lp, encoding="utf-8") as fh:
                d = _yaml.safe_load(fh.read())
            if isinstance(d, dict):
                entries = [e for e in (d.get("entries") or []) if isinstance(e, dict)]
        except Exception as e:
            sys.stderr.write("[ws_gate] preapprove suggest ledger read fail-open: %s\n" % e)

    def _covered(tid):
        for e in entries:
            pat = str(e.get("slug_pattern") or "").strip()
            if pat:
                try:
                    if re.match(pat, tid):
                        return True
                except re.error:
                    continue
        return False

    candidates = []
    for slug, g in sorted(groups.items()):
        ok_tasks = [t for t in g["tasks"] if not _covered(t)]
        if len(ok_tasks) < min_pass:
            continue
        profiles = {p for p in g["profiles"] if p}
        modes = {m for m in g["modes"] if m}
        prof = next(iter(profiles)) if len(profiles) == 1 else "any"
        mode = next(iter(modes)) if len(modes) == 1 else "any"
        pat = r"^\d{8}_%s(-v\d+)?$" % re.escape(slug)
        note = "auto-suggest: %d passed tasks: %s" % (len(ok_tasks), ",".join(ok_tasks))
        add_cmd = ("python3 .ws/bin/ws_gate.py preapprove add --id pa-%s --profile %s --mode %s "
                   "--slug-pattern \"%s\" --note \"%s\"" % (slug, prof, mode, pat, note))
        candidates.append({"slug": slug, "passed": len(ok_tasks), "task_ids": ok_tasks,
                           "suggest_profile": prof, "suggest_mode": mode,
                           "slug_pattern": pat, "add_command": add_cmd})
    print(json.dumps({"ok": True, "ws_root": ws_root, "scanned": scanned,
                      "min_pass": min_pass, "candidates": candidates},
                     ensure_ascii=False, indent=1))
    if candidates:
        sys.stderr.write("[ws_gate] preapprove suggest：%d 个候选。候选仅提示——台账仍须用户终端执行 add 落账。\n"
                         % len(candidates))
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
    # EAL Step5.6：block 时按 (task_id, outcome) 记账反例（fail-open，绝不影响 record-review 本身）
    if verdict.get("verdict") == "block":
        try:
            import subprocess
            bc = verdict.get("block_category")
            valid = ("recipe_premise_mismatch", "method_failed", "coding_bug",
                     "visual_issue", "env_oom", "other")
            reason = bc if bc in valid else "unknown"
            learn = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ws_learn.py")
            if os.path.isfile(learn):
                subprocess.run([sys.executable, learn, "record-usage",
                                "--task-dir", task_dir, "--outcome", "block",
                                "--reason-code", reason],
                               capture_output=True, text=True, timeout=120)
        except Exception as e:
            sys.stderr.write("[ws_gate] EAL record-usage fail-open: %s\n" % e)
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
        ("images_sanity_check", _check_images_sanity(task_dir) if profile == "bioinfo"
         else (True, "engineering profile 跳过 images_sanity")),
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
            with open(rp, encoding="utf-8") as fh:
                receipt["review_sha256"] = json.load(fh).get("scripts_sha256")
        except Exception:
            pass
    atomic_write_json(os.path.join(state_dir(task_dir), ".gate_receipt.json"), receipt)
    print(json.dumps({"ok": ok, "gate_score": receipt["gate_score"],
                      "failed_reasons": failed,
                      "receipt": os.path.join(".ws_state", ".gate_receipt.json")},
                     ensure_ascii=False, indent=2))
    return 0 if ok else 1


def cmd_check_approval(args):
    """PA-GAP-02：开工前授权前置门禁。依据用户已批准的只读台账或已签发批准凭据判定；
    绝不改 contract.yaml / .ws/preapprove.yaml，绝不签发 .contract_approved.json。
    --dry-run 只探测；默认（无 expected_outputs 时也可跑通）即刻签发预授权凭据触发契约冻结。"""
    task_dir = os.path.abspath(args.task_dir)
    # VER-01：入口先行边界校验——外部 ws_root/WS_GATE_WS_ROOT 对真实工作区任务一律拒绝
    safe_root, root_err = _resolve_safe_ws_root(task_dir, args.ws_root)
    if root_err:
        print(json.dumps({"ok": False, "mode": None, "entry_id": None,
                          "dry_run": bool(args.dry_run), "receipt": None,
                          "msg": root_err}, ensure_ascii=False))
        return 1
    ws_root = safe_root if safe_root != WS_ROOT else None
    ok, msg, info = check_contract_approval(
        task_dir, write_receipt=not args.dry_run, ws_root=ws_root)
    print(json.dumps({"ok": bool(ok), "mode": info.get("mode"),
                      "entry_id": info.get("entry_id"),
                      "dry_run": bool(args.dry_run),
                      "receipt": info.get("receipt"), "msg": msg},
                     ensure_ascii=False))
    return 0 if ok else 1


def main():
    argv = sys.argv[1:]
    head = argv[0] if argv else ""

    if head in ("approve", "record-review", "preapprove", "check-approval"):
        ap = argparse.ArgumentParser(description="Workspace unified gate (v3.6)")
        sub = ap.add_subparsers(dest="cmd", required=True)

        pa = sub.add_parser("approve", help="用户拍板：签发契约批准凭据（终端执行）")
        pa.add_argument("--task-dir", required=True)
        pa.add_argument("--revoke", action="store_true", help="作废批准凭据（契约解冻）")

        pc = sub.add_parser("check-approval",
                            help="双轨契约授权校验（PA-GAP-01/02：开工前签发预授权凭据/只读探测）")
        pc.add_argument("--task-dir", required=True)
        pc.add_argument("--dry-run", action="store_true",
                        help="只读探测：全量校验但不落 .contract_preapproved.json、不记 usage")
        pc.add_argument("--ws-root", default=None, help="覆盖工作区根（测试用；缺省=本工作区）")

        pr = sub.add_parser("record-review", help="落盘只读冷审裁决（绑定 scripts_sha256）")
        pr.add_argument("--task-dir", required=True)
        pr.add_argument("--round", type=int, default=1)
        pr.add_argument("--verdict-json", required=True, help="JSON 字符串或 @file")

        pp = sub.add_parser("preapprove", help="分级预授权台账维护（用户终端执行，Agent 禁改台账）")
        psub = pp.add_subparsers(dest="pre_cmd", required=True)
        p_add = psub.add_parser("add", help="新增/覆盖一条预授权")
        p_add.add_argument("--id", required=True, help="条目引用名（契约 preapprove_ref 指向）")
        p_add.add_argument("--profile", default="any", choices=["any", "engineering", "bioinfo"])
        p_add.add_argument("--mode", default="any", choices=["any", "exploratory", "locked_skill"])
        p_add.add_argument("--slug-pattern", default="", help="task_id 正则（空=不限）")
        p_add.add_argument("--max-uses", type=int, default=0, help="最大可预授权任务数（0=不限）")
        p_add.add_argument("--expiry-days", type=int, default=None, help="有效期天数（缺省=default_expiry_days）")
        p_add.add_argument("--note", default="", help="备注（预授权范围说明）")
        p_rm = psub.add_parser("remove", help="删除一条预授权")
        p_rm.add_argument("--id", required=True)
        psub.add_parser("list", help="列出全部预授权条目")
        p_sg = psub.add_parser("suggest", help="只读盘点同模式成功任务，输出预授权候选（Agent 可直调）")
        p_sg.add_argument("--min-pass", type=int, default=3, help="同模式成功任务阈值（默认 3）")
        p_sg.add_argument("--ws-root", default=None, help="覆盖工作区根（测试用；缺省=本工作区）")

        args = ap.parse_args(argv)
        if args.cmd == "approve":
            return cmd_approve(args)
        if args.cmd == "check-approval":
            return cmd_check_approval(args)
        if args.cmd == "preapprove":
            if args.pre_cmd == "suggest":
                return cmd_preapprove_suggest(args)
            return cmd_preapprove(args)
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
