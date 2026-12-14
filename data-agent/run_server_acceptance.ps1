param(
    [string]$BaseUrl = $env:SERVER_LLM_BASE_URL,
    [string]$Model = $env:SERVER_LLM_MODEL,
    [string]$ApiKey = $env:SERVER_LLM_API_KEY,
    [string]$Ids = "Q1,Q2,Q3,Q4,Q5,Q6,Q7",
    [switch]$SkipInfrastructure,
    [switch]$SkipAcceptance,
    [switch]$NoAutoStartDependencies,
    [switch]$LocalCheckOnly
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

if (-not $LocalCheckOnly) {
    if (-not $BaseUrl) {
        throw "缺少 -BaseUrl。例如 http://127.0.0.1:18008/v1"
    }
    if (-not $Model) {
        throw "缺少 -Model。请使用 /v1/models 返回的模型 ID。"
    }
    if (-not $ApiKey) {
        $secureKey = Read-Host "请输入模型服务 API Key；无鉴权可直接回车" -AsSecureString
        if ($secureKey.Length -gt 0) {
            $ApiKey = [System.Net.NetworkCredential]::new("", $secureKey).Password
        } else {
            $ApiKey = "internal"
        }
    }
    $env:LLM_PROFILE = "server_model"
    $env:SERVER_LLM_BASE_URL = $BaseUrl
    $env:SERVER_LLM_MODEL = $Model
    $env:SERVER_LLM_API_KEY = $ApiKey
}

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) {
    throw "项目虚拟环境不存在：$Python"
}

function Test-LocalPort {
    param([int]$Port)
    return Test-NetConnection `
        -ComputerName "127.0.0.1" `
        -Port $Port `
        -InformationLevel Quiet `
        -WarningAction SilentlyContinue
}

function Wait-LocalPort {
    param(
        [int]$Port,
        [int]$TimeoutSeconds = 120
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        if (Test-LocalPort -Port $Port) {
            return $true
        }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $deadline)
    return $false
}

function Test-HttpReady {
    param([string]$Uri)
    try {
        $response = Invoke-WebRequest `
            -Uri $Uri `
            -TimeoutSec 5 `
            -UseBasicParsing `
            -ErrorAction Stop
        return $response.StatusCode -ge 200 -and $response.StatusCode -lt 400
    } catch {
        return $false
    }
}

function Wait-HttpReady {
    param(
        [string]$Name,
        [string]$Uri,
        [int]$TimeoutSeconds = 180
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        if (Test-HttpReady -Uri $Uri) {
            return $true
        }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $deadline)
    Write-Host "  $Name HTTP 健康检查超时：$Uri" -ForegroundColor Red
    return $false
}

function Start-LocalDependencies {
    $RequiredPorts = @(9200, 6333, 8081)
    $MissingPorts = @($RequiredPorts | Where-Object { -not (Test-LocalPort -Port $_) })
    if ($MissingPorts.Count -eq 0) {
        return
    }

    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        $DockerDesktop = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
        if (-not (Test-Path -LiteralPath $DockerDesktop)) {
            throw "Docker Desktop 未安装，且本地依赖未启动"
        }
        Write-Host "  启动 Docker Desktop..." -ForegroundColor Yellow
        Start-Process -FilePath $DockerDesktop -WindowStyle Hidden

        $dockerReady = $false
        for ($attempt = 0; $attempt -lt 45; $attempt++) {
            Start-Sleep -Seconds 2
            docker info *> $null
            if ($LASTEXITCODE -eq 0) {
                $dockerReady = $true
                break
            }
        }
        if (-not $dockerReady) {
            throw "Docker Desktop 在 90 秒内未就绪"
        }
    }

    Write-Host "  启动 Qdrant、Elasticsearch 和 Embedding..." -ForegroundColor Yellow
    docker compose `
        -f (Join-Path $ProjectRoot "docker\docker-compose.yaml") `
        up -d qdrant elasticsearch embedding
    if ($LASTEXITCODE -ne 0) {
        throw "本地依赖容器启动失败"
    }

    foreach ($port in $RequiredPorts) {
        if (-not (Wait-LocalPort -Port $port -TimeoutSeconds 180)) {
            throw "依赖端口 127.0.0.1:$port 在 180 秒内未就绪"
        }
    }
}

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$OutputRoot = Join-Path $ProjectRoot "output\server_acceptance_$Stamp"
New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null

