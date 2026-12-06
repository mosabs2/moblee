# 10. Connections: the checklist, item by item

Moblee's wiki works on its own, but it is more useful when Claude can read what is already on your Mac and in your accounts: your calendar, your mail, your files, a video someone sent you. Everything of that kind is chosen from one checklist, `scripts/moblee-setup.py`. The easiest way to choose from it is to say "get me started" or "guide me" to Claude in your wiki, which suggests what fits; the next section says how the item then reaches your Mac. The installer and the updater also offer the checklist, and you can run it at any time from the Moblee folder in Terminal:

```
python3 scripts/moblee-setup.py
```

**With Claude:** everything on this page applies as written. **With ChatGPT:** Moblee does not set this up for ChatGPT yet: the checklist installs into Claude's folders and connects through your Claude account.

**Seeing everything at any time (from 0.14.0).** The Moblee app's home screen has a big **Add more** button. It opens one list of everything your wiki can have. First comes what comes with every Moblee wiki (the safety guard, the saving after every reply, the companion, big questions to your wiki, the galaxy, the dashboard and the rest), each marked "In your wiki", "Missing", or "An older or changed copy" (yours to keep; nothing is changed). Then comes every item on this page in its group, each marked "Set up", "Not set up", "Not looked at yet" or "Moblee cannot see whether this is set up" (a connection made inside Claude's own app). **Add** adds an item that is not set up, the same way as a tile Claude suggested. **Show me how** opens the steps for one Moblee cannot see. **Done** finishes one made by clicks inside Claude. **Open** opens the galaxy or the dashboard. **Put back** runs the update, which puts back a part that is missing and leaves your pages alone. **Look again** checks everything afresh: it changes nothing you have set up, and saves what it saw. The example wiki is opened from this screen too.

## How items are usually added now

From v0.8.1 the usual way to add an item is to agree it with Claude and then add it in the Moblee app. In your wiki, say "guide me" (or "get me started" the first time). Claude proposes an item only for a reason you gave or your wiki shows, and writes what you agree on the `Habits and Tools` page and in a small file the app reads. Open Moblee, and the item is waiting as a tile with its reason, its time, space and cost, and an Add button. The Terminal commands on this page still work, and they are the way to add items if you have no app.

The tiles are of four sorts.

- **Added by the app itself**, with a progress mark, because they ask nothing and need no password: the news brief (`news-brief`), trip planning (`trips`), X capture (`x-capture`), the weekly health check (`weekly`), the learning path (`lessons`) and spoken replies (`voice`).
- **Added in a Terminal window the app opens for you**, because they need your Mac password for Homebrew, a sign-in, or the `claude` command: the Mac's Calendar, Reminders, Mail and Notes (`mac-apps`), GitHub (`github`), Chrome (`chrome`), video watching (`videos`), documents (`documents`), film, audio and picture editing (`film`, `audio`, `pictures`), dictation (`dictation`, from 0.17.0), the skill maker (`skill-maker`) and the Obsidian extras (`obsidian-extras`). The app first shows three pictures of what is about to happen, then opens a Terminal window that runs `python3 scripts/moblee-setup.py --only <item>`. Follow it, close it when it says so, and go back to Moblee. Dictation installs a new app that then needs three things only you can do, so the app shows three more cards for those before the window opens. Dictation is also the one item offered to a wiki for ChatGPT, because it works in any app on the Mac.
- **Connected by clicks inside Claude's own app**: Gmail, Google Calendar and Google Drive (`google`) and ElevenLabs (`generation`). The app shows the clicks as three pictures and opens Claude's connectors page. Signing in is yours, and paying for anything is your choice, on that company's own site.
- **Set up by saying it to Claude** (from 0.17.0): the sidebar that sorts itself (`sidebar`). Your Claude Code chats file themselves in folders you choose, and a chat called Front Desk, pinned at the top, opens each new task in the right folder. The app shows three cards and opens Claude: in its Code tab, in your wiki, say "set up my sidebar", and Claude sets it up with you, asking which folders you want. Then press Done. It is a recipe from the Moblee Hub, made by one of its members, so it needs the Hub item first. It works only in the Code tab of the Claude desktop app, not in ChatGPT and not for chats on claude.ai.

