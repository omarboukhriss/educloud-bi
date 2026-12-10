"""Grade averages.

subject average = sum(score x assessment coefficient) / sum(assessment coefficient)
term / general average = sum(subject average x subject coefficient) / sum(subject coefficient)
"""
from collections import defaultdict

from flask import g

from ..db import db
from ..util import marks, r2


def grade_sums(year_id, *, student_ids=None, term=None, class_id=None, subject_id=None, date_from=None, date_to=None):
    """One aggregated row per (student, term, subject) - the database does the heavy lifting."""
    where, params = ["g.school_id = ?", "e.academic_year_id = ?"], [g.school_id, year_id]
    if student_ids is not None:
        where.append(f"g.student_id IN ({marks(student_ids)})")
        params += student_ids
    for cond, value in (("e.term = ?", term), ("e.class_id = ?", class_id), ("e.subject_id = ?", subject_id),
                        ("e.date >= ?", date_from), ("e.date <= ?", date_to)):
        if value:
            where.append(cond)
            params.append(value)
    return db().query(
        f"""SELECT g.student_id, e.term, e.subject_id, SUM(g.score * e.coefficient) AS total, SUM(e.coefficient) AS weight
            FROM grades g JOIN evaluations e ON e.id = g.evaluation_id
            WHERE {' AND '.join(where)} GROUP BY g.student_id, e.term, e.subject_id""", params)


def coefficients():
    return {r["id"]: r["coefficient"] for r in db().query("SELECT id, coefficient FROM subjects WHERE school_id = ?", (g.school_id,))}


def weighted(subject_averages, coefs):
    total = sum(avg * coefs.get(s, 1) for s, avg in subject_averages.items())
    weight = sum(coefs.get(s, 1) for s in subject_averages)
    return total / weight if weight else None


def student_averages(rows, coefs=None):
    """{student: {"general": x, "terms": {t: x}, "subjects": {s: x}, "by_term": {t: {s: x}}}}"""
    coefs = coefs or coefficients()
    sums = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    by_term = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        acc = sums[row["student_id"]][row["subject_id"]]
        acc[0] += row["total"]
        acc[1] += row["weight"]
        by_term[row["student_id"]][row["term"]][row["subject_id"]] = row["total"] / row["weight"]
    result = {}
    for sid, subjects in sums.items():
        annual = {s: t / w for s, (t, w) in subjects.items()}
        result[sid] = {
            "general": r2(weighted(annual, coefs)),
            "subjects": {s: r2(v) for s, v in annual.items()},
            "terms": {t: r2(weighted(v, coefs)) for t, v in sorted(by_term[sid].items())},
            "by_term": {t: {s: r2(x) for s, x in v.items()} for t, v in by_term[sid].items()},
        }
    return result


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None
