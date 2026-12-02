import SwiftUI
import AppKit

/// One thing the Mac needs before the wiki can be built.
struct Need: Identifiable {
    enum Kind { case developerTools, claude, chatgpt, obsidian }
    let kind: Kind
    let symbol: String
    let name: String
    let fixTitle: String
    let optional: Bool
    var id: String { name }

    /// (v0.9.4) What this need's Get button is called: the name the keyboard
    /// ring is recorded under, and the name the self-drive walk finds it by.
    /// Written out rather than made from the name, because the name is words an
    /// owner reads and may be changed.
    var getId: String {
        switch kind {
        case .developerTools: return "get-apple-tools"
        case .claude: return "get-claude"
        case .chatgpt: return "get-chatgpt"
        case .obsidian: return "get-obsidian"
        }
    }
}

@MainActor
final class Checkup: ObservableObject {
    @Published var present: [String: Bool] = [:]
    @Published var asked: Set<String> = []

    /// What this screen is looking for. The check-up before the install looks
    /// for the first three, as it always has; an owner who says there that
    /// they use ChatGPT gets ChatGPT's app in Claude's place; and the question
    /// of which assistant looks only for the chosen assistant's app.
    @Published var kinds: [Need.Kind] = [.developerTools, .claude, .obsidian] {
        didSet { if kinds != oldValue { apply() } }
    }

    var needs: [Need] { kinds.map(Self.need) }

    static func need(_ kind: Need.Kind) -> Need {
        switch kind {
        case .developerTools:
            return Need(kind: .developerTools, symbol: "wrench.and.screwdriver.fill",
                        name: "Apple's tools", fixTitle: "Get", optional: false)
        case .claude:
            return Need(kind: .claude, symbol: "sparkles", name: "Claude", fixTitle: "Get", optional: false)
        case .chatgpt:
            return Need(kind: .chatgpt, symbol: "ellipsis.bubble.fill", name: "ChatGPT", fixTitle: "Get", optional: false)
        case .obsidian:
            return Need(kind: .obsidian, symbol: "books.vertical.fill", name: "Obsidian", fixTitle: "Get", optional: true)
        }
    }

    /// Practice runs can pretend something is missing: `--pretend-missing tools,claude`.
    private let pretendMissing: Set<String> = {
        let args = Practice.args
        guard let i = args.firstIndex(of: "--pretend-missing"), i + 1 < args.count else { return [] }
        return Set(args[i + 1].split(separator: ",").map(String.init))
    }()

    private var timer: Timer?
    private var looking = false

    /// Whether Apple's tools are there, as last found out. Finding out means
    /// running a small program and waiting for it, and waiting on the main
    /// thread while SwiftUI is drawing a screen aborts the app (the crash of
    /// 19 September 2026). So the question is only ever asked in the
    /// background, and the answer is kept here.
    private var toolsInstalled = false

    /// Picture-file drawing has no time to wait for a background answer, so it
    /// finds out once, before any drawing starts, and leaves the answer here.
    static var knownBeforeDrawing: Bool?

    init() {
        // The picture of the older-app case is of a check-up that looks for ChatGPT.
        if Self.pretendOlderChatGPT { kinds = [.developerTools, .chatgpt, .obsidian] }
        if let known = Self.knownBeforeDrawing {
            toolsInstalled = known
            apply()
        }
    }

    var readyToGoOn: Bool {
        needs.filter { !$0.optional }.allSatisfy { present[$0.name] == true }
    }

