from fastapi import FastAPI
from api.routers import files, emails, chats, db

app = FastAPI(title="FreightFlow Data API", version="0.1.0")
app.include_router(files.router, prefix="/files", tags=["files"])
app.include_router(emails.router, prefix="/emails", tags=["emails"])
app.include_router(chats.router, prefix="/chats", tags=["chats"])
app.include_router(db.router, prefix="/db", tags=["db"])
