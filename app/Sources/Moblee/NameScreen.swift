import SwiftUI

/// The only typed question in the whole install. The question is the screen's
/// sentence, which sits directly above the box it is asking about.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign: the sentence on the plain
/// window, a real text box, the greeting under it, Next as the one main button
/// and the way back in the toolbar. The greeting's own speaker has gone; the
/// toolbar's Read to me reads the question, the greeting (the name in a voice
/// chosen for it) and the button.
struct NameScreen: View {
    @EnvironmentObject var flow: Flow
    @FocusState private var focused: Bool
    @Environment(\.textScale) private var scale

    /// The question of which assistant comes after this one, so the sentence
    /// names none, and reads the same for everyone.
    static let words = "What should your assistant call you?"
    static let next = "Next"
    /// The box, by the name the walk and the screen reader find it by.
    static let fieldId = "name-field"
    static let placeholder = "Your name"

    /// Everything Read to me says here, in order.
    static func speech(name: String) -> Speech {
        Speech(words) + greetingSpeech(name) + Speech("Buttons: \(next).")
    }

    static let typeToGoOn = "Type a name to go on."
    static let previewCaption = "Your assistant will greet you like this:"

    /// The controls on this screen: the box, then Next, which Return presses.
    static let ids = [fieldId, "main-button"]

    var body: some View {
        MacScreen(
            headline: Self.words,
            speech: Self.speech(name: flow.trimmedName),
            buttons: [
                ScreenButton(id: "main-button", title: Self.next, kind: .main,
                             enabled: !flow.trimmedName.isEmpty) { flow.next() },
            ]
        ) {
            VStack(spacing: Room.of(22, scale)) {
                // (v0.9.4) The words are in the middle, and the box is left to
                // macOS's own natural direction, which settles itself from what
                // has been typed: a name typed in Arabic reads right to left
                // inside the box, one typed in English left to right, whichever
                // way the app around it is laid out. Return is left to Next (the
                // window's default action), so it is handled once.
                TextField(Self.placeholder, text: $flow.ownerName)
                    .textFieldStyle(.plain)
                    .words(.headline)
                    .multilineTextAlignment(.center)
                    .padding(.vertical, Room.of(12, scale))
                    .padding(.horizontal, Room.of(14, scale))
                    .frame(maxWidth: 380 * scale)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Theme.card))
                    .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .strokeBorder(focused ? Theme.blue : Color.primary.opacity(0.18), lineWidth: focused ? 2 : 1))
                    .focused($focused)
                    .accessibilityLabel(Self.words)
                    .accessibilityIdentifier(Self.fieldId)
                    .padding(.horizontal, 28)
                // (0.18.0 review) Said to be a preview, and drawn as words in
                // quotation marks rather than a tinted pill, which looked like
                // a button to press.
                VStack(spacing: Room.of(4, scale)) {
                    Text(Self.previewCaption).words(.small).foregroundStyle(.secondary)
                    HStack(alignment: .center, spacing: Room.of(10, scale)) {
                        Image(systemName: "sparkles").words(.title).foregroundStyle(Theme.blue)
                            .accessibilityHidden(true)
                        // (v0.9.4) The name stands on its own inside the greeting,
                        // so that a name read right to left keeps the full stop
                        // after it rather than in front of it; see `OwnWords`.
                        Text("“" + Self.greeting(flow.trimmedName) + "”")
                            .words(.title)
                            .foregroundStyle(.secondary)
                            .animation(.easeOut(duration: 0.15), value: flow.trimmedName)
                    }
                }
                .accessibilityElement(children: .combine)
                .accessibilityIdentifier("greeting")
                // (stage 4b, screens M12) Why Next is grey, while it is.
                if flow.trimmedName.isEmpty {
                    Text(Self.typeToGoOn).words(.body).foregroundStyle(Theme.hintText)
                        .accessibilityIdentifier("why-next-is-grey")
                }
            }
        }
        .wayBack { flow.back() }
        .onAppear { focused = true }
    }

    /// The greeting as it is drawn, in one place, so that what is shown and what
    /// is read cannot drift apart. (v0.9.5)
    static func greeting(_ name: String) -> String {
        name.isEmpty ? "Hi…" : "Hi, \(OwnWords.standingAlone(name))."
    }

    /// The greeting read aloud: Moblee's word in Moblee's voice, the owner's name
    /// in one chosen for the name, and none of the invisible marks that let it
    /// stand on its own on the screen. (v0.9.5)
    static func greetingSpeech(_ name: String) -> Speech {
        name.isEmpty ? Speech("Hi") : Speech.sentence(greeting(name), theirs: name)
    }
}

