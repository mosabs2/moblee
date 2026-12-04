import SwiftUI
import AppKit

/// (next release) A wiki that is already on this Mac.
///
/// THE FAULT THIS EXISTS FOR. The app knows a wiki only by the record
/// ~/.config/moblee/vault-path, which is this Mac's and which no sync tool
/// carries. On a second Mac whose wiki arrived by Obsidian Sync the app saw no
/// record, did a first install, and quietly made "<Name> Wiki 2" beside the real
/// one. There was no way at all to use the wiki that was already there.
///
/// One engine, two faces: everything here is drawn from what the pack's own
/// scripts/existing-wiki.py says (`find`, `check`, then `adopt`, which runs
/// through `InstallRun`), and nothing is decided by the app that the script
/// does not decide the same way when it is run from Terminal.
@MainActor
final class AdoptModel: ObservableObject {
    /// Where the owner came from, which decides where the quiet way out goes.
    enum Entry { case firstRun, welcome, menu, promise }
    enum Stage: Equatable { case looking, chooser, checking, report, noAnswer, question, running }

    struct Found: Identifiable, Equatable {
        let path: String
        let name: String
        let version: String
        let pages: Int
        let current: Bool
        let untouched: Bool
        var id: String { path }
    }

    /// What `check` said about one folder.
    struct Report: Equatable {
        var status: String
        var path: String
        var name: String
        var wikiVersion = ""
        var pages = 0
        var rulesShape = "claude-or-both"
        var recorded: String?
        var isCurrent = false
        var olderThanPack = false
        var hub = false
        var protectedFolder = false
        var icloud = false
        /// (0.18.1) Refused because it arrived with its history already in
        /// it, wherever it sits (Syncthing, an older Dropbox folder).
        var historyArrived = false
        var oldUntouched = false
        /// (F4) A run for this wiki stopped part-way: the screen offers to finish it.
        var unfinished = false
        /// (F5) No version file and no page that proves one: perhaps a wiki
        /// made long ago and never updated.
        var maybeOld = false
        /// (F1) The files a wiki of this version has that have not arrived.
        var missing: [String] = []

        @MainActor static func from(_ d: [String: Any]) -> Report? {
            guard let status = d["status"] as? String, let path = d["path"] as? String else { return nil }
            var r = Report(status: status, path: path,
                           name: HomeModel.plain(d["name"] as? String ?? URL(fileURLWithPath: path).lastPathComponent, limit: 80))
            r.wikiVersion = HomeModel.versionNumber(d["wiki_version"] as? String ?? "")
            r.pages = d["pages"] as? Int ?? 0
            r.rulesShape = d["rules_shape"] as? String ?? "claude-or-both"
            r.recorded = d["recorded"] as? String
            r.isCurrent = d["is_current"] as? Bool ?? false
            r.olderThanPack = d["older_than_pack"] as? Bool ?? false
            r.hub = d["hub"] as? Bool ?? false
            r.protectedFolder = d["protected_folder"] as? Bool ?? false
            r.icloud = d["icloud"] as? Bool ?? false
            r.historyArrived = d["history_arrived"] as? Bool ?? false
            r.oldUntouched = d["old_untouched"] as? Bool ?? false
            r.unfinished = d["unfinished"] as? Bool ?? false
            r.maybeOld = d["maybe_old"] as? Bool ?? false
            // Names of files in the wiki, shown to the owner: plain, short, and few.
            r.missing = ((d["missing"] as? [Any]) ?? []).compactMap { $0 as? String }
                .map { HomeModel.plain($0, limit: 80) }.filter { !$0.isEmpty }.prefix(20).map { $0 }
            return r
        }

        /// The wiki used before, when it is a different one: the one Moblee
        /// will stop using.
        var oldName: String? {
            guard !isCurrent, let recorded, !recorded.isEmpty else { return nil }
            return URL(fileURLWithPath: recorded).lastPathComponent
        }
    }

    @Published var stage: Stage = .looking
    @Published var entry: Entry = .firstRun
    @Published var found: [Found] = []
    /// Whether `found` is an answer from the engine. False until `find` has
    /// answered once.
    @Published private(set) var answered = false
    @Published var report: Report?
    /// "Also stop its automatic actions", on by default only when the wiki used
    /// before was made by an install and never used.
    @Published var stopOld = false
    /// (F6) The owner's word that no other Mac uses this wiki, or that Moblee
    /// there is already updated. Off until ticked; asked only of an older wiki.
    @Published var otherMacConfirmed = false
    /// (0.18.1) The owner's word that nothing but Obsidian Sync keeps this
    /// wiki in step, asked only of a wiki that came with its history.
    @Published var historyConfirmed = false
    /// The answer to "Which assistant do you use?", always asked here: a
    /// choice on record on this Mac may have been made for another wiki.
    @Published var assistant: Assistant?
    /// The folder last chosen, for Look again and Try again. (Set directly
    /// only by the picture-file drawing.)
    var chosen: URL?
    private var finding = false

