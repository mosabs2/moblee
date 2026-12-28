import SwiftUI
import AppKit

/// (0.18.0, stage 2) A long sentence of the rest's screens drawn as the
/// headline and a line under it, cut after its first full stop, so that the
/// longest ones (a refused commit's, a check-up's, a drop's) leave the screen's
/// own content and its buttons in the window. Read to me still says the whole
/// of it, and the words are the same words. The headline is never shrunk.
enum LongSentence {
    static func split(_ sentence: String) -> (headline: String, lead: String?) {
        guard sentence.count > 60, let stop = firstStop(sentence) else { return (sentence, nil) }
        let rest = String(sentence[stop.upperBound...]).trimmingCharacters(in: .whitespaces)
        guard !rest.isEmpty else { return (sentence, nil) }
        return (String(sentence[..<stop.lowerBound]) + ".", rest)
    }

    /// (0.18.1, review part 3 no. 6) The first ". " outside a quoted name, so
    /// a file called “Dr. Jones notes.pdf” or a wiki called “St. Mary Wiki”
    /// is never cut in two. Curly quotes open and close; a straight one
    /// toggles.
    static func firstStop(_ s: String) -> Range<String.Index>? {
        var depth = 0
        var straight = false
        var i = s.startIndex
        while i < s.endIndex {
            let c = s[i]
            if c == "“" { depth += 1 }
            else if c == "”" { depth = max(0, depth - 1) }
            else if c == "\"" { straight.toggle() }
            else if c == ".", depth == 0, !straight {
                let next = s.index(after: i)
                if next < s.endIndex, s[next] == " " { return i..<s.index(after: next) }
            }
            i = s.index(after: i)
        }
        return nil
    }
}

extension RootContent {
    /// (0.18.0, stage 2) The screens of the rest rebuilt on `MacScreen`, which
    /// reflow and scroll and so ask for the rebuilt screens' smaller window at
    /// the bigger sizes: the update (but not its question of which assistant),
    /// Check my wiki, the existing-wiki screens (but not their question), and
    /// the check-up before a wiki is made. The drop receipt and the example
    /// wiki are said in `rebuilt` itself, since they show over any screen.
    static func restRebuilt(flow: Flow) -> Bool {
        switch flow.mode {
        case .update: return true
        case .clinic: return true
        case .adopt: return true
        case .install: return flow.step == .checkup
        default: return false
        }
    }
}

/// The update of an owner's wiki, shown the same way as the first build, and
/// (next release) the taking-on of a wiki already on this Mac, which runs the
/// same steps with words of its own.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign, out of HomeScreen.swift into
/// a file of its own. The sentence, then the tiles of what is being made, then
/// the buttons, on the plain window. While it runs there is nothing to press,
/// only the tiles turning green (review 1: no greyed "Done" standing for "not
/// yet"). Once it has finished, Done is the one filled button, and the two
/// side trips, the films and Add more, sit beside it as plain ones. Show
/// details, the record of the run, sits under the tiles it is about. Read to
/// me in the toolbar reads the whole screen; the small speakers are gone.
///
/// What it runs is unchanged: the pack's own update (or adopt) through
/// `InstallRun`, started once as the screen arrives, never in a picture file.
struct UpdateScreen: View {
    @EnvironmentObject var flow: Flow
    @EnvironmentObject var home: HomeModel
    @EnvironmentObject var install: InstallRun
    @Environment(\.stillPicture) private var still
    @Environment(\.textScale) private var scale
    @Environment(\.screenWidth) private var screenWidth
    /// (v0.13.0) The two short films, offered once the update has finished, in
    /// place of the tiles while open, as at the end of an install.
    @State private var showingFilms = false
    @State private var filmChosen: Films.Film?
    /// (0.18.1, review part 3 no. 5) Watched so Try again greys while a
    /// dropped file is still being copied in, and a run held for it starts
    /// the moment the copy ends.
    @ObservedObject private var dropped = Dropped.shared
    @State private var waitingForCopy = false
    private var copying: Bool { dropped.inFlight > 0 }
    /// (next release) The same screen runs the taking-on of a wiki already on
    /// this Mac: the same tiles and states, with words of its own.
    enum Purpose { case update, adopt }
    var purpose: Purpose = .update
    @EnvironmentObject var adopt: AdoptModel

