# Build an UNSIGNED Microsoft attestation CAB from the exact WDK CI build.
# No certificates, submission, install, policy changes or elevation.
param(
    [Parameter(Mandatory=$true)][string]$Package,
    [Parameter(Mandatory=$true)][string]$Pdb,
    [Parameter(Mandatory=$true)][string]$Output
)
$ErrorActionPreference='Stop'
$pkg=(Resolve-Path -LiteralPath $Package).Path
$symbols=Get-Item -LiteralPath $Pdb
if ($symbols.Name -ine 'VoxForgeVirtualMicLab.pdb' -or $symbols.Length -le 0 -or $symbols.Length -gt 64MB -or $symbols.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected symbol file' }
$names=@('VoxForgeVirtualMicLab.inf','VoxForgeVirtualMicLab.sys','VoxForgeVirtualMicLab.cat','VoxForgeVirtualMicLab.pdb')
$expected=@($names | Select-Object -First 3)
$actual=@(Get-ChildItem -LiteralPath $pkg)
if ($actual.Count -ne 3 -or @(Compare-Object ($expected | Sort-Object) ($actual.Name | Sort-Object)).Count) { throw 'Unexpected package contents' }
foreach ($f in $actual) {
    if ($f.PSIsContainer -or $f.Length -le 0 -or $f.Length -gt 16MB -or $f.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Invalid package member' }
}
if (Test-Path -LiteralPath $Output) { throw 'Output already exists' }
$outputDir=New-Item -ItemType Directory -Path $Output
$work=New-Item -ItemType Directory -Path (Join-Path $outputDir.FullName 'work')
foreach($name in $expected){ Copy-Item -LiteralPath (Join-Path $pkg $name) -Destination (Join-Path $work.FullName $name) }
Copy-Item -LiteralPath $symbols.FullName -Destination (Join-Path $work.FullName $names[3])
Push-Location $work.FullName
try {
    @(
        '.OPTION EXPLICIT'
        '.Set CabinetFileCountThreshold=0'
        '.Set FolderFileCountThreshold=0'
        '.Set FolderSizeThreshold=0'
        '.Set MaxCabinetSize=0'
        '.Set MaxDiskFileCount=0'
        '.Set MaxDiskSize=0'
        '.Set CompressionType=MSZIP'
        '.Set Cabinet=on'
        '.Set Compress=on'
        '.Set CabinetNameTemplate=VoxForge-UNSIGNED.cab'
        '.Set DestinationDir=VoxForgeVirtualMicLab'
        $names
    ) | Set-Content -Encoding ascii 'VoxForge.ddf'
    & "$env:SystemRoot\System32\makecab.exe" /f VoxForge.ddf
    if($LASTEXITCODE -ne 0){throw 'MakeCab failed'}
    $cab=Get-Item -LiteralPath 'Disk1/VoxForge-UNSIGNED.cab'
    $extract=New-Item -ItemType Directory -Path 'readback'
    # Some expand versions preserve the directory, others flatten it.
    New-Item -ItemType Directory -Path (Join-Path $extract.FullName 'VoxForgeVirtualMicLab') | Out-Null
    & "$env:SystemRoot\System32\expand.exe" $cab.FullName '-F:*' $extract.FullName
    if($LASTEXITCODE -ne 0){throw 'CAB extraction failed'}
    $readback=@(Get-ChildItem -LiteralPath $extract.FullName -File -Recurse)
    if($readback.Count -ne 4 -or @(Compare-Object ($names | Sort-Object) ($readback.Name | Sort-Object)).Count){throw 'CAB member mismatch'}
    foreach($name in $names){
        $original=(Get-FileHash -LiteralPath $name -Algorithm SHA256).Hash
        $copy=($readback | Where-Object Name -eq $name)
        if((Get-FileHash -LiteralPath $copy.FullName -Algorithm SHA256).Hash -ne $original){throw 'CAB byte mismatch'}
    }
    # Verify CAB directory metadata (not only flattened extraction).
    python (Join-Path $PSScriptRoot 'inspect_cab.py') $cab.FullName
    if($LASTEXITCODE -ne 0){throw 'CAB directory validation failed'}
    Copy-Item -LiteralPath $cab.FullName -Destination $outputDir.FullName
    Get-FileHash -LiteralPath (Join-Path $outputDir.FullName 'VoxForge-UNSIGNED.cab') -Algorithm SHA256 | Format-List | Out-File (Join-Path $outputDir.FullName 'SHA256.txt')
    'UNSIGNED CAB FOR SIGNING REVIEW ONLY. NOT FOR INSTALLATION. No submission or driver installation performed.' | Set-Content (Join-Path $outputDir.FullName 'README.txt')
} finally { Pop-Location }
# The work directory is not uploaded; delete only our newly created workspace.
Remove-Item -LiteralPath $work.FullName -Recurse -Force
