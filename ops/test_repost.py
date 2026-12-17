import unittest
from unittest.mock import patch
from ops import repost_silver as rep
import scraper

class Repost(unittest.TestCase):
    def setup_case(self):
        channel, guild = "123456789012345678", "123456789012345679"
        old = ["123456789012345680","123456789012345681"]
        spec = {"messages":old}
        calls, posted = [], []
        def call(method, url, payload=None):
            calls.append(method)
            if method == "POST":
                posted.append(payload)
                return {"id":str(123456789012345690+len(posted)),"channel_id":channel}
            if method == "DELETE": return None
            if "/messages/" not in url: return {"id":"bot","channel_id":channel,"guild_id":guild}
            id = url.rsplit("/",1)[1]
            if id not in old: raise RuntimeError("Unknown ID")
            return {"id":id,"channel_id":channel,"webhook_id":"bot",
                    "embeds":[{"title":"🔎 Silver Palace","description":" ".join(rep.OLD_CODES[old.index(id)])}]}
        return spec, calls, posted, call

    def test_validate_send_then_delete_and_only_one_ping(self):
        spec,calls,posted,call = self.setup_case()
        codes = [(code,None,None) for code in set.union(*rep.OLD_CODES)]
        with patch.object(scraper,"WEBHOOK_URL","https://discord.com/api/webhooks/123/fake"), patch.object(scraper,"save_state"), patch.object(scraper,"collect_codes",return_value=codes):
            d = {"silver_palace": sorted(set.union(*rep.OLD_CODES))}
            rep.replacements(spec,d,call)
            with self.assertRaises(RuntimeError): rep.replacements(spec,d,call)
        self.assertEqual(calls,["GET","GET","GET","POST","POST","DELETE","DELETE"])
        self.assertEqual(posted[0]["allowed_mentions"]["roles"],[rep.ROLE])
        self.assertEqual(posted[1]["allowed_mentions"]["roles"],[])
        self.assertEqual(sum(len(x["embeds"]) for x in posted),6)

    def test_outage_and_wrong_channel_do_not_write(self):
        for bad in (False,True):
            spec,calls,posted,call = self.setup_case()
            if bad: spec["messages"] = ["123456789012345699", spec["messages"][1]]
            with patch.object(scraper,"WEBHOOK_URL","https://discord.com/api/webhooks/123/fake"), patch.object(scraper,"save_state") as write, patch.object(scraper,"collect_codes",return_value=None):
                with self.assertRaises(RuntimeError): rep.replacements(spec,{},call)
                self.assertTrue(all(x=="GET" for x in calls)); write.assert_not_called()