    private var failed: Bool { if case .failed = install.phase { return true }; return false }
    private var done: Bool { install.phase == .finished || install.phase == .needsCommit }

    // MARK: - the words

    static let detailsTitle = "Show details"
    static let detailsId = "show-details"
    static let filmsId = "watch-films-update"
    static let addMoreId = "add-more-after-update"

    /// The adopt run's sentence for each phase. `recordNow` is the wiki this
    /// Mac has on record at that moment, so that a run that stopped after the
    /// record was written says so rather than claiming nothing changed.
    static func adoptSentence(phase: InstallRun.Phase, partial: Bool, name: String,
                              recordNowIsIt: Bool, wasItBefore: Bool, talksTo: String? = nil) -> String {
        let n = "“\(OwnWords.standingAlone(name))”"
        switch phase {
        case .finished:
            return partial ? "This Mac now uses \(n), but part of it did not finish. The list shows which."
                           : "This Mac now uses \(n)."
        case .needsCommit:
            // (stage 4b, screens H3) A switch of wiki, not an update, and the
            // words to say go with the main button rather than in the sentence.
            return "This Mac now uses \(n), but the change was not saved into the wiki's history. \(saveWordsLead(talksTo))"
        case .failed:
            if recordNowIsIt && !wasItBefore {
                return "That stopped part-way. Your pages were not touched, and this Mac now uses \(n). Press Try again to finish."
            }
            return "That stopped before it finished. Your pages were not touched."      // (stage 4b, screens L10)
        default:
            return "Setting up your wiki…"
        }
    }

    /// The update's sentence for each phase.
    ///
    /// (v0.9.1) `needsCommit` is its own sentence. The files all landed, so
    /// "the update stopped" would be wrong; the closing commit was refused, so
    /// "up to date" would be a lie. (v0.9.2) A step can finish while one part
    /// inside it does not, and what was skipped is in the record of the run,
    /// which is one press away.
    static func updateSentence(phase: InstallRun.Phase, partial: Bool, unfinished: [String] = [],
                               talksTo: String? = nil) -> String {
        switch phase {
        case .needsCommit:
            return "The new files are in place, but the update was not saved into your wiki's history. \(saveWordsLead(talksTo)) \(thenUpdateAgain)"
        case .finished:
            // (stage 4b, screens H3) The list marks the part that did not
            // finish, so the sentence points at it rather than at nine ticks.
            // (stage 4c, screens M9) And names it, where the run says which,
            // with what to do about it.
            if partial, !unfinished.isEmpty {
                return "Your wiki is updated, except \(namesSaid(unfinished)). Press Try again to finish it."
            }
            return partial
                ? "Your wiki is up to date, but part of the update did not finish. The list shows which."
                : "Your wiki is up to date."
        case .failed(why: "wiki-newer"):
            return HomeScreen.wikiNewerStopped
        case .failed:
            return "The update stopped. Your pages were not touched."
        default:
            return "Updating your wiki…"
        }
    }

    /// (stage 4b, screens H3) A save that did not happen: the owner is handed
    /// the words, which fit the case, and their assistant is opened.
    /// (stage 4c, screens L8) Named as the button is: it copies the words and
    /// opens the assistant in one press.
    /// (0.18.0 review) With the button's own name, and how to paste.
    static func saveWordsLead(_ talksTo: String?) -> String { HomeScreen.pasteSteps(talksTo) }
    /// (0.18.4) The wiki stays on its old version until an update is saved, so
    /// the home screen goes on offering it, and running it finishes the job. That
    /// button is on the home screen, behind this screen's Done.
    static let thenUpdateAgain = "When that is done, come back here, press Done, then press \(HomeScreen.updateTitle) to finish."

