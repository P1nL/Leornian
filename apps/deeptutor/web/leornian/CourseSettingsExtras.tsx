"use client";

import { useState } from "react";
import { useSettingsAccess } from "@/features/settings/navigation/SettingsAccessProvider";
import { visibleSettingsPages } from "@/features/settings/navigation/settings-pages";
import { useCourseRead, ReadState, useCopy } from "./CourseSettings";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { inputClass, selectClass, SettingRow, SettingSection } from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";
import { pageActionClass } from "@/components/layout/FeaturePage";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import type { components } from "./shared/course-contracts";

type S = components["schemas"];

function CourseFeatures() {
  const c = useCopy(),
    read = useCourseRead<Record<string, boolean>>("/v1/course-capabilities");
  const [busy, setBusy] = useState(false),
    [message, setMessage] = useState(""),
    [error, setError] = useState("");
  async function set(key: string, enabled: boolean) {
    setBusy(true);
    setMessage("");
    setError("");
    try {
      const r = await fetch(`/leornian/v1/course-capabilities/${key}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled }),
      });
      if (!r.ok) throw Error((await r.json()).message || `HTTP ${r.status}`);
      setMessage(c("已保存。", "Saved."));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      read.reload();
      setBusy(false);
    }
  }
  return (
    <SettingSection
      title={c("教学方式", "Teaching interactions")}
      description={c(
        "选择新教学回合可使用的交互。已经发布的讲解与练习保留。",
        "Choose which interactions new teaching turns can offer. Published materials and practice stay available.",
      )}
    >
      {!read.data ? (
        <ReadState {...read} />
      ) : (
        [
          ["hints", c("分步提示", "Guided hints")],
          ["demonstrations", c("可播放演示", "Playable demonstrations")],
          ["practice", c("交互练习", "Interactive practice")],
          ["examples", c("可运行示例", "Runnable examples")],
        ].map(([key, title]) => (
          <SettingRow
            key={key}
            title={title}
            control={
              <Toggle
                label={title}
                disabled={busy}
                checked={!!read.data![key]}
                onChange={(value) => void set(key, value)}
              />
            }
          />
        ))
      )}
      {message && (
        <p role="status" className="text-xs text-muted-foreground">
          {message}
        </p>
      )}
      {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    </SettingSection>
  );
}

function CourseDirectory({ transfer }: { transfer: boolean }) {
  const c = useCopy(),
    read = useCourseRead<S["CourseConversation"][]>("/v1/course-conversations");
  const [busy, setBusy] = useState(false),
    [notice, setNotice] = useState(""),
    [error, setError] = useState("");
  const [file, setFile] = useState<S["CourseTranscript"] | null>(null);
  const [query, setQuery] = useState("");
  const [archivedOnly, setArchivedOnly] = useState(!transfer);
  const visible = read.data?.filter(row => (!archivedOnly || row.archived) &&
    row.title.toLowerCase().includes(query.trim().toLowerCase()));
  async function change(path: string, method: string, body?: unknown) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const r = await fetch("/leornian" + path, {
        method,
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      const value = await r.json();
      if (!r.ok) throw Error(value.message || `HTTP ${r.status}`);
      if (body) setFile(null);
      setNotice(
        body
          ? `${c("已导入笔记", "Imported notes")}: ${value.note_ids.length}`
          : c("已保存。", "Saved."),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      read.reload();
      setBusy(false);
    }
  }
  return (
    <SettingSection
      title={
        transfer
          ? c("课程对话导入与导出", "Transfer course transcripts")
          : c("课程会话", "Course conversations")
      }
      description={
        transfer
          ? c(
              "导出的 JSON 保留已发布对话和节点来源。导入文件会创建个人笔记，保留原来的路线和考核记录。",
              "Export published dialogue and node references as JSON. Import a transcript as personal notes; course and assessment records stay with the original course.",
            )
          : c(
              "归档后会话从课程选择器收起。恢复后可从原节点继续。",
              "Archiving hides a conversation from the course picker. Restore it to continue at its original node.",
            )
      }
    >
      {!read.data ? (
        <ReadState {...read} />
      ) : (
        <>
          {transfer && (
            <SettingRow
              title={c("将对话导入个人笔记", "Import transcript as notes")}
              control={
                <div className="flex max-w-full flex-wrap items-center gap-2">
                  <input
                    type="file"
                    accept=".json,application/json"
                    aria-label={c(
                      "选择课程对话 JSON",
                      "Choose a course transcript JSON",
                    )}
                    disabled={busy}
                    onChange={async (e) => {
                      const f = e.target.files?.[0];
                      e.target.value = "";
                      setFile(null);
                      setError("");
                      setNotice("");
                      if (!f) return;
                      try {
                        if (f.size > 20_000_000)
                          throw Error(
                            c(
                              "单个导入文件上限为 20 MB。",
                              "The import limit is 20 MB per file.",
                            ),
                          );
                        const v = JSON.parse(await f.text());
                        if (
                          v?.format !== "leornian.course-transcript.v1" ||
                          typeof v.title !== "string" ||
                          !Array.isArray(v.turns)
                        )
                          throw Error(
                            c(
                              "请使用导出的课程对话 JSON。",
                              "Choose an exported course transcript.",
                            ),
                          );
                        setFile(v);
                      } catch (err) {
                        setError(
                          err instanceof Error ? err.message : String(err),
                        );
                      }
                    }}
                  />
                  {file && (
                    <Button
                      size="sm"
                      disabled={busy}
                      onClick={() =>
                        void change(
                          "/v1/course-transcripts/import",
                          "POST",
                          file,
                        )
                      }
                    >
                      {c("导入", "Import")} · {file.title} ({file.turns.length})
                    </Button>
                  )}
                </div>
              }
            />
          )}
          <div className="my-3 flex flex-wrap gap-2">
            <input className={`${inputClass} min-w-40 flex-1`} type="search"
              aria-label={c("搜索课程会话", "Search course conversations")} placeholder={c("搜索课程会话…", "Search course conversations…")}
              value={query} onChange={event => setQuery(event.target.value)} />
            {!transfer && <select className={`${selectClass} sm:max-w-44`} aria-label={c("课程归档状态", "Course archive status")}
              value={archivedOnly ? "archived" : "all"} onChange={event => setArchivedOnly(event.target.value === "archived")}>
              <option value="archived">{c("仅已归档", "Archived only")}</option>
              <option value="all">{c("全部课程会话", "All course conversations")}</option>
            </select>}
          </div>
          {!visible?.length && (
            <p className="text-sm text-muted-foreground">
              {c(
                "没有匹配的课程会话。",
                "No matching course conversations.",
              )}
            </p>
          )}
          {visible?.map((row) => (
            <SettingRow
              key={row.id}
              title={row.title}
              description={
                row.archived
                  ? c("已归档", "Archived")
                  : c("在课程列表中", "In course list")
              }
              control={
                transfer ? (
                  <a
                    download
                    className={pageActionClass("secondary")}
                    href={`/leornian/v1/course-conversations/${row.id}/transcript`}
                  >
                    {c("导出对话", "Export transcript")}
                  </a>
                ) : (
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busy}
                    onClick={() =>
                      void change(
                        `/v1/conversations/${row.id}/recent-entry`,
                        row.archived ? "PUT" : "DELETE",
                      )
                    }
                  >
                    {row.archived ? c("恢复", "Restore") : c("归档", "Archive")}
                  </Button>
                )
              }
            />
          ))}
        </>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    </SettingSection>
  );
}

export function CourseSettingsExtras({ section }: { section: string }) {
  const access = useSettingsAccess(), scope = useActiveWorkspaceId();
  if (
    !access.resolved ||
    !visibleSettingsPages(access).some((p) => p.key === section)
  )
    return null;
  if (section === "data-migration" || section === "archive")
    return (
      <CourseDirectory key={`${scope}:${section}`} transfer={section === "data-migration"} />
    );
  if (section === "capabilities") return <CourseFeatures key={scope} />;
  return null;
}
