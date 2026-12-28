from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler as drf_handler


class Problem(APIException):
    """An expected failure with a sentence the reader can act on and a code for the UI."""

    status_code = 400

    def __init__(self, message: str, code: str = "problem", status: int = 400, **extra):
        super().__init__(message, code)
        self.status_code = status
        self.extra = extra


def _first_message(detail) -> str:
    if isinstance(detail, dict):
        key, value = next(iter(detail.items()))
        message = _first_message(value)
        return message if key == "non_field_errors" else f"{key}: {message}"
    if isinstance(detail, list):
        return _first_message(detail[0])
    return str(detail)


def exception_handler(exc, context):
    response = drf_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError):
        response.data = {"message": _first_message(exc.detail), "code": "invalid"}
    elif isinstance(exc, APIException):
        response.data = {"message": str(exc.detail), "code": exc.get_codes()}
        response.data.update(getattr(exc, "extra", {}))
    return response
