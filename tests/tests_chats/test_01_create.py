import asyncio
import uuid
from datetime import datetime, timedelta, UTC
import pytest
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from src.main import app
from src.database.models.user import User
from src import database as db
from src.config import settings
from src.celery_tasks import broker as tasks_broker
from src.auth import utils as auth_utils
# from src.chats.ws_manager import WSManager
from src.utils.enums import ChatType
from tests.conftest import (
    auth_api_url, chats_api_url, 
    MockedWSManager,
)
from tests.tests_auth.conftest import (
    USER1_USERNAME, USER1_EMAIL,
    # USER1_SESSION_PUBLIC_KEY,
    USER2_USERNAME, USER2_EMAIL,
    USER_VALIDATION_CODE2,
    # USER2_SESSION_PUBLIC_KEY,
)
from tests.tests_auth import conftest
# from tests.tests_chats.conftest import (
    # USER1_MAIN_SESSION_MOCKED_WEBSOCKET, 
    # USER1_SESSION2_MOCKED_WEBSOCKET,

    # USER2_MAIN_SESSION_MOCKED_WEBSOCKET, 
    # USER2_SESSION2_MOCKED_WEBSOCKET,
# )

@pytest.mark.asyncio
async def test_activate_user2(
    asgi_client: AsyncClient, db_session: AsyncSession,
    ws_manager: MockedWSManager
):

    print(f"connections: {ws_manager.users_connections[conftest.USER1_ID]}")
    
    # wait until user2 verification tries expire
    await asyncio.sleep(3.1)

    # activate second user
    post_data = {
        "username": USER2_USERNAME,
        "email": USER2_EMAIL,
        "session_public_key": conftest.user2_sess1.public_key,
        "code": USER_VALIDATION_CODE2,
    }
    res = await asgi_client.post(
        auth_api_url + "register_verification",
        json=post_data
    )
    res_data = res.json()

    # get and set user2 data
    conftest.user2_sess1.id = res_data["session_id"]
    conftest.user2_sess1.access_token = res_data["access_token"]


    # assert user verified 
    assert res.status_code == 200

    # get and assert user2
    user2 = await db.get_user_by_username(
        db_session, USER2_USERNAME
    )

    assert user2.is_active == True
    assert user2.sessions_count == 1

    conftest.USER2_ID = user2.id

@pytest.mark.asyncio
async def test_login_additional_sessions(asgi_client: AsyncClient, db_session: AsyncSession, ws_manager: MockedWSManager):
    print(f"connections: {ws_manager.users_connections[conftest.USER1_ID]}")
    
    # # set user1 session id and access token as from register session
    # conftest.USER1_ACCESS_TOKEN = conftest.USER1_REGISTER_ACCESS_TOKEN 
    # conftest.USER1_SESSION_ID = conftest.USER1_REGISTER_SESSION_ID

    # create additional session for user1
    post_data = {
        "username": USER1_USERNAME,
        "session_public_key": conftest.user1_sess2.public_key,
        "password": "Strong_Password$123"
    }
    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            auth_api_url + "login",
            json=post_data,
        )

    res_data = res.json()

    conftest.user1_sess2.id = res_data["session_id"]
    conftest.user1_sess2.access_token = res_data["access_token"]

    assert res.status_code == 200
    # get and assert user1
    user1 = await db.get_user(db_session, conftest.USER1_ID)
    assert user1.sessions_count == 2

    # create additional session for user2
    post_data = {
        "username": USER2_USERNAME,
        "session_public_key": conftest.user2_sess2.public_key,
        "password": "Strong_Password$123"
    }
    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            auth_api_url + "login",
            json=post_data,
        )

    res_data = res.json()

    conftest.user2_sess2.id = res_data["session_id"]
    conftest.user2_sess2.access_token = res_data["access_token"]
    
    assert res.status_code == 200
    # get and assert user2
    user2 = await db.get_user(db_session, conftest.USER1_ID)
    assert user2.sessions_count == 2

    # connect webosckets for user1 session
    await ws_manager.add_connection(
        conftest.USER1_ID, conftest.user1_sess2.id, conftest.user1_sess2.websocket
    )

    # get and assert user1 connections
    user1_connections = ws_manager.users_connections[conftest.USER1_ID]

    assert len(user1_connections.connections) == 3 == user1_connections.connections_count
    assert user1_connections.connections[conftest.user1_reg_sess.id][1] is conftest.user1_reg_sess.websocket
    assert user1_connections.connections[conftest.user1_sess1.id][1] is conftest.user1_sess1.websocket
    assert user1_connections.connections[conftest.user1_sess2.id][1] is conftest.user1_sess2.websocket

    # for session_id, ws in user1_connections.itter_connections():
    #     # assert specific session with ws object
    #     if session_id == conftest.USER1_SESSION_ID:
    #         assert ws is USER1_MAIN_SESSION_MOCKED_WEBSOCKET
    #     else:
    #         assert session_id == conftest.USER1_SESSION2_ID
    #         assert ws is USER1_SESSION2_MOCKED_WEBSOCKET

    # connect webosckets for user2 sessions
    # await ws_manager.add_connection(
    #     conftest.USER2_ID, conftest.USER2_SESSION_ID, USER2_MAIN_SESSION_MOCKED_WEBSOCKET
    # )
    await ws_manager.add_connection(
        conftest.USER2_ID, conftest.user2_sess2.id, conftest.user2_sess2.websocket
    )

    # get and assert user2 connections
    user2_connections = ws_manager.users_connections[conftest.USER2_ID]

    assert len(user2_connections.connections) == 1 == user2_connections.connections_count
    # assert user2_connections.connections[conftest.USER2_SESSION_ID][1] is USER2_MAIN_SESSION_MOCKED_WEBSOCKET
    # assert user2_connections.connections[conftest.USER2_SESSION2_ID][1] is USER2_SESSION2_MOCKED_WEBSOCKET

    # for session_id, ws in user2_connections.itter_connections():
    #     # assert specific session with ws object
    #     if session_id == conftest.USER2_SESSION_ID:
    #         assert ws is USER2_MAIN_SESSION_MOCKED_WEBSOCKET
    #     else:
    #         assert session_id == conftest.USER2_SESSION2_ID
    #         assert ws is USER2_SESSION2_MOCKED_WEBSOCKET
    
    # assert user1 and user2 subscribed in pubsub
    channels = await ws_manager.pubsub_manager.redis.pubsub_channels()
    print(f"channels: {channels}")
    assert f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{conftest.USER1_ID}" in channels
    assert f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{conftest.USER2_ID}" in channels

    # listen messages in pubsub
    await ws_manager.listen_channels(1)