    /// The parts that did not finish, as a sentence says them: "its skills",
    /// "its skills and the learning path".
    static func namesSaid(_ titles: [String]) -> String {
        let said = titles.map { $0.prefix(1).lowercased() + $0.dropFirst() }
        return said.count <= 1 ? (said.first ?? "") : said.dropLast().joined(separator: ", ") + " and " + said.last!
    }
    static let tryAgainId = "update-try-again"
    /// (0.18.1) Whether a run must wait for a dropped file still being copied.
    static func mustWaitForCopy(dropsInFlight: Int) -> Bool { dropsInFlight > 0 }
    static let waitingForCopyLine = "Waiting for the file you dropped to finish copying in."
    static func saveWords(_ purpose: Purpose) -> String {
        purpose == .adopt
            ? "Moblee has just set this Mac to use my wiki, but could not save that change into the wiki's history. Please save it for me."
            : "Moblee has just updated my wiki, but could not save the change into its history. Please save it for me."
    }
    static let copyWordsId = "copy-save-words"

    /// What is said once, under the sentence, when the run has finished.
    static func adoptAfterwords(old: String?, oldStillThere: Bool, jobs: String?) -> [String] {
        guard let old else { return [] }
        let o = "“\(OwnWords.standingAlone(old))”"
        var out: [String] = []
        if oldStillThere { out.append("\(o) is still on this Mac. Moblee never deletes it.") }
        // (stage 4c, screens H5 and M10) No job's own name ("reader") on the
        // screen: it goes in the words the button copies for the assistant.
        if let jobs, !jobs.isEmpty {
            out.append("Jobs on a schedule still use \(o). Your assistant can look at them with you.")
        }
        return out
    }

    /// The words that button copies, with the jobs named for the assistant.
    static func jobsWords(old: String, jobs: String) -> String {
        "Some jobs on a schedule still use my old wiki “\(old)” (\(jobs)). Please look at them with me and say whether they should use my wiki now."
    }
    static let jobsWordsId = "copy-jobs-words"

    /// The old wiki's jobs still to ask about: only where the owner left
    /// them running (the box to stop them unticked), as only then can any
    /// still name it (stage 4c, screens L1).
    private var jobsLeft: String? {
        guard purpose == .adopt, done, !adopt.stopOld, let jobs = install.oldWikiJobs, !jobs.isEmpty else { return nil }
        return jobs
    }

    private var adoptName: String { adopt.report?.name ?? "your wiki" }
    private var adoptRecordNowIsIt: Bool {
        guard let path = adopt.report?.path, let now = HomeModel.existingVault(home: flow.home) else { return false }
        return now.standardizedFileURL.resolvingSymlinksInPath().path
            == URL(fileURLWithPath: path).standardizedFileURL.resolvingSymlinksInPath().path
    }
    /// Only the picture-file drawing sets this: the wiki used before is drawn as
    /// still being there, which in a practice home it is not.
    static var drawOldAsPresent = false

    private var adoptAfterwords: [String] {
        guard purpose == .adopt, done, let r = adopt.report else { return [] }
        let stillThere = Self.drawOldAsPresent || (r.recorded.map { FileManager.default.fileExists(atPath: $0) } ?? false)
        return Self.adoptAfterwords(old: r.oldName, oldStillThere: stillThere, jobs: jobsLeft)
    }

    private var sentence: String {
        if showingFilms { return filmChosen?.title ?? HandoffScreen.filmsSentence }
        if purpose == .adopt {
            return Self.adoptSentence(phase: install.phase, partial: install.partial, name: adoptName,
                                      recordNowIsIt: adoptRecordNowIsIt, wasItBefore: adopt.report?.isCurrent ?? false,
                                      talksTo: (adopt.assistant ?? .claude).talksTo)
        }
        return Self.updateSentence(phase: install.phase, partial: install.partial, unfinished: unfinished.map(\.label),
                                   talksTo: home.assistant.talksTo)
    }

