import SwiftUI
import AppKit

/// (0.14.0) What the pack's parts report says: `moblee-setup.py --parts`. The
/// parts every Moblee wiki comes with, each in place or not, and what the
/// checklist's own record last saw of each extra.
struct Parts: Equatable {
    struct Part: Identifiable, Equatable {
        let key: String
        let title: String
        let what: String
        let say: String
        let open: String
        let state: String          // in, missing, differs, unseen
        var id: String { key }
        var inPlace: Bool { state == "in" }
    }

    var assistant: String
    var checked: String?
    var core: [Part]
    var extras: [String: String]   // on, off, unseen, unknown

    /// The report, or nil when it is not the shape expected. A part or an extra
    /// that is not plain words is left out rather than drawn wrong.
    static func parse(_ data: Data) -> Parts? {
        guard let o = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let core = o["core"] as? [[String: Any]], let extras = o["extras"] as? [String: Any] else { return nil }
        let parts = core.compactMap { p -> Part? in
            guard let key = p["key"] as? String, let title = p["title"] as? String,
                  // (0.16.0) "unreadable": a settings file that will not parse, so nobody can tell.
                  let state = p["state"] as? String, ["in", "missing", "differs", "unseen", "unreadable"].contains(state) else { return nil }
            return Part(key: key, title: title, what: p["what"] as? String ?? "", say: p["say"] as? String ?? "",
                        open: p["open"] as? String ?? "", state: state)
        }
        return Parts(assistant: o["assistant"] as? String ?? "claude",
                     checked: o["checked"] as? String,
                     core: parts,
                     extras: extras.compactMapValues { $0 as? String })
    }

    var missing: [Part] { core.filter { !$0.inPlace } }

    /// (0.16.0) The parts that need the owner: missing, or read from a file
    /// nobody can read. "differs" (an older or changed copy) and "unseen"
    /// (ChatGPT's hooks, which no file can show running) are not faults and
    /// stay quiet words on their rows, as in 0.15.2; the pack reports every
    /// ChatGPT hook as unseen, so counting them warned those owners for ever.
    var faults: [Part] { core.filter { Self.isFault($0.state) } }
    static func isFault(_ state: String) -> Bool { state == "missing" || state == "unreadable" }
}

/// (0.16.0) Which part of Add more is showing.
enum AddMoreSection: Hashable {
    case forYou
    case group(String)
    case inWiki

    /// (stage 4) Every page of Add more is a list of rows that each carry
    /// their own button, the one kind of page with no main button.
    var buttonPage: MainButtonRule.Page { .list }
}

/// (stage 2) The picture of what an item IS, on the home screen's cards, on
/// Add more's rows and on the add panels: a suitcase for trip planning, a play
/// button for videos, sparkles for making images. Until stage 2 it said how
/// the thing is added (a download arrow, a Terminal window, a pointer
/// clicking), which is the app's business and means nothing to an owner
/// choosing. The pack's list carries no picture of its own for an item, so the
/// app keeps this one map, by the item's key in that list; a key the map does
/// not know (one added to the pack later) gets a plain parcel rather than a
/// wrong picture. Skills, connections and jobs keep their own. (stage 4) The
/// one map: home's and adding's were two, and had drifted on three items.
enum ItemSymbol {
    static let byKey: [String: String] = [
        "mac-apps": "calendar",
        "google": "envelope",
        "github": "chevron.left.forwardslash.chevron.right",
        "hub": "person.3",
        "chrome": "globe",
        "videos": "play.rectangle",
        "documents": "doc.text",
        "film": "film",
        "audio": "waveform",
        "dictation": "mic",
        "pictures": "photo",
        "news-brief": "newspaper",
        "trips": "suitcase",
        "x-capture": "bookmark",
        "skill-maker": "lightbulb",
        "obsidian-extras": "puzzlepiece.extension",
        "generation": "sparkles",
        "voice": "speaker.wave.2",
        "alerts": "bell",
        "reach": "iphone",
        "thinking": "moon.stars",
        "weekly": "stethoscope",
        "tidy": "archivebox",
        "morning": "sun.max",
        "recall": "magnifyingglass",
        "lessons": "graduationcap",
        "sidebar": "sidebar.left",
        "vault-fn": "terminal",
    ]
    /// For an item the map does not know.
    static let unknown = "shippingbox"

