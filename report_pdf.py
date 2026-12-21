"""
Genera el informe PDF de verificación despacho × inspección con reportlab.
Cada fila es un folio (N°Sif, N°Folio) o un archivo "sin par". A la derecha hay
tres casillas C (cajas), M (mercado) y F (fechas) que se rellenan (X) cuando
hay error en ese folio.
"""
import datetime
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


def _group_consecutive_folios(rows):
    """Agrupa filas con folios consecutivos.
    
    Devuelve una lista donde cada elemento es:
    - Un dict con 'type': 'single' y 'row' para filas individuales
    - Un dict con 'type': 'range', 'start', 'end', 'count', 'row', 'folios' para rangos
    
    Agrupa folios consecutivos de tipo 'pair' con el mismo severity y flags críticos.
    Las filas 'unpaired_ins' y 'unpaired_des' se agregan como filas sueltas al final,
    manteniendo el orden por severity.
    
    NOTA: El orden de las filas debe estar previamente por severity (descendente)
    para que los errores críticos aparezcan primero en el PDF.
    """
    if not rows:
        return []
    
    # Separar por tipo de fila
    pairs = []
    other_rows = []  # unpaired_ins, unpaired_des
    
    for r in rows:
        kind = r.get('kind')
        if kind == 'pair' and r.get('folio'):
            try:
                folio_num = int(str(r['folio']).replace('.', '').replace(',', ''))
                severity = r.get('severity', 0)
                flags = set(r.get('flags', []))
                pairs.append((folio_num, r, severity, flags))
            except (ValueError, TypeError):
                # Si el folio no es numérico, tratarlo como fila suelta
                other_rows.append(r)
        else:
            other_rows.append(r)
    
    # Agrupar consecutivos con mismas flags críticos
    groups = []
    if pairs:
        current_group = [pairs[0]]
        
        for i in range(1, len(pairs)):
            prev_folio, prev_r, prev_sev, prev_flags = current_group[-1]
            curr_folio, curr_r, curr_sev, curr_flags = pairs[i]
            
            are_consecutive = curr_folio == prev_folio + 1
            same_severity = prev_sev == curr_sev
            same_flags = prev_flags == curr_flags
            
            if are_consecutive and same_severity and same_flags:
                current_group.append(pairs[i])
            else:
                groups.append(current_group)
                current_group = [pairs[i]]
        
        groups.append(current_group)
    
    # Convertir grupos a formato para PDF
    result = []
    for group in groups:
        if len(group) == 1:
            result.append({'type': 'single', 'row': group[0][1]})
        else:
            folios = [g[0] for g in group]
            r = group[0][1]
            result.append({
                'type': 'range',
                'start': min(folios),
                'end': max(folios),
                'count': len(folios),
                'row': r,
                'folios': folios
            })
    
    # Agregar filas no emparejadas al final (manteniendo su orden)
    for r in other_rows:
        result.append({'type': 'single', 'row': r})
    
    return result


def _format_folio_for_pdf(row, folio_style):
    """Formatea el folio para mostrar en PDF, manejando rangos de consecutivos."""
    if isinstance(row, dict) and row.get('type') == 'range':
        return Paragraph(f"<code>{row['start']} - {row['end']}</code>", folio_style)
    available = row.get('kind') == 'pair'
    folio_text = f"<code>{row.get('folio', '—')}</code>" if available else row.get('folio', '—')
    return Paragraph(folio_text, folio_style)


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


def _sif_cell(r, style):
    """Celda N°Sif: para filas 'unpaired_des' muestra el correlativo del
    despacho con la marca 'SIN INS' (no existe SIF porque no hay inspección);
    para el resto muestra el SIF tal cual."""
    sif = r.get('sif', _NA)
    if r.get('kind') == 'unpaired_des':
        html = f'{escape(str(sif))}<br/><font size="6.5" color="#666666">SIN INS</font>'
        return Paragraph(html, style)
    return Paragraph(sif, style) if isinstance(sif, str) else sif