    /// (stage 4c, screens M8 and M9) The parts of a finished run that did not
    /// wholly finish: all the list shows then, under the count, so the one row
    /// that matters is never below the window's edge behind eight ticks.
    private var unfinished: [InstallRun.Item] {
        guard done, install.partial else { return [] }
        return install.items.filter { $0.state != .done || install.partialSteps.contains($0.key) }
    }

    /// The record of the run is offered whenever there is something to read
    /// about, not only on a failure. Before v0.9.1 a refused commit reached the
    /// owner as a green screen with no way through to the one file that said so.
    private var offersDetails: Bool { failed || install.phase == .needsCommit || install.partial }

    /// (0.14.0) Once it has finished, the way to everything else the wiki can
    /// have. Not when the update has just asked for ChatGPT's trust: that
    /// screen comes first, and this one must not open over it.
    private var offersAddMore: Bool { install.phase == .finished && !showingFilms && !install.trustNeeded }

    /// (v0.13.0) Every owner who updates is offered the two films, as a new
    /// owner is at the end of the install: see `filmsPlace`, below.
    /// Where the films are offered on a finished update. With a job paused on
    /// the home screen behind it, the films used to come first and the job's
    /// card only after Done. So when something waits, the films go quiet under the list, as they do
    /// on a save that did not happen, and the main button goes to what waits.
    enum FilmsPlace: Equatable { case none, button, quiet }
    static func filmsPlace(phase: InstallRun.Phase, purpose: Purpose, needsYou: String?) -> FilmsPlace {
        guard purpose == .update, phase == .finished || phase == .needsCommit else { return .none }
        return (phase == .needsCommit || needsYou != nil) ? .quiet : .button
    }

    /// What the home screen has waiting for the owner, in the home screen's
    /// own words ("One thing needs you."), said under a finished update's
    /// sentence. Only when a card's own button would be the home screen's
    /// main one (a thing to add or switch on, or one to say is done): a list
    /// of things that cannot be added asks nothing of the owner here.
    static func needsYou(_ home: HomeModel, phase: InstallRun.Phase, purpose: Purpose) -> String? {
        guard purpose == .update, phase == .finished, HomeScreen.showsTiles(home) else { return nil }
        let shown = HomeScreen.shown(from: home.tiles)
        guard HomeScreen.mainTile(shown) != nil || HomeScreen.doneMainTile(shown) != nil else { return nil }
        return HomeScreen.sentence(home)
    }
    static let showMeTitle = "Show me"
    static let needsYouId = "update-needs-you"

    /// The main button on a finished update: Done, or Show me, which goes to
    /// the home screen where the waiting card is.
    static func mainTitle(needsYou: String?) -> String { needsYou == nil ? "Done" : showMeTitle }

    private var needsYou: String? { Self.needsYou(home, phase: install.phase, purpose: purpose) }
    private var filmsPlace: FilmsPlace {
        showingFilms ? .none : Self.filmsPlace(phase: install.phase, purpose: purpose, needsYou: needsYou)
    }

