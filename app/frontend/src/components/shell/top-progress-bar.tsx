// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { useLocation } from '@tanstack/react-router'

/*
 * 换页时贴在视口顶边的 2px 进度线，取代过去懒加载路由时内容区正中那颗转圈
 * —— 空白列中间闪 150ms 的 loader 看着像页面坏了，顶上一条线读起来是「点的东西
 * 在路上」。
 *
 * 起点：捕获阶段监听整页的点击，命中站内链接就开始爬。路由器没有「开始导航」
 * 的事件，等 location 变了 chunk 早就拿到了。
 * 终点：pathname + search 变了。点了却没有导航的链接靠 GIVE_UP_MS 兜底收掉。
 *
 * 挂在 Suspense / ErrorBoundary 外面，否则它报告的那一页到达时它自己就被卸掉。
 */

const RAMP_TAU_MS = 1100 // 爬升的时间常数，越小越快逼近上限
const RAMP_CEILING = 90 // 等待期间最多爬到的百分比
const MIN_SHOWN_MS = 150 // 至少露出这么久再收尾
const COMPLETE_MS = 180 // 补满到 100% 的时长
const VANISH_MS = 200 // 补满后淡出的时长
const GIVE_UP_MS = 12_000

type BarState =
  | { kind: 'off' }
  | { kind: 'climbing'; percent: number }
  | { kind: 'completing' }
  | { kind: 'vanishing' }

/* 状态机放在 React 之外：rAF 和 setTimeout 回调拿到的永远是当前值，不用再拿 ref 镜像一份。 */
class ProgressDriver {
  private startedAt = 0
  private frame = 0
  private climbing = false
  private readonly timeouts = new Set<number>()
  private readonly publish: (s: BarState) => void

  constructor(publish: (s: BarState) => void) {
    this.publish = publish
  }

  begin() {
    if (this.climbing) return
    this.halt()
    this.climbing = true
    this.startedAt = performance.now()
    this.publish({ kind: 'climbing', percent: 0 })
    this.frame = requestAnimationFrame(this.step)
    this.schedule(() => this.arrive(), GIVE_UP_MS)
  }

  /* 目标页到了。太快的导航也让线停够 MIN_SHOWN_MS，免得一闪而过。 */
  arrive() {
    if (!this.climbing) return
    this.dropTimeouts()
    const shownFor = performance.now() - this.startedAt
    this.schedule(() => this.complete(), Math.max(0, MIN_SHOWN_MS - shownFor))
  }

  halt() {
    if (this.frame) cancelAnimationFrame(this.frame)
    this.frame = 0
    this.dropTimeouts()
  }

  private step = () => {
    const t = (performance.now() - this.startedAt) / RAMP_TAU_MS
    this.publish({ kind: 'climbing', percent: RAMP_CEILING * (1 - Math.exp(-t)) })
    this.frame = requestAnimationFrame(this.step)
  }

  private complete() {
    if (this.frame) cancelAnimationFrame(this.frame)
    this.frame = 0
    this.climbing = false
    this.publish({ kind: 'completing' })
    this.schedule(() => {
      this.publish({ kind: 'vanishing' })
      this.schedule(() => this.publish({ kind: 'off' }), VANISH_MS)
    }, COMPLETE_MS)
  }

  private schedule(fn: () => void, ms: number) {
    const id = window.setTimeout(() => {
      this.timeouts.delete(id)
      fn()
    }, ms)
    this.timeouts.add(id)
  }

  private dropTimeouts() {
    for (const id of this.timeouts) window.clearTimeout(id)
    this.timeouts.clear()
  }
}

/* 这一下点击会不会让单页应用换页：普通左键、同源、不是 /api、不是新窗口或下载、
   也不是原地（同 path + search）。 */
function startsInAppNavigation(e: MouseEvent): boolean {
  if (e.defaultPrevented || e.button !== 0) return false
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return false

  const link = e.target instanceof Element ? e.target.closest('a') : null
  if (!link || link.hasAttribute('download')) return false
  const frame = link.getAttribute('target')
  if (frame && frame !== '_self') return false
  const href = link.getAttribute('href')
  if (!href || href.startsWith('#')) return false

  let dest: URL
  try {
    dest = new URL(link.href, window.location.href)
  } catch {
    return false
  }
  const here = window.location
  if (dest.origin !== here.origin || dest.pathname.startsWith('/api/')) return false
  return dest.pathname !== here.pathname || dest.search !== here.search
}

function styleFor(state: Exclude<BarState, { kind: 'off' }>): CSSProperties {
  switch (state.kind) {
    case 'climbing':
      return { width: `${state.percent}%`, opacity: 1, transition: 'width 0s' }
    case 'completing':
      return { width: '100%', opacity: 1, transition: `width ${COMPLETE_MS}ms cubic-bezier(0.22, 1, 0.36, 1)` }
    case 'vanishing':
      return { width: '100%', opacity: 0, transition: `opacity ${VANISH_MS}ms ease-out` }
  }
}

export function TopProgressBar() {
  /* `searchStr` 而不是 `search`：TanStack 的 `search` 是解好的对象，拼进字符串会
     变成 `[object Object]`，所有路由就成了同一个 key。 */
  const { pathname, searchStr } = useLocation()
  const location = pathname + searchStr

  const [state, setState] = useState<BarState>({ kind: 'off' })
  const [driver] = useState(() => new ProgressDriver(setState))
  const lastLocation = useRef(location)

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (startsInAppNavigation(e)) driver.begin()
    }
    document.addEventListener('click', onClick, true)
    return () => {
      document.removeEventListener('click', onClick, true)
      driver.halt()
    }
  }, [driver])

  useEffect(() => {
    if (lastLocation.current === location) return
    lastLocation.current = location
    driver.arrive()
  }, [location, driver])

  if (state.kind === 'off') return null
  return (
    <div
      aria-hidden="true"
      style={styleFor(state)}
      className="pointer-events-none fixed top-0 left-0 z-[100] h-0.5 bg-primary will-change-[width,opacity]"
    />
  )
}
