"""Fees, invoices and payments."""
from typing import Literal

from flask import Blueprint, g, request
from pydantic import Field

from ..db import db
from ..errors import forbidden, invalid, not_found
from ..pdf import pdf_response
from ..scope import check_refs, get_owned, student_condition, year_from_request
from ..security import require
from ..services import Schema, audit, body, list_response, notify, patch
from ..util import marks, r2, today
from .types import Date, Name

bp = Blueprint("finance", __name__)


def invoices_view():
    """Invoices with paid amount, balance and a status derived at query time (never stale)."""
    sql = """SELECT * FROM (
      SELECT i.id, i.number, i.fee_id, i.student_id, i.academic_year_id, i.amount, i.issued_on, i.due_date, f.name AS fee,
        s.first_name || ' ' || s.last_name AS student, s.parent_id, p.first_name || ' ' || p.last_name AS parent,
        c.name AS class_name, s.class_id, COALESCE(pd.paid, 0) AS paid, i.amount - COALESCE(pd.paid, 0) AS balance,
        CASE WHEN COALESCE(pd.paid, 0) >= i.amount - 0.0005 THEN 'paid' WHEN i.due_date < ? THEN 'overdue'
             WHEN COALESCE(pd.paid, 0) > 0 THEN 'partially_paid' ELSE 'pending' END AS status
      FROM invoices i JOIN fees f ON f.id = i.fee_id JOIN students s ON s.id = i.student_id
      LEFT JOIN parents p ON p.id = s.parent_id LEFT JOIN classes c ON c.id = s.class_id
      LEFT JOIN (SELECT invoice_id, SUM(amount) AS paid FROM payments WHERE school_id = ? GROUP BY invoice_id) pd ON pd.invoice_id = i.id
      WHERE i.school_id = ?) AS v"""
    return sql, [today(), g.school_id, g.school_id]


INVOICE_SORTS = {"due_date": "v.due_date", "student": "v.student", "amount": "v.amount", "balance": "v.balance", "number": "v.number", "status": "v.status"}


@bp.get("/invoices")
@require("finance:read")
def invoices():
    year = year_from_request()
    sql, params = invoices_view()
    cond, ids = student_condition("v.student_id")
    result = list_response(
        sql, ["v.academic_year_id = ?", cond], [*params, year["id"], *ids], search=("v.student", "v.parent", "v.number", "v.fee"),
        filters={"status": "v.status = ?", "student_id": "v.student_id = ?", "parent_id": "v.parent_id = ?", "class_id": "v.class_id = ?",
                 "fee_id": "v.fee_id = ?", "from": "v.due_date >= ?", "to": "v.due_date <= ?",
                 "unpaid": "v.balance > 0.0005 AND ? <> ''"},
        sorts=INVOICE_SORTS, default_sort="v.due_date DESC, v.id DESC",
        export=("invoices", ["number", "student", "parent", "class_name", "fee", "amount", "paid", "balance", "due_date", "status"]))
    if isinstance(result, dict):
        totals = db().one(f"""SELECT COALESCE(SUM(amount), 0) AS expected, COALESCE(SUM(paid), 0) AS collected,
                              COALESCE(SUM(balance), 0) AS outstanding FROM ({sql} WHERE v.academic_year_id = ? AND {cond}) AS t""",
                          [*params, year["id"], *ids])
        totals["rate"] = r2(100 * totals["collected"] / totals["expected"], 1) if totals["expected"] else None
        result["totals"] = totals
    return result


def one_invoice(iid):
    sql, params = invoices_view()
    cond, ids = student_condition("v.student_id")
    row = db().one(f"{sql} WHERE v.id = ? AND {cond}", [*params, iid, *ids])
    if not row:
        raise not_found("Invoice")
    return row


@bp.get("/invoices/<int:iid>")
@require("finance:read")
def invoice(iid):
    return {"invoice": one_invoice(iid), "payments": db().query(
        "SELECT id, amount, paid_on, method, reference FROM payments WHERE school_id = ? AND invoice_id = ? ORDER BY paid_on", (g.school_id, iid))}


