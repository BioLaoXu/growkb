/** 会话唤醒桥 v2（spec 四）：接入 CodeBuddy 实机探测到的原生命令，三级级联降级。
 *  ⚠️ 严禁调用 workbench.action.chat.open（CodeBuddy 宿主中不存在，v1 实测报错）。 */
import * as vscode from 'vscode';
import { SessionDetail } from './types';

/** L1 候选：原生直达/展示指定旧会话（实机 probeCommands 锁定，入参签名待 testRevealSession 拍板）。 */
const REVEAL_COMMANDS: { cmd: string; args: (sid: string) => unknown[] }[] = [
  { cmd: 'tencentcloud.codingcopilot.chat.revealConversation', args: (sid) => [sid, { conversationId: sid }, { sessionId: sid }] },
  { cmd: 'codebuddy.conversation.revealFromLink', args: (sid) => [sid, { conversationId: sid }] },
  { cmd: 'codebuddyTerminal.revealConversation', args: (sid) => [sid, { conversationId: sid }] },
];
/** Chat 视图聚焦 / L2 预填命令（实机探测存在）。 */
const FOCUS_COMMANDS = ['coding-copilot.webviews.chat.focus', 'coding-copilot.webviews.chat.open'];
const PREFILL_COMMANDS = ['tencentcloud.codingcopilot.deeplink.prefillPrompt', 'CodeBuddy.deeplink.prefillPrompt'];

export class SessionBridge {
  constructor(private out: vscode.OutputChannel) {}

  private log(line: string): void {
    this.out.appendLine('[bridge] ' + line);
  }

  /** 执行单条命令，成功返回 true（记录）；抛错/不存在返回 false（记录）。 */
  private async tryExec(cmd: string, ...args: unknown[]): Promise<boolean> {
    try {
      await vscode.commands.executeCommand(cmd, ...args);
      this.log('✓ ' + cmd + ' (' + JSON.stringify(args).slice(0, 120) + ')');
      return true;
    } catch (e: any) {
      this.log('✗ ' + cmd + ' → ' + String(e?.message || e).slice(0, 160));
      return false;
    }
  }

  /** L1 探测：枚举宿主 IDE 命令，筛出会话/历史相关候选，写入 OutputChannel 供拍板。 */
  async probeCommands(): Promise<string[]> {
    const all = await vscode.commands.getCommands(true);
    const hits = all.filter((c) => /codebuddy|chat|session|history|conversation|copilot|agent/i.test(c)).sort();
    this.out.appendLine('=== probeCommands ' + new Date().toISOString() + ' ===');
    this.out.appendLine('宿主总命令数: ' + all.length);
    this.out.appendLine('会话/历史相关候选:\n' + hits.join('\n'));
    this.out.show();
    return hits;
  }

  /** 调试命令：对指定 sessionId 逐个试跑 L1 候选命令与入参形状，锁定唯一可用组合。 */
  async testRevealSession(): Promise<void> {
    const sid = await vscode.window.showInputBox({
      prompt: '输入要直达的历史会话 ID（完整 UUID，可从看板会话面板复制）',
      placeHolder: '如 4b1e90fe-a8cc-4fed-9266-927f56fe96a6',
    });
    if (!sid) return;
    this.log('=== testRevealSession ' + sid + ' ===');
    for (const { cmd, args } of REVEAL_COMMANDS) {
      for (const a of args(sid)) {
        const ok = await this.tryExec(cmd, a);
        if (ok) {
          const pick = await vscode.window.showInformationMessage(
            '命令 ' + cmd + ' 用入参 ' + JSON.stringify(a).slice(0, 60) + ' 执行成功——请确认右侧 Chat 是否已切到目标会话？',
            '是，记录此组合', '否，继续尝试'
          );
          if (pick === '是，记录此组合') {
            this.log('★ 拍板：' + cmd + ' + ' + JSON.stringify(a));
            vscode.window.showInformationMessage('已写入 ControlTower 输出面板，此组合将固化为 L1 直达主路径');
            return;
          }
        }
      }
    }
    this.log('所有 L1 候选均失败或未被确认为生效 → 主路径降级为 L2 预填/L3 剪贴板');
    vscode.window.showWarningMessage('未锁定可用的直达命令组合，详见输出面板 ControlTower；续接将走预填/剪贴板降级');
  }

  /** 级联唤醒（spec 4.1）：mode='open' 直达旧会话 | 'resume' 带摘要续接 | 'copy' 仅复制。 */
  async openOrResumeSession(sid: string, detail: SessionDetail | null, mode: string): Promise<void> {
    this.log(`openOrResumeSession sid=${sid.slice(0, 8)}… mode=${mode}`);
    const prompt = detail?.resume_prompt || '';

    if (mode === 'copy') {
      if (prompt) {
        await vscode.env.clipboard.writeText(prompt);
        vscode.window.showInformationMessage('已复制会话 ' + sid.slice(0, 8) + '… 的恢复上下文');
      } else {
        vscode.window.showWarningMessage('该会话暂无 resume_prompt');
      }
      return;
    }

    // 先聚焦 Chat 视图（两级候选）
    let focused = false;
    for (const cmd of FOCUS_COMMANDS) {
      if (await this.tryExec(cmd)) { focused = true; break; }
    }
    if (!focused) this.log('Chat 视图聚焦命令均失败（继续尝试直达/预填）');

    if (mode === 'open') {
      // Level 1：逐候选命令 × 逐入参形状尝试直达（全部记录到 OutputChannel 供实机核验）
      for (const { cmd, args } of REVEAL_COMMANDS) {
        for (const a of args(sid)) {
          if (await this.tryExec(cmd, a)) {
            vscode.window.showInformationMessage('已发送直达指令（' + cmd.slice(0, 40) + '…）——若 Chat 未切换，请运行「测试直达指定旧会话」确认入参');
            return;
          }
        }
      }
      this.log('L1 全部候选失败 → 降级 L2 预填 / L3 剪贴板');
    }

    // Level 2：resume_prompt 预填进新对话输入框（先保证剪贴板 100% 兜底）
    if (prompt) {
      await vscode.env.clipboard.writeText(prompt);
      for (const cmd of PREFILL_COMMANDS) {
        if (await this.tryExec(cmd, { prompt }) || await this.tryExec(cmd, prompt)) {
          vscode.window.showInformationMessage('已预填会话 ' + sid.slice(0, 8) + '… 的上下文到 Chat 输入框');
          return;
        }
      }
      // Level 3：预填不可用 → 剪贴板提示
      const pick = await vscode.window.showInformationMessage(
        '已复制旧会话 ' + sid.slice(0, 8) + '… 上下文，请在右侧 Chat 输入框按 Ctrl+V 粘贴发送',
        '查看上下文'
      );
      if (pick) {
        await vscode.window.showInputBox({ prompt: 'resume_prompt（已复制）', value: prompt });
      }
      return;
    }
    vscode.window.showWarningMessage('该会话暂无 resume_prompt（可能尚未产生对话）');
  }
}
