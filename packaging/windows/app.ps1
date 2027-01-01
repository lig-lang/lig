# app ライブラリを配布する zip を作る。先に stdlib\app\build.ps1 で DLL を作っておく。
param([Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'
$root = Split-Path (Split-Path $PSScriptRoot)
$library = Join-Path $root 'stdlib\app'
$work = Join-Path ([IO.Path]::GetTempPath()) "lig-app-$PID"
$app = Join-Path $work 'app'
$null = New-Item -ItemType Directory $app
try {
    foreach ($name in 'window.lig', 'program.lig', 'files.lig', 'fields.lig', 'window.dll', 'program.dll', 'files.dll',
        'page.html', 'README.md', 'WebView2-LICENSE.txt') { Copy-Item (Join-Path $library $name) $app }
    Copy-Item (Join-Path $root 'LICENSE') (Join-Path $app 'LICENSE.txt')
    $dist = Join-Path $root 'dist'
    $null = New-Item -ItemType Directory -Force $dist
    Compress-Archive $app (Join-Path $dist "lig-app-$Version-windows-x86_64.zip")
} finally { Remove-Item $work -Recurse -Force }
