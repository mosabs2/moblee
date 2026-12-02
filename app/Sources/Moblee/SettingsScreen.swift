import SwiftUI
import AppKit
import AVFoundation

/// (0.18.0, finished in stage 2) Moblee's Settings window (Command-comma, or
/// Settings… in the home screen's More menu): what is a setting rather than an
/// action, as a grouped form, the way a Mac app's settings are laid out.
///
/// It holds what left the More menu in stage 1, so that nothing an owner could
/// do there is lost, and two settings of its own:
///
///  * **Your assistant**: which one the wiki is for, Change assistant…, and,
///    for an owner who uses ChatGPT, Test the guard….
///  * **Your wiki**: its name, and Switch wiki….
///  * **Updates**: a newer Moblee, with Skip this version and Update Moblee,
///    when there is one; this Moblee's version; and Check for Updates….
///  * **Text size**: the five steps on a slider, with a line drawn at the size
///    chosen, as review 4 asked (the toolbar and Command-plus and -minus still
///    change it too).
///  * **Read to me**: how fast it reads, Slower, Usual or Faster, and a way to
///    hear it.
///
/// Each action does exactly what its line in the old menu did, with the same
/// refusals, and only from the ordinary home screen, which is where the menu
/// was; elsewhere it is greyed, and the window says why. The window's own words
/// grow with the text size, as every screen's do.
struct SettingsScreen: View {
    @EnvironmentObject var flow: Flow
    var body: some View { SettingsForm(flow: flow, home: flow.homeModel) }

    /// Every control in the window, by the name a test finds it by, in the
    /// order the window draws them (which is the order Tab takes).
    static func controls(wantsChatGPT: Bool, newerRelease: Bool) -> [String] {
        var ids = ["change-assistant"]
        if wantsChatGPT { ids.append("prove-guard") }
        ids.append(HomeMenu.useOtherWikiId)
        if newerRelease { ids += ["newer-not-now", "download-newer"] }
        ids += ["check-for-updates", "text-size-setting", ReadingPace.controlId, ReadingPace.sampleId]
        return ids
    }

    /// The groups, top to bottom.
    static let sections = ["Your assistant", "Your wiki", "Updates", "Text size", "Read to me"]

    static let changeAssistantTitle = "Change assistant…"
    static let testGuardTitle = "Test the guard…"
    static let updateTitle = "Update Moblee"
    static let skipTitle = "Skip this version"
    /// (stage 4b, screens L12) Sentence case, as every other button; the
    /// app menu's item keeps the Mac's Title Case.
    static let checkTitle = "Check for updates…"
    /// (stage 4c, screens L14) Names only the rows that are there.
    static func fromHome(testsGuard: Bool) -> String {
        (testsGuard ? "Change assistant, Test the guard and Switch wiki" : "Change assistant and Switch wiki")
            + " open from the home screen. Go back to it first."
    }
    static let waitsForAdding = "Change assistant waits while something is being added."
    static let waitsForWork = "Switch wiki waits while Moblee is busy with your wiki or adding something."
    static let skipSaid = "Skip this version means Moblee does not offer it again. A later one will be offered."
    static let textSizeSaid = "Command-plus and Command-minus change it too, and so do the two A's at the top of every screen."
    static let readToMeSaid = "Read to me is at the top of every screen, and on Command-R."
    /// The line drawn at the size chosen.
    static let textSample = "Claude has these ready for you."

    /// (stage 4) The most height the window may take: the screen it opens on,
    /// less the room the menu bar and the Dock take (the screen's visible
    /// frame) and the window's own title bar, with a little to spare. Past
    /// that the form scrolls inside the window, at every text size.
    static func tallest(visible: CGFloat? = NSScreen.main?.visibleFrame.height) -> CGFloat {
        max(320, (visible ?? smallScreenVisible) - titleBar - spare)
    }
    static let titleBar: CGFloat = 28
    static let spare: CGFloat = 24
    /// A 13-inch MacBook's screen, about 800 points tall at its usual setting
    /// (1280 by 800), less a 24-point menu bar and a Dock of about 70: what
    /// the window must fit at the least, and what is assumed when no screen
    /// can be asked.
    static let smallScreenVisible: CGFloat = 800 - 24 - 70

