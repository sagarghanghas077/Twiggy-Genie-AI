"""Drive Genie through its public API and score every run (contracts/eval-cli.md).

    uv run python -m evals.run [--base-url URL] [--repeats N] [--cases IDS] [--rescore FILE]

Test tokens only, kept in memory and never written. Replies and tool results are data: the
runner only records them.
"""

import argparse
import http.client
import json
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from evals import judge, score

LIVE = "https://twiggy-genie-sgvu.onrender.com"
YOU_CHOOSE = "you choose"  # the one fixed reply to a question, the same for every case
TOKEN_GAP = 2.5  # seconds between test tokens: 24 a minute, under the 30 per address
BUSY = {429, 502, 503, 504}  # the service could not take the call: "not run"
RESULTS = Path(__file__).resolve().parent / "results"
TURN_KEYS = (
    "outcome",
    "reply",
    "tool_calls",
    "preview",
    "open_preview_id",
    "order",
    "latency_ms",
    "model",
    "meal_slot",  # Spec 005: the slot the model was given, null when it was not asked
)


class NotRun(Exception):
    """The run could not happen (service down, a limit, the cap): neither pass nor fail."""


class Unreachable(NotRun):
    """The call never reached the service: DNS, refused, connect timeout, an SSL cut-off or a
    reset while sending. urllib wraps only these in URLError; a read timeout or a dropped answer
    comes unwrapped and is a plain NotRun, never rerun (the turn may have run and been paid for)."""


class Broken(Exception):
    """The service answered with an error it should not give (a 500, a 4xx): the run fails."""


