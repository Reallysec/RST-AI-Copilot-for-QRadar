// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowUp01Icon } from '@hugeicons/core-free-icons'

import { Frame, FrameHeader, FramePanel } from '@/components/reui/frame'
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from '@/components/ui/input-group'
import { Kbd } from '@/components/ui/kbd'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { componentsCopy } from '@/locales/components'

/** e2e 用这个 id 找输入框。 */
const FIELD_ID = 'copilot-composer'

/** 和回答卡同一条规则：表头下面那块的上角抹方。 */
const FRAME = 'w-full dark:border-white/15 [&_[data-slot=frame-panel-header]+[data-slot=frame-panel]]:rounded-t-none'
/** 不画聚焦环：环会从方角的面板两侧露出来，光标本身已经说明在哪儿。 */
const GROUP = cn(
  'bg-transparent border-0 shadow-none',
  'has-[[data-slot=input-group-control]:focus-visible]:ring-0',
  'has-[[data-slot=input-group-control]:focus-visible]:border-transparent',
)

/*
 * 提问框。上面一条浅色带放「在什么范围上问」（events / flows、时间范围、深度思考），
 * 下面是会随内容长高的输入区。回答还在跑时照样能打字，只是发送键换成停止。
 */
export function AskBox({ busy, placeholder, scope, draft, onDraftTaken, onAsk, onStop }: {
  busy: boolean
  placeholder: string
  /** 输入框上方那一条里的控件。 */
  scope?: ReactNode
  /** 要放进输入框、等人接着写的一句话（示例卡的「自己写一句」）。 */
  draft?: string
  /** 草稿已经落进输入框。外面要马上清掉，不然提问框换位置重新挂载时会再填一次。 */
  onDraftTaken: () => void
  onAsk: (question: string) => void
  onStop: () => void
}) {
  const t = useT(componentsCopy)
  const field = useRef<HTMLTextAreaElement>(null)
  const [text, setText] = useState('')
  const question = text.trim()

  useEffect(() => {
    if (draft === undefined) return
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 外面给的草稿落进受控输入框，只发生一次
    setText(draft)
    onDraftTaken()
    const el = field.current
    if (!el) return
    el.focus()
    el.setSelectionRange(draft.length, draft.length)
  }, [draft, onDraftTaken])

  function submit() {
    if (!question) return
    setText('')
    onAsk(question)
    // 点按钮会把焦点带走；回答期间输入框不锁，光标应该回到里面。
    field.current?.focus()
  }

  const onSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    submit()
  }
  // Enter 发送、Shift+Enter 换行。输入法选词的那下回车不算。
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  // 右下角只有一个主按钮：回答在跑时是停止（实心方块），否则是发送。
  const label = busy ? t('stopGenerating') : t('send')
  const button = busy
    ? <InputGroupButton aria-label={label} onClick={onStop} variant="outline" size="icon-sm" />
    // 空输入发不出去，按钮也就不该亮着。
    : <InputGroupButton aria-label={label} disabled={!question} variant="default" size="icon-sm" type="submit" />
  const action = (
    <Tooltip key={busy ? 'stop' : 'send'}>
      <TooltipTrigger render={button}>
        {busy
          ? <span className="rounded-xs bg-foreground size-2.5" aria-hidden="true" />
          : <HugeiconsIcon icon={ArrowUp01Icon} aria-hidden="true" strokeWidth={2} />}
      </TooltipTrigger>
      <TooltipContent className={cn(!busy && 'flex items-center gap-1.5')}>
        {label}
        {!busy && <Kbd>Enter</Kbd>}
      </TooltipContent>
    </Tooltip>
  )

  return (
    <div className="w-full max-w-6xl mx-auto">
      {/* 范围带下面那块的上角是方的：圆角外会露出 frame 的底色，像边框断了一截。 */}
      <Frame spacing="sm" dense className={FRAME}>
        {scope && <FrameHeader className="py-1.5 bg-muted/50 flex-row flex-wrap items-center gap-1">{scope}</FrameHeader>}
        <FramePanel className="p-0">
          <label className="sr-only" htmlFor={FIELD_ID}>{t('askCopilot')}</label>
          <form className="relative" onSubmit={onSubmit}>
            <InputGroup className={GROUP}>
              <InputGroupTextarea
                ref={field}
                id={FIELD_ID}
                className="min-h-16 max-h-48 field-sizing-content"
                placeholder={placeholder}
                value={text}
                onKeyDown={onKeyDown}
                onChange={(e) => setText(e.target.value)}
              />
              <InputGroupAddon className="justify-end gap-1" align="block-end">{action}</InputGroupAddon>
            </InputGroup>
          </form>
        </FramePanel>
      </Frame>
    </div>
  )
}
