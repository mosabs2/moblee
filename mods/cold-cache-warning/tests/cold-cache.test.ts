import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'
import type { On, RenderElement } from 'claude-code'

const PLUGIN = 'cold-cache-warning'
const START = Date.UTC(2026, 9, 10, 9, 0)
const MIN = 60_000
const BAND = {
  plugin: PLUGIN,
  component: 'AbovePrompt',
  props: { hasSurvey: false, isWorking: false, maxRows: 10, bodyColumns: 100, scroll: { offset: 0, bodyRows: 10 }, view: {} },
} as const

const STATE_FILE = '/Users/test/.config/moblee/state/turn-end-commit.json'
const MINUTES_FILE = '/Users/test/.config/moblee/cache-minutes'
// Where the Claude app keeps a chat's title, beside the conversation of each id (1.1.0).
const TITLE_RE = /^\/Users\/test\/\.claude\/projects\/-vault\/([^/]+)\/custom-title\.json$/

// The chat as the engine and the app see it (1.1.0): the title of each conversation id, the
// current id, and the conversation's own history (the Messages row of the context breakdown,
// given only when a call asks for the breakdown). Mutable, so a test can move them mid-run: a
// /clear is the id moving and the app writing the title again under the new one.
type Chat = { titles?: Record<string, string>; id?: string; history?: number; ran?: string[] }

// The engine beneath the mod: a session of a given size, a store, a command registry, the
// commit record the companion script leaves at ~/.config/moblee/state/turn-end-commit.json, and
// the cache lifetime the owner may have written in ~/.config/moblee/cache-minutes. Every command
// that reaches the engine is kept in the chat's `ran`, so a test can show the mod runs none.
function world(
  on: On,
  tokens: number | undefined,
  store: Record<string, unknown> = {},
  commits?: Record<string, unknown>,
  minutesFile?: string,
  files: Record<string, string> = {},
  chat: Chat = {},
) {
  const clock = mock.clock(on, { now: START })
  mock.store(on, store)
  on('process.run', (_$, e) => ({
    value: { exitCode: 0, stdout: e.argv[1] === 'HOME' ? '/Users/test\n' : '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false },
  }))
  on('fs.read', (_$, e) => {
    if (e.path === STATE_FILE && commits !== undefined) return { value: JSON.stringify(commits) }
    if (e.path === MINUTES_FILE && minutesFile !== undefined) return { value: minutesFile }
    const title = TITLE_RE.exec(e.path)
    const named = title === null ? undefined : chat.titles?.[title[1] ?? '']
    if (named !== undefined) return { value: JSON.stringify({ customTitle: named }) }
    const extra = files[e.path]
    if (extra !== undefined) return { value: extra }
    return { deny: 'ENOENT' }
  })
  on('session.id', () => ({ value: chat.id ?? 'session-1' }))
  on('session.cwd', () => ({ value: '/vault' }))
  on('session.usage', (_$, e) => {
    const context: Record<string, unknown> = { tokens, window: 1_000_000 }
    if ((e as { breakdown?: unknown } | undefined)?.breakdown !== undefined && chat.history !== undefined) {
      context.breakdown = {
        categories: [
          { name: 'System prompt', tokens: 20_000, color: '', isDeferred: false, kind: 'used' },
          { name: 'Messages', tokens: chat.history, color: '', isDeferred: false, kind: 'used' },
          { name: 'Free space', tokens: 500_000, color: '', isDeferred: false, kind: 'free' },
        ],
        totalTokens: tokens ?? 0,
      }
    }
    return { value: { startedAt: START, context, rateLimits: [] } } as never
  })
  on('command.register', (_$, e) => ({ value: { command: e.name } }))
  on('command.run', (_$, e) => {
    chat.ran?.push(e.command)
    return { text: '' }
  })
  on('ui.render', ($, e) => h($.ui.resolve(e).Box, { key: 'engine-band' }) as RenderElement)
  on('session.start', () => ({ cwd: '/vault' }))
  on('session.end', (_$, e) => ({ sessionId: e.sessionId }))
  on('turn.complete', (_$, e) => ({ text: e.answer }))
  return clock
}

const reply = { answer: 'done', durationMs: 1000, isAborted: false, turnId: 't1', reason: 'answer' as const,
  usage: { input_tokens: 10, output_tokens: 50, cache_read_input_tokens: 180_000, cache_creation_input_tokens: 2000, model: 'claude-opus-5-5' } }

test('a big conversation idle past the hour shows the band on both surfaces; the next reply clears it', async ($, on) => {
  const clock = world(on, 190_000)
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)

  await clock.advance(59 * MIN)
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
    await ui.unmount()
  }

  await clock.advance(72 * MIN) // 2 h 11 min idle
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    const text = (await ui.find({ type: 'Text', text: /Cold start/ }))?.text ?? ''
    expect(text).toMatch(/2 h 11 min/)
    expect(text).toMatch(/about 190,000\s+tokens/)
    expect(text).toMatch(/about an hour on most plans/)
    await ui.unmount()
  }

  await $.turn.complete(reply)
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
  await ui.unmount()
})

