import SwiftUI
import AppKit
import CryptoKit

/// What a returning owner sees: the things Claude has asked for on their
/// behalf, waiting as tiles; an update, if this app carries a newer Moblee than
/// their wiki has; and a repair button if the safety layer is not as it should
/// be.
///
/// The request list is a file in the wiki, written by Claude. Claude reads web
/// pages, documents and messages, so that file is treated as untrusted: nothing
/// in it reaches a command line, item keys must match the pack's own list, and
/// a made-to-measure skill is checked by the pack's own script and shown to the
/// owner before it is added. **This model** never writes to the wiki.
///
/// (v0.9.6) That sentence used to read "the app never writes to the wiki", and
/// it stopped being true in v0.9.5. The app writes into a wiki in exactly two
/// places, both of them things arriving rather than pages: a dropped file lands
/// in `raw/` (`Inbox`), and the check-up's report is saved in `raw/` (`Clinic`).
/// Nothing anywhere writes a page the owner or their assistant wrote.
@MainActor
final class HomeModel: ObservableObject {
    enum How: String {
        case silent, terminal, clicks, hidden
        /// (0.17.0) Set up by the assistant in conversation: the owner says the
        /// words on the pack's cards in Claude's Code tab (the sidebar setup).
        case say
        /// (stage 3) Put on the Mac by the pack with no window, and then the
        /// owner's turn somewhere else (Handy, Chrome, the phone, GitHub's
        /// page): its run ends "waiting", which is neither done nor failed,
        /// and Moblee sees by itself when it is done (alerts: the test sent).
        case handoff
        /// Finished where Moblee cannot see, inside Claude, so the owner's own
        /// Done is what finishes it.
        var ownerFinishes: Bool { self == .clicks || self == .say }
    }
    enum Kind: String { case item, skill, connection, job }
    enum TileState: Equatable { case waiting, running, done, failed, handedOver, blocked }

    struct Tile: Identifiable, Equatable {
        let kind: Kind
        let key: String
        var title: String
        var why: String
        var detail: String
        var how: How
        var paid: Bool
        var state: TileState = .waiting
        var note: String = ""          // why it failed or cannot be added, in the engine's own words
        var files: [String] = []       // for a made-to-measure skill: what is in it
        var body: String = ""          // and the whole of what Claude would be told to do
        var steps: [[String]] = []     // for clicks inside Claude: where to go, what to press, how to tell it worked
        /// (0.17.0) For an item added in a Terminal window that then needs the
        /// owner in the item's own app (dictation): three cards, each a title,
        /// a detail and the name of its picture, shown after the Terminal ones.
        var ownerSteps: [[String]] = []
        var asked: String = ""         // the date on the request: the owner's Done answers this asking, not every later one
        /// (0.17.0 review) A job whose files differ from what was pinned when it
        /// was switched on (so its launcher refuses it), or one switched on
        /// before 0.17.0 that runs with no check: its button is "Switch on again".
        var again: Bool = false
        /// A job tile the app made itself from the job's pin, with no request
        /// behind it: kept while it is being switched on, then let go.
        var fromPin: Bool = false
        /// (0.18.0) The checklist said, on adding it, that Claude must be quit
        /// and opened again to see it (its last progress line, `restart`).
        var restart: Bool = false
        /// (stage 3) What the pack says it is doing while it adds this, in its
        /// own words ("Fetching the video tools"); empty when it has said nothing.
        var progress: String = ""
        /// (stage 3) The pack's line on what the owner will do, for Before.
        var signin: String = ""
        /// (stage 3) Small, free and asking nothing: its Add needs no Before.
        var small: Bool = false
        /// (0.18.4) For something that sets a job: the Mac's own notice about
        /// it names bash or python3 and never Moblee, so the tile says so first.
        var notice: String = ""
        /// (stage 3) What the run that put it on the Mac left for Your turn:
        /// the code to carry across (the ntfy code, GitHub's short code), what
        /// the one button opens, the pages or the app it opens, the pack's
        /// sentence, and a line for later.
        var carry: String = ""
        var openWord: String = ""
        var urls: [URL] = []
        var appPath: String = ""
        var turnLead: String = ""
        var turnThen: String = ""
        /// (stage 3) What came of Send a test, or of a press on Your turn.
        var turnNote: String = ""
        /// (stage 3) The pack's own sentence for Added, where it has one.
        var addedNote: String = ""
        var id: String { kind.rawValue + ":" + key }
        var doneKey: String { asked.isEmpty ? id : id + "@" + asked }

        var symbol: String {
            switch kind {
            case .skill: return "wand.and.stars"
            case .connection: return "link"
            case .job: return "clock.badge.checkmark"
            case .item:
                switch how {
                case .silent: return "square.and.arrow.down.fill"
                case .terminal: return "terminal.fill"
                case .clicks: return "cursorarrow.click.2"
                case .say: return "text.bubble.fill"
                case .handoff: return "hand.raised.fill"
                case .hidden: return "questionmark"
                }
            }
        }
    }

    @Published var tiles: [Tile] = []
    @Published var wikiVersion: String = ""
    /// (v0.13.0) The group's Hub, when the wiki holds a real clone of it.
    @Published var hub: Hub.Linked?
    @Published var packVersion: String = ""
    @Published var needsRepair = false
    @Published var repairFailed = false
    @Published var safetyOff = false
    @Published var guardStale = false      // on, but an older copy than this Moblee's
    @Published var listUnreadable = false
    @Published var updateSetAside = false
    /// A newer Moblee published on GitHub than this app carries, if the daily
    /// look found one and the owner has not chosen to skip it (see `NewerRelease`).
    @Published var newerRelease: String?
    @Published var loaded = false
    /// The item whose add panel is open (AddPanels.swift), over whichever
    /// screen it was pressed on, and which of its moments the panel shows.
    @Published var explaining: Tile?
    enum AddStage: Equatable { case before, yourTurn, added }
    @Published var addStage: AddStage = .before
    /// (0.14.0) The "Add more" screen is open: everything the wiki can have,
    /// what is in place and what is not. Opened from the home screen and from
    /// the end of an update; closed by its own Done.
    @Published var addMoreOpen = false
    /// (0.16.0) Which part of Add more is showing: Claude's suggestions, one of
    /// the checklist's groups, or what is in the wiki. Opens on the suggestions.
    @Published var addMoreSection: AddMoreSection = .forYou
    /// (0.16.0) The one row on an Add more page whose detail is open, if any.
    @Published var addMoreOpenRow: String?
    /// (0.16.0) The home screen's one corner menu is open.
    @Published var menuOpen = false
    /// The Trust screen was opened from the menu ("Prove the guard"). It stays
    /// until the owner leaves it. (0.16.0: kept here rather than on the screen,
    /// so the window's top strip can tell the home screen is not showing.)
    @Published var trustOpen = false
    /// (0.14.0) What `moblee-setup.py --parts` last said: the parts every wiki
    /// comes with and whether each is in place, and what the checklist's own
    /// record last saw of each extra. Nil until it has answered once.
    @Published var parts: Parts?
    /// (0.14.0) "Look again" is running the checklist's own check.
    @Published var lookingAgain = false
    /// (0.15.1) The checklist is adding something in a Terminal window the app
    /// opened. That window finishes out of the app's sight, so whether its
    /// script is still running is looked at with the saved state, every few seconds.
    @Published var addingInTerminal = false
    /// (0.14.0) The parts report could not be read (usually Apple's tools wanting
    /// a reinstall after a macOS upgrade): said plainly, not "Looking…" for ever.
    @Published var partsUnreadable = false
    /// (0.14.0) Extras the owner chose to add from the Add more screen. Kept apart
    /// from `tiles`, which are Claude's suggestions and are read afresh from
    /// requests.json every few seconds; these are the owner's own presses and
    /// would be wiped by that reading.
    @Published var chosen: [Tile] = []
    /// Which assistant this wiki is for, as the pack's scripts will read it:
    /// the word on record, and Claude when there is none.
    @Published var assistant: Assistant = .claude
    /// ChatGPT is still waiting for the owner to trust the guard (see `Trust`).
    @Published var trustPending = false
    /// The owner put the proof off ("Later") in this opening of the app.
    @Published var trustSetAside = false

    /// Only for an owner whose wiki is for ChatGPT, alone or with Claude: a
    /// note left from before a change to Claude alone is not theirs to answer.
    func refreshTrust(home: URL) {
        let now = Trust.pending(home: home, for: assistant)
        if now != trustPending { trustPending = now }
    }

    /// The Change control is there only when changing can be done safely: not
    /// on a wiki newer than this app (the change is made by this app's updater,
    /// which would put older files over newer ones), and not while something
    /// is being added (the updater and the checklist write the same settings).
    var canChangeAssistant: Bool {
        !wikiIsNewerThanApp && !tiles.contains { $0.state == .running }
    }

    /// The guard looks off, and the wiki is newer than this app. This app's
    /// copies are the older ones and its idea of "on" may be out of date, so it
    /// does not repair: the owner is sent for the newest Moblee.
    var repairIsForANewerMoblee: Bool { safetyOff && wikiIsNewerThanApp }

    private(set) var vault: URL?

    /// (0.18.0) The wiki's name, as the window's subtitle shows it under
    /// "Moblee". `pictureName` is set only by the picture-file drawing, whose
    /// made-up wikis are not on any disk.
    var pictureName: String?
    var titleName: String? { pictureName ?? vault?.lastPathComponent }

    private var home: URL = FileManager.default.homeDirectoryForCurrentUser
    private var pack: URL?
    private var catalogue: [String: [String: Any]] = [:]
    /// (0.14.0) The checklist's items in the order it lists them, for the Add more screen.
    private(set) var catalogueOrder: [String] = []
    private var timer: Timer?
    private var activeObserver: NSObjectProtocol?
    private var tasks: [String: EngineTask] = [:]
    private var describing: Set<String> = []

    var updateAvailable: Bool {
        !updateSetAside && !wikiVersion.isEmpty && !packVersion.isEmpty
            && Self.isNewer(packVersion, than: wikiVersion)
    }

    nonisolated static func isNewer(_ a: String, than b: String) -> Bool { Versions.newer(a, than: b) }

    /// The wiki this Mac already has, if any. The record is written by the
    /// installer's last step, so a half-built wiki is never taken for one.
    static func existingVault(home: URL) -> URL? {
        let record = home.appendingPathComponent(".config/moblee/vault-path")
        guard let text = try? String(contentsOf: record, encoding: .utf8) else { return nil }
        let url = URL(fileURLWithPath: text.trimmingCharacters(in: .whitespacesAndNewlines), isDirectory: true)
        let fm = FileManager.default
        // The rules file is CLAUDE.md, AGENTS.md, or one of them with the other
        // a link to it (for ChatGPT alone: a real AGENTS.md, and CLAUDE.md a
        // link, so that a Moblee from before ChatGPT still sees a wiki here and
        // does not build a second one; for both: the other way round). Any of
        // these marks a wiki, and a link that some sync tool dropped changes
        // nothing. Which assistant the wiki is for is not read from this shape
        // but from the choice on record (see `Assistant.onRecord`).
        guard fm.fileExists(atPath: url.appendingPathComponent("CLAUDE.md").path)
                || fm.fileExists(atPath: url.appendingPathComponent("AGENTS.md").path),
              fm.fileExists(atPath: url.appendingPathComponent("wiki").path) else { return nil }
        return url
    }

