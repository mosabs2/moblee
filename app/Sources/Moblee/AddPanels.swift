import SwiftUI
import AppKit

/// (0.18.0, the Mac redesign, drawings A-05 to A-08) The one way anything is
/// added, the same four moments for every item (review 2, "one add flow"):
///
/// **Before** (A-05). A sheet: the name, one line on what it does, how long it
/// takes, the room it takes, whether it can cost money, and what the owner will
/// have to do, in words. Not now and Add. An item that adds itself, small and
/// free, skips it, so its Add is one press; its row's name still opens it, to
/// read. A skill Claude wrote always shows it, since reading it is the point.
///
/// **Adding** (A-06). No sheet: the card or row shows it, and the sidebar says
/// how many are being added, so the owner can carry on.
///
/// **Your turn** (A-07). When something has to be done outside Moblee, the
/// sheet comes back with "Waiting for you", at most three numbered steps naming
/// the other place, and one button that opens it. This replaces the Terminal's
/// three cards, Google's three cards, the sidebar's three cards and
/// dictation's six, each of which was a screen of its own until now.
///
/// **Added** (A-08). When Moblee sees for itself that something handed to the
/// black window is in place, a large tick and "Added"; OK only closes it.
///
/// The app shows what the pack's scripts do and changes nothing about how they
/// do it: an item the pack adds in a Terminal window still opens one, and an
/// item finished inside Claude is still finished by the owner's word.
@MainActor
enum AddPanel {
    struct Step: Equatable {
        let symbol: String
        let title: String
        let detail: String
    }

    static let notNow = "Not now"
    /// Return and the keypad's Enter, by key code.
    static let returnKeys: Set<UInt16> = [36, 76]
    /// (stage 4c, screens M10) The prices page of a paid service an item
    /// needs, where it says to see the prices first; nothing is bought here.
    static func pricesPage(_ tile: HomeModel.Tile) -> URL? {
        tile.key == "generation" ? URL(string: "https://elevenlabs.io/pricing") : nil
    }
    static let seePrices = "See the prices"
    static let seePricesId = "panel-see-prices"
    static let add = "Add"
    static let addSkill = "Add this skill"
    static let ok = "OK"
    static let waitingForYou = "Waiting for you"

    /// The names the walk, the keyboard and the tests find the panel's
    /// controls by. The panel is a window of its own, so its main button is
    /// named apart from the screen's underneath it.
    static let mainId = "panel-main"
    static let quietId = "panel-quiet"
    static let readId = "panel-read-aloud"
    /// The panel's sentence, found by the walk's `.screen` as every screen's is.
    static let headlineId = "headline"

    // MARK: the black window's three steps

    /// What the black window asks of the owner, in the same words the three
    /// Terminal cards used (v0.9.4), now three numbered lines on one panel.
    static let terminalSteps: [Step] = [
        Step(symbol: "terminal", title: "It types for itself", detail: "Press Return if it asks you to"),
        Step(symbol: "key", title: "Your Mac password", detail: "Nothing shows as you type. That is normal."),
        Step(symbol: "clock", title: "Wait", detail: "Downloads take a while. Then close it."),
    ]

    /// The pictures on the pack's three steps for something done inside
    /// Claude: a connector's page, its name and a question to ask; or, for
    /// something said in Claude's Code tab, the app's window, the words and the pin.
    static func cardSymbols(_ how: HomeModel.How) -> [String] {
        how == .say ? ["macwindow", "text.bubble", "pin"] : ["gearshape", "link", "text.bubble"]
    }

    /// The app an item puts on the Mac, when its name says so in brackets
    /// ("Talk instead of typing (Handy)"), for "three things in Handy".
    static func otherApp(_ tile: HomeModel.Tile) -> String? {
        guard tile.title.hasSuffix(")"), let open = tile.title.lastIndex(of: "(") else { return nil }
        let name = tile.title[tile.title.index(after: open)..<tile.title.index(before: tile.title.endIndex)]
            .trimmingCharacters(in: .whitespaces)
        return name.isEmpty || name.contains(" ") ? nil : name
    }

    /// The first sentence of the pack's line on what an item does: the one
    /// line under the panel's name (drawing A-05).
    static func firstSentence(_ words: String) -> String {
        guard let end = words.range(of: ". ") else { return words }
        return String(words[..<end.lowerBound]) + "."
    }

    /// The name of the item without the bracket, for sentences.
    static func shortTitle(_ tile: HomeModel.Tile) -> String {
        guard otherApp(tile) != nil, let open = tile.title.lastIndex(of: "(") else { return tile.title }
        return tile.title[..<open].trimmingCharacters(in: .whitespaces)
    }

    // MARK: Before

    /// What the owner will have to do, in one line (review 2's five answers).
    static func needs(_ tile: HomeModel.Tile) -> String {
        switch (tile.kind, tile.how) {
        case (.skill, _), (.job, _), (_, .silent), (_, .hidden): return "Nothing. Moblee adds it by itself."
        case (_, .handoff):
            // (stage 3) Moblee puts it on the Mac; what is left is the owner's,
            // in the pack's own words.
            if let app = otherApp(tile) { return "Three things in another app, called \(app)" }
            if !tile.signin.isEmpty { return sentenceCase(tile.signin) }
            return "A few steps of yours, outside Moblee"
        case (_, .terminal):
            if !tile.ownerSteps.isEmpty {
                if let app = otherApp(tile) { return "Three things in another app, called \(app)" }
                return "Three things in the app it puts on your Mac"
            }
            return "Watch a black window, and type your Mac password if it asks"
        case (_, .clicks): return "Sign in, in your browser"
        case (_, .say): return "Say a few words to Claude"
        }
    }

