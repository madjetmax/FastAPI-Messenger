import logging 
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.middleware.cors import CORSMiddleware

import uvicorn

from src.middlewares import base as base_middlewares
from src.config import settings
from src.celery_tasks import broker as tasks_broker

from src.auth  import views as auth_views
from src.chats import views as chats_views
from src.chats.services import remove_all_users_ws_connections

from src import redis_client


# on app start
@asynccontextmanager
async def app_lifespan(app: FastAPI):
    # start celery broker
    # tasks_broker.app.start()

    # clear all users ws connections in redis
    await remove_all_users_ws_connections(redis_client.client)
    
    yield

    # chast ws manager pubsub
    await chats_views.ws_manager.pubsub_manager.unsubscribe_all_channels()
    # start celery broker
    # tasks_broker.app.close()

app = FastAPI(
    debug=settings.debug,
    title=settings.project_name,
    openapi_url=settings.open_api_url,
    docs_url =  "/docs"  if settings.debug else None,
    redoc_url = "/redoc" if settings.debug else None,
    lifespan=app_lifespan
)
# include routers
app.include_router(
    auth_views.router,
    prefix=settings.api_v1
)
app.include_router(
    chats_views.router,
    prefix=settings.api_v1
)

# set security middlewares
origins = [
    f"http://localhost:{settings.front_end_port}",
    f"http://localhost:8000",
    f"https://{settings.domain}"
]
app.add_middleware(
    CORSMiddleware, 
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

app.add_middleware(
    TrustedHostMiddleware, allowed_hosts={
        "localhost", settings.domain, f"*.{settings.domain}"
    }
)

# set app middlewares
app.add_middleware(
    base_middlewares.BaseDBSessionMiddleware
)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    uvicorn.run(app, host="0.0.0.0", port=8000)