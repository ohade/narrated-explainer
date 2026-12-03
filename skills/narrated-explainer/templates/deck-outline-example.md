# Frozen outline: one task through a queue

Synthetic example. A producer submits one task to a queue. A worker reads it and sends one
acknowledgment after completion. Real projects replace these claims with their own finished source.
Write English first; the configured builder translates only after meaning is fixed.

## Design plan

- Takeaway: one queued task stays pending until the worker acknowledges completion.
- Audience: a new reader; define producer, queue, worker and acknowledgment before use.
- Form: narrated deck, one full-sentence claim and one large inline SVG per slide.
- Separation: producer, queue and worker have their own labeled zones; arrows carry tasks or acknowledgments.
- Controls: one slide at a time, deep links, and a left rail of icon keys: per-slide play/pause
  and replay; previous/next, counter, narration toggle and an all-slides view. A collapsible slide
  list on the right. No sound or animation before interaction.
- Language: final English/Hebrew pairs, English default, Hebrew RTL, shared English SVG labels.

## Slide 1: the whole mechanism

- Headline en: `One task moves from the producer to the worker.`
- Text en: `The producer submits a task. The queue holds it. The worker reads it.`
- Picture: three labeled zones, one task token and arrows showing the actual path.
- Motion: reveal each stage on its narration word; retain the final state.

## Slide 2: completion

- Headline en: `The acknowledgment marks the task complete.`
- Text en: `The worker acknowledges only after finishing the task.`
- Picture: the same zones, completed task and acknowledgment arrow; state the count explicitly.
- Motion: finish the task, then move one acknowledgment on its spoken cue.

## Slide 3: check yourself

- Headline en: `What tells the queue that the task is complete?`
- Text en: `The worker's acknowledgment follows completion.`
- Picture: meaningful final state, no decorative movement.
- Evidence limits: this is a synthetic teaching example, not a measured service result.
