#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ws_learn.py — EAL（Evidence-Gated Adaptive Learning）编排核心（v1，2026-12-11）。

规格书唯一事实源：docs/eal-self-learning-architecture-20261211.md（v1.2.1）。
纯 Python 标准库 + 复用 ws_config / ws_memory / ws_meta。

三层资产漏斗：
  L1 Memory  .kb/memory/*.yaml(+.staging)   阻力信号自动起草，人工 promote
  L2 Recipe  .kb/recipes/<product>_<slug>.yaml   seal 时确定性抽离（<=40 行，零 LLM）
  L3 Skill   .kb/docs/methods/<slug>/SKILL.md    复用>=3 次 -> .methods/.staging 草稿
                                                 -> 人工 publish-skill 入正式索引

六个子命令：
  extract        seal 后确定性抽离 Recipe；检测阻力信号自动起草 MEMEX（严格 fail-open，永不阻塞 seal）
  advise         开局增量建议（100% 纯只读知识正文；统计仅进 .kb/.eal_usage.json，fail-open）
  record-usage   按 (task_id, outcome) 复合键去重记账；反例仅 recipe_premise_mismatch/method_failed 扣分
  promote-skill  复用 >=3 次 -> 生成 .kb/docs/methods/.staging/<slug>/SKILL.md 草稿（verified:false，禁直写索引）
  publish-skill  人工拍板：脱敏校验 -> 迁出 .staging -> verified:true -> 重建 SKILL_INDEX（相对路径）
  audit          盘点：staging 积压 / 待审草稿 / 陈旧零命中 / promote_ready / needs_review / scope 碎片

统一纪律：除 publish-skill（人工拍板，可硬失败）外全部 fail-open（异常仅 stderr，退出码 0）；
统计一律 fcntl.flock + 临时文件 os.replace 原子落盘，只读文件系统静默降级。
"""
import argparse
import fcntl
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ws_meta import load_simple_yaml, dump_simple_yaml
import ws_memory as _mem

WS_ROOT_DEFAULT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RECIPE_MAX_LINES = 40
ADVICE_MAX_LINES = 25
PROMOTE_THRESHOLD = 3
NEEDS_REVIEW_THRESHOLD = 2
COUNTEREXAMPLE_CODES = ("recipe_premise_mismatch", "method_failed")
REASON_CODES = ("recipe_premise_mismatch", "method_failed", "coding_bug",
                "visual_issue", "env_oom", "other", "unknown")

EXT_TYPE_MAP = {
    ".tsv": "table", ".csv": "table", ".txt": "table", ".xls": "table",
    ".xlsx": "table", ".json": "table", ".yaml": "table",
    ".png": "figure", ".pdf": "figure", ".svg": "figure", ".jpg": "figure",
    ".html": "report", ".md": "report",
    ".rds": "object", ".rda": "object", ".h5": "object", ".mtx": "object",
    ".bed": "genomic", ".bam": "genomic", ".fq.gz": "genomic",
}


def out_json(payload: Dict[str, Any], rc: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return rc


def fail_open(where: str, e: Exception) -> int:
    sys.stderr.write("[ws_learn] fail-open at %s: %s\n" % (where, e))
    return out_json({"ok": False, "fail_open": True, "where": where, "error": str(e)})


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _task_state_dir(task_dir: Path) -> Path:
    return task_dir / ".ws_state"


def _find_one(task_dir: Path, name: str) -> Optional[Path]:
    """在 .ws_state/（优先）与任务根（兼容旧任务）中定位状态文件。"""
    for base in (_task_state_dir(task_dir), task_dir):
        p = base / name
        if p.is_file():
            return p
    return None


def _load_json_file(p: Optional[Path]) -> Dict[str, Any]:
    if not p:
        return {}
    try:
        d = json.load(open(p, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


# ---------------------------------------------------------------- 账本（flock + 原子写）

def ledger_update(ws_root: Path, mutator) -> bool:
    """在 flock 保护下对 .kb/.eal_usage.json 做读-改-写；mutator(data) 原地改字典。
    任何异常（含只读文件系统）静默 fail-open 返回 False。"""
    try:
        ledger_p = ws_root / ".kb" / ".eal_usage.json"
        ledger_p.parent.mkdir(parents=True, exist_ok=True)
        lock_p = str(ledger_p) + ".lock"
        with open(lock_p, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                data = _mem.load_usage_ledger(ws_root)
                mutator(data)
                data["updated_at"] = now_iso()
                tmp = str(ledger_p) + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                os.replace(tmp, ledger_p)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
        return True
    except Exception:
        return False


def bump_hits(ws_root: Path, kind: str, item_id: str, apply_task: str = None) -> None:
    """advise 命中计数：kind = memories | recipes（复用 ws_memory.record_usage_stats）。"""
    _mem.record_usage_stats(ws_root, kind, item_id, apply_task=apply_task)


# ---------------------------------------------------------------- extract

def _parse_task_meta(task_dir: Path) -> Dict[str, Any]:
    mp = task_dir / ".meta.yaml"
    if mp.is_file():
        try:
            return load_simple_yaml(mp.read_text(encoding="utf-8")) or {}
        except Exception:
            return {}
    return {}


def _script_chain(task_dir: Path) -> List[str]:
    scripts_dir = task_dir / "scripts"
    chain: List[str] = []
    ra = scripts_dir / "run_all.sh"
    if ra.is_file():
        try:
            text = ra.read_text(encoding="utf-8")
            seen = set()
            for m in re.finditer(r"scripts/[\w.\-/]+\.(?:sh|py|R)", text):
                name = os.path.basename(m.group(0))
                if name not in seen:
                    seen.add(name)
                    chain.append(name)
        except Exception:
            pass
    if not chain and scripts_dir.is_dir():
        chain = sorted(p.name for p in scripts_dir.iterdir()
                       if p.is_file() and not p.name.startswith("."))
    return chain[:12]


def _artifact_types(expected_outputs: List[str]) -> List[str]:
    types, seen = [], set()
    for rel in expected_outputs or []:
        low = str(rel).lower()
        ext = next((e for e in sorted(EXT_TYPE_MAP, key=len, reverse=True)
                    if low.endswith(e)), None)
        if ext is None:
            ext = os.path.splitext(low)[1] or ".other"
        label = EXT_TYPE_MAP.get(ext, ext.lstrip("."))
        tag = "%s (%s)" % (label, ext)
        if tag not in seen:
            seen.add(tag)
            types.append(tag)
    return types[:6]


def _resistance_signals(task_dir: Path, dir_name: str) -> List[str]:
    sig: List[str] = []
    ev = _task_state_dir(task_dir) / "loop_events.jsonl"
    try:
        if ev.is_file() and ev.read_text(encoding="utf-8").strip():
            sig.append("loop_events")
    except Exception:
        pass
    if (_task_state_dir(task_dir) / ".executor_halted.json").is_file():
        sig.append("executor_halted")
    rv = _load_json_file(_find_one(task_dir, "REVIEW_VERDICT.json"))
    if int(rv.get("round") or 1) > 1 or str(rv.get("verdict")) == "block":
        sig.append("review_block_or_rework")
    if re.search(r"-v[2-9]$", dir_name):
        sig.append("v2plus_rework")
    return sig


def _draft_resistance_memory(ws_root: Path, mem_id: str, scope: str,
                             signals: List[str], task_pattern: str) -> Optional[str]:
    """按阻力信号自动起草 1 条待审记忆到 .kb/memory/.staging/（已存在则跳过）。"""
    try:
        stg = ws_root / ".kb" / "memory" / ".staging"
        stg.mkdir(parents=True, exist_ok=True)
        target = stg / ("%s.yaml" % mem_id)
        if target.exists():
            return None
        now = time.time()
        content, _hits = _mem.sanitize_text(
            "Auto-drafted resistance lesson (needs human refinement): task hit "
            "resistance signals [%s]; pattern: %s. Record the concrete root cause, "
            "the fix that worked, and the generalizable prohibition." % (",".join(signals), task_pattern))
        entry = {
            "id": mem_id,
            "type": "gotcha",
            "scope": ",".join(sorted(_mem.scope_set(scope))) or "global",
            "task": "eal-auto-draft",
            "trigger": [t for t in ("resistance", "loop-trip", "review-block",
                                    "rework") if t],
            "content": content[:500],
            "evidence": "auto-drafted by ws_learn.py extract from %s" % ",".join(signals),
            "applied_tasks": ["eal-auto-draft"],
            "memory_strength": 1.0,
            "half_life_days": _mem.DEFAULT_HALF_LIFE_DAYS,
            "created_epoch": round(now, 2),
            "status": "staging",
            "created_at": now_iso(),
            "expiration": time.strftime("%Y-%m-%d", time.gmtime(now + 180 * 86400)),
        }
        target.write_text(dump_simple_yaml(entry), encoding="utf-8")
        return mem_id
    except Exception as e:
        sys.stderr.write("[ws_learn] draft memory fail-open: %s\n" % e)
        return None


def _build_recipe(task_dir: Path, meta: Dict[str, Any], contract: Dict[str, Any],
                  ws_root: Path) -> Tuple[Optional[Dict[str, Any]], str]:
    """构造 Recipe 字典；返回 (recipe 或 None, 说明)。超过 40 行返回 None。"""
    dir_name = task_dir.name
    slug = re.sub(r"^[\d]{8}_", "", dir_name)
    slug = re.sub(r"-v[2-9]$", "", slug)
    slug = re.sub(r"[^a-z0-9\-]+", "-", slug.lower()).strip("-")[:40] or "task"
    product = _mem.sanitize_text(str(meta.get("product") or "global"))[0].strip() or "global"
    recipe_id = "%s-%s" % (",".join(sorted(_mem.scope_set(product))) or "global", slug)

    pattern_raw = str(contract.get("audience_and_question")
                      or meta.get("request") or dir_name)
    task_pattern = _mem.sanitize_text(pattern_raw)[0].splitlines()[0][:80]

    params = dict(contract.get("parameters") or {})
    params = {k: v for k, v in list(params.items())[:8] if v is not None}

    keywords: List[str] = []
    for tok in re.findall(r"[a-z0-9]{2,}", (slug + " " + product + " " + task_pattern).lower()):
        if tok not in keywords:
            keywords.append(tok)
    keywords = keywords[:8]

    recipe = {
        "schema_version": 1,
        "recipe_id": recipe_id,
        "slug": slug,
        "product": ",".join(sorted(_mem.scope_set(product))),
        "keywords": keywords,
        "task_pattern": task_pattern,
        "origin_level": "L2" if str(contract.get("profile")) == "bioinfo" else "L1",
        "source_task_ref": "redacted_%s" % (dir_name[:6] if re.match(r"^\d{8}", dir_name) else time.strftime("%Y%m")),
        "pipeline_skeleton": _script_chain(task_dir),
        "key_parameters": params,
        "expected_artifact_types": _artifact_types(contract.get("expected_outputs") or []),
        "adaptation_hints": [],
        "sanitized": True,
        "created_at": today(),
    }
    # 去除值中残留的泄漏（参数值/骨架名），日期字段由代码注入不在脱敏前文本中
    for key in ("task_pattern", "product"):
        recipe[key] = _mem.sanitize_text(str(recipe[key]))[0]
    recipe["pipeline_skeleton"] = [_mem.sanitize_text(s)[0] for s in recipe["pipeline_skeleton"]]
    recipe["expected_artifact_types"] = [_mem.sanitize_text(s)[0] for s in recipe["expected_artifact_types"]]

    recipes_dir = ws_root / ".kb" / "recipes"
    existing = recipes_dir / ("%s.yaml" % recipe_id)
    if existing.is_file():
        try:
            old = load_simple_yaml(existing.read_text(encoding="utf-8"))
            recipe["created_at"] = old.get("created_at") or recipe["created_at"]
            recipe["adaptation_hints"] = list(old.get("adaptation_hints") or [])[:3]
        except Exception:
            pass
    text = dump_simple_yaml(recipe)
    while len(text.splitlines()) > RECIPE_MAX_LINES:
        if len(recipe["keywords"]) > 4:
            recipe["keywords"] = recipe["keywords"][:4]
        elif recipe["adaptation_hints"]:
            recipe["adaptation_hints"] = recipe["adaptation_hints"][:-1]
        elif len(recipe["expected_artifact_types"]) > 3:
            recipe["expected_artifact_types"] = recipe["expected_artifact_types"][:3]
        elif len(recipe["pipeline_skeleton"]) > 4:
            recipe["pipeline_skeleton"] = recipe["pipeline_skeleton"][:4]
        else:
            return None, "recipe exceeds %d lines even after trimming" % RECIPE_MAX_LINES
        text = dump_simple_yaml(recipe)
    return recipe, text


def cmd_extract(args) -> int:
    try:
        ws_root = Path(args.ws_root or WS_ROOT_DEFAULT).resolve()
        task_dir = Path(args.task_dir).resolve()
        meta = _parse_task_meta(task_dir)
        if not meta:
            return out_json({"ok": True, "skipped": True, "reason": "no .meta.yaml"})
        contract = None
        cpath = task_dir / "contract.yaml"
        if cpath.is_file():
            try:
                contract = load_simple_yaml(cpath.read_text(encoding="utf-8"))
            except Exception:
                contract = None
        if not contract:
            return out_json({"ok": True, "skipped": True, "reason": "L0/no contract.yaml"})
        if not args.seed_approved:
            gate = _load_json_file(_find_one(task_dir, ".gate_receipt.json"))
            rv = _load_json_file(_find_one(task_dir, "REVIEW_VERDICT.json"))
            if gate.get("ok") is not True:
                return out_json({"ok": True, "skipped": True,
                                 "reason": "gate_receipt ok!=true"})
            if str(rv.get("verdict")) != "pass":
                return out_json({"ok": True, "skipped": True,
                                 "reason": "review verdict!=pass"})

        recipe, text_or_reason = _build_recipe(task_dir, meta, contract, ws_root)
        recipe_id = None
        if recipe is not None:
            rdir = ws_root / ".kb" / "recipes"
            rdir.mkdir(parents=True, exist_ok=True)
            (rdir / ("%s.yaml" % recipe["recipe_id"])).write_text(text_or_reason, encoding="utf-8")
            recipe_id = recipe["recipe_id"]

        # 阻力信号 -> 自动起草 .staging 记忆
        signals = _resistance_signals(task_dir, task_dir.name)
        mem_draft = None
        if signals:
            mem_id = ("mem-%s-%s" % (time.strftime("%Y%m%d"), recipe["slug"]))[:80] \
                if recipe else "mem-%s-resistance" % time.strftime("%Y%m%d")
            mem_draft = _draft_resistance_memory(
                ws_root, mem_id, recipe["product"] if recipe else "global",
                signals, recipe["task_pattern"] if recipe else task_dir.name)

        # 回执供 ws_meta.py seal 的 memory_check 消费
        receipt = {"ok": True, "skipped": False, "ts": now_iso(),
                   "recipe": recipe_id, "memory_draft": mem_draft,
                   "resistance_signals": signals, "seed_approved": bool(args.seed_approved)}
        try:
            _task_state_dir(task_dir).mkdir(parents=True, exist_ok=True)
            (_task_state_dir(task_dir) / ".eal_extract.json").write_text(
                json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            sys.stderr.write("[ws_learn] receipt fail-open: %s\n" % e)
        return out_json(receipt)
    except Exception as e:
        return fail_open("extract", e)


# ---------------------------------------------------------------- advise

def _tokenize(text: str) -> set:
    return set(re.findall(r"[a-z0-9]{2,}", str(text).lower()))


def cmd_advise(args) -> int:
    try:
        ws_root = Path(args.ws_root or WS_ROOT_DEFAULT).resolve()
        ledger = _mem.load_usage_ledger(ws_root)
        prod_tokens = _tokenize(args.product + " " + args.query)
        prod_canon = sorted(_mem.scope_set(args.product)) or ["global"]

        # 1) 正式 Skill（仅 verified != false）
        skills_out: List[str] = []
        try:
            idx_p = ws_root / ".kb" / "docs" / "methods" / "SKILL_INDEX.yaml"
            if idx_p.is_file():
                idx = load_simple_yaml(idx_p.read_text(encoding="utf-8"))
                for s in (idx.get("skills") or []):
                    if s.get("verified") is False:
                        continue
                    codes = [str(x).lower() for x in (s.get("product_codes") or [])]
                    if codes and not any(_mem.scope_match(c, args.product) for c in codes):
                        continue
                    skills_out.append("- Skill `%s`: %s" % (
                        s.get("skill_id"), str(s.get("description", ""))[:60]))
                    if len(skills_out) >= 2:
                        break
        except Exception:
            pass

        # 2) Top-N Recipe
        recipes: List[Tuple[float, Dict[str, Any]]] = []
        rdir = ws_root / ".kb" / "recipes"
        if rdir.is_dir():
            for f in sorted(rdir.glob("*.yaml")):
                try:
                    r = load_simple_yaml(f.read_text(encoding="utf-8"))
                except Exception:
                    continue
                rec = (ledger.get("recipes") or {}).get(str(r.get("recipe_id") or f.stem)) or {}
                reuse = int(rec.get("reused_pass_count") or 0)
                cx = int(rec.get("counterexample_count") or 0)
                kw = _tokenize(" ".join([str(r.get("product", ""))] +
                                        [str(x) for x in (r.get("keywords") or [])] +
                                        [str(r.get("task_pattern", ""))]))
                pm = 1 if _mem.scope_match(str(r.get("product", "")), args.product) else 0
                score = 10.0 * pm + 1.5 * len(prod_tokens & kw) + 0.5 * (reuse - 2 * cx)
                if str(rec.get("status")) == "needs_review":
                    score -= 1000.0
                recipes.append((score, r))
        recipes.sort(key=lambda x: x[0], reverse=True)
        recipes_out: List[str] = []
        for score, r in recipes[: max(0, args.top_recipes)]:
            rec = (ledger.get("recipes") or {}).get(str(r.get("recipe_id"))) or {}
            recipes_out.append("- Recipe `%s` [%s] reuse=%s cx=%s: %s" % (
                r.get("recipe_id"), rec.get("status", "active"),
                rec.get("reused_pass_count", 0), rec.get("counterexample_count", 0),
                str(r.get("task_pattern", ""))[:50]))
            if args.dry_run:
                continue
            bump_hits(ws_root, "recipes", str(r.get("recipe_id")), apply_task=None)

        # 3) Top-N MEMEX 防线（同 product/global scope，按 ws_memory 能量打分）
        mems: List[Tuple[float, Dict[str, Any], Path]] = []
        now = time.time()
        for fpath, item, is_stg in _mem.load_all_memories(
                ws_root / ".kb" / "memory", include_staging=True):
            exp = str(item.get("expiration") or "9999-12-31")
            if exp < today():
                continue
            sc = _mem.scope_set(str(item.get("scope", "")))
            if not (sc & set(prod_canon) or sc & {"global", "workspace"}):
                continue
            trigs = [_mem.normalize_trigger(str(x)) for x in (item.get("trigger") or [])]
            qn = _mem.normalize_trigger(args.query)
            hits = sum(1 for t in trigs if t and (t in qn or qn in t))
            score = _mem.compute_memt_retention_energy(item, now) * (hits * 2.5 +
                     _mem.jaccard_2gram(args.query, str(item.get("content", ""))) * 3.5)
            if score > 0:
                mems.append((score, item, fpath))
        mems.sort(key=lambda x: x[0], reverse=True)
        mems_out: List[str] = []
        for score, item, _f in mems[: max(0, args.top_memories)]:
            mems_out.append("- MEMEX `%s` (%s): %s" % (
                item.get("id"), item.get("type"),
                str(item.get("content", ""))[:60]))
            if args.dry_run:
                continue
            bump_hits(ws_root, "memories", str(item.get("id")), apply_task=None)

        # 输出 <=25 行 Markdown
        lines = ["## EAL Advice (product=%s, query=%s)" % (args.product, args.query[:40])]
        if skills_out:
            lines.append("### Formal Skill")
            lines += skills_out
        if recipes_out:
            lines.append("### Top Recipes (baseline skeleton)")
            lines += recipes_out
        if mems_out:
            lines.append("### MEMEX Defenses (write into prohibitions)")
            lines += mems_out
        if len(lines) == 1:
            lines.append("(no prior art matched; treat as novel task)")
        if len(lines) > ADVICE_MAX_LINES:
            budget = ADVICE_MAX_LINES - len(lines) + (len(skills_out) + len(recipes_out) + len(mems_out))
            keep = max(1, budget // 3)
            lines = ([lines[0]] +
                     (["### Formal Skill"] + skills_out[:1] if skills_out else []) +
                     (["### Top Recipes (baseline skeleton)"] + recipes_out[:keep] if recipes_out else []) +
                     (["### MEMEX Defenses (write into prohibitions)"] + mems_out[:keep] if mems_out else []))
        md = "\n".join(lines[:ADVICE_MAX_LINES])
        if args.out:
            try:
                outp = Path(args.out)
                outp.parent.mkdir(parents=True, exist_ok=True)
                outp.write_text(md + "\n", encoding="utf-8")
            except Exception as e:
                sys.stderr.write("[ws_learn] advice --out fail-open: %s\n" % e)
        print(md)
        # 元信息走 stderr（stdout 专供 Markdown 消费；--out 时 shell 可解析 stderr JSON）
        sys.stderr.write(json.dumps({"ok": True, "lines": len(lines[:ADVICE_MAX_LINES]),
                                     "skills": len(skills_out), "recipes": len(recipes_out),
                                     "memories": len(mems_out), "dry_run": bool(args.dry_run)},
                                    ensure_ascii=False) + "\n")
        return 0
    except Exception as e:
        return fail_open("advise", e)


# ---------------------------------------------------------------- record-usage

def cmd_record_usage(args) -> int:
    try:
        if args.outcome not in ("pass", "block", "loop_trip"):
            return out_json({"ok": False, "error": "outcome must be pass|block|loop_trip"}, 1)
        ws_root = Path(args.ws_root or WS_ROOT_DEFAULT).resolve()
        task_dir = Path(args.task_dir).resolve()
        cpath = task_dir / "contract.yaml"
        if not cpath.is_file():
            return out_json({"ok": True, "skipped": True, "reason": "L0/no contract.yaml"})
        contract = load_simple_yaml(cpath.read_text(encoding="utf-8"))
        task_id = task_dir.name
        recipe_id = contract.get("based_on_recipe") or None
        applied_mems = [str(x) for x in (contract.get("applied_memories") or [])]
        touched = {"recipes": 0, "memories": 0, "promote_ready": False, "needs_review": False}

        def _mut(data):
            if recipe_id:
                rec = data.setdefault("recipes", {}).setdefault(str(recipe_id), {})
                if args.outcome == "pass":
                    entries = rec.setdefault("reused_tasks", [])
                    if not any(e.get("task_id") == task_id and e.get("reason_code") == "ok"
                               for e in entries if isinstance(e, dict)):
                        entries.append({"task_id": task_id, "reason_code": "ok", "ts": today()})
                    rec["reused_pass_count"] = len(entries)
                    cx = len(rec.get("counterexample_tasks") or [])
                    if len(entries) >= PROMOTE_THRESHOLD and cx < NEEDS_REVIEW_THRESHOLD \
                            and rec.get("status") not in ("promoted", "needs_review"):
                        rec["status"] = "promote_ready"
                        touched["promote_ready"] = True
                    touched["recipes"] += 1
                else:
                    reason = args.reason_code or "unknown"
                    if reason not in REASON_CODES:
                        reason = "unknown"
                    if reason in COUNTEREXAMPLE_CODES:
                        cxs = rec.setdefault("counterexample_tasks", [])
                        if not any(isinstance(e, dict) and e.get("task_id") == task_id
                                   for e in cxs):
                            cxs.append({"task_id": task_id, "reason_code": reason, "ts": today()})
                        rec["counterexample_count"] = len(cxs)
                        if len(cxs) >= NEEDS_REVIEW_THRESHOLD and rec.get("status") != "promoted":
                            rec["status"] = "needs_review"
                            touched["needs_review"] = True
                    else:
                        inc = rec.setdefault("non_recipe_incidents", [])
                        if not any(isinstance(e, dict) and e.get("task_id") == task_id
                                   and e.get("outcome") == args.outcome for e in inc):
                            inc.append({"task_id": task_id, "outcome": args.outcome,
                                        "reason_code": reason, "ts": today()})
                    touched["recipes"] += 1
            if args.outcome == "pass":
                for mid in applied_mems:
                    mrec = data.setdefault("memories", {}).setdefault(mid, {})
                    tasks = list(mrec.get("applied_tasks") or [])
                    if task_id not in tasks:
                        tasks.append(task_id)
                        mrec["applied_tasks"] = tasks
                        touched["memories"] += 1

        ledger_update(ws_root, _mut)
        payload = {"ok": True, "task_id": task_id, "outcome": args.outcome,
                   "based_on_recipe": recipe_id, **touched}
        if touched["promote_ready"]:
            print("[EAL] 配方 %s 已验证复用 %d 次，可执行 ws_learn.py promote-skill --recipe %s"
                  % (recipe_id, PROMOTE_THRESHOLD, recipe_id))
        if touched["needs_review"]:
            print("[EAL] 配方 %s 反例累计 %d 次，已标 needs_review 并在 advise 中降权"
                  % (recipe_id, NEEDS_REVIEW_THRESHOLD))
        return out_json(payload)
    except Exception as e:
        return fail_open("record-usage", e)


# ---------------------------------------------------------------- promote-skill / publish-skill

def cmd_promote_skill(args) -> int:
    try:
        ws_root = Path(args.ws_root or WS_ROOT_DEFAULT).resolve()
        rfile = ws_root / ".kb" / "recipes" / ("%s.yaml" % args.recipe)
        if not rfile.is_file():
            return out_json({"ok": False, "error": "recipe not found: %s" % args.recipe}, 1)
        recipe = load_simple_yaml(rfile.read_text(encoding="utf-8"))
        ledger = _mem.load_usage_ledger(ws_root)
        rec = (ledger.get("recipes") or {}).get(args.recipe) or {}
        reuse = int(rec.get("reused_pass_count") or 0)
        if reuse < PROMOTE_THRESHOLD and not args.force:
            return out_json({"ok": False, "error":
                             "reused_pass_count=%d < %d（确需人工覆盖加 --force）"
                             % (reuse, PROMOTE_THRESHOLD)}, 1)
        slug = re.sub(r"[^a-z0-9\-]+", "-", str(args.slug or recipe.get("slug") or args.recipe).lower()).strip("-")[:40]
        draft_dir = ws_root / ".kb" / "docs" / "methods" / ".staging" / slug
        draft_dir.mkdir(parents=True, exist_ok=True)
        desc, _ = _mem.sanitize_text(str(recipe.get("task_pattern", ""))[:150])
        kws = " ".join(str(x) for x in (recipe.get("keywords") or [])[:8])
        fm = {
            "name": slug,
            "version": 1,
            "status": "draft",
            "verified": False,
            "product_codes": [str(recipe.get("product") or "global")],
            "description": "%s LOAD WHEN: %s SKIP WHEN: none" % (desc, kws)[:200],
            "based_on_recipe": args.recipe,
        }
        body_lines = [
            "# %s（EAL 两阶段发布草稿 · 待人工审核）" % slug,
            "",
            "> 由 Recipe `%s` 升华（reused_pass_count=%d，reused_tasks=%s）。" % (
                args.recipe, reuse,
                json.dumps([e.get("task_id") for e in (rec.get("reused_tasks") or []) if isinstance(e, dict)], ensure_ascii=False)),
            "",
            "## 参考脚本骨架（命名约定，非可执行拷贝）",
            "",
        ]
        body_lines += ["- `%s`" % s for s in (recipe.get("pipeline_skeleton") or [])]
        body_lines += ["", "## 关键参数（跨任务变动区间见各 reused 任务 contract.yaml）", ""]
        body_lines += ["- `%s: %s`" % (k, v) for k, v in (recipe.get("key_parameters") or {}).items()]
        body_lines += ["", "## 预期产物类型", ""]
        body_lines += ["- %s" % t for t in (recipe.get("expected_artifact_types") or [])]
        body_lines += ["", "## 关联避坑记忆", ""]
        rel = [k for k, v in (ledger.get("memories") or {}).items()]
        body_lines += ["- `%s`" % k for k in rel[:5]] or ["-（无）"]
        body_lines += ["", "## 适配提示", ""]
        body_lines += ["- %s" % h for h in (recipe.get("adaptation_hints") or [])] or ["-（无）"]
        skill_text = "---\n" + dump_simple_yaml(fm) + "---\n" + "\n".join(body_lines) + "\n"
        (draft_dir / "SKILL.md").write_text(skill_text, encoding="utf-8")

        def _mark(data):
            data.setdefault("recipes", {}).setdefault(args.recipe, {})["draft_slug"] = slug
        ledger_update(ws_root, _mark)
        return out_json({"ok": True, "draft": str(draft_dir / "SKILL.md"),
                         "hint": "人工审核后执行: ws_learn.py publish-skill --slug %s" % slug})
    except Exception as e:
        return out_json({"ok": False, "error": str(e)}, 1)


def cmd_publish_skill(args) -> int:
    try:
        ws_root = Path(args.ws_root or WS_ROOT_DEFAULT).resolve()
        draft = ws_root / ".kb" / "docs" / "methods" / ".staging" / args.slug / "SKILL.md"
        if not draft.is_file():
            return out_json({"ok": False, "error": "draft not found: %s" % draft}, 1)
        text = draft.read_text(encoding="utf-8")
        _clean, hits = _mem.sanitize_text(text)
        if hits:
            return out_json({"ok": False, "error":
                             "publish blocked: leakage detected: %s" % hits[:3]}, 1)
        dst_dir = ws_root / ".kb" / "docs" / "methods" / args.slug
        if dst_dir.exists():
            return out_json({"ok": False, "error": "target exists: %s" % dst_dir}, 1)
        text = re.sub(r"^status:\s*draft\s*$", "status: active", text, count=1, flags=re.M)
        text = re.sub(r"^verified:\s*false\s*$", "verified: true", text, count=1, flags=re.M)
        dst_dir.mkdir(parents=True, exist_ok=True)
        (dst_dir / "SKILL.md").write_text(text, encoding="utf-8")
        # 清理 .staging 草稿目录（发布即迁出，不在 methods/ 留任何副本）
        import shutil
        shutil.rmtree(draft.parent, ignore_errors=True)
        # 重建正式索引（相对路径修复由 Step 6.4 保证）；router 优先取目标 ws_root，回退本脚本同目录
        import subprocess
        router = ws_root / ".ws" / "bin" / "ws_env_skill_router.py"
        if not router.is_file():
            router = Path(__file__).resolve().parent / "ws_env_skill_router.py"
        index_note = "index rebuilt"
        if router.is_file():
            proc = subprocess.run([sys.executable, str(router), "build-index",
                                   "--ws-root", str(ws_root)],
                                  capture_output=True, text=True)
            if proc.returncode != 0:
                index_note = "build-index failed: %s" % (proc.stderr or proc.stdout)[-200:]
                sys.stderr.write("[ws_learn] %s\n" % index_note)
        else:
            index_note = "router missing, index not rebuilt"
        # 记账：对应 Recipe 置 promoted
        ledger = _mem.load_usage_ledger(ws_root)
        target_recipe = None
        for rid, rec in (ledger.get("recipes") or {}).items():
            if isinstance(rec, dict) and rec.get("draft_slug") == args.slug:
                target_recipe = rid
                break

        def _mut(data):
            if target_recipe:
                data.setdefault("recipes", {}).setdefault(target_recipe, {})["status"] = "promoted"
        ledger_update(ws_root, _mut)
        return out_json({"ok": True, "published": str(dst_dir / "SKILL.md"),
                         "recipe": target_recipe, "index": index_note,
                         "hint": "SKILL_INDEX.yaml 已重建；ROUTER.yaml 条目如需登记请人工补充"})
    except Exception as e:
        return out_json({"ok": False, "error": str(e)}, 1)


# ---------------------------------------------------------------- audit

def cmd_audit(args) -> int:
    try:
        ws_root = Path(args.ws_root or WS_ROOT_DEFAULT).resolve()
        mem_dir = ws_root / ".kb" / "memory"
        ledger = _mem.load_usage_ledger(ws_root)
        now = time.time()
        stale_cut = now - args.stale_days * 86400.0

        staging_mems: List[str] = []
        scopes_seen: set = set()
        stale_mems: List[str] = []
        for fpath, item, is_stg in _mem.load_all_memories(mem_dir, include_staging=True):
            sid = str(item.get("id") or fpath.stem)
            scopes_seen |= _mem.scope_set(str(item.get("scope", "")))
            if is_stg:
                staging_mems.append(sid)
                continue
            rec = (ledger.get("memories") or {}).get(sid) or {}
            legacy = int(item.get("hits", item.get("retrieved_hits", 0)) or 0)
            if int(rec.get("hits") or 0) + legacy == 0 \
                    and float(item.get("created_epoch") or 0) < stale_cut:
                stale_mems.append(sid)

        drafts: List[str] = []
        mstg = ws_root / ".kb" / "docs" / "methods" / ".staging"
        if mstg.is_dir():
            drafts = [d.name for d in sorted(mstg.iterdir()) if (d / "SKILL.md").is_file()]

        promote_ready, needs_review = [], []
        for rid, rec in (ledger.get("recipes") or {}).items():
            if not isinstance(rec, dict):
                continue
            if rec.get("status") == "promote_ready":
                promote_ready.append(rid)
            elif rec.get("status") == "needs_review":
                needs_review.append(rid)

        alias_keys = set(_mem._scope_aliases().keys())
        fragments = sorted(alias_keys & scopes_seen)

        payload = {
            "ok": True,
            "memory_staging": staging_mems,
            "skill_drafts": drafts,
            "stale_memories_%dd" % args.stale_days: stale_mems,
            "promote_ready": promote_ready,
            "needs_review": needs_review,
            "scope_fragments": fragments,
        }
        print("== EAL audit (%s) ==" % now_iso())
        print("1) 记忆 .staging 积压: %d 条 %s" % (len(staging_mems), staging_mems[:12]))
        print("2) 技能草稿待审: %d 个 %s" % (len(drafts), drafts))
        print("3) %d 天零命中旧记忆: %d 条 %s" % (args.stale_days, len(stale_mems), stale_mems[:12]))
        print("4) promote_ready 配方: %s ｜ needs_review 配方: %s" % (promote_ready, needs_review))
        print("5) 碎片 scope（命中别名表，建议归一化）: %s" % (fragments or "无"))
        return out_json(payload)
    except Exception as e:
        return fail_open("audit", e)


# ---------------------------------------------------------------- CLI

def main() -> None:
    ap = argparse.ArgumentParser(prog="ws_learn.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def _common(p):
        p.add_argument("--ws-root", default=None, help="工作区根（默认脚本推导）")

    p = sub.add_parser("extract", help="seal 后抽离 Recipe + 阻力信号起草记忆（fail-open）")
    p.add_argument("--task-dir", required=True)
    p.add_argument("--seed-approved", action="store_true",
                   help="人工点名豁免门禁/冷审校验（Forward-Only 种子模式）")
    _common(p)
    p.set_defaults(fn=cmd_extract)

    p = sub.add_parser("advise", help="开局建议（纯只读知识正文，统计 fail-open）")
    p.add_argument("--product", required=True)
    p.add_argument("--query", required=True)
    p.add_argument("--out", default=None)
    p.add_argument("--top-recipes", type=int, default=2)
    p.add_argument("--top-memories", type=int, default=3)
    p.add_argument("--dry-run", action="store_true")
    _common(p)
    p.set_defaults(fn=cmd_advise)

    p = sub.add_parser("record-usage", help="(task_id, outcome) 去重记账")
    p.add_argument("--task-dir", required=True)
    p.add_argument("--outcome", required=True, choices=["pass", "block", "loop_trip"])
    p.add_argument("--reason-code", default=None)
    _common(p)
    p.set_defaults(fn=cmd_record_usage)

    p = sub.add_parser("promote-skill", help="复用>=3 次生成 .methods/.staging 草稿")
    p.add_argument("--recipe", required=True)
    p.add_argument("--slug", default=None)
    p.add_argument("--force", action="store_true")
    _common(p)
    p.set_defaults(fn=cmd_promote_skill)

    p = sub.add_parser("publish-skill", help="人工拍板发布（脱敏校验+迁出 staging+重建索引）")
    p.add_argument("--slug", required=True)
    _common(p)
    p.set_defaults(fn=cmd_publish_skill)

    p = sub.add_parser("audit", help="盘点 staging/草稿/陈旧/promote_ready/needs_review/碎片 scope")
    p.add_argument("--stale-days", type=int, default=180)
    _common(p)
    p.set_defaults(fn=cmd_audit)

    args = ap.parse_args()
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
