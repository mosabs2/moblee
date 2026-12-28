// Cold-cache warning — a band above the prompt when a long conversation has gone cold.
//
// Claude keeps a long conversation cheap to carry on for a while after the last reply. That
// does not last — about an hour on most plans — and after it, the next message makes Claude
// read the whole conversation again. When that has happened to a conversation big enough to
// matter, a band above the prompt says so before anything is typed: how long it has been
// idle, and roughly how much would be re-read. The /cache command reports the same at any time.
//
// Nothing is ever sent anywhere, and no model call is ever made. No message is held, delayed or
// blocked, so a dictated message can never be lost.
//
// The band also says whether the wiki's work has been committed, so it is clear that the
// conversation is safe to leave for a fresh one. A companion script commits the wiki at the end
// of each reply and records what it did, per conversation, in
// ~/.config/moblee/state/turn-end-commit.json. The band reads that record; it never runs git.
//
// The cache's lifetime is not the same on every plan, so it can be set: put a whole number of
// minutes in ~/.config/moblee/cache-minutes and the band waits that long instead of the hour.
//
// The Front Desk (1.1.0). The sidebar setup, a recipe from the Moblee Hub, pins one chat titled
// "Front Desk" that opens each new task in its own chat. It is cold between tasks by design, and a
// fresh chat would read the same standing load, so the cold band is wrong there: that chat never
// gets it. What grows is its own history. From about 30,000 tokens of history a band says the
// history is long and offers the owner's own clear (/clear, typed by the owner), and gives the one
// line to type afterwards so the chat reads its brief again, because a cleared chat has forgotten
// it; after a clear the band gives that line again (1.1.1: plain words, no token count, and
// nothing claimed about what a clear keeps that has not been checked). The mod runs none of the
// app's commands, so it never clears anything and never acts by itself (the sidebar recipe's rule:
// a clear is always the owner's own act). The chat is known only by its title, read afresh for the
// current conversation each time; nothing is left in the wiki to mark it.

import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Cold, CommitNote, Desk } from '../types'

const DEFAULT_MINUTES = 60 // the cache's lifetime unless the owner has set their own
const MIN_MINUTES = 1
const MAX_MINUTES = 24 * 60 // longer than a day is not a cache lifetime; treat it as a slip
const MIN_TOKENS = 60_000 // below this a cold re-read costs too little to mention
const TICK_MS = 60 * 1000
const KEEP_MS = 30 * 24 * 60 * 60 * 1000 // last-reply times kept in the store this long
const PREFIX = 'last-reply:'
const DESK_TITLE = 'Front Desk' // the sidebar setup's pinned chat, known by its exact title
const DESK_SHOW = 30_000 // the Front Desk's own history, in tokens, from which the band offers a clear
const CLEARED = 'desk-cleared:' // in the store, per folder: a Front Desk was just cleared
const CLEARED_KEEP_MS = 10 * 60 * 1000 // a clear older than this is not the one the chat follows
const LOOK_AFTER_MS = [2_000, 5_000, 15_000, 30_000] // after a clear, when to look for the chat again

const lastReplyAt = atom({ plugin: 'cold-cache-warning', key: 'lastReplyAt' } as const, null)
const cold = atom({ plugin: 'cold-cache-warning', key: 'cold' } as const, null)
const isHidden = atom({ plugin: 'cold-cache-warning', key: 'isHidden' } as const, false)
const cacheMinutes = atom({ plugin: 'cold-cache-warning', key: 'cacheMinutes' } as const, DEFAULT_MINUTES)
const desk = atom({ plugin: 'cold-cache-warning', key: 'desk' } as const, null)
const isDeskHidden = atom({ plugin: 'cold-cache-warning', key: 'isDeskHidden' } as const, false)

export function idleText(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  if (h === 0) return `${m} min`
  return m === 0 ? `${h} h` : `${h} h ${m} min`
}

