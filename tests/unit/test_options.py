import pytest

from features.witsml_transmission.domain.models import Function
from features.witsml_transmission.domain.options import OptionsError, build_options


def test_options_serialized_without_spaces():
    assert build_options(Function.GET_FROM_STORE, {"returnElements": "id-only", "maxReturnNodes": 50}) \
        == "returnElements=id-only;maxReturnNodes=50"


def test_none_values_skipped_and_empty_is_empty():
    assert build_options(Function.GET_FROM_STORE, {"maxReturnNodes": None}) == ""
    assert build_options(Function.ADD_TO_STORE, None) == ""


@pytest.mark.parametrize("function,options", [
    (Function.GET_FROM_STORE, {"cascadedDelete": "true"}),      # -440
    (Function.GET_FROM_STORE, {"returnElements": "todo"}),      # -441
    (Function.GET_FROM_STORE, {"maxReturnNodes": 0}),           # -402/-441
    (Function.GET_CAP, {"dataVersion": "1.4.1.1 x"}),           # -411
])
def test_invalid_options_rejected_before_sending(function, options):
    with pytest.raises(OptionsError):
        build_options(function, options)
