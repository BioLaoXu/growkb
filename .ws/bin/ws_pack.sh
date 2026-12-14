#!/usr/bin/env bash
# 把任务产物打包成客户交付压缩包（只含常规文件，输入软链自动排除）
#
# 用法：
#   ws_pack.sh -T <task_rel_path>                  # 打包单个任务
#   ws_pack.sh -P <project_rel_path> [-b b01,b02]  # 打包项目下若干批次（默认全部任务）
#   ws_pack.sh -T <task> -f zip                    # 输出 zip（Windows 客户更友好）
#   ws_pack.sh -T <task> -o <输出目录>              # 指定输出目录（默认就地，见下）
#   ws_pack.sh -T <task> -S                        # 存在 delivery/ 时额外附上 scripts/ 源码
#
# 蓝图 2.1 stage 5（v1.1）：任务存在 delivery/ 时，只以 delivery/ 为根打客户包
# （不裹任务目录前缀、不含 scripts/logs/.ws_state），打包前先过 ws_report_lint.py；
# 无 delivery/ 的历史任务保持向后兼容（补排 report_spec/delivery_manifest/
# delivery_outline 三份声明式文件）。
#
# 输出位置：默认**就地** —— 单任务打包落在任务目录内，项目批次打包落在项目目录内。
#   交付包跟着任务走：回溯时在任务目录里就能看到成品，不用再去别处找。
# 文件命名：<合同号>_<任务或批次>_<日期>.tar.gz
# 包内结构：<任务目录名>/文件…（不含深层路径、不含输入软链、不含已有的包）

set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_lib.sh"

task_rel=""; proj_rel=""; batches=""; fmt="${WS_PACK_FORMAT:-tar.gz}"; outdir=""; include_scripts=0

# FIX-P2-03：--include-scripts 长参数（等效 -S），先于 getopts 摘除
_pack_args=()
for _a in "$@"; do
  case "$_a" in
    --include-scripts) include_scripts=1 ;;
    *) _pack_args+=("$_a") ;;
  esac
done
set -- "${_pack_args[@]}"

while getopts ":T:P:b:f:o:Sh" opt; do
  case "$opt" in
    T) task_rel="$OPTARG" ;;
    P) proj_rel="$OPTARG" ;;
    b) batches="$OPTARG" ;;
    f) fmt="$OPTARG" ;;
    o) outdir="$OPTARG" ;;
    S) include_scripts=1 ;;
    h) usage_die "用法：ws_pack.sh -T <task_rel_path> | -P <project_rel_path> [-b b01,b02] [-f tar.gz|zip] [-o <dir>] [-S]" ;;
    *) usage_die "未知参数 -$OPTARG" ;;
  esac
done

[[ "$fmt" == "tar.gz" || "$fmt" == "zip" ]] || die "格式只支持 tar.gz 或 zip"
[[ -n "$task_rel" || -n "$proj_rel" ]] || usage_die "必须用 -T 指定任务，或用 -P 指定项目"

batch_of() { sed -n 's/^batch:[[:space:]]*//p' "$1/.meta.yaml" 2>/dev/null | head -1; }

# ---------- 收集待打包的任务目录 ----------
tasks=()
if [[ -n "$task_rel" ]]; then
  task_rel="${task_rel%/}"
  [[ -d "$WS_ROOT/$task_rel" ]] || die "任务目录不存在：$task_rel"
  tasks+=("$WS_ROOT/$task_rel")
