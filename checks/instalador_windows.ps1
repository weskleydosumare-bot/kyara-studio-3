param(
    [string]$Setup = "dist\Kyara-Studio-3-Setup.exe",
    [string]$Executable = "Kyara-Studio-3.exe",
    [switch]$WithTesseract
)

$ErrorActionPreference = "Stop"
$Setup = (Resolve-Path -LiteralPath $Setup).Path
$exeHash = (Get-FileHash -LiteralPath $Executable -Algorithm SHA512).Hash
$appName = "Kyara Studio 3"
$exeName = "Kyara-Studio-3.exe"
$homePath = [Environment]::GetFolderPath("LocalApplicationData")
$standard = Join-Path $homePath "KyaraStudio3"
$prepared = Join-Path $homePath "SentinelX\workspace\Kyara-Studio-3"
$desktop = Join-Path ([Environment]::GetFolderPath("DesktopDirectory")) "$appName.lnk"
$programs = Join-Path ([Environment]::GetFolderPath("Programs")) "$appName.lnk"
$uninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{CBFD7245-2D20-4AF4-8985-DCDAA89EF74B}_is1"
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$silent = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
$shell = New-Object -ComObject WScript.Shell

function Get-KyaraStartup {
    [Microsoft.Win32.Registry]::GetValue(
        "HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run", "KyaraStudio3", $null
    )
}

foreach ($path in @($standard, $prepared, $desktop, $programs, $uninstallKey)) {
    if (Test-Path -LiteralPath $path) { throw "Use um perfil descartável para o ensaio. Já existe: $path" }
}
if ($null -ne (Get-KyaraStartup)) {
    throw "O perfil do ensaio já tem a inicialização da Kyara."
}

function Test-Installation([string]$Folder) {
    $target = Join-Path $Folder $exeName
    if ((Get-FileHash -LiteralPath $target -Algorithm SHA512).Hash -ne $exeHash) {
        throw "O executável instalado difere do executável aprovado."
    }
    $manifest = (Get-Content -LiteralPath (Join-Path $Folder "SHA512.txt") -Raw).Trim()
    if ($manifest -cne ('{0}  {1}' -f $exeHash.ToLowerInvariant(), $exeName)) {
        throw "O SHA512.txt instalado não identifica o executável."
    }
    foreach ($link in @($desktop, $programs)) {
        if (-not (Test-Path -LiteralPath $link)) { throw "Atalho ausente: $link" }
        $shortcut = $shell.CreateShortcut($link)
        if ($shortcut.TargetPath -ne $target -or $shortcut.WorkingDirectory -ne $Folder -or
            $shortcut.Arguments -ne ('-dir "{0}"' -f $Folder) -or
            ($shortcut.IconLocation -replace ',\s*0$', '').Trim('"') -ne (Join-Path $Folder "Kyara.ico")) {
            throw "Atalho inválido: $link"
        }
    }
    if ((Get-ItemProperty -LiteralPath $uninstallKey).DisplayName -ne $appName) {
        throw "A instalação não foi registrada no Windows."
    }
    if ($WithTesseract) {
        $portable = Join-Path $Folder "motor\tesseract"
        $languages = & (Join-Path $portable "tesseract.exe") --list-langs --tessdata-dir (Join-Path $portable "tessdata")
        if ($LASTEXITCODE -ne 0 -or $languages -notcontains "eng") {
            throw "O instalador não entregou o Tesseract de reserva com o modelo de inglês."
        }
    }
}

function Install-Kyara {
    $log = Join-Path ([IO.Path]::GetTempPath()) "kyara-ensaio-instalador.log"
    $process = Start-Process -FilePath $Setup -ArgumentList ($silent + ('/LOG="{0}"' -f $log)) -PassThru -Wait
    if ($process.ExitCode -ne 0) {
        if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 24 }
        throw "Falha do instalador: $($process.ExitCode)"
    }
}

function Uninstall-Kyara {
    $command = (Get-ItemProperty -LiteralPath $uninstallKey).UninstallString
    $process = Start-Process -FilePath ($command.Trim('"')) -ArgumentList $silent -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw "Falha da desinstalação: $($process.ExitCode)" }
    foreach ($path in @($desktop, $programs, $uninstallKey)) {
        if (Test-Path -LiteralPath $path) { throw "A desinstalação deixou: $path" }
    }
}

