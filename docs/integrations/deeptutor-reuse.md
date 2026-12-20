# DeepTutor 在编程课程中的复用

课程入口为 `http://127.0.0.1:5184/programming/study`。前端源码基于 HKUDS/DeepTutor `122cd9846e692fe8e5637815a626e906d4f7dc9c`，现由 `apps/web` 和 `packages/course-ui` 直接维护。工作区后端通过 Leornian API 装配锁定的 Python 依赖。课程、教材授权、教学偏好、正式考核和调用回执由 Leornian 保存。

「主页 → 新建学习」直接打开学习对话，「全部学习」列出已有学习会话。「工作台」提供沉浸式阅读和教材更新。课程教材由输入栏上传，默认允许本课全部用途；导师回复中的引用在对话中展开原文。在「用量统计」查看模型用量，在「数据迁移」导出已发布对话。

在「设置 → 知识与文档 → 课程教材解析与检索」选择引擎。解析器适用于之后的新上传；检索引擎适用于新发起的排序检索和路线规划取样。进行中的任务沿用开始时的配置，已有教材和已保存的精确引文不重新解析。

设置页沿用 DT 的阅读、记忆、工具目录、语音与多模态交互，这些接口统一由 Leornian API 提供。课程沿用 Leornian 的路线、考核、教学偏好、模型回执和教材权限。各教学用途默认继承语言模型，也可独立指定已保存的渠道模型。语音与图片／视频需要用户选用对应服务，正式考核只接受课程考核流程形成的证据。[工作区说明](../../apps/web/README.md)

## 50 个编号及其落点

每行说明当前能做什么。选用一种检索器、解析器或外部笔记来源，不等同于安装该类别下的所有可选服务。

教材侧栏已退役。教材阅读、划线、选段提问和手动绑定的接口保留，编程会话提供附件上传与引用原文。下表提到的旧学习手册可通过 `/programming/toolkit` 直达。

