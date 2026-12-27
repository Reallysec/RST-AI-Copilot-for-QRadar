// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { libCopy } from '@/locales/lib'
import { apiErrorMessage } from '@/locales/errors'

/*
 * Typed API client for the RST AI Copilot for QRadar gateway.
 * Paths are absolute — Vite dev server proxies /api, /readyz and /healthz to :8000;
 * in prod the gateway serves both /api and /v2 from the same origin.
 */

/** 界面选的时间范围（ISO）。两个都不给 = 全部时间 = 后端什么都不改。 */
export interface TimeWindowParams {
  since?: string
  until?: string
}

/** 后端实际套上去的时间窗，界面据此显示那枚 chip。 */
export interface AppliedTimeWindow {
  since?: string | null
  until?: string | null
  field?: string | null
  /**
   * 对原有时间条件做了什么：
   *   added        原来没有时间条件
   *   replaced     换掉了原来那个窗口
   *   intersected  原条件是个形状（「每天凌晨」这类多段 should），只能再 AND 一层
   *   question_wins 问题里明确说了时间 —— 它赢，筛选器同步成这一段
   */
  mode?: 'added' | 'replaced' | 'intersected' | 'question_wins'
  /** 问题里表示时间的原话（「23号」「昨天下午」），question_wins 时给出 */
  question_text?: string | null
  /** 范围没生效 */
  unsupported?: boolean
}

/** Ariel 数据库：事件或网络流。 */
export type ArielSource = 'events' | 'flows'

export interface GenerateRequest extends TimeWindowParams {
  question: string
  source: ArielSource
  conversation_id?: string | null
  /** 用户的「深度思考」开关；不传 = 后端这一步的默认档。 */
  reasoning?: 'on' | 'off'
}

export interface GenerateResponse {
  aql: string | null
  explanation: string
  confidence: 'low' | 'medium' | 'high'
  confidence_reason?: string | null
  prompt_version: string
  conversation_id?: string | null
  source?: ArielSource
  time_window?: AppliedTimeWindow | null
}

export interface LogSource {
  id: number
  name: string
  type?: string | number
  enabled: boolean
  status?: string | null
  average_eps?: number | null
  last_event_time?: number | null
  internal?: boolean
  auto_discovered?: boolean
}

export interface PlatformCheck {
  id: string
  title: string
  verdict: 'ok' | 'warn' | 'fail' | 'unknown'
  summary: string
  detail: Record<string, unknown>
  advice: string
}

export interface PlatformReport {
  generated_at: string
  verdict: 'ok' | 'warn' | 'fail' | 'unknown'
  counts: Record<string, number>
  checks: PlatformCheck[]
}

export interface PlatformAction {
  title: string
  why: string
  how: string
}

export interface PlatformInterpretation {
  conclusion: string
  actions: PlatformAction[]
  degraded: boolean
  rag_chunks_used: number
}

export interface PlatformInterpretResponse {
  report: PlatformReport
  interpretation: PlatformInterpretation
}

export interface ExecuteRequest extends TimeWindowParams {
  aql: string
  /** 结果表要几行（后端再按 RST_AQL_MAX_ROWS 钳一次）。 */
  rows?: number
  question?: string
  /** 问题里明确说了时间 → 语句里的时间子句优先于筛选器。 */
  question_has_time?: boolean
}

/** 一次 AQL 的结果：平表。列顺序按第一行的键。 */
export interface ExecuteResponse {
  aql: string
  source: ArielSource
  columns: string[]
  rows: Array<Record<string, unknown>>
  total: number
  truncated: boolean
  took_ms: number
  search_id: string
  /** GROUP BY / 聚合函数 —— 表是统计结果，不是原始事件。 */
  aggregate: boolean
  time_window?: AppliedTimeWindow | null
}

export interface InvestigateRequest {
  offense_id?: number | null
  offense?: Record<string, unknown>
  window_minutes?: number
  reasoning?: 'on' | 'off'
}

export interface InvestigateResponse {
  summary: string
  alert_type: string
  severity: 'info' | 'low' | 'medium' | 'high' | 'critical'
  is_likely_false_positive: boolean
  false_positive_reason: string
  timeline: { time: string; time_end?: string; event: string }[]
  attack_chain: { phase: string; evidence: string }[]
  mitre_techniques: { id: string; name: string; evidence: string }[]
  affected_assets: { type: string; id: string }[]
  recommended_actions: string[]
  confidence: 'low' | 'medium' | 'high'
  context_count: number
  rag_chunks_used?: number
  /** True when the LLM output couldn't be parsed and a safe placeholder was returned. */
  degraded?: boolean
  /** Mask → real value, for display only (lib/realValues). Never send the result of applying it. */
  real_values?: Record<string, string>
  /** True when the agentic tool-use loop produced this result (RST_AGENTIC_INVESTIGATE). */
  agentic?: boolean
  /** Number of aql_search rounds the agentic loop ran. */
  agentic_steps?: number
  /** Per-round agentic tool calls (index/query/hit-count/error) for transparency. */
  tool_trace?: { tool: string; args: string; hit_count: number; error?: string | null }[]
}

export interface AnalysisSubject {
  type: string
  value: string
}

export type UserRole = 'admin' | 'analyst' | 'viewer'

export interface UserAccount {
  username: string
  role: UserRole
  disabled: boolean
}

