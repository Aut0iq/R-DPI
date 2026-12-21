// nftables compiler for split tunneling (spec section 9, "Применение").
// The daemon renders the policy snapshot into one transactional ruleset and
// maintains dynamic alias map elements as DNS answers allocate them.
// Syntax verified against a live nftables in netns (tests/nftsyntax.sh).
//
// Layout, all inside `table ip rdpi_c`:
//   chain classify (filter output at mangle priority, runs before NAT):
//     repin ct mark, stop reclassifying decided flows, block DNS bypass,
//     then first-match classification in spec priority order: aliases via
//     the dynamic map, the tunnel inside service, manual prefixes sorted
//     longest-first with terminal returns, geo sets, default.
//   chain natout (nat output): DNAT alias -> real; conntrack reverses it
//     and pins NAT per flow, so only marks need pinning via ct mark.
// Marks: 0x71 tunnel (policy-routed into the tun table), 0x72 direct.
// Blocked traffic is rejected in classify and never gets a mark.

use std::io::Write;
use std::net::Ipv4Addr;
use std::process::{Command, Stdio};

use crate::policy::Action;

pub const MARK_TUNNEL: u32 = 0x71;
pub const MARK_DIRECT: u32 = 0x72;
pub const RT_TABLE: u32 = 171;

fn mark_of(action: Action) -> u32 {
    match action {
        Action::Tunnel => MARK_TUNNEL,
        Action::Direct => MARK_DIRECT,
        Action::Block => 0x73,
    }
}

pub struct SnapshotRender {
    pub manual: Vec<(u8, u32, Action)>,
    pub geo_ru: Vec<String>,
    pub geo_other: Vec<String>,
    pub default_action: Action,
}

// Render the static part: everything except dynamic alias elements.
pub fn render(snap: &SnapshotRender) -> String {
    let mut out = String::new();
    out.push_str("table ip rdpi_c {\n");
    out.push_str("  map alias_real { type ipv4_addr : ipv4_addr; }\n");
    out.push_str("  map alias_act { type ipv4_addr : mark; }\n");
    if !snap.geo_ru.is_empty() {
        out.push_str("  set geo_ru { type ipv4_addr; flags interval; elements = { ");
        out.push_str(&snap.geo_ru.join(", "));
        out.push_str(" } }\n");
    }
    if !snap.geo_other.is_empty() {
        out.push_str("  set geo_other { type ipv4_addr; flags interval; elements = { ");
        out.push_str(&snap.geo_other.join(", "));
        out.push_str(" } }\n");
    }
    out.push_str("  chain classify {\n");
    out.push_str("    type filter hook output priority mangle; policy accept;\n");
    out.push_str("    meta mark != 0 return\n");
    out.push_str("    meta mark set ct mark\n");
    out.push_str("    ct mark != 0 return\n");
    // DNS bypass protection: nothing on UDP/TCP 53|853 leaves except toward
    // the local stub and the tunnel inside resolver.
    out.push_str("    meta l4proto { udp, tcp } th dport { 53, 853 } ip daddr != { 127.0.0.0/8, 10.77.0.1 } reject\n");
    // aliases carry their decision in the dynamic map
    out.push_str("    meta mark set ip daddr map @alias_act\n");
    out.push_str("    meta mark 0x73 reject\n");
    out.push_str("    meta mark != 0 ct mark set meta mark return\n");
    // the tunnel inside resolver is always tunnelled, whatever the default is
    out.push_str("    ip daddr 10.77.0.1 meta mark set 0x71 ct mark set 0x71 return\n");
    // manual prefix rules, longest first; terminal returns give exact
    // longest-prefix semantics for these small user lists
    for (len, net, action) in &snap.manual {
        let mark = mark_of(*action);
        match *action {
            Action::Block => {
                out.push_str(&format!(
                    "    ip daddr {}/{} reject\n",
                    Ipv4Addr::from(*net),
                    len
                ));
            }
            _ => {
                out.push_str(&format!(
                    "    ip daddr {}/{} meta mark set 0x{:x} ct mark set 0x{:x} return\n",
                    Ipv4Addr::from(*net),
                    len,
                    mark,
                    mark
                ));
            }
        }
    }
    if !snap.geo_ru.is_empty() {
        out.push_str("    ip daddr @geo_ru meta mark set 0x72 ct mark set 0x72 return\n");
    }
    if !snap.geo_other.is_empty() {
        out.push_str("    ip daddr @geo_other meta mark set 0x71 ct mark set 0x71 return\n");
    }
    match snap.default_action {
        Action::Block => out.push_str("    reject\n"),
        other => {
            let mark = mark_of(other);
            out.push_str(&format!(
                "    meta mark set 0x{:x} ct mark set 0x{:x}\n",
                mark, mark
            ));
        }
    }
    out.push_str("  }\n");
    out.push_str("  chain natout {\n");
    out.push_str("    type nat hook output priority dstnat; policy accept;\n");
    out.push_str("    dnat ip to ip daddr map @alias_real\n");
    out.push_str("  }\n");
    // Locally originated packets pin their source at connect()-time lookup,
    // when the alias still routes into the tun. After DNAT re-routes a direct
    // flow to the physical interface the tunnel source would be wrong, so
    // exactly those packets get masqueraded back to the egress address.
    out.push_str("  chain srcnat {\n");
    out.push_str("    type nat hook postrouting priority srcnat; policy accept;\n");
    out.push_str("    meta mark 0x72 ip saddr 10.77.0.2 masquerade\n");
    out.push_str("  }\n");
    out.push_str("}\n");
    out
}