| 编号 | 现在的使用方式 |
|---|---|
| A01 | [检索对照](../../backend/evaluations/retrieval_comparison.py)沿用 DT 的 Precision、Recall、MRR、nDCG；精度分母沿用实际返回条数。重复返回同一原文不能多算一个标准答案。 |
| A02 | 同一入口读取 DT JSON/JSONL 用例；金标准另存文档、修订、块、范围与摘要。单列本应找不到的查询。 |
| A03 | 原样收录 [11 个合成记忆案例](../../backend/evaluations/dt_memory_cases.jsonl)，分别评估更正、干扰、无证据和时间截断。 |
| A04 | 教材上传接受 `.bib`，将条目转换为可读、可索引的书目；书目本身不证明论文结论。 |
| A05 | EPUB、PPTX、工作簿解析产物携带引擎/版本/选项标识，文档修订和块引用另行保存。 |
| A06 | [教材阅读器组件](../../packages/course-ui/pane/MaterialReader.tsx)按源文件名选语法高亮，原文与选区保留真实字符。 |
| A07 | 讲解和笔记排版复用 DT 数学规范化；原始代码、提交和教材选区保留字面值。 |
| A08 | 保留 PDF 原页像素预览及 DT 裁边实现。 |
| A09 | DT 原生输入栏和个人练习答案框识别输入法选词回车，避免误提交。 |
| A11 | 模型用量归一化供应商不同字段的输入、输出和缓存计数。没有报告总量时，另标“推算”。 |
| A12 | 课程读缓存按学习身份和资源键合并并发读取；写命令独立保存原请求及回执。 |
| A14 | 讲解展示使用 `rehype-dir-auto`；混排文本随内容方向排版，代码保持原方向。 |
| A15 | 导入的个人客观题使用 DT `check_answer`；没有可核对答案的题显示“待自行核对”。 |
| B01 | EPUB 按书脊排序，保留内容文件、目录锚点、标题和代码缩进。 |
| B02 | PPTX 按演示顺序读取，DOCX/PPTX/EPUB 中支持的内嵌位图记录父部件、区域与可用图注。 |
| B03 | PDF 分开记录物理页和印刷页码；没有声明时，只采纳连续三页以上位置一致的明确页码标志。章节优先使用书签；无书签时结合版面、字号、编号及原页文字识别。分批解析时相邻页续用章节，缺页后重新判断。 |
| B04 | 隔离解析进程可选 PyMuPDF4LLM 和 LiteParse（PDF）、MarkItDown（DOCX）、Docling（DOCX、PPTX）。其余文件按格式使用内置解析；扫描图片仍走课程原有 OCR。保留 PDF 物理页号和 Office 原部件。MinerU、Tika 和需要额外模型的 Docling 格式未接入课程。 |
| B05 | [Git 教材导入](../../backend/src/leornian/entrypoints/git_materials.py)从本机 GitHub 检出读取指定提交的 Markdown/MDX。版本未变跳过，变更生成新修订；上游删除只报告，旧课不改绑。 |
| B06 | 文档站提取去除菜单、保留正文与导航；同一获准范围内的中英文备用地址作为候选，不自动认定正文等价。 |
| B07 | 原页读取接口支持 PDF 原页、办公室文档或图片中的已登记区域。每次取图复核修订和用途；图片预览、OCR 文字、教学模型收到的材料分开。 |
| B08 | 保留 Leornian 混合检索与 Kiwix 本机入口，DT 知识库原件可下载后从课程输入栏上传。课程检索共享数据库向量召回，LlamaIndex 可对关键词候选做 BM25 排序。PageIndex OSS 提供本机章节树，GraphRAG 和 LightRAG 分别在已授权片段中计算词项共现和代码标识符关联。每个结果仍指向原文、修订及字符范围。 |
| B09 | 按查询逐项比较配置，可见升降和误召回。精确身份、修订、原文范围不一致时不计入命中。 |
| B10 | 章节检索接口优先使用已解析的结构，代码围栏里的注释不会生成独立 Markdown 章节。 |
| B11 | 划线与位置接口以文档、修订、块、Unicode 字符范围和原文摘要绑定选区。撤权、到期或原文不符时停止展示。 |
| B14 | 本机工具支持 Obsidian Markdown、标签和反链查询、MarginNote 4 导出批次内指定对象及 IMA 指定笔记。只读外部来源，不写回笔记账号。 |
| B15 | CSV、TSV、XLSX、JSON 题目先预览题型/选项/答案，再确认导入个人练习。 |
| B16 | 错题本、收藏、标签、来源文件筛选，显示首次/最近作答，以及按日练习和错误数。改对不会抹掉错题；导入的历史答案不是实际作答。 |
| B18 | 按课程会话记录原问题、已尝试步骤和调整原因；点“就这一步要线索”才向导师请求下一步。 |
| B19 | 学员可明确设置或清除讲解顺序、回答详略、提问频率、练习安排。当次要求优先；反馈只对应当次讲解。调试帮法保留原有独立核对与条件判断。 |
| B20 | [记忆对照](../../backend/evaluations/memory_cutoff.py)比较最近原话、词法检索、独立生成的截至当时的摘要。按时间和字符预算裁剪，区分误记、误用、漏记、弃权与需人工评阅。 |
| B21 | 节点 Tutor 复用有界的已发布教学历史和目标绑定材料；会话保留原轮次，可按标识读取。 |
| B22 | 学习手册分开展示明确设置的更正历史、现行调试默认、当次反馈。调试依据可回到相应会话原话，显示明确指定或从多处选择推断。 |
| B23 | 在「学习手册 → 笔记 → 按段审阅修改建议」选中已保存的正文，点「请导师起草」可附修改要求。已配置且允许处理私有材料的课程导师只收到选段和要求。结果作为待审建议，可接受或拒绝；原笔记版本变化后，旧建议不能覆盖正文。断线后可以核对原请求。 |
| B24 | 个人练习可导出有正反面的 Anki TSV，保留转义、牌组和稳定卡片身份。 |
| B25 | 课程将指定路线版本的已发布课时、代码和出处导出为 Markdown 讲义；导出时复核来源权限。 |
| B26 | 复用现有结构化教学工件和校验，可播放二分、括号栈、图遍历、时序图等教学示例。示意步骤和学员程序的实际执行回执各自保留。 |
| B29 | 学员可按本地时区安排单次/每周学习，导出 ICS。个人计划、FSRS 到期/已复习、个人练习和正式通过分别记录。 |
| B32 | 笔记或实验报告导出 Word 和 Markdown，保存后可下载；采用哪个修改由学员决定。 |
| B33 | 课程聊天与审核优先使用已指定的用途模型，其余继承语言模型默认项。教材入库和语义检索使用嵌入模型默认项。OCR 和重排通过提供方卡片接入，按材料用途分配。修改或撤销提供方时，既有请求按原配置和回执核对。重排可选 DashScope 或 Cohere v2。 |
| B34 | 复用 DT 的 Responses、Anthropic、Azure 和嵌入协议实现。向量校验维度与数值，并按提供方索引恢复输入顺序。流式模型只有收到终态才交付；结果未知仍核对原回执。 |
| B35 | 会话诊断按实际调用和阶段显示 tokens、缓存命中和可识别输入分项的字符量；字符量不当作账单。 |
| B36 | Python 课堂示例写到 `/exports` 的文本/CSV/JSON/Markdown 和小 PNG 可在对应运行结果中预览。数量、体积和图像尺寸有界；不跟随链接。正式评分仍按原评测用例。 |
| B37 | 会话大纲、追问分支和完整已发布会话导出；外部聊天导出的 Markdown/文本可作为个人笔记或上传为只读教材原件。 |
| B38 | 沿用课程快照、事件流、草稿和原请求查询；练习断线后可查原次作答，重连不会重新请求模型。 |
| B39 | `pnpm web:doctor` 检查 Leornian API、API 内的工作区接口、前端、容器引擎和产品构建，列出日志位置。 |
| B40 | 教学接口可接收精确选区，在提交及调用模型前复核权限和原文；单问该选段无需等待另一次整课搜集。 |
| B41 | 候选索引从自身可查询的数据中取样、实际检索并核对返回原文摘要后才变为可用。同空间相同输入可复用旧向量；旧课程引用不自动切换。 |
| B42 | 课程保留路线澄清和选择，增加会话内的项目清单、待确认输入草稿及勾选状态；不修改正式学习进度。 |
| C09 | 调用账本可按原操作核对。对支持的 OpenAI Chat Completions，持久保存流中已确认的完成 ID；有原 ID、本人连接仍有效时，可只读查询供应商已留存的记录。404、未确认、没有 ID 都不推断原调用失败，不重发，不自动启用供应商存储。 |
| C15 | 前端直接使用公开合同包。`pnpm web:check` 检查语言包、课程中英文导航字段和三个产品入口的实际脚本大小。 |