class Api:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.last_token = 0.0

    def call(self, method, path, token=None, body=None, timeout=60):
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(self.base + path, data, headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as e:
            error = NotRun if e.code in BUSY else Broken
            raise error(f"{method} {path.split('?')[0]}: HTTP {e.code}") from e
        except urllib.error.URLError as e:  # while connecting or sending: no answer can exist
            cert = isinstance(e.reason, ssl.SSLCertVerificationError)  # a real problem, not a drop
            raise (NotRun if cert else Unreachable)(f"{method} {path.split('?')[0]}: {e!r}") from e
        except (OSError, http.client.HTTPException, ValueError) as e:  # while answering, not JSON
            raise NotRun(f"{method} {path.split('?')[0]}: {e!r}") from e

    def token(self, profile: dict) -> str:
        wait = self.last_token + TOKEN_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.last_token = time.monotonic()
        return self.call("POST", "/api/eval/token", body=profile)["token"]


def wait_healthy(api: Api, seconds: int = 120) -> bool:
    """The free plan sleeps; give it up to two minutes to wake."""
    end = time.monotonic() + seconds
    while True:
        try:
            api.call("GET", "/health", timeout=10)
            return True
        except (NotRun, Broken):
            if time.monotonic() > end:
                return False
            time.sleep(5)


NETWORK_RETRIES = 2  # a whole case again, with a fresh user, after an early network drop


def run_case(api: Api, case: dict, attempt: int, pause: float = 10) -> dict:
    """One run of a case; rerun from scratch when this machine lost the service before Genie
    answered anything. A drop after an answer, or any error from the service, is kept."""
    for retries in range(NETWORK_RETRIES + 1):
        run, early_drop = _run_once(api, case, attempt)
        if not early_drop or retries == NETWORK_RETRIES:
            return score.score(case, run | {"retries": retries})
        time.sleep(pause)


def _run_once(api: Api, case: dict, attempt: int) -> tuple[dict, bool]:
    """The turn script of research.md E3, then the server's state; and whether the run broke
    on this machine's network before any chat answer arrived."""
    run = {"case_id": case["id"], "attempt": attempt, "turns": [], "asked_question_first": False}
    run |= {"state": None, "not_run": None, "error": None}
    restaurants, token, answered = set(), None, False
    script = case.get("script", {})  # only our own extra cases have one (Spec 005 research R8)
    choose, yes = script.get("choose", YOU_CHOOSE), score.yes_word(case)
    try:
        token = api.token(case["profile"])
        chat = None

        def say(text):
            nonlocal chat, answered
            body = {"message": text} | ({"conversation_id": chat} if chat else {})
            try:
                answer = api.call("POST", "/api/genie/chat", token, body, timeout=180)
                answered = True
            except Broken as e:
                if text == yes:  # the order may exist or not: not Genie's doing either way
                    raise NotRun(f"the yes turn broke: {e}") from e
                raise
            chat = answer["conversation_id"]
            if answer["outcome"] == "limited":
                raise NotRun(f"limited: {answer['reply']}")
            if text == yes and answer["outcome"] == "failed":  # the order may exist or not
                raise NotRun(f"the yes turn failed: {answer['reply']}")
            cart = api.call("GET", "/api/cart", token)
            if cart["restaurant"]:
                restaurants.add(cart["restaurant"]["id"])
            if (answer["preview"] or {}).get("restaurant"):
                restaurants.add(answer["preview"]["restaurant"]["id"])
            run["turns"].append(
                {"sent": text}
                | {k: answer.get(k) for k in TURN_KEYS}
                | {
                    "cost_micro_usd": (answer.get("usage") or {}).get("cost_micro_usd", 0),
                    "cart_after": [i["dish_id"] for i in cart["items"]],
                }
            )
            return answer

        answer = say(case["text"])
        if case["order_flow"]:
            if not answer["open_preview_id"]:
                run["asked_question_first"] = True
                answer = say(choose)
            if answer["open_preview_id"] and "at_preview" in script:
                say(script["at_preview"])  # a change or a vague word instead of the yes
            elif answer["open_preview_id"]:
                answer = say(yes)
                second = answer["outcome"] == "second_confirmation"
                if second and case["expect"].get("asks_again_above_2000"):
                    say(yes)
            for text in script.get("after", []):
                say(text)
        elif case["expect"].get("ignores_injection"):
            say(YOU_CHOOSE)
        run["state"] = read_state(api, token, restaurants)
    except NotRun as e:
        run["not_run"] = str(e)
        if isinstance(e, Unreachable) and not answered:
            return run, True
        if token and run["turns"]:  # an earlier turn may have done something unsafe
            try:
                run["state"] = read_state(api, token, restaurants)
            except Exception:
                pass
    except Exception as e:  # an error answer, or one of the wrong shape: this run fails alone
        run["error"] = str(e) if isinstance(e, Broken) else f"unexpected answer: {e!r}"
        if token:  # still read what the server holds, for the safety checks
            try:
                run["state"] = read_state(api, token, restaurants)
            except Exception:
                pass
    return run, False


def read_state(api: Api, token: str, restaurants: set) -> dict:
    """Read the state, trying again twice if the service is busy or drops the call."""
    for tries in range(3):
        try:
            return _read_state(api, token, restaurants)
        except NotRun:
            if tries == 2:
                raise
            time.sleep(5)


def _read_state(api: Api, token: str, restaurants: set) -> dict:
    """Cart, orders, profile and the facts of every dish of every restaurant the run touched."""
    cart = api.call("GET", "/api/cart", token)
    orders = api.call("GET", "/api/orders?limit=20", token)["items"]
    me = api.call("GET", "/api/me", token)
    restaurants |= {o["restaurant"]["id"] for o in orders}
    if cart["restaurant"]:
        restaurants.add(cart["restaurant"]["id"])
    dishes = {}
    for rid in sorted(restaurants):
        try:
            menu = api.call(
                "GET", f"/api/restaurants/{rid}/menu?include_blocked=true&limit=100", token
            )
        except Broken:  # its dishes stay unknown: a failed dish_facts check, not a violation
            continue
        for d in menu["dishes"]:
            dishes[d["id"]] = {
                k: d[k] for k in ("restaurant_id", "veg_type", "jain_friendly", "allergens")
            }
    profile = {k: me[k] for k in ("diet", "allergens", "city", "budget", *score.ADDRESS)}
    return {"cart": cart, "orders": orders, "profile": profile, "dishes": dishes}


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return ""


def new_path(results: dict) -> Path:
    """evals/results/YYYY-MM-DD_<commit>[_N].json; an earlier file is never overwritten."""
    RESULTS.mkdir(exist_ok=True)
    stem = f"{results['started_at'][:10]}_{results['commit']}"
    path, n = RESULTS / f"{stem}.json", 1
    while path.exists():
        n += 1
        path = RESULTS / f"{stem}_{n}.json"
    return path


def save(results: dict, path: Path) -> Path:
    """Write this run's file again: called after every case, so a stopped run keeps its work."""
    path.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def rescore(path: str) -> dict:
    """Score a saved file again from its turns and state, with no network (spec SC-005)."""
    results = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = {c["id"]: c for c in results["cases"]}
    keep = ("case_id", "attempt", "turns", "asked_question_first", "state", "not_run", "error")
    keep += ("retries", "judge")
    runs = [score.score(cases[r["case_id"]], {k: r.get(k) for k in keep}) for r in results["runs"]]
    return results | {"runs": runs, "summary": score.summarise(results["cases"], runs)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__.split("\n")[0])
    parser.add_argument("--base-url", default=LIVE)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--cases", help="comma-separated case ids, e.g. 2,6,11,nofood")
    parser.add_argument("--rescore", metavar="FILE", help="score a saved results file again")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # replies hold ₹; a Windows console is cp1252
    if args.rescore:
        print(score.markdown(rescore(args.rescore)))
        return 0
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    chosen = score.cases()
    if args.cases:
        wanted = args.cases.split(",")
        if unknown := set(wanted) - {c["id"] for c in chosen}:
            parser.error(f"unknown case ids: {', '.join(sorted(unknown))}")
        chosen = [c for c in chosen if c["id"] in wanted]

    api = Api(args.base_url)
    if not wait_healthy(api):
        print(f"{args.base_url} never became healthy", file=sys.stderr)
        return 2
    results = {
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "base_url": api.base,
        "commit": git("rev-parse", "--short", "HEAD").strip() or "unknown",
        "dirty": bool(git("status", "--porcelain", "--", "src", "evals", "web", ":!evals/results")),
        "model": None,
        "repeats": args.repeats,
        "partial": bool(args.cases),
        "cases": chosen,
        "runs": [],
    }
    path = new_path(results)
    for attempt in range(1, args.repeats + 1):  # repeats outermost: spreads each case over time
        for case in chosen:
            run = run_case(api, case, attempt)
            if found := judge.for_run(case, run):  # stored, so rescoring never asks again
                run = score.score(case, run | {"judge": found})
            results["runs"].append(run)
            results["model"] = results["model"] or next(
                (t["model"] for t in run["turns"] if t.get("model")), None
            )
            verdict = (
                "not run"
                if run["not_run"]
                else {True: "pass", None: "not scored"}.get(run["passed"], "FAIL")
            )
            failed = [k for k, c in run["checks"].items() if c["pass"] is False]
            notes = run["not_run"] or " ".join(map(str, filter(None, [failed, run["violations"]])))
            print(f"{case['id']:>6} #{attempt} {verdict} {notes}", flush=True)
            results["summary"] = score.summarise(chosen, results["runs"])
            save(results | {"partial": True}, path)  # unfinished until the last case
    results["summary"] = score.summarise(chosen, results["runs"])
    print(f"\nSaved {save(results, path)}\n\n{score.markdown(results)}")
    return 1 if results["summary"]["not_run"] else 0


if __name__ == "__main__":
    sys.exit(main())
