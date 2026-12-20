import { act, render, screen } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { LayoutSidebarShell } from '@/features/ui-layout/slots'
import { useCapabilityLabel, useUiLayoutLabel } from '@/features/ui-layout/tokens'
import { applyExtensionPayload } from '@/lib/settings-extensions'
import { UI_LAYOUT_STORAGE_KEY, writeStoredUiLayout } from '@/lib/ui-layout'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('@/leornian/ProductSidebar', () => ({ ProductSidebar: () => <nav>product sidebar</nav> }))

beforeEach(() => {
  localStorage.clear()
  document.documentElement.removeAttribute('data-ui-layout')
})

function Labels() {
  const space = useUiLayoutLabel('space')
  const capabilityLabel = useCapabilityLabel()
  return (
    <p>
      {[space, capabilityLabel({ value: '', label: 'Chat' }), capabilityLabel({ value: 'deep_solve', label: 'Deep Solve' })].join(' / ')}
    </p>
  )
}

it('keeps modern tokens and sidebar even when a legacy client requests classic', () => {
  render(<><LayoutSidebarShell /><Labels /></>)
  expect(screen.getByText('product sidebar')).toBeInTheDocument()
  expect(screen.getByText('navigation.resources / Auto / Deep Solve')).toBeInTheDocument()

  act(() => writeStoredUiLayout('classic'))

  expect(screen.getByText('product sidebar')).toBeInTheDocument()
  expect(screen.getByText('navigation.resources / Auto / Deep Solve')).toBeInTheDocument()
  expect(document.documentElement).toHaveAttribute('data-ui-layout', 'modern')
})

it('ignores obsolete layout and guardian settings from saved drafts', async () => {
  await applyExtensionPayload('ui-layout', 'classic')
  await applyExtensionPayload('ui-layout', 'retro')
  await applyExtensionPayload('guardian:materials:previous', [])
  expect(localStorage.getItem(UI_LAYOUT_STORAGE_KEY)).toBeNull()
})
