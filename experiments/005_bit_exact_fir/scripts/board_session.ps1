<#
.SYNOPSIS
One step of the board session described in hardware_plan.md.

.DESCRIPTION
Every step stops at the first problem: a program that fails, reports an error, does
not finish in time or does not leave the expected result. A step that did not finish
leaves no record that it did. Steps that touch the board need -Approved.

The backup belongs to one board. Its ST-LINK and the ids of its microcontroller are
kept in state.json, and nothing is written to a device with other ids. state.json,
session.log and the Flash dumps identify the hardware: never publish them.

check    Tools, free space, commit and images. Brings the Experiment 005 image up
         to date with the commit. Does not touch the board.
backup   Identifies the only connected board, reads its Flash twice and the image.
program  Writes and verifies -Image, then reads the Flash back and compares.
capture  Records one UART frame after the operator action named by -Action.
judge    Evaluates all captures again from their raw logs. Does not touch the board.
restore  Writes the backup, reads the Flash back and compares all hashes.
ready    Waits for the start record of the restored Experiment 003 image.
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('check', 'backup', 'program', 'capture', 'judge', 'restore', 'ready')] [string]$Step,
    [ValidateSet('exp001', 'exp005')] [string]$Image,
    [ValidateSet('program', 'reset', 'power-cycle')] [string]$Action,
    [string]$Port,
    [switch]$Approved,
    [string]$Work = (Join-Path $env:USERPROFILE 'exp005-session'),
    [string]$Programmer,
    [string]$Python = 'python',
    [string]$CMake = 'cmake',
    [long]$MinimumFree = 200MB,
    [int]$MaximumSeconds = 900
)
Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'

$scripts = $PSScriptRoot
$root = (Resolve-Path (Join-Path $scripts '../../..')).Path
$images = @{
    exp001 = Join-Path $root 'experiments/001_fir/build/target-216/exp001_fir.elf'
    exp003 = Join-Path $root 'experiments/003_dac_adc/build/target/exp003_dac_adc.elf'
    exp005 = Join-Path $root 'experiments/005_bit_exact_fir/build/target-216/exp005_fir.elf'
}
$manifests = @{
    exp001 = Join-Path $root 'experiments/001_fir/results/target-216/manifest.json'
    exp003 = Join-Path $root 'experiments/003_dac_adc/results/hardware/manifest.json'
}
$sources = 'experiments/005_bit_exact_fir', 'algorithms/fir', 'tests/vectors', 'experiments/000_bringup/exp000_bringup'
$flashBytes = 2MB
$Work = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Work)
$statePath = Join-Path $Work 'state.json'
$logPath = Join-Path $Work 'session.log'
# The programmer holds "Error: ", "Error : ", "Error while ..." and a few reset messages without
# the word. A line that starts with it is an error, unless it names a property or a zero code.
$errorLine = '^\s*(Error(?![\w-])(?!\s+(correction|counter|count|rate)\b)(?!\s+code\s*[:=]\s*(0x)?0+\s*$)' +
    '|(unable|failed) to (reset|reconnect after reset)\b|(hardware )?reset (command )?failed\s*[.!]?\s*$)'

