# Reproducción del corpus, la verificación formal y el linter legislativo

Este documento explica cómo reconstruir, desde la API oficial de Datos Abiertos del BOE, el corpus consolidado, el código Lean 4 generado, los resultados publicados en `results/` y las comprobaciones que los respaldan. Todos los comandos están escritos para ejecutarse desde la raíz del repositorio y han sido contrastados con la interfaz real de cada script de `tools/`.

- **Fuente de verdad:** `https://www.boe.es/datosabiertos/api/legislacion-consolidada` (legislación consolidada estatal).
- **Corte de referencia:** `2026-12-12T21:09:49Z`.
- **Ámbito:** `8.878` normas estatales; `293.497` bloques estructurales (`282.045` activos y `11.452` inactivos); `73.863` relaciones de Capa A y `296.854` citas de Capa B.
- **Garantía formal:** Lean 4 core puro, sin Mathlib, sin `sorry`, sin `axiom` y sin `native_decide`.
- **Resumen de la verificación:** [`VERIFICATION.md`](VERIFICATION.md) y [`results/audit-summary.json`](results/audit-summary.json).

---

## 1. Requisitos previos y versiones verificadas

| Componente | Versión verificada | Comprobación |
| :--- | :--- | :--- |
| Lean 4 | `leanprover/lean4:v4.36.0` (Lean `4.36.0`, commit `611c117`) | `lean --version` |
| Lake | `5.0.0-src+611c117` | `lake --version` |
| Python | `3.13` (probado con `3.13.1`) | `python --version` |
| Dependencias Python | Ninguna: solo biblioteca estándar | No hay `requirements.txt` ni `pip install` |
| Dependencias Lean | Ninguna: `lake-manifest.json` declara `packages: []` | Sin Mathlib ni paquetes externos |

La versión de Lean queda fijada por el archivo [`lean-toolchain`](lean-toolchain), de modo que Lake descarga la toolchain exacta la primera vez que se compila. El proyecto declara dos bibliotecas en [`lakefile.toml`](lakefile.toml): `EsLaw` (núcleo escrito a mano) y `Gen` (código generado de forma determinista).

### 1.1. Espacio en disco

Tamaños medidos en un espacio de trabajo completo del corte de referencia (sin contar `.git`):

| Ruta | Contenido | Tamaño aproximado |
| :--- | :--- | ---: |
| `src-data/boe/` | `8.878` ficheros `BOE-*.xml.gz` | `227 MB` |
| `src-data/parsed_corpus.json` | corpus parseado con Capa A, Capa B y particiones | `351 MB` (`334,5 MiB`) |
| `src-data/catalog-state.json` | catálogo estatal paginado (`12.507` registros) | `9,7 MB` |
| `src-data/manifest.json` | manifiesto de descarga con SHA-256 por norma | `6,5 MB` |
| `Gen/` | `1.776` módulos `.lean` (`888` + `888` *shards*) | `8,8 MB` |
| `.lake/build` | artefactos de compilación (`.olean`, `.ilean`, `.trace`) | `131 MB` |
| `results/` | JSON y CSV publicados | `11,4 MB` |
| **Total** | espacio de trabajo sin `.git` | **`734 MB`** |

Conviene reservar al menos `2 GB` libres: durante la compilación en frío Lake escribe los artefactos de forma incremental y el parseo materializa el corpus completo en memoria.

### 1.2. Memoria RAM

El banco de escala sintética registra un pico de `3.080,28 MB` de memoria privada con `6` procesos Lean simultáneos en el escenario de `9.000` normas ([`results/bench-scale.json`](results/bench-scale.json)). Para el corpus real, que compila `3.567` trabajos, se recomienda una máquina con **8 GB de RAM** o más. En un equipo con menos núcleos o menos memoria, la compilación en frío tardará proporcionalmente más y conviene cerrar otras aplicaciones pesadas.

---

## 2. Instalación de `elan` y Lean 4

`elan` es el gestor de toolchains que instala `lean` y `lake`. Una vez instalado, `lake` localiza el `lean-toolchain` del proyecto y descarga la versión fijada sin intervención manual.

### 2.1. Windows (PowerShell 5.1)

**Instalación de `elan`.** El instalador oficial de `elan` para Windows requiere PowerShell `7.4.1` o superior; si solo dispones de PowerShell `5.1`, descarga el binario de la última release de `https://github.com/leanprover/elan/releases` y ejecuta el instalador incluido. Con PowerShell `7.4.1` o superior:

