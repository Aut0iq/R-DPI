import re, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
xml = open(r'F:\Proto\.build\emu-ui.xml', encoding='utf-8').read()
for m in re.finditer(r'<node[^>]*clickable="true"[^>]*>', xml):
    txt = re.search(r'text="([^"]*)"', m.group(0))
    bnd = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', m.group(0))
    if bnd:
        cx = (int(bnd.group(1)) + int(bnd.group(3))) // 2
        cy = (int(bnd.group(2)) + int(bnd.group(4))) // 2
        print(f'"{txt.group(1) if txt else "?"}" -> tap {cx} {cy}')
print('---fields---')
for m in re.finditer(r'<node[^>]*class="android.widget.EditText"[^>]*>', xml):
    bnd = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', m.group(0))
    if bnd:
        cx = (int(bnd.group(1)) + int(bnd.group(3))) // 2
        cy = (int(bnd.group(2)) + int(bnd.group(4))) // 2
        print(f'edittext -> tap {cx} {cy}')
