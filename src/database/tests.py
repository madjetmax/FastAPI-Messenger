import asyncio
from datetime import datetime, UTC
import json
from sqlalchemy import (
    select, update, delete,
    and_, not_, or_, 
    func, union_all, union, text,
    literal, cast
)
from sqlalchemy.orm import (
    selectinload, joinedload,
    aliased
)

from src import database as db
from src.database.engine import session as db_session
from src.database.models.user import User
from src.database.models.chats import GroupChat
from src.database.models.associations import GroupChatMember


async def test_users(session):
    # user = await db.get_user(session, 12, (selectinload(User.sessions),))
    # print(user, user.sessions)
    users = await db.get_users_with_sessions(session, (12, 107))
    print(users)
    # names = await db.get_users_names(session, {12, 104, 107})
    # print(names)

async def test_read_messages(session):
    await db.read_private_chat_messages_before_id(
        session, 133, 235
    )

async def test_group_chats(session):
    # get all group chats
    groups_query = (
        select(GroupChat)
    )

    groups_res = await session.execute(groups_query)

    for group in groups_res.scalars().all():
        group: GroupChat

        creator_session_id = group.creator_session_id

        # get members 
        members_query = (
            select(GroupChatMember)
            .filter_by(group_id=group.id)
        )
        memberss_res = await session.execute(members_query)

        # loop and correctly set members group key
        for member in memberss_res.scalars().all():
            member: GroupChatMember
            print(f"before: {member.group_key}")        

            # correctly parce group key
            group_key = {
                m_s_id: (
                    # set as creator id and session_id
                    group.creator_id, str(creator_session_id) if creator_session_id else None,
                    # encrypted key
                    m_key[0], m_key[1], m_key[2]
                )
                for m_s_id, m_key in member.group_key.items()
            }

            # set in member
            member.group_key = group_key

    # commit changes
    await session.commit()


    # data = await db.get_group_creator_session_public_key(
    #     session, 47
    # )
    # print(data)
    # members_group_keys = {
    #     12: {
    #         "creator_sess1": ["nonce", "ciphertext", 12],
    #     },
    #     107: {
    #         "sess1": ["nonce", "ciphertext", 12],
    #     },
    #     104: {
    #         "sess1": ["nonce", "ciphertext", 12],
    #     },
    # }
    # chat = await db.create_group_chat(
    #     session, 12, "01a13964-b145-7143-a9e2-050f7b927095", members_group_keys,
    # )

    # print(chat)
    # now = datetime.now(UTC) 

    # # remove from group
    # removed = await db.remove_group_members(session, 64, [107, 104, 102], now)
    # print(removed)
    # add members to group
    # added = await db.add_group_members(session, 64, members_group_keys, now)
    # print(added)
    # for mem in added:
    #     print(mem.user)


    # member = await db.get_user(
    #     session, 12, (
    #         # selectinload(User.private_chats_),
    #         selectinload(User.group_chats),
    #     )
    # )

    # print(member)
    # # print(member.private_chats_)
    # print(member.group_chats)

    # print("-----chat----")

    # chat = await db.get_group_chat(session, 61)
    # print(chat)
    # print(chat.id)
    # print(chat.creator_id)
    # print(chat.creator)
    # print(chat.members)

    # # print("---update chat----")


    # await db.add_group_member_session_group_key(
    #     session, chat.id, 12, "sess3", ["nonce", "ciphertext", 12]
    # )

async def test_messages(session):...
    # chat = await db.get_private_chat(session, 133, 12)
    # print(chat)
    # print(chat.messages)
    # # await db.create_private_chat_message(
    # #     session, 2, 1, 12
    # # )
    # chat = await db.get_private_chat(
    #     session, 1
    # )
    # print(chat)
    # print(chat.last_message.created_at)
    # print(chat.messages)

async def main():
    async with db_session() as db_session_:
        # await test_users(db_session_)
        await test_group_chats(db_session_)
        # await test_read_messages(db_session_)
        # await test_messages(db_session_)

if __name__ == "__main__":
    asyncio.run(main())