test('a small conversation never warns, however long it waits', async ($, on) => {
  const clock = world(on, 30_000)
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(5 * 60 * MIN)
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
  await ui.unmount()
})

test('Got it hides the band until the next reply', async ($, on) => {
  const clock = world(on, 190_000)
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(90 * MIN)
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeDefined()
  await ui.press({ key: 'hide' })
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
  await ui.unmount()
})

test('a session resumed after a restart remembers its last reply from the store', async ($, on) => {
  const clock = world(on, 190_000, { 'last-reply:session-1': START - 3 * 60 * MIN })
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await clock.settle()
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect((await ui.find({ type: 'Text', text: /Cold start/ }))?.text ?? '').toMatch(/3 h/)
  await ui.unmount()
})

const askCache = ($: Engine) =>
  $.command.run({ command: 'cache', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 100 } })

test('/cache reports warm, then cold', async ($, on) => {
  const clock = world(on, 190_000)
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(20 * MIN)
  const warm = await askCache($)
  expect(warm.text).toMatch(
    /^Warm\. The last reply was 20 min ago\. The cache lasts about an hour on most plans, so it should hold for about 40 more min\./,
  )
  await clock.advance(60 * MIN)
  const cold = await askCache($)
  expect(cold.text).toMatch(/^Cold\. No reply for 1 h 20 min, longer than the cache holds — about an hour on most plans\./)
  expect(cold.text).toMatch(/about 190,000 tokens/)
})

const AT = (ms: number) => new Date(ms).toISOString()
const commitText = async ($: Engine) => {
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  const cold = await ui.find({ type: 'Text', text: /Cold start/ })
  const line = (await ui.find({ type: 'Text', text: /committed|commit/ }))?.text
  await ui.unmount()
  return { cold: cold !== undefined, line }
}

test('the band says the conversation is committed when the turn-end commit recorded it', async ($, on) => {
  const clock = world(on, 190_000, {}, { 'session-1': { state: 'committed', at: AT(START + 4000), own_left: [], other_left: [], reason: '' } })
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(75 * MIN)
  const { cold, line } = await commitText($)
  expect(cold).toBe(true)
  expect(line).toMatch(/^Everything from this conversation is committed, so it is safe to start a new one\.$/)
  const report = await askCache($)
  expect(report.text).toMatch(/Everything from this conversation is committed/)
})

