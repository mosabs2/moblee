import SwiftUI
import AppKit

/// The last screen: into Claude, at the new wiki, with the opening words ready.
/// Claude's app cannot be opened at a folder from outside, so the steps are
/// shown and the words are put on the clipboard.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign (drawing A-09). The window
/// shows the three steps as a list, says the paid plan where it applies, and
/// has one main button, Open Claude. Pressing it opens the assistant, hides
/// Moblee's window and puts the floating guide (`HandoverGuide`) beside the
/// assistant's window, one step at a time, so the owner has nothing to carry
/// across from one app to the other (review 3). "What did Moblee make?" is
/// "What was made" and "Show the folder" is "Show in Finder" (the rename
/// table); "Finish" is "Done". The seven small speakers have gone to Read to me.
struct HandoffScreen: View {
    @EnvironmentObject var flow: Flow
    @EnvironmentObject var install: InstallRun
    @ObservedObject private var guide = HandoverGuide.shared
    @Environment(\.textScale) private var scale
    @State private var showingReceipt = false
    /// (v0.13.0) The two short films, in place of the steps, while open.
    @State private var showingFilms = false
    @State private var filmChosen: Films.Film?
    /// The window this screen is in, so that the guide can stand in for it.
    @State private var window: NSWindow?

    private var wikiFolderName: String {
        guard let p = install.vaultPath else { return flow.wikiName }
        return URL(fileURLWithPath: p).lastPathComponent
    }

    /// (v0.9.4) The same name, laid out the way Finder is laying it out on the
    /// same screen: this is the one instruction the owner has to match against
    /// what they see in Finder. Only for words on the screen; see `OwnWords`.
    private var wikiOnItsOwn: String { OwnWords.asFinderShowsIt(wikiFolderName) }

    private var assistant: Assistant { flow.assistant ?? .claude }
    /// The owner has opened an assistant from here (the words then say they
    /// are copied, and the main button is Done).
    private var opened: Bool { !guide.openedApps.isEmpty }

    static let whatWasMade = "What was made"
    static let showInFinder = "Show in Finder"
    static let done = "Done"
    static let ok = "OK"
    static let showGuide = "Show the steps again"

    /// The words of the hand-off, kept where the logic check can read them.
    ///
    /// In ChatGPT the wiki is opened by the File menu's Open Folder, and by no
    /// other way: an owner once sent to open it from inside a project that was
    /// rooted elsewhere ended with the wiki as an outside folder, and every
    /// write to it then needed their approval (a real install, 21 September 2026).
    ///
    /// Then the switch at the top of ChatGPT's window, which says Chat or Work.
    /// Set to Work, the chat runs in the opened wiki folder; set to Chat, it
    /// goes on in a folder of ChatGPT's own making, outside the wiki, where the
    /// wiki's rules are not loaded (a test on 21 September 2026).
    static func sentence(for assistant: Assistant, opened: Bool) -> String {
        switch assistant {
        case .claude:
            return opened ? "The words are copied. Paste them to Claude." : "Last step. Do these three in Claude."
        case .chatgpt:
            return opened ? "The words are copied. In ChatGPT choose Work at the top, then paste them."
                          : "Last step. Open your wiki folder in ChatGPT, choose Work at the top, then say the words."
        case .both:
            return opened ? "The words are copied. Paste them to your assistant."
                          : "Last step. Open your wiki in either assistant, then say the words."
        }
    }

    /// Claude's Code tab is not on the free plan. Said in the same words as
    /// `docs/02-install.md`, and said again by the guide at the step it applies
    /// to (drawing A-09).
    static let paidPlan = "The Code tab in Claude's app needs a paid Claude plan."

    /// (0.17.0) Said openly: the installer has marked the wiki's folder as the
    /// owner's own, so Claude reads the wiki's rules. The button to press if
    /// Claude asks all the same is Claude's wording, not ours, and is left to
    /// the Terminal printouts and the documents.
    /// (stage 4b, screens M3) What telling Claude means for the owner.
    /// (0.18.0 review) And the answer to give if Claude asks all the same, in
    /// the words of Claude's own question as the documents give them
    /// (docs/03-first-conversation.md): an owner asked a question the screen
    /// had not prepared them for was left to guess.
    static let trustLine = "Moblee has told Claude this folder is yours, so Claude should not need to ask whether to trust it. If it asks, choose “Yes, I trust this folder”."

    /// Only where the owner is being sent to the Code tab.
    static func planNote(for assistant: Assistant) -> String? {
        switch assistant {
        case .claude, .both: return paidPlan + " " + trustLine
        case .chatgpt: return nil
        }
    }

    static func spoken(for assistant: Assistant, wiki: String) -> String {
        switch assistant {
        case .claude:
            return "Last step. In Claude: one, click Code at the top. Two, pick your wiki, called \(wiki). "
                + "Three, say: \(Flow.openingWords). " + paidPlan + " " + trustLine
        case .chatgpt:
            return "Last step. In ChatGPT: one, open the File menu, choose Open Folder and pick your wiki folder, called \(wiki). "
                + "Two, choose Work at the top of the window, not Chat. "
                + "Three, say: \(Flow.openingWords)."
        case .both:
            return "Last step. With Claude: click Code at the top, then pick your wiki, called \(wiki). "
                + "With ChatGPT: in the File menu choose Open Folder, pick your wiki folder, and choose Work at the top. "
                + "In either, say: \(Flow.openingWords). " + paidPlan + " " + trustLine
        }
    }

    /// One of the three steps: its symbol and its words.
    struct Card: Equatable { let symbol, title, detail: String }

    /// (v0.9.4) The mark between a folder and the folder inside it is a letter
    /// in an English line, so it is the same mark on a mirrored screen. The
    /// symbol for Claude's Code tab is `</>`, two characters of a keyboard, and
    /// so is one of the few symbols that must NOT turn round; it does not.
    static func cards(for assistant: Assistant, wiki: String) -> [Card] {
        let say = Card(symbol: "text.bubble.fill", title: "Say or type", detail: "“\(Flow.openingWords)”")
        let into = Layout.intoAFolder
        switch assistant {
        case .claude:
            return [Card(symbol: "chevron.left.forwardslash.chevron.right",
                         title: "Click Code", detail: "at the top of Claude"),
                    Card(symbol: "folder.fill", title: "Pick your wiki", detail: "Wiki \(into) \(wiki)"),
                    say]
        case .chatgpt:
            return [Card(symbol: "folder.fill",
                         title: "Open your wiki folder", detail: "File menu, Open Folder, then Wiki \(into) \(wiki)"),
                    Card(symbol: "switch.2", title: "Choose Work", detail: "at the top of the window, not Chat"),
                    say]
        case .both:
            return [Card(symbol: Assistant.claude.symbol,
                         title: "With Claude", detail: "Click Code at the top, then pick your wiki"),
                    Card(symbol: Assistant.chatgpt.symbol,
                         title: "With ChatGPT",
                         detail: "File menu, Open Folder, pick your wiki folder, and choose Work at the top"),
                    say]
        }
    }

