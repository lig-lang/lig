# 動画管理ソフトを、Windows の実際の画面を操作して確かめる。
# Work には、まだないフォルダを渡す。
param([ValidateSet('direct', 'compiled')][string]$Mode, [string]$Work, [string]$Shots)
. (Join-Path $PSScriptRoot 'ui.ps1')
$title = 'Video Explorer'

$App = Join-Path $Work 'アプリ'
$Videos = Join-Path $Work '動画 #1'
$trip = Join-Path $Videos '旅行'
$memo = 'フォルダーのメモ.txt'
$null = New-Item -ItemType Directory $App, $Videos, $trip
Copy-Item (Join-Path $PSScriptRoot '..\..\examples\video-explorer\*') $App -Recurse
if ($Mode -eq 'compiled') {
    # GCC のアセンブラは、システムの文字コードにない名前のフォルダを開けない。
    $build = Join-Path $Work 'build'
    Copy-Item (Join-Path $PSScriptRoot '..\..\examples\video-explorer') $build -Recurse
    lig (Join-Path $build 'main.lig') --compile
    if ($LASTEXITCODE) { throw 'compile failed' }
    Move-Item (Join-Path $build 'main.exe') $App
    Remove-Item (Join-Path $App 'main.lig'), (Join-Path $App 'window\window.lig')
}
$video = "日本語 100% [1]'&.MP4"
ffmpeg -v error -f lavfi -i testsrc2=s=1280x720:d=8 -f lavfi -i sine=d=8 -pix_fmt yuv420p -c:a aac (Join-Path $Videos $video)
if ($LASTEXITCODE) { throw 'ffmpeg failed' }
Copy-Item -LiteralPath (Join-Path $Videos $video) (Join-Path $Videos 'b10.mp4')
Copy-Item -LiteralPath (Join-Path $Videos $video) (Join-Path $Videos 'b2.mp4')
Set-Content (Join-Path $Videos 'note.txt') x
$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path $trip $memo), "前からのメモ", $utf8)

# ページの中は、Chromium の開発者向けの口から見る。
$env:LIG_WINDOW_DEBUG_PORT = '9333'
Start-Process (Join-Path $App 'start.cmd') -WindowStyle Hidden
$window = Wait-For 'main window' {
    $condition = New-Object System.Windows.Automation.PropertyCondition($ui::NameProperty, $title)
    $ui::RootElement.FindFirst('Children', $condition)
} 60
$process = Get-Process -Id $window.Current.ProcessId
$problem = ''
try {
    $page = Wait-For 'page' {
        try {
            $pages = (New-Object System.Net.WebClient).DownloadString('http://127.0.0.1:9333/json') | ConvertFrom-Json
            $script:problem = $pages | ConvertTo-Json
            $pages | Where-Object { $_.url -like '*page.html' }
        } catch { $script:problem = "$_" }
    }
} catch {
    Write-Host $problem
    Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe'" | Select-Object -First 1 | ForEach-Object { Write-Host $_.CommandLine }
    throw
}
$socket = New-Object System.Net.WebSockets.ClientWebSocket
$never = [Threading.CancellationToken]::None
$socket.ConnectAsync([uri]$page.webSocketDebuggerUrl, $never).Wait()
function Js([string]$code) {
    $request = @{ id = 1; method = 'Runtime.evaluate'; params = @{ expression = $code; returnByValue = $true; userGesture = $true } } | ConvertTo-Json -Depth 5
    $socket.SendAsync([ArraySegment[byte]]$utf8.GetBytes($request), 'Text', $true, $never).Wait()
    $all = New-Object IO.MemoryStream
    do {
        $buffer = New-Object byte[] 65536
        $got = $socket.ReceiveAsync([ArraySegment[byte]]$buffer, $never).Result
        $all.Write($buffer, 0, $got.Count)
    } until ($got.EndOfMessage)
    $answer = $utf8.GetString($all.ToArray()) | ConvertFrom-Json
    if ($answer.result.exceptionDetails) { throw ($answer.result.exceptionDetails | ConvertTo-Json -Depth 5) }
    $answer.result.result.value
}
function Press([string]$text) { Js "void [...document.querySelectorAll('button')].find(e => e.textContent === $(ConvertTo-Json $text)).click()" }
function Memo { Js "document.querySelector('textarea').value" }
function Write-Memo([string]$text) { Js "void (() => { const e = document.querySelector('textarea'); e.value = $(ConvertTo-Json $text); e.dispatchEvent(new Event('input')); })()" }
function Items { Js "[...document.querySelectorAll('.list button')].map(e => e.textContent).join('|')" }

