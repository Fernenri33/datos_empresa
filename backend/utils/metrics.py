from collections import defaultdict
import re

from backend.utils.charts import month, number


def to_float(value):
    return number(value) or 0.0


def build_business_metrics(rows, inferred_columns):
    """Only expose financial indicators when their source columns actually exist."""
    metrics = {'total_registros': len(rows)}
    amount_key, cost_key = inferred_columns.get('amount'), inferred_columns.get('cost')
    if amount_key:
        metrics['total_ventas'] = round(sum(to_float(row.get(amount_key)) for row in rows), 2)
        by_month, by_product = defaultdict(float), defaultdict(float)
        for row in rows:
            value = to_float(row.get(amount_key))
            period = month(row.get(inferred_columns.get('date')))
            product = row.get(inferred_columns.get('product'))
            if period:
                by_month[period] += value
            if product not in (None, ''):
                by_product[str(product)] += value
        metrics['ventas_por_mes'] = {k: round(v, 2) for k, v in sorted(by_month.items())}
        metrics['top_productos'] = {k: round(v, 2) for k, v in sorted(by_product.items(), key=lambda item: item[1], reverse=True)[:5]}
    if cost_key:
        metrics['total_costos'] = round(sum(to_float(row.get(cost_key)) for row in rows), 2)
    if amount_key and cost_key:
        metrics['utilidad_neta'] = round(metrics['total_ventas'] - metrics['total_costos'], 2)
        metrics['margen_porcentaje'] = round(metrics['utilidad_neta'] / metrics['total_ventas'] * 100, 2) if metrics['total_ventas'] else None

    summary = [{'label': 'Registros', 'value': len(rows), 'format': 'number'}]
    def add(label, value, fmt='number'):
        if value is not None:
            summary.append({'label': label, 'value': value, 'format': fmt})
    for key, label, fmt in [('total_ventas', 'Ventas', 'money'), ('total_costos', 'Gastos / compras', 'money'),
                            ('utilidad_neta', 'Utilidad', 'money'), ('margen_porcentaje', 'Margen', 'percent')]:
        if key in metrics:
            add(label, metrics[key], fmt)
    keys = list(dict.fromkeys(key for row in rows for key in row))
    for key in keys:
        if key in (amount_key, cost_key, inferred_columns.get('date')):
            continue
        values = [row.get(key) for row in rows if row.get(key) not in (None, '')]
        if not values or re.search(r'(^id$|_id$|^id_|codigo|código|telefono|teléfono|zip)', key.lower()):
            continue
        numbers = [v for value in values if (v := number(value)) is not None]
        label = key.replace('_', ' ').capitalize()
        if len(numbers) / len(values) >= .8:
            average = any(token in key.lower() for token in ('precio', 'ticket', 'promedio', 'edad', 'tasa', 'porcentaje', 'salario', 'unitario'))
            add(f'{label} ({"promedio" if average else "total"})', round(sum(numbers) / len(numbers) if average else sum(numbers), 2))
        elif not any(month(value) for value in values):
            add(f'{label} (distintos)', len(set(map(str, values))))
    metrics['summary'] = summary
    return metrics
