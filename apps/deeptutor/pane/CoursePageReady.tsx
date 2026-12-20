import { useLayoutEffect, useRef, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { coursePageEvent, type StudyFrame } from "../web/leornian/study-contract";
import { motionQuery, slide } from "../web/leornian/slide";
import { useSlideSurface } from "../web/leornian/useSlideSurface";
import { LoadProgress } from "../web/leornian/LoadProgress";

export function CourseSlide({ identity, children }: { identity: string; children: ReactNode }) {
  const { sheet, tray, capture, trackScroll, clear, showPrevious } = useSlideSurface(identity, true);
  const motion = useRef<ReturnType<typeof slide> | null>(null);
  const last = useRef<{ from: string; to: string; direction: number } | null>(null);
  useLayoutEffect(() => {
    const frame = window.frameElement as StudyFrame | null;
    const preference = window.matchMedia(motionQuery);
    const current = sheet.current!;
    const old = showPrevious();
    const running = motion.current;
    const remaining = running?.remaining() ?? 1;
    running?.cancel();
    motion.current = null;
    if (!frame || !old || old.key === identity ||
        (old.key === "/c/new" && window.location.search === "?view=study")) {
      clear();
      return;
    }
    tray.current!.inert = true;
    current.dataset.courseSwitch = "";
    const direction = last.current?.from === identity && last.current.to === old.key ? -last.current.direction
      : identity === "/c/new" ? -1 : 1;
    const reverse = running && direction !== running.direction;
    current.inert = true;
    current.style.visibility = "hidden";
    const host = current.parentElement!;
    host.setAttribute("aria-busy", "true");
    const release = () => {
      host.removeAttribute("aria-busy");
      current.inert = false;
      current.style.visibility = "";
    };
    const finish = () => {
      delete current.dataset.courseSwitch;
      motion.current = null;
      clear();
    };
    const start = () => {
      if (frame.coursePageReady !== location.search + location.hash) return;
      frame.removeEventListener(coursePageEvent, start);
      last.current = { from: old.key, to: identity, direction };
      release();
      if (preference.matches || !current.animate) return finish();
      motion.current = slide(current, old.node, direction, reverse ? 1 - remaining : remaining, !!running && !reverse, finish);
    };
    const stop = () => {
      if (!preference.matches || !motion.current) return;
      frame.removeEventListener(coursePageEvent, start);
      release();
      motion.current?.cancel();
      finish();
    };
    frame.addEventListener(coursePageEvent, start);
    preference.addEventListener("change", stop);
    start();
    return () => {
      host.removeAttribute("aria-busy");
      frame.removeEventListener(coursePageEvent, start);
      preference.removeEventListener("change", stop);
    };
  }, [identity, sheet, tray, clear, showPrevious]);
  useLayoutEffect(() => () => motion.current?.cancel(), []);
  return <div className="course-slide">
    <div className="course-slide-still" ref={tray} aria-hidden="true" />
    <div key={identity} ref={capture} onScrollCapture={trackScroll}>{children}</div>
    <LoadProgress overlay className="course-slide-wait" label="正在读取课程…" />
  </div>;
}

export function CoursePageReady({ ready = true }: { ready?: boolean }) {
  const route = useLocation();
  const address = `${window.location.search}#${route.pathname}${route.search}`;
  useLayoutEffect(() => {
    const frame = window.frameElement as StudyFrame | null;
    if (!frame || !ready) return;
    frame.coursePageReady = address;
    frame.dispatchEvent(new Event(coursePageEvent));
    return () => {
      if (frame.coursePageReady !== address) return;
      delete frame.coursePageReady;
      frame.dispatchEvent(new Event(coursePageEvent));
    };
  }, [address, ready]);
  return null;
}
