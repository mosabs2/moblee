import SwiftUI
import AppKit

/// Which assistant the wiki is for. The pack's scripts keep the choice as one
/// word in `~/.config/moblee/assistant`; a Mac with no such file was set up
/// before the question existed, and the scripts then take it to mean Claude.
enum Assistant: String, CaseIterable, Identifiable {
    case claude, chatgpt, both

    var id: String { rawValue }

    /// As the owner reads it.
    var name: String {
        switch self {
        case .claude: return "Claude"
        case .chatgpt: return "ChatGPT"
        case .both: return "Both"
        }
    }

    var symbol: String {
        switch self {
        case .claude: return "sparkles"
        case .chatgpt: return "ellipsis.bubble.fill"
        case .both: return "bubble.left.and.bubble.right.fill"
        }
    }

    var wantsClaude: Bool { self != .chatgpt }
    var wantsChatGPT: Bool { self != .claude }

    /// The one to name where a sentence sends the owner to talk to somebody.
    /// An owner with both is sent to Claude, as the sentences always have.
    var talksTo: String { self == .chatgpt ? "ChatGPT" : "Claude" }

    static func file(home: URL) -> URL { home.appendingPathComponent(".config/moblee/assistant") }

    /// The choice on record, or nil when there is none: no file, or a file
    /// whose first line is not a word the installer and the updater know.
    /// Read as they read it (the first line, spaces dropped, small letters
    /// only), so that the app never takes as settled a word they would not.
    static func stored(home: URL) -> Assistant? {
        guard let text = try? String(contentsOf: file(home: home), encoding: .utf8) else { return nil }
        let word = (text.split(separator: "\n", omittingEmptySubsequences: false).first.map(String.init) ?? "")
            .filter { !$0.isWhitespace }
        return Assistant(rawValue: word)
    }

    /// What the scripts will take the choice to be: the word on record; with
    /// none, what the wiki's own rules files show; and failing that, Claude.
    static func onRecord(home: URL) -> Assistant { stored(home: home) ?? inferred(home: home) ?? .claude }

    /// The choice file can be lost (a tidy-up, a new Mac filled from a backup
    /// of the wiki alone). The shape of the rules files does not say which
    /// assistant a wiki is for, with one exception the scripts also make: a
    /// real AGENTS.md beside a CLAUDE.md that is absent, or only a link, is how
    /// a wiki for ChatGPT alone is laid down, and nothing else is laid down so.
    static func inferred(home: URL) -> Assistant? {
        let record = home.appendingPathComponent(".config/moblee/vault-path")
        guard let text = try? String(contentsOf: record, encoding: .utf8) else { return nil }
        let path = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !path.isEmpty else { return nil }
        return inferred(vault: URL(fileURLWithPath: path, isDirectory: true))
    }

    static func inferred(vault: URL) -> Assistant? {
        // Asked of the name itself, never of what a link points at.
        func kind(_ name: String) -> FileAttributeType? {
            (try? FileManager.default.attributesOfItem(atPath: vault.appendingPathComponent(name).path))?[.type]
                as? FileAttributeType
        }
        let claude = kind("CLAUDE.md")
        guard kind("AGENTS.md") == .typeRegular, claude == nil || claude == .typeSymbolicLink else { return nil }
        return .chatgpt
    }

    /// An update asks the question first only when no choice is on record.
    static func mustAsk(home: URL) -> Bool { stored(home: home) == nil }

    /// What is added to the updater's command line: the option when the owner
    /// has just answered the question, and nothing at all otherwise, so that a
    /// choice already on record is never restated or changed by the app.
    static func updateOption(answered: Assistant?) -> [String] {
        guard let answered else { return [] }
        return ["--assistant", answered.rawValue]
    }
}

/// Opening ChatGPT at the wiki's folder.
enum ChatGPTApp {
    static let path = "/Applications/ChatGPT.app"
    static let bundleID = "com.openai.codex"

