# Leornian

<img src="apps/web/public/brand/leornian-brand.jpg" alt="Leornian 品牌标志" width="160" />

Leornian 是面向多学科的 AI 综合学习平台。学员可以从一个模糊的愿望出发，和 Tutor 一起明确想做成的事，在实践中学习、验证结果，逐渐具备独立解决问题和主导 AI 协作的能力。编程是首个深度建设和验收的领域。

[学习者旅程](docs/product/learner-journey.md) · [工作区使用指南](apps/web/README.md) · [文档索引](docs/README.md) · [演进路线](docs/roadmap/evolution.md)

## 当前状态

**2026-12-21 · V4 阶段性交付** · [逐项交付与验收清单](docs/roadmap/v4.md)

原清单 52 项中 48 项达到各自验收条件，含 34 项正式界面旅程和 14 项真实资源或执行场景。长课性能、资料人工核验和跨流程费用对照仍有缺口，真人长期保持待观察。按本次收尾决定，后续优化由使用反馈驱动。

普通对话和独立作品默认直接协作，系统课程默认学习指导，课程实践作品默认边做边学。建立会话后在输入栏左下角调整协作方式、批准策略和操作权限。可在原消息中选择文件、批准、拒绝或调整要求。等待 180 秒后任务挂起，稍后可从原消息继续。

