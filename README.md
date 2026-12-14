# Lean — Derecho Español

**[Explorar las citas entre normas del BOE](https://quiquealfa.github.io/lean-derecho-es/)** · [Abrir el buscador de artículos](https://quiquealfa.github.io/lean-derecho-es/?vista=explorador)

**¿Cuántas remisiones de la legislación estatal española apuntan a artículos que no existen, a preceptos derogados o a rótulos duplicados?**

Este proyecto analiza las referencias cruzadas entre las **8.878 normas estatales consolidadas** del Boletín Oficial del Estado (corte `2026-12-12T21:09:49Z`), comprueba cada resultado con el asistente de demostración **Lean 4** (core puro, sin Mathlib y sin atajos de demostración: 0 `sorry`, 0 `axiom`, 0 `native_decide`) e incluye un **comprobador de proyectos de ley** que calcula qué normas vigentes quedarían con citas rotas al reformar un precepto.

**Algunos hallazgos reales, contrastados directamente contra el XML oficial del BOE:**

- La **Ley de Sociedades de Capital** ([art. 20 bis](https://www.boe.es/buscar/act.php?id=BOE-A-2010-10544#a2-3)) remite a un **«artículo 26 bis»** que no existe en la ley (errata publicada; corresponde al 22 bis).
- La **Ley 9/2017, de Contratos del Sector Público** ([BOE-A-2017-12902](https://www.boe.es/buscar/act.php?id=BOE-A-2017-12902)) tiene dos bloques activos consecutivos rotulados **«Disposición adicional quincuagésima séptima»** (`da-57` y `da-58`, con `[sic]` del propio BOE).
- La **Ley 30/1992** ([BOE-A-1992-26318](https://www.boe.es/buscar/act.php?id=BOE-A-1992-26318)), derogada en 2016, sigue siendo citada **1.642 veces** por leyes estatales vigentes (y en total hay **12.857** citas a normas o preceptos inactivos).
- Derogar el artículo 14 de la **Ley 39/2015** dejaría rotas **285 citas vigentes** (283 externas en **170** normas estatales distintas), comprobado con el kernel de Lean en menos de un segundo.

**En cifras:** **62.684** comprobaciones estructurales demostradas en **2.603** teoremas con `#print axioms` limpio al 100 %; **296.854** citas extraídas del texto consolidado y **73.863** relaciones oficiales del BOE clasificadas sin pérdidas; **480** casos auditados manualmente para medir la precisión real del extractor.

> **Qué es y qué no es:** este proyecto no interpreta el Derecho ni dictamina invalidez jurídica. Lean 4 garantiza con certeza matemática la coherencia del *modelo estructurado* extraído del XML del BOE; la extracción de citas desde prosa jurídica en castellano es heurística y su precisión está medida empíricamente (§3). En particular, las **506** citas sin destino (`dangling`) son una **lista de candidatos**: en la muestra reservada auditada, **6 de 60 (10,0 %)** fueron erratas reales publicadas en el BOE.

- **Empieza aquí:** [Inicio rápido](#1-inicio-rápido) · [Auditoría y límites](VERIFICATION.md) · [Reproducción paso a paso](REPRODUCE.md) · [Resultados publicados](results/)
- **Fuente y entorno:** [BOE — Legislación consolidada](https://www.boe.es/datosabiertos/api/legislacion-consolidada) (corte `2026-12-12T21:09:49Z`) · `leanprover/lean4:v4.36.0` (sin dependencias externas) · Python 3.13 (solo biblioteca estándar).

<details>
<summary>English summary</summary>

**Lean — Derecho Español** checks cross-references across all **8,878 consolidated Spanish national statutes** from the official BOE Open Data API (snapshot `2026-12-12T21:09:49Z`) in pure **Lean 4 core** (no Mathlib, 0 `sorry`/`axiom`/`native_decide`, **62,684** proved obligations across **2,603** theorems with clean `#print axioms`). It pairs formal verification over the extracted index with a **480-case manual audit** (`dev`/holdout split, see [`VERIFICATION.md`](VERIFICATION.md)) and a **draft-bill linter** (`tools/lint_proyecto.py`) that computes reverse citation impact and verifies pre/post-reform partitions in Lean in under one second.

</details>

---

## 1. Inicio rápido

Comprobación inmediata tras clonar el repositorio, sin necesidad de red ni de descargar el corpus del BOE:

```powershell
# 1. Suite de 73 tests unitarios (sin red, solo biblioteca estándar de Python)
$env:PYTHONUTF8 = "1"
python -m unittest discover -s tests -v

# 2. Compilación del núcleo formal en Lean 4 core (sin Mathlib)
lake build EsLaw
```

Para descargar las 8.878 normas del BOE, generar los módulos de `Gen/`, compilar el corpus completo en frío (`3.567` trabajos) y verificar todos los hashes SHA-256 publicados, consulta [`REPRODUCE.md`](REPRODUCE.md).

---

## 2. Cifras principales del corpus estatal y la verificación en Lean 4

Todas las cifras corresponden al corte `2026-12-12T21:09:49Z` y coinciden con [`results/counts.json`](results/counts.json), [`results/metadata.json`](results/metadata.json) y [`results/build-log.txt`](results/build-log.txt).

### 2.1. Corpus estatal consolidado y compilación Lean 4

| Dimensión | Métrica | Valor |
| :--- | :--- | ---: |
| **Catálogo BOE** | Normas estatales consolidadas descargadas (de 12.507 registros del catálogo; 0 errores, 0 sin `<analisis>`) | **8.878** |
| | Vigentes / derogadas / anuladas / vigencia agotada | 6.865 / 1.579 / 16 / 418 |
| **Bloques estructurales** | Bloques incluidos en el modelo formal (282.045 activos + 11.452 derogados) | **293.497** |
| | Bloques excluidos: entrada en vigor posterior al corte / sin designación reconocible / no estructurales | 1.034 / 21.648 / 180 |
| **Duplicados en normas activas** | Preceptos duplicados (designaciones únicas / apariciones) | 854 / 2.614 |
| | Cabeceras jerárquicas duplicadas (únicas / apariciones) | 4.005 / 15.018 |
| **Verificación Lean 4** | Toolchain (`packages: []`, sin Mathlib) | `leanprover/lean4:v4.36.0` |
| | Comprobaciones demostradas en el kernel de Lean (desglose en [`VERIFICATION.md`](VERIFICATION.md#11-garantías-formales-del-núcleo-eslaw-y-gen)) | **62.684** |
| | Módulos Lean generados (888 de índice + 888 de pruebas) | 1.776 |
| | Teoremas con `#print axioms` limpio (38 en `EsLaw` + 2.565 en `Gen`) | **2.603 / 2.603** |
| | Atajos de demostración (`sorry`, `axiom`, `native_decide`, `maxHeartbeats 0`) | **0** |
| | Compilación en frío (`lake build EsLaw Gen`, 6 núcleos) | **3.567 trabajos** (302,82 s ref.) |

### 2.2. Clasificación completa de relaciones y citas (100,00 %)

Cada relación oficial declarada por el BOE (**Capa A**) y cada cita extraída del texto consolidado (**Capa B**) se asigna a exactamente una categoría mutuamente excluyente:

| Capa | Categoría | Recuento | Proporción |
| :--- | :--- | ---: | ---: |
| **Capa A** (`/analisis`) | `valid_law_target` | 23.686 | 32,07 % |
| | `inactive_law` | 5.014 | 6,79 % |
| | `external_not_in_corpus` | 28.584 | 38,70 % |
| | `outgoing_from_inactive_law` | 15.979 | 21,63 % |
| | `unresolved_missing_target` | 600 | 0,81 % |
| | **Total Capa A** | **73.863** | **100,00 %** |
| **Capa B** (texto consolidado) | `valid` | 157.960 | 53,21 % |
| | `dangling` | 506 | 0,17 % |
| | `inactive_block` | 3.490 | 1,18 % |
| | `inactive_law` | 36 | 0,01 % |
| | `inactive_law_block` | 9.331 | 3,14 % |
| | `outgoing_from_inactive_law` | 48.743 | 16,42 % |
| | `unresolved_ambiguous` | 45.151 | 15,21 % |
| | `unresolved_external` | 31.637 | 10,66 % |
| | **Total Capa B** | **296.854** | **100,00 %** |

**Qué significa cada etiqueta:**

- **Capa A:** relaciones oficiales publicadas por el BOE en el apartado `<analisis>` de cada norma (nunca se mezclan con la extracción textual).
- **Capa B:** remisiones extraídas del texto consolidado al corte (excluyendo notas editoriales por estructura XML y contabilizando aparte las que nacen en normas inactivas).
- `valid`: la norma y el precepto citados existen y figuran activos al corte.
- `dangling`: la norma citada está vigente, pero el precepto citado no aparece en su partición del modelo.
- `inactive_block`: el precepto citado figura derogado dentro de una norma vigente.
- `inactive_law` / `inactive_law_block`: la norma citada está derogada, anulada o con vigencia agotada (sin bloque concreto o con el precepto localizado).
- `outgoing_from_inactive_law`: la cita procede de una norma ya inactiva; se contabiliza aparte para no inflar avisos.
- `unresolved_*` / `external_not_in_corpus`: el extractor se abstiene (cita ambigua) o el destino queda fuera del corpus estatal (normas autonómicas, Unión Europea o normativa histórica).

---

## 3. ¿Cuánto acierta la extracción? Auditoría manual

Lean 4 demuestra las propiedades del modelo estructurado, pero no puede demostrar si una cita se extrajo bien desde prosa jurídica en castellano. Para medirlo sin sesgo de ajuste, se inspeccionaron manualmente **480 casos** frente al XML oficial del BOE en dos lotes disjuntos por norma de origen (`tools/sample_audit.py`): **240** casos en `dev` para depurar el extractor y **240** casos en la **muestra reservada** (*holdout*, 0 normas de origen compartidas con `dev`; 2 normas aparecieron como destino XML en `dev` antes de figurar como origen en la muestra reservada).

| Categoría | Casos en el corpus publicado | Resultado en la muestra reservada (60 casos por categoría) | IC 95 % Wilson* | Cómo leer el resultado |
| :--- | ---: | :--- | :--- | :--- |
| `dangling` | 506 (0,17 % Capa B) | **6/60 erratas confirmadas (10,0 %)**, 5/60 observaciones estructurales (8,3 %), 49/60 falsos positivos (81,7 %) | Erratas: `[4,7 %, 20,1 %]` | Como las citas sin destino son rarísimas (0,17 %), incluso un error residual pequeño del extractor genera la mayoría de filas: úsese como lista de candidatos a revisar |
| `inactive` | 12.857 | **97,8 % estimación ponderada** (53/60 correctas en muestra bruta = 88,3 %; 7/60 falsos positivos) | Muestra: `[77,8 %, 94,2 %]` | 37/37 (100 %) en `inactive_law_block`, 12/13 (92,3 %) en `inactive_block` y **0 errores** de estado activo/inactivo |
| `duplicate` | 854 | **58/60 fidelidad estructural (96,7 %)**: 2/60 erratas reales (3,3 %) + 56/60 documentos compuestos (93,3 %); 2/60 falsos positivos | Fidelidad: `[88,6 %, 99,1 %]` | En la muestra, el 93,3 % son documentos compuestos del BOE (p. ej. real decreto + reglamento aprobado) y el 3,3 % erratas de rotulación; 0/60 falsos positivos por bloques derogados |
| `unresolved` | 76.788 | **39/60 abstenciones correctas (65,0 %)**, 1/60 ruido léxico (1,7 %), 20/60 citas resolubles omitidas (33,3 %) | Abstenciones: `[52,4 %, 75,8 %]` | Abstención conservadora deliberada en textos modificativos o entrecomillados para evitar falsos `dangling` |

*\*En `inactive`, el **97,8 %** ponderado supera el **88,3 %** de la muestra bruta porque la muestra sobrerrepresentó a propósito el estrato minoritario `inactive_law` (solo 0,30 % del total, pero 10 de los 60 casos). Los intervalos binomiales de Wilson al 95 % siguen la aproximación estándar de muestreo aleatorio simple, aunque el diseño real es estratificado y con tope de 3 casos por norma. Tras excluir posteriormente los bloques de entrada en vigor futura, 238/240 filas de la muestra reservada permanecen idénticas. Todos los detalles figuran en [`VERIFICATION.md`](VERIFICATION.md) y [`results/audit-summary.json`](results/audit-summary.json).*

---

## 4. Ejemplos reales contrastados en el BOE

Los casos siguientes proceden de la muestra reservada y han sido verificados contra el XML oficial del BOE:

### Erratas reales de cita (`dangling`)

- **[BOE-A-2010-10544](https://www.boe.es/buscar/act.php?id=BOE-A-2010-10544#a2-3)** (Ley de Sociedades de Capital), *Artículo 20 bis* → remite al inexistente **artículo 26 bis** de la misma ley (errata publicada; corresponde al artículo 22 bis).
- **[BOE-A-2003-20254](https://www.boe.es/buscar/act.php?id=BOE-A-2003-20254#a37)** (Ley 33/2003, del Patrimonio de las Administraciones Públicas), *Artículo 37* → cita el **«artículo 206 de esta Ley»** cuando la LPAP concluye en el artículo 197 (corresponde al artículo 206 de la Ley Hipotecaria).
- **[BOE-A-2015-13437](https://www.boe.es/buscar/act.php?id=BOE-A-2015-13437#dftercera)** (Real Decreto 1088/2015), *Disposición final tercera* → cita la **disposición adicional décima** de **[BOE-A-2015-8146](https://www.boe.es/buscar/act.php?id=BOE-A-2015-8146)** (Ley 21/2015), que solo contiene 6 disposiciones adicionales (corresponde a la DA 10.ª de la Ley 43/2003, de Montes).

### Erratas reales de rotulación duplicada (`duplicate`)

- **[BOE-A-2017-12902](https://www.boe.es/buscar/act.php?id=BOE-A-2017-12902)** (Ley 9/2017, de Contratos del Sector Público): dos bloques activos consecutivos rotulados **«Disposición adicional quincuagésima séptima»** (`da-57` y `da-58`, este último con `[sic]` editorial del propio BOE antes de la 59.ª).
- **[BOE-A-2006-22865](https://www.boe.es/buscar/act.php?id=BOE-A-2006-22865)** (Ley 42/2006, de Presupuestos Generales del Estado para 2007): dos bloques activos rotulados **«Disposición adicional quinta»** (`daquinta` y `daquinta-2`, el segundo intercalado entre la 24.ª y la 26.ª).

### Remisiones a normas o preceptos inactivos (`inactive`, observaciones estructurales)

- **[BOE-A-2014-3376](https://www.boe.es/buscar/act.php?id=BOE-A-2014-3376#a4)** (Real Decreto 216/2014, *Artículo 4*) → remite literalmente al **artículo 86.2** de **[BOE-A-2000-24019](https://www.boe.es/buscar/act.php?id=BOE-A-2000-24019)** (Real Decreto 1955/2000), cuyo bloque contenedor (*artículo 86*) figura como «(Derogado)» desde el 12-02-2026.
- **[BOE-A-2012-15715](https://www.boe.es/buscar/act.php?id=BOE-A-2012-15715#a16)** (Real Decreto 1723/2012, *Artículo 16*) → remite al **artículo 15** de **[BOE-A-1992-26318](https://www.boe.es/buscar/act.php?id=BOE-A-1992-26318)** (Ley 30/1992, derogada).

**Las 5 normas estatales derogadas más citadas por leyes vigentes** en [`results/inactive-refs.csv`](results/inactive-refs.csv):

1. **[Ley 30/1992](https://www.boe.es/buscar/act.php?id=BOE-A-1992-26318)** (Régimen Jurídico de las AAPP y Procedimiento Administrativo Común) — **1.642** citas.
2. **[Ley 24/1988](https://www.boe.es/buscar/act.php?id=BOE-A-1988-18764)** (Mercado de Valores) — **617** citas.
3. **[Real Decreto Legislativo 1/1994](https://www.boe.es/buscar/act.php?id=BOE-A-1994-14960)** (antigua Ley General de la Seguridad Social) — **554** citas.
4. **[Real Decreto Legislativo 4/2004](https://www.boe.es/buscar/act.php?id=BOE-A-2004-4456)** (antigua Ley del Impuesto sobre Sociedades) — **407** citas.
5. **[Real Decreto Legislativo 1/1995](https://www.boe.es/buscar/act.php?id=BOE-A-1995-7730)** (antiguo Estatuto de los Trabajadores) — **387** citas.

---

## 5. Linter de proyectos de ley (`tools/lint_proyecto.py`)

[`tools/lint_proyecto.py`](tools/lint_proyecto.py) evalúa una propuesta de reforma legislativa en JSON (`modify`, `repeal`, `add`, `renumber`) frente al corpus estatal compilado y comprueba cuatro aspectos:

1. **Validez del destino y composición secuencial:** verifica que la norma destino esté vigente, que el precepto modificado, derogado o renumerado exista activo y que las acciones compuestas secuencialmente sobre una misma ley no introduzcan colisiones internas (como doble `add` o doble `renumber` hacia la misma designación).
2. **Impacto inverso sobre todo el BOE estatal (en Python):** busca cada cita vigente de Capa B (y relaciones de Capa A cuando corresponde) en otras leyes estatales que quedaría rota por una supresión o renumeración, con enlace directo a cada norma y bloque afectados.
3. **Citas nuevas del texto propuesto:** aplica el mismo extractor de Capa B sobre la redacción propuesta y marca como error las remisiones a normas derogadas, artículos derogados (incluidos los derogados dentro de la misma propuesta, con código de salida `1`) o preceptos inexistentes.
4. **Verificación formal en el kernel de Lean 4 (< 1 s):** genera un módulo Lean temporal que importa únicamente los módulos de índice afectados, construye las particiones post-reforma compuestas secuencialmente y demuestra todas las obligaciones pre y post-reforma sin atajos y con `#print axioms` limpio.

> **Requisito previo:** los comandos siguientes requieren haber reconstruido antes el corpus local y compilado `Gen` siguiendo los pasos 1–4 de [`REPRODUCE.md`](REPRODUCE.md).

### Demostración 1: impacto inverso sobre la Ley 39/2015

Propuesta: [`examples/reforma-ley-39-2015-impacto-inverso.json`](examples/reforma-ley-39-2015-impacto-inverso.json) (derogación del artículo 14 y renumeración del artículo 16 a artículo 16 bis de la Ley 39/2015).

```powershell
$env:PYTHONUTF8 = "1"
python tools/lint_proyecto.py examples/reforma-ley-39-2015-impacto-inverso.json --max-impact 5
```

Fragmento verificado de la salida:

```text
Acción 1/2: derogación/supresión (repeal)
  Norma destino: BOE-A-2015-10565 — Ley 39/2015, de 1 de octubre, del Procedimiento Administrativo Común de las Administraciones Públicas. (vigente)
  Enlace BOE:    https://www.boe.es/buscar/act.php?id=BOE-A-2015-10565
  Precepto:      artículo 14 (DesigCode=225)
  Diagnóstico de la acción: [OK] destino válido en el corpus.
  Impacto inverso: [ALERTA] 285 citas vigentes de Capa B quedarían rotas (283 externas en 170 normas + 2 autorreferencias).
    - [externa] BOE-A-1995-18266 (Artículo 106): «artículo 14 de la Ley 39/2015,»
      https://www.boe.es/buscar/act.php?id=BOE-A-1995-18266#a106
    [...]
    ... y 280 referencias de Capa B más (use --max-impact N o --json para ver todas).

Acción 2/2: renumeración (renumber)
  Norma destino: BOE-A-2015-10565 — Ley 39/2015, de 1 de octubre, del Procedimiento Administrativo Común de las Administraciones Públicas. (vigente)
  Enlace BOE:    https://www.boe.es/buscar/act.php?id=BOE-A-2015-10565
  Precepto:      artículo 16 (DesigCode=257)
  Nueva desig.:  artículo 16 bis (DesigCode=1048833)
  Diagnóstico de la acción: [OK] destino válido en el corpus.
  Impacto inverso: [ALERTA] 197 citas vigentes de Capa B quedarían rotas (197 externas en 120 normas + 0 autorreferencias).
    [...]
    ... y 192 referencias de Capa B más (use --max-impact N o --json para ver todas).
  Citas en texto propuesto: 2 extraídas.
    [OK] (valid) «artículo 12 de esta Ley.» -> BOE-A-2015-10565 — artículo 12
      https://www.boe.es/buscar/act.php?id=BOE-A-2015-10565
    [OK] (valid) «artículo 103 de la Constitución» -> BOE-A-1978-31229 — artículo 103
      https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229

------------------------------------------------------------------------
Verificación kernel Lean 4: OK (0.81 s)
  Shards de índice importados: 2 (Gen.Index.Shard_0041, Gen.Index.Shard_0568)
  Obligaciones verificadas:    8 en 5 teoremas
  Desglose obligaciones:       valid=3, dangling=1, post_inactive_block=1, post_dangling=1, post_valid=2
  Anti-atajos:                 OK
  #print axioms:               OK (Classical.choice, Quot.sound, propext)
------------------------------------------------------------------------
RESULTADO: DEFECTOS O IMPACTO DETECTADOS — 0 errores de acción, 482 referencias Capa B rotas (+0 relaciones Capa A), 0 citas nuevas rotas/inactivas.
```

*(En conjunto, las 482 citas rotas afectan a 480 remisiones externas repartidas en 243 normas estatales distintas más 2 autorreferencias; el comando devuelve código de salida `1`.)*

### Demostración 2: defectos combinados de destino y citas nuevas

Propuesta: [`examples/proyecto-defectos-combinados.json`](examples/proyecto-defectos-combinados.json) (mezcla citas vigentes con un artículo inexistente, una norma derogada, un artículo derogado de una ley vigente y una adición duplicada).

```powershell
$env:PYTHONUTF8 = "1"
python tools/lint_proyecto.py examples/proyecto-defectos-combinados.json --max-impact 5
```

Fragmento verificado de la salida:

```text
Acción 1/4: adición (add)
  Norma destino: BOE-A-2015-10565 — Ley 39/2015, de 1 de octubre, del Procedimiento Administrativo Común de las Administraciones Públicas. (vigente)
  Precepto:      artículo 14 bis (DesigCode=1048801)
  Diagnóstico de la acción: [OK] destino válido en el corpus.
  Citas en texto propuesto: 5 extraídas.
    [OK] (valid) «artículo 21 de la Ley 39/2015,» -> BOE-A-2015-10565 — artículo 21
    [ERROR] (inactive_law_block) «artículo 35 de la Ley 30/1992,» -> BOE-A-1992-26318 — artículo 35
    [ERROR] (inactive_block) «artículo 49 de la Ley Orgánica» -> BOE-A-1985-12978 — artículo 49
    [OK] (valid) «artículo 103 de la Constitución» -> BOE-A-1978-31229 — artículo 103
    [ERROR] (dangling) «artículo 999 de la Ley 39/2015,» -> BOE-A-2015-10565 — artículo 999

Acción 2/4: modificación (modify)
  [...]
  Diagnóstico de la acción:
    [ERROR] (target_precept_missing) El precepto artículo 999 no existe en BOE-A-2015-10565.

Acción 3/4: modificación (modify)
  [...]
  Diagnóstico de la acción:
    [ERROR] (target_law_inactive) La norma destino BOE-A-1992-26318 no está vigente (estado actual: derogada).

Acción 4/4: adición (add)
  [...]
  Diagnóstico de la acción:
    [ERROR] (target_precept_already_exists) El precepto artículo 1 ya existe activo en BOE-A-2015-10565; añadirlo produciría una duplicación.

------------------------------------------------------------------------
Verificación kernel Lean 4: OK (0.84 s)
  Shards de índice importados: 4 (Gen.Index.Shard_0041, Gen.Index.Shard_0082, Gen.Index.Shard_0143, Gen.Index.Shard_0568)
  Obligaciones verificadas:    12 en 7 teoremas
  Desglose obligaciones:       valid=2, inactive_law=1, inactive_law_block=2, inactive_block=1, dangling=2, post_dangling=1, post_valid=3
  Anti-atajos:                 OK
  #print axioms:               OK (Classical.choice, Quot.sound, propext)
------------------------------------------------------------------------
RESULTADO: DEFECTOS O IMPACTO DETECTADOS — 3 errores de acción, 0 referencias Capa B rotas (+0 relaciones Capa A), 3 citas nuevas rotas/inactivas.
```

También admite salida estructurada con `--json`, inspección rápida sin kernel con `--skip-lean` y conservación del módulo Lean generado mediante `--keep-lean RUTA`.

---

## 6. Arquitectura del repositorio y artefactos publicados

```text
.
├── EsLaw.lean                  # Punto de entrada del núcleo formal
├── EsLaw/
│   ├── Basic.lean              # Códec Nat de designaciones (48 bits) y bloques (49 bits)
│   ├── Index.lean              # Partición por norma (LawPartition) y acceso verificado
│   ├── Faults.lean             # Predicados semánticos y 6 teoremas de exclusión mutua entre 4 resultados
│   └── Verify.lean             # Comprobadores computables por lotes y teoremas puente de corrección
├── tools/
│   ├── fetch_boe.py            # Descarga paginada y reanudable desde la API oficial del BOE
│   ├── codec.py                # Codificador de designaciones alineado con EsLaw/Basic.lean
│   ├── parse_boe.py            # Parser XML (notas y bloques futuros excluidos), Capa A y Capa B
│   ├── generate_lean.py        # Generación determinista de Gen/Index y Gen/Proofs en módulos
│   ├── verify_build.py         # Comprobación integral: sin atajos, build, #print axioms, testigos uno a uno e invariante
│   ├── export_results.py       # Exportación determinista de CSV/JSON y hashes SHA-256
│   ├── sample_audit.py         # Muestreo estratificado determinista dev vs. holdout
│   ├── lint_proyecto.py        # Linter de proyectos de ley con impacto inverso y kernel Lean 4
│   ├── bench_scale.py          # Banco de escala sintética (2k y 9k normas)
│   └── pilot_laws.json         # Subconjunto piloto de 25 normas para pruebas rápidas
├── tests/                      # 73 tests unitarios sin red (solo biblioteca estándar de Python)
├── examples/                   # Propuestas de ley reproducibles para tools/lint_proyecto.py
├── results/                    # Artefactos verificados publicados del corte 2026-12-12T21:09:49Z
├── lakefile.toml               # Declaración de bibliotecas EsLaw y Gen (sin dependencias externas)
├── lean-toolchain              # Toolchain fijada: leanprover/lean4:v4.36.0
├── LICENSE                     # PolyForm Noncommercial License 1.0.0
├── VERIFICATION.md             # Frontera formal, metodología dev/holdout y análisis de precisión
└── REPRODUCE.md                # Guía paso a paso para reconstruir todo el pipeline desde cero
```

**¿Por qué no se incluyen `src-data/` ni `Gen/` en el repositorio?** Ambos directorios figuran en [`.gitignore`](.gitignore): los XML oficiales descargados (227 MB), el corpus parseado (351 MB) y los 1.776 módulos `.lean` generados (8,8 MB) se reconstruyen de forma determinista desde la API del BOE siguiendo [`REPRODUCE.md`](REPRODUCE.md). En el repositorio se publican únicamente el núcleo formal, las herramientas, los tests, los ejemplos y los resultados verificados de `results/`:

| Artefacto publicado | Filas | Contenido |
| :--- | ---: | :--- |
| [`results/counts.json`](results/counts.json) | — | Recuentos autocontenidos con clasificación completa al 100 % |
| [`results/metadata.json`](results/metadata.json) | — | Procedencia, versiones, SHA-256 de entradas y de cada artefacto |
| [`results/audit-summary.json`](results/audit-summary.json) | — | Resumen completo de la auditoría `dev` + muestra reservada (480 casos) |
| [`results/bench-scale.json`](results/bench-scale.json) | — | Banco de escala sintética (2.000 y 9.000 normas en frío) |
| [`results/build-log.txt`](results/build-log.txt) | — | Registro completo de la compilación en frío (3.567 trabajos) |
| [`results/dangling-refs.csv`](results/dangling-refs.csv) | 506 | Candidatos de citas sin destino en normas activas (lista priorizada) |
| [`results/inactive-refs.csv`](results/inactive-refs.csv) | 12.857 | Citas a normas o bloques inactivos (97,8 % estimación ponderada) |
| [`results/duplicate-designations.csv`](results/duplicate-designations.csv) | 854 | Designaciones de precepto duplicadas en normas activas (96,7 % fidelidad en muestra) |
| [`results/capa-a-inactive.csv`](results/capa-a-inactive.csv) | 5.014 | Relaciones oficiales de `<analisis>` (Capa A) hacia normas inactivas |
| [`results/unresolved-refs.csv.gz`](results/unresolved-refs.csv.gz) | 76.788 | Citas de Capa B sin resolución automática (45.151 ambiguas + 31.637 externas) |

---

## 7. Qué demuestra Lean, qué comprueba Python y proyectos relacionados

### Frontera entre Lean 4 y Python

- **Demostrado por el kernel de Lean 4 (`EsLaw/*` y `Gen/*`):** sobre los bloques incluidos en cada partición (`LawPartition`) y el estado de vigencia codificados en `Gen/Index/*`, cada obligación verificada (62.684 en el corpus completo y las obligaciones dinámicas del linter) satisface exactamente su predicado semántico (`ValidRef`, `InactiveLawRef`, `InactiveLawBlockRef`, `InactiveBlockRef`, `DanglingRef`, `DuplicateDesig`), sin axiomas no estándar.
  - **Exclusión mutua:** 6 teoremas de `EsLaw/Faults.lean` demuestran exclusión mutua por pares entre los **4** predicados de resultado de resolución (`ValidRef`, `InactiveLawRef`, `InactiveBlockRef`, `DanglingRef`). `InactiveLawBlockRef → InactiveLawRef` es una implicación (no exclusión) y `DuplicateDesig` puede coexistir con `ValidRef` (lista completa de teoremas en [`VERIFICATION.md`](VERIFICATION.md#11-garantías-formales-del-núcleo-eslaw-y-gen)).
  - **Alcance de `DanglingRef` y `ValidRef`:** `DanglingRef` recorre exhaustivamente los bloques incluidos en el modelo formal —bloques existentes al corte con designación reconocida, ya sean activos o derogados—, quedando fuera 21.648 bloques sin designación reconocida, 180 no estructurales y 1.034 con entrada en vigor posterior al corte. `ValidRef` comprueba la existencia del bloque/artículo destino (normalizando apartados y letras al bloque contenedor).
- **Comprobado en Python (`tools/verify_build.py` y `tools/lint_proyecto.py`):** la clasificación exhaustiva y excluyente de todas las citas la verifica la comprobación contable en Python, que además coteja uno a uno los enunciados y testigos de `Gen/Proofs/*` frente a `src-data/parsed_corpus.json` (rechazando pruebas triviales o testigos duplicados/inconsistentes). En `tools/lint_proyecto.py`, el cálculo del impacto inverso y la composición secuencial de acciones se ejecutan en Python, mientras Lean demuestra en el kernel los predicados pre y post-reforma.
- **Sujeto a heurísticas en Python (`tools/parse_boe.py`):** la extracción de citas desde prosa legal en castellano, la desambiguación de referencias históricas (p. ej. LEC de 1881 frente a LEC 1/2000) y el tratamiento de documentos compuestos bajo un único identificador BOE.
- **Cobertura del corpus:** legislación consolidada **estatal** de la API del BOE; las normas autonómicas, forales, locales, de la Unión Europea y normativa histórica fuera de ese catálogo figuran de forma transparente como destinos externos.

### Proyectos relacionados

Este repositorio se inspira en la arquitectura y la disciplina anti-falsos positivos de proyectos previos y aborda un ángulo complementario a otras iniciativas sobre el Derecho español:

- [`richardsondx/lean-canadian-law`](https://github.com/richardsondx/lean-canadian-law) y [`lexifina/lean-us-law`](https://github.com/lexifina/lean-us-law): verificación estructural a escala nacional en Lean 4, taxonomía de hallazgos y auditoría de precisión.
- [`PabloPC05/lean-ley-espanola`](https://github.com/PabloPC05/lean-ley-espanola): formalización de reglas y preceptos de normas españolas concretas (Constitución, bloque tributario).
- [`alektebel/boe2lean`](https://github.com/alektebel/boe2lean) y [`lexifina/spain-law`](https://github.com/lexifina/spain-law): proyectos orientados a la conversión o estructuración del BOE en Lean y en Git/Markdown.

---

## 8. Licencia y atribución de datos

- **Código fuente (`EsLaw.lean`, `EsLaw/*`, `tools/*`, `tests/*`, `examples/*`, `lakefile.toml`, `lean-toolchain`):** publicado bajo [**PolyForm Noncommercial License 1.0.0**](LICENSE) (licencia *source-available* no comercial; no es una licencia *open source* aprobada por la OSI). Permite cualquier uso no comercial —incluidos estudio, investigación, auditoría pública y el uso por instituciones educativas, organismos públicos de investigación, organizaciones benéficas e instituciones gubernamentales, con independencia de su financiación—. Para uso comercial (empresas, despachos, consultoras o servicios SaaS), abre una *issue* en el repositorio para solicitar licencia específica.
- **Documentación y resultados derivados (`README.md`, `VERIFICATION.md`, `REPRODUCE.md`, `results/*`):** en lo que respecta a los derechos propios de este proyecto, publicados bajo [**Creative Commons Atribución-NoComercial 4.0 Internacional (CC BY-NC 4.0)**](https://creativecommons.org/licenses/by-nc/4.0/deed.es). Esta licencia no restringe la cita de cifras, tablas o hallazgos en prensa, divulgación o investigación con atribución al proyecto, ni limita la reutilización de los textos legales originales del BOE (excluidos de propiedad intelectual conforme al artículo 13 del TRLPI).
- **Atribución oficial de datos:** **Basado en datos de la Agencia Estatal Boletín Oficial del Estado** ([`https://www.boe.es/`](https://www.boe.es/) — [API de Datos Abiertos de Legislación Consolidada](https://www.boe.es/datosabiertos/api/legislacion-consolidada)), reutilizados conforme a la Ley 37/2007, el Real Decreto 1495/2011 y el [aviso legal de la AEBOE](https://www.boe.es/informacion/aviso_legal/index.php?lang=es) (conservando en `src-data/manifest.json` la fecha de última actualización de cada documento cuando figura en el XML oficial). Este proyecto es independiente, no está afiliado a la AEBOE ni cuenta con su aval.
- **Música del vídeo de presentación.** [«Denzel Sprak»](https://bluedotsessions.bandcamp.com/track/denzel-sprak) (*CloudCover*), de Galen Huckins / Blue Dot Sessions ([www.sessions.blue](https://www.sessions.blue/)). Fragmento sincronizado, con fundidos y efectos añadidos. La música se utiliza bajo [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/deed.es), con independencia de la licencia del código.
