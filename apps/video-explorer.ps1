# アプリを、Windows の実際の画面を操作して確かめる。Work には、まだないフォルダを渡す。
param([ValidateSet('direct', 'compiled')][string]$Mode, [string]$Work, [string]$Shots)
. (Join-Path $PSScriptRoot '..\audit\windows\ui.ps1')
$null = New-Item -ItemType Directory $Work
$App = Join-Path $Work 'アプリ #1'
Install-App (Join-Path $PSScriptRoot 'video-explorer') $App $Mode
$Videos = Join-Path $Work '動画 #1'
$trip = Join-Path $Videos '旅行'
$memo = 'フォルダーのメモ.txt'
$null = New-Item -ItemType Directory $Videos, $trip
$video = "日本語 100% [1]'&.MP4"
ffmpeg -v error -f lavfi -i testsrc2=s=1280x720:d=8 -f lavfi -i sine=d=8 -pix_fmt yuv420p -c:a aac (Join-Path $Videos $video)
if ($LASTEXITCODE) { throw 'ffmpeg failed' }
Copy-Item -LiteralPath (Join-Path $Videos $video) (Join-Path $Videos 'b10.mp4')
Copy-Item -LiteralPath (Join-Path $Videos $video) (Join-Path $Videos 'b2.mp4')
Set-Content (Join-Path $Videos 'note.txt') x
[IO.File]::WriteAllText((Join-Path $trip $memo), '前からのメモ', $utf8)

Start-Process (Join-Path $App 'start.cmd') -WindowStyle Hidden
$window = Open-Window 'Video Explorer'
$process = Get-Process -Id $window.Current.ProcessId
Save-Screen 'start'
Press 'フォルダを読み込む'
Choose-Path $Videos '1152'
$null = Wait-For 'list' { Items }
Check ((Items) -eq "📁 旅行|b2.mp4|b10.mp4|$video") 'フォルダと動画だけを番号順に並べた'
Press $video
Check-Video 5 '記号を含む名前の動画を再生し、途中へ移動した'
Type-Text "面白い`n2行目 100%"
Save-Screen 'playing'
Press 'メモを保存'
$null = Wait-For 'memo file' { Test-Path -LiteralPath (Join-Path $Videos $memo) }
Start-Sleep -Milliseconds 300
Check ([IO.File]::ReadAllText((Join-Path $Videos $memo)) -eq "面白い`n2行目 100%") 'メモを保存した'
Press '📁 旅行'
$null = Wait-For 'sub folder' { (Js 'document.querySelector("textarea").value') -eq '前からのメモ' }
Check ((Items) -eq '') 'フォルダに入り、そこのメモを出した'
Press '上の階層に戻る'
$null = Wait-For 'parent folder' { (Js 'document.querySelector("textarea").value') -like '面白い*' }
Type-Text '閉じる前のメモ'
$file = Get-Item -LiteralPath (Join-Path $Videos $memo)
$file.IsReadOnly = $true
Press '📁 旅行'
Click (Find (Dialog 'メモが保存されていません') 'AutomationId' '6')
Click (Find (Dialog 'メモを保存できません') 'ClassName' 'Button')
$null = Wait-For 'dialogs to close' { (Find $window 'ClassName' '#32770') -eq $null }
Start-Sleep 1
Check ((Js 'document.querySelector("textarea").value') -eq '閉じる前のメモ' -and (Items) -like '📁 旅行|*') '保存できないときは、フォルダを移らずメモを残した'
$null = [Native.User]::PostMessage([IntPtr]$window.Current.NativeWindowHandle, 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
$dialog = Dialog 'メモが保存されていません'
Save-Screen 'closing'
Click (Find $dialog 'AutomationId' '6')
Click (Find (Dialog 'メモを保存できません') 'ClassName' 'Button')
$dialog = Dialog 'メモが保存されていません'
Check (-not $process.HasExited) '保存できないときは、閉じずに聞き直した'
$file.IsReadOnly = $false
Click (Find $dialog 'AutomationId' '6')
$null = Closed $process
Check ([IO.File]::ReadAllText((Join-Path $Videos $memo)) -eq '閉じる前のメモ') '閉じる前にメモを保存した'
Start-Sleep 1
Check (-not (Get-Process main, lig -ErrorAction SilentlyContinue)) '終了後にプロセスが残っていない'

