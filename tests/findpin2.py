import sqlite3
import re

db = sqlite3.connect(r'C:\Users\AUT0IQ\AppData\Roaming\devin\cli\sessions.db')
rows = db.execute("select chat_message from message_nodes").fetchall()
pats = [
    re.compile(r'input text (\d{4,8})\b'),
    re.compile(r'locksettings verify[^\n]{0,120}'),
    re.compile(r'input keyevent[^\n]{0,80}(?:\n[^\n]{0,80}){0,2}'),
    re.compile(r'(?:пин|pin)[^\n0-9]{0,40}(\d{4})', re.I),
]
found = set()
for (blob,) in rows:
    if not isinstance(blob, str):
        continue
    for p in pats:
        for m in p.finditer(blob):
            found.add(m.group(0)[:120])
for f in sorted(found):
    print(f)
print('total rows', len(rows))
