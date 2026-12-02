import SwiftUI
import AppKit
import UniformTypeIdentifiers

/// (v0.9.5) The receipt an owner sees when something has been dropped on
/// Moblee — and the refusal when it could not be taken.
///
/// It takes the place of whatever screen was there, the way the offer to move to
/// Applications does, because a drop on the Dock icon arrives wherever the owner
/// happens to be and the answer has to reach them from all of them. One button,
/// which puts them back where they were.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign: the sentence, the card of
/// names on the plain window, and one filled button, Done when anything
/// landed and OK when nothing did ("Carry on" until now, which only ever
/// dismissed). Read to me reads the sentence and every name on the card, each
/// name in a voice chosen for it; the card's own speaker is gone.
struct DropScreen: View {
    @ObservedObject private var dropped = Dropped.shared
    @Environment(\.textScale) private var scale
    let landing: Inbox.Landing

    /// How many names are shown on the receipt. An owner who does not read much
    /// is not helped by a list of forty, and the count in the sentence above has
    /// already told them how many there were. The same three
    /// `HomeModel.foreignSkillSentence` names, for the same reason.
    static let namesShown = 4

    /// What the one button says. Kept here rather than written inside the
    /// screen's body so that a check can ask the screen itself what its button
    /// says. (v0.9.5)
    static func buttonTitle(for landing: Inbox.Landing) -> String {
        // "Done" wherever anything at all landed, even if something else did
        // not: what the owner does next is the same either way, and the card
        // under the sentence already names what did not go.
        landing.anythingLanded ? "Done" : "OK"
    }

    /// Everything Read to me says: the sentence, every name on the card (each
    /// in a voice chosen for the letters the owner named it in, and each
    /// refusal's reason in Moblee's own), then the button by name.
    static func speech(for landing: Inbox.Landing, talksTo: String) -> Speech {
        var said = Speech(Inbox.sentence(for: landing, talksTo: talksTo))
        if landing.anythingLanded {
            said = said + landedSpeech(for: landing, talksTo: talksTo) + Speech(HomeScreen.pasteSteps(talksTo))
            return said + Speech("Buttons: \(HomeScreen.copyAndOpen(talksTo)), \(buttonTitle(for: landing)).")
        }
        return said + Speech("Button: \(buttonTitle(for: landing)).")
    }

    /// (stage 4c, screens M10) The receipt's instruction has its button: the
    /// words to say put on the clipboard, and the assistant opened.
    static let copyWordsId = "drop-copy-words"

    var body: some View {
        MacScreen(headline: LongSentence.split(Inbox.sentence(for: landing, talksTo: dropped.talksTo)).headline,
                  lead: LongSentence.split(Inbox.sentence(for: landing, talksTo: dropped.talksTo)).lead,
                  speech: Self.speech(for: landing, talksTo: dropped.talksTo)
                      + (Self.offersMake(landing) ? Speech("And \(PromiseScreen.make).") : Speech(pieces: [])),
                  buttons: buttons, growsWindow: true) {
            Group {
                if landing.anythingLanded {
                    VStack(spacing: Room.of(14, scale)) {
                        whatLanded
                        // (0.18.0 review) How to give the copied words to the assistant.
                        NoteLine(symbol: "doc.on.clipboard", words: HomeScreen.pasteSteps(dropped.talksTo))
                    }
                } else {
                    ScreenSymbol(symbol: Self.symbol(for: landing.firstRefusal ?? .nothingToTake),
                                 colour: Self.colour(for: landing.firstRefusal ?? .nothingToTake))
                }
            }
            .padding(.horizontal, 28)
        }
    }

    /// (stage 4b, screens L9) "Moblee has no wiki yet" offers to make one,
    /// from the welcome screen, which is where the drop was made.
    static func offersMake(_ landing: Inbox.Landing) -> Bool {
        !landing.anythingLanded && landing.firstRefusal == .noWikiYet
    }

    private var buttons: [ScreenButton] {
        let ok = ScreenButton(id: "main-button", title: Self.buttonTitle(for: landing), kind: .main) { dropped.readIt() }
        if landing.anythingLanded, let f = dropped.flow {
            let chatgpt = dropped.talksTo == Assistant.chatgpt.talksTo
            return [ScreenButton(id: Self.copyWordsId, title: HomeScreen.copyAndOpen(dropped.talksTo),
                                 trailingSymbol: HomeScreen.outward, kind: .secondary) {
                        HomeScreen.copyWordsAndOpen(Inbox.nextStep, chatgpt: chatgpt, flow: f, home: f.homeModel)
                        dropped.readIt()
                    }, ok]
        }
        guard Self.offersMake(landing), let f = dropped.flow, f.mode == .install, f.step == .welcome else { return [ok] }
        return [ScreenButton(id: "drop-ok", title: ok.title, kind: .secondary) { dropped.readIt() },
                ScreenButton(id: "main-button", title: PromiseScreen.make, kind: .main) {
                    dropped.readIt(); f.next()
                }]
    }

    /// (v0.9.5) What the card of names reads: every row on it, each name in a
    /// voice chosen for the name, and each refusal's reason in Moblee's own.
    static func landedSpeech(for landing: Inbox.Landing, talksTo: String) -> Speech {
        // (stage 4c) What did not go first, as it is drawn.
        var said = Speech(pieces: [])
        for turned in landing.turnedAway.prefix(namesShown) {
            said = said + .theirs(turned.name) + Speech(Inbox.turnedAwayWords(turned.why, talksTo: talksTo))
        }
        for name in landing.landed.prefix(namesShown) { said = said + .theirs(name) }
        if landing.landed.count > namesShown {
            said = said + Speech(moreLine(landing.landed.count - namesShown))
        }
        return said
    }