    static func of(_ tile: HomeModel.Tile) -> String {
        guard tile.kind == .item else { return tile.symbol }
        return byKey[tile.key] ?? unknown
    }
}

/// (0.14.0) Opening the two things a wiki carries that are pages in the browser.
@MainActor
enum AddMore {
    static let wayIn = "Add more"
    static let sentence = "Everything your wiki can have."
    /// (0.18.0) The rename table: the same place has one name.
    static let updateWayIn = "Add more"
    /// (0.18.0) "Look again" clashed with "Read it first"; it matches Check my wiki now.
    static let lookAgain = "Check again"
    static let comesWith = "Comes with every Moblee wiki"

    // MARK: (0.18.0) what each thing is, as a picture

    /// The picture on an item's row and on its panel: the one map, `ItemSymbol`,
    /// that the home screen's cards use too.
    static func itemSymbol(_ key: String) -> String { ItemSymbol.byKey[key] ?? ItemSymbol.unknown }

    static func symbol(for tile: HomeModel.Tile) -> String {
        switch tile.kind {
        case .item: return itemSymbol(tile.key)
        case .skill: return "wand.and.stars"
        case .connection: return "link"
        case .job: return "clock.badge.checkmark"
        }
    }

    /// The parts every wiki comes with, as pictures.
    static let partSymbols: [String: String] = [
        "guard": "lock.shield", "save": "clock.arrow.circlepath", "companion": "person.crop.circle",
        "brain": "brain", "galaxy": "sparkles", "dashboard": "chart.bar", "wiki-to-pdf": "doc.richtext",
    ]
    static func partSymbol(_ key: String) -> String { partSymbols[key] ?? "checkmark.seal" }

    /// The checklist's groups in the sidebar: a picture each, and the shorter
    /// names drawing A-04 gives two of them. The pack's own name stays the
    /// group's identity; only the words on the left are shorter.
    static let groupShortNames: [String: String] = [
        "Looking after the wiki": "Looking after it",
        "Paid, or with a paid option": "Paid options",
    ]
    static func groupName(_ group: String) -> String { groupShortNames[group] ?? group }
    static func groupSymbol(_ group: String) -> String {
        switch group {
        case "Read and make things": return "doc.text"
        case "Connect your life": return "link"
        case "Looking after the wiki": return "heart"
        case "Paid, or with a paid option": return "creditcard"
        default: return "square.grid.2x2"
        }
    }

    /// The sidebar's headings (drawing A-04).
    static let thingsToAdd = "Things to add"
    static let alreadyThere = "Already there"

    /// "Adding 1 thing", at the top of the sidebar while anything is being added.
    /// (stage 4c, screens L10) And how many wait for the owner, so a count
    /// of one being added is not read as the one that is waiting.
    static func addingLine(_ n: Int, waiting: Int = 0) -> String? {
        guard n > 0 else { return nil }
        let adding = n == 1 ? "Adding 1 thing" : "Adding \(n) things"
        return waiting > 0 ? adding + ", \(waiting) waiting for you" : adding
    }

    /// (0.18.1, from an owner's report of 4 December 2026) The strip across
    /// the top of Add more while anything is being added. 0.18.0 said it in a
    /// small grey line at the top right and a small wheel on the row, and an
    /// owner adding something did not see that anything was happening. The
    /// strip says what is being added, in words, with a moving bar under it.
    /// The bar fills only when several things are being added, where "2 of 4
    /// done" is a real count; for one thing it moves without filling, because
    /// the checklist says when an item starts and ends, not how far it has got.
    struct AddingStrip: Equatable {
        let headline: String
        let detail: String
        /// "Trip planning is waiting for you", in the waiting colour, or empty.
        var waitingLine: String = ""
        /// Settled out of everything started in this round; `total` is 0 or 1
        /// when there is nothing to count.
        let done: Int
        let total: Int
        var counts: Bool { total > 1 }
        var countLine: String { "\(done) of \(total) done" }
    }

