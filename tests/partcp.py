import socket, threading, time
results = [0.0]*4
def worker(i):
    try:
        s = socket.create_connection(('2.26.142.242', 41099), timeout=8)
        s.sendall(b'GET /f HTTP/1.0\r\n\r\n')
        total = 0
        start = None
        end = time.time() + 9
        while time.time() < end:
            d = s.recv(65536)
            if not d: break
            if start is None:
                # skip headers
                p = d.find(b'\r\n\r\n')
                if p >= 0:
                    start = time.time()
                    total = len(d) - p - 4
            else:
                total += len(d)
        if start:
            results[i] = total / (time.time() - start)
        s.close()
    except Exception as e:
        print(i, 'err', e)
ts = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
[t.start() for t in ts]
[t.join() for t in ts]
print('per-flow:', [round(r) for r in results])
print('parallel-4-sum: %.0f B/s = %.1f Mbit/s' % (sum(results), sum(results)*8/1e6))
