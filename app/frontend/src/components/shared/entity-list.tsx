// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { HintTip } from '@/components/hint-tip'
import {
  Frame,
  FrameDescription,
  FrameFooter,
  FrameHeader,
  FramePanel,
  FrameTitle,
} from '@/components/reui/frame'
import { Separator } from '@/components/ui/separator'
import { cn } from '@/lib/utils'

/*
 * 一张卡装一列条目：可选卡头、条目、可选卡脚，条目之间用虚线隔开。
 * 行里的东西全是插槽：安全态势页的排行用标题 + 计数 + 「查看」按钮，
 * 别处也可以在行下面再挂一块内容。
 */
export type EntityRow = {
  id: string
  /** 行首的图标或图标砖。 */
  icon?: ReactNode
  title: ReactNode
  /** 标题下面那行小字：计数、时间之类。 */
  meta?: ReactNode
  /** 行尾：按钮、徽标。 */
  action?: ReactNode
  /** 整行之下的一块内容。 */
  body?: ReactNode
}

export function EntityList({
  title,
  description,
  hint,
  rows,
  footer,
  className,
}: {
  title?: ReactNode
  description?: ReactNode
  /** 标题旁的小问号。 */
  hint?: string
  rows: EntityRow[]
  footer?: ReactNode
  className?: string
}) {
  const hasHeader = Boolean(title || description || hint)
  const foot = footer && <FrameFooter>{footer}</FrameFooter>
  return (
    <Frame dense className={cn('@container w-full', className)}>
      {hasHeader ? (
        <FrameHeader className="gap-0.5">
          {title ? (
            <FrameTitle className="flex items-center gap-1.5 text-balance">
              {title}
              {hint && <HintTip text={hint} />}
            </FrameTitle>
          ) : null}
          {description ? <FrameDescription className="text-xs text-pretty">{description}</FrameDescription> : null}
        </FrameHeader>
      ) : null}

      <FramePanel className="flex flex-1 flex-col gap-2.5">
        <ul className="flex flex-col">
          {rows.map((row, i) => (
            <Row key={row.id} row={row} divider={i + 1 < rows.length} />
          ))}
        </ul>
      </FramePanel>

      {foot}
    </Frame>
  )
}

function Row({ row, divider }: { row: EntityRow; divider: boolean }) {
  return (
    <li>
      <div className="flex items-start gap-2.5">
        {row.icon}
        <div className="min-w-0 flex-1 space-y-1">
          <div className="text-sm font-medium text-foreground">{row.title}</div>
          {row.meta ? <div className="text-xs text-muted-foreground">{row.meta}</div> : null}
        </div>
        {row.action}
      </div>
      {row.body ? <div className="mt-3">{row.body}</div> : null}
      {divider ? <Separator className="my-3.5 w-auto border-t border-dashed bg-transparent" /> : null}
    </li>
  )
}
