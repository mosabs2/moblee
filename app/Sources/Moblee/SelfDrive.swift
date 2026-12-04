import SwiftUI
import AppKit

// MARK: - The guide, for whoever moves a screen's steps onto the walk
//
// (0.18.0, stage 2a) `--self-drive` walks the app's real screens by itself and
// says, line by line, what held. It runs entirely inside the app's own process,
// in a real window kept far outside every screen, which never becomes the key
// window, with no Dock icon and no menu bar, and with every voice at nought. It
// finds each control by its accessibility identifier and presses it through
// the window's own accessibility elements, which an app may always do to
// itself: no Accessibility or Screen Recording permission is ever asked for,
// and nothing outside the app is driven. A window in front of the owner, or a
// sound from the speakers, is a fault in the walk.
//
// The walk is a table. Each area has one list of steps of its own, below, in
// its own section, so four builders can each move their screens' steps without
// touching one another's lines:
//
//     Walk.welcome    the welcome screen                       (home builder)
//     Walk.firstRun   naming, trust, build, the hand-over      (first-run builder)
//     Walk.home       the home screen, More, Settings          (home builder)
//     Walk.adding     Add more and its panels                  (adding builder)
//     Walk.rest       update, repair, Check my wiki, the Hub,  (the rest)
//                     drops, the example wiki and the others
//
// The walk runs them in that order. `--only home,adding` runs only those
// areas; the areas before them are skipped, and a step that needs what an
// earlier area would have made (a wiki, say) makes it itself, through the
// app's own code, as `Walk.ensureWiki` does.
//
// HOW TO ADD A STEP. A step is one line: what it proves, in words a person can
// read in the log, then what it does. Every step that fails stops the walk with
// FAILED, the words, and a list of every control on the screen at that moment.
//
//     .screen("the welcome opens", headline: WelcomeScreen.sentence)
//     .has("Start is there", "main-button", label: WelcomeScreen.start)
//     .lacks("the welcome has no way back", "back")
//     .press("Use my wiki takes the owner on", "use-my-wiki")
//     .key("Return presses Start", .return)
//     .key("Escape presses nothing here", .escape, taken: false)
//     .check("and the check-up opens") { w in w.flow.step == .checkup }
//     .act("the owner goes back") { w in w.flow.back() }
//
// `press` presses the control the way VoiceOver does, which runs the button's
// own action; a greyed-out control refuses, and the step fails. `key` sends
// Return or Escape to the window as the keyboard does, and fails unless a
// button took it (or, with `taken: false`, unless none did), so a step proves
// that Return presses the main button and Escape the quiet one; follow it with
// a `.check` on what the press did. Name a control by
// the identifier the screen gives it (`MobleeButton`'s `id`, or
// `.accessibilityIdentifier`), never by where it is drawn. The toolbar's
// controls are found the same way ("read-aloud", "text-smaller",
// "bigger-text", "home-menu").
//
// HOW TO WAIT FOR A SCREEN. `.screen(_, headline:)` waits until the screen's
// sentence (the `MacScreen` headline, identifier "headline") says exactly that,
// five seconds by default. Give the words from the screen's own constant
// (`WelcomeScreen.sentence`, `HomeScreen.sentence(home)`), never a copy, so a
// change of words cannot break the walk. A screen not yet built on `MacScreen`
// has no headline: wait with `.has` on one of its controls, or with `.check`
// on the model. Every step waits up to its `within` (three seconds unless said)
// for what it proves to come true, so nothing needs a pause in front of it.
//
// HOW TO CHECK WHAT A SCREEN SAYS. `.sees("…", words)` holds when any element on
// the screen, a sentence, a card or a button, says those words (they need only
// be part of what it says). `.has(_, id, label:)` checks one control's own
// words, and `enabled: false` that it is greyed out. For anything subtler, `.check`
// is handed the walker `w`: `w.says(_:)`, `w.label(of:)`, `w.node(_:)` (its role,
// say "AXMenuButton"), `w.frame(of:)` (its sideways place and its size, for a
// side that carries a meaning in a mirrored layout, or words that must grow),
// and the model, `w.flow`.
//
// WHAT IT CANNOT DO. An open menu (More, a pop-up) is a window of macOS's own,
// drawn on the screen wherever the window is, so the walk never opens one: it
// checks the menu's button is there, reads the list the menu is drawn from
// (`Walk.menuLines`, from `HomeMenu.lines`) and runs a line's own action. A
// sheet or a second window is fine as long as it belongs to the walk's window
// and is never ordered in by itself. Tab and Space are not sent: the window is
// never the key window, so the keyboard's round is left to the logic checks,
// which read each screen's own list of its stops.
//
// HOW TO RUN IT. Build, then, with an empty practice folder:
//
//     MOBLEE_PRACTICE=1 <app>/Contents/MacOS/Moblee --home <empty folder> \
//         --pack <working copy> --self-drive --latest 99.0.0 [--only welcome,home] [--rtl] [--dark]
//
// Add `--walk-tree` to list every element on the first screen, with its name
// and words, which is the quickest way to find what a new step should press.
// After the areas, the final tally (`Walk.tally`) reads what the whole walk
// left in the practice home: what was added is really there, and what was
// refused is not. The last line says `walked … every step held` and the exit
// code is 0, or a step says FAILED and the code is 1. (stage 4) Every step has
// moved: the old walk, SelfDriveLegacy.swift, is emptied.

@MainActor
enum SelfDrive {
    static var asked: Bool { Practice.args.contains("--self-drive") }

    /// Set while the walk runs in its own window off screen, so that the
    /// window's own start-up does not begin the old walk beside it.
    static private(set) var offScreen = false

    /// The areas asked for with `--only`, or every one.
    static var areas: [Walk.Area] {
        // (stage 2b, first run) `--move-to` is a short walk of its own, of the
        // move to Applications only, which ends the app when the move is made.
        if Placement.practiceFolder != nil { return [.firstRun] }
        guard let only = Flow.value(after: "--only", in: Practice.args) else { return Walk.Area.allCases }
        let named = only.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
        return Walk.Area.allCases.filter { named.contains($0.rawValue) }
    }

    /// Called from `MobleeApp.init`, before any scene or window of SwiftUI's
    /// own is made, so that the window the owner would see is never made at
    /// all. The walk ends the app itself, with its exit code. The move to
    /// Applications (`--move-to`) walks this way too, from stage 2b.
    static func runIfAsked() {
        guard asked else { return }
        offScreen = true
        // No Dock icon and no menu bar: nothing of the walk is ever something
        // the person at this Mac sees.
        NSApplication.shared.setActivationPolicy(.accessory)
        NSSetUncaughtExceptionHandler { e in
            FileHandle.standardError.write(
                "self-drive stopped by an exception: \(e.name.rawValue): \(e.reason ?? "")\n\(e.callStackSymbols.prefix(12).joined(separator: "\n"))\n"
                    .data(using: .utf8)!)
        }
        let flow = Flow()
        guard flow.isTestMode else {
            print("--self-drive only runs with --home <practice folder>; nothing was done.")
            exit(2)
        }
        let walker = Walker(flow: flow)
        Task { @MainActor in await walker.walk() }
        // A walk that hangs is ended, and says so, rather than left running
        // where nobody can see it: every step has a limit of its own, and the
        // whole walk has this one, far past its usual length.
        DispatchQueue.main.asyncAfter(deadline: .now() + 600) {
            print("self-drive: FAILED: the walk did not finish within ten minutes, and was ended")
            fflush(stdout)
            exit(1)
        }
        // The app's own event loop is never started, so nothing the owner does
        // can reach this copy: the main queue and the window are kept going by
        // hand until the walk ends the app. The timer is there so that the run
        // loop always has something to wait on rather than spinning.
        let tick = Timer(timeInterval: 0.25, repeats: true) { _ in }
        RunLoop.main.add(tick, forMode: .default)
        while true { _ = RunLoop.main.run(mode: .default, before: Date().addingTimeInterval(0.25)) }
    }
}

// MARK: - The table

/// (stage 4c) What one step of the walk keeps for a later one.
@MainActor
enum KeptForWalk {
    static var added: HomeModel.Tile?
}

@MainActor
enum Walk {
    enum Area: String, CaseIterable {
        case welcome
        case firstRun = "first-run"
        case home
        case adding
        case rest

        @MainActor var steps: [Step] {
            switch self {
            case .welcome: return Walk.welcome
            case .firstRun: return Walk.firstRun
            case .home: return Walk.home
            case .adding: return Walk.adding
            case .rest: return Walk.rest
            }
        }
    }

    enum Key { case `return`, escape }

    /// One line of the table. Made with the short forms below.
    struct Step {
        let says: String
        var within: Double = 3
        let kind: Kind

        enum Kind {
            case screen(headline: String)
            case sees(String)
            case has(String, label: String?, enabled: Bool?)
            case lacks(String)
            case press(String)
            case key(Key, taken: Bool)
            case check(@MainActor (Walker) -> Bool)
            case act(@MainActor (Walker) async -> Void)
        }

        /// Waits until the screen's sentence says exactly this.
        static func screen(_ says: String, headline: String, within: Double = 5) -> Step {
            Step(says: says, within: within, kind: .screen(headline: headline))
        }
        /// Something on the screen says these words.
        static func sees(_ says: String, _ words: String, within: Double = 3) -> Step {
            Step(says: says, within: within, kind: .sees(words))
        }
        /// The control is on the screen, with these words and in this state if given.
        static func has(_ says: String, _ id: String, label: String? = nil, enabled: Bool? = nil,
                        within: Double = 3) -> Step {
            Step(says: says, within: within, kind: .has(id, label: label, enabled: enabled))
        }
        /// No control of this name is on the screen.
        static func lacks(_ says: String, _ id: String, within: Double = 3) -> Step {
            Step(says: says, within: within, kind: .lacks(id))
        }
        /// Presses the control, as VoiceOver presses it.
        static func press(_ says: String, _ id: String, within: Double = 3) -> Step {
            Step(says: says, within: within, kind: .press(id))
        }
        /// Return or Escape, sent to the window as the keyboard sends it.
        /// `taken` says whether a button on the screen must take it (Return
        /// where there is a main button, Escape where there is a quiet one)
        /// or must not (a screen with no button for that key).
        static func key(_ says: String, _ key: Key, taken: Bool = true) -> Step {
            Step(says: says, within: 0, kind: .key(key, taken: taken))
        }
        /// Waits until this comes true.
        static func check(_ says: String, within: Double = 3, _ test: @escaping @MainActor (Walker) -> Bool) -> Step {
            Step(says: says, within: within, kind: .check(test))
        }
        /// Does something, through the app's own code, and proves nothing by itself.
        static func act(_ says: String, _ run: @escaping @MainActor (Walker) async -> Void) -> Step {
            Step(says: says, within: 0, kind: .act(run))
        }
    }
}

// MARK: - [AREA: welcome] the welcome screen (moved in stage 2a)

