from credits_service.shared_kernel.domain.base import Entity


class Sample(Entity):
    id: int
    label: str

    @property
    def identity(self) -> int:
        return self.id


class Other(Sample):
    pass


def test_entities_compare_and_hash_by_identity() -> None:
    first = Sample(id=1, label="initial")
    updated = Sample(id=1, label="changed")
    assert first == updated
    assert hash(first) == hash(updated)
    assert first != Sample(id=2, label="initial")
    assert first != Other(id=1, label="initial")
    assert first != 1
