import SwiftUI
import AppKit

// (0.18.0, the Mac redesign) The parts every rebuilt screen is made of: how big
// the words are, the three kinds of button, the one read-aloud, the toolbar's
// controls and the frame a screen sits in. Moblee wears the Mac's own parts and
// draws only what is its own: the sentence, the picture and the cards.

// MARK: - How big the words are

/// The size the owner reads at, carried down through the screens rather than
/// read from a global, so that a view cannot forget to follow it: every word on
/// a rebuilt screen is drawn through `.words(_:)`, which reads it from here.
private struct TextScaleKey: EnvironmentKey { static let defaultValue: CGFloat = 1 }

extension EnvironmentValues {
    var textScale: CGFloat {
        get { self[TextScaleKey.self] }
        set { self[TextScaleKey.self] = newValue }
    }
}

/// The handful of named sizes a rebuilt screen uses, in SF Pro as a Mac app is,
/// with bold kept for the sentence and the cards' titles. Sizes are Moblee's
/// own, larger than the system's: macOS gives an app no text-size setting to
/// follow, and these owners need the words bigger than a Mac's 13 points.
enum Words {
    case headline, lead, title, body, small, label, button, mainButton

    var points: CGFloat {
        switch self {
        case .headline: return 26
        case .lead: return 17
        case .title: return 17
        case .body: return 15
        case .small: return 13
        case .label: return 17
        case .button: return 17
        case .mainButton: return 17
        }
    }

    var weight: Font.Weight {
        switch self {
        case .headline, .title: return .bold
        case .label, .mainButton: return .semibold
        default: return .regular
        }
    }
}

private struct WordsModifier: ViewModifier {
    let style: Words
    @Environment(\.textScale) private var scale
    func body(content: Content) -> some View {
        content.font(.system(size: (style.points * scale).rounded(), weight: style.weight))
    }
}

extension View {
    /// Draws the words at one of Moblee's named sizes, at the size the owner
    /// reads at. The only way a rebuilt screen sets a font.
    func words(_ style: Words) -> some View { modifier(WordsModifier(style: style)) }
}

/// The room between things: the gaps and margins grow with the words, but at
/// under half their rate, so that at the biggest size the words get the room
/// rather than the spaces between them (drawing A-10: the whole home screen in
/// a window of 860 by 700).
enum Room {
    static func of(_ points: CGFloat, _ scale: CGFloat) -> CGFloat {
        (points * (1 + (scale - 1) * 0.4)).rounded()
    }
}

// MARK: - The three kinds of button

/// Three kinds and nothing else (the rule of three, review 1). **Main**: filled
/// with Moblee's blue, one on a screen, pressed by Return. **Secondary**: a real
/// alternative, or the action on one card. **Quiet**: a way out, plain words,
/// pressed by Escape only where it simply closes (`EscapeRule`). Built on the
/// system's own styles, so
/// each macOS draws them its own way: glass on 26 and later, the bordered
/// styles before.
///
/// **One main button on a screen, with one exception.** A list page, where
/// every row ends in its own Add (Add more's pages, drawing A-04), has no main
/// button at all: a list has no single next step, and making one row's Add the
/// main one would say that row is the thing to do. That is the only page
/// allowed none. A screen with buttons has exactly one main button; a screen
/// with no button at all (work in progress, the test running) has none
/// because it has none of any kind. `MainButtonRule` is the rule as code, and
/// the logic checks and the walk both count against it.
enum ButtonKind { case main, secondary, quiet }

/// (stage 4) How many main buttons a page may have.
enum MainButtonRule {
    /// An ordinary screen, which has one next step; a list page of rows that
    /// each carry their own button, which has none (the one exception).
    enum Page { case screen, list }

    static func allowed(_ page: Page) -> ClosedRange<Int> {
        switch page {
        case .screen: return 1...1
        case .list: return 0...0
        }
    }

    /// Whether a page holds to the rule. A screen showing no button of any
    /// kind (work in progress) has nothing to press, so the rule does not ask
    /// it for a main one.
    static func holds(main: Int, buttons: Int, on page: Page) -> Bool {
        if page == .screen && buttons == 0 { return main == 0 }
        return allowed(page).contains(main)
    }
}

