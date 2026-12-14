# Agentic 智能问数在客户营销场景的应用

本仓库包含两个子项目：

- `data-agent`：FastAPI、LangGraph、SQL 生成与校验、本地检索和模型调用服务。
- `date-agent-frontend`：Vue 3 问数界面。

## 环境配置

复制配置模板并填写本地值：

```powershell
Copy-Item .\data-agent\.env.example .\data-agent\.env
```

至少需要配置以下环境变量：

```text
LLM_PROFILE=server_model
SERVER_LLM_BASE_URL=http://127.0.0.1:18008/v1
SERVER_LLM_MODEL=qwen3.8-27b-fp8
SERVER_LLM_API_KEY=<internal-token>
MYSQL_USER=<mysql-user>
MYSQL_PASSWORD=<mysql-password>
MYSQL_ROOT_PASSWORD=<mysql-root-password>
```

真实密钥、数据库密码、日志、模型权重、虚拟环境、前端依赖和赛事数据均不进入仓库。

## 启动依赖

```powershell
cd .\data-agent\docker
docker compose up -d
```

本地向量模型需要按照 `data-agent/docker/embedding/bge-large-zh-v1.5` 的目录结构自行
下载，模型权重不会提交到 GitHub。

## 启动后端

```powershell
cd .\data-agent
uv sync
uvicorn main:app --host 127.0.0.1 --port 8000
```

## 启动前端

```powershell
cd .\date-agent-frontend
npm ci
npm run dev
```

## 数据说明

赛事数据和构造出的业务数据库不随仓库分发。运行问数前，需要使用
`app/scripts/load_agentic_dataset.py` 导入本地数据，并通过
`app/scripts/build_meta_knowledge.py` 构建元知识、Qdrant 集合和 Elasticsearch 索引。
