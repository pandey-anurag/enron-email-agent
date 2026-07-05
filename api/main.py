from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.routers import db, mail, graph

app = FastAPI(title="Enron Email Agent API", version="0.1.0")

STATIC_DIR = Path(__file__).parent / "static"

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def ui():
    return FileResponse(STATIC_DIR / "index.html")


app.include_router(db.router, prefix="/db", tags=["db"])
app.include_router(mail.router, prefix="/mail", tags=["mail"])
app.include_router(graph.router, prefix="/graph", tags=["graph"])