    static let filmsSentence = "Two short films about Moblee. Press one to watch it."

    /// The buttons along the foot, in reading order, for the logic check and
    /// for Read to me. With both assistants Open ChatGPT is the alternative,
    /// beside Open Claude; after opening, Show the steps again is.
    static func buttonTitles(for assistant: Assistant, openedApps: Set<Assistant>,
                             receipt: Bool, films: Bool) -> [String] {
        if receipt { return [showInFinder, ok] }
        if films { return [ok] }
        if openedApps.isEmpty {
            switch assistant {
            case .claude: return [whatWasMade, "Open Claude"]
            case .chatgpt: return [whatWasMade, "Open ChatGPT"]
            case .both: return [whatWasMade, "Open ChatGPT", "Open Claude"]
            }
        }
        var titles = [showGuide]
        if assistant == .both {
            if !openedApps.contains(.chatgpt) { titles.append("Open ChatGPT") }
            if !openedApps.contains(.claude) { titles.append("Open Claude") }
        }
        return titles + [done]
    }

    private var titles: [String] {
        Self.buttonTitles(for: assistant, openedApps: guide.openedApps, receipt: showingReceipt, films: showingFilms)
    }

    private var sentence: String {
        if showingReceipt { return "This is everything Moblee made on your Mac." }
        if showingFilms { return filmChosen?.title ?? Self.filmsSentence }
        return Self.sentence(for: assistant, opened: opened)
    }

    private var speech: Speech {
        var said: Speech
        if showingReceipt {
            said = Speech(sentence)
            for row in receiptRows { said = said + Speech.sentence(row.title + ". " + row.detail, theirs: wikiFolderName) }
        } else if showingFilms {
            said = Speech(sentence)
        } else {
            let spoken = Self.spoken(for: assistant, wiki: wikiFolderName)
            // (v0.9.5) Cut where the wiki folder's name is, so that a name
            // written in the owner's own script is read by a voice for it.
            said = opened ? Speech(sentence) : Speech.sentence(spoken, theirs: wikiFolderName)
        }
        return said + Speech("Buttons: " + titles.joined(separator: ", ") + ".")
    }

    private var receiptRows: [Card] {
        [Card(symbol: "folder.fill", title: "Your wiki", detail: "“\(wikiOnItsOwn)”, inside “Wiki” in your home folder"),
         Card(symbol: "lock.shield.fill", title: "The guard and skills", detail: receiptDetail),
         Card(symbol: "doc.text.fill", title: "A diary of the install",
              detail: "No names in it. Safe to send if you ever need help.")]
    }

    private var buttons: [ScreenButton] {
        if showingReceipt {
            return [ScreenButton(id: "show-in-finder", title: Self.showInFinder, kind: .secondary) {
                        if let p = install.vaultPath, !flow.isTestMode {
                            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: p)])
                        }
                    },
                    ScreenButton(id: "main-button", title: Self.ok, kind: .main) { back() }]
        }
        if showingFilms {
            return [ScreenButton(id: "main-button", title: Self.ok, kind: .main) { back() }]
        }
        var out: [ScreenButton] = []
        for title in titles.dropLast() {
            switch title {
            case Self.whatWasMade:
                // (stage 4b, screens M3) A side trip, said in quiet words.
                out.append(ScreenButton(id: "what-was-made", title: title, kind: .quiet) {
                    withAnimation(.easeInOut(duration: 0.25)) { showingReceipt = true }
                })
            case Self.showGuide:
                out.append(ScreenButton(id: "show-guide", title: title, kind: .secondary) {
                    guide.show(from: window)
                })
            case "Open ChatGPT":
                out.append(ScreenButton(id: "open-chatgpt", title: title, trailingSymbol: HomeScreen.outward, kind: .secondary) { open(.chatgpt) })
            case "Open Claude":
                out.append(ScreenButton(id: "open-claude", title: title, trailingSymbol: HomeScreen.outward, kind: .secondary) { open(.claude) })
            default: break
            }
        }
        let main = titles.last ?? Self.done
        // (stage 4c, screens L7) A button that opens another app shows the outward arrow.
        out.append(ScreenButton(id: "main-button", title: main, trailingSymbol: main == Self.done ? nil : HomeScreen.outward, kind: .main) {
            if main == Self.done { HandoverGuide.shared.finish() }
            else { open(main == "Open ChatGPT" ? .chatgpt : .claude) }
        })
        return out
    }

    var body: some View {
        MacScreen(headline: sentence, speech: speech, buttons: buttons, growsWindow: true) {
            Group {
                if showingFilms {
                    FilmsPanel(chosen: $filmChosen)
                } else if showingReceipt {
                    RowList { rows(receiptRows) }
                } else {
                    VStack(spacing: Room.of(12, scale)) {
                        RowList { rows(Self.cards(for: assistant, wiki: wikiOnItsOwn)) }
                        if assistant != .chatgpt {
                            NoteLine(symbol: "creditcard", words: Self.paidPlan, warns: true)
                            NoteLine(symbol: "checkmark.shield", words: Self.trustLine)
                        }
                        // (v0.13.0) Offered, never played by itself: two short
                        // films, fetched from this version's release only when
                        // pressed. Under the steps, as the welcome's way into the
                        // example sits under its picture.
                        MobleeButton(title: Films.offerTitle, symbol: "play.rectangle", kind: .quiet,
                                     id: "watch-films") {
                            withAnimation(.easeInOut(duration: 0.25)) { showingFilms = true }
                        }
                        .padding(.top, Room.of(4, scale))
                    }
                }
            }
        }
        .wayBack(showingReceipt || showingFilms ? { back() } : nil)
        .background(WindowFinder { window = $0 })
    }

    private func rows(_ cards: [Card]) -> some View {
        ForEach(Array(cards.enumerated()), id: \.offset) { i, card in
            if i > 0 { Divider().padding(.leading, Room.of(58, scale)) }
            NumberedRow(number: i + 1, mark: Self.mark(i, cards), symbol: card.symbol, title: card.title, detail: card.detail)
        }
    }

    /// (stage 4c, screens L15) With both assistants the first two rows are
    /// two ways of doing one step, so they are 1A and 1B, and saying the
    /// words is 2; numbered 1, 2, 3 they read as three steps in a row.
    static func mark(_ i: Int, _ cards: [Card]) -> String? {
        guard cards.count == 3, cards[0].title.hasPrefix("With "), cards[1].title.hasPrefix("With ") else { return nil }
        return ["1A", "1B", "2"][i]
    }

    private var receiptDetail: String {
        switch assistant {
        case .claude: return "In Claude's own settings folder. Copies of anything replaced are kept."
        case .chatgpt: return "In ChatGPT's own settings folders. Copies of anything replaced are kept."
        case .both: return "In each assistant's own settings folders. Copies of anything replaced are kept."
        }
    }

    /// Back from a film goes to the two films; back from the films or the
    /// receipt, to the steps.
    private func back() {
        withAnimation(.easeInOut(duration: 0.25)) {
            if showingFilms, filmChosen != nil { filmChosen = nil }
            else { showingFilms = false; showingReceipt = false }
        }
    }

    /// The opening words go on the clipboard, then the app is opened and the
    /// guide takes the window's place beside it. A practice run opens nothing,
    /// and leaves the clipboard alone.
    private func open(_ which: Assistant) {
        if !flow.isTestMode {
            let board = NSPasteboard.general
            board.clearContents()
            board.setString(Flow.openingWords, forType: .string)
        }
        if which == .chatgpt {
            ChatGPTApp.open(folder: install.vaultPath, practice: flow.isTestMode)
        } else if !flow.isTestMode,
           let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: HandoverGuide.claudeBundleID) {
            NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration())
        }
        guide.begin(for: which, wiki: wikiFolderName, vault: install.vaultPath, home: flow.home,
                    practice: flow.isTestMode, from: window, chosen: assistant)
    }
}

