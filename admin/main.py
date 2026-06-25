from fastapi import FastAPI, Depends, Request
from fastapi.staticfiles import StaticFiles
from admin.auth import verify_token
from admin.routes import dashboard, users, subscriptions, payments, grant, ai
from webapp.api import router as webapp_router
from webapp.nutrition import router as nutrition_router

app = FastAPI(title="FitFlow Admin", docs_url=None, redoc_url=None)


@app.middleware("http")
async def add_no_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/webapp"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


_auth = [Depends(verify_token)]

app.include_router(dashboard.router,      prefix="/admin",               dependencies=_auth)
app.include_router(users.router,          prefix="/admin/users",         dependencies=_auth)
app.include_router(subscriptions.router,  prefix="/admin/subscriptions", dependencies=_auth)
app.include_router(payments.router,       prefix="/admin/payments",      dependencies=_auth)
app.include_router(grant.router,          prefix="/admin/grant",         dependencies=_auth)
app.include_router(ai.router,             prefix="/admin/ai",            dependencies=_auth)

app.include_router(webapp_router,    prefix="/webapp/api")
app.include_router(nutrition_router, prefix="/webapp/api/nutrition")
app.mount("/webapp", StaticFiles(directory="webapp/static", html=True), name="webapp")
