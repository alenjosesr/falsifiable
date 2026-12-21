# Security

## Reporting a vulnerability

Please report security issues privately, through GitHub's
[private vulnerability reporting](https://github.com/alenjosesr/falsifiable/security/advisories/new),
not in a public issue. You should hear back within a week. Include the
version (`falsifiable --version`), what you did, and what happened.

## What falsifiable is designed to protect

- **Your working tree:** it is never written to. Runs happen in worktrees in a
  private cache folder, behind guards that refuse to reset or remove a folder
  that isn't one of falsifiable's own worktrees.
- **Your machine:** no tests run in a repository until you trust it with
  `/falsifiable trust` or `falsifiable trust`. Before that, only git objects
  are written. Nothing is sent over the network, except by an
  `install_command` you configure.
- **Whoever reads a receipt or the board:** test names and messages are
  escaped and cut short; the board runs no scripts and loads nothing.

## What it does not protect against

falsifiable catches shortcuts and honest mistakes. It is **not tamper-proof**
against an agent that has a shell: such an agent can edit receipts, its
interpreter, or switch falsifiable off from the shell (which the next receipt
records). Changes to falsifiable's own settings inside the checked change are
reported as **unverified**, but the trusted version of a check is a CI run of
`falsifiable check --strict` from your default branch's configuration.

Trusting a repository means its tests run with your permissions at the end of
each turn, outside the agent's permission prompts. Only trust repositories
whose tests you would run yourself.