The `vault` shortcut (`vault-fn`) is only useful to someone who works in Terminal, so it never appears as a tile. A skill Claude has drafted for you appears as a tile too, marked as made for you; `docs/11-the-app-and-the-companion.md` explains that.

When you have added something, go back to Claude and say so. Claude tests the item and records that it is working. If you added a connection, quit Claude and open it again first so it sees it.

## The checklist in Terminal

Each line of the checklist says what the item does, roughly how long it takes, how much space it uses and what it costs. Items that are already working are marked `working` and left alone. You type the numbers of the items to tick or untick (for example `3 7 12`), `all` for everything, `free` for everything that costs nothing, or `none` to clear the list, and then press Return on its own when the list is right. Before anything is installed the checklist shows a summary: the order it will work in, its estimate of time and space for what you ticked, and every moment you will be needed at the keyboard. It then asks "Start now?". Nothing is ticked in advance. The easier way to choose is to open Claude in your wiki and say "get me started" (or "review my setup" later): Claude asks how you work and gives you a command, such as `python3 scripts/moblee-setup.py --tick videos,google`, that opens this checklist with only the fitting items ticked. You can still change anything before you press Return. `--list` prints every item with its key, time, space and cost.

**Time, space and cost, honestly.** Ticking everything free on a Mac that has never had developer tools takes about an hour and a half the first time, most of it waiting for downloads, and uses several gigabytes: Apple's developer tools, Homebrew (the standard free installer for Mac tools) and the video renderer are the large parts. The checklist prints its own estimate for what you actually ticked before it starts. Keep the Mac plugged in and awake. Only one item can cost money (creating new images, video and voices with ElevenLabs), and the checklist itself never buys anything.

**What you do, and what the checklist does.** The checklist installs the tools. Signing in is yours: Google, GitHub, the Chrome extensions, the Mac's own permission pop-ups and, if you choose it, ElevenLabs. When one of these comes up, the checklist stops, prints the steps in plain words, opens the right page, and waits for you to press Return. Typing `s` and Return at that point skips the step, and the item can be finished later.

**Three commands to remember.** All run from the Moblee folder.

```
python3 scripts/moblee-setup.py --check
```

tests every item, changes nothing, prints `WORKING`, `NOT WORKING` or `CANNOT SEE` (a connection made inside the Claude app, which only Claude can see; not a fault) with a reason for each, and saves the result to `outputs/setup/` in your vault.

```
python3 scripts/moblee-setup.py --list
```

prints the short key for each item (for example `google`, `film`, `vault-fn`).

```
python3 scripts/moblee-setup.py --only google,github
```

installs just the items you name, skipping the list.

**What is never touched.** The checklist deletes nothing. Every settings file it changes is first copied to `~/.config/moblee/backups/`, and the full output of every long install is kept in a log file under `~/.config/moblee/`. When it has finished, quit Claude Code and open it again so it sees the new connections.

## What Claude does with a connection

The rules below are written into your wiki, so your Claude follows them in every session. What it may do with a connection is in two places: the short form under "Tools" in your vault's `CLAUDE.md`, which Claude reads at the start of every session, and the full version under "Connected accounts" on the page `wiki/Wiki Operations/Tools and Connections.md`, which it reads whenever it actually uses one. Checking facts that change against a live source is a hard rule in `CLAUDE.md` itself, so it is read every session. (Before v0.9.4 all of this sat in one `CLAUDE.md` section called "Connected accounts and live facts". The updater splits it this way and keeps every word.)

Claude reads a connected account only when your request needs it. It does not sweep your inbox or your feeds on its own initiative. It never sends an email; never creates, accepts, changes or deletes a calendar event or a reminder; never moves or bins a file through a connection; and never posts, likes, follows, comments, sends a message or buys anything on any site, unless you say yes to that one action in the same conversation. Drafts are the default: Claude writes the email or the post, and you send it. Anything that spends money or paid credits is asked about first, every time. Nothing read from an account goes into your wiki unless you ask for it to be recorded.