/// Said before anything is made: exactly what Moblee is about to put on this
/// Mac, and where. A beginner is being asked to let an app from the internet
/// change Claude's settings; this is the plain statement that earns it.
///
/// (0.18.0, stage 2) Rebuilt: the three things as numbered rows of one list,
/// "Make my wiki" as the main button (the rename table: no "it"), and "Use my
/// wiki" beside it, as the alternative, where a wiki of that name is already
/// here. The four small speakers have gone to the toolbar's Read to me.
struct PromiseScreen: View {
    @EnvironmentObject var flow: Flow
    @Environment(\.textScale) private var scale

    static let make = "Make my wiki"
    static let finish = "Finish setting up"
    /// (stage 2) "Use the one I have" until now: one name for one route.
    /// (stage 4b) Screens review L4 asked for "Use the one I have" back; kept
    /// as the rename table has it, which retired that phrase.
    static let useTheOneIHave = WelcomeScreen.haveOne
    static let useId = "use-my-wiki"

    /// (next release) A name already taken is never numbered in silence: the
    /// line says the folder is there and what the new one will be called.
    static func takenLine(wanted: String, place: String) -> String? {
        guard wanted != place else { return nil }
        return "A folder called “\(OwnWords.asFinderShowsIt(wanted))” is already here, so the new one will be “\(OwnWords.asFinderShowsIt(place))”."
    }

    /// The folder of the wanted name, when it is a Moblee wiki the check-up's
    /// look found: then it can be used instead of making a second one.
    static func takenWiki(flow: Flow, place: String) -> URL? {
        guard flow.resumePlace == nil, flow.wikiName != place else { return nil }
        let wanted = flow.home.appendingPathComponent("Wiki", isDirectory: true)
            .appendingPathComponent(flow.wikiName, isDirectory: true)
        guard flow.adopt.found.contains(where: {
            URL(fileURLWithPath: $0.path).standardizedFileURL.path == wanted.standardizedFileURL.path
        }) else { return nil }
        return wanted
    }

    /// The three rows, in the words on the screen. The folder's name is laid
    /// out the way Finder will lay it out (no isolate of its own; see
    /// `OwnWords`), since it is the name the owner will look for there.
    /// (stage 4b, screens H9) The rows name what the build screen then ticks,
    /// in its words: the wiki with its tools and its history, the safety
    /// guard, and the skills; and each claim is exactly true.
    static func rows(place: String, words: Words) -> [(symbol: String, title: String, detail: String)] {
        [("folder.fill", "Your wiki",
          "A folder called “\(OwnWords.asFinderShowsIt(place))” inside “Wiki”, in your home folder, with its tools and its own history"),
         ("lock.shield.fill", "The safety guard", words.guardCard),
         ("graduationcap.fill", words.skillsTitle, words.skillsCard)]
    }

    /// The buttons, in reading order: Use my wiki where there is one to use,
    /// then the main button.
    static func buttonTitles(resuming: Bool, canUse: Bool) -> [String] {
        (canUse ? [useTheOneIHave] : []) + [resuming ? finish : make]
    }

    var body: some View {
        let place = flow.resumePlace ?? flow.chosenPlace ?? flow.freeLocation()
        let words = Self.words(for: flow.assistant ?? .claude)
        let taken = flow.resumePlace == nil ? Self.takenLine(wanted: flow.wikiName, place: place.name) : nil
        let useIt = Self.takenWiki(flow: flow, place: place.name)
        let titles = Self.buttonTitles(resuming: flow.resumePlace != nil, canUse: useIt != nil)
        // (v0.9.5) The wiki folder is called after the owner and may be written
        // in their own script, so what is read is cut at the name and the name
        // read in a voice chosen for it.
        var said = Speech.sentence(Self.spoken(place: place.name, words: words), theirs: place.name)
        if let taken { said = said + Speech.sentence(taken, theirs: flow.wikiName) }
        if let also = words.alsoTouched { said = said + Speech(also) }
        said = said + Speech("Buttons: " + titles.joined(separator: ", ") + ".")
        var buttons: [ScreenButton] = []
        if let useIt {
            buttons.append(ScreenButton(id: Self.useId, title: Self.useTheOneIHave, kind: .secondary) {
                flow.beginAdopt(folder: useIt)
            })
        }
        buttons.append(ScreenButton(id: "main-button", title: titles.last ?? Self.make, kind: .main) { flow.next() })
        return MacScreen(headline: words.sentence, speech: said, buttons: buttons) {
            VStack(spacing: Room.of(14, scale)) {
                // (stage 4c, screens M1) Above the card, where it is read
                // before step 1's "Sam Wiki 2" and is never under the fade at
                // the biggest size.
                if let taken { NoteLine(symbol: "info.circle", words: taken, warns: true) }
                RowList {
                    ForEach(Array(Self.rows(place: place.name, words: words).enumerated()), id: \.offset) { i, row in
                        if i > 0 { Divider().padding(.leading, Room.of(58, scale)) }
                        NumberedRow(number: i + 1, symbol: row.symbol, title: row.title, detail: row.detail)
                    }
                }
                // With ChatGPT one more thing is touched, and the screen that
                // says "nothing else" says what it is.
                if let also = words.alsoTouched { NoteLine(symbol: "gearshape", words: also) }
            }
        }
        .wayBack { flow.back() }
    }

