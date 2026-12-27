// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { Frame, FramePanel } from '@/components/reui/frame'
import { IconTile } from '@/components/shared/icon-tile'
import { cn } from '@/lib/utils'

/*
 * 实时告警页顶上的摘要条：一个外框里并排几格，每格一块彩色图标砖、一行标题
 * （通常就是数字本身）和一句说明。窄时一列，中等两列，宽时四列。
 */
export interface SummaryCardData {
  id: string
  title: ReactNode
  description: ReactNode
  icon: ReactNode
  /** 图标砖的底色类，如 `bg-primary`、`bg-destructive`。 */
  iconBg: string
}

export function SummaryCards(props: { cards: SummaryCardData[]; className?: string }) {
  const { cards, className } = props
  return (
    <Frame className={cn('@container w-full', className)}>
      <div className="@4xl:grid-cols-4 @2xl:grid-cols-2 grid gap-1">
        {cards.map(({ id, title, description, icon, iconBg }) => (
          <FramePanel key={id}>
            <IconTile className={cn('mb-3.5 [&_svg]:size-4.5 [&_svg]:text-white', iconBg)}>{icon}</IconTile>
            <h3 className="font-medium text-sm leading-tight">{title}</h3>
            <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">{description}</p>
          </FramePanel>
        ))}
      </div>
    </Frame>
  )
}
