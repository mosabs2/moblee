# 08. Updating an existing vault

You never reinstall Moblee, and you never rebuild your wiki. Your pages, your log, your inbox and your daily notes are yours; the pack only ever replaces its own tooling around them.

## What an update changes, and what it never touches

An update replaces the scripts in `scripts/` and `dashboard/` (bar the two dashboard files listed below), the skills in your assistant's skills folder, and the safety guard. It also brings your rules file, `CLAUDE.md` (for ChatGPT, `AGENTS.md`), up to date, and from v0.9.4 it does more to that file than it used to, so here is exactly what happens to it.

**Your rules file.** The file is read as a set of sections, one per heading. Moblee knows, word for word, every version of every section it has ever shipped. A section that still matches one of them is Moblee's, and is brought up to date. **A section you have written in, even by one line, is left exactly as it is, and the update says so by name on screen.** A heading Moblee has never shipped is yours, and is never touched. Your own order of sections is kept. Nothing is merged, nothing is guessed, and a copy of the whole file as it was before the run is kept in `~/.config/moblee/backups/<date and time>/`.

In v0.9.4 that means: thirteen of Moblee's sections get the current wording, and eleven more leave the file altogether, because their content now lives on four new pages in your wiki (`Wiki Conventions`, `Git and Commits`, `Tools and Connections` and `Readwise`, all under `wiki/Wiki Operations/`). The rules file ends up well under half its old length, which is why it was done: your assistant reads the whole of it at the start of every session, and a long one makes every session slower and vaguer. **Nothing is lost.** The four pages are written before a single section leaves the file, and if any of them cannot be written, the rules file is not touched at all. One line of `wiki/Index.md` gains links to the four new pages, so your wiki's contents page still lists everything.

One thing can stop this, and the update says so plainly if it does: a page of your own already called `Wiki Conventions`, `Git and Commits`, `Tools and Connections` or `Readwise`. Two pages of one name confuse Obsidian's links, so Moblee will not add its own beside yours. It names your page and where it is, leaves your rules file exactly as it is, and asks you to rename one of the two. Rename it, run the update again, and it finishes.

Inside `wiki/` it adds only those four pages, `wiki/Identity.md` and the `Habits and Tools` page if you do not have them (a page already there is never touched; the companion adds any newer sections to it in conversation) and, if you choose the learning path, its lessons page and one line for it in `wiki/Index.md`; it never touches your pages, `raw/`, `Clippings/`, your daily notes or the log (it only adds the `Daily Notes/_TEMPLATE.md` template if you have none). It commits the files it changed and leaves any work of yours that was not yet committed exactly as it was. That now includes the line it adds to `wiki/Index.md`: if you had no uncommitted changes of your own in that file, the line goes into the update's own commit, so you are never left with a modified Index you did not touch; if you did, the line is left there with your work, for your own next commit, and the update says so on screen. (Before v0.9.2 the line was always left uncommitted, which meant every clean update finished by leaving the Index modified.) Every file it replaces is first copied to `~/.config/moblee/backups/<date and time>/`, so nothing is lost even if you change your mind.

**What the update never replaces.** A short list, so you know what is yours to change without fear of the next update: `scripts/orient-extras.sh` (your own checks at the start of a session); `dashboard/dashboard-charts.json` once you or your assistant have added a chart to it; `dashboard/settings.json` (whether the dashboard reads replies aloud, written by the page itself); the sections of your rules file that are your own words; and every line of your `.gitignore`. The two dashboard files are set aside before a refresh and put back after it, and the update says so on screen; the rest are simply never touched. Everything else Moblee ships is refreshed, with the old copy kept under `~/.config/moblee/backups/`.

**From 0.16.0: a first-week tour and a morning pass.** The update puts four small files in your wiki's `scripts/` folder: the first-week tour, which with Claude is wired to run when a conversation starts and offers one thing a day for your next five days of use; the script that writes the page `What Your Wiki Can Do`, which the update then writes; and two Mail scripts that do nothing until you say yes to the mail pass. It adds the page `Mail Pass` if you have none, and two subheadings, "Waiting on others" and "Standing", to the Plan in your daily note template, unless it already has them. Your rules file's orient section learns the day's to-do list and the mail pass; if you have written in that section yourself, your words stay and the new rule is added after them.

