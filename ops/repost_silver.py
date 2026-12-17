"""One-shot replacement of two explicitly supplied Silver Palace webhook messages."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import requests
import scraper

OLD_CODES = (
    {"SILVERPALACE1214", "SP1214", "SP777", "SP888", "SILVERGIFT"},
    {"SILVERPALACESPB", "JPOOH"},
)
ROLE = "1583177145830739999"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def discord_call(method, url, payload=None):
    try:
        # Never log a credential-bearing URL or retry ambiguous write results.
        response = requests.request(method, url, json=payload, timeout=20, allow_redirects=False)
    except requests.RequestException:
        raise RuntimeError(f"Discord {method}: wynik połączenia niepewny; nie ponawiaj bez kontroli.") from None
    require(200 <= response.status_code < 300, f"Discord {method}: HTTP {response.status_code}")
    return response.json() if response.content else None


def replacements(spec, state, call=discord_call):
    webhook = scraper.WEBHOOK_URL or ""
    parts = urlsplit(webhook)
    require(parts.scheme == "https" and parts.hostname in {"discord.com", "discordapp.com", "canary.discord.com"}
            and re.fullmatch(r"/api(?:/v\d+)?/webhooks/\d+/[A-Za-z0-9_-]+/?", parts.path),
            "Nie rozpoznano adresu skonfigurowanego webhooka.")
    base = webhook.split("?")[0].rstrip("/")
    old = spec["messages"]
    require(len(old) == 2 and len(set(old)) == 2 and all(re.fullmatch(r"\d{17,20}", x) for x in old),
            "Niewłaściwe identyfikatory wymiany wiadomości.")
    key = ",".join(old)
    require(key not in state.get("_silver_reposts", {}), "Wymiana już była rozpoczęta; nie ponawiam automatycznie.")
    existing = call("GET", base)
    channel = existing.get("channel_id", "")
    require(re.fullmatch(r"\d{17,20}", channel), "Webhook nie potwierdził kanału.")
    for message_id, expected in zip(old, OLD_CODES):
        msg = call("GET", f"{base}/messages/{message_id}")
        require(msg.get("id") == message_id and msg.get("channel_id") == channel and
                msg.get("webhook_id") == existing.get("id"), "Wiadomość nie należy do tego webhooka.")
        embeds = msg.get("embeds", [])
        require(embeds and all("Silver Palace" in card.get("title", "") for card in embeds),
                "To nie jest stara karta Silver Palace.")
        body = json.dumps(embeds, ensure_ascii=False).upper()
        found = {c for c in set.union(*OLD_CODES) if re.search(r"(?<![A-Z0-9_-])" + c + r"(?![A-Z0-9_-])", body)}
        require(found == expected, "Kody w starej wiadomości nie zgadzają się z zatwierdzonym zestawem.")

    game = scraper.GAMES["silver_palace"]
    require(game.get("role_id") == ROLE, "Rola Silver Palace nie jest skonfigurowana.")
    active = scraper.collect_codes("silver_palace", game)
    require(active is not None, "Źródło kodów nie odpowiedziało.")
    code_map = {row[0].upper(): row for row in active}
    expected = set(OLD_CODES[0]) | {"SILVERPALACESPB"}
    require(expected.issubset(code_map), "Nie wszystkie stare kody są nadal źródłowo aktywne. Nie zmieniono kanału.")
    checked = [code_map[c] for c in
               ["SILVERPALACE1214", "SP1214", "SP777", "SP888", "SILVERGIFT", "SILVERPALACESPB"]]
    history = state.setdefault("_silver_reposts", {}).setdefault(key, {"new": [], "deleted": []})
    scraper.save_state(state)
    for i in range(0, len(checked), scraper.CODES_PER_MESSAGE):
        batch = checked[i:i + scraper.CODES_PER_MESSAGE]
        payload = scraper.build_group("silver_palace", game, batch, ping=(i == 0))
        sent = call("POST", base + "?wait=true", payload)
        message_id = sent.get("id", "")
        require(re.fullmatch(r"\d{17,20}", message_id) and sent.get("channel_id") == channel,
                "Nie otrzymano poprawnego potwierdzenia wysyłki; stare karty pozostawiono.")
        history["new"].append(message_id)
        if i == 0:
            print("Wzmianka roli w odpowiedzi Discorda: " + ("tak" if ROLE in sent.get("mention_roles", []) else "niepotwierdzona"), flush=True)
        if any(scraper.expiry_date(entry[2]) for entry in batch):
            state.setdefault("_messages", {})[message_id] = {"game": "silver_palace", "codes": batch, "expired": []}
        scraper.save_state(state)
        print(f"Discord zaakceptował nową wiadomość: {message_id}", flush=True)

    for message_id in old:
        call("DELETE", f"{base}/messages/{message_id}")
        history["deleted"].append(message_id)
        state.get("_messages", {}).pop(message_id, None)
        scraper.save_state(state)
        print(f"Usunięto stary wpis: {message_id}", flush=True)
    state["silver_palace"] = sorted(set(state["silver_palace"]) - {"JPOOH"})
    scraper.save_state(state)
    require(len(history["new"]) == 2 and len(history["deleted"]) == 2, "Wymiana niepełna.")


if __name__ == "__main__":
    try:
        replacements(json.loads(Path(sys.argv[1]).read_text()), scraper.load_state())
    except (RuntimeError, ValueError, KeyError) as err:
        print(str(err), file=sys.stderr)
        sys.exit(1)