课程协议代码在 [`model_wire.py`](../../backend/src/leornian/vendor/deeptutor/model_wire.py) 和 [`embedding_wire.py`](../../backend/src/leornian/vendor/deeptutor/embedding_wire.py)。来源是上述固定提交的 `services/llm/provider_core`、`services/llm/reasoning_params.py`、`services/embedding/adapters` 和 `services/config/embedding_endpoint.py`，沿用 [Apache-2.0 许可证](../../backend/src/leornian/vendor/deeptutor/LICENSE)。这些转换由 Leornian 的 HTTP 客户端调用；教材联网搜索由材料 Worker 读取工作区的默认引擎，并沿用原请求回执。

本次没有纳入 A10 字幕搜索与定位、A13 公式朗读、B12 翻译与伴读、B13 视频字幕伴学。明确设置和调试帮法有各自的证据；个人练习、导入聊天、学习计划和“这次有帮助”不作为长期习惯或正式成绩的写入依据。

## 在本机使用外部材料

工作区启动见[前端说明](../../apps/web/README.md)。有原件的资料可下载后从本课输入栏的「＋ → 上传附件」上传。只有检索结果时，搜索片段不作原件。

以下命令从仓库根目录运行。需要操作课程的命令读取本人的 `LEORNIAN_STUDY_TOKEN`，并要求指定学习目标及用途。示例中的尖括号需替换为实际值：