/** 四个用户接口返回的都是这同一份全量快照 —— 改完不用再拉一次。 */
export interface UsersPayload {
  users: UserAccount[]
  roles: UserRole[]
  /** 独立用户表没配（没有 Postgres）时为 false：这时只有 .env 里那个 admin。 */
  multi_user: boolean
}

/** community 在界面上叫「开源版 / open source edition」，id 不改。 */
export type Edition = 'community' | 'trial' | 'enterprise'

/** 企业版功能 id —— 与后端 license_state.ENTERPRISE_FEATURES 一一对应。其余功能开源版都有，不设门。 */
export type PaidFeature =
  | 'agentic_investigation' | 'incident_report' | 'scheduled_reports'
  | 'sso_oidc' | 'audit_forwarding' | 'llm_failover' | 'offline_issuance'

export interface LicenseStatus {
  status: string
  license_id?: string | null
  license_type?: string | null
  email?: string | null
  expiry_date?: string | null
  features?: string[]
  loaded_at?: string | null
  last_heartbeat_ok_at?: string | null
  /** 老网关没有这两个字段 —— useEntitlements 按「全放行」处理，交给后端兜底。 */
  edition?: Edition
  entitled?: Partial<Record<PaidFeature, boolean>>
  /** false = 这份构建不含 ee/，没有可激活的东西。老网关没有这个字段，按能激活算。 */
  can_activate?: boolean
}

export interface AnalysisSummary {
  id: string
  kind: 'investigation' | 'triage' | 'result_explain'
  created_at: number
  title: string
  summary: string
  severity: 'info' | 'low' | 'medium' | 'high' | 'critical'
  subject: AnalysisSubject
}

export interface AnalysisRecord extends AnalysisSummary {
  owner: string | null
  masking_mode: string
  degraded: boolean
  payload: Record<string, unknown>
}

export interface ApiError extends Error {
  status: number
  body?: unknown
}

// ── Admin token (X-RST-Admin-Token) ─────────────────────────────────────
/*
 * Admin operations (LLM provider save / settings save / LLM reload) require the
 * admin token unless SSO+RBAC grants the user admin server-side. It is sent only
 * on admin-flagged calls; the first one with no token (or a rejected one) opens a
 * prompt, and the answer is reused for the rest of the tab's life.
 *
 * 只驻内存，不进 localStorage。会话 cookie 是 HttpOnly，页面上的脚本读不到它；
 * 而 SSO 关闭时 `RST_ADMIN_TOKEN` 等价于 admin，把它放进 localStorage 等于给
 * 这个源上任何一段 JS（依赖、扩展、一次 XSS）留了一份可长期读取的管理员凭据，
 * 而 cookie 那一半明明已经防住了。
 *
 * 代价是刷新页面要重输一次。管理操作是「装完配一次、之后偶尔改一次」的频率，
 * 这个代价换掉的是一份能被读走的常驻凭据。
 */
const ADMIN_TOKEN_HEADER = 'X-RST-Admin-Token'

let adminTokenInMemory = ''

function getAdminToken(): string {
  return adminTokenInMemory
}
function setAdminToken(t: string): void {
  adminTokenInMemory = t
}
function clearAdminToken(): void {
  adminTokenInMemory = ''
}
type RequestOptions = RequestInit & { admin?: boolean }

/*
 * 企业版功能的升级框：页面点之前按 useEntitlements 拦，调 openUpgrade() 广播这个
 * 事件，由 AppShell 的 <UpgradeHost/> 弹框。许可无效、过期或吊销都不会挡住免费
 * 功能（安装按开源版运行），所以没有「整个产品被锁」的横幅。
 */
export const UPGRADE_NEEDED_EVENT = 'rst:upgrade-needed'

export interface UpgradeNeededDetail {
  /** 哪个企业版功能。 */
  feature: PaidFeature
}

async function request<T>(path: string, init?: RequestOptions): Promise<T> {
  const wantAdmin = init?.admin === true

  const doFetch = (token: string) =>
    fetch(path, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { [ADMIN_TOKEN_HEADER]: token } : {}),
        ...(init?.headers || {}),
      },
    })

  let r = await doFetch(wantAdmin ? getAdminToken() : '')

  // Admin retry: if server says we need an admin token, prompt + retry once.
  if (wantAdmin && r.status === 403) {
    const peek = await r
      .clone()
      .json()
      .catch(() => null as unknown as { detail?: string; code?: string } | null)
    // 认码不认字：以前匹配的是 detail 里有没有 "RST_ADMIN_TOKEN" 这几个字，
    // 后端换一版文案这条重试就悄悄失效了。code 是契约的一部分。
    const detail = typeof peek?.detail === 'string' ? peek.detail : ''
    if (peek?.code === 'admin_session_or_token_required' || detail.includes('RST_ADMIN_TOKEN')) {
      clearAdminToken() // any stored token was rejected
      const fresh =
        typeof window !== 'undefined'
          ? window.prompt(
              translate(libCopy, 'adminTokenPrompt'),
            )
          : null
      if (fresh && fresh.trim()) {
        setAdminToken(fresh.trim())
        r = await doFetch(fresh.trim())
      }
    }
  }

  if (!r.ok) {
    let body: unknown = undefined
    try {
      body = await r.json()
    } catch {
      try {
        body = await r.text()
      } catch {
        // ignore
      }
    }
    // Session expired mid-session. The middleware answers 401 {code:"login_required"}
    // (backend/auth.py). RequireAuth only re-probes /api/me on route change, so an
    // analyst sitting on one page would otherwise see every button fail with no way
    // back to the login form. Bounce to it, carrying nothing — a fresh login lands
    // on `/`. Skip when already on the login page (a failed login isn't this case).
    if (
      r.status === 401 &&
      typeof body === 'object' && body && 'code' in body &&
      (body as { code?: unknown }).code === 'login_required' &&
      typeof window !== 'undefined' &&
      !window.location.pathname.endsWith('/login')
    ) {
      window.location.assign('/v2/login')
    }
    // 英文界面下按 code 取英文文案；中文（和没带码的老错误）用后端的 detail 原文。
    const detail = apiErrorMessage(
      body,
      typeof body === 'string' && body ? body : `HTTP ${r.status}`,
    )
    const err = new Error(detail) as ApiError
    err.status = r.status
    err.body = body
    throw err
  }
  return (await r.json()) as T
}

