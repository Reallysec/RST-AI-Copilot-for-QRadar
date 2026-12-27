// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowDown01Icon, LinkSquare02Icon } from '@hugeicons/core-free-icons'
import { Badge } from '@/components/reui/badge'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import {
  Frame, FrameFooter, FrameHeader, FramePanel, FrameTitle,
} from '@/components/reui/frame'
import { ReleaseNotes } from '@/components/settings/release-notes'
import { api, type UpdateRecord } from '@/lib/api'
import { formatTs } from '@/lib/alertsFeed'
import { useT } from '@/lib/i18n'
import { updatesCopy, type UpdatesKey } from '@/locales/updates'

type History = Awaited<ReturnType<typeof api.releaseHistory>>

const RESULT: Record<NonNullable<UpdateRecord['result']>, { key: UpdatesKey; variant: 'success-light' | 'destructive-light' | 'warning-light' | 'secondary' }> = {
  success: { key: 'resultSuccess', variant: 'success-light' },
  failed: { key: 'resultFailed', variant: 'destructive-light' },
  rolled_back: { key: 'resultRolledBack', variant: 'warning-light' },
  in_progress: { key: 'resultInProgress', variant: 'secondary' },
  incomplete: { key: 'resultIncomplete', variant: 'destructive-light' },
}
const METHOD: Record<NonNullable<UpdateRecord['method']>, UpdatesKey> = {
  online: 'methodOnline',
  offline: 'methodOffline',
  installer: 'methodInstaller',
  cli: 'methodCli',
}

/*
 * 更新记录：宿主机脚本记下的最近三次更新（一次升级跨多个版本也算一次），最近一次
 * 展开、其余折叠。还没有记录时只列当前及之前共三个版本的说明，不编时间和结果。
 * 底部「查看全部版本」去公开仓库的 Releases。
 */
export function UpdateHistoryCard() {
  const t = useT(updatesCopy)
  const [data, setData] = useState<History | null>(null)

  useEffect(() => {
    let alive = true
    api
      .releaseHistory()
      .then((r) => alive && setData(r))
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [])

  if (!data) return null

  return (
    <Frame dense className="w-full min-w-0" data-testid="update-history">
      <FrameHeader className="gap-0.5">
        <FrameTitle>{t('historyTitle')}</FrameTitle>
      </FrameHeader>
      <FramePanel className="flex flex-col gap-2">
        {data.records.length > 0 ? (
          data.records.map((r, i) => (
            <HistoryItem key={r.id} record={r} defaultOpen={i === 0} />
          ))
        ) : (
          <>
            <p className="text-13 text-muted-foreground">{t('historyEmpty')}</p>
            <ReleaseNotes entries={data.fallback} before={false} />
          </>
        )}
      </FramePanel>
      <FrameFooter className="flex-row justify-end">
        <Button
          variant="outline"
          size="sm"
          render={<a href={data.releases_url} target="_blank" rel="noopener noreferrer" />}
        >
          {t('viewAll')}
          <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} className="size-3.5" />
        </Button>
      </FrameFooter>
    </Frame>
  )
}

function HistoryItem({
  record: r,
  defaultOpen,
}: {
  record: UpdateRecord
  defaultOpen: boolean
}) {
  const t = useT(updatesCopy)
  const result = RESULT[r.result ?? 'incomplete']
  const failed = r.result !== 'success' && r.result !== 'in_progress'
  const when = r.finished_at || r.started_at

  return (
    <Collapsible defaultOpen={defaultOpen} className="rounded-lg border" data-testid="update-record">
      <CollapsibleTrigger className="flex w-full items-center gap-3 px-3 py-2.5 text-left">
        <span className="font-mono text-13">
          {t('fromTo', { from: r.from || t('unknownVersion'), to: r.to })}
        </span>
        {when && <time dateTime={when} className="text-xs text-muted-foreground">{formatTs(when)}</time>}
        <Badge size="sm" variant={result.variant} className="ml-auto" data-result={r.result}>
          {t(result.key)}
        </Badge>
        <HugeiconsIcon
          icon={ArrowDown01Icon}
          strokeWidth={2}
          className="size-4 shrink-0 text-muted-foreground transition-transform in-data-open:rotate-180"
          aria-hidden="true"
        />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="flex flex-col gap-3 border-t px-3 py-3">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-13">
            {r.operator && (
              <>
                <dt className="text-muted-foreground">{t('operator')}</dt>
                <dd>{r.operator}</dd>
              </>
            )}
            {r.method && (
              <>
                <dt className="text-muted-foreground">{t('method')}</dt>
                <dd>{t(METHOD[r.method])}</dd>
              </>
            )}
            {failed && r.reason && (
              <>
                <dt className="text-muted-foreground">{t('reason')}</dt>
                <dd>{r.reason}</dd>
              </>
            )}
          </dl>
          {failed && (r.current || r.method === 'installer') && (
            <p className="text-13 text-muted-foreground">
              {/* 那次更新结束时在跑的版本（脚本从容器读的），不是现在跑的版本；
                  读不到就不说，免得写错。 */}
              {[
                r.current && t('stillOn', { version: r.current }),
                r.method === 'installer' && t('noAutoRollback'),
              ].filter(Boolean).join(' · ')}
            </p>
          )}
          {/* 「升级前请注意」只在最新一条没升上去、还停在原版本时有用：再升级时还要照做。 */}
          <ReleaseNotes entries={r.notes} before={defaultOpen && !!r.current && r.current === r.from && r.from !== r.to} />
        </div>
      </CollapsibleContent>
    </Collapsible>
  )
}
