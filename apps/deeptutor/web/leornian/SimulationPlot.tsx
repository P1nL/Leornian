import { useEffect, useRef } from "react";
import {
  displayValue, evaluateSimulation, parameterValues, type Simulation,
} from "./simulation";
import type { LocalValues } from "./message-blocks";
import styles from "./InlineReply.module.css";

const colors = ["#0d9488", "#d97706", "#8b5cf6"];
const samples = 240;

export default function SimulationPlot({ block, state, update }: {
  block: Simulation;
  state: LocalValues;
  update: (key: string, value: number) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const parameters = parameterValues(block, state);
  const current = evaluateSimulation(block, parameters);
  const series = block.steps.filter(step => step.label);
  const axis = block.parameters.find(p => p.key === block.axis)!;
  const summary = series.map((step, i) => `${step.label} = ${displayValue(current[i])}`);
  useEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx) return;
    const input = parameterValues(block, state);
    const cursor = (input[axis.key] - axis.low) / (axis.high - axis.low);
    const points = Array.from({ length: samples + 1 }, (_, i) => {
      input[axis.key] = axis.low + i / samples * (axis.high - axis.low);
      return evaluateSimulation(block, input);
    });
    const values = points.flat().filter((v): v is number => v !== null);
    const low = Math.min(0, ...values);
    const high = Math.max(0, ...values);
    const y = (v: number) => 406 - (v - low) / (high - low || 1) * 355;
    ctx.clearRect(0, 0, 960, 480);
    ctx.font = "22px system-ui";
    ctx.fillStyle = getComputedStyle(ctx.canvas).color;
    ctx.strokeStyle = ctx.fillStyle;
    ctx.lineWidth = 1.5;
    ctx.globalAlpha = 0.5;
    ctx.beginPath();
    ctx.moveTo(112, 35);
    ctx.lineTo(112, 410);
    ctx.moveTo(112, y(0));
    ctx.lineTo(918, y(0));
    ctx.moveTo(112 + cursor * 806, 35);
    ctx.lineTo(112 + cursor * 806, 410);
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.textAlign = "right";
    ctx.fillText(displayValue(high), 100, 53, 98);
    if (low !== high) ctx.fillText(displayValue(low), 100, 410, 98);
    ctx.textAlign = "center";
    ctx.fillText(displayValue(axis.low), 112, 449, 150);
    ctx.fillText(displayValue(axis.high), 918, 449, 80);
    ctx.fillText(axis.label, 515, 449, 540);
    ctx.lineWidth = 4;
    for (let i = 0; i < points[0].length; i++) {
      ctx.strokeStyle = colors[i];
      ctx.setLineDash([[], [16, 8], [4, 6]][i]);
      ctx.beginPath();
      let connected = false;
      points.forEach((row, j) => {
        const v = row[i];
        if (v === null) {
          connected = false;
          return;
        }
        const x = 112 + j / samples * 806;
        if (connected) ctx.lineTo(x, y(v));
        else ctx.moveTo(x, y(v));
        connected = true;
      });
      ctx.stroke();
    }
    ctx.setLineDash([]);
  }, [axis, block, state]);
  return <>
    <canvas ref={canvas} width={960} height={480} role="img"
      aria-label={`${block.title}，横轴为${axis.label}。${summary.join("，")}`} />
    <output>{summary.map((s, i) => <span key={series[i].key} className={styles.series}>
      <i aria-hidden style={{ borderColor: colors[i], borderStyle: ["solid", "dashed", "dotted"][i] }} />{s}
    </span>)}</output>
    <div className={styles.parameters}>{block.parameters.map(p =>
      <label key={p.key}>{p.label} = {displayValue(parameters[p.key])}
        <input type="range" min={p.low} max={p.high} step="any" value={parameters[p.key]}
          onChange={event => update(p.key, event.target.valueAsNumber)} />
      </label>)}</div>
    <details><summary>计算过程</summary>
      {block.steps.map(step => <code key={step.key} className={styles.formula}>
        {step.key} = {step.op}({step.args.join(", ")}){step.label ? ` · ${step.label}` : ""}
      </code>)}
    </details>
  </>;
}
