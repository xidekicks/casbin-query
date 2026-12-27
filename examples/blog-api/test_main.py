from fastapi.testclient import TestClient
from main import app


def test_everyone_sees_their_own_list():
    with TestClient(app) as client:

        def ask(path: str, user_id: int):
            return client.get(path, headers={"x-user": str(user_id)})

        ann, bob, guest = (ask("/posts", user_id).json() for user_id in (1, 2, 3))
        assert [post["title"] for post in ann["posts"]] == ["Ann's draft", "Ann's news"]
        assert [post["title"] for post in bob["posts"]] == ["Ann's news", "Bob's draft"]
        assert [ann["total"], bob["total"], guest["total"]] == [2, 2, 0]

        assert ask("/posts/1", 1).status_code == 200
        assert ask("/posts/1", 2).status_code == 404


def test_the_browser_gets_the_conditions_of_one_user():
    with TestClient(app) as client:
        ann = client.get("/me/conditions", headers={"x-user": "1"}).json()
        guest = client.get("/me/conditions", headers={"x-user": "3"}).json()
        assert ann == {"Post": {"create": True, "update": ["==", "author_id", 1]}}
        assert guest == {"Post": {"create": False, "update": False}}
