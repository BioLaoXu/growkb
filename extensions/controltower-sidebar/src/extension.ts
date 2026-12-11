/** ControlTower 侧边栏插件入口 v0.2.0：侧边栏快捷入口 + 编辑区宽屏看板 + 会话桥。
 *  运行位置：远端 Extension Host（extensionKind: workspace），与 ws_board.py 同机 127.0.0.1 直连。 */
import * as vscode from 'vscode';
import { ServerManager, resolveWsRoot } from './serverManager';
import { BoardViewProvider } from './boardViewProvider';
import { BoardPanel } from './boardPanel';
import { SessionBridge } from './sessionBridge';

export function activate(context: vscode.ExtensionContext): void {
  const cfg = vscode.workspace.getConfiguration('controltower');
  const port = cfg.get<number>('port', 8792);
  const autoStart = cfg.get<boolean>('autoStartBackend', true);

  const out = vscode.window.createOutputChannel('ControlTower');
  const server = new ServerManager(port, autoStart, out);
  const bridge = new SessionBridge(out);
  const wsRoot = resolveWsRoot();
  if (!wsRoot) {
    vscode.window.showErrorMessage('ControlTower：无法定位工作空间根目录（未打开工作区文件夹且未设置 controltower.workspaceRoot），插件不激活');
    return;
  }
  const boardDir = wsRoot + '/.ws/board';
  const panel = new BoardPanel(server, bridge, out, boardDir);

  const provider = new BoardViewProvider(server, out, boardDir, () => void panel.open());
  provider.setBridge(bridge);

  context.subscriptions.push(
    out,
    vscode.window.registerWebviewViewProvider(BoardViewProvider.viewId, provider, {
      webviewOptions: { retainContextWhenHidden: true },
    }),
    vscode.commands.registerCommand('controltower.refresh', () => provider.pushState()),
    vscode.commands.registerCommand('controltower.openFullBoard', () => panel.open()),
    vscode.commands.registerCommand('controltower.restartServer', () => server.restart()),
    vscode.commands.registerCommand('controltower.probeCommands', async () => {
      const hits = await bridge.probeCommands();
      vscode.window.showInformationMessage('已枚举宿主命令，会话相关候选 ' + hits.length + ' 条 → 输出面板 ControlTower 查看');
    }),
    vscode.commands.registerCommand('controltower.testRevealSession', () => bridge.testRevealSession()),
    vscode.commands.registerCommand('controltower.searchByBatch', async () => {
      const kw = await vscode.window.showInputBox({
        prompt: '按批次号直查历史会话（含未建卡批次）',
        placeHolder: '如 SP20260810013',
      });
      if (!kw || kw.trim().length < 2) return;
      if (!(await server.ensureOnline())) {
        vscode.window.showErrorMessage('ControlTower 后端未运行');
        return;
      }
      const r = await server.api.get('/api/sessions/by-batch?batch=' + encodeURIComponent(kw.trim()));
      if (!r.json || !r.json.ok) {
        vscode.window.showErrorMessage('查询失败：' + ((r.json.error && r.json.error.message) || 'HTTP ' + r.status));
        return;
      }
      const sess = r.json.sessions || [];
      if (!sess.length) {
        vscode.window.showInformationMessage('批次 ' + kw.trim() + ' 无匹配会话');
        return;
      }
      const items: (vscode.QuickPickItem & { sid: string })[] = sess.map((s: any) => ({
        label: (s.is_noise ? '$(circle-slash) ' : '$(history) ') + (s.title || '(无标题)'),
        description: (s.date || '') + ' · 命中 ' + s.batch_hits,
        detail: s.id + ' · ' + s.n_tasks + ' 任务 / ' + s.n_batches + ' 批次' + (s.is_noise ? ' · 巡检噪声' : ''),
        sid: s.id,
      }));
      const picked = await vscode.window.showQuickPick(items,
        { placeHolder: '批次 ' + kw.trim() + ' 的历史会话（' + r.json.total + ' 条，噪声在后）— 选择后执行动作' }
      );
      if (!picked) return;
      const detail = await server.api.sessionDetail(picked.sid);
      const act = await vscode.window.showQuickPick([
        { label: '$(link-external) 打开此会话（原生直达）', mode: 'open' },
        { label: '$(add) 续接上下文（resume_prompt）', mode: 'resume' },
        { label: '$(clippy) 复制恢复上下文', mode: 'copy' },
        { label: '$(book) 在编辑器查看对话全文', mode: 'view' },
      ], { placeHolder: '对会话 ' + picked.sid.slice(0, 8) + '… 执行' });
      if (!act) return;
      if (act.mode === 'view') {
        const s = detail.session;
        const doc = await vscode.workspace.openTextDocument({
          content: '# 会话 ' + picked.sid + '\n\n' + (s ? s.resume_prompt + '\n\n---\n\n' : '') +
            (s ? s.turns.map((t: any) => '**[' + t.ts + ' ' + t.role + ']**\n' + t.text).join('\n\n') : ''),
          language: 'markdown',
        });
        await vscode.window.showTextDocument(doc);
      } else {
        await bridge.openOrResumeSession(picked.sid, detail.session || null, act.mode);
      }
    })
  );

  // 激活时探活预热，结果写 OutputChannel
  void server.ensureOnline().then((ok) => {
    out.appendLine('[activate] backend ' + (ok ? 'online' : 'offline') + ' @ 127.0.0.1:' + port);
  });
}

export function deactivate(): void {
  /* 无常驻资源需要清理（后端进程由 ws_board.sh 管理，随工作空间常驻） */
}
