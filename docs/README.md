# RelayForge documentation

This directory separates maintained behavior and operations guidance from dated,
source-bound validation evidence. Start with the project README for installation
and normal desktop use; use these pages for architecture, backend selection,
maintenance and qualification.

## Architecture and contract

- [Architecture](architecture.md) — current component boundaries, request path,
  runtime modes, authorization and validation limits.
- [Canonical D-Bus contract](../crates/relayforge-core/dbus-contract.json) —
  machine-readable identity, ten methods and three signals.
- [Contract source](../crates/relayforge-core/src/contract.rs) and
  [cross-language checks](../tests/test_contract.py) — canonical Rust definition
  and conformance tests.
- [Feature parity matrix](feature-parity-matrix.md) — native, retained and
  outstanding behaviors against Wi-Fi Relay `12f9f78`.

## Configuration and backends

- [Configuration and migration](native-configuration.md) — literal config files,
  validation, secure storage, initialization and offline repair/migration.
- [Legacy configuration migration](legacy-config-migration.md) — conversion from
  pinned Wi-Fi Relay configuration data.
- [Native NetworkManager](native-networkmanager.md) — NetworkManager-owned
  upstream/downstream coordination, journals and explicit band switching.
- [Two-adapter setup](desktop-adapter-setup.md) — guided transfer to separate
  Internet and hotspot Wi-Fi adapters.
- [Native create_ap](native-create-ap.md) — create_ap-style AP operation,
  supervisor lifecycle and deployment entry points.
- [create_ap runtime reference](native-create-ap-runtime.md) — processes,
  daemons, leases, devices, firewall, network state and recovery.
- [Band switching](native-band-switch.md) — experimental explicit upstream
  reconnect policy and durable recovery.
- [Existing-bridge design](native-bridge-design.md) — opt-in attachment to an
  administrator-owned bridge and owned-child cleanup.

## Radio, policy and lifecycle

- [Native radio inspection](native-radio.md) — capabilities, regulatory and
  channel checks before activation.
- [Wi-Fi radio watch](native-radio-watch.md) — behavior when the radio is
  disabled while sharing.
- [Suspend and resume](native-suspend.md) — retention and cleanup of authorized
  sharing intent across sleep.
- [Native feature policy](native-feature-policy.md) — defaults, explicit opt-ins,
  refusals and compatibility boundaries.
- [Driver security audit](native-driver-security-audit.md) — hostapd/driver
  execution boundaries and retained driver-specific limits.
- [Regulatory and firewall policy](native-regulatory-firewall-policy.md) —
  administrator-owned policy, country requirements and firewalld behavior.

## Desktop, packaging and deployment

- [Project README](../README.md) — user-facing setup, controls and backend
  selection.
- [Packaging support](packaging-support.md) — Debian package scope, companion
  packages, support limits and lifecycle cautions.
- [Native deployment](native-deployment.md) — image installation, upgrade,
  rollback and recovery tooling.
- [Live deployment](native-live-deployment.md) — controlled host handover and
  journaled maintenance.
- [Optional NetworkManager applet integration](../integration/nm-applet/README.md)
  — downstream patch scope and build requirements.

## Validation and evidence

- [Maintained validation runbooks](validation/README.md) — how to reproduce
  offline, VM/system and physical checks; these pages do not assert a new test
  result.
- [Historical evidence index](evidence/README.md) — immutable dated reports and
  receipts with their original source identities, totals and limitations.

When adding a validation result, record the source commit/tree, environment,
commands, totals and limits in the appropriate evidence category. Do not rewrite
an old report to describe newer code. When behavior changes, update the
maintained page and add a new dated evidence entry instead.
