param(
    [ValidateRange(1024,65535)][int]$BackendPort = 8000,
    [ValidateRange(1024,65535)][int]$FrontendPort = 5173
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$server = $client = $null
$originalKey = $env:OPENAI_API_KEY
$originalTarget = $env:API_TARGET
$exitCode = 0

function Assert-FreePort([int]$Port) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    $listener.ExclusiveAddressUse = $true
    try { $listener.Start() }
    catch { throw "Порт $Port занят или недоступен. Освободите его и повторите запуск." }
    finally { $listener.Stop() }
}

function Stop-OwnedService($Process) {
    if ($null -ne $Process -and !$Process.HasExited) {
        & taskkill.exe /PID $Process.Id /T /F 2>$null | Out-Null
    }
}

function Find-Python {
    foreach ($candidate in @('py.exe','python.exe','python3.exe')) {
        $command = Get-Command $candidate -ErrorAction SilentlyContinue
        if (!$command) { continue }
        $options = @()
        if ($candidate -eq 'py.exe') { $options = @('-3.12') }
        $path = & $command.Source @options -c "import sys; print(sys.executable if (3,12)<=sys.version_info[:2]<=(3,14) else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $path) { return $path }
    }
    throw 'Установите Python 3.12 с python.org/downloads и добавьте его в PATH.'
}

Push-Location -LiteralPath $root
try {
    if ($BackendPort -eq $FrontendPort) { throw 'Выберите два разных порта.' }
    Assert-FreePort $BackendPort
    Assert-FreePort $FrontendPort
    $python = Find-Python
    if (!(Get-Command node.exe -ErrorAction SilentlyContinue) -or !(Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        throw 'Установите Node.js LTS вместе с npm с nodejs.org.'
    }
    $nodeVersion = [version](& node.exe -p 'process.versions.node')
    if ($nodeVersion -lt [version]'22.16.0') { throw 'Нужен Node.js 22.16 или новее с nodejs.org.' }
    $venv = Join-Path $root 'backend\.venv\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $venv)) {
        & $python -m venv backend/.venv
        if ($LASTEXITCODE) { throw 'Не удалось создать окружение Python. Проверьте установку venv и pip.' }
    }
    & $venv -c "import sys; sys.exit(not (3,12)<=sys.version_info[:2]<=(3,14))"
    if ($LASTEXITCODE) { throw 'Несовместимое окружение backend/.venv. Перенесите его и повторите запуск.' }
    $env:OPENAI_API_KEY = $null
    $pipMark = 'backend/.venv/requirements.sha256'
    $pipHash = (Get-FileHash backend/requirements.txt).Hash
    if (!(Test-Path $pipMark) -or (Get-Content $pipMark) -ne $pipHash -or !(Test-Path backend/.venv/Lib/site-packages/uvicorn)) {
        & $venv -m pip install --disable-pip-version-check -r backend/requirements.txt
        if ($LASTEXITCODE) { throw 'Не удалось установить зависимости Python. Проверьте доступ к PyPI.' }
        Set-Content $pipMark $pipHash
    }
    $npmMark = 'frontend/node_modules/.install.sha256'
    $npmHash = (Get-FileHash frontend/package-lock.json).Hash + (Get-FileHash frontend/package.json).Hash
    if (!(Test-Path $npmMark) -or (Get-Content $npmMark) -ne $npmHash -or !(Test-Path frontend/node_modules/vite/bin/vite.js)) {
        & npm.cmd --prefix frontend ci --no-audit --no-fund
        if ($LASTEXITCODE) { throw 'Не удалось установить зависимости frontend. Проверьте доступ к npm.' }
        Set-Content $npmMark $npmHash
    }
    $env:API_TARGET = "http://127.0.0.1:$BackendPort"
    $client = Start-Process node.exe -ArgumentList "node_modules/vite/bin/vite.js --host 127.0.0.1 --port $FrontendPort --strictPort" -WorkingDirectory (Join-Path $root frontend) -NoNewWindow -PassThru
    $env:OPENAI_API_KEY = $originalKey
    $server = Start-Process $venv -ArgumentList "-m uvicorn main:create_app --factory --host 127.0.0.1 --port $BackendPort" -WorkingDirectory (Join-Path $root backend) -NoNewWindow -PassThru
    $url = "http://127.0.0.1:$FrontendPort"
    $deadline = (Get-Date).AddSeconds(90)
    $ready = $false
    while (!$server.HasExited -and !$client.HasExited) {
        if (!$ready) {
            if ((Get-Date) -gt $deadline) { throw 'Сервисы не ответили за 90 секунд.' }
            try {
                $null = Invoke-RestMethod "$env:API_TARGET/api/health" -TimeoutSec 2
                $health = Invoke-RestMethod "$url/api/provider" -TimeoutSec 2
                $page = Invoke-WebRequest -UseBasicParsing $url -TimeoutSec 2
                $ready = $page.StatusCode -eq 200 -and $health.mode -in @('demo','openai')
            } catch { $ready = $false }
            if ($ready) {
                Write-Host "Приложение готово $url   Режим $($health.mode)   Остановка Ctrl+C"
                if ($health.state -eq 'configuration_error') { Write-Warning $health.detail }
            }
        }
        Start-Sleep -Milliseconds 500
    }
    throw 'Один из сервисов завершился. Проверьте сообщения выше.'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    $exitCode = 1
} finally {
    $ErrorActionPreference = 'Continue'
    Stop-OwnedService $client
    Stop-OwnedService $server
    $env:OPENAI_API_KEY = $originalKey
    $env:API_TARGET = $originalTarget
    Pop-Location
}
exit $exitCode
