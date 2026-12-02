import Foundation

/// Runs one of the pack's own programs and hands back its progress lines
/// (the ones that start "@@moblee "). Everything the app adds to the Mac goes
/// through the same scripts a Terminal user runs.
final class EngineTask {
    typealias Event = [String: Any]

    private var process: Process?
    private var buffer = Data()
    private let queue = DispatchQueue(label: "moblee.engine")

    /// The environment every engine run gets: the practice or real home, the
    /// Mac's own tools only, and nothing inherited from whatever started the
    /// app, so every owner's run behaves the same way.
    static func environment(home: URL) -> [String: String] {
        var env: [String: String] = [
            "HOME": home.path,
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "LANG": "en_GB.UTF-8",
        ]
        let inherited = ProcessInfo.processInfo.environment
        for key in ["USER", "LOGNAME", "TMPDIR", "SHELL"] {
            if let v = inherited[key] { env[key] = v }
        }
        // (0.16.0) Where ChatGPT keeps its settings, when the owner has moved
        // them: the pack's scripts then put the guard where the app looks for
        // it (`HomeModel.codexFolder`). Never in a practice run, whose home is
        // not the real one.
        // In the same order the app reads it: its own environment, then the
        // installer's note in ~/.config/moblee/codex-home; nothing otherwise,
        // and the scripts then use ~/.codex as before.
        if !Practice.on, let codex = HomeModel.codexHomeSetting(home: home, environment: inherited) {
            env["CODEX_HOME"] = codex
        }
        // (stage 3) A practice run says so to the pack's scripts, which then
        // never use Homebrew, put an app on the Mac or add a plugin to Claude
        // (Homebrew and Applications are outside the pretend home folder).
        // And it names a pretend Mac, so the list answers the same on every
        // Mac: one with Homebrew, Node and Apple's tools, unless the run says.
        if Practice.on {
            env["MOBLEE_PRACTICE"] = "1"
            env["MOBLEE_PRACTICE_MAC"] = practiceMac
        }
        return env
    }

    /// (stage 3) What the pretend Mac of a practice run has, for the list's
    /// per-Mac answer: the run's own MOBLEE_PRACTICE_MAC, or Homebrew, Node
    /// and Apple's tools.
    static var practiceMac: String {
        ProcessInfo.processInfo.environment["MOBLEE_PRACTICE_MAC"] ?? "homebrew node devtools"
    }

    /// (stage 3, security read M1) A fresh token for one run of the checklist:
    /// it goes to the script in its environment, the script takes it out of
    /// what any tool it runs inherits, and every progress line it writes
    /// carries it. A line without it, say one Ollama or GitHub's tool printed
    /// to look like the script's, is not an event.
    static func newToken() -> String { UUID().uuidString.replacingOccurrences(of: "-", with: "") }
    static let tokenKey = "MOBLEE_PROGRESS_TOKEN"

    /// One line read as an event: only a line that starts with the marker,
    /// and with this run's token after it when the run has one.
    nonisolated static func event(from line: String, token: String?) -> Event? {
        let marker = "@@moblee " + (token.map { $0 + " " } ?? "")
        guard line.hasPrefix(marker), let json = line.dropFirst(marker.count).data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: json) as? Event else { return nil }
        return obj
    }

    private var token: String?

    func run(_ executable: String, _ arguments: [String], home: URL, token: String? = nil,
             onEvent: @escaping @MainActor (Event) -> Void,
             onEnd: @escaping @MainActor (Int32) -> Void) {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: executable)
        p.arguments = arguments
        var env = Self.environment(home: home)
        if let token { env[Self.tokenKey] = token }
        self.token = token
        p.environment = env
        p.standardInput = FileHandle.nullDevice
        let out = Pipe()
        p.standardOutput = out
        p.standardError = out

        out.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard let self, !data.isEmpty else { return }
            self.queue.async {
                for event in self.take(data) {
                    DispatchQueue.main.async { MainActor.assumeIsolated { onEvent(event) } }
                }
            }
        }
        p.terminationHandler = { [weak self] proc in
            out.fileHandleForReading.readabilityHandler = nil
            let rest = out.fileHandleForReading.readDataToEndOfFile()
            let code = proc.terminationStatus
            self?.queue.async {
                let events = (self?.take(rest + Data([0x0A]))) ?? []
                DispatchQueue.main.async {
                    MainActor.assumeIsolated {
                        for e in events { onEvent(e) }
                        onEnd(code)
                    }
                }
            }
        }
        do {
            try p.run()
            process = p
        } catch {
            DispatchQueue.main.async { MainActor.assumeIsolated { onEnd(-1) } }
        }
    }

    /// (stage 4b, cold review M3) Ends the run the owner asked to stop: first
    /// what the pack's script started under it (GitHub's tool, waiting for
    /// its code), then the script. The ending comes through `onEnd` as any
    /// ending does. Nothing the run already put on the Mac is undone.
    func stop() {
        guard let p = process, p.isRunning else { return }
        let pid = p.processIdentifier
        let children = Process()
        children.executableURL = URL(fileURLWithPath: "/usr/bin/pkill")
        children.arguments = ["-TERM", "-P", String(pid)]
        children.standardOutput = FileHandle.nullDevice
        children.standardError = FileHandle.nullDevice
        try? children.run()
        children.waitUntilExit()
        p.terminate()
    }

    private func take(_ data: Data) -> [Event] {
        buffer.append(data)
        var events: [Event] = []
        while let nl = buffer.firstIndex(of: 0x0A) {
            let lineData = buffer.subdata(in: buffer.startIndex..<nl)
            buffer.removeSubrange(buffer.startIndex...nl)
            guard let line = String(data: lineData, encoding: .utf8),
                  let obj = Self.event(from: line, token: token) else { continue }
            events.append(obj)
        }
        return events
    }

    /// Runs a program to its end in the background and gives back what it
    /// printed. Never blocks the main thread. (0.15.2) With `timeout`, a program
    /// still running after that many seconds is stopped and reads as failed, so
    /// "Looking at everything…" cannot stay on screen for ever; and what it
    /// prints as errors is let go of, so a chatty one cannot fill the pipe and stall.
    static func output(of executable: String, _ arguments: [String], home: URL, timeout: TimeInterval? = nil,
                       token: String? = nil, then: @escaping @MainActor (Int32, Data) -> Void) {
        DispatchQueue.global(qos: .userInitiated).async {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: executable)
            p.arguments = arguments
            var env = environment(home: home)
            if let token { env[tokenKey] = token }
            p.environment = env
            p.standardInput = FileHandle.nullDevice
            let out = Pipe()
            p.standardOutput = out
            p.standardError = FileHandle.nullDevice
            var data = Data()
            var code: Int32 = -1
            do {
                try p.run()
                if let timeout {
                    DispatchQueue.global().asyncAfter(deadline: .now() + timeout) { if p.isRunning { p.terminate() } }
                }
                data = out.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                code = p.terminationStatus
            } catch {}
            DispatchQueue.main.async { MainActor.assumeIsolated { then(code, data) } }
        }
    }
}
