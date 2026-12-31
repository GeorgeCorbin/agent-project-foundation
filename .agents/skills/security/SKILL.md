---
name: security
description: >-
  Audit code changes for vulnerabilities, secret exposure, and unsafe defaults before
  merging. Use when touching authentication, authorization, shell execution, file I/O,
  parsing, network requests, dependencies, or user-controlled input.
---

# Security Audit

Treat every external input, pasted log, file path, and network payload as untrusted.

## Workflow

1. Map trust boundaries in the change: where untrusted input enters, how it is validated, and what privileged operations it reaches.
2. Check high-impact vulnerability classes:
   - **Injection**: shell commands (use argv lists, never `shell=True` with interpolated input), SQL (parameterized queries), HTML/template escaping.
   - **Path & SSRF safety**: reject `..`, symlinks, and unexpected schemes/hosts before file or HTTP operations.
   - **Auth & Access Control**: verify server-side authorization on every privileged action; fail closed on missing/invalid credentials.
   - **Secrets & Logs**: run `python3 tools/checks/secrets.py --all`; verify tokens, PII, and private keys never land in code, commits, or `.claude/` logs.
   - **Dependencies & Serialization**: avoid unsafe deserialization (`pickle`, `yaml.load`, `eval`) and flag newly added dependencies for approval.
3. Verify security regressions have unit tests covering the malicious or malformed input.

## Rules

- Never weaken a security guard or add a broad allowlist entry to make a check pass.
- Report concrete exploit paths and fixes, not generic checklists.

## Done

Done when every trust boundary in the diff has been inspected, `secrets.py` passes cleanly, and any security finding is fixed with a regression test or escalated to the user.
