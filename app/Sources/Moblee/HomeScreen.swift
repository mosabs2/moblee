import SwiftUI
import AppKit

/// The screen a returning owner sees.
///
/// (0.18.0) Rebuilt to the Mac redesign (drawing A-02) in every state it has:
/// things waiting, nothing waiting, all added, an owner on ChatGPT alone, a
/// list it cannot read, a settings file it cannot read, in a Hub, an update, a
/// repair, a wiki newer than this Moblee and a skill that is not Moblee's. The
/// sentence, then the cards or one picture, then the buttons, on the plain
/// window; Read to me, text size and More are in the toolbar. While things
/// wait, the top suggestion's own Add is the screen's one filled button, and
/// Add more and Open Claude sit below as plain ones; with nothing waiting, Open
/// Claude is the filled one. The cards turn into rows when the words grow.
struct HomeScreen: View {
    /// (v0.9.6) Watched for the count of drops still copying, which is what
    /// greys "Check my wiki" while one is.
    @ObservedObject private var dropped = Dropped.shared
    /// (0.17.0) What the group has sent to the Hub, for the quiet line.
    @ObservedObject private var hubWatch = HubWatch.shared
    @ObservedObject private var textSize = TextSize.shared
    @EnvironmentObject var flow: Flow
    @EnvironmentObject var home: HomeModel
    @Environment(\.stillPicture) private var still
    @Environment(\.textScale) private var scale
    @State private var repairing = false

    private var waiting: [HomeModel.Tile] { home.tiles.filter { $0.state != .done } }
    /// Three at a time. The ones that can simply be added come first; ones the
    /// owner has been sent elsewhere to finish, or that cannot be added, come
    /// after them; the rest take their place as these are dealt with.
    private var shown: [HomeModel.Tile] { Self.shown(from: home.tiles) }

    /// Which three, and in which order. A function of the tiles alone, so the
    /// live walk can work out what the screen in front of it is showing and
    /// ask whether the keyboard really crosses it in that order. (v0.9.5)
    static func shown(from tiles: [HomeModel.Tile]) -> [HomeModel.Tile] {
        Array(tiles.sorted { HomeModel.rank($0.state) < HomeModel.rank($1.state) }.prefix(3))
    }

    /// (0.18.0) The top suggestion: the first card on the screen that can
    /// simply be added. Its own button is the screen's main one. With none,
    /// Open Claude is. (stage 4b) Return on it opens its Before panel and
    /// never adds: `HomeModel.openBefore`.
    static func mainTile(_ shown: [HomeModel.Tile]) -> HomeModel.Tile? {
        shown.first { $0.state == .waiting }
    }

    /// Whether the cards are on the screen at all (rather than one picture).
    static func showsTiles(_ home: HomeModel) -> Bool {
        home.assistant != .chatgpt && !home.listUnreadable && home.tiles.contains { $0.state != .done }
    }

    /// Whether Open Claude is the main button: whenever no card's Add is.
    static func claudeIsMain(_ home: HomeModel) -> Bool {
        !showsTiles(home) || (mainTile(shown(from: home.tiles)) == nil && doneMainTile(shown(from: home.tiles)) == nil)
    }

    /// (stage 4b, screens H8) With nothing to add and something to finish
    /// inside Claude, the screen says "press I've done it here": that card's
    /// I've done it is the main button, and Open Claude the plain one.
    static func doneMainTile(_ shown: [HomeModel.Tile]) -> HomeModel.Tile? {
        guard mainTile(shown) == nil else { return nil }
        return shown.first { $0.state == .handedOver && $0.how.ownerFinishes }
    }

    /// The Trust screen is open: because the step is waiting, or because the
    /// owner pressed "Test the guard" in Settings. It stays until the owner
    /// leaves it. (0.16.0: the model holds it; see `HomeModel.trustOpen`.)
    private var showsTrust: Bool { (home.trustPending && !home.trustSetAside) || home.trustOpen }

    var body: some View {
        ZStack {
            // (stage 2, adding) The add panel is a sheet over whichever of
            // these is showing (`addPanels`, below), no longer a screen of its own.
            if home.addMoreOpen {
                // (0.14.0) Everything the wiki can have. Over the repair and the
                // update prompts too: it is opened on purpose, and its own Put
                // back starts the same update.
                AddMoreScreen()
            } else if home.updateAvailable {
                updatePrompt
            } else if home.repairIsForANewerMoblee {
                newerMobleePrompt
            } else if home.needsRepair {
                repairPrompt
            } else if home.showsForeignSkills {
                foreignSkillPrompt
            } else if showsTrust {
                TrustScreen(start: home.trustPending ? Trust.firstStage : .offer, vault: home.vault?.path) {
                    home.trustOpen = false
                    home.trustSetAside = true
                }
                .onAppear { home.trustOpen = true }
            } else {
                mainHome
            }
        }
        .addPanels(home)
        .onAppear {
            guard !still else { return }
            home.startWatching()
            // (0.17.0) Ask GitHub what the group has sent as soon as the home
            // screen appears, at launch too (at most every five minutes; never
            // in a practice run). Nothing comes in.
            HubWatch.shared.look(home.hub, home: flow.home, practice: flow.isTestMode)
        }
        .onDisappear {
            home.stopWatching()
            // Leaving the home screen leaves the Trust steps behind it.
            home.trustOpen = false
            home.menuOpen = false
        }
    }

    // MARK: - the ordinary home screen

