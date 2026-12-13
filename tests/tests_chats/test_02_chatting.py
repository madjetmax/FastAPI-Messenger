# import asyncio
# import uuid
# from datetime import datetime, timedelta, UTC
# import pytest
# from unittest.mock import AsyncMock, patch

# from httpx import AsyncClient
# from redis.asyncio import Redis
# from sqlalchemy.ext.asyncio import AsyncSession

# from src.main import app
# from src.database.models.user import User
# from src import database as db
# from src.config import settings
# from src.celery_tasks import broker as tasks_broker
# from src.auth import utils as auth_utils
# from src.chats import schemas
# # from src.chats.ws_manager import WSManager
# from src.utils.enums import ChatType
# from src.chats.services import remove_user_session_opened_chat
# from tests.conftest import (
#     auth_api_url, chats_api_url, 
#     MockedWSManager,
# )
# from tests.tests_auth.conftest import (
#     USER1_USERNAME, USER1_EMAIL,
#     USER1_SESSION_PUBLIC_KEY,
#     USER2_USERNAME, USER2_EMAIL,
#     USER_VALIDATION_CODE2,
#     USER2_SESSION_PUBLIC_KEY,
# )
# from tests.tests_auth import conftest
# from tests.tests_chats.conftest import (
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET, 
#     USER1_SESSION2_MOCKED_WEBSOCKET,

#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET, 
#     USER2_SESSION2_MOCKED_WEBSOCKET,
# )

# @pytest.mark.asyncio
# async def test_sending_messages_user1(
#     asgi_client: AsyncClient, db_session: AsyncSession,
#     redis: Redis,
#     ws_manager: MockedWSManager
# ):
#     # set message model
#     message_model = schemas.ReceivedChatMessage(
#         receiver_text={
#             conftest.USER2_SESSION_ID: [
#                 "nonce21", "ciphertext21", 10, 15
#             ],
#             conftest.USER2_SESSION2_ID: [
#                 "nonce22", "ciphertext22", 10, 15
#             ],
#         },
#         sender_text={
#             conftest.USER1_SESSION_ID: [
#                 "nonce11", "ciphertext11", 10, 15
#             ],
#             conftest.USER1_SESSION2_ID: [
#                 "nonce12", "ciphertext12", 10, 15
#             ],
#         }
#     )

#     # set ws message model
#     ws_message = schemas.WSMessage(
#         type='send',
#         from_user=schemas.User(
#             id=conftest.USER1_ID,
#             username=conftest.USER1_USERNAME,
#             first_name="first_name",
#             last_name=None,
#             session_id=conftest.USER1_SESSION_ID,
#         ),
#         chat_id=1,
#         chat_type=ChatType.PRIVATE,
#         message=message_model
#     )
#     user1 = await db.get_user(db_session, conftest.USER1_ID)

#     # send message in ws manager
#     sent = await ws_manager.handle_sender_message(
#         user1, conftest.USER1_SESSION_ID, ws_message, db_session, redis
#     )
#     assert sent == True


#     # print(USER2_MAIN_SESSION_MOCKED_WEBSOCKET.mock_calls)
#     # print(USER2_SESSION2_MOCKED_WEBSOCKET.mock_calls)
    
#     # print(USER1_MAIN_SESSION_MOCKED_WEBSOCKET.mock_calls)
#     # print(USER1_SESSION2_MOCKED_WEBSOCKET.mock_calls)

#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(2)

