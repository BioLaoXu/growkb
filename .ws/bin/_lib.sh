#!/usr/bin/env bash
# 工作空间脚手架公共函数库（被 bin/ 下各脚本 source，不直接执行）

# 脚本位于 <工作空间>/.ws/bin/，故往上两级才是工作空间根
WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export WS_ROOT

# v3.7 Step2：统一配置中心引导（env > .ws/config.yaml > 内建默认；fail-open）
# export-env 不覆写已存在的环境变量，重复 source 安全
WS_CONFIG_PY="$WS_ROOT/.ws/bin/ws_config.py"
# BUG-V37-1 补强 A：用"当前机器确定可用"的解释器执行 export-env（env WS_PYTHON 可执行 > python3），
# 使配置加载与 config.yaml 里可能失效的 tools.python 解耦——即使 WS_PYTHON 指向不存在路径，
# 其余配置（report_root/port 等）仍正常加载
_EXPORT_PY="${WS_PYTHON:-}"
if [[ -z "$_EXPORT_PY" ]] || ! command -v "$_EXPORT_PY" >/dev/null 2>&1; then
  _EXPORT_PY="python3"
fi
if command -v "$_EXPORT_PY" >/dev/null 2>&1 && [[ -f "$WS_CONFIG_PY" ]]; then
  eval "$("$_EXPORT_PY" "$WS_CONFIG_PY" export-env 2>/dev/null)" || true
