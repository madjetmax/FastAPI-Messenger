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
from tests.conftest import (
    auth_api_url, MockedWSManager
)
from tests.tests_auth.conftest import (
    USER1_USERNAME, USER1_EMAIL, #USER1_SESSION_PUBLIC_KEY,
    USER2_USERNAME, USER2_EMAIL, #USER2_SESSION_PUBLIC_KEY,
)
from tests.tests_auth import conftest
from tests.tests_chats import conftest as chats_conftest

@pytest.mark.asyncio
async def test_post_login_failed(
    asgi_client: AsyncClient, db_session: AsyncSession
):
    # cant login with auth headers
    post_data = {
        "username": "username",
        "session_public_key": conftest.user1_sess1.public_key,
        "password": "password",
    }

    headers = {
        "Authorization": "Bearer eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0eXBlIjoiYWNjZXNzIiwic3ViIjoiMTIiLCJqdGkiOiIwMTlmMTczMi1mNzc4LTc5YzItOTIyMi00OWQyMTFhYjZmZWIiLCJzZXNzaW9uX2lkIjoiMDE5ZjE3MzItZjc3OC03OWMyLTkyMjItNDljZTA3ZGNkNGIwIiwidXNlcl9pZCI6MTIsImlhdCI6MTc4MjgwMDY0MywiZXhwIjoxNzgyODAwNzAzfQ.PMmGn8NUGzQI-_JUu7smyKhbLVhYzZ_ULMU1ZdhGqqE1VOEbs9k7GxflbG6GMpH3bGBRVw-zNVzX8r6UgQsMuQYC8nDrLUog-A54GYBUpOURnVXozZGz951gv8DCdsbMBy3Lqi_e0Xcs9s69LEAeEpLUSgJ8f1fK06hJvPXpflWkrwz-HKbqIXDPzjYAaCDHv5Hv7gqGjl42kDHv9qyHYU1uyKp_LXPS2zWxCoqBdT0Qzk7YvbExHHsKUet8-slBi98uzpFF5DI5Ox232coGcWcVW7qjxkb2QwtyK-Afn2MXvLlNn6hAuF1Tcbyv33Az4bfw4d9kD0WmetC__6ESsg"
    }

    res = await asgi_client.post(
        auth_api_url + "login",
        json=post_data,
        headers=headers
    )

    assert res.status_code == 403

    # cant login with invalid post data
    post_data = {
        "username": "username",
        "session_public_key": conftest.user1_sess1.public_key,
        "password1": "password"
    }

    res = await asgi_client.post(
        auth_api_url + "login",
        json=post_data,
    )

    assert res.status_code == 422

    # cant login to unexisting user
    post_data = {
        "username": "username",
        "session_public_key": conftest.user1_sess1.public_key,
        "password": "password"
    }

    res = await asgi_client.post(
        auth_api_url + "login",
        json=post_data,
    )
    print(res.json())
    assert res.status_code == 401
    # get and assert res detail
    detail = res.json()["detail"]
    assert detail == "invalid username or password"

    # cant login with uncorrect password
    post_data = {
        "username": USER1_USERNAME,
        "session_public_key": conftest.user1_sess1.public_key,
        "password": "password"
    }

    res = await asgi_client.post(
        auth_api_url + "login",
        json=post_data,
    )

    assert res.status_code == 401
    # get and assert res detail
    detail = res.json()["detail"]
    assert detail == "invalid username or password"

    # cant login with to innactive user
    post_data = {
        "username": USER2_USERNAME,
        "session_public_key": conftest.user1_sess1.public_key,
        "password": "Strong_Password$123"
    }

    res = await asgi_client.post(
        auth_api_url + "login",
        json=post_data,
    )

    assert res.status_code == 403
    # get and assert res detail
    detail = res.json()["detail"]
    assert detail == "user is inactive"


# REGISTER_USER_SESSION_PUBLIC_KEY = None

