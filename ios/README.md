# iOS client

A small SwiftUI app that speaks the same protocol as every other
muse-remote client (`../protocol/PROTOCOL.md`): it connects to the bridge,
renders the `state_snapshot`, follows the broadcast `state` / `display` /
`event` messages, and offers the same controls — hold-to-talk (records an
m4a clip and sends it as a PTT capture), type-a-command, and the
Status / Approve / Stop quick actions. Same session, same feed, same state
as the StickS3 and the laptop page.

**Status: source-complete, not compiled.** There is no Xcode in the build
VM, so this client has never been built or run. Build it on a Mac:

## Build steps (Mac + Xcode 15+)

1. Xcode → Create New Project → **App** (SwiftUI, Swift), product name
   `MuseRemote`, bundle id of your choice.
2. Delete the generated `ContentView.swift` / `…App.swift` and add the
   three files from this folder's `MuseRemote/` directory instead.
3. In the target's **Info** tab (or generated Info.plist), add:
   - `NSMicrophoneUsageDescription` — "Push-to-talk sends your voice to
     your Muse bridge."
   - `NSLocalNetworkUsageDescription` — "Connects to your Muse bridge on
     your own network."
   - App Transport Security: add `NSAllowsLocalNetworking` = YES (the
     bridge is plain `ws://` on your LAN / private mesh in v1 — there is
     no third-party cloud in the loop; if you put the bridge behind a TLS
     proxy, use `wss://` and drop this exception).
4. Run on your iPhone (your own developer team signing is enough).
5. In the app, enter the bridge address: the machine's LAN IP at home, or
   its **Tailscale** IP when you're out — port 8765 by default — and tap
   Connect.

## Notes

- Reconnect = resync, per the protocol: on a drop or an event-sequence
  gap the client reconnects and takes a fresh snapshot rather than trying
  to patch its feed.
- The bridge token (if you set `MUSE_REMOTE_TOKEN`) is not yet wired into
  this client's UI — `BridgeClient.connect(host:port:token:)` accepts one;
  add a settings field if you enable bridge tokens.