fi
unset _EXPORT_PY
WS_REPORT_ROOT="${WS_REPORT_ROOT:-/data/Report}"
# tools.python 绝对路径前置到 PATH：全仓裸 python3 调用统一解析到配置解释器（防 PATH 干扰）
# 仅当 WS_PYTHON 指向带目录成分的真实可执行文件路径时执行
if [[ -n "${WS_PYTHON:-}" && -x "$WS_PYTHON" && "$WS_PYTHON" == */* ]]; then
  _py_bin_dir="$(dirname "$WS_PYTHON")"
  case ":$PATH:" in *":$_py_bin_dir:"*) ;; *) export PATH="$_py_bin_dir:$PATH" ;; esac
fi

TEMPLATE_DIR="$WS_ROOT/.ws/templates"
PROJECTS_DIR="$WS_ROOT/projects"
SCRATCH_DIR="$WS_ROOT/scratch"

die()  { printf '[ERROR] %s\n' "$*" >&2; exit 1; }
info() { printf '[INFO] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*" >&2; }

# BUG-V37-1：导出后校验 WS_PYTHON/WS_RSCRIPT 在本机可执行，失效即 warn 回落通用命令名
if [[ -n "${WS_PYTHON:-}" ]] && ! command -v "$WS_PYTHON" >/dev/null 2>&1; then
  warn "配置的 WS_PYTHON=$WS_PYTHON 不存在或不可执行，回落 python3"
  export WS_PYTHON="python3"
fi
if [[ -n "${WS_RSCRIPT:-}" ]] && ! command -v "$WS_RSCRIPT" >/dev/null 2>&1; then
  warn "配置的 WS_RSCRIPT=$WS_RSCRIPT 不存在或不可执行，回落 Rscript"
  export WS_RSCRIPT="Rscript"
fi

today()   { date +%Y%m%d; }
isodate() { date +%F; }

# 名称校验：仅允许 a-z 0-9 . _ -，且以字母或数字开头
validate_name() {
  local s="$1" what="${2:-名称}"
  [[ -n "$s" ]] || die "$what 不能为空"
  [[ "$s" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]] \
    || die "非法$what '$s'：只允许字母数字及 . _ - ，且首字符为字母或数字"
}

# slug 严格小写
validate_slug() {
  local s="$1"
  validate_name "$s" "任务 slug"
  [[ "$s" =~ ^[a-z0-9][a-z0-9._-]*$ ]] \
    || die "任务 slug '$s' 必须为小写（用 - 连接单词，如 peak-anno）"
}

# 由 产品/年份/项目目录名 推导生产目录（模板顺序来自 org.product_dir_templates，v3.7 Step2）
_product_templates() {
  local product="$1" year="$2" tpls=""
  if command -v "${WS_PYTHON:-python3}" >/dev/null 2>&1 && [[ -f "$WS_CONFIG_PY" ]]; then
    tpls="$("${WS_PYTHON:-python3}" "$WS_CONFIG_PY" get org.product_dir_templates 2>/dev/null \
      | "${WS_PYTHON:-python3}" -c 'import json,sys
try:
    for t in json.load(sys.stdin):
        print(t.replace("{product}", sys.argv[1]).replace("{year}", sys.argv[2]))
except Exception:
    pass' "$product" "$year" 2>/dev/null)"
  fi
  if [[ -z "$tpls" ]]; then
    printf '%s\n' "${product}_project_${year}" "${product}_${year}"   # fail-open 兜底
  else
    printf '%s\n' "$tpls"
  fi
}

resolve_source() {
  local product="$1" year="$2" site="$3"
  local base="${WS_REPORT_ROOT:-/data/Report}"
  local t
  while IFS= read -r t; do
    [[ -z "$t" ]] && continue
    [[ -d "$base/$t/$site" ]] && { printf '%s\n' "$base/$t/$site"; return 0; }
  done < <(_product_templates "$product" "$year")
  return 1
}

# 渲染模板：render_template <tmpl文件> <KEY> <VAL> ...
render_template() {
  local tmpl="$1"; shift
  [[ -f "$tmpl" ]] || die "模板不存在：$tmpl"
  local out key val
  out="$(cat "$tmpl")"
  while [[ $# -gt 0 ]]; do
    key="$1"; val="$2"; shift 2
    out="${out//\{\{$key\}\}/$val}"
  done
  printf '%s\n' "$out"
}

# 建立软链（已存在则跳过）
link_if_absent() {
  local target="$1" link="$2"
  if [[ -e "$link" || -L "$link" ]]; then
    info "软链已存在，跳过：${link#$WS_ROOT/}"
    return 0
  fi
  ln -s "$target" "$link" && info "软链：${link#$WS_ROOT/} -> $target"
}

# 从生产项目目录名提取合同主编号（用于跨物种/跨批次聚合）
# 正则顺序来自 org.contract_extract_patterns（须 bash ERE 兼容；v3.7 Step2 参数化）
_contract_patterns() {
  if command -v "${WS_PYTHON:-python3}" >/dev/null 2>&1 && [[ -f "$WS_CONFIG_PY" ]]; then
    "${WS_PYTHON:-python3}" "$WS_CONFIG_PY" get org.contract_extract_patterns 2>/dev/null \
      | "${WS_PYTHON:-python3}" -c 'import json,sys
try:
    for p in json.load(sys.stdin):
        print(p)
except Exception:
    pass' 2>/dev/null && return 0
  fi
  printf '%s\n' '(SP[0-9]{5,})' '(XJYF-[A-Za-z0-9]+)' '^[0-9]{8}_(.+)$'  # fail-open 兜底
}

derive_contract() {
  local site="$1" pat
  while IFS= read -r pat; do
    [[ -z "$pat" ]] && continue
    if [[ "$site" =~ $pat ]] && [[ -n "${BASH_REMATCH[1]:-}" ]]; then
      printf '%s\n' "${BASH_REMATCH[1]}"; return 0
    fi
  done < <(_contract_patterns)
  local first="${site%%_*}"
  if [[ "$first" =~ ^[0-9]{6,}$ ]];        then printf '%s\n' "$first"; return 0; fi
  printf '%s\n' "$site"
}

# 统计目录下已有的任务目录数（<YYYYMMDD>_*），用于推导批次号
count_tasks() {
  local dir="$1" n=0 d
  [[ -d "$dir" ]] || { printf '0\n'; return 0; }
  for d in "$dir"/[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_*; do
    [[ -d "$d" ]] && n=$((n + 1))
  done
  printf '%d\n' "$n"
}

usage_die() { printf '%s\n' "$1" >&2; exit 1; }

# 读取项目级 .project.yaml 的一个字段（文件不存在或字段为空都返回空串）
read_project_field() {
  python3 - "$1" "$2" <<'PYEOF'
import sys
try:
    import yaml
    d = yaml.safe_load(open(sys.argv[1], encoding='utf-8')) or {}
    v = d.get(sys.argv[2])
    print('' if v is None else v)
except Exception:
    print('')
PYEOF
}
