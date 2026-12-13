from sqlalchemy import (
    Integer, Boolean, UniqueConstraint, ForeignKey
)
from sqlalchemy.orm import (
    Mapped, mapped_column, relationship
)
from sqlalchemy.dialects.postgresql import JSONB

from src.database.models.base import Base


class GroupChatMember(Base):
    __tablename__ = "group_chats_members"
    __table_args__ = (
        UniqueConstraint(
            "user_id", 
            "group_id",
            name="unique_group_chats_members"
        ),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    user: Mapped["User"] = relationship(foreign_keys=[user_id],) # viewonly=True) # type: ignore

    group_id: Mapped[int] = mapped_column(ForeignKey("group_chats.id"), primary_key=True)
    group: Mapped["GroupChat"] = relationship(foreign_keys=[group_id],) # viewonly=True) # type: ignore

    # group key for user sessions
    group_key: Mapped[dict[str, tuple]] = mapped_column(JSONB, nullable=False)

    # messages data
    unread_messages_count: Mapped[int] = mapped_column(Integer, default=0)
    group_is_opened: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    def __repr__(self):
        cls = self.__class__.__name__
        return f"{cls}(user_id={self.user_id}, group_id={self.group_id}, unread_messages_count={self.unread_messages_count}))"

# from src.utils.enums import ChatType

# class ChatMemberAssociation(Base):
#     __tablename__ = "chat_members_association"
#     __table_args__ = (
#         UniqueConstraint(
#             "user1_id", 
#             "chat_id",
#             name="unique_chat_members"
#         ),
#     )

#     user1_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
#     chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id"))
    
#     chat_type: Mapped[ChatType]