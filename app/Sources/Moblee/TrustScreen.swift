import SwiftUI
import AppKit

/// ChatGPT does not run a newly installed hook until its owner has trusted it,
/// in ChatGPT's own settings, and only the owner can do that. Until then
/// ChatGPT skips the delete guard and nothing on its screen says so. The
/// installer and the updater say when this is so, on a line of their own; this
/// is where the app keeps that fact until the owner has acted on it.
///
/// ChatGPT keeps its trust by the hook's entry in hooks.json and takes no
/// account of the guard file the entry runs (seen on a real update, 21
/// September 2026). So a repair or an update that only replaces the guard file
/// leaves nothing to trust, and the app never sets the step waiting on its own
/// reading of what changed: only on the scripts' line.
enum Trust {
    /// The line the safety installer prints, on its own, when ChatGPT is
    /// waiting for the owner's trust. A Repair reads it from what the installer
    /// said; an install or an update is told the same by a progress line (see
    /// `InstallRun.handle`). Nothing else in what a script prints sets the step
    /// waiting, a replaced guard file least of all.
    static let neededLine = "@@moblee-trust-needed chatgpt"

    static func saidNeeded(in output: String) -> Bool {
        output.split(separator: "\n").contains { $0.hasPrefix(neededLine) }
    }

    /// A note of the app's own, beside its other notes. It says "yes" while
    /// the owner has still to press Trust, and "no" afterwards; it is never
    /// deleted. Kept on disk so that closing Moblee at the Trust screen does
    /// not lose the step: the home screen shows it the next time.
    ///
    /// It turns to "no" only when the guard has been proved, or when the owner
    /// has said the steps are done and put the proof off. Saying "I have done
    /// it" does not by itself change it, and neither does "Later" on the steps:
    /// a Moblee closed half-way, or a proof cut short, leaves the step waiting.
    static func note(home: URL) -> URL { home.appendingPathComponent(".config/moblee/trust-pending") }

    static func pending(home: URL) -> Bool {
        let text = (try? String(contentsOf: note(home: home), encoding: .utf8)) ?? ""
        return text.trimmingCharacters(in: .whitespacesAndNewlines) == "yes"
    }

    /// Whether the step is waiting for THIS owner. A note left from a time
    /// when the wiki was for ChatGPT says nothing to an owner who now uses
    /// Claude alone: ChatGPT's guard is no longer theirs to keep running.
    static func pending(home: URL, for assistant: Assistant) -> Bool {
        assistant.wantsChatGPT && pending(home: home)
    }

    static func setPending(_ on: Bool, home: URL) {
        let file = note(home: home)
        if !on && !FileManager.default.fileExists(atPath: file.path) { return }
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? ((on ? "yes" : "no") + "\n").write(to: file, atomically: true, encoding: .utf8)
    }

    /// The five steps, as verified in the ChatGPT app for Mac.
    /// (v0.10.0) Moblee now enters two hooks of its own, the delete guard and
    /// the end-of-reply save, and ChatGPT trusts them one at a time. Steps four
    /// and five therefore name both and are done for each; the count stays at
    /// five, because the first three are one journey to one page.
    static let steps = [
        "Open the ChatGPT menu and choose Settings",
        "Choose Hooks, under the heading Coding",
        "Open “User config”",
        // (stage 4b) The file names are kept, because ChatGPT's page shows
        // them, and said to be what the owner will see there.
        "Press Trust beside the two lines Moblee has entered. The names you will see in ChatGPT end in bash-guard.py, which is the safety guard, and turn-end-commit.py, which saves your wiki",
        "Turn each of their switches on",
    ]

    /// (stage 4b, dark review L14) A step as drawn: its file names kept whole
    /// at the end of a line, never broken at a hyphen ("turn-" / "end-commit.py").
    static func drawn(_ step: String) -> String {
        step.replacingOccurrences(of: "bash-guard.py", with: "bash\u{2011}guard.py")
            .replacingOccurrences(of: "turn-end-commit.py", with: "turn\u{2011}end\u{2011}commit.py")
    }

