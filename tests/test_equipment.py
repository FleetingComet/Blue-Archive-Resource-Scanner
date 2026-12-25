import json

from src.utils.data.processors.equipment import EquipmentProcessor


def test_equipment_processing(path_config):
    # Setup test data
    equipment_data = [
        {
            "id": 1,
            "category": "WeaponExpGrowthA",
            "rarity": "SR",
            "tier": 3,
            "icon": "icon_weaponexpgrowtha_2",
            "name": "Growth Stone A",
        }
    ]

    owned_data = {"Growth Stone": 5, "Groeth Stone A": 3}  # Intentional typo

    # Write test files
    with open(path_config.equipment_data, "w") as f:
        json.dump(equipment_data, f)

    with open(path_config.scanned_counts, "w") as f:
        json.dump(owned_data, f)

    processor = EquipmentProcessor()
    processor.process()

    # Verify output
    with open(processor.output_file) as f:
        result = json.load(f)

    assert "WeaponExpGrowthA" in result
    assert result["WeaponExpGrowthA"]["3"] == 3  # Should match with typo via rapidfuzz


def test_one_scanned_count_is_not_shared_between_blueprints(path_config):
    general = {"id": 1, "name": "General Gloves Blueprint", "tier": 0}
    super_ = {"id": 2, "name": "Super Gloves Blueprint", "tier": 10}
    shared = {"category": "Gloves", "rarity": "N", "icon": "icon"}
    rows = [super_ | shared, general | shared]  # the unowned one asks first
    path_config.equipment_data.write_text(json.dumps(rows))
    path_config.scanned_counts.write_text(
        json.dumps({"General Gloves Blueprint": 1071})
    )
    processor = EquipmentProcessor()
    processor.process()
    result = json.loads(processor.output_file.read_text())
    assert result["Gloves"] == {"0": 1071, "10": 0}


def test_duplicate_equipment_name_count_goes_to_first_row_only(path_config):
    shared = {
        "category": "Gloves",
        "rarity": "N",
        "icon": "icon",
        "name": "Same Blueprint",
    }
    rows = [
        {"id": 1, "tier": 0} | shared,
        {"id": 2, "tier": 10} | shared,
    ]
    path_config.equipment_data.write_text(json.dumps(rows))
    path_config.scanned_counts.write_text(json.dumps({"Same Blueprint": 7}))
    processor = EquipmentProcessor()
    processor.process()
    result = json.loads(processor.output_file.read_text())
    assert result["Gloves"] == {"0": 7, "10": 0}
