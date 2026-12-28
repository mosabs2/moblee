# Moblee

A starter pack for building your own LLM-managed personal knowledge wiki, following Andrej Karpathy's wiki pattern (April 2026).

Moblee works with Claude, with ChatGPT, or with both. You choose when you install, and can change later by running the updater with `--assistant`.

## What this is

Moblee is the scaffolding you need to start a Karpathy-style personal wiki on your own machine. The system is an Obsidian vault (your reading layer), a set of structured workflows for getting material into it (the ingest pipeline), and your assistant as the maintainer (the writing layer). You read; your assistant writes. You drop sources into an inbox, and your assistant reads them, updates the relevant pages, logs the change and commits to git. Over time the vault builds into an interlinked record of what you know, what you are working on, and how your thinking has changed.

The Karpathy pattern rests on four files, each with one job. `CLAUDE.md` is the schema (the rules your assistant follows; ChatGPT reads the same rules from a file named `AGENTS.md`). `wiki/Index.md` is the content catalogue (what pages exist). `wiki/_context.md` is the working state (active threads, open decisions). `wiki/log.md` is the chronology (an append-only audit trail). No file duplicates another. Moblee adds a fifth, `wiki/Identity.md`, which sets how your assistant works with you. The system is deliberately simple: plain markdown, no proprietary formats, no lock-in. If you stopped using an assistant tomorrow, you would still have a complete Obsidian vault.

The templates come with opinionated defaults (British English, paragraph-first prose, no em dashes, dated absolute references, structured ingest workflows), and you can keep, change or strip any of them. `CLAUDE.md` is the source of truth for your conventions; once it is installed in your vault, you own it.

**New in v0.18.4.** **Safer saving and updating.** A long save is left to finish, and Moblee no longer calls something saved when it is not: a folder with a history of its own, a page changed twice, or an update that could not be recorded. From this version on, an older Moblee on a second Mac stops before putting its older files over newer ones, so update the app on both Macs. An update that is cut off halfway does no harm, and your own unsaved work is never saved under Moblee's name. The delete guard closes more ways of losing a page, no longer stops some harmless tools, and when it does stop something, your assistant has a plain sentence to tell you so. There is nothing to switch on. Details in `CHANGELOG.md`.

**New in v0.18.3.** **Safety fixes, and a second copy of your wiki's history.** An owner who tests each release sent six findings on 0.18.2, and all six are fixed. The delete guard now refuses commands it cannot read, and several older gaps in it are closed. Moblee also keeps a copy of your wiki's history on this Mac, outside the wiki, and if the history is ever lost the app offers Put back. Things you open from your phone now need a key of their own, carried in their phone link. There is nothing to switch on. Details in `CHANGELOG.md`.

**New in v0.18.2.** **A job that stops now tells you.** When a scheduled job is paused because its program changed, or runs and fails, your Mac shows a notification, and your phone gets an alert too if you have set up alerts. Before, it showed only on the job's tile in Moblee, so a job could miss several nights unnoticed. After an update, anything that needs you now comes before the films. Also two safety fixes: the delete guard now protects a wiki on a case-sensitive drive, and the install diary no longer writes your home folder's name on Macs with a newer bash installed. There is nothing to switch on. Details in `CHANGELOG.md`.

**New in v0.18.1.** **Fixes to 0.18.0, and you can see when something is being added.** While anything is being added in Add more, a strip across the top of the window says what, with a bar that counts when you add several at once. Use my wiki no longer makes a second wiki when its search for yours fails, and warns before using a wiki that another sync tool (such as Syncthing or Dropbox) may be copying between Macs. With both assistants, the guide no longer closes Moblee before the second one is opened. Two adds at once no longer lose each other's result, and an update never starts while a file you dropped is still being copied in. There is nothing to switch on. Details in `CHANGELOG.md`.