New-Item -ItemType Directory -Path (Join-Path $prepared "OBS PORTATIL") -Force | Out-Null
New-Item -ItemType Directory -Path $standard | Out-Null
$standardPlaceholder = Join-Path $standard $exeName
Set-Content -LiteralPath $standardPlaceholder -Value "Cópia inativa sem perfil" -Encoding utf8NoBOM
$standardHash = (Get-FileHash -LiteralPath $standardPlaceholder).Hash
$settings = Join-Path $prepared "estudio.json"
$obsFixture = Join-Path $prepared "OBS PORTATIL\configuracao-ensaio.txt"
Set-Content -LiteralPath $settings -Value '{"Settings":{"Port":4457,"Channel":"@palpitesdoxerifaojb","Launch":false}}' -Encoding utf8NoBOM
Set-Content -LiteralPath $obsFixture -Value "Dados do OBS do ensaio" -Encoding utf8NoBOM
$settingsHash = (Get-FileHash -LiteralPath $settings).Hash
$obsHash = (Get-FileHash -LiteralPath $obsFixture).Hash

Install-Kyara
Test-Installation -Folder $prepared
if ((Get-FileHash -LiteralPath $standardPlaceholder).Hash -ne $standardHash -or
    (Test-Path -LiteralPath (Join-Path $standard "SHA512.txt"))) {
    throw "O instalador gravou na pasta da cópia inativa."
}

$shortcut = $shell.CreateShortcut($desktop)
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$listener.Start()
$port = $listener.LocalEndpoint.Port
$listener.Stop()
$central = Start-Process -FilePath $shortcut.TargetPath -WorkingDirectory $shortcut.WorkingDirectory `
    -ArgumentList "$($shortcut.Arguments) -manual -quiet -port $port" -PassThru
try {
    $address = "http://127.0.0.1:$port"
    $state = $null
    $deadline = [DateTime]::UtcNow.AddSeconds(15)
    while ([DateTime]::UtcNow -lt $deadline -and -not $central.HasExited) {
        try { $state = Invoke-RestMethod -Uri "$address/api/state" -TimeoutSec 2; break }
        catch { Start-Sleep -Milliseconds 250 }
    }
    if ($null -eq $state -or $state.Settings.Port -ne 4457 -or $state.Settings.Channel -ne "@palpitesdoxerifaojb") {
        throw "O destino do atalho não abriu a central com as configurações existentes."
    }
    $busy = Start-Process -FilePath $Setup -ArgumentList $silent -PassThru -Wait
    if ($busy.ExitCode -eq 0 -or $central.HasExited) {
        throw "O instalador tentou substituir a central em uso."
    }
} finally {
    if (-not $central.HasExited) {
        Stop-Process -Id $central.Id
        if (-not $central.WaitForExit(10000)) { throw "A central de ensaio não encerrou." }
    }
    $central.Dispose()
}
Write-Host "Atalho abre a central e o instalador respeita o executável em uso."

$installed = Join-Path $prepared $exeName
# O Windows pode manter o arquivo de teste bloqueado após o fim do processo.
# Repita só a gravação da versão fictícia, sem repetir o instalador.
$deadline = [DateTime]::UtcNow.AddSeconds(12)
while ($true) {
    try {
        [IO.File]::WriteAllText($installed, "Executável anterior do ensaio")
        break
    } catch {
        $code = $_.Exception.GetBaseException().HResult -band 0xffff
        if ($code -notin 32, 33, 1224 -or [DateTime]::UtcNow -ge $deadline) { throw }
        Start-Sleep -Milliseconds 200
    }
}
Install-Kyara
Test-Installation -Folder $prepared
if (-not (Test-Path -LiteralPath $runKey)) { New-Item -Path $runKey | Out-Null }
Set-ItemProperty -LiteralPath $runKey -Name KyaraStudio3 -Value ('"{0}" -quiet -dir "{1}"' -f $installed, $prepared)
Uninstall-Kyara
if ((Test-Path -LiteralPath $installed) -or
    $null -ne (Get-KyaraStartup) -or
    (Get-FileHash -LiteralPath $settings).Hash -ne $settingsHash -or
    (Get-FileHash -LiteralPath $obsFixture).Hash -ne $obsHash) {
    throw "A atualização ou a desinstalação deixou a inicialização ou alterou os dados."
}
Write-Host "Perfil preparado reaproveitado. Atualização, desinstalação e preservação dos dados verificadas."

Move-Item -LiteralPath $settings -Destination (Join-Path $prepared "perfil-preservado-ensaio.json")
Remove-Item -LiteralPath $standardPlaceholder
Remove-Item -LiteralPath $standard
Install-Kyara
Test-Installation -Folder $standard
Uninstall-Kyara
Write-Host "Instalação nova, atalhos e remoção verificados no perfil padrão."
