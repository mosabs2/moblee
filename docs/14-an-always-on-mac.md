# 14. An always-on Mac, for the owner who wants one

Most owners need none of this. Everything Moblee builds is made for a laptop that is closed for much of the day: a job that missed its hour runs once at the next wake, a morning page is written when the lid opens, and a page that must be reachable while the laptop sleeps goes on the web. Read on only if you want work to happen while your laptop is shut, flat or in another country.

## The idea in one paragraph

A small Mac that stays on at home becomes the place where work happens, and your laptop and your phone become the places where you ask for it and hear back. The laptop can be shut; the morning page is still written, the Saturday check still runs, the weekly copy of the wiki's history is still made, and your phone buzzes when something is ready. This is the pattern Moblee was built around, and the rest of this page describes it.

## What you would need

**A Mac.** A base Mac mini is ample. It needs a screen and keyboard for the first day only.

**A place.** Steady power, a wired connection if you can, and somewhere it will not be unplugged by mistake. A small battery backup (a UPS) is worth considering.

**Three settings, and one decision.** In System Settings: never sleep, start up again after a power cut, and wake for network access. Automatic login lets it come back by itself after a power cut, but that needs FileVault, the disk encryption, switched off, which means anyone holding the machine can read its disk. Make that decision on purpose, for the place it lives in, and write it down. With FileVault on, it waits at the unlock screen after a power cut until someone types the password.

**Accounts you mostly have.** Claude on a paid plan; Obsidian Sync so the wiki is the same on both machines (not another sync tool: Syncthing, Dropbox and iCloud copy the wiki's history between Macs as well, and Moblee will not take on a wiki that arrives with its history), and never the iCloud Desktop folder, which background jobs cannot use; the ntfy app for alerts (Moblee's Alerts item); and a private network between your devices (Moblee's Reach item).

## How it fits Moblee

The always-on Mac uses the wiki you already have; it does not make a new one. The wiki reaches it first, by sync, and then Moblee on that Mac takes it on: open the Moblee app there and press **Use my wiki** on its first screen. It finds the wiki (or you choose its folder), checks that every file has arrived, gives the wiki a history of its own on that Mac, and sets that Mac up for it. Then, in conversation, move the jobs you want running all the time: you switch a built thing's job on there, by pressing its tile in the Moblee app on that Mac, and your assistant takes it off the laptop's schedule for you and says when it has. One rule holds: only one Mac edits the wiki at a time; the other leaves notes in `raw/`.

**What sync carries, and what each Mac keeps for itself.** Obsidian Sync carries the pages, and, once "Sync all other types" is switched on, the scripts and the version file too. It does not carry Claude's settings, the delete guard, the scheduled jobs or the wiki's history (the hidden `.git` folder), so each Mac has its own of each, and Moblee on each Mac keeps them.

## What it costs

A machine to look after. The things that go wrong are quiet: a job that stops without saying so, a permission macOS withdraws from a background program after an update, an external drive that drops off. Two habits cover most of it: every job alerts your phone when it fails (Moblee's jobs do), and once a month you ask your assistant to look at every job on the machine and say what is working and what is not.

## A setup order

1. On the laptop first, free of charge: get the wiki out of the Desktop, Documents and Downloads folders if it is in one (iCloud can hold those folders' files back from a job running on its own), and choose the Alerts item, so that the jobs you already have tell you when they fail.
2. On the laptop, update Moblee to the newest version, so the wiki it syncs is the newest too.
3. The Mac itself: first boot with a screen, the three settings and the FileVault decision, Tailscale (or your own network), Claude and Obsidian. Not Moblee yet.
4. The wiki on both, before Moblee on the new Mac: in Obsidian on **every** Mac, open Settings, then Sync, and switch on "Sync all other types" (without it the scripts and the version file never arrive). Let the wiki sync to the new Mac and wait until Obsidian says it has finished.
5. Now install the Moblee app on the always-on Mac and press **Use my wiki**. Choose the synced wiki and the same assistant as on the laptop. Moblee lists only wikis in the `Wiki` folder in your home folder and the vaults Obsidian knows about; it never looks in Desktop, Documents, Downloads or your Library folder, so a wiki in Desktop, Documents or Downloads is picked with "Choose a folder…". A wiki in iCloud Drive or another cloud-storage folder is not taken on: those copy the wiki's history between Macs, and two Macs saving into one copied history damage it. Nor is a wiki that arrives on this Mac with its history already inside it, wherever it sits, since only another sync tool brings one. Use Obsidian Sync with the wiki in the `Wiki` folder in your home folder instead. If the app says some of the wiki's files are not there yet, sync has not finished or "Sync all other types" is off on one of the Macs. Keep the one-writer rule from here on.
6. Move the jobs, one at a time, each with its alert, and watch each run once before moving the next.
7. The extras, when you want them: the Memory search item, Time Machine to an external drive, and spoken briefings of your own.

**If Moblee on that Mac already made a second wiki** (a folder called "Sam Wiki 2", say, beside the synced "Sam Wiki"), open the Moblee app there, open the More menu at the top of its home screen, choose **Settings…**, then press **Switch wiki…**. Choose the synced wiki. The app says it will stop using the second one, deletes nothing in it, and offers to switch off that wiki's automatic saves and tips too; that choice is already on when the second wiki was never used. The second wiki's folder stays where it is, for you to remove yourself once you are sure.

Nothing in this document installs or changes anything by itself; it is a plan to talk through with your assistant, a step at a time, with your yes before each.
