#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ws_memory.py — MEMEX v4 经验记忆引擎（EAL Step1 底座）

EAL v4 关键变更（2026-12-11，docs/eal-self-learning-architecture-20261211.md Step1）：
1. 拆除 MemT-1.0 误衰减橡皮擦：同 scope 新旧经验触发词重叠不再自动衰减旧记忆
   memory_strength（overlap>0 即最高削 65% 会误杀互补经验，且越常用衰减越快）。
   仅保留 --erase-ids 显式替代归档 + 固定容量池淘汰 + 半衰期遗忘门。
2. 检索与统计分离：search 100% 纯只读（不再回写 .kb/memory/*.yaml）；
   hits / last_hit / applied_tasks 统一读写 .kb/.eal_usage.json
   （fcntl.flock + 临时文件 os.replace 原子落盘，只读文件系统静默 fail-open）；
   读取侧兼容旧 YAML 的 hits / retrieved_hits 字段，消除双轨分裂。
3. scope 归一化：kb.scope_aliases（ws_config）+ 内建默认在 add/search/list 自动映射，
   支持逗号分隔多 scope（如 cut_tag,global）。
4. 共享脱敏器 sanitize_text()：组织级批号/合同号正则改从 org.* 配置读取（单一事实源），
   供本脚本 add 反具象化校验与 ws_learn.py extract 配方脱敏共用。
"""
import argparse
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from ws_contract import emit_error, emit_success
from ws_meta import dump_simple_yaml, load_simple_yaml

MAX_ACTIVE_SLOTS_PER_SCOPE = 32
DEFAULT_HALF_LIFE_DAYS = 90.0

# 结构性泄漏模式（与组织无关，固定保留；R-13：日期正则收紧捕获 20261211_foo 类任务名、
# 路径正则补 /volume1/ 原始数据目录；WS_ROOT/HOME 动态模式由 structural_leak_patterns() 运行时补齐）
STRUCTURAL_LEAK_PATTERNS = [
    (r"(?<![0-9])202\d[-_]?\d{2}[-_]?\d{2}(?![0-9])", "Specific calendar date"),
    (r"/(?:projects|home|data|mnt|working_dir|volume1)/[A-Za-z0-9_./-]+", "Hardcoded filesystem path"),
    (r"\b(?:sample|Sample|SAMPLE)[-_]?\d+\b", "Task-specific sample identifier"),
]

# scope 归一化内建兜底（ws_config kb.scope_aliases 可覆盖/扩展；R-10：与实盘既有规范码对齐）
DEFAULT_SCOPE_ALIASES = {
    "cuttag": "cut_tag", "cut-tag": "cut_tag", "cut&tag": "cut_tag",
    "atac-seq": "atac", "atacseq": "atac",
    "chip-seq": "chip", "chipseq": "chip", "chip_seq": "chip",
    "rna-seq": "rnaseq", "sc-atac": "scatac",
    "workspace-harness": "harness", "data-report": "report",
}


def structural_leak_patterns() -> List[Tuple[str, str]]:
    """R-13：固定结构性模式 + 动态 WS_ROOT/HOME 路径模式（环境可移植）。"""
    pats: List[Tuple[str, str]] = list(STRUCTURAL_LEAK_PATTERNS)
    roots: List[str] = []
    try:
        import ws_config as _c
        roots.append(str(_c.WS_ROOT))
    except Exception:
        pass
    roots.append(os.path.expanduser("~"))
    seen: Set[str] = set()
    for r in roots:
        r = os.path.normpath(r)
        if r and r != "/" and r not in seen:
            seen.add(r)
            pats.append((re.escape(r) + r"/[A-Za-z0-9_./-]+", "Hardcoded filesystem path"))
    return pats


def _config_leak_patterns() -> List[Tuple[str, str]]:
    """组织级泄漏检测正则（单一事实源 = ws_config org.*）；fail-open 回落内建兜底。"""
    fallback = [r"\bXJYF-[A-Za-z0-9]+\b", r"\bHT\d{4,}\b", r"\bSP\d{6,}\b"]
    pats: List[str] = []
    try:
        import ws_config as _cfg
        for key in ("org.batch_id_regex", "org.contract_id_regex"):
            v = _cfg.get(key, default="")
            if v:
                pats.append(str(v))
        for p in (_cfg.get("org.contract_extract_patterns", default=[]) or []):
            p = str(p)
            if p and not p.startswith("^"):   # 锚定整行的提取模板不是泄漏检测器
                pats.append(p)
        for p in (_cfg.get("org.sanitize_extra_patterns", default=[]) or []):
            pats.append(str(p))
    except Exception:
        return [(p, "Org identifier") for p in fallback]
    if not pats:
        pats = fallback
    return [(p, "Org identifier") for p in pats]


def leak_patterns() -> List[Tuple[str, str]]:
    """组织级 + 结构性泄漏模式合并列表（add 校验与 extract 脱敏共用同一套）。"""
    return _config_leak_patterns() + structural_leak_patterns()


def sanitize_text(text: str) -> Tuple[str, List[str]]:
    """共享脱敏器：返回 (脱敏后文本, 命中描述列表)。

    ws_memory.add 用命中列表做反具象化拒绝校验；
    ws_learn.py extract 用脱敏文本生成 Recipe 配方卡（EAL Step1.3 共用约定）。
    """
    hits: List[str] = []
    clean = str(text)
    for pat, label in leak_patterns():
        try:
            m = re.search(pat, clean)
        except re.error:
            continue
        if m:
            hits.append(f"{label}: '{m.group(0)}'")
            clean = re.sub(pat, "[[REDACTED]]", clean)
    return clean, hits


def _scope_aliases() -> Dict[str, str]:
    try:
        import ws_config as _cfg
        v = _cfg.get("kb.scope_aliases", default=None)
        if isinstance(v, dict) and v:
            return {str(k).strip().lower(): str(val).strip().lower()
                    for k, val in v.items()}
    except Exception:
        pass
    return dict(DEFAULT_SCOPE_ALIASES)


def scope_set(scope: str) -> Set[str]:
    """把 scope 字符串（可逗号分隔多值）经 SCOPE_ALIASES 归一化为规范 token 集合。"""
    aliases = _scope_aliases()
    out: Set[str] = set()
    for part in str(scope or "").split(","):
        t = part.strip().lower()
        if t:
            out.add(aliases.get(t, t))
    return out


def scope_match(item_scope: str, query_scope: str) -> bool:
    """同义碎片化 scope 交集匹配（如 cuttag 经验可被 --scope cut_tag 命中）。"""
    return bool(scope_set(item_scope) & scope_set(query_scope))


def normalize_trigger(t: str) -> str:
    return re.sub(r"[-_\s]+", "", t.lower().strip())


def parse_triggers(v: Any) -> List[str]:
    """R-10：触发词公共解析——列表原样过滤空项；标量按逗号/分号/空白切分；
    统一跳过空查询，消除「标量 trigger 被逐字符迭代」的隐性缺陷。"""
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    # GAP-04：补中文分隔符（，；、）——原正则 ASCII 分号重复且漏中文标点
    return [t for t in re.split(r"[,;，；、\s]+", str(v)) if t.strip()]


def tokenize_terms(text: str) -> List[str]:
    """R-10：词面分词公共实现（英文 2+ 字符 token + 中文 2-gram），
    供 advise / env_skill_router 共用（原 router 私有实现收编至此单一事实源）。"""
    norm = re.sub(r"[-_/]", " ", str(text).lower())
    en_tokens = re.findall(r"[a-z0-9]{2,}", norm)
    zh_bigrams = [norm[i:i + 2] for i in range(len(norm) - 1)
                  if "\u4e00" <= norm[i] <= "\u9fff" and "\u4e00" <= norm[i + 1] <= "\u9fff"]
    return list(set(en_tokens + zh_bigrams))


def char_ngrams(text: str, n: int = 2) -> Set[str]:
    cleaned = re.sub(r"\s+", "", text.lower())
    if len(cleaned) < n:
        return {cleaned} if cleaned else set()
    return {cleaned[i:i + n] for i in range(len(cleaned) - n + 1)}


def jaccard_2gram(a: str, b: str) -> float:
    sa, sb = char_ngrams(a, 2), char_ngrams(b, 2)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def check_anti_concretization(trigger_list: List[str], content: str) -> List[str]:
    combined = " ".join(trigger_list) + " " + content
    violations: List[str] = []
    for pat, label in leak_patterns():
        m = re.search(pat, combined)
        if m:
            violations.append(f"Detected {label}: '{m.group(0)}'")
    return violations


def compute_memt_retention_energy(item: Dict[str, Any], now_ts: float) -> float:
    """仿 MemT-1.0 SGDN-2 计算条目的当前留存能量：结合初始强度、对称擦除衰减因子、半衰期遗忘门与反事实核验加成。"""
    created_ts = float(item.get("created_epoch", now_ts))
    age_days = max(0.0, (now_ts - created_ts) / 86400.0)
    half_life = float(item.get("half_life_days", DEFAULT_HALF_LIFE_DAYS))
    forget_gate_D = math.pow(2.0, -age_days / max(1.0, half_life))
    strength = float(item.get("memory_strength", 1.0))
    applied_cnt = len(item.get("applied_tasks") or [item.get("task")])
    cf_bonus = 1.35 if item.get("counterfactual_verified") else 1.0
    return round(strength * forget_gate_D * cf_bonus * (1.0 + 0.3 * applied_cnt), 4)


def apply_memt_eraser_and_capacity_cap(
    mem_dir: Path,
    superseded_dir: Path,
    scope: str,
    new_id: str,
    new_triggers: Set[str],
    erase_ids: List[str],
    max_slots: int = MAX_ACTIVE_SLOTS_PER_SCOPE,
) -> Dict[str, Any]:
    """
    EAL v4：仅保留 (1) --erase-ids 显式替代归档 与 (2) 固定容量池按留存能量淘汰。
    原 MemT-1.0"同 scope 触发词重叠即自动衰减旧记忆"的对称橡皮擦已拆除
    （overlap>0 即削 65% 会误杀互补经验）；半衰期遗忘门保留在检索能量计算中。
    """
    now_ts = time.time()
    erased_list: List[str] = []
    attenuated_list: List[str] = []   # EAL v4 起恒为空，保留键位兼容旧调用方
    scope_items: List[Tuple[float, Path, Dict[str, Any]]] = []

    for f in sorted(mem_dir.glob("*.yaml")):
        if f.name.startswith("_"):
            continue
        item = load_simple_yaml(f.read_text(encoding="utf-8"))
        mid = str(item.get("id", f.stem))
        if mid in erase_ids and mid != new_id:
            # 显式橡皮擦擦除（人工传入 --erase-ids 明确被替代的旧条目）
            item["erased_by"] = new_id
            item["erased_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ts))
            dst = superseded_dir / f"{mid}.erased.yaml"
            dst.write_text(dump_simple_yaml(item), encoding="utf-8")
            f.unlink()
            erased_list.append(mid)
            continue

        if scope_match(str(item.get("scope", "")), scope):
            energy = compute_memt_retention_energy(item, now_ts)
            scope_items.append((energy, f, item))

    evicted_list: List[str] = []
    if len(scope_items) > max_slots:
        # 按留存能量升序排序，淘汰超出固定容量的尾部条目
        scope_items.sort(key=lambda x: x[0])
        to_evict = scope_items[: len(scope_items) - max_slots]
        for energy, fpath, item in to_evict:
            mid = str(item.get("id", fpath.stem))
            item["evicted_reason"] = f"Exceeded fixed capacity cap ({max_slots} slots in scope '{scope}', energy={energy})"
            dst = superseded_dir / f"{mid}.evicted.yaml"
            dst.write_text(dump_simple_yaml(item), encoding="utf-8")
            fpath.unlink()
            evicted_list.append(mid)

    return {
        "erased_ids": erased_list,
        "attenuated_ids": attenuated_list,
        "capacity_evicted_ids": evicted_list,
        "active_slots_in_scope": min(len(scope_items), max_slots),
    }


def load_all_memories(mem_dir: Path, include_staging: bool = True) -> List[Tuple[Path, Dict[str, Any], bool]]:
    """R-15：纯只读加载——目录不存在直接返回空列表，绝不创建目录（EAL-G9）。"""
    out: List[Tuple[Path, Dict[str, Any], bool]] = []
    mem_dir = Path(mem_dir)
    if not mem_dir.is_dir():
        return out
    for f in sorted(mem_dir.glob("*.yaml")):
        if f.name.startswith("_"):
            continue
        out.append((f, load_simple_yaml(f.read_text(encoding="utf-8")), False))
    if include_staging:
        stg = mem_dir / ".staging"
        if stg.is_dir():
            for f in sorted(stg.glob("*.yaml")):
                out.append((f, load_simple_yaml(f.read_text(encoding="utf-8")), True))
    return out


def usage_ledger_path(ws_root: Path) -> Path:
    return ws_root / ".kb" / ".eal_usage.json"


def load_usage_ledger(ws_root: Path) -> Dict[str, Any]:
    try:
        with open(usage_ledger_path(ws_root), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def record_usage_stats(ws_root: Path, kind: str, item_id: str,
                       apply_task: str = None) -> bool:
    """向 .kb/.eal_usage.json 记录检索统计（fcntl.flock + 临时文件 os.replace 原子落盘）。

    EAL Step1.2：检索与统计分离——search 纯只读知识正文，统计只进本账本；
    只读文件系统等任何异常一律静默 fail-open 返回 False，绝不阻塞调用方。
    """
    try:
        ledger_p = usage_ledger_path(ws_root)
        os.makedirs(str(ledger_p.parent), exist_ok=True)
        lock_p = str(ledger_p) + ".lock"
        with open(lock_p, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                data = load_usage_ledger(ws_root)
                rec = data.setdefault(kind, {}).setdefault(str(item_id), {})
                rec["hits"] = int(rec.get("hits", 0)) + 1
                rec["last_hit"] = time.strftime("%Y-%m-%d", time.gmtime())
                if apply_task:
                    tasks = list(rec.get("applied_tasks") or [])
                    if apply_task not in tasks:
                        tasks.append(apply_task)
                    rec["applied_tasks"] = tasks
                data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                tmp = str(ledger_p) + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                os.replace(tmp, ledger_p)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
        return True
    except Exception:
        return False


def lookup_hits(ws_root: Path, kind: str, item_id: str) -> Dict[str, Any]:
    """读取账本中的单条统计；无记录返回空 dict（调用方回退旧 YAML 字段）。"""
    data = load_usage_ledger(ws_root)
    rec = (data.get(kind) or {}).get(str(item_id))
    return rec if isinstance(rec, dict) else {}


def record_usage_stats_batch(ws_root: Path, kind: str, item_ids: List[Any],
                             apply_task: str = None) -> bool:
    """R-10/R-15：单次加锁批量命中记账——advise/search Top-N 截断后一次性写账本，
    替代逐条 N 次锁+写；只读文件系统等异常 fail-open 返回 False。"""
    try:
        ids = [str(i) for i in (item_ids or []) if str(i)]
        if not ids:
            return True
        ledger_p = usage_ledger_path(ws_root)
        os.makedirs(str(ledger_p.parent), exist_ok=True)
        lock_p = str(ledger_p) + ".lock"
        with open(lock_p, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                data = load_usage_ledger(ws_root)
                for iid in ids:
                    rec = data.setdefault(kind, {}).setdefault(iid, {})
                    rec["hits"] = int(rec.get("hits", 0)) + 1
                    rec["last_hit"] = time.strftime("%Y-%m-%d", time.gmtime())
                    if apply_task:
                        tasks = list(rec.get("applied_tasks") or [])
                        if apply_task not in tasks:
                            tasks.append(apply_task)
                        rec["applied_tasks"] = tasks
                data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                tmp = str(ledger_p) + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                os.replace(tmp, ledger_p)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
        return True
    except Exception:
        return False


def effective_hits(item: Dict[str, Any], rec: Dict[str, Any]) -> int:
    """R-15：统一命中口径——旧 YAML hits/retrieved_hits 与账本 hits 求和，
    防 `hits: null` 遮蔽 `retrieved_hits` 的旧字段分裂。"""
    try:
        legacy = item.get("hits")
        if legacy is None:
            legacy = item.get("retrieved_hits")
        return int(legacy or 0) + int(rec.get("hits") or 0)
    except Exception:
        return 0


def union_applied_tasks(item: Dict[str, Any], rec: Dict[str, Any]) -> List[str]:
    """R-15：applied_tasks 并集展示口径（YAML 记录 ∪ 账本记录）。"""
    out = list(item.get("applied_tasks") or [])
    for t in (rec.get("applied_tasks") or []):
        if t not in out:
            out.append(t)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="MEMEX v3.5 Memory Engine (with MemT-1.0 Eraser & Fixed Capacity Cap)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="Propose a new experience entry into .staging (or formal with --promote)")
    p_add.add_argument("--ws-root", required=True)
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--type", required=True, choices=["gotcha", "parameter", "workflow", "interpretation"])
    p_add.add_argument("--scope", required=True)
    p_add.add_argument("--task", required=True)
    p_add.add_argument("--triggers", required=True)
    p_add.add_argument("--content", required=True)
    p_add.add_argument("--evidence", required=True)
    p_add.add_argument("--erase-ids", default="", help="Comma-separated stale memory IDs to actively erase (MemT-1.0 Eraser)")
    p_add.add_argument("--counterfactual-verified", action="store_true", help="True if verified at a failure breakpoint")
    p_add.add_argument("--max-slots", type=int, default=MAX_ACTIVE_SLOTS_PER_SCOPE)
    p_add.add_argument("--force-add", action="store_true")
    p_add.add_argument("--promote", action="store_true")

    p_upd = sub.add_parser("update", help="Update an existing memory entry and record task attribution")
    p_upd.add_argument("--ws-root", required=True)
    p_upd.add_argument("--id", required=True)
    p_upd.add_argument("--task", required=True)
    p_upd.add_argument("--content", required=True)
    p_upd.add_argument("--triggers", default=None)
    p_upd.add_argument("--evidence", required=True)

    p_del = sub.add_parser("delete", help="Contradiction-audited delete (moves to .superseded)")
    p_del.add_argument("--ws-root", required=True)
    p_del.add_argument("--id", required=True)
    p_del.add_argument("--reason", required=True)

    p_prom = sub.add_parser("promote", help="Promote staged memory to formal .kb/memory/")
    p_prom.add_argument("--ws-root", required=True)
    p_prom.add_argument("--id", required=True)

    p_srch = sub.add_parser("search", help="Search memories with MemT-1.0 decay-gate energy + trigger boost")
    p_srch.add_argument("--ws-root", required=True)
    p_srch.add_argument("--query", required=True)
    p_srch.add_argument("--scope", default=None)
    p_srch.add_argument("--apply-task", default=None)

    p_list = sub.add_parser("list", help="List memory entries (formal + staging)")
    p_list.add_argument("--ws-root", required=True)
    p_list.add_argument("--scope", default=None)

    # R-15（EAL-FIX-10）：补 audit 子命令（session_context.py 等消费方已引用），
    # 委托 ws_learn.py cmd_audit 同一实现，避免口径分裂
    p_aud = sub.add_parser("audit", help="盘点 staging/草稿/陈旧/碎片 scope（委托 ws_learn.py audit）")
    p_aud.add_argument("--ws-root", required=True)
    p_aud.add_argument("--stale-days", type=int, default=180)

    args = parser.parse_args()
    ws_root = Path(args.ws_root).resolve()
    mem_dir = ws_root / ".kb" / "memory"
    staging_dir = mem_dir / ".staging"
    superseded_dir = mem_dir / ".superseded"
    # R-15（EAL-G9）：仅写命令创建目录；search/list/audit 只读零 mkdir
    if args.cmd in ("add", "update", "delete", "promote"):
        mem_dir.mkdir(parents=True, exist_ok=True)
        staging_dir.mkdir(parents=True, exist_ok=True)
        superseded_dir.mkdir(parents=True, exist_ok=True)
    elif args.cmd == "audit":
        import ws_learn as _learn
        sys.exit(_learn.cmd_audit(argparse.Namespace(
            ws_root=str(ws_root), stale_days=int(args.stale_days))))

    if args.cmd == "add":
        triggers = [t.strip() for t in args.triggers.split(",") if t.strip()]
        leaks = check_anti_concretization(triggers, args.content)
        if leaks:
            emit_error(
                "memory.anti_concretization",
                "Memory entry rejected by anti-pollution filter: contains task-specific identifiers.",
                retriable=True,
                next_steps=[
                    f"Violations: {leaks}",
                    "Rewrite 'content' and 'triggers' as a generalizable rule without contract numbers, dates, sample IDs, or hardcoded paths.",
                ],
            )

        content_md5 = hashlib.md5(args.content.strip().encode("utf-8")).hexdigest()
        norm_new_triggers = {normalize_trigger(t) for t in triggers}
        erase_ids = [x.strip() for x in args.erase_ids.split(",") if x.strip()]
        # EAL Step1.3：scope 归一化（别名映射 + 逗号多值），写入统一用规范串
        scope_canonical = ",".join(sorted(scope_set(args.scope)))

        conflicts: List[Dict[str, Any]] = []
        for fpath, item, is_stg in load_all_memories(mem_dir, include_staging=True):
            if str(item.get("id")) in erase_ids:
                continue
            old_content = str(item.get("content", ""))
            old_md5 = hashlib.md5(old_content.strip().encode("utf-8")).hexdigest()
            if old_md5 == content_md5:
                emit_success("memory.noop", {
                    "operation": "NOOP",
                    "reason": f"Exact MD5 match with existing entry '{item.get('id')}'",
                    "existing_id": item.get("id"),
                })

            old_triggers = {normalize_trigger(str(x)) for x in (item.get("trigger") or [])}
            trig_overlap = norm_new_triggers & old_triggers
            sim_2gram = jaccard_2gram(args.content, old_content)
            same_scope = scope_match(str(item.get("scope", "")), args.scope)

            hybrid_sim = sim_2gram + (0.20 if same_scope else 0.0) + min(0.30, len(trig_overlap) * 0.15)
            if hybrid_sim >= 0.45 or sim_2gram >= 0.32 or (same_scope and len(trig_overlap) >= 2):
                conflicts.append({
                    "id": item.get("id"),
                    "scope": item.get("scope"),
                    "staged": is_stg,
                    "jaccard_2gram": round(sim_2gram, 3),
                    "hybrid_score": round(hybrid_sim, 3),
                    "trigger_overlap": sorted(trig_overlap),
                    "content": old_content,
                })

        if conflicts and not args.force_add:
            conflicts.sort(key=lambda x: x["hybrid_score"], reverse=True)
            emit_error(
                "memory.semantic_conflict_review",
                f"Found {len(conflicts)} potentially overlapping memory entry(ies) via L2 hybrid filter.",
                retriable=True,
                next_steps=[
                    f"Option 1 (Refine): Run 'ws_memory.py update --id {conflicts[0]['id']} ...'",
                    f"Option 2 (MemT-1.0 Eraser): Re-run add with '--erase-ids {conflicts[0]['id']}' to actively erase and replace it.",
                    "Option 3 (Distinct): Re-run 'ws_memory.py add' with '--force-add'.",
                ],
                data={"candidates": conflicts[:3]},
            )

        now_ts = time.time()
        entry = {
            "id": args.id,
            "type": args.type,
            "scope": scope_canonical,
            "task": args.task,
            "trigger": triggers,
            "content": args.content.strip(),
            "evidence": args.evidence,
            "superseded": erase_ids if erase_ids else None,
            "applied_tasks": [args.task],
            "memory_strength": 1.0,
            "half_life_days": DEFAULT_HALF_LIFE_DAYS,
            "counterfactual_verified": bool(args.counterfactual_verified),
            "created_epoch": round(now_ts, 2),
            "status": "formal" if args.promote else "staging",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ts)),
            "expiration": time.strftime("%Y-%m-%d", time.gmtime(now_ts + 180 * 86400)),
        }
        target_dir = mem_dir if args.promote else staging_dir
        out_file = target_dir / f"{args.id}.yaml"
        out_file.write_text(dump_simple_yaml(entry), encoding="utf-8")

        eraser_report = {}
        if args.promote or erase_ids:
            eraser_report = apply_memt_eraser_and_capacity_cap(
                mem_dir, superseded_dir, scope_canonical, args.id, norm_new_triggers, erase_ids, max_slots=args.max_slots
            )
        emit_success("memory.add", {"operation": "ADD", "path": str(out_file), "entry": entry, "memt_eraser": eraser_report})

    elif args.cmd == "update":
        target_file = next((d / f"{args.id}.yaml" for d in (mem_dir, staging_dir) if (d / f"{args.id}.yaml").exists()), None)
        if not target_file:
            emit_error("memory.update", f"Memory ID '{args.id}' not found.", retriable=False)

        leaks = check_anti_concretization([args.triggers or ""], args.content)
        if leaks:
            emit_error("memory.anti_concretization", f"Update contains concrete identifiers: {leaks}", retriable=True)

        item = load_simple_yaml(target_file.read_text(encoding="utf-8"))
        bak_name = f"{args.id}.{int(time.time())}.bak.yaml"
        shutil.copy2(target_file, superseded_dir / bak_name)

        item["content"] = args.content.strip()
        if args.triggers:
            item["trigger"] = [t.strip() for t in args.triggers.split(",") if t.strip()]
        item["evidence"] = f"{item.get('evidence', '')}; {args.evidence}".strip("; ")
        applied = list(item.get("applied_tasks") or [item.get("task")])
        if args.task not in applied:
            applied.append(args.task)
        item["applied_tasks"] = applied
        item["memory_strength"] = 1.0  # 刷新记忆强度
        item["needs_refinement"] = False  # R-14：人工 refine 过的草稿不再是占位降噪对象
        item["created_epoch"] = round(time.time(), 2)
        item["superseded"] = bak_name
        item["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        target_file.write_text(dump_simple_yaml(item), encoding="utf-8")

        sublimation_needed = len(applied) >= 3
        emit_success("memory.update", {
            "operation": "UPDATE",
            "id": args.id,
            "applied_tasks_count": len(applied),
            "sublimation_ready": sublimation_needed,
        })

    elif args.cmd == "delete":
        if len(args.reason.strip()) < 8:
            emit_error("memory.delete", "Contradiction deletion requires a substantive '--reason' (>= 8 chars).", retriable=True)
        target_file = next((d / f"{args.id}.yaml" for d in (mem_dir, staging_dir) if (d / f"{args.id}.yaml").exists()), None)
        if not target_file:
            emit_error("memory.delete", f"Memory ID '{args.id}' not found.", retriable=False)

        item = load_simple_yaml(target_file.read_text(encoding="utf-8"))
        item["deleted_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        item["delete_reason"] = args.reason.strip()
        arch_path = superseded_dir / f"{args.id}.deleted.yaml"
        arch_path.write_text(dump_simple_yaml(item), encoding="utf-8")
        target_file.unlink()
        emit_success("memory.delete", {"operation": "DELETE", "id": args.id, "archived_to": str(arch_path)})

    elif args.cmd == "promote":
        stg_file = staging_dir / f"{args.id}.yaml"
        if not stg_file.exists():
            emit_error("memory.promote", f"Staged memory '{args.id}' not found in .staging/.", retriable=False)
        item = load_simple_yaml(stg_file.read_text(encoding="utf-8"))
        item["status"] = "formal"
        item["needs_refinement"] = False  # R-14：promote 即人工拍板，退出占位草稿降噪
        item["promoted_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        dst = mem_dir / f"{args.id}.yaml"
        dst.write_text(dump_simple_yaml(item), encoding="utf-8")
        stg_file.unlink()
        norm_trigs = {normalize_trigger(str(x)) for x in (item.get("trigger") or [])}
        eraser_report = apply_memt_eraser_and_capacity_cap(
            mem_dir, superseded_dir, str(item.get("scope", "general")), args.id, norm_trigs, []
        )
        emit_success("memory.promote", {"operation": "PROMOTE", "id": args.id, "formal_path": str(dst), "memt_eraser": eraser_report})

    elif args.cmd == "search":
        q_norm = normalize_trigger(args.query)
        today = time.strftime("%Y-%m-%d", time.gmtime())
        now_ts = time.time()
        results: List[Dict[str, Any]] = []

        for fpath, item, is_stg in load_all_memories(mem_dir, include_staging=True):
            exp = str(item.get("expiration") or "9999-12-31")
            if exp < today:
                continue
            if args.scope and not scope_match(str(item.get("scope", "")), args.scope):
                continue

            raw_triggers = parse_triggers(item.get("trigger"))
            triggers = [normalize_trigger(t) for t in raw_triggers]
            # GAP-04：精确命中（整句互包含）权重不变；词元交集非空计次级命中 0.5，
            # 兑现 R-10 tokenize_terms 的词面召回（短语/语序变体不再退化漏检）。
            trig_hits = sum(1 for t in triggers if t and (t in q_norm or q_norm in t))
            if not trig_hits:
                # FIX-01（EAL v2 终验 2026-12-13）：对原始 trigger 分词（详见 ws_learn 同注）
                q_tokens = set(tokenize_terms(args.query))
                trig_hits = sum(0.5 for t in raw_triggers
                                if t.strip() and q_tokens & set(tokenize_terms(t)))
            sim_2gram = jaccard_2gram(args.query, str(item.get("content", "")))
            energy = compute_memt_retention_energy(item, now_ts)

            stage_weight = 0.6 if is_stg else 1.0
            score = stage_weight * energy * (trig_hits * 2.5 + sim_2gram * 3.5)
            if score > 0.20:
                # EAL Step1.2：search 纯只读——统计延后到 Top-5 截断后批量写（R-15）
                iid = str(item.get("id") or fpath.stem)
                rec = lookup_hits(ws_root, "memories", iid)
                results.append({
                    "_id": iid,
                    "id": item.get("id"),
                    "score": round(score, 3),
                    "retention_energy": energy,
                    "status": "staging" if is_stg else "formal",
                    "scope": item.get("scope"),
                    "type": item.get("type"),
                    "trigger": item.get("trigger"),
                    "content": item.get("content"),
                    "hits": effective_hits(item, rec),
                    "_pre_hits": effective_hits(item, rec),
                    "applied_tasks_count": len(union_applied_tasks(item, rec)),
                })

        results.sort(key=lambda x: x["score"], reverse=True)
        top = results[:5]
        # R-15：仅对实际返回的 Top-5 记账（单次批量写，截断外的命中不写）
        if record_usage_stats_batch(ws_root, "memories", [r["_id"] for r in top],
                                    apply_task=args.apply_task):
            for r in top:
                r["hits"] = r["_pre_hits"] + 1
        for r in top:
            r.pop("_id", None)
            r.pop("_pre_hits", None)
        emit_success("memory.search", {"query": args.query, "hits": top})

    elif args.cmd == "list":
        entries_out: List[Dict[str, Any]] = []
        for fpath, item, is_stg in load_all_memories(mem_dir, include_staging=True):
            if args.scope and not scope_match(str(item.get("scope", "")), args.scope):
                continue
            rec = lookup_hits(ws_root, "memories", str(item.get("id") or fpath.stem))
            entries_out.append({
                "id": item.get("id"),
                "type": item.get("type"),
                "scope": item.get("scope"),
                "hits": effective_hits(item, rec),   # R-15：账本+旧字段统一口径
                "last_hit": rec.get("last_hit"),
                "applied_tasks_count": len(union_applied_tasks(item, rec)),
                "last_verified": str(item.get("last_verified")) if item.get("last_verified") is not None else None,
                "status": "staging" if is_stg else "formal",
                "file": str(fpath.relative_to(ws_root)),
            })
        emit_success("memory.list", {"entries": entries_out, "count": len(entries_out)})


if __name__ == "__main__":
    main()