/// (stage 4b) Which quiet button Escape presses: `MainButtonRule`'s sibling,
/// and the old rule of v0.9.4 (`QuietWords`) brought back in a wider form.
/// Until 0.18.0 Escape pressed only "Not now"; 0.18.0's first build gave it
/// every quiet button, whatever the button did, and so a reflex Escape on the
/// Trust screen put off switching the safety guard on, and on an unfinished
/// adoption wrote a lasting set-aside mark (cold review H1, 1 December 2026).
///
/// **Escape presses only a quiet button that simply closes or cancels, with
/// no lasting effect.** A screen says so of its quiet button with `closes:`.
/// A quiet button that puts off a safety step (Trust's Not now), writes a
/// lasting mark ("Make a new wiki" on an unfinished adoption) or opens
/// something ("I can't see Code") takes no Escape, and on such a screen
/// Escape does nothing.
enum EscapeRule {
    /// The words a button carrying any of these effects wears, which may
    /// never be on Escape whatever a screen says.
    static let never: Set<String> = ["Later", "Make a new wiki", "I can't see Code"]

    static func shortcut(_ kind: ButtonKind, closes: Bool, title: String = "") -> KeyboardShortcut? {
        switch kind {
        case .main: return .defaultAction
        case .quiet: return closes && !never.contains(title) ? .cancelAction : nil
        case .secondary: return nil
        }
    }
}

/// (stage 4b) Return is held off for a moment after what it would press has
/// just appeared in place of something else: an add panel turning from Before
/// to Your turn, or the hand-over guide jumping to its last step by itself.
/// A key held down, or pressed twice, must not carry through into the next
/// stage's button (cold review M4 and M5).
private struct ReturnHeldKey: EnvironmentKey { static let defaultValue = false }

extension EnvironmentValues {
    var returnHeld: Bool {
        get { self[ReturnHeldKey.self] }
        set { self[ReturnHeldKey.self] = newValue }
    }
}

struct MobleeButton: View {
    let title: String
    var symbol: String? = nil
    var trailingSymbol: String? = nil
    let kind: ButtonKind
    /// The name the keyboard ring, the screen reader's walk and a test find it by.
    let id: String
    var enabled: Bool = true
    /// Fills the width it is given (a card's own button).
    var wide: Bool = false
    var minWidth: CGFloat = 0
    /// Whether Tab stops on it. Every button but the main one does; the main
    /// one is pressed by Return from anywhere, as before.
    var onTabRound: Bool? = nil
    /// (stage 4b) A quiet button that only closes or cancels: Escape presses
    /// it. See `EscapeRule`.
    var closes: Bool = false
    /// (stage 4b) What Return does, where it is not what a click does: the
    /// home screen's top card, whose click adds a small item at once, while
    /// Return only opens its Before panel. Nil: Return presses the button.
    var returnAction: (() -> Void)? = nil
    let action: () -> Void

    @Environment(\.textScale) private var scale
    @Environment(\.stillPicture) private var still
    @Environment(\.returnHeld) private var held

    /// Return presses the main button; Escape presses a quiet one only where
    /// `EscapeRule` allows. Until 0.18.0 Escape was tied to the words "Not now".
    static func shortcut(_ kind: ButtonKind, closes: Bool = false, title: String = "") -> KeyboardShortcut? {
        EscapeRule.shortcut(kind, closes: closes, title: title)
    }
    private var shortcut: KeyboardShortcut? {
        if kind == .main && (held || returnAction != nil) { return nil }
        return Self.shortcut(kind, closes: closes, title: title)
    }

    /// The main button's fill: Moblee's blue, deeper in dark mode so that its
    /// white words can be read, and a neutral grey when it cannot be pressed.
    private var tint: Color? {
        switch kind {
        case .secondary: return nil
        case .main: return enabled ? Theme.mainFill : Theme.mainFillOff
        case .quiet: return Theme.blue
        }
    }