#     sent_message = {
#         'type': 'send', 
#         'from_user': {
#             'id': conftest.USER1_ID, 'username': 'username1', 
#             'first_name': 'first_name', 'last_name': None, 
#             'session_id': conftest.USER1_SESSION_ID, 
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': {
#             'text': ['nonce11', 'ciphertext11', 10, 15]
#         }, 
#         'user_sessions_action': None, 'chat_action': None
#     }    
#     # assert sent message via websocket to all user1 connections (sender)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce12', 'ciphertext12', 10, 15]
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # assert sent message via websocket to all user2 connections (receiver)
#     sent_message["message"]["text"] = ['nonce21', 'ciphertext21', 10, 15]
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce22', 'ciphertext22', 10, 15]
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # get and assert chat updated
#     chat = await db.get_private_chat(db_session, 1, conftest.USER1_ID)
#     assert chat.last_message_id == 2
#     assert chat.unread_messages_count == 2
#     db_session.expunge(chat)

#     # get and assert message added in db
#     messages = await db.get_chat_limited_messages(db_session, 1, 0, 10)
#     assert len(messages) == 2
#     message = messages[0]
#     assert message.sender_id == conftest.USER1_ID
#     assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION_ID)
#     assert message.is_read == False

#     # # assert message text
#     assert message.receiver_text == {
#         conftest.USER2_SESSION_ID: [
#             "nonce21", "ciphertext21", 10, 15
#         ],
#         conftest.USER2_SESSION2_ID: [
#             "nonce22", "ciphertext22", 10, 15
#         ],
#     }
#     assert message.sender_text == {
#         conftest.USER1_SESSION_ID: [
#             "nonce11", "ciphertext11", 10, 15
#         ],
#         conftest.USER1_SESSION2_ID: [
#             "nonce12", "ciphertext12", 10, 15
#         ],
#     }
#     # * open chat on user1 session2
#     headers = {
#         "Authorization": f"Bearer {conftest.USER1_SESSION2_ACCESS_TOKEN}"
#     }

#     res = await asgi_client.get(
#         chats_api_url + f"private/{1}",
#         headers=headers
#     )

#     assert res.status_code == 200
#     res_data = res.json()
#     print(res_data)

#     # get and assert user1 opened chats sessions in redis hash table
#     key = f"user_opened_{ChatType.PRIVATE}_chats:{conftest.USER1_ID}"
#     res = await redis.hgetall(key)
#     user1_opened_chats_sessions = res.keys()
#     assert len(user1_opened_chats_sessions) == 2
#     assert conftest.USER1_SESSION2_ID in user1_opened_chats_sessions

#     # get and assert chat not updated
#     chat = await db.get_private_chat(db_session, 1, conftest.USER1_ID)
#     assert chat.last_message_id == 2
#     assert chat.unread_messages_count == 2

#     # remove all objects from session
#     db_session.expunge_all()


#     # get and assert message are not updated in db
#     messages = await db.get_chat_limited_messages(db_session, 1, 0, 10)
#     assert len(messages) == 2

#     # loop messages and assert
#     for message in messages:
#         assert message.sender_id == conftest.USER1_ID
#         assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION_ID)
#         assert message.is_read == False
#         assert message.updated_at == message.created_at

#     # remove all objects from session
#     db_session.expunge_all()


#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(1)

#     # assert sent read messages chat action
#     sent_message = {
#         'type': 'chat', 
#         'from_user': {
#             'id': conftest.USER1_ID, 'username': 'username1', 
#             'first_name': 'first_name', 'last_name': None, 
#             # 'session_id': conftest.USER2_SESSION_ID, 
#             "session_id": None,
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': None,
#         'user_sessions_action': None, 'chat_action': "messages_read"
#     }    
#     # assert sent message via websocket to all user2 connections (receiver)
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # assert not sent message via websocket to all user1 connections (sender)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_not_awaited()
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_not_awaited()
    

#     # * send message on user1 session2
#     # set ws message model
#     ws_message = schemas.WSMessage(
#         type='send',
#         from_user=schemas.User(
#             id=conftest.USER1_ID,
#             username=conftest.USER1_USERNAME,
#             first_name="first_name",
#             last_name=None,
#             session_id=conftest.USER1_SESSION2_ID,
#         ),
#         chat_id=1,
#         chat_type=ChatType.PRIVATE,
#         message=message_model
#     )
#     user1 = await db.get_user(db_session, conftest.USER1_ID)

