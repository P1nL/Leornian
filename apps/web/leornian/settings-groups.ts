import { BookOpen, Bot, Database, FolderOpen, Monitor, SlidersHorizontal, Waypoints } from "lucide-react";
import type { SettingsAccess } from "@/features/settings/navigation/settings-access";
import { visibleSettingsPages } from "@/features/settings/navigation/settings-pages";

export const settingsGroups = [
  { key: "general", zh: "通用与外观", en: "General & appearance", icon: SlidersHorizontal, inline: ["general", "appearance"], details: [] },
  { key: "learning", zh: "学习与对话", en: "Learning & chat", icon: BookOpen, inline: ["capabilities", "starters"], details: ["memory", "learner-profile", "handbook", "progress"] },
  { key: "services", zh: "模型与服务", en: "Models & services", icon: Waypoints, inline: ["task-models"], details: ["connections", "llm", "embedding", "search", "voice", "multimodal", "usage"] },
  { key: "materials", zh: "资料与知识库", en: "Materials & knowledge", icon: FolderOpen, inline: ["knowledge", "attachments"], details: [] },
  { key: "integrations", zh: "工具与智能体", en: "Tools & agents", icon: Bot, inline: [], details: ["tools"] },
  { key: "data", zh: "工作区与数据", en: "Workspaces & data", icon: Database, inline: ["workspace"], details: ["data-migration", "archive"] },
  { key: "system", zh: "系统与关于", en: "System & about", icon: Monitor, inline: ["network"], details: ["status", "help", "about"] },
];

export const settingsItems: Record<string, [string, string, string]> = {
  general: ["界面语言", "Interface language", "中文 English language 语言"],
  appearance: ["外观", "Appearance", "配色 显示 昼夜 appearance"],
  starters: ["对话建议", "Conversation suggestions", "起始建议 输入补全 欢迎页 历史记录 starters"],
  "learner-profile": ["学习画像", "Learning profile", "学习者档案"],
  memory: ["学习画像", "Learning profile", "个性化 学习者档案 profile"],
  handbook: ["路线导师手册", "Route tutor handbook", "路线 教学策略 依据 纠正 handbook"],
  capabilities: ["教学方式", "Teaching interactions", "分步提示 交互练习 可运行示例 可播放演示"],
  progress: ["学习进度", "Learning progress", "阅读进度 最近活动"],
  connections: ["提供方", "Providers", "接入 供应商 API Key 密钥 凭据 接口地址 协议 连接 provider 语言模型 参数 推理 上下文 LLM"],
  llm: ["语言模型", "Language models", "对话 教学 默认模型 推理 上下文 LLM"],
  "task-models": ["模型分配", "Model assignments", "后台任务模型 任务模型 学习 阅读 辅助任务 标题 task models"],
  embedding: ["资料处理与检索", "Material processing and retrieval", "OCR 文字识别 向量 嵌入 重排 embedding rerank"],
  search: ["联网搜索", "Web search", "搜索引擎 联网检索"],
  voice: ["语音服务", "Voice services", "语音输入 录音 麦克风 听写 语音识别 朗读 语音合成 语音转文字 STT TTS microphone transcription speech"],
  multimodal: ["图片与视频生成", "Image & video generation", "多模态 生图 图像生成 视频生成 imagegen videogen"],
  attachments: ["附件与上传", "Attachments & uploads", "教材 文件大小 上传限制"],
  knowledge: ["文档处理与检索", "Document processing & retrieval", "知识库 PDF RAG"],
  tools: ["内置工具", "Built-in tools", "代码执行 搜索 网页读取 工具权限"],
  workspace: ["工作区管理", "Manage workspaces", "根目录 存储位置 文件夹"],
  "data-migration": ["备份与迁移", "Backup & migration", "导入 导出 恢复 课程对话 数据迁移"],
  archive: ["已归档的对话", "Archived conversations", "恢复 删除 聊天 学习会话"],
  usage: ["用量统计", "Usage statistics", "费用 成本 模型用量 token"],
  network: ["网络与连接", "Network & connections", "网络 本机连接"],
  status: ["查看详细诊断", "Detailed diagnostics", "服务 检查 环境 运行 内存 系统状态"],
  help: ["使用帮助", "Help", "使用说明 帮助 FAQ"],
  about: ["关于 Leornian", "About Leornian", "版本 更新 帮助"],
};

