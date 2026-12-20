import { render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import ChatWelcome from "@/components/chat/home/ChatWelcome";
import atlas from "@/leornian/owl-welcome-atlas.json";

function watchOwl() {
  const images: { onload?: () => void }[] = [];
  vi.stubGlobal("Image", class {
    onload?: () => void;
    constructor() { images.push(this); }
  });
  const animations: { onfinish: (() => void) | null; cancel: ReturnType<typeof vi.fn> }[] = [];
  Object.defineProperty(Element.prototype, "animate", { configurable: true, value: () => {
    const animation = { onfinish: null, cancel: vi.fn() };
    animations.push(animation);
    return animation;
  } });
  return { images, animations };
}

afterEach(() => { vi.unstubAllGlobals(); Reflect.deleteProperty(Element.prototype, "animate"); });

it("shuffles four short actions and one signature, and rejoins every clip at the original pose", () => {
  const { images, animations } = watchOwl();
  const { container, unmount } = render(<ChatWelcome />);
  const owl = container.querySelector<HTMLElement>("[data-owl-animated='welcome'] .leornian-welcome-frames")!;
  expect(owl.style.maskImage).toContain("leornian-owl-welcome.webp");
  expect(container.querySelector(".leornian-welcome-owl img")).toBeNull();
  expect(owl).not.toHaveAttribute("data-action");
  images[0].onload?.();
  expect(container.querySelector(".leornian-welcome-frames")).toBe(owl);
  const names: string[] = [], signatures: string[] = [];
  for (let round = 0; round < 3; round++) {
    for (let step = 0; step < 5; step++) {
      const name = owl.dataset.action as keyof typeof atlas.clips;
      const clip = atlas.clips[name];
      expect(clip[0][0]).toBe(0);
      expect(clip.at(-1)?.[0]).toBe(0);
      const signature = name.startsWith("signature");
      if (signature) {
        signatures.push(name);
        expect(clip).toContainEqual([30, 1000]);
      }
      const group = signature ? "signature" : name;
      expect(group).not.toBe(names.at(-1));
      names.push(group);
      animations.at(-1)?.onfinish?.();
    }
    expect(new Set(names.slice(-5)).size).toBe(5);
  }
  expect(signatures[0]).not.toBe(signatures[1]);
  expect(signatures[0]).toBe(signatures[2]);
  unmount();
  expect(animations.at(-1)?.cancel).toHaveBeenCalled();
  expect(animations.at(-1)?.onfinish).toBe(null);
});

it("keeps the sheet's first pose without starting an animation when motion is reduced", () => {
  const { images, animations } = watchOwl();
  const normal = window.matchMedia("(prefers-reduced-motion: reduce)");
  vi.spyOn(window, "matchMedia").mockReturnValue({ ...normal, matches: true });
  const { container } = render(<ChatWelcome />);
  expect(images).toHaveLength(0);
  expect(animations).toHaveLength(0);
  expect(container.querySelector("[data-action]")).toBeNull();
  expect(container.querySelector<HTMLElement>(".leornian-welcome-frames")?.style.maskImage).toContain("leornian-owl-welcome.webp");
});
