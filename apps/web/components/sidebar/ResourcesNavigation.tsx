'use client'
import { translate } from "@/i18n/label";
import { Archive, ChartColumn, History } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { NavigationRow, OverviewRow, Section } from './NavigationPrimitives'
import { ResourcesShelfIcon } from './ShelfIcons'
import {
  DASHBOARD_GROUPS,
  PERSONALIZATION_GROUPS,
  visibleGroups,
  type DashboardGroup,
} from '@/components/space/dashboard-groups'
import { useCapabilityFilter } from '@/features/capabilities/useCapabilityCatalog'
import { navVisibleUnderPolicy } from './nav-entries'

function Shelf({ groups, titled }: { groups: DashboardGroup[]; titled: boolean }) {
  const { t, i18n } = useTranslation()
  const available = useCapabilityFilter()
  const zh = i18n.language.startsWith('zh')
  return visibleGroups(groups, available).map(group => {
    const rows = group.items.map(row => (
      <NavigationRow key={row.key} href={row.href} label={zh ? row.title.zh : t(row.title.en)} icon={row.icon} />
    ))
    return titled ? (
      <Section key={group.label.en} title={zh ? group.label.zh : t(group.label.en)}>
        <div className="dt-entry-stack">{rows}</div>
      </Section>
    ) : (
      <div key={group.label.en} className="dt-navigation-section dt-entry-stack">
        {rows}
      </div>
    )
  })
}

/** The workspace's materials. */
export function ResourcesNavigation() {
  const { t } = useTranslation()
  return (
    <>
      <OverviewRow href="/space" label={t('navigation.allResources')} icon={ResourcesShelfIcon} />
      <Shelf groups={DASHBOARD_GROUPS} titled />
    </>
  )
}

/** What travels with the account into every workspace. */
export function PersonalizationNavigation({ allowedSurfaces }: { allowedSurfaces: readonly string[] | null }) {
  const groups = PERSONALIZATION_GROUPS.map(group => ({
    ...group,
    items: group.items.filter(item => item.href !== '/agents' || navVisibleUnderPolicy(item.href, allowedSurfaces)),
  }))
  const { i18n } = useTranslation()
  const zh = i18n.language.startsWith('zh')
  return <>
    <Shelf groups={groups} titled={false} />
    <Section title={zh ? '我的记录' : translate('My activity')}>
      <div className="dt-entry-stack">
        <NavigationRow href="/settings/progress" label={zh ? '学习进度' : translate('Learning progress')} icon={History} />
        <NavigationRow href="/settings/usage" label={zh ? '用量统计' : translate('Usage statistics')} icon={ChartColumn} />
        <NavigationRow href="/settings/archive" label={zh ? '已归档的对话' : translate('Archived conversations')} icon={Archive} />
      </div>
    </Section>
  </>
}
