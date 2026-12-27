// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { InvestigateResponse } from '@/lib/api'

/**
 * 把调查结论里的脱敏值（10.10.x.x、s***m）换回真实值，只用于显示。
 *
 * 模型写的结论是脱敏的，网关另附一份「脱敏值 → 真实值」。一个脱敏值对应多个真实值时
 * 网关不给对照，这里就原样显示。`tool_trace` 是模型当时写的查询，不替换。
 */
export function withRealValues(data: InvestigateResponse): InvestigateResponse {
  const map = data.real_values
  const masks = Object.keys(map ?? {}).sort((a, b) => b.length - a.length)
  if (!map || masks.length === 0) return data
  const escaped = masks.map((m) => m.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const re = new RegExp(`(?<![A-Za-z0-9_])(?:${escaped.join('|')})(?![A-Za-z0-9_])`, 'g')
  const walk = (v: unknown): unknown => {
    if (typeof v === 'string') return v.replace(re, (m) => map[m] ?? m)
    if (Array.isArray(v)) return v.map(walk)
    if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, walk(x)]))
    return v
  }
  return { ...(walk(data) as InvestigateResponse), tool_trace: data.tool_trace, real_values: map }
}