    /// How long the engine is given before the screen says it did not answer.
    static let patience: TimeInterval = 25

    /// (F4) Whether the engine's note says a run taking on this wiki stopped
    /// part-way. A small file read once at opening; anything unreadable is no.
    static func unfinished(home: URL, vault: URL) -> Bool {
        let note = home.appendingPathComponent(".config/moblee/adopt-pending")
        guard let data = try? Data(contentsOf: note), data.count < 20_000,
              let d = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              d["state"] as? String == "pending", let wiki = d["wiki"] as? String else { return false }
        func same(_ u: URL) -> String { u.standardizedFileURL.resolvingSymlinksInPath().path }
        return same(URL(fileURLWithPath: wiki)) == same(vault)
    }

    /// "Not now" on the offer to finish: the app stops asking at every
    /// opening. The note keeps the wiki used before, so choosing this wiki
    /// again from the menu still offers to finish it and to stop that one's
    /// automatic actions.
    static func setAsideUnfinished(home: URL) {
        let note = home.appendingPathComponent(".config/moblee/adopt-pending")
        guard let data = try? Data(contentsOf: note), data.count < 20_000,
              var d = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              d["state"] as? String == "pending" else { return }
        d["state"] = "set-aside"
        guard let out = try? JSONSerialization.data(withJSONObject: d) else { return }
        try? out.write(to: note, options: .atomic)
    }

    static func script(_ pack: URL) -> String { pack.appendingPathComponent("scripts/existing-wiki.py").path }

    /// The engine's own arguments for `find`, kept here so the logic check can
    /// ask for them.
    static func findArguments(except: URL?) -> [String] {
        ["find", "--json"] + (except.map { ["--except", $0.path] } ?? [])
    }

    static func checkArguments(folder: URL, packVersion: String) -> [String] {
        ["check", "--vault", folder.path, "--pack-version", packVersion, "--json"]
    }

    /// Looks for wikis in the background. Runs once at a time; `then` is called
    /// whatever happens, with `found` empty when the engine did not answer.
    ///
    /// (fix round, F3) A look already running when another is asked for is not
    /// started twice, but the second asker is never dropped: every `then`
    /// waits for that one answer and is called when it comes. Dropping it left
    /// a first opening on "Looking…" for good when Next was pressed while the
    /// check-up's own look was still running.
    func find(home: URL, pack: URL?, except: URL?, then: @escaping @MainActor () -> Void = {}) {
        guard let pack else { takeAnswer([]); then(); return }
        waiting.append(then)
        guard !finding else { return }
        finding = true
        EngineTask.output(of: "/usr/bin/python3", [Self.script(pack)] + Self.findArguments(except: except),
                          home: home, timeout: Self.patience) { [weak self] code, data in
            // (0.18.1, review part 3 no. 7) A look that failed or ran out of
            // time is not "no wiki here": that made the second wiki "Use my
            // wiki" exists to prevent, most likely on a big wiki sync had only
            // just brought to this Mac.
            if code == 0, let list = Self.parseFoundList(data) { self?.answerArrived(list) }
            else { self?.answerArrived([], failed: true) }
        }
    }

    private var waiting: [@MainActor () -> Void] = []
    var findInFlight: Bool { finding }

    /// The look's answer: kept, and every asker told, in the order they asked.
    /// (Also how the logic check plays a look that is still running.)
    func answerArrived(_ list: [Found], failed: Bool = false) {
        finding = false
        takeAnswer(list, failed: failed)
        let all = waiting
        waiting = []
        for then in all { then() }
    }

    /// For the logic check only: a look that has started and not answered.
    func pretendLookRunning() { finding = true }

    /// (0.18.1) The last look failed or ran out of time, so `found` says
    /// nothing about what is on this Mac.
    @Published private(set) var lookFailed = false

    /// What `find` said, kept. (Also how the logic check hands it an answer.)
    func takeAnswer(_ list: [Found], failed: Bool = false) {
        found = list
        lookFailed = failed
        answered = true
    }

    /// Looks again, from the chooser's Look again after a failed look.
    func lookAgain(home: URL, pack: URL?, except: URL?) {
        stage = .looking
        find(home: home, pack: pack, except: except) { [weak self] in
            guard let self, self.stage == .looking else { return }
            self.stage = .chooser
        }
    }

    static func parseFound(_ data: Data) -> [Found] { parseFoundList(data) ?? [] }

