from django.urls import reverse


def test_health_is_public(client):
    response = client.get(reverse("health"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "commit": ""}


def test_health_tells_the_deployed_commit(client, settings):
    settings.APP_COMMIT = "e09f3de"

    response = client.get(reverse("health"))

    assert response.json() == {"status": "ok", "commit": "e09f3de"}


def test_openapi_schema_is_served(client):
    response = client.get(reverse("schema"))

    assert response.status_code == 200
    assert "/api/v1/health/" in response.content.decode()
