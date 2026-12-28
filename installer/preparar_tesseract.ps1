$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$output = Join-Path $PSScriptRoot "..\build\tesseract"
$temp = Join-Path ([IO.Path]::GetTempPath()) ("kyara-tesseract-" + [Guid]::NewGuid())
$zip = (Get-Command 7z.exe -ErrorAction SilentlyContinue).Source
if (-not $zip) { $zip = Join-Path $env:ProgramFiles "7-Zip\7z.exe" }

function Save-VerifiedFile([string]$Url, [string]$Destination, [string]$Sha256) {
    Invoke-WebRequest -Uri $Url -OutFile $Destination
    $actual = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash
    if ($actual -ne $Sha256) {
        throw "Falha na verificação SHA-256 de $Destination ($actual)."
    }
}

New-Item -ItemType Directory -Path $temp | Out-Null
try {
    if (-not (Test-Path -LiteralPath $zip -PathType Leaf)) {
        $msi = Join-Path $temp "7zip-oficial.msi"
        $tools = Join-Path $temp "7zip"
        Save-VerifiedFile "https://github.com/ip7z/7zip/releases/download/26.06/7z2606-x64.msi" `
            $msi "6dc822569e777d9a3ecd5ffcbc22b55600af87e6c5d9810a64e8566cf5a4af9f"
        $unpack = Start-Process msiexec.exe -Wait -PassThru -ArgumentList @(
            "/a", ('"{0}"' -f $msi), "/qn", "/norestart", ('TARGETDIR="{0}"' -f $tools)
        )
        if ($unpack.ExitCode -ne 0) { throw "Falha ao extrair o 7-Zip ($($unpack.ExitCode))." }
        $zip = (Get-ChildItem -LiteralPath $tools -Recurse -File -Filter "7z.exe" | Select-Object -First 1).FullName
        if (-not $zip) { throw "7z.exe ausente na extração do MSI." }
    }
    $archive = Join-Path $temp "tesseract-oficial.exe"
    $extracted = Join-Path $temp "extraido"
    Save-VerifiedFile `
        "https://github.com/tesseract-ocr/tesseract/releases/download/5.5.6/tesseract-ocr-w64-setup-5.5.6.20261219.exe" `
        $archive "094084a2c183be3b2d834ae5e15a942ebb85695ea164b1364e50d650c931d7e8"
    & $zip x -y "-o$extracted" $archive
    if ($LASTEXITCODE -ne 0) { throw "Falha ao extrair o Tesseract oficial." }

    $tessdata = Join-Path $output "tessdata"
    New-Item -ItemType Directory -Path $tessdata -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $extracted "tesseract.exe") -Destination $output -Force
    Get-ChildItem -LiteralPath $extracted -Filter "*.dll" -File | Copy-Item -Destination $output -Force
    Copy-Item -LiteralPath (Join-Path $extracted "doc") -Destination $output -Recurse -Force

    $data = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/87416418657359cb625c412a48b6e1d6d41c29bd"
    Save-VerifiedFile "$data/eng.traineddata" (Join-Path $tessdata "eng.traineddata") `
        "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
    Save-VerifiedFile "$data/LICENSE" (Join-Path $tessdata "LICENSE") `
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
    $languages = & (Join-Path $output "tesseract.exe") --list-langs --tessdata-dir $tessdata
    if ($LASTEXITCODE -ne 0 -or $languages -notcontains "eng") {
        throw "A reserva portátil do Tesseract não encontrou o modelo de inglês."
    }
} finally {
    Remove-Item -LiteralPath $temp -Recurse -Force
}