    /// (0.18.1 words review) "Several minutes", since rows say "About 10 min".
    static let addingReassurance = "This can take several minutes. You can keep using your Mac; Moblee carries on by itself."

    /// `running` is the titles of what is being added this moment, `progress`
    /// what the pack last said it is doing (used when only one is running),
    /// `waiting` the titles of what waits for the owner.
    static func addingStrip(running: [String], progress: String, done: Int, total: Int, waiting: [String] = []) -> AddingStrip? {
        guard !running.isEmpty else { return nil }
        // When it counts, the headline names the round's whole number, so it
        // never reads "Adding 2 things" beside "1 of 3 done".
        let n = total > 1 ? max(total, running.count) : running.count
        let headline = n == 1 ? "Adding \(running[0])…" : "Adding \(n) things…"
        let said = progress.trimmingCharacters(in: .whitespacesAndNewlines)
        let detail = running.count == 1 && !said.isEmpty ? said : addingReassurance
        let waitingLine = waiting.isEmpty ? "" : waiting.count == 1 ? "\(waiting[0]) is waiting for you."
                                                                     : "\(waiting.count) things are waiting for you."
        return AddingStrip(headline: headline, detail: detail, waitingLine: waitingLine,
                           done: max(0, min(done, total)), total: total)
    }

    /// (0.18.1 words review) What Read to me says of the strip, first.
    static func stripSaid(_ s: AddingStrip) -> String {
        [s.headline, s.detail, s.waitingLine, s.counts ? s.countLine + "." : ""].filter { !$0.isEmpty }.joined(separator: " ")
    }

    /// The round's count: how many of the things started since nothing was
    /// being added have settled (added, failed, or waiting for the owner).
    static func roundCount(round: [String], running: Set<String>) -> (done: Int, total: Int) {
        (round.filter { !running.contains($0) }.count, round.count)
    }

    /// What a row says under its title: how long and whether it costs money,
    /// in the pack's own figures.
    static func factsLine(_ f: HomeModel.Facts?) -> String {
        guard let f else { return "" }
        return "\(f.minutes) · " + (f.paid ? "can cost money" : "free")
    }

    /// (0.16.0) The names on the left of Add more, and what each page says
    /// under its title.
    static let forYouTitle = "For you"
    static let inWikiTitle = "In your wiki"
    static let forYouLead = "Picked by Claude from how you use your wiki. Everything else is in the list in the sidebar."
    static let forYouEmpty = "Claude has not suggested anything yet. Everything you can add is in the list in the sidebar."
    static let inWikiAllIn = "Everything every Moblee wiki comes with is in place."
    static let inWikiLead = "What every Moblee wiki comes with."
    /// (stage 4b, screens M17) Said plainly, with a spinner beside it.
    static let lookingNow = "Checking what is already added… This can take a minute; nothing you have set up is changed."

    /// The checklist's groups, in its own order, each with the items the app
    /// can add. (0.17.0) For an owner on ChatGPT alone, only what works with
    /// any assistant (dictation, which works across the whole Mac), so a group
    /// with none of it is not listed at all.
    static func groups(_ home: HomeModel, claude: Bool) -> [(String, [String])] {
        var order: [String] = []
        var keys: [String: [String]] = [:]
        for key in home.catalogueOrder where home.itemTile(key, why: "") != nil {
            if !claude && !home.worksWithAnyAssistant(key) { continue }
            let g = home.itemGroup(key)
            if keys[g] == nil { order.append(g) }
            keys[g, default: []].append(key)
        }
        return order.map { ($0, keys[$0] ?? []) }
    }

    /// (0.17.0) What the left says under the groups for an owner on ChatGPT
    /// alone when something there works for them too. The row is named by its
    /// title, the words the owner sees beside it.
    static let chatgptSomeNote = "Talk instead of typing (Handy) works with ChatGPT too. The rest is set up for Claude; Moblee does not set it up for ChatGPT yet."

