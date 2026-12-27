// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { CopyIcon, SparklesIcon } from '@hugeicons/core-free-icons'
import { toast } from 'sonner'

import { Badge } from '@/components/reui/badge'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { TooltipProvider } from '@/components/ui/tooltip'
import { copyText } from '@/lib/clipboard'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { commonCopy } from '@/locales/common'
import { componentsCopy } from '@/locales/components'
import { AskBox } from './ask-box'
import { StartView } from './start-view'
import { NewThreadButton, ThreadMenu } from './thread-menu'
import type { StarterGroup, ThreadSummary } from './types'

/** 顶栏浮在对话上面：滚过去的内容在它底下模糊，下沿再淡出一截。 */
const HEADER = cn(
  'sticky z-10 top-(--header-height) h-14 shrink-0 px-3 sm:px-4 flex items-center gap-2',
  'backdrop-blur-md bg-background/70 supports-backdrop-filter:bg-background/60',
  'after:absolute after:top-full after:inset-x-0 after:h-6 after:pointer-events-none after:bg-gradient-to-b after:from-background after:to-transparent',
)

/*
 * 智能查询的外观：顶栏（会话切换 + 新会话）、一问一答、提问框。状态都在 ChatPage，
 * 这里只负责摆放。整页滚动，没有自己的滚动区。还没提问时换成 StartView，
 * 提问框挪到标题下面；问出第一句后才落到底部跟着对话走。
 */
export function ChatPanel({
  turns, renderAnswer, busy, activity, title, viewer, threads, activeThreadId, starters,
  heading, subheading, overview, scope, placeholder, onAsk, onStop, onNew, onOpenThread, onDeleteThread,
}: {
  turns: { id: string; question: string }[]
  /** 一轮的回答卡。卡里的状态归 ChatPage，按 id 取最新的。 */
  renderAnswer: (turnId: string) => ReactNode
  busy: boolean
  /** 正在做的那一步，念给读屏，也写在切换器里当前会话那一行。 */
  activity: string
  title: string
  /** 提问一侧头像上的字。 */
  viewer: string
  threads: ThreadSummary[]
  activeThreadId: string | null
  starters: StarterGroup[]
  heading: string
  subheading: string
  overview?: ReactNode
  scope?: ReactNode
  placeholder: string
  onAsk: (question: string) => void
  onStop: () => void
  onNew: () => void
  onOpenThread: (id: string) => void
  onDeleteThread?: (id: string) => void
}) {
  const t = useT(componentsCopy)
  const [draft, setDraft] = useState<string>()
  const takeDraft = useCallback(() => setDraft(undefined), [])
  // 换会话时提问框重新挂载：没发出去的半句不跟到别的会话里。
  const [boxKey, setBoxKey] = useState(0)
  const leave = () => {
    setDraft(undefined)
    setBoxKey((k) => k + 1)
  }
  const openThread = (id: string) => {
    if (id !== activeThreadId) leave()
    onOpenThread(id)
  }
  const startNew = () => {
    leave()
    onNew()
  }
  useStickToBottom(turns.length)

  const askBox = (
    <AskBox
      key={boxKey}
      busy={busy}
      placeholder={placeholder}
      scope={scope}
      draft={draft}
      onDraftTaken={takeDraft}
      onAsk={onAsk}
      onStop={onStop}
    />
  )

  return (
    <TooltipProvider>
      <div className="flex min-h-full w-full flex-1 flex-col bg-background text-foreground">
        <header className={HEADER}>
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <ThreadMenu
              title={title}
              threads={threads}
              activeId={activeThreadId}
              busy={busy}
              activity={activity}
              onOpen={openThread}
              onNew={startNew}
            />
            {/* md 以下顶栏放不下，由对话开头那一行来说。 */}
            {busy && <Badge variant="primary-light" size="sm" className="shrink-0 max-md:hidden">{t('inProgress')}</Badge>}
          </div>
          <NewThreadButton onClick={startNew} />
        </header>

        <main className="flex min-h-0 flex-1 flex-col">
          {turns.length === 0 ? (
            <StartView
              overview={overview}
              heading={heading}
              subheading={subheading}
              askBox={askBox}
              groups={starters}
              threads={threads}
              onAsk={onAsk}
              onDraft={setDraft}
              onOpenThread={openThread}
              onDeleteThread={onDeleteThread}
            />
          ) : (
            <>
              {/* 回答里是多列结果表，所以对话列比首页宽（6xl）。 */}
              <div
                aria-busy={busy}
                className="mx-auto flex w-full max-w-6xl min-w-0 flex-1 flex-col gap-6 px-4 py-6 sm:px-6"
              >
                <div className="md:hidden flex gap-2 items-center">
                  <h1 className="flex-1 min-w-0 truncate tracking-tight font-semibold text-base">{title}</h1>
                  {busy && <Badge size="sm" variant="primary-light">{t('inProgress')}</Badge>}
                </div>
                {turns.map((turn) => (
                  <div key={turn.id} className="flex flex-col gap-6">
                    <Entering>
                      <Question text={turn.question} viewer={viewer} />
                    </Entering>
                    <Entering>
                      <Answer>{renderAnswer(turn.id)}</Answer>
                    </Entering>
                  </div>
                ))}
              </div>
              <div className="shrink-0 px-3 pb-4 sm:px-4">{askBox}</div>
            </>
          )}
          {/* aria-busy 让对话区静音，进行到哪一步从外面单独念。 */}
          <p role="status" aria-live="polite" className="sr-only">{busy ? activity : ''}</p>
        </main>
      </div>
    </TooltipProvider>
  )
}

