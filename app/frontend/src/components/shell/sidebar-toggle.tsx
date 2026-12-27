// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { CSSProperties } from 'react'

import { useSidebar } from '@/components/ui/sidebar'
import { useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { shellCopy } from '@/locales/shell'

/*
 * 骑在侧栏右边线上的收起 / 展开把手。平时是边线上的两小段刻度（取 `bg-border`，
 * 看着就是线的一部分），悬停时两段各折 40° 拼成一个指向收 / 展方向的箭头，旁边
 * 滑出一个小标签。
 *
 * 只在桌面出现：md 以下侧栏是抽屉，由顶栏左边的按钮打开。垂直位置从顶栏下沿起算，
 * 顶栏横贯全宽，按整个视口居中会压到顶栏上。
 */

/* 上段以底端为轴、下段以顶端为轴，各自朝相反方向转；收 / 展两种状态再整体取反。 */
const SEGMENTS = [
  { key: 'upper', shape: 'origin-bottom rounded-t-full', sign: 1 },
  { key: 'lower', shape: 'origin-top rounded-b-full', sign: -1 },
] as const

export function SidebarToggle() {
  const t = useT(shellCopy)
  const { open, toggleSidebar } = useSidebar()
  const direction = open ? 1 : -1

  return (
    <button
      type="button"
      onClick={toggleSidebar}
      aria-label={open ? t('collapseNav') : t('expandNav')}
      aria-expanded={open}
      className={cn(
        'group/rail fixed z-30 hidden h-12 w-7 cursor-pointer items-center pl-2 outline-none md:flex',
        '-translate-y-1/2 top-[calc(var(--header-height)+50%)]',
        open ? 'left-(--sidebar-width)' : 'left-(--sidebar-width-icon)',
        'transition-[left] duration-200 ease-linear',
        'focus-visible:rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1',
      )}
    >
      <span aria-hidden="true" className="flex flex-col items-center">
        {SEGMENTS.map((s) => (
          <span
            key={s.key}
            style={{ '--tilt': `${s.sign * direction * 40}deg` } as CSSProperties}
            className={cn(
              'block h-2 w-0.5 bg-border transition-[rotate,background-color] duration-100 ease-linear',
              'group-hover/rail:rotate-(--tilt) group-hover/rail:bg-foreground/50',
              s.shape,
            )}
          />
        ))}
      </span>
      <span
        className={cn(
          'pointer-events-none absolute left-full -ml-2 whitespace-nowrap',
          'rounded-md border border-border bg-foreground px-2 py-0.5 text-11 font-medium text-background shadow-xs shadow-black/5',
          '-translate-x-0.5 opacity-0 transition-[translate,opacity] duration-200 ease-out',
          'group-hover/rail:translate-x-0 group-hover/rail:opacity-100',
        )}
      >
        {open ? t('collapse') : t('expand')}
      </span>
    </button>
  )
}
