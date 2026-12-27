// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { ReleaseNotes } from '@/components/settings/release-notes'
import { useIsAdmin } from '@/components/gated-button'
import { api } from '@/lib/api'
import { useT } from '@/lib/i18n'
import { updatesCopy } from '@/locales/updates'

type Notice = NonNullable<Awaited<ReturnType<typeof api.releaseNotice>>['notice']>

const SESSION_KEY = 'rst.updateNotice.closed'

/*
 * 更新后第一次进后台的一次性提示：「已从 X 更新到 Y」，带跳过的各版本说明。
 * 「知道了」记在服务器上（任意一位管理员点了，所有管理员都不再看到）；右上角关掉
 * 或按 Esc 只管这一次会话，下次进来还在，免得没看就算看过。全新安装没有更新
 * 记录，后端返回 null，不弹。
 */
export function UpdateNotice() {
  const t = useT(updatesCopy)
  const isAdmin = useIsAdmin()
  const [notice, setNotice] = useState<Notice | null>(null)

  useEffect(() => {
    if (!isAdmin) return
    let alive = true
    api
      .releaseNotice()
      .then((r) => {
        if (!alive || !r.notice) return
        let closed: string | null = null
        try {
          closed = sessionStorage.getItem(SESSION_KEY)
        } catch {
          /* private mode */
        }
        if (closed !== r.notice.id) setNotice(r.notice)
      })
      // 拿不到就不提示：这条提示不能挡住后台。
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [isAdmin])

  if (!notice) return null

  const close = () => {
    try {
      sessionStorage.setItem(SESSION_KEY, notice.id)
    } catch {
      /* private mode — closed for this mount only */
    }
    setNotice(null)
  }
  const ack = () => {
    void api.releaseNoticeAck(notice.id).catch(() => {})
    setNotice(null)
  }

  return (
    <Dialog open onOpenChange={(open) => !open && close()}>
      <DialogContent className="sm:max-w-2xl" data-testid="update-notice">
        <DialogHeader>
          <DialogTitle>
            {t('noticeTitle', { from: notice.from || t('unknownVersion'), to: notice.to })}
          </DialogTitle>
        </DialogHeader>
        <div className="max-h-[60vh] overflow-y-auto pr-1">
          <ReleaseNotes entries={notice.notes} before={false} />
        </div>
        <DialogFooter>
          <Button onClick={ack}>{t('noticeAck')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