```text
uv run --directory backend leornian-git-materials <检出目录> <完整提交号> docs <目标UUID> --purpose teaching indexing
uv run --directory backend leornian-git-materials <检出目录> <完整提交号> docs <目标UUID> --purpose teaching indexing --apply
uv run --directory backend leornian-linked-materials kiwix-search http://127.0.0.1:8091 <ZIM名称> <关键词>
uv run --directory backend leornian-linked-materials kiwix-import http://127.0.0.1:8091 <ZIM名称> <文章路径> --goal <目标UUID> --purpose teaching indexing
uv run --directory backend leornian-linked-materials obsidian-links <笔记库> <相对笔记路径>
uv run --directory backend leornian-linked-materials note <导出的.md或.txt或.html> --goal <目标UUID> --purpose teaching
uv run --directory backend leornian-linked-materials marginnote <同步批次.json> <对象ID> --goal <目标UUID> --purpose teaching
uv run --directory backend leornian-linked-materials ima-note <笔记ID> --goal <目标UUID> --purpose teaching
```

`ima-note` 只读取显式指定的笔记，使用操作人提供的 `IMA_CLIENT_ID`、`IMA_API_KEY`。Kiwix 导入保存原 HTML/文本字节，搜索摘要不进入正文。外部文件导入可指定 `--use-until`、`--retain-until` 和真实的 `--source-url`；没有外部链接时保留课程自己的上传原件标识。

## 课程资料策略与设置合同

设置页沿用「知识库」区域，使用当前学习者身份。普通对话明确绑定学习目标后，可用 `MaterialResearch.lookup` 查询该目标中允许 `reference` 用途的当前资料。指定片段直接核对版本、字符范围和内容摘要。路线和节点继续按原用途检查材料，已有正文可通过词法索引参与覆盖检查。

普通聊天还可直接使用本回合明确附加的工作区知识库。原生检索可用时继续用已绑定的索引；缺少嵌入配置或索引待重建时，只读取当前身份可见的对应本地原件。先复用已有解析缓存，再对尚未解析的 PDF 按目录选择相关页，目录未命中时从前四页开始。限定单文件的请求只返回该文件的片段。相同检索在回合内复用可回查原件的结果，向模型发送前再次核对使用权限及原件版本。原生页图检查、PageIndex 工具和外部连接库沿用工作区自身的访问入口。

| 公开入口 | 前端行为 |
| --- | --- |
| `GET /v1/rag/settings` | 读取 `revision`、`policy`、`impact`。旧 `/v1/course-material-engines` 的显式选择继续有效。 |
| `PATCH /v1/rag/settings` | 每次提交 `expected_revision` 和变化字段。冲突时重新读取，保存后显示 `impact.reparse_documents` 与 `impact.rebuild_documents` 的潜在影响数。保存不执行批量处理。 |
| `GET /v1/rag/capabilities` | 读取解析器、检索器、pgvector 可用性、当前身份各模型绑定及 `effective_retrieval`。此请求不发送模型探测。 |
| `GET /v1/rag/status` | 读取当前学习者的文档数、现行版本词法和向量索引数、等待配置和结果待核对的任务数。 |
| `POST /v1/rag/index-jobs` | 提交 `goal_id`、`document_id`、`document_revision`、设置的 `expected_revision`。复用当前处理任务或为已解析的指定版本准备索引，返回 `202 MaterialJob`。按 `GET /v1/material-jobs/{job_id}` 读进度，按 `POST /v1/material-jobs/{job_id}/cancel` 取消。 |

`MaterialPolicy` 的默认值为自动选择解析器、OCR、公式与表格识别、索引方式、混合检索和重排，优先复用资料，在授权内自动补充。高级设置支持 `parser_priority`、`fallback`、`chunk_strategy`、`chunk_size`、`retriever`、`recall_count` 和 `rerank_count`。显式要求混合检索或必须重排时，所需服务未配置会进入等待。默认模式可单独使用词法检索，或在有向量服务时仅通过 RRF 融合。已下发且结果未知的操作保留原回执。

PDF 按原页号保存处理结果。Docling 使用本机 NativePdfPipeline 与 PDFium 读取文字层，PyMuPDF4LLM、LiteParse 及内置解析器处理相应布局和失败页。只有 OCR 可用且获准才发送需识别的页面。混合扫描件的普通任务可使用 `readable-pages.v1` 中列明的页面，整本阅读要求完整正文。图表和复杂公式仍受本地文字层和识别质量限制。