    func load(home: URL, bundledPack: URL?) {
        self.home = home
        vault = Self.existingVault(home: home)
        assistant = Assistant.onRecord(home: home)
        refreshTrust(home: home)
        guard let vault else { loaded = true; return }

        wikiVersion = Self.versionNumber(Self.read(vault.appendingPathComponent("VERSION")))
        hub = Hub.linked(vault: vault)
        if let bundledPack { packVersion = Self.read(bundledPack.appendingPathComponent("VERSION")) }
        checkSafety()
        lookForNewerRelease()

        guard let bundledPack else { readRequests(); loaded = true; return }
        // Copying the pack into place is file work, so it happens off the main thread.
        let asked = wikiGeneration
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let settled = try? InstallRun.settlePack(bundledPack, home: home)
            DispatchQueue.main.async { MainActor.assumeIsolated {
                guard let self, self.wikiGeneration == asked else { return }
                self.packSettled(settled)
            } }
        }
    }

    /// (next release) Moves on each time the wiki shown is let go of, so a
    /// reply asked about the old wiki is told apart from one about the new.
    private(set) var wikiGeneration = 0

    /// (next release) Everything this model holds about the wiki it was
    /// showing, let go of, so that a Mac which has just taken on a different
    /// wiki shows that one and nothing left over from the other: its tiles and
    /// the owner's own presses, its parts, its Hub, its repair and safety
    /// findings, what was open, and the timer reading its requests. `load`
    /// then reads the new wiki afresh. What the owner said is done (the app's
    /// own state file, `doneFile`) is about this Mac and is read from the file
    /// each time, so nothing of it is held here to let go of.
    func forgetWiki() {
        // Answers still on their way about the wiki shown before (the pack
        // settling, the list, the parts, a skill's description, the Hub)
        // see the number has moved on and drop themselves.
        wikiGeneration += 1
        HubWatch.shared.forget()
        stopWatching()
        vault = nil
        pack = nil
        tiles = []
        chosen = []
        parts = nil
        hub = nil
        wikiVersion = ""
        explaining = nil
        addStage = .before
        terminalSeen = []
        repairOther = false
        historyLost = false
        historySetAside = false
        needsRepair = false
        repairFailed = false
        safetyOff = false
        guardStale = false
        safetyUnknown = false
        unreadableSettingsOf = nil
        listUnreadable = false
        partsUnreadable = false
        updateSetAside = false
        addMoreOpen = false
        addMoreOpenRow = nil
        addMoreSection = .forYou
        menuOpen = false
        trustOpen = false
        lookingAgain = false
        lookFailed = false
        addingInTerminal = false
        trustPending = false
        trustSetAside = false
        foreignSkills = []
        foreignSkillsSetAside = false
        repairSetAside = false
        lookedThisOpening = false
        describing = []
        rechecking = []
        // (stage 4b, cold review M1) Runs for the wiki being left are let go
        // of here; their endings, when they come, see the generation has moved
        // on and touch nothing of the next wiki's.
        // (stage 4c, cold review N4) And stopped first: let go of unstopped,
        // a GitHub sign-in or an install for the wiki being left ran on
        // unseen, with no card and no Stop.
        for t in tasks.values { t.stop() }
        tasks = [:]
        stoppedByOwner = []
        loaded = false
    }

    /// Only ever reached with a wiki already in place: an install never asks.
    /// A practice run never goes to the network unless told to: `--latest <v>`
    /// pretends GitHub said v, `--release-url <url>` asks that address instead
    /// (a dead one proves the silent give-up), and `--live-release` asks GitHub
    /// itself. Without any of them a practice run asks nobody.
    func lookForNewerRelease() {
        let current = packVersion
        guard NewerRelease.isPlainVersion(current) else { return }
        let home = self.home
        let offer: (String?) -> Void = { [weak self] latest in
            guard let self else { return }
            self.newerRelease = NewerRelease.offer(latest: latest, current: current,
                                                   setAside: NewerRelease.setAside(home: home))
        }
        if Practice.on, let v = Flow.value(after: "--latest", in: Practice.args) {
            offer(NewerRelease.version(fromTag: v)); return
        }
        guard let source = NewerRelease.source(practice: Practice.on, args: Practice.args) else { return }
        let seen = NewerRelease.askedToday(home: home)
        if seen.asked, source == NewerRelease.latestURL { offer(seen.version); return }
        NewerRelease.fetch(from: source) { latest in
            DispatchQueue.main.async {
                MainActor.assumeIsolated {
                    if let latest, source == NewerRelease.latestURL { NewerRelease.note(home: home, version: latest) }
                    offer(latest)
                }
            }
        }
    }

    /// Whether the newer-Moblee line may be on the screen: never over an
    /// explanation, an update this app can make, or a repair. (The home screen
    /// also keeps it off the Trust steps, which are the screen's own state.)
    var newerReleaseLineAllowed: Bool { newerReleaseOffered && !newerReleaseLineHidden }

    /// Settings offers it whether or not the home line was put away.
    var newerReleaseOffered: Bool {
        newerRelease != nil && explaining == nil && !updateAvailable && !needsRepair && !repairIsForANewerMoblee
    }

    /// (stage 4b, cold review M10) The home line's quiet Not now: the line
    /// goes for this opening of the app only, and nothing is written. Skip
    /// this version, in Settings, is the lasting one.
    @Published var newerReleaseLineHidden = false

    /// Skip this version, in Settings: it is not offered again; a newer one will be.
    func setAsideNewerRelease() {
        if let v = newerRelease { NewerRelease.setAside(v, home: home) }
        newerRelease = nil
    }

    /// (0.18.1) Whether the parts must be asked for once the pack is known.
    static func partsWanted(addMoreOpen: Bool, parts: Parts?) -> Bool { addMoreOpen && parts == nil }

    private func packSettled(_ settled: URL?) {
        pack = settled
        pointAtPack()
        checkSafety()      // now that the pack is known, the guard and the skills can be compared too
        guard let pack else { listUnreadable = true; loaded = true; return }
        // (0.18.1, review part 3 no. 4) Add more opened before this wiki's
        // pack was known (straight after "Use my wiki", which lets the old
        // wiki go and reads the new one) asked for its parts too early and
        // got nothing: ask now.
        if Self.partsWanted(addMoreOpen: addMoreOpen, parts: parts) { loadParts() }
        let asked = wikiGeneration
        EngineTask.output(of: "/usr/bin/python3",
                          [pack.appendingPathComponent("scripts/moblee-setup.py").path, "--list", "--json"],
                          home: home) { [weak self] code, data in
            guard let self, self.wikiGeneration == asked else { return }
            let list = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]]
            if code == 0, let list, !list.isEmpty {
                for entry in list { if let k = entry["key"] as? String { self.catalogue[k] = entry } }
                self.catalogueOrder = list.compactMap { $0["key"] as? String }
                self.listUnreadable = false
            } else {
                // Usually Apple's tools needing a reinstall after a macOS upgrade.
                // Saying so beats an empty screen that claims nothing is waiting.
                self.listUnreadable = true
            }
            self.readRequests()
            self.loaded = true
        }
    }

    func startWatching() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 4, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                self.readRequests()
                // (stage 3) Every twenty seconds or so, a look at anything
                // waiting for the owner in another app.
                self.watchTicks += 1
                if self.watchTicks % 5 == 0 { self.checkHandedOver() }
            }
        }
        if activeObserver == nil {
            activeObserver = NotificationCenter.default.addObserver(
                forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main
            ) { [weak self] _ in
                // (0.15.2) The Hub too: joined while Moblee was open, "Open the
                // hub" stayed missing until the owner went home or relaunched.
                // (stage 3) And whatever waited for the owner in another app:
                // they are back, so it may be done.
                Task { @MainActor in self?.checkSafety(); self?.readRequests(); self?.refreshHub(); self?.checkHandedOver() }
            }
        }
    }

    func stopWatching() { timer?.invalidate(); timer = nil }

    /// (next release) The waiting list read afresh once, as the timer reads
    /// it, for the end of an update: the home screen stops watching while the
    /// update screen is up, so without this a finished update would not know
    /// that a job had been paused, and would offer the films ahead of it.
    func rereadWaiting() { readRequests() }

    func refreshHub() {
        guard let vault else { return }
        let now = Hub.linked(vault: vault)
        if now != hub { hub = now }
    }

    private static func read(_ url: URL) -> String {
        ((try? String(contentsOf: url, encoding: .utf8)) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// (v0.17.2) The wiki's VERSION is a file inside the wiki, so only a plain
    /// version number is taken from it; anything else reads as no version, and
    /// its text never reaches the screen or the clinic report.
    static func versionNumber(_ text: String) -> String {
        text.range(of: #"^\d{1,3}(\.\d{1,4}){1,3}$"#, options: .regularExpression) != nil ? text : ""
    }

    private static func json(_ url: URL) -> [String: Any]? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
    }

    /// The same three tests the check-up makes: the guard is there, it is
    /// switched on in Claude's settings, and Moblee's permission rules are in
    /// the wiki's own settings.
    ///
    /// For an owner who uses ChatGPT the same is asked of ChatGPT's own files,
    /// as the check-up asks it: the guard is there, and it is entered in
    /// ChatGPT's hooks file for both of the ways ChatGPT can delete. (Whether
    /// the owner has trusted it there cannot be seen in any file; that is what
    /// the Trust screen and the proof are for.) Claude's files are looked at
    /// only when Claude is used, since a wiki for ChatGPT alone has none.
    func checkSafety() {
        guard let vault else { return }
        let onRecord = Assistant.onRecord(home: home)
        if onRecord != assistant { assistant = onRecord }
        refreshTrust(home: home)
        let claude: GuardReading? = assistant.wantsClaude ? Self.claudeGuardReading(home: home, vault: vault) : nil
        let chatgpt: GuardReading? = assistant.wantsChatGPT
            ? Self.chatgptGuardReading(codex: Self.codexFolder(home: home), home: home) : nil
        // (0.16.0) A file that cannot be read says nothing either way, so it
        // never makes the screen claim the guard is off. Only a reading that
        // really found it off does.
        safetyOff = claude == .off || chatgpt == .off
        let unsure: String? = safetyOff ? nil
            : (claude == .cannotTell ? "Claude" : (chatgpt == .cannotTell ? "ChatGPT" : nil))
        if unsure != unreadableSettingsOf { unreadableSettingsOf = unsure }
        safetyUnknown = unsure != nil
        // The guard and the skills are compared with this app's pack only when
        // the wiki and the pack are the SAME version. While an update is pending
        // they are expected to differ, and the update brings them level. And when
        // the wiki is NEWER than this app (the owner updated another way, then
        // opened an old copy of Moblee), this app's copies are the older ones:
        // offering to "repair" with them would put an older guard and older
        // skills over newer ones and call it bringing them up to date.
        let versionsLevel = wikiVersion == packVersion
            || (!Self.isNewer(packVersion, than: wikiVersion) && !Self.isNewer(wikiVersion, than: packVersion))
        guardStale = !safetyOff && versionsLevel && !guardIsMoblees() && !repairSetAside
        // (v0.9.4) The skills are now looked at in two parts. One a Repair can
        // put right, and one it cannot: see `surveySkills`.
        let skills = versionsLevel ? surveySkills() : (put: false, foreign: [])
        if foreignSkills != skills.foreign { foreignSkills = skills.foreign }
        repairOther = safetyOff || guardStale || (skills.put && !repairSetAside)
        needsRepair = historyCard || repairOther
        askHistory()
    }

    /// (0.18.3) The wiki's history (its hidden .git folder) is missing or
    /// damaged, and Moblee keeps a copy of it outside the wiki to bring it
    /// back from (`scripts/history-copy.py`). Put back then restores it first,
    /// before anything else it does. The app does not judge this itself: the
    /// script says (`--health`), so the screen and the restore can never
    /// disagree about what counts as lost.
    @Published var historyLost = false

    /// (0.18.3) Not now, after a Put back for the history did not work: the
    /// card stays away until the next check-up (Check my wiki) or the next
    /// opening of the app. Before a Put back has been tried there is no Not
    /// now for it, as there is none for a guard that is off.
    @Published var historySetAside = false {
        didSet { if historySetAside != oldValue { settleHistory(historyLost) } }
    }

    /// Whether the home screen shows the card for the history.
    var historyCard: Bool { historyLost && !historySetAside }

    /// What else the card is for, as `checkSafety` last found it, so that the
    /// history's answer, which comes later, can be added to it.
    private var repairOther = false
    private var historyAsked = 0

    /// (0.18.3) Where Moblee keeps the copies of wikis' histories.
    nonisolated static func historyRoot(home: URL) -> URL {
        home.appendingPathComponent("Library/Application Support/Moblee/history", isDirectory: true)
    }

    /// (0.18.3) Whether the script is worth asking at all: only when the
    /// wiki's folder and its wiki/ folder are there (a wiki on a disk that is
    /// not plugged in is not a wiki that lost its history) and some copy of a
    /// history is kept on this Mac. Read from the files, and cheap.
    nonisolated static func historyWorthAsking(home: URL, vault: URL) -> Bool {
        let fm = FileManager.default
        var isDir: ObjCBool = false
        guard fm.fileExists(atPath: vault.path, isDirectory: &isDir), isDir.boolValue,
              fm.fileExists(atPath: vault.appendingPathComponent("wiki").path, isDirectory: &isDir),
              isDir.boolValue else { return false }
        let root = historyRoot(home: home)
        guard let names = try? fm.contentsOfDirectory(atPath: root.path) else { return false }
        return names.contains { fm.fileExists(atPath: root.appendingPathComponent($0).appendingPathComponent("copy.git/HEAD").path) }
    }

    /// (0.18.3) What `history-copy.py --health` said, from its one line:
    /// `@@moblee-history health=<h> copy=<yes|no> lost=<yes|no>`. Nil when no
    /// such line was printed, which counts as not lost.
    nonisolated static func historyReading(said: String) -> (health: String, copy: Bool, lost: Bool)? {
        for line in said.split(whereSeparator: \.isNewline).reversed() {
            let words = line.split(separator: " ").map(String.init)
            guard words.first == "@@moblee-history" else { continue }
            var pairs: [String: String] = [:]
            for word in words.dropFirst() {
                let kv = word.split(separator: "=", maxSplits: 1).map(String.init)
                if kv.count == 2 { pairs[kv[0]] = kv[1] }
            }
            guard let health = pairs["health"], let copy = pairs["copy"], let lost = pairs["lost"] else { continue }
            return (health, copy == "yes", lost == "yes")
        }
        return nil
    }

    nonisolated static func historyLost(said: String) -> Bool { historyReading(said: said)?.lost ?? false }

    /// (0.18.3) Ask the pack's `history-copy.py --health` whether the wiki's
    /// history is lost, in the background, and show the card by its answer.
    /// Only the answer to the newest question counts: one asked before a
    /// Put back and answered after it says nothing about the history now.
    func askHistory() {
        historyAsked += 1
        guard let vault, let pack else { settleHistory(false); return }
        let script = pack.appendingPathComponent("scripts/history-copy.py")
        guard Self.historyWorthAsking(home: home, vault: vault),
              FileManager.default.fileExists(atPath: script.path) else { settleHistory(false); return }
        let asked = historyAsked
        EngineTask.output(of: "/usr/bin/python3", [script.path, "--health", "--vault", vault.path],
                          home: home, timeout: 120) { [weak self] _, data in
            guard let self, self.historyAsked == asked, self.vault == vault else { return }
            self.settleHistory(Self.historyLost(said: String(data: data, encoding: .utf8) ?? ""))
        }
    }

    /// (0.18.3) A Put back for the history has ended: the script checked the
    /// history it brought back before saying so, so its exit is the answer
    /// until the next question to it is answered.
    func historyPutBack(succeeded: Bool) {
        historyAsked += 1
        if succeeded { settleHistory(false) }
    }

    private func settleHistory(_ lost: Bool) {
        if lost != historyLost { historyLost = lost }
        let wanted = historyCard || repairOther
        if wanted != needsRepair { needsRepair = wanted }
    }

    /// (0.16.0) What one assistant's files say about the guard. A settings file
    /// that is there but cannot be read (damaged by hand, or half-written) is
    /// `cannotTell`: until 0.16.0 it was read as no hook and no rules, and the
    /// home screen told the owner the guard was off when nothing said so.
    enum GuardReading: Equatable { case on, off, cannotTell }

    /// (0.16.0) Set when a file the guard check needs could not be read, and
    /// nothing else found the guard off. Nothing is claimed either way.
    @Published var safetyUnknown = false
    /// (0.16.0) Whose settings file could not be read ("Claude" or "ChatGPT"),
    /// which the home screen names in its one quiet line about it.
    @Published var unreadableSettingsOf: String?

    /// A file read as a JSON object: the object, `nil` when there is no file at
    /// all, and `.unreadable` when the file is there but is not one.
    enum Settings { case absent, unreadable, read([String: Any]) }

    static func settings(_ url: URL) -> Settings {
        guard FileManager.default.fileExists(atPath: url.path) else { return .absent }
        guard let data = try? Data(contentsOf: url),
              let o = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return .unreadable }
        return .read(o)
    }

    /// The same three tests the check-up makes for Claude: the guard file is
    /// there, Claude's settings run it before every command, and the wiki's own
    /// settings carry Moblee's permission rules.
    static func claudeGuardReading(home: URL, vault: URL) -> GuardReading {
        var unsure = false
        guard FileManager.default.fileExists(atPath: home.appendingPathComponent(".claude/hooks/bash-guard.py").path)
        else { return .off }
        switch settings(home.appendingPathComponent(".claude/settings.json")) {
        case .absent: return .off
        case .unreadable: unsure = true
        case .read(let s):
            let hooks = ((s["hooks"] as? [String: Any])?["PreToolUse"] as? [[String: Any]]) ?? []
            let switchedOn = hooks.contains { entry in
                (entry["hooks"] as? [[String: Any]] ?? []).contains { ($0["command"] as? String ?? "").contains("bash-guard.py") }
            }
            if !switchedOn { return .off }
        }
        var rules = 0
        var rulesUnreadable = false
        for name in ["settings.local.json", "settings.json"] {
            switch settings(vault.appendingPathComponent(".claude/\(name)")) {
            case .absent: break
            case .unreadable: rulesUnreadable = true
            case .read(let s): rules += ((s["permissions"] as? [String: Any])?["allow"] as? [Any])?.count ?? 0
            }
        }
        if rules < 10 {
            if rulesUnreadable { unsure = true } else { return .off }
        }
        return unsure ? .cannotTell : .on
    }

    /// (0.16.0) Where ChatGPT keeps its settings: `CODEX_HOME` when that is set
    /// in the environment the app sees, as ChatGPT's own agent and the pack's
    /// installer read it, and `~/.codex` otherwise. Until 0.16.0 only
    /// `~/.codex` was looked in, so an owner with `CODEX_HOME` set was told the
    /// guard was off. A practice run reads no environment of the real Mac.
    ///
    /// (0.16.0, later) An app opened from Finder or the Dock sees none of the
    /// shell's variables, so `CODEX_HOME` set in a shell profile never reached
    /// it. The pack's installer therefore writes the folder it installed the
    /// guard into to `~/.config/moblee/codex-home` (one line, an absolute
    /// path), and that is read next. The order: the app's own environment,
    /// then that file, then `~/.codex`.
    nonisolated static func codexHomeSetting(home: URL, environment: [String: String]) -> String? {
        let set = (environment["CODEX_HOME"] ?? "").trimmingCharacters(in: .whitespaces)
        if !set.isEmpty { return set }
        return codexHomeFromFile(home: home)
    }

    /// The installer's note of where ChatGPT's folder is, or nil for no note,
    /// or one that is not exactly one absolute path.
    nonisolated static func codexHomeFromFile(home: URL) -> String? {
        let file = home.appendingPathComponent(".config/moblee/codex-home")
        guard let text = try? String(contentsOf: file, encoding: .utf8) else { return nil }
        let lines = text.split(whereSeparator: \.isNewline).map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
        guard lines.count == 1, let path = lines.first, path.hasPrefix("/"), !path.contains("\0") else { return nil }
        return path
    }

    nonisolated static func codexFolder(home: URL, environment: [String: String]) -> URL {
        let set = codexHomeSetting(home: home, environment: environment) ?? ""
        guard !set.isEmpty else { return home.appendingPathComponent(".codex", isDirectory: true) }
        if set == "~" { return home }
        if set.hasPrefix("~/") { return home.appendingPathComponent(String(set.dropFirst(2)), isDirectory: true) }
        if set.hasPrefix("/") { return URL(fileURLWithPath: set, isDirectory: true).standardizedFileURL }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory: true)
            .appendingPathComponent(set, isDirectory: true).standardizedFileURL
    }

    static func codexFolder(home: URL) -> URL {
        codexFolder(home: home, environment: Practice.on ? [:] : ProcessInfo.processInfo.environment)
    }

    /// The guard is there, and entered in ChatGPT's hooks file for both of the
    /// ways ChatGPT can delete, by the full path of the guard in that folder (or
    /// the `$HOME/.codex/…` spelling, where the folder is the usual one), as the
    /// installer itself looks for it.
    static func chatgptGuardReading(codex: URL, home: URL) -> GuardReading {
        let guardFile = codex.appendingPathComponent("hooks/bash-guard.py")
        guard FileManager.default.fileExists(atPath: guardFile.path) else { return .off }
        var marks = [guardFile.path]
        if codex.standardizedFileURL.path == home.appendingPathComponent(".codex").standardizedFileURL.path {
            marks.append(".codex/hooks/bash-guard.py")
        }
        switch settings(codex.appendingPathComponent("hooks.json")) {
        case .absent: return .off
        case .unreadable: return .cannotTell
        case .read(let file):
            let hooks = ((file["hooks"] as? [String: Any])?["PreToolUse"] as? [[String: Any]]) ?? []
            let entered = hooks.contains { entry in
                coversBothWays(entry["matcher"] as? String)
                    && (entry["hooks"] as? [[String: Any]] ?? []).contains { h in
                        let command = h["command"] as? String ?? ""
                        return marks.contains { command.contains($0) }
                    }
            }
            return entered ? .on : .off
        }
    }

    /// A skill wearing one of Moblee's names that Moblee did not put there.
    /// Never replaced, and never repaired: an owner is told which one it is.
    /// Set aside for this opening of the app by "Not now", as a repair about
    /// differing copies is, so nobody is shut out of their tiles for ever.
    @Published var foreignSkills: [String] = []
    @Published var foreignSkillsSetAside = false

    /// Shown only when there is nothing more urgent: a guard that is off, or a
    /// repair that can be made, comes first.
    var showsForeignSkills: Bool {
        !foreignSkills.isEmpty && !foreignSkillsSetAside && !needsRepair && !repairIsForANewerMoblee
    }

    /// Which skill, and what to do about it. At most three are named; an owner
    /// who reads little is not helped by a list of eight.
    /// (stage 4b, screens H4) The words the owner takes to their assistant,
    /// put on the clipboard by "Copy the words and open Claude".
    static func foreignSkillWords(_ names: [String]) -> String {
        let shown = names.map { "“\($0)”" }.joined(separator: ", ")
        return names.count == 1
            ? "Please rename the skill \(shown) in my skills folder. Its name is one of Moblee's own, so Moblee cannot put its own back."
            : "Please rename these skills in my skills folder: \(shown). Their names are Moblee's own, so Moblee cannot put its own back."
    }

    static func foreignSkillSentence(_ names: [String], talksTo: String) -> String {
        let shown = names.prefix(3).map { "“\($0)”" }
        let rest = names.count - shown.count
        let tail = rest > 0 ? ", and \(rest) more" : ""
        if names.count == 1 {
            return "A skill called \(shown[0]) is not Moblee's, and Moblee will not change it. "
                + "Ask \(talksTo) to rename it, then open Moblee again."
        }
        return "These skills are not Moblee's: \(shown.joined(separator: ", "))\(tail). "
            + "Moblee will not change them. Ask \(talksTo) to rename them, then open Moblee again."
    }

    /// ChatGPT can delete in two ways, by a shell command (`Bash`) and with its
    /// file-editing tool (`apply_patch`), and the guard's entry must name both.
    /// This Moblee writes exactly `Bash|apply_patch`. A later one may name
    /// more tools beside them; that is still "on", and an app that called it
    /// "off" would press an older entry and an older guard on a newer wiki.
    static func coversBothWays(_ matcher: String?) -> Bool {
        let named = Set((matcher ?? "").split(separator: "|").map { $0.trimmingCharacters(in: .whitespaces) })
        return named.contains("Bash") && named.contains("apply_patch")
    }

    /// The owner said "Not now" to a Repair that is about copies differing, not
    /// about the guard being off (that one is never set aside). For this opening
    /// of the app only. An owner who changed their guard on purpose can then
    /// still reach their tiles.
    @Published var repairSetAside = false { didSet { if repairSetAside != oldValue { checkSafety() } } }

    /// True when the wiki was made or updated by a newer Moblee than this app.
    var wikiIsNewerThanApp: Bool { Self.isNewer(wikiVersion, than: packVersion) }

    /// `~/.config/moblee/package-path` is how Claude and the check-up find the
    /// Moblee folder. The app is what brings a newer folder to the Mac, so the
    /// app keeps that note pointing at the folder it is using. Left pointing at
    /// an older one, the check-up compared the guard and the skills with stale
    /// copies and raised two false alarms (second run on a fresh account,
    /// 20 September 2026). The older folder stays where it is; nothing is deleted.
    private func pointAtPack() {
        // Never towards an older folder: a wiki newer than this app keeps the
        // note its own, newer, Moblee wrote.
        guard let pack, !wikiIsNewerThanApp else { return }
        let note = home.appendingPathComponent(".config/moblee/package-path")
        if Self.read(note) == pack.path { return }
        try? FileManager.default.createDirectory(at: note.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? (pack.path + "\n").write(to: note, atomically: true, encoding: .utf8)
    }

    /// The guard on the Mac must be this Moblee's guard, as the check-up also
    /// asks: an older copy does not know the newer pack's own scripts and would
    /// refuse Claude the pack's tools. Repair puts it level and keeps the old one.
    private func guardIsMoblees() -> Bool {
        guard let pack else { return true }      // not known yet; looked at again once the pack is settled
        guard let ours = try? Data(contentsOf: pack.appendingPathComponent("safety/bash-guard.py")) else { return true }
        // One copy for each assistant in use: Claude's, ChatGPT's, or both.
        var places: [String] = []
        if assistant.wantsClaude { places.append(".claude/hooks/bash-guard.py") }
        var files = places.map { home.appendingPathComponent($0) }
        if assistant.wantsChatGPT { files.append(Self.codexFolder(home: home).appendingPathComponent("hooks/bash-guard.py")) }
        return files.allSatisfy { (try? Data(contentsOf: $0)) == ours }
    }

    /// Every pack Moblee has settled on this Mac. The app copies the pack it
    /// carries to `~/Library/Application Support/Moblee/pack-<version>` and
    /// never removes an older one, so these are, together, the record of every
    /// Moblee that has ever run here and of exactly what its skills held.
    /// Oldest first, so `.last` is the newest.
    ///
    /// (v0.9.6) Sorted BY VERSION and not as text. As text, `pack-0.10.0` comes
    /// before `pack-0.9.5`, because "1" is less than "9" — so the moment Moblee
    /// reaches 0.10 the newest pack on the Mac would be reported as the oldest,
    /// and `.last` would hand back 0.9-something. Nothing shows it today, which
    /// is exactly why it was worth fixing before it does: the check-up button
    /// falls back to `.last` to find the check-up to run (`ClinicScreen.pack`),
    /// and it would have run an older check-up than the app itself carries.
    static func mobleePacks(home: URL) -> [URL] {
        let base = home.appendingPathComponent("Library/Application Support/Moblee", isDirectory: true)
        let names = ((try? FileManager.default.contentsOfDirectory(atPath: base.path)) ?? [])
            .filter { $0.hasPrefix("pack-") }
            .sorted { a, b in
                let va = String(a.dropFirst("pack-".count)), vb = String(b.dropFirst("pack-".count))
                // A tie on version, or a folder whose name is not a version at
                // all (both parse to nothing and compare equal), falls back to
                // the text, so the order is always settled and never arbitrary.
                if isNewer(vb, than: va) { return true }
                if isNewer(va, than: vb) { return false }
                return a < b
            }
        return names.map { base.appendingPathComponent($0, isDirectory: true) }
    }

    /// The record `scripts/install-skills.sh` keeps of the skills Moblee itself
    /// put in each folder, read exactly as the script reads it: one name to a
    /// line, matched whole. A missing record for Claude's folder is seeded by
    /// the script, on its next run, from whatever Moblee skills are there
    /// (`seed_record_once`), so with no record a skill in Claude's folder
    /// counts as Moblee's here too. `~/.agents/skills` is shared with other
    /// tools and is never seeded that way, which is why it was checked first.
    static func recordedAsMoblees(_ name: String, kind: String, home: URL) -> Bool {
        let file = home.appendingPathComponent(".config/moblee/skills-\(kind)")
        guard let text = try? String(contentsOf: file, encoding: .utf8) else { return kind == "claude" }
        return text.split(separator: "\n", omittingEmptySubsequences: false).contains { String($0) == name }
    }

    /// The same comparison `diff -rq -x .DS_Store` makes, which is the one the
    /// skills script makes: every file in both folders, by name and by content.
    static func sameTree(_ a: URL, _ b: URL) -> Bool {
        let fm = FileManager.default
        var aIsFolder: ObjCBool = false, bIsFolder: ObjCBool = false
        guard fm.fileExists(atPath: a.path, isDirectory: &aIsFolder),
              fm.fileExists(atPath: b.path, isDirectory: &bIsFolder),
              aIsFolder.boolValue == bIsFolder.boolValue else { return false }
        if !aIsFolder.boolValue {
            guard let x = try? Data(contentsOf: a), let y = try? Data(contentsOf: b) else { return false }
            return x == y
        }
        func kept(_ u: URL) -> [String] {
            ((try? fm.contentsOfDirectory(atPath: u.path)) ?? []).filter { $0 != ".DS_Store" }.sorted()
        }
        let here = kept(a)
        guard here == kept(b) else { return false }
        return here.allSatisfy { sameTree(a.appendingPathComponent($0), b.appendingPathComponent($0)) }
    }

    /// Each of Moblee's skills must be there, and be Moblee's: a folder of the
    /// right name holding something else means the companion is missing without
    /// anyone being told.
    ///
    /// (v0.9.4) It matters WHICH something else, because the two want opposite
    /// answers. An owner who installed with ChatGPT before the record existed
    /// (a live failure, 24 September 2026) had Moblee's own skills in
    /// `~/.agents/skills` from an earlier Moblee. They were not this pack's
    /// copies, so the app said a skill was missing; they were not in the
    /// record, so `install-skills.sh --update` would not replace them; and the
    /// app offered, for ever, a Repair that could not succeed. So:
    ///
    ///   `put`     — the skill is not there at all, or it is a copy the skills
    ///               script will replace (it is in the script's record, or its
    ///               content matches one of the Moblee packs on this Mac).
    ///               A Repair really can put these right.
    ///   `foreign` — it is neither. It is the owner's, or another tool's.
    ///               It is never replaced, never moved and never deleted;
    ///               it is named on the screen instead.
    private func surveySkills() -> (put: Bool, foreign: [String]) {
        guard let pack else { return (false, []) }   // not known yet; looked at again once the pack is settled
        let fm = FileManager.default
        let source = pack.appendingPathComponent("skills", isDirectory: true)
        guard let names = try? fm.contentsOfDirectory(atPath: source.path) else { return (false, []) }
        // Claude keeps its skills in ~/.claude/skills and ChatGPT in ~/.agents/skills;
        // the same files go to each that is in use.
        var places: [(folder: String, kind: String)] = []
        if assistant.wantsClaude { places.append((".claude/skills", "claude")) }
        if assistant.wantsChatGPT { places.append((".agents/skills", "chatgpt")) }
        let packs = [pack] + Self.mobleePacks(home: home).filter { $0.path != pack.path }
        var put = false
        var foreign: [String] = []
        for name in names.sorted() {
            guard let ours = try? Data(contentsOf: source.appendingPathComponent("\(name)/SKILL.md")) else { continue }
            for place in places {
                let there = home.appendingPathComponent("\(place.folder)/\(name)", isDirectory: true)
                guard let theirs = try? Data(contentsOf: there.appendingPathComponent("SKILL.md")) else {
                    put = true                       // nothing of that name: the script simply copies it in
                    continue
                }
                if theirs == ours { continue }       // this Moblee's own copy, already in place
                if Self.recordedAsMoblees(name, kind: place.kind, home: home)
                    || packs.contains(where: { Self.sameTree($0.appendingPathComponent("skills/\(name)"), there) }) {
                    put = true                       // an earlier Moblee's: a Repair brings it level
                } else if !foreign.contains(name) {
                    foreign.append(name)             // somebody else's: named, never touched
                }
            }
        }
        return (put, foreign)
    }

    /// Before a repair, the app writes down what it has proved.
    ///
    /// `scripts/install-skills.sh` will only replace a skill it can prove
    /// Moblee put there, and the record beside the owner's choice
    /// (`~/.config/moblee/skills-claude`, `~/.config/moblee/skills-chatgpt`) is
    /// where that proof is kept. A skill left by an install from before that
    /// record existed is in no record, so the script would not replace it and
    /// the app's repair could not succeed, for ever (a live failure,
    /// 24 September 2026).
    ///
    /// The app has just proved, by content against the Moblee packs on this
    /// Mac, that the skill IS Moblee's. Writing the name down is how that proof
    /// reaches the script. Nothing is ever written for a skill that matches no
    /// pack: that one is the owner's, and it is named on the screen instead.
    /// The record is only ever added to, one name to a line, as the script adds
    /// to it.
    @discardableResult
    func recordEarlierMoblees() -> [String] {
        guard let pack else { return [] }
        let fm = FileManager.default
        let source = pack.appendingPathComponent("skills", isDirectory: true)
        guard let names = try? fm.contentsOfDirectory(atPath: source.path) else { return [] }
        var places: [(folder: String, kind: String)] = []
        if assistant.wantsClaude { places.append((".claude/skills", "claude")) }
        if assistant.wantsChatGPT { places.append((".agents/skills", "chatgpt")) }
        let packs = [pack] + Self.mobleePacks(home: home).filter { $0.path != pack.path }
        var noted: [String] = []
        for name in names.sorted() {
            guard let ours = try? Data(contentsOf: source.appendingPathComponent("\(name)/SKILL.md")) else { continue }
            for place in places {
                let there = home.appendingPathComponent("\(place.folder)/\(name)", isDirectory: true)
                guard let theirs = try? Data(contentsOf: there.appendingPathComponent("SKILL.md")),
                      theirs != ours,
                      !Self.recordedAsMoblees(name, kind: place.kind, home: home),
                      packs.contains(where: { Self.sameTree($0.appendingPathComponent("skills/\(name)"), there) })
                else { continue }
                if Self.addToRecord(name, kind: place.kind, home: home) { noted.append(name) }
            }
        }
        return noted
    }

    /// One name added to one record, as `record_here` in the skills script adds
    /// it. True when it was written.
    @discardableResult
    static func addToRecord(_ name: String, kind: String, home: URL) -> Bool {
        let file = home.appendingPathComponent(".config/moblee/skills-\(kind)")
        let was = (try? String(contentsOf: file, encoding: .utf8)) ?? ""
        if was.split(separator: "\n", omittingEmptySubsequences: false).contains(where: { String($0) == name }) {
            return false
        }
        let now = was.isEmpty || was.hasSuffix("\n") ? was + name + "\n" : was + "\n" + name + "\n"
        try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(),
                                                 withIntermediateDirectories: true)
        do { try now.write(to: file, atomically: true, encoding: .utf8) } catch { return false }
        return true
    }

    /// The same survey, told where to look, so the logic check can lay out a
    /// pack, a settled older pack and two skills folders and read the answer
    /// without a wiki, a window or a script.
    func surveySkillsForTest(pack: URL, home: URL, assistant: Assistant) -> (put: Bool, foreign: [String]) {
        self.pack = pack
        self.home = home
        self.assistant = assistant
        return surveySkills()
    }

    /// Plain words only on a tile: a request cannot put anything else there.
    static func plain(_ s: String, limit: Int) -> String {
        let kept = s.unicodeScalars.filter {
            // (0.16.0) ";" and "/" kept: dropping the semicolon turned "It drafts; you send." into "It drafts you send."
            CharacterSet.alphanumerics.contains($0) || " .,;/'!?-:()&".unicodeScalars.contains($0)
        }
        return String(String(String.UnicodeScalarView(kept)).prefix(limit))
    }

    static func safeName(_ s: String) -> Bool {
        guard let first = s.first, s.count <= 60, first.isASCII, first.isLetter || first.isNumber else { return false }
        return s.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-" || $0 == "_") }
    }

    /// A tile for one of the checklist's own items, in the pack's own words:
    /// nil for a key the pack does not list, or one the app cannot add. The
    /// suggested tiles and the Add more screen both make theirs here. (0.14.0:
    /// lifted out of `readRequests`, unchanged.)
    func itemTile(_ key: String, why: String) -> Tile? {
        guard let c = catalogue[key] else { return nil }
        let how = How(rawValue: c["how"] as? String ?? "terminal") ?? .terminal
        if how == .hidden { return nil }
        let mb = c["space_mb"] as? Int ?? 0
        let paid = c["paid"] as? Bool ?? false
        // (stage 4) The card says how long and whether it costs money, as
        // drawing A-02 has it; the room it takes is on the Before page, with
        // the other two facts (`itemFacts`), where the owner decides.
        let detail = "About \(c["minutes"] as? Int ?? 1) min · " + (paid ? "can cost money" : "free")
        var tile = Tile(kind: .item, key: key, title: c["title"] as? String ?? key,
                        why: why, detail: detail, how: how, paid: paid)
        // The pack's own words for the three cards; a list of any other shape is ignored.
        if let steps = c["steps"] as? [[String]], steps.count == 3, steps.allSatisfy({ $0.count == 2 }) {
            tile.steps = steps
        }
        tile.ownerSteps = Self.ownerSteps(c["owner_steps"])
        tile.signin = Self.plain(c["signin"] as? String ?? "", limit: 120)
        // The pack's own words, as its titles are: `plain` would take the quotation marks out.
        tile.notice = c["notice"] as? String ?? ""
        tile.small = Self.isSmall(how: how, minutes: c["minutes"] as? Int ?? 99, mb: mb, paid: paid)
        return tile
    }

    /// (stage 3, review 2's "one add flow") An item that adds itself, takes a
    /// minute or so and almost no room, and is free, is added on its first
    /// press with no Before; anything bigger shows Before first, even when it
    /// adds itself, so ten minutes of downloads never start on a stray click.
    static let smallMB = 50
    static let smallMinutes = 3
    /// (0.18.4) A built thing's job always starts with python3 (job-switch.py).
    static let jobNotice = "Your Mac may show a notice that “python3” can run in the background. That is this job, and it is meant to be there."

    static func isSmall(how: How, minutes: Int, mb: Int, paid: Bool) -> Bool {
        how == .silent && !paid && mb <= smallMB && minutes <= smallMinutes
    }

    /// (0.17.0) The pack's three cards for what only the owner can do in the
    /// item's own app: exactly three, each a title and a detail in plain words
    /// and, optionally, the name of a picture. Anything else is ignored, so a
    /// list of the wrong shape shows the Terminal cards alone.
    static func ownerSteps(_ raw: Any?) -> [[String]] {
        guard let steps = raw as? [[String]], steps.count == 3,
              steps.allSatisfy({ ($0.count == 2 || $0.count == 3) && !$0[0].isEmpty && !$0[1].isEmpty }) else { return [] }
        return steps.map { s in
            let picture = s.count == 3 && !s[2].isEmpty
                && s[2].allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == ".") }) ? s[2] : "hand.tap.fill"
            return [plain(s[0], limit: 40), plain(s[1], limit: 80), picture]
        }
    }

    /// (0.17.0) An item that works whatever the assistant (dictation works
    /// across the whole Mac), so an owner on ChatGPT alone is offered it too.
    func worksWithAnyAssistant(_ key: String) -> Bool { catalogue[key]?["any_assistant"] as? Bool ?? false }

    /// (0.17.0) An item new in this Moblee's release line, offered under For
    /// you in Add more, where the end of an update leads.
    func isNewItem(_ key: String) -> Bool { catalogue[key]?["new"] as? Bool ?? false }

    /// (0.14.0) For the picture files and the logic checks only: the checklist's
    /// list as the pack gives it, without a pack settled into place.
    func useCatalogue(_ list: [[String: Any]]) {
        catalogue = [:]
        for entry in list { if let k = entry["key"] as? String { catalogue[k] = entry } }
        catalogueOrder = list.compactMap { $0["key"] as? String }
    }

    /// (stage 2, adding) For the logic checks only: a pack for the black
    /// window's command file to name, without settling one into place.
    func usePackForTest(_ url: URL?) { pack = url }

    /// (0.14.0) The checklist's own line on what an item is for, and its group.
    func itemWhat(_ key: String) -> String { Self.plain(catalogue[key]?["what"] as? String ?? "", limit: 200) }
    func itemGroup(_ key: String) -> String { catalogue[key]?["group"] as? String ?? "" }

    /// (0.14.0) Ask the pack what is in place. Read only and quick: nothing is
    /// run but the report itself.
    func loadParts(afterLook: (code: Int32, before: String?)? = nil) {
        guard let pack else { return }
        let asked = wikiGeneration
        EngineTask.output(of: "/usr/bin/python3",
                          [pack.appendingPathComponent("scripts/moblee-setup.py").path, "--parts"],
                          home: home, timeout: 120) { [weak self] code, data in
            guard let self, self.wikiGeneration == asked else { return }
            if code == 0, let fresh = Parts.parse(data) {
                self.partsUnreadable = false
                if fresh != self.parts { self.parts = fresh }
                if let look = afterLook { self.lookFailed = AddMore.lookFailed(code: look.code, before: look.before, after: fresh.checked) }
                // A wiki the checklist has never looked at: look now, once, so
                // that "not set up" is never said of something that is.
                // (0.15.2) Likewise a record more than a day old, or one that has
                // never seen an item: something added another way (the Hub's own
                // join note, GitHub's tool from Homebrew) showed as "Not set up".
                if AddMore.needsFreshLook(fresh, now: Date()) && !self.lookedThisOpening { self.lookAgain() }
            } else {
                // (0.15.2) After a look, a report that could not be read means the
                // screen is still showing the old one: say so.
                if afterLook != nil { self.lookFailed = true }
                if self.parts == nil { self.partsUnreadable = true }
            }
        }
    }
    private var lookedThisOpening = false

    /// (0.14.0) "Look again": the checklist's own check, which tests every item
    /// and changes nothing on the Mac (it saves its record and a report in the
    /// wiki's outputs folder), then the parts report afresh.
    func lookAgain() {
        // Never beside something being added: the check and an add both write
        // the checklist's record, and whichever finished last would win.
        guard let pack, canLookAgain else { return }
        lookedThisOpening = true
        // A practice run asks nothing of the real Mac's tools.
        guard !Practice.on else { return }
        lookingAgain = true
        lookFailed = false
        let before = parts?.checked
        let asked = wikiGeneration
        // (0.15.2) Stopped after ten minutes, so the screen never waits for ever.
        EngineTask.output(of: "/usr/bin/python3",
                          [pack.appendingPathComponent("scripts/moblee-setup.py").path, "--check"],
                          home: home, timeout: 600) { [weak self] code, _ in
            guard let self else { return }
            // (stage 4b) The generation first: a look for the wiki left behind
            // must not clear the flag of a look for the wiki now open.
            guard self.wikiGeneration == asked else { return }
            self.lookingAgain = false
            self.refreshStates()
            self.loadParts(afterLook: (code: code, before: before))
        }
    }

    /// (0.15.2) True when the last Look again did not finish (it broke, or was
    /// stopped), so the screen says Moblee could not look just now instead of
    /// showing the old record as if it were new.
    @Published var lookFailed = false

    /// (0.14.0) Something is being added, from a suggested tile or this screen.
    /// (0.15.1) Or in a Terminal window the app opened, which writes the same
    /// record: until 0.15.1 Look again could start while that window was still
    /// adding, and whichever finished last won.
    var somethingRunning: Bool {
        // (stage 3) Or one of the pack's runs that has handed over and is still
        // going: GitHub's sign-in waits for the owner on GitHub's page.
        // (security read L1) And the app's own look at something handed over,
        // which writes the same record an add writes.
        tiles.contains { $0.state == .running } || chosen.contains { $0.state == .running } || addingInTerminal
            || !tasks.isEmpty || !rechecking.isEmpty
    }

    /// (0.15.1) Whether the checklist is adding an item anywhere on this Mac:
    /// a Terminal window's `moblee-setup.py --only`, which is the only way one
    /// runs outside the app. A practice run asks nothing of the real Mac.
    /// (stage 4c, cold review N1) Only a run Moblee did not start itself. The
    /// app's own adds (GitHub's sign-in above all, which waits up to sixteen
    /// minutes) run the same `moblee-setup.py --only`, and until now they were
    /// counted as a Terminal window's, so a real quit during GitHub's sign-in
    /// met the plain "busy" refusal and never the offer to stop it. A run is
    /// the app's own when Moblee is among its parents (the script itself, or
    /// the Python it hands over to); anything else is a Terminal window's.
    static func checklistAdding(ownPID: Int32 = ProcessInfo.processInfo.processIdentifier) -> Bool {
        guard !Practice.on else { return false }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/ps")
        p.arguments = ["-axww", "-o", "pid=,ppid=,command="]
        let out = Pipe()
        p.standardOutput = out
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return false }
        let table = out.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        return terminalAdding(in: String(decoding: table, as: UTF8.self), ownPID: ownPID)
    }

    /// Reads a process list (`pid ppid command` per line, as `ps` gives it):
    /// whether any `moblee-setup.py --only` in it is not a child, or a
    /// grandchild, of `ownPID`. Not private, so the logic check can hand it a
    /// made-up list, which is the only way to see the real-run path.
    nonisolated static func terminalAdding(in table: String, ownPID: Int32) -> Bool {
        var parent: [Int32: Int32] = [:]
        var adds: [Int32] = []
        for line in table.split(separator: "\n") {
            let parts = line.split(separator: " ", maxSplits: 2, omittingEmptySubsequences: true)
            guard parts.count == 3, let pid = Int32(parts[0]), let ppid = Int32(parts[1]) else { continue }
            parent[pid] = ppid
            if parts[2].contains("moblee-setup.py --only") { adds.append(pid) }
        }
        return adds.contains { pid in
            var at = pid
            for _ in 0..<64 {
                guard let up = parent[at] else { break }
                if up == ownPID { return false }
                if up <= 1 { break }
                at = up
            }
            return true
        }
    }

    /// For the logic check: a run that waits for the owner elsewhere, as
    /// GitHub's sign-in does, held without starting anything.
    func holdRunForTest(_ id: String) { tasks[id] = EngineTask() }
    var canLookAgain: Bool { !lookingAgain && !somethingRunning }

    /// (0.14.0) Opened from the home screen or the end of an update.
    func openAddMore() {
        menuOpen = false
        // Claude's suggestions and the checklist's groups are Claude's: a wiki
        // for ChatGPT alone opens on what it comes with.
        addMoreSection = assistant == .chatgpt ? .inWiki : .forYou
        addMoreOpenRow = nil
        addMoreOpen = true
        loadParts()
    }

    /// (0.16.0) The ordinary home screen is showing: no explanation, update,
    /// repair, Trust step or Add more in its place. Only then does the window's
    /// corner hold the home screen's own read-aloud and menu.
    var showsMainHome: Bool {
        explaining == nil && !addMoreOpen && !updateAvailable && !repairIsForANewerMoblee
            && !needsRepair && !showsForeignSkills && !((trustPending && !trustSetAside) || trustOpen)
    }

    /// (0.18.0) The home screen is showing one of its own states, all rebuilt
    /// to the Mac redesign: the ordinary screen, the update, the repair and the
    /// two refusals, and (stage 2) Add more. The Trust steps are a screen of
    /// their own, not yet rebuilt.
    var showsRebuiltHome: Bool {
        // (stage 2, adding) Add more is rebuilt too, and the add panel is a
        // sheet over the screen it was opened on, which stays the same screen.
        if addMoreOpen { return true }
        if updateAvailable || repairIsForANewerMoblee || needsRepair || showsForeignSkills { return true }
        return !((trustPending && !trustSetAside) || trustOpen)
    }

    /// (0.16.0) "For you" in Add more: the checklist's own items among Claude's
    /// suggestions, in the order the home screen shows them, three at most. The
    /// same tiles the home screen draws, from the same request list.
    var forYou: [Tile] {
        Array(tiles.filter { $0.kind == .item }
            .sorted { Self.rank($0.state) < Self.rank($1.state) }
            .prefix(3))
    }

    /// The order suggestions are shown in: what can simply be added first, what
    /// was sent elsewhere next, what cannot be added after, and what is done last.
    nonisolated static func rank(_ s: TileState) -> Int {
        switch s {
        case .running: return 0
        case .waiting, .failed: return 1
        case .handedOver: return 2
        case .blocked: return 3
        case .done: return 4
        }
    }

    /// (0.16.0) The plain facts about one of the checklist's items, for its row
    /// in Add more: how it is added, how long it takes, the room it takes, and
    /// whether it can cost money.
    struct Facts: Equatable { let how: String; let minutes: String; let size: String?; let paid: Bool }

    func itemFacts(_ key: String) -> Facts? {
        guard let c = catalogue[key] else { return nil }
        let how = How(rawValue: c["how"] as? String ?? "terminal") ?? .terminal
        let mb = c["space_mb"] as? Int ?? 0
        return Facts(how: Self.howWords(how),
                     minutes: "About \(c["minutes"] as? Int ?? 1) min",
                     size: mb > 0 ? (mb >= 1000 ? String(format: "%.1f GB", Double(mb) / 1000) : "\(mb) MB") : nil,
                     paid: c["paid"] as? Bool ?? false)
    }

    static func howWords(_ how: How) -> String {
        switch how {
        case .silent: return "Adds itself"
        case .terminal: return "In a Terminal window"
        case .clicks: return "A few clicks in Claude"
        case .say: return "Said to Claude in its Code tab"
        case .handoff: return "Adds itself, then a few steps of yours"
        case .hidden: return ""
        }
    }

    /// (0.14.0) The owner pressed Add on one of the checklist's items in the Add
    /// more screen: the same three ways in as a suggested tile (on its own, in a
    /// Terminal window, or by clicks inside Claude), with the same explanations.
    /// (stage 3) `confirmed`: the owner has pressed Add on Before, so an item
    /// that adds itself is started now rather than shown Before again.
    func addFromList(_ key: String, confirmed: Bool = false) {
        // Not while the checklist is looking, and not a second time while the
        // same item is already being added from a suggested tile.
        guard !lookingAgain else { return }
        if tiles.contains(where: { $0.kind == .item && $0.key == key && $0.state == .running }) { return }
        // (0.15.1) An item handed over from a suggested tile is the row's state
        // (`extraState` reads the tiles first), so "Open it again" opens that
        // tile again, exactly as the tile's own button does on the home screen.
        // Before, this returned early and the button did nothing.
        if let t = tiles.first(where: { $0.kind == .item && $0.key == key && $0.state == .handedOver }) {
            press(t)
            return
        }
        // (0.16.0) An item Claude suggested and still waiting is added through
        // its own tile, so the card on the home screen moves with the row.
        if let t = tiles.first(where: { $0.kind == .item && $0.key == key && ($0.state == .waiting || $0.state == .failed) }),
           !chosen.contains(where: { $0.key == key }) {
            press(t, confirmed: confirmed)
            return
        }
        if let i = chosen.firstIndex(where: { $0.key == key }) {
            guard chosen[i].state == .waiting || chosen[i].state == .failed || chosen[i].state == .handedOver else { return }
            // (0.18.0) Open again goes straight back to the Your turn panel.
            if chosen[i].state == .handedOver { press(chosen[i]); return }
            chosen[i].state = .waiting
            chosen[i].note = ""
            press(chosen[i], confirmed: confirmed)
            return
        }
        guard var tile = itemTile(key, why: itemWhat(key)) else { return }
        tile.asked = "add-more"
        chosen.append(tile)
        press(tile, confirmed: confirmed)
    }

    /// (0.14.0) What the Add more screen shows for one of the checklist's items:
    /// a press in this opening of the app first, then the checklist's record.
    func extraState(_ key: String) -> ExtraState {
        // A suggested tile for the same item first, then a press on this screen,
        // then the checklist's record.
        for t in tiles.filter({ $0.kind == .item && $0.key == key }) + chosen.filter({ $0.key == key }) {
            switch t.state {
            case .running: return .adding
            case .done: return .on
            case .handedOver: return .handedOver(t.how)
            case .failed, .blocked: if chosen.contains(where: { $0.id == t.id }) { return .failed(t.note) }
            case .waiting: break
            }
        }
        switch parts?.extras[key] {
        case "on": return .on
        case "off": return .off
        case "unseen":
            // Made by clicks inside Claude, where neither Moblee nor the check can
            // see: the owner's own Done is the word on it.
            return ownerSaidDone().contains { $0 == "item:\(key)" || $0.hasPrefix("item:\(key)@") } ? .on : .unseen
        default: return .unknown
        }
    }

    /// (0.14.0) "Done" on a row handed over to clicks inside Claude.
    func doneFromList(_ key: String) {
        // (0.15.1) The same tiles `extraState` reads, in the same order: a
        // suggested tile handed over to clicks first, then a press on this
        // screen. Before, only this screen's presses were searched, so Done on
        // a row the home screen had handed over did nothing.
        if let t = tiles.first(where: { $0.kind == .item && $0.key == key && $0.state == .handedOver })
            ?? chosen.first(where: { $0.key == key }) { markDone(t) }
    }

    enum ExtraState: Equatable { case on, off, unseen, unknown, adding, handedOver(How), failed(String) }

    // MARK: (stage 2, adding) the add panel

    /// The tile an Add more row stands for: Claude's suggestion of it, a press
    /// on this screen, or, for neither, a new one in the pack's own words.
    func rowTile(_ key: String) -> Tile? {
        if let t = tiles.first(where: { $0.kind == .item && $0.key == key }) { return t }
        if let t = chosen.first(where: { $0.key == key }) { return t }
        guard var t = itemTile(key, why: itemWhat(key)) else { return nil }
        t.asked = "add-more"
        return t
    }

    /// The row's name was pressed: its Before panel, to read, for any item,
    /// one that adds itself included.
    func showBefore(_ key: String) {
        guard !lookingAgain, let t = rowTile(key) else { return }
        explaining = t
        addStage = t.state == .handedOver ? .yourTurn : .before
    }

    /// Add, on the Before panel. Something that adds itself is added, and the
    /// panel goes; something done elsewhere moves to Your turn.
    func panelAdd() {
        guard let t = explaining else { return }
        switch (t.kind, t.how) {
        case (.skill, _): closePanel(); addSkill(t)
        case (.job, _): closePanel(); press(t)
        // (stage 3) Something the pack adds with no window, including one that
        // then needs the owner elsewhere: started now; Your turn comes when
        // the pack says it is the owner's turn.
        case (_, .silent), (_, .hidden), (_, .handoff): closePanel(); addFromList(t.key, confirmed: true)
        default:
            // An item first met here is the owner's own press, kept with the
            // rest of them so its row follows what happens to it.
            if t.kind == .item, !tiles.contains(where: { $0.id == t.id }), !chosen.contains(where: { $0.id == t.id }) {
                chosen.append(t)
            }
            addStage = .yourTurn
        }
    }

    /// The one button on Your turn: opens the black window, the browser at
    /// Claude's connectors, or the Claude app. A practice run opens nothing.
    func panelOpen() {
        guard let t = explaining else { return }
        if t.how == .handoff {
            // (stage 3) The panel stays: the code is still needed once the
            // place is open, and Moblee ticks it off here when it sees it done.
            if t.openWord == "test" { sendTestAlert() } else { openPlace(t) }
            return
        }
        closePanel()
        if t.how == .terminal { openTerminal(for: t) } else { openClicks(for: t) }
    }

    // MARK: (stage 3) what the pack hands over with no window

    /// What the last Open on Your turn opened, or would have in a practice
    /// run, which opens nothing: for the logic checks and the walk.
    private(set) var lastOpened: String?
    /// The last code Copy carried, in a practice run (which leaves the
    /// owner's clipboard alone): for the logic checks and the walk.
    private(set) var copiedInPractice: String?
    /// The owner pressed Quit and reopen Claude (a practice run does nothing).
    private(set) var reopenAsked = 0

    private var realRun: Bool { !Practice.on && home == FileManager.default.homeDirectoryForCurrentUser }

    /// Every copy of one tile, on the home screen, on Add more and in the
    /// open panel, changed together, so what is drawn never lags what is so.
    private func updateTile(_ id: String, _ change: (inout Tile) -> Void) {
        for i in tiles.indices where tiles[i].id == id { change(&tiles[i]) }
        for i in chosen.indices where chosen[i].id == id { change(&chosen[i]) }
        if var e = explaining, e.id == id { change(&e); explaining = e }
    }

    /// The pack's words while it adds something, shown on its card and row.
    func setProgress(_ id: String, _ words: String) {
        let plain = Self.plain(words, limit: 60)
        updateTile(id) { $0.progress = plain }
    }

    /// (stage 3, security read M1) What each item may hand over, and nothing
    /// else: the one button it may have, whether it may carry a code, and the
    /// only pages it may open, compared whole. A line for any other item, or
    /// naming anything else, hands nothing over. The pages are the pack's own
    /// fixed ones (moblee-setup.py's CLAUDE_EXTENSION_URL, CLIPPER_EXTENSION_URL
    /// and GITHUB_DEVICE_URL), which a logic check holds equal.
    struct HandOver {
        let open: String; let code: Bool; let urls: [String]; let app: Bool
        /// "code" for GitHub's, sent while its sign-in still runs; "waiting" for the rest.
        var state = "waiting"
    }
    static let claudeExtensionPage = "https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn"
    static let clipperPage = "https://chromewebstore.google.com/detail/obsidian-web-clipper/cnjifjpddelmedmihgijeibhnjfabmlf"
    static let githubDevicePage = "https://github.com/login/device"
    static let handOvers: [String: HandOver] = [
        "dictation": HandOver(open: "handy", code: false, urls: [], app: true),
        "chrome": HandOver(open: "chrome", code: false, urls: [claudeExtensionPage, clipperPage], app: false),
        "alerts": HandOver(open: "test", code: true, urls: [], app: false),
        "github": HandOver(open: "github", code: true, urls: [githubDevicePage], app: false, state: "code"),
    ]

    nonisolated static func carryCode(_ raw: Any?) -> String {
        guard let s = raw as? String, !s.isEmpty, s.count <= 64,
              s.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-" || $0 == "_") }) else { return "" }
        return s
    }

    /// The pages a line names, each kept only when it is, whole, one of the
    /// pages this item may open.
    static func openableURLs(_ raw: Any?, allowed: [String]) -> [URL] {
        ((raw as? [String]) ?? []).prefix(4).compactMap { s in
            allowed.contains(s) ? URL(string: s) : nil
        }
    }

    func handyPath(_ raw: Any?) -> String {
        guard let s = raw as? String, s.hasSuffix("/Handy.app"), !s.contains("..") else { return "" }
        let ok = s == "/Applications/Handy.app" || s == home.appendingPathComponent("Applications/Handy.app").path
        return ok ? s : ""
    }

    /// The pack says it has done its part and it is the owner's turn: the
    /// tile waits for them (drawn as Your turn, never as a failure), and Your
    /// turn opens unless another panel is already open. False, and nothing
    /// changed, when the line is not one this item may send. Not private, so
    /// the logic check can hand it a line without a run.
    @discardableResult
    func handOff(_ id: String, _ e: EngineTask.Event) -> Bool {
        guard let tile = (tiles + chosen).first(where: { $0.id == id }), tile.kind == .item, tile.how == .handoff,
              e["step"] as? String == tile.key, let rule = Self.handOvers[tile.key],
              e["state"] as? String == rule.state, e["open"] as? String == rule.open else { return false }
        let code = rule.code ? Self.carryCode(e["code"]) : ""
        if rule.code && code.isEmpty { return false }      // its code is the point; none, nothing to hand over
        let urls = Self.openableURLs(e["urls"], allowed: rule.urls)
        if rule.open == "chrome" || rule.open == "github", urls.isEmpty { return false }
        let app = rule.app ? handyPath(e["app"]) : ""
        if rule.app && app.isEmpty { return false }
        let open = rule.open
        let lead = Self.plain(e["detail"] as? String ?? "", limit: 200)
        let then = Self.plain(e["then"] as? String ?? "", limit: 160)
        updateTile(id) { t in
            t.state = .handedOver
            t.progress = ""
            t.openWord = open; t.carry = code; t.urls = urls; t.appPath = app
            t.turnLead = lead; t.turnThen = then; t.turnNote = ""
        }
        if explaining == nil, let t = (tiles + chosen).first(where: { $0.id == id }) {
            explaining = t
            addStage = .yourTurn
        } else if explaining?.id == id {
            addStage = .yourTurn
        }
        return true
    }

    /// Something handed over is seen to be done: Added, in place of its Your turn.
    private func finishHandedOver(_ id: String, note: String = "") {
        updateTile(id) { t in t.state = .done; t.progress = ""; if !note.isEmpty { t.addedNote = note } }
        if explaining?.id == id { addStage = .added }
        else if explaining == nil, let t = (tiles + chosen).first(where: { $0.id == id }) { explaining = t; addStage = .added }
        if addMoreOpen { loadParts() }
    }

    /// The one button on Your turn, for Handy, Chrome and GitHub's page. A
    /// practice run opens nothing, and says what it would have opened.
    func openPlace(_ t: Tile) {
        lastOpened = t.openWord
        guard realRun else { return }
        let ws = NSWorkspace.shared
        switch t.openWord {
        case "handy":
            // (security read L5) The panel can be opened again days later, and
            // the copy in ~/Applications is the owner's to change: its maker's
            // signature is looked at again now, and only then is it opened.
            guard !t.appPath.isEmpty else { return }
            let path = t.appPath
            DispatchQueue.global(qos: .userInitiated).async {
                let signed = Self.handySignedByItsMaker(path)
                DispatchQueue.main.async {
                    MainActor.assumeIsolated {
                        if signed {
                            NSWorkspace.shared.openApplication(at: URL(fileURLWithPath: path), configuration: NSWorkspace.OpenConfiguration())
                        } else {
                            self.updateTile(t.id) { $0.turnNote = AddPanel.handyUnsignedNote }
                        }
                    }
                }
            }
        case "chrome":
            if let chrome = ws.urlForApplication(withBundleIdentifier: "com.google.Chrome"), !t.urls.isEmpty {
                ws.open(t.urls, withApplicationAt: chrome, configuration: NSWorkspace.OpenConfiguration())
            } else {
                t.urls.forEach { ws.open($0) }
            }
        case "github":
            t.urls.first.map { _ = ws.open($0) }
        default:
            break
        }
    }

    /// Handy's maker's team, as scripts/dictation.py has it (TEAM_ID); a logic
    /// check holds the two equal.
    static let handyTeam = "UWFLB4GC25"

    /// Whether this copy is Handy's maker's. (0.18.0 review) codesign must
    /// prove a requirement, an Apple-issued certificate of the maker's team
    /// (scripts/dictation.py's MAKER_REQUIREMENT), and Gatekeeper must accept
    /// the app. Never read from `codesign -dv`'s lines, which an ad-hoc
    /// signature can fill with a TeamIdentifier line of its own. Called off
    /// the main thread.
    nonisolated static func handySignedByItsMaker(_ path: String) -> Bool {
        func exitCode(_ tool: String, _ args: [String]) -> Int32 {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: tool)
            p.arguments = args
            p.standardOutput = FileHandle.nullDevice
            p.standardError = FileHandle.nullDevice
            p.standardInput = FileHandle.nullDevice
            do { try p.run() } catch { return -1 }
            p.waitUntilExit()
            return p.terminationStatus
        }
        let requirement = "=anchor apple generic and certificate leaf[subject.OU] = \"" + handyTeam + "\""
        guard exitCode("/usr/bin/codesign", ["--verify", "--strict", "-R", requirement, path]) == 0 else { return false }
        return exitCode("/usr/sbin/spctl", ["--assess", "--type", "execute", path]) == 0
    }

    /// Copy, beside the code on Your turn. A practice run leaves the owner's
    /// clipboard as it is. (Security read L3) The code is taken off the
    /// clipboard again after a minute, if nothing else has been copied since.
    private(set) var clipboardCleared = 0
    static let clipboardMinute: TimeInterval = 60
    func copyCarry() {
        guard let t = explaining, !t.carry.isEmpty else { return }
        let code = t.carry
        if Practice.on {
            copiedInPractice = code
        } else {
            let board = NSPasteboard.general
            board.clearContents()
            board.setString(code, forType: .string)
            let mark = board.changeCount
            DispatchQueue.main.asyncAfter(deadline: .now() + Self.clipboardMinute) { [weak self] in
                MainActor.assumeIsolated {
                    if board.changeCount == mark, board.string(forType: .string) == code {
                        board.clearContents()
                        self?.clipboardCleared += 1
                    }
                }
            }
        }
        updateTile(t.id) { $0.turnNote = AddPanel.copiedNote }
    }

    /// Send a test, on alerts' Your turn: the pack sends one line to the
    /// owner's own channel. A test that arrives finishes it, as Return did in
    /// the black window; a practice run sends nothing and says so.
    func sendTestAlert() {
        guard let pack, let t = explaining, t.key == "alerts", tasks["test:" + t.id] == nil else { return }
        updateTile(t.id) { $0.turnNote = AddPanel.sendingNote }
        let task = EngineTask()
        tasks["test:" + t.id] = task
        let asked = wikiGeneration
        var sent = false
        var said = ""
        task.run("/usr/bin/python3", [pack.appendingPathComponent("scripts/moblee-setup.py").path, "--test-alert", "--progress"],
                 home: home, token: EngineTask.newToken(),
                 onEvent: { e in
                     guard e["step"] as? String == "alerts" else { return }
                     sent = e["state"] as? String == "sent"
                     said = Self.plain(e["detail"] as? String ?? "", limit: 160)
                 },
                 onEnd: { [weak self] code in
                     guard let self, self.wikiGeneration == asked else { return }
                     self.tasks["test:" + t.id] = nil
                     self.testAlertEnded(t.id, sent: sent && code == 0, said: said)
                 })
    }

    /// Not private, so the logic check can hand it an answer without a run.
    func testAlertEnded(_ id: String, sent: Bool, said: String) {
        if sent { finishHandedOver(id, note: said) }
        else { updateTile(id) { $0.turnNote = said.isEmpty ? AddPanel.notSentNote : said } }
    }

    /// (stage 3) Moblee looks again, by itself, at what was handed over to
    /// another app (Handy, Chrome), when the owner comes back to its window
    /// and every so often while one waits: the pack's own check of that one
    /// item, which changes nothing. Never beside an add or Check again, which
    /// write the same record; never in a practice run, which asks nothing of
    /// the real Mac's tools.
    private var rechecking: Set<String> = []
    private var watchTicks = 0
    func checkHandedOver() {
        guard let pack, !Practice.on, !somethingRunning, !lookingAgain else { return }
        let keys = Set((tiles + chosen).filter {
            $0.kind == .item && $0.how == .handoff && $0.state == .handedOver && $0.openWord != "test"
        }.map(\.key))
        let asked = wikiGeneration
        for key in keys where !rechecking.contains(key) {
            rechecking.insert(key)
            let token = EngineTask.newToken()
            EngineTask.output(of: "/usr/bin/python3",
                              [pack.appendingPathComponent("scripts/moblee-setup.py").path, "--check", "--only", key, "--progress"],
                              home: home, timeout: 300, token: token) { [weak self] _, data in
                // (stage 4b, cold review M1) A look at the wiki left behind
                // touches nothing of the one open now: not its looks, not its cards.
                guard let self, self.wikiGeneration == asked else { return }
                self.rechecking.remove(key)
                for line in String(data: data, encoding: .utf8)?.split(separator: "\n") ?? [] {
                    if let obj = EngineTask.event(from: String(line), token: token) { self.recheckSaid(key, obj) }
                }
            }
        }
    }

    /// One line of that check: a handed-over item it says works is Added.
    func recheckSaid(_ key: String, _ e: EngineTask.Event) {
        guard e["step"] as? String == key, e["state"] as? String == "ok" else { return }
        for t in (tiles + chosen) where t.kind == .item && t.key == key && t.how == .handoff && t.state == .handedOver {
            finishHandedOver(t.id)
        }
    }

    /// (stage 4) The height the open add panel needs for all of it, its words
    /// and its buttons, as it last measured itself; the window grows to hold
    /// it (`RootContent.withPanel`).
    @Published var panelNeeds: CGFloat = 0

    /// (stage 4c, cold review N2) The Added panel's Quit and reopen Claude,
    /// a secondary button with what quitting does said beside it. It is never
    /// on Return, which presses Done: a Return meant to dismiss the panel must
    /// not cut off a reply Claude is writing. Pressed, it quits and reopens
    /// Claude and the panel closes, its work done.
    func quitAndReopenClaude() {
        reopenClaude()
        closePanel()
    }

    /// Quit and reopen Claude, beside the Added panel's line that says Claude
    /// must be opened again to see what was added, once the owner has been
    /// told what quitting does and pressed it (`quitAndReopenClaude`). Claude is
    /// asked to quit as its own Quit would, with the system's ordinary quit
    /// request (it may ask the owner first, and may refuse), never forced; it
    /// is opened again once it has gone. A practice run does nothing.
    func reopenClaude() {
        reopenAsked += 1
        guard realRun else { return }
        let id = "com.anthropic.claudefordesktop"
        let ws = NSWorkspace.shared
        guard let app = ws.urlForApplication(withBundleIdentifier: id) else { return }
        let running = NSRunningApplication.runningApplications(withBundleIdentifier: id)
        running.forEach { $0.terminate() }
        func openWhenGone(_ tries: Int) {
            if NSRunningApplication.runningApplications(withBundleIdentifier: id).isEmpty || tries == 0 {
                if tries > 0 || running.isEmpty { ws.openApplication(at: app, configuration: NSWorkspace.OpenConfiguration()) }
                return
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { MainActor.assumeIsolated { openWhenGone(tries - 1) } }
        }
        openWhenGone(running.isEmpty ? 1 : 40)
    }

    func closePanel() {
        explaining = nil
        addStage = .before
    }

    /// How many things are being added this moment, for "Adding 1 thing".
    var runningCount: Int { runningIDs.count }

    /// (0.18.1) The ids being added this moment, from both lists.
    var runningIDs: Set<String> {
        Set(tiles.filter { $0.state == .running }.map(\.id) + chosen.filter { $0.state == .running }.map(\.id))
    }

    /// (0.18.1) Everything started since nothing was being added, in order.
    /// Only `setState` writes it in the app; the screen pictures set it to draw
    /// the count.
    @Published var addingRound: [String] = []

    /// (0.18.1) The strip across the top of Add more, or nil when nothing is
    /// being added.
    var addingStrip: AddMore.AddingStrip? {
        let ids = runningIDs
        let all = tiles + chosen
        let inRound = addingRound.filter { ids.contains($0) }
        let order = inRound.isEmpty ? ids.sorted() : inRound
        let titles = order.compactMap { id in all.first { $0.id == id }?.title }
        let progress = ids.count == 1 ? (all.first { ids.contains($0.id) && !$0.progress.isEmpty }?.progress ?? "") : ""
        var seenWaiting = Set<String>()
        let waiting = all.filter { $0.state == .handedOver && seenWaiting.insert($0.id).inserted }.map(\.title)
        let n = AddMore.roundCount(round: addingRound, running: ids)
        return AddMore.addingStrip(running: titles, progress: progress, done: n.done, total: n.total, waiting: waiting)
    }

    /// (stage 2, adding; review 2's first fault) An item handed to the black
    /// window used to stay "Open again" for good when the window's add failed,
    /// because the app only ever watched for success. The checklist's own
    /// process is looked for every few seconds (`checklistAdding`): an item
    /// seen being added there, and then no longer, that the record does not
    /// call added, did not finish, and says so.
    static let terminalDidNotFinish = "That did not finish. The black window says why; nothing is broken."
    /// (stage 4b, screens H6) The same for an item put on the Mac with no
    /// black window, which has no window to point at.
    static let handoffDidNotFinish = "Moblee could not put it on your Mac. Nothing is broken. Try again, or send the details to your helper."
    private var terminalSeen: Set<String> = []

    /// Every item handed to the black window, settled against the checklist's
    /// record and whether its process is running; the Added panel for the
    /// first seen to be in place. True when one was. Not private, so that the
    /// logic check can hand it a record and a reading without a Terminal.
    @discardableResult
    func settleHandedOver(status: [String: Bool], terminal: Bool, unseen: Set<String> = []) -> Bool {
        var seen: [Tile] = []
        for i in chosen.indices where settleTerminal(&chosen[i], status: status, terminal: terminal, unseen: unseen) { seen.append(chosen[i]) }
        for i in tiles.indices where settleTerminal(&tiles[i], status: status, terminal: terminal, unseen: unseen) { seen.append(tiles[i]) }
        if let first = seen.first { showAdded(first) }
        return !seen.isEmpty
    }

    /// (0.18.1, review part 2 no. 4) The window's work ended and the record's
    /// last check could not see the answer (Claude not replying in time to
    /// the Mac apps check, say): that is not "did not finish".
    static let terminalCouldNotCheck = "Moblee could not check whether it was added. Press \(AddMore.lookAgain) to see."
    // (0.18.1 words review) Check again is this row's own button.

    /// Settles one handed-over Terminal item; true when it has just been seen
    /// to be added.
    private func settleTerminal(_ t: inout Tile, status: [String: Bool], terminal: Bool, unseen: Set<String>) -> Bool {
        guard t.kind == .item, t.how == .terminal, t.state == .handedOver else { return false }
        if status[t.key] == true {
            t.state = .done
            if t.key == "hub", let line = Hub.stickerLine(vault: vault) {
                t.addedNote = "\(AddPanel.shortTitle(t)) is ready. \(line)"
            }
            terminalSeen.remove(t.id)
            return true
        }
        if terminal { terminalSeen.insert(t.id) }
        else if terminalSeen.remove(t.id) != nil {
            t.state = .failed
            t.note = unseen.contains(t.key) ? Self.terminalCouldNotCheck : Self.terminalDidNotFinish
        }
        return false
    }

    /// Something handed to the black window is in place: the Added panel, if
    /// no other panel is open (drawing A-08).
    private func showAdded(_ t: Tile) {
        guard explaining == nil else { return }
        explaining = t
        addStage = .added
    }

    private func readRequests() {
        guard let vault else { return }
        let list = (Self.json(vault.appendingPathComponent(".moblee/requests.json"))?["requests"] as? [[String: Any]]) ?? []

        var made: [Tile] = []
        var seen: Set<String> = []
        for r in list.prefix(40) {
            guard (r["status"] as? String ?? "waiting") == "waiting",
                  let kind = Kind(rawValue: r["kind"] as? String ?? ""),
                  let key = r["key"] as? String, !key.isEmpty else { continue }
            let why = Self.plain(r["why"] as? String ?? "", limit: 120)
            var tile: Tile?
            switch kind {
            case .item:
                guard let made = itemTile(key, why: why) else { continue }   // only the pack's own items
                tile = made
            case .skill:
                guard Self.safeName(key) else { continue }
                tile = Tile(kind: .skill, key: key, title: "A skill Claude wrote: \(key)",
                            why: why, detail: "Looking at it…", how: .silent, paid: false)
            case .connection:
                let name = Self.plain(key, limit: 30)
                guard !name.isEmpty else { continue }
                tile = Tile(kind: .connection, key: name, title: "Connect \(name)",
                            why: why, detail: "A few clicks inside Claude", how: .clicks, paid: false)
            case .job:
                // (0.12.0) A built thing's scheduled job, switched on from here: the
                // key is the thing's folder name under apps/, and the title comes
                // from its own app.json, never from the request.
                guard Self.safeName(key), let title = Self.jobTitle(for: key, vault: vault) else { continue }
                tile = Tile(kind: .job, key: key, title: "Switch on \(title)",
                            why: why, detail: "Runs on its own while this Mac is awake; a missed hour runs at the next wake",
                            how: .silent, paid: false)
                tile?.notice = Self.jobNotice
            }
            guard var t = tile, !seen.contains(t.id) else { continue }
            t.asked = Self.plain(r["asked"] as? String ?? "", limit: 20)
            seen.insert(t.id)
            // keep what is already known about this asking; the same thing asked again on a
            // later date is a new asking and starts as waiting, even while the app is open
            if let old = tiles.first(where: { $0.id == t.id && $0.asked == t.asked }) {
                t.state = old.state; t.note = old.note; t.restart = old.restart
                // (stage 3) and what its run said while adding and handing over
                t.progress = old.progress; t.carry = old.carry; t.openWord = old.openWord; t.urls = old.urls
                t.appPath = old.appPath; t.turnLead = old.turnLead; t.turnThen = old.turnThen
                t.turnNote = old.turnNote; t.addedNote = old.addedNote
                if t.kind == .skill { t.detail = old.detail; t.files = old.files; t.body = old.body }
            }
            if t.kind == .job { Self.markAgain(&t, vault: vault, home: home) }
            made.append(t)
        }
        // (0.17.0 review) A switched-on job of this wiki's whose files changed
        // since it was switched on (its launcher refuses every run), or one
        // switched on before 0.17.0 with no check, gets a tile even with no
        // request behind it: otherwise it stops without a word, and the app is
        // the owner's only way to switch it on again.
        for key in Self.switchedOnJobs(home: home) where !seen.contains("job:" + key) {
            var t = Tile(kind: .job, key: key, title: Self.jobName(for: key, vault: vault),
                         why: "", detail: "", how: .silent, paid: false)
            t.fromPin = true
            Self.markAgain(&t, vault: vault, home: home)
            let old = tiles.first(where: { $0.id == t.id && $0.fromPin })
            if t.again {
                if let old, old.state == .running || old.state == .failed { t.state = old.state; t.note = old.note }
                made.append(t)
            } else if let old, old.state == .running || old.state == .done || old.state == .failed {
                // just switched on again from its tile: kept until the app is next opened
                made.append(old)
            }
        }
        if made != tiles { tiles = made }
        for t in made where t.kind == .skill && t.files.isEmpty && t.state != .blocked { describe(t) }
        refreshStates()
    }

    /// Ask the pack's own script what a drafted skill says it does, what is in
    /// it, and whether there is any reason not to add it.
    private func describe(_ tile: Tile, then: (@MainActor () -> Void)? = nil) {
        guard let pack, let vault, !describing.contains(tile.id) else { return }
        describing.insert(tile.id)
        let asked = wikiGeneration
        EngineTask.output(of: "/usr/bin/python3",
                          [pack.appendingPathComponent("scripts/add-made-skill.py").path, tile.key,
                           "--vault", vault.path, "--describe", "--json"],
                          home: home) { [weak self] _, data in
            guard let self, self.wikiGeneration == asked else { return }
            self.describing.remove(tile.id)
            guard let i = self.tiles.firstIndex(where: { $0.id == tile.id }) else { return }
            guard let info = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
                self.tiles[i].state = .blocked
                self.tiles[i].note = "Moblee could not look inside it."
                return
            }
            let problems = info["problems"] as? [String] ?? []
            self.tiles[i].detail = Self.plain(info["description"] as? String ?? "", limit: 400)
            self.tiles[i].files = (info["files"] as? [[String: Any]] ?? []).compactMap { $0["path"] as? String }
            self.tiles[i].body = info["body"] as? String ?? ""
            if let first = problems.first {
                self.tiles[i].state = .blocked
                self.tiles[i].note = first
            }
            then?()
        }
    }

    // MARK: things only the owner can say are done

    private var doneFile: URL { home.appendingPathComponent(".config/moblee/app-state.json") }

    private func ownerSaidDone() -> Set<String> {
        Set((Self.json(doneFile)?["done"] as? [String]) ?? [])
    }

    /// A connection is made by clicks inside Claude, where Moblee cannot see.
    /// So the owner says when it is done, and the tile gets out of the way.
    func markDone(_ tile: Tile) {
        var all = ownerSaidDone(); all.insert(tile.doneKey)
        if let data = try? JSONSerialization.data(withJSONObject: ["done": Array(all).sorted()], options: [.prettyPrinted]) {
            try? FileManager.default.createDirectory(at: doneFile.deletingLastPathComponent(), withIntermediateDirectories: true)
            try? data.write(to: doneFile, options: .atomic)
        }
        setState(tile.id, .done)
    }

    /// The tile the big button acts on: the first one that can simply be added.
    var nextTile: Tile? { tiles.first { $0.state == .waiting || $0.state == .failed } }

    /// (stage 3) For the logic checks: one reading of the record, as the timer makes.
    func refreshForTest() { refreshStates() }

    /// An item added in a Terminal window finishes out of the app's sight, so
    /// the saved state is looked at every few seconds.
    private func refreshStates() {
        let terminal = Self.checklistAdding()
        if terminal != addingInTerminal { addingInTerminal = terminal }
        // Read value by value: one entry that is not a plain yes or no must not
        // make the whole record unreadable and every added tile forget it was added.
        let record = Self.json(home.appendingPathComponent(".config/moblee/setup-state.json"))
        let status = ((record?["status"] as? [String: Any]) ?? [:]).compactMapValues { $0 as? Bool }
        // (0.18.1) The items the record's last check could not see.
        let unseen = Set(((record?["unseen"] as? [Any]) ?? []).compactMap { $0 as? String })
        // (0.14.0) An item chosen on the Add more screen and finished in a
        // Terminal window is seen to be done the same way as a suggested one.
        var newlyDone = settleHandedOver(status: status, terminal: terminal, unseen: unseen)
        // (stage 3) Something put on the Mac and waiting for the owner elsewhere
        // is finished by what Moblee itself sees (its own check, or the test
        // reaching the phone), not by the record: alerts' record says "set up"
        // the moment its code is written, before the phone has it.
        func waitsForOwner(_ t: Tile) -> Bool { t.how == .handoff && t.state == .handedOver }
        for i in chosen.indices where chosen[i].state != .running && chosen[i].state != .done && !waitsForOwner(chosen[i]) {
            if status[chosen[i].key] == true { chosen[i].state = .done; newlyDone = true }
            else if chosen[i].how.ownerFinishes, ownerSaidDone().contains(chosen[i].doneKey) { chosen[i].state = .done; newlyDone = true }
        }
        if newlyDone && addMoreOpen { loadParts() }
        for i in tiles.indices where tiles[i].state != .running {
            switch tiles[i].kind {
            case .item:
                if status[tiles[i].key] == true, tiles[i].state != .done, !waitsForOwner(tiles[i]) { tiles[i].state = .done }
                // Clicks inside Claude happen where neither Moblee nor the pack's
                // check can see, so there the owner's word is what finishes it.
                if tiles[i].how.ownerFinishes, tiles[i].state != .done,
                   ownerSaidDone().contains(tiles[i].doneKey) { tiles[i].state = .done }
            case .skill:
                let marker = home.appendingPathComponent(".claude/skills/\(tiles[i].key)/.made-for-you")
                let installed = home.appendingPathComponent(".claude/skills/\(tiles[i].key)/SKILL.md")
                let draft = (vault ?? home).appendingPathComponent("made-for-you/skills/\(tiles[i].key)/SKILL.md")
                if FileManager.default.fileExists(atPath: marker.path),
                   let a = try? Data(contentsOf: installed), let b = try? Data(contentsOf: draft), a == b,
                   tiles[i].state != .done {
                    tiles[i].state = .done
                }
            case .connection:
                if tiles[i].state != .done, ownerSaidDone().contains(tiles[i].doneKey) { tiles[i].state = .done }
            case .job:
                // (0.15.1) Switched on means the Mac's scheduler has the job loaded,
                // not only that its file is in place: job-switch.py --on copies the
                // file before asking the scheduler, and leaves it there when the
                // scheduler refuses, so a failed switch-on used to turn "done" at the
                // next look and its failure note vanished. A failure is the owner's
                // to see, so it is never overwritten here either.
                let placed = home.appendingPathComponent("Library/LaunchAgents/com.moblee.\(tiles[i].key).plist")
                // (0.17.0 review) A job that changed since it was switched on is
                // loaded and still refused at every run: never "done" for that.
                if tiles[i].state != .done, tiles[i].state != .failed, !tiles[i].again,
                   FileManager.default.fileExists(atPath: placed.path),
                   Self.jobLoaded("com.moblee.\(tiles[i].key)") { tiles[i].state = .done }
            }
        }
    }

    /// (0.15.1) Whether the Mac's scheduler has this job loaded for the owner:
    /// `launchctl print gui/<uid>/<label>` answers 0 only then. A practice run
    /// asks nothing of the real scheduler and is never loaded.
    static func jobLoaded(_ label: String) -> Bool {
        guard !Practice.on else { return false }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        p.arguments = ["print", "gui/\(getuid())/\(label)"]
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return false }
        p.waitUntilExit()
        return p.terminationStatus == 0
    }

    /// (0.12.0) The title of a built thing, from apps/<name>/app.json; nil when
    /// there is no such thing, or no scheduler file to switch on.
    static func jobTitle(for key: String, vault: URL) -> String? {
        guard safeName(key) else { return nil }
        let app = vault.appendingPathComponent("apps/\(key)", isDirectory: true)
        guard FileManager.default.fileExists(atPath: app.appendingPathComponent("com.moblee.\(key).plist").path),
              let m = json(app.appendingPathComponent("app.json")) else { return nil }
        let title = plain(m["title"] as? String ?? "", limit: 60)
        return title.isEmpty ? nil : title
    }

    /// (0.17.0 review) Where a switched-on job stands against the pin made
    /// when it was switched on, read the way the launcher reads it before
    /// every run (scripts/runtime/moblee-run.py --job).
    enum JobPin: Equatable {
        case notOn       // not switched on, or another wiki's job
        case same        // pinned, and its files are as they were
        case changed     // pinned, and a file has changed, been added or gone (or the pin is unreadable)
        case unchecked   // switched on before 0.17.0: runs its job with no check
    }

    static let jobChangedLine = "Moblee paused it to be safe, because its program changed. Switch it on again to let it run."   // (0.18.0 review) "Your job changed" read as the owner's fault
    static let jobUncheckedLine = "Switch it on again so Moblee checks its files before each run."

    static func jobPin(_ key: String, vault: URL, home: URL) -> JobPin {
        guard safeName(key) else { return .notOn }
        let fm = FileManager.default
        let installed = home.appendingPathComponent("Library/LaunchAgents/com.moblee.\(key).plist")
        if let a = try? fm.attributesOfItem(atPath: installed.path),
           (a[.type] as? FileAttributeType) == .typeSymbolicLink { return .notOn }
        guard let data = try? Data(contentsOf: installed),
              let spec = (try? PropertyListSerialization.propertyList(from: data, format: nil)) as? [String: Any],
              let args = spec["ProgramArguments"] as? [String], args.count >= 2 else { return .notOn }
        let app = vault.appendingPathComponent("apps/\(key)", isDirectory: true)
        let appReal = app.resolvingSymlinksInPath().standardizedFileURL.path
        func real(_ p: String) -> String { URL(fileURLWithPath: p).resolvingSymlinksInPath().standardizedFileURL.path }
        if args.count >= 4, args[1].hasSuffix("/moblee-run.py"), args[2] == "--job" {
            guard let pinData = try? Data(contentsOf: URL(fileURLWithPath: args[3])),
                  let pin = (try? JSONSerialization.jsonObject(with: pinData)) as? [String: Any],
                  let appPath = pin["app"] as? String, let files = pin["files"] as? [String: Any] else {
                // the record is gone or unreadable: the launcher refuses every run
                return fm.fileExists(atPath: app.path) ? .changed : .notOn
            }
            guard real(appPath) == appReal else { return .notOn }   // another wiki's job
            let pinned = URL(fileURLWithPath: appPath, isDirectory: true)
            for (name, want) in files {
                guard !name.isEmpty, !name.contains("/"), name != "..", name != "." else { return .changed }
                let p = pinned.appendingPathComponent(name)
                let attrs = try? fm.attributesOfItem(atPath: p.path)
                if want is NSNull {
                    if attrs != nil { return .changed }
                    continue
                }
                guard let w = want as? String, let attrs,
                      (attrs[.type] as? FileAttributeType) != .typeSymbolicLink,
                      let bytes = try? Data(contentsOf: p) else { return .changed }
                if SHA256.hash(data: bytes).map({ String(format: "%02x", $0) }).joined() != w { return .changed }
            }
            return .same
        }
        // Before 0.17.0 the copy in place ran the thing's own job.py, or Moblee's
        // thinking job with --app <the thing>.
        let ours = real(args[1]).hasPrefix(appReal + "/") || args.dropFirst(2).contains { real($0) == appReal }
        return ours ? .unchecked : .notOn
    }

    /// The first sentence of the job's last refusal, when its last run was
    /// refused: short enough for the tile. Empty otherwise.
    static func jobRefusal(_ key: String, vault: URL) -> String {
        guard safeName(key),
              let last = json(vault.appendingPathComponent("apps/\(key)/state/last-run.json")),
              (last["ok"] as? Bool) == false, (last["refused"] as? Bool) == true,
              let message = last["message"] as? String else { return "" }
        let first = message.components(separatedBy: ". ").first ?? message
        // (stage 4b, screens H5) The program's file name, said in words.
        let line = plain(first, limit: 110).replacingOccurrences(of: "job.py", with: "its program")
        return line.isEmpty ? "" : (line.hasSuffix(".") ? line : line + ".")
    }

    /// The thing's own title from app.json, or its folder name.
    static func jobName(for key: String, vault: URL) -> String {
        let m = json(vault.appendingPathComponent("apps/\(key)/app.json"))
        let title = plain(m?["title"] as? String ?? "", limit: 60)
        return title.isEmpty ? key : title
    }

    /// The names of the jobs in LaunchAgents (com.moblee.<name>.plist), in order.
    static func switchedOnJobs(home: URL) -> [String] {
        let agents = home.appendingPathComponent("Library/LaunchAgents", isDirectory: true)
        let names = (try? FileManager.default.contentsOfDirectory(atPath: agents.path)) ?? []
        return names.filter { $0.hasPrefix("com.moblee.") && $0.hasSuffix(".plist") }
            .map { String($0.dropFirst("com.moblee.".count).dropLast(".plist".count)) }
            .filter { safeName($0) }
            .sorted()
    }

    /// Set a job tile to "Switch on again" when its files differ from its pin
    /// or it runs with no check; a tile shown as switched on goes back to
    /// waiting, since the job is refused at every run until then.
    static func markAgain(_ t: inout Tile, vault: URL, home: URL) {
        let state = jobPin(t.key, vault: vault, home: home)
        guard state == .changed || state == .unchecked else { t.again = false; return }
        t.again = true
        t.title = jobName(for: t.key, vault: vault)
        if state == .changed {
            t.why = jobChangedLine
            let refused = jobRefusal(t.key, vault: vault)
            t.detail = refused.isEmpty ? "It does not run until then" : refused
        } else {
            t.why = jobUncheckedLine
            t.detail = "It runs now with no check on its files"
        }
        if t.state == .done { t.state = .waiting; t.note = "" }
    }

    private func markRestart(_ id: String) {
        updateTile(id) { $0.restart = true }
    }

    private func setState(_ id: String, _ s: TileState, note: String = "") {
        // (0.18.1) The round behind "2 of 4 done": it starts again when
        // something starts while nothing else is being added.
        // Only a fresh start counts: an add waiting its turn marks itself
        // running again every second, and must not start a new round.
        if s == .running && !runningIDs.contains(id) {
            if runningIDs.isEmpty { addingRound = [] }
            if !addingRound.contains(id) { addingRound.append(id) }
        }
        if let i = tiles.firstIndex(where: { $0.id == id }) {
            withAnimation(.spring(response: 0.4, dampingFraction: 0.75)) {
                tiles[i].state = s
                tiles[i].note = note
            }
        }
        // (0.14.0) The same item chosen on the Add more screen moves with it.
        if let i = chosen.firstIndex(where: { $0.id == id }) {
            chosen[i].state = s
            chosen[i].note = note
            if s == .done { loadParts() }
        }
    }

    // MARK: pressing a tile's button

    func press(_ tile: Tile, confirmed: Bool = false) {
        // (0.15.1) Never beside Look again: both write the checklist's record.
        // The home screen's tiles reached here without asking, until 0.15.1.
        guard !lookingAgain else { return }
        switch (tile.kind, tile.how) {
        case (.item, .silent):
            // (stage 3) One press for what is small and free; Before first for
            // the rest, which adds itself too once the owner presses Add there.
            if confirmed || tile.small { addSilently(tile) }
            else { explaining = tile; addStage = .before }
        case (.item, .handoff):
            if tile.state == .handedOver { explaining = tile; addStage = .yourTurn }
            else if confirmed { addSilently(tile) }
            else { explaining = tile; addStage = .before }
        case (.job, _): switchOnJob(tile)
        case (.skill, _):
            // Look at the draft again at this moment, so that what the owner is
            // shown is what would be added, even if the draft changed since.
            describe(tile) { [weak self] in
                guard let self, let fresh = self.tiles.first(where: { $0.id == tile.id }),
                      fresh.state != .blocked else { return }
                self.explaining = fresh
                self.addStage = .before
            }
        default:
            // A Terminal window or clicks: the Before panel first. (0.18.0) One
            // handed over already goes straight back to Your turn ("Open again").
            explaining = tile
            addStage = tile.state == .handedOver ? .yourTurn : .before
        }
    }

    /// (stage 4b, cold review H2) Return on the home screen, on its top card:
    /// the card's Before panel, always, and never the add itself. A click on
    /// Add keeps its one press for a small item; Return, which an owner
    /// coming back presses out of habit, only ever opens the panel, where Add
    /// is pressed. A job is never switched on by Return either.
    func openBefore(_ tile: Tile) {
        guard !lookingAgain, tile.state == .waiting else { return }
        if tile.kind == .skill { press(tile); return }     // a skill always shows it first
        explaining = tile
        addStage = .before
    }

    private func addSilently(_ tile: Tile) {
        guard let pack, !lookingAgain else { return }
        // (security read L1) Never beside the app's own look at something
        // handed over: both write the checklist's record. That look takes a
        // few seconds, so the add waits for it rather than racing it.
        // (stage 4b, cold review M2) For as long as the look runs, with no
        // count of tries: the look's own five-minute limit is the bound. Until
        // now the add started beside it after sixty seconds.
        let asked = wikiGeneration
        if !rechecking.isEmpty {
            setState(tile.id, .running)
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in
                MainActor.assumeIsolated {
                    guard let self, self.wikiGeneration == asked else { return }
                    self.addSilently(tile)
                }
            }
            return
        }
        setState(tile.id, .running)
        let t = EngineTask()
        tasks[tile.id] = t
        var worked = false
        var waiting = false
        var why = ""
        var restart = false
        t.run("/usr/bin/python3",
              [pack.appendingPathComponent("scripts/moblee-setup.py").path,
               "--only", tile.key, "--yes", "--progress"],
              home: home, token: EngineTask.newToken(),
              onEvent: { [weak self] e in
                  // (0.18.0) The last line says whether Claude must be opened
                  // again to see it, which only the black window said before.
                  // (stage 3) The pack says it on a line of its own as well.
                  if e["step"] as? String == "done", e["restart"] as? Bool == true { restart = true }
                  if e["step"] as? String == "restart", e["state"] as? String == "needed" { restart = true }
                  guard e["step"] as? String == tile.key else { return }
                  switch e["state"] as? String {
                  case "ok": worked = true
                  case "fail": why = Self.plain(e["detail"] as? String ?? "", limit: 160)
                  case "unseen": why = "Moblee cannot see whether this worked. Ask Claude to try it."
                  // (stage 3) What it is doing, in the pack's words, on the card and row.
                  case "step": self?.setProgress(tile.id, e["words"] as? String ?? "")
                  // (stage 3) Its part done, the owner's turn elsewhere: waiting,
                  // which is never a failure. GitHub's code comes while its
                  // sign-in still runs, and the run's end then says how it went.
                  // (Security read M1) Only a hand-over this item may make counts.
                  case "waiting":
                      if self?.handOff(tile.id, e) == true { waiting = true }
                  case "code": self?.handOff(tile.id, e)
                  default: break
                  }
              },
              onEnd: { [weak self] code in
                  // (stage 4b, cold review M1) Every run's result carries the
                  // wiki it ran for, and is dropped if the open wiki has changed.
                  guard let self, self.wikiGeneration == asked else { return }
                  self.addEnded(tile.id, code: code, worked: worked, waiting: waiting, restart: restart, why: why)
              })
    }

    /// (stage 4b, cold review M3) The runs that are only waiting for the
    /// owner somewhere else, GitHub's sign-in above all, which waits up to
    /// sixteen minutes for a code on GitHub's page: their cards are handed
    /// over and their run is still going. Each can be stopped, and a quit
    /// asks to stop them rather than being refused.
    var waitingRuns: [Tile] {
        (tiles + chosen).filter { $0.state == .handedOver && tasks[$0.id] != nil }
    }

    /// Whether everything that would refuse a quit is a waiting run.
    var onlyWaitingRunsBusy: Bool {
        guard !waitingRuns.isEmpty, !lookingAgain, !addingInTerminal, rechecking.isEmpty else { return false }
        let waitingIds = Set(waitingRuns.map(\.id))
        let running = (tiles + chosen).contains { $0.state == .running }
        return !running && tasks.keys.allSatisfy { waitingIds.contains($0) }
    }

    /// Runs the owner stopped, whose ending is not a failure.
    private var stoppedByOwner: Set<String> = []

    /// Stop on Your turn: the run is ended with what it started (the pack's
    /// script and GitHub's tool under it); the card goes back to waiting,
    /// with nothing said against it. Nothing on the Mac is undone or removed.
    func stopWaitingRun(_ id: String) {
        guard let t = tasks[id] else { return }
        stoppedByOwner.insert(id)
        if explaining?.id == id { closePanel() }
        t.stop()
    }

    func stopEveryWaitingRun() { for t in waitingRuns { stopWaitingRun(t.id) } }

    /// What the quit question names: "the GitHub sign-in", or the thing.
    var waitingRunsSaid: String {
        let names = waitingRuns.map { $0.key == "github" ? "the GitHub sign-in" : "adding \(AddPanel.shortTitle($0))" }
        return names.count <= 1 ? (names.first ?? "") : names.dropLast().joined(separator: ", ") + " and " + names.last!
    }

    /// How a run with no window ended. Not private, so the logic check can
    /// end one without a run.
    func addEnded(_ id: String, code: Int32, worked: Bool, waiting: Bool, restart: Bool, why: String) {
        tasks[id] = nil
        if stoppedByOwner.remove(id) != nil && !worked {
            // Stopped on purpose: back to where it was before Add, not failed.
            if explaining?.id == id { closePanel() }
            setState(id, .waiting)
            updateTile(id) { $0.progress = ""; $0.carry = ""; $0.turnNote = "" }
            return
        }
        if (worked || waiting) && restart { markRestart(id) }
        let handedOver = (tiles + chosen).contains { $0.id == id && $0.state == .handedOver }
        if code == 0 && worked {
            // Seen to work. Where Your turn was showing (GitHub's code), it
            // turns to Added in place.
            if handedOver || explaining?.id == id { finishHandedOver(id) } else { setState(id, .done) }
            updateTile(id) { $0.progress = "" }
        } else if code == 0 && waiting {
            updateTile(id) { $0.progress = "" }       // waits for the owner; handOff drew Your turn
        } else {
            if explaining?.id == id && addStage == .yourTurn { closePanel() }
            let noWindow = (tiles + chosen).contains { $0.id == id && $0.how == .handoff }
            setState(id, .failed, note: why.isEmpty && noWindow ? Self.handoffDidNotFinish : why)
            updateTile(id) { $0.progress = "" }
        }
    }

    /// (0.12.0) Switch a built thing's scheduled job on: the pack's own script
    /// copies the scheduler file into place and asks the Mac's scheduler to
    /// take it. The owner's press is the act; the assistant never runs this.
    private func switchOnJob(_ tile: Tile) {
        guard let pack, let vault, Self.safeName(tile.key) else { return }
        setState(tile.id, .running)
        let asked = wikiGeneration
        EngineTask.output(of: "/usr/bin/python3",
                          [pack.appendingPathComponent("scripts/job-switch.py").path,
                           "--vault", vault.path, "--name", tile.key, "--on", "--json"],
                          home: home) { [weak self] code, data in
            guard let self, self.wikiGeneration == asked else { return }
            var why = "It could not be switched on. Tell Claude."
            if let parsed = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               let w = parsed["why"] as? String, !w.isEmpty {
                why = Self.plain(w, limit: 160)
            }
            if code == 0 { self.setState(tile.id, .done) } else { self.setState(tile.id, .failed, note: why) }
        }
    }

    /// After the owner has seen what the skill says it does and pressed Add.
    func addSkill(_ tile: Tile) {
        guard let pack, let vault else { return }
        setState(tile.id, .running)
        let asked = wikiGeneration
        EngineTask.output(of: "/usr/bin/python3",
                          [pack.appendingPathComponent("scripts/add-made-skill.py").path, tile.key,
                           "--vault", vault.path, "--yes"],
                          home: home) { [weak self] code, _ in
            guard self?.wikiGeneration == asked else { return }
            if code == 0 { self?.setState(tile.id, .done) }
            else { self?.setState(tile.id, .failed, note: "It could not be added. Tell Claude.") }
        }
    }

    /// For an item that needs the owner at a Terminal window: write a small
    /// command file that runs the pack's own checklist for that one item, and
    /// open it. Only the item's key, which has matched the pack's own list,
    /// reaches the file.
    ///
    /// `--yes`: the owner has pressed Add and then Open it, so the checklist's
    /// "Start now?" would be a third asking of the same question, and one the
    /// companion never warned them about (install test, 20 September 2026).
    ///
    /// The last lines end this window's own shell before it can speak. Left to
    /// exit by itself, Apple's Terminal set-up prints "truncating history
    /// files" and "Deleting expired sessions", which read badly beside a
    /// promise that nothing is deleted. That shell is ended only when Terminal
    /// opened it for this file: the file notes, as its first act, whether the
    /// shell that started it is under ten seconds old. A shell someone was
    /// already working in (the file run by hand) is older, and is left alone.
    func openTerminal(for tile: Tile) {
        guard let pack, tile.kind == .item, catalogue[tile.key] != nil else { return }
        let dir = home.appendingPathComponent("Library/Application Support/Moblee/run", isDirectory: true)
        let file = dir.appendingPathComponent("add-\(tile.key).command")
        let script = """
        #!/bin/bash
        opened_for_this=no
        case "$(ps -o etime= -p "$PPID" 2>/dev/null | tr -d ' ')" in 00:0[0-9]) opened_for_this=yes ;; esac
        clear
        echo "Moblee: adding one item for your wiki."
        echo "If it asks for your Mac password, type it and press Return."
        echo "Nothing shows while you type. That is normal."
        echo ""
        cd '\(pack.path.replacingOccurrences(of: "'", with: "'\\''"))' || exit 1
        if python3 scripts/moblee-setup.py --only \(tile.key) --yes; then
          echo ""
          echo "Finished. Close this window and go back to Moblee."
        else
          echo ""
          echo "That did not finish. Nothing is broken. Close this window and tell Claude."
        fi
        echo ""
        if [ "$opened_for_this" = yes ] && [ "${TERM_PROGRAM:-}" = "Apple_Terminal" ]; then
          case "$(ps -o comm= -p "$PPID" 2>/dev/null)" in
            -zsh|zsh|*/zsh|-bash|bash|*/bash) kill -9 "$PPID" ;;
          esac
        fi
        """
        do {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            try script.write(to: file, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: file.path)
            if home == FileManager.default.homeDirectoryForCurrentUser {
                NSWorkspace.shared.open(file)       // a practice run never opens Terminal
            }
            setState(tile.id, .handedOver)
        } catch {
            setState(tile.id, .failed, note: "Moblee could not open the window.")
        }
    }

    func openClicks(for tile: Tile) {
        if tile.how == .say {
            // (0.17.0) Said in Claude's Code tab: the Claude app opens, not the
            // connectors page. A practice run opens nothing.
            if home == FileManager.default.homeDirectoryForCurrentUser,
               let app = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.anthropic.claudefordesktop") {
                NSWorkspace.shared.openApplication(at: app, configuration: NSWorkspace.OpenConfiguration())
            }
        } else if home == FileManager.default.homeDirectoryForCurrentUser,
           let url = URL(string: "https://claude.ai/settings/connectors") {
            NSWorkspace.shared.open(url)
        }
        setState(tile.id, .handedOver)
    }

    /// What the screen found wrong, in the diary's own plain words. The same
    /// three cases the repair sentence is chosen from — and a fourth, for when
    /// nothing is wrong at all.
    ///
    /// (v0.9.4) That fourth case used to fall through to the third, and the
    /// diary is where it showed: a repair whose script exited non-zero, but
    /// whose check afterwards found nothing wrong, ended with the line "still
    /// wrong: one of Moblee's skills is not this Moblee's copy" about a Mac
    /// with nothing wrong with its skills. The diary is the one file an owner
    /// is told is safe to send when they need help, so it must not name a
    /// fault that was looked for and not found.
    var repairReason: String {
        if historyCard { return "the wiki's history is missing and a copy of it is kept outside the wiki" }
        if safetyOff { return "the delete guard is off" }
        if guardStale { return "the delete guard is an older copy than this Moblee's" }
        if needsRepair { return "one of Moblee's skills is not this Moblee's copy" }
        return "nothing"
    }

    /// How a repair's last line in the diary reads, in each of the three ways a
    /// repair can end. Worked out here, apart from the run itself, so that all
    /// three can be read back in a check without the two scripts being run.
    /// (v0.9.4)
    static func repairEnding(stepDidNotFinish: Bool, stillWrong: Bool, reason: String) -> String {
        if stillWrong { return "repair: ENDED WITHOUT PUTTING IT RIGHT; still wrong: \(reason)" }
        if stepDidNotFinish {
            return "repair: ENDED WITHOUT PUTTING IT RIGHT; a step did not finish, "
                + "but the check afterwards found nothing wrong"
        }
        return "repair: ended; nothing is still wrong"
    }

    func repair(then: @escaping @MainActor () -> Void) {
        // Never from this pack onto a wiki a newer Moblee made, whatever the
        // guard's state: the screen does not offer it, and this refuses it.
        guard !wikiIsNewerThanApp else { then(); return }
        // (v0.9.5) Nor while something dropped on Moblee is still being copied
        // into the wiki: a repair runs the pack's own scripts over it and
        // commits. The same refusal `Flow.beginUpdate` makes, for the same
        // reason, and the other half of the one `Dropped.arrived` already made.
        guard !AppDelegate.busyWithWork else { then(); return }
        guard let pack, let vault else { repairFailed = true; then(); return }
        // (v0.9.4) From here until the last of the two scripts has ended, the
        // app refuses to quit, exactly as it does through an install: see
        // `AppDelegate.repairing`. Set after the two guards above, which do no
        // work at all, and put back in every way this can end.
        AppDelegate.repairing = true
        // (v0.9.4) Repair is the third thing that changes an owner's Mac, and it
        // used to leave no trace: the check-up reads the diary and the app's
        // "Show what happened" shows it, and neither had a word about a repair.
        // The lines are written here rather than in the two scripts because the
        // installer and the updater run those same scripts and already keep the
        // diary themselves, and because only the app knows the wiki's folder
        // name, which is what has to be kept out of the file.
        let diaryHome = home, diaryVault = vault
        func note(_ s: String) { Diary.write(s, home: diaryHome, vault: diaryVault) }
        func noteOutput(_ d: Data) { Diary.writeOutput(String(data: d, encoding: .utf8) ?? "",
                                                       home: diaryHome, vault: diaryVault) }
        note("--- Moblee repair ---")
        note("repair: started; pack version \(packVersion.isEmpty ? "unknown" : packVersion), "
             + "wiki version \(wikiVersion.isEmpty ? "unknown" : wikiVersion), assistant \(assistant.rawValue)")
        note("repair: what looked wrong: \(repairReason)")
        // What the app has proved about the skills in place, written down where
        // the skills script looks for it, so that a repair the app offers is a
        // repair the script can make.
        let noted = recordEarlierMoblees()
        if !noted.isEmpty {
            note("repair: \(noted.count) skill(s) an earlier Moblee left, noted as Moblee's: \(noted.joined(separator: ", "))")
        }
        if !foreignSkills.isEmpty {
            note("repair: left alone, not Moblee's: \(foreignSkills.joined(separator: ", "))")
        }
        // The assistant is named to both scripts as the app read it. Left to
        // read the record themselves they do not all read it alike (one takes
        // the first line, another the whole file; one minds capitals, another
        // does not), and a repair for a different assistant than the screen
        // checked would either not mend what was found or stop on a word it
        // does not know, every time, with no way past.
        let who = assistant.rawValue
        // (0.18.3) The wiki's history first, when it is gone and a copy is kept
        // outside the wiki: brought back from the copy by the pack's own script,
        // which changes no page, refuses while the history reads properly, and
        // moves a damaged one aside rather than deleting it. Then the rest of
        // the repair as before, which also points git at Moblee's hooks again.
        let restorer = pack.appendingPathComponent("scripts/history-copy.py")
        if historyCard && FileManager.default.fileExists(atPath: restorer.path) {
            EngineTask.output(of: "/usr/bin/python3",
                              [restorer.path, "--restore", "--vault", vault.path],
                              home: home) { [weak self] code0, data0 in
                guard let self else { AppDelegate.repairing = false; return }
                note("repair: the wiki's history: " + (code0 == 0 ? "brought back from the copy outside the wiki"
                                                       : "NOT brought back (exit \(code0))"))
                noteOutput(data0)
                // The restore checks the history it brought back before it
                // says so: its exit is the answer, and the check at the end
                // of the repair is judged by it.
                self.historyPutBack(succeeded: code0 == 0)
                self.repairSafetyAndSkills(pack: pack, vault: vault, who: who, earlier: code0,
                                           note: note, noteOutput: noteOutput, then: then)
            }
            return
        }
        repairSafetyAndSkills(pack: pack, vault: vault, who: who, earlier: 0,
                              note: note, noteOutput: noteOutput, then: then)
    }

    /// The safety layer and Moblee's skills, the two steps every repair runs.
    /// `earlier` is the exit of a step run before them (the history's), so a
    /// step that did not finish there is not forgotten at the end.
    private func repairSafetyAndSkills(pack: URL, vault: URL, who: String, earlier: Int32,
                                       note: @escaping (String) -> Void, noteOutput: @escaping (Data) -> Void,
                                       then: @escaping @MainActor () -> Void) {
        // The safety layer first, then Moblee's own skills (whatever was sitting
        // under one of their names is moved to the backups folder, never deleted).
        EngineTask.output(of: "/usr/bin/python3",
                          [pack.appendingPathComponent("safety/install-safety.py").path, "--vault", vault.path,
                           "--assistant", who],
                          home: home) { [weak self] code, data in
            guard let self else { AppDelegate.repairing = false; return }
            // A repair that added the guard's entry to ChatGPT's hooks list says,
            // on a line of its own, that ChatGPT is waiting for the owner's trust.
            // A repair that only replaced the guard file prints no such line, and
            // the step is not set waiting: ChatGPT's trust follows the entry.
            let said = String(data: data, encoding: .utf8) ?? ""
            if Trust.saidNeeded(in: said) {
                Trust.setPending(true, home: self.home)
                self.trustSetAside = false
            }
            note("repair: the safety layer: " + (code == 0 ? "done" : "DID NOT FINISH (exit \(code))"))
            noteOutput(data)
            EngineTask.output(of: "/bin/bash",
                              [pack.appendingPathComponent("scripts/install-skills.sh").path, "--update",
                               "--assistant", who],
                              home: self.home) { [weak self] code2, data2 in
                guard let self else { AppDelegate.repairing = false; return }
                note("repair: Moblee's skills: " + (code2 == 0 ? "done" : "DID NOT FINISH (exit \(code2))"))
                noteOutput(data2)
                self.checkSafety()
                // (v0.9.4) A step that did not finish and a Mac that is still
                // wrong are two different endings, and the diary used to give
                // them one line. A script can exit non-zero and the check
                // afterwards still find nothing wrong — a step that was already
                // done, say — and the line then named a fault that had just
                // been looked for and not found.
                let stepDidNotFinish = earlier != 0 || code != 0 || code2 != 0
                self.repairFailed = stepDidNotFinish || self.needsRepair
                note(Self.repairEnding(stepDidNotFinish: stepDidNotFinish,
                                       stillWrong: self.needsRepair, reason: self.repairReason))
                // Nothing is being written on the owner's Mac from here, so a
                // quit is no longer refused.
                AppDelegate.repairing = false
                then()
            }
        }
    }
}
