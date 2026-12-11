#!/usr/bin/env bash
# ws_init.sh — v3.7 Step3 新机/新用户初始化向导
#
# 一键从 example 模板初始化本机配置并验证可用：
#   1. 生成本机差量 .ws/config.yaml（只写与内建默认不同的项，缺省继承默认）
#   2. 缺失时复制 .codebuddy/settings.json 与 .codebuddy/agents.config.yaml 模板
#   3. 检查 ControlTower 扩展是否残留硬编码路径，提示 VS Code 设置兜底项
#   4. 自动运行 ws_agents_sync.py 与 ws_check.sh 验证本机可用
#
# 用法：
#   ws_init.sh                  # 交互式：逐项询问，回车取探测默认值
#   ws_init.sh --defaults       # 全部接受探测默认值，不询问（可脚本化）
#   ws_init.sh --dry-run        # 只打印计划，不写任何文件
#   ws_init.sh --force          # config.yaml 已存在时先备份（.bak.<时间戳>）再重建
#                               # 重建时旧 config.yaml 的已知键值会作为预填默认
#   ws_init.sh --root <dir>     # 指定目标工作空间根（默认本脚本所在工作空间；测试夹具用）
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_lib.sh"

ASSUME_DEFAULTS=0 DRY_RUN=0 FORCE=0 INIT_ROOT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --defaults) ASSUME_DEFAULTS=1 ;;
    --dry-run)  DRY_RUN=1 ;;
    --force)    FORCE=1 ;;
    --root)     INIT_ROOT="${2:-}"; shift ;;
    *) usage_die "未知参数：$1（支持 --defaults --dry-run --force --root <dir>）" ;;
  esac
  shift
done
[[ -z "$INIT_ROOT" ]] && INIT_ROOT="$WS_ROOT"
[[ -d "$INIT_ROOT" ]] || die "目标工作空间根不存在：$INIT_ROOT"
CONFIG_YAML="$INIT_ROOT/.ws/config.yaml"
if [[ -f "$CONFIG_YAML" && $FORCE -eq 0 && $DRY_RUN -eq 0 ]]; then
  die ".ws/config.yaml 已存在（防覆盖）。确认重建请加 --force（旧文件自动备份为 .bak.<时间戳>）"
fi

# 模板与配置加载器：优先目标根自带（迁移副本场景），回落本脚本所在工作空间
tmpl() {  # tmpl <相对路径> → 打印第一个存在的模板路径
  [[ -f "$INIT_ROOT/$1" ]] && { printf '%s\n' "$INIT_ROOT/$1"; return 0; }
  [[ -f "$WS_ROOT/$1" ]] && { printf '%s\n' "$WS_ROOT/$1"; return 0; }
  return 1
}
EXAMPLE_YAML="$(tmpl .ws/config.example.yaml)" \
  || die "缺模板 .ws/config.example.yaml（目标根与本脚本工作空间均未找到）"
SETTINGS_EX="$(tmpl .codebuddy/settings.example.json || true)"
AGENTS_EX="$(tmpl .codebuddy/agents.config.example.yaml || true)"
# 配置加载层：优先目标根自带的 ws_config.py（其 DEFAULTS 才是该目标的内建默认）
CFG_PY="$INIT_ROOT/.ws/bin/ws_config.py"
[[ -f "$CFG_PY" ]] || CFG_PY="$WS_ROOT/.ws/bin/ws_config.py"
PYBIN="${WS_PYTHON:-python3}"

info "工作空间初始化目标：$INIT_ROOT"
"$PYBIN" -c 'import yaml' 2>/dev/null || true   # 仅探测，PyYAML 缺失时用标准库兜底

# ---------- 探测默认值 ----------
detect_abs() {  # 探测命令绝对路径；找不到返回空串
  local p
  p="$(command -v "$1" 2>/dev/null || true)"
  printf '%s\n' "$p"
}
PY_DEF="$(detect_abs python3)"
RS_DEF="$(detect_abs Rscript)"
TMP_DEF="/data/tmp"; [[ -d "$TMP_DEF" ]] || TMP_DEF="${TMPDIR:-/tmp}/ws_tmp"
PORT_DEF="${WS_BOARD_PORT:-8792}"

