// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ChevronDownIcon, PlusIcon } from '@hugeicons/core-free-icons'

import { Badge } from '@/components/reui/badge'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Spinner } from '@/components/ui/spinner'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy, type ComponentsKey } from '@/locales/components'
import type { ThreadSummary } from './types'

type Bucket = 'pinned' | 'today' | 'earlier'

const BUCKETS: Bucket[] = ['pinned', 'today', 'earlier']
const BUCKET_LABEL: Record<Bucket, ComponentsKey> = {
  pinned: 'threadPinned',
  today: 'threadToday',
  earlier: 'threadEarlier',
}

/**
 * 某一类会话。exclusive 用在「全部」的分段里：置顶的只算进置顶段；
 * 单独的「今天 / 更早」标签页里置顶的照样出现。
 */
function inBucket(list: ThreadSummary[], b: Bucket, exclusive = false) {
  if (b === 'pinned') return list.filter((x) => x.pinned)
  return list.filter((x) => x.recency === b && !(exclusive && x.pinned))
}

/** 「新会话」：顶栏右边和切换器里各一个，长得一样。 */
export function NewThreadButton({ onClick, className }: { onClick: () => void; className?: string }) {
  const t = useT(componentsCopy)
  const label = t('newThreadAria')
  const button = <Button onClick={onClick} aria-label={label} size="icon-sm" variant="ghost" className={className} />
  return (
    <Tooltip>
      <TooltipTrigger render={button}>
        <HugeiconsIcon icon={PlusIcon} aria-hidden="true" strokeWidth={2} />
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}

const LIST_PANE = 'scrollbar min-h-0 flex-1 overflow-y-auto p-2'

/*
 * 顶栏左边：写着当前会话的名字，点开在历史会话之间切换。
 * 里面有标签页，而 tablist 不能放进 role="menu"，所以这是个 popover，每行是普通按钮。
 * 「全部」排第一也是默认：整段历史一眼扫完，另外三个只是收窄。
 */
export function ThreadMenu({ title, threads, activeId, busy, activity, onOpen, onNew }: {
  title: string
  threads: ThreadSummary[]
  activeId: string | null
  /** 当前会话还在出回答，它那一行显示进度。 */
  busy: boolean
  activity: string
  onOpen: (id: string) => void
  onNew: () => void
}) {
  const t = useT(componentsCopy)
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<'all' | Bucket>('all')

  const close = (then: () => void) => () => {
    setOpen(false)
    then()
  }
  const rows = (list: ThreadSummary[]) =>
    list.map((th) => (
      <ThreadRow
        key={th.id}
        thread={th}
        onClick={close(() => onOpen(th.id))}
        current={th.id === activeId}
        progress={busy && th.id === activeId ? activity : undefined}
      />
    ))
  const sections = BUCKETS.map((b) => ({ b, list: inBucket(threads, b, true) })).filter((s) => s.list.length)

  // Button 默认 shrink-0；这里放开，标题截断而不是把右边的按钮挤出去。
  const trigger = <Button size="sm" variant="ghost" className="min-w-0 shrink -ms-1 px-2 gap-1.5 font-medium" />

  return (
    <Popover onOpenChange={setOpen} open={open}>
      <PopoverTrigger render={trigger}>
        <span className="truncate min-w-0">{title}</span>
        <HugeiconsIcon icon={ChevronDownIcon} className="opacity-60" strokeWidth={2} aria-hidden="true" data-icon="inline-end" />
      </PopoverTrigger>
      <PopoverContent className="flex flex-col p-0 w-84 max-h-96 max-w-(--available-width)" align="start">
        <Tabs className="flex flex-col flex-1 gap-0 min-h-0" value={tab} onValueChange={(v) => setTab(v as typeof tab)}>
          {/* 标签条不滚，滚的只有下面的列表，行不会钻到它底下。 */}
          <div className="flex shrink-0 items-center h-11 px-2 gap-1 border-b border-border">
            <TabsList className="p-0 gap-0 h-full" variant="line">
              {(['all', ...BUCKETS] as const).map((id) => (
                <TabsTrigger value={id} key={id} className="flex-none px-2 h-full! after:-bottom-px!">
                  {t(id === 'all' ? 'threadAll' : BUCKET_LABEL[id])}
                </TabsTrigger>
              ))}
            </TabsList>
            <NewThreadButton className="ms-auto" onClick={close(onNew)} />
          </div>

          {BUCKETS.map((b) => (
            <TabsContent className={LIST_PANE} value={b} key={b}>
              <div className="flex flex-col gap-1">{rows(inBucket(threads, b))}</div>
            </TabsContent>
          ))}
          <TabsContent className={LIST_PANE} value="all">
            {sections.length === 0 && (
              <p className="py-6 px-2 text-xs text-center text-muted-foreground">{t('noThreads')}</p>
            )}
            <div className="flex flex-col">
              {sections.map(({ b, list }) => (
                <div className="flex flex-col pt-3 first:pt-0 gap-1" key={b}>
                  <span className="text-xs px-2 text-muted-foreground">{t(BUCKET_LABEL[b])}</span>
                  {rows(list)}
                </div>
              ))}
            </div>
          </TabsContent>
        </Tabs>
      </PopoverContent>
    </Popover>
  )
}

/** 一行的高度随内容走：没有标签、也不在进行中的会话就是紧凑的一行。 */
function ThreadRow({ thread, current, progress, onClick }: {
  thread: ThreadSummary
  current: boolean
  /** 有值说明这一会话正在出回答，第二行写进行到哪一步。 */
  progress?: string
  onClick: () => void
}) {
  let detail: ReactNode = null
  if (progress !== undefined) {
    detail = (
      <span className="flex items-center min-w-0 gap-1.5 text-muted-foreground text-11/4">
        <Spinner className="shrink-0 size-3" />
        <span className="truncate min-w-0 shimmer">{progress}</span>
      </span>
    )
  } else if (thread.tag) {
    detail = (
      <span className="flex min-w-0">
        <Badge size="sm" variant="outline" className="font-mono font-normal min-w-0 text-muted-foreground">
          <span className="truncate min-w-0">{thread.tag}</span>
        </Badge>
      </span>
    )
  }
  return (
    <Button
      onClick={onClick}
      variant={current ? 'secondary' : 'ghost'}
      aria-current={current ? 'true' : undefined}
      className={cn('w-full h-auto px-2 py-1.5', 'flex-col justify-center items-stretch gap-0.5', 'text-sm font-normal')}
    >
      <span className="flex items-center min-w-0 gap-2">
        <span className="flex-1 truncate min-w-0 text-start">{thread.title}</span>
        <span className="shrink-0 w-14 text-end tabular-nums text-11 text-muted-foreground">{thread.updatedLabel}</span>
      </span>
      {detail}
    </Button>
  )
}
