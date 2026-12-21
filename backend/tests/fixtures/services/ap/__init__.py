"""Fixture accounts-payable domain — VIRTUAL-EMPLOYEES.md §8, as capabilities.

Test-only: Cradle ships no business domain. Each function only authorizes and
echoes, so tests exercise who may call what, not AP itself. The keys are
inserted into ``system_functions`` by the tests that use them.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from agent.authz import Principal, requires
from agent.authz.facts import fact
from agent.authz.permissions import project
from agent.authz.records import case_record
from agent.seats.gaps import declare_gap
from agent.seats.piles import pile
from agent.services.errors import Invalid
from agent.tools import CustomTool

KEYS = ("example_invoice:read", "example_invoice:match", "example_payment_run:prepare", "example_payment_run:release",
        "example_supplier_message:send", "example_invoice:annotate", "example_payment_run:add_invoice",
        "example_invoice:ingest", "example_purchase_order:send", "example_purchase_order:read",
        "example_stock:list")


#: The fixture's "invoices table": status and since when, per invoice id — what
#: the piles below read, as a project's piles would read its own tables.
INVOICES: dict[str, dict[str, Any]] = {}


def _set(invoice_id: str, status: str, since: datetime | None = None) -> None:
    INVOICES.setdefault(invoice_id, {}).update(status=status, since=since or datetime.now(UTC))


@requires("example_invoice:ingest", risk="write", entity="invoice_id")
def ingest_invoice(principal: Principal, invoice_id: str, supplier: str, total: float,
                   ) -> dict[str, Any]:
    _set(invoice_id, "filed")
    INVOICES[invoice_id].update(supplier=supplier, total=total)
    return {"id": invoice_id, "supplier": supplier, "total": total}


@requires("example_invoice:read", risk="read", entity="invoice_id")
def read_invoice(principal: Principal, invoice_id: str) -> dict[str, Any]:
    return {"id": invoice_id, "total": 1200, **INVOICES.get(invoice_id, {})}


@requires("example_invoice:match", risk="write", entity="invoice_id")
def match_invoice(principal: Principal, invoice_id: str, purchase_order: str) -> dict[str, Any]:
    """Fails on purchase order "BAD", so a test can see a failed action leaves no
    journal entry."""
    if purchase_order == "BAD":
        raise Invalid("no such purchase order")
    _set(invoice_id, "matched")
    return {"id": invoice_id, "matched_to": purchase_order}


@requires("example_payment_run:add_invoice", risk="write", entity="run_id",
          related={"example_invoice": "invoice_ids"})
def add_invoices_to_run(principal: Principal, run_id: str, invoice_ids: list[str],
                        ) -> dict[str, Any]:
    """The payment run is the case; each invoice it takes in is a related case."""
    for invoice_id in invoice_ids:
        _set(invoice_id, "in_run")
    return {"run": run_id, "invoices": invoice_ids}


@requires("example_payment_run:prepare", risk="write", ledger={"prepared_total": "total"},
          learns=False)
def prepare_payment_run(principal: Principal, total: float) -> dict[str, Any]:
    """Refuses a negative total after the limits passed, so a test can see that a
    failed action adds nothing to the ledger."""
    if total < 0:
        raise Invalid("a payment run cannot be negative")
    return {"prepared": total}


@requires("example_payment_run:release", risk="irreversible")
def release_payment_run(principal: Principal, run_id: str) -> dict[str, Any]:
    return {"released": run_id}


#: Test hooks run inside the outside call, where the real email would go —
#: to look at what is held then, or to make the outside service fail.
ON_SEND: list[Any] = []


@requires("example_supplier_message:send", risk="external", ledger={"messages_sent": 1})
def send_supplier_message(principal: Principal, supplier: str, text: str) -> dict[str, Any]:
    for hook in ON_SEND:
        hook()
    return {"sent_to": supplier}


@requires("example_purchase_order:send", risk="external", entity="order_id",
          ledger={"ordered_total": "total"})
def send_purchase_order(principal: Principal, order_id: str, supplier: str,
                        total: float) -> dict[str, Any]:
    """An outside call on a record: what a pre-approval rule is for (#95)."""
    if supplier == "down":
        raise Invalid("the supplier's ordering service is down")
    return {"id": order_id, "sent_to": supplier}


@requires("example_purchase_order:read", risk="read", entity="order_id")
def read_purchase_order(principal: Principal, order_id: str) -> dict[str, Any]:
    return {"id": order_id}


#: The fixture's stock list, two garages — read through the caller's row and column
#: restrictions, as a project's read would (CRADLE-DECISIONS.md #104).
STOCK = ({"part": "BRK-22", "garage": "colombo", "price": 120, "cost": 80},
         {"part": "BRK-22", "garage": "jaffna", "price": 125, "cost": 82})


@requires("example_stock:list", risk="read")
def list_stock(principal: Principal) -> list[dict[str, Any]]:
    perms = principal.permissions
    assert perms is not None  # nosec B101 - the gate let it through, so it was resolved
    rows = [r for r in STOCK if (f := perms.filter_for("example_stock")) is None
            or f.admits(r)]
    return project(rows, "example_stock", perms)


@requires("example_invoice:annotate", entity="invoice_id")
def annotate_invoice(principal: Principal, invoice_id: str, note: str) -> dict[str, Any]:
    """Declares no risk class — most restrictive, so an agent always asks first."""
    return {"id": invoice_id, "note": note}


@pile("example_invoice:unmatched")
def unmatched(conn: Any, seat: Any) -> list[tuple[str, datetime | None]]:
    return [(i, r["since"]) for i, r in INVOICES.items() if r["status"] == "filed"]


@pile("example_invoice:matched")
def matched(conn: Any, seat: Any) -> list[tuple[str, datetime | None]]:
    return [(i, r["since"]) for i, r in INVOICES.items() if r["status"] == "matched"]


@case_record("example_invoice")
def invoice_record(conn: Any, invoice_id: str) -> dict[str, Any] | None:
    """How a case view checks an invoice against a row filter."""
    record = INVOICES.get(invoice_id)
    return None if record is None else {"id": invoice_id, **record}


SUPPLIERS_ON_RECORD = {"acme", "globex"}


@fact("example_supplier_on_record")
def example_supplier_on_record(conn: Any, args: Any) -> bool:
    """A real project would query its suppliers table with ``conn``."""
    if args.get("supplier") == "boom":
        raise RuntimeError("supplier lookup failed")
    return args.get("supplier") in SUPPLIERS_ON_RECORD


declare_gap("example_supplier_terms", "A supplier's payment terms: days and discount.")

TOOLS = [
    CustomTool("ingest_invoice", "File an incoming invoice", ingest_invoice),
    CustomTool("read_invoice", "Read an invoice", read_invoice),
    CustomTool("match_invoice", "Match an invoice to its purchase order", match_invoice),
    CustomTool("prepare_payment_run", "Prepare a payment run", prepare_payment_run),
    CustomTool("release_payment_run", "Release a payment run", release_payment_run),
    CustomTool("send_supplier_message", "Email a supplier", send_supplier_message),
    CustomTool("send_purchase_order", "Send a purchase order to a supplier", send_purchase_order),
    CustomTool("read_purchase_order", "Read a purchase order", read_purchase_order),
    CustomTool("annotate_invoice", "Add a note to an invoice", annotate_invoice),
    CustomTool("add_invoices_to_run", "Add invoices to a payment run", add_invoices_to_run),
    CustomTool("list_stock", "List the parts in stock, with prices", list_stock),
]