test('files the commit check stopped are counted and the way forward given', async ($, on) => {
  const clock = world(on, 190_000, {}, {
    'session-1': { state: 'blocked', at: AT(START + 4000), own_left: ['wiki/log.md', 'wiki/Running.md'], other_left: [], reason: 'G6 dangling link' },
  })
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(75 * MIN)
  const { line } = await commitText($)
  expect(line).toMatch(/^2 files this conversation edited are not committed: the wiki's commit check stopped them\. In a new conversation, say "commit what the last conversation left"\.$/)
})

test('a page held back is never called committed', async ($, on) => {
  const clock = world(on, 190_000, {}, {
    'session-1': { state: 'committed', at: AT(START + 4000), own_left: [], other_left: [], staged_left: ['wiki/Running.md'], nested_left: [], reason: '' },
  })
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(75 * MIN)
  const { cold } = await commitText($)
  expect(cold).toBe(true)
  const report = await askCache($)
  expect(report.text).toMatch(/1 thing in the wiki was left alone and is not saved yet\./)
  expect(report.text).not.toMatch(/Everything from this conversation is committed/)
})

// (0.18.4) Files the commit check stopped and things left alone in the same reply: both are said,
// each in a whole sentence, whichever files were stopped and however the commit ended.
const MIXED: [string, Record<string, unknown>, string][] = [
  ['another file stopped, one thing left alone', { state: 'blocked', own_left: [], other_left: ['wiki/A.md'], staged_left: ['wiki/B.md'] },
    '1 other file in the wiki is not committed: the commit check stopped it. 1 thing in the wiki was left alone and is not saved yet. In a new conversation, say "what in my wiki is not saved yet, and why?".'],
  ["this conversation's own files stopped, two things left alone", { state: 'blocked', own_left: ['wiki/A.md', 'wiki/B.md'], other_left: [], staged_left: ['wiki/C.md'], nested_left: ['apps/x'] },
    '2 files this conversation edited are not committed: the wiki\'s commit check stopped them. 2 things in the wiki were left alone and are not saved yet. In a new conversation, say "what in my wiki is not saved yet, and why?".'],
  ['another file stopped, one folder held only as a pointer', { state: 'blocked', own_left: [], other_left: ['wiki/A.md'], staged_left: [], nested_left: [], markers: ['apps/x'] },
    '1 other file in the wiki is not committed: the commit check stopped it. 1 thing in the wiki was left alone and is not saved yet. In a new conversation, say "what in my wiki is not saved yet, and why?".'],
  ['a commit that did not finish, one thing left alone', { state: 'error', own_left: [], other_left: [], nested_left: ['apps/x'], reason: 'git was busy' },
    'The automatic commit after the last reply did not finish (git was busy). 1 thing in the wiki was left alone and is not saved yet. In a new conversation, say "what in my wiki is not saved yet, and why?".'],
  ['other files stopped, nothing left alone', { state: 'blocked', own_left: [], other_left: ['wiki/A.md', 'wiki/B.md'] },
    'Everything this conversation edited is committed. 2 other files in the wiki are not committed: the commit check stopped them. In a new conversation, say "commit what the last conversation left".'],
]
for (const [what, record, said] of MIXED) {
  test(`the band says all of what is not saved: ${what}`, async ($, on) => {
    const clock = world(on, 190_000, {}, { 'session-1': { at: AT(START + 4000), reason: '', ...record } })
    await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
    await $.turn.complete(reply)
    await clock.advance(75 * MIN)
    const { line } = await commitText($)
    expect(line).toBe(said)
  })
}

test('a record from an earlier reply, or none at all, adds nothing to the band', async ($, on) => {
  const clock = world(on, 190_000, {}, { 'session-1': { state: 'committed', at: AT(START - 10 * MIN), own_left: [], other_left: [], reason: '' } })
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(75 * MIN)
  const stale = await commitText($)
  expect(stale.cold).toBe(true)
  expect(stale.line).toBeUndefined()
})

test('no record file: the band is as before', async ($, on) => {
  const clock = world(on, 190_000)
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(75 * MIN)
  const none = await commitText($)
  expect(none.cold).toBe(true)
  expect(none.line).toBeUndefined()
})

// The record lives under ~/.config/moblee/, which both assistants share; nothing is read from or
// written to ~/.claude/.
test('a record left under ~/.claude is not read', async ($, on) => {
  const clock = world(on, 190_000, {}, undefined, undefined, {
    '/Users/test/.claude/state/turn-end-commit.json': JSON.stringify({
      'session-1': { state: 'committed', at: AT(START + 4000), own_left: [], other_left: [], reason: '' },
    }),
  })
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)
  await clock.advance(75 * MIN)
  const { cold, line } = await commitText($)
  expect(cold).toBe(true)
  expect(line).toBeUndefined()
})