    /// (0.17.0) Items new in this Moblee, offered under For you after Claude's
    /// own suggestions, so the end of an update (which leads here) offers them:
    /// only those the app can add, not set up already, not already suggested,
    /// and, for an owner on ChatGPT alone, only what works with any assistant.
    static func newOffers(_ home: HomeModel, claude: Bool) -> [String] {
        let suggested = Set(home.forYou.map(\.key))
        return home.catalogueOrder.filter { key in
            home.isNewItem(key) && home.itemTile(key, why: "") != nil && !suggested.contains(key)
                && (claude || home.worksWithAnyAssistant(key)) && home.extraState(key) != .on
        }
    }
    static let newLine = "New in this Moblee."
    static let forYouOnlyNew = "New in this Moblee. Everything else you can add is in the list in the sidebar."
    /// (0.17.0) The lead when Claude's picks and what is new are both listed.
    static let forYouLeadWithNew = "Picked by Claude from how you use your wiki, and what is new in this Moblee."
    /// (0.17.0) What a new row says under its title: what it does for the
    /// owner, where the app knows it, and otherwise only that it is new.
    static let newLines: [String: String] = [
        "dictation": "New: hold two keys, speak, and your words are typed for you.",
    ]
    static func newLine(for key: String) -> String { newLines[key] ?? newLine }
    /// For you's lead: Claude's picks alone, what is new alone, or both.
    static func leadForYou(picks: Bool, new: Bool) -> String {
        if !picks { return forYouOnlyNew }
        return new ? forYouLeadWithNew : forYouLead
    }

    /// What a part's state says on its row. (0.16.0: "In place", quietly, where
    /// it was "In your wiki" in green; the page is called In your wiki now.)
    static func partWord(_ part: Parts.Part, newerWiki: Bool = false) -> String {
        switch part.state {
        case "in": return "In place"
        // An older copy, or one the owner or their assistant changed. Not a
        // fault, and not something an update would change, so no button.
        case "differs": return "An older or changed copy"
        // Entered for ChatGPT, which runs it only once trusted.
        case "unseen": return "Moblee cannot see whether ChatGPT runs this"
        case "unreadable": return "Cannot tell"      // (stage 4b, screens M9) the banner says why
        default: return newerWiki ? "Missing. A newer Moblee puts it back" : "Missing"
        }
    }

    /// The words on a part's button, or nil for no button: Open for the two
    /// things the app opens, Put back for a part that is missing (the update
    /// puts it back), and nothing while an update could not run.
    static func partButton(_ part: Parts.Part, newerWiki: Bool, busy: Bool) -> String? {
        if part.state == "in" { return part.open.isEmpty ? nil : "Open" }
        if part.state == "missing" && !newerWiki && !busy { return "Put back" }
        return nil
    }

    /// (0.16.0) The one warning on the In your wiki page, naming what is not
    /// in place. Nil when everything is.
    static func banner(_ parts: Parts, newerWiki: Bool) -> String? {
        let off = parts.faults
        guard let first = off.first else { return nil }
        if off.count == 1 {
            switch first.state {
            case "unreadable": return "Moblee cannot read the settings file to tell whether \(first.title.lowercasedFirst) is in place."
            default: return "\(first.title) is missing." + (newerWiki ? " A newer Moblee puts it back." : "")
            }
        }
        return "\(off.count) parts are not as they should be: "
            + off.map(\.title.lowercasedFirst).joined(separator: ", ") + "."
    }

    /// (0.16.0) The banner's one button: Put back, when any part is missing and
    /// the update can put it back (the same rule as each part's own button);
    /// otherwise Check my wiki, when a part could not be read, since the
    /// check-up is what looks at the file and says what is wrong with it.
    static let checkWikiButton = "Check my wiki"
    static func bannerButton(_ parts: Parts, newerWiki: Bool, busy: Bool) -> String? {
        if parts.core.contains(where: { partButton($0, newerWiki: newerWiki, busy: busy) == "Put back" }) { return "Put back" }
        if parts.core.contains(where: { $0.state == "unreadable" }) { return checkWikiButton }
        return nil
    }

