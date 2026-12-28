import SwiftUI
import AppKit

/// (0.18.0, the Mac redesign, drawing A-04) Everything a wiki can have, as a
/// real Mac split view: the system's own translucent sidebar of groups on the
/// left, and on the right the one chosen, as a grouped list on the plain
/// window. Each row ends in one thing: Add, a progress bar while it is being
/// added, "Waiting for you" with a way back to the place, or a green tick and
/// "Added". The row's name opens its Before panel, to read what it is and what
/// adding it takes (see AddPanels.swift).
///
/// The way back is in the toolbar, at its leading end, where a Mac puts it,
/// and Escape presses it; the page's name is the window's title beside it.
/// Read to me, in the toolbar, reads the page. Nothing sits at the foot of the
/// sidebar, which people often push off the bottom of the screen.
///
/// Until 0.18.0 this was two hand-drawn panes with a blue slab for the chosen
/// group, counts like "2 of 7" that read as a score, a row that opened in place
/// with nothing to say it would, and a compact Done in the bottom corner.
struct AddMoreScreen: View {
    @EnvironmentObject var flow: Flow
    @EnvironmentObject var home: HomeModel
    @Environment(\.stillPicture) private var still
    @Environment(\.textScale) private var scale
    @ObservedObject private var speaker = Speaker.shared
    /// (stage 4b) Watched so a drop copying in greys Put back at once.
    @ObservedObject private var dropped = Dropped.shared

    /// The checklist's groups, in its own order, each with its items.
    private var groups: [(String, [String])] { AddMore.groups(home, claude: claudeExtras) }

    private var claudeExtras: Bool { home.assistant != .chatgpt }

    /// The section showing. A group the list no longer has (or a ChatGPT owner,
    /// who has none) falls back to For you, or to In your wiki.
    static func section(_ home: HomeModel, groups: [(String, [String])]) -> AddMoreSection {
        guard home.assistant != .chatgpt else {
            if case .group(let g) = home.addMoreSection, groups.contains(where: { $0.0 == g }) { return home.addMoreSection }
            return .inWiki
        }
        if case .group(let g) = home.addMoreSection, !groups.contains(where: { $0.0 == g }) { return .forYou }
        return home.addMoreSection
    }
    private var section: AddMoreSection { Self.section(home, groups: groups) }

    private var busy: Bool { home.lookingAgain || home.somethingRunning || AppDelegate.busyWithWork }
    /// (stage 4b, dark review H1) The sidebar's inks: the system's own in the
    /// window, and in a picture Moblee's adaptive ones (see `Theme.ink`).
    private var ink: Color { still ? Theme.ink : Color.primary }
    private var inkSoft: Color { still ? Theme.inkSecondary : Color.secondary }
    /// Moblee is still finding out what is added.
    private var looking: Bool { home.lookingAgain || (home.parts == nil && !home.partsUnreadable) }

    /// The sidebar, read after the page.
    private var overview: Speech {
        AddMore.speech(parts: home.parts, groups: groups,
                       word: { AddMore.extraWord(home.extraState($0)) },
                       title: { home.itemTile($0, why: "")?.title ?? $0 })
    }

    private func close() {
        speaker.stop()
        home.addMoreOpen = false
    }

    var body: some View {
        let page = current
        NavigationSplitView {
            sidebar
                .navigationSplitViewColumnWidth(min: 200, ideal: (250 * min(scale, 1.35)).rounded(), max: 380)
        } detail: {
            // (0.18.1) The strip sits above the page, where the owner is
            // looking, and stays in sight while the list scrolls under it.
            VStack(spacing: 0) {
                addingStripView
                detail(page)
            }
                .navigationTitle(page.title)
                .toolbar {
                    ToolbarItem(placement: .navigation) { BackButton { close() } }
                }
        }
        .navigationSplitViewStyle(.balanced)
        .toolbar(removing: .sidebarToggle)
        // (0.18.1 words review) The strip is read first, as it is seen first.
        .preference(key: ScreenSpeechKey.self,
                    value: (home.addingStrip.map { Speech(AddMore.stripSaid($0)) } ?? Speech(pieces: []))
                        + Self.speech(page) + overview)
        .onAppear { if !still { home.loadParts() } }
        .onDisappear { speaker.stop() }
    }

    // MARK: the strip while something is being added

