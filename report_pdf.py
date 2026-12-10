"""
Genera el informe PDF de verificación despacho × inspección con reportlab.
Cada fila es un par (N°Sif, N°Folio) o un archivo "sin par". A la derecha hay
tres casillas C (cajas), M (mercado) y F (fechas) que se rellenan (X) cuando
hay error en ese par.
"""
import datetime
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


# Carácter de casilla: [X] rellena (hay error) / [ ] vacía.
_FILL, _EMPTY, _NA = '[X]', '[ ]', '—'
_MAX_FOLIOS = 8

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


def _folios_cell(folios, max_per_col=4):
    """Celda con la lista de folios de pallet en 2 columnas compactas.
    
    Máx. _MAX_FOLIOS mostrados, luego '… +K más'.
    Muestra los folios en 2 columnas para mejor legibilidad.
    """
    if not folios:
        return '—'
    shown = folios[:_MAX_FOLIOS]
    extra = len(folios) - len(shown)
    
    # Dividir en 2 columnas
    mid = (len(shown) + 1) // 2
    col1 = shown[:mid]
    col2 = shown[mid:]
    
    # Generar filas con 2 columnas
    rows_html = []
    for i in range(max(len(col1), len(col2))):
        f1 = f'<code style="font-family:Courier">{escape(col1[i])}</code>' if i < len(col1) else ''
        f2 = f'<code style="font-family:Courier">{escape(col2[i])}</code>' if i < len(col2) else ''
        row = f'{f1}&nbsp;&nbsp;{f2}' if f1 and f2 else f'{f1}{f2}'
        rows_html.append(row)
    
    lines = '<br/>'.join(rows_html)
    if extra > 0:
        lines += f'<br/><font color="#888888">… +{extra} más</font>'
    return lines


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
    html = f'{escape(name)}<br/><font size="6.5" color="#666666">{escape(code)}</font>'
    return Paragraph(html, cell_style)


def _row_cells(r, folio_style, cell_style):
    """Devuelve la lista de celdas de una fila (para el Table de reportlab).
    
    Soporta campo opcional 'pending' para filas marcadas como "pendiente de revisión" 
    (fondo amarillo claro).
    """
    available = r['kind'] == 'pair'
    is_pending = r.get('pending', False)
    folio_text = _folios_cell(r.get('folios', [])) if available else f"{r['n_folios']} folios (sin par)"
    
    # Celda de archivo - mostrar el nombre del archivo (INS o DES preferido)
    file_display = r.get('des_name', '—') if r.get('ins_name', '—') == '—' else r.get('ins_name', '—')
    file_cell = Paragraph(escape(file_display), cell_style)
    
    # Celda de pendiente - mostrar X si está marcado
    pending_text = 'X' if r.get('pending', False) else ''
    pending_cell = Paragraph(escape(pending_text), cell_style)
    
    return [
        r['sif'],
        Paragraph(folio_text, folio_style),
        _name_code_cell(r.get('planta_display', _NA), cell_style),
        r.get('fecha_ins_display', _NA),
        r.get('fecha_des_display', _NA),
        _name_code_cell(r.get('especie_display', _NA), cell_style),
        _name_code_cell(r.get('mercado_display', _NA), cell_style),
        r.get('cajas_desp', 0) if available else _NA,
        _cb(r['flag_c'], available),
        _cb(r['flag_m'], available),
        _cb(r['flag_f'], available),
        file_cell,
        pending_cell,
    ]


