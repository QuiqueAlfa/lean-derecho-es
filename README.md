# Lean — Derecho Español

Verificación formal de la integridad estructural de la **legislación consolidada estatal de España** en **Lean 4 core puro (sin Mathlib)**, acompañada de una auditoría empírica de precisión sobre muestra *holdout* independiente y de un **linter de proyectos de ley** respaldado por el kernel de Lean.

El repositorio procesa las **`8.878` normas estatales consolidadas** publicadas en la API oficial de Datos Abiertos del Boletín Oficial del Estado (corte `2026-12-12T21:09:49Z`), demuestra **`63.062` obligaciones únicas** distribuidas en **`2.603` teoremas** con `#print axioms` limpio al `100 %` (`0` `sorry`, `0` `axiom`, `0` `native_decide`, `0` `maxHeartbeats 0`) y publica tanto los datos auditados (`results/`) como el linter legislativo (`tools/lint_proyecto.py`).

- **Fuente de verdad:** [API de Datos Abiertos del BOE (legislación consolidada)](https://www.boe.es/datosabiertos/api/legislacion-consolidada) — corte `2026-12-12T21:09:49Z`.
- **Toolchain verificada:** `leanprover/lean4:v4.36.0` (Lean 4 core puro, sin dependencias externas; Python `3.13` solo con biblioteca estándar).
- **Documentación detallada:** [Verificación formal y auditoría de precisión](VERIFICATION.md) · [Guía de reproducción completa](REPRODUCE.md) · [Resumen legible por máquina](results/audit-summary.json).

---

## 1. ¿Qué aporta frente a otros proyectos en torno al Derecho español?

En torno al Derecho español y a Lean existen iniciativas valiosas que abordan ángulos distintos y complementarios:

- **Formalización manual de normas concretas (`lean-ley-espanola`):** modelan a mano reglas de negocio o preceptos específicos de una ley determinada (cálculos fiscales, plazos, requisitos de validez) para razonar sobre su semántica jurídica. Son indispensables cuando se busca verificar reglas de decisión concretas, pero no cubren el grafo completo del ordenamiento estatal.
- **Extracción, consulta o traducción del BOE (`boe2lean`, `spain-law` y utilidades de consulta):** facilitan descargar, estructurar o proyectar textos del BOE, normalmente sin una capa de demostración exhaustiva en el kernel de Lean 4 a escala estatal completa ni medición controlada de precisión.

`lean-derecho-espanol` cubre un hueco distinto y complementario: **la verificación estructural de extremo a extremo sobre toda la legislación consolidada estatal del BOE**:

1. **Escala estatal completa con particiones exhaustivas en Lean 4 core:** las `8.878` normas y sus `294.527` bloques se representan en enteros naturales (`Nat`) sin `String` en el kernel, con particiones completas por norma (`LawPartition`) y pruebas de ausencia exhaustiva (`DanglingRef`, `InactiveBlockRef`) descargadas mediante `decide +kernel` en lotes acotados.
2. **Separación estricta de capas e invariante contable al `100 %`:** las relaciones oficiales de `/analisis` (**Capa A**, `73.863`) nunca se mezclan con las remisiones extraídas del articulado vigente (**Capa B**, `298.383`); las notas editoriales del BOE se excluyen por estructura XML y toda cita pertenece a exactamente una categoría.
3. **Auditoría empírica de precisión con aislamiento *dev*/*holdout*:** `480` casos inspeccionados manualmente contra el XML oficial del BOE (`240` en `dev` + `240` en *holdout* reservado sobre `163` normas nunca vistas, con intersección `0`), publicando tasas reales, intervalos de confianza de Wilson al `95 %` y límites conocidos sin maquillar resultados.
4. **Linter de proyectos de ley con impacto inverso y prueba en kernel:** valida reformas propuestas (`modify`, `repeal`, `add`, `renumber`), calcula cuántas normas estatales vigentes quedarían con citas rotas y demuestra en menos de un segundo, dentro del kernel de Lean 4, el estado pre y post-reforma.

Este proyecto **no formaliza la semántica jurídica ni sustituye la interpretación normativa**: verifica mecánicamente la integridad referencial y estructural del modelo extraído del BOE oficial.

---

## 2. Cifras principales del corpus estatal y la verificación en Lean 4

Todas las cifras corresponden al corte `2026-12-12T21:09:49Z` y coinciden exactamente con [`results/counts.json`](results/counts.json), [`results/metadata.json`](results/metadata.json) y [`results/build-log.txt`](results/build-log.txt).

### 2.1. Corpus estatal consolidado y compilación Lean 4

| Dimensión | Métrica | Valor |
| :--- | :--- | ---: |
| **Catálogo BOE** | Registros estatales descargados (`12.507` en catálogo total; `0` errores, `0` sin `<analisis>`) | **8.878** |
| | Vigentes / derogadas / anuladas / vigencia agotada | `6.865` / `1.579` / `16` / `418` |
| **Bloques estructurales** | Total de bloques (`283.075` activos + `11.452` inactivos) | **294.527** |
| **Duplicados en normas activas** | Preceptos duplicados (designaciones únicas / apariciones) | `854` / `2.614` |
| | Cabeceras jerárquicas duplicadas (únicas / apariciones) | `4.018` / `15.060` |
| **Verificación Lean 4** | Toolchain (`packages: []`, sin Mathlib) | `leanprover/lean4:v4.36.0` |
| | Obligaciones únicas demostradas en kernel (`valid` `54.901`, `inactive_law` `1.427`, `inactive_law_block` `3.373`, `inactive_block` `2.058`, `dangling` `449`, `duplicate` `854`) | **63.062** |
| | *Shards* generados (índice + pruebas = `1.776` módulos `.lean`) | `888` + `888` |
| | Teoremas con `#print axioms` limpio (`38` en `EsLaw` + `2.565` en `Gen`) | **2.603 / 2.603** |
| | Atajos prohibidos (`sorry`, `axiom`, `native_decide`, `maxHeartbeats 0`) | **0** |
| | Compilación en frío (`lake build EsLaw Gen`, `6` núcleos) | **`302,82 s`** (`3.567` trabajos) |

### 2.2. Invariante contable por capas (`100,00 %`)

Cada relación oficial de Capa A y cada cita extraída del articulado vigente en Capa B cae en exactamente una categoría mutuamente excluyente:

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

## 3. Precisión medida con honestidad (auditoría *holdout*)

Lean 4 demuestra con certeza matemática las propiedades del modelo estructurado extraído del XML, pero no puede demostrar la fidelidad de la extracción desde prosa jurídica en castellano. Para medirla sin sesgo de ajuste, se auditaron manualmente **`480` casos** frente al XML oficial del BOE divididos en dos particiones deterministas disjuntas por norma origen (`tools/sample_audit.py`): `240` casos en `dev` (`171` normas) y **`240` casos en *holdout*** (`163` normas nunca vistas, **`0` intersección** con `dev`).

| Categoría | Total corpus | Resultado en *holdout* ($n = 60$ / cat.) | IC 95 % Wilson | Interpretación honesta |
| :--- | ---: | :--- | :--- | :--- |
| `dangling` | `506` (`0,17 %` Capa B) | `10,0 % VP` (`6/60`), `8,3 % OE` (`5/60`), `81,7 % FP` (`49/60`) | VP: `[4,7 %, 20,1 %]` | Tras reducir un `62,7 %` (`1.358` → `506`), el efecto de tasa base hace que un ruido residual del `~0,15 %` domine esta cola: úsese como lista priorizada de candidatos |
| `inactive` | `12.859` | **`97,8 % VP_OE` ponderado** (`88,3 %` en muestra, `53/60`; `7/60` FP) | Muestra: `[77,8 %, 94,2 %]` | `100,0 %` en `inactive_law_block` (`37/37`), `92,3 %` en `inactive_block` (`12/13`), **`0` errores** de estado activo/inactivo |
| `duplicate` | `854` | **`96,7 %` fidelidad estructural** (`3,3 % VP` + `93,3 % OE`; `2/60` FP) | VP+OE: `[88,6 %, 99,1 %]` | `93,3 %` son documentos compuestos del BOE (norma aprobatoria + texto aprobado o anexos), `3,3 %` erratas reales; **`0/60` FP** por bloques inactivos |
| `unresolved` | `76.973` | `65,0 % VP_OK` (`39/60`), `1,7 % FP_NOISE` (`1/60`), `33,3 % FN_RESOLVABLE` (`20/60`) | VP_OK: `[52,4 %, 75,8 %]` | Abstención conservadora deliberada en textos modificativos o entrecomillados para evitar falsos `dangling` |

El desglose por estratos, la comparativa antes/después y las recomendaciones de lectura de cada CSV se detallan en [`VERIFICATION.md`](VERIFICATION.md) y [`results/audit-summary.json`](results/audit-summary.json).

---

## 4. Ejemplos reales verificados en el BOE (muestra *holdout*)

Los siguientes casos proceden de la muestra reservada *holdout* y han sido contrastados directamente contra el XML oficial del BOE, separando **erratas reales publicadas (`VP`)** de **observaciones estructurales (`VP_OE`)**:

### Erratas reales de cita (`dangling` — `VP`)

- **[BOE-A-2010-10544](https://www.boe.es/buscar/act.php?id=BOE-A-2010-10544)** (Texto refundido de la Ley de Sociedades de Capital), bloque `a2-3` (*Artículo 20 bis*) → remite al inexistente **`artículo 26 bis`** de la misma ley (errata publicada; corresponde al artículo 22 bis).
- **[BOE-A-2003-20254](https://www.boe.es/buscar/act.php?id=BOE-A-2003-20254)** (Ley 33/2003, del Patrimonio de las Administraciones Públicas), bloque `a37` (*Artículo 37*) → cita el **`artículo 206 de esta Ley`** cuando la LPAP concluye en el artículo 197 (corresponde al artículo 206 de la Ley Hipotecaria).
- **[BOE-A-2015-13437](https://www.boe.es/buscar/act.php?id=BOE-A-2015-13437)** (Real Decreto 1088/2015), bloque `dftercera` (*Disposición final tercera*) → cita la **`disposición adicional décima`** de **[BOE-A-2015-8146](https://www.boe.es/buscar/act.php?id=BOE-A-2015-8146)** (Ley 21/2015), que solo contiene 6 disposiciones adicionales (corresponde a la DA 10.ª de la Ley 43/2003, de Montes).

### Erratas reales de rotulación duplicada (`duplicate` — `VP`)

- **[BOE-A-2017-12902](https://www.boe.es/buscar/act.php?id=BOE-A-2017-12902)** (Ley 9/2017, de Contratos del Sector Público): dos bloques activos consecutivos rotulados como **«Disposición adicional quincuagésima séptima»** (`da-57` y `da-58`, este último con `[sic]` editorial del propio BOE antes de la 59.ª).
- **[BOE-A-2006-22865](https://www.boe.es/buscar/act.php?id=BOE-A-2006-22865)** (Ley 42/2006, de Presupuestos Generales del Estado para 2007): dos bloques activos rotulados como **«Disposición adicional quinta»** (`daquinta` y `daquinta-2`, el segundo intercalado entre la 24.ª y la 26.ª).

### Remisiones a preceptos o normas inactivas (`inactive` — `VP_OE`, observaciones estructurales)

- **[BOE-A-2014-3376](https://www.boe.es/buscar/act.php?id=BOE-A-2014-3376)** (`a4`, Real Decreto 216/2014) → remite al **artículo 86** de **[BOE-A-2000-24019](https://www.boe.es/buscar/act.php?id=BOE-A-2000-24019)** (Real Decreto 1955/2000), clasificado como `inactive_block` («(Derogado)» desde el 12-02-2026).
- **[BOE-A-2012-15715](https://www.boe.es/buscar/act.php?id=BOE-A-2012-15715)** (`a16`, Real Decreto 1723/2012) → remite al **artículo 15** de **[BOE-A-1992-26318](https://www.boe.es/buscar/act.php?id=BOE-A-1992-26318)** (Ley 30/1992, derogada), clasificado como `inactive_law_block`.

---

## 5. Linter de proyectos de ley (`tools/lint_proyecto.py`)

[`tools/lint_proyecto.py`](tools/lint_proyecto.py) evalúa una propuesta de reforma legislativa en JSON (`modify`, `repeal`, `add`, `renumber`) frente al corpus estatal compilado y comprueba cuatro dimensiones:

1. **Validez del destino:** verifica que la norma destino esté vigente, que el precepto modificado, derogado o renumerado exista activo y que una adición o renumeración no colisione con una designación ya activa.
2. **Impacto inverso sobre todo el BOE estatal:** localiza cada cita vigente de Capa B (y relaciones de Capa A cuando corresponde) en otras leyes estatales que quedaría rota por una supresión o renumeración, con enlace directo a la norma y bloque afectado en el BOE.
3. **Citas nuevas del texto propuesto:** ejecuta el mismo extractor de Capa B sobre la redacción propuesta y detecta remisiones a normas derogadas (`inactive_law_block`), artículos derogados (`inactive_block`) o preceptos inexistentes (`dangling`).
4. **Verificación formal en el kernel de Lean 4 (< 1 s):** genera un módulo Lean temporal que importa únicamente los *shards* de índice afectados, construye las particiones post-reforma y demuestra todas las obligaciones pre y post-reforma con anti-atajos y `#print axioms` limpio.

### Demostración reproducible 1: impacto inverso sobre la Ley 39/2015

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
  Impacto inverso: [ALERTA] 288 citas vigentes de Capa B quedarían rotas (286 externas en 172 normas + 2 autorreferencias).
    - [externa] BOE-A-1995-18266 (Artículo 106): «artículo 14 de la Ley 39/2015,»
      https://www.boe.es/buscar/act.php?id=BOE-A-1995-18266#a106
    [...]
    ... y 283 referencias de Capa B más (use --max-impact N o --json para ver todas).

Acción 2/2: renumeración (renumber)
  Norma destino: BOE-A-2015-10565 — Ley 39/2015, de 1 de octubre, del Procedimiento Administrativo Común de las Administraciones Públicas. (vigente)
  Enlace BOE:    https://www.boe.es/buscar/act.php?id=BOE-A-2015-10565
  Precepto:      artículo 16 (DesigCode=257)
  Nueva desig.:  artículo 16 bis (DesigCode=1048833)
  Diagnóstico de la acción: [OK] destino válido en el corpus.
  Impacto inverso: [ALERTA] 200 citas vigentes de Capa B quedarían rotas (200 externas en 123 normas + 0 autorreferencias).
    [...]
    ... y 195 referencias de Capa B más (use --max-impact N o --json para ver todas).
  Citas en texto propuesto: 2 extraídas.
    [OK] (valid) «artículo 12 de esta Ley.» -> BOE-A-2015-10565 — artículo 12
      https://www.boe.es/buscar/act.php?id=BOE-A-2015-10565
    [OK] (valid) «artículo 103 de la Constitución» -> BOE-A-1978-31229 — artículo 103
      https://www.boe.es/buscar/act.php?id=BOE-A-1978-31229

------------------------------------------------------------------------
Verificación kernel Lean 4: OK (0.74 s)
  Shards de índice importados: 2 (Gen.Index.Shard_0041, Gen.Index.Shard_0568)
  Obligaciones verificadas:    8 en 5 teoremas
  Desglose obligaciones:       valid=4, dangling=1, post_inactive_block=1, post_dangling=1, post_valid=1
  Anti-atajos:                 OK
  #print axioms:               OK (Classical.choice, Quot.sound, propext)
------------------------------------------------------------------------
RESULTADO: DEFECTOS O IMPACTO DETECTADOS — 0 errores de acción, 488 referencias Capa B rotas (+0 relaciones Capa A), 0 citas nuevas rotas/inactivas.
```

*(En conjunto, las `488` citas rotas afectan a `486` remisiones externas repartidas en `247` normas estatales distintas más `2` autorreferencias; el comando devuelve código de salida `1`.)*

### Demostración reproducible 2: defectos combinados de destino y citas nuevas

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
Verificación kernel Lean 4: OK (0.68 s)
  Shards de índice importados: 4 (Gen.Index.Shard_0041, Gen.Index.Shard_0082, Gen.Index.Shard_0143, Gen.Index.Shard_0568)
  Obligaciones verificadas:    9 en 5 teoremas
  Desglose obligaciones:       valid=3, inactive_law=1, inactive_law_block=2, inactive_block=1, dangling=2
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
│   ├── Index.lean              # Partición completa por norma (LawPartition) y acceso verificado
│   ├── Faults.lean             # Predicados semánticos y 6 teoremas de exclusión mutua
│   └── Verify.lean             # Comprobadores computables por lotes y teoremas puente de corrección
├── tools/
│   ├── fetch_boe.py            # Descarga paginada y reanudable desde la API oficial del BOE
│   ├── codec.py                # Codificador de designaciones alineado con EsLaw/Basic.lean
│   ├── parse_boe.py            # Parser XML (exclusión estructural de notas), Capa A y Capa B
│   ├── generate_lean.py        # Generación determinista de Gen/Index y Gen/Proofs en shards
│   ├── verify_build.py         # Puerta integral: anti-atajos, build, #print axioms e invariante
│   ├── export_results.py       # Exportación determinista de CSV/JSON y hashes SHA-256
│   ├── sample_audit.py         # Muestreo estratificado determinista dev vs. holdout
│   ├── lint_proyecto.py        # Linter de proyectos de ley con impacto inverso y kernel Lean 4
│   ├── bench_scale.py          # Banco de escala sintética (2k y 9k normas)
│   └── pilot_laws.json         # Subconjunto piloto de 25 normas para pruebas rápidas
├── tests/                      # 55 tests unitarios sin red (solo biblioteca estándar de Python)
├── examples/                   # Propuestas de ley reproducibles para tools/lint_proyecto.py
├── results/                    # Artefactos verificados publicados del corte 2026-12-12T21:09:49Z
├── lakefile.toml               # Declaración de bibliotecas EsLaw y Gen (sin dependencias externas)
├── lean-toolchain              # Toolchain fijada: leanprover/lean4:v4.36.0
├── VERIFICATION.md             # Frontera formal, metodología dev/holdout y análisis de precisión
└── REPRODUCE.md                # Guía paso a paso para reconstruir todo el pipeline desde cero
```

**¿Por qué no se commitean `src-data/` ni `Gen/`?** Ambos directorios figuran en [`.gitignore`](.gitignore): los XML oficiales descargados (`227 MB`), el corpus parseado (`351 MB`) y los `1.776` *shards* `.lean` generados (`8,8 MB`) se reconstruyen de forma determinista desde la API del BOE siguiendo [`REPRODUCE.md`](REPRODUCE.md). En el repositorio se publican únicamente el núcleo formal, las herramientas, los tests, los ejemplos y los resultados verificados de `results/`:

| Artefacto publicado | Filas | Contenido |
| :--- | ---: | :--- |
| [`results/counts.json`](results/counts.json) | — | Recuentos autocontenidos con el invariante contable al `100 %` |
| [`results/metadata.json`](results/metadata.json) | — | Procedencia, versiones, SHA-256 de entradas y de cada artefacto |
| [`results/audit-summary.json`](results/audit-summary.json) | — | Resumen completo de la auditoría `dev` + *holdout* (`480` casos) |
| [`results/bench-scale.json`](results/bench-scale.json) | — | Banco de escala sintética (`2.000` y `9.000` normas en frío) |
| [`results/build-log.txt`](results/build-log.txt) | — | Registro completo de la compilación en frío (`3.567` trabajos) |
| [`results/dangling-refs.csv`](results/dangling-refs.csv) | `506` | Candidatos de citas sin destino en normas activas (lista priorizada) |
| [`results/inactive-refs.csv`](results/inactive-refs.csv) | `12.859` | Citas a normas o bloques inactivos (`97,8 %` precisión ponderada) |
| [`results/duplicate-designations.csv`](results/duplicate-designations.csv) | `854` | Designaciones de precepto duplicadas en normas activas (`96,7 %` fidelidad) |
| [`results/capa-a-inactive.csv`](results/capa-a-inactive.csv) | `5.014` | Relaciones oficiales de `<analisis>` (Capa A) hacia normas inactivas |
| [`results/unresolved-refs.csv.gz`](results/unresolved-refs.csv.gz) | `76.973` | Citas de Capa B sin resolución automática (`45.209` ambiguas + `31.764` externas) |

---

## 7. Límites honestos y cómo reproducirlo

### Qué demuestra el kernel y qué depende de heurísticas

- **Demostrado por el kernel de Lean 4:** sobre la partición de bloques y el estado de vigencia codificados en `Gen/Index/*`, toda obligación verificada (`63.062` en el corpus completo y las obligaciones dinámicas del linter) satisface exactamente su predicado semántico (`ValidRef`, `InactiveLawRef`, `InactiveLawBlockRef`, `InactiveBlockRef`, `DanglingRef`, `DuplicateDesig`), con exclusión mutua demostrada y sin axiomas no estándar.
- **Sujeto a heurísticas en Python (`tools/parse_boe.py`):** la extracción de citas desde prosa legal en castellano, la desambiguación de referencias implícitas o históricas (por ejemplo, LEC de 1881 frente a LEC 1/2000 o reglamentos frente a su ley habilitante) y el tratamiento de documentos compuestos publicados bajo un único identificador BOE. Su impacto real está cuantificado con intervalos de confianza en [`VERIFICATION.md`](VERIFICATION.md).
- **Cobertura del corpus:** legislación consolidada **estatal** de la API del BOE; las normas autonómicas, forales, locales, de la Unión Europea y normativa histórica fuera de ese catálogo figuran de forma transparente como destinos externos.

### Inicio rápido

Comprobación inmediata tras clonar (sin descargar el corpus del BOE):

```powershell
# 1. Suite de 55 tests unitarios (sin red, solo biblioteca estándar de Python)
$env:PYTHONUTF8 = "1"
python -m unittest discover -s tests -v

# 2. Compilación del núcleo formal en Lean 4 core (sin Mathlib)
lake build EsLaw
```

Una vez reconstruido el corpus local y compilado `Gen`, puede ejecutarse el linter legislativo sobre los ejemplos incluidos:

```powershell
python tools/lint_proyecto.py examples/reforma-ley-39-2015-impacto-inverso.json --max-impact 5
python tools/lint_proyecto.py examples/proyecto-defectos-combinados.json --max-impact 5
```

Para la instalación de `elan` / Lean `4.36.0` (Windows, Linux y macOS), la descarga completa de las `8.878` normas del BOE, la compilación en frío, la verificación integral (`tools/verify_build.py`) y la comprobación de hashes SHA-256, consulta [`REPRODUCE.md`](REPRODUCE.md).
