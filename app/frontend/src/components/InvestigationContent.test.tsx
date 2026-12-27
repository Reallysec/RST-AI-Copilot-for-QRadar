// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { InvestigateResponse } from '@/lib/api'
import { InvestigationContent } from '@/components/InvestigationDialog'

it('draws the real values and leaves unresolved masks', () => {
  const html = renderToStaticMarkup(
    <InvestigationContent
      data={{
        summary: 's***m logged in from 10.10.x.x', alert_type: 'x', severity: 'high', is_likely_false_positive: false,
        false_positive_reason: '', timeline: [{ time: '10:00', event: 'useradd s***m' }], attack_chain: [],
        mitre_techniques: [], affected_assets: [{ type: 'account', id: 's***m' }], recommended_actions: ['disable s***m'],
        confidence: 'high', context_count: 1, real_values: { 's***m': 'sysadm' },
      } satisfies InvestigateResponse}
    />,
  )
  expect(html).toContain('sysadm logged in from 10.10.x.x')
  expect(html).toContain('disable sysadm')
  expect(html).not.toContain('s***m')
})
