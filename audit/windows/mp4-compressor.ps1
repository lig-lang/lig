# MP4 一括圧縮ツールを、Windows の実際の画面を操作して確かめる。
# Work には、まだないフォルダを渡す。
param([ValidateSet('direct', 'compiled')][string]$Mode, [string]$Work, [string]$Shots)
. (Join-Path $PSScriptRoot 'ui.ps1')
$title = 'MP4一括圧縮ツール'

function Enabled($window, [string]$name) { (Find $window 'Name' $name).Current.IsEnabled }
function Pick($window, [string[]]$paths) {
    Click (Find $window 'Name' 'MP4を複数選択')
    Choose-Path (($paths | ForEach-Object { "`"$_`"" }) -join ' ') '1148'
    Wait-For 'selection' { (Texts $window) -contains "$($paths.Count) 本を選択しました" }
}

$App = Join-Path $Work 'アプリ'
$Videos = Join-Path $Work 'my videos'
$null = New-Item -ItemType Directory $App, $Videos
Copy-Item (Join-Path $PSScriptRoot '..\..\examples\mp4-compressor\*') $App
if ($Mode -eq 'compiled') {
    # GCC のアセンブラは、システムの文字コードにない名前のフォルダを開けない。
    $build = Join-Path $Work 'build'
    $null = New-Item -ItemType Directory $build
    Copy-Item (Join-Path $App '*.lig') $build
    lig (Join-Path $build 'main.lig') --compile
    if ($LASTEXITCODE) { throw 'compile failed' }
    Move-Item (Join-Path $build 'main.exe') $App
    Remove-Item (Join-Path $App '*.lig')
}
ffmpeg -v error -f lavfi -i testsrc2=s=640x360:d=3 -f lavfi -i sine=d=3 -c:a aac (Join-Path $Videos "日本語 動画 [1]'&%.MP4")
if ($LASTEXITCODE) { throw 'ffmpeg failed' }
ffmpeg -v error -f lavfi -i testsrc2=s=1920x1080:d=120 -preset ultrafast (Join-Path $Videos 'long.mp4')
if ($LASTEXITCODE) { throw 'ffmpeg failed' }
Set-Content (Join-Path $Videos 'broken.mp4') x

$before = Get-ChildItem $Videos -File | Get-FileHash
$output = Join-Path $Videos 'compressed'
$first = (Get-ChildItem $Videos -Filter '*日本語*').FullName
$long = Join-Path $Videos 'long.mp4'
$broken = Join-Path $Videos 'broken.mp4'
$command = Join-Path $App 'start.cmd'
function Launch {
    $old = @(Get-Process powershell -ErrorAction SilentlyContinue | ForEach-Object Id)
    Start-Process $command -WindowStyle Hidden
    $window = Main-Window
    $script:process = Get-Process -Id $window.Current.ProcessId
    $window
}

$window = Launch
Save-Screen 'start'
Check (-not (Enabled $window '一括圧縮を開始')) '選択前は開始できない'
$null = Pick $window @($first, $broken)
Save-Screen 'selected'
Click (Find $window 'Name' '一括圧縮を開始')
$dialog = Dialog '成功 1 件、エラー 1 件'
Save-Screen 'finished'
Click (Find $dialog 'ClassName' 'Button')
Check (Test-Path -LiteralPath (Join-Path $output (Split-Path $first -Leaf))) '日本語と空白を含む名前で出力した'
Check (-not (Test-Path -LiteralPath (Join-Path $output 'broken.mp4'))) '壊れた動画は出力しない'

$null = Pick $window @($long, $first)
Click (Find $window 'Name' '一括圧縮を開始')
$part = Join-Path $output 'long.part.mp4'
$null = Wait-For 'encoding' { (Test-Path $part) -and (Get-Item $part).Length -gt 0 }
Save-Screen 'running'
Check (-not (Enabled $window 'MP4を複数選択')) '変換中は選択できない'
Check (-not (Enabled $window '一括圧縮を開始')) '変換中は開始できない'
Click (Find $window 'Name' 'キャンセル')
$dialog = Dialog 'キャンセルしました'
Save-Screen 'cancelled'
Click (Find $dialog 'ClassName' 'Button')
Check (-not (Test-Path $part)) 'キャンセルで一時ファイルを消した'
Check (-not (Test-Path (Join-Path $output 'long.mp4'))) 'キャンセルした動画は出力しない'
Check (-not (Get-Process ffmpeg -ErrorAction SilentlyContinue)) 'ffmpeg が残っていない'

Start-Sleep 1
Click (Find $window 'Name' '一括圧縮を開始')
$null = Wait-For 'encoding' { (Test-Path $part) -and (Get-Item $part).Length -gt 0 }
$window.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
$dialog = Dialog '中止して終了しますか'
Save-Screen 'closing'
Click (Find $dialog 'AutomationId' '6')
Closed $process
Check (-not (Test-Path $part)) '閉じるときに一時ファイルを消した'
Check (-not (Get-Process ffmpeg, main, lig -ErrorAction SilentlyContinue)) '終了後にプロセスが残っていない'

$after = Get-ChildItem $Videos -File | Get-FileHash
Check (-not (Compare-Object $before $after -Property Path, Hash)) '元動画は変わっていない'
