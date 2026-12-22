# RefundTrace | Visual direction

## One reference across two surfaces

The product follows a single reference, **0482**. On the website it appears on a layered card. In the workspace it anchors the timeline. Keep the amount, order ID and exact quote consistent between the two. Use the payment record itself as the visual identity.

- **Marketing.** A dark drafting surface, a sharply drawn card and one warm failure marker. Moving a pointer across the card reveals the event behind the blueprint. On scroll, the payment, computation and ticket separate. Selecting a layer explains its evidence. End with a direct link into the same example.
- **Workspace.** Daylight surfaces and precise typography. On desktop the queue stays at the left. Time, source and quote remain visible beside the decision. The right panel shows remaining amount, reason, cited evidence, draft and an explicit action with its destination. On mobile use queue → detail → review with a persistent case ID.
- **Phase 1 preview.** Compare the navy evidence panel with the white outcome panel. The concentric linework is a reference to security printing. Keep it behind the amount and away from long content. The buttons choose a synthetic example. Move these controls out of the operational workspace in Phase 5.

## Tokens

| Token | Value | Use |
|---|---|---|
| Midnight | #08172E | Type, navigation and dark evidence surface |
| Signal | #54DCFF | Links between events and diagram edges on navy |
| Cobalt | #204FCE | One primary action or selected choice on light surfaces |
| Porcelain | #F3F6FA | Operator workspace |
| Ember | #A64014 | Unresolved exception on white |
| Jade | #08745E | Verified replacement on white |
| Violet | #7543A3 | Unknown state or provider hold on white |

Use the supplied Geist and Geist Mono fonts. Aim for 36–68 px headings on the public site, 20–32 px task headings, 15–16 px reading text and 12–13 px IDs. Use an 8 px spacing rhythm. Right-align comparable currency columns and render unknown amounts as “Unknown”, never zero.

## Interaction contract

- Status needs specific wording and an icon or indicator. Reserve colour for state or interaction. A chart must answer an operator question.
- Collect feedback at 320, 390, 768, 1024 and 1440 px. Check keyboard traversal, visible focus, touch targets, 200% zoom and announcement of changing status.
- Reduced motion shows stationary selectable layers. Keep a text path through all interactions. Never hijack scrolling or require a precise pointer gesture.
- Define loading, empty, conflict, access denied, offline and retry states before polishing successful screens. Preserve an unsaved draft on reconnect while disabling stale approval.
- Keep the console free of ambient animation. Avoid decorative dashboards, made-up client logos, invented performance claims and filler metrics.

The executable tokens are in [theme.css](../web/app/theme.css). Retain [the early landing prototype](../index.html) for reference when designing the final marketing flow.
