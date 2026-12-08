# Native create_ap backend

`relayforge-service --native-create-ap --legacy-root /usr/lib/relayforge` is the
Rust-supervised create_ap mode. It preserves the ten desktop D-Bus methods,
three signals, authorization and JSON formats without constructing the Python
worker. The packaged unit is `relayforge-create-ap.service`, and configuration
must contain `BACKEND=create_ap`. A mismatch fails before activation. The
compatibility service remains available for the pinned Python/GLib engine.

## Startup policy

Every Start reloads native configuration and repeats live radio inspection. Rust
selects a permitted band/channel, applies the shared configuration/security
policy and runs driver and environment checks before launching a helper. The
ordinary path preserves the upstream: if the requested AP channel would require
an upstream reconnect, Start refuses and asks for an explicit reconnect. The
experimental `--allow-band-switch` flag enables a separate authorized
`SwitchBandAndReconnect` operation; it does not make ordinary Start reconnect.
See [band switching](native-band-switch.md).

Additional policy boundaries are explicit:

- `COUNTRY` is a read-only requirement that must match the radio's existing
  regulatory domain. RelayForge does not change country, load modules or override
  the parent MAC.
- Active firewalld refuses native scoped iptables setup for non-bridge sharing
  and leaves the firewall manager running. Existing-bridge mode acquires no local
  NAT/firewall lease.
- `SHARE_METHOD=bridge` is refused by default. `--allow-existing-bridge` permits
  only attachment of an owned virtual AP child to an administrator-owned bridge;
  it does not create a bridge or migrate the upstream. See
  [existing-bridge design](native-bridge-design.md).
- Driver-specific refusals happen before helper launch and are rechecked at the
  final daemon exec boundary. Unsupported vendor drivers are not silently
  substituted. See [driver security](native-driver-security-audit.md).

These checks establish policy and observed readiness, not universal driver or
physical-network support.

## Instance, daemons and credentials

Rust freezes configuration into a random mode-`0600` file under the private
`/run/relayforge` directory. Credentials appear only in that file, never in argv,
ownership JSON or returned helper diagnostics. The native `native/create_ap`
helper is an ELF payload in the root-owned installation tree; the Python
supervisor and worker are not required by this mode.

The supervisor writes a synced intent journal, launches a gated child in a
separate process group and records its PID, boot ID and kernel start time. An
anonymous pipe acknowledges execution. A supervisor crash before acknowledgement
cannot launch the networking helper. Helper output is bounded and retained as a
redacted journal tail on failure; arbitrary helper output is never returned in a
D-Bus reply.

Readiness requires the exact PID acknowledgement, a live child with the expected
executable and arguments, one owned recovery snapshot, the recorded AP interface
identity, the observed channel and an unchanged upstream SSID/BSSID/frequency.
The reported band comes from the observed channel, not the planned value.
Readiness has a deadline. See the [create_ap runtime reference](native-create-ap-runtime.md)
for daemon rendering, leases, device ownership and process identity.

## Clients, Stop and recovery

Client reports combine `iw` station observations with leases from that
instance's private dnsmasq directory. Status and client methods use Rust snapshots
and remain responsive while startup or cleanup runs.

Stop cancels pending startup and waits for owned cleanup. Signals target a pidfd
only after checking boot/start identity, user, executable and exact arguments;
a reused PID or changed command is never accepted. Graceful shutdown is followed
by bounded TERM/KILL escalation when necessary.

Recovery selects directories only under create_ap's fixed private runtime root
and only when the snapshot contains the exact random marker, owner PID, start
time and directory identity. It confirms owned snapshot removal before deleting
frozen configuration and the journal. Foreign snapshots are untouched. Missing
or changed owned evidence fails closed and remains available for a Stop retry;
there is no global orphan scan or adoption of another process's hotspot.

The native directory lifetime lock excludes concurrent supervisors. A pending
journal from either native backend blocks a service-mode change. Existing
compatibility ownership markers block native production startup. Monitoring
checks process identity, AP channel and upstream identity; unexpected exit or
drift triggers owned cleanup and a visible failure. SIGTERM performs cleanup, and
the unit's `ExecStopPost` runs journal-scoped recovery after process death.

[Suspend and resume](native-suspend.md) retains a previously authorized request
through logind sleep when the original NetworkManager upstream can be proven
stable. Dedicated-adapter operation requires manual Start after sleep.

## Desktop and mode boundaries

- The bus identity, methods, signals, Polkit actions and reply shapes are
  unchanged. Native failures publish one redacted `UserActionRequired` message
  per distinct error.
- `SetConfig` cannot change `BACKEND` while sharing is active, and the selected
  backend must match the fixed service invocation.
- `PrepareFirewall` returns true because firewall/environment policy is checked
  as part of native startup and the instance acquires its own scoped rules.
- `SwitchBandAndReconnect` requires `--allow-band-switch`, administrator
  management authorization and stopped sharing. Packaged units omit the flag.
- Existing-bridge mode requires `--allow-existing-bridge`; packaged units omit
  that flag too.

## Deployment

The Debian builder selects this backend with `--backend create_ap`. The base
package contains the service and native helper; the tray is a separate
exact-version companion. D-Bus activation can start the selected service without
enabling it at boot. Configuration can be initialized with
`--init-config ... --backend create_ap`; an existing file is never changed by
initialization.

Use [native deployment](native-deployment.md) for image installation, upgrade and
rollback, and [live deployment](native-live-deployment.md) for controlled host
handover. Preserve configuration and replaced unit, activation and policy files.
Stop sharing and verify cleanup before changing backends. Never remove a pending
journal merely to bypass an ownership failure.

## Validation boundary

Offline fixtures exercise process creation, execution gating, pidfds, signals,
cancellation, deadlines, output bounds, daemon/lease behavior, bridge and band
journals, recovery and the desktop client against a private bus. They do not by
themselves prove physical operation.

The dated
[create_ap evidence](evidence/offline/native-create-ap-validation.md) records the
original simulated scope. A later
[installed-system and physical qualification](evidence/qualification/qualification-9526f6d-20261107.md)
exercised native create_ap with a dedicated 2.4 GHz AP, Ethernet upstream, an
Android client, DHCP/DNS/TLS traffic and a measured suspend/manual restart. Its
limits remain limited to that source, adapter/client, mode and environment;
active-sharing upgrades, AP+STA, other drivers/bands and automatic restart were
not qualified. Read each report with its original source identity rather than
treating it as certification of later code.
