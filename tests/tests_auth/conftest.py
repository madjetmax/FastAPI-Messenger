import json
from datetime import timedelta
from unittest.mock import AsyncMock
import pytest_asyncio
from src.config import settings
from src import config
from tests.tests_chats import conftest as chats_conftest
from dataclasses import dataclass

# from src.redis_client.pubsub import RedisPubSubManager
# from src.chats.ws_manager import WSManager
# from src.utils.enums import WSRedisPubSubMessageType

# set user_verification_tries_ttl as 5 seconds
config.settings.auth.user_verification_tries_ttl = timedelta(seconds=3)

USER_VALIDATION_CODE1 = "123CODE456"
USER_VALIDATION_CODE2 = "123CODE457"

# sessions
@dataclass
class UserSession:
    websocket: AsyncMock
    id: int | None = None
    public_key: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None

# user1
USER1_ID = None
USER1_USERNAME = "username1"
USER1_EMAIL = "email1@test.com"

user1_reg_sess = UserSession(
    websocket=AsyncMock(),
    public_key="user1-reg-session-public-key"
)
user1_sess1 = UserSession(
    websocket=AsyncMock(),
    public_key="user1-session1-public-key"
)
user1_sess2 = UserSession(
    websocket=AsyncMock(),
    public_key="user1-session2-public-key"
)

# USER1_SESSION_PUBLIC_KEY = 

# USER1_SESSION_ID = None
# USER1_REGISTER_SESSION_ID = None

# USER1_SESSION2_ID = None
# USER1_REFRESH_TOKEN = None
# USER1_ACCESS_TOKEN = None
# USER1_REGISTER_ACCESS_TOKEN = None
# USER1_SESSION2_ACCESS_TOKEN = None

# user 2
USER2_ID = None
USER2_USERNAME = "username2"
USER2_EMAIL = "email2@test.com"
# USER2_SESSION_PUBLIC_KEY = "user2-session-public-key"

user2_reg_sess = UserSession(
    websocket=AsyncMock(),
    public_key="user2-reg-session-public-key"
)
user2_sess1 = UserSession(
    websocket=AsyncMock(),
    public_key="user2-session1-public-key"
)
user2_sess2 = UserSession(
    websocket=AsyncMock(),
    public_key="user2-session2-public-key"
)


# USER2_ACCESS_TOKEN = None
# USER2_SESSION2_ACCESS_TOKEN = None

# USER2_SESSION_ID = None
# USER2_SESSION2_ID = None




# class MockedRedisPubSubManager(RedisPubSubManager):
#     def __init__(self, on_channel_message):
#         super().__init__(on_channel_message)

#     def start_listen_channels(self):
#         return None

#     async def _listen_channels(self, max_messages_count: int):
#         print("_listen_channels run")
#         messages_count = 0
#         # loop messages in pubsub
#         async for message in self.pubsub.listen():
#         # while True:
#             # get message in pubsub
#             # message = await self.pubsub.get_message(True, 0.2)
#             print(f"pubsub message: {message}")

#             # message = await self.pubsub.handle_message(await self.pubsub.parse_response(block=True))
#             if message is None:
#                 break
#             message_type = message.get("type")

#             # skip subscribe and unsubscribe message
#             if message_type in (WSRedisPubSubMessageType.SUBSCRIBE, WSRedisPubSubMessageType.UNSUBSCRIBE):
#                 # increase messages count and break listen loop
#                 messages_count += 1
#                 if messages_count >= max_messages_count:
#                     break
#                 continue

#             message_data: dict = json.loads(message.get("data", "{}"))
#             # get message channel
#             channel: str = message.get("channel")
#             channel_id = channel.removeprefix(self.CHANNELS_PREFIX)
#             # handle message for channel
#             await self.on_channel_message(int(channel_id), message_data)

#             # increase messages count and break listen loop
#             messages_count += 1
#             if messages_count >= max_messages_count:
#                 break

# class MockedWSManager(WSManager):
#     def __init__(self):
#         super().__init__()
#         self.pubsub_manager = MockedRedisPubSubManager(self.on_channel_message)

#     async def listen_channels(self, max_messages_count: int):
#         return await self.pubsub_manager._listen_channels(max_messages_count)

# ws_manager_users_connections: dict = None



# @pytest_asyncio.fixture(scope="session")
# async def ws_manager():
#     # global ws_manager_users_connections
#     ws_manager: chats_conftest.MockedWSManager = chats_conftest.MockedWSManager()
#     # # set ws connections
#     # if ws_manager_users_connections:
#     #     ws_manager.users_connections = ws_manager_users_connections

#     #     # subscribe channels in pubsub
#     #     channels = [
#     #         f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{user_id}"
#     #         for user_id in ws_manager.users_connections.keys()
#     #     ]
#     #     await ws_manager.pubsub_manager.pubsub.subscribe(*channels)

#     # print(f"redis get1: {await ws_manager.pubsub_manager.redis.get("key")}")
#     print("getting ws_manager")
#     yield ws_manager

