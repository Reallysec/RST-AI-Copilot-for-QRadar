// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon } from '@hugeicons/react'
import { Clock01Icon, Key01Icon, LinkSquare02Icon, SquareLock02Icon } from '@hugeicons/core-free-icons'

import { ProductMark } from '@/components/Logo'
import { PRODUCT_PAGE, SITE } from '@/components/shell/nav-help'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { Item, ItemContent, ItemDescription, ItemGroup, ItemSeparator, ItemTitle } from '@/components/ui/item'
import { UPGRADE_NEEDED_EVENT, type UpgradeNeededDetail } from '@/lib/api'
import { useLang, useT } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { upgradeCopy, type UpgradeKey } from '@/locales/upgrade'

/*
 * 企业版升级弹窗：顶上一条「产品 ··· 锁」的图标轨，标题说清要的是哪个企业版功能，
 * 两条说明给出两条路（导入许可、到官网申请试用），底部「取消 / 导入许可」，
 * 再下面一个去版本对比的文字链接。
 *
 * 全站只挂一个（AppShell 里的 <UpgradeHost/>），谁要弹就 openUpgrade(...)（lib/entitlements）。
 */

/* 说明条左边那颗浮起来的小方块：底色 muted，白描边 + 一层很淡的投影。 */
function IconBadge({ icon }: { icon: typeof Key01Icon }) {
  return (
    <span className="flex size-9 shrink-0 items-center justify-center rounded-lg border-2 border-background bg-muted shadow-[0_1px_3px_0_rgba(0,0,0,0.14)] dark:border [&_svg]:size-4 [&_svg]:text-accent-foreground">
      <HugeiconsIcon icon={icon} strokeWidth={2} aria-hidden="true" />
    </span>
  )
}

type Note = { icon: typeof Key01Icon; label: string; detail: string; href?: string }

/* 一条说明；带 href 的整行是外链（新窗口），行尾多一个外链图标。 */
function NoteRow({ note }: { note: Note }) {
  const link = note.href ? <a href={note.href} target="_blank" rel="noopener noreferrer" /> : undefined
  return (
    <Item render={link} className={cn('flex-nowrap items-center', link && 'hover:bg-muted/50')}>
      <IconBadge icon={note.icon} />
      <ItemContent className="gap-0.5 min-w-0">
        <ItemTitle>{note.label}</ItemTitle>
        <ItemDescription>{note.detail}</ItemDescription>
      </ItemContent>
      {link && (
        <HugeiconsIcon icon={LinkSquare02Icon} strokeWidth={2} aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />
      )}
    </Item>
  )
}

/* 顶上的图标轨：本产品 ··· 锁，读作「这个产品里有一扇锁着的门」。纯装饰。 */
function LockedRail() {
  return (
    <div aria-hidden="true" className="flex items-center justify-center gap-2">
      <span className="flex size-9 items-center justify-center rounded-lg border border-transparent">
        <ProductMark size={20} />
      </span>
      <span className="flex items-center gap-1">
        {[0, 1, 2].map((i) => <span key={i} className="size-1 rounded-full bg-muted-foreground/30" />)}
      </span>
      <span className="flex size-9 items-center justify-center rounded-lg border border-transparent">
        <HugeiconsIcon icon={SquareLock02Icon} strokeWidth={2} className="size-5" />
      </span>
    </div>
  )
}

/* 弹窗本体：窄屏两侧各留 0.75rem；内容高过视口时整体收在 36rem / 88vh 以内。
   右上角的关闭钮往里收 4px，和缩小后的内边距对齐。 */
const PANEL = cn(
  'flex min-h-0 flex-col overflow-hidden shadow-none',
  'max-h-[min(88vh,36rem)] max-w-[calc(100vw-1.5rem)]',
  '[&_[data-slot=dialog-close]]:top-3 [&_[data-slot=dialog-close]]:right-3',
)

export function UpgradeHost() {
  const t = useT(upgradeCopy)
  const navigate = useNavigate()
  const lang = useLang()
  // 打开时聚焦主按钮，而不是排在它前面的试用外链。
  const importButton = useRef<HTMLButtonElement>(null)
  const [request, setRequest] = useState<UpgradeNeededDetail | null>(null)

  useEffect(() => {
    const onNeeded = (e: Event) => setRequest((e as CustomEvent<UpgradeNeededDetail>).detail)
    window.addEventListener(UPGRADE_NEEDED_EVENT, onNeeded)
    return () => window.removeEventListener(UPGRADE_NEEDED_EVENT, onNeeded)
  }, [])

  const target = request?.feature ?? 'agentic_investigation'
  const heading = t('needEnt', { feature: t(`fName_${target}` as UpgradeKey) })
  const summary = t(`fDesc_${target}` as UpgradeKey)

  const notes: Note[] = [
    { icon: Key01Icon, label: t('noteImport'), detail: t('noteImportDesc') },
    {
      icon: Clock01Icon,
      label: t('noteTrial'),
      detail: t('noteTrialDesc'),
      href: `${SITE}${lang === 'en' ? '/en' : ''}${PRODUCT_PAGE}/trial`,
    },
  ]

  const toLicensePage = (hash?: string) => {
    setRequest(null)
    void navigate({ to: '/license', hash })
  }

  return (
    <Dialog open={request !== null} onOpenChange={(open) => { if (!open) setRequest(null) }}>
      <DialogContent initialFocus={importButton} className={PANEL}>
        <div className="flex shrink-0 flex-col items-center gap-4 pt-4">
          <LockedRail />
          <DialogHeader className="items-center gap-1! text-center">
            <DialogTitle>{heading}</DialogTitle>
            <DialogDescription>{summary}</DialogDescription>
          </DialogHeader>
        </div>

        <ItemGroup className="gap-2">
          <ItemSeparator />
          {notes.map((n) => <NoteRow key={n.label} note={n} />)}
        </ItemGroup>

        <DialogFooter className="shrink-0 flex-col! items-stretch gap-2">
          <div className="grid grid-cols-2 gap-2 w-full">
            <DialogClose render={<Button className="w-full" variant="outline" type="button" />}>{t('cancel')}</DialogClose>
            <Button ref={importButton} type="button" onClick={() => toLicensePage()} className="w-full">
              {t('importLicense')}
            </Button>
          </div>
          <Button size="sm" variant="link" type="button" onClick={() => toLicensePage('editions')} className="self-center">
            {t('compare')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
