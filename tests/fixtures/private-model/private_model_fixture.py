"""CI-only synthetic model server. Not a financial model."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import datetime as dt
import json

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):
        pass
    def do_POST(self):
        if self.path!="/api/chat":
            self.send_error(404)
            return
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert data["model"]=="synthetic-test" and data["stream"] is False
        assert len(data["messages"])==2 and "entries" not in data
        assert data["messages"][1]["content"]=="Show me my grocery expenses"
        month=dt.datetime.now(dt.timezone(dt.timedelta(hours=5,minutes=30))).strftime("%Y-%m")
        body=json.dumps({"message":{"content":json.dumps({"tool":"spending","month":month,"category":"Groceries"})}}).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

HTTPServer(("0.0.0.0",11434),Handler).serve_forever()