/// Hands over the window a view is in, once it is in one.
struct WindowFinder: NSViewRepresentable {
    let found: (NSWindow) -> Void
    func makeNSView(context: Context) -> NSView { Finder(found: found) }
    func updateNSView(_ view: NSView, context: Context) {}
    final class Finder: NSView {
        let found: (NSWindow) -> Void
        init(found: @escaping (NSWindow) -> Void) { self.found = found; super.init(frame: .zero) }
        required init?(coder: NSCoder) { nil }
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            if let window { let f = found; DispatchQueue.main.async { f(window) } }
        }
    }
}

// MARK: - The floating guide (drawing A-09)

/// One step the owner does in the assistant's own window.
struct GuideStep: Equatable {
    enum Picture: Equatable { case claudeTabs, folder(String), words(String), chatgptMenu, chatgptSwitch }
    let title: String
    let detail: String
    let picture: Picture
    /// The paid plan, said at the step it applies to.
    var note: String? = nil
    /// The way out at this step, where there is one ("I can't see Code").
    var cannotSee: String? = nil
}

/// Moblee, shrunk to a small panel floating beside the assistant's window: one
/// step at a time, a picture of the control to click, and the way out. Nothing
/// to remember.
///
/// **Beside the other app's window.** Moblee asks the window server where the
/// assistant's windows are (`CGWindowListCopyWindowInfo`, matched by the app's
/// process). A window's place and size are given to any app; only its title
/// and its contents need the Screen Recording permission, and neither is read.
/// So the guide is put beside the assistant's main window, on the side the
/// reading ends at where there is room, else the other side, else over the
/// window's own edge, as drawn; with no window found (the app still opening,
/// or on another Space), it stands in the middle of the screen. It follows the
/// window when the window moves, unless the owner has moved the guide.
///
/// **Telling a step is done.** That the assistant is open is seen without any
/// permission (the running apps, from `NSWorkspace`), and the guide ticks it.
/// Which tab is chosen or which folder is picked inside the assistant could
/// only be read through the Accessibility permission (the other app's
/// interface) or the Screen Recording one (its window's title), and Moblee
/// asks for neither. So each of those steps asks instead, with Next, and the
/// last with Done. One thing more is looked for without a permission: a first
/// conversation in Claude's Code tab leaves a folder of its own for the wiki in
/// `~/.claude/projects`; when one appears after the guide opened, the guide
/// moves itself to the last step and says Claude has started. That folder's
/// name is Claude's own, and has not been watched on a real first conversation
/// yet, so it is only ever a help: Next and Done always work without it.
@MainActor
final class HandoverGuide: ObservableObject {
    static let shared = HandoverGuide()
    static let claudeBundleID = "com.anthropic.claudefordesktop"

    @Published private(set) var assistant: Assistant = .claude
    @Published private(set) var wiki = ""
    @Published var index = 0
    /// The assistant's app is running (seen, not asked).
    @Published var appOpen = false
    /// Claude has begun a conversation in the wiki (seen, not asked).
    @Published var startedThere = false
    /// "I can't see Code" was pressed: the guide says what to do instead.
    @Published var helping = false
    /// The assistants opened from the hand-off so far.
    @Published var openedApps: Set<Assistant> = []
    /// Where the guide put itself the last time, for the walk and the logic
    /// check: beside the window, over its edge, or in the middle.
    @Published private(set) var placed: GuidePlacement.Spot = .centred
    /// Done was pressed (in the walk, which must not end the app by it).
    @Published private(set) var finished = false

    private(set) var panel: GuidePanel?
    private weak var mainWindow: NSWindow?
    private var vault: String?
    private var home: URL?
    private(set) var practice = false
    private var began = Date()
    private var timer: Timer?
    private var ownerMovedIt = false
    private var placing = false
    private var lastBeside: CGRect?

    var steps: [GuideStep] { Self.steps(for: assistant, wiki: wiki) }
    var step: GuideStep? { steps.indices.contains(index) ? steps[index] : nil }
    var isLast: Bool { index >= steps.count - 1 }

    /// (0.18.1) The other assistant, when the owner chose both and has not
    /// opened it yet.
    @Published private(set) var otherStillToOpen: Assistant?
    /// The last step's button: Done, or Back to Moblee while the other
    /// assistant is still to open.
    var lastWord: String { otherStillToOpen == nil ? HandoffScreen.done : Self.backToMoblee }
    /// Said on the last step while the other assistant is still to open.
    var otherLine: String? { otherStillToOpen.map(Self.otherLine) }
    static func otherLine(_ other: Assistant) -> String {
        "Then press \(backToMoblee) to open \(appName(other)) too."
    }

    /// The assistant still to open after `opening`, for an owner who chose
    /// both; nil otherwise. (`opened` already holds `opening`.)
    static func otherToOpen(chosen: Assistant?, opening: Assistant, opened: Set<Assistant>) -> Assistant? {
        guard chosen == .both else { return nil }
        let other: Assistant = opening == .claude ? .chatgpt : .claude
        return opened.contains(other) ? nil : other
    }

