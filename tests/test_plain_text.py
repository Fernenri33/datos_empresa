import unittest
from unittest.mock import MagicMock

from backend.services.ai_service import AIService
from backend.utils.text import to_plain_text


class PlainTextTests(unittest.TestCase):
    def test_headings_emphasis_lists_and_links(self):
        text = '## Resumen\n\n**Ventas:** $1,200 y *margen* de 15%.\n\n- Revisar `compras_mensuales`.\n- Leer [informe](https://example.com).'
        self.assertEqual(to_plain_text(text), 'Resumen\n\nVentas: $1,200 y margen de 15%.\n\n• Revisar compras_mensuales.\n• Leer informe (https://example.com).')

    def test_tables_keep_headers_with_every_value(self):
        text = '| Mes | **Ventas** |\n| --- | ---: |\n| Enero | $100 |\n| Febrero | $200 |'
        self.assertEqual(to_plain_text(text), 'Mes: Enero; Ventas: $100\nMes: Febrero; Ventas: $200')

    def test_plain_data_negative_values_and_identifiers_are_preserved(self):
        text = '1. CLIENTES\n\nArchivo: datos_empresa.csv\ncompras_mensuales: 118\nUtilidad: -$50\nMargen: 0%'
        self.assertEqual(to_plain_text(text), text)
        self.assertEqual(to_plain_text(to_plain_text('## Resumen\n\n- **Dato:** 5')), 'Resumen\n\n• Dato: 5')

    def test_ai_requests_plain_text_and_normalizes_markdown_if_returned(self):
        service = AIService.__new__(AIService)
        service.client = MagicMock()
        service.model = 'test-model'
        service.client.responses.create.return_value.output_text = '# Clientes\n\n**Registros:** 12'
        self.assertEqual(service.analyze({'total_registros':12}, []), 'Clientes\n\nRegistros: 12')
        prompt = service.client.responses.create.call_args.kwargs['input'][1]['content']
        self.assertIn('únicamente texto plano, sin Markdown', prompt)


if __name__ == '__main__':
    unittest.main()
