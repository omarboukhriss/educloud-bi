from flask import current_app, jsonify
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status, message, fields=None, extra=None):
        super().__init__(message)
        self.status, self.message, self.fields, self.extra = status, message, fields, extra


def not_found(what="Resource"):
    return ApiError(404, f"{what} not found")


def forbidden(message="You are not allowed to perform this action"):
    return ApiError(403, message)


def invalid(message, field=None):
    return ApiError(422, message, {field: message} if field else None)


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def api_error(e):
        body = {"error": e.message, **({"fields": e.fields} if e.fields else {}), **(e.extra or {})}
        return jsonify(body), e.status

    @app.errorhandler(ValidationError)
    def validation(e):
        fields = {".".join(str(p) for p in err["loc"]) or "body": err["msg"].removeprefix("Value error, ") for err in e.errors()}
        return jsonify(error="Please check the highlighted fields", fields=fields), 422

    @app.errorhandler(HTTPException)
    def http(e):
        messages = {404: "Resource not found", 405: "Method not allowed", 413: "The uploaded data is too large"}
        return jsonify(error=messages.get(e.code, e.description)), e.code

    @app.errorhandler(Exception)
    def server(e):
        # Database constraint violations become a 409 without leaking SQL details.
        if type(e).__name__ in ("IntegrityError", "UniqueViolation", "ForeignKeyViolation", "CheckViolation", "NotNullViolation"):
            current_app.logger.warning("Integrity error: %s", e)
            return jsonify(error="This change conflicts with existing data (duplicate, or still referenced elsewhere)."), 409
        if type(e).__name__ in ("InvalidTextRepresentation", "DataError", "NumericValueOutOfRange", "OverflowError"):
            return jsonify(error="One of the values has the wrong format."), 422
        current_app.logger.exception("Unhandled error")
        return jsonify(error="Something went wrong on our side. Please try again."), 500