extension Walk {
    static var welcome: [Step] {
        [
            .check("the walk starts on a Mac with no wiki, at the welcome", within: 1) { w in
                w.flow.mode == .install && w.flow.step == .welcome
            },
            .screen("the welcome opens", headline: WelcomeScreen.sentence),
            .sees("and says what a wiki is", WelcomeScreen.lead),
            .has("Start is there, as the main button", "main-button", label: WelcomeScreen.start),
            .has("and Use my wiki beside it", "use-my-wiki", label: WelcomeScreen.haveOne),
            .check("and the way into the example wiki, where the app carries one") { w in
                !w.flow.hasExample || w.has(HomeMenu.exampleId)
            },
            .check("the window is laid out in the direction asked for (--rtl: right to left)", within: 1) { _ in
                Layout.mirrored == Practice.args.contains("--rtl")
            },
            .lacks("the first screen has no way back", "back"),
            .has("the toolbar has Read to me", ScreenReader.id),
            .has("and the text size, smaller", "text-smaller"),
            .has("and bigger", "bigger-text"),
            .lacks("and no More, which is the home screen's", HomeMenu.buttonId),
            .check("the main button is at the end the reading ends at") { w in
                guard let start = w.frame(of: "main-button"), let mine = w.frame(of: "use-my-wiki") else { return false }
                return Layout.mirrored ? start.midX < mine.midX : start.midX > mine.midX
            },
            .check("nothing has spoken, because nothing speaks unasked") { _ in
                Speaker.shared.timesAsked == 0 && Speaker.shared.speakingId == nil
            },
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the whole screen, both sentences and the buttons by name") { w in
                Speaker.shared.speakingId == ScreenReader.id
                    && ScreenReader.shared.speech == WelcomeScreen.speech(hasExample: w.flow.hasExample)
            },
            .press("pressed again", ScreenReader.id),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },
            .act("the words are put at the normal size") { _ in TextSize.shared.step = .normal },
            .act("the headline is measured") { w in w.measured["headline"] = w.frame(of: "headline")?.height ?? 0 },
            .press("Bigger text is pressed", "bigger-text"),
            .check("and the words are a step bigger") { _ in TextSize.shared.step == TextSize.Step.normal.up },
            .act("and up to the largest") { w in
                for _ in 0..<6 where TextSize.shared.step.up != nil { _ = w.press("bigger-text"); await w.pause(0.3) }
            },
            .check("the words reach the largest step") { _ in TextSize.shared.step == .largest },
            .has("and Bigger text is greyed there", "bigger-text", enabled: false),
            .check("and the headline grew with them, never shrunk to fit", within: 4) { w in
                let was = w.measured["headline"] ?? 0
                return was > 0 && (w.frame(of: "headline")?.height ?? 0) >= was * 1.5
            },
            .has("and Start is still on the screen", "main-button", label: WelcomeScreen.start),
            // (stage 2) The whole welcome fits the window of drawing A-10 at
            // the largest step, so nothing has to be scrolled to reach Start.
            .check("and the whole welcome fits the window without scrolling, Start and all", within: 4) { w in
                guard let start = w.frame(of: "main-button"), let use = w.frame(of: "use-my-wiki") else { return false }
                return start.minY >= 0 && use.minY >= 0 && w.window.frame.height <= 702
            },
            .act("and back down to normal") { w in
                for _ in 0..<6 where TextSize.shared.step.down != nil { _ = w.press("text-smaller"); await w.pause(0.3) }
            },
            .check("the words are back at normal") { _ in TextSize.shared.step == .normal },
            .check("the way into the example wiki opens it, where the app carries one") { w in
                guard w.flow.hasExample else { return true }
                if w.flow.example == nil { _ = w.press(HomeMenu.exampleId) }
                return w.flow.example != nil
            },
            .act("and the example is closed") { w in w.flow.closeExample() },
            .screen("which puts the welcome back", headline: WelcomeScreen.sentence),
            .key("Escape is pressed", .escape, taken: false),
            .check("and does nothing, as the welcome has no quiet button", within: 1) { w in
                w.flow.mode == .install && w.flow.step == .welcome && w.flow.example == nil
            },
            .press("Use my wiki is pressed", "use-my-wiki"),
            .check("and takes the owner on, asking for the wiki they have") { w in
                w.flow.step == .checkup && w.flow.wantsExisting
            },
            .act("the owner comes back to the welcome") { w in await w.pause(0.6); w.flow.back() },
            .screen("the welcome is back", headline: WelcomeScreen.sentence),
            .act("a moment, as the screen settles") { w in await w.pause(0.6) },
            .key("Return is pressed", .return),
            .check("and presses Start: the check-up opens, for a new wiki") { w in
                w.flow.step == .checkup && !w.flow.wantsExisting
            },
        ]
    }
}

// MARK: - [AREA: first run] naming, trust, build and the hand-over (moved in stage 2b)

extension Walk {
    /// The install from the check-up to the hand-over and its floating guide,
    /// with a real install into the practice home on the way; or, with
    /// `--move-to`, the move to Applications alone.
    static var firstRun: [Step] {
        Placement.practiceFolder != nil ? moveToApplications : install
    }

    /// Puts a name in the name box. The box's own element is given the words
    /// as a screen reader gives them, which shows them in the box; SwiftUI is
    /// told of a change only by typing, and the walk's window is never the key
    /// window, so nothing can be typed. The name is then given to the model
    /// the box is bound to, and the next step checks that the box and the
    /// greeting show it.
    static func typeName(_ w: Walker, _ words: String) async {
        let set = NSSelectorFromString("setAccessibilityValue:")
        for n in w.nodes().filter({ $0.id == NameScreen.fieldId }).reversed() {
            guard let o = n.object as? NSObject, o.responds(to: set) else { continue }
            o.perform(set, with: words)
            break
        }
        await w.pause(0.2)
        if w.flow.ownerName != words { w.flow.ownerName = words }
        await w.pause(0.2)
    }

    /// The practice home's folder for Claude's conversations in the wiki,
    /// which the guide watches (see `HandoverGuide`).
    static func claudeProjectFolder(_ w: Walker) -> URL? {
        guard let vault = w.flow.install.vaultPath else { return nil }
        return w.flow.home.appendingPathComponent(".claude/projects", isDirectory: true)
            .appendingPathComponent(HandoverGuide.projectFolderName(forVault: vault), isDirectory: true)
    }

    /// Whether any part of a window is on any screen.
    static func onAScreen(_ frame: CGRect) -> Bool { NSScreen.screens.contains { $0.frame.intersects(frame) } }

    static var install: [Step] {
        let name = "Tom & Sam", light = "نور"
        return [
            .act("the check-up, where the welcome left the owner") { w in
                if w.flow.step == .welcome { w.flow.wantsExisting = false; w.flow.step = .checkup }
            },
            .check("the check-up is open (the rest area's screen)", within: 5) { w in w.flow.step == .checkup },
            .act("a moment, while it looks at the Mac") { w in await w.pause(1.5) },
            .act("Next on the check-up") { w in if !w.press("main-button") { w.flow.next() } },

            // The name
            .screen("the name screen opens", headline: NameScreen.words, within: 10),
            .has("the box is there", NameScreen.fieldId),
            .has("Next is there, greyed until a name is typed", "main-button", label: NameScreen.next, enabled: false),
            .has("the way back is in the toolbar", "back"),
            .check("the way back is at the toolbar's leading end, across the window from Read to me") { w in
                // The toolbar is the window's own: it mirrors with the Mac's
                // language, not with --rtl, which mirrors the screens.
                guard let back = w.frame(of: "back"), let read = w.frame(of: ScreenReader.id),
                      let width = w.window.contentView?.bounds.width else { return false }
                return (back.midX < width / 2) != (read.midX < width / 2)
            },
            .check("and Next is in the middle of the window, in either direction") { w in
                guard let next = w.frame(of: "main-button"), let width = w.window.contentView?.bounds.width else { return false }
                return abs(next.midX - width / 2) < 10
            },
            .key("Return does nothing while Next is greyed", .return, taken: false),
            .check("and the screen stays", within: 1) { w in w.flow.step == .name },
            .act("a name is put in the box") { w in await typeName(w, name) },
            .has("the box shows it", NameScreen.fieldId, label: name),
            .sees("and the greeting says it back", NameScreen.greeting(name)),
            .has("Next is live now", "main-button", enabled: true),
            .act("an Arabic name instead") { w in await typeName(w, light) },
            .has("the box shows the Arabic name as written", NameScreen.fieldId, label: light),
            .check("and the wiki is called after it, with nothing invisible in its name") { w in
                w.flow.wikiName == light + " Wiki"
                    && !w.flow.wikiName.contains(OwnWords.isolate) && !w.flow.wikiName.contains(OwnWords.pop)
            },
            .act("and back to the first name") { w in await typeName(w, name) },
            .check("nothing has spoken yet") { _ in Speaker.shared.speakingId == nil },
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the question, the greeting with the name in its own voice, and Next") { w in
                Speaker.shared.speakingId == ScreenReader.id
                    && ScreenReader.shared.speech == NameScreen.speech(name: w.flow.trimmedName)
                    && ScreenReader.shared.speech.pieces.contains { $0.whose == .theOwners }
            },
            .press("and pressed again", ScreenReader.id),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },
            .press("the way back", "back"),
            .check("goes back to the check-up") { w in w.flow.step == .checkup },
            .act("and the owner comes forward again") { w in await w.pause(0.7); if !w.press("main-button") { w.flow.next() } },
            .screen("the name screen is back", headline: NameScreen.words, within: 10),
            .check("with the name still in it") { w in w.flow.ownerName == name },
            .act("a moment, as the screen settles") { w in await w.pause(0.7) },
            .key("Return presses Next", .return),
            .check("and the question of which assistant opens") { w in w.flow.step == .assistant },

