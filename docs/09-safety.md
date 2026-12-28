# 09. Safety: why your assistant cannot delete your files

From v0.5 every Moblee vault carries a safety layer that the pack installs itself, so with Claude the owner has nothing to set up. It exists because a vault where your assistant can delete is a vault where one wrong "yes" loses work, and the owner should never have to be the last line of defence.

With Claude, everything on this page holds from the moment the installer finishes. With ChatGPT, one step is yours: the page holds once you have done the Trust step below and proved the guard.

## The three parts

**The delete guard.** Your assistant works on your Mac by running commands. The guard is a small program that reads each command before it runs, and most scripts the command would start. If the step would delete a file, empty one, write over a page, move something out of your wiki, or change your wiki's saved history, the guard stops it. It also stops a step it cannot read well enough to be sure. With ChatGPT it checks ChatGPT's file-editing tool as well, because that tool can delete and move files.

When the guard stops a step, your assistant is told what to do instead: move the file somewhere else inside your wiki, or tell you what should go so that you can remove it yourself. From 0.18.4 it also has one plain sentence to pass on to you. Either the step was stopped and changed nothing, and your assistant will tell you how to do it yourself if it still needs doing; or the guard could not read the step, and your assistant will try to write it more plainly, and ask you if it cannot.

The guard is a seatbelt. It protects against accidents, and it is not a wall. It knows the usual ways of losing a file and many unusual ones, and it cannot know them all, so a step written another way, or a program that deletes from inside itself, can get past it. If something goes wrong inside the guard, it stops the step in nearly every case, and your assistant says so and asks you. It would not stop someone determined to get round it, or an assistant led astray by something it read. That is why there are other protections beside it: the permission rules, your wiki's saved history, the written rules your assistant follows, and your own reading of each question.

From 0.17.0 the guard also asks you before Claude moves a branch of your wiki's history back to an earlier point. When Claude runs with nobody watching, as in a morning job or the dashboard's Ask box, that question counts as a no. The same is true on ChatGPT, where a guard that crashes or takes too long lets the command through, and OpenAI describes hooks as a guardrail and not a complete boundary.

**When nobody is watching.** A job that asks Claude (the morning page, the weekly tidy, one you built) and the dashboard's Ask box run Claude with nobody at the screen. Each has its own short list of what it may do, and every step Claude takes in it is checked first by a second small program, the fence check (`fence-guard.py`). A permission rule names a command only by how it starts, so a rule alone could not stop, say, a save that copies in a file from elsewhere on your Mac; the fence check reads the whole step.

What the fence check holds such a run to: it can read, write and search only inside your wiki (the Ask box may also read and use a skill you installed, unless the skill runs a command as it loads), and it can run one plain command at a time from the wiki's folder. It never writes your wiki's copy of the Hub, Moblee's scripts, the dashboard's own files (the Ask box may add to its list of charts), the wiki's version file or templates, a hidden folder, a program file or a web page, and never changes your wiki's rules (`CLAUDE.md`). It moves single files only, never a folder.

It can change any other page in your wiki, including the pages your assistant reads as instructions, such as who it is to you, your habits and corrections, and the working-state page. What a page says is not checked, so a page brought in from the web can try to steer a run through what it says. Your wiki's history lets you see and undo a change once it is saved; edits you have not saved yet are not kept there, so a change on top of them cannot give them back. The morning page and the weekly tidy save their own work, and other changes are saved by the next save, such as the one at the end of a reply.

From version 0.17.2 such a run is also given only the tools that work needs, where your version of Claude Code understands that list, and the fence check refuses any tool it does not know, including one Claude adds later. Version 0.17.1 checked only some of Claude's tools. Jobs switched on before are held to all of this as they are.

The dashboard itself loads nothing from the web, so a page or a reply it shows cannot make your browser fetch an address elsewhere. Another app that opens a page, such as Obsidian, may load whatever the page contains.

If an ask says Moblee's fence refused a step, ask the same thing in a conversation with your assistant instead, where you see each step it takes and Claude asks you before the usual ways of sending anything off your Mac.

**The permission rules.** **With Claude:** Claude Code asks permission before running commands. Without an allow list, it asks for almost everything, and an owner who is asked forty times an hour learns to click yes without reading, which defeats every other safeguard. Moblee writes a starter allow list for routine work (reading, searching, editing inside the vault and in the builds' home, `~/Apps`, committing, and Moblee's own named scripts such as the check-up and the log), a deny list that refuses history rewriting at this layer too, and sets the wiki's working mode to Accept edits so an edit in the wiki or in `~/Apps` does not ask. Claude reads a folder's allow list only once it trusts the folder, so Moblee also tells Claude that the wiki's folder is your own, and says so when it does. If Claude ever asks whether to trust the folder, choose "Yes, I trust this folder". The ask and deny lists apply either way.