function Assert($Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

# Quoting rules of the C runtime. Windows PowerShell has no ArgumentList.
function ConvertTo-Argument([string]$Text) {
    if ($Text -and $Text -notmatch '[\s"]') { return $Text }
    return '"' + ($Text -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

function Stop-Tree($Process) {
    $ErrorActionPreference = 'Continue'  # a child that has just ended is no problem
    if ($PSVersionTable.PSVersion.Major -ge 6) { $Process.Kill($true) }
    else { $null = & "$env:SystemRoot\System32\taskkill.exe" /PID $Process.Id /T /F 2>&1 }
    Assert ($Process.WaitForExit(10000)) "process $($Process.Id) cannot be stopped; stop it before any other step"
}

# Returns the output of a program that ended in time, with exit code 0 and without an
# error message. That is necessary, not sufficient: the caller checks the result itself.
function Invoke-Checked([string]$File, [string[]]$Arguments, [switch]$Private) {
    $name = [IO.Path]::GetFileName($File)
    $found = Get-Command $File -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    Assert $found "$name was not found"
    $start = New-Object Diagnostics.ProcessStartInfo $found.Path, (@($Arguments | ForEach-Object { ConvertTo-Argument $_ }) -join ' ')
    $start.WorkingDirectory = (Get-Location -PSProvider FileSystem).ProviderPath
    $start.UseShellExecute = $false
    $start.RedirectStandardInput = $start.RedirectStandardOutput = $start.RedirectStandardError = $true
    # Windows PowerShell sends the byte order mark of the console encoding as input.
    $console = [Console]::InputEncoding
    $mark = $console.GetPreamble().Length
    if ($mark) { [Console]::InputEncoding = New-Object Text.UTF8Encoding $false }
    try { $process = [Diagnostics.Process]::Start($start) }
    finally { if ($mark) { [Console]::InputEncoding = $console } }
    $code, $ended = $null, $false
    try {
        $process.StandardInput.Close()  # a question must not wait for an answer
        $streams = $process.StandardOutput.ReadToEndAsync(), $process.StandardError.ReadToEndAsync()
        $ended = $process.WaitForExit($MaximumSeconds * 1000)
    } finally {
        if (-not $ended) { Stop-Tree $process }  # also after Ctrl+C
    }
    $complete = [Threading.Tasks.Task]::WaitAll($streams, 10000)
    if ($ended) { $code = $process.ExitCode }
    $lines = @($streams | Where-Object { $_.IsCompleted } | ForEach-Object { $_.Result -split '\r\n|\n|\r' } |
            ForEach-Object { $_ -replace '\x1b\[[0-9;]*[A-Za-z]' } | Where-Object { $_.Trim() })
    if (Test-Path $Work) {
        Add-Content -Path $logPath -Encoding UTF8 -Value (@("> $File $($Arguments -join ' ')") + $lines + "exit code $code")
    }
    if ($Private) { Write-Host '  (ids of the device, see session.log)' }
    else { $lines | ForEach-Object { Write-Host "  $($_ -replace '(ST-LINK SN\s*:\s*)\S+', '$1(see session.log)')" } }
    Assert $ended "$name did not finish within $MaximumSeconds s and was stopped"
    Assert $complete "$name left its output open"
    Assert ($code -eq 0) "$name failed with exit code '$code'"
    Assert (-not ($lines -match $errorLine)) "$name reported an error"
    return $lines
}

function Get-Sha([string]$Path) {
    Assert (Test-Path $Path -PathType Leaf) "missing file: $Path"
    # Get-FileHash lives in a script module that a mixed installation may not find.
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead((Resolve-Path $Path).ProviderPath)
    try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
    finally { $stream.Dispose(); $sha.Dispose() }
}

function Get-State {
    Assert (Test-Path $statePath) 'run the step "check" first'
    return Get-Content $statePath -Raw | ConvertFrom-Json
}

function Set-State($State, [string]$Name, $Value) {
    $State | Add-Member -NotePropertyName $Name -NotePropertyValue $Value -Force
    $State | ConvertTo-Json -Depth 4 | Set-Content "$statePath.tmp" -Encoding ASCII
    Move-Item "$statePath.tmp" $statePath -Force
}

function Assert-Space {
    # Four Flash dumps and all records need about 15 MB.
    $drive = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Work))))
    Assert ($drive.AvailableFreeSpace -gt $MinimumFree) "less than $([math]::Round($MinimumFree / 1MB)) MB free on $($drive.Name)"
}

# ST-LINK serial numbers as printed by "-l" (UM2237, 3.2.9).
function Get-Probe {
    return @(Invoke-Checked $Programmer @('-l') | Where-Object { $_ -match '^\s*ST-LINK SN\s*:\s*([0-9A-F]{8,})\s*$' } |
            ForEach-Object { $Matches[1].ToUpperInvariant() } | Select-Object -Unique)
}

# "sn" selects the ST-LINK in every call; without it the programmer takes the first one.
function Get-Link([string]$Probe) {
    return '-c', 'port=SWD', "sn=$Probe", 'mode=UR', 'reset=HWrst', 'freq=950'
}

# Rows look like "0x08000000 : 20000600 08006BA9" or "@0x08000000 : 0x20000600 ..." (UM2237, figure 119).
function Read-Word([string]$Probe, [long]$Address, [int]$Count) {
    $words = @()
    foreach ($line in Invoke-Checked $Programmer ((Get-Link $Probe) + @('-r32', ('0x{0:X8}' -f $Address), ('0x{0:X}' -f (4 * $Count)))) -Private) {
        if ($line -match '^\s*@?0x([0-9A-F]{8})\s*:((\s+(0x)?[0-9A-F]{8})+)\s*$' -and [Convert]::ToInt64($Matches[1], 16) -eq $Address + 4 * $words.Count) {
            $words += @($Matches[2].Trim() -split '\s+' | ForEach-Object { ($_ -replace '^0x').ToUpperInvariant() })
        }
    }
    Assert ($words.Count -eq $Count) ('no readable answer for address 0x{0:X8}' -f $Address)
    return $words
}

