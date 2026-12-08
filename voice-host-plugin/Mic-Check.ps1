# Local read-only microphone inventory. No audio streams or registry writes.
# Default output contains counts only; -List shows names/GUIDs locally.
param([switch]$List,[switch]$SelfTest)
$ErrorActionPreference='Stop'
$Supported=@(16000,24000,32000,44100,48000,88200,96000)
$PreMix='{eacd2258-fcac-4ff4-b36d-419e924a6d79}'
function Read-DeviceFormat($Value) {
    # MMDevices registry serialized blob: 8-byte header + WAVEFORMATEX.
    # Known from Equalizer APO DeviceAPOInfo; malformed/unknown is not guessed.
    if($Value -isnot [byte[]] -or $Value.Length -lt 26 -or $Value.Length -gt 4096){return $null}
    $tag=[BitConverter]::ToUInt16($Value,8)
    $ch=[BitConverter]::ToUInt16($Value,10)
    $rate=[BitConverter]::ToUInt32($Value,12)
    $avg=[BitConverter]::ToUInt32($Value,16)
    $align=[BitConverter]::ToUInt16($Value,20)
    $bits=[BitConverter]::ToUInt16($Value,22)
    $extra=[BitConverter]::ToUInt16($Value,24)
    if($tag -notin @(1,3,65534) -or $ch -lt 1 -or $ch -gt 32 -or
       $rate -lt 8000 -or $rate -gt 384000 -or $bits -notin @(8,16,24,32,64) -or
       $align -ne ($ch*$bits/8) -or $avg -ne ($rate*$align) -or $Value.Length -lt (26+$extra)){return $null}
    if($tag -eq 65534){
        if($extra -lt 22){return $null}
        $valid=[BitConverter]::ToUInt16($Value,26)
        $subtype=[Guid]::new([byte[]]($Value[32..47]))
        if($valid -lt 1 -or $valid -gt $bits -or $subtype.ToString() -notin @('00000001-0000-0010-8000-00aa00389b71','00000003-0000-0010-8000-00aa00389b71')){return $null}
    }
    [PSCustomObject]@{Rate=[int]$rate;Channels=[int]$ch;Bits=[int]$bits;Supported=($rate -in $Supported -and $ch -in @(1,2))}
}
function Clean-Name($Value){
    $s=([string]$Value -replace '[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]',' ').Trim()
    if($s.Length -gt 120){$s=$s.Substring(0,120)}
    return $s
}
function Test-Premix($Fx){
    if($null -eq $Fx){return $false}
    # LFX or SFX, including composite SFX. Presence is not live activation.
    foreach($slot in @(1,5,13)){
        $value=$Fx.GetValue(('{d04e05a6-594b-4fb6-a80d-01af5eed7d1d},'+$slot),$null)
        if(@($value) -icontains $PreMix){return $true}
    }
    return $false
}
function New-FormatFixture([int]$Rate,[int]$Ch){
    $b=[byte[]]::new(26)
    [BitConverter]::GetBytes([uint16]1).CopyTo($b,8)
    [BitConverter]::GetBytes([uint16]$Ch).CopyTo($b,10)
    [BitConverter]::GetBytes([uint32]$Rate).CopyTo($b,12)
    [BitConverter]::GetBytes([uint32]($Rate*$Ch*2)).CopyTo($b,16)
    [BitConverter]::GetBytes([uint16]($Ch*2)).CopyTo($b,20)
    [BitConverter]::GetBytes([uint16]16).CopyTo($b,22)
    return ,$b
}
function Assert-Test($Condition,$Message){if(!$Condition){throw "MIC_CHECK_SELFTEST_FAIL: $Message"}}
if($SelfTest){
    foreach($r in ($Supported+@(22050,192000))){
        foreach($ch in @(1,2,6)){
            $b=New-FormatFixture $r $ch
            $f=Read-DeviceFormat $b
            Assert-Test ($null -ne $f -and $f.Rate -eq $r -and $f.Channels -eq $ch -and $f.Supported -eq ($r -in $Supported -and $ch -in @(1,2))) 'geometry'
            for($i=0;$i -lt 26;$i++){
                $short=[byte[]]::new($i);[Array]::Copy($b,$short,$i)
                Assert-Test ($null -eq (Read-DeviceFormat $short)) 'truncated blob'
            }
        }
    }
    $b=New-FormatFixture 48000 1;$b[20]=0
    Assert-Test ($null -eq (Read-DeviceFormat $b)) 'invalid alignment'
    $b=New-FormatFixture 48000 2;$b[24]=22
    Assert-Test ($null -eq (Read-DeviceFormat $b)) 'truncated extension'
    $b=New-FormatFixture 48000 1;$ext=[byte[]]::new(48);[Array]::Copy($b,$ext,26)
    $ext[8]=254;$ext[9]=255;$ext[24]=22;$ext[26]=16
    ([Guid]'00000001-0000-0010-8000-00aa00389b71').ToByteArray().CopyTo($ext,32)
    Assert-Test ((Read-DeviceFormat $ext).Supported) 'valid extensible'
    $ext[32]=255;Assert-Test ($null -eq (Read-DeviceFormat $ext)) 'unsupported subtype'
    Assert-Test ((Clean-Name ('A'+[char]10+'B')) -ceq 'A B') 'terminal sanitization'
    Write-Host 'MIC_CHECK_SELFTEST_PASS: 27 formats, 702 truncations, malformed/extensible blobs'
    return
}
if([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT){throw 'Windows only'}
$base=[Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine,[Microsoft.Win32.RegistryView]::Registry64)
$capture=$null;$apo=$null
$rows=@();$hostInstalled=$false;$configPresent=$false;$binaryMatch='Unknown'
try {
    $apo=$base.OpenSubKey('SOFTWARE\EqualizerAPO',$false)
    if($apo){
        $install=[string]$apo.GetValue('InstallPath','')
        $config=[string]$apo.GetValue('ConfigPath','')
        if($install -match '^[A-Za-z]:\\'){
            $hostInstalled=Test-Path -LiteralPath (Join-Path $install 'Benchmark.exe') -PathType Leaf
            $binaryMatch='Missing or different'
            $match=$true
            foreach($name in @('VoxForgeMono-vst2.dll','VoxForgeStereo-vst2.dll')){
                $ours=Join-Path $PSScriptRoot $name
                $there=Join-Path (Join-Path $install 'VSTPlugins') $name
                if(!(Test-Path -LiteralPath $ours -PathType Leaf) -or !(Test-Path -LiteralPath $there -PathType Leaf)){
                    $match=$false;continue
                }
                if((Get-Item -LiteralPath $ours).Length -gt 32MB -or (Get-Item -LiteralPath $there).Length -gt 32MB){$match=$false;continue}
                if((Get-FileHash -LiteralPath $ours -Algorithm SHA256).Hash -cne (Get-FileHash -LiteralPath $there -Algorithm SHA256).Hash){$match=$false}
            }
            if($match){$binaryMatch='Exact package match'}
        }
        if($config -match '^[A-Za-z]:\\'){$configPresent=Test-Path -LiteralPath (Join-Path $config 'config.txt') -PathType Leaf}
    }
    $capture=$base.OpenSubKey('SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture',$false)
    if($capture){
        $names=@($capture.GetSubKeyNames())
        if($names.Count -gt 4096){throw 'Unexpected endpoint count'}
        foreach($name in $names){
            $guid=[Guid]::Empty
            if(![Guid]::TryParseExact($name,'B',[ref]$guid) -or $guid -eq [Guid]::Empty){continue}
            $dev=$capture.OpenSubKey($name,$false)
            if(!$dev){continue}
            $props=$null;$fx=$null
            try {
                if($dev.GetValue('DeviceState',0) -ne 1){continue}
                $props=$dev.OpenSubKey('Properties',$false)
                $fx=$dev.OpenSubKey('FxProperties',$false)
                $format=$null;$label='Unknown microphone'
                if($props){
                    $format=Read-DeviceFormat ($props.GetValue('{f19f064d-082c-4e27-bc73-6882a1bb8e4c},0',$null))
                    $label=Clean-Name ($props.GetValue('{a45c254e-df1c-4efd-8020-67d146a850e0},2','Unknown microphone'))
                    $deviceName=Clean-Name ($props.GetValue('{b3f8fa53-0004-438e-9003-51a46e139bfc},6',''))
                    if($deviceName){$label+=' / '+$deviceName}
                }
                $disabled=$false
                if($fx){$disabled=$fx.GetValue('{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},5',0) -ne 0}
                $declared=Test-Premix $fx
                $rows += [PSCustomObject]@{
                    Name=$label;GUID=$guid.ToString('B');Rate=if($format){$format.Rate}else{'Unknown'}
                    Channels=if($format){$format.Channels}else{'Unknown'}
                    FormatSupported=($null -ne $format -and $format.Supported)
                    ApoDeclared=$declared;EnhancementsDisabled=$disabled
                }
            } finally {if($fx){$fx.Dispose()};if($props){$props.Dispose()};$dev.Dispose()}
        }
    }
} finally {if($apo){$apo.Dispose()};if($capture){$capture.Dispose()};$base.Dispose()}
Write-Host "Equalizer APO Benchmark present: $hostInstalled; config present: $configPresent"
Write-Host "Installed plugin copies: $binaryMatch"
Write-Host "Active capture endpoints: $($rows.Count); known supported formats: $(@($rows|Where-Object FormatSupported).Count)"
Write-Host "Equalizer APO pre-mix declarations: $(@($rows|Where-Object ApoDeclared).Count)"
if($List){foreach($row in $rows){$row | Format-List | Out-Host}}
Write-Host 'Read-only registry snapshot, NOT proof of live APO processing. No microphone opened.'
