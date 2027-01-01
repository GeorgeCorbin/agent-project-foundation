---
name: ratchet-files
description: >-
  Keep every source file under the checks.json token budget so agents and humans can
  read files whole in one pass. Use when pre-commit blocks a commit for file size,
  when auditing oversized files, or when splitting a large module by concept.
---

# Ratchet Files

A source file is over budget when its estimated tokens (`bytes / 4`) exceed `fileSize.maxTokens` in `checks.json`. The ratchet refuses new oversized files and stops existing oversized files from growing.

## Workflow

1. Audit the repository backlog:
   `python3 tools/checks/file_size.py --all`
2. Pick the blocking file (or largest file you are about to modify).
3. Find natural conceptual seams inside the file — split by responsibility, never by arbitrary line count.
4. Move each cohesive unit into its own focused module with clean imports, preserving existing public interfaces.
5. Use `python3 tools/checks/runner.py --mode changed` for fast inner-loop checks while splitting; verify behavior is unchanged with `python3 tools/checks/runner.py --mode full` as the final gate and commit the split on its own before making feature edits.

## Opting Out

Only if splitting would genuinely make a single atomic table or state machine harder to understand, add an inline pragma in the first 10 lines with a concrete reason:

```python
# @ratchet-files-ignore: single lookup table; splitting separates keys from semantics.
```

Report every opted-out file and its reason to the user. Never use the pragma to dodge a clean split.

## Done

Done when `python3 tools/checks/file_size.py --all` reports zero violations and all tests pass.