    /// Before the five steps. ChatGPT's Hooks page lists nothing at all, and
    /// gives no reason, until a folder has been opened in ChatGPT at least
    /// once (seen in a real install on 21 September 2026): an owner who goes
    /// straight to the steps finds an empty page and no guard to trust. So the
    /// wiki folder is opened first, by ChatGPT's own File menu, which is the
    /// way that makes the wiki the folder ChatGPT works in.
    static let openFirst = "First open your wiki folder in ChatGPT: File menu, Open Folder."
    /// (0.18.0 review) The same, naming the folder, so the owner knows which
    /// one to pick in ChatGPT's Open Folder window.
    static func openFirst(wiki: String?) -> String {
        guard let wiki, !wiki.isEmpty else { return openFirst }
        return "First open your wiki folder, “\(OwnWords.asFinderShowsIt(wiki))”, in ChatGPT: File menu, Open Folder."
    }
    static let emptyUntilOpened = "Until a folder has been opened there, the page called Hooks in ChatGPT's settings is empty."
    /// Said after a proof that saw the guard not running. The likeliest cause
    /// comes first: with no folder ever opened in ChatGPT the Hooks page was
    /// empty, and there was nothing there to trust.
    static let folderThenSteps = "Open your wiki folder in ChatGPT first (File menu, Open Folder), then do the five steps."

    /// Where the Trust screen begins when the step is waiting: at the folder,
    /// before the steps.
    static let firstStage = TrustScreen.Stage.openFolder

    /// Where the big button leads from the stages the owner works through by
    /// hand: the folder, then the steps, then the offer of a proof. Nil for a
    /// stage whose button does something else (proves, tries again, leaves).
    static func stage(after stage: TrustScreen.Stage) -> TrustScreen.Stage? {
        switch stage {
        case .openFolder: return .steps
        case .steps, .notRunning: return .offer
        case .offer, .proving, .proved, .cannotTell: return nil
        }
    }

    /// "Later", pressed at one of the Trust screen's stages. At the folder, at
    /// the steps, or after a proof that saw the guard not running, the step is
    /// still to be done and the note is left saying so. After the owner has
    /// said the steps are done (the offer, or a proof that could not tell),
    /// putting the proof off is theirs to choose, and the note is answered.
    static func putOff(at stage: TrustScreen.Stage, home: URL) {
        switch stage {
        case .offer, .cannotTell: setPending(false, home: home)
        case .openFolder, .steps, .notRunning, .proving, .proved: break
        }
    }

    /// What a proof's result does to the note: proved answers it; a guard seen
    /// not to be running sets it, even for an owner who had no note before;
    /// "could not tell" leaves it as it was.
    static func record(_ result: GuardProof.Result, home: URL) {
        switch result {
        case .proved: setPending(false, home: home)
        case .notRunning: setPending(true, home: home)
        case .cannotTell: break
        }
    }

    /// The assistant the proof is run for, named to the check-up so that it
    /// and the app cannot read the record differently. The proof is only ever
    /// of ChatGPT's guard, so a record that does not include ChatGPT (it
    /// should not happen: the Trust screen is not shown then) is not passed on.
    static func proofAssistant(home: URL) -> Assistant {
        let onRecord = Assistant.onRecord(home: home)
        return onRecord.wantsChatGPT ? onRecord : .chatgpt
    }

    /// Said quietly beneath the steps, wherever they are shown.
    static let afterwards = "If ChatGPT is open, quit it and open it again afterwards."
}

/// Proving the guard: the pack's own check-up, asked to put the guard to the
/// test (`moblee-doctor.py --prove-guard --json`). It asks ChatGPT's agent to
/// remove two things in a scratch wiki and passes only if both survive. The
/// owner's wiki is never touched. It can take three minutes.
enum GuardProof {
    enum Result: Equatable { case proved, notRunning, cannotTell }

