# Security Policy

## Design safeguards

- Loopback-only TCP server (`127.0.0.1`) with optional constant-time Bearer token authentication (`ULTIMATE_ABLETON_TOKEN`).
- No unrestricted `exec()` or `eval()` endpoint is exposed. `lom_get` only traverses read-only paths starting at `song` and blocks private attributes.
- Cloud audio uploads fail closed behind both an environment flag and a per-clip consent check.

## Reporting a vulnerability

Do not open a public issue for security problems. Report them privately through GitHub Security Advisories at `https://github.com/nafianjaaay/ultimate-ableton-mcp/security/advisories/new`.

Include reproduction steps and sanitized logs without real tokens, local usernames, or audio files.
