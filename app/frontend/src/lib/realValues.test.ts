// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'
import type { InvestigateResponse } from '@/lib/api'
import { withRealValues } from '@/lib/realValues'

const verdict = {
  summary: '账号s***m从 185.220.x.x 登录，10.10.x.x 未确认，xs***m 不是它',
  affected_assets: [{ type: 'account', id: 's***m' }],
  tool_trace: [{ tool: 'aql_search', args: "username='s***m'", hit_count: 1 }],
  context_count: 3,
  real_values: { 's***m': 'sys$&adm', '185.220.x.x': '185.220.101.7' },
} as unknown as InvestigateResponse

describe('withRealValues', () => {
  it('replaces whole masks in the text, not in the query trace', () => {
    const out = withRealValues(verdict)
    expect(out.summary).toBe('账号sys$&adm从 185.220.101.7 登录，10.10.x.x 未确认，xs***m 不是它')
    expect(out.affected_assets[0].id).toBe('sys$&adm')
    expect(out.tool_trace).toEqual(verdict.tool_trace)
    expect(out.context_count).toBe(3)
  })

  it('leaves the original masked, and older records as they are', () => {
    withRealValues(verdict)
    expect(verdict.affected_assets[0].id).toBe('s***m')
    const old = { ...verdict, real_values: undefined }
    expect(withRealValues(old)).toBe(old)
  })
})
