# RelayForge architecture

RelayForge keeps the Wi-Fi Relay desktop D-Bus identity while replacing its
service implementation with a Rust core, a Rust system service and selectable
native networking backends. The retained Python/GLib worker remains an explicit
compatibility mode, not a hidden dependency of the native modes.

## Component map

| Component | Responsibility | Primary sources |
| --- | --- | --- |
| Domain and contract | Frozen D-Bus identity, configuration schema and validation, radio/subnet rules, shared lifecycle/status types | `crates/relayforge-core/src/` |
| System service | D-Bus facade, Polkit authorization, request scheduling, cancellation, status/client publication, native configuration and inventory | `crates/relayforge-service/src/service.rs`, `service/dbus.rs`, `config_store.rs`, `inventory.rs` |
| Compatibility worker | Newline-delimited JSON adapter around the pinned Wi-Fi Relay networking engine; no public D-Bus object | `compat/worker.py`, `vendor/wifi-relay/` |
| Native NetworkManager backend | Rust-owned upstream/downstream coordination, journaled activation and recovery through NetworkManager and kernel interfaces | `networkmanager.rs`, `nm_journal.rs`, `band_switch.rs`, `service/radio_watch.rs` |
| Native create_ap backend | Rust-owned AP instance, daemons, firewall/network transactions, radio/driver policy and recovery around `iw`, `ip`, `hostapd` and `dnsmasq` | `create_ap.rs`, `ap_runtime/`, `ap_firewall.rs`, `radio.rs` |
| Desktop clients | Maintained GTK settings and tray clients, GNOME Shell extension and optional downstream integrations using the same contract | `desktop/`, `extension/`, `integration/` |
| Installation and evidence | Debian assembly, systemd/Polkit payloads, deployment commands, reproducible checks and dated qualification reports | `packaging/`, `tools/`, `docs/validation/`, `docs/evidence/` |

The core crate does not own D-Bus, GLib, process supervision or credential-file
I/O. The service crate composes those effects around the core's validation and
state model. Native backend selection is fixed by the service invocation and
must match the `BACKEND` value in the configuration file.

## Runtime request path

```text
GTK settings / tray / GNOME Shell / other D-Bus clients
                          |
             frozen system D-Bus contract
                          |
            Rust service: authorize and schedule
                          |
       native configuration, inventory and capability handling
                          |
          +---------------+----------------+
          |                                |
 compatibility worker               native backend adapter
          |                                |
 pinned Python/GLib engine       NetworkManager or Rust create_ap runtime
          |                                |
       networking and kernel resources
```

The D-Bus facade is implemented in
[`service/dbus.rs`](../crates/relayforge-service/src/service/dbus.rs). Protected
methods are authorized before dispatch. Status and client methods use cached
snapshots so backend work does not block them. Operation replies and signals
are validated by the shared core contract.

## Frozen desktop contract

The canonical identity is
`io.github.erhanzeyrek.WifiHotspot` at
`/io/github/erhanzeyrek/WifiHotspot`. It contains ten methods and three signals.
The Rust constants in
[`contract.rs`](../crates/relayforge-core/src/contract.rs) generate
[`dbus-contract.json`](../crates/relayforge-core/dbus-contract.json); a core test
requires both representations to match. `tests/test_contract.py` additionally
checks the Python clients, pinned daemon introspection, GNOME extension,
optional C applet, Polkit policy and D-Bus activation files.

The public methods are `Start`, `Stop`, `GetStatus`, `GetClients`, `GetConfig`,
`SetConfig`, `GetInterfaces`, `GetCapabilities`, `SwitchBandAndReconnect` and
`PrepareFirewall`. Signals are `StatusChanged`, `ClientsChanged` and
`UserActionRequired`. Existing desktop clients can therefore select a backend
without changing the bus identity or reply envelope.

## Authorization

Authorization uses the bus-assigned unique sender as a Polkit
`system-bus-name` subject and fails closed on errors. The shipped
[Polkit policy](../packaging/io.github.erhanzeyrek.WifiHotspot.policy) defines
two actions:

- `.control`: `Start` and `Stop`. An active local session is allowed without a
  prompt; inactive or non-local callers are denied.
- `.manage`: `GetConfig`, `SetConfig`, `SwitchBandAndReconnect` and
  `PrepareFirewall`. An active local session requires administrator
  authentication, which Polkit may retain briefly. Inactive or non-local callers
  are denied.

`GetStatus`, `GetClients`, `GetInterfaces` and `GetCapabilities` are unprotected.
Configuration reads require `.manage` because the reply contains credentials.
Authorization behavior and the action-to-method mapping are covered by contract
tests and live VM/system checks; interactive authentication remains distinct
from noninteractive policy grants.

