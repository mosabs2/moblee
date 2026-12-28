import SwiftUI

/// The build itself: a list of what is being made, each line ticking as the
/// engine reports it, and a bar under it.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign. While the build runs there is
/// no button at all, where a greyed-out Next used to stand in as the sign of
/// work (review 1: a dead button as progress): the bar and the ticks say it.
/// When it finishes, Next is the one main button; when it fails, Try again (or
/// Change the name) is, with Show details beside it. The list's own speaker has
/// gone to the toolbar's Read to me, which reads the sentence and then the list.
struct BuildScreen: View {
    @EnvironmentObject var flow: Flow
    @EnvironmentObject var install: InstallRun
    @Environment(\.stillPicture) private var still
    @Environment(\.textScale) private var scale

    static let showDetails = "Show details"
    static let rowsId = "build-list"

    var body: some View {
        let said = LongSentence.split(Self.sentence(install.phase, items: install.items))
        return MacScreen(headline: said.headline, lead: said.lead,
                  speech: Self.speech(install),
                  buttons: buttons, growsWindow: true) {
            VStack(spacing: Room.of(12, scale)) {
                RowList(width: 520) {
                    ForEach(Array(install.items.enumerated()), id: \.element.id) { i, item in
                        if i > 0 { Divider().padding(.leading, Room.of(60, scale)) }
                        BuildRow(item: item)
                    }
                }
                .accessibilityElement(children: .contain)
                .accessibilityIdentifier(Self.rowsId)
                if install.phase == .running {
                    VStack(spacing: Room.of(6, scale)) {
                        ProgressView(value: Double(Self.done(install.items)), total: Double(max(install.items.count, 1)))
                            .frame(maxWidth: 520 * scale)
                        Text(Self.countLine(install.items))
                            .words(.small)
                            .foregroundStyle(.secondary)
                            .contentTransition(.numericText())
                    }
                    .padding(.horizontal, 28)
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("build-progress")
                }
            }
        }
        .onAppear {
            guard !still, install.phase == .idle else { return }
            begin()
        }
    }

    private var buttons: [ScreenButton] {
        switch install.phase {
        case .idle, .running: return []
        case .failed(why: "wiki-newer"):
            // (0.18.4) Trying again changes nothing until the app is updated.
            return [ScreenButton(id: "try-again", title: "Try again", kind: .secondary, action: act),
                    ScreenButton(id: "main-button", title: HomeScreen.updateMobleeTitle, kind: .main) { HomeScreen.updateMoblee() }]
        case .failed(let why):
            return [ScreenButton(id: "show-details", title: Self.showDetails, kind: .secondary) { install.showDiary() },
                    ScreenButton(id: "main-button", title: why == "place-taken" ? "Change the name" : "Try again",
                                 kind: .main, action: act)]
        case .needsCommit:
            // (stage 4b, screens H3) The words to say, copied, with the press.
            let a = flow.assistant ?? .claude
            return [ScreenButton(id: UpdateScreen.copyWordsId, title: HomeScreen.copyAndOpen(a.talksTo),
                                 trailingSymbol: HomeScreen.outward, kind: .secondary) {
                        HomeScreen.copyWordsAndOpen(Self.saveWords, chatgpt: a == .chatgpt, flow: flow, home: flow.homeModel)
                    },
                    ScreenButton(id: "main-button", title: "Next", kind: .main, action: act)]
        case .finished:
            return [ScreenButton(id: "main-button", title: "Next", kind: .main, action: act)]
        }
    }

    static let saveWords = "Moblee has just made my wiki, but could not save it into its history. Please save it for me."

    static func done(_ items: [InstallRun.Item]) -> Int { items.filter { $0.state == .done }.count }
    static func countLine(_ items: [InstallRun.Item]) -> String { "\(done(items)) of \(items.count) done" }