**The wiki saves itself now.** From v0.10.0 the update puts one more small script in your wiki's `scripts/` folder and wires it up: it runs at the end of every reply and saves whatever is still unsaved. There is nothing to turn on and nothing to remember. It never pushes anything anywhere and never deletes anything, and the commit gate still checks every save. If the gate refuses one, those files are left unsaved — nothing is lost, the work is still on your Mac exactly as it was left — and the check-up ("Check my wiki" in the app) says how many there are and what to ask for. Ask your assistant "what is still unsaved?" and it reads the record and tells you. It never saves your own half-finished work under Moblee's name either: that is left for your own next commit, exactly as this update leaves it, and the check-up says so. The record of each conversation's last save is kept at `~/.config/moblee/state/turn-end-commit.json`, for thirty days. Your rules file's section on saving gains one sentence about all this, and nothing else in it changes.

**From 0.17.0: the code that runs by itself moves out of the wiki.** The end-of-reply save, the first-week tour, the commit gate and the band above the prompt now run from Moblee's own folder outside the wiki, `~/Library/Application Support/Moblee/runtime/<version>/`, and every file there is checked before it runs. Your assistant may change a file in the wiki without asking; it cannot change these without it showing. The update lays the folder down and points Claude and git at it. The copies in your wiki's `scripts/` stay where they are, for running by hand. If a file there is ever changed, the part that uses it stops until the next update puts Moblee's own copy back, and the check-up says so (F73). A scheduled job you switch on in the Moblee app now runs only while its files are as they were when you switched it on. A job you switched on before 0.17.0 is pinned by the update as it stands, so it goes on running. If a job's files change, its tile in the Moblee app says "Your job changed. Switch it on again so it runs."; press **Switch on again** if you want the change. With ChatGPT, the update leaves its end-of-reply save as it is, since ChatGPT would stop running a changed one until you trusted it again; the check-up says when it should move, and how.

**Your `.gitignore`.** From v0.9.4 the update adds two lines to this file, which tells git what not to keep. One stops the Moblee app's own waiting list from making your wiki look as though something were unsaved; the other lets your weekly card into git, so it survives if you ever go back to an earlier day. Lines are only ever added to the end of that file: nothing you have in it is removed, changed or moved, and the update prints what it added. Before v0.9.4 the update wrote this file only where there was none, so a wiki set up earlier never saw a change to it.

From v0.8.1 the skills step also moves an old `get-started` skill aside. That skill is now part of the `companion` skill, and left in place it would answer to the same phrases. Once `companion` is installed, the old copy is moved to `~/.config/moblee/backups/<date and time>/skills/`. It is not deleted. The update also adds a section called "The companion" to `CLAUDE.md`.

## The easy route: the Moblee app

**Knowing there is a newer one.** From v0.9.3 the app tells you. When you open it on your wiki, it asks GitHub which version is the latest (once it has an answer it does not ask again that day), and if that is newer than the app you have, a line under the sentence on the home screen says "Moblee 0.9.4 is out." (with the new number), with **Update Moblee** and **Not now** beside it. Not now hides the line until Moblee is next opened. To stop hearing of that version, open Settings (the Moblee menu at the top of the screen, then Settings) and press **Skip this version**; you are told again when a later one comes out. The app never looks during an install, sends nothing about you, and if it cannot reach GitHub it simply shows nothing. It keeps two small notes in `~/.config/moblee/`: the day it last looked, and the version you chose to skip.

**Your assistant tells you too (from 0.18.4).** When you say "orient", your wiki asks GitHub the same question in the same way, and if there is a newer Moblee your assistant says so in one line and tells you to open the Moblee app and press the update it offers: **Update Moblee**, or **Update my wiki** when the app is already the newer one. You hear it at most once a week, and never about a version you chose to skip in Settings; the app's Not now does not stop it. It sends nothing about you, downloads nothing, and says nothing when you are offline.

**The app updates itself (from v0.15.0).** Press **Update Moblee** on that line, or choose **Check for Updates…** in the Moblee menu at the top of the screen. A window shows what is new in the newer version, with **Install Update**. Press it: Moblee downloads the new app, checks it, and shows **Install and Relaunch**. Press that: Moblee closes, the new app takes its place wherever the old one was, the old one is gone, and the new one opens. You never unzip, drag or delete anything. Moblee never downloads or installs by itself; it waits for you to press. And it only ever installs an app signed with the Moblee maintainer's own update key, checked before anything is unpacked, so a download that was changed on the way, or a list of versions that was tampered with, is refused with an "Update Error" that says so, and your Moblee is left as it was. It never goes back to an older version either.

