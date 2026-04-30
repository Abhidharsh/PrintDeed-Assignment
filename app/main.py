from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import api_router

app = FastAPI(
    title="Document Processing System",
    description=(
        "JSON Execution Envelope pipeline: Validate → AI Match → Decide → Deliver. "
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/", tags=["root"])
async def root():
    return {
        "service": "document-processing-system",
        "version": "1.0.0",
        "endpoints": ["/health", "/validate", "/match", "/process"],
    }
