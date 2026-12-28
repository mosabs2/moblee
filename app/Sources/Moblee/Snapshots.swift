import SwiftUI
import AppKit

/// Two ways of looking at the app without opening a window.
///
/// `--snapshot <folder>` draws every screen, in each of its states, to PNG
/// files, so each can be looked at and read after a change.
///
/// `--rehearse <folder>` (only with `--home <practice folder>`) runs a real
/// install through the same code the window uses, into the practice home
/// folder, then draws the build and hand-off screens as they ended up.
///
/// Animations are drawn in their finished position.
private struct StillPictureKey: EnvironmentKey {
    static let defaultValue = false
}

extension EnvironmentValues {
    var stillPicture: Bool {
        get { self[StillPictureKey.self] }
        set { self[StillPictureKey.self] = newValue }
    }
}

@MainActor
enum Snapshots {
    static func runIfAsked() {
        let args = Practice.args
        if let folder = Flow.value(after: "--snapshot", in: args) {
            // (0.18.0) No Dock icon and no menu bar while the pictures are
            // drawn: the run is never something the person at this Mac sees.
            NSApplication.shared.setActivationPolicy(.accessory)
            // Any exception still says what it was, on the run's own output,
            // before the app ends (the first picture runs of 0.18.0 ended with
            // only a crash report, which names no reason).
            NSSetUncaughtExceptionHandler { e in
                FileHandle.standardError.write(
                    "picture run stopped by an exception: \(e.name.rawValue): \(e.reason ?? "")\n\(e.callStackSymbols.prefix(12).joined(separator: "\n"))\n"
                        .data(using: .utf8)!)
            }
            drawAll(to: URL(fileURLWithPath: folder, isDirectory: true))
            exit(0)
        }
        if let file = Flow.value(after: "--icon", in: args) {
            drawIcon(to: URL(fileURLWithPath: file))
            exit(0)
        }
        if args.contains("--check-logic") {
            LogicCheck.run()
        }
        if let folder = Flow.value(after: "--rehearse", in: args) {
            rehearse(to: URL(fileURLWithPath: folder, isDirectory: true))
        }
    }

    /// `--dark` draws the screens as they look in dark mode.
    private static let dark = Practice.args.contains("--dark")

    /// (v0.9.4) The made-up name the drawn screens use where a name is needed
    /// in Arabic. "نور" is the Arabic word for "light", and is an ordinary given
    /// name; it is nobody's in particular, and there is no surname or anything
    /// else about a person anywhere in it.
    static let arabicName = "نور"

    /// (0.18.0) Each screen is drawn in a real window: its title bar, its
    /// toolbar and the system's own controls, glass included, exactly as the
    /// owner's window draws them. `ImageRenderer`, used until now, draws only
    /// what SwiftUI draws itself, and the Mac redesign is made of the system's
    /// parts, every one of which it left blank.
    ///
    /// The window is never in front of the owner and never takes the keyboard:
    /// it is put far outside every screen, it refuses to become the key or the
    /// main window, and the app is never brought forward. It is photographed
    /// by asking the window's own frame view to draw itself into a picture
    /// (`cacheDisplay`), which needs no permission at all. What that cannot
    /// hold is anything macOS draws in a window of its own, which is an open
    /// menu: see `MenuPicture`.
    /// (0.18.0) `--only 08,19a` draws only the screens whose names begin with
    /// one of those, for looking at a few while working on them. Every screen
    /// is still set up, in order, so each is drawn exactly as in a full run.
    private static let only: [String]? = Flow.value(after: "--only", in: Practice.args)?
        .split(separator: ",").map(String.init)

    private static func draw(_ flow: Flow, _ name: String, to folder: URL) {
        if let only, !only.contains(where: { name.hasPrefix($0) }) { return }
        // Each window is let go of entirely before the next is made. Kept
        // alive, every earlier window went on watching the objects all screens
        // share, and the first picture to change one (a drop's receipt) had
        // seventy windows redrawing at once, some of them already closed.
        autoreleasepool { drawInAWindow(flow, name, to: folder) }
    }

    /// (stage 2) The Settings window, as the app's Settings scene draws it:
    /// a window of its own, with its title bar and the grouped form, sized to
    /// the form, drawn and photographed the same way as the main window.
    private static func drawSettings(_ flow: Flow, _ name: String, to folder: URL) {
        if let only, !only.contains(where: { name.hasPrefix($0) }) { return }
        autoreleasepool {
            let view = SettingsScreen()
                .environmentObject(flow)
                .environment(\.stillPicture, true)
                .modifier(DrawnActive(on: true))
            let host = NSHostingController(rootView: AnyView(view))
            let size = host.view.fittingSize
            let window = PictureWindow(contentRect: NSRect(origin: .zero, size: size),
                                       styleMask: [.titled, .closable], backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false
            window.title = "Moblee Settings"
            window.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
            window.contentViewController = host
            window.setContentSize(size)
            window.setFrameOrigin(PictureWindow.outOfSight)
            window.orderFrontRegardless()
            let until = Date().addingTimeInterval(0.45)
            while Date() < until { RunLoop.main.run(until: Date().addingTimeInterval(0.03)) }
            window.displayIfNeeded()
            defer {
                window.orderOut(nil)
                window.contentViewController = nil
                window.close()
                RunLoop.main.run(until: Date().addingTimeInterval(0.02))
            }
            guard let frame = window.contentView?.superview,
                  let rep = frame.bitmapImageRepForCachingDisplay(in: frame.bounds) else {
                FileHandle.standardError.write("could not draw \(name)\n".data(using: .utf8)!)
                return
            }
            frame.cacheDisplay(in: frame.bounds, to: rep)
            guard let png = rep.representation(using: .png, properties: [:]) else {
                FileHandle.standardError.write("could not draw \(name)\n".data(using: .utf8)!)
                return
            }
            try? png.write(to: folder.appendingPathComponent(name + ".png"))
            print("drew \(name).png")
            fflush(stdout)
        }
    }

    private static func drawInAWindow(_ flow: Flow, _ name: String, to folder: URL, size given: CGSize? = nil) {
        // (stage 4c) Each picture starts from its own screen's size, never
        // from what the one before it measured.
        if given == nil { WindowShape.shared.forgetScreenNeeds() }
        let size = given ?? RootContent.leastSize(flow: flow, home: flow.homeModel)
        let view = RootView(pictureSize: size)
            .environmentObject(flow)
            .environmentObject(flow.install)
            .environment(\.stillPicture, true)
            // Drawn as the window in use. The app is never brought forward, so
            // the window is not really the active one, and the system's own
            // buttons would be drawn grey, as in a window behind another.
            .modifier(DrawnActive(on: true))
            // (v0.9.4) `--rtl` mirrors the whole run, every screen in it. The
            // mirroring itself is inside `RootView`, which is the same screens
            // the window draws, so a picture file and the window cannot differ.
        let host = NSHostingController(rootView: AnyView(view))
        // The title, the subtitle and the toolbar are the window's, not the
        // view's: this hands them over, as a window of SwiftUI's own does.
        host.sceneBridgingOptions = [.title, .toolbars]
        let window = PictureWindow(contentRect: NSRect(origin: .zero, size: size),
                                   styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                   backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        window.toolbarStyle = .unified
        window.contentViewController = host
        window.setContentSize(size)
        window.setFrameOrigin(PictureWindow.outOfSight)
        window.orderFrontRegardless()
        // Let SwiftUI lay it out, the toolbar arrive and the glass settle.
        let until = Date().addingTimeInterval(0.45)
        while Date() < until { RunLoop.main.run(until: Date().addingTimeInterval(0.03)) }
        window.displayIfNeeded()
        func putAway() {
            window.orderOut(nil)
            window.contentViewController = nil
            window.close()
            // Let the window's own tidying-up run before the next is made.
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
        }
        // (stage 4) An add panel measures itself once drawn and asks for a
        // taller window, as the owner's window grows for it; the picture is
        // then drawn again at the size the window would have taken.
        if given == nil {
            let settled = RootContent.leastSize(flow: flow, home: flow.homeModel)
            if settled.height > size.height + 0.5 || settled.width > size.width + 0.5 {
                putAway()
                drawInAWindow(flow, name, to: folder, size: settled)
                return
            }
        }
        defer { putAway() }
        guard let frame = window.contentView?.superview,
              let rep = frame.bitmapImageRepForCachingDisplay(in: frame.bounds) else {
            FileHandle.standardError.write("could not draw \(name)\n".data(using: .utf8)!)
            return
        }
        frame.cacheDisplay(in: frame.bounds, to: rep)
        guard let png = rep.representation(using: .png, properties: [:]) else {
            FileHandle.standardError.write("could not draw \(name)\n".data(using: .utf8)!)
            return
        }
        try? png.write(to: folder.appendingPathComponent(name + ".png"))
        print("drew \(name).png")
        fflush(stdout)
    }

    /// `--icon <file.png>` draws the app's icon at 1024 points, from the same
    /// symbols and colour the screens use, so the icon never needs an artist
    /// or an image file kept by hand. app/scripts/make-icon.sh turns it into
    /// the .icns the app carries. It is a picture and not a screen, so it is
    /// never mirrored: `--rtl` does not reach it, and must not. (v0.9.4)
    /// (0.14.0) The checklist's list, from the pack inside the app, the way the
    /// home screen reads it. Empty when there is no pack (a bare build).
    static func packList(mac: String? = nil) -> [[String: Any]] {
        guard let pack = Flow().bundledPack else { return [] }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = [pack.appendingPathComponent("scripts/moblee-setup.py").path, "--list", "--json"]
        // (stage 3) The list answers per Mac; pictures and checks ask it about
        // the practice run's pretend Mac, so they come out the same anywhere.
        if Practice.on {
            var env = ProcessInfo.processInfo.environment
            env["MOBLEE_PRACTICE"] = "1"
            env["MOBLEE_PRACTICE_MAC"] = mac ?? EngineTask.practiceMac
            p.environment = env
        }
        let out = Pipe()
        p.standardOutput = out
        p.standardError = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return [] }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        return ((try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]]) ?? []
    }

