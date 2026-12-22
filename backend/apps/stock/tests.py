from apps.stock.services import channel_quantity


def test_channel_quantity_never_negative():
    assert channel_quantity(3, buffer=5) == 0


def test_channel_quantity_buffer_and_max():
    assert channel_quantity(20, buffer=2, max_shown=10) == 10
    assert channel_quantity(20, buffer=2) == 18
