# dump + pull + print emulator screen as "x,y text" lines
param([string]$dev = "emulator-5554")
adb -s $dev shell uiautomator dump /sdcard/uidump.xml 2>&1 | Out-Null
adb -s $dev pull /sdcard/uidump.xml F:\Proto\.build\emu-ui.xml 2>&1 | Out-Null
python F:\Proto\tests\showui3.py
