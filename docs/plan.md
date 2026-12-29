# ProcureFlow plan

An employee describes a purchase in plain words. An AI agent extracts the details, Python compares
supplier quotes and checks budget and policy, and a manager decides. Only a manager's approval
creates a purchase order (PO). Finance later matches the invoice against that PO.

## Layers

| Folder | Responsibility |
|---|---|
| `app/domain/` | Pure Python rules: state machine, scoring, policy, invoice matching |
| `app/services/` | Database transactions and permission scoping |
| `app/api/`, `app/web/` | Thin JSON and HTMX routes that call the same services |
| `app/agent/` | LangGraph graph and the LLM interface |
| `app/worker.py` | Background jobs |

## Request statuses

    PROCESSING -> NEEDS_INFO -> PROCESSING
    PROCESSING -> PENDING_APPROVAL -> APPROVED (PO created) or REJECTED
    PROCESSING -> FAILED (with a reason)

Any other change is refused.

## Agent graph

    extract (LLM) -> ask_question [interrupt] -> extract, when something essential is missing
    extract -> compare_quotes -> check_budget_and_policy -> explain (LLM)
            -> save_recommendation -> wait_for_manager [interrupt] -> finish

## Decisions

1. Approval happens outside the graph, in one transaction: lock the request, lock the budget, then
   save the decision, reservation, PO and audit entry. The graph resumes only after the commit.
2. A periodic job resumes any graph whose resume message was lost.
3. The budget check during analysis is a warning. The check at approval, under a lock, is final.
4. Scoring drops quotes over the price limit or deadline, then weights price 50%, delivery 30% and
   rating 20%.
5. The LLM sees supplier text only after Python has chosen the supplier.
6. Login uses a short-lived JWT in an HttpOnly cookie plus a CSRF token, with no refresh token.

## Simplifications

One item type per request, one invoice per PO, INR only, no GST. Admins cannot approve requests.
