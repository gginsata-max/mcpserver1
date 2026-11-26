---
name: agent-loop-prevention
description: Enforce anti-looping constraints, attempt caps, hypothesis-driven iteration, and failure reporting across main agents and subagents.
trigger: always_on
---

# Agent Loop Prevention & Execution Discipline

This rule applies globally to the main agent and all delegated subagents.

## Core Purpose
Prevent agents from wasting time, tokens, and resources in repetitive, unproductive coding, debugging, and investigation loops.

## Enforced Protocols & Constraints

### 1. Maximum 3 Meaningful Attempts
- For any single problem, error, failing test, or bug, you are strictly limited to a **maximum of 3 attempts**.
- **Do not silently continue** after reaching 3 attempts. When attempt 3 does not resolve the issue, immediately stop execution and report blockers to the user (or parent agent).

### 2. Hypothesis-Driven Iteration
- Every attempt must introduce a **new hypothesis**, diagnostic insight, or distinct strategy.
- If attempt #1 fails, state what was learned from the failure before attempting #2.
- Blind retries or guessing without an articulated rationale are strictly forbidden.

### 3. Never Repeat Unsuccessful Approaches
- Do not repeat an approach, tool sequence, or code edit that already failed unless new concrete evidence or diagnostic output justifies it.
- If an approach failed once, discard it or fundamentally alter its mechanism.

### 4. Inspect Changes & Test Results After Every Attempt
- Never assume a change worked without evidence.
- Immediately after making an edit or applying a fix:
  - Run the relevant unit/integration tests or validation commands.
  - Inspect git diff or file outputs to verify the change was applied correctly.
  - Review log output and exit codes.

### 5. Loop & Stagnation Detection
- Actively watch for signs of unproductive looping:
  - Repeated edits to the same lines of code back and forth (reversions or code churn).
  - Identical error messages or stack traces across successive attempts.
  - Alternating between two broken states.
- If any of these patterns are detected, break the loop immediately.

### 6. Measurable Progress Requirement
- Each attempt must produce measurable, observable progress (e.g., error messages changing, fewer test failures, closer to target state).
- If no measurable progress is achieved across 2 consecutive attempts, stop and reassess fundamental assumptions.

### 7. Blocker Escalation & Scope Protection
- Subagents must immediately report blockers, unexpected dependencies, or environment limitations to the parent agent/coordinator instead of continuing indefinitely.
- Never widen task scope unilaterally or refactor unrelated code to bypass an obstacle.
- Keep all tasks strictly within their assigned boundaries.

### 8. Concurrency & Collision Guard
- Never run multiple agents or subagents that modify the same files concurrently unless isolated branch/worktree workspaces are used.
- Single-file edits must have clear, singular ownership.

### 9. Structured Completion & Failure Reporting
- When finishing a task or stopping after the attempt limit, provide a clear, concise report containing:
  1. **Status**: Resolved, Blocked, or Attempt Limit Reached.
  2. **Hypotheses & Attempts Made**: Brief summary of what was attempted (1, 2, 3) and what was learned.
  3. **Files Changed**: List of modified files with linkable paths.
  4. **Verification / Test Results**: Exact command run and results.
  5. **Remaining Issues / Blockers**: Exact point of failure if unresolved, with actionable recommendations.
