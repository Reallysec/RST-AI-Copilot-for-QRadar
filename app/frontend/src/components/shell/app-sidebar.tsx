// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Sidebar, SidebarContent, SidebarFooter, SidebarHeader } from '@/components/ui/sidebar'

import { NavHelp } from './nav-help'
import { NavMain } from './nav-main'
import { SearchForm } from './search-form'

/* 顶栏横贯全宽，侧栏从它的下沿开始，高度相应减掉顶栏那一截。底色在 AppShell 上
   指到内容区的底色，两列靠 `border-r` 分开。标志和产品名在顶栏里，侧栏不再重复。

     header   SearchForm（命令面板入口 + 查询历史）
     content  NavMain（业务分组 + 管理）
     footer   NavHelp（文档 / 其他产品，开官网） */
const BELOW_HEADER = 'h-[calc(100svh-var(--header-height))]! top-(--header-height)'

export function AppSidebar() {
  return (
    <Sidebar className={BELOW_HEADER} collapsible="icon">
      <SidebarHeader className="px-2 pt-4">
        <SearchForm />
      </SidebarHeader>
      <SidebarContent className="gap-2 px-2">
        <NavMain />
      </SidebarContent>
      <SidebarFooter className="px-2 pb-2">
        <NavHelp />
      </SidebarFooter>
    </Sidebar>
  )
}
