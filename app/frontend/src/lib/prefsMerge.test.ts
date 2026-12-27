// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { describe, expect, it } from 'vitest'
import { mergePrefs } from './prefs'

describe('mergePrefs', () => {
  it('keeps fields it does not special-case (defaultSource, thinking)', () => {
    const local = { defaultSource: 'flows', thinking: 'on' as const, updatedAt: 1000 }
    const server = { lang: 'en' as const, updatedAt: 2000 }
    expect(mergePrefs(local, server)).toMatchObject({
      lang: 'en', defaultSource: 'flows', thinking: 'on', updatedAt: 2000,
    })
  })

  it('newer side wins per field', () => {
    const local = { pageSize: 50, thinking: 'on' as const, updatedAt: 3000 }
    const server = { pageSize: 20, thinking: 'off' as const, defaultIndex: 'x', updatedAt: 2000 }
    expect(mergePrefs(local, server)).toMatchObject({
      pageSize: 50, thinking: 'on', defaultIndex: 'x', updatedAt: 3000,
    })
    expect(mergePrefs({ ...local, updatedAt: 1000 }, server)).toMatchObject({ pageSize: 20, thinking: 'off' })
  })

  it('an avatar removed on another device (null tombstone) stays removed', () => {
    const local = { avatar: 'data:image/png;base64,AAA', updatedAt: 1000 }
    const server = { avatar: null, updatedAt: 2000 }
    expect(mergePrefs(local, server).avatar).toBeNull()
  })
})
