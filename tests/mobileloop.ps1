$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$dev = "R5CXB0K95YW"

function Get-State {
    & $adb -s $dev shell uiautomator dump /sdcard/ui.xml 2>$null | Out-Null
    $xml = & $adb -s $dev shell cat /sdcard/ui.xml 2>$null
    if ($xml -match 'text="Подключено"') { return "connected" }
    if ($xml -match 'text="Не подключено"') { return "disconnected" }
    return "unknown"
}
function Ensure($want) {
    for ($i = 0; $i -lt 4; $i++) {
        $s = Get-State
        if ($s -eq $want) { return $true }
        & $adb -s $dev shell input tap 540 1150 | Out-Null
        Start-Sleep 3
    }
    return (Get-State) -eq $want
}
function Test-Tunnel {
    $out = & $adb -s $dev shell "ping -c 1 -W 1 10.77.1.1 2>/dev/null | grep -c received" 2>$null
    return ($out -match "1")
}
function Measure-Connect {
    # assumes disconnected; taps connect and measures time until tunnel pings
    & $adb -s $dev shell input tap 540 1150 | Out-Null
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt 40) {
        Start-Sleep -Milliseconds 1500
        if (Test-Tunnel) { return [math]::Round($sw.Elapsed.TotalSeconds,1) }
    }
    return -1
}

& $adb -s $dev shell am start -n app.rdpi/.MainActivity | Out-Null
Start-Sleep 2

Write-Output "== A: cold connect (was idle) =="
Ensure "disconnected" | Out-Null
$t = Measure-Connect
Write-Output "A: $t sec"

Write-Output "== B: warm reconnect =="
Ensure "disconnected" | Out-Null
$t = Measure-Connect
Write-Output "B: $t sec"

Write-Output "== C: after 100s idle =="
Ensure "disconnected" | Out-Null
Start-Sleep 100
$t = Measure-Connect
Write-Output "C: $t sec"

Write-Output "== D: warm again =="
Ensure "disconnected" | Out-Null
$t = Measure-Connect
Write-Output "D: $t sec"
Write-Output "== done =="