def build_report_pdf(rows, out_path, totals=None):
    """Escribe el informe PDF en out_path y devuelve la ruta.
    
    rows: lista de dicts como produce verify_pairs.build_verify_pairs.
    
    Soporta campo opcional 'pending' en cada fila para marcar como 
    "pendiente de revisión" (fondo amarillo claro).
    """
    # Cargar filas marcadas como pendientes
    pending_keys = set()
    pending_file = Path(out_path).parent.parent / '.meta' / 'verificacion_pending.json'
    if pending_file.exists():
        try:
            with open(pending_file, 'r') as f:
                pending_data = json.load(f)
                pending_keys = {f"{k}|{v.get('des_corr', '')}|{v.get('kind', 'pair')}" 
                               for k, v in pending_data.items()}
        except:
            pass
    
    # Marcar filas pendientes en los datos
    for r in rows:
        key = f"{r.get('sif', '')}|{r.get('des_corr', '')}|{r.get('kind', 'pair')}"
        if key in pending_keys:
            r['pending'] = True
    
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
    title_style = ParagraphStyle('rp_title', parent=styles['Title'], fontSize=15, leading=18)
    sub_style = ParagraphStyle('rp_sub', parent=styles['Normal'], fontSize=8.5, leading=11, textColor=colors.HexColor('#555555'))
    head_style = ParagraphStyle('rp_head', parent=styles['Normal'], fontSize=8, leading=10, fontName='Helvetica-Bold')
    cell_style = ParagraphStyle('rp_cell', parent=styles['Normal'], fontSize=8, leading=10)
    folio_style = ParagraphStyle('rp_folio', parent=styles['Normal'], fontSize=6.5, leading=8, fontName='Courier')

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
        ['N°Sif', 'N°Folio (pallets)', 'Planta', 'F. Inspección', 'F. Despacho',
         'Especie', 'Mercado (país desp.)', 'Cajas desp.', 'C', 'M', 'F', 'Archivo', 'Pendiente']
    ]
    data = [header]
    row_bg = []
    for i, r in enumerate(rows, start=1):
        data.append(_row_cells(r, folio_style, cell_style))
        if r.get('pending', False):
            row_bg.append((i, colors.HexColor('#FFF3D6')))  # amarillo para pendiente
        elif r['kind'] == 'pair' and r['n_flags'] > 0:
            row_bg.append((i, colors.HexColor('#FDE2E2')))  # par con error
        elif r['kind'] != 'pair':
            row_bg.append((i, colors.HexColor('#FFF3D6')))  # sin par (también amarillo)

    # A4 apaisado usable = 297 - 2*12 = 273 mm. Anchos balanceados: las columnas
    # de nombre/código (Planta, Especie, Mercado) sobran para que el texto
    # quepa en 1-2 líneas sin desbordar sobre la siguiente columna.
    col_widths = [
        14 * mm,   # N°Sif
        48 * mm,   # N°Folio (lista)
        22 * mm,   # Planta
        19 * mm,   # F. Inspección
        19 * mm,   # F. Despacho
        35 * mm,   # Especie
        35 * mm,   # Mercado
        15 * mm,   # Cajas desp.
        9 * mm,    # C
        9 * mm,    # M
        9 * mm,    # F
        18 * mm,   # Archivo (nombre)
        14 * mm,   # Pendiente
    ]

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DDE3F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        # Centrar las columnas de casillas y cajas
        ('ALIGN', (8, 0), (10, -1), 'CENTER'),
        ('ALIGN', (7, 1), (7, -1), 'RIGHT'),
        ('FONTNAME', (8, 0), (10, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]
    for idx, bg in row_bg:
        style_cmds.append(('BACKGROUND', (0, idx), (-1, idx), bg))
    tbl.setStyle(TableStyle(style_cmds))
    story.append(tbl)

    # Leyenda
    legend = [
        Spacer(1, 4 * mm),
        Paragraph(
            'Casillas: C = cajas no coinciden · M = mercado no coincide · F = fechas no coinciden. '
            'Una casilla [X] indica que ese par tiene el error correspondiente. '
            'Fila ámbar = archivo "sin par" (sin contraparte). Fila roja = par con error.',
            ParagraphStyle('rp_leg', parent=styles['Normal'], fontSize=7.5, leading=10, textColor=colors.HexColor('#666666')),
        ),
    ]
    story.extend(legend)

    doc.build(story)
    return out_path
