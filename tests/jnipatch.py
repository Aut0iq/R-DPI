src = open('/mnt/f/Proto/android/native/src/lib.rs').read()

src = src.replace('use jni::objects::{JByteArray, JObject};', 'use jni::objects::{JByteArray, JObject, JString};')
src = src.replace('use rdpi::{node::Client, session, tcpnode::StreamClient, tun::Tun};', 'use rdpi::{node::Client, session, tcpnode::{StreamClient, TcpCfg}, tun::Tun};')

src = src.replace('''    key: JByteArray,
    tcp: jint,
) -> jint {''', '''    key: JByteArray,
    tcp: jint,
    sni: JString,
) -> jint {''')

src = src.replace('''    let result = if tcp != 0 {
        StreamClient::new(keys).run_once(TcpStream::from(socket), &tun, Some(cancel), || {
            let _ = env.call_method(&receiver, "onReady", "()V", &[]);
        })''', '''    let cfg = match env.get_string(&sni) {
        Ok(s) if !s.is_empty() => TcpCfg { tls: Some(s.into()), cover: None },
        _ => TcpCfg::default(),
    };
    let result = if tcp != 0 {
        StreamClient::new(keys, cfg).run_once(TcpStream::from(socket), &tun, Some(cancel), || {
            let _ = env.call_method(&receiver, "onReady", "()V", &[]);
        })''')

open('/mnt/f/Proto/android/native/src/lib.rs','w').write(src)
print('jni ok')
