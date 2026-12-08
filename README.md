# RelayForge

RelayForge shares a Linux Internet connection over Wi-Fi while retaining the
Wi-Fi Relay desktop controls and D-Bus identity. A Rust service owns
configuration, authorization, radio inspection, lifecycle state and status;
the selected backend owns network activation.

- **NetworkManager** coordinates an existing upstream and downstream
  NetworkManager activation without a Python networking worker.
- **create_ap** supervises `iw`, `ip`, `hostapd`, `dnsmasq` and scoped firewall
  transactions in Rust.
- **Compatibility** retains the pinned Python/GLib worker for controlled
  migration.

Native backends are opt-in through the configuration `BACKEND` and matching
systemd unit. Start with the [documentation index](docs/README.md),
[architecture](docs/architecture.md) and
[configuration guide](docs/native-configuration.md).

## Authorization

The existing desktop API is unchanged:

- Active local users may **Start** and **Stop** an already configured hotspot
  without an administrator password.
- Reading or changing credentials, switching bands and other management actions
  require administrator authorization. Successful authorization may be retained
  briefly, subject to local Polkit policy.
- Inactive, remote and sessionless callers do not receive the local-session
  grants.

See [architecture](docs/architecture.md#authorization) and
[packaging support](docs/packaging-support.md) for the exact policy boundary.

## Install and configure

Build packages on the target Debian/Ubuntu distribution and architecture. Install
the base package and its exact-version tray companion together:

```sh
sudo apt install ./relayforge_VERSION_ARCH.deb ./relayforge-tray_VERSION_all.deb
```

Installation does not create credentials, enable a service or start sharing.
Choose the real Wi-Fi adapter and initialize a new configuration explicitly:

```sh
# NetworkManager backend
sudo /usr/lib/relayforge/relayforge-service --init-config /etc/wifi-hotspot.conf \
  --wifi-interface wlp2s0 --backend networkmanager
sudo systemctl daemon-reload
sudo systemctl start relayforge-native.service

# Alternative create_ap backend
sudo /usr/lib/relayforge/relayforge-service --init-config /etc/wifi-hotspot.conf \
  --wifi-interface wlp2s0 --backend create_ap
sudo systemctl daemon-reload
sudo systemctl start relayforge-create-ap.service
```

Use one initialization command, not both. Existing configuration is never
replaced; its `BACKEND` must match the selected service. Initialization creates a
random private passphrase without printing it.

For separate Internet and hotspot Wi-Fi adapters, follow the
[guided adapter transfer](docs/desktop-adapter-setup.md). For literal configuration
fields, migration and obsolete-interface repair, see
[configuration and migration](docs/native-configuration.md).

Open **RelayForge Settings** from the application menu or run
`wifi-hotspot-settings`. With the tray companion installed, start the tray as the
desktop user with `relayforge-tray`; it is not run with `sudo`. The tray starts at
graphical login according to the saved desktop preference.

## Backend guides

| Mode | Guide | Operational reference |
| --- | --- | --- |
| NetworkManager | [Native NetworkManager](docs/native-networkmanager.md) | [Two-adapter setup](docs/desktop-adapter-setup.md) |
| create_ap | [Native create_ap](docs/native-create-ap.md) | [Runtime reference](docs/native-create-ap-runtime.md) |
| Compatibility | [Architecture](docs/architecture.md#compatibility-mode) | [Legacy configuration migration](docs/legacy-config-migration.md) |

Related policy pages:

- [Radio inspection and preflight](docs/native-radio.md)
- [Suspend and resume](docs/native-suspend.md)
- [Wi-Fi radio watch](docs/native-radio-watch.md)
- [Feature policy and explicit opt-ins](docs/native-feature-policy.md)
- [Driver security](docs/native-driver-security-audit.md)
- [Regulatory and firewall policy](docs/native-regulatory-firewall-policy.md)

Ordinary native Start preserves the saved upstream connection. Band switching
requires the administrator's explicit `--allow-band-switch` opt-in and sharing
must be stopped first. Existing-bridge attachment requires
`--allow-existing-bridge`; packaged units omit both opt-ins.

## Build and validate

Build and test prerequisites include Rust 1.97+, Cargo, Python 3.11+ with
PyGObject/Gio and `dbus-run-session`. The complete desktop runner also needs the
GTK typelibs, Ayatana AppIndicator bindings, Node.js and Debian packaging tools.
The optional C applet harness needs GTK3/Gio/Jansson headers and a C compiler.

```sh
cargo fetch --locked
cargo build --workspace --all-targets --locked
cargo test --workspace --all-targets --locked

# Bounded offline release build, Python/protocol, desktop and provenance checks:
~/venv/bin/python tools/check-offline.py --output-dir artifacts/validation

# Optional optimized and sanitized applet harness:
xvfb-run -a ~/venv/bin/python tools/check-offline.py --with-applet

# Separate formatting and lint gates:
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
```

The offline runner records source hashes, logs and results under the selected
output directory. Repeated `--python-pattern` options select focused modules and
are reported as partial coverage. It uses private buses and simulated networking;
it does not install packages or change host networking.

See the maintained [offline](docs/validation/offline.md),
[system](tools/system-validation/README.md) and
[physical](docs/validation/physical.md) validation runbooks. Dated reports and
receipts remain source-bound under the
[evidence index](docs/evidence/README.md).

## Build Debian packages

On the intended target distribution, as an ordinary user:

```sh
./tools/build-deb.sh
./tools/build-deb.sh --backend create_ap
./tools/build-deb.sh --with-gnome
```

The builder writes packages under `artifacts/deb/`. Use `--output-dir PATH` to
choose another destination, `--binary /absolute/path/relayforge-service` to package
an existing release ELF, or `--version VERSION` to set the Debian version.
Existing packages are preserved unless `--force` is supplied.

The base package contains the selected backend, service, settings editor,
D-Bus/Polkit policies and manuals. The recommended `relayforge-tray` companion
contains tray controls and login integration. `--with-gnome` adds the optional
`relayforge-gnome` companion; `--gnome-login-controls` opts into its first-login
setup. Building or installing a companion does not enable sharing.

See [packaging support](docs/packaging-support.md) and the
[disposable OS integration harness](tools/system-validation/README.md). Stop
sharing and confirm owned cleanup before upgrading, changing backend or removing
the base package. Package hooks reload definitions and restart only an already
active, valid native service; lifecycle failures do not make `dpkg` configuration
fail.

## Desktop and downstream integrations

The maintained settings and tray adapters retain the original desktop identity.
The optional GNOME companion provides Quick Settings and panel controls for its
declared Shell range. A compatible AppIndicator host is required to display the
tray on GNOME.

Optional NetworkManager applet and GNOME Settings patches are development
components, not part of normal native package support:

- [NetworkManager applet integration](integration/nm-applet/README.md)
- [GNOME Settings integration](integration/gnome-settings/README.md)

## Development boundaries

The service preserves the bus name
`io.github.erhanzeyrek.WifiHotspot`, its object path, ten methods and three
signals. RelayForge and Wi-Fi Relay cannot own that name simultaneously.

Compatibility system mode requires a protected installation root containing
`compat/worker.py` and `vendor/wifi-relay/`, plus the matching root-owned mode-0600
configuration with an explicit `PASSPHRASE`:

```text
relayforge-service --system --legacy-root /usr/lib/relayforge
```

Read-only radio diagnostics do not open D-Bus or activate networking:

```sh
target/release/relayforge-service --inspect-radio wlp2s0
target/release/relayforge-service --preflight-radio /absolute/private/hotspot.conf
```

Offline and private-bus fixtures do not establish physical AP operation, driver
compatibility, packet forwarding, interactive Polkit prompts or active-sharing
upgrades. Use controlled hardware and preserve before/after evidence for those
gates. Native mode does not remove administrator ownership of saved upstream
profiles, regulatory settings, firewalld or existing bridges.

## Source and licenses

`vendor/wifi-relay` is an unchanged source snapshot of
[3togo/gnome-wifi-hotspot](https://github.com/3togo/gnome-wifi-hotspot) at
`12f9f78e2cf4e9f41abacf94fbf5f5524bf47814`; `vendor/manifest.json` records its
file hashes. New Rust and adapter code is MIT-licensed. create_ap retains its
BSD-2-Clause notices, the QR encoder its MIT notice and copied AppStream metadata
its CC0 notice. See [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md).