## Runtime modes

| Mode | Invocation/config | Networking owner | Defaults and opt-ins |
| --- | --- | --- | --- |
| Compatibility | Standard service with `BACKEND=create_ap` | Pinned Python/GLib engine through `compat/worker.py` | Retains historical backend behavior and dependencies; Rust owns configuration, inventory, contract and scheduling |
| Native NetworkManager | `--native-networkmanager`, `BACKEND=networkmanager` | Rust controller coordinating NetworkManager | Preserves the saved upstream; explicit upstream band switching requires `--allow-band-switch` |
| Native create_ap | `--native-create-ap`, `BACKEND=create_ap` | Rust AP/runtime controller around create_ap-style helpers | Preserves the upstream; existing-bridge attachment and upstream band switching require explicit opt-in flags |

The two native modes do not start the Python worker. Both publish native backend
failures as a single redacted `UserActionRequired` message per distinct error,
matching the retained clients' expectations. Transitional status changes are
emitted before and after backend operations, and Stop has reserved capacity and
a cancellation revision so it can supersede queued or running startup.

### Compatibility mode

[`Worker::spawn`](../crates/relayforge-service/src/backend.rs) launches the
retained worker with isolated Python imports, bounded newline-delimited JSON
frames and request IDs. The worker handles activation, deactivation, client
observation, ownership recovery and suspend/resume behavior. Rust rejects
configuration, interface-enumeration and capability requests at the worker
boundary, so those methods cannot silently fall back to Python.

### Native NetworkManager mode

The NetworkManager adapter owns coordination of the saved upstream and a
downstream AP child, including journaled recovery after interrupted operations.
It delegates shared network mutation to NetworkManager and inspects radio state
through bounded native tooling. The normal path does not edit or reconnect the
upstream. [Band switching](native-band-switch.md) is an experimental explicit
operation, and the [radio watch](native-radio-watch.md) releases owned sharing
when Wi-Fi is disabled.

### Native create_ap mode

The create_ap adapter owns an AP instance from radio/driver preflight through
`hostapd` and `dnsmasq` readiness, client observation, network transactions and
owned cleanup. [The runtime reference](native-create-ap-runtime.md) describes
process identity, daemon supervision, leases, interface ownership, firewall
transactions and recovery. Existing-bridge use is an explicit opt-in governed by
the [bridge design](native-bridge-design.md); ordinary AP creation uses an owned
virtual interface.

## Configuration and shared state

Rust validates complete merged configuration, including legacy keys and
cross-field constraints. Partial updates preserve absent credentials and
options. The store treats files as literal `KEY=value` data, splits only on the
first equals sign and never evaluates shell syntax. Writes use retained
directory descriptors, exclusive temporary files, fsync, atomic replacement and
metadata checks against concurrent edits.

System configuration must contain an explicit `PASSPHRASE`; an empty or
partially initialized file cannot select the historical factory password.
Fresh-file initialization and exact-template migration are explicit offline
commands rather than implicit package hooks. See [configuration and
migration](native-configuration.md).

The service's shared lifecycle tracks desired intent separately from observed
state. Configuration commits serialize with Start and band changes; Start and
Stop share a configuration read gate so Stop can cancel startup without crossing
a commit. A broken worker or uncertain cleanup remains an explicit failed or
unknown state rather than being reported as successful inactivity.

## Desktop and integration boundary

The Python settings and tray programs in `desktop/` are maintained RelayForge
clients, not byte-for-byte vendor snapshots. The GNOME Shell extension and
optional NetworkManager applet integration use the same frozen identity and
signal shapes. Contract tests keep those clients aligned while their UI and
lifecycle code evolves independently.

The pinned vendor tree under `vendor/wifi-relay/` is retained for compatibility
behavior and reference tests. It is not imported by the native backends.
`docs/feature-parity-matrix.md` records which behaviors are native, retained or
still require qualification.

## Validation boundary

Offline tests establish schema, protocol, concurrency, simulated lifecycle and
crash/recovery behavior. VM checks exercise real systemd, D-Bus, Polkit and
desktop loading. Dated physical reports record the exact host, adapters,
commands, results and limitations for the runs that were performed.

These results do not certify every driver, distribution, client device,
suspend/resume path or long-running deployment. Maintained runbooks live under
[docs/validation](validation/README.md); immutable dated evidence lives under
[docs/evidence](evidence/README.md). Use those records rather than treating this
architecture description as a hardware support claim.
