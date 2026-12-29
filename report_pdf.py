import os
import re
import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from html import escape

# Configuración de constantes
_NA = '—'

_NAME_CODE_RE = re.compile(r'^(?P<name>.+?)\s*\((?P<code>[^)]+)\)\s*$')

def _split_display(display):
    """Separa un string 'NOMBRE (CODIGO)' en sus componentes."""
    if not display or display == _NA:
        return display
    m = _NAME_CODE_RE.match(str(display))
    if m:
        return m.group('name').strip(), m.group('code').strip()
    return str(display), ''

def _cb(flagged, available=True):
    """Devuelve un string tipo checkbox [X] o [ ]."""
    if not available:
        return _NA
    return '[X]' if flagged else '[ ]'

def _group_consecutive_folios(rows):
    """Agrupa filas con folios consecutivos.

    Devuelve una lista de items, cada uno puede ser:
    - Un dict con 'type': 'row', 'row': dict original para folios sueltos
    - Un dict con 'type': 'range', 'start', 'end', 'count', 'row', 'folios' para rangos

    Agrupa folios consecutivos de tipo 'pair' con el mismo severity y flags críticos.
    """
    if not rows:
        return []

    # 1. Separar folios numéricos de no numéricos
    pairs = []
    others = []

    for r in rows:
        kind = r.get('kind')
        # Solo agrupamos folios que son pares confirmados
        if kind == 'pair' and r.get('folio'):
            try:
                # Limpiar folio de puntos/comas si vienen formateados
                folio_num = int(str(r['folio']).replace('.', '').replace(',', ''))
                # Guardamos info de flags para no agrupar folios con distintos errores
                severity = r.get('severity', 0)
                flags = (r.get('flag_c'), r.get('flag_m'), r.get('flag_f'), r.get('flag_m_sec'))
                pairs.append((folio_num, r, severity, flags))
            except (ValueError, TypeError):
                # Si el folio no es numérico, tratarlo como fila suelta
                others.append({'type': 'row', 'row': r})
        else:
            others.append({'type': 'row', 'row': r})

    # Ordenar pares por número de folio
    pairs.sort(key=lambda x: x[0])

    # 2. Agrupar consecutivos
    grouped = []
    if pairs:
        current_group = [pairs[0]]
        for i in range(1, len(pairs)):
            prev_folio, prev_r, prev_sev, prev_flags = current_group[-1]
            curr_folio, curr_r, curr_sev, curr_flags = pairs[i]

            # Condiciones para agrupar:
            # - Son consecutivos (+1)
            # - Tienen los mismos flags de error
            # - Tienen la misma planta/especie/mercado (asumido si son del mismo reporte)
            are_consecutive = curr_folio == prev_folio + 1
            same_errors = curr_flags == prev_flags

            if are_consecutive and same_errors:
                current_group.append(pairs[i])
            else:
                # Cerrar grupo actual
                if len(current_group) > 3: # Agrupar solo si son más de 3
                    folios = [g[0] for g in current_group]
                    grouped.append({
                        'type': 'range',
                        'start': min(folios),
                        'end': max(folios),
                        'count': len(folios),
                        'row': current_group[0][1],
                        'folios': folios
                    })
                else:
                    for g in current_group:
                        grouped.append({'type': 'row', 'row': g[1]})
                current_group = [pairs[i]]

        # Cerrar último grupo
        if len(current_group) > 3:
            folios = [g[0] for g in current_group]
            grouped.append({
                'type': 'range',
                'start': min(folios),
                'end': max(folios),
                'count': len(folios),
                'row': current_group[0][1],
                'folios': folios
            })
        else:
            for g in current_group:
                grouped.append({'type': 'row', 'row': g[1]})

    # 3. Re-unir con "others" y ordenar por folio (si es posible)
    # Por ahora simplemente los devolvemos en el orden que quedaron
    return grouped + others

def _format_folio_for_pdf(row, folio_style):
    """Formatea el folio para mostrar en PDF, manejando rangos de consecutivos."""
    if isinstance(row, dict) and row.get('type') == 'range':
        return Paragraph(f"{row['start']} - {row['end']}", folio_style)
    available = row.get('kind') == 'pair'
    folio_text = f"{row.get('folio', '—')}" if available else row.get('folio', '—')
    return Paragraph(folio_text, folio_style)

def _name_code_cell(display, cell_style):
    """Devuelve un Paragraph con el nombre más grande y el código pequeño abajo."""
    if not display or display == _NA:
        return _NA
    name, code = _split_display(display)
    if code:
        html = f'{escape(str(name))}<br/><font size="7" color="#666666">({escape(str(code))})</font>'
        return Paragraph(html, cell_style)
    return Paragraph(escape(str(display)), cell_style)

