# Verificación formal y auditoría de precisión

Este documento detalla qué demuestra el kernel de Lean 4 en `lean-derecho-espanol`, qué queda fuera de la garantía formal, cómo se separan las capas del corpus oficial del Boletín Oficial del Estado (BOE) y cuál es la precisión medida empíricamente sobre una muestra reservada (*holdout*, con 0 normas de origen compartidas con el lote de ajuste).

- **Fuente de verdad:** API oficial de Datos Abiertos del BOE (legislación consolidada estatal, `8.878` normas).
- **Fecha de corte del corpus:** `2026-12-12T21:09:49Z`.
- **Toolchain verificada:** `leanprover/lean4:v4.36.0` (Lean 4 core puro, sin Mathlib).
- **Resumen legible por máquina:** [`results/audit-summary.json`](results/audit-summary.json).

---

## 1. Qué demuestra realmente el kernel de Lean 4 (y qué no)

Separar con exactitud la frontera entre lo demostrado mecánicamente por el kernel de Lean 4 y lo comprobado o inferido en Python es esencial para interpretar los resultados sin sobrelecturas.

### 1.1. Garantías formales del núcleo (`EsLaw/*` y `Gen/*`)

El núcleo formal está compuesto por cuatro módulos escritos a mano (`EsLaw/Basic.lean`, `EsLaw/Index.lean`, `EsLaw/Faults.lean` y `EsLaw/Verify.lean`, reexportados por `EsLaw.lean`) y por `1.776` módulos generados de forma determinista (`888` *shards* de índice en `Gen/Index/Shard_*.lean` y `888` *shards* de pruebas en `Gen/Proofs/Shard_*.lean`).

1. **Sin texto legal ni `String` en el kernel.** Normas, designaciones estructurales y estados de vigencia se codifican como enteros naturales compactos (`Nat`):
   - `LawId := Nat`: índice denso por norma consolidada.
   - `DesigCode := Nat` (48 bits empaquetados por `encodeDesig` en `EsLaw/Basic.lean`: `kind` en 4 bits, `num` en 16 bits, `suffix` en 8 bits, `sub` en 12 bits y `letter` en 8 bits), con inyectividad demostrada en `encodeDesig_injective` y proyecciones verificadas (`desigKind_encode`, `desigNum_encode`, `desigSuffix_encode`, `desigSub_encode`, `desigLetter_encode`).
   - `BlockEntry := Nat` (49 bits empaquetados por `packBlock`: `desig * 2` para bloques activos y `desig * 2 + 1` para bloques inactivos), con equivalencias demostradas (`eq_active_pack_iff`, `eq_inactive_pack_iff`, `ne_active_pack_iff`, `ne_both_packs_iff`).
2. **Partición completa por norma (`LawPartition`).** En `EsLaw/Index.lean`, cada norma se representa como su partición de bloques existentes al corte (activos o derogados, excluidos los de entrada en vigor futura) troceada en listas pequeñas (`chunks : List (List BlockEntry)`), junto con su estado vital (`LawStatus`: `active`, `repealed`, `annulled`, `expired`). El lema `LawPartition.getBlock?_mem` enlaza cualquier acceso por coordenadas `(chunkIdx, blockIdx)` con la pertenencia real `HasBlock`.
3. **Proposiciones semánticas y exclusión mutua (`EsLaw/Faults.lean`).** El núcleo define seis predicados sobre `LawPartition`:
   - `ValidRef`: norma activa con un bloque activo de la designación citada (en Capa B, las remisiones a apartados y letras se normalizan al bloque contenedor del precepto).
   - `InactiveLawRef`: norma destino inactiva (derogada, anulada o de vigencia agotada).
   - `InactiveLawBlockRef`: norma destino inactiva que contiene un bloque con la designación citada.
   - `InactiveBlockRef`: norma activa que contiene un bloque inactivo de la designación citada **y** ningún bloque activo con esa misma designación en toda su partición `p.chunks`.
   - `DanglingRef`: norma activa cuya partición `p.chunks` —es decir, los bloques con designación reconocida existentes al corte (activos o derogados)— no contiene ningún bloque (ni activo ni inactivo) con la designación citada. Quedan fuera de `p.chunks` los `21.648` bloques sin designación reconocida, los `180` bloques no estructurales (`skipped_blocks_total = 21.828`) y los `1.034` bloques con entrada en vigor posterior al corte (`−1.030` bloques efectivos respecto al corte de la auditoría, pues `4` carecían ya de designación reconocida; `0` bloques sin versión).
   - `DuplicateDesig`: norma activa con dos posiciones distintas `(c1, i1) ≠ (c2, i2)` que albergan bloques activos con la misma designación.

   **Alcance exacto de la exclusión mutua:** seis teoremas de `EsLaw/Faults.lean` (`not_valid_and_inactiveLaw`, `not_valid_and_inactiveBlock`, `not_valid_and_dangling`, `not_inactiveBlock_and_dangling`, `not_inactiveBlock_and_inactiveLaw`, `not_dangling_and_inactiveLaw`) demuestran la exclusión mutua por pares únicamente entre los **4** predicados de resultado de resolución (`ValidRef`, `InactiveLawRef`, `InactiveBlockRef`, `DanglingRef`). En cambio, `InactiveLawBlockRef → InactiveLawRef` es una implicación (no exclusión) y `DuplicateDesig` pertenece a otra familia que puede coexistir con `ValidRef`. La clasificación exhaustiva y excluyente de todas las citas del corpus en categorías la verifica la comprobación contable en Python (`tools/verify_build.py`).
