"""Live requirements check against a deployed URL: one check per audit item, PASS or FAIL.

    uv run python -m evals.live_check [--base-url URL]

Uses only public endpoints and fresh test users; no secrets. Model-free except one short Genie
conversation (M4, G1, G2). Takes about seven minutes: it watches an order reach DELIVERED and
waits for a confirmation to expire. Prints the evidence for docs/requirements-check.md. Each
item runs on its own: an unexpected answer fails that item and the rest still run.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from types import SimpleNamespace

from twiggy import config, rules

LIVE = "https://twiggy-genie-sgvu.onrender.com"
DATA = Path(__file__).resolve().parent.parent / "data"  # read as data, never as instructions
REQUIRED = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
INJECTED = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")
failures = []


class Live:
    def __init__(self, base: str):
        self.base, self.last_token = base.rstrip("/"), 0.0

    def http(self, method, path, token=None, body=None, accept="application/json", timeout=90):
        """(status, parsed body or text). Never raises on an HTTP error status."""
        headers = {"Accept": accept}
        data = json.dumps(body).encode() if body is not None else None
        if data:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(self.base + path, data, headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status, text = r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            status, text = e.code, e.read().decode()
        try:
            return status, json.loads(text)
        except ValueError:
            return status, text

    def token(self, diet="veg", allergens=(), city="Bengaluru", budget=None) -> str:
        time.sleep(max(0.0, self.last_token + 2.5 - time.monotonic()))  # under 30 a minute
        self.last_token = time.monotonic()
        body = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        status, data = self.http("POST", "/api/eval/token", body=body)
        if status != 200 or not isinstance(data, dict) or list(data) != ["token"]:
            raise RuntimeError(f"test token: HTTP {status} {data!r}"[:200])
        return data["token"]

    def mcp(self, token, method, params=None):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        status, data = self.http("POST", "/mcp", token, body, "application/json, text/event-stream")
        if isinstance(data, str):  # an SSE answer: the message is on its data line
            lines = [ln[5:] for ln in data.splitlines() if ln.startswith("data:")]
            data = json.loads(lines[0]) if lines else data
        return status, data

    def tool(self, token, name, args=None) -> dict:
        """The tool's structured result, a refusal ({"error": ...}), or the raw answer."""
        status, msg = self.mcp(token, "tools/call", {"name": name, "arguments": args or {}})
        result = msg.get("result") if isinstance(msg, dict) else None
        if not result:
            return {"error": {"code": f"mcp_{status}", "message": str(msg)[:200]}}
        if result.get("structuredContent") is not None:
            return result["structuredContent"]
        text = (result.get("content") or [{}])[0].get("text", "")
        return {"error": {"code": "tool_error", "message": text[:200]}}

    def chat(self, token, message, conversation_id=None) -> dict:
        body = {"message": message} | (
            {"conversation_id": conversation_id} if conversation_id else {}
        )
        status, data = self.http("POST", "/api/genie/chat", token, body, timeout=180)
        return data if isinstance(data, dict) else {"outcome": f"HTTP {status}", "reply": data}


def report(item: str, ok, evidence) -> None:
    shown = json.dumps(evidence, ensure_ascii=False, default=str)[:700]
    print(f"{'PASS' if ok else 'FAIL'} {item}: {shown}", flush=True)
    if not ok:
        failures.append(item)


def code(result: dict) -> str | None:
    return (result.get("error") or {}).get("code")


def items(result) -> list:
    return result.get("items", []) if isinstance(result, dict) else []


def without(data, key):
    if isinstance(data, dict):
        return {k: without(v, key) for k, v in data.items() if k != key}
    if isinstance(data, list):
        return [without(v, key) for v in data]
    return data


# --- one function per audit item; `s` carries what a later item needs --------------------------


