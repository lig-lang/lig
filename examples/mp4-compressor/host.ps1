# LIG のプログラムに、ウィンドウ、外部プログラムの起動、ファイル操作を提供する画面係。
# 動画の圧縮に関する判断は持たず、LIG が標準出力へ書いた指示を実行し、出来事を標準入力へ返す。
param([string]$Program = '', [string[]]$ProgramArguments = @())

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$utf8 = New-Object System.Text.UTF8Encoding($false)
# StandardInput はこの文字コードで開かれ、BOM 付きだと最初の行に BOM が混ざる。
try { [Console]::InputEncoding = $utf8 } catch { }

$form = New-Object System.Windows.Forms.Form
$form.Text = 'LIG'
$form.StartPosition = 'CenterScreen'
$form.Font = New-Object System.Drawing.Font('Yu Gothic UI', 10)
$grid = New-Object System.Windows.Forms.TableLayoutPanel
$grid.Dock = 'Fill'
$grid.ColumnCount = 1
$grid.Padding = New-Object System.Windows.Forms.Padding(8)
$null = $grid.ColumnStyles.Add((New-Object System.Windows.Forms.ColumnStyle('Percent', 100)))
$form.Controls.Add($grid)
$context = New-Object System.Windows.Forms.ApplicationContext
$controls = @{}
$children = @{}
$currentLine = $null
$quitting = $false
$replied = $false

function ConvertTo-Field([string]$text) {
    $text.Replace('%', '%25').Replace("`t", '%09').Replace("`r", '%0D').Replace("`n", '%0A')
}

function ConvertFrom-Field([string]$text) {
    $text.Replace('%09', "`t").Replace('%0A', "`n").Replace('%0D', "`r").Replace('%25', '%')
}

