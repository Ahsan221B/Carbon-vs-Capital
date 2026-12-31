import zipfile

import pytest

from carboncap.climate_trace import classify, unpack

SCOPE = ["cement"]


def test_only_wanted_files_are_picked():
    folder = "DATA/manufacturing/"
    assert classify(folder + "cement_emissions_sources_v5_10_0.csv", SCOPE)[0] == "emissions_sources"
    assert classify(folder + "cement_emissions_sources_ownership_v5_10_0.csv", SCOPE)[0] == "emissions_sources_ownership"
    assert classify(folder + "cement_emissions_sources_confidence_v5_10_0.csv", SCOPE) is None
    assert classify("DATA/agriculture/rice-cultivation_emissions_sources_v5_10_0.csv", SCOPE) is None
    assert classify("DATA/agriculture/rice-cultivation_country_emissions_v5_10_0.csv", SCOPE)[0] == "country_emissions"


def make_zip(tmp_path, name):
    folder = tmp_path / "climate_trace" / "ingest_date=2026-01-01" / "run_id=abc"
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "USA.zip", "w") as archive:
        archive.writestr(name, "a,b\n1,2\n")
    return folder / "USA.zip"


def test_files_keep_their_run_folder(tmp_path):
    counts = unpack(make_zip(tmp_path, "DATA/x/cement_emissions_sources_v5_10_0.csv"), tmp_path / "out", SCOPE)
    assert counts == {"emissions_sources": 1}
    assert (tmp_path / "out/emissions_sources/ingest_date=2026-01-01/run_id=abc/cement_emissions_sources_v5_10_0.csv").read_text() == "a,b\n1,2\n"


def test_a_changed_package_layout_fails_loudly(tmp_path):
    with pytest.raises(ValueError, match="layout"):
        unpack(make_zip(tmp_path, "something_else.csv"), tmp_path / "out", SCOPE)