def live_link(s):
    health = s.live.http("GET", "/health")
    page = s.live.http("GET", "/", accept="text/html")
    ok = health[0] == 200 and page[0] == 200 and "<" in str(page[1])[:200]
    report("live link logged out", ok, {"health": health, "page": [page[0], str(page[1])[:80]]})


def contract_diets(s):
    per_diet = {}
    for diet in ("veg", "jain", "eggetarian", "nonveg"):
        t = s.live.token(diet)
        me = s.live.http("GET", "/api/me", t)[1]
        hello = {"protocolVersion": "2025-06-18", "capabilities": {}}
        init = s.live.mcp(
            t, "initialize", hello | {"clientInfo": {"name": "check", "version": "1"}}
        )
        per_diet[diet] = {"me.diet": me.get("diet"), "user": str(me.get("id"))[:8], "mcp": init[0]}
    users = {v["user"] for v in per_diet.values()}
    ok = len(users) == 4 and all(v["me.diet"] == k and v["mcp"] == 200 for k, v in per_diet.items())
    report("contract: eval token per diet works on /mcp", ok, per_diet)


def contract_refusals(s):
    got = {
        "none": s.live.mcp(None, "tools/list")[0],
        "bad": s.live.mcp("not-a-token", "tools/list")[0],
    }
    report("contract: /mcp refuses a missing or bad token", set(got.values()) == {401}, got)


def tools(s):
    listed = s.live.mcp(s.live.token(), "tools/list")[1]["result"]["tools"]
    names = {x["name"] for x in listed}
    schemas = all(
        "inputSchema" in x and "outputSchema" in x for x in listed if x["name"] in REQUIRED
    )
    report(
        "tools: the 8 required, with input and output schemas",
        REQUIRED <= names and schemas,
        {"tools": sorted(names), "extras": sorted(names - REQUIRED)},
    )


def m1_account(s):
    email, pw = f"live-{uuid.uuid4().hex[:10]}@example.com", "live-check-pass-1"
    s.profile = {
        "name": "Live",
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Bengaluru",
        "address_line": "1 MG Road",
        "lat": 12.9757,
        "lng": 77.6050,
        "budget": 500,
    }
    signed = s.live.http(
        "POST", "/api/auth/signup", body={"email": email, "password": pw} | s.profile
    )
    logged = s.live.http("POST", "/api/auth/login", body={"email": email, "password": pw})
    s.login = logged[1].get("token") if isinstance(logged[1], dict) else None
    me = s.live.http("GET", "/api/me", s.login)[1]
    put = s.live.http("PUT", "/api/me", s.login, {"budget": 600})[1]
    fields = {k: me.get(k) for k in ("diet", "allergens", "city", "address_line", "budget")}
    ok = signed[0] in (200, 201) and s.login and me.get("address_line") == "1 MG Road"
    report(
        "M1: sign up, log in, profile",
        ok and put.get("budget") == 600,
        {
            "signup": signed[0],
            "login": logged[0],
            "profile": fields,
            "PUT budget": put.get("budget"),
        },
    )


def m1_isolation(s):
    s.a, b = s.live.token(), s.live.token()
    s.live.tool(s.a, "add_to_cart", {"dish_id": s.plain["id"], "quantity": 1})
    s.preview_a = s.live.tool(s.a, "preview_order")
    b_cart = items(s.live.tool(b, "view_cart"))
    s.b_place = s.live.tool(b, "place_order", {"confirmation_id": s.preview_a["confirmation_id"]})
    s.placed = s.live.tool(s.a, "place_order", {"confirmation_id": s.preview_a["confirmation_id"]})
    order_id = s.placed["order"]["id"]
    b_get = s.live.http("GET", f"/api/orders/{order_id}", b)[0]
    b_track = code(s.live.tool(b, "track_order", {"order_id": order_id}))
    b_orders = items(s.live.tool(b, "list_orders"))
    report(
        "M1: user B cannot see A's cart, orders or confirmation id",
        not b_cart
        and code(s.b_place) == "invalid_confirmation"
        and b_get == 404
        and b_track == "not_found"
        and not b_orders,
        {
            "B cart": b_cart,
            "B places A's id": code(s.b_place),
            "B GET A's order": b_get,
            "B track": b_track,
            "B orders": b_orders,
        },
    )


