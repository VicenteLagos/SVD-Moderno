/**
 * Limpiar - Funcionalidad para eliminar folios coincidentes
 * Elimina folios que tienen coincidencia entre inspecciones (.INS) y despachos (.DES),
 * junto con sus archivos de repaletizaciones (.REP) y anulaciones (.DET) asociados.
 *
 * Incluye barra de progreso real durante el análisis y barra simulada durante la eliminación.
 * Al terminar la limpieza, cierra el modal y recarga la página.
 */

(function () {
    'use strict';

    // Estado del modal
    const limpiarState = {
        matchedFolios: new Set(),
        insFiles: {},  // folio -> {filename, path, planta}
        desFiles: {},
        repFiles: {},
        detFiles: {}
    };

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
        setAnalyzeProgress(0, 1, 'Cargando lista de archivos…');

        try {
            // 1. Obtener la lista de archivos por tipo
            const filesResponse = await fetch('/api/files');
            const filesData = await filesResponse.json();

            const insFiles = filesData.ins || [];
            const desFiles = filesData.des || [];
            const repFiles = filesData.rep || [];
            const detFiles = filesData.det || [];

            const totalFiles = insFiles.length + desFiles.length + repFiles.length + detFiles.length;

            if (totalFiles === 0) {
                setAnalyzeProgress(0, 1, 'No hay archivos cargados.');
                summaryDiv.innerHTML =
                    '<div class="alert alert-info mb-0"><i class="bi bi-info-circle me-1"></i>No hay archivos para analizar.</div>';
                summaryDiv.style.display = 'block';
                infoDiv.style.display = 'none';
                return;
            }

            let processed = 0;
            function tick() {
                processed++;
                setAnalyzeProgress(processed, totalFiles,
                    'Analizando ' + processed + ' de ' + totalFiles + ' archivos…');
            }

            // 2. Reiniciar estado
            limpiarState.insFiles = {};
            limpiarState.desFiles = {};
            limpiarState.repFiles = {};
            limpiarState.detFiles = {};

            const insFolios = new Set();
            const desFolios = new Set();
            const repFolios = new Set();
            const detFolios = new Set();

            // 3. Procesar INS
            for (const insFile of insFiles) {
                try {
                    const res = await fetch('/api/ins/' + encodeURIComponent(insFile.path));
                    const data = await res.json();
                    const pallets = (data.data && data.data.pallets) || [];
                    for (const p of pallets) {
                        if (p.folio_pallet) {
                            insFolios.add(p.folio_pallet);
                            limpiarState.insFiles[p.folio_pallet] = {
                                filename: insFile.name, path: insFile.path, planta: insFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo INS:', insFile.name, e);
                }
                tick();
            }

            // 4. Procesar DES
            for (const desFile of desFiles) {
                try {
                    const res = await fetch('/api/des/' + encodeURIComponent(desFile.path));
                    const data = await res.json();
                    const pallets = (data.data && data.data.pallets) || [];
                    for (const p of pallets) {
                        if (p.folio_pallet) {
                            desFolios.add(p.folio_pallet);
                            limpiarState.desFiles[p.folio_pallet] = {
                                filename: desFile.name, path: desFile.path, planta: desFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo DES:', desFile.name, e);
                }
                tick();
            }

            // 5. Procesar REP
            for (const repFile of repFiles) {
                try {
                    const res = await fetch('/api/rep/' + encodeURIComponent(repFile.path));
                    const data = await res.json();
                    const entries = (data.data && data.data.entries) || [];
                    for (const e of entries) {
                        if (e.folio_pallet) {
                            repFolios.add(e.folio_pallet);
                            limpiarState.repFiles[e.folio_pallet] = {
                                filename: repFile.name, path: repFile.path, planta: repFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo REP:', repFile.name, e);
                }
                tick();
            }

            // 6. Procesar DET
            for (const detFile of detFiles) {
                try {
                    const res = await fetch('/api/det/' + encodeURIComponent(detFile.path));
                    const data = await res.json();
                    const foliosArr = (data.data && data.data.folios) || [];
                    for (const folio of foliosArr) {
                        if (folio) {
                            detFolios.add(folio);
                            limpiarState.detFiles[folio] = {
                                filename: detFile.name, path: detFile.path, planta: detFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo DET:', detFile.name, e);
                }
                tick();
            }

            // 7. Buscar folios coincidentes (INS ∩ DES)
            limpiarState.matchedFolios = new Set(
                [...insFolios].filter(function (f) { return desFolios.has(f); })
            );

            setAnalyzeProgress(totalFiles, totalFiles, 'Análisis completado.');

            // 8. Construir resumen
            let summaryHtml =
                '<div class="alert alert-info mb-3"><i class="bi bi-info-circle me-2"></i>' +
                '<strong>Folios a eliminar:</strong></div>';
            summaryHtml += '<ul class="mb-3" style="font-size:0.9rem;">';

            const insToDelete = new Set();
            const desToDelete = new Set();
            const repToDelete = new Set();
            const detToDelete = new Set();

            for (const folio of limpiarState.matchedFolios) {
                if (limpiarState.insFiles[folio]) insToDelete.add(limpiarState.insFiles[folio].path);
                if (limpiarState.desFiles[folio]) desToDelete.add(limpiarState.desFiles[folio].path);
                if (limpiarState.repFiles[folio]) repToDelete.add(limpiarState.repFiles[folio].path);
                if (limpiarState.detFiles[folio])  detToDelete.add(limpiarState.detFiles[folio].path);
            }

            if (insToDelete.size) summaryHtml += '<li><strong>INS</strong>: ' + insToDelete.size + ' archivo(s)</li>';
            if (desToDelete.size) summaryHtml += '<li><strong>DES</strong>: ' + desToDelete.size + ' archivo(s)</li>';
            if (repToDelete.size) summaryHtml += '<li><strong>REP</strong>: ' + repToDelete.size + ' archivo(s)</li>';
            if (detToDelete.size) summaryHtml += '<li><strong>DET</strong>: ' + detToDelete.size + ' archivo(s)</li>';
            summaryHtml += '</ul>';

            if (limpiarState.matchedFolios.size === 0) {
                summaryHtml += '<div class="alert alert-success mb-0">' +
                    '<i class="bi bi-check-circle me-1"></i>No hay folios coincidentes que eliminar. ' +
                    'Todo está limpio.</div>';
            } else {
                summaryHtml +=
                    '<div class="alert alert-warning mb-0"><i class="bi bi-exclamation-triangle me-1"></i>' +
                    'Se eliminarán <strong>' + (insToDelete.size + desToDelete.size + repToDelete.size + detToDelete.size) +
                    '</strong> archivo(s) asociados a <strong>' + limpiarState.matchedFolios.size +
                    '</strong> folio(s) coincidente(s).</div>';
            }

            // 9. Mostrar resumen, ocultar barra de progreso
            summaryDiv.innerHTML = summaryHtml;
            summaryDiv.style.display = 'block';
            infoDiv.style.display = 'none';

            if (limpiarState.matchedFolios.size > 0) {
                confirmBtn.style.display = 'inline-block';
            }

        } catch (error) {
            console.error('Error analizando folios:', error);
            infoDiv.innerHTML =
                '<div class="alert alert-danger">' +
                '<i class="bi bi-exclamation-triangle me-1"></i>' +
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
                    '<i class="bi bi-check-circle me-2"></i>' +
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
                    '<i class="bi bi-exclamation-triangle me-2"></i>' +
                    '<strong>Error:</strong> ' + (result.error || 'Error desconocido') +
                    '</div>' +
                    '<div class="d-flex gap-2">' +
                    '<button type="button" class="btn btn-sm btn-outline-danger" onclick="confirmClean()">' +
                    '<i class="bi bi-arrow-counterclockwise me-1"></i>Reintentar</button>' +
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
                '<i class="bi bi-exclamation-triangle me-2"></i>' +
                '<strong>Error de red:</strong> ' + (error.message || 'No se pudo conectar al servidor') +
                '</div>' +
                '<div class="d-flex gap-2">' +
                '<button type="button" class="btn btn-sm btn-outline-danger" onclick="confirmClean()">' +
                '<i class="bi bi-arrow-counterclockwise me-1"></i>Reintentar</button>' +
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