    /// Nil when the engine's answer is not a list at all, which is a failed
    /// look, not an empty one.
    static func parseFoundList(_ data: Data) -> [Found]? {
        guard let list = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] else { return nil }
        return list.compactMap { d in
            guard let path = d["path"] as? String, path.hasPrefix("/") else { return nil }
            return Found(path: path,
                         name: HomeModel.plain(d["name"] as? String ?? URL(fileURLWithPath: path).lastPathComponent, limit: 80),
                         version: HomeModel.versionNumber(d["wiki_version"] as? String ?? ""),
                         pages: d["pages"] as? Int ?? 0,
                         current: d["current"] as? Bool ?? false,
                         untouched: d["untouched"] as? Bool ?? false)
        }
    }

    /// Asks the engine about one folder, and shows the report.
    func check(_ folder: URL, home: URL, pack: URL?) {
        chosen = folder
        report = nil
        stage = .checking
        guard let pack else { stage = .noAnswer; return }
        let version = ((try? String(contentsOf: pack.appendingPathComponent("VERSION"), encoding: .utf8)) ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        EngineTask.output(of: "/usr/bin/python3",
                          [Self.script(pack)] + Self.checkArguments(folder: folder, packVersion: version),
                          home: home, timeout: Self.patience) { [weak self] code, data in
            guard let self, self.stage == .checking, self.chosen == folder else { return }
            guard code == 0, let d = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
                  let r = Report.from(d) else {
                self.stage = .noAnswer
                return
            }
            self.show(r)
        }
    }

    /// The report on screen, with the choice set to its default.
    func show(_ r: Report) {
        report = r
        stopOld = Self.stopOldByDefault(r)
        otherMacConfirmed = false
        historyConfirmed = false
        assistant = nil
        stage = .report
    }

    static func stopOldByDefault(_ r: Report) -> Bool { r.oldName != nil && r.oldUntouched }

    /// The rename warning: a wiki laid out for ChatGPT, and an answer that
    /// would rename its rules file.
    static func renameWarning(_ r: Report?, choice: Assistant?) -> Bool {
        r?.rulesShape == "chatgpt" && (choice == .claude || choice == .both)
    }

    /// The folder chooser, folders only. Nil when the owner closed it.
    static func chooseFolder(home: URL) -> URL? {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = false
        panel.prompt = "Choose"
        panel.message = "Choose your wiki's folder: the one that holds its wiki folder."
        let wiki = home.appendingPathComponent("Wiki", isDirectory: true)
        panel.directoryURL = FileManager.default.fileExists(atPath: wiki.path) ? wiki : home
        return panel.runModal() == .OK ? panel.url : nil
    }

    /// Where a folder is, in the words Finder would use for it.
    static func whereItIs(_ path: String, home: URL) -> String {
        // Both read the same way, so a home folder reached through a link
        // (/tmp is /private/tmp) still counts as the home folder.
        func plain(_ u: URL) -> String {
            let p = u.standardizedFileURL.path
            return p.hasPrefix("/private/") ? String(p.dropFirst("/private".count)) : p
        }
        let parent = plain(URL(fileURLWithPath: path).deletingLastPathComponent())
        let h = plain(home)
        let obsidianCloud = h + "/Library/Mobile Documents/iCloud~md~obsidian/Documents"
        let iCloud = h + "/Library/Mobile Documents/com~apple~CloudDocs"
        if parent == obsidianCloud { return "In Obsidian’s folder in iCloud Drive" }
        if parent == iCloud || parent.hasPrefix(iCloud + "/") { return "In iCloud Drive" }
        if parent == h { return "In your home folder" }
        if parent.hasPrefix(h + "/") {
            let inside = String(parent.dropFirst(h.count + 1)).split(separator: "/").joined(separator: " › ")
            return "In “\(inside)”, in your home folder"
        }
        return "In “\(parent)”"
    }
}


struct AdoptScreen: View {
    @ObservedObject var model: AdoptModel
    @EnvironmentObject var flow: Flow

    var body: some View {
        switch model.stage {
        case .question: AssistantScreen(purpose: .adopt)
        case .running: UpdateScreen(purpose: .adopt)
        case .report: AdoptReport(model: model)
        default: AdoptChooser(model: model)
        }
    }
}

/// The words of the quiet way out, which depend on where the owner came from.
/// (0.18.0) "Make a new one instead" until now (review 1's renames).
extension AdoptModel.Entry {
    var quietWords: String { self == .menu ? "Not now" : "Make a new wiki" }
}

/// (0.18.0) The words of the buttons on the existing-wiki screens, from review
/// 1's rename table, kept here so a check can read them.
enum AdoptWords {
    static let chooseFolder = "Choose a folder…"
    static let chooseAnother = "Choose another folder"
    static let tryAgain = "Try again"
    static let useIt = "Use this wiki"
    static let finishIt = "Finish setting up"
    static let checkAgain = "Check again"
    static let choose = "Choose"
}