    func start() {
        timer?.invalidate()
        look()
        timer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.look() }
        }
    }

    func stop() { timer?.invalidate(); timer = nil }

    func look() {
        guard !looking else { return }
        looking = true
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let tools = Checkup.developerToolsInstalled()
            DispatchQueue.main.async {
                MainActor.assumeIsolated {
                    guard let self else { return }
                    self.looking = false
                    self.toolsInstalled = tools
                    self.apply()
                }
            }
        }
    }

    /// When each Get was pressed. If the thing is still missing a while later
    /// (Apple's window was cancelled, there was no internet, the download page
    /// was closed), the Get button comes back, so nobody is left at a dead end.
    private var askedAt: [String: Date] = [:]
    private let patience: TimeInterval = 75

    private func apply() {
        for (name, when) in askedAt where present[name] != true && Date().timeIntervalSince(when) > patience {
            askedAt[name] = nil
            asked.remove(name)
        }
        for need in needs {
            let found = isThere(need.kind)
            if present[need.name] != found {
                withAnimation(.spring(response: 0.4, dampingFraction: 0.7)) {
                    present[need.name] = found
                }
            }
        }
    }

    /// ChatGPT is being looked for, and the ChatGPT app on this Mac is an
    /// older one that has no agent inside it: the screen then says so, since
    /// "ChatGPT is missing" would puzzle an owner who can see it in Applications.
    var chatgptIsOlder: Bool {
        kinds.contains(.chatgpt) && present["ChatGPT"] == false && chatgptState == .older
    }

    /// Picture-file drawing can show the older-app case without one on the Mac.
    static var pretendOlderChatGPT = false

    private var chatgptState: ChatGPTApp.State {
        if Self.pretendOlderChatGPT || pretendMissing.contains("chatgpt-older") { return .older }
        if pretendMissing.contains("chatgpt") { return .missing }
        return ChatGPTApp.state
    }

    private func isThere(_ kind: Need.Kind) -> Bool {
        switch kind {
        case .developerTools:
            return !pretendMissing.contains("tools") && toolsInstalled
        case .claude:
            return !pretendMissing.contains("claude") && Self.appInstalled("com.anthropic.claudefordesktop")
        case .chatgpt:
            return chatgptState == .ready
        case .obsidian:
            return !pretendMissing.contains("obsidian") && Self.appInstalled("md.obsidian")
        }
    }

    /// Which of these apps are not on the Mac, asked at the moment of a tap.
    /// For apps only: whether Apple's tools are there is never asked this way,
    /// because finding that out means waiting for a program.
    func missing(_ apps: [Need.Kind]) -> [Need.Kind] {
        apps.filter { $0 != .developerTools && !isThere($0) }
    }

    func fix(_ need: Need) {
        asked.insert(need.name)
        askedAt[need.name] = Date()
        switch need.kind {
        case .chatgpt:
            NSWorkspace.shared.open(URL(string: "https://chatgpt.com/download")!)
        case .developerTools:
            // Apple's own dialogue does the download; this only asks for it.
            let p = Process()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/xcode-select")
            p.arguments = ["--install"]
            try? p.run()
        case .claude:
            NSWorkspace.shared.open(URL(string: "https://claude.ai/download")!)
        case .obsidian:
            NSWorkspace.shared.open(URL(string: "https://obsidian.md/download")!)
        }
    }

    /// Never call this on the main thread: it waits for a program to finish.
    ///
    /// `xcode-select -p` alone is not enough: after a macOS upgrade it can
    /// still name a tools folder whose programs have gone, and the build would
    /// then stop with no cause given. So the folder it names must really hold
    /// git and python3. The files are looked for directly and never run, since
    /// running the stand-in `/usr/bin/git` on a Mac without the tools pops up
    /// Apple's install window, and this check repeats every few seconds.
    nonisolated static func developerToolsInstalled() -> Bool {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/xcode-select")
        p.arguments = ["-p"]
        let out = Pipe()
        p.standardOutput = out
        p.standardError = Pipe()
        do { try p.run() } catch { return false }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        guard p.terminationStatus == 0,
              let folder = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !folder.isEmpty else { return false }
        let fm = FileManager.default
        return fm.isExecutableFile(atPath: folder + "/usr/bin/git")
            && fm.isExecutableFile(atPath: folder + "/usr/bin/python3")
    }

    static func appInstalled(_ bundleID: String) -> Bool {
        NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundleID) != nil
    }
}


/// The check-up before a wiki is made: what the Mac needs first.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign. Three cards, one for each
/// thing the Mac needs, each with its own Get button saying what it gets
/// ("Get" alone until now) and its state in plain words, Installed or
/// Optional ("Here" and "Can wait" until now). Next is the one filled button,
/// and appears only once the Mac is ready: until then there is nothing to go
/// on to, and a greyed Next said nothing. The switch to the other assistant
/// is a plain button beside it. The way back is the toolbar's.
struct CheckupScreen: View {
    @EnvironmentObject var flow: Flow
    @StateObject private var checkup = Checkup()
    @Environment(\.textScale) private var scale