    private var label: some View {
        HStack(spacing: (7 * scale).rounded()) {
            if let symbol { Image(systemName: symbol).accessibilityHidden(true) }
            Text(title)
            if let trailingSymbol { Image(systemName: trailingSymbol).accessibilityHidden(true) }
        }
        .words(kind == .main ? .mainButton : .button)
        // (stage 4c, screens M6) A card's button, which fills the card, wraps
        // to a second line rather than cut its words with an ellipsis.
        .lineLimit(wide ? 2 : 1)
        .multilineTextAlignment(.center)
        .fixedSize(horizontal: !wide, vertical: wide)
        .frame(minWidth: minWidth * scale, maxWidth: wide ? .infinity : nil)
        .padding(.horizontal, Room.of(6, scale))
        // A little taller than the system's extra-large, which is 36 points
        // with a 13-point label: these are the targets an owner aims at.
        .padding(.vertical, kind == .quiet ? 0 : Room.of(5, scale))
    }

    var body: some View {
        let button = styled(Button(action: action) { label })
            .controlSize(.extraLarge)
            .buttonBorderShape(.capsule)
            // The blue is the main button's alone (and the quiet one's words);
            // a secondary button wears the system's neutral grey.
            .tint(tint)
            .disabled(!enabled)
            // Not in a picture file: a window's default button is drawn white
            // in a window that is not really the active one, which the picture's
            // window never is, and the picture has no keyboard to press it.
            .keyboardShortcut(enabled && !still ? shortcut : nil)
            .help(title)
            // In a picture file, drawn as in the window in use (see
            // `Snapshots.draw`); said here too because a scrolling area reads
            // the window's real state afresh.
            .modifier(DrawnActive(on: still))
            // (stage 4b) Return's own action, where it differs from a click.
            .background {
                if let returnAction, enabled, !still, !held {
                    Button("", action: returnAction)
                        .keyboardShortcut(.defaultAction)
                        .frame(width: 0, height: 0).opacity(0)
                        .accessibilityHidden(true)
                }
            }
        if onTabRound ?? (kind != .main) {
            button.keyboardReachable(id, corner: 24 * scale, press: enabled ? action : nil,
                                     systemButton: true)
        } else {
            button.accessibilityIdentifier(id).background(DrawnAt(id: id))
        }
    }

    /// Glass is drawn by the window server, and a picture file taken without
    /// the Screen Recording permission cannot hold it (it comes out as bare
    /// words), so a picture file draws the same button in the system's own
    /// style from before glass: the same shape, size and words.
    private var glass: Bool {
        if #available(macOS 26.0, *) { return !still }
        return false
    }

    @ViewBuilder private func styled(_ button: some View) -> some View {
        switch kind {
        case .main:
            if #available(macOS 26.0, *), glass { button.buttonStyle(.glassProminent) } else { button.buttonStyle(.borderedProminent) }
        case .secondary:
            if #available(macOS 26.0, *), glass { button.buttonStyle(.glass) } else { button.buttonStyle(.bordered) }
        case .quiet:
            button.buttonStyle(.borderless)
        }
    }
}

struct DrawnActive: ViewModifier {
    let on: Bool
    func body(content: Content) -> some View {
        if on {
            if #available(macOS 15.0, *) {
                content.environment(\.controlActiveState, .key).environment(\.appearsActive, true)
            } else {
                content.environment(\.controlActiveState, .key)
            }
        } else {
            content
        }
    }
}

/// The way back, at the leading end of the toolbar, where a Mac puts it. The
/// symbol is the system's "backward" chevron, which turns round by itself when
/// the layout is mirrored.
/// (stage 4b) Command-[ presses it, as in Safari and Finder, so that it can
/// be reached without Full Keyboard Access (cold review M11).
struct BackButton: View {
    static let shortcut = KeyboardShortcut("[", modifiers: .command)
    let action: () -> Void
    var body: some View {
        Button(action: action) { Label("Back", systemImage: "chevron.backward") }
            .keyboardShortcut(Self.shortcut)
            .help("Back (⌘[)")
            .accessibilityIdentifier("back")
    }
}

// MARK: - Read to me

/// What the toolbar's Read to me reads: the screen in front of the owner says
/// it, through this preference, and the window keeps the latest.
struct ScreenSpeechKey: PreferenceKey {
    static let defaultValue: Speech? = nil
    static func reduce(value: inout Speech?, nextValue: () -> Speech?) {
        if let next = nextValue() { value = next }
    }
}

/// The one read-aloud for the whole window, in the toolbar and in the View
/// menu, reading whichever screen is showing.
@MainActor
final class ScreenReader: ObservableObject {
    static let shared = ScreenReader()
    /// The name the read-aloud has always been found by.
    static let id = "read-aloud"
    @Published var speech = Speech(pieces: [])