    private var mainHome: some View {
        MacScreen(headline: Self.sentence(home), subline: sublines,
                  speech: Self.speech(home, hubWaiting: home.hub == nil ? nil : hubWatch.waiting),
                  buttons: footButtons) {
            if home.assistant == .chatgpt {
                // The cards are extras that Moblee sets up for Claude only. An
                // owner who uses ChatGPT alone is told so once, plainly, in their
                // place, and is never offered something that would do nothing.
                ScreenSymbol(symbol: "bubble.left.and.bubble.right")
            } else if home.listUnreadable {
                ScreenSymbol(symbol: "exclamationmark.triangle", colour: Theme.waitingText)
            } else if waiting.isEmpty {
                ScreenSymbol(symbol: home.tiles.isEmpty ? "bubble.left.and.bubble.right" : "checkmark",
                             colour: home.tiles.isEmpty ? Theme.blue : Theme.goodText)
            } else {
                VStack(spacing: Room.of(10, scale)) {
                    HomeTiles(shown: shown, mainKey: Self.mainTile(shown)?.id, doneMainKey: Self.doneMainTile(shown)?.id,
                              press: { home.press($0) }, done: { home.markDone($0) },
                              before: { home.openBefore($0) },
                              tell: { t in Self.copyWordsAndOpen(Self.blockedWords(t), chatgpt: false, flow: flow, home: home) })
                    // These two short lines belong to the cards above them, and
                    // are read with them by Read to me.
                    if let more = Self.moreAfterThese(tiles: home.tiles.count, shown: shown.count) {
                        Text(more).words(.small).foregroundStyle(.secondary)
                    }
                    if home.assistant == .both {
                        Text(Self.claudeOnly).words(.small).foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                    }
                }
            }
        }
    }

    static let addMoreId = "add-more"
    static let openClaudeId = "open-claude"

    /// Along the foot: Add more and Open Claude (or ChatGPT). Open Claude is the
    /// main button only when no card's Add is.
    private var footButtons: [ScreenButton] {
        let addMore = ScreenButton(id: Self.addMoreId, title: AddMore.wayIn, symbol: "plus", kind: .secondary) {
            home.openAddMore()
        }
        if home.assistant == .chatgpt {
            return [addMore, ScreenButton(id: "main-button", title: "Open ChatGPT", trailingSymbol: Self.outward,
                                          kind: .main, action: openChatGPT)]
        }
        // (stage 4b, screens H4) A list Moblee cannot read: Check my wiki,
        // which is the check-up the sentence used to tell the owner to ask
        // for, is the main button, with Open Claude beside it.
        if home.listUnreadable {
            return [ScreenButton(id: Self.openClaudeId, title: "Open Claude", trailingSymbol: Self.outward,
                                 kind: .secondary, action: openClaude),
                    ScreenButton(id: "main-button", title: Self.checkWiki, kind: .main, enabled: flow.canBeginClinic) {
                        if flow.canBeginClinic { flow.beginClinic() }
                    }]
        }
        let open = ScreenButton(id: Self.claudeIsMain(home) ? "main-button" : Self.openClaudeId,
                                title: "Open Claude", trailingSymbol: Self.outward,
                                kind: Self.claudeIsMain(home) ? .main : .secondary, action: openClaude)
        return [addMore, open]
    }

    /// (stage 4b, cold review L3) The "opens another app" arrow, in its form
    /// that turns round in a mirrored layout.
    static let outward = "arrow.up.forward"

    /// (0.16.0) The sentence at the top of the ordinary home screen, in each of
    /// its states. A function of the model alone, so that Read to me, which is
    /// drawn outside this screen, reads the screen's own words.
    static func sentence(_ home: HomeModel) -> String {
        // (stage 4b, screens M8) The heading says what is under it; the
        // ChatGPT limit is the grey line under it, not an apology on top.
        if home.assistant == .chatgpt { return "Nothing is waiting. Talk to ChatGPT." }
        if home.listUnreadable { return "Moblee could not read its list. Check your wiki to see why." }
        let waiting = home.tiles.filter { $0.state != .done }
        if waiting.isEmpty {
            return home.tiles.isEmpty ? "Nothing is waiting. Talk to Claude." : "All added. Tell Claude it is done."
        }
        // One job waiting to be switched on (again): it needs the owner.
        if waiting.count == 1, waiting[0].kind == .job, waiting[0].state == .waiting { return "One thing needs you." }
        guard home.nextTile == nil else {
            if waiting.allSatisfy({ $0.state == .blocked || $0.state == .failed }) { return "Something did not work." }
            // (stage 4c, screens M8) Said when not all of them are simply
            // ready: one that did not work, cannot be added, or waits for
            // the owner elsewhere is named in the heading too.
            let onCards = Self.shown(from: home.tiles).filter { $0.state != .done }   // only what the cards show
            let failed = onCards.filter { $0.state == .failed }.count
            let blocked = onCards.filter { $0.state == .blocked }.count
            let handed = onCards.filter { $0.state == .handedOver }.count
            func one(_ n: Int, _ singular: String, _ plural: String) -> String { n == 1 ? "One " + singular : "\(n) " + plural }
            if failed > 0 { return "Claude has these for you. " + one(failed, "did not work.", "did not work.") }
            if blocked > 0 { return "Claude has these for you. " + one(blocked, "cannot be added.", "cannot be added.") }
            if handed > 0 { return "Claude has these for you. " + one(handed, "is waiting for you.", "are waiting for you.") }
            return "Claude has these ready for you."
        }
        return waiting.contains { $0.state == .handedOver && $0.how.ownerFinishes }
            ? "Finish these where they opened. Then press \(RequestTile.doneWord) here."
            : "Finish these where they opened, then tell Claude."
    }

    /// (0.16.0) The one quiet line under the sentence when a settings file
    /// cannot be read, so Moblee cannot tell whether the guard is on. It does
    /// not claim the guard is off; it says what it cannot see, and offers the
    /// check-up, which looks at the file and says what is wrong with it.
    static func unknownSentence(_ home: HomeModel) -> String? {
        home.unreadableSettingsOf.map {
            "Moblee cannot read \($0)'s settings file, so it cannot tell whether the safety guard is on."
        }
    }
    static let unknownCheckId = "unknown-check-wiki"
    static let hubWordsId = "hub-check-words"

    /// (0.17.0) The Hub's waiting line, quiet under the sentence, for an owner
    /// who never opens the menu. Words only; the button stays in More.
    static func hubSentence(_ home: HomeModel, waiting: Hub.Incoming?) -> String? {
        guard home.hub != nil, let waiting else { return nil }
        return Hub.homeSentence(waiting, to: home.assistant.talksTo)
    }

