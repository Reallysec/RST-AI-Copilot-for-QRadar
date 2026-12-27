// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

/*
 * 指标卡、走势卡统计行、实时告警摘要卡共用的小方砖：圆角方块、两像素的底色描边、
 * 一层很浅的投影，图标居中。底色和图标色由调用方给（灰底深色图标，或者彩底白图标）。
 *
 * 图标默认 16px；传进来的 svg 自己带了 size-* 的类就按它自己的来。
 */
const TILE_SIZE = {
  sm: 'size-8',
  md: 'size-9',
  lg: 'size-10.5',
} as const

/** 里面那层：图标没自带 size-* 时按 16px 画。 */
const GLYPH = "[&_svg:not([class*='size-'])]:size-4 [&_svg]:pointer-events-none flex justify-center items-center"

export function IconTile({
  children,
  size = 'md',
  className,
}: {
  children: ReactNode
  size?: keyof typeof TILE_SIZE
  /** 底色、图标色、外边距。 */
  className?: string
}) {
  const tile = cn(
    TILE_SIZE[size],
    'rounded-lg text-sm flex items-center justify-center shrink-0',
    'shadow-[0_1px_3px_0_rgba(0,0,0,0.14)] border-2 border-background dark:border',
    className,
  )
  return <span className={tile}><span className={GLYPH}>{children}</span></span>
}
