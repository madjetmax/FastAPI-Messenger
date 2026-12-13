from typing import Annotated, Optional
from datetime import datetime
from pydantic import (
    BaseModel, Field, ConfigDict, UUID7, 
    EmailStr, field_validator,
)

from src.config import settings

from src.utils.enums import ChatType, ChatAction, UserSessionsAction, WSMessageType


TextData = tuple[
    # nonce
    Annotated[str, Field(..., max_length=settings.chatting.max_text_message_nonce_len)],
    # ciphertext
    Annotated[str, Field(..., max_length=settings.chatting.max_text_message_ciphertext_len)],
    # ciphertext len
    Annotated[int, Field(..., gt=0)],
    # original message size
    Annotated[int, Field(..., gt=0, lt=settings.chatting.max_text_message_len)],
]

FileKeyData = tuple[
    # nonce
    Annotated[str, Field(..., max_length=settings.chatting.max_text_message_nonce_len)],
    # ciphertext
    Annotated[str, Field(..., max_length=settings.chatting.max_text_message_ciphertext_len)],
    # ciphertext len
    Annotated[int, Field(..., gt=0)],
]

GroupKeyData = tuple[
    # encrypter id
    Annotated[int, Field(..., gt=0)],    
    # encrypter session id
    str,
    # nonce
    Annotated[str, Field(..., max_length=settings.chatting.max_text_message_nonce_len)],
    # ciphertext
    Annotated[str, Field(..., max_length=settings.chatting.max_text_message_ciphertext_len)],
    # ciphertext len
    Annotated[int, Field(..., gt=0)],    
]

# chat messge from user and in db
class ReceivedChatMessage(BaseModel):
    id: int = 1
    # encrypted texts for sessions
    receiver_text: dict[str, TextData # session id: text list
    ] | None = None

    sender_text: dict[str, TextData # session id: text list
    ] | None = None
    # encrypted file keys for sessions
    receiver_file_key: dict[str, FileKeyData # session id: text list
    ] | None = None

    sender_file_key: dict[str, FileKeyData # session id: text list
    ] | None = None

    # encrypted text with group key
    text: TextData | None = None
    file_key: FileKeyData | None = None

    # file data
    file_id: str | None = None
    file_name: str | None = None

    file_image_w: int | None = Field(default=None, gt=0)
    file_image_h: int | None = Field(default=None, gt=0)

    # text
    @field_validator("receiver_text", "sender_text", "receiver_file_key", "sender_file_key")
    @classmethod
    def text_validator(cls, value: dict | None) -> dict:
        # no text
        if value is None:
            return
        
        # too many texts (> max user sessions count)
        if len(value.keys()) > settings.auth.max_user_sessions_count:
            raise ValueError(
                f"Too many texts, max texts: {settings.auth.max_user_sessions_count}"
            )

        return value

    # file key
    @field_validator("receiver_file_key", "sender_file_key")
    @classmethod
    def file_key_validator(cls, value: dict | None) -> dict:
        # no text
        if value is None:
            return
        
        # too many keys (> max user sessions count)
        if len(value.keys()) > settings.auth.max_user_sessions_count:
            raise ValueError(
                f"Too many file keys, max keys: {settings.auth.max_user_sessions_count}"
            )

        return value

    # # file data
    # @field_validator("file_image_w")
    # @classmethod
    # def file_image_w_validator(cls, value: int | None) -> int:
    #     # no image w
    #     if value is None:
    #         return

    #     # only if image h is set too
    #     if cls.file_image_h is None:
    #         raise ValueError(
    #             f"Invalid file image size, set file_image_h too"
    #         )

    # @field_validator("file_image_h")
    # @classmethod
    # def file_image_h_validator(cls, value: int | None) -> int:
    #     # no image h
    #     if value is None:
    #         return

    #     # only if image w is set too
    #     if cls.file_image_w is None:
    #         raise ValueError(
    #             f"Invalid file image size, set file_image_w too"
    #         )
    
class User(BaseModel):
    id: int
    username: str
    first_name: str
    last_name: str | None
    session_id: str | None = None
    sessions_public_keys: dict[UUID7, bytes] = {}
    sessions_updated_at_seconds: int | None = None

class ChatMessage(BaseModel):
    id: int
    sender: User
    is_read: bool
    date_sent: datetime
    # encrypted texts for sessions
    text: TextData | dict[str, TextData # session id: text list
    ] | None = None

    # file key and file data
    file_key: FileKeyData | dict[str, FileKeyData # session id: file key list
    ] | None = None

    file_id: str | None = None
    file_name: str | None = None

    file_image_w: int | None = None
    file_image_h: int | None = None

    # member action
    joined_member: User | None = None
    left_member: User | None = None

class CreatePrivateChat(BaseModel):
    user_id: int
    message: ReceivedChatMessage


class CreateGroupChat(BaseModel):
    name: str = Field(
        min_length=settings.chatting.group_name_min_len, 
        max_length=settings.chatting.group_name_max_len, 
    )
    members: dict[
        int, dict[str, GroupKeyData]
    ]

    # members
    @field_validator("members")
    @classmethod
    def members_validator(cls, value: dict) -> dict:
        # not enought members
        if len(value) < 2:
            raise ValueError(
                f"Not enought members at least 2 required!"
            )
        return value

class UserChat(BaseModel):
    id: int
    type: ChatType
    caption: str | None = None
    members: list[User]
    members_count: int
    messages: list[ChatMessage] = []
    unread_message_count: int
    last_event_at_seconds: int | None = None
    creator_id: int | None = None

# message from user connection
class WSMessage(BaseModel):
    type: WSMessageType
    from_user: User
    chat_id: int | None = None
    chat_type: ChatType | None = None
    chat_caption: str | None = None
    message: ReceivedChatMessage | None = None
    user_sessions_action: UserSessionsAction | None = None
    chat_action: ChatAction | None = None
    group_members_sessions_keys: dict[
        int, dict[str, GroupKeyData]
    ] | None = None
    group_members: list[User] = []
    data: dict | None = None