// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useState } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  Activity02Icon, AiBrain01Icon, AlertCircleIcon, Loading03Icon,
} from '@hugeicons/core-free-icons'

import { api } from '@/lib/api'
import { Badge } from '@/components/reui/badge'
import { FrameTitle } from '@/components/reui/frame'
import { KpiCard } from '@/components/shared/stat-cards'
import { Separator } from '@/components/ui/separator'
import { HintTip } from '@/components/hint-tip'
import { useT, uiLocale } from '@/lib/i18n'
import { commonCopy } from '@/locales/common'
import { useIsAdmin } from '@/components/gated-button'
import { aiSettingsCopy } from '@/locales/aiSettings'
import { toMs } from '@/lib/history'

/*
 * AI 运维概览：模型设置页顶上的三张指标卡（可用性 / 24 小时调用量 / 累计失败）。
 * 数据来自本产品自己的两个接口：
 *   `/api/llm/providers`  每个 provider 的 total_calls / total_failures /
 *                         consec_failures / last_ok_at / last_fail_at / last_error
 *   `/api/audit`          过去 24 小时的调用直方图、失败数、p50/p95 耗时
 *
 * 审计事件里没有 token 用量 —— 流式响应的 `usage` 拿到了但没落审计索引，所以页面上
 * 画的是「调用活动」（总调用 / 失败）。要画 token，得先给 `backend/audit.py` 的事件
 * 加 usage 字段，而且只对加完之后的数据生效。
 *
 * 故障转移链路画的是**当前这条链路的状态**（按路由顺序：主 → 备 → 备），不是历史：
 * 本产品没有记录「A 挂了转到 B」的事件，只有每个 provider 身上的累计计数和最后一次
 * 错误。它回答「现在轮到谁、上一个为什么不行」，但不假装有历史。
 */

export type Provider = {
  id: string
  model: string
  enabled: boolean
  tags?: string[]
  consec_failures?: number
  total_calls?: number
  total_failures?: number
  last_ok_at?: number | string | null
  last_fail_at?: number | string | null
  last_error?: string | null
  locked?: boolean
}

export type AuditSummary = {
  over_time: Array<{ ts: string; count: number; failed: number }>
  duration_p50_ms: number | null
  duration_p95_ms: number | null
}

/** 过去 24 小时。和调用审计页的默认窗口一致。 */
function since24h(): string {
  return new Date(Date.now() - 24 * 3600_000).toISOString()
}

/**
 * 这一页三块（指标卡、故障转移链、调用活动）共用同一份数据；hook 拉一次，
 * 页面分发，免得三块各发一遍 /api/llm/providers。
 */
export function useAiOpsData() {
  // 调用量那一路来自 GET /api/audit/events，那条要管理员。非管理员拿到的是 403，
  // 而 403 被折进 `auditOff` 就成了「审计没开」——一句不真的话：审计开着，是这个
  // 账号读不到。所以这里根本不发那个请求，卡片直接说「仅管理员可见」。
  const isAdmin = useIsAdmin()
  const [providers, setProviders] = useState<Provider[] | null>(null)
  const [summary, setSummary] = useState<AuditSummary | null>(null)
  const [auditOff, setAuditOff] = useState(false)
  // 改一下就重拉一遍（ProvidersCard 存完调 refresh）。
  const [nonce, setNonce] = useState(0)
  const refresh = useCallback(() => setNonce((n) => n + 1), [])

  useEffect(() => {
    let alive = true
    void api.llmProviders()
      // locked = 已保存但没授权故障切换、不参与调用，不算进可用性和切换链。
      .then((r) => { if (alive) setProviders((r.providers as Provider[]).filter((p) => !p.locked)) })
      .catch(() => { if (alive) setProviders([]) })
    // 审计可能整个是关的（系统设置里的开关）。取不到就不画调用那一路，
    // 而不是画成 0 —— 「没记」和「没有调用」是两个答案。
    if (isAdmin) {
      void api.auditEvents({ from_ts: since24h(), size: 1, kind: 'llm' })
        .then((r) => {
          if (!alive) return
          if (r.audit_enabled === false) setAuditOff(true)
          if (r.summary) setSummary(r.summary as AuditSummary)
        })
        .catch(() => { if (alive) setAuditOff(true) })
    }
    return () => { alive = false }
  }, [isAdmin, nonce])

  return { isAdmin, providers, summary, auditOff, refresh }
}

type BadgeTone = 'secondary' | 'success-light' | 'warning-light' | 'destructive-light'

/** 一张概览卡要说的东西；怎么画交给 OverviewCard。 */
type OverviewItem = {
  key: string
  title: string
  icon: typeof Activity02Icon
  value: string
  /** 数字后面那段淡色的尾巴：「%」「 / 291」。 */
  tail?: string
  badge: [label: string, tone: BadgeTone]
  /** 只放数据或要用户去做的事；统计口径这类隐含行为进 `hint`。 */
  note?: string
  hint?: string
  /** 分隔线下最后一行：「名称: 值」。 */
  fact: [label: string, value: string]
}

