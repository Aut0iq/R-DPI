import sqlite3
db = sqlite3.connect(r'C:\Users\AUT0IQ\AppData\Roaming\devin\cli\sessions.db')
tables = [r[0] for r in db.execute("select name from sqlite_master where type='table'")]
print('tables:', tables)
for t in tables:
    cols = [c[1] for c in db.execute('PRAGMA table_info(' + t + ')')]
    print(t, cols)
