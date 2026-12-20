import { describe, expect, it } from 'vitest'
import { locatePage, pageSections, switchDestination } from '@/components/sidebar/page-sections'

const sections = (allowedSurfaces: string[] | null = null) =>
  pageSections({ t: key => key, zh: false, allowedSurfaces, isAvailable: () => false })

describe('page sections', () => {
  it('uses the same compact page bar for the reading library and its topics tab', () => {
    const pages = sections()
    const home = locatePage('/learning/reading', pages)
    expect(home?.exact).toBe(true)
    expect(locatePage('/learning/reading/topics', pages)).toEqual(home)
    expect(locatePage('/learning/reading/folders/f1', pages)?.exact).toBe(false)
  })

  it('places each index page in the shelf the sidebar shows it under', () => {
    expect(locatePage('/space/journal', sections())?.section.id).toBe('resources')
    expect(locatePage('/programming/study', sections())?.section.id).toBe('home')
    expect(locatePage('/programming/bank', sections())?.section.id).toBe('bank')
    expect(locatePage('/programming/notifications', sections())?.section.id).toBe('workbench')
    expect(locatePage('/kanban', sections())?.section.id).toBe('workbench')
    // Account-level pages are the same in every workspace, so show no workspace.
    expect(locatePage('/partners', sections())?.page.account).toBe(true)
    expect(locatePage('/memory', sections())?.page.account).toBe(true)
    expect(locatePage('/kanban', sections())?.page.account).toBeUndefined()
    expect(locatePage('/space', sections())?.page.account).toBeUndefined()
  })

  it('places workspace detail views under their index page', () => {
    expect(locatePage('/co-writer/doc', sections())).toMatchObject({ page: { href: '/co-writer' }, exact: false })
    expect(locatePage('/learning/books/b1/pages/p1', sections())).toBeNull()
    expect(locatePage('/learning/practice', sections())).toBeNull()
    expect(locatePage('/learning/reading/folders/f1', sections())?.page.href).toBe('/learning/reading')
    expect(locatePage('/notebooks/abc', sections())?.page.href).toBe('/notebooks')
  })

  it('locates conversations, study sessions and account detail views too', () => {
    expect(locatePage('/chat', sections())?.page.href).toBe('/chat')
    expect(locatePage('/chat/s1', sections())?.page.href).toBe('/chat')
    expect(locatePage('/programming/study', sections())?.page.href).toBe('/programming/study')
    expect(locatePage('/partners/frank', sections())?.page.href).toBe('/partners')
    expect(locatePage('/memory/l1', sections())?.page.href).toBe('/memory')
  })

  it('leaves views that draw the crumbs in their own toolbar alone', () => {

    expect(locatePage('/learning/reading/rw_1', sections())).toBeNull()
  })

  it('switches workspace onto the same page, or the list a record lives in', () => {
    expect(switchDestination('/programming/bank')).toBe('/programming/bank')
    expect(switchDestination('/learning/reading/rw_1/sessions/s1')).toBe('/learning/reading')
    expect(switchDestination('/chat/s1')).toBe('/chat')
    // The account's pages look the same from every workspace.
    expect(switchDestination('/partners/frank')).toBe('/partners/frank')
    expect(switchDestination('/space/skills')).toBe('/space/skills')
  })

  it('splits the shelves into workspace content and the account', () => {
    expect(sections().map(section => [section.id, Boolean(section.account)])).toEqual([
      ['home', false],
      ['workbench', false],
      ['bank', false],
      ['resources', false],
      ['partners', true],
      ['personalization', true],
    ])
    const personalization = sections().find(section => section.id === 'personalization')!
    expect(personalization.pages.map(page => page.href)).not.toContain('/personalization')
    expect(personalization.pages.map(page => page.href)).toContain('/agents')
    expect(sections().find(section => section.id === 'home')!.pages.map(page => page.href)).not.toContain('/agents')
    expect(locatePage('/space/personas', sections())?.page.account).toBe(true)
  })

  it('applies the same gates as the sidebar shelves', () => {
    expect(locatePage('/programming/study', sections(['reading']))).toBeNull()
    expect(locatePage('/programming/bank', sections(['reading']))).toBeNull()
    expect(locatePage('/learning/reading', sections(['reading']))?.section.id).toBe('workbench')
    // Capability-gated resources stay hidden until the backend registers them.
    const resources = sections().find(section => section.id === 'resources')!
    expect(resources.pages.some(page => page.href === '/whisper')).toBe(false)
  })
})