    /// This Moblee's own version, as the app says it.
    static var appVersion: String {
        (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "unknown"
    }
}

/// (stage 2) How fast Read to me reads. A shade under the Mac's ordinary pace
/// has always been Moblee's own (several owners are older, and one would
/// rather be told than read), and that is still Usual; an owner can now ask
/// for slower or faster. Kept beside the text size, in Moblee's own settings,
/// or in a practice run's store of its own.
@MainActor
final class ReadingPace: ObservableObject {
    static let shared = ReadingPace()

    enum Pace: Int, CaseIterable, Identifiable {
        case slower = 0, usual, faster
        var id: Int { rawValue }
        var name: String {
            switch self {
            case .slower: return "Slower"
            case .usual: return "Usual"
            case .faster: return "Faster"
            }
        }
        /// Against the Mac's own ordinary pace. Usual is what Moblee always used.
        var rate: Float {
            switch self {
            case .slower: return 0.78
            case .usual: return 0.92
            case .faster: return 1.06
            }
        }
    }

    static let key = "moblee.readingPace"
    static let controlId = "reading-pace"
    /// (stage 4) Each of the three, by the name a test presses it by.
    static func optionId(_ pace: Pace) -> String { controlId + "-" + pace.name.lowercased() }
    static let sampleId = "reading-sample"
    static let sample = "This is how Read to me sounds."

    @Published var pace: Pace {
        didSet { Self.write(pace, to: TextSize.store) }
    }

    /// The rate an utterance is read at.
    var rate: Float { AVSpeechUtteranceDefaultSpeechRate * pace.rate }

    private init() { pace = Self.read(from: TextSize.store) }

    /// Anything not one of the three reads as Usual.
    static func read(from store: UserDefaults) -> Pace {
        guard store.object(forKey: key) != nil else { return .usual }
        return Pace(rawValue: store.integer(forKey: key)) ?? .usual
    }

    static func write(_ pace: Pace, to store: UserDefaults) { store.set(pace.rawValue, forKey: key) }
}

/// (stage 4) How fast Read to me reads, as three buttons side by side: the
/// chosen one filled, the others bordered. The system's segmented control
/// keeps its words at 13 points whatever the text size, so an owner who had
/// made every other word in the window bigger still met these small; these
/// grow with the form's words.
struct PaceChoice: View {
    @Binding var pace: ReadingPace.Pace
    let scale: CGFloat

    /// The size its words are drawn at: the form's own.
    static func points(_ scale: CGFloat) -> CGFloat { (13 * scale).rounded() }