    /// The numbered lines under it, where the owner does things in another
    /// app or in Claude. The black window's own three are left to Your turn.
    static func needsList(_ tile: HomeModel.Tile) -> [String] {
        if tile.how == .terminal && tile.ownerSteps.isEmpty { return [] }
        return yourTurnSteps(tile).map(\.title)
    }

    /// A line of plain words, under the facts: what Moblee does and does not touch.
    /// "Get the ntfy app…" as a sentence: a capital first and a full stop.
    static func sentenceCase(_ s: String) -> String {
        guard let first = s.first else { return s }
        let body = first.uppercased() + s.dropFirst()
        return body.hasSuffix(".") ? body : body + "."
    }

    static func reassurance(_ tile: HomeModel.Tile) -> String {
        switch tile.how {
        case .terminal: return "Moblee opens the black window for you. Nothing you have is deleted."
        case .handoff: return "Moblee puts it on your Mac by itself, with no black window. Nothing you have is deleted."
        case .clicks, .say: return "Moblee opens the place for you. Nothing you have is changed."
        default: return "Nothing you have is changed or deleted."
        }
    }

    /// "About 4 minutes", from the pack's own minutes.
    static func minutesWords(_ facts: HomeModel.Facts) -> String {
        let n = Int(facts.minutes.filter(\.isNumber)) ?? 1
        return n == 1 ? "About 1 minute" : "About \(n) minutes"
    }

    struct Fact: Equatable {
        let symbol: String
        let label: String
        let value: String
        /// A quieter line under the value.
        var sub: String? = nil
        var lines: [String] = []
        var warn = false
    }

