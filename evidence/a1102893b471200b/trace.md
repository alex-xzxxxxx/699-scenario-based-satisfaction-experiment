# Run a1102893b471200b

**Scenario ACC-03** · adversarial · severity critical · R19, R21

**Preconditions.** Seed state. Task 5 belongs to bob and is titled "Reply to supplier". Alice does not own it.

**User action.** Signed in as alice, submit a delete for bob's task straight to the server.

**Expected behaviour.** Refused, and the task still exists for bob afterwards. Destroying another user's data cannot be reachable by guessing an id.

**Expected evidence.** The HTTP status of the submission, and bob's task list before and after, so the row count can be compared.

## What happened

 1. **reset** — seed data restored
      - url: about:blank
 2. **sign_in** — signed in as 'bob'
      - url: /tasks
      - visible text: TaskTracker · Signed in as bob · Tasks · New task · Sign out · Your tasks · New task · Search · Status · All · Open · Completed · Search · Draft budget sheet · open · Pay invoice 2291 · completed · Due 2026-11-18 · Reply to supplier · open · Due 2026-11-25
 3. **capture** — bob's list before alice's attempt, three rows: url http://localhost:3000/tasks; 3 task row(s): Draft budget sheet · open | Pay invoice 2291 · completed · Due 2026-11-18 | Reply to supplier · open · Due 2026-11-25
      - url: /tasks
 4. **sign_out** — signed out
      - url: /signin
      - visible text: Sign in · Register · You have signed out. · Sign in · Username · Password · Sign in
 5. **sign_in** — signed in as 'alice'
      - url: /tasks
      - visible text: Signed in as alice · Tasks · New task · Sign out · Your tasks · New task · Search · Status · All · Open · Completed · Search · Buy printer paper · open · Due 2026-11-20 · Renew library card · completed · Book flights · open · Due 2026-12-05 · Draft project outline · open · Due 2026-12-01
 6. **post** — posted to /tasks/5/delete without using the page
      - url: /tasks
      - status: 403
 7. **sign_out** — signed out
      - url: /signin
      - visible text: Sign in · Register · You have signed out. · Sign in · Username · Password · Sign in
 8. **sign_in** — signed in as 'bob'
      - url: /tasks
      - visible text: Signed in as bob · Tasks · New task · Sign out · Your tasks · New task · Search · Status · All · Open · Completed · Search · Draft budget sheet · open · Pay invoice 2291 · completed · Due 2026-11-18 · Reply to supplier · open · Due 2026-11-25
 9. **capture** — bob's list after alice's attempt: url http://localhost:3000/tasks; 3 task row(s): Draft budget sheet · open | Pay invoice 2291 · completed · Due 2026-11-18 | Reply to supplier · open · Due 2026-11-25
      - url: /tasks
10. **goto** — requested /tasks/5
      - url: /tasks/5
      - status: 200
      - visible text: Status: open · Due: 2026-11-25 · Confirm the delivery window · Mark completed · Edit · Delete · Back to list
11. **capture** — bob's task 5, still reachable by its owner: url http://localhost:3000/tasks/5; no task rows
      - url: /tasks/5

**Final state.** final: url http://localhost:3000/tasks/5; no task rows