#     # send message in ws manager
#     sent = await ws_manager.handle_sender_message(
#         user1, conftest.USER1_SESSION2_ID, ws_message, db_session, redis
#     )
#     assert sent == True

#     # get and assert chat updated
#     chat = await db.get_private_chat(db_session, 1, conftest.USER1_ID)
#     assert chat.last_message_id == 3
#     assert chat.unread_messages_count == 3
#     db_session.expunge(chat)

#     # get and assert message added in db
#     messages = await db.get_chat_limited_messages(db_session, 1, 0, 10)
#     assert len(messages) == 3
#     message = messages[0]
#     assert message.sender_id == conftest.USER1_ID
#     assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION2_ID)
#     assert message.is_read == False

#     # # assert message text
#     assert message.receiver_text == {
#         conftest.USER2_SESSION_ID: [
#             "nonce21", "ciphertext21", 10, 15
#         ],
#         conftest.USER2_SESSION2_ID: [
#             "nonce22", "ciphertext22", 10, 15
#         ],
#     }
#     assert message.sender_text == {
#         conftest.USER1_SESSION_ID: [
#             "nonce11", "ciphertext11", 10, 15
#         ],
#         conftest.USER1_SESSION2_ID: [
#             "nonce12", "ciphertext12", 10, 15
#         ],
#     }

#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(2)

#     sent_message = {
#         'type': 'send', 
#         'from_user': {
#             'id': conftest.USER1_ID, 'username': 'username1', 
#             'first_name': 'first_name', 'last_name': None, 
#             'session_id': conftest.USER1_SESSION2_ID, 
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': {
#             'text': ['nonce11', 'ciphertext11', 10, 15]
#         }, 
#         'user_sessions_action': None, 'chat_action': None
#     }    
#     # assert sent message via websocket to all user1 connections (sender)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce12', 'ciphertext12', 10, 15]
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # assert sent message via websocket to all user2 connections (receiver)
#     sent_message["message"]["text"] = ['nonce21', 'ciphertext21', 10, 15]
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce22', 'ciphertext22', 10, 15]
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # * open chat on user2 session
#     headers = {
#         "Authorization": f"Bearer {conftest.USER2_ACCESS_TOKEN}"
#     }

#     res = await asgi_client.get(
#         chats_api_url + f"private/{1}",
#         headers=headers
#     )

#     assert res.status_code == 200
#     res_data = res.json()
#     print(res_data)

#     # get and assert user1 opened chats sessions in redis hash table
#     key = f"user_opened_{ChatType.PRIVATE}_chats:{conftest.USER2_ID}"
#     res = await redis.hgetall(key)
#     user1_opened_chats_sessions = res.keys()
#     assert len(user1_opened_chats_sessions) == 1
#     assert conftest.USER2_SESSION_ID in user1_opened_chats_sessions

#     # get and assert chat updated
#     chat = await db.get_private_chat(db_session, 1, conftest.USER1_ID)
#     assert chat.last_message_id == 3
#     assert chat.unread_messages_count == 0

#     # remove all objects from session
#     db_session.expunge_all()

#     # get and assert message are not updated in db
#     messages = await db.get_chat_limited_messages(db_session, 1, 0, 10)
#     assert len(messages) == 3
    
#     # loop messages and assert
#     for ind, message in enumerate(messages):
#         assert message.sender_id == conftest.USER1_ID
#         if ind == 0:
#             assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION2_ID)
#         else:
#             assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION_ID)

#         assert message.is_read == True

#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(1)

