/** 对 ws_board.py REST API 的请求封装（127.0.0.1，远端 Extension Host 同机直连）。 */
import * as http from 'http';
import { BoardState, SessionDetail, ApiError } from './types';

export class BoardClient {
  constructor(private port: number, private host = '127.0.0.1') {}

  private request(method: string, path: string, body?: unknown): Promise<{ status: number; json: any }> {
    return new Promise((resolve, reject) => {
      const payload = body === undefined ? null : Buffer.from(JSON.stringify(body), 'utf8');
      const req = http.request(
        {
          host: this.host,
          port: this.port,
          path,
          method,
          headers: payload
            ? { 'Content-Type': 'application/json', 'Content-Length': payload.length }
            : undefined,
          timeout: 30000,
        },
        (res) => {
          const chunks: Buffer[] = [];
          res.on('data', (c: Buffer) => chunks.push(c));
          res.on('end', () => {
            const text = Buffer.concat(chunks).toString('utf8');
            try {
              resolve({ status: res.statusCode || 0, json: JSON.parse(text) });
            } catch {
              resolve({ status: res.statusCode || 0, json: { ok: false, raw: text.slice(0, 500) } });
            }
          });
        }
      );
      req.on('timeout', () => req.destroy(new Error('请求超时（30s）')));
      req.on('error', reject);
      if (payload) req.write(payload);
      req.end();
    });
  }

  /** 通用 GET（含 query string，如 /api/sessions/by-batch?batch=SP...）。 */
  async get(path: string): Promise<{ status: number; json: any }> {
    return this.request('GET', path);
  }

  async state(): Promise<BoardState> {
    const { status, json } = await this.request('GET', '/api/state');
    if (status !== 200) throw new Error('/api/state HTTP ' + status);
    return json as BoardState;
  }

  async sessionDetail(sid: string): Promise<{ session?: SessionDetail; error?: ApiError }> {
    const { status, json } = await this.request('GET', '/api/session/' + encodeURIComponent(sid));
    if (status === 200 && json.ok) return { session: json.session };
    const err = json.error || {};
    return { error: { message: err.message || 'HTTP ' + status, retriable: err.retriable, next_steps: err.next_steps } };
  }

  async bindSession(task: string, sessionId: string, date?: string): Promise<{ ok: boolean; note?: string; error?: ApiError }> {
    const { status, json } = await this.request('POST', '/api/session/bind', { task, session_id: sessionId, date });
    if (status === 200 && json.ok) return { ok: true, note: json.note };
    const err = json.error || {};
    return { ok: false, error: { message: err.message || json.error || 'HTTP ' + status } };
  }

  async post(path: string, body: unknown): Promise<{ status: number; json: any }> {
    return this.request('POST', path, body);
  }

  /** 探活：后端是否在线（SB-02：走轻量 /api/health，2s 超时；/api/state 全量扫描不用于判活）。 */
  async probe(): Promise<boolean> {
    return new Promise<boolean>((resolve) => {
      const req = http.request({ host: this.host, port: this.port, path: '/api/health', method: 'GET', timeout: 2000 }, (res) => {
        res.resume();
        resolve((res.statusCode || 0) === 200);
      });
      req.on('timeout', () => { req.destroy(); resolve(false); });
      req.on('error', () => resolve(false));
      req.end();
    });
  }
}