            // Which assistant
            .screen("which assistant", headline: AssistantScreen.question),
            .check("nothing is chosen for the owner") { w in w.flow.assistant == nil },
            .has("Next is greyed until one is chosen", "main-button", enabled: false),
            .has("the three choices are there: Claude", AssistantChoice.id(.claude), label: Assistant.claude.name),
            .has("ChatGPT", AssistantChoice.id(.chatgpt), label: Assistant.chatgpt.name),
            .has("and Both", AssistantChoice.id(.both), label: Assistant.both.name),
            .lacks("the install's question has no quiet button: the way back is in the toolbar", "quiet"),
            .has("and the way back", "back"),
            .key("Return does nothing while Next is greyed", .return, taken: false),
            .check("and the question stays, unanswered", within: 1) { w in
                w.flow.step == .assistant && w.flow.assistant == nil
            },
            .press("the ChatGPT card is pressed", AssistantChoice.id(.chatgpt)),
            .check("and answers the question") { w in w.flow.assistant == .chatgpt },
            .press("the Claude card is pressed", AssistantChoice.id(.claude)),
            .check("and changes the answer") { w in w.flow.assistant == .claude },
            .has("Next is live now", "main-button", enabled: true),
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the question, each choice and which is chosen, and Next") { w in
                ScreenReader.shared.speech == AssistantScreen.speech(purpose: .install, chosen: .claude, lines: [])
                    && ScreenReader.shared.speech.plain.contains("This is the one you have chosen")
            },
            .press("and pressed again", ScreenReader.id),
            .act("a moment") { w in await w.pause(0.7) },
            .key("Return presses Next", .return),
            .act("where Claude's app is not on this Mac, its Get is shown; the walk goes on past it") { w in
                await w.pause(0.6)
                if w.flow.step == .assistant {
                    w.say("Claude's app is not on this Mac, so Get was shown; going on to the promise")
                    w.flow.step = .promise
                }
            },

            // The promise
            .screen("the promise opens", headline: PromiseScreen.words(for: .claude).sentence),
            .has("Make my wiki is the main button", "main-button", label: PromiseScreen.make),
            .check("and names the folder it will make") { w in w.says("“\(w.flow.wikiName)”") },
            .lacks("with no wiki of that name here, no Use my wiki", PromiseScreen.useId),
            .has("the way back", "back"),
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the three things, then Make my wiki") { w in
                let said = ScreenReader.shared.speech.plain
                return said.contains("One: a folder for your wiki") && said.hasSuffix("Buttons: \(PromiseScreen.make).")
            },
            .press("and pressed again", ScreenReader.id),
            .act("a moment") { w in await w.pause(0.7) },
            .key("Return presses Make my wiki", .return),
            .check("and the build starts") { w in w.flow.step == .build },

            // The build
            .lacks("the build has no way back", "back"),
            .check("and no button while it runs, where a greyed one used to stand in for the work", within: 1) { w in
                w.flow.install.phase != .running || !w.has("main-button")
            },
            .check("the build finishes", within: 180) { w in w.flow.install.phase == .finished },
            .screen("and says the wiki is ready", headline: "Your wiki is ready."),
            .has("Next is the main button", "main-button", label: "Next"),
            .check("the answer went to the installer as --assistant claude") { w in
                let a = w.flow.install.lastArguments
                guard let i = a.firstIndex(of: "--assistant"), i + 1 < a.count else { return false }
                return a[i + 1] == "claude" && a.contains { $0.hasSuffix("scripts/install.sh") }
            },
            .check("the installer kept the answer on record") { w in Assistant.stored(home: w.flow.home) == .claude },
            .check("an install for Claude asks for no Trust step") { w in
                !w.flow.install.trustNeeded && !Trust.pending(home: w.flow.home)
            },
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the sentence, every line of the list, then Next") { w in
                ScreenReader.shared.speech == BuildScreen.speech(w.flow.install)
                    && w.flow.install.items.allSatisfy { ScreenReader.shared.speech.plain.contains(BuildTile.said($0)) }
            },
            .press("and pressed again", ScreenReader.id),
            .act("a moment") { w in await w.pause(0.7) },
            .key("Return presses Next", .return),
            .check("and the hand-off opens, the Trust screen skipped") { w in w.flow.step == .handoff },

            // The hand-off
            .screen("the hand-off", headline: HandoffScreen.sentence(for: .claude, opened: false)),
            .has("Open Claude is the main button", "main-button", label: "Open Claude"),
            .has("What was made beside it", "what-was-made", label: HandoffScreen.whatWasMade),
            .has("and the films under the steps", "watch-films", label: Films.offerTitle),
            .sees("the paid plan is said", HandoffScreen.paidPlan),
            .lacks("there is no way back from the hand-off", "back"),
            .key("Escape presses nothing here", .escape, taken: false),
            .check("and the hand-off stays", within: 1) { w in w.flow.step == .handoff },
            .press("What was made is pressed", "what-was-made"),
            .screen("and shows what was made", headline: "This is everything Moblee made on your Mac."),
            .has("with Show in Finder", "show-in-finder", label: HandoffScreen.showInFinder),
            .has("and a way back", "back"),
            .press("the way back", "back"),
            .screen("puts the steps back", headline: HandoffScreen.sentence(for: .claude, opened: false)),
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the three steps, the plan, then the buttons") { _ in
                let said = ScreenReader.shared.speech.plain
                return said.contains("one, click Code at the top") && said.contains(HandoffScreen.paidPlan)
                    && said.hasSuffix("Buttons: \(HandoffScreen.whatWasMade), Open Claude.")
            },
            .press("and pressed again", ScreenReader.id),
            .act("a moment") { w in await w.pause(0.7) },
            .key("Return presses Open Claude", .return),

            // The floating guide
            .check("the floating guide comes up in Moblee's place", within: 3) { _ in HandoverGuide.shared.panel != nil },
            .check("kept outside every screen, and never the key window, in a walk") { _ in
                guard let p = HandoverGuide.shared.panel else { return false }
                return !onAScreen(p.frame) && !p.isKeyWindow && !p.canBecomeKey
            },
            .sees("in a practice run it says Claude was not opened", HandoverGuide.openLine(.claude, open: false, practice: true)),
            .has("step 1 is Click Code", "guide-step", label: "Click Code"),
            .has("with the paid plan said at the step it applies to", "guide-note"),
            .has("I can't see Code is the way out", HandoverGuide.quietId, label: HandoverGuide.cannotSeeCode),
            .has("and Next", HandoverGuide.nextId, label: HandoverGuide.next),
            .sees("and the steps after it are listed", "Then step 2: Pick \(name.split(separator: " ")[0]) Wiki"),
            .press("I can't see Code is pressed", HandoverGuide.quietId),
            .has("and the guide says what to do instead", "guide-help"),
            // (stage 4b, screens H4) Back to Moblee is the main button there,
            // with Claude's plans beside it; the steps are the quiet way back.
            .has("with Back to Moblee as its main button", HandoverGuide.nextId, label: HandoverGuide.backToMoblee),
            .has("and See Claude's plans beside it", "guide-secondary", label: HandoverGuide.seePlans),
            .press("Back to the steps", HandoverGuide.quietId),
            .has("puts step 1 back", "guide-step", label: "Click Code"),
            .press("Next", HandoverGuide.nextId),
            .has("step 2 is picking the wiki", "guide-step", label: "Pick"),
            .press("the guide's own Read to me", HandoverGuide.readId),
            .check("reads the step, its buttons and what comes after") { _ in
                Speaker.shared.speakingId == HandoverGuide.readId
                    && HandoverGuide.shared.speech.plain.contains("Step 2 of 3.")
                    && HandoverGuide.shared.speech.plain.contains("Then: Say")
            },
            .press("and pressed again", HandoverGuide.readId),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },
            .act("Claude begins a conversation in the wiki (a file where Claude keeps them)") { w in
                guard let folder = claudeProjectFolder(w) else { w.fail("the install left no wiki path") }
                try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
                try? "{}\n".write(to: folder.appendingPathComponent("walk.jsonl"), atomically: true, encoding: .utf8)
            },
            .check("the guide sees it for itself and moves on to the last step", within: 4) { _ in
                HandoverGuide.shared.startedThere && HandoverGuide.shared.isLast
            },
            .has("which says the words", "guide-step", label: "Say"),
            .has("and asks Done", HandoverGuide.nextId, label: HandoffScreen.done),
            .press("Done is pressed", HandoverGuide.nextId),
            .check("the guide goes; in a walk the app is not ended by it") { _ in
                HandoverGuide.shared.finished && HandoverGuide.shared.panel == nil
            },
            .screen("Moblee's window says the words are copied", headline: HandoffScreen.sentence(for: .claude, opened: true)),
            .has("Done is the main button", "main-button", label: HandoffScreen.done),
            .has("and the steps can be shown again", "show-guide"),
            .press("Show the steps again", "show-guide"),
            .check("brings the guide back", within: 3) { _ in HandoverGuide.shared.panel != nil },
            .act("and it is put away") { _ in HandoverGuide.shared.close() },
            .check("nothing spoke but what the walk asked for") { _ in Speaker.shared.speakingId == nil },
        ]
    }

    /// `--move-to <scratch folder>`: the app offers to move itself, the real
    /// button is pressed, and the walk ends there, because a moved app goes on
    /// living in a bundle that is now in the Bin. app/scripts/test-app.sh reads
    /// the folders after, and these three lines of the log.
    static var moveToApplications: [Step] {
        var steps: [Step] = [
            .check("opened outside Applications, the app offers to move itself first", within: 2) { w in w.flow.offerMove },
            .check("and nothing else has started behind the offer") { w in
                !w.flow.homeModel.loaded && w.flow.install.phase == .idle
            },
            .screen("the move screen opens", headline: PlacementScreen.sentence(.asking, why: nil)),
            .has("Move to Applications is the main button", "main-button", label: PlacementScreen.move),
            .has("and Not now the quiet one", "quiet", label: PlacementScreen.notNow),
            .lacks("with no way back", "back"),
            .press("Move to Applications is pressed", "main-button"),
        ]
        if Placement.practiceBreak != nil {
            steps += [
                .check("a copy that fails its check is not called a move", within: 15) { w in
                    w.flow.offerMove && w.flow.moveOutcome == nil && w.has("main-button")
                        && w.label(of: "headline") != PlacementScreen.sentence(.moving, why: nil)
                },
                .has("and OK is the way on", "main-button", label: PlacementScreen.ok),
                .press("OK is pressed", "main-button"),
                .check("and the welcome follows") { w in !w.flow.offerMove && w.flow.step == .welcome },
                .act("the broken move changed nothing and the app carried on") { w in
                    w.say("the broken move changed nothing and the app carried on"); exit(0)
                },
            ]
        } else {
            steps += [
                .check("the move settles where Moblee lives and carries on", within: 60) { w in
                    !w.flow.offerMove && w.flow.moveOutcome != nil
                },
                .act("and the walk ends") { w in
                    let there = Placement.practiceFolder?.appendingPathComponent("Moblee.app", isDirectory: true)
                    w.say(w.flow.moveOutcome == there.map { .moved($0) } ? "moved" : "already there, and that one is used")
                    exit(0)
                },
            ]
        }
        return steps
    }
}

// MARK: - [AREA: home] the home screen (moved in stage 2a)

extension Walk {
    /// The cards the home screen is walked with: two things agreed with Claude
    /// that the app adds by itself or hands to Terminal, one done by clicks
    /// inside Claude, and three drafted skills (an honest one, one that is
    /// really a link outside the wiki, one wearing a Moblee skill's name), and
    /// two requests that try to smuggle a path or a command in through a key.
    static let homeRequests = """
    {"requests": [
      {"kind": "item", "key": "trips", "why": "You said you travel most months.", "asked": "2026-09-19", "status": "waiting"},
      {"kind": "item", "key": "videos", "why": "You save videos to watch later.", "asked": "2026-09-19", "status": "waiting"},
      {"kind": "item", "key": "google", "why": "Your calendar lives in Google.", "asked": "2026-09-20", "status": "waiting"},
      {"kind": "item", "key": "trips; touch /tmp/moblee-pwned", "why": "x", "status": "waiting"},
      {"kind": "skill", "key": "gym-log", "why": "You asked to log gym sets by saying log gym.", "status": "waiting"},
      {"kind": "skill", "key": "sneaky", "why": "Trust me.", "status": "waiting"},
      {"kind": "skill", "key": "brain", "why": "A better brain.", "status": "waiting"},
      {"kind": "skill", "key": "../../escape", "why": "x", "status": "waiting"}
    ]}
    """

    /// A wiki in the practice home, made through the install's own code when
    /// no earlier area of this walk made one through the screens. Then the
    /// cards above are put waiting in it and the home screen is opened, as an
    /// owner meets it on a later day. Any area that needs the home screen with
    /// things waiting can start with this step.
    static func ensureWiki(_ w: Walker) async {
        let flow = w.flow
        if HomeModel.existingVault(home: flow.home) == nil {
            guard let pack = flow.bundledPack else { w.fail("there is no pack to make a wiki from (--pack)") }
            if flow.trimmedName.isEmpty { flow.ownerName = "Tom & Sam" }
            flow.assistant = .claude
            let place = flow.freeLocation()
            w.say("making a wiki through the install's own code, as \(place.name)")
            flow.install.start(home: flow.home, ownerName: flow.trimmedName, wikiName: place.name,
                               location: place.url, bundledPack: pack, assistant: .claude)
            let by = Date().addingTimeInterval(180)
            while (flow.install.phase == .idle || flow.install.phase == .running) && Date() < by { await w.pause(0.2) }
            guard flow.install.phase == .finished else { w.fail("the install did not finish: \(flow.install.phase)") }
        }
        guard let vault = HomeModel.existingVault(home: flow.home) else { w.fail("no wiki was found after the install") }
        let fm = FileManager.default
        // For the final tally: the real brain skill, before a drafted skill of
        // the same name is put waiting beside it.
        if w.noted["brain-before"] == nil {
            let brain = flow.home.appendingPathComponent(".claude/skills/brain/SKILL.md")
            w.noted["brain-before"] = (try? Data(contentsOf: brain))?.base64EncodedString() ?? ""
        }
        let dir = vault.appendingPathComponent(".moblee", isDirectory: true)
        try? fm.createDirectory(at: dir, withIntermediateDirectories: true)
        try? homeRequests.write(to: dir.appendingPathComponent("requests.json"), atomically: true, encoding: .utf8)
        let drafts = vault.appendingPathComponent("made-for-you/skills", isDirectory: true)
        let skillText = "---\nname: NAME\ndescription: Logs the owner's gym sets when they say log gym.\n---\n\n# NAME\n\nWrite the sets to the Gym Log page.\n"
        for name in ["gym-log", "brain"] {
            try? fm.createDirectory(at: drafts.appendingPathComponent(name), withIntermediateDirectories: true)
            try? skillText.replacingOccurrences(of: "NAME", with: name)
                .write(to: drafts.appendingPathComponent("\(name)/SKILL.md"), atomically: true, encoding: .utf8)
        }
        let outside = flow.home.appendingPathComponent("outside-the-wiki", isDirectory: true)
        try? fm.createDirectory(at: outside, withIntermediateDirectories: true)
        try? skillText.write(to: outside.appendingPathComponent("SKILL.md"), atomically: true, encoding: .utf8)
        try? fm.createSymbolicLink(at: drafts.appendingPathComponent("sneaky"), withDestinationURL: outside)
        flow.closeExample()
        flow.homeModel.load(home: flow.home, bundledPack: flow.bundledPack)
        flow.mode = .home
        let by = Date().addingTimeInterval(30)
        while !flow.homeModel.loaded && Date() < by { await w.pause(0.2) }
    }

    /// The More menu's lines, from the list the real menu is drawn from. An
    /// open menu is a window of macOS's own, drawn on the screen, so the walk
    /// never opens it: it reads the menu's own list and runs a line's own
    /// action, which is what choosing that line does.
    static func menuLines(_ w: Walker) -> [HomeMenu.Line] {
        HomeMenu.lines(flow: w.flow, home: w.flow.homeModel, openSettings: { openSettings(w) })
    }