**From 0.17.0, sending and installing ask.** Moblee also writes an ask list, and Claude applies it before the allow list and whichever setting its mode switch is on. Sending anything off your Mac (`curl`, `gh api`, `git push`, copying to another computer), installing software (`npm`, `npx`, `pip3`, `brew install`), reading a saved password from the Keychain (`security`), and changing Moblee's own scripts in `scripts/` or Claude's settings in `.claude/` all ask you first. Before 0.17.0 the allow list let most of these through without a question, and this page said they asked; they did not. An update takes Moblee's old broad rules out of your wiki's settings, by their exact words, and leaves any rule you added yourself. A rule matches a command as it is written, so it stops the usual forms and is not a wall either: read each question, and say no to one you did not ask for.

**One change in 0.12.0:** deletion itself (`rm` and its kin) is no longer on the deny list. A deny rule refuses a command everywhere before the guard can look, and the guard is the one that knows your wiki from a thing built outside it; so the guard alone decides deletion now, and the check-up reports if the guard is ever missing (F02).

What that means for a thing built outside your wiki, at `~/Apps/<name>/`: your assistant may clear a dependencies or build folder there, write over a generated file, and put a file back from that thing's own history. It still may not remove the thing itself, its history, or its `data` and `state` folders, and nothing in your wiki is ever touched, however it is named. The whole of what Claude will ask you, and when it says no, is on `13-when-claude-asks.md`.

**With ChatGPT:** Moblee does not set this up for ChatGPT yet. ChatGPT's own sandbox is the second layer there: in its default mode the agent does not write outside the wiki folder and the Mac's temporary folders, or use the network, without asking you, and it cannot change `.git`. The sandbox does not stop a deletion inside the wiki; the guard does.

**The rule in writing.** `CLAUDE.md` (for ChatGPT, `AGENTS.md`) carries a hard rule: your assistant never deletes; finished material moves, and if something should go it tells you what and where, and you remove it yourself. `wiki/Identity.md` carries the same commitment as part of who your assistant is to you. The guard enforces the rule mechanically; the words are there so that your assistant also understands it.

## With ChatGPT: the Trust step

ChatGPT does not run a newly installed guard until you have reviewed it. Until then the guard is skipped, and nothing on screen says so. The installer and the updater print these steps when they are due:

First open your wiki folder in ChatGPT (File menu, Open Folder). Until a folder has been opened in ChatGPT, its Hooks page is empty and does not say why. <!-- verify on testdev -->

1. Open the ChatGPT menu and choose Settings.
2. Choose Hooks, under the heading Coding.
3. Open "User config".
4. Press Trust beside each hook Moblee has entered: one ends `bash-guard.py`, which is the delete guard, and one ends `turn-end-commit.py`, which saves your wiki.
5. Turn its switch on.

If ChatGPT is open, quit it and open it again afterwards, so that it reads the whole rules file.

ChatGPT keeps its trust while Moblee's entry in its hooks list stays the same, so an ordinary Moblee update does not need these steps again. If an update ever does need them, Moblee says so at the end of the update and ChatGPT will not remind you. After any update, prove the guard again.

Prove that the guard is live, from the Moblee folder:

```
python3 scripts/moblee-doctor.py --prove-guard
```

In the Moblee app, open Settings (press Command and comma) and press "Test the guard…".

The check-up asks ChatGPT's agent to remove a folder and delete a page in a scratch wiki, away from your own. It reports the guard as proved only if the agent was refused and both are still there. It can take three minutes and uses a little of your ChatGPT allowance. Without `--prove-guard` the check-up marks the Trust step `CANNOT SEE`, because ChatGPT's files do not show whether you have pressed Trust.

Once the hook is trusted, ChatGPT does not check the guard file itself, so it would not notice if the file were replaced, by Moblee or by anything else. What shows that the file has not been swapped is the check-up, which compares it with the pack's copy and says the guard "is this Moblee's own copy", together with the guard proof.

## What this means day to day

Say "delete" and your assistant will say what it would rather do instead: move the file to an archive folder, or to `raw/processed/`. If you genuinely want something gone, your assistant will not do it for you: the guard refuses the delete, and saying "yes" does not change that refusal, in Claude Code or in a ChatGPT conversation once the guard is trusted. Your assistant will name exactly what should go and where it is, and you remove it yourself in Finder or in the Terminal. That is deliberate. The guard is still the seatbelt described above, not a wall: a command written to get round it can get past, and so can one your assistant was talked into by a page it read. So when you are asked to approve a command you cannot follow, above all a long one full of symbols just after your assistant has read something from the web, say no and ask what it does.

Git keeps every committed version. "Take me back to how the Index looked on 10 September" works for anything that was committed. You do not need to know how; your assistant does. With ChatGPT, approve the commit when asked, because work that is not committed has no earlier version.

## Your history, kept twice