export function AiOpsOverview({ data }: { data: ReturnType<typeof useAiOpsData> }) {
  const t = useT(aiSettingsCopy)
  const c = useT(commonCopy)
  const { isAdmin, providers, summary, auditOff } = data

  if (!providers) {
    return (
      <div className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
        <HugeiconsIcon icon={Loading03Icon} strokeWidth={2} className="size-4 animate-spin" />
        {t('ovLoading')}
      </div>
    )
  }

  const num = (n: number) => n.toLocaleString(uiLocale())
  const sum = <T,>(rows: T[], pick: (row: T) => number) => rows.reduce((n, row) => n + pick(row), 0)

  const enabled = providers.filter((p) => p.enabled)
  const calls = sum(enabled, (p) => p.total_calls ?? 0)
  const fails = sum(enabled, (p) => p.total_failures ?? 0)
  const failingCount = enabled.filter((p) => (p.consec_failures ?? 0) >= 1).length
  // 一次都没调用过时不写「100%」—— 那是「还没试过」，不是「全都成功」。
  const okRate = calls > 0 ? ((calls - fails) / calls) * 100 : null

  const buckets = summary?.over_time ?? []
  const windowCalls = sum(buckets, (b) => b.count)
  const windowFailed = sum(buckets, (b) => b.failed)
  const callsHidden = auditOff || !isAdmin
  const p95 = summary?.duration_p95_ms

  function availabilityBadge(): OverviewItem['badge'] {
    if (okRate == null) return [t('ovNoCallsYet'), 'secondary']
    if (failingCount > 0) return [t('ovFailingN', { n: failingCount }), 'destructive-light']
    return [t('ovAllOk'), 'success-light']
  }

  function callsBadge(): OverviewItem['badge'] {
    if (!isAdmin) return [c('adminOnlyShort'), 'secondary']
    if (auditOff) return [t('ovAuditOff'), 'secondary']
    if (windowFailed > 0) return [t('ovFailedN', { n: windowFailed }), 'warning-light']
    return [t('ovNoFailures'), 'success-light']
  }

  const items: OverviewItem[] = [
    {
      key: 'availability',
      title: t('ovAvailability'),
      icon: AiBrain01Icon,
      value: okRate == null ? '—' : okRate.toFixed(2),
      tail: okRate == null ? undefined : '%',
      badge: availabilityBadge(),
      note: t('ovEnabledOf', { enabled: enabled.length, total: providers.length }),
      // provider 计数器随网关重启清零，旁边「调用量」读审计索引、跨重启；
      // 两张卡口径不同，写进问号，免得看着像打架。
      hint: t('ovResetHint'),
      fact: [t('ovFailoverChain'), enabled.length > 0 ? t('ovChainLevels', { n: enabled.length }) : t('ovNoChain')],
    },
    {
      key: 'calls',
      title: t('ovCalls24h'),
      icon: Activity02Icon,
      value: callsHidden ? '—' : num(windowCalls),
      badge: callsBadge(),
      note: !isAdmin ? c('adminOnlyView') : auditOff ? t('ovAuditOffDesc') : undefined,
      hint: t('ovFromAudit'),
      // 没记到耗时不写 0：「没记」和「0 毫秒」是两个答案。
      fact: [t('ovP95'), p95 == null ? '—' : `${Math.round(p95)} ms`],
    },
    {
      key: 'failures',
      title: t('ovTotalFailures'),
      icon: AlertCircleIcon,
      value: num(fails),
      tail: calls > 0 ? ` / ${num(calls)}` : undefined,
      badge: failingCount > 0
        ? [t('ovHasConsecutive'), 'destructive-light']
        : [t('ovNoConsecutive'), 'success-light'],
      hint: t('ovTotalDesc'),
      fact: [t('ovLastFailure'), latestFailure(providers) ?? t('ovNoRecord')],
    },
  ]

  return (
    <div className="flex w-full flex-col gap-5">
      {/* 卡之间 gap-6，比区块之间的 gap-5 大一档。列数跟页根那层 @container 走。 */}
      <div className="grid auto-rows-fr items-stretch gap-6 @4xl:grid-cols-3">
        {items.map((item) => <OverviewCard key={item.key} item={item} />)}
      </div>
      {/* 故障转移链和调用活动在 AiSettingsPage 里紧跟这一排，读的是同一份 useAiOpsData。 */}
    </div>
  )
}

function OverviewCard({ item }: { item: OverviewItem }) {
  const [badgeLabel, badgeTone] = item.badge
  const [factLabel, factValue] = item.fact
  return (
    <KpiCard
      heading={
        <div className="flex min-w-0 items-center gap-1.5">
          <FrameTitle className="text-balance">{item.title}</FrameTitle>
          {item.hint && <HintTip text={item.hint} />}
        </div>
      }
      icon={<HugeiconsIcon icon={item.icon} strokeWidth={2} aria-hidden="true" />}
    >
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="text-2xl font-medium tracking-tight tabular-nums text-foreground">
          {item.value}
          <span className="font-medium text-muted-foreground/40">{item.tail ?? ''}</span>
        </span>
        <Badge variant={badgeTone}>{badgeLabel}</Badge>
      </div>
      <Separator />
      <div className="space-y-1 text-xs text-muted-foreground">
        {item.note && <div>{item.note}</div>}
        <div>
          {factLabel}: <span className="font-medium text-foreground">{factValue}</span>
        </div>
      </div>
    </KpiCard>
  )
}

function latestFailure(providers: Provider[]): string | null {
  const stamps = providers
    .map((p) => toMs(p.last_fail_at))
    .filter((v): v is number => v != null)
    .sort((a, b) => a - b)
  if (stamps.length === 0) return null
  // 固定 MM-DD HH:mm，不走 toLocaleString —— 那个跟着浏览器语言走，
  // 同一台机器上会时而 "9/5/2026, 7:55:00 PM" 时而 "2026/9/5 19:55"。
  const d = new Date(stamps[stamps.length - 1])
  const p2 = (n: number) => String(n).padStart(2, '0')
  return `${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`
}

