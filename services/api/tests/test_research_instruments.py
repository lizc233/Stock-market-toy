import pytest

from quantagent.research.config import HistoryConfig
from quantagent.research.instruments import INDEX_VOLUME_SEMANTICS, get_instrument


def test_ndx_and_ixic_have_separate_identities_and_source_symbols():
    ndx = get_instrument("^NDX")
    ixic = get_instrument("US_INDEX:IXIC")
    assert ndx.instrument_id != ixic.instrument_id
    assert ndx.provider_symbol("sina") == ".NDX"
    assert ixic.provider_symbol("sina") == ".IXIC"
    assert ndx.provider_symbol("yahoo") == "^NDX"
    assert ndx.price_basis == "price_index"
    assert "资金净流入" in INDEX_VOLUME_SEMANTICS
    assert "不等于" in ndx.as_dict()["volume_semantics"]
    with pytest.raises(TypeError):
        ndx.provider_symbols["sina"] = ".IXIC"


@pytest.mark.parametrize("identifier", ["QQQ", ".NDX", "000300", "^GSPC"])
def test_unregistered_alias_cannot_substitute_for_index(identifier):
    with pytest.raises(ValueError):
        get_instrument(identifier)


def test_config_defaults_and_hash_include_actual_parameters():
    config = HistoryConfig.from_env({})
    assert config.enabled is False
    assert config.provider_order == ("sina", "yahoo")
    assert config.config_hash == HistoryConfig().config_hash
    assert config.config_hash != HistoryConfig(close_buffer_minutes=20).config_hash


@pytest.mark.parametrize("values", [
    {"RESEARCH_V2_ENABLED": "maybe"},
    {"RESEARCH_HISTORY_PROVIDERS": "sina,sina"},
    {"RESEARCH_HISTORY_PROVIDERS": "qqq"},
    {"RESEARCH_HISTORY_CACHE_TTL_SECONDS": "0"},
    {"RESEARCH_HISTORY_CLOSE_BUFFER_MINUTES": "-1"},
    {"RESEARCH_HISTORY_OUTLIER_RETURN_ABS_PCT": "nan"},
    {"RESEARCH_HISTORY_AUDIT_YEARS": "11"},
])
def test_invalid_history_configuration_is_rejected(values):
    with pytest.raises(ValueError):
        HistoryConfig.from_env(values)