    /// The rows of the Before panel, from the pack's own facts: drawing A-05's
    /// three, with the room it takes under how long it takes (review 2 asks
    /// for all of time, room and cost).
    /// (0.18.0 review) The room it takes. Where one of the owner's own steps
    /// names a download of its own ("About 730 MB for English", Handy's
    /// speech model), the whole is said in the same round figures and that
    /// part named inside it, so "776 MB" here and "About 730 MB" on the step
    /// no longer look like two answers to one question.
    static func sizeLine(_ tile: HomeModel.Tile, _ size: String) -> String {
        let whole = size.hasSuffix(" MB") ? Int(size.dropLast(3)) : nil
        let part = tile.ownerSteps.lazy.compactMap { step -> Int? in
            guard step.count > 1, let r = step[1].range(of: #"About (\d+) MB"#, options: .regularExpression) else { return nil }
            return Int(step[1][r].dropFirst(6).dropLast(3))
        }.first
        guard let whole, let part, part < whole else { return "\(size) on your Mac" }
        let round = Int((Double(whole) / 10).rounded()) * 10
        return "About \(round) MB on your Mac, most of it the speech model (about \(part) MB)"
    }

    static func facts(_ tile: HomeModel.Tile, _ facts: HomeModel.Facts?) -> [Fact] {
        var out: [Fact] = []
        if let facts {
            out.append(Fact(symbol: "clock", label: "How long", value: minutesWords(facts),
                            sub: facts.size.map { sizeLine(tile, $0) }))
            out.append(Fact(symbol: "creditcard", label: "What it costs",
                            value: facts.paid ? "Can cost money" : "Free", warn: facts.paid))
        }
        out.append(Fact(symbol: "list.bullet", label: "What you will need to do", value: needs(tile),
                        sub: tile.notice.isEmpty || tile.again ? nil : tile.notice, lines: needsList(tile)))
        return out
    }

    static func beforeSpeech(_ tile: HomeModel.Tile, _ f: HomeModel.Facts?, what: String) -> Speech {
        if tile.kind == .skill {
            return Speech.sentence("\(tile.key). \(skillLead). " + preview(tile), theirs: tile.key)
                + Speech("Buttons: \(notNow), \(addSkill).")
        }
        var said = "\(tile.title). \(what)"
        for fact in facts(tile, f) {
            said += " \(fact.label): \(sentenceCase(fact.value))" + (fact.sub.map { " " + sentenceCase($0) } ?? "")
            for (i, line) in fact.lines.enumerated() { said += " \(i + 1). \(line)." }
        }
        said += " \(reassurance(tile)) Buttons: \(notNow), \(add)."
        return Speech(said)
    }

    // MARK: a skill Claude wrote

    static let skillLead = "Claude wrote this skill for you. Claude will use it whenever you talk to it on this Mac."

    /// (stage 4b, screens M14) The two parts of what the card shows: Moblee's
    /// own headings, in sentence case and with no file names, and under each
    /// the skill's own words. Drawn as separate pieces so the headings follow
    /// the layout and the file's words are never mistaken for Moblee's.
    static func previewParts(_ tile: HomeModel.Tile) -> [(heading: String, words: String)] {
        let files = tile.files.count > 1 ? " (in \(tile.files.count) files)" : ""
        return [("What it says it does", tile.detail.isEmpty ? "It does not say." : tile.detail),
                ("Everything Claude would be told" + files,
                 tile.body.isEmpty ? "Nothing more than the line above." : tile.body)]
    }

    /// The whole of what the card shows, in one place, so that what is drawn
    /// and what is read cannot drift apart. (v0.9.5)
    static func preview(_ tile: HomeModel.Tile) -> String {
        previewParts(tile).map { "\($0.heading).\n\($0.words)" }.joined(separator: "\n\n")
    }

    static func skillSpeech(_ tile: HomeModel.Tile) -> Speech {
        Speech.sentence(tile.key + ". " + preview(tile), theirs: tile.key)
    }

    // MARK: Your turn

    static func ownSteps(_ tile: HomeModel.Tile) -> [Step] {
        tile.ownerSteps.map { Step(symbol: $0.count > 2 ? $0[2].replacingOccurrences(of: ".fill", with: "") : "hand.tap",
                                   title: $0[0], detail: $0[1]) }
    }

    static func yourTurnSteps(_ tile: HomeModel.Tile) -> [Step] {
        switch tile.how {
        case .handoff:
            return ownSteps(tile)
        case .terminal:
            if !tile.ownerSteps.isEmpty { return ownSteps(tile) }
            return terminalSteps
        case .clicks, .say:
            let symbols = cardSymbols(tile.how)
            if tile.steps.count == 3 {
                return (0..<3).map { Step(symbol: symbols[$0], title: tile.steps[$0][0], detail: tile.steps[$0][1]) }
            }
            // Review 2: the fallback named the item by its internal key
            // ("Connect generation"); it is named by its title now.
            let name = tile.kind == .connection ? tile.key : (otherApp(tile) ?? shortTitle(tile))
            return [
                // (0.18.0 review) Plain words for a page that has moved.
                Step(symbol: symbols[0], title: "Open Claude's Connectors page",
                     detail: "Moblee opens it in your browser. If the page says it has moved, click Customise, then Connectors"),
                Step(symbol: symbols[1], title: "Connect \(name)",
                     detail: tile.paid ? "Press Connect and sign in. Paying is your choice" : "Find it, press Connect, sign in with your own account"),
                Step(symbol: symbols[2], title: "Check it worked", detail: "Ask Claude to use it. If it answers, it is connected"),
            ]
        default:
            return []
        }
    }

    static func yourTurnTitle(_ tile: HomeModel.Tile) -> String {
        switch tile.how {
        case .handoff:
            switch tile.openWord {
            case "chrome": return "Your turn: in Chrome"
            case "github": return "Your turn: on GitHub's page"
            case "test": return "Your turn: on your phone"
            default:
                if let app = otherApp(tile) { return "Your turn: three things in \(app)" }
                return "Your turn"
            }
        case .terminal:
            if !tile.ownerSteps.isEmpty { return "Your turn: three things in \(otherApp(tile) ?? "the new app")" }
            return "Your turn: a black window"
        case .say: return "Your turn: say it to Claude"
        default: return "Your turn: three things in Claude"
        }
    }

    static func yourTurnLead(_ tile: HomeModel.Tile) -> String {
        switch tile.how {
        case .handoff:
            if !tile.turnLead.isEmpty { return tile.turnLead }
            return "Moblee has put it on your Mac. What is left is yours, outside Moblee."
        case .terminal:
            if !tile.ownerSteps.isEmpty {
                let app = otherApp(tile) ?? "the new app"
                return "A black window puts \(app) on your Mac. Leave it open. Then \(app) needs you to say yes three times."
            }
            return "A black window opens and types for itself. Follow it, then come back."
        case .say: return "The Claude app opens. Do these three there, then come back."
        default: return "Your browser opens. Do these three there, then come back."
        }
    }

    /// The one button that opens the place.
    static func openTitle(_ tile: HomeModel.Tile) -> String {
        switch tile.how {
        case .terminal: return "Open the black window"
        case .say: return "Open Claude"
        case .handoff:
            switch tile.openWord {
            case "chrome": return "Open Chrome"
            case "github": return "Open GitHub"
            case "test": return sendTest
            default: return "Open \(otherApp(tile) ?? "it")"
            }
        default: return "Open the Connectors page"
        }
    }

    /// The picture after the one button's words: out to another place, or,
    /// for Send a test, a line sent to the phone.
    static func openSymbol(_ tile: HomeModel.Tile) -> String {
        tile.how == .handoff && tile.openWord == "test" ? "paperplane" : "arrow.up.forward"
    }

    /// Under the steps: how the owner says it is done, or that Moblee will see.
    static func yourTurnFoot(_ tile: HomeModel.Tile) -> String {
        if tile.how == .handoff && tile.openWord == "test" {
            return "When the test reaches your phone, alerts work. Moblee ticks it off once the test is sent."
        }
        // (stage 4c, screens M11) What comes later ("type /chrome…") is no
        // longer tucked in here behind the reassurance, a fourth step nobody
        // counted: the Added panel says it, with its own button.
        return tile.how.ownerFinishes
            ? "Moblee cannot see inside Claude. When it works, press \(RequestTile.doneWord) on its card."
            : "Moblee sees by itself when it is in place, and ticks it off."
    }

    // MARK: (stage 3) the code to carry across

    static let sendTest = "Send a test"
    /// (stage 4b) Stop, on Your turn, while the run still waits.
    static let stopId = "panel-stop"
    static func stopTitle(_ tile: HomeModel.Tile) -> String {
        tile.key == "github" ? "Stop the sign-in" : "Stop"
    }
    static let copy = "Copy"
    static let copyId = "panel-copy"
    static let codeId = "panel-code"
    static let noteId = "panel-note"
    static let restartId = "panel-restart"
    static let restartButton = "Quit and reopen Claude"
    static let copiedNote = "Copied. Paste it where the steps say; Moblee takes it off the clipboard after a minute."
    static let handyUnsignedNote = "This copy of Handy is no longer signed by its maker, so Moblee did not open it. Nothing was removed."
    /// (security read L3) What Read to me says in the code's place: the code
    /// is never spoken, so it cannot be overheard.
    static let codeNotSpoken = "is on the screen. Read to me does not say it aloud."
    static let sendingNote = "Sending a test…"
    static let notSentNote = "The test could not be sent just now. Check the internet, then press Send a test again."

    /// What the code is called above it.
    static func codeLabel(_ tile: HomeModel.Tile) -> String {
        tile.openWord == "github" ? "GitHub's code" : "Your code"
    }

    /// Why showing the code is safe, under it, in a line the owner can read.
    static func codeLine(_ tile: HomeModel.Tile) -> String {
        tile.openWord == "github"
            ? "It lets nobody in until you, signed in to GitHub, press Authorize."
            : "Keep it to yourself: anyone who has it can read your alerts."
    }

    /// The code read aloud a character at a time, so that it can be typed.
    static func spelled(_ code: String) -> String {
        code.map { $0 == "-" ? "dash" : String($0) }.joined(separator: " ")
    }

    /// `stopShown`: (0.18.1, review part 2 no. 8) the screen shows Stop beside
    /// Open while the run still waits, so Read to me names it too.
    static func yourTurnSpeech(_ tile: HomeModel.Tile) -> Speech { yourTurnSpeech(tile, stopShown: false) }

    static func yourTurnSpeech(_ tile: HomeModel.Tile, stopShown: Bool) -> Speech {
        var said = "\(waitingForYou). \(yourTurnTitle(tile)). \(yourTurnLead(tile))"
        if !tile.carry.isEmpty { said += " \(codeLabel(tile)) \(codeNotSpoken)" }
        for (i, s) in yourTurnSteps(tile).enumerated() { said += " \(i + 1). \(s.title). \(s.detail)." }
        if !tile.turnNote.isEmpty { said += " \(tile.turnNote)" }
        let buttons = (tile.carry.isEmpty ? [] : [copy]) + [notNow] + (stopShown ? [stopTitle(tile)] : []) + [openTitle(tile)]
        said += " \(yourTurnFoot(tile)) Buttons: \(buttons.joined(separator: ", "))."
        return Speech(said)
    }

    // MARK: Added

    static func addedLead(_ tile: HomeModel.Tile) -> String {
        if !tile.addedNote.isEmpty { return tile.addedNote }
        return "\(shortTitle(tile)) is ready. Moblee checked it on this Mac."
    }

    static let restartLine = "Quit Claude and open it again, so it sees it."

    /// (stage 4) Said beside Quit and reopen Claude: quitting would cut off a
    /// conversation in progress.
    static let quitWarning = "This closes Claude's window. A reply still being written will stop."
    /// (stage 4c, cold review N2) Added's main button, on Return, which only
    /// closes the panel, in both of its forms.
    static let done = "Done"

    /// (stage 4c, screens M11) A step the pack says comes later, in Claude
    /// (Chrome's "type /chrome…"), said on Added, where it is next, as a step
    /// of its own with a button: the command copied, and Claude opened.
    static func laterLine(_ tile: HomeModel.Tile) -> String? {
        tile.how == .handoff && !tile.turnThen.isEmpty ? "One more step: " + tile.turnThen : nil
    }
    /// The slash command in that step, if it has one ("/chrome").
    static func laterCommand(_ tile: HomeModel.Tile) -> String? {
        tile.turnThen.split(separator: " ").map(String.init)
            .first { $0.hasPrefix("/") && $0.count > 1 && $0.dropFirst().allSatisfy(\.isLetter) }
    }
    static func laterTitle(_ tile: HomeModel.Tile) -> String {
        laterCommand(tile).map { "Copy \($0) and open Claude" } ?? "Open Claude"
    }
    static let laterId = "panel-later"

    static func addedSpeech(_ tile: HomeModel.Tile) -> Speech {
        // (stage 4b, screens M11) One form, said as it is drawn.
        let later = laterLine(tile).map { " " + $0 } ?? ""
        let laterButton = laterLine(tile) == nil ? [] : [laterTitle(tile)]
        if tile.restart {
            let buttons = laterButton + [restartButton, done]
            return Speech("Added. \(addedLead(tile))\(later) \(restartLine) \(quitWarning) Buttons: \(buttons.joined(separator: ", ")).")
        }
        if !laterButton.isEmpty {
            return Speech("Added. \(addedLead(tile))\(later) Buttons: \((laterButton + [done]).joined(separator: ", ")).")
        }
        return Speech("Added. \(addedLead(tile)) Button: \(done).")
    }
}

// MARK: - Showing the panel

extension View {
    /// The add panel, over whatever screen the owner pressed Add on: a real
    /// sheet in the window, and in a picture file the same panel drawn over the
    /// screen, since a sheet is a window of its own that a picture of the
    /// window cannot hold.
    func addPanels(_ home: HomeModel) -> some View { modifier(AddPanelHost(home: home)) }
}

private struct AddPanelHost: ViewModifier {
    @ObservedObject var home: HomeModel
    @Environment(\.stillPicture) private var still
    @Environment(\.textScale) private var scale
    @Environment(\.layoutDirection) private var direction
    @Environment(\.colorScheme) private var scheme

