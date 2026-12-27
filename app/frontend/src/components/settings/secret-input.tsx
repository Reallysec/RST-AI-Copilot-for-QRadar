// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { Button } from '@/components/ui/button'
import { FieldDescription } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useT } from '@/lib/i18n'
import { settingsCopy } from '@/locales/settings'

/*
 * 已存密文的字段（后端回 `<set · N chars>`）。
 *
 * 原来直接把占位串放进输入框：在它后面接着打字，`settingsDiff` 会因为前缀还是
 * `<set ·` 把整段丢掉，没有任何提示；删空则是「删除这项」—— 跟旁边写着的「留空
 * 保留现值」正好相反。这里把三种意图拆开：
 *   - 替换框留空 = 保持不变（draft 里仍是占位串，diff 会跳过）
 *   - 替换框有字 = 用新值替换
 *   - 「清除」   = 删除（draft 置空串），可撤销
 * 没存过值时就是一个普通输入框。
 */

const SENTINEL = /^<set · (\d+) chars>$/

function isSentinel(v: string | undefined): boolean {
  return typeof v === 'string' && SENTINEL.test(v)
}

export function SecretInput({
  id,
  original,
  value,
  onChange,
  placeholder,
  disabled,
  multiline,
  allowClear = true,
  type,
  className,
}: {
  id: string
  /** 服务端那一份（可能是占位串）。 */
  original: string
  /** 草稿里的值。 */
  value: string
  onChange: (v: string) => void
  placeholder?: string
  disabled?: boolean
  multiline?: boolean
  /** 有些密钥不能为空（如 SEC Token），不给「清除」。 */
  allowClear?: boolean
  /** 单行时的 input type（Token 用 password）。 */
  type?: string
  className?: string
}) {
  const t = useT(settingsCopy)
  const m = SENTINEL.exec(original)

  const field = (v: string, set: (v: string) => void, ph: string | undefined, off: boolean) =>
    multiline ? (
      <Textarea id={id} value={v} onChange={(e) => set(e.target.value)} placeholder={ph}
        disabled={off} autoComplete="off" className={className} />
    ) : (
      <Input id={id} type={type} value={v} onChange={(e) => set(e.target.value)} placeholder={ph}
        disabled={off} autoComplete={type === 'password' ? 'new-password' : 'off'} className={className} />
    )

  if (!m) return field(value, onChange, placeholder, !!disabled)

  const cleared = value === ''
  const typed = isSentinel(value) ? '' : value
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-start gap-2">
        {field(
          typed,
          (v) => onChange(v === '' ? original : v),
          cleared ? t('secretWillClear') : t('secretReplacePh'),
          !!disabled || cleared,
        )}
        {allowClear && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={disabled}
            onClick={() => onChange(cleared ? original : '')}
          >
            {cleared ? t('secretUndoClear') : t('secretClear')}
          </Button>
        )}
      </div>
      <FieldDescription>
        {cleared ? t('secretWillClear') : t('secretSet', { n: m[1] })}
      </FieldDescription>
    </div>
  )
}
