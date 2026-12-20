const reexportSettingsRoute = 'export { ProductSettingsRoute as default } from "@/leornian/ProductSettings";\n';
const sectionAddressImport = 'import { useSettingsSectionAddress } from "@/leornian/settings-location";';
const querySourceEdit = [
  /new URLSearchParams\(window\.location\.search\)/g,
  "new URLSearchParams(sectionAddress?.search ?? window.location.search)",
];
const editorQueryWrite = [
  "    window.history.replaceState(",
  "    if (sectionAddress) return sectionAddress.replaceSearch(query);\n    window.history.replaceState(",
];

export const settingsDrawerPatches = {
  "app/layout.tsx": [
    ['import ThemeScript', 'import { SettingsDrawerHost } from "@/leornian/SettingsDrawerHost";\nimport ThemeScript'],
    ['<I18nClientBridge>{children}</I18nClientBridge>',
      '<I18nClientBridge><SettingsDrawerHost>{children}</SettingsDrawerHost></I18nClientBridge>'],
  ],
  "app/(settings)/settings/layout.tsx": [
    [/^[\s\S]+$/, 'export default function SettingsLayout({ children }: { children: React.ReactNode }) {\n  return children;\n}\n'],
  ],
  "app/(settings)/settings/page.tsx": [[/^[\s\S]+$/, reexportSettingsRoute]],
  "app/(settings)/settings/[section]/page.tsx": [[/^[\s\S]+$/, reexportSettingsRoute]],
  "app/(utility)/settings/progress/page.tsx": [[/^[\s\S]+$/, reexportSettingsRoute]],
  "components/settings/SettingsNav.tsx": [
    ["{ onNavigate }: { onNavigate?: () => void }", "{ activeSection, onNavigate }: { activeSection?: string; onNavigate?: () => void }"],
    ["const currentKey = pathname.split('/')[2] || 'general'", "const currentKey = activeSection ?? (pathname.split('/')[2] || 'general')"],
    ["                        scroll={false}", "                        scroll={false}\n                        prefetch={false}"],
  ],
  "components/settings/SettingsPageContent.tsx": [
    ['const PAGES: Record', 'const Progress = dynamic(() => import("@/leornian/SettingsLearningProgress"), { loading });\n\nconst PAGES: Record'],
    ['  general: General,', '  general: General,\n  progress: Progress,'],
  ],
  "components/settings/SettingsTourOverlay.tsx": [
    ['import { usePathname }', 'import { useSettingsLocation } from "@/leornian/settings-location";\nimport { usePathname }'],
    ['  const pathname = usePathname();', '  const route = usePathname();\n  const settingsLocation = useSettingsLocation();\n  const pathname = settingsLocation ? `/settings/${settingsLocation.target.key}` : route;'],
  ],
  "features/settings/store/SettingsStore.tsx": [
    ['import { useRouter }', 'import { useSettingsLocation } from "@/leornian/settings-location";\nimport { useRouter }'],
    ['  const router = useRouter();', '  const router = useRouter();\n  const navigateSettings = useSettingsLocation()?.navigate ?? router.push;'],
    ['        router.push(\n          `${incomplete.page.path}', '        navigateSettings(\n          `${incomplete.page.path}'],
    ['    router,\n    t,\n  ]);', '    navigateSettings,\n    t,\n  ]);'],
    ['    router.push(step.route);\n  }, [tourStepIndex, router]);', '    navigateSettings(step.route);\n  }, [tourStepIndex, navigateSettings]);'],
  ],
  "components/settings/ProviderServices.tsx": [
    ["import { useEffect, useState }", `${sectionAddressImport}\nimport { useEffect, useState }`],
    ["  const [course, setCourse]", "  const sectionAddress = useSettingsSectionAddress();\n  const [course, setCourse]"],
    querySourceEdit,
  ],
  "components/settings/ProvidersWorkspace.tsx": [
    ['import { scrollToSettingsElement }', sectionAddressImport + '\nimport { scrollToSettingsElement }'],
    ["export function ProvidersWorkspace() {", "export function ProvidersWorkspace() {\n  const sectionAddress = useSettingsSectionAddress();"],
    [...querySourceEdit, 2],
    editorQueryWrite,
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ['import { scrollToSettingsElement }', sectionAddressImport + '\nimport { scrollToSettingsElement }'],
    ['  const restoredPage =', '  const sectionAddress = useSettingsSectionAddress();\n  const restoredPage ='],
    [...querySourceEdit, 3],
    editorQueryWrite,
  ],
  "components/settings/ServiceConfigEditor.tsx": [
    ['import { useTranslation }', sectionAddressImport + '\nimport { useTranslation }'],
    ['  const deepLinkHandled =', '  const sectionAddress = useSettingsSectionAddress();\n  const deepLinkHandled ='],
    querySourceEdit,
    ['    window.history.replaceState(null, "", window.location.pathname);',
      '    if (sectionAddress) sectionAddress.replaceSearch("");\n    else window.history.replaceState(null, "", window.location.pathname);'],
  ],
  "features/settings/sections/UsageSettingsSection.tsx": [
    ["import { useRouter, useSearchParams }", sectionAddressImport + "\nimport { useRouter, useSearchParams }"],
    ["  const search = useSearchParams()", "  const sectionAddress = useSettingsSectionAddress()\n  const routeSearch = useSearchParams()\n  const search = sectionAddress ? new URLSearchParams(sectionAddress.search) : routeSearch"],
    ["    router.push(`/settings/usage?${query}`, { scroll: false })",
      "    if (sectionAddress) sectionAddress.replaceSearch(query.toString())\n    else router.push(`/settings/usage?${query}`, { scroll: false })"],
    ["    router.push(query.size ? `/settings/usage?${query}` : '/settings/usage', { scroll: false })",
      "    if (sectionAddress) sectionAddress.replaceSearch(query.toString())\n    else router.push(query.size ? `/settings/usage?${query}` : '/settings/usage', { scroll: false })"],
  ],
};