    /// (0.18.0) A newer Moblee, said under the sentence. It used to be said
    /// only inside the menu, with its two buttons; those are in Settings now.
    /// (stage 2) Stage 1's line sent the owner to More and then Settings, two
    /// places away and the first of them not where updating is any more. The
    /// line now carries its own quiet Update… beside it, which does what
    /// Update Moblee in Settings does: hands over to the updater, which shows
    /// what is new and asks before anything is installed. Skip this version
    /// stays in Settings, where it is said what it means.
    static func newerReleaseSentence(_ version: String) -> String { "Moblee \(version) is out." }
    static func newerReleaseSpoken(_ version: String) -> String {
        newerReleaseSentence(version) + " Press \(updateMobleeTitle) beside it, or \(notNow)."
    }
    /// (stage 4b, screens M5) "Update…" until now; the rename table's word,
    /// so that "Update my wiki" and "Update Moblee" are told apart.
    static let updateMobleeTitle = "Update Moblee"
    static let updateMobleeId = "home-update-moblee"
    /// (stage 4b, cold review M10) The line's own Not now.
    static let updateNotNowId = "home-update-not-now"
    /// How many times the line's Update… has been pressed in this opening of
    /// the app. Only the walk reads it: a practice run's updater opens nothing.
    static var updateMobleePresses = 0

    /// (0.18.4) A build or an update that stopped before it began, because the
    /// wiki is on a newer Moblee than this app: the scripts' reason `wiki-newer`.
    /// Update Moblee is the main button there, and Try again is beside it.
    static let wikiNewerStopped = "This wiki is on a newer Moblee than the one on this Mac. Nothing in it was changed. Press \(updateMobleeTitle). When the new Moblee opens, it shows you anything left to do."

    static func updateMoblee() {
        updateMobleePresses += 1
        Updater.shared.checkForUpdates()
    }

