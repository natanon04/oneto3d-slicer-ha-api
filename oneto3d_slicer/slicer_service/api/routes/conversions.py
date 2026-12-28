from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel

from slicer_service.api.errors import ApiError
from slicer_service.auth.deps import require_permission
from slicer_service.config import Settings, get_settings
from slicer_service.db.models import ApiKey
from slicer_service.jobs.conversions import create_conversion, get_conversion, result_key
from slicer_service.runtime import get_storage

router = APIRouter()


class CreateConversionBody(BaseModel):
    conversionId: str
    fileUrl: str


@router.post("/v1/conversions", status_code=202)
def create_conversion_route(
    body: CreateConversionBody,
    settings: Settings = Depends(get_settings),
    key: ApiKey = Depends(require_permission("convert:create")),
):
    return create_conversion(settings, key, body.conversionId, body.fileUrl)


@router.get("/v1/conversions/{conversion_id}")
def get_conversion_route(
    conversion_id: str,
    settings: Settings = Depends(get_settings),
    key: ApiKey = Depends(require_permission("convert:create")),
):
    return get_conversion(settings, key, conversion_id)


@router.get("/v1/conversions/{conversion_id}/result")
def get_conversion_result_route(
    conversion_id: str,
    settings: Settings = Depends(get_settings),
    key: ApiKey = Depends(require_permission("convert:create")),
):
    if get_conversion(settings, key, conversion_id)["status"] != "completed":
        raise ApiError(409, "NOT_READY", "conversion is not completed")
    return Response(get_storage().get_bytes(result_key(conversion_id)), media_type="model/stl")
