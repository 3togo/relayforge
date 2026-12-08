# Guided setup for separate Internet and hotspot adapters

The tray and settings editor offer **Set up two Wi-Fi adapters…**. The dialog
selects an Internet adapter and a hotspot adapter, explains the planned role
change and asks for confirmation before reading saved credentials or changing
networking. This flow is specific to the native NetworkManager backend with
`BACKEND=networkmanager`.

## Device selection

Selection uses NetworkManager's AP capability, managed/connected state and
kernel PHY identities. It does not infer support from a vendor, model, bus type
or interface name. An idle AP-capable radio is preferred so the current Internet
connection can remain in place. Otherwise an idle radio that sees the current
SSID may take over Internet, freeing the connected AP-capable radio for sharing.
Discovery inspects existing scans without starting a new scan.

Networks with manually assigned addresses require manual connection setup to
avoid duplicating an address across adapters. A gateway is required before the
old connection is disconnected; this proves route configuration, not Internet
reachability or captive-portal acceptance. A hotel or similar network may require
a separate sign-in for the other adapter's MAC address.

## Authorization and connection transfer

The confirmed plan runs through the fixed root-owned
`relayforge-adapter-setup` helper and the existing `.manage` Polkit action. Its
isolated Python entry point ignores caller-controlled import paths, accepts only
the confirmed plan and rediscovers devices before changing anything. Subsequent
D-Bus calls are noninteractive, avoiding separate administrator prompts for the
NetworkManager and RelayForge steps. Canceling authorization never starts an
unprivileged fallback or relaxes system-wide NetworkManager policy.

NetworkManager supplies available saved secrets. The helper copies the current
connection into a temporary profile, removes old device/band/BSSID bindings and
connects the Internet adapter first. The original saved profile is unchanged.
Credentials are never displayed, logged or placed in command arguments.
Agent-owned secrets may still require NetworkManager's normal prompt.

A NetworkManager checkpoint covers the two selected devices with timed rollback.
The transferred profile is volatile and does not autoconnect: it remains usable
while the app is open, survives app exit while connected and is removed when it
disconnects. The original saved network remains available for future setup.

If setup fails, the helper stops owned sharing, restores prior role settings and
rolls back the checkpoint. Unconfirmed recovery is reported explicitly. If the
desktop process dies, NetworkManager's checkpoint timeout restores connections;
saved role settings may still need to be set again. Setup is never silently
repeated after reboot.

## Saved configuration and startup

Accepted setup saves:

```text
NM_SEPARATE_RADIOS=1
WIFI_IFACE=<hotspot adapter>
INTERNET_IFACE=<connected Wi-Fi Internet adapter>
```

This explicit option preserves the previous behavior of existing configurations,
where `INTERNET_IFACE` alone did not select NetworkManager's upstream radio. The
dedicated hotspot uses the physical hotspot interface and does not require a
virtual AP interface or AP+STA concurrency. Start checks radio permissions, AP
channels, device identities and upstream association. Monitoring continues to
verify the hotspot connection, radio permissions, channel and device identity.
The hotspot stays active if the Internet adapter disconnects or roams. Shared
IPv4 follows the host's default routing, including existing VPN policy, when
connectivity returns.

Existing band, channel, SSID and password settings are preserved. Stop and
recovery delete only the marked hotspot profile and preserve both physical
interfaces. Dedicated ownership records use version 2; stop sharing before
downgrading to an older service.

See [native NetworkManager](native-networkmanager.md) for activation and journal
semantics, [configuration](native-configuration.md) for storage rules and
[architecture](architecture.md) for authorization.
