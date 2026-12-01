from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from agent.graph import SQLCopilotAgent
from api.routes_admin import router as admin_router
from api.routes_auth import router as auth_router
from api.routes_query import router as query_router
from db.connection import DatabaseManager

FRONTEND_INDEX = Path(__file__).resolve().parent.parent / "frontend" / "index.html"


def create_app() -> FastAPI:
    app = FastAPI(title="SQL Copilot", version="1.0.0")
    db = DatabaseManager()
    app.state.db = db
    app.state.agent = SQLCopilotAgent(db=db)

    app.include_router(auth_router)
    app.include_router(query_router)
    app.include_router(admin_router)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": f"Internal server error: {exc}"})

    @app.get("/", include_in_schema=False)
    def serve_frontend():
        if FRONTEND_INDEX.exists():
            return FileResponse(FRONTEND_INDEX)
        return {"message": "SQL Copilot API running. Frontend not yet built."}

    return app


app = create_app()
