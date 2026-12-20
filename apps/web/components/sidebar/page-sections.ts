import { Briefcase, Layers, MessageCircle, type LucideIcon } from 'lucide-react'
import {
  HomeShelfIcon,
  LearningShelfIcon,
  PartnersShelfIcon,
  PersonalizationShelfIcon,
  ResourcesShelfIcon,
} from './ShelfIcons'
import {
  DASHBOARD_GROUPS,
  PERSONALIZATION_GROUPS,
  visibleGroups,
  type DashboardGroup,
} from '@/components/space/dashboard-groups'
import { bankHref, programmingLabels, studyHref, workbenchPages } from '@/leornian/programming-pages'
import { READING_HOME, READING_TOPICS } from '@/lib/learning-routes'
import { categoryForPath } from '@/lib/navigation'
import { navVisibleUnderPolicy } from './nav-entries'

export interface PageEntry {
  href: string
  label: string
  icon: LucideIcon
  /** Account-level: the same in every workspace, so no workspace is shown. */
  account?: boolean
}

export interface PageSection {
  id: 'home' | 'workbench' | 'bank' | 'resources' | 'partners' | 'personalization'
  label: string
  icon: LucideIcon
  /** Everything in it travels with the account rather than the workspace. */
  account?: boolean
  pages: PageEntry[]
}

/**
 * The sidebar's shelves as one page tree — the same entries, policy and
 * capability gates the shelves apply — so the page bar and the sidebar can
 * never disagree about where a page lives or what sits beside it.
 *
 * The first three shelves hold the workspace's content; partners and
 * personalization are the account's and look the same in every workspace.
 */
export function pageSections({
  t,
  zh,
  allowedSurfaces,
  isAvailable,
}: {
  t: (key: string) => string
  zh: boolean
  allowedSurfaces: readonly string[] | null
  isAvailable: ((name: string) => boolean) | null
}): PageSection[] {
  const chatAllowed = navVisibleUnderPolicy('/chat', allowedSurfaces)
  const language = zh ? 'zh' : 'en'
  const labels = programmingLabels(language)
  const shelf = (groups: DashboardGroup[]) =>
    visibleGroups(groups, isAvailable).flatMap(group =>
      group.items.map(item => ({ href: item.href, label: zh ? item.title.zh : t(item.title.en), icon: item.icon }))
    )
  const sections: PageSection[] = [
    {
      id: 'home',
      label: t('navigation.home'),
      icon: HomeShelfIcon,
      pages: chatAllowed ? [
        { href: studyHref, label: labels.study, icon: LearningShelfIcon },
        { href: '/chat', label: t('Chat'), icon: MessageCircle },
      ] : [],
    },
    {
      id: 'workbench',
      label: t('navigation.workspace'),
      icon: Briefcase,
      pages: workbenchPages(t, language, allowedSurfaces),
    },
    {
      id: 'bank',
      label: labels.bank,
      icon: Layers,
      pages: chatAllowed ? [{ href: bankHref, label: labels.bank, icon: Layers }] : [],
    },
    {
      id: 'resources',
      label: t('navigation.resources'),
      icon: ResourcesShelfIcon,
      pages: [{ href: '/space', label: t('navigation.allResources'), icon: ResourcesShelfIcon }, ...shelf(DASHBOARD_GROUPS)],
    },
    {
      id: 'partners',
      label: t('navigation.partners'),
      icon: PartnersShelfIcon,
      account: true,
      pages: [{ href: '/partners', label: t('Partners'), icon: MessageCircle }],
    },
    {
      id: 'personalization',
      label: t('navigation.personalization'),
      icon: PersonalizationShelfIcon,
      account: true,
      pages: shelf(PERSONALIZATION_GROUPS)
        .filter(page => page.href !== '/agents' || navVisibleUnderPolicy(page.href, allowedSurfaces)),
    },
  ]
  return sections.map(section =>
    section.account ? { ...section, pages: section.pages.map(page => ({ ...page, account: true })) } : section
  )
}

const OWN_HEADER = [
  /^\/learning\/reading\/(?!folders\/|materials$)[^/]+/,
  /^\/learning\/watching\//,
]

/**
 * The section and page a pathname belongs to: the feature page itself, or
 * the feature page a detail view (a conversation, a book, a path, a folder,
 * a partner) lives under.
 */
export function locatePage(pathname: string, sections: PageSection[]) {
  const path = pathname === READING_TOPICS ? READING_HOME : pathname
  for (const section of sections) {
    const page = section.pages.find(entry => entry.href === path)
    if (page) return { section, page, exact: true }
  }
  const owner = OWN_HEADER.some(pattern => pattern.test(path)) ? null : ownerOf(path, sections)
  return owner && { ...owner, exact: false }
}

/** The feature page a detail path lives under, by longest prefix. */
function ownerOf(pathname: string, sections: PageSection[], workspaceOnly = false) {
  let owner: { section: PageSection; page: PageEntry } | null = null
  for (const section of sections) {
    if (workspaceOnly && section.account) continue
    for (const page of section.pages) {
      if (pathname.startsWith(`${page.href}/`) && page.href.length > (owner?.page.href.length ?? 0))
        owner = { section, page }
    }
  }
  return owner
}

const EVERY_PAGE = pageSections({ t: key => key, zh: false, allowedSurfaces: null, isAvailable: () => true })

/**
 * Where a workspace switch lands: the same page, or the index page the
 * detail view lives under — the record itself belongs to the old workspace.
 */
export function switchDestination(pathname: string): string {
  // The account's own pages are the same on both sides of a switch.
  if (['partners', 'personalization'].includes(categoryForPath(pathname))) return pathname
  if (EVERY_PAGE.some(section => section.pages.some(page => page.href === pathname))) return pathname
  const owner = ownerOf(pathname, EVERY_PAGE, true)
  if (owner) return owner.page.href
  const section = pathname.split('/')[1]
  return section ? `/${section}` : '/chat'
}
