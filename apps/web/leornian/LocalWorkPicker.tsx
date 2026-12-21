"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useCardSubmission, type SubmitUserReply } from "@/hooks/use-card-submission";
import { chooseLocalWork } from "./local-works";

export function LocalWorkPicker({ operationId, onSubmit }: {
  operationId: string;
  onSubmit: SubmitUserReply;
}) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [choosing, setChoosing] = useState(false);
  const [error, setError] = useState("");
  const { submit, sending, failed } = useCardSubmission(onSubmit);
  const answer = (text: string) => submit({ text, answers: [{ questionId: operationId, text }] });

  async function choose(directory: boolean) {
    setChoosing(true);
    setError("");
    try {
      const path = await chooseLocalWork(directory);
      if (!path) return;
      // Only the device operation sees the absolute path. The chat carries the decision.
      const response = await fetch(`/leornian/v1/host/operations/${encodeURIComponent(operationId)}/selection`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path }),
      });
      if (!response.ok) throw Error((await response.json()).message || String(response.status));
      await answer("仅此一次");
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : String(problem));
    } finally {
      setChoosing(false);
    }
  }

  const option = "rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-muted disabled:opacity-50";
  return <fieldset disabled={choosing || sending} className="my-2 rounded-xl border border-border p-3">
    <legend className="px-1 text-sm">{zh ? "打开本地作品" : "Open local work"}</legend>
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className={option} onClick={() => void choose(true)}>
        {zh ? "选择文件夹" : "Choose folder"}
      </button>
      <button type="button" className={option} onClick={() => void choose(false)}>
        {zh ? "选择文件" : "Choose file"}
      </button>
      <button type="button" className="px-2 text-sm text-muted-foreground" onClick={() => void answer("拒绝")}>
        {zh ? "拒绝" : "Decline"}
      </button>
    </div>
    {(error || failed) && <p role="alert" className="mt-2 text-sm text-destructive">
      {error || (zh ? "选择尚未送达，请重试。" : "The selection was not delivered. Try again.")}
    </p>}
  </fieldset>;
}
