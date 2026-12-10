/** 编辑区宽屏看板（v2.1）：WebviewPanel 宿主 .ws/board/ 完整看板，渲染与消息统一走 boardHost。 */
import * as vscode from 'vscode';
import { ServerManager } from './serverManager';
import { SessionBridge } from './sessionBridge';
import { renderBoardHtml, handleBoardMessage } from './boardHost';

export class BoardPanel {
  public static readonly id = 'controltower.fullBoard';
  private panel?: vscode.WebviewPanel;

  constructor(
    private server: ServerManager,
    private bridge: SessionBridge,
    private out: vscode.OutputChannel,
    private boardDir: string   // 工作空间 .ws/board/ 绝对路径（前端单一事实源）
  ) {}

  async open(): Promise<void> {
    if (this.panel) {
      this.panel.reveal();
      return;
    }
    const online = await this.server.ensureOnline();
    if (!online) {
      vscode.window.showErrorMessage('ControlTower 后端未运行，无法打开宽屏看板');
      return;
    }
    const panel = vscode.window.createWebviewPanel(BoardPanel.id, '🛫 ControlTower 看板',
      { viewColumn: vscode.ViewColumn.Active, preserveFocus: false },
      { enableScripts: true, retainContextWhenHidden: true,
        localResourceRoots: [vscode.Uri.file(this.boardDir)] });
    this.panel = panel;
    panel.webview.html = renderBoardHtml(panel.webview, this.boardDir);
    panel.webview.onDidReceiveMessage((m) =>
      handleBoardMessage(m, (r) => void panel.webview.postMessage(r), this.server, this.bridge, this.out,
        () => panel.reveal()));
    panel.onDidDispose(() => { this.panel = undefined; });
    this.out.appendLine('[panel] 宽屏看板已打开（宿主 ' + this.boardDir + '）');
  }
}
