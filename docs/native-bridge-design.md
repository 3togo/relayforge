# Existing-bridge sharing contract

Native create_ap can attach an owned virtual AP child to an existing
administrator-managed Linux bridge. The feature is experimental and requires
`--allow-existing-bridge`; packaged units omit the flag. It does not create a
bridge, migrate an upstream or take ownership of the administrator's bridge.

## Supported case

`INTERNET_IFACE` must already name an active independent Linux bridge. The
selected Wi-Fi parent must be separate, `NO_VIRT` must be `0`, and the radio plan
must permit an owned virtual AP. The bridge must have an administrator-assigned
MAC (`addr_assign_type=3`); automatic bridge MAC selection is refused because
port changes can recalculate bridge identity.

Preflight captures boot and network-namespace identity, bridge ifindex/MAC/link
kind, parent PHY/device identity and the owned child token. It rejects renamed or
replaced links, foreign children, an AP already attached to a master, a
non-bridge upstream and ambiguous observations. An interface name or configured
`BRIDGE_IFACE` string alone never establishes ownership.

No upstream unmanagement, address/route movement, STP/forward-delay change,
bridge creation/deletion, sysctl/module operation, VLAN/netfilter change or
firewall-policy rewrite is part of this mode. RelayForge acquires no local DHCP,
DNS, NAT or forwarding lease. The administrator remains responsible for bridge
connectivity, addressing and any DHCP service.

## Attachment states

[`ap_runtime/network/bridge.rs`](../crates/relayforge-service/src/ap_runtime/network/bridge.rs)
owns the plan and versioned attachment journal.

1. **Prepared:** bridge/parent identities and child-creation intent are durable;
   no membership change is authorized for a foreign or already-mastered child.
2. **Child owned:** the created child's identity and original absence of a master
   are recorded before attachment.
3. **Attach requested:** write-ahead authorization is durable before changing
   membership or launching hostapd. A lost reply or crash requires kernel
   observation, not an assumption that nothing happened.
4. **Attached:** the recorded child, bridge and membership must match before AP
   readiness is reported. Hostapd names the same frozen bridge.
5. **Detach requested:** intent is durable before stopping a daemon that may
   change membership. Cleanup re-observes after exit and changes only the owned
   child's membership.
6. **Clean:** the owned daemon and child must be absent and no attachment or
   acquired lease may remain before evidence is discarded.

The final daemon exec gate, readiness and monitoring recheck attachment. Recovery
still runs if the service opt-in is removed, and active settings edits cannot
redirect cleanup away from its frozen plan.

## Failure semantics

An external master change, link replacement, unknown daemon launch, changed
namespace/provider ownership or failed membership observation retains evidence.
Cleanup never flushes routes, deletes a bridge, detaches unrelated ports or treats
a name match as ownership. It handles both hostapd detaching during owned shutdown
and a child that remains attached.

An unexplained detach observed before durable Stop retains evidence. A
spontaneous hostapd exit that already removed membership may therefore require
inspection rather than a guessed successful cleanup. Repeated cleanup after a
confirmed owned stop is idempotent; a reappeared child is refused.

Names and identities are rechecked, but these checks do not provide atomic
exclusion against another administrator. New bridge creation and upstream
migration remain unsupported until they have a separate opt-in and complete
restore model.

## Validation boundary

Offline tests cover durable phases, child creation, lost command replies, daemon
exec failure, Stop before readiness, sleep/resume, supervisor death, provider and
link replacement, foreign children, corrupt journals and NAT/no-sharing
regressions. They use simulated kernel state and disposable daemons.

Real hostapd traffic, administrator-supplied DHCP, VLAN/STP behavior, driver
support and kernel/provider races still require an isolated system and dedicated
radio. See the [offline runbook](validation/offline.md) and dated
[bridge evidence](evidence/offline/native-bridge-validation.md).

## References

- [Linux bridge ID selection](https://raw.githubusercontent.com/torvalds/linux/master/net/bridge/br_stp_if.c)
- [`ip-link` child master operations](https://man7.org/linux/man-pages/man8/ip-link.8.html)
- [Native feature policy](native-feature-policy.md)
- [create_ap runtime](native-create-ap-runtime.md)