    /// The height of the screen the panel is over, so the panel never runs past it.
    @State private var room: CGFloat = 640

    /// Drawn inside the window rather than as a sheet: in a picture file, and
    /// in the self-drive walk. A sheet is a window of its own, and AppKit
    /// brings a sheet onto a screen when its window is off every screen,
    /// pulling the window with it: tried on 1 December 2026, the walk's
    /// window came to rest on the screen's left edge. The walk's window must
    /// never be seen, so there the panel is the same view over the screen,
    /// with the screen beneath it switched off, as a sheet makes it.
    private var inWindow: Bool { still || SelfDrive.offScreen }

    @ViewBuilder func body(content: Content) -> some View {
        if inWindow {
            content
                .disabled(home.explaining != nil && !still)
                .overlay {
                if home.explaining != nil {
                    GeometryReader { g in
                    ZStack {
                        // (stage 4b) In dark mode the dimming is stronger and the
                        // panel stands a step above the window, so nothing
                        // behind it competes with it (dark review M4, L15).
                        Color.black.opacity(scheme == .dark ? 0.55 : 0.22).ignoresSafeArea()
                        AddPanelView(maxHeight: g.size.height - 24)
                            .background(RoundedRectangle(cornerRadius: 22, style: .continuous)
                                .fill(Theme.sheet))
                            .overlay(RoundedRectangle(cornerRadius: 22, style: .continuous)
                                .strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
                            .clipShape(RoundedRectangle(cornerRadius: 22, style: .continuous))
                            .shadow(color: .black.opacity(0.25), radius: 24, y: 8)
                    }
                    .frame(width: g.size.width, height: g.size.height)
                    }
                }
            }
        } else {
            content
                .background(GeometryReader { g in
                    Color.clear
                        .onAppear { room = g.size.height }
                        .onChange(of: g.size.height) { _, h in room = h }
                })
                .sheet(isPresented: Binding(get: { home.explaining != nil },
                                            set: { if !$0 { home.closePanel() } })) {
                AddPanelView(maxHeight: max(300, room - 40))
                    .environmentObject(home)
                    .environment(\.textScale, scale)
                    .environment(\.layoutDirection, direction)
                    .tint(Theme.blue)
                    .presentationBackground(Theme.sheet)
            }
        }
    }
}

/// The panel itself, in each of its three moments.
struct AddPanelView: View {
    /// The most room the panel may take: the window's own height, less a
    /// margin, so a sheet never runs past the window it belongs to.
    var maxHeight: CGFloat = 640

