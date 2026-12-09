# Ephemeral CI-only test signing. No trust-store imports, boot policy changes,
# PnP installation, private-key export, external timestamp or Microsoft submission.
param(
    [Parameter(Mandatory=$true)][string]$Package,
    [Parameter(Mandatory=$true)][string]$Packages,
    [Parameter(Mandatory=$true)][string]$Output,
    [Parameter(Mandatory=$true)][switch]$ConfirmDisposableCi
)
$ErrorActionPreference='Stop'
if(!$ConfirmDisposableCi -or $env:GITHUB_ACTIONS -ne 'true' -or
   $env:GITHUB_REF -ne 'refs/heads/lab/windows-capture-dsp-adapter-20261207'){
    throw 'Test-signing is restricted to the disposable lab CI job'
}
$names=@('VoxForgeVirtualMicLab.sys','VoxForgeVirtualMicLab.inf','VoxForgeVirtualMicLab.cat')
$actual=@(Get-ChildItem -LiteralPath $Package)
if($actual.Count -ne 3 -or @(Compare-Object ($names|Sort-Object) ($actual.Name|Sort-Object)).Count){throw 'Unexpected unsigned package'}
foreach($f in $actual){if($f.PSIsContainer -or $f.Length -le 0 -or $f.Length -gt 16MB -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Invalid input'}}
if(Test-Path -LiteralPath $Output){throw 'Output already exists'}
$root=(Resolve-Path -LiteralPath $Packages).Path
$tools=@(Get-ChildItem -LiteralPath $root -Recurse -File -Filter signtool.exe | Where-Object {$_.DirectoryName -match '\\x64(?:\\|$)'})
if($tools.Count -ne 1){$tools|Select-Object -ExpandProperty FullName;throw 'Expected one pinned x64 SignTool'}
$signTool=$tools[0].FullName
$tools=@(Get-ChildItem -LiteralPath (Join-Path $root 'Microsoft.Windows.WDK.x64.10.0.28000.3231') -Recurse -File -Filter inf2cat.exe)
$x64=@($tools | Where-Object {$_.DirectoryName -match '\\x64(?:\\|$)'})
if($x64.Count -eq 1){$tools=$x64}
if($tools.Count -ne 1){throw 'Expected one pinned Inf2Cat'}
$inf2cat=$tools[0].FullName
$outDir=New-Item -ItemType Directory -Path $Output
$driverDir=New-Item -ItemType Directory -Path (Join-Path $outDir.FullName 'driver')
foreach($name in $names[0..1]){Copy-Item -LiteralPath (Join-Path $Package $name) -Destination (Join-Path $driverDir.FullName $name)}
$sys=Join-Path $driverDir.FullName $names[0]
$cat=Join-Path $driverDir.FullName $names[2]
$cert=$null
try {
    $cert=New-SelfSignedCertificate -Type CodeSigningCert -Subject 'CN=VoxForge LAB TEST ONLY' -CertStoreLocation 'Cert:\CurrentUser\My' -KeyAlgorithm RSA -KeyLength 2048 -HashAlgorithm SHA256 -KeyExportPolicy NonExportable -NotAfter (Get-Date).AddDays(14)
    if(!$cert.HasPrivateKey){throw 'Missing ephemeral signing key'}
    $thumb=$cert.Thumbprint
    Export-Certificate -Cert $cert -FilePath (Join-Path $outDir.FullName 'VoxForge-LAB-public.cer') | Out-Null
    & $signTool sign /v /s My /sha1 $thumb /fd SHA256 $sys
    if($LASTEXITCODE -ne 0){throw 'Test SYS signing failed'}
    # Catalog must describe the final, signed SYS bytes.
    & $inf2cat "/driver:$($driverDir.FullName)" /os:10_GE_X64 /verbose
    if($LASTEXITCODE -ne 0){throw 'Test catalog regeneration failed'}
    & $signTool sign /v /s My /sha1 $thumb /fd SHA256 $cat
    if($LASTEXITCODE -ne 0){throw 'Test CAT signing failed'}
    # Verify embedded signer identity and reject invalid/missing hashes.
    # An untrusted self-signed certificate is expected on this runner.
    $results=@()
    foreach($path in @($sys,$cat)){
        $sig=Get-AuthenticodeSignature -LiteralPath $path
        if(!$sig.SignerCertificate -or $sig.SignerCertificate.Thumbprint -ne $thumb -or
           $sig.Status -notin @('Valid','NotTrusted','UnknownError')){
            throw "Test signature identity/hash check failed: $($sig.Status)"
        }
        $results += [PSCustomObject]@{file=(Split-Path $path -Leaf);status=$sig.Status.ToString();signer=$thumb}
    }
    # Verify the CAT's CMS signature mathematically without trusting its
    # certificate chain. A successful result is not production trust.
    Add-Type -AssemblyName System.Security.Cryptography.Pkcs
    $cms=[System.Security.Cryptography.Pkcs.SignedCms]::new()
    $cms.Decode([IO.File]::ReadAllBytes($cat))
    $cms.CheckSignature($true)
    if($cms.SignerInfos.Count -ne 1 -or $cms.SignerInfos[0].Certificate.Thumbprint -ne $thumb){throw 'CAT CMS signer mismatch'}
    $records=@(Get-ChildItem -LiteralPath $driverDir.FullName -File | Sort-Object Name | ForEach-Object {
        [PSCustomObject]@{name=$_.Name;bytes=$_.Length;sha256=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash}
    })
    if($records.Count -ne 3){throw 'Unexpected signed output'}
    [PSCustomObject]@{source=$env:GITHUB_SHA;status='EPHEMERAL_TEST_SIGNATURE_ONLY';certificate=$thumb;expires=$cert.NotAfter.ToUniversalTime().ToString('o');signatures=$results;catalogCmsCheck=$true;files=$records;installation='NOT_TESTED'} |
        ConvertTo-Json -Depth 6 | Set-Content (Join-Path $outDir.FullName 'TEST-SIGNATURE.json')
    @('EPHEMERAL SELF-SIGNED DRIVER - NOT A MICROSOFT SIGNATURE.',
      'FOR ISOLATED, AUTHORIZED WINDOWS DRIVER-TEST VM ONLY. DO NOT INSTALL ON YOUR DAILY PC.',
      'No trust store or boot policy has been changed. No installed-device test has been performed.',
      'This certificate expires in 14 days. Only its public certificate is included.') |
        Set-Content (Join-Path $outDir.FullName 'READ_ME_TEST_ONLY.txt')
    Write-Host "TEST_SIGNED_PACKAGE_CREATED_NO_TRUST_NO_INSTALL"
} finally {
    if($cert){Remove-Item -LiteralPath ("Cert:\CurrentUser\My\"+$cert.Thumbprint) -DeleteKey -Force}
}