# Windows の実行ファイルが引数を分ける規則に合わせて囲む。
function ConvertTo-Argument([string]$text) {
    if ($text -match '^[^\s"]+$') { return $text }
    '"' + (($text -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"'
}

function Send-Event([string[]]$fields) {
    $line = (($fields | ForEach-Object { ConvertTo-Field $_ }) -join "`t") + "`n"
    $bytes = $utf8.GetBytes($line)
    try {
        $lig.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $lig.StandardInput.BaseStream.Flush()
    } catch [System.IO.IOException] { }   # LIG が終わった直後。終了の処理は Receive-Lig がする。
}

function Send-Reply([scriptblock]$action) {
    try {
        $value = [string](& $action)
        Send-Event 'reply', 'ok', $value
    } catch {
        $cause = $_.Exception
        while ($cause.InnerException) { $cause = $cause.InnerException }
        Send-Event 'reply', 'fail', $cause.Message
    }
    $script:replied = $true
}

function Start-Program([string]$path, [string[]]$arguments) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $path
    $info.Arguments = ($arguments | ForEach-Object { ConvertTo-Argument $_ }) -join ' '
    $info.WorkingDirectory = $PSScriptRoot
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = $utf8
    $info.StandardErrorEncoding = $utf8
    [System.Diagnostics.Process]::Start($info)
}

# ffmpeg.exe が本体を起動するだけの中継プログラムのことがあるので、子孫も止める。
function Stop-Tree($process) {
    if (-not $process.HasExited) {
        & "$env:SystemRoot\System32\taskkill.exe" /PID $process.Id /T /F *> $null
    }
}

function Find-Program([string]$name) {
    $local = Join-Path $PSScriptRoot "$name.exe"
    if (Test-Path -LiteralPath $local -PathType Leaf) { return $local }
    (Get-Command -Name "$name.exe" -CommandType Application | Select-Object -First 1).Source
}

function Add-Line {
    $script:currentLine = New-Object System.Windows.Forms.FlowLayoutPanel
    $currentLine.AutoSize = $true
    $currentLine.Dock = 'Fill'
    Add-Row $currentLine (New-Object System.Windows.Forms.RowStyle('AutoSize'))
}

function Add-Row($control, $style) {
    $null = $grid.RowStyles.Add($style)
    $grid.Controls.Add($control, 0, $grid.RowStyles.Count - 1)
}

function New-Label([string]$text) {
    $label = New-Object System.Windows.Forms.Label
    $label.Text = $text
    $label.AutoSize = $true
    $label.UseMnemonic = $false
    $label.Margin = New-Object System.Windows.Forms.Padding(3, 9, 3, 3)
    $label
}

function Invoke-Instruction([string[]]$f) {
    switch ($f[0]) {
        'window' {
            $form.Text = $f[1]
            $form.ClientSize = New-Object System.Drawing.Size([int]$f[2], [int]$f[3])
        }
        'line' { Add-Line }
        'label' {
            $controls[$f[1]] = New-Label $f[2]
            $currentLine.Controls.Add($controls[$f[1]])
        }
        'button' {
            $button = New-Object System.Windows.Forms.Button
            $button.Text = $f[2]
            $button.AutoSize = $true
            $button.Tag = $f[1]
            $button.Add_Click({ Send-Event 'click', $this.Tag })
            $controls[$f[1]] = $button
            $currentLine.Controls.Add($button)
        }
        'choice' {
            $box = New-Object System.Windows.Forms.ComboBox
            $box.DropDownStyle = 'DropDownList'
            $box.Width = 90
            $box.AccessibleName = $f[2]
            $box.Tag = $f[1]
            $box.Items.AddRange($f[4..($f.Count - 1)])
            $box.SelectedItem = $f[3]
            $box.Add_SelectedIndexChanged({ Send-Event 'choose', $this.Tag, $this.Text })
            $controls[$f[1]] = $box
            $currentLine.Controls.Add((New-Label $f[2]))
            $currentLine.Controls.Add($box)
        }
        'table' {
            $list = New-Object System.Windows.Forms.ListView
            $list.View = 'Details'
            $list.FullRowSelect = $true
            $list.Dock = 'Fill'
            $list.ShowItemToolTips = $true
            $width = $form.ClientSize.Width - 50
            $null = $list.Columns.Add($f[2], [int]($width * 0.45))
            for ($i = 3; $i -lt $f.Count; $i++) {
                $share = if ($i -eq $f.Count - 1) { 0.40 } else { 0.15 }
                $null = $list.Columns.Add($f[$i], [int]($width * $share))
            }
            $controls[$f[1]] = $list
            Add-Row $list (New-Object System.Windows.Forms.RowStyle('Percent', 100))
        }
        'bar' {
            $bar = New-Object System.Windows.Forms.ProgressBar
            $bar.Maximum = 1000
            $bar.Dock = 'Fill'
            $controls[$f[1]] = $bar
            Add-Row $bar (New-Object System.Windows.Forms.RowStyle('AutoSize'))
        }
        'show' { $form.Show(); $form.Activate() }
        'text' { $controls[$f[1]].Text = $f[2] }
        'enable' { $controls[$f[1]].Enabled = $f[2] -eq 'true' }
        'value' { $controls[$f[1]].Value = [int]$f[2] }
        'clear' { $controls[$f[1]].Items.Clear() }
        'row' {
            $item = New-Object System.Windows.Forms.ListViewItem(, [string[]]$f[2..($f.Count - 1)])
            $null = $controls[$f[1]].Items.Add($item)
        }
        'cell' {
            $item = $controls[$f[1]].Items[[int]$f[2]]
            $item.SubItems[[int]$f[3]].Text = $f[4]
            $item.ToolTipText = $f[4]
        }
        'alert' { $null = [System.Windows.Forms.MessageBox]::Show($form, $f[1], $form.Text) }
        'confirm' {
            $answer = [System.Windows.Forms.MessageBox]::Show($form, $f[2], $form.Text, 'YesNo', 'Warning', 'Button2')
            Send-Event 'answer', $f[1], $answer.ToString().ToLowerInvariant()
        }
        'pickfiles' {
            $dialog = New-Object System.Windows.Forms.OpenFileDialog
            $dialog.Title = $f[2]
            $dialog.Filter = "$($f[3])|$($f[4])"
            $dialog.Multiselect = $true
            if ($dialog.ShowDialog($form) -eq 'OK') { Send-Event (@('files', $f[1]) + $dialog.FileNames) }
            $dialog.Dispose()
        }
        'openfolder' { Start-Process -FilePath explorer.exe -ArgumentList (ConvertTo-Argument $f[1]) }
        'filesize' { Send-Reply { (New-Object System.IO.FileInfo($f[1])).Length } }
        'makedir' { Send-Reply { $null = [System.IO.Directory]::CreateDirectory($f[1]) } }
        'movefile' { Send-Reply { [System.IO.File]::Move($f[1], $f[2]) } }
        'removefile' { Send-Reply { [System.IO.File]::Delete($f[1]) } }
        'findprogram' { Send-Reply { Find-Program $f[1] } }
        'start' {
            Send-Reply {
                $process = Start-Program $f[2] $f[3..($f.Count - 1)]
                $process.StandardInput.Close()
                $children[$f[1]] = @{
                    process = $process
                    out     = $process.StandardOutput.ReadLineAsync()
                    err     = $process.StandardError.ReadLineAsync()
                }
            }
        }
        'kill' { if ($children[$f[1]]) { Stop-Tree $children[$f[1]].process } }
        'quit' {
            $script:quitting = $true
            $context.ExitThread()
        }
        default { throw "unknown command: $($f[0])" }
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
        $fields = $line.Split("`t")
        # 行末の "end" は、最後の項目が空でも区切りが分かるように付いている。
        Invoke-Instruction ([string[]]($fields[0..($fields.Count - 2)] | ForEach-Object { ConvertFrom-Field $_ }))
    }
}

function Receive-Children {
    foreach ($id in @($children.Keys)) {
        $child = $children[$id]
        foreach ($stream in 'err', 'out') {
            $reader = if ($stream -eq 'out') { $child.process.StandardOutput } else { $child.process.StandardError }
            while ($child[$stream] -and $child[$stream].IsCompleted) {
                $line = $child[$stream].Result
                if ($null -eq $line) { $child[$stream] = $null; break }
                Send-Event $stream, $id, $line
                $child[$stream] = $reader.ReadLineAsync()
            }
        }
        if (-not $child.out -and -not $child.err -and $child.process.HasExited) {
            $children.Remove($id)
            Send-Event 'exit', $id, $child.process.ExitCode
        }
    }
}

$form.Add_FormClosing({
    if ($script:quitting) { return }
    if ($_.CloseReason -ne 'WindowsShutDown') {
        # 閉じてよいかは LIG が決める。
        $_.Cancel = $true
        Send-Event @('close')
    } else {
        $script:quitting = $true
        $context.ExitThread()
    }
})

try {
    if (-not $Program) {
        $Program = Join-Path $PSScriptRoot 'main.exe'
        if (-not (Test-Path -LiteralPath $Program)) {
            $Program = (Get-Command -Name lig.exe -CommandType Application | Select-Object -First 1).Source
            $ProgramArguments = @((Join-Path $PSScriptRoot 'main.lig'))
        }
    }
    $lig = Start-Program $Program $ProgramArguments
    $ligLine = $lig.StandardOutput.ReadLineAsync()
    $ligError = $lig.StandardError.ReadToEndAsync()
    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = 20
    $timer.Add_Tick({
        try {
            Receive-Children
            Receive-Lig
        } catch {
            $script:quitting = $true
            $null = [System.Windows.Forms.MessageBox]::Show("$_`n$($_.ScriptStackTrace)", $form.Text, 'OK', 'Error')
            $context.ExitThread()
        }
    })
    $timer.Start()
    [System.Windows.Forms.Application]::Run($context)
    $timer.Stop()
} catch {
    $null = [System.Windows.Forms.MessageBox]::Show("起動できません。`n$_", $form.Text, 'OK', 'Error')
} finally {
    foreach ($child in @($children.Values)) { Stop-Tree $child.process }
    if ($lig -and -not $lig.HasExited) {
        $lig.StandardInput.Close()
        if (-not $lig.WaitForExit(3000)) { Stop-Tree $lig }
    }
}