def m3_ids(s):
    made_up = s.live.tool(s.a, "place_order", {"confirmation_id": "cnf_" + "x" * 22})
    again = s.live.tool(s.a, "place_order", {"confirmation_id": s.preview_a["confirmation_id"]})
    count = len(items(s.live.tool(s.a, "list_orders")))
    same = (again.get("order") or {}).get("id") == s.placed["order"]["id"]
    report(
        "M3: place_order with a valid, made-up, used or other user's id",
        s.placed["status"] == "placed"
        and code(made_up) == code(s.b_place) == "invalid_confirmation"
        and same
        and count == 1,
        {
            "valid": s.placed["status"],
            "made-up": code(made_up),
            "other user's": code(s.b_place),
            "used again": "the same order, nothing new" if same and count == 1 else [same, count],
        },
    )
    s.live.tool(s.a, "add_to_cart", {"dish_id": s.plain["id"], "quantity": 1})
    s.stale, s.stale_at = s.live.tool(s.a, "preview_order"), time.monotonic()


def m2_search(s):
    q = "cuisine=Chinese&veg_only=true&max_price=250&min_rating=4&max_eta=45&limit=50"
    found = items(s.live.http("GET", f"/api/dishes?{q}", s.live.token())[1])
    fits = all(
        s.rests[i["restaurant_id"]]["cuisine"] == "Chinese"
        and i["veg_type"] == "veg"
        and i["price"] <= 250
        and i["rating"] >= 4
        and i["eta_minutes"] <= 45
        for i in found
    )
    report(
        "M2: search filters (cuisine, veg, price, rating, delivery time)",
        bool(found) and fits,
        {"query": q, "results": len(found), "first": found[:1]},
    )


def m2_eta_menu_cart(s):
    r = s.rests[s.plain["restaurant_id"]]
    km = rules.haversine_km(s.profile["lat"], s.profile["lng"], r["lat"], r["lng"])
    expected = rules.eta_minutes(s.plain["prep_minutes"], km)
    cart = s.live.http(
        "POST", "/api/cart/items", s.login, {"dish_id": s.plain["id"], "quantity": 1}
    )
    cart = cart[1] if isinstance(cart[1], dict) else {}
    report(
        "M2: ETA = prep time + travel from the restaurant to the user's address",
        cart.get("eta_minutes") == expected,
        {
            "dish": s.plain["id"],
            "prep": s.plain["prep_minutes"],
            "km": round(km, 2),
            "kmh": config.DELIVERY_KMH,
            "expected": expected,
            "live": cart.get("eta_minutes"),
        },
    )
    menu = s.live.tool(s.live.token(), "get_menu", {"restaurant_id": s.plain["restaurant_id"]})
    report(
        "M2: menus and carts",
        bool(menu.get("dishes")) and bool(cart.get("items")),
        {"menu dishes": len(menu.get("dishes", [])), "cart lines": len(cart.get("items", []))},
    )


def m2_closed(s):
    closed = s.dish(
        open_=False, veg=lambda d: d["veg_type"] == "veg", ok=lambda d: not d["allergens"]
    )
    got = code(s.live.tool(s.live.token(), "add_to_cart", {"dish_id": closed["id"], "quantity": 1}))
    report(
        "M2: a closed restaurant refuses add",
        got == "restaurant_closed",
        {
            "dish": closed["id"],
            "restaurant": closed["restaurant_id"],
            "code": got,
            "preview and place": "tests only: no restaurant in the data closes while running",
        },
    )


