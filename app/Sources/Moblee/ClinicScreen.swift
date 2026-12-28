import SwiftUI
import AppKit

/// (v0.9.6) The screen Check my wiki leads to.
///
/// It has four things to say and says them in this order: something is
/// happening; whether the wiki looks healthy; that the report is saved and
/// where; and what to do with it. The health card sits in the middle of it,
/// because that is what the card was built for — one screen for whoever is
/// helping the owner — and because it is the screen an owner can photograph and
/// send if everything else fails them.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign. While the check-up runs
/// there is nothing to press, only the words saying it is working. Once it has
/// finished, Done is the one filled button and Show the report sits beside it;
/// on a wiki in a Hub, Send report to the keeper is the card's own button,
/// under it. Read to me reads the whole card; the card's speaker is gone.
struct ClinicScreen: View {
    @EnvironmentObject var flow: Flow
    @EnvironmentObject var home: HomeModel
    @ObservedObject var clinic: Clinic
    @Environment(\.stillPicture) private var still
    @Environment(\.textScale) private var scale
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    static let doneId = "main-button"
    static let reportId = "show-report"
    static let sendId = "send-to-keeper"

    private var buttons: [ScreenButton] {
        guard Clinic.canGoOn(clinic.state) else { return [] }
        var out: [ScreenButton] = []
        if let report = Clinic.quietWords(for: clinic.state) {
            out.append(ScreenButton(id: Self.reportId, title: report, symbol: "doc.text.magnifyingglass",
                                    kind: .secondary) { clinic.showTheFile() })
        }
        // (v0.13.0) Held while a check-up is being sent to the Hub's keeper.
        out.append(ScreenButton(id: Self.doneId, title: "Done", kind: .main, enabled: !clinic.sending) {
            clinic.forget()
            flow.mode = .home
        })
        return out
    }

    /// Everything Read to me says on this screen, in order. A function of what
    /// is drawn, so a check can read it back.
    static func speech(_ state: Clinic.State, sendTo: String?, buttons: [String]) -> Speech {
        var said = Speech(Clinic.sentence(for: state))
        switch state {
        case .idle, .running:
            said = said + Speech(takesAFewSeconds)
        case .finished(let done):
            said = said + Speech(Self.said(done.card, saved: done.savedAs != nil, keeper: sendTo != nil))
            if done.savedAs != nil, let sendTo { said = said + Speech("Under the card: \(Hub.sendTitle(to: sendTo)).") }
        default:
            break
        }
        if !buttons.isEmpty {
            said = said + Speech((buttons.count == 1 ? "Button: " : "Buttons: ") + buttons.joined(separator: ", and ") + ".")
        }
        return said
    }

    private var sendTo: String? {
        guard clinic.sendResult == nil, home.hub != nil else { return nil }
        return Hub.recipient(home.hub)?.name
    }

    var body: some View {
        MacScreen(headline: LongSentence.split(Clinic.sentence(for: clinic.state)).headline,
                  lead: LongSentence.split(Clinic.sentence(for: clinic.state)).lead,
                  speech: Self.speech(clinic.state, sendTo: sendTo, buttons: buttons.map(\.title)),
                  buttons: buttons, growsWindow: true) {
            Group {
                switch clinic.state {
                case .idle, .running:
                    working
                case .finished(let done):
                    found(done.card, saved: done.savedAs != nil)
                case .noWiki:
                    ScreenSymbol(symbol: "books.vertical")
                case .couldNotCheck:
                    ScreenSymbol(symbol: "exclamationmark.triangle", colour: Theme.waitingText)
                }
            }
            .padding(.horizontal, 28)
        }
        // The check-up starts as the screen arrives, the way an update does. A
        // picture file draws whatever state it was asked for and runs nothing.
        .onAppear {
            guard !still, clinic.state == .idle else { return }
            // (0.18.3) A Not now for the history's card lasts until the next
            // check-up: this one.
            home.historySetAside = false
            clinic.begin(home: flow.home, vault: home.vault, pack: pack,
                         wikiVersion: home.wikiVersion, packVersion: home.packVersion)
        }
    }

    /// The Moblee folder this Mac uses. The app settles its own pack there and
    /// keeps the note of where it is pointing at it, so this is the same folder
    /// the owner's assistant and the check-up itself would find.
    private var pack: URL? {
        let note = flow.home.appendingPathComponent(".config/moblee/package-path")
        if let text = try? String(contentsOf: note, encoding: .utf8) {
            let path = text.trimmingCharacters(in: .whitespacesAndNewlines)
            if !path.isEmpty, FileManager.default.fileExists(atPath: path) {
                return URL(fileURLWithPath: path, isDirectory: true)
            }
        }
        return HomeModel.mobleePacks(home: flow.home).last ?? flow.bundledPack
    }

