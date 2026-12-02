import SwiftUI
import AppKit

/// (0.18.0) The home screen's More menu: a real pull-down in the toolbar, with
/// only actions in it. Check my wiki, See an example wiki and Settings…, and the
/// group's Hub when the wiki is in one.
///
/// Until 0.18.0 this was a panel drawn inside the window (0.16.0), holding
/// every control that had sat round the foot of the home screen: status lines,
/// the assistant and Change, Prove the guard, Use a different wiki, the newer
/// Moblee's Install and Not now, and Bigger text. Those were a setting, a status
/// or an offer rather than an action, and each has a home of its own now: the
/// text size is in the toolbar and the View menu; the assistant, the guard test,
/// switching wiki and the newer Moblee are in Settings (`SettingsScreen`), and
/// the newer Moblee is also said under the home screen's sentence and kept in
/// the app menu's Check for Updates…. A real menu takes the arrow keys, type to
/// select, Return and Escape by itself, is never cut off by the window's edge,
/// and is read as a menu by VoiceOver.
@MainActor
enum HomeMenu {
    static let buttonId = "home-menu"
    static let exampleId = "example-way-in"
    static let settingsId = "settings"
    /// (next release) "Use a different wiki", which is Switch wiki in Settings
    /// now. The name it is found by is kept.
    static let useOtherWikiId = "use-other-wiki"
    static let useOtherWikiTitle = "Switch wiki…"

    /// Whether the toolbar holds More: the ordinary home screen is showing, and
    /// nothing has taken its place.
    static func shows(flow: Flow, home: HomeModel) -> Bool {
        flow.mode == .home && Dropped.shared.showing == nil && !flow.offerMove
            && flow.example == nil && home.showsMainHome
    }

    /// The menu's lines, in the order it draws them. (The parameters for what
    /// moved to Settings are kept so that callers written against the old menu
    /// still compile; they no longer add anything here.)
    static func stops(hub: Bool, canChangeAssistant: Bool, wantsChatGPT: Bool,
                      newerRelease: Bool, showsExample: Bool, hubBringIn: Bool = false) -> [String] {
        var ring: [String] = []
        if hub { ring.append("open-hub") }
        if hub && hubBringIn { ring.append("hub-bring-in") }
        ring.append("check-wiki")
        if showsExample { ring.append(exampleId) }
        ring.append(settingsId)
        return ring
    }

    /// When "Open the Hub" was last pressed. The page opens in the browser by
    /// itself, and a second press inside a few seconds would start a second
    /// page.
    static var hubOpenedAt: Date?
    static var hubOpening: Bool { hubOpenedAt.map { Date().timeIntervalSince($0) < 6 } ?? false }

    static func newerReleaseSaid(_ version: String) -> String {
        "Moblee \(version) is out."
    }

    /// One line of the menu. The real menu and the picture of it are both
    /// drawn from this list, so the two cannot differ.
    struct Line: Identifiable {
        let id: String
        let title: String
        let symbol: String
        var enabled = true
        /// A divider above it.
        var startsGroup = false
        let run: () -> Void
    }

    static func lines(flow: Flow, home: HomeModel, openSettings: @escaping () -> Void) -> [Line] {
        var out: [Line] = []
        // (v0.13.0) On a wiki whose hub/ is a real clone, and nowhere else.
        if let hub = home.hub {
            out.append(Line(id: "open-hub", title: hubOpening ? Hub.openingSentence : Hub.openTitle,
                            symbol: "person.3", enabled: !hubOpening) {
                Hub.open(hub, vault: hub.folder.deletingLastPathComponent(), home: flow.home, practice: flow.isTestMode)
                hubOpenedAt = Date()
            })
            // (0.17.0) What the group has sent comes in only on a press; code or
            // rules go through the assistant instead, so have no line here.
            let watch = HubWatch.shared
            if let waiting = watch.waiting, !waiting.changesCode {
                out.append(Line(id: "hub-bring-in", title: watch.bringing ? Hub.bringingTitle : Hub.bringInTitle,
                                symbol: "arrow.down.circle", enabled: !watch.bringing) {
                    watch.bringIn(hub, home: flow.home)
                })
            }
        }
        // (v0.9.6) The pack's own read-only check-up. Greyed while something
        // dropped on Moblee is still being copied.
        // (stage 4b, screens M12) Said to be busy when it is greyed.
        out.append(Line(id: "check-wiki", title: flow.canBeginClinic ? HomeScreen.checkWiki : HomeScreen.checkWiki + " (busy)",
                        symbol: "checklist",
                        enabled: flow.canBeginClinic, startsGroup: home.hub != nil) { flow.beginClinic() })
        if flow.hasExample {
            out.append(Line(id: exampleId, title: ExampleReader.wayIn, symbol: "book") { flow.openExample() })
        }
        out.append(Line(id: settingsId, title: "Settings…", symbol: "gearshape", startsGroup: true, run: openSettings))
        return out
    }
}

