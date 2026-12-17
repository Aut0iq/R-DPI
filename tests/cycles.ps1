$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$dev = "R5CXB0K95YW"

function Get-State {
    $out = & $adb -s $dev shell "ip link show tun0 2>/dev/null | head -1" 2>$null
    if ($out -match "tun0") { return "connected" }
    return "disconnected"
}

& $adb -s $dev shell am start -n app.rdpi/.MainActivity | Out-Null
Start-Sleep 2
Write-Output "initial: $(Get-State)"

1..4 | ForEach-Object {
    for ($i = 0; $i -lt 3 -and (Get-State) -ne "disconnected"; $i++) {
        & $adb -s $dev shell input tap 540 1150 | Out-Null
        Start-Sleep 2
    }
    $d = Get-State
    for ($i = 0; $i -lt 3 -and (Get-State) -ne "connected"; $i++) {
        & $adb -s $dev shell input tap 540 1150 | Out-Null
        Start-Sleep 3
    }
    $c = Get-State
    $r = & $adb -s $dev shell "ping -c 1 -W 1 10.77.1.1 2>/dev/null | grep -c received" 2>$null
    Write-Output "cycle ${_}: after-off=$d after-on=$c ping=$r"
    Start-Sleep 2
}
Write-Output "done"
