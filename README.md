# 企业 IT 故障诊断 Agent

这是一个由证据驱动的企业 IT 故障分诊 Agent 服务。Agent 通过有边界的 ReAct 循环查询服务健康状态、
错误日志和故障知识，在收集证据后生成诊断结论。任何可能改变系统状态的运维操作都必须经过人工审核。

本仓库是一套面向生产实践的参考实现。默认 `demo` 模式完全离线且行为确定。实际部署时，需要将基于
模拟数据的工具替换成企业自己的监控、日志、知识库和工单系统适配器。

## 已实现能力

- 与模型供应商解耦的 LLM 客户端，支持 OpenAI 兼容工具调用、重试、超时和响应标准化
- 用于本地开发、CI 和可重复评估的确定性离线模型
- 经过参数校验的工具注册中心，支持 JSON Schema 生成和只读/写草稿/破坏性风险策略
- 有边界的 ReAct 运行时，支持最大步数、重复调用检测、错误预算和审计事件
- 使用本地模拟数据的服务健康、日志和知识库只读工具
- 可在 `fixture` 与企业 HTTP 网关之间切换的工具适配器，支持鉴权、超时、重试、响应大小限制和 Schema 校验
- FastAPI 服务，支持可选 API Key 鉴权、请求 ID、安全响应头和健康检查
- SQLite WAL 模式持久化、调查历史、审计查询和幂等请求处理
- 单元测试、集成测试、API 测试、存储测试、策略测试和离线评估
- Docker 镜像、Compose 配置、CI 工作流以及运维和安全文档

## 系统架构

```text
HTTP 请求
    |
    v
FastAPI 传输层 -- API Key / 参数校验 / 请求 ID
    |
    v
DiagnosisService -- 用例编排 / 幂等处理
    |
    +--> ReActAgent -- 最大步数 / 循环保护 / 错误预算 / 审计
    |        |
    |        +--> LLMClient -- 演示模型或 OpenAI 兼容供应商
    |        |
    |        +--> ToolRegistry -- Schema 校验 / 策略执行
    |                  |
    |                  +--> 健康状态 / 日志 / 知识库适配器
    |
    +--> SQLite 仓储 -- 调查报告 / 审计轨迹
```

模块边界和运行时序详见[架构设计](docs/ARCHITECTURE.md)。

## 快速开始

环境要求：Python 3.10 及以上版本。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

默认模式不需要 LLM API Key。启动后访问 `http://localhost:8000/docs` 查看 API 文档。
直接访问 `http://localhost:8000/` 会返回项目版本、文档入口和就绪检查地址。

创建一条故障调查：

```bash
curl -sS -X POST http://localhost:8000/v1/investigations \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-order-502' \
  -d '{
    "title": "Order service returns 502",
    "description": "Errors started after the latest release.",
    "service": "order-service",
    "severity": "P1"
  }'
```

如果配置了 `APP_API_KEY`，请求时还需要发送 `-H 'X-API-Key: ...'`。

生产环境必须配置 `APP_API_KEY`；缺少该配置时，应用会以安全失败方式拒绝启动。

使用容器部署：

```bash
APP_API_KEY=replace-with-a-long-random-value docker compose up --build
```

## 真实模型模式

使用支持 OpenAI 兼容 Function Calling 的模型端点：

```bash
export AGENT_MODE=real
export LLM_API_KEY=replace-me
export LLM_MODEL_ID=your-tool-calling-model
export LLM_BASE_URL=https://provider.example/v1
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

密钥从环境变量读取，不会写入报告或审计事件。不要提交 `.env` 文件。

## 企业系统适配器

模型模式和工具数据源可以独立切换。`AGENT_MODE` 决定使用演示模型还是真实模型，`TOOL_BACKEND` 决定
工具读取模拟数据还是企业 HTTP 网关。例如，可以先用确定性演示模型验证真实网关，再接入真实模型：

```bash
export AGENT_MODE=demo
export TOOL_BACKEND=enterprise_http
export ENTERPRISE_BASE_URL=https://operations-gateway.example.internal
export ENTERPRISE_API_TOKEN=replace-me
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

参考网关需要提供以下只读接口：

| 方法 | 网关路径 | 返回契约 |
|---|---|---|
| `GET` | `/v1/services/{service}/health` | `ServiceHealth` 对象 |
| `GET` | `/v1/logs?service=...&levels=ERROR,WARNING&limit=...` | `{"items": LogEvent[]}` |
| `GET` | `/v1/knowledge/search?q=...&limit=...` | `{"items": KnowledgeDocument[]}` |

公司现有监控、日志和知识库 API 如果格式不同，应在网关中转换，或实现新的 `OperationsAdapter`，不需要修改
Agent 循环和模型工具 Schema。生产环境强制网关使用 HTTPS。当前仓库已通过本地 HTTP 网关替身完成契约和
端到端测试，但没有连接任何真实公司的内部数据。

## 质量检查

```bash
make test       # 运行测试并检查覆盖率阈值
make lint       # 运行 Ruff 静态检查
make evaluate   # 运行确定性 Agent 基线评估
```

启动服务后，可以运行可重复的 HTTP 冒烟测试：

```bash
make run                         # 另开终端保持服务运行
make smoke                       # 默认访问 http://127.0.0.1:8000
SMOKE_BASE_URL=http://host:8000 make smoke
```

冒烟测试会验证健康检查、完整诊断请求、报告和审计持久化、幂等重试、幂等冲突以及非法参数校验。
它使用默认的离线演示模型和模拟工具，只能证明服务链路和工程机制可运行，不能证明真实模型的诊断准确率或
企业系统接入后的业务价值。接入鉴权的环境可通过 `SMOKE_API_KEY` 提供 `X-API-Key`。

仓库中的评估场景覆盖健康服务、异常服务和未知服务。演示策略是确定性的，评估结果不能表述为真实 LLM
在生产环境中的质量指标。

## 接口说明

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/health/live` | 检查进程存活状态 |
| `GET` | `/health/ready` | 检查数据库就绪状态和当前 Agent 模式 |
| `POST` | `/v1/investigations` | 执行并保存一条故障调查 |
| `GET` | `/v1/investigations` | 查询最近的故障调查 |
| `GET` | `/v1/investigations/{id}` | 查询一份调查报告 |
| `GET` | `/v1/investigations/{id}/audit` | 查询调查的审计轨迹 |

## 安全边界

当前部署的 Agent 只有只读能力，不能重启服务、回滚版本、修改账号或直接提交工单。代码中包含一个用于
演示策略控制的工单草稿工具，但它没有注册到部署 Agent 中。即使模型主动请求破坏性工具，注册中心也会
按照策略阻止执行。

更多说明参见[安全模型](docs/SECURITY.md)和[运维指南](docs/OPERATIONS.md)。

## 参考资料

Agent 运行时与评估设计所参考的公开资料见[参考资料](docs/REFERENCES.md)。

## 当前限制

- 默认模式使用确定性模拟数据；企业 HTTP 适配器已经实现并通过本地网关测试，但没有连接任何公司的内部系统。
- SQLite 适合单实例演示；多实例生产部署应使用 PostgreSQL。
- HTTP 接口同步执行诊断；生产环境中的长任务应交给消息队列和 Worker。
- 离线评估衡量编排行为，不衡量真实模型诊断结论的正确性。
- 当前没有浏览器图形界面，对外接口是 REST/OpenAPI。

生产集成路径参见[后续路线图](docs/ROADMAP.md)。

## 开源协议

本项目使用 MIT 协议，详见 [LICENSE](LICENSE)。