@pytest.mark.asyncio
async def test_post_new_chat_created(
    asgi_client: AsyncClient, db_session: AsyncSession, redis: Redis, ws_manager: MockedWSManager
):

    conftest.user1_reg_sess.websocket.reset_mock()
    conftest.user1_sess2.websocket.reset_mock()

    headers = {
        "Authorization": f"Bearer {conftest.user1_reg_sess.access_token}"
    }

    # print(f"sessionid1: {conftest.USER1_SESSION_ID}")

    post_data_message = {
        "receiver_text": {
            conftest.user2_reg_sess.id: [
                "nonce21", "ciphertext21", 10, 15
            ],
            conftest.user2_sess2.id: [
                "nonce22", "ciphertext22", 10, 15
            ],
        },
        "sender_text": {
            conftest.user1_sess1.id: [
                "nonce11", "ciphertext11", 10, 15
            ],
            conftest.user1_sess2.id: [
                "nonce12", "ciphertext12", 10, 15
            ],
        }
    }

    # # listen messages in pubsub
    # await ws_manager.listen_channels()
    
    # assert created with user2
    post_data = {
        "user_id": conftest.USER2_ID,
        "message": post_data_message
    }
    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            chats_api_url + "private",
            json=post_data,
            headers=headers
        )

    res_data = res.json()
    print(res_data)
    assert res.status_code == 201

    assert res_data["id"] == 1
    assert res_data["type"] == ChatType.PRIVATE
    assert res_data["members"] == []
    assert res_data["messages"] == []
    assert res_data["unread_message_count"] == 0

    # get and assert created chat in db for both users
    user1_chat = await db.get_private_chat(
        db_session, 1, conftest.USER1_ID
    )
    assert user1_chat.last_message_id == 1
    assert user1_chat.unread_messages_count == 1
    assert user1_chat is not None
    assert (
        (user1_chat.user1_id == conftest.USER1_ID or user1_chat.user2_id == conftest.USER1_ID) and
        (user1_chat.user1_id == conftest.USER2_ID or user1_chat.user2_id == conftest.USER2_ID) and
        user1_chat.user1_id != user1_chat.user2_id 
    )


    user2_chat = await db.get_private_chat(
        db_session, 1, conftest.USER2_ID
    )
    assert user2_chat is not None
    assert (
        (user2_chat.user1_id == conftest.USER1_ID or user2_chat.user2_id == conftest.USER1_ID) and
        (user2_chat.user1_id == conftest.USER2_ID or user2_chat.user2_id == conftest.USER2_ID) and
        user2_chat.user1_id != user2_chat.user2_id 
    )


    # get cached user2 in redis by user1 key
    key = f"private_chats_user2:{conftest.USER1_ID}"
    private_chats_user2 = await redis.smembers(key)

    # assert only user2 cached    
    private_chats_user2 = set(map(int, private_chats_user2)) 
    assert private_chats_user2 == {conftest.USER2_ID}

    channels = await ws_manager.pubsub_manager.redis.pubsub_channels()
    print(f"channels: {channels}")

    # listen messages in pubsub
    await ws_manager.listen_channels(2)

    # print(USER2_MAIN_SESSION_MOCKED_WEBSOCKET.mock_calls)
    # print(USER2_SESSION2_MOCKED_WEBSOCKET.mock_calls)
    
    # print(USER1_MAIN_SESSION_MOCKED_WEBSOCKET.mock_calls)
    # print(USER1_SESSION2_MOCKED_WEBSOCKET.mock_calls)

    sent_message = {
        'type': 'send', 
        'from_user': {
            'id': conftest.USER1_ID, 'username': 'username1', 
            'first_name': 'first_name', 'last_name': None, 
            'session_id': conftest.user1_reg_sess.id, 
            'sessions_public_keys': {
                conftest.user1_reg_sess.id: conftest.user1_reg_sess.public_key, conftest.user1_sess1.id: conftest.user1_sess1.public_key
            }, 'sessions_updated_at_seconds': None
        }, 
        'chat_id': 1, 'chat_type': 'private', 
        'message': {
            'text': ['nonce11', 'ciphertext11', 10, 15]
        }, 
        'user_sessions_action': None, 'chat_action': None
    }    
    # # assert sent message via websocket to all user1 connections (sender)
    # USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
    # sent_message["message"]["text"] = ['nonce12', 'ciphertext12', 10, 15]
    # USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

    # # assert sent message via websocket to all user2 connections (receiver)
    # sent_message["message"]["text"] = ['nonce21', 'ciphertext21', 10, 15]
    # USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
    # sent_message["message"]["text"] = ['nonce22', 'ciphertext22', 10, 15]
    # USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

    # get and assert message added in db
    messages = await db.get_private_chat_limited_messages(db_session, 1, 0, 10)
    assert len(messages) == 1
    message = messages[0]
    assert message.sender_id == conftest.USER1_ID
    assert message.sender_session_id == uuid.UUID(conftest.user1_reg_sess.id)
    assert message.is_read == False

    # assert message text
    assert message.receiver_text == post_data_message["receiver_text"]
    assert message.sender_text == post_data_message["sender_text"]

    # get and assert user1 opened chats in redis hash table
    key = f"user_opened_{ChatType.PRIVATE}_chats:{conftest.USER1_ID}"
    res = await redis.hgetall(key)
    user1_opened_chats = set(map(int, res.values()))
    assert len(user1_opened_chats) == 1
    assert list(user1_opened_chats)[0] == 1

    # get and assert user1 opened chats in redis hash table
    key = f"user_opened_{ChatType.PRIVATE}_chats:{conftest.USER2_ID}"
    res = await redis.hgetall(key)
    user1_opened_chats = set(map(int, res.values()))
    assert len(user1_opened_chats) == 0