export const settingTargets = [
  ["learning", "回复语言", "Model output language", "回答语言 模型输出语言 response"],
  ["appearance", "主题", "Theme", "浅色 深色 跟随系统 dark light"],
  ["appearance", "正文字号", "Text size", "文字大小 字体 缩放 font"],
  ["appearance", "行间距", "Line spacing", "行距 line height"],
  ["appearance", "代码主题", "Syntax theme", "语法高亮 code"],
  ["appearance", "显示行号", "Show line numbers", "代码行号"],
  ["appearance", "自动换行", "Wrap long lines", "代码换行"],
  ["starters", "输入建议", "Input suggestions", "自动补全 联想"],
  ["starters", "开场建议", "Conversation starters", "起始建议 欢迎页"],
  ["starters", "参考最近活动", "Use recent activity", "推荐 历史记录"],
  ["memory", "学习偏好", "Learning preferences", "讲解方式 教学偏好", "tab=preferences"],
  ["memory", "已记住的信息", "Remembered information", "长期记忆 记忆管理 memory", "tab=memories"],
  ["memory", "能力与证据", "Skills & evidence", "能力记录 掌握 评价", "tab=evidence"],
  ["learning", "自动完善学习画像", "Automatically update my profile", "自动更新画像"],
  ["learning", "使用学习画像辅助教学", "Use my profile for teaching", "个性化教学"],
  ["knowledge", "文档解析方式", "Document parsing method", "教材解析器 PDF"],
  ["knowledge", "工作区文档解析器", "Workspace document parser", "文档解析器 Docling MarkItDown MinerU 工作区附件"],
  ["knowledge", "扫描件文字识别", "Scanned document recognition", "扫描件 OCR 文字识别"],
  ["knowledge", "公式与表格识别", "Formula and table recognition", "公式 表格"],
  ["knowledge", "检索策略", "Retrieval strategy", "智能混合 教材检索引擎"],
  ["knowledge", "结果重排", "Result reranking", "Rerank 排序"],
  ["knowledge", "优先使用已有资料", "Prefer existing materials", "复用资料"],
  ["knowledge", "自动补充缺失资料", "Fill material gaps automatically", "资料补充 补搜"],
  ["knowledge", "文档分块策略", "Document chunking", "分块 解析失败 回退 优先级"],
  ["knowledge", "向量索引方式", "Vector indexing", "向量 Flat HNSW"],
  ["knowledge", "召回数量", "Retrieval count", "Top K 检索数量 重排参数"],
  ["knowledge", "分块大小", "Chunk size", "重叠量 文档分块"],
  ["knowledge", "知识检索引擎", "Knowledge retrieval engine", "检索引擎 引擎 LlamaIndex PageIndex GraphRAG LightRAG"],
  ["knowledge", "索引管理", "Index management", "重建索引 索引状态"],
  ["attachments", "单文件大小限制", "Max file size (MB)", "上传大小 教材 附件"],
  ["attachments", "每条消息附件总大小", "Max total per message (MB)", "附件大小 上传限制"],
  ["attachments", "每份文档字符上限", "Max characters per document", "提取字数 正文"],
  ["attachments", "每条消息字符上限", "Max characters per message", "提取字数 正文"],
  ["task-models", "文字识别（OCR）", "Text recognition (OCR)", "资料处理与检索 RAG 资料识别 扫描 识别图片"],
  ["task-models", "检索重排", "Reranking", "资料处理与检索 RAG 搜索重排 rerank"],
  ["task-models", "嵌入模型", "Embedding model", "资料处理与检索 RAG 向量化 嵌入 向量检索"],
  ["task-models", "联网搜索", "Web search", "搜索引擎 联网检索", "services=1"],
  ["task-models", "语音合成", "Text to speech", "语音 朗读 TTS", "services=1"],
  ["task-models", "语音识别", "Speech to text", "语音输入 听写 STT", "services=1"],
  ["task-models", "图片生成", "Image generation", "生图 图像生成", "services=1"],
  ["task-models", "视频生成", "Video generation", "多模态 视频", "services=1"],
  ["workspace", "工作区指令", "Workspace instructions", "指令 自定义要求"],
  ["workspace", "可用资源", "Available resources", "资源 知识库 技能"],
  ["workspace", "工作区根目录", "Workspace root folder", "目录 存储位置"],
  ["workspace", "课程环境目录", "Course environment folder", "环境安装路径"],
  ["workspace", "存储空间占用", "Storage usage", "缓存 清理 空间"],
  ["workspace", "本机代码运行环境", "Local code execution", "Python Java Node.js Runner 本机环境 工具链 安装授权 执行权限 WSL"],
  ["network", "网络代理", "Network proxy", "代理 proxy"],
  ["network", "后端地址", "Backend address", "端口 网络 后端端口"],
  ["network", "前端地址", "Frontend address", "端口 网络 前端端口"],
  ["system", "设置导览", "Settings tour", "引导"],
  ["about", "开源项目与致谢", "Open source credits", "开源 许可 致谢"],
  ["about", "版本信息", "Version information", "版本"],
  ["services", "默认模型", "Default model", "教学 对话 默认语言模型"],
  ["task-models", "高级模型分配", "Advanced assignments", "路线规划 节点教学 课堂教学 练习 命题 生题 独立审核 独立盲解 教学工件 审题 学习评价", "advanced=1"],
];

export function availableSettings(access: SettingsAccess) {
  const pages = visibleSettingsPages(access);
  const allowed = new Set(pages.map(page => page.key));
  if (allowed.has("memory")) allowed.add("handbook");
  if (allowed.has("about")) allowed.add("help");
  const agents = pages.filter(page => page.key.startsWith("agent-"));
  const groups = settingsGroups.map(group => ({
    ...group, inline: group.inline.filter(key => allowed.has(key)),
    details: group.details.filter(key => allowed.has(key)).concat(group.key === "integrations" ? agents.map(agent => agent.key) : []),
  })).filter(group => group.inline.length || group.details.length);
  return { groups, agents };
}

export function settingsGroup(key: string) {
  return settingsGroups.find(group => group.key === key || group.inline.includes(key) || group.details.includes(key)
    || (key.startsWith("agent-") && group.key === "integrations"));
}
