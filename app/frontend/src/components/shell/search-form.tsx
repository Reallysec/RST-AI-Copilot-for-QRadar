// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { HugeiconsIcon } from '@hugeicons/react'
import { Search01Icon } from '@hugeicons/core-free-icons'

import { useT } from '@/lib/i18n'
import { modKeyCombo } from '@/lib/platformKey'
import { shellCopy } from '@/locales/shell'
import { Button } from '@/components/ui/button'
import { HistoryButton } from '@/components/shell/history-button'
import { Kbd } from '@/components/ui/kbd'
import { SidebarGroup, SidebarGroupContent } from '@/components/ui/sidebar'

/*
 * 侧栏第一行：命令面板入口（「按名字找」）+ 查询历史（「按时间找」）。入口打开的就是
 * 壳子里已经挂着的 CommandPalette —— 两个搜索框是同一间屋子的两扇门。
 *
 * 收起时两颗改成竖排：32px 的图标列并排放不下，藏掉一个等于把历史抽屉从收起态删掉。
 * 收起时入口按钮只留放大镜：
 *   - 只有宽度在过渡，`overflow-hidden` 不加的话那 ~100ms 里文字会漏出图标列；
 *   - `text-transparent` 带 `!`：`in-*` 变体的祖先判断编进 `:where()`，不算特异度，
 *     outline 按钮自己的 `hover:text-foreground` 会赢，悬停时文字又画回来。
 */

/* 命令面板监听的就是这个快捷键；补发一次按键，打开方式就只有一条。 */
function openCommandPalette() {
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', metaKey: true }))
}

const COLLAPSED_ICON_ONLY = 'in-data-[state=collapsed]:w-8! in-data-[state=collapsed]:pl-4! in-data-[state=collapsed]:text-transparent!'

export function SearchForm() {
  const t = useT(shellCopy)
  return (
    <SidebarGroup className="py-0">
      <SidebarGroupContent className="flex items-center gap-1 in-data-[state=collapsed]:flex-col">
        {/* 放大镜和快捷键相对这一格定位，而不是相对整行：收起后整行变成两格高，
            按整行居中会落进两颗按钮之间的缝里。 */}
        <div className="relative min-w-0 flex-1 in-data-[state=collapsed]:flex-none">
          <Button
            type="button"
            variant="outline"
            onClick={openCommandPalette}
            aria-label={t('commandPalette')}
            aria-keyshortcuts="Meta+K Control+K"
            className={`h-8 w-full justify-start overflow-hidden pl-7 font-normal hover:bg-background transition-[width] duration-200 ease-linear ${COLLAPSED_ICON_ONLY}`}
          >
            {t('searchPlaceholder')}
          </Button>
          {/* 图标中心落在 16px，和收起后导航项的图标在同一列。 */}
          <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-2 flex items-center opacity-50 select-none">
            <HugeiconsIcon icon={Search01Icon} strokeWidth={2} className="size-4" />
          </span>
          <Kbd className="absolute inset-y-0 right-2 my-auto in-data-[state=collapsed]:hidden">{modKeyCombo('K')}</Kbd>
        </div>
        <HistoryButton />
      </SidebarGroupContent>
    </SidebarGroup>
  )
}
