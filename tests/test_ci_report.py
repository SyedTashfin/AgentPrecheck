from pathlib import Path
import xml.etree.ElementTree as ET
import pytest
from agent_release_gate.ci_report import write_junit


def test_junit_distinguishes_behavioral_regression_and_infra_error(tmp_path):
    p = tmp_path / "report.xml"
    write_junit(p, "fixture", [("case-a", "pass", ""), ("case-b", "failure", "verified regression"),
                                ("case-c", "error", "incomplete evidence")])
    root = ET.parse(p).getroot()
    assert root.attrib == {"name": "fixture", "tests": "3", "failures": "1", "errors": "1"}
    assert root.find("./testcase[@name='case-b']/failure") is not None
    assert root.find("./testcase[@name='case-c']/error") is not None
    original = p.read_bytes()
    with pytest.raises(FileExistsError):
        write_junit(p, "fixture", [("case", "pass", "")])
    assert p.read_bytes() == original


def test_junit_rejects_duplicate_case_identity(tmp_path):
    p = tmp_path / "new.xml"
    with pytest.raises(ValueError):
        write_junit(p, "fixture", [("duplicate", "pass", ""), ("duplicate", "error", "")])
    assert not p.exists()


def test_junit_refuses_output_symlink(tmp_path: Path):
    target = tmp_path / "sentinel.txt"
    target.write_bytes(b"original")
    report = tmp_path / "report.xml"
    report.symlink_to(target)

    with pytest.raises(FileExistsError):
        write_junit(report, "fixture", [("case", "pass", "")])

    assert report.readlink() == target
    assert target.read_bytes() == b"original"
    assert set(tmp_path.iterdir()) == {target, report}


def test_junit_refuses_output_directory(tmp_path: Path):
    report = tmp_path / "report.xml"
    report.mkdir()
    sentinel = report / "sentinel.txt"
    sentinel.write_bytes(b"original")

    with pytest.raises((FileExistsError, IsADirectoryError)):
        write_junit(report, "fixture", [("case", "pass", "")])

    assert report.is_dir()
    assert sentinel.read_bytes() == b"original"
    assert list(report.iterdir()) == [sentinel]
    assert list(tmp_path.iterdir()) == [report]


def test_junit_round_trips_xml_special_characters_in_reasons(tmp_path: Path):
    report = tmp_path / "report.xml"
    failure = 'expected <approved> & got "denied"'
    error = "missing 'evidence' & <status>"
    write_junit(
        report,
        "fixture",
        [
            ("case-a", "pass", ""),
            ("case-b", "failure", failure),
            ("case-c", "error", error),
        ],
    )

    root = ET.parse(report).getroot()
    assert root.attrib == {
        "name": "fixture",
        "tests": "3",
        "failures": "1",
        "errors": "1",
    }
    passed = root.find("./testcase[@name='case-a']")
    assert passed is not None and len(passed) == 0
    assert root.find("./testcase[@name='case-b']/failure").get("message") == failure
    assert root.find("./testcase[@name='case-c']/error").get("message") == error
    assert list(tmp_path.iterdir()) == [report]