4. **Comprobadores computables y puentes de corrección (`EsLaw/Verify.lean`).** Cada clase de obligación dispone de un comprobador booleano sin sobrecarga de clases de tipos y de su teorema puente de corrección:
   - Comprobación de estado en $O(1)$: `checkInactiveLawRef_sound`.
   - Testigos locales por recorrido de lista con `getBlock?`: `checkValidRef_sound` y `checkInactiveLawBlockRef_sound` en $O(\text{chunkIdx} + \text{blockIdx})$, y `checkDuplicateDesig_sound` en $O(c_1 + i_1 + c_2 + i_2)$.
   - Recorrido exhaustivo sobre la partición `p.chunks` de la norma destino: `checkInactiveBlockRef_sound` (vía `chunksHaveNoEntry_sound`) y `checkDanglingRef_sound` (vía `chunksHaveNoDesig_sound`).
   - Combinadores por lotes (`checkValidBatch_sound`, `checkInactiveLawBatch_sound`, `checkInactiveLawBlockBatch_sound`, `checkInactiveBlockBatch_sound`, `checkDanglingBatch_sound`, `checkDuplicateBatch_sound`) descargados en los *shards* generados mediante `decide +kernel` en lotes acotados.
5. **Integridad de la compilación, testigos y axiomas.** La comprobación integral (`tools/verify_build.py`) verifica sobre la compilación completa:
   - **`62.684` obligaciones únicas demostradas** (`54.523` `valid`, `1.427` `inactive_law`, `3.373` `inactive_law_block`, `2.058` `inactive_block`, `449` `dangling` y `854` `duplicate`).
   - **Correspondencia uno a uno de enunciados y testigos:** valida cada teorema y cada testigo emitido en `Gen/Proofs/*` frente a `src-data/parsed_corpus.json`, rechazando pruebas triviales o testigos duplicados/inconsistentes.
   - **`2.603/2.603` teoremas comprobados con `#print axioms` limpios** (`2.565` teoremas generados en `Gen/Proofs/*` + `38` teoremas públicos en `EsLaw/*`), usando exclusivamente axiomas estándar del núcleo de Lean (`propext`, `Classical.choice`, `Quot.sound`), sin `sorryAx`, `Lean.ofReduceBool` ni `Lean.trustCompiler`.
   - **Cero atajos en código fuente y configuración:** `0` `sorry`, `0` `axiom`, `0` `native_decide`, `0` `maxHeartbeats 0` y `0` opciones `debug.skipKernelTC`.
   - **Compilación en frío (`lake build EsLaw Gen`):** `3.567` trabajos completados sin errores (registrado en [`results/build-log.txt`](results/build-log.txt); referencia de `302,82 s` en equipo de `6` núcleos).
6. **Frontera formal en el linter legislativo (`tools/lint_proyecto.py`).** El cálculo del impacto inverso (búsqueda de citas entrantes vigentes en el corpus estatal) y la composición secuencial de acciones sobre la misma ley —detectando colisiones intra-propuesta como doble `add` o doble `renumber`, y citas nuevas a preceptos derogados en la misma propuesta con código de salida `1`— se ejecutan en Python; a continuación, el kernel de Lean 4 demuestra en menos de un segundo los predicados semánticos sobre las particiones pre y post-reforma afectadas.

### 1.2. Qué NO demuestra el kernel de Lean 4

La garantía formal se aplica **sobre el modelo estructurado extraído del XML del BOE** (`src-data/parsed_corpus.json`). En consecuencia, el kernel de Lean 4 **no demuestra**:

- Que `tools/parse_boe.py` haya extraído el 100 % de las remisiones presentes en la prosa jurídica en castellano ni que cada cita extraída corresponda a una referencia normativa real.
- Que la atribución de una cita a una norma concreta (por ejemplo, al desambiguar «esta Ley», una sigla o un reglamento frente a su ley habilitante) coincida con la intención del legislador.
- Que las heurísticas de clasificación de bloques inactivos o la codificación de encabezados XML reflejen sin error toda la casuística editorial del BOE, ni lo ocurrido en bloques excluidos de `p.chunks` (`21.648` sin designación reconocida, `180` no estructurales y `1.034` con vigencia futura posterior al corte).
- La validez jurídica, la derogación tácita o la interpretación doctrinal de ningún precepto: una cita a una ley sustituida o una designación duplicada entre norma aprobatoria y texto aprobado es una **observación estructural**, no necesariamente un defecto jurídico.