迁移 `0102` 在可安装时启用 `vector`，复用已有 `double precision[]` 和全文 GIN 索引。精确向量距离与排序在 PostgreSQL 内完成，标准 PostgreSQL 15 使用数组余弦，具备 pgvector 后可直接使用 `<=>`。不需要为启用扩展重新请求向量。默认检索只取最新修订，历史绑定、原文请求和已冻结任务继续核对指定版本。

新安装按根 README 或 `.env.example` 选择 `LEORNIAN_POSTGRES_IMAGE=pgvector/pgvector:pg15`。旧 `.env` 缺省该项时 Compose 沿用 `postgres:15`，升级应用可继续使用标准 PostgreSQL 的数组余弦。已有实例在维护窗口内备份后切换同主版本镜像，保留原数据卷。若已执行 `0102` 后才安装扩展，`leornian-migrate` 在迁移锁内核对版本、资料表、扩展状态与管理员权限，再按需启用扩展。受管服务的迁移账号权限不足时，由数据库管理员在目标业务库执行 `CREATE EXTENSION IF NOT EXISTS vector`，再查看 `/v1/rag/capabilities` 的 `pgvector` 字段。已安装扩展的数据库应继续使用包含该扩展的镜像。

`reference` 授权限定本地引用用途。将资料发给对话模型前，宿主还需核对当前通道的资料分享权限、任务确认、模型绑定和冻结片段。`figure_caption` 保存题注所在的原文块序号，图片内容留待核对。默认 Docling 使用 `docling-slim`、`rtree` 和 PDFium，隔离进程保留 512 MiB 与 60 秒上限。完整模型管线另需本地布局、表格和公式权重及推理依赖，目前未启用。

### 2026-12-20 本机验收记录

固定语料为三份 Python 教材摘录与中文教学 Skill 文档，共 236 块。六条查询覆盖中文短语、`teaching_skill`、解释器、注释、执行推演和计算器。以测试词是否落在前五条原文中统计命中，测量数据库候选查询中位数及 Python 跟踪内存峰值。四维等值向量用于比较相同查询路径的开销。

| 候选查询 | 升级前 | 升级后 |
| --- | --- | --- |
| 关键词 | 5/6，6.71 ms，476 KB | 6/6，2.80 ms，95 KB |
| 四维测试向量与关键词融合 | 6/6，6.79 ms，485 KB | 6/6，6.70 ms，98 KB |

同批 PDF 按 4、5、6 页连续修订，自动处理生成 67、77、80 块。后两个修订分别复用 63、74 块。真实 `text-embedding-v4` 和 `qwen3-rerank` 路径六条查询均在前五条命中，逐条可按范围读取同一原文。复用这六次候选，把重排上限从 40 调到 12 后，目标名次保持 4、2、1、1、1、1，重排总用量从 16,670 降至 6,355 tokens。

在独立 PostgreSQL 15 和 pgvector 库中，取该测试身份两份资料的最新修订，共 103 个真实 1024 维向量。用固定查询 `Python interpreter` 和已有向量，预热一次后执行 25 次 `Retrieval.candidates`，应用侧候选查询中位数 8.07 ms，P95 为 9.19 ms。此计时含数据库往返，未调用远端嵌入或重排。

另用同一身份的 247 条旧版及新版向量重复填充临时表，单独测精确距离排序。预热后每组运行 10 次。877 行时 pgvector 和数组余弦中位数分别为 8.60 和 89.80 ms，4096 行时分别为 37.92 和 400.75 ms。两档前 12 名顺序相同。这项压力测试只测距离排序。检索范围按学员、版本与绑定过滤，全库行数无法直接代表一次查询的规模。默认沿用精确检索，尚无真实大规模授权集合的近似召回对照。

