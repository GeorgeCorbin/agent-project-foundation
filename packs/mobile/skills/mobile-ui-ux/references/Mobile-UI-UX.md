<!-- @ratchet-files-ignore: unified 14-section mobile UI/UX reference specification indexed by section anchors from SKILL.md and Screen-brief.md -->
# Mobile UI and UX field guide

An iPhone-first design specification for building and reviewing mobile apps. Use it alongside the [screen brief](../assets/Screen-brief.md) and the [interactive layout lab](../assets/Layout-lab.html). The lab runs locally in a browser.

**Start with the decision the user needs to make.** In a tracking app that might be “Do I need to leave now?” In a document editor it might be “Where did I stop writing?” Give the answer the strongest position. Keep the next action close and let people inspect the evidence on demand.

| When you need to… | Go to |
|---|---|
| Choose what stands out | [01 · Visual hierarchy](#01-visual-hierarchy) |
| Choose a structure | [02 · Screen planning](#02-screen-planning) and [03 · Navigation](#03-navigation) |
| Set positions and dimensions | [04 · Geometry](#04-geometry) and [05 · Typography and surfaces](#05-typography-and-surfaces) |
| Build a screen | [06 · Components](#06-components) and [07 · Screen recipes](#07-screen-recipes) |
| Specify behavior | [08 · Input and consent](#08-input-and-consent), [09 · States](#09-states) and [10 · Feedback](#10-feedback) |
| Adapt and test | [11 · Accessibility](#11-accessibility), [12 · Platforms](#12-platforms) and [13 · Acceptance tests](#13-acceptance-tests) |
| See a complete example | [14 · Worked example](#14-worked-example) |

## How to interpret the rules

- **Platform guidance** is linked to Apple, Android or W3C documentation. Follow the platform component’s behavior on the OS you support. Recheck the linked guidance when changing deployment targets.
- **House defaults** are the recommendations in this guide unless explicitly attributed. Adopt them as a starting design system. Replace a default when real content, a native component or a usability test calls for it. Record exceptions in the screen brief.

## 01 Visual hierarchy

Apple’s [layout guidance](https://developer.apple.com/design/human-interface-guidelines/layout) emphasizes reading order, safe areas and adaptation. The [iPhone product page](https://www.apple.com/iphone/) shows how repeated placement helps people compare options. Apply that consistency to everyday tasks. A frequently opened utility should usually spend its first screenful on useful content.

| User question | Arrangement | When to change it |
|---|---|---|
| What happens next? | Give the first comparison value a stable leading column, the item name the widest column and status a predictable edge. Place supporting facts below the name. | For a contact picker, lead with names. Drop a time column if it would add noise. |
| Which place is this? | Place a selection panel over the lower part of a map. Put map controls on the exposed map and the scope, search and results inside the panel. | If geography adds no decision value, start with a list. |
| Whose information am I seeing? | Keep the layout stable when moving between personal and shared data. Put the selected person or account beside the title and repeat it at consequential actions. | Separate destinations when switching changes the entire workflow. |
| What changed over time? | Put period and scope above a chart. Keep the summary beside it and update all values together. | When exact comparison matters most, lead with a table. |
| Which option should I choose? | Repeat the same attributes in the same order, with comparable units and nearby actions. | If items require different decisions, separate them into groups and explain the difference. |

### A quick hierarchy exercise

Write a row in plain language before drawing it. “In 18 minutes, the design review starts in Room 5. The room changed.” A person scanning for urgency needs the time. Someone finding a particular meeting needs the title. Someone already walking needs the changed room. Use that difference to design the list, search result and live status.

| Surface | First read | Second read | Available on demand |
|---|---|---|---|
| Today list | 18 min | Design review · Room 5, changed | Attendees and agenda |
| Search result | Design review | Today, 10:30 · Room 5 | Match in agenda text |
| Live status | Room changed to 5 | Design review · starts in 18 min | Directions and event details |

## 02 Screen planning

Write one sentence per screen. “While ___, I need to ___ so I can ___.” Decide what needs to be visible before the first scroll. At large text sizes, preserve the order and allow scrolling.

1. **Identify the object.** Use the name people recognize, such as “Kitchen renovation” or “June statement”. Show account and date scope if a mistake could affect the wrong item.
2. **Choose the first answer.** Pick one value, piece of content or workspace. A reader may need the article itself. A timer needs remaining time. A camera needs a clear viewfinder.
3. **Choose the next action.** Promote a single action when one clearly dominates. A browsing screen can have no prominent button. On a list, opening a row may already be the primary action.
4. **Reveal useful evidence.** Place the facts needed to trust the answer beside or immediately below it. Move history, technical detail and infrequent controls deeper.
5. **Define return and failure.** Describe how people back out, resume, retry or undo before arranging the happy path.

| Dominant task | Start with | Avoid |
|---|---|---|
| Resume ongoing work | Last safe position and visible document identity | A welcome dashboard on every launch |
| Check a changing condition | Status, affected object, freshness and consequence | A decorative graph ahead of an urgent change |
| Find one item among many | Search or a predictable list with meaningful sections | A different card composition for each item |
| Compare candidates | Consistent attributes, units and alignment | Requiring a separate detail visit per comparison |
| Create or edit | The working surface, current selection and clear exit | A modal for each field |
| Commit a consequential action | Recipient, amount or scope, consequences and specific verb | A vague “Continue” at the point of commitment |

**Content budget.** Rank each element as needed now, useful for verification, or occasional. Hide the occasional group first. If removing an element changes the decision or hides a cost, restore it. When space runs out, move secondary content down before shrinking the primary content.

### Plan the whole journey

For a multi-screen task, map the shortest successful route before styling individual screens. Mark each step as a destination, a change within the current view, or a temporary task. Two screens with the same question and the same actions often belong in one view with a filter.

| Step in a reservation | What must carry forward | What happens on interruption |
|---|---|---|
| Find a place | Query, date, party size, result position | Return to the same search and recheck availability. |
| Choose a time | Place, local date and time, price | Keep the choice visible if the slot expires. Offer alternatives. |
| Review | Full terms, final total, recipient and explicit booking action | Restore the draft. Require a fresh decision if the terms changed. |
| Confirm | Server-confirmed reference and route to the booking | Resume the confirmed record. If the outcome is still unknown, check it before allowing another submission. |

Design the reverse path too. Editing the date should invalidate only dependent choices. Explain why a selected slot was cleared and preserve unrelated input.

## 03 Navigation

Use the smallest structure that preserves orientation. [Apple’s tab bars](https://developer.apple.com/design/human-interface-guidelines/tab-bars) switch between destinations. [Toolbars](https://developer.apple.com/design/human-interface-guidelines/toolbars) hold commands for the current view. [Sheets](https://developer.apple.com/design/human-interface-guidelines/sheets) support focused tasks and, in some cases, interaction with the underlying view.

| Relationship | Presentation | Position and return behavior |
|---|---|---|
| One main activity | Single navigation stack | Start at the task. Put settings behind a clearly named control. |
| Several frequently revisited areas | Native tabs, initially try 3–5 if the content warrants them | Keep labels, order and availability stable. Restore each stack, filter and scroll anchor on return. |
| Parent to child | Push detail | Let the system supply Back at the leading edge and the platform back gesture. Return to the same item. |
| Same collection, different subset | Segmented control for a few short choices, menu for longer choices | Place directly above affected content. Preserve the selected scope and expose a clear reset. |
| Brief independent task | Modal sheet | Identify the task. On iOS use leading Cancel and trailing confirmation where applicable. Restore focus to the invoker. |
| Interactive map or canvas plus details | Nonmodal panel | A compact position shows selection, an expanded one shows details. Offer a visible expand control as well as dragging. |
| Immersive capture or long creation | Dedicated workspace or full-screen presentation | Keep a visible exit, preserve drafts and explain save behavior. |
| A few contextual commands | Menu beside the affected object | Keep frequent or time-critical actions visible. Give long-press actions a visible route. |

### Routing contract

- **Launch.** Resume meaningful work when safe. After sign-out or account change, clear private history and revalidate access before restoring an object.
- **Deep link.** Resolve identity and permission first. Open the exact item under its natural parent. Give a useful route to the parent even on a cold launch. For unavailable items, say what happened and offer the current collection.
- **Dismissal.** Back moves up the hierarchy. Close ends a presentation. Cancel abandons pending changes. Done finishes a task. Use a specific verb such as “Book” when it commits a real-world action.
- **Unsaved work.** Make gesture dismissal and button dismissal follow the same policy. Save a draft when appropriate. Otherwise ask only when work would be lost and offer “Keep editing”.
- **Search.** Preserve the query on a detail round trip. Cancel pending requests when the query changes and ignore late results from older queries. Keep search and filter scope visible together.

## 04 Geometry

**Measure from the available container.** A screen’s physical dimensions include areas you may not be able to use. Let the system position bars, keyboard, safe areas and sheet chrome. Extend backgrounds and scrollable content where appropriate. Keep essential controls, focused fields and final rows reachable in the unobscured area.

### Starting scale for custom iOS layouts

These are house values in logical points. Use system margins and native component metrics when supplied. Apply each inset once. A grouped list usually already has an outer gutter.

| Token | Start | Relationship |
|---|---:|---|
| space.micro | 4 | Value to unit, title to tightly bound caption |
| space.related | 8 | Icon to text, related controls or field to hint |
| space.item | 12 | Row content to top and bottom, column gap |
| space.group | 16 | Custom phone gutter, panel padding or related blocks |
| space.section | 24 | Between sections with different purposes |
| space.chapter | 32 | Major change of subject in long editorial content |
| target.ios | 44 × 44 | House floor for custom interactive hit areas, including icon buttons |
| action.height | 50 minimum | Custom full-width commitment button, grow for text |
| radius.group | 16 | Optional custom grouped surface. Use a continuous corner where available. |
| rule | 1 physical pixel | Optional separator, aligned with the text it separates |

Apple’s [accessibility table](https://developer.apple.com/design/human-interface-guidelines/accessibility) lists **44 × 44 pt as the iOS default** and 28 × 28 pt as the minimum control size. This guide deliberately targets at least 44 × 44 for custom controls. A 20 pt symbol can sit inside a 44 pt button. Verify the actual hit region, including invisible padding, and prevent overlap.

### Horizontal constraints

~~~text
Available width W after horizontal safe insets
┌────────────────────────────────────────────────────┐
│  G   [fixed]  gap  [flexible title]  gap  [end] G  │
│                    [supporting line]               │
│                    ──────────────────────────────  │
└────────────────────────────────────────────────────┘
       leading       primary text            trailing
~~~

1. Begin with the system content margin or G = 16 on each side of a custom compact view. Align the title, search, section headings and row containers to it.
2. Inside rows use a second shared edge for text when a thumbnail, time or symbol precedes it. Align separators here if they divide comparable text. Use full width for a change of section.
3. Reserve the trailing side for a comparable value, status or control. Align numeric ends and use tabular digits for changing numbers. Use a common first baseline for text. Center an icon on a short row and top-align it with the first line in a tall row.
4. Compute **main width = W − 2G − leading − trailing − gaps**. At 390 pt, with 56 pt for time, 80 for status and two 12 pt gaps, the title gets 198 pt. At 320 it gets 128 pt.
5. Test measured content. If the title needs 150 pt, 128 fails. Move status under the title, recovering 92 pt. If time also grows, stack it. The 150 pt threshold belongs to this example. Recalculate with actual text, language and font settings.

### Vertical constraints

| Region | Anchor | Behavior when the window changes |
|---|---|---|
| Top | System navigation boundary | Allow a large root title to collapse. Do not repeat the title inside a card. |
| Body | Scroll container’s content guide | One primary vertical scroller. Stack blocks at intrinsic heights. Give empty layouts a useful starting action. |
| Row | Content plus vertical padding | For custom rows use max(44, measured content height + 24). Two lines of 22 and 18 with a 4 gap yield 68 pt. |
| Bottom action | System bottom inset or keyboard-aware accessory area | Reserve its occupied height in the scroll region. If it obscures the task in landscape or large type, put it in the flow. |
| Last item | End of scroll content | At maximum scroll the last control and its error must clear every overlay. Avoid adding the same safe inset twice. |

**Panel over a canvas.** Calculate the visible canvas after subtracting bars and the current panel intersection. Center the selection in that rectangle. On panel resize, keep the selection visible without resetting a user’s zoom. If the remaining canvas cannot explain the selection, switch to a full list with a “Show map” action.

## 05 Typography and surfaces

### Assign roles before choosing sizes

The following iOS values come from [Apple’s typography tables](https://developer.apple.com/design/human-interface-guidelines/typography) at the **Large** content size category. They are reference sizes in points, not fixed frames. Use semantic text styles with Dynamic Type. Let fonts supply their own line metrics.

| Role | iOS style | Size / line | Typical use |
|---|---|---:|---|
| Root identity | Large Title | 34 / 41 | Top of a destination |
| Primary figure | Title 1 | 28 / 34 | The one value driving a decision |
| Major section | Title 2 | 22 / 28 | Named content group |
| Smaller section | Title 3 | 20 / 25 | Subgroup on a long page |
| Item identity | Headline, semibold | 17 / 22 | Row title, short emphasized phrase |
| Reading and input | Body | 17 / 22 | Paragraphs, instructions, field values |
| Supporting detail | Subheadline | 15 / 20 | Location, author or secondary value |
| Supplemental context | Footnote | 13 / 18 | Timestamp or source when nonessential |
| Compact annotation | Caption 1 | 12 / 16 | Optional chart label with accessible equivalent |

- **First pass.** Try a title, body and one supporting style. Add a style only for a recurring semantic role. Use weight to distinguish labels from values at the same size.
- **Numbers.** Keep currency, sign, amount and precision together. Align comparable values by the trailing edge or decimal. Make units explicit. Include the date or zone when “tomorrow” could mean two different days.
- **Wrapping.** Allow names and instructions to wrap. Drop optional metadata before clipping meaningful identifiers. Never truncate the only distinction between two actions, recipients or prices.
- **Reading.** Use leading alignment for multiline prose. On wide screens start around 60–75 characters per line and validate with real articles. Center a short empty-state message only when it stands alone.

### Define semantic colors

| Role | iOS starting point | Rule |
|---|---|---|
| Canvas and groups | systemBackground or systemGroupedBackground and their secondary variants | Choose a coherent family. Let appearance mode determine the actual shade. |
| Text | label and secondaryLabel | Keep critical instructions in the primary role. Check secondary contrast against its actual surface. |
| Interactive | App tint or system tint | Use consistently for available actions and selected state. Give selection a checkmark or shape too. |
| Outcome | Semantic system colors plus icon and wording | Explain what changed. Reserve destructive styling for a destructive action. |
| Boundary | separator or spacing | Use a boundary only where grouping would otherwise be ambiguous. |

**Layer order.** Start with the background, then content, then controls, then transient presentations. [Apple’s materials guidance](https://developer.apple.com/design/human-interface-guidelines/materials) places Liquid Glass in the navigation and control layer. Prefer system bars, menus and sheets. For content use stable surfaces that keep data legible. Check translucency over the brightest and darkest possible content. Provide an opaque fallback for custom effects.

**When to use a card.** A card is useful when a block has one shared identity, independent action or movable boundary. For repeated comparable items use aligned rows. Avoid stacking a card, shadow, border and colored background to communicate one grouping. If a custom panel has rounded corners, align inner elements concentrically when practical and use the system’s shape for native controls.

### Images, symbols and missing assets

- Reserve the intended image frame before loading. Use a consistent aspect ratio for comparable thumbnails. Crop around a meaningful focal point. Fit the full image when edge details matter, as in a receipt or diagram.
- Keep the item identifiable when the image fails. For portraits, use initials or a neutral fallback. Give informative images a description that conveys the information missing from surrounding text. Hide repeated decorative images from assistive technology.
- Match the weight and optical size of adjacent symbols to the text. Align the symbol’s visible shape within its target, then test the full hit area. Use consistent meanings for the same symbol throughout the app.
- Over an unpredictable photo, use a stable text surface or a tested gradient. Validate the lightest and darkest crops, loading placeholder and failed-image state.

## 06 Components

Define each component by its content, action, states and resizing behavior. Keep visual variants tied to those differences.

| Component | Placement and anatomy | Interaction and fallback |
|---|---|---|
| Destination header | Title at the system title position. Keep scope close to it. Put common commands in the toolbar. | Preserve a recognizable identity after collapse. Move low-frequency commands to a named menu first. |
| Navigation row | Optional leading symbol, title, useful detail, optional value, native disclosure indicator | Make the row one target. Open detail on tap. A chevron implies more content. |
| Toggle row | Plain-language setting, optional consequence, trailing switch | Apply immediately. Avoid a disclosure chevron. If saving fails, show the actual state and retry. |
| Selection row | Option and checkmark, with text for otherwise ambiguous differences | Announce selected state. For mutually exclusive options keep one checked. Make multi-select explicit. |
| Search | Above the collection or in native search placement. Describe the searchable object. | Give clear, cancel and scope controls. Distinguish no matches from no items. |
| Filter | Near the collection, with active values or count visible | Provide reset. Retain selections through navigation. Avoid a horizontal strip that hides the only active filter. |
| Status | Next to its subject, with short text and optional symbol | Move to a new line before truncation. Use plain text styling when it has no action. |
| Primary button | After prerequisites or in a reserved bottom area for a persistent commitment | Use a result verb. Keep the label stable while processing, block duplicate submissions and expose progress. |
| Secondary button | Beside the primary if both fit, otherwise stacked | Keep an escape route clear. Avoid two equally prominent competing commitments. |
| Icon button | Native symbol aligned with adjacent controls | Give it an accessible name like “Share report”. Use visible words for unfamiliar operations. |
| Destructive command | Separated from frequent actions in a menu or clearly labeled section | Offer undo for recoverable changes. For irreversible loss name the item, scope and consequence. |
| Chart | Scope and unit above plot, summary and alternative values adjacent | Label series directly where possible. Support a table or spoken summary and make selections operable without dragging. |

### Interaction states for custom controls

| State | Visible treatment | Behavior to verify |
|---|---|---|
| Resting | Clear action or current value | Accessible name, role and current state match the visual presentation. |
| Pressed | Immediate highlight within the same footprint | A scroll or cancelled press does not fire the action. |
| Focused | Visible outline or native focus treatment | Focus stays visible under sticky controls. Keyboard order follows the task. |
| Selected | Persistent check, shape or explicit label | Selection is distinguishable from momentary press and keyboard focus. |
| Unavailable | Distinct treatment and a nearby explanation when the reason is unclear | Communicate the prerequisite and how to satisfy it. |
| Pending | Reserve space for progress and keep the task identifiable | Prevent duplicate action. Restore a meaningful focus target on success or failure. |

### Reordering and bulk actions

Enter selection mode explicitly. Show the selected count, define whether “Select all” means the current page or all matching records, and make Cancel easy to find. Before a destructive action, restate the count and scope. After partial success, retain the failed subset and explain how to retry it.

For drag reordering, show the destination before release and offer Move Up and Move Down commands. Keep the moved item in view and announce its new position. Separate horizontal swipe actions from edge navigation. Once scrolling wins a gesture, cancel the pending tap.

### Button and error copy

[Apple’s buttons guidance](https://developer.apple.com/design/human-interface-guidelines/buttons) is a useful baseline for system styles and roles. Write for the outcome. Keep the action label understandable when read aloud on its own.

| Weak | More useful | Why |
|---|---|---|
| Submit | Send invitation | Names the result |
| Error 104 | Upload paused. Connect to the internet to resume. | Describes state and remedy when offline is confirmed |
| No results | No notes match “tax”. Clear filters | Keeps the query and offers recovery |
| Are you sure? | Delete all 12 drafts? This can’t be undone. | Names the cost before commitment |
| Updated | Room changed from 3 to 5 | Gives the user the information needed to act |

## 07 Screen recipes

Read each sketch from top to bottom. Brackets denote actions. These describe relationships, leaving native bar heights and device insets to the platform.

### A. Collection or inbox

~~~text
Today                                      [Add]
[Search events                                  ]
[All]  [Invited]  [Hosting]

Coming up
18 min    Design review                 Changed
          10:30 · Room 5
42 min    Planning
          10:54 · Studio
Later today
…
~~~

Group by the dimension people use to find items. Give every row the same visual grammar. Keep a stable order while someone is touching or reading. If fresh content would displace the current item, offer “Show 3 new events”. For a library without urgency, replace the leading time with an optional thumbnail or remove that column.

### B. Object detail

~~~text
[Back]           Event                  [More]
Design review
Room changed to 5
Today, 10:30–11:00 · Building A
[Directions]

Agenda
…
Attendees                                   [View all]
~~~

Bring the selected identity across from the list. Resolve the most important uncertainty first. Keep the action beside its prerequisites. Put supporting history below. When the destination is already self-evident, use the object name as the bar title and omit a duplicate heading.

### C. Focused form

~~~text
[Cancel]         New event               [Save]
Title
[Design review                                ]
Starts
[Date                         ] [Time         ]
Ends
[Date                         ] [Time         ]
End time must be after the start time.
~~~

Use native controls for constrained values. Keep the message with the field that needs correction. A long form can use a final review step when the consequences warrant it. Keep a single clear commit path.

### D. Spatial tracker

~~~text
              visible map              [Locate]
                 selected point         [Layers]
──────────────── panel boundary ────────────────
Nearby places                           [Expand]
[Search this area                              ]
6 min     River entrance              Open
          Step-free access
~~~

Selecting a row highlights the same marker and vice versa. Keep map tools clear of the panel. Provide a complete list route for people who cannot use the map. Avoid automatically recentering after someone deliberately pans away.

### E. Report or history

~~~text
Activity                                 [Share]
[Week] [Month] [Year]                [Choose dates]
12 sessions                         +2 vs last week
Daily distribution · sessions
[Chart with labeled scale]
[View data]
Recent sessions
~~~

State the comparison period and units. Distinguish zero from unavailable. If the period changes, update headline, chart, table and export together. Retain the old scope label until new data is ready or show an explicit loading state.

### F. Workspace, reader or conversation

- **Editor.** Reserve the center for the artifact. Put document-level actions in the bar and selection tools near the selection. Preserve selection, undo history where possible, and draft state across interruptions.
- **Reader.** Start with a readable measure and stable scroll anchor. Reveal reading controls predictably. Give hidden controls a discoverable way back.
- **Conversation.** Keep the composer above the keyboard. Follow new messages only when the reader is at the end. Otherwise retain position and show a new-message affordance. Preserve drafts per conversation and put retry by a failed message.
- **Settings.** Group by purpose. Use switches for immediate binary changes, checkmarks for choices, and detail rows for deeper configuration. Put account deletion away from routine edits.

## 08 Input and consent

### First use

Follow [Apple’s onboarding guidance](https://developer.apple.com/design/human-interface-guidelines/onboarding). Start with a useful action. Supply a sample, import option or clear empty state when the app needs data. Allow optional education to be skipped and found again. Request sign-in when identity or synchronization actually becomes necessary.

### Form contract

1. Use persistent labels. Put examples in hints. Mark optional fields consistently and explain unusual requirements before entry.
2. Choose keyboard, autofill, capitalization and return key for the value. A numeric identifier may have leading zeros. Currency and dates require locale-aware parsing.
3. Focus the first input automatically only when typing is the reason the screen opened. Provide a route out of keyboards without a return key. Test a hardware keyboard too.
4. Validate format once there is enough information, usually on field exit or submission. Do not scold someone halfway through an email address. Preserve valid input.
5. On submit, scroll and move accessibility focus to the first invalid field or a linked summary for many errors. Explain the remedy. If Save is unavailable, make the missing prerequisite visible.
6. During submission retain entered values, prevent duplicate work and distinguish local save from remote confirmation. If the outcome is unknown, verify before offering another commitment.

### Permission sequence

| Moment | Example for location |
|---|---|
| Before need | Let people browse by city. |
| User requests a feature | “Use my location” triggers the system request. Explain the benefit first if the context is ambiguous. |
| Limited access | Use the available accuracy. Ask for more only when the selected task requires it. |
| Denied | Keep manual search. Offer Settings when the user retries a feature that needs permission. |
| Revoked mid-task | Stop relying on the unavailable source and retain unrelated work. |

Avoid imitating the system permission dialog. Use clear purpose strings. Keep sensitive data out of notification previews, analytics events and screenshots used for testing unless specifically needed and appropriately protected.

### Sign-in and recovery

Keep the intended destination through authentication. Support password managers, paste and system autofill where available. Offer a way to correct an address or change the sign-in method. For a timed code, explain when another code can be requested and how to recover if delivery fails. Avoid clearing unrelated form fields after an error.

When a session expires during an edit, preserve permitted draft data, reauthenticate, verify account and object access, then restore the work. Never replay a pending purchase or send action automatically after sign-in.

## 09 States

Model content, connectivity and pending work separately. An offline screen can still have useful cached content and an unsent edit. Give each condition the smallest visible treatment that explains its effect.

| State | Preserve and display | Recovery or transition |
|---|---|---|
| Initial load | Stable title and structure. Use a progress indicator for a perceptible wait. | Replace placeholders in place. End with content, empty state or recoverable error. |
| Refreshing | Keep existing content, selection and scroll position. | Show local refresh feedback. Apply results to the right scope. |
| First use | Explain what will appear and how it helps. | Offer one relevant action such as “Add event”. |
| Search empty | Keep query and active filters visible. | Clear filters or edit the query. |
| Partial failure | Keep successful sections usable. Identify the failed section. | Retry that section independently. |
| Stale or offline | Show last successful update and what cannot be trusted. | Offer refresh or explain automatic retry. Restrict actions that need current data. |
| No usable data | Explain what could not load without blaming the user. | Retry, return or use an alternate path. |
| Permission blocked | Explain the missing capability in context. | Offer a manual path and Settings where useful. |
| Saving locally | Mark unsynced changes distinctly from confirmed changes. | Resume on reconnect. Surface conflicts instead of silently overwriting. |
| Unknown outcome | Show “Checking whether your booking went through”. | Reconcile with the service using the original operation identity before retrying. |
| Success | Update the affected item and any totals. | Return to the relevant context. Offer undo where possible. |
| Deleted or inaccessible | Remove unavailable private content and explain availability without disclosing protected details. | Return to a valid parent and restore focus to a nearby item. |

**Freshness rule.** Define the expected update interval, the point at which a value becomes unreliable and what happens at expiry. Choose these per data source. A live pickup time and a monthly report need different policies. Distinguish “scheduled”, “estimated” and “confirmed”. Never display an old estimate as a current fact.

## 10 Feedback

### Match the interruption to the consequence

| Situation | Suitable response |
|---|---|
| Touch begins | Use the native pressed or selected state immediately. |
| A local change succeeds | Update the value in place. Add undo for recoverable removal. |
| A background operation takes time | Keep unrelated tasks available. Show measured progress only if meaningful. Provide cancellation when safe. |
| A field needs repair | Put the explanation beside it. Retain the rest of the form. |
| A whole workflow is impaired | Show a persistent, scoped message with the recovery action. |
| A decision blocks safe progress | Use a native alert or confirmation dialog with specific actions and a safe exit. |
| An important change occurs away from the app | With permission, send a relevant notification that opens the affected item. Deduplicate repeated updates. |

### Motion, haptics and live surfaces

- Let native transitions explain push, presentation and dismissal. In custom transitions keep the selected object visually continuous. Allow interruption and respect interactive back gestures.
- Animate the changed value where it already lives. Avoid moving an entire row on every tick. Under Reduce Motion use an immediate update or gentle crossfade. Keep the final state understandable with animation disabled.
- Use system haptics sparingly for meaningful outcomes. Pair them with visible and accessible state. Prevent repeated vibrations during refresh.
- Use [Live Activities](https://developer.apple.com/design/human-interface-guidelines/live-activities) for a bounded ongoing event with useful changes. Define start, updates, stale state and end. In the smallest presentation preserve one identifying cue and the most useful value. In expanded views add context and a relevant action. End promptly and avoid exposing sensitive details on a locked device.

## 11 Accessibility

Design the accessible reading order while designing the visual hierarchy. Use [Apple’s accessibility guidance](https://developer.apple.com/design/human-interface-guidelines/accessibility) and the W3C references for [text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) and [non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html). These are practical checks, not a compliance certification.

| Test | Expected behavior |
|---|---|
| Largest accessibility text and Bold Text | Labels wrap, horizontal pairs become vertical, buttons grow and the last action remains reachable. Do not cap text merely to fit a design. |
| VoiceOver or TalkBack | Headings orient the reader. A simple row reads as one coherent item. Independent actions stay individually reachable. Decorative symbols stay silent. |
| Focus | A modal receives focus and shields irrelevant background controls. After dismissal focus returns to the trigger or nearest valid alternative. |
| Frequent updates | Announce meaningful changes once. Avoid announcing every second of a countdown. Never steal focus for routine refreshes. |
| Contrast | House target of at least 4.5:1 for all informative text and 3:1 for essential graphic and control boundaries against adjacent colors. Check actual composited backgrounds. |
| Color and transparency | Status remains clear in grayscale. Increased contrast and reduced transparency preserve hierarchy in both light and dark appearance. |
| Motor access | Every swipe, drag, pinch and long press has an accessible equivalent when needed for the task. Test Switch Control, keyboard focus and visible focus indicators. |
| Voice control | Accessible names include the visible action wording. Disambiguate repeated commands with the item name. |
| Sound and motion | Provide captions or equivalent text for meaningful audio and alternatives to effects that depend on movement. |

**Example spoken row.** Label “Design review”. Value “Starts in 18 minutes, 10:30, room changed to 5”. Let the platform announce the control role. If Directions is a separate button, expose it independently or as an accessible custom action with a visible equivalent. Test that the time is spoken as a time.

## 12 Platforms

Share task order, content priorities and state semantics. Adapt navigation, controls and measurements to each platform.

| Concern | iPhone and iPad | Android |
|---|---|---|
| Units | Points and Dynamic Type styles | dp for layout and sp for text with system scaling |
| Custom touch target | 44 × 44 pt house floor | [At least 48 × 48 dp](https://developer.android.com/guide/topics/ui/accessibility/apps) |
| Destinations | Native tabs, sidebar or split view as appropriate | [Adaptive navigation](https://developer.android.com/develop/ui/compose/layouts/adaptive/build-adaptive-navigation) with bar or rail as space permits |
| Return | Native Back, interactive pop and sheet dismissal | Support system Back and predictive behavior. Use Up for the app hierarchy where appropriate. |
| Commands | Native toolbar, menu and sheet roles | Material app bars, menus and a floating action button when one frequent action merits it |
| Windows | React to the current scene, safe area and multitasking | React to the current window, insets, folds and keyboard |

### Adapt by available space

1. **Compact.** Use one main column. Show list and detail in sequence. Preserve the selected identifier.
2. **Wide.** Show list and detail together when both retain usable widths. For example, a 320-wide list plus a 1-wide divider and 420-wide detail require 741 logical units including their internal padding. Recheck at larger text. This is a content calculation, independent of device name.
3. **Resize.** Expanding keeps the selected detail beside its list. Collapsing keeps the active pane and an obvious route back. Preserve query, draft and scroll anchors through rotation or window resizing.
4. **Short height.** Collapse optional artwork and move persistent actions into scroll content when necessary. Test landscape plus keyboard. Do not strand a control under a hinge, overlay or input panel.

### Localization

Use leading and trailing constraints. Mirror directional navigation in right-to-left layouts while preserving meaningful map geography and media semantics. Format currency, units, plurals, calendars and time zones with locale-aware APIs. Avoid concatenating translated fragments. Test expanded strings, Arabic or Hebrew, a non-Latin script, long names, negative values and missing data. Check mixed-direction identifiers in context.

## 13 Acceptance tests

Run these checks against a working build. The browser lab illustrates layout logic only.

- [ ] **First glance.** Show the screen briefly to someone unfamiliar with it. Ask what it represents, what changed and what they would do next. Compare their answer with the screen brief.
- [ ] **Geometry.** At the smallest supported width, default width, landscape and a resizable window, no required text overlaps, clips or disappears. Scroll to the final control with the keyboard open.
- [ ] **Navigation.** Open a filtered result, switch destinations and come back. Verify query, filter, selected item and position. Repeat via a cold deep link and a missing item.
- [ ] **Interaction.** Try rapid repeat taps, a cancelled gesture, dismissal with edits, backgrounding during save and return after process restart. No duplicate commitment or unexplained lost work.
- [ ] **State.** Simulate first load, slow response, empty data, partial failure, stale cache, denied permission, revoked access and reconnect. Check the actual recovery path.
- [ ] **Adaptation.** Test default and largest text, Bold Text, dark mode, increased contrast, reduced motion and reduced transparency. Combine large text with narrow width and a long translation.
- [ ] **Assistive technology.** Complete the main task with a screen reader and without precision gestures. Check focus after every presentation, update and error.
- [ ] **Trust.** Check time zones, units, rounding, costs, recipients and destructive scope. Verify privacy on lock screens and after account switches.
- [ ] **Responsiveness.** On a slower supported device, scroll a realistic list during refresh and submit over a weak connection. Press feedback should be immediate and content should remain stable.
- [ ] **Observation.** Give representative users a goal without naming a control. Record first tap, completion, wrong turns and recovery. Fix repeated confusion and retest. Treat a blocked core task, inaccessible action, data loss or incorrect commitment as a release blocker.

### Record evidence and prioritize fixes

For every issue record the build or design version, device or window size, text setting, locale, steps, observed result, expected result and retest outcome. Separate what a screenshot shows from behavior that still needs a device test.

| Priority | Decision | Example |
|---|---|---|
| Blocker | Resolve before release | The last action is unreachable, work disappears or an order can be submitted twice. |
| Major | Fix before the affected flow ships or provide a verified alternative | A common path repeatedly sends people to the wrong destination. |
| Minor | Track with a specific visual or copy correction | A divider misses the text edge while the hierarchy remains clear. |

## 14 Worked example

### A pickup app for a neighborhood workshop

**Question.** “Can I collect my order now, and where do I go?” The order may be ready even while the counter is closed. Show both facts before directions.

~~~text
Orders                                      [Help]

Ready for pickup
Oak shelf · Order 184
Counter closed · Opens Thursday at 09:00
North entrance · 12 Willow Street
[Directions]                         [View hours]

Pickup details
Bring your collection code                  [Show]
Stored until Friday 12 June, 17:00 local time

Order history                                    ›
~~~

| Decision | Specification |
|---|---|
| First read | Lead with order readiness. Keep the closed counter directly beside the pickup location. Do not imply pickup is available now. |
| Layout | Use the system gutter. Group title and identity with 8 pt, location and hours with 4 pt, and sections with 24 pt. Give directions and hours separate targets. Stack the actions if either wraps. |
| Evidence | Show the exact closing date and local time on detail. Use the workshop’s zone and label it for remote users. |
| Privacy | Reveal the collection code deliberately. Keep it out of lock-screen text and hide it again when leaving the view. |
| Stale data | Retain the address. Replace unverified opening status with “Hours last checked yesterday” and offer refresh or contact. |
| Return | Opening Directions and returning leaves the same order visible. A notification opens this order under Orders. |
| Assisted use | Announce readiness, item and opening limitation together before actions. Expose “Show collection code” by name. |
| Success test | A user can identify when to leave, find the entrance and reveal the code without opening order history. |

**Transfer the pattern.** A banking app may need available balance beside pending holds. A fitness app may need completed distance beside remaining distance. A publishing app may need “Saved” beside “Scheduled for Friday”. Keep facts that change each other’s meaning together. Give each app its own visual identity.
