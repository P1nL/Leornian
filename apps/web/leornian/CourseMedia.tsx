"use client";
import { useEffect, useState } from "react";
import { PlayAudioButton } from "@/components/voice/SpeechButton";

export function CourseSpeech({ lesson }: { lesson?: Document }) {
  const [text, setText] = useState("");
  useEffect(() => {
    if (!lesson) return;
    function changed() {
      const selection = lesson!.getSelection();
      if (!selection || !selection.rangeCount || selection.isCollapsed)
        return setText("");
      const range = selection.getRangeAt(0),
        element = (n: Node) =>
          n.nodeType === 1 ? (n as Element) : n.parentElement;
      const start = element(range.startContainer),
        end = element(range.endContainer),
        msg = start?.closest("[data-course-reply]");
      const omit =
        "pre,code,math,.katex,.MathJax,script,style,button,textarea,input";
      if (
        !msg ||
        msg !== end?.closest("[data-course-reply]") ||
        start?.closest(omit) ||
        end?.closest(omit)
      )
        return setText("");
      const copy = range.cloneContents();
      if (copy.querySelector(omit)) return setText("");
      const prose = copy.textContent?.trim() || "";
      setText(prose.length <= 4000 ? prose : "");
    }
    lesson.addEventListener("selectionchange", changed);
    return () => lesson.removeEventListener("selectionchange", changed);
  }, [lesson]);
  return text ? (
    <span className="inline-flex items-center gap-1 text-xs">
      朗读所选讲解
      <PlayAudioButton content={text} autoPlayFresh={false} selection />
    </span>
  ) : null;
}