def _row_cells(r, folio_style, cell_style, head_style):
    """Devuelve la lista de celdas de una fila (para el Table de reportlab)."""
    available = r['kind'] == 'pair'
    folio_text = f"<code>{r.get('folio', '—')}</code>" if available else r.get('folio', '—')
    return [
        _sif_cell(r, head_style),
        Paragraph(folio_text, folio_style),
        _name_code_cell(r.get('planta_display', _NA), cell_style),
        _escape_in_cbox(r.get('fecha_ins_display', _NA), cell_style),
        _escape_in_cbox(r.get('fecha_des_display', _NA), cell_style),
        _name_code_cell(r.get('especie_display', _NA), cell_style),
        _name_code_cell(r.get('mercado_display', _NA), cell_style),
        r.get('cajas_folio', 0) if available else _NA,
        _cb(r.get('flag_c', False), available),
        _cb(r.get('flag_m', False), available),
        _cb(r.get('flag_f', False), available),
        _cb(r.get('flag_m_sec', False), available),  # S flag: mercado secundario
    ]

def _escape_in_cbox(text, cell_style):
    """Escapa texto para mostrarlo dentro de una caja de verificación (fechas, números)."""
    if text is None or text == '':
        return _NA
    return Paragraph(escape(str(text)), cell_style)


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
    title_style = ParagraphStyle('rp_title', parent=styles['Title'], fontSize=15, leading=18)
    sub_style = ParagraphStyle('rp_sub', parent=styles['Normal'], fontSize=8, leading=10, textColor=colors.HexColor('#555555'))
    head_style = ParagraphStyle('rp_head', parent=styles['Normal'], fontSize=8, leading=10, fontName='Helvetica-Bold')
    cell_style = ParagraphStyle('rp_cell', parent=styles['Normal'], fontSize=8, leading=10)
    folio_style = ParagraphStyle('rp_folio', parent=styles['Normal'], fontSize=6, leading=7, fontName='Courier')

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
         'Especie', 'Mercado (país desp.)', 'Cajas', 'C', 'M', 'F', 'S']
    ]
    data = [header]
    row_bg = []
    for i, r in enumerate(rows, start=1):
        data.append(_row_cells(r, folio_style, cell_style, head_style))
        if r['kind'] == 'pair' and r['n_flags'] > 0:
            row_bg.append((i, colors.HexColor('#FDE2E2')))  # folio con error
        elif r['kind'] != 'pair':
            row_bg.append((i, colors.HexColor('#FFF3D6')))  # sin par

    # A4 apaisado usable = 297 - 2*12 = 273 mm. Anchos balanceados: las columnas
    # de nombre/código (Planta, Especie, Mercado) sobran para que el texto
    # quepa en 1-2 líneas sin desbordar sobre la siguiente columna.
    col_widths = [
        14 * mm,   # N°Sif
        30 * mm,   # N°Folio (folio único)
        22 * mm,   # Planta
        19 * mm,   # F. Inspección
        19 * mm,   # F. Despacho
        42 * mm,   # Especie
        42 * mm,   # Mercado
        18 * mm,   # Cajas
        9 * mm,    # C
        9 * mm,    # M
        9 * mm,    # F
        8 * mm,    # S (mercado secundario)
    ]
    # Total: 248 mm ≈ 90% del ancho usable de A4 horizontal (273 mm con márgenes 12 mm)
    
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
            'Casillas: C = cajas no coinciden · M = mercado no coincide · F = fechas no coinciden · S = mercado secundario. '
            'Una casilla [X] indica que ese folio tiene el error correspondiente. '
            'Fila amarilla = folio "sin par" (sin contraparte). Fila roja = folio con error. '
            'En N°Sif, el número con la marca "SIN INS" es el correlativo del despacho: no existe SIF porque no hay inspección.',
            ParagraphStyle('rp_leg', parent=styles['Normal'], fontSize=7.5, leading=10, textColor=colors.HexColor('#666666')),
        ),
    ]
    story.extend(legend)

    doc.build(story)
    return out_path


