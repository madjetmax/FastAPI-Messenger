ADD_USER_WS_CONNECTION = """
local key = KEYS[1]
local session_id = ARGV[1]
local session_is_requested = ARGV[2]

if redis.call('HEXISTS', key, session_id) == 1 then
    return 0
end

redis.call('HSET', key, session_id, session_is_requested)

return 1
"""