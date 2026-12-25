import { expect, test } from 'claude-code/testing'

const STATUS = {
  repo: 'invoice',
  trusted: true,
  mode: 'nudge',
  last: { verdict: 'proven', tone: 'good', summary: '1 of 4 touched tests fail without the change', written: 1 },
  month: { proven: 1, sourced: 5 },
  recent: ['unsure', 'bad', 'good'],
}

const BAND = {
  plugin: 'falsifiable',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 6,
    bodyColumns: 120,
    scroll: { offset: 0, bodyRows: 6 },
    view: {},
  },
} as const

type Run = { argv: readonly string[] }

// Stands for the engine: answers the session id and each `bin/falsifiable` call.
function engine(on: any, status: unknown, ran: string[][]) {
  on('session.id', () => ({ value: 's1' }))
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('process.run', (_: unknown, e: Run) => {
    const args = e.argv.slice(2)
    ran.push(args)
    const out =
      args[0] === 'status'
        ? JSON.stringify(status)
        : args[0] === 'receipt'
          ? '### falsifiable: proven\n'
          : `falsifiable: ${args[1]} for this session\n`
    return { value: { exitCode: 0, stdout: out, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
}

test('the band shows the last verdict on every surface', async ($, on) => {
  const ran: string[][] = []
  engine(on, STATUS, ran)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ type: 'Text', text: /^proven$/ }))?.text).toBe('proven')
    expect(await ui.find({ type: 'Text', text: /1 of 4 touched tests/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /1\/5 proven this month/ })).toBeDefined()
    expect(await ui.find({ key: 'trust' })).toBeUndefined()
    await ui.unmount()
  }
  expect(ran[0]).toEqual(['status', '--json', '--session', 's1'])
})

test('Mode switches this session to the next mode', async ($, on) => {
  const ran: string[][] = []
  engine(on, STATUS, ran)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'mode' })
  expect(ran).toContainEqual(['mode', 'report', '--session', 's1', '--band'])
  await ui.unmount()
})

test('an untrusted repository offers Trust', async ($, on) => {
  const ran: string[][] = []
  engine(on, { ...STATUS, trusted: false, last: null, recent: [] }, ran)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /not trusted/ })).toBeDefined()
  await ui.press({ key: 'trust' })
  expect(ran).toContainEqual(['trust', '--band'])
  await ui.unmount()
})

test('outside a repository the band stays out of the way', async ($, on) => {
  on('session.id', () => ({ value: 's1' }))
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('process.run', () => ({ value: { exitCode: 2, stdout: '', stderr: 'not inside a git repository', isStdoutTruncated: false, isStderrTruncated: false } }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /falsifiable/ })).toBeUndefined()
  await ui.unmount()
})

test('Receipt copies the PR-safe receipt', async ($, on) => {
  const ran: string[][] = []
  const copied: string[] = []
  engine(on, STATUS, ran)
  on('ui.copy', (_: unknown, e: { text: string }) => {
    copied.push(e.text)
    return { value: { isCopied: true } }
  })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  await ui.press({ key: 'receipt' })
  expect(ran).toContainEqual(['receipt', '--pr'])
  expect(copied).toEqual(['### falsifiable: proven\n'])
  await ui.unmount()
})
