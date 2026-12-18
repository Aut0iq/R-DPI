# watch emulator notification text for 90s, print distinct values
$seen = @{}
for ($i = 0; $i -lt 30; $i++) {
    $out = adb -s emulator-5554 shell "dumpsys notification --noredact 2>/dev/null | grep 'android.text=String (Подк'" 2>&1 | Select-Object -First 1
    $txt = ($out -replace '.*android.text=String \(','' -replace '\).*','')
    if ($txt -and -not $seen.ContainsKey($txt)) {
        $seen[$txt] = $true
        Write-Output "NEW: $txt"
    }
    Start-Sleep 3
}
Write-Output "watch-done"
