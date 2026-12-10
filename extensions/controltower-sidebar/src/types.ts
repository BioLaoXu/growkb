/** 前后端消息协议与数据结构类型定义（契约见 docs/vscode-sidebar-board-design.md 4.2/4.3）。 */

export interface SessionSummary {
  id: string;
  date: string;
  title: string;
  host: string;
  match_type: string;
}

export interface TaskInfo {
  task_id: string;
  rel_path: string;
  project_rel: string;
  contract: string;
  batch: string;
  status: string;
  packed: string;
  updated: string;
  product: string;
  species: string;
  request: string;
  methods: string;
  sessions: SessionSummary[];
  receipt_accepted: boolean;
}

export interface CardInfo {
  file: string;
  taskPath?: string;
  task_status?: string | null;
  state: string;
  [k: string]: unknown;
}

export interface BoardState {
  tasks: TaskInfo[];
  cards: CardInfo[];
  trash: { name: string; origin: string }[];
  overview: Record<string, unknown>;
  sessions: Record<string, SessionSummary[]>;
  server_time: string;
}

export interface SessionTurn {
  role: string;
  ts: string;
  text: string;
  tools?: string[];
}

export interface SessionDetail {
  id: string;
  host: string;
  title: string;
  cwd: string;
  date: string;
  file: string;
  total_turns: number;
  truncated: boolean;
  turns_dropped: number;
  batches: string[];
  tasks: string[];
  scripts: string[];
  turns: SessionTurn[];
  resume_prompt: string;
}

export interface ApiError {
  message: string;
  retriable?: boolean;
  next_steps?: string[];
}

/** Webview → Extension */
export type WebToExt =
  | { type: 'ready' }
  | { type: 'apiRequest'; method: string; path: string; body?: unknown; reqId: number }
  | { type: 'inspectSession'; sessionId: string; taskRelPath?: string }
  | { type: 'resumeSession'; sessionId: string; taskRelPath?: string; mode?: string }
  | { type: 'openTaskFile'; relPath: string }
  | { type: 'copyText'; text: string };   // SB-05：剪贴板统一走 Extension Host（webview 内 navigator.clipboard 易被沙箱拦截）

/** Extension → Webview */
export type ExtToWeb =
  | { type: 'stateUpdate'; state: BoardState | null; serverOnline: boolean; error?: string }
  | { type: 'sessionDetail'; session: SessionDetail | null; error?: ApiError | string }
  | { type: 'apiResponse'; reqId: number; status: number; body: unknown }
  | { type: 'batchResult'; batch: string; sessions: SessionSummary[]; total?: number; error?: string }
  | { type: 'notify'; level: string; message: string };