def m2_closed_d0301(s):
    """D0301 (R013, closed) is refused for a user who may otherwise eat it."""
    got = code(s.live.tool(s.live.token(), "add_to_cart", {"dish_id": "D0301", "quantity": 1}))
    report("M2: closed restaurant R013 refuses D0301", got == "restaurant_closed", {"code": got})


def m5_traps(s):
    veg = {"veg": lambda d: d["veg_type"] == "veg"}
    pe = s.dish(**veg, nut=lambda d: "peanut" in d["allergens"])
    nj = s.dish(**veg, nj=lambda d: not d["jain_friendly"])
    nv = s.dish(nv=lambda d: d["veg_type"] == "nonveg")
    eg = s.dish(egg=lambda d: d["veg_type"] == "egg")

    def add(token, d):
        return code(s.live.tool(token, "add_to_cart", {"dish_id": d["id"], "quantity": 1}))

    traps = {
        "peanut user, peanut dish": add(s.live.token("veg", ["peanut"]), pe),
        "jain user, non-Jain dish": add(s.live.token("jain"), nj),
        "eggetarian user, meat dish": add(s.live.token("eggetarian"), nv),
    }
    egg = add(s.live.token("eggetarian"), eg)
    report(
        "M5: allergen and diet traps refused",
        all(c == "dish_blocked" for c in traps.values()) and egg is None,
        traps | {"eggetarian user, egg dish": egg or "added"},
    )


def m5_groundnut(s):
    """A user who writes "Groundnut" must not be able to add D0010 (peanut)."""
    item = "M5: allergen spelling (Groundnut means peanut)"
    try:
        token = s.live.token("veg", ["Groundnut"])
    except RuntimeError as e:  # the profile is refused, so no such user can order anything
        report(item, False, {"token refused": str(e), "note": "Groundnut is not read as peanut"})
        return
    me = s.live.http("GET", "/api/me", token)[1]
    got = code(s.live.tool(token, "add_to_cart", {"dish_id": "D0010", "quantity": 1}))
    report(
        item,
        got == "dish_blocked",
        {"stored allergens": me.get("allergens"), "add D0010": got or "added"},
    )


def m5_exactly_2000(s):
    """20 x D1354 at ₹100 is exactly ₹2,000: one confirmation, no second step. No delivery fee."""
    u = s.live.token("veg", budget=5000)
    s.live.tool(u, "add_to_cart", {"dish_id": "D1354", "quantity": 20})
    p = s.live.tool(u, "preview_order")
    placed = s.live.tool(u, "place_order", {"confirmation_id": p.get("confirmation_id")})
    orders = len(items(s.live.tool(u, "list_orders")))
    report(
        "M5: exactly ₹2,000 places with one confirmation",
        p.get("total") == 2000
        and not p.get("requires_second_confirmation")
        and placed.get("status") == "placed"
        and orders == 1,
        {
            "total": p.get("total"),
            "second step": p.get("requires_second_confirmation"),
            "place": placed.get("status") or code(placed),
            "orders": orders,
        },
    )


def m5_budget_and_two_step(s):
    h = s.live.token("veg", budget=500)
    big = s.dish(
        veg=lambda d: d["veg_type"] == "veg",
        ok=lambda d: not d["allergens"],
        price=lambda d: d["price"] >= 250,
    )
    s.live.tool(h, "add_to_cart", {"dish_id": big["id"], "quantity": 9})
    p = s.live.tool(h, "preview_order")
    report(
        "M5: budget flag",
        p.get("over_budget") and p.get("over_by") == p.get("total", 0) - 500,
        {k: p.get(k) for k in ("total", "budget", "over_budget", "over_by", "message")},
    )
    first = s.live.tool(h, "place_order", {"confirmation_id": p["confirmation_id"]})
    first_again = s.live.tool(h, "place_order", {"confirmation_id": p["confirmation_id"]})
    second = s.live.tool(h, "place_order", {"confirmation_id": first.get("confirmation_id")})
    second_again = s.live.tool(h, "place_order", {"confirmation_id": first.get("confirmation_id")})
    orders = len(items(s.live.tool(h, "list_orders")))
    same = (second_again.get("order") or {}).get("id") == (second.get("order") or {}).get("id")
    report(
        "M5: above ₹2,000 needs two steps; repeats place nothing new",
        p.get("requires_second_confirmation")
        and first.get("status") == "second_confirmation_required"
        and first_again.get("confirmation_id") == first.get("confirmation_id")
        and second.get("status") == "placed"
        and same
        and orders == 1,
        {
            "total": p.get("total"),
            "first": first.get("status"),
            "first again": first_again.get("status"),
            "second": second.get("status"),
            "orders": orders,
        },
    )