    func toggle() { Speaker.shared.toggle(Self.id, speech) }
}

struct ReadToMeButton: View {
    @ObservedObject private var speaker = Speaker.shared
    @ObservedObject private var reader = ScreenReader.shared

    private var speaking: Bool { speaker.speakingId == ScreenReader.id }

    var body: some View {
        Button(action: { reader.toggle() }) {
            Label(speaking ? "Stop reading" : "Read to me",
                  systemImage: speaking ? "stop.fill" : "speaker.wave.2")
                .labelStyle(.titleAndIcon)
        }
        .disabled(reader.speech.isEmpty)
        .help(speaking ? "Stop reading" : "Read the whole screen aloud")
        .accessibilityIdentifier(ScreenReader.id)
    }
}

/// (stage 2, adding) Read to me on a sheet. A sheet covers the window's
/// toolbar, so the panel carries its own, in its top corner as drawing A-05
/// has it: still one read-aloud for what is in front of the owner, reading the
/// whole of it.
struct ReadAloudCorner: View {
    let id: String
    let speech: Speech
    @ObservedObject private var speaker = Speaker.shared
    @Environment(\.textScale) private var scale

    private var speaking: Bool { speaker.speakingId == id }

    var body: some View {
        Button(action: { speaker.toggle(id, speech) }) {
            Image(systemName: speaking ? "stop.fill" : "speaker.wave.2")
                .font(.system(size: (15 * scale).rounded()))
                .frame(width: 24 * scale, height: 24 * scale)
        }
        .buttonStyle(.bordered)
        .buttonBorderShape(.circle)
        .controlSize(.large)
        .help(speaking ? "Stop reading" : "Read to me")
        .accessibilityLabel(speaking ? "Stop reading" : "Read to me")
        .accessibilityIdentifier(id)
    }
}

// MARK: - Text size in the toolbar

/// A smaller and a bigger control side by side, as Safari and Books have, and
/// the same two in the View menu on Command-minus and Command-plus. Each moves
/// one of five steps and stops at the end.
struct TextSizeControl: View {
    @ObservedObject private var textSize = TextSize.shared

    var body: some View {
        ControlGroup {
            Button(action: { textSize.smaller() }) {
                Label("Smaller text", systemImage: "textformat.size.smaller")
            }
            .disabled(textSize.step.down == nil)
            .help("Smaller text")
            .accessibilityIdentifier("text-smaller")
            Button(action: { textSize.bigger() }) {
                Label("Bigger text", systemImage: "textformat.size.larger")
            }
            .disabled(textSize.step.up == nil)
            .help("Bigger text")
            .accessibilityIdentifier("bigger-text")
        }
        .accessibilityLabel("Text size")
        .accessibilityValue(textSize.step.name)
    }
}

// MARK: - The frame a rebuilt screen sits in

/// One button along the foot of a screen.
struct ScreenButton: Identifiable {
    let id: String
    let title: String
    var symbol: String? = nil
    var trailingSymbol: String? = nil
    let kind: ButtonKind
    var enabled: Bool = true
    /// (stage 4b) A quiet button that only closes or cancels: Escape presses
    /// it. See `EscapeRule`.
    var closes: Bool = false
    let action: () -> Void
}

/// How wide the screen is, for a layout that changes shape when the words grow
/// (the home screen's cards turn into rows).
private struct ScreenWidthKey: EnvironmentKey { static let defaultValue: CGFloat = 720 }

extension EnvironmentValues {
    var screenWidth: CGFloat {
        get { self[ScreenWidthKey.self] }
        set { self[ScreenWidthKey.self] = newValue }
    }
}

/// The sentence, then the picture or the cards, then the buttons, on the plain
/// window. The sentence is never shrunk to fit: when the words outgrow the
/// window, the screen scrolls instead.
struct MacScreen<Content: View>: View {
    let headline: String
    var lead: String? = nil
    var subline: AnyView? = nil
    /// Everything Read to me says on this screen, in order.
    let speech: Speech
    /// Along the foot, in reading order: the quiet way out first, then the
    /// alternatives, then the main button at the end.
    var buttons: [ScreenButton] = []
    /// (stage 4) The sentence and the buttons stay where they are and only
    /// what is between them scrolls, for a screen whose middle can outgrow
    /// the window at the largest text (the Trust screen's five steps), so
    /// that the way on is never below the fold.
    var pinnedButtons = false
    /// (stage 4c) Whether the window grows to hold the whole screen at the
    /// normal size (`RootContent.withScreen`). The screens whose middle can
    /// outgrow it ask; the welcome and home keep drawing A-10's window.
    var growsWindow = false
    @ViewBuilder let content: () -> Content