/// The buttons along the foot, said by name at the end of what Read to me says.
private func buttonsSaid(_ buttons: [ScreenButton]) -> Speech {
    let names = buttons.map(\.title)
    guard !names.isEmpty else { return Speech(pieces: []) }
    return Speech((names.count == 1 ? "Button: " : "Buttons: ") + names.joined(separator: ", and ") + ".")
}

/// Looking, the chooser, looking at one folder, and the engine not answering.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign. The wikis Moblee found are
/// cards, each with its own Choose; the first card's Choose is the screen's
/// one filled button, as the top suggestion's Add is on the home screen, and
/// Choose a folder… is the plain alternative beside the way out. With none
/// found, Choose a folder… is the filled one. While Moblee looks there is
/// nothing to press but the way out.
struct AdoptChooser: View {
    @ObservedObject var model: AdoptModel
    @EnvironmentObject var flow: Flow
    @Environment(\.textScale) private var scale

    static let foundOne = "Moblee found a wiki on this Mac. Click it to use it."
    static let foundMany = "Moblee found wikis on this Mac. Click yours."
    static let foundNone = "Moblee did not find a wiki on this Mac."
    static let looking = "Looking for a wiki on this Mac…"
    static let noAnswer = "Moblee could not look at that folder. Press Try again."
    /// (0.18.1) The look for wikis failed or ran out of time: said, never
    /// taken as "none here".
    static let lookFailed = "Moblee could not finish looking for a wiki on this Mac. Press Look again."
    static let lookAgain = "Look again"

    /// The look failed and found nothing to show.
    static func failedEmpty(_ m: AdoptModel) -> Bool {
        m.lookFailed && m.found.filter { !$0.current }.isEmpty
    }

    static func sentence(_ m: AdoptModel) -> String {
        switch m.stage {
        case .looking: return looking
        case .checking: return "Looking at “\(OwnWords.standingAlone(m.chosen?.lastPathComponent ?? "your wiki"))”…"
        case .noAnswer: return noAnswer
        default:
            if failedEmpty(m) { return lookFailed }
            let shown = m.found.filter { !$0.current }
            return shown.isEmpty ? foundNone : (shown.count == 1 ? foundOne : foundMany)
        }
    }

    /// The cards shown: three at most, and never the wiki this Mac already uses.
    static func shown(_ m: AdoptModel) -> [AdoptModel.Found] { Array(m.found.filter { !$0.current }.prefix(3)) }

    private var busy: Bool { model.stage == .looking || model.stage == .checking }
    private var cardsShown: Bool { !busy && model.stage != .noAnswer && !Self.shown(model).isEmpty }

    private func chooseFolder() {
        if let url = AdoptModel.chooseFolder(home: flow.home) {
            model.check(url, home: flow.home, pack: flow.bundledPack)
        }
    }

    private var buttons: [ScreenButton] {
        if model.stage == .noAnswer {
            return [
                ScreenButton(id: "quiet", title: AdoptWords.chooseAnother, kind: .quiet, closes: true) { model.stage = .chooser },
                ScreenButton(id: "main-button", title: AdoptWords.tryAgain, kind: .main) {
                    if let again = model.chosen { model.check(again, home: flow.home, pack: flow.bundledPack) }
                },
            ]
        }
        var out = [ScreenButton(id: "quiet", title: model.entry.quietWords, kind: .quiet, closes: true) { flow.adoptBack() }]
        // (0.18.1) After a failed look, Look again is the filled button and
        // Choose a folder… the plain one beside it.
        let failed = !busy && Self.failedEmpty(model)
        if failed {
            out.append(ScreenButton(id: "choose-folder", title: AdoptWords.chooseFolder, symbol: "folder",
                                    kind: .secondary) { chooseFolder() })
            out.append(ScreenButton(id: "main-button", title: Self.lookAgain, kind: .main) {
                model.lookAgain(home: flow.home, pack: flow.bundledPack,
                                except: model.entry == .menu ? flow.homeModel.vault : nil)
            })
            return out
        }
        // (stage 4b, cold review L6) There during the search too, greyed only
        // while one folder is being checked, as before the redesign.
        out.append(ScreenButton(id: cardsShown ? "choose-folder" : "main-button", title: AdoptWords.chooseFolder,
                                symbol: "folder", kind: cardsShown ? .secondary : .main,
                                enabled: model.stage != .checking) { chooseFolder() })
        return out
    }

    private var speech: Speech {
        var said = Speech(Self.sentence(model))
        if cardsShown {
            for w in Self.shown(model) {
                said = said + Speech.sentence(w.name + ". " + WikiCard.detail(w, home: flow.home), theirs: w.name)
            }
            said = said + Speech("Each card has its own \(AdoptWords.choose).")
        }
        return said + buttonsSaid(buttons)
    }

