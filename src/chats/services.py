import asyncio
from datetime import datetime, timedelta
from redis.asyncio import Redis

from src.config import settings
from src.utils.enums import ChatType
from src import redis_client
from src.redis_client.lua_scripts import ADD_USER_WS_CONNECTION



# setting user ws connections
async def add_user_ws_connection(
    user_id: int, session_id: str, session_is_requested: bool, redis: Redis
) -> bool:
    # get in hash table by user_id and session id
    key = f"user_ws_connections:{user_id}"

    # execute lua script to add user ws connection
    result = await redis.eval(
        ADD_USER_WS_CONNECTION,
        1,
        key,
        session_id,
        int(session_is_requested),
    )

    return bool(result)

    # connection = await redis.hget(key, session_id)

    # # connection already set
    # if connection is not None:
    #     return False

    # await redis.hset(
    #     key, key=session_id, value=str(int(session_is_requested)) 
    # )
    # return True

# removing user ws connection
async def remove_user_ws_connection(
    user_id: int, session_id: str, redis: Redis
) -> bool:
    # delete from hash table by user_id
    key = f"user_ws_connections:{user_id}"
    deleted = await redis.hdel(
        key, session_id
    )

    return deleted > 0

async def remove_all_users_ws_connections(
    redis: Redis
):
    CHUNK_SIZE = 5000

    # set keys pattern 
    pattern = "user_ws_connections:*"

    async with redis.pipeline(transaction=True) as pipe:
        cursor = '0'
        while cursor != 0:
            cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=CHUNK_SIZE)
            print(keys)
            if keys:
                await pipe.delete(*keys)

        # execute pipe deletion
        print(await pipe.execute())

    # for key in redis.scan
    # # remove by key teplate
    # res = await redis.delete("user_ws_connections:*")
    # print(res)

# user private chats user2
async def add_user_private_chat_user2(
    user_id: int, private_chats_user2: list[int], redis: Redis
):
    # add to set by user_id
    key = f"private_chats_user2:{user_id}"
    await redis.sadd(key, *private_chats_user2)

    # set expire for private_chats_user2 set
    await redis.expire(
        key, settings.chatting.private_chats_user2_ttl,
        # set only for the first time
        nx=True
    )

async def get_user_private_chats_user2(user_id: int, redis: Redis) -> set[int] | None:
    # get set by user_id
    key = f"private_chats_user2:{user_id}"
    private_chats_user2 = await redis.smembers(key)
    return (
        set(map(int, private_chats_user2)) 
        if private_chats_user2 else None
    )


async def get_user_private_chat_user2(user_id: int, chat_id: int, redis: Redis) -> int | None:
    # get in hash table by user_id
    key = f"user_private_chats_users2:{user_id}"
    user2_id = await redis.hget(
        key, str(chat_id) 
    )

    return int(user2_id) if user2_id is not None else None

    # private_chats_user2 = await redis.smembers(key)
    # return (
    #     set(map(int, private_chats_user2)) 
    #     if private_chats_user2 else None
    # )


async def set_user_private_chat_user2(user_id: int, chat_id: int, user2_id: int, redis: Redis):
    # set in hash table by user_id
    key = f"user_private_chats_users2:{user_id}"
    await redis.hset(
        key, key=str(chat_id), value=str(user2_id) 
    )

async def add_user_session_opened_chat(user_id: int, session_id: str, chat_type: ChatType, chat_id: int, redis: Redis):
    # set in hash table by user_id and session id
    key = f"user_opened_chats:{user_id}"
    await redis.hset(
        key, key=str(session_id), value=f"{chat_type.value}:{chat_id}"
    )

async def get_user_session_opened_chat(user_id: int, session_id: str,  redis: Redis) -> tuple[ChatType, int] | None:
    # get in hash table by user_id and session id
    key = f"user_opened_chats:{user_id}"
    res = await redis.hget(key, str(session_id))

    return res.split(":") if res else None

async def get_user_sessions_opened_chats(user_id: int, redis: Redis) -> set[tuple[ChatType, int]]:
    def get_opened_chat(chat: str):
        splited = chat.split(":")
        return splited[0], int(splited[1])
    
    # get in hash table by user_id
    key = f"user_opened_chats:{user_id}"
    res = await redis.hgetall(key)
    return set(map(get_opened_chat, res.values()))

async def remove_user_session_opened_chat(user_id: int, session_id: str, redis: Redis):
    # remove in hash table by user_id and session id
    key = f"user_opened_chats:{user_id}"
    await redis.hdel(key, str(session_id))

async def get_offline_group_members(users_ids: list[int], chat_id: int, redis: Redis) -> set[int]:
    async with redis.pipeline(transaction=True) as pipe:
        # loop and get users opened chats
        for user_id in users_ids:
            key = f"user_opened_chats:{user_id}"
            await pipe.hgetall(key)

        # excecute all with pipline
        res = await pipe.execute() 

    print(res)

    offline_members = set()

    # loop all users 
    for user_id, opened_chats in zip(users_ids, res):
        opened_chats: dict[str, str]
        # loop session opened chats
        for chat in opened_chats.values():
            chat_type, chat_id_ = chat.split(":")
            # has opened chat
            if int(chat_id_) == chat_id and chat_type == ChatType.GROUP:
                break

        # add member to offline
        else:
            offline_members.add(user_id)

    return offline_members

async def tests():
    redis = redis_client.client

    # added = await add_user_ws_connection(1, "sess1", True, redis)
    # print(added)
    # added = await add_user_ws_connection(1, "sess1", True, redis)
    # print(added)

    # removed = await remove_user_ws_connection(1, "sess1", redis)
    # print(removed)
    # removed = await remove_user_ws_connection(1, "sess1", redis)
    # print(removed)
    # added = await add_user_ws_connection(1, "sess1", True, redis)
    # print(added)

    # # set users ws connections
    # await set_user_ws_connection(1, "sess1", True, redis)
    # await set_user_ws_connection(1, "sess2", False, redis)
    # # print(await redis.delete("user_ws_connections:1"))
    # print(await redis.hgetall("user_ws_connections:1"))
    # await set_user_ws_connection(2, "sess1", False, redis)
    # await set_user_ws_connection(2, "sess2", False, redis)

    # print(await redis.hgetall("user_ws_connections:1"))

    # # open group 
    # await add_user_session_opened_chat(1, "sess2", ChatType.GROUP, 1, redis)
    # await add_user_session_opened_chat(2, "sess1", ChatType.GROUP, 1, redis)
    # await add_user_session_opened_chat(3, "sess0", ChatType.GROUP, 3, redis)
    # await add_user_session_opened_chat(3, "sess1", ChatType.GROUP, 1, redis)
    # await add_user_session_opened_chat(4, "sess-1", ChatType.GROUP, 2, redis)

    # # get opened chat
    # await any_user_has_opened_chat([1, 2, 3, 4, 5], ChatType.GROUP, 1, redis)
    
if __name__ == "__main__":
    asyncio.run(tests())