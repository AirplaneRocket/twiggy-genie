import pytest

from app.core import cart as cart_svc
from app.core.errors import DomainError
from app.models import Dish, Restaurant


def find_dish(db, city="Bengaluru", is_open=True, veg_type="veg", has=None, lacks=(), exclude_rest=()):
    q = db.query(Dish).join(Restaurant).filter(Restaurant.city == city, Restaurant.is_open == is_open,
                                               Dish.veg_type == veg_type)
    for d in q.order_by(Dish.id):
        if d.restaurant_id in exclude_rest:
            continue
        if has and has not in d.allergens:
            continue
        if any(a in d.allergens for a in lacks):
            continue
        return d
    raise LookupError("no such dish")


def code(fn, *a, **kw):
    with pytest.raises(DomainError) as e:
        fn(*a, **kw)
    return e.value.code


ALL = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")


def test_add_safe_dish(db, make_user):
    u = make_user("veg", ["peanut"])
    d = find_dish(db, lacks=("peanut",))
    c = cart_svc.add_to_cart(db, u, d.id, 2)
    assert c.total == 2 * d.price and c.subtotal == c.total and c.delivery_fee == 0
    assert c.version == 1 and c.restaurant_id == d.restaurant_id
    assert c.items[0].qty == 2 and c.items[0].line_total == 2 * d.price
    assert c.eta_minutes > d.prep_minutes


def test_add_allergen_rejected(db, make_user):
    u = make_user("veg", ["peanut"])
    d = find_dish(db, has="peanut")
    assert code(cart_svc.add_to_cart, db, u, d.id) == "ALLERGEN_CONFLICT"
    assert cart_svc.view_cart(db, u).items == []


def test_add_diet_rejected(db, make_user):
    u = make_user("veg")
    d = find_dish(db, veg_type="nonveg")
    assert code(cart_svc.add_to_cart, db, u, d.id) == "DIET_CONFLICT"


def test_jain_rejects_non_jain_veg(db, make_user):
    u = make_user("jain")
    d = next(x for x in db.query(Dish).filter_by(veg_type="veg", jain_friendly=False))
    assert code(cart_svc.add_to_cart, db, u, d.id) == "DIET_CONFLICT"


def test_add_closed_rejected(db, make_user):
    u = make_user("nonveg")
    d = find_dish(db, is_open=False)
    assert code(cart_svc.add_to_cart, db, u, d.id) == "RESTAURANT_CLOSED"


def test_unknown_dish(db, make_user):
    assert code(cart_svc.add_to_cart, db, make_user(), "D9999") == "NOT_FOUND"


def test_second_restaurant_mismatch_then_replace(db, make_user):
    u = make_user("nonveg")
    a = find_dish(db)
    b = find_dish(db, exclude_rest=(a.restaurant_id,))
    cart_svc.add_to_cart(db, u, a.id)
    assert code(cart_svc.add_to_cart, db, u, b.id) == "CART_RESTAURANT_MISMATCH"
    c = cart_svc.add_to_cart(db, u, b.id, replace_cart=True)
    assert [i.dish_id for i in c.items] == [b.id] and c.restaurant_id == b.restaurant_id


def test_qty_limits(db, make_user):
    u = make_user("nonveg")
    d = find_dish(db)
    assert code(cart_svc.add_to_cart, db, u, d.id, 21) == "INVALID_QTY"
    assert code(cart_svc.add_to_cart, db, u, d.id, 0) == "INVALID_QTY"
    cart_svc.add_to_cart(db, u, d.id, 15)
    assert code(cart_svc.add_to_cart, db, u, d.id, 6) == "INVALID_QTY"


def test_make_it_two_and_remove(db, make_user):
    u = make_user("nonveg")
    d = find_dish(db)
    c1 = cart_svc.add_to_cart(db, u, d.id)
    c2 = cart_svc.update_cart_item(db, u, d.id, 2)
    assert c2.total == 2 * c1.total and c2.version == c1.version + 1
    c3 = cart_svc.update_cart_item(db, u, d.id, 0)
    assert c3.items == [] and c3.restaurant_id is None and c3.total == 0
    assert code(cart_svc.update_cart_item, db, u, d.id, 1) == "NOT_FOUND"


def test_session_allergen_blocks_add(db, make_user):
    u = make_user("veg", [])
    d = find_dish(db, has="peanut")
    out = cart_svc.set_session_constraints(db, u, ["peanuts"], None)
    assert "peanut" in out.allergens
    assert code(cart_svc.add_to_cart, db, u, d.id) == "ALLERGEN_CONFLICT"


def test_session_constraint_cannot_loosen(db, make_user):
    u = make_user("veg", ["dairy"])
    out = cart_svc.set_session_constraints(db, u, [], "nonveg")
    assert out.diet == "veg" and "dairy" in out.allergens
    d = find_dish(db, veg_type="nonveg")
    assert code(cart_svc.add_to_cart, db, u, d.id) == "DIET_CONFLICT"


def test_session_constraint_reports_conflicting_items(db, make_user):
    u = make_user("nonveg")
    d = find_dish(db, has="peanut")
    cart_svc.add_to_cart(db, u, d.id)
    out = cart_svc.set_session_constraints(db, u, ["peanut"], None)
    assert out.conflicting_items == [d.id]


def test_carts_isolated(db, make_user):
    a, b = make_user("nonveg"), make_user("nonveg")
    cart_svc.add_to_cart(db, a, find_dish(db).id)
    assert cart_svc.view_cart(db, b).items == []


def test_rest_cart_flow(client, token_for, db):
    t = token_for(diet="nonveg", city="Bengaluru")
    h = {"Authorization": f"Bearer {t}"}
    d = find_dish(db)
    r = client.post("/api/cart/items", json={"dish_id": d.id, "quantity": 1}, headers=h)
    assert r.status_code == 200, r.text
    r = client.patch(f"/api/cart/items/{d.id}", json={"quantity": 3}, headers=h)
    assert r.json()["items"][0]["qty"] == 3
    assert client.get("/api/cart", headers=h).json()["total"] == 3 * d.price
    bad = client.post("/api/cart/items", json={"dish_id": find_dish(db, is_open=False).id}, headers=h)
    assert bad.status_code == 409 and bad.json()["error_code"] == "RESTAURANT_CLOSED"
    r = client.post("/api/cart/constraints", json={"allergens": ["soy"]}, headers=h)
    assert r.status_code == 200 and "soy" in r.json()["allergens"]
