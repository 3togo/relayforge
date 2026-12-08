# Native NetworkManager backend

`relayforge-service --native-networkmanager` is the Rust NetworkManager mode. It
uses the existing desktop D-Bus contract, does not construct the Python worker
and does not invoke `nmcli`. The packaged unit is `relayforge-native.service`.
The configuration must contain `BACKEND=networkmanager`; a mismatch fails before
activation. Native mode is opt-in through backend selection, and building or
staging it does not change host networking.

## Activation and upstream ownership

Start reloads the private native configuration and performs fresh radio checks.
For a shared adapter, NetworkManager must report a connected managed upstream;
Rust verifies its profile UUID, SSID, BSSID, frequency, kernel interface index,
MAC, PHY siblings and connected IPv4 routes. An AP subnet overlapping an existing
connected network is rejected.

The downstream profile is pinned to the existing upstream band/channel. It uses
WPA2/CCMP, explicitly disables PMF to avoid an unsupported WPA3/SAE transition
mode, applies the requested SSID/hidden/isolation settings and uses shared IPv4
with the configured gateway. NetworkManager owns DHCP, DNS and NAT. The saved
upstream profile is never edited or deactivated by ordinary Start.

Activation uses a private D-Bus connection pinned to NetworkManager's unique
owner. `AddAndActivateConnection2` receives `persist=volatile` and
`bind-activation=dbus-client`; the PSK is in the settings payload, marked
not-saved, and never appears in argv, logs, journals or staged files. A random
UUID and private ownership token identify the exact profile.

For same-radio AP+STA, Rust supports two downstream paths:

- When NetworkManager advertises the pinned downstream capability `0x7001`,
  RelayForge requests its child-interface extension. This is a provider-specific
  capability, not a standard NetworkManager guarantee.
- Otherwise Rust uses bounded `iw` operations to create a randomly named AP child
  with a locally administered MAC. It verifies the child identity, sets
  Managed/Autoconnect only on that child and restores AP mode on the same verified
  interface when necessary.

Dedicated Internet and hotspot adapters use `NM_SEPARATE_RADIOS=1` and avoid
virtual-interface creation. The desktop-guided transfer procedure is documented
separately in [two-adapter setup](desktop-adapter-setup.md).

## Journals, Stop and recovery

Before creating resources, the service writes a credential-free intent record
under `/run/relayforge`. The directory is service-owned mode `0700`, protected by
a lifetime lock. Journal writes are atomic and synced, use fd-relative no-follow
operations and validate every field. No journal value becomes an arbitrary
command or path.

Stop cancels startup through the service revision watch and waits for cleanup.
The private activation connection closes even if an activation reply is lost.
Recovery deletes a profile only after checking its UUID, profile ID, interface
name, AP mode and ownership token; a helper interface also needs the recorded
PHY, MAC and index. NetworkManager-owned children are left to NetworkManager.
Cleanup verifies both resources are absent before clearing the journal.
Uncertain cleanup returns failure and retains evidence.

Monitoring verifies the active connection and AP channel, then reports
authorized station MACs with observed IPv4 neighbors. Hostnames remain empty.
For a single-radio hotspot, an upstream change also triggers owned cleanup.
For a dedicated hotspot, upstream loss or roaming leaves the hotspot active.
A sharing disconnect triggers owned cleanup without automatic reconnection
or reactivation. SIGTERM requests cleanup. After process death, the
next service startup recovers the journal before exposing desktop methods. A
stale compatibility ownership record blocks native startup rather than being
adopted or removed.

## Explicit upstream band switching

Ordinary Start preserves the upstream. If the requested AP channel would require
reconnecting that upstream, native preflight refuses and asks the administrator
to reconnect explicitly before Start.

`SwitchBandAndReconnect` is an experimental management operation available in
both native modes. It requires the service flag `--allow-band-switch`, which is
absent from packaged units. Sharing must be stopped first. The controller uses
an existing saved profile and an explicitly selected same-SSID BSSID; it does
not call `Update`, `Save` or `GetSecrets`, and refuses profiles that pin a band,
BSSID or channel. A durable journal and provider/device/profile identity checks
guard restoration. See [band switching](native-band-switch.md) for phases,
cancellation and unresolved-recovery behavior.

## Mode boundaries

The bus name, object path, ten methods, three signals, Polkit subject and JSON
shapes remain unchanged. Status and client snapshots stay responsive while
NetworkManager work runs.

- `BACKEND=networkmanager` is required. Selecting `create_ap` returns an explicit
  configuration error; use the create_ap or compatibility service for it.
- There is no live migration between service implementations. Stop and verify
  cleanup before replacing a backend.
- `PrepareFirewall` returns true because NetworkManager performs shared-network
  firewall work during activation. RelayForge adds no firewalld workaround in
  this mode.
- Read-only diagnostics and demo modes remain available. The internal
  `--test-networkmanager` fixture uses a private bus, replayed radio data and a
  simulated manager; it cannot mutate system networking.

## Deployment

The Debian builder selects this backend with `--backend networkmanager` and emits
`relayforge-native.service` plus the matching D-Bus activation file. Configuration
can be initialized with `--init-config ... --backend networkmanager`; an existing
file is never changed by initialization.

Follow [native deployment](native-deployment.md) for image installation,
upgrade and rollback, and [live deployment](native-live-deployment.md) for
controlled host handover. Preserve the existing configuration and replaced
service, activation and policy files. Stop sharing and verify cleanup before
switching service implementations. Do not delete a pending journal to bypass an
ownership failure.

## Validation boundary

The offline NetworkManager fixture covers real D-Bus signatures and profile
contents, both child-interface paths, partial creation, activation failures and
timeouts, cancellation, upstream changes, subnet collisions, client signals,
manager restart, process death, reused identities and cleanup retry. Installed
VM checks cover idle package lifecycle, D-Bus/systemd activation and Polkit.

Those checks do not establish physical NetworkManager AP creation, every driver,
DHCP/DNS/NAT traffic, AP+STA concurrency or active-sharing upgrades. The dated
[NetworkManager evidence](evidence/offline/native-networkmanager-validation.md)
and [installed-system qualification](evidence/qualification/qualification-9526f6d-20261107.md)
must be read with their original source identities and limits. The physical
qualification recorded there exercises create_ap, not this backend.

## References

- [NetworkManager activation API](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.html)
- [Connection settings](https://networkmanager.dev/docs/api/latest/settings-connection.html)
- [Wireless settings](https://networkmanager.dev/docs/api/latest/settings-802-11-wireless.html)
- [Device API](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.Device.html)