    /// The walk was started with `--latest`, standing in for GitHub saying a
    /// newer Moblee is out.
    static var latestAsked: Bool { Flow.value(after: "--latest", in: Practice.args) != nil }

    /// (stage 2) Settings, as the app's own Settings scene draws it, in a
    /// second window that belongs to the walk: off screen like the first,
    /// never the key window, and closed again by the walk. The walker reads
    /// and presses its controls as it does the main window's.
    static func openSettings(_ w: Walker) {
        guard w.extraWindows.isEmpty else { return }
        let view = SettingsScreen().environmentObject(w.flow)
        let host = NSHostingController(rootView: AnyView(view))
        let window = PictureWindow(contentRect: NSRect(x: 0, y: 0, width: 520, height: 640),
                                   styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.title = "Moblee Settings"
        if Practice.args.contains("--dark") { window.appearance = NSAppearance(named: .darkAqua) }
        window.contentViewController = host
        window.setFrameOrigin(PictureWindow.outOfSight)
        window.orderFrontRegardless()
        w.extraWindows.append(window)
    }

    static func closeSettings(_ w: Walker) {
        for window in w.extraWindows {
            window.orderOut(nil)
            window.contentViewController = nil
            window.close()
        }
        w.extraWindows.removeAll()
    }

    /// A segment of a segmented picker, by its words (a segment carries no
    /// identifier of its own).
    /// (stage 4) One of Settings' three reading paces, by its own name: they
    /// are buttons now, whose words grow with the text, not a segmented control.
    static func pressSegment(_ w: Walker, _ pace: ReadingPace.Pace) {
        _ = w.press(ReadingPace.optionId(pace))
    }

    static let homeSentence = "Claude has these ready for you."

    /// The room inside the main window, under its title bar and toolbar.
    static func contentSize(_ w: Walker) -> CGSize {
        w.window.contentLayoutRect.size
    }

    /// (stage 2) The Settings window, from More's last line: every group in
    /// it, every control by name, and what each of the actions does. The
    /// actions open in the main window, as they did from the old menu, and
    /// only from the ordinary home screen: while another screen is showing,
    /// Settings greys them and says why.
    static var settingsSteps: [Step] {
        [
            .check("More's last line is Settings…") { w in menuLines(w).last?.id == HomeMenu.settingsId },
            .act("Settings… is chosen in More") { w in menuLines(w).first { $0.id == HomeMenu.settingsId }?.run() },
            .has("and the Settings window opens, with Change assistant…", "change-assistant",
                 label: SettingsScreen.changeAssistantTitle, enabled: true, within: 5),
            .check("its five groups are there: your assistant, your wiki, updates, text size, Read to me") { w in
                SettingsScreen.sections.allSatisfy { w.says($0) }
            },
            .check("it says which assistant the wiki is for, and which wiki") { w in
                w.says(w.flow.homeModel.assistant.name) && w.says(w.flow.homeModel.titleName ?? "\u{0}")
            },
            .lacks("there is no Test the guard, which is for an owner who uses ChatGPT", "prove-guard"),
            .has("Switch wiki… is there", HomeMenu.useOtherWikiId, label: HomeMenu.useOtherWikiTitle, enabled: true),
            .has("and Check for Updates…", "check-for-updates", label: SettingsScreen.checkTitle),
            .check("with this Moblee's own version beside it") { w in w.says(SettingsScreen.appVersion) },
            .check("with --latest 99.0.0, the newer Moblee is offered, with Skip this version and Update Moblee") { w in
                !latestAsked || (w.has("download-newer") && w.has("newer-not-now")
                                 && w.says(HomeMenu.newerReleaseSaid("99.0.0")))
            },
            .has("the text size is a slider", "text-size-setting"),
            .check("which moves the words a step bigger, as the toolbar's Bigger text does") { w in
                if TextSize.shared.step == .normal, let n = w.node("text-size-setting") {
                    _ = Walker.callBool(n.object, "accessibilityPerformIncrement")
                }
                return TextSize.shared.step == .littleBigger
            },
            .check("and draws its line at that size") { w in w.says(SettingsScreen.textSample) },
            .check("and a step back down") { w in
                if TextSize.shared.step == .littleBigger, let n = w.node("text-size-setting") {
                    _ = Walker.callBool(n.object, "accessibilityPerformDecrement")
                }
                return TextSize.shared.step == .normal
            },
            .has("how fast Read to me reads is there", ReadingPace.controlId),
            .check("at Usual, Moblee's own pace, until the owner changes it", within: 1) { _ in
                ReadingPace.shared.pace == .usual
            },
            .check("Slower is chosen, and Read to me reads slower than Usual") { w in
                if ReadingPace.shared.pace == .usual { pressSegment(w, .slower) }
                return ReadingPace.shared.pace == .slower && ReadingPace.Pace.slower.rate < ReadingPace.Pace.usual.rate
            },
            .press("Hear it is pressed", ReadingPace.sampleId),
            .check("and reads its one sentence (at nought, in a walk)") { _ in
                Speaker.shared.speakingId == ReadingPace.sampleId || Speaker.shared.timesAsked > 0
            },
            .check("and, pressed again, it stops") { w in
                if Speaker.shared.speakingId == ReadingPace.sampleId { w.press(ReadingPace.sampleId) }
                return Speaker.shared.speakingId == nil
            },
            .check("Usual is chosen again") { w in
                if ReadingPace.shared.pace != .usual { pressSegment(w, .usual) }
                return ReadingPace.shared.pace == .usual
            },
            // (stage 4) The three paces' words grow with the text, as the
            // segmented control's never did.
            .act("the pace's words are measured") { w in
                w.measured["pace"] = w.frame(of: ReadingPace.optionId(.usual))?.height ?? 0
            },
            .act("the words are made as big as they go") { w in
                TextSize.shared.step = .largest; await w.pause(0.6)
            },
            .check("and the pace's words grow with them") { w in
                (w.frame(of: ReadingPace.optionId(.usual))?.height ?? 0) > (w.measured["pace"] ?? 0) + 3
                    && (w.measured["pace"] ?? 0) > 0
            },
            .act("and come back to normal") { w in
                TextSize.shared.step = .normal; await w.pause(0.4)
            },
            .check("with --latest 99.0.0, Skip this version is pressed, and the version is remembered as skipped") { w in
                guard latestAsked else { return true }
                if w.flow.homeModel.newerRelease != nil { w.press("newer-not-now") }
                return w.flow.homeModel.newerRelease == nil && NewerRelease.setAside(home: w.flow.home) == "99.0.0"
            },
            .lacks("and the home screen's line, with its Update…, is gone", HomeScreen.updateMobleeId),
            .lacks("and Settings no longer offers it", "download-newer"),
            .act("Moblee looks again for a newer one") { w in w.flow.homeModel.lookForNewerRelease(); await w.pause(0.5) },
            .check("and the skipped version is not offered again") { w in w.flow.homeModel.newerRelease == nil },
            .act("the wiki is said, for a moment, to be for ChatGPT as well") { w in w.flow.homeModel.assistant = .both },
            .has("and Settings offers Test the guard…", "prove-guard", label: SettingsScreen.testGuardTitle, enabled: true),
            .press("Test the guard… is pressed", "prove-guard"),
            .check("and the guard's test opens in the main window, in place of the home screen") { w in
                w.flow.homeModel.trustOpen && !HomeMenu.shows(flow: w.flow, home: w.flow.homeModel)
            },
            // (stage 4b, cold review H1) Escape on the Trust screen does
            // nothing: its Not now puts off the safety step.
            .has("the Trust screen has its quiet Not now", "quiet", label: TrustScreen.notNow),
            .key("Escape is pressed on the Trust screen", .escape, taken: false),
            .check("and does nothing: the step is not put off, the screen stays", within: 1) { w in
                w.flow.homeModel.trustOpen && !w.flow.homeModel.trustSetAside
            },
            .has("while it is open, Settings greys Change assistant, which opens from the home screen",
                 "change-assistant", enabled: false),
            .has("and Switch wiki", HomeMenu.useOtherWikiId, enabled: false),
            .sees("and says why", SettingsScreen.fromHome(testsGuard: true)),
            .act("the owner leaves the test, and the wiki is for Claude alone again") { w in
                w.flow.homeModel.trustOpen = false; w.flow.homeModel.assistant = .claude
            },
            .screen("the home screen is back", headline: homeSentence),
            .lacks("and Settings drops Test the guard again", "prove-guard"),
            .press("Change assistant… is pressed", "change-assistant"),
            .check("and the question of which assistant opens in the main window, as Change did in the old menu") { w in
                w.flow.mode == .update && w.flow.askingAssistant
            },
            .act("the owner leaves the question unanswered") { w in
                w.flow.mode = .home; w.flow.askingAssistant = false
            },
            .screen("the home screen is back", headline: homeSentence),
            .act("the wiki is noted") { w in w.noted["wiki"] = w.flow.homeModel.titleName ?? "" },
            .press("Switch wiki… is pressed", HomeMenu.useOtherWikiId),
            .check("and the chooser of a wiki already on this Mac opens in the main window") { w in w.flow.mode == .adopt },
            .act("the owner goes back without choosing") { w in await w.pause(0.5); w.flow.adoptBack() },
            .screen("the home screen is back, on the same wiki", headline: homeSentence),
            .check("the same wiki") { w in (w.flow.homeModel.titleName ?? "") == w.noted["wiki"] },
            .act("Settings is closed") { w in closeSettings(w) },
            .lacks("and its controls go with it", "change-assistant"),
        ]
    }

    /// The cards the screen is showing, from the screen's own rule.
    static func shownKeys(_ w: Walker) -> [String] {
        HomeScreen.shown(from: w.flow.homeModel.tiles).map(\.key)
    }

    static var home: [Step] {
        [
            .act("the home screen, with things waiting") { w in await ensureWiki(w) },
            .check("the cards agreed with Claude are waiting", within: 30) { w in
                let keys = w.flow.homeModel.tiles.map(\.key)
                return keys.contains("trips") && keys.contains("videos") && keys.contains("google")
            },
            .check("and nothing with a path or a command in its key made a card") { w in
                !w.flow.homeModel.tiles.contains { $0.key.contains("/") || $0.key.contains(";") }
            },
            .screen("the home screen opens", headline: "Claude has these ready for you.", within: 10),
            .check("its sentence is the screen's own for this state") { w in
                w.label(of: "headline") == HomeScreen.sentence(w.flow.homeModel)
            },
            .check("every card the screen shows is on it, by name", within: 5) { w in
                let shown = shownKeys(w)
                return shown.count == 3 && shown.allSatisfy { w.has("card-" + $0) }
            },
            .check("and the line saying how many more come after them") { w in
                guard let more = HomeScreen.moreAfterThese(tiles: w.flow.homeModel.tiles.count,
                                                           shown: shownKeys(w).count) else { return true }
                return w.says(more)
            },
            .has("the top card's Add is there", "tile-trips", label: "Add"),
            .lacks("and it is the screen's one main button, so nothing else is called that", "main-button"),
            .has("Add more is along the foot", HomeScreen.addMoreId, label: AddMore.wayIn),
            .has("and Open Claude beside it", HomeScreen.openClaudeId, label: "Open Claude"),
            .has("the toolbar has Read to me", ScreenReader.id),
            .has("and the text size", "bigger-text"),
            .has("and More", HomeMenu.buttonId, label: "More"),
            .check("which is a real pull-down menu") { w in w.node(HomeMenu.buttonId)?.role == "AXMenuButton" },
            .check("More holds Check my wiki, the example wiki and Settings, in that order") { w in
                var want = [HomeScreen.checkWiki]
                if w.flow.hasExample { want.append(ExampleReader.wayIn) }
                want.append("Settings…")
                return menuLines(w).map(\.title) == want
            },
            .check("the toolbar runs the way the words do: Read to me first, More at the far end (--rtl: from the right)") { w in
                guard let read = w.frame(of: ScreenReader.id), let more = w.frame(of: HomeMenu.buttonId) else { return false }
                let middle = w.window.frame.width / 2
                return Layout.mirrored ? (read.midX > more.midX && more.midX < middle)
                                       : (read.midX < more.midX && more.midX > middle)
            },
            .check("with --latest 99.0.0, a newer Moblee is said under the sentence, in the screen's own words",
                   within: 10) { w in
                guard latestAsked else { return true }
                guard let v = w.flow.homeModel.newerRelease, w.flow.homeModel.newerReleaseLineAllowed else { return false }
                return w.says(HomeScreen.newerReleaseSentence(v))
            },
            .check("with its own Update… beside it, where stage 1 sent the owner to More and then Settings") { w in
                guard latestAsked else { return true }
                return w.label(of: HomeScreen.updateMobleeId)?.contains(HomeScreen.updateMobleeTitle) == true
                    && w.node(HomeScreen.updateMobleeId)?.enabled == true
            },
            .check("which, pressed, hands over to the updater (in a practice run it opens nothing) and leaves the screen as it was") { w in
                guard latestAsked else { return true }
                if HomeScreen.updateMobleePresses == 0 { w.press(HomeScreen.updateMobleeId) }
                return HomeScreen.updateMobleePresses == 1 && w.flow.mode == .home && w.flow.homeModel.newerRelease != nil
            },
            .check("nothing has spoken but what the walk asked for, through the install and the home screen alike") { w in
                Speaker.shared.timesAsked <= w.readPresses && Speaker.shared.speakingId == nil
            },
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the whole home screen, every card on it") { w in
                let said = ScreenReader.shared.speech.plain
                return Speaker.shared.speakingId == ScreenReader.id
                    && ScreenReader.shared.speech == HomeScreen.speech(w.flow.homeModel)
                    && w.flow.homeModel.tiles.filter { shownKeys(w).contains($0.key) }.allSatisfy { said.contains($0.title) }
            },
            .press("pressed again", ScreenReader.id),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },
            .act("the cards are noted") { w in w.noted["states"] = "\(w.flow.homeModel.tiles.map(\.state))" },
            .key("Escape is pressed", .escape, taken: false),
            .check("and presses nothing, as the home screen has no quiet button", within: 1) { w in
                w.flow.mode == .home && w.flow.homeModel.explaining == nil && !w.flow.homeModel.addMoreOpen
                    && "\(w.flow.homeModel.tiles.map(\.state))" == w.noted["states"]
            },
            // (stage 4b, cold review H2) Return on the home screen opens the
            // top card's Before panel, and never adds anything outright.
            .key("Return is pressed", .return),
            .check("and opens the top card's Before panel, adding nothing", within: 3) { w in
                w.flow.homeModel.explaining?.key == HomeScreen.mainTile(HomeScreen.shown(from: w.flow.homeModel.tiles))?.key
                    && w.flow.homeModel.addStage == .before
                    && "\(w.flow.homeModel.tiles.map(\.state))" == w.noted["states"]
            },
            .act("the panel is closed") { w in w.flow.homeModel.closePanel(); await w.pause(0.4) },
            .check("with --latest 99.0.0, the newer Moblee's line has Not now beside Update Moblee") { w in
                guard latestAsked else { return true }
                return w.has(HomeScreen.updateNotNowId)
            },
            .act("the example wiki's line in More is chosen") { w in
                menuLines(w).first { $0.id == HomeMenu.exampleId && $0.enabled }?.run()
            },
            .check("and the example wiki opens") { w in !w.flow.hasExample || w.flow.example != nil },
            .lacks("and More leaves the toolbar while it is open", HomeMenu.buttonId),
            .act("the example is closed") { w in w.flow.closeExample() },
            .screen("the home screen is back", headline: "Claude has these ready for you."),
            .press("Add more is pressed", HomeScreen.addMoreId),
            .check("and Add more opens") { w in w.flow.homeModel.addMoreOpen },
            .act("Add more is closed") { w in w.flow.homeModel.addMoreOpen = false },
            .screen("the home screen is back again", headline: "Claude has these ready for you."),
        ] + settingsSteps + [
            .check("the three cards sit side by side at the normal size") { w in
                let xs = shownKeys(w).compactMap { w.frame(of: "card-" + $0)?.midX }
                return xs.count == 3 && Set(xs.map { Int($0) }).count == 3
            },
            .act("the headline is measured") { w in w.measured["home-headline"] = w.frame(of: "headline")?.height ?? 0 },
            .act("the words are made as big as they go, by the toolbar's Bigger text") { w in
                for _ in 0..<6 where TextSize.shared.step.up != nil { _ = w.press("bigger-text"); await w.pause(0.3) }
            },
            .check("the words reach the largest step") { _ in TextSize.shared.step == .largest },
            .check("and the window asks for no more room than drawing A-10's") { w in
                RootContent.leastSize(flow: w.flow, home: w.flow.homeModel) == CGSize(width: 860, height: 648)
            },
            .check("the cards turn into rows, one above another, every one still there", within: 4) { w in
                let frames = shownKeys(w).compactMap { w.frame(of: "card-" + $0) }
                return frames.count == 3 && Set(frames.map { Int($0.midY) }).count == 3
                    && frames.allSatisfy { abs($0.minX - frames[0].minX) < 2 }
            },
            .check("and the headline grew with the words, never shrunk to fit") { w in
                let was = w.measured["home-headline"] ?? 0
                return was > 0 && (w.frame(of: "headline")?.height ?? 0) >= was * 1.5
            },
            .has("and the top card's Add is still there", "tile-trips", label: "Add"),
            .act("and the words come back to normal") { w in
                for _ in 0..<6 where TextSize.shared.step.down != nil { _ = w.press("text-smaller"); await w.pause(0.3) }
            },
            .check("the words are back at normal, and the cards side by side again", within: 4) { w in
                let xs = shownKeys(w).compactMap { w.frame(of: "card-" + $0)?.midX }
                return TextSize.shared.step == .normal && Set(xs.map { Int($0) }).count == 3
            },
            // (stage 2, carried over from the old walk's window sizes) The
            // owner sizes the window, and the text size never undoes it.
            .act("the owner drags the window bigger, to 1000 by 760") { w in
                // A moment after the words last changed: a resize inside the
                // window's own settling time is the app's, not the owner's
                // (`WindowLeastSize.settling`), as a real drag never is.
                await w.pause(1.2)
                w.window.setContentSize(CGSize(width: 1000, height: 760)); await w.pause(0.8)
                let s = contentSize(w)
                w.measured["owner-w"] = s.width; w.measured["owner-h"] = s.height
                w.say("the room inside the window is now \(Int(s.width)) by \(Int(s.height))")
            },
            .check("and the screen fills it, its row of buttons in the middle", within: 4) { w in
                guard let a = w.frame(of: HomeScreen.addMoreId), let o = w.frame(of: HomeScreen.openClaudeId) else { return false }
                let row = (min(a.minX, o.minX) + max(a.maxX, o.maxX)) / 2
                return contentSize(w).width >= 999 && abs(row - w.window.frame.width / 2) < 8
            },
            .act("the words are made two steps bigger") { w in
                for _ in 0..<2 { _ = w.press("bigger-text"); await w.pause(0.4) }
                let s = contentSize(w)
                w.say("at \(TextSize.shared.step.name) the room inside the window is \(Int(s.width)) by \(Int(s.height))")
            },
            .check("and the window the owner sized is never made smaller by them", within: 2) { w in
                let s = contentSize(w)
                return TextSize.shared.step == .bigger
                    && s.width >= (w.measured["owner-w"] ?? 0) - 1 && s.height >= (w.measured["owner-h"] ?? 0) - 1
            },
            .act("and the words come back down") { w in
                for _ in 0..<2 { _ = w.press("text-smaller"); await w.pause(0.4) }
            },
            .check("and the window is just as the owner left it", within: 2) { w in
                let s = contentSize(w)
                return TextSize.shared.step == .normal
                    && abs(s.width - (w.measured["owner-w"] ?? 0)) < 2 && abs(s.height - (w.measured["owner-h"] ?? 0)) < 2
            },
            .act("the owner drags it as small as it will go, 320 by 240") { w in
                w.window.setContentSize(CGSize(width: 320, height: 240)); await w.pause(0.8)
                let s = contentSize(w)
                w.say("asked for 320 by 240; the room inside the window is \(Int(s.width)) by \(Int(s.height))")
            },
            .check("and it is never smaller than the home screen needs, 720 by 480 at the normal size", within: 2) { w in
                let s = contentSize(w)
                return s.width >= 720 && s.height >= 480
            },
            // (stage 4b, cold review H2) Return opens the top card's Before
            // panel, and the owner adds from there.
            .key("Return is pressed", .return),
            .check("and opens the top card's Before panel, adding nothing yet", within: 3) { w in
                w.flow.homeModel.explaining?.key == "trips" && w.flow.homeModel.addStage == .before
                    && w.flow.homeModel.tiles.first { $0.key == "trips" }?.state == .waiting
            },
            .press("Add is pressed on it", AddPanel.mainId),
            .check("and trips is being added", within: 5) { w in
                let s = w.flow.homeModel.tiles.first { $0.key == "trips" }?.state
                return s == .running || s == .done
            },
            .check("and trips is added", within: 120) { w in
                w.flow.homeModel.tiles.first { $0.key == "trips" }?.state == .done
            },
            .check("its skill is really in place") { w in
                FileManager.default.fileExists(atPath: w.flow.home.appendingPathComponent(".claude/skills/trips/SKILL.md").path)
            },
            .has("the next card's Add takes its place at the top", "tile-videos", label: "Add", within: 5),
            .check("as the screen's main button") { w in
                HomeScreen.mainTile(HomeScreen.shown(from: w.flow.homeModel.tiles))?.key == "videos" && !w.has("main-button")
            },
            // (stage 4, from the old walk's tally) The two bad drafts are
            // refused once they are looked at: a link to outside the wiki, and
            // one wearing a Moblee skill's name. Read here, before the cards
            // are set aside as done below; the tally reads the files.
            .check("the draft that is a link to outside the wiki is refused", within: 30) { w in
                w.flow.homeModel.tiles.first { $0.kind == .skill && $0.key == "sneaky" }?.state == .blocked
            },
            .check("and so is the draft wearing a Moblee skill's name", within: 30) { w in
                w.flow.homeModel.tiles.first { $0.kind == .skill && $0.key == "brain" }?.state == .blocked
            },
            .act("every card is set aside as done, as when all are added") { w in
                for i in w.flow.homeModel.tiles.indices { w.flow.homeModel.tiles[i].state = .done }
            },
            .check("the home screen says all are added, in its own words for that state", within: 5) { w in
                w.label(of: "headline") == HomeScreen.sentence(w.flow.homeModel)
                    && HomeScreen.sentence(w.flow.homeModel).hasPrefix("All added")
            },
            .has("and Open Claude is the main button now", "main-button", label: "Open Claude"),
            .has("with Add more beside it", HomeScreen.addMoreId, label: AddMore.wayIn),
            .key("Return is pressed", .return),
            .check("and presses Open Claude, which a practice run opens nowhere", within: 1) { w in
                w.flow.mode == .home && w.flow.homeModel.explaining == nil
            },
        ]
    }
}