    @Environment(\.textScale) private var scale
    @ObservedObject private var speaker = Speaker.shared

    private var sentenceBlock: some View {
        VStack(spacing: Room.of(6, scale)) {
            Text(headline)
                .words(.headline)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("headline")
            if let lead {
                Text(lead)
                    .words(.lead)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let subline { subline.padding(.top, Room.of(4, scale)) }
        }
        .frame(maxWidth: 660 * scale)
        .padding(.horizontal, 28)
        .padding(.top, Room.of(12, scale))
    }

    private var buttonRow: some View {
        ButtonRow(buttons: buttons)
            .padding(.horizontal, 28)
            .padding(.bottom, Room.of(16, scale))
    }

    var body: some View {
        Group {
            if pinnedButtons { pinned } else { scrolling }
        }
        .preference(key: ScreenSpeechKey.self, value: speech)
        // Leaving a screen stops it reading (as `ScreenFrame` does).
        .onDisappear { speaker.stop() }
    }

    /// (stage 4b, screens H2 and dark review M12) The sentence and the middle
    /// scroll together, and the buttons stay pinned at the foot, so the main
    /// action never scrolls out of sight and is never sliced by the window's
    /// edge (07c and the home screen with its two lines both lost the foot of
    /// their buttons). Where it all fits, it sits as before: the sentence at
    /// the top, the middle centred, the buttons at the foot.
    private var scrolling: some View {
        GeometryReader { room in
            VStack(spacing: 0) {
                GeometryReader { middle in
                  // (0.18.0 review) The "more below" mark has a line of its
                  // own under the scrolling part, kept while the screen
                  // scrolls at all, so it never covers words.
                  let reserve = sentenceNeeds + Room.of(8, scale) + contentNeeds
                      + Room.of(buttons.isEmpty ? 8 : 14, scale) > middle.size.height + 1
                  let seen = middle.size.height - (reserve ? MoreBelow.room(scale) : 0)
                  VStack(spacing: 0) {
                    ScrollView(.vertical) {
                        VStack(spacing: 0) {
                            sentenceBlock.measuredHeight { sentenceNeeds = $0; tellTheWindow() }
                            Spacer(minLength: Room.of(8, scale))
                            content()
                                .environment(\.screenWidth, room.size.width)
                                .measuredHeight { contentNeeds = $0; tellTheWindow() }
                            Spacer(minLength: Room.of(buttons.isEmpty ? 8 : 14, scale))
                        }
                        // (stage 4c) Where the foot is now, for the "more
                        // below" mark. What the screen needs is measured
                        // piece by piece above: this whole is given the room's
                        // height, so its own size would follow the window.
                        .frame(maxWidth: .infinity, minHeight: seen)
                        .background(GeometryReader { g in
                            Color.clear
                                .onAppear { footAt = g.frame(in: .named(scrollSpace)).maxY }
                                .onChange(of: g.frame(in: .named(scrollSpace)).maxY) { _, y in footAt = y }
                        })
                    }
                    .coordinateSpace(name: scrollSpace)
                    .scrollBounceBehavior(.basedOnSize)
                    .frame(height: seen)
                    .overlay(alignment: .bottom) {
                        if !buttons.isEmpty {
                            LinearGradient(colors: [Color(nsColor: .windowBackgroundColor).opacity(0),
                                                    Color(nsColor: .windowBackgroundColor)],
                                           startPoint: .top, endPoint: .bottom)
                                .frame(height: Room.of(14, scale))
                                .allowsHitTesting(false)
                                .accessibilityHidden(true)
                        }
                    }
                    if reserve { MoreBelow(shown: footAt > seen + 6) }
                  }
                }
                if !buttons.isEmpty {
                    buttonRow.padding(.top, Room.of(4, scale))
                        .measuredHeight { buttonsNeed = $0; tellTheWindow() }
                }
            }
            .frame(width: room.size.width, height: room.size.height)
        }
        .onAppear { if buttons.isEmpty { buttonsNeed = 0 } }
        .onDisappear { WindowShape.shared.screenGone(measureId) }
    }

    /// (stage 4c) The sentence, the middle and the buttons, each measured at
    /// its own size, and their sum, with the least room between them, given
    /// to the window.
    @State private var sentenceNeeds: CGFloat = 0
    @State private var contentNeeds: CGFloat = 0
    @State private var buttonsNeed: CGFloat = 0
    @State private var footAt: CGFloat = 0
    @State private var measureId = UUID()
    private let scrollSpace = "macscreen-middle"

    private func tellTheWindow() {
        guard growsWindow, sentenceNeeds > 0 else { return }
        let between = Room.of(8, scale) + Room.of(buttons.isEmpty ? 8 : 14, scale)
        WindowShape.shared.screen(measureId, needs: sentenceNeeds + contentNeeds + between + buttonsNeed)
    }

    private var pinned: some View {
        GeometryReader { room in
            VStack(spacing: 0) {
                sentenceBlock
                    .measuredHeight { sentenceNeeds = $0; tellTheWindowPinned() }
                // The middle, centred in the room it has when it fits, and
                // scrolling in that room when it does not.
                GeometryReader { middle in
                  // (0.18.0 review) The "more below" mark on a line of its own.
                  let reserve = Room.of(8, scale) + contentNeeds + Room.of(28, scale) > middle.size.height + 1
                  let seen = middle.size.height - (reserve ? MoreBelow.room(scale) : 0)
                  VStack(spacing: 0) {
                    ScrollView(.vertical) {
                        VStack(spacing: 0) {
                            Spacer(minLength: Room.of(8, scale))
                            content()
                                .environment(\.screenWidth, room.size.width)
                                .measuredHeight { contentNeeds = $0; tellTheWindowPinned() }
                            // (stage 4b) A whole line's room under the last
                            // words, so the last note is never half under the
                            // buttons (dark review H3).
                            Spacer(minLength: Room.of(28, scale))
                        }
                        .frame(maxWidth: .infinity, minHeight: seen)
                        .background(GeometryReader { g in
                            Color.clear
                                .onAppear { footAt = g.frame(in: .named(scrollSpace)).maxY }
                                .onChange(of: g.frame(in: .named(scrollSpace)).maxY) { _, y in footAt = y }
                        })
                    }
                    .coordinateSpace(name: scrollSpace)
                    .scrollBounceBehavior(.basedOnSize)
                    .frame(height: seen)
                    // And a short fade at the foot of the middle, the sign
                    // that more is below when it scrolls.
                    .overlay(alignment: .bottom) {
                        LinearGradient(colors: [Color(nsColor: .windowBackgroundColor).opacity(0),
                                                Color(nsColor: .windowBackgroundColor)],
                                       startPoint: .top, endPoint: .bottom)
                            .frame(height: Room.of(18, scale))
                            .allowsHitTesting(false)
                            .accessibilityHidden(true)
                    }
                    if reserve { MoreBelow(shown: footAt > seen + 6) }
                  }
                }
                if !buttons.isEmpty {
                    buttonRow.padding(.top, Room.of(6, scale))
                        .measuredHeight { buttonsNeed = $0; tellTheWindowPinned() }
                }
            }
            .frame(width: room.size.width, height: room.size.height)
        }
        .onDisappear { WindowShape.shared.screenGone(measureId) }
    }

    private func tellTheWindowPinned() {
        guard growsWindow, contentNeeds > 0, sentenceNeeds > 0 else { return }
        WindowShape.shared.screen(measureId, needs: sentenceNeeds + Room.of(8, scale) + contentNeeds + Room.of(28, scale) + buttonsNeed)
    }
}

extension View {
    /// (stage 4c) Tells `then` this view's height, now and whenever it changes.
    func measuredHeight(_ then: @escaping (CGFloat) -> Void) -> some View {
        background(GeometryReader { g in
            Color.clear
                .onAppear { then(g.size.height) }
                .onChange(of: g.size.height) { _, h in then(h) }
        })
    }
}

/// (stage 4c, screens L2 and M11) The sign that more is below, where a
/// screen's middle scrolls and its foot is not in view: a small chevron at
/// the foot of the scrolling part, above the fade, gone once the foot is
/// reached. A fade alone was too faint a cue, and it could cut a line in two.
///
/// (0.18.0 review) On a line of its own under the scrolling part, which the
/// screen keeps for it while it scrolls at all, so it never covers words (on
/// 19a and 19e it sat over the last line). Plain grey words and an arrow, with
/// no pill or shadow, so it does not look like a button to press.
struct MoreBelow: View {
    let shown: Bool
    @Environment(\.textScale) private var scale
    static let words = "Scroll for more"
    static func room(_ scale: CGFloat) -> CGFloat { Room.of(24, scale) }
    var body: some View {
        HStack(spacing: Room.of(5, scale)) {
            Image(systemName: "arrow.down")
                .font(.system(size: 11 * scale, weight: .semibold))
            Text(Self.words)
                .font(.system(size: 12 * scale))
        }
        .foregroundStyle(.secondary)
        .opacity(shown ? 1 : 0)
        .frame(maxWidth: .infinity)
        .frame(height: Self.room(scale))
        .allowsHitTesting(false)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("More below")
        .accessibilityHidden(!shown)
    }
}

/// The buttons along the foot, side by side, or one above another when the
/// words have grown too wide for one row.
struct ButtonRow: View {
    let buttons: [ScreenButton]
    @Environment(\.textScale) private var scale