extension HomeMenu {
    /// (stage 4b, cold review M11) The keys for More's lines, which the menu
    /// bar's Wiki menu carries, so that every one of them can be reached with
    /// no Full Keyboard Access: More in the toolbar is reached by Tab only
    /// when Keyboard navigation is on.
    static let keys: [String: KeyboardShortcut] = [
        "check-wiki": KeyboardShortcut("k", modifiers: [.command, .shift]),
        exampleId: KeyboardShortcut("e", modifiers: [.command, .shift]),
        "open-hub": KeyboardShortcut("h", modifiers: [.command, .shift]),
        settingsId: KeyboardShortcut(",", modifiers: .command),
    ]
    static let keysSaid: [String: String] = [
        "check-wiki": "⇧⌘K", exampleId: "⇧⌘E", "open-hub": "⇧⌘H", settingsId: "⌘,",
    ]
    static let wikiMenuName = "Wiki"
}

/// (stage 4b, cold review M11) The Wiki menu in the menu bar: More's lines,
/// from the same list, with keys, so each is reachable from the keyboard
/// whatever Keyboard navigation is set to. Greyed off the home screen, where
/// More is not shown either. Settings' Command-comma is the app menu's own,
/// so it is not given again here.
struct WikiMenuItems: View {
    @ObservedObject var flow: Flow
    @ObservedObject var home: HomeModel
    @ObservedObject private var hubWatch = HubWatch.shared
    @ObservedObject private var dropped = Dropped.shared
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        let onHome = HomeMenu.shows(flow: flow, home: home)
        ForEach(HomeMenu.lines(flow: flow, home: home, openSettings: { openSettings() })
                    .filter { $0.id != HomeMenu.settingsId }) { line in
            if line.startsGroup { Divider() }
            Button(line.title, action: line.run)
                .keyboardShortcut(HomeMenu.keys[line.id])
                .disabled(!onHome || !line.enabled)
        }
    }
}

/// The More pull-down, in the toolbar of the ordinary home screen.
struct MoreMenu: View {
    @ObservedObject var flow: Flow
    @ObservedObject var home: HomeModel
    @ObservedObject private var hubWatch = HubWatch.shared
    @ObservedObject private var dropped = Dropped.shared
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        Menu {
            // (stage 4b, cold review L8) Settings' Command-comma is the
            // Settings scene's own, said once, in the app menu.
            ForEach(HomeMenu.lines(flow: flow, home: home, openSettings: { openSettings() })) { line in
                if line.startsGroup { Divider() }
                Button(action: line.run) { Label(line.title, systemImage: line.symbol) }
                    .disabled(!line.enabled)
            }
            // (stage 4b, cold review L4) Opening More asks GitHub what the
            // group has sent, as the old menu did (at most every five minutes,
            // never in a practice run), so Get the group's changes is current.
            .onAppear { HubWatch.shared.look(home.hub, home: flow.home, practice: flow.isTestMode) }
        } label: {
            Text("More")
        }
        .menuIndicator(.visible)
        .help("More: Check my wiki, an example wiki, Settings")
        .accessibilityIdentifier(HomeMenu.buttonId)
    }
}

/// A picture of the open menu, for picture files only. A real menu is drawn by
/// macOS in a window of its own, which no picture of Moblee's window can hold
/// without the Screen Recording permission; this draws the same lines, from the
/// same list, where the menu opens, so the pictures can still show what is in
/// it. A released app never draws it.
struct MenuPicture: View {
    @ObservedObject var flow: Flow
    @ObservedObject var home: HomeModel
    @Environment(\.textScale) private var scale

    var body: some View {
        let lines = HomeMenu.lines(flow: flow, home: home, openSettings: {})
        VStack(alignment: .leading, spacing: 2) {
            ForEach(lines) { line in
                if line.startsGroup {
                    Divider().padding(.vertical, 4).padding(.horizontal, 8)
                }
                HStack(spacing: 10) {
                    Image(systemName: line.symbol).frame(width: 20)
                    Text(line.title)
                    Spacer(minLength: 20)
                }
                .font(.system(size: 13 * min(scale, 1.25)))
                .foregroundStyle(line.enabled ? Color.primary : Color.secondary)
                .padding(.horizontal, 10).padding(.vertical, 4)
            }
        }
        .padding(.vertical, 6).padding(.horizontal, 4)
        .frame(width: 240 * min(scale, 1.25))
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).strokeBorder(Color.primary.opacity(0.1)))
        .shadow(color: .black.opacity(0.18), radius: 12, y: 6)
        .padding(.top, 4).padding(.trailing, 14)
        .accessibilityHidden(true)
    }
}
