# Optional Domain Packs

Domain-specific skills, specs, templates, and tools live under `packs/<pack>/` so **non-matching projects stay lean and pay zero context-window tokens**.

## Available Packs

| Pack | Purpose | Contents |
| --- | --- | --- |
| `mobile` | Mobile app UI/UX design, implementation & review (iOS, iPadOS, Android) | `mobile-ui-ux` skill (`SKILL.md`), 14-section field guide (`references/Mobile-UI-UX.md`), reusable screen planning template (`assets/Screen-brief.md`), offline browser reflow tester (`assets/Layout-lab.html`), and OpenAI/Codex metadata (`agents/openai.yaml`). |

## How Packs Work

- **Not active by default**: Files inside `packs/` are not loaded by coding agents until enabled.
- **New mobile project**:
  ```sh
  python3 tools/workflow.py init --name "My App" --goal "..." --pack mobile --prune-packs
  ```
  Installs `mobile-ui-ux` into `.agents/skills/` (and syncs `.claude/skills/`), then removes `packs/`.
- **New non-mobile project**:
  ```sh
  python3 tools/workflow.py init --name "My API" --goal "..." --prune-packs
  ```
  Skips `mobile-ui-ux` completely and removes `packs/` so non-mobile projects carry zero mobile files.
- **Existing repository**:
  - Non-mobile (default): `python3 tools/workflow.py install "/path/to/repo"` (does **not** install `mobile-ui-ux`).
  - Mobile app: `python3 tools/workflow.py install "/path/to/repo" --pack mobile` (or `--pack auto` to auto-detect iOS/Android/React Native/Expo/Flutter).
- **Toggle anytime in an active repo**:
  ```sh
  python3 tools/workflow.py pack list
  python3 tools/workflow.py pack enable mobile
  python3 tools/workflow.py pack disable mobile
  ```