    static var location: URL? {
        if FileManager.default.fileExists(atPath: path) { return URL(fileURLWithPath: path, isDirectory: true) }
        return NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundleID)
    }

    /// An app called ChatGPT is not enough. The one Moblee needs carries
    /// ChatGPT's agent inside it (`Contents/Resources/codex`), which is what
    /// runs hooks and what the check-up's proof starts. An older ChatGPT app,
    /// for chatting only, sits at the same place under the same name and has
    /// neither the Hooks settings nor the agent.
    enum State: Equatable { case ready, older, missing }

    static func state(of app: URL?) -> State {
        guard let app, FileManager.default.fileExists(atPath: app.path) else { return .missing }
        let agent = app.appendingPathComponent("Contents/Resources/codex").path
        return FileManager.default.isExecutableFile(atPath: agent) ? .ready : .older
    }

    static var state: State { state(of: location) }

    static var installed: Bool { state == .ready }

    static let olderSentence = "Your ChatGPT app is an older one. Get the newest from chatgpt.com/download."

    /// `codex://new?path=<absolute path>`. The `codex` link scheme is
    /// registered by the ChatGPT app on the Mac this was built on; untested
    /// until the testdev run. Everything in the path but letters,
    /// digits, `-._~` and `/` is percent-encoded. Nil for a path that is not
    /// absolute, which the link does not take.
    static func link(toFolder folder: String) -> URL? {
        guard folder.hasPrefix("/") else { return nil }
        // ASCII letters and digits only: an accented letter is encoded too.
        let allowed = CharacterSet(charactersIn:
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~/")
        guard let encoded = folder.addingPercentEncoding(withAllowedCharacters: allowed) else { return nil }
        return URL(string: "codex://new?path=" + encoded)
    }

    /// Tries the link first. If nothing on the Mac takes it, or it fails to
    /// open, the ChatGPT app is simply opened, and the owner follows the steps
    /// on the screen, which are true either way. A practice run opens nothing.
    @MainActor
    static func open(folder: String?, practice: Bool) {
        guard !practice else { return }
        if let folder, let url = link(toFolder: folder),
           NSWorkspace.shared.urlForApplication(toOpen: url) != nil {
            NSWorkspace.shared.open(url, configuration: NSWorkspace.OpenConfiguration()) { _, error in
                if error != nil { DispatchQueue.main.async { MainActor.assumeIsolated { openApp() } } }
            }
        } else {
            openApp()
        }
    }

    @MainActor
    static func openApp() {
        guard let app = location else { return }
        NSWorkspace.shared.openApplication(at: app, configuration: NSWorkspace.OpenConfiguration())
    }
}

/// "Which assistant do you use?" Three choices, one click, then Next. Nothing
/// is chosen for the owner beforehand. Asked once in the install, after the
/// name; asked before an update on a Mac that has no choice on record; asked
/// again whenever the owner presses Change assistant; and asked when a wiki
/// already on this Mac is taken on.
///
/// If the chosen assistant's app is not on the Mac, the same screen shows it
/// with a Get button, as the check-up does, before going on.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign: the three choices are cards
/// that plainly are choices (a ring and a tick on the one chosen, and the
/// words "Chosen" under it), Next is the one main button, and the four small
/// speakers have gone to the toolbar's Read to me.
struct AssistantScreen: View {
    /// (next release) `adopt`: taking on a wiki already on this Mac. Always
    /// asked there, since a choice on record on this Mac may have been made for
    /// a different wiki; nothing is chosen beforehand.
    enum Purpose { case install, update, adopt }
    let purpose: Purpose

    @EnvironmentObject var flow: Flow
    @EnvironmentObject var adopt: AdoptModel
    @StateObject private var checkup = Checkup()
    @State private var showingNeeds = false
    @Environment(\.textScale) private var scale

    private var choice: Assistant? {
        switch purpose {
        case .install: return flow.assistant
        case .update: return flow.updateAssistant
        case .adopt: return adopt.assistant
        }
    }

    static let question = "Which assistant do you use?"
    static let chooseAgain = "Choose again"
    static let notNow = "Not now"

    /// (next release) The second plain line when a wiki is being taken on.
    static let adoptLine = "Choose the same as on your other Mac."
    /// (stage 4b, screens M16) Says which card to pick.
    static let renameWarning = "This wiki is set up for ChatGPT. Choose ChatGPT unless you mean to change it on every Mac."
    /// (stage 4b, screens H7 and M12)
    static let paidLine = "With Claude, your wiki works in Claude's Code tab, which needs a paid Claude plan."
    static let chooseToGoOn = "Click one to go on."
    static let updateAsks = "The update sets your wiki up for the one you choose."

