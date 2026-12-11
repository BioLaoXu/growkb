/** 共享看板宿主（v2.1 二.1）：侧边栏与编辑区宽屏面板零重复复用。
 *  - renderBoardHtml：读取 .ws/board/index.html 真实 DOM/样式（V2-01 修复），
 *    CSP 用 cspSource + unsafe-inline（V2-02：nonce 与 unsafe-inline 并存会被忽略）；
 *  - handleBoardMessage：fetch 代理（GET/POST /api/*）、openTaskFile、copyText、session、openFullBoard。 */
import * as vscode from 'vscode';
import * as fs from 'fs';
import * as path from 'path';
import { ServerManager } from './serverManager';
import { SessionBridge } from './sessionBridge';

const SHIM_JS = `
// ---- ControlTower Webview 适配层（在 app.js 之前注入）----
const vscode = acquireVsCodeApi();
window.ctSeq = 0; window.ctPending = new Map();
window.addEventListener('message', function (ev) {
  var m = ev.data;
  if (!m) return;
  if (m.type === 'fetchResponse' && window.ctPending.has(m.reqId)) {
    var resolve = window.ctPending.get(m.reqId);
    window.ctPending.delete(m.reqId);
    resolve(m);
  } else if (m.type === 'reload' && typeof load === 'function') {
    load();
  }
});
// fetch shim：拦截 /api/* 走 Extension Host 代理，返回 Response 形状
var origFetch = typeof fetch === 'function' ? fetch.bind(window) : null;
window.fetch = async function (url, opts) {
  var u = String(url || '');
  if (u.indexOf('/api/') === 0) {
    var reqId = ++window.ctSeq;
    var body;
    if (opts && typeof opts.body === 'string') { try { body = JSON.parse(opts.body); } catch (e) { body = opts.body; } }
    vscode.postMessage({ type: 'fetch', reqId: reqId, method: (opts && opts.method) || 'GET', path: u, body: body });
    var resp = await new Promise(function (resolve) { window.ctPending.set(reqId, resolve); });
    return { ok: resp.status >= 200 && resp.status < 300, status: resp.status,
             json: async function () { return resp.body; }, text: async function () { return JSON.stringify(resp.body); } };
  }
  if (origFetch) return origFetch(url, opts);
  return Promise.reject(new Error('blocked: ' + u));
};
// window.open shim：/ 开头路径 → 编辑器打开（信息卡 [查看] 用）
window.open = function (url) {
  var u = String(url || '');
  if (u.indexOf('/') === 0) vscode.postMessage({ type: 'openTaskFile', relPath: u.replace(/^\\/+/, '') });
  return null;
};
// clipboard shim → Extension Host（webview 内 navigator.clipboard 易静默失败）
try {
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: {
    writeText: function (t) { vscode.postMessage({ type: 'copyText', text: String(t) }); return Promise.resolve(); },
  }});
} catch (e) { /* 老宿主只读 navigator：app.js 自带 execCommand 兜底 */ }
// localStorage 沙箱兜底（部分宿主 iframe 抛 SecurityError）
var LS_OK = true;
try { window.localStorage.getItem('__ct_probe'); } catch (e) { LS_OK = false; }
if (!LS_OK) {
  var ctMem = {};
  Object.defineProperty(window, 'localStorage', { configurable: true, value: {
    getItem: function (k) { return (k in ctMem ? ctMem[k] : null); },
    setItem: function (k, v) { ctMem[k] = String(v); },
    removeItem: function (k) { delete ctMem[k]; },
  }});
}
// 会话桥：列表/弹层按钮在插件内走原生命令；纯浏览器无 ctBridge 自动降级
window.ctBridge = {
  openSession: function (sid) { vscode.postMessage({ type: 'session', sessionId: sid, mode: 'open' }); },
  resumeSession: function (sid) { vscode.postMessage({ type: 'session', sessionId: sid, mode: 'resume' }); },
};
`;