@pytest.mark.asyncio
async def test_post_new_chat_failed(
    asgi_client: AsyncClient, db_session: AsyncSession
):
    return
    headers = {
        "Authorization": f"Bearer {conftest.USER1_ACCESS_TOKEN}"
    }

    post_data_message = {
        "receiver_text": {
            conftest.USER2_SESSION_ID: (
                "nonce", "ciphertext", 10, 15
            ),
            conftest.USER2_SESSION2_ID: (
                "nonce", "ciphertext", 10, 15
            ),
        },
        "sender_text": {
            conftest.USER1_SESSION_ID: (
                "nonce", "ciphertext", 10, 15
            ),
            conftest.USER1_SESSION2_ID: (
                "nonce", "ciphertext", 10, 15
            ),
        }
    }
    
    # assert cant create with myself
    post_data = {
        "user_id": conftest.USER1_ID,
        "message": post_data_message
    }
    res = await asgi_client.post(
        chats_api_url + "private",
        json=post_data,
        headers=headers
    )

    res_data = res.json()
    print(res_data)
    assert res.status_code == 403
    assert res_data["detail"] == "Cant create chat with yourself"


    # assert cant create with unexisting user
    post_data = {
        "user_id": 123,
        "message": post_data_message
    }
    res = await asgi_client.post(
        chats_api_url + "private",
        json=post_data,
        headers=headers
    )

    res_data = res.json()
    print(res_data)
    assert res.status_code == 403
    assert res_data["detail"] == f"Cant create chat with {123}"

    # assert cant create already existing chat with user2
    post_data = {
        "user_id": conftest.USER2_ID,
        "message": post_data_message
    }
    res = await asgi_client.post(
        chats_api_url + "private",
        json=post_data,
        headers=headers
    )

    res_data = res.json()
    print(res_data)
    assert res.status_code == 403
    assert res_data["detail"] == f"Cant create chat with {conftest.USER2_ID}"
    await db_session.rollback()


    # assert cant create with invalid message data
    inv_post_data_message = {
        "receiver_text": "str text",
        "sender_text": {
            "id123": (
                "nonce", "ciphertext", 10, 15
            ),
            conftest.USER1_SESSION2_ID: "message"
        }
    }

    post_data = {
        "user_id": conftest.USER2_ID,
        "message": inv_post_data_message
    }
    res = await asgi_client.post(
        chats_api_url + "private",
        json=post_data,
        headers=headers
    )

    assert res.status_code == 422