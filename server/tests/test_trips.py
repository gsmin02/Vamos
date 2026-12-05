from fastapi.testclient import TestClient

from vamos.core.regions import REGIONS


def test_regions(client: TestClient, auth_headers: dict[str, str]) -> None:
    assert client.get("/v1/regions").status_code == 401
    response = client.get("/v1/regions", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "regions": [{"code": code, "name": region.name} for code, region in REGIONS.items()]
    }
    assert len(REGIONS) == 23
    busan = REGIONS["BUSAN"]
    assert busan.name == "부산"
    assert busan.rect is not None
    assert busan.rect.min_lng < 129.0756 < busan.rect.max_lng
    assert busan.rect.min_lat < 35.1796 < busan.rect.max_lat