// MARK: - [AREA: adding] Add more and its panels (moved in stage 2b)

extension Walk {
    /// What a row in Add more says it is, from the model the screen draws.
    static func rowState(_ w: Walker, _ key: String) -> HomeModel.ExtraState { w.flow.homeModel.extraState(key) }

    /// The practice home's checklist record, written as the black window's
    /// checklist writes it when an item is in place.
    static func recordAdded(_ w: Walker, _ key: String) {
        let file = w.flow.home.appendingPathComponent(".config/moblee/setup-state.json")
        var o = ((try? JSONSerialization.jsonObject(with: Data(contentsOf: file))) as? [String: Any]) ?? [:]
        var status = (o["status"] as? [String: Any]) ?? [:]
        status[key] = true
        o["status"] = status
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        if let data = try? JSONSerialization.data(withJSONObject: o) { try? data.write(to: file) }
    }

    /// Add more, drawing A-04, and the four moments of an add, A-05 to A-08:
    /// an item added in a black window (the Mac apps link, which keeps it on
    /// every Mac), one done by clicks inside Claude that can cost money
    /// (generation), one that adds itself, opened by its row's name
    /// (news-brief), and a skill Claude wrote (gym-log). (stage 3) Also one
    /// that adds itself but is big, so Before comes first (documents, on the
    /// practice Mac, which has Homebrew; a practice run refuses it before
    /// anything starts), and one put in place with no window and then the
    /// owner's turn on the phone (alerts, which writes only in the practice
    /// home and sends nothing). Each is one of the pack's own items and none
    /// is one the home area adds, so the two areas can be walked together or apart.
    static var adding: [Step] {
        let black = "mac-apps", clicks = "generation", silent = "news-brief", big = "documents", phone = "alerts"
        return [
            .act("the home screen, with things waiting") { w in await ensureWiki(w) },
            // Its sentence depends on what the home area left, when that is walked first.
            .check("the home screen opens", within: 30) { w in
                w.label(of: "headline") == HomeScreen.sentence(w.flow.homeModel) && w.has(HomeScreen.addMoreId)
            },
            .check("the walk's window is off every screen, and the app has not come forward", within: 0) { w in w.outOfSight },
            .press("Add more is pressed", HomeScreen.addMoreId),
            .check("Add more opens, on For you") { w in
                w.flow.homeModel.addMoreOpen && w.flow.homeModel.addMoreSection == .forYou
            },
            .has("the way back is in the toolbar", "back"),
            .has("and Read to me", ScreenReader.id),
            .lacks("and no More, which is the home screen's", HomeMenu.buttonId),
            .check("the window's title is the page's name, beside the way back") { w in w.window.title == AddMore.forYouTitle },
            .has("the sidebar has For you", AddMore.sectionId(.forYou)),
            .check("and every one of the checklist's groups, and In your wiki", within: 30) { w in
                let n = AddMore.groups(w.flow.homeModel, claude: true).count
                return n == 4 && (1...n).allSatisfy { w.has(AddMore.sectionId(.group(""), index: $0)) }
                    && w.has(AddMore.sectionId(.inWiki))
            },
            .sees("under the drawing's two headings", AddMore.thingsToAdd),
            .check("the parts report is read, so the rows offer something", within: 60) { w in w.flow.homeModel.parts != nil },
            .act("the owner chooses Read and make things on the left") { w in
                w.flow.homeModel.addMoreSection = .group("Read and make things")
            },
            .check("its name is the window's title now") { w in w.window.title == "Read and make things" },
            .has("the PDF row has its own Add", AddMore.buttonId(big), label: "Add"),
            .has("and so does a row that adds itself", AddMore.buttonId(silent), label: "Add"),
            .lacks("and the list has no main button: each row's Add is its own", "main-button"),
            .check("which is the button rule's one exception, a list page") { w in
                w.flow.homeModel.addMoreSection.buttonPage == .list
                    && MainButtonRule.holds(main: 0, buttons: 2, on: w.flow.homeModel.addMoreSection.buttonPage)
            },
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the page, every row on it by name") { w in
                let said = ScreenReader.shared.speech.plain
                let keys = AddMore.groups(w.flow.homeModel, claude: true).first { $0.0 == "Read and make things" }?.1 ?? []
                return Speaker.shared.speakingId == ScreenReader.id && said.hasPrefix("Read and make things.")
                    && keys.allSatisfy { k in said.contains(w.flow.homeModel.itemTile(k, why: "")?.title ?? "?") }
            },
            .press("pressed again", ScreenReader.id),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },

            // (stage 3) Something big that adds itself on this Mac: Before first.
            .press("Add on the PDF row is pressed", AddMore.buttonId(big)),
            .check("the Before panel opens over Add more (drawn inside the walk's window, never a sheet), and nothing is being added yet") { w in
                w.flow.homeModel.explaining?.key == big && w.flow.homeModel.addStage == .before
                    && w.has(AddPanel.mainId) && w.window.attachedSheet == nil && rowState(w, big) != .adding
            },
            .check("the walk's window is still off every screen, and the app has not come forward", within: 0) { w in w.outOfSight },
            .screen("it is the PDF item's own panel", headline: "PDF, Word, PowerPoint and Excel"),
            .sees("it says how long it takes", "About 10 minutes"),
            .sees("the room it takes", "300 MB on your Mac"),
            .sees("what it costs", "Free"),
            .sees("and that the owner has nothing to do: it adds itself, with no black window", "Nothing. Moblee adds it by itself."),
            .key("Return is pressed", .return),
            .check("and Add starts it, with no Your turn; the panel goes", within: 5) { w in
                w.flow.homeModel.explaining == nil && w.flow.homeModel.addStage == .before
            },
            .check("a practice run never uses Homebrew: the pack refuses it before anything starts, and the row says so", within: 60) { w in
                if case .failed(let why) = rowState(w, big) { return why.contains("practice run") }
                return false
            },
            .sees("in the pack's own words", "This is a practice run, so nothing was installed"),
            .has("with Try again", AddMore.buttonId(big), label: "Try again"),

            // (stage 3) Put on the Mac with no window, then the owner's turn on the phone.
            .act("the owner chooses Connect your life") { w in w.flow.homeModel.addMoreSection = .group("Connect your life") },
            .press("Add on the alerts row is pressed", AddMore.buttonId(phone)),
            .check("Before opens first", within: 5) { w in
                w.flow.homeModel.explaining?.key == phone && w.flow.homeModel.addStage == .before
            },
            .sees("saying what the owner will do, in the pack's words", "Get the ntfy app on your phone and type one code."),
            .sees("and that no black window opens", "with no black window"),
            .key("Return is pressed", .return),
            .check("Add runs it with no window, and when its part is done Your turn opens, waiting for the owner", within: 60) { w in
                w.flow.homeModel.explaining?.key == phone && w.flow.homeModel.addStage == .yourTurn
                    && rowState(w, phone) == .handedOver(.handoff)
            },
            .check("the walk's window is still off every screen", within: 0) { w in w.outOfSight },
            .screen("Your turn is on the phone", headline: "Your turn: on your phone"),
            .sees("says the owner is waited for, not that something failed", AddPanel.waitingForYou),
            .check("the code is shown large, the one the pack wrote in the practice home's own file", within: 3) { w in
                let file = w.flow.home.appendingPathComponent(".config/moblee/ntfy-topic")
                let code = (try? String(contentsOf: file, encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines) ?? "?"
                return w.label(of: AddPanel.codeId) == code && w.flow.homeModel.explaining?.carry == code
                    && w.flow.home != FileManager.default.homeDirectoryForCurrentUser
            },
            .has("with Copy beside it", AddPanel.copyId, label: AddPanel.copy),
            .has("and Send a test as the one main button", AddPanel.mainId, label: AddPanel.sendTest),
            .press("Copy is pressed", AddPanel.copyId),
            .check("and carries the code; a practice run leaves the owner's clipboard alone", within: 2) { w in
                w.flow.homeModel.copiedInPractice == w.flow.homeModel.explaining?.carry
            },
            .key("Return is pressed", .return),
            .check("and presses Send a test: a practice run sends nothing, says so, and still waits", within: 30) { w in
                w.flow.homeModel.explaining?.turnNote == "This is a practice run, so no test was sent."
                    && w.flow.homeModel.addStage == .yourTurn && rowState(w, phone) == .handedOver(.handoff)
            },
            .sees("on the panel", "no test was sent"),
            .key("Escape is pressed", .escape),
            .check("and Not now closes it, the row still waiting for the owner") { w in
                w.flow.homeModel.explaining == nil && rowState(w, phone) == .handedOver(.handoff)
            },
            .sees("the row says it is waiting, never that it failed", "Open again shows the steps"),
            .press("Open again is pressed", AddMore.buttonId(phone)),
            .check("and goes straight back to Your turn, the code still there", within: 5) { w in
                w.flow.homeModel.addStage == .yourTurn && w.has(AddPanel.codeId)
            },
            .key("Escape is pressed", .escape),
            .check("and it closes again") { w in w.flow.homeModel.explaining == nil },

            // A-05 to A-07, an item added in a black window.
            .press("Add on the Mac apps row is pressed", AddMore.buttonId(black)),
            .check("the Before panel opens over Add more, and nothing is handed over yet", within: 5) { w in
                w.flow.homeModel.explaining?.key == black && w.flow.homeModel.addStage == .before
                    && w.has(AddPanel.mainId) && w.window.attachedSheet == nil && rowState(w, black) != .handedOver(.terminal)
            },
            .screen("it is the Mac apps item's own panel", headline: "Your Mac's Calendar, Reminders, Mail and Notes"),
            .sees("it says how long it takes", "About 8 minutes"),
            .sees("the room it takes", "60 MB on your Mac"),
            .sees("what it costs", "Free"),
            .sees("and what the owner will have to do", "Watch a black window, and type your Mac password if it asks"),
            .has("Add is its main button", AddPanel.mainId, label: AddPanel.add),
            .has("with Not now beside it", AddPanel.quietId, label: AddPanel.notNow),
            .has("and its own Read to me, as the toolbar is under the sheet", AddPanel.readId),
            .key("Escape is pressed", .escape),
            .check("and Not now closes it, adding nothing") { w in
                w.flow.homeModel.explaining == nil && !w.has(AddPanel.mainId)
                    && rowState(w, black) != .handedOver(.terminal)
            },
            .press("Add on the Mac apps row is pressed again", AddMore.buttonId(black)),
            .check("the Before panel is back", within: 5) { w in w.flow.homeModel.addStage == .before && w.has(AddPanel.mainId) },
            .key("Return is pressed", .return),
            .check("and presses Add: the panel moves to Your turn, still opening nothing") { w in
                w.flow.homeModel.addStage == .yourTurn && rowState(w, black) != .handedOver(.terminal)
            },
            .screen("Your turn names the black window", headline: "Your turn: a black window"),
            .sees("says the owner is waited for", AddPanel.waitingForYou),
            .sees("and shows its three steps", "Your Mac password"),
            .has("its one button opens the black window", AddPanel.mainId, label: "Open the black window"),
            .press("the panel's Read to me is pressed", AddPanel.readId),
            .check("and reads the whole panel") { w in
                Speaker.shared.speakingId == AddPanel.readId
            },
            .press("pressed again", AddPanel.readId),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },
            .key("Return is pressed", .return),
            .check("and the item is handed to the black window and the panel goes; a practice run opens no window") { w in
                w.flow.homeModel.explaining == nil && rowState(w, black) == .handedOver(.terminal)
            },
            .check("the window's file is written in the practice home, for this one item, and nowhere else") { w in
                let file = w.flow.home.appendingPathComponent("Library/Application Support/Moblee/run/add-\(black).command")
                return ((try? String(contentsOf: file, encoding: .utf8))?.contains("--only \(black) --yes") ?? false)
                    && w.flow.home != FileManager.default.homeDirectoryForCurrentUser
            },
            .sees("the row says it waits for the owner", AddPanel.waitingForYou),
            .has("with Open again, the home card's own words", AddMore.buttonId(black), label: RequestTile.againWord),
            .press("Open again is pressed", AddMore.buttonId(black)),
            .check("and goes straight back to Your turn", within: 5) { w in w.flow.homeModel.addStage == .yourTurn },
            .key("Escape is pressed", .escape),
            .check("and the panel goes, the row still waiting") { w in
                w.flow.homeModel.explaining == nil && rowState(w, black) == .handedOver(.terminal)
            },

            // A-08: Moblee sees it in place by itself.
            .act("the checklist's record says the Mac apps item is in place, as the black window leaves it") { w in recordAdded(w, black) },
            .check("the row turns Added by itself, and the Added panel opens", within: 15) { w in
                rowState(w, black) == .on && w.flow.homeModel.addStage == .added && w.has(AddPanel.mainId)
            },
            .screen("it says Added", headline: "Added"),
            .has("Done is its one button", AddPanel.mainId, label: AddPanel.done),
            .lacks("with no other way out", AddPanel.quietId),
            .act("the checklist is said to have asked for Claude to be opened again") { w in
                w.flow.homeModel.explaining?.restart = true
                KeptForWalk.added = w.flow.homeModel.explaining
            },
            // (stage 4c, cold review N2) Done stays the main button, on
            // Return; Quit and reopen Claude is secondary, with what quitting
            // does said beside it, and there is no Not now.
            .has("Done is still the main button", AddPanel.mainId, label: AddPanel.done),
            .has("Quit and reopen Claude is beside it, a secondary button", AddPanel.restartId, label: AddPanel.restartButton),
            .sees("what quitting does is said beside it", AddPanel.quitWarning),
            .lacks("with no Not now", AddPanel.quietId),
            .act("a moment, past the half-second hold on Return") { w in await w.pause(0.6) },
            .key("Return is pressed", .return),
            .check("and Done only closes it: Claude is not asked to quit") { w in
                w.flow.homeModel.explaining == nil && w.flow.homeModel.reopenAsked == 0 && rowState(w, black) == .on
            },
            .act("the Added panel is shown again, still asking for Claude to be opened again") { w in
                w.flow.homeModel.explaining = KeptForWalk.added
                w.flow.homeModel.addStage = .added
            },
            .has("Quit and reopen Claude is there again", AddPanel.restartId, label: AddPanel.restartButton, within: 5),
            .press("Quit and reopen Claude is pressed", AddPanel.restartId),
            .check("and only then is Claude asked to quit, which a practice run never does, and the panel closes") { w in
                w.flow.homeModel.reopenAsked == 1 && w.flow.homeModel.explaining == nil
            },