    /// (stage 2) The words of the buttons the screen shows in each phase, in
    /// reading order, for the logic check: none while it runs.
    static func buttonTitles(_ phase: InstallRun.Phase) -> [String] {
        switch phase {
        case .idle, .running: return []
        case .failed(why: "wiki-newer"): return ["Try again", HomeScreen.updateMobleeTitle]
        case .failed(let why): return [showDetails, why == "place-taken" ? "Change the name" : "Try again"]
        case .finished: return ["Next"]
        case .needsCommit: return [HomeScreen.copyAndOpen("your assistant"), "Next"]
        }
    }

    /// Everything Read to me says here: the sentence, the list as it stands,
    /// then the buttons by name.
    static func speech(_ install: InstallRun) -> Speech {
        let titles = buttonTitles(install.phase)
        return Speech(sentence(install.phase, items: install.items)) + listSpeech(install)
            + (titles.isEmpty ? Speech(pieces: []) : Speech("Buttons: " + titles.joined(separator: ", ") + "."))
    }

    /// The name the update screen's list speaker is still found by (the home
    /// builder's screen, not yet rebuilt).
    static let listenId = "listen-build-list"

    /// Wide enough to hold the update screen's grid of tiles and leave its
    /// listen control just clear of its corner. (v0.9.5)
    static let stripWidth: CGFloat = 530

    /// Each thing being made, in the words on its own line, and where it has got
    /// to. (v0.9.5)
    static func listSpeech(_ install: InstallRun) -> Speech {
        var said = "\(done(install.items)) of \(install.items.count) done."
        for item in install.items { said += " " + BuildTile.said(item) }
        return Speech(said)
    }

    static func sentence(_ phase: InstallRun.Phase, items: [InstallRun.Item]) -> String {
        switch phase {
        case .idle, .running: return "Building your wiki…"
        case .finished:
            // a step the engine carries on past (Claude's skills) can fail without stopping the build
            return items.contains { $0.state == .failed }
                ? "Your wiki is ready. One part needs a repair: open Moblee again later and press \(HomeScreen.repairTitle)."
                : "Your wiki is ready."
        case .needsCommit:
            // the words name the *install*, because this screen is only ever a
            // first build; the update screen says "update" for the same reason
            return "Your wiki is ready, but it is not saved into its history yet. "
                 + HomeScreen.pasteSteps(nil)
        case .failed(let why):
            switch why {
            case "place-taken": return "There is already a folder with that name. Nothing was changed."
            case "no-room": return "This Mac is almost full, so nothing was started. Make some room, then try again."
            // (0.18.0 review) Not "Nothing of yours was changed" beside rows
            // marked Done: what is done is kept, and Try again goes on from it.
            case "safety-layer": return "The safety guard could not switch on, so the build stopped part-way. Press Try again to finish it."
            case "no-pack", "pack-copy": return "This copy of Moblee is incomplete. Download it again."
            // (0.18.4) install.sh stops before touching a wiki a newer Moblee has updated
            case "wiki-newer": return HomeScreen.wikiNewerStopped
            default: return "Something stopped the build part-way. Press Try again to finish it."
            }
        }
    }

    private func act() {
        switch install.phase {
        case .failed(let why):
            if why == "place-taken" {
                install.phase = .idle
                flow.chosenPlace = nil
                flow.step = .name
            } else {
                begin()       // into the same folder: the installer finishes what it started
            }
        default: flow.next()
        }
    }

    private func begin() {
        guard let pack = flow.bundledPack else {
            install.phase = .failed(why: "no-pack")
            return
        }
        // A second try goes into the same folder as the first: the installer
        // finishes a half-built wiki and never makes a second one beside it.
        let place = flow.resumePlace ?? flow.chosenPlace ?? flow.freeLocation()
        flow.chosenPlace = place
        install.start(home: flow.home, ownerName: flow.trimmedName,
                      wikiName: place.name, location: place.url, bundledPack: pack,
                      assistant: flow.assistant ?? .claude)
    }
}