Save-Screen 'start'
Press 'フォルダを読み込む'
Choose-Path $Videos '1152'
$null = Wait-For 'list' { Items }
Check ((Items) -eq "📁 旅行|b2.mp4|b10.mp4|$video") 'フォルダと動画だけを番号順に並べた'
Press $video
$null = Wait-For 'playing' { Js "(() => { const v = document.querySelector('video'); return v.videoWidth === 1280 && v.currentTime > 0.2; })()" }
Js "void (document.querySelector('video').currentTime = 5)"
$null = Wait-For 'seek' { Js "(() => { const v = document.querySelector('video'); return !v.seeking && v.readyState >= 2 && v.currentTime >= 5; })()" }
Check $true '記号を含む名前の動画を再生し、途中へ移動した'
Write-Memo "面白い`n2行目 100%"
Save-Screen 'playing'
Press 'メモを保存'
$null = Wait-For 'memo file' { Test-Path -LiteralPath (Join-Path $Videos $memo) }
Start-Sleep -Milliseconds 300
Check ([IO.File]::ReadAllText((Join-Path $Videos $memo)) -eq "面白い`n2行目 100%") 'メモを保存した'
Press '📁 旅行'
$null = Wait-For 'sub folder' { (Memo) -eq '前からのメモ' }
Check ((Items) -eq '') 'フォルダに入り、そこのメモを出した'
Press '上の階層に戻る'
$null = Wait-For 'parent folder' { (Memo) -like '面白い*' }
Write-Memo '閉じる前のメモ'
$null = [Native.User]::PostMessage([IntPtr]$window.Current.NativeWindowHandle, 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
$dialog = Dialog 'メモが保存されていません'
Save-Screen 'closing'
Click (Find $dialog 'AutomationId' '6')
$null = Closed $process
Check ([IO.File]::ReadAllText((Join-Path $Videos $memo)) -eq '閉じる前のメモ') '閉じる前にメモを保存した'
Start-Sleep 1
Check (-not (Get-Process main, lig -ErrorAction SilentlyContinue)) '終了後にプロセスが残っていない'

# 毎フレーム呼ぶ関数と、順番待ちの関数。LIG が app.remove で自分を閉じるところまで見る。
$frames = Join-Path $Work 'frames'
$null = New-Item -ItemType Directory $frames
Copy-Item (Join-Path $PSScriptRoot 'window-frames.lig') (Join-Path $frames 'main.lig')
Copy-Item (Join-Path $PSScriptRoot '..\..\examples\video-explorer\window') $frames -Recurse
if ($Mode -eq 'compiled') {
    lig (Join-Path $frames 'main.lig') --compile
    if ($LASTEXITCODE) { throw 'compile failed' }
}
Copy-Item (Join-Path $App 'window\webview2') (Join-Path $frames 'window') -Recurse
$env:LIG_WINDOW_DEBUG_PORT = ''
$command = if ($Mode -eq 'compiled') { @{ FilePath = Join-Path $frames 'main.exe' } } else { @{ FilePath = 'lig'; ArgumentList = 'main.lig' } }
$process = Start-Process @command -PassThru -WindowStyle Hidden -WorkingDirectory $frames
Start-Sleep 4
Save-Screen 'frames'
$null = Closed $process
$result = Get-Content (Join-Path $frames 'result.txt')
Write-Host $result
$order, $count, $time = $result.Split(' ')
Check ($order -eq '3b21') '順番待ちの関数を、加えた順に1つずつ呼んだ'
Check ([double]$time -ge 1.9 -and [double]$time -le 2.3) '決めた速さで動いた'
Check ([int]$count / [double]$time -ge 20) '1秒に20回以上呼んだ'

# LIG が途中で止まったら、画面にも知らせて閉じる。
[IO.File]::WriteAllText((Join-Path $frames 'main.lig'), @'
import "window/window.lig"
app = & Window("Broken")
function stop()
    print([1][5])
app.later(stop)
app.open()
'@, $utf8)
$process = Start-Process lig -ArgumentList 'main.lig' -PassThru -WindowStyle Hidden -WorkingDirectory $frames
$dialog = Dialog '途中で終了しました'
Save-Screen 'broken'
Click (Find $dialog 'ClassName' 'Button')
Check (Closed $process) 'LIG が途中で止まったことを知らせた'
