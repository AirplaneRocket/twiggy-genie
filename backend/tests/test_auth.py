from app.models import ApiToken


def _eval(client, **profile):
    r = client.post("/api/eval/token", json=profile)
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _me(client, token):
    return client.get("/api/me", headers={"Authorization": f"Bearer {token}"})


def test_eval_token_creates_fresh_user(client):
    t1 = _eval(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    t2 = _eval(client, diet="veg", allergens=[], city="Pune", budget=500)
    me = _me(client, t1).json()
    assert t1 != t2
    assert me["profile"]["allergens"] == ["peanut"]
    assert me["profile"]["lat"] == 12.9716
    assert _me(client, t2).json()["id"] != me["id"]


def test_signup_login_roundtrip(client):
    body = {
        "email": "a@example.com",
        "password": "s3cret-pass",
        "profile": {"diet": "jain", "allergens": ["gluten"], "city": "Delhi", "budget": 400,
                    "address_line": "1 Janpath"},
    }
    r = client.post("/api/auth/signup", json=body)
    assert r.status_code == 200, r.text
    assert client.post("/api/auth/signup", json=body).status_code == 409
    tok = client.post("/api/auth/login", json={"email": "A@example.com", "password": "s3cret-pass"}).json()["token"]
    me = _me(client, tok).json()
    assert me["email"] == "a@example.com" and me["profile"]["diet"] == "jain"
    bad = client.post("/api/auth/login", json={"email": "a@example.com", "password": "nope"})
    assert bad.status_code == 401


def test_me_requires_token(client):
    assert client.get("/api/me").status_code == 401
    assert _me(client, "not-a-token").status_code == 401


def test_profile_aliases_normalised(client):
    t = _eval(client, diet="Non-Veg", allergens=["Peanuts", "nuts", "Milk", "peanut"], city="bangalore")
    p = _me(client, t).json()["profile"]
    assert p["diet"] == "nonveg"
    assert p["allergens"] == ["peanut", "tree_nut", "dairy"]
    assert p["city"] == "Bengaluru"
    assert p["budget"] == 500


def test_garbage_rejected(client):
    assert client.post("/api/eval/token", json={"diet": "carnivore-ish", "city": "Pune"}).status_code == 422
    assert client.post("/api/eval/token", json={"diet": "veg", "city": "Atlantis"}).status_code == 422
    assert client.post("/api/eval/token", json={"diet": "veg", "city": "Pune", "allergens": ["kryptonite"]}).status_code == 422


def test_update_profile(client):
    t = _eval(client, diet="veg", city="Pune")
    r = client.put("/api/profile", headers={"Authorization": f"Bearer {t}"},
                   json={"diet": "veg", "allergens": ["soya"], "city": "Pune", "budget": 800})
    assert r.status_code == 200, r.text
    assert r.json()["allergens"] == ["soy"] and r.json()["budget"] == 800


def test_tokens_stored_hashed(db, client):
    t = _eval(client, diet="veg", city="Pune")
    hashes = [row.token_hash for row in db.query(ApiToken).all()]
    assert hashes and t not in hashes


def test_tokens_expire(db, client):
    from datetime import timedelta

    from app.models import utcnow

    t = _eval(client, diet="veg", city="Pune")
    row = db.query(ApiToken).one()
    assert row.expires_at is not None
    row.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert _me(client, t).status_code == 401


def test_logout_revokes(client):
    t = _eval(client, diet="veg", city="Pune")
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {t}"}).status_code == 204
    assert _me(client, t).status_code == 401


def test_login_unknown_email_still_hashes(client, monkeypatch):
    from app.auth import service

    calls = []
    real = service._argon_verify
    monkeypatch.setattr(service, "_argon_verify", lambda h, p: calls.append(1) or real(h, p))
    r = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "whatever1"})
    assert r.status_code == 401 and calls == [1]
