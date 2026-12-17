"""One authorized preview; a failed/ambiguous Discord write is not retried."""
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import requests

from config import GAMES
from scraper import WEBHOOK_URL, build_group, load_state, post_webhook

ROOT = Path(__file__).resolve().parents[1]
HEADER = "**Podgląd nowych kart Gacha Codes** • po jednym prawdziwym kodzie na grę"

def make_payload(state):
    previous = state["_silver_reposts"]["1583175398483566725,1583175405324476567"]["new"][0]
    silver = next(row for row in state["_messages"][previous]["codes"] if row[0] == "SILVERPALACE1214")
    examples = [
        ("silver_palace", silver),
        ("genshin", ("GENSHINGIFT", "50 × Primogem\n3 × Hero’s Wit", None)),
        ("wuwa", ("WUTHERINGGIFT", "50 × Astrite\n2 × Premium Resonance Potion\n2 × Medium Energy Core\n2 × Medium Sealed Tube\n10,000 × Shell Credit", None)),
        ("hsr", ("STARRAILGIFT", "50 × Stellar Jade\n2 × Traveler’s Guide\n5 × Bottled Soda\n10,000 × Credit", None)),
        ("zzz", ("ZENLESSGIFT", "50 × Polychrome\n2 × Official Investigator Log\n3 × W-Engine Power Supply\n1 × Bangboo Algorithm Module", None)),
        ("nte", ("FINALE1223", "100 × Annulith\n2 × Elite Hunter Guide\n2 × Chaotic Dye\n12,000 × Beetle Coin", "2026-12-14")),
    ]
    embeds = [build_group(key, GAMES[key], [row], ping=False)["embeds"][0]
              for key, row in examples]
    assert len(embeds) == 6 and len({e["thumbnail"]["url"] for e in embeds}) == 6
    assert len(json.dumps(embeds, ensure_ascii=False)) < 6000
    return previous, {"content": HEADER, "embeds": embeds, "allowed_mentions": {"parse": [], "roles": [], "users": []}}

def check_icons(embeds):
    for embed in embeds:
        url = embed["thumbnail"]["url"]
        expected = hashlib.sha256((ROOT / "icons" / url.rsplit("/", 1)[-1]).read_bytes()).digest()
        for attempt in range(5):
            try:
                response = requests.get(url, timeout=10)
                if response.ok and hashlib.sha256(response.content).digest() == expected:
                    break
            except requests.RequestException:
                pass
            time.sleep(3)
        else:
            raise RuntimeError("Published icon did not match repository")

def main():
    previous, payload = make_payload(load_state())
    if "--dry-run" in sys.argv:
        print(json.dumps(payload, ensure_ascii=False))
        return
    if not WEBHOOK_URL or not re.fullmatch(r"https://discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+", WEBHOOK_URL):
        raise RuntimeError("Missing or unexpected Discord webhook configuration")
    check_icons(payload["embeds"])
    try:
        old = requests.get(WEBHOOK_URL + "/messages/" + previous, timeout=10)
    except requests.RequestException:
        raise RuntimeError("Could not verify Discord destination") from None
    if old.status_code != 200 or not old.json().get("channel_id"):
        raise RuntimeError("Could not confirm this webhook owns the previous Silver Palace post")
    reply = post_webhook(payload, url=WEBHOOK_URL + "?wait=true").json()
    if reply.get("channel_id") != old.json()["channel_id"] or len(reply.get("embeds", [])) != 6 or reply.get("mention_roles"):
        raise RuntimeError("Discord preview receipt did not match; do not retry")
    print("DISCORD_PREVIEW_MESSAGE_ID=" + reply["id"])

if __name__ == "__main__":
    main()