另测中文遥感报告，10 页中提取到 2 张表，四项术语查询的目标正文均在前两条。将其中一页栅格化送至 `qwen3.5-ocr`，七个标题及表格字段全部识别。公开论文 [Attention Is All You Need](https://arxiv.org/pdf/1706.03762) 第 4 页式 (1) 可由 LiteParse 提取分式、转置、根式及下标，图 2 题注可回到同一原页。已核对的页码与字符范围以对应解析版本为准。

#### 原生聊天知识库复测

测试使用上面的 Python 教材第 3 版摘录、教学 Skill 文档、公开论文，并加入 [Python 3.12 中文教程的控制流章节](https://docs.python.org/zh-cn/3.12/tutorial/controlflow.html)。同一批 19 个正例、4 个负例分别执行已附加知识库搜索和限定单文件搜索。两次正例首条均满足预先列出的文件名、目标文本和适用的实际 PDF 页号，MRR@5 均为 1.0。四个负例包含一个与教材主题重叠、但原文中不存在的反引号标识符，两轮均未返回来源。此处衡量段落定位，未评价自由生成答案的事实性或跨语言改写能力。

在仓库根目录运行以下 PowerShell 7 命令。需有已准备好的 DT 后端依赖、`.runtime/material-live-20261112/python-tutorial-dependency-update.pdf`，以及 `.local/v31-python-controlflow.html` 和 `.local/v31-math-attention.pdf` 两份上述公开材料快照。测试在临时工作区完成，禁止进入付费检索分支。

```powershell
$env:LEORNIAN_RETRIEVAL_CORPUS = (Resolve-Path .local).Path
$env:PYTHONIOENCODING = 'utf-8'
.\backend\.venv\Scripts\python.exe -m pytest -q -s backend/tests/test_workspace_knowledge.py
```

## 验证方式

- [个人学习接口测试](../../backend/tests/test_personal_study.py)：隔离 PostgreSQL、真实业务接口和隔离文件解析器，覆盖权限、原文、版本冲突、下载和个人作答。
- [适配测试](../../backend/tests/test_dt_adapters.py)：检索金标准、记忆时间截断、工作簿、远端协议及供应商只读查询。远端身份、断流和错误响应使用受控传输样例，不需要付费账号。
- [课程教材](../../backend/tests/test_course_material_engines.py)与[笔记建议](../../backend/tests/test_note_suggestions.py)：使用真实 PDF、DOCX、PPTX 文件和隔离数据库，核对来源及引擎冻结；导师用受控回执验证选段、旧版本、未知结果及重复请求。
- [DT 浏览器流程](../../backend/tests/test_web_browser.py)：实际生产构建、独立学员和数据库，通过课程界面操作；教学模型返回用离线样例。浏览器读取真实下载的 DOCX 和 ICS 内容。
- [本机 Runner](../../services/runner/runner_runtime/stdio.py)：课堂程序容器退出后由只读收集进程提取产物。本机 Docker 复测读回了程序写出的 CSV、真实 PNG 和截断后的文本，符号链接未进入结果。

外部知识库、供应商重排和真实记忆准确率是不同的验收对象。当前没有用真实 IMA 账号、真实用户 ZIM 或付费模型证明这些来源的接通率、检索收益或用户习惯覆盖率。

2026-12-03 本机复测：隔离数据库定向套件 227 项通过，同批次跳过的 C# 实机用例开启 Docker 后单独通过；另有 1 项断流操作 ID 跨事务保存及身份隔离测试通过，共 229 个不同后端用例。项目组件测试 50 项、DT 工具函数测试 42 项通过。正式 5184 构建完成 11 组浏览器流程，包括选择样本库文件后等待授权、断线只查原回执、纠正错题、真实下载 Word 和按当地时间展开的日历。正式 DT 知识库接口另外回读为 200。OpenAPI、模块边界、语言包与页面体积检查通过；学习页与手册页入口脚本各 1414 KiB，课程面板为 3983 KiB（未压缩）。

2026-12-04：B03、B04、B08、B23 新增的 10 项后端用例通过，生产构建的教材设置、笔记建议和提供方流程通过浏览器测试。解析与检索也在禁网 Linux 容器中运行；笔记起草使用受控模型回执。5184 已接到迁移 0089 的 Leornian，工作区 HTTP 与 WebSocket 验证通过。