// The cache's lifetime: one hour unless ~/.config/moblee/cache-minutes says otherwise.

test('with no setting the band waits the default hour', async ($, on) => {
  const clock = world(on, 190_000)
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)

  await clock.advance(55 * MIN)
  let ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
  await ui.unmount()

  await clock.advance(10 * MIN) // 1 h 5 min idle
  ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  const text = (await ui.find({ type: 'Text', text: /Cold start/ }))?.text ?? ''
  expect(text).toMatch(/1 h 5 min/)
  expect(text).toMatch(/longer than its cache holds — about an hour on most plans\./)
  await ui.unmount()
})

test('a cache lifetime the owner set is honoured by the band and by /cache', async ($, on) => {
  const clock = world(on, 190_000, {}, undefined, '30')
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)

  await clock.advance(10 * MIN)
  const warm = await askCache($)
  expect(warm.text).toMatch(
    /^Warm\. The last reply was 10 min ago\. The cache lasts about 30 min, as you have set it, so it should hold for about 20 more min\./,
  )
  let ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
  await ui.unmount()

  await clock.advance(25 * MIN) // 35 min idle: past the owner's half hour, short of the default
  ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  const text = (await ui.find({ type: 'Text', text: /Cold start/ }))?.text ?? ''
  expect(text).toMatch(/35 min/)
  expect(text).toMatch(/longer than its cache holds — about 30 min, as you have set it\./)
  expect(text).not.toMatch(/most plans/)
  await ui.unmount()

  const cold = await askCache($)
  expect(cold.text).toMatch(/^Cold\. No reply for 35 min, longer than the cache holds — about 30 min, as you have set it\./)
})

test('a longer cache lifetime the owner set keeps the band away until it has passed', async ($, on) => {
  const clock = world(on, 190_000, {}, undefined, '180\n')
  await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
  await $.turn.complete(reply)

  await clock.advance(120 * MIN) // 2 h idle: cold on the default, warm on the owner's three hours
  let ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
  await ui.unmount()

  await clock.advance(70 * MIN) // 3 h 10 min idle
  ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect((await ui.find({ type: 'Text', text: /Cold start/ }))?.text ?? '').toMatch(
    /3 h 10 min, longer than its cache holds — about 3 h, as you have set it\./,
  )
  await ui.unmount()
})

// Every way the setting can be wrong falls back to the hour rather than breaking the band.
for (const [label, contents] of [
  ['empty', ''],
  ['only spaces', '   \n'],
  ['not a number', 'an hour'],
  ['negative', '-30'],
  ['nought', '0'],
  ['not a whole number', '12.5'],
  ['absurdly long', '99999'],
  ['longer than a day', '1441'],
  ['a number with something after it', '30 minutes'],
] as const) {
  test(`a cache-minutes setting that is ${label} falls back to the hour`, async ($, on) => {
    const clock = world(on, 190_000, {}, undefined, contents)
    await $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
    await $.turn.complete(reply)

    await clock.advance(45 * MIN) // still warm on the default hour
    let ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
    expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
    await ui.unmount()

    await clock.advance(25 * MIN) // 1 h 10 min idle: cold on the default hour
    ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
    const text = (await ui.find({ type: 'Text', text: /Cold start/ }))?.text ?? ''
    expect(text).toMatch(/1 h 10 min/)
    expect(text).toMatch(/about an hour on most plans/)
    await ui.unmount()
  })
}

