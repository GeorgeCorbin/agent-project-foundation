# Security Policy

## Secret Hygiene

- Never commit `.env` files, API keys, private keys, or credentials with passwords.
- Never paste secrets, tokens, or personal data into `.claude/tasks.md`, `.claude/decisions.md`, or pull request descriptions.
- Both pre-commit (`tools/checks/secrets.py`) and agent lifecycle hooks (`tools/hooks/safety_gate.py`) block hardcoded secrets and edits to protected files.

## Reporting a Vulnerability

If you discover a security issue in this template or a project derived from it:

1. Do **not** open a public issue with exploit details.
2. Use GitHub's **Security → Advisories → Report a vulnerability** (private vulnerability reporting) or contact the repository maintainer directly.
3. Include reproduction steps, affected files, and suggested remediation if known.
