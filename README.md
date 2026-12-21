# falsifiable

Proof that a change does what it claims, for AI coding agents.

When your agent says it's done, falsifiable runs the tests it added or changed
on the code **before** the change and **after** it. A test that fails before
and passes after proves the change. A test that passes on both proves nothing,
however green it looks.

You get a short receipt: **proven**, **not proven**, **breaks tests** or
**couldn't check**, with the exact tests behind it. If there's no proof, the
agent is sent back once to fix its tests. Verdicts come from running your own
tests, never from a model.

For Claude Code, Codex and Cursor. Local only: no network, no account, no
model calls.

## Status

Design stage. Nothing is built yet. The decisions are in
[ADR 0001](docs/adr/0001-falsifiable.md), and the detailed rules behind them
in [docs/design](docs/design/).

## Why the name

Karl Popper: a claim is scientific only if some result could prove it false. A
test is evidence for a change only if it could fail without that change.

## License

Apache-2.0.
