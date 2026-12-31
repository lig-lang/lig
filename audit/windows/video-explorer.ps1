# window ライブラリと動画管理ソフトを、Windows の実際の画面を操作して確かめる。先に stdlib\window\build.ps1 で DLL を作っておく。
# Work には、まだないフォルダを渡す。
param([ValidateSet('direct', 'compiled')][string]$Mode, [string]$Work, [string]$Shots)
. (Join-Path $PSScriptRoot 'ui.ps1')
$title = 'Video Explorer'

$App = Join-Path $Work 'アプリ #1'
$Videos = Join-Path $Work '動画 #1'
$trip = Join-Path $Videos '旅行'
$memo = 'フォルダーのメモ.txt'
$null = New-Item -ItemType Directory $App, $Videos, $trip
Copy-Item (Join-Path $PSScriptRoot '..\..\examples\video-explorer\*') $App
Copy-Item (Join-Path $PSScriptRoot '..\..\stdlib\window') $App -Recurse
if ($Mode -eq 'compiled') {
    # GCC のアセンブラは、システムの文字コードにない名前のフォルダを開けない。
    $build = Join-Path $Work 'build'
    Copy-Item $App $build -Recurse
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
$never = [Threading.CancellationToken]::None
function Open-Window([string]$title) {
    $window = Wait-For "window: $title" {
        $condition = New-Object System.Windows.Automation.AndCondition(
            (New-Object System.Windows.Automation.PropertyCondition($ui::NameProperty, $title)),
            (New-Object System.Windows.Automation.PropertyCondition($ui::ClassNameProperty, 'LigWindow')))
        $ui::RootElement.FindFirst('Children', $condition)
    } 60
    $script:problem = ''
    try {
        $page = Wait-For 'page' {
            try {
                $script:problem = (New-Object System.Net.WebClient).DownloadString('http://127.0.0.1:9333/json')
                $script:problem | ConvertFrom-Json | ForEach-Object { $_ } | Where-Object { $_.url -like '*page.html' }
            } catch { $script:problem = "$_" }
        }
    } catch {
        Write-Host $script:problem
        Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe'" | ForEach-Object { Write-Host $_.CommandLine }
        throw
    }
    $script:socket = New-Object System.Net.WebSockets.ClientWebSocket
    $script:socket.ConnectAsync([uri]$page.webSocketDebuggerUrl, $never).Wait()
    # ウィンドウは、部品がそろう前から透明で出ている。
    $null = Wait-For 'units' { Js "document.querySelector('.unit') !== null" }
    $window
}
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

Start-Process (Join-Path $App 'start.cmd') -WindowStyle Hidden
$window = Open-Window $title
$process = Get-Process -Id $window.Current.ProcessId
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
$file = Get-Item -LiteralPath (Join-Path $Videos $memo)
$file.IsReadOnly = $true
Press '📁 旅行'
Click (Find (Dialog 'メモが保存されていません') 'AutomationId' '6')
Click (Find (Dialog 'メモを保存できません') 'ClassName' 'Button')
$null = Wait-For 'dialogs to close' { (Find $window 'ClassName' '#32770') -eq $null }
Start-Sleep 1
Check ((Memo) -eq '閉じる前のメモ' -and (Items) -like '📁 旅行|*') '保存できないときは、フォルダを移らずメモを残した'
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

# 部品の細かい動きと、2つめのウィンドウ、途中の Error。
$parts = Join-Path $Work 'parts'
$null = New-Item -ItemType Directory $parts
Copy-Item (Join-Path $PSScriptRoot 'window-parts.lig') (Join-Path $parts 'main.lig')
Copy-Item (Join-Path $PSScriptRoot '..\..\stdlib\window') $parts -Recurse
if ($Mode -eq 'compiled') {
    lig (Join-Path $parts 'main.lig') --compile
    if ($LASTEXITCODE) { throw 'compile failed' }
}
$command = if ($Mode -eq 'compiled') { @{ FilePath = Join-Path $parts 'main.exe' } } else { @{ FilePath = 'lig'; ArgumentList = 'main.lig' } }
$errors = Join-Path $Work 'errors.txt'
$process = Start-Process @command -PassThru -WindowStyle Hidden -WorkingDirectory $parts -RedirectStandardError $errors
$null = $process.Handle   # 終了コードを後で読む。
Click (Find (Dialog '始めます') 'ClassName' 'Button')
$window = Open-Window 'Parts'
$place = $window.Current.BoundingRectangle
$screen = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
Check ($place.Left -ge $screen.Left -and $place.Right -le $screen.Right -and $place.Width -gt 600) '大きすぎるウィンドウを、画面に収めた'
Save-Screen 'parts'
$heading = "document.querySelector('.label').innerText"
Check ((Js $heading) -eq "<b>100%`t\</b>`n2行目") '記号や改行を、そのまま表示した'
Check (Js "[...document.querySelectorAll('button')].find(e => e.textContent === 'hidden').hidden") 'visible が false の部品を隠した'
$long = "あ%09`t`"\`n" * 3000
Write-Memo $long
Press 'OK'
$dialog = Dialog '続けますか'
Check ((Js $heading) -eq '途中') 'action の途中で画面を変えた'
Click (Find $dialog 'AutomationId' '7')
$null = Wait-For 'answer' { (Js $heading) -eq 'false' }
Check ((Js "document.querySelectorAll('.label').length") -eq 1) 'remove した部品が消えた'
Check ((Js "[...document.querySelectorAll('button')].find(e => e.textContent === 'OK').style.left") -eq '50%') 'move で動いた'
Press 'OK'
$window = Open-Window 'Parts 2'
Check ([IO.File]::ReadAllText((Join-Path $parts 'result.txt')) -eq "$long|after") '長い入力を受け取り、閉じた後に次のウィンドウを開いた'
Press 'bad'
$null = Closed $process
Check ($process.ExitCode -eq 1 -and (Get-Content $errors -Raw) -match 'line \d+') 'action の中の Error で、理由を出して終わった'
$null = Wait-For 'WebView2 to end' { -not (Get-CimInstance Win32_Process -Filter "Name = 'msedgewebview2.exe'" | Where-Object { $_.CommandLine -match 'LIG\\WebView2' }) }
Check $true 'WebView2 のプロセスが残っていない'

# DLL を、LIG 以外からも呼んで、失敗したときの返事を見る。
Add-Type -Namespace Lig -Name Dll -MemberDefinition @"
[DllImport(@"$parts\window\window.dll")] public static extern IntPtr listfolder(byte[] text);
[DllImport(@"$parts\window\window.dll")] public static extern IntPtr openwindow(byte[] text);
[DllImport(@"$parts\window\window.dll")] public static extern IntPtr notify(byte[] text);
[DllImport(@"$parts\window\window.dll")] public static extern IntPtr closewindow(byte[] text);
[DllImport("user32.dll")] public static extern IntPtr CreateMenu();
[DllImport("user32.dll")] public static extern bool DestroyMenu(IntPtr menu);
"@
function List-Folder([string]$path) {
    $answer = [Lig.Dll]::listfolder($utf8.GetBytes($path + "`0"))
    $size = 0
    while ([Runtime.InteropServices.Marshal]::ReadByte($answer, $size)) { ++$size }
    $bytes = New-Object byte[] $size
    [Runtime.InteropServices.Marshal]::Copy($answer, $bytes, 0, $size)
    $utf8.GetString($bytes)
}
$none = List-Folder (Join-Path $Work 'none')
Write-Host $none
Check ($none -like "fail`t*0x80070003*") 'ないフォルダを、失敗として返した'
$deep = "\\?\$Work\" + ('長い名前' * 25) + '\' + ('長い名前' * 25)
$null = [IO.Directory]::CreateDirectory($deep + '\中')
Check ((List-Folder $deep.Substring(4)) -eq "ok`t1`t中") '長いパスのフォルダを開いた'

# このプロセスで作れる数まで使い切り、画面のスレッドがウィンドウを作れないようにする。
$empty = [byte[]]@(0)
$menus = New-Object System.Collections.Generic.List[IntPtr]
while (($menu = [Lig.Dll]::CreateMenu()) -ne [IntPtr]::Zero) { $menus.Add($menu) }
$opened = [Lig.Dll]::openwindow($utf8.GetBytes("x`t640`t400`t100`t100`n`0"))
$told = [Lig.Dll]::notify($empty)
foreach ($menu in $menus) { $null = [Lig.Dll]::DestroyMenu($menu) }
Check ($opened -eq [IntPtr]::Zero -and $told -eq [IntPtr]::Zero) '画面のスレッドを使えないとき、待ち続けずに失敗を返した'
Check ([Lig.Dll]::closewindow($empty) -ne [IntPtr]::Zero) '使えるようになった後は、また動いた'
