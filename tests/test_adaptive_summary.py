import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.app import app
from backend.services.ai_service import AIService
from backend.utils.csv_utils import infer_business_columns, parse_csv_text
from backend.utils.metrics import build_business_metrics
from tests.auth_support import authenticated_client


class AdaptiveSummaryTests(unittest.TestCase):
    def sample(self, name):
        path = Path(__file__).resolve().parents[1] / 'frontend' / 'ejemplos' / name
        rows = parse_csv_text(path.read_text(encoding='utf-8'))
        return rows, build_business_metrics(rows, infer_business_columns(rows))

    def test_clients_show_purchase_frequency_and_average_ticket_without_fake_finances(self):
        rows, metrics = self.sample('clientes.csv')
        self.assertNotIn('cost', infer_business_columns(rows))
        self.assertNotIn('total_ventas', metrics)
        self.assertNotIn('total_costos', metrics)
        self.assertNotIn('utilidad_neta', metrics)
        fields = {field['label']: field for field in metrics['summary']}
        self.assertEqual(fields['Compras mensuales (total)']['value'], 118)
        self.assertEqual(fields['Compras mensuales (total)']['format'], 'number')
        self.assertAlmostEqual(fields['Ticket promedio (promedio)']['value'], sum(float(row['ticket_promedio']) for row in rows) / 12, places=2)
        self.assertEqual(fields['Ciudad (distintos)']['value'], 3)
        self.assertFalse(any('Id' == label for label in fields))

    def test_sales_include_real_financial_metrics_and_only_defined_margins(self):
        rows, metrics = self.sample('ventas.csv')
        self.assertEqual(metrics['total_ventas'], sum(float(row['ventas']) for row in rows))
        self.assertEqual(metrics['utilidad_neta'], metrics['total_ventas'] - metrics['total_costos'])
        empty_sales = [{'ventas': 0, 'costos': 10}]
        metrics = build_business_metrics(empty_sales, infer_business_columns(empty_sales))
        self.assertIsNone(metrics['margen_porcentaje'])
        self.assertNotIn('Margen', [field['label'] for field in metrics['summary']])

    def test_inventory_expenses_and_survey_summaries(self):
        _, inventory = self.sample('inventario.csv')
        self.assertNotIn('total_ventas', inventory)
        self.assertIn('Stock (total)', [field['label'] for field in inventory['summary']])
        _, expenses = self.sample('gastos.csv')
        self.assertIn('total_costos', expenses)
        self.assertNotIn('utilidad_neta', expenses)
        _, surveys = self.sample('encuestas.csv')
        self.assertIn('Satisfaccion (distintos)', [field['label'] for field in surveys['summary']])

    def test_analyze_recomputes_indicators_instead_of_trusting_old_frontend_metrics(self):
        rows, _ = self.sample('clientes.csv')
        with patch('backend.app.AIService') as ai:
            ai.return_value.analyze.return_value = 'Reporte de clientes'
            response = authenticated_client(self).post('/api/analyze', json={'rows': rows, 'metrics': {'total_ventas': 0, 'total_costos': 118}})
            self.assertEqual(response.status_code, 200)
            supplied = ai.return_value.analyze.call_args.args[0]
            self.assertNotIn('total_costos', supplied)
            self.assertIn('summary', supplied)

    def test_ai_prompt_includes_real_summary_and_no_financial_zero_placeholders(self):
        rows, metrics = self.sample('clientes.csv')
        service = AIService.__new__(AIService)
        service.client = MagicMock()
        service.model = 'test-model'
        service.client.responses.create.return_value.output_text = 'Reporte'
        self.assertEqual(service.analyze(metrics, rows), 'Reporte')
        prompt = service.client.responses.create.call_args.kwargs['input'][1]['content']
        self.assertIn('Compras mensuales (total)', prompt)
        self.assertNotIn('Total de ventas: $0', prompt)


if __name__ == '__main__':
    unittest.main()
