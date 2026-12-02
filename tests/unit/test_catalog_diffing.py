from limbus_auto.catalog.diffing import diffRecords, formatDiff


def test_reports_added_removed_and_changed_fields():
    old = [{"id": "a", "cost": 1}, {"id": "b", "cost": 2}, {"id": "c", "cost": 3}]
    new = [{"id": "a", "cost": 1}, {"id": "b", "cost": 9}, {"id": "d", "cost": 4}]
    d = diffRecords(old, new)
    assert d["added"] == ["d"]
    assert d["removed"] == ["c"]
    assert d["changed"] == [{"id": "b", "fields": ["cost"]}]


def test_identical_data_gives_empty_report():
    d = diffRecords([{"id": "a"}], [{"id": "a"}])
    assert d == {"added": [], "removed": [], "changed": []}


def test_empty_old_means_everything_added():
    assert diffRecords([], [{"id": "x"}])["added"] == ["x"]


def test_format_includes_counts():
    text = formatDiff({"gifts": {"added": ["x"], "removed": [], "changed": []}})
    assert "[gifts] +1 ~0 -0" in text and "+ x" in text