    static let cannotSeeCode = "I can't see Code"
    static let next = "Next"
    static let backToSteps = "Back to the steps"
    static let backToMoblee = "Back to Moblee"
    /// (stage 4b) On "I can't see Code": the plans page, where Code comes from.
    static let seePlans = "See Claude's plans"
    static let plansPage = URL(string: "https://claude.com/pricing")!

    /// (stage 4b) Return is held off for a moment after the guide jumps to
    /// its last step by itself, so a Return meant as Next on step 1 cannot
    /// land on Done and end Moblee (cold review M4).
    @Published private(set) var holdingReturn = false
    private func holdReturn() {
        holdingReturn = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { [weak self] in
            MainActor.assumeIsolated { self?.holdingReturn = false }
        }
    }

    func seeClaudesPlans() {
        if !practice { NSWorkspace.shared.open(Self.plansPage) }
    }
    static let nextId = "guide-next"
    static let quietId = "guide-quiet"
    static let readId = "guide-read-aloud"

    /// The three steps, for the assistant being opened. Claude's say the paid
    /// plan at the step it applies to, as drawn, and offer "I can't see Code".
    static func steps(for assistant: Assistant, wiki: String) -> [GuideStep] {
        let into = Layout.intoAFolder
        let say = GuideStep(title: "Say or type “\(Flow.openingWords)”",
                            detail: "The words are copied. Click in the box, press Command and V, then Return.",
                            picture: .words(Flow.openingWords))
        switch assistant {
        case .claude, .both:
            return [GuideStep(title: "Click Code",
                              detail: "It is at the top of Claude. Code is only its name: you will not write any.",
                              picture: .claudeTabs, note: "Code needs a paid Claude plan.", cannotSee: cannotSeeCode),
                    GuideStep(title: "Pick \(wiki)",
                              detail: "Choose your wiki's folder: Wiki \(into) \(wiki).",
                              picture: .folder(wiki)),
                    say]
        case .chatgpt:
            return [GuideStep(title: "Open your wiki folder",
                              detail: "In ChatGPT's File menu choose Open Folder, then Wiki \(into) \(wiki).",
                              picture: .chatgptMenu),
                    GuideStep(title: "Choose Work",
                              detail: "At the top of the window, not Chat.",
                              picture: .chatgptSwitch),
                    say]
        }
    }

    /// What "I can't see Code" says instead of the step.
    static let cannotSeeWords = "Code is only on Claude's paid plans, so on the free plan it is not there. See Claude's plans to change yours. If you pay for Claude and still cannot see it, ask the person who helps you with your Mac."

    static func appName(_ a: Assistant) -> String { a == .chatgpt ? Assistant.chatgpt.name : Assistant.claude.name }

    /// The line above the step: what Moblee has seen for itself.
    static func openLine(_ a: Assistant, open: Bool, practice: Bool) -> String {
        if open { return "\(appName(a)) is open" }
        return practice ? "Practice run: \(appName(a)) was not opened" : "Opening \(appName(a))…"
    }

    /// Everything the guide's Read to me says, in order.
    static func speech(assistant: Assistant, wiki: String, index: Int, open: Bool, practice: Bool,
                       helping: Bool, lastWord: String = HandoffScreen.done, otherLine: String? = nil) -> Speech {
        let all = steps(for: assistant, wiki: wiki)
        guard all.indices.contains(index) else { return Speech(pieces: []) }
        let s = all[index]
        var said = Speech("Step \(index + 1) of \(all.count).") + Speech(openLine(assistant, open: open, practice: practice) + ".")
        if helping {
            said = said + Speech(cannotSeeWords) + Speech("Buttons: \(backToSteps), \(seePlans), \(backToMoblee).")
            return said
        }
        said = said + Speech.sentence(s.title + ". " + s.detail, theirs: wiki)
        if let note = s.note { said = said + Speech(note) }
        if index >= all.count - 1, let otherLine { said = said + Speech(otherLine) }
        let names = [s.cannotSee ?? (index == 0 ? backToMoblee : nil), index >= all.count - 1 ? lastWord : next]
            .compactMap { $0 }
        said = said + Speech("Buttons: " + names.joined(separator: ", ") + ".")
        let later = all.enumerated().filter { $0.offset > index }.map { "Then: \($0.element.title)." }
        for line in later { said = said + Speech.sentence(line, theirs: wiki) }
        return said
    }

    var speech: Speech {
        Self.speech(assistant: assistant, wiki: wiki, index: index, open: appOpen, practice: practice, helping: helping,
                    lastWord: lastWord, otherLine: otherLine)
    }

    // MARK: opening and closing

    /// The guide for one assistant, opened from the hand-off: it takes the
    /// window's place, beside the assistant's own window.
    func begin(for which: Assistant, wiki: String, vault: String?, home: URL, practice: Bool, from window: NSWindow?,
               chosen: Assistant? = nil) {
        assistant = which
        self.wiki = wiki
        self.vault = vault
        self.home = home
        self.practice = practice
        index = 0
        helping = false
        startedThere = false
        finished = false
        began = Date()
        ownerMovedIt = false
        lastBeside = nil
        openedApps.insert(which)
        // (0.18.1, review part 2 no. 6) With both assistants, the other one
        // still to open: the last step goes back to Moblee's hand-off, where
        // its Open button waits, instead of ending Moblee.
        otherStillToOpen = Self.otherToOpen(chosen: chosen, opening: which, opened: openedApps)
        appOpen = Self.isRunning(which)
        show(from: window)
    }

    /// Puts the guide up (again) and Moblee's own window away.
    func show(from window: NSWindow?) {
        if let window { mainWindow = window }
        let panel = self.panel ?? makePanel()
        self.panel = panel
        place()
        panel.orderFrontRegardless()
        if !Self.keptOffScreen { mainWindow?.orderOut(nil) }
        timer?.invalidate()
        let t = Timer(timeInterval: 1, repeats: true) { _ in
            MainActor.assumeIsolated { HandoverGuide.shared.look() }
        }
        RunLoop.main.add(t, forMode: .common)
        timer = t
    }

