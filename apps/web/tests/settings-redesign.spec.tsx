import { describe, expect, it } from "vitest";
import { availableSettings, settingsGroup } from "@/leornian/settings-groups";
import { settingsAddress } from "@/leornian/settings-location";
import { suggestedServices, withServiceChoices } from "@/leornian/model-services";
import type { Discovery } from "@/lib/model-catalog-types";

const access = { resolved: true, hideAdminOnly: false, showGuardianOnly: true, showLearnerOnly: false };
const origin = "http://localhost";

describe("settings sections", () => {
  it("keeps seven categories and filters individual details by account", () => {
    const { groups } = availableSettings(access);
    expect(groups.map(group => group.key)).toEqual(["general", "learning", "services", "materials", "integrations", "data", "system"]);
    const details = groups.flatMap(group => group.details);
    expect(details).not.toContain("guardian");
    expect(details).not.toContain("learner-profile");
    expect(details).toContain("connections");
    const learner = availableSettings({ ...access, hideAdminOnly: true, showLearnerOnly: true });
    const allowed = learner.groups.flatMap(group => group.details);
    expect(allowed).toContain("learner-profile");
    expect(allowed).not.toContain("agent-claude-code");
    expect(learner.groups.flatMap(group => group.inline)).not.toContain("attachments");
  });

  it("preserves legacy model selection and retires guardian links", () => {
    expect(settingsAddress("/settings#models?profile=p&model=m", origin)).toEqual({ key: "llm", search: "?profile=p&model=m" });
    expect(settingsAddress("/settings/guardian", origin)?.key).toBe("general");
    expect(settingsGroup("appearance")?.key).toBe("general");
    expect(settingsGroup("agent-grok")?.key).toBe("integrations");
    expect(settingsAddress("https://example.org/settings/llm", origin)).toBeNull();
  });
});

describe("model service choices", () => {
  const discovery: Discovery = { status: "connected", models: [
    { id: "first-tts", services: ["task", "llm", "stt"] },
    { id: "second", services: ["embedding", "search"] },
    { id: "other", services: ["videogen"] },
  ] };
  it("prefers selected models' metadata, deduplicates and excludes unrelated services", () => {
    expect(suggestedServices(["first-tts", "second"], discovery)).toEqual(["llm", "stt", "embedding"]);
    expect(suggestedServices(["unknown", "vision-large", "unverified"], discovery)).toEqual([]);
    expect(suggestedServices(["text-embedding-v3", "qwen-vl-ocr", "whisper-1", "bge-reranker-v2"])).toEqual(["embedding", "ocr", "stt", "rerank"]);
    expect(suggestedServices(["qwen3.5-ocr", "qwen3.7-text-rerank"], {
      status: "connected", models: [
        { id: "qwen3.5-ocr", services: ["llm"] },
        { id: "qwen3.7-text-rerank", services: ["embedding"] },
      ],
    })).toEqual(["ocr", "rerank"]);
  });
  it("keeps explicit selections, custom endpoints and opt-outs untouched", () => {
    const existing = { stt: { enabled: false }, embedding: { enabled: true, base_url: "custom" } };
    expect(suggestedServices(["first-tts", "second"], discovery, existing)).toEqual(["llm"]);
    expect(withServiceChoices(existing, [])).toEqual(existing);
    expect(withServiceChoices(existing, ["llm", "stt", "embedding"])).toEqual({ ...existing, llm: { enabled: true } });
    expect(existing).not.toHaveProperty("llm");
  });
});
