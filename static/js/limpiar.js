/**
 * Limpiar - Funcionalidad para eliminar folios coincidentes
 * Elimina folios que tienen coincidencia entre inspecciones (.INS) y despachos (.DES),
 * junto con sus archivos de repaletizaciones (.REP) y anulaciones (.DET) asociados.
 */

(function () {
    'use strict';

    // Estado del modal
    const limpiarState = {
        matchedFolios: new Set(),
        insFiles: {},  // folio -> {filename, path, planta}
        desFiles: {},  // folio -> {filename, path, planta}
        repFiles: {},  // folio -> {filename, path, planta}
        detFiles: {}   // folio -> {filename, path, planta}
    };

    // Inicializar cuando el DOM esté listo
    document.addEventListener('DOMContentLoaded', function () {
        // No hacer nada hasta que el usuario abra el modal
    });

    /**
     * Carga y analiza los datos para identificar folios coincidentes
     */
    async function loadMatchedFolios() {
        const infoDiv = document.getElementById('limpiar-info');
        const confirmBtn = document.getElementById('limpiar-confirm-btn');
        const summaryDiv = document.getElementById('limpiar-summary');

        infoDiv.style.display = 'block';
        summaryDiv.style.display = 'none';
        confirmBtn.style.display = 'none';

        try {
            // Obtener datos de verificación para mostrar resumen
            const response = await fetch('/api/verify/pairs');
            const data = await response.json();

            // Extraer folios coincidentes de los pares
            limpiarState.matchedFolios.clear();
            
            // También necesitamos cargar los archivos para saber qué borrar
            limpiarState.insFiles = {};
            limpiarState.desFiles = {};
            limpiarState.repFiles = {};
            limpiarState.detFiles = {};

            // Obtener lista de archivos
            const filesResponse = await fetch('/api/files');
            const filesData = await filesResponse.json();

            // Mapear archivos por folio
            // Necesitamos leer cada archivo para extraer los folios
            const insFolios = new Set();
            const desFolios = new Set();
            const repFolios = new Set();
            const detFolios = new Set();

            // Procesar inspecciones - usar .pallets o .data.pallets
            for (const insFile of filesData.ins || []) {
                try {
                    const insRes = await fetch(`/api/ins/${encodeURIComponent(insFile.path)}`);
                    const insData = await insRes.json();
                    const pallets = (insData.data && insData.data.pallets) || insData.data?.pallets || [];
                    for (const pallet of pallets) {
                        if (pallet.folio_pallet) {
                            insFolios.add(pallet.folio_pallet);
                            limpiarState.insFiles[pallet.folio_pallet] = {
                                filename: insFile.name,
                                path: insFile.path,
                                planta: insFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo INS:', insFile.name, e);
                }
            }

            // Procesar despachos
            for (const desFile of filesData.des || []) {
                try {
                    const desRes = await fetch(`/api/des/${encodeURIComponent(desFile.path)}`);
                    const desData = await desRes.json();
                    const pallets = (desData.data && desData.data.pallets) || desData.data?.pallets || [];
                    for (const pallet of pallets) {
                        if (pallet.folio_pallet) {
                            desFolios.add(pallet.folio_pallet);
                            limpiarState.desFiles[pallet.folio_pallet] = {
                                filename: desFile.name,
                                path: desFile.path,
                                planta: desFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo DES:', desFile.name, e);
                }
            }

            // Procesar repaletizaciones
            for (const repFile of filesData.rep || []) {
                try {
                    const repRes = await fetch(`/api/rep/${encodeURIComponent(repFile.path)}`);
                    const repData = await repRes.json();
                    const entries = (repData.data && repData.data.entries) || repData.data?.entries || [];
                    for (const entry of entries) {
                        if (entry.folio_pallet) {
                            repFolios.add(entry.folio_pallet);
                            limpiarState.repFiles[entry.folio_pallet] = {
                                filename: repFile.name,
                                path: repFile.path,
                                planta: repFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo REP:', repFile.name, e);
                }
            }

            // Procesar anulaciones (DET) - folios vienen en data.folios como array de strings
            for (const detFile of filesData.det || []) {
                try {
                    const detRes = await fetch(`/api/det/${encodeURIComponent(detFile.path)}`);
                    const detData = await detRes.json();
                    const foliosArray = (detData.data && detData.data.folios) || detData.data?.folios || [];
                    for (const folio of foliosArray) {
                        if (folio) {
                            detFolios.add(folio);
                            limpiarState.detFiles[folio] = {
                                filename: detFile.name,
                                path: detFile.path,
                                planta: detFile.planta
                            };
                        }
                    }
                } catch (e) {
                    console.warn('Error leyendo DET:', detFile.name, e);
                }
            }

            // Encontrar folios coincidentes (INS + DES)
            limpiarState.matchedFolios = new Set([...insFolios].filter(f => desFolios.has(f)));

            // Construir resumen
            let summaryHtml = '<div class="alert alert-info mb-3"><i class="bi bi-info-circle me-2"></i>Folios a eliminar:</div>';
            summaryHtml += '<ul class="mb-3" style="font-size: 0.9rem;">';

            // Agrupar por archivo
            const insToDelete = new Set();
            const desToDelete = new Set();
            const repToDelete = new Set();
            const detToDelete = new Set();

            for (const folio of limpiarState.matchedFolios) {
                if (limpiarState.insFiles[folio]) insToDelete.add(limpiarState.insFiles[folio].path);
                if (limpiarState.desFiles[folio]) desToDelete.add(limpiarState.desFiles[folio].path);
                if (limpiarState.repFiles[folio]) repToDelete.add(limpiarState.repFiles[folio].path);
                if (limpiarState.detFiles[folio]) detToDelete.add(limpiarState.detFiles[folio].path);
            }

            if (insToDelete.size > 0) {
                summaryHtml += `<li><strong>INS</strong>: ${insToDelete.size} archivo(s)</li>`;
            }
            if (desToDelete.size > 0) {
                summaryHtml += `<li><strong>DES</strong>: ${desToDelete.size} archivo(s)</li>`;
            }
            if (repToDelete.size > 0) {
                summaryHtml += `<li><strong>REP</strong>: ${repToDelete.size} archivo(s)</li>`;
            }
            if (detToDelete.size > 0) {
                summaryHtml += `<li><strong>DET</strong>: ${detToDelete.size} archivo(s)</li>`;
            }

            summaryHtml += '</ul>';
            summaryHtml += '<div class="alert alert-warning mb-0"><i class="bi bi-exclamation-triangle me-1"></i>';
            summaryHtml += 'Esto no afecta: despachos (.DES) y repaletizaciones (.REP) que no tengan inspección previa.';
            summaryHtml += '</div>';

            summaryDiv.innerHTML = summaryHtml;
            summaryDiv.style.display = 'block';
            infoDiv.style.display = 'none';

            // Mostrar botón de confirmar si hay folios para borrar
            if (limpiarState.matchedFolios.size > 0) {
                confirmBtn.style.display = 'inline-block';
            } else {
                confirmBtn.style.display = 'none';
                summaryDiv.innerHTML += '<div class="mt-2 text-muted">No hay folios coincidentes para limpiar.</div>';
            }

        } catch (error) {
            console.error('Error analizando folios:', error);
            infoDiv.innerHTML = '<div class="alert alert-danger"><i class="bi bi-exclamation-triangle me-1"></i>Error al analizar los archivos. Por favor, intenta de nuevo.</div>';
        }
    }

    /**
     * Confirma y ejecuta la eliminación de los folios coincidentes
     */
    async function confirmClean() {
        const confirmBtn = document.getElementById('limpiar-confirm-btn');
        const summaryDiv = document.getElementById('limpiar-summary');

        // Desactivar botón y mostrar progreso
        confirmBtn.disabled = true;
        confirmBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span> Eliminando...';

        try {
            const response = await fetch('/api/limpiar/coincidencias', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                }
            });

            const result = await response.json();

            if (response.ok) {
                // Mostrar resultado exitoso
                summaryDiv.innerHTML = `
                    <div class="alert alert-success mb-3">
                        <i class="bi bi-check-circle me-2"></i>
                        <strong>Limpieza completada!</strong>
                    </div>
                    <div class="mb-2"><strong>INS eliminados:</strong> ${result.ins_removed}</div>
                    <div class="mb-2"><strong>DES eliminados:</strong> ${result.des_removed}</div>
                    <div class="mb-2"><strong>REP eliminados:</strong> ${result.rep_removed}</div>
                    <div class="mb-2"><strong>DET eliminados:</strong> ${result.det_removed}</div>
                    <div class="mt-3">
                        <button type="button" class="btn btn-sm btn-outline-primary" data-bs-dismiss="modal">Cerrar</button>
                    </div>
                `;
                
                // Limpiar el estado
                limpiarState.matchedFolios.clear();
                limpiarState.insFiles = {};
                limpiarState.desFiles = {};
                limpiarState.repFiles = {};
                limpiarState.detFiles = {};
            } else {
                // Mostrar error
                summaryDiv.innerHTML = `
                    <div class="alert alert-danger mb-3">
                        <i class="bi bi-exclamation-triangle me-2"></i>
                        <strong>Error:</strong> ${result.error || 'Error desconocido'}
                    </div>
                    <button type="button" class="btn btn-sm btn-secondary" data-bs-dismiss="modal">Cerrar</button>
                `;
            }
        } catch (error) {
            console.error('Error en limpieza:', error);
            summaryDiv.innerHTML = `
                <div class="alert alert-danger mb-3">
                    <i class="bi bi-exclamation-triangle me-2"></i>
                    <strong>Error:</strong> ${error.message}
                </div>
                <button type="button" class="btn btn-sm btn-secondary" data-bs-dismiss="modal">Cerrar</button>
            `;
        } finally {
            confirmBtn.disabled = false;
        }
    }

    // Exponer funciones globalmente para uso en los botones del modal
    window.loadMatchedFolios = loadMatchedFolios;
    window.confirmClean = confirmClean;

})();