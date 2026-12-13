import os
import time
import json
import asyncio
from typing import Annotated, Iterator
from contextlib import suppress
from pathlib import Path
from urllib.parse import unquote
from datetime import datetime, UTC, timedelta
import uuid
from pydantic import UUID7 as pydantic_UUID7

from logging import getLogger
import aiofiles
from pydantic import ValidationError
from fastapi import (
    APIRouter, Depends, status, HTTPException, 
    WebSocket, WebSocketDisconnect, UploadFile
)
from fastapi import Request, Form, Header
from fastapi.responses import StreamingResponse
from fastapi.encoders import jsonable_encoder
from fastapi.security import HTTPBearer
from streaming_form_data import StreamingFormDataParser
from streaming_form_data.targets import FileTarget, ValueTarget
from streaming_form_data.validators import MaxSizeValidator
import streaming_form_data
from starlette.requests import ClientDisconnect

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import (
    selectinload, joinedload
)
from redis.asyncio import Redis
from src.dependecies import (
    db_session_dependency,
    redis_dependency,
)
from src.chats import schemas

from src.utils import time_utils
from src.utils.enums import ChatType, ChatAction, WSMessageType

from src.auth.jwt_bearer import (
    get_current_user_from_access_token,
    get_current_user_token_payload,
    get_current_user_token_payload_from_ws,
    get_current_user_from_access_token_from_ws,

    allow_only_unauthorized_user,
    allow_only_with_active_user_session,
)
from src.auth.services import (
    get_user_session_public_key,
    add_user_sessions_public_keys,
    is_user_session_cached,
)
from src.auth.enums import UserDBOptionsType
from src.chats.services import (
    add_user_private_chat_user2, 
    get_user_private_chats_user2,

    add_user_session_opened_chat,
    get_user_sessions_opened_chats,
    remove_user_session_opened_chat,

    add_user_ws_connection, 
    remove_user_ws_connection,
)
from src.chats.ws_manager import WSManager
from src.chats.utils import get_chat_file_id

# from src.redis_client import get_redis
from src import database as db
from src.database.engine import session as db_session
from src.database.models.user import User, UserSession
from src.database.models.chats import (
    PrivateChat, PrivateChatMessage,
    GroupChat, GroupChatMessage
)
from src import exceptions
from src.validators import MaxBodySizeValidator
from src.config import settings


logger = getLogger(__name__)

http_shceme = HTTPBearer(auto_error=False)
router = APIRouter(
    prefix="/chats", 
    tags=["Chats"],
    # dependencies=[Depends(http_shceme)]
)

# websockets
ws_manager: WSManager = WSManager()

# getting user chats
@router.get("/")
async def get_all_user_chats(
    db_session: db_session_dependency,
    user: User = Depends(get_current_user_from_access_token(
        UserDBOptionsType.CHATS
    )),
):
    # loop all chats and create response models
    chats: list[schemas.UserChat] = [] 

    # private
    for chat in user.private_chats_:
        # set members sessions updates seconds
        user1_sessions_updated_at_seconds: int | None = int(
            chat.user1.sessions_updated_at.timestamp()
        ) if chat.user1.sessions_updated_at is not None else None

        user2_sessions_updated_at_seconds: int | None = int(
            chat.user2.sessions_updated_at.timestamp()
        ) if chat.user2.sessions_updated_at is not None else None
        # members as user1 and user2
        members = [
            schemas.User(
                id=chat.user1_id,
                username=chat.user1.username,
                first_name=chat.user1.first_name,
                last_name=chat.user1.last_name,
                sessions_updated_at_seconds=user1_sessions_updated_at_seconds,
            ),
            schemas.User(
                id=chat.user2_id,
                username=chat.user2.username,
                first_name=chat.user2.first_name,
                last_name=chat.user2.last_name,
                sessions_updated_at_seconds=user2_sessions_updated_at_seconds,
            ),
        ]
        # chat model
        model = schemas.UserChat(
            id=chat.id, type=ChatType.PRIVATE,
            members=members,
            members_count=2,
            unread_message_count=chat.unread_messages_count,
            last_event_at_seconds=int(chat.last_event_at.timestamp()),
        )
        chats.append(model)

    # groups
    for chat_member in user.group_chats:
        print(f"group chat_member: {chat_member}")
        print(f"group chat: {chat_member.group}")
        # chat model
        model = schemas.UserChat(
            id=chat_member.group_id, type=ChatType.GROUP,
            caption=chat_member.group.name,
            members=[],
            members_count=chat_member.group.members_count,
            unread_message_count=chat_member.unread_messages_count,
            last_event_at_seconds=int(chat_member.group.last_event_at.timestamp()),
            creator_id=chat_member.group.creator_id,
        )
        chats.append(model)
    return chats