    /// (0.14.0) A wiki with most of its parts in place, the dashboard missing,
    /// and its extras in each of the states a row can show.
    static let sampleParts = Parts(
        assistant: "claude", checked: "20261026-1700",
        core: [
            .init(key: "guard", title: "The safety guard", what: "Stops your assistant deleting or overwriting your files.", say: "", open: "", state: "in"),
            .init(key: "save", title: "Saving after every reply", what: "The wiki saves its own history after each answer, so any change can be undone.", say: "", open: "", state: "in"),
            .init(key: "companion", title: "The companion", what: "Sets things up with you and suggests what suits the way you work.", say: "review my setup", open: "", state: "in"),
            .init(key: "brain", title: "Big questions to your wiki", what: "Traces an idea through your pages, connects two subjects and tests a view against what you wrote.", say: "trace this idea across my wiki", open: "", state: "in"),
            .init(key: "galaxy", title: "The wiki galaxy", what: "Every page a star and every link a line between them, in 3D in your browser.", say: "galaxy", open: "galaxy", state: "in"),
            .init(key: "dashboard", title: "The dashboard", what: "Your wiki at a glance in your browser, with charts and questions asked aloud.", say: "", open: "dashboard", state: "missing"),
            .init(key: "wiki-to-pdf", title: "Pages as PDFs", what: "Turns a page of your wiki into a well-made PDF.", say: "make a PDF of…", open: "", state: "differs"),
        ],
        extras: ["hub": "on", "reach": "off", "google": "unseen", "voice": "on", "github": "on", "alerts": "off"])

    private static func drawIcon(to file: URL) {
        let icon = ZStack {
            RoundedRectangle(cornerRadius: 228, style: .continuous)
                .fill(LinearGradient(colors: [Color(red: 0.26, green: 0.50, blue: 0.96),
                                              Color(red: 0.10, green: 0.27, blue: 0.72)],
                                     startPoint: .top, endPoint: .bottom))
                .frame(width: 824, height: 824)
                .shadow(color: .black.opacity(0.30), radius: 24, y: 12)
            // The icon is a fixed 1024 points and has nothing to do with the
            // size the owner reads at, so these two are not asked of Theme.
            Image(systemName: "books.vertical.fill")
                .font(.system(size: 400, weight: .medium))
                .foregroundStyle(.white)
                .offset(x: -30, y: 40)
            Image(systemName: "sparkles")
                .font(.system(size: 210, weight: .semibold))
                .foregroundStyle(Color(red: 1.0, green: 0.86, blue: 0.42))
                .offset(x: 215, y: -215)
        }
        .frame(width: 1024, height: 1024)
        let renderer = ImageRenderer(content: icon)
        renderer.scale = 1
        guard let image = renderer.nsImage, let tiff = image.tiffRepresentation,
              let rep = NSBitmapImageRep(data: tiff),
              let png = rep.representation(using: .png, properties: [:]) else { return }
        try? png.write(to: file)
        print("drew the icon to \(file.path)")
    }

    private static func scene(_ step: Step, _ configure: (Flow) -> Void = { _ in }) -> Flow {
        let flow = Flow()
        flow.step = step
        configure(flow)
        return flow
    }