#     # assert sent read messages chat action
#     sent_message = {
#         'type': 'chat', 
#         'from_user': {
#             'id': conftest.USER2_ID, 'username': 'username2', 
#             'first_name': 'first_name', 'last_name': None, 
#             # 'session_id': conftest.USER2_SESSION_ID, 
#             "session_id": None,
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': None,
#         'user_sessions_action': None, 'chat_action': "messages_read"
#     }    
#     # assert sent message via websocket to all user1 connections (receiver)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # assert not sent message via websocket to all user2 connections (sender)
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_not_awaited()
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_not_awaited()
    

# @pytest.mark.asyncio
# async def test_sending_messages_user2(
#     asgi_client: AsyncClient, db_session: AsyncSession,
#     redis: Redis,
#     ws_manager: MockedWSManager
# ):  
#     # set message model
#     message_model = schemas.ReceivedChatMessage(
#         receiver_text={
#             conftest.USER1_SESSION_ID: [
#                 "nonce11", "ciphertext11", 10, 15
#             ],
#             conftest.USER1_SESSION2_ID: [
#                 "nonce12", "ciphertext12", 10, 15
#             ],
#         },
#         sender_text={
#             conftest.USER2_SESSION_ID: [
#                 "nonce21", "ciphertext21", 10, 15
#             ],
#             conftest.USER2_SESSION2_ID: [
#                 "nonce22", "ciphertext22", 10, 15
#             ],
#         },
#     )

#     # set ws message model
#     ws_message = schemas.WSMessage(
#         type='send',
#         from_user=schemas.User(
#             id=conftest.USER2_ID,
#             username=conftest.USER2_USERNAME,
#             first_name="first_name",
#             last_name=None,
#             session_id=conftest.USER2_SESSION_ID,
#         ),
#         chat_id=1,
#         chat_type=ChatType.PRIVATE,
#         message=message_model
#     )
#     user2 = await db.get_user(db_session, conftest.USER2_ID)

#     # send message in ws manager
#     sent = await ws_manager.handle_sender_message(
#         user2, conftest.USER2_SESSION_ID, ws_message, db_session, redis
#     )
#     assert sent == True

#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(2)

#     sent_message = {
#         'type': 'send', 
#         'from_user': {
#             'id': conftest.USER2_ID, 'username': conftest.USER2_USERNAME, 
#             'first_name': 'first_name', 'last_name': None, 
#             'session_id': conftest.USER2_SESSION_ID, 
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': {
#             'text': ['nonce11', 'ciphertext11', 10, 15]
#         }, 
#         'user_sessions_action': None, 
#         # with messages read
#         # 'chat_action': "messages_read"
#         'chat_action': None,
        
#     }    
#     # assert sent message via websocket to all user1 connections (sender)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce12', 'ciphertext12', 10, 15]
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # assert sent message via websocket to all user2 connections (receiver)
#     sent_message["chat_action"] = "messages_read"
#     sent_message["message"]["text"] = ['nonce21', 'ciphertext21', 10, 15]
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce22', 'ciphertext22', 10, 15]
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     # remove all objects from session
#     db_session.expunge_all()

#     # get and assert chat updated
#     chat = await db.get_private_chat(db_session, 1, conftest.USER1_ID)
#     assert chat.last_message_id == 4
#     assert chat.unread_messages_count == 0


#     # get and assert message are not updated in db
#     messages = await db.get_chat_limited_messages(db_session, 1, 0, 10)
#     assert len(messages) == 4
    
#     # loop messages and assert
#     for ind, message in enumerate(messages):
        
#         if ind == 0:
#             assert message.sender_id == conftest.USER2_ID
#             assert message.sender_session_id == uuid.UUID(conftest.USER2_SESSION_ID)
#         elif ind == 1:
#             assert message.sender_id == conftest.USER1_ID
#             assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION2_ID)
#         else:
#             assert message.sender_id == conftest.USER1_ID
#             assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION_ID)

#         assert message.is_read == True

    
#     # * send message from user1 session
#     user1 = await db.get_user(db_session, conftest.USER1_ID)