// ---- Notify / real-time alert types ----
export type NotifyChannel = 'feishu' | 'dingtalk' | 'wecom' | 'teams' | 'slack' | 'email'

export interface NotifyTarget {
  id: string
  /** 老目标没有这个字段，后端读的时候按 feishu 兜底。 */
  channel: NotifyChannel
  name: string
  /* webhook URL 不出接口：企业微信 / Slack / Teams 的鉴权就是 URL 里那个 key，
     它和签名密钥是同一档东西。界面要的只是「这条发去哪个平台」和「设没设」。 */
  /** channel≠email 才有：webhook 的主机名，仅供辨认。 */
  webhook_host?: string
  /** channel≠email 才有：这条目标存没存过 webhook URL。 */
  webhook_set?: boolean
  /** channel=email 才有 */
  recipients?: string[]
  periods: string[]
  alert_severity_threshold: string
  enabled: boolean
  secret_set: boolean
  /** 密文在、这台网关解不开（重装 / 换了 state 卷）：要重填。 */
  secret_stale?: boolean
  created_at?: string
  updated_at?: string
}

export interface NotifyTargetInput {
  id?: string
  channel: NotifyChannel
  name: string
  webhook_url?: string
  recipients?: string[]
  secret?: string
  clear_secret?: boolean
  periods: string[]
  alert_severity_threshold: string
  enabled: boolean
}

export interface NotifySmtp {
  host?: string
  port?: number
  security?: 'none' | 'starttls' | 'ssl'
  username?: string
  from_addr?: string
  from_name?: string
  /** 密码从不回传，只回传「设没设过」。 */
  password_set?: boolean
  password_stale?: boolean
}

export interface NotifySmtpInput {
  host: string
  port: number
  security: 'none' | 'starttls' | 'ssl'
  username?: string
  password?: string
  clear_password?: boolean
  from_addr: string
  from_name?: string
}

export interface NotifyConfig {
  schedule: { periods: string[]; hour: number; tz: string }
  alert_severity_threshold: string
  targets: NotifyTarget[]
  /** SMTP 是全局一份，不跟着目标走 —— 改邮箱密码不该改 N 个目标。 */
  smtp?: NotifySmtp
}

export interface NotifyDelivery {
  /** ES 文档 id —— 重投按它定位。 */
  id: string
  /** 生产者，不是渠道。 */
  kind: 'report' | 'alert'
  channel?: NotifyChannel
  ref: string
  target_id: string
  target_name?: string
  status: 'queued' | 'sending' | 'sent' | 'failed' | 'dead'
  attempts: number
  last_error?: string
  updated_at?: string
  sent_at?: string
}

export interface RealtimeAlert extends AlertDetailExtra {
  alert_id: string
  rule_id: string
  rule_name: string
  severity: string
  '@timestamp': string
  subject_field?: string | null
  subject_value?: string | null
  origin: string
  summary?: string
  /** 因为超出摘要预算而没生成摘要 —— 和「关掉了」「生成失败」要能分开。 */
  summary_skipped?: boolean
  source_index?: string
  source_id?: string
  ingested_at?: string
}

export interface AlertDetail extends RealtimeAlert {
  raw?: Record<string, unknown>
}

export interface AlertDetailExtra {
  offense_id?: number
  magnitude?: number | null
  status?: string | null
  assigned_to?: string | null
  follow_up?: boolean
  event_count?: number | null
  flow_count?: number | null
  device_count?: number | null
  username_count?: number | null
  categories?: string[]
  rule_names?: string[]
  description?: string
  source_network?: string | null
  destination_networks?: string[]
  log_sources?: string[]
  start_time?: number | null
  last_updated_time?: number | null
}

export interface OffenseClosingReason {
  id: number
  text: string
  is_deleted?: boolean
  is_reserved?: boolean
}

/** 一个版本的更新说明（Markdown）。「升级前请注意」小节单独拿出来，放在最上面合并显示。 */
export interface ReleaseNote {
  version: string
  published_at: string
  notes_zh: string
  notes_en: string
  before_zh: string
  before_en: string
}

/** 宿主机脚本记下的一次更新（跨多个版本也算一次）。 */
export interface UpdateRecord {
  id: string
  from?: string
  to: string
  current?: string
  result?: 'success' | 'failed' | 'rolled_back' | 'in_progress' | 'incomplete'
  method?: 'online' | 'offline' | 'installer' | 'cli'
  operator?: string
  reason?: string
  started_at?: string
  finished_at?: string
  notes: ReleaseNote[]
}