    /// (0.16.0) What "In your wiki" says on the left. (0.18.0) Only how many
    /// parts there are: "5 of 7" read as a score to complete (review 1). A part
    /// that needs the owner turns the row's picture into a warning instead.
    static func inWikiCount(_ parts: Parts?) -> String {
        guard let parts else { return "" }
        return "\(parts.core.count)"
    }

    /// What an extra's state says on its row. (0.18.0) The rename table:
    /// "Set up" was "Added" on the home screen; the handed-over words say
    /// where to finish and what to press there.
    static func extraWord(_ state: HomeModel.ExtraState) -> String {
        switch state {
        case .on: return "Added"
        case .off: return "Not added"
        case .unknown: return "Not looked at yet"
        case .unseen: return "Moblee cannot see whether this is added"
        case .adding: return "Adding"
        case .handedOver(let how):
            // (stage 3) Put on the Mac with no window, and now the owner's turn
            // elsewhere: waiting, never a failure.
            // (stage 4b, screens M10) The label says "Waiting for you"; this
            // line does not say it again.
            if how == .handoff { return "Open again shows the steps. Moblee sees when it is done." }
            return how.ownerFinishes ? "Do the steps in Claude, then press \(RequestTile.doneWord)."
                                     : "Finish it in the black window. Moblee sees when it is done."
        case .failed(let why):
            if why.isEmpty { return "That did not work" }
            // Moblee's own sentence for the black window already says so.
            // (0.18.1) Nor "could not check", which is not a failure.
            return why.hasPrefix("That did not") || why == HomeModel.terminalCouldNotCheck ? why : "That did not work: \(why)"
        }
    }

    /// (0.17.0) An item that is a Hub recipe (the sidebar setup) cannot be
    /// added before the wiki is in the Hub, so its row says so in place of Add.
    static let needsHubFirst = "Needs the Hub first"
    static let hubRecipeItems: Set<String> = ["sidebar"]
    static func waitsForHub(_ key: String, state: HomeModel.ExtraState, hubLinked: Bool) -> Bool {
        guard !hubLinked, hubRecipeItems.contains(key) else { return false }
        switch state {
        case .off, .unknown: return true
        default: return false
        }
    }

    /// The words on an extra's button, or nil for no button.
    static func extraButton(_ state: HomeModel.ExtraState) -> String? {
        switch state {
        case .off, .unknown: return "Add"
        case .unseen: return "Show me how"
        case .failed(let why): return why == HomeModel.terminalCouldNotCheck ? lookAgain : "Try again"
        // (0.18.0) The same words as the home screen's card.
        case .handedOver(let how): return how.ownerFinishes ? RequestTile.doneWord : RequestTile.againWord
        case .on, .adding: return nil
        }
    }

    /// (0.16.0) The line under a row's title, where the row needs something
    /// done or says something the owner should know: a half-finished add, one
    /// that failed, or one Moblee cannot see. Nil for the rest, which say what
    /// they need to in the one quiet word or button at the end of the row.
    static func extraNote(_ state: HomeModel.ExtraState) -> String? {
        switch state {
        case .handedOver, .failed, .unseen: return extraWord(state)
        default: return nil
        }
    }

    /// What "Say … to Claude" reads like for a part.
    static func sayLine(_ part: Parts.Part, talksTo: String) -> String? {
        part.say.isEmpty ? nil : "Say \u{201C}\(part.say)\u{201D} to \(talksTo)."
    }

    static func buttonId(_ key: String) -> String { "addmore-" + key }
    static func rowId(_ key: String) -> String { "addmore-row-" + key }
    static let putBackId = "addmore-put-back"
    static let lookAgainId = "look-again"
    static func sectionId(_ section: AddMoreSection, index: Int = 0) -> String {
        switch section {
        case .forYou: return "addmore-for-you"
        case .group: return "addmore-group-\(index)"
        case .inWiki: return "addmore-in-wiki"
        }
    }

