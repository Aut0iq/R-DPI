n = open('/mnt/f/Proto/src/nftsplit.rs').read()
old = '''pub fn setup_routing(tun: &str) -> std::io::Result<()> {
    let table = RT_TABLE.to_string();
    teardown_routing();
    let cmds: Vec<Vec<&str>> = vec![
        vec!["rule", "add", "fwmark", "0x71", "lookup", &table, "priority", "17100"],
        vec!["route", "replace", "default", "dev", tun, "table", &table],
        vec!["route", "replace", "prohibit", "default", "table", &table, "metric", "9999"],
    ];'''
new = '''pub fn setup_routing(tun: &str) -> std::io::Result<()> {
    let table = RT_TABLE.to_string();
    teardown_routing();
    let cmds: Vec<Vec<&str>> = vec![
        vec!["rule", "add", "fwmark", "0x71", "lookup", &table, "priority", "17100"],
        vec!["route", "replace", "default", "dev", tun, "table", &table],
        vec!["route", "replace", "prohibit", "default", "table", &table, "metric", "9999"],
        // Carrier route for the alias pool: the initial lookup must succeed
        // or the kernel fails the packet before the output chains even run.
        // DNAT and the mark re-route it for real afterwards.
        vec!["route", "replace", "100.127.0.0/16", "dev", tun],
    ];'''
assert old in n
n = n.replace(old, new)
open('/mnt/f/Proto/src/nftsplit.rs', 'w', newline='\n').write(n)
print('carrier route ok')
