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


def test_unowned_item_does_not_borrow_a_similar_items_count(path_config):
    shared = {
        "rarity": "N",
        "icon": "icon",
        "category": "Material",
        "sub_category": None,
        "tags": [],
    }
    items = [
        {"id": 4000, "name": "Beginner Tech Notes (Hyakkiyako)"} | shared,
        {"id": 4003, "name": "Superior Tech Notes (Hyakkiyako)"} | shared,
    ]
    path_config.items_data.write_text(json.dumps(items))
    path_config.scanned_counts.write_text(
        json.dumps({"Beginner Tech Notes (Hyakkiyako)": 9})
    )

    processor = ItemProcessor()
    processor.process()

    result = json.loads(processor.output_file.read_text())
    assert result == {"4000": 9, "4003": 0}