    /// (0.15.2) Whether Add more should look again by itself on opening: the
    /// checklist has never looked, its record is more than a day old, or an
    /// item is one it has never seen. Until 0.15.2 only the first applied, so
    /// something added another way stayed "Not set up" for good.
    static func needsFreshLook(_ parts: Parts, now: Date) -> Bool {
        if parts.extras.values.contains("unknown") { return true }
        guard let date = stampDate(parts.checked) else { return true }
        return now.timeIntervalSince(date) > 24 * 3600
    }

    /// (0.15.2) A Look again that did not finish: stopped or failed to start
    /// (any exit but 0, or 1 for "something is off"), or one that left the
    /// record's time as it was although something was off or broke.
    static func lookFailed(code: Int32, before: String?, after: String?) -> Bool {
        if code != 0 && code != 1 { return true }
        return code == 1 && after == before
    }

    /// The checklist's stamp as a date. (0.15.2) The pack writes it to the
    /// second (YYYYMMDD-HHMMSS); only the minute form was read before, so no
    /// real stamp was ever understood and "Last looked" never showed.
    static func stampDate(_ stamp: String?) -> Date? {
        guard let stamp, stamp.count == 13 || stamp.count == 15,
              stamp[stamp.index(stamp.startIndex, offsetBy: 8)] == "-" else { return nil }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_GB_POSIX")
        f.dateFormat = stamp.count == 15 ? "yyyyMMdd-HHmmss" : "yyyyMMdd-HHmm"
        return f.date(from: stamp)
    }

    static let couldNotLook = "Moblee could not look just now, so this is what it saw last time. Press Check again in a minute."

    /// "Looked 26 October, 17:00", from the checklist's own stamp
    /// (YYYYMMDD-HHMMSS, or YYYYMMDD-HHMM); nil for a stamp of any other shape.
    /// (0.16.0) Shorter, for the foot of Add more, where "Look again" follows it.
    static func lastLooked(_ stamp: String?) -> String? {
        guard let date = stampDate(stamp) else { return nil }
        let out = DateFormatter()
        out.locale = Locale(identifier: "en_GB")
        out.dateFormat = "d MMMM, HH:mm"
        return "Last checked \(out.string(from: date))"
    }

    /// What the sidebar holds, read aloud after the page that is showing
    /// (`AddMoreScreen.speech`): how many parts are in place, and each group.
    static func speech(parts: Parts?, groups: [(String, [String])], word: (String) -> String,
                       title: (String) -> String) -> Speech {
        var said = sentence
        if let parts {
            let missing = parts.faults.count
            said += " \(comesWith): \(parts.core.count) parts, "
                + (missing == 0 ? "all in place." : "\(missing) of them not in place.")
            for (group, keys) in groups where !keys.isEmpty {
                let on = keys.filter { word($0) == extraWord(.on) }.count
                said += " \(groupName(group)): \(keys.count) things, \(on) added."
            }
        } else {
            said += " Looking at your wiki…"
        }
        return Speech(said)
    }

    /// The galaxy, built afresh and opened, the way the galaxy skill does it.
    static func openGalaxy(vault: URL, home: URL, practice: Bool) {
        guard !practice else { return }
        EngineTask.output(of: "/usr/bin/python3",
                          [vault.appendingPathComponent("scripts/wiki-galaxy/build.py").path],
                          home: home) { code, _ in
            let page = vault.appendingPathComponent("outputs/galaxy/index.html")
            if code == 0, FileManager.default.fileExists(atPath: page.path) { NSWorkspace.shared.open(page) }
        }
    }

    /// The dashboard, started the way its README says, and opened in the
    /// browser. It stops by itself when its tab is closed. A second press while
    /// it is already running opens the same page: the second server cannot take
    /// the port and ends at once.
    static func openDashboard(vault: URL, home: URL, practice: Bool) {
        guard !practice else { return }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = [vault.appendingPathComponent("dashboard/server.py").path]
        p.currentDirectoryURL = vault
        p.environment = EngineTask.environment(home: home)
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        try? p.run()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
            if let url = URL(string: "http://127.0.0.1:7373") { NSWorkspace.shared.open(url) }
        }
    }
}

private extension String {
    var lowercasedFirst: String {
        guard let first else { return self }
        return first.lowercased() + dropFirst()
    }
}