**Once, by hand, to get there: a clean install.** A Moblee from before v0.15.0 cannot update itself, so the step from it to v0.15.0 is the last one made by hand, and it has to start by removing every old Moblee. Old copies are what made a new version show the old screen: one still open is brought forward by macOS when you open the new copy, and one left in Applications, Downloads, the Bin or the Dock can be the one that opens. Removing the app never touches your wiki, which is its own folder.

1. Quit Moblee: the Moblee menu at the top left, Quit Moblee.
2. Press Command + Space and type Moblee.
3. Hold Command and press Return: a Finder window opens with Moblee selected. Press Command + Delete to move it to the Bin. Repeat steps 2 and 3 until no Moblee comes up.
4. Empty the Bin: two-finger click the Bin in the Dock, Empty Bin. Anything else in the Bin goes too.
5. Download the newest `Moblee-<version>.zip` from the Releases page (`Moblee-0.15.1.zip` or later).
6. Open Downloads, double-click the zip, then double-click Moblee; click Open if your Mac asks.
7. Moblee asks to move itself to Applications: click Move to Applications. Done.

From then on, updates are the Update Moblee button above, and nothing is ever removed by hand again. It offers to take the place of the older one in Applications. When the app carries a newer Moblee than your wiki has, it opens with the words "Your wiki can be brought up to date. Your pages are not touched." and the two version numbers. Press **Update my wiki**. The update is shown as a list of nine parts that are ticked in turn. When it says "Your wiki is up to date.", press Done.

The app runs the pack's own `scripts/update.sh` underneath, so everything in the section above holds for it. It asks no questions. If you already have the weekly health check or the learning path, they are refreshed; if you do not, an update run this way does not add them, and each can be added later (`docs/10-connections.md`). If the update stops, the app says "The update stopped. Your pages were not touched." If it is because your wiki is on a newer Moblee than the app, it says that instead, and the button is **Update Moblee**. The updater is safe to run again, and running it in Terminal, as described below, prints the message that says why it stopped. With ChatGPT, the Trust step described further down still applies after an update made this way.

The Terminal route below does the same update and always works.

**A wiki that arrived from another Mac.** The app knows your wiki by a note on this Mac (`~/.config/moblee/vault-path`) that sync does not carry, so on a second Mac it does not see the synced wiki as yours until you say so. Press **Use my wiki** on the app's first screen. If this Mac already uses another wiki, open the More menu at the top of the home screen, choose **Settings…**, then press **Switch wiki…** (`docs/02-install.md`). Underneath it runs this same updater, after first giving the wiki a history of its own on this Mac. From Terminal, the updater alone does the same for a wiki that already has a history (`bash scripts/update.sh <wiki>`); for a synced wiki, which has none, use `python3 scripts/existing-wiki.py adopt --vault <wiki> --assistant <claude|chatgpt|both>` from the Moblee folder, which saves the wiki as it arrived before anything in it changes.

## The Terminal route

1. Download the new Moblee package the same way you got the first one (a fresh `git clone`, or download and unzip). Keep it separate from your vault.
2. Open Terminal, go into the new Moblee folder, and run:

```
bash scripts/update.sh
```

3. It finds your vault by itself (it remembers where the installer put it). If it cannot, run `bash scripts/update.sh` followed by the path to your vault.
4. Answer the questions it may ask: whether to schedule the weekly health check, and whether to add the learning path. Wait for each question to appear before typing.
5. When it says "Updated to", it suggests asking your assistant which extras suit you ("review my setup" in your wiki, or "get me started" if you have never done it; the `companion` skill answers to both), then asks "Would you rather choose from the full checklist yourself now?". Press Return to leave it, or type `y` to open it. The checklist connects the wiki to your Mac's Calendar, Reminders, Mail and Notes, to Google, GitHub and Chrome, and adds tools for video, documents and editing. Items that are already working are marked and left alone, and each line says the time, space and cost before anything starts. Ticking everything free takes about an hour and a half the first time and several gigabytes; nothing is ticked in advance. `docs/10-connections.md` explains every item. The checklist is **with Claude**. **With ChatGPT:** Moblee does not set this up for ChatGPT yet.
6. Open your assistant in your vault and say `orient`. With Claude, if you added any connections, quit Claude Code and open it again first so it sees them. With ChatGPT, first prove the guard as described below, after the Trust steps if the updater printed them.