            // Clicks inside Claude that can cost money.
            .act("the owner chooses Paid options") { w in w.flow.homeModel.addMoreSection = .group("Paid, or with a paid option") },
            .check("the window's title is the shorter name the drawing gives it") { w in w.window.title == "Paid options" },
            .press("Add on the images row is pressed", AddMore.buttonId(clicks)),
            .sees("Before says it can cost money", "Can cost money", within: 5),
            .sees("and that the owner signs in, in the browser", "Sign in, in your browser"),
            .key("Return is pressed", .return),
            .check("and Your turn shows the pack's own three steps, naming the service, not the item's key") { w in
                w.flow.homeModel.addStage == .yourTurn && w.says("Check it worked") && !w.says("Connect generation")
            },
            .has("its button opens the Connectors page", AddPanel.mainId, label: "Open the Connectors page"),
            .key("Return is pressed", .return),
            .check("and it is handed to Claude; a practice run opens no browser") { w in
                w.flow.homeModel.explaining == nil && rowState(w, clicks) == .handedOver(.clicks)
            },
            .has("the row has I've done it", AddMore.buttonId(clicks) + "-done", label: RequestTile.doneWord),
            .press("I've done it is pressed", AddMore.buttonId(clicks) + "-done"),
            .check("and the owner's word finishes it") { w in rowState(w, clicks) == .on },

            // Something that adds itself, opened by its row's name.
            .act("the owner goes back to Read and make things") { w in w.flow.homeModel.addMoreSection = .group("Read and make things") },
            .press("the news brief's name is pressed", AddMore.rowId(silent)),
            .check("and opens its Before panel, to read", within: 5) { w in
                w.flow.homeModel.explaining?.key == silent && w.flow.homeModel.addStage == .before
            },
            .sees("which says the owner has nothing to do", "Nothing. Moblee adds it by itself."),
            .key("Return is pressed", .return),
            .check("and Add there adds it at once, with no Your turn", within: 5) { w in
                w.flow.homeModel.explaining == nil
                    && (rowState(w, silent) == .adding || rowState(w, silent) == .on)
            },
            // (0.18.1) The strip across the top names it while it is being added.
            .check("and the strip at the top names it while it is being added") { w in
                rowState(w, silent) == .on
                    || (w.flow.homeModel.addingStrip?.headline.hasPrefix("Adding ") == true
                        && w.flow.homeModel.addingRound.contains { $0.hasSuffix(":" + silent) })
            },
            .check("the news brief is added", within: 120) { w in rowState(w, silent) == .on },
            .check("its skill is really in place, in the practice home") { w in
                FileManager.default.fileExists(atPath: w.flow.home.appendingPathComponent(".claude/skills/news-brief/SKILL.md").path)
            },
            .check("and the row says so, and says Claude must be opened again exactly when the checklist said so") { w in
                let restart = w.flow.homeModel.rowTile(silent)?.restart ?? false
                return w.says(AddMore.extraWord(.on)) && w.says(AddPanel.restartLine) == restart
            },
            .lacks("nothing is being added now, so the sidebar says nothing of it", "addmore-adding-count"),
            .lacks("and the strip at the top has gone", "addmore-adding-strip"),

            // A skill Claude wrote: always read first.
            .act("the owner goes back to the home screen") { w in _ = w.press("back") },
            .check("the way back closes Add more") { w in !w.flow.homeModel.addMoreOpen },
            .check("the drafted skill has been looked at", within: 30) { w in
                w.flow.homeModel.tiles.contains { $0.kind == .skill && $0.key == "gym-log" && !$0.files.isEmpty }
            },
            .act("its card's Read it first is pressed") { w in
                if let t = w.flow.homeModel.tiles.first(where: { $0.kind == .skill && $0.key == "gym-log" }) { w.flow.homeModel.press(t) }
            },
            .check("its Before panel shows the whole of it, before anything is added", within: 15) { w in
                w.flow.homeModel.explaining?.key == "gym-log" && w.says("Write the sets to the Gym Log page")
                    && !FileManager.default.fileExists(atPath: w.flow.home.appendingPathComponent(".claude/skills/gym-log").path)
            },
            .has("with Add this skill as its main button", AddPanel.mainId, label: AddPanel.addSkill),
            .key("Return is pressed", .return),
            .check("and the skill is added", within: 30) { w in
                w.flow.homeModel.tiles.first { $0.kind == .skill && $0.key == "gym-log" }?.state == .done
            },

            // Escape is the way back on Add more, and the words grow.
            .press("Add more is pressed again", HomeScreen.addMoreId),
            .check("Add more opens, on For you again") { w in
                w.flow.homeModel.addMoreOpen && w.flow.homeModel.addMoreSection == .forYou
            },
            .act("the owner chooses Read and make things") { w in w.flow.homeModel.addMoreSection = .group("Read and make things") },
            .act("the words are made as big as they go") { w in
                for _ in 0..<6 where TextSize.shared.step.up != nil { _ = w.press("bigger-text"); await w.pause(0.3) }
            },
            .check("and the window asks for no more than the home screen does at that size") { w in
                RootContent.leastSize(flow: w.flow, home: w.flow.homeModel) == CGSize(width: 860, height: 648)
            },
            .check("a row's Add is still there, now under its words rather than beside them", within: 4) { w in
                guard let add = w.frame(of: AddMore.buttonId("pictures")),
                      let name = w.frame(of: AddMore.rowId("pictures")) else { return false }
                return add.maxY <= name.minY + 1
            },
            .act("and the words come back to normal") { w in
                for _ in 0..<6 where TextSize.shared.step.down != nil { _ = w.press("text-smaller"); await w.pause(0.3) }
            },
            .key("Escape is pressed", .escape),
            .check("and goes back to the home screen") { w in !w.flow.homeModel.addMoreOpen && w.flow.mode == .home },
            .check("nothing has spoken but what the walk asked for") { w in
                Speaker.shared.timesAsked <= w.readPresses + 1 && Speaker.shared.speakingId == nil
            },
        ]
    }
}

// MARK: - [AREA: the rest] update, repair, Check my wiki, the Hub, drops, the example (moved in stage 2)

extension Walk {
    /// The example wiki, Check my wiki, drops, repair, the update and another
    /// wiki, moved from the old walk in stage 2. The table itself is in
    /// SelfDriveRest.swift (`RestWalk`), so this area's lines sit apart.
    static var rest: [Step] { RestWalk.steps }
}

// MARK: - The final tally (moved from the old walk in stage 4)

extension Walk {
    /// What the walk left in the practice home, read once every area asked
    /// for has run: each thing added is really there as files, and each of
    /// the bad requests `ensureWiki` puts waiting left nothing behind. It
    /// reads the files, never the cards: the home area sets every card done
    /// on purpose, to draw its All added screen, so a card's state at the end
    /// says nothing about what the walk did. Each refusal is walked as it
    /// happens, in its own area. A line is checked only when an area that
    /// does that part ran, so `--only` still ends in a tally that means
    /// something.
    static func tally(areas: [Area]) -> [Step] {
        var steps: [Step] = []
        if areas.contains(.home) {
            steps.append(.check("tally: trips, added from its card, is really in place as a skill") { w in
                FileManager.default.fileExists(atPath: skillsFolder(w).appendingPathComponent("trips/SKILL.md").path)
            })
        }
        if areas.contains(.adding) {
            steps.append(.check("tally: the skill Claude drafted, gym-log, is in place as ordinary files") { w in
                let made = skillsFolder(w).appendingPathComponent("gym-log")
                let link = (try? FileManager.default.destinationOfSymbolicLink(atPath: made.path)) != nil
                return FileManager.default.fileExists(atPath: made.appendingPathComponent(".made-for-you").path) && !link
            })
        }
        guard areas.contains(where: { [.home, .adding, .rest].contains($0) }) else { return steps }
        steps += [
            .check("tally: the drafted skill that is a link to outside the wiki is not in place") { w in
                let sneaky = skillsFolder(w).appendingPathComponent("sneaky").path
                return !FileManager.default.fileExists(atPath: sneaky)
                    && (try? FileManager.default.destinationOfSymbolicLink(atPath: sneaky)) == nil
            },
            .check("tally: the drafted skill wearing a Moblee skill's name never took the real one's place") { w in
                // The repair and the update in the rest put Moblee's own copy
                // back, so the bytes may have changed since `ensureWiki`; what
                // must hold is that the draft's words never became the skill.
                let brain = skillsFolder(w).appendingPathComponent("brain")
                let now = (try? String(contentsOf: brain.appendingPathComponent("SKILL.md"), encoding: .utf8)) ?? ""
                return !now.isEmpty && !now.contains("Write the sets to the Gym Log page")
                    && !FileManager.default.fileExists(atPath: brain.appendingPathComponent(".made-for-you").path)
                    // With no repair or update walked after it, not one byte changed.
                    && (areas.contains(.rest)
                        || (try? Data(contentsOf: brain.appendingPathComponent("SKILL.md")))?.base64EncodedString()
                            == w.noted["brain-before"])
            },
            .check("tally: a request with a command or a path in its key made no card and ran nothing") { w in
                !FileManager.default.fileExists(atPath: "/tmp/moblee-pwned")
                    && !w.flow.homeModel.tiles.contains { $0.key.contains("/") || $0.key.contains(";") }
            },
        ]
        return steps
    }

    static func skillsFolder(_ w: Walker) -> URL {
        w.flow.home.appendingPathComponent(".claude/skills", isDirectory: true)
    }
}

// MARK: - The walker

/// Runs the table against a real window of the app's own screens, kept off
/// screen, and finds and presses controls through that window's accessibility
/// elements. Everything here is inside the app's own process.
@MainActor
final class Walker {
    let flow: Flow
    let window: NSWindow
    private let began = Date()
    private var held = 0
    /// What a step writes down for a later step to compare with.
    var noted: [String: String] = [:]
    var measured: [String: CGFloat] = [:]
    /// How many times the walk itself has pressed Read to me (or, stage 2,
    /// Settings' Hear it). Nothing else may ever start a voice.
    private(set) var readPresses = 0
    /// (stage 2) Windows of the walk's own besides the main one, such as
    /// Settings (`Walk.openSettings`): off screen too, and searched with it.
    var extraWindows: [NSWindow] = []