#     # set message message 
#     message_model1 = schemas.ReceivedChatMessage(
#         receiver_text={
#             conftest.USER2_SESSION_ID: [
#                 "nonce21", "ciphertext21", 10, 15
#             ],
#             conftest.USER2_SESSION2_ID: [
#                 "nonce22", "ciphertext22", 10, 15
#             ],
#         },
#         sender_text={
#             conftest.USER1_SESSION_ID: [
#                 "nonce11", "ciphertext11", 10, 15
#             ],
#             conftest.USER1_SESSION2_ID: [
#                 "nonce12", "ciphertext12", 10, 15
#             ],
#         },
#     )
#     # set ws message model
#     ws_message1 = schemas.WSMessage(
#         type='send',
#         from_user=schemas.User(
#             id=conftest.USER1_ID,
#             username=conftest.USER1_USERNAME,
#             first_name="first_name",
#             last_name=None,
#             session_id=conftest.USER1_SESSION_ID,
#         ),
#         chat_id=1,
#         chat_type=ChatType.PRIVATE,
#         message=message_model1
#     )

#     # # set message from user as user1
#     # ws_message.from_user.id = conftest.USER1_ID
#     # ws_message.from_user.username = conftest.USER1_USERNAME
#     # ws_message.from_user.session_id = conftest.USER1_SESSION_ID

#     # send message in ws manager
#     sent = await ws_manager.handle_sender_message(
#         user1, conftest.USER1_SESSION_ID, ws_message1, db_session, redis
#     )
#     assert sent == True

#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(2)


#     sent_message = {
#         'type': 'send', 
#         'from_user': {
#             'id': conftest.USER1_ID, 'username': 'username1', 
#             'first_name': 'first_name', 'last_name': None, 
#             'session_id': conftest.USER1_SESSION_ID, 
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': {
#             'text': ['nonce11', 'ciphertext11', 10, 15]
#         }, 
#         'user_sessions_action': None, 'chat_action': "messages_read"
#     }    
#     # assert sent message via websocket to all user1 connections (sender)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce12', 'ciphertext12', 10, 15]
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # assert sent message via websocket to all user2 connections (receiver)
#     sent_message["chat_action"] = None
#     sent_message["message"]["text"] = ['nonce21', 'ciphertext21', 10, 15]
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce22', 'ciphertext22', 10, 15]
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # remove all objects from session
#     db_session.expunge_all()

#     # get and assert chat updated
#     chat = await db.get_private_chat(db_session, 1, conftest.USER1_ID)
#     assert chat.last_message_id == 5
#     assert chat.unread_messages_count == 0

#     # get and assert message are not updated in db
#     messages = await db.get_chat_limited_messages(db_session, 1, 0, 10)
#     assert len(messages) == 5
    
#     # loop messages and assert
#     for ind, message in enumerate(messages):
        
#         if ind == 1:
#             assert message.sender_id == conftest.USER2_ID
#             assert message.sender_session_id == uuid.UUID(conftest.USER2_SESSION_ID)
#         elif ind == 2:
#             assert message.sender_id == conftest.USER1_ID
#             assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION2_ID)
#         else:
#             assert message.sender_id == conftest.USER1_ID
#             assert message.sender_session_id == uuid.UUID(conftest.USER1_SESSION_ID)

#         assert message.is_read == True

# @pytest.mark.asyncio
# async def test_connections_removing(
#     asgi_client: AsyncClient, db_session: AsyncSession,
#     redis: Redis,
#     ws_manager: MockedWSManager
# ):  
#     # remove user1 connection 
#     await ws_manager.remove_connection(
#         conftest.USER1_ID, conftest.USER1_SESSION2_ID
#     )
#     # remove opened user1 session chats
#     await remove_user_session_opened_chat(conftest.USER1_ID, conftest.USER1_SESSION2_ID, ChatType.PRIVATE, redis)

#     # get and assert user1 connections
#     user1_connections = ws_manager.users_connections[conftest.USER1_ID]