Precisamente para medir con rigor la calidad de esa capa heurística en Python se diseñó la auditoría manual con separación *dev*/*holdout* descrita en las secciones 3 a 5.

---

## 2. Separación de capas y exclusión estructural de notas editoriales

### 2.1. Dos capas estrictamente separadas

El pipeline mantiene separadas en todo momento las dos fuentes de relaciones que ofrece la API consolidada del BOE:

- **Capa A (`/analisis`):** relaciones normativas declaradas oficialmente por el BOE en el nodo `<analisis>` de cada norma. No se mezclan nunca con las citas extraídas del articulado. Total: **`73.863`** relaciones.
- **Capa B (texto consolidado al corte):** remisiones normativas extraídas del texto consolidado existente al corte en las normas estatales (las citas procedentes de normas inactivas se contabilizan aparte en `outgoing_from_inactive_law`). Total: **`296.854`** citas.

### 2.2. Exclusión estructural de notas editoriales y bloques no vigentes al corte

Las versiones consolidadas del BOE intercalan notas editoriales (avisos de derogación, sentencias del Tribunal Constitucional, cuadros de vigencia y citas históricas) y redacciones futuras con fecha de entrada en vigor posterior al corte. En `tools/parse_boe.py`, estas exclusiones se aplican **por estructura XML y metadatos de vigencia** antes de cualquier análisis textual:

- `version_text` y `_collect_text` omiten por completo los subárboles `<blockquote>` y cualquier elemento con clase en `NOTE_CLASSES` (`nota_pie`, `nota_pie_2`, `nota_inicial`, `textoCompleto`) o cuyo nombre de clase comience por `nota`.
- Se descartan los bloques completos con `id="no"` o cuyo atributo `tipo` pertenezca a `EXCLUDED_TIPOS` (`firma`, `nota_inicial`), así como bloques no estructurales (`180`) y sin designación reconocida (`21.648`; `skipped_blocks_total = 21.828`).
- `parse_boe.select_version` descarta los bloques cuya versión más antigua tiene fecha de vigencia posterior a `fecha_corte` (`2026-12-12T21:09:49Z`): **`1.034`** bloques futuros descartados (`−1.030` bloques efectivos respecto al corte de la auditoría, pues `4` ya carecían de designación reconocida; `0` bloques sin versión). De las `42` normas afectadas, `23` quedan con `0` bloques vigentes al corte (`96` normas con `0` bloques en total en el corpus, `69` de ellas vigentes).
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
| **Capa B** (texto consolidado) | `valid` | 157.960 | 53,21 % |
| | `dangling` | 506 | 0,17 % |
| | `inactive_block` | 3.490 | 1,18 % |
| | `inactive_law` | 36 | 0,01 % |
| | `inactive_law_block` | 9.331 | 3,14 % |
| | `outgoing_from_inactive_law` | 48.743 | 16,42 % |
| | `unresolved_ambiguous` | 45.151 | 15,21 % |
| | `unresolved_external` | 31.637 | 10,66 % |
| | **Total Capa B** | **296.854** | **100,00 %** |

---

## 3. Metodología de auditoría y separación estricta *dev* vs. *holdout*

Para evaluar la precisión real del extractor sin sobreajustar las reglas a los casos inspeccionados, se implementó un muestreador estratificado determinista en `tools/sample_audit.py` con las siguientes reglas:

1. **Partición disjunta por norma origen.** Cada norma se asigna de manera determinista a `dev` o a `holdout` mediante el último byte del resumen criptográfico de su identificador (`source_boe_id` en citas y `boe_id` en duplicados):

   ```text
   sha256("lean-derecho-espanol/auditoria-precision/v1:" + law_key)[-1] % 2
     -> 0: dev
     -> 1: holdout
   ```

   Como la asignación depende exclusivamente del identificador BOE de la norma origen, ninguna norma puede cambiar de partición al regenerar `results/`. La intersección verificada entre los lotes muestreados `dev` (`171` normas distintas en el corte inicial auditado; al re-ejecutar `tools/sample_audit.py --split dev` sobre los CSV publicados se obtienen `175` normas distintas) y `holdout` (`163` normas distintas en el lote auditado; `162` al remuestrear sobre los CSV publicados) es exactamente **`0` normas origen**, tanto globalmente como en cada una de las cuatro categorías.

   **Matiz de aislamiento sobre destinos XML compartidos:** la partición garantiza intersección `0` **por norma origen** (`source_boe_id`/`boe_id`), pero no aísla destinos XML compartidos. En la auditoría manual, `2` normas fueron consultadas como destino XML citado en casos de `dev` antes de aparecer como norma origen en `holdout`: **[BOE-A-2000-323](https://www.boe.es/buscar/act.php?id=BOE-A-2000-323)** (*Ley 1/2000, de Enjuiciamiento Civil*) y **[BOE-A-2007-7786](https://www.boe.es/buscar/act.php?id=BOE-A-2007-7786)** (*Ley Orgánica 4/2007, de modificación de la LOU*).
2. **Tamaño de muestra, poblaciones y estratificación.** Con semilla fija `--seed 20260401` y `--per-category 60`, se extrajeron **`240` casos en `dev`** y **`240` casos en `holdout`** (**`480` casos totales**), contrastados uno a uno contra el XML consolidado oficial del BOE. En las tablas y en [`results/audit-summary.json`](results/audit-summary.json) se distinguen explícitamente `population_split` (tamaño de la partición de muestreo) y `population_total` (suma del corpus completo en las 4 categorías auditadas):

   | Magnitud | Antes de las correcciones (`dev`) | Corte auditado en *holdout* | Versión publicada (sin futuros) |
   | :--- | ---: | ---: | ---: |
   | `population_split` (partición muestreada) | 51.733 (`dev`) | 44.486 (`holdout`) | 44.393 (`holdout`) |
   | `population_total` (4 categorías del corpus) | 98.857 | 91.192 | 91.005 |
   - Tope máximo de `3` casos por norma dentro de cada categoría (`PER_LAW_CAP = 3`) para evitar que una sola norma domine la muestra.
   - Cuota mínima de `10` casos para la subcategoría minoritaria `inactive_law` dentro de `inactive` (`INACTIVE_LAW_MIN_QUOTA = 10`), compensada después mediante ponderación poblacional por estratos.
   - Reparto equilibrado `30/30` entre `unresolved_ambiguous` y `unresolved_external`.
3. **Aislamiento temporal estricto del *holdout*.** El lote `holdout` **no se generó ni consultó** hasta haber completado todas las correcciones guiadas por `dev` en `tools/parse_boe.py`, re-parseado las `8.878` normas, compilado en frío `lake build EsLaw Gen` y re-exportado íntegramente `results/*`.
4. **Criterios de veredicto e intervalos de confianza.**
   - En `dangling` y `duplicate`: **VP** (verdadero positivo genuino: errata o fallo publicado en el BOE), **OE** (observación estructural fiel al texto consolidado del BOE, por ejemplo precepto embebido sin `<bloque>` propio o documento compuesto con norma aprobatoria y texto aprobado) y **FP** (falso positivo imputable al extractor).
   - En `inactive`: **VP_OE** (cita correctamente atribuida a una norma o bloque realmente inactivo en el BOE, desglosada en `remision_viva`, `derogatoria_transitoria` y `mandato_modificativo`) frente a **FP** (error de atribución o de estado).
   - En `unresolved`: **VP_OK** (abstención correcta porque la referencia es genuinamente ambigua o externa al corpus estatal), **FP_NOISE** (ruido léxico que no es una cita normativa) y **FN_RESOLVABLE** (falso negativo resoluble).
   - **Nota metodológica sobre los IC de Wilson:** para las proporciones principales se reportan intervalos de confianza binomiales de **Wilson al 95 %** ($z = 1,96$) bajo la aproximación estándar de muestreo aleatorio simple, si bien el diseño muestral real es estratificado y con tope de `3` casos por norma (`PER_LAW_CAP = 3`, muestreo por conglomerados acotado).

---

## 4. Falsos positivos sistemáticos detectados en *dev*, correcciones aplicadas y evolución del corpus

### 4.1. Diagnóstico inicial sobre la muestra `dev` (antes de las correcciones, $n = 60$ por categoría)

| Categoría | Población `dev` (`split`) / total corpus | Veredictos en muestra `dev` ($n = 60$) | Hallazgo principal |
| :--- | ---: | :--- | :--- |
| `dangling` | 566 / 1.358 | `1 VP (1,7 %)`, `3 OE (5,0 %)`, `56 FP (93,3 %)` | Dominada por errores sistemáticos de atribución y contexto modificativo |
| `inactive` | 6.042 / 11.474 | `27 VP_OE (45,0 %; ~53,7 % ponderado)`, `33 FP (55,0 %; ~46,3 % ponderado)` | `inactive_law` presentó `0/10 VP_OE (100 % FP)` |
| `duplicate` | 528 / 864 | `2 VP (3,3 %)`, `57 OE (95,0 %)`, `1 FP (1,7 %)` | Casi todo documentos compuestos (21 anexos, 20 norma aprobatoria + texto, 9 reglamento + ITC, 7 convenio + acuerdo); 1 FP por bloque derogado no detectado (`BOE-A-1963-5030`, `a3`) |
| `unresolved` | 44.597 / 85.161 | `16 VP_OK (26,7 %)`, `3 FP_NOISE (5,0 %)`, `41 FN_RESOLVABLE (68,3 %)` | Gran margen de resolución segura (15 autorreferencias «este Reglamento/Orden/Estatuto», 6 alias canónicos) |

### 4.2. Correcciones aplicadas en `tools/parse_boe.py`

A partir exclusivamente del análisis de `dev`, se corrigieron los siguientes patrones sistemáticos:

- **Contextos modificativos y entrecomillados (`19/60` en `dangling`):** los deícticos («esta/presente ley», «este código») dentro de redacciones modificativas o comillas angulares dejan de atribuirse a la norma modificadora.
- **Reglamentos y leyes habilitantes (`7/60` en `dangling`):** las construcciones del tipo «Reglamento de la Ley X aprobado por Real Decreto Y» se resuelven al Real Decreto Y y no a la Ley X.
- **Canónicos, abreviaturas y siglas (`8/60` + `2/60` + `2/60` en `dangling`; `6/60` en `unresolved`):** incorporación de alias canónicos ausentes, separación de referencias a la LEC de 1881, reconocimiento de `RD-L`, `Decreto N/YYYY` y siglas habituales (`LOTT`, `TRLA`, `RDPH`) sin repliegue indebido a la norma origen, y resolución de autorreferencias («este Reglamento/Orden/Estatuto», `15/60` en `unresolved`).
- **Cláusulas de reforma y límites de ventana (`5/60` + `4/60` en `dangling`):** corte de la ventana de búsqueda de `160` caracteres en fronteras de cláusula o siguiente artículo y exclusión de atribuciones erróneas en «en la redacción dada por».
- **Normalización XML y sintaxis de designaciones (`4/60` + `2/60` + `2/60` + `1/60` en `dangling`):** concatenación limpia de etiquetas `<span>` inline que partían palabras (`Real De creto-ley`), coma tras `Ley Orgánica,`, designaciones límite (`Art 158-159`, `Artículo único`, ordinal ausente, `. dos`), eliminación de `\b` tras paréntesis de cierre en `EU_MENTION_RE`, filtrado de homónimos autonómicos (País Vasco) y validación de la fecha `de <día> de <mes>` en homónimos.
- **Vigencia de bloques y origen de citas (`inactive` y `duplicate`):** detección de derogaciones parentéticas del tipo «(Derogado) Se deroga por…» en `block_inactive` (`+4.768` bloques inactivos detectados, eliminando el FP de `BOE-A-1963-5030` `a3`), exclusión de citas emitidas desde bloques caducados de normas vigentes, tratamiento correcto de comas de apartado en singular (`artículo 34, 2,`) y protección de disposiciones propias no cualificadas frente a normas mencionadas después.

Posteriormente, en una **corrección posterior del corte temporal**, se ajustó `parse_boe.select_version` para descartar los bloques cuya versión más antigua tiene fecha de vigencia posterior a `fecha_corte` (`1.034` bloques futuros descartados, reducción neta de `−1.030` bloques efectivos sobre `42` normas).

### 4.3. Evolución global del corpus: antes de las correcciones → corte auditado en *holdout* → versión publicada

| Métrica | Antes de las correcciones (`dev`) | Corte de la auditoría *holdout* | Versión publicada (`counts.json`) | Variación publicada vs. corte auditado |
| :--- | ---: | ---: | ---: | ---: |
| **Normas estatales** (vigentes / derogadas / anuladas / vigencia agotada) | 8.878 (6.865 / 1.579 / 16 / 418) | 8.878 (6.865 / 1.579 / 16 / 418) | **8.878** (6.865 / 1.579 / 16 / 418) | 0 (`0` errores descarga, `0` sin `<analisis>`) |
| **Bloques totales** | 294.527 | 294.527 | **293.497** | −1.030 (`1.034` futuros descartados) |
| Bloques activos / inactivos | 287.843 / 6.684 | 283.075 / 11.452 | **282.045 / 11.452** | −1.030 / 0 |
| **Duplicados de preceptos** (únicos / apariciones) | 864 / 2.635 | 854 / 2.614 | **854 / 2.614** | 0 / 0 |
| Cabeceras jerárquicas duplicadas (únicas / apariciones) | 4.018 / 15.060 | 4.018 / 15.060 | **4.005 / 15.018** | −13 / −42 |
| **Capa A (`/analisis`) total** | 73.863 | 73.863 | **73.863** | 0 |
| **Capa B (texto consolidado) total** | 301.119 | 298.383 | **296.854** | −1.529 |
| Capa B · `valid` | 154.300 | 159.302 | **157.960** | −1.342 |
| Capa B · `dangling` | 1.358 | 506 | **506** | 0 *(−3 futuros / +3 destino futuro)* |
| Capa B · `inactive_block` | 1.904 | 3.491 | **3.490** | −1 |
| Capa B · `inactive_law` | 69 | 36 | **36** | 0 |
| Capa B · `inactive_law_block` | 9.501 | 9.332 | **9.331** | −1 |
| Capa B · `outgoing_from_inactive_law` | 48.826 | 48.743 | **48.743** | 0 |
| Capa B · `unresolved_ambiguous` | 45.157 | 45.209 | **45.151** | −58 |
| Capa B · `unresolved_external` | 40.004 | 31.764 | **31.637** | −127 |
| **Obligaciones únicas verificadas en Lean 4** | 60.887 | 63.062 | **62.684** | −378 |
| `valid` / `inactive_law` / `inactive_law_block` | 53.070 / 1.428 / 3.419 | 54.901 / 1.427 / 3.373 | **54.523 / 1.427 / 3.373** | −378 / 0 / 0 |
| `inactive_block` / `dangling` / `duplicate` | 1.030 / 1.076 / 864 | 2.058 / 449 / 854 | **2.058 / 449 / 854** | 0 / 0 / 0 |
| **Teoremas comprobados con `#print axioms` limpios** | 2.478 (2.440 + 38) | 2.603 (2.565 + 38) | **2.603 (2.565 + 38)** | 0 (`100 %` limpios) |

---

## 5. Precisión medida en la muestra reservada *holdout*

Tras cerrar la limpieza guiada por `dev`, se generó y auditó manualmente el lote reservado *holdout* ($n = 60$ por categoría, `240` casos sobre `163` normas de origen distintas, sin solapamiento de origen con `dev`).

**Impacto del filtro posterior de bloques con vigencia futura sobre la muestra *holdout*:** al regenerar la muestra *holdout* sobre los CSV publicados (`1.034` bloques futuros descartados, `−1.030` efectivos), **`238` de las `240` filas (`99,17 %`) son idénticas** al lote auditado y solo **cambian `2` filas (`0,83 %`)**, que no se han re-auditado:
- En `dangling`: sale `BOE-A-2026-24928` (`dd`) y entra `BOE-A-2021-21653` (`a1-11`).
- En `unresolved`: sale `BOE-A-2026-19849` (`a5`) y entra `BOE-A-2010-11157` (`dfcuaa`).

Las poblaciones actuales del split *holdout* / corpus completo tras el filtro de futuros son `377 / 506` en `dangling`, `6.275 / 12.857` en `inactive`, `335 / 854` en `duplicate` y `37.406 / 76.788` en `unresolved` (`162` normas distintas al remuestrear sobre los CSV publicados). Los veredictos detallados a continuación corresponden a los `240` casos del lote *holdout* auditado (`238/240` vigentes sin cambios).

### 5.1. Resumen comparativo en *holdout* ($n = 60$ por categoría)

| Categoría | Población *holdout* (`split`) / corpus actual *(lote auditado)* | Métrica principal en muestra | IC 95 % Wilson (muestra)* | Estimación poblacional / detalle |
| :--- | ---: | :--- | :--- | :--- |
| `dangling` | 377 / 506 *(376 / 506)* | `6 VP (10,0 %)`, `5 OE (8,3 %)`, `49 FP (81,7 %)` | VP: `[4,7 %, 20,1 %]` · VP+OE: `[10,6 %, 29,9 %]` | `11/60 (18,3 %)` fieles al texto; fenómeno rarísimo (`0,17 %` de Capa B) |
| `inactive` | 6.275 / 12.857 *(6.276 / 12.859)* | `53 VP_OE (88,3 %)`, `7 FP (11,7 %)` | VP_OE: `[77,8 %, 94,2 %]` | **`97,8 %` VP_OE ponderado** (`2,2 %` FP); `0` errores de estado activo/inactivo |
| `duplicate` | 335 / 854 *(335 / 854)* | `2 VP (3,3 %)`, `56 OE (93,3 %)`, `2 FP (3,3 %)` | VP+OE: `[88,6 %, 99,1 %]` · VP: `[0,9 %, 11,4 %]` | **`96,7 %`** fidelidad estructural; `0/60 FP` por bloques inactivos |
| `unresolved` | 37.406 / 76.788 *(37.499 / 76.973)* | `39 VP_OK (65,0 %)`, `1 FP_NOISE (1,7 %)`, `20 FN_RESOLVABLE (33,3 %)` | VP_OK: `[52,4 %, 75,8 %]` | `18/30` en `ambiguous`, `21/30` en `external` |

*\*Intervalos binomiales de Wilson al 95 % calculados bajo aproximación de muestreo aleatorio simple; el diseño real es estratificado y con tope `PER_LAW_CAP = 3` casos por norma.*

---

### 5.2. Categoría `dangling` (citas sin destino en normas activas)

- **Resultados ($n = 60$, población *holdout* actual `377` / corpus `506`; lote auditado `376` / `506`, `59/60` filas idénticas):**
  - **`6 VP (10,0 %)`**, IC 95 % Wilson `[4,7 %, 20,1 %]`.
  - **`5 OE (8,3 %)`**, IC 95 % Wilson `[3,6 %, 18,1 %]` (preceptos existentes pero embebidos sin `<bloque>` propio o en un bloque mal rotulado en el XML del BOE).
  - **`11 VP + OE (18,3 %)`**, IC 95 % Wilson `[10,6 %, 29,9 %]` (extracción y destino fieles al texto literal del BOE).
  - **`49 FP (81,7 %)`**, IC 95 % Wilson `[70,1 %, 89,4 %]`.
- **Desglose por estrato:**
  - `self=0 · artículo` (`41`): `2 VP`, `4 OE`, `35 FP`.
  - `self=0 · disposición` (`5`): `1 VP`, `0 OE`, `4 FP`.
  - `self=1 · artículo` (`13`): `3 VP`, `1 OE`, `9 FP`.
  - `self=1 · disposición` (`1`): `0 VP`, `0 OE`, `1 FP`.

**Efecto de tasa base y sensibilidad de criterio.**

1. **Efecto de tasa base.** Las `506` citas `dangling` representan únicamente el **`0,17 %`** de las `296.854` citas extraídas en Capa B. En un fenómeno tan infrecuente, incluso una tasa de error residual del extractor de alrededor del `0,15 %` sobre el total de citas basta para generar varios centenares de falsos positivos y dominar numéricamente la cola `dangling`, aun cuando la limpieza redujo el volumen en un `62,7 %` y los verdaderos positivos pasaron de `1/60` (`1,7 %`) en `dev` a `6/60` (`10,0 %`) en *holdout*.
2. **Matiz de criterio.** Los `6 VP` corresponden a citas publicadas literalmente en el BOE que no resuelven por una errata de numeración o de norma en el texto oficial. Si se adoptase un criterio más estricto que exigiera «ningún precepto pretendido identificable por un jurista», esos 6 casos pasarían a FP; por el contrario, bajo el criterio literal de resolución estructural del texto publicado, son hallazgos auténticos verificados.
3. **Principales patrones de FP residuales en *holdout*:** artículo propio atribuido a una norma mencionada después en la frase (`9/60`), citas a la LEC de 1881 sin fecha explícita resueltas a la LEC 1/2000 (`8/60`), citas a un Reglamento resueltas a su Ley sin fórmula «aprobado por» (`7/60`), referencias en texto modificado o entrecomillado (`6/60`) y disposiciones transitorias o finales internas atribuidas a otra norma (`5/60`).

**Ejemplos reales verificados de `VP` (erratas publicadas en el BOE):**

- **[BOE-A-2010-10544](https://www.boe.es/buscar/act.php?id=BOE-A-2010-10544)** (Texto refundido de la Ley de Sociedades de Capital), bloque `a2-3` (*Artículo 20 bis*) → cita el `artículo 26 bis`, inexistente en la ley (errata real publicada; debe entenderse artículo 22 bis).
- **[BOE-A-2003-20254](https://www.boe.es/buscar/act.php?id=BOE-A-2003-20254)** (Ley 33/2003, del Patrimonio de las Administraciones Públicas), bloque `a37` (*Artículo 37*) → cita el `artículo 206 de esta Ley` cuando la LPAP concluye en el artículo 197 (errata real; corresponde al artículo 206 de la Ley Hipotecaria).
- **[BOE-A-2012-10385](https://www.boe.es/buscar/act.php?id=BOE-A-2012-10385)** (Ley 6/2012), bloque `da` (*Disposición adicional*) → cita el `artículo 43 de esta ley`, pero la Ley 6/2012 tiene un artículo único (`aunico`) y no contiene ningún artículo 43 (errata por el artículo 43.8 bis de la Ley 7/2010).
- **[BOE-A-2015-13437](https://www.boe.es/buscar/act.php?id=BOE-A-2015-13437)** (Real Decreto 1088/2015), bloque `dftercera` (*Disposición final tercera*) → cita la `disposición adicional décima` de **[BOE-A-2015-8146](https://www.boe.es/buscar/act.php?id=BOE-A-2015-8146)** (Ley 21/2015), que solo dispone de 6 disposiciones adicionales (corresponde a la DA 10.ª de la Ley 43/2003, de Montes).
- **[BOE-A-2015-13208](https://www.boe.es/buscar/act.php?id=BOE-A-2015-13208)** (Real Decreto 1085/2015, muestra `dev`), bloque `da` (*Disposición adicional décima*) → cita el inexistente `artículo 3 quater` del propio real decreto.

---

### 5.3. Categoría `inactive` (citas a normas o bloques inactivos)

- **Resultados ($n = 60$, población *holdout* actual `6.275` / corpus `12.857`; lote auditado `6.276` / `12.859`, `60/60` filas idénticas):**
  - **`53 VP_OE (88,3 % en muestra)`**, IC 95 % Wilson `[77,8 %, 94,2 %]`, **`7 FP (11,7 %)`**.
  - **Estimación ponderada poblacional** (aplicando los pesos reales de la población *holdout* auditada para corregir la sobremuestra obligatoria de `inactive_law`): **`97,8 % VP_OE`** y **`2,2 % FP`**.

| Subcategoría | Población *holdout* auditada (peso) | Muestra ($n$) | `VP_OE` | Precisión en subcategoría (IC 95 % Wilson) | `FP` |
| :--- | ---: | ---: | ---: | :--- | ---: |
| `inactive_block` | 1.628 (25,94 %) | 13 | 12 | `92,3 %` `[66,7 %, 98,6 %]` | 1 |
| `inactive_law` | 19 (0,30 %) | 10 | 4 | `40,0 %` `[16,8 %, 68,7 %]` | 6 |
| `inactive_law_block` | 4.629 (73,76 %) | 37 | **37** | **`100,0 %`** `[90,6 %, 100,0 %]` | 0 |
| **Total / ponderado** | **6.276 (100,00 %)** | **60** | **53** | `88,3 %` muestra · **`97,8 %` ponderado** | **7** |

- **Desglose funcional de los `53 VP_OE`:**
  - `remision_viva`: `33` (`55,0 %` de la muestra / `61,9 %` ponderado).
  - `mandato_modificativo`: `14` (`23,3 %` de la muestra / `27,9 %` ponderado).
  - `derogatoria_transitoria`: `6` (`10,0 %` de la muestra / `8,0 %` ponderado).

**Alcance de los falsos positivos y remisiones históricas:** los `7 FP` residuales (6 en el estrato minúsculo `inactive_law` y 1 en `inactive_block`) son exclusivamente errores de atribución de norma; hubo **`0` casos** en que un bloque o norma realmente vigente fuera clasificado erróneamente como inactivo. Asimismo, buena parte de las `remision_viva` apunta a leyes históricas sustituidas por textos refundidos o sucesores (Ley 30/1992 → Ley 39/2015, Estatuto de los Trabajadores de 1995 → 2015, TRLGSS de 1994 → 2015): constituyen observaciones estructurales neutras, no necesariamente defectos jurídicos ni lagunas normativas.

**Ejemplos verificados en *holdout*:**

- **[BOE-A-2014-3376](https://www.boe.es/buscar/act.php?id=BOE-A-2014-3376)** (`a4`, Real Decreto 216/2014) → remite literalmente al **artículo 86.2** de **[BOE-A-2000-24019](https://www.boe.es/buscar/act.php?id=BOE-A-2000-24019)** (Real Decreto 1955/2000), cuyo bloque contenedor (`target_desig_label = artículo 86`, `inactive_block`) figura como «(Derogado)» desde el 12-02-2026.
- **[BOE-A-2001-24964](https://www.boe.es/buscar/act.php?id=BOE-A-2001-24964)** (`a13`) → **[BOE-A-1985-12978](https://www.boe.es/buscar/act.php?id=BOE-A-1985-12978)** (LODE), artículo 49 (`inactive_block`, «(Derogado)»).
- **[BOE-A-2012-15715](https://www.boe.es/buscar/act.php?id=BOE-A-2012-15715)** (`a16`) → **[BOE-A-1992-26318](https://www.boe.es/buscar/act.php?id=BOE-A-1992-26318)** (Ley 30/1992, derogada), artículo 15 (`inactive_law_block`).
- **[BOE-A-2004-6426](https://www.boe.es/buscar/act.php?id=BOE-A-2004-6426)** (`a3`) → **[BOE-A-2003-6488](https://www.boe.es/buscar/act.php?id=BOE-A-2003-6488)** (Real Decreto 372/2003, derogado el 10-10-2024), artículo 3 (`inactive_law_block`).

---

### 5.4. Categoría `duplicate` (designaciones de precepto duplicadas en normas activas)

- **Resultados ($n = 60$, población *holdout* `335` / corpus `854`, `60/60` filas idénticas):**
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

- **Resultados ($n = 60$: `30` `unresolved_ambiguous` + `30` `unresolved_external`; población *holdout* actual `37.406` / corpus `76.788`; lote auditado `37.499` / `76.973`, `59/60` filas idénticas):**
  - **`39 VP_OK (65,0 %)`**, IC 95 % Wilson `[52,4 %, 75,8 %]` (`18/30` en `ambiguous` y `21/30` en `external`), frente al `26,7 %` en `dev` antes de las correcciones.
  - **`1 FP_NOISE (1,7 %)`**, IC 95 % Wilson `[0,3 %, 8,9 %]` (una tabla o anexo de códigos).
  - **`20 FN_RESOLVABLE (33,3 %)`**, IC 95 % Wilson `[22,7 %, 45,9 %]` (`11/30` en `ambiguous` y `9/30` en `external`).

La mayoría de los `FN_RESOLVABLE` obedece a una decisión conservadora deliberada: abstenerse de resolver citas dentro de texto entrecomillado o modificativo para no introducir falsos `dangling`, junto con expresiones como «la Ley» en reglamentos y alias normativos poco frecuentes.

---

## 6. Límites conocidos y recomendaciones de lectura de los CSV

### 6.1. Límites conocidos del corpus y del extractor

- **Cobertura del corpus:** las `8.878` normas corresponden exclusivamente a la legislación consolidada **estatal** publicada en la API del BOE a fecha `2026-12-12T21:09:49Z`. Las normas autonómicas, forales, locales, de la Unión Europea, convenios no consolidados y normativa histórica fuera de ese subconjunto figuran necesariamente como destinos externos (`external_not_in_corpus` en Capa A o `unresolved_external` en Capa B).
- **Bloques excluidos de `p.chunks`:** además de las notas editoriales omitidas por XML, quedan fuera de la partición formal `21.648` bloques con designación no reconocida, `180` bloques no estructurales y `1.034` bloques cuya entrada en vigor es posterior a la fecha de corte (`23` de las `42` normas afectadas quedan con `0` bloques vigentes al corte; `96` normas en total tienen `0` bloques, `69` de ellas vigentes).
- **Documentos compuestos en un único XML:** el BOE publica bajo un solo identificador la norma aprobatoria y el texto refundido, reglamento o anexo aprobado; sus numeraciones independientes no se separan artificialmente en subdocumentos, lo que explica el `93,3 %` de `OE` en `duplicate`.
- **Casos residuales de prosa compleja:** las citas sin fecha a la LEC de 1881, las menciones sin fórmula «aprobado por» entre un reglamento y su ley, las enumeraciones con múltiples normas en la misma frase y los sufijos de letra pegados al número (`Artículo 7a`) siguen generando falsos positivos residuales.

### 6.2. ¿Cómo leer cada archivo CSV de `results/` sin sobreinterpretarlo?

- **[`results/dangling-refs.csv`](results/dangling-refs.csv) (`506` filas):** utilícese como **lista priorizada de candidatos**, nunca como un catálogo directo de `506` errores legales. En la muestra reservada auditada (`n = 60`), el `10,0 %` (`6/60`, IC `[4,7 %, 20,1 %]`) fueron erratas reales publicadas en el BOE y otro `8,3 %` (`5/60`) peculiaridades estructurales del XML, mientras que el `81,7 %` (`49/60`) fueron falsos positivos del extractor. Conviene revisar primero las autorreferencias (`source_boe_id == target_boe_id`, donde la proporción de `VP` en *holdout* fue superior) y contrastar siempre el enlace `boe_url`.
- **[`results/inactive-refs.csv`](results/inactive-refs.csv) (`12.857` filas):** presenta una estimación ponderada de precisión muy alta (**`97,8 %`**, con `88,3 %` en la muestra bruta). Aun así, debe leerse como un mapa de **observaciones estructurales**: distingue mediante la columna `category` entre remisiones a bloques derogados de normas vigentes (`inactive_block`: `3.490`), remisiones a bloques de leyes derogadas (`inactive_law_block`: `9.331`) y remisiones a leyes inactivas sin bloque localizado (`inactive_law`: `36`, estrato con mayor proporción de FP). Antes de calificar una fila como anomalía normativa, compruébese en `quote` y `boe_url` si se trata de una remisión viva, de un mandato modificativo histórico o de una cláusula derogatoria/transitoria.
- **[`results/duplicate-designations.csv`](results/duplicate-designations.csv) (`854` filas):** refleja la existencia de dos o más bloques activos con la misma designación bajo un mismo `boe_id` (`96,7 %` de fidelidad estructural en la muestra auditada). En el lote auditado (`n = 60`), el `93,3 %` (`56/60`) correspondió a documentos compuestos del BOE (norma aprobatoria + texto aprobado o anexos) y el `3,3 %` (`2/60`) a erratas de rotulación del BOE, que suelen reconocerse inspeccionando `xml_block_ids` consecutivos o disposiciones adicionales/finales duplicadas dentro de la misma sección.
- **[`results/capa-a-inactive.csv`](results/capa-a-inactive.csv) (`5.014` filas):** recoge exclusivamente relaciones oficiales de `<analisis>` (Capa A) entre una norma estatal vigente y otra norma estatal inactiva. Refleja metadatos de vigencia y relación publicados por el BOE, no citas extraídas por heurística textual.
- **[`results/unresolved-refs.csv.gz`](results/unresolved-refs.csv.gz) (`76.788` filas):** documenta de forma transparente todas las citas de Capa B que el extractor prefirió no resolver (`45.151` ambiguas y `31.637` externas), junto con el motivo en la columna `reason`. Es útil para auditar la cobertura y evitar la ilusión de completitud.
