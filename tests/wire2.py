path = r'F:\Proto\src\lib.rs'
src = open(path, encoding='utf-8').read()
if 'tcpnode' not in src:
    src = src.replace('pub mod node;', 'pub mod node;\npub mod tcpnode;\nmod stream;')
open(path, 'w', encoding='utf-8', newline='\n').write(src)

path = r'F:\Proto\src\main.rs'
src = open(path, encoding='utf-8').read()
old_usage = 'proto x X_KEY LISTEN_IP:PORT TUN CLIENT_IPV4 [--reliable]\nproto c C_KEY R_IP:PORT TUN CLIENT_IPV4 [--reliable]";'
new_usage = 'proto x X_KEY LISTEN_IP:PORT TUN CLIENT_IPV4 [--reliable]\nproto c C_KEY R_IP:PORT TUN CLIENT_IPV4 [--reliable]\n\nproto r|x|c ... --tcp   use the TCP transport instead of UDP";'
src = src.replace(old_usage, new_usage)
src = src.replace('use rdpi::{node, session, tun};', 'use rdpi::{node, session, tcpnode, tun};')
print(open(path, encoding='utf-8').read()[:200])
open(path, 'w', encoding='utf-8', newline='\n').write(src)
print('wired')
