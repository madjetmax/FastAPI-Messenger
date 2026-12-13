from uuid import UUID
import uuid_utils

def get_chat_file_id() -> UUID:
    return uuid_utils.uuid7()
    # return ''.join(
    #     random.choice(settings.auth.user_uuid_codes_alphabet) 
    #     for _ in range(length)
    # )