def _sif_cell(r, style):
    """Devuelve la celda del SIF. Si es un despacho sin par,
    para el resto muestra el SIF tal cual."""
    sif = r.get('sif', _NA)
    if r.get('kind') == 'unpaired_des':
        html = f'{escape(str(sif))}<br/><font size="6.5" color="#666666">SIN INS</font>'
        return Paragraph(html, style)
    return Paragraph(sif, style) if isinstance(sif, str) else sif

def _get_error_desc(r):
    """Genera la descripción textual del error según los flags."""
    kind = r.get('kind')
    if kind == 'unpaired_des':
        return "DESPACHO SIN INSPECCIÓN (SIN PAR)"
    if kind == 'unpaired_ins':
        return "INSPECCIÓN SIN DESPACHO (SIN PAR)"

    errors = []
    if r.get('flag_c'):
        ins = r.get('ins_cajas', '?')
        des = r.get('des_cajas', '?')
        errors.append(f"CAJAS: Insp. {ins}, Desp. {des}")
    if r.get('flag_f'):
        errors.append("FECHA: Despacho > 60 días desde insp.")
    if r.get('flag_m'):
        errors.append("MERCADO: No coincide país desp. con inspección")
    if r.get('flag_m_sec'):
        errors.append("MERCADO SECUNDARIO: No habilitado")

    if not errors:
        return ""
    return " / ".join(errors)

def _row_cells(r, folio_style, cell_style, head_style):
    """Devuelve la lista de celdas de una fila (para el Table de reportlab)."""
    available = r['kind'] == 'pair'
    folio_text = f"{r.get('folio', '—')}"
    return [
        _sif_cell(r, head_style),
        Paragraph(folio_text, folio_style),
        _name_code_cell(r.get('planta_display', _NA), cell_style),
        _escape_in_cbox(r.get('fecha_ins_display', _NA), cell_style),
        _escape_in_cbox(r.get('fecha_des_display', _NA), cell_style),
        _name_code_cell(r.get('especie_display', _NA), cell_style),
        _name_code_cell(r.get('mercado_display', _NA), cell_style),
        r.get('cajas_folio', 0) if available else _NA,
        Paragraph(escape(_get_error_desc(r)), cell_style)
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
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title='Informe de Verificación Despacho × Inspección',
        author='SVD Modern App',
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('rp_title', parent=styles['Title'], fontSize=15, leading=18)
    sub_style = ParagraphStyle('rp_sub', parent=styles['Normal'], fontSize=9, leading=11, textColor=colors.HexColor('#555555'))
    head_style = ParagraphStyle('rp_head', parent=styles['Normal'], fontSize=9.5, leading=12, fontName='Helvetica-Bold')
    cell_style = ParagraphStyle('rp_cell', parent=styles['Normal'], fontSize=9.5, leading=12)
    folio_style = ParagraphStyle('rp_folio', parent=styles['Normal'], fontSize=10, leading=12, fontName='Courier-Bold')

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
        ['N°Sif', 'N°Folio', 'Planta', 'F. Insp.', 'F. Desp.',
         'Especie', 'País Desp.', 'Cajas', 'Error']
    ]
    data = [header]
    row_bg = []
    for i, r in enumerate(rows, start=1):
        data.append(_row_cells(r, folio_style, cell_style, head_style))
        if r['kind'] == 'pair' and r['n_flags'] > 0:
            row_bg.append((i, colors.HexColor('#FDE2E2')))  # folio con error
        elif r['kind'] != 'pair':
            row_bg.append((i, colors.HexColor('#FFF3D6')))  # sin par

    # A4 apaisado usable = 297 - 2*10 = 277 mm.
    col_widths = [
        16 * mm,   # N°Sif
        32 * mm,   # N°Folio
        28 * mm,   # Planta
        22 * mm,   # F. Insp.
        22 * mm,   # F. Desp.
        36 * mm,   # Especie
        36 * mm,   # Mercado
        16 * mm,   # Cajas
        69 * mm,   # Error (descripcion)
    ]

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DDE3F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('ALIGN', (7, 1), (7, -1), 'RIGHT'),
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
            'Fila amarilla = folio "sin par". Fila roja = folio con error. '
            'CAJAS: Diferencia entre cajas inspeccionadas y despachadas. '
            'FECHA: Despacho mayor a 60 días desde la inspección. '
            'MERCADO: Desajuste entre destino de despacho e inspección. '
            'SIN PAR: Folio presente en un archivo pero ausente en su contraparte.',
            ParagraphStyle('rp_leg', parent=styles['Normal'], fontSize=8.5, leading=11, textColor=colors.HexColor('#666666')),
        ),
    ]
    story.extend(legend)

    doc.build(story)


