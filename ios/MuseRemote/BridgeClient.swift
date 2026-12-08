import Foundation
import AVFoundation

/// One entry in the shared session feed (mirrors the bridge's event history).
struct FeedEvent: Identifiable, Equatable {
    let seq: Int
    let kind: String
    let device: String
    let summary: String
    var id: Int { seq }
}

/// BridgeClient — the iOS half of muse-remote-control.
///
/// Speaks protocol/PROTOCOL.md over a single WebSocket: hello on connect,
/// renders the bridge's state_snapshot, then applies the broadcast
/// state / display / event messages — the same session the StickS3 and the
/// laptop page show. A gap in event `seq` means we missed something, so we
/// drop the connection and resync from a fresh snapshot (the protocol's
/// reconnect = resync rule).
@MainActor
final class BridgeClient: NSObject, ObservableObject {
    @Published var connected = false
    @Published var state = "idle"
    @Published var stateText = ""
    @Published var displayLine = ""
    @Published var events: [FeedEvent] = []
    @Published var heard = ""

    private var task: URLSessionWebSocketTask?
    private var session: URLSession?
    private var lastSeq = 0
    private var shouldReconnect = false
    private var reconnectWork: Task<Void, Never>?

    private var recorder: AVAudioRecorder?
    private var recordingURL: URL?
    private var captureId = ""

    // MARK: - Connection

    func connect(host: String, port: Int, token: String = "") {
        disconnect()
        shouldReconnect = true
        guard let url = URL(string: "ws://\(host):\(port)/ws") else { return }
        let session = URLSession(configuration: .default, delegate: nil,
                                 delegateQueue: .main)
        self.session = session
        let task = session.webSocketTask(with: url)
        self.task = task
        task.resume()
        receiveLoop()
        sendJSON([
            "v": 1, "type": "hello",
            "device_id": "iphone-\(UIDevice.current.identifierForVendor?.uuidString.prefix(6) ?? "ios")",
            "name": UIDevice.current.name,
            "kind": "iphone",
            "caps": ["audio", "display", "actions"],
        ])
        connected = true
    }

    func disconnect() {
        shouldReconnect = false
        reconnectWork?.cancel()
        task?.cancel(with: .goingAway, reason: nil)
        task = nil
        connected = false
    }

