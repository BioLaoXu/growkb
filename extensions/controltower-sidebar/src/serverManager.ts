/** 探测/拉起/保活 ws_board.py：先探活复用，未运行才 start（防多窗口重复拉起杀进程）。
 *  SB-02：探活走 /api/health；启动前校验脚本存在；注入 WS_BOARD_PORT；启动输出写入 OutputChannel。 */
import * as vscode from 'vscode';
import * as fs from 'fs';
import { spawn, ChildProcess } from 'child_process';
import { BoardClient } from './backendClient';

/** v3.7 Step2：工作空间根解析——workspaceFolders > controltower.workspaceRoot 设置；返回空串表示不可定位。 */
export function resolveWsRoot(): string {
  return vscode.workspace.workspaceFolders?.[0]?.uri.fsPath
    || vscode.workspace.getConfiguration('controltower').get<string>('workspaceRoot', '')
    || '';
}

export class ServerManager {
  private client: BoardClient;
  private starting: Promise<boolean> | null = null;

  constructor(private port: number, private autoStart: boolean, private out: vscode.OutputChannel) {
    this.client = new BoardClient(port);
  }

  get api(): BoardClient {
    return this.client;
  }

  /** 确保后端在线；返回是否可用。并发调用共享同一次拉起。 */
  async ensureOnline(): Promise<boolean> {
    if (await this.client.probe()) {
      return true;
    }
    if (!this.autoStart) {
      this.out.appendLine('[server] 后端离线且 autoStart=false，跳过拉起');
      return false;
    }
    if (!this.starting) {
      this.starting = this.startBackend();
    }
    const ok = await this.starting;
    this.starting = null;
    return ok;
  }

  /** 拉起启动脚本的输出写进 OutputChannel（有上限），超时后摘掉监听，防句柄泄漏。 */
  private captureOutput(child: ChildProcess, label: string): void {
    const onData = (chunk: Buffer) => {
      const lines = chunk.toString('utf8').split('\n').filter(Boolean).slice(0, 6);
      for (const ln of lines) {
        this.out.appendLine(`[${label}] ${ln}`);
      }
    };
    child.stdout?.on('data', onData);
    child.stderr?.on('data', onData);
    // 只关心启动那几秒的输出：10s 后自动摘掉监听（进程 detached 常驻，流不会关闭）
    setTimeout(() => {
      child.stdout?.removeListener('data', onData);
      child.stderr?.removeListener('data', onData);
    }, 10000);
  }

  private async startBackend(): Promise<boolean> {
    const wsRoot = resolveWsRoot();
    const script = wsRoot + '/.ws/bin/ws_board.sh';
    if (!fs.existsSync(script)) {
      // SB-02：脚本不存在立即失败并给出可执行诊断，不再空等 10 秒
      this.out.appendLine(`[server] 启动脚本不存在：${script}`);
      this.out.appendLine('[server] 若此窗口为本地（非 Remote-SSH 远端）打开，说明扩展误装在本地；'
        + '请通过扩展视图「在 SSH: <主机> 中安装」确保 extensionKind=workspace 生效');
      vscode.window.showErrorMessage('ControlTower：启动脚本不存在（' + script
        + '）——请确认工作区路径，或扩展是否误装在本地而非远端');
      return false;
    }
    try {
      this.out.appendLine(`[server] 拉起后端：bash ${script} start (WS_BOARD_PORT=${this.port})`);
      const child = spawn('bash', [script, 'start'], {
        cwd: wsRoot,
        detached: true,
        env: { ...process.env, WS_BOARD_PORT: String(this.port) },
        stdio: ['ignore', 'pipe', 'pipe'],
      });
      this.captureOutput(child, 'server');
      child.unref();   // detached + unref：不随 Extension Host 退出被杀
      for (let i = 0; i < 20; i++) {
        await new Promise((r) => setTimeout(r, 500));
        if (await this.client.probe()) {
          this.out.appendLine('[server] 后端探活成功（/api/health）');
          return true;
        }
      }
      this.out.appendLine('[server] 拉起后 10s 内探活仍未通过，查看上方启动输出与 /tmp/ws_board.log');
      vscode.window.showErrorMessage(`ControlTower 后端拉起超时（端口 ${this.port}），详见输出面板 ControlTower`);
      return false;
    } catch (e: any) {
      this.out.appendLine('[server] 拉起异常：' + (e?.message || String(e)));
      vscode.window.showErrorMessage('ControlTower 后端拉起失败：' + (e?.message || String(e)));
      return false;
    }
  }

  async restart(): Promise<void> {
    const wsRoot = resolveWsRoot();
    if (!wsRoot) {
      vscode.window.showErrorMessage('ControlTower：无法定位工作空间根目录（未打开工作区文件夹且未设置 controltower.workspaceRoot）');
      return;
    }
    await new Promise<void>((resolve) => {
      const child = spawn('bash', [wsRoot + '/.ws/bin/ws_board.sh', 'restart'], { cwd: wsRoot, detached: true, stdio: 'ignore' });
      child.on('exit', () => resolve());
      child.on('error', () => resolve());
      child.unref();
    });
    const ok = await this.ensureOnline();
    if (ok) {
      vscode.window.showInformationMessage('ControlTower 后端已重启（端口 ' + this.port + '）');
    }
  }
}