```powershell
curl.exe -O --location https://elan.lean-lang.org/elan-init.ps1
pwsh -ExecutionPolicy Bypass -f elan-init.ps1
Remove-Item elan-init.ps1
```

**Instalación opcional fuera de `C:`.** Por defecto, `elan` se instala en `%USERPROFILE%\.elan`. Si tu unidad `C:` tiene poco espacio libre, puedes definir `ELAN_HOME` en otra unidad (por ejemplo `D:\elan`) **antes** de ejecutar el instalador:

```powershell
[Environment]::SetEnvironmentVariable("ELAN_HOME", "D:\elan", "User")
$env:ELAN_HOME = "D:\elan"

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*D:\elan\bin*") {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;D:\elan\bin", "User")
}
$env:Path = "$env:Path;D:\elan\bin"
```

Sustituye `D:\elan` por la ruta que prefieras. Abre una consola nueva y comprueba la instalación:

```powershell
elan show
lake --version
lean --version
```

La salida esperada es `Lake version 5.0.0-src+611c117 (Lean version 4.36.0)` y `Lean (version 4.36.0, x86_64-w64-windows-gnu, commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, Release)`.

**Variables de sesión y encadenamiento de comandos.** PowerShell 5.1 no admite `&&` ni `||`: encadena con `;` y comprueba `$LASTEXITCODE` después de cada comando externo. Fija además UTF-8 para Python:

```powershell
$env:PYTHONUTF8 = "1"
python tools/fetch_boe.py --help; if ($LASTEXITCODE -ne 0) { throw "fallo en fetch_boe.py" }
```

### 2.2. Linux y macOS (bash/zsh)

```bash
curl https://elan.lean-lang.org/elan-init.sh -sSf | sh -s -- -y
export PATH="$HOME/.elan/bin:$PATH"
export ELAN_HOME="$HOME/.elan"
export PYTHONUTF8=1

elan show
lake --version
```

Si `lake` y `lean` están en el `PATH` estándar (`~/.elan/bin`), los scripts de `tools/` usan automáticamente tu instalación de `elan` sin configuración adicional; exportar `ELAN_HOME="$HOME/.elan"` solo hace falta si usas una ruta personalizada.

`tools/bench_scale.py` es la única herramienta específica de Windows: muestrea la memoria de los procesos con las API `CreateToolhelp32Snapshot` y `GetProcessMemoryInfo`. El resto del pipeline es multiplataforma.

### 2.3. Compilación del núcleo

```bash
lake build EsLaw
```

La primera ejecución descarga la toolchain `v4.36.0` y compila los cuatro módulos del núcleo (`EsLaw/Basic.lean`, `EsLaw/Index.lean`, `EsLaw/Faults.lean` y `EsLaw/Verify.lean`, reexportados por `EsLaw.lean`): `12` trabajos en total. Las ejecuciones posteriores no recompilan nada.

---

## 3. Verificación rápida sin descargar nada

Con el repositorio clonado y la toolchain instalada, estas dos comprobaciones no necesitan red ni el corpus descargado. `Gen/` y `src-data/` están en `.gitignore` y se regeneran en la reproducción completa, así que esta verificación rápida cubre únicamente el núcleo formal y las herramientas.

**Suite de tests unitarios** (sin red, solo biblioteca estándar):

```powershell
$env:PYTHONUTF8 = "1"
python -m unittest discover -s tests -v
```

Salida esperada: `Ran 73 tests` y `OK`. Cubre el códec de designaciones, el decodificador XML, la exclusión de bloques futuros y el extractor de Capa B, el descargador con servidor HTTP simulado, la deduplicación de obligaciones, la verificación uno a uno de testigos e invariante contable, el muestreo de auditoría y el linter legislativo (incluida la composición secuencial de reformas).

**Compilación del núcleo y ausencia de atajos prohibidos:**

```powershell
lake build EsLaw

python -c "import sys; sys.path.insert(0, 'tools'); import verify_build; errors = verify_build.check_shortcuts('.'); print('atajos:', len(errors)); [print(e) for e in errors]"
```

La comprobación debe imprimir `atajos: 0`. `check_shortcuts` recorre `EsLaw.lean`, `Gen.lean` (si existe), `EsLaw/`, `Gen/` y `lakefile.toml`, descarta comentarios de línea y de bloque y busca `sorry`, `axiom`, `native_decide`, `maxHeartbeats 0` y `debug.skipKernelTC`. Una búsqueda textual directa, por ejemplo `Select-String -Pattern '\b(sorry|axiom|native_decide)\b|maxHeartbeats\s+0'`, encuentra una mención en un comentario de `EsLaw/Verify.lean` que describe precisamente la cota de `maxHeartbeats`; no es código ejecutable.