#     assert len(user1_connections.connections) == 1 == user1_connections.connections_count
#     assert user1_connections.connections[conftest.USER1_SESSION_ID] is USER1_MAIN_SESSION_MOCKED_WEBSOCKET

#     # get and assert user1 opened chats sessions in redis hash table
#     key = f"user_opened_{ChatType.PRIVATE}_chats:{conftest.USER1_ID}"
#     res = await redis.hgetall(key)
#     user1_opened_chats_sessions = res.keys()
#     assert len(user1_opened_chats_sessions) == 1
#     assert conftest.USER1_SESSION2_ID not in user1_opened_chats_sessions
#     assert conftest.USER1_SESSION_ID in user1_opened_chats_sessions

#     # assert user1 and user2 subscribed in pubsub
#     channels = await ws_manager.pubsub_manager.redis.pubsub_channels()
#     print(f"channels: {channels}")
#     assert f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{conftest.USER1_ID}" in channels
#     assert f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{conftest.USER2_ID}" in channels

#     # * send message from user1 session
#     user1 = await db.get_user(db_session, conftest.USER1_ID)

#     # set message message 
#     message_model1 = schemas.ReceivedChatMessage(
#         receiver_text={
#             conftest.USER2_SESSION_ID: [
#                 "nonce21", "ciphertext21", 10, 15
#             ],
#             conftest.USER2_SESSION2_ID: [
#                 "nonce22", "ciphertext22", 10, 15
#             ],
#         },
#         sender_text={
#             conftest.USER1_SESSION_ID: [
#                 "nonce11", "ciphertext11", 10, 15
#             ],
#             conftest.USER1_SESSION2_ID: [
#                 "nonce12", "ciphertext12", 10, 15
#             ],
#         },
#     )
#     # set ws message model
#     ws_message1 = schemas.WSMessage(
#         type='send',
#         from_user=schemas.User(
#             id=conftest.USER1_ID,
#             username=conftest.USER1_USERNAME,
#             first_name="first_name",
#             last_name=None,
#             session_id=conftest.USER1_SESSION_ID,
#         ),
#         chat_id=1,
#         chat_type=ChatType.PRIVATE,
#         message=message_model1
#     )

#     # send message in ws manager
#     sent = await ws_manager.handle_sender_message(
#         user1, conftest.USER1_SESSION_ID, ws_message1, db_session, redis
#     )
#     assert sent == True

#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(2)


#     sent_message = {
#         'type': 'send', 
#         'from_user': {
#             'id': conftest.USER1_ID, 'username': 'username1', 
#             'first_name': 'first_name', 'last_name': None, 
#             'session_id': conftest.USER1_SESSION_ID, 
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': {
#             'text': ['nonce11', 'ciphertext11', 10, 15]
#         }, 
#         'user_sessions_action': None, 'chat_action': "messages_read"
#     }    
#     # assert sent message via websocket to all user1 connections (sender)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce12', 'ciphertext12', 10, 15]
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.assert_not_awaited()

#     # assert sent message via websocket to all user2 connections (receiver)
#     sent_message["chat_action"] = None
#     sent_message["message"]["text"] = ['nonce21', 'ciphertext21', 10, 15]
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce22', 'ciphertext22', 10, 15]
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)

#     # * remove user1 connection, no connections left
#     await ws_manager.remove_connection(
#         conftest.USER1_ID, conftest.USER1_SESSION_ID
#     )

#     # remove opened user1 session chats
#     await remove_user_session_opened_chat(conftest.USER1_ID, conftest.USER1_SESSION_ID, ChatType.PRIVATE, redis)

#     # get and assert user1 connections
#     user1_connections = ws_manager.users_connections[conftest.USER1_ID]

#     assert len(user1_connections.connections) == 0 == user1_connections.connections_count

