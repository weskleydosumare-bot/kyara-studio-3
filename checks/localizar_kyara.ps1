# Consulta local da central em uso. Retorna só os campos necessários para a homologação.
$ErrorActionPreference = 'Stop'

function Get-KyaraProfileKind($Process) {
    if (-not $Process.CommandLine -or -not $env:LOCALAPPDATA) { return 'desconhecido' }
    $standard = Join-Path $env:LOCALAPPDATA 'KyaraStudio3'
    $sentinel = Join-Path $env:LOCALAPPDATA 'SentinelX\workspace\Kyara-Studio-3'
    $argument = [regex]::Match($Process.CommandLine, '(?:^|\s)--?dir(?:=|\s+)("[^"]+"|[^\s"]+)')
    if ($argument.Success) {
        $path = $argument.Groups[1].Value.Trim('"').TrimEnd('\')
        if ($path -ieq $standard) { return 'padrao' }
        if ($path -ieq $sentinel) { return 'SentinelX' }
        return 'personalizado'
    }
    if (-not (Test-Path -LiteralPath $standard)) {
        $marker = Join-Path $sentinel 'perfil-kyara.txt'
        if ((Test-Path -LiteralPath $marker -PathType Leaf) -and
                (Get-Content -LiteralPath $marker -Raw).Trim() -eq 'Kyara Studio 3') {
            return 'SentinelX'
        }
    }
    return 'padrao'
}

function Get-KyaraLocalListeners([int]$ProcessId) {
    Get-NetTCPConnection -OwningProcess $ProcessId -State Listen -LocalAddress '127.0.0.1' -ErrorAction SilentlyContinue
}

try {
    $centrals = @(Get-CimInstance Win32_Process -Filter "Name = 'Kyara-Studio-3.exe'")
} catch {
    [pscustomobject]@{estado = 'consulta-indisponivel'}
    return
}
if ($centrals.Count -eq 0) {
    [pscustomobject]@{estado = 'nao-encontrada'}
    return
}

Add-Type -AssemblyName System.Net.Http
$handler = [System.Net.Http.HttpClientHandler]::new()
$handler.AllowAutoRedirect = $false
$handler.UseProxy = $false
$client = [System.Net.Http.HttpClient]::new($handler)
$client.Timeout = [TimeSpan]::FromSeconds(3)
$client.MaxResponseContentBufferSize = 8MB
try {
    foreach ($central in $centrals) {
        $kind = Get-KyaraProfileKind $central
        $listeners = @(Get-KyaraLocalListeners $central.ProcessId)
        if ($listeners.Count -eq 0) {
            [pscustomobject]@{estado = 'sem-porta-local'; perfil = $kind; pid = $central.ProcessId}
            continue
        }
        foreach ($listener in $listeners) {
            $port = [int]$listener.LocalPort
            $result = [ordered]@{estado = 'sem-resposta'; perfil = $kind; pid = $central.ProcessId; porta = $port; versao = $null}
            try {
                $reply = $client.GetAsync("http://127.0.0.1:$port/api/state").GetAwaiter().GetResult()
                try {
                    if ([int]$reply.StatusCode -eq 200) {
                        $state = $reply.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json
                        $owner = Get-KyaraLocalListeners $central.ProcessId | Where-Object LocalPort -eq $port
                        if ($owner -and $state.Version -is [string] -and $state.Version -match '^\d+\.\d+\.\d+$') {
                            $result.estado = 'confirmada'
                            $result.versao = $state.Version
                        }
                    }
                } finally {
                    $reply.Dispose()
                }
            } catch {
                # A central pode fechar enquanto o diagnóstico consulta o estado.
            }
            [pscustomobject]$result
        }
    }
} finally {
    $client.Dispose()
}
