# Dockerfile para SVD Modern App
FROM python:3.11-slim

# Evitar buffer de stdout para logs en Railway
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Variables de entorno para Flask
ENV FLASK_APP=app.py
ENV FLASK_ENV=production
ENV HOST=0.0.0.0
ENV PORT=5000

# Crear directorio de trabajo
WORKDIR /app

# Instalar dependencias del sistema
# libarchive-tools (bsdtar): backend de extracción RAR5 para rarfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libarchive-tools \
    && rm -rf /var/lib/apt/lists/*

# Copiar requirements antes (para cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiar código de la aplicación
COPY . .

# Crear usuario no root por seguridad
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

# Puerto que Railway usará
EXPOSE 5000

# Comando de ejecución con Gunicorn
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "4", "app:app"]
