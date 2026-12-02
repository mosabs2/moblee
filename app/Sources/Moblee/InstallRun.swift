import SwiftUI
import AppKit

/// Runs the pack's own installer (scripts/install.sh) or updater
/// (scripts/update.sh) and follows its progress lines. The app never installs
/// anything by another route: the engine that a Terminal user runs is the
/// engine this runs.
@MainActor
final class InstallRun: ObservableObject {
    enum StepState { case waiting, running, done, failed }

    struct Item: Identifiable {
        let key: String
        let symbol: String
        let label: String
        var state: StepState = .waiting
        var id: String { key }
    }

    enum Phase: Equatable {
        case idle
        case running
        case finished
        /// Every file landed, but git refused the closing commit. Its own phase
        /// rather than a flavour of `failed`, because nothing is broken and
        /// nothing is lost — and rather than a flavour of `finished`, because
        /// the owner has something left to do and will hit the same refusal on
        /// their own next commit if they are not told.
        case needsCommit
        case failed(why: String)
    }

    @Published var items: [Item] = InstallRun.installItems()
    @Published var phase: Phase = .idle
    @Published var vaultPath: String?
    /// The run said ChatGPT will not use the delete guard until the owner
    /// trusts it there. The owner is shown how once the run has finished.
    @Published var trustNeeded = false

    /// (v0.9.1) The files all landed but git refused the closing commit, so the
    /// update is staged and not committed. Not a failure — nothing is broken and
    /// nothing is lost — but emphatically not a finish either, and the owner has
    /// to be told, because the same refusal will meet their own next commit.
    /// Before this existed the app discarded the state and showed a green screen
    /// over an uncommitted update, and then never offered the update again
    /// because the version on disk had already been written.
    @Published var needsCommit = false
    /// Set when a step finished but something inside it did not (v0.9.2).
    @Published var partial = false
    /// (stage 4b, screens H3) Which steps did not wholly finish, so the list
    /// can show which, where nine green ticks sat under "did not finish".
    @Published var partialSteps: Set<String> = []

    /// Steps whose failure the engine itself carries on past.
    private var softSteps: Set<String> = ["skills"]
    private var task: EngineTask?
    private var home: URL?
    var diaryURL: URL?
    /// What the last run's script was started with, for the tests to read.
    private(set) var lastArguments: [String] = []

    static func installItems(for assistant: Assistant = .claude) -> [Item] {
        let skills: String
        switch assistant {
        case .claude: skills = "Claude's skills"
        case .chatgpt: skills = "ChatGPT's skills"
        case .both: skills = "The skills"
        }
        return [
            Item(key: "folder", symbol: "folder.fill", label: "Your wiki"),
            Item(key: "tools", symbol: "wrench.adjustable.fill", label: "Its tools"),
            Item(key: "history", symbol: "clock.arrow.circlepath", label: "Its history"),
            Item(key: "safety", symbol: "lock.shield.fill", label: "The safety guard"),
            Item(key: "skills", symbol: "graduationcap.fill", label: skills),
            Item(key: "finish", symbol: "checkmark.seal.fill", label: "Saving it all"),
        ]
    }

    static func updateItems() -> [Item] {
        [
            // (stage 4b, screens M4 and M6) In plain words, and one name for
            // the guard: "The gate" was the commit check, which is a check on
            // each save, and sat beside "The guard" as if it were another.
            Item(key: "tools", symbol: "wrench.adjustable.fill", label: "Its tools"),
            Item(key: "gate", symbol: "checkmark.shield.fill", label: "The check on each save"),
            Item(key: "skills", symbol: "graduationcap.fill", label: "Its skills"),
            Item(key: "safety", symbol: "lock.shield.fill", label: "The safety guard"),
            Item(key: "rules", symbol: "list.bullet.rectangle.fill", label: "Your assistant's instructions"),
            Item(key: "pages", symbol: "doc.text.fill", label: "New pages"),
            Item(key: "weekly", symbol: "calendar", label: "A weekly check-up"),
            Item(key: "lessons", symbol: "lightbulb.fill", label: "The learning path"),
            Item(key: "finish", symbol: "checkmark.seal.fill", label: "Saving it all"),
        ]
    }

    /// The install always names the assistant: the owner has just answered the question.
    func start(home: URL, ownerName: String, wikiName: String, location: URL, bundledPack: URL,
               assistant: Assistant) {
        guard phase != .running else { return }
        items = InstallRun.installItems(for: assistant)
        softSteps = ["skills"]
        begin(home: home, bundledPack: bundledPack, fallbackVault: location.path) { pack in
            [pack.appendingPathComponent("scripts/install.sh").path,
             "--name", ownerName, "--vault-name", wikiName,
             "--location", location.path, "--assistant", assistant.rawValue, "--progress"]
        }
    }

