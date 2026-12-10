"""`Principal`: the only source of the owner context (SR-01, ARCHITECTURE 7.8)."""

import copy
import pickle
from uuid import uuid7

import pytest

from kanakku.platform.security import principal as principal_module
from kanakku.platform.security.principal import Principal
from tests.factories.principals import principal_for_tests


def test_principal_cannot_be_built_directly():
    with pytest.raises(TypeError):
        Principal(owner_id=uuid7(), session_id=None, kind="session", _mint=object())


def test_principal_cannot_be_built_without_the_mint():
    with pytest.raises(TypeError):
        Principal(owner_id=uuid7(), session_id=None, kind="session")  # type: ignore[call-arg]


def test_principal_from_session_carries_owner_and_session():
    owner_id, session_id = uuid7(), uuid7()
    p = Principal._from_session(owner_id=owner_id, session_id=session_id)
    assert (p.owner_id, p.session_id, p.kind) == (owner_id, session_id, "session")


def test_principal_for_tests_fills_a_missing_session_id():
    owner_id = uuid7()
    p = principal_for_tests(owner_id)
    q = principal_for_tests(owner_id)
    assert p.owner_id == q.owner_id == owner_id
    assert p.session_id is not None
    assert q.session_id is not None
    assert p.session_id != q.session_id
    assert p.kind == "session"


def test_principal_for_tests_keeps_a_given_session_id():
    session_id = uuid7()
    assert principal_for_tests(uuid7(), session_id).session_id == session_id


def test_principal_is_immutable():
    p = principal_for_tests(uuid7())
    with pytest.raises(AttributeError):
        p.owner_id = uuid7()
    with pytest.raises(AttributeError):
        p.kind = "job"
    with pytest.raises(AttributeError):
        del p.session_id
    with pytest.raises(AttributeError):
        p.extra = 1


@pytest.mark.parametrize(
    ("owner_id", "session_id"),
    [
        (str(uuid7()), uuid7()),
        (uuid7().bytes, uuid7()),
        (uuid7(), str(uuid7())),
        (uuid7(), None),
    ],
    ids=["owner_str", "owner_bytes", "session_str", "session_none"],
)
def test_principal_from_session_rejects_values_that_are_not_uuids(owner_id, session_id):
    with pytest.raises(TypeError):
        Principal._from_session(owner_id=owner_id, session_id=session_id)


def test_principal_rejects_an_unknown_kind():
    with pytest.raises(ValueError, match="kind"):
        Principal(
            owner_id=uuid7(),
            session_id=None,
            kind="admin",  # type: ignore[arg-type]
            _mint=principal_module._MINT,
        )


def test_principal_cannot_be_subclassed():
    with pytest.raises(TypeError):

        class Impostor(Principal):  # type: ignore[misc]
            pass


def test_principal_repr_hides_the_ids():
    owner_id, session_id = uuid7(), uuid7()
    p = principal_for_tests(owner_id, session_id)
    for text in (repr(p), str(p), f"{p}"):
        assert str(owner_id) not in text
        assert owner_id.hex not in text
        assert str(session_id) not in text
        assert session_id.hex not in text
    assert repr(p) == "Principal(kind='session')"


def test_principal_cannot_be_pickled():
    p = principal_for_tests(uuid7())
    with pytest.raises(TypeError):
        pickle.dumps(p)


def test_principal_copies_are_the_same_object():
    p = principal_for_tests(uuid7())
    assert copy.copy(p) is p
    assert copy.deepcopy(p) is p
    assert copy.deepcopy({"p": p})["p"] is p


def test_principals_compare_by_value():
    owner_id, session_id = uuid7(), uuid7()
    p = principal_for_tests(owner_id, session_id)
    same = principal_for_tests(owner_id, session_id)
    assert p == same
    assert hash(p) == hash(same)
    assert p != principal_for_tests(owner_id)
    assert p != principal_for_tests(uuid7(), session_id)
    assert p != owner_id