@router.get("/private/new_rand_chat", response_model=schemas.User)
async def get_new_rand_user_private_chat(
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    # get session id by payload data
    session_id = payload["session_id"]
    # user_session = await db.get_user_session(
    #     db_session, session_id, user.id
    # )

    # get cached user private chats ids list in redis
    private_chats_user2 = await get_user_private_chats_user2(
        user.id, redis
    )
    # private_chats_user2 = None

    # no cached chats, get in db
    if not private_chats_user2:
        private_chats_user2 = await db.get_user_private_chats_user2(
            db_session, user.id
        )

        # set chats in redis
        if private_chats_user2:
            await add_user_private_chat_user2(
                user.id, private_chats_user2, redis
            )
    
    # get and return rand user chat in db
    rand_chat_user = await db.get_new_rand_user_private_chat(
        db_session, user.id, private_chats_user2
    )

    # no rand chat user
    if rand_chat_user is None:
        raise HTTPException(status.HTTP_204_NO_CONTENT, detail="No chat avaliable")

    # print(rand_chat_user)
    # for session in rand_chat_user.sessions:
    #     print(session, session.public_key)

    # set user sessions public keys
    rand_chat_user_sessions_public_keys = {
        session.id: session.public_key for session in rand_chat_user.sessions
    }

    return schemas.User(
        id=rand_chat_user.id,
        username=rand_chat_user.username,
        first_name=rand_chat_user.first_name,
        last_name=rand_chat_user.last_name,
        sessions_public_keys=rand_chat_user_sessions_public_keys
    )
    
# private chat creation
@router.post("/private", response_model=schemas.UserChat, status_code=status.HTTP_201_CREATED)
async def create_private_chat(
    db_session: db_session_dependency,
    redis: redis_dependency,
    new_chat: schemas.CreatePrivateChat,
    user: User = Depends(get_current_user_from_access_token(
        UserDBOptionsType.SESSIONS_PUBLIC_KEYS
    )),
    payload: dict = Depends(get_current_user_token_payload),
):
    # get session id from payload
    session_id = payload["session_id"]
    print(f"sessionid: {session_id}")

    # can't create with myself
    if new_chat.user_id == user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Cant create chat with yourself"
        )
    # create private chat
    try:
        created_chat, chat_message = await db.create_private_chat_with_message(
            db_session, user.id, new_chat.user_id,
            session_id,
            new_chat.message.sender_text,
            new_chat.message.receiver_text,
        )
    # failed to create chat
    except (exceptions.DBPrivateChatAlreadyExistsError, exceptions.DBUserDoesNotExists):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Cant create chat with {new_chat.user_id}"
        )

    # cache created private chat user2 id 
    await add_user_private_chat_user2(
        user.id, [new_chat.user_id], redis
    )   

    # set opened chat for user session in redis
    await add_user_session_opened_chat(
        user.id, session_id, ChatType.PRIVATE, created_chat.id, redis
    )

    user_sessions_public_keys = {
        session.id: session.public_key for session in user.sessions
    }

    # get user session from db
    # user_session = await db.get_user_session(
    #     db_session, session_id, user.id,
    # )

    # set ws message
    new_chat.message.id = chat_message.id
    ws_message = schemas.WSMessage(
        type=WSMessageType.SEND,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            session_id=session_id,
            sessions_public_keys=user_sessions_public_keys,
        ),
        chat_id=created_chat.id,
        chat_type=ChatType.PRIVATE,
        message=new_chat.message
    )

    # send new message
    await ws_manager.handle_sender_message(
        user, session_id, ws_message, db_session, redis,
        add_send_message_to_db=False
    )

    # return created chat
    return schemas.UserChat(
        id=created_chat.id,
        type=ChatType.PRIVATE,
        members=[], members_count=2,
        messages=[],
        unread_message_count=0,
    )
# group chat creation
@router.post("/groups", response_model=schemas.UserChat, status_code=status.HTTP_201_CREATED)
async def create_group_chat(
    db_session: db_session_dependency,
    redis: redis_dependency,
    new_chat: schemas.CreateGroupChat,
    user: User = Depends(get_current_user_from_access_token(
        UserDBOptionsType.SESSIONS_PUBLIC_KEYS
    )),
    payload: dict = Depends(get_current_user_token_payload),
):
    print(new_chat)
    # get session id from payload
    session_id = payload["session_id"]

    # * get and check if all members have private chat with creator
    members_ids = set(new_chat.members.keys())
    # check creator in members
    if user.id not in members_ids:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, 
            detail="Creator user should be incluled in members list"
        )
    # set members without creator
    members_excld_creator_ids = members_ids.copy()
    members_excld_creator_ids.remove(user.id)
    
    # get cached user private chats ids list in redis
    private_chats_user2 = await get_user_private_chats_user2(
        user.id, redis
    )
    # private_chats_user2 = None

    # no cached chats, get in db
    if not private_chats_user2:
        private_chats_user2 = await db.get_user_private_chats_user2(
            db_session, user.id
        )

        # set chats in redis
        if private_chats_user2:
            await add_user_private_chat_user2(
                user.id, private_chats_user2, redis
            )

    # # members don't have private chat with creator
    # if not members_excld_creator_ids.issubset(private_chats_user2):
    #     raise HTTPException(
    #         status.HTTP_403_FORBIDDEN, "Can't create group with specified members list"
    #     )

    # set clear members id (members that have private chat with creator)
    clear_members_ids = private_chats_user2 & members_excld_creator_ids
    # no members
    if not clear_members_ids:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Can't create group with specified members list"
        )
    clear_members_ids.add(user.id)
    # correctly parce members
    new_chat.members = {
        m_id: {
            m_s_id: (
                # set as encrypter user id and session_id
                user.id, session_id,
                # encrypted key
                m_key[2], m_key[3], m_key[4]
            )
            for m_s_id, m_key in m.items()
        }
        for m_id, m in new_chat.members.items()
        if m_id in clear_members_ids
    }
    print(new_chat.members)

    # get utc now
    now = datetime.now(UTC)

    # create group chat
    created_group = await db.create_group_chat(
        db_session, user.id, session_id, new_chat.name, new_chat.members,
        now
    )

    # set opened chat for user session in redis
    await add_user_session_opened_chat(
        user.id, session_id, ChatType.GROUP, created_group.id, redis
    )

    # user_sessions_public_keys = {
    #     session.id: session.public_key for session in user.sessions
    # }

    # get user session from db
    user_session = await db.get_user_session(
        db_session, session_id, user.id,
    )


    # set ws message
    ws_message = schemas.WSMessage(
        type=WSMessageType.CHAT,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            session_id=session_id,
            sessions_public_keys={
                session_id: user_session.public_key.decode()
            },
        ),
        chat_id=created_group.id,
        chat_type=ChatType.GROUP,
        chat_caption=new_chat.name,
        chat_action=ChatAction.NEW_GROUP,
        group_members_sessions_keys=new_chat.members
    )

    print("ws_message: ", ws_message)
    print("ws_message: ", ws_message.model_dump_json())
    print("group_keys: ", ws_message.group_members_sessions_keys)
    print("group_keys: ", ws_message.group_members_sessions_keys.keys())

    # send new group ws message
    await ws_manager.handle_sender_message(
        user, session_id, ws_message, db_session, redis,
        add_send_message_to_db=False, 
        group_members_ids=members_ids
    )

    # return new group data
    return schemas.UserChat(
        id=created_group.id, type=ChatType.GROUP,
        caption=new_chat.name,
        members=[],
        members_count=created_group.members_count,
        unread_message_count=0,
        creator_id=user.id
    )

