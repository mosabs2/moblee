# The tutor

Teaches the way from an idea to a working thing. Say "show me what it can do" to see the kinds of thing people build, or "I've got an idea" to start your own. Your assistant asks at most three questions, says which way fits and what it needs, then builds it with you one step at a time, saying after each step what it did and why. At the end it saves a short note, "How I built …", with the words to say next time.

It never builds by itself. Every step goes through the skill that already does that job (`build`, the companion's extras, the Hub), so there is one way of building, not two.

## The files

- **`SKILL.md`**, what the assistant reads.
- **`gallery.md`**, the kinds of thing people build: what started each one, roughly how long it took, what it costs, what it needs, and honestly how much of it Moblee does today.
- **`note-template.md`**, the shape of a "How I built" note, saved in the wiki's `wiki/How I Built/` folder.

Beside them, in the Moblee folder's `scripts/` and copied into each wiki's `scripts/` like the first-week tour: **`tutor.py`**, a small helper, Python 3.9 and nothing else. It keeps the wiki's Tutor page (`wiki/Wiki Operations/Tutor.md`: what has been built, tried and turned down), and gives the weekly tip.

## The weekly tip

After the first week, and at most once a week, your assistant may end the first answer of a day with one offer, fitted to what you have been doing. Say no and that tip is never offered again. Say "no more tips" and they stop; "tips back on" brings them back.

The tip comes from `scripts/tutor.py`, run by Claude when a conversation starts (a SessionStart hook, beside the first-week tour). It speaks only in a conversation started in the wiki, only after the tour is over and a week has passed since it began, only seven days after the last tip, and only in the day's first conversation. Its record is `~/.config/moblee/state/tutor.json`. Any error, and it says nothing. `python3 scripts/tutor.py --status`, run from the wiki, says when the next one is due. With ChatGPT there is no weekly tip yet.

## Tests

`tools/test-tutor.py` in the Moblee folder checks the weekly rule, the memory of a no, "no more tips", the Tutor page and Index line, and that the skill's trigger words do not take the companion's, and that the gallery names no person, place or private path.