    var body: some View {
        HStack(spacing: (4 * scale).rounded()) {
            ForEach(ReadingPace.Pace.allCases) { choice in
                option(choice)
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("How fast it reads")
        .accessibilityIdentifier(ReadingPace.controlId)
    }

    @ViewBuilder private func option(_ choice: ReadingPace.Pace) -> some View {
        // (stage 4c, screens L13) The chosen one is marked with a tick and
        // bold words, not filled: a filled blue control beside Update Moblee
        // read as a second main button.
        Button { pace = choice } label: {
            HStack(spacing: (4 * scale).rounded()) {
                if choice == pace { Image(systemName: "checkmark").accessibilityHidden(true) }
                Text(choice.name)
            }
            .font(.system(size: Self.points(scale), weight: choice == pace ? .semibold : .regular))
            .padding(.horizontal, (4 * scale).rounded())
        }
        .buttonStyle(.bordered).tint(Color.primary)
        .accessibilityAddTraits(choice == pace ? .isSelected : [])
        .accessibilityIdentifier(ReadingPace.optionId(choice))
    }
}

struct SettingsForm: View {
    @ObservedObject var flow: Flow
    @ObservedObject var home: HomeModel
    @ObservedObject private var textSize = TextSize.shared
    @ObservedObject private var pace = ReadingPace.shared
    @ObservedObject private var speaker = Speaker.shared
    @ObservedObject private var dropped = Dropped.shared

    private var onHome: Bool { HomeMenu.shows(flow: flow, home: home) }
    private var scale: CGFloat { textSize.step.scale }
    private var hearing: Bool { speaker.speakingId == ReadingPace.sampleId }

    /// (stage 4b, cold review M6) This window, held by reference, so that
    /// what closes is Settings itself and never whichever window is key.
    @State private var mine = SettingsWindowBox()

    /// Closes this window and does the thing in the main one, which is where
    /// every one of these takes the owner.
    private func then(_ act: @escaping () -> Void) {
        let settings = mine.window
        settings?.close()
        act()
        NSApp.windows.first { $0 !== settings && $0.isVisible && $0.canBecomeMain }?.makeKeyAndOrderFront(nil)
    }

    /// A button whose words grow with the text size, as the rows' words do (a
    /// button in a form keeps the system's size unless told).
    /// (stage 4c, screens M13) Plain buttons in the system's neutral look, not
    /// blue words that read as links in dark mode; the one filled button wears
    /// the main window's fill.
    @ViewBuilder private func button(_ title: String, prominent: Bool = false, _ action: @escaping () -> Void) -> some View {
        let b = Button(action: action) { Text(title).font(.system(size: (13 * scale).rounded())) }
        if prominent { b.buttonStyle(.borderedProminent).tint(Theme.mainFill) } else { b.buttonStyle(.bordered).tint(Color.primary) }
    }

    private func note(_ words: String) -> some View {
        Text(words)
            .font(.system(size: (12 * scale).rounded()))
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
    }

    /// A row: what it is, and what it is set to under it, with its control at
    /// the other end, as System Settings lays its rows out.
    private func row<Control: View>(_ title: String, value: String?, valueId: String? = nil,
                                    @ViewBuilder control: () -> Control) -> some View {
        LabeledContent {
            control()
        } label: {
            Text(title)
            if let value {
                Text(value).accessibilityIdentifier(valueId ?? "")
            }
        }
    }

    private var stepIndex: Binding<Double> {
        Binding(get: { Double(textSize.step.rawValue) },
                set: { v in
                    if let s = TextSize.Step(rawValue: Int(v.rounded())), s != textSize.step { textSize.step = s }
                })
    }

    var body: some View {
        Form {
            Section(SettingsScreen.sections[0]) {
                row("Assistant", value: home.assistant.name, valueId: "assistant-now") {
                    button(SettingsScreen.changeAssistantTitle) {
                        then { flow.beginUpdate(changingAssistant: true) }
                    }
                    .disabled(!onHome || !home.canChangeAssistant)
                    .accessibilityIdentifier("change-assistant")
                }
                if home.wikiIsNewerThanApp { note(HomeScreen.changeNeedsNewest) }
                // (stage 4b, cold review M9) Why it is greyed, when it is.
                else if onHome && !home.canChangeAssistant { note(SettingsScreen.waitsForAdding) }
                // For an owner who uses ChatGPT, a way to put the guard to the test.
                if home.assistant.wantsChatGPT {
                    row("The safety guard", value: "See it stop ChatGPT changing what it should not") {
                        button(SettingsScreen.testGuardTitle) { then { home.trustOpen = true } }
                            .disabled(!onHome)
                            .accessibilityIdentifier("prove-guard")
                    }
                }
            }
            Section(SettingsScreen.sections[1]) {
                // (next release) Greyed while Moblee is busy with the wiki or
                // something is being added.
                // (stage 4c, dark review M10) The name held in its own order, as
                // the title bar holds it, so a right-to-left Mac draws it the same.
                row("Wiki", value: home.titleName.map(OwnWords.folderAlone) ?? "None yet", valueId: "wiki-now") {
                    button(HomeMenu.useOtherWikiTitle) { then { flow.beginAdopt(from: .menu) } }
                        .disabled(!onHome || !flow.canBeginAdopt)
                        .accessibilityIdentifier(HomeMenu.useOtherWikiId)
                }
                if !onHome { note(SettingsScreen.fromHome(testsGuard: home.assistant.wantsChatGPT)) }
                else if !flow.canBeginAdopt { note(SettingsScreen.waitsForWork) }
            }
            Section(SettingsScreen.sections[2]) {
                // (v0.15.0) A newer Moblee published. Update hands over to the
                // updater, which shows what is new; Skip this version means it
                // is not offered again. Never over an update this app can make.
                if home.newerReleaseOffered, let v = home.newerRelease {
                    row(HomeMenu.newerReleaseSaid(v), value: nil) {
                        HStack {
                            button(SettingsScreen.skipTitle) { home.setAsideNewerRelease() }
                                .accessibilityLabel("Skip Moblee \(v), and do not offer it again")
                                .accessibilityIdentifier("newer-not-now")
                            button(SettingsScreen.updateTitle, prominent: true) { then { HomeScreen.updateMoblee() } }
                                .accessibilityLabel("Update Moblee to \(v)")
                                .accessibilityIdentifier("download-newer")
                        }
                    }
                    note(SettingsScreen.skipSaid)
                }
                row("This Moblee", value: SettingsScreen.appVersion, valueId: "app-version") {
                    button(SettingsScreen.checkTitle) { then { Updater.shared.checkForUpdates() } }
                        .accessibilityIdentifier("check-for-updates")
                }
            }
            Section(SettingsScreen.sections[3]) {
                LabeledContent("Size of the words", value: textSize.step.name)
                Slider(value: stepIndex, in: 0...Double(TextSize.Step.allCases.count - 1), step: 1) {
                    Text("Text size")
                } minimumValueLabel: {
                    Text("A").font(.system(size: 12)).accessibilityHidden(true)
                } maximumValueLabel: {
                    Text("A").font(.system(size: 22, weight: .semibold)).accessibilityHidden(true)
                }
                .labelsHidden()
                .accessibilityLabel("Text size")
                .accessibilityValue(textSize.step.name)
                .accessibilityIdentifier("text-size-setting")
                // The line at the size chosen: the home screen's own sentence,
                // so the owner sees what they will get.
                Text(SettingsScreen.textSample)
                    .font(.system(size: (Words.headline.points * scale * 0.75).rounded(), weight: .bold))
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("text-size-sample")
                note(SettingsScreen.textSizeSaid)
            }
            Section(SettingsScreen.sections[4]) {
                // (stage 4) Three buttons side by side in place of the system's
                // segmented control, whose words stay at 13 points whatever the
                // text size: these grow with the rest of the form.
                LabeledContent {
                    PaceChoice(pace: $pace.pace, scale: scale)
                } label: {
                    Text("How fast it reads")
                }
                row("Hear it at that speed", value: nil) {
                    Button {
                        Speaker.shared.toggle(ReadingPace.sampleId, Speech(ReadingPace.sample))
                    } label: {
                        Label(hearing ? "Stop" : "Hear it", systemImage: hearing ? "stop.fill" : "speaker.wave.2")
                            .font(.system(size: (13 * scale).rounded()))
                    }
                    .buttonStyle(.bordered).tint(Color.primary)
                    .accessibilityIdentifier(ReadingPace.sampleId)
                }
                note(SettingsScreen.readToMeSaid)
            }
        }
        .formStyle(.grouped)
        .font(.system(size: (13 * scale).rounded()))
        .controlSize(scale >= 1.5 ? .large : .regular)
        .frame(width: (520 * min(scale, 1.4)).rounded())
        // (stage 4) As tall as the form when the screen has the room, and
        // never taller than the screen: past that the form scrolls inside the
        // window. It was about 780 points at normal text, which a 13-inch
        // screen, less its menu bar and Dock, cannot show.
        .frame(minHeight: 320, maxHeight: SettingsScreen.tallest())
        // (stage 4c, screens M13) The main window's fill, deeper in dark mode,
        // so a filled button's white words reach 4.5:1 here too.
        .tint(Theme.mainFill)
        .mirrorIfAsked()
        // Leaving Settings stops the sample reading.
        .onDisappear { if speaker.speakingId == ReadingPace.sampleId { speaker.stop() } }
        .background(SettingsWindowFinder(box: mine))
    }
}

/// (stage 4b) Where the Settings window is kept, once it is known.
final class SettingsWindowBox { weak var window: NSWindow? }

/// Finds the window its view is in, and keeps it in the box.
struct SettingsWindowFinder: NSViewRepresentable {
    let box: SettingsWindowBox
    func makeNSView(context: Context) -> Finder {
        let v = Finder()
        v.box = box
        return v
    }
    func updateNSView(_ view: Finder, context: Context) { view.box = box }
    final class Finder: NSView {
        var box: SettingsWindowBox?
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            if let window { box?.window = window }
        }
    }
}
