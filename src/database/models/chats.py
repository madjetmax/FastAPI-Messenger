from typing import Any
import uuid
import uuid_utils
from datetime import datetime, UTC
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import (
    BigInteger, String, Text,
    Integer, SmallInteger,
    Enum, Boolean, UUID,
    ForeignKey, DateTime, UniqueConstraint,
    PrimaryKeyConstraint,
    func
)
from sqlalchemy.dialects.postgresql import JSONB

from sqlalchemy.orm import (
    mapped_column, Mapped,
    relationship
)
from src.database.models.base import Base, get_now
from src.database.models.associations import GroupChatMember

from src.utils.enums import ChatType
from src.config import settings

# * private
class PrivateChat(Base):
    __tablename__ = "private_chats"
    __table_args__ = (
        UniqueConstraint(
            "user1_id", 
            "user2_id", 
            name="unique_private_chat"
        ),
    )
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # user_1
    user1_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    user1: Mapped["User"] = relationship(back_populates="private_chats_", foreign_keys=user1_id) # type: ignore

    # user_2
    user2_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    user2: Mapped["User"] = relationship(back_populates="private_chats_", foreign_keys=user2_id) # type: ignore

    # messages data
    messages: Mapped[list["PrivateChatMessage"]] = relationship( # type: ignore
        back_populates="chat", 
        foreign_keys="PrivateChatMessage.chat_id",
    )
    last_message_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_message: Mapped["PrivateChatMessage"] = relationship( # type: ignore
        foreign_keys=last_message_id,
        primaryjoin="and_(PrivateChatMessage.chat_id==PrivateChat.id, PrivateChatMessage.id==PrivateChat.last_message_id)",
    ) 
    last_message_sender_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    unread_messages_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )

    last_event_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=get_now, nullable=False
    )
    
    def __repr__(self):
        cls = self.__class__.__name__
        # return f"{cls}(id={self.id}, user1_id={self.user1_id}, user1={self.user1}, user2_id={self.user2_id}, user2={self.user2})"
        return f"{cls}(id={self.id}, user1_id={self.user1_id}, user2_id={self.user2_id}, last_message_id={self.last_message_id})"

