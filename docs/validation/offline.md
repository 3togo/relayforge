# Offline validation runbook

Offline checks build the workspace and exercise protocol, storage, desktop and
simulated networking behavior. They do not install packages, start a real hotspot
or mutate host networking. Use `~/venv` for Python commands.

## Full bounded runner

```sh
~/venv/bin/python tools/check-offline.py \
  --output-dir artifacts/validation
```

The runner creates a new `offline-*` directory containing per-check logs and
`validation.json`. It records a source-file manifest, a source-derived Cargo
target identity, environment data and each check's exit code, duration and test
summary. It builds all workspace targets in release mode with locked offline
Cargo dependencies, runs Rust tests and discovers `tests/test_*.py` under a
private D-Bus session. It also checks desktop contracts, pinned vendor provenance
and downstream integration provenance.

A run is a full Python suite only when no `--python-pattern` is supplied. For a
focused iteration, repeat the option:

```sh
~/venv/bin/python tools/check-offline.py \
  --python-pattern 'test_contract.py' \
  --python-pattern 'test_config*.py' \
  --output-dir artifacts/validation-focused
```

Use `--with-applet` to add the optimized and ASan/UBSan GTK3/Jansson applet
harness. Use a fresh output directory for each recorded run; the runner creates
a unique child directory, but separate parent directories make receipts easier
to audit.

## Additional quality gates

The bounded runner does not itself guarantee rustfmt or Clippy. Run and record
them separately when claiming those gates:

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --all-targets --locked
```

Build the examples used by differential tests when running outside the full
runner:

```sh
cargo build --workspace --all-targets --locked
```

## Focused areas

- Contract: `tests/test_contract.py`, the core contract test and D-Bus integration
  tests.
- Configuration/storage/migration: `tests/test_config*.py` and core schema tests.
- Native create_ap runtime: `tests/test_create_ap*.py`, `tests/test_ap_*.py` and
  related daemon/network/recovery modules.
- Native NetworkManager and band switching: `tests/test_networkmanager.py` and
  `tests/test_band_switch.py`.
- Radio and suspend: `tests/test_radio*.py`, `tests/test_suspend.py` and
  `tests/test_sleep_audit.py`.
- Packaging/deployment: package-hook, builder and deployment fixture modules.
- Desktop: `tools/check-desktop.py`, the Python desktop suite and Node tray tests.

Private-bus fixtures may create disposable processes, temporary files and
session buses. They must not contact the system NetworkManager service or run
real `iw` mutations. A failed check remains failed even if a later diagnostic
candidate passes; record both accurately.

## Evidence

Published offline results are indexed in the
[evidence archive](../evidence/README.md#offline-reports). Preserve the runner's
`validation.json`, source receipt, logs and executable/package hashes with the
run. Do not copy private configuration or network inventories into Git.
