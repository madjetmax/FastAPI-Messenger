import asyncio
from contextlib import suppress
import json
from copy import deepcopy
from collections import defaultdict
from dataclasses import dataclass
from logging import getLogger
from datetime import datetime, UTC
from fastapi import WebSocket
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis

from src.redis_client.pubsub import RedisPubSubManager
from src import database as db
from src.database.models.user import User
from src.utils.enums import (
    WSMessageType, ChatType, ChatAction, UserSessionsAction
)
from src.chats.services import (
    # add_user_private_chat_user2, 
    # get_user_private_chats_user2,
    get_user_private_chat_user2,
    set_user_private_chat_user2,

    get_user_sessions_opened_chats,
    get_offline_group_members,
)
from src.chats import schemas
from src import exceptions

logger = getLogger(__name__)

class UserConnections:
    def __init__(self):
        # connections
        self.connections: dict[str, tuple[bool, WebSocket]] = {} # session_id: (is_requested, websocket obj)
        self._main_session_connection: WebSocket | None = None
        self.connections_count: int = 0
        # async lock
        self._async_lock: asyncio.Lock = asyncio.Lock()

    @property
    def main_session_connection(self) -> WebSocket | None:
        return self._main_session_connection

    async def add_connection(
        self, session_id: str, websocket: WebSocket, 
        session_is_main: bool = False, session_is_requested: bool = False
    ) -> bool:
        """sets session connection in connections, returns `True` if the first connection"""
        async with self._async_lock:
            # set session connection
            self.connections[session_id] = (session_is_requested, websocket)
            if session_is_main:
                self._main_session_connection = websocket

            # increase connections count
            self.connections_count += 1

            print(self.connections, self.connections_count)
            # is first connection
            return self.connections_count == 1

    async def remove_connection(self, session_id: str) -> tuple[int, bool]:
        async with self._async_lock:
            # remove connection
            removed = self.connections.pop(session_id, None)
            # not removed
            if not removed:
                return (self.connections_count, False)

            if self._main_session_connection == removed[1]:
                self._main_session_connection = None

            # close ws
            with suppress(RuntimeError):
                await removed[1].close()

            # decrease connections count
            self.connections_count -= 1
            # no connections left
            return (self.connections_count, True)

            # return self.connections_count <= 0
    
    async def set_connection_not_requsted(self, session_id: str) -> tuple[int, bool]:
        async with self._async_lock:
            print(f"{session_id} in {self.connections}, {session_id in self.connections}")
            # check session is in connections 
            if session_id not in self.connections:
                return (self.connections_count, False)
            # set connection requsted false
            connection = self.connections[session_id]
            self.connections[session_id] = (False, connection[1])

            return (self.connections_count, True)

    def itter_connections(self, allow_requested_sessions: bool = False):
        # async with self._async_lock:
            for session_id, (is_requsted, ws) in self.connections.copy().items():
                # skip requested session
                if not allow_requested_sessions and is_requsted:
                    continue
                yield session_id, ws

    def __repr__(self):
        cls = self.__class__.__name__
        return f"{cls}(connections={self.connections}, connections_count={self.connections_count})"

