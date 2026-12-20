"use client";

import { useCallback, useRef, type UIEvent } from "react";
import { motionQuery } from "./slide";
import { isNoteDocument } from "./workbench-routes";
import { captureBankStill } from "./bank-still";

type Still = { node: HTMLDivElement; key: string; scroll: [Element, number, number][] };

export function useSlideSurface(key?: string | null, preserveWhileWaiting = false) {
  const sheet = useRef<HTMLDivElement | null>(null);
  const activeKey = useRef<string | null | undefined>(null);
  const tray = useRef<HTMLDivElement>(null);
  const previous = useRef<Still | null>(null);
  const detached = useRef<Still | null>(null);
  const scrollers = useRef(new Map<Element, [Element, number, number]>());
  const remember = useCallback((target: Element) => {
    if (target.scrollTop || target.scrollLeft) scrollers.current.set(target, [target, target.scrollTop, target.scrollLeft]);
    else scrollers.current.delete(target);
  }, []);
  const trackScroll = useCallback((event: UIEvent) => {
    if (event.target instanceof Element) remember(event.target);
  }, [remember]);
  const capture = useCallback((node: HTMLDivElement | null) => {
    const old = sheet.current;
    if (!node) {
      const from = activeKey.current;
      const bank = from === "/programming/bank";
      if (old?.isConnected && from && (bank || (isNoteDocument(from) && old.querySelector(".dt-note-workspace"))) &&
          !old.hasAttribute("inert") && old.offsetWidth &&
          (preserveWhileWaiting || !window.matchMedia(motionQuery).matches)) {
        const copy = old.cloneNode(true) as HTMLDivElement;
        if (bank) {
          const preview = captureBankStill(old);
          if (preview) copy.querySelector("iframe")?.replaceWith(preview);
        }
        const scroll: Still["scroll"] = [];
        for (const selector of bank ? ["[data-feature-page]"] : [".dt-note-main", ".dt-note-page-tree"]) {
          const source = old.querySelector(selector), target = copy.querySelector(selector);
          if (source && target) scroll.push([target, source.scrollTop, source.scrollLeft]);
        }
        detached.current = { node: copy, key: from, scroll };
      }
      if (old?.isConnected) old.querySelectorAll("[data-chat-scroll-root], .dt-center").forEach(remember);
      return;
    }
    const snapshot = detached.current;
    detached.current = null;
    if (node === old) return;
    sheet.current = node;
    const from = activeKey.current;
    activeKey.current = key;
    if (old && from && key && !old.hasAttribute("inert") && node.offsetWidth &&
        (preserveWhileWaiting || (typeof node.animate === "function" && !window.matchMedia(motionQuery).matches))) {
      previous.current = snapshot ?? { node: old, key: from, scroll: [...scrollers.current.values()] };
    }
    scrollers.current.clear();
  }, [key, remember, preserveWhileWaiting]);
  const clear = useCallback(() => {
    tray.current?.replaceChildren();
    if (tray.current) tray.current.style.clipPath = "";
    previous.current = null;
  }, []);
  const freeze = useCallback((key: string) => {
    const node = sheet.current;
    if (!node || node.hasAttribute("inert")) return false;
    previous.current = { node: node.cloneNode(true) as HTMLDivElement, key, scroll: [] };
    return true;
  }, []);
  const showPrevious = useCallback((wrap?: (sheet: HTMLDivElement) => HTMLElement) => {
    const old = previous.current, still = tray.current;
    if (!old || !still || old.node === sheet.current) return null;
    if (!old.node.isConnected) {
      old.node.querySelectorAll("[data-course-reply-slot]").forEach(slot => slot.replaceWith(slot.cloneNode(true)));
      old.node.querySelectorAll("iframe, object, embed, script, video, audio").forEach(element => element.remove());
      old.node.querySelectorAll("[id], [autofocus]").forEach(element => {
        element.removeAttribute("id");
        element.removeAttribute("autofocus");
      });
      still.style.clipPath = "";
      still.replaceChildren(wrap ? wrap(old.node) : old.node);
      for (const [element, top, left] of old.scroll) {
        element.scrollTop = top;
        element.scrollLeft = left;
      }
      old.scroll = [];
    }
    return old;
  }, []);
  return { sheet, tray, capture, trackScroll, clear, showPrevious, freeze };
}
