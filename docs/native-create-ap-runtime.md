# Native create_ap runtime reference

This document describes the current Rust runtime behind
`relayforge-service --native-create-ap`. It consolidates the instance,
recovery, daemon, firewall, network-state, device-ownership and startup-radio
contracts into one operational reference. The source code, not an older
extraction note or generated Bash adapter, is authoritative.

The runtime preserves the desktop D-Bus methods, signals, authorization and
JSON formats. It does not introduce a public command-line interface for
create_ap. See [native create_ap backend](native-create-ap.md) for service and
packaging behavior, [native feature policy](native-feature-policy.md) for
opt-ins, [existing-bridge design](native-bridge-design.md) for the bridge
boundary, [regulatory and firewall policy](native-regulatory-firewall-policy.md)
for administrator policy, and [suspend and resume](native-suspend.md) for sleep
coordination.

## Scope and invariants

Native create_ap supports:

- **NAT sharing:** an owned AP, optional dnsmasq DNS/DHCP, scoped iptables
  rules and a shared IPv4 forwarding lease.
- **No local sharing (`SHARE_METHOD=none`):** an owned AP without NAT or a
  forwarding lease; local DNS/DHCP rules and dnsmasq remain possible when
  enabled.
- **Existing-bridge sharing:** only with `--allow-existing-bridge`, an owned
  virtual AP child, and an already existing administrator bridge. This mode
  acquires no local address, DHCP, NAT or forwarding lease and never creates or
  deletes the bridge.

Ordinary Start never reconnects or switches the upstream. A requested plan that
would require a different upstream channel is refused. The separate,
authorized band-switch operation is outside this runtime's Start path.

The central invariants are:

1. **Freeze before mutation.** Radio, security, interface, sharing and daemon
   plans are validated and durably recorded before the corresponding mutation.
2. **Prove ownership, not names alone.** Processes, directories, files,
   interfaces, NetworkManager devices, firewall rules and bridge membership
   are bound to recorded identities. A matching PID, filename or SSID is not
   sufficient.
3. **Journal before change; verify before retirement.** A failed or lost reply
   leaves evidence for an idempotent Stop retry. Network resources are not
   declared clean until their absence or restoration is observed.
4. **Fail closed on foreign or ambiguous state.** Unknown files, replaced
   directories, changed identities, malformed observations and unverified
   query results block success and are preserved for review.
5. **No implicit administrator repair.** The runtime does not reconnect Wi-Fi,
   change regulatory country, disable firewalld, install accounts or modules,
   edit NetworkManager configuration, flush firewall policy, or adopt another
   process's hotspot.
6. **Bounded, structured execution.** External utilities receive argument
   vectors, not shell command strings. Mutating network/firewall commands and
   daemon execution use a minimal environment; read-only inspection pins its
   locale. Reads, output, process lifetimes and transactions have limits.

Production runtime actions require root and are confined to fixed private
paths. Fixture modes require an ordinary user and private simulated state;
missing fixture data never falls back to a live kernel, bus or firewall tool.

## Lifecycle and frozen plan

### Supervisor and execution gates

The outer service first performs live radio preflight, driver/security policy,
regulatory/firewall policy and, when selected, existing-bridge preflight. It
then creates a random 32-hex instance token and writes a synced, credential-free
ownership journal under `/run/relayforge`. The journal records the parent,
trusted helper and runner paths, band, channel, optional bridge mode and the
child's kernel birth identity.

The frozen configuration is a separate mode-0600 file,
`create-ap-TOKEN.conf`, in the same private root. It contains the effective
configuration and explicit credential; the historical factory-password default
is not accepted as a substitute. The selected band and channel replace the
requested `auto`/`default` values. Credentials are not put in argv, ownership
JSON, firewall state or public diagnostics.

The supervisor spawns `--create-ap-exec` in a new process group. That gate waits
for a one-byte anonymous-pipe acknowledgement. The parent records the child's
PID, boot ID and kernel start time before acknowledging it. A crash before the
acknowledgement therefore cannot release the networking helper. After the
acknowledgement, an ELF helper is executed directly as
`native/create_ap --create-ap-instance`; Bash is only a controlled compatibility
path for an explicitly installed non-ELF helper.

The native instance accepts this internal protocol:

```text
--config PATH --pidfile PATH --freq-band 2.4|5 -c CHANNEL
--daemon --no-haveged [--allow-existing-bridge]
```

or `--recover INSTANCE_DIRECTORY`. Options must be complete, unique and
canonical. Missing, repeated, unknown or noncanonical values are declined
without echoing supplied values. `--daemon` is a compatibility marker: the
instance remains in the foreground under its supervisor. The configuration
must be the exact owner-matched, single-link, mode-0600 file derived from a
`create-ap-32HEX.pid` marker in `/run/relayforge`. Paths, band, channel, backend,
sharing method and bridge opt-in must agree with the frozen plan.

