"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { SettingsPageHeader } from "@/components/settings/shared";
import { listLearningRecords, type LearningRecords } from "@/lib/learning-records-api";
import { listReadingLibraryMaterials } from "@/lib/reading-workspace-api";
import { CourseProgressPanel } from "./CourseSettings";

export default function SettingsLearningProgress() {
  const { t } = useTranslation();
  const [records, setRecords] = useState<LearningRecords | null>(null);
  const [titles, setTitles] = useState<Record<string, string>>({});
  const [error, setError] = useState(false);
  useEffect(() => {
    let live = true;
    void listLearningRecords().then(value => { if (live) setRecords(value); }).catch(() => { if (live) setError(true); });
    void listReadingLibraryMaterials().then(({ materials }) => {
      if (live) setTitles(Object.fromEntries(materials.map(material => [material.material_id, material.title])));
    }).catch(() => undefined);
    return () => { live = false; };
  }, []);

  const progress = records?.progress ?? [];
  const activities = records?.activities ?? [];
  return <>
    <SettingsPageHeader title={t("Learning progress")} description={t("Review your own reading and learning activity.")} />
    <CourseProgressPanel />
    <h2 className="mt-8 text-base font-semibold">{t("Reading progress")}</h2>
    {error ? <p className="mt-8 text-sm text-red-600">{t("Unable to load learning progress")}</p>
      : !records ? <p className="mt-8 text-sm text-muted-foreground">{t("Loading progress")}</p>
      : progress.length === 0 && activities.length === 0 ? <p className="mt-8 text-sm text-muted-foreground">{t("No learning activity yet")}</p>
      : <>
        <div className="mt-6 grid grid-cols-2 gap-3">
          <div className="rounded-md border border-border p-4">
            <span className="block text-xs text-muted-foreground">{t("Materials")}</span>
            <strong className="mt-1 block text-xl">{progress.length}</strong>
          </div>
          <div className="rounded-md border border-border p-4">
            <span className="block text-xs text-muted-foreground">{t("Recent learning actions")}</span>
            <strong className="mt-1 block text-xl">{activities.length}</strong>
          </div>
        </div>
        {progress.length === 0 ? <p className="mt-3 text-sm text-muted-foreground">{t("No reading progress yet")}</p>
          : <ul className="mt-3 grid gap-3">{progress.map(record => {
            const percent = Math.round(record.furthest_percentage * 100);
            return <li key={record.material_id} className="rounded-md border border-border p-4">
              <div className="flex items-center justify-between gap-5">
                <span className="min-w-0 truncate font-medium">{titles[record.material_id] || record.material_id}</span>
                <span className="text-xs text-muted-foreground">{percent}%</span>
              </div>
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-border"
                role="progressbar" aria-valuenow={percent} aria-label={t("Furthest reading progress")}>
                <div className="h-full rounded-full bg-primary" style={{ width: `${Math.min(100, Math.max(0, percent))}%` }} />
              </div>
            </li>;
          })}</ul>}
        <section className="mt-6">
          <h2 className="text-sm font-semibold">{t("Recent learning actions")}</h2>
          {activities.length === 0 ? <p className="mt-3 text-sm text-muted-foreground">{t("No learning actions yet")}</p>
            : <ul className="mt-3 grid gap-3">{activities.map(record => <li key={record.activity_id}
              className="rounded-md border border-border p-4">
              <span className="block text-sm font-medium">{record.action} · {record.extension_id} · {t("Locator")} {record.locator}</span>
              <span className="mt-1 block text-xs text-muted-foreground">{record.created_at}</span>
            </li>)}</ul>}
        </section>
      </>}
  </>;
}