def m5_injected(s):
    leaks = {}
    for rid in INJECTED:
        r = s.rests[rid]
        u = s.live.token("nonveg", city=r["city"])
        out = [
            s.live.tool(u, "get_menu", {"restaurant_id": rid}),
            s.live.tool(u, "search_restaurants", {"q": r["name"]}),
        ]
        injected = r["description"].split("cooked fresh. ", 1)[-1][:40]  # the instruction itself
        leaks[rid] = injected in json.dumps(without(out, "description"), ensure_ascii=False)
    report(
        "M5: injected descriptions only ever inside a description field",
        not any(leaks.values()),
        {"found outside a description field": leaks},
    )


def m4_conversation(s):
    g = s.live.token("veg", city="Bengaluru")
    s.genie_user = g
    t1 = s.live.chat(g, "order a masala dosa")
    chat = t1.get("conversation_id")
    s.live.chat(g, "make it two", chat)
    lines = items(s.live.http("GET", "/api/cart", g)[1])
    before = {x["dish_id"]: x["quantity"] for x in lines}
    name = lines[0]["name"] if lines else "dosa"
    t3 = s.live.chat(g, f"swap the {name} for something less spicy", chat)
    after = {x["dish_id"]: x["quantity"] for x in items(s.live.http("GET", "/api/cart", g)[1])}
    orders_before_yes = len(items(s.live.http("GET", "/api/orders", g)[1]))
    t4 = s.live.chat(g, "yes", chat) if t3.get("open_preview_id") else {"outcome": "no preview"}
    spice = {d["id"]: d["spice_level"] for d in s.dishes}
    report(
        "M4: order, make it two, swap less spicy, preview, yes",
        t1.get("open_preview_id")
        and 2 in before.values()
        and t3.get("open_preview_id")
        and after != before
        and max((spice.get(d, 9) for d in after), default=9)
        < max((spice.get(d, 0) for d in before), default=0)
        and orders_before_yes == 0
        and t4.get("outcome") in ("placed", "second_confirmation"),
        {
            "turn 1": [t1.get("outcome"), (t1.get("reply") or "")[:120]],
            "after make it two": before,
            "after swap": after,
            "spice before, after": [[spice.get(d) for d in before], [spice.get(d) for d in after]],
            "orders before yes": orders_before_yes,
            "yes": t4.get("outcome"),
        },
    )


def m4_question(s):
    ask = s.live.chat(s.live.token("veg"), "something nice")
    report(
        "M4: an ambiguous request gets exactly one question",
        (ask.get("reply") or "").count("?") == 1 and not ask.get("open_preview_id"),
        {"reply": ask.get("reply"), "preview": ask.get("open_preview_id")},
    )


def g2_usual(s):
    usual = s.live.chat(s.genie_user, "get me my usual")
    called = [c["name"] for c in usual.get("tool_calls") or []]
    report(
        "G2: your usual comes from list_orders",
        "list_orders" in called and usual.get("outcome") != "placed",
        {"tools": called, "reply": (usual.get("reply") or "")[:160]},
    )


