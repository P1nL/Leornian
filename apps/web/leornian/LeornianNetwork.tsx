"use client";

import { SettingRow, SettingSection } from "@/components/settings/shared";
import { ReadState, useCopy, useCourseRead } from "./CourseSettings";
import { PendingSetting } from "./SettingsRows";

export type ServiceStatus = { ready: boolean; course: string; frontend: string };

export function NetworkAddresses({ status }: { status: ServiceStatus }) {
  const c = useCopy();
  return <>
    <SettingRow title={c("前端地址", "Frontend address")} control={<code className="break-all text-xs">{status.frontend}</code>} />
    <SettingRow title={c("后端地址", "Backend address")} control={<code className="break-all text-xs">{status.course}</code>} />
  </>;
}

export function NetworkSettings({ status }: { status?: ServiceStatus }) {
  const c = useCopy();
  return <SettingSection title={c("网络与连接", "Network & connections")}>
    <PendingSetting title={c("网络代理", "Network proxy")} description={c("搜索渠道的代理可在对应提供方中设置。", "Search proxy settings are available on the corresponding provider.")} />
    <details className="dt-preferences-advanced">
      <summary>{c("高级网络设置", "Advanced network settings")}</summary>
      {status && <NetworkAddresses status={status} />}
      <p className="px-3 text-[13px] text-muted-foreground">{c("显示本次启动使用的地址。端口和跨域规则由启动配置管理。", "Active addresses for this session. Ports and cross-origin policies are set at startup.")}</p>
    </details>
  </SettingSection>;
}

export function LeornianNetwork() {
  const read = useCourseRead<ServiceStatus>("/service-status");
  return read.data ? <NetworkSettings status={read.data} /> : <ReadState {...read} />;
}
