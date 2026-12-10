"""
Genera el informe PDF de verificación despacho × inspección con reportlab.
Cada fila es un folio (N°Sif, N°Folio) o un archivo "sin par". A la derecha hay
tres casillas C (cajas), M (mercado) y F (fechas) que se rellenan (X) cuando
hay error en ese folio.
"""
import datetime
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


# Carácter de casilla: [X] rellena (hay error) / [ ] vacía.
_FILL, _EMPTY, _NA = '[X]', '[ ]', '—'

# 'NOMBRE (CÓDIGO)' -> ('NOMBRE', 'CÓDIGO'). Celda que solo tiene código no tiene nombre.
_NAME_CODE_RE = re.compile(r'^(?P<name>.+?)\s*\((?P<code>[^)]+)\)\s*$')


def _split_display(display):
    """Separa 'NOMBRE (CÓDIGO)' en (nombre, código). '—' o vacío -> ('', '')."""
    display = (display or '').strip()
    if not display or display == _NA:
        return '', ''
    m = _NAME_CODE_RE.match(display)
    if m:
        return m.group('name').strip(), m.group('code').strip()
    return '', display


def _cb(flagged, available=True):
    """Devuelve el texto de la casilla. '—' cuando no aplica (sin par)."""
    if not available:
        return _NA
    return _FILL if flagged else _EMPTY


def _name_code_cell(display, cell_style):
    """Celda que apila 'NOMBRE' y 'CÓDIGO' en dos líneas dentro del ancho de la
    columna (evita el desborde sobre la columna siguiente)."""
    name, code = _split_display(display)
    if not name and not code:
        return Paragraph(escape(_NA), cell_style)
    if not name:
        return Paragraph(escape(code), cell_style)
    if not code:
        return Paragraph(escape(name), cell_style)
    html = f'{escape(name)}<br/><font size="8" color="#555555">{escape(code)}</font>'
    return Paragraph(html, cell_style)


def _row_cells(r, folio_style, cell_style):
    """Devuelve la lista de celdas de una fila (para el Table de reportlab)."""
    available = r['kind'] == 'pair'
    folio_text = f"<code>{r.get('folio', '—')}</code>" if available else r.get('folio', '—')
    return [
        r['sif'],
        Paragraph(folio_text, folio_style),
        _name_code_cell(r.get('planta_display', _NA), cell_style),
        r.get('fecha_ins_display', _NA),
        r.get('fecha_des_display', _NA),
        _name_code_cell(r.get('especie_display', _NA), cell_style),
        _name_code_cell(r.get('mercado_display', _NA), cell_style),
        r.get('cajas_folio', 0) if available else _NA,
        _cb(r['flag_c'], available),
        _cb(r['flag_m'], available),
        _cb(r['flag_f'], available),
    ]


def build_report_pdf(rows, out_path, totals=None):
    """Escribe el informe PDF en out_path y devuelve la ruta.

    rows: lista de dicts como produce verify_pairs.build_verify_pairs.
    """
    landscape_a4 = landscape(A4)
    doc = SimpleDocTemplate(
        out_path,
        pagesize=landscape_a4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title='Informe de Verificación Despacho × Inspección',
        author='SVD Modern App',
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('rp_title', parent=styles['Title'], fontSize=16, leading=20)
    sub_style = ParagraphStyle('rp_sub', parent=styles['Normal'], fontSize=9, leading=13, textColor=colors.HexColor('#555555'))
    head_style = ParagraphStyle('rp_head', parent=styles['Normal'], fontSize=9, leading=12, fontName='Helvetica-Bold')
    cell_style = ParagraphStyle('rp_cell', parent=styles['Normal'], fontSize=9, leading=12)
    folio_style = ParagraphStyle('rp_folio', parent=styles['Normal'], fontSize=8, leading=11, fontName='Courier')

    now = datetime.datetime.now().strftime('%d/%m/%Y %H:%M')
    story = [
        Paragraph('Informe de Verificación — Despacho × Inspección', title_style),
        Spacer(1, 2 * mm),
        Paragraph(f'Generado el {now} · Programa Origen SAG', sub_style),
        Spacer(1, 4 * mm),
    ]

    # Tabla
    header = [
        Paragraph(t, head_style) for t in
        ['N°Sif', 'N°Folio', 'Planta', 'F. Inspección', 'F. Despacho',
         'Especie', 'Mercado (país desp.)', 'Cajas', 'C', 'M', 'F']
    ]
    data = [header]
    row_bg = []
    for i, r in enumerate(rows, start=1):
        data.append(_row_cells(r, folio_style, cell_style))
        if r['kind'] == 'pair' and r['n_flags'] > 0:
            row_bg.append((i, colors.HexColor('#FDE2E2')))  # folio con error
        elif r['kind'] != 'pair':
            row_bg.append((i, colors.HexColor('#FFF3D6')))  # sin par

    # A4 apaisado usable = 297 - 2*12 = 273 mm. Anchos balanceados: las columnas
    # de nombre/código (Planta, Especie, Mercado) sobran para que el texto
    # quepa en 1-2 líneas sin desbordar sobre la siguiente columna.
    col_widths = [
        16 * mm,   # N°Sif
        32 * mm,   # N°Folio (folio único, con borde claro)
        26 * mm,   # Planta
        24 * mm,   # F. Inspección
        24 * mm,   # F. Despacho
        48 * mm,   # Especie
        48 * mm,   # Mercado
        22 * mm,   # Cajas
        10 * mm,   # C
        10 * mm,   # M
        10 * mm,   # F
    ]

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#666666')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DDE3F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        # Centrar las columnas de casillas y cajas
        ('ALIGN', (8, 0), (10, -1), 'CENTER'),
        ('ALIGN', (7, 1), (7, -1), 'RIGHT'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('FONTNAME', (8, 0), (10, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]
    for idx, bg in row_bg:
        style_cmds.append(('BACKGROUND', (0, idx), (-1, idx), bg))
    tbl.setStyle(TableStyle(style_cmds))
    story.append(tbl)

    # Leyenda
    legend = [
        Spacer(1, 5 * mm),
        Paragraph(
            'Casillas: C = cajas no coinciden · M = mercado no coincide · F = fechas no coinciden. '
            'Una casilla [X] indica que ese folio tiene el error correspondiente. '
            'Fila ámbar = folio "sin par" (sin contraparte). Fila gris = folio con error.',
            ParagraphStyle('rp_leg', parent=styles['Normal'], fontSize=8.5, leading=11, textColor=colors.HexColor('#555555')),
        ),
    ]
    story.extend(legend)

    doc.build(story)
    return out_path