    /// The lines under the question, when a wiki is being taken on.
    static func adoptLines(report: AdoptModel.Report?, choice: Assistant?) -> [String] {
        [adoptLine] + (AdoptModel.renameWarning(report, choice: choice) ? [renameWarning] : [])
    }

    /// What the quiet button is called: "Choose again" while the missing app
    /// is shown, "Not now" outside the install, and nothing in the install's
    /// own question, where the way back is in the toolbar.
    static func quietTitle(purpose: Purpose, showingNeeds: Bool) -> String? {
        if showingNeeds { return chooseAgain }
        return purpose == .install ? nil : notNow
    }

    /// Everything Read to me says while the question is shown: the question,
    /// the lines under it, each choice and which is chosen, then the buttons.
    static func speech(purpose: Purpose, chosen: Assistant?, lines: [String]) -> Speech {
        var said = Speech(question)
        for line in lines { said = said + Speech(line) }
        for a in Assistant.allCases {
            said = said + AssistantChoice.speech(a, chosen: chosen == a).part(AssistantChoice.id(a))
        }
        said = said + Speech(paidLine)
        if chosen == nil { said = said + Speech(chooseToGoOn) }
        let names = [quietTitle(purpose: purpose, showingNeeds: false), "Next"].compactMap { $0 }
        return said + Speech("Buttons: " + names.joined(separator: ", ") + ".")
    }

    private var lines: [String] {
        // (stage 4c, screens L17) The update says why it asks.
        purpose == .adopt ? Self.adoptLines(report: adopt.report, choice: choice)
            : purpose == .update ? [Self.updateAsks] : []
    }

    private var subline: AnyView? {
        guard !showingNeeds, !lines.isEmpty else { return nil }
        let lines = self.lines
        return AnyView(
            VStack(spacing: Room.of(4, scale)) {
                Text(lines[0]).words(.lead).foregroundStyle(.secondary)
                if lines.count > 1 {
                    Text(lines[1]).words(.body).foregroundStyle(Theme.waitingText)
                }
            }
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true))
    }

    private var speech: Speech {
        guard showingNeeds else { return Self.speech(purpose: purpose, chosen: choice, lines: lines) }
        var said = Speech(sentence)
        for need in checkup.needs { said = said + Speech(need.name) }
        return said + Speech("Buttons: \(Self.chooseAgain), Next.")
    }

    var body: some View {
        var buttons: [ScreenButton] = []
        if let quiet = Self.quietTitle(purpose: purpose, showingNeeds: showingNeeds), let quietAction {
            buttons.append(ScreenButton(id: "quiet", title: quiet, kind: .quiet, closes: true, action: quietAction))
        }
        buttons.append(ScreenButton(id: "main-button", title: "Next", kind: .main,
                                    enabled: showingNeeds ? checkup.readyToGoOn : choice != nil, action: act))
        return MacScreen(headline: sentence, subline: subline, speech: speech, buttons: buttons) {
            Group {
                if showingNeeds {
                    HStack(spacing: Room.of(22, scale)) {
                        ForEach(checkup.needs) { need in
                            NeedTile(need: need, present: checkup.present[need.name],
                                     asked: checkup.asked.contains(need.name), fix: { checkup.fix(need) })
                        }
                    }
                } else {
                    VStack(spacing: Room.of(14, scale)) {
                        ViewThatFits(in: .horizontal) {
                            HStack(spacing: Room.of(18, scale)) { choices }
                            VStack(spacing: Room.of(12, scale)) { choices }
                        }
                        // (stage 4b, screens H7) The paid plan is said where
                        // Claude is chosen, not first at the very last step.
                        // (stage 4c, screens L9) A plain fact, in grey, and not
                        // once ChatGPT alone is chosen.
                        if choice != .chatgpt {
                            NoteLine(symbol: "creditcard", words: Self.paidLine)
                                .padding(.horizontal, -28)
                        }
                        // (stage 4b, screens M12) Why Next is grey, while it is.
                        if choice == nil {
                            Text(Self.chooseToGoOn).words(.body).foregroundStyle(Theme.hintText)
                                .accessibilityIdentifier("why-next-is-grey")
                        }
                    }
                }
            }
            .padding(.horizontal, 28)
        }
        .wayBack(purpose == .install && !showingNeeds ? { flow.back() } : nil)
        .onDisappear { checkup.stop() }
    }

    @ViewBuilder private var choices: some View {
        ForEach(Self.order(advisingChatGPT: purpose == .adopt && AdoptModel.renameWarning(adopt.report, choice: .claude))) { a in
            AssistantChoice(assistant: a, chosen: choice == a) { choose(a) }
        }
    }

    /// (stage 4c, screens M3) A wiki already set up for ChatGPT puts ChatGPT,
    /// the choice the warning advises, first: at the biggest size the cards
    /// stack, and the advised one was a sliver under the fade.
    static func order(advisingChatGPT: Bool) -> [Assistant] {
        advisingChatGPT ? [.chatgpt] + Assistant.allCases.filter { $0 != .chatgpt } : Array(Assistant.allCases)
    }

    private var sentence: String {
        guard showingNeeds else { return Self.question }
        if !checkup.asked.isEmpty && !checkup.readyToGoOn { return "Install it from the page that opened, then come back here." }
        if checkup.readyToGoOn { return "Your Mac is ready." }
        if checkup.chatgptIsOlder { return ChatGPTApp.olderSentence }
        return checkup.needs.count == 1 ? "Your Mac needs this first. Click Get." : "Your Mac needs these first. Click Get."
    }

    private var quietAction: (() -> Void)? {
        if showingNeeds { return { checkup.stop(); withAnimation(.easeInOut(duration: 0.25)) { showingNeeds = false } } }
        switch purpose {
        case .install: return nil
        case .update: return { flow.cancelUpdateQuestion() }
        // back to the report on the wiki, with nothing started
        case .adopt: return { adopt.assistant = nil; adopt.stage = .report }
        }
    }

    private func choose(_ a: Assistant) {
        withAnimation(.easeOut(duration: 0.15)) {
            switch purpose {
            case .install: flow.assistant = a
            case .update: flow.updateAssistant = a
            case .adopt: adopt.assistant = a
            }
        }
    }

    private func act() {
        guard let choice else { return }
        if !showingNeeds {
            let missing = checkup.missing(choice.appKinds)
            if !missing.isEmpty {
                checkup.kinds = missing
                checkup.start()
                withAnimation(.easeInOut(duration: 0.25)) { showingNeeds = true }
                return
            }
        }
        checkup.stop()
        switch purpose {
        case .install: flow.next()
        case .update: flow.updateQuestionAnswered()
        case .adopt: flow.adoptAnswered()
        }
    }
}

