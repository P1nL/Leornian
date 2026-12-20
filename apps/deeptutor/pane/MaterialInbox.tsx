import { Bell, BellRing, ChevronRight, FileText, RefreshCw } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { components } from "@leornian/api-contracts";
import NativeUpdates, { type MaterialInboxDisplay } from "../../librechat/NativeMaterialUpdates";
import { nativeRequest } from "../../librechat/native-client.mjs";
import { Button, EmptyState, StatusChip } from "./dt-ui";
import { CoursePageReady } from "./CoursePageReady";

type Notification = components["schemas"]["Notification"];
export function materialInboxQuery(actorId: string) {
  return {
    queryKey: ["material-inbox", actorId],
    queryFn: ({ signal }: { signal?: AbortSignal }): Promise<Notification[]> =>
      nativeRequest("/v1/notifications?limit=20", { signal }),
    staleTime: Infinity,
    retry: false,
  };
}

const display: MaterialInboxDisplay = {
  toolbar: ({ count, loading, disabled, refresh }) => <div className="course-section-bar">
    <div><h2>更新记录</h2>{count > 0 && <StatusChip>{count}</StatusChip>}</div>
    <Button size="sm" variant="ghost" icon={<RefreshCw size={14} />} loading={loading}
      disabled={disabled} onClick={refresh}>重新读取更新</Button>
  </div>,
  empty: <EmptyState className="course-empty" icon={<Bell size={20} />}
    title="暂无教材更新" description="已绑定的教材有新版本可用时，会在这里显示受影响的路线和课时。" />,
  item: ({ item, title, stateLabel, selected, disabled, open }) => <article className="course-update-row" data-selected={selected}>
    <span className="course-row-icon" aria-hidden>{item.state === "unread" ? <BellRing size={17} /> : <FileText size={17} />}</span>
    <div className="course-row-copy">
      <h3>{title}</h3>
      <p>版本 {item.payload.baseline_revision} → {item.payload.candidate_revision}{item.payload.node_key && ` · ${item.payload.node_key}`}</p>
    </div>
    <StatusChip tone={item.state === "unread" ? "info" : item.state === "accepted" ? "success" : "neutral"}>{stateLabel}</StatusChip>
    <Button size="sm" variant="ghost" disabled={disabled} onClick={open} aria-expanded={selected} aria-label="查看更新详情">
      查看详情 <ChevronRight aria-hidden size={14} />
    </Button>
  </article>,
};

export default function MaterialInbox({ actorId }: { actorId: string }) {
  const client = useQueryClient(), options = materialInboxQuery(actorId);
  const inbox = useQuery<Notification[], Error>(options);
  return <div className="course-inbox"><CoursePageReady ready={inbox.data !== undefined || inbox.isError} /><NativeUpdates display={display} readback={{
    rows: inbox.data,
    fetching: inbox.isFetching,
    error: inbox.error,
    async refresh() { await inbox.refetch({ throwOnError: true }); },
    replace(row) {
      client.setQueryData<Notification[]>(options.queryKey, previous =>
        previous?.map(item => item.id === row.id ? row : item));
    },
  }} /></div>;
}
