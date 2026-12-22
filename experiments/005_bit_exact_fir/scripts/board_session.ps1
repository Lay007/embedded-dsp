<#
.SYNOPSIS
One step of the board session described in hardware_plan.md.

.DESCRIPTION
Every step stops at the first failed command: a nonzero exit code, an "Error:"
line of the programmer, a missing file or a different hash. A step that did not
finish leaves no record that it did. Steps that touch the board need -Approved.

check    Tools, free space, commit and images. Brings the Experiment 005 image up
         to date with the commit. Does not touch the board.
backup   Reads the CPU id and the whole Flash twice, and identifies the image.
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
    [long]$MinimumFree = 200MB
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
$link = '-c', 'port=SWD', 'mode=UR', 'reset=HWrst', 'freq=950'
$flashBytes = 2MB
$statePath = Join-Path $Work 'state.json'
$logPath = Join-Path $Work 'session.log'

function Assert($Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

# A native command never throws by itself, so its result is checked here.
function Invoke-Checked([string]$File, [string[]]$Arguments) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'  # Windows PowerShell turns redirected stderr into errors
    try {
        $global:LASTEXITCODE = $null  # a command that never started must not keep an old 0
        $lines = @(& $File @Arguments 2>&1 | ForEach-Object { "$_" })
        $code = $global:LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    if (Test-Path $Work) {
        Add-Content -Path $logPath -Encoding UTF8 -Value (@("> $File $($Arguments -join ' ')") + $lines + "exit code $code")
    }
    $lines | ForEach-Object { Write-Host "  $_" }
    Assert ($code -eq 0) "$([IO.Path]::GetFileName($File)) failed with exit code '$code'"
    Assert (-not ($lines -match '^\s*Error:')) "$([IO.Path]::GetFileName($File)) reported an error"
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
    $State | ConvertTo-Json | Set-Content "$statePath.tmp" -Encoding ASCII
    Move-Item "$statePath.tmp" $statePath -Force
}

function Assert-Space {
    # Four Flash dumps and all records need about 15 MB.
    $drive = (New-Object IO.DriveInfo ([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Work))))
    Assert ($drive.AvailableFreeSpace -gt $MinimumFree) "less than $([math]::Round($MinimumFree / 1MB)) MB free on $($drive.Name)"
}

function Read-Flash([string]$Path) {
    Assert (-not (Test-Path $Path)) "$Path exists; nothing is overwritten"
    $null = Invoke-Checked $Programmer ($link + @('-u', '0x08000000', ('0x{0:X}' -f $flashBytes), $Path))
    Assert ((Test-Path $Path) -and (Get-Item $Path).Length -eq $flashBytes) "the Flash dump $Path is incomplete"
    return Get-Sha $Path
}

function Assert-Backup($State) {
    Assert ($State.PSObject.Properties['backup']) 'run the step "backup" first'
    Assert ((Get-Sha (Join-Path $Work 'backup-1.bin')) -eq $State.backup) 'backup-1.bin has changed since the backup'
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
            $null = Invoke-Checked $Python @("$scripts/analyze.py", '--input', "$Work/trace.ndjson", '--benchmark-only', '--output', "$Work/trace")
            $state = New-Object PSObject
            Set-State $state 'commit' $commit
            Set-State $state 'exp005' $digest
        }
        'backup' {
            $state = Get-State
            Assert (-not $state.PSObject.Properties['backup']) 'the backup exists already'
            $identity = Invoke-Checked $Programmer ($link + @('-r32', '0xE000ED00', '4'))
            Assert ($identity -match '411FC27') 'the CPU is not a Cortex-M7'
            $first, $second = 'backup-1.bin', 'backup-2.bin' | ForEach-Object { Read-Flash (Join-Path $Work $_) }
            Assert ($first -eq $second) 'the two Flash reads differ'
            # Programming starts only from a known state. Another image needs a decision first.
            $null = Invoke-Checked $Python @("$scripts/session.py", 'compare', $images.exp003, "$Work/backup-1.bin")
            Set-State $state 'board' 'exp003'
            Set-State $state 'backup' $first
        }
        'program' {
            Assert $Image 'name the image with -Image'
            $state = Get-State
            Assert-Backup $state
            $file = $images[$Image]
            $wanted = if ($Image -eq 'exp005') { $state.exp005 } else { (Get-Content $manifests[$Image] -Raw | ConvertFrom-Json).executable_sha256 }
            Assert ((Get-Sha $file) -eq $wanted) "$Image has changed since the check"
            if ($Image -eq 'exp005') { Test-StageA }
            Set-State $state 'board' 'unknown'
            $null = Invoke-Checked $Programmer ($link + @('-w', $file, '-v'))
            $dump = Join-Path $Work ('flash-{0}-{1:yyyyMMdd-HHmmss-fff}.bin' -f $Image, (Get-Date))
            $null = Read-Flash $dump
            $null = Invoke-Checked $Python @("$scripts/session.py", 'compare', $file, $dump)
            $null = Invoke-Checked $Programmer ($link + @('-rst'))
            Set-State $state 'dump' $dump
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
            Assert-Backup $state
            Set-State $state 'board' 'unknown'
            $null = Invoke-Checked $Programmer ($link + @('-w', "$Work/backup-1.bin", '0x08000000', '-v'))
            $after = Read-Flash (Join-Path $Work ('after-{0:yyyyMMdd-HHmmss-fff}.bin' -f (Get-Date)))
            Assert ($after -eq $state.backup) 'the restored Flash differs from the backup'
            $null = Invoke-Checked $Programmer ($link + @('-rst'))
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
