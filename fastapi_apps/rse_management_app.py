from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..routers import beacon
from ..globals import WEB_FRONTEND_DIR

RSE_WEB_DIR = WEB_FRONTEND_DIR / "rse_web_front"

import logging
root_logger = logging.getLogger()
root_logger.setLevel(logging.DEBUG)

root_app = FastAPI(title="RSE API")

@root_app.get('/', include_in_schema=False)
async def get_index():
    return FileResponse(RSE_WEB_DIR / 'index.html')

@root_app.get('/home.svg', include_in_schema=False)
async def favicon():
    return FileResponse(RSE_WEB_DIR / 'home.svg')     # not in the folder yet (TODO.md)

root_app.include_router(beacon.router)

# Serve the static HTML files for each subapp
root_app.mount("/", StaticFiles(directory=RSE_WEB_DIR), name="static")