# Prototipo FlxApp - Renovación Frontend

Una interfaz moderna y minimalista como alternativa al SAG (Software de Gestión Sanitaria Vegetal).

## Características del diseño

- **Nombre**: FlxApp (Flexible Application)
- **Colores**: Paleta oscura elegante con acento azul (#3b82f6)
- **Tipografía**: Inter para una experiencia moderna y legible
- **Layout**: Diseño responsive con enfoque limpio y sin distracciones

## Estructura

```
RenovaciónFront/
├── templates/
│   └── index.html          # Página principal
├── static/
│   ├── css/
│   │   └── flxapp.css      # Estilos personalizados
│   ├── js/
│   │   └── flxapp.js       # Lógica JavaScript
│   └── favicon.ico
└── app.py                  # Servidor Flask de desarrollo
```

## Ejecutar el prototipo

```bash
cd RenovaciónFront
python3 app.py
```

Acceder en: http://localhost:5050

## Tecnologías

- **Frontend**: HTML5, Tailwind-inspired CSS, Bootstrap 5, JavaScript
- **Backend**: Flask (modo desarrollo)
- **Sin dependencias externas**: Todo el CSS es custom

## Diseño

- Hero section con ilustración tipo "mockup" de app móvil
- 3 columnas de características principales
- Sección de estadísticas con animaciones
- CTA para descargas
- Footer minimalista

---

> **Nota**: Este es un prototipo visual sin funcionalidad backend. No conecta con el SAG original.