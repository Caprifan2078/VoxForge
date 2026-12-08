# Read-only installed-driver provenance check. No driver setup, trust
# changes, elevation, service changes or raw device identifiers in output.
param([Parameter(Mandatory=$true)][string]$Manifest)
$ErrorActionPreference='Stop'
function Refuse([string]$Reason){throw "VM_DRIVER_PROVENANCE_REFUSED: $Reason"}
$manifestItem=Get-Item -LiteralPath $Manifest
if($manifestItem.PSIsContainer -or $manifestItem.Length -le 0 -or $manifestItem.Length -gt 65536){
    Refuse 'manifest size'
}
$m=Get-Content -LiteralPath $manifestItem.FullName -Raw | ConvertFrom-Json
if($m.status -ne 'EPHEMERAL_TEST_SIGNATURE_ONLY' -or
   $m.source -notmatch '^[a-fA-F0-9]{40}$' -or
   $m.certificate -notmatch '^[a-fA-F0-9]{40}$' -or
   !$m.catalogCmsCheck -or $m.installation -ne 'NOT_TESTED'){
    Refuse 'not the expected lab manifest'
}
try {$expires=[DateTimeOffset]::Parse($m.expires)} catch {Refuse 'invalid certificate expiration'}
if($expires -le [DateTimeOffset]::UtcNow){Refuse 'expired test certificate'}
$files=@($m.files)
$names=@('VoxForgeVirtualMicLab.sys','VoxForgeVirtualMicLab.inf','VoxForgeVirtualMicLab.cat')
if($files.Count -ne 3 -or @(Compare-Object ($names|Sort-Object) ($files.name|Sort-Object)).Count){
    Refuse 'manifest file set'
}
foreach($file in $files){
    if($file.sha256 -notmatch '^[a-fA-F0-9]{64}$' -or $file.bytes -le 0 -or $file.bytes -gt 16MB){Refuse 'manifest file metadata'}
}
$expected=@($files | Where-Object name -eq 'VoxForgeVirtualMicLab.sys')[0]
$drivers=@(Get-CimInstance -ClassName Win32_SystemDriver -Filter "Name='VoxForgeVirtualMicLab'")
if($drivers.Count -ne 1 -or $drivers[0].State -ne 'Running'){Refuse 'lab service not running'}
$devices=@(Get-CimInstance -ClassName Win32_PnPEntity -Filter "Service='VoxForgeVirtualMicLab'")
if($devices.Count -ne 1 -or $devices[0].ConfigManagerErrorCode -ne 0 -or
    -not (@($devices[0].HardwareID) -icontains 'ROOT\VoxForgeVirtualMicLab')){Refuse 'unique healthy PnP device absent'}
$raw=[string]$drivers[0].PathName
# Accept only known service-image path forms, never command arguments.
if($raw.StartsWith('"') -and $raw.EndsWith('"')){$raw=$raw.Substring(1,$raw.Length-2)}
if($raw.StartsWith('\??\')){$raw=$raw.Substring(4)}
if($raw.StartsWith('\SystemRoot\',[StringComparison]::OrdinalIgnoreCase)){
    $raw=Join-Path $env:SystemRoot $raw.Substring(12)
}elseif($raw.StartsWith('%SystemRoot%\',[StringComparison]::OrdinalIgnoreCase)){
    $raw=Join-Path $env:SystemRoot $raw.Substring(13)
}
if($raw -notmatch '^[A-Za-z]:\\' -or $raw -match '[\r\n"]'){Refuse 'unsupported service image path'}
$item=Get-Item -LiteralPath ([IO.Path]::GetFullPath($raw))
$system32=[IO.Path]::GetFullPath((Join-Path $env:SystemRoot 'System32'))+'\'
if($item.PSIsContainer -or $item.Name -ine 'VoxForgeVirtualMicLab.sys' -or
   !$item.FullName.StartsWith($system32,[StringComparison]::OrdinalIgnoreCase) -or
   ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){
    Refuse 'unexpected service image'
}
if($item.Length -ne $expected.bytes -or (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash -ine $expected.sha256){
    Refuse 'installed binary differs from signed test artifact'
}
$sig=Get-AuthenticodeSignature -LiteralPath $item.FullName
if($sig.Status -ne 'Valid' -or !$sig.SignerCertificate -or $sig.SignerCertificate.Thumbprint -ine $m.certificate){
    Refuse 'installed signature not valid or expected signer differs'
}
Write-Host "VM_DRIVER_PROVENANCE_PASS source=$($m.source)"
