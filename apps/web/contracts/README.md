# 工作区兼容合同

本目录保存工作区通用接口和流式消息协议的 schema 与生成类型。升级后端工作区依赖时，先核对对应版本的接口与消息协议，再更新 `schema/` 和生成类型。产品启动和构建直接读取仓库内的类型。

在仓库根目录生成和检查兼容类型。

```powershell
pnpm --filter @leornian/web contracts:generate
pnpm --filter @leornian/web contracts:check
```

Leornian 的课程、资料和学习记录等公开接口由 `pnpm contracts` 生成到 `packages/api-contracts`。宿主和课程面板均直接导入 `@leornian/api-contracts`。版本化工件使用 `pnpm --filter @leornian/course-ui contracts` 更新。
