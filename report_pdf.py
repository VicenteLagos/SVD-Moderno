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
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether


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


def _cb_text(flagged, available=True):
    """Devuelve el texto de la casilla: [X], [ ] o —"""
    if not available:
        return _NA
    return _FILL if flagged else _EMPTY


def _build_row_cells(r, cell_style, folio_style):
    """Construye las celdas para una fila de la tabla."""
    available = r['kind'] == 'pair'
    is_unpaired = r['kind'] != 'pair'
    
    # Fila completa con todos los detalles
    cells = []
    
    # N°Sif
    cells.append(str(r.get('sif', '—')))
    
    # N°Folio - en negrita para destacar
    if available:
        folio_html = f'<b><code>{r.get("folio", "—")}</code></b>'
    else:
        folio_html = f'<b>{r.get("folio", "—")}</b>'
    cells.append(Paragraph(folio_html, folio_style))
    
    # Planta
    planta_display = r.get('planta_display', _NA)
    name, code = _split_display(planta_display)
    if name and code:
        cells.append(Paragraph(f'{escape(name)}<br/><font size="7">{escape(code)}</font>', cell_style))
    elif name:
        cells.append(Paragraph(escape(name), cell_style))
    elif code:
        cells.append(Paragraph(escape(code), cell_style))
    else:
        cells.append(Paragraph(escape(_NA), cell_style))
    
    # F. Inspección
    cells.append(r.get('fecha_ins_display', _NA))
    
    # F. Despacho
    cells.append(r.get('fecha_des_display', _NA))
    
    # Especie
    especie_display = r.get('especie_display', _NA) or _NA
    name, code = _split_display(especie_display)
    if name and code:
        cells.append(Paragraph(f'{escape(name)}<br/><font size="7">{escape(code)}</font>', cell_style))
    elif name:
        cells.append(Paragraph(escape(name), cell_style))
    elif code:
        cells.append(Paragraph(escape(code), cell_style))
    else:
        cells.append(Paragraph(escape(_NA), cell_style))
    
    # Mercado
    mercado_display = r.get('mercado_display', _NA) or _NA
    name, code = _split_display(mercado_display)
    if name and code:
        cells.append(Paragraph(f'{escape(name)}<br/><font size="7">{escape(code)}</font>', cell_style))
    elif name:
        cells.append(Paragraph(escape(name), cell_style))
    elif code:
        cells.append(Paragraph(escape(code), cell_style))
    else:
        cells.append(Paragraph(escape(_NA), cell_style))
    
    # Cajas
    if available:
        cells.append(str(r.get('cajas_folio', 0)))
    else:
        cells.append(_NA)
    
    # Casillas de verificación (C, M, F)
    cells.append(_cb_text(r.get('flag_c', False), available))
    cells.append(_cb_text(r.get('flag_m', False), available))
    cells.append(_cb_text(r.get('flag_f', False), available))
    
    return cells


def build_report_pdf(rows, out_path, totals=None):
    """Escribe el informe PDF en out_path y devuelve la ruta.
    
    rows: lista de dicts como produce verify_pairs.build_verify_pairs.
    """
    landscape_a4 = landscape(A4)
    # Margenes generosos para mejor legibilidad
    doc = SimpleDocTemplate(
        out_path,
        pagesize=landscape_a4,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title='Informe de Verificación Despacho × Inspección',
        author='SVD Modern App',
    )

    styles = getSampleStyleSheet()
    # Fuentes grandes para legibilidad física
    title_style = ParagraphStyle('rp_title', parent=styles['Title'], fontSize=18, leading=22)
    sub_style = ParagraphStyle('rp_sub', parent=styles['Normal'], fontSize=10, leading=14, textColor=colors.HexColor('#444444'))
    head_style = ParagraphStyle('rp_head', parent=styles['Normal'], fontSize=10, leading=14, fontName='Helvetica-Bold')
    cell_style = ParagraphStyle('rp_cell', parent=styles['Normal'], fontSize=10, leading=14)
    folio_style = ParagraphStyle('rp_folio', parent=styles['Normal'], fontSize=9, leading=13, fontName='Courier')

    now = datetime.datetime.now().strftime('%d/%m/%Y %H:%M')
    story = [
        Paragraph('Informe de Verificación — Despacho × Inspección', title_style),
        Spacer(1, 2 * mm),
        Paragraph(f'Generado el {now} · Programa Origen SAG', sub_style),
        Spacer(1, 5 * mm),
    ]

    # Tabla - anchos optimizados para 90% del contenido
    header = [
        Paragraph(t, head_style) for t in
        ['N°Sif', 'N°Folio', 'Planta', 'F. Inspección', 'F. Despacho',
         'Especie', 'Mercado', 'Cajas', 'C', 'M', 'F']
    ]
    data = [header]
    row_bg = []
    for i, r in enumerate(rows, start=1):
        data.append(_build_row_cells(r, cell_style, folio_style))
        if r['kind'] == 'pair' and r['n_flags'] > 0:
            row_bg.append((i, colors.HexColor('#FFE5E5')))  # Error - rojo muy claro
        elif r['kind'] != 'pair':
            row_bg.append((i, colors.HexColor('#FFF8E1')))  # Sin par - amarillo muy claro

    # A4 horizontal: 297mm - 20mm (márgenes) = 277mm utilizable
    # Distribución proporcional para mejor legibilidad
    col_widths = [
        14 * mm,   # N°Sif
        30 * mm,   # N°Folio
        28 * mm,   # Planta
        22 * mm,   # F. Inspección
        22 * mm,   # F. Despacho
        34 * mm,   # Especie
        34 * mm,   # Mercado
        18 * mm,   # Cajas
        10 * mm,   # C
        10 * mm,   # M
        10 * mm,   # F
    ]

    tbl = Table(data, colWidths=col_widths, repeatRows=1, hAlign='LEFT')
    style_cmds = [
        # Bordes definidos pero visibles
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CCCCCC')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F0F3F8')),  # Azul muy claro header
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        # Alineación de columnas
        ('ALIGN', (7, 1), (7, -1), 'RIGHT'),  # Cajas a la derecha
        ('ALIGN', (8, 1), (10, -1), 'CENTER'),  # Casillas centradas
        # Fuente header
        ('FONTSIZE', (0, 0), (-1, 0), 11),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]
    
    for idx, bg in row_bg:
        style_cmds.append(('BACKGROUND', (0, idx), (-1, idx), bg))
    
    tbl.setStyle(TableStyle(style_cmds))
    story.append(tbl)

    # Leyenda clara
    legend = [
        Spacer(1, 6 * mm),
        Paragraph(
            '<b>Casillas de verificación:</b> C = cajas no coinciden | M = mercado no coincide | F = fechas no coinciden<br/>'
            '<b>[X]</b> = error en ese folio | <b>[ ]</b> = ok<br/>'
            '<b>Fila amarilla</b> = folio sin contraparte | <b>Fila rosa</b> = folio con error',
            ParagraphStyle('rp_leg', parent=styles['Normal'], fontSize=9, leading=12, textColor=colors.HexColor('#555555')),
        ),
    ]
    story.extend(legend)

    doc.build(story)
    return out_path