@pytest.mark.asyncio
async def test_post_login_logged_in(
    asgi_client: AsyncClient, db_session: AsyncSession, ws_manager: MockedWSManager
):
    # global REGISTER_USER_SESSION_PUBLIC_KEY

    post_data = {
        "username": USER1_USERNAME,
        "session_public_key": conftest.user1_sess1.public_key,
        "password": "Strong_Password$123"
    }

    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            auth_api_url + "login",
            json=post_data,
        )

    assert res.status_code == 200

    # get and assert user session data in response
    res_data = res.json()
    conftest.user1_sess1.id = res_data["session_id"]
    conftest.user1_sess1.access_token = res_data["access_token"]
    conftest.user1_sess1.refresh_token = res_data["refresh_token"]

    assert conftest.user1_sess1.id
    assert conftest.user1_sess1.access_token
    assert conftest.user1_sess1.refresh_token
    assert res_data["token_type"] == "Bearer"

    # assert tokens expire
    now = datetime.now(UTC)
    assert (
        res_data["access_token_expires_at_seconds"] - (now+settings.auth.access_token_expire).timestamp()
        < 2
    )
    assert (
        res_data["refresh_token_expires_at_seconds"] - (now+settings.auth.refresh_token_expire).timestamp()
        < 2
    )

    # listen ws messages 
    await ws_manager.listen_channels(1)

    # assert new session request sent to main user connection
    sent_message = {
        'type': 'user_sessions', 
        'from_user': {
            'id': conftest.USER1_ID, 
            'username': 'username1', 
            'first_name': 'first_name', 'last_name': None, 
            'session_id': conftest.user1_sess1.id, 
            'sessions_public_keys': {
                conftest.user1_sess1.id: conftest.user1_sess1.public_key
            }, 
            'sessions_updated_at_seconds': None
        }, 'chat_id': None, 'chat_type': None, 
        'chat_caption': None, 'message': None, 
        'user_sessions_action': 'session_activation_request', 
        'chat_action': None, 'group_members_sessions_keys': None, 
        'group_members': [], 'data': None
    }

    conftest.user1_reg_sess.websocket.send_json.assert_awaited_once_with(
        sent_message
    )
    # reset calls
    conftest.user1_reg_sess.websocket.reset_mock()


    now = datetime.now(UTC)

    # get logged in user in db
    user = await db.get_user_by_username(
        db_session, USER1_USERNAME
    )
    # check user is updated
    assert user.sessions_count == 2
    assert user.sessions_updated_at.timestamp() - now.timestamp() < 2

    # get and assert user session added in db
    user_session = await db.get_user_session(
        db_session, conftest.user1_sess1.id, conftest.USER1_ID
    )

    assert user_session.is_main == False
    assert user_session.is_requested == True
    assert user_session.user_id == conftest.USER1_ID
    assert user_session.expires_at.timestamp() - (now+settings.auth.refresh_token_expire).timestamp() < 2
    
    conftest.USER1_ID = user.id

    # get and assert access token data
    access_payload = auth_utils.decode_jwt(
        conftest.user1_sess1.access_token
    )

    print(f"access_payload: {access_payload}")

    assert access_payload["iat"] - now.timestamp() < 2
    assert access_payload["exp"] - (now+settings.auth.access_token_expire).timestamp() < 2
    assert uuid.UUID(access_payload["jti"]) != user_session.refresh_id
    assert access_payload["sub"] == str(user.id)
    assert access_payload["user_id"] == user.id
    assert uuid.UUID(access_payload["session_id"]) == user_session.id
    assert access_payload["is_session_main"] == False
    assert access_payload["is_session_requested"] == True
    
    

    # get and assert refresh token data
    refresh_payload = auth_utils.decode_jwt(
        conftest.user1_sess1.refresh_token
    )

    assert refresh_payload["iat"] - now.timestamp() < 2
    assert refresh_payload["exp"] - (now+settings.auth.refresh_token_expire).timestamp() < 2
    assert uuid.UUID(refresh_payload["jti"]) == user_session.refresh_id
    assert refresh_payload["sub"] == str(user.id)
    assert refresh_payload["user_id"] == user.id
    assert uuid.UUID(refresh_payload["session_id"]) == user_session.id
    assert refresh_payload["is_session_main"] == False
    assert refresh_payload["is_session_requested"] == True

    # connect user1 session
    await ws_manager.add_connection(
        conftest.USER1_ID, conftest.user1_sess1.id, 
        conftest.user1_sess1.websocket,
        False, True
    )

    # get and assert user1 connections
    connections = ws_manager.users_connections[conftest.USER1_ID]
    assert connections.connections_count == 2 == len(connections.connections)
    sess1_connection = connections.connections[conftest.user1_sess1.id]
    assert sess1_connection[0] == True
    assert sess1_connection[1] is conftest.user1_sess1.websocket


