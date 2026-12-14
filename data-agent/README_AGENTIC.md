# 证券客户营销问数

当前项目使用华泰证券杯 Agentic 智能问数数据集。默认使用本地 Qwen2.5-Coder 3B，向量模型、Qdrant、Elasticsearch 和业务数据均保存在本地。

## 1. 启动依赖服务

如果本机 MySQL 已经运行，只启动其余依赖：

```powershell
cd docker
docker compose up -d qdrant elasticsearch embedding
```

应用数据库和元数据库名称仍为 `dw`、`meta`。连接参数在 `conf/app_config.yaml` 中配置。

## 2. 导入数据集

在 `data-agent` 目录执行：

```powershell
python -m app.scripts.load_agentic_dataset `
  --data-dir "D:\华泰证券杯企业命题数据集（请勿外传）\Agentic智能问数在客户营销场景的应用数据集" `
  --archive-retail
```

首次导入会把旧零售表重命名为 `retail_` 前缀。后续重复导入会保留已有 `retail_` 备份，并重建当前业务表。

## 3. 重建元知识和向量库

```powershell
python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml
```

该命令默认先清空 MySQL 元数据、Qdrant 集合和 ES 索引，避免旧数据集污染召回。

## 4. 启动本地大模型

本地模型文件：

```text
D:\ollama\models\qwen2.5-coder-3b-instruct-q4_k_m.gguf
```

在 `data-agent` 目录启动本地 OpenAI 兼容服务：

```powershell
uv pip install --python .\.venv\Scripts\python.exe `
  --only-binary llama-cpp-python `
  --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu `
  "llama-cpp-python[server]==0.2.82"

.\.venv\Scripts\python.exe -m app.scripts.start_local_llm
```

检查当前模型配置：

```powershell
.\.venv\Scripts\python.exe -m app.scripts.check_model_profile
```

默认配置：

```text
Profile：local_qwen_3b
Endpoint：http://127.0.0.1:11434/v1
Model：qwen2.5-coder-3b
Context：8192 tokens
```

## 5. 切换大模型

模型配置集中在 `conf/app_config.yaml` 的 `llm.profiles`。

切换到远程 GPU 服务器时，不需要修改 Agent 代码，只需设置：

```powershell
$env:LLM_PROFILE="server_model"
$env:SERVER_LLM_BASE_URL="http://GPU服务器地址:8001/v1"
$env:SERVER_LLM_MODEL="Qwen2.5-Coder-14B-Instruct"
$env:SERVER_LLM_API_KEY="内网服务令牌"
```

服务器只需部署兼容 OpenAI `/v1/chat/completions` 的推理服务，例如 vLLM、SGLang、TGI 或 Ollama。

## 6. 启动接口

```powershell
uvicorn main:app --host 127.0.0.1 --port 8000
```

## 7. 运行问答基准

```powershell
python -m app.scripts.evaluate_agentic_qa
```

基准问题位于 `app/scripts/evaluate_agentic_qa.py`，按执行结果与金标准 SQL 结果是否一致计分。

## 8. 服务器模型极速验收

模型服务启动并建立 SSH 隧道后，从 `data-agent` 目录执行：

```powershell
.\run_server_acceptance.ps1 `
  -BaseUrl "http://127.0.0.1:18008/v1" `
  -Model "<接口返回的模型 ID>"
```

脚本会依次完成：

1. 显示当前 `server_model` 配置；
2. 检查 `/v1/models`、`/v1/chat/completions`、JSON 输出和 SQL 输出；
3. 自动启动并检查 MySQL、Elasticsearch、Qdrant 和 Embedding；
4. 检查 Qdrant 集合、ES 索引和关键业务表是否有数据；
5. 运行 Q1-Q7 基准并保存逐题耗时和结构化报告。

报告默认写入：

```text
output/server_acceptance_<时间>/model_preflight.json
output/server_acceptance_<时间>/local_data_preflight.json
output/server_acceptance_<时间>/agentic_acceptance.json
```

也可以只做模型预检：

```powershell
.\run_server_acceptance.ps1 `
  -BaseUrl "http://127.0.0.1:18008/v1" `
  -Model "<接口返回的模型 ID>" `
  -SkipAcceptance
```

租 GPU 前可在没有模型服务的情况下检查本地依赖和数据：

```powershell
.\run_server_acceptance.ps1 -LocalCheckOnly
```