def build_report_pdf_by_plant(verify_result, output_or_path):
    """Genera un reporte PDF consolidado con una tabla por planta.

    verify_result: el dict 'data' devuelto por _get_verify_data.
    """
    plants = verify_result.get('plants', {})
    totals = verify_result.get('totals', {})

    doc = SimpleDocTemplate(
        output_or_path,
        pagesize=landscape(A4),
        leftMargin=6 * mm,
        rightMargin=6 * mm,
        topMargin=7 * mm,
        bottomMargin=7 * mm,
        title='Informe de Verificación por Planta',
        author='SVD Modern App',
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('rp_title', parent=styles['Title'], fontSize=14, leading=17)
    sub_style = ParagraphStyle('rp_sub', parent=styles['Normal'], fontSize=9, leading=11, textColor=colors.HexColor('#555555'))
    plant_head_style = ParagraphStyle('rp_plant_head', parent=styles['Normal'],
                                      fontSize=14, leading=17, fontName='Helvetica-Bold',
                                      textColor=colors.HexColor('#1a3a5c'))
    sec_head_style = ParagraphStyle('rp_sec_head', parent=styles['Normal'],
                                    fontSize=9.5, leading=12, fontName='Helvetica-Bold',
                                    textColor=colors.HexColor('#333333'))
    head_style = ParagraphStyle('rp_head', parent=styles['Normal'], fontSize=9, leading=11, fontName='Helvetica-Bold')
    cell_style = ParagraphStyle('rp_cell', parent=styles['Normal'], fontSize=9, leading=11)
    folio_style = ParagraphStyle('rp_folio', parent=styles['Normal'], fontSize=9.5, leading=12, fontName='Courier-Bold')

    # Load plant names
    import json
    plant_names = {}
    try:
        with open('db/plantas.json', 'r', encoding='utf-8') as f:
            for p in json.load(f):
                plant_names[p['codigo_planta']] = p['nombre_planta']
    except:
        pass

    now = datetime.datetime.now().strftime('%d/%m/%Y %H:%M')
    story = [
        Paragraph('Informe de Verificación Consolidado', title_style),
        Spacer(1, 1 * mm),
        Paragraph(f'Generado el {now}', sub_style),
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

        # Encabezado de planta: nombre si existe en referencia, solo código si no
        plant_name = plant_names.get(plant_code)
        if plant_name:
            plant_header = f"{plant_name} ({plant_code})"
        else:
            plant_header = plant_code
        story.append(Paragraph(plant_header, plant_head_style))
        story.append(Spacer(1, 2 * mm))

        # 1. Tabla de Despachos vs Inspecciones (SVD)
        if rows:
            story.append(Paragraph("Verificación Despachos vs Inspecciones", sec_head_style))
            story.append(Spacer(1, 1 * mm))
            story.append(_des_ins_table(rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 4 * mm))

        # 2. Tabla de Repaletizaciones (REP)
        if rep_rows:
            story.append(Paragraph("Repaletizaciones (REP)", sec_head_style))
            story.append(Spacer(1, 1 * mm))
            story.append(_rep_table(rep_rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 4 * mm))

        # 3. Tabla de Interplantas (INT)
        if int_rows:
            story.append(Paragraph("Despachos Interplanta (INT)", sec_head_style))
            story.append(Spacer(1, 1 * mm))
            story.append(_int_table(int_rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 4 * mm))

        # 4. Tabla de Anulaciones (DET)
        if det_rows:
            story.append(Paragraph("Folios Anulados (DET)", sec_head_style))
            story.append(Spacer(1, 1 * mm))
            story.append(_det_table(det_rows, folio_style, cell_style, head_style))
            story.append(Spacer(1, 4 * mm))

        # Resumen de cajas por operacion (si hay REP)
        rep_summary = plant.get('rep_summary', [])
        if rep_summary:
            story.append(Paragraph("Resumen de Cajas (Consolidado REP)", sec_head_style))
            story.append(Spacer(1, 1 * mm))
            story.append(_rep_summary_section(rep_summary, cell_style))
            story.append(Spacer(1, 6 * mm))

        # Salto de página entre plantas
        story.append(Spacer(1, 10 * mm))

    doc.build(story)


def _des_ins_table(rows, folio_style, cell_style, head_style):
    """Tabla de verificación SVD para una planta."""
    header = [
        Paragraph(t, head_style) for t in
        ['N°Sif', 'N°Folio', 'F. Insp.', 'F. Desp.', 'Especie', 'País Desp.', 'Cajas', 'Error']
    ]
    data = [header]
    row_bg = []

    grouped = _group_consecutive_folios(rows)
    row_idx = 1
    for item in grouped:
        if item['type'] == 'row':
            r = item['row']
            data.append([
                _sif_cell(r, head_style),
                Paragraph(str(r.get('folio', '—')), folio_style),
                _escape_in_cbox(r.get('fecha_ins_display', _NA), cell_style),
                _escape_in_cbox(r.get('fecha_des_display', _NA), cell_style),
                _name_code_cell(r.get('especie_display', _NA), cell_style),
                _name_code_cell(r.get('mercado_display', _NA), cell_style),
                Paragraph(str(r.get('cajas_folio', 0)), cell_style),
                Paragraph(escape(_get_error_desc(r)), cell_style)
            ])
            if r['kind'] == 'pair' and r['n_flags'] > 0:
                row_bg.append((row_idx, colors.HexColor('#FDE2E2')))
            elif r['kind'] != 'pair':
                row_bg.append((row_idx, colors.HexColor('#FFF3D6')))
            row_idx += 1
        else:
            # Rango de folios consecutivos
            r = item['row']
            folio_text = f"{item['start']} - {item['end']}"
            data.append([
                _sif_cell(r, head_style),
                Paragraph(folio_text, folio_style),
                _escape_in_cbox(r.get('fecha_ins_display', _NA), cell_style),
                _escape_in_cbox(r.get('fecha_des_display', _NA), cell_style),
                _name_code_cell(r.get('especie_display', _NA), cell_style),
                _name_code_cell(r.get('mercado_display', _NA), cell_style),
                f"({item['count']} folios)",
                Paragraph(escape(_get_error_desc(r)), cell_style)
            ])
            if r['kind'] == 'pair' and r['n_flags'] > 0:
                row_bg.append((row_idx, colors.HexColor('#FDE2E2')))
            elif r['kind'] != 'pair':
                row_bg.append((row_idx, colors.HexColor('#FFF3D6')))
            row_idx += 1

    col_widths = [18 * mm, 32 * mm, 22 * mm, 22 * mm, 36 * mm, 36 * mm, 16 * mm, 80 * mm]
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#DDE3F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]
    for idx, bg in row_bg:
        style_cmds.append(('BACKGROUND', (0, idx), (-1, idx), bg))
    tbl.setStyle(TableStyle(style_cmds))
    return tbl


def _det_table(det_rows, folio_style, cell_style, head_style):
    """Tabla de folios anulados (DET) para una planta."""
    header = [
        Paragraph(t, head_style) for t in
        ['Correlativo', 'Planta', 'Cant.', 'Folios Anulados', 'Folios con Insp.', 'Folios sin Insp.']
    ]
    data = [header]
    for r in det_rows:
        folios_list = r.get('folios', [])
        folios_str = ', '.join(folios_list) if folios_list else '—'

        with_ins_list = r.get('folios_with_ins', [])
        with_ins_str = ', '.join(with_ins_list) if with_ins_list else '—'

        not_counted_list = r.get('not_counted', [])
        not_counted_str = ', '.join(not_counted_list) if not_counted_list else '—'

        data.append([
            r.get('correlativo', '—'),
            _name_code_cell(r.get('planta_display', '—'), cell_style),
            str(r.get('folio_count', 0)),
            Paragraph(f"{escape(folios_str)}", folio_style),
            Paragraph(f"<em>{escape(with_ins_str)}</em>", folio_style) if with_ins_str != '—' else '—',
            Paragraph(f"<em>{escape(not_counted_str)}</em>", folio_style) if not_counted_str != '—' else '—',
        ])

    col_widths = [25 * mm, 30 * mm, 12 * mm, 65 * mm, 60 * mm, 60 * mm]
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#FFF3D6')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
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

    display_rows = rep_rows[:10]
    for r in display_rows:
        data.append([
            r.get('file_name', '—'),
            r.get('marca', '—'),
            r.get('solicitud', '—'),
            Paragraph(f"{escape(r.get('folio_pallet', '—'))}", folio_style),
            r.get('cajas', 0),
            _name_code_cell(r.get('especie', '—'), cell_style),
        ])

    if len(rep_rows) > 10:
        data.append([
            f"(... {len(rep_rows) - 10} filas más omitidas, ver resumen abajo)",
            '', '', '', '', ''
        ])

    col_widths = [30 * mm, 20 * mm, 25 * mm, 40 * mm, 20 * mm, 60 * mm]
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E8F0E8')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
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
            Paragraph(f"{escape(r.get('folio_pallet', '—'))}", folio_style),
            r.get('cajas', 0),
            _name_code_cell(r.get('especie', '—'), cell_style),
            _name_code_cell(r.get('pais', '—'), cell_style),
        ])

    col_widths = [35 * mm, 45 * mm, 25 * mm, 65 * mm, 65 * mm]
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E0E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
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

    summary_data = [
        ['Operación', 'Cajas', 'Tipo'],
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
