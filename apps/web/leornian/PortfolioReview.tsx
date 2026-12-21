"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { selectClass } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import type { components } from "@leornian/api-contracts";
import type { CourseOutline } from "./study-contract";
import type { programmingLabels } from "./programming-pages";
import { LoadProgress } from "./LoadProgress";
import { useCourseRead } from "./useCourseRead";
import styles from "./CoursePortfolio.module.css";

type Review = components["schemas"]["PortfolioReview"];
type Props = {
  versionId: string;
  latest: boolean;
  project?: boolean;
  localSnapshot?: boolean;
  execution?: string;
  outline: CourseOutline;
  labels: ReturnType<typeof programmingLabels>["routeOutline"]["portfolio"];
};

export function PortfolioReview({ versionId, latest, outline, labels, project, localSnapshot, execution }: Props) {
  const { i18n } = useTranslation();
  const [level, setLevel] = useState<Review["level"]>("stage");
  const [sending, setSending] = useState(false);
  const path = `/v1/portfolio/versions/${encodeURIComponent(versionId)}/review`;
  const { data: review, error, reload, update } = useCourseRead<Review | null>(`${path}?level=${level}`);
  const pending = review?.status === "queued" || review?.status === "running";
  useEffect(() => {
    if (!pending || error) return;
    const timer = window.setTimeout(reload, 2500);
    return () => window.clearTimeout(timer);
  }, [pending, error, reload, review]);

  async function submit() {
    setSending(true);
    try {
      const response = await fetch(`/leornian${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ level }),
      });
      if (response.status >= 400 && response.status < 500) {
        const problem = await response.json();
        update({ error: problem.message || labels.reviewError });
        return;
      }
      if (!response.ok) throw Error();
      update({ data: await response.json() });
    } catch {
      update({ error: labels.reviewError });
    } finally {
      setSending(false);
    }
  }

  const newReceipt = execution && review && !pending && review.status !== "blocked_unknown"
    && review.execution_command_id !== execution;
  const canSubmit = latest && (review === null || review?.status === "failed" || review?.status === "cancelled" || newReceipt);
  return <section className={`${styles.review} space-y-3`}>
    <h3 className="font-medium">{labels.review}</h3>
    <label className="block">{labels.level}
      <select className={`${selectClass} mt-1`} value={level} disabled={sending}
        onChange={event => {
          setLevel(event.currentTarget.value as Review["level"]);
        }}>
        <option value="stage">{labels.stage}</option>
        <option value="course">{labels.course}</option>
      </select>
    </label>
    {error ? <p role="alert">{error} <button className="underline" onClick={reload}>{labels.retry}</button></p>
      : review === undefined ? <LoadProgress label={labels.readReview} /> : <>
      {review ? <>
        <p role="status" className="font-medium">{labels.statuses[review.status]}
          {review.model && <span className="font-normal text-muted-foreground"> · {review.model}</span>}
        </p>
        {review.error_code && <p className="text-xs text-muted-foreground">{review.error_code}</p>}
        {review.summary && <p>{review.summary}</p>}
        {review.checks.map((check, index) => <div className={styles.finding} key={index}>
          <p>{labels.verdicts[check.verdict]} · {check.competency}</p>
          <p>{outline.points.find(point => point.id === check.node_key)?.name ?? check.node_key} · {check.criterion}</p>
          {check.evidence && <p>{labels.evidence} · {check.source_file && `${check.source_file}:${check.source_line} · `}{check.evidence}</p>}
          {check.feedback && <p>{labels.feedback} · {check.feedback}</p>}
        </div>)}
        {review.next_step && <p>{labels.next} · {review.next_step}</p>}
        <p className="text-xs text-muted-foreground">{labels.note}</p>
      </> : !latest && <p>{labels.missing}</p>}
      {canSubmit && <>
        <p className="text-xs text-muted-foreground">{labels.disclosure}</p>
        {localSnapshot && <p className="text-xs text-muted-foreground">
          {i18n.language.startsWith("zh")
            ? "评阅使用本版快照中保存的文件，磁盘上的后续修改需另存新版。"
            : "Review uses the files saved in this snapshot. Save a new version to include later edits."}
        </p>}
        {project && <p className="text-xs text-muted-foreground">{labels.project.disclosure}</p>}
        <Button size="sm" variant="secondary" loading={sending} onClick={() => void submit()}>
          {sending ? labels.sending : labels.submit}
        </Button>
      </>}
    </>}
  </section>;
}
