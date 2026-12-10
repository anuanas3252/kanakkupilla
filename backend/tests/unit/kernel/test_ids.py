import uuid

from kanakku.kernel.ids import new_id


def test_new_id_is_uuid7_and_time_ordered():
    ids = [new_id() for _ in range(1000)]
    assert all(i.version == 7 for i in ids)
    assert ids == sorted(ids)


def test_new_id_returns_unique_uuid_objects():
    ids = {new_id() for _ in range(1000)}
    assert len(ids) == 1000
    assert all(isinstance(i, uuid.UUID) for i in ids)
