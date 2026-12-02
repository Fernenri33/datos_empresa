import csv
import json
from io import StringIO
from typing import Any, Dict, List


def normalize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    cleaned = {}
    for key, value in row.items():
        normalized_key = str(key).strip()
        cleaned[normalized_key] = value
    return cleaned


def parse_csv_text(csv_content: str) -> List[Dict[str, Any]]:
    if not csv_content or not csv_content.strip():
        return []

    content = csv_content.lstrip('\ufeff')
    text = StringIO(content)
    try:
        dialect = csv.Sniffer().sniff(content[:8192], delimiters=',;\t|')
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(text, dialect=dialect)
    if reader.fieldnames is None:
        return []

    rows = []
    for row in reader:
        if not row:
            continue
        cleaned = normalize_row(row)
        if all((value is None or str(value).strip() == "") for value in cleaned.values()):
            continue
        rows.append(cleaned)

    return rows


def parse_json_text(json_content: str) -> List[Dict[str, Any]]:
    data = json.loads(json_content)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                return value
        return [data]
    return []


def infer_business_columns(rows: List[Dict[str, Any]]) -> Dict[str, str]:
    if not rows:
        return {}

    keys = [str(k).lower().strip() for k in rows[0].keys()]
    mapping = {
        "date": next((k for k in rows[0].keys() if str(k).lower() in {"fecha", "date", "dia", "mes", "periodo", "timestamp"}), None),
        "product": next((k for k in rows[0].keys() if str(k).lower() in {"producto", "articulo", "item", "categoria", "concepto", "descripcion", "nombre"}), None),
        "amount": next((k for k in rows[0].keys() if str(k).lower() in {"monto", "importe", "total", "venta", "ventas", "ingreso", "ingresos", "amount"}), None),
        "cost": next((k for k in rows[0].keys() if str(k).lower() in {"costo", "compra", "compras", "gasto", "costos"}), None),
        "quantity": next((k for k in rows[0].keys() if str(k).lower() in {"cantidad", "qty", "unidades", "unid", "quantity"}), None),
    }

    if mapping["date"] is None:
        for column_name in rows[0].keys():
            lowered = str(column_name).lower()
            if any(token in lowered for token in ["fecha", "date", "mes", "period", "time"]):
                mapping["date"] = column_name
                break
    if mapping["product"] is None:
        for column_name in rows[0].keys():
            lowered = str(column_name).lower()
            if any(token in lowered for token in ["producto", "item", "categoria", "nombre", "concepto", "descripcion"]):
                mapping["product"] = column_name
                break
    if mapping["amount"] is None:
        for column_name in rows[0].keys():
            lowered = str(column_name).lower()
            if lowered in {'monto_venta', 'monto_ventas', 'total_ventas', 'importe_venta', 'total_ingresos', 'sales', 'revenue'}:
                mapping["amount"] = column_name
                break
    if mapping["cost"] is None:
        for column_name in rows[0].keys():
            lowered = str(column_name).lower()
            if lowered in {'costo_compra', 'monto_compra', 'total_compras', 'total_costos', 'total_gastos', 'gastos', 'cost', 'costs', 'expenses'}:
                mapping["cost"] = column_name
                break
    if mapping["quantity"] is None:
        for column_name in rows[0].keys():
            lowered = str(column_name).lower()
            if any(token in lowered for token in ["cantidad", "qty", "unidades", "unid"]):
                mapping["quantity"] = column_name
                break

    return {k: v for k, v in mapping.items() if v is not None}
