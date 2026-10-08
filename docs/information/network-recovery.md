---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "network-recovery",
  "kind": "information",
  "version": 3,
  "title": "Local Raspberry Pi network recovery",
  "status": "accepted",
  "owner": "semcod/fixpi",
  "scope": "repository",
  "created": "2026-10-08",
  "updated": "2026-10-08",
  "review_after": "2026-10-22",
  "source_revision": "355f63a1e655936062b132b7e829f747e594c099",
  "affected_repositories": [
    "semcod/fixpi"
  ],
  "evidence": [
    "https://github.com/maskservice/c2004/issues/475",
    "repo://semcod/fixpi/fixpi/contracts/adoption.lock.json",
    "repo://semcod/fixpi/tests/test_network_recovery.py",
    "repo://semcod/fixpi/tests/test_adapters.py"
  ]
}
---

<!-- docs:section purpose -->
## Purpose and result

FixPi provides local network diagnosis and a bounded DHCP repair on Raspberry Pi systems managed by NetworkManager. All adapters use one dispatcher and the `fixos.orchestrator.executor.CommandExecutor` dependency. No SSH agent, generic executor or LLM repair engine is copied from the existing `pyfunc/fixpi` checkout, whose unrelated work remains untouched.

FixPi is installed and running on the intended DisplayNet RPi5. Its Ethernet has carrier, DHCP and named SSH/HTTP reachability through `displaynet.local`. C2004 network DevTools is deployed on the development PC and Pi. The current selected profile already has the desired portable settings, so its fresh plan contains no changes and no physical repair was applied. Protected publication of this new repository remains pending PLF-3009; runtime deployment and source merge are separate results.

<!-- docs:section scope -->
## Scope and boundaries

Diagnosis reads the running board identity, boot ID, root UUID, physical Ethernet interfaces, current MAC, carrier, IPv4/IPv6 addresses/routes, selected Ethernet profile, relevant current-boot PHY messages and service state. Multiple interfaces or profiles require explicit selection. Wi-Fi secrets, full journal contents and arbitrary shell input are not exposed.

A plan binds the selected profile to the current board, boot, MAC and original properties. It expires after five minutes. Applying it clears the interface/MAC pin and static addresses/gateway/DNS in that profile, uses permanent MAC and automatic DHCP identities, preserves the current hostname and activates the selected Ethernet interface. An installed Avahi service is started when needed; its previous inactive state is retained for undo. No hostname, machine ID, SSH host key, firewall, firmware, container image, application database or other network profile is rewritten.

A missing PHY, missing carrier, absent NetworkManager, missing identity or unavailable kernel diagnostics blocks automatic configuration repair. An earlier SD profile bound to eth0 does not by itself prove a MAC mismatch. A `Could not attach PHY` error requires cold power or hardware investigation; changing DHCP cannot create a missing physical PHY.

<!-- docs:section content -->
## Installation and C2004 integration

Build the offline bundle on a connected development machine, selecting the target CPython version (`313` for the observed Debian 13 Pi):

```sh
sh scripts/build-offline-bundle.sh /absolute/private/rpi5-bundle 313
```

The bundle contains the universal FixPi wheel, dependencies downloaded for aarch64, service/socket files, installer, first-boot bootstrap and SHA-256 file manifest. The bootstrap checks every bundled artifact, invokes the installer through `sh` even if a copy lost executable mode, installs with the native Pi Python, checks socket health and saves a read-only diagnosis before marking installation complete. The builder explicitly installs both scripts with mode 0755. A real shell execution test covers a bundle path containing spaces, a non-executable installer and a tampered artifact; syntax checking alone did not catch the earlier bootstrap defect. It does not apply network changes at boot. On the Pi host, with python3-venv, NetworkManager, Avahi and busctl installed:

```sh
sudo sh /absolute/rpi5-bundle/install-local.sh /absolute/rpi5-bundle pi
```

The installer creates a dedicated `/opt/fixpi/venv`, the fixpi group and a systemd socket. Socket activation supplies fd 3; mode 0660 and the group control local access. There is no public TCP listener and no requirement for a LAN address or TLS to call this host-local service. A user added to the group must reopen its session. Keep the old `pyfunc/fixpi` package in another environment because both tools use the fixpi CLI/import namespace.

