# LIG のプログラムを起動し、WebView2 のページとつなぐ。ファイルの選択など、LIG にまだない機能も受け持つ。
# DebugPort は、画面の確認でページの中を見るときだけ使う。
param([string]$App = (Split-Path $PSScriptRoot), [int]$DebugPort = 0)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
# 何もしないと、拡大表示の画面で Windows が引き伸ばし、文字がぼやける。
Add-Type -Namespace Lig -Name Screen -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
$null = [Lig.Screen]::SetProcessDPIAware()
[System.Windows.Forms.Application]::EnableVisualStyles()
$utf8 = New-Object System.Text.UTF8Encoding($false)
# StandardInput はこの文字コードで開かれ、BOM 付きだと最初の行に BOM が混ざる。
try { [Console]::InputEncoding = $utf8 } catch { }

$context = New-Object System.Windows.Forms.ApplicationContext
$form = New-Object System.Windows.Forms.Form
$form.Text = 'LIG'
$form.BackColor = [System.Drawing.Color]::FromArgb(32, 32, 32)
$quitting = $false
$pageReady = $false
$replied = $false
$frameWanted = $false
$clock = [System.Diagnostics.Stopwatch]::StartNew()

function ConvertTo-Field([string]$text) {
    $text.Replace('%', '%25').Replace("`t", '%09').Replace("`r", '%0D').Replace("`n", '%0A')
}

function ConvertFrom-Field([string]$text) {
    $text.Replace('%09', "`t").Replace('%0A', "`n").Replace('%0D', "`r").Replace('%25', '%')
}

function Send-Line([string]$line) {
    $bytes = $utf8.GetBytes($line + "`n")
    try {
        $lig.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $lig.StandardInput.BaseStream.Flush()
    } catch [System.IO.IOException] { }   # LIG が終わった直後。終了の処理は Receive-Lig がする。
}

function Send-Reply([string[]]$fields) {
    Send-Line ((@('reply') + $fields | ForEach-Object { ConvertTo-Field $_ }) -join "`t")
    $script:replied = $true
}

# 大きさは、拡大表示をしない画面での画素数で受け取る。
function Set-WindowSize($width, $height, $minWidth, $minHeight) {
    $area = [System.Windows.Forms.Screen]::FromControl($form).WorkingArea
    $graphics = $form.CreateGraphics()
    $scale = $graphics.DpiX / 96
    $graphics.Dispose()
    $frame = $form.Size - $form.ClientSize
    $sizes = foreach ($pair in @($minWidth, $minHeight), @($width, $height)) {
        # 画面より大きいと、端の部品を操作できない。
        New-Object System.Drawing.Size(
            [int][Math]::Min($pair[0] * $scale + $frame.Width, $area.Width),
            [int][Math]::Min($pair[1] * $scale + $frame.Height, $area.Height))
    }
    $form.MinimumSize = $sizes[0]
    $form.Size = $sizes[1]
    $form.Location = New-Object System.Drawing.Point(
        ($area.X + [int](($area.Width - $form.Width) / 2)), ($area.Y + [int](($area.Height - $form.Height) / 2)))
}

function Get-Names($items) {
    # 「動画2」を「動画10」より前に並べる。
    @($items | Sort-Object { [regex]::Replace($_.Name, '\d+', { $args[0].Value.PadLeft(20, '0') }) } | ForEach-Object Name)
}

