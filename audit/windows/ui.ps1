# Windows の画面を操作する、確認用の共通部分。呼ぶ側で $title と $Shots を決める。
$ErrorActionPreference = 'Stop'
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
function Main-Window {
    Wait-For 'main window' {
        $condition = New-Object System.Windows.Automation.PropertyCondition($ui::NameProperty, $title)
        $ui::RootElement.FindAll('Children', $condition) | Where-Object { $_.Current.ClassName -like 'WindowsForms*' } | Select-Object -First 1
    }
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