export function tokensText(n: number): string {
  const rounded = n >= 10_000 ? Math.round(n / 1000) * 1000 : n
  return String(rounded).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

// The lifetime the owner has set, in minutes. Anything that is not a plain whole number of
// minutes within reason — a missing file, an empty one, a word, a negative, nought, something
// absurd — falls back to the default rather than breaking the band.
export function parseMinutes(text: string | null | undefined): number {
  const trimmed = String(text ?? '').trim()
  if (!/^\d{1,5}$/.test(trimmed)) return DEFAULT_MINUTES
  const n = Number(trimmed)
  if (!Number.isInteger(n) || n < MIN_MINUTES || n > MAX_MINUTES) return DEFAULT_MINUTES
  return n
}

// How the band and /cache name the cache's lifetime. It differs between plans, so the default is
// given as a rough hour rather than as a fact; a lifetime the owner has set is given as theirs.
export function lifetimeText(minutes: number): string {
  return minutes === DEFAULT_MINUTES ? 'about an hour on most plans' : `about ${idleText(minutes)}, as you have set it`
}

const ASK = 'In a new conversation, say "commit what the last conversation left".'
const ASK_HELD = 'In a new conversation, say "what in my wiki is not saved yet, and why?".'

export function commitLine(c: CommitNote): string {
  const n = (k: number, word: string) => `${k} ${word}${k === 1 ? '' : 's'}`
  // (1.1.2) A page changed again while an earlier version waited to be saved, or a folder with a
  // history of its own, is left alone by the save, so it is never called committed.
  const held = c.held ? `${n(c.held, 'thing')} in the wiki ${c.held === 1 ? 'was' : 'were'} left alone and ${c.held === 1 ? 'is' : 'are'} not saved yet.` : ''
  if (held && ['committed', 'clean', 'held'].includes(c.state)) return `${held} ${ASK_HELD}`
  if (c.state === 'committed' || c.state === 'clean') {
    return 'Everything from this conversation is committed, so it is safe to start a new one.'
  }
  // (0.18.4) Whatever else is said, a thing left alone is said as well, and the words to say then
  // ask about all of it.
  const after = held ? `${held} ${ASK_HELD}` : ASK
  if (c.state === 'blocked' && c.ownLeft > 0) {
    return `${n(c.ownLeft, 'file')} this conversation edited ${c.ownLeft === 1 ? 'is' : 'are'} not committed: the wiki's commit check stopped ${c.ownLeft === 1 ? 'it' : 'them'}. ${after}`
  }
  if (c.state === 'blocked') {
    return `${held ? '' : 'Everything this conversation edited is committed. '}${n(c.otherLeft, 'other file')} in the wiki ${c.otherLeft === 1 ? 'is' : 'are'} not committed: the commit check stopped ${c.otherLeft === 1 ? 'it' : 'them'}. ${after}`
  }
  return `The automatic commit after the last reply did not finish${c.reason ? ` (${c.reason})` : ''}. ${after}`
}

// The one line the owner types after a clear, so the chat reads its brief again.
export const BRIEF_LINE = 'read hub/recipes/sidebar-sorter/kit/front-desk-brief.md and do as it says'
const BRIEF_AGAIN = `type this line so it knows its job again: ${BRIEF_LINE}`

// What the Front Desk's band says. It offers the owner's own clear, typed by the owner; the mod
// never runs one. No token count: "a long history" is what the owner needs to know.
export function deskText(d: Desk): string {
  if (d.cleared) return `It has forgotten its brief. Now ${BRIEF_AGAIN}`
  return (
    'This Front Desk has a long history now. Once the task in hand has been passed on, ' +
    'you can clear it: type /clear here. It is never cleared by itself. ' +
    `After a clear, ${BRIEF_AGAIN}`
  )
}

// The folder Claude Code keeps a project's conversations under: the project's path with every
// character that is not a letter or a digit turned into a dash.
export function projectSlug(cwd: string): string {
  return cwd.replace(/[^A-Za-z0-9]/g, '-')
}

const STATES = ['committed', 'clean', 'held', 'blocked', 'busy', 'error']
const STALE_MS = 2 * 60 * 1000 // a record written more than this before the last reply belongs to an earlier one

let homeDir: string | null = null // the owner's home folder, asked of the engine once per process
let statusPath: string | null = null // ~/.config/moblee/state/turn-end-commit.json, found at session start
let workDir: string | null = null // the conversation's folder, from session.start or asked of the engine

// The owner's home folder, or null if the engine would not say. Asked once and kept.
async function findHome($: EngineInterface): Promise<string | null> {
  if (homeDir === null) {
    const env = await $.process.run(['/usr/bin/printenv', 'HOME']).catch(() => undefined)
    const dir = env?.exitCode === 0 ? env.stdout.trim() : ''
    if (dir.startsWith('/')) homeDir = dir
  }
  return homeDir
}

// The conversation's folder: from session.start, or asked of the engine (a /clear starts no session.start).
async function findWorkDir($: EngineInterface): Promise<string | null> {
  if (workDir === null) {
    const dir = await $.session.cwd().catch(() => '')
    if (dir.startsWith('/')) workDir = dir
  }
  return workDir
}

// The chat's title, as the Claude app keeps it beside the conversation, or null when it has none.
// Only read, never written.
async function readTitle($: EngineInterface, id?: string): Promise<string | null> {
  const home = await findHome($)
  const dir = await findWorkDir($)
  if (home === null || dir === null) return null
  try {
    const path = `${home}/.claude/projects/${projectSlug(dir)}/${id ?? (await $.session.id())}/custom-title.json`
    const parsed = JSON.parse(await $.fs.read(path)) as { customTitle?: unknown }
    return typeof parsed.customTitle === 'string' ? parsed.customTitle.trim() : null
  } catch {
    return null
  }
}

// Is this chat the Front Desk? Only its own title says so, read afresh each time.
async function isDeskNow($: EngineInterface, id?: string): Promise<boolean> {
  return (await readTitle($, id)) === DESK_TITLE
}

// The conversation's own history in tokens: the Messages row of the engine's context breakdown,
// measured without a model call. Undefined when the engine gives no breakdown.
async function historyTokens($: EngineInterface): Promise<number | undefined> {
  try {
    const usage = await $.session.usage({ breakdown: 'summary' })
    return usage.context.breakdown?.categories.find(c => c.name === 'Messages')?.tokens
  } catch {
    return undefined
  }
}

// The Front Desk's band after a reply or at a session's start: shown from DESK_SHOW tokens of
// history, gone below it or on any other chat. A reminder after a clear stays until the next reply.
async function checkDesk($: EngineInterface, afterReply = false): Promise<void> {
  const current = await read($, desk)
  if (!(await isDeskNow($))) {
    if (current !== null) await update($, desk, () => null)
    return
  }
  if (!afterReply && current?.cleared) return
  const history = await historyTokens($)
  if (history === undefined || history < DESK_SHOW) {
    if (current !== null) await update($, desk, () => null)
    return
  }
  if (current === null || current.history !== history || current.cleared) {
    await update($, desk, () => ({ history, cleared: false }))
  }
}

// After a clear the chat goes on under a new conversation id. A chat titled Front Desk, under an
// id other than the one cleared, within ten minutes, takes the note the clear left and shows the
// line that brings its brief back, once. Any other chat leaves the note alone.
async function claimClear($: EngineInterface): Promise<void> {
  const dir = await findWorkDir($)
  if (dir === null) return
  const saved = (await $.store.get(CLEARED + dir).catch(() => undefined)) as { at?: unknown; oldId?: unknown } | undefined | null
  if (saved === undefined || saved === null) return
  if (typeof saved.at !== 'number' || (await $.clock.now()) - saved.at > CLEARED_KEEP_MS) {
    await $.store.delete(CLEARED + dir).catch(() => undefined)
    return
  }
  if (saved.oldId === (await $.session.id())) return
  if (!(await isDeskNow($))) return
  await $.store.delete(CLEARED + dir)
  await update($, desk, () => ({ history: 0, cleared: true }))
  await update($, isDeskHidden, () => false)
}

// Note that a Front Desk was cleared, so the chat that follows can remind the owner about its brief.
async function noteClear($: EngineInterface, oldId: string): Promise<void> {
  const dir = await findWorkDir($)
  if (dir !== null) await $.store.set(CLEARED + dir, { at: await $.clock.now(), oldId })
}

// What the turn-end commit recorded for this conversation's last reply; null when there is no such record.
async function commitNote($: EngineInterface, last: number): Promise<CommitNote | null> {
  if (statusPath === null) return null
  try {
    const all = JSON.parse(await $.fs.read(statusPath)) as Record<string, Record<string, unknown>>
    const entry = all[await $.session.id()]
    if (entry === undefined || !STATES.includes(String(entry.state))) return null
    const at = Date.parse(String(entry.at))
    if (Number.isNaN(at) || at < last - STALE_MS) return null
    const count = (v: unknown) => (Array.isArray(v) ? v.length : 0)
    return {
      state: entry.state as CommitNote['state'],
      ownLeft: count(entry.own_left),
      otherLeft: count(entry.other_left),
      held: count(entry.staged_left) + count(entry.nested_left) + count(entry.markers),
      reason: String(entry.reason ?? '').slice(0, 160),
    }
  } catch {
    return null
  }
}

// Is the conversation cold now? Writes `cold` only when the answer changes or the minutes move.
// The Front Desk is cold between tasks by design and never gets this band.
async function check($: EngineInterface): Promise<void> {
  const last = await read($, lastReplyAt)
  const current = await read($, cold)
  const isDesk = await isDeskNow($)
  if (isDesk) await claimClear($)
  else if ((await read($, desk)) !== null) await update($, desk, () => null)
  if (last === null || isDesk) {
    if (current !== null) await update($, cold, () => null)
    return
  }
  const idle = (await $.clock.now()) - last
  if (idle < (await read($, cacheMinutes)) * 60_000) {
    if (current !== null) await update($, cold, () => null)
    return
  }
  const tokens = (await $.session.usage()).context.tokens
  if (tokens === undefined || tokens < MIN_TOKENS) {
    if (current !== null) await update($, cold, () => null)
    return
  }
  const next: Cold = { idleMinutes: Math.floor(idle / 60_000), tokens, commit: await commitNote($, last) }
  if (
    current === null ||
    current.idleMinutes !== next.idleMinutes ||
    current.tokens !== next.tokens ||
    JSON.stringify(current.commit) !== JSON.stringify(next.commit)
  ) {
    await update($, cold, () => next)
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    // A session resumed after the app restarted has no state of its own yet: the store has its
    // last reply, so a conversation left overnight still warns on its first view.
    const id = await $.session.id()
    if (e.cwd.startsWith('/')) workDir = e.cwd
    const home = await findHome($)
    if (home !== null) {
      statusPath = `${home}/.config/moblee/state/turn-end-commit.json`
      // The owner's own cache lifetime, if they have written one down. Read fresh each session
      // so a change takes effect at the next one, and never allowed to throw.
      const set = await $.fs.read(`${home}/.config/moblee/cache-minutes`).catch(() => undefined)
      await update($, cacheMinutes, () => parseMinutes(set))
    }
    if ((await read($, lastReplyAt)) === null) {
      const saved = await $.store.get(PREFIX + id)
      if (typeof saved === 'number') await update($, lastReplyAt, () => saved)
    }
    const now = await $.clock.now()
    for (const key of await $.store.keys()) {
      if (!key.startsWith(PREFIX)) continue
      const at = await $.store.get(key)
      if (typeof at !== 'number' || now - at > KEEP_MS) await $.store.delete(key)
    }
    if (await isDeskNow($)) await claimClear($)
    await checkDesk($)
    await $.command.register({
      name: 'cache',
      description: 'Says whether this conversation is still cheap to carry on, or has gone cold and would be re-read in full.',
    })
    await check($)
    $.clock.every(TICK_MS, () => {
      void check($)
    })
    return next(e)
  })

  // A /clear ends the conversation with no session.start after it: the chat goes on under a new
  // id. When the chat cleared was the Front Desk, whoever cleared it (the band's button or /clear
  // typed by the owner), leave a note so the chat that follows reminds the owner about its brief,
  // and look for that chat a few times over the next half minute. Nothing is cleared from here.
  on('session.end', async ($, e, next) => {
    if (e.reason === 'clear') {
      await update($, cold, () => null).catch(() => undefined)
      await update($, desk, () => null).catch(() => undefined)
      await update($, lastReplyAt, () => null).catch(() => undefined)
      if (await isDeskNow($, e.sessionId)) {
        await noteClear($, e.sessionId).catch(() => undefined)
        for (const ms of LOOK_AFTER_MS) {
          $.clock.after(ms, () => {
            void claimClear($).catch(() => undefined)
          })
        }
      }
    }
    return next(e)
  })

  // Every reply on the main conversation refreshes the cache: note the time, clear the band.
  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && e.usage !== undefined) {
      const now = await $.clock.now()
      await update($, lastReplyAt, () => now)
      await update($, cold, () => null)
      await update($, isHidden, () => false)
      await update($, isDeskHidden, () => false)
      await $.store.set(PREFIX + (await $.session.id()), now)
      await checkDesk($, true)
    }
    return result
  })

  on('command.run', { command: 'cache' }, async $ => {
    if (await isDeskNow($)) {
      const history = await historyTokens($)
      const size = history === undefined ? 'its history is not measured yet' : `its history is about ${tokensText(history)} tokens`
      return {
        text: `Front Desk. It is quiet between tasks by design, so it gets no cold-start band; ${size}. From ${tokensText(DESK_SHOW)} a band offers a clear. It is never cleared by itself: only /clear, typed by you, clears it. After a clear, ${BRIEF_AGAIN}`,
      }
    }
    const last = await read($, lastReplyAt)
    if (last === null) return { text: 'No reply yet in this conversation, so there is no cache to keep warm.' }
    const minutes = await read($, cacheMinutes)
    const ttl = minutes * 60_000
    const idle = (await $.clock.now()) - last
    const tokens = (await $.session.usage()).context.tokens
    const size = tokens === undefined ? 'its size is not known yet' : `about ${tokensText(tokens)} tokens`
    if (idle < ttl) {
      const left = Math.max(1, Math.ceil((ttl - idle) / 60_000))
      return {
        text: `Warm. The last reply was ${idleText(Math.floor(idle / 60_000))} ago. The cache lasts ${lifetimeText(minutes)}, so it should hold for about ${left} more min. The conversation is ${size}.`,
      }
    }
    const note = await commitNote($, last)
    return {
      text: `Cold. No reply for ${idleText(Math.floor(idle / 60_000))}, longer than the cache holds — ${lifetimeText(minutes)}. The next message re-reads the whole conversation, ${size}.${note ? ` ${commitLine(note)}` : ''}`,
    }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey || e.props.isWorking) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)

    // The Front Desk's own band, in place of the cold one. It runs nothing: the clear is the owner's.
    const d = await read($, desk)
    if (d !== null && !(await read($, isDeskHidden))) {
      return (
        <Box flexDirection="column" gap={1}>
          <Text wrap="wrap">
            <Text bold>{d.cleared ? 'Front Desk cleared.' : 'Front Desk.'}</Text> {deskText(d)}
          </Text>
          <Button key="desk-hide" label="Got it" onPress={() => update($, isDeskHidden, () => true)} />
        </Box>
      )
    }

    const state = await read($, cold)
    if (state === null || (await read($, isHidden))) return next(e)
    const minutes = await read($, cacheMinutes)

    return (
      <Box flexDirection="column" gap={1}>
        <Text wrap="wrap">
          <Text bold>Cold start.</Text> No reply in this conversation for {idleText(state.idleMinutes)}, longer
          than its cache holds — {lifetimeText(minutes)}. Your next message makes Claude re-read all of it,
          about {tokensText(state.tokens)} tokens. For a new piece of work, a fresh conversation starts far smaller.
        </Text>
        {state.commit ? <Text wrap="wrap">{commitLine(state.commit)}</Text> : null}
        <Button key="hide" label="Got it" onPress={() => update($, isHidden, () => true)} />
      </Box>
    )
  })
}
