// The falsifiable band: the last verdict, this month's proof rate and the mode, above the prompt.
// It only draws what `falsifiable status --json` says; every decision stays in the Python engine.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Status, Tone } from './types'

const status = atom({ plugin: 'falsifiable', key: 'status' } as const, null)

const TONE: Record<Tone, 'success' | 'error' | 'warning' | 'inactive'> = {
  good: 'success',
  bad: 'error',
  unsure: 'warning',
  quiet: 'inactive',
}
const NEXT_MODE: Record<string, string> = { nudge: 'report', report: 'off', off: 'nudge', strict: 'nudge' }

function cli($: EngineInterface, args: string[]) {
  return $.process.run(['python3', `${$.plugin.root}/bin/falsifiable`, ...args], { timeoutMs: 20_000 })
}

// Reads the status for this session; null outside a git repository or when python3 is missing.
async function refresh($: EngineInterface) {
  const ran = await cli($, ['status', '--json', '--session', await $.session.id()]).catch(() => undefined)
  let next: Status | null = null
  if (ran?.exitCode === 0) {
    try {
      next = JSON.parse(ran.stdout) as Status
    } catch {
      next = null
    }
  }
  await update($, status, () => next)
}

async function say($: EngineInterface, args: string[], fallback: string) {
  const ran = await cli($, args).catch(() => undefined)
  const line = (ran?.stdout || ran?.stderr || '').trim().split('\n')[0]
  $.ui.toast(line || fallback)
  await refresh($)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await refresh($)
    return started
  })

  // Idle comes after the Stop hook has written its receipt.
  on('session.state', async ($, e, next) => {
    const passed = await next(e)
    if (e.status === 'idle') await refresh($)
    return passed
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const s = await read($, status)
    // Quiet until there is something to say: no repository, a survey, or trusted with no check yet.
    if (s === null || e.props.hasSurvey || (s.last === null && s.trusted)) return next(e)
    const below = await next(e)

    const sid = await $.session.id()
    const mode = () => say($, ['mode', NEXT_MODE[s.mode] ?? 'nudge', '--session', sid, '--band'], 'falsifiable: mode not changed')
    const board = () => say($, ['board'], 'falsifiable: could not open the board')
    const trust = () => say($, ['trust', '--band'], 'falsifiable: could not trust this repository')
    const receipt = async (press: { surface: Parameters<EngineInterface['ui']['copy']>[0]['surface'] }) => {
      const ran = await cli($, ['receipt', '--pr']).catch(() => undefined)
      if (ran?.exitCode !== 0) return $.ui.toast('falsifiable: no receipt yet')
      const done = await $.ui.copy({ text: ran.stdout, surface: press.surface })
      $.ui.toast(done.isCopied ? 'falsifiable: receipt copied for the pull request' : `Copy failed: ${done.reason}`)
    }

    const { Box, Text, Button } = $.ui.resolve(e)
    const width = e.surface === 'terminal' ? e.props.bodyColumns : undefined
    const row = (
      <Box flexDirection="row" alignItems="center" gap={2} width={width}>
        {/* Only the summary gives way when the row is short: everything else keeps its width. */}
        <Box flexShrink={0}>
          <Text bold>falsifiable</Text>
        </Box>
        {s.last ? (
          <Box flexShrink={0}>
            <Text bold color={TONE[s.last.tone]}>
              {s.last.verdict}
            </Text>
          </Box>
        ) : (
          <Box flexShrink={0}>
            <Text dimColor>no checks yet</Text>
          </Box>
        )}
        {s.last && (
          <Box flexShrink={1} minWidth={0}>
            <Text dimColor wrap="truncate-end">
              {s.last.summary}
            </Text>
          </Box>
        )}
        {s.recent.length > 0 && (
          <Box flexDirection="row" flexShrink={0}>
            {s.recent.map((tone, i) => (
              <Text key={`r${i}`} color={TONE[tone]}>
                ▮
              </Text>
            ))}
          </Box>
        )}
        {s.month.sourced > 0 && (
          <Box flexShrink={0}>
            <Text dimColor>
              {s.month.proven}/{s.month.sourced} proven this month
            </Text>
          </Box>
        )}
        {!s.trusted && (
          <Box flexShrink={0}>
            <Text color="warning">not trusted</Text>
          </Box>
        )}
        <Box flexGrow={1} />
        {!s.trusted && <Button key="trust" plain label="Trust" onPress={trust} />}
        <Button key="mode" plain onPress={mode}>
          <Text color={s.mode === 'off' ? 'inactive' : 'suggestion'}>●</Text> {s.mode}
        </Button>
        {s.last && <Button key="receipt" plain label="Receipt" onPress={receipt} />}
        <Button key="board" plain label="Board" onPress={board} />
      </Box>
    )
    return below ? (
      <Box flexDirection="column">
        {row}
        {below}
      </Box>
    ) : (
      row
    )
  }).catch(($, e, next) => next(e))
}
