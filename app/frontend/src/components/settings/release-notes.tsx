// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { AlertCircleIcon } from '@hugeicons/core-free-icons'
import { Alert, AlertDescription, AlertTitle } from '@/components/reui/alert'
import { Markdown } from '@/components/markdown'
import type { ReleaseNote } from '@/lib/api'
import { useLang, useT } from '@/lib/i18n'
import { updatesCopy } from '@/locales/updates'

/*
 * 一段版本区间的更新说明：「升级前请注意」合并放最上面，下面每个版本一节，新的
 * 在前。正文是 Markdown，走 `Markdown`（react-markdown，不解析 HTML、不加载图片）。
 * 按当前语言显示，缺一种时显示另一种。更新前、更新记录、更新后提示三处共用；
 * 后两处已经升级完了，传 `before={false}` 不再显示「升级前请注意」；这时只有这一段的
 * 版本也不显示，免得只剩一个空标题，全都只有这一段时什么也不画（说明是取到了的）。
 */
export function ReleaseNotes({
  entries,
  before: showBefore = true,
}: {
  entries: ReleaseNote[]
  before?: boolean
}) {
  const t = useT(updatesCopy)
  const lang = useLang()
  const pick = (zh: string, en: string) => (lang === 'en' ? en || zh : zh || en)

  const shown = showBefore ? entries : entries.filter((e) => pick(e.notes_zh, e.notes_en))
  if (shown.length === 0 && entries.length > 0) return null
  if (shown.length === 0) {
    return <p className="text-13 text-muted-foreground">{t('notesMissing')}</p>
  }
  const before = (showBefore ? entries : [])
    .map((e) => ({ version: e.version, text: pick(e.before_zh, e.before_en) }))
    .filter((b) => b.text)

  return (
    <div className="flex flex-col gap-4" data-testid="release-notes">
      {before.length > 0 && (
        <Alert variant="warning">
          <HugeiconsIcon icon={AlertCircleIcon} strokeWidth={2} className="size-4" />
          <AlertTitle>{t('beforeUpgrade')}</AlertTitle>
          <AlertDescription>
            {before.map((b) => (
              <div key={b.version}>
                {before.length > 1 && <p className="font-mono text-xs">{b.version}</p>}
                <Markdown>{b.text}</Markdown>
              </div>
            ))}
          </AlertDescription>
        </Alert>
      )}
      {shown.map((e) => (
        <section key={e.version} aria-label={e.version} className="flex flex-col gap-1.5">
          <h4 className="flex items-baseline gap-2 text-13 font-medium">
            <span className="font-mono">{e.version}</span>
            {e.published_at && (
              <time dateTime={e.published_at} className="text-xs font-normal text-muted-foreground">
                {e.published_at.slice(0, 10)}
              </time>
            )}
          </h4>
          <Markdown>{pick(e.notes_zh, e.notes_en)}</Markdown>
        </section>
      ))}
    </div>
  )
}
