# Experimental upstream band switching

`SwitchBandAndReconnect` moves the connected NetworkManager upstream to a
permitted BSSID of the same network so a later hotspot Start can use a compatible
channel. It never runs as part of ordinary Start. The implementation lives in
[`band_switch.rs`](../crates/relayforge-service/src/band_switch.rs) and uses the
NetworkManager D-Bus API directly, without `nmcli`, a shell or credentials in
argv.

## Enablement and preconditions

Append `--allow-band-switch` to either native service command to enable the
operation. Packaged units omit the flag. The request also requires `.manage`
Polkit authorization and is refused while sharing is active, desired active,
starting/stopping, suspended or waiting on cleanup.

The configured `WIFI_IFACE` must have a connected infrastructure Wi-Fi profile.
Profiles that pin a band, BSSID or nonzero channel are refused; edit such a
profile explicitly before using this operation. The controller does not request
secrets, change autoconnect or create a checkpoint.

## Selection and activation

1. Validate the requested band (`2.4` or `5`) and capture the provider, device,
   profile and current association identity.
2. Request a scan and wait for a newer `LastScan` value. Preparation is bounded
   to 12 seconds.
3. Re-read radio capabilities and at most 128 access points. Candidates must be
   infrastructure APs with the exact same SSID, the requested band, a frequency
   permitted for AP use and a `LastSeen` value no more than 45 seconds old.
4. Select the strongest candidate with a deterministic BSSID tie-break. If the
   current association already satisfies the request, no activation is needed.
5. Recheck provider, device, profile fingerprint and original association. Write
   the durable intent before calling `ActivateConnection` with the existing
   profile, exact device and selected AP.
6. Verify the returned activation identity and the actual profile, SSID, BSSID
   and frequency. Association verification is bounded to 10 seconds. A method
   return alone is not success.

The saved profile is never edited. There is no volatile-copy fallback that pins
a temporary band, and no `Update`, `Save` or `GetSecrets` call. A successful
switch invalidates any sleep/resume intent tied to the previous association.

## Durable recovery

The private journal binds the D-Bus bus GUID and NetworkManager owner, device
identity, profile path/UUID and semantic settings fingerprint, original/target
AP identities and transaction phase. It contains no plaintext SSID or
credentials. NetworkManager's timestamp and seen-BSSID metadata are excluded
from the profile fingerprint; other saved settings must remain unchanged.

| Phase | Recovery behavior |
| --- | --- |
| `Prepared` | Request acceptance is unknown; retain evidence and refuse blind activation |
| `Switching` with returned activation identity | Restore only if provider, device, profile and exact returned activation still match |
| `RestorePrepared` | Restoration acceptance is unknown; retain evidence and do not retry blindly |
| `Restoring` with returned activation identity | Verify the original association; clear only after proof, without another activation |

Stop or sleep cancels the request. A confirmed owned activation can be restored
to the original AP. A crash during restoration verifies an already returned
activation instead of issuing another one. Profile, provider, device or
activation changes retain the journal rather than overwriting foreign state.
Pending recovery blocks Start and configuration changes and is checked at service
startup even if the opt-in was removed.

## Limits

NetworkManager has no atomic activate-if-current operation. Identity checks
reduce risk but cannot exclude another client acting between the final
observation and activation, so the opt-in requires a controlled session.
Real association, provider races, driver roaming and traffic need a dedicated
radio bench. The pinned-profile editing fallback is not implemented.

Offline coverage uses a simulated provider and private D-Bus sessions. See the
[band-switch validation runbook](validation/offline.md) and the dated
[band-switch evidence](evidence/offline/native-band-switch-validation.md).

## References

- [ActivateConnection](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.html)
- [Wireless device API](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/gdbus-org.freedesktop.NetworkManager.Device.Wireless.html)
- [AccessPoint API](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.AccessPoint.html)
- [Settings connection API](https://networkmanager.dev/docs/api/latest/settings-connection.html)
