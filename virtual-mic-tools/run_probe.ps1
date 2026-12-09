# Run the read-only endpoint preflight, or explicitly authorized synthetic
# audio verification on an already provisioned isolated driver-test VM.
# No driver or certificate installation, defaults, microphone recordings.
param(
    [ValidateSet('Probe','Verify')][string]$Mode='Probe',
    [ValidateRange(1,5)][int]$Runs=3,
    [string]$TestManifest,
    [switch]$ConfirmVirtualOnly
)
$ErrorActionPreference='Stop'
if($Mode -eq 'Verify'){
    if(!$ConfirmVirtualOnly -or !$TestManifest){throw 'Explicit -ConfirmVirtualOnly and -TestManifest are required'}
    & (Join-Path $PSScriptRoot 'check_installed_lab.ps1') -Manifest $TestManifest
}
$exe=(Get-Item -LiteralPath (Join-Path $PSScriptRoot 'voxmic_identity.exe')).FullName
$temp=New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ('voxprobe-'+[Guid]::NewGuid().ToString('N')))
function Invoke-Probe([string[]]$Arguments){
    $stdout=Join-Path $temp.FullName 'stdout.txt'
    $stderr=Join-Path $temp.FullName 'stderr.txt'
    $p=Start-Process -FilePath $exe -ArgumentList $Arguments -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru -NoNewWindow
    try {
        if(!$p.WaitForExit(30000)){
            $p.Kill();$p.WaitForExit();throw 'Probe exceeded the 30 second process deadline'
        }
        $log=[IO.File]::ReadAllText($stdout)
        if($log.Length -gt 16384){throw 'Unexpected diagnostic output length'}
        Write-Host $log
        return [PSCustomObject]@{code=$p.ExitCode;log=$log}
    } finally { $p.Dispose() }
}
try {
    $pre=Invoke-Probe @('--probe')
    if($Mode -eq 'Probe'){exit $pre.code}
    if($pre.code -ne 0){throw 'Unique verified virtual pair/default policy absent; no audio opened'}
    for($i=1;$i -le $Runs;$i++){
        & (Join-Path $PSScriptRoot 'check_installed_lab.ps1') -Manifest $TestManifest
        $result=Invoke-Probe @('--verify-synthetic','--confirm-virtual-only')
        if($result.code -ne 0 -or $result.log -notmatch 'WASAPI_SYNTHETIC_PASS'){
            throw "Synthetic route run $i failed"
        }
    }
    Write-Host "VM_ROUTE_REPEAT_PASS runs=$Runs"
} finally {Remove-Item -LiteralPath $temp.FullName -Recurse -Force}
