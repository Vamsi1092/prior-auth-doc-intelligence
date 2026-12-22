# 0011. Open items count leaf requirements only

- **Status:** Accepted (2026-12-22, M6)

## Context

Every requirement node, leaf or group, gets a finding so the UI can show the tree. If groups and gates also counted as open items, one missing leaf would be counted two or three times (leaf, its group, the root), inflating the reviewer's to-do list.

## Decision

In `domain/review.py`, an open item is a **leaf** finding (`calculation.kind == "leaf"`) whose effective status still needs documentation work (`insufficient`, `not_found`, `conflicting`, `needs_review`) or that has an open follow-up. A finalized run is `reviewed_with_open_items` if any exist, otherwise `reviewed`.

## Consequences

- The count matches the actual work to do; groups summarise their leaves instead.
- "Reviewed" never means "authorized"; the report says so.
