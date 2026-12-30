use std::fs::File;
use std::io;
use std::net::{Ipv4Addr, TcpStream, UdpSocket};
use std::os::fd::{BorrowedFd, OwnedFd};

use jni::JNIEnv;
use jni::objects::{JByteArray, JObject, JString};
use jni::sys::{jint, jlong, jlongArray};
use rdpi::{node::Client, session, tcpnode::{StreamClient, TcpCfg}, tun::Tun};
use rdpi::tun::{TUN_FD_READ, TUN_FD_WRITTEN};
use std::sync::atomic::Ordering;
use zeroize::Zeroizing;

fn duplicate(fd: jint) -> io::Result<OwnedFd> {
    // The VPN service keeps its ParcelFileDescriptors open until this call returns.
    unsafe { BorrowedFd::borrow_raw(fd) }.try_clone_to_owned()
}

#[unsafe(no_mangle)]
pub extern "system" fn Java_app_rdpi_NativeClient_run(
    mut env: JNIEnv,
    receiver: JObject,
    tun: jint,
    transport: jint,
    cancel: jint,
    address: jint,
    key: JByteArray,
    tcp: jint,
    sni: JString,
) -> jint {
    if tun < 0 || transport < 0 || cancel < 0 {
        return -1;
    }
    let Ok(raw) = env.convert_byte_array(&key) else {
        return -1;
    };
    let raw = Zeroizing::new(raw);
    let Ok(keys) = session::decode(b'c', &raw) else {
        return -1;
    };
    let (Ok(tun), Ok(socket)) = (duplicate(tun), duplicate(transport)) else {
        return -1;
    };
    let Ok(tun) = Tun::attached(File::from(tun), Ipv4Addr::from(address as u32)) else {
        return -1;
    };
    let cfg = match env.get_string(&sni) {
        Ok(s) if !s.is_empty() => TcpCfg { tls: Some(s.into()), cover: None },
        _ => TcpCfg::default(),
    };
    let result = if tcp != 0 {
        StreamClient::new(keys, cfg).run_once(TcpStream::from(socket), &tun, Some(cancel), || {
            let _ = env.call_method(&receiver, "onReady", "()V", &[]);
        })
    } else {
        Client::new(tun, keys, false).run_once(&UdpSocket::from(socket), Some(cancel), || {
            let _ = env.call_method(&receiver, "onReady", "()V", &[]);
        }, None, None)
    };
    match result {
        Err(e) if e.kind() == io::ErrorKind::Interrupted => 0,
        Err(e) if e.kind() == io::ErrorKind::TimedOut => 1,
        Ok(()) => 2,
        Err(_) => 3,
    }
}

#[unsafe(no_mangle)]
pub extern "system" fn Java_app_rdpi_NativeClient_uploadTotals(
    env: JNIEnv,
    _obj: JObject,
) -> jlongArray {
    let totals = rdpi::android_upload_totals();
    let Ok(result) = env.new_long_array(totals.len() as jint) else {
        return std::ptr::null_mut();
    };
    if env.set_long_array_region(&result, 0, &totals).is_err() {
        return std::ptr::null_mut();
    }
    result.into_raw()
}

#[unsafe(no_mangle)]
pub extern "system" fn Java_app_rdpi_NativeClient_tunRead(_env: JNIEnv, _obj: JObject) -> jlong {
    TUN_FD_READ.load(Ordering::Relaxed) as jlong
}

#[unsafe(no_mangle)]
pub extern "system" fn Java_app_rdpi_NativeClient_tunWritten(_env: JNIEnv, _obj: JObject) -> jlong {
    TUN_FD_WRITTEN.load(Ordering::Relaxed) as jlong
}
