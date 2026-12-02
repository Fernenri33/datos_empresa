import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import app
from tests.auth_support import authenticated_client


class SampleCSVTests(unittest.TestCase):
    def test_all_samples_upload_and_offer_different_chart_types(self):
        client = authenticated_client(self)
        samples = Path(__file__).resolve().parents[1] / 'frontend' / 'ejemplos'
        files = sorted(samples.glob('*.csv'))
        self.assertEqual(len(files), 6)
        types = set()
        for path in files:
            with self.subTest(filename=path.name):
                response = client.post('/api/upload', json={
                    'filename': path.name, 'content': path.read_text(encoding='utf-8'),
                })
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assertGreaterEqual(len(data['rows']), 12)
                self.assertTrue(data['charts'])
                saved = client.post('/api/datasets', json={
                    'filename': path.name, 'rows': data['rows'],
                })
                self.assertEqual(saved.status_code, 200, saved.text)
                reopened = client.get(f"/api/datasets/{saved.json()['id']}")
                self.assertEqual(reopened.status_code, 200, reopened.text)
                for field in ('filename', 'rows', 'metrics', 'inferred_columns', 'charts'):
                    self.assertEqual(reopened.json()[field], data[field], field)
                types.update(c['type'] for c in data['charts'])
                download = client.get(f'/static/ejemplos/{path.name}')
                self.assertEqual(download.status_code, 200)
                if path.stem == 'encuestas':
                    self.assertEqual({c['type'] for c in data['charts']}, {'pie'})
                if path.stem == 'produccion':
                    self.assertIn('horas', data['rows'][0])
                    self.assertEqual(data['rows'][0]['horas'], '7,5')
        self.assertEqual(types, {'line', 'bar', 'pie', 'histogram', 'scatter'})


if __name__ == '__main__':
    unittest.main()
