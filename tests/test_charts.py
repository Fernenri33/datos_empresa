import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app
from backend.services.pdf_service import PDFService, chart_drawing
from backend.utils.charts import build_charts, number
from backend.utils.csv_utils import parse_csv_text
from tests.auth_support import authenticated_client


class AdaptiveChartsTests(unittest.TestCase):
    def test_sales_charts_and_month_order(self):
        rows = [
            {'fecha': '15/02/2026', 'producto': 'A', 'ventas': 100, 'costos': 120},
            {'fecha': '20/01/2026', 'producto': 'B', 'ventas': 50, 'costos': 20},
            {'fecha': '21/01/2026', 'producto': 'A', 'ventas': 25, 'costos': 10},
        ]
        charts = build_charts(rows)
        self.assertEqual({c['type'] for c in charts}, {'line', 'bar', 'pie', 'histogram', 'scatter'})
        self.assertEqual(charts[0]['labels'], ['2026-01', '2026-02'])
        self.assertEqual(charts[0]['values'], [75, 100])
        for chart in charts:
            self.assertTrue(chart_drawing(chart).contents)

    def test_inventory_semicolon_and_decimal_comma(self):
        rows = parse_csv_text('\ufeffproducto;stock;precio\nA;10;12,50\nB;0;25,10\n')
        charts = build_charts(rows)
        self.assertNotIn('line', {c['type'] for c in charts})
        self.assertEqual(next(c for c in charts if c['type'] == 'scatter')['points'], [[10, 12.5], [0, 25.1]])
        self.assertFalse(any('ventas' in c['title'].lower() for c in charts))

    def test_categories_preserve_total_and_group_tail(self):
        rows = [{'estado': f'estado {i % 10}'} for i in range(40)]
        chart = build_charts(rows)[0]
        self.assertEqual(chart['type'], 'pie')
        self.assertEqual(sum(chart['values']), 40)
        self.assertEqual(chart['labels'][-1], 'Otras categorías')

    def test_missing_negative_constant_and_identifier_values(self):
        self.assertEqual(build_charts([]), [])
        self.assertEqual(build_charts([{'id': 1}, {'id': 2}]), [])
        self.assertIsNone(number('NaN'))
        self.assertIsNone(number('inf'))
        for values in ([0, 0], [-5, -2], [10, None, 10]):
            charts = build_charts([{'medida': value} for value in values])
            histogram = next(c for c in charts if c['type'] == 'histogram')
            self.assertEqual(sum(histogram['values']), sum(v is not None for v in values))
            self.assertTrue(chart_drawing(histogram).contents)

    def test_date_only(self):
        charts = build_charts([{'fecha': '2026-01-01'}, {'fecha': '2026-01-02'}])
        self.assertEqual(charts[0]['values'], [2])

    def test_pdf_has_vector_charts_and_escaped_text(self):
        charts = build_charts([{'grupo': '<A>', 'cantidad': 10}, {'grupo': 'B', 'cantidad': -2}])
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'report.pdf'
            PDFService.build_report_pdf('Reporte <prueba>', 'Valores A < B & C', str(target), charts)
            content = target.read_bytes()
            self.assertTrue(content.startswith(b'%PDF'))
            self.assertGreater(len(content), 3000)

    def test_api_uses_same_chart_specs_for_pdf(self):
        client = authenticated_client(self)
        response = client.post('/api/upload', json={'filename': 'inventario.csv', 'content': 'producto,stock,precio\nA,10,5\nB,20,7\n'})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        with tempfile.TemporaryDirectory() as directory:
            with patch('backend.app.BASE_DIR', directory), patch('backend.app.AIService') as ai, patch('backend.app.PDFService.build_collection_pdf', wraps=PDFService.build_collection_pdf) as build:
                response = client.post('/api/export-pdf', json={'reports':[{'filename':'inventario.csv', 'rows':result['rows'], 'analysis':'Análisis actual'}], 'report_text':'Análisis actual'})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(build.call_args.args[1][0]['charts'], result['charts'])
                ai.assert_not_called()
                download = client.get(response.json()['download_url'])
                self.assertTrue(download.content.startswith(b'%PDF'))
                self.assertIn('attachment', download.headers['content-disposition'])


if __name__ == '__main__':
    unittest.main()
