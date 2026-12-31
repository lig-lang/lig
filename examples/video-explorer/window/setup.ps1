# WebView2 の接続用の部品を、Microsoft の配布元から取得する。
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$version = '1.0.4443.33'
$hash = 'A570CB0767DB31C525040C4F889AA32CEDBD71FF92D5FC2E0E98B85F9530D44B'
$target = Join-Path $PSScriptRoot 'webview2'
$archive = Join-Path $env:TEMP "webview2-$PID.zip"
$partial = "$target-$PID"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
try {
    Write-Host 'WebView2 の部品を取得しています...'
    Invoke-WebRequest -UseBasicParsing "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile $archive
    if ((Get-FileHash $archive).Hash -ne $hash) { throw '取得したファイルが想定と違います。' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($archive)
    try {
        $wanted = @{
            'lib/net462/Microsoft.Web.WebView2.Core.dll'     = 'Microsoft.Web.WebView2.Core.dll'
            'lib/net462/Microsoft.Web.WebView2.WinForms.dll' = 'Microsoft.Web.WebView2.WinForms.dll'
            'runtimes/win-x64/native/WebView2Loader.dll'     = 'x64\WebView2Loader.dll'
            'runtimes/win-arm64/native/WebView2Loader.dll'   = 'arm64\WebView2Loader.dll'
            'runtimes/win-x86/native/WebView2Loader.dll'     = 'x86\WebView2Loader.dll'
            'LICENSE.txt'                                    = 'LICENSE.txt'
            'NOTICE.txt'                                     = 'NOTICE.txt'
        }
        foreach ($name in $wanted.Keys) {
            $path = Join-Path $partial $wanted[$name]
            $null = New-Item -ItemType Directory -Force (Split-Path $path)
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($zip.GetEntry($name), $path)
        }
    } finally { $zip.Dispose() }
    # 途中で止まっても、欠けた部品で起動しないように、そろってから名前を付ける。
    Move-Item -LiteralPath $partial $target
} catch {
    Write-Host "取得できません: $_"
    exit 1
} finally {
    Remove-Item -LiteralPath $archive, $partial -Recurse -Force -ErrorAction SilentlyContinue
}