/// One line of the build's list: what it is, and where it has got to, in words
/// as well as a mark, so it is never told by colour alone.
struct BuildRow: View {
    let item: InstallRun.Item
    /// (stage 4b) Done, but one part inside it did not finish.
    var partial = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.textScale) private var scale

    var body: some View {
        HStack(spacing: Room.of(12, scale)) {
            SymbolTile(symbol: item.symbol, colour: item.state == .waiting ? .secondary : Theme.blue, size: 32)
                .symbolEffect(.pulse, options: .repeating, isActive: item.state == .running && !reduceMotion)
            Text(item.label)
                .words(.body)
                .foregroundStyle(item.state == .waiting ? Theme.pendingText : Color.primary)
            Spacer(minLength: Room.of(8, scale))
            state
        }
        .padding(.vertical, Room.of(7, scale))
        .padding(.horizontal, Room.of(14, scale))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.label)
        .accessibilityValue(partial ? Self.partialWord : BuildTile.stateWord(item))
    }

    static let partialWord = "Not all of it finished"

    @ViewBuilder private var state: some View {
        switch item.state {
        case .waiting:
            // (stage 4b, dark review M13) A grey that can be read on a dark card.
            Text("Waiting").words(.small).foregroundStyle(Theme.pendingText)
        case .running:
            ProgressView().controlSize(.small)
        case .done where partial:
            Label(Self.partialWord, systemImage: "exclamationmark.triangle.fill")
                .words(.small).foregroundStyle(Theme.waitingText)
        case .done:
            Label("Done", systemImage: "checkmark.circle.fill")
                .words(.small).foregroundStyle(Theme.goodText)
                .transition(.scale.combined(with: .opacity))
        case .failed:
            Label("Did not work", systemImage: "exclamationmark.circle.fill")
                .words(.small).foregroundStyle(Theme.badText)   // (stage 4c, screens L3) the lighter red in dark mode
        }
    }
}

/// One tile of the update screen's grid (the home builder's screen, which
/// still draws them).
struct BuildTile: View {
    let item: InstallRun.Item
    var small = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject private var textSize = TextSize.shared

    var body: some View {
        VStack(spacing: Theme.pt(small ? 4 : 8)) {
            ZStack(alignment: .bottomTrailing) {
                Image(systemName: item.symbol)
                    .font(Theme.font(small ? 24 : 34, .medium, .default))
                    .foregroundStyle(colour)
                    .frame(width: Theme.pt(small ? 44 : 64), height: Theme.pt(small ? 40 : 64))
                    .symbolEffect(.pulse, options: .repeating, isActive: item.state == .running && !reduceMotion)
                    .symbolEffect(.bounce, value: item.state == .done && !reduceMotion)
                if item.state == .done {
                    Image(systemName: "checkmark.circle.fill")
                        .font(Theme.font(small ? 16 : 22, .regular, .default))
                        .foregroundStyle(.white, Theme.good)
                        .transition(.scale.combined(with: .opacity))
                } else if item.state == .failed {
                    Image(systemName: "exclamationmark.circle.fill")
                        .font(Theme.font(small ? 16 : 22, .regular, .default))
                        .foregroundStyle(.white, .red)
                        .transition(.scale.combined(with: .opacity))
                }
            }
            .accessibilityHidden(true)
            Text(item.label)
                .font(Theme.font(small ? 13 : 15, .semibold))
                .foregroundStyle(item.state == .waiting ? Theme.pendingText : Color.primary)
        }
        .frame(width: Theme.pt(150), height: Theme.pt(small ? 76 : 118))
        .background(CardBackground(corner: small ? 16 : 20, dimmed: item.state == .waiting))
        .opacity(item.state == .waiting ? 0.6 : 1)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.label)
        .accessibilityValue(stateWord)
    }

    private var stateWord: String { Self.stateWord(item) }

    static func stateWord(_ item: InstallRun.Item) -> String {
        switch item.state {
        case .waiting: return "waiting"
        case .running: return "being made now"
        case .done: return "done"
        case .failed: return "did not work"
        }
    }

    /// One tile, as it is read aloud: the words on it, then where it has got to.
    /// (v0.9.5)
    static func said(_ item: InstallRun.Item) -> String {
        item.label + ": " + stateWord(item) + "."
    }

    private var colour: Color {
        switch item.state {
        case .waiting: return .secondary
        case .running: return Theme.accent
        case .done: return Theme.good
        case .failed: return .red
        }
    }
}
