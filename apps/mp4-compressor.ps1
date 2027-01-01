# アプリを、Windows の実際の画面を操作して確かめる。Work には、まだないフォルダを渡す。
param([ValidateSet('direct', 'compiled')][string]$Mode, [string]$Work, [string]$Shots)
. (Join-Path $PSScriptRoot '..\audit\windows\ui.ps1')
$null = New-Item -ItemType Directory $Work
$App = Join-Path $Work 'アプリ #1'
Install-App (Join-Path $PSScriptRoot 'mp4-compressor') $App $Mode
$title = 'MP4一括圧縮ツール'
$Videos = Join-Path $Work 'my videos'
$null = New-Item -ItemType Directory $Videos
ffmpeg -v error -f lavfi -i testsrc2=s=640x360:d=3 -f lavfi -i sine=d=3 -c:a aac (Join-Path $Videos "日本語 動画 [1]'&%.MP4")
if ($LASTEXITCODE) { throw 'ffmpeg failed' }
ffmpeg -v error -f lavfi -i testsrc2=s=1920x1080:d=120 -preset ultrafast (Join-Path $Videos 'long.mp4')
if ($LASTEXITCODE) { throw 'ffmpeg failed' }
Set-Content (Join-Path $Videos 'broken.mp4') x
$before = Get-ChildItem $Videos -File | Get-FileHash
$output = Join-Path $Videos 'compressed'
$first = (Get-ChildItem $Videos -Filter '*日本語*').FullName
$name = Split-Path $first -Leaf
$long = Join-Path $Videos 'long.mp4'
$broken = Join-Path $Videos 'broken.mp4'
$part = Join-Path $output 'long.part.mp4'
function Status { Js "$(Unit 'label' 3).innerText" }
function Progress { [double](Js "parseFloat($(Unit 'bar').firstChild.style.width)") }
function Pick([string[]]$paths) {
    Press 'MP4を複数選択'
    Choose-Path (($paths | ForEach-Object { "`"$_`"" }) -join ' ') '1148'
    $null = Wait-For 'selection' { (Status) -eq "$($paths.Count) 本を選択しました" }
}
function Done([string]$text) {
    $dialog = Dialog $text
    Click (Find $dialog 'ClassName' 'Button')
    $null = Wait-For 'dialog to close' { -not (Find $window 'ClassName' '#32770') }
}
function Encoding { $null = Wait-For 'encoding' { (Test-Path $part) -and (Get-Item $part).Length -gt 0 -and (Progress) -gt 0 } }

Start-Process (Join-Path $App 'start.cmd') -WindowStyle Hidden
$window = Open-Window $title
$process = Get-Process -Id $window.Current.ProcessId
Check (-not (Enabled '一括圧縮を開始') -and -not (Enabled '出力フォルダを開く')) '選択前は開始できない'
Check ((Js "$(Unit 'choice' 0).value") -eq '28' -and (Js "$(Unit 'choice' 1).value") -eq 'medium') '最初の設定は 28 と medium'
Pick @($first, $broken)
Choose '18' 0
Choose 'veryfast' 1
Press '一括圧縮を開始'
Done '成功 1 件、エラー 1 件'
Save-Screen 'finished'
Write-Host (Cells)
Check ((Cells) -match '完了  [\d.]+ KB' -and (Cells) -match '1 KB\|エラー  \S' -and (Progress) -eq 100) '1本が失敗しても、残りを圧縮した'
Check (-not (Test-Path (Join-Path $output 'broken*'))) '失敗した動画の出力を残さない'
$made = ffprobe -v error -show_entries 'stream=codec_name,pix_fmt,width' -of 'csv=p=0' (Join-Path $output $name)
Write-Host ($made -join ' / ')
Check (($made -join '/') -eq 'h264,640,yuv420p/aac') '日本語と記号を含む名前で、H.264 と AAC にした'
Check ([Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes((Join-Path $output $name))) -match 'crf=18\.0') '選んだ品質で圧縮した'

Pick @($long, $first)
Press '一括圧縮を開始'
Encoding
Save-Screen 'running'
Check (-not (Enabled 'MP4を複数選択') -and -not (Enabled '一括圧縮を開始') -and (Js "$(Unit 'choice').disabled")) '変換中は、選択も開始もできない'
Press 'キャンセル'
Done 'キャンセルしました'
Check ((Cells) -match 'キャンセル.*キャンセル') '残りの動画もキャンセルにした'
Check (-not (Test-Path $part) -and -not (Test-Path (Join-Path $output 'long.mp4'))) 'キャンセルした動画の出力を残さない'
Check (-not (Get-Process ffmpeg -ErrorAction SilentlyContinue)) 'ffmpeg が残っていない'

Press '一括圧縮を開始'
Encoding
Close-Window $window
Click (Find (Dialog '中止して終了しますか') 'AutomationId' '7')
$now = Progress
$null = Wait-For 'progress' { (Progress) -gt $now }
Check $true '「いいえ」なら、変換を続けた'
Close-Window $window
Click (Find (Dialog '中止して終了しますか') 'AutomationId' '6')
$null = Closed $process
Check (-not (Test-Path $part)) '閉じるときに一時ファイルを消した'
Start-Sleep 1
Check (-not (Get-Process ffmpeg, main, lig -ErrorAction SilentlyContinue)) '終了後にプロセスが残っていない'
$after = Get-ChildItem $Videos -File | Get-FileHash
Check (-not (Compare-Object $before $after -Property Path, Hash)) '元の動画は変わっていない'
