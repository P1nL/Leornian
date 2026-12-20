import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { StandaloneComposerSubmission } from "@/components/chat/home/StandaloneComposer";
import type { SelectedReadingReference } from "@/lib/reading-references";
import type { ResourceSelection } from "@/features/chat/ChatStateAdapter";
import type { ComposerResourceCatalog } from "@/hooks/useComposerResources";
import { initI18n } from "@/i18n/init";

initI18n("en");

const captured = vi.hoisted(() => ({
  props: null as {
    selectedReadingReferences?: SelectedReadingReference[];
    onSubmit: (submission: StandaloneComposerSubmission) => void;
    resourceCatalog?: ComposerResourceCatalog;
    resourceSelection?: ResourceSelection;
    onResourceSelectionChange?: (selection: ResourceSelection) => void;
  } | null,
  catalogWorkspaceId: "" as string | null,
  setResourceSelection: vi.fn(),
  sendMessage: vi.fn(),
  catalog: { skills: [{ id: "skill-1", name: "Tutor" }], mcp: [] },
  selection: { skills: ["skill-1"], mcp: [] as string[] },
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: {
      messages: [],
      knowledgeBases: [],
      llmSelection: null,
      personaSelection: "",
      resourceSelection: captured.selection,
      workspaceId: "reading-workspace",
      isStreaming: false,
    },
    sendMessage: captured.sendMessage,
    submitUserReply: vi.fn(),
    cancelStreamingTurn: vi.fn(),
    setKBs: vi.fn(),
    setLLMSelection: vi.fn(),
    setPersonaSelection: vi.fn(),
    setResourceSelection: captured.setResourceSelection,
  }),
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: "" }),
}));

vi.mock("@/hooks/useComposerResources", () => ({
  useComposerResources: (workspaceId: string | null) => {
    captured.catalogWorkspaceId = workspaceId;
    return captured.catalog;
  },
}));

vi.mock("@/hooks/useWorkspaceChatActions", () => ({
  useWorkspaceChatActions: () => ({
    capabilities: [],
    activeCapabilityValue: "",
    selectCapability: vi.fn(),
  }),
}));

vi.mock("@/components/chat/home/StandaloneComposer", () => ({
  default: (props: typeof captured.props) => {
    captured.props = props;
    return <div>composer</div>;
  },
}));

const { ReadingComposer } = await import(
  "@/components/reading/workspace/ReadingComposer"
);

describe("ReadingComposer resources", () => {
  beforeEach(() => {
    captured.props = null;
    captured.catalogWorkspaceId = "";
    captured.setResourceSelection.mockClear();
  });

  it("offers workspace permitted skills and persists the manual selection", () => {
    render(
      <ReadingComposer
        placeholder="Ask about this text"
        selection={null}
        pageReferences={[]}
        onRemoveReadingReference={vi.fn()}
        onSent={vi.fn()}
        onRemoveSelection={vi.fn()}
        linkedSessionIds={[]}
      />,
    );

    expect(captured.catalogWorkspaceId).toBe("reading-workspace");
    expect(captured.props?.resourceCatalog).toEqual(captured.catalog);
    expect(captured.props?.resourceSelection).toEqual(captured.selection);
    captured.props?.onResourceSelectionChange?.({ skills: [], mcp: [] });
    expect(captured.setResourceSelection).toHaveBeenCalledWith({
      skills: [], mcp: [],
    });
  });
  it("sends the pinned revision and locator through a normal turn", () => {
    const onSent = vi.fn();
    const pages: SelectedReadingReference[] = [{
      materialId: "abd012347654",
      revision: 3,
      materialTitle: "Biology",
      unit: "page",
      units: [{ locator: 7, title: "Page 7" }],
    }];
    render(<ReadingComposer placeholder="Ask" selection={null} pageReferences={pages}
      onRemoveReadingReference={vi.fn()} onSent={onSent} onRemoveSelection={vi.fn()}
      linkedSessionIds={["earlier"]} />);
    expect(captured.props?.selectedReadingReferences).toEqual(pages);
    const readingReferences = [{ material_id: "abd012347654", revision: 3, locators: [7] }];
    captured.props?.onSubmit({
      content: "Explain this", attachments: [], knowledgeBases: [], notebookReferences: [],
      historyReferences: [], bookReferences: [], readingReferences, questionNotebookReferences: [],
      memoryReferences: [], persona: null, llmSelection: null, subagentBudget: null,
    });
    expect(captured.sendMessage).toHaveBeenCalledWith(
      "Explain this", [], undefined, [], ["earlier"], { bookReferences: [], readingReferences }, [], undefined, [],
    );
    expect(onSent).toHaveBeenCalledWith(readingReferences);
  });
});
