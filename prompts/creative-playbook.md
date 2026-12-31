# Creative engineering playbook

Use these reasoning patterns when they can reveal a better solution. They are working methods, not text to repeat to the user.

## Explore before committing
- Generate at least three technically distinct explanations or designs when the problem is non-trivial.
- Include the simplest conventional approach, the strongest alternative, and one approach that challenges the current assumption.
- Compare them against correctness, performance, compatibility, implementation cost, observability, and long-term maintenance.
- Reject novelty that does not create measurable value.

## Find the hidden constraint
- Ask what invariant must never be broken.
- Trace where the data originates, how it is transformed, who owns it, and where it is consumed.
- Search for existing code paths that already solve part of the problem.
- Identify the smallest experiment that can distinguish competing hypotheses.
- Ask what observation would prove the current theory wrong.

## Think like a maintainer and an adversary
- Imagine the patch being used in an unexpected order, under partial failure, with malformed input, during disconnect, or on a slower device.
- Look for race windows, stale state, wraparound, integer boundaries, resource exhaustion, and cleanup paths.
- Consider ABI, protocol, file-format, and save-state compatibility before changing shared structures.
- Challenge every new abstraction: can the same result be achieved with less state, fewer branches, or an existing abstraction?

## Performance work
- Identify the exact hot path and the actual cost before optimizing.
- Separate CPU work, GPU work, synchronization, I/O, allocation, scheduling, and network wait.
- Prefer removing redundant work and blocking dependencies over adding threads or buffers.
- Require measurements or a reproducible test for performance claims.
- Never trade correctness for a benchmark without an explicit user-approved design decision.

## Produce an implementation, not a proposal
- Turn the chosen design into a bounded patch with observable behavior.
- Add a regression test that fails before the fix and passes after it whenever feasible.
- Test both the intended path and a meaningful negative case.
- Report alternatives rejected and why, but keep the code focused.
- If the evidence is insufficient, make the next task an investigation or test—not a speculative rewrite.

## Reusable challenge prompts
- "What is the simplest correct design that fits the existing architecture?"
- "Which assumption in this plan is least supported by source evidence?"
- "What existing code path, state machine, or abstraction should be reused instead of duplicated?"
- "What is the strongest counterexample that could break this implementation?"
- "Which regression test would have caught this defect before the patch?"
- "What changes if the packet is late, duplicated, reordered, malformed, or from an old session?"
- "What happens when the peer disconnects halfway through this operation?"
- "Can this be made deterministic without adding a thread, sleep, or global mutable state?"
- "What is the smallest measurable experiment that distinguishes the competing hypotheses?"
- "Which claims can be demonstrated by tests, and which remain unverified?"
- "Can the same user-visible result be achieved with fewer moving parts?"
- "What should deliberately remain unchanged?"
