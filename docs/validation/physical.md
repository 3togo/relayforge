# Physical validation runbook

Physical checks are controlled operator procedures, not an automatic test mode.
Read-only diagnostics may be run without changing networking. Activation,
reassociation, firewall, interface or suspend testing requires explicit
authorization, a dedicated test window and a recovery plan.

## Read-only radio checks

Build the candidate executable and record its source and SHA-256. Then run:

```sh
target/release/relayforge-service --inspect-radio IFACE
target/release/relayforge-service --preflight-radio /absolute/private-config
```

These commands use bounded read-only `iw` queries and exit before D-Bus service
construction. Capability output includes the upstream SSID/BSSID and must be
handled as private operational data. A preflight plan is not activation proof;
`switch_upstream: true` means the plan must not be applied implicitly.

Capture before/after association, profile UUID/type inventory, addresses, routes,
regulatory output, rfkill state and service status. Confirm the existing station
connection and installed service are unchanged.

## Controlled activation and traffic

Use a dedicated adapter or isolated network environment. Do not use the
operator's only active Wi-Fi connection as an expendable fixture. Before any
mutation:

1. Record source/package/executable hashes, OS/kernel/driver/firmware, adapter,
   client and backend mode.
2. Save private before-state snapshots and define exact cleanup commands.
3. Verify radio/regulatory/firewall policy and ownership preconditions.
4. Start only the selected backend, then verify interface identity, observed
   band/channel, hostapd/NetworkManager ownership and service status.
5. Associate a test client and verify DHCP, gateway reachability, DNS through the
   gateway and HTTPS with certificate/hostname verification. Record client lease
   visibility and throughput only if measured.
6. Exercise Stop, restart, cancellation and recovery boundaries separately.
7. Test suspend/resume only with RTC/wake support and a measured interval; verify
   cleanup before sleep and the intended manual or authorized recovery behavior
   after wake.
8. Stop sharing and prove removal of owned interfaces, profiles, daemons, leases,
   firewall rules and journals. Restore and verify the original host/client state.

For band switching or existing-bridge mode, use a dedicated radio/network bench
and follow the transaction-specific journal and provider identity limits. Do not
delete uncertain evidence to make cleanup appear successful.

## Reporting

Publish a sanitized report with exact environment, commands, results, totals,
source/package identities and limits. Keep raw captures, credentials, network
identifiers, device IDs and logs outside Git. State which combinations were not
tested: other drivers/bands, AP+STA, automatic restart, active-sharing upgrades,
interactive Polkit agents and long-running operation are common limits.

The [physical radio report](../evidence/physical/physical-radio-validation.md)
records a read-only example. The
[9526f6d qualification](../evidence/qualification/qualification-9526f6d-20261107.md)
records a separate dedicated-adapter create_ap traffic/suspend example. Neither
is a reusable certification for later code or different hardware.