# 已有 config.yaml 时的预填默认（--force 重建不丢本机值）
declare -A OLD=()
if [[ -f "$INIT_ROOT/.ws/config.yaml" ]]; then
  OLD_OUT="$("$PYBIN" - "$INIT_ROOT/.ws/config.yaml" <<'PYEOF'
import sys
try:
    import yaml
    d = yaml.safe_load(open(sys.argv[1], encoding='utf-8')) or {}
except Exception:
    d = {}
def dig(sec, leaf):
    v = (d.get(sec) or {})
    return v.get(leaf) if isinstance(v, dict) else None
for sec, leaf in [('paths','tmp_root'), ('paths','report_root'),
                  ('tools','python'), ('tools','rscript'),
                  ('kb','git_remote'), ('board','port')]:
    v = dig(sec, leaf)
    if v is not None:
        print('%s.%s=%s' % (sec, leaf, v))
PYEOF
)"
  while IFS='=' read -r k v; do
    [[ -n "$k" ]] && OLD["$k"]="$v"
  done <<< "$OLD_OUT"
fi

# BUG-V37-1：校验旧预填的解释器在当前机器是否可执行，失效即丢弃（回落现场探测值），
# 防止 --force 重建把已失效的旧路径原样写回 config.yaml
for _k in tools.python tools.rscript; do
  if [[ -n "${OLD[$_k]:-}" ]] && ! command -v "${OLD[$_k]}" >/dev/null 2>&1; then
    warn "旧配置 ${OLD[$_k]} 在本机不可执行，丢弃该预填项"
    unset "OLD[$_k]"
  fi
done
unset _k

# ---------- 逐项收集 ----------
ask() {  # ask <说明> <默认值> → REPLY_；--defaults 时直接取默认
  local what="$1" def="$2"
  if [[ $ASSUME_DEFAULTS -eq 1 ]]; then REPLY_="$def"; return 0; fi
  read -r -p "  $what [$def]: " REPLY_ || REPLY_="$def"
  [[ -z "$REPLY_" ]] && REPLY_="$def"
}
echo "== 请确认本机配置（回车取方括号默认值）=="
ask "python3 解释器绝对路径（防 PATH 干扰；留空沿用通用命令名）" "${OLD[tools.python]:-$PY_DEF}"
PY_VAL="$REPLY_"
ask "Rscript 绝对路径（留空沿用通用命令名）" "${OLD[tools.rscript]:-$RS_DEF}"
RS_VAL="$REPLY_"
ask "临时目录根" "${OLD[paths.tmp_root]:-$TMP_DEF}"
TMP_VAL="$REPLY_"
ask "生产报告根（不存在则留空继承默认）" "${OLD[paths.report_root]:-/data/Report}"
REPORT_VAL="$REPLY_"; [[ -d "$REPORT_VAL" ]] || { REPORT_VAL=""; warn "报告根不存在，本项不写入（继承默认）"; }
ask "知识库远端 git 地址（留空=ws_kb.sh 只本地 commit）" "${OLD[kb.git_remote]:-}"
KB_VAL="$REPLY_"
ask "看板端口" "${OLD[board.port]:-$PORT_DEF}"
PORT_VAL="$REPLY_"

# --force 重建：先备份旧 config.yaml（此时代码尚未写入新文件）
if [[ $DRY_RUN -eq 0 && $FORCE -eq 1 && -f "$CONFIG_YAML" ]]; then
  BAK="$CONFIG_YAML.bak.$(date +%Y%m%d%H%M%S)"
  cp "$CONFIG_YAML" "$BAK" && info "旧 config.yaml 已备份：${BAK#"$INIT_ROOT"/}"
fi

# 差量过滤：与内建默认同值的项不写入（config.yaml 只保留本机事实）
"$PYBIN" - "$CFG_PY" "$INIT_ROOT/.ws/config.yaml" \
  "$PY_VAL" "$RS_VAL" "$TMP_VAL" "$REPORT_VAL" "$KB_VAL" "$PORT_VAL" "$DRY_RUN" <<'PYEOF3'
import sys, json, os

cfg_py, target_yaml, py_v, rs_v, tmp_v, rep_v, kb_v, port_v, dry = sys.argv[1:10]
sys.path.insert(0, os.path.dirname(cfg_py))
import ws_config
D = ws_config.DEFAULTS

