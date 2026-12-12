# Verificación formal y auditoría de precisión

Este documento detalla qué demuestra el kernel de Lean 4 en `lean-derecho-espanol`, qué queda fuera de la garantía formal, cómo se separan las capas del corpus oficial del Boletín Oficial del Estado (BOE) y cuál es la precisión medida empíricamente sobre una muestra reservada (*holdout*) de normas nunca vistas durante el ajuste del extractor.

- **Fuente de verdad:** API oficial de Datos Abiertos del BOE (legislación consolidada estatal, `8.878` normas).
- **Fecha de corte del corpus:** `2026-12-12T21:09:49Z`.
- **Toolchain verificada:** `leanprover/lean4:v4.36.0` (Lean 4 core puro, sin Mathlib).
- **Resumen legible por máquina:** [`results/audit-summary.json`](results/audit-summary.json).

---

## 1. Qué demuestra realmente el kernel de Lean 4 (y qué no)

Separar con exactitud la frontera entre lo demostrado mecánicamente por el kernel de Lean 4 y lo inferido heurísticamente en Python es esencial para interpretar los resultados sin sobrelecturas.

### 1.1. Garantías formales del núcleo (`EsLaw/*` y `Gen/*`)

El núcleo formal está compuesto por cuatro módulos escritos a mano (`EsLaw/Basic.lean`, `EsLaw/Index.lean`, `EsLaw/Faults.lean` y `EsLaw/Verify.lean`, reexportados por `EsLaw.lean`) y por `1.776` módulos generados de forma determinista (`888` *shards* de índice en `Gen/Index/Shard_*.lean` y `888` *shards* de pruebas en `Gen/Proofs/Shard_*.lean`).

1. **Sin texto legal ni `String` en el kernel.** Normas, designaciones estructurales y estados de vigencia se codifican en enteros naturales (`Nat`) sin cajas en plataformas de 64 bits:
   - `LawId := Nat`: índice denso por norma consolidada.
   - `DesigCode := Nat` (48 bits empaquetados por `encodeDesig` en `EsLaw/Basic.lean`: `kind` en 4 bits, `num` en 16 bits, `suffix` en 8 bits, `sub` en 12 bits y `letter` en 8 bits), con inyectividad demostrada en `encodeDesig_injective` y proyecciones verificadas (`desigKind_encode`, `desigNum_encode`, `desigSuffix_encode`, `desigSub_encode`, `desigLetter_encode`).
   - `BlockEntry := Nat` (49 bits empaquetados por `packBlock`: `desig * 2` para bloques activos y `desig * 2 + 1` para bloques inactivos), con equivalencias demostradas (`eq_active_pack_iff`, `eq_inactive_pack_iff`, `ne_active_pack_iff`, `ne_both_packs_iff`).
2. **Partición completa por norma (`LawPartition`).** En `EsLaw/Index.lean`, cada norma se representa como su partición completa de bloques troceada en listas pequeñas (`chunks : List (List BlockEntry)`), junto con su estado vital (`LawStatus`: `active`, `repealed`, `annulled`, `expired`). El lema `LawPartition.getBlock?_mem` enlaza cualquier acceso por coordenadas `(chunkIdx, blockIdx)` con la pertenencia real `HasBlock`.
3. **Proposiciones semánticas y exclusión mutua (`EsLaw/Faults.lean`).** El núcleo define seis predicados sobre `LawPartition`:
   - `ValidRef`: norma activa con un bloque activo de la designación citada.
   - `InactiveLawRef`: norma destino inactiva (derogada, anulada o de vigencia agotada).
   - `InactiveLawBlockRef`: norma destino inactiva que contiene un bloque con la designación citada.
   - `InactiveBlockRef`: norma activa que contiene un bloque inactivo de la designación citada **y** ningún bloque activo con esa misma designación en toda su partición.
   - `DanglingRef`: norma activa cuya partición completa no contiene ningún bloque (ni activo ni inactivo) con la designación citada.
   - `DuplicateDesig`: norma activa con dos posiciones distintas `(c1, i1) ≠ (c2, i2)` que albergan bloques activos con la misma designación.

   Además, seis teoremas demuestran la exclusión mutua por pares entre los cuatro resultados de resolución de citas (`not_valid_and_inactiveLaw`, `not_valid_and_inactiveBlock`, `not_valid_and_dangling`, `not_inactiveBlock_and_dangling`, `not_inactiveBlock_and_inactiveLaw`, `not_dangling_and_inactiveLaw`).
