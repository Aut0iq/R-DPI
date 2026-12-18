# enter key link into emulator key field and connect
$dev = "emulator-5554"
$link = (Get-Content F:\Proto\.build\link.txt -Raw).Trim()
# tap the key input field (x=304,y=1142 area per dump)
adb -s $dev shell input tap 304 1142
Start-Sleep 1
# input text: escape spaces (none here), url-safe chars pass through input text mostly fine
adb -s $dev shell input text $link
Start-Sleep 1
powershell -NoProfile -ExecutionPolicy Bypass -File F:\Proto\tests\screen.ps1 | Select-Object -First 8
