---
name: analizar-marca
description: >-
  Genera un Informe Ejecutivo en PDF sobre participaciones, cuota de parque automotor, podios, récords, fiabilidad y alcance territorial para cualquier marca de motocicletas en FEDEMOTO, recibiendo la marca, las categorías (específicas o automáticas) y el campeonato o modalidad. Se activa al invocar "/analizar-marca", "analizar marca", o cuando el usuario solicita un informe o análisis en PDF para presentar a una marca (Bajaj, Yamaha, KTM, Suzuki, Honda, Husqvarna, BMW, Aprilia, TVS, AKT, etc.).
---

# Análisis Ejecutivo de Marca en PDF (`analizar-marca`)

Este skill automatiza la generación de **Informes Ejecutivos en PDF** con estándar editorial institucional de **FEDEMOTO** para presentar resultados de participación, cuota de mercado OEM, protagonismo deportivo, fiabilidad mecánica y cobertura departamental a cualquier marca comercial o patrocinador.

---

## Parámetros de Entrada

El flujo recibe 3 insumos del usuario:
1. **Marca (`--marca`)**: Nombre comercial de la marca (ej. `Bajaj`, `Yamaha`, `KTM`, `Suzuki`, `Husqvarna`, `Honda`, `BMW`, `Aprilia`, `TVS`, `GasGas`, `Beta`, `AKT`, `YCF`, `Unite Motor`).
2. **Campeonato o Modalidad (`--ambito` / `--campeonato` / `--modalidad`)**:
   - **Campeonato individual**: `gp_colombia_2026` (`GP Colombia`), `enduro_2026` (`Enduro`), `motocross_1s` (`Motocross Primer semestre`), `motocross_2s` (`Motocross Segundo semestre`), `velocidad_1s` (`Velocidad Primer semestre`), `velocidad_2s` (`Velocidad Segundo semestre`), `velotierra_1s` (`Velotierra Primer semestre`), `velotierra_2s` (`Velotierra Segundo semestre`).
   - **Modalidad anual consolidada (1S + 2S)**: Pasar `Motocross`, `Velocidad` o `Velotierra` (sin semestre) consolida automáticamente todas las válidas y clasificaciones generales de ambos semestres.
3. **Categorías (`--categorias`)**:
   - Lista separada por comas (soporta coincidencia flexible de mayúsculas/espacios y expresiones compuestas como `"CRS novatos y expertos"` o `"Pulsar 200 FI, Street race 250, 220 cc 4T"`).
   - `"auto"` *(valor por defecto si el usuario no especifica categorías)*: incluye automáticamente todas las categorías del ámbito donde la marca registra al menos 1 participación, ordenadas por volumen de la marca.
   - `"todas"`: evalúa la totalidad de las categorías oficiales del campeonato/modalidad.

---

## Flujo de Ejecución Automatizado

Utilizar el motor paramétrico ubicado en [generar_analisis_marca.py](./scripts/generar_analisis_marca.py):

### 1. Consultar opciones disponibles (si hay ambigüedad en categorías o marca)
```powershell
python ".agents/skills/analizar-marca/scripts/generar_analisis_marca.py" --list
```

### 2. Generar el Informe Ejecutivo en PDF
```powershell
python ".agents/skills/analizar-marca/scripts/generar_analisis_marca.py" `
  --marca "<Marca>" `
  --ambito "<Campeonato_o_Modalidad>" `
  --categorias "<Cat1, Cat2, ... | auto | todas>"
```
*(Opcional: agregar `--output "<ruta.pdf>"` para personalizar el nombre/ruta de salida y `--json-out "<ruta.json>"` para guardar los KPIs estructurados).*

**Ubicación de salida por defecto:**
- Campeonatos anuales / modalidades: `Informes/<Modalidad>/Informe_Ejecutivo_<Marca>_<Ambito>.pdf`
- Campeonatos semestrales: `Informes/<Modalidad>/<Semestre>/Informe_Ejecutivo_<Marca>_<Ambito>.pdf`

### 3. Verificación Visual y de Calidad (Obligatoria)
Después de ejecutar el script:
1. Comprobar que el comando finalice con código `0` y verificar el resumen de KPIs impreso.
2. Renderizar una vista rápida de páginas con `fitz` (PyMuPDF) en la carpeta temporal `scratch/` si el informe tiene muchas categorías para confirmar que no existan cortes de texto ni desbordes de páginas.
3. Verificar siempre el cumplimiento estricto de las **Reglas Institucionales FEDEMOTO**:
   - Logo `fedemoto-logo.png` con proporción `1:1` intacta sobre badge blanco de alto contraste (nunca estirado ni achatado).
   - Entidad en encabezado: **`FEDERACIÓN COLOMBIANA DE MOTOCICLISMO — COMISIÓN DE JUZGAMIENTO`**.
   - Firma oficial: **`Mauricio Sánchez Aguilar · Jefe de Cronometraje — Comisión de Juzgamiento FEDEMOTO`** | Correo: **`cronometraje@fedemoto.org`**.
   - Encabezados de tabla con fondo azul oscuro (`#123E92`) siempre con **texto blanco (`#FFFFFF`)**.
   - Respetar el estado real de cada campeonato (`Finalizado` con bono `+8` vs `En curso` sin bono).

---

## Contenido Estándar del Producto PDF

1. **Portada Ejecutiva y Balance General**: 8 tarjetas KPI adaptativas, tabla síntesis de todas las categorías evaluadas y 4 conclusiones estratégicas de valor comercial y deportivo para la marca.
2. **Inteligencia Competitiva OEM**: Gráfico doble (participación de la marca por categoría + evolución válida a válida), tabla comparativa frente a las demás marcas del campeonato, tabla de rendimiento por válida y recuadro de escalera deportiva (pilotos multicategoría y debutantes con licencia `-E`).
3. **Alcance Territorial Nacional**: Gráficos y tablas de **Ligas Departamentales** y principales **Clubes / Escuelas Deportivas** que compiten con la marca.
4. **Fichas Individuales por Categoría (1 página por categoría)**: Tarjetas KPI de la categoría, resumen por válida (grilla, cuota de marca, Pole Position, vuelta rápida válida filtrando anomalías de transpondedor), podios oficiales de cada válida y tabla(s) de Clasificación General Acumulada resaltando los pilotos de la marca, cerrando en la última página con el bloque de **Certificación Técnica y Estadística Oficial**.