    private static func drawAll(to folder: URL) {
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        // No window and no screen being drawn yet, so waiting here is safe.
        Checkup.knownBeforeDrawing = Checkup.developerToolsInstalled()

        draw(scene(.welcome) { $0.offerMove = true }, "00a-move-to-applications", to: folder)
        // (v0.9.4) The rest of the move screen. None of these had ever been
        // drawn: they are only reached by really moving the app on a real Mac,
        // so the only way to look at their words was to break a move on purpose.
        draw(scene(.welcome) { $0.offerMove = true; $0.moveStart = .askingTheOtherOne },
             "00b-move-asking-the-other-one", to: folder)
        let moveFailures: [(Placement.Failure, String)] = [
            (.copyIncomplete, "00c-move-failed-copy"), (.somethingElseThere, "00d-move-failed-something-else"),
            (.anotherMobleeIsOpen, "00e-move-failed-another-open"), (.otherMobleeIsBusy, "00f-move-failed-other-busy"),
            (.markNotCleared, "00g-move-failed-mark"),
        ]
        for (why, name) in moveFailures {
            draw(scene(.welcome) { $0.offerMove = true; $0.moveStart = .failed; $0.moveWhy = why }, name, to: folder)
        }
        draw(scene(.welcome), "00-welcome", to: folder)
        draw(scene(.checkup), "01-checkup", to: folder)
        // a ChatGPT app that is an older one, with no agent inside it
        Checkup.pretendOlderChatGPT = true
        draw(scene(.checkup) { $0.assistant = .chatgpt }, "01b-checkup-older-chatgpt", to: folder)
        Checkup.pretendOlderChatGPT = false
        draw(scene(.name), "02-name-empty", to: folder)
        draw(scene(.name) { $0.ownerName = "Sam" }, "03-name-typed", to: folder)
        // (v0.9.4) A name the owner typed in Arabic, on the three screens that
        // show it: the box itself, the folder it will be called after, and the
        // hand-off that sends the owner to find that folder. An owner's Mac may
        // be in English while their own name is not, and a name read right to
        // left inside a sentence read left to right is where the quotes and the
        // full stop beside it go to the wrong side. Drawn in both directions,
        // because both happen: an Arabic name on an English Mac, and the same
        // name on a Mac that is itself in Arabic.
        draw(scene(.name) { $0.ownerName = Self.arabicName }, "02b-name-arabic", to: folder)
        draw(scene(.promise) { $0.ownerName = Self.arabicName }, "03g-promise-arabic-name", to: folder)
        draw(scene(.promise) { $0.ownerName = "Sam" }, "03b-promise", to: folder)
        draw(scene(.assistant) { $0.ownerName = "Sam" }, "03c-assistant-unanswered", to: folder)
        draw(scene(.assistant) { $0.ownerName = "Sam"; $0.assistant = .chatgpt }, "03d-assistant-answered", to: folder)
        draw(scene(.promise) { $0.ownerName = "Sam"; $0.assistant = .chatgpt }, "03e-promise-chatgpt", to: folder)
        draw(scene(.promise) { $0.ownerName = "Sam"; $0.assistant = .both }, "03f-promise-both", to: folder)
        draw(scene(.build) { f in
            f.install.phase = .running
            f.install.items[0].state = .done
            f.install.items[1].state = .done
            f.install.items[2].state = .running
        }, "04-build-running", to: folder)
        draw(scene(.build) { f in
            f.install.phase = .finished
            for i in f.install.items.indices { f.install.items[i].state = .done }
        }, "05-build-finished", to: folder)
        draw(scene(.build) { f in
            f.install.phase = .failed(why: "safety-layer")
            for i in 0..<3 { f.install.items[i].state = .done }
            f.install.items[3].state = .failed
        }, "06-build-failed", to: folder)
        // (0.18.4) The wiki is on a newer Moblee: nothing was started.
        draw(scene(.build) { $0.install.phase = .failed(why: "wiki-newer") }, "06h-build-wiki-newer", to: folder)
        draw(scene(.handoff) { f in
            f.ownerName = "Sam"
            f.install.vaultPath = "/Users/sam/Wiki/Sam Wiki"
        }, "07-handoff", to: folder)
        draw(scene(.handoff) { f in
            f.ownerName = "Sam"; f.assistant = .chatgpt
            f.install.vaultPath = "/Users/sam/Wiki/Sam Wiki"
        }, "07b-handoff-chatgpt", to: folder)
        draw(scene(.handoff) { f in
            f.ownerName = "Sam"; f.assistant = .both
            f.install.vaultPath = "/Users/sam/Wiki/Sam Wiki"
        }, "07c-handoff-both", to: folder)
        draw(scene(.handoff) { f in
            f.ownerName = Self.arabicName
            f.install.vaultPath = "/Users/sam/Wiki/\(Self.arabicName) Wiki"
        }, "07d-handoff-arabic-name", to: folder)
        // (stage 2, first run) The floating guide that takes the hand-off's
        // place beside the assistant (drawing A-09), in its own window.
        let guides: [(String, Assistant, Int, Bool, Bool)] = [
            ("07e-guide-claude-step-1", .claude, 0, true, false),
            ("07f-guide-claude-step-3", .claude, 2, true, false),
            ("07g-guide-cannot-see-code", .claude, 0, true, true),
            ("07h-guide-chatgpt-opening", .chatgpt, 0, false, false),
        ]
        for (name, a, i, open, helping) in guides where only?.contains(where: { name.hasPrefix($0) }) ?? true {
            autoreleasepool {
                HandoverGuide.shared.drawPicture(to: folder.appendingPathComponent(name + ".png"), assistant: a,
                                                 wiki: "Sam Wiki", index: i, open: open, helping: helping)
            }
        }

        // the Trust screen and the proof, in each of their states
        let trustStages: [(TrustScreen.Stage, String)] = [
            (.openFolder, "06a-trust-open-folder"), (.steps, "06b-trust-steps"), (.offer, "06c-trust-offer"), (.proving, "06d-trust-proving"),
            (.proved, "06e-trust-proved"), (.notRunning, "06f-trust-not-running"), (.cannotTell, "06g-trust-cannot-tell"),
        ]
        for (stage, name) in trustStages {
            draw(scene(.trust) { f in
                f.assistant = .chatgpt; f.trustStart = stage
                f.install.vaultPath = "/Users/sam/Wiki/Sam Wiki"
            }, name, to: folder)
        }

        // the home screen of a Mac that already has a wiki
        let sample: [HomeModel.Tile] = [
            .init(kind: .item, key: "trips", title: "Trip planning",
                  why: "You said you travel most months.", detail: "About 1 min · free",
                  how: .silent, paid: false),
            .init(kind: .item, key: "videos", title: "Watch and summarise videos",
                  why: "You save YouTube videos to watch later.", detail: "About 4 min · free",
                  how: .terminal, paid: false),
            // (0.18.0 review) The pack's own title, bracket and all, so the
            // picture names the connector as the real sheet does.
            .init(kind: .item, key: "generation", title: "Create new images, video, voices and music (ElevenLabs)",
                  why: "You want a voice for your podcast.", detail: "About 5 min · can cost money",
                  how: .clicks, paid: true),
        ]
        var google = HomeModel.Tile(kind: .item, key: "google", title: "Gmail, Google Calendar and Google Drive",
                                    why: "Your calendar lives in Google.", detail: "About 3 min · free",
                                    how: .clicks, paid: false)
        google.steps = [["Open Connectors", "The page opens. If it says moved: Customise, then Connectors"],
                        ["Switch on three", "Gmail, Google Calendar, Google Drive. Connect, then sign in"],
                        ["Check it worked", "Ask Claude: what is on my calendar today?"]]
        func homeScene(_ configure: (Flow) -> Void) -> Flow {
            let f = Flow(); f.mode = .home; f.homeModel.loaded = true
            f.homeModel.wikiVersion = "0.8.1"; f.homeModel.packVersion = "0.8.1"
            // (0.18.0) The window's subtitle; mirrored runs use the made-up
            // Arabic name, as the other mirrored scenes do.
            f.homeModel.pictureName = Layout.mirrored ? "\(Self.arabicName) Wiki" : "Sam Wiki"
            configure(f); return f
        }
        draw(homeScene { $0.homeModel.tiles = sample }, "08-home-waiting", to: folder)
        // (0.14.0) The Add more screen, with the pack's own list when the app
        // carries one (it always does when released), so that what is drawn is
        // the real list and not a sample of it.
        let realList = Self.packList()
        func addMoreScene(_ configure: (Flow) -> Void) -> Flow {
            homeScene { f in
                f.homeModel.useCatalogue(realList)
                f.homeModel.addMoreOpen = true
                f.homeModel.parts = Self.sampleParts
                configure(f)
            }
        }
        // (stage 2, adding) An add panel over the home screen, with the pack's
        // own list, so its facts are the pack's.
        func panelScene(_ tile: HomeModel.Tile, _ stage: HomeModel.AddStage,
                        _ configure: (Flow) -> Void = { _ in }) -> Flow {
            homeScene { f in
                f.homeModel.useCatalogue(realList)
                f.homeModel.tiles = sample
                f.homeModel.explaining = tile; f.homeModel.addStage = stage
                configure(f)
            }
        }
        // (0.16.0) Add more as two panes: opening on For you, with Claude's
        // own suggestions (the same tiles the home screen draws).
        draw(addMoreScene { f in f.homeModel.tiles = sample }, "26a-add-more", to: folder)
        draw(addMoreScene { f in
            f.homeModel.parts = nil; f.homeModel.lookingAgain = true
            f.homeModel.addMoreSection = .group("Connect your life")
        }, "26b-add-more-looking", to: folder)
        draw(addMoreScene { f in f.homeModel.assistant = .chatgpt }, "26c-add-more-chatgpt", to: folder)
        // One group, one row opened in place: what it is, and what adding it
        // takes. An item handed over to a Terminal window is in it too.
        draw(addMoreScene { f in
            var film = f.homeModel.itemTile("film", why: "") ?? HomeModel.Tile(kind: .item, key: "film", title: "Video editing", why: "", detail: "", how: .terminal, paid: false)
            film.state = .handedOver
            f.homeModel.chosen = [film]
            f.homeModel.addMoreSection = .group("Connect your life")
            f.homeModel.addMoreOpenRow = "google"
        }, "26d-add-more-group-row-open", to: folder)
        // What every wiki comes with, with one part missing: the one warning,
        // naming it, with Put back.
        draw(addMoreScene { f in
            var parts = Self.sampleParts
            parts.core = parts.core.map { p in
                p.key == "wiki-to-pdf" ? .init(key: p.key, title: p.title, what: p.what, say: p.say, open: p.open, state: "in") : p
            }
            f.homeModel.parts = parts
            f.homeModel.addMoreSection = .inWiki
        }, "26e-add-more-in-your-wiki", to: folder)
        // For you with nothing suggested: one line that points at the groups.
        draw(addMoreScene { _ in }, "26f-add-more-for-you-empty", to: folder)
        // A part read from a settings file nobody can read, beside an older
        // copy: one warning, for the unreadable one only, with Check my wiki.
        draw(addMoreScene { f in
            var parts = Self.sampleParts
            parts.core = parts.core.map { p in
                switch p.key {
                case "guard": return .init(key: p.key, title: p.title, what: p.what, say: p.say, open: p.open, state: "unreadable")
                case "dashboard": return .init(key: p.key, title: p.title, what: p.what, say: p.say, open: p.open, state: "in")
                default: return p
                }
            }
            f.homeModel.parts = parts
            f.homeModel.addMoreSection = .inWiki
        }, "26g-add-more-cannot-read", to: folder)
        // (stage 2, adding) Drawings A-04 and A-06: one group, with one thing
        // added, one being added (the sidebar says so) and one handed to the
        // black window, waiting for the owner there.
        func readAndMake(_ f: Flow) {
            f.homeModel.addMoreSection = .group("Read and make things")
            var chosen: [HomeModel.Tile] = []
            for (key, state) in [("news-brief", HomeModel.TileState.done), ("trips", .running), ("videos", .handedOver)] {
                if var t = f.homeModel.itemTile(key, why: "") { t.state = state; t.asked = "add-more"; chosen.append(t) }
            }
            f.homeModel.chosen = chosen
        }
        draw(addMoreScene(readAndMake), "26h-add-more-adding", to: folder)
        // For you with all three at the top: one being added, one waiting for
        // the owner in the black window, one added.
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .forYou
            var picks: [HomeModel.Tile] = []
            for (key, state, why) in [("trips", HomeModel.TileState.running, "You said you travel most months."),
                                      ("videos", .handedOver, "You save videos to watch later."),
                                      ("news-brief", .done, "You read the news every morning.")] {
                if var t = f.homeModel.itemTile(key, why: why) { t.state = state; picks.append(t) }
            }
            f.homeModel.tiles = picks
        }, "26k-add-more-for-you-adding", to: folder)
        // A-08: the black window's add seen in place, and the Added panel.
        draw(addMoreScene { f in
            readAndMake(f)
            if let i = f.homeModel.chosen.firstIndex(where: { $0.key == "videos" }) {
                f.homeModel.chosen[i].state = .done
                f.homeModel.explaining = f.homeModel.chosen[i]; f.homeModel.addStage = .added
            }
        }, "26i-add-added", to: folder)
        // (0.18.4) The Hub just joined, with the line about the member's sticker.
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Connect your life")
            if var t = f.homeModel.itemTile("hub", why: "") {
                t.state = .done
                t.addedNote = "\(AddPanel.shortTitle(t)) is ready. \(Hub.stickerWords)"
                f.homeModel.explaining = t; f.homeModel.addStage = .added
            }
        }, "26l-add-added-hub-sticker", to: folder)
        // A-05 over Add more, opened by the row's own Add.
        draw(addMoreScene { f in
            readAndMake(f)
            if let t = f.homeModel.itemTile("documents", why: "") { f.homeModel.explaining = t; f.homeModel.addStage = .before }
        }, "26j-add-before-in-add-more", to: folder)

        // (stage 3) The install-script change, on the practice run's pretend
        // Mac (Homebrew, Node and Apple's tools there): the big one-press item's
        // Before, step words while adding, Your turn for the four the owner
        // finishes elsewhere (with the codes to carry across), Added with
        // Claude's quit and reopen, and the waiting card and row.
        let stage3 = HomeModel()
        stage3.useCatalogue(realList)
        func handed(_ key: String, _ e: [String: Any]) -> HomeModel.Tile? {
            guard var t = stage3.itemTile(key, why: "") else { return nil }
            t.asked = "add-more"
            let m = HomeModel(); m.useCatalogue(realList); m.chosen = [t]
            m.handOff(t.id, e.merging(["step": key]) { a, _ in a })
            t = m.chosen[0]
            return t
        }
        let alertsTurn = handed("alerts", ["state": "waiting", "code": "moblee-Kq7vR2mXw8Tn", "open": "test",
                                           "detail": "Your private code is ready. Put it into the ntfy app on your phone, then send a test."])
        let githubTurn = handed("github", ["state": "code", "code": "4F7A-9C2E", "open": "github",
                                           "urls": ["https://github.com/login/device"],
                                           "detail": "GitHub's page is waiting for this code. It lasts about fifteen minutes."])
        let handyTurn = handed("dictation", ["state": "waiting", "open": "handy", "app": "/Applications/Handy.app",
                                             "detail": "Handy is on your Mac. Open it and do these three there; Moblee sees when it works."])
        let chromeTurn = handed("chrome", ["state": "waiting", "open": "chrome",
                                           "urls": [HomeModel.claudeExtensionPage, HomeModel.clipperPage],
                                           "detail": "Chrome is ready. Add Claude and the web clipper to it, and sign in; Moblee sees when they arrive.",
                                           "then": "Later, in Claude's Code tab, type /chrome (a slash, then the word chrome), press Return and switch it on."])
        func overAddMore(_ group: String, _ tile: HomeModel.Tile?, _ stage: HomeModel.AddStage) -> Flow {
            addMoreScene { f in
                f.homeModel.addMoreSection = .group(group)
                guard let tile else { return }
                f.homeModel.chosen = [tile]
                f.homeModel.explaining = tile; f.homeModel.addStage = stage
            }
        }
        draw(overAddMore("Read and make things", stage3.itemTile("documents", why: ""), .before), "30a-one-press-big-before", to: folder)
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Read and make things")
            var rows: [HomeModel.Tile] = []
            for (key, words) in [("documents", "Fetching the PDF tools"), ("videos", "Telling Claude")] {
                if var t = f.homeModel.itemTile(key, why: "") { t.state = .running; t.progress = words; t.asked = "add-more"; rows.append(t) }
            }
            // (0.18.1) A third, already added, in the same round: the strip
            // across the top says "1 of 3 done" over a bar a third full.
            if var t = f.homeModel.itemTile("news-brief", why: "") { t.state = .done; t.asked = "add-more"; rows.insert(t, at: 0) }
            f.homeModel.chosen = rows
            f.homeModel.addingRound = rows.map(\.id)
        }, "30b-adding-step-words", to: folder)
        // (0.18.1) One thing being added: the strip names it and carries the
        // pack's own line, over a bar that moves without filling.
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Read and make things")
            if var t = f.homeModel.itemTile("documents", why: "") {
                t.state = .running; t.progress = "Fetching the PDF tools"; t.asked = "add-more"
                f.homeModel.chosen = [t]
                f.homeModel.addingRound = [t.id]
            }
        }, "30b2-adding-one", to: folder)
        draw(overAddMore("Connect your life", alertsTurn, .yourTurn), "30c-your-turn-alerts-code", to: folder)
        draw(overAddMore("Connect your life", githubTurn, .yourTurn), "30d-your-turn-github-code", to: folder)
        draw(overAddMore("Read and make things", handyTurn, .yourTurn), "30e-your-turn-handy", to: folder)
        draw(overAddMore("Connect your life", chromeTurn, .yourTurn), "30f-your-turn-chrome", to: folder)
        draw(overAddMore("Read and make things", {
            var t = stage3.itemTile("videos", why: ""); t?.state = .done; t?.restart = true; return t
        }(), .added), "30g-added-restart", to: folder)
        // (stage 4c) 30j, Quit and reopen Claude asking first, is gone with
        // its state: the panel has one form, and the button quits at once.
        draw(homeScene { f in
            f.homeModel.useCatalogue(realList)
            var picks: [HomeModel.Tile] = []
            if var t = alertsTurn { t.why = "You want to know when a job finishes."; picks.append(t) }
            if var t = stage3.itemTile("documents", why: "You make PDFs of your pages.") { t.state = .running; t.progress = "Fetching the PDF tools"; picks.append(t) }
            if let t = stage3.itemTile("trips", why: "You said you travel most months.") { picks.append(t) }
            f.homeModel.tiles = picks
        }, "30h-home-waiting-and-adding", to: folder)
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Connect your life")
            f.homeModel.chosen = [alertsTurn, githubTurn].compactMap { $0 }
        }, "30i-add-more-waiting-rows", to: folder)
        draw(homeScene { f in
            var t = sample; t[0].state = .done; t[1].state = .handedOver; t[2].state = .failed
            f.homeModel.tiles = t
        }, "09-home-states", to: folder)
        draw(homeScene { _ in }, "10-home-nothing-waiting", to: folder)
        draw(homeScene { $0.homeModel.tiles = sample; $0.homeModel.assistant = .both }, "08b-home-waiting-both", to: folder)
        draw(homeScene { $0.homeModel.assistant = .chatgpt }, "10b-home-chatgpt", to: folder)
        // (v0.13.0) A wiki in the group's Hub: "Open the hub" in the corner,
        // above "Check my wiki". Made up, as every scene here is.
        let sampleHub = Hub.Linked(folder: URL(fileURLWithPath: "/tmp/moblee-gallery/Wiki/hub"), name: "Moblee Hub",
                                   me: "sam", keeper: "kim", keeperName: "Kim")
        // (stage 4c) Drawn with More open, where being in a Hub shows (its
        // "Open the hub" line); the home screen itself is unchanged by it,
        // so until now 10c was the same picture as 10.
        draw(homeScene { f in
            f.homeModel.hub = sampleHub
            f.homeModel.menuOpen = true
        }, "10c-home-in-a-hub", to: folder)
        // (0.16.0) The corner menu, open, with everything it can hold at once:
        // the hub, Check my wiki, the assistant with Change and Prove the
        // guard, a newer Moblee, Bigger text and the example wiki.
        draw(homeScene { f in
            f.homeModel.tiles = sample; f.homeModel.assistant = .both
            f.homeModel.hub = sampleHub; f.homeModel.newerRelease = "0.9.3"
            f.homeModel.menuOpen = true
        }, "10d-home-menu-open", to: folder)
        // (0.16.0) Claude's settings file cannot be read: one quiet line under
        // the sentence, with Check my wiki, and no claim that the guard is off.
        draw(homeScene { f in
            f.homeModel.tiles = sample; f.homeModel.unreadableSettingsOf = "Claude"; f.homeModel.safetyUnknown = true
        }, "10e-home-cannot-tell", to: folder)
        draw(homeScene { f in f.mode = .update; f.askingAssistant = true }, "15a-update-asks-assistant", to: folder)
        // a wiki that a newer Moblee made: no Change, and no Repair from this app.
        // (stage 4c) Drawn as Settings, where it shows (Change greyed, and
        // why); the home screen does not change for it, so until now 08c was
        // the same picture as 08b.
        drawSettings(homeScene { f in
            f.homeModel.tiles = sample; f.homeModel.assistant = .both
            f.homeModel.wikiVersion = "0.9.1"; f.homeModel.packVersion = "0.9.0"
        }, "08c-home-wiki-newer", to: folder)
        draw(homeScene { f in
            f.homeModel.wikiVersion = "0.9.1"; f.homeModel.packVersion = "0.9.0"
            f.homeModel.safetyOff = true; f.homeModel.needsRepair = true
        }, "12b-home-repair-wiki-newer", to: folder)
        draw(homeScene { $0.homeModel.wikiVersion = "0.7.0" }, "11-home-update", to: folder)
        // a newer Moblee published: one quiet line, bottom left, on the ordinary
        // home screen; and not over an update this app can already make
        draw(homeScene { f in
            f.homeModel.tiles = sample; f.homeModel.newerRelease = "0.9.3"
        }, "08d-home-newer-release", to: folder)
        // (stage 2) The Settings window: as an owner on Claude meets it; with a
        // newer Moblee and an owner on both (so Test the guard is there too);
        // and opened while another screen has the main window, which greys
        // the three that open from the home screen and says why.
        drawSettings(homeScene { $0.homeModel.tiles = sample }, "40a-settings", to: folder)
        drawSettings(homeScene { f in
            f.homeModel.tiles = sample; f.homeModel.assistant = .both; f.homeModel.newerRelease = "0.9.3"
        }, "40b-settings-newer-release-both", to: folder)
        drawSettings(homeScene { f in
            f.homeModel.tiles = sample; f.homeModel.addMoreOpen = true
        }, "40c-settings-away-from-home", to: folder)
        draw(homeScene { f in
            f.homeModel.wikiVersion = "0.7.0"; f.homeModel.newerRelease = "0.9.3"
        }, "11b-home-update-newer-release-hidden", to: folder)
        draw(homeScene { $0.homeModel.needsRepair = true }, "12-home-repair", to: folder)
        // (0.18.3) The wiki's history cannot be read and Moblee kept a copy:
        // Put back, with no Not now; and after a Put back that did not work,
        // a way forward and a Not now.
        draw(homeScene { f in
            f.homeModel.historyLost = true; f.homeModel.needsRepair = true
        }, "12d-home-repair-history", to: folder)
        draw(homeScene { f in
            f.homeModel.historyLost = true; f.homeModel.needsRepair = true; f.homeModel.repairFailed = true
        }, "12e-home-repair-history-failed", to: folder)
        // (v0.9.4) A skill wearing a Moblee name that no Moblee left here: named,
        // with what to do, in place of a Repair that could never succeed.
        draw(homeScene { $0.homeModel.foreignSkills = ["companion"] }, "12c-home-skill-not-moblees", to: folder)
        // (stage 2, adding) The add panels of drawings A-05 to A-08, a sheet over
        // the screen they were opened from, under the old pictures' names so
        // that whatever reads them still finds them: Before for an item added
        // in a black window, Before for clicks inside Claude that can cost
        // money, and Your turn for Google's.
        draw(panelScene(sample[1], .before), "13-explain-terminal", to: folder)
        draw(panelScene(sample[2], .before), "14-explain-clicks", to: folder)
        draw(panelScene(google, .yourTurn) { $0.homeModel.tiles = [google] }, "14b-explain-google", to: folder)
        draw(homeScene { f in var g = google; g.state = .handedOver; f.homeModel.tiles = [g] }, "14c-google-handed-over", to: folder)
        var made = HomeModel.Tile(kind: .skill, key: "gym-log", title: "A skill Claude wrote: gym-log",
                                  why: "You asked to log gym sets by saying log gym.",
                                  detail: "Logs the owner's gym sets to the Gym Log page when they say log gym.",
                                  how: .silent, paid: false)
        made.files = ["SKILL.md"]
        made.body = "When the owner says log gym, ask for each exercise, the weight and the sets, and add one line for each to the Gym Log page, with the date."
        var bad = HomeModel.Tile(kind: .skill, key: "brain", title: "A skill Claude wrote: brain",
                                 why: "A better brain.", detail: "", how: .silent, paid: false)
        bad.state = .blocked
        bad.note = "“brain” is the name of one of Moblee's own skills, so this skill needs a different name."
        draw(homeScene { $0.homeModel.tiles = [made, bad] }, "16-home-skills", to: folder)
        draw(panelScene(made, .before) { $0.homeModel.tiles = [made] }, "17-explain-skill", to: folder)
        draw(homeScene { $0.homeModel.listUnreadable = true }, "18-home-list-unreadable", to: folder)
        draw(homeScene { f in
            f.mode = .update
            f.install.items = InstallRun.updateItems()
            f.install.phase = .running
            for i in 0..<4 { f.install.items[i].state = .done }
            f.install.items[4].state = .running
        }, "15-update-running", to: folder)
        // (v0.9.4) How an update ENDS. Only the running state was ever drawn,
        // so four sentences an owner meets at the end of an update had never
        // been looked at once — the refused-commit one is three lines long.
        func updateScene(_ configure: @escaping (Flow) -> Void) -> Flow {
            homeScene { f in
                f.mode = .update
                f.install.items = InstallRun.updateItems()
                for i in f.install.items.indices { f.install.items[i].state = .done }
                configure(f)
            }
        }
        draw(updateScene { $0.install.phase = .finished }, "15b-update-finished", to: folder)
        draw(updateScene { f in f.install.phase = .finished; f.install.partial = true; f.install.partialSteps = ["skills"] },
             "15c-update-finished-partial", to: folder)
        draw(updateScene { f in f.install.needsCommit = true; f.install.phase = .needsCommit },
             "15d-update-refused", to: folder)
        draw(updateScene { f in
            f.install.items[4].state = .failed
            f.install.phase = .failed(why: "skills")
        }, "15e-update-failed", to: folder)
        // (0.18.4) The wiki is on a newer Moblee: nothing was started.
        draw(homeScene { f in
            f.mode = .update
            f.install.items = InstallRun.updateItems()
            f.install.phase = .failed(why: "wiki-newer")
        }, "15g-update-wiki-newer", to: folder)
        // A finished update
        // with a job paused at home: the home screen's words under the
        // sentence, Show me as the main button, and the films quiet.
        draw(updateScene { f in
            f.install.phase = .finished
            var paused = HomeModel.Tile(kind: .job, key: "tides", title: "Tide Times", why: HomeModel.jobChangedLine,
                                        detail: "It does not run until then", how: .silent, paid: false)
            paused.again = true; paused.fromPin = true
            f.homeModel.tiles = [paused]
        }, "15f-update-finished-needs-you", to: folder)

        // (stage 2, adding) The black window's three steps, once one at a time
        // (v0.9.4), are the Your turn panel's three numbered lines now (A-07);
        // and the row that waits while the owner is there.
        draw(panelScene(sample[1], .yourTurn), "13b-explain-terminal-two", to: folder)
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Read and make things")
            if var v = f.homeModel.itemTile("videos", why: "") { v.state = .handedOver; v.asked = "add-more"; f.homeModel.chosen = [v] }
        }, "13c-explain-terminal-three", to: folder)

        // (v0.9.5) The ring on two of the new listen controls: the one on a
        // tile, which is the smallest control on the busiest screen, and the one
        // at the end of a Trust step, which is the smallest of all. A ring round
        // a 16-point symbol has to be seen in light and in dark, and it has to
        // clear the card's own edge and the words beside it, and no picture file
        // could show either until now.
        // (0.16.0) The cards have no speaker of their own now; the ring is
        // drawn on the one read-aloud in the corner, the smallest control on
        // the home screen.
        FocusedControl.drawnRing = "read-aloud"
        draw(homeScene { $0.homeModel.tiles = sample }, "22a-keyboard-ring-corner", to: folder)
        // (stage 2, first run) The steps have no speakers of their own now; the
        // ring is drawn on Open ChatGPT, beside the main button. The picture's
        // name is kept for whatever reads the pictures.
        FocusedControl.drawnRing = "open-chatgpt"
        draw(scene(.trust) { f in
            f.assistant = .chatgpt; f.trustStart = .steps
            f.install.vaultPath = "/Users/sam/Wiki/Sam Wiki"
        }, "22b-keyboard-ring-listen-step", to: folder)

        // (v0.9.4) The ring that says which control the keyboard is on, on the
        // kinds of control that could not be reached by the keyboard at
        // all until now: a tile's own button, the quiet "Not now", and one of
        // the three cards on the question of which assistant. Drawn
        // in light and in dark, because a ring nobody can see is no ring.
        FocusedControl.drawnRing = RequestTile.buttonId(sample[1])
        draw(homeScene { $0.homeModel.tiles = sample }, "20a-keyboard-ring-tile", to: folder)
        FocusedControl.drawnRing = AddPanel.quietId
        draw(panelScene(sample[1], .before), "20b-keyboard-ring-not-now", to: folder)
        // The screen nobody can skip: Next is greyed out until one of the three
        // is chosen, so a card the keyboard cannot reach shut an owner who
        // cannot use a mouse out of the install altogether. The ring goes round
        // a whole card, which is a much larger thing than the other two, and is
        // drawn here so it can be looked at.
        FocusedControl.drawnRing = "assistant-claude"
        draw(scene(.assistant) { $0.ownerName = "Sam" }, "20c-keyboard-ring-assistant", to: folder)
        FocusedControl.drawnRing = nil

        // (v0.9.5) Something dropped on Moblee: the receipt, and the two
        // refusals that matter most. The states are only reachable by really
        // dropping a file on a real window, so, like the move screen's, the only
        // way to read their words was to set them here. The made-up names are
        // nobody's: a gym plan and a scan, the same sort of thing the sample
        // tiles above are about.
        func dropScene(_ landing: Inbox.Landing) -> Flow {
            let f = Flow(); f.mode = .home; f.homeModel.loaded = true
            Dropped.shared.showing = landing
            return f
        }
        draw(dropScene(Inbox.Landing(landed: ["Gym plan.pdf"])), "21a-drop-receipt-one", to: folder)
        // Five landed and one turned away, which puts every part of the receipt
        // on one picture: the count in the sentence, the clause about the one
        // that did not go, four names, the line that says how many more there
        // were, and a refused line with its reason.
        draw(dropScene(Inbox.Landing(
            landed: ["Gym plan.pdf", "Scan 1.pdf", "Scan 2.pdf", "Notes.txt", "Recipe.md"],
            turnedAway: [.init(name: "Holiday film.mov", why: .tooBig)])),
             "21b-drop-receipt-several", to: folder)
        draw(dropScene(Inbox.Landing(wholeDrop: .noWikiYet)), "21c-drop-no-wiki", to: folder)
        draw(dropScene(Inbox.Landing(wholeDrop: .isAFolder)), "21d-drop-folder", to: folder)
        Dropped.shared.showing = nil

        // (v0.9.6) The example wiki, being read. Four screens, because those are
        // the four states an owner meets: the page it opens on (`Welcome.md`, not
        // `Index.md`), a content page with links in the middle of its sentences
        // and the row of buttons under it that the keyboard follows them by, the
        // list of every page for a reader who has lost the thread, and a link
        // that leads nowhere — which the shipped example never contains, so the
        // only way to look at its quiet line is to follow one here.
        //
        // The page chosen is `Bread.md`: it is the page the example is really
        // about, and it is the one that carries every piece of markdown at once —
        // two heading levels, a bullet list, bold, italic, inline code and four
        // links. Each is drawn in light and in dark and mirrored, from the same
        // switches as every other screen.
        func exampleScene(_ configure: (ExampleReader) -> Void = { _ in }) -> Flow {
            let flow = Flow()
            flow.mode = .home
            flow.homeModel.loaded = true
            flow.openExample()
            if let reader = flow.example { configure(reader) }
            return flow
        }
        draw(exampleScene(), "23a-example-welcome", to: folder)
        draw(exampleScene { $0.follow("Bread") }, "23b-example-page", to: folder)
        draw(exampleScene { $0.openPages() }, "23c-example-pages", to: folder)
        // A page name the example has none of. The words say "That page is not in
        // the example." and the owner is left exactly where they were.
        draw(exampleScene { $0.follow("Porridge") }, "23d-example-link-missing", to: folder)

        // (v0.9.6) The check-up an owner runs themselves. Its states are only
        // reachable by really running the pack's check-up against a real wiki, so
        // they are set here to be looked at: while it runs, a wiki that looks
        // healthy, a wiki with things to look at, and the two refusals that matter
        // most — no wiki on the Mac at all, and a Moblee that cannot find its own
        // check-up. The findings on the cards are made up and are of the setup
        // only; nothing on them is anybody's.
        func clinicScene(_ state: Clinic.State) -> Flow {
            let f = Flow()
            f.mode = .clinic
            f.homeModel.loaded = true
            f.homeModel.wikiVersion = "0.9.6"; f.homeModel.packVersion = "0.9.6"
            f.clinic.state = state
            return f
        }
        // (v0.10.0) Both cards carry the end-of-reply save's line, because a
        // line that no fixture sets is drawn in none of the gallery's screens
        // and so is never looked at in any text size, mode or direction. The
        // healthy card takes the longest of the three wordings, which is the
        // one that would be cut off first.
        let healthyCard = Clinic.Card(
            lines: ["Moblee health card, 26 September 2026"],
            state: "healthy",
            headline: "This wiki looks healthy. Nothing was found to be wrong.",
            saving: "Whether the wiki saves itself after every reply cannot be told from here.",
            actions: ["Nothing to do. Run the check-up again next month."])
        let poorlyCard = Clinic.Card(
            lines: ["Moblee health card, 26 September 2026"],
            state: "unwell",
            headline: "This wiki needs attention: 4 things to look at. 1 more could not be checked.",
            saving: "The wiki does not save itself after every reply.",
            wrong: [.init(code: "F13", line: "The wiki is in the Desktop folder, which iCloud copies."),
                    .init(code: "F29", line: "macOS stops jobs that run on their own from reading that folder."),
                    .init(code: "F02", line: "The delete guard is an older copy than this Moblee's.")],
            wrongTotal: 4,
            unchecked: [.init(code: "F36", line: "Whether the guard is trusted cannot be seen from here.")],
            uncheckedTotal: 1,
            actions: ["Open the Moblee app: it offers Put back, or the update, when it can help."])
        draw(clinicScene(.running), "24a-clinic-running", to: folder)
        draw(clinicScene(.finished(.init(card: healthyCard,
                                         savedAs: "clinic-report-sam-checkup-2026-09-24.md"))),
             "24b-clinic-healthy", to: folder)
        draw(clinicScene(.finished(.init(card: poorlyCard,
                                         savedAs: "clinic-report-sam-checkup-2026-09-24.md"))),
             "24c-clinic-problems", to: folder)
        draw(clinicScene(.noWiki), "24d-clinic-no-wiki", to: folder)
        // (v0.13.0) In a Hub: the card's Hub line, the send button under the
        // card, and the two things the screen can say after the press.
        var hubCard = healthyCard
        hubCard.hub = "The wiki is in Moblee Hub as sam; the Hub's page is version 1.1.2."
        func hubClinic(_ result: Hub.SendResult?) -> Flow {
            let f = clinicScene(.finished(.init(card: hubCard, savedAs: "clinic-report-sam-checkup-2026-10-24.md")))
            f.homeModel.hub = sampleHub
            f.clinic.sendResult = result
            return f
        }
        draw(hubClinic(nil), "24i-clinic-in-a-hub", to: folder)
        draw(hubClinic(.sent), "24j-clinic-sent-to-keeper", to: folder)
        draw(hubClinic(.savedNotSent), "24k-clinic-not-sent-yet", to: folder)
        draw(clinicScene(.couldNotCheck(.noCheckup, savedAs: "clinic-report-sam-checkup-2026-09-24.md")),
             "24e-clinic-no-checkup", to: folder)
        // And the home screen with a dropped file still copying, where "Check my
        // wiki" is greyed: the one state of that button an owner can actually
        // meet and the only one worth looking at, since a repair takes the whole
        // corner away instead.
        AppDelegate.dropsInFlight += 1
        // (0.16.0) "Check my wiki" is inside the corner menu, so it is drawn open.
        draw(homeScene { $0.homeModel.tiles = sample; $0.homeModel.menuOpen = true },
             "24f-home-check-my-wiki-while-busy", to: folder)
        AppDelegate.dropsInFlight -= 1

        // (0.17.0) Dictation, drawn from the pack's own list. (stage 2, adding)
        // Its six cards are one add flow now, the item drawings A-05 to A-08
        // draw: Before, Your turn (Handy's three), the row waiting for the
        // owner, Added, the row when the black window did not finish, and
        // Before over the home screen's card. Under the old six names.
        let dictation = HomeModel()
        dictation.useCatalogue(realList)
        let dictTile = dictation.itemTile("dictation", why: "")
        func dictationScene(_ step: Int) -> Flow {
            if step == 5 {
                return homeScene { f in
                    f.homeModel.useCatalogue(realList)
                    if let t = dictTile { f.homeModel.tiles = [t]; f.homeModel.explaining = t; f.homeModel.addStage = .before }
                }
            }
            return addMoreScene { f in
                f.homeModel.addMoreSection = .group("Read and make things")
                guard var t = dictTile else { return }
                t.asked = "add-more"
                switch step {
                case 0: f.homeModel.explaining = t; f.homeModel.addStage = .before
                case 1: f.homeModel.chosen = [t]; f.homeModel.explaining = t; f.homeModel.addStage = .yourTurn
                case 2: t.state = .handedOver; f.homeModel.chosen = [t]
                case 3: t.state = .done; f.homeModel.chosen = [t]; f.homeModel.explaining = t; f.homeModel.addStage = .added
                default: t.state = .failed
                    t.note = t.how == .terminal ? HomeModel.terminalDidNotFinish : HomeModel.handoffDidNotFinish
                    f.homeModel.chosen = [t]
                }
            }
        }
        for step in 0..<6 {
            draw(dictationScene(step), "27\(["a", "b", "c", "d", "e", "f"][step])-dictation-card-\(step + 1)", to: folder)
        }
        // The sidebar setup's three steps, said to Claude in its Code tab: its
        // Your turn panel (stage 2, adding).
        let sidebarTile = dictation.itemTile("sidebar", why: "")
        draw(homeScene { f in
            f.homeModel.useCatalogue(realList)
            if let t = sidebarTile { f.homeModel.tiles = [t]; f.homeModel.explaining = t; f.homeModel.addStage = .yourTurn }
        }, "27g-explain-say-sidebar", to: folder)
        // Its row in Add more on a wiki not in the Hub: "Needs the Hub first"
        // where Add would be.
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Looking after the wiki")
        }, "27h-add-more-sidebar-needs-hub", to: folder)
        // An owner on ChatGPT alone: the one group that works for them, with
        // dictation in it, and the line under the groups naming its row.
        draw(addMoreScene { f in
            f.homeModel.assistant = .chatgpt
            f.homeModel.addMoreSection = .group("Read and make things")
        }, "27i-add-more-chatgpt-dictation", to: folder)
        // The Hub's waiting line in the corner menu: saves of notes and recipes,
        // with Bring them in; and saves that change the Hub's programs, which
        // have no button and send the owner to the assistant. Set by hand, as a
        // practice run never asks GitHub.
        func hubWaitingScene(code: Bool) -> Flow {
            homeScene { f in
                f.homeModel.tiles = sample
                f.homeModel.hub = sampleHub
                f.homeModel.menuOpen = true
                HubWatch.shared.drawAs(waiting: Hub.Incoming(saves: 3, who: ["kim", "alex"], changesCode: code,
                                                             upstream: "0000000000000000000000000000000000000000"))
            }
        }
        draw(hubWaitingScene(code: false), "27j-home-menu-hub-waiting", to: folder)
        draw(hubWaitingScene(code: true), "27k-home-menu-hub-waiting-code", to: folder)
        HubWatch.shared.drawAs(waiting: nil)
        // (0.17.0 review) A switched-on job whose files changed since: its tile
        // says "Switch on again", with the first sentence of its last refusal
        // underneath, as `HomeModel.markAgain` sets it from the job's own record.
        var jobAgain = HomeModel.Tile(kind: .job, key: "tides", title: "Tide Times",
                                      why: HomeModel.jobChangedLine,
                                      detail: "Not run: its program has changed since this job was switched on.",
                                      how: .silent, paid: false)
        jobAgain.again = true
        jobAgain.fromPin = true
        draw(homeScene { $0.homeModel.tiles = [jobAgain] }, "27l-home-job-switch-on-again", to: folder)
        // (0.18.4) A job to switch on for the first time, with the line about
        // the Mac's own notice; and that line on the weekly check's Before.
        var jobNew = HomeModel.Tile(kind: .job, key: "tides", title: "Switch on Tide Times",
                                    why: "You asked for the tides each morning.",
                                    detail: "Runs on its own while this Mac is awake; a missed hour runs at the next wake",
                                    how: .silent, paid: false)
        jobNew.notice = HomeModel.jobNotice
        draw(homeScene { $0.homeModel.tiles = [jobNew] }, "27m-home-job-switch-on", to: folder)
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Looking after the wiki")
            if let t = f.homeModel.itemTile("weekly", why: "") { f.homeModel.explaining = t; f.homeModel.addStage = .before }
        }, "27n-explain-weekly-check", to: folder)

        // (next release) A wiki already on this Mac: the chooser, the report in
        // each of its states, the question, and the run. Made up, as every
        // scene here is; the folders named are in a home folder that is nobody's.
        let adoptScenes = AdoptPictures(home: URL(fileURLWithPath: "/Users/sam", isDirectory: true))
        for (name, configure) in adoptScenes.scenes {
            draw(adoptScenes.flow(configure), name, to: folder)
        }
        draw(scene(.promise) { f in
            f.ownerName = "Sam"
            f.chosenPlace = ("Sam Wiki 2", f.home.appendingPathComponent("Wiki/Sam Wiki 2", isDirectory: true))
            f.adopt.found = [AdoptModel.Found(path: f.home.appendingPathComponent("Wiki/Sam Wiki").path, name: "Sam Wiki",
                                              version: "0.17.2", pages: 214, current: false, untouched: false)]
        }, "28r-promise-name-taken", to: folder)

        // (v0.9.4) And the same screens at the biggest size an owner can set,
        // on the smallest window that size can be shown in. The three hardest
        // are drawn: three cards side by side, one card alone, and the longest
        // sentence in the app. Nothing here touches what the owner has set.
        let started = TextSize.shared.step
        // (0.18.0) The two rebuilt screens at the biggest of the five steps, on
        // the smallest window they can be shown in; the rest at the biggest of
        // the three steps they were laid out for.
        TextSize.shared.drawAt(.largest)
        draw(homeScene { $0.homeModel.tiles = sample }, "19a-biggest-home-waiting", to: folder)
        draw(scene(.welcome), "19w-biggest-welcome", to: folder)
        drawSettings(homeScene { $0.homeModel.tiles = sample }, "40d-settings-biggest", to: folder)
        // (stage 2, adding) Add more and its panels at the largest step, on the
        // smallest window it can be shown in (860 by 648 inside the toolbar).
        draw(addMoreScene(readAndMake), "19z1-largest-add-more", to: folder)
        draw(addMoreScene { f in
            readAndMake(f)
            if let t = dictTile { f.homeModel.explaining = t; f.homeModel.addStage = .before }
        }, "19z2-largest-add-before", to: folder)
        draw(addMoreScene { f in
            readAndMake(f)
            if let t = dictTile { f.homeModel.explaining = t; f.homeModel.addStage = .yourTurn }
        }, "19z3-largest-add-your-turn", to: folder)
        // (stage 4b, dark review H2) The rest at the true largest step too,
        // where until now they were drawn one step below it.
        TextSize.shared.drawAt(.largest)
        draw(addMoreScene { f in
            f.homeModel.addMoreSection = .group("Connect your life")
        }, "19j-biggest-add-more", to: folder)
        draw(panelScene(sample[1], .before), "19b-biggest-explain-terminal", to: folder)
        draw(updateScene { f in f.install.needsCommit = true; f.install.phase = .needsCommit },
             "19c-biggest-update-refused", to: folder)
        // (v0.9.5) And the four screens that carry the most listen controls, at
        // the biggest size an owner can set, because that is where a screen full
        // of small controls comes apart if it is going to. The Trust steps have
        // one at the end of each of five lines on one card; the hand-off has one
        // on each of three cards and one under them; the check-up has one on each
        // of three cards; and the drop receipt has one on a card of names beside
        // a card that is as tall as its own list.
        draw(scene(.trust) { f in
            f.assistant = .chatgpt; f.trustStart = .steps
            f.install.vaultPath = "/Users/sam/Wiki/Sam Wiki"
        }, "19d-biggest-trust-steps", to: folder)
        draw(scene(.handoff) { f in
            f.ownerName = Self.arabicName
            f.install.vaultPath = "/Users/sam/Wiki/\(Self.arabicName) Wiki"
        }, "19e-biggest-handoff", to: folder)
        draw(scene(.checkup), "19f-biggest-checkup", to: folder)
        Dropped.shared.showing = Inbox.Landing(
            landed: ["Gym plan.pdf", "Scan 1.pdf", "Scan 2.pdf", "Notes.txt", "Recipe.md"],
            turnedAway: [.init(name: "Holiday film.mov", why: .tooBig)])
        draw(homeScene { _ in }, "19g-biggest-drop-receipt", to: folder)
        Dropped.shared.showing = nil
        // (v0.9.6) And the example wiki at the biggest size, which is where a
        // screen made of a page of words comes apart if it is going to: the page
        // and the row of link buttons under it, and the list of nine pages, which
        // is the tallest thing the example draws.
        draw(exampleScene { $0.follow("Bread") }, "19h-biggest-example-page", to: folder)
        draw(exampleScene { $0.openPages() }, "19i-biggest-example-pages", to: folder)
        // (0.17.0) Dictation's six cards at the biggest size, where a card's
        // longer words come apart if they are going to.
        for step in 0..<6 {
            draw(dictationScene(step), "19\(["k", "l", "m", "n", "o", "p"][step])-biggest-dictation-card-\(step + 1)", to: folder)
        }
        // (0.17.0 review) And the job tile that says Switch on again, with its
        // refusal line, which is the longest a tile's words get.
        draw(homeScene { $0.homeModel.tiles = [jobAgain] }, "19q-biggest-home-job-switch-on-again", to: folder)
        // (next release) The new screens at the biggest size: the chooser's
        // three cards, the report with every line it can carry, the question
        // with its warning, the finished run with its line underneath, the
        // promise with a taken name, and the welcome screen's two big buttons.
        for (name, configure) in adoptScenes.scenes where AdoptPictures.biggest[name] != nil {
            draw(adoptScenes.flow(configure), AdoptPictures.biggest[name]!, to: folder)
        }
        draw(scene(.promise) { f in
            f.ownerName = "Sam"
            f.chosenPlace = ("Sam Wiki 2", f.home.appendingPathComponent("Wiki/Sam Wiki 2", isDirectory: true))
            f.adopt.found = [AdoptModel.Found(path: f.home.appendingPathComponent("Wiki/Sam Wiki").path, name: "Sam Wiki",
                                              version: "0.17.2", pages: 214, current: false, untouched: false)]
        }, "19v-biggest-promise-name-taken", to: folder)
        TextSize.shared.drawAt(started)
    }

    private static func rehearse(to folder: URL) {
        let flow = Flow()
        guard flow.isTestMode else {
            print("--rehearse only runs with --home <practice folder>; nothing was done.")
            exit(2)
        }
        guard let pack = flow.bundledPack else {
            print("no pack found inside the app (or at --pack); nothing was done.")
            exit(2)
        }
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        if flow.trimmedName.isEmpty { flow.ownerName = "Sam" }

        let place = flow.freeLocation()
        flow.assistant = .claude
        flow.install.start(home: flow.home, ownerName: flow.trimmedName,
                           wikiName: place.name, location: place.url, bundledPack: pack,
                           assistant: .claude)

        let deadline = Date().addingTimeInterval(180)
        while flow.install.phase == .running && Date() < deadline {
            RunLoop.main.run(until: Date().addingTimeInterval(0.1))
        }

        flow.step = .build
        draw(flow, "rehearsal-build", to: folder)
        flow.step = .handoff
        draw(flow, "rehearsal-handoff", to: folder)

        for item in flow.install.items { print("step \(item.key): \(item.state)") }
        print("phase: \(flow.install.phase)")
        print("wiki: \(flow.install.vaultPath ?? "none")")
        exit(flow.install.phase == .finished ? 0 : 1)
    }
}

