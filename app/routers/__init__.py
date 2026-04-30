from fastapi import APIRouter
from app.routers import validation, matching, pipeline

api_router = APIRouter()

api_router.include_router(validation.router)
api_router.include_router(matching.router)
api_router.include_router(pipeline.router)