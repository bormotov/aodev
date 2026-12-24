import pytest
from aodev_core.catalog_order import CatalogCursorNotFound, name_id_page, natural_name_key


def test_natural_names():
    assert sorted(["Item 10", "apple", "item 2"], key=natural_name_key) == [
        "apple",
        "item 2",
        "Item 10",
    ]
    assert natural_name_key("Straße 002") == natural_name_key("STRASSE 2")
    assert natural_name_key("n" + "9" * 5000) < natural_name_key("n1" + "0" * 5000)
    assert natural_name_key("item 0") == natural_name_key("ITEM 000")
    assert natural_name_key("a-2") < natural_name_key("a2")
    assert natural_name_key("a2") < natural_name_key("a:2")
    assert natural_name_key("a٢") > natural_name_key("a2")


def test_name_cursor_pages():
    entries = [("c", "item 10"), ("b", "item 02"), ("a", "ITEM 2"), ("d", "ITEM 2")]
    first = name_id_page(entries, 1, None)
    assert first.items == ("a",) and first.cursor == "a"
    second = name_id_page(entries, 2, first.cursor)
    assert second.items == ("b", "d") and second.cursor == "d"
    final = name_id_page(entries, 2, second.cursor)
    assert final.items == ("c",) and final.cursor is None
    assert name_id_page(entries, 1, "c").items == ()
    assert name_id_page([], 2, None).cursor is None
    with pytest.raises(CatalogCursorNotFound):
        name_id_page(entries, 2, "missing")
