# 运维指南

## 运行模式

- `AGENT_MODE=demo`：使用确定性离线策略和基于模拟数据的工具。
- `AGENT_MODE=real`：使用兼容 OpenAI Function Calling 的模型，必须配置 `LLM_API_KEY`。
- `TOOL_BACKEND=fixture`：从仓库内确定性数据读取工具结果。
- `TOOL_BACKEND=enterprise_http`：从配置的企业只读运维网关读取工具结果。

## 健康检查

- `/health/live`：检查进程是否能够接收请求。
- `/health/ready`：检查 SQLite 连接，并返回当前 Agent 模式和工具后端。

容器编排平台应使用就绪检查决定是否分配流量，使用存活检查决定是否重启实例。

## 数据管理

默认数据库为 `data/incident_agent.db`。Docker Compose 会把 `/app/data` 挂载为命名数据卷。SQLite 使用
WAL 模式，并且每次仓储操作都会创建独立短连接。运行多个应用副本时，应迁移到 PostgreSQL，不能让多个
副本共享同一个 SQLite 文件。

## 配置说明

| 环境变量 | 默认值 | 含义 |
|---|---|---|
| `APP_ENV` | `development` | 环境名称 |
| `AGENT_MODE` | `demo` | `demo` 或 `real` |
| `DATABASE_PATH` | `data/incident_agent.db` | SQLite 文件路径 |
| `APP_API_KEY` | 未设置 | 生产环境必填，本地演示可选 |
| `LLM_API_KEY` | 未设置 | 真实模型模式必填 |
| `LLM_MODEL_ID` | `gpt-4o-mini` | 模型供应商中的模型标识 |
| `LLM_BASE_URL` | OpenAI URL | 兼容 API 的基础地址 |
| `LLM_TIMEOUT` | `60` | 模型请求超时时间 |
| `MAX_AGENT_STEPS` | `8` | 模型最大迭代次数 |
| `LOG_LEVEL` | `INFO` | 应用日志级别 |
| `TOOL_BACKEND` | `fixture` | `fixture` 或 `enterprise_http` |
| `ENTERPRISE_BASE_URL` | 未设置 | 企业运维网关地址，生产环境必须使用 HTTPS |
| `ENTERPRISE_API_TOKEN` | 未设置 | 企业运维网关 Bearer Token |
| `ENTERPRISE_TIMEOUT` | `5` | 企业网关单次请求超时秒数 |
| `ENTERPRISE_MAX_RETRIES` | `2` | 企业网关最大重试次数，范围 0 到 5 |

`APP_API_KEY` 只允许在非生产环境中省略。当 `APP_ENV=production` 且缺少该配置时，应用会拒绝启动。
选择 `enterprise_http` 时，网关地址和 Token 必填；生产环境使用 HTTP 地址时同样会拒绝启动。

## 故障处理策略

- HTTP 429、5xx 和网络连接失败会触发有边界的指数退避重试。
- 工具失败会作为结构化错误返回给模型，直到工具错误预算耗尽。
- 使用相同 `Idempotency-Key` 和相同请求重试时返回已有报告；请求内容冲突时返回 HTTP 409。
- 调查记录不存在时返回 HTTP 404；请求参数非法时返回 HTTP 422。

## 扩展路径

对于耗时较长或高并发的真实模型调查，应把请求写入持久化消息队列，返回 HTTP 202 和任务 ID。由隔离的
Worker 执行 Agent，持续保存步骤事件，使用 PostgreSQL，并通过状态轮询或 SSE 返回进度。当前同步 API
是针对作品集规模 v1 有意采用的简化方案。