# chats messsages reading with sending action in ws
async def read_private_chat_messages(
    user: User, user_session_id: str, 
    chat_id: int, redis: Redis
):
    # send messages read chat action in websocket
    ws_message = schemas.WSMessage(
        type=WSMessageType.CHAT,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
        ),
        chat_id=chat_id,
        chat_type=ChatType.PRIVATE,
        chat_action=ChatAction.MESSAGES_READ,
    )

    async with db_session() as db_session_:
        # send to receiver in ws
        await ws_manager.handle_sender_message(
            user, user_session_id, ws_message, db_session_, redis
        )
        # read messages in db
        await db.read_private_chat_messages(db_session_, chat_id, user.id)

async def read_group_chat_messages(
    user: User, user_session_id: str, 
    chat_id: int, redis: Redis
):

    async with db_session() as db_session_:
        with_action_send = await db.read_group_chat_messages(db_session_, chat_id, user.id)
        print(f"with_action_send: {with_action_send}")
        # skip if no messages read of messages already read
        if not with_action_send:
            return

        # send messages read chat action in websocket
        ws_message = schemas.WSMessage(
            type=WSMessageType.CHAT,
            from_user=schemas.User(
                id=user.id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name,
            ),
            chat_id=chat_id,
            chat_type=ChatType.GROUP,
            chat_action=ChatAction.MESSAGES_READ,
        )
        await ws_manager.handle_sender_message(
            user, user_session_id, ws_message, db_session_, redis
        )

def get_private_chat_messages_models(
    user_id: int, session_id: str,
    messages: list[PrivateChatMessage], reverse: bool=True
) -> list[schemas.ChatMessage]:

    messages_models = []
    u_id = user_id
    messages_itter = messages
    if reverse:
        messages_itter = messages[::-1]

    for message in messages_itter:

        s_id = message.sender_id
        s_s_id = str(message.sender_session_id)
        # set content based on sender
        text = None
        file_key = None
        # requester session
        if s_s_id == session_id:   
            text = message.receiver_text
            file_key = message.receiver_file_key
        else:
            # other user
            if message.receiver_text and s_id != u_id: 
                text = message.receiver_text.get(session_id)
            if message.receiver_file_key and s_id != u_id: 
                file_key = message.receiver_file_key.get(session_id)

            # requester user other session
            if message.sender_text and s_id == u_id: 
                text = message.sender_text.get(session_id)
            if message.sender_file_key and s_id == u_id: 
                file_key = message.sender_file_key.get(session_id)
                
            #  if s_id != u_id else message.sender_text.get(session_id)
        # print(f"message text: {text}, sender: {s_id}")
        # add as model
        messages_models.append(schemas.ChatMessage(
            id=message.id,
            sender=schemas.User(
                id=message.sender_id, 
                username=message.sender.username,
                first_name=message.sender.first_name,
                last_name=message.sender.last_name,
                session_id=str(message.sender_session_id)
            ),
            is_read=message.is_read,
            date_sent=message.created_at,
            text=text,
            file_key=file_key,
            file_id=str(message.file_id),
            file_name=message.file_name,
            file_image_w=message.file_image_w,
            file_image_h=message.file_image_h,
        ))
    return messages_models

def get_group_chat_messages_models(
    messages: list[GroupChatMessage], reverse: bool=True
) -> list[schemas.ChatMessage]:
    messages_models = []

    messages_itter = messages
    if reverse:
        messages_itter = messages[::-1]

    for message in messages_itter:
        # set member action models as User
        joined_member = None
        left_member = None
        if message.joined_member:
            joined_member = schemas.User(
                id=message.joined_member.id, 
                username=message.joined_member.username,
                first_name=message.joined_member.first_name,
                last_name=message.joined_member.last_name,
            )
        if message.left_member:
            left_member = schemas.User(
                id=message.left_member.id, 
                username=message.left_member.username,
                first_name=message.left_member.first_name,
                last_name=message.left_member.last_name,
            )

        # add as model
        messages_models.append(schemas.ChatMessage(
            id=message.id,
            sender=schemas.User(
                id=message.sender_id, 
                username=message.sender.username,
                first_name=message.sender.first_name,
                last_name=message.sender.last_name,
                session_id=str(message.sender_session_id)
            ),
            is_read=message.is_read,
            date_sent=message.created_at,
            text=message.text,
            file_key=message.file_key,
            file_id=str(message.file_id),
            file_name=message.file_name,
            file_image_w=message.file_image_w,
            file_image_h=message.file_image_h,
            joined_member=joined_member,
            left_member=left_member,
        ))
    return messages_models