    private var working: some View {
        VStack(spacing: Room.of(16, scale)) {
            ScreenSymbol(symbol: "stethoscope")
                .symbolEffect(.pulse, options: .repeating, isActive: !reduceMotion && !still)
            Text(Self.takesAFewSeconds)
                .words(.lead)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            ProgressView().controlSize(.small).accessibilityLabel("Working")
        }
    }

    static let takesAFewSeconds = "This takes a few seconds. Nothing is being changed."

    /// The health card, drawn from the same facts the card itself is printed
    /// from: the headline, what is wrong worst first with its field-guide code,
    /// what could not be checked, and what to do next. The card's own text goes
    /// into the report word for word; this is the same thing at a size an owner
    /// can read across a room, with the line under it saying what to do with the
    /// file. The words wrap rather than shrink, and the screen scrolls if the
    /// biggest words need more room than the window has.
    private func found(_ card: Clinic.Card, saved: Bool) -> some View {
        VStack(spacing: Room.of(12, scale)) {
            VStack(alignment: .leading, spacing: Room.of(8, scale)) {
                HStack(spacing: Room.of(8, scale)) {
                    Image(systemName: card.healthy ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                        .foregroundStyle(card.healthy ? Theme.good : Theme.waiting)
                        .accessibilityHidden(true)
                    Text(Self.cardTitle).words(.title)
                    Spacer(minLength: 0)
                }
                Text(card.headline).words(.body)
                    .fixedSize(horizontal: false, vertical: true)
                // (v0.10.0) One line, under the headline, in the check-up's own
                // words: whether the wiki saves itself after every reply. Drawn
                // here and not among the findings below because it is not a
                // fault — it is as often "yes" — and because nothing that is
                // right ever reaches that list.
                if !card.saving.isEmpty {
                    Text(card.saving).words(.small).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !card.hub.isEmpty {
                    Text(Self.hubSaid(card.hub)).words(.small).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                ForEach(Array(Self.rowsShown(card).enumerated()), id: \.offset) { _, row in line(row) }
                if let more = Self.andMore(shown: Self.rowsShown(card).count, of: Self.rowsThereAre(card)) {
                    Text(more).words(.small).foregroundStyle(.secondary)
                }
                if let first = card.actions.first.map(Self.onThisScreen) {
                    HStack(alignment: .firstTextBaseline, spacing: Room.of(8, scale)) {
                        Image(systemName: "arrow.forward.circle.fill")
                            .foregroundStyle(Theme.blue)
                            .accessibilityHidden(true)
                        Text(first).words(.body)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.top, Room.of(2, scale))
                }
            }
            .padding(Room.of(18, scale))
            .frame(maxWidth: 600 * scale, alignment: .topLeading)
            .background(ContentCard(corner: 14))
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("health-card")
            // (v0.9.6) Only when there is a file to send. Where the report could
            // not be saved, the sentence above asks for a photograph instead, and
            // this line under it contradicted that.
            if saved {
                // (stage 4b, screens L8) Not above "Send report to Kim": with a
                // keeper known, the button says who it goes to.
                if Hub.recipient(home.hub) == nil && card.state != "healthy" {
                    Text(Clinic.sendIt).words(.body).foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                }
                // (v0.13.0) On a wiki in a Hub, the same report can go to the
                // Hub's keeper in one press, so a fault reaches whoever looks
                // after Moblee without WhatsApp. Only ever on the owner's press.
                if let to = Hub.recipient(home.hub) {
                    if let result = clinic.sendResult {
                        Label(Hub.sentSentence(result, to: to.name),
                              systemImage: result == .sent ? "checkmark.circle.fill" : "info.circle")
                            .words(.body)
                            .foregroundStyle(result == .sent ? Theme.goodText : .secondary)
                            .accessibilityIdentifier("hub-send-result")
                    } else if let hub = home.hub {
                        MobleeButton(title: clinic.sending ? Hub.sendingTitle : Hub.sendTitle(to: to.name),
                                     symbol: "paperplane", kind: .secondary, id: Self.sendId,
                                     enabled: !clinic.sending) { clinic.sendToKeeper(hub: hub) }
                            .accessibilityHint(Hub.sendSaid(to: to.name))
                        // (stage 4b, cold review L5) Who can read it, said before
                        // it goes, where everyone can see it.
                        Text(Hub.sendSaid(to: to.name)).words(.small).foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityHidden(true)
                    }
                }
            }
        }
    }

    static let cardTitle = "Moblee health card"
    /// How many findings fit on this screen. The card itself holds five and two,
    /// and a window is shorter than a terminal, so this shows fewer and says how
    /// many it is not showing, exactly as the card does. Every one of them is in
    /// the report, which is the thing that gets sent.
    static let mostRows = 3

    /// What is worth the owner's eye, worst first: the things that are wrong,
    /// and, only when nothing is wrong, the things that could not be checked.
    /// Never both — the headline already counts what could not be checked, and a
    /// screen that lists two kinds of finding at once asks a person who does not
    /// read much to read twice as far.
    static func rowsShown(_ card: Clinic.Card) -> [Clinic.Card.Row] {
        Array((card.wrong.isEmpty ? card.unchecked : card.wrong).prefix(mostRows))
    }

    static func rowsThereAre(_ card: Clinic.Card) -> Int {
        card.wrong.isEmpty ? card.uncheckedTotal : card.wrongTotal
    }

    /// (v0.9.6) It used to end "all of them in the report", and that was not
    /// true. The card the check-up hands over holds five findings at most, so
    /// with nine things wrong the screen promised the owner a report with nine
    /// in it and the report carried five. The sentence the whole feature rests
    /// on is "send that file"; it must not oversell what is in the file.
    static func andMore(shown: Int, of total: Int) -> String? {
        total > shown ? "and \(total - shown) more. The full check-up lists every one." : nil
    }

    /// Everything on the card, in the order it is drawn, as Read to me reads
    /// it. Worked out here beside the drawing, so the two cannot drift apart,
    /// and static so a check can read it back.
    /// `keeper`: (0.18.1, review part 3 no. 8) the wiki is in a Hub with a
    /// keeper, so the screen shows "Send report to …" and not the email line,
    /// and Read to me leaves the email line out too.
    static func said(_ card: Clinic.Card, saved: Bool = true, keeper: Bool = false) -> String {
        var out = [cardTitle + ". " + card.headline]
        if !card.saving.isEmpty { out.append(card.saving) }
        if !card.hub.isEmpty { out.append(hubSaid(card.hub)) }
        out += rowsShown(card).map { guardNamed($0.line) }
        if let more = andMore(shown: rowsShown(card).count, of: rowsThereAre(card)) { out.append(more) }
        if let first = card.actions.first.map(onThisScreen) { out.append("What to do next. " + first) }
        if saved && card.state != "healthy" && !keeper { out.append(Clinic.sendIt) }
        return out.joined(separator: " ")
    }

    /// (stage 4) The check-up's own card is the shared text: it is printed in
    /// Terminal, saved in the report and sent to a helper, and there "Open the
    /// Moblee app" is right. On this screen the owner is already in the app,
    /// so that one line is said for where they are. The report keeps the
    /// card's own words.
    static let openTheAppPrefix = "Open the Moblee app"
    static let offeredAtHome = "\(HomeScreen.repairTitle), or the update, is offered on the home screen when it can help."
    static func onThisScreen(_ action: String) -> String {
        action.hasPrefix(openTheAppPrefix) ? offeredAtHome : action
    }

    /// (stage 4c, screens M4) The app calls it "the safety guard" everywhere;
    /// the check-up's card says "the delete guard", which the report sent to
    /// a helper keeps. On this screen it is said the app's way.
    static func guardNamed(_ line: String) -> String {
        line.replacingOccurrences(of: "The delete guard", with: "The safety guard")
            .replacingOccurrences(of: "the delete guard", with: "the safety guard")
    }

    /// (stage 4c, screens H5) The card's Hub line without the Hub page's
    /// version number, which is for the helper and stays in the report.
    static func hubSaid(_ line: String) -> String {
        guard let cut = line.range(of: "; the Hub's page is version") else { return line }
        return String(line[..<cut.lowerBound]) + "."
    }

    /// One finding: its entry in the companion's field guide, then the finding.
    /// (0.18.0) The line wraps rather than shrinking: the card is as tall as
    /// what is on it, and the screen scrolls when it must.
    /// (stage 4b, screens H5) The plain sentence first, so an owner reads the
    /// card without the codes; the code after it, small and grey, for the
    /// helper who reads it (it was first, in blue, and looked like a link).
    /// (0.18.0 review) The codes are off the screen altogether: they meant
    /// nothing to the owner, and the report the helper reads keeps them.
    private func line(_ row: Clinic.Card.Row) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Room.of(8, scale)) {
            Image(systemName: "circle.fill").font(.system(size: (6 * scale).rounded()))
                .foregroundStyle(.secondary).accessibilityHidden(true)
            Text(Self.guardNamed(row.line)).words(.small)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
    }
}