Include C2004's optional `compose.fixpi.yml` overlay alongside the existing Compose inputs. It mounts `/run/fixpi` read-only into the backend and configures FIXPI_SOCKET. The directory must already exist; Compose must not create a substitute directory. The current backend image runs as root and can connect to the permissioned socket; a future non-root image needs the actual host fixpi group added explicitly. No Docker socket or host network namespace is granted to the backend. Follow C2004's runtime lease procedure before recreating services.

On the observed rootless Podman target, C2004 uses Quadlets rather than Compose. Bounded drop-ins mount the local socket and the new router files; `GroupAdd=keep-groups` with crun retains authorized host supplementary groups. Offline staging must preserve original units, image IDs and dirty source. Generated units and actual socket access from the running backend were verified on the Pi. This target has an owned socket override `SocketGroup=pi`, after verifying that the primary pi group has no additional members; root owns the socket with mode 0660. This permits its already-running user manager to connect without reboot or session group refresh. Generic installation uses the fixpi group. The frontend override invokes nginx directly because the stored image entrypoint otherwise tries to modify read-only mounted assets. Frontend assets built from published C2004 f331c44 are architecture independent; an offline bind does not rebuild or alter stored ARM images.

Menu migration `012_add_fixpi_network_menu` inserts an idempotent entry in existing DevTools menus. It preserves custom entries. A direct link on the DevTools page is also available. Every proxy operation requires an authenticated C2004 system session. Missing service/socket returns an explicit unavailable message; it does not fall back to the backend container's network.

<!-- docs:section interfaces -->
## CLI, REST, URI, natural language and MCP

CLI commands: `fixpi network diagnose`, `plan`, `apply PLAN_UUID`, `status PLAN_UUID`, `rollback PLAN_UUID`. Diagnosis supports `--local` for read-only command-line use without the daemon. Selection uses `--interface` and `--profile-uuid`. The default client socket is `/run/fixpi/fixpi.sock`; shell completion follows Click's normal CLI support.

The REST API provides POST `/api/v1/dsl`, POST `/api/v1/query`, GET `/api/v1/schema` and GET `/healthz`. A canonical command is:

```json
{"entity":"network","operation":"custom","customOperation":"plan","arguments":{"interface":"eth0"}}
```

An action URI is `fixpi://network/plan?interface=eth0`. Each result uses the adopted DSL result envelope and carries a trace ID/receipt URN. The registry describes all five actions across REST, CLI and MCP, with menu bindings. The MCP entry point `fixpi-mcp` uses the official SDK v2 stdio transport and calls the same local service; it does not execute a second repair implementation.

Deterministic PL/EN queries include `sprawdź sieć`, `diagnozuj sieć`, `napraw sieć`, `diagnose network`, `repair network` and `plan network repair`. Repair requests prepare a plan first. Unsupported requests are rejected; no free-form shell or automatic LLM fallback is enabled. This is a bounded adoption of the schemas/registry and deterministic interfaces, not a claim of every optional NL standard profile.

Adopted schema revisions and SHA-256 digests are in `fixpi/contracts/adoption.lock.json`: nl-dsl-llm at `0210ce8d5ba17e43a3d2415c88ec5d066edfe881`, nl-api-llm at `1d54150bcda25321f4c3c5502f35adf8a4881a4e`, nl-uri-dsl-llm at `2de9cab701466f4928f93e20269057aed7d6a237`. These were read from immutable published Git objects, not mutable source files.

<!-- docs:section recovery -->
## Outcome verification and rollback

The daemon serializes mutations, persists original properties before changing them, creates a NetworkManager checkpoint for only the selected device and sets automatic rollback after 120 seconds. [NetworkManager documents the bounded checkpoint and rollback API](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.html). After activation, FixPi checks carrier, a global address, a route on that interface, Avahi and local hostname resolution to its own address. This proves local observations; it does not prove that every LAN peer or another VLAN can reach it.

