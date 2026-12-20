import { act, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import AgentsHub from "@/components/agents/AgentsHub";
import { initI18n } from "@/i18n/init";
import { PageStage } from "@/leornian/PageStage";
import { listImportedSessions } from "@/lib/imports-api";
import { detectSubagents } from "@/lib/subagents-api";

vi.mock("next/navigation", () => ({ usePathname: () => "/agents", useRouter: () => ({}) }));
vi.mock("@/context/AppShellContext", () => ({ useAppShell: () => ({ activeSessionId: null }) }));
vi.mock("@/lib/subagents-api", () => ({ detectSubagents: vi.fn(), listSubagentConnections: async () => [] }));
vi.mock("@/lib/imports-api", () => ({ listImportedSessions: vi.fn() }));
vi.mock("@/lib/chat-import/agent-store", () => ({ getAgents: async () => [] }));
initI18n("en");

it("shows independent progress instead of skeletons and reveals each agent section in place", async () => {
  let finishDetection!: () => void;
  let finishImports!: () => void;
  vi.mocked(detectSubagents).mockReturnValueOnce(new Promise(resolve => { finishDetection = () => resolve([]); }));
  vi.mocked(listImportedSessions).mockReturnValueOnce(new Promise(resolve => { finishImports = () => resolve([]); }));
  const { container } = render(<PageStage pageKey="/agents"><AgentsHub /></PageStage>);
  const header = screen.getByText("Imported conversations");
  expect(container.querySelectorAll(".dt-load-line")).toHaveLength(2);
  expect(container.querySelector(".animate-pulse, .animate-spin, input")).toBeNull();
  expect(screen.queryByText("No agents yet")).toBeNull();

  await act(async () => finishImports());
  expect(screen.getByText("No agents yet")).toBeVisible();
  expect(screen.getByRole("status", { name: "Detecting available agents…" })).toBeVisible();
  await act(async () => finishDetection());
  expect(screen.getByText("Imported conversations")).toBe(header);
  expect(container.querySelector(".dt-load-line")).toBeNull();
});
