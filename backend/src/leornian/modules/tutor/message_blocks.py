"""Local teaching demonstrations embedded in Markdown. No executable expressions or commands."""

import re
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, TypeAdapter, model_validator

from leornian.modules.execution.contracts import ProjectLanguage
from leornian.shared_kernel.contracts import Contract

Label = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Value = Annotated[str, StringConstraints(max_length=80)] | Annotated[
    float, Field(ge=-1e9, le=1e9, allow_inf_nan=False)
]
Code = Annotated[str, StringConstraints(min_length=1, max_length=12000)]
Language = ProjectLanguage
Variable = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,31}$")]
Number = Annotated[float, Field(ge=-1e9, le=1e9, allow_inf_nan=False)]


class MarkdownBlock(Contract):
    kind: Literal["markdown"] = "markdown"
    text: str


class InlineBlock(Contract):
    v: Literal[1]
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,47}$")
    title: Label
    revision: int = Field(default=1, ge=1, le=100000)
    group: str | None = Field(default=None, pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,47}$")
    link: list[Variable] | None = Field(default=None, min_length=1, max_length=6)


class SliceBlock(InlineBlock):
    kind: Literal["slice"]
    items: list[Value] = Field(min_length=1, max_length=48)


class CurveBlock(InlineBlock):
    kind: Literal["quadratic"]
    coefficients: list[Annotated[float, Field(ge=-10, le=10, allow_inf_nan=False)]] = Field(
        min_length=3, max_length=3,
    )


class SimulationParameter(Contract):
    key: Variable
    label: Label
    low: Number
    high: Number
    value: Number


class SimulationStep(Contract):
    key: Variable
    op: Literal["add", "sub", "mul", "div", "pow", "sqrt", "abs", "exp", "sin", "cos"]
    args: list[Variable | Number] = Field(min_length=1, max_length=2)
    label: Label | None = None


class SimulationBlock(InlineBlock):
    """A bounded sequence of scalar operations. Labelled steps share the sampled axis."""

    kind: Literal["simulation"]
    axis: Variable
    parameters: list[SimulationParameter] = Field(min_length=1, max_length=6)
    steps: list[SimulationStep] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def validate_program(self):
        known = set()
        for parameter in self.parameters:
            if (parameter.key in known or parameter.low >= parameter.high
                    or not parameter.low <= parameter.value <= parameter.high):
                raise ValueError("Each parameter needs a unique key and a valid initial range.")
            known.add(parameter.key)
        if self.axis not in known or not 1 <= sum(bool(step.label) for step in self.steps) <= 3:
            raise ValueError("Choose an input axis and label one to three output series.")
        for step in self.steps:
            arity = 1 if step.op in {"abs", "exp", "sqrt", "cos", "sin"} else 2
            if (step.key in known or len(step.args) != arity
                    or any(arg not in known for arg in step.args if isinstance(arg, str))):
                raise ValueError("Use the operator's arity and previously defined operands.")
            known.add(step.key)
        return self


class ComparisonRow(Contract):
    label: Label
    text: str = Field(min_length=1, max_length=1600)


class SourceBlock(InlineBlock):
    kind: Literal["timeline", "compare"]
    rows: list[ComparisonRow] = Field(min_length=2, max_length=24)


class AlgorithmFrame(Contract):
    label: Label
    values: list[Value] = Field(min_length=1, max_length=48)


class AlgorithmBlock(InlineBlock):
    kind: Literal["algorithm"]
    frames: list[AlgorithmFrame] = Field(min_length=2, max_length=64)
    language: Language = "python"
    source: Code | None = None


class EditorBlock(InlineBlock):
    kind: Literal["code"]
    language: Language
    source: Code


class StudyBlock(InlineBlock):
    kind: Literal["study"]
    goal: str = Field(min_length=3, max_length=240)


Widget = Annotated[
    SliceBlock | CurveBlock | SimulationBlock | SourceBlock | AlgorithmBlock
    | EditorBlock | StudyBlock,
    Field(discriminator="kind"),
]
MessageBlock = MarkdownBlock | Widget
_WIDGET = TypeAdapter(Widget)
_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})([^\n]*)$", re.M)


def _controls(block):
    if isinstance(block, SimulationBlock):
        return {p.key: ("number", p.low, p.high, p.value) for p in block.parameters}
    if isinstance(block, CurveBlock):
        return {k: ("number", -10, 10, v) for k, v in zip("abc", block.coefficients, strict=True)}
    if isinstance(block, AlgorithmBlock):
        return {"frame": ("step", len(block.frames))}
    if isinstance(block, SourceBlock):
        if block.kind == "timeline":
            return {"frame": ("step", len(block.rows))}
        return {"term": "text"}
    if isinstance(block, SliceBlock):
        return dict.fromkeys(("start", "stop", "step"), "index")
    return {}


def _validate_links(blocks):
    pending = None
    for block in blocks:
        if isinstance(block, MarkdownBlock) and not block.text.strip():
            continue
        if pending is not None:
            if (not isinstance(block, InlineBlock) or block.group != pending.group
                    or block.link != pending.link):
                raise ValueError("Linked controls need an adjacent peer in the same group.")
            first, second = _controls(pending), _controls(block)
            if any(k not in first or first[k] != second.get(k) for k in pending.link):
                raise ValueError("Linked controls must share input type, range and initial value.")
            pending = None
        elif isinstance(block, InlineBlock) and block.link:
            if not block.group or len(set(block.link)) != len(block.link):
                raise ValueError("Linked controls need a group and unique keys.")
            pending = block
    if pending is not None:
        raise ValueError("Missing linked component.")


