from honeyloop.keys import Controller


def test_only_held_walking_keys_repeat():
    c, sent = Controller(), []
    c._key = lambda name, up: sent.append((name, up))
    c.hold({"w", "a", "space"})
    sent.clear()
    c.repeat()
    assert sorted(sent) == [("a", False), ("w", False)]
    c.hold(set())
    sent.clear()
    c.repeat()
    assert not sent
