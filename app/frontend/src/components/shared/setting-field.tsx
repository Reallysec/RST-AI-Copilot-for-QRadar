// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
import type { ReactNode } from 'react'

import { HintTip } from '@/components/hint-tip'
import { Badge, type BadgeProps } from '@/components/reui/badge'
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldLabel,
  FieldSeparator,
  FieldTitle,
} from '@/components/ui/field'
import { cn } from '@/lib/utils'

/** 左列：名称和说明，宽时最多 sm 宽。 */
const LABEL_COL = 'flex flex-1 flex-col gap-0.5 min-w-0 @md/field-group:max-w-sm'
/** 右列：控件，宽时固定 w-78。 */
const CONTROL_COL = '@md/field-group:w-78 min-w-0'

export type SettingBadge = { label: string; variant: BadgeProps['variant'] }

/*
 * 设置卡里的一行：左边名称（+ 问号、徽标、一行说明），右边控件；窄的时候上下排。
 * 外面要有 `FieldGroup`（SettingsCard 已经包了），断点按它的宽度算，不按视口。
 * 控件列宽 w-78 是量过的，别改窄，不然输入框会被挤得放不下内容。
 */
export function SettingField({
  title,
  description,
  hint,
  badge,
  children,
  last = false,
  labelFor,
  contentClassName,
}: {
  title: string
  /** 只放本身就是数据或状态的说明（「测试连接后回填」「至少 8 位」）；标题说得清的不加。 */
  description?: string
  /** 隐含行为写在标题旁的问号里，不占一行。 */
  hint?: string
  badge?: SettingBadge
  /** 控件里有单个输入框时给它的 id，标题就成了能点的 label。 */
  labelFor?: string
  /** 最后一行下面不画分隔线。 */
  last?: boolean
  /** 控件列的额外类名。 */
  contentClassName?: string
  /** 右边的控件。 */
  children: ReactNode
}) {
  // 有说明时左边是两行，跟控件顶端对齐；只有标题时上下居中。`responsive` 方向自带
  // 「有控件列就顶对齐」，同层的 items-* 只能靠 ! 压过去。
  const align = description ? undefined : '@md/field-group:items-center!'

  return (
    <>
      <Field className={cn('p-4 gap-4', align)} orientation="responsive">
        <div className={LABEL_COL}>
          <RowHeading title={title} labelFor={labelFor} hint={hint} badge={badge} />
          {description ? <FieldDescription className="text-xs">{description}</FieldDescription> : null}
        </div>
        <FieldContent className={cn(CONTROL_COL, contentClassName)}>{children}</FieldContent>
      </Field>
      {last || <FieldSeparator />}
    </>
  )
}

function RowHeading({
  title, labelFor, hint, badge,
}: { title: string; labelFor?: string; hint?: string; badge?: SettingBadge }) {
  const name = labelFor ? <FieldLabel htmlFor={labelFor}>{title}</FieldLabel> : <FieldTitle>{title}</FieldTitle>
  return (
    <div className="flex flex-wrap items-center gap-2">
      {name}
      {hint && <HintTip text={hint} />}
      {/* 设置行的徽标和页面上别处一样高（size="default"）。 */}
      {badge && <Badge size="default" variant={badge.variant}>{badge.label}</Badge>}
    </div>
  )
}
