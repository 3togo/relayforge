# Native configuration, storage and migration

Rust owns `GetConfig`, `SetConfig`, `GetInterfaces` and `GetCapabilities` in every
service mode. The D-Bus signatures and JSON shapes remain compatible with Wi-Fi
Relay. Configuration reads require the `.manage` Polkit action: the shipped
policy asks an active local administrator for authentication and may retain that
authorization briefly. `Start` and `Stop` use the separate `.control` action;
status, client, interface and capability calls are unprotected. See
[architecture](architecture.md) and the
[Polkit policy](../packaging/io.github.erhanzeyrek.WifiHotspot.policy).

The desktop programs are maintained RelayForge clients. The pinned vendor tree
is retained for compatibility behavior and differential tests; it is not a claim
that current desktop files are byte-for-byte upstream copies.

## Configuration model

The core schema supplies defaults and validates the complete merged map,
including legacy key names and cross-field rules. Important constraints include
`USE_PSK=1` with a 64-digit hexadecimal PSK, UTF-8 SSID byte limits, IPv4 gateway
and DNS restrictions, backend-specific settings and interface-name validation.
A partial `SetConfig` patch merges with the current file, preserving credentials
and options omitted by the editor.

Production files must explicitly contain `PASSPHRASE`. Missing credentials are
an error; the service never falls back to the historical factory password. Every
Start reloads and revalidates the file before backend dispatch and verifies that
a concurrent Stop has not superseded the request.

### Literal file format

Configuration is literal `KEY=value` text. Parsing splits only on the first
equals sign and preserves password whitespace, quotes, hashes and shell
punctuation without shell evaluation. Duplicate legacy assignments retain their
last value. D-Bus JSON patches reject duplicate keys, including escaped
spellings.

### Secure storage

The service opens the parent directory without following symlinks and retains
its descriptor. Reads require an absolute path, a service-owned directory that
is not group/world writable, and a single-link regular file owned by the service
user with mode `0600`. Symlinks, hardlinks, FIFOs, wrong ownership, insecure
modes, data over 64 KiB and invalid UTF-8 are rejected.

Writes create an exclusive random temporary file in the same directory, set
mode `0600`, write and fsync it, compare source metadata with the originally read
stamp, atomically replace the target and fsync the directory. A stale external
edit prevents replacement. Errors do not include credential values. If the
directory sync fails after rename, the error explicitly says the replacement
may already have happened and the caller must reload.

## Initialization

Create a new private configuration as the service user:

```text
relayforge-service --init-config /absolute/path/wifi-hotspot.conf \
  --ssid "My hotspot" --backend create_ap --wifi-interface wlp2s0
```

The command accepts `--backend create_ap|networkmanager`, `--wifi-interface NAME`
or `--detect-interface`. Without explicit detection it retains the historical
`wlan0` default, preventing image assembly from capturing the build host's
adapters. Automatic detection adopts an adapter only when exactly one Wi-Fi
device exists. Initialization generates 128 bits of OS randomness represented as
32 hexadecimal characters and never prints the password. An existing path is
left unchanged, including its backend selection.

A missing packaged configuration produces a specific service error and exit
status 17; the packaged unit does not restart that condition. Initialize the file
before expecting D-Bus activation to succeed.

## Offline migration and repair

Package scripts do not rotate credentials or rewrite customized configuration.
Use explicit offline commands instead.

### Exact factory-template migration

```text
relayforge-service --migrate-config /absolute/protected-copy.conf --dry-run
relayforge-service --migrate-config /absolute/protected-copy.conf \
  --wifi-interface wlp2s0
relayforge-service --migrate-config /absolute/protected-copy.conf \
  --detect-interface --dry-run
```

`--migrate-config` rotates the password only when the entire file matches the
pinned `compat/factory.conf` template from Wi-Fi Relay `12f9f78`. Any customized
SSID, comment, credential, option or line ending makes rotation ineligible.
Interface repair is optional and validates the replacement against read-only
sysfs inventory; it refuses to act while `wlan0` exists and requires an
unambiguous adapter when detection is requested.

The command operates on a protected offline copy. Applying writes to the live
`/etc/wifi-hotspot.conf` are refused; a live dry-run remains read-only. Output
contains only action flags and never a password. A repeated successful migration
is a no-op. See [legacy configuration migration](legacy-config-migration.md).

### Obsolete `wlan0` repair

```text
relayforge-service --repair-config-interface /absolute/path/wifi-hotspot.conf \
  [--wifi-interface NAME]
```

This command replaces only the first obsolete `WIFI_IFACE=INTERNET_IFACE=wlan0`,
`WIFI_IFACE=wlan0` or `INTERNET_IFACE=wlan0` assignment. It refuses when `wlan0`
still exists, the file fails normal ownership/link/mode checks, or detection is
ambiguous. Comments, ordering, quoting, CRLF endings and every other assignment
remain byte-for-byte unchanged. The result is validated and written atomically
with the original owner and group.

## Interface inventory and capabilities

Interface discovery reads `/sys/class/net` directly; it does not invoke `iw` or
`ip`. Results are sorted, omit loopback and identify Wi-Fi through wireless and
`phy80211` markers. An empty inventory returns empty lists rather than invented
adapter names.

`GetCapabilities` combines current configuration, native radio inspection and
backend-specific preflight. It reports startup blockers, native security policy,
regulatory/firewall boundaries and whether experimental upstream band switching
or existing-bridge use has been enabled. Capability output describes policy and
readiness observations, not proof of driver or traffic success.

## Ordering and Python boundary

Configuration commits serialize with Start and band changes. Start and Stop
hold a shared configuration gate, while `SetConfig` takes it exclusively; Stop
also has reserved request capacity and can cancel queued or running startup.
Changing `BACKEND` requires confirmed idle sharing and must match the fixed
service mode. Ordinary edits while sharing is active remain allowed and apply
through the backend's next-read behavior.

In compatibility mode, `compat/worker.py` still performs activation,
deactivation, client observation, ownership recovery and suspend/resume through
the pinned Python/GLib engine. Rust rejects configuration, interface-enumeration
and capability requests at the worker boundary. Native NetworkManager and native
create_ap modes do not construct the worker at all.

## Verification

Maintained reproduction commands are in the [offline validation runbook](validation/offline.md).
Dated storage, initialization, repair, migration, schema and Unicode results are
preserved in the
[configuration evidence](evidence/offline/native-configuration-validation.md).
Those results apply to the recorded source revision and do not replace live
backend, driver or authorization qualification.

## References

- [Rust Unix file-open flags](https://doc.rust-lang.org/std/os/unix/fs/trait.OpenOptionsExt.html)
- [Unicode category library and data version](https://docs.rs/crate/unicode-general-category/1.1.0)
- [Python printable-character semantics](https://docs.python.org/3.14/library/stdtypes.html#str.isprintable)
