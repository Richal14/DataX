"""Serves the built interface next to the API, so that a host needs to run only one program."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

SECURITY = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin"}


def serve(app: FastAPI, folder: Path) -> None:
    root = folder.resolve()
    if not (root / "index.html").is_file():
        raise RuntimeError(f"DATAX_WEB_DIR has no index.html: {root}. Run 'npm run build' in frontend first.")

    @app.get("/{path:path}", include_in_schema=False)
    def interface(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        file = (root / path).resolve()
        if file.is_relative_to(root) and file.is_file():
            # Built files carry a hash of their content in their name, so they never change.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={**SECURITY, "Cache-Control": cache})
        if path.startswith("assets/"):
            raise HTTPException(404, "Not Found")
        return FileResponse(root / "index.html", headers={**SECURITY, "Cache-Control": "no-cache"})