@router.get("/private/{chat_id}", response_model=schemas.UserChat)
async def get_user_private_chat(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token(
        UserDBOptionsType.CHATS
    )),
    payload: dict = Depends(get_current_user_token_payload),
):  
    # get session id from payload
    session_id = payload["session_id"]


    # get chat in db 
    chat = await db.get_private_chat(db_session, chat_id, user.id)
    # no chat 
    if chat is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"chat with id {chat_id} not found"
        )

    # get this session
    session = await db.get_user_session(
        db_session, session_id, user.id
    )
    # no session
    if session is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "No user session"
        )
    
    db_session.expunge(chat)

    # set read user2 messages task
    read_task = read_private_chat_messages(user, session_id, chat_id, redis)

    # set opened chat for user session in redis
    add_opened_chat_task = add_user_session_opened_chat(
        user.id, session_id, ChatType.PRIVATE, chat_id, redis
    )

    # create tasks
    asyncio.create_task(read_task)
    asyncio.create_task(add_opened_chat_task)

    # get last(limited) messages
    messages = await db.get_private_chat_limited_messages(
        #             start as last messages      limit as max
        db_session, chat_id, 0, settings.chatting.max_messages_load_limit,
        session.created_at
    )

    # set messages as models
    messages_models = get_private_chat_messages_models(user.id, session_id, messages)

    # set and return chat model with messages
    chat_model = schemas.UserChat(
        id=chat.id,
        type=ChatType.PRIVATE,
        members=[],
        members_count=2,
        messages=messages_models,
        unread_message_count=chat.unread_messages_count,
        last_event_at_seconds=int(chat.last_event_at.timestamp())
    )
    print(chat_model, messages_models)
    return chat_model


@router.get("/groups/{chat_id}", response_model=schemas.UserChat)
async def get_user_group_chat(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token(
        UserDBOptionsType.CHATS
    )),
    payload: dict = Depends(get_current_user_token_payload),
):  
    # get session id from payload
    session_id = payload["session_id"]

    # get group in db 
    chat = await db.get_group_chat(db_session, chat_id)
    # no group 
    if chat is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"chat with id {chat_id} not found"
        )

    # get group membership
    member = await db.get_group_chat_member(
        db_session, chat_id, user.id
    )
    # not member
    if member is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Not a member"
        )
    
    # get this session
    session = await db.get_user_session(
        db_session, session_id, user.id
    )
    # no session
    if session is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "No user session"
        )

    db_session.expunge(chat)

    # set read group chat message task
    read_task = read_group_chat_messages(user, session_id, chat_id, redis)

    # set opened chat for user session in redis
    add_opened_chat_task = add_user_session_opened_chat(
        user.id, session_id, ChatType.GROUP, chat_id, redis
    )

    # create tasks
    asyncio.create_task(read_task)
    asyncio.create_task(add_opened_chat_task)

    # get last(limited) messages
    messages = await db.get_group_chat_limited_messages(
        #             start as last messages      limit as max
        db_session, chat_id, 0, settings.chatting.max_messages_load_limit,
        session.created_at-timedelta(days=190)
    )

    # set messages as models
    messages_models = get_group_chat_messages_models(messages)

    # set and return chat model with messages
    chat_model = schemas.UserChat(
        id=chat.id,
        type=ChatType.GROUP,
        caption=chat.name,
        members=[],
        members_count=chat.members_count,
        messages=messages_models,
        unread_message_count=member.unread_messages_count,
        creator_id=chat.creator_id,
    )
    print(chat_model, messages_models)
    return chat_model

# getting chats limited messages
@router.get("/private/{chat_id}/messages/{offset}/{limit}")
async def get_user_private_chat_limited_messages(
    chat_id: int, offset: int, limit: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token(
        UserDBOptionsType.CHATS
    )),
    payload: dict = Depends(get_current_user_token_payload),
):
    # get session id from payload
    session_id = payload["session_id"]

    # validate limit 
    if limit <= 0 or limit > settings.chatting.max_messages_load_limit:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invalid limit argument"
        )

    # get chat in db 
    chat = await db.get_private_chat(db_session, chat_id, user.id)
    # no chat 
    if chat is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"chat with id {chat_id} not found"
        )

    # get this session
    session = await db.get_user_session(
        db_session, session_id, user.id
    )
    # no session
    if session is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "No user session"
        )

    # get limited messages in db
    messages = await db.get_private_chat_limited_messages(
        db_session, chat_id, offset, limit, session.created_at
    )

    # set and return messages as models
    messages_models = get_private_chat_messages_models(user.id, session_id, messages, False)

    return messages_models


@router.get("/groups/{chat_id}/messages/{offset}/{limit}")
async def get_user_group_chat_limited_messages(
    chat_id: int, offset: int, limit: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token(
        UserDBOptionsType.CHATS
    )),
    payload: dict = Depends(get_current_user_token_payload),
):
    # get session id from payload
    session_id = payload["session_id"]

    # validate limit 
    if limit <= 0 or limit > settings.chatting.max_messages_load_limit:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="invalid limit argument"
        )

    # get group membership
    member = await db.get_group_chat_member(
        db_session, chat_id, user.id
    )
    # not member
    if member is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Not a member"
        )

    # get this session
    session = await db.get_user_session(
        db_session, session_id, user.id
    )
    # no session
    if session is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "No user session"
        )

    # get limited messages in db
    messages = await db.get_group_chat_limited_messages(
        db_session, chat_id, offset, limit, session.created_at
    )

    # set and return messages as models
    messages_models = get_group_chat_messages_models(messages, False)

    return messages_models

