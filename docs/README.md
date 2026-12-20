# Leornian 文档入口

了解产品可先读[愿景](product/vision.md)和[学习者旅程](product/learner-journey.md)。设计课程从[课程设计](education/curriculum-design.md)开始。开发前核对[架构基线](architecture/overview.md)、[开发约束](../AGENTS.md)和[演进路线图](roadmap/evolution.md)。

2026-12-17 确认综合学习平台的设计方向。当前版本、已实现范围与验收限制见[仓库说明](../README.md#当前状态)。下表按文档的主要职责组织，规则变更时更新其所属文档，其他页面通过链接引用。

## 产品与学习体验

| 文档 | 负责的内容 |
|---|---|
| [产品愿景](product/vision.md) | 目标用户、学习目的与长期成果 |
| [产品范围](product/scope.md) | 已确认范围、暂缓方向、现有交付及阶段约束 |
| [学习原则](product/learning-principles.md) | 学员选择、主动教学、AI 参与与证据边界 |
| [学习者旅程](product/learner-journey.md) | 从模糊目标到完整实践，提问、中断、恢复和轻量探索 |

## 教学设计

| 文档 | 负责的内容 |
| --- | --- |
| [能力体系](education/competency-system.md) | 通用能力、学科框架、目标深度与个人能力图谱 |
| [教学框架](education/pedagogy-frameworks.md) | 按学科、目的和任务组合教法 |
| [课程设计](education/curriculum-design.md) | 目标探索、成果与能力覆盖、独立审核及路线修订 |
| [人机协作](education/human-ai-collaboration.md) | 学员责任、AI 帮助方式和任务内的分工调整 |
| [学习评价](education/learning-assessment.md) | 进度、独立能力、协作能力、成果质量及证据条件 |

## 架构与决策

| 文档 | 负责的内容 |
| --- | --- |
| [架构基线](architecture/overview.md) | 模块、数据归属、通信、运行时、状态机与历史合同 |
| [教学 Skill](architecture/skill-system.md) | 专业方法的发现与加载、宿主调度、权限和实际交付 |
| [教学编排](architecture/teaching-orchestration.md) | Tutor 决策、事件先后、工件操作、续教及恢复 |
| [上下文与缓存](architecture/context-and-cache.md) | 三路请求、角色隔离、模型通道与对照口径 |
| [ADR 0001](decisions/0001-project-baseline.md) | 独立项目、原生运行时与模块化单体 |
| [ADR 0002](decisions/0002-general-learning.md) | 以学习成果组织多学科课程的取舍 |
| [ADR 0003](decisions/0003-skill-architecture.md) | 教学 Skill 和确定性宿主调度的取舍 |

## 实施与验收

| 文档 | 负责的内容 |
| --- | --- |
| [V4 建设与验收清单](roadmap/v4.md) | 最终产品决策、架构依赖、批次状态、场景实测和恢复位置 |
| [阶段演进路线图](roadmap/evolution.md) | 第四阶段基础、后续建议顺序、依赖和退出条件 |
| [第四阶段 PRD](phase-4/prd.md) | 教材驱动的对话式学习、本机环境、P4-FR 需求与完成条件 |
| [第四阶段 spec](phase-4/spec.md) | 教材 RAG、增量续检与通知、工件、复习、主动教学及本机执行合同 |
| [第四阶段 IMP](phase-4/imp.md) | 交付包、实施工作包、[状态维护](phase-4/imp.md#6-状态维护)与[执行顺序](phase-4/imp.md#执行顺序) |
| [内置学习资料目录](phase-4/source-catalog.md) | 资料目录与来源管理 |
| [DeepTutor 复用](integrations/deeptutor-reuse.md) | 当前产品入口与 Leornian 课程模块的衔接 |
| [LibreChat 功能承载方案](phase-4/ui-design.md) | 历史界面方案与现有复用组件的工作台 |
| [后端评测记录](../backend/evaluations/README.md#三路缓存与生题质量评测) | 真实样本、离线回放、实验布局和质量限制 |

第四阶段需求、合同和实施工作沿用 P4-FR 编号追踪。新阶段在具体功能接入时确定接口、表和依赖版本，按实现、离线验证、真实集成和产品验收分别更新进度。
