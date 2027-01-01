# app ライブラリを、Windows の実際の画面を操作して確かめる。先に stdlib\app\build.ps1 で DLL を作っておく。
# Work には、まだないフォルダを渡す。ドライブをまたぐ移動も確かめるので、TEMP とは別のドライブに置く。
# Library に配布用の app フォルダを渡すと、それを確かめる。
param([ValidateSet('direct', 'compiled')][string]$Mode, [string]$Work, [string]$Shots, [string]$Library)
. (Join-Path $PSScriptRoot 'ui.ps1')
$null = New-Item -ItemType Directory $Work
$errors = Join-Path $Work 'errors.txt'
# 途中で失敗したら、プログラムが出した Error も見せる。
trap { if (Test-Path $errors) { Get-Content $errors -Encoding UTF8 | Write-Host }; break }
function Prepare([string]$program, [string]$name) {
    $source = Join-Path $Work "source-$program"
    $null = New-Item -ItemType Directory $source
    Copy-Item (Join-Path $PSScriptRoot "$program.lig") (Join-Path $source 'main.lig')
    $folder = Join-Path $Work $name
    Install-App $source $folder $Mode
    $folder
}

# ダイアログ、表、ほかのプログラム、ファイル。
$tools = Prepare 'app-tools' 'tools'
$media = Join-Path $Work '動画 #1'
$null = New-Item -ItemType Directory $media, (Join-Path $media '旅行')
$video = "日本語 100% [1]'&.MP4"
ffmpeg -v error -f lavfi -i testsrc2=s=640x360:d=8 -f lavfi -i sine=d=8 -pix_fmt yuv420p -c:a aac (Join-Path $media $video)
if ($LASTEXITCODE) { throw 'ffmpeg failed' }
foreach ($name in 'b10.mp4', 'b2.mp4') { Copy-Item -LiteralPath (Join-Path $media $video) (Join-Path $media $name) }
Copy-Item (Join-Path $PSScriptRoot 'echo.lig') $tools
Set-Content (Join-Path $tools 'beside.exe') x
$far = Join-Path ([IO.Path]::GetTempPath()) "lig-app-far-$PID"
if ([IO.Path]::GetPathRoot($far) -eq [IO.Path]::GetPathRoot($tools)) { throw 'Work and TEMP must be on different drives.' }
$null = New-Item -ItemType Directory $far
Set-Content (Join-Path $tools 'locked.txt') x
Set-Content (Join-Path $tools 'readonly.txt') x
Set-ItemProperty (Join-Path $tools 'readonly.txt') IsReadOnly $true
# 読めるが、消せないようにする。
$locked = [IO.File]::Open((Join-Path $tools 'locked.txt'), 'Open', 'Read', 'Read')
$process = Start-App $tools $Mode $errors @($tools, $far)
$window = Open-Window 'Tools'
$locked.Dispose()
Remove-Item $far -Recurse -Force
$written = Get-Content (Join-Path $tools 'tools.txt') -Encoding UTF8
Write-Host ($written -join ', ')
Check ($written.Count -eq 26 -and -not ($written -match '^NG')) 'ファイルを扱い、ウィンドウを出さずにプログラムを動かした'
Press 'folder'
Choose-Path $media '1152'
$null = Wait-For 'list' { Items }
Check ((Items) -eq "/旅行|b2.mp4|b10.mp4|$video") 'フォルダの中身を番号順に並べた'
Press $video
Check-Video 5 '記号を含む名前の動画を再生し、途中へ移動した'
Press 'files'
$first, $second = (Join-Path $media 'b2.mp4'), (Join-Path $media $video)
Choose-Path "`"$first`" `"$second`"" '1148'
$null = Wait-For 'files' { (Items) -like '*\b2.mp4*' }
Check ((@((Items) -split '\|') | Sort-Object) -join '|' -eq ((@($first, $second) | Sort-Object) -join '|')) '複数のファイルを選んだ'
Check ((Cells) -eq '<b>1</b>|待機中|2|') '表を出した'
Check ((Js "$(Unit 'choice').value") -eq '中 100%') '選択欄に最初の値を出した'
Choose '大'
$null = Wait-For 'choice' { (Cells) -eq '<b>1</b>|待機中|2|大' }
Check ((Js "$(Unit 'bar').firstChild.style.width") -eq '25%' -and (Js "$(Unit 'choice').disabled")) '選んだ値を受け取り、表と棒を変えた'
Save-Screen 'tools'
Press 'start'
$null = Wait-For 'program' { (Js "$(Unit 'label').innerText") -eq '動いている' }
Check ([bool](Get-Process ping -ErrorAction SilentlyContinue)) 'プログラムを動かしながら、ウィンドウを使えた'
Press 'stop'
$null = Wait-For 'program to stop' { (Js "$(Unit 'label').innerText") -eq '止まった' }
Check (-not (Get-Process ping -ErrorAction SilentlyContinue)) '中から起動されたものも含めて止めた'
Press 'start'
$null = Wait-For 'program' { (Js "$(Unit 'label').innerText") -eq '動いている' }
Close-Window $window
Click (Find (Dialog '閉じますか') 'AutomationId' '7')
Start-Sleep 1
Check (-not $process.HasExited -and (Js "$(Unit 'label').innerText") -eq '動いている') '閉じるのをやめた'
Close-Window $window
Click (Find (Dialog '閉じますか') 'AutomationId' '6')
$null = Closed $process
Start-Sleep 1
Check ($process.ExitCode -eq 0 -and -not (Get-Process ping -ErrorAction SilentlyContinue)) 'LIG が終わると、動いていたプログラムも止まった'

# 部品の細かい動きと、2つめのウィンドウ、途中の Error。
$parts = Prepare 'app-parts' 'parts'
$process = Start-App $parts $Mode $errors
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
Type-Text $long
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
[DllImport(@"$parts\app\files.dll")] public static extern IntPtr listfolder(byte[] text);
[DllImport(@"$parts\app\window.dll")] public static extern IntPtr openwindow(byte[] text);
[DllImport(@"$parts\app\window.dll")] public static extern IntPtr notify(byte[] text);
[DllImport(@"$parts\app\window.dll")] public static extern IntPtr closewindow(byte[] text);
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
