# WebView2 のウィンドウを出し、LIG のプログラムの指示どおりに動かす。フォルダの選択など、LIG にまだない機能も受け持つ。
# window.lig は、引数なしで起動する。自分をもう1つ裏で起動し、準備ができたら受け渡し口のパスを出力して終わる。
param([string]$Channel, [int]$Owner)

$ErrorActionPreference = 'Stop'
$utf8 = New-Object System.Text.UTF8Encoding($false)
if (-not $Channel) {
    try {
        [Console]::OutputEncoding = $utf8
        if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'webview2'))) {
            $log = & (Join-Path $PSScriptRoot 'setup.ps1') 6>&1 | Out-String
            if ($LASTEXITCODE) { throw $log.Trim() }
        }
        $name = 'lig-' + [guid]::NewGuid().ToString('N')
        $ready = New-Object System.Threading.EventWaitHandle($false, 'ManualReset', $name)
        $caller = (Get-CimInstance Win32_Process -Filter "ProcessId = $PID").ParentProcessId
        $window = Start-Process powershell.exe -PassThru -WindowStyle Hidden -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-STA', '-File', "`"$PSCommandPath`"", '-Channel', $name, '-Owner', $caller
        while (-not $ready.WaitOne(200)) {
            if ($window.HasExited) { throw 'ウィンドウを出すプログラムが終了しました。' }
        }
        [Console]::Out.Write("\\.\pipe\$name")
        exit 0
    } catch {
        [Console]::Error.Write("$_")
        exit 1
    }
}

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
# 何もしないと、拡大表示の画面で Windows が引き伸ばし、文字がぼやける。
Add-Type -Namespace Lig -Name Screen -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
$null = [Lig.Screen]::SetProcessDPIAware()
[System.Windows.Forms.Application]::EnableVisualStyles()
Add-Type -ReferencedAssemblies System.Core @'
using System;
using System.Collections.Concurrent;
using System.IO;
using System.IO.Pipes;
using System.Security.Principal;
using System.Text;
using System.Threading;
namespace Lig {
    // LIG は「指示を書く、操作を読む」を必ず交互に行う。どちらも、名前付きパイプをファイルとして開く。
    public class Channel {
        readonly BlockingCollection<string> instructions = new BlockingCollection<string>();
        readonly BlockingCollection<string> events = new BlockingCollection<string>();
        readonly string name;
        readonly PipeSecurity security = new PipeSecurity();
        public Channel(string name) {
            this.name = name;
            // ほかの利用者のプログラムからは開けないようにする。
            security.AddAccessRule(new PipeAccessRule(WindowsIdentity.GetCurrent().User, PipeAccessRights.FullControl,
                System.Security.AccessControl.AccessControlType.Allow));
            var input = Open(".in", PipeDirection.In);
            var output = Open(".out", PipeDirection.Out);
            var thread = new Thread(() => Serve(input, output));
            thread.IsBackground = true;
            thread.Start();
        }
        public void Send(string line) { events.Add(line); }
        public string Receive(int wait) {
            string line;
            return instructions.TryTake(out line, wait) ? line : null;
        }
        NamedPipeServerStream Open(string end, PipeDirection direction) {
            return new NamedPipeServerStream(name + end, direction, 2, PipeTransmissionMode.Byte, PipeOptions.None, 65536, 65536, security);
        }
        void Serve(NamedPipeServerStream input, NamedPipeServerStream output) {
            try {
                while (true) {
                    input.WaitForConnection();
                    string[] lines = new StreamReader(input, Encoding.UTF8).ReadToEnd().Split('\n');
                    // LIG が次に開くときに口がないと失敗するので、次を作ってから閉じる。
                    var next = Open(".in", PipeDirection.In);
                    input.Dispose();
                    input = next;
                    for (int i = 0; i < lines.Length - 1; ++i) instructions.Add(lines[i]);
                    var reply = new StringBuilder();
                    string line;
                    if (lines[lines.Length - 1] == "wait") reply.Append(events.Take()).Append('\n');
                    while (events.TryTake(out line)) reply.Append(line).Append('\n');
                    output.WaitForConnection();
                    next = Open(".out", PipeDirection.Out);
                    byte[] bytes = Encoding.UTF8.GetBytes(reply.ToString());
                    try {
                        output.Write(bytes, 0, bytes.Length);
                        output.WaitForPipeDrain();
                    } catch (IOException) { }   // LIG が途中で終わった。
                    output.Dispose();
                    output = next;
                }
            } catch (Exception problem) { instructions.Add("broken\t" + problem.Message.Replace('\r', ' ').Replace('\n', ' ') + "\tend"); }
        }
    }
}
'@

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

function Send-Line([string]$line) { $link.Send($line) }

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
        'broken' { throw $f[1] }
        # 残りは画面の部品の指示なので、ページに渡す。
        default { $web.CoreWebView2.PostWebMessageAsString($line) }
    }
}

function Receive-Lig {
    while (-not $script:quitting) {
        # 答えを返した直後は次の指示がすぐ届くので、少しだけ待つ。
        $wait = if ($script:replied) { 20 } else { 0 }
        $script:replied = $false
        $ended = $lig.HasExited
        # 最後の指示を書いてすぐ終わることがある。
        if ($ended) { $wait = 1000 }
        $line = $link.Receive($wait)
        if ($null -ne $line) { Invoke-Instruction $line }
        elseif ($ended) { Stop-WithError 'LIG のプログラムが途中で終了しました。黒い画面に理由が出ていることがあります。' }
        else { return }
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

    $lig = [System.Diagnostics.Process]::GetProcessById($Owner)
    $null = $lig.Handle   # 終わった後に、同じ番号の別のプログラムと取り違えない。
    $ready = [System.Threading.EventWaitHandle]::OpenExisting($Channel)

    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = 15
    $timer.Add_Tick({ try { Receive-Lig; Send-Frame } catch { Stop-WithError "$_`n$($_.ScriptStackTrace)" } })

    $web = New-Object Microsoft.Web.WebView2.WinForms.WebView2
    $web.Dock = 'Fill'
    $web.DefaultBackgroundColor = $form.BackColor
    $web.CreationProperties = New-Object Microsoft.Web.WebView2.WinForms.CoreWebView2CreationProperties
    $web.CreationProperties.UserDataFolder = Join-Path $env:LOCALAPPDATA 'LIG\WebView2'
    # 画面の確認でページの中を見るときだけ使う。
    if ($env:LIG_WINDOW_DEBUG_PORT) { $web.CreationProperties.AdditionalBrowserArguments = "--remote-debugging-port=$env:LIG_WINDOW_DEBUG_PORT" }
    $web.Add_CoreWebView2InitializationCompleted({
        if (-not $_.IsSuccess) { Stop-WithError "WebView2 を起動できません。`n$($_.InitializationException.Message)" }
    })
    $web.Add_WebMessageReceived({
        $message = $_.TryGetWebMessageAsString()
        if ($message -eq 'ready') {
            $script:pageReady = $true
            $script:link = New-Object Lig.Channel $Channel
            $null = $ready.Set()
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
    if ($web) { $web.Dispose() }
}
