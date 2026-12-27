// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { renderToStaticMarkup } from 'react-dom/server'
import { beforeEach, describe, expect, it } from 'vitest'

import type { ReleaseNote } from '@/lib/api'
import { setLang } from '@/lib/i18n'
import { ReleaseNotes } from './release-notes'

const note = (over: Partial<ReleaseNote>): ReleaseNote => ({
  version: '1.0.0', published_at: '', notes_zh: '', notes_en: '', before_zh: '', before_en: '', ...over,
})

/*
 * 更新说明统一标准第 1 节：「升级前请注意」合并放最上面，版本新的在前，按当前语言
 * 显示、缺一种显示另一种，取不到时写明，说明里的 HTML 不执行。
 */
describe('ReleaseNotes', () => {
  beforeEach(() => setLang('zh'))

  it('puts every "before you upgrade" first, then each version in order', () => {
    const html = renderToStaticMarkup(
      <ReleaseNotes
        entries={[
          note({ version: '1.3.0', notes_zh: '修复了 C', before_zh: '先替换脚本' }),
          note({ version: '1.2.0', notes_zh: '修复了 B', before_zh: '先备份' }),
        ]}
      />,
    )
    const at = (s: string) => html.indexOf(s)
    expect(at('升级前请注意')).toBeGreaterThan(-1)
    expect(at('先替换脚本')).toBeLessThan(at('修复了 C'))
    expect(at('先备份')).toBeLessThan(at('修复了 C'))
    expect(at('修复了 C')).toBeLessThan(at('修复了 B'))
  })

  it('leaves "before you upgrade" out once the upgrade is done', () => {
    const html = renderToStaticMarkup(
      <ReleaseNotes entries={[note({ version: '1.3.0', notes_zh: '修复了 C', before_zh: '先替换脚本' })]} before={false} />,
    )
    expect(html).not.toContain('升级前请注意')
    expect(html).not.toContain('先替换脚本')
    expect(html).toContain('修复了 C')
  })

  it('drops a version that had only "before you upgrade" once it is hidden', () => {
    const only = note({ version: '1.3.0', before_zh: '先替换脚本' })
    expect(renderToStaticMarkup(<ReleaseNotes entries={[only]} before={false} />)).toBe('')
    const html = renderToStaticMarkup(
      <ReleaseNotes entries={[only, note({ version: '1.2.0', notes_zh: '修复了 B' })]} before={false} />,
    )
    expect(html).not.toContain('1.3.0')
    expect(html).toContain('修复了 B')
  })

  it('falls back to the other language', () => {
    setLang('en')
    const html = renderToStaticMarkup(
      <ReleaseNotes entries={[note({ notes_zh: '只有中文' }), note({ version: '0.9', notes_en: 'English' })]} />,
    )
    expect(html).toContain('只有中文')
    expect(html).toContain('English')
  })

  it('says so when there are no notes', () => {
    expect(renderToStaticMarkup(<ReleaseNotes entries={[]} />)).toContain('没有取到更新说明')
  })

  it('renders HTML in the notes as text', () => {
    const html = renderToStaticMarkup(
      <ReleaseNotes entries={[note({ notes_zh: '修复 <script>alert(1)</script>' })]} />,
    )
    expect(html).not.toContain('<script>')
  })
})