On a failed activation or post-check, FixPi restores the original selected properties and rolls back the checkpoint. A failure to restore is recorded as rollback_required, never success. Persistent receipts under `/var/lib/fixpi` have mode 0600. The checkpoint is maintained by NetworkManager and survives loss of the FixPi worker until its timeout; daemon receipts may remain applying after such a crash and need reconciliation. No blind mutation retry is performed.

After a lost response use `fixpi network status PLAN_UUID` or “Odczytaj wynik” in DevTools. The page retains the correlation ID in the URL and reads status on reopening without applying a repair. Manual rollback refuses a changed machine, boot, MAC or profile; it is not authority to overwrite another user's later configuration. External NetworkManager clients do not share FixPi's advisory lock, so arbitrary concurrent external profile changes are outside this serialized service boundary.

<!-- docs:section evidence -->
## Verification and remaining deployment work

Twenty FixPi tests cover stale old-MAC/static-subnet configuration, profile mutation and rollback, missing PHY/carrier, changed target, expired/repeated plans, injection/path rejection, schema digests, REST/URI/NL dispatch, an in-process MCP protocol client, the real nmcli offline parser and shell bootstrap execution. The CLI uses comma-separated `eth*,en*` for nmcli; semicolons belong to keyfile serialization, not this CLI argument. C2004 tests cover session authorization, Unix-socket transport, absent daemon, menu migration on isolated synthetic SQLite tables, UI gating, safe text rendering and URL selection state. Native acceptance on 2026-10-08 verified:

- Root UUID `493d6733-2a8b-482b-b39f-a7ecc1ce8863`, boot ID `4c7e6787-a614-44c8-ae18-d483a2e10a24`, MAC `88:a2:9e:de:cb:20` and carrier 1. The existing trusted displaynet.local SSH host key was checked; no address was stored in configuration.
- An offline bundle with 48 ARM/universal wheels installed with the native Pi Python. Bootstrap, socket and daemon are active; the read-only first-boot diagnosis and install-complete marker exist.
- Native CLI diagnosis and planning succeeded with no blockers; the existing profile required no changes. A real selected-device NetworkManager checkpoint was created with a 120-second timeout and destroyed without modifying or activating a profile.
- The official MCP SDK client connected through actual SSH stdio to `fixpi-mcp`, listed all five tools and called network_diagnose successfully against the host daemon.
- The rootless C2004 backend reached the host Unix socket and received HTTP 200 health. The Pi frontend and API health responded through the canonical hostname. Local and Pi builds identify published C2004 commit f331c44.
- Actual Chromium acceptance on both PCs returned page HTTP 200, displayed the diagnosis control, kept apply disabled and recorded no JavaScript page errors. Anonymous diagnosis returned HTTP 401 on both. A system-password session is required; authenticated browser repair was not claimed or bypassed.

Private deployment receipts and screenshots are kept under the C2004 primary checkout's ignored `.subactor/receipts/PLF-3007-*` paths. No physical Ethernet configuration was changed by acceptance. The menu migration was tested on synthetic SQLite only; the actual application database was preserved and the deployed DevTools root supplies its direct link.

<!-- docs:section limitations -->
## Limits of the observed result

The current native boot detects Ethernet and has carrier and DHCP. Earlier saved missing-PHY or no-carrier boots are distinct observations; they do not prove a MAC mismatch or a permanent board fault. Reaching this Pi now does not prove every fleet device, VLAN or moved board/card combination works.

The independent protected Validator preflight still reports PUBLICATION_PROFILE_MISSING for semcod/fixpi, authority NONE and no execution/merge permission. Request PLF-3009 preserves the required next action. C2004 integration f331c44 was published on main; FixPi branch commits remain local and no FixPi PR or remote merge exists. Fleet-wide TLS and the broad hardcoded-address audit remain separate PLF-2987 work. These C2004 frontends currently use HTTP; the host-local FixPi Unix socket has no LAN listener.

<!-- docs:section next_actions -->
## Next actions

Complete the independent protected publication registration through PLF-3009 and publish the validated FixPi source through that controller. Keep future offline bundles built from the corrected scripts. Use a fresh identity-bound plan only when a real repair is needed; reconcile status after a lost response. Complete authenticated system-session acceptance when its existing credentials are available, and continue the separate fleet discovery/TLS work without treating this host's acceptance as fleet-wide completion.
