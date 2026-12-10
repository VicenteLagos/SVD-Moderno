FROM python:3.12-slim

WORKDIR /app

# Evita archivos .pyc en el contenedor y muestra logs de inmediato
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Dependencias (caché de capa: solo se reinstalan si cambia requirements.txt)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Código y datos de la aplicación
COPY app.py .
COPY routes_temp.py .
COPY parsers/ ./parsers/
COPY templates/ ./templates/
COPY static/ ./static/
COPY db/ ./db/
COPY data/ ./data/
# "imports/" se omite: está vacío y app.py lo crea al arrancar

EXPOSE 5000

CMD ["python", "app.py"]
