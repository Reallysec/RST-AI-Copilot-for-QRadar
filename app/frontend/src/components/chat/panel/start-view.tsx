// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import {
  ArrowDown01Icon, Cancel01Icon, CornerDownLeftIcon, Delete02Icon, Loading03Icon,
  MessageSquareIcon, PinIcon, SparklesIcon,
} from '@hugeicons/core-free-icons'

import { Badge } from '@/components/reui/badge'
import { Frame, FrameHeader, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Button } from '@/components/ui/button'
import { Item } from '@/components/ui/item'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'
import { componentsCopy } from '@/locales/components'
import type { StarterGroup, StarterQuestion, ThreadSummary } from './types'

/** 首页只给几条最近的会话，完整历史在顶栏的切换器里。 */
const RECENT_LIMIT = 4

const ROW = 'w-full flex items-center gap-3 py-2.5 px-3 text-sm text-start hover:bg-accent/50'

/*
 * 还没提问时的首页，自上而下：今天要处理的（overview）→ 标题 → 提问框 → 示例问题 →
 * 最近的会话。打开产品先看到的是待处理的事，不是产品的自我介绍。
 */
export function StartView({
  overview, heading, subheading, askBox, groups, threads, onAsk, onDraft, onOpenThread, onDeleteThread,
}: {
  overview?: ReactNode
  heading: string
  subheading: string
  askBox: ReactNode
  groups: StarterGroup[]
  threads: ThreadSummary[]
  onAsk: (question: string) => void
  /** 把一句话放进提问框，等人接着写。 */
  onDraft: (text: string) => void
  onOpenThread: (id: string) => void
  onDeleteThread?: (id: string) => void
}) {
  // 置顶的排前面，再截短。
  const recent = [...threads.filter((x) => x.pinned), ...threads.filter((x) => !x.pinned)].slice(0, RECENT_LIMIT)
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-col justify-center w-full max-w-2xl min-h-full mx-auto py-6 px-4 sm:px-6">
        {overview && <div className="mb-5">{overview}</div>}
        <div className="text-center flex flex-col gap-1.5 items-center">
          <h2 className="text-balance text-2xl tracking-tight font-semibold">{heading}</h2>
          <p className="text-sm text-muted-foreground">{subheading}</p>
        </div>
        <div className="mt-5">{askBox}</div>
        <Starters groups={groups} onAsk={onAsk} onDraft={onDraft} />
        {recent.length > 0 && <RecentThreads threads={recent} onOpen={onOpenThread} onDelete={onDeleteThread} />}
      </div>
    </div>
  )
}

/** 每个示例问题各自的「AI 再想几个角度」结果；放在这一层，收起卡片或换栏都不丢。 */
interface AngleState {
  added: Record<string, string[]>
  problem: Record<string, string>
  /** 正在请求的那张卡；同一时间只许一个请求。 */
  busy: string | null
}

