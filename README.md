# 🌱 SVD Moderno - Software de Gestión Sanitaria Vegetal

**Gestión profesional de certificaciones fitosanitarias para exportación agrícola**

---

## 🎯 ¿Qué hace esta herramienta?

Es una **aplicación web intuitiva** que te ayuda a **gestionar toda la documentación de seguridad fitosanitaria** de tus productos agrícolas antes de exportarlos al extranjero.

### 📋 Qué puedes hacer:

| Acción | ¿Para qué sirve? |
|--------|------------------|
| **📤 Subir archivos** | Carga tus archivos .DES (despachos), .INS (inspecciones), .REP (repaletizaciones) y .INT (interplanta) de forma rápida |
| **🔍 Verificar datos** | Revisa que la información de inspección, despacho y mercado coincidan correctamente |
| **📊 Generar reportes** | Crea informes profesionales en segundos |
| **📁 Organizar carpetas** | El sistema organiza automáticamente tus archivos por planta |
| **💾 Exportar a Excel** | Descarga tus resultados en formato Excel para compartir con tu equipo |
| **📺 Ver videos** | Accede a tutoriales paso a paso directamente desde la app |

---

## 🚀 Características principales

### ✅ **Subida y organización automática**
- Arrastra y suelta hasta **100 archivos a la vez**, sin límite máximo
- El sistema los organiza automáticamente por planta y tipo
- **Soporte para carga masiva**: 6977+ archivos con indicación de progreso por lotes
- Sin límite de archivos - ¡procesa lo que necesites!

### ✅ **Verificación inteligente de datos**
- Compara automáticamente inspecciones con despachos
- Marca diferencias de cajas, mercados o fechas
- Te alerta sobre folios sin emparejar

### ✅ **Base de datos actualizada**
- Información de **especies vegetales** (210 códigos)
- **Países destino** (224 códigos)  
- **Plantas de operación** (188 instalaciones)
- Todo listo para usar desde el primer día

### ✅ **Reportes profesionales**
- Genera informes PDF con todo el detalle necesario
- Colores que indican el estado: ✅ Verde (OK), ⚠️ Amarillo (warning), ❌ Rojo (error)
- Listos para enviar a tu supervisor o cliente

### ✅ **Interfaz moderna y cómoda**
- Diseño limpio tipo aplicación de escritorio
- Funciona en cualquier red local sin instalación adicional
- Compatibilidad con Windows, Mac y Linux

---

## 📁 ¿Qué archivos manejo?

| Archivo | Significado | Qué contiene |
|---------|-------------|--------------|
| **📄 DES** | Despacho sanitario | Documento que autoriza la exportación de productos agrícolas |
| **📋 INS** | Solicitud de inspección | Orden de inspección para verificar los productos antes del despacho |
| **🔄 REP** | Repaletización | Registro de cambios en la ubicación de mercancías |
| **🔗 INT** | Despacho interplanta | Transferencia de productos entre plantas diferentes |

---

## 🏗️ ¿Cómo empezar?

### ⚡ Opción más rápida: Docker (recomendado)

```bash
# Preparar variables locales (Firebase/Turso opcionales)
cp .env.example .env

# Levantar la aplicación con Docker Compose
docker compose up -d --build

# Ver estado y logs
docker compose ps
docker compose logs -f svd-app

# Accede desde tu navegador
http://localhost:5000
```

Para compartirla mediante Kiri, expone el puerto `5000` del servicio Docker
(o el puerto definido en `SVD_PORT`). Compose mantiene datos en volúmenes
nombrados y puede reiniciar la app con `docker compose restart svd-app`.

### 💻 Instalación en Windows

1. Descarga el archivo `svd-modern-app.zip` desde **Releases**
2. Descomprime en cualquier carpeta (ej: `C:\MisApp\`)
3. Ejecuta `svd-modern-app.exe` - ¡se abre automáticamente!

### 🐍 Sin Docker (desarrolladores)

```bash
pip install -r requirements.txt
python3 app.py
# Accede en: http://localhost:5000
```

---

## 📊 Vista previa de la interfaz

```
┌─────────────────────────────────────────────┐
│  📁 SUBIR ARCHIVOS     🔎 BUSCAR       📊 │
│                                             │
│  📋 VERIFICACIÓN DE PARES                  │
│  ┌─────────────────────────────────────┐    │
│  │ Folio: 5340420410  ✅                 │    │
│  │ Planta: RIO BLANCO GRANEROS (582)      │    │
│  │ Especie: ACEITUNAS (10311300)          │    │
│  │ Cajas: 384   Mercado: CHILE (001)     │    │
│  └─────────────────────────────────────┘    │
│                                             │
│  📈 ESTADÍSTICAS                           │
│  ✅ 127 pares OK  ⚠️ 8 warnings  ❌ 3 errores│
└─────────────────────────────────────────────┘
```

---

## 📞 Soporte y contacto

- **Documentación técnica**: [Wiki del proyecto](link-wiki)
- **Reportar errores**: Usa la sección de Issues en GitHub
- **Soporte**: Contacto a través de GitHub

---

## 📝 Notas importantes

- Los archivos deben seguir el formato oficial del **Programa Origen SAG Chile**
- La aplicación incluye videos tutoriales integrados para guiarte paso a paso
- Los datos se guardan en tu computadora - tu información no se comparte

---

## 🎁 Créditos

Desarrollado siguiendo el **Manual para Externos del Programa Origen - SAG Chile** para garantizar compatibilidad total con los sistemas oficiales.

**Desarrollado por:** Vicente Lagos 
**Versión actual:** v1.0+  
**Licencia:** Para uso interno
