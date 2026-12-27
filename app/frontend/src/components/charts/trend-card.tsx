// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Area, AreaChart, XAxis, YAxis } from 'recharts'

import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { ChartContainer, ChartTooltip, type ChartConfig } from '@/components/ui/chart'
import { IconTile } from '@/components/shared/icon-tile'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { translate, uiLocale } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

/*
 * 一段时间的走势：卡头是标题和（可选的）时间范围切换，卡身是一排统计数字和一张
 * 面积图。时间范围切换就是这张图的筛选，所以放在图的正上方。
 * 统计数字只说这一个窗口，不和上一个窗口比，所以没有涨跌；`note` 放单位或补充。
 */
export type TrendStat = {
  id: string
  label: string
  value: string
  note?: string
  tone?: 'default' | 'destructive'
  icon: ReactNode
}

export type TrendPoint = { period: string; value: number }

/** 图和空状态同高，切换时卡片不跳。图要有明确高度，否则 recharts 量到 0。 */
const PLOT_HEIGHT = 'h-[220px]'
/** 带时间范围切换时，标题和切换同一行，放不下就换行；下边距补 2px，和卡头分隔线对齐。 */
const HEADER_WITH_TABS = 'gap-3 flex-row flex-wrap items-center justify-between pb-[calc(var(--frame-panel-header-py)+2px)]'
const FADE = [['0%', 0.3], ['100%', 0.05]] as const
const GROW_MS = 850
const FILL_ID = 'trendCardFill'

export function TrendCard({
  title,
  tabs = [],
  activeTab,
  onTabChange,
  stats = [],
  points,
  valueLabel,
  empty,
  className,
}: {
  title: string
  tabs?: { value: string; label: string }[]
  activeTab?: string
  onTabChange?: (value: string) => void
  /** 数字已经在页面别处出现过时就不给。 */
  stats?: TrendStat[]
  points: TrendPoint[]
  /** 浮层里跟在数字后面的单位。 */
  valueLabel: string
  /** 窗口里没有数据时代替图显示。 */
  empty?: ReactNode
  className?: string
}) {
  const withTabs = tabs.length > 0
  return (
    // min-w-0：否则手机上卡片会被时间范围标签撑宽，超出部分被父级裁掉。
    <Frame dense className={cn('w-full min-w-0', className)}>
      <FrameHeader className={withTabs ? HEADER_WITH_TABS : 'gap-0.5'}>
        <FrameTitle className="text-balance">{title}</FrameTitle>
        {withTabs && (
          <Tabs className="shrink-0 pt-0.5" value={activeTab} onValueChange={(v) => onTabChange?.(String(v))}>
            <TabsList>
              {tabs.map(({ value, label }) => (
                <TabsTrigger className="px-3.5" key={value} value={value}>{label}</TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        )}
      </FrameHeader>

      <FramePanel className="flex flex-1 flex-col gap-2.5">
        {stats.length > 0 && (
          <dl className="flex flex-wrap items-center gap-x-10 gap-y-4">
            {stats.map((s) => <StatItem key={s.id} stat={s} />)}
          </dl>
        )}
        {points.length > 0 ? (
          <GrowingArea points={points} valueLabel={valueLabel} />
        ) : (
          <div className={cn('flex items-center justify-center text-sm text-muted-foreground', PLOT_HEIGHT)}>
            {empty ?? translate(componentsCopy, 'chartEmpty')}
          </div>
        )}
      </FramePanel>
    </Frame>
  )
}

function StatItem({ stat }: { stat: TrendStat }) {
  const alarm = stat.tone === 'destructive'
  return (
    <div className="flex items-center gap-3">
      <IconTile size="lg" className="bg-muted [&_svg]:size-5 [&_svg]:text-accent-foreground">
        {stat.icon}
      </IconTile>
      <div className="space-y-px">
        <dt className="text-muted-foreground text-sm">{stat.label}</dt>
        <dd className="flex gap-2 items-center">
          <span className={cn('tabular-nums text-base font-semibold', alarm && 'text-destructive')}>{stat.value}</span>
          {stat.note && <span className="text-muted-foreground text-sm">{stat.note}</span>}
        </dd>
      </div>
    </div>
  )
}

function HoverCard({
  active, payload, label, unit,
}: { active?: boolean; payload?: { value: number }[]; label?: string; unit: string }) {
  const first = payload?.[0]
  if (!active || !first) return null
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-popover-foreground shadow-md">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-sm font-medium tabular-nums">
        {first.value.toLocaleString(uiLocale())} {unit}
      </div>
    </div>
  )
}

const flatten = (points: TrendPoint[]) => points.map((p) => ({ ...p, value: 0 }))

/** 先画一条贴底的平线，下一帧换成真数据，线从横轴长上来。 */
function GrowingArea({ points, valueLabel }: { points: TrendPoint[]; valueLabel: string }) {
  // 记下「已经长出来」的是哪一份数据；换了新数据就先画平线。
  const [grown, setGrown] = useState<TrendPoint[] | null>(null)
  const shown = useMemo(() => (grown === points ? points : flatten(points)), [grown, points])

  useEffect(() => {
    const raf = window.requestAnimationFrame(() => setGrown(points))
    return () => window.cancelAnimationFrame(raf)
  }, [points])

  const config: ChartConfig = { value: { label: valueLabel, color: 'var(--color-primary)' } }

  return (
    <ChartContainer config={config} className={cn(PLOT_HEIGHT, 'w-full')}>
      <AreaChart data={shown} margin={{ top: 5, right: 5, bottom: 5, left: 5 }}>
        <defs>
          {/* 自上而下由 30% 淡到 5% 的主色。 */}
          <linearGradient id={FILL_ID} gradientTransform="rotate(90)">
            {FADE.map(([at, alpha]) => <stop key={at} offset={at} stopColor="var(--color-value)" stopOpacity={alpha} />)}
          </linearGradient>
        </defs>
        <YAxis hide />
        <XAxis
          dataKey="period"
          tickLine={false}
          axisLine={false}
          tickMargin={8}
          minTickGap={24}
          tick={{ fill: 'var(--color-muted-foreground)', fontSize: 12 }}
        />
        <ChartTooltip content={<HoverCard unit={valueLabel} />} />
        <Area
          dataKey="value"
          type="monotone"
          fill={`url(#${FILL_ID})`}
          stroke="var(--color-value)"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 5, strokeWidth: 2, fill: 'var(--color-value)', stroke: 'var(--color-background)' }}
          isAnimationActive
          animationBegin={0}
          animationDuration={GROW_MS}
          animationEasing="ease-out"
        />
      </AreaChart>
    </ChartContainer>
  )
}