@bp.get("/invoices/<int:iid>/pdf")
@require("finance:read")
def invoice_pdf(iid):
    i = one_invoice(iid)
    payments = db().query("SELECT paid_on, method, reference, amount FROM payments WHERE school_id = ? AND invoice_id = ? ORDER BY paid_on", (g.school_id, iid))
    school = db().scalar("SELECT name FROM schools WHERE id = ?", (g.school_id,))
    return pdf_response(f"{i['number']}.pdf", f"Invoice {i['number']}", [
        ("p", school), ("p", f"Student: {i['student']}  |  Parent: {i['parent'] or '-'}"),
        ("table", [["Fee", "Amount (DT)", "Paid", "Balance", "Due date", "Status"],
                   [i["fee"], f"{i['amount']:.3f}", f"{i['paid']:.3f}", f"{i['balance']:.3f}", i["due_date"], i["status"].replace("_", " ")]]),
        ("h", "Payments"),
        ("table", [["Date", "Method", "Reference", "Amount (DT)"]] + [[p["paid_on"], p["method"], p["reference"], f"{p['amount']:.3f}"] for p in payments]
         + ([] if payments else [["-", "-", "-", "-"]]))])


class Fee(Schema):
    name: Name
    level: str | None = Field(None, max_length=80)
    amount: float = Field(gt=0, le=1_000_000)
    due_date: Date


class FeeEdit(Schema):
    name: Name
    due_date: Date


@bp.get("/fees")
@require("finance:read")
def fees():
    if g.user["role"] == "parent":
        raise forbidden()
    year = year_from_request()
    return list_response(
        """SELECT f.*, (SELECT COUNT(*) FROM invoices i WHERE i.fee_id = f.id) AS invoices FROM fees f""",
        ["f.school_id = ?", "f.academic_year_id = ?"], [g.school_id, year["id"]], search=("f.name", "f.level"),
        sorts={"name": "f.name", "amount": "f.amount", "due_date": "f.due_date"}, default_sort="f.due_date, f.id")


def issue_invoices(fee, year):
    """Create the missing invoices of a fee for every enrolled student (of its level, when set)."""
    where, params = "", []
    if fee["level"]:
        where, params = " AND c.level = ?", [fee["level"]]
    students = db().query(f"""SELECT e.student_id FROM enrollments e JOIN classes c ON c.id = e.class_id
        WHERE e.school_id = ? AND e.academic_year_id = ? AND e.withdrawn_on IS NULL{where}
        AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.fee_id = ? AND i.student_id = e.student_id)""",
                          [g.school_id, year["id"], *params, fee["id"]])
    for s in students:
        db().insert("invoices", {"school_id": g.school_id, "fee_id": fee["id"], "student_id": s["student_id"],
                                 "academic_year_id": year["id"], "number": f"INV-{fee['id']:04d}-{s['student_id']:05d}",
                                 "amount": fee["amount"], "issued_on": today(), "due_date": fee["due_date"]})
    return len(students)


@bp.post("/fees")
@require("finance:write")
def create_fee():
    data = body(Fee)
    year = year_from_request()
    if data["level"] and not db().one("SELECT id FROM classes WHERE school_id = ? AND level = ? LIMIT 1", (g.school_id, data["level"])):
        raise invalid("No class has this level", "level")
    fid = db().insert("fees", {**data, "school_id": g.school_id, "academic_year_id": year["id"]})
    count = issue_invoices({**data, "id": fid}, year)
    audit("created fee", "fee", fid, f"{data['name']} ({count} invoices)")
    return {"id": fid, "invoices": count}, 201


@bp.post("/fees/<int:fid>/invoices")
@require("finance:write")
def generate_invoices(fid):
    fee = get_owned("fees", fid, "Fee")
    count = issue_invoices(fee, get_owned("academic_years", fee["academic_year_id"], "Academic year"))
    audit("generated invoices", "fee", fid, f"{count} invoices")
    return {"invoices": count}


@bp.patch("/fees/<int:fid>")
@require("finance:write")
def edit_fee(fid):
    data = patch(FeeEdit, get_owned("fees", fid, "Fee"))
    db().update("fees", data, id=fid, school_id=g.school_id)
    if "due_date" in data:
        db().update("invoices", {"due_date": data["due_date"]}, fee_id=fid, school_id=g.school_id)
    audit("updated fee", "fee", fid, data)
    return {"id": fid}


