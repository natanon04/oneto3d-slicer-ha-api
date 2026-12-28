from fastapi import HTTPException
from fastapi.responses import JSONResponse


def error_body(code: str, message: str, details: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or {}}}


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(status_code=status_code, detail=error_body(code, message, details))
        self.code = code


def api_error_response(exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.detail)