---

## 4. Reproducción completa desde la API oficial del BOE

Todos los pasos se ejecutan en este orden desde la raíz del repositorio. Las cifras que aparecen como «esperadas» corresponden al corte `2026-12-12T21:09:49Z`.

> **Nota sobre la API viva del BOE.** La API sirve siempre la legislación consolidada **en el momento de la descarga**. Si reproduces el pipeline después del `2026-12-12T21:09:49Z`, el BOE habrá incorporado nuevas normas o reformas y los recuentos de `results/` variarán. La opción `--fecha-corte` fija la fecha con la que `parse_boe.py` selecciona versiones dentro de los XML ya descargados y etiqueta el manifiesto, pero no consulta un catálogo histórico del Boletín. El corte de referencia publicado queda identificado por `inputs_sha256.manifest` (`55a15ea0ba24615d046401a8c4ce47e8db587fc3de52ea5d559f342259c22230`) en [`results/metadata.json`](results/metadata.json).

### Paso 1. Descarga de la legislación consolidada estatal

```powershell
$env:PYTHONUTF8 = "1"
python tools/fetch_boe.py --all-state
```

Modos disponibles (mutuamente excluyentes y obligatorios, uno de los tres):

| Opción | Comportamiento |
| :--- | :--- |
| `--all-state` | recorre el catálogo paginado del BOE y descarga todas las normas estatales consolidadas |
| `--pilot` | descarga únicamente las `25` normas de [`tools/pilot_laws.json`](tools/pilot_laws.json), útil para pruebas rápidas |
| `--ids BOE-A-2015-10565 …` | descarga una lista explícita de identificadores |

Opciones adicionales: `--out-dir` (por defecto `src-data`), `--workers {1..6}` (por defecto `5`), `--force` (ignora la caché y vuelve a descargar) y `--fecha-corte` (timestamp ISO-8601 UTC que se anota en el manifiesto; si se omite se usa el instante UTC de inicio).

Cada norma se descarga en una sola petición XML (metadatos, `<analisis>` y texto consolidado). El resultado se guarda comprimido en `src-data/boe/{BOE-ID}.xml.gz` mediante escritura atómica (fichero `.tmp` y `os.replace`), y se resume en `src-data/manifest.json` con el SHA-256 del XML, el tamaño comprimido y descomprimido, el título, el rango, el estado de anulación, derogación y vigencia agotada, y si la norma publica `<analisis>`. Los fallos definitivos, si los hubiera, se anotan en `src-data/errors.jsonl` (el fichero se elimina cuando no hay errores).

La caché es reanudable: si una ejecución se interrumpe, la siguiente reutiliza los `*.xml.gz` ya presentes y solo descarga lo que falta. Para forzar una descarga íntegra hay que añadir `--force`. El catálogo se materializa en `src-data/catalog-state.json`.

Salida esperada de `--all-state`:

```text
Resumen: 8878/8878 ok, 0 errores, 0 sin <analisis>, 6865 vigentes / 1579 derogadas / 16 anuladas / 418 con vigencia agotada
```

El catálogo tiene `12.507` registros repartidos en `3` páginas de hasta `5.000` entradas, de los que `8.878` son normas estatales consolidadas. `fetch_boe.py` devuelve `0` si no hubo errores y `1` si alguna norma falló de forma definitiva.

Prueba piloto con las `25` normas de `tools/pilot_laws.json`:

```powershell
python tools/fetch_boe.py --pilot
```

### Paso 2. Parseo del XML y extracción de Capa A y Capa B

```powershell
python tools/parse_boe.py
```

Opciones: `--out-dir` (por defecto `src-data`), `--output` (por defecto `src-data/parsed_corpus.json`) y `--pilot RUTA` (filtra el parseo a las normas de un `pilot_laws.json`).

El parser lee cada `src-data/boe/*.xml.gz` y escribe `src-data/parsed_corpus.json` con:

- **Estado y partición estructural** de cada norma: `law_id` denso `0..N-1`, estado (`active`, `repealed`, `annulled`, `expired`) y bloques existentes al corte (activos o derogados) con su designación codificada y su vigencia (`select_version` descarta los bloques cuya versión más antigua tiene vigencia posterior a `fecha_corte`: `1.034` bloques futuros descartados).
- **Capa A:** relaciones oficiales del nodo `<analisis>`, extraídas en la misma pasada XML.
- **Capa B:** citas del texto consolidado al corte, excluyendo por estructura XML los subárboles `<blockquote>`, las clases de nota editorial (`nota_pie`, `nota_pie_2`, `nota_inicial`, `textoCompleto` y cualquier clase que empiece por `nota`) y los bloques con `id="no"` o `tipo` en `{firma, nota_inicial}` (las citas procedentes de normas inactivas se contabilizan aparte en `outgoing_from_inactive_law`).
- **Duplicados de designación**, separando preceptos (`duplicates`, verificados después en Lean) de cabeceras jerárquicas (`heading_duplicates`).

Salida esperada:

```text
Normas: 8878 (6865 vigentes, 2013 inactivas)
Bloques: 293497 (282045 activos, 11452 inactivos)
Bloques excluidos: 1034 futuros al corte, 21648 designacion no reconocida, 180 no estructurales, 0 sin version
Duplicados (normas activas): 854 preceptos, 4005 cabeceras jerarquicas
Capa A: 73863 relaciones {...}
Capa B: 296854 citas {...}
```

Para una prueba rápida con las `25` normas piloto, sin sobrescribir el corpus completo:

```powershell
python tools/fetch_boe.py --pilot
python tools/parse_boe.py --pilot tools/pilot_laws.json --output src-data/parsed_pilot.json
```

El parseo es determinista: normas ordenadas por `boe_id`, `law_id` denso y estructuras construidas en orden fijo. Repetirlo sobre los mismos XML produce un `parsed_corpus.json` byte a byte idéntico.

### Paso 3. Generación determinista de `Gen/`

```powershell
python tools/generate_lean.py
```

Opciones: `--parsed` (por defecto `src-data/parsed_corpus.json`), `--out-dir` (por defecto `src-data`, donde se escribe `gen_summary.json`), `--summary` (ruta alternativa del resumen), `--root` (raíz del proyecto Lean; por defecto, el directorio actual), `--index-max-laws` (por defecto `10`) y `--index-max-blocks` (por defecto `4000`).

Genera:

- `Gen/Index/Shard_0000.lean` … `Shard_0887.lean`: `888` *shards* de índice con las particiones de bloques por norma (`10` normas o `4000` bloques por *shard*, troceados en listas de `64` entradas).
- `Gen/Proofs/Shard_0000.lean` … `Shard_0887.lean`: `888` *shards* de pruebas con las obligaciones y sus demostraciones por `decide +kernel` en lotes acotados.
- `Gen.lean`: módulo raíz que importa los `1.776` *shards*.
- `src-data/gen_summary.json`: obligaciones por clase, mapa de teoremas y recuento de *shards*; es la entrada de la verificación y de la exportación.

Salida esperada: `8.878` normas, `2.565` teoremas generados, `888` *shards* de índice y `888` de pruebas, y `62.684` obligaciones (`54.523` `valid`, `1.427` `inactive_law`, `3.373` `inactive_law_block`, `2.058` `inactive_block`, `449` `dangling` y `854` `duplicate`). La generación es reproducible: los mismos datos de entrada producen exactamente los mismos ficheros.

### Paso 4. Compilación en frío

Parte de una compilación limpia para medir el coste real (si instalaste `elan` en una ruta personalizada, asegúrate de tener `ELAN_HOME` definido en la sesión):

```powershell
Remove-Item -Recurse -Force .lake\build -ErrorAction SilentlyContinue
cmd /c "lake build EsLaw Gen > results\build-log.txt 2>&1"
if ($LASTEXITCODE -ne 0) { throw "build fallido" }
```

En Linux o macOS, el equivalente es `rm -rf .lake/build` y `set -o pipefail; lake build EsLaw Gen 2>&1 | tee results/build-log.txt`.

Usa la redirección de `cmd` (o `set -o pipefail` con `tee` en Linux y macOS) y evita `Tee-Object` en PowerShell 5.1: ese cmdlet escribe el fichero en UTF-16 y `tools/export_results.py` espera UTF-8, de modo que no encontraría el recuento de trabajos.

Referencia real en un equipo de `6` núcleos: `3.567` trabajos y `302,82 s`, con `0` errores y la línea final `Build completed successfully (3567 jobs)`. Lake cuenta un trabajo por cada objetivo del grafo de compilación: los módulos del núcleo, los `1.776` *shards* y los agregados `Gen.Index`, `Gen.Proofs` y `Gen`.

