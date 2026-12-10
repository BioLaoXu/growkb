#!/usr/bin/env bash
# ControlTower 看板服务：start / stop / restart
# 页面：http://localhost:8792/   （静态文件 + /api/state + 写操作 API，绑定 127.0.0.1）
BIN="$(cd "$(dirname "$0")" && pwd)"
export WS_TMP_ROOT="${WS_TMP_ROOT:-/data/tmp}"   # 临时根目录单一参数（默认 /data/tmp，禁写根分区 /tmp）
# v3.7 修复（BUG-6.6）：找 PID/探活与启动端口同一事实源——旧版 6 处硬编码 8792，
# WS_BOARD_PORT 起并行实例时 stop/restart 会找错进程
PORT="${WS_BOARD_PORT:-8792}"
case "${1:-start}" in
  start)
    PID=$(ss -ltnp 2>/dev/null | grep ":$PORT " | grep -oP 'pid=\K[0-9]+' | head -1)
    [[ -n "$PID" ]] && { echo "$PORT 已被 pid=$PID 占用，先停止"; kill "$PID"; sleep 1; }
    nohup python3 "$BIN/ws_board.py" >> "$WS_TMP_ROOT/ws_board.log" 2>&1 &
    sleep 1
    curl -s -o /dev/null -w "看板服务：HTTP %{http_code}\n" "http://127.0.0.1:$PORT/api/state"
    echo "页面：http://localhost:$PORT/   日志：$WS_TMP_ROOT/ws_board.log" ;;
  stop)
    PID=$(ss -ltnp 2>/dev/null | grep ":$PORT " | grep -oP 'pid=\K[0-9]+' | head -1)
    [[ -n "$PID" ]] && { kill "$PID"; echo "已停止 pid=$PID"; } || echo "未在运行" ;;
  restart) "$0" stop; sleep 1; "$0" start ;;
  *) echo "用法：ws_board.sh start|stop|restart" ;;
esac