if (-not $LocalCheckOnly) {
    Write-Host "`n[1/3] 当前模型配置" -ForegroundColor Cyan
    & $Python -m app.scripts.check_model_profile
    if ($LASTEXITCODE -ne 0) {
        throw "模型配置检查失败"
    }

    Write-Host "`n[2/3] 模型 API 与结构化输出预检" -ForegroundColor Cyan
    & $Python -m app.scripts.preflight_model_service `
        --output (Join-Path $OutputRoot "model_preflight.json")
    if ($LASTEXITCODE -ne 0) {
        throw "模型服务预检失败，请查看 $OutputRoot\model_preflight.json"
    }
}

if (-not $SkipInfrastructure) {
    Write-Host "`n检查本地依赖端口：" -ForegroundColor Cyan
    if (-not $NoAutoStartDependencies) {
        Start-LocalDependencies
    }
    $HealthChecks = [ordered]@{
        Elasticsearch = "http://127.0.0.1:9200/_cluster/health"
        Qdrant        = "http://127.0.0.1:6333/readyz"
        Embedding     = "http://127.0.0.1:8081/health"
    }
    foreach ($HealthCheck in $HealthChecks.GetEnumerator()) {
        if (-not (Wait-HttpReady -Name $HealthCheck.Key -Uri $HealthCheck.Value)) {
            throw "依赖服务健康检查失败：$($HealthCheck.Key)"
        }
    }
    $Services = [ordered]@{
        MySQL     = 3306
        Elasticsearch = 9200
        Qdrant    = 6333
        Embedding = 8081
    }
    $Missing = @()
    foreach ($Service in $Services.GetEnumerator()) {
        $Open = Test-LocalPort -Port $Service.Value
        if ($Open) {
            Write-Host "  $($Service.Key):$($Service.Value) OK" -ForegroundColor Green
        } else {
            Write-Host "  $($Service.Key):$($Service.Value) 未启动" -ForegroundColor Red
            $Missing += "$($Service.Key):$($Service.Value)"
        }
    }
    if ($Missing.Count -gt 0) {
        throw "依赖服务未就绪：$($Missing -join ', ')"
    }

    Write-Host "`n检查本地数据完整性：" -ForegroundColor Cyan
    & $Python -m app.scripts.preflight_local_data `
        --output (Join-Path $OutputRoot "local_data_preflight.json")
    if ($LASTEXITCODE -ne 0) {
        throw "本地数据预检失败，请查看 $OutputRoot\local_data_preflight.json"
    }
}

if ($SkipAcceptance -or $LocalCheckOnly) {
    Write-Host "`n本地环境检查完成；未运行模型服务和 7 题验收。" -ForegroundColor Green
    exit 0
}

Write-Host "`n[3/3] 运行 Agentic 7 题验收" -ForegroundColor Cyan
$AcceptanceOutput = Join-Path $OutputRoot "agentic_acceptance.json"
$Arguments = @(
    "-m", "app.scripts.evaluate_agentic_qa",
    "--output", $AcceptanceOutput
)
if ($Ids) {
    $Arguments += @("--ids", $Ids)
}
& $Python @Arguments
if ($LASTEXITCODE -ne 0) {
    throw "7 题验收执行失败，请查看 $AcceptanceOutput"
}

Write-Host "`n服务器模型验收完成：$OutputRoot" -ForegroundColor Green