#     # get and assert user1 opened chats sessions in redis hash table
#     key = f"user_opened_{ChatType.PRIVATE}_chats:{conftest.USER1_ID}"
#     res = await redis.hgetall(key)
#     user1_opened_chats_sessions = res.keys()
#     assert len(user1_opened_chats_sessions) == 0
#     assert conftest.USER1_SESSION2_ID not in user1_opened_chats_sessions
#     assert conftest.USER1_SESSION_ID  not in user1_opened_chats_sessions

#     # assert user1 and user2 subscribed in pubsub
#     channels = await ws_manager.pubsub_manager.redis.pubsub_channels()
#     print(f"channels: {channels}")
#     assert f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{conftest.USER1_ID}" not in channels
#     assert f"{ws_manager.pubsub_manager.CHANNELS_PREFIX}{conftest.USER2_ID}" in channels



#     # set message model
#     message_model1 = schemas.ReceivedChatMessage(
#         receiver_text={
#             conftest.USER1_SESSION_ID: [
#                 "nonce11", "ciphertext11", 10, 15
#             ],
#             conftest.USER1_SESSION2_ID: [
#                 "nonce12", "ciphertext12", 10, 15
#             ],
#         },
#         sender_text={
#             conftest.USER2_SESSION_ID: [
#                 "nonce21", "ciphertext21", 10, 15
#             ],
#             conftest.USER2_SESSION2_ID: [
#                 "nonce22", "ciphertext22", 10, 15
#             ],
#         },
#     )

#     # set ws message model
#     ws_message1 = schemas.WSMessage(
#         type='send',
#         from_user=schemas.User(
#             id=conftest.USER2_ID,
#             username=conftest.USER2_USERNAME,
#             first_name="first_name",
#             last_name=None,
#             session_id=conftest.USER2_SESSION_ID,
#         ),
#         chat_id=1,
#         chat_type=ChatType.PRIVATE,
#         message=message_model1
#     )
#     user2 = await db.get_user(db_session, conftest.USER2_ID)

#     # send message in ws manager
#     sent = await ws_manager.handle_sender_message(
#         user2, conftest.USER2_SESSION_ID, ws_message1, db_session, redis
#     )
#     assert sent == True

#     # clear users websockets mock calls
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER1_SESSION2_MOCKED_WEBSOCKET.reset_mock()
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.reset_mock()
#     USER2_SESSION2_MOCKED_WEBSOCKET.reset_mock()

#     # listen messages in pubsub
#     await ws_manager.listen_channels(2)

#     sent_message = {
#         'type': 'send', 
#         'from_user': {
#             'id': conftest.USER2_ID, 'username': conftest.USER2_USERNAME, 
#             'first_name': 'first_name', 'last_name': None, 
#             'session_id': conftest.USER2_SESSION_ID, 
#             'sessions_public_keys': {}, 
#             'sessions_updated_at_seconds': None
#         }, 
#         'chat_id': 1, 'chat_type': 'private', 
#         'message': {
#             'text': ['nonce11', 'ciphertext11', 10, 15]
#         }, 
#         'user_sessions_action': None, 
#         # with messages read
#         # 'chat_action': "messages_read"
#         'chat_action': None,
        
#     }    
#     # assert not sent message via websocket to all user1 connections (receiver)
#     USER1_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.not_awaited(sent_message)
#     USER1_SESSION2_MOCKED_WEBSOCKET.send_json.not_awaited(sent_message)

#     # assert sent message via websocket to all user2 connections (sender)
#     # sent_message["chat_action"] = "messages_read"
#     sent_message["message"]["text"] = ['nonce21', 'ciphertext21', 10, 15]
#     USER2_MAIN_SESSION_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     sent_message["message"]["text"] = ['nonce22', 'ciphertext22', 10, 15]
#     USER2_SESSION2_MOCKED_WEBSOCKET.send_json.assert_awaited_once_with(sent_message)
#     # remove all objects from session
#     db_session.expunge_all()