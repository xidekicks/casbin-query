from fastapi.testclient import TestClient
from main import app


def test_everyone_sees_their_own_list():
    with TestClient(app) as client:
        ann = client.get("/posts", headers={"x-user": "1"}).json()
        assert ann == {
            "total": 2,
            "posts": [
                {"id": 1, "title": "Ann's draft", "can_edit": True},
                {"id": 2, "title": "Ann's news", "can_edit": True},
            ],
        }
        bob = client.get("/posts", headers={"x-user": "2"}).json()
        assert [post["title"] for post in bob["posts"]] == ["Ann's news", "Bob's draft"]
        assert [post["can_edit"] for post in bob["posts"]] == [False, True]
        assert client.get("/posts", headers={"x-user": "3"}).json()["total"] == 0
        assert client.get("/posts/1", headers={"x-user": "2"}).status_code == 404
