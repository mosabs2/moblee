# 15. What runs by itself, and what it needs from you

Nothing in Moblee runs on a timer until you have chosen it, and everything that does is made for a laptop that is closed for much of the day: a job that missed its hour runs once at the next wake, however many days were missed, and says so in its own record. Here is the whole list, in the order most owners take it.

**A notice you may see when you switch one on.** Your Mac may say that “bash” or “python3” can run in the background. Those are two small programs of Apple's that Moblee's jobs are written for, and your Mac names the program and not Moblee. It is meant to be there: “bash” is the Saturday check, memory search's nightly refresh or the evening lesson reminder, and “python3” is the weekly tidy, the morning page or a job of something built for you. If you switch it off in your Mac's settings, that job stops running.

## Three things that come with every wiki

Three small things run without being chosen, and none of them runs on a timer. **The delete guard** runs each time your assistant is about to run a command. **The end-of-reply save** runs each time a reply finishes, and saves the wiki's history. **The first-week tour** (from 0.16.0, with Claude) runs when a conversation starts: on your first five days of use it asks your assistant to offer one thing the wiki can do at the end of its first answer that day, and after that it says nothing. It reads and writes one small file, `~/.config/moblee/state/first-days.json`, uses no network, and if anything goes wrong it stays silent rather than hold a conversation up. "Stop the tour" ends it early.

From 0.17.0 the end-of-reply save, the first-week tour and the commit gate (which checks every save) run from Moblee's own folder outside the wiki, `~/Library/Application Support/Moblee/runtime/<version>/`, and not from the wiki's `scripts/` folder. Your assistant may change a file in the wiki without asking, so code that ran from there could be changed and then run at every reply. Every file in Moblee's folder is checked against a list before it runs; if one has changed, nothing runs and the check-up says how to put it back (F73).

**The mail pass is not on this list.** It runs only when you say "orient", and only once you have said yes to it. Nor is the look for a newer Moblee. The app looks when you open it, and from 0.18.4 your assistant looks when you say "orient"; nothing looks at any other time. `docs/08-updating.md` says what each asks and when it speaks.

## The Saturday check

The wiki checks itself every Saturday morning (the "Weekly health check" item) and writes a report. From 0.12.0 the same run first makes **a copy of the wiki's whole history** as one file, outside the wiki, under Moblee's own folder, and keeps every week's copy. Nothing is ever removed, and when there are more than about six months of them, Check my wiki says how many and names the oldest. It is a second copy on the same Mac: for a copy somewhere else, choose the GitHub item and ask your assistant to keep the wiki's history in a private place of its own on GitHub, or let Time Machine do it.

## The weekly tidy

The Saturday report used to be read by nobody. The "Weekly tidy" item puts a job behind it: after the check, Claude reads the report and puts right what can safely be put right (a link one page has and the other lacks, the line a new page is missing in the Index, a link to a page that was renamed), lists what it found and left (a claim past its date, a thing two pages say differently, a claim still marked unverified), and leaves the whole of it on one short page in plain words. Say "what did the tidy find" to hear it.

It runs within limits written down for it, never deletes, and stops after twenty changes. It needs the "Jobs that ask Claude while you are away" item, and each run uses a little of your allowance.

It also does the one tidying move that needs no judgement: the working-state file your assistant reads at the start of every conversation grows a note at every refresh, and the tidy moves the old notes into an archive page, losing nothing, so every conversation starts a little cheaper. Until 0.17.2 this step never ran, because the tidy's limits did not allow it, and the tidy then stopped without saving. If you chose the weekly tidy before 0.17.2, choose it again in Add more and its limits gain this step, unless you have changed them yourself.

## The morning page

The "Your morning page" item writes you a page each morning, at half past six or at the first wake after it (ask your assistant to move the hour): what is on today, in your own terms; what moved in the last week on what you follow; what is waiting (the inbox, a job that failed); and one thing worth doing today, with its reason, if the record suggests one. It reads your daily notes, the working-state file, the last week of the log, the inbox and your jobs' own records, and nothing else. With the Alerts item, your phone is told when the job has finished, with the path of the job's answer file. Say "morning" to hear it.

## Alerts

With the "Alerts on your phone" item, the tidy and the morning page send one line to your phone when they finish or fail, naming the file to look at and never sending it. Without it, the same line is kept in each job's own record. The index refresh writes to its own record instead, and Check my wiki reads that.

**When the Saturday check does not finish**, a notification on this Mac says so (from 0.18.4), and a line goes to your phone too if you have chosen the Alerts item. Before, only its own log said it. Ask your assistant why, and it reads the log. The next check that finishes clears it. If you have switched off the alerts for your own jobs, this one is off too.

## Memory search's index

With the "Memory search" item, the index of your wiki's meaning refreshes in the background after every save that touched a page, and once a night at twenty to five or the next wake; only the sections that changed are read again, so an ordinary refresh takes seconds. It runs on this Mac alone and asks nothing of Claude. If the small model's program (Ollama) is not open, the refresh notes that and waits for the next one; the check-up says when an index has gone more than two weeks without one.

## What they cost

The Saturday check, the copy and the index refresh cost nothing. The tidy and the morning page each run Claude once: one run a week and one a day, which a Pro plan will notice and a Max plan will not; the item says so when it is offered, and nothing runs until you have chosen it.

## What they never do

Delete, move anything out of the wiki, rewrite history, or send anything but one line to your own phone. That line says the job finished or did not and names the file to read; it never carries anything Claude wrote. The tidy and the morning page read and write only inside your wiki and run one plain command at a time from the wiki's folder. They never change your wiki's copy of the Hub, Moblee's scripts or the dashboard's own files, the wiki's version file or templates, a hidden folder or your wiki's rules, and move single files only, never a folder. Every step Claude takes in them is checked against that before it happens, whatever the job's own limits say. They can change any other page in your wiki, including pages your assistant reads as instructions; the tidy and the morning page save their work, so your wiki's history shows what they changed and can undo it; edits you had not saved before a run are not kept there.

From version 0.17.2 they are also given only the tools that work needs (reading, writing and searching the wiki, and the one-command-at-a-time window onto it), where your version of Claude Code understands that list. Version 0.17.1 checked only some of Claude's tools. Jobs you switched on before are held to all of this as they are, with nothing to switch on again. Both wait when your laptop is on battery and low, and a failed run of either is recorded and alerted, never retried on its own. The Saturday check and the index refresh simply run again at their next time.