# .NET Framework の FolderBrowserDialog は古い形式なので、エクスプローラーと同じ形の選択画面を直接呼ぶ。
function Select-Folder([string]$title) {
    if (-not ('Lig.FolderPicker' -as [type])) {
        Add-Type @'
using System;
using System.Runtime.InteropServices;
namespace Lig {
    [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem {
        void BindToHandler(); void GetParent();
        void GetDisplayName(uint form, [MarshalAs(UnmanagedType.LPWStr)] out string name);
    }
    // 使わないものも、並び順を合わせるために書く。
    [ComImport, Guid("42F85136-DB7E-439C-85F1-E4075D135FC8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileDialog {
        [PreserveSig] int Show(IntPtr owner);
        void SetFileTypes(); void SetFileTypeIndex(); void GetFileTypeIndex(); void Advise(); void Unadvise();
        void SetOptions(uint options); void GetOptions(out uint options);
        void SetDefaultFolder(); void SetFolder(); void GetFolder(); void GetCurrentSelection();
        void SetFileName(); void GetFileName();
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
        void SetOkButtonLabel(); void SetFileNameLabel();
        void GetResult(out IShellItem item);
    }
    [ComImport, Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")] class FileOpenDialog { }
    public static class FolderPicker {
        public static string Show(IntPtr owner, string title) {
            var dialog = (IFileDialog)new FileOpenDialog();
            uint options;
            dialog.GetOptions(out options);
            dialog.SetOptions(options | 0x20 | 0x40);   // フォルダを選ぶ。ファイルとして実在する場所に限る。
            dialog.SetTitle(title);
            int result = dialog.Show(owner);
            if (result == unchecked((int)0x800704C7)) return "";   // やめた。
            Marshal.ThrowExceptionForHR(result);
            IShellItem item;
            string path;
            dialog.GetResult(out item);
            item.GetDisplayName(0x80058000, out path);
            return path;
        }
    }
}
'@
    }
    [Lig.FolderPicker]::Show($form.Handle, $title)
}

function Invoke-Instruction([string]$line) {
    $f = [string[]]($line.Split("`t") | ForEach-Object { ConvertFrom-Field $_ })
    switch ($f[0]) {
        'show' {
            $form.Text = $f[1]
            Set-WindowSize ([double]$f[2]) ([double]$f[3]) ([double]$f[4]) ([double]$f[5])
            $form.Opacity = 1
            $form.Activate()
        }
        'notify' {
            $null = [System.Windows.Forms.MessageBox]::Show($form, $f[1], $form.Text)
            Send-Reply 'ok', ''
        }
        'confirm' {
            $answer = [System.Windows.Forms.MessageBox]::Show($form, $f[1], $form.Text, 'YesNo', 'Question')
            Send-Reply 'ok', $answer.ToString().ToLowerInvariant()
        }
        'askfolder' {
            $path = Select-Folder $f[1]
            Send-Reply 'ok', $path
        }
        'listfolder' {
            try {
                $items = @(Get-ChildItem -LiteralPath $f[1])
                $folders = Get-Names ($items | Where-Object PSIsContainer)
                $files = Get-Names ($items | Where-Object { -not $_.PSIsContainer })
                Send-Reply (@('ok', [string]$folders.Count) + $folders + $files)
            } catch {
                Send-Reply 'fail', $_.Exception.Message
            }
        }
        'frame' { $script:frameWanted = $true }
        'quit' {
            $script:quitting = $true
            $context.ExitThread()
        }
        # 残りは画面の部品の指示なので、ページに渡す。
        default { $web.CoreWebView2.PostWebMessageAsString($line) }
    }
}

function Receive-Lig {
    while (-not $script:quitting) {
        # 答えを返した直後は次の指示がすぐ届くので、少しだけ待つ。
        if ($script:replied) { $script:replied = $false; $null = $script:ligLine.Wait(20) }
        if (-not $script:ligLine.IsCompleted) { return }
        $line = $script:ligLine.Result
        if ($null -eq $line) {
            $script:quitting = $true
            $message = $ligError.Result
            if (-not $message) { $message = 'LIG のプログラムが終了しました。' }
            $null = [System.Windows.Forms.MessageBox]::Show($message, $form.Text, 'OK', 'Error')
            $context.ExitThread()
            return
        }
        # ダイアログを出している間もここが呼ばれるので、先に次の行を読み始める。
        $script:ligLine = $lig.StandardOutput.ReadLineAsync()
        Invoke-Instruction $line
    }
}

function Send-Frame {
    if (-not $script:frameWanted) { return }
    $script:frameWanted = $false
    $seconds = $clock.Elapsed.TotalSeconds
    $clock.Restart()
    Send-Line ("frame`t" + $seconds.ToString('0.000000', [cultureinfo]::InvariantCulture))
}

function Stop-WithError($problem) {
    $script:quitting = $true
    $null = [System.Windows.Forms.MessageBox]::Show([string]$problem, $form.Text, 'OK', 'Error')
    $context.ExitThread()
}

$form.Add_FormClosing({
    if ($script:quitting) { return }
    if ($script:pageReady -and $_.CloseReason -ne 'WindowsShutDown') {
        # 閉じてよいかは LIG が決める。
        $_.Cancel = $true
        Send-Line 'close'
    } else {
        $script:quitting = $true
        $context.ExitThread()
    }
})

try {
    Add-Type -Path (Join-Path $PSScriptRoot 'webview2\Microsoft.Web.WebView2.Core.dll')
    Add-Type -Path (Join-Path $PSScriptRoot 'webview2\Microsoft.Web.WebView2.WinForms.dll')
    $cpu = @{ AMD64 = 'x64'; ARM64 = 'arm64'; x86 = 'x86' }[$env:PROCESSOR_ARCHITECTURE]
    [Microsoft.Web.WebView2.Core.CoreWebView2Environment]::SetLoaderDllFolderPath((Join-Path $PSScriptRoot "webview2\$cpu"))

    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = Join-Path $App 'main.exe'
    if (-not (Test-Path -LiteralPath $info.FileName)) {
        $info.FileName = (Get-Command -Name lig.exe -CommandType Application | Select-Object -First 1).Source
        $info.Arguments = '"' + (Join-Path $App 'main.lig') + '"'
    }
    $info.WorkingDirectory = $App
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = $utf8
    $info.StandardErrorEncoding = $utf8
    $lig = [System.Diagnostics.Process]::Start($info)
    $ligLine = $lig.StandardOutput.ReadLineAsync()
    $ligError = $lig.StandardError.ReadToEndAsync()

    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = 15
    $timer.Add_Tick({ try { Receive-Lig; Send-Frame } catch { Stop-WithError "$_`n$($_.ScriptStackTrace)" } })

    $web = New-Object Microsoft.Web.WebView2.WinForms.WebView2
    $web.Dock = 'Fill'
    $web.DefaultBackgroundColor = $form.BackColor
    $web.CreationProperties = New-Object Microsoft.Web.WebView2.WinForms.CoreWebView2CreationProperties
    $web.CreationProperties.UserDataFolder = Join-Path $env:LOCALAPPDATA 'LIG\WebView2'
    if ($DebugPort) { $web.CreationProperties.AdditionalBrowserArguments = "--remote-debugging-port=$DebugPort" }
    $web.Add_CoreWebView2InitializationCompleted({
        if (-not $_.IsSuccess) { Stop-WithError "WebView2 を起動できません。`n$($_.InitializationException.Message)" }
    })
    $web.Add_WebMessageReceived({
        $message = $_.TryGetWebMessageAsString()
        if ($message -eq 'ready') {
            $script:pageReady = $true
            $timer.Start()
        } else { Send-Line $message }
    })
    $form.Controls.Add($web)
    # 部品がそろうまで見せない。
    $form.Opacity = 0
    $form.Show()
    $web.Source = [uri](Join-Path $PSScriptRoot 'page.html')
    [System.Windows.Forms.Application]::Run($context)
    $timer.Stop()
} catch {
    $null = [System.Windows.Forms.MessageBox]::Show("起動できません。`n$_", $form.Text, 'OK', 'Error')
} finally {
    if ($lig -and -not $lig.HasExited) {
        $lig.StandardInput.Close()
        if (-not $lig.WaitForExit(3000)) { $lig.Kill() }
    }
    if ($web) { $web.Dispose() }
}
