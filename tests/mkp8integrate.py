t = open('/mnt/f/Proto/src/node.rs').read()

# --- Split state struct + impl, placed before Client ---
old = '''pub struct Client {
    device: Device,
    keys: Keys,
}'''
new = '''// Split tunneling state living across reconnects: the policy snapshot, the
// alias pool and the file mtimes for reload-free updates (spec section 9,
// "Обновление без перезапуска" — here by mtime watch, no signals needed).
pub struct Split {
    snap: crate::policy::Snapshot,
    pool: crate::dns::AliasPool,
    policy_path: std::path::PathBuf,
    geo_path: Option<std::path::PathBuf>,
    mtime: Option<std::time::SystemTime>,
}

impl Split {
    pub fn load(
        policy: &std::path::Path,
        geo: Option<&std::path::Path>,
        tun_name: &str,
    ) -> io::Result<Self> {
        let text = std::fs::read_to_string(policy)?;
        let mut snap = crate::policy::parse(&text).map_err(|e| io::Error::other(e.0))?;
        if let Some(g) = geo {
            let gtext = std::fs::read_to_string(g)?;
            crate::policy::load_geo(&mut snap, &gtext).map_err(|e| io::Error::other(e.0))?;
        }
        crate::nftsplit::setup_routing(tun_name)?;
        let render = crate::nftsplit::SnapshotRender {
            manual: snap.manual_sorted(),
            geo_ru: snap.geo_split().0,
            geo_other: snap.geo_split().1,
            default_action: snap.default_action,
        };
        crate::nftsplit::apply(&crate::nftsplit::render(&render))?;
        let mtime = std::fs::metadata(policy).and_then(|m| m.modified()).ok();
        eprintln!("split tunneling active: policy {}", policy.display());
        Ok(Self {
            snap,
            pool: crate::dns::AliasPool::new(std::net::Ipv4Addr::new(100, 127, 0, 0), 65536),
            policy_path: policy.to_path_buf(),
            geo_path: geo.map(|p| p.to_path_buf()),
            mtime,
        })
    }

    // Rewrite the resolver answer for the application: aliases for A, empty
    // for AAAA, SERVFAIL when control is impossible. nftables elements are
    // installed BEFORE the answer leaves, in the order the spec demands.
    fn process_response(&mut self, query: &[u8], response: &[u8]) -> Vec<u8> {
        let qtype = crate::dns::question_type(query);
        if qtype == Some(28) {
            // AAAA: aliasing is IPv4-only in this MVP, so the honest answer is
            // empty — the application retries A and lands in the policy plane
            // instead of slipping past it over v6.
            if let Some(empty) = crate::dns::empty_answer(response) {
                return empty;
            }
            return response.to_vec();
        }
        if qtype != Some(1) {
            return response.to_vec();
        }
        let Some(name) = crate::dns::question_name(query) else {
            return response.to_vec();
        };
        let mut wire = response.to_vec();
        let now = Instant::now();
        let Some(pairs) = crate::dns::rewrite_answers(&mut wire, &name, &mut self.pool, now) else {
            return crate::dns::servfail(response).unwrap_or_else(|| response.to_vec());
        };
        if pairs.is_empty() {
            return wire;
        }
        let entries: Vec<(std::net::Ipv4Addr, std::net::Ipv4Addr, crate::policy::Action)> = pairs
            .iter()
            .map(|(alias, real, _ttl)| {
                let action = self.snap.decide(Some(&name), *real);
                (*alias, *real, action)
            })
            .collect();
        if let Err(e) = crate::nftsplit::add_alias_elements(&entries) {
            eprintln!("split: alias elements rejected by nftables: {e}");
            return crate::dns::servfail(response).unwrap_or_else(|| response.to_vec());
        }
        wire
    }

    // Periodic upkeep: expire dead aliases out of the nft maps, reload the
    // policy when its file changed. Cheap enough to run every loop tick.
    fn upkeep(&mut self) {
        let expired = self.pool.sweep(Instant::now());
        if !expired.is_empty() {
            let script = format!(
                "delete element ip rdpi_c alias_real {{ {} }}\ndelete element ip rdpi_c alias_act {{ {} }}\n",
                expired.iter().map(|a| a.to_string()).collect::<Vec<_>>().join(", "),
                expired.iter().map(|a| a.to_string()).collect::<Vec<_>>().join(", "),
            );
            // deletion of already-gone elements is not fatal
            let _ = crate::nftsplit::run_script(&script);
        }
        let now_mtime = std::fs::metadata(&self.policy_path)
            .and_then(|m| m.modified())
            .ok();
        if now_mtime.is_some() && now_mtime != self.mtime {
            self.mtime = now_mtime;
            let _ = self.reload();
        }
    }

    fn reload(&mut self) -> io::Result<()> {
        let text = std::fs::read_to_string(&self.policy_path)?;
        let mut snap = crate::policy::parse(&text).map_err(|e| io::Error::other(e.0))?;
        if let Some(g) = &self.geo_path {
            if let Ok(gtext) = std::fs::read_to_string(g) {
                let _ = crate::policy::load_geo(&mut snap, &gtext);
            }
        }
        let render = crate::nftsplit::SnapshotRender {
            manual: snap.manual_sorted(),
            geo_ru: snap.geo_split().0,
            geo_other: snap.geo_split().1,
            default_action: snap.default_action,
        };
        crate::nftsplit::apply(&crate::nftsplit::render(&render))?;
        // the rebuild wiped dynamic elements: re-decide and re-install every
        // live binding, as the spec's snapshot procedure requires
        let entries: Vec<(std::net::Ipv4Addr, std::net::Ipv4Addr, crate::policy::Action)> = self
            .pool
            .entries()
            .map(|(alias, b)| {
                let action = snap.decide(Some(&b.name), b.real);
                (alias, b.real, action)
            })
            .collect();
        crate::nftsplit::add_alias_elements(&entries)?;
        self.snap = snap;
        eprintln!("split: policy reloaded");
        Ok(())
    }
}

pub struct Client {
    device: Device,
    keys: Keys,
}'''
assert old in t, 'client struct anchor'
t = t.replace(old, new)
open('/mnt/f/Proto/src/node.rs', 'w', newline='\n').write(t)
print('split struct ok')