class WSManager:
    def __init__(self):
        # self.connections: dict[str, WebSocket] = {} # user_id+session_id: websocket
        # self.users_connections: dict[int, dict] = {} # user_id: user connections

        self.users_connections = defaultdict[int, UserConnections](
            lambda: UserConnections()
        ) # user_id: user connections data

        # redis pubsub 
        self.pubsub_manager: RedisPubSubManager = RedisPubSubManager(
            self.on_channel_message
        )

    # @staticmethod
    # def get_connection_key(user_id: int, session_id: str) -> str:
    #     return f"{user_id}_{session_id}"
    # * messages handling
    async def on_channel_message(self, to_user_id: int, message: dict):
        # get receiver user connections 
        receiver_user_connections = self.users_connections.get(to_user_id)
        print(f"receiver_user_connections: {receiver_user_connections}")

        # no user
        if receiver_user_connections is None:
            return

        # check message type
        message_type = message.get("type")

        # close user ws connection
        if message_type == WSMessageType.CLOSE_CONNECTION:
            # remove user connection
            connections_count, removed = await receiver_user_connections.remove_connection(
                session_id
            )

            # no connections left
            if connections_count <= 0:
                # remove connections object
                self.users_connections.pop(to_user_id, None)
                # unsubscribe pubsub
                if removed:
                    await self.pubsub_manager.unsubscribe(str(to_user_id))
            return
        
        # set user connection requested = False
        if message_type == WSMessageType.SET_CONNECTION_NOT_REQUSTED:
            connections_count, updated = await self.users_connections[to_user_id].set_connection_not_requsted(
                session_id
            )
            # not updated, no connections connected
            if not updated and connections_count <= 0:
                # remove connections object
                self.users_connections.pop(to_user_id, None)
            return

        # user sessions type
        if message_type == WSMessageType.USER_SESSIONS:
            # check sessions action is new requested session
            if message.get("user_sessions_action") == UserSessionsAction.SESSION_ACTIVATION_REQUEST:
                # send message to main session connection
                main_session_connection = receiver_user_connections.main_session_connection
                print("message to send to main session:", message, main_session_connection)
                if main_session_connection:
                    await main_session_connection.send_json(message)

                return

        # get message from user
        message_from_user = message.get("from_user")

        # set message
        message_message = message.get("message")

        # set all members gropu keys
        group_members_sessions_keys = message.get("group_members_sessions_keys")

        print("message:", message)
        print("message message:", message_message)

        # set message keys
        message_text_key = "receiver_text"
        message_file_key_key = "receiver_file_key"
        # to user is sender
        if message_from_user["id"] == to_user_id:
            message_text_key = "sender_text"
            message_file_key_key = "sender_file_key"

        message_text: dict | None = message_message.get(message_text_key) if message_message else None
        message_file_key: dict | None = message_message.get(message_file_key_key) if message_message else None
        
        message_group_key: dict[str, tuple] | None = group_members_sessions_keys.get(str(to_user_id)) if group_members_sessions_keys else None

        print("message text:", message_text)
        print("message file key:", message_file_key)
        print("message_group_key:", message_group_key)
        # set allow requested sessions base on message types
        allow_requested_sessions = False
        if (message_type == WSMessageType.USER_SESSIONS and
            message.get("user_sessions_action") == UserSessionsAction.NEW_SESSION):
            allow_requested_sessions = True
            
        # loop all connections 
        for session_id, ws in receiver_user_connections.itter_connections(allow_requested_sessions):
            print("session id:", session_id, "ws: ", ws)
            # send with ws
            try:
                message_to_send = deepcopy(message)
                # remove data key for session if session is not new added session
                if (
                    message_type == WSMessageType.USER_SESSIONS and
                    message.get("user_sessions_action") == UserSessionsAction.NEW_SESSION
                    and session_id != message_from_user["session_id"]
                ):
                    message_to_send.pop("data")        

                # has message 
                print(f"message message1:, {message_message}")
                if message_message:
                    # set text, file_key, ect from dict by user session id
                    try:
                        if message_text:
                            message_to_send["message"]["text"] = message_text[session_id]
                        if message_file_key:
                            message_to_send["message"]["file_key"] = message_file_key[session_id]
                        

                        print(f"text for {session_id}:", message_to_send["message"]["text"])
                    # cant get text
                    except KeyError:
                        logger.exception(
                            "cant get text for user: %s, session id: %s",
                            to_user_id, session_id
                        )

                # set new group key
                if message_group_key:
                    message_to_send["group_key"] = message_group_key[session_id]
                

                # clear receiver and sender text, file etc in message to send
                if message_to_send_message := message_to_send.get("message"):
                    message_to_send_message.pop("receiver_text", None)
                    message_to_send_message.pop("sender_text", None)

                    message_to_send_message.pop("receiver_file_key", None)
                    message_to_send_message.pop("sender_file_key", None)

                # clear group key for all members
                message_to_send.pop("group_members_sessions_keys", None)
                    
                print("message to send:", message_to_send)
                await ws.send_json(message_to_send)

            # error on sending  
            except Exception as ex:
                logger.exception("can't send message to user: %s, for session: %s, ex: %s", 
                    to_user_id, session_id, ex
                )

    # user connections
    async def get_connection(self, user_id: int, session_id: str) -> WebSocket | None:
        user_connections = self.users_connections.get(user_id)
        # no user connected
        if self.users_connections is None:
            return None

        connection = user_connections.connections.get(session_id)
        return connection

    async def add_connection(
        self, user_id: int, session_id: str, 
        websocket: WebSocket, 
        session_is_main: bool = False, session_is_requested: bool = False
    ):
        await websocket.accept()
        # add connection for user
        is_first_connection = await self.users_connections[user_id].add_connection(
            session_id, websocket, session_is_main, session_is_requested
        )
        # subscribe channel in redis pubsub
        if is_first_connection:
            await self.pubsub_manager.subscribe(str(user_id))

        # set connection in all connections
        # conn_key = self.get_connection_key(user_id, session_id)
        # self.connections[conn_key] = websocket

    async def remove_connection(self, user_id: int, session_id: str):
        # remove user connection
        connections_count, removed = await self.users_connections[user_id].remove_connection(
            session_id
        )

        # wasn't connected
        if not removed:
            # remove connections object
            if connections_count <= 0:
                self.users_connections.pop(user_id, None)
            
            # publish message to remove connection
            message = schemas.WSMessage(
                type=WSMessageType.CLOSE_CONNECTION,
                from_user=schemas.User(
                    id=user_id, username="", 
                    first_name="", last_name=None, 
                    session_id=str(session_id)
                )
            )
            
            message_str = message.model_dump_json(exclude_none=False)
            print(f"str: {message_str}")

            await self.pubsub_manager.publish(
                str(user_id), message_str
            )

        # no connections left
        elif connections_count <= 0:
            # remove connections object
            self.users_connections.pop(user_id, None)
            # unsubscribe pubsub
            await self.pubsub_manager.unsubscribe(str(user_id))

    async def set_connection_not_requested(self, user_id: int, session_id: str):
        # print(f"connects: {self.users_connections}, {user_id}, {session_id}")
        connections_count, updated = await self.users_connections[user_id].set_connection_not_requsted(
            session_id
        )
        # not updated, no connection connected
        if not updated:
            # remove connections object
            if connections_count <= 0:
                self.users_connections.pop(user_id, None)
            
            # publish message to set connection requested = False
            message = schemas.WSMessage(
                type=WSMessageType.SET_CONNECTION_NOT_REQUSTED,
                from_user=schemas.User(
                    id=user_id, username="", 
                    first_name="", last_name=None, 
                    session_id=str(session_id)
                )
            )
            
            message_str = message.model_dump_json(exclude_none=False)
            print(f"str: {message_str}")

            await self.pubsub_manager.publish(
                str(user_id), message_str
            )


    async def send_message(self, receiver_user_id: int, message: schemas.WSMessage):
        # publish to channel (receiver) with pubsub

        print(f"modeL: {message}")

        message_str = message.model_dump_json(exclude_none=False)
        print(f"str: {message_str}")

        await self.pubsub_manager.publish(
            str(receiver_user_id), message_str
        )

    async def has_private_chat_with(self, 
        user_id: int, user2_id: int, db_session: AsyncSession, redis: Redis
    ) -> bool:
        return
        # get cached user private chats ids list in redis
        private_chats_user2 = await get_user_private_chats_user2(
            user_id, redis
        )
    
        # no cached chats, get in db
        if not private_chats_user2:
            private_chats_user2 = await db.get_user_private_chats_user2(
                db_session, user_id
            )
    
            # set chats in redis
            if private_chats_user2:
                await add_user_private_chat_user2(
                    user_id, private_chats_user2, redis
                )

        # return if user2 in private chats user2 ids
        return user2_id in private_chats_user2

    async def get_private_chat_receiver(self, 
        chat_id: int, user_id: int, db_session: AsyncSession, redis: Redis
    ) -> int | None:
        # get cached receiver in hash table in redis
        receiver_id = await get_user_private_chat_user2(
            user_id, chat_id, redis
        )

        # no chached receiver
        if receiver_id is None:        
            # get receiver id in db
            receiver_id = await db.get_private_chat_user2_id(db_session, user_id, chat_id)

            # set receiver id in redis
            await set_user_private_chat_user2(
                user_id, chat_id, 
                # 0 if not in db
                0 if receiver_id is None else receiver_id,
                redis
            )

        return None if receiver_id == 0 else receiver_id

    async def get_group_chat_members(self, 
        chat_id: int, user_id: int, db_session: AsyncSession, redis: Redis
    ) -> set[int] | None:
        # get all group members in db
        group_members_ids = await db.get_group_chat_members_ids(db_session, chat_id)
        # user not in members list
        if user_id not in group_members_ids:
            return None

        return group_members_ids

    # handling message
    async def handle_sender_message(
        self, user: User, user_session_id: str, 
        message: schemas.WSMessage, 
        db_session: AsyncSession, redis: Redis,
        *, 
        add_send_message_to_db: bool = True,
        receiver_id: int | None = None,
        group_members_ids: set[int] | None = None
    ) -> bool:
        """handles message from user websocket to send it to receivers"""

        # check message type
        message_type = message.type

        # user sessions updates
        if message_type == WSMessageType.USER_SESSIONS:
            # new requested session
            if message.user_sessions_action == UserSessionsAction.SESSION_ACTIVATION_REQUEST:
                print("new requested session")
                # send to sender (only to main session)
                await self.send_message(user.id, message)

            # added/removed session
            if message.user_sessions_action in (UserSessionsAction.NEW_SESSION, UserSessionsAction.REMOVE_SESSION):
                # set send action tasks
                tasks = []

                # add send to sender
                tasks.append(self.send_message(user.id, message))

                # get sender private chats user2
                user_private_chats_user2_ids = await db.get_user_private_chats_user2(
                    db_session, user.id
                )
                
                # add send action tasks to all users2
                for user2_id in user_private_chats_user2_ids:
                    tasks.append(self.send_message(user2_id, message))
                    
                # run tasks
                await asyncio.gather(*tasks)     

            return True           

        # sending message
        elif message_type == WSMessageType.SEND and message.message is not None:
            # get chat id
            chat_id = message.chat_id

            # no chat
            if chat_id is None:
                return False

            # get and check chat type
            chat_type = message.chat_type
            # send message to private chat to user2
            if chat_type == ChatType.PRIVATE:
                # get receiver
                if receiver_id is None:
                    receiver_id = await self.get_private_chat_receiver(chat_id, user.id, db_session, redis)
                # send if has private chat with receiver
                if receiver_id:
                    print("receiver:", receiver_id)

                    # get receiver's opened chats
                    receiver_opened_chats = await get_user_sessions_opened_chats(receiver_id, redis)

                    # set messages read in message to send to sender
                    is_read = False
                    if (chat_type, chat_id) in receiver_opened_chats:
                        is_read = True
                        message.chat_action = ChatAction.MESSAGES_READ

                    # add message in db
                    if add_send_message_to_db:
                        try:
                            # get utc now
                            now = datetime.now(UTC)

                            db_message = await db.update_private_chat_with_new_message(
                                db_session, chat_id, user.id,
                                user_session_id,
                                # text
                                message.message.sender_text,
                                message.message.receiver_text,
                                message.message.sender_file_key,
                                # filedata
                                message.message.receiver_file_key,
                                message.message.file_id, message.message.file_name,
                                message.message.file_image_w, message.message.file_image_h,

                                is_read=is_read, now=now
                            )
                            # set message message id as from db message
                            message.message.id = db_message.id
                        except exceptions.DBPrivateChatDoesnotExists as ex:
                            logger.exception(
                                "can't create message for %s, from user: %s, ex: %s",
                                chat_id, user.id, ex
                            )
                            return False


                    # send to receiver in pubsub
                    await self.send_message(receiver_id, message)

                    # send to sender user in pubsub
                    await self.send_message(user.id, message)

                    return True

            # sending to group members
            elif chat_type == ChatType.GROUP:
                # get members
                if group_members_ids is None:
                    group_members_ids = await self.get_group_chat_members(chat_id, user.id, db_session, redis)
                
                # send if has group
                if group_members_ids:
                    print(f"members ids: {group_members_ids}")
                    # get members without sender 
                    members_excl_sender = group_members_ids.copy()
                    members_excl_sender.remove(user.id)

                    # get offline (no session has opened this group) members ids
                    offline_members_ids = await get_offline_group_members(
                        members_excl_sender, chat_id, redis
                    )

                    print(f"offline_members_ids: {offline_members_ids}")

                    # set messages read in message to send to sender
                    is_read = False
                    if not members_excl_sender.issubset(offline_members_ids):
                        is_read = True
                        message.chat_action = ChatAction.MESSAGES_READ

                    # add message in db
                    message_id = None
                    if add_send_message_to_db:
                        try:
                            # get utc now
                            now = datetime.now(UTC)

                            db_message = await db.update_group_chat_with_new_message(
                                db_session, chat_id, user.id,
                                user_session_id,
                                # text
                                message.message.text,
                                # filedata
                                message.message.file_key,
                                message.message.file_id, message.message.file_name,
                                message.message.file_image_w, message.message.file_image_h,

                                is_read=is_read, now=now
                            )
                            # set message message id as from db message
                            message.message.id = db_message.id
                            message_id = db_message.id

                        except exceptions.DBGroupChatDoesnotExists as ex:
                            logger.exception(
                                "can't create message for %s, from user: %s, ex: %s",
                                chat_id, user.id, ex
                            )
                            return False

                    # send message to all members
                    tasks = []
                    # add send task for each memeber
                    for member_id in group_members_ids:
                        tasks.append(self.send_message(member_id, message))
                        
                    await asyncio.gather(*tasks) 

                    # update unread messages for offline members
                    if message_id and offline_members_ids:
                        await db.update_group_members_unread_messages(
                            db_session, offline_members_ids, chat_id, 
                        )

        # chat actions
        elif message_type == WSMessageType.CHAT:
            # get chat id
            chat_id = message.chat_id

            # no chat
            if chat_id is None:
                return False

            # get and check chat type
            chat_type = message.chat_type

            # send message to private chat to user2
            if chat_type == ChatType.PRIVATE:
                # get receiver
                if receiver_id is None:
                    receiver_id = await self.get_private_chat_receiver(chat_id, user.id, db_session, redis)
                # send action if has private chat with receiver
                if receiver_id:
                    print("receiver:", receiver_id)
                    # set message deleted in db
                    if message.chat_action == ChatAction.MESSAGE_DELETE:
                        if message.message:
                            # get utc now
                            now = datetime.now(UTC)
                            deleted = await db.set_private_chat_message_deleted(
                                db_session, chat_id, message.message.id, user.id,
                                now
                            )

                            # not deleted
                            if not deleted:
                                return False
                        else: 
                            return False

                    # send to receiver in pubsub
                    await self.send_message(receiver_id, message)

                    # send to sender
                    if message.chat_action in (
                        ChatAction.DELETE, ChatAction.MESSAGE_DELETE,
                    ):
                        await self.send_message(user.id, message)

                    return True

            # send message to group chat members
            elif chat_type == ChatType.GROUP:
                # get group members ids
                if group_members_ids is None:
                    group_members_ids = await self.get_group_chat_members(chat_id, user.id, db_session, redis)

                # send if has group
                if group_members_ids:
                    print(f"members ids: {group_members_ids}")

                    # send message to all members
                    tasks = []
                    # add send task for each memeber
                    for member_id in group_members_ids:
                        # skip sender on specific actions
                        if member_id == user.id and message.chat_action not in (
                            ChatAction.NEW_GROUP, ChatAction.DELETE, ChatAction.MESSAGE_DELETE,
                            ChatAction.NEW_GROUP_MEMBERS, ChatAction.REMOVE_GROUP_MEMBERS
                        ):
                            continue
                        tasks.append(self.send_message(member_id, message))
                        
                    await asyncio.gather(*tasks) 


                    # add chat action message in db
                    if add_send_message_to_db and message.chat_action in (
                        ChatAction.NEW_GROUP_MEMBERS, ChatAction.REMOVE_GROUP_MEMBERS
                    ):
                        # get members without sender 
                        members_excl_sender = group_members_ids.copy()
                        members_excl_sender.remove(user.id)
                        # get offline (no session has opened this group) members ids
                        offline_members_ids = await get_offline_group_members(
                            members_excl_sender, chat_id, redis
                        )
                        print(f"offline_members_ids: {offline_members_ids}")

                        # set messages read based on offline members
                        is_read = False
                        if not members_excl_sender.issubset(offline_members_ids):
                            is_read = True
    
                        added_messages_count = 0
                        try:
                            # get utc now
                            now = datetime.now(UTC)

                            # set members action state
                            members_joined = message.chat_action == ChatAction.NEW_GROUP_MEMBERS

                            # loop members and add messages
                            # todo maybe change to something more efficient
                            for member in message.group_members:
                                db_message = await db.update_group_chat_with_new_message(
                                    db_session, chat_id, user.id,
                                    user_session_id,
                                    member_joined=members_joined,
                                    member_action_user_id=member.id,
                                    is_read=is_read, now=now
                                )
                                added_messages_count += 1

                        except exceptions.DBGroupChatDoesnotExists as ex:
                            logger.exception(
                                "can't create chat action message for %s, from user: %s, ex: %s",
                                chat_id, user.id, ex
                            )

                            return

                        # update unread messages for offline members
                        if added_messages_count > 0 and offline_members_ids:
                            await db.update_group_members_unread_messages(
                                db_session, offline_members_ids, chat_id, added_messages_count
                            )
        return False