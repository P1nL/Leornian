import { useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import type { ArtifactExpansionDialogProps } from "../../librechat/LearningUI";

export function CourseArtifactDialog({ title, workbench, children, opener, onClose }: ArtifactExpansionDialogProps) {
  const [surface, setSurface] = useState<ShadowRoot | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const titleId = useId();
  useLayoutEffect(() => {
    const host = window.frameElement?.ownerDocument ?? document;
    const layer = host.createElement("div");
    layer.style.display = "contents";
    layer.dataset.courseArtifactLayer = "";
    const shadow = layer.attachShadow({ mode: "open" });
    for (const sheet of document.querySelectorAll<HTMLLinkElement>('link[rel~="stylesheet"]')) {
      const link = host.createElement("link");
      link.rel = "stylesheet";
      link.href = sheet.href;
      shadow.append(link);
    }
    host.body.append(layer);
    setSurface(shadow);
    const remove = () => layer.remove();
    window.addEventListener("pagehide", remove, { once: true });
    return () => { window.removeEventListener("pagehide", remove); remove(); };
  }, []);
  useLayoutEffect(() => {
    const panel = dialog.current;
    if (!surface || !panel) return;
    panel.showModal();
    heading.current?.focus({ preventScroll: true });
    return () => {
      panel.close();
      if (opener?.isConnected) opener.focus({ preventScroll: true });
    };
  }, [surface, opener]);
  return surface && createPortal(<div className="course-artifact-theme">
    <dialog ref={dialog} aria-labelledby={titleId}
      className={`course-artifact-modal ${workbench ? "demo-workbench-dialog" : "demo-motion-dialog"}`}
      onCancel={event => { event.preventDefault(); onClose(); }}
      onClick={event => {
        if (event.target !== event.currentTarget) return;
        const bounds = event.currentTarget.getBoundingClientRect();
        if (event.clientX < bounds.left || event.clientX > bounds.right ||
          event.clientY < bounds.top || event.clientY > bounds.bottom) onClose();
      }}>
      <header className="course-artifact-modal-heading">
        <h2 id={titleId} ref={heading} tabIndex={-1}>{title}</h2>
        <button type="button" aria-label="关闭" onClick={onClose}><X size={18} aria-hidden /></button>
      </header>
      {workbench ? children : <div className="learning-demo demo-dialog-body" data-learning-demo>{children}</div>}
    </dialog>
  </div>, surface);
}