function Starters({ groups, onAsk, onDraft }: {
  groups: StarterGroup[]
  onAsk: (question: string) => void
  onDraft: (text: string) => void
}) {
  const t = useT(componentsCopy)
  const [groupId, setGroupId] = useState<string>()
  const [openText, setOpenText] = useState<string | null>(null)
  const [angles, setAngles] = useState<AngleState>({ added: {}, problem: {}, busy: null })
  // state 要等下一次渲染才更新，连点两下会都看到「空闲」。
  const inFlight = useRef(false)

  const group = groups.find((g) => g.id === groupId) ?? groups[0]
  if (!group) return null
  const single = groups.length === 1
  const open = group.questions.find((q) => q.text === openText && q.angles)

  async function suggestMore(q: StarterQuestion) {
    if (!q.suggest || inFlight.current) return
    inFlight.current = true
    const key = q.text
    setAngles((s) => ({ ...s, busy: key, problem: { ...s.problem, [key]: '' } }))
    const existing = [...(q.angles ?? []).map((a) => a.label), ...(angles.added[key] ?? [])]
    let count = 0
    let problem = ''
    try {
      await q.suggest(existing, (text) => {
        count += 1
        setAngles((s) => ({ ...s, added: { ...s.added, [key]: [...(s.added[key] ?? []), text] } }))
      })
      if (count === 0) problem = t('starterMoreAnglesNone')
    } catch (e) {
      problem = e instanceof Error ? e.message : String(e)
    } finally {
      inFlight.current = false
      setAngles((s) => ({ ...s, busy: null, problem: { ...s.problem, [key]: problem } }))
    }
  }

  return (
    <>
      {/* 只有一栏时不画分段按钮（孤零零一个胶囊很怪），栏名当一句居中的小标题。 */}
      {single && <p className="text-xs text-muted-foreground text-center mt-6">{group.label}</p>}
      <div className={cn('mt-5 flex flex-wrap gap-2', single && 'hidden')}>
        {groups.map((g) => {
          const on = g.id === group.id
          return (
            <Button
              key={g.id}
              variant="outline"
              size="sm"
              aria-pressed={on}
              onClick={() => {
                setGroupId(g.id)
                setOpenText(null)
              }}
              className={cn(
                '[&_svg]:size-3.5 transition-colors rounded-full font-normal',
                on
                  ? 'text-foreground font-medium bg-foreground/8 border-foreground/20'
                  : 'hover:text-foreground hover:bg-foreground/5 text-muted-foreground',
              )}
            >
              {g.icon}
              {g.label}
            </Button>
          )
        })}
      </div>

      {/* 卡片区比上面那一列宽：lg 起两边各伸出 8rem，三列两行不挤。 */}
      <div className={cn('lg:-mx-32 grid sm:grid-cols-3 gap-3', single ? 'mt-3' : 'mt-5')}>
        {group.questions.map((q) => (
          <StarterCard
            key={q.text}
            question={q}
            expanded={q === open}
            onClick={() => {
              if (!q.angles) onAsk(q.text)
              else setOpenText((cur) => (cur === q.text ? null : q.text))
            }}
          />
        ))}
      </div>

      {open && (
        <Frame dense spacing="sm" className="w-full lg:w-auto lg:-mx-32 mt-3">
          <FrameHeader className="py-2 gap-3 flex-row justify-between items-center">
            <FrameTitle className="text-sm">{t('starterOptionsTitle', { question: open.label })}</FrameTitle>
            <Button onClick={() => setOpenText(null)} aria-label={t('starterOptionsClose')} size="icon-sm" variant="ghost">
              <HugeiconsIcon aria-hidden="true" className="size-3.5" icon={Cancel01Icon} strokeWidth={2} />
            </Button>
          </FrameHeader>
          <FramePanel className="p-0">
            <ul className="divide-y divide-border">
              {open.angles?.map((a) => (
                <li key={a.text}>
                  <AngleButton onClick={() => onAsk(a.text)} trailing={a.scope && (
                    <span className="sm:inline hidden font-mono text-11 text-muted-foreground shrink-0">{a.scope}</span>
                  )}>
                    {a.label}
                  </AngleButton>
                </li>
              ))}
              {(angles.added[open.text] ?? []).map((text) => (
                <li key={text}>
                  {/* AI 给的只是一个角度，单独发出去缺主语，要接在原问题后面。 */}
                  <AngleButton
                    onClick={() => onAsk(open.label + t('starterAngleJoin') + text)}
                    trailing={<Badge variant="info-light" size="xs">AI</Badge>}
                  >
                    {text}
                  </AngleButton>
                </li>
              ))}
              {open.suggest && (
                <li>
                  <MoreAngles
                    busy={angles.busy === open.text}
                    locked={angles.busy !== null}
                    problem={angles.problem[open.text]}
                    onClick={() => void suggestMore(open)}
                  />
                </li>
              )}
              <li>
                <button
                  type="button"
                  className={cn(ROW, 'text-muted-foreground hover:text-foreground')}
                  onClick={() => {
                    onDraft(open.label)
                    setOpenText(null)
                  }}
                >
                  <span className="min-w-0 flex-1">{t('starterOptionsCustom')}</span>
                </button>
              </li>
            </ul>
          </FramePanel>
        </Frame>
      )}
    </>
  )
}

