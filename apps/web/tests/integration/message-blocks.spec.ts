import { describe, expect, it } from "vitest";
import { codeProject, linkedControls, sliceIndices, splitReply, type Widget } from "@/leornian/message-blocks";
import { evaluateSimulation, parameterValues, simulationResult, type Simulation } from "@/leornian/simulation";

const demo = { v: 1, id: "slice-a", title: "切片", kind: "slice", items: [1, 2, 3] };
const fence = (block: object) => `\`\`\`leornian-ui\n${JSON.stringify(block)}\n\`\`\`\n`;

describe("ordered reply content", () => {
  it("only links controls with matching names, ranges and defaults", () => {
    const curve: Widget = { v: 1, revision: 1, id: "a", title: "曲线", group: "curves",
      kind: "quadratic", coefficients: [1, 2, 3], link: ["a"] };
    const peer: Widget = { ...curve, id: "b", coefficients: [1, 0, -1] };
    expect(linkedControls(curve, peer)).toEqual([["0", "0"]]);
    expect(linkedControls(curve, { ...peer, coefficients: [2, 0, -1] })).toEqual([]);
    expect(linkedControls(curve, { ...peer, link: ["b"] })).toEqual([]);
    expect(linkedControls(curve, { ...peer, link: undefined })).toEqual([]);
    expect(splitReply(fence({ ...curve, link: ["a", "a"] }), false)[0].kind).toBe("markdown");
  });
  it("mounts a complete experiment while the next one is streaming", () => {
    const start = `解释\n${fence(demo)}接着比较\n`;
    const peer = fence({ ...demo, id: "slice-b", items: [5, 4] });
    const partial = splitReply(start + peer.slice(0, -4), true);
    expect(partial.map(block => block.kind)).toEqual(["markdown", "slice", "markdown"]);
    expect(partial[1]).toEqual({ ...demo, revision: 1 });
    const complete = splitReply(start + peer, false);
    expect(complete.filter(block => block.kind === "slice")).toHaveLength(2);
    expect(complete[1]).toEqual(partial[1]);
  });

  it("leaves quoted code, invalid widgets and duplicate identities inert", () => {
    const nested = `\`\`\`\`markdown\n${fence(demo)}\`\`\`\``;
    const invalid = fence({ ...demo, script: "run()" });
    expect(splitReply(nested, false)).toEqual([{ kind: "markdown", text: nested }]);
    expect(splitReply(invalid, false)).toEqual([{ kind: "markdown", text: invalid }]);
    const duplicate = splitReply(fence(demo) + fence(demo), false);
    expect(duplicate.filter(block => block.kind === "slice")).toHaveLength(1);
  });

  it("distinguishes omitted endpoints from a literal -1 for a negative step", () => {
    expect(sliceIndices(4, null, null, -1)).toEqual([3, 2, 1, 0]);
    expect(sliceIndices(4, 3, -1, -1)).toEqual([]);
    expect(sliceIndices(4, -30, 30, 2)).toEqual([0, 2]);
    expect(sliceIndices(4, null, null, 0)).toEqual([]);
  });

  it("keeps code indentation intact in the project payload", () => {
    const source = "def f():\n    return 2\n";
    expect(codeProject("python", source)).toEqual({
      language: "python", entrypoint: "main.py", files: [{ path: "main.py", content: source }],
    });
    expect(codeProject("java", "public class Example {}").entrypoint).toBe("Main.java");
  });

  it("samples dependent physical quantities and leaves undefined values unplotted", () => {
    const block: Simulation = {
      v: 1, revision: 1, id: "wave", title: "简谐运动", kind: "simulation", axis: "t",
      parameters: [{ key: "t", label: "时间 s", low: 0, high: 4, value: 1 }],
      steps: [
        { key: "phase", op: "mul", args: ["t", 2] },
        { key: "y", op: "sin", args: ["phase"], label: "位移 m" },
        { key: "ratio", op: "div", args: ["y", "t"], label: "位移/时间" },
      ],
    };
    expect(splitReply(fence(block), false)[0]).toEqual(block);
    const [first, second] = evaluateSimulation(block, parameterValues(block, { t: 2 }));
    expect(first).toBeCloseTo(Math.sin(4));
    expect(second).toBeCloseTo(Math.sin(4) / 2);
    expect(evaluateSimulation(block, { t: 0 })).toEqual([0, null]);
    expect(simulationResult(block, { t: 0 })).toContain("未定义");
    expect(parameterValues(block, { t: 20 })).toEqual({ t: 1 });
    const invalid = [
      { axis: "y" }, { steps: block.steps.toReversed() },
      { steps: [{ key: "f", op: "exec", args: ["t"], label: "其他" }] },
      { steps: [{ key: "t", op: "sin", args: ["t"], label: "冲突" }] },
    ];
    for (const changes of invalid) {
      expect(splitReply(fence({ ...block, ...changes }), false)[0].kind).toBe("markdown");
    }
  });
});