    /// The guide goes, and Moblee's window comes back, at the hand-off.
    func backToMobleesWindow() {
        close()
        guard !Self.keptOffScreen, let w = mainWindow else { return }
        w.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func close() {
        timer?.invalidate()
        timer = nil
        Speaker.shared.stop()
        // Let go of it first, so that its closing is not taken for the owner
        // closing it (which would bring Moblee's window back).
        let p = panel
        panel = nil
        p?.orderOut(nil)
        p?.close()
    }

    /// Done: the owner is talking to their assistant, and Moblee's work is
    /// over. The app ends, as Finish did; the walk only notes it.
    ///
    /// (0.18.0, owner's click-through) In a practice copy nothing was opened,
    /// so the window going with no word looked like a crash. A practice copy
    /// says so first, with one OK, and then ends as a real run does. A real
    /// run is unchanged: the assistant is at the front, and Moblee just ends.
    func finish() {
        finished = true
        close()
        guard !Self.keptOffScreen else { return }
        if practice {
            let note = NSAlert()
            note.messageText = Self.practiceEndsTitle
            note.informativeText = Self.practiceEndsWords(assistant)
            note.addButton(withTitle: HandoffScreen.ok)
            note.runModal()
        }
        NSApplication.shared.terminate(nil)
    }

    static let practiceEndsTitle = "This is a practice copy, so nothing opened."
    static func practiceEndsWords(_ a: Assistant) -> String {
        "In a real setup, \(appName(a)) opens here and Moblee closes. Press OK to close Moblee."
    }

    func nextStep() {
        Speaker.shared.stop()
        if isLast {
            if otherStillToOpen != nil { backToMobleesWindow(); return }
            finish(); return
        }
        withAnimation(.easeInOut(duration: 0.2)) { index += 1 }
        resize()
    }

    func cannotSee() {
        Speaker.shared.stop()
        withAnimation(.easeInOut(duration: 0.2)) { helping = true }
        resize()
    }

    func backToTheSteps() {
        Speaker.shared.stop()
        withAnimation(.easeInOut(duration: 0.2)) { helping = false }
        resize()
    }

    /// A walk and a picture run keep every window far outside every screen,
    /// never key, and the guide with them.
    static var keptOffScreen: Bool {
        SelfDrive.offScreen || Practice.args.contains("--snapshot")
    }

    // MARK: seeing for itself

    static func isRunning(_ a: Assistant) -> Bool {
        let id = a == .chatgpt ? ChatGPTApp.bundleID : claudeBundleID
        return NSRunningApplication.runningApplications(withBundleIdentifier: id).contains { !$0.isTerminated }
    }

    /// Once a second while the guide is up: is the app open, has Claude begun
    /// in the wiki, and has its window moved.
    func look() {
        guard panel != nil else { return }
        let open = practice ? false : Self.isRunning(assistant)
        if open != appOpen { appOpen = open }
        if !startedThere, assistant != .chatgpt, let home, let vault,
           Self.claudeBegan(home: home, vault: vault, since: began) {
            startedThere = true
            if index < steps.count - 1 { holdReturn() }
            withAnimation(.easeInOut(duration: 0.2)) { index = max(index, steps.count - 1) }
            resize()
        }
        if !ownerMovedIt { place() }
    }

    /// [Inference] The folder Claude's Code tab keeps a wiki's conversations
    /// in: the wiki's path with every character that is not a plain letter or
    /// digit made a dash. Read from what Claude does on this Mac, not from any
    /// promise of Claude's, so nothing waits on it.
    static func projectFolderName(forVault path: String) -> String {
        String(path.map { ch -> Character in
            ch.isASCII && (ch.isLetter || ch.isNumber) ? ch : "-"
        })
    }

    /// A conversation file in that folder newer than the guide.
    static func claudeBegan(home: URL, vault: String, since: Date) -> Bool {
        let folder = home.appendingPathComponent(".claude/projects", isDirectory: true)
            .appendingPathComponent(projectFolderName(forVault: vault), isDirectory: true)
        let fm = FileManager.default
        guard let names = try? fm.contentsOfDirectory(atPath: folder.path) else { return false }
        return names.contains { name in
            guard name.hasSuffix(".jsonl") else { return false }
            let made = (try? fm.attributesOfItem(atPath: folder.appendingPathComponent(name).path))?[.modificationDate] as? Date
            return (made ?? .distantPast) > since
        }
    }

    // MARK: the picture

    /// The guide drawn into a picture file, in its own window far outside
    /// every screen, never key, as the screens are (see `Snapshots`).
    func drawPicture(to file: URL, assistant: Assistant, wiki: String, index: Int,
                     open: Bool, helping: Bool = false, started: Bool = false) {
        close()
        self.assistant = assistant
        self.wiki = wiki
        self.index = index
        appOpen = open
        self.helping = helping
        startedThere = started
        practice = false
        let panel = makePanel(still: true)
        self.panel = panel
        panel.setFrameOrigin(GuidePanel.outOfSight)
        panel.orderFrontRegardless()
        let until = Date().addingTimeInterval(0.45)
        while Date() < until { RunLoop.main.run(until: Date().addingTimeInterval(0.03)) }
        if let view = panel.contentViewController?.view { panel.setContentSize(view.fittingSize) }
        RunLoop.main.run(until: Date().addingTimeInterval(0.1))
        panel.displayIfNeeded()
        defer { close() }
        guard let frame = panel.contentView?.superview,
              let rep = frame.bitmapImageRepForCachingDisplay(in: frame.bounds) else { return }
        frame.cacheDisplay(in: frame.bounds, to: rep)
        guard let png = rep.representation(using: .png, properties: [:]) else { return }
        try? png.write(to: file)
        print("drew \(file.lastPathComponent)")
        fflush(stdout)
    }

    // MARK: the panel

    private func makePanel(still: Bool = false) -> GuidePanel {
        // (stage 4b) The size the owner reads at is watched, not read once,
        // so Command-plus while the guide is up grows it (cold review L2).
        let view = GuideSized { GuideView(guide: self) }
            .environment(\.stillPicture, still)
            .modifier(DrawnActive(on: still))
            .tint(Theme.blue)
            .mirrorIfAsked()
        let host = NSHostingController(rootView: AnyView(view))
        host.sizingOptions = [.preferredContentSize]
        let panel = GuidePanel(contentRect: NSRect(x: 0, y: 0, width: 420, height: 480),
                               styleMask: [.titled, .closable, .fullSizeContentView, .nonactivatingPanel],
                               backing: .buffered, defer: false)
        panel.offScreen = Self.keptOffScreen
        panel.contentViewController = host
        panel.titleVisibility = .hidden
        panel.titlebarAppearsTransparent = true
        panel.isMovableByWindowBackground = true
        panel.isReleasedWhenClosed = false
        panel.hidesOnDeactivate = false
        panel.becomesKeyOnlyIfNeeded = true
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.title = "Moblee"
        panel.setAccessibilityIdentifier("handover-guide")
        // A picture is drawn light unless asked for dark, as the screens are;
        // a live guide follows the Mac.
        if Practice.args.contains("--dark") { panel.appearance = NSAppearance(named: .darkAqua) }
        else if still { panel.appearance = NSAppearance(named: .aqua) }
        // A small floating panel: the close button only, which is Back to Moblee.
        panel.standardWindowButton(.miniaturizeButton)?.isHidden = true
        panel.standardWindowButton(.zoomButton)?.isHidden = true
        panel.setContentSize(host.view.fittingSize)
        NotificationCenter.default.addObserver(forName: NSWindow.didMoveNotification, object: panel, queue: .main) { _ in
            MainActor.assumeIsolated {
                let g = HandoverGuide.shared
                if !g.placing { g.ownerMovedIt = true }
            }
        }
        // Closing it with its own close button is "Back to Moblee".
        NotificationCenter.default.addObserver(forName: NSWindow.willCloseNotification, object: panel, queue: .main) {
            [weak panel] _ in
            MainActor.assumeIsolated {
                let g = HandoverGuide.shared
                if let panel, g.panel === panel && !g.finished { g.backToMobleesWindow() }
            }
        }
        return panel
    }

    func resize() {
        guard let panel, let view = panel.contentViewController?.view else { return }
        DispatchQueue.main.async {
            MainActor.assumeIsolated {
                panel.setContentSize(view.fittingSize)
                if !self.ownerMovedIt { self.place(force: true) }
            }
        }
    }

    /// Beside the assistant's window, or in the middle of the screen.
    func place(force: Bool = false) {
        guard let panel else { return }
        placing = true
        defer { placing = false }
        if Self.keptOffScreen {
            panel.setFrameOrigin(GuidePanel.outOfSight)
            return
        }
        let beside = practice ? nil : GuidePlacement.windowFrame(ofAppWithBundleID:
            assistant == .chatgpt ? ChatGPTApp.bundleID : Self.claudeBundleID)
        if !force && beside == lastBeside && panel.isVisible { return }
        lastBeside = beside
        let screen = GuidePlacement.screen(containing: beside) ?? NSScreen.main ?? NSScreen.screens.first
        guard let room = screen?.visibleFrame else { return }
        let (frame, spot) = GuidePlacement.place(guide: panel.frame.size, beside: beside, room: room,
                                                 mirrored: Layout.mirrored)
        placed = spot
        panel.setFrame(frame, display: true)
    }
}

/// The guide's window: floats over other apps, never takes Moblee forward, and
/// in a walk or a picture run stays far outside every screen and never key.
final class GuidePanel: NSPanel {
    static let outOfSight = NSPoint(x: -32000, y: -28000)
    var offScreen = false
    override var canBecomeKey: Bool { !offScreen }
    override var canBecomeMain: Bool { false }
    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect {
        offScreen ? frameRect : super.constrainFrameRect(frameRect, to: screen)
    }
}

/// Where the guide goes. Pure sums, apart from reading where the other app's
/// windows are, so a logic check can ask every case.
enum GuidePlacement {
    enum Spot: Equatable { case beside, over, centred }