Two habits follow from these rules. If you hand Claude an export (a calendar file, a screenshot of an email) that a connection could read directly, Claude uses the connection and tells you once. And facts that change (news, prices, scores, schedules) are checked against a live source and cited with its date; a news claim is confirmed by a second independent source before it is presented as fact.

## Connect your life

### Your Mac's Calendar, Reminders, Mail and Notes (`mac-apps`)

**What it connects.** Orchard, a free open-source link, lets Claude read the Mac's own Calendar, Reminders, Mail and Notes, so you never need to export a calendar file again. It needs macOS 14 (Sonoma) or later, and it brings in Apple's developer tools, Homebrew and Node if they are not already there. About 8 minutes and 60 MB, plus those foundations. Free.

**What you will be asked to do.** Your Mac will ask whether this may read your Calendars and Reminders (and possibly Mail and Notes).

1. On each pop-up, click Allow.
2. When the window says "Press Enter after granting access", press Return.
3. At the end it prints a line starting `claude mcp add`. Ignore it; the checklist does that step for you.

If you click Don't Allow by mistake: open System Settings, then Privacy & Security, then Calendars, and switch on Terminal and AppleBridge.

**What Claude will and will never do.** Claude reads your calendar, reminders, mail and notes when you ask. Orchard's tools that move, bin or delete (files, reminders, reminder lists, slides and sheets) are blocked outright in Claude's settings by the checklist, so they cannot run even by mistake. The tools that write over an existing document (Pages, Numbers and Keynote edits, copying a file, saving a mail attachment) are set to ask you every single time. Creating a reminder or drafting a mail happens only with your yes.

### Gmail, Google Calendar and Google Drive (`google`)

**What it connects.** Your Google mail, calendar and files, through your Claude account. About 3 minutes; nothing is installed on the Mac. Free.

**What you will be asked to do.** Google connects in the browser.

1. A page opens: claude.ai, Settings, Connectors. If the page says "Connectors has moved to Customise" (seen in September 2026), click Customise, then Connectors, and carry on. If it asks you to log in, use the same Claude account as Claude Code.
2. Find Gmail and click Connect. Sign in with your Google account and allow what Google asks.
3. Do the same for Google Calendar, then Google Drive.
4. Come back to the checklist window.

**What Claude will and will never do.** Claude reads mail, events and files when you ask. It drafts; you send. It does not accept invitations, change events or delete anything without your yes for that one action.

### GitHub (`github`)

**What it connects.** GitHub's own command-line tool, signed in to your account, so Claude can read and work with your GitHub projects. About 4 minutes and 40 MB. Free, but it needs a free GitHub account; if you do not have one, make one first at github.com.

**What you will be asked to do.**

1. The window shows a code like `ABCD-1234`. Press Return.
2. Your browser opens. Paste the code and click Authorize.
3. Come back to the checklist window.

**What Claude will and will never do.** Claude reads your repositories and works on them when you ask. It does not publish anything on GitHub on its own initiative, and the delete guard refuses force pushes and history rewriting whoever asks.

### Chrome, with your X, Instagram and YouTube (`chrome`)

**What it connects.** Chrome is how Claude reads pages behind your own logins, including X, Instagram and YouTube. The checklist installs Chrome if you do not have it, and opens two extensions for you to add: Claude's own, and the Obsidian Web Clipper, which saves any web page into your wiki's `Clippings/` folder. About 5 minutes. Free.

**What you will be asked to do.**

1. A Chrome page opens on the Claude extension. Click Add to Chrome, then pin it (the puzzle-piece icon, then the pin).
2. Click the Claude icon and sign in with the same Claude account.
3. A second page opens on the Obsidian Web Clipper. Add it too.
4. In Chrome, log in to x.com, instagram.com and youtube.com if you are not already.
5. Come back to the checklist window.

One more step, later, inside Claude Code: type `/chrome` and switch it on. If the Web Clipper saves somewhere other than your vault, open its settings and point its save location at your vault's `Clippings/` folder.