    static func moreLine(_ count: Int) -> String { "and \(count) more" }

    /// What landed, by name, and under it anything that did not. The names are
    /// the ones now in the inbox, which is what the owner will see in Finder and
    /// what their assistant will read out, so a name that got a number shows the
    /// number.
    private var whatLanded: some View {
        VStack(spacing: Room.of(14, scale)) {
            // (stage 4c, screens M2) At the bigger sizes the picture gives its
            // room to the names, and what did not go comes first, so the line
            // the headline's "One did not go" points at is never under the fade.
            if scale < 1.5 { SymbolTile(symbol: "tray.and.arrow.down", size: 52) }
            VStack(alignment: .leading, spacing: Room.of(8, scale)) {
                ForEach(landing.turnedAway.prefix(Self.namesShown), id: \.name) { turned in
                    row("exclamationmark.circle.fill", .red, Theme.badText,
                        OwnWords.asFinderShowsIt(turned.name) + " — "
                            + Inbox.turnedAwayWords(turned.why, talksTo: dropped.talksTo))
                }
                ForEach(Array(landing.landed.prefix(Self.namesShown)), id: \.self) { name in
                    // A name the owner will look for in Finder is left exactly
                    // as Finder shows it; see `OwnWords`.
                    row("checkmark.circle.fill", Theme.good, .primary, OwnWords.asFinderShowsIt(name))
                }
                if landing.landed.count > Self.namesShown {
                    Text(Self.moreLine(landing.landed.count - Self.namesShown))
                        .words(.small).foregroundStyle(.secondary)
                }
            }
            .padding(Room.of(18, scale))
            .frame(maxWidth: 560 * scale, alignment: .leading)
            .background(ContentCard())
            .accessibilityElement(children: .contain)
            .accessibilityIdentifier("drop-names")
        }
    }

    private func row(_ symbol: String, _ tint: Color, _ words: Color, _ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Room.of(8, scale)) {
            Image(systemName: symbol)
                .foregroundStyle(tint)
                .accessibilityHidden(true)
            Text(text)
                .words(.body)
                .foregroundStyle(words)
                .lineLimit(2).truncationMode(.middle)
            Spacer(minLength: 0)
        }
    }

    /// One picture for each way a drop is refused. The two that carry a meaning
    /// of their own — there is no wiki yet, and it was a folder — get the
    /// picture that says so; the rest share the app's own "something is wrong"
    /// triangle, which is what every other screen uses for exactly that.
    static func symbol(for why: Inbox.Refusal) -> String {
        switch why {
        case .noWikiYet: return "books.vertical"
        case .isAFolder: return "folder.badge.questionmark"
        case .busy: return "clock"
        default: return "exclamationmark.triangle"
        }
    }

    static func colour(for why: Inbox.Refusal) -> Color {
        switch why {
        case .couldNotCopy, .cannotRead: return Theme.badText
        case .noWikiYet: return Theme.blue
        default: return Theme.waitingText
        }
    }
}


/// (v0.9.5) The whole window takes a drop.
///
/// SwiftUI's own `onDrop` is used rather than an AppKit view registered for
/// dragged types: an NSView put behind the screens is never the view a drag
/// hit-tests to, and one put in front of them would have to refuse every mouse
/// click to let the screens work, which is the same hit test. This is on the
/// root, above every screen, so a drop anywhere on the window lands — an owner
/// aiming at a window does not aim at a part of it.
///
/// Three kinds are asked for: a file (which is nearly always what is dropped),
/// a picture's own bytes, and plain words.
///
/// (v0.9.5) The picture is new, and it is the fix for a promise that was not
/// being kept. `README.md`, `CHANGELOG.md` and the wiki's own
/// `raw/HOW-TO-ADD-CONTENT.md` all tell owners to "drag a file, a photo or a
/// piece of text", and an image dragged out of a web page or a Preview window
/// carries no file at all — only the picture's bytes. Asking macOS for files
/// and words alone meant SwiftUI never called this for such a drag: it bounced
/// back, and nothing was said. The comment that used to sit here claimed it
/// "is refused out loud rather than half-taken", and it was not refused out
/// loud; it was not refused at all, because Moblee never heard about it. A drag
/// that says nothing is the one outcome this feature may not have, so the
/// picture is taken and written into the inbox; see `Inbox.Picture`.
///
/// What is still not taken, plainly: a drag that hands over only a PROMISE of a
/// file (some apps' own galleries work that way) carries none of the three, so
/// macOS does not offer it here and the drag bounces. Dragging the picture out
/// to the desktop first and dropping the file is the way through, and the two
/// routes an owner is most likely to use — a file from Finder, and an image
/// from a web page — both land.
extension View {
    func takesADrop() -> some View {
        onDrop(of: [UTType.fileURL] + Inbox.pictureTypes + [UTType.plainText],
               isTargeted: nil) { providers in
            Inbox.read(providers) { files, text, pictures in
                Dropped.shared.arrived(files: files, text: text, pictures: pictures)
            }
            return true
        }
    }
}
