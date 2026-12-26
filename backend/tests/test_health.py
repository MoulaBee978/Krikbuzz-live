def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_postgres_urls_select_installed_psycopg_driver():
    from app.core.config import Settings

    assert Settings(database_url="postgres://user:pass@db.example/app").database_url.startswith("postgresql+psycopg://")
    assert Settings(database_url="postgresql://user:pass@db.example/app").database_url.startswith("postgresql+psycopg://")