    private func cards(row: Bool) -> some View {
        ForEach(Array(Self.shown(model).enumerated()), id: \.element.id) { i, w in
            WikiCard(found: w, number: i + 1, home: flow.home, main: i == 0, action: {
                model.check(URL(fileURLWithPath: w.path, isDirectory: true), home: flow.home, pack: flow.bundledPack)
            }, row: row)
        }
    }

    var body: some View {
        MacScreen(headline: Self.sentence(model), speech: speech, buttons: buttons, growsWindow: true) {
            Group {
                if cardsShown {
                    // Side by side, or one row each when the words have grown
                    // past what the window can hold across.
                    ViewThatFits(in: .horizontal) {
                        HStack(alignment: .top, spacing: Room.of(16, scale)) { cards(row: false) }
                            .fixedSize(horizontal: false, vertical: true)
                        VStack(spacing: Room.of(10, scale)) { cards(row: true) }.frame(maxWidth: 620 * scale)
                    }
                } else {
                    VStack(spacing: Room.of(14, scale)) {
                        ScreenSymbol(symbol: busy ? "magnifyingglass"
                                     : (model.stage == .noAnswer ? "questionmark.folder" : "folder.badge.questionmark"))
                            .symbolEffect(.pulse, options: .repeating, isActive: busy)
                        if busy { ProgressView().controlSize(.small).accessibilityLabel("Looking") }
                    }
                }
            }
            .padding(.horizontal, 28)
        }
    }
}

/// One wiki Moblee found: its name, and where it is, as Finder shows it, and
/// its own Choose.
struct WikiCard: View {
    let found: AdoptModel.Found
    let number: Int
    let home: URL
    /// (0.18.0) This card's Choose is the screen's main button.
    var main = false
    let action: () -> Void
    @Environment(\.textScale) private var scale

    static func id(_ number: Int) -> String { "wiki-card-\(number)" }
    static func chooseId(_ number: Int) -> String { "choose-wiki-\(number)" }
    static func detail(_ f: AdoptModel.Found, home: URL) -> String {
        (f.pages == 1 ? "1 page" : "\(f.pages) pages") + (f.untouched ? ", never used" : "")
            + ". " + AdoptModel.whereItIs(f.path, home: home)
    }

    /// (0.18.0) One row across, for the biggest words.
    var row = false

    private func choose(wide: Bool) -> some View {
        MobleeButton(title: AdoptWords.choose, kind: main ? .main : .secondary,
                     id: main ? "main-button" : Self.chooseId(number), wide: wide, action: action)
            .accessibilityLabel(AdoptWords.choose + " " + found.name)
    }

    var body: some View {
        Group {
            if row {
                HStack(spacing: Room.of(14, scale)) {
                    SymbolTile(symbol: "books.vertical", size: 44)
                    VStack(alignment: .leading, spacing: Room.of(2, scale)) {
                        Text(OwnWords.asFinderShowsIt(found.name)).words(.title)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(Self.detail(found, home: home)).words(.small).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: Room.of(8, scale))
                    choose(wide: false)
                }
                .padding(Room.of(14, scale))
                .frame(maxWidth: .infinity)
            } else {
                VStack(spacing: Room.of(10, scale)) {
                    SymbolTile(symbol: "books.vertical", size: 48)
                    Text(OwnWords.asFinderShowsIt(found.name))
                        .words(.title)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(Self.detail(found, home: home))
                        .words(.small)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                    choose(wide: true)
                }
                .padding(Room.of(16, scale))
                .frame(width: 210 * scale)
                .frame(minHeight: 230 * scale, maxHeight: .infinity, alignment: .top)
            }
        }
        .background(ContentCard())
        .accessibilityElement(children: .contain)
        .accessibilityLabel(found.name + ". " + Self.detail(found, home: home))
        .accessibilityIdentifier(Self.id(number))
    }
}

/// What `check` said, in one sentence, a few plain facts and one button.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign: the facts on a card with
/// the system's own tick boxes, and one filled button. Where Use this wiki
/// waits for a box to be ticked, a line under the card says so (review 1: it
/// used to stay grey with nothing saying why). What may be pressed, and when,
/// is unchanged: `canUse` decides, and the press asks it again.
struct AdoptReport: View {
    @ObservedObject var model: AdoptModel
    @EnvironmentObject var flow: Flow
    @Environment(\.textScale) private var scale