@pytest.mark.asyncio
async def test_accept_new_requested_session_cant_accept(
    asgi_client: AsyncClient, db_session: AsyncSession, ws_manager: MockedWSManager
):    
    post_data = {
        "groups_keys": {
            1: (1, "sessid", "nonce", "ciphertext", 52),
            2: (3, "sessid", "nonce", "ciphertext", 52),
            3: (5, "sessid", "nonce", "ciphertext", 52),
        },
    }

    # cant accept unexisting session
    headers = {
        "Authorization": f"Bearer {conftest.user1_reg_sess.access_token}"
    }
    sess_id = "01a24725-46bd-7900-a05e-cc37242fe171"
    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            auth_api_url + f"sessoins/accept/{sess_id}",
            json=post_data, headers=headers
        )

    assert res.status_code == 404

    # cant accept with requested session (sess1)
    headers = {
        "Authorization": f"Bearer {conftest.user1_sess1.access_token}"
    }
    sess_id = conftest.user1_sess1.access_token
    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            auth_api_url + f"sessoins/accept/{sess_id}",
            json=post_data, headers=headers
        )

    assert res.status_code == 401



@pytest.mark.asyncio
async def test_accept_new_requested_session_accepted(
    asgi_client: AsyncClient, db_session: AsyncSession, ws_manager: MockedWSManager
):    
    post_data = {
        "groups_keys": {
            1: (1, "sessid", "nonce", "ciphertext", 52),
            2: (3, "sessid", "nonce", "ciphertext", 52),
            3: (5, "sessid", "nonce", "ciphertext", 52),
        },
    }

    headers = {
        "Authorization": f"Bearer {conftest.user1_reg_sess.access_token }"
    }

    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            auth_api_url + f"sessoins/accept/{conftest.user1_sess1.id}",
            json=post_data, headers=headers
        )

    print(res, res.json())
    now = datetime.now(UTC)
    assert res.status_code == 200
    # get logged in user in db
    user = await db.get_user_by_username(
        db_session, USER1_USERNAME
    )
    # check user is updated
    assert user.sessions_count == 2
    assert user.sessions_updated_at.timestamp() - now.timestamp() < 2

    # get and assert user session updated in db
    user_session = await db.get_user_session(
        db_session, conftest.user1_sess1.id, conftest.USER1_ID
    )
    print(f"not requested: {user_session}")
    assert user_session.is_requested == False
    assert user_session.is_main == False

    # listen ws messages 
    await ws_manager.listen_channels(1)

    # assert new session request sent to main user connection
    sent_message = {
        'type': 'user_sessions', 
        'from_user': {
            'id': 1, 'username': 'username1', 
            'first_name': 'first_name', 
            'last_name': None, 
            'session_id': conftest.user1_sess1.id, 
            'sessions_public_keys': {
                conftest.user1_sess1.id: conftest.user1_sess1.public_key
            }, 
            'sessions_updated_at_seconds': None
        }, 
        'chat_id': None, 'chat_type': None, 
        'chat_caption': None, 'message': None, 
        'user_sessions_action': 'new_session', 
        'chat_action': None, 'group_members': [], 
        'data': {
            'groups_keys': {
                '1': [1, 'sessid', 'nonce', 'ciphertext', 52], 
                '2': [3, 'sessid', 'nonce', 'ciphertext', 52], 
                '3': [5, 'sessid', 'nonce', 'ciphertext', 52]
            }, 
            'user_session': {
                'session_id': conftest.user1_sess1.id, 
                'user_id': 1, 
                'access_token': 'eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0eXBlIjoiYWNjZXNzIiwic3ViIjoiMSIsImp0aSI6IjAxYTIyNzU5LWI0NzctNzc2MC04YjI4LTM0NzNlNDAwZmFjMCIsInNlc3Npb25faWQiOiIwMWEyMjc1OS1iMmNjLTcxMDEtOWFkMi04MTAzZjA4MjA3MmQiLCJ1c2VyX2lkIjoxLCJpc19zZXNzaW9uX21haW4iOmZhbHNlLCJpYXQiOjE3OTU5NTY1MjAsImV4cCI6MTc5NTk1NzEyMH0.Xn9hUiUJVliw6Ubxox3Xdw5vTUi-5S4FXtrPcV-KbctrKsuZU2pfRzLsbbxMyDPzWEs6Ll50jMM2yNvzK5LyfGGAC3hgiGvTp5vKvv8c1Y_hyqS3dcr4SgTRZD7H5IHWXv1YOGZfXsdzHem94VrnMl82FF3Nesc0OKEg0r9iL-QDGfem1q0hGWZLAWlnSy3OjFMEPFYmD2KgtUitB8HLJgNvZYTdbAlxsiW5r2i-HEWubPN_rzzdqfzELdvOmhYk2OZ_wjXqI_ucmIH8MAqH7ABPJQPFsZq2Wz4ZMeNrGAv0_iJTidFhyXvnGAi5QS1CeCUEmI8zcd_CoIZ5Dkgt2w', 
                'access_token_expires_at_seconds': 1795957120, 
                'refresh_token': 'eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0eXBlIjoicmVmcmVzaCIsInN1YiI6IjEiLCJqdGkiOiIwMWEyMjc1OS1iMmNjLTcxMDEtOWFkMi04MTEzMWEwYmU2ODYiLCJzZXNzaW9uX2lkIjoiMDFhMjI3NTktYjJjYy03MTAxLTlhZDItODEwM2YwODIwNzJkIiwidXNlcl9pZCI6MSwiaXNfc2Vzc2lvbl9tYWluIjpmYWxzZSwiaWF0IjoxNzk1OTU2NTIwLCJleHAiOjE3OTY1NjEzMjB9.Dm2CcJUcegDp5cFqGC4t4tX4kut9w_uvr_g4KiQcINh7e6s_lGBlASktSMUGPUGdzuVgtgz-Gi9chCC3gdIGCtL4bC1pG-d5Z01AEu3U5scRX6lCpSHZWlfLrTyIg1yNZU5WaMV0wZ1W7gRKM--pBStGu9pSmXiLzRk_4bpzz4YfExMikVT2gssYcrOjvbY_yQXgkS2Sm7LC5f_lVy9wp5KcAXkI2n9C0wiE6qKNswXYyaZaR4zCxB6ahxOt2tJ4pWqV76IKHOtUjo-B-aKH-7DCauqEKeIYClKVyxKdn6LfoBL_YLOjUQP76IbtU_JdJI6Bsw9_6xgDUPohYLfXfg', 
                'refresh_token_expires_at_seconds': 1796561320, 
                'is_requested': False, 
                'token_type': 'Bearer'
            }, 
            'main_session_public_key': conftest.user1_sess1.public_key
        }
    }
    # print(chats_conftest.USER1_SESSION2_MOCKED_WEBSOCKET.send_json.mock_calls)
    # print(chats_conftest.USER1_SESSION2_MOCKED_WEBSOCKET.mock_calls[-1].)
    # get and check sent transfer data to user session 2
    sent_trans_data = conftest.user1_sess1.websocket.send_json.mock_calls[0].args[0]
    assert sent_message["type"] == sent_trans_data["type"]
    assert sent_message["user_sessions_action"] == sent_trans_data["user_sessions_action"]
    assert sent_message["from_user"] == sent_trans_data["from_user"]
    assert sent_message["from_user"] == sent_trans_data["from_user"]

    # get and assert trans user session
    trans_user_session = sent_trans_data["data"]["user_session"]

    conftest.user1_sess1.access_token = trans_user_session["access_token"]
    conftest.user1_sess1.refresh_token = trans_user_session["refresh_token"]

    assert conftest.user1_sess1.id
    assert conftest.user1_sess1.refresh_token
    assert conftest.user1_sess1.access_token 
    assert trans_user_session["is_requested"] == False
    assert trans_user_session["token_type"] == "Bearer"

    # reset calls
    conftest.user1_sess1.websocket.reset_mock()


    # get and assert access token data
    access_payload = auth_utils.decode_jwt(
        conftest.user1_sess1.access_token
    )

    print(f"access_payload: {access_payload}")

    assert access_payload["iat"] - now.timestamp() < 2
    assert access_payload["exp"] - (now+settings.auth.access_token_expire).timestamp() < 2
    assert uuid.UUID(access_payload["jti"]) != user_session.refresh_id
    assert access_payload["sub"] == str(user.id)
    assert access_payload["user_id"] == user.id
    assert uuid.UUID(access_payload["session_id"]) == user_session.id
    assert access_payload["is_session_main"] == False
    assert access_payload["is_session_requested"] == False


    # get and assert refresh token data
    refresh_payload = auth_utils.decode_jwt(
        conftest.user1_sess1.refresh_token
    )

    assert refresh_payload["iat"] - now.timestamp() < 2
    assert refresh_payload["exp"] - (now+settings.auth.refresh_token_expire).timestamp() < 2
    assert uuid.UUID(refresh_payload["jti"]) == user_session.refresh_id
    assert refresh_payload["sub"] == str(user.id)
    assert refresh_payload["user_id"] == user.id
    assert uuid.UUID(refresh_payload["session_id"]) == user_session.id
    assert refresh_payload["is_session_main"] == False
    assert refresh_payload["is_session_requested"] == False

    print(f"connections: {ws_manager.users_connections[conftest.USER1_ID]}")

    # get and assert user1 connections
    connections = ws_manager.users_connections[conftest.USER1_ID]
    assert connections.connections_count == 2 == len(connections.connections)
    sess1_connection = connections.connections[conftest.user1_sess1.id]
    assert sess1_connection[0] == False
    assert sess1_connection[1] is conftest.user1_sess1.websocket



@pytest.mark.asyncio
async def test_accept_new_requested_session_cant_accept_not_requested(
    asgi_client: AsyncClient, db_session: AsyncSession, ws_manager: MockedWSManager
):    
    post_data = {
        "groups_keys": {
            1: (1, "sessid", "nonce", "ciphertext", 52),
            2: (3, "sessid", "nonce", "ciphertext", 52),
            3: (5, "sessid", "nonce", "ciphertext", 52),
        },
    }
    headers = {
        "Authorization": f"Bearer {conftest.user1_reg_sess.access_token}"
    }

    # cant accept not requested session
    with patch("src.auth.views.chats_views.ws_manager", new=ws_manager):
        res = await asgi_client.post(
            auth_api_url + f"sessoins/accept/{conftest.user1_sess1.id}",
            json=post_data, headers=headers
        )

    assert res.status_code == 404