# Windows の画面を操作する、確認用の共通部分。呼ぶ側で $Shots を決める。
$ErrorActionPreference = 'Stop'
# 確かめる app フォルダ。
if (-not $Library) { $Library = Join-Path $PSScriptRoot '..\..\stdlib\app' }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
$ui = [System.Windows.Automation.AutomationElement]
$null = New-Item -ItemType Directory -Force $Shots

function Wait-For([string]$what, [scriptblock]$check, [int]$seconds = 30) {
    $until = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $until) {
        $found = & $check
        if ($found) { return $found }
        Start-Sleep -Milliseconds 100
    }
    Save-Screen 'timeout'
    throw "timeout: $what"
}
function Save-Screen([string]$name) {
    $area = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $image = New-Object System.Drawing.Bitmap($area.Width, $area.Height)
    $graphics = [System.Drawing.Graphics]::FromImage($image)
    $graphics.CopyFromScreen($area.Location, [System.Drawing.Point]::Empty, $area.Size)
    $image.Save((Join-Path $Shots "$name.png"))
}
function Find($parent, [string]$property, $value) {
    $condition = New-Object System.Windows.Automation.PropertyCondition($ui::"${property}Property", $value)
    $parent.FindFirst('Descendants', $condition)
}
function Texts($parent) {
    $parent.FindAll('Descendants', [System.Windows.Automation.Condition]::TrueCondition) | ForEach-Object { $_.Current.Name }
}
# Invoke はダイアログが閉じるまで戻らないことがあるので、ボタンへ直接メッセージを送る。
Add-Type -Namespace Native -Name User -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, string l);'
function Click($element) {
    $null = [Native.User]::PostMessage([IntPtr]$element.Current.NativeWindowHandle, 0xF5, [IntPtr]::Zero, [IntPtr]::Zero)
}
function Dialog([string]$text) {
    Wait-For "dialog: $text" {
        $condition = New-Object System.Windows.Automation.PropertyCondition($ui::ClassNameProperty, '#32770')
        $ui::RootElement.FindAll('Descendants', $condition) | Where-Object { (Texts $_) -match $text } | Select-Object -First 1
    } 90
}
function Check([bool]$ok, [string]$what) {
    if (-not $ok) { Save-Screen 'failed'; throw "failed: $what" }
    Write-Host "ok: $what"
}
# ファイルやフォルダを選ぶ画面に $text を入れて決定する。欄の番号は、ファイルが 1148、フォルダが 1152。
function Choose-Path([string]$text, [string]$field) {
    $dialog = Wait-For 'file dialog' {
        $condition = New-Object System.Windows.Automation.PropertyCondition($ui::ClassNameProperty, '#32770')
        $ui::RootElement.FindAll('Descendants', $condition) | Where-Object { Find $_ 'AutomationId' $field } | Select-Object -First 1
    }
    Start-Sleep 1
    $name = Find $dialog 'AutomationId' $field
    $edit = if ($name.Current.ClassName -eq 'Edit') { $name } else { Find $name 'ClassName' 'Edit' }
    # 0x0C は WM_SETTEXT。
    $null = [Native.User]::SendMessage([IntPtr]$edit.Current.NativeWindowHandle, 0x0C, [IntPtr]::Zero, $text)
    Save-Screen 'pick'
    # 一覧のファイルにも同じ番号が付くので、ボタンに絞る。
    $buttons = New-Object System.Windows.Automation.PropertyCondition($ui::ClassNameProperty, 'Button')
    Click ($dialog.FindAll('Descendants', $buttons) | Where-Object { $_.Current.AutomationId -eq '1' } | Select-Object -First 1)
}
function Closed($process) { Wait-For 'app to close' { $process.HasExited } }
function Close-Window($window) {
    $null = [Native.User]::PostMessage([IntPtr]$window.Current.NativeWindowHandle, 0x10, [IntPtr]::Zero, [IntPtr]::Zero)
}

$utf8 = New-Object System.Text.UTF8Encoding($false)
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
# 部品の種類と、その中の何番目か。
function Unit([string]$kind, [int]$at = 0) { "document.querySelectorAll('.$kind')[$at]" }
function Type-Text([string]$text) { Js "void (() => { const e = $(Unit 'textbox'); e.value = $(ConvertTo-Json $text); e.dispatchEvent(new Event('input')); })()" }
function Choose([string]$text, [int]$at = 0) { Js "void (() => { const e = $(Unit 'choice' $at); e.value = $(ConvertTo-Json $text); e.dispatchEvent(new Event('change')); })()" }
function Items { Js "[...document.querySelectorAll('.list button')].map(e => e.textContent).join('|')" }
function Cells { Js "[...document.querySelectorAll('.table td')].map(e => e.textContent).join('|')" }
function Enabled([string]$text) { Js "![...document.querySelectorAll('button')].find(e => e.textContent === $(ConvertTo-Json $text)).disabled" }
# $Seek 秒の所まで動画を再生できるか。
function Check-Video([int]$seek, [string]$what) {
    $null = Wait-For 'playing' { Js "(() => { const v = document.querySelector('video'); return v.videoWidth > 0 && v.currentTime > 0.2; })()" }
    Js "void (document.querySelector('video').currentTime = $seek)"
    $null = Wait-For 'seek' { Js "(() => { const v = document.querySelector('video'); return !v.seeking && v.readyState >= 2 && v.currentTime >= $seek; })()" }
    Check $true $what
}
# $From のアプリを、app ライブラリと一緒に $To に置く。コンパイルするときは、main.exe だけで動く形にする。
function Install-App([string]$from, [string]$to, [string]$mode) {
    $null = New-Item -ItemType Directory $to
    Copy-Item (Join-Path $from '*') $to
    Copy-Item $Library (Join-Path $to 'app') -Recurse
    if ($mode -ne 'compiled') { return }
    # GCC のアセンブラは、システムの文字コードにない名前のフォルダを開けない。
    $build = "$Work\build-" + [guid]::NewGuid().ToString('N')
    Copy-Item $to $build -Recurse
    lig (Join-Path $build 'main.lig') --compile
    if ($LASTEXITCODE) { throw 'compile failed' }
    Move-Item (Join-Path $build 'main.exe') $to
    Remove-Item (Join-Path $to 'main.lig'), (Join-Path $to 'app\*.lig')
}
# Error の文を $errors に残して始める。
function Start-App([string]$folder, [string]$mode, [string]$errors, [string[]]$arguments = @()) {
    $command = @{ FilePath = 'lig'; ArgumentList = @('main.lig') + $arguments }
    if ($mode -eq 'compiled') {
        $command = @{ FilePath = Join-Path $folder 'main.exe' }
        if ($arguments) { $command.ArgumentList = $arguments }
    }
    $process = Start-Process @command -PassThru -WindowStyle Hidden -WorkingDirectory $folder -RedirectStandardError $errors
    $null = $process.Handle   # 終了コードを後で読む。
    $process
}