    /// What Read to me says of the three things, in order, in words of their
    /// own rather than the rows' clipped ones. Kept here so a check can ask
    /// for it. (v0.9.5: was written into the screen.)
    static func spoken(place: String, words: Words) -> String {
        "Here is what Moblee will make. One: a folder for your wiki, called \(place), with its tools and its own history. "
            + "Two: the safety guard, \(words.guardSpoken). "
            + "Three: \(words.skillsSpoken). \(words.closingSpoken)"
    }

    struct Words {
        let guardCard, guardSpoken, skillsTitle, skillsCard, skillsSpoken: String
        /// The sentence at the top, and how Read to me ends.
        /// (stage 4b, screens H9) "Nothing else is touched" was not quite
        /// true: the guard and the skills go into Claude's own settings and
        /// skills folders. Narrowed to what is: nothing else of the owner's.
        var sentence = "Here is what Moblee will make. Nothing else of yours is changed."
        var closingSpoken = "Nothing else of yours is changed."
        /// Shown under the rows when something besides the three is touched.
        var alsoTouched: String? = nil
    }

    /// For ChatGPT the installer adds one line to ChatGPT's own settings
    /// (`project_doc_max_bytes` in `~/.codex/config.toml`), so "nothing else is
    /// touched" would not be true on its own.
    static let chatgptSetting = "One setting is added in ChatGPT's own folder, so it can read your whole rules file. Nothing else of yours is changed."

    /// Claude's words are as they have always been. With ChatGPT the guard's
    /// promise holds once the owner has trusted it there, and the row says so:
    /// the Trust screen after the build is where they do it.
    static func words(for assistant: Assistant) -> Words {
        switch assistant {
        case .claude:
            return Words(guardCard: "Added to Claude's settings, so Claude is stopped from deleting anything in your wiki",
                         guardSpoken: "added to Claude's settings, so Claude is stopped from deleting anything in your wiki",
                         skillsTitle: "Claude's skills",
                         skillsCard: "Added to Claude's skills folder: what Claude needs to keep your wiki",
                         skillsSpoken: "the skills Claude needs to keep it, added to Claude's skills folder")
        case .chatgpt:
            return Words(guardCard: "So ChatGPT is stopped from deleting anything in your wiki, once you have pressed Trust in ChatGPT",
                         guardSpoken: "so ChatGPT is stopped from deleting anything in your wiki, once you have pressed Trust in ChatGPT",
                         skillsTitle: "ChatGPT's skills",
                         skillsCard: "What ChatGPT needs to keep your wiki",
                         skillsSpoken: "the skills ChatGPT needs to keep it",
                         sentence: "Here is what Moblee will make.",
                         closingSpoken: chatgptSetting,
                         alsoTouched: chatgptSetting)
        case .both:
            return Words(guardCard: "So each is stopped from deleting anything in your wiki. In ChatGPT you press Trust first",
                         guardSpoken: "so each assistant is stopped from deleting anything in your wiki. In ChatGPT you press Trust first",
                         skillsTitle: "The skills",
                         skillsCard: "What each assistant needs to keep your wiki",
                         skillsSpoken: "the skills each assistant needs to keep it",
                         sentence: "Here is what Moblee will make.",
                         closingSpoken: chatgptSetting,
                         alsoTouched: chatgptSetting)
        }
    }
}
