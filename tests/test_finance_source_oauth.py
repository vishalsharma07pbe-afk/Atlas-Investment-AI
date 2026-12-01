import unittest
from urllib.parse import parse_qs, urlsplit, urlencode
from scripts.finance_source_oauth import Enrollment, refresh_grant, revoke_google, PROVIDERS, Rejected

class SourceOAuthTest(unittest.TestCase):
    def grant(self, provider, **overrides):
        return {"token_type":"Bearer","scope":PROVIDERS[provider][2],"access_token":"synthetic-access","refresh_token":"synthetic-refresh","expires_in":3600,**overrides}

    def test_pkce_state_scope_and_one_time_exchange(self):
        for provider in PROVIDERS:
            session=Enrollment.begin(provider,"synthetic-client","http://127.0.0.1:54321/atlas-finance-oauth",now=10)
            query=parse_qs(urlsplit(session.url()).query)
            self.assertEqual(query["code_challenge_method"],["S256"])
            self.assertEqual(query["scope"],[PROVIDERS[provider][2]])
            self.assertNotIn(session.verifier,session.url())
            callback=session.redirect+"?"+urlencode({"code":"test-code","state":session.state})
            def transport(url,form):
                self.assertEqual(url,PROVIDERS[provider][1])
                self.assertEqual(form["code_verifier"],session.verifier)
                return self.grant(provider)
            grant=session.exchange(callback,transport=transport,now=11,wall=1000)
            self.assertEqual(grant["expires_at"],4600)
            with self.assertRaises(Rejected):
                session.exchange(callback,transport=transport,now=12)

    def test_wrong_state_and_unexpected_scope_fail_closed(self):
        session=Enrollment.begin("gmail","client","http://127.0.0.1:54321/atlas-finance-oauth",now=10)
        with self.assertRaises(Rejected):
            session.exchange(session.redirect+"?code=code&state=wrong",transport=lambda *_:self.fail("network"),now=11)
        with self.assertRaises(Rejected):
            Enrollment.begin("gmail","client","https://example.test/atlas-finance-oauth")
        session=Enrollment.begin("gmail","client","http://127.0.0.1:54321/atlas-finance-oauth",now=10)
        with self.assertRaises(Rejected):
            session.exchange(session.redirect+"?code=code&state="+session.state,transport=lambda *_:self.grant("gmail",scope="https://mail.google.com/"),now=11)

    def test_refresh_rotation_and_revocation(self):
        for provider in PROVIDERS:
            grant={"provider":provider,"scope":PROVIDERS[provider][2],"access_token":"old","refresh_token":"old-refresh","expires_at":0}
            renewed=refresh_grant(grant,"client",transport=lambda *_:self.grant(provider,refresh_token="rotated"),wall=100)
            self.assertEqual(renewed["refresh_token"],"rotated")
            self.assertEqual(renewed["expires_at"],3700)
            with self.assertRaises(Rejected):
                refresh_grant(grant,"client",transport=lambda *_:self.grant(provider,scope="Mail.ReadWrite"))
        seen=[]
        revoke_google({"provider":"gmail","refresh_token":"synthetic-refresh"},lambda u,f:seen.append((u,f)))
        self.assertEqual(seen,[("https://oauth2.googleapis.com/revoke",{"token":"synthetic-refresh"})])
        with self.assertRaises(Rejected):
            revoke_google({"provider":"outlook","refresh_token":"synthetic-refresh"},lambda *_:self.fail("network"))

if __name__=="__main__":
    unittest.main()
