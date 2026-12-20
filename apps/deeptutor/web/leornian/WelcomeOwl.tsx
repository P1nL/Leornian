"use client";

import { useEffect, useRef, type CSSProperties } from "react";
import { LeornianLogo } from "./LeornianLogo";
import atlas from "./owl-welcome-atlas.json";

const sheetUrl = "/brand/leornian-owl-welcome.webp";
const groups = ["glance-left", "look-blink", "tilt-blink", "ruffle-blink", "signature"] as const;
type Group = typeof groups[number];
type Clip = keyof typeof atlas.clips;

function welcomePlaylist() {
  let remaining: Group[] = [], previous: Group | undefined;
  let leanLeft = Math.random() < .5;
  return (): Clip => {
    if (!remaining.length) {
      remaining = [...groups];
      for (let last = remaining.length - 1; last > 0; last--) {
        const swap = Math.floor(Math.random() * (last + 1));
        [remaining[last], remaining[swap]] = [remaining[swap], remaining[last]];
      }
      const last = remaining.length - 1;
      if (remaining[last] === previous) [remaining[0], remaining[last]] = [remaining[last], remaining[0]];
    }
    previous = remaining.pop()!;
    if (previous !== "signature") return previous;
    const clip = leanLeft ? "signature-left" : "signature-right";
    leanLeft = !leanLeft;
    return clip;
  };
}

function choreography(clip: Clip) {
  const poses = atlas.clips[clip];
  const duration = poses.reduce((total, [, hold]) => total + hold, 0);
  let elapsed = 0;
  const keyframes = poses.map(([cell, hold]) => {
    const column = cell % atlas.columns, row = Math.floor(cell / atlas.columns);
    const maskPosition = `${100 * column / (atlas.columns - 1)}% ${100 * row / (atlas.rows - 1)}%`;
    const offset = elapsed / duration;
    elapsed += hold;
    return { maskPosition, offset, easing: "step-end" };
  });
  keyframes.push({ maskPosition: "0% 0%", offset: 1, easing: "step-end" });
  return { duration, keyframes };
}

export function WelcomeOwl() {
  const sprite = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const element = sprite.current;
    if (!element?.animate) return;
    const next = welcomePlaylist();
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    let image: HTMLImageElement | undefined, animation: Animation | undefined, loaded = false;
    function play() {
      if (!element) return;
      const clip = next(), { keyframes, duration } = choreography(clip);
      element.dataset.action = clip;
      animation = element.animate(keyframes, { duration, endDelay: 1000 + Math.random() * 800 });
      animation.onfinish = play;
    }
    function stop() {
      if (animation) { animation.onfinish = null; animation.cancel(); animation = undefined; }
      if (element) delete element.dataset.action;
    }
    function sync() {
      stop();
      if (document.hidden || preference.matches) return;
      if (loaded) play();
      else if (!image) {
        image = new Image();
        image.crossOrigin = "anonymous";
        image.onload = () => { loaded = true; sync(); };
        image.src = sheetUrl;
      }
    }
    sync();
    preference.addEventListener("change", sync);
    document.addEventListener("visibilitychange", sync);
    return () => {
      if (image) image.onload = null;
      preference.removeEventListener("change", sync);
      document.removeEventListener("visibilitychange", sync);
      stop();
    };
  }, []);

  return <LeornianLogo alt="" width={60} height={60} motion="welcome" className="leornian-welcome-owl select-none">
    <span ref={sprite} className="leornian-welcome-frames" style={{
      maskImage: `url("${sheetUrl}")`,
      maskSize: `${atlas.columns * 100}% ${atlas.rows * 100}%`,
    } as CSSProperties} />
  </LeornianLogo>;
}