    static let ready = "Your Mac is ready."
    static let needsThese = "Your Mac needs these first."
    static let sayYes = "Say yes in the window that opened. It takes a few minutes."
    static let switchId = "switch-assistant"
    static let checkAgain = AddMore.lookAgain
    static let checkAgainId = "checkup-check-again"
    static let olderLead = "When you have the newest one, press \(AddMore.lookAgain)."

    static func lead(_ checkup: Checkup) -> String? {
        checkup.chatgptIsOlder && !checkup.readyToGoOn && checkup.asked.isEmpty ? olderLead : nil
    }

    static func sentence(_ checkup: Checkup) -> String {
        if checkup.readyToGoOn { return ready }
        if !checkup.asked.isEmpty { return sayYes }
        return checkup.chatgptIsOlder ? ChatGPTApp.olderSentence : needsThese
    }

    private var buttons: [ScreenButton] {
        var out: [ScreenButton] = []
        if let switchTitle {
            out.append(ScreenButton(id: Self.switchId, title: switchTitle, kind: .secondary, action: switchAssistant))
        }
        // (0.18.0 review) After getting the newest ChatGPT, a way to say so:
        // the screen looks every few seconds, but the owner cannot know that.
        if checkup.chatgptIsOlder && !checkup.readyToGoOn {
            out.append(ScreenButton(id: Self.checkAgainId, title: Self.checkAgain, kind: .secondary) { checkup.look() })
        }
        if checkup.readyToGoOn {
            out.append(ScreenButton(id: "main-button", title: "Next", kind: .main, action: flow.next))
        }
        return out
    }

    private var speech: Speech {
        var said = Speech(Self.sentence(checkup))
        if let lead = Self.lead(checkup) { said = said + Speech(lead) }
        for need in checkup.needs {
            said = said + NeedTile.speech(need, present: checkup.present[need.name],
                                          asked: checkup.asked.contains(need.name))
        }
        let names = buttons.map(\.title)
        if !names.isEmpty {
            said = said + Speech((names.count == 1 ? "Button: " : "Buttons: ") + names.joined(separator: ", and ") + ".")
        }
        return said
    }

    var body: some View {
        MacScreen(headline: Self.sentence(checkup), lead: Self.lead(checkup), speech: speech, buttons: buttons) {
            NeedTiles(checkup: checkup)
                .padding(.horizontal, 28)
        }
        .toolbar {
            ToolbarItem(placement: .navigation) { BackButton { Speaker.shared.stop(); flow.back() } }
        }
        .onAppear {
            if flow.assistant == .chatgpt { checkup.kinds = [.developerTools, .chatgpt, .obsidian] }
            checkup.start()
            lookForAWiki()
        }
        .onChange(of: checkup.readyToGoOn) { _, _ in lookForAWiki() }
        .onDisappear { checkup.stop() }
    }

    /// (next release) Once Apple's tools are here (python3 is one of them), a
    /// wiki already on this Mac is looked for in the background, so that Next
    /// can offer it straight away. Never before: without the tools the Mac's
    /// stand-in python3 opens Apple's install window. In the background, by
    /// the pack's own script, and never while the screen is being drawn.
    private func lookForAWiki() {
        guard checkup.readyToGoOn, flow.resumePlace == nil, !flow.adopt.answered else { return }
        flow.adopt.find(home: flow.home, pack: flow.bundledPack, except: nil)
    }

    /// The question of which assistant comes after this screen, and this screen
    /// asks for Claude's app. An owner who uses ChatGPT alone, and has no
    /// Claude, would be stopped here for an app they will never use; so when
    /// Claude is the thing missing, they can say so, and ChatGPT's app is
    /// looked for in its place. The question screen then shows their answer
    /// already chosen.
    private var lookingForChatGPT: Bool { checkup.kinds.contains(.chatgpt) }

    private var switchTitle: String? {
        if lookingForChatGPT { return "I use Claude" }
        return checkup.present["Claude"] == false ? "I use ChatGPT" : nil
    }

    private func switchAssistant() {
        if lookingForChatGPT {
            flow.assistant = .claude
            checkup.kinds = [.developerTools, .claude, .obsidian]
        } else {
            flow.assistant = .chatgpt
            checkup.kinds = [.developerTools, .chatgpt, .obsidian]
        }
    }
}

/// The cards side by side, or one row each when the words have grown past
/// what three columns can hold. Also used by the question of which assistant.
struct NeedTiles: View {
    @ObservedObject var checkup: Checkup
    @Environment(\.textScale) private var scale

