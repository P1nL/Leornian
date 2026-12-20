"use client";

import { useState } from "react";
import { AssignmentDisclosure, TaskModelsWorkspace } from "@/components/settings/TaskModelsWorkspace";
import { AssignmentPicker, assignmentRow, type AssignmentOption } from "@/components/settings/AssignmentPicker";
import { useSettingsAccess } from "@/features/settings/navigation/SettingsAccessProvider";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { modelProvider } from "@/lib/provider-registry";
import { assignService, serviceOptions } from "./service-options";
import { useCopy } from "./CourseSettings";
import MaterialAssignments from "./MaterialAssignments";
import { availableSettings } from "./settings-groups";
import { useSettingsSectionAddress } from "./settings-location";

const services = [
  ["search", "search", "联网搜索", "Web search"],
  ["tts", "voice", "语音合成", "Text to speech"],
  ["stt", "voice", "语音识别", "Speech to text"],
  ["imagegen", "multimodal", "图片生成", "Image generation"],
  ["videogen", "multimodal", "视频生成", "Video generation"],
] as const;

function ServiceDefault({ item }: { item: typeof services[number] }) {
  const [service, , chinese, english] = item;
  const c = useCopy(), title = c(chinese, english);
  const { draft, mutateCatalog, applying, saving, connectionTargets, providers } = useSettings();
  const bucket = draft.services[service];
  const choices = serviceOptions(draft, service, connectionTargets, providers);
  const options: AssignmentOption[] = [...choices];
  const active = choices.find(row => row.profile && row.profile.id === bucket.active_profile_id &&
    (!row.model || row.model.id === bucket.active_model_id));
  const missing = !!bucket.active_profile_id && !active;
  if (missing) {
    const profile = bucket.profiles.find(row => row.id === bucket.active_profile_id);
    const model = profile?.models.find(row => row.id === bucket.active_model_id);
    options.unshift({
      key: "unavailable", source: profile && modelProvider(draft, service, profile, model), disabled: true,
      name: [model?.name || model?.model || profile?.display_name, c("不可用", "Unavailable")].filter(Boolean).join(" · "),
    });
  }
  return <div data-setting-title={title} data-tour={`tour-nav-${service}`} className={assignmentRow}>
    <span className="text-sm font-medium">{title}</span>
    <AssignmentPicker title={title} service={service} options={options} disabled={applying || saving}
      value={active?.key ?? (missing ? "unavailable" : "")} onChange={key => {
        const choice = choices.find(row => row.key === key);
        if (choice && choice !== active) mutateCatalog(next => assignService(next, service, choice, connectionTargets, providers));
      }} />
  </div>;
}

export default function ModelServices() {
  const c = useCopy(), access = useSettingsAccess();
  const { catalogEditable } = useSettings();
  const address = useSettingsSectionAddress();
  const params = new URLSearchParams(address?.search);
  const [showOthers, setShowOthers] = useState(params.get("services") === "1");
  const pages = availableSettings(access).groups.find(group => group.key === "services")?.details ?? [];
  const others = services.filter(([, page]) => pages.includes(page));
  return <>
    <TaskModelsWorkspace />
    {catalogEditable && pages.includes("embedding") && <div data-tour="tour-nav-embedding">
      <MaterialAssignments />
    </div>}
    {catalogEditable && others.length > 0 && <AssignmentDisclosure
      title={c("搜索、语音、图片与视频", "Search, speech, images and video")}
      open={showOthers} toggle={() => setShowOthers(!showOthers)}>
      {() => others.map(item => <ServiceDefault key={item[0]} item={item} />)}
    </AssignmentDisclosure>}
  </>;
}
