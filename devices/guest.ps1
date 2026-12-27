# Run in a fresh native Windows ARM64 PowerShell process on the interactive desktop.
[CmdletBinding()]
param(
    [ValidateSet('Pep','Usb','Keyboard','Mouse','Touch','Display','Wlan','Audio','Battery','Bluetooth')]
    [string[]]$Case = @('Pep','Usb','Keyboard','Mouse','Touch','Display','Wlan','Audio','Battery','Bluetooth'),
    [guid]$RunId = [guid]::NewGuid(),
    [ValidateRange(1,120)][int]$Seconds = 20
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or $env:PROCESSOR_ARCHITECTURE -ne 'ARM64' -or [IntPtr]::Size -ne 8) {
    throw 'Run inside native Windows ARM64 on qemu-tb371fc'
}
Add-Type -Path (Join-Path $PSScriptRoot 'input.cs')
[TbInput]::RequireBoard()
$os = Get-CimInstance Win32_OperatingSystem
if ((Test-Path 'HKLM:\SYSTEM\CurrentControlSet\Control\MiniNT') -or $os.ProductType -ne 1 -or [int]$os.BuildNumber -lt 22000) {
    throw 'Installed Windows 11 desktop required'
}
$boot = $os.LastBootUpTime.ToUniversalTime().ToString('o')

function Get-Healthy([string]$Pattern, [string]$Service) {
    $found = @(Get-PnpDevice -PresentOnly | Where-Object {
        $_.InstanceId -match $Pattern -and $_.Status -eq 'OK' -and $_.ConfigManagerErrorCode -eq 0 -and
        (!$Service -or $_.Service -eq $Service)
    })
    if (!$found.Count) { throw "No healthy PnP node matching $Pattern $Service" }
    $found
}

function Get-Chain([string]$Id) {
    for ($hop = 0; $hop -lt 32 -and $Id -and $Id -notlike 'HTREE\*'; ++$hop) {
        $node = Get-PnpDevice -InstanceId $Id -PresentOnly
        if ($node.Status -ne 'OK' -or $node.ConfigManagerErrorCode -ne 0) { throw 'Unhealthy input ancestor' }
        $node
        $Id = (Get-PnpDeviceProperty -InstanceId $Id -KeyName DEVPKEY_Device_Parent).Data
    }
}

function Test-Pep {
    # Kernel-Power records bugcheck parameters on the following boot. Keep prior
    # crashes separate from current PnP state, and never print the PRCB address.
    $query = "*[System[Provider[@Name='Microsoft-Windows-Kernel-Power'] and EventID=41] and EventData[Data[@Name='BugcheckCode']='257']]"
    $filter = [System.Diagnostics.Eventing.Reader.EventLogQuery]::new('System', 'LogName', $query)
    $filter.ReverseDirection = $true
    $reader = [System.Diagnostics.Eventing.Reader.EventLogReader]::new($filter)
    try {
        $event = $reader.ReadEvent()
        if ($event) {
            try {
                $fields = ([xml]$event.ToXml()).Event.EventData.Data
                $cpu = ($fields | Where-Object Name -eq 'BugcheckParameter4').'#text'
                Write-Output @{ historicalBugcheck='0x101'; processor=$cpu; recorded=$event.TimeCreated.ToUniversalTime().ToString('o') }
            } finally { $event.Dispose() }
        }
    } finally { $reader.Dispose() }
    $null = Get-Healthy '^ACPI\\QCOM2519\\' 'qcpep'
    $driver = Get-CimInstance Win32_SystemDriver -Filter "Name='qcpep'"
    if ($driver.State -ne 'Running') { throw 'qcpep is not running' }
    $previous = @{}
    for ($sample=0; $sample -lt 2; ++$sample) {
        $cores = @(Get-CimInstance Win32_PerfRawData_PerfOS_Processor | Where-Object Name -match '^[0-7]$')
        if ($cores.Count -ne 8) { throw 'Expected eight processor interrupt counters' }
        foreach ($core in $cores) {
            if ($sample -and $core.InterruptsPersec -le $previous[$core.Name]) { throw "No observed interrupt progress on CPU $($core.Name)" }
            $previous[$core.Name] = $core.InterruptsPersec
        }
        if (!$sample) { Start-Sleep -Seconds 2 }
    }
    @{ driver='qcpep'; interruptProgress=$previous.Count }
}