# ---------------------------------------------------------------------------
# Informe PDF agrupado por planta
# ---------------------------------------------------------------------------

def build_report_pdf_by_plant(verify_result, output_or_path):
    """Genera el informe PDF con secciones por planta.

    Args:
        verify_result: dict devuelto por verify_pairs.build_verify_pairs_by_plant.
        output_or_path: ruta del archivo (str/Path) o objeto file-like (BytesIO) para salida.

    Devuelve la ruta del PDF generado (si se pasó una ruta) o None (si se pasó BytesIO).
    """
    # Determinar si output_or_path es un path o un file-like
    is_path = isinstance(output_or_path, (str, Path))
    if is_path:
        out_path = Path(output_or_path) if not isinstance(output_or_path, Path) else output_or_path
    else:
        out_path = None
    
    plants = verify_result.get('plants', {})
    totals = verify_result.get('totals', {})
    errors = verify_result.get('errors', [])

    landscape_a4 = landscape(A4)
    doc = SimpleDocTemplate(
        output_or_path if not is_path else str(output_or_path),
        pagesize=landscape_a4,
        leftMargin=6 * mm,
        rightMargin=6 * mm,
        topMargin=7 * mm,
        bottomMargin=7 * mm,
        title='Informe de Verificación por Planta',
        author='SVD Modern App',
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('rp_title', parent=styles['Title'], fontSize=12, leading=15)
    sub_style = ParagraphStyle('rp_sub', parent=styles['Normal'], fontSize=8, leading=10, textColor=colors.HexColor('#555555'))
    plant_head_style = ParagraphStyle('rp_plant_head', parent=styles['Normal'],
                                      fontSize=10, leading=13, fontName='Helvetica-Bold',
                                      textColor=colors.HexColor('#1a3a5c'))
    sec_head_style = ParagraphStyle('rp_sec_head', parent=styles['Normal'],
                                    fontSize=8, leading=11, fontName='Helvetica-Bold',
                                    textColor=colors.HexColor('#333333'))
    head_style = ParagraphStyle('rp_head', parent=styles['Normal'], fontSize=7, leading=8, fontName='Helvetica-Bold')
    cell_style = ParagraphStyle('rp_cell', parent=styles['Normal'], fontSize=7, leading=8.5)
    folio_style = ParagraphStyle('rp_folio', parent=styles['Normal'], fontSize=6, leading=7, fontName='Courier')

    now = datetime.datetime.now().strftime('%d/%m/%Y %H:%M')
    story = [
        Paragraph('Informe de Verificación — Despacho × Inspección × Repaletización × Interplanta × Anulaciones', title_style),
        Spacer(1, 1 * mm),
        Paragraph(
            f'Generado el {now} · Programa Origen SAG · {totals.get("n_plants", 0)} planta(s), '
            f'{totals.get("des", 0)} DES, {totals.get("ins", 0)} INS, '
            f'{totals.get("rep", 0)} REP, {totals.get("int", 0)} INT, {totals.get("det_files", 0)} DET',
            sub_style,
        ),
        Spacer(1, 2 * mm),
    ]

    # --- Sección por planta ---
    for plant_code in sorted(plants.keys()):
        plant = plants[plant_code]
        rows = plant.get('rows', [])
        rep_rows = plant.get('rep_rows', [])
        int_rows = plant.get('int_rows', [])
        det_rows = plant.get('det_rows', [])
        fc = plant.get('file_count', {})

        # Encabezado de planta
        det_count = fc.get('det', 0)
        det_label = f', {det_count} DET' if det_count > 0 else ''
        story.append(Paragraph(
            f'Planta {plant_code}  —  {fc.get("des", 0)} DES, {fc.get("ins", 0)} INS' +
            f', {fc.get("rep", 0)} REP, {fc.get("int", 0)} INT{det_label}',
            plant_head_style,
        ))
        story.append(Spacer(1, 1.5 * mm))

        # Subsección: Pares DES-INS
        if rows:
            story.append(Paragraph('Pares Despacho × Inspección', sec_head_style))
            story.append(_des_ins_table(rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 2 * mm))

        # Subsección: Repaletizaciones
        if rep_rows:
            story.append(Paragraph('Repaletizaciones (.REP)', sec_head_style))
            story.append(_rep_table(rep_rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 1 * mm))
            # Agregar resumen de repaletizaciones (siempre si hay rep_rows)
            rep_summary = plant.get('rep_summary')
            if rep_summary:
                summary_tbl = _rep_summary_section(rep_summary, cell_style)
                if summary_tbl:
                    story.append(Paragraph('Resumen de Cajas por Operación:', sec_head_style))
                    story.append(summary_tbl)
            story.append(Spacer(1, 2 * mm))

        # Subsección: Despachos interplanta
        if int_rows:
            story.append(Paragraph('Despachos Interplanta (.INT)', sec_head_style))
            story.append(_int_table(int_rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 2 * mm))

        # Subsección: Folios anulados (DET)
        if det_rows:
            story.append(Paragraph('Folios Anulados (.DET)', sec_head_style))
            story.append(_det_table(det_rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 2 * mm))

        # Si no hay archivos de ningún tipo
        if not rows and not rep_rows and not int_rows and not det_rows:
            story.append(Paragraph('Sin archivos cargados para esta planta.', cell_style))
            story.append(Spacer(1, 2 * mm))

        # Separador entre plantas (salvo la última)
        if plant_code != sorted(plants.keys())[-1]:
            story.append(Spacer(1, 2 * mm))
            story.append(Table(
                [['', '']],
                colWidths=[248 * mm, 10 * mm],
                style=TableStyle([
                    ('LINEABOVE', (0, 0), (-1, 0), 0.5, colors.HexColor('#cccccc')),
                    ('TOPPADDING', (0, 0), (-1, -1), 1),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
                ]),
            ))

    # Errores de lectura
    if errors:
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph('Errores de lectura', sec_head_style))
        for e in errors:
            story.append(Paragraph(
                f"<code>{escape(e['name'])}</code> ({e['kind']}): {escape(e['error'])}",
                cell_style,
            ))

    # Leyenda
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        'Casillas: C = cajas no coinciden · M = mercado no coincide · F = fechas no coinciden · S = mercado secundario. '
        'Una casilla [X] indica que ese folio tiene el error correspondiente. '
        'Fila amarilla (#FFF3D6) = folio "sin par". Fila roja (#FDE2E2) = folio con error. '
        'Marca REP: A=Agregar, M=Modificar, E=Eliminar. '
        'En N°Sif, el número con la marca "SIN INS" es el correlativo del despacho: no existe SIF porque no hay inspección.',
        ParagraphStyle('rp_leg', parent=styles['Normal'], fontSize=7, leading=9,
                       textColor=colors.HexColor('#666666')),
    ))

    doc.build(story)
    # Si se pasó un BytesIO, no hay ruta que devolver
    return None if not is_path else out_path