def dig(path):
    d = D
    for k in path.split('.'):
        if not isinstance(d, dict) or k not in d:
            return object()   # 哨兵：默认里没有的键一律写入
        d = d[k]
    return d

cand = {'tools.python': py_v, 'tools.rscript': rs_v,
        'paths.tmp_root': tmp_v, 'paths.report_root': rep_v,
        'kb.git_remote': kb_v}
try:
    cand['board.port'] = int(port_v)
except ValueError:
    pass   # 非法端口交给默认，不写入

diff = {}
for key, val in cand.items():
    if val in (None, ''):
        continue
    if dig(key) != val:   # 同值项不写，保持差量最小
        sec, leaf = key.split('.', 1)
        diff.setdefault(sec, {})[leaf] = val

lines = ['# 由 ws_init.sh 生成的本机差量配置（只写与内建默认不同的项）',
         '# 缺省字段自动继承 ws_config.py 内建默认；本文件不入 Git（.gitignore）',
         'schema_version: 1', '']
for sec in ('paths', 'org', 'board', 'tools', 'kb', 'backup', 'host', 'harness'):
    if sec not in diff:
        continue
    lines.append('%s:' % sec)
    for leaf, val in diff[sec].items():
        lines.append('  %s: %s' % (leaf, json.dumps(val)))
    lines.append('')

content = '\n'.join(lines)
if dry == '1':
    print('---- 计划写入 %s ----' % target_yaml)
    print(content if content.strip().count('\n') > 3 else content)
    print('---- 计划复制：settings.json / agents.config.yaml（缺失时） ----')
    sys.exit(0)
if not any(l and not l.startswith('#') and l != 'schema_version: 1' for l in lines):
    print('[init] 全部取值与内建默认相同，仅写 schema_version 头')
os.makedirs(os.path.dirname(target_yaml), exist_ok=True)
with open(target_yaml, 'w', encoding='utf-8') as fh:
    fh.write(content)
print('[init] 已写入 %s' % target_yaml)
PYEOF3

# ---------- 复制其余模板（缺失时，不覆盖已有） ----------
if [[ $DRY_RUN -eq 0 ]]; then
  mkdir -p "$INIT_ROOT/.codebuddy"
  if [[ -n "$SETTINGS_EX" && ! -f "$INIT_ROOT/.codebuddy/settings.json" ]]; then
    cp "$SETTINGS_EX" "$INIT_ROOT/.codebuddy/settings.json"
    info "已复制 .codebuddy/settings.json（来自 example 模板）"
  fi
  if [[ -n "$AGENTS_EX" && ! -f "$INIT_ROOT/.codebuddy/agents.config.yaml" ]]; then
    cp "$AGENTS_EX" "$INIT_ROOT/.codebuddy/agents.config.yaml"
    info "已复制 .codebuddy/agents.config.yaml（来自 example 模板）"
  fi
fi

# ---------- ControlTower 扩展硬编码检查 + VS Code 设置提示 ----------
EXT_DIST="$INIT_ROOT/extensions/controltower-sidebar/dist/extension.js"
if [[ -f "$EXT_DIST" ]] && grep -qE '/data/[A-Za-z]|/home/[A-Za-z]' "$EXT_DIST"; then
  warn "扩展 dist/extension.js 检测到硬编码路径，建议改用 controltower.workspaceRoot 设置兜底"
fi
echo "[hint] 建议写入 VS Code/CodeBuddy 用户设置（未打开工作区文件夹时的兜底）："
echo "       \"controltower.workspaceRoot\": \"$INIT_ROOT\""
echo "       \"controltower.port\": $PORT_VAL"

# ---------- 验证（目标根即本工作空间时才执行；夹具目标跳过） ----------
if [[ $DRY_RUN -eq 1 || "$INIT_ROOT" != "$WS_ROOT" ]]; then
  info "跳过验证步骤（dry-run 或测试夹具目标）"
  exit 0
fi
info "运行 ws_agents_sync.py 渲染智能体配置..."
"$PYBIN" "$WS_ROOT/.ws/bin/ws_agents_sync.py" || warn "ws_agents_sync.py 非零退出，请人工检查"
info "运行 ws_check.sh 本机体检（只读）..."
bash "$WS_ROOT/.ws/bin/ws_check.sh" || warn "ws_check.sh 报告存在问题，请人工检查"
info "初始化完成。"