extension Assistant {
    /// The apps this choice needs on the Mac.
    var appKinds: [Need.Kind] {
        switch self {
        case .claude: return [.claude]
        case .chatgpt: return [.chatgpt]
        case .both: return [.claude, .chatgpt]
        }
    }
}

/// One of the three choices. A card that is plainly a thing to press: it is a
/// button, the keyboard reaches it, and the one chosen wears a blue ring, a
/// tick and the word "Chosen", so the choice is never told by colour alone.
struct AssistantChoice: View {
    let assistant: Assistant
    let chosen: Bool
    let action: () -> Void
    @Environment(\.textScale) private var scale

    static func id(_ assistant: Assistant) -> String { "assistant-" + assistant.rawValue }
    static let chosenWord = "Chosen"

    var body: some View {
        Button(action: action) {
            VStack(spacing: Room.of(12, scale)) {
                SymbolTile(symbol: assistant.symbol, size: 64)
                    .environment(\.layoutDirection, .leftToRight)   // (stage 4b, dark review L5) a picture, unturned, as the other two
                Text(assistant.name).words(.title).foregroundStyle(.primary)
                Label(Self.chosenWord, systemImage: "checkmark.circle.fill")
                    .words(.small)
                    .foregroundStyle(Theme.blue)
                    .opacity(chosen ? 1 : 0)
                    .accessibilityHidden(true)
            }
            .padding(.vertical, Room.of(22, scale))
            .frame(width: (180 * scale).rounded())
            .background(ContentCard(corner: 14, outlined: chosen))
            .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(assistant.name)
        .accessibilityAddTraits(chosen ? [.isSelected] : [])
        // (v0.9.4) The keyboard reaches it: Next is greyed out until one of the
        // three is chosen, so a card the keyboard could not reach would stop an
        // owner who cannot use a mouse from finishing at all.
        .keyboardReachable(Self.id(assistant), corner: 14, press: action)
    }

    static func speech(_ assistant: Assistant, chosen: Bool) -> Speech {
        Speech(assistant.name + (chosen ? ". This is the one you have chosen." : ""))
    }
}
