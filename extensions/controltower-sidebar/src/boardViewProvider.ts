/** 左侧边栏（v2.1 二）：100% 完整复刻 Web 看板（与宽屏面板共享 boardHost 渲染器，
 *  单一事实源），附带响应式窄屏适配与「弹到宽屏」入口。 */
import * as vscode from 'vscode';
import { ServerManager } from './serverManager';
import { SessionBridge } from './sessionBridge';
import { renderBoardHtml, handleBoardMessage } from './boardHost';

export class BoardViewProvider implements vscode.WebviewViewProvider {
  public static readonly viewId = 'controltower.sidebarBoard';
  private view?: vscode.WebviewView;
  private bridge?: SessionBridge;

  constructor(
    private server: ServerManager,
    private out: vscode.OutputChannel,
    private boardDir: string,               // .ws/board/ 绝对路径（单一事实源）
    private onOpenBoard: () => void         // 弹到编辑区宽屏
  ) {}

  /** 由 extension.ts 注入会话桥（避免构造顺序耦合）。 */
  public setBridge(b: SessionBridge): void {
    this.bridge = b;
  }

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    view.webview.options = { enableScripts: true, localResourceRoots: [vscode.Uri.file(this.boardDir)] };
    view.webview.html = renderBoardHtml(view.webview, this.boardDir, { responsive: true });
    view.webview.onDidReceiveMessage((m) =>
      handleBoardMessage(m, (r) => void view.webview.postMessage(r), this.server,
        this.bridge as SessionBridge, this.out, this.onOpenBoard));
  }

  /** 刷新命令入口：通知前端重新 load()（app.js 全局函数，shim 已接 reload 消息）。 */
  async pushState(): Promise<void> {
    const online = await this.server.ensureOnline();
    if (online) {
      this.view?.webview.postMessage({ type: 'reload' });
    } else {
      vscode.window.showErrorMessage('ControlTower 后端未运行，无法刷新看板');
    }
  }
}