    /// The quiet lines under the sentence, in the order they are read: the
    /// settings file nobody can read (it is about the guard), the Hub, what came
    /// of getting the group's changes, and a newer Moblee.
    private var sublines: AnyView? {
        var lines: [AnyView] = []
        func quiet(_ words: String) -> AnyView {
            AnyView(Text(words).words(.small).foregroundStyle(.secondary)
                .multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true))
        }
        /// A quiet line with its own small button beside it: the same small
        /// system button for each, so the two lines that have one match.
        func withButton(_ words: String, _ title: String, id: String, enabled: Bool = true,
                        notNow: (() -> Void)? = nil,
                        _ act: @escaping () -> Void) -> AnyView {
            AnyView(
                HStack(spacing: Room.of(10, scale)) {
                    Text(words).words(.small).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    // (0.18.4) Sized on the words themselves: a system button
                    // keeps its own size whatever is set around it, so these
                    // stayed small beside words at the biggest size.
                    Button(action: act) { Text(title).words(.small) }
                        .buttonStyle(.bordered).controlSize(.large)
                        .disabled(!enabled)
                        .keyboardReachable(id, corner: 8, press: enabled ? act : nil, systemButton: true)
                    if let notNow {
                        Button(action: notNow) { Text(Self.notNow).words(.small) }
                            .buttonStyle(.borderless).controlSize(.large)
                            .foregroundStyle(Theme.blue)
                            .keyboardReachable(Self.updateNotNowId, corner: 8, press: notNow, systemButton: true)
                    }
                })
        }
        if let line = Self.unknownSentence(home) {
            let check = { if flow.canBeginClinic { flow.beginClinic() } }
            lines.append(withButton(line, Self.checkWiki, id: Self.unknownCheckId, enabled: flow.canBeginClinic, check))
        }
        if home.assistant == .chatgpt { lines.append(quiet(Self.chatgptLimit)) }
        if let line = Self.hubSentence(home, waiting: hubWatch.waiting) {
            // (stage 4c, screens M10) "Say “check the hub”" has its button.
            if hubWatch.waiting?.changesCode == true {
                let talksTo = home.assistant.talksTo
                lines.append(withButton(line, Self.copyAndOpen(talksTo), id: Self.hubWordsId) {
                    Self.copyWordsAndOpen("check the hub", chatgpt: home.assistant == .chatgpt, flow: flow, home: home)
                })
            } else {
                lines.append(quiet(line))
            }
        }
        if home.hub != nil, !hubWatch.bringing, let came = hubWatch.recentResult {
            lines.append(quiet(Hub.broughtSentence(came, to: home.assistant.talksTo)))
        }
        if home.newerReleaseLineAllowed, let v = home.newerRelease {
            lines.append(withButton(Self.newerReleaseSentence(v), Self.updateMobleeTitle, id: Self.updateMobleeId,
                                    notNow: { home.newerReleaseLineHidden = true }) {
                Self.updateMoblee()
            })
        }
        guard !lines.isEmpty else { return nil }
        return AnyView(VStack(spacing: Room.of(4, scale)) { ForEach(lines.indices, id: \.self) { lines[$0] } })
    }

    static func moreAfterThese(tiles: Int, shown: Int) -> String? {
        tiles > shown ? "and \(tiles - shown) more after these" : nil
    }

    /// (0.18.0) What Read to me says on the ordinary home screen: the whole
    /// screen, top to bottom. The sentence and the lines under it; each card in
    /// the words the card itself shows, cost and state included (each card's
    /// words marked as that card's, so the card is outlined while it is read);
    /// the two short lines under the cards; then the buttons by name.
    ///
    /// (v0.9.5) A skill Claude wrote wears the name the owner asked for, in
    /// their own words, so a list with one in it is read in pieces rather
    /// than in one voice; `RequestTile.speech` does that.
    static func speech(_ home: HomeModel, hubWaiting: Hub.Incoming? = nil) -> Speech {
        var said = Speech(sentence(home))
        if home.assistant == .chatgpt { said = said + Speech(chatgptLimit) }
        if let line = unknownSentence(home) {
            said = said + Speech(line + " Press \(checkWiki) beside it.")
        }
        if let line = hubSentence(home, waiting: hubWaiting) {
            said = said + Speech(line)
        }
        if home.newerReleaseLineAllowed, let v = home.newerRelease {
            said = said + Speech(newerReleaseSpoken(v))
        }
        if showsTiles(home) {
            let shown = Self.shown(from: home.tiles)
            for tile in shown where tile.state != .done { said = said + RequestTile.speech(for: tile) }
            if let more = moreAfterThese(tiles: home.tiles.count, shown: shown.count) { said = said + Speech(more) }
            if home.assistant == .both { said = said + Speech(claudeOnly) }
        }
        return said + Speech(buttonsSaid(home)) + Speech(moreSaid(home))
    }

    /// The buttons, by name, at the end of what Read to me says.
    static func buttonsSaid(_ home: HomeModel) -> String {
        if home.assistant == .chatgpt { return "Buttons: \(AddMore.wayIn), and Open ChatGPT." }
        if home.listUnreadable { return "Buttons: Open Claude, and \(checkWiki)." }
        if showsTiles(home) { return "Each card has its own button. Under them: \(AddMore.wayIn), and Open Claude." }
        return "Buttons: \(AddMore.wayIn), and Open Claude."
    }

    /// (stage 4b) The toolbar's More, and what moved from it into Settings,
    /// by name, so an owner who listens rather than looks knows where each is.
    /// (stage 4c, cold review N6) Built from the same conditions as the menu
    /// and Settings: Test the guard only for ChatGPT, Skip this version only
    /// while a newer Moblee is offered, the example only where there is one.
    static func moreSaid(_ home: HomeModel, hasExample given: Bool? = nil) -> String {
        let hasExample = given ?? (Dropped.shared.flow?.hasExample ?? true)
        let more = (home.hub != nil ? [Hub.openTitle] : []) + [checkWiki] + (hasExample ? [ExampleReader.wayIn] : [])
            + ["Settings"]
        let inSettings = ([SettingsScreen.changeAssistantTitle]
                          + (home.assistant.wantsChatGPT ? [SettingsScreen.testGuardTitle] : [])
                          + [HomeMenu.useOtherWikiTitle]
                          + (home.newerReleaseOffered ? [SettingsScreen.skipTitle] : []))
            .map { $0.replacingOccurrences(of: "…", with: "") }
        return "At the top, More has " + listed(more) + ". Settings has " + listed(inSettings) + "."
    }

    static func listed(_ items: [String]) -> String {
        items.count <= 1 ? (items.first ?? "") : items.dropLast().joined(separator: ", ") + " and " + items.last!
    }

    /// (stage 4b, screens M8) The ChatGPT owner's grey line.
    static let chatgptLimit = "Connections and other extras are set up for Claude only. Moblee does not set them up for ChatGPT yet."

    /// (v0.9.5) Every control the keyboard stops at on this screen, in the
    /// order Tab reaches them, written here beside the code that draws them.
    /// The live walk presses Tab round the real window and requires the real
    /// ring to be exactly this, so the two cannot drift apart.
    ///
    /// (0.18.0) The screen's own controls only: the quiet line's Check my wiki,
    /// each card's own buttons card by card, then Add more, and Open Claude
    /// when it is not the main button. The main button is not on the round and
    /// never has been: Return presses it from anywhere. Read to me, the text
    /// size and More are in the toolbar (`toolbarItems`), which macOS takes Tab
    /// to only when Keyboard navigation is on; Command-R, Command-plus and
    /// Command-minus reach the first two whatever it is set to.
    static func stops(shown: [HomeModel.Tile], addMore: Bool = true, unknownLine: Bool = false,
                      updateLine: Bool = false) -> [String] {
        var ring: [String] = []
        // The quiet line under the sentence, when a settings file cannot be read.
        if unknownLine { ring.append(unknownCheckId) }
        // (stage 2) And the newer Moblee's, with its own Update….
        if updateLine { ring.append(updateMobleeId) }
        for tile in shown { ring += RequestTile.stops(tile) }
        if addMore { ring.append(addMoreId) }
        if !shown.isEmpty && (mainTile(shown) != nil || doneMainTile(shown) != nil) { ring.append(openClaudeId) }
        return ring
    }

    /// The toolbar of the ordinary home screen, leading to trailing.
    static let toolbarItems = [ScreenReader.id, "text-smaller", "bigger-text", HomeMenu.buttonId]

    /// The most controls this screen can ever have on it at once, which is the
    /// number the keyboard has to be able to cross.
    ///
    /// Worked out from `stops` rather than counted by eye: one tile still to
    /// be added, and two handed over by clicks (which is what grows a second
    /// button each).
    static func busiestTiles() -> [HomeModel.Tile] {
        var waiting = HomeModel.Tile(kind: .item, key: "one", title: "", why: "", detail: "",
                                     how: .silent, paid: false)
        waiting.state = .waiting
        let handedOver: [HomeModel.Tile] = ["two", "three"].map {
            var tile = HomeModel.Tile(kind: .item, key: $0, title: "", why: "", detail: "",
                                      how: .clicks, paid: false)
            tile.state = .handedOver
            return tile
        }
        return [waiting] + handedOver
    }

    static func busiest() -> [String] { stops(shown: busiestTiles()) }

    static let claudeOnly = "These are set up for Claude. Moblee does not set them up for ChatGPT yet."

    // MARK: - an update, a repair, and the two refusals

    /// (stage 4b, screens M5) "A newer Moblee is ready for your wiki" until
    /// now, which read like the app's own update: "a newer Moblee" now means
    /// only the app.
    static let updateSentence = "Your wiki can be brought up to date. Your pages are not touched."
    /// (0.18.0) "Update" until now, which is also what the app's own update is
    /// called: this one is the wiki's.
    static let updateTitle = "Update my wiki"
    static let notNow = "Not now"

    private var updatePrompt: some View {
        let versions = Self.versionsSaid(from: home.wikiVersion, to: home.packVersion)
        return MacScreen(
            headline: Self.updateSentence,
            speech: Speech(Self.updateSentence) + Speech(versions)
                + Speech("Buttons: \(Self.notNow), and \(Self.updateTitle)."),
            buttons: [
                // (stage 4c, cold review N7) No Escape: an update can bring a newer guard.
                ScreenButton(id: "quiet", title: Self.notNow, kind: .quiet) { home.updateSetAside = true },
                // On a Mac with no choice of assistant on record, the update asks first.
                ScreenButton(id: "main-button", title: Self.updateTitle, kind: .main) { flow.beginUpdate() },
            ]
        ) {
            VStack(spacing: Room.of(16, scale)) {
                ScreenSymbol(symbol: "arrow.up")
                // (v0.9.4) The arrow is a letter inside a line of its own, and a
                // line keeps the direction of its own words whatever the layout
                // around it does. See `Layout.versionsArrow`.
                // (stage 4b, dark review M5) Held left to right as one unit,
                // so in a mirrored layout it never reads as a downgrade.
                Text(OwnWords.folderAlone("\(home.wikiVersion)  \(Layout.versionsArrow)  \(home.packVersion)"))
                    .words(.lead).foregroundStyle(.secondary)
                    .environment(\.layoutDirection, .leftToRight)
                    .accessibilityLabel(versions)
            }
        }
    }

    static func versionsSaid(from: String, to: String) -> String {
        "From version \(from) to \(to)"
    }

    /// The repair's sentence, in each of its states.
    static func repairSentence(_ home: HomeModel, repairing: Bool) -> String {
        if home.repairFailed {
            // (0.18.3) A history that could not be put back: a way forward,
            // with Not now beside it, never a dead end.
            if home.historyCard { return "That did not work. Ask \(home.assistant.talksTo) to look at it." }
            return "That did not work. Tell \(home.assistant.talksTo): run a check-up."
        }
        if repairing { return "Putting it right…" }
        // (0.18.3) Before the guard: without its history a wiki cannot be put
        // back the way it was on any earlier day, and the copy is waiting.
        if home.historyCard { return historySentence }
        if home.safetyOff { return "The safety guard is off. Put it back on." }
        if home.guardStale { return "The safety guard is an older one. Bring it up to date." }
        return "One of Moblee's skills is missing. Put it back."
    }

    /// (0.18.0) "Repair" until now, where the sentence said "Put it back" and
    /// Add more said "Put back": one word for one thing.
    static let repairTitle = "Put back"

    /// (0.18.3) The card for a wiki whose history cannot be read, said the
    /// same way on the screen and by Read to me.
    static let historySentence = "Your wiki's earlier versions cannot be read. Moblee kept a copy. Press Put back."

    private var repairPrompt: some View {
        let sentence = Self.repairSentence(home, repairing: repairing)
        // A guard that is OFF is never waved through. Copies that merely differ
        // can be: an owner who changed theirs on purpose, or a repair that
        // cannot finish, must not be shut out of their cards.
        // (0.18.3) Nor is a wiki whose history is missing, until a Put back
        // for it has been tried and did not work: then Not now puts the card
        // away until the next check-up.
        let canPutOff = !home.safetyOff && (!home.historyCard || home.repairFailed) && !repairing
        var buttons: [ScreenButton] = []
        if canPutOff {
            buttons.append(ScreenButton(id: "quiet", title: Self.notNow, kind: .quiet, closes: !home.guardStale) {
                if home.historyCard { home.historySetAside = true }
                home.repairFailed = false; home.repairSetAside = true
            })
        }
        // While it runs there is nothing to press: no greyed button, only the
        // words saying it is being put right (review 1, the rule of three).
        if !repairing {
            buttons.append(ScreenButton(id: "main-button",
                                        title: home.repairFailed ? "Open \(home.assistant.talksTo)" : Self.repairTitle,
                                        kind: .main) {
                if home.repairFailed {
                    if home.assistant == .chatgpt { openChatGPT() } else { openClaude() }
                    return
                }
                repairing = true
                home.repair { repairing = false }
            })
        }
        let names = buttons.map(\.title)
        return MacScreen(
            headline: sentence,
            speech: Speech(sentence) + (names.isEmpty ? Speech(pieces: [])
                                        : Speech("Buttons: " + names.joined(separator: ", and ") + ".")),
            buttons: buttons
        ) {
            VStack(spacing: Room.of(16, scale)) {
                ScreenSymbol(symbol: home.historyCard ? "clock.arrow.circlepath"
                                : (home.safetyOff || home.guardStale ? "lock.shield" : "graduationcap"),
                             colour: home.repairFailed ? Theme.badText : Theme.waitingText)
                if repairing { ProgressView().controlSize(.regular) }
            }
        }
    }

    /// (v0.9.4) Something else is wearing one of Moblee's skill names, and it
    /// is not a copy any Moblee left here. Moblee will not touch it, so there
    /// is no repair to offer: the screen names the skill and says what to do.
    /// The button opens the assistant, which is who can rename it.
    private var foreignSkillPrompt: some View {
        let sentence = HomeModel.foreignSkillSentence(home.foreignSkills, talksTo: home.assistant.talksTo)
        let open = Self.copyAndOpen(home.assistant.talksTo)
        let paste = Self.pasteSteps(home.assistant.talksTo)
        return MacScreen(
            headline: sentence,
            lead: paste,
            speech: Speech(sentence) + Speech(paste) + Speech("Buttons: \(Self.notNow), and \(open)."),
            buttons: [
                ScreenButton(id: "quiet", title: Self.notNow, kind: .quiet, closes: true) { home.foreignSkillsSetAside = true },
                // (stage 4b, screens H4) The words to say go with the press.
                ScreenButton(id: "main-button", title: Self.copyAndOpen(home.assistant.talksTo),
                             trailingSymbol: Self.outward, kind: .main) {
                    Self.copyWordsAndOpen(HomeModel.foreignSkillWords(home.foreignSkills),
                                          chatgpt: home.assistant == .chatgpt, flow: flow, home: home)
                },
            ]
        ) {
            ScreenSymbol(symbol: "graduationcap", colour: Theme.waitingText)
        }
    }

    /// (0.18.0) "Close Moblee" until now: Quit is the Mac's word.
    static let quitTitle = "Quit Moblee"

    /// The guard looks off on a wiki that a newer Moblee made. This app's
    /// copies are older than the wiki's, so it does not offer to put it back,
    /// and says why. There is nothing for it to do, so the button quits.
    private var newerMobleePrompt: some View {
        let versions = Self.twoVersionsSaid(wiki: home.wikiVersion, app: home.packVersion)
        return MacScreen(
            headline: Self.newerMobleeSentence,
            speech: Speech(Self.newerMobleeSentence) + Speech(versions)
                + Speech("Buttons: \(Self.quitTitle), and \(Self.updateMobleeTitle)."),
            // (stage 4b, screens H4) The screen says to get the newest Moblee,
            // so its main button does that, with the same updater Settings
            // uses; Quit is the other way.
            buttons: [ScreenButton(id: "quit-moblee", title: Self.quitTitle, kind: .secondary) {
                          if !flow.isTestMode { NSApplication.shared.terminate(nil) }
                      },
                      ScreenButton(id: "main-button", title: Self.updateMobleeTitle, kind: .main) {
                          Self.updateMoblee()
                      }]
        ) {
            VStack(spacing: Room.of(16, scale)) {
                ScreenSymbol(symbol: "arrow.down.app", colour: Theme.waitingText)
                // (stage 4b, dark review L3) Two pieces, so a mirrored layout
                // reorders them as a whole; each version held left to right.
                HStack(spacing: Room.of(18, scale)) {
                    Text("Your wiki: \(OwnWords.folderAlone(home.wikiVersion))")
                    Text("This Moblee: \(OwnWords.folderAlone(home.packVersion))")
                }
                .words(.lead).foregroundStyle(.secondary)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(versions)
            }
        }
    }

    /// (stage 4b, screens H4) "Copy the words and open Claude": a problem the
    /// owner must take to their assistant comes with the words to say, put on
    /// the clipboard, and the assistant opened. A practice run touches neither.
    static func copyAndOpen(_ talksTo: String) -> String { "Copy the words and open \(talksTo)" }

    /// (0.18.0 review) What to do once that button has been pressed, on every
    /// screen that has it: the words are copied, but nothing said how to give
    /// them to the assistant.
    static func pasteSteps(_ talksTo: String?) -> String {
        let press = talksTo.map { "Press \(copyAndOpen($0))." } ?? "Press the button that copies the words."
        return press + " " + pasteAfter
    }
    static let pasteAfter = "Then click in the box where you type, press Command and V, and press Return."

    static func copyWordsAndOpen(_ words: String, chatgpt: Bool, flow: Flow, home: HomeModel) {
        lastWordsCopied = words
        guard !flow.isTestMode else { return }
        let board = NSPasteboard.general
        board.clearContents()
        board.setString(words, forType: .string)
        if chatgpt {
            ChatGPTApp.open(folder: home.vault?.path, practice: false)
        } else if let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.anthropic.claudefordesktop") {
            NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration())
        }
    }
    /// What the last such press would have copied, for the checks and the walk.
    static var lastWordsCopied: String?

    static func twoVersionsSaid(wiki: String, app: String) -> String {
        "Your wiki is version \(wiki). This Moblee is version \(app)."
    }

    static let newerMobleeSentence = "Your wiki is newer than this Moblee, so this one cannot repair its guard. Get the newest Moblee."
    static let changeNeedsNewest = "To change it, get the newest Moblee."

    private func openClaude() {
        if !flow.isTestMode,
           let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.anthropic.claudefordesktop") {
            NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration())
        }
    }

    private func openChatGPT() {
        ChatGPTApp.open(folder: home.vault?.path, practice: flow.isTestMode)
    }

    /// The words on the check-up's button. Plain, and about the owner's wiki
    /// rather than about a clinic or a check-up, which are the maintainer's
    /// words and not theirs. (v0.9.6)
    static let checkWiki = "Check my wiki"
}

