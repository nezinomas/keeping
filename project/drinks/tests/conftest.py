from datetime import date

import pytest
from django.urls import reverse


@pytest.fixture(name="index_page", scope="module")
def fixture_index_page(django_db_setup, draw_once):
    with draw_once(date(1999, 1, 1)) as (_, client):
        return client.get(reverse("drinks:index")).content.decode()
