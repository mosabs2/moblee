import SwiftUI

/// (v0.9.6) THE EXAMPLE WIKI, TO BE READ IN THE APP.
///
/// A new owner is asked to build a wiki without ever having seen one, and "what
/// is a wiki?" is the question no amount of explaining answers. Being shown one
/// does. The nine pages are written, checked and shipped inside the app; this is
/// the part that lets an owner read them.
///
/// It is reached from two places, because the people who need it most are at
/// opposite ends of the app: the welcome screen, for somebody who has no wiki
/// yet, and the home screen, for somebody who already has one and still does not
/// know what it is for. Both say the same four words.
///
/// STRICTLY READ ONLY, AND NEVER A TEMPLATE. Nothing here writes anything
/// anywhere: no copy, no folder, no file opened for writing, and nothing at all
/// into the app bundle the pages live in. There is no button that offers to use
/// the example, and `LogicCheck` reads every word on these screens against the
/// phrases that would suggest it. `vault-template/` is what a wiki is made from;
/// this is a thing to read.
///
/// TWO WAYS TO FOLLOW A LINK, AND ONE PLACE THAT DECIDES WHERE IT GOES. The
/// links in the middle of a sentence are what make the example LOOK like a
/// wiki, and they are drawn and clickable — but an inline link inside wrapping
/// text takes no keyboard focus on macOS, so an owner who cannot use a mouse
/// could not follow one. Under the page, therefore, is a row of ordinary
/// buttons, one for each page this one links to, which Tab reaches and Space
/// presses. Both routes call `ExampleReader.follow`, so neither can offer a link
/// the other does not.
///
/// (0.18.0, stage 2) Rebuilt to the Mac redesign. The page's title, a quiet
/// line saying whose wiki this is, the page on a card that fills the window
/// and scrolls by itself, the row of links, and the buttons: All pages beside
/// Close the example, which is the one filled button. The way back is the
/// toolbar's, and moves back through the example, never through the install.
/// Read to me reads the whole page, then the links, then the buttons; the
/// small speakers are gone.
struct ExampleScreen: View {
    @ObservedObject var reader: ExampleReader
    @EnvironmentObject var flow: Flow
    @Environment(\.stillPicture) private var still
    @Environment(\.textScale) private var scale
    @ObservedObject private var speaker = Speaker.shared

    /// Moblee's own scheme, and the only thing the words on this screen may ever
    /// carry as a link. A wikilink is drawn as this scheme and the number of the
    /// link on the page, so that nothing an owner presses inside the example can
    /// reach the browser, the Finder or anything else outside the app — and so
    /// that no page name, whatever is in it, has to survive being put into an
    /// address and taken back out again.
    static let scheme = "moblee-example"

    static func url(forLinkNumber number: Int) -> URL? { URL(string: "\(scheme):\(number)") }

    /// Which link on the page was pressed, or nothing at all for any address
    /// that is not one of Moblee's own. Every address is refused here rather
    /// than handed on, so a link on this screen can open nothing.
    static func linkNumber(in url: URL) -> Int? {
        guard url.scheme == scheme else { return nil }
        return Int(url.absoluteString.dropFirst(scheme.count + 1))
    }

    /// The name the keyboard, a screen reader and the self-drive walk find one
    /// of the page's links by. Moblee's own fixed word and the page's own name,
    /// which is one of the example's and never anything of the owner's.
    static func linkId(_ page: String) -> String { "example-link-" + page }
    static func pageId(_ page: String) -> String { "example-page-" + page }
    static let allPagesId = "all-pages"
    static let closeId = "main-button"

    private var page: String? {
        if case .page(let name) = reader.showing { return name }
        return nil
    }

    private var headline: String { page.map { reader.title(of: $0) } ?? ExampleReader.pagesSentence }

    private var buttons: [ScreenButton] {
        var out: [ScreenButton] = []
        if page != nil {
            out.append(ScreenButton(id: Self.allPagesId, title: ExampleReader.pagesWords, symbol: "list.bullet",
                                    kind: .secondary) { reader.openPages() })
        }
        out.append(ScreenButton(id: Self.closeId, title: ExampleReader.closeWords, kind: .main) {
            flow.closeExample()
        })
        return out
    }