Conserva la salida en `results/build-log.txt`: `tools/export_results.py` la lee para registrar el número de trabajos y su SHA-256 en `results/metadata.json` (busca la última aparición de `(N jobs)`).

### Paso 5. Comprobación integral de verificación

```powershell
python tools/verify_build.py
```

Opciones: `--summary` (por defecto `src-data/gen_summary.json`), `--parsed` (por defecto `src-data/parsed_corpus.json`), `--root` (por defecto, el directorio actual), `--proofs-dir` (por defecto `Gen/Proofs`) y `--skip-build` (omite la compilación y `#print axioms`; útil para comprobar solo los atajos y el invariante contable).

Comprueba, en este orden:

1. **Ausencia de atajos:** `0` apariciones de `sorry`, `axiom`, `native_decide`, `maxHeartbeats 0` y `debug.skipKernelTC` en el código Lean y `lakefile.toml`, ignorando comentarios.
2. **Compilación:** `lake build EsLaw Gen` termina con código `0`.
3. **`#print axioms`:** `2.603/2.603` teoremas comprobados (`38` de `EsLaw` + `2.565` de `Gen`) que solo usan `propext`, `Classical.choice` y `Quot.sound`; la salida no puede contener `sorryAx`, `Lean.ofReduceBool` ni `Lean.trustCompiler`.
4. **Invariante contable y correspondencia uno a uno de testigos:** cada relación de Capa A y cada cita de Capa B cae en exactamente una categoría, las sumas cuadran al `100 %`, y cada enunciado y testigo emitido en `Gen/Proofs/*` se verifica uno a uno frente a `src-data/parsed_corpus.json` (rechazando pruebas triviales o testigos duplicados/inconsistentes). Total: `62.684` obligaciones únicas.

Salida esperada (resumida):

```text
[1/4] Anti-atajos: OK
[2/4] Build Lean: OK (0.86 s)
[3/4] #print axioms: OK (2603 teoremas: 38 EsLaw + 2565 Gen)
[4/4] Invariante contable: OK
      valid: 54523 emitidas / 54523 esperadas
      inactive_law: 1427 emitidas / 1427 esperadas
      inactive_law_block: 3373 emitidas / 3373 esperadas
      inactive_block: 2058 emitidas / 2058 esperadas
      dangling: 449 emitidas / 449 esperadas
      duplicate: 854 emitidas / 854 esperadas
      shards: 888 indice / 888 pruebas; teoremas: 2565; bloques: 293497 (282045 activos)
VERIFICACION OK (build 0.86 s)
```

El script devuelve `0` si todo cuadra, `1` si falla alguna comprobación y `2` si faltan los ficheros de entrada.

### Paso 6. Exportación determinista de `results/`

```powershell
python tools/export_results.py
```

Opciones: `--manifest`, `--catalog`, `--parsed`, `--summary`, `--build-log` (por defecto `results/build-log.txt`), `--bench` (por defecto `results/bench-scale.json`), `--out-dir` (por defecto `results`), `--max-plain-csv-mb` (por defecto `20`: umbral a partir del cual `unresolved-refs.csv` se guarda comprimido como `.csv.gz`), `--verify-json` (JSON con el recuento `theorems_eslaw`; si se omite, el recuento se obtiene del árbol de código) y `--root`.

Escribe, con orden estable, UTF-8 sin BOM, saltos `\n` y gzip sin marca de tiempo:

| Fichero | Filas | Contenido |
| :--- | ---: | :--- |
| `results/counts.json` | — | recuentos autocontenidos con el invariante contable |
| `results/dangling-refs.csv` | `506` | citas de Capa B sin destino en normas activas |
| `results/inactive-refs.csv` | `12.857` | citas a bloques o normas inactivos |
| `results/duplicate-designations.csv` | `854` | designaciones de precepto duplicadas en normas activas |
| `results/capa-a-inactive.csv` | `5.014` | relaciones de Capa A hacia normas estatales inactivas |
| `results/unresolved-refs.csv.gz` | `76.788` | citas de Capa B no resueltas (`45.151` ambiguas y `31.637` externas) |
| `results/metadata.json` | — | procedencia, versiones, hashes de entrada y hashes de cada artefacto |

Si el invariante contable no cuadra al `100 %`, la exportación se aborta con código `1` y no escribe resultados parciales.