// The Front Desk (1.1.0): the sidebar setup's pinned chat, known by its title. No cold band; from
// about 30,000 tokens of its own history, a band offering the owner's own clear, and after a clear
// the one line to type so it reads its brief again. The mod runs no command, so it never clears anything.

const startVault = ($: Engine) => $.session.start({ cwd: '/vault', surface: 'desktop', isInteractive: true })
const bandText = async ($: Engine, pattern: RegExp, surface: 'terminal' | 'desktop' = 'desktop') => {
  const ui = await $.ui.mount({ ...BAND, surface })
  const text = (await ui.find({ type: 'Text', text: pattern }))?.text
  await ui.unmount()
  return text
}
const desk = (history: number, extra: Chat = {}): Chat => ({ titles: { 'session-1': 'Front Desk' }, history, ran: [], ...extra })

test('the Front Desk never gets the cold band, however long and big', async ($, on) => {
  const chat = desk(10_000)
  const clock = world(on, 400_000, {}, undefined, undefined, {}, chat)
  await startVault($)
  await $.turn.complete(reply)
  await clock.advance(10 * 60 * MIN)
  expect(await bandText($, /Cold start/)).toBeUndefined()
  expect(await bandText($, /Front Desk/)).toBeUndefined()
  expect(chat.ran).toEqual([])
})

for (const [label, titles] of [
  ['another title', { 'session-1': 'Front Desk notes' }],
  ['no title', {}],
] as const) {
  test(`a chat with ${label} is not the Front Desk and keeps the cold band`, async ($, on) => {
    const clock = world(on, 190_000, {}, undefined, undefined, {}, { titles, history: 47_000 })
    await startVault($)
    await $.turn.complete(reply)
    await clock.advance(75 * MIN)
    expect(await bandText($, /Cold start/)).toBeDefined()
    expect(await bandText($, /Front Desk/)).toBeUndefined()
  })
}

test('Front Desk below 30,000 tokens of history: no band at all', async ($, on) => {
  const clock = world(on, 190_000, {}, undefined, undefined, {}, desk(29_000))
  await startVault($)
  await $.turn.complete(reply)
  await clock.advance(3 * 60 * MIN)
  expect(await bandText($, /Front Desk|Cold start/)).toBeUndefined()
})

test('Front Desk from 30,000: the band offers the owner\'s own clear and the brief again, on both surfaces', async ($, on) => {
  const chat = desk(47_000)
  const clock = world(on, 190_000, {}, undefined, undefined, {}, chat)
  await startVault($)
  await $.turn.complete(reply)
  await clock.advance(3 * 60 * MIN)
  for (const surface of ['terminal', 'desktop'] as const) {
    const text = (await bandText($, /Front Desk\./, surface)) ?? ''
    // (1.1.1) Plain words: a long history, never a token count, and nothing said about what a
    // clear keeps. The one line to type after a clear comes last, word for word.
    expect(text).toMatch(/has a long history now/)
    expect(text).not.toMatch(/tokens/)
    expect(text).not.toMatch(/keeps the pin/)
    expect(text).toMatch(/type \/clear here/)
    expect(text).toMatch(/It is never cleared by itself\./)
    expect(text.endsWith('type this line so it knows its job again: read hub/recipes/sidebar-sorter/kit/front-desk-brief.md and do as it says')).toBe(true)
    expect(await bandText($, /Cold start/, surface)).toBeUndefined()
  }
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Button', key: 'clear' })).toBeUndefined()
  await ui.press({ key: 'desk-hide' })
  expect(await ui.find({ type: 'Text', text: /Front Desk/ })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /Cold start/ })).toBeUndefined()
  await ui.unmount()
  expect(chat.ran).toEqual([])
})