# RM0410 Rev 5: 44.6.1 device id code, 45.1 unique id, 45.2 Flash size. CPUID is defined by Arm.
function Get-Device([string]$Probe) {
    $cpu = @(Read-Word $Probe 0xE000ED00L 1)[0]
    Assert ($cpu -match '^411FC27') 'the CPU is not a Cortex-M7'
    $code = @(Read-Word $Probe 0xE0042000L 1)[0]
    Assert ($code -match '451$') 'the device is not an STM32F76x or STM32F77x'
    $unique = @(Read-Word $Probe 0x1FF0F420L 3) -join ''
    Assert ($unique -notmatch '^(0{24}|F{24})$') 'the device has no unique id'
    # The size is the upper half of this word, address 0x1FF0F442.
    $size = [Convert]::ToInt32((@(Read-Word $Probe 0x1FF0F440L 1)[0]).Substring(0, 4), 16)
    Assert ($size * 1KB -eq $flashBytes) 'the device has another Flash size'
    return New-Object PSObject -Property @{ probe = $Probe; cpu = $cpu; device = $code; unique = $unique; kilobytes = $size }
}

# Called directly before and after each write. The programmer cannot make a write depend
# on an id, so a target exchanged behind the same ST-LINK within seconds is only noticed.
function Assert-Board($State) {
    Assert ($State.PSObject.Properties['board_ids']) 'run the step "backup" first'
    $known = $State.board_ids
    Assert (@(Get-Probe) -contains $known.probe) 'the ST-LINK of this session is not connected'
    $device = Get-Device $known.probe
    foreach ($id in 'cpu', 'device', 'unique', 'kilobytes') {
        Assert ($device.$id -eq $known.$id) "the connected board is not the board of the backup, its '$id' differs"
    }
}

function Read-Flash([string]$Probe, [string]$Path) {
    Assert (-not (Test-Path $Path)) "$Path exists; nothing is overwritten"
    $partial = Join-Path $Work "partial-$([IO.Path]::GetFileName($Path))"
    if (Test-Path $partial) { Remove-Item $partial }  # left by a read that did not finish
    $null = Invoke-Checked $Programmer ((Get-Link $Probe) + @('-u', '0x08000000', ('0x{0:X}' -f $flashBytes), $partial))
    Assert ((Test-Path $partial) -and (Get-Item $partial).Length -eq $flashBytes) "the Flash dump $Path is incomplete"
    Move-Item $partial $Path
    return Get-Sha $Path
}

# Two names can fall into the same tick of the clock.
function Get-Stamped([string]$Name) {
    do {
        $path = Join-Path $Work ('{0}-{1:yyyyMMdd-HHmmss-fff}.bin' -f $Name, (Get-Date))
        $used = Test-Path $path
        if ($used) { Start-Sleep -Milliseconds 20 }
    } while ($used)
    return $path
}

# Both copies were equal, so one good copy is enough.
function Get-Backup($State) {
    Assert ($State.PSObject.Properties['backup']) 'run the step "backup" first'
    foreach ($name in 'backup-1.bin', 'backup-2.bin') {
        $path = Join-Path $Work $name
        if ((Test-Path $path -PathType Leaf) -and (Get-Sha $path) -eq $State.backup) { return $path }
        Write-Host "  $name is missing or has changed since the backup"
    }
    throw 'no copy of the backup is intact'
}

# Between the two marks the contents of the Flash are unknown, whatever interrupts the script.
function Write-Flash($State, [string[]]$What) {
    Assert-Board $State
    Set-State $State 'board' 'unknown'
    Set-State $State 'flash' ''
    $null = Invoke-Checked $Programmer ((Get-Link $State.board_ids.probe) + @('-w') + $What + @('-v'))
    try { Assert-Board $State }
    catch { throw "another device may have been written: $($_.Exception.Message)" }
}

