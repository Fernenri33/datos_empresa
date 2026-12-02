"""Infer chart data once for both the dashboard and the PDF report."""
import math
import re
from collections import Counter, defaultdict
from datetime import datetime


def number(value):
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().replace('$', '').replace('%', '').replace(' ', '')
    if ',' in text and '.' not in text and re.fullmatch(r'-?\d+,\d{1,2}', text):
        text = text.replace(',', '.')
    else:
        text = text.replace(',', '')
    try:
        result = float(text)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def month(value):
    text = str(value).strip()
    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%d/%m/%Y', '%d-%m-%Y', '%Y-%m', '%Y/%m', '%m/%Y'):
        try:
            return datetime.strptime(text[:10] if 'T' in text else text, fmt).strftime('%Y-%m')
        except ValueError:
            pass
    return None


def build_charts(rows):
    if not rows:
        return []
    keys = list(dict.fromkeys(key for row in rows for key in row))
    numeric, dates, categories = [], [], []
    for key in keys:
        values = [row.get(key) for row in rows if row.get(key) not in (None, '')]
        if not values:
            continue
        if sum(month(v) is not None for v in values) / len(values) >= .8:
            dates.append(key)
        elif sum(number(v) is not None for v in values) / len(values) >= .8:
            # Identifiers are labels rather than measurements.
            if not re.search(r'(^id$|_id$|^id_|codigo|código|telefono|teléfono|zip)', str(key).lower()):
                numeric.append(key)
        elif len(set(map(str, values))) <= 30:
            categories.append(key)

    charts = []
    def add(kind, title, labels=None, values=None, **extra):
        charts.append(dict(type=kind, title=title, labels=labels or [], values=values or [], **extra))

    for key in numeric[:2]:
        if dates:
            grouped = defaultdict(float)
            for row in rows:
                period, value = month(row.get(dates[0])), number(row.get(key))
                if period and value is not None:
                    grouped[period] += value
            entries = sorted(grouped.items())
            if entries:
                add('line', f'{key} por mes', [k for k, _ in entries], [round(v, 2) for _, v in entries], x_label=dates[0], y_label=key, note='Suma mensual. Fechas en formato día/mes/año o ISO.')

    for category in categories[:2]:
        if numeric:
            key = numeric[0]
            grouped = defaultdict(float)
            for row in rows:
                value = number(row.get(key))
                if row.get(category) not in (None, '') and value is not None:
                    grouped[str(row[category])] += value
            entries = sorted(grouped.items(), key=lambda item: item[1], reverse=True)[:8]
            if entries:
                add('bar', f'{key} por {category}', [k for k, _ in entries], [round(v, 2) for _, v in entries], y_label=key, note='Suma por categoría. Se muestran hasta 8 categorías con mayor valor.')
        counts = Counter(str(row[category]) for row in rows if row.get(category) not in (None, ''))
        entries = counts.most_common(6)
        other = sum(counts.values()) - sum(v for _, v in entries)
        if other:
            entries.append(('Otras categorías', other))
        add('pie', f'Distribución de {category}', [k for k, _ in entries], [v for _, v in entries], note='Participación según número de registros; no representa importes.')

    if numeric:
        key = numeric[0]
        values = [number(row.get(key)) for row in rows]
        values = [v for v in values if v is not None]
        low, high = min(values), max(values)
        bins = min(8, max(1, math.ceil(math.sqrt(len(values))))) if high != low else 1
        width = (high - low) / bins if high != low else 1
        counts = [0] * bins
        for value in values:
            counts[min(bins - 1, int((value - low) / width))] += 1
        labels = [f'{low + i * width:,.2f} – {low + (i + 1) * width:,.2f}' for i in range(bins)] if high != low else [f'{low:,.2f}']
        add('histogram', f'Distribución de valores: {key}', labels, counts, y_label='Registros', note='Frecuencia por intervalo. Se excluyen valores vacíos o no numéricos.')

    if len(numeric) >= 2:
        xkey, ykey = numeric[:2]
        points = [(number(row.get(xkey)), number(row.get(ykey))) for row in rows]
        points = [(x, y) for x, y in points if x is not None and y is not None]
        if points:
            step = max(1, math.ceil(len(points) / 300))
            add('scatter', f'{xkey} frente a {ykey}', points=[list(p) for p in points[::step]], x_label=xkey, y_label=ykey, note=f'Relación entre variables. Muestra de {len(points[::step])} de {len(points)} pares válidos.')

    if not charts and dates:
        counts = Counter(period for row in rows if (period := month(row.get(dates[0]))))
        entries = sorted(counts.items())
        add('line', 'Registros por mes', [k for k, _ in entries], [v for _, v in entries], x_label=dates[0], y_label='Registros', note='Número de registros por mes.')
    return charts