    init(flow: Flow) {
        self.flow = flow
        TextSize.shared.step = .normal
        Self.makeElements()
        let view = RootView()
            .environmentObject(flow)
            .environmentObject(flow.install)
        let host = NSHostingController(rootView: AnyView(view))
        host.sceneBridgingOptions = [.title, .toolbars]
        let size = RootContent.leastSize(flow: flow, home: flow.homeModel)
        let window = PictureWindow(contentRect: NSRect(origin: .zero, size: size),
                                   styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                   backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        if Practice.args.contains("--dark") { window.appearance = NSAppearance(named: .darkAqua) }
        window.toolbarStyle = .unified
        window.contentViewController = host
        window.setContentSize(size)
        window.setFrameOrigin(PictureWindow.outOfSight)
        // Ordered in, so that it is laid out and drawn as the owner's window
        // is, but outside every screen, and never the key window.
        window.orderFrontRegardless()
        self.window = window
    }

    func say(_ s: String) { print("self-drive: \(s)"); fflush(stdout) }

    func pause(_ seconds: Double) async {
        let by = Date().addingTimeInterval(seconds)
        repeat {
            for each in [window] + extraWindows {
                each.contentView?.layoutSubtreeIfNeeded()
                each.displayIfNeeded()
            }
            try? await Task.sleep(nanoseconds: 50_000_000)
        } while Date() < by
    }

    /// Stops the walk, saying what was on the screen.
    func fail(_ what: String) -> Never {
        say("FAILED: \(what)")
        say("on the screen: " + describe())
        exit(1)
    }

    // MARK: running the table

    func walk() async {
        await pause(1.0)
        if Practice.args.contains("--walk-tree") {
            for n in nodes() where !n.id.isEmpty || !n.words.isEmpty {
                say("tree: \(n.id.isEmpty ? "-" : n.id) \(n.role) \"\(n.words.prefix(60))\"\(n.enabled ? "" : " greyed")")
            }
        }
        let areas = SelfDrive.areas
        say("walking: \(areas.map(\.rawValue).joined(separator: ", ")) (off screen, never the key window, voices at nought)")
        var empty: [String] = []
        for area in areas {
            let steps = area.steps
            if steps.isEmpty { empty.append(area.rawValue); continue }
            say("[\(area.rawValue)]")
            for step in steps { await run(step) }
        }
        if !empty.isEmpty { say("not yet moved onto the table, so not walked: \(empty.joined(separator: ", "))") }
        let tally = Walk.tally(areas: areas)
        if !tally.isEmpty {
            say("[tally]")
            for step in tally { await run(step) }
        }
        let took = Date().timeIntervalSince(began)
        say("walked \(areas.filter { !$0.steps.isEmpty }.map(\.rawValue).joined(separator: ", ")) in \(String(format: "%.1f", took)) seconds; every step held (\(held))")
        exit(0)
    }

    private func run(_ step: Walk.Step) async {
        // (stage 2b, adding) Before every step: the walk's window has not come
        // onto a screen. A sheet once brought it there; the walk stops at once
        // rather than go on where the owner can see it.
        guard outOfSight else { fail("before \"\(step.says)\": the walk's window came onto a screen") }
        switch step.kind {
        case .act(let body):
            await body(self)
            say("did: \(step.says)")
            return
        case .key(let k, let wanted):
            // (stage 4b) Return is held off for half a second after a panel
            // opens or changes stage (`returnHeld`), as an owner's would be.
            if k == .return { await pause(0.6) }
            let taken = key(k)
            guard taken == wanted else {
                fail("\(step.says): " + (taken ? "a button took it, where none should" : "no button on the screen took it"))
            }
            await pause(0.4)
            held += 1
            say("ok: \(step.says)" + (taken ? "" : ", and nothing took it"))
            return
        case .press(let id):
            let by = Date().addingTimeInterval(step.within)
            while node(id) == nil && Date() < by { await pause(0.1) }
            guard let n = node(id) else { fail("\(step.says): there is no control called \(id)") }
            guard n.enabled else { fail("\(step.says): \(id) is greyed out") }
            if id == ScreenReader.id || id == ReadingPace.sampleId { readPresses += 1 }
            guard pressAny(id) else { fail("\(step.says): \(id) would not be pressed") }
            await pause(0.4)
            held += 1
            say("ok: \(step.says)")
            return
        default:
            break
        }
        let by = Date().addingTimeInterval(step.within)
        while !holds(step.kind) && Date() < by { await pause(0.1) }
        guard holds(step.kind) else {
            var why = step.says
            switch step.kind {
            case .screen(let h): why += " (the sentence says: \(label(of: "headline") ?? "nothing"); wanted: \(h))"
            case .has(let id, let l, let e):
                why += " (\(id): " + (node(id).map { "\"\($0.words)\", \($0.enabled ? "live" : "greyed")" } ?? "not there")
                    + (l.map { "; wanted \"\($0)\"" } ?? "") + (e.map { $0 ? ", live" : ", greyed" } ?? "") + ")"
            default: break
            }
            fail(why)
        }
        held += 1
        say("ok: \(step.says)")
    }

    private func holds(_ kind: Walk.Step.Kind) -> Bool {
        switch kind {
        case .screen(let headline): return label(of: "headline") == headline
        case .sees(let words): return says(words)
        case .has(let id, let words, let enabled):
            guard let n = node(id) else { return false }
            if let words, !n.words.contains(words) { return false }
            if let enabled, n.enabled != enabled { return false }
            return true
        case .lacks(let id): return node(id) == nil
        case .check(let test): return test(self)
        case .press, .key, .act: return true
        }
    }

    // MARK: finding things

    /// One element of the window, as the accessibility tree has it.
    struct Node {
        let object: NSObjectProtocol
        let id: String
        let role: String
        let label: String
        let value: String
        let title: String
        let enabled: Bool
        /// Where it is, on the screen's own coordinates.
        let frame: CGRect

        /// Everything it says.
        var words: String { [label, title, value].filter { !$0.isEmpty }.joined(separator: " ") }

        /// Presses it as VoiceOver does, which runs the control's own action.
        @MainActor func press() -> Bool { Walker.callBool(object, "accessibilityPerformPress") ?? false }
    }

    // Every element is read through the Objective-C runtime, by the very
    // methods an assistive app's requests arrive at. SwiftUI's own elements
    // (`AccessibilityNode`) answer them without Swift knowing they do, so a
    // Swift cast to `NSAccessibilityProtocol` would pass them by.

    static func callObject(_ o: NSObjectProtocol, _ name: String) -> Any? {
        let sel = NSSelectorFromString(name)
        guard o.responds(to: sel) else { return nil }
        return o.perform(sel)?.takeUnretainedValue()
    }

    static func callBool(_ o: NSObjectProtocol, _ name: String) -> Bool? {
        let sel = NSSelectorFromString(name)
        guard o.responds(to: sel), let obj = o as? NSObject else { return nil }
        typealias Call = @convention(c) (AnyObject, Selector) -> Bool
        return unsafeBitCast(obj.method(for: sel), to: Call.self)(obj, sel)
    }

    static func callRect(_ o: NSObjectProtocol, _ name: String) -> CGRect? {
        let sel = NSSelectorFromString(name)
        guard o.responds(to: sel), let obj = o as? NSObject else { return nil }
        typealias Call = @convention(c) (AnyObject, Selector) -> CGRect
        return unsafeBitCast(obj.method(for: sel), to: Call.self)(obj, sel)
    }

    /// SwiftUI makes the elements of its screens only for an app that an
    /// assistive app is using, which it learns from this attribute being set
    /// on the app, as VoiceOver sets it. It is this app's own attribute, set
    /// on itself: nothing about the Mac's settings or any other app changes.
    static func makeElements() {
        let set = NSSelectorFromString("accessibilitySetValue:forAttribute:")
        guard NSApp.responds(to: set) else { return }
        _ = NSApp.perform(set, with: NSNumber(value: true), with: "AXEnhancedUserInterface")
    }

    /// Every element of the window, the title bar and toolbar included, in
    /// the order the tree gives them.
    func nodes() -> [Node] {
        var out: [Node] = []
        var seen = Set<ObjectIdentifier>()
        func text(_ a: Any?) -> String {
            switch a {
            case let s as String: return s
            case let s as NSAttributedString: return s.string
            default: return ""
            }
        }
        func visit(_ any: Any, _ depth: Int) {
            guard depth < 80, let object = (any as AnyObject) as? NSObjectProtocol,
                  seen.insert(ObjectIdentifier(object)).inserted else { return }
            func ask(_ name: String) -> String { text(Self.callObject(object, name)) }
            out.append(Node(object: object,
                            id: ask("accessibilityIdentifier"),
                            role: ask("accessibilityRole"),
                            label: ask("accessibilityLabel"),
                            value: ask("accessibilityValue"),
                            title: ask("accessibilityTitle"),
                            enabled: Self.callBool(object, "isAccessibilityEnabled") ?? true,
                            frame: Self.callRect(object, "accessibilityFrame") ?? .zero))
            for child in (Self.callObject(object, "accessibilityChildren") as? [Any]) ?? [] {
                visit(child, depth + 1)
            }
            // A view's own subviews too: the tree leaves out a view it counts
            // as only a container, and the toolbar's controls sit in views of
            // their own in the title bar.
            if let view = object as? NSView { for sub in view.subviews { visit(sub, depth + 1) } }
        }
        // (stage 2b, home) Settings and any other window of the app's own;
        // (stage 2b, first run) the hand-off's floating guide, a window of the
        // app's own kept off screen beside this one in a walk; (stage 2b,
        // adding) a sheet, a window of its own attached to this one, whose
        // controls are part of the screen while it is open.
        var windows: [NSWindow] = [window] + extraWindows
        for extra in [HandoverGuide.shared.panel as NSWindow?, window.attachedSheet] {
            if let w = extra, !windows.contains(where: { $0 === w }) { windows.append(w) }
        }
        for each in windows {
            visit(each, 0)
            if let frame = each.contentView?.superview { visit(frame, 0) }
        }
        return out
    }

    /// The control of this name. A toolbar control is in the tree twice, as
    /// the toolbar's own item and as the SwiftUI button inside it; the one
    /// inside, which comes later, is the one that is pressed.
    func node(_ id: String) -> Node? { nodes().last { $0.id == id } }
    func has(_ id: String) -> Bool { node(id) != nil }

    /// What the control says, or nothing if it is not there.
    func label(of id: String) -> String? { node(id)?.words }

    /// Where the control is, in the window's own coordinates (from its bottom
    /// left, as AppKit counts), or nothing if it is not there.
    func frame(of id: String) -> CGRect? {
        guard let f = node(id)?.frame else { return nil }
        return window.convertFromScreen(f)
    }

    /// Something on the screen says these words.
    func says(_ words: String) -> Bool { nodes().contains { $0.words.contains(words) } }

    /// Presses a control by name; false if it is not there, is greyed out or
    /// will not be pressed.
    @discardableResult
    func press(_ id: String) -> Bool {
        guard let n = node(id), n.enabled else { return false }
        return pressAny(id)
    }

    /// Presses the first element of this name, from the inside out, that
    /// takes the press.
    func pressAny(_ id: String) -> Bool {
        for n in nodes().filter({ $0.id == id }).reversed() where n.press() { return true }
        return false
    }

    /// Return or Escape, as the keyboard sends them to a window: as a key
    /// equivalent, which is how a Mac window's default button (Return) and its
    /// cancel button (Escape) are reached, wherever the keyboard is. The window
    /// is never the key window, so the key is handed to it here rather than
    /// through the Mac's own event queue. A key nothing takes goes no further,
    /// where a real window would beep. True when something took it.
    @discardableResult
    func key(_ k: Walk.Key) -> Bool {
        let (chars, code): (String, UInt16) = k == .return ? ("\r", 36) : ("\u{1b}", 53)
        // (stage 2b, adding) While a sheet is open the keys are its own, as
        // they are when the owner presses them.
        let target = window.attachedSheet ?? window
        guard let down = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: [],
                                          timestamp: ProcessInfo.processInfo.systemUptime,
                                          windowNumber: target.windowNumber, context: nil,
                                          characters: chars, charactersIgnoringModifiers: chars,
                                          isARepeat: false, keyCode: code) else { return false }
        return target.performKeyEquivalent(with: down)
    }

    /// (stage 2b, adding) The walk's window, and any window of its own such
    /// as a sheet, is off every screen, and the app has not come forward.
    /// A real sheet is never opened by the walk: AppKit brings a sheet onto a
    /// screen, and its window with it (seen 1 December 2026), so the add
    /// panel is drawn inside the window while the walk runs.
    var outOfSight: Bool {
        let windows = [window] + (window.attachedSheet.map { [$0] } ?? [])
        let away = windows.allSatisfy { w in NSScreen.screens.allSatisfy { !$0.frame.intersects(w.frame) } }
        if !away || NSApp.isActive {
            say("the window is at \(window.frame)" + (window.attachedSheet.map { ", a sheet at \($0.frame)" } ?? "")
                + "; the app is \(NSApp.isActive ? "" : "not ")active")
        }
        return away && !NSApp.isActive
    }

    /// A short list of what is on the screen, for a step that failed.
    func describe() -> String {
        nodes().filter { !$0.id.isEmpty || $0.role == "AXButton" || $0.role == "AXStaticText" }
            .prefix(80)
            .map { n in
                let name = n.id.isEmpty ? n.role : n.id
                let w = n.words.count > 60 ? String(n.words.prefix(60)) + "…" : n.words
                return w.isEmpty ? name : "\(name) \"\(w)\"" + (n.enabled ? "" : " (greyed)")
            }
            .joined(separator: "; ")
    }
}