class Payment(Schema):
    invoice_id: int
    amount: float = Field(gt=0, le=1_000_000)
    paid_on: Date
    method: Literal["cash", "bank_transfer", "card", "cheque"]
    reference: str | None = Field(None, max_length=80)


@bp.get("/payments")
@require("finance:read")
def payments():
    year = year_from_request()
    cond, ids = student_condition("s.id")
    return list_response(
        """SELECT p.id, p.amount, p.paid_on, p.method, p.reference, i.number, i.id AS invoice_id, s.id AS student_id,
           s.first_name || ' ' || s.last_name AS student, f.name AS fee, u.full_name AS recorded_by
           FROM payments p JOIN invoices i ON i.id = p.invoice_id JOIN students s ON s.id = i.student_id JOIN fees f ON f.id = i.fee_id
           LEFT JOIN users u ON u.id = p.recorded_by""",
        ["p.school_id = ?", "i.academic_year_id = ?", cond], [g.school_id, year["id"], *ids],
        search=("s.first_name", "s.last_name", "i.number", "p.reference"),
        filters={"student_id": "s.id = ?", "parent_id": "s.parent_id = ?", "method": "p.method = ?", "from": "p.paid_on >= ?", "to": "p.paid_on <= ?"},
        sorts={"paid_on": "p.paid_on", "amount": "p.amount", "student": "s.last_name"}, default_sort="p.paid_on DESC, p.id DESC",
        export=("payments", ["paid_on", "student", "number", "fee", "amount", "method", "reference", "recorded_by"]))


@bp.post("/payments")
@require("finance:write")
def record_payment():
    data = body(Payment)
    check_refs(data, invoice_id="invoices")
    # Serialise concurrent payments of one invoice (row lock on PostgreSQL, write lock on SQLite).
    db().execute("UPDATE invoices SET amount = amount WHERE id = ? AND school_id = ?", (data["invoice_id"], g.school_id))
    inv = one_invoice(data["invoice_id"])
    if data["amount"] > inv["balance"] + 0.0005:
        raise invalid(f"The amount exceeds the outstanding balance of {inv['balance']:.3f} DT", "amount")
    if data["paid_on"] > today():
        raise invalid("The payment date cannot be in the future", "paid_on")
    pid = db().insert("payments", {**data, "school_id": g.school_id, "recorded_by": g.user["id"] if g.user["school_id"] else None})
    parent = db().scalar("SELECT p.user_id FROM students s JOIN parents p ON p.id = s.parent_id WHERE s.id = ?", (inv["student_id"],))
    notify([parent], "payment", "Payment received", f"{data['amount']:.3f} DT for {inv['student']} ({inv['fee']})", "/finance", key=f"payment:{pid}")
    audit("recorded payment", "payment", pid, f"{data['amount']:.3f} DT on {inv['number']}")
    return {"id": pid}, 201


@bp.delete("/payments/<int:pid>")
@require("finance:write")
def delete_payment(pid):
    row = get_owned("payments", pid, "Payment")
    db().delete("payments", id=pid, school_id=g.school_id)
    audit("cancelled payment", "payment", pid, f"{row['amount']:.3f} DT, invoice {row['invoice_id']}")
    return {"ok": True}


@bp.get("/payments/report")
@require("finance:read")
def payment_report():
    if g.user["role"] == "parent":
        raise forbidden()
    year = year_from_request()
    sql, params = invoices_view()
    rows = db().query(f"""SELECT class_name, COUNT(*) AS invoices, SUM(amount) AS expected, SUM(paid) AS collected, SUM(balance) AS outstanding
        FROM ({sql} WHERE v.academic_year_id = ?) AS t GROUP BY class_name ORDER BY class_name""", [*params, year["id"]])
    table = [["Class", "Invoices", "Expected (DT)", "Collected (DT)", "Outstanding (DT)"]] + [
        [r["class_name"], r["invoices"], f"{r['expected']:.3f}", f"{r['collected']:.3f}", f"{r['outstanding']:.3f}"] for r in rows]
    total = [sum(r[k] for r in rows) for k in ("invoices", "expected", "collected", "outstanding")]
    table.append(["Total", total[0], *(f"{v:.3f}" for v in total[1:])])
    audit("exported", "payment-report")
    return pdf_response("payment-report.pdf", f"Payment report {year['name']}", [("p", f"Generated on {today()}"), ("table", table)])
