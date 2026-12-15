document.addEventListener('DOMContentLoaded', () => {
    // Menu Toggle (for mobile)
    const menuToggle = document.getElementById('menu-toggle');
    const sidebar = document.getElementById('sidebar');
    if (menuToggle && sidebar) {
        menuToggle.addEventListener('click', () => {
            sidebar.classList.toggle('show');
        });
    }

    // Theme Toggle
    const themeToggle = document.getElementById('theme-toggle');
    const themeIcon = document.getElementById('theme-icon');
    const body = document.body;

    const savedTheme = localStorage.getItem('theme');
    if (savedTheme === 'dark') {
        body.classList.add('dark-mode');
        themeIcon.className = 'bi bi-sun';
    }

    if (themeToggle) {
        themeToggle.addEventListener('click', () => {
            body.classList.toggle('dark-mode');
            const isDark = body.classList.contains('dark-mode');
            themeIcon.className = isDark ? 'bi bi-sun' : 'bi bi-moon';
            localStorage.setItem('theme', isDark ? 'dark' : 'light');
        });
    }

    // Dropzone functionality
    const dropzone = document.getElementById('dropzone');
    const fileInput = document.getElementById('file-input');
    const folderInput = document.getElementById('folder-input');
    const browseFiles = document.getElementById('browse-files');
    const browseFolder = document.getElementById('browse-folder');

    if (dropzone) {
        browseFiles.addEventListener('click', () => fileInput.click());
        browseFolder.addEventListener('click', () => folderInput.click());

        dropzone.addEventListener('dragover', (e) => {
            e.preventDefault();
            dropzone.style.borderColor = 'var(--accent)';
        });

        dropzone.addEventListener('dragleave', (e) => {
            e.preventDefault();
            dropzone.style.borderColor = 'var(--accent)';
        });

        dropzone.addEventListener('drop', (e) => {
            e.preventDefault();
            handleFiles(e.dataTransfer.files);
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

function loadStats() {
    fetch('/api/status')
        .then(r => r.json())
        .then(data => {
            document.getElementById('des-count').textContent = data.files || 0;
            // Otros contadores quedarían igual por simplicidad en este prototipo
        })
        .catch(err => console.error(err));
}

function loadFiles() {
    // Aquí se llamaría a /api/files y se renderizaría la tabla
}

function loadVerifyData() {
    // Aquí se llamaría a /api/verify/pairs y se renderizaría el modal
}

function handleFiles(files) {
    // Aquí se llamaría a /api/upload/multiple
}