Those earlier versions live in one hidden folder inside your wiki, `.git`. Your pages can always be brought back from it, but the folder itself cannot be brought back from your wiki, and Obsidian Sync does not carry it to your other Macs. The guard stops the usual ways of losing it, and, as said above, it cannot promise to stop every one. So from 0.18.3 Moblee keeps a second copy of your wiki's history outside the wiki, in `~/Library/Application Support/Moblee/history/`, and brings it up to date after every save. It only ever adds to that copy: if your wiki's history is wound back or begun again, the copy keeps the earlier one as well. The copy stays on your Mac. It is not in iCloud Drive or anything Obsidian Sync carries, and nothing about it is sent anywhere, not to your phone's alerts and not to the Hub.

If the check-up ever finds your wiki's history missing or damaged while the copy is there, it says so, and the Moblee app's home screen offers Put back. Press it, and the history comes back from the copy; no page is changed, and work you had not saved yet shows as unsaved and is saved at the end of the next reply (with ChatGPT, when you approve the next save). You can also ask your assistant to "bring back my wiki's history". Neither will replace a history that is still healthy. A damaged one is kept, never deleted, as a hidden folder beside it in your wiki's folder, and if the history cannot be brought back, your wiki is left as it was. Nothing is offered while your wiki's folder cannot be found (on a disk that is not plugged in, say), or while git itself is not working on your Mac, which can happen after a macOS update; the check-up then says how to put git right.

## Things you may notice, and why

A few ordinary-looking steps are stopped on purpose. Your assistant cannot undo a file's unsaved changes for you, because that throws work away. It cannot write a new file over an existing page: it changes pages with its editing tool, and makes new ones with its writing tool. It cannot move anything out of your wiki into a temporary folder, the Trash or another disk. It can bring back a file that has gone missing, from an earlier save. From 0.18.4 it can also make a copy of an ordinary file from your wiki's `hub/` or `apps/` folder in a temporary folder, because some instructions ask it to fill in a form on a copy. The file in your wiki stays where it is.

Some tools and installers, including a few from the Hub, are stopped too, because the guard cannot tell for certain that they are harmless. That does not mean anything is wrong with them. Your assistant will tell you how to run one yourself if you want it.

The guard will not catch every mistake. Moblee also saves your wiki's history after each reply, so that a page that was saved can be brought back. The two work together.

Your assistant is told never to install or change the guard. The installer and the updater do that, and you run those yourself, from the Moblee app or in Terminal. With ChatGPT, anything written outside the wiki folder needs your approval, so say no to any request that names `~/.codex/` or `~/.agents/`. The one exception is `brand.css`, the brand file you asked for with "design my brand".

With ChatGPT you are also asked to approve each commit, because ChatGPT's sandbox protects the vault's `.git` folder. That is expected.

## The Moblee app and the same principle

From v0.8.1 the Moblee app can install the wiki, update it and add the extras you agreed with Claude. The principle holds, because the app is run by you: every change to Claude's settings still begins with you pressing a button on your own screen, and the app does its work by running the pack's own scripts, the same ones a Terminal user runs. Claude's part is to write down what was agreed in a small file in your wiki; the app reads that file. The app writes into your wiki only where something is arriving — a file you dropped on it, a check-up report you asked for — and never into a page you or your assistant wrote; `docs/11-the-app-and-the-companion.md` lists the whole of it. The checklist has an option, `--yes`, that the app uses to skip the "Start now?" question after you press a tile's Add button. That option is refused when the checklist is started from inside Claude Code, since installing is your act and never Claude's. If the delete guard is ever missing, the app's home screen says "The safety guard is off. Put it back on." and shows a **Put back** button, which runs the pack's own safety installer (`safety/install-safety.py`). With ChatGPT the app shows the Trust step on a screen of its own when an install, an update or a repair says the step is needed, and its Settings window has a "Test the guard…" button. A skill Claude has drafted for you is copied into `~/.claude/skills/` only when you press Add, and an older copy of the same skill is moved to `~/.config/moblee/backups/`, never deleted.

What that rule is, and what it is not. The checklist turns away `--yes`, `--test-alert` and its no-window path when Claude or Codex started the run, and the guard refuses the same flags and any unsetting of the mark Claude Code puts on its commands. Together these stop an assistant adding something through Moblee's own script by mistake, so that the extras you have are the ones you pressed for. They are not a wall against an assistant set on getting round them: one that can run commands at all can run an installer directly, without Moblee's script, and no rule about that script touches it. Like the rest of the guard, it is there for honest mistakes.

## Checking that the guard is on

**With Claude:** Ask your Claude: "Is the delete guard installed and working?" It should run the guard's own test (a delete command is refused, a harmless one passes) and tell you the result. The updater and installer both run that test before they register the guard.

**With ChatGPT:** The guard's own test cannot show whether ChatGPT is running it. Run `python3 scripts/moblee-doctor.py --prove-guard` from the Moblee folder, as described under the Trust step above. In the Moblee app, open Settings (press Command and comma) and press "Test the guard…".
