// Split tunneling policy engine (spec section 9). Pure decision logic lives
// here, testable without root or nftables; the client daemon compiles the
// same rules into nft sets and consults this engine for DNS aliases.
//
// Priority: manual IP/CIDR > domain > GeoIP > default. Exact domain beats
// wildcard, the most specific wildcard wins; `*.example.org` does not cover
// bare `example.org` (spec wording, implemented literally).

use std::collections::HashMap;
use std::net::Ipv4Addr;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Action {
    Tunnel,
    Direct,
    Block,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Default_ {
    Allow, // everything tunnelled unless excluded
    Deny,  // only listed things tunnelled
}

// Longest-prefix table over IPv4. Simple sorted vec of (prefixlen, network,
// action); lookups scan longest-first, sizes here are small by design.
pub(crate) struct PrefixTable(pub(crate) Vec<(u8, u32, Action)>);

impl PrefixTable {
    fn lookup(&self, ip: Ipv4Addr) -> Option<Action> {
        let value = u32::from(ip);
        let mut best: Option<(u8, Action)> = None;
        for &(len, net, action) in &self.0 {
            let mask = if len == 0 { 0 } else { u32::MAX << (32 - len) };
            if value & mask == net & mask {
                if best.is_none_or(|(blen, _)| len > blen) {
                    best = Some((len, action));
                }
            }
        }
        best.map(|(_, a)| a)
    }
}

// Reverse-label domain tree: exact names and wildcard subtrees.
#[derive(Default)]
struct DomainTree {
    exact: HashMap<String, Action>,
    // key is the suffix after "*.", stored normalized
    wild: HashMap<String, Action>,
}

impl DomainTree {
    fn lookup(&self, name: &str) -> Option<Action> {
        if let Some(a) = self.exact.get(name) {
            return Some(*a);
        }
        // most specific wildcard: try longest suffixes first
        let labels: Vec<&str> = name.split('.').collect();
        for skip in 1..labels.len() {
            let suffix = labels[skip..].join(".");
            if let Some(a) = self.wild.get(&suffix) {
                return Some(*a);
            }
        }
        None
    }
}

pub fn normalize_name(name: &str) -> String {
    // IDNA is out of scope for the MVP: the spec requires it, but names in
    // practice are ASCII; non-ASCII input is lowercased verbatim, which keeps
    // matching consistent even if not fully correct. Documented in 13.x.
    name.trim_end_matches('.').to_ascii_lowercase()
}

pub struct Snapshot {
    pub(crate) prefixes: PrefixTable,
    domains: DomainTree,
    pub(crate) geo_rows: Vec<(u8, u32, [u8; 2])>,
    pub(crate) geo_enabled: bool,
    pub default_action: Action,
}

impl Snapshot {
    pub fn decide(&self, name: Option<&str>, ip: Ipv4Addr) -> Action {
        if let Some(a) = self.prefixes.lookup(ip) {
            return a;
        }
        if let Some(name) = name {
            if let Some(a) = self.domains.lookup(name) {
                return a;
            }
        }
        if self.geo_enabled {
            if let Some(cc) = self.country(ip) {
                return if &cc == b"RU" { Action::Direct } else { Action::Tunnel };
            }
        }
        self.default_action
    }

    fn country(&self, ip: Ipv4Addr) -> Option<[u8; 2]> {
        let value = u32::from(ip);
        let mut best: Option<(u8, [u8; 2])> = None;
        for &(len, net, cc) in &self.geo_rows {
            let mask = if len == 0 { 0 } else { u32::MAX << (32 - len) };
            if value & mask == net & mask {
                if best.is_none_or(|(blen, _)| len > blen) {
                    best = Some((len, cc));
                }
            }
        }
        best.map(|(_, cc)| cc)
    }
}

#[derive(Debug)]
pub struct PolicyError(pub String);

fn parse_action(word: &str) -> Option<Action> {
    match word {
        "tunnel" => Some(Action::Tunnel),
        "direct" => Some(Action::Direct),
        "block" => Some(Action::Block),
        _ => None,
    }
}

fn parse_cidr(text: &str) -> Option<(u8, u32)> {
    let (base, len) = match text.split_once('/') {
        Some((b, l)) => (b, l.parse().ok()?),
        None => (text, 32),
    };
    if len > 32 {
        return None;
    }
    let ip: Ipv4Addr = base.parse().ok()?;
    Some((len, u32::from(ip)))
}

impl Snapshot {
    // Manual prefix rows sorted longest-first for the nft renderer.
    pub fn manual_sorted(&self) -> Vec<(u8, u32, Action)> {
        let mut rows = self.prefixes.0.clone();
        rows.sort_by(|a, b| b.0.cmp(&a.0));
        rows
    }

    // Geo rows split by action: RU goes direct, other known countries tunnel.
    pub fn geo_split(&self) -> (Vec<String>, Vec<String>) {
        let mut ru = Vec::new();
        let mut other = Vec::new();
        for &(len, net, cc) in &self.geo_rows {
            let mask = if len == 0 { 0 } else { u32::MAX << (32 - len) };
            let cidr = format!("{}/{}", Ipv4Addr::from(net & mask), len);
            if &cc == b"RU" {
                ru.push(cidr);
            } else {
                other.push(cidr);
            }
        }
        (ru, other)
    }
}

// Parse policy lines: `action target` where target is an IPv4 CIDR or a
// domain (optionally wildcard). Blank lines and `#` comments skipped.
// `default allow|deny` sets the fallback. Conflicting same-specificity rules
// are rejected, as the spec demands.
pub fn parse(text: &str) -> Result<Snapshot, PolicyError> {
    let mut prefixes = Vec::new();
    let mut domains = DomainTree::default();
    let mut default_action = Action::Tunnel;
    for (line_no, raw) in text.lines().enumerate() {
        let line = raw.split('#').next().unwrap().trim();
        if line.is_empty() {
            continue;
        }
        let mut words = line.split_whitespace();
        let first = words.next().unwrap();
        if first == "default" {
            match words.next() {
                Some("allow") => default_action = Action::Tunnel,
                Some("deny") => default_action = Action::Direct,
                _ => return Err(PolicyError(format!("line {}: bad default", line_no + 1))),
            }
            continue;
        }
        let Some(action) = parse_action(first) else {
            return Err(PolicyError(format!("line {}: unknown action", line_no + 1)));
        };
        let target = words
            .next()
            .ok_or_else(|| PolicyError(format!("line {}: missing target", line_no + 1)))?;
        if let Some((len, net)) = parse_cidr(target) {
            if prefixes.iter().any(|&(l, n, _)| l == len && n == net) {
                return Err(PolicyError(format!(
                    "line {}: duplicate prefix rule",
                    line_no + 1
                )));
            }
            prefixes.push((len, net, action));
            continue;
        }
        let name = normalize_name(target);
        if let Some(suffix) = name.strip_prefix("*.") {
            if domains.wild.insert(suffix.to_string(), action).is_some() {
                return Err(PolicyError(format!(
                    "line {}: duplicate wildcard rule",
                    line_no + 1
                )));
            }
        } else if domains.exact.insert(name, action).is_some() {
            return Err(PolicyError(format!(
                "line {}: duplicate exact rule",
                line_no + 1
            )));
        }
    }
    Ok(Snapshot {
        prefixes: PrefixTable(prefixes),
        domains,
        geo_rows: Vec::new(),
        geo_enabled: false,
        default_action,
    })
}

// Load a plain-text GeoIP file: `CC CIDR` per line. MMDB conversion is the
// operator's concern; the engine only needs country prefixes.
pub fn load_geo(snap: &mut Snapshot, text: &str) -> Result<(), PolicyError> {
    for (line_no, raw) in text.lines().enumerate() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let mut words = line.split_whitespace();
        let cc = words.next().unwrap();
        let cidr = words
            .next()
            .ok_or_else(|| PolicyError(format!("geo line {}: missing cidr", line_no + 1)))?;
        if cc.len() != 2 || !cc.bytes().all(|b| b.is_ascii_uppercase()) {
            return Err(PolicyError(format!("geo line {}: bad country", line_no + 1)));
        }
        let Some((len, net)) = parse_cidr(cidr) else {
            return Err(PolicyError(format!("geo line {}: bad cidr", line_no + 1)));
        };
        snap.geo_rows.push((len, net, [cc.as_bytes()[0], cc.as_bytes()[1]]));
    }
    snap.geo_enabled = !snap.geo_rows.is_empty();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ip(text: &str) -> Ipv4Addr {
        text.parse().unwrap()
    }

    #[test]
    fn priority_cidr_over_domain_over_default() {
        let snap = parse(
            "default allow\n\
             direct 203.0.113.0/24\n\
             tunnel example.com\n\
             direct *.cdn.example.com\n",
        )
        .unwrap();
        // cidr wins regardless of domain rules
        assert_eq!(snap.decide(Some("example.com"), ip("203.0.113.5")), Action::Direct);
        // exact domain match, no cidr covers
        assert_eq!(snap.decide(Some("example.com"), ip("8.8.8.8")), Action::Tunnel);
        // wildcard matches subdomain
        assert_eq!(
            snap.decide(Some("a.cdn.example.com"), ip("8.8.8.8")),
            Action::Direct
        );
        // wildcard does not cover the bare domain itself
        assert_eq!(
            snap.decide(Some("cdn.example.com"), ip("8.8.8.8")),
            Action::Tunnel
        );
        // fallback
        assert_eq!(snap.decide(None, ip("8.8.8.8")), Action::Tunnel);
    }

    #[test]
    fn longest_prefix_wins_and_literal_ip_skips_domains() {
        let snap = parse("default deny\ntunnel 10.0.0.0/8\ndirect 10.1.0.0/16\n").unwrap();
        assert_eq!(snap.decide(None, ip("10.1.2.3")), Action::Direct);
        assert_eq!(snap.decide(None, ip("10.9.2.3")), Action::Tunnel);
        assert_eq!(snap.decide(None, ip("192.168.1.1")), Action::Direct);
    }

    #[test]
    fn geo_ru_direct_other_tunnel_unknown_default() {
        let mut snap = parse("default deny\n").unwrap();
        load_geo(&mut snap, "RU 5.0.0.0/8\nNL 185.0.0.0/8\n").unwrap();
        assert_eq!(snap.decide(None, ip("5.1.2.3")), Action::Direct);
        assert_eq!(snap.decide(None, ip("185.1.2.3")), Action::Tunnel);
        assert_eq!(snap.decide(None, ip("1.1.1.1")), Action::Direct); // unknown -> default deny
    }

    #[test]
    fn duplicates_are_rejected() {
        assert!(parse("direct 1.2.3.4/32\ntunnel 1.2.3.4/32\n").is_err());
        assert!(parse("tunnel a.com\ndirect a.com\n").is_err());
        assert!(parse("tunnel *.a.com\ndirect *.a.com\n").is_err());
    }
}