# chats deletion
@router.delete("/private/{chat_id}")
async def delete_private_chat(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    # delete in db
    deleted = await db.delete_private_chat(db_session, user.id, chat_id)

    # not deleted
    if not deleted:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, 
            "Can't delete chat"
        )

    # get session id from payload
    session_id = payload["session_id"]

    # send chat delete action in websocket
    ws_message = schemas.WSMessage(
        type=WSMessageType.CHAT,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
        ),
        chat_id=chat_id,
        chat_type=ChatType.PRIVATE,
        chat_action=ChatAction.DELETE,
    )
    await ws_manager.handle_sender_message(
        user, session_id, ws_message, db_session, redis
    )

    return {
        "detail": "Chat deleted"
    }


# getting group key by group id and user session
@router.get("/groups/keys/{chat_id}")
async def get_group_key(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    # get session id in payload
    session_id: str = payload["session_id"]

    # get group membership
    member = await db.get_group_chat_member(
        db_session, chat_id, user.id
    )
    # not member
    if member is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Not a member"
        )

    group_key = member.group_key.get(session_id)

    # no key for session
    if group_key is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="No group key for current session"
        )

    # get group key encrypter
    encrypter_id = group_key[0]
    encrypter_session_id = group_key[1]


    # get encrypter session publick key in redis
    encrypter_public_key = await get_user_session_public_key(
        encrypter_id, encrypter_session_id, redis
    )

    # no encrypted key, get in db
    if not encrypter_public_key:
        encrypter_session = await db.get_user_session(
            db_session, encrypter_session_id, encrypter_id
        )

        # cache in redis
        if encrypter_session:
            encrypter_public_key = encrypter_session.public_key
            await add_user_sessions_public_keys(
                encrypter_id, {
                    encrypter_session_id: encrypter_public_key
                }, redis
            )

    # encrypter public key
    if encrypter_public_key is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="No group key for current session"
        )
        

    # # get group creator session public key
    # group_creator_session_public_key = await db.get_group_creator_session_public_key(
    #     db_session, chat_id
    # )

    # get group key by session id

    

    # return res data
    return {
        "chat_id": chat_id,
        "group_key": group_key,
        "encrypter_public_key": encrypter_public_key
    }

# adding group members
@router.get("/groups/{chat_id}/new_available_members")
async def get_group_new_available_members(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    
    
    # get group in db 
    chat = await db.get_group_chat(db_session, chat_id)
    # no group 
    if chat is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"chat with id {chat_id} not found"
        )

    # check user is admin (if admin user is member too)
    if chat.creator_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Can't add members, not admin"
        )

    # get all group members in db
    group_members_ids = await db.get_group_chat_members_ids(db_session, chat_id)
    # user not in members list
    if user.id not in group_members_ids:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Can't add members, not member"
        )

    # get cached user private chats ids list in redis
    private_chats_user2 = await get_user_private_chats_user2(
        user.id, redis
    )
    # private_chats_user2 = None

    # no cached chats, get in db
    if not private_chats_user2:
        private_chats_user2 = await db.get_user_private_chats_user2(
            db_session, user.id
        )

        # set chats in redis
        if private_chats_user2:
            await add_user_private_chat_user2(
                user.id, private_chats_user2, redis
            )

    # get difference between private chats user2 and group members as available membmers to add
    avail_members_ids = private_chats_user2.difference(group_members_ids)

    print(f"avail_members_ids: {avail_members_ids}")
    # get available members names (fist, last name, username) in db
    avail_members = await db.get_users_names(
        db_session, avail_members_ids
    )

    print(f"avail_members: {avail_members}")

    return [{
        "id": m[0], 
        "first_name": m[1], 
        "last_name": m[2],
        "username": m[3]
    } for m in avail_members]

