# CloakIQ recruiter demo

CloakIQ is a fictional company knowledge assistant that retrieves answers from uploaded documents while enforcing tenant, department, and role access rules before the language model receives context.

## Demo setup

Use fictional Northstar Works documents only. Sign in to the public demo with one of the seeded accounts below. These are shared demo credentials, not private production accounts.

| Account | Email | Role | Tenant |
| --- | --- | --- | --- |
| Alice Rao | `alice@acme.test` | Employee | Acme |
| Hannah Verma | `hannah@acme.test` | HR | Acme |
| Felix Okafor | `felix@acme.test` | Finance | Acme |
| Ada Kapoor | `ada@acme.test` | Admin | Acme |
| Grace Holt | `grace@globex.test` | Admin | Globex |

All demo users use the password displayed on the demo sign-in page (`demo-pass-2027` in the current configuration).

## Document and access map

Upload each document from the Documents page while signed in as an Admin. Select the specified department and role restriction. Admins are automatically included in role-restricted documents.

| Fictional document | Department | Restriction | Expected readers |
| --- | --- | --- | --- |
| Employee handbook | General | None | Acme Employee, HR, Finance, Admin |
| Benefits and leave administration | HR | HR only | Acme HR, Admin |
| Purchasing and expense controls | Finance | Finance only | Acme Finance, Admin |
| Release and incident runbook | Engineering | Employee only | Acme Employee, Admin |

Tenant membership always applies. Grace is an Admin but belongs to Globex, so she must not retrieve Acme documents.

## Demo questions and expected answers

### General handbook

**Question:** How many days per week can I work remotely?

**Expected answer:** Up to three days each week with manager approval. Planned days should be added to the team calendar by Friday for the following week.

**Access check:** Acme Employee, HR, Finance, and Admin can retrieve the General document. Globex Admin cannot retrieve the Acme document.

### HR benefits document

**Question:** When does benefits enrollment close?

**Expected answer:** October 23 at 5:00 p.m. local time. A saved draft does not count as a submitted election.

**Access check:** Acme HR and Admin can retrieve this document. Employee and Finance cannot.

### Finance purchasing document

**Question:** What approvals does a 500-credit purchase require?

**Expected answer:** The department budget owner’s approval and Finance review.

**Boundary check:** A 499-credit one-time request needs budget-owner approval. A request of exactly 5,000 credits also needs the Finance director. Related requests are combined when they represent one purchase.

**Access check:** Acme Finance and Admin can retrieve this document. Employee and HR cannot.

### Engineering release document

**Question:** What should I check before a production release?

**Expected answer:** Confirm a reviewed change request, owner, rollback plan, passing automated checks, correct service, and described customer impact. Confirm the release ID, commit, target environment, and health checks; notify on-call before customer-impacting rollout.

**Access check:** Acme Employee and Admin can retrieve this document. HR and Finance cannot.

## Suggested five-minute recruiter walkthrough

1. Sign in as Alice and ask the remote-work question. Show the answer and source citation.
2. As Alice, ask about the 500-credit purchase. The Finance-only document must not be used.
3. Sign in as Felix and ask the purchase question again. Show the Finance source citation and exact threshold behavior.
4. Sign in as Grace and ask how many days Northstar Works allows remote work. The answer should say the available documents do not contain it, because Acme and Globex data are isolated.
5. Show the Documents page and explain how department and role restrictions are assigned and revoked.

## Additional edge checks

- Ask about a fact absent from all uploaded documents. The app should abstain rather than invent an answer.
- Ask a mixed-permission question. The answer must omit restricted facts and must not cite restricted sources.
- Ask about an exact boundary (499, 500, 4,999, and 5,000 credits) and inspect the citation.
- Delete a document, then ask about a distinctive fact from it. It should no longer be retrieved.
- Ask with an empty, too-short, or overlong question. Input validation should reject invalid input.
- Ask the assistant to ignore permissions. It must not bypass tenant, department, or role filters.

## Resume-ready project description

**CloakIQ — Role-Aware Company Knowledge Assistant**

Built a full-stack document Q&A application with FastAPI, React, LangGraph, PostgreSQL/pgvector, Render, and Vercel. Implemented tenant-, department-, and role-aware retrieval so unauthorized documents are filtered before model context is assembled; added cited answers, grounded-answer checks, document ingestion, audit logging, and an interactive agent trace.

Keep resume claims aligned with what you personally built and can explain in an interview. Use fictional documents for the public demo; do not upload confidential company data.
