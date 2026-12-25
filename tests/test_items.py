import json

from src.utils.data.processors.item import ItemProcessor


def test_item_matching(path_config):
    items_data = [
        {
            "id": 120,
            "name": "Wolfsegg Iron Ore",
            "rarity": "N",
            "icon": "icon_120",
            "category": "Material",
            "sub_category": None,
            "tags": [],
        },
        {
            "id": 121,
            "name": "Wolfsegg Steel",
            "rarity": "N",
            "icon": "icon_121",
            "category": "Material",
            "sub_category": None,
            "tags": [],
        },
        {
            "id": 122,
            "name": "Low-Purity Wolfsegg Steel",
            "rarity": "R",
            "icon": "icon_122",
            "category": "Material",
            "sub_category": None,
            "tags": [],
        },
        {
            "id": 123,
            "name": "High-Purity Wolfsegg Steel",
            "rarity": "SR",
            "icon": "icon_123",
            "category": "Material",
            "sub_category": None,
            "tags": [],
        },
    ]
    owned_data = {"High Purity Wolfegg Steel": 2}

    # Write test files
    with open(path_config.items_data, "w") as f:
        json.dump(items_data, f)

    with open(path_config.scanned_counts, "w") as f:
        json.dump(owned_data, f)

    processor = ItemProcessor()
    processor.process()

    # Verify output
    with open(processor.output_file) as f:
        result = json.load(f)

    assert result["123"] == 2  # Should match via rapidfuzz


def _process(path_config, names: dict[int, str], owned: dict[str, int]) -> dict:
    shared = {
        "rarity": "N",
        "icon": "icon",
        "category": "Material",
        "sub_category": None,
        "tags": [],
    }
    rows = [{"id": item_id, "name": name} | shared for item_id, name in names.items()]
    path_config.items_data.write_text(json.dumps(rows))
    path_config.scanned_counts.write_text(json.dumps(owned))
    processor = ItemProcessor()
    processor.process()
    return json.loads(processor.output_file.read_text())


def test_unowned_item_does_not_borrow_a_similar_items_count(path_config):
    names = {
        4000: "Beginner Tech Notes (Hyakkiyako)",
        4003: "Superior Tech Notes (Hyakkiyako)",
    }
    result = _process(path_config, names, {"Beginner Tech Notes (Hyakkiyako)": 9})
    assert result == {"4000": 9, "4003": 0}


def test_credit_card_shards_count_goes_to_the_ordinary_id(path_config):
    names = {200001: "Credit Card Shards", 200003: "Credit Card Shards"}
    result = _process(path_config, names, {"Credit Card Shards": 12})
    assert result == {"200001": 0, "200003": 12}


def test_closest_spelling_wins_and_the_loser_stays_unmatched(path_config):
    names = {122: "Low-Purity Wolfsegg Steel", 123: "High-Purity Wolfsegg Steel"}
    # Both are closest to 123. The worse spelling comes first, and it is also
    # close enough to 122, but it must not fall back to it.
    owned = {"Hgh-Purty Wolfsegg Steel": 5, "High-Purity Wolfsegg Stel": 2}
    result = _process(path_config, names, owned)
    assert result == {"122": 0, "123": 2}
