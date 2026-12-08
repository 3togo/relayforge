# Native feature policy

RelayForge keeps ordinary sharing non-disruptive to the existing upstream and
requires explicit administrator opt-in for operations that reassociate Wi-Fi or
attach to administrator-owned network infrastructure. This page records current
policy; implementation details live in the linked mode and transaction guides.

## Defaults

- Ordinary Start preserves the connected upstream. A requested AP channel that
  would require moving that upstream is refused before backend activation.
- Native create_ap creates an owned AP interface and owns only its daemons,
  marked firewall rules, forwarding leases and recovery records.
- Native NetworkManager creates a volatile downstream profile and does not edit
  or deactivate the saved upstream profile.
- `COUNTRY` is a read-only requirement, not a request to change regulatory policy.
- Active firewalld refuses new native create_ap scoped-iptables setup. RelayForge
  does not disable or reconfigure the firewall manager.
- Existing compatibility ownership records are never adopted by native mode.
  Stop and clean up the previous backend before changing service implementations.
- Unknown or externally changed cleanup state remains visible and blocks a false
  success or blind retry.

## Explicit opt-ins

| Operation | Opt-in | Preconditions | Scope |
| --- | --- | --- | --- |
| Upstream band switch | Append `--allow-band-switch` to a native service command | `.manage` authorization, stopped sharing, connected infrastructure profile, no pinned band/BSSID/channel | Existing saved profile and a selected same-SSID BSSID only; no profile edit or secret request |
| Existing-bridge sharing | Append `--allow-existing-bridge` to native create_ap | Active administrator bridge with fixed MAC, separate Wi-Fi parent, `NO_VIRT=0`, owned virtual AP child | Attach/detach only the owned child; no bridge creation/deletion or upstream migration |

Both flags are absent from packaged units. Removing a flag later does not bypass
pending recovery: journals are resolved before new startup regardless of current
opt-in state. `GetCapabilities` reports whether each feature is enabled and the
current preflight blockers.

## Security policy

Native security modes are explicit and never silently weakened:

| Configuration | Native result |
| --- | --- |
| `WPA_VERSION=1` | WPA1-Personal with CCMP; raw PSK permitted |
| `WPA_VERSION=2` | WPA2-Personal with CCMP; raw PSK permitted |
| `WPA_VERSION=3` | WPA2/WPA3 transition with PSK plus SAE and PMF; raw PSK refused because SAE needs a passphrase |

There is no automatic open-network, WEP, TKIP or WPA downgrade. Capability output
describes configured policy, not hostapd build support or negotiated client
security. Native NetworkManager retains its WPA2/shared-profile contract and
explicitly disables PMF transition behavior.

## Driver and radio boundaries

- Standard cfg80211/nl80211 drivers still require observed AP mode, channel and
  interface-combination support.
- `brcmfmac` virtual interfaces are refused; a dedicated adapter with `NO_VIRT=1`
  and a separate upstream is the supported configuration boundary.
- Exact legacy modules `8192cu`, `8192ce`, `8192du`, `8192de`, `8723as`, `8723au`
  and `8723ae` are refused rather than silently selecting `rtl871xdrv`.
- A `rtl` module whose next character is a digit cannot silently rewrite WPA1 to
  WPA2; select WPA2 explicitly.
- Disabled, passive, no-IR, DFS and unknown channels are excluded from native AP
  planning. Six-Ghertz operation is outside the current desktop contract.
- Driver checks run before helper launch and again at final daemon exec. They do
  not atomically exclude another administrator's concurrent changes.

See [driver security](native-driver-security-audit.md) and
[radio inspection](native-radio.md).

## Administrator-owned changes

The following are not implicit hotspot side effects and remain unsupported or
administrator-provisioned:

- changing regulatory country or another radio's domain;
- parent-MAC overrides, global sysctls or kernel-module loading such as PPTP NAT;
- native firewalld mutation, zone moves or permanent firewall policy;
- bridge creation/deletion, upstream migration, STP/forward-delay/VLAN/netfilter
  changes or moving upstream addresses/routes;
- editing a saved NetworkManager profile to pin a temporary band/BSSID/channel;
- adopting foreign hotspots, interfaces, profiles, bridges or ownership journals.

A future implementation of any of these needs its own explicit opt-in,
write-ahead ownership record, restore model and isolated system/hardware
qualification.

## Related contracts

- [Band switching](native-band-switch.md) — bounded same-SSID BSSID reassociation
  and durable restoration phases.
- [Existing bridge](native-bridge-design.md) — owned-child attachment and cleanup
  without taking ownership of the bridge.
- [Regulatory and firewall policy](native-regulatory-firewall-policy.md) —
  read-only country proof, scoped iptables and firewalld refusal.
- [create_ap runtime](native-create-ap-runtime.md) — process, daemon, network and
  recovery implementation.
- [Feature parity matrix](feature-parity-matrix.md) — native, retained and open
  behavior against the pinned reference.