**Comprobación de hashes.** `results/metadata.json` registra el SHA-256 de cada artefacto calculado sobre bytes con saltos `\n`. En un checkout de Windows con `core.autocrlf=true`, git convierte los ficheros de texto a CRLF y el hash del árbol de trabajo deja de coincidir aunque el contenido sea idéntico. Para comprobar los hashes publicados, clona con `git clone --config core.autocrlf=false …` o normaliza los saltos antes de comparar:

```powershell
$meta = Get-Content results\metadata.json -Raw | ConvertFrom-Json
$sha = [System.Security.Cryptography.SHA256]::Create()
foreach ($artifact in $meta.artifacts) {
    if ($artifact.path.EndsWith(".gz")) {
        $actual = (Get-FileHash $artifact.path -Algorithm SHA256).Hash.ToLower()
    } else {
        $text = [System.IO.File]::ReadAllText($artifact.path)
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($text.Replace("`r`n", "`n"))
        $actual = ($sha.ComputeHash($bytes) | ForEach-Object { $_.ToString("x2") }) -join ''
    }
    "{0} {1}" -f $(if ($actual -eq $artifact.sha256) { "OK  " } else { "DIFF" }), $artifact.path
}
```

En Linux y macOS los checkouts conservan LF y `sha256sum` compara directamente. Tras una reproducción completa, `metadata.json` registra los hashes de tus propios ficheros; los de `build-log.txt` y `bench-scale.json` dependen de los tiempos y de la máquina, por lo que no coincidirán con los publicados, mientras que `counts.json` y los CSV sí deben hacerlo si los datos de entrada son los mismos.

### Paso 7. Muestreo estratificado de auditoría

El muestreador genera dos lotes disjuntos a partir de los CSV de `results/`, enriquece cada caso con el contexto extraído del XML oficial y escribe un JSON por categoría más un manifiesto:

```powershell
python tools/sample_audit.py --split dev --seed 20260401 --per-category 60
python tools/sample_audit.py --split holdout --seed 20260401 --per-category 60
```

Opciones: `--split {dev,holdout}` (por defecto `dev`), `--seed` (por defecto `20260401`), `--per-category` (por defecto `60`), `--output-dir` (por defecto `src-data/audit/<split>`), `--results-dir` (por defecto `results`), `--boe-dir` (por defecto `src-data/boe`) y `--manifest` (por defecto `src-data/manifest.json`).

Cada norma origen se asigna a un único split mediante `sha256("lean-derecho-espanol/auditoria-precision/v1:" + law_key)[-1] % 2` (`0` → `dev`, `1` → `holdout`), usando `source_boe_id` en las categorías de citas y `boe_id` en duplicados. Como la partición depende solo del identificador de la norma origen, no cambia al regenerar `results/`. La muestra aplica un tope de `3` casos por norma (`PER_LAW_CAP = 3`) y una cuota mínima de `10` casos para la subcategoría minoritaria `inactive_law`.

Ejecuta los dos lotes por separado y no los mezcles: el aislamiento es lo que da validez a la medición del *holdout*. Salidas esperadas:

| Lote | Casos | Normas distintas (lote auditado) | Normas distintas (CSV actuales) | Directorio |
| :--- | ---: | ---: | ---: | :--- |
| `dev` | `240` (`60` por categoría) | `171` *(antes de las correcciones)* | `175` | `src-data/audit/dev/` |
| `holdout` | `240` (`60` por categoría) | `163` *(corte auditado)* | `162` *(`238/240` filas idénticas)* | `src-data/audit/holdout/` |

La intersección de normas origen entre ambos lotes es `0` en las cuatro categorías (si bien `2` normas —`BOE-A-2000-323` y `BOE-A-2007-7786`— fueron consultadas como destino XML en `dev` antes de aparecer como origen en `holdout`). En cada directorio se escriben `dangling.json`, `inactive.json`, `duplicate.json`, `unresolved.json` y `manifest.json`; el manifiesto registra la población de cada estrato (`population_split`), la semilla y el tamaño de muestra. El recuento de normas distintas por lote, la distinción `population_total` vs. `population_split`, las `2` filas sustituidas tras el filtro de bloques futuros y la comprobación de intersección vacía están registrados en [`results/audit-summary.json`](results/audit-summary.json).

### Paso 8. Linter de proyectos de ley

El linter valida una propuesta legislativa en JSON (`modify`, `repeal`, `add`, `renumber`) contra el corpus compilado: compone secuencialmente en Python las acciones sobre cada ley (detectando colisiones intra-propuesta y citas nuevas a preceptos derogados en la misma propuesta con código de salida `1`), calcula el impacto inverso de supresiones y renumeraciones sobre las citas vigentes, clasifica las citas nuevas del texto propuesto con el mismo extractor de Capa B y verifica las obligaciones pre y post-reforma resultantes en el kernel de Lean 4.

```powershell
python tools/lint_proyecto.py examples/reforma-ley-39-2015-impacto-inverso.json
python tools/lint_proyecto.py examples/proyecto-defectos-combinados.json
```

Opciones: `--proposal RUTA` (alternativa al argumento posicional; no se pueden usar ambos), `--json` (informe estructurado por salida estándar), `--parsed` (por defecto `src-data/parsed_corpus.json`), `--summary` (por defecto `src-data/gen_summary.json`), `--root` (por defecto, el directorio actual), `--skip-lean` (análisis estructural sin invocar al kernel), `--keep-lean RUTA` (guarda el módulo Lean generado y lo verifica desde disco) y `--max-impact N` (referencias mostradas por acción; por defecto `20`).

Resultados de referencia con la versión publicada:

- `examples/reforma-ley-39-2015-impacto-inverso.json`: `2` acciones sin errores de destino, `482` citas de Capa B que quedarían rotas (`480` externas en `243` normas y `2` autorreferencias), `2` citas nuevas correctas y verificación en el kernel `OK` (`8` obligaciones en `5` teoremas: `valid=3, dangling=1, post_inactive_block=1, post_dangling=1, post_valid=2`). Tarda unos `5–6 s` (`0,81 s` en el kernel Lean).
- `examples/proyecto-defectos-combinados.json`: `3` errores de acción (`target_precept_missing`, `target_law_inactive`, `target_precept_already_exists`), `3` citas nuevas rotas o inactivas (`inactive_law_block`, `inactive_block`, `dangling`) y verificación en el kernel `OK` (`12` obligaciones en `7` teoremas: `valid=2, inactive_law=1, inactive_law_block=2, inactive_block=1, dangling=2, post_dangling=1, post_valid=3`). Tarda unos `5–6 s` (`0,84 s` en el kernel Lean).

Ambos ejemplos terminan con el mensaje `RESULTADO: DEFECTOS O IMPACTO DETECTADOS` y código de salida `1`, que es el comportamiento correcto: documentan reformas que romperían referencias vigentes o introducirían preceptos inexistentes.

**Códigos de salida:**

| Código | Significado |
| ---: | :--- |
| `0` | sin defectos estructurales, sin impacto inverso y sin citas nuevas rotas o inactivas |
| `1` | la propuesta es analizable, pero se han detectado defectos o impacto (errores de acción o colisiones intra-propuesta, referencias de Capa B rotas, relaciones de Capa A afectadas o citas nuevas rotas/inactivas) |
| `2` | fallo técnico: propuesta ilegible o inválida, corpus ausente, error del kernel Lean 4 o argumentos incorrectos |

Con `--skip-lean` el análisis es estructural y rápido, pero el informe no incluye la verificación en el kernel; un fallo del kernel convierte el resultado en `2` aunque el análisis estructural no detecte defectos.

### Paso 9 (opcional). Prueba de escala sintética

```powershell
python tools/bench_scale.py
```

Opciones: `--scenarios` (por defecto `2k,9k`), `--index-max-laws` y `--index-max-blocks` (mismos valores por defecto que la generación real: `10` y `4000`), `--results` (por defecto `results/bench-scale.json`) y `--root` (por defecto, el directorio actual).

Genera dos corpus sintéticos deterministas y compila cada uno en frío midiendo el pico de memoria de todos los procesos `lean` simultáneos. Resultados registrados:

| Escenario | Normas | Obligaciones | Teoremas | Generación | `Gen/` en disco | Compilación en frío | Pico privado |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `2k` | `2.000` | `33.040` | `808` | `0,433 s` | `3,84 MB` | `95,42 s` | `2.790,56 MB` |
| `9k` | `9.000` | `154.520` | `3.641` | `2,213 s` | `17,75 MB` | `371,29 s` | `3.080,28 MB` |

> **Aviso.** El banco de escala **elimina `Gen/`, `Gen.lean` y `.lake/build`** del directorio raíz **al inicio de cada escenario** (para garantizar una compilación en frío limpia) **y también al terminar cada escenario (o en caso de error)**, para no dejar corpus sintéticos en el proyecto. Ejecútalo solo después de haber completado y exportado la reproducción real, o sobre una copia desechable del repositorio; en caso contrario tendrás que repetir los pasos 3 y 4 para recuperar el corpus real. El script conserva en `results/bench-scale.json` los escenarios ya registrados y solo añade o actualiza los ejecutados, y exige Windows por el muestreo de memoria.

---

## 5. Resumen de tiempos y salidas esperadas

Corte de referencia `2026-12-12T21:09:49Z`, equipo de `6` núcleos. Los tiempos no registrados en los artefactos dependen de la red y del disco.

| Paso | Comando | Salida principal | Tiempo de referencia |
| :--- | :--- | :--- | ---: |
| Tests | `python -m unittest discover -s tests -v` | `73` tests, `OK` | `~9 s` |
| Núcleo | `lake build EsLaw` | `12` trabajos | `0,2 s` (incremental) |
| 1. Descarga | `python tools/fetch_boe.py --all-state` | `8.878` XML en `src-data/boe/`, `manifest.json` | no registrado |
| 2. Parseo | `python tools/parse_boe.py` | `parsed_corpus.json` (`351 MB`) | no registrado |
| 3. Generación | `python tools/generate_lean.py` | `1.776` módulos, `gen_summary.json` | no registrado |
| 4. Compilación | `lake build EsLaw Gen` | `3.567` trabajos, `build-log.txt` | `302,82 s` |
| 5. Verificación | `python tools/verify_build.py` | `2.603` teoremas limpios, testigos uno a uno e invariante `OK` | `10,7 s` con la compilación en caché |
| 6. Exportación | `python tools/export_results.py` | `6` ficheros generados + `3` registrados (`build-log.txt`, `bench-scale.json`, `audit-summary.json`) en `metadata.json` | no registrado |
| 7. Auditoría | `python tools/sample_audit.py --split {dev,holdout} …` | `240 + 240` casos en `src-data/audit/` | no registrado |
| 8. Linter | `python tools/lint_proyecto.py <propuesta>.json` | informe y código de salida | `~5,7 s` por ejemplo (`~0,8 s` kernel) |
| 9. Escala | `python tools/bench_scale.py` | `results/bench-scale.json` | `100,4 s` (`2k`), `394,0 s` (`9k`) |

### 5.1. Cifras de referencia del corte

| Magnitud | Valor | Artefacto |
| :--- | ---: | :--- |
| Normas estatales (vigentes / derogadas / anuladas / vigencia agotada) | `8.878` (`6.865` / `1.579` / `16` / `418`) | `results/counts.json` |
| Bloques en `p.chunks` (activos / inactivos) | `293.497` (`282.045` / `11.452`) | `results/counts.json` |
| Relaciones de Capa A | `73.863` | `results/counts.json` |
| Citas de Capa B | `296.854` | `results/counts.json` |
| Duplicados de precepto (únicos / apariciones) | `854` / `2.614` | `results/counts.json` |
| Cabeceras jerárquicas duplicadas (únicas / apariciones) | `4.005` / `15.018` | `results/counts.json` |
| *Shards* de índice y de pruebas | `888` / `888` | `results/counts.json` |
| Teoremas comprobados con `#print axioms` | `2.603` (`38` + `2.565`) | `results/counts.json` |
| Obligaciones únicas demostradas | `62.684` | `results/counts.json` |
| Trabajos de compilación | `3.567` | `results/metadata.json`, `results/build-log.txt` |
| Normas distintas en `dev` / `holdout` | `171` iniciales (`175` actuales) / `163` auditadas (`162` actuales) | `results/audit-summary.json` |
| Casos auditados | `240` + `240` (`238/240` *holdout* idénticos actuales) | `results/audit-summary.json` |
| Precisión ponderada de `inactive` en *holdout* | `97,8 %` | `results/audit-summary.json` |
| Fidelidad estructural de `duplicate` en *holdout* | `96,7 %` | `results/audit-summary.json` |
| Abstenciones correctas en `unresolved` (*holdout*) | `65,0 %` | `results/audit-summary.json` |

La interpretación de cada categoría, las tasas de precisión con intervalos de Wilson al `95 %` y los límites conocidos del extractor están documentados en [`VERIFICATION.md`](VERIFICATION.md). En resumen: las `62.684` obligaciones y los `2.603` teoremas demuestran la coherencia estructural del modelo extraído del XML; la calidad de la extracción en lenguaje natural se mide empíricamente con la auditoría de la muestra reservada.