def _des_ins_table(rows, folio_style, cell_style, head_style):
    """Tabla de pares DES-INS para una planta."""
    # Agrupar folios consecutivos
    grouped = _group_consecutive_folios(rows)
    
    header = [
        Paragraph(t, head_style) for t in
        ['N°Sif', 'N°Folio', 'Planta', 'F. Insp.', 'F. Desp.',
         'Especie', 'Mercado', 'Cajas', 'C', 'M', 'F', 'S']
    ]
    data = [header]
    row_bg = []
    row_idx = 1  # Para tracking de colores
    
    for item in grouped:
        if item['type'] == 'single':
            r = item['row']
            data.append(_row_cells(r, folio_style, cell_style, head_style))
            if r['kind'] == 'pair' and r['n_flags'] > 0:
                row_bg.append((row_idx, colors.HexColor('#FDE2E2')))
            elif r['kind'] != 'pair':
                row_bg.append((row_idx, colors.HexColor('#FFF3D6')))
            row_idx += 1
        else:
            # Rango de folios consecutivos
            r = item['row']
            # Usar el primer folio como referencia, pero mostrar el rango
            available = r.get('kind') == 'pair'
            folio_text = f"<code>{item['start']} - {item['end']}</code>" if available else f"{item['start']} - {item['end']}"
            
            data.append([
                r['sif'],
                Paragraph(folio_text, folio_style),
                _name_code_cell(r.get('planta_display', _NA), cell_style),
                _escape_in_cbox(r.get('fecha_ins_display', _NA), cell_style),
                _escape_in_cbox(r.get('fecha_des_display', _NA), cell_style),
                _name_code_cell(r.get('especie_display', _NA), cell_style),
                _name_code_cell(r.get('mercado_display', _NA), cell_style),
                r.get('cajas_folio', 0) if available else _NA,
                _cb(r['flag_c'], available),
                _cb(r['flag_m'], available),
                _cb(r['flag_f'], available),
                _cb(r.get('flag_m_sec', False), available),
            ])
            
            if available and r['n_flags'] > 0:
                row_bg.append((row_idx, colors.HexColor('#FDE2E2')))
            elif not available:
                row_bg.append((row_idx, colors.HexColor('#FFF3D6')))
            row_idx += 1

    col_widths = [
        14 * mm, 24 * mm, 16 * mm, 16 * mm, 16 * mm,
        42 * mm, 42 * mm, 18 * mm, 9 * mm, 9 * mm, 9 * mm, 9 * mm,
    ]
    # Total: 248 mm ≈ 90% del ancho usable de A4 horizontal
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DDE3F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('ALIGN', (8, 0), (-1, -1), 'CENTER'),
        ('ALIGN', (7, 1), (7, -1), 'RIGHT'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]
    for idx, bg in row_bg:
        style_cmds.append(('BACKGROUND', (0, idx), (-1, idx), bg))
    tbl.setStyle(TableStyle(style_cmds))
    return tbl