Running the updater twice is safe. Each step checks what is already there and skips it.

## With ChatGPT: after an update

After any update, prove the guard again; the command is at the end of this section. ChatGPT keeps its trust while Moblee's entry in its hooks list stays the same, so an ordinary Moblee update does not need the Trust steps again, even when it brings a newer guard. If an update ever does need them, Moblee says so at the end of the update and ChatGPT will not remind you. Do the steps only then:

First open your wiki folder in ChatGPT (File menu, Open Folder). Until a folder has been opened in ChatGPT, its Hooks page is empty and does not say why. <!-- verify on testdev -->

1. Open the ChatGPT menu and choose Settings.
2. Choose Hooks, under the heading Coding.
3. Open "User config".
4. Press Trust beside each hook Moblee has entered: one ends `bash-guard.py`, which is the delete guard, and one ends `turn-end-commit.py`, which saves your wiki.
5. Turn its switch on.

If ChatGPT is open, quit it and open it again afterwards, so that it reads the whole rules file.

Whether or not the steps were needed, prove the guard with the check-up, from the Moblee folder:

```
python3 scripts/moblee-doctor.py --prove-guard
```

In the Moblee app, open Settings (press Command and comma) and press "Test the guard…". The proof asks ChatGPT's agent to remove a folder and delete a page in a scratch wiki, away from your own, and reports the guard as proved only if it was refused. It uses a little of your ChatGPT allowance. `docs/09-safety.md` says more.

## Changing which assistant the wiki is for

The updater remembers the assistant you chose at install. To change it, name the new choice (`claude`, `chatgpt` or `both`) when you run the updater:

```
bash scripts/update.sh --assistant both
```

A new wiki has `CLAUDE.md` for Claude; for ChatGPT alone, `AGENTS.md` with `CLAUDE.md` as a link to it; and for both, `CLAUDE.md` with `AGENTS.md` as a link to it. After a change of assistant the updater keeps whichever of the two is the real file and makes the other a link to it, so both assistants read one set of rules. The guard and the skills are installed for the assistant you add, and nothing is removed from the one you had. If you add ChatGPT, the Trust step above is yours to do.

## The checklist, any time

The checklist is not tied to an update. From the Moblee folder, run it to add or repair anything:

```
python3 scripts/moblee-setup.py
```

or test that everything still works, changing nothing:

```
python3 scripts/moblee-setup.py --check
```

To add a single item, name its key (for example `python3 scripts/moblee-setup.py --only google`); `--list` prints every key.

## If you would rather not use the Terminal

Ask whoever gave you Moblee for a clinic note. That is a file you drop into your `raw/` folder; your own assistant reads it, carries out the update step by step, and writes a report you can send back. One part still needs you: anything written into the hidden `~/.claude/` folder (with ChatGPT, `~/.codex/` or `~/.agents/`), which holds the delete guard and its settings, has to be pasted into Terminal by you, because your assistant is not allowed to write there. With ChatGPT the Trust step above follows any change to the guard. The clinic note gives you the exact line to paste for that part. An update run this way does not offer the checklist, since there is no Terminal for it to ask in; run `python3 scripts/moblee-setup.py` yourself afterwards if you want it. Its sign-ins (Google, GitHub, Chrome, the Mac's permission pop-ups) are yours in every case.

## Adding the learning path later

The learning path is thirty-two short lessons on getting the most from the wiki, one an evening, with an optional reminder at nine each evening. With Claude, it needs Claude Code. If you said no when asked, or want it now, tick it on the checklist (`python3 scripts/moblee-setup.py --only lessons`), or run this from the folder where you downloaded Moblee (the same place you run the updater from), naming your vault:

```bash
python3 scripts/install-learning-path.py --vault ~/Wiki/MyWiki
```

Use `--hour 20` for a different reminder time, or `--no-reminder` to have the lessons without a notification. Running it again is safe: the lessons page, with its record of which lessons you have had, is never replaced. Then open your assistant in your vault and say **lesson**. If the reminder never appears, allow notifications for Script Editor in System Settings, under Notifications.

## Checking what version you have

The file `VERSION` in your vault says which version of the pack it was last updated to. Vaults installed before v0.5 have no such file, and the updater treats them as "before 0.5".