    /// The need whose Get is the screen's main button: the first one the Mac
    /// still lacks and has not been asked for, until the Mac is ready, when
    /// Next is. An optional one (Obsidian) is never the main button.
    static func mainNeed(_ checkup: Checkup) -> Need? {
        guard !checkup.readyToGoOn else { return nil }
        return checkup.needs.first {
            !$0.optional && checkup.present[$0.name] != true && !checkup.asked.contains($0.name)
        }
    }

    private func tiles(row: Bool) -> some View {
        ForEach(checkup.needs) { need in
            NeedTile(need: need, present: checkup.present[need.name],
                     asked: checkup.asked.contains(need.name), fix: { checkup.fix(need) }, row: row,
                     main: need.id == Self.mainNeed(checkup)?.id)
        }
    }

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .top, spacing: Room.of(16, scale)) { tiles(row: false) }
                .fixedSize(horizontal: false, vertical: true)
            VStack(spacing: Room.of(10, scale)) { tiles(row: true) }.frame(maxWidth: 560 * scale)
        }
    }
}

/// One thing the Mac needs, on a card: its picture, its name, where it has got
/// to, and its own Get button.
struct NeedTile: View {
    let need: Need
    let present: Bool?
    let asked: Bool
    let fix: () -> Void
    /// (0.18.0) One row across, for the biggest words.
    var row = false
    /// (0.18.0) This card's Get is the screen's main button: the first thing
    /// the Mac still needs, as the top suggestion's Add is on the home screen.
    var main = false

    @Environment(\.textScale) private var scale
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// (0.18.0) "Get" alone until now, which did not say what it gets.
    static func getTitle(_ need: Need) -> String { "Get \(need.name)" }
    static let installed = "Installed"
    static let optional = "Optional"
    static let downloading = "Downloading…"

    private var colour: Color { present == true ? Theme.goodText : Theme.blue }

    @ViewBuilder private var state: some View {
        if present == true {
            Label(Self.installed, systemImage: "checkmark.circle.fill")
                .words(.label)
                .foregroundStyle(Theme.goodText)
        } else if asked {
            HStack(spacing: Room.of(6, scale)) {
                ProgressView().controlSize(.small)
                Text(Self.downloading).words(.label).foregroundStyle(Theme.waitingText)
            }
        } else {
            MobleeButton(title: Self.getTitle(need), symbol: "arrow.down.circle", kind: main ? .main : .secondary,
                         id: need.getId, action: fix)
        }
    }

    var body: some View {
        Group {
            if row {
                HStack(spacing: Room.of(14, scale)) {
                    SymbolTile(symbol: need.symbol, colour: colour, size: 44)
                    VStack(alignment: .leading, spacing: Room.of(2, scale)) {
                        Text(need.name).words(.title)
                        if need.optional { Text(Self.optional).words(.small).foregroundStyle(.secondary) }
                    }
                    Spacer(minLength: Room.of(8, scale))
                    state
                }
                .padding(Room.of(14, scale))
                .frame(maxWidth: .infinity)
            } else {
                VStack(spacing: Room.of(10, scale)) {
                    SymbolTile(symbol: need.symbol, colour: colour, size: 56)
                    Text(need.name).words(.title).multilineTextAlignment(.center)
                    Text(need.optional ? Self.optional : " ").words(.small).foregroundStyle(.secondary)
                    Spacer(minLength: 0)
                    state
                }
                .padding(Room.of(16, scale))
                .frame(width: 190 * scale)
                .frame(minHeight: 210 * scale, maxHeight: .infinity)
            }
        }
        .background(ContentCard())
        .accessibilityElement(children: .contain)
        .accessibilityLabel(need.name + (need.optional ? ", optional" : ""))
        .accessibilityValue(present == true ? "installed" : (asked ? "downloading" : "missing"))
        .accessibilityIdentifier("need-" + need.getId)
    }

    /// What the card says: what it is, whether it can wait, and where it has got
    /// to. Static, so a check can ask it of a real need. (v0.9.5)
    static func speech(_ need: Need, present: Bool?, asked: Bool) -> Speech {
        let state = present == true ? "\(installed)."
            : (asked ? "Downloading." : "Not on this Mac yet. Press \(getTitle(need)).")
        return Speech(need.name + ". " + (need.optional ? "\(optional). " : "") + state)
    }
}
