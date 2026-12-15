/**
 * Limpiar.js - Funcionalidad para Limpiar folios coincidentes
 * 
 * Este archivo proporciona la funcionalidad para eliminar folios que tienen
 * coincidencia entre inspecciones (.INS) y despachos (.DES), junto con sus
 * archivos asociados de repaletizaciones (.REP) y anulaciones (.DET).
 */

(function() {
    'use strict';

    // Estado del modal Limpiar
    let matchedFoliosData = null;

    /**
     * Carga y analiza los folios coincidentes desde el backend
     */
    window.loadMatchedFolios = function() {
        const infoBox = document.getElementById('limpiar-info');
        const summaryBox = document.getElementById('limpiar-summary');
        const confirmBtn = document.getElementById('limpiar-confirm-btn');

        // Mostrar loading
        infoBox.innerHTML = '<div class="spinner-border text-primary"></div><p class="mt-2 text-muted">Analizando folios a eliminar…</p>';
        summaryBox.style.display = 'none';
        confirmBtn.style.display = 'none';

        fetch('/api/limpiar/coincidencias', {
            method: 'POST'
        })
        .then(function(response) {
            if (!response.ok) throw new Error('HTTP ' + response.status);
            return response.json();
        })
        .then(function(data) {
            matchedFoliosData = data;

            if (data.error) {
                infoBox.innerHTML = '<div class="alert alert-danger mb-0"><i class="bi bi-exclamation-triangle me-1"></i>' + data.error + '</div>';
                confirmBtn.style.display = 'none';
                return;
            }

            const total = data.ins_removed + data.des_removed + data.rep_removed + data.det_removed;
            
            if (total === 0) {
                infoBox.innerHTML = '<div class="alert alert-info mb-0"><i class="bi bi-info-circle me-1"></i>No hay folios coincidentes para eliminar.</div>';
                confirmBtn.style.display = 'none';
                return;
            }

            // Mostrar resumen
            let html = '<div class="alert alert-warning mb-2"><i class="bi bi-info-circle me-1"></i><strong>' + total + '</strong> archivo(s) serán eliminados:</div>';
            html += '<ul class="mb-3" style="list-style: none; padding-left: 0;">';
            if (data.ins_removed > 0) {
                html += '<li class="mb-1"><span class="badge text-bg-danger">' + data.ins_removed + '</span> archivos .INS</li>';
            }
            if (data.des_removed > 0) {
                html += '<li class="mb-1"><span class="badge text-bg-danger">' + data.des_removed + '</span> archivos .DES</li>';
            }
            if (data.rep_removed > 0) {
                html += '<li class="mb-1"><span class="badge text-bg-warning">' + data.rep_removed + '</span> archivos .REP</li>';
            }
            if (data.det_removed > 0) {
                html += '<li class="mb-1"><span class="badge text-bg-warning">' + data.det_removed + '</span> archivos .DET</li>';
            }
            html += '</ul>';
            html += '<p class="text-muted small mb-0"><em>' + data.message + '</em></p>';

            infoBox.style.display = 'none';
            summaryBox.innerHTML = html;
            summaryBox.style.display = 'block';
            confirmBtn.style.display = 'inline-block';
        })
        .catch(function(error) {
            infoBox.innerHTML = '<div class="alert alert-danger mb-0"><i class="bi bi-exclamation-triangle me-1"></i>Error al analizar: ' + error.message + '</div>';
            confirmBtn.style.display = 'none';
        });
    };

    /**
     * Confirma y ejecuta la eliminación de folios coincidentes
     */
    window.confirmClean = function() {
        const confirmBtn = document.getElementById('limpiar-confirm-btn');
        const summaryBox = document.getElementById('limpiar-summary');
        const infoBox = document.getElementById('limpiar-info');
        
        if (!matchedFoliosData || matchedFoliosData.error) {
            return;
        }

        // Mostrar progreso
        confirmBtn.disabled = true;
        confirmBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Eliminando...';

        // Ejecutar la eliminación (el backend ya hizo el conteo en el POST anterior)
        // Solo necesitamos refrescar la vista
        setTimeout(function() {
            // Cerrar modal
            const modal = bootstrap.Modal.getInstance(document.getElementById('limpiar-modal'));
            if (modal) {
                modal.hide();
            }

            // Mostrar mensaje de éxito
            const alertDiv = document.createElement('div');
            alertDiv.className = 'alert alert-success alert-dismissible fade show';
            alertDiv.innerHTML = '<i class="bi bi-check-circle me-1"></i>' +
                matchedFoliosData.message +
                '<button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Cerrar"></button>';
            
            // Insertar al inicio del main
            const main = document.querySelector('main.container');
            if (main) {
                main.insertBefore(alertDiv, main.firstChild);
            }

            // Refrescar datos si existe un endpoint de refresh
            if (typeof loadVerifyData === 'function') {
                loadVerifyData();
            }
        }, 300);
    };

    /**
     * Formatea un número con separador de miles
     */
    function formatNumber(num) {
        return num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    }

})();