    static let gap: CGFloat = 12

    /// The guide's frame, given its size, the other app's window (nil: none
    /// found), and the room on that screen (its visible frame). The side the
    /// reading ends at comes first: the right, or the left in a mirrored
    /// layout. With no room either side, the guide sits over the window's own
    /// edge, a little in from it and below its title bar, as drawing A-09 has.
    static func place(guide: CGSize, beside window: CGRect?, room: CGRect, mirrored: Bool) -> (CGRect, Spot) {
        guard let w = window else {
            let x = room.midX - guide.width / 2, y = room.midY - guide.height / 2
            return (CGRect(origin: CGPoint(x: x, y: y), size: guide), .centred)
        }
        // Top edges level, a little below the window's title bar.
        let top = min(w.maxY - 8, room.maxY)
        var y = top - guide.height
        y = max(room.minY, min(y, room.maxY - guide.height))
        let after = w.maxX + gap, before = w.minX - gap - guide.width
        let fitsAfter = after + guide.width <= room.maxX
        let fitsBefore = before >= room.minX
        let x: CGFloat
        let spot: Spot
        switch (mirrored, fitsAfter, fitsBefore) {
        case (false, true, _): x = after; spot = .beside
        case (false, false, true): x = before; spot = .beside
        case (true, _, true): x = before; spot = .beside
        case (true, true, false): x = after; spot = .beside
        default:
            // Over the window, its own edge on the side the reading ends at.
            let inset: CGFloat = 24
            x = mirrored ? max(room.minX, w.minX + inset)
                         : min(room.maxX - guide.width, w.maxX - inset - guide.width)
            spot = .over
        }
        return (CGRect(x: max(room.minX, min(x, room.maxX - guide.width)), y: y,
                       width: guide.width, height: guide.height), spot)
    }

    /// The other app's main window, in the coordinates AppKit uses (from the
    /// bottom left of the main screen): the biggest ordinary window it has on
    /// screen. Only the window's place, size, layer and owner are read, which
    /// the window server gives any app; its title and contents, which need the
    /// Screen Recording permission, are neither asked for nor used.
    static func windowFrame(ofAppWithBundleID id: String) -> CGRect? {
        let pids = Set(NSRunningApplication.runningApplications(withBundleIdentifier: id).map(\.processIdentifier))
        guard !pids.isEmpty,
              let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
                as? [[String: Any]] else { return nil }
        var best: CGRect?
        for info in list {
            guard let pid = info[kCGWindowOwnerPID as String] as? pid_t, pids.contains(pid),
                  (info[kCGWindowLayer as String] as? Int) == 0,
                  let bounds = info[kCGWindowBounds as String] as? NSDictionary,
                  let r = CGRect(dictionaryRepresentation: bounds),
                  r.width > 200, r.height > 150 else { continue }
            if best.map({ r.width * r.height > $0.width * $0.height }) ?? true { best = r }
        }
        guard let top = best, let primary = NSScreen.screens.first else { return nil }
        // The window server counts from the top left of the main screen.
        return CGRect(x: top.minX, y: primary.frame.maxY - top.maxY, width: top.width, height: top.height)
    }

    static func screen(containing r: CGRect?) -> NSScreen? {
        guard let r else { return nil }
        return NSScreen.screens.first { $0.frame.contains(CGPoint(x: r.midX, y: r.midY)) }
    }
}

/// (stage 4b) The guide at the size the owner reads at, now and after any
/// change, the panel resized to fit each time.
struct GuideSized<Content: View>: View {
    @ViewBuilder let content: () -> Content
    @ObservedObject private var textSize = TextSize.shared
    var body: some View {
        content()
            .environment(\.textScale, textSize.step.scale)
            .onChange(of: textSize.step) { _, _ in HandoverGuide.shared.resize() }
    }
}

/// What the guide draws: Moblee and the step count, what Moblee has seen,
/// the step now (its picture, the paid plan where it applies, the way out and
/// Next), and the steps after it.
struct GuideView: View {
    @ObservedObject var guide: HandoverGuide
    @ObservedObject private var speaker = Speaker.shared
    @Environment(\.textScale) private var scale