    static let notArrived = "Some of this wiki's files are not on this Mac yet."
    /// (stage 4b, screens H5) "Sync all other types" is kept: it is the name
    /// of the switch the owner must find in Obsidian's own settings.
    static let notArrivedHow = "In Obsidian, on every Mac, open Settings, then Sync, and switch on the one called “Sync all other types”. Wait, then press \(AdoptWords.checkAgain)."
    static let stillMissing = "Still missing? Press Copy the words, and send them to yourself by email or Messages. On the Mac where you made the wiki, paste them to your assistant."
    static let copyWordsTitle = "Copy the words"
    static let copyWordsId = "adopt-copy-words"
    /// (stage 4c, screens M10) What that button copies: the files by name,
    /// for the first Mac's assistant.
    static func bringBackWords(_ r: AdoptModel.Report) -> String {
        let files = r.missing.isEmpty ? "" : " These are missing: " + r.missing.prefix(20).joined(separator: ", ") + "."
        return "Some of my wiki's files have not reached my other Mac.\(files) Please check they are in the wiki on this Mac and that Obsidian Sync carries them."
    }
    static let madeLongAgo = "A very old wiki? First update Moblee on the Mac it was made on."
    static let notMoblee = "Moblee did not make this folder, so it has been left as it is."
    static let newer = "A newer Moblee made this wiki. Get the newest Moblee first."
    static let unusable = "That folder cannot be used as a wiki. Choose the wiki's own folder."
    /// (0.18.0 review) `check`'s "synced-history": the wiki's history folder is
    /// in iCloud Drive or a cloud-storage folder, which copies it between Macs.
    /// The same words as scripts/existing-wiki.py's SYNCED_HISTORY.
    static let syncedHistory = "This wiki is in iCloud Drive or a cloud-storage folder, which copies its history between Macs, and two Macs saving into one copied history damage it. Use it only on the Mac that made it, or on that Mac move it into the Wiki folder in your home folder."
    /// (0.18.1) `check`'s "synced-history" with "history_arrived": a wiki this
    /// Mac never had on record that came with its history already in it. The
    /// same words as scripts/existing-wiki.py's COPIED_HISTORY.
    static let historyArrived = "This wiki came with its history. If another sync tool (such as Syncthing or Dropbox) keeps it in step between Macs, two Macs saving into one copied history damage it. Use Obsidian Sync alone, or use the wiki on one Mac only."
    static let tickFirst = "Tick “No other Mac uses it” to go on."
    /// (0.18.1) The tick asked of a wiki that came with its history.
    static let historyTitle = "Only Obsidian Sync keeps it in step, or only this Mac uses it"
    static let tickHistoryFirst = "Tick “Only Obsidian Sync keeps it in step” to go on."

    /// (F1, F5) What the not-arrived screen says under its sentence: up to
    /// two of the files that are not here yet, by name, how to bring them, and
    /// one way on if that does not: the last line is for a very old wiki where
    /// that is a possibility, and otherwise for files that will not come by
    /// themselves. Kept short: this is read by somebody who is stuck.
    /// (stage 4b, screens H5) The files are counted in words; their names,
    /// which are paths, are behind Show details (`missingDetails`).
    static func notArrivedWords(_ r: AdoptModel.Report) -> String {
        var out: [String] = []
        if !r.missing.isEmpty {
            out.append(r.missing.count == 1 ? "One of its files is not here yet." : "\(r.missing.count) of its files are not here yet.")
        }
        out.append(notArrivedHow)
        out.append(r.maybeOld ? madeLongAgo : stillMissing)
        return out.joined(separator: " ")
    }

    /// The missing files by name, for Show details and for a helper.
    static func missingDetails(_ r: AdoptModel.Report) -> String {
        r.missing.joined(separator: "\n")
    }

    /// (F6) Asked only of a wiki an older Moblee made: this Mac's Moblee
    /// brings it up to date, and sync carries that to any other Mac, where an
    /// older Moblee would then be working on a newer wiki.
    static let otherMacTitle = "No other Mac uses it, or Moblee there is updated"

    /// Whether Use this wiki can be pressed.
    static func canUse(_ r: AdoptModel.Report, otherMacConfirmed: Bool, historyConfirmed: Bool = false) -> Bool {
        r.status == "ready" && !r.isCurrent && (!r.olderThanPack || otherMacConfirmed)
            && (!r.historyArrived || historyConfirmed)
    }

    static func sentence(_ r: AdoptModel.Report) -> String {
        if r.isCurrent { return "This Mac already uses “\(OwnWords.standingAlone(r.name))”. There is nothing to do." }
        switch r.status {
        case "ready":
            // (F4) A run for this wiki stopped part-way, here or before the
            // app was last closed: the same run, finished.
            return r.unfinished ? "Setting up “\(OwnWords.standingAlone(r.name))” stopped part-way. Finish it?"
                                : "Use “\(OwnWords.standingAlone(r.name))”?"
        case "not-arrived": return notArrived
        case "not-moblee": return notMoblee
        case "newer": return newer
        case "synced-history": return syncedHistory
        default: return unusable
        }
    }

