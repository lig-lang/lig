# window.dll、program.dll、files.dll を作る。Visual Studio の「C++ によるデスクトップ開発」が要る。
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$version = '1.0.4443.33'
$hash = 'A570CB0767DB31C525040C4F889AA32CEDBD71FF92D5FC2E0E98B85F9530D44B'
$work = Join-Path ([IO.Path]::GetTempPath()) "lig-window-$PID"
$null = New-Item -ItemType Directory $work
try {
    # WebView2 の SDK を、Microsoft の配布元から取得する。
    $sdk = Join-Path $work 'sdk.zip'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -UseBasicParsing "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile $sdk
    if ((Get-FileHash $sdk).Hash -ne $hash) { throw 'The WebView2 SDK is not the expected file.' }
    Expand-Archive $sdk (Join-Path $work 'sdk')
    $native = Join-Path $work 'sdk\build\native'

    $vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $vs) { throw 'Visual Studio with the C++ tools was not found.' }
    $build = Join-Path $work 'build.cmd'
    [IO.File]::WriteAllText($build, @"
@call "$vs\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
@cd /d "$work" || exit /b 1
@set CL=/nologo /utf-8 /std:c++17 /O2 /MT /EHsc /W4 /WX /LD
@cl /external:W0 /external:I "$native\include" window.cpp /link /guard:cf "$native\x64\WebView2LoaderStatic.lib" ^
  user32.lib gdi32.lib ole32.lib shell32.lib shlwapi.lib dwmapi.lib advapi32.lib version.lib || exit /b 1
@cl program.cpp /link /guard:cf user32.lib || exit /b 1
@cl files.cpp /link /guard:cf user32.lib ole32.lib shell32.lib shlwapi.lib || exit /b 1
"@, [Text.Encoding]::Default)
    Copy-Item (Join-Path $PSScriptRoot '*.cpp'), (Join-Path $PSScriptRoot '*.h') $work
    cmd /c $build
    if ($LASTEXITCODE) { throw 'The compiler failed.' }
    Copy-Item (Join-Path $work '*.dll') $PSScriptRoot
    # window.dll には WebView2 の部品が入るので、使用条件を一緒に配る。
    Copy-Item (Join-Path $work 'sdk\LICENSE.txt') (Join-Path $PSScriptRoot 'WebView2-LICENSE.txt')
} finally { Remove-Item $work -Recurse -Force }
