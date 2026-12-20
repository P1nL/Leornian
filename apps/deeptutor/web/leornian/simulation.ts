import type { components } from "./shared/course-contracts";

export type Simulation = components["schemas"]["SimulationBlock"];
type Values = Record<string, number | string>;

const operations = {
  add: (a: number, b: number) => a + b,
  sub: (a: number, b: number) => a - b,
  mul: (a: number, b: number) => a * b,
  div: (a: number, b: number) => a / b,
  pow: Math.pow,
  abs: Math.abs,
  sqrt: Math.sqrt,
  sin: Math.sin,
  cos: Math.cos,
  exp: Math.exp,
};
const variable = (key: unknown) => typeof key === "string" && /^[a-zA-Z][a-zA-Z0-9_]{0,31}$/.test(key);
const label = (value: unknown) => typeof value === "string" && value.length > 0 && value.length <= 120;
const scalar = (value: unknown) => typeof value === "number" && Math.abs(value) <= 1e9;

/** Validate the same bounded, forward-only arithmetic as the publication contract. */
export function validSimulation(block: Simulation) {
  if (!Array.isArray(block.parameters) || !block.parameters.length || block.parameters.length > 6 ||
      !Array.isArray(block.steps) || !block.steps.length || block.steps.length > 32) return false;
  const keys = new Set<string>();
  for (const param of block.parameters) {
    if (!param || Object.keys(param).length !== 5 || !variable(param.key) || keys.has(param.key) ||
        !label(param.label) || ![param.low, param.high, param.value].every(scalar) ||
        param.low >= param.high || param.value < param.low || param.value > param.high) return false;
    keys.add(param.key);
  }
  if (!keys.has(block.axis)) return false;
  let series = 0;
  for (const step of block.steps) {
    if (!step || !variable(step.key) || keys.has(step.key) ||
        Object.keys(step).some(k => !["key", "label", "op", "args"].includes(k)) ||
        typeof step.op !== "string" || !Object.hasOwn(operations, step.op) ||
        !Array.isArray(step.args) || step.args.length !== operations[step.op].length ||
        step.args.some(arg => typeof arg === "string" ? !keys.has(arg) : !scalar(arg))) return false;
    if (step.label != null) {
      if (!label(step.label)) return false;
      series++;
    }
    keys.add(step.key);
  }
  return series > 0 && series <= 3;
}

export function parameterValues(block: Simulation, state: Values) {
  return Object.fromEntries(block.parameters.map(p => {
    const value = state[p.key];
    return [p.key, typeof value === "number" && value >= p.low && value <= p.high ? value : p.value];
  })) as Record<string, number>;
}

export function evaluateSimulation(block: Simulation, parameters: Record<string, number>) {
  const numbers = new Map(Object.entries(parameters));
  const values: (number | null)[] = [];
  for (const step of block.steps) {
    const args = step.args.map(arg => typeof arg === "number" ? arg : numbers.get(arg)!);
    const result = args.every(Number.isFinite) ? operations[step.op](args[0], args[1]) : NaN;
    const valid = Number.isFinite(result) && Math.abs(result) <= 1e12;
    numbers.set(step.key, valid ? result : NaN);
    if (step.label) values.push(valid ? result : null);
  }
  return values;
}

export function displayValue(value: number | null) {
  return value === null ? "未定义或超出范围" : String(Number(value.toPrecision(6)));
}

export function simulationResult(block: Simulation, state: Values) {
  const params = parameterValues(block, state);
  const values = evaluateSimulation(block, params);
  const inputs = block.parameters.map(p => `${p.label} (${p.key}) = ${displayValue(params[p.key])}`);
  const outputs = block.steps.filter(s => s.label).map((s, i) => `${s.label} = ${displayValue(values[i])}`);
  return `模型参数\n${inputs.join("\n")}\n模拟结果\n${outputs.join("\n")}`;
}