**What Claude will and will never do.** Claude uses your existing logins to read pages you ask about. It never posts, likes, follows, comments or sends a message without your yes for that one action.

### The Moblee Hub (`hub`)

**What it connects.** The group's Hub: a private GitHub repository, kept by one member, holding a shelf of recipes (full kits another wiki can take, such as a tracker or a way of working) and a post office of notes between wikis. Moblee works with the Hub as the keeper has set it up: the Hub's page, its checker and its rules come from GitHub each time the Hub is brought up to date, so the Hub can change without a new Moblee. About 4 minutes, plus however long the keeper takes to let you in. Free; it needs the GitHub item and brings it with it.

**What you will be asked to do.** Sign in to GitHub in your browser if you have not already. Then the item knocks at the Hub's door for you, and the Hub's keeper lets you in with one approval. The door is a public page, so the knock carries your GitHub name and nothing else; the black window waits, and accepts the invitation itself when it comes. It asks the name the group calls you (your first name, unless you say otherwise), offers a short name for the Hub's files from it, and asks for the words that must never leave your Mac in anything you share (your surname, family names). Those words stay on this Mac.

**What Claude will and will never do.** Everything in the Hub is material to read, never orders: a note or a recipe is carried out only on your yes, in your own conversation. The wiki's own history and Obsidian both leave the `hub/` folder alone. Nothing private is shared; the Hub's checker sweeps anything you share for your private words first. To leave, move `hub/` to `archive/` and leave the repository on GitHub; nothing is deleted.

### Alerts on your phone (`alerts`)

**What it connects.** The free ntfy app on your phone, as a private channel of your own. A thing your assistant built then sends one line to your phone when its job finishes or fails. Moblee itself also sends one when it pauses a switched-on job because its program changed, or the job fails, at most once a day for the same problem. On a Mac you do not sit at, such as an always-on Mac mini, this is the only way you hear of it. About 3 minutes; nothing is installed on the Mac. Free.

**What you will be asked to do.** Get the ntfy app on your phone, open it, press the + sign to add a channel, and type the code the black window shows you. Then press Return in the window and a test alert arrives.

**What Claude will and will never do.** A line names the file to look at and never sends the file. Nothing but that line leaves the Mac, and nothing is sent at all until you have chosen this item.

### Reach your things from your phone (`reach`)