    /// `answered` is the owner's answer when this update asked the question
    /// first, and nil when it did not: then the updater is told nothing, and
    /// uses the choice already on record.
    func startUpdate(home: URL, vault: URL, bundledPack: URL, answered: Assistant?) {
        guard phase != .running else { return }
        items = InstallRun.updateItems()
        softSteps = []
        begin(home: home, bundledPack: bundledPack, fallbackVault: vault.path) { pack in
            [pack.appendingPathComponent("scripts/update.sh").path, vault.path]
                + Assistant.updateOption(answered: answered) + ["--progress"]
        }
    }

    /// (next release) Taking on a wiki that is already on this Mac: the pack's
    /// own scripts/existing-wiki.py, from the settled pack, which gives the
    /// wiki a history of its own first and then runs the updater over it. The
    /// tiles are the history and then the updater's own nine.
    static func adoptItems() -> [Item] {
        [Item(key: "history", symbol: "clock.arrow.circlepath", label: "Its history")] + updateItems()
    }

    /// The arguments the adopt run is started with, after the script's own
    /// path. Kept here so the logic check can ask for them without a run.
    static func adoptArguments(vault: URL, assistant: Assistant, stopOldActions: Bool) -> [String] {
        ["adopt", "--vault", vault.path, "--assistant", assistant.rawValue]
            + (stopOldActions ? ["--stop-old-actions"] : []) + ["--progress"]
    }

    func startAdopt(home: URL, vault: URL, bundledPack: URL, assistant: Assistant, stopOldActions: Bool) {
        guard phase != .running else { return }
        items = InstallRun.adoptItems()
        softSteps = []
        oldWikiJobs = nil
        begin(home: home, bundledPack: bundledPack, fallbackVault: vault.path, executable: "/usr/bin/python3") { pack in
            [pack.appendingPathComponent("scripts/existing-wiki.py").path]
                + InstallRun.adoptArguments(vault: vault, assistant: assistant, stopOldActions: stopOldActions)
        }
    }

    /// (next release) What the adopt run said about the wiki used before: the
    /// scheduled jobs that still name it, if any. Nil when nothing was said.
    @Published var oldWikiJobs: String?

    private func begin(home: URL, bundledPack: URL, fallbackVault: String, executable: String = "/bin/bash",
                       arguments: (URL) -> [String]) {
        phase = .running
        vaultPath = nil
        trustNeeded = false
        // (v0.9.2) Cleared with the rest: the same object runs again when the
        // owner presses Try again, and a flag left set from the run before
        // would tell them about something that had just been put right.
        needsCommit = false
        partial = false
        partialSteps = []
        self.home = home
        diaryURL = home.appendingPathComponent(".config/moblee/install-diary.txt")

        let pack: URL
        do {
            pack = try Self.settlePack(bundledPack, home: home)
        } catch {
            phase = .failed(why: "pack-copy")
            return
        }
        let t = EngineTask()
        task = t
        lastArguments = arguments(pack)
        t.run(executable, lastArguments, home: home,
              onEvent: { [weak self] e in self?.handle(e) },
              onEnd: { [weak self] code in self?.ended(code: code, fallbackVault: fallbackVault) })
    }