test('Front Desk: however long the history grows and the time passes, nothing is cleared by itself', async ($, on) => {
  const chat = desk(48_000)
  const clock = world(on, 300_000, {}, undefined, undefined, {}, chat)
  await startVault($)
  for (let k = 0; k < 5; k++) {
    chat.history = (chat.history ?? 0) + 40_000
    await $.turn.complete(reply)
    await clock.advance(3 * 60 * MIN)
  }
  expect((await bandText($, /Front Desk\./)) ?? '').toMatch(/has a long history now/)
  expect(chat.ran).toEqual([])
})

test('/cache on the Front Desk says what the band does and that only the owner clears it', async ($, on) => {
  const chat = desk(35_000)
  world(on, 190_000, {}, undefined, undefined, {}, chat)
  await startVault($)
  await $.turn.complete(reply)
  const report = await askCache($)
  expect(report.text).toMatch(/^Front Desk\. /)
  expect(report.text).toMatch(/its history is about 35,000 tokens/)
  expect(report.text).toMatch(/only \/clear, typed by you, clears it/)
  expect(chat.ran).toEqual([])
})

test('after the owner clears the Front Desk, the chat that follows gives them the line that brings its brief back', async ($, on) => {
  const chat = desk(52_000)
  const clock = world(on, 190_000, {}, undefined, undefined, {}, chat)
  await startVault($)
  await $.turn.complete(reply)
  // The owner types /clear: the conversation ends, and the app goes on under a new id, with the
  // chat's title written again beside it.
  await $.session.end({ reason: 'clear', sessionId: 'session-1', resume: { id: 'session-1' } })
  chat.id = 'session-2'
  chat.titles = { ...chat.titles, 'session-2': 'Front Desk' }
  chat.history = 0
  await clock.advance(5_000)
  for (const surface of ['terminal', 'desktop'] as const) {
    const text = (await bandText($, /Front Desk cleared\./, surface)) ?? ''
    expect(text).toMatch(/forgotten its brief\. Now type this line so it knows its job again: read hub\/recipes\/sidebar-sorter\/kit\/front-desk-brief\.md and do as it says$/)
  }
  // The reminder goes with the next reply, and the history is small again.
  await $.turn.complete(reply)
  expect(await bandText($, /Front Desk/)).toBeUndefined()
  expect(chat.ran).toEqual([])
})

test('a clear of another chat leaves no reminder, even on a Front Desk opened after it', async ($, on) => {
  const chat: Chat = { titles: { 'session-1': 'Weekly review' }, history: 52_000, ran: [] }
  const clock = world(on, 190_000, {}, undefined, undefined, {}, chat)
  await startVault($)
  await $.turn.complete(reply)
  await $.session.end({ reason: 'clear', sessionId: 'session-1', resume: { id: 'session-1' } })
  chat.id = 'session-2'
  chat.titles = { 'session-2': 'Front Desk' }
  chat.history = 0
  await clock.advance(30_000)
  expect(await bandText($, /Front Desk cleared/)).toBeUndefined()
})

test('a clear more than ten minutes old is not the one a Front Desk follows', async ($, on) => {
  const chat: Chat = { titles: { 'session-2': 'Front Desk' }, id: 'session-2', history: 1_000, ran: [] }
  world(on, 30_000, { 'desk-cleared:/vault': { at: START - 11 * MIN, oldId: 'session-1' } }, undefined, undefined, {}, chat)
  await startVault($)
  expect(await bandText($, /Front Desk/)).toBeUndefined()
})

test('the Front Desk is found by its title alone: a renamed chat loses its band at the next reply', async ($, on) => {
  const chat = desk(47_000)
  world(on, 190_000, {}, undefined, undefined, {}, chat)
  await startVault($)
  await $.turn.complete(reply)
  expect(await bandText($, /Front Desk\./)).toBeDefined()
  chat.titles = { 'session-1': 'Old routing chat' }
  await $.turn.complete(reply)
  expect(await bandText($, /Front Desk/)).toBeUndefined()
})
