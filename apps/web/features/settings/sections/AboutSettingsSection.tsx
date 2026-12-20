"use client";

import { translate } from "@/i18n/label";
import Image from "next/image";
import Link from "next/link";
import { useTranslation } from "react-i18next";
import { pageActionClass } from "@/components/layout/FeaturePage";
import { SettingRow, SettingSection, SettingsPageHeader } from "@/components/settings/shared";
import { normalizeVersionTag } from "@/lib/version";

export default function AboutSettingsSection() {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const version = normalizeVersionTag(process.env.NEXT_PUBLIC_APP_VERSION);

  return (
    <div data-tour="tour-about" className="pb-8">
      <SettingsPageHeader title={t("About")} description={t("about.leornianDescription")} />
      <section data-setting-title={zh ? "版本信息" : translate("Version information")} className="relative mb-10 overflow-hidden border-y border-[var(--border)]/60 py-7">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-12 -top-16 h-40 w-40 rounded-full border-[28px] border-[var(--foreground)]/[0.025]"
        />
        <div className="relative flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <Image src="/brand/leornian-brand.jpg" alt="" width={96} height={96} className="rounded-lg" />
            <div>
              <div className="mb-2 flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.16em] text-[var(--muted-foreground)]">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                {t("Running version")}
              </div>
              <p className="font-serif text-[38px] font-semibold leading-none tracking-[-0.035em]">
                Leornian{version && ` ${version}`}
              </p>
            </div>
          </div>
          <Link className={pageActionClass("secondary")} href="/settings/status">
            {t("Runtime status")}
          </Link>
        </div>
      </section>
      <SettingSection title={zh ? "开源项目与致谢" : translate("Open source credits")}>
        <SettingRow title="DeepTutor" description={t("about.deeptutorAttribution")} control={null} />
        <SettingRow title="LibreChat" description={t("about.librechatAttribution")} control={null} />
      </SettingSection>
    </div>
  );
}