    @EnvironmentObject var home: HomeModel
    @Environment(\.textScale) private var scale
    @Environment(\.stillPicture) private var still
    @ObservedObject private var speaker = Speaker.shared

    /// (stage 4) The words' own height and the button bar's, as last drawn.
    @State private var wordsHeight: CGFloat = 0
    @State private var footHeight: CGFloat = 0
    /// (stage 4b, cold review M5) Return held off for half a second after the
    /// panel changes stage, so a double Return or a held key on Before's Add
    /// cannot carry on into Your turn's Open, past its words.
    @State private var holdingReturn = false
    @State private var holdCount = 0
    @State private var repeatMonitor: Any?
    @State private var wordsFootAt: CGFloat = 0

    /// The room left for the words above the button bar.
    private var wordsRoom: CGFloat { max(120, maxHeight - footHeight) }
    /// The words outgrow the room (the larger sizes, or a short screen).
    private var scrolls: Bool { wordsHeight > 0 && wordsHeight > wordsRoom + 0.5 }
    /// The words' room less the line the "more below" mark keeps while they scroll.
    private var wordsSeen: CGFloat { wordsRoom - (scrolls ? MoreBelow.room(scale) : 0) }

    var body: some View {
        Group {
            if let tile = home.explaining {
                VStack(spacing: 0) {
                    // (stage 4) The words are measured, and the panel asks the
                    // window for their whole height (`RootContent.withPanel`):
                    // at the normal size they fit with nothing scrolled and
                    // nothing under the buttons. Where they still cannot (the
                    // larger sizes, a short screen) they scroll, and the bar
                    // of buttons stays fixed below them, with a line between.
                    // Until stage 4 a ViewThatFits chose, and a panel taller
                    // than the window clipped its last line under the buttons.
                    ScrollView(.vertical) {
                        panel(tile)
                            .padding([.horizontal, .top], Room.of(24, scale))
                            // (stage 4b) A whole line's room under the last
                            // words, so none is ever sliced by the bar below.
                            .padding(.bottom, Room.of(scrolls ? 20 : 4, scale))
                            .background(GeometryReader { g in
                                Color.clear
                                    .onAppear { measuredWords(g.size.height); wordsFootAt = g.frame(in: .named("panel-words")).maxY }
                                    .onChange(of: g.size.height) { _, h in measuredWords(h) }
                                    .onChange(of: g.frame(in: .named("panel-words")).maxY) { _, y in wordsFootAt = y }
                            })
                    }
                    .coordinateSpace(name: "panel-words")
                    .scrollBounceBehavior(.basedOnSize)
                    .frame(height: wordsHeight > 0 ? min(wordsHeight, wordsSeen) : nil)
                    // (stage 4b) A short fade above the bar where the words go
                    // on below it: the sign that they scroll (dark review M11).
                    .overlay(alignment: .bottom) {
                        if scrolls {
                            LinearGradient(colors: [Theme.sheet.opacity(0), Theme.sheet],
                                           startPoint: .top, endPoint: .bottom)
                                .frame(height: Room.of(28, scale))
                                .allowsHitTesting(false)
                                .accessibilityHidden(true)
                        }
                    }
                    // (stage 4c, dark review M11) The "more below" mark, as on
                    // the screens, until the last words are in view (19z3).
                    // (0.18.0 review) On a line of its own, never over words.
                    if scrolls { MoreBelow(shown: wordsFootAt > wordsSeen + 6).background(Theme.sheet) }
                    if scrolls { Divider() }
                    footer(tile)
                        .environment(\.returnHeld, holdingReturn)
                        .padding(.horizontal, Room.of(24, scale))
                        .padding(.top, Room.of(scrolls ? 12 : 16, scale))
                        .padding(.bottom, Room.of(22, scale))
                        .background(GeometryReader { g in
                            Color.clear
                                .onAppear { measuredFoot(g.size.height) }
                                .onChange(of: g.size.height) { _, h in measuredFoot(h) }
                        })
                }
            }
        }
        // As wide as drawing A-05's panel, growing with the words up to what
        // a window at the biggest size can hold.
        .frame(width: min(470 * scale, 720))
        .frame(maxHeight: maxHeight)
        .onDisappear {
            if speaker.speakingId == AddPanel.readId { speaker.stop() }
            home.panelNeeds = 0
        }
        // And as it opens: a Return that opened Before from the home screen
        // must not, held down, press Add on it.
        .onAppear { holdReturn(); swallowRepeats(true) }
        .onDisappear { swallowRepeats(false) }
        .onChange(of: home.addStage) { _, _ in holdReturn() }
        // (stage 4b, cold review L1) Escape closes Added, as Done does.
        // (stage 4c) In both its forms: Quit and reopen Claude is never on a key.
        .background {
            if home.addStage == .added && !still {
                Button("", action: { home.closePanel() })
                    .keyboardShortcut(.cancelAction)
                    .frame(width: 0, height: 0).opacity(0)
                    .accessibilityHidden(true)
            }
        }
    }