export interface AlertIngestStatus {
  enabled: boolean
  configured: boolean
  interval: number
  min_magnitude: number
  cursor_start_time: number | null
  cursor_last_updated: number | null
  cursor_updated_at: string | null
  rule_names_cached?: number
  summary_concurrency?: number
}

export interface QRadarRule {
  id: number
  name: string
  type?: string
  enabled?: boolean
  owner?: string
  origin?: string
  creation_date?: number
  modification_date?: number
  identifier?: string
}

export interface RuleDesign {
  name: string
  description: string
  type: 'event' | 'flow' | 'common' | 'offense'
  severity: 'low' | 'medium' | 'high' | 'critical'
  severity_score: number
  credibility: number
  relevance: number
  tests: string[]
  building_blocks: string[]
  response: {
    actions: string[]
    offense_index: string
    offense_name: string
    annotation: string
    reference_set: string
  }
  validation_aql: string
  mitre: Array<{ technique_id: string; name: string; tactic: string }>
  false_positives: string[]
  tuning: string[]
  similar_existing: string[]
  tags: string[]
  enabled: false
}

export const api = {
  health: () => request<{ status: string }>('/healthz'),

  /* QRadar 就绪与否。`/readyz` 免鉴权、免 license 闸，所以新装一台还没配连接的机器
     也答得出来 —— 那正是要用它的时候。Console 不通时后端返回 503，这里收成
     `ready: false` 而不是抛，调用方要的是一个状态不是一次失败。 */
  ready: async (): Promise<{ ready: boolean; configured: boolean }> => {
    try {
      const r = await request<{ status: string; qradar_configured?: boolean }>('/readyz')
      return { ready: true, configured: r.qradar_configured !== false }
    } catch (e) {
      /* 503 的 detail 里带着 qradar_configured —— 「从没配过」和「配过但现在不通」
         对界面是两回事：前者弹配置框，后者只挂一条横幅。
         没有这个布尔值的失败（开发服务器没把 /readyz 转给网关、网关进程本身没起来）
         不是「已配置但连不上」。继续抛，壳子按探测失败处理，不挂那条横幅。 */
      const body = (e as ApiError | null)?.body as
        | { detail?: { qradar_configured?: boolean } }
        | undefined
      const flag = body?.detail?.qradar_configured
      if (typeof flag !== 'boolean') throw e
      return { ready: false, configured: flag }
    }
  },

  /* 改自己的密码。后端要验当前密码，新密码至少 8 位，改完会踢掉这个账号的
     其他会话（改密码就是因为怀疑别人拿到了它），当前这一个换发新 cookie。 */
  changePassword: (body: { current_password: string; new_password: string }) =>
    request<{ ok: boolean }>('/api/auth/password', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // SSO identity — who is logged in (from the forward-auth proxy) and whether
  // SSO is enabled for this deployment.
  me: () =>
    request<{
      authenticated: boolean
      user: { username?: string; roles?: string[]; source?: string } | null
      sso_enabled: boolean
      is_admin: boolean
      logout_url: string
    }>('/api/me'),

  licenseStatus: () => request<LicenseStatus>('/api/license/status'),

  generate: (req: GenerateRequest) =>
    request<GenerateResponse>('/api/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  platformCheckup: () => request<PlatformReport>('/api/platform/checkup'),

  platformInterpret: () =>
    request<PlatformInterpretResponse>('/api/platform/interpret', { method: 'POST' }),

  execute: (req: ExecuteRequest, signal?: AbortSignal) =>
    request<ExecuteResponse>('/api/execute', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),

  investigate: (req: InvestigateRequest, signal?: AbortSignal) =>
    request<InvestigateResponse>('/api/investigate-alert', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),

  // Push an investigation conclusion to configured Feishu targets. `dispatched`
  // = targets reached (0 = none configured / none meet the severity threshold).
  investigateNotify: (investigation: Record<string, unknown>) =>
    request<{ dispatched: number }>('/api/investigate-alert/notify', {
      method: 'POST',
      body: JSON.stringify({ investigation }),
    }),

  // Notify on-call that a triage cluster was escalated (升级). `dispatched` =
  // Feishu targets reached (0 = none configured / none meet the severity threshold).
  triageEscalate: (cluster: Record<string, unknown>) =>
    request<{ dispatched: number }>('/api/triage/escalate', {
      method: 'POST',
      body: JSON.stringify({ cluster }),
    }),

  explainLog: (req: { source?: string; doc: Record<string, unknown> }, signal?: AbortSignal) =>
    request<Record<string, unknown>>('/api/explain-log', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),

  // Interpret a whole result set (the rows on screen) rather than one event.
  // Returns the same shape as explainLog, so one dialog renders both.
  explainResult: (
    req: {
      source?: string
      question?: string
      aql: string
      rows?: Record<string, unknown>[]
      total?: number | null
    },
    signal?: AbortSignal,
  ) =>
    request<Record<string, unknown>>('/api/explain-result', {
      method: 'POST',
      body: JSON.stringify(req),
      signal,
    }),

  // v1.0.3 — incident report
  reportIncident: (req: {
    offense?: Record<string, unknown>
    offense_id?: number | string
    investigation?: Record<string, unknown>
    window_minutes?: number
    include_evidence?: boolean
    evidence_limit?: number
  }) =>
    request<{
      title: string
      generated_at: string
      markdown: string
      exec_summary: string
      investigation: Record<string, unknown>
      evidence_count: number
      metadata: Record<string, unknown>
      rag_chunks_used?: number
    }>('/api/report/incident', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // v1.0.4 — detection rule
  detectionRule: (req: {
    question: string
    rule_type_hint?: string
    reasoning?: 'on' | 'off'
  }) =>
    request<{
      rule: RuleDesign | null
      explanation: string
      confidence: string
      confidence_reason?: string
      rule_type: string | null
      rag_chunks_used?: number
    }>('/api/detection-rule/generate', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // QRadar Console Log Activity deep link with the AQL pre-filled
  consoleLink: (req: { aql: string }) =>
    request<{ url: string }>('/api/console-link', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Ariel sources + the log sources the model may filter on
  sources: () =>
    request<{ sources: Array<{ name: ArielSource; columns: number }>; log_sources: LogSource[]; whitelist: string[] }>(
      '/api/sources',
    ),

  logSources: (refresh?: boolean) =>
    request<{ log_sources: LogSource[]; whitelist: string[] }>(`/api/log-sources${refresh ? '?refresh=true' : ''}`),

  // Existing rules on the Console (context for the rule copilot)
  rulesList: (params?: { q?: string; enabled?: boolean; origin?: string; limit?: number; refresh?: boolean }) => {
    const qs = new URLSearchParams()
    if (params?.q) qs.set('q', params.q)
    if (params?.enabled !== undefined) qs.set('enabled', String(params.enabled))
    if (params?.origin) qs.set('origin', params.origin)
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.refresh) qs.set('refresh', 'true')
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ total: number; rules: QRadarRule[] }>(`/api/rules${suffix}`)
  },

  // Feedback (👍 / 👎 / corrected AQL)
  feedback: (req: {
    question: string
    source?: string
    aql?: string | null
    correct: boolean
    comment?: string | null
    suggested_aql?: string | null
    prompt_version?: string | null
    aql_was_edited?: boolean | null
  }) =>
    request<{ status: string }>('/api/feedback', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  // Conversation history (multi-turn)
  conversation: (id: string) =>
    request<{
      id: string
      created_at: string
      updated_at: string
      turns: Array<{
        turn_id?: string
        question: string
        source?: string
        aql?: string | null
        explanation?: string
        /** pending | done | failed | aborted；老记录没有，按 done。 */
        status?: 'pending' | 'done' | 'failed' | 'aborted'
        error?: { code?: string; message?: string } | null
      }>
    }>(`/api/conversations/${encodeURIComponent(id)}`),

  conversationDelete: (id: string) =>
    request<{ ok: boolean }>(`/api/conversations/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),

  // Field masking mode info
  maskingInfo: () =>
    request<{
      current_mode: string
      available_modes: string[]
    }>('/api/masking/info'),

  // LLM router status / reload / save
  llmProviders: () =>
    request<{
      strategy?: string
      providers: Array<{
        id: string
        model: string
        kind?: string
        api_version?: string
        base_url: string
        enabled: boolean
        tags: string[]
        api_key_last4?: string
        timeout_s?: number
        /** auto | off | low | high — 推理强度覆盖（backend/llm_reasoning.py）。 */
        reasoning?: string
        consec_failures?: number
        /** epoch 秒（后端 time.time()），不是 ISO 串；用 toMs() 归一。 */
        last_ok_at?: number | string | null
        last_fail_at?: number | string | null
        last_error?: string | null
        /** 保存了但没在用：没有 llm_failover（企业版）授权时，第一个之外的 provider。 */
        locked?: boolean
      }>
    }>('/api/llm/providers'),

  llmReload: () =>
    request<{
      providers: Array<{ id: string; model: string; base_url: string; enabled: boolean }>
    }>('/api/llm/reload', { method: 'POST', admin: true }),

  llmProvidersSave: (req: {
    providers: Array<{
      id: string
      kind?: string
      api_version?: string
      base_url: string
      api_key: string  // empty = keep existing
      model: string
      enabled: boolean
      tags: string[]
      timeout_s: number
      reasoning?: string
    }>
  }) =>
    request<{
      providers: Array<{
        id: string
        model: string
        base_url: string
        enabled: boolean
        api_key_last4?: string
      }>
    }>('/api/llm/providers/save', {
      method: 'POST',
      body: JSON.stringify(req),
      admin: true,
    }),

  // Embedding (RAG vector model) GUI config
  auditEvents: (params?: {
    from_ts?: string
    to_ts?: string
    action?: string
    user?: string
    target_index?: string
    outcome?: string
    /** `llm` = only actions that are a model call (backend audit_routes.LLM_ACTIONS). */
    kind?: 'llm'
    size?: number
    offset?: number
  }) => {
    const qs = new URLSearchParams()
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
      }
    }
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      audit_index: string
      audit_enabled?: boolean
      /** Aggregations over the whole filtered window, not the page of events. */
      summary?: {
        over_time: Array<{ ts: string; count: number; failed: number }>
        by_action: Array<{ key: string; count: number }>
        by_outcome: Array<{ key: string; count: number }>
        by_user: Array<{ key: string; count: number }>
        /** Null when nothing in the window carried a duration. */
        duration_p50_ms: number | null
        duration_p95_ms: number | null
      }
      events: Array<{
        '@timestamp'?: string
        action?: string
        user?: { username?: string; roles?: string[] } | null
        index?: string
        license_status?: string
        prompt_version?: string | null
        duration_ms?: number
        outcome?: string
        error?: string
        extra?: Record<string, unknown>
      }>
    }>(`/api/audit/events${suffix}`, { admin: true })
  },

  // Server-side conversations list (Round 6)
  conversationsList: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      conversations: Array<{
        id: string
        created_at: number
        last_at: number
        turn_count: number
        first_question: string | null
        /** 最后一轮的状态；列表上据此给个「上次失败 / 已中断」的角标。 */
        last_status?: 'pending' | 'done' | 'failed' | 'aborted' | null
      }>
    }>(`/api/conversations${suffix}`)
  },

  // Analysis archive (investigation + triage results)
  analysisList: (params?: {
    kind?: string
    limit?: number
    before?: number
    q?: string
    since?: number
  }) => {
    const qs = new URLSearchParams()
    if (params?.kind) qs.set('kind', params.kind)
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.before) qs.set('before', String(params.before))
    if (params?.q) qs.set('q', params.q)
    if (params?.since) qs.set('since', String(params.since))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ total: number; records: AnalysisSummary[] }>(
      `/api/analysis${suffix}`,
    )
  },

  analysisDetail: (id: string) =>
    request<AnalysisRecord>(`/api/analysis/${encodeURIComponent(id)}`),

  // 资产 / 身份表的只读一面
  usersList: () => request<UsersPayload>('/api/users'),

  userCreate: (body: { username: string; password: string; role: UserRole }) =>
    request<UsersPayload>('/api/users', { method: 'POST', body: JSON.stringify(body) }),

  /** 只发要改的字段：后端按「给了才改」处理。 */
  userUpdate: (
    username: string,
    body: { password?: string; role?: UserRole; disabled?: boolean },
  ) =>
    request<UsersPayload>(`/api/users/${encodeURIComponent(username)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  userDelete: (username: string) =>
    request<UsersPayload>(`/api/users/${encodeURIComponent(username)}`, {
      method: 'DELETE',
    }),

  // Failed cases / negative feedback (Round 6)
  failedCases: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.offset) qs.set('offset', String(params.offset))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      cases: Array<{
        timestamp?: string
        question?: string
        source?: string
        aql?: string | null
        correct?: boolean
        comment?: string | null
        suggested_aql?: string | null
        prompt_version?: string | null
        aql_was_edited?: boolean | null
      }>
    }>(`/api/feedback/failed-cases${suffix}`, { admin: true })
  },

  failedCaseDelete: (idx: number) =>
    request<{ ok: boolean; remaining: number }>(`/api/feedback/failed-cases/${idx}`, {
      method: 'DELETE',
      admin: true,
    }),

  // Fetch ALL failed cases by paging through the offset endpoint (the per-call
  // limit only returns one page). Bounded by `max` so a huge eval set can't
  // OOM the browser; the caller surfaces the cap to the user.
  failedCasesAll: async (opts?: { pageSize?: number; max?: number }) => {
    const pageSize = opts?.pageSize ?? 200
    const max = opts?.max ?? 5000
    const first = await api.failedCases({ limit: pageSize, offset: 0 })
    const total = first.total
    const cases = [...first.cases]
    let offset = pageSize
    while (cases.length < total && cases.length < max && offset < total) {
      const r = await api.failedCases({ limit: pageSize, offset })
      cases.push(...r.cases)
      if (r.cases.length < pageSize) break
      offset += pageSize
    }
    // Compute `capped` against what we actually return (post-slice): the paging
    // loop can overshoot `max` by up to a page, so comparing `total` to the
    // un-sliced length could report capped:false while silently dropping rows.
    const returned = cases.slice(0, max)
    return { total, cases: returned, capped: total > returned.length }
  },

  // Dashboards (Round 6)
  reportGenerate: (
    period: 'daily' | 'weekly' | 'monthly',
    range?: { since?: string; until?: string },
  ) =>
    request<{
      period: string
      label: string
      generated_at: string
      start_at: string
      end_at: string
      markdown: string
      summary: {
        total: number
        success: number
        fail: number
        success_rate: number
        unique_users: number
        unique_indexes: number
        avg_duration_ms: number | null
        by_action: Array<{ action: string; count: number; success: number; fail: number }>
        top_indexes: Array<{ index: string; count: number }>
        top_users: Array<{ user: string; count: number }>
      }
      license_status?: string
    }>('/api/reports/generate', {
      method: 'POST',
      body: JSON.stringify({
        period,
        ...(range?.since ? { start: range.since, end: range.until } : {}),
      }),
    }),

  // Automated patrol report archive (Wave / 巡检)
  reportsHistory: (params?: { period?: string; limit?: number }) => {
    const qs = new URLSearchParams()
    if (params?.period) qs.set('period', params.period)
    if (params?.limit) qs.set('limit', String(params.limit))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      reports: Array<{
        period: string
        boundary_key: string
        generated_at: string
        start_at: string
        end_at: string
        license_status?: string | null
        summary?: { total?: number; success_rate?: number } & Record<string, unknown>
        health?: {
          es_reachable?: boolean
          es_write?: string
          license_status?: string
          audit_enabled?: boolean
          sso?: string
          providers?: Array<{ id: string; enabled: boolean; total_failures?: number }>
        } | null
        security_triage?: {
          index?: string
          window_minutes?: number
          total_alerts?: number
          total_clusters?: number
          scored_clusters?: number
          severity_counts?: Record<string, number>
          likely_fp?: number
        } | null
        markdown?: string
      }>
    }>(`/api/reports/history${suffix}`)
  },

  // ---- Notify: Feishu report/alert forwarding config + delivery status ----
  notifyConfig: () =>
    request<NotifyConfig>('/api/notify/config'),

  notifySaveSchedule: (schedule: {
    periods: string[]
    hour: number
    tz?: string
    alert_severity_threshold?: string
  }) =>
    request<NotifyConfig>('/api/notify/schedule', {
      method: 'PUT',
      body: JSON.stringify(schedule),
      admin: true,
    }),

  notifyUpsertTarget: (target: NotifyTargetInput) =>
    request<NotifyConfig>('/api/notify/targets', {
      method: 'POST',
      body: JSON.stringify(target),
      admin: true,
    }),

  notifyDeleteTarget: (id: string) =>
    request<NotifyConfig>(`/api/notify/targets/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      admin: true,
    }),

  notifyTestTarget: (id: string) =>
    request<{ ok: boolean; error?: string }>(
      `/api/notify/targets/${encodeURIComponent(id)}/test`,
      { method: 'POST', admin: true },
    ),

  notifySaveSmtp: (smtp: NotifySmtpInput) =>
    request<NotifyConfig>('/api/notify/smtp', {
      method: 'PUT',
      body: JSON.stringify(smtp),
      admin: true,
    }),

  /* 重投一条投递。死信是它存在的理由 —— webhook 被撤销、SMTP 密码改了，修好
     之后那几条报告不该只能靠客户自己补。 */
  notifyRetryDelivery: (id: string) =>
    request<{ ok: boolean }>(
      `/api/notify/deliveries/${encodeURIComponent(id)}/retry`,
      { method: 'POST', admin: true },
    ),

  notifyDeliveries: (params?: { kind?: string; status?: string; limit?: number }) => {
    const qs = new URLSearchParams()
    if (params?.kind) qs.set('kind', params.kind)
    if (params?.status) qs.set('status', params.status)
    if (params?.limit) qs.set('limit', String(params.limit))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ deliveries: NotifyDelivery[] }>(`/api/notify/deliveries${suffix}`)
  },

  // ---- Real-time alerts ----
  // `before` = strict upper-bound @timestamp cursor for infinite scroll; `rule`
  // = phrase-prefix on rule_name/rule_id; `since`/`until` = @timestamp range.
  alertsList: (params?: {
    limit?: number
    severity?: string
    before?: string
    rule?: string
    since?: string
    until?: string
    status?: string
  }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.severity) qs.set('severity', params.severity)
    if (params?.before) qs.set('before', params.before)
    if (params?.rule) qs.set('rule', params.rule)
    if (params?.since) qs.set('since', params.since)
    if (params?.until) qs.set('until', params.until)
    if (params?.status) qs.set('status', params.status)
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{ alerts: RealtimeAlert[] }>(`/api/alerts${suffix}`)
  },

  alertDetail: (id: string) =>
    request<AlertDetail>(`/api/alerts/${encodeURIComponent(id)}`),

  alertConsoleLink: (id: string) =>
    request<{ url: string }>(`/api/alerts/${encodeURIComponent(id)}/console-link`),

  /** Events that contributed to the offense (AQL INOFFENSE). */
  alertEvents: (id: string, params?: { limit?: number; window_minutes?: number }) => {
    const qs = new URLSearchParams()
    if (params?.limit) qs.set('limit', String(params.limit))
    if (params?.window_minutes) qs.set('window_minutes', String(params.window_minutes))
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<ExecuteResponse>(`/api/alerts/${encodeURIComponent(id)}/events${suffix}`)
  },

  alertNotes: (id: string) =>
    request<{ notes: Array<{ id: number; note_text: string; create_time: number; username: string }> }>(
      `/api/alerts/${encodeURIComponent(id)}/notes`,
    ),

  /** The three writes to QRadar: note / close / assign / follow-up. */
  alertActions: (id: string, body: { note?: string; closing_reason_id?: number; assigned_to?: string; follow_up?: boolean }) =>
    request<{ ok: boolean; actions: string[]; alert: RealtimeAlert }>(`/api/alerts/${encodeURIComponent(id)}/actions`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  alertClosingReasons: () =>
    request<{ reasons: OffenseClosingReason[] }>('/api/alerts/closing-reasons'),

  alertsSync: () =>
    request<{ new: number } & AlertIngestStatus>('/api/alerts/sync', { method: 'POST' }),

  /** Overview counts for the alert feed. Severity is deliberately not a
      parameter — the severity mix is what this draws. */
  alertsStats: (params?: { rule?: string; since?: string; until?: string }) => {
    const qs = new URLSearchParams()
    for (const [k, v] of Object.entries(params ?? {})) if (v) qs.set(k, v)
    const suffix = qs.toString() ? `?${qs}` : ''
    return request<{
      total: number
      by_severity: Array<{ key: string; count: number }>
      by_rule: Array<{ key: string; count: number }>
      by_status?: Array<{ key: string; count: number }>
      over_time: Array<{ ts: string; count: number }>
    }>(`/api/alerts/stats${suffix}`)
  },

  alertIngestStatus: () =>
    request<AlertIngestStatus>('/api/alerts/ingest/status'),


  // Online image update — container downloads + verifies + stages a newer
  // release; the actual docker load / retag / health-gate / rollback is the
  // host-side rst-update.sh (containers can't run docker). Both admin-gated.
  releaseStatus: () =>
    request<{
      running_version: string
      updater_version: number
      staged_version: string | null
      artifacts: Array<{ kind?: string; sha256?: string; size?: number }>
      staged_at: string | null
      min_updater_version?: number
      // What the license server last offered via heartbeat (null = no update).
      available: { version: string; manifest_url?: string; artifacts?: unknown[] } | null
      /** false = 一次心跳都没成功，还没问过更新源，「已是最新」无从谈起。 */
      checked?: boolean
      /** RST_UPDATE_CHECK=0：网关不联系更新源，下载会被拒。 */
      check_disabled?: boolean
      /** 当前版本到待装版本（已暂存的优先）之间每一版的说明，新的在前。 */
      upgrade_notes?: { from: string; to: string; entries: ReleaseNote[] } | null
    }>('/api/admin/release/status', { admin: true }),

  releaseHistory: () =>
    request<{
      running_version: string
      records: UpdateRecord[]
      /** 还没有记录时：当前及之前共三个版本的说明。 */
      fallback: ReleaseNote[]
      releases_url: string
    }>('/api/admin/release/history', { admin: true }),

  releaseNotice: () =>
    request<{ notice: { id: string; from: string; to: string; notes: ReleaseNote[] } | null }>(
      '/api/admin/release/notice', { admin: true }),

  releaseNoticeAck: (id: string) =>
    request<{ ok: boolean }>('/api/admin/release/notice/ack', {
      method: 'POST', admin: true, body: JSON.stringify({ id }),
    }),

  releaseDownload: () =>
    request<{
      running_version: string
      updater_version: number
      staged_version: string | null
      artifacts: Array<{ kind?: string; sha256?: string; size?: number }>
      staged_at: string | null
    }>('/api/admin/release/download', { method: 'POST', admin: true }),

  // Gateway settings — flat keys + sensitive sentinel pattern (Round 5)
  getSettings: () =>
    request<{ settings: Record<string, string> }>('/api/settings'),

  saveSettings: (req: Record<string, string | boolean>) =>
    request<{ settings: Record<string, string> }>('/api/settings', {
      method: 'POST',
      body: JSON.stringify(req),
      admin: true,
    }),

  /* Dial a candidate QRadar Console without saving it. Sending `{}` re-tests
     whatever is configured now. Never throws on a bad Console — an unreachable
     host is an expected answer here, so it comes back as `ok: false` + a
     message to render. */
  testQradarConnection: (req: {
    url?: string
    token?: string
    api_version?: string
    verify_certs?: boolean
    ca_cert?: string
  }) =>
    request<{
      ok: boolean
      version?: string
      build?: string
      latency_ms?: number
      permissions?: Record<string, boolean>
      error?: string
    }>('/api/settings/qradar/test', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  /** Posture card: log-source health counts. */
  postureLogSources: (refresh?: boolean) =>
    request<{
      total: number
      enabled: number
      errored: number
      silent: number
      silent_hours: number
      eps: number
      by_type: Array<{ key: string; count: number }>
      problem: Array<{ name: string; status: string | null; last_event_time: number | null }>
    }>(`/api/posture/log-sources${refresh ? '?refresh=true' : ''}`),

  stateList: <T = unknown>(kind: string) =>
    request<{
      items: Array<{ key: string; value: T; updated_at: string | null; updated_by: string | null }>
    }>(`/api/state/${encodeURIComponent(kind)}`),

  stateGet: <T = unknown>(kind: string, key: string) =>
    request<{ key: string; value: T | null }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
    ),

  statePut: (kind: string, key: string, value: unknown) =>
    request<{ ok: boolean }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
      { method: 'PUT', body: JSON.stringify(value) },
    ),

  stateDelete: (kind: string, key: string) =>
    request<{ ok: boolean }>(
      `/api/state/${encodeURIComponent(kind)}/${encodeURIComponent(key)}`,
      { method: 'DELETE' },
    ),

  // v1.0.5 — batch triage
  triageBatch: (req: {
    offenses?: Record<string, unknown>[]
    window_minutes?: number
    max_offenses?: number
    max_clusters_to_llm?: number
    reasoning?: 'on' | 'off'
  }) =>
    request<{
      total_alerts: number
      total_clusters: number
      scored_clusters: number
      truncated: boolean
      clusters: Array<{
        cluster_id: string
        rule_id: string
        subject_field: string
        subject_value: string
        count: number
        alert_ids: string[]
        first_seen: string | null
        last_seen: string | null
        severity: string
        priority_rank: number
        recommendation: string
        is_likely_fp: boolean
        fp_reason: string
        attack_intent: string
      }>
      skipped_clusters?: Array<{ cluster_id: string; count: number; reason: string }>
      rag_chunks_used?: number
    }>('/api/triage/batch', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
}
