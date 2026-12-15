// SVD Modern App - Modern UI JavaScript
// ======================================

document.addEventListener('DOMContentLoaded', () => {
    // Menu Toggle (for mobile)
    const menuToggle = document.getElementById('menu-toggle');
    const sidebar = document.getElementById('sidebar');
    const sidebarOverlay = document.getElementById('sidebar-overlay');
    
    if (menuToggle && sidebar) {
        menuToggle.addEventListener('click', () => {
            sidebar.classList.toggle('show');
            if (sidebar.classList.contains('show')) {
                document.body.classList.add('sidebar-open');
            } else {
                document.body.classList.remove('sidebar-open');
            }
        });
    }
    
    if (sidebarOverlay) {
        sidebarOverlay.addEventListener('click', () => {
            sidebar.classList.remove('show');
            document.body.classList.remove('sidebar-open');
        });
    }
    
    // Theme Toggle
    const themeToggle = document.getElementById('theme-toggle');
    const themeIcon = document.getElementById('theme-icon');
    const body = document.body;
    
    // Load saved theme
    const savedTheme = localStorage.getItem('theme');
    if (savedTheme === 'dark') {
        body.classList.add('dark-mode');
        if (themeIcon) themeIcon.className = 'bi bi-sun';
    } else if (themeIcon) {
        themeIcon.className = 'bi bi-moon';
    }
    
    if (themeToggle) {
        themeToggle.addEventListener('click', () => {
            body.classList.toggle('dark-mode');
            const isDark = body.classList.contains('dark-mode');
            if (themeIcon) {
                themeIcon.className = isDark ? 'bi bi-sun' : 'bi bi-moon';
            }
            localStorage.setItem('theme', isDark ? 'dark' : 'light');
        });
    }
    
    // Dropzone functionality
    const dropzone = document.getElementById('dropzone');
    const fileInput = document.getElementById('file-input');
    const folderInput = document.getElementById('folder-input');
    const browseFiles = document.getElementById('browse-files');
    const browseFolder = document.getElementById('browse-folder');
    const uploadStatus = document.getElementById('upload-status');
    
    if (dropzone) {
        dropzone.addEventListener('dragover', (e) => {
            e.preventDefault();
            dropzone.style.borderColor = 'var(--accent)';
        });
        
        dropzone.addEventListener('dragleave', (e) => {
            e.preventDefault();
            dropzone.style.borderColor = '';
        });
        
        dropzone.addEventListener('drop', (e) => {
            e.preventDefault();
            const files = Array.from(e.dataTransfer.files);
            if (files.length > 0) {
                handleFiles(files);
            }
            dropzone.style.borderColor = '';
        });
    }
    
    if (browseFiles && fileInput) {
        browseFiles.addEventListener('click', () => fileInput.click());
    }
    
    if (browseFolder && folderInput) {
        browseFolder.addEventListener('click', () => folderInput.click());
    }
    
    if (fileInput) {
        fileInput.addEventListener('change', (e) => {
            handleFiles(e.target.files);
            e.target.value = '';
        });
    }
    
    if (folderInput) {
        folderInput.addEventListener('change', (e) => {
            const files = e.target.files;
            handleFiles(files);
            e.target.value = '';
        });
    }
    
    // Verify Modal
    const verifyBtn = document.getElementById('verify-btn');
    if (verifyBtn) {
        verifyBtn.addEventListener('click', () => {
            const modal = new bootstrap.Modal(document.getElementById('verify-modal'));
            modal.show();
            loadVerifyData();
        });
    }
    
    // Initial Data Load
    loadStats();
    loadFiles();
});

// Load statistics from API
function loadStats() {
    fetch('/api/status')
        .then(r => r.json())
        .then(data => {
            // Get counts by type
            const files = data.files || 0;
            document.getElementById('des-count').textContent = files;
            // Other counters can be populated from /api/files
        })
        .catch(err => console.error('Error loading stats:', err));
}

// Load files from API
function loadFiles() {
    fetch('/api/files')
        .then(r => r.json())
        .then(data => {
            renderFilesTable(data);
        })
        .catch(err => {
            console.error('Error loading files:', err);
            const tbody = document.getElementById('files-table-body');
            if (tbody) {
                tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-danger">Error al cargar archivos</td></tr>';
            }
        });
}