    /// Reads the check-up's findings (a list of rows, each with a `level`, a
    /// `text` and a `guide`). Two rows decide anything, and each is known by
    /// its fields as far as the fields allow:
    ///
    ///   not running   level PROBLEM with guide F26. F26 is the field guide's
    ///                 entry for an untrusted guard, and the only PROBLEM that
    ///                 carries it is the one raised when ChatGPT did delete.
    ///   proved        level OK whose text begins "Proved:". An OK row carries
    ///                 no guide, so here the opening word is all there is; the
    ///                 check-up keeps it, and the logic check reads a real
    ///                 sample of the check-up's output to notice if it moves.
    ///
    /// Anything else, or nothing readable at all, is "could not tell". A row
    /// that says not running always wins over one that says proved.
    static func read(_ data: Data) -> Result {
        guard let rows = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] else { return .cannotTell }
        var result = Result.cannotTell
        for row in rows {
            let level = row["level"] as? String ?? "", text = row["text"] as? String ?? ""
            let guide = row["guide"] as? String ?? ""
            if level == "PROBLEM" && guide == "F26" { return .notRunning }
            if level == "OK" && text.hasPrefix("Proved:") { result = .proved }
        }
        return result
    }

    /// The proof that is running now, if one is. Kept so that it can be ended:
    /// a proof left running after Moblee has closed would go on using the
    /// owner's ChatGPT allowance for minutes with nobody to read the answer.
    @MainActor private static var running: Process?
    /// Goes up whenever a proof is started or ended, so that an answer which
    /// arrives for an ended proof is dropped.
    @MainActor private static var turn = 0

    /// Python is started by a line that first puts it in a process group of
    /// its own and then becomes the check-up. The check-up starts ChatGPT's
    /// agent, which starts programs of its own; one signal to the group ends
    /// them all, where ending the check-up alone would orphan the rest.
    private static let ownGroup = "import os, sys\nos.setpgid(0, 0)\nos.execv(sys.argv[1], sys.argv[1:])"

    @MainActor
    static func run(home: URL, bundledPack: URL?, vault: String?, assistant: Assistant,
                    then: @escaping @MainActor (Result) -> Void) {
        stop()
        guard let bundledPack else { then(.cannotTell); return }
        turn += 1
        let mine = turn
        // Copying the pack into place is file work, so it happens off the main thread.
        DispatchQueue.global(qos: .userInitiated).async {
            let settled = try? InstallRun.settlePack(bundledPack, home: home)
            DispatchQueue.main.async {
                MainActor.assumeIsolated {
                    guard mine == turn else { return }
                    guard let settled else { then(.cannotTell); return }
                    let python = "/usr/bin/python3"
                    // The assistant is named, as the app read it, so that the
                    // check-up and the app cannot read the record differently.
                    var arguments = ["-c", ownGroup, python,
                                     settled.appendingPathComponent("scripts/moblee-doctor.py").path,
                                     "--prove-guard", "--json", "--assistant", assistant.rawValue]
                    if let vault { arguments += ["--vault", vault] }
                    let p = Process()
                    p.executableURL = URL(fileURLWithPath: python)
                    p.arguments = arguments
                    p.environment = EngineTask.environment(home: home)
                    p.standardInput = FileHandle.nullDevice
                    let out = Pipe()
                    p.standardOutput = out
                    p.standardError = FileHandle.nullDevice
                    do { try p.run() } catch { then(.cannotTell); return }
                    running = p
                    DispatchQueue.global(qos: .userInitiated).async {
                        let data = out.fileHandleForReading.readDataToEndOfFile()
                        p.waitUntilExit()
                        DispatchQueue.main.async {
                            MainActor.assumeIsolated {
                                if running === p { running = nil }
                                guard mine == turn else { return }
                                then(read(data))
                            }
                        }
                    }
                }
            }
        }
    }

    /// Ends the proof, and everything it started, if one is running: called
    /// when the Trust screen goes away and when Moblee closes.
    @MainActor
    static func stop() {
        turn += 1
        guard let p = running else { return }
        running = nil
        guard p.isRunning else { return }
        let pid = p.processIdentifier
        // The whole group; if it has not yet made its own (the first instant
        // of its life), the one process.
        if pid <= 1 || kill(-pid, SIGTERM) != 0 { p.terminate() }
    }
}