    var body: some View {
        let steps = guide.steps
        VStack(alignment: .leading, spacing: Room.of(12, scale)) {
            HStack(alignment: .firstTextBaseline, spacing: Room.of(10, scale)) {
                Text("Moblee").words(.title)
                Text("Step \(min(guide.index + 1, steps.count)) of \(steps.count)").words(.body).foregroundStyle(.secondary)
                Spacer(minLength: 0)
                Button(action: { speaker.toggle(HandoverGuide.readId, guide.speech) }) {
                    Label(speaker.speakingId == HandoverGuide.readId ? "Stop reading" : "Read to me",
                          systemImage: speaker.speakingId == HandoverGuide.readId ? "stop.fill" : "speaker.wave.2")
                        .labelStyle(.iconOnly)
                        .words(.title)
                }
                .buttonStyle(.borderless)
                .help("Read the guide aloud")
                .accessibilityIdentifier(HandoverGuide.readId)
            }
            .padding(.top, Room.of(10, scale))
            seen(HandoverGuide.openLine(guide.assistant, open: guide.appOpen, practice: guide.practice),
                 done: guide.appOpen)
            if guide.startedThere { seen("\(HandoverGuide.appName(guide.assistant)) has started in your wiki", done: true) }
            ForEach(Array(steps.enumerated()), id: \.offset) { i, s in
                if i < guide.index { finishedLine(i + 1, s.title) }
            }
            if let s = guide.step { now(s) }
            ForEach(Array(steps.enumerated()), id: \.offset) { i, s in
                if i > guide.index { laterLine(i + 1, s.title) }
            }
        }
        .padding(Room.of(18, scale))
        .frame(width: (400 * min(scale, 1.5)).rounded(), alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)
        .background(Theme.background)
        .accessibilityElement(children: .contain)
    }

    private func seen(_ words: String, done: Bool) -> some View {
        HStack(spacing: Room.of(10, scale)) {
            if done {
                Image(systemName: "checkmark.circle.fill").foregroundStyle(Theme.good)
            } else {
                ProgressView().controlSize(.small)
            }
            Text(words).foregroundStyle(done ? Theme.goodText : .secondary)
        }
        .words(.lead)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("guide-seen")
    }

    private func finishedLine(_ n: Int, _ title: String) -> some View {
        HStack(spacing: Room.of(10, scale)) {
            Image(systemName: "checkmark.circle.fill").foregroundStyle(Theme.good)
            Text(title).foregroundStyle(.secondary)
        }
        .words(.body)
        .accessibilityElement(children: .combine)
    }

    private func laterLine(_ n: Int, _ title: String) -> some View {
        HStack(spacing: Room.of(10, scale)) {
            Text("\(n)")
                .words(.small)
                .frame(width: (26 * scale).rounded(), height: (26 * scale).rounded())
                .overlay(Circle().strokeBorder(Color.secondary.opacity(0.6), lineWidth: 1.5))
            Text(title)
        }
        .words(.body)
        .foregroundStyle(.secondary)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Then step \(n): \(title)")
    }

    @ViewBuilder private func now(_ s: GuideStep) -> some View {
        VStack(alignment: .leading, spacing: Room.of(12, scale)) {
            if guide.helping {
                Text(HandoverGuide.cannotSeeCode).words(.title)
                Text(HandoverGuide.cannotSeeWords).words(.body).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("guide-help")
                // (stage 4b) The owner has just said they cannot follow the
                // steps, so Back to Moblee is the main button now, with the
                // plans page beside it; the steps are the quiet way back.
                buttons(quiet: (HandoverGuide.backToSteps, { guide.backToTheSteps() }),
                        secondary: (HandoverGuide.seePlans, { guide.seeClaudesPlans() }),
                        main: (HandoverGuide.backToMoblee, { guide.backToMobleesWindow() }))
            } else {
                HStack(alignment: .firstTextBaseline, spacing: Room.of(10, scale)) {
                    Text("\(guide.index + 1)")
                        .words(.label)
                        .foregroundStyle(.white)
                        .frame(width: (30 * scale).rounded(), height: (30 * scale).rounded())
                        .background(Circle().fill(Theme.mainFill))
                        .accessibilityHidden(true)
                    Text(OwnWords.asFinderShowsIt(s.title)).words(.headline)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("guide-step")
                }
                Text(s.detail).words(.body).fixedSize(horizontal: false, vertical: true)
                GuidePicture(picture: s.picture)
                if let note = s.note {
                    Label(note, systemImage: "creditcard")
                        .words(.body)
                        .foregroundStyle(Theme.waitingText)
                        .accessibilityIdentifier("guide-note")
                }
                // (0.18.1 words review) Why the last button goes back.
                if guide.isLast, let then = guide.otherLine {
                    Text(then).words(.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("guide-other")
                }
                buttons(quiet: s.cannotSee.map { ($0, { guide.cannotSee() }) }
                            ?? (guide.index == 0 ? (HandoverGuide.backToMoblee, { guide.backToMobleesWindow() }) : nil),
                        secondary: nil,
                        main: (guide.isLast ? guide.lastWord : HandoverGuide.next, { guide.nextStep() }))
            }
        }
        .padding(Room.of(16, scale))
        .background(ContentCard(corner: 14))
    }

    private func buttons(quiet: (String, () -> Void)?, secondary: (String, () -> Void)?,
                         main: (String, () -> Void)) -> some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Room.of(10, scale)) { row(quiet, secondary, main, wide: false) }
            VStack(spacing: Room.of(8, scale)) { row(quiet, secondary, main, wide: true) }
        }
    }

    @ViewBuilder private func row(_ quiet: (String, () -> Void)?, _ secondary: (String, () -> Void)?,
                                  _ main: (String, () -> Void), wide: Bool) -> some View {
        if let quiet {
            // (stage 4b) Escape only where the quiet way simply goes back:
            // never on "I can't see Code", which opens the help.
            MobleeButton(title: quiet.0, kind: .quiet, id: HandoverGuide.quietId,
                         closes: quiet.0 == HandoverGuide.backToMoblee || quiet.0 == HandoverGuide.backToSteps,
                         action: quiet.1)
        }
        if let secondary {
            MobleeButton(title: secondary.0, kind: .secondary, id: "guide-secondary", wide: wide, action: secondary.1)
        }
        if !wide { Spacer(minLength: 0) }
        MobleeButton(title: main.0, kind: .main, id: HandoverGuide.nextId, wide: wide, action: main.1)
            .environment(\.returnHeld, guide.holdingReturn)
    }
}

