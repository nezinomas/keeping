from ...services.model_services import WorthModelService


def test_worth_model_service_promises_no_year():
    assert not hasattr(WorthModelService, "year")