@router.patch("/groups/{chat_id}/members")
async def add_group_members(
    chat_id: int,
    members: dict[
        int, dict[str, schemas.GroupKeyData]
    ],
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    print(members)

    # get session id from payload
    session_id = payload["session_id"]
    
    # get group in db 
    chat = await db.get_group_chat(db_session, chat_id)
    # no group 
    if chat is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"chat with id {chat_id} not found"
        )

    # check user is admin (if admin user is member too)
    if chat.creator_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Can't add members, not admin"
        )

    # set members without creator
    members_ids = set(members.keys())
    with suppress(KeyError):
        members_ids.remove(user.id)
    

    # get cached user private chats ids list in redis
    private_chats_user2 = await get_user_private_chats_user2(
        user.id, redis
    )
    # private_chats_user2 = None

    # no cached chats, get in db
    if not private_chats_user2:
        private_chats_user2 = await db.get_user_private_chats_user2(
            db_session, user.id
        )

        # set chats in redis
        if private_chats_user2:
            await add_user_private_chat_user2(
                user.id, private_chats_user2, redis
            )

    # # members don't have private chat with creator
    # if not members_ids.issubset(private_chats_user2):
    #     raise HTTPException(
    #         status.HTTP_403_FORBIDDEN, "Can't create group with specified members list"
    #     )


    # set clear members id (members that have private chat with creator)
    clear_members_ids = private_chats_user2 & members_ids
    # no members
    if not clear_members_ids:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Can't create group with specified members list"
        )

    # members = {
    #     m_id: m 
    #     for m_id, m in members.items()
    #     if m_id in clear_members_ids
    # }

    # correctly parce members
    members = {
        m_id: {
            m_s_id: (
                # set as encrypter user id and session_id
                user.id, session_id,
                # encrypted key
                m_key[2], m_key[3], m_key[4]
            )
            for m_s_id, m_key in m.items()
        }
        for m_id, m in members.items()
        if m_id in clear_members_ids
    }

    # get utc now
    now = datetime.now(UTC)

    # add members in db
    added_users = await db.add_group_members(
        db_session, chat_id, members, now
    )

    # get user session from db
    user_session = await db.get_user_session(
        db_session, session_id, user.id,
    )

    # set ws message group members as added members
    ws_message_members: list[schemas.User] = []
    for user_ in added_users:
        ws_message_members.append(schemas.User(
            id=user_.id, username=user_.username,
            first_name=user_.first_name, last_name=user_.last_name,
        ))

    # set ws message
    ws_message = schemas.WSMessage(
        type=WSMessageType.CHAT,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            session_id=session_id,
            sessions_public_keys={
                session_id: user_session.public_key.decode()
            },
        ),
        chat_id=chat.id,
        chat_type=ChatType.GROUP,
        chat_caption=chat.name,
        chat_action=ChatAction.NEW_GROUP_MEMBERS,
        group_members_sessions_keys=members,
        group_members=ws_message_members
    )

    print("ws_message: ", ws_message)
    print("ws_message: ", ws_message.model_dump_json())
    print("group_keys: ", ws_message.group_members_sessions_keys)
    print("group_keys: ", ws_message.group_members_sessions_keys.keys())

    # send new group members ws message
    await ws_manager.handle_sender_message(
        user, session_id, ws_message, db_session, redis,
    )

@router.post("/groups/{chat_id}/members/delete")
async def remove_group_members(
    chat_id: int,
    members_ids: list[int],
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    print(members_ids)

    # get session id from payload
    session_id = payload["session_id"]
    
    # get group in db 
    chat = await db.get_group_chat(db_session, chat_id)
    # no group 
    if chat is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"chat with id {chat_id} not found"
        )

    # check user is admin (if admin user is member too)
    if chat.creator_id != user.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Can't remove members, not admin"
        )

    # can't remove creator (user)
    with suppress(ValueError):
        members_ids.remove(user.id)

    # get all group members in db
    group_members_ids = await db.get_group_chat_members_ids(db_session, chat_id)

    # get utc now
    now = datetime.now(UTC)
    # remove group members in database
    removed_members = await db.remove_group_members(
        db_session, chat.id, members_ids, now
    )

    # set ws message group members as removed members
    ws_message_members: list[schemas.User] = []
    for member in removed_members:
        ws_message_members.append(schemas.User(
            id=member.user.id, username=member.user.username,
            first_name=member.user.first_name, last_name=member.user.last_name,
        ))

    # set ws message
    ws_message = schemas.WSMessage(
        type=WSMessageType.CHAT,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            session_id=session_id,
        ),
        chat_id=chat.id,
        chat_type=ChatType.GROUP,
        chat_caption=chat.name,
        chat_action=ChatAction.REMOVE_GROUP_MEMBERS,
        group_members=ws_message_members
    )

    print("ws_message: ", ws_message)
    print("ws_message: ", ws_message.model_dump_json())

    # send remove group members ws message
    await ws_manager.handle_sender_message(
        user, session_id, ws_message, db_session, redis,
        group_members_ids=group_members_ids
    )


# getting group members
@router.get("/groups/{chat_id}/members")
async def get_all_group_members(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):

    # get session id from payload
    session_id = payload["session_id"]

    # get group membership
    member = await db.get_group_chat_member(
        db_session, chat_id, user.id
    )
    # not member
    if member is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Not a member"
        )
    
    # get all members
    members = await db.get_all_group_members(db_session, chat_id)

    return [{
        "id": m.user.id, 
        "first_name": m.user.first_name, 
        "last_name": m.user.last_name,
        "username": m.user.username
    } for m in members]

