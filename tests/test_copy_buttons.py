import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import scraper


class CopyButtons(unittest.TestCase):
    def test_all_games_active_and_expired_have_correct_links(self):
        for key, game in scraper.GAMES.items():
            with self.subTest(game=key):
                payload = scraper.build_group(key, game, [
                    ("Case_123-ABC", "", None), ("OLD321", "", "2020-01-01")
                ])
                buttons = payload["components"][0]["components"]
                self.assertEqual(len(buttons), 2)
                for btn, expected in zip(buttons, ["Case_123-ABC", "OLD321"]):
                    url = urlsplit(btn["url"])
                    self.assertEqual(url.scheme, "https")
                    self.assertFalse(url.query)
                    self.assertEqual(parse_qs(url.fragment), {"game": [key], "code": [expected]})
                    self.assertEqual((btn["type"], btn["style"]), (2, 5))
                    self.assertNotIn("custom_id", btn)

    def test_legacy_large_batch_and_invalid_code(self):
        codes = [("X" * 98 + str(i), "", None) for i in range(7)]
        codes.insert(2, ("bad code", "", None))
        result = scraper.build_group("genshin", scraper.GAMES["genshin"], codes)
        rows = [r["components"] for r in result["components"]]
        self.assertEqual(list(map(len, rows)), [5, 2])
        self.assertEqual(len(result["embeds"]), 7)
        self.assertTrue(all(len(b["label"]) <= 80 for row in rows for b in row))

    def test_component_opt_in_preserves_wait_and_thread(self):
        response = Mock(status_code=200)
        payload = {"components": [{"type": 1}]}
        with patch.object(scraper.requests, "post", return_value=response) as post, patch.object(
            scraper.requests, "patch", return_value=response
        ) as edit:
            url = "https://discord.com/api/webhooks/demo/token?wait=true&thread_id=1&with_components=false"
            scraper.post_webhook(payload, url)
            scraper.post_webhook(payload, url, "PATCH")
        for request in [post, edit]:
            params = parse_qs(urlsplit(request.call_args.args[0]).query)
            self.assertEqual(params, {"wait": ["true"], "thread_id": ["1"], "with_components": ["true"]})

    def test_copy_only_backfill_never_pings_and_is_idempotent(self):
        state = {"_messages": {"123": {
            "codes": [("ABC123", "", "2099-01-01")], "game": "silver_palace", "expired": []
        }}}
        with patch.object(scraper, "WEBHOOK_URL", "https://discord.com/api/webhooks/demo/token"), patch.object(
            scraper, "post_webhook"
        ) as post:
            scraper.expire_messages(state)
            scraper.expire_messages(state)
        post.assert_called_once()
        p, _, method = post.call_args.args
        self.assertEqual(method, "PATCH")
        self.assertNotIn("content", p)
        self.assertEqual(p["allowed_mentions"], {"parse": [], "roles": []})
        self.assertIn("components", p)

    def test_backfill_failed_edit_can_retry_without_marking(self):
        state = {"_messages": {"123": {
            "codes": [("ABC123", "", "2099-01-01")], "game": "silver_palace", "expired": []
        }}}
        with patch.object(scraper, "WEBHOOK_URL", "https://discord.com/api/webhooks/demo/token"), patch.object(
            scraper, "post_webhook", side_effect=[RuntimeError("Discord HTTP 503"), Mock()]
        ) as post:
            scraper.expire_messages(state)
            self.assertNotIn("copy_buttons", state["_messages"]["123"])
            scraper.expire_messages(state)
        self.assertEqual(state["_messages"]["123"]["copy_buttons"], 1)
        self.assertEqual(post.call_count, 2)
