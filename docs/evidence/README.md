# Historical validation evidence

These reports are immutable, source-bound records. They preserve the dates,
source/tree identities, environments, commands, totals and limitations of the
runs they describe. Moving them into this archive changes only relative link
targets where necessary; it does not turn an old result into evidence for newer
code.

For reproduction procedures, use the [maintained validation runbooks](../validation/README.md).
When behavior changes, update the maintained documentation and add a new dated
report rather than editing an old result.

## Offline reports

- [First Rust service milestone](offline/validation.md)
- [Backend audit validation](offline/backend-audit-validation.md)
- [Configuration/storage validation](offline/native-configuration-validation.md)
- [Radio validation](offline/native-radio-validation.md)
- [create_ap supervision validation](offline/native-create-ap-validation.md)
- [Recovery validation](offline/native-recovery-validation.md)
- [Firewall validation](offline/native-firewall-validation.md)
- [Network-state validation](offline/native-network-state-validation.md)
- [Device-ownership validation](offline/native-device-ownership-validation.md)
- [Daemon validation](offline/native-daemons-validation.md)
- [Startup-radio validation](offline/native-startup-radio-validation.md)
- [Instance validation](offline/native-instance-validation.md)
- [Suspend validation](offline/native-suspend-validation.md)
- [Suspend race audit](offline/native-suspend-audit.md)
- [Suspend audit validation](offline/native-suspend-audit-validation.md)
- [Deployment validation](offline/native-deployment-validation.md)
- [Deployment audit validation](offline/native-deployment-audit-validation.md)
- [Live-deployment validation](offline/native-live-deployment-validation.md)
- [NetworkManager validation](offline/native-networkmanager-validation.md)
- [Band-switch validation](offline/native-band-switch-validation.md)
- [Existing-bridge validation](offline/native-bridge-validation.md)
- [Driver/security validation](offline/native-driver-security-validation.md)
- [Regulatory/firewall validation](offline/native-regulatory-firewall-validation.md)
- [Tray feedback validation](offline/tray-feedback-validation.md)
- [Feature-parity Phase 1 validation](offline/feature-parity-phase1-validation.md)

## System reports

- [Native system integration](system/native-system-integration-validation.md) and
  [JSON receipt](system/native-system-integration-validation.json)
- [Live tray authorization](system/native-tray-auth-live-validation.md)

The canonical reproduction procedure is
[`tools/system-validation/README.md`](../../tools/system-validation/README.md).

## Physical reports

- [Read-only physical radio validation](physical/physical-radio-validation.md)

This report covers live capability inspection and planning only. Separate
physical traffic/suspend results are recorded in the qualification reports below.

## Qualification reports

- [Merged-source qualification, 2026-10-31](qualification/merged-system-qualification-20261031.md)
  and [JSON receipt](qualification/merged-system-qualification-20261031.json)
- [Committed-package qualification, 2026-11-06](qualification/committed-system-qualification-20261106.md)
  and [JSON receipt](qualification/committed-system-qualification-20261106.json)
- [669175f qualification, 2026-11-06](qualification/qualification-669175f-20261106.md)
  and [JSON receipt](qualification/qualification-669175f-20261106.json)
- [9526f6d installed-system and physical qualification, 2026-11-07](qualification/qualification-9526f6d-20261107.md)
  and [JSON receipt](qualification/qualification-9526f6d-20261107.json)

Read each report's limits. In particular, idle package lifecycle, one physical
create_ap configuration and simulated backend behavior are distinct scopes.

## Legacy design records

- [Backend audit](legacy/backend-audit.md) — historical findings and migration
  boundaries; use [architecture](../architecture.md) and the
  [feature parity matrix](../feature-parity-matrix.md) for current status.
- [Feature parity plan](legacy/feature-parity-plan.md) — historical ordered work;
  not a maintained task list.