    /// The plain lines under a ready report, in the order they are drawn.
    static func lines(_ r: AdoptModel.Report) -> [String] {
        var out: [String] = []
        // (stage 4b, screens H5) No version number and no "sync": what they
        // mean, in words.
        out.append((r.pages == 1 ? "1 page" : "\(r.pages) pages") + (r.olderThanPack ? ", made by an older Moblee." : "."))
        out.append("If another Mac also uses this wiki, wait until it has finished copying across"
                   + (r.olderThanPack ? ", and update Moblee on that Mac first." : "."))
        if let old = r.oldName {
            out.append("Moblee will stop using “\(OwnWords.standingAlone(old))”. Nothing in it is deleted.")
        }
        if r.hub { out.append("Your group's Hub folder is left as it is.") }
        if r.historyArrived { out.append(historyArrived) }
        if r.protectedFolder {
            out.append("It is in a folder macOS protects, so jobs on a schedule cannot read it.")
        }
        if r.icloud { out.append("It is in iCloud Drive. Keep it downloaded on this Mac.") }
        return out
    }

    static let stopOldTitle = "Also switch off the old wiki's automatic saves and tips"

    /// The buttons for this report, in reading order: the quiet way out, then
    /// the main button. What each does is what it always did.
    private func buttons(_ r: AdoptModel.Report) -> [ScreenButton] {
        let ready = r.status == "ready" && !r.isCurrent
        if r.isCurrent {
            return [ScreenButton(id: "main-button", title: "Done", kind: .main) { flow.adoptBack() }]
        }
        if ready {
            let quiet = r.unfinished
                ? ScreenButton(id: "quiet", title: model.entry.quietWords, kind: .quiet) {
                    AdoptModel.setAsideUnfinished(home: flow.home); flow.adoptBack()
                }
                : ScreenButton(id: "quiet", title: AdoptWords.chooseAnother, kind: .quiet, closes: true) { model.stage = .chooser }
            return [quiet,
                    ScreenButton(id: "main-button", title: r.unfinished ? AdoptWords.finishIt : AdoptWords.useIt,
                                 kind: .main, enabled: Self.canUse(r, otherMacConfirmed: model.otherMacConfirmed,
                                                                   historyConfirmed: model.historyConfirmed)) {
                        if Self.canUse(r, otherMacConfirmed: model.otherMacConfirmed, historyConfirmed: model.historyConfirmed) {
                            model.stage = .question
                        }
                    }]
        }
        if r.status == "not-arrived" {
            return [ScreenButton(id: "quiet", title: AdoptWords.chooseAnother, kind: .quiet, closes: true) { model.stage = .chooser },
                    ScreenButton(id: "main-button", title: AdoptWords.checkAgain, kind: .main) {
                        if let again = model.chosen { model.check(again, home: flow.home, pack: flow.bundledPack) }
                    }]
        }
        if r.status == "newer" {
            // (stage 4b, screens H4) "Get the newest Moblee" comes with the
            // button that does it: the same updater Settings uses.
            return [ScreenButton(id: "quiet", title: model.entry.quietWords, kind: .quiet, closes: true) { flow.adoptBack() },
                    ScreenButton(id: "choose-another", title: AdoptWords.chooseAnother, kind: .secondary) { model.stage = .chooser },
                    ScreenButton(id: "main-button", title: HomeScreen.updateMobleeTitle, kind: .main) { HomeScreen.updateMoblee() }]
        }
        return [ScreenButton(id: "quiet", title: model.entry.quietWords, kind: .quiet, closes: true) { flow.adoptBack() },
                ScreenButton(id: "main-button", title: AdoptWords.chooseAnother, kind: .main) { model.stage = .chooser }]
    }

    private func speech(_ r: AdoptModel.Report) -> Speech {
        var said = Speech.sentence(Self.sentence(r), theirs: r.name)
        if r.status == "ready" && !r.isCurrent {
            said = said + Speech(Self.lines(r).joined(separator: " "))
            if r.olderThanPack {
                said = said + Speech(Self.otherMacTitle + ": " + (model.otherMacConfirmed ? "on." : "off."))
                if !model.otherMacConfirmed { said = said + Speech(Self.tickFirst) }
            }
            if r.historyArrived {
                said = said + Speech(Self.historyTitle + ": " + (model.historyConfirmed ? "on." : "off."))
                if !model.historyConfirmed { said = said + Speech(Self.tickHistoryFirst) }
            }
            if r.oldName != nil { said = said + Speech(Self.stopOldTitle + ": " + (model.stopOld ? "on." : "off.")) }
        } else if r.status == "not-arrived" {
            said = said + Speech(Self.notArrivedWords(r))
        }
        return said + buttonsSaid(buttons(r))
    }

