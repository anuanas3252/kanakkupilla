from kanakku.modules.identity import queries
from kanakku.modules.identity.public import queries as public_queries


def test_the_public_queries_are_the_modules_queries():
    # `public/queries.py` only re-exports: the same objects, and nothing else.
    assert public_queries.__all__ == ["current_session", "list_sessions"]
    assert public_queries.current_session is queries.current_session
    assert public_queries.list_sessions is queries.list_sessions