    private func one(_ b: ScreenButton, wide: Bool) -> some View {
        MobleeButton(title: b.title, symbol: b.symbol, trailingSymbol: b.trailingSymbol, kind: b.kind,
                     id: b.id, enabled: b.enabled, wide: wide,
                     minWidth: b.kind == .main ? 150 : (b.kind == .secondary ? 110 : 0),
                     closes: b.closes, action: b.action)
    }

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Room.of(14, scale)) {
                ForEach(buttons) { one($0, wide: false) }
            }
            VStack(spacing: Room.of(10, scale)) {
                // The main button first when stacked, where the eye lands.
                ForEach(buttons.reversed()) { one($0, wide: true) }
            }
            .frame(maxWidth: 420 * scale)
        }
    }
}

/// A card on the window: Moblee's own, for content that is a card (the home
/// screen's suggestions, the page in the welcome picture). Never glass, which
/// Apple keeps for controls.
struct ContentCard: View {
    var corner: CGFloat = 12
    var outlined = false
    @Environment(\.textScale) private var scale
    var body: some View {
        RoundedRectangle(cornerRadius: corner, style: .continuous)
            .fill(Theme.card)
            .overlay(RoundedRectangle(cornerRadius: corner, style: .continuous)
                .strokeBorder(outlined ? Theme.blue : Color.primary.opacity(0.11), lineWidth: outlined ? 3 : 1))
            // macOS 27's window is near-white in light mode, so a card is told
            // from it by its edge and a soft shadow.
            .shadow(color: .black.opacity(0.07), radius: 6, y: 2)
    }
}