**New in v0.18.0.** **A new Moblee app, and a way to use the wiki you already have.** The app now looks and works like a current Mac app (with the Mac's new glass look on macOS 26 and later; it still works on 14 and 15): one main button on each screen, Read to me and the text size at the top of every screen, and a Settings window. Many more extras add themselves with one press and no Terminal window, and when something needs you in another place (Handy, Chrome, GitHub's page, your phone's alerts), a "Your turn" panel says what to do there. On a second Mac, **Use my wiki** takes on the wiki that sync brought from your first Mac, where before the app made a new one (a wiki in iCloud Drive or another cloud-storage folder is not taken on, because those services copy its history between Macs, and two Macs saving into it damage it). Also a fix to the delete guard, so a block of text written into a command can no longer hide a step after it. There is nothing to switch on. Details in `CHANGELOG.md`.

**New in v0.17.1.** **A safety fix.** A job that asks Claude while you are away, and the dashboard's Ask box, were held inside your wiki (not fully, as it turned out: 0.17.2 closes the gap), and a job's phone alert only says where to look. There is nothing to switch on again; if the dashboard was open during the update, close it and open it again. Details in `CHANGELOG.md`.

**New in v0.17.0.** **Safer, and a tutor.** Claude now asks before the usual ways of sending anything off your Mac, before installing software and before reading a saved password; Moblee's own background code lives outside your wiki and is checked before it runs; and the Hub changes only when you say yes. Say "show me what it can do" or "I've got an idea" and your assistant builds it with you, one explained step at a time. Also new in Add more: dictation with Handy, and a sidebar that sorts itself. Details in `CHANGELOG.md`.

**New in v0.16.1.** Your dashboard shows every thread, open decision and watch-list item, however your wiki writes them, and the app no longer carries leftover folder names from the computer it was built on (nothing of yours). Details in `CHANGELOG.md`.

**New in v0.16.0.** **A calmer app and a first week that shows you around.** The home screen has one big button and one "…" menu for everything else; Add more opens on Claude's picks for you, with the rest grouped down the left. For your first five days of use your assistant offers one thing your wiki can do each day, and "show me everything" lists it all. Orient now writes the day's to-do list into your daily note and, if your mail is in Apple Mail and you want it, sorts your unread mail by sender and subject. Recipe updates from the Hub no longer stop at the safety guard. Details in `CHANGELOG.md`.

**New in v0.14.0.** **Everything your wiki can have, in one place.** A big **Add more** button on the app's home screen opens one list: what comes with every Moblee wiki (the safety guard, the saving, the companion, big questions to your wiki, the galaxy, the dashboard), each in place or not, and every extra Moblee can add, from the Hub and phone reach to video editing, each set up or not. One press adds an extra, opens the galaxy or the dashboard, or puts back a part that has gone missing. The example wiki moved into this screen. **New in v0.13.1.** Joining the Hub works again after its move to the group's own GitHub organisation, and choosing the Hub item points a copy made before the move at the new address, once GitHub confirms it. **New in v0.13.0.** **The Hub, inside Moblee.** Your group's shared wiki of wikis is now part of Moblee: one item in the app joins it, with the keeper's approval and no files sent by hand; "Open the hub" sits on the home screen; anything you built can be shared to it as a recipe your assistant writes and tests; and Check my wiki can send its result into the Hub for whoever looks after Moblee for you, in one press. Two short films, one on what Moblee does and one on the Hub, are offered at the end of an install or an update. `docs/16-the-hub.md` says how it all works. Details in `CHANGELOG.md`.

**New in v0.12.0.** **The platform as it was meant to work.** Building something no longer asks at every step: Claude has been told yes in advance to what a build needs, the builds' home is a folder it may edit in, the delete guard knows a build folder from your wiki, and your wiki's folder is marked trusted so its rules apply from the first conversation. A page you build can go on the web in one offer; a thing built for your phone opens there by the route you choose; a job is switched on from a tile in the app; a job can ask Claude while you are away; your phone gets one line when a job finishes or fails. The wiki looks after itself on a laptop shut most of the day: a weekly copy of its whole history, a weekly tidy, a morning page, and memory search, your wiki searched by meaning on your own Mac. `docs/15-what-runs-by-itself.md` says what runs, what each needs and what it costs. Details in `CHANGELOG.md`.

**New in v0.10.0.** **Nothing is left unsaved, and you are told when a conversation has gone cold.** Your wiki now saves itself at the end of every reply, so you can stop in the middle of something, close the window and walk away: the work up to that point is saved, and you never have to come back and ask for it. If a save was refused, nothing is lost — the work is still on your Mac, exactly as it was left — and the wiki's check-up ("Check my wiki" in the app) tells you how much is still unsaved and what to ask your assistant for. Your own half-finished work is never swept into a save in Moblee's name: it is left for your own next commit, and the check-up says so. And when a long conversation has sat untouched for an hour or so, a line appears above where you type, telling you that your next message makes Claude re-read the whole conversation and that a fresh one would start far smaller. Nothing is sent anywhere to work either of those out. Details in `CHANGELOG.md`.

**From v0.9.6.** **Seeing what a wiki is, and checking your own.** Before you build a wiki, you can read one: a small example wiki, made up from beginning to end, opens inside Moblee, and clicking through it answers "what is a wiki for" better than any explanation. And there is a **Check my wiki** button on the app's home screen. Press it and Moblee looks over your wiki, shows you one card saying whether it is healthy and what to look at, and saves a report into your wiki's inbox, and one more press opens the folder with the file picked out, ready to send to whoever looks after Moblee for you. You type nothing and answer no prompts. The check-up can also print that same one-screen **health card** for a relative or friend who is helping you — safe to show anybody, with no page of your wiki named and no secret on it. Details in `CHANGELOG.md`.

**From v0.9.5.** **Something you will actually use.** Drag a file, a photo or a piece of text onto Moblee's window, or onto its icon in the Dock, and it lands in your wiki's inbox without your having to find the wiki folder in Finder. Moblee copies it: what you dropped stays exactly where it was, and nothing is ever written over. It tells you on screen what went in and what did not. And there is now a listen button beside every sentence the app shows, not just the big one at the top, in the Mac's own voices, with your own name read in the voice its letters call for. Details in `CHANGELOG.md`.

**From v0.9.4.** **The things owners actually ran into.** The rules file your assistant reads at the start of every session is less than half as long, so more of each session goes on your work and less on reading; the rule to save your changes at the end of every piece of work is now written so it cannot be missed, and so is the rule to write summaries in words a person can read once and understand. The check-up looks through your wiki for passwords, keys and wallet recovery phrases somebody has left in a page, tells you the page and the line and never the secret itself, and changes nothing. The window can be made bigger and so can the words, and everything in the app can be reached from the keyboard. After the Saturday check you are offered one short page about your week: what the wiki learned, what is unresolved, three suggestions, and one line when the week produced nothing. Details in `CHANGELOG.md`.

**From v0.9.3.** **The app says when a newer Moblee is out.** Open it on a wiki you already have and, if a newer version has been published, one quiet line at the bottom of the home screen says so, with Download and Not now. It looks when you open it (and not again that day once it has an answer), never during an install, downloads and runs nothing by itself, sends nothing about you, and shows nothing at all if it cannot reach GitHub. You still download and open the new version yourself, as before. Details in `CHANGELOG.md`.

**From v0.9.2.** **Moblee stops telling you things that are not true.** A four-part review of the pack found the same fault in nineteen places: an update or an install reporting a finish over work it had not done, a check-up passing on a comparison it had not made, a banner naming a folder that held nothing. All of them are fixed, the delete guard is rewritten, and the two end-to-end test rigs that now stand behind the installer and the updater were written because every one of those faults had been found by an owner rather than by Moblee. v0.9.1 was built and held back, so nothing shipped under that number. Details in `CHANGELOG.md`.

**From v0.9.0.** **Claude, ChatGPT or both.** The installer, the updater and the Moblee app ask which assistant you use, and the wiki is set up for that choice: the rules file under the name your assistant reads, the skills where it looks for them, and the delete guard in its own settings. With ChatGPT the guard also watches the agent's file-editing tool, and there is one step that is yours: ChatGPT runs the guard only after you have pressed Trust in its settings, and the check-up can then prove that it is live (`docs/09-safety.md`). The connections, plugins and voice extras are set up for Claude; Moblee does not set them up for ChatGPT yet. An owner of Claude who changes nothing sees no difference. Details in `CHANGELOG.md`.

**New in v0.8.1.** **An app to install with, and a companion to grow the wiki with.** The **Moblee app** (source in `app/`) is a small Mac app that installs the wiki without Terminal: one picture, one sentence and one button on each screen, and one typed question. It runs the pack's own `scripts/install.sh` underneath, so an app install and a Terminal install are the same install. On a Mac that already has a wiki it opens a home screen: a tile for each thing you and Claude agreed to add, an Update screen when it carries a newer Moblee than your wiki, and a Repair button if the delete guard is missing. The app is offered on the Releases page of the GitHub repository, signed and notarised by Apple; the Terminal install in `docs/02-install.md` always works. The **`companion` skill** replaces `get-started`. It holds the first conversation ("get me started" still works, and so does "guide me"), offers at most one next step in a session, keeps replies short unless you ask for more, writes down every correction you make, builds small tools made to measure, and runs a check-up when something seems wrong. **`scripts/moblee-doctor.py`** is that check-up: it changes nothing, marks each finding OK, LOOK or PROBLEM, and can write a report that holds nothing from your pages. Every install now keeps a plain diary at `~/.config/moblee/install-diary.txt`. See `docs/11-the-app-and-the-companion.md`. What v0.7.0 brought (you run the installer, and Claude asks how you work before suggesting anything) is in `CHANGELOG.md`, with every earlier version.

**New in v0.6.0.** Everything optional is now chosen from **one checklist** (`scripts/moblee-setup.py`), which the installer shows at the end of a new install and the updater offers. It connects the wiki to **your Mac's Calendar, Reminders, Mail and Notes** (through Orchard, with its delete tools blocked), **Gmail, Google Calendar and Google Drive**, **GitHub**, and **Chrome** with your own X, Instagram and YouTube logins and the Obsidian Web Clipper; it adds **video watching**, **PDF, Word, PowerPoint and Excel**, **film, audio and picture editing**, a **news brief** in which every item is confirmed by a second source, **trip planning**, **X capture**, a **skill maker** and **Obsidian extras**; and it holds the habits that used to be separate installer questions (weekly health check, learning path, voice, the `vault` shortcut). Each line says what the item does, the time, the space and the cost; nothing paid is ticked by default, and the one paid option (generating images, video and voices with ElevenLabs) is your own account and decision. `python3 scripts/moblee-setup.py --check` tests every connection at any time. The vault's `CLAUDE.md` gains a section on **connected accounts and live facts** (read on request; never send, post, delete or spend without a yes; current facts fetched live and cited), which the updater adds to existing vaults. The installer now installs the core skills itself. Moblee is now Mac only. See `docs/10-connections.md`.

**New in v0.4.** The pack now carries a proven operational layer, generalised for any vault: the **brain skill grown to eleven patterns** (reflective queries, `_context` tier management, persona ghost-voices, and a daily rhythm of morning brief / close-day / week planning over a new Daily Notes layer); a **structural health layer** (`scripts/lint-v2.py` weekly checks, a `compact` skill that keeps the always-loaded files light, and a git **commit gate** that catches format drift before a commit exists); a **local dashboard** (orientation state, an Ask box that runs Claude against your vault, and a Visuals tab whose charts you add by asking Claude); the **3D galaxy** view of your knowledge graph; and an optional **voice stack** (replies read aloud and audible nudges when Claude needs you, free with the built-in macOS voice and upgradable to ElevenLabs). All of it is optional, and the same one-command installer sets it up.

**New in v0.5.** The pack now installs **a safety layer that every install includes**. A delete guard inspects every shell command Claude composes and refuses deletion, history rewriting and force pushes in the forms it knows, including indirect ones; a starter permission list stops the constant prompts for routine work (safe only because the guard sits beneath it); and the never-delete rule is written into `CLAUDE.md` and into a new always-loaded **`wiki/Identity.md`** that holds who Claude is to you (verify rather than guess, challenge rather than flatter). With ChatGPT the guard runs once you have pressed Trust beside it in ChatGPT's settings; `docs/09-safety.md` gives the steps and a way to prove it. Also new: **`scripts/update.sh`**, which brings an existing vault up to the current version without touching its content (there was no update path before v0.5); the **galaxy skill**; the commit gate wired through `scripts/hooks/` so updates reach it; five more health checks, the link guard, and a **weekly health check on a schedule**; a log appender that reads the clock itself; four starting memories; and a `VERSION` file. The compaction skill now lists what it would move or drop and asks first. See `docs/08-updating.md` and `docs/09-safety.md`.

**New in v0.5.1.** An optional **learning path**: thirty-two short lessons on getting the most from the wiki, one an evening, given by Claude when you say "lesson", with a reminder at nine each evening. With Claude it needs Claude Code; with ChatGPT the lessons are given the same way. The updater asks whether you want it, and the checklist adds it at any time. Also: clearer instructions for updates done through a clinic note, a rule that keeps clinic reports out of the wiki, a writing rule against the habits that make machine prose read as machine prose (with a weekly check for them), and a documentation pass throughout.

## What you'll need

Moblee runs on a Mac only (Apple Silicon recommended; tested on macOS 14 and later). The older Windows files are kept, unmaintained, in `archive/windows/`.

- [Obsidian](https://obsidian.md), free
- [Claude Code](https://claude.ai/code), which needs an Anthropic account, or the [ChatGPT app for Mac](https://chatgpt.com/download), which needs a ChatGPT account, or both
- Apple's free developer tools, which bring git (`xcode-select --install`)
- Python 3, which comes with the developer tools

`docs/01-prerequisites.md` covers each of these, then `docs/02-install.md` walks through the install.

## The checklist, and what the full package gives you

The installer lays down the vault, the safety layer and the core skills for the assistant you chose. **With Claude:** everything optional is then chosen from one checklist, and the easy way to choose is to open Claude in your new wiki and say "get me started" (or "guide me" at any later time). The `companion` skill asks how you use your Mac and what you read, watch and make, helps you make your first page, and then proposes one or two items that clearly fit. What you agree to waits as a tile in the Moblee app, where you press Add; if you installed from Terminal, Claude gives you one command that opens the checklist with those items ticked. Nothing is ticked otherwise. You confirm what you want; each line says what the item does, roughly how long it takes, how much space it uses and what it costs, and a summary before anything starts says when you will be needed at the keyboard. Sign-ins (Google, GitHub, the Chrome extensions, the Mac's own permission pop-ups) are yours to do, and the checklist prints plain step-by-step instructions for each and waits while you do them.

With everything free ticked, Claude can read your Mac's Calendar, Reminders, Mail and Notes, your Gmail, Google Calendar and Google Drive, your GitHub projects, and web pages behind your own logins in Chrome (including X, Instagram and YouTube); watch and summarise videos; turn pages into PDFs and make or read Word, PowerPoint and Excel files; edit film, audio and pictures on copies of your files; give you a news brief with every item checked against a second source; keep trip pages; save X posts into your inbox; and learn your own routines as one-word commands. Claude reads these accounts only when you ask, and never sends, posts, deletes or spends without your yes for that one action.

Ticking everything free takes about an hour and a half the first time, mostly waiting for downloads, and several gigabytes of space (Apple's developer tools, Homebrew and the video renderer are the large parts), which is why Claude suggests only what you will use. The only paid option, generating new images, video, voices and music, uses your own ElevenLabs account: as of September 2026 it has a free tier with small limits and paid plans from about $6 a month (check elevenlabs.io/pricing). Run the checklist again at any time to add something, or run `python3 scripts/moblee-setup.py --check` to test that everything still works. `docs/10-connections.md` explains every item.

**With ChatGPT:** Moblee does not set this up for ChatGPT yet.

## Getting started

Read [`START_HERE.md`](START_HERE.md): one page, three steps. You run the installer yourself, with the Moblee app from the Releases page or in Terminal (`bash scripts/install.sh`), open the new wiki in Obsidian, then open your assistant in the wiki and say "get me started". The installer is yours to run because it changes your assistant's own settings; a careful assistant will not make those changes on the strength of a downloaded file, so the pack never asks you to paste anything into it. **With Claude:** a paid Claude plan is needed for the Code tab in Claude's app. **With ChatGPT:** one step after the install is yours: press Trust beside the delete guard in ChatGPT's settings (`docs/09-safety.md`).

If you prefer to read more first, start at [`docs/00-overview.md`](docs/00-overview.md).

## What's in the box

```
moblee/
├── README.md                  ← this file
├── START_HERE.md              ← read this first: install, open, "get me started"
├── LICENSE                    ← MIT
├── VERSION                    ← the pack version (copied into every vault)
├── app/                       ← source of the Moblee app: installs, updates and adds what you agreed with Claude (v0.8.1)
├── vault-template/            ← the Obsidian vault scaffolding
│   ├── CLAUDE.md              ← the schema (rules Claude follows in your vault); for ChatGPT the real file is AGENTS.md
│   ├── Welcome.md             ← first page you'll see in Obsidian
│   ├── wiki/                  ← Index.md, log.md, _context.md, Identity.md, methodology pages
│   ├── raw/                   ← drop zone for PDFs, text, images
│   ├── Clippings/             ← Obsidian Web Clipper deposits land here
│   └── outputs/               ← generated reports (lint passes, PDFs, setup checks)
├── skills/                    ← the eight core skills, installed by the installer
│   ├── brain/                 ← reflective queries against the wiki, and the daily rhythm
│   ├── compact/               ← keeps the always-loaded files light (asks before dropping anything)
│   ├── companion/             ← your standing guide: the first conversation, one next step, made-to-measure tools, the check-up (v0.8.1)
│   ├── build/                 ← builds things on your wiki for you: dashboards, trackers, tools, apps, from your words to a click (v0.11.0)
│   ├── galaxy/                ← rebuilds and opens the 3D graph of the wiki
│   ├── wiki-capture/          ← funnels chat content into the vault
│   ├── wiki-interview/        ← builds a page from your own testimony
│   ├── wiki-to-pdf/           ← renders any wiki page as a branded PDF
│   └── design-your-brand/     ← interview that captures your visual identity
├── extras/
│   ├── recall/                ← memory search: the wiki searched by meaning, on this Mac (v0.12.0)
│   └── skills/                ← skills the checklist installs when ticked (v0.6.0)
│       ├── film/              ← video editing from a plain description
│       ├── audio/             ← audio editing and read-aloud
│       ├── pictures/          ← picture editing
│       ├── news-brief/        ← a news brief, every item confirmed by a second source
│       ├── trips/             ← a page per trip, with legs and day plans
│       └── x-capture/         ← saves X posts into raw/ through Chrome
├── example-wiki/              ← a small made-up wiki a new owner can read before building their own; opens inside the app (v0.9.6)
├── safety/                    ← the delete guard and the starter permission rules (v0.5; not optional)
├── memory-seed/               ← four starting memories for your Claude (v0.5); for ChatGPT they go on a wiki page
├── clinic/                    ← tools for whoever maintains Moblee for other people (v0.5)
├── learning-path/             ← optional: 32 evening lessons and their reminder (v0.5.1)
├── voice/                     ← optional voice stack (replies read aloud)
├── dashboard/                 ← optional local web dashboard
├── scripts/                   ← installers and the vault tooling
│   ├── install.sh             ← lays down the vault, tooling, safety layer and core skills, then the checklist
│   ├── moblee-setup.py        ← the checklist: connections and optional tools; --check tests them (v0.6.0)
│   ├── moblee-doctor.py       ← the read-only check-up of the wiki and the Mac; --report writes a report to pass on (v0.8.1)
│   ├── update.sh              ← brings an existing vault to this version, then offers the checklist (v0.5)
│   ├── install-skills.sh      ← copies the core skills to ~/.claude/skills/, or ~/.agents/skills/ for ChatGPT (run by the installer)
│   ├── install-schedule.sh    ← puts the weekly health check on a schedule (v0.5)
│   ├── install-learning-path.py ← adds the optional learning path to a vault (v0.5.1)
│   ├── vault.sh               ← the `vault` session-start function (added to ~/.zshrc by the checklist)
│   ├── lint-v2.py, vault-gate.py, log-append.py, vault-orient-preflight.sh, patch-claude-md.py, seed-memory.py
│   ├── weekly-card.py         ← gathers the week's facts for the weekly card; reads only, writes nothing (v0.9.4)
│   ├── install-runtime.py     ← lays Moblee's own runtime folder outside the wiki and points git's hooks at it (v0.17.0)
│   ├── runtime/               ← what goes in that folder: the launcher that checks each file before it runs, and the git hooks (commit gate) (v0.17.0)
│   ├── hooks/                 ← the git hooks as they ran from the wiki until v0.16.1; left in the wiki, unused
│   ├── cadence/               ← the weekly lint runner and its launchd template
│   └── wiki-galaxy/           ← the galaxy builder and viewer
├── docs/                      ← longer-form documentation
│   ├── 00-overview.md         ← what this is and why it works
│   ├── 01-prerequisites.md    ← what to install before running Moblee
│   ├── 02-install.md          ← step-by-step install
│   ├── 03-first-conversation.md  ← how to work with Claude in this system
│   ├── 04-first-ingest.md     ← walk through ingesting your first source
│   ├── 05-skills.md           ← reference for the bundled Claude Code skills
│   ├── 06-karpathy-method.md  ← the methodology explained for a beginner
│   ├── 08-updating.md         ← how to update a vault without touching its content (v0.5)
│   ├── 09-safety.md           ← why your assistant cannot delete your files (v0.5)
│   ├── 10-connections.md      ← the checklist item by item, and what Claude may do with each (v0.6.0)
│   ├── 11-the-app-and-the-companion.md  ← the Moblee app and the companion skill, explained together (v0.8.1)
│   ├── 12-building-things.md  ← building things on your wiki: how it goes, where they live, the parts they share (v0.11.0)
│   ├── 13-when-claude-asks.md ← the switch beside where you type, what Claude asks, what "denied by auto mode" means (v0.12.0)
│   ├── 14-an-always-on-mac.md ← for the owner who wants work to happen while the laptop is shut; most need none of it (v0.12.0)
│   ├── 15-what-runs-by-itself.md ← the Saturday check and its copy, the weekly tidy, the morning page, alerts; what each needs (v0.12.0)
│   └── 16-the-hub.md          ← the group's Hub: joining, using it, sending a check-up, leaving (v0.13.0)
├── archive/
│   └── windows/               ← retired files, kept but not maintained
└── CHANGELOG.md               ← release notes, every version
```

## License

MIT, see [LICENSE](LICENSE).

## Credit

Built with Claude (via Cowork) as a starter pack for new wiki authors. Credit for the method: Andrej Karpathy, April 2026.