从「＋ → 作品」创建独立作品、打开已有工程或关联课程。作品抽屉支持多文件编辑、旧选区讨论、差异与针对性撤销。Windows 桌面端可协作使用本机终端和 Git。本机隔离 Runner 新增 C、C++、Rust、科学计算、Bash 和 Git 实验。Linux 容器内的开发 API 只能访问其自身环境，打开 Windows 目录需要运行在设备上的 API。[桌面运行和验证](apps/desktop/README.md#在-windows-上验证本地作品)

新课程约定需要学员亲自完成的判断、需要理解和监督的工作、可委托 AI 的步骤及最终成果标准。个人独立表现、AI 协作表现、成果质量与学习进度分别核对，已确认课程沿用原有标准。正式评阅按提交时的内容快照核验。

**2026-12-20 · V4-R 仓库重构**

正式产品前端在 `apps/web`。Next.js 直接读取仓库内的页面、工作区及设置源码。课程面板位于 `packages/course-ui`，复用同一套视觉组件和公开 API 类型。克隆后从根目录用 pnpm 恢复依赖即可构建，前端开发和桌面打包都使用这份源码。

教学交付入口保留在 `TeachingDelivery`。规划复核、作者请求、候选解析、独立审核和教学规则分别由对应文件维护。模型上下文按布局版本、快照、事件与已发布历史组织。已有课程仍按创建时的协议解释历史。

资料任务等待配置、覆盖检查结果或外部回执时，调度器与 Worker 使用相同的就绪条件。原检索结果就绪后可直接完成验证。调度器升级前后的本机开发库各观察 30 分钟，资料步骤新增从 1,445 条降到 0 条，原有的未知回执保留。该样本反映的是空闲期间的重复处理。[调度与恢复](docs/architecture/overview.md#资料任务的唤醒条件)

**当前学习能力**

- 首次设置选好语言模型即可进入工作区。OCR、向量检索、重排及本机运行环境按需配置。
- 普通对话可确认转入系统学习，保留原分支上下文。原附件可按用途选为本课资料。路线经单独确认后开始教学。
- 学习节点支持主动讲解、提问、练习、暂停与恢复。回复中可操作函数图、数值模拟、算法步骤、代码、时间线和材料对照。阅读与笔记复用消息组件。
- 路线导师手册保留本路线的教学策略、易错点和跟进事项。学员可在「设置 → 记忆」核对依据、更正或移除内容。[路线导师手册](apps/web/README.md#路线导师手册)
- 课程作品支持多文件草稿、差异对照、选区修改、本机试跑、版本恢复和交付包。个人独立表现、AI 协作表现和成果质量分别记录。[课程作品与评阅](apps/web/README.md#课程作品与评阅)
- 本机资料支持关键词、章节与原文定位。配置专业服务后可使用 OCR、精确向量检索和重排。新安装使用带 pgvector 的 PostgreSQL 15，标准 PostgreSQL 15 可复用已有数组索引数据。[材料配置与检索实测](docs/integrations/deeptutor-reuse.md#课程资料策略与设置合同)

**验收边界**

V4 使用合成学员和独立测试库。只配置 `gpt-6.1-sol` 时，完整样本完成 8 节点、30 轮教学、暂停恢复和历史核对。教学缓存命中率 25.73%，平均模型等待 41.04 秒，尚未达到性能目标。后续改进组有中断，分开报告。正式产品界面通过自动化验证，包含真实模型与受控模型场景。真人长期保持、资料人工核对和缺失的计费回执单列。[实验条件和中断记录](backend/evaluations/README.md#v4-八节点完整长课) · [资料检索结果](backend/evaluations/README.md#v4-三档检索与重排回放)

## 本地启动

源码开发使用 PowerShell 7、Docker Desktop 的 Linux 容器、Python 3.12、uv、Node.js 24 和 pnpm 10。桌面分发见 [Windows 桌面工作区](apps/desktop/README.md#windows-桌面工作区)。

### 首次配置

在仓库根目录执行以下命令。已有 `.env` 时沿用原配置。

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    $password = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
    [IO.File]::WriteAllText((Join-Path $PWD .env), "LEORNIAN_POSTGRES_PASSWORD=$password`nLEORNIAN_POSTGRES_IMAGE=pgvector/pgvector:pg15`n")
}
uv sync --directory backend --frozen
pnpm install --frozen-lockfile
.\start.ps1 -Backend -BuildBackend -SkipRunner
```

第一次启动会准备当前项目的数据卷、迁移和工作区。需要执行代码时，按 [Runner 开发配置](services/runner/README.md#开发控制器启动)设置独立的 `LEORNIAN_RUNNER_TOKEN` 后重新启动后端与控制器。学员代码只在受限的本机环境内运行。

### 日常开发

分别在两个终端运行后端和前端。已经启动的服务可以复用。

```powershell
.\start.ps1 -Backend
```

```powershell
.\start.ps1 -Frontend
```

打开[本地学习空间](http://127.0.0.1:5184/programming/study)。`-Frontend` 和 `pnpm dev` 都使用 5184，主页面热更新，课程面板在相关源码变化后重编。首次从 V3.1 切换时，在原终端退出旧前端，再从当前仓库启动。

| 操作 | 命令 |
| --- | --- |
| 单独开发时一起启动 | `.\start.ps1` |
| 重建后端 | `.\start.ps1 -Backend -BuildBackend` |
| 只运行后端服务，跳过本机控制器 | `.\start.ps1 -Backend -SkipRunner` |
| 固定构建验收，使用 5185 | `.\start.ps1 -Acceptance` |
| 构建正式前端 | `pnpm build` |
| 启动正式前端 | `pnpm web:start` |
| 检查服务和构建 | `pnpm web:doctor` |
| 停止本项目后台服务，保留数据卷 | `docker compose --env-file .env -f infra/compose.yaml stop` |

Web 和 API 仅绑定本机。API 默认使用 8088，PostgreSQL 使用 5448，Redis 使用 6388。默认 Compose 子网为 `10.83.44.0/24`，冲突时可在 `.env` 配置 `LEORNIAN_SUBNET`。旧标准 PostgreSQL 15 环境可用 `LEORNIAN_POSTGRES_IMAGE=postgres:15` 延续现有部署。

开发前端和固定验收版本共享后端及工作区。并行开发时分别使用自己的测试会话。重启前确认服务归属、正在进行的真实调用和浏览器验收。

### 身份与本机数据

本机前端在服务端管理学员会话。旧版本 `.local/deeptutor-owner` 和 `.local/deeptutor-runtime` 仍是既有身份和工作区的兼容存储位置。学习记录、资料与任务回执各自沿用原有的数据卷。请使用同一主机名访问工作区。

控制器日志位于 `.runtime/development-runner/`。`Ctrl+C` 停止当前前端，启动脚本同时通知由本次启动的控制器完成清理。后台服务由 Compose 管理。

## 仓库结构

| 路径 | 职责 |
| --- | --- |
| [apps/web](apps/web/README.md) | 产品前端、聊天、工作台、设置、阅读与课程宿主 |
| [packages/course-ui](packages/course-ui/package.json) | 课程面板、工件、练习与版本化呈现合同 |
| [packages/api-contracts](packages/api-contracts/package.json) | Leornian OpenAPI 和 TypeScript 类型 |
| [apps/desktop](apps/desktop/README.md) | Windows 桌面构建、首次引导与 Tauri 外壳 |
| [backend](backend/README.md) | API、Worker、业务模块、运行时和数据库迁移 |
| [services/runner](services/runner/README.md) | 本机执行控制器和受限环境 |
| [infra](infra/compose.yaml) | 本地服务及持久化配置 |
| [archive/librechat](archive/librechat/README.md) | 归档界面与独立工程工具 |
| [docs](docs/README.md) | 产品、教学、架构、阶段验收和历史记录 |

## 已确认的方向

- 学员决定目标和范围。Tutor 明确成果与必要的支撑能力，再设计路线。教材按需补充，精确引文取自已核对的原文。
- 学科共享教学与评价流程，各自决定合适的实践形式。学习时长、焦点与闲置情况不参与能力裁决。
- 新能力优先复用自然语言、消息内交互、已有右侧工作区和设置入口。专业信息按需展开。
- Tutor 管教学策略，Agent Runtime 管运行机制。业务模块通过公开合同协作，各自持有数据及裁决权。业务进度、外部调用结果与执行许可分别保存。
- 外部调用结果未知时保留 UNKNOWN。队列重投或租约到期仅唤醒已授权的工作，原回执须先核对。

## 验证

在仓库根目录运行以下命令。

```powershell
pnpm check
pnpm test
pnpm build
```

`pnpm check` 检查主界面和课程面板类型。`pnpm test` 覆盖消息、设置、课程组件与首次启动。`pnpm web:check` 对运行中的正式构建核对中英文文案及入口脚本体积，可通过 `DT_TEST_SHELL_PORT` 指定端口。

### 跨端与归档验证

安装过后端锁定依赖后，`pnpm --filter @leornian/web test:node` 可检查路由、流式消息、设置、国际化与工作区 Python 库的兼容性。`pnpm --filter @leornian/web contracts:check` 核对工作区协议生成文件。

`pnpm desktop:product-web` 为 Windows 包生成独立的前端服务。`pnpm desktop:check` 和 `pnpm desktop:test` 检查桌面工程。

`pnpm librechat:components` 启动历史组件工作台。`pnpm librechat:test` 使用归档工程自身的依赖，具体路径见[归档说明](archive/librechat/README.md)。

变更后端公开合同后运行 `pnpm contracts`。课程交互合同更新后运行 `pnpm --filter @leornian/course-ui contracts`。旧工作区 API 的兼容协议见[前端合同说明](apps/web/contracts/README.md)。

后端数据库测试使用单独的 `leornian_test` 和 `LEORNIAN_TEST_DATABASE_URL`。运行浏览器联验前先构建前端，再用临时工作区、独立学员和临时端口运行。

```powershell
uv run --directory backend --frozen pytest -q tests/test_boundaries.py
$env:LEORNIAN_DT_BROWSER_TEST = '1'
uv run --directory backend --frozen pytest -q tests/test_web_browser.py
```

浏览器流程使用离线模型样例。真实模型实验单独记录请求、响应、授权、用量和未决样本。详见[评测说明](backend/evaluations/README.md)。

## 阅读入口

- [产品愿景](docs/product/vision.md) · [产品范围](docs/product/scope.md) · [学习原则](docs/product/learning-principles.md)
- [课程设计与能力覆盖](docs/education/curriculum-design.md) · [学习评价](docs/education/learning-assessment.md)
- [架构基线](docs/architecture/overview.md) · [教学 Skill](docs/architecture/skill-system.md) · [上下文与缓存](docs/architecture/context-and-cache.md)
- [项目决策](docs/decisions/0001-project-baseline.md) · [多学科决策](docs/decisions/0002-general-learning.md) · [Skill 调度决策](docs/decisions/0003-skill-architecture.md)
- [阶段演进与验收条件](docs/roadmap/evolution.md) · [V3.1 及更早的开发和验收记录](docs/history/v3.1.md) · [开发约束](AGENTS.md)