// Apply a full ruleset transactionally: create-or-replace the whole table.
pub fn apply(ruleset: &str) -> std::io::Result<()> {
    let mut script = String::from("table ip rdpi_c {}\ndelete table ip rdpi_c\n");
    script.push_str(ruleset);
    run_nft(&script)
}

// Merge dynamic alias elements into the live table.
pub fn add_alias_elements(entries: &[(Ipv4Addr, Ipv4Addr, Action)]) -> std::io::Result<()> {
    if entries.is_empty() { return Ok(()); }
    run_nft(&alias_script(entries))
}

pub fn alias_script(entries: &[(Ipv4Addr, Ipv4Addr, Action)]) -> String {
    if entries.is_empty() {
        return String::new();
    }
    let real: Vec<String> = entries
        .iter()
        .map(|(a, r, _)| format!("{a} : {r}"))
        .collect();
    let act: Vec<String> = entries
        .iter()
        .map(|(a, _, act)| format!("{a} : 0x{:x}", mark_of(*act)))
        .collect();
    format!(
        "add element ip rdpi_c alias_real {{ {} }}\nadd element ip rdpi_c alias_act {{ {} }}\n",
        real.join(", "),
        act.join(", ")
    )
}

pub fn run_script(script: &str) -> std::io::Result<()> {
    run_nft(script)
}

fn run_nft(script: &str) -> std::io::Result<()> {
    let mut child = Command::new("nft")
        .args(["-f", "-"])
        .stdin(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()?;
    child
        .stdin
        .as_mut()
        .unwrap()
        .write_all(script.as_bytes())?;
    let out = child.wait_with_output()?;
    if out.status.success() {
        Ok(())
    } else {
        Err(std::io::Error::other(format!(
            "nft: {}",
            String::from_utf8_lossy(&out.stderr)
        )))
    }
}

// Policy routing: tunnel-marked packets consult table 171, which defaults
// into the tunnel device with a prohibiting fallback, so a dead tunnel never
// falls back into the main table.
pub fn setup_routing(tun: &str) -> std::io::Result<()> {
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
    ];
    for args in cmds {
        let status = Command::new("ip").args(&args).status()?;
        if !status.success() {
            return Err(std::io::Error::other(format!("ip {:?} failed", args)));
        }
    }
    Ok(())
}

pub fn teardown_routing() {
    let table = RT_TABLE.to_string();
    let _ = Command::new("ip")
        .args(["rule", "del", "fwmark", "0x71", "lookup", &table, "priority", "17100"])
        .status();
}
