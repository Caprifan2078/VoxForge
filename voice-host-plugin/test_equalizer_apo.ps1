$ErrorActionPreference='Stop'
if($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted'){throw 'Only disposable hosted CI'}
$root=New-Item -ItemType Directory -Path apo-test
$installer=Join-Path $root.FullName 'EqualizerAPO-x64-1.4.2.exe'
$urls=@(
'https://downloads.sourceforge.net/project/equalizerapo/1.4.2/EqualizerAPO-x64-1.4.2.exe',
'https://sourceforge.net/projects/equalizerapo/files/1.4.2/EqualizerAPO-x64-1.4.2.exe/download'
)
$expected='7403be7427bbe1936a40dded082829b6e217fc4f5990fee5cba501f0ae055afa'
$ok=$false
foreach($url in $urls){
    & curl.exe -fL --connect-timeout 15 --max-time 90 --retry 1 -o $installer $url
    if($LASTEXITCODE -eq 0 -and (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ieq $expected){$ok=$true;break}
}
if(!$ok){throw 'Official installer download or SHA256 verification failed'}
$extract=Join-Path $root.FullName 'extracted'
& 7z x $installer "-o$extract" -y
if($LASTEXITCODE -ne 0){throw 'Installer extraction failed'}
$bench=@(Get-ChildItem -LiteralPath $extract -File -Recurse -Filter Benchmark.exe)
if($bench.Count -ne 1){throw 'Expected exactly one Benchmark.exe'}
$conf=New-Item -ItemType Directory -Path (Join-Path $root.FullName 'config')
$key='HKLM:\SOFTWARE\EqualizerAPO'
if(Test-Path $key){throw 'Existing Equalizer APO configuration: refusing to change it'}
# Only two app-local path settings in an empty key on disposable CI.
# Never run Setup, DeviceSelector, Configurator, or touch endpoint/COM settings.
$created=$false
try {
    New-Item -Path $key -ErrorAction Stop | Out-Null
    $created=$true
    New-ItemProperty -Path $key -Name ConfigPath -Value $conf.FullName -PropertyType String | Out-Null
    New-ItemProperty -Path $key -Name InstallPath -Value $bench[0].Directory.FullName -PropertyType String | Out-Null
    # Model actual documented relative VSTPlugin search directory.
    $vstDir=New-Item -ItemType Directory -Path (Join-Path $bench[0].Directory.FullName 'VSTPlugins') -Force
    Copy-Item host-plugin/VoxForgeMono-vst2.dll,host-plugin/VoxForgeStereo-vst2.dll $vstDir.FullName
    python voice-host-plugin/test_equalizer_apo.py $root.FullName $bench[0].FullName (Resolve-Path 'host-plugin').Path --speech (Resolve-Path 'host-speech/test-voice.wav').Path
    if($LASTEXITCODE -ne 0){throw 'Offline interop test failed'}
} finally {
    if($created){Remove-Item -LiteralPath $key -Recurse -Force}
}