def _inline_ranges(text: str):
    """Match the chat renderer's top-level Markdown fences, including longer examples."""
    opening = None
    for line in _FENCE.finditer(text):
        indent, marker, info = line.groups()
        if opening is None:
            opening = line
            inline = not indent and marker == "```" and info.strip() == "leornian-ui"
            continue
        if marker[0] != opening[2][0] or len(marker) < len(opening[2]) or info.strip():
            continue
        if inline and not indent and marker == "```":
            yield opening.start(), text[opening.end() + 1:line.start()], line.end()
        opening = None


def message_blocks(text: str, *, study=False) -> list[MessageBlock]:
    blocks = []
    keys = set()
    offset = 0
    for start, body, end in _inline_ranges(text):
        if len(body) > 24000 or len(keys) >= 8:
            raise ValueError("Inline content exceeds the message budget.")
        widget = _WIDGET.validate_json(body, strict=True)
        if widget.id in keys or (isinstance(widget, StudyBlock) and not study):
            raise ValueError("Duplicate or unavailable inline component.")
        keys.add(widget.id)
        if start > offset:
            blocks.append(MarkdownBlock(text=text[offset:start]))
        blocks.append(widget)
        offset = end
    if offset < len(text):
        blocks.append(MarkdownBlock(text=text[offset:]))
    _validate_links(blocks)
    return blocks


_LOCAL_CONTROLS = {
    "slice": "start, stop and nonzero step inputs, Python index highlighting and result",
    "quadratic": "live graph y=ax²+bx+c with three sliders a,b,c from -10 to 10 in steps of 0.1",
    "timeline": "step buttons and a slider displaying each labelled entry",
    "compare": "side-by-side source texts with a local text filter",
    "algorithm": "step buttons and a slider for labelled frames, editable source when supplied",
    "code": "a local editable code example",
    "simulation": (
        "parameter sliders, a shared sampled graph and live values for labelled calculations "
        "(angles in radians, gaps for undefined values). This is a numerical simulation."
    ),
}


def demo_review_instruction(text: str) -> str:
    """Describe only controls that the host will actually mount for this candidate."""
    if "```leornian-ui" not in text:
        return ""
    kinds = dict.fromkeys(
        block.kind for block in message_blocks(text) if isinstance(block, InlineBlock)
    )
    if not kinds:
        return ""
    controls = "; ".join(f"{kind}: {_LOCAL_CONTROLS[kind]}" for kind in kinds)
    return (
        " Host-verified display capability: the validated leornian-ui blocks in candidate.text "
        "will render inline on publication, including on quiet and conversation surfaces. "
        f"Supported here: {controls}. These local demonstrations need no artifact handle or "
        "preparation receipt. Check their data, controls, claims, teaching scope and exposure "
        "under the assigned checks. They do not run code, grade, submit or prove learning."
    )


DEMO_INSTRUCTION = (
    " For suitable interactive explanations, insert a fenced leornian-ui JSON block in "
    'the prose, e.g. ```leornian-ui\\n{"v":1,"id":"curve","title":"y=ax²+bx+c",'
    '"kind":"quadratic","coefficients":[1,0,0]}\\n``` with real line breaks. Use unique '
    "short ASCII ids. Other kinds: slice with items (numbers or short strings), timeline "
    "or compare with rows [{label,text}], algorithm with frames [{label,values}] and "
    "optional source and language, code with language and source. Languages: python, java, "
    "javascript, typescript, go, csharp, c, cpp, rust, bash. Java entry class: Main. "
    "Same group on adjacent blocks "
    "pairs their layout. For live synchronization give both adjacent blocks an identical "
    'link array, e.g. "link":["a"] for two quadratic plots with the same initial a. '
    "Allowed keys: quadratic a,b,c; simulation parameter keys (matching ranges and values); "
    "timeline/algorithm frame (same length); slice start,stop,step; compare term. "
    "Local demonstrations only. No HTML, commands, grades, invented sources or claims of execution."
)
SIMULATION_INSTRUCTION = (
    "\nThe current reply supports an additional native leornian-ui kind for numerical "
    "experiments. When the learner requests an interactive simulation, put a working "
    'kind "simulation" directly in the message instead of a code listing or HTML. Example:\n'
    '```leornian-ui\n{"v":1,"kind":"simulation","id":"distance","title":"Distance",'
    '"axis":"t","parameters":[{"key":"t","label":"Time (s)","low":0,"high":5,"value":1}],'
    '"steps":[{"key":"d","op":"mul","args":["t",2],"label":"Distance (m)"}]}\n```\n'
    'Use the requested quantities and language. Choose one parameter key as axis. '
    'Use unique ASCII variable names beginning with a letter. Args are numbers or earlier '
    'keys. Binary ops: add,sub,mul,div,pow. Unary: sqrt,abs,exp,sin,cos (radians). '
    'Only label 1-3 final steps with units to plot them. Max 6 parameters, 32 steps. '
    'Start at a defined value and describe assumptions. A simulation is not an observation.'
)
STUDY_INSTRUCTION = (
    " When the user wants a structured course, propose it with a leornian-ui block of "
    'kind "study" with v=1, id, title and goal in their language. Only the learner can '
    "confirm it. Answer ordinary questions directly without requiring a course or research."
)


def wants_demo(text):
    return wants_simulation(text) or bool(re.search(
        r"交互|演示|拖动|滑块|切片|二次函数|函数图|时间线|时间轴|史料对比|逐步播放|"
        r"\b(interactive|simulate|timeline|slicing|quadratic|visuali[sz]e|playback)\b",
        text, re.I,
    ))


def wants_simulation(text):
    return bool(re.search(
        r"仿真|数值模拟|模拟器|波形|振动图|衰减曲线|参数实验|"
        r"\b(simulator|simulation|waveform|oscillat(?:ion|or))\b", text, re.I,
    ))
