// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { escapeCell } from '@/lib/csv'
import { translate } from '@/lib/i18n'
import { libCopy } from '@/locales/lib'

/* Filter maths behind /v2/audit. Pure so the validation rules (which decide
 * whether a query is sent at all) are testable without a DOM. */

export type AuditRange = '1h' | '24h' | '7d' | '30d' | 'custom'

// Committed filter portion of an audit query (everything except size/offset).
export interface AuditFilterParams {
  from_ts?: string
  to_ts?: string
  action?: string
  outcome?: string
  user?: string
  target_index?: string
}

export interface AuditFilterInput {
  range: AuditRange
  customFrom: string
  customTo: string
  action: string
  outcome: string
  user: string
  targetIndex: string
}

export function computeRange(
  range: AuditRange,
  customFrom: string,
  customTo: string,
  now: number = Date.now(),
): { from_ts: string | null; to_ts: string | null } {
  if (range === 'custom') {
    return {
      from_ts: customFrom ? new Date(customFrom).toISOString() : null,
      to_ts: customTo ? new Date(customTo).toISOString() : null,
    }
  }
  const HOUR = 60 * 60 * 1000
  const ms = { '1h': HOUR, '24h': 24 * HOUR, '7d': 7 * 24 * HOUR, '30d': 30 * 24 * HOUR }[range] ?? 7 * 24 * HOUR
  return {
    from_ts: new Date(now - ms).toISOString(),
    to_ts: null,
  }
}

/* Build filter params from the live filter state. Returns an error string for
 * invalid custom ranges rather than silently degrading to full/empty. */
export function buildAuditFilters(
  f: AuditFilterInput,
  now: number = Date.now(),
): { params?: AuditFilterParams; error?: string } {
  if (f.range === 'custom') {
    if (!f.customFrom && !f.customTo) {
      return { error: translate(libCopy, 'afNeedOneBound') }
    }
    if (
      f.customFrom &&
      f.customTo &&
      new Date(f.customFrom).getTime() > new Date(f.customTo).getTime()
    ) {
      return { error: translate(libCopy, 'afStartAfterEnd') }
    }
  }
  const { from_ts, to_ts } = computeRange(f.range, f.customFrom, f.customTo, now)
  const params: AuditFilterParams = {}
  if (from_ts) params.from_ts = from_ts
  if (to_ts) params.to_ts = to_ts
  if (f.action) params.action = f.action
  if (f.outcome) params.outcome = f.outcome
  if (f.user.trim()) params.user = f.user.trim()
  if (f.targetIndex.trim()) params.target_index = f.targetIndex.trim()
  return { params }
}

/* ---------------- CSV 导出 ---------------- */

/** 审计事件里 CSV 用得到的那几个字段。真实形状见 backend/audit.py write_event。 */
export interface AuditCsvEvent {
  '@timestamp'?: string
  action?: string
  outcome?: string
  user?: { username?: string } | string | null
  index?: string
  duration_ms?: number
  request_id?: string
  extra?: Record<string, unknown>
}

export const AUDIT_CSV_COLUMNS = [
  '@timestamp', 'action', 'outcome', 'user', 'target_index', 'duration_ms',
  'tokens_in', 'tokens_out', 'model', 'request_id',
] as const

/* 列名是对外的口径，取值按事件的真实位置：user 是对象、目标叫 `index`、
   token 用量在 extra.usage（OpenAI 的 prompt/completion_tokens）、模型和
   request_id 也在 extra 里。原来直接按列名取顶层字段，导出来一半是空、
   user 一列是 [object Object]。 */
export function auditCsvRow(r: AuditCsvEvent): Record<(typeof AUDIT_CSV_COLUMNS)[number], unknown> {
  const extra = (r.extra ?? {}) as Record<string, unknown>
  const usage = (typeof extra.usage === 'object' && extra.usage ? extra.usage : {}) as Record<string, unknown>
  const user = r.user
  return {
    '@timestamp': r['@timestamp'],
    action: r.action,
    outcome: r.outcome,
    user: typeof user === 'object' && user ? user.username : user,
    target_index: r.index,
    duration_ms: r.duration_ms,
    tokens_in: extra.tokens_in ?? usage.prompt_tokens ?? usage.input_tokens,
    tokens_out: extra.tokens_out ?? usage.completion_tokens ?? usage.output_tokens,
    model: extra.model ?? extra.provider,
    request_id: r.request_id ?? extra.request_id,
  }
}

// Same cell rules as every other export, formula neutralising included: user
// names (from the IdP under SSO) and `source` reach these cells.
export function auditCsv(rows: AuditCsvEvent[]): string {
  return [
    AUDIT_CSV_COLUMNS.join(','),
    ...rows.map((r) => {
      const row = auditCsvRow(r)
      return AUDIT_CSV_COLUMNS.map((k) => escapeCell(row[k])).join(',')
    }),
  ].join('\n')
}