// Render files in the table
function renderFilesTable(data) {
    const tbody = document.getElementById('files-table-body');
    if (!tbody) return;
    
    const types = ['des', 'rep', 'ins', 'int', 'det', 'txt'];
    let totalFiles = 0;
    
    types.forEach(type => {
        if (data[type]) {
            data[type].forEach(file => {
                const row = document.createElement('tr');
                const statusBadge = getStatusBadge(file.status);
                const typeLabel = getTypeLabel(file.type || type);
                const date = file.uploaded_at ? formatDate(file.uploaded_at) : '-';
                
                row.innerHTML = `
                    <td>${escapeHtml(file.name)}</td>
                    <td><span class="badge bg-light text-dark">${typeLabel}</span></td>
                    <td>${escapeHtml(file.planta || '-')}</td>
                    <td>${statusBadge}</td>
                    <td>${date}</td>
                    <td class="text-end">
                        <button class="btn btn-sm btn-outline-primary" onclick="openFileDetail('${encodeURIComponent(file.path)}')" title="Ver detalle">
                            <i class="bi bi-eye"></i>
                        </button>
                        ${file.status === 'nuevo' ? '<button class="btn btn-sm btn-outline-success ms-1" onclick="markFileSeen(\'' + encodeURIComponent(file.path) + '\')" title="Marcar como visto"><i class="bi bi-check"></i></button>' : ''}
                    </td>
                `;
                tbody.appendChild(row);
                totalFiles++;
            });
        }
    });
    
    if (totalFiles === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4"><div class="empty-state"><i class="bi bi-inbox"></i><p class="mt-2 mb-0">No hay archivos recientes</p></div></td></tr>';
    }
}

// Get status badge HTML
function getStatusBadge(status) {
    if (status === 'nuevo') {
        return '<span class="badge bg-warning text-dark fw-bold">🆕 Nuevo</span>';
    }
    if (status === 'visto') {
        return '<span class="badge bg-success">✓ Visto</span>';
    }
    return '<span class="badge bg-secondary">' + escapeHtml(status) + '</span>';
}

// Get type label
function getTypeLabel(type) {
    const labels = {
        'des': 'DES',
        'rep': 'REP',
        'ins': 'INS',
        'int': 'INT',
        'det': 'DET',
        'txt': 'TXT'
    };
    return labels[type] || type.toUpperCase();
}

// Format date
function formatDate(isoString) {
    if (!isoString) return '-';
    try {
        const date = new Date(isoString);
        return date.toLocaleDateString('es-CL') + ' ' + date.toLocaleTimeString('es-CL', {hour: '2-digit', minute:'2-digit'});
    } catch (e) {
        return isoString;
    }
}

// Escape HTML
function escapeHtml(unsafe) {
    if (!unsafe) return '';
    return unsafe.toString()
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

// Handle file upload
function handleFiles(fileList) {
    if (!fileList || !fileList.length || fileList.length === 0) {
        const uploadStatus = document.getElementById('upload-status');
        if (uploadStatus) {
            showUploadStatus('warning', 0, uploadStatus, 'No se seleccionaron archivos');
        }
        return;
    }
    
    const uploadStatus = document.getElementById('upload-status');
    const formData = new FormData();
    
    // Convert FileList to Array if needed
    const files = Array.from ? Array.from(fileList) : (fileList instanceof Array ? fileList : Array.prototype.slice.call(fileList));
    
    files.forEach(file => {
        formData.append('files', file);
    });
    
    showUploadStatus('subiendo', files.length, uploadStatus);
    
    fetch('/api/upload/multiple', {
        method: 'POST',
        body: formData
    })
    .then(r => r.json())
    .then(data => {
        if (data.error) {
            showUploadStatus('error', 0, uploadStatus, data.error);
        } else {
            const uploaded = data.uploaded ? data.uploaded.length : 0;
            const errors = data.errors ? data.errors.length : 0;
            showUploadStatus('success', uploaded, uploadStatus, 
                data.message || (errors > 0 ? `${uploaded} subidos, ${errors} con errores` : `${uploaded} archivos procesados`));
            loadFiles();
            loadStats();
        }
    })
    .catch(err => {
        showUploadStatus('error', 0, uploadStatus, 'Error: ' + err.message);
    });
}

// Show upload status
function showUploadStatus(status, count, container, message) {
    if (!container) return;
    
    const statusClass = status === 'success' ? 'success' : status === 'error' ? 'danger' : status === 'warning' ? 'warning' : 'info';
    const iconClass = status === 'success' ? 'bi-check-circle text-success' : 
                      status === 'error' ? 'bi-exclamation-triangle text-danger' : 
                      status === 'warning' ? 'bi-exclamation-triangle text-warning' :
                      'bi-arrow-clockwise text-primary';
    
    container.innerHTML = `
        <div class="alert alert-${statusClass} d-flex align-items-center mb-3" role="alert">
            <i class="${iconClass} me-2"></i>
            <span>${message || (status === 'subiendo' ? `Subiendo ${count} archivos...` : message || '')}</span>
        </div>
    `;
    
    // Clear status after 5 seconds on success
    if (status === 'success' || status === 'warning') {
        setTimeout(() => {
            container.innerHTML = '';
        }, 3000);
    }
}

// Load verify data
function loadVerifyData() {
    const loading = document.getElementById('verify-loading');
    const content = document.getElementById('verify-content');
    
    if (!loading || !content) return;
    
    loading.style.display = 'block';
    content.style.display = 'none';
    
    fetch('/api/verify/pairs')
        .then(r => r.json())
        .then(data => {
            loading.style.display = 'none';
            content.style.display = 'block';
            renderVerifyData(data);
        })
        .catch(err => {
            loading.style.display = 'none';
            content.innerHTML = '<div class="alert alert-danger">Error al cargar datos de verificación: ' + err.message + '</div>';
        });
}

// Render verify data
function renderVerifyData(data) {
    const plants = data.plants || {};
    const totals = data.totals || {};
    const errors = data.errors || [];
    
    // Update stats
    document.getElementById('v-des-total').textContent = totals.des || 0;
    document.getElementById('v-ins-total').textContent = totals.ins || 0;
    document.getElementById('v-rep-total').textContent = totals.rep || 0;
    document.getElementById('v-int-total').textContent = totals.int || 0;
    document.getElementById('v-det-total').textContent = totals.det_files || 0;
    
    const pairsCount = data.pairs_count || 0;
    document.getElementById('v-pairs-count').textContent = pairsCount;
    document.getElementById('v-errors-count').textContent = errors.length;
    
    const plantCount = Object.keys(plants).length;
    document.getElementById('v-plant-count').textContent = plantCount;
    
    // Render results
    const resultsDiv = document.getElementById('verify-results');
    if (resultsDiv) {
        resultsDiv.innerHTML = Object.keys(plants).map(plantaCode => {
            const plant = plants[plantaCode];
            const fc = plant.file_count || {};
            
            return `
                <div class="card mb-3">
                    <div class="card-header bg-light d-flex justify-content-between align-items-center">
                        <strong>Planta ${escapeHtml(plantaCode)}</strong>
                        <span class="badge bg-secondary">${plant.pairs || 0} pares</span>
                    </div>
                    <div class="card-body p-0">
                        <div class="table-responsive">
                            <table class="table mb-0">
                                <thead class="table-light">
                                    <tr>
                                        <th>TIPO</th>
                                        <th>CANTIDAD</th>
                                        <th>ESTADO</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    <tr><td>DES</td><td>${fc.des || 0}</td><td><span class="badge bg-success">✓</span></td></tr>
                                    <tr><td>INS</td><td>${fc.ins || 0}</td><td><span class="badge bg-info">Pendiente</span></td></tr>
                                    <tr><td>REP</td><td>${fc.rep || 0}</td><td><span class="badge bg-warning text-dark">⚠</span></td></tr>
                                    <tr><td>INT</td><td>${fc.int || 0}</td><td><span class="badge bg-primary">↗</span></td></tr>
                                    <tr><td>DET</td><td>${fc.det || 0}</td><td><span class="badge bg-danger">✗</span></td></tr>
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
            `;
        }).join('') || '<p class="text-muted text-center py-4">No hay datos de verificación</p>';
    }
}

// Open file detail
function openFileDetail(path) {
    // Open in new window/tab
    window.open('/verificacion/' + encodeURIComponent(path), '_blank');
}

// Mark file as seen
function markFileSeen(path) {
    fetch('/api/file/mark', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({'path': decodeURIComponent(path), 'status': 'visto'})
    })
    .then(r => r.json())
    .then(data => {
        if (data.message) {
            alert(data.message);
            loadFiles();
        }
    })
    .catch(err => alert('Error: ' + err.message));
}