    /// (0.18.1: it was hard to tell that anything was happening.) A tinted strip across the
    /// top of the page, a wheel and what is being added, the pack's own line
    /// under it, and a bar: filling, with "2 of 4 done", when several things
    /// are being added, and moving without filling for one (see
    /// `AddMore.AddingStrip`).
    @ViewBuilder private var addingStripView: some View {
        if let strip = home.addingStrip {
            VStack(alignment: .leading, spacing: Room.of(8, scale)) {
                HStack(alignment: .center, spacing: Room.of(12, scale)) {
                    ProgressView().controlSize(.regular)
                    VStack(alignment: .leading, spacing: Room.of(2, scale)) {
                        Text(strip.headline).words(.label).foregroundStyle(ink)
                            .lineLimit(2)
                        Text(strip.detail).words(.small).foregroundStyle(inkSoft)
                            .lineLimit(3)
                        if !strip.waitingLine.isEmpty {
                            Text(strip.waitingLine).words(.small).foregroundStyle(Theme.waitingText)
                                .lineLimit(2)
                        }
                    }
                    .layoutPriority(1)
                    Spacer(minLength: Room.of(8, scale))
                    if strip.counts {
                        Text(strip.countLine).words(.label).foregroundStyle(ink)
                            .monospacedDigit()
                            .fixedSize()
                            .accessibilityIdentifier("addmore-adding-round")
                    }
                }
                AddingBar(fraction: strip.counts ? Double(strip.done) / Double(strip.total) : nil,
                          moving: !still, scale: scale)
            }
            .padding(.horizontal, Room.of(20, scale))
            .padding(.vertical, Room.of(12, scale))
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.blue.opacity(0.10))
            .overlay(alignment: .bottom) { Rectangle().fill(Theme.blue.opacity(0.25)).frame(height: 1) }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("addmore-adding-strip")
            .transition(.move(edge: .top).combined(with: .opacity))
        }
    }

    // MARK: the sidebar

    private var selection: Binding<AddMoreSection?> {
        Binding(get: { section }, set: { chosen in
            guard let chosen else { return }
            home.addMoreSection = chosen
            home.addMoreOpenRow = nil
        })
    }

    private var sidebar: some View {
        Group {
            // A picture file cannot hold the system's selection, which is
            // drawn by the window server (it came out as a black slab), so a
            // picture marks the chosen row itself, in the same grey.
            if still { List { sidebarSections }.listStyle(.sidebar) }
            else { List(selection: selection) { sidebarSections }.listStyle(.sidebar) }
        }
        // The sidebar is always there: nothing to hide it with.
        .toolbar(removing: .sidebarToggle)
        // (0.18.1 words review) The sidebar's small "Adding 1 thing" line has
        // gone: the strip across the page says the same, and more, and two
        // counts on one screen read as two different things.
    }

    @ViewBuilder private var sidebarSections: some View {
            Section {
                if claudeExtras {
                    sideRow(.forYou, AddMore.forYouTitle, symbol: "star", count: forYouCount)
                }
                ForEach(Array(groups.enumerated()), id: \.element.0) { index, group in
                    sideRow(.group(group.0), AddMore.groupName(group.0), symbol: AddMore.groupSymbol(group.0),
                            count: home.parts == nil ? "" : "\(group.1.count)", index: index + 1)
                }
                if let note = sideNote {
                    Text(note).words(.small).foregroundStyle(inkSoft)
                        .lineLimit(6)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .selectionDisabled()
                }
            } header: {
                Text(AddMore.thingsToAdd).words(.small).foregroundStyle(inkSoft)
            }
            Section {
                let warn = !(home.parts?.faults.isEmpty ?? true)
                sideRow(.inWiki, AddMore.inWikiTitle, symbol: warn ? "exclamationmark.triangle" : "folder",
                        count: AddMore.inWikiCount(home.parts), warn: warn)
            } header: {
                Text(AddMore.alreadyThere).words(.small).foregroundStyle(inkSoft)
            }
    }

    private var sideNote: String? {
        if !claudeExtras { return groups.isEmpty ? HomeScreen.claudeOnly : AddMore.chatgptSomeNote }
        return home.assistant == .both ? HomeScreen.claudeOnly : nil
    }

    private var forYouCount: String {
        let n = home.forYou.filter { home.extraState($0.key) != .on }.count
            + AddMore.newOffers(home, claude: true).count   // (0.17.0)
        return n > 0 ? "\(n)" : ""
    }

    private func sideRow(_ target: AddMoreSection, _ title: String, symbol: String, count: String,
                         index: Int = 0, warn: Bool = false) -> some View {
        // The picture, the name and the count drawn here rather than as the
        // system's label and badge, so that all three grow with the words and
        // the picture keeps a column of its own at the largest size.
        HStack(spacing: Room.of(10, scale)) {
            Image(systemName: symbol).words(.lead).foregroundStyle(warn ? Theme.waitingText : Theme.blue)
                .frame(width: (24 * scale).rounded())
                .accessibilityHidden(true)
            Text(title).words(.lead).foregroundStyle(ink).lineLimit(2).fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: Room.of(4, scale))
            if !count.isEmpty { Text(count).words(.body).foregroundStyle(inkSoft).monospacedDigit() }
        }
        .padding(.vertical, Room.of(4, scale))
        .listRowBackground(still && section == target
                           ? RoundedRectangle(cornerRadius: 8, style: .continuous).fill(Color.primary.opacity(0.09))
                               .padding(.horizontal, 10)
                           : nil)
        .tag(target)
        .accessibilityLabel(count.isEmpty ? title : "\(title), \(count)")
        .accessibilityIdentifier(AddMore.sectionId(target, index: index))
    }

    // MARK: the page

    struct Row: Identifiable {
        let key: String
        let title: String
        var symbol: String = "shippingbox"
        var symbolWarn = false
        var lines: [String] = []
        var note: String? = nil
        var noteIsBad = false
        /// A row whose name opens its Before panel (an item in the pack's list).
        var opens = false
        var end: End = .none
        var id: String { key }
    }

    enum End {
        case none
        case word(String, warn: Bool)
        /// (stage 3) With the pack's own words for what it is doing, if any.
        case adding(String)
        case added(restart: Bool)
        case buttons([ScreenButton])
        case waiting([ScreenButton])

        @MainActor var spoken: String {
            switch self {
            case .none: return ""
            case .word(let w, _): return w
            case .adding(let words): return words.isEmpty ? AddMore.extraWord(.adding) : AddMore.extraWord(.adding) + ". " + words
            case .added(let restart): return AddMore.extraWord(.on) + (restart ? ". \(AddPanel.restartLine)" : "")
            case .buttons(let b): return b.map { "button, \($0.title)" }.joined(separator: ", ")
            case .waiting(let b): return ([AddPanel.waitingForYou] + b.map { "button, \($0.title)" }).joined(separator: ", ")
            }
        }
    }

    struct Page {
        var title: String
        var lead: String = ""
        var banner: String? = nil
        var bannerButton: ScreenButton? = nil
        var rows: [Row] = []
        var looked = true
    }

    private var current: Page {
        switch section {
        case .forYou: return forYouPage
        case .group(let g): return groupPage(g, keys: groups.first { $0.0 == g }?.1 ?? [])
        case .inWiki: return inWikiPage
        }
    }

    /// One of the checklist's items as a row: the same words, button and
    /// action whether it is under For you or in its own group, so the two can
    /// never say different things about the same item.
    private func extraRow(_ key: String, title: String, line: String? = nil) -> Row {
        let state = home.extraState(key)
        let tile = home.rowTile(key)
        var row = Row(key: key, title: title, symbol: AddMore.itemSymbol(key),
                      lines: [line ?? AddMore.factsLine(home.itemFacts(key))].filter { !$0.isEmpty },
                      note: AddMore.extraNote(state),
                      // (0.18.1) "Could not check" is not a failure: the waiting colour.
                      noteIsBad: { if case .failed(let why) = state { return why != HomeModel.terminalCouldNotCheck }; return false }(),
                      opens: home.itemTile(key, why: "") != nil)
        if home.lookingAgain || home.parts == nil {
            // (0.15.2) Until the report is read, an extra offers nothing.
            row.end = .none
            return row
        }
        if AddMore.waitsForHub(key, state: state, hubLinked: home.hub != nil) {
            row.end = .word(AddMore.needsHubFirst, warn: false)
            return row
        }
        switch state {
        case .on:
            row.end = .added(restart: tile?.restart ?? false)
        case .adding:
            row.end = .adding(tile?.progress ?? "")
        case .handedOver(let how):
            var b: [ScreenButton] = []
            if how.ownerFinishes {
                b.append(ScreenButton(id: AddMore.buttonId(key) + "-done", title: RequestTile.doneWord, kind: .secondary) {
                    home.doneFromList(key)
                })
            }
            b.append(ScreenButton(id: AddMore.buttonId(key), title: RequestTile.againWord, kind: .secondary) {
                home.addFromList(key)
            })
            row.end = .waiting(b)
        default:
            if let words = AddMore.extraButton(state) {
                // (0.18.1) "Could not check" offers Check again on its own row,
                // where the owner is, rather than a link under the list.
                let checks = words == AddMore.lookAgain
                // (0.18.4) Its Add may set a job at once, so the row says it.
                if !checks, let notice = tile?.notice, !notice.isEmpty { row.lines.append(notice) }
                row.end = .buttons([ScreenButton(id: AddMore.buttonId(key), title: words, kind: .secondary,
                                                 enabled: !checks || home.canLookAgain) {
                    if checks { home.lookAgain() } else { home.addFromList(key) }
                }])
            } else {
                row.end = .word(AddMore.extraWord(state), warn: false)
            }
        }
        return row
    }

    private var forYouPage: Page {
        guard claudeExtras else { return Page(title: AddMore.forYouTitle, lead: HomeScreen.claudeOnly) }
        let tiles = home.forYou
        // (0.17.0) What is new in this Moblee comes after Claude's own picks.
        let fresh = AddMore.newOffers(home, claude: true)
        guard !tiles.isEmpty || !fresh.isEmpty else { return Page(title: AddMore.forYouTitle, lead: AddMore.forYouEmpty) }
        let rows = tiles.map { tile in
            extraRow(tile.key, title: tile.title, line: tile.note.isEmpty ? tile.why : "")
        } + fresh.map { key in
            extraRow(key, title: home.itemTile(key, why: "")?.title ?? key, line: AddMore.newLine(for: key))
        }
        return Page(title: AddMore.forYouTitle, lead: AddMore.leadForYou(picks: !tiles.isEmpty, new: !fresh.isEmpty), rows: rows)
    }

    private func groupPage(_ group: String, keys: [String]) -> Page {
        let rows = keys.map { extraRow($0, title: home.itemTile($0, why: "")?.title ?? $0) }
        guard home.parts != nil else {
            return Page(title: AddMore.groupName(group),
                        lead: home.partsUnreadable
                            ? "Moblee could not read its list. Tell \(home.assistant.talksTo): run a check-up."
                            : (home.lookingAgain ? AddMore.lookingNow : "Looking at your wiki…"),
                        rows: rows)
        }
        return Page(title: AddMore.groupName(group), rows: rows)
    }

    private var inWikiPage: Page {
        guard let parts = home.parts else {
            return Page(title: AddMore.inWikiTitle,
                        lead: home.partsUnreadable
                            ? "Moblee could not read its list. Tell \(home.assistant.talksTo): run a check-up."
                            : "Looking at your wiki…")
        }
        let newer = home.wikiIsNewerThanApp
        var page = Page(title: AddMore.inWikiTitle,
                        lead: parts.faults.isEmpty ? AddMore.inWikiAllIn : AddMore.inWikiLead)
        page.banner = AddMore.banner(parts, newerWiki: newer)
        if let words = AddMore.bannerButton(parts, newerWiki: newer, busy: busy) {
            if words == AddMore.checkWikiButton {
                // A part read from a file nobody can read: the check-up looks
                // at the file and says what is wrong with it.
                if flow.canBeginClinic {
                    page.bannerButton = ScreenButton(id: AddMore.putBackId, title: words, kind: .secondary) {
                        home.addMoreOpen = false; flow.beginClinic()
                    }
                }
            } else {
                // The updater puts back every part a wiki comes with that is
                // missing, and leaves the owner's pages alone.
                // (stage 4b, cold review M8) Greyed while an update cannot
                // start, and Add more closes only when it did start.
                page.bannerButton = ScreenButton(id: AddMore.putBackId, title: words, kind: .secondary,
                                                 enabled: flow.canBeginUpdate) {
                    if flow.beginUpdate() { home.addMoreOpen = false }
                }
            }
        }
        page.rows = parts.core.map { part -> Row in
            var row = Row(key: part.key, title: part.title, symbol: AddMore.partSymbol(part.key),
                          symbolWarn: Parts.isFault(part.state),
                          lines: [part.what, AddMore.sayLine(part, talksTo: home.assistant.talksTo) ?? ""].filter { !$0.isEmpty })
            if AddMore.partButton(part, newerWiki: newer, busy: busy) == "Open",
               let vault = home.vault ?? (flow.isTestMode ? flow.home : nil) {
                row.end = .buttons([ScreenButton(id: AddMore.buttonId(part.key), title: "Open", kind: .secondary) {
                    if part.open == "galaxy" { AddMore.openGalaxy(vault: vault, home: flow.home, practice: flow.isTestMode) }
                    else { AddMore.openDashboard(vault: vault, home: flow.home, practice: flow.isTestMode) }
                }])
            } else {
                // Only a fault is in the warning colour; an older or changed
                // copy, or a hook ChatGPT cannot be seen to run, is said quietly.
                row.end = .word(AddMore.partWord(part, newerWiki: newer), warn: Parts.isFault(part.state))
            }
            return row
        }
        return page
    }

    /// The page, read aloud by the toolbar's Read to me: its name, the line
    /// under it, the warning, then each row in the words it shows, each marked
    /// as that row's, so the row is outlined while it is read.
    static func speech(_ p: Page) -> Speech {
        var s = Speech("\(p.title). \(p.lead)" + (p.banner.map { " \($0)" } ?? "")
                       + (p.bannerButton.map { " Button, \($0.title)." } ?? ""))
        for row in p.rows {
            var said = "\(row.title)."
            for line in row.lines { said += " \(line)." }
            if let note = row.note { said += " \(note)." }
            let end = row.end.spoken
            if !end.isEmpty { said += " \(end)" + (end.hasSuffix(".") ? "" : ".") }
            s = s + Speech(said).part("row-" + row.key)
        }
        return s
    }

    private func detail(_ p: Page) -> some View {
        ScrollViewReader { proxy in
        ScrollView(.vertical) {
            VStack(alignment: .leading, spacing: Room.of(14, scale)) {
                if !p.lead.isEmpty {
                    // (stage 4b, screens M17) A spinner beside the words while
                    // Moblee is still looking, and the rows greyed below.
                    HStack(alignment: .firstTextBaseline, spacing: Room.of(8, scale)) {
                        if looking { ProgressView().controlSize(.small).tint(.secondary) }
                        Text(p.lead).words(.body).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .accessibilityElement(children: .combine)
                    .accessibilityIdentifier("addmore-lead")
                }
                if let banner = p.banner { bannerView(banner, button: p.bannerButton) }
                if !p.rows.isEmpty {
                    VStack(spacing: 0) {
                        ForEach(Array(p.rows.enumerated()), id: \.element.id) { index, row in
                            if index > 0 {
                                Rectangle().fill(Color.primary.opacity(0.09)).frame(height: 1)
                                    .padding(.leading, Room.of(70, scale))
                            }
                            rowView(row).id("scroll-" + row.key)
                        }
                    }
                    .background(ContentCard(corner: 14))
                    .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                    .opacity(looking ? 0.55 : 1)
                }
                lookLine
            }
            .padding(.horizontal, Room.of(20, scale))
            .padding(.top, Room.of(14, scale))
            .padding(.bottom, Room.of(20, scale))
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollBounceBehavior(.basedOnSize)
        // (stage 4c, screens M7 and M12) The row being added, waiting for
        // the owner or just failed is scrolled into sight, so what it says
        // is never below the window's edge (27e's failure, cut mid-sentence,
        // and 19m and 19o, where the row was out of sight altogether).
        .onAppear { DispatchQueue.main.async { bringRowInView(proxy, rows: p.rows) } }
        .onChange(of: rowInView) { _, _ in bringRowInView(proxy, rows: p.rows) }
        }
        .background(Theme.background)
        // Escape presses the way back, as it presses a sheet's Cancel. Here
        // rather than on the toolbar's button, so the window's own key
        // equivalents reach it wherever the keyboard is.
        .background {
            Button("", action: close)
                .keyboardShortcut(.cancelAction)
                .frame(width: 0, height: 0).opacity(0)
                .accessibilityHidden(true)
        }
    }

    /// The row the owner is waiting on, if any: the last one chosen that is
    /// being added, waiting for them, or did not finish.
    private var rowInView: String? {
        home.chosen.last { $0.state == .running || $0.state == .handedOver || $0.state == .failed }?.key
    }

    private func bringRowInView(_ proxy: ScrollViewProxy, rows: [Row]) {
        guard let key = rowInView, rows.contains(where: { $0.key == key }) else { return }
        withAnimation(still ? nil : .easeInOut(duration: 0.25)) { proxy.scrollTo("scroll-" + key, anchor: .center) }
    }

    private func bannerView(_ words: String, button: ScreenButton?) -> some View {
        HStack(spacing: Room.of(12, scale)) {
            Image(systemName: "exclamationmark.triangle.fill")
                .words(.title).foregroundStyle(Theme.waiting)
                .accessibilityHidden(true)
            Text(words).words(.body).foregroundStyle(Theme.waitingText)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
            if let button {
                MobleeButton(title: button.title, kind: button.kind, id: button.id, enabled: button.enabled, action: button.action)
            }
        }
        .padding(.horizontal, Room.of(14, scale)).padding(.vertical, Room.of(10, scale))
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Theme.waiting.opacity(0.12)))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Theme.waiting.opacity(0.4), lineWidth: 1))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("addmore-banner")
    }

    /// At the larger sizes the row's end goes under its words, so a long name
    /// keeps its room and the button is never squeezed.
    private var stacked: Bool { scale >= 1.5 }

    private func rowView(_ row: Row) -> some View {
        let beingRead = speaker.speakingId == ScreenReader.id && speaker.readingPart == "row-" + row.key
        let running: Bool = { if case .adding = row.end { return true }; return false }()
        return HStack(alignment: stacked ? .top : .center, spacing: Room.of(14, scale)) {
            SymbolTile(symbol: row.symbol, colour: row.symbolWarn ? Theme.waitingText : Theme.blue, size: 40)
            if stacked {
                VStack(alignment: .leading, spacing: Room.of(10, scale)) {
                    words(row)
                    end(row.end)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                words(row).frame(maxWidth: .infinity, alignment: .leading)
                end(row.end).fixedSize()
            }
        }
        .padding(.horizontal, Room.of(16, scale))
        .padding(.vertical, Room.of(12, scale))
        .background(running ? Theme.blue.opacity(0.07) : Color.clear)
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous)
            .strokeBorder(Theme.blue, lineWidth: 3).opacity(beingRead ? 1 : 0).padding(2))
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier(AddMore.rowId(row.key) + "-box")
    }

    @ViewBuilder private func words(_ row: Row) -> some View {
        let content = VStack(alignment: .leading, spacing: Room.of(3, scale)) {
            Text(row.title).words(.title)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(row.lines, id: \.self) { line in
                Text(line).words(.body).foregroundStyle(.secondary)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let note = row.note {
                Text(note).words(.body)
                    .foregroundStyle(row.noteIsBad ? Theme.badText : Theme.waitingText)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        if row.opens {
            // The row's name opens what it is and what adding it takes.
            Button(action: { home.showBefore(row.key) }) {
                content.frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .foregroundStyle(Color.primary)
            .help("What it is, and what adding it takes")
            .accessibilityHint("Opens what it is and what adding it takes")
            .keyboardReachable(AddMore.rowId(row.key), corner: 6, press: { home.showBefore(row.key) })
        } else {
            content
        }
    }

    @ViewBuilder private func end(_ e: End) -> some View {
        switch e {
        case .none:
            EmptyView()
        case .word(let words, let warn):
            Text(words).words(.body)
                .foregroundStyle(warn ? Theme.waitingText : Color.secondary)
                .multilineTextAlignment(stacked ? .leading : .trailing)
                .frame(maxWidth: stacked ? nil : 170 * scale, alignment: stacked ? .leading : .trailing)
                .fixedSize(horizontal: false, vertical: true)
        case .adding(let words):
            // A turning wheel, not a bar: the checklist says when it starts and
            // ends, not how far it has got, so a bar would be a guess. (stage 3)
            // Under it, what the pack says it is doing now, in its own words.
            // (0.18.1) A full-size wheel and "Adding" in Moblee's blue: the small
            // grey ones of 0.18.0 were missed by an owner watching the row.
            HStack(alignment: .top, spacing: Room.of(10, scale)) {
                ProgressView().controlSize(.regular)
                VStack(alignment: stacked ? .leading : .trailing, spacing: Room.of(2, scale)) {
                    Text(AddMore.extraWord(.adding) + "…").words(.label).foregroundStyle(Theme.blue)
                    if !words.isEmpty {
                        Text(words).words(.small).foregroundStyle(.secondary)
                            .multilineTextAlignment(stacked ? .leading : .trailing)
                            .frame(maxWidth: 170 * scale, alignment: stacked ? .leading : .trailing)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityIdentifier("addmore-progress")
        case .added(let restart):
            VStack(alignment: stacked ? .leading : .trailing, spacing: Room.of(4, scale)) {
                Label(AddMore.extraWord(.on), systemImage: "checkmark")
                    .words(.label).foregroundStyle(Theme.goodText)
                // (review 2's second fault) Said only in the black window until now.
                if restart {
                    Text(AddPanel.restartLine).words(.small).foregroundStyle(.secondary)
                        .multilineTextAlignment(stacked ? .leading : .trailing)
                        .frame(maxWidth: 170 * scale, alignment: stacked ? .leading : .trailing)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        case .buttons(let list):
            HStack(spacing: Room.of(8, scale)) {
                ForEach(list) { b in MobleeButton(title: b.title, kind: b.kind, id: b.id, minWidth: 70, action: b.action) }
            }
        case .waiting(let list):
            VStack(alignment: stacked ? .leading : .trailing, spacing: Room.of(6, scale)) {
                Text(AddPanel.waitingForYou).words(.label).foregroundStyle(Theme.waitingText)
                HStack(spacing: Room.of(8, scale)) {
                    ForEach(list) { b in MobleeButton(title: b.title, kind: b.kind, id: b.id, action: b.action) }
                }
            }
        }
    }

    /// When the checklist last looked at this Mac, and the way to look again.
    @ViewBuilder private var lookLine: some View {
        HStack(spacing: Room.of(6, scale)) {
            if home.lookingAgain {
                ProgressView().controlSize(.small)
                Text(AddMore.lookingNow).fixedSize(horizontal: false, vertical: true)
            } else {
                if home.lookFailed {
                    Text(AddMore.couldNotLook).fixedSize(horizontal: false, vertical: true)
                } else if let looked = AddMore.lastLooked(home.parts?.checked) {
                    // The dot is a piece of its own, so it stays between the
                    // two when the row is mirrored.
                    Text(looked)
                    if home.canLookAgain { Text("·") }
                }
                if home.canLookAgain {
                    // A quiet button, as MobleeButton draws one, but without
                    // Escape: Escape is the way back on this screen.
                    Button(AddMore.lookAgain) { home.lookAgain() }
                        .buttonStyle(.borderless)
                        .foregroundStyle(Theme.blue)
                        .help(AddMore.lookAgain)
                        .keyboardReachable(AddMore.lookAgainId, corner: 6, press: { home.lookAgain() })
                }
            }
        }
        .words(.body)
        .foregroundStyle(.secondary)
        .padding(.horizontal, Room.of(4, scale))
    }
}

/// (0.18.1) The bar under the strip's words, drawn by Moblee rather than the
/// system's, so it lays out the same in the window and in a screen picture.
/// With a fraction it fills to it (several things, a real count); without one
/// a short piece slides along it, which says "working" and claims no amount.
struct AddingBar: View {
    let fraction: Double?
    let moving: Bool
    let scale: CGFloat

    var body: some View {
        let height = Room.of(6, scale)
        GeometryReader { geo in
            let w = geo.size.width
            ZStack(alignment: .leading) {
                Capsule().fill(Theme.blue.opacity(0.18))
                if let f = fraction {
                    Capsule().fill(Theme.blue)
                        .frame(width: max(height, w * min(max(f, 0), 1)))
                        .animation(.easeOut(duration: 0.4), value: f)
                } else if moving {
                    TimelineView(.animation) { tl in
                        let t = tl.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 1.6) / 1.6
                        Capsule().fill(Theme.blue)
                            .frame(width: w * 0.3)
                            .offset(x: (w * 1.3) * t - w * 0.3)
                    }
                } else {
                    Capsule().fill(Theme.blue).frame(width: w * 0.3).offset(x: w * 0.35)
                }
            }
            .clipShape(Capsule())
        }
        .frame(height: height)
        .accessibilityHidden(true)
    }
}