### Private roots and publication

The runtime uses distinct ownership domains:

| Path | Purpose and ownership |
| --- | --- |
| `/run/relayforge` | Mode-0700 supervisor root: lifetime lock, outer journal, frozen configuration, PID/readiness markers. |
| `/run/wifi-relay/create-ap` | Mode-0700 engine root: published instance directories, shared allocation/forwarding state and cleanup-completion records. |
| `create_ap.<adapter>.conf.<8HEX>` | Per-instance directory, created mode 0700: recovery snapshot, transaction journals, daemon files and locks. |
| `/run/relayforge-leases/<32HEX>` | Dnsmasq-owned lease directory, separate from the credential root; see [leases and client observations](#leases-and-client-observations). |

The supervisor holds `/run/relayforge/.lock` with a nonblocking `flock` for its
lifetime. This excludes concurrent native supervisors. A pending journal from
the other native backend also blocks a service-mode change. Per-transaction
locks serialize helpers that may outlive the requesting process; the engine's
`.cleanup.lock` serializes completion retirement.

Before publication, the instance creates a private
`.pending-TOKEN` directory, writes and syncs `recovery.json`, and records the
directory's device/inode in that snapshot. Existing-bridge mode also writes its
read-only authorization plan at this point. The `pid` record is synced before
an atomic rename-without-replacement publishes the directory under its final
name. A collision never overlays another instance. No network mutation occurs
before publication.

An interrupted `.pending-TOKEN` directory is not an active hotspot and is not
scanned or adopted as one. Publication failure removes only the few known files
from the newly allocated pending directory, without recursive deletion. An
unexplained pending directory may require administrator review.

### Startup order

Signal handlers for SIGUSR1, SIGTERM, SIGINT and SIGUSR2 are installed before
options are accepted or state is published. Startup then proceeds in this
order:

1. Recheck the radio baseline and driver/environment policy.
2. Create or identify the AP device and release it from NetworkManager.
3. Record the realized AP interface name.
4. Validate the baseline again, render daemon configuration, write the daemon
   manifest and prepare any dnsmasq lease directory.
5. Configure the AP address/type, or attach the owned AP child to the existing
   bridge. For a dedicated physical adapter, persist `PHYSICAL_CONFIGURED=1`
   only after the interface transaction has succeeded.
6. For NAT, acquire the forwarding lease and add NAT rules. Add DNS rules when
   enabled and DHCP rules when dnsmasq is enabled. Bridge mode skips all three.
7. Write the owner PID marker and launch the separately supervised foreground
   daemon runner.

The runner remains alive after readiness. The instance reports completion to
the outer supervisor only after hostapd readiness and the outer channel,
interface and upstream checks succeed. Startup is cancellable while a
transaction is running; durable intent is then cleaned up rather than erased.

## Process identity, snapshots and bounded execution

There are two related identity records:

- The outer journal's `Birth` contains PID, kernel boot ID and process start
  time. It follows the same child across the execution-gate `exec`.
- The instance snapshot's `Identity` contains PID, start time, executable path
  and SHA-256 of the exact NUL-separated argv. Interface records add ifindex and
  MAC; the snapshot also binds the instance directory's device/inode.

Before signalling, the runtime opens a pidfd and rechecks boot/start identity,
current UID, executable and exact arguments. TERM is followed by bounded KILL
escalation. A reused PID, changed command or changed privilege identity is not
signalled. Root may record and later signal a verified dnsmasq after its
intentional privilege drop; initial hostapd recording must match the service
identity. A compatibility watchdog may be recorded only as a direct child of
the live owner. A bare watchdog PID is never adopted, and an unrecorded live
child blocks successful cleanup.

The internal action protocol remains available for Rust transactions and
controlled legacy-helper migration. It is not a generic subprocess executor:
paths must be the exact instance or common directory in the fixed engine root,
actions and argument counts are allowlisted, and total action arguments are
bounded to 64 KiB.

Engine snapshots and journals use directory-relative, no-follow reads; supervisor
private files also use `O_NOFOLLOW` and `O_NONBLOCK`. Private file checks cover
regular type, owner, link count, permissions and size, and commits use atomic
temporary files, file fsync, rename and directory fsync. Most private JSON
records are limited to 64 KiB. Private runtime reads are nonblocking, and a
changed expected file is not overwritten.

Network/firewall utility execution uses a minimal `PATH`/`LC_ALL` environment,
a deadline, drained stdout/stderr and an owned process-group guard; radio and
hostapd observations use the same bounded runner with `LC_ALL=C`. Radio/network
captures are limited to 1 MiB per stream. Firewall operations use a two-second
xtables wait, a four-second command deadline and a twelve-second
whole-transaction deadline.

The outer helper retains at most 16 KiB of rolling diagnostic tail, rejects more
than 1 MiB from either output stream, and publishes at most four redacted lines
to the service journal on failure. Raw helper output is not returned in a D-Bus
reply.

## Intent and recovery journals

Each resource has a private, versioned intent or proof:

| Record | Bound state |
| --- | --- |
| `recovery.json` | Owner, exact argv hash, marker, complete cleanup fields, interface identities and directory device/inode. No credential. |
| `radio.json` | Owner, parent ifindex/MAC, PHY, driver/module, frozen-configuration hash, upstream SSID/BSSID/frequency hash and optional regulatory hash. |
| `device.json` | Parent/PHY, planned AP name/MAC, created AP identity, NetworkManager owner/path/baseline, release and restoration state. |
| `interface.json` | Dedicated or virtual AP baseline, gateway `/24`, identity, connected/master/address guards and restoration flag. |
| `bridge.json` | Boot/network-namespace scope, administrator bridge and parent identities, owned child and attachment phase/authorization. |
| `daemons.json` | Owner/marker, radio plan, MTU, lease account/identity, rendered-configuration hashes, executable paths, runner/child births and cleaned state. No plaintext credential. |
| `forwarding.json` | Original global/default/per-link forwarding values, interface identities and owner-bound lease phases. Stored in the engine root, not the instance. |
| `.cleanup-INSTANCE.json` | Proof that resource cleanup finished, plus snapshot, directory identity, known-file fingerprints, control-directory identity and exact PID/readiness marker fingerprints. Stored in the engine root. |

Missing intent is safe only where no mutation could yet have occurred. Once an
operation may have mutated state, a missing or malformed journal is not treated
as evidence that nothing happened. Retries re-observe actual state and continue
only while the recorded ownership still matches.

`--recover` first resumes any matching completion proof. Otherwise it requires
a valid snapshot and a dead owner, quiesces recorded children, checks interface
identities, and runs owned cleanup. It does not accept an arbitrary recovery
root or bare PID. Historical compatible snapshots may omit the directory
binding, but all current snapshots include it. Legacy common forwarding
backups are deliberately not adopted; they block shared forwarding changes
until handled by the matching previous adapter.

The native service's `--recover-all` path reuses normal mode selection and the
same journal-scoped backend recovery without registering on D-Bus or requiring
a readable configuration. It deliberately bypasses the missing-configuration
exit and backend-selection gate so teardown still runs when installation or
configuration is broken. Packaged `ExecStopPost` recovery therefore also runs
after a crash. Compatibility recovery remains separate. Recovery never edits a
pending journal to force migration.

### Proof-based disk retirement

After children, firewall, forwarding, interfaces, bridge membership and
NetworkManager state have been verified clean, cleanup may retire an exact
stale hostapd Unix datagram socket. The control directory must be owner-matched,
not world-writable and contain only the exact AP name; the socket must be
single-linked, not world-writable, unchanged during inspection and refuse a
connection. Live sockets, regular files, symlinks and unexpected names are
retained.

Cleanup then writes the mode-0600 completion record before deleting markers or
instance files. Retirement checks the entire remaining tree first. Only known
names are removable, and each file's device, inode, mode, owner, link count,
size and content must still match. PID/readiness markers must contain the
recorded owner's PID and match their fingerprints. There is no recursive
directory deletion.

Deletion order is markers, the empty control directory, known instance files,
`recovery.json`, the now-empty instance directory, and finally the completion
record. Recovery can therefore resume disk-only retirement after the snapshot
or instance directory is already gone, without replaying network mutations.
Missing files are accepted only under that valid proof. Changed files, replaced
directories, malformed proof or changed markers stop retirement. A pending
completion proof prevents reuse of the instance name.

Only after the instance directory is confirmed gone does the outer supervisor
remove the frozen configuration and clear its journal. Unpublished pending
directories and snapshot-less historical directories remain unconfirmed rather
than being adopted.

## Daemon rendering and readiness

### Rendering and manifest

Rust reads the frozen configuration, validates security and sharing policy, and
requires an unchanged `radio.json` baseline before rendering. It supports the
native nl80211 path only; arbitrary daemon arguments, legacy driver overrides
and arbitrary HT/VHT directives are not accepted.

`hostapd.conf` is rendered atomically as a private file. It includes:

- Hexadecimal `ssid2` encoding of the SSID bytes, avoiding delimiter ambiguity.
- The owned AP interface, `driver=nl80211`, frozen channel and private control
  interface directory.
- Hidden-SSID, client-isolation, MAC-accept-file and supported N/AC/AX flags.
- Explicit WPA1, WPA2 or WPA2/WPA3-transition security. WPA3 transition rejects
  a raw PSK because SAE requires a passphrase; security is never silently
  rewritten.
- The administrator bridge name only in existing-bridge mode.

The passphrase or PSK appears only as a validated literal in the private
hostapd file. For non-bridge operation with dnsmasq enabled, `dnsmasq.conf`
binds the AP and gateway, uses the gateway's `/24` range (`.1` through `.254`,
24-hour leases), advertises the configured router/DNS values and upstream MTU
when available, and honors `no-hosts` when requested. DNS-disabled mode uses
port zero but retains DHCP. `NO_DNSMASQ` suppresses dnsmasq entirely; bridge
mode also suppresses it. Rendering assumes `bind-dynamic` support (introduced in
dnsmasq 2.63) but does not probe the installed version; see the
[dnsmasq manual](https://thekelleys.org.uk/dnsmasq/docs/dnsmasq-man.html).

The private `daemons.json` manifest binds owner, marker, band/channel, MTU,
lease ownership, rendered-file hashes, trusted executable paths, runner and
child birth identities, and cleanup state. It contains no plaintext credential.
A changed configuration, executable plan, account or ownership prevents launch.
A prior daemon session must be fully retired before another can be configured.

### Gated foreground children and AP readiness

The runner records its own exact identity and holds the daemon lock. Before
launch it verifies rendered hashes, AP setup or bridge attachment, NetworkManager
release and current policy. Dnsmasq runs with keep-in-foreground, an empty
pidfile option, explicit unprivileged user/group, a private lease path and the
frozen DNS port. Both daemons stay in the foreground; Rust writes private PID
files from the actual child PIDs.

Each child starts as an internal `daemon-exec` gate. The parent records its
kernel birth in the manifest and PID file before sending a one-byte
acknowledgement. The gate requires that exact byte within three seconds, its
own recorded birth, a live owner, unchanged files and radio baseline, a
trusted executable identity and the frozen argument vector before `exec`. The
parent then waits up to three seconds for the exact daemon executable and argv
to appear. This covers the crash window between gate release and normal child
identity recording. EOF, wrong identity or missing intent cannot execute a
daemon.

Readiness requires all of the following:

- A live instance owner and live recorded children.
- Unchanged AP identity and, in bridge mode, verified child membership.
- Exactly one `state=ENABLED` line from the bounded `hostapd_cli status`
  response for the owned AP.
- An unchanged owner PID marker.

Only Rust writes the readiness marker, containing the original instance owner
PID. Production readiness has an eight-second deadline. The outer supervisor
then independently verifies the marker PID, exact live helper, one owned
snapshot, AP kind/ifindex/MAC, observed channel and unchanged upstream
SSID/BSSID/frequency. The reported band comes from the observed AP frequency,
not merely the plan.

Daemon output is drained with a 1 MiB budget per stream. A child exit, missing
owner, output-budget failure, interface drift, bridge drift or policy failure
ends the runner and triggers owned cleanup. There is no automatic daemon
restart or upstream reconnection.

## Leases and client observations

Dnsmasq cannot traverse the mode-0700 credential root, so its writable state is
separate. The runtime requires the existing non-root `dnsmasq` account and its
primary group; it does not create accounts. `/run/relayforge-leases` is
root-owned mode 0711. Each token directory is created before launch, chowned to
the dnsmasq UID/GID with mode 0700, and contains a pre-created mode-0600
`dnsmasq.leases` file with the same ownership. The directory's device/inode is
recorded in the daemon manifest.

Lease reads and cleanup use no-follow directory-relative operations and verify
root, account, directory identity, mode, regular-file type, link count and the
64 KiB size bound. An existing token directory is not adopted merely because
its name matches. Replacement directories, symlinks and unknown files are
preserved and block cleanup. The shared lease base is not removed when an
instance stops.

Client reporting combines bounded `iw dev AP station dump` output with that
instance's verified lease file. DHCP lease identity wins over a kernel neighbor
entry. A station without a lease can still receive an IPv4 address from a
bounded `/proc/net/arp` fallback, but never an invented hostname. Incomplete,
malformed and all-zero neighbor entries are ignored; an unreadable neighbor
table simply adds no fallback data. Only stations actually observed by `iw` are
returned.

Mandatory access control remains enforced. An administrator may need a
reviewed grant for the lease location and private daemon configuration; the
runtime does not weaken or rewrite MAC policy.

## Network transactions

### Connected-subnet and AP setup

Before device creation and again before AP type/address mutation, the runtime
checks the configured gateway against connected IPv4 routes. The shared parser
rejects overlap with broader, narrower and host routes, including a default
route. Only an identity-recorded owned AP's own routes are excluded on retry.
Malformed route inspection fails closed. These reads narrow the race window;
they do not lock out later administrator changes.

The `interface.json` baseline is durable before the first interface mutation.
Setup refuses the upstream, bridge-mode use of this NAT interface transaction,
connected stations, a foreign master and existing non-link-local addresses. A
virtual AP must have the planned MAC; there is no fallback to a driver-selected
MAC. A dedicated adapter retains its existing MAC and is never given a new one.

The transaction lowers the link if necessary, selects AP type if necessary and
adds only the configured gateway `/24`. It never flushes addresses. Hostapd
brings the AP up. Each `iw`/`ip` command uses structured arguments, a minimal
environment and a three-second deadline inside the twelve-second transaction
bound.

Cleanup removes only the acquired gateway and restores a dedicated adapter's
recorded type and link-up/down state while preserving its other addresses. The
runtime never writes the parent station's power-save setting. A
virtual AP is deleted only after exact name, ifindex/MAC, PHY and ownership
checks. Once physical restoration has completed, a later reconnection is not
undone by a repeated Stop. Foreign addresses, station connections, changed
identities or missing restoration proof block success.

### Device allocation and NetworkManager ownership

For a virtual AP, Rust chooses an `rfap` plus eight-hex-character name and a
locally administered unicast `02:` MAC. It checks current netdev and `iw`-reported
addresses, including P2P reservations. The per-instance network lock and shared
engine allocation lock exclude overlapping helpers. The snapshot and
`device.json` precede `iw dev PARENT interface add NAME type __ap addr MAC`.
The resulting ifindex/MAC/PHY is recorded before NetworkManager release or AP
configuration. A dedicated adapter records the existing device and creates no
additional interface.

A failed or lost creation reply is reconciled only against the planned name,
MAC, PHY and parent. Renamed, reused or changed devices are not deleted merely
because a MAC matches.

NetworkManager handling is per device. The runtime discovers the manager's
unique bus owner and exact device object path, then reads `Managed`, `State`
and `ActiveConnection`. It accepts only an inactive device in an allowed state;
it never calls Disconnect, activates a profile or changes an upstream property.
A running manager that has not discovered the AP causes failure, not an
assumption that NetworkManager is absent.

The original managed flag is journaled before change. A newly created virtual
AP is explicitly set unmanaged even if its first observation already says
`Managed=false`, because that transient value does not prove handoff. An
already unmanaged physical adapter keeps its policy without an unnecessary
write. Release is complete only after the same owner/path is observed unmanaged
and inactive. The established writable `Managed` property is used for
compatibility with older releases; NetworkManager 1.58 deprecates that setter in
favor of the newer flag-bearing `SetManaged` method. No persistent managed-state
setting or NetworkManager configuration file is changed. Native `--fix-unmanaged`
is declined rather than globally repairing devices or signalling
NetworkManager. See the [official device API](https://www.networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.Device.html).

Configuration and removal recheck owner/path, kernel identity and active state.
Cleanup deletes a virtual AP while it is still released, confirms disappearance,
and does not write `managed=yes` to an interface about to be deleted. A
dedicated adapter is restored to its recorded interface type/link state first,
then to `managed=yes` only if this transaction originally changed the flag. An
originally unmanaged adapter stays unmanaged. NetworkManager restart, provider
replacement or identity conflict retains evidence for review.

### Shared forwarding leases

NAT uses a separate engine-root `forwarding.json` and `.forwarding.lock`. On
first acquisition it records global `ip_forward`, every current per-interface
forwarding value, and the `all`/`default` defaults. Link identities use ifindex
plus a bounded link address, so tunnels with an empty hardware address and
non-Ethernet links with longer addresses are covered; AP ownership still uses
strict six-byte MAC validation.

Each instance has an owner-bound lease:

1. Persist `preparing` with marker, owner and uplink.
2. Enable global forwarding if needed, then the uplink flag.
3. Persist `active` only after both are observed.

Release first persists `releasing`. If other owners still need forwarding,
global forwarding stays enabled and an uplink no longer used by another lease
is restored to its baseline. On the final release, the runtime durably marks
shared restoration, restores the global value first, then restores per-link
baselines. This ordering matters because writing `ip_forward` also resets other
IPv4 forwarding defaults. The journal restores forwarding flags only; it does
not claim to restore unrelated IPv4 sysctls. See the
[kernel IPv4 sysctl documentation](https://docs.kernel.org/networking/ip-sysctl.html).

Interface identities and values are rechecked before restoration. Conflicting
external changes fail closed. Unknown/historical AP directories and legacy
common forwarding backups block shared changes. This is ownership reconciliation,
not a general lock against administrator sysctl edits.

### Existing administrator bridge

Existing-bridge mode is an explicit opt-in, not an upstream migration feature.
`INTERNET_IFACE` must already identify an active, independent Linux bridge with
an administrator-assigned fixed MAC (`addr_assign_type=3`), a separate radio
parent and an owned virtual AP child.

The journal binds boot ID, network namespace, bridge ifindex/MAC/kind,
parent/PHY and the exact child. Setup records child ownership and explicit
attachment authorization before changing membership. The final daemon gate,
readiness and monitoring recheck attachment. Cleanup records detach intent
before stopping hostapd, accepts a detach caused by that owned stop, and
otherwise detaches and deletes only the recorded child.

The bridge, its other ports, upstream addresses/routes, STP, forward delay,
VLANs, netfilter settings and managed state remain administrator-owned. RelayForge
does not create/delete the bridge or move the upstream onto it. Foreign masters,
replaced links, changed namespace or unexplained membership changes retain the
journal rather than being guessed clean.

## Firewall and regulatory environment

### Scoped rule ownership

Firewall plans are built from the validated private snapshot, never from shell
text. Every rule carries the exact instance comment
`wifi-relay-create_ap.<adapter>.conf.<8HEX>`.

NAT owns the `/24` masquerade rule and two forwarding accepts: AP-subnet traffic
out, and established/related return traffic to the AP independently of uplink
selection. The plan does not override host route selection, including an
Ethernet- or VPN-preferred uplink. DNS owns TCP/UDP accepts on the frozen local
port (normally 5353) and TCP/UDP redirects of subnet traffic destined for gateway
port 53. DNS
disabled means no DNS rules. DHCP owns the AP-input UDP port-67 accept when
dnsmasq is active. Bridge mode owns no local firewall rules.

Application requires a live owner and a realized, recorded AP identity. It
lists both `filter` and `nat`, checks exact rule presence and refuses unexpected
or duplicate tagged rules before insertion. It uses full-specification `-I`,
`-C` and `-D`; it never flushes a chain, deletes a user chain or resets policy.
Existing exact rules are not duplicated.

Cleanup removes only exact known rules, including up to 64 duplicates of each
known rule, then requires zero rules with the exact marker in both tables.
Similar comments and unrelated rules are preserved. Unknown rules with the exact
marker remain and prevent success. Listings are parsed as literal shell-quoted
words, never evaluated, and comment matching is exact. Failed or malformed
queries cannot prove absence. A lost insertion/removal reply is reconciled by
observation. See the
[iptables manual](https://man7.org/linux/man-pages/man8/iptables.8.html).

A per-instance no-follow mode-0600 `.firewall.lock` serializes add, remove and
verification, including a helper still finishing an operation. Cancellation
kills the owned utility process group. These mechanisms make retry safe; they
do not make a multi-rule kernel update atomic.

### firewalld behavior

Before production helper launch, during radio checks, before each insertion and
daemon execution, and while the daemon runner is active, non-bridge startup
queries the system bus for an owner of
`org.fedoraproject.FirewallD1`. The query is bounded and does not activate or
call firewalld. An active owner, unavailable bus or failed observation refuses
new local setup. The administrator should leave firewalld running and select a
supported backend or a separately validated firewall integration.

Cleanup does not require firewalld to be absent. If `firewall-cmd --state`
reports running, the lower-level executor routes rule operations through
firewalld IPv4 direct passthrough. For insert/delete it also attempts a
permanent passthrough copy on a best-effort basis; the live passthrough result
is authoritative and the permanent attempt is not proof of cleanup. This
conditional executor behavior does **not** override the startup refusal or
qualify firewalld coexistence, reload survival or end-to-end packet acceptance.
Existing-bridge mode skips the local iptables-manager refusal because it
acquires no local rules; it does not certify the administrator bridge's firewall.

### Regulatory and driver policy

Optional `COUNTRY=XX` is a read-only requirement, not an override. The runtime
inspects `iw phy phyN reg get` with bounded output and requires exactly that PHY,
one recognized country/DFS header and a nonempty rule listing. The observed
country must equal the configured value. Global-only, incomplete, ambiguous or
unsupported observations fail closed. A normalized hash of the domain and rules
is bound into `radio.json` and rechecked before daemon execution and while
running when COUNTRY is present.

RelayForge does not issue `iw reg set`, render hostapd country directives, change
another radio or restore country on Stop. Cleanup remains available after the
observed domain changes. A matching country is a configuration constraint, not
regulatory approval or proof of usable channels.

The radio parser accepts only recognized permitted-channel observations;
disabled, no-IR, DFS-annotated or otherwise unrecognized channel lines are not
treated as permission. Concurrent station/AP operation requires a valid
managed-plus-AP interface-combination group, total capacity of at least two,
at least one channel and no unknown trailing constraints. A virtual-AP plan
requires a managed parent; a dedicated plan permits managed or AP mode but does
not authorize upstream reconnection. No fallback silently selects a different
channel.

Driver identity comes from the parent's sysfs module link, with the driver name
as a fallback. Driver policy refuses virtual interfaces on `brcmfmac`, the
legacy `8192cu`, `8192ce`, `8192du`, `8192de`, `8723as`, `8723au` and `8723ae`
drivers that require unsupported `rtl871xdrv`, and WPA1 on RTL drivers where the
reference would silently rewrite security. A disconnected dedicated
`brcmfmac` adapter may use explicit `NO_VIRT=1` when ordinary preflight permits
it. Native supervision always supplies `--no-haveged`; manual native operation
without it is declined. Optional `nf_nat_pptp` loading has been removed.
Administrator provisioning of kernel modules, PPTP behavior and other global
sysctls remains outside the runtime's ownership.

## Stop, monitoring and recovery

### Stop and unexpected failure

SIGUSR1, SIGTERM and SIGINT request cleanup; SIGUSR2 requests failure with
cleanup. The outer supervisor signals the exact gated/native child through its
pidfd, waits for graceful exit and escalates to TERM/KILL within bounded times.
Only a retained direct helper child can receive the supervisor's final process-
group kill; recovery never signals an unanchored group.

The instance stops the daemon runner gracefully, allowing synchronous journal
writes, then re-reads the final daemon manifest. In bridge mode it records stop
intent before stopping hostapd. It attempts every recorded child stop even if
another record fails. Verified children receive TERM then bounded KILL; bare or
ambiguous PIDs are not signalled.

Network cleanup then attempts, and records the first failure while continuing
where safe:

1. Remove exact owned firewall rules.
2. Release the forwarding lease, or verify bridge mode acquired none.
3. Restore/remove the AP interface, or detach/delete the owned bridge child.
4. Restore the recorded NetworkManager managed state.
5. Verify child exit, lease removal, interface/bridge cleanup, forwarding
   restoration and firewall absence.

Only then may stale control-socket retirement and completion-proof disk cleanup
run. The outer service clears its session only after the instance directory is
gone and its frozen files/journal have been removed.

### Monitoring

The outer monitor checks the helper's exact live identity, readiness PID,
single owned snapshot, AP type/ifindex/MAC, observed channel and upstream
SSID/BSSID/frequency. It also collects the bounded station/lease/neighbor view.
A planned channel that hostapd did not actually broadcast is a failure, not a
reported success.

The daemon runner independently watches owner liveness, interface identity,
child exit, output budgets, firewalld policy, optional regulatory baseline and
bridge membership. Unexpected exit or drift triggers owned cleanup. There is no
automatic restart. If cleanup succeeds, status becomes inactive/failed with the
original monitoring reason. If cleanup is unconfirmed, ownership evidence and a
visible retry-required failure remain.

A narrow stale-process pass also exists before Start and recovery: it can TERM a
same-UID hostapd whose exact argv names `hostapd.conf` in this private engine and
whose recorded instance directory has already been removed. It rechecks identity
through a pidfd before signalling. It does not adopt live directories, arbitrary
hostapd processes or another installation's hotspot.

### Failure semantics and operator boundary

- Failed queries, malformed observations and timeouts are not proof of cleanup.
- Failed or lost mutation replies retain write-ahead intent for reconciliation.
- Changed ownership, foreign resources and unknown files are preserved, not
  overwritten or recursively removed.
- An unconfirmed failed Start or Stop retains the outer journal and session;
  restart is refused until cleanup is confirmed. A cleanup-confirmed failure
  releases ownership and permits a fresh Start. Stop remains the retry path for
  an unconfirmed session.
- The original startup/monitoring error is retained even when cleanup also
  fails, so the cleanup state does not hide the triggering fault.
- Existing Wi-Fi profiles, routes, administrator firewall policy, bridge
  configuration, regulatory policy, accounts and global kernel-module policy
  are not acquired by an instance.
- Before an active upgrade or payload-layout change, Stop with the matching
  helper and confirm cleanup. Keep the previous reviewed payload and a protected
  configuration backup available for rollback. Never delete a pending journal,
  frozen file or completion proof to bypass an ownership failure.

## Validation boundary

This reference is based on source inspection. It does not claim physical
validation, deployed driver behavior, real hostapd control sockets, dnsmasq
privilege dropping, mandatory-access-control behavior, DHCP/DNS/NAT traffic,
firewalld distribution compatibility, live NetworkManager policy, suspend timing
or upgrade/rollback qualification.

The consolidation links the corresponding offline evidence:

| Runtime area | Evidence destination |
| --- | --- |
| Instance publication, identity, signals and retirement | [native instance validation](evidence/offline/native-instance-validation.md) |
| Journals, Stop/recovery and service teardown | [native recovery validation](evidence/offline/native-recovery-validation.md) |
| Daemon rendering, execution gates, readiness and leases | [native daemons validation](evidence/offline/native-daemons-validation.md) |
| Scoped rule plans, removal and firewalld boundaries | [native firewall validation](evidence/offline/native-firewall-validation.md) |
| AP setup, forwarding leases and subnet checks | [native network-state validation](evidence/offline/native-network-state-validation.md) |
| Device creation and NetworkManager ownership | [native device-ownership validation](evidence/offline/native-device-ownership-validation.md) |
| Radio plan, driver and regulatory checks | [native startup-radio validation](evidence/offline/native-startup-radio-validation.md) |

The consolidated [offline validation runbook](validation/offline.md) is the
reproduction entry point. Offline fixtures and private-bus tests establish
transaction and failure semantics only; isolated system and representative
hardware/traffic qualification remain separate gates.

## Source map

Paths are relative to this document.

| Source | Responsibility |
| --- | --- |
| [`../crates/relayforge-service/src/create_ap.rs`](../crates/relayforge-service/src/create_ap.rs) | Outer frozen plan, execution gate, birth journal, readiness, clients, Stop and monitoring. |
| [`../crates/relayforge-service/src/ap_runtime.rs`](../crates/relayforge-service/src/ap_runtime.rs) | Private roots, safe files/locks, snapshot identity, child recovery and action dispatch. |
| [`../crates/relayforge-service/src/ap_runtime/instance_runtime.rs`](../crates/relayforge-service/src/ap_runtime/instance_runtime.rs) | Native options, atomic publication, startup sequence, signals, cleanup and housekeeping. |
| [`../crates/relayforge-service/src/ap_runtime/instance_runtime/completion.rs`](../crates/relayforge-service/src/ap_runtime/instance_runtime/completion.rs) | Completion proof and resumable disk-only retirement. |
| [`../crates/relayforge-service/src/ap_runtime/daemons.rs`](../crates/relayforge-service/src/ap_runtime/daemons.rs) | Rendering, manifest, gated foreground children, readiness and daemon cleanup. |
| [`../crates/relayforge-service/src/ap_runtime/daemons/leases.rs`](../crates/relayforge-service/src/ap_runtime/daemons/leases.rs) | Dnsmasq account, private lease directory/file ownership and bounded reads. |
| [`../crates/relayforge-service/src/ap_runtime/network.rs`](../crates/relayforge-service/src/ap_runtime/network.rs) | AP setup/restoration, connected-route checks, forwarding leases and transaction gates. |
| [`../crates/relayforge-service/src/ap_runtime/network/devices.rs`](../crates/relayforge-service/src/ap_runtime/network/devices.rs) | Virtual AP allocation and per-device NetworkManager release/restoration. |
| [`../crates/relayforge-service/src/ap_runtime/network/bridge.rs`](../crates/relayforge-service/src/ap_runtime/network/bridge.rs) | Existing administrator bridge plan, attachment, readiness and child-only cleanup. |
| [`../crates/relayforge-service/src/ap_runtime/environment.rs`](../crates/relayforge-service/src/ap_runtime/environment.rs) | Read-only firewalld owner and regulatory-domain checks. |
| [`../crates/relayforge-service/src/ap_runtime/radio_plan.rs`](../crates/relayforge-service/src/ap_runtime/radio_plan.rs) | Driver inspection and durable radio/upstream baseline. |
| [`../crates/relayforge-service/src/ap_firewall.rs`](../crates/relayforge-service/src/ap_firewall.rs) | Structured NAT/DNS/DHCP rule plans, exact presence, bounded duplicate removal and verification. |
| [`../crates/relayforge-service/src/ap_process.rs`](../crates/relayforge-service/src/ap_process.rs) | Boot/start identity, pidfd signalling and exact UID/executable/argv checks. |
| [`../crates/relayforge-core/src/ap_policy.rs`](../crates/relayforge-core/src/ap_policy.rs) | Shared security and native driver refusals. |
| [`../crates/relayforge-core/src/radio.rs`](../crates/relayforge-core/src/radio.rs) | Conservative `iw` decoding, permitted channels, concurrency and frozen Start plan. |
| [`../crates/relayforge-core/src/config.rs`](../crates/relayforge-core/src/config.rs) | Configuration schema, explicit credentials and sharing/security fields. |
| [`../crates/relayforge-core/src/subnet.rs`](../crates/relayforge-core/src/subnet.rs) | Connected-route overlap policy for the IPv4 `/24`. |
| [`../crates/relayforge-service/src/radio.rs`](../crates/relayforge-service/src/radio.rs) | Bounded utility output, deadlines, minimal environments and process-group guards. |
| [`../crates/relayforge-service/src/nm_journal.rs`](../crates/relayforge-service/src/nm_journal.rs) | Credential-free write-ahead journal and native directory lifetime lock. |
| [`../crates/relayforge-service/src/stale.rs`](../crates/relayforge-service/src/stale.rs) | Narrow stale-hostapd pass anchored to an already removed private instance. |
| [`../crates/relayforge-service/src/service/runtime.rs`](../crates/relayforge-service/src/service/runtime.rs) | Native mode selection and configuration-independent `--recover-all`. |
| [`../crates/relayforge-service/src/cli.rs`](../crates/relayforge-service/src/cli.rs) | Internal instance, execution-gate, runtime-action and fixture entry points. |
