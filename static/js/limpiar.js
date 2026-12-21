/**
 * Limpiar - Funcionalidad para eliminar folios coincidentes
 * Elimina folios que tienen coincidencia entre inspecciones (.INS) y despachos (.DES),
 * junto con sus archivos de repaletizaciones (.REP) y anulaciones (.DET) asociados.
 *
 * El análisis es server-side y usa caché incremental (solo re-lee archivos nuevos o
 * modificados); la eliminación muestra una barra simulada mientras el servidor opera.
 * Al terminar la limpieza, cierra el modal y recarga la página.
 */

(function () {
    'use strict';

    /* ----------------------------------------------------------------
     *  Utilidades de progreso
     * ---------------------------------------------------------------- */

    /**
     * Actualiza la barra de progreso de análisis.
     * @param {number} processed  Archivos ya procesados
     * @param {number} total      Total de archivos
     * @param {string} [label]    Texto a mostrar
     */
    function setAnalyzeProgress(processed, total, label) {
        const bar = document.getElementById('limpiar-analyze-progress');
        const labelEl = document.getElementById('limpiar-analyze-label');
        if (!bar) return;
        const pct = total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 0;
        bar.style.width = pct + '%';
        bar.setAttribute('aria-valuenow', String(pct));
        bar.textContent = pct + '%';
        if (labelEl && label) labelEl.textContent = label;
    }

    /**
     * Arranca la barra de progreso simulada para la eliminación.
     * El progreso avanza suavemente hasta el 90 % mientras se espera la respuesta
     * del servidor; al llamar a `finish()` salta al 100 %.
     * @returns {function}  Llamar a finish() para forzar 100 %
     */
    function startDeleteProgress() {
        const bar = document.getElementById('limpiar-delete-progress-bar');
        const labelEl = document.getElementById('limpiar-delete-label');
        const container = document.getElementById('limpiar-delete-progress');
        if (!bar) return function () {};

        container.style.display = 'block';
        let pct = 0;

        const timer = setInterval(function () {
            // Avanza con velocidad decreciente: 0→50 rápido, 50→80 medio, 80→90 lento
            const step = pct < 50 ? 4 : pct < 80 ? 2 : 0.8;
            pct = Math.min(90, pct + step);
            const rounded = Math.round(pct);
            bar.style.width = rounded + '%';
            bar.setAttribute('aria-valuenow', String(rounded));
            bar.textContent = rounded + '%';
            if (labelEl) labelEl.textContent = 'Eliminando archivos… ' + rounded + '%';
        }, 100);

        return function finish() {
            clearInterval(timer);
            bar.style.width = '100%';
            bar.setAttribute('aria-valuenow', '100');
            bar.textContent = '100%';
            if (labelEl) labelEl.textContent = 'Eliminando archivos… 100%';
        };
    }

    /**
     * Oculta la barra de progreso de eliminación.
     */
    function hideDeleteProgress() {
        const container = document.getElementById('limpiar-delete-progress');
        if (container) container.style.display = 'none';
        // Reiniciar barra para próxima vez
        const bar = document.getElementById('limpiar-delete-progress-bar');
        if (bar) {
            bar.style.width = '0%';
            bar.setAttribute('aria-valuenow', '0');
            bar.textContent = '0%';
        }
        const labelEl = document.getElementById('limpiar-delete-label');
        if (labelEl) labelEl.textContent = 'Eliminando archivos… 0%';
    }

    /* ----------------------------------------------------------------
     *  Análisis de folios coincidentes
     * ---------------------------------------------------------------- */

    async function loadMatchedFolios() {
        const infoDiv = document.getElementById('limpiar-info');
        const confirmBtn = document.getElementById('limpiar-confirm-btn');
        const summaryDiv = document.getElementById('limpiar-summary');

        // Mostrar barra de progreso, ocultar lo demás
        infoDiv.style.display = 'block';
        summaryDiv.style.display = 'none';
        confirmBtn.style.display = 'none';
        setAnalyzeProgress(0, 1, 'Analizando folios (caché incremental)…');

        try {
            // El servidor solo parsea archivos nuevos o modificados; el resto
            // lo toma de la caché persistente (GET /api/limpiar/analizar).
            const res = await fetch('/api/limpiar/analizar');
            const data = await res.json();
            if (!res.ok) throw new Error((data && data.error) || 'Error al analizar');

            const cand = data.candidates || {};
            const nIns = (cand.ins || []).length;
            const nDes = (cand.des || []).length;
            const nRep = (cand.rep || []).length;
            const nDet = (cand.det || []).length;
            const totalDel = nIns + nDes + nRep + nDet;
            const c = data.cache || {};

            setAnalyzeProgress(1, 1, 'Análisis completado.');

            let summaryHtml =
                '<div class="alert alert-info mb-3"><i class="ri ri-information-line me-2"></i>' +
                '<strong>Folios a eliminar:</strong></div>';
            summaryHtml += '<ul class="mb-3" style="font-size:0.9rem;">';
            if (nIns) summaryHtml += '<li><strong>INS</strong>: ' + nIns + ' archivo(s)</li>';
            if (nDes) summaryHtml += '<li><strong>DES</strong>: ' + nDes + ' archivo(s)</li>';
            if (nRep) summaryHtml += '<li><strong>REP</strong>: ' + nRep + ' archivo(s)</li>';
            if (nDet) summaryHtml += '<li><strong>DET</strong>: ' + nDet + ' archivo(s)</li>';
            summaryHtml += '</ul>';

            // Línea de estadísticas de caché
            if (c.total_files != null) {
                summaryHtml +=
                    '<div class="text-muted small mb-3"><i class="ri ri-speed-line me-1"></i>Caché: ' +
                    c.cached + ' de ' + c.total_files + ' archivos sin cambios · ' +
                    c.reparsed + ' analizados · ' + (c.elapsed_ms || 0) + ' ms</div>';
            }

            if ((data.matched_count || 0) === 0) {
                summaryHtml +=
                    '<div class="alert alert-success mb-0">' +
                    '<i class="ri ri-checkbox-circle-line me-1"></i>No hay folios coincidentes que eliminar. ' +
                    'Todo está limpio.</div>';
            } else {
                summaryHtml +=
                    '<div class="alert alert-warning mb-0"><i class="ri ri-alert-line me-1"></i>' +
                    'Se eliminarán <strong>' + totalDel +
                    '</strong> archivo(s) asociados a <strong>' + (data.matched_count || 0) +
                    '</strong> folio(s) coincidente(s).</div>';
            }

            // Mostrar resumen, ocultar barra de progreso
            summaryDiv.innerHTML = summaryHtml;
            summaryDiv.style.display = 'block';
            infoDiv.style.display = 'none';

            if ((data.matched_count || 0) > 0) {
                confirmBtn.style.display = 'inline-block';
            }

        } catch (error) {
            console.error('Error analizando folios:', error);
            infoDiv.innerHTML =
                '<div class="alert alert-danger">' +
                '<i class="ri ri-alert-line me-1"></i>' +
                'Error al analizar los archivos. Por favor, intenta de nuevo.</div>';
            infoDiv.style.display = 'block';
        }
    }

    /* ----------------------------------------------------------------
     *  Ejecutar limpieza
     * ---------------------------------------------------------------- */

    async function confirmClean() {
        const confirmBtn = document.getElementById('limpiar-confirm-btn');
        const summaryDiv = document.getElementById('limpiar-summary');

        // Ocultar resumen y confirmar, mostrar barra de eliminación
        confirmBtn.style.display = 'none';
        summaryDiv.style.display = 'none';
        hideDeleteProgress();  // asegurar estado limpio antes de arrancar

        const finishProgress = startDeleteProgress();

        try {
            const response = await fetch('/api/limpiar/coincidencias', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            });

            finishProgress();  // 100 %
            const result = await response.json();

            if (response.ok) {
                // Mostrar resumen de eliminación
                const totalRemoved = (result.ins_removed || 0) + (result.des_removed || 0) + 
                                      (result.rep_removed || 0) + (result.det_removed || 0);
                summaryDiv.innerHTML =
                    '<div class="alert alert-success mb-3">' +
                    '<i class="ri ri-checkbox-circle-line me-2"></i>' +
                    '<strong>¡Limpieza completada!</strong> ' +
                    (result.message || '') +
                    '</div>' +
                    '<div class="text-muted small mb-0">' +
                    (result.ins_removed ? 'INS: ' + result.ins_removed + ' archivo(s) eliminado(s)<br>' : '') +
                    (result.des_removed ? 'DES: ' + result.des_removed + ' archivo(s) eliminado(s)<br>' : '') +
                    (result.rep_removed ? 'REP: ' + result.rep_removed + ' archivo(s) eliminado(s)<br>' : '') +
                    (result.det_removed ? 'DET: ' + result.det_removed + ' archivo(s) eliminado(s)' : '') +
                    '</div>';
                summaryDiv.style.display = 'block';

                // Pequeña pausa para que el usuario vea el mensaje
                await new Promise(function (r) { setTimeout(r, 1500); });
                // Cerrar modal y recargar la página para reflejar los cambios
                const modalEl = document.getElementById('limpiar-modal');
                if (typeof bootstrap !== 'undefined' && modalEl) {
                    bootstrap.Modal.getOrCreateInstance(modalEl).hide();
                }
                setTimeout(function () { location.reload(); }, 400);
            } else {
                // Error: mostrar mensaje y reactivar botón
                hideDeleteProgress();
                summaryDiv.innerHTML =
                    '<div class="alert alert-danger mb-3">' +
                    '<i class="ri ri-alert-line me-2"></i>' +
                    '<strong>Error:</strong> ' + (result.error || 'Error desconocido') +
                    '</div>' +
                    '<div class="d-flex gap-2">' +
                    '<button type="button" class="btn btn-sm btn-outline-danger" onclick="confirmClean()">' +
                    '<i class="ri ri-refresh-line me-1"></i>Reintentar</button>' +
                    '<button type="button" class="btn btn-sm btn-secondary" data-bs-dismiss="modal">Cerrar</button>' +
                    '</div>';
                summaryDiv.style.display = 'block';
            }

        } catch (error) {
            console.error('Error en limpieza:', error);
            finishProgress();
            hideDeleteProgress();
            summaryDiv.innerHTML =
                '<div class="alert alert-danger mb-3">' +
                '<i class="ri ri-alert-line me-2"></i>' +
                '<strong>Error de red:</strong> ' + (error.message || 'No se pudo conectar al servidor') +
                '</div>' +
                '<div class="d-flex gap-2">' +
                '<button type="button" class="btn btn-sm btn-outline-danger" onclick="confirmClean()">' +
                '<i class="ri ri-refresh-line me-1"></i>Reintentar</button>' +
                '<button type="button" class="btn btn-sm btn-secondary" data-bs-dismiss="modal">Cerrar</button>' +
                '</div>';
            summaryDiv.style.display = 'block';
        }
    }

    // Exponer funciones globalmente para uso en los botones del modal
    window.loadMatchedFolios = loadMatchedFolios;
    window.confirmClean = confirmClean;
    window.hideDeleteProgress = hideDeleteProgress;

    // Limpiar estado cuando se cierra el modal manualmente
    document.addEventListener('DOMContentLoaded', function () {
        var limpiarModal = document.getElementById('limpiar-modal');
        if (limpiarModal) {
            limpiarModal.addEventListener('hide.bs.modal', function () {
                // Reiniciar barra de progreso y estado
                hideDeleteProgress();
                document.getElementById('limpiar-analyze-progress').style.width = '0%';
                document.getElementById('limpiar-analyze-progress').setAttribute('aria-valuenow', '0');
                document.getElementById('limpiar-analyze-progress').textContent = '0%';
            });
        }
    });

})();