    /// Along the foot, in reading order: the quiet way out, the side trips, and
    /// the main button at the end. Nothing while the run is still going.
    private var buttons: [ScreenButton] {
        if showingFilms {
            return [ScreenButton(id: "main-button", title: "Done", kind: .main) { backHome() }]
        }
        if failed {
            // (0.18.4) Trying again changes nothing until the app is updated.
            let newer = purpose == .update && install.phase == .failed(why: "wiki-newer")
            var out = [
                // (stage 4c, cold review N7) No Escape: it puts the update off.
                ScreenButton(id: "quiet", title: "Not now", kind: .quiet) {
                    if purpose == .update { home.updateSetAside = true }
                    backHome()
                },
                ScreenButton(id: newer ? Self.tryAgainId : "main-button", title: "Try again",
                             kind: newer ? .secondary : .main, enabled: !copying) { start() },
            ]
            if newer {
                out.append(ScreenButton(id: "main-button", title: HomeScreen.updateMobleeTitle, kind: .main) { HomeScreen.updateMoblee() })
            }
            return out
        }
        guard done else { return [] }
        var out: [ScreenButton] = []
        // (stage 4c, screens M5) On a save that did not happen, the films are
        // a quiet link above, so the two buttons that matter sit in one row.
        // (next release) So too when something waits for the owner at home.
        if filmsPlace == .button {
            out.append(ScreenButton(id: Self.filmsId, title: Films.offerTitle, symbol: "play.rectangle",
                                    kind: .secondary) {
                withAnimation(.easeInOut(duration: 0.25)) { showingFilms = true }
            })
        }
        if offersAddMore {
            out.append(ScreenButton(id: Self.addMoreId, title: AddMore.wayIn, symbol: "plus", kind: .secondary) {
                backHome(); home.openAddMore()
            })
        }
        if install.phase == .needsCommit {
            // (stage 4b, screens H3) The thing to do is the main button.
            let assistant = purpose == .adopt ? (adopt.assistant ?? .claude) : home.assistant
            out.append(ScreenButton(id: "done-later", title: "Done", kind: .secondary) { backHome() })
            out.append(ScreenButton(id: Self.copyWordsId, title: HomeScreen.copyAndOpen(assistant.talksTo),
                                    trailingSymbol: HomeScreen.outward, kind: .main) {
                HomeScreen.copyWordsAndOpen(Self.saveWords(purpose), chatgpt: assistant == .chatgpt,
                                            flow: flow, home: home)
            })
            return out
        }
        // (stage 4c, screens M10) The old wiki's jobs, taken to the assistant
        // with the words to say.
        if let jobs = jobsLeft, let old = adopt.report?.oldName {
            let assistant = adopt.assistant ?? .claude
            out.append(ScreenButton(id: Self.jobsWordsId, title: HomeScreen.copyAndOpen(assistant.talksTo),
                                    trailingSymbol: HomeScreen.outward, kind: .secondary) {
                HomeScreen.copyWordsAndOpen(Self.jobsWords(old: old, jobs: jobs), chatgpt: assistant == .chatgpt,
                                            flow: flow, home: home)
            })
        }
        // (next release) With something waiting at home, the main button
        // says so and goes there: the same way home as Done.
        out.append(ScreenButton(id: "main-button", title: Self.mainTitle(needsYou: needsYou), kind: .main) { backHome() })
        return out
    }

    /// Everything Read to me says: the sentence, the line under it, the tiles
    /// one by one, Show details, then the buttons by name.
    private var speech: Speech {
        var said = Speech(sentence)
        if showingFilms {
            if filmChosen == nil { said = said + Speech(Films.all.map(\.title).joined(separator: ". ") + ".") }
        } else {
            let after = adoptAfterwords
            if !after.isEmpty { said = said + Speech(after.joined(separator: " ")) }
            if let needsYou { said = said + Speech(needsYou) }
            if !unfinished.isEmpty {
                said = said + Speech(Self.doneCount(install) + " Not finished: "
                                     + unfinished.map(\.label).joined(separator: ", ") + ".")
            } else {
                said = said + (allDone ? Speech(Self.doneCount(install)) : BuildScreen.listSpeech(install))
            }
            if offersDetails {
                let under = (!unfinished.isEmpty && purpose == .update) ? "\(Self.detailsTitle), and Try again" : Self.detailsTitle
                said = said + Speech("Under them: \(under).")
            }
            if filmsPlace == .quiet { said = said + Speech("And \(Films.offerTitle).") }
        }
        let names = buttons.map(\.title)
        if !names.isEmpty {
            said = said + Speech((names.count == 1 ? "Button: " : "Buttons: ") + names.joined(separator: ", and ") + ".")
        }
        return said
    }

    /// Every part was made and none failed: the tiles have nothing left to say
    /// one by one. A run with a part that did not finish keeps them, so the
    /// owner can see which.
    private var allDone: Bool {
        done && !install.partial && !install.items.isEmpty && install.items.allSatisfy { $0.state == .done }
    }

