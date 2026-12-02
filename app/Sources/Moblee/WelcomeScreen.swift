import SwiftUI

/// (0.18.0) The first screen, rebuilt to the Mac redesign (drawing A-01). One
/// sentence says what happens and one says what a wiki is; the picture ends in
/// a real page of a wiki, with the way into the example under it; Start is the
/// one filled button, and Use my wiki sits beside it as the alternative.
struct WelcomeScreen: View {
    @EnvironmentObject var flow: Flow

    static let sentence = "You talk. Your assistant keeps your wiki."
    static let lead = "A wiki is pages about your life. They fill up as you talk."
    /// (0.18.0) "I have a wiki already" until now: one name for one route
    /// (review 1's renames), the same words as "Use the one I have" becomes.
    static let haveOne = "Use my wiki"
    static let start = "Start"
    static let pictureSaid = "A picture: you talk to your assistant, and it keeps your wiki. One of its pages is about bread."

    /// Everything Read to me says here: both sentences, the picture, then the
    /// buttons by name.
    static func speech(hasExample: Bool) -> Speech {
        var names = hasExample ? [ExampleReader.wayIn] : []
        names += [haveOne, start]
        return Speech(sentence) + Speech(lead) + Speech(pictureSaid)
            + Speech("Buttons: " + names.joined(separator: ", ") + ".")
    }

    /// The controls Tab reaches, in order. Start is pressed by Return.
    static func stops(hasExample: Bool) -> [String] {
        (hasExample ? [HomeMenu.exampleId] : []) + ["use-my-wiki"]
    }

    var body: some View {
        MacScreen(
            headline: Self.sentence,
            lead: Self.lead,
            speech: Self.speech(hasExample: flow.hasExample),
            buttons: [
                // (next release) For an owner whose wiki is already on this Mac
                // (a second Mac, the wiki brought by a sync tool): the check-up,
                // and then the chooser, even if Moblee finds nothing by itself.
                ScreenButton(id: "use-my-wiki", title: Self.haveOne, kind: .secondary) {
                    flow.wantsExisting = true; flow.next()
                },
                // The first screen has nowhere to go back to. (v0.9.4)
                ScreenButton(id: "main-button", title: Self.start, kind: .main) {
                    flow.wantsExisting = false; flow.next()
                },
            ]
        ) {
            TalkPicture(example: flow.hasExample ? { flow.openExample() } : nil)
                .padding(.horizontal, 28)
        }
    }
}

/// You, your assistant, and a page of your wiki, joined by dotted lines.
///
/// (v0.9.4) A mirrored screen reads it the other way round, which SwiftUI does
/// by itself: "You" stays where the reading starts. Nothing here moves, so
/// there is nothing to slow down for an owner who has asked for less motion.
struct TalkPicture: View {
    /// The way into the example wiki, under the page. Nil in a build with no
    /// example inside it, which then has no button that would open nothing.
    let example: (() -> Void)?
    @Environment(\.textScale) private var scale

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .top, spacing: 0) {
                person
                dots
                assistant
                dots
                page(width: 210)
            }
            // (stage 2) When the words have grown past one row, the two circles
            // sit on one short row with their words beside them rather than
            // under them, which is what lets the whole welcome, Start
            // included, fit the window of drawing A-10 at the largest step
            // without scrolling. The words keep their size; only the circles,
            // which are a picture, stay small.
            VStack(spacing: Room.of(14, scale)) {
                HStack(alignment: .center, spacing: 0) {
                    beside("person", "You")
                    dots(level: true)
                    beside("sparkles", "Your assistant")
                }
                page(width: 380)
            }
        }
        .accessibilityElement(children: .contain)
    }

    private var person: some View { node("person", "You") }
    private var assistant: some View { node("sparkles", "Your assistant") }

    /// A circle with its word beside it, for the stacked picture.
    private func beside(_ symbol: String, _ label: String) -> some View {
        let small = (64 * min(scale, 1.15)).rounded()
        return HStack(spacing: Room.of(10, scale)) {
            Circle()
                .fill(Theme.blue.opacity(0.13))
                .frame(width: small, height: small)
                .overlay(Image(systemName: symbol)
                    .font(.system(size: (26 * min(scale, 1.15)).rounded(), weight: .regular))
                    .foregroundStyle(Theme.blue))
                .accessibilityHidden(true)
            Text(label).words(.label).fixedSize()
        }
    }

    /// The circles are a picture, not words, so they grow only so far: the
    /// words beside them are what the owner made bigger.
    private var picture: CGFloat { min(scale, 1.3) }
    private var circle: CGFloat { (84 * picture).rounded() }

    private func node(_ symbol: String, _ label: String) -> some View {
        VStack(spacing: Room.of(12, scale)) {
            Circle()
                .fill(Theme.blue.opacity(0.13))
                .frame(width: circle, height: circle)
                .overlay(Image(systemName: symbol)
                    .font(.system(size: (34 * picture).rounded(), weight: .regular))
                    .foregroundStyle(Theme.blue))
                .accessibilityHidden(true)
            Text(label).words(.label).fixedSize()
        }
        .frame(minWidth: circle + 20 * scale)
    }

    private var dots: some View { dots(level: false) }

    /// `level`: on a row whose things are centred, so no drop to the circles' middle.
    private func dots(level: Bool) -> some View {
        Line()
            .stroke(Color.secondary.opacity(0.45),
                    style: StrokeStyle(lineWidth: 3 * scale, lineCap: .round, dash: [0.1, 7 * scale]))
            .frame(width: 60 * picture, height: 3 * scale)
            .padding(.horizontal, Room.of(level ? 12 : 6, scale))
            .padding(.top, level ? 0 : circle / 2)
            .accessibilityHidden(true)
    }

    private struct Line: Shape {
        func path(in r: CGRect) -> Path {
            var p = Path()
            p.move(to: CGPoint(x: r.minX, y: r.midY))
            p.addLine(to: CGPoint(x: r.maxX, y: r.midY))
            return p
        }
    }

    private func page(width: CGFloat) -> some View {
        VStack(spacing: Room.of(12, scale)) {
            VStack(alignment: .leading, spacing: Room.of(4, scale)) {
                Text("Your wiki · a page").words(.small).foregroundStyle(.secondary)
                Text("Bread").words(.title)
                (Text("Sam bakes on Saturdays, after the ride on the ")
                 + Text("bicycle").foregroundColor(Theme.blue)
                 + Text(". The oven runs hot."))
                    .words(.body)
                    .foregroundStyle(Color.primary.opacity(0.8))
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(Room.of(14, scale))
            .frame(maxWidth: (width * scale).rounded(), alignment: .leading)
            .background(ContentCard(corner: 10))
            .accessibilityElement(children: .combine)
            .accessibilityLabel("A page of your wiki, called Bread: Sam bakes on Saturdays, after the ride on the bicycle. The oven runs hot.")
            if let example {
                // (v0.9.6) The way into the example wiki, for somebody who has no
                // wiki at all: this is the screen where "what IS a wiki?" is
                // asked, and the example shows what comes out.
                MobleeButton(title: ExampleReader.wayIn, symbol: "book", kind: .secondary,
                             id: HomeMenu.exampleId, action: example)
            }
        }
    }
}