# * websocket and sharing messages
@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket, 
    redis: redis_dependency,
    user: User = Depends(get_current_user_from_access_token_from_ws),
    payload: dict = Depends(get_current_user_token_payload_from_ws),
):
    # no user 
    if user is None:
        return

    # get session id in payload
    session_id: str = payload["session_id"]
    # get session status in payload
    is_session_main: bool = payload["is_session_main"]
    session_is_requested: bool = payload["is_session_requested"]

    # add user session connection in redis
    connected = await add_user_ws_connection(user.id, session_id, session_is_requested, redis)
    # not connected
    if not connected:
        return await websocket.close(
            status.WS_1008_POLICY_VIOLATION,
            "session is already connected"
        )

    # connect with manager
    await ws_manager.add_connection(
        user.id, session_id, websocket, is_session_main
    )
    logger.info("set ws connection for user_id: %s session_id: %s", user.id, session_id)

    # listen messages
    try:
        while True:
            # load message as json
            try:
                message = await websocket.receive_json()

                # check session is still requested
                if session_is_requested and not await is_user_session_cached(
                    user.id, session_id, redis
                ):
                    # cant send messages, just skip update
                    continue

                session_is_requested = False

            # cant load json:
            except json.decoder.JSONDecodeError as ex:
                logger.info(
                    "cant load json on ws for user_id: %s, session_id %s, ex: %s", 
                    user.id, session_id, ex
                )
                continue
            
            print("ws sent message from user:", message)

            # set ws message from message dict
            try:
                message_message = message.get("message", {})
                message_model = schemas.ReceivedChatMessage(
                    receiver_text=message_message.get("receiver_text"),
                    sender_text=message_message.get("sender_text"),
                    text=message_message.get("text"),
                ) if message_message else None

                # get and check types
                type_ = message.get("type")
                chat_type = message.get("chat_type")
                chat_action = message.get("chat_action")

                if message_model:
                    # text field is only for groups
                    if (chat_type == ChatType.PRIVATE and (
                        message_model.text is not None 
                    )):
                        raise ValueError("Private chat message can only contain receiver_text and sender_text")
                    # receiver and sender only allowed in private chats
                    if (chat_type == ChatType.GROUP and (
                        message_model.sender_text is not None
                        or message_model.receiver_text is not None
                    )):
                        raise ValueError("Group chat message can only contain text field")

                # check chat action message delete
                if type_ == WSMessageType.CHAT and chat_action == ChatAction.MESSAGE_DELETE:
                    # no message or message id
                    message_id = message_message.get("id")
                    if not message_message or message_id is None:
                        raise ValueError("No message or message id set for message delete chat action")
                    # set message id 
                    message_model.id = message_id

                ws_message = schemas.WSMessage(
                    type=type_,
                    from_user=schemas.User(
                        id=user.id,
                        username=user.username,
                        first_name=user.first_name,
                        last_name=user.last_name,
                        session_id=session_id,
                    ),
                    chat_id=message.get("chat_id"),
                    chat_type=chat_type,
                    message=message_model,
                    user_sessions_action=message.get("user_sessions_action"),
                    chat_action=chat_action,
                )
                print(f"res ws_message: {ws_message}")


                # send message in ws manager
                async with db_session() as db_session_:
                    sent = await ws_manager.handle_sender_message(
                        user, session_id, ws_message, db_session_, redis
                    )

            # failed to set or validate model
            except Exception as ex:
                logger.exception(
                    "failed to validate or set ws message model for user: %s, session_id: %s, ex: %s",
                    user.id, session_id, ex
                )

    except WebSocketDisconnect as ex:
        logger.info(
            "removing ws connection for user_id: %s session_id: %s on ws disconnect", 
            user.id, session_id
        )

        await remove_user_ws_connection(user.id, session_id, redis)
        await ws_manager.remove_connection(user.id, session_id)

        # remove opened user session chats
        await remove_user_session_opened_chat(user.id, session_id, redis)
    
    except Exception as ex:
        logger.info(
            "removing ws connection for user_id: %s session_id: %s on ex: %s", 
            user.id, session_id, ex
        )
        await remove_user_ws_connection(user.id, session_id, redis)
        await ws_manager.remove_connection(user.id, session_id)

        # remove opened user session chats
        await remove_user_session_opened_chat(user.id, session_id, redis)


# sending file in chat
def validate_chat_file_message(data_str: str) -> schemas.ReceivedChatMessage:
    # try to validate text
    try:
        print(f"data_str: {data_str}")
        model = schemas.ReceivedChatMessage.model_validate_json(
            data_str, extra="forbid"
        ) 
        return model
    except ValidationError as ex:
        print(ex)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid message data")


# * files posting
async def upload_chat_file(
    chat_id: int, chat_type: ChatType, request: Request, user_id: int,
    filename: str
) -> schemas.ReceivedChatMessage | None:
    body_validator = MaxBodySizeValidator(settings.chatting.max_request_body_size)
    try:
        # get file id
        file_id = get_chat_file_id()
        # get and set file data
        filename = Path(unquote(filename))
        if chat_type == ChatType.PRIVATE: 
            dir = settings.chatting.save_private_chats_files_path
        elif chat_type == ChatType.GROUP:
            dir = settings.chatting.save_groups_chats_files_path

        filepath = dir / f"{chat_id}-{user_id}-{file_id}-{filename.name}"

        # set file validations
        validator = MaxSizeValidator(settings.chatting.max_file_size)
        file_ = FileTarget(filepath, validator=validator)
        data = ValueTarget()
        parser = StreamingFormDataParser(headers=request.headers)
        parser.register('data', data)
        parser.register('file', file_)

        # data inside request streaming
        data_json = None
        message_model = None

        # read and write file chunks with stream
        seen = False
        async for chunk in request.stream():
            body_validator(chunk)
            parser.data_received(chunk)

            if not seen and data.value:
                # set decoded json data
                data_json = data.value.decode()

                # get and validate message model
                if data_json:
                    message_model = validate_chat_file_message(data_json)
                    # set file data in message model
                    message_model.file_id = str(file_id)
                    message_model.file_name = filename.name

                # data is not empty, don't check again
                seen = True

    except ClientDisconnect:
        logger.info("post private chat file client disconnect: %s", user_id)
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, 
            detail=f'Maximum request body size limit ({settings.chatting.max_file_size} bytes) exceeded')
    # except Exception as ex:
    #     raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, 
    #         detail='There was an error uploading the file') 
    if not file_.multipart_filename:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail='File is missing')

    return message_model

