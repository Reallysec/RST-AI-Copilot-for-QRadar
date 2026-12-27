// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import { useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from '@tanstack/react-router'
import { HugeiconsIcon, type IconSvgElement } from '@hugeicons/react'
import {
  LanguagesIcon, Loading03Icon, LogInIcon, MoonStarIcon, Sun03Icon, ViewIcon,
  ViewOffSlashIcon,
} from '@hugeicons/core-free-icons'

import { login, LoginError } from '@/lib/auth'
import { setLang, useLang, useT } from '@/lib/i18n'
import { loginCopy } from '@/locales/login'
import { getThemeMode, resolvedTheme, setThemeMode } from '@/lib/theme'
import { Logo, ProductMark } from '@/components/Logo'
import { Frame, FramePanel, FrameTitle } from '@/components/reui/frame'
import { Alert, AlertDescription } from '@/components/reui/alert'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { Field, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import {
  InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput,
} from '@/components/ui/input-group'

/*
 * 登录页：整屏三段 —— 页眉（字标 + 语言 / 主题切换）、居中一张 26rem 的卡（标志、
 * 标题、账号密码）、页脚（法人实体版权行 + 许可协议）。「忘记密码」贴在密码标签右侧，
 * 点开是找回步骤的说明弹窗。
 *
 * 只有账号密码一条登录路，所以不摆第三方登录按钮；也不提供自助注册。错误内联在
 * 表单下面：这一屏在 AppShell 之外，Toaster 挂在 shell 里，到不了这里。
 */


// Registered legal entity, one form per UI language. Not in the copy table: it is a name, not copy.
const COPYRIGHT_HOLDER = { zh: '安徽斯普朗克信息技术有限公司', en: 'Anhui Reallysec Information Technology Ltd.' } as const

/* AGPL 第 13 条要求经网络使用的人能拿到源码，所以链接放在登录之前就看得到的地方；
   改过代码再部署的，把它换成自己的仓库。 */
const SOURCE_URL = 'https://github.com/Reallysec/RST-AI-Copilot-for-QRadar'



export default function LoginPage() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const lang = useLang()
  // 同意过一次就记住 —— 这台机器上的同一个人每天要登好几次，每次重勾一遍是噪音。
  const [resetOpen, setResetOpen] = useState(false)
  const [dark, setDark] = useState(() => resolvedTheme() === 'dark')
  const navigate = useNavigate()
  const location = useLocation()
  const t = useT(loginCopy)

  const toggleTheme = () => {
    const next = resolvedTheme(getThemeMode()) === 'dark' ? 'light' : 'dark'
    setThemeMode(next)
    setDark(next === 'dark')
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!username || !password) {
      setError(t('validation'))
      return
    }
    setIsLoading(true)
    setError(null)
    try {
      await login(username, password)
      // Back to whatever the guard interrupted. `from` can only be set by an
      // in-app redirect, but validate it anyway: a value like `//evil.com` is a
      // protocol-relative URL the browser resolves off-site.
      const from = (location.state as { from?: string } | undefined)?.from
      const target = from && from.startsWith('/') && !from.startsWith('//') ? from : '/'
      /* `to` 是运行时拼出来的路径，给不了 TanStack 要的字面量类型；
         合法性上一行已经验过了。 */
      void navigate({ to: target as never, replace: true })
    } catch (err) {
      // The gateway distinguishes wrong-password from rate-limited; showing
      // its message is the difference between "try again" and "wait 5 minutes".
      setError((err instanceof LoginError && err.message) || t('failed'))
    } finally {
      setIsLoading(false)
    }
  }

  // 页眉 / 页脚是本产品自己的（字标、语言 / 主题、版权行）。
  return (
    <div className="relative flex min-h-svh w-full flex-col overflow-hidden bg-background">
      <header className="relative z-10 flex items-center justify-between gap-4 px-6 py-5 sm:px-8 sm:py-6 lg:px-10">
        {/* The component, not public/wordmark.svg — the "RST" letters in it are
            filled with var(--t-fg), so they survive the dark theme. */}
        {/* 页眉只放字标；产品名在登录卡的标题里。 */}
        <Logo height={26} />
        <div className="gap-1 flex items-center">
          <HeaderToggle
            label={t('language')}
            icon={LanguagesIcon}
            onClick={() => setLang(lang === 'zh' ? 'en' : 'zh')}
          />
          {/* 同顶栏的一对图标：MoonIcon 太素，一眼看不出是主题开关。 */}
          <HeaderToggle
            label={dark ? t('themeToLight') : t('themeToDark')}
            icon={dark ? Sun03Icon : MoonStarIcon}
            onClick={toggleTheme}
          />
        </div>
      </header>

      <main className="relative z-10 flex flex-1 items-center justify-center px-4 py-6 sm:px-8 sm:py-10 lg:px-10">
        <div className="mx-auto flex w-full max-w-[26rem] flex-col gap-5">
          <Frame spacing="lg" className="w-full shadow-sm">
            <FramePanel className="flex flex-col gap-6 px-6 pt-8 pb-6 sm:px-8 sm:pt-9 sm:pb-8">
              <div className="flex flex-col items-center gap-4 text-center">
                <ProductMark size={48} />
                {/* 同 PageHeader 的标题刻度（text-xl / medium）：登录卡是这个产品的
                    第一个「页面标题」，不该比里面任何一页的标题都大、都粗。 */}
                <FrameTitle className="text-xl leading-tight font-medium tracking-tight text-balance">
                  {t('title')}
                </FrameTitle>
              </div>

              <form onSubmit={handleSubmit} className="flex flex-col gap-5">
                <FieldGroup className="gap-4">
                  {/* `required`：空提交时浏览器先拦一道，handleSubmit 里再查一遍。 */}
                  <LabeledField htmlFor="username" label={t('username')}>
                    <Input
                      id="username"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      type="text"
                      autoComplete="username"
                      placeholder="admin"
                      required
                    />
                  </LabeledField>
                  <LabeledField
                    htmlFor="password"
                    label={t('password')}
                    aside={
                      <Button
                        type="button"
                        variant="link"
                        onClick={() => setResetOpen(true)}
                        className="h-auto p-0 text-xs font-normal text-muted-foreground hover:text-foreground"
                      >
                        {t('forgot')}
                      </Button>
                    }
                  >
                    <PasswordInput
                      id="password"
                      value={password}
                      onChange={setPassword}
                      showLabel={t('showPassword')}
                      hideLabel={t('hidePassword')}
                    />
                  </LabeledField>
                </FieldGroup>

                {error && (
                  <Alert variant="destructive" role="alert">
                    <AlertDescription>{error}</AlertDescription>
                  </Alert>
                )}

                <Button type="submit" className="w-full" disabled={isLoading}>
                  <HugeiconsIcon
                    icon={isLoading ? Loading03Icon : LogInIcon}
                    strokeWidth={2}
                    className={isLoading ? 'size-4 animate-spin' : 'size-4'}
                  />
                  {t('submit')}
                </Button>
              </form>
            </FramePanel>
          </Frame>
        </div>
      </main>

      {/* 页脚：法人实体版权行。 */}
      <footer className="relative z-10 flex flex-col items-center gap-6 px-6 py-8 text-xs text-muted-foreground sm:px-8 sm:py-10">
        <span className="flex flex-wrap items-center justify-center gap-3">
          <span>Copyright © {new Date().getFullYear()} {COPYRIGHT_HOLDER[lang]}</span>
          <a href={SOURCE_URL} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 hover:text-foreground">
            {t('sourceLink')}
          </a>
        </span>
      </footer>
      <Dialog open={resetOpen} onOpenChange={setResetOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{t('resetTitle')}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3 px-6 pb-6 text-sm leading-relaxed text-muted-foreground">
            {(['resetBody1', 'resetBody2', 'resetBody3', 'resetBody4'] as const).map((k) => (
              <p key={k}>{t(k)}</p>
            ))}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/** 标签一行（右侧可挂一个小动作，如「忘记密码」），下面是输入框。 */
function LabeledField({
  htmlFor, label, aside, children,
}: { htmlFor: string; label: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <Field className="gap-2">
      <div className="gap-3 flex justify-between items-center">
        <FieldLabel htmlFor={htmlFor}>{label}</FieldLabel>
        {aside}
      </div>
      {children}
    </Field>
  )
}

/** 密码框，右端一枚眼睛按钮切换明文 / 掩码。 */
function PasswordInput({
  id, value, onChange, showLabel, hideLabel,
}: { id: string; value: string; onChange: (v: string) => void; showLabel: string; hideLabel: string }) {
  const [visible, setVisible] = useState(false)
  return (
    <InputGroup className="w-full">
      <InputGroupInput
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        type={visible ? 'text' : 'password'}
        autoComplete="current-password"
        placeholder="••••••••"
        required
      />
      <InputGroupAddon align="inline-end">
        <InputGroupButton
          type="button"
          size="icon-xs"
          aria-pressed={visible}
          aria-label={visible ? hideLabel : showLabel}
          onClick={() => setVisible((v) => !v)}
          className="text-muted-foreground hover:text-foreground"
        >
          <HugeiconsIcon aria-hidden="true" className="size-4" icon={visible ? ViewOffSlashIcon : ViewIcon} strokeWidth={2} />
        </InputGroupButton>
      </InputGroupAddon>
    </InputGroup>
  )
}

/** 页眉右上的图标按钮（语言、主题）。 */
function HeaderToggle({ label, icon, onClick }: { label: string; icon: IconSvgElement; onClick: () => void }) {
  return (
    <Button
      aria-label={label}
      onClick={onClick}
      size="icon-sm"
      variant="ghost"
      className="text-muted-foreground hover:text-foreground"
    >
      <HugeiconsIcon className="size-4" icon={icon} strokeWidth={2} />
    </Button>
  )
}