/// (0.18.0) The suggestions: three cards side by side, as in the drawing, or
/// one row each when the words have grown past what three columns can hold
/// (drawing A-10). The headline above them is never made smaller to make room.
struct HomeTiles: View {
    let shown: [HomeModel.Tile]
    /// The card whose own button is the screen's main one.
    let mainKey: String?
    var doneMainKey: String? = nil
    let press: (HomeModel.Tile) -> Void
    let done: (HomeModel.Tile) -> Void
    /// (stage 4b) What Return does on the top card: its Before panel.
    let before: (HomeModel.Tile) -> Void
    /// (stage 4b, screens M13) A card that cannot be added: the words to
    /// take to Claude, copied, and Claude opened.
    var tell: (HomeModel.Tile) -> Void = { _ in }

    @Environment(\.textScale) private var scale
    @Environment(\.screenWidth) private var width

    /// Three columns need about 180 points each at the size the owner reads at.
    static func asRows(width: CGFloat, scale: CGFloat) -> Bool {
        width < (3 * 180 + 2 * 16 + 56) * scale
    }

    var body: some View {
        Group {
            if Self.asRows(width: width, scale: scale) {
                VStack(spacing: Room.of(10, scale)) {
                    ForEach(shown) { tile in
                        RequestTile(tile: tile, isMain: tile.id == mainKey, doneIsMain: tile.id == doneMainKey, rows: true,
                                    press: { press(tile) }, done: { done(tile) }, before: { before(tile) },
                                    tell: { tell(tile) })
                    }
                }
                .frame(maxWidth: 900 * scale)
            } else {
                HStack(alignment: .top, spacing: Room.of(16, scale)) {
                    ForEach(shown) { tile in
                        RequestTile(tile: tile, isMain: tile.id == mainKey, doneIsMain: tile.id == doneMainKey, rows: false,
                                    press: { press(tile) }, done: { done(tile) }, before: { before(tile) },
                                    tell: { tell(tile) })
                            .frame(maxWidth: 300 * scale, maxHeight: .infinity)
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, 28)
    }
}

/// In a practice run only: where a small control was drawn, in the window's
/// own coordinates (from the top left), so the self-drive walk can click the
/// control itself rather than where it is expected to be. A released app
/// records nothing.
@MainActor
enum DrawnPlaces {
    static var frames: [String: CGRect] = [:]

    /// (v0.9.4) Which view last reported each control's place. While one screen
    /// slides out and the next slides in, both are on the window at once and
    /// both carry a control of the same name — the big button, the way back —
    /// so the one leaving must not wipe the record the one arriving has just
    /// made. Telling them apart by the frame alone was not enough: the big
    /// button is in the SAME place on one screen as on the next, so the two
    /// frames matched and the one leaving cleared it after all, and the walk
    /// found nothing where the button plainly was (seen 26 September 2026).
    /// They are told apart by which view wrote the record instead.
    static var owners: [String: ObjectIdentifier] = [:]
}

struct DrawnAt: View {
    let id: String

    /// This particular view, as something that can be told from another view of
    /// the same name.
    private final class Mine {}
    @State private var mine = Mine()

    var body: some View {
        GeometryReader { g in
            Color.clear
                .onAppear { record(g.frame(in: .global)) }
                .onChange(of: g.frame(in: .global)) { _, f in record(f) }
                .onDisappear {
                    guard Practice.on, DrawnPlaces.owners[id] == ObjectIdentifier(mine) else { return }
                    DrawnPlaces.frames[id] = nil
                    DrawnPlaces.owners[id] = nil
                }
        }
    }

    private func record(_ f: CGRect) {
        guard Practice.on else { return }
        DrawnPlaces.frames[id] = f
        DrawnPlaces.owners[id] = ObjectIdentifier(mine)
    }
}

/// One suggestion on the home screen. (0.18.0) Rebuilt to the Mac redesign: a
/// card on the plain window with its picture in a soft blue square, its title,
/// why Claude asked for it, what it costs, and its own button at the foot, or,
/// in a row, beside it. The top suggestion's button is the screen's main one.
struct RequestTile: View {
    let tile: HomeModel.Tile
    var isMain = false
    /// (stage 4b) This card's I've done it is the screen's main button.
    var doneIsMain = false
    var rows = false
    let press: () -> Void
    let done: () -> Void
    /// (stage 4b) Return on the main card: its Before panel, never the add.
    var before: () -> Void = {}
    /// (stage 4b) A card that cannot be added: copy the words, open Claude.
    var tell: () -> Void = {}
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.textScale) private var scale
    @ObservedObject private var speaker = Speaker.shared

    /// (v0.9.4) The names the keyboard, and the self-drive walk, find these
    /// buttons by.
    static func buttonId(_ tile: HomeModel.Tile) -> String { "tile-" + tile.key }
    static func doneId(_ tile: HomeModel.Tile) -> String { "tile-" + tile.key + "-done" }
    /// Every control this tile puts on the keyboard's round, in the order it
    /// lays them out. Written here beside `body`, which is the only other place
    /// that decides which buttons a tile in a given state has.
    static func stops(_ tile: HomeModel.Tile) -> [String] {
        switch tile.state {
        case .waiting, .failed, .blocked:
            return [buttonId(tile)]
        case .handedOver:
            return tile.how.ownerFinishes ? [doneId(tile), buttonId(tile)] : [buttonId(tile)]
        case .running, .done:
            return []                               // words, not buttons
        }
    }

    /// (stage 4b) What a card that cannot be added says, and its button.
    static let cannotAddWord = "Cannot be added"
    static let didNotWorkWord = "Did not work"
    static let tellWord = "Copy the words and open Claude"

    /// (0.18.0) The words on a card's buttons (review 1's renames: "Look"
    /// clashed with "Look again", the green "Done" closed screens elsewhere,
    /// and "Again" said nothing).
    static let doneWord = "I've done it"
    static let againWord = "Open again"
    static func waitingWord(_ tile: HomeModel.Tile) -> String {
        if tile.kind == .skill { return "Read it first" }
        if tile.kind == .job { return tile.again ? "Switch on again" : "Switch on" }
        return "Add"
    }

    /// (v0.9.5) Everything a tile says, read aloud: what it is, WHY Claude asked
    /// for it, what it costs in time and money, and where it has got to. The
    /// reason is the part an owner is actually deciding on.
    ///
    /// A skill Claude wrote wears the skill's own name, which the owner asked for
    /// in their own words and may be in their own script, so that name is read in
    /// a voice chosen for it. (0.18.0) Every piece is marked as this card's, so
    /// the card is outlined while it is read.
    static func speech(for tile: HomeModel.Tile) -> Speech {
        var said = tile.title + ". " + (tile.note.isEmpty ? tile.why : tile.note)
        // A skill says its name and what it does, and has no minutes or megabytes.
        if tile.kind != .skill { said += ". " + tile.detail }
        if showsNotice(tile) { said += ". " + tile.notice.trimmingCharacters(in: CharacterSet(charactersIn: ".")) }
        said += ". " + stateWord(tile)
        return (tile.kind == .skill ? Speech.sentence(said, theirs: tile.key) : Speech(said)).part(tile.id)
    }

    /// (0.18.4) Said before the job is first switched on, and not once it is.
    static func showsNotice(_ tile: HomeModel.Tile) -> Bool {
        !tile.notice.isEmpty && !tile.again && (tile.state == .waiting || tile.state == .failed)
    }

    static func stateWord(_ tile: HomeModel.Tile) -> String {
        // (0.17.0 review) A job is switched on, not added.
        if tile.kind == .job {
            switch tile.state {
            case .waiting: return tile.again ? "waiting to be switched on again" : "waiting to be switched on"
            case .running: return "being switched on"
            case .done: return "switched on"
            default: break
            }
        }
        switch tile.state {
        case .waiting: return "waiting to be added"
        case .running: return tile.progress.isEmpty ? "being added" : "being added: \(tile.progress)"
        case .handedOver:
            // (stage 3) Put in place, and the owner's turn: never a failure.
            return tile.how == .handoff ? "waiting for you" : "opened elsewhere, to be finished there"
        case .done: return "added"
        case .failed: return "did not work. \(tile.note)"
        case .blocked: return "cannot be added. \(tile.note)"
        }
    }

    /// Read to me is reading this card this moment.
    private var beingRead: Bool {
        speaker.speakingId == ScreenReader.id && speaker.readingPart == tile.id
    }

    /// The outline symbols sit better in the soft square than the filled ones.
    /// (stage 2) What the thing is, not how it is added: see `ItemSymbol`.
    private var symbol: String {
        tile.state == .done ? "checkmark" : ItemSymbol.of(tile).replacingOccurrences(of: ".fill", with: "")
    }

    private var symbolColour: Color {
        switch tile.state {
        case .done: return Theme.goodText
        case .failed, .blocked: return Theme.badText
        default: return Theme.blue
        }
    }

    var body: some View {
        Group {
            if rows {
                HStack(alignment: .center, spacing: Room.of(16, scale)) {
                    picture
                    words.frame(maxWidth: .infinity, alignment: .leading)
                    actions(wide: false).fixedSize()
                }
            } else {
                VStack(alignment: .leading, spacing: Room.of(14, scale)) {
                    picture
                    words
                    Spacer(minLength: 0)
                    actions(wide: true)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
        }
        .padding(Room.of(rows ? 13 : 18, scale))
        .background(ContentCard(corner: 14, outlined: beingRead))
        .accessibilityElement(children: .contain)
        .accessibilityLabel("\(tile.title). \(tile.why)")
        .accessibilityValue(Self.stateWord(tile))
        .accessibilityIdentifier("card-" + tile.key)
    }

    private var picture: some View {
        SymbolTile(symbol: symbol, colour: symbolColour, size: rows ? 36 : 40)
            .symbolEffect(.pulse, options: .repeating, isActive: tile.state == .running && !reduceMotion)
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: Room.of(rows ? 3 : 6, scale)) {
            Text(tile.title)
                .words(.title)
                .fixedSize(horizontal: false, vertical: true)
            Text(tile.note.isEmpty ? tile.why : tile.note)
                .words(.body)
                .foregroundStyle(tile.note.isEmpty ? Color.primary : Theme.badText)
                .fixedSize(horizontal: false, vertical: true)
            if tile.kind != .skill {
                HStack(alignment: .firstTextBaseline, spacing: Room.of(6, scale)) {
                    if tile.paid { Image(systemName: "creditcard").accessibilityHidden(true) }
                    Text(tile.detail).fixedSize(horizontal: false, vertical: true)
                }
                .words(.small)
                .foregroundStyle(tile.paid ? Theme.waitingText : Theme.pendingText)   // (stage 4b, dark review L12)
                .padding(.top, Room.of(2, scale))
            }
            if Self.showsNotice(tile) {
                Text(tile.notice).words(.small).foregroundStyle(Theme.pendingText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .multilineTextAlignment(.leading)
    }

    private func button(_ title: String, kind: ButtonKind, id: String, wide: Bool,
                        returnAction: (() -> Void)? = nil, action: @escaping () -> Void) -> some View {
        MobleeButton(title: title, kind: kind, id: id, wide: wide, minWidth: wide ? 0 : 80,
                     onTabRound: true, returnAction: returnAction, action: action)
    }

    @ViewBuilder private func actions(wide: Bool) -> some View {
        switch tile.state {
        case .waiting:
            // (stage 4b) The main card's Add is pressed by a click as before,
            // but Return only opens its Before panel (cold review H2).
            button(Self.waitingWord(tile), kind: isMain ? .main : .secondary, id: Self.buttonId(tile),
                   wide: wide, returnAction: isMain ? before : nil, action: press)
        case .running:
            HStack(spacing: Room.of(8, scale)) {
                ProgressView().controlSize(.small)
                // (stage 3) The pack's own words for what it is doing, once it says.
                Text(tile.kind == .job ? "Switching on…" : (tile.progress.isEmpty ? "Adding…" : tile.progress + "…"))
                    .fixedSize(horizontal: false, vertical: true)
            }
            .words(.body).foregroundStyle(Color.secondary)      // (stage 4b, screens L6) not the warning orange
        case .handedOver:
            VStack(spacing: Room.of(8, scale)) {
                // (stage 3) Put on the Mac and waiting for the owner elsewhere:
                // said as the waiting it is, in the waiting colour.
                if tile.how == .handoff {
                    Text(AddPanel.waitingForYou).words(.label).foregroundStyle(Theme.waitingText)
                }
                // Anything done by clicks inside Claude, whether it is on the
                // pack's list (Google) or not, is finished by the owner's word:
                // nothing outside Claude can see those connections.
                if tile.how.ownerFinishes {
                    // Return on it opens Your turn again, never marks it done.
                    button(Self.doneWord, kind: doneIsMain ? .main : .secondary, id: Self.doneId(tile), wide: wide,
                           returnAction: doneIsMain ? press : nil, action: done)
                }
                button(Self.againWord, kind: .secondary, id: Self.buttonId(tile), wide: wide, action: press)
            }
        case .done:
            Label(tile.kind == .job ? "Switched on" : "Added", systemImage: "checkmark.circle.fill")
                .words(.body).foregroundStyle(Theme.goodText)
        case .failed:
            // (stage 4b, screens M7) Said in words, as on the build screen.
            VStack(spacing: Room.of(8, scale)) {
                Label(Self.didNotWorkWord, systemImage: "xmark.octagon")
                    .words(.label).foregroundStyle(Theme.badText)
                button("Try again", kind: .secondary, id: Self.buttonId(tile), wide: wide, action: press)
            }
        case .blocked:
            // (stage 4b, screens M13) A grey status, and the words to take to
            // Claude with one press, where a red "Tell Claude" looked like a
            // link and did not say what to tell.
            VStack(spacing: Room.of(8, scale)) {
                Label(Self.cannotAddWord, systemImage: "exclamationmark.triangle")
                    .words(.body).foregroundStyle(.secondary)
                button(Self.tellWord, kind: .secondary, id: Self.buttonId(tile), wide: wide, action: tell)
            }
        }
    }
}

extension HomeScreen {
    /// (stage 4b, screens M13) The words a card that cannot be added hands
    /// to Claude.
    static func blockedWords(_ tile: HomeModel.Tile) -> String {
        let what = tile.kind == .skill ? "the skill draft “\(tile.key)”" : "“\(tile.title)”"
        return "Moblee cannot add \(what). " + (tile.note.isEmpty ? "Please look at it." : tile.note + " Please put it right.")
    }
}
