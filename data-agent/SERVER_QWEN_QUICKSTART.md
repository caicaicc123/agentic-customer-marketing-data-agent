# AutoDL Qwen 服务快速验收

本流程用于租用预装 Qwen 的自动 GPU 实例后，以最少付费时间完成服务验证和
Agentic 问数验收。模型服务必须运行在自己租用的 GPU 实例中，不使用第三方
大模型 API。

## 1. AutoDL 实例

目标镜像：

```text
QwenLM/Qwen3.8/Qwen3.8-ALL
```

该镜像说明要求单卡显存不低于 48GB，推荐：

```text
RTX 4090 48GB
或 RTX 3090 48GB
```

24GB 显卡会因显存不足启动失败，不要选择。

## 2. 在 AutoDL 容器内启动服务

进入 JupyterLab 终端后，先检查脚本：

```bash
cd /root
ls -lh
sed -n '1,240p' ./下载模型.sh
sed -n '1,240p' ./start_service.sh
```

确认没有未知外传逻辑后执行：

```bash
bash ./下载模型.sh
bash ./start_service.sh
tail -f /root/qwen38_start.log
```

镜像约定：

```text
6006：网页版推理
6008：API
```

## 3. 在 Windows 建立 SSH 隧道

使用 AutoDL 实例页面提供的 SSH 地址和端口：

```powershell
ssh -p <AutoDL SSH端口> -CNg `
  -L 18008:127.0.0.1:6008 `
  root@<AutoDL SSH地址>
```

隧道建立后，在另一个 PowerShell 窗口确认模型：

```powershell
curl.exe http://127.0.0.1:18008/v1/models
```

返回结果中的模型 `id` 用于下一步 `-Model` 参数。

## 4. 项目本地依赖

验收脚本默认自动启动 Docker Desktop 及以下容器：

```text
Qdrant
Elasticsearch
Embedding
```

MySQL 必须是运行状态，且已完成新数据集导入、元数据构建和向量库构建。
如果不需要自动启动，可以增加 `-NoAutoStartDependencies`。

租 GPU 前先执行一次本地检查：

```powershell
.\run_server_acceptance.ps1 -LocalCheckOnly
```

## 5. 一键预检和七题验收

```powershell
.\run_server_acceptance.ps1 `
  -BaseUrl "http://127.0.0.1:18008/v1" `
  -Model "<接口返回的模型 ID>"
```

脚本会依次完成：

1. `server_model` 配置检查；
2. `/v1/models` 和 `/v1/chat/completions` 检查；
3. JSON 指令遵循检查；
4. SQL 输出检查；
5. 自动启动并检查 MySQL、Elasticsearch、Qdrant、Embedding；
6. Qdrant 集合、ES 索引和关键业务表数据完整性检查；
7. Q1-Q7 结果一致性测试并记录逐题耗时。

结果位于：

```text
output/server_acceptance_<时间>/model_preflight.json
output/server_acceptance_<时间>/local_data_preflight.json
output/server_acceptance_<时间>/agentic_acceptance.json
```

## 6. 快速失败排查

模型配置错误：

```powershell
.\.venv\Scripts\python.exe -m app.scripts.check_model_profile
```

只测试模型 API，不运行 Agentic 七题：

```powershell
.\run_server_acceptance.ps1 `
  -BaseUrl "http://127.0.0.1:18008/v1" `
  -Model "<接口返回的模型 ID>" `
  -SkipAcceptance
```

已确认依赖服务运行时，可以跳过端口检查：

```powershell
.\run_server_acceptance.ps1 `
  -BaseUrl "http://127.0.0.1:18008/v1" `
  -Model "<接口返回的模型 ID>" `
  -SkipInfrastructure
```