    var body: some View {
        if let r = model.report {
            let ready = r.status == "ready" && !r.isCurrent
            MacScreen(headline: Self.sentence(r), speech: speech(r), buttons: buttons(r), growsWindow: true) {
                Group {
                    if ready {
                        readyCard(r)
                    } else if r.status == "not-arrived" {
                        VStack(spacing: Room.of(10, scale)) {
                            note(Self.notArrivedWords(r), symbol: "arrow.triangle.2.circlepath")
                            // (stage 4c, screens M10) The words for the first
                            // Mac's assistant, ready to paste there.
                            if !r.maybeOld {
                                MobleeButton(title: Self.copyWordsTitle, symbol: "doc.on.doc", kind: .secondary,
                                             id: Self.copyWordsId) {
                                    HomeScreen.lastWordsCopied = Self.bringBackWords(r)
                                    guard !flow.isTestMode else { return }
                                    NSPasteboard.general.clearContents()
                                    NSPasteboard.general.setString(Self.bringBackWords(r), forType: .string)
                                }
                            }
                            if !r.missing.isEmpty {
                                DisclosureGroup(UpdateScreen.detailsTitle) {
                                    Text(Self.missingDetails(r)).words(.small).foregroundStyle(.secondary)
                                        .textSelection(.enabled)
                                        .environment(\.layoutDirection, .leftToRight)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                }
                                .words(.body)
                                .frame(maxWidth: 560 * scale)
                                .accessibilityIdentifier("adopt-missing-details")
                            }
                        }
                    } else {
                        ScreenSymbol(symbol: r.isCurrent ? "checkmark" : "folder.badge.questionmark",
                                     colour: r.isCurrent ? Theme.goodText : Theme.blue)
                    }
                }
                .padding(.horizontal, 28)
            }
        }
    }

    private func note(_ words: String, symbol: String) -> some View {
        VStack(spacing: Room.of(14, scale)) {
            SymbolTile(symbol: symbol, size: 48)
            Text(words)
                .words(.body)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("adopt-note")
        }
        .padding(Room.of(20, scale))
        .frame(maxWidth: 560 * scale)
        .background(ContentCard())
    }

    /// One tick box on the card: the system's own, keyboard-reachable, read
    /// aloud as on or off.
    private func tick(_ title: String, id: String, on: Binding<Bool>) -> some View {
        Toggle(isOn: Binding(get: { on.wrappedValue },
                             set: { v in withAnimation(.easeOut(duration: 0.12)) { on.wrappedValue = v } })) {
            Text(title).words(.body).fontWeight(.semibold).fixedSize(horizontal: false, vertical: true)
        }
        // (stage 4b, dark review M3 and L13) Moblee's own box: an outline that
        // can be seen on a dark card when empty, growing with the words.
        .toggleStyle(TickBoxStyle())
        .keyboardReachable(id, corner: 6, press: { on.wrappedValue.toggle() }, systemButton: true)
    }

    private func readyCard(_ r: AdoptModel.Report) -> some View {
        let lines = Self.lines(r)
        return VStack(spacing: Room.of(10, scale)) {
            VStack(alignment: .leading, spacing: Room.of(8, scale)) {
                ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                    HStack(alignment: .firstTextBaseline, spacing: Room.of(8, scale)) {
                        Text("•").words(.body)
                            .foregroundStyle(Theme.blue).accessibilityHidden(true)
                        Text(line).words(.body).fixedSize(horizontal: false, vertical: true)
                    }
                }
                if r.olderThanPack {
                    tick(Self.otherMacTitle, id: "other-mac-updated", on: $model.otherMacConfirmed)
                        .padding(.top, Room.of(4, scale))
                }
                if r.historyArrived {
                    tick(Self.historyTitle, id: "history-only-obsidian", on: $model.historyConfirmed)
                        .padding(.top, Room.of(r.olderThanPack ? 0 : 4, scale))
                }
                if r.oldName != nil {
                    tick(Self.stopOldTitle, id: "stop-old-actions", on: $model.stopOld)
                        .padding(.top, Room.of(r.olderThanPack || r.historyArrived ? 0 : 4, scale))
                }
            }
            .padding(.horizontal, Room.of(20, scale)).padding(.vertical, Room.of(16, scale))
            .frame(maxWidth: 580 * scale, alignment: .leading)
            .background(ContentCard())
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("adopt-facts")
            if r.olderThanPack && !model.otherMacConfirmed {
                Text(Self.tickFirst).words(.small).foregroundStyle(Theme.hintText)
                    .accessibilityIdentifier("adopt-tick-first")
            } else if r.historyArrived && !model.historyConfirmed {
                Text(Self.tickHistoryFirst).words(.small).foregroundStyle(Theme.hintText)
                    .accessibilityIdentifier("adopt-tick-history-first")
            }
        }
    }
}