/** 只淡入不位移：位移会让跟随底部算错高度。 */
function Entering({ children }: { children: ReactNode }) {
  return <div className="animate-in fade-in-0 duration-300 ease-out motion-reduce:animate-none">{children}</div>
}

const BOT_MARK = <HugeiconsIcon icon={SparklesIcon} className="size-3.5" aria-hidden="true" strokeWidth={2} />

function Bot() {
  return (
    <Avatar className="self-start shrink-0">
      <AvatarFallback className="text-primary text-xs bg-primary/10">{BOT_MARK}</AvatarFallback>
    </Avatar>
  )
}

function Answer({ children }: { children: ReactNode }) {
  return (
    <div role="group" aria-label="Copilot" className="flex w-full min-w-0 gap-2 text-sm">
      <Bot />
      <div className="min-w-0 flex-1 leading-relaxed">{children}</div>
    </div>
  )
}

/** 提问靠右，头像在气泡下沿；复制只在悬停或聚焦时出现，触屏上一直在。 */
function Question({ text, viewer }: { text: string; viewer: string }) {
  const c = useT(commonCopy)
  const k = useT(componentsCopy)
  const copy = () =>
    copyText(text).then(
      () => toast.success(c('copied')),
      () => toast.error(k('copyFailed')),
    )
  const copyButton = (
    <Button aria-label={c('copy')} onClick={() => void copy()} size="icon-xs" variant="ghost">
      <HugeiconsIcon icon={CopyIcon} aria-hidden="true" strokeWidth={2} />
    </Button>
  )
  return (
    <div className="group/ask flex flex-row-reverse w-full min-w-0 gap-2 text-sm" role="group" aria-label={viewer}>
      <Avatar className="self-end shrink-0 -translate-y-8">
        <AvatarFallback className="text-xs">{viewer}</AvatarFallback>
      </Avatar>
      <div className="flex flex-col flex-1 items-end min-w-0 gap-1">
        <p className="w-fit max-w-[80%] px-3 py-2 rounded-xl bg-muted leading-relaxed whitespace-pre-wrap break-words">{text}</p>
        <div className={COPY_ROW}>{copyButton}</div>
      </div>
    </div>
  )
}

/** 平时藏着、不可点；悬停或聚焦时出现。触屏没有悬停，md 以下一直显示。 */
const COPY_ROW = cn(
  'flex items-center text-xs text-muted-foreground transition-opacity',
  'pointer-events-none opacity-0',
  'group-hover/ask:pointer-events-auto group-hover/ask:opacity-100',
  'focus-within:pointer-events-auto focus-within:opacity-100',
  'max-md:pointer-events-auto max-md:opacity-100',
)

/*
 * 回答变长时让页面贴住底部，前提是人本来就在底部附近；往上翻了就不拉回来。
 * 每多一轮都无条件到底。首页（0 轮）不跟：概览加示例在矮屏上会溢出，一进来就看不到标题。
 */
function useStickToBottom(turnCount: number) {
  const pinned = useRef(true)
  useEffect(() => {
    const onScroll = () => {
      const doc = document.documentElement
      pinned.current = doc.scrollHeight - (window.scrollY + window.innerHeight) <= 160
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])
  useEffect(() => {
    if (turnCount === 0) return
    pinned.current = true
    window.scrollTo({ top: document.documentElement.scrollHeight })
  }, [turnCount])
  // 不写依赖：流式文字、执行结果、展开的表都会改变高度，每次渲染后都看一眼。
  useEffect(() => {
    if (turnCount > 0 && pinned.current) window.scrollTo({ top: document.documentElement.scrollHeight })
  })
}
