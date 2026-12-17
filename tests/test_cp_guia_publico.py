"""CP-GUIA: smoke test isolado da rota real, sem iniciar banco ou pagamentos."""
import ast
import hashlib
import os
import unittest
from pathlib import Path
from flask import Flask, request, send_file

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "static/guias/AcheTece_Guia_Pratico_de_Malharia_Circular.pdf"
SHA = "bbceee3b545f06c3e6f3d26ebe1a0a0fa4af8d85d9853d2b68b1a9738f5c4712"

class GuiaTest(unittest.TestCase):
    def test_public_route(self):
        original = PDF.read_bytes()
        self.assertEqual(hashlib.sha256(original).hexdigest(), SHA)
        app = Flask(__name__)
        source = ast.parse((ROOT / "main.py").read_text(encoding="utf-8"))
        names = {"guia_publico", "_guia_publico_independente"}
        nodes = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name in names]
        self.assertEqual(len(nodes), 2)
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"),
             dict(app=app, request=request, send_file=send_file, os=os, STATIC_DIR=str(ROOT / "static")))
        @app.before_request
        def database_offline():
            return "database unavailable", 503
        with app.test_client() as client:
            response = client.get("/guia")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "application/pdf")
            self.assertTrue(response.headers["Content-Disposition"].startswith("inline"))
            self.assertEqual(response.data, original)
            response.close()
            response = client.head("/guia")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content_length, len(original))
            response.close()
            response = client.get("/guia", headers={"Range": "bytes=0-99"})
            self.assertEqual(response.status_code, 206)
            self.assertEqual(response.data, original[:100])
            response.close()
            self.assertEqual(client.get("/").status_code, 503)

if __name__ == "__main__":
    unittest.main()
