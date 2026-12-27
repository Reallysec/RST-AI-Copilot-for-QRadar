// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Cell, Pie, PieChart } from 'recharts'

import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { Separator } from '@/components/ui/separator'
import { translate, uiLocale } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

/*
 * 占比环 + 图例：环中间写总数，右边每一类一行，写数量和占比。
 * 时间范围由所在页面统一选，这张卡不带自己的筛选。
 */
export type DonutSlice = {
  key: string
  name: string
  count: number
  /** 自带语义色的类别（如严重度）在这里指定；不给就按顺序取图表色。 */
  color?: string
}

type ColoredSlice = DonutSlice & { fill: string }

/* 写全名，不要拼：Tailwind v4 只输出源码里出现过的主题变量，拼出来的名字没人定义。 */
const CHART_COLORS = [
  'var(--color-chart-1)', 'var(--color-chart-2)', 'var(--color-chart-3)',
  'var(--color-chart-4)', 'var(--color-chart-5)',
]
/** 图的边长和环的内外半径（px）。 */
const RING = { box: 132, inner: 47, outer: 62, margin: { top: 2, right: 2, bottom: 2, left: 2 } }
/** 悬停浮层只写类别名和数量，不要标题行。 */
const sliceTip = <ChartTooltipContent nameKey="name" hideLabel />

/** 宽时环在左、图例在右，窄时上下排。 */
const SPLIT = 'grid gap-6 @sm:items-center @sm:grid-cols-[8.25rem_minmax(0,1fr)]'
/** 环中间写总数的虚线圆盘。 */
const DISC = 'flex size-[5.25rem] flex-col items-center justify-center rounded-full bg-background/90 border border-dashed border-border/70'
/** 图例一行：名称占满，数量和占比靠右。 */
const LEGEND_ROW = 'grid items-center gap-3 py-2 grid-cols-[minmax(0,1fr)_auto_auto]'

const fmt = (n: number) => n.toLocaleString(uiLocale())

function withColors(slices: DonutSlice[]): ColoredSlice[] {
  return slices.map((s, i) => ({ ...s, fill: s.color ?? CHART_COLORS[i % CHART_COLORS.length] }))
}

export function MixDonut({
  title,
  centerLabel,
  slices,
  emptyText = translate(componentsCopy, 'chartEmpty'),
  className,
}: {
  title: string
  /** 环中间、总数上方那行小字。 */
  centerLabel: string
  slices: DonutSlice[]
  emptyText?: string
  className?: string
}) {
  const total = slices.reduce((sum, s) => sum + s.count, 0)
  const colored = withColors(slices)

  return (
    <Frame dense className={cn('@container w-full min-w-0', className)}>
      <FrameHeader>
        <FrameTitle className="text-balance">{title}</FrameTitle>
      </FrameHeader>
      <FramePanel className="flex-1 flex flex-col gap-2.5">
        {total > 0 ? (
          <div className={SPLIT}>
            <Ring title={title} total={total} centerLabel={centerLabel} slices={colored} />
            <Legend slices={colored} total={total} />
          </div>
        ) : (
          <p className="py-10 text-center text-sm text-muted-foreground">{emptyText}</p>
        )}
      </FramePanel>
    </Frame>
  )
}

function Ring({
  title, total, centerLabel, slices,
}: { title: string; total: number; centerLabel: string; slices: ColoredSlice[] }) {
  const config: ChartConfig = {}
  // 只放 label，不放 color：ChartContainer 会按 key 写 --color-<key>，key 是 info、颜色是
  // var(--color-info) 时就成了自己引用自己，整段变黑。环的颜色本来就来自 Cell 的 fill。
  for (const s of slices) config[s.key] = { label: s.name }

  return (
    <div className="relative size-[8.25rem] shrink-0">
      <ChartContainer
        config={config}
        aria-label={translate(componentsCopy, 'donutTotalAria', { title, total })}
        initialDimension={{ width: RING.box, height: RING.box }}
        className="aspect-square size-[8.25rem]"
      >
        <PieChart margin={RING.margin}>
          <ChartTooltip content={sliceTip} cursor={false} />
          {/* 从左上方起笔，顺时针画满一圈。 */}
          <Pie
            data={slices}
            dataKey="count"
            nameKey="name"
            startAngle={130}
            endAngle={-230}
            innerRadius={RING.inner}
            outerRadius={RING.outer}
            cornerRadius={3}
            paddingAngle={1}
            strokeWidth={2}
            stroke="var(--color-background)"
          >
            {slices.map((s) => <Cell key={s.key} fill={s.fill} />)}
          </Pie>
        </PieChart>
      </ChartContainer>
      {/* 中间那块虚线圆盘写总数；不挡鼠标，浮层照常出。 */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 grid place-items-center">
        <div className={DISC}>
          <small className="text-muted-foreground/70 text-xs">{centerLabel}</small>
          <strong className="tabular-nums mt-0.5 font-semibold text-sm">{fmt(total)}</strong>
        </div>
      </div>
    </div>
  )
}

function Legend({ slices, total }: { slices: ColoredSlice[]; total: number }) {
  const last = slices.length - 1
  return (
    <ul className="flex min-w-0 flex-1 flex-col">
      {slices.map((s, i) => (
        <li key={s.key}>
          <div className={LEGEND_ROW}>
            <span className="gap-2.5 flex items-center min-w-0">
              <span
                aria-hidden="true"
                style={{ backgroundColor: s.fill }}
                className="size-3 shrink-0 rounded-full border-2 border-background shadow-sm"
              />
              <span className="truncate text-sm font-medium">{s.name}</span>
            </span>
            <span className="text-sm font-medium tabular-nums">{fmt(s.count)}</span>
            <span className="w-10 text-right text-xs text-muted-foreground/70 tabular-nums">
              {Math.round((s.count / total) * 100)}%
            </span>
          </div>
          {i < last && <Separator className="w-auto" />}
        </li>
      ))}
    </ul>
  )
}