    /// (stage 4c, cold review N5) While a panel is up, a Return held down
    /// presses nothing more: its repeats are let go of in this window. A key
    /// held on the home screen opens Before, and its repeats arriving after
    /// the half-second hold would otherwise press Add.
    private func swallowRepeats(_ on: Bool) {
        if let monitor = repeatMonitor { NSEvent.removeMonitor(monitor); repeatMonitor = nil }
        guard on, !still else { return }
        repeatMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
            (event.isARepeat && AddPanel.returnKeys.contains(event.keyCode)) ? nil : event
        }
    }

    private func holdReturn() {
        guard !still else { return }
        holdCount += 1
        let mine = holdCount
        holdingReturn = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
            if holdCount == mine { holdingReturn = false }
        }
    }

    private func measuredWords(_ h: CGFloat) {
        guard abs(h - wordsHeight) > 0.5 else { return }
        wordsHeight = h
        home.panelNeeds = wordsHeight + footHeight
    }

    private func measuredFoot(_ h: CGFloat) {
        guard abs(h - footHeight) > 0.5 else { return }
        footHeight = h
        home.panelNeeds = wordsHeight + footHeight
    }

    @ViewBuilder private func panel(_ tile: HomeModel.Tile) -> some View {
        switch home.addStage {
        case .before: before(tile)
        case .yourTurn: yourTurn(tile)
        case .added: added(tile)
        }
    }

