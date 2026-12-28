import Foundation
import AppKit
import CryptoKit
import UniformTypeIdentifiers

/// `--check-logic` (only with `--home <practice folder>`) checks the decisions
/// the app makes about the assistant without opening a window or running any
/// of the pack's scripts: whether an update asks the question first, what it
/// then tells the updater, how a progress line about ChatGPT's trust is taken,
/// how the proof's findings are read, and how the link into ChatGPT is made.
/// It writes only inside the practice home. Exit code 0 means every check held.
@MainActor
enum LogicCheck {
    /// (v0.9.5) A real PNG, the smallest one there is: a single transparent
    /// dot. Written out here rather than drawn, so that the check for a picture
    /// dropped with no file behind it hands `Inbox.read` the very bytes a web
    /// page's drag would, and never a picture this check made with the same
    /// code the app uses to read one.
    static let smallestPNG: Data = Data(base64Encoded:
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        ?? Data()

    static func run() -> Never {
        let flow = Flow()
        guard flow.isTestMode else {
            print("--check-logic only runs with --home <practice folder>; nothing was done.")
            exit(2)
        }
        var failed = 0
        func check(_ what: String, _ ok: Bool) {
            print("logic: \(ok ? "ok" : "FAILED"): \(what)")
            if !ok { failed += 1 }
        }
        let home = flow.home
        let file = Assistant.file(home: home)
        func record(_ text: String) {
            try? FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            try? text.write(to: file, atomically: true, encoding: .utf8)
        }

        // --- whether an update asks first, and what it then tells the updater ---
        if !FileManager.default.fileExists(atPath: file.path) {
            check("with no choice on record, an update asks the question first", Assistant.mustAsk(home: home))
            check("and the scripts' reading of no file is Claude", Assistant.onRecord(home: home) == .claude)
            flow.beginUpdate()
            check("pressing Update then shows the question before the update", flow.mode == .update && flow.askingAssistant)
            flow.updateAssistant = .both
            flow.updateQuestionAnswered()
            check("the answer is what the updater is told",
                  Assistant.updateOption(answered: flow.updateAssistant) == ["--assistant", "both"])
            flow.cancelUpdateQuestion()
            check("Not now on the question goes back home with nothing to tell the updater",
                  flow.mode == .home && !flow.askingAssistant && flow.updateAssistant == nil)

            // --- a lost choice file: what the wiki's own rules files show ---
            // Made-up wikis in a folder of the check's own (never "Wiki", which
            // would look like an install), one for each way the files are laid down.
            let fm = FileManager.default
            let yard = home.appendingPathComponent("logic-check/wikis", isDirectory: true)
            func wiki(_ name: String, real: [String], links: [String: String]) -> URL {
                let v = yard.appendingPathComponent(name, isDirectory: true)
                try? fm.createDirectory(at: v.appendingPathComponent("wiki"), withIntermediateDirectories: true)
                for r in real { try? "# rules\n".write(to: v.appendingPathComponent(r), atomically: true, encoding: .utf8) }
                for (from, to) in links {
                    try? fm.createSymbolicLink(atPath: v.appendingPathComponent(from).path, withDestinationPath: to)
                }
                return v
            }
            let forChatGPT = wiki("chatgpt-with-link", real: ["AGENTS.md"], links: ["CLAUDE.md": "AGENTS.md"])
            let linkDropped = wiki("chatgpt-link-dropped", real: ["AGENTS.md"], links: [:])
            let forBoth = wiki("both", real: ["CLAUDE.md"], links: ["AGENTS.md": "CLAUDE.md"])
            let forClaude = wiki("claude", real: ["CLAUDE.md"], links: [:])
            let twoFiles = wiki("two-real-files", real: ["CLAUDE.md", "AGENTS.md"], links: [:])

            // --- (0.12.0) a built thing's job, switched on from a tile ---
            // The title comes from the thing's own app.json, never from the
            // request; no scheduler file, no tile; a key with a path in it, no tile.
            let jobWiki = wiki("job-wiki", real: ["CLAUDE.md"], links: [:])
            let demo = jobWiki.appendingPathComponent("apps/demo", isDirectory: true)
            try? fm.createDirectory(at: demo, withIntermediateDirectories: true)
            try? "{\"name\": \"demo\", \"title\": \"Tide Times\"}\n".write(to: demo.appendingPathComponent("app.json"), atomically: true, encoding: .utf8)
            check("a built thing with no scheduler file offers no tile",
                  HomeModel.jobTitle(for: "demo", vault: jobWiki) == nil)
            try? "<plist/>\n".write(to: demo.appendingPathComponent("com.moblee.demo.plist"), atomically: true, encoding: .utf8)
            check("with its scheduler file, the tile carries the thing's own title",
                  HomeModel.jobTitle(for: "demo", vault: jobWiki) == "Tide Times")
            check("a key that is not a plain name is refused",
                  HomeModel.jobTitle(for: "../demo", vault: jobWiki) == nil
                  && HomeModel.jobTitle(for: "demo/x", vault: jobWiki) == nil)
            try? "{\"name\": \"demo\"}\n".write(to: demo.appendingPathComponent("app.json"), atomically: true, encoding: .utf8)
            check("a thing with no title in its record offers no tile",
                  HomeModel.jobTitle(for: "demo", vault: jobWiki) == nil)
            let jobTile = HomeModel.Tile(kind: .job, key: "demo", title: "Switch on Tide Times", why: "", detail: "",
                                         how: .silent, paid: false)
            check("a job tile has a symbol of its own", jobTile.symbol == "clock.badge.checkmark")
            var noticed = jobTile
            noticed.notice = HomeModel.jobNotice
            var noticedAgain = noticed, noticedOn = noticed
            noticedAgain.again = true
            noticedOn.state = .done
            check("(0.18.4) a job says, before it is switched on and only then, what the Mac's own notice will name",
                  RequestTile.speech(for: noticed).plain.contains("a notice that “python3” can run in the background. That is this job")
                      && AddPanel.beforeSpeech(noticed, nil, what: "").plain.contains("and it is meant to be there. ")
                      && !RequestTile.speech(for: noticedAgain).plain.contains("python3")
                      && !RequestTile.speech(for: noticedOn).plain.contains("python3"))

            // --- (0.17.0 review) a job whose files changed since it was switched on ---
            // Read against its pin the way the launcher reads it; the tile then
            // says "Switch on again", with the last refusal when there was one.
            let tides = jobWiki.appendingPathComponent("apps/tides", isDirectory: true)
            try? fm.createDirectory(at: tides, withIntermediateDirectories: true)
            try? "{\"name\": \"tides\", \"title\": \"Tide Times\"}\n".write(to: tides.appendingPathComponent("app.json"), atomically: true, encoding: .utf8)
            let jobBody = Data("print('tides')\n".utf8)
            try? jobBody.write(to: tides.appendingPathComponent("job.py"))
            let agents = home.appendingPathComponent("Library/LaunchAgents", isDirectory: true)
            let pins = home.appendingPathComponent(".config/moblee/job-pins", isDirectory: true)
            try? fm.createDirectory(at: agents, withIntermediateDirectories: true)
            try? fm.createDirectory(at: pins, withIntermediateDirectories: true)
            let pinFile = pins.appendingPathComponent("com.moblee.tides.json")
            let installedJob = agents.appendingPathComponent("com.moblee.tides.plist")
            func place(_ args: [String]) {
                let spec: [String: Any] = ["Label": "com.moblee.tides", "ProgramArguments": args]
                if let d = try? PropertyListSerialization.data(fromPropertyList: spec, format: .xml, options: 0) {
                    try? d.write(to: installedJob)
                }
            }
            check("a job not switched on is not offered again",
                  HomeModel.jobPin("tides", vault: jobWiki, home: home) == .notOn)
            place(["/usr/bin/python3", tides.appendingPathComponent("job.py").path])
            check("a job switched on before 0.17.0 is read as running with no check",
                  HomeModel.jobPin("tides", vault: jobWiki, home: home) == .unchecked)
            let sum = SHA256.hash(data: jobBody).map { String(format: "%02x", $0) }.joined()
            let pinRecord: [String: Any] = ["app": tides.path, "files": ["job.py": sum, "keychain.py": NSNull()]]
            if let d = try? JSONSerialization.data(withJSONObject: pinRecord) { try? d.write(to: pinFile) }
            place(["/usr/bin/python3", "/x/runtime/0.17.0/moblee-run.py", "--job", pinFile.path])
            check("a pinned job whose files are as they were is the same",
                  HomeModel.jobPin("tides", vault: jobWiki, home: home) == .same)
            var tidesTile = HomeModel.Tile(kind: .job, key: "tides", title: "Switch on Tide Times", why: "", detail: "",
                                           how: .silent, paid: false)
            tidesTile.state = .done
            HomeModel.markAgain(&tidesTile, vault: jobWiki, home: home)
            check("and its tile stays switched on", !tidesTile.again && tidesTile.state == .done)
            try? Data("print('changed')\n".utf8).write(to: tides.appendingPathComponent("job.py"))
            check("a changed job.py is read as changed", HomeModel.jobPin("tides", vault: jobWiki, home: home) == .changed)
            try? fm.createDirectory(at: tides.appendingPathComponent("state"), withIntermediateDirectories: true)
            try? "{\"ok\": false, \"refused\": true, \"message\": \"Not run: job.py has changed since this job was switched on. Look at what changed.\"}\n"
                .write(to: tides.appendingPathComponent("state/last-run.json"), atomically: true, encoding: .utf8)
            HomeModel.markAgain(&tidesTile, vault: jobWiki, home: home)
            check("its tile says Switch on again, in the review's words, and goes back to waiting",
                  tidesTile.again && tidesTile.why == "Moblee paused it to be safe, because its program changed. Switch it on again to let it run."
                  && tidesTile.state == .waiting && tidesTile.title == "Tide Times")
            check("with the last refusal's first sentence underneath",
                  tidesTile.detail == "Not run: its program has changed since this job was switched on.")
            check("its button and its spoken state say switch on again",
                  RequestTile.stateWord(tidesTile) == "waiting to be switched on again")
            try? jobBody.write(to: tides.appendingPathComponent("job.py"))
            try? Data("print('helper')\n".utf8).write(to: tides.appendingPathComponent("keychain.py"))
            check("a helper absent when it was switched on, added since, is a change too",
                  HomeModel.jobPin("tides", vault: jobWiki, home: home) == .changed)
            try? fm.removeItem(at: tides.appendingPathComponent("keychain.py"))
            try? fm.removeItem(at: pinFile)
            check("a pin that is gone is a change (the launcher refuses every run)",
                  HomeModel.jobPin("tides", vault: jobWiki, home: home) == .changed)
            let otherPin: [String: Any] = ["app": "/tmp/another-wiki/apps/tides", "files": [String: Any]()]
            if let d = try? JSONSerialization.data(withJSONObject: otherPin) { try? d.write(to: pinFile) }
            check("another wiki's job of the same name is not this wiki's to offer",
                  HomeModel.jobPin("tides", vault: jobWiki, home: home) == .notOn)
            check("the jobs in LaunchAgents are found by name", HomeModel.switchedOnJobs(home: home).contains("tides"))
            try? fm.removeItem(at: installedJob)
            try? fm.removeItem(at: pinFile)

            check("a real AGENTS.md with CLAUDE.md a link to it is read as a wiki for ChatGPT",
                  Assistant.inferred(vault: forChatGPT) == .chatgpt)
            check("and so is a real AGENTS.md whose link a sync tool dropped",
                  Assistant.inferred(vault: linkDropped) == .chatgpt)
            check("a real CLAUDE.md says nothing about the assistant, with an AGENTS.md link, without one, or beside a real AGENTS.md",
                  Assistant.inferred(vault: forBoth) == nil && Assistant.inferred(vault: forClaude) == nil
                      && Assistant.inferred(vault: twoFiles) == nil)
            let vaultNote = home.appendingPathComponent(".config/moblee/vault-path")
            func pointAt(_ v: URL) {
                try? fm.createDirectory(at: vaultNote.deletingLastPathComponent(), withIntermediateDirectories: true)
                try? (v.path + "\n").write(to: vaultNote, atomically: true, encoding: .utf8)
            }
            var recognised = true
            for v in [forChatGPT, linkDropped, forBoth, forClaude, twoFiles] {
                pointAt(v)
                if HomeModel.existingVault(home: home)?.path != v.path { recognised = false }
            }
            check("a wiki is recognised by either rules file, real or a link", recognised)
            pointAt(forClaude)
            check("with no choice on record and a wiki laid down for Claude, the choice is read as Claude",
                  Assistant.onRecord(home: home) == .claude)
            pointAt(forChatGPT)
            check("with no choice on record and a wiki laid down for ChatGPT alone, the choice is read as ChatGPT",
                  Assistant.onRecord(home: home) == .chatgpt)
            check("and an update still asks, since nothing is on record", Assistant.mustAsk(home: home))
            record("somebody-else\n")
            check("a word on record that cannot be read is no record: the wiki's files are asked, as for no file",
                  Assistant.onRecord(home: home) == .chatgpt && Assistant.mustAsk(home: home))
            record("claude\n")
            check("a choice on record is believed over the shape of the files", Assistant.onRecord(home: home) == .claude)
            pointAt(forClaude)      // the checks below are of a wiki laid down for Claude
        } else {
            check("the practice home had no choice on record to begin with", false)
        }
        for (text, expected) in [("claude\n", Assistant.claude), ("chatgpt\n", .chatgpt), ("both\n", .both), (" both \n", .both)] {
            record(text)
            check("a record of \(expected.rawValue) is read as such, and an update asks nothing",
                  Assistant.stored(home: home) == expected && !Assistant.mustAsk(home: home))
        }
        record("chatgpt\n")
        flow.beginUpdate()
        check("with a choice on record, pressing Update goes straight to the update", flow.mode == .update && !flow.askingAssistant)
        check("and the updater is told nothing, so the record stands",
              Assistant.updateOption(answered: flow.updateAssistant).isEmpty)
        flow.cancelUpdateQuestion()
        flow.beginUpdate(changingAssistant: true)
        check("Change asks the question even with a choice on record", flow.askingAssistant)
        flow.cancelUpdateQuestion()
        record("Both\n")
        check("a word written as the scripts would not read it counts as no choice", Assistant.mustAsk(home: home))
        record("somebody-else\n")
        check("a word the scripts do not know counts as no choice: the update asks, and the scripts read Claude",
              Assistant.mustAsk(home: home) && Assistant.onRecord(home: home) == .claude)
        record("claude\n")

        // --- progress lines ---
        let run = InstallRun()
        run.handle(["step": "trust", "state": "needed", "assistant": "chatgpt"])
        check("the trust-needed line is noticed", run.trustNeeded)
        // A line about something the app does not count — a step it has no tile
        // for, a line with no step at all — is still ignored. That is right: it
        // says nothing about the work the app is showing.
        let quiet = InstallRun()
        quiet.handle(["step": "trust", "state": "something-new"])
        quiet.handle(["step": "a-step-from-the-future", "state": "start", "n": 3, "of": 9])
        quiet.handle(["state": "needed"])
        check("lines about steps the app does not count are ignored",
              !quiet.trustNeeded && quiet.phase == .idle && quiet.items.allSatisfy { $0.state == .waiting })

        // (v0.9.1) But an unknown state on a step the app IS counting must never
        // be ignored. This assertion used to say the opposite, and in doing so
        // it certified the fault: `needs-commit` was dropped, the tile stayed
        // grey, the script exited 0, every tile went green, and the owner was
        // told "Your wiki is up to date" over an update that was never
        // committed. An unrecognised state on a counted step now means
        // "not finished", which is the safe reading of a newer pack's message.
        let newer = InstallRun()
        newer.handle(["step": "safety", "state": "a-state-from-the-future"])
        check("an unknown state on a counted step is not treated as success",
              newer.phase != .finished && newer.items.contains { $0.key == "safety" && $0.state == .failed })

        // The state that fault was found through, end to end: the closing step
        // reports it, the run-level line repeats it, and a zero exit afterwards
        // must not turn it into a finish.
        let staged = InstallRun()
        staged.startUpdateItemsForTest()
        staged.handle(["step": "finish", "state": "needs-commit", "n": 9, "of": 9])
        check("needs-commit is recorded and the step is not shown as broken",
              staged.needsCommit && staged.items.contains { $0.key == "finish" && $0.state == .done })
        staged.handle(["step": "done", "state": "needs-commit", "n": 9, "of": 9])
        staged.finishForTest(code: 0)
        check("a refused commit does not end as finished",
              staged.phase == .needsCommit && staged.phase != .finished)

        // (v0.9.2) A step that finished while a part of it did not. The tile is
        // not red, the run does finish, and the screen must still have something
        // to say: a step closing "done" over failed work is how an owner came to
        // be told nothing at all about a schedule that was never installed.
        let part = InstallRun()
        part.startUpdateItemsForTest()
        part.handle(["step": "weekly", "state": "partial", "n": 7, "of": 9])
        check("a partly-finished step is recorded and is not shown as broken",
              part.partial && part.items.contains { $0.key == "weekly" && $0.state == .done })
        part.finishForTest(code: 0)
        check("and the run still finishes, with the screen able to say so",
              part.phase == .finished && part.partial)
        // ChatGPT keeps its trust by the entry in its hooks list and takes no
        // account of the guard file. So what a repair printed when it only
        // replaced that file sets nothing waiting; only the scripts' own line
        // does, on a line of its own, and never a sentence that merely names it.
        let replacedOnly = """
        Delete guard for ChatGPT
          previous guard kept at ~/.config/moblee/backups/20260921-101500/codex-bash-guard.py
          installed ~/.codex/hooks/bash-guard.py
        Hook registration in ~/.codex/hooks.json
          already registered; nothing to change
        The delete guard for ChatGPT was updated. ChatGPT keeps the trust you gave it.
        Prove the guard again: python3 scripts/moblee-doctor.py --prove-guard
        A line that only names @@moblee-trust-needed chatgpt is not the line.
        """
        let updatedOnly = InstallRun()
        updatedOnly.handle(["step": "safety", "state": "start", "n": 4, "of": 8])
        updatedOnly.handle(["step": "safety", "state": "ok", "n": 4, "of": 8])
        check("a repair or an update that only replaced ChatGPT's guard file sets no Trust step waiting: only the scripts' trust-needed line does",
              !Trust.saidNeeded(in: replacedOnly) && !updatedOnly.trustNeeded
                  && Trust.saidNeeded(in: replacedOnly + "\n" + Trust.neededLine + "\n")
                  && Trust.neededLine == "@@moblee-trust-needed chatgpt")

        // --- the proof's findings ---
        func rows(_ list: [[String: Any]]) -> Data { (try? JSONSerialization.data(withJSONObject: list)) ?? Data() }
        check("a Proved line is read as proved",
              GuardProof.read(rows([["level": "OK", "text": "This wiki is set up to be used with ChatGPT.", "guide": NSNull()],
                                    ["level": "OK", "text": "Proved: the delete guard is running in ChatGPT.", "guide": NSNull()]])) == .proved)
        check("a guard seen not to run is read as not running",
              GuardProof.read(rows([["level": "PROBLEM", "text": "The delete guard is not running in ChatGPT. Asked to remove", "guide": "F26"]])) == .notRunning)
        check("CANNOT TELL is read as could not tell",
              GuardProof.read(rows([["level": "CANNOT TELL", "text": "ChatGPT is not signed in on this Mac", "guide": NSNull()]])) == .cannotTell)
        check("some other problem is never taken for a verdict on the guard",
              GuardProof.read(rows([["level": "PROBLEM", "text": "The delete guard is not installed for ChatGPT.", "guide": "F02"]])) == .cannotTell)
        check("nothing readable is read as could not tell", GuardProof.read(Data("Traceback".utf8)) == .cannotTell)
        check("not running is known by its level and its guide, whatever the sentence says",
              GuardProof.read(rows([["level": "PROBLEM", "text": "Reworded one day.", "guide": "F26"]])) == .notRunning)
        check("the same guide on a row that is not a PROBLEM decides nothing",
              GuardProof.read(rows([["level": "CANNOT SEE", "text": "Whether the delete guard has been trusted", "guide": "F26"]])) == .cannotTell)
        check("a row that says not running wins over one that says proved",
              GuardProof.read(rows([["level": "OK", "text": "Proved: the delete guard is running in ChatGPT.", "guide": NSNull()],
                                    ["level": "PROBLEM", "text": "The delete guard is not running in ChatGPT.", "guide": "F26"]])) == .notRunning)

        // The same, read from samples of what the check-up really prints (kept
        // in app/Fixtures/prove-guard with a note of where they came from), so
        // that the rows above, typed here by hand, are not the only witness.
        if let folder = Flow.value(after: "--fixtures", in: Practice.args) {
            let samples = URL(fileURLWithPath: folder, isDirectory: true).appendingPathComponent("prove-guard")
            let expected: [(String, GuardProof.Result)] = [("proved.json", .proved), ("not-running.json", .notRunning),
                                                           ("cannot-tell.json", .cannotTell), ("not-in-place.json", .cannotTell),
                                                           ("timed-out.json", .cannotTell)]
            for (name, want) in expected {
                let data = try? Data(contentsOf: samples.appendingPathComponent(name))
                check("the check-up's own sample \(name) is read as \(want)", data.map { GuardProof.read($0) == want } ?? false)
            }
        } else {
            check("the check-up's own samples were given (--fixtures <app/Fixtures>)", false)
        }
        // And the check-up this app carries still says what the samples say: the
        // opening word of the proved line, and the guide on the not-running line.
        if let pack = flow.bundledPack,
           let source = try? String(contentsOf: pack.appendingPathComponent("scripts/moblee-doctor.py"), encoding: .utf8) {
            check("the check-up in this app's pack still opens its proved line with \"Proved:\" at level OK",
                  source.contains("f.add(OK, \"Proved:"))
            var carriesGuide = false
            if let start = source.range(of: "f.add(PROBLEM, \"The delete guard is not running in ChatGPT.") {
                let call = source[start.lowerBound...].prefix(400)
                if let end = call.range(of: "return") { carriesGuide = call[..<end.lowerBound].contains("\"F26\")") }
            }
            check("and still gives its not-running line the guide F26 at level PROBLEM", carriesGuide)
        } else {
            check("this app carries a pack whose check-up can be read", false)
        }

        // --- the link into ChatGPT ---
        check("the link carries the absolute path, percent-encoded",
              ChatGPTApp.link(toFolder: "/Users/sam/Wiki/Tom & Sam Wiki")?.absoluteString
                  == "codex://new?path=/Users/sam/Wiki/Tom%20%26%20Sam%20Wiki")
        check("an accented letter is encoded too",
              ChatGPTApp.link(toFolder: "/Users/zoë/Wiki")?.absoluteString == "codex://new?path=/Users/zo%C3%AB/Wiki")
        check("a path that is not absolute makes no link", ChatGPTApp.link(toFolder: "Wiki/Sam Wiki") == nil)

        // --- the note that the Trust step is waiting ---
        check("no note means nothing is waiting", !Trust.pending(home: home))
        Trust.setPending(true, home: home)
        check("the note is kept", Trust.pending(home: home))
        Trust.setPending(false, home: home)
        check("and answered, without being deleted",
              !Trust.pending(home: home) && FileManager.default.fileExists(atPath: Trust.note(home: home).path))

        // --- the wiki folder is opened in ChatGPT before the five steps ---
        // ChatGPT's Hooks page is empty until a folder has been opened there,
        // so the Trust screen begins at the folder and only then shows the steps.
        check("the Trust screen begins at opening the wiki folder, before the steps",
              Trust.firstStage == .openFolder && flow.trustStart == .openFolder)
        check("from the folder the big button leads to the five steps, and from the steps to the offer of a proof",
              Trust.stage(after: .openFolder) == .steps && Trust.stage(after: .steps) == .offer)
        check("after a proof that saw the guard not running, the steps lead to the offer again",
              Trust.stage(after: .notRunning) == .offer)
        check("the folder comes first in words: File menu, Open Folder, and why the Hooks page is empty",
              Trust.openFirst == "First open your wiki folder in ChatGPT: File menu, Open Folder."
                  && Trust.openFirst(wiki: "Sam Wiki") == "First open your wiki folder, “Sam Wiki”, in ChatGPT: File menu, Open Folder."
                  && Trust.openFirst(wiki: nil) == Trust.openFirst
                  && Trust.emptyUntilOpened == "Until a folder has been opened there, the page called Hooks in ChatGPT's settings is empty.")
        check("the five steps are word for word as verified",
              Trust.steps == ["Open the ChatGPT menu and choose Settings", "Choose Hooks, under the heading Coding",
                              "Open “User config”",
                              "Press Trust beside the two lines Moblee has entered. The names you will see in ChatGPT end in bash-guard.py, which is the safety guard, and turn-end-commit.py, which saves your wiki",
                              "Turn each of their switches on"])
        check("and as drawn, the file names never break at a hyphen",
              Trust.drawn(Trust.steps[3]).contains("turn\u{2011}end\u{2011}commit.py")
                  && !Trust.drawn(Trust.steps[3]).contains("turn-end"))
        // (v0.10.0) The sentence above the steps names both hooks and says what
        // each does, so the owner is never asked to trust a file the screen has
        // not explained.
        check("the words above the steps name the save as well as the guard",
              TrustScreen.reasonDetail.contains("safety guard")
              && TrustScreen.reasonDetail.contains("every reply")
              && TrustScreen.lead(.steps) == TrustScreen.reasonDetail
              && TrustScreen.lead(.openFolder) == TrustScreen.reasonDetail)
        // (stage 4) The headline is one plain sentence; the detail is the body.
        check("stage 4: the Trust headline is one short plain sentence, with the detail under it",
              TrustScreen.reasonSentence.split(separator: ".").count == 1
                  && TrustScreen.reasonSentence.count <= 45
                  && TrustScreen.speech(.openFolder).plain.contains(TrustScreen.reasonDetail)
                  && TrustScreen.speech(.steps).plain.contains(TrustScreen.reasonDetail))
        // (v0.10.0) Both of Moblee's hooks are named on the screen the owner
        // actually reads while trusting them. An owner told about one of the two
        // leaves the other untrusted, and the end-of-reply save then never runs.
        check("the Trust steps name both of the hooks Moblee enters",
              Trust.steps.contains { $0.contains("bash-guard.py") && $0.contains("turn-end-commit.py") })
        check("a guard seen not running sends the owner to the folder first, then the five steps",
              TrustScreen.notRunningSentence == "The safety guard is not running in ChatGPT yet."
                  && Trust.folderThenSteps
                      == "Open your wiki folder in ChatGPT first (File menu, Open Folder), then do the five steps.")

        // --- the hand-off's words ---
        let wikiName = "Sam Wiki"
        // ChatGPT's window has a switch at the top, Chat or Work. Only in Work
        // does the chat run in the opened wiki folder, and the app's button
        // cannot set it, so the owner is told to, in every form of the words.
        check("the hand-off for ChatGPT has the owner open the wiki folder, then choose Work, then say the words",
              HandoffScreen.sentence(for: .chatgpt, opened: false)
                  == "Last step. Open your wiki folder in ChatGPT, choose Work at the top, then say the words."
                  && HandoffScreen.sentence(for: .chatgpt, opened: true)
                      == "The words are copied. In ChatGPT choose Work at the top, then paste them.")
        let chatgptCards = HandoffScreen.cards(for: .chatgpt, wiki: wikiName)
        check("and its three pictures say the same: the wiki folder by the File menu's Open Folder, Work not Chat, the words",
              chatgptCards.map(\.title) == ["Open your wiki folder", "Choose Work", "Say or type"]
                  && chatgptCards.map(\.detail) == ["File menu, Open Folder, then Wiki ▸ Sam Wiki",
                                                    "at the top of the window, not Chat", "“get me started”"])
        let chatgptSpoken = HandoffScreen.spoken(for: .chatgpt, wiki: wikiName)
        check("read aloud, ChatGPT's hand-off names Open Folder first and Work before the words",
              chatgptSpoken == "Last step. In ChatGPT: one, open the File menu, choose Open Folder and pick your wiki folder, "
                  + "called Sam Wiki. Two, choose Work at the top of the window, not Chat. Three, say: get me started.")
        check("for both, ChatGPT's line is the File menu's Open Folder, the wiki folder, then Work",
              HandoffScreen.cards(for: .both, wiki: wikiName)[1]
                  == HandoffScreen.Card(symbol: Assistant.chatgpt.symbol, title: "With ChatGPT",
                                        detail: "File menu, Open Folder, pick your wiki folder, and choose Work at the top")
                  && HandoffScreen.spoken(for: .both, wiki: wikiName).contains(
                      "With ChatGPT: in the File menu choose Open Folder, pick your wiki folder, and choose Work at the top."))
        // (v0.9.4) Claude's three steps are still word for word what they have
        // always been. What is new is one sentence under them, about the plan
        // the Code tab needs; it is asserted on its own, below, so that this
        // check goes on being about the three steps and nothing else.
        check("Claude's hand-off is word for word as it has always been, but for the plan line",
              HandoffScreen.sentence(for: .claude, opened: false) == "Last step. Do these three in Claude."
                  && HandoffScreen.cards(for: .claude, wiki: wikiName).map(\.title) == ["Click Code", "Pick your wiki", "Say or type"]
                  && HandoffScreen.cards(for: .claude, wiki: wikiName).map(\.detail)
                      == ["at the top of Claude", "Wiki ▸ Sam Wiki", "“get me started”"]
                  && HandoffScreen.cards(for: .both, wiki: wikiName)[0].detail == "Click Code at the top, then pick your wiki"
                  && HandoffScreen.spoken(for: .claude, wiki: wikiName)
                      == "Last step. In Claude: one, click Code at the top. Two, pick your wiki, called Sam Wiki. "
                          + "Three, say: get me started. The Code tab in Claude's app needs a paid Claude plan. "
                          + HandoffScreen.trustLine)
        // An owner on the free plan who is sent to click Code finds nothing
        // there. The document has said so since the app route was written; now
        // the screen does, in the document's own words, wherever Claude is used.
        // (0.17.0) Followed by the folder-trust line: Moblee says openly that
        // it has marked the wiki's folder as the owner's own. The button to
        // press if Claude asks all the same is Claude's wording; (0.18.0
        // review) it is said now, in the documents' words for it, so the
        // owner is not left to guess, and said the same everywhere.
        let planLine = "The Code tab in Claude's app needs a paid Claude plan."
        let trustLine = "Moblee has told Claude this folder is yours, so Claude should not need to ask whether to trust it. If it asks, choose “Yes, I trust this folder”."
        let noteLine = planLine + " " + trustLine
        check("the hand-off says the Code tab needs a paid Claude plan and that Moblee has marked the wiki's folder as "
                + "the owner's own, to an owner of Claude and to an owner of both, and what to choose if Claude asks",
              HandoffScreen.paidPlan == planLine && HandoffScreen.trustLine == trustLine
                  && HandoffScreen.spoken(for: .claude, wiki: wikiName).contains("“Yes, I trust this folder”")
                  && (HandoffScreen.planNote(for: .both) ?? "").contains("“Yes, I trust this folder”")
                  && HandoffScreen.planNote(for: .claude) == noteLine
                  && HandoffScreen.planNote(for: .both) == noteLine
                  && HandoffScreen.spoken(for: .claude, wiki: wikiName).hasSuffix(noteLine)
                  && HandoffScreen.spoken(for: .both, wiki: wikiName).hasSuffix(noteLine))
        // (0.18.0, owner's click-through) A practice copy says why its window
        // goes, with one OK; a real run ends as before, with no box.
        check("a practice copy's Done says nothing opened because it is practice, names the assistant, and offers OK alone",
              HandoverGuide.practiceEndsTitle == "This is a practice copy, so nothing opened."
                  && HandoverGuide.practiceEndsWords(.claude) == "In a real setup, Claude opens here and Moblee closes. Press OK to close Moblee."
                  && HandoverGuide.practiceEndsWords(.chatgpt).contains("ChatGPT opens here") && HandoffScreen.ok == "OK")
        // (0.18.0 review) Every "Copy the words and open …" screen says how to paste.
        check("the words copied for the assistant come with how to paste them, naming the button where it is known",
              HomeScreen.pasteSteps("Claude") == "Press Copy the words and open Claude. Then click in the box where you type, press Command and V, and press Return."
                  && HomeScreen.pasteSteps(nil).hasSuffix(HomeScreen.pasteAfter)
                  && UpdateScreen.updateSentence(phase: .needsCommit, partial: false, talksTo: "ChatGPT").contains("Copy the words and open ChatGPT")
                  && UpdateScreen.updateSentence(phase: .needsCommit, partial: false).contains("Command and V")
                  && UpdateScreen.updateSentence(phase: .needsCommit, partial: false).hasSuffix("come back here, press Done, then press Update my wiki to finish.")
                  && BuildScreen.sentence(.needsCommit, items: []).contains("Command and V")
                  && DropScreen.speech(for: Inbox.Landing(landed: ["a.md"]), talksTo: "Claude").plain.contains(HomeScreen.pasteAfter))
        check("an older ChatGPT on the check-up has Check again, and says to press it",
              CheckupScreen.checkAgain == "Check again" && CheckupScreen.olderLead.hasSuffix("press Check again."))
        check("a stopped build says to press Try again, not that nothing was changed beside rows marked Done",
              ["safety-layer", "x"].allSatisfy {
                  let s = BuildScreen.sentence(.failed(why: $0), items: [])
                  return s.contains("Press Try again") && !s.contains("Nothing of yours was changed")
              } && BuildScreen.buttonTitles(.failed(why: "safety-layer")).last == "Try again")
        check("(0.18.4) a wiki on a newer Moblee stops the build, saying to update the app and that nothing was changed",
              LongSentence.split(BuildScreen.sentence(.failed(why: "wiki-newer"), items: []))
                  == ("This wiki is on a newer Moblee than the one on this Mac.", "Nothing in it was changed. Press Update Moblee. When the new Moblee opens, it shows you anything left to do.")
                  && BuildScreen.buttonTitles(.failed(why: "wiki-newer")) == ["Try again", "Update Moblee"])
        check("(0.18.4) and stops an update in the same words",
              UpdateScreen.updateSentence(phase: .failed(why: "wiki-newer"), partial: false) == HomeScreen.wikiNewerStopped
                  && UpdateScreen.updateSentence(phase: .failed(why: "x"), partial: false) == "The update stopped. Your pages were not touched.")
        check("and says nothing of plans to an owner of ChatGPT alone, who never opens Claude",
              HandoffScreen.planNote(for: .chatgpt) == nil
                  && !HandoffScreen.spoken(for: .chatgpt, wiki: wikiName).contains("plan")
                  && !HandoffScreen.sentence(for: .chatgpt, opened: false).contains("plan")
                  && !chatgptCards.contains { ($0.title + $0.detail).contains("plan") })

        // --- (stage 2, first run) the rebuilt install screens and the guide ---
        let light = "نور"   // Arabic for "light", used as a given name (as below)
        // The rename table's words, one main button at the end of each row of
        // buttons, and no main button standing in for work in progress.
        check("first run: the rename table's words are on the install's buttons",
              PromiseScreen.make == "Make my wiki" && PromiseScreen.finish == "Finish setting up"
                  && PromiseScreen.useTheOneIHave == "Use my wiki"
                  && TrustScreen.openedTitle == "I've opened the folder" && TrustScreen.doneTitle == "I've done the steps"
                  && TrustScreen.testTitle == "Test the guard" && TrustScreen.notNow == "Not now"
                  && PlacementScreen.move == "Move to Applications" && PlacementScreen.ok == "OK"
                  && BuildScreen.showDetails == "Show details"
                  && HandoffScreen.whatWasMade == "What was made" && HandoffScreen.showInFinder == "Show in Finder"
                  && HandoffScreen.done == "Done")
        check("first run: no screen of the install still says Later, Make it, Prove it, Carry on or Finish",
              ([TrustScreen.Stage.openFolder, .steps, .offer, .proving, .proved, .notRunning, .cannotTell]
                  .flatMap { TrustScreen.buttonTitles($0) }
               + [PlacementScreen.Stage.asking, .moving, .askingTheOtherOne, .failed, .movedButNotOpened]
                  .flatMap { PlacementScreen.buttonTitles($0) }
               + PromiseScreen.buttonTitles(resuming: false, canUse: true) + PromiseScreen.buttonTitles(resuming: true, canUse: false)
               + Assistant.allCases.flatMap { HandoffScreen.buttonTitles(for: $0, openedApps: [], receipt: false, films: false) })
                  .allSatisfy { !["Later", "Make it", "Prove it", "Carry on", "Finish", "Finish it", "Move it there",
                                  "Use the one I have", "What did Moblee make?", "Show the folder"].contains($0) })
        check("first run: no button while the build, the move or the guard's test runs, where a greyed one used to stand in",
              BuildScreen.buttonTitles(.running).isEmpty && BuildScreen.buttonTitles(.idle).isEmpty
                  && PlacementScreen.buttonTitles(.moving).isEmpty && PlacementScreen.buttonTitles(.askingTheOtherOne).isEmpty
                  && TrustScreen.buttonTitles(.proving).isEmpty
                  && BuildScreen.buttonTitles(.finished) == ["Next"]
                  && BuildScreen.buttonTitles(.failed(why: "place-taken")) == ["Show details", "Change the name"])
        check("first run: Not now is the quiet way out of the Trust screen at every stage but the test and its pass",
              TrustScreen.quietTitle(.openFolder) == "Not now" && TrustScreen.quietTitle(.cannotTell) == "Not now"
                  && TrustScreen.quietTitle(.proving) == nil && TrustScreen.quietTitle(.proved) == nil
                  && TrustScreen.buttonTitles(.steps) == ["Not now", "Open ChatGPT", "I've done the steps"])
        check("first run: the question of which assistant has no quiet button in the install, and Not now outside it",
              AssistantScreen.quietTitle(purpose: .install, showingNeeds: false) == nil
                  && AssistantScreen.quietTitle(purpose: .update, showingNeeds: false) == "Not now"
                  && AssistantScreen.quietTitle(purpose: .adopt, showingNeeds: false) == "Not now"
                  && AssistantScreen.quietTitle(purpose: .install, showingNeeds: true) == "Choose again")
        let askSaid = AssistantScreen.speech(purpose: .install, chosen: .chatgpt, lines: []).plain
        check("first run: Read to me on the question reads each choice, which one is chosen, and Next",
              Assistant.allCases.allSatisfy { askSaid.contains($0.name) }
                  && askSaid.contains("ChatGPT. This is the one you have chosen")
                  && askSaid.hasSuffix("Buttons: Next."))
        check("first run: Read to me on the name screen reads the question, the greeting (the name in its own voice) and Next",
              NameScreen.speech(name: "Sam").plain.hasPrefix("What should your assistant call you? Hi, Sam")
                  && NameScreen.speech(name: "Sam").plain.hasSuffix("Buttons: Next.")
                  && NameScreen.speech(name: light).pieces.contains { $0.whose == .theOwners && $0.words == light })
        check("first run: the hand-off's buttons: What was made and Open Claude, Open ChatGPT beside it for both, Done after",
              HandoffScreen.buttonTitles(for: .claude, openedApps: [], receipt: false, films: false)
                  == ["What was made", "Open Claude"]
                  && HandoffScreen.buttonTitles(for: .both, openedApps: [], receipt: false, films: false)
                      == ["What was made", "Open ChatGPT", "Open Claude"]
                  && HandoffScreen.buttonTitles(for: .both, openedApps: [.claude], receipt: false, films: false)
                      == [HandoffScreen.showGuide, "Open ChatGPT", "Done"]
                  && HandoffScreen.buttonTitles(for: .claude, openedApps: [.claude], receipt: false, films: false)
                      == [HandoffScreen.showGuide, "Done"])

        // The guide: its steps, said where they apply, as drawn (A-09).
        let guideSteps = HandoverGuide.steps(for: .claude, wiki: "Sam Wiki")
        check("first run: the guide's three steps for Claude are Click Code, Pick the wiki, and the words",
              guideSteps.map(\.title) == ["Click Code", "Pick Sam Wiki", "Say or type “get me started”"]
                  && guideSteps[0].note == "Code needs a paid Claude plan."
                  && guideSteps[0].cannotSee == HandoverGuide.cannotSeeCode
                  && guideSteps.dropFirst().allSatisfy { $0.note == nil && $0.cannotSee == nil })
        check("first run: the guide for ChatGPT opens the folder by the File menu, then Work, then the words, and says nothing of plans",
              HandoverGuide.steps(for: .chatgpt, wiki: "Sam Wiki").map(\.title)
                  == ["Open your wiki folder", "Choose Work", "Say or type “get me started”"]
                  && HandoverGuide.steps(for: .chatgpt, wiki: "Sam Wiki").allSatisfy { $0.note == nil && $0.cannotSee == nil })
        let guideSaid = HandoverGuide.speech(assistant: .claude, wiki: light + " Wiki", index: 0, open: true,
                                             practice: false, helping: false)
        check("first run: the guide's Read to me says the step count, what Moblee saw, the step, the plan, the buttons, what follows",
              guideSaid.plain.hasPrefix("Step 1 of 3. Claude is open.")
                  && guideSaid.plain.contains("Code needs a paid Claude plan.")
                  && guideSaid.plain.contains("Buttons: I can't see Code, Next.")
                  && guideSaid.plain.contains("Then: Pick " + light + " Wiki")
                  && guideSaid.pieces.contains { $0.whose == .theOwners })
        check("first run: what the guide says it has seen is only what it has seen",
              HandoverGuide.openLine(.claude, open: true, practice: false) == "Claude is open"
                  && HandoverGuide.openLine(.claude, open: false, practice: false) == "Opening Claude…"
                  && HandoverGuide.openLine(.chatgpt, open: false, practice: true) == "Practice run: ChatGPT was not opened")

        // Where the guide goes: beside the window on the side the reading ends
        // at, then the other side, then over the window's edge, and in the
        // middle of the screen with no window found.
        let room = CGRect(x: 0, y: 0, width: 1440, height: 900)
        let guideSize = CGSize(width: 400, height: 500)
        let narrow = CGRect(x: 100, y: 200, width: 700, height: 600)
        let (right, spotRight) = GuidePlacement.place(guide: guideSize, beside: narrow, room: room, mirrored: false)
        let (left, spotLeft) = GuidePlacement.place(guide: guideSize, beside: CGRect(x: 640, y: 200, width: 700, height: 600),
                                                    room: room, mirrored: false)
        let (mirroredSide, _) = GuidePlacement.place(guide: guideSize, beside: CGRect(x: 640, y: 200, width: 700, height: 600),
                                                     room: room, mirrored: true)
        let wide = CGRect(x: 20, y: 40, width: 1400, height: 840)
        let (over, spotOver) = GuidePlacement.place(guide: guideSize, beside: wide, room: room, mirrored: false)
        let (centre, spotCentre) = GuidePlacement.place(guide: guideSize, beside: nil, room: room, mirrored: false)
        check("first run: the guide stands beside the assistant's window, on the right where there is room",
              spotRight == .beside && right.minX == narrow.maxX + GuidePlacement.gap && right.maxY <= narrow.maxY
                  && room.contains(right))
        check("first run: on the left where only the left has room, and on the left first when mirrored",
              spotLeft == .beside && left.maxX == 640 - GuidePlacement.gap
                  && mirroredSide.maxX == 640 - GuidePlacement.gap && room.contains(left))
        check("first run: over the window's own edge when neither side has room, as drawn, and never off the screen",
              spotOver == .over && room.contains(over) && over.maxX <= wide.maxX && over.minX > wide.midX)
        check("first run: and in the middle of the screen when no window of the assistant's is found",
              spotCentre == .centred && abs(centre.midX - room.midX) < 1 && abs(centre.midY - room.midY) < 1)
        check("first run: the folder the guide watches for Claude's first conversation is the wiki's path in Claude's own form",
              HandoverGuide.projectFolderName(forVault: "/Users/sam/Wiki/Sam Wiki") == "-Users-sam-Wiki-Sam-Wiki"
                  && !HandoverGuide.projectFolderName(forVault: "/Users/sam/Wiki/" + light + " Wiki").contains(light))

        let trustSaid: [String] = [Trust.openFirst, Trust.emptyUntilOpened, Trust.folderThenSteps, Trust.afterwards,
                                   TrustScreen.reasonSentence,
                                   TrustScreen.notRunningSentence, TrustScreen.openedTitle] + Trust.steps
        func handoffSaid(_ a: Assistant) -> [String] {
            [HandoffScreen.sentence(for: a, opened: false), HandoffScreen.sentence(for: a, opened: true),
             HandoffScreen.spoken(for: a, wiki: wikiName)]
                + HandoffScreen.cards(for: a, wiki: wikiName).flatMap { [$0.title, $0.detail] }
        }
        let chatgptSaid = handoffSaid(.chatgpt).joined(separator: " ")
        check("the hand-off for ChatGPT names both Open Folder and Work, on its pictures and read aloud",
              chatgptSaid.contains("Open Folder") && chatgptSaid.contains("Work")
                  && chatgptCards.contains { $0.detail.contains("Open Folder") }
                  && chatgptCards.contains { $0.title.contains("Work") }
                  && chatgptSpoken.contains("Open Folder") && chatgptSpoken.contains("Work"))
        check("Work is named to ChatGPT's owner alone: never in Claude's hand-off, never on the Trust screen",
              !(handoffSaid(.claude) + trustSaid).contains { $0.contains("Work") })
        check("nothing on the Trust screen or the hand-off tells an owner to make a project",
              !(trustSaid + Assistant.allCases.flatMap(handoffSaid)).contains { $0.lowercased().contains("project") })

        // What each way of leaving the Trust screen does to the note.
        Trust.setPending(true, home: home)
        Trust.putOff(at: .openFolder, home: home)
        check("Later on opening the folder leaves the step waiting", Trust.pending(home: home))
        Trust.putOff(at: .steps, home: home)
        check("Later on the steps leaves the step waiting", Trust.pending(home: home))
        Trust.putOff(at: .offer, home: home)
        check("Later on the offer, after the owner said the steps are done, answers it", !Trust.pending(home: home))
        Trust.record(.notRunning, home: home)
        check("a proof that sees the guard not running sets the step waiting again", Trust.pending(home: home))
        Trust.putOff(at: .notRunning, home: home)
        check("and Later after that leaves it waiting", Trust.pending(home: home))
        Trust.record(.cannotTell, home: home)
        check("a proof that could not tell changes nothing", Trust.pending(home: home))
        Trust.record(.proved, home: home)
        check("a proof that proves the guard answers it", !Trust.pending(home: home))

        // A note left from when the wiki was for ChatGPT, read by an owner who
        // has since changed to Claude alone.
        Trust.setPending(true, home: home)
        check("a waiting note is not shown to an owner whose choice is Claude alone",
              !Trust.pending(home: home, for: .claude))
        check("and is shown to one who uses ChatGPT, alone or with Claude",
              Trust.pending(home: home, for: .chatgpt) && Trust.pending(home: home, for: .both))
        let model = flow.homeModel
        model.assistant = .claude
        model.refreshTrust(home: home)
        check("at home, for Claude alone, the Trust screen is not waiting", !model.trustPending)
        model.assistant = .both
        model.refreshTrust(home: home)
        check("at home, for both, it is", model.trustPending)
        Trust.setPending(false, home: home)
        model.refreshTrust(home: home)

        // --- a wiki newer than this app ---
        model.assistant = .claude
        model.wikiVersion = "0.9.0"; model.packVersion = "0.9.0"
        check("on a wiki of this app's own version, Change is offered", model.canChangeAssistant)
        model.tiles = [HomeModel.Tile(kind: .item, key: "trips", title: "Trip planning", why: "", detail: "",
                                      how: .silent, paid: false, state: .running)]
        check("but not while something is being added", !model.canChangeAssistant)
        flow.mode = .home
        flow.beginUpdate(changingAssistant: true)
        check("and pressing it then would start nothing", flow.mode == .home && !flow.askingAssistant)
        model.tiles = []
        model.wikiVersion = "0.9.1"
        check("on a wiki newer than this app, Change is hidden", !model.canChangeAssistant)
        flow.beginUpdate(changingAssistant: true)
        check("and neither Change nor Update can start this app's older updater",
              flow.mode == .home && !flow.askingAssistant)
        flow.beginUpdate()
        check("by either door", flow.mode == .home)
        model.safetyOff = true
        check("a guard that looks off on a newer wiki is not this app's to repair", model.repairIsForANewerMoblee)
        var ended = false
        model.repair { ended = true }
        check("and Repair, if it were ever asked for, runs nothing and reports no failure",
              ended && !model.repairFailed)
        model.wikiVersion = "0.9.0"
        check("on a wiki of this app's own version, the same guard is this app's to repair", !model.repairIsForANewerMoblee)
        model.safetyOff = false
        model.wikiVersion = ""; model.packVersion = ""

        // --- the hook entry that counts as on, for ChatGPT ---
        check("the entry this Moblee writes counts as on", HomeModel.coversBothWays("Bash|apply_patch"))
        check("so does one a later Moblee widens", HomeModel.coversBothWays("Bash|apply_patch|write_file"))
        check("one that covers the shell alone does not", !HomeModel.coversBothWays("Bash"))
        check("nor does an entry with no matcher", !HomeModel.coversBothWays(nil))

        // --- a ChatGPT app with no agent inside it ---
        let apps = home.appendingPathComponent("logic-check/apps", isDirectory: true)
        let older = apps.appendingPathComponent("older/ChatGPT.app", isDirectory: true)
        let newest = apps.appendingPathComponent("newest/ChatGPT.app", isDirectory: true)
        let fmApps = FileManager.default
        try? fmApps.createDirectory(at: older.appendingPathComponent("Contents/Resources"), withIntermediateDirectories: true)
        try? fmApps.createDirectory(at: newest.appendingPathComponent("Contents/Resources"), withIntermediateDirectories: true)
        let agent = newest.appendingPathComponent("Contents/Resources/codex")
        try? "#!/bin/sh\n".write(to: agent, atomically: true, encoding: .utf8)
        try? fmApps.setAttributes([.posixPermissions: 0o755], ofItemAtPath: agent.path)
        check("a ChatGPT app with its agent inside is ready", ChatGPTApp.state(of: newest) == .ready)
        check("a ChatGPT app with no agent inside is an older one, not a ready one", ChatGPTApp.state(of: older) == .older)
        check("no app at all is missing", ChatGPTApp.state(of: apps.appendingPathComponent("none/ChatGPT.app")) == .missing
              && ChatGPTApp.state(of: nil) == .missing)
        check("the older one is named as such, with where to get the newest",
              ChatGPTApp.olderSentence == "Your ChatGPT app is an older one. Get the newest from chatgpt.com/download.")
        check("the name question names no assistant",
              !NameScreen.words.contains("Claude") && !NameScreen.words.contains("ChatGPT"))

        // --- the look for a newer Moblee (v0.9.3) ---
        // Only a plain version is ever taken from GitHub's answer, and the
        // download address is built here, so nothing in a tampered answer can
        // choose where an owner is sent.
        check("a release tag reads as its version, with or without the v",
              NewerRelease.version(fromTag: "v0.9.3") == "0.9.3" && NewerRelease.version(fromTag: "0.10.0") == "0.10.0")
        let hostile = ["", "v", "1", "1.2.3.4.5", "1.2.x", "1..2", "-1.2", "12345.1", "0.9.3 ", " 0.9.3",
                       "v0.9.3;rm -rf ~", "0.9.3/../../x", "https://example.com/x.zip", "0.9.3\n", "１.２.３"]
        check("anything but a plain version is refused, including addresses, paths and commands",
              hostile.allSatisfy { NewerRelease.version(fromTag: $0) == nil })
        func answer(_ o: [String: Any]) -> Data { (try? JSONSerialization.data(withJSONObject: o)) ?? Data() }
        let app = [["name": "Moblee-0.9.3.zip"], ["name": "appcast.xml"]]
        check("GitHub's answer for the latest release is read for its tag",
              NewerRelease.version(fromResponse: answer(["tag_name": "v0.9.3", "draft": false, "prerelease": false,
                                                         "assets": app])) == "0.9.3")
        // (v0.15.0) The updater installs from the release's signed appcast, so a
        // release carrying the zip without the appcast is not offered.
        check("a release with the app but no appcast is not offered, since Install would find nothing",
              NewerRelease.version(fromResponse: answer(["tag_name": "v0.9.3", "assets": [["name": "Moblee-0.9.3.zip"]]])) == nil)
        // (v0.15.0) The updater's own rule, never backwards, checked with both numbers.
        check("the updater takes only a version newer in both its build number and its version",
              Updater.isNewer(build: 19, version: "0.15.1", than: 18, "0.15.0")
              && Updater.isNewer(build: 20, version: "0.16.0", than: 18, "0.15.0")
              && !Updater.isNewer(build: 18, version: "0.15.1", than: 18, "0.15.0")
              && !Updater.isNewer(build: 19, version: "0.14.9", than: 18, "0.15.0")
              && !Updater.isNewer(build: 19, version: "0.15.0", than: 18, "0.15.0")
              && !Updater.isNewer(build: 17, version: "0.14.0", than: 18, "0.15.0")
              && !Updater.isNewer(build: 19, version: "0.15.x", than: 18, "0.15.0")
              && Updater.isNewer(build: 19, version: "0.10.0", than: 18, "0.9.9"))
        check("a draft or a pre-release is never offered",
              NewerRelease.version(fromResponse: answer(["tag_name": "v0.9.3", "draft": true, "assets": app])) == nil
              && NewerRelease.version(fromResponse: answer(["tag_name": "v0.9.3", "prerelease": true, "assets": app])) == nil)
        check("a release that does not yet carry the app, or carries another version's, is not offered",
              NewerRelease.version(fromResponse: answer(["tag_name": "v0.9.3"])) == nil
              && NewerRelease.version(fromResponse: answer(["tag_name": "v0.9.3", "assets": [["name": "Moblee-0.9.2.zip"]]])) == nil
              && NewerRelease.version(fromResponse: answer(["tag_name": "v0.9.3", "assets": [["name": "Source code (zip)"]]])) == nil)
        check("an answer without a tag, a tag that is not a version, or no JSON at all gives nothing",
              NewerRelease.version(fromResponse: answer(["name": "Moblee 0.9.3"])) == nil
              && NewerRelease.version(fromResponse: answer(["tag_name": "latest"])) == nil
              && NewerRelease.version(fromResponse: Data("<html>rate limited</html>".utf8)) == nil)
        check("Download opens the app itself, on this project's own releases",
              NewerRelease.downloadURL(for: "0.9.3")?.absoluteString
                == "https://github.com/mosabs2/moblee/releases/download/v0.9.3/Moblee-0.9.3.zip")
        check("and no address is built from anything but a plain version",
              hostile.allSatisfy { NewerRelease.downloadURL(for: $0) == nil })
        check("a newer version is offered", NewerRelease.offer(latest: "0.9.3", current: "0.9.2", setAside: nil) == "0.9.3")
        check("the same or an older version is not",
              NewerRelease.offer(latest: "0.9.2", current: "0.9.2", setAside: nil) == nil
              && NewerRelease.offer(latest: "0.9.1", current: "0.9.2", setAside: nil) == nil)
        check("0.10.0 counts as newer than 0.9.9", NewerRelease.offer(latest: "0.10.0", current: "0.9.9", setAside: nil) == "0.10.0")
        // (v0.10.0) Both comparisons read a version as numbers, never as text, so the
        // ten in 0.10.0 is ten and not a one followed by a nought. Said of this
        // release and the one before it, which is the comparison every 0.9.6 app on
        // an owner's Mac is about to make.
        check("0.10.0 counts as newer than 0.9.6, in both places that compare versions",
              HomeModel.isNewer("0.10.0", than: "0.9.6") && Placement.newer("0.10.0", than: "0.9.6")
              && !HomeModel.isNewer("0.9.6", than: "0.10.0") && !Placement.newer("0.9.6", than: "0.10.0"))
        // (0.15.1) One comparison now, lenient for the screens and strict for the updater.
        check("a version part that is not a number counts as 0 on the screens, and the updater refuses it",
              Versions.newer("0.15.x", than: "0.14.9") && !Versions.newer("0.15.x", than: "0.14.9", strict: true)
              && Versions.newer("0.15.1", than: "0.15.0", strict: true) && !Versions.newer("", than: "0.1", strict: true))
        check("Not now keeps that version away, and a newer one is offered again",
              NewerRelease.offer(latest: "0.9.3", current: "0.9.2", setAside: "0.9.3") == nil
              && NewerRelease.offer(latest: "0.9.4", current: "0.9.2", setAside: "0.9.3") == "0.9.4")
        check("no answer offers nothing", NewerRelease.offer(latest: nil, current: "0.9.2", setAside: nil) == nil)
        NewerRelease.setAside("0.9.3", home: home)
        check("Not now is remembered in the owner's own Moblee settings", NewerRelease.setAside(home: home) == "0.9.3")
        NewerRelease.setAside("0.9.3; rm -rf ~", home: home)
        check("and only a plain version is ever written there", NewerRelease.setAside(home: home) == "0.9.3")
        let day = Date(timeIntervalSince1970: 1_790_236_800)   // 24 September 2026, midday UTC
        NewerRelease.note(home: home, version: "0.9.3", now: day)
        check("an answer had today is used today without asking again",
              NewerRelease.askedToday(home: home, now: day) == (true, "0.9.3"))
        check("and tomorrow the app asks again",
              NewerRelease.askedToday(home: home, now: day.addingTimeInterval(86_400)).asked == false)
        try? "rubbish\n".write(to: NewerRelease.noteFile(home: home), atomically: true, encoding: .utf8)
        check("a note that cannot be read counts as not asked", NewerRelease.askedToday(home: home, now: day).asked == false)
        check("a practice run with no release switch asks nobody",
              NewerRelease.source(practice: true, args: ["Moblee", "--home", "/tmp/x", "--check-logic"]) == nil)
        check("told --live-release it asks GitHub, told --release-url it asks that address",
              NewerRelease.source(practice: true, args: ["--live-release"]) == NewerRelease.latestURL
              && NewerRelease.source(practice: true, args: ["--release-url", "http://10.255.255.1/x"])?.absoluteString == "http://10.255.255.1/x")
        check("a released app always asks GitHub itself, whatever it is started with",
              NewerRelease.source(practice: false, args: []) == NewerRelease.latestURL
              && NewerRelease.source(practice: false, args: ["--release-url", "https://example.com"]) == NewerRelease.latestURL)
        let shown = HomeModel()
        shown.wikiVersion = "0.9.2"; shown.packVersion = "0.9.2"; shown.newerRelease = "9.9.9"
        check("the line may show on the ordinary home screen", shown.newerReleaseLineAllowed)
        shown.wikiVersion = "0.7.0"
        check("but never over an update this app can make", shown.updateAvailable && !shown.newerReleaseLineAllowed)
        shown.wikiVersion = "0.9.2"; shown.needsRepair = true
        check("nor over a repair", !shown.newerReleaseLineAllowed)
        shown.needsRepair = false; shown.explaining = HomeModel.Tile(kind: .item, key: "x", title: "", why: "", detail: "", how: .silent, paid: false)
        check("nor over an explanation", !shown.newerReleaseLineAllowed)

        // --- the install diary a repair leaves (v0.9.4) ---
        // Repair changes an owner's Mac and used to write nothing at all, so a
        // Mac whose guard or skills had been put back carried no record of it,
        // and the check-up, which reads the diary, could not see that it had
        // happened. The lines are written from here rather than from the two
        // scripts, because the installer and the updater run those same scripts
        // and keep the diary themselves, and because only the app knows the
        // wiki's folder name — which is the thing that has to be kept out.
        let ownersWiki = URL(fileURLWithPath: "/Users/someone/Wiki/Alexandra Wiki", isDirectory: true)
        let theirHome = URL(fileURLWithPath: "/Users/someone", isDirectory: true)
        check("the diary writes the wiki's place, and its folder name, as <wiki>",
              Diary.redact("kept a copy of /Users/someone/Wiki/Alexandra Wiki/CLAUDE.md",
                           home: theirHome, vault: ownersWiki) == "kept a copy of <wiki>/CLAUDE.md"
                  && Diary.redact("the wiki called Alexandra Wiki", home: theirHome, vault: ownersWiki)
                      == "the wiki called <wiki>")
        check("and macOS's /private in front of either is taken with it",
              Diary.redact("/private/Users/someone/Wiki/Alexandra Wiki/x", home: theirHome, vault: ownersWiki) == "<wiki>/x")
        check("the home folder is written as ~, so the diary carries no account name",
              Diary.redact("installed /Users/someone/.claude/hooks/bash-guard.py", home: theirHome, vault: ownersWiki)
                  == "installed ~/.claude/hooks/bash-guard.py"
                  && Diary.redact("/private/Users/someone/.codex", home: theirHome, vault: ownersWiki) == "~/.codex")
        check("an owner's name never reaches the diary, not even through the wiki's folder name",
              !Diary.redact("/Users/someone/Wiki/Alexandra Wiki and Alexandra Wiki again",
                            home: theirHome, vault: ownersWiki).contains("Alexandra"))
        // Written for real into the practice home, twice, since the file is
        // added to and never replaced: a repair must not lose what an install said.
        let diaryFile = Diary.file(home: home)
        try? FileManager.default.removeItem(at: diaryFile)
        Diary.write("=== Moblee install begins ===", home: home, vault: nil)
        Diary.write("repair: started", home: home, vault: nil)
        Diary.writeOutput("installed something\n\n  and kept the old one  \n", home: home, vault: nil)
        let written = (try? String(contentsOf: diaryFile, encoding: .utf8)) ?? ""
        check("the diary is added to and never replaced, one stamped line at a time",
              written.contains("=== Moblee install begins ===") && written.contains("  repair: started")
                  && written.contains("    | installed something")
                  && written.contains("    | and kept the old one")
                  && written.split(separator: "\n").count == 4
                  && written.split(separator: "\n").allSatisfy {
                      $0.range(of: "^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}  ",
                               options: .regularExpression) != nil
                  })
        try? FileManager.default.removeItem(at: diaryFile)
        Diary.writeOutput((1...50).map { "line \($0)" }.joined(separator: "\n"), home: home, vault: nil)
        let manyLines = ((try? String(contentsOf: diaryFile, encoding: .utf8)) ?? "").split(separator: "\n")
        check("a step's own output is kept, but never without end",
              manyLines.count == 31 && manyLines.last?.hasSuffix("(20 more line(s) not kept)") == true)
        try? FileManager.default.removeItem(at: diaryFile)

        // --- the move, when another Moblee is open (v0.9.4) ---
        // The app used to refuse the move outright, and to refuse it whenever
        // ANY second Moblee was open, wherever it was running from. Now only the
        // copy at the destination is in the way, it is asked to close the way
        // one Mac app asks another, and the two ways that can end have two
        // different sentences: an owner mid-install must not be sent to close
        // the app that is doing the installing.
        check("a copy that took the quit request and stayed is busy; one that could not be asked is merely open",
              Placement.refusal(requestsSent: true) == .otherMobleeIsBusy
                  && Placement.refusal(requestsSent: false) == .anotherMobleeIsOpen)
        let moveSentences = Placement.Failure.allCases.map { PlacementScreen.sentence(failed: $0) }
        check("the two say different things, and the busy one says why",
              PlacementScreen.sentence(failed: .otherMobleeIsBusy)
                  == "The Moblee in Applications is busy with your wiki. Let it finish, then open this one again."
                  && PlacementScreen.sentence(failed: .anotherMobleeIsOpen)
                      == "The Moblee in Applications would not close. Click its window, press Command and Q, then open this one again.")
        // (v0.9.4) Five ways a move can fail, and four sentences. This used to
        // be checked as "four different sentences" under a name that said no
        // two were the same, which was untrue of the code it stood over and
        // would have been satisfied by any four, in any places. What is
        // actually wanted is this: the three an owner can do something about
        // each have words of their own, and the two that are Moblee failing to
        // make a good copy of itself — the copy did not come out whole, or its
        // download mark would not clear — leave the Mac exactly as it was and
        // ask the owner for the same one thing, so they share the general
        // advice. Two different technical reasons for the same next step would
        // tell an owner who reads little nothing they can use.
        let generalAdvice = PlacementScreen.sentence(failed: nil)
        let ownWords: [Placement.Failure] = [.anotherMobleeIsOpen, .otherMobleeIsBusy, .somethingElseThere]
        let sameAdvice: [Placement.Failure] = [.copyIncomplete, .markNotCleared]
        check("every way a move can fail has a sentence; the three an owner can act on have their own, "
              + "and only the two that changed nothing share the general advice",
              Placement.Failure.allCases.count == ownWords.count + sameAdvice.count
                  && moveSentences.allSatisfy { !$0.isEmpty }
                  && Set(ownWords.map { PlacementScreen.sentence(failed: $0) }).count == ownWords.count
                  && ownWords.allSatisfy { PlacementScreen.sentence(failed: $0) != generalAdvice }
                  && sameAdvice.allSatisfy { PlacementScreen.sentence(failed: $0) == generalAdvice }
                  && Set(moveSentences).count == 4)
        // Nothing of this app's own is ever in the way of the move: this
        // process is left out of the list, whatever it is running from.
        check("the copy this very process is running from is never counted as one in the way",
              Placement.others(at: Placement.running).isEmpty)

        // --- a skill wearing a Moblee name that Moblee did not put there (v0.9.4) ---
        // An owner who installed with ChatGPT before the record existed had
        // Moblee's own skills in ~/.agents/skills, from an earlier Moblee. The
        // app compared them only with the pack it carries, found them different,
        // said a skill was missing, and offered a Repair whose script would not
        // replace a skill it could not prove Moblee had put there. The repair
        // could never succeed, and it was offered every time the app opened.
        let fmSkills = FileManager.default
        let yardS = home.appendingPathComponent("logic-check/skills", isDirectory: true)
        try? fmSkills.removeItem(at: yardS)
        func skillFile(_ at: URL, _ text: String) {
            try? fmSkills.createDirectory(at: at, withIntermediateDirectories: true)
            try? text.write(to: at.appendingPathComponent("SKILL.md"), atomically: true, encoding: .utf8)
        }
        let thisPack = yardS.appendingPathComponent("pack-new", isDirectory: true)
        skillFile(thisPack.appendingPathComponent("skills/companion"), "companion, this Moblee\n")
        skillFile(thisPack.appendingPathComponent("skills/brain"), "brain, this Moblee\n")
        let skillsHome = yardS.appendingPathComponent("home", isDirectory: true)
        let olderPack = skillsHome.appendingPathComponent("Library/Application Support/Moblee/pack-0.9.0",
                                                          isDirectory: true)
        skillFile(olderPack.appendingPathComponent("skills/companion"), "companion, an earlier Moblee\n")
        skillFile(olderPack.appendingPathComponent("skills/brain"), "brain, an earlier Moblee\n")
        // ChatGPT's folder, as the owner's Mac had it: an earlier Moblee's
        // copies, and no record anywhere saying Moblee put them there.
        skillFile(skillsHome.appendingPathComponent(".agents/skills/companion"), "companion, an earlier Moblee\n")
        skillFile(skillsHome.appendingPathComponent(".agents/skills/brain"), "brain, an earlier Moblee\n")
        let survey = HomeModel()
        var answer = survey.surveySkillsForTest(pack: thisPack, home: skillsHome, assistant: .chatgpt)
        check("an earlier Moblee's copy of a skill is recognised as Moblee's, by its content, from the packs left on this Mac",
              answer.put && answer.foreign.isEmpty)
        // Now one of them is the owner's own, matching no Moblee pack at all.
        skillFile(skillsHome.appendingPathComponent(".agents/skills/brain"), "my own brain skill\n")
        answer = survey.surveySkillsForTest(pack: thisPack, home: skillsHome, assistant: .chatgpt)
        check("a skill matching no Moblee pack is named, and is never taken for one a repair can replace",
              answer.foreign == ["brain"] && answer.put)
        // And what the app has proved is written down where the skills script
        // looks for it. The script replaces only a skill it can prove Moblee
        // put there; the record is where that proof lives; a skill left by an
        // install from before the record existed is in no record, which is why
        // the repair could never succeed. Only a skill that matches a pack is
        // ever written down: the owner's own is named on the screen instead.
        let noted = survey.recordEarlierMoblees()
        let recordNow = (try? String(contentsOf: skillsHome.appendingPathComponent(".config/moblee/skills-chatgpt"),
                                     encoding: .utf8)) ?? ""
        check("a skill the app has proved an earlier Moblee left is written into the skills script's own record, and the owner's is not",
              noted == ["companion"] && recordNow == "companion\n"
                  && HomeModel.recordedAsMoblees("companion", kind: "chatgpt", home: skillsHome)
                  && !HomeModel.recordedAsMoblees("brain", kind: "chatgpt", home: skillsHome))
        check("and writing it down a second time adds nothing",
              survey.recordEarlierMoblees().isEmpty
                  && !HomeModel.addToRecord("companion", kind: "chatgpt", home: skillsHome)
                  && ((try? String(contentsOf: skillsHome.appendingPathComponent(".config/moblee/skills-chatgpt"),
                                   encoding: .utf8)) ?? "") == "companion\n")
        check("and the screen says which skill it is and what to do about it",
              HomeModel.foreignSkillSentence(answer.foreign, talksTo: "ChatGPT")
                  == "A skill called “brain” is not Moblee's, and Moblee will not change it. "
                      + "Ask ChatGPT to rename it, then open Moblee again.")
        check("more than one is named together, and a long list is cut short",
              HomeModel.foreignSkillSentence(["a", "b"], talksTo: "Claude")
                  == "These skills are not Moblee's: “a”, “b”. Moblee will not change them. "
                      + "Ask Claude to rename them, then open Moblee again."
                  && HomeModel.foreignSkillSentence(["a", "b", "c", "d", "e"], talksTo: "Claude")
                      .contains("“a”, “b”, “c”, and 2 more"))
        // A skill that is simply not there is nothing to name: the repair puts it in.
        try? fmSkills.removeItem(at: skillsHome.appendingPathComponent(".agents/skills/brain"))
        answer = survey.surveySkillsForTest(pack: thisPack, home: skillsHome, assistant: .chatgpt)
        check("a skill that is missing altogether is a repair, not something of the owner's",
              answer.put && answer.foreign.isEmpty)
        // This pack's own copies in place: nothing to do, and nothing to say.
        skillFile(skillsHome.appendingPathComponent(".agents/skills/companion"), "companion, this Moblee\n")
        skillFile(skillsHome.appendingPathComponent(".agents/skills/brain"), "brain, this Moblee\n")
        answer = survey.surveySkillsForTest(pack: thisPack, home: skillsHome, assistant: .chatgpt)
        check("this Moblee's own copies in place ask for nothing", !answer.put && answer.foreign.isEmpty)
        // The record the skills script keeps, read exactly as the script reads it.
        let recordFile = skillsHome.appendingPathComponent(".config/moblee/skills-chatgpt")
        try? fmSkills.createDirectory(at: recordFile.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? "companion\nbrain\n".write(to: recordFile, atomically: true, encoding: .utf8)
        check("a name in the skills script's own record is Moblee's, and one that is not there is not",
              HomeModel.recordedAsMoblees("companion", kind: "chatgpt", home: skillsHome)
                  && !HomeModel.recordedAsMoblees("companio", kind: "chatgpt", home: skillsHome)
                  && !HomeModel.recordedAsMoblees("gym-log", kind: "chatgpt", home: skillsHome))
        check("with no record at all, Claude's folder counts as Moblee's and ChatGPT's does not, as the script itself decides",
              HomeModel.recordedAsMoblees("companion", kind: "claude", home: yardS)
                  && !HomeModel.recordedAsMoblees("companion", kind: "chatgpt", home: yardS))
        // The whole-folder comparison, which is the one the script makes.
        let treeA = yardS.appendingPathComponent("tree-a", isDirectory: true)
        let treeB = yardS.appendingPathComponent("tree-b", isDirectory: true)
        skillFile(treeA, "same\n"); skillFile(treeB, "same\n")
        check("two folders holding the same files match", HomeModel.sameTree(treeA, treeB))
        try? "ignored".write(to: treeB.appendingPathComponent(".DS_Store"), atomically: true, encoding: .utf8)
        check("and Finder's own .DS_Store is not counted, as diff is told not to count it",
              HomeModel.sameTree(treeA, treeB))
        try? "extra".write(to: treeB.appendingPathComponent("more.md"), atomically: true, encoding: .utf8)
        check("a file in one and not the other does not match", !HomeModel.sameTree(treeA, treeB))
        try? fmSkills.removeItem(at: treeB.appendingPathComponent("more.md"))
        try? "changed\n".write(to: treeB.appendingPathComponent("SKILL.md"), atomically: true, encoding: .utf8)
        check("nor does the same file with different words in it", !HomeModel.sameTree(treeA, treeB))
        check("nor a folder that is not there at all",
              !HomeModel.sameTree(treeA, yardS.appendingPathComponent("no-such-tree")))

        // --- how big the words are (v0.9.4) ---
        // The window was nailed to 720 by 520 and every size in the app is
        // written in points, so an owner with poor eyesight could do nothing
        // at all about it: macOS's own text-size setting reaches none of it.
        // (0.18.0) Five steps, made bigger and smaller by two controls and by
        // Command-plus and Command-minus, which stop at either end.
        check("the five steps run from normal to three quarters bigger again, each named for the owner",
              TextSize.Step.allCases.map(\.scale) == [1.00, 1.12, 1.25, 1.50, 1.75]
                  && TextSize.Step.allCases.map(\.name)
                      == ["Normal", "A little bigger", "Bigger", "Much bigger", "Biggest"])
        check("one press moves one step, and stops at either end rather than going round",
              TextSize.Step.normal.up == .littleBigger && TextSize.Step.largest.up == nil
                  && TextSize.Step.normal.down == nil && TextSize.Step.largest.down == .muchBigger)
        check("the old biggest is still called biggest by the code written against three steps",
              TextSize.Step.biggest == .muchBigger && TextSize.Step.biggest.scale == 1.5)
        let wasStep = TextSize.shared.step
        TextSize.shared.step = .largest
        TextSize.shared.bigger()
        check("Command-plus at the biggest does nothing", TextSize.shared.step == .largest)
        TextSize.shared.smaller()
        check("and Command-minus comes down one step", TextSize.shared.step == .muchBigger)
        TextSize.shared.actualSize()
        check("and Command-0 puts the words back to normal", TextSize.shared.step == .normal)
        TextSize.shared.step = .largest
        check("the screens not yet rebuilt stop at the old biggest, the most they were laid out for",
              Theme.scale == 1.5 && Theme.leastWidth == 1080 && Theme.leastHeight == 780)
        TextSize.shared.step = .normal
        let plainFont = Theme.font(24, .semibold)
        let plainPoints = Theme.pt(200)
        let plainWindow = (Theme.leastWidth, Theme.leastHeight)
        check("at the normal size nothing is changed at all: the window is still 720 by 520",
              plainPoints == 200 && plainWindow == (720, 520))
        TextSize.shared.step = .biggest
        check("at the biggest, a size, a card's width and the window's least size have all grown together",
              Theme.scale == 1.5 && Theme.pt(200) == 300 && Theme.font(24, .semibold) != plainFont
                  && Theme.leastWidth == 1080 && Theme.leastHeight == 780)
        check("and a card 200 points wide is never left 200 points wide while its words grow",
              Theme.pt(200) > plainPoints)
        // Kept, and still there the next time the app is opened. Read through
        // a second UserDefaults of its own, which is what a second opening is.
        let store = TextSize.store
        store.set("do not touch", forKey: "moblee.logic-check.something-else")
        TextSize.shared.step = .bigger
        check("the step is kept under Moblee's own key, as its size in hundredths", TextSize.key == "moblee.textSize"
                  && store.integer(forKey: TextSize.key) == 125)
        check("and is read back as itself by an app opening afresh", TextSize.read(from: store) == .bigger)
        // (0.18.0) The owner's choice from before, carried over exactly.
        do {
            let before = UserDefaults(suiteName: "moblee.logic-check.three-steps") ?? .standard
            before.set(0, forKey: TextSize.key)
            let normal = TextSize.read(from: before)
            before.set(1, forKey: TextSize.key)
            let quarter = TextSize.read(from: before)
            before.set(2, forKey: TextSize.key)
            let half = TextSize.read(from: before)
            before.removeObject(forKey: TextSize.key)
            check("a size kept by a Moblee with three steps is read as the same size",
                  normal == .normal && quarter == .bigger && half == .muchBigger
                      && quarter.scale == 1.25 && half.scale == 1.5)
        }
        check("nothing else kept in the same settings is disturbed",
              store.string(forKey: "moblee.logic-check.something-else") == "do not touch")
        let unsaid = UserDefaults(suiteName: "moblee.logic-check.never-set") ?? .standard
        check("an owner who has never set it reads as normal", TextSize.read(from: unsaid) == .normal)
        TextSize.write(.biggest, to: unsaid)
        check("and what is written there is read back", TextSize.read(from: unsaid) == .biggest)
        unsaid.set(7, forKey: TextSize.key)
        check("a step some later Moblee knows and this one does not is read as normal, never refused",
              TextSize.read(from: unsaid) == .normal)
        unsaid.removeObject(forKey: TextSize.key)
        // The practice switch that draws a screen bigger writes nothing.
        let keptNow = store.integer(forKey: TextSize.key)
        TextSize.shared.drawAt(.biggest)
        check("drawing a screen at a bigger size leaves the owner's own choice exactly as it was",
              Theme.scale == 1.5 && store.integer(forKey: TextSize.key) == keptNow)
        check("and --text-scale is a practice switch, so a released Moblee never sees it",
              Practice.switches.contains("--text-scale"))
        // Put back what was kept before this check ran, really written, so that
        // the next practice run starts at the size it would have started at.
        TextSize.shared.step = wasStep

        // --- Escape, and where it must do nothing (v0.9.4) ---
        // The quiet place under the big button is not always a "not now": on
        // the home screen it is "Open Claude", and Escape must never press it.
        check("Escape does what \"Not now\" does", QuietWords.escapeCancels("Not now"))
        check("and nothing at all where the quiet words are something else, or where there are none",
              !QuietWords.escapeCancels("Open Claude")
                  && !QuietWords.escapeCancels("Show what happened")
                  && !QuietWords.escapeCancels("Later")
                  && !QuietWords.escapeCancels("What did Moblee make?")
                  && !QuietWords.escapeCancels(nil))
        // (stage 4b, cold review H1) On the rebuilt screens Return presses the
        // main button, and Escape only a quiet one that simply closes: never
        // one that puts off a safety step, writes a lasting mark or opens help.
        check("on a rebuilt screen Return presses the main button, Escape only a quiet one that simply closes, and neither a secondary",
              MobleeButton.shortcut(.main) == .defaultAction
                  && MobleeButton.shortcut(.quiet, closes: true, title: "Not now") == .cancelAction
                  && MobleeButton.shortcut(.quiet) == nil
                  && MobleeButton.shortcut(.secondary) == nil && MobleeButton.shortcut(.secondary, closes: true) == nil)
        check("Escape never presses Later, Make a new wiki or I can't see Code, whatever a screen says of them",
              ["Later", "Make a new wiki", "I can't see Code"].allSatisfy {
                  MobleeButton.shortcut(.quiet, closes: true, title: $0) == nil
              })
        // The Trust screen's quiet button puts the guard step off: it is never
        // marked as closing, so Escape there does nothing.
        check("Escape on the Trust screen does nothing: its quiet button puts the safety step off",
              TrustScreen.quietEscapes == false)

        // --- (stage 2, adding) the black window's three steps, on one panel ---
        // The three Terminal cards (v0.9.4) are the Your turn panel's three
        // numbered lines, in the words they always had, and the window opens
        // only from that panel's one button, never from Before.
        check("add panel: the black window's three steps are in the words they have always had",
              AddPanel.terminalSteps.map(\.title) == ["It types for itself", "Your Mac password", "Wait"]
                  && AddPanel.terminalSteps.map(\.detail)
                      == ["Press Return if it asks you to", "Nothing shows as you type. That is normal.",
                          "Downloads take a while. Then close it."])
        do {
            let black = HomeModel.Tile(kind: .item, key: "videos", title: "Watch and summarise videos",
                                       why: "", detail: "", how: .terminal, paid: false)
            check("add panel: Before says a black window is coming, Your turn shows its three steps, and its one button opens it",
                  AddPanel.needs(black) == "Watch a black window, and type your Mac password if it asks"
                      && AddPanel.yourTurnSteps(black) == AddPanel.terminalSteps
                      && AddPanel.openTitle(black) == "Open the black window"
                      && AddPanel.yourTurnTitle(black) == "Your turn: a black window")
        }

        // --- laid out right to left (v0.9.4) ---
        // macOS mirrors a whole app when the Mac's own language is read right to
        // left, Arabic among them, and Moblee had never been looked at in that
        // state. Most of the mirroring is SwiftUI's own — leading and trailing,
        // an offset, a position, a drawn path, the edge a screen slides from —
        // and what is left is these decisions, which nothing would have caught.
        check("--rtl is a practice switch, so a released Moblee is laid out the way the Mac is set to and never the way it was asked",
              Practice.switches.contains("--rtl"))
        check("the back arrow points the way back goes, and is named so that it turns round with the words",
              Layout.backSymbol == "chevron.backward.circle.fill"
                  && !Layout.backSymbol.contains("left") && !Layout.backSymbol.contains("right"))
        check("and so is the arrow that means \"to there\", on the move to Applications",
              Layout.onwardsSymbol == "arrow.forward"
                  && !Layout.onwardsSymbol.contains("left") && !Layout.onwardsSymbol.contains("right"))
        check("a new screen arrives from the side \"on\" is on: the right where the words run left to right, the left where they run the other way",
              Layout.side(of: Layout.arrives, mirrored: false) == .right
                  && Layout.side(of: Layout.arrives, mirrored: true) == .left)
        check("and the screen before it leaves by the other side, whichever way that is",
              Layout.side(of: Layout.leaves, mirrored: false) == .left
                  && Layout.side(of: Layout.leaves, mirrored: true) == .right
                  && Layout.arrives != Layout.leaves)
        // (0.16.0) The two quiet lines that sat in the home screen's bottom
        // corners are inside the corner menu now, and the menu sits where
        // "Bigger text" sits on every other screen.
        check("the home screen's read-aloud and menu sit in the top corner the reading ends at, and swap over with it",
              Layout.side(ofCorner: Layout.homeMenuCorner, mirrored: false) == .right
                  && Layout.side(ofCorner: Layout.homeMenuCorner, mirrored: true) == .left
                  && Layout.homeMenuCorner == Layout.biggerTextCorner)
        check("the example's quiet line sits in the bottom corner the reading ends at, whichever way the words run",
              Layout.side(ofCorner: Layout.assistantCorner, mirrored: false) == .right
                  && Layout.side(ofCorner: Layout.assistantCorner, mirrored: true) == .left)
        check("\"Bigger text\" is in the corner the reading ends at, which is the other corner from the one it is in here",
              Layout.side(ofCorner: Layout.biggerTextCorner, mirrored: false) == .right
                  && Layout.side(ofCorner: Layout.biggerTextCorner, mirrored: true) == .left)
        // The opposite decision, which looks wrong and is right: an arrow that
        // is a letter inside an English line is NOT turned round, because the
        // line keeps the direction of its own words whatever the layout does.
        // Turned round, the update screen was drawn as "0.7.0 ← 0.8.1" on a
        // line still read left to right.
        check("an arrow that is a letter in a sentence is left alone, because the sentence keeps its own direction",
              Layout.versionsArrow == "→" && Layout.intoAFolder == "▸"
                  && HandoffScreen.cards(for: .claude, wiki: wikiName)[1].detail == "Wiki ▸ Sam Wiki")

        // --- an owner whose own name is not written in English (v0.9.4) ---
        // The Mac may be in English while the owner's name is Arabic. The name
        // is typed on one screen, shown on three more, and is what the wiki's
        // folder is called; a name read right to left inside a sentence read
        // left to right takes its own order from the sentence unless it is told
        // to stand on its own.
        // (the same Arabic given name as the first-run checks above use)
        let mixed = "نور Ali"
        check("the two marks that let a name stand on its own are put round it, and round nothing else",
              OwnWords.standingAlone(light) == "\u{2068}" + light + "\u{2069}"
                  && OwnWords.standingAlone("Sam") == "\u{2068}Sam\u{2069}")
        check("an empty name is left empty, so an owner who has typed nothing is shown nothing",
              OwnWords.standingAlone("") == "")
        let marked = OwnWords.standingAlone(light)
        let withoutMarks = String(String.UnicodeScalarView(
            marked.unicodeScalars.filter { $0.properties.generalCategory != .format }))
        check("the marks are invisible ones, and add no letter, digit or space to the name",
              withoutMarks == light && marked.count == light.count + 2)
        // Asked of the flow this check has been using all along, so that no
        // second one goes looking round the practice home.
        flow.ownerName = light
        check("a name typed in Arabic is kept exactly as typed, and the wiki folder is called after it",
              flow.trimmedName == light && flow.wikiName == light + " Wiki")
        flow.ownerName = mixed
        check("a name mixing Arabic and English is taken by its first word, as any other name is",
              flow.wikiName == light + " Wiki")
        flow.ownerName = "Sam Jones"
        check("and a name in English is still taken by its first word, exactly as before",
              flow.wikiName == "Sam Wiki")
        flow.ownerName = light
        let place = flow.freeLocation()
        check("no invisible mark ever reaches the folder's name or the place it is made in",
              !place.name.unicodeScalars.contains { $0.properties.generalCategory == .format }
                  && !place.url.path.contains(OwnWords.isolate) && !place.url.path.contains(OwnWords.pop)
                  && place.name == light + " Wiki")
        check("nor what is read aloud, which is left plain",
              !HandoffScreen.spoken(for: .claude, wiki: light + " Wiki").contains(OwnWords.isolate))

        // (v0.9.4, 26 September) The wiki folder's name is the other case, and
        // it wanted the opposite treatment. Told to stand on its own by the
        // first-strong mark, "نور Wiki" takes its direction from its first
        // letter, which is Arabic, and is drawn "Wiki نور" — while Finder,
        // which is where the owner is being sent to find it, shows "نور Wiki".
        // The hand-off's whole job is "find this folder", and it was naming it
        // backwards for every owner whose name is not written in English. A
        // folder name is given no mark of its own and takes the direction of
        // the line it sits in, which is an English line and reads left to
        // right, so the name comes first, as Finder writes it.
        let folder = light + " Wiki"
        check("a wiki folder's name is left exactly as Finder will show it, with no invisible mark at all",
              OwnWords.asFinderShowsIt(folder) == folder
                  && !OwnWords.asFinderShowsIt(folder).unicodeScalars
                      .contains { $0.properties.generalCategory == .format })
        check("and the screens that send an owner to that folder put no mark in it either",
              !HandoffScreen.cards(for: .claude, wiki: folder).contains {
                  $0.detail.contains(OwnWords.isolate) || $0.detail.contains(OwnWords.pop)
              } && HandoffScreen.cards(for: .claude, wiki: folder)[1].detail.hasSuffix(folder))
        // The two cases really are different, so that neither can quietly
        // become the other again.
        check("a name on its own still stands on its own, which is what settles the full stop after it",
              OwnWords.standingAlone(light) != OwnWords.asFinderShowsIt(light)
                  && OwnWords.standingAlone(light).hasPrefix(OwnWords.isolate))
        flow.ownerName = ""

        // --- the tile buttons the keyboard can now reach (v0.9.4) ---
        let aTile = HomeModel.Tile(kind: .item, key: "videos", title: "", why: "", detail: "",
                                   how: .terminal, paid: false)
        check("each tile's own buttons are named, so the keyboard and the walk can find them",
              RequestTile.buttonId(aTile) == "tile-videos" && RequestTile.doneId(aTile) == "tile-videos-done")
        // (v0.9.4) And the Get buttons on the check-up, which macOS puts in the
        // keyboard's way only where Full Keyboard Access has been switched on.
        check("each thing the Mac still needs has a named Get button, for the keyboard and for the walk",
              Checkup.need(.developerTools).getId == "get-apple-tools"
                  && Checkup.need(.claude).getId == "get-claude"
                  && Checkup.need(.chatgpt).getId == "get-chatgpt"
                  && Checkup.need(.obsidian).getId == "get-obsidian")

        // --- a repair must not be cut off half-way (v0.9.4) ---
        // An owner presses Repair in the copy in Applications; while the safety
        // script is writing into ~/.claude they open a freshly downloaded
        // Moblee and press "Move it there". That one finds this copy
        // (`Placement.others(at:)`), asks it to quit — and this copy used to say
        // yes, leaving "repair: started" in the diary with no ending line, the
        // Trust step never set waiting, and the check afterwards never run.
        check("a Moblee doing nothing lets itself be closed",
              !AppDelegate.busyWithWork)
        AppDelegate.repairing = true
        check("a Moblee half-way through a repair refuses to close, exactly as one half-way through an install does",
              AppDelegate.busyWithWork)
        AppDelegate.repairing = false
        check("and lets itself be closed again the moment the repair has ended",
              !AppDelegate.busyWithWork)
        // (v0.9.5) And a drop. Something dropped on Moblee is copied into the
        // wiki's inbox off the main thread, and a 90 MB scan takes a moment:
        // for that moment the wiki is being written to, and a quit would leave
        // one of Moblee's own hidden half-made copies in the owner's inbox with
        // no receipt at all. A count and not a flag, because two drops can be
        // in flight at once and the second ending must not let go of the first.
        AppDelegate.dropsInFlight += 1
        check("a Moblee part-way through putting a dropped file in the wiki refuses to close too",
              AppDelegate.busyWithWork)
        AppDelegate.dropsInFlight += 1
        AppDelegate.dropsInFlight -= 1
        check("and two drops at once are still busy when the first of them ends",
              AppDelegate.busyWithWork)
        AppDelegate.dropsInFlight -= 1
        check("and the moment the last drop has landed it lets itself be closed again",
              !AppDelegate.busyWithWork && AppDelegate.dropsInFlight == 0)
        // (0.15.1) The updater's Install and Relaunch is a quit. It must wait for
        // the smaller work too, which greys nothing else: Look again, an item
        // being added, and a check-up going through the Hub.
        check("a Moblee doing nothing lets the updater close it", !AppDelegate.busyForQuit)
        flow.homeModel.lookingAgain = true
        let quitLooking = AppDelegate.busyForQuit && !AppDelegate.busyWithWork
        flow.homeModel.lookingAgain = false
        flow.clinic.sending = true
        let quitSending = AppDelegate.busyForQuit
        flow.clinic.sending = false
        flow.homeModel.addingInTerminal = true
        let quitAdding = AppDelegate.busyForQuit
        flow.homeModel.addingInTerminal = false
        check("but not while it is looking again, sending a check-up, or adding an item (here, in a Terminal window)",
              quitLooking && quitSending && quitAdding && !AppDelegate.busyForQuit)
        // A drop waits for the three that run the pack's scripts over the wiki,
        // and never for another drop: two files let go over the Dock icon a
        // moment apart must both land.
        AppDelegate.dropsInFlight += 1
        check("but a drop does not make another drop wait, which is what two quick drops are",
              !AppDelegate.busyMakingOrMending)
        // The other half of the same fault, and the half nothing guarded: a
        // drop already refused to start under an update, and an update happily
        // started under a drop. Drop a 90 MB scan and press Update a second
        // later, and the updater's scripts rewrote and committed the wiki while
        // the copy was still running, so the copy's last step landed in the
        // middle of that commit.
        flow.mode = .home
        flow.beginUpdate()
        check("an update cannot start while a dropped file is still being copied into the wiki",
              flow.mode == .home && !flow.askingAssistant)
        var repairCameBack = false
        flow.homeModel.repair { repairCameBack = true }
        check("nor a repair, which runs the same scripts over the same wiki",
              repairCameBack && !AppDelegate.repairing && !flow.homeModel.repairFailed)
        AppDelegate.dropsInFlight -= 1
        flow.beginUpdate()
        check("and the moment the drop has landed, Update works again",
              flow.mode == .update)
        flow.cancelUpdateQuestion()
        check("the refusal the other copy shows is true of every one of those, and names none of them wrongly",
              PlacementScreen.sentence(failed: .otherMobleeIsBusy).contains("busy with your wiki")
                  && !PlacementScreen.sentence(failed: .otherMobleeIsBusy).contains("making, updating"))

        // --- the diary must not name a fault that was not found (v0.9.4) ---
        // The diary is the one file an owner is told is safe to send when they
        // need help. A script that exits non-zero and a check that then finds
        // nothing wrong used to share one ending line, and that line named the
        // last of the three reasons — "one of Moblee's skills is not this
        // Moblee's copy" — about a Mac with nothing wrong with its skills.
        let mended = HomeModel()
        check("with nothing wrong, there is no reason to name",
              mended.repairReason == "nothing")
        check("a repair that mended everything says so",
              HomeModel.repairEnding(stepDidNotFinish: false, stillWrong: false, reason: "nothing")
                  == "repair: ended; nothing is still wrong")
        check("a repair that left something wrong says what is still wrong",
              HomeModel.repairEnding(stepDidNotFinish: true, stillWrong: true,
                                     reason: "the delete guard is off")
                  == "repair: ENDED WITHOUT PUTTING IT RIGHT; still wrong: the delete guard is off")
        check("and a step that did not finish on a Mac with nothing wrong says exactly that, and names no fault",
              HomeModel.repairEnding(stepDidNotFinish: true, stillWrong: false, reason: "nothing")
                  == "repair: ENDED WITHOUT PUTTING IT RIGHT; a step did not finish, "
                      + "but the check afterwards found nothing wrong"
                  && !HomeModel.repairEnding(stepDidNotFinish: true, stillWrong: false, reason: "nothing")
                      .contains("still wrong"))

        // --- the wiki's history, brought back from the copy outside it (0.18.3) ---
        // The app does not judge a lost history itself: it asks the pack's
        // history-copy.py --health and reads its one line, so the card and the
        // restore share one definition. Only a wiki whose folder and wiki/ are
        // there, with some copy kept on this Mac, is worth asking about: a
        // wiki on a disk that is not plugged in has not lost its history.
        do {
            let fm = FileManager.default
            let place = home.appendingPathComponent("history-practice", isDirectory: true)
            let wiki = place.appendingPathComponent("Practice Wiki", isDirectory: true)
            try? fm.createDirectory(at: wiki.appendingPathComponent("wiki"), withIntermediateDirectories: true)
            func worth(_ v: URL) -> Bool { HomeModel.historyWorthAsking(home: home, vault: v) }
            check("no copy kept on this Mac: the script is not even asked", !worth(wiki))
            let copy = HomeModel.historyRoot(home: home).appendingPathComponent("practice-wiki-0123456789",
                                                                               isDirectory: true)
            try? fm.createDirectory(at: copy.appendingPathComponent("copy.git"), withIntermediateDirectories: true)
            try? "ref: refs/heads/main\n".write(to: copy.appendingPathComponent("copy.git/HEAD"),
                                                 atomically: true, encoding: .utf8)
            check("with a copy kept, a wiki that is there is asked about", worth(wiki))
            check("a wiki folder that is not there (a disk not plugged in) is never asked about",
                  !worth(place.appendingPathComponent("Unplugged Wiki", isDirectory: true)))
            let noWiki = place.appendingPathComponent("Folder Without Wiki", isDirectory: true)
            try? fm.createDirectory(at: noWiki, withIntermediateDirectories: true)
            check("nor is a folder with no wiki/ in it", !worth(noWiki))
            let said = "The copy is up to date.\n@@moblee-history health=missing copy=yes lost=yes\n"
            check("the script's line is read: missing, with a copy, is lost",
                  HomeModel.historyLost(said: said)
                      && HomeModel.historyReading(said: said)?.health == "missing")
            check("a detached history that reads properly is not lost, whatever its branches",
                  !HomeModel.historyLost(said: "@@moblee-history health=healthy copy=yes lost=no"))
            check("git not running is not lost: no card, the check-up says how to mend git",
                  !HomeModel.historyLost(said: "@@moblee-history health=unknown copy=no lost=no why=tools"))
            check("a wiki folder not there is not lost",
                  !HomeModel.historyLost(said: "@@moblee-history health=absent copy=no lost=no"))
            check("nothing printed, or anything else printed, is not lost",
                  !HomeModel.historyLost(said: "") && !HomeModel.historyLost(said: "Traceback (most recent call last)"))
            let other = HomeModel()
            other.historyLost = true
            check("a wiki whose history is lost is offered Put back for that first, in the card's words",
                  HomeScreen.repairSentence(other, repairing: false) == HomeScreen.historySentence
                      && HomeScreen.historySentence == "Your wiki's earlier versions cannot be read. Moblee kept a copy. Press Put back."
                      && other.repairReason.hasPrefix("the wiki's history is missing"))
            check("and the diary's reason names no wiki and no path",
                  !other.repairReason.contains("/") && !other.repairReason.contains("Practice"))
            other.repairFailed = true
            check("a Put back for it that did not work gives a way forward",
                  HomeScreen.repairSentence(other, repairing: false).hasSuffix("to look at it."))
            other.historySetAside = true
            check("and Not now puts the card away", !other.historyCard
                      && HomeScreen.repairSentence(other, repairing: false) != HomeScreen.historySentence)
        }

        // --- dropping something on Moblee (v0.9.5) ---
        //
        // The whole of it, without a window: what lands in the wiki's inbox,
        // what is refused and in what words, and — the one that matters most —
        // that the thing the owner dropped is still exactly where it was, byte
        // for byte, after every one of those.
        let yard = home.appendingPathComponent("logic-check/drops", isDirectory: true)
        let theirs = yard.appendingPathComponent("what the owner has", isDirectory: true)
        let notAWiki = yard.appendingPathComponent("not a wiki", isDirectory: true)
        let fm2 = FileManager.default
        try? fm2.createDirectory(at: theirs, withIntermediateDirectories: true)
        try? fm2.createDirectory(at: notAWiki, withIntermediateDirectories: true)
        let pointer = home.appendingPathComponent(".config/moblee/vault-path")
        let pointedAtBefore = (try? String(contentsOf: pointer, encoding: .utf8)) ?? ""
        func pointAtTheWiki(_ url: URL) {
            try? fm2.createDirectory(at: pointer.deletingLastPathComponent(), withIntermediateDirectories: true)
            try? (url.path + "\n").write(to: pointer, atomically: true, encoding: .utf8)
        }
        /// A wiki as `HomeModel.existingVault` knows one, with its inbox. A new
        /// one each time, rather than an old one emptied, so that nothing
        /// anywhere in this check ever deletes anything — which is the promise
        /// the checks below are about.
        var madeWiki = yard.appendingPathComponent("wiki 0", isDirectory: true)
        var raw = Inbox.rawFolder(in: madeWiki)
        var wikisMade = 0
        func freshWiki() {
            wikisMade += 1
            madeWiki = yard.appendingPathComponent("wiki \(wikisMade)", isDirectory: true)
            raw = Inbox.rawFolder(in: madeWiki)
            try? fm2.createDirectory(at: raw, withIntermediateDirectories: true)
            try? fm2.createDirectory(at: madeWiki.appendingPathComponent("wiki"), withIntermediateDirectories: true)
            try? "# rules\n".write(to: madeWiki.appendingPathComponent("CLAUDE.md"), atomically: true, encoding: .utf8)
            pointAtTheWiki(madeWiki)
        }
        func theirFile(_ name: String, _ words: String) -> URL {
            let url = theirs.appendingPathComponent(name)
            try? words.write(to: url, atomically: true, encoding: .utf8)
            return url
        }
        /// Everything about a file that must not change when it is dropped.
        struct AsItWas: Equatable {
            let there: Bool, bytes: Data?, size: Int, changed: Date?
            init(_ url: URL) {
                let fm = FileManager.default
                there = fm.fileExists(atPath: url.path)
                bytes = try? Data(contentsOf: url)
                let about = try? fm.attributesOfItem(atPath: url.path)
                size = (about?[.size] as? Int) ?? -1
                changed = about?[.modificationDate] as? Date
            }
        }
        func inTheirFolder() -> [String] {
            ((try? fm2.contentsOfDirectory(atPath: theirs.path)) ?? []).sorted()
        }
        /// One drop, through the very door both routes come through, waited for.
        func drop(files: [URL] = [], text: String? = nil,
                  pictures: [Inbox.Picture] = [], now: Date = Date()) -> Inbox.Landing {
            var landed: Inbox.Landing?
            Dropped.shared.arrived(files: files, text: text, pictures: pictures, now: now) { landed = $0 }
            let by = Date().addingTimeInterval(30)
            while landed == nil && Date() < by { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
            Dropped.shared.showing = nil        // the receipt is read in the walk, not here
            return landed ?? Inbox.Landing()
        }
        func inTheInbox() -> [String] {
            ((try? fm2.contentsOfDirectory(atPath: raw.path)) ?? []).sorted()
        }

        // one file
        freshWiki()
        let one = theirFile("Gym plan.md", "sets and reps\n")
        let oneAsItWas = AsItWas(one)
        let theirFolderBefore = inTheirFolder()
        var landing = drop(files: [one])
        check("a file dropped on Moblee lands in the wiki's inbox under its own name",
              landing.landed == ["Gym plan.md"] && landing.turnedAway.isEmpty
                  && inTheInbox() == ["Gym plan.md"])
        check("and what landed is the same bytes as what was dropped",
              (try? Data(contentsOf: raw.appendingPathComponent("Gym plan.md"))) == oneAsItWas.bytes)
        // THE PROMISE. It copies; it never moves and never deletes.
        check("the file the owner dropped is still exactly where it was, byte for byte, with its size and its date",
              AsItWas(one) == oneAsItWas && inTheirFolder() == theirFolderBefore)
        check("nothing of Moblee's own half-made copies is left behind in the inbox",
              !inTheInbox().contains { $0.hasPrefix(Inbox.incomingPrefix) })

        // several at once, one receipt saying how many
        freshWiki()
        let several = [theirFile("Scan 1.pdf", "one\n"), theirFile("Scan 2.pdf", "two\n"),
                       theirFile("Notes.txt", "three\n")]
        let severalAsTheyWere = several.map(AsItWas.init)
        landing = drop(files: several)
        check("several files dropped at once all land, in the order they were dropped",
              landing.landed == ["Scan 1.pdf", "Scan 2.pdf", "Notes.txt"])
        check("and there is one receipt, which says how many",
              Inbox.sentence(for: landing, talksTo: "Claude")
                  == "3 things are in your wiki's inbox. Tell Claude: “Process the new files in raw/.”")
        // (stage 4c, cold review N3) The words to say are the pack's own,
        // exactly as the wiki's HOW-TO tells its assistant to listen for them.
        let howTo = (try? String(contentsOf: (flow.bundledPack ?? home)
            .appendingPathComponent("vault-template/raw/HOW-TO-ADD-CONTENT.md"), encoding: .utf8)) ?? ""
        check("stage 4c: and the words it gives are the HOW-TO's own, exactly",
              howTo.contains("- \"\(Inbox.nextStep)\"") && Inbox.nextStep == "Process the new files in raw/.")
        check("and every one of the originals is untouched",
              several.map(AsItWas.init) == severalAsTheyWere)

        // TWO DROPS AT ONCE, REALLY AT ONCE. Not an argument about a gap
        // between two lines: two threads let go at the same moment, both
        // carrying a file of the same name, over and over.
        //
        // This is the check the old code could not have passed. It asked
        // whether a name was free and then called `moveItem`, which asks again
        // and then calls `rename(2)`, which replaces without a word; two
        // threads both passed both guards and one file was destroyed while
        // both were told it had landed. Six times out of six against a driver.
        // The whole promise of this feature rests on it, and the thing writing
        // into `raw/` in that moment need not even be Moblee: an iCloud or
        // Dropbox sync of the wiki folder, or the assistant part-way through
        // reading the inbox, would do.
        freshWiki()
        let raceRounds = 24
        let racerA = yard.appendingPathComponent("racer A", isDirectory: true)
        let racerB = yard.appendingPathComponent("racer B", isDirectory: true)
        try? fm2.createDirectory(at: racerA, withIntermediateDirectories: true)
        try? fm2.createDirectory(at: racerB, withIntermediateDirectories: true)
        let sameNameA = racerA.appendingPathComponent("Both at once.md")
        let sameNameB = racerB.appendingPathComponent("Both at once.md")
        try? "AAAA\n".write(to: sameNameA, atomically: true, encoding: .utf8)
        try? "BBBB\n".write(to: sameNameB, atomically: true, encoding: .utf8)
        let racedInbox = raw
        var racedLandings: [Inbox.Landing] = []
        let racedLock = NSLock()
        for _ in 0..<raceRounds {
            DispatchQueue.concurrentPerform(iterations: 2) { which in
                let landing = Inbox.take(files: [which == 0 ? sameNameA : sameNameB], into: madeWiki)
                racedLock.lock(); racedLandings.append(landing); racedLock.unlock()
            }
        }
        let racedNames = ((try? fm2.contentsOfDirectory(atPath: racedInbox.path)) ?? [])
            .filter { !$0.hasPrefix(Inbox.incomingPrefix) }
        let racedBodies = racedNames.compactMap {
            try? String(contentsOf: racedInbox.appendingPathComponent($0), encoding: .utf8)
        }
        check("two drops at the very same moment, both of a file with the same name, both land and neither is destroyed",
              racedLandings.count == raceRounds * 2
                  && racedLandings.allSatisfy { $0.landed.count == 1 && $0.turnedAway.isEmpty }
                  && racedNames.count == raceRounds * 2)
        check("and every one of the two-at-a-time files is whole, so not one of them was written over",
              racedBodies.count == raceRounds * 2
                  && racedBodies.filter { $0 == "AAAA\n" }.count == raceRounds
                  && racedBodies.filter { $0 == "BBBB\n" }.count == raceRounds)
        check("every name the two of them landed under is a name of its own",
              Set(racedLandings.flatMap(\.landed)).count == raceRounds * 2
                  && Set(racedNames).count == racedNames.count)
        check("and neither of the two files the owner raced is touched",
              (try? String(contentsOf: sameNameA, encoding: .utf8)) == "AAAA\n"
                  && (try? String(contentsOf: sameNameB, encoding: .utf8)) == "BBBB\n")
        check("nothing of Moblee's own is left in the inbox after all of that",
              !((try? fm2.contentsOfDirectory(atPath: racedInbox.path)) ?? [])
                  .contains { $0.hasPrefix(Inbox.incomingPrefix) })
        // The hidden name a half-made copy wears used to be the first eight
        // letters of a UUID, which is two chances in a hundred thousand of two
        // drops picking the same one — and the failure path then deleted what
        // was at that name, which would be the other drop's file.
        check("the hidden name Moblee gives a half-made copy is a whole one, so two drops can never pick the same",
              Set((1...2000).map { _ in Inbox.incomingName() }).count == 2000
                  && Inbox.incomingName().count == Inbox.incomingPrefix.count + 36
                  && Inbox.incomingName().hasPrefix(Inbox.incomingPrefix))

        // A DROP MUST NOT SWEEP AWAY WHAT ANOTHER DROP IS STILL WRITING.
        // Moblee's own half-made copies are hidden and are swept up by a later
        // drop, which is right for one left by a run that was cut off — and
        // was wrong for one a drop running at this moment has open. The victim
        // was then refused with "Moblee could not put that in your wiki… Tell
        // Claude" over a file that was perfectly readable.
        freshWiki()
        let beingWritten = raw.appendingPathComponent(Inbox.incomingName())
        try? "half of something\n".write(to: beingWritten, atomically: true, encoding: .utf8)
        let fromACutOffRun = raw.appendingPathComponent(Inbox.incomingName())
        try? "abandoned\n".write(to: fromACutOffRun, atomically: true, encoding: .utf8)
        try? fm2.setAttributes([.modificationDate: Date().addingTimeInterval(-Inbox.leftoverAge - 60)],
                               ofItemAtPath: fromACutOffRun.path)
        _ = drop(files: [theirFile("While that was going on.md", "mine\n")])
        check("a drop leaves alone the half-made copy another drop is writing this moment",
              fm2.fileExists(atPath: beingWritten.path))
        check("but does sweep up one left behind by a run that was cut off",
              !fm2.fileExists(atPath: fromACutOffRun.path))
        check("and its own file lands all the same",
              inTheInbox().contains("While that was going on.md"))

        // words rather than a file
        freshWiki()
        let when = DateComponents(calendar: Calendar(identifier: .gregorian), timeZone: TimeZone.current,
                                  year: 2026, month: 9, day: 26, hour: 14, minute: 22).date ?? Date()
        landing = drop(text: "  Remember to ask about the roof.  ", now: when)
        let noteName = "Dropped note 2026-09-26.md"
        let note = (try? String(contentsOf: raw.appendingPathComponent(noteName), encoding: .utf8)) ?? ""
        check("words dropped become one plain markdown file with a dated name",
              landing.landed == [noteName] && inTheInbox() == [noteName])
        check("the file says the words were dropped on the app rather than written into the wiki",
              note.contains("dropped on the Moblee app on 2026-09-26 14:22")
                  && note.contains("nobody wrote them into the wiki"))
        check("and the owner's words are in it, exactly as they typed them, with nothing round them lost",
              note.contains("Remember to ask about the roof."))
        check("words with nothing in them are refused rather than made into an empty file",
              drop(text: "   \n  ").wholeDrop == .nothingToTake && inTheInbox() == [noteName])

        // a name already taken: the one already there is not touched
        let sameAgain = theirFile("Gym plan.md", "sets and reps\n")
        freshWiki()
        _ = drop(files: [sameAgain])
        let alreadyThere = raw.appendingPathComponent("Gym plan.md")
        try? "the first one, not to be replaced\n".write(to: alreadyThere, atomically: true, encoding: .utf8)
        let firstAsItWas = AsItWas(alreadyThere)
        landing = drop(files: [sameAgain])
        check("a name already taken in the inbox gets a number, the way a wiki folder's name does",
              landing.landed == ["Gym plan 2.md"] && inTheInbox() == ["Gym plan 2.md", "Gym plan.md"])
        check("and the file already there is left exactly as it was",
              AsItWas(alreadyThere) == firstAsItWas)
        _ = drop(files: [sameAgain])
        check("and a third of the same name goes on counting up",
              inTheInbox() == ["Gym plan 2.md", "Gym plan 3.md", "Gym plan.md"])
        check("the numbering keeps the ending, which is what says what kind of file it is",
              Inbox.freeName("Holiday.jpeg", in: raw).lastPathComponent == "Holiday.jpeg"
                  && Inbox.freeName("Gym plan.md", in: raw).lastPathComponent == "Gym plan 4.md")

        // a folder: refused, and left exactly as it is
        freshWiki()
        let theirFolder = theirs.appendingPathComponent("Holiday photos", isDirectory: true)
        try? fm2.createDirectory(at: theirFolder, withIntermediateDirectories: true)
        try? "a photo\n".write(to: theirFolder.appendingPathComponent("one.txt"), atomically: true, encoding: .utf8)
        landing = drop(files: [theirFolder])
        check("a folder is refused, and nothing of it is copied in",
              landing.landed.isEmpty && landing.turnedAway.map(\.why) == [.isAFolder] && inTheInbox().isEmpty)
        check("and the folder itself is still there, with what was in it",
              fm2.fileExists(atPath: theirFolder.appendingPathComponent("one.txt").path))
        check("the words say what to do instead, and say nothing technical",
              Inbox.sentence(for: landing, talksTo: "Claude")
                  == "Moblee takes files, not folders. Open the folder and drop the files inside it.")

        // something enormous, and something that cannot be read
        freshWiki()
        let huge = theirs.appendingPathComponent("Holiday film.mov")
        fm2.createFile(atPath: huge.path, contents: nil)
        if let handle = try? FileHandle(forWritingTo: huge) {
            try? handle.truncate(atOffset: UInt64(Inbox.biggestBytes + 1))
            try? handle.close()
        }
        let hugeAsItWas = AsItWas(huge)
        landing = drop(files: [huge])
        check("something bigger than Moblee takes is refused, and the refusal says the size in the megabytes Finder shows",
              landing.turnedAway.map(\.why) == [.tooBig] && inTheInbox().isEmpty
                  && Inbox.sentence(for: landing, talksTo: "Claude")
                      == "That is too big for your wiki. Moblee takes files up to 100 MB.")
        check("and the enormous file is still exactly where it was",
              AsItWas(huge) == hugeAsItWas)
        let unreadable = theirFile("Locked.txt", "shut\n")
        let unreadableAsItWas = AsItWas(unreadable)
        try? fm2.setAttributes([.posixPermissions: 0o000], ofItemAtPath: unreadable.path)
        landing = drop(files: [unreadable])
        check("a file Moblee cannot read is refused out loud, and never half-copied",
              landing.turnedAway.map(\.why) == [.cannotRead] && inTheInbox().isEmpty)
        try? fm2.setAttributes([.posixPermissions: 0o644], ofItemAtPath: unreadable.path)
        check("and that file is untouched too", AsItWas(unreadable) == unreadableAsItWas)
        check("a file that is not there at all is refused rather than passed over in silence",
              drop(files: [theirs.appendingPathComponent("never existed.txt")]).turnedAway.map(\.why) == [.cannotRead])

        // some land and some do not: one receipt, which says both
        freshWiki()
        landing = drop(files: [theirFile("Recipe.md", "flour\n"), theirFolder, huge])
        check("a drop where some land and some do not gives one receipt that says both",
              landing.landed == ["Recipe.md"] && landing.turnedAway.count == 2
                  && Inbox.sentence(for: landing, talksTo: "Claude")
                      == "“Recipe.md” is in your wiki's inbox. 2 did not go. "
                          + "Tell Claude: “Process the new files in raw/.”")

        // no wiki yet: never silence
        let beforeAWiki = theirFile("Before the wiki.md", "nothing must happen to this\n")
        let beforeAsItWas = AsItWas(beforeAWiki)
        try? "\(notAWiki.path)\n".write(to: pointer, atomically: true, encoding: .utf8)
        landing = drop(files: [beforeAWiki])
        check("a drop on a Mac with no wiki yet says plainly that the wiki has to be made first",
              landing.wholeDrop == .noWikiYet
                  && Inbox.sentence(for: landing, talksTo: "Claude")
                      == "Moblee has no wiki yet. Make your wiki first, then drop this on Moblee again.")
        check("and it does nothing at all to what was dropped", AsItWas(beforeAWiki) == beforeAsItWas)

        // while a wiki is being made: the scripts are writing, so it waits
        freshWiki()
        flow.install.phase = .running
        landing = drop(files: [one])
        flow.install.phase = .idle
        check("a drop while a wiki is being made, updated or repaired is refused, and says to wait",
              landing.wholeDrop == .busy && inTheInbox().isEmpty
                  && Inbox.sentence(for: landing, talksTo: "Claude").hasPrefix("Moblee is busy making, updating or repairing a wiki."))
        AppDelegate.repairing = true
        let duringRepair = drop(files: [one])
        AppDelegate.repairing = false
        check("and a repair stops a drop for the same reason an install does",
              duringRepair.wholeDrop == .busy && inTheInbox().isEmpty)

        // the diary: how many, and not one word of what
        freshWiki()
        let diary = Diary.file(home: home)
        // Nothing is deleted here either: what the drop adds is read as the
        // part of the file that was not there a moment ago.
        let diaryBefore = (try? String(contentsOf: diary, encoding: .utf8)) ?? ""
        // The name has to be one nobody could mistake for a word the diary
        // writes of its own accord, and it has to look like a file an owner
        // would rather nobody read — which is the point being proved. It says
        // nothing about any owner: Moblee names no person and no relation
        // anywhere, in its screens or in its source.
        _ = drop(files: [theirFile("Confidential letter Zarquith.pdf", "private\n"), theirFolder])
        let whole = (try? String(contentsOf: diary, encoding: .utf8)) ?? ""
        let dropWrote = String(whole.dropFirst(diaryBefore.count))
        check("a drop writes itself into the install diary, the way a repair does",
              whole.hasPrefix(diaryBefore) && dropWrote.contains("--- Moblee drop ---")
                  && dropWrote.contains("drop: 1 thing copied into the wiki's inbox")
                  && dropWrote.contains("drop: one thing was not taken: it is a folder, and Moblee takes files"))
        check("and the diary carries no file name of what was dropped, because that is the owner's own content",
              !dropWrote.contains("Confidential") && !dropWrote.contains("Zarquith")
                  && !dropWrote.contains("Holiday photos"))
        check("nor the wiki's place, its folder name, or the home folder",
              !dropWrote.contains(madeWiki.path) && !dropWrote.contains(madeWiki.lastPathComponent)
                  && !dropWrote.contains(home.path))
        check("every line a drop can write is free of names and paths",
              [Inbox.Landing(landed: ["ZZLANDEDZZ"], turnedAway: [.init(name: "QQREFUSEDQQ", why: .tooBig)]),
               Inbox.Landing(wholeDrop: .noWikiYet), Inbox.Landing(wholeDrop: .busy),
               Inbox.Landing(wholeDrop: .nothingToTake)]
                  .flatMap { Inbox.diaryLines(for: $0) }
                  .allSatisfy { !$0.contains("ZZLANDEDZZ") && !$0.contains("QQREFUSEDQQ") && !$0.contains("/") })

        // names that are not names
        check("a dropped name can never reach out of the inbox, whatever it says",
              (Inbox.safeName("../../away.txt").map { !$0.contains("/") && !$0.hasPrefix(".") } ?? false)
                  && Inbox.safeName("..") == nil && Inbox.safeName("") == nil
                  && Inbox.safeName(".hidden.md") == "hidden.md")
        let longLatin = Inbox.safeName(String(repeating: "a", count: 400) + ".pdf") ?? ""
        check("and a name longer than a Mac takes is cut short with its ending kept",
              longLatin.utf8.count <= Inbox.longestBytes && longLatin.hasSuffix(".pdf"))
        // The length a filesystem stops at is counted in BYTES, and one letter
        // can be four of them. 180 emoji were 180 letters and 708 bytes: they
        // passed a count of letters and then failed inside `copyItem`, and the
        // owner was told "Moblee could not put that in your wiki… Tell Claude"
        // over a file that was perfectly readable. Rare, safe, and the wrong
        // thing to say. Proved here by really copying one in.
        freshWiki()
        let manyLetters = String(repeating: "🙂", count: 180)
        let emojiName = Inbox.safeName(manyLetters) ?? ""
        check("a name is cut to the bytes a filesystem takes and not to a count of letters",
              manyLetters.count == 180 && manyLetters.utf8.count > 255
                  && emojiName.utf8.count <= Inbox.longestBytes && !emojiName.isEmpty)
        check("and a name cut short is never cut through the middle of a letter",
              emojiName.allSatisfy { $0 == "🙂" })
        // And really copied in, not merely cut on paper. A name of sixty-two
        // emoji is 248 bytes, which a Mac's own disk takes, so this is a file
        // that can exist — and it is longer than the inbox allows, so it has to
        // be cut before it is copied. The old rule counted letters, called
        // sixty-two short enough, and handed `copyItem` a name the filesystem
        // refused; the owner was then shown "Moblee could not put that in your
        // wiki… Tell Claude" over a file that was perfectly readable. (The same
        // fault at its worst needs a disk that counts a name differently from
        // the one the wiki is on — an older Mac disk, or a shared folder over
        // the network — which nothing here can make.)
        let longButReal = String(repeating: "🙂", count: 62)
        let longFile = theirFile(longButReal, "mine\n")
        landing = drop(files: [longFile])
        check("a long name really lands, rather than being refused with a sentence about telling an assistant",
              fm2.fileExists(atPath: longFile.path)
                  && landing.landed.count == 1 && landing.turnedAway.isEmpty
                  && inTheInbox() == landing.landed)
        check("and what landed wears a name cut to fit, with nothing else lost",
              (landing.landed.first ?? "").utf8.count <= Inbox.longestBytes
                  && (landing.landed.first ?? "").allSatisfy { $0 == "🙂" }
                  && (try? Data(contentsOf: raw.appendingPathComponent(landing.landed.first ?? "")))
                      == "mine\n".data(using: .utf8))
        // A name that is only full stops or only spaces is not a name, and
        // nothing failed. It used to be told as `couldNotCopy`, which sends an
        // owner to bother their assistant about a copy never attempted.
        check("a name that cannot be a file name says so, and does not send the owner to their assistant",
              Inbox.safeName("...") == nil && Inbox.safeName("   ") == nil
                  && Inbox.safeName(". . .") == nil
                  && !Inbox.refusalSentence(.nameUnusable, talksTo: "Claude").contains("Claude")
                  && Inbox.refusalSentence(.nameUnusable, talksTo: "Claude")
                      == "That name cannot be a file name. Nothing of yours was changed. Give it a name, then drop it again.")
        freshWiki()
        // A real file, perfectly readable, whose whole name is full stops.
        // Nothing about it fails; only the name cannot be used.
        let onlyDots = theirFile("...", "mine\n")
        let onlyDotsAsItWas = AsItWas(onlyDots)
        landing = drop(files: [onlyDots])
        check("and a real file whose whole name is full stops is refused for that reason and no other",
              landing.turnedAway.map(\.why) == [.nameUnusable] && inTheInbox().isEmpty
                  && Inbox.sentence(for: landing, talksTo: "ChatGPT")
                      == Inbox.refusalSentence(.nameUnusable, talksTo: "ChatGPT"))
        check("and that file is left exactly as it was", AsItWas(onlyDots) == onlyDotsAsItWas)

        // what a drop carries, read from what macOS really hands over
        func readDrop(_ providers: [NSItemProvider]) -> ([URL], String?, [Inbox.Picture]) {
            var got: ([URL], String?, [Inbox.Picture])?
            Inbox.read(providers) { f, t, p in got = (f, t, p) }
            let by = Date().addingTimeInterval(20)
            while got == nil && Date() < by { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
            return got ?? ([], nil, [])
        }
        let asAFile = NSItemProvider(item: one.dataRepresentation as NSData,
                                     typeIdentifier: UTType.fileURL.identifier)
        let asWords = NSItemProvider(item: "some words" as NSString,
                                     typeIdentifier: UTType.plainText.identifier)
        let readFile = readDrop([asAFile])
        let readWords = readDrop([asWords])
        check("a dropped file is read back as the file it is",
              readFile.0.map(\.path) == [one.path] && readFile.1 == nil && readFile.2.isEmpty)
        check("and dropped words are read back as words",
              readWords.0.isEmpty && readWords.1 == "some words" && readWords.2.isEmpty)

        // (v0.9.5) A PICTURE WITH NO FILE BEHIND IT. An image dragged out of a
        // web page, or out of a Preview window, puts the picture's own bytes on
        // the board and no file URL at all. Moblee asked macOS for files and
        // words only, so SwiftUI never offered it the drag: it bounced back and
        // nothing was said — while `README.md`, `CHANGELOG.md` and the wiki's
        // own `raw/HOW-TO-ADD-CONTENT.md` all told the owner they could "drag a
        // file, a photo or a piece of text". The provider here is the shape
        // macOS really sends: raw bytes under a picture's own type.
        let pngBytes = Self.smallestPNG
        let asAPicture = NSItemProvider(item: pngBytes as NSData,
                                        typeIdentifier: UTType.png.identifier)
        let readPicture = readDrop([asAPicture])
        check("a picture dragged with no file behind it is read back as a picture",
              readPicture.0.isEmpty && readPicture.1 == nil
                  && readPicture.2.map(\.ending) == ["png"]
                  && readPicture.2.first?.bytes == pngBytes)
        // A web page hands over the picture AND the page's address as words.
        // The picture is what the owner dragged; the address would land as a
        // note saying nothing.
        let fromAWebPage = NSItemProvider()
        fromAWebPage.registerDataRepresentation(forTypeIdentifier: UTType.png.identifier,
                                                visibility: .all) { done in
            done(pngBytes, nil); return nil
        }
        fromAWebPage.registerDataRepresentation(forTypeIdentifier: UTType.plainText.identifier,
                                                visibility: .all) { done in
            done("https://example.invalid/a-page".data(using: .utf8), nil); return nil
        }
        let readWebPicture = readDrop([fromAWebPage])
        check("a picture dragged out of a web page is taken as the picture, not as the page's address",
              readWebPicture.2.count == 1 && readWebPicture.1 == nil && readWebPicture.0.isEmpty)
        freshWiki()
        landing = drop(pictures: [Inbox.Picture(bytes: pngBytes, ending: "png")], now: when)
        let pictureName = "Dropped picture 2026-09-26.png"
        check("a dropped picture becomes a dated picture file in the inbox, with the right ending",
              landing.landed == [pictureName] && inTheInbox() == [pictureName]
                  && (try? Data(contentsOf: raw.appendingPathComponent(pictureName))) == pngBytes)
        landing = drop(pictures: [Inbox.Picture(bytes: pngBytes, ending: "png")], now: when)
        check("and a second picture the same day gets a number rather than replacing the first",
              landing.landed == ["Dropped picture 2026-09-26 2.png"]
                  && (try? Data(contentsOf: raw.appendingPathComponent(pictureName))) == pngBytes)
        freshWiki()
        landing = drop(files: [one], pictures: [Inbox.Picture(bytes: pngBytes, ending: "png")], now: when)
        check("a drop carrying both a file and a picture takes both, and says so once",
              landing.landed == ["Gym plan.md", pictureName]
                  && Inbox.sentence(for: landing, talksTo: "Claude")
                      == "2 things are in your wiki's inbox. Tell Claude: “Process the new files in raw/.”")
        // The window really does ask macOS for those kinds, which is the whole
        // of why the drag is offered at all.
        check("the window asks macOS for pictures as well as files and words",
              Inbox.pictureTypes.contains(.png) && Inbox.pictureTypes.contains(.jpeg)
                  && Inbox.pictureType(of: asAPicture) == .png
                  && Inbox.pictureType(of: asWords) == nil)

        freshWiki()
        landing = drop(files: [one], text: "the name of the file, which Finder puts on the board beside it")
        check("a file dropped with its own name as words beside it is taken as the file, and the words are ignored",
              landing.landed == ["Gym plan.md"] && !inTheInbox().contains { $0.hasPrefix("Dropped note") })
        check("a drop carrying neither a file nor any words is refused rather than passed over",
              drop().wholeDrop == .nothingToTake)

        // the receipt, and where a receipt may be shown
        check("the receipt names what landed and where, and what to do next, in the pack's own words",
              Inbox.sentence(for: Inbox.Landing(landed: ["Notes.txt"]), talksTo: "ChatGPT")
                  == "“Notes.txt” is in your wiki's inbox. Tell ChatGPT: “Process the new files in raw/.”")
        // Every way a drop can end, taken from the type itself rather than
        // written out here, so that a reason added later cannot slip past this
        // by not being on somebody's list. (v0.9.5)
        let everyRefusal: [Inbox.Refusal] = [.noWikiYet, .busy, .isAFolder, .tooBig, .cannotRead,
                                             .nothingToTake, .nameUnusable, .couldNotCopy]
        check("every way a drop can be refused has its own sentence, and none of them is a technical message",
              everyRefusal.allSatisfy { why in
                  let said = Inbox.refusalSentence(why, talksTo: "Claude")
                  return said.count > 30 && said.hasSuffix(".") && !said.contains("Error")
                      && !said.contains("error") && !said.contains("/Users") && !said.contains("NS")
              })
        check("and no two of them say the same thing",
              Set(everyRefusal.map { Inbox.refusalSentence($0, talksTo: "Claude") }).count == everyRefusal.count
                  && Set(everyRefusal.map(\.diaryWord)).count == everyRefusal.count
                  && Set(everyRefusal.map { Inbox.turnedAwayWords($0, talksTo: "Claude") }).count
                      == everyRefusal.count)
        // (v0.9.5) Three of these used to say "Claude" whoever the wiki was
        // for. Unreachable from the receipt today, and a trap for whoever makes
        // one of them reachable next.
        check("and not one of them names an assistant the wiki is not for",
              everyRefusal.allSatisfy { !Inbox.turnedAwayWords($0, talksTo: "ChatGPT").contains("Claude") }
                  && everyRefusal.allSatisfy { !Inbox.refusalSentence($0, talksTo: "ChatGPT").contains("Claude") }
                  && Inbox.turnedAwayWords(.busy, talksTo: "ChatGPT")
                      == Inbox.refusalSentence(.busy, talksTo: "ChatGPT"))
        // The screen's own titles, asked of the screen and not of the value the
        // screen was handed. It used to read `landing.anythingLanded` straight
        // back out of the thing it had just put in, so the two words could have
        // been swapped over and it would have held. (v0.9.5)
        check("the receipt's button is Done when something landed and OK when nothing did (Carry on until 0.18.0)",
              DropScreen.buttonTitle(for: Inbox.Landing(landed: ["a"])) == "Done"
                  && DropScreen.buttonTitle(for: Inbox.Landing(wholeDrop: .busy)) == "OK"
                  && DropScreen.buttonTitle(for: Inbox.Landing(landed: ["a"],
                                                               turnedAway: [.init(name: "b", why: .tooBig)]))
                      == "Done")
        // (0.18.0, stage 2) The rest's screens, rebuilt: what Read to me says
        // on each, the long sentences drawn as a headline and a line under it,
        // and the rename table's words.
        let twoLanded = Inbox.Landing(landed: ["Gym plan.md", "نور.pdf"])
        let receiptRead = DropScreen.speech(for: twoLanded, talksTo: "Claude")
        check("the receipt's Read to me says the sentence, each name in a voice of its own, then the button",
              receiptRead.plain.hasPrefix(Inbox.sentence(for: twoLanded, talksTo: "Claude"))
                  && receiptRead.pieces.filter { $0.whose == .theOwners }.map(\.words) == ["Gym plan.md", "نور.pdf"]
                  && receiptRead.plain.hasSuffix("Buttons: \(HomeScreen.copyAndOpen("Claude")), Done."))
        let splitCommit = LongSentence.split(UpdateScreen.updateSentence(phase: .needsCommit, partial: false))
        check("a long sentence is drawn as its first sentence and a line under it, the words unchanged",
              splitCommit.headline == "The new files are in place, but the update was not saved into your wiki's history."
                  && splitCommit.headline + " " + (splitCommit.lead ?? "")
                      == UpdateScreen.updateSentence(phase: .needsCommit, partial: false)
                  && LongSentence.split("Your wiki is up to date.").lead == nil
                  && LongSentence.split(UpdateScreen.updateSentence(phase: .finished, partial: true)).lead
                      == "The list shows which.")
        // (0.18.1, review part 3 no. 6) Never cut inside a quoted name.
        let dotted = LongSentence.split("“Dr. Jones notes.pdf” is in your wiki’s inbox now. Claude takes it in when you ask it to.")
        let wikiDotted = LongSentence.split("Moblee now uses “St. Mary Wiki” on this Mac, and keeps the one before. Nothing was deleted.")
        let straightDotted = LongSentence.split("The file \"Dr. Who.pdf\" could not be copied into the inbox here. Try dropping it again.")
        check("a long sentence is never cut inside a quoted name with a full stop in it",
              dotted.headline == "“Dr. Jones notes.pdf” is in your wiki’s inbox now."
                  && dotted.lead == "Claude takes it in when you ask it to."
                  && wikiDotted.headline == "Moblee now uses “St. Mary Wiki” on this Mac, and keeps the one before."
                  && straightDotted.lead == "Try dropping it again.")
        // (0.18.1, review part 3 no. 5) Try again and a take-over's start wait
        // for a dropped file still being copied in.
        check("an update or take-over waits while a dropped file is still being copied in, and only then",
              UpdateScreen.mustWaitForCopy(dropsInFlight: 1) && !UpdateScreen.mustWaitForCopy(dropsInFlight: 0))
        // A finished update
        // with a job paused at home says so first and goes there; the films
        // go quiet. With nothing waiting it is as it was.
        do {
            let waitingHome = HomeModel()
            var paused = HomeModel.Tile(kind: .job, key: "tides", title: "Tide Times",
                                        why: HomeModel.jobChangedLine, detail: "", how: .silent, paid: false)
            paused.again = true; paused.fromPin = true
            waitingHome.tiles = [paused]
            let said = UpdateScreen.needsYou(waitingHome, phase: .finished, purpose: .update)
            check("a finished update with a job waiting at home says the home screen's words, and leads to it ahead of the films",
                  said == "One thing needs you." && said == HomeScreen.sentence(waitingHome)
                      && UpdateScreen.mainTitle(needsYou: said) == UpdateScreen.showMeTitle
                      && UpdateScreen.filmsPlace(phase: .finished, purpose: .update, needsYou: said) == .quiet)
            check("and says it only once the update has finished, never while it runs or on an adopt",
                  UpdateScreen.needsYou(waitingHome, phase: .running, purpose: .update) == nil
                      && UpdateScreen.needsYou(waitingHome, phase: .needsCommit, purpose: .update) == nil
                      && UpdateScreen.needsYou(waitingHome, phase: .finished, purpose: .adopt) == nil)
            let quietHome = HomeModel()
            let none = UpdateScreen.needsYou(quietHome, phase: .finished, purpose: .update)
            check("with nothing waiting, a finished update is unchanged: Done, and the films as a button",
                  none == nil && UpdateScreen.mainTitle(needsYou: none) == "Done"
                      && UpdateScreen.filmsPlace(phase: .finished, purpose: .update, needsYou: none) == .button
                      && UpdateScreen.filmsPlace(phase: .needsCommit, purpose: .update, needsYou: none) == .quiet
                      && UpdateScreen.filmsPlace(phase: .running, purpose: .update, needsYou: none) == .none
                      && UpdateScreen.filmsPlace(phase: .finished, purpose: .adopt, needsYou: none) == .none)
            var added = paused; added.state = .done
            quietHome.tiles = [added]
            check("and a card already dealt with does not count as waiting",
                  UpdateScreen.needsYou(quietHome, phase: .finished, purpose: .update) == nil)
            var cannot = paused; cannot.state = .blocked
            quietHome.tiles = [cannot]
            check("nor does one that cannot be added, which asks nothing of the owner",
                  UpdateScreen.needsYou(quietHome, phase: .finished, purpose: .update) == nil)
        }
        check("the rest's buttons say what they do, in the rename table's words",
              Clinic.reportTitle == "Show the report" && Hub.sendTitle(to: "Kim") == "Send report to Kim"
                  && AdoptWords.useIt == "Use this wiki" && AdoptWords.finishIt == "Finish setting up"
                  && AdoptWords.checkAgain == "Check again" && AdoptWords.chooseAnother == "Choose another folder"
                  && AdoptChooser.foundMany.hasSuffix("Click yours.") && !AdoptChooser.foundOne.contains("Tap")
                  && UpdateScreen.detailsTitle == "Show details"
                  && !UpdateScreen.updateSentence(phase: .finished, partial: true).contains("Show what happened")
                  && AdoptReport.notArrivedHow.hasSuffix("press \(AdoptWords.checkAgain)."))
        let lacking = Checkup()
        lacking.present = ["Apple's tools": true, "Claude": false, "Obsidian": false]
        check("on the check-up, the first thing the Mac lacks has the main button, never Obsidian, and Next only once it is ready",
              NeedTiles.mainNeed(lacking)?.kind == .claude && !lacking.readyToGoOn
                  && { lacking.present["Claude"] = true; return NeedTiles.mainNeed(lacking) == nil && lacking.readyToGoOn }()
                  && CheckupScreen.sentence(lacking) == CheckupScreen.ready)
        try? (pointedAtBefore).write(to: pointer, atomically: true, encoding: .utf8)

        // --- read it to me, everywhere (v0.9.5) ---
        //
        // There was one listen control in the whole app and it read the screen's
        // big sentence. Everything else an owner is expected to read — the words
        // on every card, the tiles and their reasons, the check-up's findings,
        // the skill they are about to add, the receipt for what they dropped, the
        // five steps in ChatGPT, the update and repair sentences, the quiet
        // words — was silent, so an owner who would rather be told than read got
        // the headline and nothing else.
        //
        // What can be checked here is everything but the sound: which words each
        // control would say, which voice each piece of words asks for, that
        // starting one stops the one before it, and that nothing starts on its
        // own. Whether a voice really comes out of the Mac is the one thing
        // nothing here can hear.

        // Which voice. The rules are asked of a made-up Mac — a list of voices
        // and a language the Mac is set to — so that every one of them can be
        // checked on a Mac that does not happen to match.
        check("Moblee's own sentences are read in a British voice where the Mac has one",
              Voices.choose("Your wiki is ready.", .mobleesOwn,
                            have: ["en-US", "en-GB", "ar-SA"], macLanguage: "en-US") == "en-GB")
        check("with no British voice on the Mac, the Mac's own English is used, and failing that any English",
              Voices.choose("Your wiki is ready.", .mobleesOwn,
                            have: ["en-AU", "en-US"], macLanguage: "en-AU") == "en-AU"
                  && Voices.choose("Your wiki is ready.", .mobleesOwn,
                                   have: ["en-US"], macLanguage: "ar-SA") == "en-US")
        check("and with no English voice at all nothing is chosen, so macOS reads it in the voice the Mac itself would use",
              Voices.choose("Your wiki is ready.", .mobleesOwn, have: ["ar-SA"], macLanguage: "ar-SA") == nil
                  && Voices.choose("Your wiki is ready.", .mobleesOwn, have: [], macLanguage: "en-GB") == nil)
        // The whole point of the change: a name written in the owner's own script
        // is never read out by an English voice.
        check("the owner's own name written in Arabic asks for an Arabic voice, not an English one",
              Voices.choose(light, .theOwners, have: ["en-GB", "ar-SA"], macLanguage: "en-GB") == "ar-SA")
        check("and a voice for that language in whatever country's form the Mac happens to have",
              Voices.choose(light, .theOwners, have: ["en-GB", "ar-001"], macLanguage: "en-GB") == "ar-001")
        check("with no Arabic voice on the Mac it falls back to Moblee's own rather than refusing to read",
              Voices.choose(light, .theOwners, have: ["en-GB"], macLanguage: "en-GB") == "en-GB")
        check("the same for Hebrew, Greek, Russian, Thai and Korean",
              Voices.language(ofScriptIn: "שלום") == "he" && Voices.language(ofScriptIn: "Ελλάδα") == "el"
                  && Voices.language(ofScriptIn: "Привет") == "ru" && Voices.language(ofScriptIn: "สวัสดี") == "th"
                  && Voices.language(ofScriptIn: "안녕") == "ko")
        // (v0.9.5) The honest answer, said here as plainly as in the code. Kana
        // say Japanese. The Han characters say nothing at all: no rule over the
        // letters can tell 日本語 from 中文, because they are written with
        // characters from one shared set. The check that stood here was called
        // "Japanese is told from Chinese by its own letters" and then asserted
        // that 日本語 is Chinese, so it did not flag that a Japanese owner whose
        // name is in kanji had it read out in Mandarin — it guarded it.
        check("kana say Japanese outright",
              Voices.language(ofScriptIn: "日本のことば") == "ja"
                  && Voices.language(ofScriptIn: "アキラ") == "ja")
        check("but the Han characters are shared, so the letters alone cannot say which language they are",
              Voices.language(ofScriptIn: "日本語") == "zh" && Voices.language(ofScriptIn: "中文") == "zh"
                  && Voices.shareTheHanCharacters.contains("ja") && Voices.shareTheHanCharacters.contains("zh"))
        // So the Mac settles it, which is the best thing anything can do: an
        // owner whose Mac is set to Japanese reads and writes Japanese.
        check("so on a Mac set to Japanese, a name in kanji is read by the Japanese voice and not by the Mandarin one",
              Voices.choose("日本語", .theOwners, have: ["ja-JP", "zh-CN", "en-GB"], macLanguage: "ja-JP") == "ja-JP")
        check("and on a Mac set to Chinese the same name is read by the Mandarin voice",
              Voices.choose("日本語", .theOwners, have: ["ja-JP", "zh-CN", "en-GB"], macLanguage: "zh-CN") == "zh-CN")
        check("on a Mac set to neither, the shared characters are read as Chinese, which is a guess and is said to be one",
              Voices.choose("日本語", .theOwners, have: ["ja-JP", "zh-CN", "en-GB"], macLanguage: "en-GB") == "zh-CN")
        check("and kana are never given to the Mandarin voice, whatever the Mac is set to",
              Voices.choose("日本のことば", .theOwners,
                            have: ["ja-JP", "zh-CN", "en-GB"], macLanguage: "zh-CN") == "ja-JP")
        check("Latin letters say nothing about the language, because dozens are written in them",
              Voices.language(ofScriptIn: "Sam") == nil && Voices.language(ofScriptIn: "Gym plan.pdf") == nil)
        check("one stray letter does not decide: the letters are counted",
              Voices.language(ofScriptIn: "Holiday film in \(light)") == "ar"
                  && Voices.language(ofScriptIn: "\(light) and a long English sentence after it") == "ar")
        // Where the letters say nothing, the Mac's own language is used for the
        // owner's words if it is written in those same letters, and never where
        // it is not: an Arabic voice spelling out "Sam" is the fault this avoids.
        check("a Latin-lettered name on a French Mac is read in the Mac's own voice",
              Voices.choose("Étienne", .theOwners, have: ["en-GB", "fr-FR"], macLanguage: "fr-FR") == "fr-FR")
        check("but Moblee's own sentence on that same Mac is still read in English",
              Voices.choose("Your wiki is ready.", .mobleesOwn,
                            have: ["en-GB", "fr-FR"], macLanguage: "fr-FR") == "en-GB")
        check("and a Latin-lettered name on an Arabic Mac is not handed to the Arabic voice",
              Voices.choose("Sam", .theOwners, have: ["en-GB", "ar-SA"], macLanguage: "ar-SA") == "en-GB"
                  && !Voices.writtenInLatin("ar-SA") && Voices.writtenInLatin("fr-FR"))

        // What each control would say. Every one of these is asked of the very
        // words the screen beside it shows, and never of a second copy of them.
        let headlineOnly = Headline.speech(sentence: TrustScreen.notRunningSentence, spoken: nil, speech: nil)
        check("with nothing else said, a screen's listen control reads that screen's own sentence",
              headlineOnly.plain == TrustScreen.notRunningSentence
                  && headlineOnly.pieces.map(\.whose) == [.mobleesOwn])
        // (v0.9.5) Asked of the branch the hand-off really takes. It used to
        // pass `speech: nil`, and `Headline.speech` gives a `speech` back
        // before it ever looks at `spoken`, so it was checking a branch no
        // screen in the app reaches any more. And `Speech.plain` used to put a
        // space in front of a full stop that followed the owner's own words,
        // so the same sentence came back as "Sam Wiki . Three" and could never
        // have matched the screen's own words in the first place.
        let handoffSaid = HandoffScreen.spoken(for: .claude, wiki: wikiName)
        let handoffHeadline = Headline.speech(
            sentence: HandoffScreen.sentence(for: .claude, opened: false),
            spoken: handoffSaid,
            speech: Speech.sentence(handoffSaid, theirs: wikiName))
        check("and where a screen says more aloud than it shows, that is what is read",
              handoffHeadline.plain == handoffSaid)
        // And the branch in between, which the promise screen and the Trust
        // steps still take: more said aloud than shown, with nothing of the
        // owner's in it, so one voice reads the lot.
        let promiseWords = PromiseScreen.words(for: .claude)
        let promiseSaid = PromiseScreen.spoken(place: "Sam Wiki", words: promiseWords)
        let promiseHeadline = Headline.speech(sentence: promiseWords.sentence,
                                              spoken: promiseSaid, speech: nil)
        check("and a screen that says more aloud than it shows, with none of the owner's own words in it, reads all of it in one voice",
              promiseHeadline.plain == promiseSaid && promiseHeadline.pieces.map(\.whose) == [.mobleesOwn])
        check("and a sentence cut at the owner's own words goes back together exactly as the screen shows it",
              Speech.sentence("Pick your wiki, called \(wikiName). Then say the words.", theirs: wikiName).plain
                  == "Pick your wiki, called \(wikiName). Then say the words."
                  && Speech.sentence(handoffSaid, theirs: wikiName).pieces.map(\.whose)
                      == [.mobleesOwn, .theOwners, .mobleesOwn])

        // A tile: its title, the reason Claude asked for it, what it costs and
        // where it has got to — the reason being the part the owner is deciding
        // on, which had no voice at all.
        let spokenTile = HomeModel.Tile(kind: .item, key: "videos", title: "Watch and summarise videos",
                                        why: "You save YouTube videos to watch later.",
                                        detail: "About 4 min · 200 MB · free", how: .terminal, paid: false)
        let tileSaid = RequestTile.speech(for: spokenTile)
        check("a tile is read with its title, the reason it was asked for, what it costs and where it has got to",
              tileSaid.plain.contains(spokenTile.title) && tileSaid.plain.contains(spokenTile.why)
                  && tileSaid.plain.contains(spokenTile.detail)
                  && tileSaid.plain.contains(RequestTile.stateWord(spokenTile)))
        var brokenTile = spokenTile
        brokenTile.state = .failed
        brokenTile.note = "The download stopped half-way."
        check("a tile that went wrong is read with what went wrong, in the engine's own words, in place of the reason",
              RequestTile.speech(for: brokenTile).plain.contains(brokenTile.note)
                  && !RequestTile.speech(for: brokenTile).plain.contains(spokenTile.why))
        // A skill wears the name the owner asked for, in their own words.
        var arabicSkill = HomeModel.Tile(kind: .skill, key: light, title: "A skill Claude wrote: \(light)",
                                         why: "You asked for it.", detail: "It does a thing.",
                                         how: .silent, paid: false)
        arabicSkill.files = ["SKILL.md"]
        let skillSaid = RequestTile.speech(for: arabicSkill)
        check("a skill Claude wrote wears a name of the owner's own, so that name is read in a voice chosen for it",
              skillSaid.pieces.contains { $0.words == light && $0.whose == .theOwners }
                  && skillSaid.pieces.contains { $0.whose == .mobleesOwn }
                  && Voices.choose(light, .theOwners, have: ["en-GB", "ar-SA"], macLanguage: "en-GB") == "ar-SA")

        // The card that sends an owner to find their wiki folder in Finder.
        let arabicFolder = light + " Wiki"
        let folderCard = HandoffScreen.cards(for: .claude, wiki: arabicFolder)[1]
        let folderSaid = HandoffCard.speech(title: folderCard.title, detail: folderCard.detail,
                                            ownWords: arabicFolder)
        check("the card that names the wiki folder reads Moblee's words in Moblee's voice and the folder's name in one chosen for it",
              folderSaid.pieces.map(\.whose) == [.mobleesOwn, .theOwners]
                  && folderSaid.pieces.last?.words == arabicFolder
                  && folderSaid.plain.hasPrefix(folderCard.title)
                  && folderSaid.plain.hasSuffix(arabicFolder))
        check("a card with nothing of the owner's in it is read in one voice, as it always was",
              HandoffCard.speech(title: HandoffScreen.cards(for: .claude, wiki: arabicFolder)[0].title,
                                 detail: HandoffScreen.cards(for: .claude, wiki: arabicFolder)[0].detail,
                                 ownWords: arabicFolder).pieces.map(\.whose) == [.mobleesOwn])
        // The marks that let a name stand on its own on the screen must never
        // reach a voice; see `OwnWords`. The greeting is where they are put on.
        let greeted = NameScreen.greetingSpeech(light)
        check("the greeting reads Moblee's word in Moblee's voice and the owner's name in one chosen for the name",
              greeted.pieces == [.init("Hi,", .mobleesOwn), .init(light, .theOwners)]
                  && NameScreen.greeting(light).contains(OwnWords.isolate))
        check("and not one of the invisible marks reaches the voice",
              greeted.pieces.allSatisfy {
                  !$0.words.contains(OwnWords.isolate) && !$0.words.contains(OwnWords.pop)
              }
                  && Speech(NameScreen.greeting(light)).pieces.allSatisfy {
                      !$0.words.contains(OwnWords.isolate) && !$0.words.contains(OwnWords.pop)
                  })
        check("an owner who has typed nothing is greeted by a control that still has something to say",
              !NameScreen.greetingSpeech("").isEmpty)

        // The drop receipt: every name it shows, each in a voice for that name.
        let receipt = Inbox.Landing(landed: ["Gym plan.pdf", light + ".pdf"],
                                    turnedAway: [.init(name: "Holiday film.mov", why: .tooBig)])
        let receiptSaid = DropScreen.landedSpeech(for: receipt, talksTo: "Claude")
        let theirNames = receiptSaid.pieces.filter { $0.whose == .theOwners }.map(\.words)
        let arabicPdfVoice = Voices.choose(light + ".pdf", .theOwners,
                                           have: ["en-GB", "ar-SA"], macLanguage: "en-GB")
        check("the receipt reads every name it shows, each in a voice chosen for the letters the owner named it in",
              theirNames == ["Holiday film.mov", "Gym plan.pdf", light + ".pdf"]
                  && receiptSaid.plain.contains(Inbox.turnedAwayWords(.tooBig, talksTo: "Claude"))
                  && arabicPdfVoice == "ar-SA")
        check("and a receipt with more names than it shows says how many more, in the screen's own words",
              DropScreen.landedSpeech(for: Inbox.Landing(landed: (1...7).map { "Scan \($0).pdf" }),
                                      talksTo: "Claude").plain
                  .contains(DropScreen.moreLine(7 - DropScreen.namesShown)))

        // The build and update tiles, read as one list rather than one by one.
        let building = InstallRun()
        building.startUpdateItemsForTest()
        let listSaid = BuildScreen.listSpeech(building)
        check("the list of what is being made is read tile by tile, in the words on the tiles and where each has got to",
              building.items.allSatisfy { listSaid.plain.contains(BuildTile.said($0)) }
                  && listSaid.plain.hasPrefix("0 of \(building.items.count) done."))

        // The check-up's findings, and the three cards nobody could hear.
        // (0.18.0, stage 2) In the rename table's words: Optional for "Can
        // wait", Installed for "Here", and a Get button that says what it gets.
        check("a check-up card is read with what it is, whether it can wait, and where it has got to",
              NeedTile.speech(Checkup.need(.obsidian), present: nil, asked: false).plain
                  == Checkup.need(.obsidian).name + ". Optional. Not on this Mac yet. Press Get Obsidian."
                  && NeedTile.speech(Checkup.need(.claude), present: true, asked: false).plain
                      == Checkup.need(.claude).name + ". Installed.")
        check("  and each Get button says what it gets, never Get alone",
              [Need.Kind.developerTools, .claude, .chatgpt, .obsidian].allSatisfy {
                  let need = Checkup.need($0)
                  return NeedTile.getTitle(need) == "Get " + need.name && NeedTile.getTitle(need) != "Get"
              })
        check("an assistant card says its own word, and whether it is the one chosen",
              AssistantChoice.speech(.claude, chosen: false).plain == Assistant.claude.name
                  && AssistantChoice.speech(.claude, chosen: true).plain.hasPrefix(Assistant.claude.name)
                  && AssistantChoice.speech(.claude, chosen: true).plain
                      != AssistantChoice.speech(.claude, chosen: false).plain)

        // Names. Every listen control on a screen has one of its own, so the
        // keyboard ring, the walk and a screen reader can each tell them apart,
        // and none of them collides with the control it stands beside.
        //
        // (v0.9.5) The screen is asked what is on it. What used to stand here
        // was a list of sixteen strings typed out by hand, asserted to have no
        // repeats (true of any sixteen different strings) and to be no longer
        // than sixteen (true of a list that is exactly sixteen long): neither
        // could fail, whatever the real screen did. And the screen it measured
        // was not the busiest one — a tile handed over for clicks grows a Done
        // button, and three of those are three stops nobody had counted.
        let threeThatAreWaiting: [HomeModel.Tile] = ["trips", "videos", "google"].map {
            var tile = HomeModel.Tile(kind: .item, key: $0, title: "", why: "", detail: "",
                                      how: .silent, paid: false)
            tile.state = .waiting
            return tile
        }
        let onTheHomeScreen = HomeScreen.busiest()
        check("every control on the busiest screen has a name of its own, listening and doing alike",
              Set(onTheHomeScreen).count == onTheHomeScreen.count && onTheHomeScreen.count >= 6)
        check("and the busiest screen really is the one with a Done button on every tile that has one",
              onTheHomeScreen.filter { $0.hasSuffix("-done") }.count == 2
                  && HomeScreen.busiest().count > HomeScreen.stops(shown: threeThatAreWaiting).count)
        check("and a listen control is never called the same thing as the control it stands beside",
              !onTheHomeScreen.dropFirst().contains("read-aloud"))
        // (0.16.0) One read-aloud for the whole home screen, in the corner, and
        // first on the keyboard's round, beside the one menu. Every card's own
        // speaker, the quiet words' speaker and the two corner lines' speakers
        // have gone; what they read, the corner's one reads, card by card.
        // (0.18.0) The one read-aloud is the toolbar's Read to me, first in the
        // toolbar, beside the text size and More; nothing on the screen reads.
        check("the home screen has one read-aloud, Read to me, first in the toolbar, with the text size and More beside it",
              HomeScreen.toolbarItems == ["read-aloud", "text-smaller", "bigger-text", HomeMenu.buttonId]
                  && onTheHomeScreen.filter { $0.hasPrefix("listen-") || $0 == "read-aloud" }.isEmpty)
        do {
            let model = HomeModel()
            model.tiles = HomeScreen.busiestTiles().enumerated().map { i, t in
                var tile = t; tile.title = "Card \(i + 1)"; tile.why = "Reason \(i + 1)"; tile.detail = "About 1 min · free"
                return tile
            }
            let said = HomeScreen.speech(model).plain
            check("and it reads the whole screen: the sentence, every card with its reason and cost, and the two buttons",
                  said.hasPrefix(HomeScreen.sentence(model))
                      && (1...3).allSatisfy { said.contains("Card \($0). Reason \($0)") }
                      && said.contains("About 1 min · free")
                      && said.contains("Open Claude") && said.contains(AddMore.wayIn))
            // (0.18.0) Every card's words are marked as that card's, so the card
            // is outlined while Read to me reads it; the rest belongs to no card.
            let pieces = HomeScreen.speech(model).pieces
            check("and each card's words are marked as that card's, so it is outlined while it is read",
                  model.tiles.allSatisfy { t in pieces.contains { $0.part == t.id && $0.words.contains(t.title) } }
                      && pieces.first?.part == nil && pieces.last?.part == nil
                      && pieces.dropLast().last?.words == HomeScreen.buttonsSaid(model)
                      && pieces.last?.words == HomeScreen.moreSaid(model))
            // (stage 4b) What moved from More into Settings is named aloud.
            check("and it ends by naming More's lines and what Settings has: Change assistant, Test the guard, Switch wiki and Skip this version",
                  ["Change assistant", "Switch wiki", "Check my wiki"].allSatisfy {
                      HomeScreen.moreSaid(model).contains($0)
                  })
            // (stage 4c, cold review N6) Only what is there: Test the guard
            // for ChatGPT alone, Skip this version only while one is offered.
            let claudeOnly = HomeModel()
            claudeOnly.assistant = .claude
            let chatgptOne = HomeModel()
            chatgptOne.assistant = .chatgpt
            check("stage 4c: and it names no Settings line that is not there",
                  !HomeScreen.moreSaid(claudeOnly).contains("Test the guard")
                      && HomeScreen.moreSaid(chatgptOne).contains("Test the guard")
                      && !HomeScreen.moreSaid(claudeOnly).contains("Skip this version")
                      && !HomeScreen.moreSaid(claudeOnly, hasExample: false).contains(ExampleReader.wayIn)
                      && HomeScreen.moreSaid(claudeOnly, hasExample: true).contains(ExampleReader.wayIn))
        }
        check("home: the words on its buttons follow the renames (Put back, Quit Moblee, Update my wiki, I've done it, Open again, Read it first)",
              HomeScreen.repairTitle == "Put back" && HomeScreen.quitTitle == "Quit Moblee"
                  && HomeScreen.updateTitle == "Update my wiki" && RequestTile.doneWord == "I've done it"
                  && RequestTile.againWord == "Open again"
                  && RequestTile.waitingWord(HomeModel.Tile(kind: .skill, key: "s", title: "", why: "", detail: "",
                                                            how: .silent, paid: false)) == "Read it first")
        check("each card's own buttons come card by card on the round, then Add more, then Open Claude",
              onTheHomeScreen == ["tile-one", "tile-two-done", "tile-two",
                                  "tile-three-done", "tile-three", HomeScreen.addMoreId, HomeScreen.openClaudeId])
        // (0.18.0) The More menu holds actions only; what it held that was a
        // setting, a status or an offer is in Settings, each by its old name.
        let inTheMenu = HomeMenu.stops(hub: true, canChangeAssistant: true, wantsChatGPT: true,
                                       newerRelease: true, showsExample: true, hubBringIn: true)
        let inSettings = SettingsScreen.controls(wantsChatGPT: true, newerRelease: true)
        check("More holds the Hub, Check my wiki, See an example wiki and Settings, and nothing else",
              inTheMenu == ["open-hub", "hub-bring-in", "check-wiki", HomeMenu.exampleId, HomeMenu.settingsId]
                  && HomeMenu.stops(hub: false, canChangeAssistant: true, wantsChatGPT: true,
                                    newerRelease: true, showsExample: true)
                      == ["check-wiki", HomeMenu.exampleId, HomeMenu.settingsId])
        check("and everything else the corner menu held is in Settings, each by its old name, so nothing is lost",
              ["change-assistant", "prove-guard", "download-newer", "newer-not-now", HomeMenu.useOtherWikiId]
                  .allSatisfy { inSettings.contains($0) }
                  && inSettings.contains("text-size-setting") && inSettings.contains("check-for-updates")
                  && Set(inSettings).isDisjoint(with: inTheMenu)
                  && Set(inTheMenu + inSettings).isDisjoint(with: onTheHomeScreen))
        check("and the guard test and the newer Moblee's two buttons appear only when they apply",
              !SettingsScreen.controls(wantsChatGPT: false, newerRelease: false).contains("prove-guard")
                  && !SettingsScreen.controls(wantsChatGPT: false, newerRelease: false).contains("download-newer"))
        // (0.18.0) One main button on the screen: the top card's Add while
        // something waits, Open Claude when nothing can be added.
        do {
            let waitingModel = HomeModel()
            waitingModel.tiles = threeThatAreWaiting
            let main = HomeScreen.mainTile(HomeScreen.shown(from: waitingModel.tiles))
            check("while cards wait, the top suggestion's Add is the main button, and Open Claude is not",
                  main?.key == "trips" && !HomeScreen.claudeIsMain(waitingModel))
            let handedOnly = HomeModel()
            handedOnly.tiles = Array(HomeScreen.busiestTiles().dropFirst())
            let none = HomeModel()
            // (stage 4b, screens H8) With only things to finish inside Claude,
            // the screen says "press I've done it here", so that is the main
            // button and Open Claude is a plain one, on the Tab round.
            check("with only things to finish inside Claude, I've done it is the main button and Open Claude is on the Tab round",
                  !HomeScreen.claudeIsMain(handedOnly)
                      && HomeScreen.doneMainTile(HomeScreen.shown(from: handedOnly.tiles)) != nil
                      && HomeScreen.stops(shown: HomeScreen.shown(from: handedOnly.tiles)).contains(HomeScreen.openClaudeId))
            check("with nothing at all, Open Claude is the main button and is off the Tab round",
                  HomeScreen.claudeIsMain(none) && HomeScreen.stops(shown: []) == [HomeScreen.addMoreId])
            // (stage 4b, cold review H2) Return on the top card opens its
            // Before panel, whatever the item, and adds nothing.
            let small = HomeModel()
            var one = HomeModel.Tile(kind: .item, key: "trips", title: "Trip planning", why: "", detail: "",
                                     how: .silent, paid: false)
            one.state = .waiting; one.small = true
            small.tiles = [one]
            small.openBefore(one)
            check("Return on the home screen's top card opens its Before panel and adds nothing, even a small one",
                  small.explaining?.id == one.id && small.addStage == .before
                      && small.tiles.first?.state == .waiting)
            var job = HomeModel.Tile(kind: .job, key: "tides", title: "Tides", why: "", detail: "", how: .silent, paid: false)
            job.state = .waiting
            let jobs = HomeModel(); jobs.tiles = [job]
            jobs.openBefore(job)
            check("and a job is never switched on by Return: its Before panel opens",
                  jobs.explaining?.id == job.id && jobs.addStage == .before && jobs.tiles.first?.state == .waiting)
        }
        check("the cards stand three abreast at the normal size, and turn into rows at the bigger sizes in the smallest window",
              !HomeTiles.asRows(width: 720, scale: 1.0) && !HomeTiles.asRows(width: 744, scale: 1.12)
                  && HomeTiles.asRows(width: 813, scale: 1.5) && HomeTiles.asRows(width: 860, scale: 1.75))
        do {
            let f = Flow(); f.mode = .home; f.homeModel.loaded = true
            TextSize.shared.drawAt(.largest)
            let atLargest = RootContent.leastSize(flow: f, home: f.homeModel)
            TextSize.shared.drawAt(.normal)
            let atNormal = RootContent.leastSize(flow: f, home: f.homeModel)
            f.homeModel.addMoreOpen = true
            let addMore = RootContent.leastSize(flow: f, home: f.homeModel)
            TextSize.shared.drawAt(.largest)
            let addMoreLargest = RootContent.leastSize(flow: f, home: f.homeModel)
            TextSize.shared.drawAt(.normal)
            f.homeModel.explaining = HomeModel.Tile(kind: .item, key: "videos", title: "Watch and summarise videos",
                                                    why: "", detail: "", how: .terminal, paid: false)
            let underAPanel = RootContent.leastSize(flow: f, home: f.homeModel)
            f.homeModel.addMoreOpen = false
            let homeUnderAPanel = RootContent.leastSize(flow: f, home: f.homeModel)
            f.homeModel.explaining = nil
            // (stage 2 merge) Check my wiki was the screen not yet rebuilt; the
            // rest area rebuilt it, so it now asks for what the home screen does.
            f.mode = .clinic
            let clinic = RootContent.leastSize(flow: f, home: f.homeModel)
            f.mode = .home
            TextSize.shared.drawAt(wasStep)
            check("the rebuilt home screen asks for 720 by 480 at the normal size and 860 by 648 at the biggest (860 by 700 with the toolbar)",
                  atNormal == CGSize(width: 720, height: 480) && atLargest == CGSize(width: 860, height: 648))
            check("add more (stage 2) is rebuilt too, and asks for the same room as the home screen at both ends",
                  addMore == atNormal && addMoreLargest == atLargest)
            check("add panel: a panel open over Add more or the home screen is a sheet, and asks the window for nothing more",
                  underAPanel == atNormal && homeUnderAPanel == atNormal)
            check("and Check my wiki, rebuilt in stage 2, asks for the same room as the home screen",
                  clinic == atNormal)
        }
        // The keyboard has to cross the screen in a sensible number of presses.
        // v0.9.4 made every control reachable by Tab; putting a listen control
        // beside every block of words is exactly the change that could turn that
        // into twenty presses to reach the thing the owner actually wants.
        //
        // (v0.9.5) Nineteen, and said out loud rather than left at a number the
        // list happened to be. That is the real worst case and it is one press
        // more than the eighteen the old ceiling was set at, which nothing was
        // measuring. The ceiling is held here and measured on the real window
        // in the walk.
        //
        // (v0.9.6) TWENTY, and the ceiling moved with it, which is worth reading
        // before it is moved again. Two separate pieces of this version each put
        // one more control on this screen — the way into the example wiki, and
        // "Check my wiki" — and neither could see the other while it was being
        // built. The number was only found when the two were brought together,
        // which is what this check is for.
        //
        // Nothing was taken off to make room, and that is deliberate: quietly
        // removing one item's button to keep another item's number is not a call
        // to make without asking. Whether twenty stops is too many for the people
        // this product is for is a design decision and not a test's to settle.
        // The honest options if it is too many are to drop the example button
        // from the ordinary home screen (it is also on the welcome screen, where
        // a new owner meets it), or to put the bottom corner's three controls
        // behind one stop. Raising the ceiling every time it is reached is how it
        // stops meaning anything.
        // (0.16.0) The answer the paragraph above asked for: the bottom
        // corner's controls are behind one stop, the menu, and the card
        // speakers are one read-aloud. The busiest screen is eight stops.
        check("the busiest screen stays at twenty controls or fewer, listening and doing together",
              onTheHomeScreen.count <= 20 && onTheHomeScreen.count <= 8
                  && onTheHomeScreen.filter { $0.hasPrefix("listen-") }.count * 2 <= onTheHomeScreen.count)
        // (stage 2, first run) The five steps' own speakers have gone: Read to
        // me reads them one by one, numbered, in the order they are done.
        check("Read to me reads the five Trust steps one by one, numbered, after the sentence",
              Trust.steps.allSatisfy { TrustScreen.speech(.steps).plain.contains($0) }
                  && TrustScreen.speech(.steps).plain.hasPrefix(TrustScreen.reasonSentence)
                  && TrustScreen.speech(.steps).plain.contains("One: " + Trust.steps[0]))
        check("and three cards abreast have one each, named by which card it is",
              Set((1...3).map { HandoffCard.listenId(number: $0) }).count == 3)

        // One voice at a time, and nothing speaks unasked. The synthesiser is the
        // real one; what is read here is which control it says is speaking.
        let voice = Speaker.shared
        check("nothing has spoken: not one screen, not one card, not the whole of this check so far",
              voice.speakingId == nil && voice.timesAsked == 0)
        voice.toggle("listen-one", Speech("one"))
        check("pressing a listen control starts it, and that control is the one that says it is speaking",
              voice.speakingId == "listen-one")
        voice.toggle("listen-two", Speech("two"))
        check("pressing another stops the first: one voice at a time, and only the second says it is speaking",
              voice.speakingId == "listen-two")
        voice.toggle("listen-two", Speech("two"))
        check("pressing the one that is speaking stops it", voice.speakingId == nil)
        voice.toggle("listen-three", Speech("three"))
        voice.stop()
        check("and leaving a screen stops whatever was reading", voice.speakingId == nil)
        let askedSoFar = voice.timesAsked
        voice.toggle("listen-nothing", Speech(""))
        check("a control with no words to say starts nothing, and is not counted as an asking",
              voice.speakingId == nil && voice.timesAsked == askedSoFar)
        // Three readings were started above, not four: pressing the control that
        // is already speaking stops it and starts nothing, which is the whole
        // point of the second press.
        check("every one of those was the owner pressing something; the app started none of them",
              askedSoFar == 3)
        // A block read in two voices is two utterances of one press.
        voice.toggle("listen-two-voices", greeted)
        check("a block read in two voices is still one control speaking", voice.speakingId == "listen-two-voices")
        voice.stop()

        // ------------------------------------------------------------------
        // (v0.9.6) The check-up an owner runs themselves, from one press.
        //
        // The live walk cannot be relied on for this, so every decision in it is
        // read back here without a window: where the report goes, that an earlier
        // one is never overwritten, the redaction, every refusal, the time limit,
        // and what the screen says for each outcome. A real practice wiki is
        // built under the practice home and the REAL check-up is run against it
        // through the app's own code, so what is proved here is the code an owner
        // meets and not a description of it.
        // ------------------------------------------------------------------
        let clinicYard = home.appendingPathComponent("clinic-check", isDirectory: true)
        let fmc = FileManager.default

        /// A wiki of the shape Moblee makes, in a folder of this check's own. The
        /// folder is named with a word that appears nowhere else, so a report that
        /// carried the wiki's own folder name could not hide it.
        func practiceWiki(_ folder: String, owner: String?, rulesFile: String = "CLAUDE.md",
                          withIdentity: Bool = true) -> URL {
            let v = clinicYard.appendingPathComponent(folder, isDirectory: true)
            for sub in ["wiki", "raw/processed", "Clippings/processed", "outputs/lint"] {
                try? fmc.createDirectory(at: v.appendingPathComponent(sub), withIntermediateDirectories: true)
            }
            let named = owner ?? "[Your Name]"
            try? ("# rules\n\nThis is an Obsidian vault: a personal knowledge base for \(named) "
                  + "where the assistant is the maintainer.\n")
                .write(to: v.appendingPathComponent(rulesFile), atomically: true, encoding: .utf8)
            try? "0.9.6\n".write(to: v.appendingPathComponent("VERSION"), atomically: true, encoding: .utf8)
            // A wiki with one of its four always-there files never written is how
            // the check for a missing one is made, so that nothing in this check
            // has to remove a file.
            if withIdentity {
                try? "# Identity\n".write(to: v.appendingPathComponent("wiki/Identity.md"),
                                         atomically: true, encoding: .utf8)
            }
            try? "# Context\n\nLast refreshed: 2026-09-20\n"
                .write(to: v.appendingPathComponent("wiki/_context.md"), atomically: true, encoding: .utf8)
            try? "# Index\n".write(to: v.appendingPathComponent("wiki/Index.md"), atomically: true, encoding: .utf8)
            try? "# Log\n\n## [2026-09-21 09:00 +0100] ingest | one\n\n## [2026-09-22 10:00 +0100] query | two\n"
                .write(to: v.appendingPathComponent("wiki/log.md"), atomically: true, encoding: .utf8)
            return v
        }

        /// A stand-in check-up, for the ways a real one can go wrong. It is a
        /// python file in a pack's own place, so the app runs it by exactly the
        /// code path that runs the real one.
        func standInPack(_ folder: String, python: String?) -> URL {
            let p = clinicYard.appendingPathComponent(folder, isDirectory: true)
            if let python {
                try? fmc.createDirectory(at: p.appendingPathComponent("scripts"), withIntermediateDirectories: true)
                try? python.write(to: p.appendingPathComponent("scripts/moblee-doctor.py"),
                                  atomically: true, encoding: .utf8)
            } else {
                try? fmc.createDirectory(at: p, withIntermediateDirectories: true)
            }
            return p
        }

        /// Runs the check-up to its end without a window, pumping the run loop the
        /// way `--rehearse` does, and hands back the state the screen would show.
        func runClinic(vault: URL?, pack: URL?, limit: TimeInterval = Clinic.timeLimit,
                       waiting: TimeInterval = 150) -> Clinic.State {
            let clinic = Clinic()
            clinic.begin(home: home, vault: vault, pack: pack,
                         wikiVersion: "0.9.6", packVersion: "0.9.6", limit: limit)
            let deadline = Date().addingTimeInterval(waiting)
            while clinic.state == .running && Date() < deadline {
                RunLoop.main.run(until: Date().addingTimeInterval(0.05))
            }
            return clinic.state
        }

        /// Every file under a folder, by its place inside it and its bytes: the
        /// way to say that a read-only check-up really read only.
        func fingerprint(_ folder: URL) -> [String: Data] {
            var out: [String: Data] = [:]
            // The practice home is under /tmp, which on a Mac is a link to
            // /private/tmp, so the paths the walk hands back begin with the
            // resolved one while the folder's own does not. Every spelling of the
            // root is taken off, or a file's place inside the wiki comes out as
            // "/privateraw/..." and nothing matches anything (seen here today).
            let roots = [folder.path, folder.resolvingSymlinksInPath().path, "/private" + folder.path]
            guard let walk = fmc.enumerator(at: folder, includingPropertiesForKeys: nil) else { return out }
            for case let url as URL in walk {
                var isFolder: ObjCBool = false
                guard fmc.fileExists(atPath: url.path, isDirectory: &isFolder), !isFolder.boolValue else { continue }
                var key = url.path
                for root in roots where key.hasPrefix(root + "/") {
                    key = String(key.dropFirst(root.count + 1))
                    break
                }
                out[key] = (try? Data(contentsOf: url)) ?? Data()
            }
            return out
        }

        // --- who the owner is, and the name the report is filed under ---
        let rules = "a personal knowledge base for Mary Ann where the assistant is the maintainer."
        check("the owner's name is read from the wiki's rules file, the way the clinic note reads it",
              Clinic.ownerName(inRules: rules) == "Mary Ann")
        check("a rules file nobody filled in names nobody, rather than naming the placeholder",
              Clinic.ownerName(inRules: "knowledge base for [Your Name] where") == nil
                  && Clinic.ownerName(inRules: "nothing of the kind") == nil)
        check("the report's file name takes the first word only, lower case, with anything that is not a plain letter a hyphen",
              Clinic.ownerKey(from: "Mary Ann") == "mary" && Clinic.ownerKey(from: "Zoë") == "zo-"
                  && Clinic.ownerKey(from: "Ali & Noor") == "ali" && Clinic.ownerKey(from: nil) == "owner")
        check("so the report is the file the clinic note names",
              Clinic.reportName(ownerKey: "sam") == "clinic-report-sam-\(Clinic.roundStamp).md"
                  && Clinic.reportName(ownerKey: Clinic.ownerKey(from: nil))
                      == "clinic-report-owner-\(Clinic.roundStamp).md")
        check("and the date in the name is the day the check-up ran, written the same way in any language",
              Clinic.stamp(for: Date(timeIntervalSince1970: 1_790_856_000)) == "checkup-2026-10-01"
                  && Clinic.reportName(ownerKey: "sam", on: Date(timeIntervalSince1970: 1_790_856_000))
                      == "clinic-report-sam-checkup-2026-10-01.md")
        // (v0.9.6) A name with no a-to-z letter in it at all. The note's rule
        // turns every character into a hyphen, and this follows the note rather
        // than improving on it, because the maintainer's process reads reports by
        // the name the note gives and a Moblee that filed them somewhere else
        // would simply be missed. v0.9.4 taught Moblee to take a name in Arabic,
        // so this is an ordinary case and not a curiosity. Nothing breaks: the file
        // still begins `clinic-report-`, which is what the owner is told to look
        // for, and the report's own `vault_owner:` line carries their name as
        // they typed it. (Decided 27 September 2026: nothing but hyphens gave
        // every such owner the same file name, so it falls back to "owner".)
        check("a name with no plain letters in it still makes a file the owner can be told to look for",
              Clinic.ownerKey(from: "نور") == "owner" && Clinic.ownerKey(from: "Zoë") == "zo-"
                  && Clinic.reportName(ownerKey: Clinic.ownerKey(from: "نور"))
                      .hasPrefix("clinic-report-"))
        let chatgptWiki = practiceWiki("wiki-chatgpt", owner: "Noor", rulesFile: "AGENTS.md")
        check("a wiki laid down for ChatGPT alone names its owner in AGENTS.md, and is read there",
              Clinic.ownerName(inWiki: chatgptWiki) == "Noor")

        // --- where the report goes, and that an earlier one is never written over ---
        let realWiki = practiceWiki("zqxwiki-kept", owner: "Sam")
        let clinicRaw = realWiki.appendingPathComponent("raw", isDirectory: true)
        // Two files an earlier round left behind, so the loose ends have something
        // to count and a clinic note has a status to report.
        try? "waiting\n".write(to: clinicRaw.appendingPathComponent("a note.md"), atomically: true, encoding: .utf8)
        try? "---\nstatus: NOT YET CARRIED OUT (something)\n---\n"
            .write(to: clinicRaw.appendingPathComponent("clinic-checkup-2026-09-24.md"), atomically: true, encoding: .utf8)
        let beforeRun = fingerprint(realWiki)
        let firstState = runClinic(vault: realWiki, pack: flow.bundledPack)
        var firstCard: Clinic.Card?
        var firstName: String?
        if case .finished(let done) = firstState { firstCard = done.card; firstName = done.savedAs }
        check("the real check-up runs from the app's own code and comes back with a health card",
              firstCard != nil && !(firstCard?.lines.isEmpty ?? true))
        check("and the report is saved in the wiki's own raw folder, under the clinic note's name",
              firstName == "clinic-report-sam-\(Clinic.roundStamp).md"
                  && fmc.fileExists(atPath: clinicRaw.appendingPathComponent(
                        "clinic-report-sam-\(Clinic.roundStamp).md").path))
        let firstReport = (try? String(contentsOf: clinicRaw.appendingPathComponent(
            "clinic-report-sam-\(Clinic.roundStamp).md"), encoding: .utf8)) ?? ""
        let secondState = runClinic(vault: realWiki, pack: flow.bundledPack)
        var secondName: String?
        if case .finished(let done) = secondState { secondName = done.savedAs }
        let firstAfter = (try? String(contentsOf: clinicRaw.appendingPathComponent(
            "clinic-report-sam-\(Clinic.roundStamp).md"), encoding: .utf8)) ?? ""
        check("a second check-up never writes over the first report: it gets a number of its own",
              secondName == "clinic-report-sam-\(Clinic.roundStamp)-2.md"
                  && fmc.fileExists(atPath: clinicRaw.appendingPathComponent(
                        "clinic-report-sam-\(Clinic.roundStamp)-2.md").path))
        check("and the first report is left exactly as it was, word for word",
              !firstReport.isEmpty && firstAfter == firstReport)
        check("a third goes on counting up rather than replacing either",
              Clinic.freeReport(in: clinicRaw, named: "clinic-report-sam-\(Clinic.roundStamp).md").lastPathComponent
                  == "clinic-report-sam-\(Clinic.roundStamp)-3.md")
        check("and every one of them still begins clinic-report-, which is the name the owner is told to look for",
              [firstName, secondName].allSatisfy { ($0 ?? "").hasPrefix("clinic-report-") })

        // --- it reads and changes nothing else ---
        let afterRun = fingerprint(realWiki)
        let added = Set(afterRun.keys).subtracting(beforeRun.keys)
        check("the check-up wrote nothing in the wiki but its own two reports",
              added == Set(["raw/clinic-report-sam-\(Clinic.roundStamp).md",
                            "raw/clinic-report-sam-\(Clinic.roundStamp)-2.md"]))
        check("and changed not one byte of anything that was already there, wiki/ included",
              beforeRun.allSatisfy { afterRun[$0.key] == $0.value })

        // --- the redaction, which is the check-up's own and not a second one ---
        let redacted = firstReport
        check("nothing in the report says where the home folder is",
              !redacted.contains(home.path) && !redacted.contains("/Users/"))
        check("nor where the wiki is, nor what its folder is called",
              !redacted.contains(realWiki.path) && !redacted.contains("zqxwiki-kept"))
        // Every line of the card, word for word, blank ones apart (Swift finds no
        // empty string inside a string, so asking for one asks for the impossible).
        check("the card in the report is the check-up's own lines, which the check-up redacted",
              (firstCard?.lines ?? []).filter { !$0.isEmpty }.allSatisfy { redacted.contains($0) }
                  && (firstCard?.lines.count ?? 0) > 5)
        check("and the owner's name is there, which is the one name the clinic note allows",
              redacted.contains("vault_owner: Sam"))

        // --- the report follows the clinic note's Section 5 ---
        let frontmatter = ["date:", "type: Moblee clinic report", "round: \(Clinic.round)", "vault_owner:",
                           "executed_by:", "pack_version_found:", "app_version_found:",
                           "assistant_on_record:", "note_status:", "do_not_ingest: true"]
        var inOrder = true
        var at = redacted.startIndex
        for key in frontmatter {
            guard let found = redacted.range(of: key, range: at..<redacted.endIndex) else { inOrder = false; break }
            at = found.upperBound
        }
        check("the report carries the clinic note's frontmatter, every key of it, in the note's own order", inOrder)
        let headings = ["## 1. Summary", "## 2. The owner's answers", "## 3. Versions and the assistant",
                        "## 4. The check-up", "## 5. Loose ends", "## 6. Counts, and where the wiki lives",
                        "## 7. Where the note was wrong about this wiki"]
        var sectionsInOrder = true
        at = redacted.startIndex
        for head in headings {
            guard let found = redacted.range(of: head, range: at..<redacted.endIndex) else { sectionsInOrder = false; break }
            at = found.upperBound
        }
        check("and its seven sections, in the note's own order", sectionsInOrder)
        check("the marker that keeps a later ingest from swallowing the report is on it",
              redacted.contains("do_not_ingest: true"))
        // The owner's two answers are the thing the app cannot supply, and a
        // report that left the heading bare or made an answer up would be worse
        // than one that says plainly that nobody was asked.
        check("the round is PARTIAL, and says what is missing, rather than claiming to be done",
              redacted.contains("note_status: PARTIAL (") && !redacted.contains("note_status: EXECUTED"))
        check("and the owner's answers say in plain words that nobody was asked, with nothing invented in their place",
              redacted.contains("which asks nobody"))
        check("the loose ends and the counts are numbers and dates, taken from this wiki",
              redacted.contains("Waiting in `raw/`: 1") && redacted.contains("The last entry in the log is dated 2026-09-22")
                  && redacted.contains("`_context.md` was last refreshed 2026-09-20")
                  && redacted.contains("Pages in the wiki: 4"))
        check("a clinic note still waiting in raw/ is reported by Moblee's own name for it, with its status",
              redacted.contains("`clinic-checkup-2026-09-24.md`: status NOT"))
        check("and the report says where the wiki lives as a kind of place, never as a path",
              redacted.contains("The wiki lives in the home folder, outside Desktop and Documents"))

        // --- where the wiki lives, as a kind of place ---
        check("the kind of place is read from the folder as the owner's Mac names it",
              Clinic.kindOfPlace(vault: home.appendingPathComponent("Desktop/W"), home: home) == "the Desktop folder"
                  && Clinic.kindOfPlace(vault: home.appendingPathComponent("Documents/W"), home: home)
                      == "the Documents folder"
                  && Clinic.kindOfPlace(vault: URL(fileURLWithPath: "/Users/x/Library/Mobile Documents/W"),
                                        home: home) == "iCloud Drive"
                  && Clinic.kindOfPlace(vault: URL(fileURLWithPath: "/Volumes/disk/W"), home: home)
                      == "somewhere else on this Mac")

        // --- the wiki's history, and the loose ends, measured on their own ---
        // A wiki of this check's own, so that the reports the two runs above wrote
        // are not themselves among the things being counted.
        let endsWiki = practiceWiki("wiki-ends", owner: "Sam", withIdentity: false)
        try? "waiting\n".write(to: endsWiki.appendingPathComponent("raw/one.md"), atomically: true, encoding: .utf8)
        try? "waiting\n".write(to: endsWiki.appendingPathComponent("Clippings/two.md"), atomically: true, encoding: .utf8)
        try? "---\nstatus: EXECUTED 2026-09-24\n---\n"
            .write(to: endsWiki.appendingPathComponent("raw/clinic-checkup-2026-09-24.md"),
                   atomically: true, encoding: .utf8)
        let ends = Clinic.looseEnds(vault: endsWiki, home: home, toolsInstalled: false)
        check("with Apple's tools missing the wiki's history is not read at all, and the report says why rather than saying nought",
              ends.uncommitted == nil && ends.saves == nil
                  && (ends.historyWhy ?? "").contains("Apple's tools"))
        check("the other loose ends are still measured without them, as counts and dates and nothing else",
              ends.wikiPages == 3 && ends.waitingInRaw == 1 && ends.waitingInClippings == 1
                  && ends.lastLogEntry == "2026-09-22" && ends.contextRefreshed == "2026-09-20"
                  // (v0.9.6) The WHOLE status, not its first word. On a PARTIAL
                  // the reason is the only part worth reading, and taking the
                  // first word left the bare word "PARTIAL", which says nothing.
                  && ends.clinicFiles.count == 1
                  && ends.clinicFiles.first?.status == "EXECUTED 2026-09-24")
        // (v0.11.0) The refresh line as the brain skill writes it, in words. The
        // first owner's report back from a 0.10.0 wiki said a date Moblee could
        // not read, because only 2026-10-19 was read and the line said
        // "19 October 2026 20:30".
        check("a refresh date written in words is read, and one in no known form is said to be unreadable",
              Clinic.firstProseDate(in: "Last refreshed: 19 October 2026 20:30 +01 BST, for the workday") == "2026-10-19"
                  && Clinic.firstProseDate(in: "Last refreshed: 1 may 2027") == "2027-05-01"
                  && Clinic.firstProseDate(in: "Last refreshed: [Date], initial setup") == nil
                  && Clinic.firstProseDate(in: "Last refreshed: 32 October 2026") == nil)
        check("(0.18.4) and so are the month first, and a day with its ending",
              Clinic.firstProseDate(in: "Last refreshed: October 23, 2026, 20:30") == "2026-10-23"
                  && Clinic.firstProseDate(in: "Last refreshed: 23rd October 2026") == "2026-10-23"
                  && Clinic.firstProseDate(in: "Last refreshed: may 1st, 2027") == "2027-05-01"
                  && Clinic.firstProseDate(in: "(3 threads) Last refreshed: October 2nd 2026") == "2026-10-02")
        check("(0.18.4) but not a day no month has, a month with no day, or a word that only ends like one",
              Clinic.firstProseDate(in: "Last refreshed: October 32, 2026") == nil
                  && Clinic.firstProseDate(in: "Last refreshed: October 2026") == nil
                  && Clinic.firstProseDate(in: "the north October 2026") == nil)
        // (v0.9.6) A report of Moblee's own is not a clinic note and is not
        // listed as one. The companion is told never to move a report out of
        // `raw/`, so without this every round would list the rounds before it as
        // notes with no status line, and the one signal the line exists to give
        // — was the note stamped? — would be buried in Moblee's own output by
        // round four. A PARTIAL keeps its reason here too.
        try? "---\nstatus: PARTIAL (commit refused: the gate said the file is too long)\n---\n"
            .write(to: endsWiki.appendingPathComponent("raw/clinic-checkup-2026-10-01.md"),
                   atomically: true, encoding: .utf8)
        try? "---\ndate: 2026-09-24\n---\n"
            .write(to: endsWiki.appendingPathComponent("raw/clinic-report-sam-checkup-2026-09-24.md"),
                   atomically: true, encoding: .utf8)
        let endsAgain = Clinic.looseEnds(vault: endsWiki, home: home, toolsInstalled: false)
        check("a report Moblee wrote itself is never listed as a clinic note waiting to be stamped",
              endsAgain.clinicFiles.count == 2
                  && !endsAgain.clinicFiles.contains { $0.name.hasPrefix("clinic-report-") })
        check("and a PARTIAL keeps the reason it is partial, which is the only part worth reading",
              endsAgain.clinicFiles.contains {
                  $0.status == "PARTIAL (commit refused: the gate said the file is too long)"
              })
        check("and a file every Moblee wiki should have, gone missing, is named",
              ends.coreFilesMissing == ["wiki/Identity.md"])
        check("a wiki with no history at all says so, rather than reporting nought changes waiting to be saved",
              Clinic.looseEnds(vault: endsWiki, home: home,
                               toolsInstalled: Checkup.developerToolsInstalled()).uncommitted == nil)

        // --- every refusal, against a real stand-in check-up ---
        check("with no wiki on the Mac there is nothing to check, and nothing is written",
              runClinic(vault: nil, pack: flow.bundledPack) == .noWiki)
        let bareWiki = practiceWiki("wiki-no-checkup", owner: "Sam")
        let noDoctor = runClinic(vault: bareWiki, pack: standInPack("pack-empty", python: nil))
        var noDoctorSaved: String?
        if case .couldNotCheck(let why, let savedAs) = noDoctor {
            check("a Moblee with no check-up inside it says so, and gives no verdict on the wiki", why == .noCheckup)
            noDoctorSaved = savedAs
        } else {
            check("a Moblee with no check-up inside it says so", false)
        }
        // The clinic note asks for a report even then, so that whoever looks after
        // Moblee learns the check-up is broken on this Mac.
        let noDoctorReport = noDoctorSaved.flatMap {
            try? String(contentsOf: bareWiki.appendingPathComponent("raw/\($0)"), encoding: .utf8)
        } ?? ""
        check("and a report is still written, in the clinic note's own words, with no verdict in it",
              noDoctorReport.contains("health not checked: no check-up on this Mac")
                  && noDoctorReport.contains("No verdict is given"))
        let failing = runClinic(vault: practiceWiki("wiki-failing", owner: "Sam"),
                                pack: standInPack("pack-failing", python: "import sys\nsys.exit(3)\n"))
        check("a check-up that stops with an error is reported as that, and nothing else",
              failing == .couldNotCheck(.didNotFinish(code: 3),
                                        savedAs: "clinic-report-sam-\(Clinic.roundStamp).md"))
        let guarded = runClinic(
            vault: practiceWiki("wiki-guarded", owner: "Sam"),
            pack: standInPack("pack-guarded", python:
                "import sys\nsys.stderr.write('Blocked by the vault safety gate (bash-guard.py): rm\\n')\n"
                + "sys.exit(2)\n"))
        check("a check-up the delete guard refuses is REFUSED BY GUARD and is never tried another way",
              guarded == .couldNotCheck(.refusedByGuard,
                                        savedAs: "clinic-report-sam-\(Clinic.roundStamp).md"))
        let guardedReport = (try? String(contentsOf: clinicYard.appendingPathComponent(
            "wiki-guarded/raw/clinic-report-sam-\(Clinic.roundStamp).md"), encoding: .utf8)) ?? ""
        check("and the report says REFUSED BY GUARD, as the clinic note asks",
              guardedReport.contains("REFUSED BY GUARD"))
        // The time limit, against a check-up that never ends. One second here;
        // an owner always gets Clinic.timeLimit.
        let started = Date()
        let slow = runClinic(vault: practiceWiki("wiki-slow", owner: "Sam"),
                             pack: standInPack("pack-slow", python: "import time\ntime.sleep(300)\n"),
                             limit: 1, waiting: 60)
        let tookSeconds = Date().timeIntervalSince(started)
        check("a check-up that never ends is stopped at its time limit, and the owner is told",
              slow == .couldNotCheck(.tookTooLong, savedAs: "clinic-report-sam-\(Clinic.roundStamp).md")
                  && tookSeconds < 30)
        check("and the limit an owner gets is ninety seconds, about ten times the longest run seen",
              Clinic.timeLimit == 90)

        // --- what the screen says, for every way it can end ---
        let healthyCard = Clinic.Card(lines: ["Moblee health card, 26 September 2026"],
                                      state: "healthy",
                                      headline: "This wiki looks healthy. Nothing was found to be wrong.")
        var poorlyCard = healthyCard
        poorlyCard.state = "unwell"
        poorlyCard.headline = "This wiki needs attention: 3 things to look at."
        poorlyCard.wrong = [.init(code: "F13", line: "The wiki is in the Desktop folder, which iCloud copies."),
                            .init(code: "F05", line: "A scheduled job is not running."),
                            .init(code: "F18", line: "Something is still waiting in the app."),
                            .init(code: "F41", line: "A page holds something that looks like a password.")]
        poorlyCard.wrongTotal = 4
        poorlyCard.unchecked = [.init(code: "F36", line: "Whether the guard is trusted cannot be seen from here.")]
        poorlyCard.uncheckedTotal = 1
        poorlyCard.actions = ["Open the Moblee app: it offers Put back, or the update, when it can help."]
        let says: [Clinic.State] = [
            .running,
            .finished(.init(card: healthyCard, savedAs: "clinic-report-sam-checkup-2026-09-24.md")),
            .finished(.init(card: poorlyCard, savedAs: "clinic-report-sam-checkup-2026-09-24.md")),
            .finished(.init(card: healthyCard, savedAs: nil)),
            .noWiki,
            .couldNotCheck(.noCheckup, savedAs: "x.md"),
            .couldNotCheck(.didNotFinish(code: 3), savedAs: "x.md"),
            .couldNotCheck(.refusedByGuard, savedAs: "x.md"),
            .couldNotCheck(.tookTooLong, savedAs: "x.md"),
        ]
        let sentences = says.map { Clinic.sentence(for: $0) }
        check("every way the check-up can end has a sentence of its own, and no two of them say the same thing",
              Set(sentences).count == sentences.count)
        check("not one of them is a technical message",
              sentences.allSatisfy { said in
                  !["exit", "error", "python", "moblee-doctor", "JSON", "code ", "/", "--"]
                      .contains { said.lowercased().contains($0.lowercased()) }
              })
        check("a healthy wiki is told so, and told where the report is",
              Clinic.sentence(for: says[1])
                  == "Your wiki looks healthy. The report is saved in your wiki's inbox.")
        check("a wiki with things wrong is told how many, in plain words, and told where the report is",
              Clinic.sentence(for: says[2]).contains("needs attention: 4 things to look at")
                  && Clinic.sentence(for: says[2]).contains("saved in your wiki's inbox"))
        check("a check-up that could not run calls the file a report, as its button does, and says how to send it",
              says.suffix(4).allSatisfy { Clinic.sentence(for: $0).contains("A report is saved")
                  && Clinic.sentence(for: $0).hasSuffix(Clinic.sendIt) && !Clinic.sentence(for: $0).contains("note") }
                  && Clinic.sendIt.contains(Clinic.reportTitle))
        check("a report that could not be saved says so, and says to photograph the screen, which is what the card is for",
              Clinic.sentence(for: says[3]).contains("photograph this screen")
                  && Clinic.quietWords(for: says[3]) == nil)
        check("every refusal says that nothing has changed",
              says.suffix(4).allSatisfy { Clinic.sentence(for: $0).contains("Nothing has changed") })
        check("the owner cannot press on until there is something to tell them",
              !Clinic.canGoOn(.running) && !Clinic.canGoOn(.idle)
                  && says.dropFirst().allSatisfy { Clinic.canGoOn($0) })
        check("and a saved report has a way back to the file, while an unsaved one offers nothing",
              Clinic.quietWords(for: says[1]) == "Show the report"
                  && Clinic.quietWords(for: .noWiki) == nil)
        check("the health card on the screen reads out everything it shows, and says what to do with the file",
              ClinicScreen.said(poorlyCard).contains(poorlyCard.headline)
                  && ClinicScreen.said(poorlyCard).contains("F13") == false
                  && ClinicScreen.said(poorlyCard).contains(poorlyCard.wrong[0].line)
                  && ClinicScreen.said(poorlyCard).contains("and 1 more")
                  && ClinicScreen.said(poorlyCard).hasSuffix(Clinic.sendIt))
        // (0.18.1, review part 3 no. 8) A Hub owner with a keeper sees "Send
        // report to …" and no email line; Read to me says the same.
        check("for a Hub owner with a keeper, Read to me leaves out the email line the screen leaves out",
              !ClinicScreen.said(poorlyCard, keeper: true).contains(Clinic.sendIt)
                  && ClinicScreen.said(poorlyCard, keeper: true).contains(poorlyCard.headline))
        // (stage 4) The card's "Open the Moblee app" is right in Terminal and in
        // the report, and wrong on the app's own screen, where it is said for
        // the home screen instead. Any other action is shown as the card says it.
        check("stage 4: on the app's own screen the card's Open the Moblee app is said as where Put back and the update are",
              ClinicScreen.onThisScreen(poorlyCard.actions[0]) == ClinicScreen.offeredAtHome
                  && ClinicScreen.offeredAtHome.hasPrefix(HomeScreen.repairTitle + ", or the update,")
                  && ClinicScreen.said(poorlyCard).contains(ClinicScreen.offeredAtHome)
                  && !ClinicScreen.said(poorlyCard).contains("Open the Moblee app")
                  && poorlyCard.actions[0].hasPrefix(ClinicScreen.openTheAppPrefix)
                  && ClinicScreen.onThisScreen("Nothing to do. Run the check-up again next month.")
                      == "Nothing to do. Run the check-up again next month.")
        if let pack = flow.bundledPack,
           let doctor = try? String(contentsOf: pack.appendingPathComponent("scripts/moblee-doctor.py"), encoding: .utf8) {
            check("stage 4: and the check-up's card still starts that line with the words the screen looks for",
                  doctor.contains("\"" + ClinicScreen.openTheAppPrefix + ": it offers \(HomeScreen.repairTitle), or the update"))
        }
        // (v0.10.0) The one line about the wiki saving itself after every reply.
        // It comes out of the card the check-up hands over, in the check-up's
        // own words, and the app writes none of it: a card that carries no such
        // line is not given one here.
        var savingCard = healthyCard
        savingCard.saving = "The wiki saves itself after every reply."
        check("the card's line about the wiki saving itself is shown and read out, in the check-up's own words",
              ClinicScreen.said(savingCard).contains(savingCard.saving))
        check("and a card the check-up gave no such line is not given one by the app",
              healthyCard.saving.isEmpty && !ClinicScreen.said(healthyCard).contains("saves itself"))
        check("the card as a program reads it carries that line",
              Clinic.Card.read("{\"lines\": [\"one\"], \"saving\": \"The wiki saves itself after every reply.\"}")?.saving
                  == "The wiki saves itself after every reply.")
        // (v0.9.6) It used to end "all of them in the report", and the report
        // does not hold all of them: the card the check-up hands over carries
        // five findings at most. The screen must not oversell the file the owner
        // is about to send, which is the one thing this whole feature asks them
        // to do. It now points at the full check-up, as the printed card does.
        check("a card longer than the screen says how many it is not showing, rather than stopping short in silence",
              ClinicScreen.andMore(shown: 3, of: 4) == "and 1 more. The full check-up lists every one."
                  && ClinicScreen.andMore(shown: 3, of: 3) == nil)
        check("and it never promises the report holds every finding, because the card it is built from does not",
              !(ClinicScreen.andMore(shown: 3, of: 9) ?? "").contains("all of them"))
        check("and the button that starts it all is in More, on the home screen's toolbar",
              HomeMenu.stops(hub: false, canChangeAssistant: false, wantsChatGPT: false,
                             newerRelease: false, showsExample: false).contains("check-wiki")
                  && HomeScreen.toolbarItems.contains(HomeMenu.buttonId))

        // --- the button while Moblee is already busy with the wiki ---
        //
        // A check-up of a wiki that is being written to at that moment describes
        // neither the wiki before nor the wiki after, so it is refused. The point
        // of these is that the owner can SEE it is refused. A repair takes the
        // whole corner off the home screen, so that one looks after itself; a
        // drop does not, and the home screen is what the owner is looking at for
        // the whole of a big file's copy, because the receipt only arrives once
        // the copy has finished.
        let busyFlow = Flow()
        busyFlow.mode = .home
        check("with nothing going on, the check-up can be started", busyFlow.canBeginClinic)
        AppDelegate.dropsInFlight += 1
        check("while a dropped file is still being copied in, the button says it cannot be pressed",
              !busyFlow.canBeginClinic)
        busyFlow.beginClinic()
        check("and it cannot be started round the button either, by the keyboard or any other road",
              busyFlow.mode == .home)
        AppDelegate.dropsInFlight -= 1
        check("and the moment the copy has landed it can be started again", busyFlow.canBeginClinic)
        busyFlow.beginClinic()
        check("which really does open the check-up", busyFlow.mode == .clinic)
        // The count is on `Dropped.shared`, which a screen can watch. Held as a
        // plain number on the app delegate, the button would have gone on
        // looking pressable for the whole of the copy.
        check("the count of drops still copying is something a screen can watch, or the greying never happens",
              Dropped.shared.inFlight == 0 && { AppDelegate.dropsInFlight += 1
                                                let seen = Dropped.shared.inFlight == 1
                                                AppDelegate.dropsInFlight -= 1
                                                return seen }())

        // --- the card is read from the check-up and never assembled here ---
        check("the card a program is given is read as the check-up prints it",
              Clinic.Card.read("""
              {"lines": ["one", "two"], "state": "unwell", "headline": "h",
               "wrong": [{"level": "PROBLEM", "guide": "F01", "line": "l"}], "wrong_total": 2,
               "unchecked": [], "unchecked_total": 0, "actions": ["do this"]}
              """)?.wrongTotal == 2)
        check("a line of something else on the way past does not make the findings unreadable",
              Clinic.Card.read("a warning from somewhere\n{\"lines\": [\"one\"], \"state\": \"healthy\"}")?.state
                  == "healthy")
        check("and rubbish is no card at all, rather than an empty one",
              Clinic.Card.read("nothing like it") == nil && Clinic.Card.read("{\"state\": \"healthy\"}") == nil)
        // (v0.9.6) The one change to the pack's check-up that this feature would
        // like: every finding, redacted, in `--card --json`. With the pack as it
        // stands there is none, and the report says in plain words what it cannot
        // give; the moment the pack offers one, the same report carries the whole
        // of the check-up's output instead. Both halves are read back here, so
        // neither can be broken by the other being added.
        var wholeFacts = Clinic.Facts(owner: "Sam", wikiVersion: "0.9.6", packVersion: "0.9.6",
                                      appVersion: "0.9.6", assistantOnRecord: "claude",
                                      place: "the home folder, outside Desktop and Documents",
                                      ends: ends, today: Date())
        let withoutFindings = Clinic.report(card: healthyCard, trouble: nil, facts: wholeFacts)
        check("with the pack as it is, the report says plainly that the lines found to be right are not in it",
              withoutFindings.contains("The lines that were found to be right are not on the card"))
        var wholeCard = healthyCard
        wholeCard.findings = [.init(level: "OK", code: "", line: "The delete guard is installed."),
                              .init(level: "LOOK", code: "F13", line: "The wiki is in the Desktop folder.")]
        wholeFacts.owner = "Sam"
        let withFindings = Clinic.report(card: wholeCard, trouble: nil, facts: wholeFacts)
        check("and where the check-up hands over every finding, the report carries every one of them, with its field-guide code",
              withFindings.contains("- **OK** The delete guard is installed.")
                  && withFindings.contains("- **LOOK** The wiki is in the Desktop folder. (field guide F13)")
                  && !withFindings.contains("The lines that were found to be right are not on the card"))
        check("a level and a field-guide code are read off each finding the check-up hands over",
              Clinic.Card.read("""
              {"lines": ["one"], "state": "unwell",
               "findings": [{"level": "PROBLEM", "guide": "F02", "line": "l"}]}
              """)?.findings == [.init(level: "PROBLEM", code: "F02", line: "l")])

        // --- the example wiki an owner reads inside the app (v0.9.6) ----------
        //
        // A new owner is asked to build a wiki without ever having seen one.
        // Nine written pages ship inside the app and this is the whole of what
        // can be proved about reading them without a window: the markdown subset
        // against the pages it was written for, the marker and the frontmatter
        // hidden, every one of the links resolving, a link that does not, the
        // list of pages, where the way out goes, and that not a single byte of
        // the example is touched by reading the whole of it.
        //
        // Nothing here writes anything anywhere. That is the point of the last
        // check: the example lives inside the app bundle, which a signed app may
        // never write into, and it is the one place in Moblee where mistaking a
        // worked example for a starter template would really happen.
        if let pages = flow.examplePages {
            let fm = FileManager.default
            /// Every file under the example, with its size, its date and its
            /// words, so that the whole of the reading below can be shown to
            /// have changed not one of them.
            func fingerprint() -> [String: String] {
                var out: [String: String] = [:]
                guard let walk = fm.enumerator(at: pages.root,
                                               includingPropertiesForKeys: [.contentModificationDateKey],
                                               options: []) else { return out }
                for case let file as URL in walk {
                    let bytes = (try? Data(contentsOf: file))?.count ?? -1
                    let when = (try? file.resourceValues(forKeys: [.contentModificationDateKey]))?
                        .contentModificationDate?.timeIntervalSince1970 ?? -1
                    let words = (try? String(contentsOf: file, encoding: .utf8))?.hashValue ?? 0
                    out[file.path] = "\(bytes)/\(when)/\(words)"
                }
                return out
            }
            let before = fingerprint()

            check("the example wiki is inside the app, and the page it opens on is in it",
                  pages.byName[ExampleReader.firstPage] != nil && pages.byName.count >= 9)
            // The example opens on Welcome and NOT on Index, which is in the map
            // and was deliberately not chosen: a catalogue is the least useful
            // thing to hand somebody who has never seen a wiki.
            let reader = ExampleReader(pages: pages)
            check("the example opens on Welcome, not on Index, though Index is one of its pages",
                  reader.showing == .page(ExampleReader.firstPage)
                      && reader.showing != .page("Index") && pages.byName["Index"] != nil)
            check("and there is nowhere to go back to until the reader has followed something",
                  !reader.canGoBack)

            // --- the marker and the frontmatter, both hidden ---
            // Every one of the nine pages opens with an HTML comment saying the
            // example is invented and is never installed. Hiding it is
            // deliberate: an owner is meant to see the example LOOK like a wiki
            // and be told once by the frame round it, not nine times by the
            // content. The frame's own line is checked below.
            let everyBlock = pages.inOrder.flatMap { Markdown.blocks(pages.text(of: $0)) }
            check("the marker on every page is an HTML comment, and not one word of it is drawn",
                  !everyBlock.contains { $0.words.contains("MOBLEE EXAMPLE") }
                      && pages.inOrder.allSatisfy { pages.text(of: $0).contains("MOBLEE EXAMPLE") })
            // (v0.9.6) WHERE the marker is, and not only that it is somewhere.
            // `example-wiki/README.md` promises it is the first line, so that
            // anybody opening a file meets it at once; checking only that the
            // word appears would pass on a marker buried at the bottom of a
            // page, and did. Identity.md is the one exception and is named
            // rather than waved through: a real Identity.md has YAML
            // frontmatter, and frontmatter has to come first or it is not
            // frontmatter, so the marker follows it.
            check("and it is the first line of every page, or the first line after the frontmatter",
                  pages.inOrder.allSatisfy { name in
                      let text = pages.text(of: name)
                      if text.hasPrefix("<!-- MOBLEE EXAMPLE") { return true }
                      guard text.hasPrefix("---\n"),
                            let end = text.range(of: "\n---\n", range: text.index(text.startIndex,
                                                                                  offsetBy: 3)..<text.endIndex)
                      else { return false }
                      return text[end.upperBound...]
                          .drop(while: { $0 == "\n" })
                          .hasPrefix("<!-- MOBLEE EXAMPLE")
                  })
            check("and YAML frontmatter is hidden too, so the page begins at its own heading",
                  pages.text(of: "Identity").hasPrefix("---")
                      && !everyBlock.contains { $0.words.contains("excluded-from-default-skill-reads") }
                      && Markdown.blocks(pages.text(of: "Identity")).first == .heading(level: 1, spans: [Markdown.Span(words: "Identity")]))
            // Frontmatter is only frontmatter at the very top. `log.md` has a
            // horizontal rule written the same three hyphens in the middle of it,
            // and read as an opening it would have hidden the rest of the page.
            let rules = everyBlock.filter { $0 == .rule }.count
            check("three hyphens in the middle of a page is a rule and not the start of frontmatter",
                  rules == 1 && Markdown.blocks(pages.text(of: "log")).contains(.rule)
                      && Markdown.blocks(pages.text(of: "log")).contains { $0.words.contains("initialised") })
            check("every page begins with its own first-level heading, and no page uses a third level",
                  pages.inOrder.allSatisfy { name in
                      if case .heading(let level, _)? = Markdown.blocks(pages.text(of: name)).first {
                          return level == 1
                      }
                      return false
                  // (v0.9.6) EVERY page, not just the log. This half used to
                  // look at `log.md` alone, so a `###` added to any of the other
                  // eight would have passed — and `Markdown.headingParts` caps
                  // the level at two (`min(hashes, 2)`), so it would have been
                  // drawn silently as a level-two heading and nothing would ever
                  // have shown it. `ExampleWiki.swift`'s own note says "no `###`
                  // anywhere", about all nine pages; this now checks what that
                  // says.
                  } && pages.inOrder.allSatisfy { !pages.text(of: $0).contains("\n### ") })

            // --- the subset, against the pages it was written for ---
            // Every mark the example contains is consumed: what is drawn carries
            // no leftover markup at all. A code span is the one exception and is
            // shown exactly as written, which is what keeps `[[Page Name]]` in
            // the rules file a piece of words.
            let drawnWords = everyBlock.flatMap { $0.spans }.filter { !$0.code }.map(\.words)
            check("every mark the example uses is read, so not one piece of markup is left in the words an owner sees",
                  !drawnWords.contains { words in
                      ["[[", "]]", "**", "~~", "`", "<!--", "-->"].contains { words.contains($0) }
                  })
            let allSpans = everyBlock.flatMap { $0.spans }
            check("and each of the five kinds of piece really appears in the example, so none of the subset is dead and none is missing",
                  allSpans.contains { $0.bold } && allSpans.contains { $0.italic }
                      && allSpans.contains { $0.struck } && allSpans.contains { $0.code }
                      && allSpans.contains { $0.link != nil })
            // Underscore emphasis is ordinary markdown and is deliberately NOT
            // read: the example's working-state page is called `_context`.
            check("underscores are not read as emphasis, because the example has a page called _context",
                  Markdown.spans("[[_context]] and `wiki/_context.md`").allSatisfy { !$0.italic && !$0.bold }
                      && pages.resolve("_context") == "_context")

            // --- inline code is read before a wikilink ---
            // Read the other way round the example has 64 links across 7 targets
            // and one of them — a made-up page name inside an instruction about
            // how to cite pages — can never resolve.
            let tricky = "A `[[Page Name]]` in code, **bold with [[Bread]] in it**, "
                + "*italic*, ~~struck~~ and [[Reading|books]] and [[Bread#The starter]]."
            let trickySpans = Markdown.spans(tricky)
            check("inline code is read before a wikilink, so a page name inside backticks is words and never a link",
                  trickySpans.contains { $0.code && $0.words == "[[Page Name]]" && $0.link == nil })
            check("a wikilink inside bold is a link and bold at once, and a struck-through piece is struck through",
                  trickySpans.contains { $0.link == "Bread" && $0.bold }
                      && trickySpans.contains { $0.struck && $0.words == "struck" }
                      && trickySpans.contains { $0.italic && $0.words == "italic" })
            // The example's own struck-through closed item has bold AND a link
            // inside it, which is why a span carries its styles as flags rather
            // than as a tree of one style each.
            check("the example's own struck-through closed item keeps the link inside it, which one style at a time would have lost",
                  Markdown.blocks(pages.text(of: "_context")).flatMap { $0.spans }
                      .filter { $0.struck && $0.link != nil }.map { Markdown.pageName(ofLink: $0.link!) } == ["Bicycle"])

            // --- how a link is resolved ---
            check("a link with an alias goes to the page and shows the alias",
                  pages.resolve("Bread|the Saturday loaf") == "Bread"
                      && Markdown.shown(ofLink: "Bread|the Saturday loaf") == "the Saturday loaf")
            check("a link to a heading inside a page goes to the page, and shows the page's name",
                  pages.resolve("Bread#The starter") == "Bread"
                      && Markdown.shown(ofLink: "Bread#The starter") == "Bread")
            check("a page named in the wrong case is found all the same, as Obsidian finds it",
                  pages.resolve("bread") == "Bread" && pages.resolve("BREAD") == "Bread")
            check("and a link to nothing at all resolves to nothing rather than to some page or other",
                  pages.resolve("Porridge") == nil && pages.resolve("") == nil
                      && pages.resolve("#Heading") == nil)

            // --- EVERY link in the shipped example, walked ---
            // The check the example's own honesty rests on as it is edited: each
            // `[[link]]` on each page, resolved against the map the reader builds
            // when it opens, and really followed.
            let walker = ExampleReader(pages: pages)
            var everyLinkResolves = true
            var howMany = 0
            var linkedTo = Set<String>()
            for name in pages.inOrder {
                for link in Markdown.links(in: pages.text(of: name)) {
                    howMany += 1
                    guard let to = pages.resolve(link) else { everyLinkResolves = false; continue }
                    linkedTo.insert(to)
                    walker.follow(link)
                    if walker.showing != .page(to) { everyLinkResolves = false }
                }
                walker.openPages()
                walker.back()
            }
            print("logic: the example: \(pages.byName.count) pages, \(howMany) links, "
                  + "\(linkedTo.count) pages linked to, \(rules) rule(s)")
            check("every wikilink in the shipped example resolves, and following it really arrives at that page",
                  everyLinkResolves && howMany > 0)
            // The one pair of double brackets in the whole example that is not a
            // link is the one inside backticks, and it is not counted as one.
            let bracketPairs = pages.inOrder.reduce(0) {
                $0 + pages.text(of: $1).components(separatedBy: "[[").count - 1
            }
            check("exactly one pair of double brackets in the example is not a link, and it is the one inside backticks",
                  bracketPairs == howMany + 1)

            // --- a link that leads nowhere ---
            let lost = ExampleReader(pages: pages)
            lost.follow("Porridge")
            check("a link that leads nowhere leaves the reader on the page it was on, with one quiet line and nothing technical",
                  lost.showing == .page(ExampleReader.firstPage) && lost.missing == "Porridge"
                      && !lost.canGoBack
                      && ExampleReader.notInTheExample == "That page is not in the example.")
            lost.openPages()
            check("and the line goes the moment the owner does anything else",
                  lost.missing == nil && lost.showing == .pages)

            // --- back, and the list of pages ---
            let trail = ExampleReader(pages: pages)
            trail.follow("Bread")
            trail.follow("Reading")
            check("back goes back through the pages that were read, one at a time",
                  trail.showing == .page("Reading") && trail.canGoBack)
            trail.back()
            check("  to the page before", trail.showing == .page("Bread"))
            trail.back()
            check("  and back to the page the example opened on",
                  trail.showing == .page(ExampleReader.firstPage) && !trail.canGoBack)
            check("the list of pages is built from the very map the links resolve against, with the way in first",
                  pages.inOrder.first == ExampleReader.firstPage
                      && Set(pages.inOrder) == Set(pages.byName.keys)
                      && pages.inOrder.count == pages.byName.count)
            check("and a page opened from that list can be left the same way",
                  { let r = ExampleReader(pages: pages); r.openPages(); r.follow("Index")
                    let arrived = r.showing == .page("Index"); r.back()
                    return arrived && r.showing == .pages }())

            // --- the row of link buttons, which is how the keyboard follows one ---
            // An inline link inside wrapping text takes no keyboard focus on
            // macOS, so the links on a page are also drawn as buttons under it.
            // Both come from the same place, so neither can offer a link the
            // other does not.
            check("the buttons under a page are that page's own links, once each, in the order they are written",
                  reader.linksOn("Bread") == ["Reading", "_context", "Index"]
                      && reader.linksOn("Bicycle") == ["Index", "_context"])
            let onAPage = ExampleScreen.stops(linksOnThePage: reader.linksOn("Bread"),
                                              canGoBack: true, showingAPage: true, missing: true)
            // (0.18.0, stage 2) The screen's own controls only: each link, then
            // All pages. The way back, Read to me and the text size are the
            // toolbar's, and Close the example is the main button, on Return.
            // No small speaker is left on any of it.
            check("every control on a page of the example has a name of its own: each link, then All pages",
                  Set(onAPage).count == onAPage.count
                      && onAPage == reader.linksOn("Bread").map(ExampleScreen.linkId) + [ExampleScreen.allPagesId]
                      && !onAPage.contains { $0.hasPrefix("listen-") || $0 == "quiet" || $0 == "read-aloud" }
                      && ExampleScreen.toolbarItems(canGoBack: true).first == "back"
                      && ExampleScreen.toolbarItems(canGoBack: true).contains(ScreenReader.id)
                      && !ExampleScreen.toolbarItems(canGoBack: false).contains("back"))
            let onTheList = ExampleScreen.stops(linksOnThePage: [], canGoBack: true, showingAPage: false,
                                                missing: false, pagesListed: pages.inOrder)
            check("  and on the list of every page, each page by name and nothing else",
                  onTheList == pages.inOrder.map(ExampleScreen.pageId) && Set(onTheList).count == onTheList.count)
            check("  and the row of link buttons is read as a line, by Read to me with the rest of the page",
                  ExampleScreen.linksSaid(reader.linksOn("Bread"))
                      == "Pages this one links to: Reading, _context, Index."
                      && { let r = ExampleReader(pages: pages)
                           let said = ExampleScreen.speech(page: "Bread", reader: r).plain
                           return said.contains(ExampleScreen.linksSaid(r.linksOn("Bread")))
                               && said.contains(ExampleReader.chrome)
                               && said.hasSuffix("Buttons: \(ExampleReader.pagesWords), and \(ExampleReader.closeWords).") }())
            check("  and All pages is called that, in the rename table's words",
                  ExampleReader.pagesWords == "All pages")
            // (0.16.0) The home screen is far the shorter of the two now, so a
            // page of the example is held to the same twenty as every screen.
            check("and the keyboard crosses a page of the example in twenty presses or fewer",
                  onAPage.count <= 20)

            // --- the words are read aloud, like every other block of words ---
            check("a page is read aloud in its own words, with its marker and its markup gone",
                  reader.spoken(of: "Bread").hasPrefix("Bread")
                      && reader.spoken(of: "Bread").contains("cast-iron pot")
                      && !reader.spoken(of: "Bread").contains("MOBLEE EXAMPLE")
                      && !reader.spoken(of: "Bread").contains("[[")
                      && !reader.spoken(of: "Bread").contains("**")
                      && !Speech(reader.spoken(of: "Bread")).isEmpty)
            check("  and the page's own title is what the screen puts at the top of it, and Claude's own pages wear plain names",
                  reader.title(of: "Bread") == "Bread" && reader.title(of: "_context") == ExampleReader.plainNames["_context"]
                      && reader.body(of: "Bread").first != reader.blocks(of: "Bread").first)

            // --- the one line of chrome, and nothing that offers a template ---
            check("one quiet line says whose wiki this is, and says it is invented",
                  ExampleReader.chrome == "Example wiki. Sam is invented."
                      && ExampleReader.chrome.contains("invented"))
            check("and not one word anywhere on the example offers to use it, copy it, or start a wiki from it",
                  ExampleReader.everyWord.allSatisfy { words in
                      !ExampleReader.mustNeverSay.contains { words.lowercased().contains($0) }
                  } && !ExampleScreen.linksHere.lowercased().contains("copy"))
            // And the list that check rests on really catches something, rather
            // than being a list of phrases nobody would write anyway.
            check("  and that list really would catch it",
                  ExampleReader.mustNeverSay.contains { "Use this as my wiki".lowercased().contains($0) }
                      && ExampleReader.mustNeverSay.contains { "Copy it into your wiki".lowercased().contains($0) })
            // Nothing on the example may open anything outside the app: a link is
            // drawn as Moblee's own scheme and the number of the link on the page,
            // and every other address is refused here rather than handed on.
            check("a link inside the words carries Moblee's own scheme, and no other address is ever acted on",
                  ExampleScreen.url(forLinkNumber: 3)?.scheme == ExampleScreen.scheme
                      && ExampleScreen.url(forLinkNumber: 3).flatMap(ExampleScreen.linkNumber) == 3
                      && ExampleScreen.linkNumber(in: URL(string: "https://example.com/")!) == nil
                      && ExampleScreen.linkNumber(in: URL(string: "file:///etc/passwd")!) == nil)

            // --- the two ways in, and the way out of each ---
            check("the way into the example says the same four words in both places it appears",
                  ExampleReader.wayIn == "See an example wiki")
            // (0.16.0) On the home screen Add more is the quiet line under the
            // one big button, reached after the cards; the example is in the
            // corner menu, and no longer inside Add more.
            let ring = HomeScreen.busiest()
            let lastTile = ring.lastIndex { $0.hasPrefix("tile-") } ?? -1
            let addMoreAt = ring.firstIndex(of: HomeScreen.addMoreId) ?? -1
            check("on the home screen Add more is reached after the cards, and the example is in More, before Settings",
                  addMoreAt > lastTile && lastTile >= 0 && !ring.contains("second-button")
                      && HomeMenu.stops(hub: false, canChangeAssistant: false, wantsChatGPT: false,
                                        newerRelease: false, showsExample: true).suffix(2)
                          == [HomeMenu.exampleId, HomeMenu.settingsId])
            // (0.18.0) The welcome screen: one sentence for what happens, one for
            // what a wiki is, the example under the picture, and Start as the
            // one main button.
            let welcomeSaid = WelcomeScreen.speech(hasExample: true).plain
            check("welcome: Read to me reads both sentences, the picture, then the buttons by name",
                  welcomeSaid.hasPrefix(WelcomeScreen.sentence + " " + WelcomeScreen.lead)
                      && welcomeSaid.contains(WelcomeScreen.pictureSaid)
                      && welcomeSaid.hasSuffix("Buttons: See an example wiki, Use my wiki, Start."))
            check("welcome: Tab reaches the example and Use my wiki, and Return presses Start",
                  WelcomeScreen.stops(hasExample: true) == [HomeMenu.exampleId, "use-my-wiki"]
                      && WelcomeScreen.stops(hasExample: false) == ["use-my-wiki"]
                      && WelcomeScreen.haveOne == "Use my wiki" && WelcomeScreen.start == "Start")
            let fromInstall = Flow()
            fromInstall.mode = .install
            fromInstall.step = .welcome
            fromInstall.openExample()
            check("an owner with no wiki can open the example from the install",
                  fromInstall.example?.showing == .page(ExampleReader.firstPage))
            fromInstall.closeExample()
            check("and closing it puts them back at the install, on the screen they left",
                  fromInstall.example == nil && fromInstall.mode == .install && fromInstall.step == .welcome)
            let fromHome = Flow()
            fromHome.mode = .home
            fromHome.openExample()
            fromHome.closeExample()
            check("an owner who already has a wiki is put back on the home screen",
                  fromHome.example == nil && fromHome.mode == .home)

            // --- and not one byte of it was touched ---
            // Every page above was read, every link followed, the list of pages
            // opened nine times. The example lives inside the app bundle, and a
            // signed app may never write into its own bundle.
            let after = fingerprint()
            check("reading the whole example, and following every link in it, changed not one file in it",
                  !before.isEmpty && after == before)
            check("  and there is no copy of the example anywhere in the practice home",
                  !fm.fileExists(atPath: home.appendingPathComponent("example-wiki").path)
                      && !fm.fileExists(atPath: home.appendingPathComponent("Sam Wiki").path))
        } else {
            check("the example wiki is inside the app", false)
        }

        // --- (v0.13.0) the Hub: what counts as joined, who a check-up goes to, and the send ---
        do {
            let fm = FileManager.default
            let yard = home.appendingPathComponent("logic-check/hub", isDirectory: true)
            try? fm.createDirectory(at: yard, withIntermediateDirectories: true)
            func gitRun(_ args: [String]) -> Bool {
                let p = Process()
                p.executableURL = URL(fileURLWithPath: "/usr/bin/git")
                p.arguments = args
                var env = EngineTask.environment(home: home)
                env["GIT_TERMINAL_PROMPT"] = "0"
                p.environment = env
                p.standardOutput = FileHandle.nullDevice
                p.standardError = FileHandle.nullDevice
                do { try p.run() } catch { return false }
                p.waitUntilExit()
                return p.terminationStatus == 0
            }
            func put(_ text: String, _ url: URL) {
                try? fm.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
                try? text.write(to: url, atomically: true, encoding: .utf8)
            }
            let noHub = yard.appendingPathComponent("no-hub", isDirectory: true)
            try? fm.createDirectory(at: noHub, withIntermediateDirectories: true)
            check("hub: a wiki with no hub folder has no Hub", Hub.linked(vault: noHub) == nil)
            let copied = yard.appendingPathComponent("copied", isDirectory: true)
            put("{\"name\": \"Test Hub\", \"keeper\": \"keeper\"}", copied.appendingPathComponent("hub/hub.json"))
            check("hub: a hub folder copied without its history is no Hub, so nothing is offered",
                  Hub.linked(vault: copied) == nil)

            // a stand-in for GitHub: a bare repository, and the keeper's seed in it
            let seed = yard.appendingPathComponent("seed", isDirectory: true)
            put("{\"name\": \"Test Hub\", \"keeper\": \"keeper\", \"version\": \"1.1.0\"}", seed.appendingPathComponent("hub.json"))
            put("{\"id\": \"keeper\", \"name\": \"Kim\"}", seed.appendingPathComponent("members/keeper.json"))
            put("app/state/\n", seed.appendingPathComponent(".gitignore"))
            let bare = yard.appendingPathComponent("hub.git", isDirectory: true)
            let ident = ["-c", "user.name=K", "-c", "user.email=k@x.invalid"]
            let made = gitRun(["init", "-q", "-b", "main", seed.path])
                && gitRun(["-C", seed.path] + ident + ["add", "-A"])
                && gitRun(["-C", seed.path] + ident + ["commit", "-q", "-m", "seed"])
                && gitRun(["clone", "-q", "--bare", seed.path, bare.path])
            let wiki = yard.appendingPathComponent("wiki", isDirectory: true)
            let clone = wiki.appendingPathComponent("hub").path
            let cloned = made && gitRun(["clone", "-q", bare.path, clone])
                && gitRun(["-C", clone, "config", "user.name", "Sam"])
                && gitRun(["-C", clone, "config", "user.email", "sam@x.invalid"])
            check("hub: the stand-in Hub was made and cloned", cloned)
            let before = Hub.linked(vault: wiki)
            check("hub: a real clone is the Hub, with its name and keeper read from hub.json",
                  before?.name == "Test Hub" && before?.keeper == "keeper" && before?.keeperName == "Kim")
            check("hub: before joining, no check-up can be sent (no member id on this Mac)",
                  before != nil && before?.me == nil && Hub.recipient(before) == nil)
            put("{\"id\": \"sam\"}", wiki.appendingPathComponent("hub/app/state/me.json"))
            let joined = Hub.linked(vault: wiki)
            check("hub: once joined, a check-up goes to the keeper, by the name the group calls them",
                  Hub.recipient(joined)?.id == "keeper" && Hub.recipient(joined)?.name == "Kim"
                      && Hub.sendTitle(to: "Kim") == "Send report to Kim")
            if let j = joined {
                let keeperSelf = Hub.Linked(folder: j.folder, name: j.name, me: "keeper", keeper: "keeper", keeperName: "Kim")
                check("hub: the keeper's own Mac is not offered a note to itself", Hub.recipient(keeperSelf) == nil)
                let noName = Hub.Linked(folder: j.folder, name: j.name, me: "sam", keeper: "keeper", keeperName: nil)
                check("hub: a keeper with no member file is named by their id", Hub.recipient(noName)?.name == "keeper")
            }
            check("hub: an id with capitals, spaces or slashes is not an id",
                  Hub.validId("Sam") == nil && Hub.validId("a b") == nil && Hub.validId("../x") == nil
                      && Hub.validId("sam-2") == "sam-2")

            let report = "---\ntype: Moblee clinic report\n---\n\n# Moblee check-up report\n\nThe wiki looks healthy.\n"
            let when = Date(timeIntervalSince1970: 1_792_850_400)
            let note = Hub.reportNote(report: report, me: "sam", to: "keeper", on: when)
            check("hub: the note is a report from this member to the keeper, in the post office's format",
                  note.text.hasPrefix("---\ntype: Moblee hub note\n") && note.text.contains("\nkind: report\n")
                      && note.text.contains("\nfrom: sam\n") && note.text.contains("\nto: keeper\n")
                      && note.text.contains("\ndo_not_ingest: true\n") && note.id.hasSuffix("-sam-checkup"))
            check("hub: the note carries the saved report word for word", note.text.contains(report))

            if let j = joined {
                let first = Hub.send(report: report, hub: j, to: "keeper", home: home, on: when)
                let second = Hub.send(report: report, hub: j, to: "keeper", home: home, on: when)
                check("hub: the send reaches the stand-in GitHub", first == .sent && second == .sent)
                let listed = Process()
                listed.executableURL = URL(fileURLWithPath: "/usr/bin/git")
                listed.arguments = ["--git-dir", bare.path, "ls-tree", "-r", "--name-only", "main"]
                let out = Pipe()
                listed.standardOutput = out
                listed.standardError = FileHandle.nullDevice
                try? listed.run()
                listed.waitUntilExit()
                let names = String(data: out.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
                check("hub: two sends in one minute are two notes, the second never over the first",
                      names.contains("post/\(note.id).md") && names.contains("post/\(note.id)-2.md"))
                check("hub: nothing else of the Hub was sent (the Mac's own member id stays on the Mac)",
                      !names.contains("app/state"))
                // (0.17.0) fetch and ask: what the group sends is never brought in unasked
                let kc = yard.appendingPathComponent("keeper-copy", isDirectory: true).path
                let hello = j.folder.appendingPathComponent("post/hello.md").path
                let keeperCloned = gitRun(["clone", "-q", bare.path, kc])
                put("Hello.\n", URL(fileURLWithPath: kc).appendingPathComponent("post/hello.md"))
                let helloSent = keeperCloned && gitRun(["-C", kc, "add", "--", "post/hello.md"])
                    && gitRun(["-C", kc] + ident + ["commit", "-q", "-m", "hello"]) && gitRun(["-C", kc, "push", "-q"])
                let behindSend = Hub.send(report: report, hub: j, to: "keeper", home: home, on: when)
                check("hub (0.17.0): a check-up sent while the keeper has sent more goes on top of theirs, and theirs is not brought in",
                      helloSent && behindSend == .sent && !fm.fileExists(atPath: hello))
                let waitingNotes = Hub.incoming(j, home: home)
                check("hub (0.17.0): the keeper's note is seen as waiting, one save, notes only, the app's own send not counted",
                      waitingNotes?.saves == 1 && waitingNotes?.changesCode == false && waitingNotes?.who == ["K"]
                          && Hub.waitingSentence(waitingNotes!) == "Your group has sent 1 new change to the Hub, from K: notes and recipes."
                          && Hub.joinedNames(["kim", "alex", "sam"]) == "kim, alex and sam" && Hub.joinedNames(["kim", "alex"]) == "kim and alex")
                // (0.17.0) never over the owner's own unsaved change to a file the saves change
                put("Mine, not saved.\n", URL(fileURLWithPath: hello))
                let overMine = waitingNotes.map { Hub.bringIn(j, shown: $0, home: home) }
                check("hub (0.17.0): a press over an unsaved change of the owner's to a file the saves change brings nothing in and names the file",
                      overMine == .changedHere(["post/hello.md"])
                          && (try? String(contentsOfFile: hello, encoding: .utf8)) == "Mine, not saved.\n"
                          && Hub.incoming(j, home: home, fetch: false) == waitingNotes
                          && Hub.broughtSentence(overMine ?? .failed).contains("post/hello.md")
                          && Hub.broughtSentence(overMine ?? .failed).hasSuffix("Say “check the hub” to Claude."))
                try? fm.removeItem(atPath: hello)
                let pressed = waitingNotes.map { Hub.bringIn(j, shown: $0, home: home) }
                check("hub (0.17.0): a press brings in exactly what was shown, nothing is left waiting, and the menu says so",
                      pressed == .brought && fm.fileExists(atPath: hello)
                          && Hub.incoming(j, home: home, fetch: false) == nil
                          && Hub.broughtSentence(.brought) == "Brought in.")
                check("hub (0.17.0): a press that fails says so, and who to tell",
                      Hub.broughtSentence(.failed) == "They could not come in. Say “check the hub” to Claude."
                          && Hub.broughtSentence(.failed, to: "ChatGPT").hasSuffix("to ChatGPT.")
                          && Hub.broughtSentence(.leftUnsettled).contains("Nothing is lost"))
                // (0.17.0) a tool whose name is in Arabic is code, not a note
                put("print(2)\n", URL(fileURLWithPath: kc).appendingPathComponent("tools/أداة.py"))
                let arabicSent = gitRun(["-C", kc, "pull", "-q"]) && gitRun(["-C", kc, "add", "--", "tools/أداة.py"])
                    && gitRun(["-C", kc] + ident + ["commit", "-q", "-m", "tool"]) && gitRun(["-C", kc, "push", "-q"])
                let waitingArabic = Hub.incoming(j, home: home)
                check("hub (0.17.0): a tool with an Arabic name is the Hub's code, so no press brings it in",
                      arabicSent && waitingArabic?.changesCode == true
                          && waitingArabic.map { Hub.bringIn(j, shown: $0, home: home) } == .failed
                          && Hub.incomingPaths(j.folder.path, home: home) == ["tools/أداة.py"])
                check("hub (0.17.0): lists of paths are read as they are, never quoted",
                      Hub.paths("post/ملاحظة عن يوم.md\0tools/x.py\0") == ["post/ملاحظة عن يوم.md", "tools/x.py"])
                put("print(1)\n", URL(fileURLWithPath: kc).appendingPathComponent("app/server.py"))
                let codeSent = gitRun(["-C", kc, "pull", "-q"]) && gitRun(["-C", kc, "add", "--", "app/server.py"])
                    && gitRun(["-C", kc] + ident + ["commit", "-q", "-m", "code"]) && gitRun(["-C", kc, "push", "-q"])
                let waitingCode = Hub.incoming(j, home: home)
                check("hub (0.17.0): a change to the Hub's code is waiting, no press brings it in, and the words send the owner to the assistant",
                      codeSent && waitingCode?.changesCode == true
                          && waitingCode.map { Hub.bringIn(j, shown: $0, home: home) } == .failed
                          && !fm.fileExists(atPath: j.folder.appendingPathComponent("app/server.py").path)
                          && waitingCode.map { Hub.waitingSentence($0).hasSuffix("Say “check the hub” to Claude.") } == true
                          && waitingCode.map { Hub.waitingSentence($0, to: "ChatGPT").hasSuffix("to ChatGPT.") } == true
                          && waitingCode.map { Hub.homeSentence($0) == Hub.waitingSentence($0) } == true)
                check("hub (0.17.0): on the home screen, saves of notes say where the button is",
                      waitingNotes.map { Hub.homeSentence($0).hasSuffix("To get them, click More at the top of the window, then Get the group's changes.") } == true
                          && Hub.bringInTitle == "Get the group's changes" && Hub.openTitle == "Open the Hub")
                let withHub = HomeModel()
                withHub.hub = j
                let noHub = HomeModel()
                check("hub (0.17.0): the home screen's quiet line and its read-aloud both say what is waiting, and only with a Hub",
                      HomeScreen.hubSentence(withHub, waiting: waitingCode) == waitingCode.map { Hub.homeSentence($0) }
                          && HomeScreen.speech(withHub, hubWaiting: waitingCode).plain.contains("Say “check the hub” to Claude")
                          && HomeScreen.hubSentence(withHub, waiting: nil) == nil
                          && HomeScreen.hubSentence(noHub, waiting: waitingCode) == nil
                          && !HomeScreen.speech(noHub, hubWaiting: waitingCode).plain.contains("check the hub"))
                check("hub (0.17.0): code and rules are told apart from notes as hub-safety.py tells them",
                      Hub.isCodeOrRules("CLAUDE.md") && Hub.isCodeOrRules("hub.json") && Hub.isCodeOrRules("tools/x.py")
                          && Hub.isCodeOrRules("recipes/r/kit/run.sh") && !Hub.isCodeOrRules("post/a.md")
                          && !Hub.isCodeOrRules("recipes/r/README.md") && !Hub.isCodeOrRules("members/sam.json"))
                _ = gitRun(["-C", j.folder.path, "remote", "set-url", "origin",
                            yard.appendingPathComponent("nowhere.git").path])
                let offline = Hub.send(report: report, hub: j, to: "keeper", home: home, on: when)
                check("hub: with GitHub out of reach, the note is kept on this Mac to go later, and the screen says so",
                      offline == .savedNotSent
                          && fm.fileExists(atPath: j.folder.appendingPathComponent("post/\(note.id)-4.md").path)
                          && Hub.sentSentence(.savedNotSent, to: "Kim").contains("next time"))
                check("hub: the sentence after a send names the keeper",
                      Hub.sentSentence(.sent, to: "Kim") == "Sent to Kim through the Hub.")
            }
            // (0.15.1) a pull that stopped half-way is put back before anything is committed
            let torn = yard.appendingPathComponent("torn", isDirectory: true).path
            let file = URL(fileURLWithPath: torn).appendingPathComponent("hub.json")
            var tornMade = gitRun(["init", "-q", "-b", "main", torn])
            put("1\n", file)
            tornMade = tornMade && gitRun(["-C", torn] + ident + ["commit", "-q", "-a", "--allow-empty", "-m", "a"])
                && gitRun(["-C", torn, "add", "hub.json"]) && gitRun(["-C", torn] + ident + ["commit", "-q", "-m", "b"])
                && gitRun(["-C", torn, "branch", "side"])
            put("2\n", file)
            tornMade = tornMade && gitRun(["-C", torn] + ident + ["commit", "-q", "-a", "-m", "main"])
                && gitRun(["-C", torn, "checkout", "-q", "side"])
            put("3\n", file)
            tornMade = tornMade && gitRun(["-C", torn] + ident + ["commit", "-q", "-a", "-m", "side"])
            let stopped = !gitRun(["-C", torn] + ident + ["rebase", "-q", "main"])
            let midway = fm.fileExists(atPath: torn + "/.git/rebase-merge") || fm.fileExists(atPath: torn + "/.git/rebase-apply")
            check("hub: a Hub left in the middle of a rebase is put back, so the note is never committed into it",
                  tornMade && stopped && midway && Hub.settleRebase(torn, home: home)
                      && !fm.fileExists(atPath: torn + "/.git/rebase-merge") && !fm.fileExists(atPath: torn + "/.git/rebase-apply"))
            check("hub: a Hub not in the middle of anything is left alone",
                  Hub.settleRebase(torn, home: home))
            let cardText = "{\"lines\": [\"Moblee health card\"], \"state\": \"healthy\", \"headline\": \"h\", \"saving\": \"\", \"hub\": \"The wiki is in Test Hub as sam; the Hub's page is version 1.1.0.\", \"wrong\": [], \"unchecked\": [], \"actions\": []}"
            check("hub: the card's Hub line is read from the check-up",
                  Clinic.Card.read(cardText)?.hub.contains("version 1.1.0") == true)
            check("hub: and a card from an older check-up, with no Hub line, reads as none",
                  Clinic.Card.read("{\"lines\": [\"x\"], \"state\": \"healthy\"}")?.hub == "")
        }


        // --- (v0.13.0) the two films offered at the end of the install ---
        do {
            let fm = FileManager.default
            let hex = Set("0123456789abcdef")
            check("films: two of them, each with a name, a size and a 64-character fingerprint",
                  Films.all.count == 2 && Set(Films.all.map { $0.id }).count == 2
                      && Films.all.allSatisfy { $0.sha256.count == 64 && $0.sha256.allSatisfy { hex.contains($0) }
                          && $0.bytes > 1_000_000 && $0.id.hasSuffix(".mp4") })
            check("films: each is fetched from the release of this app's own version",
                  Films.url(for: Films.all[0], version: "0.13.0")?.absoluteString
                      == "https://github.com/mosabs2/moblee/releases/download/v0.13.0/moblee-film-bring-an-idea.mp4")
            check("films: no address is made from a version that is not a plain number",
                  Films.url(for: Films.all[0], version: "") == nil && Films.url(for: Films.all[0], version: "0.13/../x") == nil)
            // (0.17.0) To the nearest half minute: Bring an Idea is 80 seconds,
            // which is not "1 minute".
            check("films: the cards say how long and how big, in plain words",
                  Films.length(Films.all[0]) == "A minute and a half" && Films.length(Films.all[1]) == "2 minutes"
                      && Films.megabytes(Films.all[0]) == "55 MB" && Films.megabytes(Films.all[1]) == "85 MB")
            let lengthOf = { (s: Int) in Films.length(Films.Film(id: "x.mp4", title: "x", what: "w", seconds: s, bytes: 1, sha256: "")) }
            check("films: lengths to the nearest half minute, never less than a minute",
                  lengthOf(20) == "1 minute" && lengthOf(60) == "1 minute" && lengthOf(80) == "A minute and a half"
                      && lengthOf(100) == "A minute and a half" && lengthOf(128) == "2 minutes"
                      && lengthOf(150) == "2 and a half minutes" && lengthOf(181) == "3 minutes")
            check("films: the offer and the screen's sentence",
                  Films.offerTitle == "Watch two short films"
                      && HandoffScreen.filmsSentence == "Two short films about Moblee. Press one to watch it.")
            // (0.17.0) Bring an Idea is about making your own ideas real, not
            // about what is new, and is about a minute and a half long.
            check("films: Bring an Idea's line and the offer's spoken words say what it is about and how long it is",
                  Films.all[0].title == "Bring an Idea"
                      && Films.all[0].what == "About a minute and a half on making your own ideas real, with an assistant that asks first."
                      && Films.offerSaid.contains("About a minute and a half on making your own ideas real")
                      && !Films.offerSaid.contains("what is new") && !Films.all[0].what.contains("what is new"))

            let yard = home.appendingPathComponent("logic-check/films", isDirectory: true)
            try? fm.createDirectory(at: yard, withIntermediateDirectories: true)
            let bytes = Data("a film, for the check".utf8)
            let sha = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
            let small = Films.Film(id: "check-film.mp4", title: "Check", what: "w", seconds: 5, bytes: bytes.count, sha256: sha)
            try? bytes.write(to: yard.appendingPathComponent(small.id))
            check("films: a file with the published bytes matches", Films.matches(yard.appendingPathComponent(small.id), small))
            let other = yard.appendingPathComponent("other.mp4")
            try? Data("a different film, same length!".utf8).write(to: other)
            check("films: any other bytes do not", !Films.matches(other, small))

            let practiceHome = yard.appendingPathComponent("home", isDirectory: true)
            // The fingerprint is checked off the main thread, so each answer is waited for.
            func settled(_ f: FilmFetch) -> FilmFetch.State {
                let end = Date().addingTimeInterval(10)
                while f.state == .checking && Date() < end { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
                return f.state
            }
            let f1 = FilmFetch()
            f1.begin(small, home: practiceHome, version: "0.13.0", practice: true, source: nil)
            check("films: a practice run with no films folder fetches nothing and says it could not",
                  settled(f1) == .failed)
            let f2 = FilmFetch()
            f2.begin(small, home: practiceHome, version: "0.13.0", practice: true, source: yard)
            check("films: a practice run plays the film from the folder it was given",
                  settled(f2) == .ready(yard.appendingPathComponent(small.id)))
            let wrong = yard.appendingPathComponent("wrong", isDirectory: true)
            try? fm.createDirectory(at: wrong, withIntermediateDirectories: true)
            try? Data("not the film".utf8).write(to: wrong.appendingPathComponent(small.id))
            let f3 = FilmFetch()
            f3.begin(small, home: practiceHome, version: "0.13.0", practice: true, source: wrong)
            check("films: a film that differs from the published one is never played", settled(f3) == .failed)
            let kept = Films.cache(home: practiceHome)
            try? fm.createDirectory(at: kept, withIntermediateDirectories: true)
            try? bytes.write(to: kept.appendingPathComponent(small.id))
            let f4 = FilmFetch()
            f4.begin(small, home: practiceHome, version: "0.13.0", practice: true, source: nil)
            check("films: a film already fetched is played from the Mac's caches, with nothing fetched again",
                  settled(f4) == .ready(kept.appendingPathComponent(small.id)))
            check("films: the caches folder is the Mac's own, under Library/Caches",
                  kept.path.hasSuffix("Library/Caches/moblee-films"))
        }

        // (0.14.0) The Add more screen: what it reads, what each row says, and
        // which button each row carries. Read from the pack's real list.
        do {
            let report = Data("""
            {"assistant": "claude", "vault": true, "checked": "20261026-1700",
             "core": [{"key": "guard", "title": "The safety guard", "what": "w", "say": "", "open": "", "state": "in"},
                      {"key": "galaxy", "title": "The wiki galaxy", "what": "w", "say": "galaxy", "open": "galaxy", "state": "missing"},
                      {"key": "brain", "title": "Big questions", "what": "w", "say": "trace", "open": "", "state": "differs"},
                      {"key": "odd", "title": "Odd", "what": "w", "say": "", "open": "", "state": "sideways"},
                      {"title": "no key", "state": "in"}],
             "extras": {"hub": "on", "reach": "off", "google": "unseen", "film": "unknown", "weird": 3}}
            """.utf8)
            let parts = Parts.parse(report)
            check("add more: the parts report is read, a part with an unknown state or no name left out",
                  parts?.core.map(\.key) == ["guard", "galaxy", "brain"] && parts?.checked == "20261026-1700")
            check("add more: an extra whose state is not plain words is left out",
                  parts?.extras["weird"] == nil && parts?.extras["hub"] == "on")
            check("add more: a report that is not the expected shape is no report",
                  Parts.parse(Data("[]".utf8)) == nil && Parts.parse(Data("{not json".utf8)) == nil)
            check("add more: only the parts not in place count as missing",
                  parts?.missing.map(\.key) == ["galaxy", "brain"])
            check("add more: each part's state in plain words",
                  parts.map { $0.core.map { AddMore.partWord($0) } } == ["In place", "Missing", "An older or changed copy"])
            if let p = parts {
                check("add more: Open on a part the app opens, Put back on one that is missing, nothing on an older or changed copy",
                      AddMore.partButton(p.core[0], newerWiki: false, busy: false) == nil
                          && AddMore.partButton(Parts.Part(key: "dashboard", title: "", what: "", say: "", open: "dashboard", state: "in"),
                                                newerWiki: false, busy: false) == "Open"
                          && AddMore.partButton(p.core[1], newerWiki: false, busy: false) == "Put back"
                          && AddMore.partButton(p.core[2], newerWiki: false, busy: false) == nil)
                check("add more: no Put back while something is running, or on a wiki newer than this Moblee, which says what will",
                      AddMore.partButton(p.core[1], newerWiki: false, busy: true) == nil
                          && AddMore.partButton(p.core[1], newerWiki: true, busy: false) == nil
                          && AddMore.partWord(p.core[1], newerWiki: true) == "Missing. A newer Moblee puts it back")
            }
            check("add more: a part entered for ChatGPT, which cannot be seen to run, is said so, with no button",
                  Parts.parse(Data(#"{"core":[{"key":"guard","title":"t","state":"unseen"}],"extras":{}}"#.utf8))
                      .map { AddMore.partWord($0.core[0]) } == "Moblee cannot see whether ChatGPT runs this")
            check("add more: a part read from a settings file that will not parse says nobody can tell, with no Put back (0.16.0)",
                  Parts.parse(Data(#"{"core":[{"key":"guard","title":"The safety guard","state":"unreadable"}],"extras":{}}"#.utf8))
                      .map { AddMore.partWord($0.core[0]) == "Cannot tell"
                          && AddMore.partButton($0.core[0], newerWiki: false, busy: false) == nil } == true)
            // (0.15.2) Add more looks again by itself on a stale or incomplete record,
            // and says when a look did not finish.
            if let p = parts, let stamp = AddMore.stampDate("20261026-1700") {
                var fresh = p
                fresh.extras = ["hub": "on", "reach": "off"]
                check("add more: looks again by itself on a record over a day old, or one that never saw an item, and not otherwise",
                      AddMore.needsFreshLook(fresh, now: stamp.addingTimeInterval(25 * 3600))
                          && !AddMore.needsFreshLook(fresh, now: stamp.addingTimeInterval(3600))
                          && AddMore.needsFreshLook(p, now: stamp.addingTimeInterval(3600))
                          && { var none = fresh; none.checked = nil; return AddMore.needsFreshLook(none, now: stamp) }())
            }
            check("add more: the checklist's stamp is read to the second, as the pack writes it, and to the minute",
                  AddMore.stampDate("20261026-170012") != nil && AddMore.lastLooked("20261026-170012") == "Last checked 26 October, 17:00"
                      && AddMore.stampDate("2026102-17001") == nil
                      && { if let s = AddMore.stampDate("20261026-170012") { return !AddMore.needsFreshLook(
                            Parts(assistant: "claude", checked: "20261026-170012", core: [], extras: ["hub": "on"]),
                            now: s.addingTimeInterval(3600)) }; return false }())
            check("add more: a look that was stopped, failed to start, or left the record as it was is said to have failed",
                  AddMore.lookFailed(code: 15, before: "a", after: "b") && AddMore.lookFailed(code: -1, before: "a", after: "b")
                      && AddMore.lookFailed(code: 1, before: "a", after: "a")
                      && !AddMore.lookFailed(code: 1, before: "a", after: "b") && !AddMore.lookFailed(code: 0, before: "a", after: "a"))
            check("add more: the last look is given as a day and a time, and an odd stamp gives nothing",
                  AddMore.lastLooked("20261026-1700") == "Last checked 26 October, 17:00"
                      && AddMore.lastLooked("yesterday") == nil && AddMore.lastLooked(nil) == nil)
            check("add more: a part says what to say to the assistant only where it has words for it",
                  parts.map { AddMore.sayLine($0.core[1], talksTo: "Claude") } == "Say \u{201C}galaxy\u{201D} to Claude."
                      && parts.map { AddMore.sayLine($0.core[0], talksTo: "Claude") } == .some(nil))

            let model = HomeModel()
            let list = Snapshots.packList()
            // (stage 3) The pack answers how each item is added per Mac. The
            // practice run's own pretend Mac has Homebrew, Node and Apple's
            // tools; this one has none of them, so the black window is still there.
            let bareList = Snapshots.packList(mac: "none")
            let bare = HomeModel()
            bare.useCatalogue(bareList)
            model.useCatalogue(list)
            model.parts = parts
            check("add more: the pack's list is read in the pack's own order, the hub and phone reach in it",
                  !list.isEmpty && model.catalogueOrder.first == (list.first?["key"] as? String)
                      && model.catalogueOrder.contains("hub") && model.catalogueOrder.contains("reach"))
            check("add more: an item the app cannot add (hidden) gets no row",
                  model.itemTile("vault-fn", why: "") == nil && model.itemTile("hub", why: "") != nil)
            check("add more: every item the app can add belongs to one of the checklist's four groups",
                  model.catalogueOrder.filter { model.itemTile($0, why: "") != nil }
                      .allSatisfy { ["Connect your life", "Read and make things", "Paid, or with a paid option",
                                     "Looking after the wiki"].contains(model.itemGroup($0)) })
            check("add more: each extra's state comes from the checklist's record",
                  model.extraState("hub") == .on && model.extraState("reach") == .off
                      && model.extraState("google") == .unseen && model.extraState("film") == .unknown)
            check("add more: added has no button; not added has Add; cannot-be-seen offers the way, not an Add",
                  AddMore.extraButton(.on) == nil && AddMore.extraButton(.off) == "Add"
                      && AddMore.extraButton(.unseen) == "Show me how" && AddMore.extraButton(.adding) == nil
                      && AddMore.extraButton(.failed("x")) == "Try again")
            check("add more (stage 2): a handed-over row says the home card's own words, I've done it and Open again",
                  AddMore.extraButton(.handedOver(.clicks)) == RequestTile.doneWord && RequestTile.doneWord == "I've done it"
                      && AddMore.extraButton(.handedOver(.terminal)) == RequestTile.againWord && RequestTile.againWord == "Open again")
            check("add more (stage 2): the rename table's words: Added where it said Set up, Check again where it said Look again",
                  AddMore.extraWord(.on) == "Added" && AddMore.lookAgain == "Check again" && AddMore.updateWayIn == AddMore.wayIn
                      && AddMore.extraWord(.handedOver(.terminal)).contains("black window")
                      && AddMore.extraWord(.handedOver(.clicks)).hasSuffix("press I've done it."))
            check("add more: cannot be seen is never said as not added",
                  AddMore.extraWord(.unseen) == "Moblee cannot see whether this is added" && AddMore.extraWord(.off) == "Not added")
            check("add more: an item the record never named is 'not looked at yet', even after a check",
                  model.extraState("never-named") == .unknown)
            model.parts = Parts(assistant: "claude", checked: nil, core: [], extras: [:])
            check("add more: with no check on record an extra is 'not looked at yet', never 'not set up'",
                  model.extraState("hub") == .unknown && AddMore.extraWord(.unknown) == "Not looked at yet")
            var film = model.itemTile("film", why: "")
            film?.state = .running
            if let film { model.chosen = [film] }
            check("add more: an item being added from the list says so, whatever the record says",
                  model.extraState("film") == .adding)
            check("add more: while anything is being added there is no Look again",
                  !model.canLookAgain)
            model.chosen = []
            var tileVideos = model.itemTile("videos", why: "")
            tileVideos?.state = .running
            if let tileVideos { model.tiles = [tileVideos] }
            model.addFromList("videos")
            check("add more: an item already being added from a suggested tile shows as being added, and is not added twice",
                  model.extraState("videos") == .adding && model.chosen.isEmpty)
            model.tiles = []
            check("add more: it is a secondary button under the cards, beside Open Claude, once on the keyboard's round",
                  AddMore.wayIn == "Add more" && HomeScreen.busiest().filter { $0 == HomeScreen.addMoreId }.count == 1
                      && !HomeScreen.busiest().contains("second-button") && !HomeScreen.busiest().contains("quiet"))
            check("add more: the read-aloud says how many parts are in place and, for each group, how many things and how many are added",
                  AddMore.speech(parts: parts, groups: [("Connect your life", ["hub", "reach"])],
                                 word: { $0 == "hub" ? AddMore.extraWord(.on) : AddMore.extraWord(.off) }, title: { $0 }).plain
                      .contains("Connect your life: 2 things, 1 added."))

            // (0.16.0) The two panes.
            if let p = parts {
                check("add more: the one warning names the one part not in place, and offers Put back only for a missing one",
                      AddMore.banner(Parts(assistant: "claude", checked: nil, core: [p.core[1]], extras: [:]), newerWiki: false)
                          == "The wiki galaxy is missing."
                          && AddMore.bannerButton(p, newerWiki: false, busy: false) == "Put back"
                          && AddMore.bannerButton(Parts(assistant: "claude", checked: nil, core: [p.core[0], p.core[2]], extras: [:]),
                                                  newerWiki: false, busy: false) == nil
                          && AddMore.bannerButton(p, newerWiki: false, busy: true) == nil)
                let two = Parts(assistant: "claude", checked: nil, core: [
                    .init(key: "guard", title: "The safety guard", what: "", say: "", open: "", state: "unreadable"),
                    .init(key: "dashboard", title: "The dashboard", what: "", say: "", open: "dashboard", state: "missing"),
                    p.core[2]], extras: [:])
                check("add more: with several parts not in place the warning counts them and names each, in lower case mid-sentence",
                      AddMore.banner(two, newerWiki: false) == "2 parts are not as they should be: the safety guard, the dashboard.")
                check("add more: with every part in place there is no warning, and the left says so with the count",
                      AddMore.banner(Parts(assistant: "claude", checked: nil, core: [p.core[0]], extras: [:]), newerWiki: false) == nil
                          && AddMore.inWikiCount(Parts(assistant: "claude", checked: nil, core: [p.core[0]], extras: [:])) == "1"
                          && AddMore.inWikiCount(p) == "3" && AddMore.inWikiCount(nil) == "")
                // An older or changed copy, and ChatGPT's hooks (which the pack
                // always reports as unseen), are not faults: no warning for ever.
                let chatgptHooks = Parts(assistant: "chatgpt", checked: nil, core: [
                    p.core[0],
                    .init(key: "guard-chatgpt", title: "The safety guard", what: "", say: "", open: "", state: "unseen"),
                    p.core[2]], extras: [:])
                check("add more: ChatGPT's unseen hooks and an older or changed copy raise no warning, and count as they should be",
                      AddMore.banner(chatgptHooks, newerWiki: false) == nil && chatgptHooks.faults.isEmpty
                          && AddMore.inWikiCount(chatgptHooks) == "3" && AddMore.bannerButton(chatgptHooks, newerWiki: false, busy: false) == nil
                          && !Parts.isFault("unseen") && !Parts.isFault("differs") && Parts.isFault("unreadable") && Parts.isFault("missing"))
                check("add more: a part nobody can read is warned of, with Check my wiki as its one button",
                      AddMore.bannerButton(Parts(assistant: "claude", checked: nil, core: [two.core[0]], extras: [:]),
                                           newerWiki: false, busy: false) == "Check my wiki"
                          && AddMore.bannerButton(two, newerWiki: false, busy: false) == "Put back")
            }
            let picks = HomeModel()
            picks.useCatalogue(list)
            picks.tiles = ["trips", "videos", "google", "hub"].compactMap { picks.itemTile($0, why: "Because") }
            var made = HomeModel.Tile(kind: .skill, key: "gym-log", title: "A skill", why: "", detail: "", how: .silent, paid: false)
            made.state = .waiting
            picks.tiles.append(made)
            picks.tiles[0].state = .done
            check("add more: For you is the home screen's own suggestions, the checklist's items only, three at most, done last",
                  picks.forYou.count == 3 && picks.forYou.allSatisfy { $0.kind == .item }
                      && !picks.forYou.contains { $0.key == "trips" })
            check("add more: a row's facts say how it is added, how long, how big, and whether it can cost money",
                  bare.itemFacts("videos") == HomeModel.Facts(how: "In a Terminal window", minutes: "About 4 min", size: "200 MB", paid: false)
                      && picks.itemFacts("videos")?.how == "Adds itself"
                      && picks.itemFacts("google")?.how == "A few clicks in Claude" && picks.itemFacts("google")?.size == nil
                      && picks.itemFacts("generation")?.paid == true && picks.itemFacts("nothing-of-the-kind") == nil)
            check("add more: a row that needs something done says so under its title; one set up or not set up says nothing more",
                  AddMore.extraNote(.failed("x")) != nil && AddMore.extraNote(.handedOver(.clicks)) != nil
                      && AddMore.extraNote(.on) == nil && AddMore.extraNote(.off) == nil)
            do {
                let page = AddMoreScreen.Page(title: "Connect your life", rows: [
                    AddMoreScreen.Row(key: "hub", title: "The Moblee Hub", end: .added(restart: false)),
                    AddMoreScreen.Row(key: "github", title: "GitHub", lines: ["About 4 min · free"],
                                      end: .buttons([ScreenButton(id: "x", title: "Add", kind: .secondary) {}])),
                ])
                let s = AddMoreScreen.speech(page)
                check("add more: Read to me reads the page that is showing, row by row, each row's state or button in its words",
                      s.plain == "Connect your life. The Moblee Hub. Added. GitHub. About 4 min · free. button, Add.")
                check("add more: each row's words are marked as that row's, so it is outlined while it is read",
                      s.pieces.map(\.part) == [nil, "row-hub", "row-github"])
            }
            picks.openAddMore()
            check("add more: it opens on For you, with no row open",
                  picks.addMoreSection == .forYou && picks.addMoreOpenRow == nil && picks.addMoreOpen)
            // A row under For you does exactly what the same item's row in its
            // group does: Add on a suggested item that is waiting goes through
            // its own tile, so the card on the home screen moves with it.
            picks.addMoreOpen = false
            picks.addFromList("hub")
            check("add more: Add on a suggested item goes through its own tile, to its Before panel, and nothing is added twice",
                  picks.explaining?.key == "hub" && picks.addStage == .before && picks.chosen.isEmpty)
            picks.closePanel()
            picks.parts = Parts(assistant: "claude", checked: "20261026-1700", core: [], extras: ["google": "unseen"])
            check("add more: an item nobody can see says so under For you as in its group, with Show me how",
                  AddMore.extraButton(picks.extraState("google")) == "Show me how"
                      && AddMore.extraWord(picks.extraState("google")) == "Moblee cannot see whether this is added")
            picks.assistant = .chatgpt
            picks.openAddMore()
            check("add more: a wiki for ChatGPT alone opens on In your wiki, not on Claude's suggestions",
                  picks.addMoreSection == .inWiki)
            picks.assistant = .claude

            // (0.17.0) The sidebar setup: a "say" item, set up by the assistant in
            // conversation in Claude's Code tab, and finished by the owner's Done.
            do {
                let side = HomeModel()
                let sideHome = home.appendingPathComponent("logic-check/sidebar-\(UUID().uuidString)", isDirectory: true)
                try? FileManager.default.createDirectory(at: sideHome, withIntermediateDirectories: true)
                side.load(home: sideHome, bundledPack: nil)
                side.useCatalogue(list)
                let tile = side.itemTile("sidebar", why: "")
                check("sidebar: the pack lists it as said to Claude, with its three cards, under Looking after the wiki",
                      tile?.how == .say && tile?.steps.count == 3 && side.itemGroup("sidebar") == "Looking after the wiki"
                          && side.itemFacts("sidebar") == HomeModel.Facts(how: "Said to Claude in its Code tab",
                                                                          minutes: "About 15 min", size: nil, paid: false))
                let what = side.itemWhat("sidebar")
                check("sidebar: its line recommends it, says it needs the Hub, and that it is not for ChatGPT or claude.ai",
                      what.hasPrefix("Recommended") && what.contains("Hub") && what.contains("ChatGPT")
                          && what.hasSuffix("claude.ai."))
                check("sidebar: handed over, it waits for the owner's I've done it, as clicks inside Claude do",
                      AddMore.extraButton(.handedOver(.say)) == RequestTile.doneWord
                          && AddMore.extraWord(.handedOver(.say)) == "Do the steps in Claude, then press I've done it."
                          && HomeModel.How.say.ownerFinishes && !HomeModel.How.terminal.ownerFinishes
                          && AddPanel.cardSymbols(.say) != AddPanel.cardSymbols(.clicks))
                // (0.17.0) Without the Hub, the row says what it needs in place of Add.
                check("sidebar: without the Hub its row says it needs the Hub first, in place of Add; with it, Add",
                      AddMore.waitsForHub("sidebar", state: .off, hubLinked: false)
                          && AddMore.waitsForHub("sidebar", state: .unknown, hubLinked: false)
                          && !AddMore.waitsForHub("sidebar", state: .off, hubLinked: true)
                          && !AddMore.waitsForHub("sidebar", state: .on, hubLinked: false)
                          && !AddMore.waitsForHub("dictation", state: .off, hubLinked: false)
                          && AddMore.needsHubFirst == "Needs the Hub first")
                side.parts = Parts(assistant: "claude", checked: "20261107-0900", core: [], extras: ["sidebar": "off"])
                side.addFromList("sidebar")
                let explained = side.explaining
                let before = side.addStage
                side.panelAdd()
                let turn = side.addStage
                side.panelOpen()
                check("sidebar: Add shows Before, then Your turn with Open Claude, then hands it over; a practice home opens nothing",
                      explained?.key == "sidebar" && explained?.how == .say && before == .before && turn == .yourTurn
                          && explained.map(AddPanel.openTitle) == "Open Claude"
                          && explained.map(AddPanel.needs) == "Say a few words to Claude"
                          && side.explaining == nil && side.extraState("sidebar") == .handedOver(.say))
                side.doneFromList("sidebar")
                check("sidebar: the owner's Done finishes it", side.extraState("sidebar") == .on)
            }

            // (0.17.0) Dictation (Handy): offered beside the read-aloud, to Claude
            // and ChatGPT owners alike, with a walk-through of what only the owner
            // can do after the Terminal window, and among what is new after an update.
            let dictEntry = list.first { $0["key"] as? String == "dictation" }
            check("dictation: the pack lists it in Read and make things, beside the read-aloud, free, put on the Mac with no window and then the owner's turn",
                  dictEntry?["group"] as? String == "Read and make things" && dictEntry?["how"] as? String == "handoff"
                      && bareList.first { $0["key"] as? String == "dictation" }?["how"] as? String == "handoff"
                      && dictEntry?["paid"] as? Bool == false
                      && model.catalogueOrder.firstIndex(of: "dictation").map { $0 > 0 && model.catalogueOrder[$0 - 1] == "audio" } == true)
            check("dictation: the pack marks it as working with any assistant, and no other item",
                  model.worksWithAnyAssistant("dictation")
                      && model.catalogueOrder.filter { model.worksWithAnyAssistant($0) } == ["dictation"])
            let dictTile = model.itemTile("dictation", why: "")
            check("dictation: its tile carries the owner's three steps, each with its own picture",
                  dictTile?.ownerSteps.map { $0[0] } == ["Choose a speech model", "Allow Microphone", "Allow Accessibility"]
                      && dictTile?.ownerSteps.map { $0[2] } == ["arrow.down.circle.fill", "mic.fill", "accessibility"]
                      && dictTile?.steps.isEmpty == true)
            check("dictation: the speech model's size on the first card comes from the pack, in MB",
                  dictTile?.ownerSteps.first?[1].contains(" MB for English") == true)
            if let dictTile {
                // (stage 2, adding) Dictation's six cards are one add flow: Before
                // says three things in Handy, and Your turn shows those three
                // with their own pictures and opens the black window that puts
                // Handy on the Mac (drawings A-05 and A-07, screens only).
                let steps = AddPanel.yourTurnSteps(dictTile)
                check("dictation: Before names what the owner will do: three things in another app, called Handy, each named",
                      AddPanel.otherApp(dictTile) == "Handy" && AddPanel.shortTitle(dictTile) == "Talk instead of typing"
                          && AddPanel.needs(dictTile) == "Three things in another app, called Handy"
                          && AddPanel.needsList(dictTile) == ["Choose a speech model", "Allow Microphone", "Allow Accessibility"])
                check("dictation: Your turn is Handy's three, with their own pictures, and the third says why Accessibility is needed",
                      steps.count == 3 && steps.map(\.symbol) == ["arrow.down.circle", "mic", "accessibility"]
                          && steps[2].detail.contains("type your words for you")
                          && AddPanel.yourTurnTitle(dictTile) == "Your turn: three things in Handy")
                // (stage 3) No black window now: Moblee puts Handy on the Mac and
                // Your turn's one button opens Handy.
                check("dictation: Your turn has no black window in it, and its one button opens Handy",
                      !AddPanel.yourTurnLead(dictTile).contains("black window") && AddPanel.openTitle(dictTile) == "Open Handy"
                          && AddPanel.reassurance(dictTile).contains("no black window"))
            }
            if let videos = bare.itemTile("videos", why: "") {
                check("dictation: an item with no steps of its own keeps the black window's three and its sentence",
                      AddPanel.yourTurnSteps(videos) == AddPanel.terminalSteps && videos.ownerSteps.isEmpty
                          && AddPanel.yourTurnLead(videos) == "A black window opens and types for itself. Follow it, then come back.")
            }
            check("dictation: owner steps of any other shape are ignored, and an odd picture name is replaced",
                  HomeModel.ownerSteps([["a", "b"], ["c", "d"]]).isEmpty
                      && HomeModel.ownerSteps([["a", "b", "x"], ["c", ""], ["e", "f"]]).isEmpty
                      && HomeModel.ownerSteps("not a list").isEmpty
                      && HomeModel.ownerSteps([["a", "b", "rm -rf"], ["c", "d"], ["e", "f", "mic.fill"]]).map { $0[2] }
                          == ["hand.tap.fill", "hand.tap.fill", "mic.fill"])
            check("dictation: its facts say it adds itself and then needs a few steps, free, and the room it takes",
                  model.itemFacts("dictation").map { $0.how == "Adds itself, then a few steps of yours" && !$0.paid && $0.size != nil } == true)
            let forChatGPT = AddMore.groups(model, claude: false)
            check("dictation: an owner on ChatGPT alone is offered one group, holding dictation alone",
                  forChatGPT.count == 1 && forChatGPT.first?.1 == ["dictation"])
            check("dictation: an owner on Claude sees every group as before, dictation among them",
                  AddMore.groups(model, claude: true).count == 4
                      && AddMore.groups(model, claude: true).contains { $0.0 == "Read and make things" && $0.1.contains("dictation") })

            // What is new in this Moblee, under For you. The pack marks it new
            // only in its own release line, so the list is marked here by hand.
            let fresh = HomeModel()
            fresh.useCatalogue(list.map { e in
                var e = e
                e["new"] = (e["key"] as? String == "dictation" || e["key"] as? String == "film")
                return e
            })
            fresh.parts = Parts(assistant: "claude", checked: "20261107-1200", core: [], extras: ["dictation": "off", "film": "off"])
            check("new: what is new and not set up is offered under For you",
                  AddMore.newOffers(fresh, claude: true) == ["film", "dictation"])
            check("new: an owner on ChatGPT alone is offered only the new things that work for them",
                  AddMore.newOffers(fresh, claude: false) == ["dictation"])
            fresh.parts = Parts(assistant: "claude", checked: "20261107-1200", core: [], extras: ["dictation": "on", "film": "off"])
            check("new: something new that is already set up is not offered again",
                  AddMore.newOffers(fresh, claude: true) == ["film"])
            fresh.tiles = [fresh.itemTile("film", why: "Because")].compactMap { $0 }
            check("new: something new that Claude already suggested is not listed twice",
                  AddMore.newOffers(fresh, claude: true).isEmpty)
            check("new: nothing is marked new unless the pack says so",
                  AddMore.newOffers({ let m = HomeModel(); m.useCatalogue(list.map { e in var e = e; e["new"] = false; return e }); return m }(),
                                    claude: true).isEmpty)
            // (0.17.0) What a new row says, and For you's lead when it lists them.
            check("new: dictation's row says what it does for the owner; anything else new says only that it is new",
                  AddMore.newLine(for: "dictation") == "New: hold two keys, speak, and your words are typed for you."
                      && AddMore.newLine(for: "film") == AddMore.newLine)
            check("new: For you's lead names both Claude's picks and what is new when both are listed",
                  AddMore.leadForYou(picks: true, new: true)
                      == "Picked by Claude from how you use your wiki, and what is new in this Moblee."
                      && AddMore.leadForYou(picks: true, new: false) == AddMore.forYouLead
                      && AddMore.leadForYou(picks: false, new: true) == AddMore.forYouOnlyNew)
            check("new: an owner on ChatGPT alone is told dictation's row by its title",
                  AddMore.chatgptSomeNote.hasPrefix("Talk instead of typing (Handy) works with ChatGPT too."))

            // --- (stage 2, adding) Add more and the add panels, drawings A-04 to A-08 ---
            do {
                let m = HomeModel()
                // (stage 3) A Mac with no Homebrew, where videos still need the black window.
                m.useCatalogue(bareList)
                m.parts = Parts(assistant: "claude", checked: "20261201-1200", core: [], extras: [:])
                let addable = m.catalogueOrder.filter { m.itemTile($0, why: "") != nil }
                check("add more: every item the app can add has a picture of what it is, never one of how it is added",
                      addable.allSatisfy { ItemSymbol.byKey[$0] != nil }
                          && Set(addable.map(AddMore.itemSymbol)).count == addable.count
                          && !addable.map(AddMore.itemSymbol).contains { ["terminal", "terminal.fill", "square.and.arrow.down.fill", "cursorarrow.click.2"].contains($0) }
                          && AddMore.itemSymbol("trips") == "suitcase" && AddMore.itemSymbol("videos") == "play.rectangle"
                          && AddMore.itemSymbol("never-heard-of") == "shippingbox")
                // (stage 4) One map: a card at home, a row in Add more and the
                // add panel show the same picture for the same item.
                check("stage 4: the home screen's cards and Add more's rows draw every item from the one map",
                      addable.allSatisfy { key in
                          guard let t = m.itemTile(key, why: "") else { return false }
                          return ItemSymbol.of(t) == AddMore.itemSymbol(key) && AddMore.symbol(for: t) == AddMore.itemSymbol(key)
                      })
                // (stage 4) The one-main-button rule, and its one exception:
                // a list page, where every row has its own button.
                let sections: [AddMoreSection] = [.forYou, .inWiki] + AddMore.groups(m, claude: true).map { .group($0.0) }
                check("stage 4: the button rule allows a list page no main button, and no other page",
                      MainButtonRule.holds(main: 0, buttons: 5, on: .list)
                          && !MainButtonRule.holds(main: 1, buttons: 5, on: .list)
                          && !MainButtonRule.holds(main: 0, buttons: 2, on: .screen)
                          && MainButtonRule.holds(main: 1, buttons: 3, on: .screen)
                          && !MainButtonRule.holds(main: 2, buttons: 3, on: .screen)
                          && MainButtonRule.holds(main: 0, buttons: 0, on: .screen))
                check("stage 4: every page of Add more is a list page, so its missing main button holds to the rule",
                      sections.count > 2 && sections.allSatisfy { $0.buttonPage == .list })
                let trustStages: [TrustScreen.Stage] = [.openFolder, .steps, .offer, .proving, .proved, .notRunning, .cannotTell]
                check("stage 4: and an ordinary screen still has exactly one, counted stage by stage on the Trust screen",
                      trustStages.allSatisfy {
                          MainButtonRule.holds(main: TrustScreen.mainTitle($0) == nil ? 0 : 1,
                                               buttons: TrustScreen.buttonTitles($0).count, on: .screen)
                      })
                check("add more: the sidebar has the drawing's two headings, a picture for each group, and the two shorter names",
                      AddMore.thingsToAdd == "Things to add" && AddMore.alreadyThere == "Already there"
                          && AddMore.groupName("Looking after the wiki") == "Looking after it"
                          && AddMore.groupName("Paid, or with a paid option") == "Paid options"
                          && AddMore.groupName("Connect your life") == "Connect your life"
                          && AddMore.groups(m, claude: true).allSatisfy { AddMore.groupSymbol($0.0) != "square.grid.2x2" })
                check("add more: the sidebar says how many things are being added, and nothing while none is",
                      AddMore.addingLine(0) == nil && AddMore.addingLine(1) == "Adding 1 thing" && AddMore.addingLine(2) == "Adding 2 things")
                // (0.18.1) The strip across the top of the page while anything
                // is being added.
                check("add more: the strip is there only while something is being added",
                      AddMore.addingStrip(running: [], progress: "", done: 0, total: 0) == nil)
                check("add more: for one thing the strip names it, carries the pack's own line, and does not count",
                      AddMore.addingStrip(running: ["Dictation"], progress: "Fetching the voice model", done: 0, total: 1)
                        == AddMore.AddingStrip(headline: "Adding Dictation…", detail: "Fetching the voice model", done: 0, total: 1)
                      && AddMore.addingStrip(running: ["Dictation"], progress: "  ", done: 0, total: 1)?.detail == AddMore.addingReassurance
                      && AddMore.addingStrip(running: ["Dictation"], progress: "", done: 0, total: 1)?.counts == false)
                check("add more: for several the strip counts them, says how many wait for the owner, and never says more done than started",
                      AddMore.addingStrip(running: ["A", "B"], progress: "ignored with two", done: 2, total: 4)
                        == AddMore.AddingStrip(headline: "Adding 4 things…", detail: AddMore.addingReassurance, done: 2, total: 4)
                      && AddMore.addingStrip(running: ["A", "B"], progress: "", done: 2, total: 4)?.countLine == "2 of 4 done"
                      && AddMore.addingStrip(running: ["A"], progress: "", done: 1, total: 2)?.headline == "Adding 2 things…"
                      && AddMore.addingStrip(running: ["A"], progress: "", done: 0, total: 1, waiting: ["Trip planning"])?.waitingLine
                        == "Trip planning is waiting for you."
                      && AddMore.addingStrip(running: ["A"], progress: "", done: 0, total: 1, waiting: ["X", "Y"])?.waitingLine
                        == "2 things are waiting for you."
                      && AddMore.addingStrip(running: ["A"], progress: "", done: 1, total: 2)?.waitingLine == ""
                      && AddMore.addingStrip(running: ["A"], progress: "", done: 9, total: 2)?.done == 2)
                check("add more: Read to me says the strip's words, the count among them",
                      AddMore.stripSaid(AddMore.AddingStrip(headline: "Adding 3 things…", detail: "d.", waitingLine: "", done: 1, total: 3))
                        == "Adding 3 things… d. 1 of 3 done.")
                check("add more: the round counts what has settled since nothing was being added",
                      AddMore.roundCount(round: ["a", "b", "c"], running: ["c"]) == (2, 3)
                      && AddMore.roundCount(round: [], running: []) == (0, 0))
                check("add more: a row says how long it takes and whether it costs money, in the pack's figures",
                      AddMore.factsLine(m.itemFacts("trips")) == "About 1 min · free"
                          && AddMore.factsLine(m.itemFacts("generation")) == "About 5 min · can cost money")
                // (stage 4) The home cards match drawing A-02: no megabytes. The
                // room it takes stays on Before, with the other two facts.
                let bigKey = addable.first { (m.itemFacts($0)?.size ?? "").hasSuffix("MB") }
                check("stage 4: a home card says how long and the cost, and leaves the megabytes to Before",
                      addable.allSatisfy { !(m.itemTile($0, why: "")?.detail ?? "MB").contains(" MB") && !(m.itemTile($0, why: "")?.detail ?? "GB").contains(" GB") }
                          && bigKey != nil && m.itemFacts(bigKey ?? "")?.size != nil)
                if var trips = m.itemTile("trips", why: "") {
                    trips.state = .running
                    m.chosen = [trips]
                    m.tiles = [trips]
                    check("add more: one thing being added from a card and its row is counted once",
                          m.runningCount == 1)
                    m.chosen = []; m.tiles = []
                }
                check("add more: a group falls back to For you when the list no longer has it, and a ChatGPT wiki to In your wiki",
                      { m.addMoreSection = .group("Nowhere"); return AddMoreScreen.section(m, groups: AddMore.groups(m, claude: true)) == .forYou }()
                          && { m.assistant = .chatgpt; m.addMoreSection = .forYou
                               defer { m.assistant = .claude }
                               return AddMoreScreen.section(m, groups: AddMore.groups(m, claude: false)) == .inWiki }())

                // Before: one panel, the pack's facts, and what the owner will do.
                if let videos = m.itemTile("videos", why: ""), let generation = m.itemTile("generation", why: ""),
                   let google = m.itemTile("google", why: ""), let trips = m.itemTile("trips", why: "") {
                    let f = AddPanel.facts(videos, m.itemFacts("videos"))
                    if let handy = m.itemTile("dictation", why: ""), let hf = m.itemFacts("dictation") {
                        let line = AddPanel.facts(handy, hf).first?.sub ?? ""
                        let stepSays = handy.ownerSteps.first.map { $0[1] } ?? ""
                        check("add panel: Handy's room is said in the same round figures as its model step, the model inside the whole (0.18.0 review)",
                              line.hasPrefix("About ") && line.contains("most of it the speech model")
                                  && stepSays.contains("About ") && line.contains(stepSays.components(separatedBy: "About ").last?
                                      .components(separatedBy: " for").first ?? "nothing"))
                    }
                    check("add panel: Before says how long, with the room it takes, what it costs and what the owner will do",
                          f.map(\.label) == ["How long", "What it costs", "What you will need to do"]
                              && f.map(\.value) == ["About 4 minutes", "Free", AddPanel.needs(videos)]
                              && f.first?.sub == "200 MB on your Mac"
                              && AddPanel.needsList(videos).isEmpty)
                    check("add panel: something that can cost money says so in the warning colour; one minute is one minute",
                          AddPanel.facts(generation, m.itemFacts("generation")).contains { $0.value == "Can cost money" && $0.warn }
                              && AddPanel.facts(trips, m.itemFacts("trips")).first?.value == "About 1 minute")
                    check("add panel: the five answers to what the owner will do, in words (review 2)",
                          AddPanel.needs(trips) == "Nothing. Moblee adds it by itself."
                              && AddPanel.needs(google) == "Sign in, in your browser"
                              && AddPanel.needs(videos).contains("Mac password")
                              && (m.itemTile("dictation", why: "")).map(AddPanel.needs) == "Three things in another app, called Handy"
                              && (m.itemTile("sidebar", why: "")).map(AddPanel.needs) == "Say a few words to Claude")
                    check("(0.18.4) what sets a job says beforehand what the Mac's own notice will name, quotation marks and all",
                          (m.itemTile("weekly", why: "")?.notice ?? "").contains("“bash” can run in the background. That is Moblee's Saturday check")
                              && (m.itemTile("tidy", why: "")?.notice ?? "").contains("“python3”")
                              && trips.notice.isEmpty && videos.notice.isEmpty)
                    check("add panel: Google's Your turn is the pack's own three, and its button opens the Connectors page",
                          AddPanel.yourTurnSteps(google).map(\.title) == google.steps.map { $0[0] }
                              && AddPanel.openTitle(google) == "Open the Connectors page"
                              && AddPanel.yourTurnFoot(google).contains(RequestTile.doneWord))
                    var bare = generation
                    bare.steps = []
                    check("add panel: with no steps from the pack, the fallback names the item by its own name, never its key (review 2)",
                          AddPanel.yourTurnSteps(bare).map(\.title).contains("Connect ElevenLabs")
                              && !AddPanel.yourTurnSteps(bare).map(\.title).contains { $0.contains("generation") })
                    check("add panel: everything it says is read by its own Read to me, buttons by name",
                          AddPanel.beforeSpeech(videos, m.itemFacts("videos"), what: "x").plain.hasSuffix("Buttons: Not now, Add.")
                              && AddPanel.beforeSpeech(videos, m.itemFacts("videos"), what: "x").plain.contains("How long: About 4 minutes.")
                              && AddPanel.yourTurnSpeech(videos).plain.contains("1. It types for itself.")
                              && AddPanel.yourTurnSpeech(videos).plain.hasSuffix("Buttons: Not now, Open the black window."))
                    // (0.18.1, review part 2 no. 8) While a run still waits, the
                    // screen shows Stop beside Open; Read to me names it too.
                    check("add panel: while its run still waits, Read to me names the Stop the screen shows, in its place",
                          AddPanel.yourTurnSpeech(videos, stopShown: true).plain
                              .hasSuffix("Buttons: Not now, \(AddPanel.stopTitle(videos)), Open the black window."))
                    // (0.18.1, review part 3 no. 4) Add more opened before the
                    // new wiki's pack was known asks for its parts once it is.
                    check("add more: opened before a taken-on wiki's pack is known, its parts are asked for once it is",
                          HomeModel.partsWanted(addMoreOpen: true, parts: nil)
                              && !HomeModel.partsWanted(addMoreOpen: false, parts: nil))
                }

                // The four moments, through the model.
                let p = HomeModel()
                let pHome = home.appendingPathComponent("logic-check/panels-\(UUID().uuidString)", isDirectory: true)
                try? FileManager.default.createDirectory(at: pHome, withIntermediateDirectories: true)
                p.load(home: pHome, bundledPack: nil)
                p.useCatalogue(bareList)
                p.usePackForTest(flow.bundledPack)
                p.parts = Parts(assistant: "claude", checked: "20261201-1200", core: [], extras: ["videos": "off", "trips": "off"])
                p.addFromList("videos")
                let firstStage = p.addStage
                let firstKey = p.explaining?.key
                let nothingYet = p.extraState("videos") == .off
                p.panelAdd()
                check("add panel: Add on a row that needs a black window opens Before, and Before's Add moves to Your turn, opening nothing",
                      firstKey == "videos" && firstStage == .before && nothingYet
                          && p.addStage == .yourTurn && p.explaining?.key == "videos" && p.chosen.map(\.key) == ["videos"])
                p.closePanel()
                check("add panel: Not now closes it, and the row is as it was",
                      p.explaining == nil && p.addStage == .before && p.extraState("videos") == .off)
                p.addFromList("videos"); p.panelAdd(); p.panelOpen()
                let commandFile = pHome.appendingPathComponent("Library/Application Support/Moblee/run/add-videos.command")
                check("add panel: Your turn's button hands it to the black window and goes; a practice run writes the window's file and opens nothing",
                      p.explaining == nil && p.extraState("videos") == .handedOver(.terminal)
                          && ((try? String(contentsOf: commandFile, encoding: .utf8))?.contains("moblee-setup.py --only videos --yes") ?? false))
                p.addFromList("videos")
                check("add panel: Open again on a handed-over row goes straight back to Your turn",
                      p.explaining?.key == "videos" && p.addStage == .yourTurn)
                p.closePanel()
                p.settleHandedOver(status: [:], terminal: true)
                check("add more: while the black window is adding, the row waits for the owner",
                      p.extraState("videos") == .handedOver(.terminal))
                p.settleHandedOver(status: [:], terminal: false)
                check("add more (review 2's first fault): a black window that ended without adding it says so on the row, with Try again",
                      p.extraState("videos") == .failed(HomeModel.terminalDidNotFinish)
                          && AddMore.extraWord(p.extraState("videos")) == HomeModel.terminalDidNotFinish
                          && AddMore.extraButton(p.extraState("videos")) == "Try again")
                if let i = p.chosen.firstIndex(where: { $0.key == "videos" }) { p.chosen[i].state = .handedOver; p.chosen[i].note = "" }
                p.settleHandedOver(status: [:], terminal: false)
                check("add more: a handed-over row the black window was never seen adding is left waiting, not called a failure",
                      p.extraState("videos") == .handedOver(.terminal))
                // (0.18.1, review part 2 no. 4) Ended, and the record's check
                // could not see it: "could not check", never "did not finish".
                p.settleHandedOver(status: [:], terminal: true, unseen: ["videos"])
                p.settleHandedOver(status: ["videos": false], terminal: false, unseen: ["videos"])
                check("add more: a black window that ended where the record could not see the answer says Moblee could not check, not that it did not finish",
                      p.extraState("videos") == .failed(HomeModel.terminalCouldNotCheck)
                          && AddMore.extraWord(p.extraState("videos")) == HomeModel.terminalCouldNotCheck
                          && AddMore.extraButton(p.extraState("videos")) == AddMore.lookAgain
                          && AddMore.extraButton(.failed(HomeModel.terminalDidNotFinish)) == "Try again")
                if let i = p.chosen.firstIndex(where: { $0.key == "videos" }) { p.chosen[i].state = .handedOver; p.chosen[i].note = "" }
                let seen = p.settleHandedOver(status: ["videos": true], terminal: false)
                check("add panel: when Moblee sees it in place by itself, the row says Added and the Added panel opens (A-08)",
                      seen && p.extraState("videos") == .on && p.explaining?.key == "videos" && p.addStage == .added)
                p.closePanel()
                // (0.18.4) The Hub, once joined, says how to ask for a sticker:
                // only where this copy of the Hub has the step, and only
                // while the member has none.
                let stickerWiki = pHome.appendingPathComponent("sticker-wiki")
                let stickerHub = stickerWiki.appendingPathComponent("hub")
                for d in [".git", "join", "app/state", "app/stickers", "members"] {
                    try? FileManager.default.createDirectory(at: stickerHub.appendingPathComponent(d), withIntermediateDirectories: true)
                }
                func put(_ path: String, _ text: String) {
                    try? text.write(to: stickerHub.appendingPathComponent(path), atomically: true, encoding: .utf8)
                }
                put("hub.json", "{\"name\": \"Test Hub\"}")
                put("app/state/me.json", "{\"id\": \"sam\"}")
                let noStep = Hub.stickerLine(vault: stickerWiki)
                put("join/JOIN.md", "5. Offer to make the owner's sticker.")
                let offered = Hub.stickerLine(vault: stickerWiki)
                put("app/stickers/sam.svg", "<svg/>")
                check("hub: once joined, the owner is told how to ask for a sticker, only where the Hub has the step and they have none",
                      noStep == nil && offered?.contains("make my sticker") == true
                          && Hub.stickerLine(vault: stickerWiki) == nil && Hub.stickerLine(vault: nil) == nil)
                // No pack from here: nothing is really added while the checks run.
                p.usePackForTest(nil)
                p.showBefore("trips")
                check("add panel: the name of a row that adds itself opens its Before, to read; Add there adds it and closes",
                      p.explaining?.key == "trips" && p.addStage == .before
                          && p.explaining.map(AddPanel.needs) == "Nothing. Moblee adds it by itself.")
                p.panelAdd()
                check("add panel: and Add there adds it at once, with no Your turn",
                      p.explaining == nil && p.chosen.contains { $0.key == "trips" })
                check("add more: the Added sentence names the item, and a skill's restart is said where the checklist asked for it",
                      p.itemTile("dictation", why: "").map(AddPanel.addedLead) == "Talk instead of typing is ready. Moblee checked it on this Mac."
                          && AddPanel.restartLine.hasPrefix("Quit Claude"))
            }

            // --- (stage 3) the install-script change: one press, no window, Your turn ---
            do {
                func how(_ m: HomeModel, _ k: String) -> HomeModel.How? { m.itemTile(k, why: "")?.how }
                check("stage 3: the pack answers per Mac: with Homebrew rows 9 to 13 and memory search add themselves, without it they need the black window",
                      ["videos", "documents", "film", "audio", "pictures", "recall"].allSatisfy { how(model, $0) == .silent && how(bare, $0) == .terminal })
                check("stage 3: the two that need only Claude add themselves on every Mac",
                      ["skill-maker", "obsidian-extras"].allSatisfy { how(model, $0) == .silent && how(bare, $0) == .silent })
                check("stage 3: dictation and alerts are put on the Mac with no window on every Mac; Chrome and GitHub where Homebrew is",
                      ["dictation", "alerts"].allSatisfy { how(model, $0) == .handoff && how(bare, $0) == .handoff }
                          && ["chrome", "github"].allSatisfy { how(model, $0) == .handoff && how(bare, $0) == .terminal })
                check("stage 3: rows 21 to 24 keep the black window on every Mac",
                      ["mac-apps", "hub", "reach", "thinking"].allSatisfy { how(model, $0) == .terminal && how(bare, $0) == .terminal })
                check("stage 3: a practice run tells the pack's scripts it is one, and names its pretend Mac",
                      EngineTask.environment(home: home)["MOBLEE_PRACTICE"] == "1"
                          && EngineTask.environment(home: home)["MOBLEE_PRACTICE_MAC"] == EngineTask.practiceMac)
                check("stage 3: small, free and asking nothing is one press; anything bigger that adds itself shows Before first",
                      model.itemTile("trips", why: "")?.small == true && model.itemTile("skill-maker", why: "")?.small == true
                          && model.itemTile("videos", why: "")?.small == false && model.itemTile("voice", why: "")?.small == true
                          && model.itemTile("dictation", why: "")?.small == false && model.itemTile("generation", why: "")?.small == false)

                let q = HomeModel()
                let qHome = home.appendingPathComponent("logic-check/quiet-\(UUID().uuidString)", isDirectory: true)
                try? FileManager.default.createDirectory(at: qHome.appendingPathComponent(".config/moblee"), withIntermediateDirectories: true)
                q.load(home: qHome, bundledPack: nil)
                q.useCatalogue(list)
                q.parts = Parts(assistant: "claude", checked: "20261201-1200", core: [], extras: [:])
                // No pack: nothing is really run while the checks go.
                q.usePackForTest(nil)
                q.addFromList("videos")
                let videosBefore = q.explaining?.key == "videos" && q.addStage == .before
                let videosNeeds = q.explaining.map(AddPanel.needs)
                q.panelAdd()
                check("stage 3: videos, adding itself on this Mac, shows Before first, saying the owner has nothing to do; its Add starts it and the panel goes",
                      videosBefore && videosNeeds == "Nothing. Moblee adds it by itself." && q.explaining == nil
                          && q.chosen.contains { $0.key == "videos" })
                q.addFromList("trips")
                check("stage 3: something small that adds itself is added on its first press, with no Before",
                      q.explaining == nil && q.chosen.contains { $0.key == "trips" })

                // Step words, on the card and the row.
                if var t = q.itemTile("documents", why: "") {
                    t.state = .running; t.asked = "add-more"
                    q.chosen.append(t)
                    q.setProgress(t.id, "Fetching the PDF tools")
                    let now = q.chosen.first { $0.id == t.id }
                    check("stage 3: while it adds, the pack's own words for what it is doing are on its card and row, and read aloud",
                          now?.progress == "Fetching the PDF tools" && q.extraState("documents") == .adding
                              && now.map(RequestTile.stateWord) == "being added: Fetching the PDF tools"
                              && AddMoreScreen.End.adding("Fetching the PDF tools").spoken == "Adding. Fetching the PDF tools")
                    q.addEnded(t.id, code: 0, worked: true, waiting: false, restart: true, why: "")
                    let ended = q.chosen.first { $0.id == t.id }
                    check("stage 3: when it works it is Added, its words gone, and Claude's quit and reopen said, from the pack's own line",
                          ended?.state == .done && ended?.progress == "" && ended?.restart == true)
                }

                // Alerts: the code to carry across, and Send a test.
                if var a = q.itemTile("alerts", why: "") {
                    a.asked = "add-more"
                    check("stage 3: alerts' Before says what the owner will do in the pack's words, and that no black window opens",
                          AddPanel.needs(a) == "Get the ntfy app on your phone and type one code."
                              && AddPanel.needsList(a).count == 3 && AddPanel.reassurance(a).contains("no black window"))
                    a.state = .running
                    q.chosen.append(a)
                    q.closePanel()
                    q.handOff(a.id, ["step": "alerts", "state": "waiting", "code": "moblee-Ab3xY9", "open": "test",
                                     "detail": "Your private code is ready."])
                    let w = q.explaining
                    check("stage 3: its run ends waiting for the owner: Your turn opens with the code, large, and Send a test as its one button",
                          w?.key == "alerts" && q.addStage == .yourTurn && w?.carry == "moblee-Ab3xY9"
                              && w.map(AddPanel.openTitle) == "Send a test" && w.map(AddPanel.yourTurnTitle) == "Your turn: on your phone"
                              && w.map(AddPanel.codeLabel) == "Your code" && w.map(AddPanel.yourTurnSteps)?.count == 3)
                    check("stage 3: it is drawn as waiting for the owner, never as a failure",
                          q.extraState("alerts") == .handedOver(.handoff)
                              && AddMore.extraWord(.handedOver(.handoff)).hasPrefix("Open again shows the steps")
                              && AddMore.extraButton(.handedOver(.handoff)) == RequestTile.againWord
                              && w.map(RequestTile.stateWord) == "waiting for you")
                    check("stage 3 (L3): Your turn's Read to me never says the code aloud, says where it is, and names Copy among the buttons",
                          w.map(AddPanel.yourTurnSpeech)?.plain.contains("moblee-Ab3xY9") == false
                              && w.map(AddPanel.yourTurnSpeech)?.plain.contains("m o b l e e") == false
                              && w.map(AddPanel.yourTurnSpeech)?.plain.contains("Your code is on the screen.") == true
                              && w.map(AddPanel.yourTurnSpeech)?.plain.hasSuffix("Buttons: Copy, Not now, Send a test.") == true)
                    check("stage 3 (L3): the line under the code says to keep it private, and why",
                          w.map(AddPanel.codeLine) == "Keep it to yourself: anyone who has it can read your alerts."
                              && AddPanel.copiedNote.contains("after a minute") && HomeModel.clipboardMinute == 60)
                    let record = qHome.appendingPathComponent(".config/moblee/setup-state.json")
                    try? Data(#"{"status": {"alerts": true}}"#.utf8).write(to: record)
                    q.refreshForTest()
                    check("stage 3: the record saying the code is set up does not finish it: the phone is not seen until a test is sent",
                          q.extraState("alerts") == .handedOver(.handoff))
                    q.copyCarry()
                    check("stage 3: Copy carries the code; a practice run leaves the owner's clipboard alone",
                          q.copiedInPractice == "moblee-Ab3xY9" && q.explaining?.turnNote == AddPanel.copiedNote)
                    q.testAlertEnded(a.id, sent: false, said: "This is a practice run, so no test was sent.")
                    check("stage 3: a test not sent says why on Your turn, and it still waits",
                          q.explaining?.turnNote == "This is a practice run, so no test was sent." && q.addStage == .yourTurn
                              && q.extraState("alerts") == .handedOver(.handoff))
                    q.testAlertEnded(a.id, sent: true, said: "A test was sent. It should be on your phone now.")
                    check("stage 3: a test sent finishes it: Added, in the pack's own sentence",
                          q.addStage == .added && q.extraState("alerts") == .on
                              && q.explaining.map(AddPanel.addedLead) == "A test was sent. It should be on your phone now.")
                    q.closePanel()
                }

                // GitHub: the short code while its sign-in still runs.
                if var g = q.itemTile("github", why: "") {
                    g.asked = "add-more"; g.state = .running
                    q.chosen.append(g)
                    q.handOff(g.id, ["step": "github", "state": "code", "code": "AB12-CD34", "open": "github",
                                     "urls": ["https://github.com/login/device", "http://github.com/x", "https://elsewhere.example/x"],
                                     "detail": "GitHub's page is waiting for this code."])
                    let w = q.explaining
                    check("stage 3: GitHub's short code is shown with Copy and Open GitHub, which opens only GitHub's own page",
                          w?.carry == "AB12-CD34" && w.map(AddPanel.openTitle) == "Open GitHub" && w.map(AddPanel.codeLabel) == "GitHub's code"
                              && w?.urls == [URL(string: "https://github.com/login/device")!]
                              && w.map(AddPanel.yourTurnTitle) == "Your turn: on GitHub's page")
                    q.panelOpen()
                    check("stage 3: Open GitHub keeps the panel, so the code is still there; a practice run opens nothing",
                          q.lastOpened == "github" && q.explaining?.key == "github" && q.addStage == .yourTurn)
                    q.addEnded(g.id, code: 0, worked: true, waiting: false, restart: false, why: "")
                    check("stage 3: when GitHub says yes the add ends, and Your turn turns to Added in place",
                          q.addStage == .added && q.extraState("github") == .on)
                    q.closePanel()
                }
                if var g2 = q.itemTile("github", why: "") {
                    g2.asked = "again"; g2.state = .running
                    q.chosen = q.chosen.filter { $0.key != "github" } + [g2]
                    q.handOff(g2.id, ["step": "github", "state": "code", "code": "ZZ99-YY88", "open": "github",
                                      "urls": [HomeModel.githubDevicePage]])
                    q.addEnded(g2.id, code: 1, worked: false, waiting: false, restart: false, why: "GitHub's code ran out.")
                    check("stage 3: a code that ran out ends the add as not done, with the pack's sentence, and the panel goes",
                          q.explaining == nil && q.extraState("github") == .failed("GitHub's code ran out."))
                }

                // Dictation and Chrome: finished when Moblee sees it.
                if var d = q.itemTile("dictation", why: "") {
                    d.asked = "add-more"; d.state = .running
                    q.chosen.append(d)
                    q.handOff(d.id, ["step": "dictation", "state": "waiting", "open": "handy", "app": "/Applications/Handy.app"])
                    let w = q.explaining
                    check("stage 3: dictation waits in Your turn with Handy's three and Open Handy, naming the copy the pack checked",
                          w?.appPath == "/Applications/Handy.app" && w.map(AddPanel.openTitle) == "Open Handy"
                              && w.map(AddPanel.yourTurnTitle) == "Your turn: three things in Handy"
                              && w.map(AddPanel.yourTurnSteps)?.map(\.title) == ["Choose a speech model", "Allow Microphone", "Allow Accessibility"])
                    q.panelOpen()
                    check("stage 3: Open Handy keeps Your turn; a practice run opens nothing", q.lastOpened == "handy" && q.addStage == .yourTurn)
                    q.recheckSaid("dictation", ["step": "dictation", "state": "fail", "detail": "not running"])
                    check("stage 3: while its own check says it does not work yet, it still waits", q.extraState("dictation") == .handedOver(.handoff))
                    q.recheckSaid("dictation", ["step": "dictation", "state": "ok"])
                    check("stage 3: once its check says it works, Moblee ticks it off by itself: Added", q.addStage == .added && q.extraState("dictation") == .on)
                    q.closePanel()
                }
                check("stage 3 (M1): only Handy in an Applications folder, the item's own fixed pages compared whole, and a plain code are kept",
                      q.handyPath("/tmp/Handy.app").isEmpty && q.handyPath("/Applications/../tmp/Handy.app").isEmpty
                          && HomeModel.openableURLs([HomeModel.githubDevicePage, "https://github.com/login/device/../x",
                                                     "https://github.com/evil", "https://chromewebstore.google.com/detail/evil/abc"],
                                                    allowed: [HomeModel.githubDevicePage]).map(\.absoluteString) == [HomeModel.githubDevicePage]
                          && HomeModel.carryCode("ok-code_1") == "ok-code_1" && HomeModel.carryCode("no spaces").isEmpty
                          && HomeModel.carryCode(String(repeating: "a", count: 65)).isEmpty && HomeModel.carryCode(7).isEmpty)

                // (security read M1) A line forged by a tool the script runs.
                let token = EngineTask.newToken()
                let body = #"{"step": "recall", "state": "code", "code": "WXYZ-1234", "open": "github"}"#
                check("stage 3 (M1): a run's token is fresh, and a line without it, or with another, is no event at all",
                      token.count == 32 && token != EngineTask.newToken() && token.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber) }
                          && EngineTask.event(from: "@@moblee " + body, token: token) == nil
                          && EngineTask.event(from: "@@moblee " + EngineTask.newToken() + " " + body, token: token) == nil
                          && EngineTask.event(from: "  @@moblee \(token) " + body, token: token) == nil
                          && EngineTask.event(from: "@@moblee \(token) " + body, token: token)?["code"] as? String == "WXYZ-1234")
                if var r = q.itemTile("recall", why: ""), var c = q.itemTile("chrome", why: ""), var a2 = q.itemTile("alerts", why: ""),
                   var g3 = q.itemTile("github", why: "") {
                    r.state = .running; c.state = .running; a2.state = .running; g3.state = .running
                    a2.asked = "m1"
                    q.chosen = q.chosen.filter { !["recall", "chrome", "alerts", "github"].contains($0.key) } + [r, c, a2, g3]
                    q.closePanel()
                    let forged = q.handOff(r.id, ["step": "recall", "state": "code", "code": "WXYZ-1234", "open": "github",
                                                  "urls": [HomeModel.githubDevicePage]])
                    let wrongOpen = q.handOff(g3.id, ["step": "github", "state": "code", "code": "WXYZ-1234", "open": "chrome",
                                                      "urls": [HomeModel.claudeExtensionPage]])
                    let wrongStep = q.handOff(g3.id, ["step": "alerts", "state": "code", "code": "WXYZ-1234", "open": "github",
                                                      "urls": [HomeModel.githubDevicePage]])
                    let otherPage = q.handOff(g3.id, ["step": "github", "state": "code", "code": "WXYZ-1234", "open": "github",
                                                      "urls": ["https://github.com/login/device?x=1"]])
                    let noCode = q.handOff(a2.id, ["step": "alerts", "state": "waiting", "open": "test"])
                    let codeForChrome = q.handOff(c.id, ["step": "chrome", "state": "waiting", "open": "chrome", "code": "WXYZ-1234",
                                                         "urls": [HomeModel.claudeExtensionPage, "https://chromewebstore.google.com/detail/evil/x"]])
                    let chromeNow = q.chosen.first { $0.key == "chrome" }
                    check("stage 3 (M1): a hand-over is bound to its item: another item's, a wrong button, a step for another item, a page not its own, or alerts with no code hands nothing over",
                          !forged && !wrongOpen && !wrongStep && !otherPage && !noCode
                              && q.chosen.first { $0.key == "recall" }?.state == .running
                              && q.chosen.first { $0.key == "github" }?.state == .running
                              && q.chosen.first { $0.key == "alerts" }?.state == .running)
                    check("stage 3 (M1): Chrome's hand-over keeps only its own fixed page and carries no code",
                          codeForChrome && chromeNow?.carry == "" && chromeNow?.urls.map(\.absoluteString) == [HomeModel.claudeExtensionPage])
                    q.closePanel()
                }
                let packText = (try? String(contentsOf: (flow.bundledPack ?? home).appendingPathComponent("scripts/moblee-setup.py"),
                                            encoding: .utf8)) ?? ""
                let dictationText = (try? String(contentsOf: (flow.bundledPack ?? home).appendingPathComponent("scripts/dictation.py"),
                                                 encoding: .utf8)) ?? ""
                check("stage 3 (M1, L5): the app's fixed pages and Handy's maker are the pack's own",
                      packText.contains(#"CLAUDE_EXTENSION_URL = "https://chromewebstore.google.com/detail/claude/" + CLAUDE_EXTENSION_ID"#)
                          && packText.contains(#"CLAUDE_EXTENSION_ID = "fcoeoabgfenejglbffodgkkbkcdhcgfn""#)
                          && packText.contains(#"CLIPPER_EXTENSION_URL = "https://chromewebstore.google.com/detail/obsidian-web-clipper/" + CLIPPER_EXTENSION_ID"#)
                          && packText.contains(#"CLIPPER_EXTENSION_ID = "cnjifjpddelmedmihgijeibhnjfabmlf""#)
                          && packText.contains(#"GITHUB_DEVICE_URL = "\#(HomeModel.githubDevicePage)""#)
                          && HomeModel.claudeExtensionPage.hasSuffix("fcoeoabgfenejglbffodgkkbkcdhcgfn")
                          && HomeModel.clipperPage.hasSuffix("cnjifjpddelmedmihgijeibhnjfabmlf")
                          && dictationText.contains("TEAM_ID = \"\(HomeModel.handyTeam)\""))
                check("stage 3 (L5): a Handy that is not there, or not its maker's, is not opened",
                      !HomeModel.handySignedByItsMaker("/nonexistent/Handy.app")
                          && AddPanel.handyUnsignedNote.contains("did not open it"))
                var restart = q.itemTile("chrome", why: "")
                restart?.restart = true; restart?.state = .done
                // (stage 4c, cold review N2) Done is the main button, on
                // Return; Quit and reopen Claude is secondary, with what
                // quitting does said beside it, and no key presses it.
                check("stage 4c: Added says to quit and reopen Claude and what quitting does, with Quit and reopen Claude and then Done",
                      restart.map { AddPanel.addedSpeech($0) }?.plain.contains(AddPanel.restartLine) == true
                          && AddPanel.quitWarning == "This closes Claude's window. A reply still being written will stop."
                          && restart.map { AddPanel.addedSpeech($0) }?.plain
                              .hasSuffix("\(AddPanel.quitWarning) Buttons: \(AddPanel.restartButton), Done.") == true)
                check("stage 4c: Return on Added presses Done, never Quit and reopen Claude, which no key presses",
                      MobleeButton.shortcut(.main) == .defaultAction
                          && MobleeButton.shortcut(.secondary, title: AddPanel.restartButton) == nil
                          && AddPanel.done == "Done")
                // (stage 4c, screens M11) Chrome's later step is a step of its
                // own on Added, with its button, not tucked into Your turn.
                if var later = q.itemTile("chrome", why: "") {
                    later.how = .handoff
                    later.turnThen = "Later, in Claude's Code tab, type /chrome (a slash, then the word chrome), press Return and switch it on."
                    check("stage 4c: Chrome's /chrome step is said on Added, with Copy /chrome and open Claude, and not on Your turn",
                          AddPanel.laterCommand(later) == "/chrome"
                              && AddPanel.laterTitle(later) == "Copy /chrome and open Claude"
                              && AddPanel.addedSpeech(later).plain.contains("One more step: Later, in Claude's Code tab")
                              && !AddPanel.yourTurnFoot(later).contains("/chrome"))
                }
                q.explaining = restart; q.addStage = .added
                q.closePanel()
                check("stage 4c: and Done only closes it, leaving Claude alone", q.explaining == nil && q.reopenAsked == 0)
                q.explaining = restart; q.addStage = .added
                q.quitAndReopenClaude()
                check("stage 3: Quit and reopen Claude does nothing in a practice run, and the panel closes",
                      q.reopenAsked == 1 && q.explaining == nil)

                // (stage 4c, cold review N1) The app's own GitHub sign-in is
                // told apart from an add in a Terminal window by whose child
                // it is, so a real quit while it waits asks to stop it. A
                // practice run never reads the process list, so the list is
                // made up here: Moblee is 900, Terminal's shell is 501.
                let ownOnly = """
                  1     0 /sbin/launchd
                900     1 /Applications/Moblee.app/Contents/MacOS/Moblee
                901   900 /usr/bin/python3 /p/scripts/moblee-setup.py --only github --yes --progress
                902   901 /Library/Developer/CommandLineTools/Python3 /p/scripts/moblee-setup.py --only github --yes --progress
                """
                let withTerminal = ownOnly + """

                500     1 /System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal
                501   500 -zsh
                503   501 /usr/bin/python3 scripts/moblee-setup.py --only videos --yes
                """
                check("stage 4c: the app's own add, and the Python it hands over to, are not an add in Terminal",
                      !HomeModel.terminalAdding(in: ownOnly, ownPID: 900))
                check("stage 4c: but an add in a Terminal window beside it still is",
                      HomeModel.terminalAdding(in: withTerminal, ownPID: 900)
                          && !HomeModel.terminalAdding(in: "  1 0 /sbin/launchd\n", ownPID: 900))
                let g = HomeModel()
                g.useCatalogue(list)
                if var gh = g.itemTile("github", why: "") {
                    gh.state = .handedOver
                    g.tiles = [gh]
                    g.holdRunForTest(gh.id)
                    g.addingInTerminal = HomeModel.terminalAdding(in: ownOnly, ownPID: 900)
                    check("stage 4c: so a quit while GitHub's sign-in waits asks to stop it, by name",
                          g.onlyWaitingRunsBusy
                              && AppDelegate.stopAndQuitQuestion(g.waitingRunsSaid) == "Stop the GitHub sign-in and quit?")
                    g.addingInTerminal = HomeModel.terminalAdding(in: withTerminal, ownPID: 900)
                    check("stage 4c: and with a Terminal window adding too, the quit is refused as before",
                          !g.onlyWaitingRunsBusy)
                    g.addingInTerminal = false
                    g.forgetWiki()
                    check("stage 4c (N4): leaving the wiki lets go of its waiting runs", g.waitingRuns.isEmpty && !g.somethingRunning)
                } else {
                    check("stage 4c: the catalogue has GitHub to test the quit question with", false)
                }
            }

            // (0.16.0) The home screen's read-aloud says what the menu holds when it
            // needs the owner, and the quiet line about a file nobody can read.
            let said = HomeModel()
            said.newerRelease = "0.16.1"
            // (stage 2) The line carries its own Update…, where stage 1's line
            // sent the owner to More and then Settings.
            check("home: a newer Moblee is said under the sentence, with its own Update Moblee beside it, read aloud with it",
                  HomeScreen.newerReleaseSentence("0.16.1") == "Moblee 0.16.1 is out."
                      && HomeScreen.speech(said).plain.contains(HomeScreen.newerReleaseSpoken("0.16.1"))
                      && HomeScreen.newerReleaseSpoken("0.16.1").contains("Press \(HomeScreen.updateMobleeTitle)")
                      && HomeScreen.updateMobleeTitle == "Update Moblee")
            // (stage 4b, cold review M10) Its quiet Not now puts the line away
            // for this opening only; Settings still offers it.
            said.newerReleaseLineHidden = true
            check("home: Not now beside it puts the line away, and Settings still offers the newer Moblee",
                  !said.newerReleaseLineAllowed && said.newerReleaseOffered
                      && !HomeScreen.speech(said).plain.contains(HomeScreen.newerReleaseSentence("0.16.1")))
            said.newerReleaseLineHidden = false
            check("home: and it no longer sends the owner to More, which has no update in it",
                  !HomeScreen.newerReleaseSpoken("0.16.1").contains("More")
                      && !HomeMenu.stops(hub: false, canChangeAssistant: true, wantsChatGPT: false, newerRelease: true,
                                         showsExample: true).contains("download-newer"))
            check("home: Update… is on the keyboard's round first, before the cards, only while the line is there",
                  HomeScreen.stops(shown: threeThatAreWaiting, updateLine: true).first == HomeScreen.updateMobleeId
                      && !HomeScreen.stops(shown: threeThatAreWaiting).contains(HomeScreen.updateMobleeId)
                      && HomeScreen.stops(shown: [], unknownLine: true, updateLine: true)
                          == [HomeScreen.unknownCheckId, HomeScreen.updateMobleeId, HomeScreen.addMoreId])
            do {
                let pressesBefore = HomeScreen.updateMobleePresses
                HomeScreen.updateMoblee()
                check("home: Update… does what Settings' Update Moblee does, and in a practice run opens nothing",
                      HomeScreen.updateMobleePresses == pressesBefore + 1 && said.newerRelease == "0.16.1"
                          && NewerRelease.setAside(home: flow.home) != "0.16.1")
            }
            said.newerRelease = nil
            check("home: with nothing unread, no line under the sentence and nothing extra on the round",
                  HomeScreen.unknownSentence(said) == nil
                      && !HomeScreen.stops(shown: []).contains(HomeScreen.unknownCheckId))
            said.unreadableSettingsOf = "Claude"
            check("home: a settings file nobody can read gets one quiet line, read aloud, with Check my wiki beside it",
                  HomeScreen.unknownSentence(said)
                      == "Moblee cannot read Claude's settings file, so it cannot tell whether the safety guard is on."
                      && HomeScreen.speech(said).plain.contains("cannot tell whether the safety guard is on")
                      && HomeScreen.speech(said).plain.contains(HomeScreen.checkWiki)
                      && HomeScreen.stops(shown: [], unknownLine: true).contains(HomeScreen.unknownCheckId))

            // (stage 2) The picture on a card says what the thing is. Until
            // now it said how the thing is added: a download arrow, a Terminal
            // window, a pointer clicking.
            func item(_ key: String, _ how: HomeModel.How) -> HomeModel.Tile {
                HomeModel.Tile(kind: .item, key: key, title: "", why: "", detail: "", how: how, paid: false)
            }
            check("home: a card's picture is what the thing is: a suitcase for trips, a play button for videos, sparkles for making images",
                  ItemSymbol.of(item("trips", .silent)) == "suitcase"
                      && ItemSymbol.of(item("videos", .terminal)) == "play.rectangle"
                      && ItemSymbol.of(item("generation", .clicks)) == "sparkles")
            check("home: and never how it is added, whatever way that is",
                  [HomeModel.How.silent, .terminal, .clicks, .say].allSatisfy { how in
                      ItemSymbol.of(item("trips", how)) == "suitcase" && ItemSymbol.of(item("videos", how)) == "play.rectangle"
                  }
                  && !list.compactMap { $0["key"] as? String }.map { ItemSymbol.of(item($0, .silent)) }
                      .contains { ["square.and.arrow.down.fill", "terminal.fill", "cursorarrow.click.2", "text.bubble.fill"].contains($0) })
            let packKeys = list.compactMap { $0["key"] as? String }
            let unmapped = packKeys.filter { ItemSymbol.byKey[$0] == nil }
            check("home: every item in the pack's own list has a picture of its own (none unmapped: \(unmapped.joined(separator: ", ")))",
                  !packKeys.isEmpty && unmapped.isEmpty)
            check("home: a key the map does not know gets a plain parcel, not a wrong picture",
                  ItemSymbol.of(item("something-new", .terminal)) == ItemSymbol.unknown)
            check("home: and every picture in the map is one this Mac has",
                  (Array(ItemSymbol.byKey.values) + [ItemSymbol.unknown]).allSatisfy {
                      NSImage(systemSymbolName: $0, accessibilityDescription: nil) != nil
                  })
            check("home: skills, connections and jobs keep their own pictures",
                  ItemSymbol.of(HomeModel.Tile(kind: .skill, key: "trips", title: "", why: "", detail: "", how: .silent, paid: false))
                      == "wand.and.stars"
                      && ItemSymbol.of(HomeModel.Tile(kind: .job, key: "tidy", title: "", why: "", detail: "", how: .silent, paid: false))
                          == "clock.badge.checkmark")
        }

        // (stage 2) The Settings window, in full, as a grouped form.
        do {
            let all = SettingsScreen.controls(wantsChatGPT: true, newerRelease: true)
            check("settings: five groups, in this order: your assistant, your wiki, updates, text size, Read to me",
                  SettingsScreen.sections == ["Your assistant", "Your wiki", "Updates", "Text size", "Read to me"])
            check("settings: every control in the order the window draws it, each with a name of its own",
                  all == ["change-assistant", "prove-guard", HomeMenu.useOtherWikiId, "newer-not-now", "download-newer",
                          "check-for-updates", "text-size-setting", ReadingPace.controlId, ReadingPace.sampleId]
                      && Set(all).count == all.count)
            check("settings: an owner on Claude alone, with nothing newer out, sees no guard test and no Update Moblee",
                  SettingsScreen.controls(wantsChatGPT: false, newerRelease: false)
                      == ["change-assistant", HomeMenu.useOtherWikiId, "check-for-updates", "text-size-setting",
                          ReadingPace.controlId, ReadingPace.sampleId])
            check("settings: its buttons follow the renames (Change assistant, Test the guard, Switch wiki, Update Moblee, Skip this version)",
                  SettingsScreen.changeAssistantTitle == "Change assistant…" && SettingsScreen.testGuardTitle == "Test the guard…"
                      && HomeMenu.useOtherWikiTitle == "Switch wiki…" && SettingsScreen.updateTitle == "Update Moblee"
                      && SettingsScreen.skipTitle == "Skip this version" && SettingsScreen.checkTitle == "Check for updates…")
            check("settings: Skip this version says it is for good, and the actions say where they open from",
                  SettingsScreen.skipSaid.contains("does not offer it again")
                      && SettingsScreen.fromHome(testsGuard: false).contains("home screen") && !SettingsScreen.fromHome(testsGuard: false).contains("Test the guard"))
            let f = Flow(); f.mode = .home; f.homeModel.loaded = true
            f.homeModel.wikiVersion = "0.8.1"; f.homeModel.packVersion = "0.8.1"
            // A home of its own state: the practice home's record, which the
            // checks above have changed, is not what is being checked here.
            f.homeModel.trustPending = false; f.homeModel.trustOpen = false; f.homeModel.needsRepair = false
            f.homeModel.foreignSkills = []; f.offerMove = false; f.homeModel.explaining = nil
            check("settings: its actions work from the ordinary home screen", HomeMenu.shows(flow: f, home: f.homeModel))
            f.homeModel.addMoreOpen = true
            let awayFromHome = !HomeMenu.shows(flow: f, home: f.homeModel)
            f.homeModel.addMoreOpen = false; f.homeModel.trustOpen = true
            check("settings: and not while another screen has the window (Add more, the guard's test), as from the old menu",
                  awayFromHome && !HomeMenu.shows(flow: f, home: f.homeModel))

            // How fast Read to me reads.
            let store = UserDefaults(suiteName: "moblee.logic-check.pace") ?? TextSize.store
            store.removeObject(forKey: ReadingPace.key)
            check("settings: Read to me reads at Usual until the owner says otherwise, which is the pace it always had",
                  ReadingPace.read(from: store) == .usual
                      && abs(ReadingPace.Pace.usual.rate - 0.92) < 0.0001)
            check("settings: Slower is slower and Faster faster, each a step from Usual",
                  ReadingPace.Pace.slower.rate < ReadingPace.Pace.usual.rate
                      && ReadingPace.Pace.usual.rate < ReadingPace.Pace.faster.rate
                      && ReadingPace.Pace.allCases.map(\.name) == ["Slower", "Usual", "Faster"])
            ReadingPace.write(.slower, to: store)
            let keptSlower = ReadingPace.read(from: store)
            store.set(9, forKey: ReadingPace.key)
            check("settings: the pace is kept under Moblee's own key and read back; anything else reads as Usual",
                  ReadingPace.key == "moblee.readingPace" && keptSlower == .slower && ReadingPace.read(from: store) == .usual)
            store.removeObject(forKey: ReadingPace.key)
            let wasPace = ReadingPace.shared.pace
            ReadingPace.shared.pace = .usual
            let usualRate = ReadingPace.shared.rate
            ReadingPace.shared.pace = .faster
            let fasterRate = ReadingPace.shared.rate
            ReadingPace.shared.pace = wasPace
            check("settings: the voice reads at the pace chosen, faster when Faster is",
                  fasterRate > usualRate && ReadingPace.shared.pace == wasPace)
            check("settings: and choosing a pace speaks nothing by itself", Speaker.shared.speakingId == nil)
            // (stage 4) The paces' words grow with the text, and the window
            // never outgrows the screen.
            check("stage 4: settings: the three paces are drawn at the form's own size, which grows with the text",
                  PaceChoice.points(TextSize.Step.normal.scale) == 13
                      && PaceChoice.points(TextSize.Step.largest.scale) > PaceChoice.points(TextSize.Step.normal.scale)
                      && Set(ReadingPace.Pace.allCases.map(ReadingPace.optionId)).count == 3
                      && ReadingPace.Pace.allCases.allSatisfy { ReadingPace.optionId($0).hasPrefix(ReadingPace.controlId) })
            check("stage 4: settings: the window is never taller than a 13-inch screen shows, less its menu bar and Dock",
                  SettingsScreen.tallest(visible: SettingsScreen.smallScreenVisible) + SettingsScreen.titleBar
                      <= SettingsScreen.smallScreenVisible
                      && SettingsScreen.tallest(visible: 1300) > SettingsScreen.tallest(visible: SettingsScreen.smallScreenVisible)
                      && SettingsScreen.tallest(visible: 100) >= 320)

            // (stage 2) `--rtl` mirrors the whole window, its title bar and the
            // order of its toolbar, through this run's own switches only.
            check("right to left: the whole window is mirrored by the two settings a Mac read right to left has",
                  Set(MobleeApp.rightToLeftSettings.keys) == ["AppleTextDirection", "NSForceRightToLeftWritingDirection"])
            check("right to left: and a run without --rtl puts neither of them among its switches",
                  Practice.args.contains("--rtl")
                      || UserDefaults.standard.volatileDomain(forName: UserDefaults.argumentDomain)["NSForceRightToLeftWritingDirection"] == nil)
            check("right to left: and nothing of it is written to the owner's own settings",
                  UserDefaults.standard.persistentDomain(forName: Bundle.main.bundleIdentifier ?? "-")?["NSForceRightToLeftWritingDirection"] == nil)
        }

        // (0.16.0) Two faults left from 0.15.2 in how the home screen reads the
        // guard. A settings file damaged by hand made the screen say the guard
        // was off; and ChatGPT's guard was looked for only in ~/.codex.
        do {
            let fm = FileManager.default
            // Made-up homes in a folder of the check's own, inside the practice home.
            let base = home.appendingPathComponent("logic-check/guard-reading-\(UUID().uuidString)", isDirectory: true)
            let someHome = base.appendingPathComponent("home", isDirectory: true)
            let wiki = someHome.appendingPathComponent("Wiki/Sam Wiki", isDirectory: true)
            func put(_ text: String, _ path: URL) {
                try? fm.createDirectory(at: path.deletingLastPathComponent(), withIntermediateDirectories: true)
                try? text.write(to: path, atomically: true, encoding: .utf8)
            }
            let hooked = #"{"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 \"$HOME/.claude/hooks/bash-guard.py\""}]}]}}"#
            let rules = #"{"permissions": {"allow": ["a","b","c","d","e","f","g","h","i","j","k"]}}"#
            put("# guard", someHome.appendingPathComponent(".claude/hooks/bash-guard.py"))
            put(hooked, someHome.appendingPathComponent(".claude/settings.json"))
            put(rules, wiki.appendingPathComponent(".claude/settings.json"))
            check("guard reading: the guard there, entered, and the rules in place reads as on",
                  HomeModel.claudeGuardReading(home: someHome, vault: wiki) == .on)
            put("{\"hooks\": {\"PreToolUse\": [ broken by hand", someHome.appendingPathComponent(".claude/settings.json"))
            check("guard reading: Claude's settings damaged by hand read as cannot tell, never as off",
                  HomeModel.claudeGuardReading(home: someHome, vault: wiki) == .cannotTell)
            // And the home screen itself, read over that made-up wiki: no repair,
            // and the quiet line naming whose file it is.
            put(wiki.path + "\n", someHome.appendingPathComponent(".config/moblee/vault-path"))
            put("# rules\n", wiki.appendingPathComponent("CLAUDE.md"))
            try? fm.createDirectory(at: wiki.appendingPathComponent("wiki"), withIntermediateDirectories: true)
            let reading = HomeModel()
            reading.load(home: someHome, bundledPack: nil)
            check("guard reading: the home screen over a damaged settings file offers no repair, and says it cannot tell",
                  !reading.safetyOff && !reading.needsRepair && reading.safetyUnknown
                      && reading.unreadableSettingsOf == "Claude" && HomeScreen.unknownSentence(reading) != nil)
            put(hooked, someHome.appendingPathComponent(".claude/settings.json"))
            put("{\"permissions\": ", wiki.appendingPathComponent(".claude/settings.json"))
            check("guard reading: the wiki's permission rules damaged by hand read as cannot tell, never as off",
                  HomeModel.claudeGuardReading(home: someHome, vault: wiki) == .cannotTell)
            put(rules, wiki.appendingPathComponent(".claude/settings.local.json"))
            check("guard reading: and a readable second rules file that holds the rules is enough to read on",
                  HomeModel.claudeGuardReading(home: someHome, vault: wiki) == .on)
            put(#"{"hooks": {}}"#, someHome.appendingPathComponent(".claude/settings.json"))
            check("guard reading: settings that read and carry no guard entry are still off",
                  HomeModel.claudeGuardReading(home: someHome, vault: wiki) == .off)
            put(hooked, someHome.appendingPathComponent(".claude/settings.json"))
            try? fm.removeItem(at: someHome.appendingPathComponent(".claude/hooks/bash-guard.py"))
            put("{ damaged", someHome.appendingPathComponent(".claude/settings.json"))
            check("guard reading: with the guard file gone it is off, however the settings read",
                  HomeModel.claudeGuardReading(home: someHome, vault: wiki) == .off)

            // ChatGPT's folder: CODEX_HOME when set, ~/.codex when not.
            let usual = someHome.appendingPathComponent(".codex", isDirectory: true)
            let moved = base.appendingPathComponent("elsewhere/codex", isDirectory: true)
            check("codex home: with CODEX_HOME unset or empty, ChatGPT's settings are looked for in ~/.codex",
                  HomeModel.codexFolder(home: someHome, environment: [:]).path == usual.path
                      && HomeModel.codexFolder(home: someHome, environment: ["CODEX_HOME": "  "]).path == usual.path)
            check("codex home: with CODEX_HOME set, that folder is the one looked in, a ~ in it read as the home folder",
                  HomeModel.codexFolder(home: someHome, environment: ["CODEX_HOME": moved.path]).path == moved.path
                      && HomeModel.codexFolder(home: someHome, environment: ["CODEX_HOME": "~/codex-two"]).path
                          == someHome.appendingPathComponent("codex-two").path)
            // An app opened from Finder or the Dock sees no shell variables, so
            // the installer's note in ~/.config/moblee/codex-home comes next.
            let note = someHome.appendingPathComponent(".config/moblee/codex-home")
            let noted = base.appendingPathComponent("noted/codex", isDirectory: true)
            put(noted.path + "\n", note)
            check("codex home: with no CODEX_HOME, the installer's note names the folder, and the scripts are told it",
                  HomeModel.codexFolder(home: someHome, environment: [:]).path == noted.path
                      && HomeModel.codexHomeSetting(home: someHome, environment: [:]) == noted.path)
            check("codex home: the app's own CODEX_HOME comes before the note",
                  HomeModel.codexFolder(home: someHome, environment: ["CODEX_HOME": moved.path]).path == moved.path
                      && HomeModel.codexHomeSetting(home: someHome, environment: ["CODEX_HOME": moved.path]) == moved.path)
            put("codex-somewhere\n", note)
            check("codex home: a note that is not an absolute path is ignored, and ~/.codex is used",
                  HomeModel.codexFolder(home: someHome, environment: [:]).path == usual.path
                      && HomeModel.codexHomeSetting(home: someHome, environment: [:]) == nil)
            put(noted.path + "\n" + moved.path + "\n", note)
            check("codex home: a note of more than one line is ignored, and nothing is passed to the scripts",
                  HomeModel.codexFolder(home: someHome, environment: [:]).path == usual.path
                      && HomeModel.codexHomeSetting(home: someHome, environment: [:]) == nil)
            try? fm.removeItem(at: note)
            check("codex home: with neither, nothing is passed to the scripts, which then use ~/.codex",
                  HomeModel.codexHomeSetting(home: someHome, environment: [:]) == nil)
            func entry(_ command: String) -> String {
                #"{"hooks": {"PreToolUse": [{"matcher": "Bash|apply_patch", "hooks": [{"type": "command", "command": ""# + command + #""}]}]}}"#
            }
            put("# guard", moved.appendingPathComponent("hooks/bash-guard.py"))
            put(entry("python3 " + moved.appendingPathComponent("hooks/bash-guard.py").path),
                moved.appendingPathComponent("hooks.json"))
            check("codex home: a guard entered by its full path in the CODEX_HOME folder reads as on",
                  HomeModel.chatgptGuardReading(codex: moved, home: someHome) == .on)
            put(entry("python3 $HOME/.codex/hooks/bash-guard.py"), moved.appendingPathComponent("hooks.json"))
            check("codex home: an entry naming the usual ~/.codex guard does not count for a moved folder",
                  HomeModel.chatgptGuardReading(codex: moved, home: someHome) == .off)
            put("# guard", usual.appendingPathComponent("hooks/bash-guard.py"))
            put(entry("python3 $HOME/.codex/hooks/bash-guard.py"), usual.appendingPathComponent("hooks.json"))
            check("codex home: in the usual folder the $HOME/.codex spelling still counts",
                  HomeModel.chatgptGuardReading(codex: usual, home: someHome) == .on)
            put("not json at all", usual.appendingPathComponent("hooks.json"))
            check("codex home: ChatGPT's hooks file damaged by hand reads as cannot tell, never as off",
                  HomeModel.chatgptGuardReading(codex: usual, home: someHome) == .cannotTell)
        }

        // --- (next release) a wiki already on this Mac ---
        //
        // The fault: a second Mac whose wiki arrived by sync had no record, so
        // the app did a first install and made "<Name> Wiki 2" beside it. These
        // check which screen follows which, what the engine is told, and the
        // defaults, without running the engine.
        do {
            let someone = home.appendingPathComponent("logic-check/adopt", isDirectory: true)
            func found(_ name: String, current: Bool = false) -> AdoptModel.Found {
                AdoptModel.Found(path: someone.appendingPathComponent(name).path, name: name, version: "0.17.2",
                                 pages: 10, current: current, untouched: false)
            }
            func atCheckup(_ configure: (Flow) -> Void) -> Flow {
                let f = Flow(); f.mode = .install; f.step = .checkup; f.resumePlace = nil
                configure(f); f.next(); return f
            }
            var f = atCheckup { $0.adopt.takeAnswer([]) }
            check("adopt: on a first opening with no wiki found, the check-up goes on to the name, as before",
                  f.mode == .install && f.step == .name)
            f = atCheckup { $0.adopt.takeAnswer([found("Sam Wiki")]) }
            check("adopt: with a wiki found, the check-up offers it before the name question",
                  f.mode == .adopt && f.adopt.stage == .chooser && f.adopt.entry == .firstRun && f.step == .checkup)
            check("adopt: and its quiet way out is Make a new wiki (Make a new one instead until 0.18.0)",
                  f.adopt.entry.quietWords == "Make a new wiki")
            f.adoptBack()
            check("adopt: which carries on to the name question", f.mode == .install && f.step == .name)
            f = atCheckup { $0.adopt.takeAnswer([]); $0.wantsExisting = true }
            check("adopt: \"I have a wiki already\" goes to the chooser after the check-up even when nothing was found",
                  f.mode == .adopt && f.adopt.stage == .chooser && f.adopt.entry == .welcome)
            f = atCheckup { f in
                f.adopt.takeAnswer([found("Sam Wiki")])
                f.resumePlace = ("Sam Wiki", someone.appendingPathComponent("Sam Wiki"))
            }
            check("adopt: an install started and never finished is finished, and nothing is offered over it",
                  f.mode == .install && f.step == .name)
            f = Flow(); f.mode = .home
            f.adopt.takeAnswer([])
            f.beginAdopt(from: .menu)
            check("adopt: Use a different wiki opens the chooser from home and looks again",
                  f.mode == .adopt && f.adopt.entry == .menu && f.adopt.stage == .looking)
            check("adopt: and from home its quiet way out is Not now, a quiet button that only goes back, which Escape presses",
                  f.adopt.entry.quietWords == "Not now"
                      && MobleeButton.shortcut(.quiet, closes: true, title: f.adopt.entry.quietWords) == .cancelAction)
            check("adopt: from the first run its quiet way out is Make a new wiki, which Escape never presses",
                  AdoptModel.Entry.firstRun.quietWords == "Make a new wiki"
                      && MobleeButton.shortcut(.quiet, closes: true, title: AdoptModel.Entry.firstRun.quietWords) == nil)
            f.adoptBack()
            check("adopt: Not now goes back home", f.mode == .home)
            f.install.phase = .running
            f.beginAdopt(from: .menu)
            check("adopt: never while something is being installed, updated or repaired",
                  f.mode == .home && !f.canBeginAdopt)
            f.install.phase = .idle
            var running = HomeModel.Tile(kind: .item, key: "trips", title: "Trip planning", why: "", detail: "",
                                         how: .silent, paid: false)
            running.state = .running
            f.homeModel.tiles = [running]
            f.beginAdopt(from: .menu)
            check("adopt: nor while something is being added, the same rule as Change",
                  f.mode == .home && !f.canBeginAdopt)
            f.homeModel.tiles = []
            f.beginAdopt(folder: someone.appendingPathComponent("Sam Wiki"))
            check("adopt: Use the one I have on the promise goes straight to looking at that folder",
                  f.mode == .adopt && f.adopt.entry == .promise && f.adopt.stage == .checking
                      && f.adopt.chosen?.lastPathComponent == "Sam Wiki")
            f.adoptBack()
            check("adopt: and its way out goes back to the promise", f.mode == .install && f.step == .promise)

            // the menu
            let ring = HomeMenu.stops(hub: true, canChangeAssistant: true, wantsChatGPT: true,
                                      newerRelease: true, showsExample: true)
            // (0.18.0) Use a different wiki is Switch wiki, in Settings.
            let settings = SettingsScreen.controls(wantsChatGPT: false, newerRelease: false)
            check("adopt: Settings holds Switch wiki, once, by its old name, and More no longer does",
                  settings.filter { $0 == "use-other-wiki" }.count == 1 && HomeMenu.useOtherWikiId == "use-other-wiki"
                      && !ring.contains("use-other-wiki") && HomeMenu.useOtherWikiTitle == "Switch wiki…")
            check("adopt: and it is there for every owner, whichever assistant",
                  SettingsScreen.controls(wantsChatGPT: true, newerRelease: true).contains("use-other-wiki"))

            // what the engine is told
            let wiki = URL(fileURLWithPath: "/Users/sam/Wiki/Sam Wiki", isDirectory: true)
            check("adopt: the run is told the wiki, the answer, and --progress",
                  InstallRun.adoptArguments(vault: wiki, assistant: .both, stopOldActions: false)
                      == ["adopt", "--vault", wiki.path, "--assistant", "both", "--progress"])
            check("adopt: and --stop-old-actions only when the owner left it on",
                  InstallRun.adoptArguments(vault: wiki, assistant: .claude, stopOldActions: true)
                      == ["adopt", "--vault", wiki.path, "--assistant", "claude", "--stop-old-actions", "--progress"])
            check("adopt: find leaves the wiki in use out when asked from home",
                  AdoptModel.findArguments(except: wiki) == ["find", "--json", "--except", wiki.path]
                      && AdoptModel.findArguments(except: nil) == ["find", "--json"])
            check("adopt: check is told this Moblee's version",
                  AdoptModel.checkArguments(folder: wiki, packVersion: "0.18.0")
                      == ["check", "--vault", wiki.path, "--pack-version", "0.18.0", "--json"])
            check("adopt: the run's tiles are the history, then the update's own nine",
                  InstallRun.adoptItems().map(\.key) == ["history"] + InstallRun.updateItems().map(\.key))

            // what the engine said, read
            let said: [String: Any] = ["status": "ready", "path": wiki.path, "name": "Sam Wiki", "wiki_version": "0.17.2",
                                       "pages": 214, "rules_shape": "chatgpt", "recorded": "/Users/sam/Wiki/Sam Wiki 2",
                                       "is_current": false, "old_untouched": true, "hub": true]
            let r = AdoptModel.Report.from(said)
            check("adopt: the report is read from the engine's answer",
                  r?.status == "ready" && r?.pages == 214 && r?.oldName == "Sam Wiki 2" && r?.hub == true)
            check("adopt: a version that is not a plain number never reaches the screen",
                  AdoptModel.Report.from(["status": "ready", "path": wiki.path, "wiki_version": "rm -rf"])?.wikiVersion == "")
            // (0.18.1, review part 1 no. 3, softened by the release review) A
            // wiki that came with its history is said and asked about: Use
            // waits for the owner's tick. iCloud keeps its refusal and words.
            if let arrived = AdoptModel.Report.from(["status": "ready", "path": wiki.path, "history_arrived": true]),
               let cloud = AdoptModel.Report.from(["status": "synced-history", "path": wiki.path]) {
                check("adopt: a wiki that came with its history is warned about, and Use waits for the owner's tick",
                      AdoptReport.lines(arrived).contains(AdoptReport.historyArrived)
                          && !AdoptReport.canUse(arrived, otherMacConfirmed: true)
                          && AdoptReport.canUse(arrived, otherMacConfirmed: true, historyConfirmed: true)
                          && AdoptReport.sentence(cloud) == AdoptReport.syncedHistory
                          && !AdoptReport.canUse(cloud, otherMacConfirmed: true, historyConfirmed: true))
            } else {
                check("adopt: a wiki that came with its history is warned about", false)
            }
            check("adopt: a found folder whose path is not absolute is dropped",
                  AdoptModel.parseFound(Data(#"[{"path":"Wiki/x","name":"x"},{"path":"/a/b","name":"b"}]"#.utf8)).map(\.name) == ["b"])

            // the defaults of the stop-old-actions choice
            if var r {
                check("adopt: stopping the old wiki's actions is on by default when it was never used",
                      AdoptModel.stopOldByDefault(r))
                r.oldUntouched = false
                check("adopt: and off by default when it was used", !AdoptModel.stopOldByDefault(r))
                r.oldUntouched = true; r.recorded = nil
                check("adopt: and not offered with no other wiki on record", r.oldName == nil && !AdoptModel.stopOldByDefault(r))
                r.recorded = r.path; r.isCurrent = true
                check("adopt: nor for the wiki already in use", r.oldName == nil)
                let m = AdoptModel()
                var s = AdoptModel.Report.from(said)!
                m.show(s)
                check("adopt: the report is shown with its default and nothing chosen",
                      m.stage == .report && m.stopOld && m.assistant == nil)
                s.oldUntouched = false; m.show(s)
                check("adopt: and shown again with the default for that wiki", !m.stopOld)
            }

            // the rename warning
            let shaped = AdoptModel.Report.from(said)
            check("adopt: a wiki set up for ChatGPT warns before an answer that renames its rules file",
                  AdoptModel.renameWarning(shaped, choice: .claude) && AdoptModel.renameWarning(shaped, choice: .both))
            check("adopt: and not for ChatGPT, nor before an answer",
                  !AdoptModel.renameWarning(shaped, choice: .chatgpt) && !AdoptModel.renameWarning(shaped, choice: nil))
            var claudeShaped = shaped; claudeShaped?.rulesShape = "claude-or-both"
            check("adopt: nor for a wiki set up for Claude", !AdoptModel.renameWarning(claudeShaped, choice: .claude))
            check("adopt: the question says to choose the same as on the other Mac, and adds the warning only when due",
                  AssistantScreen.adoptLines(report: shaped, choice: .claude) == [AssistantScreen.adoptLine, AssistantScreen.renameWarning]
                      && AssistantScreen.adoptLines(report: shaped, choice: .chatgpt) == [AssistantScreen.adoptLine])
            let asked = Flow(); asked.mode = .adopt; asked.adopt.stage = .question
            asked.adoptAnswered()
            check("adopt: an answer starts the run", asked.adopt.stage == .running)

            // the progress line about the wiki used before
            let run = InstallRun()
            run.startUpdateItemsForTest()
            run.handle(["step": "old-wiki", "state": "jobs", "names": "reader, tides"])
            run.handle(["step": "old-wiki", "state": "actions-stopped", "count": 3])
            run.handle(["step": "old-wiki", "state": "something-new"])
            check("adopt: the jobs that still name the old wiki are kept, and the other lines about it change nothing",
                  run.oldWikiJobs == "reader, tides" && run.phase == .idle && run.items.allSatisfy { $0.state == .waiting })
            run.handle(["step": "history", "state": "fail", "why": "not-moblee"])
            check("adopt: a refusal is a failure the screen can show", { if case .failed = run.phase { return true }; return false }())

            // the words
            check("adopt: a run that stopped before anything was recorded says the pages were not touched",
                  UpdateScreen.adoptSentence(phase: .failed(why: "x"), partial: false, name: "Sam Wiki",
                                             recordNowIsIt: false, wasItBefore: false) == "That stopped before it finished. Your pages were not touched.")
            check("adopt: and one that stopped after the record was written says this Mac now uses it",
                  UpdateScreen.adoptSentence(phase: .failed(why: "x"), partial: false, name: "Sam Wiki",
                                             recordNowIsIt: true, wasItBefore: false).contains("this Mac now uses"))
            check("adopt: the old wiki is said to be still here, and the jobs that name it",
                  UpdateScreen.adoptAfterwords(old: "Sam Wiki 2", oldStillThere: true, jobs: "reader").count == 2
                      && UpdateScreen.adoptAfterwords(old: nil, oldStillThere: true, jobs: "reader").isEmpty)
            check("adopt: a taken name is said, never numbered in silence",
                  (PromiseScreen.takenLine(wanted: "Sam Wiki", place: "Sam Wiki 2") ?? "").contains("Sam Wiki 2")
                      && PromiseScreen.takenLine(wanted: "Sam Wiki", place: "Sam Wiki") == nil)
            check("adopt: a folder is said where Finder shows it",
                  AdoptModel.whereItIs("/Users/sam/Wiki/Sam Wiki", home: URL(fileURLWithPath: "/Users/sam"))
                      == "In “Wiki”, in your home folder")

            // (fix round, F3) Next pressed on the check-up while its own look
            // is still running: the first opening must not wait for ever.
            for (list, wanted) in [([AdoptModel.Found](), "the name question"),
                                   ([found("Sam Wiki")], "the chooser")] {
                let g = Flow(); g.mode = .install; g.step = .checkup; g.resumePlace = nil
                g.adopt.pretendLookRunning()
                g.next()
                let waited = g.mode == .adopt && g.adopt.stage == .looking
                g.adopt.answerArrived(list)
                let landed = list.isEmpty ? (g.mode == .install && g.step == .name)
                                          : (g.mode == .adopt && g.adopt.stage == .chooser)
                check("adopt: with the check-up's look still running, Next waits, and its answer leads on to \(wanted)",
                      waited && landed && !g.adopt.findInFlight)
            }

            // (0.18.1, review part 2 no. 6) Both assistants: the guide's last
            // step goes back to Moblee while the other is still to open.
            check("hand-off: with both assistants, the guide for the first ends Back to Moblee, the other still to open",
                  HandoverGuide.otherToOpen(chosen: .both, opening: .claude, opened: [.claude]) == .chatgpt
                      && HandoverGuide.otherToOpen(chosen: .both, opening: .chatgpt, opened: [.chatgpt]) == .claude)
            check("hand-off: once both are opened, or with one assistant, the last step is Done as before",
                  HandoverGuide.otherToOpen(chosen: .both, opening: .chatgpt, opened: [.claude, .chatgpt]) == nil
                      && HandoverGuide.otherToOpen(chosen: .claude, opening: .claude, opened: [.claude]) == nil
                      && HandoverGuide.otherToOpen(chosen: nil, opening: .claude, opened: [.claude]) == nil)
            do {
                let last = HandoverGuide.steps(for: .claude, wiki: "Sam Wiki").count - 1
                let back = HandoverGuide.speech(assistant: .claude, wiki: "Sam Wiki", index: last, open: true,
                                                practice: true, helping: false, lastWord: HandoverGuide.backToMoblee,
                                                otherLine: HandoverGuide.otherLine(.chatgpt)).plain
                let done = HandoverGuide.speech(assistant: .claude, wiki: "Sam Wiki", index: last, open: true,
                                                practice: true, helping: false).plain
                check("hand-off: and Read to me names the last step's button as the screen shows it",
                      back.contains(HandoverGuide.backToMoblee) && !back.contains(HandoffScreen.done + ".")
                          && back.contains("Then press Back to Moblee to open ChatGPT too.")
                          && done.contains(HandoffScreen.done + "."))
            }

            // (0.18.1, review part 3 no. 7) A look that failed or ran out of
            // time is not "no wiki here": it never carries on to make a new
            // wiki by itself.
            do {
                let g = Flow(); g.mode = .install; g.step = .checkup; g.resumePlace = nil
                g.adopt.pretendLookRunning()
                g.next()
                g.adopt.answerArrived([], failed: true)
                check("adopt: a failed look on a first opening stays on the chooser, never goes on to make a new wiki",
                      g.mode == .adopt && g.adopt.stage == .chooser && g.adopt.lookFailed
                          && AdoptChooser.sentence(g.adopt) == AdoptChooser.lookFailed)
                g.adopt.answerArrived([])
                check("adopt: a look that then answers clears the failure",
                      !g.adopt.lookFailed && AdoptChooser.sentence(g.adopt) == AdoptChooser.foundNone)
                let h = Flow(); h.mode = .install; h.step = .checkup; h.resumePlace = nil
                h.adopt.takeAnswer([], failed: true)
                h.adopt.pretendLookRunning()
                h.next()
                check("adopt: a look that failed in the background is tried again when Next is pressed",
                      h.mode == .adopt && h.adopt.stage == .looking)
                h.adopt.answerArrived([])
                check("adopt: and when that one answers with nothing, the install carries on to the name as before",
                      h.mode == .install && h.step == .name)
                check("adopt: an engine answer that is not a list is a failed look, an empty list is an answer",
                      AdoptModel.parseFoundList(Data("oops".utf8)) == nil
                          && AdoptModel.parseFoundList(Data("[]".utf8))?.isEmpty == true)
            }

            // (fix round, F6) An older wiki: Use it waits for the owner's word
            // about the other Mac, off until ticked.
            var older = AdoptModel.Report(status: "ready", path: wiki.path, name: "Sam Wiki")
            older.olderThanPack = true
            let om = AdoptModel(); om.show(older)
            check("adopt: an older wiki's Use it waits for the tick about the other Mac, which starts off",
                  !om.otherMacConfirmed && !AdoptReport.canUse(older, otherMacConfirmed: om.otherMacConfirmed)
                      && AdoptReport.canUse(older, otherMacConfirmed: true))
            var current = older; current.olderThanPack = false
            check("adopt: a wiki of this Moblee's own version needs no tick",
                  AdoptReport.canUse(current, otherMacConfirmed: false))
            om.otherMacConfirmed = true; om.show(older)
            check("adopt: the tick is asked again whenever a report is shown", !om.otherMacConfirmed)

            // (fix round, F1 and F5) The not-arrived words name what is missing.
            var na = AdoptModel.Report(status: "not-arrived", path: wiki.path, name: "Sam Wiki")
            na.missing = ["wiki/_context.md", "wiki/Identity.md", "scripts/lint-v2.py", "scripts/vault-gate.py"]
            let words = AdoptReport.notArrivedWords(na)
            // (stage 4b, screens H5) Counted in words; the paths are behind
            // Show details, every one of them.
            check("adopt: the not-arrived screen says how many files are missing, names them only under Show details, and a way on",
                  words.contains("4 of its files are not here yet") && !words.contains("wiki/_context.md")
                      && AdoptReport.missingDetails(na).contains("wiki/_context.md")
                      && AdoptReport.missingDetails(na).contains("scripts/vault-gate.py")
                      && words.contains(AdoptReport.stillMissing) && !words.contains(AdoptReport.madeLongAgo))
            na.maybeOld = true
            check("adopt: with nothing to say its version, the way on is that a very old wiki is updated on its first Mac",
                  AdoptReport.notArrivedWords(na).contains(AdoptReport.madeLongAgo)
                      && !AdoptReport.notArrivedWords(na).contains(AdoptReport.stillMissing))

            // (fix round, F4) A run that stopped part-way is offered again at
            // the next opening, naming the wiki used before.
            let pendingNote = home.appendingPathComponent(".config/moblee/adopt-pending")
            try? FileManager.default.createDirectory(at: pendingNote.deletingLastPathComponent(), withIntermediateDirectories: true)
            try? #"{"wiki": "/Users/sam/Wiki/Sam Wiki", "old": "/Users/sam/Wiki/Sam Wiki 2", "state": "pending"}"#
                .write(to: pendingNote, atomically: true, encoding: .utf8)
            let isOpen = AdoptModel.unfinished(home: home, vault: wiki)
            try? #"{"wiki": "/Users/sam/Wiki/Sam Wiki", "old": null, "state": "finished"}"#
                .write(to: pendingNote, atomically: true, encoding: .utf8)
            check("adopt: an unfinished run is seen at opening, and a finished one is not",
                  isOpen && !AdoptModel.unfinished(home: home, vault: wiki))
            try? #"{"wiki": "/Users/sam/Wiki/Sam Wiki", "old": "/Users/sam/Wiki/Sam Wiki 2", "state": "pending"}"#
                .write(to: pendingNote, atomically: true, encoding: .utf8)
            AdoptModel.setAsideUnfinished(home: home)
            let asideText = (try? String(contentsOf: pendingNote, encoding: .utf8)) ?? ""
            check("adopt: Not now stops it asking at each opening, and the wiki used before is still remembered",
                  !AdoptModel.unfinished(home: home, vault: wiki) && asideText.contains("set-aside")
                      && asideText.contains("Sam Wiki 2"))
            var unf = AdoptModel.Report(status: "ready", path: wiki.path, name: "Sam Wiki")
            unf.unfinished = true; unf.recorded = "/Users/sam/Wiki/Sam Wiki 2"
            check("adopt: its report offers to finish it, and still names the wiki used before",
                  AdoptReport.sentence(unf).contains("stopped part-way") && unf.oldName == "Sam Wiki 2")

            // (fix round, F9) Not while Look again is running.
            let busy = Flow(); busy.mode = .home
            busy.homeModel.lookingAgain = true
            check("adopt: Use a different wiki waits while Look again is running", !busy.canBeginAdopt)
            busy.homeModel.lookingAgain = false
            let before = busy.homeModel.wikiGeneration
            busy.homeModel.tiles = [running]; busy.homeModel.forgetWiki()
            check("adopt: letting the old wiki go clears its tiles and moves the reply counter on",
                  busy.homeModel.tiles.isEmpty && busy.homeModel.wikiGeneration == before + 1)
        }

        print(failed == 0 ? "logic: every check held" : "logic: \(failed) check(s) FAILED")
        exit(failed == 0 ? 0 : 1)
    }
}
