import asyncio
import json
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from redis.asyncio import Redis

from src.main import app
from src import dependecies
from src.database.models.base import Base as BaseDBModel
from src.redis_client import get_redis
from src.config import settings
from src.celery_tasks import broker as celery_tasks_broker

from src.chats.ws_manager import WSManager
from src.redis_client.pubsub import RedisPubSubManager
from src.utils.enums import WSRedisPubSubMessageType

# urls
auth_api_url = f"{settings.api_v1}/auth/"
chats_api_url = f"{settings.api_v1}/chats/"

@pytest.fixture(scope="session")
def event_loop():
    print("getting event loop")
    loop = asyncio.get_event_loop()
    yield loop
    loop.close()

# database
@pytest_asyncio.fixture(scope="session", autouse=True)
async def db_engine():
    engine = create_async_engine(
        settings.db_settings.db_url, # echo=True
        poolclass=NullPool
    )
    # drop db
    if settings.tests_mode:
        print("test mode drop tables")
        async with engine.begin() as conn:
            await conn.run_sync(BaseDBModel.metadata.drop_all)

    # begin and return
    async with engine.begin() as conn:
        await conn.run_sync(BaseDBModel.metadata.create_all)
    yield engine
    await engine.dispose()

@pytest_asyncio.fixture(scope="function")
async def db_session(db_engine):
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = async_sessionmaker(bind=db_engine, expire_on_commit=False)
        async with session() as db_session:
            try:
                yield db_session

            # except Exception:
                # raise
            finally:
                pass
                # await db_session.rollback()
                # await db_session.close()
                # await transaction.rollback()
                # await connection.close()

# override db session dependency in fastapi app

# redis
@pytest_asyncio.fixture(scope="session", autouse=True)
async def begin_redis():
    if settings.tests_mode:
        
        async with get_redis() as redis:
            await redis.flushall(True)
        
        # clear celery tasks redis db
        async with Redis(
            host=settings.redis_client.host, 
            port=settings.redis_client.port, 
            db=settings.celery_tasks.redis_client_celery_tasks_db,
            decode_responses=True
        ) as redis:
            await redis.flushall(True)

@pytest_asyncio.fixture(scope="function")
async def redis():
    async with get_redis() as redis:
        yield redis

@pytest_asyncio.fixture(scope="function")
async def celery_tasks_redis():
    async with Redis(
        host=settings.redis_client.host, 
        port=settings.redis_client.port, 
        db=settings.celery_tasks.redis_client_celery_tasks_db,
        decode_responses=True
    ) as redis:
        yield redis

# test client for requests
@pytest_asyncio.fixture(scope="function")
async def asgi_client(db_session, redis):
    # over ride db session dependency
    def override_db_session():
        yield db_session
    app.dependency_overrides[dependecies.get_db_session] = override_db_session
    # redis
    def override_redis():
        yield redis
    app.dependency_overrides[dependecies.get_redis] = override_redis

    async with AsyncClient(
        transport=ASGITransport(app),
        base_url="http://test",
    ) as ac:
        yield ac
    app.dependency_overrides.clear()


# # celery 
# @pytest.fixture(scope="session")
# def celery_config():
#     print('running celery config')
#     return {"broker_url": settings.celery_tasks_broker_url, "result_backend": settings.celery_tasks_broker_url}


# @pytest.fixture(scope='session', autouse=True)
# def configure_celery(celery_config):
#     celery_tasks_broker.app.conf.update(celery_config)
#     yield
#     celery_tasks_broker.app.conf.update({
#         'broker_url': 'memory://',
#         'result_backend': 'rpc://'
#     })


# websockets

class MockedRedisPubSubManager(RedisPubSubManager):
    def __init__(self, on_channel_message):
        super().__init__(on_channel_message)

    def start_listen_channels(self):
        return None

    async def _listen_channels(self, max_messages_count: int):
        print("_listen_channels run")
        messages_count = 0
        # loop messages in pubsub
        async for message in self.pubsub.listen():
        # while True:
            # get message in pubsub
            # message = await self.pubsub.get_message(True, 0.2)
            print(f"pubsub message: {message}")

            # message = await self.pubsub.handle_message(await self.pubsub.parse_response(block=True))
            if message is None:
                break
            message_type = message.get("type")

            # skip subscribe and unsubscribe message
            if message_type in (WSRedisPubSubMessageType.SUBSCRIBE, WSRedisPubSubMessageType.UNSUBSCRIBE):
                # increase messages count and break listen loop
                messages_count += 1
                if messages_count >= max_messages_count:
                    break
                continue

            message_data: dict = json.loads(message.get("data", "{}"))
            # get message channel
            channel: str = message.get("channel")
            channel_id = channel.removeprefix(self.CHANNELS_PREFIX)
            # handle message for channel
            await self.on_channel_message(int(channel_id), message_data)

            # increase messages count and break listen loop
            messages_count += 1
            if messages_count >= max_messages_count:
                break

class MockedWSManager(WSManager):
    def __init__(self):
        super().__init__()
        self.pubsub_manager = MockedRedisPubSubManager(self.on_channel_message)

    async def listen_channels(self, max_messages_count: int):
        return await self.pubsub_manager._listen_channels(max_messages_count)

ws_manager_users_connections: dict = None

@pytest_asyncio.fixture(scope="session")
async def ws_manager():
    # global ws_manager_users_connections
    ws_manager: MockedWSManager = MockedWSManager()
    # # set ws connections
    # if ws_manager_users_connections:
    #     ws_manager.users_connections = ws_manager_users_connections

    #     # subscribe channels in pubsub
    #     channels = [
    #         f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{user_id}"
    #         for user_id in ws_manager.users_connections.keys()
    #     ]
    #     await ws_manager.pubsub_manager.pubsub.subscribe(*channels)

    # print(f"redis get1: {await ws_manager.pubsub_manager.redis.get("key")}")
    print("getting ws_manager")
    yield ws_manager

    # # set ws connections
    # ws_manager_users_connections = ws_manager.users_connections

    # print(f"redis get2: {await ws_manager.pubsub_manager.redis.get("key")}")
    # await ws_manager.pubsub_manager.unsubscribe_all_channels()