    private func scheduleReconnect(host: String, port: Int) {
        guard shouldReconnect else { return }
        reconnectWork?.cancel()
        reconnectWork = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 2_000_000_000)
            guard let self, self.shouldReconnect else { return }
            self.connect(host: host, port: port)
        }
    }

    private func receiveLoop() {
        task?.receive { [weak self] result in
            guard let self else { return }
            Task { @MainActor in
                switch result {
                case .success(let message):
                    switch message {
                    case .string(let text):
                        self.handle(text)
                    case .data:
                        break  // the bridge never sends binary to clients
                    @unknown default:
                        break
                    }
                    self.receiveLoop()
                case .failure:
                    self.connected = false
                    // Host/port are re-read by ContentView's reconnect
                    // timer; here we just flag the drop.
                    NotificationCenter.default.post(
                        name: .bridgeDropped, object: nil)
                }
            }
        }
    }

    // MARK: - Incoming messages

    private func handle(_ text: String) {
        guard let data = text.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data)
                as? [String: Any],
              let type = obj["type"] as? String else { return }
        switch type {
        case "state_snapshot":
            state = obj["state"] as? String ?? "idle"
            stateText = obj["text"] as? String ?? ""
            if let display = obj["display"] as? [String: Any] {
                displayLine = [display["line1"] as? String ?? "",
                               display["line2"] as? String ?? ""]
                    .filter { !$0.isEmpty }.joined(separator: " — ")
            } else {
                displayLine = ""
            }
            let history = obj["history"] as? [[String: Any]] ?? []
            events = history.map(feedEvent(from:))
            lastSeq = events.map(\.seq).max() ?? 0
        case "state":
            state = obj["state"] as? String ?? state
            stateText = obj["text"] as? String ?? ""
        case "display":
            displayLine = [obj["line1"] as? String ?? "",
                           obj["line2"] as? String ?? ""]
                .filter { !$0.isEmpty }.joined(separator: " — ")
        case "event":
            guard let raw = obj["event"] as? [String: Any] else { return }
            let event = feedEvent(from: raw)
            if lastSeq > 0 && event.seq != lastSeq + 1 {
                // Missed an update — resync via reconnect + snapshot.
                task?.cancel(with: .goingAway, reason: nil)
                NotificationCenter.default.post(
                    name: .bridgeDropped, object: nil)
                return
            }
            lastSeq = max(lastSeq, event.seq)
            events.append(event)
            if events.count > 50 { events.removeFirst(events.count - 50) }
        case "ack":
            if let detail = obj["detail"] as? String,
               detail.hasPrefix("heard: ") {
                heard = detail
            }
        default:
            break  // unknown types are ignored by design (protocol v1)
        }
    }

    private func feedEvent(from raw: [String: Any]) -> FeedEvent {
        FeedEvent(seq: raw["seq"] as? Int ?? 0,
                  kind: raw["kind"] as? String ?? "",
                  device: raw["device"] as? String ?? "",
                  summary: raw["summary"] as? String ?? "")
    }

    // MARK: - Outgoing messages

    private func sendJSON(_ obj: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: obj),
              let text = String(data: data, encoding: .utf8) else { return }
        task?.send(.string(text)) { _ in }
    }

    func sendCommand(_ text: String) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        sendJSON(["v": 1, "type": "command",
                  "id": "ios-\(Int(Date().timeIntervalSince1970))",
                  "text": trimmed])
    }

    func sendAction(_ action: String) {
        sendJSON(["v": 1, "type": "action",
                  "id": "ios-\(Int(Date().timeIntervalSince1970))",
                  "action": action])
    }

    // MARK: - Push-to-talk (AVAudioRecorder -> m4a -> binary frames)

    func pttStart() {
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playAndRecord, mode: .default)
        try? session.setActive(true)
        session.requestRecordPermission { [weak self] granted in
            guard granted else {
                Task { @MainActor in
                    self?.heard = "Microphone permission needed for push-to-talk."
                }
                return
            }
            Task { @MainActor in self?.beginRecording() }
        }
    }

    private func beginRecording() {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("ptt-\(UUID().uuidString).m4a")
        let settings: [String: Any] = [
            AVFormatIDKey: Int(kAudioFormatMPEG4AAC),
            AVSampleRateKey: 16000,
            AVNumberOfChannelsKey: 1,
            AVEncoderAudioQualityKey: AVAudioQuality.medium.rawValue,
        ]
        recorder = try? AVAudioRecorder(url: url, settings: settings)
        recordingURL = url
        captureId = "ios-\(Int(Date().timeIntervalSince1970))"
        recorder?.record()
    }

    func pttStop() {
        guard let recorder, recorder.isRecording else { return }
        recorder.stop()
        self.recorder = nil
        guard let url = recordingURL,
              let data = try? Data(contentsOf: url) else { return }
        try? FileManager.default.removeItem(at: url)
        sendJSON(["v": 1, "type": "ptt_start", "id": captureId,
                  "format": "m4a"])
        let chunk = 16 * 1024
        var offset = 0
        while offset < data.count {
            let end = min(offset + chunk, data.count)
            task?.send(.data(data.subdata(in: offset..<end))) { _ in }
            offset = end
        }
        sendJSON(["v": 1, "type": "ptt_end", "id": captureId,
                  "bytes": data.count, "duration_ms": 0])
        heard = "Sent — waiting for Muse…"
    }
}

extension Notification.Name {
    static let bridgeDropped = Notification.Name("bridgeDropped")
}