    /// (stage 4b, screens L1 and H3) No number, which differed from one run
    /// to the next, and never a plain "all in place" beside a save that did
    /// not happen.
    static func doneCount(_ install: InstallRun) -> String {
        // (stage 4c) A part that did not wholly finish is not counted as in place.
        let made = install.items.filter { $0.state == .done && !install.partialSteps.contains($0.key) }.count
        if install.phase == .needsCommit { return "Every part is in place, but not yet saved." }
        return made == install.items.count ? "Every part is in place." : "\(made) of \(install.items.count) parts are in place."
    }

    // MARK: - the screen

    var body: some View {
        MacScreen(headline: LongSentence.split(sentence).headline, lead: LongSentence.split(sentence).lead,
                  subline: needsYouLine ?? afterwordsLine, speech: speech, buttons: buttons, growsWindow: true) {
            if showingFilms {
                FilmsPanel(chosen: $filmChosen)
            } else {
                VStack(spacing: Room.of(12, scale)) {
                    if allDone {
                        // Every part in place: one large tick and the count,
                        // as drawing A-08 says Added, rather than nine green
                        // tiles that say the same thing nine times over.
                        ScreenSymbol(symbol: install.phase == .needsCommit ? "exclamationmark.triangle" : "checkmark",
                                     colour: install.phase == .needsCommit ? Theme.waitingText : Theme.goodText)
                        Text(Self.doneCount(install)).words(.lead).foregroundStyle(.secondary)
                            .accessibilityIdentifier("update-count")
                    } else {
                        // (stage 4b, screens M6) The first build's list, with
                        // its count, for every run of the same kind: no grid of
                        // tiles, and a part that did not wholly finish marked
                        // and named on its own line (screens H3).
                        // (stage 4c, screens M8 and M9) A finished run that
                        // did not wholly finish lists only what did not, under
                        // the count of what did.
                        let shown = unfinished.isEmpty ? install.items : unfinished
                        if !unfinished.isEmpty {
                            Text(Self.doneCount(install)).words(.lead).foregroundStyle(.secondary)
                                .accessibilityIdentifier("update-count")
                        }
                        RowList(width: 520) {
                            ForEach(Array(shown.enumerated()), id: \.element.id) { i, item in
                                if i > 0 { Divider().padding(.leading, Room.of(60, scale)) }
                                BuildRow(item: item, partial: install.partialSteps.contains(item.key))
                            }
                        }
                        .accessibilityElement(children: .contain)
                        .accessibilityIdentifier("update-tiles")
                    }
                    // (stage 4c, screens M5) The films, quiet, where the save
                    // did not happen and the buttons hold only what matters.
                    // (next release) And where something waits at home.
                    if filmsPlace == .quiet {
                        MobleeButton(title: Films.offerTitle, symbol: "play.rectangle", kind: .quiet, id: Self.filmsId) {
                            withAnimation(.easeInOut(duration: 0.25)) { showingFilms = true }
                        }
                    }
                    if !done && !failed {
                        VStack(spacing: Room.of(6, scale)) {
                            ProgressView(value: Double(BuildScreen.done(install.items)),
                                         total: Double(max(install.items.count, 1)))
                                .frame(maxWidth: 520 * scale)
                            Text(BuildScreen.countLine(install.items)).words(.small).foregroundStyle(.secondary)
                        }
                        .padding(.horizontal, 28)
                        .accessibilityElement(children: .combine)
                        .accessibilityLabel("Working. " + BuildScreen.countLine(install.items))
                    }
                    // (0.18.1 words review) Why Try again is grey, or why the
                    // run has not started yet.
                    if copying && (failed || done || waitingForCopy) {
                        Text(Self.waitingForCopyLine).words(.body).foregroundStyle(Theme.waitingText)
                            .multilineTextAlignment(.center)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("update-waiting-for-copy")
                    }
                    if offersDetails {
                        HStack(spacing: Room.of(12, scale)) {
                            MobleeButton(title: Self.detailsTitle, symbol: "doc.text.magnifyingglass", kind: .secondary,
                                         id: Self.detailsId) { install.showDiary() }
                            // (stage 4c, screens M9) What to do about a part
                            // that did not finish: run the update again.
                            if !unfinished.isEmpty && purpose == .update {
                                MobleeButton(title: "Try again", symbol: "arrow.clockwise", kind: .secondary,
                                             id: Self.tryAgainId, enabled: !copying) { start() }
                            }
                        }
                    }
                }
                .padding(.horizontal, 28)
            }
        }
        .toolbar {
            // Inside the films, the way back is the toolbar's: from a film to
            // the two, and from the two to the update's own result.
            if showingFilms {
                ToolbarItem(placement: .navigation) {
                    BackButton {
                        withAnimation(.easeInOut(duration: 0.25)) {
                            if filmChosen != nil { filmChosen = nil } else { showingFilms = false }
                        }
                    }
                }
            }
        }
        .onAppear {
            guard !still, install.phase == .idle else { return }
            start()
        }
        .onChange(of: install.phase) { _, now in
            // (next release) The waiting list read again as the update ends,
            // so a job waiting for the owner is said here, ahead of the films.
            guard !still, now == .finished, purpose == .update else { return }
            home.rereadWaiting()
        }
        .onChange(of: dropped.inFlight) { _, now in
            guard now == 0, waitingForCopy else { return }
            waitingForCopy = false
            start()
        }
    }


