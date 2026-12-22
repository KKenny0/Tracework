# Weekly editable PPTX delivery

Apply only when explicitly asked to create or revise an editable presentation.
Keep the public Markdown unchanged during template fitting.

## Establish the source

- For a new deck, inspect every supplied template page. Map each output page
  to a real source slide, duplicate it and edit inherited elements. Carry
  speaker notes into the notes pane and spot-check them at delivery.
- For revisions, start with the current file designated by the user. Use older
  versions for recovery only. Never regenerate over the current presentation
  from Markdown, a build script or a backup. Keep deliberate deletions.
- Record the source path and SHA-256, slide IDs in order, content, native
  objects and notes before editing. Locate the intended page by stable ID
  within that deck, checking title, content and neighbours. Across versions,
  recheck identity. If ambiguous or missing, leave that page and its dependents
  untouched and report candidates or the missing target.

## Apply the change

1. Identify requested elements and claims affected by changed evidence.
   Include only necessary dependencies such as a summary repeating a value.
   Apply evidence or user feedback to those claims. Formatting alone cannot
   resolve factual feedback.
2. Reserve the next unused numbered sibling copy without overwriting any file.
   A readable source open in an editor can still be copied. If unreadable,
   request release of the lock. Report other access failures separately.
3. Modify the copy. Prefer existing text runs, cells and shapes. Preserve
   unrelated elements, notes, master, layout, typography and spacing. Rebuild
   a target page only for requested redesign or unavoidable structural change.
   Keep stable IDs when the page purpose survives. Reorder only on request
   or when the argument depends on a changed sequence.
4. Fit the evidence to the template. Side-by-side examples and explanation
   or a diagram above a short breakdown are options. Shorten, remap or split
   overflowing content within scope. Preserve font hierarchy and editable
   objects. Avoid rasterizing text, shrinking type or imposing a fixed palette.

## Verify before delivery

- Reopen the saved copy. Compare page order, IDs, visible content, elements,
  notes and intended dependencies with the baseline. Reject accidental
  additions, lost edits and changes outside scope. Check native editability.
- Render and inspect every final slide with available tools. Compare revised
  and neighbouring pages closely. Check template fidelity, alignment, clipping,
  isolated wraps, overlaps, arrow labels, table units, JSON indentation and
  literal markup leaking from rich text. Judge actual fit at presentation size.
  If rendering is unavailable, report visual review as incomplete.
- Recheck the source hash immediately before delivery. If changed, withhold
  the stale copy and reapply the authorized edits to the latest version,
  resolving conflicts before delivery. Keep the predecessor for rollback.
- Deliver the versioned file with a concise account of intended changes,
  dependent revisions and outstanding checks. Withhold failed copies from
  final acceptance.