function Test-Usb {
    $parents = @(Get-Healthy '^ACPI\\QCOM2597\\' 'UrsSynopsys')
    foreach ($parent in $parents) {
        $path = 'HKLM:\SYSTEM\CurrentControlSet\Enum\' + $parent.InstanceId + '\Device Parameters'
        $mode = Get-ItemPropertyValue -LiteralPath $path -Name RoleSwitchMode -ErrorAction SilentlyContinue
        Write-Output @{ roleSwitchMode=$mode }
    }
    $hosts = @(Get-Healthy '^URS\\QCOM2597&HOST\\' 'USBXHCI')
    foreach ($controller in $hosts) {
        $nodes = @(Get-Chain $controller.InstanceId)
        if ($nodes.Count -gt 1 -and $nodes[1].InstanceId -in $parents.InstanceId) {
            return @{ host='USBXHCI'; parent='UrsSynopsys' }
        }
    }
    throw 'No xHCI host below primary URS'
}

function Test-Input([string]$Kind) {
    $id = [TbInput]::Observe($Kind, $Seconds)
    if (!$id) { throw 'Input source has no device path' }
    $nodes = @(Get-Chain $id)
    if ($Kind -eq 'Touch') {
        if (($nodes.InstanceId -match '^USB\\') -or !($nodes.InstanceId -match '^ACPI\\(NT36532|NVT36532)\\')) {
            throw 'Touch source lacks a non-USB NT36532 ancestor'
        }
    } else {
        if (!($nodes.InstanceId -match '^USB\\VID_0627&PID_0001') -or
            !($nodes | Where-Object { $_.InstanceId -match '^URS\\QCOM2597&HOST\\' -and $_.Service -eq 'USBXHCI' }) -or
            !($nodes.InstanceId -match '^ACPI\\QCOM2597\\')) { throw 'Raw input did not traverse primary USB host' }
    }
    @{ source=$Kind; downAndUp=$true }
}

function Test-Display {
    $mode = [TbInput]::Observe('Display', $Seconds)
    if ($mode -notin @('2944x1840','1840x2944')) { throw "Unexpected panel mode $mode" }
    @{ mode=$mode; gdiReadback=$true }
}

function Test-Wlan {
    $devices = @(Get-Healthy '^(PCI|ACPI)\\' 'qcwlan')
    $nic = Get-NetAdapter -Physical | Where-Object {
        $_.PnPDeviceID -in $devices.InstanceId -and $_.Status -eq 'Up' -and $_.NdisPhysicalMedium -in @(1,9)
    } | Select-Object -First 1
    if (!$nic) { throw 'No connected qcwlan interface' }
    $first = $nic | Get-NetAdapterStatistics
    Start-Sleep -Seconds $Seconds
    $last = $nic | Get-NetAdapterStatistics
    if ($last.ReceivedBytes -le $first.ReceivedBytes -or $last.SentBytes -le $first.SentBytes) {
        throw 'No bidirectional WLAN traffic during the sample'
    }
    @{ connected=$true; rxDelta=$last.ReceivedBytes-$first.ReceivedBytes; txDelta=$last.SentBytes-$first.SentBytes }
}

$failed = $false
foreach ($name in $Case) {
    $record = [ordered]@{
        scope='windows-guest'; runId=$RunId.ToString(); probe=$name; observed=@(); completed=$false
        build=$os.BuildNumber; edition=$os.Caption; systemDrive=$os.SystemDrive; lastBootUtc=$boot
        startedUtc=[DateTime]::UtcNow.ToString('o')
    }
    try {
        & {
            switch ($name) {
                'Pep' { Test-Pep }
                'Usb' { Test-Usb }
                'Keyboard' { Test-Input 'Keyboard' }
                'Mouse' { Test-Input 'Mouse' }
                'Touch' { Test-Input 'Touch' }
                'Display' { Test-Display }
                'Wlan' { Test-Wlan }
                'Audio' {
                    if (!('TbAudio' -as [type])) { Add-Type -Path (Join-Path $PSScriptRoot 'audio.cs') }
                    @{ defaultRenderSamples=[TbAudio]::Render() }
                }
                'Battery' {
                    $battery = Get-CimInstance Win32_Battery | Select-Object -First 1
                    if ($null -eq $battery.EstimatedChargeRemaining -or $battery.EstimatedChargeRemaining -gt 100) { throw 'No valid battery reading' }
                    @{ chargePercent=$battery.EstimatedChargeRemaining }
                }
                'Bluetooth' {
                    $radio = @(Get-Healthy '^BTH\\MS_BTHBRB\\' '')
                    @{ enumerated=$radio.Count; scope='Bluetooth bus enumeration only' }
                }
            }
        } | ForEach-Object { $record.observed += $_ }
        $record.completed = $true
    } catch {
        $record['error'] = $_.Exception.Message
        $failed = $true
    }
    $record['endedUtc'] = [DateTime]::UtcNow.ToString('o')
    $record | ConvertTo-Json -Depth 5 -Compress
}
if ($failed) { exit 1 }