def _det_table(det_rows, folio_style, cell_style, head_style):
    """Tabla de folios anulados (DET) para una planta.
    
    Muestra historial de folios anulados:
    - Folios Anulados: TODOS los folios anulados (columna principal)
    - Con Inspección: Folios que estaban inspeccionados antes de anularse
    - Sin Inspección: Folios que estaban despachados pero no inspeccionados
    """
    if not det_rows:
        return None

    header = [
        Paragraph(t, head_style) for t in
        ['Correlativo', 'Planta', 'N°Folios', 'Folios Anulados', 'Con Inspección', 'Sin Inspección']
    ]
    data = [header]
    for r in det_rows:
        if r.get('kind') != 'det' or not r.get('file_name'):
            continue
        # folios is a list of strings (folio pallet numbers)
        folios_list = r.get('folios', [])
        folio_strings = []
        for f in folios_list:
            if not f: continue
            if isinstance(f, str):
                folio_strings.append(f)
            elif isinstance(f, dict):
                folio_strings.append(str(f.get('folio_pallet', '')))
            else:
                folio_strings.append(str(getattr(f, 'folio_pallet', f)))

        # Mostrar todos los folios sin truncar
        folios_str = ', '.join(folio_strings) if folio_strings else '—'
        
        # Campo folios_with_ins: folios que estaban inspeccionados antes de anularse
        with_ins_list = r.get('folios_with_ins', [])
        with_ins_str = ', '.join(with_ins_list) if with_ins_list else '—'
        
        # Campo not_counted: folios eliminados sin tener inspección previa
        not_counted_list = r.get('not_counted', [])
        not_counted_str = ', '.join(not_counted_list) if not_counted_list else '—'

        data.append([
            r.get('correlativo', '—'),
            _name_code_cell(r.get('planta_display', '—'), cell_style),
            str(r.get('folio_count', 0)),
            Paragraph(f"<code>{escape(folios_str)}</code>", folio_style),
            Paragraph(f"<em>{escape(with_ins_str)}</em>", folio_style) if with_ins_str != '—' else '—',
            Paragraph(f"<em>{escape(not_counted_str)}</em>", folio_style) if not_counted_str != '—' else '—',
        ])

    col_widths = [25 * mm, 16 * mm, 12 * mm, 45 * mm, 40 * mm, 30 * mm]
    # Total: 168 mm (tabla compacta para DET con 6 columnas)
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#FFF3D6')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]))
    return tbl


