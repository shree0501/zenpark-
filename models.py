from pydantic import BaseModel, Field


class BookingRequest(BaseModel):
    lot_id: int
    user: str = Field(min_length=1, max_length=60)
    start: str = Field(description="ISO 8601 start time, e.g. 2026-12-05T10:00:00Z")
    hours: int = Field(ge=1, le=24)


class DetectionsRequest(BaseModel):
    occupied_spots: list[int]