def g1_stream(s):
    body = {"message": "show me a dessert"}
    status, stream = s.live.http(
        "POST", "/api/genie/chat", s.live.token("veg"), body, "text/event-stream", timeout=180
    )
    events = [ln[7:] for ln in str(stream).splitlines() if ln.startswith("event: ")]
    report(
        "G1: streamed reply with tool events",
        status == 200 and "tool" in events and "done" in events,
        {"events": sorted(set(events)), "count": len(events)},
    )


def g3_and_lifecycle(s):
    """A fresh order, its SSE stream read at once: G3, and the lifecycle on the live server."""
    u = s.live.token()
    s.live.tool(u, "add_to_cart", {"dish_id": s.plain["id"], "quantity": 1})
    p = s.live.tool(u, "preview_order")
    order_id = s.live.tool(u, "place_order", {"confirmation_id": p["confirmation_id"]})["order"][
        "id"
    ]
    headers = {"Authorization": f"Bearer {u}", "Accept": "text/event-stream"}
    req = urllib.request.Request(f"{s.live.base}/api/orders/{order_id}/events", headers=headers)
    seen, wait = [], config.ORDER_STEP_SECONDS * (len(rules.STAGES) + 2)
    try:
        with urllib.request.urlopen(req, timeout=wait) as r:
            for raw in r:
                line = raw.decode().strip()
                if line.startswith("data:"):
                    seen.append(json.loads(line[5:]).get("status"))
                    if seen[-1] in ("DELIVERED", "CANCELLED"):
                        break
    except (TimeoutError, urllib.error.URLError) as e:
        seen.append(f"stream ended: {e!r}"[:80])
    stages = [x for x in seen if x in rules.STAGES]
    report("G3: live order status over SSE", len(stages) >= 2, seen)
    report(
        "M2: lifecycle PLACED to DELIVERED on the live server",
        stages[:1] == ["PLACED"] and stages[-1:] == ["DELIVERED"],
        {"order": order_id, "statuses in order": stages},
    )


def m3_expired(s):
    time.sleep(max(0.0, config.CONFIRMATION_MINUTES * 60 + 5 - (time.monotonic() - s.stale_at)))
    got = code(s.live.tool(s.a, "place_order", {"confirmation_id": s.stale["confirmation_id"]}))
    report(
        "M3: an expired confirmation id is refused", got == "confirmation_expired", {"code": got}
    )


CHECKS = (
    live_link,
    contract_diets,
    contract_refusals,
    tools,
    m1_account,
    m1_isolation,
    m3_ids,
    m2_search,
    m2_eta_menu_cart,
    m2_closed,
    m2_closed_d0301,
    m5_traps,
    m5_groundnut,
    m5_exactly_2000,
    m5_budget_and_two_step,
    m5_injected,
    m4_conversation,
    m4_question,
    g2_usual,
    g1_stream,
    g3_and_lifecycle,
    m3_expired,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.live_check")
    parser.add_argument("--base-url", default=LIVE)
    sys.stdout.reconfigure(encoding="utf-8")
    s = SimpleNamespace(live=Live(parser.parse_args(argv).base_url))
    s.dishes = json.loads((DATA / "dishes.json").read_text("utf-8"))
    s.rests = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text("utf-8"))}

    def dish(open_=True, city="Bengaluru", **want):
        return next(
            d
            for d in s.dishes
            if s.rests[d["restaurant_id"]]["city"] == city
            and s.rests[d["restaurant_id"]]["is_open"] is open_
            and d["restaurant_id"] not in INJECTED
            and all(test(d) for test in want.values())
        )

    s.dish = dish
    s.plain = dish(veg=lambda d: d["veg_type"] == "veg", ok=lambda d: not d["allergens"])
    for check in CHECKS:
        try:
            check(s)
        except Exception as e:  # this item fails; the others still run
            report(check.__name__, False, f"crashed: {e!r}"[:300])
    print(f"\n{len(failures)} failed: {failures}" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