/// (0.18.0) The window a picture is drawn in: drawn as the window in use (its
/// title bar and its default button as the owner sees them), but never made
/// the key or the main window, so it takes neither the keyboard nor the menus,
/// and kept wherever it is put, which is outside every screen.
final class PictureWindow: NSWindow {
    static let outOfSight = NSPoint(x: -32000, y: -32000)
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
    override var isKeyWindow: Bool { true }
    override var isMainWindow: Bool { true }
    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect { frameRect }
}

/// (next release) The scenes of "use my existing wiki", drawn at the usual
/// size and (those named in `biggest`) at the biggest. Every folder and name
/// in them is made up.
@MainActor
struct AdoptPictures {
    let home: URL

    func flow(_ configure: (Flow) -> Void) -> Flow {
        let f = Flow()
        f.mode = .adopt
        configure(f)
        return f
    }

    static func found(_ f: Flow) -> [AdoptModel.Found] {
        [AdoptModel.Found(path: f.home.appendingPathComponent("Wiki/Sam Wiki").path, name: "Sam Wiki",
                          version: "0.17.2", pages: 214, current: false, untouched: false),
         AdoptModel.Found(path: f.home.appendingPathComponent("Library/Mobile Documents/iCloud~md~obsidian/Documents/Work Notes").path,
                          name: "Work Notes", version: "0.16.1", pages: 38, current: false, untouched: false),
         AdoptModel.Found(path: f.home.appendingPathComponent("Wiki/Sam Wiki 2").path, name: "Sam Wiki 2",
                          version: "0.17.2", pages: 12, current: false, untouched: true)]
    }