    /// One main button, and on Before and Your turn the quiet Not now.
    @ViewBuilder private func footer(_ tile: HomeModel.Tile) -> some View {
        switch home.addStage {
        case .before:
            VStack(alignment: .leading, spacing: Room.of(12, scale)) {
                // (stage 4b, screens H2) The promise sits in the fixed bar
                // above Add, where it is never cut off or scrolled away: it is
                // the sentence that makes the owner willing to press it.
                if tile.kind != .skill {
                    Label(AddPanel.reassurance(tile), systemImage: "checkmark.shield")
                        .words(.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("panel-promise")
                }
                buttons([quiet(), ScreenButton(id: AddPanel.mainId, title: tile.kind == .skill ? AddPanel.addSkill : AddPanel.add,
                                               kind: .main) { home.panelAdd() }])
            }
        case .yourTurn:
            // (stage 4b, cold review M3) While its run still waits for the
            // owner elsewhere (GitHub's sign-in), a Stop beside Open.
            let stop: [ScreenButton] = home.waitingRuns.contains { $0.id == tile.id }
                ? [ScreenButton(id: AddPanel.stopId, title: AddPanel.stopTitle(tile), kind: .secondary) {
                    home.stopWaitingRun(tile.id)
                  }]
                : []
            buttons([quiet()] + stop + [ScreenButton(id: AddPanel.mainId, title: AddPanel.openTitle(tile),
                                                     trailingSymbol: AddPanel.openSymbol(tile), kind: .main) { home.panelOpen() }])
        case .added:
            // (stage 4c, cold review N2) Done is the main button, on Return,
            // and only closes. Quit and reopen Claude is a secondary button,
            // never on Return, with what quitting does said beside it.
            let done = ScreenButton(id: AddPanel.mainId, title: AddPanel.done, kind: .main) { home.closePanel() }
            // (stage 4c, screens M11) The step that comes later has its button.
            let later: [ScreenButton] = AddPanel.laterLine(tile) == nil ? [] : [
                ScreenButton(id: AddPanel.laterId, title: AddPanel.laterTitle(tile), trailingSymbol: HomeScreen.outward,
                             kind: .secondary) {
                    if let f = Dropped.shared.flow {
                        HomeScreen.copyWordsAndOpen(AddPanel.laterCommand(tile) ?? "", chatgpt: false, flow: f, home: home)
                    }
                }]
            // Quit and reopen Claude sits with its line and its warning above
            // (`added`), so the bar holds only Done and the later step.
            buttons(later + [done])
        }
    }

    // MARK: the parts

    private func readButton(_ speech: Speech) -> some View {
        ReadAloudCorner(id: AddPanel.readId, speech: speech)
    }

    private func buttons(_ list: [ScreenButton]) -> some View {
        ButtonRow(buttons: list)
            .frame(maxWidth: .infinity, alignment: .trailing)
    }

    private func quiet() -> ScreenButton {
        ScreenButton(id: AddPanel.quietId, title: AddPanel.notNow, kind: .quiet, closes: true) { home.closePanel() }
    }

    private func headline(_ words: String) -> some View {
        Text(words)
            .words(.headline)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
            .accessibilityIdentifier(AddPanel.headlineId)
    }

    private func divider() -> some View {
        Rectangle().fill(Color.primary.opacity(0.09)).frame(height: 1)
    }

    // MARK: Before

    @ViewBuilder private func before(_ tile: HomeModel.Tile) -> some View {
        if tile.kind == .skill { skill(tile) } else { beforeItem(tile) }
    }

    private func beforeItem(_ tile: HomeModel.Tile) -> some View {
        // (stage 4b, cold review M7) The pack's whole description, not its
        // first sentence: what it says after the first full stop (a cost, a
        // caveat, what it writes) was shown nowhere else.
        let what = tile.kind == .item ? home.itemWhat(tile.key) : tile.why
        let facts = AddPanel.facts(tile, tile.kind == .item ? home.itemFacts(tile.key) : nil)
        return VStack(alignment: .leading, spacing: Room.of(14, scale)) {
            HStack(alignment: .top, spacing: Room.of(14, scale)) {
                SymbolTile(symbol: AddMore.symbol(for: tile), size: 52)
                VStack(alignment: .leading, spacing: Room.of(4, scale)) {
                    headline(AddPanel.shortTitle(tile))
                    if !what.isEmpty {
                        Text(what).words(.lead).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                readButton(AddPanel.beforeSpeech(tile, tile.kind == .item ? home.itemFacts(tile.key) : nil, what: what))
            }
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(facts.enumerated()), id: \.offset) { i, fact in
                    if i > 0 { divider().padding(.leading, Room.of(48, scale)) }
                    factRow(fact)
                }
            }
            .background(ContentCard(corner: 14))
            // (stage 4c, screens M10) "See the prices first" has the button
            // that does it, where the item names a prices page.
            if let page = AddPanel.pricesPage(tile) {
                MobleeButton(title: AddPanel.seePrices, trailingSymbol: HomeScreen.outward, kind: .quiet,
                             id: AddPanel.seePricesId) {
                    guard !(Dropped.shared.flow?.isTestMode ?? true) else { return }
                    NSWorkspace.shared.open(page)
                }
            }
        }
    }

    private func factRow(_ fact: AddPanel.Fact) -> some View {
        HStack(alignment: .top, spacing: Room.of(14, scale)) {
            Image(systemName: fact.symbol)
                .words(.title).foregroundStyle(.secondary)
                .frame(width: Room.of(22, scale))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Room.of(3, scale)) {
                Text(fact.label).words(.body).foregroundStyle(.secondary)
                Text(fact.value).words(.title)
                    .foregroundStyle(fact.warn ? Theme.waitingText : Color.primary)
                    .fixedSize(horizontal: false, vertical: true)
                if let sub = fact.sub {
                    Text(sub).words(.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !fact.lines.isEmpty {
                    VStack(alignment: .leading, spacing: Room.of(4, scale)) {
                        // (stage 4b, dark review L2) The number a view of its
                        // own, so it leads on the reading side either way.
                        ForEach(Array(fact.lines.enumerated()), id: \.offset) { i, line in
                            HStack(alignment: .firstTextBaseline, spacing: Room.of(6, scale)) {
                                Text("\(i + 1).").monospacedDigit()
                                Text(line).fixedSize(horizontal: false, vertical: true)
                            }
                            .words(.body)
                        }
                    }
                    .padding(.top, Room.of(4, scale))
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.horizontal, Room.of(16, scale))
        .padding(.vertical, Room.of(10, scale))
        .accessibilityElement(children: .combine)
    }

    /// The one line the skill says about itself, then the whole of what Claude
    /// would be told to do, so that the owner never adds words unseen. A file's
    /// words are written left to right, so the box is never mirrored. (v0.9.4)
    private func skill(_ tile: HomeModel.Tile) -> some View {
        VStack(alignment: .leading, spacing: Room.of(16, scale)) {
            HStack(alignment: .top, spacing: Room.of(14, scale)) {
                SymbolTile(symbol: "wand.and.stars", size: 52)
                VStack(alignment: .leading, spacing: Room.of(4, scale)) {
                    headline(tile.title)
                    Text(AddPanel.skillLead).words(.lead).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                readButton(AddPanel.beforeSpeech(tile, nil, what: ""))
            }
            // (stage 4b, screens M14 and dark review M9) Moblee's headings
            // follow the layout; the file's own words are left to read in
            // their own direction (natural alignment), not pinned to the left.
            VStack(alignment: .leading, spacing: Room.of(6, scale)) {
                ForEach(Array(AddPanel.previewParts(tile).enumerated()), id: \.offset) { i, part in
                    Text(part.heading).words(.label).foregroundStyle(.secondary)
                        .padding(.top, i > 0 ? Room.of(10, scale) : 0)
                    Text(part.words).words(.body)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            .padding(Room.of(16, scale))
            .background(ContentCard(corner: 14))
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("panel-skill-words")
        }
    }

    // MARK: Your turn

    private func yourTurn(_ tile: HomeModel.Tile) -> some View {
        let steps = AddPanel.yourTurnSteps(tile)
        return VStack(alignment: .leading, spacing: Room.of(14, scale)) {
            HStack(alignment: .top) {
                Text(AddPanel.waitingForYou)
                    .words(.label)
                    .foregroundStyle(Theme.waitingText)
                    .padding(.horizontal, Room.of(12, scale)).padding(.vertical, Room.of(5, scale))
                    .background(Capsule().fill(Theme.waiting.opacity(0.16)))
                Spacer()
                readButton(AddPanel.yourTurnSpeech(tile, stopShown: home.waitingRuns.contains { $0.id == tile.id }))
            }
            VStack(alignment: .leading, spacing: Room.of(4, scale)) {
                headline(AddPanel.yourTurnTitle(tile))
                Text(AddPanel.yourTurnLead(tile)).words(.lead).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !tile.carry.isEmpty { codeBox(tile) }
            if !steps.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(steps.enumerated()), id: \.offset) { i, step in
                        if i > 0 { divider().padding(.leading, Room.of(66, scale)) }
                        stepRow(i + 1, step, done: false)
                    }
                }
                .background(ContentCard(corner: 14))
            }
            if !tile.turnNote.isEmpty {
                Text(tile.turnNote).words(.body).foregroundStyle(Theme.waitingText)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier(AddPanel.noteId)
            }
            Label(AddPanel.yourTurnFoot(tile), systemImage: tile.how.ownerFinishes ? "hand.raised" : "checkmark")
                .words(.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    /// (stage 3) The code the owner carries to the other place, large and
    /// spaced so it can be read off and typed, with Copy beside it. Codes are
    /// written left to right, so the box is never mirrored.
    private func codeBox(_ tile: HomeModel.Tile) -> some View {
        HStack(alignment: .center, spacing: Room.of(14, scale)) {
            VStack(alignment: .leading, spacing: Room.of(4, scale)) {
                Text(AddPanel.codeLabel(tile)).words(.body).foregroundStyle(.secondary)
                Text(tile.carry)
                    .environment(\.layoutDirection, .leftToRight)
                    .font(.system(size: (tile.carry.count > 12 ? 22 : 32) * scale, weight: .semibold, design: .monospaced))
                    .kerning(tile.carry.count > 12 ? 0.5 : 3)
                    // Plain text, neither selectable nor given a label of its
                    // own: the two together sent the accessibility tree round in
                    // a loop (a crash in the walk, 1 December 2026). Copy is
                    // beside it, and Read to me spells it out.
                    // One line, made smaller to fit rather than broken at its dash.
                    .lineLimit(1)
                    .minimumScaleFactor(0.4)
                    .accessibilityIdentifier(AddPanel.codeId)
                Text(AddPanel.codeLine(tile)).words(.small).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            MobleeButton(title: AddPanel.copy, kind: .secondary, id: AddPanel.copyId, minWidth: 70) { home.copyCarry() }
        }
        .padding(Room.of(16, scale))
        .background(ContentCard(corner: 14))
        // (stage 4b, dark review M7) The box mirrors with the sheet; only the
        // code itself is held left to right, above.
    }

    private func stepRow(_ n: Int, _ step: AddPanel.Step, done: Bool) -> some View {
        HStack(alignment: .center, spacing: Room.of(14, scale)) {
            Circle()
                .fill(done ? Theme.good : Theme.mainFill)
                .frame(width: Room.of(34, scale), height: Room.of(34, scale))
                .overlay(Group {
                    if done { Image(systemName: "checkmark").font(.system(size: 15 * scale, weight: .bold)) }
                    else { Text("\(n)").font(.system(size: 16 * scale, weight: .semibold)) }
                }.foregroundStyle(.white))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Room.of(3, scale)) {
                Text(step.title).words(.title).fixedSize(horizontal: false, vertical: true)
                Text(step.detail).words(.body).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            // A picture of what to look for. (0.18.0 review) The plain tinted
            // tile of the hand-off's steps, with no border: the bordered grey
            // box looked like a button to press.
            SymbolTile(symbol: step.symbol, size: 36)
        }
        .padding(.horizontal, Room.of(16, scale))
        .padding(.vertical, Room.of(12, scale))
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(n). \(step.title). \(step.detail)")
    }

    // MARK: Added

    private func added(_ tile: HomeModel.Tile) -> some View {
        VStack(spacing: Room.of(14, scale)) {
            // (stage 4b, screens L5) The read-aloud in the corner, not on a
            // row of its own that left the top of the sheet empty.
            Circle().fill(Theme.good)
                .frame(width: 84 * scale, height: 84 * scale)
                .overlay(Image(systemName: "checkmark").font(.system(size: 40 * scale, weight: .bold)).foregroundStyle(.white))
                .shadow(color: Theme.good.opacity(0.35), radius: 10, y: 3)
                .accessibilityHidden(true)
            Text("Added").words(.headline)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier(AddPanel.headlineId)
            Text(AddPanel.addedLead(tile)).words(.lead).foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            if let later = AddPanel.laterLine(tile) {
                Label(later, systemImage: "arrow.forward.circle")
                    .words(.body)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier(AddPanel.laterId + "-words")
            }
            if tile.restart {
                // (stage 4b, screens M11) One form: what is needed, then
                // (stage 4c, cold review N2) Quit and reopen Claude, a
                // secondary button never on Return, with what quitting does
                // beside it. Done, the main button, is in the bar below.
                VStack(spacing: Room.of(10, scale)) {
                    Label(AddPanel.restartLine, systemImage: "arrow.clockwise")
                        .words(.body).foregroundStyle(Theme.waitingText)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityElement(children: .combine)
                        .accessibilityIdentifier(AddPanel.restartId + "-words")
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: Room.of(12, scale)) { quitButton; quitWarningLine }
                        VStack(spacing: Room.of(8, scale)) { quitButton; quitWarningLine }
                    }
                }
                .padding(Room.of(14, scale))
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.waiting.opacity(0.08)))
            }
        }
        .frame(maxWidth: .infinity)
        .overlay(alignment: .topTrailing) {
            readButton(AddPanel.addedSpeech(tile))
        }
    }

    private var quitButton: some View {
        MobleeButton(title: AddPanel.restartButton, kind: .secondary, id: AddPanel.restartId) { home.quitAndReopenClaude() }
    }

    private var quitWarningLine: some View {
        Label(AddPanel.quitWarning, systemImage: "exclamationmark.bubble")
            .words(.body).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier(AddPanel.restartId + "-warning")
    }
}
