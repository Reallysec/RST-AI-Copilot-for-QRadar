// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { translate } from '@/lib/i18n'
import { libCopy } from '@/locales/lib'

/** Per-generation cost line: elapsed time + tokens (or output chars). */
export function genCostText(c: {
  duration_ms?: number
  output_chars?: number
  usage?: {
    prompt_tokens?: number | null
    completion_tokens?: number | null
    total_tokens?: number | null
  } | null
}): string {
  const parts: string[] = []
  if (c.duration_ms != null) parts.push(`${(c.duration_ms / 1000).toFixed(1)}s`)
  const u = c.usage
  if (u && u.total_tokens != null) {
    const io =
      u.prompt_tokens != null && u.completion_tokens != null
        ? ` (in ${u.prompt_tokens}/out ${u.completion_tokens})`
        : ''
    parts.push(`${u.total_tokens} tok${io}`)
  } else if (c.output_chars != null) {
    parts.push(translate(libCopy, 'outputChars', { n: c.output_chars }))
  }
  return parts.join(' · ')
}
