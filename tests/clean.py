path = r'F:\Proto\src\tcpnode.rs'
src = open(path, encoding='utf-8').read()
src = src.replace('''fn closed() -> io::Error {
    io::Error::new(io::ErrorKind::ConnectionAborted, "tcp circuit closed")
}

''', '')
src = src.replace('''pub struct StreamClient {
    keys: Keys,
    client_ip: bool,
}''', '''pub struct StreamClient {
    keys: Keys,
}''')
src = src.replace('''        Self {
            keys,
            client_ip: true,
        }''', '''        Self { keys }''')
open(path, 'w', encoding='utf-8', newline='\n').write(src)

path = r'F:\Proto\src\stream.rs'
src = open(path, encoding='utf-8').read()
src = src.replace('''    pub fn peer(&self) -> io::Result<std::net::SocketAddr> {
        self.stream.peer_addr()
    }

''', '')
open(path, 'w', encoding='utf-8', newline='\n').write(src)
print('cleaned')
