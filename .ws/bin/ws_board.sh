#!/usr/bin/env bash
# ControlTower 看板服务：start / stop / restart
# 页面：http://localhost:<port>/   （静态文件 + /api/state + 写操作 API，绑定回环地址）
# BUG-V37-5.1：source _lib.sh 接统一配置——board.port / paths.tmp_root / tools.python
# 随 config.yaml 生效；env（WS_BOARD_PORT/WS_TMP_ROOT）仍最高优先（export-env 不覆写）
BIN="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=_lib.sh
source "$BIN/_lib.sh"
PORT="${WS_BOARD_PORT:-8792}"
case "${1:-start}" in
  start)
    PID=$(ss -ltnp 2>/dev/null | grep ":$PORT " | grep -oP 'pid=\K[0-9]+' | head -1)
    [[ -n "$PID" ]] && { echo "$PORT 已被 pid=$PID 占用，先停止"; kill "$PID"; sleep 1; }
    mkdir -p "$WS_TMP_ROOT"
    nohup "${WS_PYTHON:-python3}" "$BIN/ws_board.py" >> "$WS_TMP_ROOT/ws_board.log" 2>&1 &
    sleep 1
    curl -s -o /dev/null -w "看板服务：HTTP %{http_code}\n" "http://127.0.0.1:$PORT/api/state"
    echo "页面：http://localhost:$PORT/   日志：$WS_TMP_ROOT/ws_board.log" ;;
  stop)
    PID=$(ss -ltnp 2>/dev/null | grep ":$PORT " | grep -oP 'pid=\K[0-9]+' | head -1)
    [[ -n "$PID" ]] && { kill "$PID"; echo "已停止 pid=$PID"; } || echo "未在运行" ;;
  restart) "$0" stop; sleep 1; "$0" start ;;
  *) echo "用法：ws_board.sh start|stop|restart" ;;
esac
