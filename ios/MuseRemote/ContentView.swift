import SwiftUI

/// The iPhone view onto the one shared Muse session — the same state,
/// display line, and session feed the StickS3 and the laptop page render.
struct ContentView: View {
    @StateObject private var bridge = BridgeClient()
    @AppStorage("bridgeHost") private var host = "192.168.1.10"
    @AppStorage("bridgePort") private var port = 8765
    @State private var draft = ""
    @State private var talking = false

    private var stateColor: Color {
        switch bridge.state {
        case "working": return .blue
        case "waiting": return .orange
        case "done": return .green
        case "error": return .red
        default: return .gray
        }
    }

    var body: some View {
        NavigationStack {
            List {
                Section("Bridge") {
                    HStack {
                        Circle()
                            .fill(bridge.connected ? .green : .red)
                            .frame(width: 10, height: 10)
                        TextField("Bridge IP or Tailscale address", text: $host)
                            .autocorrectionDisabled()
                            .textInputAutocapitalization(.never)
                        TextField("Port", value: $port, format: .number)
                            .frame(width: 56)
                            .keyboardType(.numberPad)
                    }
                    Button(bridge.connected ? "Reconnect" : "Connect") {
                        bridge.connect(host: host, port: port)
                    }
                }

                Section("Muse") {
                    HStack(spacing: 10) {
                        Text(bridge.state)
                            .font(.headline)
                            .padding(.horizontal, 12).padding(.vertical, 4)
                            .background(stateColor.opacity(0.25))
                            .foregroundStyle(stateColor)
                            .clipShape(Capsule())
                        Text(bridge.stateText)
                    }
                    if !bridge.displayLine.isEmpty {
                        Text(bridge.displayLine).foregroundStyle(.orange)
                    }
                    if !bridge.heard.isEmpty {
                        Text("🎧 \(bridge.heard)").foregroundStyle(.green)
                    }
                }

                Section("Talk") {
                    Button {
                        // handled by the long-press gesture below
                    } label: {
                        Text(talking ? "● Listening… release to send"
                                     : "Hold to talk")
                            .frame(maxWidth: .infinity)
                            .font(.headline)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(talking ? .red : .blue)
                    .disabled(!bridge.connected)
                    .onLongPressGesture(minimumDuration: 0.05,
                                        maximumDistance: 60,
                                        pressing: { pressing in
                        talking = pressing
                        if pressing { bridge.pttStart() }
                        else { bridge.pttStop() }
                    }, perform: {})
                    HStack {
                        TextField("…or type a command", text: $draft)
                            .onSubmit(sendDraft)
                        Button("Send", action: sendDraft)
                            .disabled(draft.isEmpty || !bridge.connected)
                    }
                }

                Section("Quick actions") {
                    HStack {
                        Button("Status") { bridge.sendAction("status") }
                        Spacer()
                        Button("✓ Approve") { bridge.sendAction("approve") }
                        Spacer()
                        Button("■ Stop") { bridge.sendAction("stop") }
                    }
                    .disabled(!bridge.connected)
                }

                Section("Session — same on every screen") {
                    if bridge.events.isEmpty {
                        Text("Nothing yet.").foregroundStyle(.secondary)
                    }
                    ForEach(bridge.events.reversed()) { event in
                        HStack(alignment: .top, spacing: 8) {
                            Text(event.kind.uppercased())
                                .font(.caption2).bold()
                                .padding(.horizontal, 6).padding(.vertical, 2)
                                .background(.quaternary)
                                .clipShape(Capsule())
                            VStack(alignment: .leading, spacing: 1) {
                                Text(event.summary)
                                Text(event.device)
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
            }
            .navigationTitle("Muse Remote")
            .onAppear { bridge.connect(host: host, port: port) }
            .onReceive(NotificationCenter.default.publisher(
                for: .bridgeDropped)) { _ in
                // Resync: a fresh connect brings a fresh snapshot.
                DispatchQueue.main.asyncAfter(deadline: .now() + 2) {
                    bridge.connect(host: host, port: port)
                }
            }
        }
    }

    private func sendDraft() {
        bridge.sendCommand(draft)
        draft = ""
    }
}