function Get-Captures([string]$Name) {
    return Get-ChildItem $Work -Directory | Where-Object { $_.Name -match "^$Name-\d\d$" } | Sort-Object Name
}

# An interrupted capture says nothing about the board, so it is named and left
# out. A failed one stays in and stops the evaluation.
function Get-Usable([string]$Name) {
    foreach ($directory in Get-Captures $Name) {
        $summary = Get-Content (Join-Path $directory.FullName 'summary.json') -Raw | ConvertFrom-Json
        if ($summary.status -eq 'INCOMPLETE') {
            Write-Host "  not used: $($directory.Name): $($summary.reason)"
        } else {
            $directory.FullName
        }
    }
}

function Test-StageA {
    $runs = @(Get-Usable 'exp001')
    Assert ($runs.Count -gt 0) 'stage A has no captures'
    $null = Invoke-Checked $Python (@("$scripts/baseline.py") + $runs)  # exit code 0 is PASS only
}

try {
    Assert ($Approved -or $Step -in 'check', 'judge') "the step '$Step' touches the board; add -Approved after the approval"
    if (-not $Programmer) {
        $Programmer = Get-ChildItem (Join-Path $env:LOCALAPPDATA 'stm32cube/bundles/programmer') `
            -Filter STM32_Programmer_CLI.exe -Recurse -ErrorAction SilentlyContinue |
            Select-Object -First 1 -ExpandProperty FullName
    }
    Assert ($Programmer -and (Test-Path $Programmer)) 'STM32_Programmer_CLI was not found; pass -Programmer'
    if ($Step -ne 'check') { Assert-Space }

    switch ($Step) {
        'check' {
            Assert (-not [IO.Path]::GetFullPath($Work).StartsWith($root, 'OrdinalIgnoreCase')) 'keep the Flash backup outside the repository'
            Assert (-not (Test-Path $statePath)) "$Work already holds a session; choose a new directory"
            $null = New-Item -ItemType Directory $Work -Force
            Assert-Space
            $null = Invoke-Checked $Python @('-c', 'import serial, elftools, unicorn, capstone')
            $commit = @(Invoke-Checked 'git' @('-C', $root, 'rev-parse', 'HEAD'))[0]
            $changed = Invoke-Checked 'git' (@('-C', $root, 'status', '--porcelain', '--') + $sources)
            Assert (-not $changed) 'the sources of the firmware have uncommitted changes'
            Assert (Invoke-Checked 'git' @('-C', $root, 'branch', '-r', '--contains', $commit)) 'the commit is not pushed'
            foreach ($name in 'exp001', 'exp003') {
                $wanted = (Get-Content $manifests[$name] -Raw | ConvertFrom-Json).executable_sha256
                Assert ((Get-Sha $images[$name]) -eq $wanted) "$name is not the recorded image"
            }
            # An image left from an earlier commit would be recorded under this one.
            $null = Invoke-Checked $CMake @('--build', (Split-Path $images.exp005))
            $digest = Get-Sha $images.exp005
            # The unmodified board image has to call every kernel in its timed intervals.
            $null = Invoke-Checked $Python @("$scripts/emulate_m7.py", $images.exp005, "$Work/trace.ndjson", '--benchmark-only')
            $null = Invoke-Checked $Python @("$scripts/analyze.py", '--input', "$Work/trace.ndjson", '--benchmark-only',
                '--image', $images.exp005, '--output', "$Work/trace")
            $state = New-Object PSObject
            Set-State $state 'commit' $commit
            Set-State $state 'exp005' $digest
        }
        'backup' {
            $state = Get-State
            Assert (-not $state.PSObject.Properties['backup']) 'the backup exists already'
            $probes = @(Get-Probe)
            Assert ($probes.Count -gt 0) 'no ST-LINK with a serial number is connected'
            Assert ($probes.Count -eq 1) "$($probes.Count) ST-LINK probes are connected; leave only the board of the experiment"
            $device = Get-Device $probes[0]
            foreach ($name in 'backup-1.bin', 'backup-2.bin') {
                $old = Join-Path $Work $name  # of an attempt that was not registered
                if (Test-Path $old) { Move-Item $old (Get-Stamped 'unregistered') }
            }
            $first, $second = 'backup-1.bin', 'backup-2.bin' | ForEach-Object { Read-Flash $device.probe (Join-Path $Work $_) }
            Assert ($first -eq $second) 'the two Flash reads differ'
            # Programming starts only from a known state. Another image needs a decision first.
            $null = Invoke-Checked $Python @("$scripts/session.py", 'compare', $images.exp003, "$Work/backup-1.bin")
            Set-State $state 'board_ids' $device
            Assert-Board $state  # still the same board after both reads
            Set-State $state 'board' 'exp003'
            Set-State $state 'flash' $first
            Set-State $state 'backup' $first
        }
        'program' {
            Assert $Image 'name the image with -Image'
            $state = Get-State
            $null = Get-Backup $state
            $file = $images[$Image]
            $wanted = if ($Image -eq 'exp005') { $state.exp005 } else { (Get-Content $manifests[$Image] -Raw | ConvertFrom-Json).executable_sha256 }
            Assert ((Get-Sha $file) -eq $wanted) "$Image has changed since the check"
            if ($Image -eq 'exp005') { Test-StageA }
            Assert $state.flash 'an earlier write did not finish; run the step "restore" first'
            Assert-Board $state
            $current = Get-Stamped 'current'
            Assert ((Read-Flash $state.board_ids.probe $current) -eq $state.flash) "the Flash has changed since the last step, see $current"
            Remove-Item $current
            Write-Flash $state $file
            $dump = Get-Stamped "flash-$Image"
            $flash = Read-Flash $state.board_ids.probe $dump
            $null = Invoke-Checked $Python @("$scripts/session.py", 'compare', $file, $dump)
            Assert ((Get-Sha $file) -eq $wanted) "$Image has changed during the step"
            Set-State $state 'dump' $dump
            Set-State $state 'flash' $flash
            $null = Invoke-Checked $Programmer ((Get-Link $state.board_ids.probe) + @('-rst'))
            Set-State $state 'board' $Image
        }
        'capture' {
            Assert ($Image -and $Action -and $Port) 'capture needs -Image, -Action and -Port'
            $state = Get-State
            Assert ($state.board -eq $Image) "the board holds '$($state.board)', not '$Image'"
            $output = Join-Path $Work ('{0}-{1:00}' -f $Image, (@(Get-Captures $Image).Count + 1))
            $null = Invoke-Checked $Python @("$scripts/session.py", 'capture', '--experiment', $Image.Substring(5), '--action', $Action,
                '--port', $Port, '--image', $images[$Image], '--flash-dump', $state.dump, '--output', $output)
        }
        'judge' {
            $null = Get-State
            $runs = @(Get-Usable 'exp001')
            $later = @(Get-Usable 'exp005')
            Assert ($runs.Count -gt 0) 'there are no captures'
            $arguments = @("$scripts/baseline.py") + $runs
            if ($later.Count) { $arguments += @('--exp005') + $later }
            $null = Invoke-Checked $Python ($arguments + @('--output', "$Work/report.json"))
        }
        'restore' {
            $state = Get-State
            $backup = Get-Backup $state
            Assert-Board $state
            if ($state.flash) {
                # An interrupted write leaves unknown contents and must not block the way back.
                $current = Get-Stamped 'before-restore'
                if ((Read-Flash $state.board_ids.probe $current) -eq $state.flash) { Remove-Item $current }
                else { Write-Host "  the Flash was changed by something else; its contents are kept in $current" }
            }
            Write-Flash $state @($backup, '0x08000000')
            $after = Read-Flash $state.board_ids.probe (Get-Stamped 'after')
            Assert ($after -eq $state.backup) 'the restored Flash differs from the backup'
            Set-State $state 'flash' $after
            $null = Invoke-Checked $Programmer ((Get-Link $state.board_ids.probe) + @('-rst'))
            Set-State $state 'board' 'exp003'
        }
        'ready' {
            Assert $Port 'ready needs -Port'
            Assert ((Get-State).board -eq 'exp003') 'the board was not restored'
            Write-Host 'Press RESET on the board now.'
            $null = Invoke-Checked $Python @("$scripts/session.py", 'ready', '--port', $Port)
        }
    }
    Write-Host "step ${Step}: done"
    exit 0
} catch {
    Write-Host "step ${Step}: STOPPED: $($_.Exception.Message)"
    if (Test-Path $statePath) {
        $board = (Get-Content $statePath -Raw | ConvertFrom-Json).PSObject.Properties['board']
        if ($board -and $board.Value -ne 'exp003') { Write-Host "the board holds '$($board.Value)'; to end the session run -Step restore -Approved" }
    }
    exit 1
}
