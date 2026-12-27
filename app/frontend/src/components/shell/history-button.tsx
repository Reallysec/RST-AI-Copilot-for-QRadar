// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { HistoryIcon } from '@hugeicons/core-free-icons'

import { useT } from '@/lib/i18n'
import { OPEN_HISTORY_EVENT } from '@/components/HistoryDrawer'
import { shellCopy } from '@/locales/shell'
import { Button } from '@/components/ui/button'

/*
 * The history drawer's opener, next to the search row.
 * Same variant and size the rail header's two buttons take, so the pair reads
 * as one control group.
 *
 * It used to live in the top bar; before that it was a floating pill in the
 * bottom-right corner, which on narrow screens had to dodge the composer to
 * avoid covering 发送.
 */
const openHistory = () => window.dispatchEvent(new Event(OPEN_HISTORY_EVENT))

export function HistoryButton() {
  const label = useT(shellCopy)('queryHistory')
  return (
    <Button onClick={openHistory} aria-label={label} title={label} size="icon-sm" variant="ghost" type="button" className="size-8 opacity-60 hover:opacity-100">
      <HugeiconsIcon aria-hidden="true" className="size-4" icon={HistoryIcon} strokeWidth={2} />
    </Button>
  )
}
