// What `falsifiable status --json` prints, as the band keeps it.
export type Tone = 'good' | 'bad' | 'unsure' | 'quiet'

export type Status = {
  repo: string
  trusted: boolean
  mode: string
  last: { verdict: string; tone: Tone; summary: string; written: number | null } | null
  month: { proven: number; sourced: number }
  recent: Tone[]
}

declare module 'claude-code' {
  interface PluginState {
    falsifiable: { status: Status | null }
  }
}
