"""TEST-ONLY minimal PostgreSQL driver over libpq (ctypes), used to run the test suite against a
real PostgreSQL server on machines without psycopg. Production uses the real psycopg package."""
import ctypes as C
import ctypes.util
import re
from decimal import Decimal

_pq = C.CDLL(ctypes.util.find_library("pq") or "libpq.so.5")
for name, res, args in [
    ("PQconnectdb", C.c_void_p, [C.c_char_p]), ("PQstatus", C.c_int, [C.c_void_p]), ("PQerrorMessage", C.c_char_p, [C.c_void_p]),
    ("PQfinish", None, [C.c_void_p]), ("PQclear", None, [C.c_void_p]), ("PQresultStatus", C.c_int, [C.c_void_p]),
    ("PQexecParams", C.c_void_p, [C.c_void_p, C.c_char_p, C.c_int, C.c_void_p, C.POINTER(C.c_char_p), C.c_void_p, C.c_void_p, C.c_int]),
    ("PQntuples", C.c_int, [C.c_void_p]), ("PQnfields", C.c_int, [C.c_void_p]), ("PQfname", C.c_char_p, [C.c_void_p, C.c_int]),
    ("PQftype", C.c_uint, [C.c_void_p, C.c_int]), ("PQgetvalue", C.c_char_p, [C.c_void_p, C.c_int, C.c_int]),
    ("PQgetisnull", C.c_int, [C.c_void_p, C.c_int, C.c_int]), ("PQcmdTuples", C.c_char_p, [C.c_void_p]),
    ("PQresultErrorField", C.c_char_p, [C.c_void_p, C.c_int])]:
    fn = getattr(_pq, name)
    fn.restype, fn.argtypes = res, args


class Error(Exception):
    pass


ERRORS = {code: type(name, (Error,), {}) for code, name in (
    ("23505", "UniqueViolation"), ("23503", "ForeignKeyViolation"), ("23514", "CheckViolation"), ("23502", "NotNullViolation"),
    ("22P02", "InvalidTextRepresentation"))}
CASTS = {20: int, 21: int, 23: int, 700: float, 701: float, 1700: Decimal}


class Cursor:
    def __init__(self, conn):
        self.conn, self.rows, self.description, self.rowcount = conn, [], None, 0

    def execute(self, sql, params=()):
        if not self.conn.in_tx and not self.conn.autocommit:
            self.conn.raw_exec("BEGIN")
            self.conn.in_tx = True
        counter = iter(range(1, 100000))
        sql = re.sub(r"%%|%s", lambda m: "%" if m.group() == "%%" else f"${next(counter)}", sql)
        self.rows, self.description, self.rowcount = self.conn.raw_exec(sql, params)
        return self

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows

    def fetchmany(self, n):
        part, self.rows = self.rows[:n], self.rows[n:]
        return part


class Conn:
    def __init__(self, url, autocommit=False):
        self.pg = _pq.PQconnectdb(url.encode())
        self.in_tx, self.autocommit = False, autocommit
        if _pq.PQstatus(self.pg) != 0:
            raise Error(_pq.PQerrorMessage(self.pg).decode())

    def raw_exec(self, sql, params=()):
        values = (C.c_char_p * len(params))(*[None if p is None else str(int(p) if isinstance(p, bool) else p).encode() for p in params])
        res = _pq.PQexecParams(self.pg, sql.encode(), len(params), None, values, None, None, 0)
        try:
            status = _pq.PQresultStatus(res)
            if status not in (1, 2):
                code = (_pq.PQresultErrorField(res, ord("C")) or b"").decode()
                raise ERRORS.get(code, Error)(_pq.PQerrorMessage(self.pg).decode() + "\n" + sql[:600])
            fields = range(_pq.PQnfields(res))
            types = [CASTS.get(_pq.PQftype(res, i), str) for i in fields]
            rows = [tuple(None if _pq.PQgetisnull(res, r, i) else types[i](_pq.PQgetvalue(res, r, i).decode()) for i in fields)
                    for r in range(_pq.PQntuples(res))]
            desc = [(_pq.PQfname(res, i).decode(),) for i in fields] if status == 2 else None
            count = _pq.PQcmdTuples(res)
            return rows, desc, int(count) if count else 0
        finally:
            _pq.PQclear(res)

    def cursor(self):
        return Cursor(self)

    def _end(self, command):
        if self.in_tx:
            self.raw_exec(command)
            self.in_tx = False

    def commit(self):
        self._end("COMMIT")

    def rollback(self):
        self._end("ROLLBACK")

    def close(self):
        if self.pg:
            _pq.PQfinish(self.pg)
            self.pg = None


def connect(url, autocommit=False):
    return Conn(url, autocommit)
