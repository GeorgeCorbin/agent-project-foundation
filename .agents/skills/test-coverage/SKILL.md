---
name: test-coverage
description: >-
  Write high-signal behavioral tests and enforce coverage gates without vanity tests.
  Use when adding tests for new features, writing regression tests for bugs, fixing
  flaky tests, or closing coverage gaps reported by checks.json.
---

# Test Coverage & Contracts

Pin observable behavior so refactors stay safe and regressions fail loudly.

## Workflow

1. Identify the public contract and failure modes: happy paths, boundary values, invalid inputs, error propagation, and state transitions.
2. For bug fixes, write a failing regression test first (*red*) that reproduces the exact bug before editing production code.
3. Write isolated, deterministic tests:
   - Use temporary directories and fresh fixtures; never depend on external network, wall-clock races, or leftover global state.
   - Test through public interfaces rather than reaching into private helpers or mirroring implementation details.
4. Iterate fast with `python3 tools/checks/runner.py --mode changed`, then run the final coverage gate (`python3 tools/checks/coverage_gate.py` or `python3 tools/checks/runner.py --mode full`) and inspect uncovered lines.
5. For every uncovered branch, decide: add a test for the missing behavior, or delete dead/unreachable code.

## Rules

- Never write vanity tests that only call functions to inflate line counts without asserting behavior.
- Never lower `coverage.minLinePercent` in `checks.json` without explicit user approval.
- Mock only external boundaries (network, clock, OS hooks), not the unit under test.

## Done

Done when all tests pass deterministically, every new contract and edge case has a behavioral assertion, and line coverage meets or exceeds `checks.json`.
