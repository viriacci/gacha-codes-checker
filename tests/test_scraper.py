import unittest
from unittest.mock import patch, Mock
import scraper

class ScraperTests(unittest.TestCase):
    def test_invalid_code(self):
        self.assertEqual(scraper.sanitize_code("NEW CODE"), "")
        self.assertEqual(scraper.sanitize_code(" Abc123 "), "Abc123")
    def test_open_api(self):
        response = Mock()
        response.json.return_value = [{"code":"TEST123","rewards":["50 coins"]}]
        with patch.object(scraper, "get_with_retry", return_value=response):
            self.assertEqual(scraper.fetch_open_codes({"open_slug":"nte"}), [("TEST123","• 50 coins",None)])
    def test_invalid_api(self):
        response = Mock()
        response.json.return_value = {"error":"bad"}
        with patch.object(scraper, "get_with_retry", return_value=response):
            self.assertIsNone(scraper.fetch_open_codes({"open_slug":"wuwa"}))
    def test_discord_rejection(self):
        response = Mock(status_code=400)
        with patch.object(scraper.requests, "post", return_value=response):
            with self.assertRaises(RuntimeError):
                scraper.post_webhook({})

    def test_gachafeed_active_history(self):
        html = """<table><tr><th>Code</th><th>Found</th><th>Rewards</th><th>End date</th><th>Status</th></tr>
        <tr><td><code>TEST123</code></td><td>today</td><td>50 coins</td><td>Not stated</td><td>Working</td></tr>
        <tr><td><code>OLD123</code></td><td>yesterday</td><td>100 coins</td><td>Jan 1, 2020</td><td>Reached its end date</td></tr></table>"""
        self.assertEqual(scraper.extract_gachafeed(html), [("TEST123","• 50 coins",None)])
        self.assertIsNone(scraper.extract_gachafeed("<h1>Blocked</h1>"))

    def test_gachafeed_counted_summary(self):
        html = "<p>As of November 26, 2026, there are 2 working Neverness to Everness codes: ABC123 and DEF456.</p>"
        self.assertEqual(scraper.extract_gachafeed(html), [("ABC123",None,None),("DEF456",None,None)])
        self.assertIsNone(scraper.extract_gachafeed(html.replace("2 working","3 working")))
    def test_ntebuild(self):
        html = "<table><tr><th>Code</th><th>Rewards</th><th>Validity</th><th>Status</th></tr><tr><td>ABC123</td><td>50 coins</td><td>TBA</td><td>✓ Working</td></tr></table>"
        self.assertEqual(scraper.extract_ntebuild(html), [("ABC123","• 50 coins",None)])

    def test_group_mentions_and_expiry(self):
        game = {"name":"Test","role_id":"123","color":0}
        payload = scraper.build_group("test",game,[("ABC123",None,"2020-01-01")],False)
        self.assertEqual(payload["allowed_mentions"]["roles"],[])
        self.assertIn("wygasł",payload["embeds"][0]["fields"][0]["value"])
    def test_private_notice_never_uses_public_webhook(self):
        with patch.object(scraper,"ADMIN_WEBHOOK_URL",None), patch.object(scraper,"post_webhook") as send:
            scraper.private_notice("test")
            send.assert_not_called()

    def test_silver_archive_keeps_deadline_region_and_only_active(self):
        html = """
        <div class="tickets">
          <article data-status="open"><h2><code>Launch123</code></h2>
            <div class="dates">Expires 21 Dec 2026, 23:59 UTC+8</div>
            <ul class="prizes"><li>×100 Crystal</li></ul></article>
          <article data-status="open"><h2><code>JPOOH</code></h2>
            <div class="dates">Asia server · Other regions unconfirmed No expiry announced</div></article>
          <article data-status="expired"><h2><code>OLD123</code></h2></article>
          <article data-status="upcoming"><h2><code>SOON123</code></h2></article>
        </div>"""
        result = scraper.extract_silver_archive(html)
        self.assertEqual(result[0], ("LAUNCH123", "• ×100 Crystal", "2026-12-21T23:59:00+08:00"))
        self.assertEqual(result[1], ("JPOOH", "Serwer Azja; pozostałe regiony niepotwierdzone.", None))
        self.assertEqual(len(result), 2)
        self.assertIsNone(scraper.extract_silver_archive(html.replace("No expiry announced", "").replace("Expires 21 Dec 2026, 23:59 UTC+8", "Expires soon")))

    def test_silver_falls_back_no_role_and_no_early_codes(self):
        fallback = Mock(status_code=200, text="""
          <article data-code-card data-state="active" data-until="">
            <button data-copy="silvertest">Copy</button>
            <div class="code__prize"><ul><li>100 Crystal</li></ul></div></article>
          <article data-code-card data-state="active" data-from="2099-01-01T00:00:00Z" data-until="">
            <button data-copy="FUTURE123">Copy</button></article>""")
        game = scraper.GAMES["silver_palace"]
        with patch.object(scraper, "get_with_retry", side_effect=[Mock(status_code=403), fallback]) as get:
            result = scraper.collect_codes("silver_palace", game)
        self.assertEqual(result, [("SILVERTEST", "• 100 Crystal", None)])
        self.assertEqual(get.call_count, 2)
        payload = scraper.build_group("silver_palace", game, result)
        self.assertEqual(payload["allowed_mentions"], {"parse": [], "roles": []})
        self.assertNotIn("<@&", payload["content"])
        self.assertIn("https://silverpalace.elementagames.com/special/gift/?code=SILVERTEST",
                      payload["embeds"][0]["fields"][0]["value"])

    def test_silver_known_inactive_list_is_not_outage(self):
        self.assertEqual(scraper.extract_silver_life('<article data-code-card data-state="expired"></article>'), [])
        self.assertIsNone(scraper.extract_silver_life('<html>Unexpected error</html>'))

    def test_uniform_cards_for_all_games(self):
        for game_key, game in scraper.GAMES.items():
            with self.subTest(game=game_key):
                codes = [
                    ("ABC123", "• 50 coins\n - 2 tickets", "2099-01-01T10:00:00+08:00"),
                    ("OLD123", None, "2020-01-01"),
                ]
                payload = scraper.build_group(game_key, game, codes)
                embed = payload["embeds"][0]
                self.assertIn(game["name"], embed["title"])
                self.assertEqual(embed["color"], game["color"])
                self.assertEqual(embed["footer"]["text"], "Gacha Codes  •  2 kody")
                first, second = embed["fields"]
                self.assertEqual((first["name"], second["name"]), ("01 · Kod", "02 · Kod"))
                self.assertIn("`ABC123`\n**Nagrody**\n• 50 coins\n• 2 tickets", first["value"])
                self.assertIn("**Ważność:** <t:", first["value"])
                self.assertIn("Kod wygasł", second["value"])
                self.assertNotIn("Odbierz kod", second["value"])
                self.assertIn("Odbierz kod" if game.get("redeem_base") else "Wpisz kod w grze", first["value"])
                role = game.get("role_id")
                self.assertEqual(payload["content"], f"<@&{role}>" if role else "")
                self.assertEqual(payload["allowed_mentions"]["roles"], [role] if role else [])

    def test_large_rewards_keep_field_and_embed_inside_webhook_limits(self):
        g = scraper.GAMES["silver_palace"]
        codes = [("X" * 100, "🌑" * 3000, "2099-01-01T10:00:00+00:00")] * 5
        e = scraper.build_group("silver_palace", g, codes)["embeds"][0]
        size = lambda x: len(x.encode("utf-16-le")) // 2
        fields = e["fields"]
        self.assertTrue(all(size(f["value"]) <= 1024 and "Odbierz kod" in f["value"] for f in fields))
        self.assertLessEqual(sum(size(f["name"]) + size(f["value"]) for f in fields)
                             + size(e["title"]) + size(e["footer"]["text"]), 6000)