    static func report(_ f: Flow, status: String = "ready", switching: Bool = false) -> AdoptModel.Report {
        var r = AdoptModel.Report(status: status, path: f.home.appendingPathComponent("Wiki/Sam Wiki").path, name: "Sam Wiki")
        r.wikiVersion = "0.17.2"; r.pages = 214
        if switching {
            r.recorded = f.home.appendingPathComponent("Wiki/Sam Wiki 2").path
            r.oldUntouched = true; r.olderThanPack = true; r.hub = true
        }
        return r
    }

    static let biggest: [String: String] = [
        "28a-adopt-chooser-found": "19r-biggest-adopt-chooser",
        "28d-adopt-report-switching": "19s-biggest-adopt-report-switching",
        "28o-adopt-finished": "19t-biggest-adopt-finished",
        "28l-adopt-question-rename-warning": "19u-biggest-adopt-question-warning",
        "28f-adopt-not-arrived": "19x-biggest-adopt-not-arrived",
        "28u-adopt-not-arrived-long-ago": "19y-biggest-adopt-not-arrived-long-ago",
    ]

    var scenes: [(String, (Flow) -> Void)] {
        func run(_ f: Flow, _ phase: InstallRun.Phase) {
            f.adopt.report = Self.report(f, switching: true)
            f.adopt.assistant = .claude
            f.adopt.stage = .running
            f.install.items = InstallRun.adoptItems()
            for i in f.install.items.indices { f.install.items[i].state = .done }
            f.install.phase = phase
        }
        return [
            ("28a-adopt-chooser-found", { f in f.adopt.stage = .chooser; f.adopt.found = Self.found(f) }),
            ("28b-adopt-chooser-none", { f in f.adopt.entry = .welcome; f.adopt.stage = .chooser }),
            // (0.18.1) The look failed or ran out of time on a first run:
            // said, with Look again, never taken as "none here".
            ("28b2-adopt-look-failed", { f in
                f.adopt.entry = .firstRun; f.adopt.takeAnswer([], failed: true); f.adopt.stage = .chooser }),
            ("28c-adopt-looking", { f in f.adopt.entry = .menu; f.adopt.stage = .looking }),
            ("28s-adopt-checking", { f in
                f.adopt.chosen = f.home.appendingPathComponent("Wiki/Sam Wiki"); f.adopt.stage = .checking }),
            ("28d-adopt-report-switching", { f in
                f.adopt.entry = .menu; f.adopt.show(Self.report(f, switching: true)) }),
            ("28e-adopt-report-first", { f in f.adopt.show(Self.report(f)) }),
            ("28f-adopt-not-arrived", { f in
                var r = Self.report(f, status: "not-arrived")
                r.missing = ["wiki/_context.md", "wiki/Identity.md", "scripts/lint-v2.py", "scripts/vault-gate.py"]
                f.adopt.show(r) }),
            // (fix round) No version file and nothing proving one: the line
            // about a wiki made long ago is added.
            ("28u-adopt-not-arrived-long-ago", { f in
                var r = Self.report(f, status: "not-arrived")
                r.missing = ["VERSION", "scripts/"]; r.maybeOld = true
                f.adopt.show(r) }),
            // (fix round) A run that stopped part-way, met again at the next
            // opening: the same report, offering to finish it.
            ("28t-adopt-report-unfinished", { f in
                var r = Self.report(f, switching: true); r.unfinished = true; r.olderThanPack = false
                f.adopt.entry = .menu; f.adopt.show(r) }),
            // (fix round) An older wiki, its tick given: Use it is live.
            ("28v-adopt-report-older-ticked", { f in
                f.adopt.show(Self.report(f, switching: true)); f.adopt.otherMacConfirmed = true }),
            ("28g-adopt-not-moblee", { f in f.adopt.show(Self.report(f, status: "not-moblee")) }),
            ("28h-adopt-newer", { f in f.adopt.entry = .menu; f.adopt.show(Self.report(f, status: "newer")) }),
            ("28i-adopt-unusable", { f in f.adopt.show(Self.report(f, status: "unusable")) }),
            ("28j-adopt-no-answer", { f in
                f.adopt.chosen = f.home.appendingPathComponent("Wiki/Sam Wiki"); f.adopt.stage = .noAnswer }),
            ("28k-adopt-already-in-use", { f in
                var r = Self.report(f); r.isCurrent = true; r.recorded = r.path
                f.adopt.entry = .menu; f.adopt.show(r) }),
            ("28l-adopt-question-rename-warning", { f in
                var r = Self.report(f); r.rulesShape = "chatgpt"
                f.adopt.show(r); f.adopt.assistant = .claude; f.adopt.stage = .question }),
            ("28m-adopt-question-unanswered", { f in f.adopt.show(Self.report(f)); f.adopt.stage = .question }),
            ("28n-adopt-running", { f in
                run(f, .running)
                for i in 3..<f.install.items.count { f.install.items[i].state = .waiting }
                f.install.items[2].state = .running }),
            ("28o-adopt-finished", { f in
                UpdateScreen.drawOldAsPresent = true
                // (stage 4c, screens L1) With the box to stop its jobs unticked,
                // the only case in which any can still name the old wiki.
                run(f, .finished); f.adopt.stopOld = false; f.install.oldWikiJobs = "reader" }),
            ("28p-adopt-failed", { f in
                UpdateScreen.drawOldAsPresent = false
                run(f, .failed(why: "skills")); f.install.items[3].state = .failed }),
            ("28q-adopt-needs-commit", { f in run(f, .needsCommit); f.install.needsCommit = true }),
        ]
    }
}