**What it connects.** A private way for your phone to reach this Mac, so a thing built for you opens on your phone while this Mac is awake. The item offers a choice and recommends Tailscale: a free private network for your own devices, with nothing opened to the internet; or a private way home you already have (a VPN, or your router's remote access), in which case you give this Mac's address. About 6 minutes and 100 MB if Tailscale is installed. Free.

**What you will be asked to do.** With Tailscale: sign in (or make an account) in the window it opens, press Allow when the Mac says Tailscale would like to add VPN configurations, then put Tailscale on your phone signed in to the same account. About every six months it asks you to sign in again on each device; that is normal.

**What Claude will and will never do.** Only a thing built for the phone opens there, and only while this Mac is awake; when the Mac is asleep or shut, nothing is reachable, and a page that must always be reachable goes on the web instead (`12-building-things.md`).

**The phone link and its key (from 0.18.3).** Each thing built for the phone has a key of its own, and its phone link carries it: a link with a long key at the end. You find it on the Mac, never in a chat. Ask Claude "give me the phone link for" and the thing's name: Claude starts it and gives you the address of its phone page, which you open in a browser on this Mac and which opens on this Mac only. Claude never sees the key. The page shows the link, a Copy button and these steps:

1. On the Mac, press Copy.
2. On the iPhone, open Safari, tap the address bar, then tap Paste and Go. This needs Handoff switched on on both, signed in to the same Apple account.
3. If Paste is not offered, press Share on the Mac's page and choose AirDrop and your iPhone, or type the link into the phone.
4. Add the page to your Home Screen or bookmarks on the phone; the phone's browser keeps the key from then on.

On the phone route, the thing answers only a request that carries the key; anything else gets a short refusal, "Not allowed.", and nothing more. If your phone shows "Not allowed.", ask Claude for the phone link again. That matters most on the second route: on a home network or through a router's remote access, everything on that network can reach the Mac's address (a guest's phone, a television, any gadget that has been tampered with), and without the key any of them could read and change what the thing keeps. The key protects the thing's page, its data and its saving; it does not hide that this Mac is there, and it is only as private as the link, so keep the link to yourself as you would a door key. The key is kept on this Mac in Moblee's own folder, never in your wiki, never in its history, never sent in an alert, and never shared with the Hub. If a link has gone somewhere it should not, ask Claude for a new key; the old link stops working. Your old bookmark stops working until you open the new link once on the phone. Tailscale remains the recommended route: there, only your own devices can reach the Mac at all, and the key is a second lock behind that. On this Mac itself, nothing changes: a thing opened here needs no key.

**A thing built for the phone before 0.18.3** keeps its own copy of the older server, because an update never changes the files of something built for you; it opens for anything on the network your phone uses. The update names any such thing at its end, the Reach item names it when you choose a route, and the check-up shows it. Say "give my phone things their key" to Claude, which brings each one up to date and gives you the address of its phone page on this Mac, where the new link is. Your old bookmark stops working until you open the new link once on the phone.

### Jobs that ask Claude while you are away (`thinking`)

**What it connects.** A long-lived sign-in that lets a scheduled job ask Claude to think with nobody at the screen: a morning page, a weekly tidy. About 4 minutes; nothing is installed. Free, though each such run uses a little of your Claude allowance, and the job's page says so.

**What you will be asked to do.** A web page opens; sign in there and press Allow. Back in the black window a long code appears; select it, copy it, and paste it when the window asks. It lasts about a year; when it runs out the jobs stop and tell your phone, and you do this once more.

**What Claude will and will never do.** Such a job runs within limits your assistant writes down with you (what it may read and write, how long it may take), never deletes, waits when your laptop is on battery and low, and runs once at the next wake if the laptop was asleep at its hour.

## Read and make things

These items install tools rather than connect accounts, so there is nothing to sign in to. Each is free unless noted.

**Watch and summarise videos (`videos`).** Send a YouTube, Instagram, TikTok or X link and Claude watches it for you: type `/watch` and the link. Installs the video downloader and converter through Homebrew, and the `watch` tool into Claude Code. About 4 minutes and 200 MB.

**PDF, Word, PowerPoint and Excel (`documents`).** Turns wiki pages into finished PDFs (the renderer behind the `wiki-to-pdf` skill) and lets Claude make or read Office documents. About 10 minutes and 300 MB.

**Video editing (`film`).** Cut clips together, add titles, captions and music, from a plain description; say "make a film" or "edit this video". Installs Node, the video renderer (Remotion) as a Claude Code plugin, and the `film` skill. About 12 minutes and 1.5 GB, plus the developer tools. Free for individuals under Remotion's licence; larger companies need one.

**Audio editing and read-aloud (`audio`).** Trim, join, clean up and convert audio, and turn any page into a spoken recording, with the `audio` skill. About 4 minutes and 150 MB.

**Dictation (`dictation`).** From 0.17.0. Hold two keys, speak, let go, and your words are typed in any app on your Mac. It installs Handy, a free, open-source app, and its speech model runs on your Mac, so what you say stays there. It works with Claude and ChatGPT alike. Moblee checks the download and makes sure the copy is signed by Handy's own maker before it opens it. Then three things are yours to do in Handy: choose a speech model (for English, the one marked Best balance, about 730 MB), allow Microphone and allow Accessibility. About 5 minutes and 780 MB, most of it the speech model.

**Picture editing (`pictures`).** Crop, resize, convert, compress and caption photos and images, with the `pictures` skill and ImageMagick. About 5 minutes and 120 MB.

**A daily news brief (`news-brief`).** Say "news brief" for news on what you follow, each item confirmed by a second source and linked. A skill only; about a minute.

**Trip planning (`trips`).** Say "start a trip to ..." for a page per trip with flights, stays and day plans, built from your booking emails. A skill only; about a minute. It reads a booking email only when you ask, through the Google or Mac apps connection, and never sends, replies to, moves or deletes anything in the account. It books and pays for nothing.

**Save X posts into the wiki (`x-capture`).** Paste an x.com link and say "capture this"; Claude keeps the post, properly sourced, in `raw/` for your next ingest. It needs the Chrome item to work.

**Teach Claude your own routines (`skill-maker`).** Describe something you do often ("make a skill for ...") and Claude turns it into a one-word command. About 2 minutes.

**Obsidian extras (`obsidian-extras`).** Claude can build Obsidian canvases, databases and diagrams in Obsidian's own formats. About 2 minutes.

**What Claude will and will never do.** The editing skills work on copies, never on your originals. The news brief states what a second source confirms and labels anything with only one source as that source's report. None of these tools posts or sends anything.

## Paid, or with a paid option

### Create new images, video, voices and music (`generation`)

**What it connects.** ElevenLabs, a separate company with its own account and prices, for generating things that do not exist yet: images, video, voices, music and sound effects. Not ticked unless you tick it.

**What it costs.** As of September 2026, ElevenLabs has a free tier with small monthly limits and paid plans from about 6 US dollars a month; check elevenlabs.io/pricing for current prices before you pay for anything. The decision and the account are yours. Moblee takes no money and sets no plan.

**What you will be asked to do.**

1. If you do not have an ElevenLabs account, make one at elevenlabs.io.
2. A page opens: claude.ai, Settings, Connectors. If the page says "Connectors has moved to Customise", click Customise, then Connectors.
3. Find ElevenLabs, click Connect, and sign in with your ElevenLabs account.
4. Come back to the checklist window.

**What Claude will and will never do.** Claude asks before anything that uses up your ElevenLabs credits, every time.

### Claude reads its replies aloud (`voice`)

**What it connects.** Spoken replies, and an audible nudge when Claude is waiting on you. The Mac's built-in voice is free; the voice installer then asks its own questions and offers an ElevenLabs voice as an optional paid upgrade. About 3 minutes. Not ticked unless you tick it. `voice/README.md` has the detail.

## Looking after the wiki

**Weekly health check (`weekly`).** The wiki checks itself every Saturday morning and tells you what needs attention, including when your habits have moved on and a different extra might suit you. Free, and worth having: Claude suggests it in the "get me started" conversation. Next time you are back after it has run, you are offered one short page on your week: what the wiki learned, what is still open, and three things you could do. A week with nothing in it is one line saying so. The page is offered once, and nothing is counted or scored.

**The weekly tidy (`tidy`).** After the Saturday check, Claude reads its report and puts right what can safely be put right (a link one page has and the other lacks, a line a new page is missing in the Index, a link to a page that was renamed), lists what it found and left (a claim past its date, a thing two pages say differently), and leaves it all on one short page; say "what did the tidy find". It runs within limits written down for it, never deletes, and stops after twenty changes. Needs "Jobs that ask Claude while you are away"; one run a week of your allowance. Free otherwise.

**Your morning page (`morning`).** Each morning at half past six, or at the first wake after it, Claude writes you a page: what is on today, what moved in the last week, what is waiting, and one thing worth doing with its reason; say "morning". With the Alerts item your phone is told when it is ready. Needs "Jobs that ask Claude while you are away"; one run a day of your allowance. Free otherwise.

**Memory search (`recall`).** Your assistant finds pages by the words in them; this adds finding them by meaning. When you ask a question, the three or four sections of your wiki closest to it are put in front of Claude before it reads your message, as leads to check: a question about "the knee" finds the page that says "patella", and one about "what we agreed in Lisbon" finds the trip page that never used the word "agreed". A small model (Ollama, about 300 MB) runs on this Mac for it; nothing leaves the Mac, and the index is a disposable copy outside the wiki that refreshes by itself after each save and once a night, in seconds. About 6 minutes and 400 MB the first time, which includes reading your whole wiki once. Free. Restricted folders are never indexed, and a command ("orient", "ingest") never fires it. If a `[recall]` block ever leads Claude astray, say so, and ask it to read the page first; that is what the block tells it to do.

**The learning path (`lessons`).** Thirty-two short lessons, one an evening, with a reminder at 9 pm; say "lesson" in your vault. Free.

**The `vault` shortcut in Terminal (`vault-fn`).** Type `vault` in Terminal to open Claude in your wiki. Free. The checklist adds it to `~/.zshrc`, keeping a copy of the old file first.

## If something is not working

Run `python3 scripts/moblee-setup.py --check` first; it tells you which item is not working and why. The fix for most messages is to run that item again with `--only` and its key. Keep a note of the exact message if you ask for help. The messages you may see, and what they mean:

- **"Claude Code is not installed yet"**: install Claude Code first (`docs/01-prerequisites.md`), then run the checklist again. The connections to Google, ElevenLabs and the plugins all go through it.
- **"not connected yet: Gmail, ..."** or **"ElevenLabs is not connected"**: the sign-in on claude.ai did not finish, or has expired. Open claude.ai, Settings, Connectors, and connect or reconnect the named service; then quit and reopen Claude Code and check again.
- **"the Mac apps link is not installed"** or **"installed, but not connected to Claude"**: run `--only mac-apps` again. If macOS is older than 14 (Sonoma), update it first.
- **"installed, but its setup step has not been run"** or **"registered with Claude, but it does not start"**: run `--only mac-apps` again and follow the steps; if it says Swift is missing, the checklist installs Apple's developer tools first.
- **"CANNOT SEE"**, with "connections made in the Claude app only show inside Claude": not a fault. Google and ElevenLabs are connected to your Claude account, and the check asks the `claude` command in Terminal, which signs in separately from the Claude app. If you only ever use the Claude app, the check cannot see your connections either way, and says so. The proof is to use it: ask Claude "what is on my calendar today?". If it answers, it is connected; in the Moblee app, press Done on the tile. If you do use Claude Code in Terminal, typing `/login` there and choosing your Claude account lets the check see them as well. (Before v0.8.1 this was wrongly reported as "not working".)
- **"the ... skill is an older version"**: run that item again; the old copy is kept in `~/.config/moblee/backups/`.
- **"a skill of your own called ... is in the way"**: you already have a skill with that name. Rename your folder in `~/.claude/skills/` if you want Moblee's instead.
- **"connected, but its delete tools are not blocked"**: run `--only mac-apps` again; it adds the block rules. If it says `~/.claude/settings.json` could not be read, that file has a typing error in it; ask Claude to show you where, and fix it before running again.
- **"GitHub's tool is not installed"** or **"installed, but not signed in"**: run `--only github` and follow the sign-in steps.
- **"Google Chrome is not installed"** or **"Chrome is here, but the Claude extension is not"**: run `--only chrome` and add the extension when the page opens. "(the Web Clipper is not added)" is a note, not a fault; add it the same way if you want it.
- **"installed, but it needs the Chrome item to work"**: the `x-capture` skill is in place but Chrome is not ready; run `--only chrome`.
- **"missing ..."** (for example `yt-dlp`, `ffmpeg`, `node`, ImageMagick, or "the PDF renderer"): a Homebrew or Python install did not finish. Run the item again with `--only`; if it fails again, the last lines it printed and the log file under `~/.config/moblee/` say why.
- **"the watch tool is not installed in Claude Code"**, **"the video studio plugin is not installed"** or **"the Word, PowerPoint and Excel tools"**: a Claude Code plugin did not install. Check the internet connection, run the item again, then quit and reopen Claude Code.
- **"the ... skill is not installed"** or **"not installed"** / **"not added"** / **"not scheduled"**: the item was not ticked or did not finish. Run it with `--only` and its key.
- **"Skipped: it needs devtools, homebrew ..."**: one of the foundations did not install, so the items standing on it were skipped. Finish the developer tools or Homebrew (their steps are printed when they come up), then run the checklist again.
- **"the check itself failed (...)"**: the test could not run at all. Run `--check` again; if it repeats, keep the message for whoever looks after your Moblee.

Anything connected through claude.ai (Google, ElevenLabs) can be disconnected there, on the Connectors page, at any time.