/// A picture of the control to click, drawn by Moblee: never the other app's
/// own picture, only its words and shape.
struct GuidePicture: View {
    let picture: GuideStep.Picture
    @Environment(\.textScale) private var scale

    var body: some View {
        Group {
            switch picture {
            case .claudeTabs: tabs(["Chat", "Cowork", "Code"], ringed: "Code")
            case .chatgptSwitch: tabs(["Chat", "Work"], ringed: "Work")
            case .chatgptMenu: menuLine
            case .folder(let name):
                // (stage 4b) The path as pieces, its arrow turning with the
                // layout, so a right-to-left reader meets "Wiki" first; the
                // folder's name isolated so it reads the same everywhere.
                HStack(spacing: Room.of(10, scale)) {
                    SymbolTile(symbol: "folder.fill", size: 36)
                    FolderPath(parts: ["Wiki", name]).words(.label)
                }
            case .words(let words):
                // (stage 4b) The other app's own text box and Return key,
                // drawn as that app draws them whichever way Moblee's screens
                // are laid out, as the tab strip is (dark, RTL review M8).
                HStack {
                    Text(words).words(.body)
                    Spacer(minLength: 0)
                    Image(systemName: "return").foregroundStyle(.secondary)
                }
                .padding(Room.of(10, scale))
                .background(RoundedRectangle(cornerRadius: 10, style: .continuous)
                    .strokeBorder(Color.primary.opacity(0.2), lineWidth: 1))
                .environment(\.layoutDirection, .leftToRight)
            }
        }
        .padding(Room.of(12, scale))
        .frame(maxWidth: .infinity)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.primary.opacity(0.07)))
        .accessibilityHidden(true)
    }

    private func tabs(_ names: [String], ringed: String) -> some View {
        HStack(spacing: 2) {
            ForEach(names, id: \.self) { name in
                Text(name)
                    .words(.body)
                    .padding(.horizontal, Room.of(12, scale)).padding(.vertical, Room.of(6, scale))
                    .background(RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .fill(name == ringed ? Theme.card : .clear))
                    .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .strokeBorder(Theme.blue, lineWidth: name == ringed ? 3 : 0))
            }
        }
        .padding(3)
        .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.primary.opacity(0.07)))
        .overlay(alignment: .bottomTrailing) {
            Image(systemName: "cursorarrow").font(.system(size: (20 * scale).rounded()))
                .offset(x: (8 * scale).rounded(), y: (16 * scale).rounded())
        }
        // A picture of the other app's own control, drawn the way that app
        // draws it, whichever way Moblee's own screens are laid out.
        .environment(\.layoutDirection, .leftToRight)
    }

    private var menuLine: some View {
        HStack(spacing: Room.of(8, scale)) {
            Text("File").words(.label)
            Image(systemName: "arrow.right").foregroundStyle(.secondary)
            Text("Open Folder…").words(.body)
                .padding(.horizontal, Room.of(8, scale)).padding(.vertical, Room.of(4, scale))
                .background(RoundedRectangle(cornerRadius: 6, style: .continuous).fill(Theme.blue.opacity(0.18)))
        }
        // (stage 4b) ChatGPT's own menu path, as ChatGPT draws it.
        .environment(\.layoutDirection, .leftToRight)
    }
}

/// (stage 4b) A folder path as Finder shows it: each folder a piece of its
/// own with a direction-aware arrow between, so the path mirrors with the
/// layout; each name isolated (`OwnWords.standingAlone`), so the same folder
/// reads the same in a sentence, a path and the title bar.
struct FolderPath: View {
    let parts: [String]
    @Environment(\.textScale) private var scale
    var body: some View {
        HStack(spacing: Room.of(6, scale)) {
            ForEach(Array(parts.enumerated()), id: \.offset) { i, part in
                if i > 0 { Image(systemName: "chevron.forward").foregroundStyle(.secondary).accessibilityHidden(true) }
                Text(OwnWords.folderAlone(OwnWords.asFinderShowsIt(part)))
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(parts.joined(separator: ", "))
    }
}

/// One numbered card, still used by the home screen's explanations (the home
/// builder's), which are not rebuilt yet. The hand-off itself no longer draws it.
struct HandoffCard: View {
    let number: Int
    let symbol: String
    let title: String
    let detail: String
    var width: CGFloat = 196
    var ownWords: String? = nil

    @ObservedObject private var textSize = TextSize.shared

    /// (v0.9.5) What this card's listen control reads: the card's own title and
    /// detail, cut where the owner's words begin.
    static func speech(title: String, detail: String, ownWords: String?) -> Speech {
        let whole = title + ". " + detail
        guard let ownWords else { return Speech(whole) }
        return Speech.sentence(whole, theirs: ownWords)
    }

    static func listenId(number: Int) -> String { "listen-card-\(number)" }

    var body: some View {
        VStack(spacing: Theme.pt(10)) {
            Text("\(number)")
                .font(Theme.font(17, .bold))
                .foregroundStyle(.white)
                .frame(width: Theme.pt(32), height: Theme.pt(32))
                .background(Circle().fill(Theme.accent))
            Image(systemName: symbol)
                .font(Theme.font(40, .medium, .default))
                .foregroundStyle(Theme.accent)
                .frame(height: Theme.pt(60))
            Text(title)
                .font(Theme.font(18, .semibold))
                .multilineTextAlignment(.center)
                .lineLimit(2).minimumScaleFactor(0.85)
            Text(detail)
                .font(Theme.font(14, .medium))
                .foregroundStyle(Color.primary.opacity(0.8))
                .multilineTextAlignment(.center)
                .lineLimit(3)
                .minimumScaleFactor(0.85)
            Spacer(minLength: Theme.pt(0))
        }
        .padding(.horizontal, Theme.pt(12)).padding(.top, Theme.pt(18)).padding(.bottom, Theme.pt(10))
        .frame(width: Theme.pt(width), height: Theme.pt(236), alignment: .top)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Step \(number). \(title). \(detail)")
        .background(CardBackground())
        .overlay(alignment: .topTrailing) {
            ListenButton(id: Self.listenId(number: number),
                         speech: Self.speech(title: title, detail: detail, ownWords: ownWords),
                         what: title)
                .padding(Theme.pt(8))
        }
    }
}
