import sqlite3
import re

db = sqlite3.connect(r'C:\Users\AUT0IQ\AppData\Roaming\devin\cli\sessions.db')
tables = [r[0] for r in db.execute("select name from sqlite_master where type='table'")]
print('tables:', tables)
for t in tables:
    cols = [c[1] for c in db.execute(f'pragma table_info({t})')]
    textcols = [c for c in cols if any(k in c.lower() for k in ('text', 'content', 'body', 'message', 'data'))]
    for c in textcols[:2]:
        try:
            rows = db.execute(f"select {c} from {t}").fetchall()
        except Exception:
            continue
        for (blob,) in rows:
            if not isinstance(blob, str):
                continue
            for m in re.finditer(r'.{160}(?:pin|PIN|пин|ПИН).{160}', blob):
                s = m.group(0)
                if re.search(r'\d{4}', s):
                    print('---', t, c)
                    print(s.replace('\\n', ' ')[:330])
