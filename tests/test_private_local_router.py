from io import BytesIO
import json
import unittest
from scripts.private_local_router import classify, valid_question, validate_route, allowed_headers, MODEL_URL, new_session, consume_session, SESSIONS

class Response(BytesIO):
    status=200
    def geturl(self):
        return MODEL_URL

class TestLocalRouter(unittest.TestCase):
    def test_only_question_and_fixed_model_route(self):
        def model(req,timeout):
            self.assertEqual(req.full_url,MODEL_URL)
            p=json.loads(req.data)
            self.assertEqual(p["messages"][1]["content"],"What did I spend?")
            self.assertFalse(p["stream"])
            return Response(json.dumps({"message":{"content":json.dumps({"tool":"spending","month":"2025-01","category":None})}}).encode())
        self.assertEqual(classify("What did I spend?","2025-01","test-model",model)["tool"],"spending")
        self.assertFalse(valid_question("send 123456789@example.com"))
        for value in [{"tool":"execute","month":"2025-01","category":None},{"tool":"spending","month":"2025-02","category":None},
                      {"tool":"spending","month":"2025-01","category":None,"url":"private"}]:
            with self.assertRaises(ValueError):
                validate_route(value,"2025-01")
    def test_origin_and_ephemeral_session(self):
        good={"Origin":"http://127.0.0.1:5182","Sec-Fetch-Site":"same-origin","X-Atlas-Local-Request":"1","Content-Type":"application/json"}
        self.assertTrue(allowed_headers(good))
        self.assertFalse(allowed_headers({**good,"Origin":"https://untrusted.example"}))
        SESSIONS.clear()
        token=new_session(100)
        self.assertTrue(consume_session(token,101))
        self.assertFalse(consume_session(token,400))
        SESSIONS.clear()

    def test_launcher_requires_pinned_image_and_existing_model_only_storage(self):
        import tempfile
        from pathlib import Path
        from scripts.start_private_model_preview import validate_config
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"blobs").mkdir()
            (p/"manifests").mkdir()
            good={"ATLAS_LOCAL_MODEL_IMAGE":"example.invalid/model@sha256:"+"a"*64,"ATLAS_LOCAL_MODEL":"local:test","ATLAS_LOCAL_MODEL_DIR":tmp}
            self.assertEqual(validate_config(good),good["ATLAS_LOCAL_MODEL_IMAGE"])
            for patch in [{"ATLAS_LOCAL_MODEL_IMAGE":"model:latest"},{"ATLAS_LOCAL_MODEL_DIR":"relative"},{"ATLAS_LOCAL_MODEL":"http://external.example"}]:
                with self.assertRaises(ValueError):
                    validate_config({**good,**patch})


class TestIntegratedPlanner(unittest.TestCase):
    def test_multiple_routes_and_no_private_words(self):
        from scripts.private_local_router import classify_plan, safe_plan_words, validate_plan
        q="could you give me a breakdown of my expenses and income"
        route={"tool":"spending","month":"2026-11","category":None}
        income={"tool":"income","month":"2026-11","category":None}
        def fake(req,timeout):
            payload=json.loads(req.data)
            self.assertEqual(req.full_url,MODEL_URL)
            self.assertEqual(payload["messages"][1]["content"],q)
            self.assertEqual(payload["format"]["properties"]["routes"]["maxItems"],4)
            return Response(json.dumps({"message":{"content":json.dumps({"routes":[route,income]})}}).encode())
        self.assertEqual(classify_plan(q,"2026-11","test-model",fake),[route,income])
        for unsafe in ["income 50000","send money","account abcde1234f","email me","my secret note"]:
            self.assertFalse(safe_plan_words(unsafe))
        with self.assertRaises(ValueError):
            validate_plan({"routes":[{**route,"tool":"execute"}]},"2026-11")
        with self.assertRaises(ValueError):
            validate_plan({"routes":[{**route,"month":"2026-12"}]},"2026-11")