else
  proj_rel="${proj_rel%/}"
  pabs="$WS_ROOT/$proj_rel"
  [[ -d "$pabs" ]] || die "项目目录不存在：$proj_rel"
  want=()
  [[ -n "$batches" ]] && IFS=',' read -ra want <<< "$batches"
  for d in "$pabs"/[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_*; do
    [[ -d "$d" ]] || continue
    if [[ ${#want[@]} -gt 0 ]]; then
      b="$(batch_of "$d")"; skip=1
      for w in "${want[@]}"; do [[ "$b" == "$w" ]] && skip=0; done
      [[ $skip -eq 1 ]] && continue
    fi
    tasks+=("$d")
  done
fi

[[ ${#tasks[@]} -gt 0 ]] || die "没有匹配到待打包的任务"

# ---------- 命名 ----------
first_meta="${tasks[0]}/.meta.yaml"
[[ -f "$first_meta" ]] || die "缺少 .meta.yaml：${tasks[0]}"
contract="$(sed -n 's/^contract:[[:space:]]*//p' "$first_meta" | head -1)"
[[ -n "$contract" ]] || contract="nocontract"

if [[ ${#tasks[@]} -eq 1 ]]; then
  name_part="$(basename "${tasks[0]}")"
  name_part="${name_part:9}"                 # 去掉 YYYYMMDD_ 前缀
else
  bs=()
  for t in "${tasks[@]}"; do
    b="$(batch_of "$t")"; [[ -n "$b" ]] && bs+=("$b")
  done
  name_part="batch-$(IFS='-'; echo "${bs[*]:-all}")"
fi

# 默认就地：单任务 → 任务目录；项目批次 → 项目目录
if [[ -z "$outdir" ]]; then
  if [[ ${#tasks[@]} -eq 1 ]]; then
    outdir="${tasks[0]}"
  else
    outdir="$WS_ROOT/$proj_rel"
  fi
fi
# v3.7（四.3）：mktemp 临时物统一落 WS_TMP_ROOT（默认 /data/tmp），不占根分区
export TMPDIR="${WS_TMP_ROOT:-/data/tmp}"
mkdir -p "$TMPDIR" 2>/dev/null || true
mkdir -p "$outdir"
out="$outdir/${contract}_${name_part}_$(today).${fmt}"
rel_out="${out#$WS_ROOT/}"          # META 里存相对工作空间根目录的路径，换机器也不失效
[[ -e "$out" ]] && die "目标压缩包已存在：$rel_out（请先移走或改名，避免覆盖已交付文件）"

# ---------- 交付 Lint 前置拦截（SYS-G10：ERROR 阻断打包） ----------
for t in "${tasks[@]}"; do
  if [[ -d "$t/delivery" ]]; then
    python3 "$WS_ROOT/.ws/bin/ws_report_lint.py" --task-dir "$t" \
      || die "交付 Lint 未通过（绝对路径/闭包/Emoji/AI 套词硬拦截），打包中止：$t"
  fi
done

# ---------- 文件清单 → staging（delivery 优先，双格式统一） ----------
list="$(mktemp)"
cleanup() {
  local rc=0
  rm -f "$list" || rc=$?
  if [[ -n "${stage:-}" ]]; then rm -rf "$stage" || rc=$?; fi
  return "$rc"
}
trap cleanup EXIT
stage="$(mktemp -d)"

for t in "${tasks[@]}"; do
  tname="$(basename "$t")"
  if [[ ${#tasks[@]} -eq 1 ]]; then prefix="$stage"; else prefix="$stage/$tname"; fi
  if [[ -d "$t/delivery" ]]; then
    # 蓝图 2.1 stage 5：delivery/ 为包根；-S 时显式另附 scripts/ 源码
    # BUG-S5-01：_find_targets 必须在 while 之前初始化，否则未定义数组展开为空，
    # find 无路径参数会扫当前工作目录（全仓递归）→ delivery 任务 100% 打包失败
    # FIX-P2-03：排除隐藏文件；仅 --include-scripts/-S 时追加扫 scripts/
    _find_targets=("$t/delivery")
    [[ "$include_scripts" -eq 1 && -d "$t/scripts" ]] && _find_targets+=("$t/scripts")
    while IFS= read -r -d '' f; do
      rel="${f#"$t"/}"
      if [[ "$rel" == delivery/* ]]; then
        dest_rel="${rel#delivery/}"
      elif [[ "$include_scripts" -eq 1 && "$rel" == scripts/* ]]; then
        dest_rel="$rel"
      else
        continue
      fi
      mkdir -p "$prefix/$(dirname "$dest_rel")"
      cp -p "$f" "$prefix/$dest_rel"
      printf '%s\0' "$rel" >> "$list"
    done < <(find "${_find_targets[@]}" -type f \
        ! -name '.*' ! -name '*.tar.gz' ! -name '*.zip' -print0 2>/dev/null)
  else
    # 向后兼容：历史无 delivery/ 任务按原有排除清单打包
    # v1.1（CHK-4）：补排三份声明式文件
    while IFS= read -r -d '' f; do
      rel="${f#"$t"/}"
      mkdir -p "$prefix/$(dirname "$rel")"
      cp -p "$f" "$prefix/$rel"
      printf '%s\0' "$rel" >> "$list"
    done < <(find "$t" -type f \
        ! -name '.*' ! -name 'plan.md' ! -name 'report.md' ! -name 'ACCEPTANCE.md' \
        ! -name 'contract.yaml' ! -name 'REVIEW_VERDICT.json' ! -name 'run_manifest.json' \
        ! -name 'report_spec.yaml' ! -name 'delivery_manifest.yaml' ! -name 'delivery_outline.yaml' \
        ! -path "$t/.ws_state/*" ! -path "$t/results/logs/*" \
        ! -name '*.tar.gz' ! -name '*.zip' -print0)
  fi
done
nfile=$(find "$stage" -type f | wc -l)
[[ "$nfile" -gt 0 ]] || die "待打包任务里没有常规文件（软链、空目录与已有压缩包均不计）"

# ---------- 打包（staging 统一双格式，布局与历史一致：单任务根 = 包根） ----------
if [[ "$fmt" == "tar.gz" ]]; then
  tar czf "$out" -C "$stage" .
else
  command -v zip >/dev/null 2>&1 || die "未找到 zip 命令，请改用 -f tar.gz"
  (cd "$stage" && zip -qr "$out" .)
fi

size="$(du -h "$out" | cut -f1)"
md5="$(md5sum "$out" | cut -d' ' -f1)"

# ---------- 回填 .meta.yaml（v3.6：走 ws_meta.py set-deliverable 嵌套键原子写入） ----------
for t in "${tasks[@]}"; do
  [[ -f "$t/.meta.yaml" ]] || continue
  python3 "$WS_ROOT/.ws/bin/ws_meta.py" set-deliverable "$t" --packed "$rel_out" >/dev/null \
    || warn "deliverable.packed 回填失败：$t"
done

cat <<EOF

[完成] 交付压缩包
  文件：$rel_out
  大小：$size　文件数：$nfile　格式：$fmt
  MD5  ：$md5
  含任务：${#tasks[@]} 个（各 .meta.yaml 的 deliverable.packed 已回填）
  提醒：包内不含输入软链与已有的包；调用 .ws/bin/ws_deliver.sh 同步时也会跳过压缩包
EOF
