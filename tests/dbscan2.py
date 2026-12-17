import sqlite3
db = sqlite3.connect(r'C:\Users\AUT0IQ\AppData\Roaming\devin\cli\sessions.db')
hits = []
for row in db.execute('select chat_message from message_nodes'):
    msg = row[0] or ''
    for kw in ('storepass', 'keytool', 'ks-pass'):
        if kw in msg:
            idx = msg.find(kw)
            hits.append(msg[max(0,idx-120):idx+250].replace(chr(10),' | '))
            break
print(len(hits), 'hits')
seen = set()
for h in hits[:400]:
    if h not in seen:
        seen.add(h)
        print('---', h[:330])