// Generate all PDFs
function generateAllPdfs() {
    const dest = document.getElementById('genpdfs-dest').value;
    if (!dest) {
        alert('Debes indicar una carpeta de destino');
        return;
    }
    
    const modal = new bootstrap.Modal(document.getElementById('genpdfs-modal'));
    const inputBox = document.getElementById('genpdfs-input-box');
    const progress = document.getElementById('genpdfs-progress');
    const result = document.getElementById('genpdfs-result');
    
    inputBox.style.display = 'none';
    progress.style.display = 'block';
    result.style.display = 'none';
    
    fetch('/api/verify/generate-pdfs', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({'destination': dest})
    })
    .then(r => r.json())
    .then(data => {
        progress.style.display = 'none';
        if (data.error) {
            result.innerHTML = '<div class="alert alert-danger">' + data.error + '</div>';
        } else {
            result.innerHTML = `
                <div class="alert alert-success">
                    <strong>✓ Generados ${data.count} PDFs</strong>
                    <p class="mb-0">Destino: <code>${escapeHtml(data.destination)}</code></p>
                </div>
                <ul class="list-group">
                    ${data.files.map(f => '<li class="list-group-item"><code>' + escapeHtml(f.path) + '</code></li>').join('')}
                </ul>
            `;
        }
        result.style.display = 'block';
    })
    .catch(err => {
        progress.style.display = 'none';
        result.innerHTML = '<div class="alert alert-danger">Error: ' + err.message + '</div>';
        result.style.display = 'block';
    });
}

// Clear history
function clearHistory() {
    if (confirm('¿Estás seguro de que deseas borrar el historial de verificaciones?')) {
        fetch('/api/verify/history/clear', {method: 'POST'})
            .then(r => r.json())
            .then(data => alert(data.message || 'Historial borrado'));
    }
}

// Apply cleanup
function applyCleanup() {
    const modal = new bootstrap.Modal(document.getElementById('cleanModal'));
    modal.hide();
    
    fetch('/api/cleanup', {method: 'POST'})
        .then(r => r.json())
        .then(data => {
            alert(data.message || 'Limpieza completada');
            // Refresh data on other pages
            if (typeof loadFiles === 'function') loadFiles();
            if (typeof loadStats === 'function') loadStats();
        });
}