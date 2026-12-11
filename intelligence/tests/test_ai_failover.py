import unittest
from unittest.mock import patch
from app import ai_failover as ai

class AIFailoverTests(unittest.TestCase):
    def test_default_is_offline(self):
        with patch.dict("os.environ",{"ATLAS_OLLAMA_ENABLED":"false","ATLAS_EXTERNAL_AI_ALLOWED":"false",
                                      "ATLAS_AI_PROVIDER_ORDER":"OLLAMA,GEMINI,GROQ"},clear=False):
            result=ai.analyze_market({"symbol":"RELIANCE","price_change_pct":1.2})
            self.assertEqual(result["status"],"UNAVAILABLE")
            self.assertTrue(all(a["status"]=="DISABLED" for a in result["attempts"]))
    def test_rejects_sensitive_fields(self):
        for data in ({"symbol":"AAPL","account_id":"123"},
                     {"symbol":"AAPL","news_summary":"access_token=secret"},
                     {"symbol":"AAPL","price_change_pct":float("nan")}):
            with self.assertRaises(ValueError):
                ai.analyze_market(data)
    def test_local_fallback_to_groq(self):
        env={"ATLAS_AI_PROVIDER_ORDER":"OLLAMA,GROQ","ATLAS_OLLAMA_ENABLED":"true",
             "ATLAS_EXTERNAL_AI_ALLOWED":"true","ATLAS_GROQ_ENABLED":"true","GROQ_API_KEY":"test"}
        def fake_generate(provider,prompt):
            if provider=="OLLAMA":
                raise ai.AIProviderError("UNAVAILABLE")
            self.assertNotIn("account_id",prompt)
            return "{\"action\":\"HOLD\",\"confidence\":0.6,\"target_1\":null,\"target_2\":null,\"stop_loss\":null,\"holding_horizon\":\"SWING\",\"pros\":[\"Market liquidity\"],\"cons\":[\"Trend uncertain\"]}"
        with patch.dict("os.environ",env,clear=False),patch.object(ai,"_generate",side_effect=fake_generate),patch.object(ai.ai_budgets,"reserve",return_value=True):
            result=ai.analyze_market({"symbol":"AAPL","sector":"Technology"})
            self.assertEqual(result["provider"],"GROQ")
            self.assertEqual(result["attempts"][0]["status"],"FAILED")
    def test_paid_providers_blocked(self):
        env={"ATLAS_EXTERNAL_AI_ALLOWED":"true","ATLAS_OPENAI_ENABLED":"true",
             "OPENAI_API_KEY":"test","ATLAS_PAID_AI_ALLOWED":"false"}
        with patch.dict("os.environ",env,clear=False):
            self.assertFalse(ai._enabled("OPENAI"))
    def test_ollama_endpoint_is_local_and_configurable_for_docker(self):
        with patch.dict("os.environ",{"ATLAS_OLLAMA_URL":"http://host.docker.internal:11434"},clear=False):
            self.assertEqual(ai._ollama_url(),"http://host.docker.internal:11434")
        with patch.dict("os.environ",{"ATLAS_OLLAMA_URL":"https://example.test/ollama"},clear=False):
            with self.assertRaises(ai.AIProviderError):
                ai._ollama_url()
    def test_openai_uses_responses_api_without_storage(self):
        response={"output":[{"type":"message","content":[
            {"type":"output_text","text":"safe result"}]}]}
        env={"OPENAI_API_KEY":"test","ATLAS_OPENAI_MODEL":"gpt-4.1-mini"}
        with patch.dict("os.environ",env,clear=False),patch.object(ai,"_post",return_value=response) as post:
            self.assertEqual(ai._generate("OPENAI","prompt"),"safe result")
        self.assertEqual(post.call_args.args[0],"https://api.openai.com/v1/responses")
        self.assertFalse(post.call_args.args[2]["store"])
        self.assertNotIn("messages",post.call_args.args[2])
        self.assertEqual(post.call_args.args[2]["text"]["format"]["type"],"json_schema")
        self.assertTrue(post.call_args.args[2]["text"]["format"]["strict"])
    def test_gemini_requests_structured_json(self):
        response={"candidates":[{"content":{"parts":[{"text":"{}"}]}}]}
        env={"GEMINI_API_KEY":"test","ATLAS_GEMINI_MODEL":"gemini-3.5-flash-lite"}
        with patch.dict("os.environ",env,clear=False),patch.object(ai,"_post",return_value=response) as post:
            self.assertEqual(ai._generate("GEMINI","prompt"),"{}")
        config=post.call_args.args[2]["generationConfig"]
        self.assertEqual(config["responseMimeType"],"application/json")
        self.assertEqual(config["responseJsonSchema"],ai.VERDICT_SCHEMA)
    def test_groq_requests_json_object(self):
        response={"choices":[{"message":{"content":"{}"}}]}
        env={"GROQ_API_KEY":"test","ATLAS_GROQ_MODEL":"llama-3.3-70b-versatile"}
        with patch.dict("os.environ",env,clear=False),patch.object(ai,"_post",return_value=response) as post:
            self.assertEqual(ai._generate("GROQ","prompt"),"{}")
        self.assertEqual(post.call_args.args[2]["response_format"],{"type":"json_object"})
    def test_groq_gpt_oss_uses_strict_schema_without_reasoning_output(self):
        response={"choices":[{"message":{"content":"{}"}}]}
        env={"GROQ_API_KEY":"test","ATLAS_GROQ_MODEL":"openai/gpt-oss-120b"}
        with patch.dict("os.environ",env,clear=False),patch.object(ai,"_post",return_value=response) as post:
            self.assertEqual(ai._generate("GROQ","prompt",ai.COMMITTEE_SCHEMA,"atlas_committee_decisions"),"{}")
        payload=post.call_args.args[2]
        self.assertEqual(payload["response_format"],{"type":"json_schema","json_schema":{
            "name":"atlas_committee_decisions","strict":True,"schema":ai.COMMITTEE_SCHEMA}})
        self.assertEqual(payload["reasoning_effort"],"low")
        self.assertFalse(payload["include_reasoning"])
        self.assertEqual(payload["max_completion_tokens"],1200)

    def test_retired_groq_model_requires_explicit_free_tier_migration(self):
        env={"ATLAS_EXTERNAL_AI_ALLOWED":"true","ATLAS_GROQ_ENABLED":"true",
             "ATLAS_AI_INCLUDED_ONLY":"true","ATLAS_GROQ_FREE_TIER_CONFIRMED":"true",
             "GROQ_API_KEY":"test","ATLAS_GROQ_MODEL":"llama-3.3-70b-versatile"}
        with patch.dict("os.environ",env,clear=False):
            self.assertEqual(ai._configuration_status("GROQ"),"MODEL_MIGRATION_REQUIRED")
            self.assertFalse(ai._enabled("GROQ"))
            with patch.dict("os.environ",{"ATLAS_GROQ_MODEL":"openai/gpt-oss-120b"}):
                self.assertTrue(ai._enabled("GROQ"))
                with patch.dict("os.environ",{"ATLAS_GROQ_FREE_TIER_CONFIRMED":"false"}):
                    self.assertEqual(ai._configuration_status("GROQ"),"FREE_TIER_CONFIRMATION_REQUIRED")

    def test_typed_committee_reviews_check_exact_reference_for_each_provider(self):
        import json
        from unittest.mock import call
        providers = ["OLLAMA", "CHATGPT_PLAN", "GEMINI", "GROQ"]
        valid = {"decisions": [{"candidate": "S1", "decision": "DEFER_REVIEW",
                                "reason": "LIMITED_EVIDENCE", "evidence_id": "S1"}]}
        with patch.object(ai, "_order", return_value=providers), patch.object(ai, "_enabled", return_value=True), \
                patch.object(ai, "_record_success"), patch.object(ai.ai_budgets, "reserve", return_value=True) as reserve, \
                patch.object(ai, "_generate", return_value=json.dumps(valid)) as generate:
            for provider in providers:
                self.assertEqual(ai.committee_research("Review evidence", ["S1"], [provider])["provider"], provider)
            self.assertEqual(reserve.call_args_list, [call(p) for p in providers])
            properties = generate.call_args.args[2]["properties"]["decisions"]["items"]["properties"]
            self.assertEqual(properties["candidate"]["enum"], ["S1"])
            self.assertEqual(properties["evidence_id"]["enum"], ["S1"])
            valid["decisions"][0]["evidence_id"] = "S2"
            generate.return_value = json.dumps(valid)
            self.assertEqual(ai.committee_research("Review evidence", ["S1"], ["GROQ"])["attempts"][0]["reason"],
                             "UNSUPPORTED_CITATION")
            reserve.return_value = False
            generate.reset_mock()
            self.assertEqual(ai.committee_research("Review evidence", ["S1"], ["GEMINI"])["attempts"][0]["status"],
                             "BUDGET_EXHAUSTED")
            generate.assert_not_called()

    def test_full_committee_packet_fits_one_budgeted_call_per_provider(self):
        import json
        ids=["S"+str(i) for i in range(1,16)]
        decisions={"decisions":[{"candidate":k,"evidence_id":k,
            "decision":"DEFER_REVIEW","reason":"LIMITED_EVIDENCE"} for k in ids]}
        choices={k+":LIMITED_EVIDENCE":{} for k in ids}
        with patch.object(ai,"_order",return_value=["GROQ","OLLAMA"]), \
             patch.object(ai,"_enabled",return_value=True),patch.object(ai,"_record_success"), \
             patch.object(ai.ai_budgets,"reserve",return_value=True) as reserve, \
             patch.object(ai,"_generate",return_value=json.dumps(decisions)) as generate:
            self.assertEqual(ai.committee_research("Review supplied evidence",ids,["GROQ"])["response"],decisions)
            self.assertEqual(generate.call_args.args[2]["properties"]["decisions"]["maxItems"],15)
            generate.return_value=json.dumps({"choices":list(choices)})
            self.assertEqual(ai.local_committee_selection("Review supplied evidence",choices)["response"]["choices"],list(choices))
            self.assertEqual(generate.call_args.args[2]["properties"]["choices"]["maxItems"],15)
            self.assertEqual(reserve.call_count,2)

    def test_local_challenge_restricts_citations_to_known_paths(self):
        import json
        path="/FINANCIAL/QUARTER/NET_PROFIT/has_seasonal_comparison"
        with (
            patch.object(ai,"_order",return_value=["OLLAMA","GROQ"]),
            patch.object(ai,"_enabled",return_value=True),
            patch.object(ai.ai_budgets,"reserve",return_value=True),
            patch.object(ai,"_record_success"),
            patch.object(ai,"_defer_failure"),
            patch.object(ai,"_generate",return_value=json.dumps({"review":[path]})) as generate,
        ):
            result=ai.local_evidence_challenge("Review supplied evidence",[path])
            self.assertEqual(result["status"],"MODEL_GROUNDED")
            provider,_,schema,_=generate.call_args.args
            self.assertEqual(provider,"OLLAMA")
            self.assertEqual(schema["properties"]["review"]["items"]["enum"],[path])
            generate.return_value=json.dumps({"review":["/FINANCIAL/UNKNOWN"]})
            result=ai.local_evidence_challenge("Review supplied evidence",[path])
            self.assertEqual(result["attempts"],[{"provider":"OLLAMA","status":"FAILED","reason":"UNSUPPORTED_CITATION"}])

    def test_groq_grounded_research_receives_exact_schema(self):
        import json
        answer={"answer":"Review","findings":[{"statement":"Evidence","evidence_ids":["S1"]}],
                "uncertainties":[],"follow_up_questions":[]}
        env={"GROQ_API_KEY":"test","ATLAS_GROQ_ENABLED":"true","ATLAS_AI_PROVIDER_ORDER":"GROQ",
             "ATLAS_EXTERNAL_AI_ALLOWED":"true","ATLAS_AI_INCLUDED_ONLY":"false"}
        response={"choices":[{"message":{"content":json.dumps(answer)}}]}
        with patch.dict("os.environ",env,clear=False),patch.object(ai,"_post",return_value=response) as post,patch.object(ai.ai_budgets,"reserve",return_value=True):
            result=ai.grounded_research("Review supplied evidence",["S1"],providers=["GROQ"])
        self.assertEqual(result["status"],"MODEL_GROUNDED")
        messages=post.call_args.args[2]["messages"]
        self.assertEqual(json.loads(messages[0]["content"].split("extra keys: ",1)[1]),ai.RESEARCH_SCHEMA)
        self.assertEqual(messages[1]["content"],"Review supplied evidence")
        answer["findings"][0]["evidence_ids"]=["S2"]
        with patch.dict("os.environ",env,clear=False),patch.object(ai,"_post",return_value={"choices":[{"message":{"content":json.dumps(answer)}}]}),patch.object(ai.ai_budgets,"reserve",return_value=True):
            self.assertEqual(ai.grounded_research("Review supplied evidence",["S1"],providers=["GROQ"])["attempts"][0]["reason"],"UNSUPPORTED_CITATION")

    def test_background_research_uses_local_first_and_fails_over_without_new_budget(self):
        import json
        valid={"answer":"Review","findings":[{"statement":"Evidence","evidence_ids":["S1"]}],
               "uncertainties":[],"follow_up_questions":[]}
        def generate(provider,*_):
            if provider=="OLLAMA":raise ai.AIProviderError("PROVIDER_UNAVAILABLE")
            return json.dumps(valid)
        with patch.object(ai,"_order",return_value=["CHATGPT_PLAN","OPENAI","GEMINI","OLLAMA","XAI","GROQ"]), \
                patch.object(ai,"_enabled",return_value=True),patch.object(ai,"_record_success"), \
                patch.object(ai.ai_budgets,"reserve",return_value=True) as reserve, \
                patch.object(ai,"_generate",side_effect=generate):
            result=ai.background_grounded_research("Review public evidence",["S1"])
        self.assertEqual(result["provider"],"GEMINI")
        self.assertEqual(result["attempts"],[{"provider":"OLLAMA","status":"FAILED","reason":"PROVIDER_UNAVAILABLE"}])
        self.assertEqual([call.args[0] for call in reserve.call_args_list],["OLLAMA","GEMINI"])
        with patch.object(ai,"_order",return_value=["OPENAI","XAI","CHATGPT_PLAN","GROQ","GEMINI","OLLAMA"]), \
                patch.object(ai,"_enabled",return_value=True),patch.object(ai.ai_budgets,"reserve",return_value=False) as reserve:
            unavailable=ai.background_grounded_research("Review public evidence",["S1"])
        self.assertEqual(unavailable["status"],"MODEL_UNAVAILABLE")
        self.assertEqual([call.args[0] for call in reserve.call_args_list],
                         ["OLLAMA","GEMINI","GROQ","CHATGPT_PLAN"])

    def test_rate_limited_provider_is_deferred_while_other_authorized_provider_runs(self):
        import json
        valid={"answer":"Review","findings":[{"statement":"Evidence","evidence_ids":["S1"]}],
               "uncertainties":[],"follow_up_questions":[]}
        def generate(provider,*_):
            if provider=="GEMINI":raise ai.AIProviderError("RATE_LIMITED")
            return json.dumps(valid)
        with patch.object(ai,"_order",return_value=["GEMINI","GROQ"]), \
                patch.object(ai,"_enabled",return_value=True), \
                patch.object(ai.ai_budgets,"reserve",return_value=True), \
                patch.object(ai.ai_budgets,"defer") as defer, \
                patch.object(ai,"_generate",side_effect=generate):
            result=ai.grounded_research("Review public evidence",["S1"])
        self.assertEqual(result["provider"],"GROQ")
        defer.assert_called_once_with("GEMINI","RATE_LIMITED")

    def test_health_distinguishes_configuration_from_verified_connection(self):
        import tempfile
        from pathlib import Path
        env={"ATLAS_GEMINI_ENABLED":"true","ATLAS_EXTERNAL_AI_ALLOWED":"true",
             "GEMINI_API_KEY":"test","ATLAS_GEMINI_RPM":"2","ATLAS_GEMINI_RPD":"30"}
        with tempfile.TemporaryDirectory() as directory,patch.dict("os.environ",env,clear=False), \
                patch.object(ai.ai_budgets,"DB_PATH",Path(directory)/"budget.sqlite3"),patch.object(ai,"_LAST_SUCCESS",{}):
            health=ai.provider_health()
        gemini=next(p for p in health["providers"] if p["name"]=="GEMINI")
        self.assertEqual(gemini["configuration_status"],"READY_TO_CALL")
        self.assertFalse(health["active_connection_verified"])
    def test_verified_health_survives_process_cache_clear_only_for_current_model(self):
        import tempfile
        from pathlib import Path
        env={"ATLAS_GEMINI_ENABLED":"true","ATLAS_EXTERNAL_AI_ALLOWED":"true",
             "GEMINI_API_KEY":"test","ATLAS_GEMINI_MODEL":"model-one"}
        with tempfile.TemporaryDirectory() as directory,patch.object(ai.ai_budgets,"DB_PATH",Path(directory)/"budget.sqlite3"), \
                patch.dict("os.environ",env,clear=False):
            ai._record_success("GEMINI")
            with patch.object(ai,"_LAST_SUCCESS",{}):
                health=ai.provider_health()
            gemini=next(p for p in health["providers"] if p["name"]=="GEMINI")
            self.assertTrue(gemini["connection_verified"])
            with patch.dict("os.environ",{"ATLAS_GEMINI_MODEL":"model-two"},clear=False):
                changed=next(p for p in ai.provider_health()["providers"] if p["name"]=="GEMINI")
                self.assertFalse(changed["connection_verified"])
    def test_groq_compatible_transport_and_no_redirects(self):
        import httpx
        from unittest.mock import MagicMock
        response=MagicMock(status_code=200)
        response.iter_bytes.return_value=iter([b'{"choices":[{"message":{"content":"OK"}}]}'])
        with patch("httpx.Client") as factory, patch.object(ai,"urlopen") as legacy:
            client=factory.return_value.__enter__.return_value
            client.stream.return_value.__enter__.return_value=response
            body=ai._post(ai.CHAT_ENDPOINTS["GROQ"][0],{"Authorization":"Bearer test"},{"model":"openai/gpt-oss-120b"})
            self.assertEqual(body["choices"][0]["message"]["content"],"OK")
            self.assertFalse(factory.call_args.kwargs["follow_redirects"])
            self.assertFalse(factory.call_args.kwargs["trust_env"])
            self.assertEqual(client.stream.call_args.kwargs["headers"]["User-Agent"],"ATLAS-Research/1.0")
            legacy.assert_not_called()

    def test_groq_denial_and_limits_are_not_retried_or_leaked(self):
        from unittest.mock import MagicMock
        for status,reason in ((401,"AUTHENTICATION_FAILED"),(403,"ACCESS_DENIED"),(429,"RATE_LIMITED"),(302,"PROVIDER_UNAVAILABLE")):
            with self.subTest(status=status),patch("httpx.Client") as factory:
                client=factory.return_value.__enter__.return_value
                response=MagicMock(status_code=status)
                client.stream.return_value.__enter__.return_value=response
                with self.assertRaisesRegex(ai.AIProviderError,"^"+reason+"$"):
                    ai._post(ai.CHAT_ENDPOINTS["GROQ"][0],{"Authorization":"Bearer test"},{})
                client.stream.assert_called_once()
                response.iter_bytes.assert_not_called()

    def test_groq_retry_after_is_bounded_and_preserved_for_cooldown(self):
        from unittest.mock import MagicMock
        response=MagicMock(status_code=429,headers={"Retry-After":"900"})
        with patch("httpx.Client") as factory:
            factory.return_value.__enter__.return_value.stream.return_value.__enter__.return_value=response
            with self.assertRaises(ai.AIProviderError) as caught:
                ai._post(ai.CHAT_ENDPOINTS["GROQ"][0],{"Authorization":"Bearer test"},{})
        self.assertEqual(str(caught.exception),"RATE_LIMITED")
        self.assertEqual(caught.exception.retry_after_seconds,900)
        self.assertIsNone(ai._retry_after({"Retry-After":"invalid private marker"}))

    def test_local_inference_timeout_is_bounded_and_diagnostic_is_redacted(self):
        from urllib.error import URLError
        with patch.object(ai,"urlopen",side_effect=URLError(TimeoutError("private marker"))) as call:
            with self.assertRaisesRegex(ai.AIProviderError,"^PROVIDER_TIMEOUT$"):
                ai._post("http://host.docker.internal:11434/api/generate",{}, {})
            self.assertEqual(call.call_args.kwargs["timeout"],90)
        with patch.object(ai,"urlopen",side_effect=TimeoutError("private marker")) as call:
            with self.assertRaisesRegex(ai.AIProviderError,"^PROVIDER_TIMEOUT$"):
                ai._post("https://generativelanguage.googleapis.com/test",{}, {})
            self.assertEqual(call.call_args.kwargs["timeout"],25)

    def test_groq_response_size_is_bounded(self):
        from unittest.mock import MagicMock
        with patch("httpx.Client") as factory:
            client=factory.return_value.__enter__.return_value
            response=MagicMock(status_code=200)
            response.iter_bytes.return_value=iter([b"x"*262145])
            client.stream.return_value.__enter__.return_value=response
            with self.assertRaisesRegex(ai.AIProviderError,"^RESPONSE_TOO_LARGE$"):
                ai._post(ai.CHAT_ENDPOINTS["GROQ"][0],{},{})

if __name__=="__main__":
    unittest.main()
