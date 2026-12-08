# Validation runbooks

These pages explain how to reproduce maintained checks. They do not assert that
a new run passed. Completed runs belong under [historical evidence](../evidence/README.md)
with their source identity, environment, commands, totals and limitations.

Choose the narrowest scope that answers the question:

- [Offline checks](offline.md) — build, schema, protocol, private-bus, desktop,
  packaging and simulated lifecycle checks without host installation or network
  mutation.
- [System integration](../../tools/system-validation/README.md) — the canonical
  disposable-VM procedure for real package, systemd, D-Bus, Polkit and GNOME
  lifecycle checks. The guest must have no wireless radios.
- [Physical checks](physical.md) — controlled read-only radio diagnostics and,
  only with explicit authorization, dedicated-adapter traffic/lifecycle tests.

Do not substitute a fixture or VM result for physical evidence, or a physical
result on one adapter for a driver/distribution support claim. Preserve failed
and diagnostic runs as limitations; do not count them as passing evidence.

## Recording a run

Record at least:

- source commit and tree identity, plus relevant package/executable hashes;
- OS, kernel, Rust/Cargo, Python, D-Bus, systemd, Polkit and desktop versions;
- exact commands, focused patterns and whether the full Python suite ran;
- test totals, failures, skips and diagnostic corrections;
- network/service before-and-after observations appropriate to the scope;
- private artifact location and sanitized receipt hash;
- explicit limits and any unverified hardware, provider or lifecycle path.

Keep raw logs, credentials, SSIDs/BSSIDs, addresses, device identifiers, guest
disks and keys outside source control. Add a new dated report instead of
rewriting an older report to describe newer code.