4. **Comprobadores computables y puentes de corrección (`EsLaw/Verify.lean`).** Cada clase de obligación dispone de un comprobador booleano sin sobrecarga de clases de tipos y de su teorema puente de corrección:
   - Testigos locales $O(1)$: `checkValidRef_sound`, `checkInactiveLawRef_sound`, `checkInactiveLawBlockRef_sound` y `checkDuplicateDesig_sound`.
   - Recorrido exhaustivo sobre la partición completa de la norma destino: `checkInactiveBlockRef_sound` (via `chunksHaveNoEntry_sound`) y `checkDanglingRef_sound` (via `chunksHaveNoDesig_sound`).
   - Combinadores por lotes (`checkValidBatch_sound`, `checkInactiveLawBatch_sound`, `checkInactiveLawBlockBatch_sound`, `checkInactiveBlockBatch_sound`, `checkDanglingBatch_sound`, `checkDuplicateBatch_sound`) descargados en los *shards* generados mediante `decide +kernel` en lotes acotados.
5. **Integridad de la compilación y axiomas.** La puerta de verificación (`tools/verify_build.py`) comprueba sobre la compilación completa:
   - **`63.062` obligaciones únicas demostradas** (`54.901` `valid`, `1.427` `inactive_law`, `3.373` `inactive_law_block`, `2.058` `inactive_block`, `449` `dangling` y `854` `duplicate`).
   - **`2.603/2.603` teoremas comprobados con `#print axioms` limpios** (`2.565` teoremas generados en `Gen/Proofs/*` + `38` teoremas públicos en `EsLaw/*`), usando exclusivamente axiomas estándar del núcleo de Lean (`propext`, `Classical.choice`, `Quot.sound`), sin `sorryAx`, `Lean.ofReduceBool` ni `Lean.trustCompiler`.
   - **Cero atajos en código fuente:** `0` `sorry`, `0` `axiom`, `0` `native_decide` y `0` `maxHeartbeats 0`.
   - **Compilación en frío (`lake build EsLaw Gen`):** `302,82 s` y `3.567` trabajos completados sin errores (registrado en [`results/build-log.txt`](results/build-log.txt)).

### 1.2. Qué NO demuestra el kernel de Lean 4

La garantía formal se aplica **sobre el modelo estructurado extraído del XML del BOE** (`src-data/parsed_corpus.json`). En consecuencia, el kernel de Lean 4 **no demuestra**:

- Que `tools/parse_boe.py` haya extraído el 100 % de las remisiones presentes en la prosa jurídica en castellano ni que cada cita extraída corresponda a una referencia normativa real.
- Que la atribución de una cita a una norma concreta (por ejemplo, al desambiguar «esta Ley», una sigla o un reglamento frente a su ley habilitante) coincida con la intención del legislador.
- Que las heurísticas de clasificación de bloques inactivos o la codificación de encabezados XML reflejen sin error toda la casuística editorial del BOE.
- La validez jurídica, la derogación tácita o la interpretación doctrinal de ningún precepto: una cita a una ley sustituida o una designación duplicada entre norma aprobatoria y texto aprobado es una **observación estructural**, no necesariamente un defecto jurídico.

