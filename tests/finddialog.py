import re
src = open(r'F:\Proto\tests\uix.xml', encoding='utf-8', errors='replace').read()
for m in re.finditer('text="(Заменить|Отмена)"[^>]*bounds="\\[(\\d+),(\\d+)\\]\\[(\\d+),(\\d+)\\]"', src):
    x = (int(m.group(2)) + int(m.group(4))) // 2
    y = (int(m.group(3)) + int(m.group(5))) // 2
    print(m.group(1), x, y)
