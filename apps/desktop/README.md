# Desktop

## Windows 桌面工作区

打开 Leornian，按「欢迎 → 语言模型 → 本机运行」设置。模型页打开真正的提供方和默认模型设置；保存配置不会发送测试消息。配置可稍后完成，模型回答需要可用的连接。只想聊天、阅读或写笔记时，在最后一页直接选「进入学习空间」，不用启用 WSL，也不用安装 Docker Desktop。

在「本机运行」页，缺少 WSL 2 时点「安装」。桌面端优先从 [微软的 WSL 发布页](https://github.com/microsoft/WSL/releases/tag/3.0.5)取得对应架构的固定版本 MSI，网络失败或下载不完整时切换到香港 GitHub 加速线路；两个来源必须匹配同一个内置官方 SHA-256。已有 WSL 软件包时不重复下载。Windows 单独请求管理员权限，不安装 Ubuntu，也不自动重启。普通浏览器不能代替系统授权，按钮会显示管理员终端命令。

「环境配置 → 配置」准备专用 Runner、申请本机 Python 标准库环境，并允许三个对话入口按需运行 Python；浏览器可使用已连接的 Runner，不能代替桌面端导入发行版。只有 Runner 在线、环境验证通过且对话许可有效时才显示已配置。课程额外依赖仍按路线授权。重启后引导回到原步骤，完成后可从「设置 → 工作区 → 首次设置」重开。

### 在开发机组装 Windows 发行包

使用 Windows x64、项目的 Python 3.12 / uv、Node / pnpm、Rust / MSVC 和已准备的前端源码依赖。提供可再分发的 x64 PostgreSQL 二进制目录（包括 `bin`、`lib`、`share`，不含用户数据）。从仓库根目录的 PowerShell 7 执行：

```powershell
pnpm desktop:product-web
pnpm desktop:package --postgres-root 'D:\release-inputs\postgres'
$config = (Resolve-Path '.local/windows-product/tauri.product.json').Path
pnpm --dir apps/desktop exec tauri build --config $config --bundles nsis
```

打包脚本默认**只在构建机**用 Docker 构建并导出专用 WSL 根文件系统；已有该归档时传 `--runner-rootfs 'D:\release-inputs\runner-rootfs.tar'`。输出目录须为 `.local` 下的新目录，可用 `--output` 指定。Tauri 的 NSIS 安装包位于 `apps/desktop/src-tauri/target/release/bundle/nsis/`。旧 `package-native.py` 的 Compose/LibreChat 包不是当前产品入口。

桌面工作区使用随包 Node、Python、PostgreSQL、API、教学/资料 Worker 和 relay，不依赖全局 Docker、Python、Node 或 Redis。默认前端/API/数据库仅监听本机 `5203/8123/5463`；已有进程占用端口时不接管。数据库、工作区和首次设置保存在 `%LOCALAPPDATA%\Leornian\workspace-desktop`。只有选择准备隔离引擎才导入本应用的 `Leornian-Runner` WSL 2 发行版，不接管同名的其他发行版。关闭最后一个桌面窗口后，停止本应用的后台并保留数据。

开发验证覆盖：无 Docker 命令的运行环境启动工作区、通过本机消息队列完成任务、浏览器走完引导并重开，以及三个入口通过同一真实隔离 Runner 取得 Python 输出。未在干净 Windows 上执行启用 WSL、重启、导入专用发行版的整套流程；开发用 PostgreSQL 输入也不代表可公开发行的依赖清单。

### 在 Windows 上验证本地作品

使用上面的 Windows 发行包，打开「＋ → 作品 → 打开本地作品」。主机协作使用随包的 Windows API 和当前设备所有者身份。主机命令需要 PowerShell 7，工程使用的 Git、JDK 等由本机提供。`start.ps1 -Backend` 启动的 Linux 容器 API 会拒绝打开 Windows 目录，适合验证内部作品和常规学习流程。

在开发机上已有完整 `runtime` 时，可复用发行包中的服务入口。在 PowerShell 7 中为同一套应用服务指定独立状态目录。使用 `package-product.py` 的 `--frontend-port`、`--api-port` 和 `--database-port` 选择空闲端口。保持同一工作区的命令和目录配对，结束时用 `stop` 停止自己启动的实例。

```powershell
$resources = (Resolve-Path '.local/windows-product/runtime').Path
$state = Join-Path $PWD '.local/windows-product/acceptance-state'
$python = Join-Path $resources 'python/python.exe'
& $python -m leornian.bootstrap.product_desktop start --resources $resources --state $state
& $python -m leornian.bootstrap.product_desktop status --resources $resources --state $state
# 运行完本机验收后执行
& $python -m leornian.bootstrap.product_desktop stop --resources $resources --state $state
```

V4 打包阶段校验内嵌 Python 能加载 `win32file` 和 Windows 进程隔离模块。按正式依赖锁生成的 CPython 3.12.10 和 pywin32 312 在隔离状态目录完成了 API 就绪检查、实际作品打开、原件读取及写回。实际隔离命令运行 Python 得到 `92`，另一组命令验证了只回写授权项目内的 `result.txt`。本次使用独立测试数据库，尚未覆盖全新 Windows 安装后的完整升级过程。

2026-12-21 阶段交付在本机组装了独立的 Windows 体验包。使用 `tauri build --config $config --no-bundle` 时，将编译得到的 `leornian-desktop.exe` 放到此次打包输出目录，与 `runtime` 同级，可命名为 `Leornian.exe`。移动体验包时要一起保留该目录。桌面工作区使用独立的本机状态和模型配置，首次使用可跳过可选的隔离运行环境。

本机用隔离状态启动随包数据库、API、前台及资料 Worker、relay 和正式前端，分别回读 8123 的接口与 5203 的页面。桌面窗口进入聊天并可从资源菜单访问作品。第一次关闭后出现窗口消失而后台驻留，手动释放本次测试实例，下一次正常关闭。`a20af8e` 增加主窗口销毁时释放当前进程的工作区关联，并在退出时兜底。重新编译后通过标题栏关闭，进程退出，5203、8123 和 5463 均已释放。未在这次启动中导入 WSL 发行版或启用该实例的 Runner。

## 历史前端实现

技术：React、TypeScript、Vite、Tauri 2；JavaScript 与 Rust 依赖已初始化和锁定。

负责对话、课时、编辑器、练习和公开工件展示。通过 HTTP、快照和 SSE 读取服务端公开状态，不直接访问数据库，不自行认定评分、掌握度或任务完成。

公开 API 与事件类型由服务端 schema 生成，避免手工维护第二套相同合同。刷新与重连恢复服务端快照，不从本地 UI 推导业务事实。

## LibreChat 前端基础适配

2026-11-03 用户确认后续界面以 LibreChat 前端源码为基础，先独立固定来源并逐步适配，不立即替换本目录。当前应用/旧功能入口保持不变；下文暖色侧栏与工作区是现有实现记录，不再是后续迁移的视觉限制。

- 来源：官方 `https://github.com/LibreChat-AI/LibreChat.git`，固定提交 `f4154b649efa37e1345ccc517a4d8d1ed2178c82`；独立 checkout 在根仓库忽略的 `.local/upstream/LibreChat-f4154b6`。完整前端及三个配套包的依赖现已按 lock 安装并构建，安装生命周期脚本/prepare 未执行，未启动上游后台；来源工作树仍干净。首个布局切片采用的最小窗格结构与视图选择在 `src/librechat/ChatPane.tsx`，来源、适配范围及原始许可见同目录 `NOTICE.md`。
- 上游 client 不是单一组件：它依赖 private 的 `@librechat/chat`、`@librechat/client` 和 `librechat-data-provider`。client 使用 React 18，底层包 peer 范围包含 React 19；当前 Leornian React 19/pnpm/Vite 不整体改成上游 npm 工作区，也不运行包含 API 构建的整仓 frontend 脚本。
- 首个布局切片已接现有 App/Tutor 的本地身份、目标/会话、历史、幂等请求、任务状态、合格回复、取消及快照/SSE 恢复。`chat.html`/`src/chat-main.tsx` 是明确选择的独立入口，原 `index.html` 不切换；暂用既有视觉 token，尚不是完整 LibreChat 客户端/主题迁移。不引入上游认证、数据库、Agent Runtime、MCP 或执行系统，凭据仍走本人 Leornian 配置，不由页面直连模型。
- 模型设置、材料上传/来源、路线/课时、概念/Python 练习与 Gate、复习逐项迁移验收前，旧入口继续保留。通用聊天适配不是 `learning_artifact`/`allowed_actions`、CAS/幂等、评分/进度或本机执行能力的交付。
- 上游 Sandpack 路径包含外部资源/bundler，不能照搬为已合格预览；实际资源、隔离、桥接和原生 Tauri CSP 单独验证。当前不改变 `src-tauri/tauri.conf.json`，不放开远程 Runner 或任意联网代码。

根 `LICENSE` 为 MIT，根/client 包元数据声明 ISC；保留来源与原始通知并记录差异，实际采用部分及依赖发行前核对，不宣称整仓许可清理完成。完整技术边界见 [SPEC S02.1](../../docs/phase-4/spec.md#s021-前端来源与适配边界)，实施顺序见 [IMP WP06](../../docs/phase-4/imp.md#wp06对话内界面与重连恢复)。

### 完整客户端本机预览

2026-11-03 已安装并构建固定源码的完整 client，不是 `/chat.html` 的 ChatPane 切片。仓库根目录执行：

```powershell
pnpm librechat:preview
```

打开 `http://127.0.0.1:5182/c/demo-python-learning` 查看样例，`/c/new` 仍保留；仅绑定 127.0.0.1，可显式传入空闲端口。2026-11-07 接线后默认演示端口改为 5182，5180 用于真实基准入口。前台终端停止后服务即停止，不安装后台/开机服务。宿主位于 `archive/librechat/preview.mjs`，托管 `.local/librechat-preview/dist` 中基于完整上游客户端的演示构建，没有引入上游 API/数据库/Runtime。

**这是前端交互演示，而非 Leornian 功能入口。** 启动配置、显示身份、七段对话与两份 Markdown 材料均为明示的样例，真实业务仍在原入口。左侧可体验 Python 路线/代码、SQL、六种知识检查、演示与 HTML/CSS 预览、多文件项目、考试与复习；对应 spec 的八类工件均在消息内，不另建业务页面。菜单、任务、文件详情和附件中有配套交互。草稿、回答和演示历史只保存在当前标签页的 `sessionStorage`；刷新保留，不自动重发未知操作，也不产生真实运行、评分、复习日程或学习进度。完整入口见 [界面方案](../../docs/phase-4/ui-design.md#8-当前可体验的前端)。

集中调整样式可打开 `http://127.0.0.1:5182/__preview/artifacts`，或使用顶部学习菜单的“学习工件一览”。独立开发页列出八类/15 个工件样例和五项周边交互，支持筛选、目录定位及组件/选择器说明，直接复用原组件。主要修改 `archive/librechat/learning-demo.css`、`DemoUI.tsx`、`PracticeWorkbench.tsx` 和 `LearningArtifacts.tsx`；一览页本身的布局单独放在 `artifact-gallery.css`。修改后按下文命令重建预览、重启预览进程并刷新，不用重新安装依赖。

**头像 → 设置 → 模型配置**展示提供方、API 地址、API Key 位置与教学模型；材料模型、私有材料外发选项和高级参数按需展开，复用原设置样式、搜索与窄屏容器。API Key 输入仍禁用，只允许示例凭据占位、非秘密字段保存和经明确确认的前端测试模拟；成功/失败/未知均明示为样例，不代表真实连通。轮换/撤销保留历史。后续真实凭据、用途授权与计费测试接 WP02 合同。“本机执行”标签可体验一次引擎准备及单独的课程依赖授权，不安装系统组件或修改全局 SDK。

输入区仅提供明示的固定样例回复；附件仅选择内置材料。真实发送、上传、语音、执行及业务配置写入关闭，实际模型列表仍为空，请勿填写真实 API Key。宿主不加载 `.env`、转发请求或保存凭据，业务写入仍返回 403；连接 CSP 限同源且不注册 Service Worker。HTML/CSS 预览使用无权限 sandbox 和拒绝脚本/外部资源的 CSP，不沿用 Sandpack 的外部 bundler。

本机已有固定 checkout；需要重建时在仓库根目录用 PowerShell 7 执行以下前端专用命令，不运行包含 API/后台的整仓 `frontend`：

```powershell
Push-Location .local/upstream/LibreChat-f4154b6
$env:HUSKY = '0'
$env:SCARF_ANALYTICS = 'false'
npm ci --ignore-scripts --no-audit --no-fund --workspace=client --workspace=packages/data-provider --workspace=packages/client --workspace=packages/chat --include-workspace-root=false
npm run build:data-provider
npm run build:client-package
npm run build:chat
npm run build:client
Pop-Location
pnpm librechat:build-preview
pnpm librechat:preview
```

本机已有上游依赖时，只需在根目录执行 `pnpm librechat:build-preview` 更新演示构建，再重启自己启动的预览进程，不需重复安装。`archive/librechat/preview-overlay.mjs` 在构建时将版本受约束的局部增量加入上游模块；`LearningArtifacts.tsx`、`DemoChrome.tsx` 和 `ModelConfigurationPreview.tsx` 为演示内容，`demo-state.mjs` 仅管理标签页内的样例状态。不写入固定上游源码，也不覆盖原始 `client/dist`。

依赖和构建产物留在被忽略的 `.local`，不作为全局工具或 Leornian 工作区依赖；这些命令不自动克隆来源、升级 npm 或安装系统组件。本次无新增安装。宿主、覆盖层及演示状态验证：`node --test archive/librechat/preview.test.mjs archive/librechat/demo-state.test.mjs`，26 项通过。浏览器页面交互检查覆盖八类工件的主要流程、现有设置/任务/文件/菜单、390px 布局和预览隔离；整套浏览器脚本因工具访问根限制未运行，不将页面检查冒充整套 E2E。此前原客户端的主题、刷新、侧栏验证保持原边界，详情见 [根 README](../../docs/history/v3.1.md#librechat-学习与模型配置演示2026-11-03)。正式业务权威、持久状态和原生验收仍按 WP06 继续，不用该演示替代。

### 连接真实后台的完整前端

2026-11-07 已接线并启动 `http://127.0.0.1:5180/c/new`，保留已确认的 LibreChat 基准界面，连接同机 8088。真实身份、公开合同、快照/SSE 和原工件动作复用 Native 适配；5181 保留工程宿主，5178 保留旧功能入口，独立演示/工件一览为 5182。主库为 0050，原数据与历史回执保留。

`LearningChrome` 让演示与真实壳共用欢迎页、输入框和任务 popover；`BaselineLearning` 接真实回调，`NativeArtifacts` 继续处理原业务组件。当前源码的原学习菜单已接文件上传与受控来源、路线/课时、正式考核、补救后继、FSRS 复习和分维度学习记录；工程宿主使用同一批真实组件。下节介绍具体操作，更新现有宿主时须重新构建并连接匹配的后台。演示记录不导入真实库；具体规则见 [界面基准](../../docs/phase-4/ui-design.md#0-已确认的前端基准)。

从仓库根目录重新构建或启动：

```powershell
pnpm librechat:build-connected
pnpm librechat:connected
# 工程宿主另行使用 librechat:build-native / librechat:native
```

仅需恢复已有构建时运行第二条。真实基准宿主默认绑定 127.0.0.1:5180，构建目录为 `.local/librechat-connected/dist`；`LEORNIAN_API_URL` 可指定本机 HTTP API。工程宿主默认 5181，演示默认 5182。旧界面在 `apps/desktop` 目录执行 `node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5178 --strictPort` 托管已有构建；修改旧界面时改用根目录 `pnpm dev`，先停止自己占用 5178 的预览进程。

教学前先在本人模型设置中配置连接、Profile 与职责映射；宿主可使用已有 Leornian 会话令牌恢复同一身份，新身份不继承其他身份配置。未配置时，新目标保存后保留首条问题草稿，不调用模型。前端与 Runner 通过常驻进程运行，关闭宿主后按上述命令及 Runner 文档重启。实际安装/HTTP/消息链记录见 [根 README](../../docs/history/v3.1.md#基准界面业务接线2026-11-07)。

### 真实模型设置接线（2026-11-07）

`archive/librechat/NativeModels.tsx` 与 `native-models.css` 沿原设置位置提供“连接与模型 / 用途分配 / 连接测试”，保留完整 LibreChat 外壳和原共享工件 renderer/CSS。配置分为三层：提供方连接保管凭据，一个连接可以保存多个模型 Profile，教学或材料用途再分别选择模型。

1. 在“连接与模型”选择兼容 Chat Completions、自定义 DashScope 或已有区域预设，填写本人根地址、区域和 API Key。列表显示启停与凭据状态；已有连接支持改名称、启停、轮换密钥和删除，地址/协议变更需新增连接。
2. 在连接下添加模型，选择聊天、OCR、Embedding 或 Rerank，填写模型标识及对应参数。聊天模型声明当前通道的真实上下文和输出容量，高级参数包含思考开关和超时；Embedding 声明向量维度。保存模型和允许用途不会改变当前职责映射。
3. 需要检查协议时，去“连接测试”明确同意计费后运行固定合成样例；未分配用途的已启用模型也可测试。测试不发送本人的教材或会话正文，结果未知时读取原记录，不自动重发。
4. 在“用途分配”为 Tutor、规划、课时、独立检查、材料目标与提取检查、材料变更复核及 OCR/Embedding/Rerank 等用途分别选择已启用且允许该用途的模型。私有材料外发另行授权，分配用途不代替该许可。

新界面先检查后台 `explicit-role-assignment.v1` 能力标记。当前运行的旧后端缺少此标记时，模型保存和用途切换会提示更新后台，不把 `assign_roles=false` 静默当成旧的自动分配。接口与修订号用法见 [后端模型设置合同](../../backend/README.md#模型设置与显式用途分配2026-11-07)。

本次已完成源码、离线 API 和独立内置浏览器检查：8110/5198 使用所属测试库、独立 Cookie 与占位凭据，实际保存连接/模型、明确应用 Tutor 用途并刷新恢复，测试页保持费用同意未选中、记录为空。模型设置按自身容器宽度切换布局，实际 391 px 页面无横向溢出，检查后恢复默认视口。主服务与日常 5180/5181/5182 构建保持原版；新界面须连接支持上述能力的对应后台，5182 演示不写入本人配置。

### 原生学习菜单与材料、路线、复习（2026-11-07）

学习菜单沿已选目标和会话提供“路线 / 材料 / 复习 / 学习记录 / 设置”，保留 LibreChat 的对话、侧栏和共享工件样式。操作与状态来自本人公开 API、快照和 SSE；写入在发送前保存原命令键，响应未知时读取原回执，刷新不会自动创建替代任务。

- **目标科目**：默认只保存自由文本目标。需要内置官方材料时，展开“科目与官方材料”，明确勾选授权并填写语言或科目，可指定语言/框架版本；不自动选择 Python 或猜测版本。原目标命令绑定完整科目授权，改变输入不能沿用旧命令键，未知结果继续读取原回执。
- **材料**：选择文件，明确目标、用途、私有材料处理授权及使用/保留期限后上传。支持 PDF、DOCX、TXT、Markdown、HTML 和 PNG/JPEG，单份上限 20 MB；走原上传、解析/OCR、检查和索引流程，页面展示真实阶段、问题及完整原文准备范围。使用者无需填写检索 facets 或手工执行 OCR、校验、发布。可取消未完成准备、查看版本权限并撤回用途授权。
- **受控来源**：明确入口 URL、允许的路径前缀、用途和期限，可选择允许前缀内发现；语言/框架版本只记录本人明确填写的值。登记、检查、观察和撤销均显示真实回执；发现变化是来源观察，材料可用性继续由正常准备流程确定。
- **路线**：在目标的当前会话提出路线要求，读取原规划任务和独立检查结果。合格草稿仍需明确确认精确修订；确认后的节点选择、课时请求及教学 focus 都携带原 plan、revision 与 node 身份。确认响应未知时读取不可变的该修订确认事实，再刷新当前路线。
- **课时与考核**：课时只展示已合格正文，保留旧版本和来源。节点正式考核按题包真实类型区分概念、旧 Python 与 SQL/多文件语言/网页执行；准备后明确开始，两个保留题槽一次整组提交。编译回执独立呈现，编译失败会明确说明未执行样例与评测用例。
- **补救后继**：最近一次未通过的补救可明确申请不同情境检查；无合格候选时，由本人填写要求并申请同类型、同级或更低难度补题。显示原编制、盲解、资格验证、审查与发布进度，准备完成后明确开题才读取题面，整份答案单次锁定。后继通过满足补救前置，节点完成仍由正式 Gate 决定。
- **复习**：旧固定课程和动态路线正式完成事实都可产生记忆卡。到期活动可进入当前对话，也可从复习入口呈现；“没想起来 / 想起来了 / 轻松回忆”对应真实 FSRS 三档响应，保存前后状态及日程日志。复习自评更新记忆日程，概念和执行能力仍显示各自正式证据。
- **主动提醒与记录**：设置中可明确启用到期提醒、选择时区/教学时段和暂停；到期事实复用原教学意图队列，用户前台、教学模式和正在进行的考试参与同一仲裁。学习记录分别呈现概念、程序执行和迁移证据，保留原版本、失败与辅助事实。

对应实现集中在 `NativeCourse`、`NativeAssessment`、`NativeRecovery`、`NativeMaterialIntake`、`NativeMaterialSources`、`NativeReviews` 和 `NativeLearningEvidence`，由基准宿主和工程宿主共同嵌入。数据库定向测试已通过复习/主动意图 14 项、正式程序考核/迁移 6 项和接受更新后的重备 5 项；受控执行回执与模型 Mock 用于这些流程集成测试。真实宿主构建、浏览器操作和本机 Runner 验收分别记录其实际结果。

### 教材更新交互（2026-11-07）

`NativeMaterialUpdates.tsx` 同时放入基准界面的材料入口与工程学习菜单。通知详情显示旧/新版本、差异摘要、实际路线/课时依赖和重新准备代价；打开详情仅读取提案及标记已读。用户明确选择本轮保留、稍后或接受，才提交原决定接口。

丢失回应时，宿主保存原命令身份，仅通过精确决定 GET 核对，UNKNOWN 未核清前不另起决定。接受返回后继绑定及 `requires_reprepare`，页面读取该决定的原路线/课时重新准备任务，展示准备、等待依赖、等待明确确认、原任务未知及完成状态。原计划、课时和成绩保留，新路线候选明确确认后才准备对应节点课时；读取进度不会补造新任务。该交互已有数据库/API 与 DOM 测试，完整提案接受的实际浏览器操作待继续联验；分层结果见 [根 README](../../docs/history/v3.1.md#模型设置与教材更新决定2026-11-07)。

## 本机产品形态与分发

2026-11-03 确认仅本机执行，不提供远程 Runner。应用、本地后台及学习记录均在用户电脑；此处“服务端”表示本机业务权威，模型 API 仍由用户自配并按用途调用外部服务，不代表完全离线。

原生宿主先启动工作区，再读取隔离引擎状态。路线提出课程环境需求后，可查看工具链、依赖锁、版本、专用位置、网络权限与资源；获准后才准备并验证本人环境。拒绝或稍后保留路线和教材；相同范围复用，扩大范围再明确确认。当前 Windows 产品的安装流程见[桌面工作区](#windows-桌面工作区)。

语言支持与可信配方内置，课程 SDK 进入应用专用隔离环境，不修改全局工具链。`NativeExecution` 已接引擎状态、本人需求、授权、准备进度、明确重建和撤销；实际执行只消费本人当前允许的精确 release。本机控制器限定本地命名管道/Unix 套接字，保留用户全局 Docker context 与代理。

历史工具 `package-native.py` 曾以独立 Compose 项目分发 LibreChat、PostgreSQL 和 Redis 镜像。它不是当前桌面应用的启动或安装方法，也不迁移该版本的数据库和卷。

## 当前功能

- 本地匿名开发身份、创建学习目标、服务端目标与任务状态、已提交事件列表。
- Bearer 令牌仅在请求头传递；使用 fetch 流读取 SSE，不把令牌放进 URL。
- 初始加载与重连先读取一致性快照，再从该游标订阅事件；刷新不丢失已保存目标。
- 提交前持久保存幂等键；响应丢失后以原内容重试不会创建第二份业务结果。
- 按所选目标展示 Tutor 对话、运行状态和工具读取次数，支持取消与已记录回执承接。没有独立模型配置时明确禁用发送，不制造模拟回复。
- 教学工件支持排队生成、基于精确版本修订、读取历史/当前版、取消与承接；独立检查通过才显示正文。工件按当前目标/节点过滤，HTML/脚本/代码均作为转义文本，不执行。工具进度显示安全名称、结果与耗时，不显示原参数、推理或内部回执。
- 教学可选择目标、精确确认节点/课时或已公开反馈；显示候选检查/修复/等待/合格交付，不把未通过候选当正式回复。等待信息时在原任务补充；取消覆盖后续修复，UNKNOWN 不显示盲目重试。
- 可加载更早对话和计划版本；合格路线仍需明确确认，合格课时不标记学习完成。不改变原有暖色侧栏/工作区视觉体系。
- 在同一 Tutor 输入区选择教学或路线规划；动态草案、明确确认版本、历史版本和来源链接均来自服务端，不在客户端组装假路线。
- 已确认路线选择节点后生成带版本引用的正文，安全文本展示解释/代码/回想问题；代码不执行，不在阅读后自行标记完成。
- 节点题包/版本/盲解六审状态、明确本地发布、练习与锁定反馈；补救仅已分配后打开，考核仅服务端 ready 后明确 start 才入 DOM。修订与超长审核格式补正不设次数上限，原回执与已有裁决保留。
- 概念 Gate 准备/开始/整组提交/取消、失效恢复、原题不可重考提示；考核中暂停 Tutor 和新训练请求。仅服务端精确计划版本的概念进度显示完成，不根据单题正确或模型文字解锁下一节点。
- 独立性失败可关联原 Gate 继续题包修订，仍完整盲解/六审；不设修订版数上限，同材料不重复刷审、不分叉重开根链。
- 补救错误后明确请求不同情境后继，展示服务端选择/打开/一次提交/取消；开题前不显示候选，缺题提示补齐已审核材料。后继答对只满足补救前置，不直接标记学习完成。
- 自动缺题需求持续修订、合格发布并准备精确后继关系检查；ready 后仍由学习者明确打开/作答。显示 running/waiting/completed/cancelled、当前修复动作与恢复原因，不把版本次数当失败条件。
- 题包记录默认跟随当前自动 head，显式选择历史后保留选择，可返回当前供给进度。停止入口针对整个供给任务，等待任务可在更新授权/来源/配置后恢复；已取消任务不续跑，已发布和旧报告保留。
- 以已锁定回执启动唯一 Tutor 讲评，显示公开解释/回想，不自动抢占用户问题或改分。提示先讲评再选后继，避免教学上下文变化后继续使用旧关系许可。
- 五槽 Python 执行题、真实盲解资格状态、一次训练程序提交、绑定补救、两程序整组 Gate、submitted 等待和独立执行反馈。程序在 Runner 而非浏览器/宿主执行；刷新恢复本人已提交程序，不显示隐藏测试或盲解解法。
- 执行补救失败后的代码后继、缺题供给/同类型修订/明确发布；复用后继面板显示程序一次锁定、等待/终态/取消，不把后继答对显示成 Gate 通过。普通训练不能绕过已分配后继再答同题。
- 固定 Python 计划确认、课时阅读、代码提交和服务端作答反馈；只有服务端三组用例全部通过才展示本课完成。
- 目标关联摘录的新增、修订、七天使用确认和撤销；明确标注学习者提供、未抓取或独立认证。
- 完成本课后展示复习卡，服务端到期后允许回想/自评，支持暂停/恢复；自评只更新日程，不当作掌握度。
- 沿用旧受保护原型的暖色、侧栏/工作区语言；没有复制或修改原型文件。此页不是整套产品视觉重做。

## 命令

新生题入口默认自动链：需求提出后只展示版本、盲解/审核和停止原因，跟随同链后继；不要求手动修订、格式补正、继续六审或发布。保留取消入口；旧手动题包仍展示兼容操作。自动发布不会在页面读取考核题或创建作答。偏好可留空，节点/题型要求仍来自最初业务需求。

从仓库根目录执行 `pnpm dev`，打开 <http://127.0.0.1:5178/>。Vite 将 `/v1` 代理到 8088，生产静态页和 Tauri 默认直连 `http://127.0.0.1:8088`；可在构建前用 `VITE_API_BASE_URL` 修改。

同一网页服务的 `/chat.html` 提供首个窗格适配入口，`pnpm build` 同时产出新旧 HTML。2026-11-07 主环境 8088 已按明确授权从 0022 升级至 0050，并加载当前源码；此前临时 8089/独立测试库记录保留其原验收范围。Tauri 仍以原入口启动，未改原生 CSP/导航。

`pnpm check`、`pnpm test`、`pnpm build` 分别进行类型检查、SSE/内容静态渲染测试和网页构建。类型由服务端 schema 生成，先运行 `pnpm contracts` 同步，不手工编辑 generated.ts。

`pnpm desktop:dev` 用于实际启动桌面开发窗口；需要 Rust/MSVC/WebView2 和未占用的 5178 端口。若网页开发服务已在运行，先结束它再启动 Tauri，以免 beforeDevCommand 发生端口冲突。

Windows 桌面图标 `src-tauri/icons/icon.ico` 由 Tauri CLI 使用与产品界面共用的[透明猫头鹰图标](../web/public/brand/leornian-owl-icon.png)生成。

上述 Rust 和首次浏览器目标提交检查来自前一切片。2026-11-03 材料/用户模型切片的 32 项前端测试已通过；首个窗格适配后最终 **36 项测试**、类型检查与双入口构建通过，新增两种呈现的补充信息/UNKNOWN/合格交付/脚本转义和空会话视图回归，机械 UI 检测为空。独立测试身份、匹配当前源码的临时 API/Vite 网页自动化此前覆盖模型设置与 HTML 上传/解析/下载，本次核对新入口的排队/取消/刷新、旧入口同一数据与功能入口保留；1280/390 截图已检查，无横向溢出，控制台无 error/warning。临时服务/会话和假凭据已收束，没有真实模型请求。静态测试、网页自动化、内置浏览器手动检查和 Tauri 原生验收分开，本轮没有新增内置浏览器手动或原生窗口/安装包验收。详细分层结果见 [前端基础适配](../../docs/history/v3.1.md#第四阶段前端基础适配2026-11-03) 与 [材料/模型切片](../../docs/history/v3.1.md#第四阶段首批实施2026-11-03)。

会话令牌保存在 localStorage，当前不提供正式注册、账号恢复或跨设备登录；本地身份与目标只属于新 Leornian 库。
