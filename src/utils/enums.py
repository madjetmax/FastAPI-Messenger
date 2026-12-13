from enum import Enum


class UserStatus(str, Enum):
    USER = "user"
    ADMIN = "admin"
    DELETED = "deleted"

class ChatType(str, Enum):
    PRIVATE = "private"
    GROUP = "group"

class ChatAction(str, Enum):
    DELETE = "delete"
    MESSAGES_READ = "messages_read"
    MESSAGE_DELETE = "message_delete"
    TYPING = "typing"
    NEW_GROUP = "new_group"
    NEW_GROUP_MEMBERS = "new_group_members"
    REMOVE_GROUP_MEMBERS = "remove_group_members"

class UserSessionsAction(str, Enum):
    SESSION_ACTIVATION_REQUEST = "session_activation_request"
    NEW_SESSION = "new_session"
    REMOVE_SESSION = "remove_session"

# websocket
class WSMessageType(str, Enum):
    SEND = "send"
    CHAT = "chat"
    USER_SESSIONS = "user_sessions"
    CLOSE_CONNECTION = "close_connection"
    SET_CONNECTION_NOT_REQUSTED = "set_connection_not_requested"

class WSRedisPubSubMessageType(str, Enum):
    SUBSCRIBE = "subscribe"
    MESSAGE = "message"
    UNSUBSCRIBE = "unsubscribe"