    /// (next release) What waits for the owner at home, said under a finished
    /// update's sentence in the colour of a thing waiting.
    private var needsYouLine: AnyView? {
        guard let needsYou, !showingFilms else { return nil }
        return AnyView(
            Text(needsYou)
                .words(.body)
                .foregroundStyle(Theme.waitingText)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier(Self.needsYouId))
    }

    /// (next release) Said once, when a wiki has been taken on: the wiki used
    /// before is still there, and any jobs still named after it.
    private var afterwordsLine: AnyView? {
        let lines = adoptAfterwords
        guard !lines.isEmpty, !showingFilms else { return nil }
        return AnyView(
            Text(lines.joined(separator: " "))
                .words(.body)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("adopt-afterwords"))
    }

    private func start() {
        // (0.18.1, review part 3 no. 5) Never over a file still being copied
        // in: the run saves the wiki's history, and a half-copied file saved
        // there cannot be undone. Try again is greyed meanwhile; a run that
        // was due to start (a take-over beginning) waits and starts when the
        // copy ends.
        if Self.mustWaitForCopy(dropsInFlight: AppDelegate.dropsInFlight) { waitingForCopy = true; return }
        // (stage 4b, an older fault the cold review found) With nothing to run
        // it on, the screen says the run stopped and offers its way out,
        // where it used to spin "Updating your wiki…" for ever with no button.
        if purpose == .adopt {
            guard let r = adopt.report, let pack = flow.bundledPack, let answer = adopt.assistant else {
                install.phase = .failed(why: "no-pack"); return
            }
            install.startAdopt(home: flow.home, vault: URL(fileURLWithPath: r.path, isDirectory: true),
                               bundledPack: pack, assistant: answer, stopOldActions: adopt.stopOld && r.oldName != nil)
            return
        }
        guard let vault = home.vault, let pack = flow.bundledPack else { install.phase = .failed(why: "no-pack"); return }
        // The answer, if this update asked which assistant first; nothing if it did not.
        install.startUpdate(home: flow.home, vault: vault, bundledPack: pack, answered: flow.updateAssistant)
    }

    private func backHome() {
        // (next release) The adopt run goes home to the wiki now on record, made
        // afresh, or back to the chooser where nothing is on record yet.
        if purpose == .adopt { flow.leaveAdopt(); return }
        // An update that said ChatGPT is waiting for the owner's trust (it added
        // the guard's entry to ChatGPT's hooks list) shows the Trust screen even
        // if the owner put it off earlier in this opening of the app: that was
        // an answer about the entry as it was. An update that only replaced the
        // guard file says no such thing, and nothing is shown.
        if install.trustNeeded { home.trustSetAside = false }
        home.load(home: flow.home, bundledPack: flow.bundledPack)
        flow.mode = .home
    }
}
