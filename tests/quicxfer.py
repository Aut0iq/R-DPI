"""quicxfer.py — minimal QUIC throughput probe.
server: quicxfer.py server 0.0.0.0 PORT
client: quicxfer.py client HOST PORT [megabytes]
"""
import asyncio, ssl, sys, time, tempfile, os

from aioquic.asyncio import QuicConnectionProtocol, serve, connect
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import StreamDataReceived, HandshakeCompleted

CHUNK = bytes(65536)

def make_cert(path):
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    import datetime
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test.local")])
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(1)
            .not_valid_before(datetime.datetime.utcnow())
            .not_valid_after(datetime.datetime.utcnow() + datetime.timedelta(days=2))
            .sign(key, hashes.SHA256()))
    open(path + ".key", "wb").write(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption()))
    open(path + ".crt", "wb").write(cert.public_bytes(serialization.Encoding.PEM))

class BlastServer(QuicConnectionProtocol):
    def quic_event_received(self, event):
        if isinstance(event, StreamDataReceived) and event.data.startswith(b"go"):
            asyncio.ensure_future(self.blast(event.stream_id))

    async def blast(self, sid):
        total = 14 * 1024 * 1024
        sent = 0
        while sent < total:
            end = sent + len(CHUNK) >= total
            self._quic.send_stream_data(sid, CHUNK, end_stream=end)
            sent += len(CHUNK)
            self.transmit()
            await asyncio.sleep(0.002)
        await asyncio.sleep(3)
        self._quic.close()
        self.transmit()

class BlastClient(QuicConnectionProtocol):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.received = 0
        self.first = None
        self.last = None
        self.done = asyncio.Event()

    def quic_event_received(self, event):
        if isinstance(event, HandshakeCompleted):
            sid = self._quic.get_next_available_stream_id()
            self._quic.send_stream_data(sid, b"go", end_stream=True)
            self.transmit()
        elif isinstance(event, StreamDataReceived):
            now = time.monotonic()
            if self.first is None:
                self.first = now
            self.received += len(event.data)
            self.last = now
            if event.end_stream:
                self.done.set()

async def run_server(host, port):
    tmp = tempfile.mkdtemp()
    make_cert(os.path.join(tmp, "t"))
    cfg = QuicConfiguration(is_client=False, alpn_protocols=["blast"])
    cfg.load_cert_chain(os.path.join(tmp, "t.crt"), os.path.join(tmp, "t.key"))
    await serve(host, port, configuration=cfg, create_protocol=BlastServer)
    print("server ready", flush=True)
    await asyncio.Future()

async def run_client(host, port):
    cfg = QuicConfiguration(is_client=True, alpn_protocols=["blast"])
    cfg.verify_mode = ssl.CERT_NONE
    proto = None
    async with connect(host, port, configuration=cfg, create_protocol=BlastClient, wait_connected=True) as proto:
        try:
            await asyncio.wait_for(proto.done.wait(), timeout=90)
        except asyncio.TimeoutError:
            pass
        if proto.first is None or proto.received == 0:
            print("NO-DATA received")
            return
        dur = (proto.last - proto.first) or 1e-9
        mbps = proto.received * 8 / dur / 1e6
        print(f"QUIC: {proto.received/1048576:.1f} MiB in {dur:.1f}s = {mbps:.2f} Mbps", flush=True)

if __name__ == "__main__":
    if sys.argv[1] == "server":
        asyncio.run(run_server(sys.argv[2], int(sys.argv[3])))
    else:
        asyncio.run(run_client(sys.argv[2], int(sys.argv[3])))