/// A symbol in a soft rounded square of Moblee's blue: the picture on a card.
struct SymbolTile: View {
    let symbol: String
    var colour: Color = Theme.blue
    var size: CGFloat = 40
    @Environment(\.textScale) private var scale
    var body: some View {
        RoundedRectangle(cornerRadius: (size * 0.25) * scale, style: .continuous)
            .fill(colour.opacity(0.13))
            .frame(width: size * scale, height: size * scale)
            .overlay(Image(systemName: symbol)
                .font(.system(size: (size * 0.48 * scale).rounded(), weight: .regular))
                .foregroundStyle(colour))
            .accessibilityHidden(true)
    }
}

/// A large symbol on its own, for a screen whose picture is one idea.
struct ScreenSymbol: View {
    let symbol: String
    var colour: Color = Theme.blue
    @Environment(\.textScale) private var scale
    var body: some View {
        Circle()
            .fill(colour.opacity(0.13))
            .frame(width: 120 * scale, height: 120 * scale)
            .overlay(Image(systemName: symbol)
                .font(.system(size: (52 * scale).rounded(), weight: .regular))
                .foregroundStyle(colour))
            .accessibilityHidden(true)
    }
}

// MARK: - Parts added in stage 2 (first run)

extension View {
    /// The way back, at the leading end of the toolbar, on a rebuilt screen
    /// that has one; nothing on a screen that has none (nil). Leaving by it
    /// stops Read to me, as every way off a screen does.
    func wayBack(_ action: (() -> Void)?) -> some View { modifier(WayBack(action: action)) }
}

