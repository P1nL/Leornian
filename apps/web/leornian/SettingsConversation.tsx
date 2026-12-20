"use client";

import { useState, type Dispatch, type SetStateAction } from "react";
import { inputClass, SettingRow, SettingSection } from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { LanguageSetting } from "./SettingsPreferences";
import { useCopy } from "./CourseSettings";
import { LoadProgress } from "./LoadProgress";
import { useStarterVisibility } from "./starter-visibility";

type Suggestions = { ask_hint_enabled: boolean; trace_count: number };

export function ConversationOptions({ draft, setDraft, loading, error, bounds }: {
  draft: Suggestions | null;
  setDraft: Dispatch<SetStateAction<Suggestions | null>>;
  loading: boolean;
  error: string | null;
  bounds?: [number, number];
}) {
  const c = useCopy();
  const { starters, recent, change } = useStarterVisibility();
  const [storageError, setStorageError] = useState(false);
  const [countInput, setCountInput] = useState<string>();
  return <SettingSection title={c("对话体验", "Conversation")}>
    <LanguageSetting response />
    {loading && <LoadProgress label={c("正在读取对话设置", "Loading conversation settings")} />}
    {draft && <SettingRow title={c("输入建议", "Input suggestions")}
      description={c("在输入框按 Tab 接受下一句建议。", "Press Tab in the composer to accept a suggestion.")}
      control={<Toggle label={c("输入建议", "Input suggestions")} checked={draft.ask_hint_enabled} onChange={value =>
        setDraft(previous => previous && { ...previous, ask_hint_enabled: value })} />} />}
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    <SettingRow title={c("开场建议", "Conversation starters")}
      description={c("在此设备的当前工作区显示聊天和学习开场建议。", "Show chat and study starters in this workspace on this device.")}
      control={<Toggle label={c("开场建议", "Conversation starters")} checked={starters} onChange={value => setStorageError(!change(value, recent))} />} />
    <SettingRow title={c("参考最近活动", "Use recent activity")}
      description={c("在新聊天中显示基于最近活动的个性化建议。", "Show a personalized suggestion based on recent activity in new chats.")}
      control={<Toggle label={c("参考最近活动", "Use recent activity")} disabled={!starters} checked={recent && starters} onChange={value => setStorageError(!change(starters, value))} />} />
    {storageError && <InlineAlert tone="danger">{c("浏览器未能保存开场建议偏好，请重试。", "Could not save starter preferences in this browser. Try again.")}</InlineAlert>}
    {draft && starters && recent && bounds && <details className="dt-preferences-advanced">
      <summary>{c("最近活动范围", "Recent activity range")}</summary>
      <SettingRow title={c("参考活动数量", "Recent activity count")} control={
        <input className={`${inputClass} w-28`} aria-label={c("参考活动数量", "Recent activity count")} type="number"
          min={bounds[0]} max={bounds[1]} value={countInput ?? draft.trace_count} required
          onBlur={() => setCountInput(undefined)}
          onChange={event => {
            setCountInput(event.currentTarget.value);
            const count = event.currentTarget.valueAsNumber;
            if (event.currentTarget.validity.valid) setDraft(previous => previous && { ...previous, trace_count: count });
          }} />
      } />
    </details>}
  </SettingSection>;
}