    /// The pack travels inside the app, but the app may be run from Downloads
    /// and thrown away afterwards, and the wiki's tools need the pack later
    /// (the checklist, the updater). So it is copied once to a lasting place.
    /// It is file work and touches nothing of the app's own, so it may be
    /// called from a background thread, which is where it is called from.
    nonisolated static func settlePack(_ bundled: URL, home: URL) throws -> URL {
        let fm = FileManager.default
        let version = (try? String(contentsOf: bundled.appendingPathComponent("VERSION"), encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines) ?? "unknown"
        let base = home.appendingPathComponent("Library/Application Support/Moblee", isDirectory: true)
        try fm.createDirectory(at: base, withIntermediateDirectories: true)

        // "The same pack" is judged by the scripts that do the work, and a copy
        // only counts once its last file, the marker, is there: a copy that was
        // interrupted part-way is never used.
        let judged = ["scripts/install.sh", "scripts/update.sh", "scripts/moblee-setup.py",
                      "scripts/add-made-skill.py", "safety/bash-guard.py"]
        func fingerprint(_ root: URL) -> [Data?] { judged.map { try? Data(contentsOf: root.appendingPathComponent($0)) } }
        let wanted = fingerprint(bundled)
        let marker = ".settled"

        var n = 0
        while true {
            let name = n == 0 ? "pack-\(version)" : "pack-\(version)-\(n)"
            let candidate = base.appendingPathComponent(name, isDirectory: true)
            if !fm.fileExists(atPath: candidate.path) {
                let incoming = base.appendingPathComponent(".incoming-\(UUID().uuidString)", isDirectory: true)
                try fm.copyItem(at: bundled, to: incoming)
                try Data().write(to: incoming.appendingPathComponent(marker))
                try fm.moveItem(at: incoming, to: candidate)
                return candidate
            }
            // An earlier run left the same pack here: use it, never overwrite it.
            if fm.fileExists(atPath: candidate.appendingPathComponent(marker).path),
               fingerprint(candidate) == wanted {
                return candidate
            }
            n += 1
        }
    }

    /// Not private, so that the logic check can hand it lines without a run.
    func handle(_ obj: EngineTask.Event) {
        guard let step = obj["step"] as? String, let state = obj["state"] as? String else { return }
        if step == "done" {
            if let v = obj["vault"] as? String { vaultPath = v }
            return
        }
        if step == "old-wiki" {
            // (next release) Not a counted step and it has no tile: what the
            // adopt run found about the wiki used before. Only the scheduled
            // jobs that still name it are kept, for the finished screen to say.
            if state == "jobs", let names = obj["names"] as? String, !names.isEmpty {
                oldWikiJobs = String(names.prefix(200))
            }
            return
        }
        if step == "trust" {
            // Not one of the counted steps, and it has no tile. Any other state
            // under this name is ignored, like any other line not understood.
            // The note outlives the app, so an owner who closes Moblee here is
            // shown the steps the next time they open it.
            if state == "needed" {
                trustNeeded = true
                if let home { Trust.setPending(true, home: home) }
            }
            return
        }
        if state == "handed-to-updater" {
            // The wiki was already there, so the installer passed the job to the
            // updater, whose steps are different: show those, not six grey tiles.
            items = InstallRun.updateItems()
            softSteps = []
            return
        }
        withAnimation(.spring(response: 0.45, dampingFraction: 0.75)) {
            switch state {
            case "start": set(step, .running)
            case "ok": set(step, .done)
            case "fail":
                set(step, .failed)
                if !softSteps.contains(step) { phase = .failed(why: (obj["why"] as? String) ?? "stopped") }
            case "stopped":
                set(step, .failed)
                if case .failed = phase {} else { phase = .failed(why: "stopped") }
            case "partial":
                // (v0.9.2) The step did its job, and one part inside it did not.
                // The tile is not red — the update is sound and the owner's
                // pages are untouched — but the run must not end saying nothing
                // happened, which is what a step closing "done" over a failed
                // piece of work used to do.
                set(step, .done)
                partial = true
                partialSteps.insert(step)
            case "needs-commit":
                // The step's work is on disk, so the tile is not red; the run as
                // a whole is not a finish, so `ended` must not green everything.
                set(step, .done)
                needsCommit = true
            default:
                // (v0.9.1) A state this version of the app does not know, on a
                // step it is counting, used to be dropped on the floor: the tile
                // stayed grey, the script exited 0, and every tile was then
                // turned green. That is how a refused commit came to read as
                // "your wiki is up to date". An unrecognised state now means
                // "not finished", which is the safe reading of a message from a
                // newer pack, and makes the next such state safe by default.
                if items.contains(where: { $0.key == step }) {
                    set(step, .failed)
                    if case .failed = phase {} else {
                        phase = .failed(why: "unknown-state:\(state)")
                    }
                }
            }
        }
    }

    private func set(_ key: String, _ state: StepState) {
        if let i = items.firstIndex(where: { $0.key == key }) { items[i].state = state }
    }

    private func ended(code: Int32, fallbackVault: String) {
        task = nil
        if case .failed = phase { return }
        withAnimation(.easeInOut(duration: 0.4)) {
            if code == 0 {
                if vaultPath == nil { vaultPath = fallbackVault }   // the updater, or a hand-over to it
                for i in items.indices where items[i].state != .failed { items[i].state = .done }
                // (v0.9.1) The updater exits 0 when the files are all in place,
                // whether or not the closing commit went through, so a zero exit
                // is not on its own a finish. Greening the tiles is right — the
                // work really did land — but the phase is not `.finished`, so
                // the screen can say the one thing that is still outstanding.
                phase = needsCommit ? .needsCommit : .finished
            } else {
                phase = .failed(why: code == -1 ? "could-not-start" : "stopped")
            }
        }
    }

    /// Test seams for LogicCheck, which has no engine to run. They exist so the
    /// progress protocol can be exercised end to end in the app's own checks —
    /// the layer where a refused commit was being turned into a green screen,
    /// and the one layer nothing was testing.
    func startUpdateItemsForTest() { items = InstallRun.updateItems() }
    func finishForTest(code: Int32) { ended(code: code, fallbackVault: "/tmp/test-wiki") }

    func showDiary() {
        guard let diaryURL, FileManager.default.fileExists(atPath: diaryURL.path) else { return }
        NSWorkspace.shared.activateFileViewerSelecting([diaryURL])
    }
}
