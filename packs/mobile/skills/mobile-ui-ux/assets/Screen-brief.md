# Screen brief — [screen name]

Duplicate this file for each distinct destination or task. Replace bracketed prompts. Use the [field guide](../references/Mobile-UI-UX.md) for defaults. Mark inapplicable rows with a short reason.

## 1. Purpose

- **User and situation** — [Who, when, constraints]
- **Question answered on arrival** — [One sentence]
- **First read** — [Actual content, including a realistic long example]
- **Next action and success** — [Verb and observable result]
- **What must remain visible for a safe decision** — [Cost, scope, identity, freshness]
- **Out of scope** — [What belongs elsewhere]

**Journey** — [Entry → choice → commitment → confirmation. What carries forward and what becomes invalid when an earlier choice changes?]

## 2. Navigation

| Path | Expected behavior |
|---|---|
| Launch or parent | [Entry and selected state] |
| Deep link | [Success, missing object, signed out] |
| Back, Close or Cancel | [Destination, focus, unsaved edits] |
| Switch tab or resize | [Selection, stack, draft and scroll restoration] |
| Completion | [What updates and where the user lands] |

## 3. Composition

~~~text
System navigation     [Title / scope]        [Commands]
First answer          [Actual content]
Evidence              [Actual content]
Action                [Specific verb or row behavior]
Secondary sections    [Order]
Bottom area           [Reserved controls or none]
~~~

| Element | Anchor and size rule | Text role and sample | Reflow or overflow | Tap and spoken behavior |
|---|---|---|---|---|
| [Title] | | | | |
| [Primary content] | | | | |
| [Action] | | | | |
| [Supporting content] | | | | |

- **Width budget** — [Available width minus insets, fixed columns and gaps. Which element moves first?]
- **Vertical budget** — [Scroll owner, bottom inset, keyboard and last control]
- **Wide and short windows** — [Pane behavior, retained selection, collapsed elements]
- **Platform differences** — [iOS, Android and version fallbacks]
- **Exceptions** — [Default changed, rationale and evidence]
- **Media** — [Aspect ratio, focal point, accessible description and fallback]
- **Control states** — [Pressed, focused, selected, unavailable, pending and cancelled]
- **Gestures** — [Conflict with scrolling or Back, visible alternative and undo]

## 4. State contract

| Condition | Exact copy and visible content | Available action and next state | Focus or announcement |
|---|---|---|---|
| First visit or no data | | | |
| Loading or refreshing | | | |
| Ready | | | |
| No matches | | | |
| Offline or stale | | | |
| Partial or total failure | | | |
| Denied or revoked access | | | |
| Invalid input | | | |
| Saving or unknown outcome | | | |
| Success or undo | | | |
| Interrupted or resumed | | | |
| Session expired or account changed | | | |
| Partial success or conflicting edits | | | |

- **Freshness** — [Source, update interval, expiry, stale behavior]
- **Repeated actions** — [Prevent duplicates and reconcile uncertain results]
- **Motion and feedback** — [Trigger, final state, reduced-motion alternative]
- **Privacy** — [Sensitive data, previews, storage and sign-out behavior]

## 5. Acceptance

- [ ] Given [starting state], when [action], then [visible and spoken result].
- [ ] Given [failure], when [retry or exit], then [preserved data and recovery].
- [ ] Given [narrowest window and largest text], then [specific reflow and reachable action].
- [ ] Given [right-to-left locale and long content], then [reading order and full identifiers].
- [ ] Complete [the field guide checks](../references/Mobile-UI-UX.md#13-acceptance-tests).

**Usability task** — [A realistic goal without naming UI controls]

## 6. Review record

**Test context** — [Version, device, window, text size, locale and assistive technology]

| Priority | Steps and evidence | Expected result | Fix and retest |
|---|---|---|---|
| [Blocker, major or minor] | | | |

**Still unverified** — [Behavior requiring a build, device or representative user]