/** 大字是会怎么问，小字说它实际去查什么。带选项的卡点了是展开，所以角标不用回车。 */
function StarterCard({ question: q, expanded, onClick }: {
  question: StarterQuestion
  expanded: boolean
  onClick: () => void
}) {
  return (
    <Item
      onClick={onClick}
      aria-expanded={q.angles ? expanded : undefined}
      render={<button type="button" />}
      variant="outline"
      className={cn(
        'group/prompt p-3 h-full text-start items-start hover:bg-accent/50',
        expanded && 'bg-accent/50 border-foreground/30',
      )}
    >
      <span className="flex flex-col flex-1 gap-1 min-w-0">
        <span className="font-medium text-foreground text-sm/5">{q.label}</span>
        {q.hint && <span className="text-muted-foreground text-xs/4">{q.hint}</span>}
      </span>
      <HugeiconsIcon
        icon={q.angles ? ArrowDown01Icon : CornerDownLeftIcon}
        strokeWidth={2}
        aria-hidden="true"
        className={cn(
          'shrink-0 size-4 mt-0.5 opacity-40 group-hover/prompt:opacity-100 transition-all',
          expanded && 'opacity-100 rotate-180',
        )}
      />
    </Item>
  )
}

function AngleButton({ onClick, trailing, children }: { onClick: () => void; trailing?: ReactNode; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className={cn(ROW, 'group/opt')}>
      <span className="flex-1 min-w-0 text-foreground">{children}</span>
      {trailing}
      <HugeiconsIcon
        icon={CornerDownLeftIcon}
        strokeWidth={2}
        aria-hidden="true"
        className="shrink-0 size-4 opacity-40 group-hover/opt:opacity-100 transition-opacity"
      />
    </button>
  )
}

/** busy：这张卡在生成，转圈；locked：任何一张卡在生成，按钮都按不动（同一时间只许一个请求）。 */
function MoreAngles({ busy, locked, problem, onClick }: {
  busy: boolean
  locked: boolean
  problem?: string
  onClick: () => void
}) {
  const t = useT(componentsCopy)
  return (
    <button
      type="button"
      disabled={locked}
      onClick={onClick}
      className={cn(ROW, 'gap-2 text-muted-foreground hover:text-foreground disabled:opacity-60 disabled:cursor-not-allowed')}
    >
      <HugeiconsIcon
        icon={busy ? Loading03Icon : SparklesIcon}
        strokeWidth={2}
        aria-hidden="true"
        className={cn('size-3.5 shrink-0', busy && 'animate-spin')}
      />
      <span className="min-w-0 flex-1">{busy ? t('starterMoreAnglesBusy') : t('starterMoreAngles')}</span>
      {problem && <span className="text-xs text-destructive">{problem}</span>}
    </button>
  )
}

/** 回到已有会话的捷径。所有宽度都是一列，时间对成一栏。 */
function RecentThreads({ threads, onOpen, onDelete }: {
  threads: ThreadSummary[]
  onOpen: (id: string) => void
  onDelete?: (id: string) => void
}) {
  const t = useT(componentsCopy)
  const c = useT(commonCopy)
  return (
    <div className="flex flex-col gap-1.5 mt-6 -mx-2">
      <h3 className="font-medium text-xs text-muted-foreground px-2">{t('recentThreads')}</h3>
      <div className="flex flex-col">
        {threads.map((thread) => (
          // 按钮不能套按钮：行是 div，打开和删除各是一个按钮。删除悬停或聚焦时才出现。
          <div key={thread.id} className="flex gap-1 items-center group/thread">
            <Button
              variant="ghost"
              onClick={() => onOpen(thread.id)}
              className="[&_svg]:text-muted-foreground [&_svg]:size-3.5 font-normal flex-1 min-w-0 h-8 px-2 gap-2.5 justify-start"
            >
              <HugeiconsIcon icon={thread.pinned ? PinIcon : MessageSquareIcon} strokeWidth={2} aria-hidden="true" />
              <span className="text-start truncate flex-1 min-w-0">{thread.title}</span>
              {thread.tag && (
                <Badge variant="outline" size="sm" className="text-muted-foreground font-normal font-mono min-w-0 max-w-32">
                  <span className="min-w-0 truncate">{thread.tag}</span>
                </Badge>
              )}
              <span className="tabular-nums text-muted-foreground text-xs text-end shrink-0 w-14">{thread.updatedLabel}</span>
            </Button>
            {onDelete && (
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={t('deleteThreadAria', { title: thread.title })}
                title={c('delete')}
                onClick={() => onDelete(thread.id)}
                className="opacity-0 group-hover/thread:opacity-100 group-focus-within/thread:opacity-100 focus-visible:opacity-100 transition-opacity text-muted-foreground hover:text-destructive"
              >
                <HugeiconsIcon aria-hidden="true" icon={Delete02Icon} className="size-3.5" strokeWidth={2} />
              </Button>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
