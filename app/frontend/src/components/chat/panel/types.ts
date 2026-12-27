// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

/** 会话切换器和「最近的会话」里的一行，由 ChatPage 从 /api/conversations 整理出来。 */
export interface ThreadSummary {
  id: string
  title: string
  /** 最近一次提问的相对时间。 */
  updatedLabel: string
  /** 切换器按它分「今天 / 更早」两段。 */
  recency: 'today' | 'earlier'
  /** 置顶的排在最前，也单独有一个标签页。 */
  pinned: boolean
  /** 行尾的小标签：轮数，或者最后一轮失败 / 中断。 */
  tag?: string
}

/** 一种具体问法。label 是卡上显示的，text 是真正发出去的问句。 */
export interface StarterAngle {
  label: string
  text: string
  /** 这一条会查哪类数据，给人看的。 */
  scope?: string
}

/** 空态的示例问题：大字是人会怎么问，小字说它实际去查什么。 */
export interface StarterQuestion {
  label: string
  hint?: string
  /** 没有 angles 时，点卡直接发这一句。 */
  text: string
  /** 有就不直接发：点卡展开这几种问法让人挑，或者自己写。 */
  angles?: StarterAngle[]
  /** 「让 AI 再想几个角度」：新问法逐条回调，整个流结束才 resolve。没有就不显示那一行。 */
  suggest?: (existing: string[], onAngle: (text: string) => void) => Promise<void>
}

export interface StarterGroup {
  id: string
  label: string
  icon?: ReactNode
  questions: StarterQuestion[]
}