@router.post("/private/file/{chat_id}")
async def post_private_chat_file(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    request: Request,

    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):

    print(f"headers: {request.headers}")
    session_id = payload["session_id"]

    # get and check file name in headers
    filename = request.headers.get('filename')
    if not filename:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, 
            detail='Filename header is missing')

    # get and check user chat
    chat = await db.get_private_chat(db_session, chat_id, user.id)
    # no chat
    if chat is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail=f"Can't send file to chat {chat_id}"
        )

    # validate and upload file
    message_model = await upload_chat_file(chat_id, ChatType.PRIVATE, request, user.id, filename)
    
    # send message to sender and receiver in ws
    ws_message = schemas.WSMessage(
        type=WSMessageType.SEND,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            session_id=session_id,
        ),
        chat_id=chat_id,
        chat_type=ChatType.PRIVATE,
        message=message_model,
    )
    print("ws_message model:", ws_message)

    # send message in ws manager
    sent = await ws_manager.handle_sender_message(
        user, session_id, ws_message, db_session, redis
    )

    return {"message": f"Successfuly uploaded {filename}"}

    # filename = request.headers['filename']
    # filename = unquote(filename)
    # filepath = settings.chatting.save_files_path / os.path.join('./', os.path.basename(filename))
    # print(filename, filepath)
    # chunks_count = 0
    # async with aiofiles.open(filepath, 'wb') as f:
    #     async for chunk in request.stream():
    #         await f.write(chunk)
    #         chunks_count += 1

    # print(chunks_count)

    # # session_id = payload["session_id"]

    # # # get user chat
    # # chat = await db.get_private_chat(db_session, chat_id, user.id)

    # # # no chat
    # # if chat is None:
    # #     raise HTTPException(
    # #         status.HTTP_403_FORBIDDEN,
    # #         detail=f"Can't send file to chat {chat_id}"
    # #     )


@router.post("/groups/file/{chat_id}")
async def post_group_chat_file(
    chat_id: int,
    db_session: db_session_dependency,
    redis: redis_dependency,
    request: Request,

    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    print(f"headers: {request.headers}")
    session_id = payload["session_id"]

    # get and check file name in headers
    filename = request.headers.get('filename')
    if not filename:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, 
            detail='Filename header is missing')

    # get group membership
    member = await db.get_group_chat_member(
        db_session, chat_id, user.id
    )
    # not member
    if member is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Not a member"
        )

    # validate and upload file
    message_model = await upload_chat_file(chat_id, ChatType.GROUP, request, user.id, filename)
    
    # send message to sender and receiver in ws
    ws_message = schemas.WSMessage(
        type=WSMessageType.SEND,
        from_user=schemas.User(
            id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            session_id=session_id,
        ),
        chat_id=chat_id,
        chat_type=ChatType.GROUP,
        message=message_model,
    )
    print("ws_message model:", ws_message)

    # send message in ws manager
    sent = await ws_manager.handle_sender_message(
        user, session_id, ws_message, db_session, redis
    )

    return {"message": f"Successfuly uploaded {filename}"}

# * files getting
async def stream_file(file_path: str):
    async with aiofiles.open(file_path, "rb") as file:
        async for chunk in file:
            yield chunk

# @router.get("/private/file/{chat_id}/{message_id}/{file_id}")
@router.get("/private/file/{chat_id}/{file_id}")
async def get_private_chat_file(
    chat_id: int, #message_id: int, 
    # file_id: str,
    file_id: pydantic_UUID7,
    db_session: db_session_dependency,
    redis: redis_dependency,
    request: Request,
    # data: str = Form(...)
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    print(f"chat_id: {chat_id}, file_id: {file_id}")
    # get and check user chat
    chat = await db.get_private_chat(db_session, chat_id, user.id)
    # no chat
    if chat is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail=f"Can't get file from chat {chat_id}"
        )

    # get message by id and file id
    message = await db.get_private_chat_message_with_file(
        db_session, chat_id, #message_id, 
        file_id
    )
    if message is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, 
            f"Can't get file by chat_id: {chat_id}, file_id: {file_id}" 
            # f"Can't get file by chat_id: {chat_id}, message_id: {message_id}, file_id: {file_id}" 
        )    

    # get and check file exists by path
    if not os.path.exists(message.file_path):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, 
            f"File is not found" 
        )    
    
    # file_path = "uploads\\chats\\убарітос.png"

    # headers = {
    #     'Content-Disposition': 'attachment; filename="убарітос.png"'
    #     # "filename": "убарітос.png".encode("Latin-1").decode("utf-8")
    #     # "filename": "filename.png"
    # }

    # return file stream
    return StreamingResponse(
        stream_file(message.file_path), 
        # headers=headers, 
        media_type="application/octet-stream"
    )

@router.get("/groups/file/{chat_id}/{file_id}")
async def get_group_chat_file(
    chat_id: int, #message_id: int, 
    # file_id: str,
    file_id: pydantic_UUID7,
    db_session: db_session_dependency,
    redis: redis_dependency,
    request: Request,
    # data: str = Form(...)
    user: User = Depends(get_current_user_from_access_token()),
    payload: dict = Depends(get_current_user_token_payload),
):
    # get group membership
    member = await db.get_group_chat_member(
        db_session, chat_id, user.id
    )
    # not member
    if member is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Not a member"
        )

    # get message by id and file id
    message = await db.get_group_chat_message_with_file(
        db_session, chat_id, #message_id, 
        file_id
    )
    if message is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, 
            f"Can't get file by chat_id: {chat_id}, file_id: {file_id}" 
            # f"Can't get file by chat_id: {chat_id}, message_id: {message_id}, file_id: {file_id}" 
        )    

    # get and check file exists by path
    if not os.path.exists(message.file_path):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, 
            f"File is not found" 
        )    
    
    # file_path = "uploads\\chats\\убарітос.png"

    # headers = {
    #     'Content-Disposition': 'attachment; filename="убарітос.png"'
    #     # "filename": "убарітос.png".encode("Latin-1").decode("utf-8")
    #     # "filename": "filename.png"
    # }

    # return file stream
    return StreamingResponse(
        stream_file(message.file_path), 
        # headers=headers, 
        media_type="application/octet-stream"
    )