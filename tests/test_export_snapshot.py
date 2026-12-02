import base64
import re
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app
from tests.auth_support import authenticated_client


def pdf_streams(content):
    decoded = []
    for stream in re.findall(rb'stream\r?\n(.*?)endstream', content, re.S):
        stream = stream.strip()
        try:
            if stream.endswith(b'~>'):
                stream = base64.a85decode(stream[:-2])
            decoded.append(zlib.decompress(stream))
        except (ValueError, zlib.error):
            decoded.append(stream)
    return b'\n'.join(decoded)


class ExportSnapshotTests(unittest.TestCase):
    def test_full_pdf_preserves_analysis_all_files_summaries_and_charts_without_ai(self):
        client = authenticated_client(self)
        reports = [
            {'filename':'clientes.csv', 'rows':[{'segmento':'Empresa', 'compras_mensuales':4, 'ticket_promedio':75}], 'analysis':'REPORT_ALPHA', 'status':'Completado'},
            {'filename':'ventas.csv', 'rows':[{'fecha':'2026-01-01', 'ventas':200, 'costos':100}], 'analysis':'REPORT_BETA', 'status':'Completado'},
            {'filename':'pendiente.csv', 'rows':[{'categoria':'A', 'unidades':5}], 'status':'Sin analisis generado'},
        ]
        with tempfile.TemporaryDirectory() as directory, patch('backend.app.BASE_DIR', directory), patch('backend.app.AIService') as ai:
            body = {'reports':reports, 'report_text':'REPORT_ALPHA\n\nREPORT_BETA\n\nSin analisis generado: pendiente.csv'}
            response = client.post('/api/export-pdf', json=body)
            self.assertEqual(response.status_code, 200, response.text)
            download = client.get(response.json()['download_url'])
            self.assertEqual(download.status_code, 200)
            self.assertIn('attachment', download.headers['content-disposition'])
            text = pdf_streams(download.content)
            for marker in (b'REPORT_ALPHA', b'REPORT_BETA', b'clientes.csv', b'ventas.csv', b'pendiente.csv', b'Sin analisis generado', b'Compras mensuales', b'ticket_promedio'):
                self.assertIn(marker, text)
            self.assertGreater(len(re.findall(rb'/Type /Page\b', download.content)), 3)
            ai.assert_not_called()

    def test_exports_have_independent_files_and_empty_export_is_rejected(self):
        client = authenticated_client(self)
        body = {'reports':[{'filename':'a.csv', 'rows':[{'stock':5}], 'analysis':'CURRENT_VERSION'}], 'report_text':'CURRENT_VERSION'}
        with tempfile.TemporaryDirectory() as directory, patch('backend.app.BASE_DIR', directory), patch('backend.app.AIService') as ai:
            first = client.post('/api/export-pdf', json=body).json()['download_url']
            body['report_text'] = 'NEW_VERSION'
            second = client.post('/api/export-pdf', json=body).json()['download_url']
            self.assertNotEqual(first, second)
            self.assertIn(b'CURRENT_VERSION', pdf_streams(client.get(first).content))
            self.assertNotIn(b'NEW_VERSION', pdf_streams(client.get(first).content))
            self.assertIn(b'NEW_VERSION', pdf_streams(client.get(second).content))
            self.assertEqual(client.post('/api/export-pdf', json={'reports':[], 'report_text':''}).status_code, 422)
            ai.assert_not_called()


if __name__ == '__main__':
    unittest.main()
