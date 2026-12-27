// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { TradeDownIcon, TradeUpIcon } from '@hugeicons/core-free-icons'

import { Badge, type BadgeProps } from '@/components/reui/badge'
import { Frame, FramePanel } from '@/components/reui/frame'
import { IconTile } from '@/components/shared/icon-tile'
import { cn } from '@/lib/utils'

/*
 * 安全态势、平台体检两页顶上那一排指标：每格一张卡，左上图标砖 + 名称 + 一句说明，
 * 右上可选一枚状态徽标，左下大数字，右下可选一排小竖条（按时间的计数）。
 * 列数默认 1 → 2 → 4，三格的页面自己传 className 改成三列。
 */

export type MetricTone = 'success' | 'info' | 'warning' | 'destructive'

export interface MetricCardData {
  id: string
  title: string
  detail: string
  value: string
  icon: ReactNode
  /** 右上角徽标；不给就不画。 */
  badge?: { label: string; tone: MetricTone; trend?: 'up' | 'down' }
  /** 按时间排列的计数，画成右下角那排竖条。 */
  sparkline?: number[]
  /** 竖条的颜色，默认 info。 */
  tone?: MetricTone
}

const badgeVariant = (tone: MetricTone): BadgeProps['variant'] => `${tone}-light`

const BAR_COLOR: Record<MetricTone, string> = {
  info: 'bg-info/30',
  success: 'bg-success/30',
  warning: 'bg-warning/30',
  destructive: 'bg-destructive/30',
}

/** 竖条最矮也有这么高（百分比），零值不至于看不见。 */
const BAR_FLOOR = 16

export function MetricGrid({ cards, className }: { cards: MetricCardData[]; className?: string }) {
  return (
    <div className={cn('grid gap-2 sm:grid-cols-2 @5xl:grid-cols-4 xl:gap-3', className)}>
      {cards.map((card) => (
        <Frame key={card.id}>
          <MetricCard card={card} />
        </Frame>
      ))}
    </div>
  )
}

function MetricCard({ card }: { card: MetricCardData }) {
  return (
    <FramePanel className="flex min-h-28 flex-col justify-between gap-3">
      <header className="flex justify-between items-start gap-2">
        <div className="flex gap-3 items-start min-w-0">
          <IconTile className="bg-muted [&_svg]:text-accent-foreground">{card.icon}</IconTile>
          <hgroup className="pt-0.5 min-w-0">
            <p className="truncate text-sm font-medium">{card.title}</p>
            <p className="truncate text-xs text-muted-foreground">{card.detail}</p>
          </hgroup>
        </div>
        {card.badge ? <StateBadge {...card.badge} /> : null}
      </header>

      <div className="grid grid-cols-[1fr_auto] items-end gap-2">
        <p className="min-w-0 tabular-nums text-xl tracking-tight font-semibold">{card.value}</p>
        <Bars values={card.sparkline} color={BAR_COLOR[card.tone ?? 'info']} />
      </div>
    </FramePanel>
  )
}

const TREND_ICON = { up: TradeUpIcon, down: TradeDownIcon } as const

function StateBadge({ label, tone, trend }: NonNullable<MetricCardData['badge']>) {
  const arrow = trend && <HugeiconsIcon aria-hidden="true" className="size-3" icon={TREND_ICON[trend]} strokeWidth={2} />
  return (
    <Badge variant={badgeVariant(tone)}>
      {arrow}
      {label}
    </Badge>
  )
}

function Bars({ values = [], color }: { values?: number[]; color: string }) {
  const peak = Math.max(0, ...values)
  // 全零的序列画出来是一排一样高的短条，像是有数据，所以干脆不画。
  if (peak <= 0) return null
  return (
    <div className="flex h-10 items-end gap-0.5" aria-hidden="true">
      {values.map((v, i) => (
        <span
          key={i}
          className={cn('w-1 rounded-full', color)}
          style={{ height: `${Math.max((v / peak) * 100, BAR_FLOOR)}%` }}
        />
      ))}
    </div>
  )
}
