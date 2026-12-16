"""Owner review of an immutable delivery. Display data never conveys write access."""

import base64
import json
import re
import time
from urllib.parse import urlsplit

from . import core, publication, visual_review, result_routes


def preview(raw, revision):
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) - {"url", "hint", "expires"}:
        raise ValueError("Ungültige Vorschau.")
    url = data.get("url")
    hint = data.get("hint", "")
    if not isinstance(url, str) or not isinstance(hint, str) or len(hint) > 500:
        raise ValueError("URL oder Hinweis fehlt.")
    url = url.replace("{sha}", revision)
    parsed = urlsplit(url)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not parsed.hostname or parsed.username is not None or len(url) > 2048
            or re.search(r"[\\\s\x00-\x1f]", url)
            or not (parsed.scheme == "https" or (local and parsed.scheme == "http"))):
        raise ValueError("Vorschau benötigt HTTPS oder eine lokale Adresse.")
    if "expires" in data and (type(data["expires"]) is not int or data["expires"] <= time.time()):
        return None
    return {"type": "preview", "url": url, "hint": hint, "local": local}


def load(run_id, sha):
    run = core.get("runs", run_id)
    if (not run or run["state"] != "completed" or not run.get("delivery")
            or run["delivery"]["sha"] != sha or not re.fullmatch("[a-f0-9]{40}", sha)):
        raise ValueError("Keine abgeschlossene Lieferung für diesen Stand.")
    if (result_routes.configured(run["flow"]) or "workflow_route" in run) and (
            run.get("release_decision") or {}).get("target") != "complete":
        raise ValueError("Auslieferungsprüfung noch nicht freigegeben.")
    return run


def inspect_result(run_id, sha, scene="", side=""):
    run = load(run_id, sha)
    delivery = run["delivery"]
    if scene:
        spec, images = visual_review.images_for(run)
        if side not in ("before", "after") or not spec or scene not in {p["id"] for p in spec["screenshots"]}:
            raise ValueError("Unbekannte Ansicht.")
        return base64.b64encode(images[scene + "-" + side + ".png"]).decode()
    items = []
    if delivery.get("screenshots"):
        spec, _ = visual_review.images_for(run)
        items.extend({"type": "comparison", "id": pair["id"], "title": pair.get("title") or pair["id"]}
                     for pair in spec["screenshots"])
    items.extend(publication.links(run))
    receipt = core.DATA / "previews" / run_id / (sha + ".json")
    raw = (run.get("harness") or {}).get("preview")
    if re.fullmatch("[a-f0-9]{12}", run_id) and receipt.is_file() and not receipt.is_symlink():
        raw = receipt.read_text()
    if raw and (item := preview(raw, sha)):
        items.append(item)
    policy = publication.validate(run["flow"].get("publish", {}))
    choices = {"accept": "Freigeben", "reject": "Verwerfen"}
    if not run.get("run_inputs"):
        choices["revise"] = "Nacharbeit starten"
    for choice, key in (("accept", "on_accept"), ("reject", "on_reject")):
        effect = policy[key]
        if effect != "record":
            choices[choice] = publication.effect_label(effect)
    return {"items": items, "review": run.get("product_review"), "choices": choices}


def decide(run_id, sha, choice, feedback):
    with core.LOCK:
        run = load(run_id, sha)
        if run.get("product_review"):
            raise ValueError("Dieses Ergebnis wurde bereits beurteilt.")
        policy = publication.validate(run["flow"].get("publish", {}))
        review = {"choice": choice, "sha": sha, "at": time.time()}
        if choice == "revise":
            if not feedback.strip() or len(feedback) > 3000 or run.get("run_inputs"):
                raise ValueError("Für einen Einzelauftrag bitte 1–3000 Zeichen Feedback eingeben.")
            task = run["task"] + "\n\nNacharbeit zur Lieferung " + sha + ":\n" + feedback.strip()
            successor = core.retry_run(run_id, revised_task=task)
            review.update(feedback=feedback.strip(), successor=successor["id"])
        elif choice in ("accept", "reject"):
            effect = policy["on_accept" if choice == "accept" else "on_reject"]
            publication.apply_review(run, effect, choice)
            review["effect"] = effect
        else:
            raise ValueError("Unbekannte Abnahme.")
        run["product_review"] = review
        core.put("runs", run_id, run)
        return review
