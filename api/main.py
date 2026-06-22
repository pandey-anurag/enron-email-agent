from fastapi import FastAPI
from api.routers import files

app = FastAPI(title="FreightFlow Data API", version="0.1.0")
app.include_router(files.router, prefix="/files", tags=["files"])
