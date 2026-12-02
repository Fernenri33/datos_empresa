from math import cos, sin, pi
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Rect, Line, Circle, String, Polygon, PolyLine
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, KeepTogether, PageBreak, Table, TableStyle
from backend.utils.text import to_plain_text

PALETTE = ['#2563eb', '#7c3aed', '#059669', '#d97706', '#e11d48', '#0891b2', '#ea580c', '#c026d3']


def chart_drawing(chart):
    """Draw vector charts so PDF export needs neither a browser nor image libraries."""
    drawing = Drawing(500, 290)
    def text(x, y, value, size=9, anchor='start'):
        drawing.add(String(x, y, str(value), fontName='Helvetica', fontSize=size,
                           fillColor=colors.HexColor('#334155'), textAnchor=anchor))
    def color(i):
        return colors.HexColor(PALETTE[i % len(PALETTE)])
    def short(value):
        value = str(value)
        return value if len(value) <= 25 else value[:24] + '...'
    def fmt(value):
        return f'{value:,.2f}'.rstrip('0').rstrip('.')

    kind = chart['type']
    values, labels = chart.get('values', []), chart.get('labels', [])
    if kind == 'pie':
        total = sum(values)
        angle = 0
        for i, value in enumerate(values):
            end = angle + value / total * 2 * pi
            steps = max(2, int((end - angle) * 30))
            points = [125, 150]
            for j in range(steps + 1):
                theta = angle + (end - angle) * j / steps
                points.extend([125 + 95 * cos(theta), 150 + 95 * sin(theta)])
            drawing.add(Polygon(points, fillColor=color(i), strokeColor=colors.white, strokeWidth=.5))
            y = 260 - i * 32
            drawing.add(Rect(240, y - 2, 10, 10, fillColor=color(i), strokeColor=None))
            text(258, y, short(labels[i]))
            text(258, y - 12, f'{fmt(value)} ({value / total * 100:.1f}%)', 8)
            angle = end
    elif kind in ('bar', 'histogram'):
        low, high = min(0, *values), max(0, *values)
        def x(value):
            return 150 + (value - low) / (high - low or 1) * 265
        drawing.add(Line(x(0), 25, x(0), 275, strokeColor=colors.grey))
        step = 245 / max(1, len(values))
        for i, value in enumerate(values):
            y = 255 - i * step
            text(140, y + 5, short(labels[i]), 8, 'end')
            drawing.add(Rect(min(x(0), x(value)), y, abs(x(value) - x(0)), min(21, step - 5),
                             fillColor=colors.HexColor('#e11d48') if value < 0 else color(i), strokeColor=None))
            text(425, y + 5, fmt(value), 8)
        text(280, 8, chart.get('y_label', 'Valor'), 9, 'middle')
    else:
        points = chart['points'] if kind == 'scatter' else list(enumerate(values))
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(0, *ys), max(0, *ys)
        def x(value):
            return 70 + (value - xmin) / (xmax - xmin or 1) * 390
        def y(value):
            return 45 + (value - ymin) / (ymax - ymin or 1) * 210
        for i in range(5):
            value = ymin + (ymax - ymin) * i / 4
            drawing.add(Line(70, y(value), 460, y(value), strokeColor=colors.HexColor('#e2e8f0')))
            text(60, y(value) - 3, fmt(value), 8, 'end')
        if kind == 'line' and len(points) > 1:
            drawing.add(PolyLine([n for p in points for n in (x(p[0]), y(p[1]))], strokeColor=color(0), strokeWidth=2))
        for i, point in enumerate(points):
            drawing.add(Circle(x(point[0]), y(point[1]), 2.7, fillColor=color(1 if kind == 'scatter' else 0), strokeColor=None))
            if kind == 'line' and (i % max(1, (len(points) + 4) // 5) == 0 or i == len(points) - 1):
                text(x(point[0]), 28, labels[i], 8, 'middle')
        if kind == 'scatter':
            text(70, 28, fmt(xmin), 8)
            text(460, 28, fmt(xmax), 8, 'end')
        text(265, 8, chart.get('x_label', ''), 9, 'middle')
        text(70, 275, chart.get('y_label', 'Valor'))
    return drawing


class PDFService:
    @staticmethod
    def build_collection_pdf(title, reports, report_text, output_path):
        styles = getSampleStyleSheet()
        styles['BodyText'].leading = 15
        doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=40, leftMargin=40,
                                topMargin=45, bottomMargin=45)
        story = [Paragraph(escape(title), styles['Title']),
                 Paragraph(f"{len(reports)} archivo(s) · Reporte, indicadores y gráficas", styles['BodyText']),
                 Spacer(1, 16), Paragraph('Reporte actual', styles['Heading1'])]
        # Preserve exactly the visible analysis, including pending/error notices.
        for paragraph in to_plain_text(report_text).split('\n\n'):
            if paragraph.strip():
                story.extend([Paragraph(escape(paragraph).replace('\n', '<br/>'), styles['BodyText']), Spacer(1, 10)])
        for index, report in enumerate(reports, 1):
            story.extend([PageBreak(), Paragraph(escape(f"{index}. {report['filename']}"), styles['Heading1'])])
            if report.get('status'):
                story.extend([Paragraph(escape(report['status']), styles['BodyText']), Spacer(1, 12)])
            story.append(Paragraph('Resumen del archivo', styles['Heading2']))
            data = [[Paragraph('Indicador', styles['BodyText']), Paragraph('Valor', styles['BodyText'])]]
            for field in report['metrics']['summary']:
                value = f"{field['value']:,.2f}".rstrip('0').rstrip('.')
                if field['format'] == 'money':
                    value = '$' + value
                elif field['format'] == 'percent':
                    value += '%'
                data.append([Paragraph(escape(field['label']), styles['BodyText']), Paragraph(value, styles['BodyText'])])
            table = Table(data, colWidths=[350, 150], repeatRows=1, hAlign='LEFT')
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#dbeafe')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#f8fafc'), colors.white]),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ]))
            story.extend([table, Spacer(1, 18), Paragraph('Gráficas del archivo', styles['Heading2'])])
            if not report['charts']:
                story.append(Paragraph('No hay columnas adecuadas para generar gráficas.', styles['BodyText']))
            for chart in report['charts']:
                story.append(KeepTogether([Paragraph(escape(chart['title']), styles['Heading3']),
                                          chart_drawing(chart), Paragraph(escape(chart.get('note', '')), styles['BodyText']), Spacer(1, 18)]))
        def footer(canvas, document):
            canvas.saveState()
            canvas.setFont('Helvetica', 8)
            canvas.setFillColor(colors.HexColor('#64748b'))
            canvas.drawString(40, 25, 'Analizador Empresarial · Reporte de la sesión')
            canvas.drawRightString(letter[0] - 40, 25, f'Página {document.page}')
            canvas.restoreState()
        doc.build(story, onFirstPage=footer, onLaterPages=footer)
        return output_path

    @staticmethod
    def build_report_pdf(title: str, analysis_text: str, output_path: str, charts=None):
        doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
        styles = getSampleStyleSheet()
        heading_style = ParagraphStyle('CustomHeading', parent=styles['Heading2'],
                                       textColor=colors.HexColor('#1d4ed8'), spaceAfter=10)
        story = [Paragraph(escape(title), styles['Title']), Spacer(1, 18),
                 Paragraph('Análisis del negocio', heading_style)]
        for paragraph in to_plain_text(analysis_text).split('\n\n'):
            if paragraph.strip():
                story.extend([Paragraph(escape(paragraph).replace('\n', '<br/>'), styles['BodyText']), Spacer(1, 10)])
        if charts:
            story.extend([Spacer(1, 18), Paragraph('Gráficas de los datos', heading_style)])
            for chart in charts:
                story.append(KeepTogether([
                    Paragraph(escape(chart['title']), styles['Heading3']),
                    chart_drawing(chart),
                    Paragraph(escape(chart.get('note', '')), styles['BodyText']),
                    Spacer(1, 18),
                ]))
        doc.build(story)
        return output_path
