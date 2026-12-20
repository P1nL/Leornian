from typing import Literal

from pydantic import Field

from leornian.shared_kernel.contracts import Contract

TeachingFramework = Literal[
    "engineering", "concept", "mathematics", "language", "science", "humanities", "creation",
]
GeneralAbility = Literal[
    "理解", "运用", "推理", "综合", "评价", "设计", "表达", "迁移", "自主学习",
]
EngineeringDimension = Literal["computing", "reading", "design", "verification", "leadership"]


class CompetencyDefinition(Contract):
    id: str
    version: str = "1"
    framework: TeachingFramework
    title: str
    general: tuple[GeneralAbility, ...]
    behavior: str
    criteria: str
    evidence: str
    engineering_dimension: EngineeringDimension | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    prerequisites: tuple[str, ...] = ()
    related: tuple[str, ...] = ()


_DEFINITIONS = (
    CompetencyDefinition(
        id="engineering.requirements", framework="engineering", title="约定需求与边界",
        engineering_dimension="design",
        general=("理解", "设计", "表达"), behavior="把使用者的目标转成可检查的场景。",
        criteria="列出成功与失败的条件，说明取舍。", evidence="验收示例和边界说明",
    ),
    CompetencyDefinition(
        id="engineering.implementation", framework="engineering", title="实现与验证",
        engineering_dimension="computing",
        general=("运用", "设计"), behavior="实现一项约定行为并核对实际结果。",
        criteria="能重现核心流程并指出结果偏差。", evidence="可运行版本和验证记录",
        related=("concept.application",),
    ),
    CompetencyDefinition(
        id="engineering.resilience", framework="engineering", title="故障处理与恢复",
        engineering_dimension="verification",
        general=("推理", "设计", "迁移"), behavior="识别失败边界，选择恢复策略并验证状态。",
        criteria="能解释失败影响，演示恢复并核对数据完整性。", evidence="故障场景和恢复前后对照",
        related=("engineering.exceptions", "engineering.regression"),
    ),
    CompetencyDefinition(
        id="engineering.exceptions", framework="engineering", title="异常处理",
        engineering_dimension="verification",
        general=("运用", "推理", "迁移"), behavior="区分可处理和应传播的异常并验证两条路径。",
        criteria="在所用语言中保留错误原因，正确释放资源。", evidence="异常分支、输入和运行结果",
        related=("engineering.resilience",),
    ),
    CompetencyDefinition(
        id="engineering.regression", framework="engineering", title="变更与回归验证",
        engineering_dimension="verification",
        general=("评价", "设计"), behavior="分析变更影响，用旧数据和新场景验证行为。",
        criteria="检查能识别错误变更并覆盖原有约定。", evidence="变更前后的回归记录",
        prerequisites=("engineering.implementation",), related=("engineering.resilience",),
    ),
    CompetencyDefinition(
        id="engineering.delivery", framework="engineering", title="交付与复现",
        engineering_dimension="leadership",
        general=("综合", "表达"), behavior="在约定的环境复现可用成果并说明操作限制。",
        criteria="能按交付说明复现主要流程，标明真实使用与演练的范围。",
        evidence="交付版本和试用记录",
        prerequisites=("engineering.implementation",),
    ),
    CompetencyDefinition(
        id="engineering.algorithm", framework="engineering", title="设计并实现算法",
        engineering_dimension="computing", general=("推理", "设计", "运用"),
        behavior="选择数据结构，推演关键步骤并写出可运行的算法。",
        criteria="在新输入和边界条件下验证结果，解释开销与取舍。",
        evidence="独立实现、状态推演和边界结果",
    ),
    CompetencyDefinition(
        id="engineering.reading", framework="engineering", title="阅读并局部修改已有代码",
        engineering_dimension="reading", general=("理解", "推理", "运用"),
        behavior="沿真实调用路径解释状态变化，定位一处需要修改的行为。",
        criteria="修改前预测影响，修改后核对预期和原有行为。", evidence="预测、局部差异和核对结果",
    ),
    CompetencyDefinition(
        id="engineering.architecture", framework="engineering", title="系统设计与技术选型",
        engineering_dimension="design", general=("综合", "设计", "评价"),
        behavior="从需求和约束划分职责并比较可行方案。",
        criteria="解释关键取舍及条件变化后需要调整的部分。", evidence="备选方案与决策依据",
    ),
    CompetencyDefinition(
        id="engineering.data", framework="engineering", title="数据与接口建模",
        engineering_dimension="design", general=("设计", "推理"),
        behavior="定义实体关系、接口输入输出和一致性约束。",
        criteria="以正常和冲突场景核对边界、错误反馈与数据完整性。",
        evidence="模型、接口约定及反例",
    ),
    CompetencyDefinition(
        id="engineering.diagnosis", framework="engineering", title="诊断程序故障",
        engineering_dimension="verification", general=("理解", "推理", "评价"),
        behavior="复现偏差，提出可区分的原因并用观察缩小范围。",
        criteria="定位根因，说明证据如何排除其他解释并验证修正。",
        evidence="复现条件、判别步骤及修复验证", related=("engineering.regression",),
    ),
    CompetencyDefinition(
        id="engineering.tests", framework="engineering", title="设计可判别的测试",
        engineering_dimension="verification", general=("设计", "评价"),
        behavior="从需求推导边界、反例和可观察的预期结果。",
        criteria="说明测试如何识别具体错误并核对实际结果。", evidence="用例、预期和检验依据",
        related=("engineering.regression",),
    ),
    CompetencyDefinition(
        id="engineering.ai_leadership", framework="engineering", title="主导 AI 工程协作",
        engineering_dimension="leadership", general=("设计", "评价", "表达"),
        behavior="拆分任务，约定委托边界，审查并纠正 AI 提议。",
        criteria="指出方案和要求的偏差，依据验证结果作出验收决定。",
        evidence="任务约束、审查判断、纠错与验收记录",
    ),
    CompetencyDefinition(
        id="engineering.git", framework="engineering", title="审查、提交与恢复版本",
        engineering_dimension="leadership", general=("运用", "评价", "自主学习"),
        behavior="审查差异，按变更意图选择提交边界并保留恢复点。",
        criteria="说明提交包含的变化，验证恢复结果并保留无关修改。",
        evidence="选定的差异、提交说明和恢复核对记录",
    ),
    CompetencyDefinition(
        id="concept.boundary", framework="concept", title="辨析概念边界",
        general=("理解", "推理"), behavior="比较正反例，指出决定分类的条件。",
        criteria="能用反例解释适用范围。", evidence="分类理由和反例",
        related=("mathematics.counterexample",),
    ),
    CompetencyDefinition(
        id="concept.application", framework="concept", title="应用概念作出预测",
        general=("运用", "迁移"), behavior="用概念解释新情境并预测条件变化的影响。",
        criteria="预测有依据，能说明与原例的差异。", evidence="新情境中的预测与解释",
        prerequisites=("concept.boundary",), related=("engineering.implementation",),
    ),
    CompetencyDefinition(
        id="mathematics.counterexample", framework="mathematics", title="检验数学命题",
        general=("推理", "评价"), behavior="检验边界并构造满足前提的反例。",
        criteria="反例满足全部假设且使结论失效。", evidence="反例及逐项核对",
        related=("concept.boundary",),
    ),
    CompetencyDefinition(
        id="mathematics.proof", framework="mathematics", title="构造数学论证",
        general=("推理", "综合", "表达"), behavior="从假设推出结论，逐步说明依据。",
        criteria="推导覆盖适用范围，关键步骤有理由。", evidence="证明与条件检查",
    ),
    CompetencyDefinition(
        id="language.comprehension", framework="language", title="理解语境与意图",
        general=("理解", "推理"), behavior="从语境辨认意图，复述关键要求并澄清歧义。",
        criteria="保留对方的限制与态度。", evidence="复述和澄清问题",
    ),
    CompetencyDefinition(
        id="language.interaction", framework="language", title="情境交流",
        general=("表达", "迁移"), behavior="根据对象调整表达并回应意料之外的追问。",
        criteria="对方能准确复述约定，表达符合语境。", evidence="对话、追问和重述",
        prerequisites=("language.comprehension",),
    ),
    CompetencyDefinition(
        id="science.design", framework="science", title="设计可检验的探究",
        general=("设计", "推理"), behavior="明确变量和比较条件，提出可被观测推翻的预测。",
        criteria="能区分主要影响因素并说明控制方法。", evidence="假设、变量表和观测方案",
    ),
    CompetencyDefinition(
        id="science.inference", framework="science", title="分析观测与不确定性",
        general=("综合", "评价"), behavior="根据记录比较解释并估计误差影响。",
        criteria="区分实测、模拟和推断，结论限于证据范围。",
        evidence="原始记录、误差分析和修正结论",
        related=("humanities.argument",),
    ),
    CompetencyDefinition(
        id="humanities.source", framework="humanities", title="辨析来源与语境",
        general=("理解", "评价"), behavior="核对材料的形成背景，区分原始记载和后人解释。",
        criteria="指出哪些细节支持判断以及尚存的疑点。", evidence="原文或画面细节与出处说明",
    ),
    CompetencyDefinition(
        id="humanities.argument", framework="humanities", title="比较材料形成论证",
        general=("综合", "表达", "评价"), behavior="比较相互冲突的材料并修正论点。",
        criteria="关键主张能追溯到材料，并回应反方证据。", evidence="对读记录与有保留的论证",
        prerequisites=("humanities.source",), related=("science.inference",),
    ),
    CompetencyDefinition(
        id="creation.prototype", framework="creation", title="构思与试作",
        general=("设计", "表达"), behavior="围绕受众和意图比较不同表现手法并试作。",
        criteria="能说明具体选择如何服务表达意图。", evidence="草稿、试作和取舍说明",
    ),
    CompetencyDefinition(
        id="creation.revision", framework="creation", title="依据反馈修订作品",
        general=("评价", "自主学习"), behavior="分析受众反馈，选择修订方向并比较效果。",
        criteria="说明采纳或保留的理由，以作品变化检验意图。", evidence="版本对照、反馈和修订说明",
        prerequisites=("creation.prototype",),
    ),
)


def competency_catalog() -> list[CompetencyDefinition]:
    return list(_DEFINITIONS)


DEFINITIONS = {(entry.id, entry.version): entry for entry in _DEFINITIONS}
