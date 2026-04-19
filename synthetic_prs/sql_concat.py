def build_query(user_id: str) -> str:
    query = "SELECT * FROM users WHERE id = '" + user_id + "'"
    return query