class PrivateChatMessage(Base):
    __tablename__ = "private_chat_messages"
    __table_args__ = (
        UniqueConstraint(
            "id", "chat_id", 
            name="unique_private_chat_message"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # chat
    chat_id: Mapped[int] = mapped_column(ForeignKey("private_chats.id", ondelete="CASCADE"), nullable=False, primary_key=True)
    chat: Mapped["PrivateChat"] = relationship(back_populates="messages", foreign_keys=chat_id) # type: ignore

    # sender 
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    sender_session_id: Mapped[uuid.UUID] = mapped_column(UUID, nullable=False)

    sender: Mapped["User"] = relationship(foreign_keys=sender_id) # type: ignore

    # text
    sender_text: Mapped[dict[str, tuple] | None] = mapped_column(JSONB, nullable=True)
    receiver_text: Mapped[dict[str, tuple] | None] = mapped_column(JSONB, nullable=True)

    # file data
    sender_file_key: Mapped[dict[str, tuple] | None] = mapped_column(JSONB, nullable=True)
    receiver_file_key: Mapped[dict[str, tuple] | None] = mapped_column(JSONB, nullable=True)

    file_id: Mapped[uuid.UUID | None] = mapped_column(UUID, unique=True, nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(250), nullable=True)

    file_image_w: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    file_image_h: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)

    # statuses
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    def __repr__(self):
        cls = self.__class__.__name__
        
        return f"{cls}(id={self.id}, chat_id={self.chat_id}, sender_id={self.sender_id})"

    @property
    def file_path(self) -> str | None:
        # no message file
        if self.file_id is None:
            return None
        # based on chat, sender and file data
        return settings.chatting.save_private_chats_files_path / f"{self.chat_id}-{self.sender_id}-{self.file_id}-{self.file_name}"

# * groups
class GroupChat(Base):
    __tablename__ = "group_chats"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(
        String(settings.chatting.group_name_max_len), nullable=True
    )

    # creator
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    creator_session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users_sessions.id", ondelete="SET NULL"), nullable=True)
    
    creator: Mapped["User"] = relationship(foreign_keys=creator_id) # type: ignore

    # members
    # members: Mapped[list["GroupChatMember"]] = relationship(
    #     # secondary=GroupChatMember,
    #     # back_populates="group",
    #     # foreign_keys="GroupChatMember.group_id",
    #     primaryjoin=GroupChatMember.group_id==id
    # )
    # members: Mapped[list["User"]] = relationship( # type: ignore
    #     secondary="group_chats_members",
    #     back_populates="group_chats",
    #     # primaryjoin=GroupChatMember.group_id==id
    # )
    # members: Mapped[list["GroupChatMember"]] = relationship( # type: ignore
    #     back_populates="group"
    # )

    members: Mapped[list["User"]] = relationship( # type: ignore
        secondary="group_chats_members",
        # back_populates="group_chats",
        primaryjoin=GroupChatMember.group_id==id,
        secondaryjoin="GroupChatMember.user_id==User.id",
        viewonly=True
    )
    members_count: Mapped[int] = mapped_column(Integer, nullable=False)

    # messages data
    messages: Mapped[list["GroupChatMessage"]] = relationship( # type: ignore
        back_populates="chat", 
        foreign_keys="GroupChatMessage.chat_id",
    )
    messages_read: Mapped[bool | None] = mapped_column(Boolean, default=True, nullable=True)
    last_message_id: Mapped[int | None] = mapped_column(Integer, default=0, nullable=True)
    last_message: Mapped["GroupChatMessage"] = relationship( # type: ignore
        foreign_keys=last_message_id,
        primaryjoin="and_(GroupChatMessage.chat_id==GroupChat.id, GroupChatMessage.id==GroupChat.last_message_id)",
    ) 
    last_message_sender_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    last_event_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=get_now, nullable=False
    )

    def __repr__(self):
        cls = self.__class__.__name__
        return f"{cls}(id={self.id}, creator_id={self.creator_id})"

class GroupChatMessage(Base):
    __tablename__ = "group_chat_messages"
    __table_args__ = (
        UniqueConstraint(
            "id", "chat_id", 
            name="unique_group_chat_message"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # chat
    chat_id: Mapped[int] = mapped_column(ForeignKey("group_chats.id", ondelete="CASCADE"), nullable=False, primary_key=True)
    chat: Mapped["GroupChat"] = relationship(back_populates="messages", foreign_keys=chat_id) # type: ignore

    # sender 
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    sender_session_id: Mapped[uuid.UUID] = mapped_column(UUID, nullable=False)

    sender: Mapped["User"] = relationship(foreign_keys=sender_id) # type: ignore

    # text
    text: Mapped[tuple | None] = mapped_column(JSONB, nullable=True)

    # file data
    file_key: Mapped[tuple | None] = mapped_column(JSONB, nullable=True)

    file_id: Mapped[uuid.UUID | None] = mapped_column(UUID, unique=True, nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(250), nullable=True)

    file_image_w: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    file_image_h: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)

    # members actions
    member_joined: Mapped[bool | None] = mapped_column(Boolean, default=False, nullable=True)
    member_action_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    member_action_user: Mapped["User"] = relationship(foreign_keys=member_action_user_id) # type: ignore

    # statuses
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    def __repr__(self):
        cls = self.__class__.__name__
        
        return f"{cls}(id={self.id}, chat_id={self.chat_id}, sender_id={self.sender_id})"

    @property
    def file_path(self) -> str | None:
        # no message file
        if self.file_id is None:
            return None
        # based on chat, sender and file data
        return settings.chatting.save_groups_chats_files_path / f"{self.chat_id}-{self.sender_id}-{self.file_id}-{self.file_name}"

    @property
    def joined_member(self) -> Any | None: 
        # no member action or member left
        if not self.member_action_user_id or not self.member_joined:
            return None

        return self.member_action_user

    @property
    def left_member(self) -> Any | None: 
        # no member action or member joined = True
        if not self.member_action_user_id or self.member_joined:
            return None

        return self.member_action_user

    