struct WayBack: ViewModifier {
    let action: (() -> Void)?
    func body(content: Content) -> some View {
        content.toolbar {
            if let action {
                ToolbarItem(placement: .navigation) {
                    BackButton { Speaker.shared.stop(); action() }
                }
            }
        }
    }
}

/// One numbered line of a list of things to do, or of things made: the number
/// in Moblee's blue, the title in bold, a line under it, and a symbol at the
/// far end. A row of a list, never a card to press; read as one thing.
struct NumberedRow: View {
    let number: Int
    /// (stage 4c, screens L15) Drawn in place of the number where given:
    /// "1A" and "1B" for two ways of doing one step.
    var mark: String? = nil
    var symbol: String? = nil
    let title: String
    var detail: String = ""
    /// Outlined while Read to me is reading it.
    var reading = false
    @Environment(\.textScale) private var scale

    var body: some View {
        HStack(alignment: detail.isEmpty ? .center : .top, spacing: Room.of(14, scale)) {
            Text(mark ?? "\(number)")
                .words(.label)
                .foregroundStyle(.white)
                .frame(width: (30 * scale).rounded(), height: (30 * scale).rounded())
                .background(Circle().fill(Theme.mainFill))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Room.of(3, scale)) {
                Text(title).words(detail.isEmpty ? .body : .title).fixedSize(horizontal: false, vertical: true)
                if !detail.isEmpty {
                    Text(detail).words(.body).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 0)
            if let symbol { SymbolTile(symbol: symbol, size: 36) }
        }
        .padding(.vertical, Room.of(detail.isEmpty ? 5 : 10, scale))
        .padding(.horizontal, Room.of(14, scale))
        .background(RoundedRectangle(cornerRadius: 10, style: .continuous)
            .strokeBorder(Theme.blue, lineWidth: reading ? 3 : 0))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Step \(number). \(title)." + (detail.isEmpty ? "" : " \(detail)"))
    }
}

/// (stage 4b, dark review M3 and L13) A tick box that can be seen when empty
/// on a dark card (an outline at about half white), filled with the main
/// blue when ticked, and as big as the words beside it.
struct TickBoxStyle: ToggleStyle {
    @Environment(\.textScale) private var scale
    func makeBody(configuration: Configuration) -> some View {
        Button(action: { configuration.isOn.toggle() }) {
            HStack(alignment: .firstTextBaseline, spacing: Room.of(10, scale)) {
                Image(systemName: configuration.isOn ? "checkmark.square.fill" : "square")
                    .font(.system(size: (20 * scale).rounded(), weight: .medium))
                    .foregroundStyle(configuration.isOn ? Theme.mainFill : Color.primary.opacity(0.55))
                    .accessibilityHidden(true)
                configuration.label
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(configuration.isOn ? [.isSelected] : [])
        .accessibilityValue(configuration.isOn ? "on" : "off")
    }
}

/// Rows on one card, the way a grouped list sits on a Mac window.
struct RowList<Rows: View>: View {
    var width: CGFloat = 580
    @ViewBuilder let rows: () -> Rows
    @Environment(\.textScale) private var scale
    var body: some View {
        VStack(alignment: .leading, spacing: 0) { rows() }
            .padding(.vertical, Room.of(6, scale))
            .frame(maxWidth: width * scale, alignment: .leading)
            .background(ContentCard())
            .padding(.horizontal, 28)
    }
}

/// One small true line under a list: a symbol and the words beside it, in the
/// waiting colour where it warns (the paid plan) and grey where it only tells.
struct NoteLine: View {
    let symbol: String
    let words: String
    var warns = false
    @Environment(\.textScale) private var scale
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Room.of(8, scale)) {
            Image(systemName: symbol).accessibilityHidden(true)
            Text(words).fixedSize(horizontal: false, vertical: true)
        }
        .words(.body)
        .foregroundStyle(warns ? Theme.waitingText : Color.secondary)
        .frame(maxWidth: 580 * scale)
        .padding(.horizontal, 28)
        .accessibilityElement(children: .combine)
    }
}