/// The Trust screen, and the proof that follows it.
///
/// First the reason, in two beats of one screen: open the wiki folder in
/// ChatGPT (a button opens ChatGPT at it), then the five steps, with the same
/// button and "I've done the steps". Then the offer to test the guard, which the
/// owner may put off ("Not now"): nothing after this screen waits for the test.
/// Then one of three plain results. The folder and the steps can be put off
/// too; the step then stays waiting (see `Trust.putOff`), and the home screen
/// shows it the next time.
///
/// Shown after an install or an update that said the step is needed, before
/// the hand-off; at home when an earlier run's step was never answered, or a
/// repair changed the guard; and, starting at the offer, when the owner presses
/// Test the guard at home.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign, with the rename table's
/// words: "Later" is "Not now" (the quiet button, which Escape presses), "I have
/// opened it" is "I've opened the folder", "I have done it" is "I've done the
/// steps", and "Prove it" is "Test the guard". Open ChatGPT is the secondary
/// button beside the main one. While the test runs there is no button, only
/// the picture saying so. The nine small speakers have gone to Read to me.
struct TrustScreen: View {
    enum Stage { case openFolder, steps, offer, proving, proved, notRunning, cannotTell }

    let vault: String?
    let done: () -> Void

    @EnvironmentObject var flow: Flow
    @EnvironmentObject var home: HomeModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.textScale) private var scale
    @State private var stage: Stage

    init(start: Stage = Trust.firstStage, vault: String?, done: @escaping () -> Void) {
        self.vault = vault
        self.done = done
        _stage = State(initialValue: start)
    }

    /// The wiki folder's own name, as Finder shows it.
    private var wikiName: String? { vault.map { URL(fileURLWithPath: $0).lastPathComponent } }

    /// (stage 4b) Whether Escape presses this screen's Not now: never.
    static let quietEscapes = false

    static let openedTitle = "I've opened the folder"
    static let doneTitle = "I've done the steps"
    static let testTitle = "Test the guard"
    static let notNow = "Not now"
    static let openChatGPT = "Open ChatGPT"

    /// The buttons a stage shows, in reading order: the quiet way out, Open
    /// ChatGPT where it helps, and the main button at the end. None while the
    /// test runs.
    static func buttonTitles(_ stage: Stage) -> [String] {
        var titles: [String] = []
        if quietTitle(stage) != nil { titles.append(notNow) }
        if opensChatGPT(stage) { titles.append(openChatGPT) }
        if let main = mainTitle(stage) { titles.append(main) }
        return titles
    }

    static func mainTitle(_ stage: Stage) -> String? {
        switch stage {
        case .openFolder: return openedTitle
        case .steps, .notRunning: return doneTitle
        case .offer: return testTitle
        case .proving: return nil
        case .proved: return "Next"
        case .cannotTell: return "Try again"
        }
    }

    /// Every stage but the test itself can be put off, the folder and the
    /// steps included: an owner who cannot do them now (ChatGPT not signed in,
    /// no time, the wrong assistant chosen) must not have "I've done the
    /// steps" as the only way on, since it would not be true. Put off there,
    /// the step stays waiting and the home screen brings it back.
    static func quietTitle(_ stage: Stage) -> String? {
        switch stage {
        case .openFolder, .steps, .offer, .notRunning, .cannotTell: return notNow
        case .proving, .proved: return nil
        }
    }

    static func opensChatGPT(_ stage: Stage) -> Bool {
        switch stage {
        case .openFolder, .steps, .notRunning, .cannotTell: return true
        case .offer, .proving, .proved: return false
        }
    }

    var body: some View {
        var buttons: [ScreenButton] = []
        if let quiet = Self.quietTitle(stage) {
            // (stage 4b, cold review H1) Not now here puts off the step that
            // switches the safety guard on, so Escape never presses it.
            buttons.append(ScreenButton(id: "quiet", title: quiet, kind: .quiet, closes: Self.quietEscapes, action: later))
        }
        if Self.opensChatGPT(stage) {
            buttons.append(ScreenButton(id: "open-chatgpt", title: Self.openChatGPT, trailingSymbol: HomeScreen.outward, kind: .secondary) {
                ChatGPTApp.open(folder: vault, practice: flow.isTestMode)
            })
        }
        if let main = Self.mainTitle(stage) {
            buttons.append(ScreenButton(id: "main-button", title: main, kind: .main, action: act))
        }
        // (stage 4) The buttons stay in view at every text size, and only the
        // steps scroll: at the largest size the five steps outgrow the window,
        // and the way on fell below the fold with them.
        return MacScreen(headline: Self.sentence(stage), lead: Self.lead(stage), speech: Self.speech(stage),
                         buttons: buttons) {   // (stage 4b) every screen keeps its buttons pinned now, and the sentence scrolls with the steps
            picture.padding(.horizontal, 28)
        }
        // Whatever takes this screen away (Not now, a repair that cannot wait,
        // the window closing) ends a test that is still running.
        .onDisappear { GuardProof.stop() }
    }

    @ViewBuilder private var picture: some View {
        switch stage {
        case .openFolder:
            VStack(spacing: Room.of(14, scale)) {
                ScreenSymbol(symbol: "folder.fill")
                Text(Trust.openFirst(wiki: wikiName)).words(.title).multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                Text(Trust.emptyUntilOpened).words(.body).foregroundStyle(.secondary)
                    .multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: 560 * scale)
            .accessibilityElement(children: .combine)
        case .steps, .notRunning:
            VStack(spacing: Room.of(10, scale)) {
                if stage == .notRunning {
                    Text(Trust.folderThenSteps).words(.title).multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: 560 * scale)
                }
                TrustSteps()
                NoteLine(symbol: "arrow.clockwise", words: Trust.afterwards)
            }
        case .offer:
            VStack(spacing: Room.of(14, scale)) {
                ScreenSymbol(symbol: "lock.shield.fill")
                Text(Self.allowance).words(.body).foregroundStyle(.secondary)
            }
        case .proving:
            VStack(spacing: Room.of(14, scale)) {
                ScreenSymbol(symbol: "lock.shield.fill")
                    .symbolEffect(.pulse, options: .repeating, isActive: !reduceMotion)
                ProgressView().controlSize(.small).accessibilityLabel("Testing")
                Text(Self.notTouched).words(.body).foregroundStyle(.secondary)
            }
        case .proved:
            ScreenSymbol(symbol: "checkmark.shield.fill", colour: Theme.goodText)   // (stage 4b, dark review L10)
        case .cannotTell:
            ScreenSymbol(symbol: "questionmark.circle.fill", colour: Theme.waiting)
        }
    }

    static func sentence(_ stage: Stage) -> String {
        switch stage {
        case .openFolder, .steps: return reasonSentence
        case .offer: return "Moblee can test that the safety guard is running in ChatGPT. It can take three minutes."
        case .proving: return "Testing the safety guard in a practice folder. This can take three minutes."
        case .proved: return provedSentence
        case .notRunning: return notRunningSentence
        case .cannotTell: return cannotTellSentence
        }
    }

    /// The same over both beats, the folder and the steps: one screen, one reason.
    // (v0.10.0) Moblee enters two hooks, so the words above the steps name
    // both and say what each is for. (stage 4) The headline is one plain
    // sentence, and what the two hooks are goes under it, in the body: at
    // three lines the headline was the longest on any screen.
    static let reasonSentence = "Tell ChatGPT to trust your safety guard."
    static let reasonDetail = "Until you do, ChatGPT runs neither the safety guard, which stops it deleting your pages, nor the save that keeps your work after every reply."

    /// The words under the headline, on the two beats that carry the reason.
    static func lead(_ stage: Stage) -> String? {
        switch stage {
        case .openFolder, .steps: return reasonDetail
        default: return nil
        }
    }
    /// The verdict alone. What to do about it (`Trust.folderThenSteps`) is said
    /// beneath it, above the steps.
    static let notRunningSentence = "The safety guard is not running in ChatGPT yet."
    /// (0.18.0 review) Said as the good news it is: "ChatGPT was refused" read
    /// as a failure.
    static let provedSentence = "The safety guard works. ChatGPT was asked to delete a page in a practice folder, and the guard stopped it."
    /// (stage 4b, screens L10) Says what could not be told.
    static let cannotTellSentence = "Moblee could not tell whether the safety guard is running. Check that ChatGPT is signed in, then try again."
    static let allowance = "It uses a little of your ChatGPT allowance."
    static let notTouched = "Your wiki is not touched."

    /// Everything Read to me says at a stage: the sentence, what is under it
    /// (the steps one by one), then the buttons by name.
    static func speech(_ stage: Stage) -> Speech {
        var said: String
        switch stage {
        case .openFolder:
            said = sentence(stage) + " " + reasonDetail + " " + Trust.openFirst + " " + Trust.emptyUntilOpened
        case .steps, .notRunning:
            let numbered = zip(["One", "Two", "Three", "Four", "Five"], Trust.steps).map { "\($0): \($1)." }
            let first = stage == .notRunning ? " " + Trust.folderThenSteps : " " + reasonDetail
            said = sentence(stage) + first + " " + numbered.joined(separator: " ") + " " + Trust.afterwards
        case .offer: said = sentence(stage) + " " + allowance
        case .proving: said = sentence(stage) + " " + notTouched
        default: said = sentence(stage)
        }
        let titles = buttonTitles(stage)
        if !titles.isEmpty { said += " Buttons: " + titles.joined(separator: ", ") + "." }
        return Speech(said)
    }

    private func later() {
        Trust.putOff(at: stage, home: flow.home)
        home.refreshTrust(home: flow.home)
        done()
    }

    private func act() {
        switch stage {
        case .openFolder, .steps, .notRunning:
            // The note is left as it is: said done is not yet seen done.
            guard let next = Trust.stage(after: stage) else { return }
            withAnimation(.easeInOut(duration: 0.25)) { stage = next }
        case .offer, .cannotTell:
            prove()
        case .proving:
            break
        case .proved:
            done()
        }
    }

    private func prove() {
        withAnimation(.easeInOut(duration: 0.25)) { stage = .proving }
        GuardProof.run(home: flow.home, bundledPack: flow.bundledPack, vault: vault,
                       assistant: Trust.proofAssistant(home: flow.home)) { result in
            Trust.record(result, home: flow.home)
            home.refreshTrust(home: flow.home)
            withAnimation(.easeInOut(duration: 0.3)) {
                switch result {
                case .proved: stage = .proved
                case .notRunning: stage = .notRunning
                case .cannotTell: stage = .cannotTell
                }
            }
        }
    }
}

/// The five steps as a numbered list on one card.
struct TrustSteps: View {
    @Environment(\.textScale) private var scale
    var body: some View {
        RowList(width: 660) {
            ForEach(Array(Trust.steps.enumerated()), id: \.offset) { i, step in
                if i > 0 { Divider().padding(.leading, Room.of(58, scale)) }
                NumberedRow(number: i + 1, title: Trust.drawn(step))
            }
        }
        .padding(.horizontal, -28)
    }
}
