import re, sys
src = open(r'F:\Proto\tests\uix.xml', encoding='utf-8', errors='replace').read()
needle = sys.argv[1] if len(sys.argv) > 1 else 'Другой ключ'
for m in re.finditer(r'text="([^"]*)"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', src):
    if needle.lower() in m.group(1).lower():
        x = (int(m.group(2)) + int(m.group(4))) // 2
        y = (int(m.group(3)) + int(m.group(5))) // 2
        print(f'{m.group(1)} -> {x} {y}')