    /// Everything Read to me says: the line saying whose wiki this is, the
    /// whole page (its heading is the page's own first line, and the page is
    /// one block of words) or the list of every page, the line about a page
    /// that is missing, the links, then the buttons by name.
    static func speech(page: String?, reader: ExampleReader) -> Speech {
        var said = Speech(ExampleReader.chrome)
        if reader.missing != nil { said = said + Speech(ExampleReader.notInTheExample) }
        if let page {
            said = said + Speech(reader.spoken(of: page))
            let links = reader.linksOn(page)
            if !links.isEmpty { said = said + Speech(linksSaid(links)) }
            said = said + Speech("Buttons: \(ExampleReader.pagesWords), and \(ExampleReader.closeWords).")
        } else {
            said = said + Speech(ExampleReader.pagesSentence + "\n"
                + reader.pages.inOrder.map { "\($0). \(reader.title(of: $0))" }.joined(separator: "\n"))
            said = said + Speech("Button: \(ExampleReader.closeWords).")
        }
        return said
    }

    /// The height of everything on the screen but the page: the headline and
    /// its line, the line about a missing page, the links and the buttons,
    /// measured as they are drawn. The page is given what is left.
    @State private var furniture: CGFloat = 0

    private struct FurnitureKey: PreferenceKey {
        static let defaultValue: CGFloat = 0
        static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value += nextValue() }
    }

    private struct Measured: ViewModifier {
        func body(content: Content) -> some View {
            content.background(GeometryReader { g in Color.clear.preference(key: FurnitureKey.self, value: g.size.height) })
        }
    }

    var body: some View {
        let links = page.map { reader.linksOn($0) } ?? []
        let gap = Room.of(10, scale)
        let parts = 3 + (reader.missing != nil ? 1 : 0) + (links.isEmpty ? 0 : 1)
        // The reading area takes whatever the window has left, so a window
        // dragged taller is a page with more of it on screen; the page scrolls
        // inside it. When the words are so big that even the least page does
        // not fit, the whole screen scrolls instead, and the headline above is
        // never made smaller.
        // (stage 4c, screens H1) The buttons are pinned at the foot, and only
        // what is above them scrolls: on 23d the line about a missing page
        // and three rows of links pushed Close the example under the window's
        // edge. The window also grows, where the screen allows, to give the
        // page a fair height (`RootContent.withScreen`).
        GeometryReader { room in
            let width = min(640 * scale, max(200, room.size.width - 56))
            let height = max(140 * scale, room.size.height - furniture - gap * CGFloat(parts - 1))
            let overflows = furniture + gap * CGFloat(parts - 1) + 140 * scale > room.size.height + 1
            VStack(spacing: 0) {
                ScrollView(.vertical) {
                    screen(links: links, gap: gap, width: width, height: height)
                        .frame(maxWidth: .infinity)
                }
                .scrollBounceBehavior(.basedOnSize)
                // (0.18.0 review) On a line of its own, never over words.
                if overflows { MoreBelow(shown: true) }
                ButtonRow(buttons: buttons)
                    .padding(.horizontal, 28)
                    .padding(.top, gap)
                    .padding(.bottom, Room.of(16, scale))
                    .modifier(Measured())
            }
            .frame(width: room.size.width, height: room.size.height)
        }
        .onPreferenceChange(FurnitureKey.self) { h in
            MainActor.assumeIsolated {
                furniture = h
                WindowShape.shared.screen(measureId, needs: h + gap * CGFloat(parts - 1) + 220 * scale)
            }
        }
        .onDisappear { WindowShape.shared.screenGone(measureId) }
        .preference(key: ScreenSpeechKey.self, value: Self.speech(page: page, reader: reader))
        .onDisappear { speaker.stop() }
        .toolbar {
            if reader.canGoBack {
                // Back inside the example moves back through the example, and
                // must never move the install on or back. (v0.9.6)
                ToolbarItem(placement: .navigation) { BackButton { speaker.stop(); reader.back() } }
            }
        }
    }

    private func screen(links: [String], gap: CGFloat, width: CGFloat, height: CGFloat) -> some View {
        VStack(spacing: gap) {
            VStack(spacing: Room.of(4, scale)) {
                Text(headline)
                    .words(.headline)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("headline")
                // The one quiet line that says whose wiki this is, on every
                // screen of the example. Once from the frame rather than nine
                // times from the pages. (v0.9.6)
                Text(ExampleReader.chrome)
                    .words(.small)
                    .foregroundStyle(.secondary)
                    .accessibilityIdentifier("example-chrome")
            }
            .padding(.top, Room.of(12, scale))
            .modifier(Measured())
            if reader.missing != nil { missingLine.modifier(Measured()) }
            Group {
                if let page { pageCard(page, width: width, height: height) }
                else { pageList(width: width, height: height) }
            }
            .frame(width: width, height: height, alignment: .top)
            if !links.isEmpty {
                linkRow(links).frame(width: width, alignment: .leading).modifier(Measured())
            }
        }
        .padding(.horizontal, 28)
    }

    @State private var measureId = UUID()

    // --- the page ------------------------------------------------------------

    /// One row of the page as it is drawn. Built in one pass with the list of
    /// the page's links, so that the number inside a link's address and the
    /// number in that list are the same number by construction.
    private struct Row: Identifiable {
        enum Kind { case big, small, words, bullet, rule }
        let id: Int
        let kind: Kind
        var text = AttributedString()
    }

    private func rows(of page: String) -> (rows: [Row], targets: [String]) {
        var rows: [Row] = []
        var targets: [String] = []
        for (at, block) in reader.body(of: page).enumerated() {
            switch block {
            case .rule:
                rows.append(Row(id: at, kind: .rule))
            case .heading(let level, let spans):
                rows.append(Row(id: at, kind: level == 1 ? .big : .small,
                                text: attributed(spans, &targets,
                                                 style: level == 1 ? .title : .lead, bold: true)))
            case .paragraph(let spans):
                rows.append(Row(id: at, kind: .words, text: attributed(spans, &targets, style: .body, bold: false)))
            case .bullet(let spans):
                rows.append(Row(id: at, kind: .bullet, text: attributed(spans, &targets, style: .body, bold: false)))
            }
        }
        return (rows, targets)
    }

    /// One line's pieces as one run of words, with each style put on the piece
    /// it belongs to and each link made pressable. The links are numbered as
    /// they are met, and their pages are added to `targets` in the same order,
    /// which is what lets a press be turned back into a page. Sized from the
    /// screen's own named sizes, at the size the owner reads at.
    private func attributed(_ spans: [Markdown.Span], _ targets: inout [String],
                            style: Words, bold: Bool) -> AttributedString {
        var whole = AttributedString()
        let size = (style.points * scale).rounded()
        for span in spans {
            var piece = AttributedString(span.words)
            var font = Font.system(size: size, weight: span.bold || bold ? .semibold : .regular,
                                   design: span.code ? .monospaced : .default)
            if span.italic { font = font.italic() }
            piece.font = font
            if span.struck { piece.strikethroughStyle = .single }
            if span.code { piece.foregroundColor = Theme.blue.opacity(0.85) }
            if let link = span.link {
                targets.append(Markdown.pageName(ofLink: link))
                piece.link = Self.url(forLinkNumber: targets.count - 1)
                piece.foregroundColor = Theme.blue
                piece.underlineStyle = .single
            }
            whole += piece
        }
        return whole
    }

    /// The page itself, on a card, in the shape a wiki page has: a heading, then
    /// paragraphs and bullets, with the links in them coloured and pressable.
    ///
    /// (v0.9.4's decision, kept) A page is a window onto a file and not a
    /// sentence of Moblee's, so its own words are laid out left to right even
    /// when the app is mirrored: the pages are written in English, their lines
    /// begin on the left, and right-aligning them would take every line's
    /// beginning away from where it is. The card, the buttons, the way back and
    /// the corner line all mirror with the rest of the app.
    private func pageCard(_ page: String, width: CGFloat, height: CGFloat) -> some View {
        let drawn = rows(of: page)
        return VStack(alignment: .leading, spacing: Room.of(9, scale)) {
            ForEach(drawn.rows) { row in
                switch row.kind {
                case .rule:
                    Divider().padding(.vertical, 2)
                case .big, .small:
                    Text(row.text).fixedSize(horizontal: false, vertical: true)
                        .padding(.top, Room.of(4, scale))
                        .accessibilityAddTraits(.isHeader)
                case .words:
                    Text(row.text).fixedSize(horizontal: false, vertical: true)
                case .bullet:
                    HStack(alignment: .firstTextBaseline, spacing: Room.of(8, scale)) {
                        Text("•").words(.body)
                        Text(row.text).fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.leading, Room.of(6, scale))
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(Room.of(18, scale))
        .modifier(Scrolls(still: still, width: width, height: height))
        .environment(\.layoutDirection, .leftToRight)
        .background(ContentCard(corner: 14))
        .accessibilityIdentifier("example-page")
        // Every link the owner presses inside the words comes through here, and
        // NOTHING is ever handed on to macOS: an address that is not one of
        // Moblee's own is refused rather than opened, so there is no way for a
        // page in the example to send an owner anywhere.
        .environment(\.openURL, OpenURLAction { url in
            if let number = Self.linkNumber(in: url), drawn.targets.indices.contains(number) {
                reader.follow(drawn.targets[number])
            }
            return .handled
        })
    }

    /// A page can be longer than the window. A picture file shows the top of
    /// the page standing still; the window scrolls it.
    private struct Scrolls: ViewModifier {
        let still: Bool
        let width: CGFloat
        let height: CGFloat
        func body(content: Content) -> some View {
            Group {
                if still {
                    content.frame(width: width, height: height, alignment: .topLeading)
                } else {
                    ScrollView { content }.frame(width: width, height: height)
                }
            }
            // A page longer than the window is cut off at the bottom of the card
            // rather than drawn over whatever is under it.
            .clipped()
            // (stage 4c, screens L2) And it fades into the card's foot, so a
            // line is never hard-cut in two at the card's edge.
            .overlay(alignment: .bottom) {
                LinearGradient(colors: [Theme.card.opacity(0), Theme.card], startPoint: .top, endPoint: .bottom)
                    .frame(height: 22)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        }
    }

    /// The pages this one links to, as buttons: the way a link is followed from
    /// the keyboard, and the plainest way to follow one at all for an owner who
    /// would rather press a labelled button than find a coloured word in a
    /// paragraph. One row, or the words above the buttons when they no longer
    /// fit beside them.
    private func linkRow(_ targets: [String]) -> some View {
        let chips = ForEach(targets, id: \.self) { target in
            MobleeButton(title: ExampleReader.shown(target), symbol: "doc.text", kind: .secondary, id: Self.linkId(target)) {
                reader.follow(target)
            }
            .accessibilityLabel("Open the page " + target)
        }
        let label = Text(Self.linksHere).words(.small).foregroundStyle(.secondary)
        return ViewThatFits(in: .horizontal) {
            HStack(spacing: Room.of(10, scale)) { label; chips }
            VStack(alignment: .leading, spacing: Room.of(6, scale)) {
                label
                LinkFlow(gap: Room.of(10, scale)) { chips }
            }
        }
    }

    /// The link buttons in as many rows as they need, left to right (right to
    /// left when mirrored), like words in a line.
    private struct LinkFlow: SwiftUI.Layout {
        let gap: CGFloat

        private struct Placed { let index: Int; let size: CGSize }

        private func rows(_ subviews: LayoutSubviews, width: CGFloat) -> [[Placed]] {
            var out: [[Placed]] = [[]]
            var x: CGFloat = 0
            for i in subviews.indices {
                let size = subviews[i].sizeThatFits(.unspecified)
                if x > 0 && x + size.width > width { out.append([]); x = 0 }
                out[out.count - 1].append(Placed(index: i, size: size))
                x += size.width + gap
            }
            return out
        }

        func sizeThatFits(proposal: ProposedViewSize, subviews: LayoutSubviews, cache: inout ()) -> CGSize {
            let width = proposal.width ?? .infinity
            var height: CGFloat = 0
            var widest: CGFloat = 0
            for (n, row) in rows(subviews, width: width).enumerated() {
                var across: CGFloat = 0
                var tall: CGFloat = 0
                for p in row { across += p.size.width; tall = max(tall, p.size.height) }
                across += gap * CGFloat(max(0, row.count - 1))
                widest = max(widest, across)
                height += tall + (n > 0 ? gap : 0)
            }
            return CGSize(width: min(width, widest), height: height)
        }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: LayoutSubviews, cache: inout ()) {
            var y = bounds.minY
            for row in rows(subviews, width: bounds.width) {
                var x = bounds.minX
                var tall: CGFloat = 0
                for p in row {
                    subviews[p.index].place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(p.size))
                    x += p.size.width + gap
                    tall = max(tall, p.size.height)
                }
                y += tall + gap
            }
        }
    }

    static let linksHere = "Pages this one links to:"

    static func linksSaid(_ targets: [String]) -> String {
        linksHere + " " + targets.joined(separator: ", ") + "."
    }

    // --- every page ----------------------------------------------------------

    /// The list of every page, built from the same map the links resolve
    /// against, so a reader who has lost the thread can start again anywhere.
    private func pageList(width: CGFloat, height: CGFloat) -> some View {
        VStack(alignment: .leading, spacing: Room.of(2, scale)) {
            ForEach(reader.pages.inOrder, id: \.self) { name in
                Button(action: { reader.follow(name) }) {
                    HStack(spacing: Room.of(10, scale)) {
                        Image(systemName: "doc.text")
                            .foregroundStyle(Theme.blue)
                            .accessibilityHidden(true)
                        Text(ExampleReader.shown(name)).words(.label).foregroundStyle(Theme.blue)
                        // The page's own heading, but only where it is not the
                        // page's name over again: six of the nine say the same
                        // thing twice, and a list that reads "Bicycle Bicycle"
                        // nine times over is a list nobody reads.
                        if reader.title(of: name) != ExampleReader.shown(name) {
                            Text(reader.title(of: name)).words(.small).foregroundStyle(.secondary).lineLimit(1)
                        }
                        Spacer(minLength: 0)
                        Image(systemName: "chevron.forward")
                            .foregroundStyle(.tertiary)
                            .accessibilityHidden(true)
                    }
                    .words(.body)
                    .padding(.horizontal, Room.of(10, scale)).padding(.vertical, Room.of(6, scale))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Open the page " + name)
                .keyboardReachable(Self.pageId(name), corner: 8, press: { reader.follow(name) })
                if name != reader.pages.inOrder.last { Divider().padding(.leading, Room.of(36, scale)) }
            }
        }
        .padding(Room.of(8, scale))
        .modifier(Scrolls(still: still, width: width, height: height))
        .background(ContentCard(corner: 14))
        .accessibilityIdentifier("example-pages")
    }

    // --- the quiet line ------------------------------------------------------

    /// A link that led nowhere. The owner stays exactly where they were and one
    /// line appears above the page. It says nothing about files, nothing about
    /// what went wrong, and nothing to tell an assistant: the example is a thing
    /// to read, and a missing page in it is not the owner's problem to fix.
    private var missingLine: some View {
        Label(ExampleReader.notInTheExample, systemImage: "questionmark.circle")
            .words(.body)
            .foregroundStyle(Theme.waitingText)
            .accessibilityIdentifier("example-missing")
    }

    /// (v0.9.6) Every control the keyboard stops at on the example, in the
    /// order Tab reaches them, written here beside the code that draws them —
    /// the same arrangement `HomeScreen.stops` has, and for the same reason: a
    /// list of names typed into a check is a list of what somebody believed.
    ///
    /// (0.18.0) The screen's own controls only: on a page, its links, then All
    /// pages; on the list, every page by name. Close the example, the main
    /// button, is pressed by Return and is not on the round. Back, Read to me
    /// and the text size are in the toolbar (`toolbarItems`).
    static func stops(linksOnThePage: [String], canGoBack: Bool,
                      showingAPage: Bool, missing: Bool, pagesListed: [String] = []) -> [String] {
        if showingAPage { return linksOnThePage.map(linkId) + [allPagesId] }
        return pagesListed.map(pageId)
    }

    /// The toolbar on the example, leading to trailing.
    static func toolbarItems(canGoBack: Bool) -> [String] {
        (canGoBack ? ["back"] : []) + [ScreenReader.id, "text-smaller", "bigger-text"]
    }
}