def _rep_table(rep_rows, folio_style, cell_style, head_style):
    """Tabla de repaletizaciones .REP para una planta."""
    header = [
        Paragraph(t, head_style) for t in
        ['Archivo', 'Marca', 'N°Sif', 'N°Folio', 'Cajas', 'Especie']
    ]
    data = [header]
    
    # Limitar a las primeras 10 filas para que no sea muy largo, 
    # el resto se ve en el resumen de cajas.
    display_rows = rep_rows[:10]
    for r in display_rows:
        data.append([
            r.get('file_name', '—'),
            r.get('marca', '—'),
            r.get('solicitud', '—'),
            Paragraph(f"<code>{escape(r.get('folio_pallet', '—'))}</code>", folio_style),
            r.get('cajas', 0),
            _name_code_cell(r.get('especie', '—'), cell_style),
        ])
    
    if len(rep_rows) > 10:
        data.append([
            f"(... {len(rep_rows) - 10} filas más omitidas, ver resumen abajo)", 
            '', '', '', '', ''
        ])

    col_widths = [25 * mm, 12 * mm, 22 * mm, 30 * mm, 16 * mm, 38 * mm]
    # Total: 243 mm ≈ 90% del ancho usable de A4 horizontal
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E8F0E8')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]))
    return tbl


def _int_table(int_rows, folio_style, cell_style, head_style):
    """Tabla de despachos interplanta .INT para una planta."""
    header = [
        Paragraph(t, head_style) for t in
        ['Archivo', 'N°Folio', 'Cajas', 'Especie', 'País']
    ]
    data = [header]
    for r in int_rows:
        data.append([
            r.get('file_name', '—'),
            Paragraph(f"<code>{escape(r.get('folio_pallet', '—'))}</code>", folio_style),
            r.get('cajas', 0),
            _name_code_cell(r.get('especie', '—'), cell_style),
            _name_code_cell(r.get('pais', '—'), cell_style),
        ])

    col_widths = [25 * mm, 30 * mm, 16 * mm, 42 * mm, 42 * mm]
    # Total: 243 mm ≈ 90% del ancho usable de A4 horizontal
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E0E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]))
    return tbl


def _rep_summary_section(rep_summary, cell_style):
    """Sección de resumen de repaletizaciones con conteo de cajas por operación."""
    if not rep_summary:
        return None
    
    added = rep_summary.get('added', {}).get('cajas', 0)
    modified = rep_summary.get('modified', {}).get('cajas', 0)
    deleted = rep_summary.get('deleted', {}).get('cajas', 0)
    
    if added == 0 and modified == 0 and deleted == 0:
        return None
    
    from reportlab.platypus import Table, TableStyle
    from reportlab.lib.units import mm
    
    summary_data = [
        ['Operación', 'Cajas', 'Color'],
    ]
    
    if added > 0:
        summary_data.append(['Agregadas', str(added), 'Verde (A)'])
    if modified > 0:
        summary_data.append(['Modificadas', str(modified), 'Amarillo (M)'])
    if deleted > 0:
        summary_data.append(['Borradas (E)', str(deleted), 'Rojo (E)'])
    
    tbl = Table(summary_data, colWidths=[40 * mm, 20 * mm, 40 * mm])
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DDE3F0')),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    
    return tbl
