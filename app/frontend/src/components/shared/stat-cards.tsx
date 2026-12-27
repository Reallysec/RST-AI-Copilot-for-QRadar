// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Separator } from '@/components/ui/separator'
import { cn } from '@/lib/utils'

/*
 * 运营报告、批量分诊用的指标卡：每个数字一张独立的卡。卡头是标题和一枚灰色图标，
 * 卡身是数字、一条分隔线、下面一到两行小字说明。
 *
 * 几个量过的数别动：卡与卡之间 gap-6（比区块间的 gap-5 大一档）；卡标题用
 * foreground/70，比正式卡片标题弱一档；卡头的 flex-wrap 是承重的，不然窄屏下
 * 标题会被图标挤成好几行。
 */
export type StatCard = {
  /** 这一格数的是什么，放在分隔线下面第一行。 */
  label: string
  title: string
  value: string
  /** 第二行说明。 */
  hint?: string
  /** 没有天然图标的指标（覆盖率、计数）就别给。 */
  icon?: ReactNode
  /** 需要先看这一格时给图标上色；不画色块。 */
  tone?: 'destructive' | 'warning'
}

const ICON_COLOR = {
  destructive: '[&_svg]:text-destructive',
  warning: '[&_svg]:text-warning',
  none: '[&_svg]:text-muted-foreground',
} as const

/* 卡头：标题和图标同一行、放不下就换行（flex-wrap 承重）；下边距多 2px 补分隔线的不对称。 */
const KPI_HEAD = 'pb-[calc(var(--frame-panel-header-py)+2px)] flex-row flex-wrap justify-between items-center gap-3'

/* 列数跟着格子数走：三格排成 2 + 1 时，落单那格像是少加载了一个。 */
function gridColumns(count: number): string {
  if (count <= 1) return ''
  if (count === 2) return '@2xl:grid-cols-2'
  if (count === 3) return '@md:grid-cols-2 @xl:grid-cols-3'
  return '@2xl:grid-cols-2 @4xl:grid-cols-4'
}

export function StatCards({ cards, className }: { cards: StatCard[]; className?: string }) {
  return (
    // 自己带 @container：这排卡可能被放进比整页窄的一栏里。
    <div
      className={cn(
        '@container grid w-full auto-rows-fr items-stretch gap-6',
        gridColumns(cards.length),
        className,
      )}
    >
      {cards.map((card) => (
        <Stat key={card.title} {...card} />
      ))}
    </div>
  )
}

function Stat({ label, title, value, hint, icon, tone }: StatCard) {
  return (
    <KpiCard
      heading={<FrameTitle className="text-sm font-medium text-foreground/70">{title}</FrameTitle>}
      icon={icon}
      iconClassName={ICON_COLOR[tone ?? 'none']}
    >
      <span className="text-2xl font-medium tracking-tight tabular-nums text-foreground">{value}</span>
      <Separator />
      <div className="space-y-1 text-xs text-muted-foreground">
        <div>{label}</div>
        {hint ? <div>{hint}</div> : null}
      </div>
    </KpiCard>
  )
}

/**
 * 指标卡的外壳：卡头左边是标题（调用方给），右边一枚 16px 图标；卡身竖排、间距
 * 2.5。AI 运维概览的三张卡也用它。卡头下边距多 2px，补上分隔线带来的不对称。
 */
export function KpiCard({
  heading,
  icon,
  iconClassName = ICON_COLOR.none,
  children,
}: {
  heading: ReactNode
  icon?: ReactNode
  iconClassName?: string
  children: ReactNode
}) {
  return (
    <Frame dense className="h-full min-w-0">
      <FrameHeader className={KPI_HEAD}>
        {heading}
        {icon ? <div className={cn('[&_svg]:size-4', iconClassName)}>{icon}</div> : null}
      </FrameHeader>
      <FramePanel className="gap-2.5 flex flex-col flex-1">{children}</FramePanel>
    </Frame>
  )
}