const RESPONSIVE_CSS = `
<style>
/* 侧边栏窄屏适配（v2.1 二.2）：横向滚动看全 8 列，padding 收紧 */
.tbl-wrap { overflow-x: auto; width: 100%; }
.tbl-wrap table { min-width: 760px; }
@media (max-width: 720px) {
  body { padding: 8px; }
  .bar input { width: 100% !important; }
  .wrap { padding: 0 2px; }
  details input, details textarea { width: 100% !important; max-width: 100%; }
}
</style>
`;

export function renderBoardHtml(
  webview: vscode.Webview,
  boardDir: string,
  opts: { responsive?: boolean } = {}
): string {
  const idxPath = path.join(boardDir, 'index.html');
  if (!fs.existsSync(idxPath)) {
    return '<html><body><h3>ControlTower：未找到 ' + idxPath + '</h3></body></html>';
  }
  const raw = fs.readFileSync(idxPath, 'utf-8');   // V2-01：真实读取网页
  const style = (raw.match(/<style>[\s\S]*?<\/style>/) || [''])[0];
  let body = (raw.match(/<body>([\s\S]*)<\/body>/) || ['', ''])[1];
  body = body.replace(/<script[^>]*src="\/\.ws\/board\/app\.js[^"]*"[^>]*>\s*<\/script>/, '');
  const appUri = webview.asWebviewUri(vscode.Uri.file(path.join(boardDir, 'app.js')));
  const csp = [
    "default-src 'none'",
    "style-src 'unsafe-inline'",
    `script-src ${webview.cspSource} 'unsafe-inline'`,   // V2-02：无 nonce，保证内联 onclick 生效
    `img-src ${webview.cspSource} data:`,
  ].join('; ');
  const responsive = opts.responsive ? RESPONSIVE_CSS : '';
  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<title>ControlTower · 工作空间看板</title>
${style}
${responsive}
</head>
<body>${body}
<script>${SHIM_JS}</script>
<script src="${appUri}"></script>
</body>
</html>`;
}

export async function handleBoardMessage(
  msg: Record<string, any>,
  post: (m: Record<string, unknown>) => void,
  server: ServerManager,
  bridge: SessionBridge,
  out: vscode.OutputChannel,
  onOpenFullBoard: () => void
): Promise<void> {
  try {
    switch (msg.type) {
      case 'fetch': {
        const r = msg.method === 'POST'
          ? await server.api.post(msg.path, msg.body)
          : await server.api.get(msg.path);
        post({ type: 'fetchResponse', reqId: msg.reqId, status: r.status, body: r.json });
        break;
      }
      case 'openTaskFile': {
        const cfgRoot = vscode.workspace.getConfiguration('controltower').get<string>('workspaceRoot', '');
        const root = vscode.workspace.workspaceFolders?.[0]?.uri
          || (cfgRoot ? vscode.Uri.file(cfgRoot) : undefined);
        if (!root) {
          vscode.window.showErrorMessage('ControlTower：无法定位工作空间根目录，无法打开任务文件');
          break;
        }
        await vscode.commands.executeCommand('vscode.open', vscode.Uri.joinPath(root, msg.relPath));
        break;
      }
      case 'copyText': {
        await vscode.env.clipboard.writeText(msg.text);
        break;
      }
      case 'session': {
        const r = await server.api.sessionDetail(msg.sessionId);
        await bridge.openOrResumeSession(msg.sessionId, r.session || null, msg.mode || 'open');
        break;
      }
      case 'openFullBoard':
        onOpenFullBoard();
        break;
      case 'reload':
        break;   // shim 内直接调 load()，此分支仅为消息协议完整性保留
      default:
        out.appendLine('[boardHost] 未知消息类型：' + msg.type);
    }
  } catch (e: any) {
    out.appendLine('[boardHost] ' + msg.type + ' 异常：' + (e?.message || String(e)));
    vscode.window.showErrorMessage('ControlTower：' + (e?.message || String(e)));
  }
}