Precisamente para medir con rigor la calidad de esa capa heurística en Python se diseñó la auditoría manual con separación *dev*/*holdout* descrita en las secciones 3 a 5.

---

## 2. Separación de capas y exclusión estructural de notas editoriales

### 2.1. Dos capas estrictamente separadas

El pipeline mantiene separadas en todo momento las dos fuentes de relaciones que ofrece la API consolidada del BOE:

- **Capa A (`/analisis`):** relaciones normativas declaradas oficialmente por el BOE en el nodo `<analisis>` de cada norma. No se mezclan nunca con las citas extraídas del articulado. Total: **`73.863`** relaciones.
- **Capa B (articulado vigente):** remisiones normativas extraídas del texto consolidado vigente de los bloques activos de las normas estatales. Total tras la depuración: **`298.383`** citas.

### 2.2. Exclusión estructural de notas editoriales del BOE

Las versiones consolidadas del BOE intercalan notas editoriales (avisos de derogación, sentencias del Tribunal Constitucional, cuadros de vigencia y citas históricas) que no forman parte del texto legal vigente. En `tools/parse_boe.py`, estas notas se excluyen **por estructura XML** antes de cualquier análisis textual:

- `version_text` y `_collect_text` omiten por completo los subárboles `<blockquote>` y cualquier elemento con clase en `NOTE_CLASSES` (`nota_pie`, `nota_pie_2`, `nota_inicial`, `textoCompleto`) o cuyo nombre de clase comience por `nota`.
- Se descartan los bloques completos con `id="no"` o cuyo atributo `tipo` pertenezca a `EXCLUDED_TIPOS` (`firma`, `nota_inicial`).
- El texto literal de las citas y los enlaces al BOE se conservan únicamente en los ficheros CSV de `results/`, nunca en el código Lean.

### 2.3. Invariante contable exacto (100 %)

Cada ejecución exige que se cumpla el invariante contable de extremo a extremo (`tools/verify_build.py`): cada relación o cita extraída cae en exactamente una categoría mutuamente excluyente, la suma cuadra al 100 % y toda obligación verificable emitida tiene su teorema demostrado en `Gen/*` y su reflejo exacto en `results/counts.json` y `results/*.csv`.

| Capa | Categoría | Recuento | Proporción |
| :--- | :--- | ---: | ---: |
| **Capa A** (`/analisis`) | `valid_law_target` | 23.686 | 32,07 % |
| | `inactive_law` | 5.014 | 6,79 % |
| | `external_not_in_corpus` | 28.584 | 38,70 % |
| | `outgoing_from_inactive_law` | 15.979 | 21,63 % |
| | `unresolved_missing_target` | 600 | 0,81 % |
| | **Total Capa A** | **73.863** | **100,00 %** |
| **Capa B** (articulado vigente) | `valid` | 159.302 | 53,39 % |
| | `dangling` | 506 | 0,17 % |
| | `inactive_block` | 3.491 | 1,17 % |
| | `inactive_law` | 36 | 0,01 % |
| | `inactive_law_block` | 9.332 | 3,13 % |
| | `outgoing_from_inactive_law` | 48.743 | 16,34 % |
| | `unresolved_ambiguous` | 45.209 | 15,15 % |
| | `unresolved_external` | 31.764 | 10,65 % |
| | **Total Capa B** | **298.383** | **100,00 %** |

---

## 3. Metodología de auditoría y separación estricta *dev* vs. *holdout*

Para evaluar la precisión real del extractor sin sobreajustar las reglas a los casos inspeccionados, se implementó un muestreador estratificado determinista en `tools/sample_audit.py` con las siguientes reglas:

1. **Partición disjunta por norma origen.** Cada norma se asigna de manera determinista a `dev` o a `holdout` mediante el último byte del resumen criptográfico de su identificador (`source_boe_id` en citas y `boe_id` en duplicados):

   ```text
   sha256("lean-derecho-espanol/auditoria-precision/v1:" + law_key)[-1] % 2
     -> 0: dev
     -> 1: holdout
   ```

   Como la asignación depende exclusivamente del identificador BOE de la norma, ninguna norma puede cambiar de partición al regenerar `results/`. La intersección verificada entre los lotes muestreados `dev` (`171` normas distintas) y `holdout` (`163` normas distintas) es exactamente **`0` normas**, tanto globalmente como en cada una de las cuatro categorías.
2. **Tamaño de muestra y estratificación.** Con semilla fija `--seed 20260401` y `--per-category 60`, se extrajeron **`240` casos en `dev`** y **`240` casos en `holdout`** (**`480` casos totales**), contrastados uno a uno contra el XML consolidado oficial del BOE:
   - Tope máximo de `3` casos por norma dentro de cada categoría (`PER_LAW_CAP = 3`) para evitar que una sola norma domine la muestra.
   - Cuota mínima de `10` casos para la subcategoría minoritaria `inactive_law` dentro de `inactive` (`INACTIVE_LAW_MIN_QUOTA = 10`), compensada después mediante ponderación poblacional por estratos.
   - Reparto equilibrado `30/30` entre `unresolved_ambiguous` y `unresolved_external`.
3. **Aislamiento temporal estricto del *holdout*.** El lote `holdout` **no se generó ni consultó** hasta haber completado todas las correcciones en `tools/parse_boe.py`, re-parseado las `8.878` normas, compilado en frío `lake build EsLaw Gen` y re-exportado íntegramente `results/*`.
4. **Criterios de veredicto e intervalos de confianza.**
   - En `dangling` y `duplicate`: **VP** (verdadero positivo genuino: errata o fallo publicado en el BOE), **OE** (observación estructural fiel al texto consolidado del BOE, por ejemplo precepto embebido sin `<bloque>` propio o documento compuesto con norma aprobatoria y texto aprobado) y **FP** (falso positivo imputable al extractor).
   - En `inactive`: **VP_OE** (cita correctamente atribuida a una norma o bloque realmente inactivo en el BOE, desglosada en `remision_viva`, `derogatoria_transitoria` y `mandato_modificativo`) frente a **FP** (error de atribución o de estado).
   - En `unresolved`: **VP_OK** (abstención correcta porque la referencia es genuinamente ambigua o externa al corpus estatal), **FP_NOISE** (ruido léxico que no es una cita normativa) y **FN_RESOLVABLE** (falso negativo resoluble).
   - Para las proporciones principales se reportan intervalos de confianza de **Wilson al 95 %** ($z = 1,96$).

---

## 4. Falsos positivos sistemáticos detectados en *dev*, correcciones aplicadas y comparativa antes vs. después

### 4.1. Diagnóstico inicial sobre la muestra `dev` (pre-limpieza, $n = 60$ por categoría)

| Categoría | Población `dev` / total | Veredictos en muestra `dev` ($n = 60$) | Hallazgo principal |
| :--- | ---: | :--- | :--- |
| `dangling` | 566 / 1.358 | `1 VP (1,7 %)`, `3 OE (5,0 %)`, `56 FP (93,3 %)` | Dominada por errores sistemáticos de atribución y contexto modificativo |
| `inactive` | 6.042 / 11.474 | `27 VP_OE (45,0 %; ~53,7 % ponderado)`, `33 FP (55,0 %; ~46,3 % ponderado)` | `inactive_law` presentó `0/10 VP_OE (100 % FP)` |
| `duplicate` | 528 / 864 | `2 VP (3,3 %)`, `57 OE (95,0 %)`, `1 FP (1,7 %)` | Casi todo documentos compuestos (21 anexos, 20 norma aprobatoria + texto, 9 reglamento + ITC, 7 convenio + acuerdo); 1 FP por bloque derogado no detectado (`BOE-A-1963-5030`, `a3`) |
| `unresolved` | 44.597 / 85.161 | `16 VP_OK (26,7 %)`, `3 FP_NOISE (5,0 %)`, `41 FN_RESOLVABLE (68,3 %)` | Gran margen de resolución segura (15 autorreferencias «este Reglamento/Orden/Estatuto», 6 alias canónicos) |

### 4.2. Correcciones aplicadas en `tools/parse_boe.py` a partir de `dev`

A partir exclusivamente del análisis de `dev`, se corrigieron los siguientes patrones sistemáticos:

- **Contextos modificativos y entrecomillados (`19/60` en `dangling`):** los deícticos («esta/presente ley», «este código») dentro de redacciones modificativas o comillas angulares dejan de atribuirse a la norma modificadora.
- **Reglamentos y leyes habilitantes (`7/60` en `dangling`):** las construcciones del tipo «Reglamento de la Ley X aprobado por Real Decreto Y» se resuelven al Real Decreto Y y no a la Ley X.
- **Canónicos, abreviaturas y siglas (`8/60` + `2/60` + `2/60` en `dangling`; `6/60` en `unresolved`):** incorporación de alias canónicos ausentes, separación de referencias a la LEC de 1881, reconocimiento de `RD-L`, `Decreto N/YYYY` y siglas habituales (`LOTT`, `TRLA`, `RDPH`) sin repliegue indebido a la norma origen, y resolución de autorreferencias («este Reglamento/Orden/Estatuto», `15/60` en `unresolved`).
- **Cláusulas de reforma y límites de ventana (`5/60` + `4/60` en `dangling`):** corte de la ventana de búsqueda de `160` caracteres en fronteras de cláusula o siguiente artículo y exclusión de atribuciones erróneas en «en la redacción dada por».
- **Normalización XML y sintaxis de designaciones (`4/60` + `2/60` + `2/60` + `1/60` en `dangling`):** concatenación limpia de etiquetas `<span>` inline que partían palabras (`Real De creto-ley`), coma tras `Ley Orgánica,`, designaciones límite (`Art 158-159`, `Artículo único`, ordinal ausente, `. dos`), eliminación de `\b` tras paréntesis de cierre en `EU_MENTION_RE`, filtrado de homónimos autonómicos (País Vasco) y validación de la fecha `de <día> de <mes>` en homónimos.
- **Vigencia de bloques y origen de citas (`inactive` y `duplicate`):** detección de derogaciones parentéticas del tipo «(Derogado) Se deroga por…» en `block_inactive` (`+4.768` bloques inactivos detectados, eliminando el FP de `BOE-A-1963-5030` `a3`), exclusión de citas emitidas desde bloques caducados de normas vigentes, tratamiento correcto de comas de apartado en singular (`artículo 34, 2,`) y protección de disposiciones propias no cualificadas frente a normas mencionadas después.

### 4.3. Comparativa global del corpus: antes vs. después de la limpieza

| Métrica | Antes | Después | Variación |
| :--- | ---: | ---: | ---: |
| **Normas estatales** (vigentes / derogadas / anuladas / vigencia agotada) | 8.878 (6.865 / 1.579 / 16 / 418) | 8.878 (6.865 / 1.579 / 16 / 418) | 0 (`0` errores descarga, `0` sin `<analisis>`) |
| **Bloques totales** | 294.527 | 294.527 | 0 |
| Bloques activos / inactivos | 287.843 / 6.684 | 283.075 / 11.452 | −4.768 / +4.768 |
| **Duplicados de preceptos** (únicos / apariciones) | 864 / 2.635 | 854 / 2.614 | −10 / −21 |
| Cabeceras jerárquicas duplicadas (únicas / apariciones) | 4.018 / 15.060 | 4.018 / 15.060 | 0 / 0 |
| **Capa A (`/analisis`) total** | 73.863 | 73.863 | 0 |
| **Capa B (articulado vigente) total** | 301.119 | 298.383 | −2.736 (−0,9 %) |
| Capa B · `valid` | 154.300 | 159.302 | +5.002 (+3,2 %) |
| Capa B · `dangling` | 1.358 | 506 | **−852 (−62,7 %)** |
| Capa B · `inactive_block` | 1.904 | 3.491 | +1.587 (+83,4 %) |
| Capa B · `inactive_law` | 69 | 36 | **−33 (−47,8 %)** |
| Capa B · `inactive_law_block` | 9.501 | 9.332 | −169 (−1,8 %) |
| Capa B · `outgoing_from_inactive_law` | 48.826 | 48.743 | −83 (−0,2 %) |
| Capa B · `unresolved_ambiguous` | 45.157 | 45.209 | +52 (+0,1 %) |
| Capa B · `unresolved_external` | 40.004 | 31.764 | **−8.240 (−20,6 %)** |
| **Obligaciones únicas verificadas en Lean 4** | 60.887 | 63.062 | +2.175 (+3,6 %) |
| `valid` / `inactive_law` / `inactive_law_block` | 53.070 / 1.428 / 3.419 | 54.901 / 1.427 / 3.373 | +1.831 / −1 / −46 |
| `inactive_block` / `dangling` / `duplicate` | 1.030 / 1.076 / 864 | 2.058 / 449 / 854 | +1.028 / −627 / −10 |
| **Teoremas comprobados con `#print axioms` limpios** | 2.478 (2.440 + 38) | **2.603 (2.565 + 38)** | +125 (`100 %` limpios) |

---

## 5. Precisión medida en la muestra reservada *holdout*

Tras cerrar los cambios y regenerar por completo los resultados, se generó y auditó el lote reservado *holdout* ($n = 60$ por categoría, `240` casos sobre `163` normas nunca vistas).

### 5.1. Resumen comparativo en *holdout* ($n = 60$ por categoría)

| Categoría | Población *holdout* / total | Métrica principal en muestra | IC 95 % Wilson (muestra) | Estimación poblacional / detalle |
| :--- | ---: | :--- | :--- | :--- |
| `dangling` | 376 / 506 | `6 VP (10,0 %)`, `5 OE (8,3 %)`, `49 FP (81,7 %)` | VP: `[4,7 %, 20,1 %]` · VP+OE: `[10,6 %, 29,9 %]` | `11/60 (18,3 %)` fieles al texto; fenómeno rarísimo (`0,17 %` de Capa B) |
| `inactive` | 6.276 / 12.859 | `53 VP_OE (88,3 %)`, `7 FP (11,7 %)` | VP_OE: `[77,8 %, 94,2 %]` | **`97,8 %` VP_OE ponderado** (`2,2 %` FP); `0` errores de estado activo/inactivo |
| `duplicate` | 335 / 854 | `2 VP (3,3 %)`, `56 OE (93,3 %)`, `2 FP (3,3 %)` | VP+OE: `[88,6 %, 99,1 %]` · VP: `[0,9 %, 11,4 %]` | **`96,7 %`** fidelidad estructural; `0/60 FP` por bloques inactivos |
| `unresolved` | 37.499 / 76.973 | `39 VP_OK (65,0 %)`, `1 FP_NOISE (1,7 %)`, `20 FN_RESOLVABLE (33,3 %)` | VP_OK: `[52,4 %, 75,8 %]` | `18/30` en `ambiguous`, `21/30` en `external` |

---

### 5.2. Categoría `dangling` (citas sin destino en normas activas)

- **Resultados ($n = 60$, población *holdout* `376` / total `506`):**
  - **`6 VP (10,0 %)`**, IC 95 % Wilson `[4,7 %, 20,1 %]`.
  - **`5 OE (8,3 %)`**, IC 95 % Wilson `[3,6 %, 18,1 %]` (preceptos existentes pero embebidos sin `<bloque>` propio o en un bloque mal rotulado en el XML del BOE).
  - **`11 VP + OE (18,3 %)`**, IC 95 % Wilson `[10,6 %, 29,9 %]` (extracción y destino fieles al texto literal del BOE).
  - **`49 FP (81,7 %)`**, IC 95 % Wilson `[70,1 %, 89,4 %]`.
- **Desglose por estrato:**
  - `self=0 · artículo` (`41`): `2 VP`, `4 OE`, `35 FP`.
  - `self=0 · disposición` (`5`): `1 VP`, `0 OE`, `4 FP`.
  - `self=1 · artículo` (`13`): `3 VP`, `1 OE`, `9 FP`.
  - `self=1 · disposición` (`1`): `0 VP`, `0 OE`, `1 FP`.

**Honestidad metodológica: efecto de tasa base y sensibilidad de criterio.**

1. **Efecto de tasa base.** Las `506` citas `dangling` representan únicamente el **`0,17 %`** de las `298.383` citas extraídas en Capa B. En un fenómeno tan infrecuente, incluso una tasa de error residual del extractor de alrededor del `0,15 %` sobre el total de citas basta para generar varios centenares de falsos positivos y dominar numéricamente la cola `dangling`, aun cuando la limpieza redujo el volumen en un `62,7 %` y multiplicó por seis la tasa de verdaderos positivos frente a `dev` (de `1,7 %` a `10,0 %`).
2. **Matiz de criterio.** Los `6 VP` corresponden a citas publicadas literalmente en el BOE que no resuelven por una errata de numeración o de norma en el texto oficial. Si se adoptase un criterio más estricto que exigiera «ningún precepto pretendido identificable por un jurista», esos 6 casos pasarían a FP; por el contrario, bajo el criterio literal de resolución estructural del texto publicado, son hallazgos auténticos verificados.
3. **Principales patrones de FP residuales en *holdout*:** artículo propio atribuido a una norma mencionada después en la frase (`9/60`), citas a la LEC de 1881 sin fecha explícita resueltas a la LEC 1/2000 (`8/60`), citas a un Reglamento resueltas a su Ley sin fórmula «aprobado por» (`7/60`), referencias en texto modificado o entrecomillado (`6/60`) y disposiciones transitorias o finales internas atribuidas a otra norma (`5/60`).

**Ejemplos reales verificados de `VP` (erratas publicadas en el BOE):**

- **[BOE-A-2010-10544](https://www.boe.es/buscar/act.php?id=BOE-A-2010-10544)** (Texto refundido de la Ley de Sociedades de Capital), bloque `a2-3` (*Artículo 20 bis*) → cita el `artículo 26 bis`, inexistente en la ley (errata real publicada; debe entenderse artículo 22 bis).
- **[BOE-A-2003-20254](https://www.boe.es/buscar/act.php?id=BOE-A-2003-20254)** (Ley 33/2003, del Patrimonio de las Administraciones Públicas), bloque `a37` (*Artículo 37*) → cita el `artículo 206 de esta Ley` cuando la LPAP concluye en el artículo 197 (errata real; corresponde al artículo 206 de la Ley Hipotecaria).
- **[BOE-A-2012-10385](https://www.boe.es/buscar/act.php?id=BOE-A-2012-10385)** (Ley 6/2012), bloque `da` (*Disposición adicional*) → cita el `artículo 43 de esta ley` cuando la norma consta solo de 5 bloques (`aunico`; errata por el artículo 43.8 bis de la Ley 7/2010).
- **[BOE-A-2015-13437](https://www.boe.es/buscar/act.php?id=BOE-A-2015-13437)** (Real Decreto 1088/2015), bloque `dftercera` (*Disposición final tercera*) → cita la `disposición adicional décima` de **[BOE-A-2015-8146](https://www.boe.es/buscar/act.php?id=BOE-A-2015-8146)** (Ley 21/2015), que solo dispone de 6 disposiciones adicionales (corresponde a la DA 10.ª de la Ley 43/2003, de Montes).
- **[BOE-A-2015-13208](https://www.boe.es/buscar/act.php?id=BOE-A-2015-13208)** (Real Decreto 1085/2015, muestra `dev`), bloque `da` (*Disposición adicional décima*) → cita el inexistente `artículo 3 quater` del propio real decreto.

---

### 5.3. Categoría `inactive` (citas a normas o bloques inactivos)

- **Resultados ($n = 60$, población *holdout* `6.276` / total `12.859`):**
  - **`53 VP_OE (88,3 % en muestra)`**, IC 95 % Wilson `[77,8 %, 94,2 %]`, **`7 FP (11,7 %)`**.
  - **Estimación ponderada poblacional** (aplicando los pesos reales de la población *holdout* para corregir la sobremuestra obligatoria de `inactive_law`): **`97,8 % VP_OE`** y **`2,2 % FP`**.

| Subcategoría | Población *holdout* (peso) | Muestra ($n$) | `VP_OE` | Precisión en subcategoría (IC 95 % Wilson) | `FP` |
| :--- | ---: | ---: | ---: | :--- | ---: |
| `inactive_block` | 1.628 (25,94 %) | 13 | 12 | `92,3 %` `[66,7 %, 98,6 %]` | 1 |
| `inactive_law` | 19 (0,30 %) | 10 | 4 | `40,0 %` `[16,8 %, 68,7 %]` | 6 |
| `inactive_law_block` | 4.629 (73,76 %) | 37 | **37** | **`100,0 %`** `[90,6 %, 100,0 %]` | 0 |
| **Total / ponderado** | **6.276 (100,00 %)** | **60** | **53** | `88,3 %` muestra · **`97,8 %` ponderado** | **7** |

- **Desglose funcional de los `53 VP_OE`:**
  - `remision_viva`: `33` (`55,0 %` de la muestra / `61,9 %` ponderado).
  - `mandato_modificativo`: `14` (`23,3 %` de la muestra / `27,9 %` ponderado).
  - `derogatoria_transitoria`: `6` (`10,0 %` de la muestra / `8,0 %` ponderado).

**Nota de honestidad:** los `7 FP` residuales (6 en el estrato minúsculo `inactive_law` y 1 en `inactive_block`) son exclusivamente errores de atribución de norma; hubo **`0` casos** en que un bloque o norma realmente vigente fuera clasificado erróneamente como inactivo. Asimismo, buena parte de las `remision_viva` apunta a leyes históricas sustituidas por textos refundidos o sucesores (Ley 30/1992 → Ley 39/2015, Estatuto de los Trabajadores de 1995 → 2015, TRLGSS de 1994 → 2015): constituyen observaciones estructurales neutras, no necesariamente defectos jurídicos ni lagunas normativas.

**Ejemplos verificados en *holdout*:**

- **[BOE-A-2014-3376](https://www.boe.es/buscar/act.php?id=BOE-A-2014-3376)** (`a4`) → **[BOE-A-2000-24019](https://www.boe.es/buscar/act.php?id=BOE-A-2000-24019)**, artículo 86 (`inactive_block`, «(Derogado)» desde el 12-02-2026).
- **[BOE-A-2001-24964](https://www.boe.es/buscar/act.php?id=BOE-A-2001-24964)** (`a13`) → **[BOE-A-1985-12978](https://www.boe.es/buscar/act.php?id=BOE-A-1985-12978)** (LODE), artículo 49 (`inactive_block`, «(Derogado)»).
- **[BOE-A-2012-15715](https://www.boe.es/buscar/act.php?id=BOE-A-2012-15715)** (`a16`) → **[BOE-A-1992-26318](https://www.boe.es/buscar/act.php?id=BOE-A-1992-26318)** (Ley 30/1992, derogada), artículo 15 (`inactive_law_block`).
- **[BOE-A-2004-6426](https://www.boe.es/buscar/act.php?id=BOE-A-2004-6426)** (`a3`) → **[BOE-A-2003-6488](https://www.boe.es/buscar/act.php?id=BOE-A-2003-6488)** (Real Decreto 372/2003, derogado el 10-10-2024), artículo 3 (`inactive_law_block`).

---

### 5.4. Categoría `duplicate` (designaciones de precepto duplicadas en normas activas)

- **Resultados ($n = 60$, población *holdout* `335` / total `854`):**
  - **`2 VP (3,3 %)`**, IC 95 % Wilson `[0,9 %, 11,4 %]` (duplicados genuinos en el mismo cuerpo normativo por errata de rotulación publicada en el BOE).
  - **`56 OE (93,3 %)`**, IC 95 % Wilson `[84,1 %, 97,4 %]` (documentos compuestos publicados bajo un único identificador BOE).
  - **Fidelidad estructural (`VP + OE`):** **`58/60 (96,7 %)`**, IC 95 % Wilson `[88,6 %, 99,1 %]`.
  - **`2 FP (3,3 %)`**, IC 95 % Wilson `[0,9 %, 11,4 %]` — ambos por sufijo de letra pegado al número (`Artículo 7a` y `Artículo 29a` en **[BOE-A-1970-957](https://www.boe.es/buscar/act.php?id=BOE-A-1970-957)**), con **`0/60 FP` por bloques inactivos**.
- **Anatomía de los `56 OE` (documentos compuestos del BOE):**
  - `44 OE-A`: norma aprobatoria + texto aprobado (por ejemplo, real decreto que aprueba un reglamento o texto refundido).
  - `10 OE-C`: anexos con articulado propio.
  - `1 OE-B`: convenio internacional + protocolo.
  - `1 OE-D`: reglamento + instrucción técnica complementaria (ITC).

**Ejemplos reales verificados de `VP` (erratas de rotulación en el BOE):**

- **[BOE-A-2017-12902](https://www.boe.es/buscar/act.php?id=BOE-A-2017-12902)** (Ley 9/2017, de Contratos del Sector Público, *holdout*): dos bloques activos consecutivos rotulados «Disposición adicional quincuagésima séptima» (`da-57` y `da-58`, este último con `[sic]` editorial del propio BOE, seguido inmediatamente por la 59.ª).
- **[BOE-A-2006-22865](https://www.boe.es/buscar/act.php?id=BOE-A-2006-22865)** (Ley 42/2006, PGE 2007, *holdout*): dos bloques activos rotulados «Disposición adicional quinta» (`daquinta` y `daquinta-2`, el segundo situado entre la 24.ª y la 26.ª).
- **[BOE-A-2013-10861](https://www.boe.es/buscar/act.php?id=BOE-A-2013-10861)** (Orden ESS/1897/2013, `dev`): dos bloques activos rotulados «Disposición final segunda» (`df-2` y `df-3`).
- **[BOE-A-1996-4945](https://www.boe.es/buscar/act.php?id=BOE-A-1996-4945)** (Real Decreto 145/1996, `dev`): dos bloques activos rotulados «Disposición adicional segunda» (`dasegunda` y `dasegunda-2`).

---

### 5.5. Categoría `unresolved` (citas sin resolución automática)

- **Resultados ($n = 60$: `30` `unresolved_ambiguous` + `30` `unresolved_external`; población *holdout* `37.499` / total `76.973`):**
  - **`39 VP_OK (65,0 %)`**, IC 95 % Wilson `[52,4 %, 75,8 %]` (`18/30` en `ambiguous` y `21/30` en `external`), frente al `26,7 %` en `dev` pre-limpieza.
  - **`1 FP_NOISE (1,7 %)`**, IC 95 % Wilson `[0,3 %, 8,9 %]` (una tabla o anexo de códigos).
  - **`20 FN_RESOLVABLE (33,3 %)`**, IC 95 % Wilson `[22,7 %, 45,9 %]` (`11/30` en `ambiguous` y `9/30` en `external`).

La mayoría de los `FN_RESOLVABLE` obedece a una decisión conservadora deliberada: abstenerse de resolver citas dentro de texto entrecomillado o modificativo para no introducir falsos `dangling`, junto con expresiones como «la Ley» en reglamentos y alias normativos poco frecuentes.

---

## 6. Límites conocidos y recomendaciones de lectura de los CSV

### 6.1. Límites conocidos del corpus y del extractor

- **Cobertura del corpus:** las `8.878` normas corresponden exclusivamente a la legislación consolidada **estatal** publicada en la API del BOE a fecha `2026-12-12T21:09:49Z`. Las normas autonómicas, forales, locales, de la Unión Europea, convenios no consolidados y normativa histórica fuera de ese subconjunto figuran necesariamente como destinos externos (`external_not_in_corpus` en Capa A o `unresolved_external` en Capa B).
- **Documentos compuestos en un único XML:** el BOE publica bajo un solo identificador la norma aprobatoria y el texto refundido, reglamento o anexo aprobado; sus numeraciones independientes no se separan artificialmente en subdocumentos, lo que explica el `93,3 %` de `OE` en `duplicate`.
- **Casos residuales de prosa compleja:** las citas sin fecha a la LEC de 1881, las menciones sin fórmula «aprobado por» entre un reglamento y su ley, las enumeraciones con múltiples normas en la misma frase y los sufijos de letra pegados al número (`Artículo 7a`) siguen generando falsos positivos residuales.

### 6.2. ¿Cómo leer cada archivo CSV de `results/` sin sobreinterpretarlo?

- **[`results/dangling-refs.csv`](results/dangling-refs.csv) (`506` filas):** utilícese como **lista priorizada de candidatos**, nunca como un catálogo directo de `506` errores legales. Por el efecto de tasa base, alrededor del `10,0 %` (`[4,7 %, 20,1 %]`) son erratas reales publicadas en el BOE y otro `8,3 %` son peculiaridades estructurales del XML, mientras que cerca del `81,7 %` siguen siendo falsos positivos del extractor. Conviene revisar primero las autorreferencias (`source_boe_id == target_boe_id`, donde la tasa de `VP` en *holdout* fue superior) y contrastar siempre el enlace `boe_url`.
- **[`results/inactive-refs.csv`](results/inactive-refs.csv) (`12.859` filas):** presenta una precisión ponderada muy alta (**`97,8 %`**). Aun así, debe leerse como un mapa de **observaciones estructurales**: distingue mediante la columna `category` entre remisiones a bloques derogados de normas vigentes (`inactive_block`: `3.491`), remisiones a bloques de leyes derogadas (`inactive_law_block`: `9.332`) y remisiones a leyes inactivas sin bloque localizado (`inactive_law`: `36`, estrato con mayor proporción de FP). Antes de calificar una fila como anomalía normativa, compruébese en `quote` y `boe_url` si se trata de una remisión viva, de un mandato modificativo histórico o de una cláusula derogatoria/transitoria.
- **[`results/duplicate-designations.csv`](results/duplicate-designations.csv) (`854` filas):** refleja con `96,7 %` de fidelidad la existencia de dos o más bloques activos con la misma designación bajo un mismo `boe_id`. En más del `93 %` de las filas corresponde a documentos compuestos del BOE (norma aprobatoria + texto aprobado o anexos); las auténticas erratas de rotulación del BOE (`~3,3 %`) suelen reconocerse inspeccionando `xml_block_ids` consecutivos o disposiciones adicionales/finales duplicadas dentro de la misma sección.
- **[`results/capa-a-inactive.csv`](results/capa-a-inactive.csv) (`5.014` filas):** recoge exclusivamente relaciones oficiales de `<analisis>` (Capa A) entre una norma estatal vigente y otra norma estatal inactiva. Refleja metadatos de vigencia y relación publicados por el BOE, no citas extraídas por heurística textual.
- **[`results/unresolved-refs.csv.gz`](results/unresolved-refs.csv.gz) (`76.973` filas):** documenta de forma transparente todas las citas de Capa B que el extractor prefirió no resolver (`45.209` ambiguas y `31.764` externas), junto con el motivo en la columna `reason`. Es útil para auditar la cobertura y evitar la ilusión de completitud.
