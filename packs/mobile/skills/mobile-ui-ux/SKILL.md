---
name: mobile-ui-ux
description: Design, implement or review mobile app screens and flows for iOS, iPadOS and Android. Use for mobile layout decisions, screen specifications, navigation, responsive behavior, interaction states and accessibility reviews.
---

# Mobile UI and UX

Identify the user’s immediate decision, the information needed to make it, the next action and the safe way back. Preserve the product’s visual identity and platform conventions. Inspect existing components, design tokens and supported devices when available. State consequential assumptions if the platform or scope is unclear.

## Choose the work product

- **Design or specify.** Map the shortest successful journey and one recovery path. For a full specification, adapt the [screen brief](assets/Screen-brief.md) to each distinct task (for example under `specs/<feature>/`), replacing prompts with real copy and testable behavior. For a focused question, answer directly. If moving a template into a project, update its relative links for the destination or replace them with section names.
- **Implement.** Reuse the project’s native controls and tokens first. Express placement as constraints on the available window. Define which element wraps or moves when space runs out. Implement relevant loading, error, retry and restoration behavior in scope. Check the running result when available.
- **Review.** Start with observable issues ordered by impact on task completion, access and recovery. Give the location, evidence, consequence, smallest useful correction and a retest for each. Distinguish visible screenshot evidence from behavior requiring interaction. Keep a review read-only unless changes are requested.

## Select guidance by task

Read the relevant sections of the [field guide](references/Mobile-UI-UX.md).

| Question | Sections |
|---|---|
| What belongs first and how do users move between screens? | 01–03 |
| How should controls align, size, wrap or change on a tablet? | 04–06 and 12 |
| What pattern fits this screen or form? | 07–08 |
| What happens during failure, interruption or an update? | 09–10 |
| What should be tested and how should findings be prioritized? | 11–13 |
| What does a worked decision look like? | 14 |

Use the optional [offline layout lab](assets/Layout-lab.html) to demonstrate reflow for dense rows. Its measurements illustrate a single example. Choose breakpoints from the actual content and target platform. Treat house defaults as adjustable. Attribute platform requirements only when the guidance supports them.

## Check the result

For a layout, verify the narrowest supported width, larger text and long localized labels. For a flow, check return navigation, retained data, cancelled actions and a failed or interrupted operation. For interactive controls, check hit areas, accessible names, reading order, focus and alternatives to gestures. Select checks proportional to the request.

Report what was verified and what remains untested. Browser simulations cannot establish native behavior. Avoid using one product’s screen composition as a universal requirement.
