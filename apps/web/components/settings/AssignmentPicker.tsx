"use client";

import { translate } from "@/i18n/label";
import { useId, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { Check, ChevronDown, Plus, Search } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import ProviderIcon from "@/components/common/ProviderIcon";
import { useOutsideClick } from "@/hooks/use-outside-click";
import { Popup } from "@/leornian/Expand";
import type { ModelService } from "@/leornian/model-services";
import type { ProviderSource } from "@/lib/provider-registry";

export const assignmentRow = "grid min-w-0 items-center gap-2 border-t border-border/60 sm:grid-cols-[minmax(0,1fr)_minmax(16rem,44%)] sm:gap-4";

export type AssignmentOption = {
  key: string;
  name: string;
  id?: string;
  source?: Pick<ProviderSource, "id" | "name" | "provider">;
  detail?: string;
  disabled?: boolean;
};

type Props = {
  title: string;
  service: ModelService;
  options: AssignmentOption[];
  value: string;
  disabled?: boolean;
  customGroup?: string;
  onChange: (key: string) => void;
};

function label({ name, source }: AssignmentOption) {
  return source && source.name !== name ? `${source.name} · ${name}` : name;
}

export function AssignmentPicker({ title, service, options, value, disabled, customGroup, onChange }: Props) {
  const { t, i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh");
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();
  const selected = options.find(option => option.key === value);
  const text = selected ? label(selected) : zh ? "未设置" : translate("Not set");
  const params = new URLSearchParams({ service });
  if (selected?.source) params.set("provider", selected.source.id);
  const groups = new Map<string, AssignmentOption[]>();
  const filter = query.trim().toLowerCase();
  for (const option of options) {
    if (!`${label(option)} ${option.id || ""}`.toLowerCase().includes(filter)) continue;
    const channel = option.source?.id || "";
    if (!groups.has(channel)) groups.set(channel, []);
    groups.get(channel)!.push(option);
  }
  useOutsideClick(root, open, () => setOpen(false));
  useLayoutEffect(() => {
    if (!open || !trigger.current || !menu.current) return;
    const button = trigger.current;
    const popup = menu.current;
    if (typeof popup.showPopover === "function") {
      popup.popover = "manual";
      popup.showPopover();
    }
    const place = () => {
      const box = button.getBoundingClientRect();
      const width = Math.min(Math.max(box.width, 302), window.innerWidth - 16);
      const below = window.innerHeight - box.bottom;
      const up = below < 315 && box.top > below;
      Object.assign(popup.style, {
        width: `${width}px`, left: `${Math.max(8, Math.min(box.right - width, window.innerWidth - width - 8))}px`,
        top: up ? "auto" : `${box.bottom + 4}px`, bottom: up ? `${window.innerHeight - box.top + 4}px` : "auto",
        maxHeight: `${Math.min(374, (up ? box.top : below) - 12)}px`,
      });
    };
    place();
    popup.querySelector("input")?.focus({ preventScroll: true });
    const scroll = (event: Event) => {
      if (!popup.contains(event.target as Node)) place();
    };
    window.addEventListener("resize", place);
    document.addEventListener("scroll", scroll, true);
    return () => {
      window.removeEventListener("resize", place);
      document.removeEventListener("scroll", scroll, true);
    };
  }, [open]);

  function close() {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  }
  function show() {
    setQuery("");
    setOpen(true);
  }
  return <div ref={root} className="min-w-0"
    onBlur={event => {
      if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
    }}
    onKeyDown={event => {
      if (event.nativeEvent.isComposing) return;
      if (event.key === "Escape" && open) {
        event.stopPropagation();
        event.preventDefault();
        close();
      }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      if (!open) return show();
      const choices = [...(menu.current?.querySelectorAll<HTMLElement>('[role="option"]:enabled') ?? [])];
      const index = choices.indexOf(document.activeElement as HTMLElement);
      const next = event.key === "ArrowDown" ? index + 1 : index < 0 ? choices.length - 1 : index - 1;
      if (next < 0 || next >= choices.length) menu.current?.querySelector("input")?.focus();
      else choices[next].focus();
    }}>
    <Tooltip label={text} suppressed={open} className="w-full">
    <button type="button" role="combobox" ref={trigger} value={value} aria-label={title}
      aria-controls={open ? id : undefined} aria-expanded={open} aria-haspopup="listbox"
      data-custom-group={customGroup} disabled={disabled} onClick={() => open ? close() : show()}
      className="flex min-h-10 w-full items-center gap-2 rounded-lg border border-border bg-background px-3 py-2 text-start text-sm hover:bg-accent disabled:opacity-60">
      {selected?.source && <ProviderIcon provider={selected.source.provider} size={16} />}
      <span className="min-w-0 flex-1 truncate">{text}</span>
      <ChevronDown aria-hidden size={15} className={`shrink-0 text-muted-foreground ${open ? "rotate-180" : ""}`} />
    </button>
    </Tooltip>
    <Popup ref={menu} open={open}
      className="fixed inset-auto z-50 m-0 flex flex-col overflow-hidden rounded-xl border border-border bg-popover text-sm text-popover-foreground shadow-lg">
      <label className="flex shrink-0 items-center gap-2 border-b border-border/60 px-3 py-2.5">
        <Search size={15} aria-hidden className="text-muted-foreground" />
        <input type="search" value={query} onChange={event => setQuery(event.target.value)}
          aria-label={t("Search by model or provider")} placeholder={t("Search by model or provider")}
          className="min-w-0 flex-1 bg-transparent outline-none"
          onKeyDown={event => {
            if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
            event.preventDefault();
            menu.current?.querySelector<HTMLButtonElement>('[role="option"]:enabled')?.click();
          }} />
      </label>
      <div role="listbox" id={id} aria-label={title} className="min-h-0 overflow-y-auto overscroll-contain p-1.5">
        {[...groups].map(([channel, items]) => {
          const source = items[0].source;
          return <div key={channel} role="group" aria-label={source?.name}>
            {source && <div className="flex items-center gap-2 px-2 py-2 text-xs font-medium text-muted-foreground">
              <ProviderIcon provider={source.provider} size={14} />
              <span className="truncate">{source.name}</span>
            </div>}
            {items.map(item => <button type="button" role="option" key={item.key} value={item.key}
              aria-label={label(item)} aria-selected={item.key === value} disabled={item.disabled}
              className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-start hover:bg-accent focus-visible:bg-accent disabled:opacity-60"
              onClick={() => { close(); onChange(item.key); }}>
              <span className="min-w-0 flex-1 truncate">
                {item.name}
                {item.id && item.id !== item.name && <span className="block truncate text-xs text-muted-foreground">{item.id}</span>}
              </span>
              {item.detail && <span className="text-xs text-muted-foreground">{item.detail}</span>}
              {item.key === value && <Check size={15} aria-hidden className="shrink-0 text-primary" />}
            </button>)}
          </div>;
        })}
        {!groups.size && <p className="px-2 py-3 text-xs text-muted-foreground">
          {zh ? "暂无匹配的选项" : translate("No matching options")}
        </p>}
      </div>
      <Link href={`/settings/connections?${params}`} onClick={close}
        className="flex shrink-0 items-center gap-2 border-t border-border/60 px-3 py-2.5 hover:bg-accent">
        <Plus size={15} aria-hidden />{service === "search" ? (zh ? "添加或配置搜索引擎" : translate("Add or configure search"))
          : (zh ? "添加或配置模型" : translate("Add or configure models"))}
      </Link>
    </Popup>
  </div>;
}
