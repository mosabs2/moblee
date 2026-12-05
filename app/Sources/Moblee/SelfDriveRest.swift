import SwiftUI
import AppKit

// MARK: - [AREA: the rest] the walk's table for the rest (stage 2)
//
// The example wiki, Check my wiki, drops, repair, the update and another wiki,
// moved here from the old walk onto the new one in stage 2 (see the guide at the
// top of SelfDrive.swift). Walked with `--only rest`, after whatever areas come
// before it; it makes its own wiki through `Walk.ensureWiki` when none did.
//
// Two things the old walk did are not done here, because each would put
// something on the owner's screen: the Dock route through macOS itself (`open
// -a`, which hands a file to the app through Launch Services and can bring it
// forward) and Show the report (which opens Finder). The drop is walked from
// the one door both drop routes come through, `Dropped.arrived`; Show the
// report is checked to be there and never pressed.

@MainActor
enum RestWalk {
    typealias Step = Walk.Step

    static var steps: [Step] { example + checkMyWiki + drops + repair + update + anotherWiki }

    // MARK: places in the practice home

    static func vault(_ w: Walker) -> URL {
        guard let v = HomeModel.existingVault(home: w.flow.home) else { w.fail("there is no wiki in the practice home") }
        return v
    }
    /// The note that tells Claude and the check-up where the Moblee folder is.
    static func pointer(_ w: Walker) -> URL { w.flow.home.appendingPathComponent(".config/moblee/package-path") }
    static func packIsAt(_ w: Walker) -> String {
        ((try? String(contentsOf: pointer(w), encoding: .utf8)) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    }
    static func installedGuard(_ w: Walker) -> URL { w.flow.home.appendingPathComponent(".claude/hooks/bash-guard.py") }
    static func packGuard(_ w: Walker) -> URL { URL(fileURLWithPath: packIsAt(w) + "/safety/bash-guard.py") }
    static func galaxy(_ w: Walker) -> URL { w.flow.home.appendingPathComponent(".claude/skills/galaxy/SKILL.md") }
    static func packGalaxy(_ w: Walker) -> URL { URL(fileURLWithPath: packIsAt(w) + "/skills/galaxy/SKILL.md") }
    static func inbox(_ w: Walker) -> URL { Inbox.rawFolder(in: vault(w)) }
    /// What the owner has, outside the wiki: every drop is copied from here,
    /// and every one of these must still be here, unchanged, at the end.
    static func theirs(_ w: Walker) -> URL { w.flow.home.appendingPathComponent("what the owner has", isDirectory: true) }
    static func gymPlan(_ w: Walker) -> URL { theirs(w).appendingPathComponent("Gym plan.md") }

    /// The home screen loaded afresh over the wiki, as at the app's next opening.
    static func reloadHome(_ w: Walker) async {
        w.flow.homeModel.load(home: w.flow.home, bundledPack: w.flow.bundledPack)
        w.flow.mode = .home
        let by = Date().addingTimeInterval(30)
        while !w.flow.homeModel.loaded && Date() < by { await w.pause(0.2) }
    }

    /// A screen's sentence says exactly this. Every headline in the tree is
    /// looked at, not only the last: in the off-screen window a screen faded
    /// out (a drop's receipt arrives with a fade) is never let go of, because
    /// the fade has no screen to be timed against, so the screen before can
    /// still be in the tree behind the one in front. (The home and welcome
    /// steps meet no fade, so `.screen` serves them.)
    static func shows(_ w: Walker, _ sentence: String?) -> Bool {
        guard let sentence else { return false }
        return w.nodes().contains { $0.id == "headline" && $0.words == sentence }
    }

    /// The receipt showing, in the screen's own words and with its own button.
    static func receiptSays(_ w: Walker) -> Bool {
        guard let landing = Dropped.shared.showing else { return false }
        return shows(w, LongSentence.split(Inbox.sentence(for: landing, talksTo: Dropped.shared.talksTo)).headline)
            && w.label(of: "main-button")?.contains(DropScreen.buttonTitle(for: landing)) == true
    }

    // MARK: the example wiki, from More

    static var example: [Step] {
        [
            .act("the home screen, with a wiki") { w in await Walk.ensureWiki(w) },
            .check("the app carries the example wiki") { w in w.flow.hasExample },
            .act("the example wiki's line in More is chosen") { w in
                Walk.menuLines(w).first { $0.id == HomeMenu.exampleId && $0.enabled }?.run()
            },
            .check("the example opens on its first page, under that page's own title", within: 5) { w in
                w.flow.example?.showing == .page(ExamplePages.firstPage)
                    && shows(w, w.flow.example?.title(of: ExamplePages.firstPage))
            },
            .sees("and the line saying whose wiki this is", ExampleReader.chrome),
            .lacks("the first page has no way back", "back"),
            .has("Close the example is the main button", "main-button", label: ExampleReader.closeWords),
            .has("and All pages beside it", ExampleScreen.allPagesId, label: ExampleReader.pagesWords),
            .check("every page the first one links to is a button under it, by name") { w in
                let links = w.flow.example?.linksOn(ExamplePages.firstPage) ?? []
                return !links.isEmpty && links.allSatisfy { w.has(ExampleScreen.linkId($0)) }
            },
            .lacks("and no small speaker is left on it", "listen-example-chrome"),
            .check("the example is drawn in the rebuilt screens' window") { w in
                RootContent.rebuilt(flow: w.flow, home: w.flow.homeModel)
            },
            .act("the first link is noted, and where the install stands") { w in
                w.noted["link"] = w.flow.example?.linksOn(ExamplePages.firstPage).first ?? "Bread"
                w.noted["step"] = "\(w.flow.step)"
            },
            .check("pressing the first link's button opens its page", within: 5) { w in
                let link = w.noted["link"] ?? "Bread"
                if w.flow.example?.showing != .page(link) { w.press(ExampleScreen.linkId(link)) }
                return w.flow.example?.showing == .page(link)
                    && shows(w, w.flow.example?.title(of: link))
            },
            .has("and now the toolbar has a way back", "back"),
            .press("Back is pressed", "back"),
            .check("and goes back to the page before, not back through the install", within: 5) { w in
                w.flow.example?.showing == .page(ExamplePages.firstPage) && "\(w.flow.step)" == w.noted["step"]
            },
            .press("All pages is pressed", ExampleScreen.allPagesId),
            .check("and the list of every page opens, each page on it by name", within: 5) { w in
                guard let r = w.flow.example, r.showing == .pages else { return false }
                return shows(w, ExampleReader.pagesSentence)
                    && r.pages.inOrder.allSatisfy { w.has(ExampleScreen.pageId($0)) }
            },
            .lacks("and the list has no All pages of its own", ExampleScreen.allPagesId),
            .press("a page on the list is pressed", ExampleScreen.pageId("Bread")),
            .check("and that page opens", within: 5) { w in w.flow.example?.showing == .page("Bread") },
            .check("nothing spoke inside the example unasked") { w in
                Speaker.shared.timesAsked <= w.readPresses && Speaker.shared.speakingId == nil
            },
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the whole page, its links and the buttons") { w in
                guard let r = w.flow.example else { return false }
                return Speaker.shared.speakingId == ScreenReader.id
                    && ScreenReader.shared.speech == ExampleScreen.speech(page: "Bread", reader: r)
            },
            .press("pressed again", ScreenReader.id),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },
            .key("Escape is pressed", .escape, taken: false),
            .check("and does nothing, as the example has no quiet button", within: 1) { w in
                w.flow.example?.showing == .page("Bread")
            },
            .act("the words are made as big as they go") { w in
                for _ in 0..<6 where TextSize.shared.step.up != nil { _ = w.press("bigger-text"); await w.pause(0.3) }
            },
            .check("the words reach the largest step") { _ in TextSize.shared.step == .largest },
            .has("and Close the example is still on the screen", "main-button", label: ExampleReader.closeWords, within: 4),
            .has("and so is the page", "example-page"),
            .act("and the words come back to normal") { w in
                for _ in 0..<6 where TextSize.shared.step.down != nil { _ = w.press("text-smaller"); await w.pause(0.3) }
            },
            .check("the words are back at normal") { _ in TextSize.shared.step == .normal },
            .key("Return is pressed", .return),
            .check("and presses Close the example, which puts the owner back on the home screen", within: 5) { w in
                w.flow.example == nil && w.flow.mode == .home
            },
        ]
    }

    // MARK: Check my wiki, from More

    static var checkMyWiki: [Step] {
        [
            .act("Check my wiki is chosen in More") { w in
                Walk.menuLines(w).first { $0.id == "check-wiki" && $0.enabled }?.run()
            },
            .check("and the check-up opens, and is working or done", within: 6) { w in
                guard w.flow.mode == .clinic else { return false }
                switch w.flow.clinic.state {
                case .running, .finished: return Clinic.sentence(for: .running).hasPrefix("Checking your wiki")
                default: return false
                }
            },
            .check("the check-up finishes and the owner is told what was found, in the screen's own words",
                   within: 60) { w in
                guard case .finished = w.flow.clinic.state else { return false }
                return shows(w, LongSentence.split(Clinic.sentence(for: w.flow.clinic.state)).headline)
            },
            .check("the report is in the wiki's raw folder, with nothing of the owner's Mac in it") { w in
                guard case .finished(let done) = w.flow.clinic.state, let saved = done.savedAs else { return false }
                let body = (try? String(contentsOf: vault(w).appendingPathComponent("raw/" + saved), encoding: .utf8)) ?? ""
                return body.contains("do_not_ingest: true") && body.contains("## 2. The owner's answers")
                    && !body.contains(w.flow.home.path)
            },
            .has("the health card is on the screen", "health-card"),
            .has("Done is the main button", ClinicScreen.doneId, label: "Done"),
            .has("and Show the report beside it, which the walk never presses (it opens Finder)",
                 ClinicScreen.reportId, label: Clinic.reportTitle),
            .lacks("and nothing is a quiet button", "quiet"),
            .press("Read to me is pressed", ScreenReader.id),
            .check("and reads the sentence, the whole card and the buttons") { w in
                guard case .finished(let done) = w.flow.clinic.state else { return false }
                let said = ScreenReader.shared.speech.plain
                return Speaker.shared.speakingId == ScreenReader.id
                    && said.contains(ClinicScreen.said(done.card, saved: done.savedAs != nil))
                    && said.hasSuffix("Buttons: \(Clinic.reportTitle), and Done.")
            },
            .press("pressed again", ScreenReader.id),
            .check("it stops") { _ in Speaker.shared.speakingId == nil },
            .key("Return is pressed", .return),
            .check("and presses Done, which puts the owner back on the home screen", within: 5) { w in
                w.flow.mode == .home
            },
        ]
    }

    // MARK: drops

    /// (v0.9.5) Something dropped on Moblee, into the real wiki the walk made,
    /// through `Dropped.arrived`, the one door the window's own `onDrop` and
    /// the Dock icon's `application(_:open:)` both come through. The piece
    /// between a drag and this door is checked in `LogicCheck` against item
    /// providers of the shape macOS really sends.
    static var drops: [Step] {
        [
            .act("a file of the owner's, outside the wiki, is dropped on Moblee") { w in
                try? FileManager.default.createDirectory(at: theirs(w), withIntermediateDirectories: true)
                try? "sets and reps\n".write(to: gymPlan(w), atomically: true, encoding: .utf8)
                Dropped.shared.arrived(files: [gymPlan(w)], text: nil)
            },
            .check("it lands in the wiki's inbox, a copy byte for byte", within: 15) { w in
                Dropped.shared.showing?.landed == ["Gym plan.md"]
                    && (try? Data(contentsOf: inbox(w).appendingPathComponent("Gym plan.md")))
                        == (try? Data(contentsOf: gymPlan(w)))
            },
            .check("and the receipt is on the window, in the screen's own words, with Done", within: 5) { w in
                receiptSays(w)
            },
            .sees("and the name is on the card", "Gym plan.md"),
            .check("and the receipt is drawn in the rebuilt screens' window") { w in
                RootContent.rebuilt(flow: w.flow, home: w.flow.homeModel)
            },
            // Read to me is not pressed here. The receipt arrives with a fade,
            // and in the off-screen window a fade has no screen to be timed
            // against, so the screen it replaced is let go of only at the next
            // change, and its going stops any reading that change began. What
            // Read to me would read is checked instead; pressing it is walked
            // on the example and on Check my wiki.
            .check("Read to me would read the sentence, the name and the button") { _ in
                guard let landing = Dropped.shared.showing else { return false }
                return ScreenReader.shared.speech == DropScreen.speech(for: landing, talksTo: Dropped.shared.talksTo)
            },
            .has("and it can be pressed", ScreenReader.id, enabled: true),
            .key("Return is pressed", .return),
            .check("and presses Done, which puts the owner back on the home screen they were on", within: 5) { w in
                Dropped.shared.showing == nil && w.flow.mode == .home
            },
            .act("four files are let go over Moblee at once, which is one drop") { w in
                let four = (1...4).map { theirs(w).appendingPathComponent("Together \($0).pdf") }
                for (at, one) in four.enumerated() { try? "scan \(at + 1)\n".write(to: one, atomically: true, encoding: .utf8) }
                Dropped.shared.arrived(files: four, text: nil)
            },
            .check("all four land, and it is one receipt for the whole drop", within: 25) { _ in
                Dropped.shared.showing?.landed.sorted()
                    == ["Together 1.pdf", "Together 2.pdf", "Together 3.pdf", "Together 4.pdf"]
                    && Inbox.sentence(for: Dropped.shared.showing ?? Inbox.Landing(), talksTo: "Claude")
                        .hasPrefix("4 things are in your wiki's inbox")
            },
            .check("and Moblee is still one window") { _ in
                NSApp.windows.filter { $0.isVisible && $0.contentView != nil }.count == 1
            },
            .key("Return is pressed", .return),
            .check("and that receipt goes the same way", within: 5) { _ in Dropped.shared.showing == nil },
            .act("the same name is dropped again") { w in Dropped.shared.arrived(files: [gymPlan(w)], text: nil) },
            .check("it gets a number, and the one already there is untouched", within: 15) { w in
                let mine = try? Data(contentsOf: gymPlan(w))
                return Dropped.shared.showing?.landed == ["Gym plan 2.md"]
                    && (try? Data(contentsOf: inbox(w).appendingPathComponent("Gym plan.md"))) == mine
                    && (try? Data(contentsOf: inbox(w).appendingPathComponent("Gym plan 2.md"))) == mine
            },
            .key("Return is pressed", .return),
            .check("and the receipt goes", within: 5) { _ in Dropped.shared.showing == nil },
            .act("a folder is dropped") { w in Dropped.shared.arrived(files: [theirs(w)], text: nil) },
            .check("it is refused out loud, and nothing of it is copied in", within: 15) { w in
                Dropped.shared.showing?.turnedAway.map(\.why) == [.isAFolder]
                    && !FileManager.default.fileExists(atPath: inbox(w).appendingPathComponent("what the owner has").path)
            },
            .check("and says so in the screen's own words", within: 5) { w in receiptSays(w) },
            .has("with OK as the one button (Carry on until 0.18.0)", "main-button", label: "OK"),
            .key("Return is pressed", .return),
            .check("and OK takes the refusal away", within: 5) { _ in Dropped.shared.showing == nil },
            .act("a drop arrives while a wiki is being made") { w in
                w.flow.install.phase = .running
                Dropped.shared.arrived(files: [gymPlan(w)], text: nil)
            },
            .check("it is refused, and never half-lands", within: 15) { w in
                Dropped.shared.showing?.wholeDrop == .busy
                    && !FileManager.default.fileExists(atPath: inbox(w).appendingPathComponent("Gym plan 3.md").path)
            },
            .act("the make is over") { w in w.flow.install.phase = .idle },
            // A step that waits on the screen, so it is drawn afresh with the
            // make over before Return is sent (without it, Return reached the
            // screen in the moment it was being redrawn, and nothing took it).
            .has("the refusal's OK is there", "main-button", label: "OK"),
            .key("Return is pressed", .return),
            .check("and that refusal goes the same way", within: 5) { _ in Dropped.shared.showing == nil },
            .act("words are dropped rather than a file") { _ in
                Dropped.shared.arrived(files: [], text: "Remember to ask about the roof.")
            },
            .check("they become a dated note in the inbox that says where they came from", within: 15) { w in
                guard let made = Dropped.shared.showing?.landed.first, made.hasPrefix("Dropped note ") else { return false }
                let said = (try? String(contentsOf: inbox(w).appendingPathComponent(made), encoding: .utf8)) ?? ""
                return said.contains("dropped on the Moblee app") && said.contains("Remember to ask about the roof.")
            },
            .key("Return is pressed", .return),
            .check("and the receipt goes", within: 5) { _ in Dropped.shared.showing == nil },
            .act("a picture with no file behind it is dropped, as from a web page") { _ in
                Dropped.shared.arrived(files: [], text: nil,
                                       pictures: [Inbox.Picture(bytes: LogicCheck.smallestPNG, ending: "png")])
            },
            .check("it becomes a dated picture in the inbox", within: 15) { w in
                guard let made = Dropped.shared.showing?.landed.first,
                      made.hasPrefix("Dropped picture "), made.hasSuffix(".png") else { return false }
                return (try? Data(contentsOf: inbox(w).appendingPathComponent(made))) == LogicCheck.smallestPNG
            },
            .key("Return is pressed", .return),
            .check("and the receipt goes", within: 5) { _ in Dropped.shared.showing == nil },
            .check("THE PROMISE: everything dropped is still exactly where the owner left it, and nothing half-copied is left") { w in
                let fm = FileManager.default
                let still = ((try? fm.contentsOfDirectory(atPath: theirs(w).path)) ?? []).sorted()
                return still == ["Gym plan.md", "Together 1.pdf", "Together 2.pdf", "Together 3.pdf", "Together 4.pdf"]
                    && (try? String(contentsOf: gymPlan(w), encoding: .utf8)) == "sets and reps\n"
                    && !((try? fm.contentsOfDirectory(atPath: inbox(w).path)) ?? []).contains { $0.hasPrefix(Inbox.incomingPrefix) }
            },
        ]
    }

    // MARK: repair, a skill an earlier Moblee left, and a wiki newer than this app

    static let ownGalaxy = "---\nname: galaxy\ndescription: my own skill.\n---\n\nMine, not Moblee's.\n"

    /// The skills record with "galaxy" taken out, as it was on the Mac of 24 September.
    static func forgetGalaxy(_ w: Walker) {
        let record = w.flow.home.appendingPathComponent(".config/moblee/skills-claude")
        let names = ((try? String(contentsOf: record, encoding: .utf8)) ?? "")
            .split(separator: "\n").map(String.init).filter { $0 != "galaxy" }
        try? (names.joined(separator: "\n") + "\n").write(to: record, atomically: true, encoding: .utf8)
    }

    static var repair: [Step] {
        [
            // The note left pointing somewhere stale, as it was on a fresh
            // account after a newer build was opened: the app puts it right.
            .act("the note of where Moblee is is left pointing somewhere stale, and the app opened again") { w in
                try? "/somewhere/an/older/moblee/was\n".write(to: pointer(w), atomically: true, encoding: .utf8)
                await reloadHome(w)
            },
            .check("the app puts the note right by itself", within: 30) { w in
                packIsAt(w).contains("Application Support/Moblee/pack-")
                    && FileManager.default.fileExists(atPath: packIsAt(w) + "/scripts/moblee-doctor.py")
            },
            // A guard switched on but older than this Moblee's: the app says
            // so, and Put back, really pressed, brings it level (the old one is
            // kept in the backups folder by the pack).
            .act("the guard in place is made an older copy than this Moblee's") { w in
                if let h = try? FileHandle(forWritingTo: installedGuard(w)) {
                    h.seekToEndOfFile(); h.write("\n# an older guard\n".data(using: .utf8)!); try? h.close()
                }
                w.flow.homeModel.checkSafety()
            },
            .check("it is noticed, and a repair is offered", within: 5) { w in
                w.flow.homeModel.guardStale && w.flow.homeModel.needsRepair
            },
            .check("and the home screen says so in its own words", within: 5) { w in
                shows(w, HomeScreen.repairSentence(w.flow.homeModel, repairing: false))
            },
            .has("Put back is the main button", "main-button", label: HomeScreen.repairTitle),
            .has("and Not now the quiet one", "quiet", label: HomeScreen.notNow),
            // (stage 4b, cold review H1) Not now here puts off bringing the
            // safety guard up to date, so Escape does not press it.
            .key("Escape is pressed", .escape, taken: false),
            .check("and does nothing: the guard step is not put off", within: 1) { w in
                !w.flow.homeModel.repairSetAside && w.flow.homeModel.needsRepair
            },
            .press("Not now is clicked", "quiet"),
            .check("and Not now sets a repair about differing copies aside, so the cards can still be reached") { w in
                w.flow.homeModel.repairSetAside && !w.flow.homeModel.needsRepair
            },
            .act("the app is opened again") { w in w.flow.homeModel.repairSetAside = false },
            .check("and the repair is offered again") { w in w.flow.homeModel.needsRepair },
            .has("with Put back", "main-button", label: HomeScreen.repairTitle, within: 5),
            .key("Return is pressed", .return),
            .check("and Put back brings the guard level with this Moblee's", within: 60) { w in
                !w.flow.homeModel.needsRepair
                    && (try? Data(contentsOf: installedGuard(w))) == (try? Data(contentsOf: packGuard(w)))
            },
            // (v0.9.4) The live failure of 24 September, and its opposite: one
            // skill holding an earlier Moblee's words, a pack of that earlier
            // Moblee still on the Mac, and the record stripped of its name.
            .act("a skill is left as an earlier Moblee had it, and the record forgets it") { w in
                let fm = FileManager.default
                let skill = galaxy(w).deletingLastPathComponent()
                let earlier = w.flow.home.appendingPathComponent("Library/Application Support/Moblee/pack-0.0.1/skills",
                                                                 isDirectory: true)
                let older = "---\nname: galaxy\ndescription: an earlier Moblee's copy.\n---\n\nOlder words.\n"
                try? fm.createDirectory(at: earlier, withIntermediateDirectories: true)
                try? fm.copyItem(at: skill, to: earlier.appendingPathComponent("galaxy"))
                for place in [skill, earlier.appendingPathComponent("galaxy")] {
                    try? older.write(to: place.appendingPathComponent("SKILL.md"), atomically: true, encoding: .utf8)
                }
                forgetGalaxy(w)
                w.flow.homeModel.checkSafety()
            },
            .check("it is a repair this app can make, and is never called the owner's", within: 5) { w in
                w.flow.homeModel.needsRepair && w.flow.homeModel.foreignSkills.isEmpty
            },
            .check("and the home screen says a skill is missing", within: 5) { w in
                shows(w, HomeScreen.repairSentence(w.flow.homeModel, repairing: false))
            },
            .press("Put back is pressed", "main-button"),
            .check("and this Moblee's own copy is really put back", within: 60) { w in
                !w.flow.homeModel.needsRepair && (try? Data(contentsOf: galaxy(w))) == (try? Data(contentsOf: packGalaxy(w)))
            },
            // The other way: words that match no Moblee pack at all. That is
            // the owner's, or another tool's: no repair, named, left alone.
            .act("the skill is given words of the owner's own") { w in
                try? ownGalaxy.write(to: galaxy(w), atomically: true, encoding: .utf8)
                forgetGalaxy(w)
                w.flow.homeModel.checkSafety()
            },
            .check("it is named, and no repair is offered for it", within: 5) { w in
                !w.flow.homeModel.needsRepair && w.flow.homeModel.foreignSkills == ["galaxy"]
                    && w.flow.homeModel.showsForeignSkills
            },
            .check("and the home screen names it, in its own words", within: 5) { w in
                shows(w, HomeModel.foreignSkillSentence(["galaxy"], talksTo: w.flow.homeModel.assistant.talksTo))
            },
            .key("Escape is pressed", .escape),
            .check("and Not now sets it aside, and the owner's skill is left exactly as it was") { w in
                w.flow.homeModel.foreignSkillsSetAside && (try? String(contentsOf: galaxy(w), encoding: .utf8)) == ownGalaxy
            },
            .act("the practice home is put back as it was") { w in
                if let mine = try? Data(contentsOf: packGalaxy(w)) { try? mine.write(to: galaxy(w)) }
                w.flow.homeModel.foreignSkillsSetAside = false
                w.flow.homeModel.checkSafety()
            },
            .check("and the skills are settled again") { w in
                !w.flow.homeModel.needsRepair && w.flow.homeModel.foreignSkills.isEmpty
            },
            // The other way round: the wiki was updated by a NEWER Moblee than
            // this app. Its guard and skills are older; it must not "repair"
            // with them, nor point the note of where Moblee is at itself.
            .act("the wiki is made one a newer Moblee updated, and the app opened again") { w in
                w.noted["pack"] = packIsAt(w)
                try? "9.9.9\n".write(to: vault(w).appendingPathComponent("VERSION"), atomically: true, encoding: .utf8)
                try? "/where/the/newer/moblee/lives\n".write(to: pointer(w), atomically: true, encoding: .utf8)
                if let h = try? FileHandle(forWritingTo: installedGuard(w)) {
                    h.seekToEndOfFile(); h.write("\n# a newer guard than this app carries\n".data(using: .utf8)!); try? h.close()
                }
                await reloadHome(w)
                await w.pause(5)
            },
            .check("it is left alone: no repair with older copies, and the note is not re-pointed") { w in
                !w.flow.homeModel.needsRepair && !w.flow.homeModel.guardStale && !w.flow.homeModel.updateAvailable
                    && packIsAt(w).contains("/where/the/newer/moblee/lives")
            },
            .act("the practice home is put back as it was") { w in
                let pack = w.noted["pack"] ?? ""
                try? (w.flow.homeModel.packVersion + "\n").write(to: vault(w).appendingPathComponent("VERSION"),
                                                                 atomically: true, encoding: .utf8)
                try? (pack + "\n").write(to: pointer(w), atomically: true, encoding: .utf8)
                if let level = try? Data(contentsOf: URL(fileURLWithPath: pack + "/safety/bash-guard.py")) {
                    try? level.write(to: installedGuard(w))
                }
                await reloadHome(w)
            },
            .check("and nothing is offered over the home screen", within: 10) { w in
                !w.flow.homeModel.needsRepair && !w.flow.homeModel.updateAvailable && !w.flow.homeModel.showsForeignSkills
            },
        ]
    }

    // MARK: the update of the wiki, on the pack's own scripts

    static var update: [Step] {
        [
            .act("the wiki is made one an older Moblee made, and the app opened again") { w in
                try? "0.17.1\n".write(to: vault(w).appendingPathComponent("VERSION"), atomically: true, encoding: .utf8)
                await reloadHome(w)
            },
            .check("an update is offered", within: 10) { w in w.flow.homeModel.updateAvailable },
            .check("the home screen offers it", within: 5) { w in shows(w, HomeScreen.updateSentence) },
            .press("Update my wiki is pressed", "main-button"),
            .check("and the update screen opens, with no question of which assistant to ask first", within: 5) { w in
                w.flow.mode == .update && !w.flow.askingAssistant
            },
            .check("the update finishes, and says so in its own words", within: 180) { w in
                w.flow.install.phase == .finished
                    && shows(w, LongSentence.split(UpdateScreen.updateSentence(phase: .finished, partial: w.flow.install.partial)).headline)
            },
            .check("and the wiki is this Moblee's version now") { w in
                ((try? String(contentsOf: vault(w).appendingPathComponent("VERSION"), encoding: .utf8)) ?? "")
                    .trimmingCharacters(in: .whitespacesAndNewlines) == w.flow.homeModel.packVersion
            },
            .check("the update is drawn in the rebuilt screens' window") { w in
                RootContent.rebuilt(flow: w.flow, home: w.flow.homeModel)
            },
            // (next release) Show me in its place when a card waits at home,
            // with the films then a quiet link under the list (same id).
            .check("Done is the main button, or Show me when something waits at home", within: 5) { w in
                let waits = UpdateScreen.needsYou(w.flow.homeModel, phase: w.flow.install.phase, purpose: .update)
                return w.label(of: "main-button") == UpdateScreen.mainTitle(needsYou: waits)
                    && (waits == nil || shows(w, waits!))
            },
            .has("with the films beside it", UpdateScreen.filmsId, label: Films.offerTitle),
            .has("and Add more", UpdateScreen.addMoreId, label: AddMore.wayIn),
            .lacks("and no quiet button", "quiet"),
            .press("the films are opened", UpdateScreen.filmsId),
            .check("the two films are offered, and nothing is fetched until one is pressed", within: 5) { w in
                shows(w, HandoffScreen.filmsSentence)
            },
            .has("with a way back in the toolbar", "back"),
            .press("Back is pressed", "back"),
            .check("and the update's own result is back", within: 5) { w in
                shows(w, LongSentence.split(UpdateScreen.updateSentence(phase: .finished, partial: w.flow.install.partial)).headline)
            },
            .key("Return is pressed", .return),
            .check("and presses Done, which puts the owner back on the home screen, up to date", within: 10) { w in
                w.flow.mode == .home && !w.flow.homeModel.updateAvailable
            },
        ]
    }

    // MARK: another wiki already on this Mac, from Settings' Switch wiki

    static var anotherWiki: [Step] {
        [
            .act("Switch wiki is chosen in Settings") { w in w.flow.beginAdopt(from: .menu) },
            .check("and the chooser opens", within: 5) { w in w.flow.mode == .adopt },
            .check("it finishes looking, and says what it found in its own words", within: 30) { w in
                w.flow.adopt.stage == .chooser && shows(w, AdoptChooser.sentence(w.flow.adopt))
            },
            .has("its quiet way out is Not now", "quiet", label: "Not now"),
            .has("and Choose a folder… is the main button, with no other wiki found", "main-button",
                 label: AdoptWords.chooseFolder),
            .key("Escape is pressed", .escape),
            .check("and Not now goes back home, to the wiki this Mac uses, unchanged", within: 5) { w in
                w.flow.mode == .home && HomeModel.existingVault(home: w.flow.home) != nil
            },
        ]
    }
}
