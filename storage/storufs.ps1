# Run inside ARM64 Windows or WinPE with PowerShell, WMI and StorageWMI.
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
if ($env:PROCESSOR_ARCHITECTURE -ne "ARM64") { throw "ARM64 guest required" }
$ids = @(Get-Content -LiteralPath (Join-Path $PSScriptRoot "tbdisks.txt") | ForEach-Object { [guid]$_ })
if ($ids.Count -ne 6 -or @($ids | Sort-Object -Unique).Count -ne 6) { throw "Invalid run IDs" }
$blocks = @(30693376,2048,2048,8192,524288,8192)
$controllers = @(Get-CimInstance Win32_SCSIController | Where-Object {
    $_.PNPDeviceID -like "ACPI\QCOM24A5\*" -and $_.ConfigManagerErrorCode -eq 0
})
if ($controllers.Count -ne 1) { throw "UFS0 not started" }
$controller = $controllers[0]
$service = Get-ItemPropertyValue -LiteralPath ("HKLM:\SYSTEM\CurrentControlSet\Enum\" + $controller.PNPDeviceID) -Name Service
$driver = Get-CimInstance Win32_SystemDriver -Filter "Name = `"storufs`""
if ($service -ne "storufs" -or $driver.State -ne "Running" -or $driver.PathName -notlike "*\storufs.sys") {
    throw "UFS0 not owned by running storufs.sys"
}
$attached = @(Get-CimAssociatedInstance -InputObject $controller -Association Win32_SCSIControllerDevice -ResultClassName Win32_DiskDrive)
if ($attached.Count -ne 6) { throw "Expected six disks on UFS0" }
$rows = foreach ($lun in 0..5) {
    $drive = @($attached | Where-Object { $_.SCSILogicalUnit -eq $lun })
    if ($drive.Count -ne 1) { throw "Missing or duplicate LUN $lun" }
    $disk = Get-Disk -Number $drive[0].Index
    if ($disk.IsOffline -or [guid]$disk.Guid -ne $ids[$lun] -or $disk.PartitionStyle -ne "GPT" -or
        $disk.Size -ne ([long]$blocks[$lun] * 4096) -or $disk.LogicalSectorSize -ne 4096 -or
        $disk.PhysicalSectorSize -ne 4096 -or $disk.IsReadOnly -ne ($lun -ne 0)) {
        throw "Unexpected geometry, media ID or protection on LUN $lun"
    }
    [pscustomobject]@{ Lun=$lun; Disk=$disk.Number; Guid=$disk.Guid; Bytes=$disk.Size;
        Logical=$disk.LogicalSectorSize; Physical=$disk.PhysicalSectorSize; ReadOnly=$disk.IsReadOnly }
}
$partition = Get-Partition -DiskNumber $rows[0].Disk -PartitionNumber 3
$volume = $partition | Get-Volume
if ($volume.FileSystem -ne "NTFS" -or $volume.FileSystemLabel -ne "TBWIN" -or !$partition.DriveLetter) {
    throw "Mount the synthetic TBWIN NTFS partition first"
}
$path = "{0}:\tb-{1}.bin" -f $partition.DriveLetter, [guid]::NewGuid()
$payload = [Text.Encoding]::ASCII.GetBytes($ids[0].ToString())
$stream = [IO.File]::Open($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
try {
    $stream.Write($payload, 0, $payload.Length)
    $stream.Flush($true)
} finally { $stream.Dispose() }
if ([IO.File]::ReadAllText($path) -ne $ids[0].ToString()) { throw "LUN 0 readback failed" }
[pscustomobject]@{ Controller=$controller.PNPDeviceID; Driver=$driver.PathName; Disks=$rows;
    Probe=$path; SystemRoot=$env:SystemRoot } | ConvertTo-Json -Depth 4
