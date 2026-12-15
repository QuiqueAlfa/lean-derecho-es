/*
 * Índice de citas del BOE · API estática del explorador.
 *
 * Script clásico sin dependencias. Debe ejecutarse antes que el resto de JS de la
 * página. Expone window.IndiceBOE con:
 *   corte                     cadena ISO del corte de datos
 *   normas()                  Promise<Norma[]>
 *   articulos(idNorma)        Promise<Articulo[]>
 *   consulta(idNorma, idBloque[, opciones])
 *                             Promise<{norma, articulo, citas}>
 * Contrato completo, alcance y límites en web/scripts/indice.md.
 *
 * Los datos se cargan bajo demanda como scripts clásicos relativos a este archivo
 * (funciona con file:// y en una subcarpeta de GitHub Pages). Cada lote se contrasta
 * con el SHA-256 y el tamaño del manifiesto de abajo, con el corte y con la huella del
 * corpus antes de usarse. Un fallo se comunica siempre como IndiceError, nunca como
 * una lista vacía o un cero.
 */
(function (global) {
  'use strict';

  /* <manifiesto-generado> */
  const MANIFIESTO = {"corte": "2026-12-12T21:09:49Z", "entradas": {"audit_summary": "7e17fbe6e069dce489936d9d008d9b41652c83f09f164f2d9d82eb3f307656d7", "counts": "91bba90d90de8b79c769ddde45cf8edf1a70e4c90c1b95318310422749a14578", "dangling_csv": "fcebd481eb1b19fed89950b759c547365c44247f87c77fc7d276769554636a10", "duplicate_csv": "1e7f3f1f34ecd078aef740bf4047b1da47df8b8bda77ce8fe00d55eaf6e484e4", "inactive_csv": "4b98c8874f6d672844e4266460ea33e9db3c06d671e08911380b74116c84a052", "manifest": "55a15ea0ba24615d046401a8c4ce47e8db587fc3de52ea5d559f342259c22230", "metadata_fecha_corte": "2026-12-12T21:09:49Z", "parsed_corpus": "bdd7ddecff7e6ae65b869f1227dac9999541c1761bee95140a06349019e273c9"}, "esquema": 1, "fichas": 48, "generador": "c25dadef5622d9b625890cbee589f331b5d5ae4255dc2d994d32d0b3d0144c96", "hallazgos": {"dangling": ["hallazgos-00"], "duplicados": ["hallazgos-01"], "inactivas": ["hallazgos-02", "hallazgos-03", "hallazgos-04", "hallazgos-05", "hallazgos-06", "hallazgos-07"]}, "huella": "bdd7ddecff7e6ae65b869f1227dac9999541c1761bee95140a06349019e273c9", "lotes": {"citas-000": ["17cb13b372f5704cefb127e247d7f68ca9f1342d84dc61ca7e11e4c6f27c3461", 464650], "citas-001": ["6629fd156d63eb6c157ae27ee5612f40e0740802bb5bfd02220607daf8308674", 465822], "citas-002": ["d987917d6703d29626db41658349eec426654e302c8a0f724320086e8f06bcda", 417024], "citas-003": ["05843c91ccbd6125d5429c2a370a7593edf0969cf6acf5120c68ca711533cd07", 415309], "citas-004": ["5178c2a4368b999da1955ff9f03343d8bfe426c641c580e2d56e8f9131459ba8", 415718], "citas-005": ["be151563d1a3371f20875aaa767065d1538d631da0ba67aad94b69c713e1153c", 463421], "citas-006": ["c34b91102b1cfb075f5aae57c500d5939e322bac27e65a08e18afebc4090af47", 453930], "citas-007": ["9190009949c53027557f8b49d8bdb0662ce5ce7f6f22ff7996d1ff6b01c7036d", 445726], "citas-008": ["fe3c49f7c72f6fff03bc8329e21914086a00934aa7bad69bd4f7c3cddcacbd37", 450432], "citas-009": ["40c2c453ea2ead76c44f718ef15566a10bf28623dac4aefff50f6293c13703cd", 439666], "citas-010": ["c0cf9e2bcfa1b6131b3e113eb72b3b2d2600636586c0e1ea37bb791e9b70cafc", 448650], "citas-011": ["7ba678b10b61c0294da3a168d6388b33ab1d9fd568f4de14a3acdd4937ac5f34", 449439], "citas-012": ["3c65bb45f3b1e0741fa71b442de54d2f4cf45637efeba35c55eca3ec4253a6e4", 444450], "citas-013": ["d2610c4ba19c66209a6bb8282430585c235c7da863f173a54800f0fe92c596c2", 449627], "citas-014": ["a4ac6a3badc7228d87107b48903ebbeeed89eab02cd6682a254efb3f7f91ca98", 440706], "citas-015": ["35cd3e9ab5139a41566c25226f39d88c7bfd4df7de75677076fd1942ce82a819", 445637], "citas-016": ["461debb5bcc59b669966416aa4c71816c91987c813b23804b69aed10fbfd788c", 439092], "citas-017": ["2c19269950292dc5333c4429fe46c117eafc6a36a7f377b9560280f579ce141f", 438294], "citas-018": ["1d96d02f3571824747b2796d87bc8b5b90517af442e06c2e370fe8d05473eec5", 422252], "citas-019": ["847f6f63dc116bfb0f963a98ba407c920dd574cfd87e87dba08c2d344177e276", 431618], "citas-020": ["7df49fbe6561e92287ad8bc3675af8d4eed263a10f7736abd4479c70a94c53de", 436677], "citas-021": ["6c09f4a3855300517ddfec71777c4078a4f281bed4bb61a4d394dffc94501f56", 447897], "citas-022": ["a40ed8a0c9d3676bf03dd4ac6471bdc2bfe2b4f763494230892f0d1ae8c8bc53", 440039], "citas-023": ["4908069487ffcea259e4754112be8018320ae09b6c764dc7549251cfb3c5aa7a", 442091], "citas-024": ["a1ef92cd13e242de382d61873cafd8b1c47e8cec260034cfb59ea550a6e05e1f", 446535], "citas-025": ["4da3bdcb4cddcdbd4873b3cdcf9fde1bd7362ce468fad24fe2f618154ff35cf3", 448368], "citas-026": ["6470163a0e449a9d8b7dbf9edbcccab0e6fde5b6e353f217b76bed777d6dc142", 451495], "citas-027": ["daade97a37b6ea6448458dc3071aa88081cd488421cf002bc103127e44845705", 450505], "citas-028": ["4160958d9e816c325bf110d282d1f73f21a6f199ca9aeeb51d9d87ecd8eb6592", 447744], "citas-029": ["28cfc28d82afbb7615c36c9298d1620ae3d81d6aad11a851679b038d4c36a4ef", 451050], "citas-030": ["4cc24846a9684e829f2a191897f03f0a555c74cfe7870a44cd3564044f2e6405", 438104], "citas-031": ["51b452d2ac3909aabb43b55f69ad537e12879a0aa42d407f2c9d8a472cf75d09", 448880], "citas-032": ["4819159362756112a30f1b4965dbed236d55080dfa932d2575500adea58a9b88", 447141], "citas-033": ["2f28614c0f207f1b0d751a258a05427b170c860991f143ccccc5137c160710ca", 420048], "citas-034": ["b07d36fb5f8bc9857c3393a20d3cb0d3dbc2b2de5580190376d40fb4db4f2123", 421482], "citas-035": ["1b577e04690332ee6daffd9527b63ea7498e2225a1ba98f659a340015a65d76e", 444783], "citas-036": ["84ab5e04eddb5362107887b3bc85dff6995403d71f013ab8e9e564ce96858bbd", 443642], "citas-037": ["e139271e136957cb70719709997e0d40db468972f7651aa1758b169892837ec2", 443798], "citas-038": ["0f6ad4fe3882e98ab14b646363045f35377dd62aafd7680bb02c27cf37e8ee17", 447710], "citas-039": ["68fa9ae93dc12c55acbf4916068627797ac3ad8df89be9940748a262c1ea1498", 454201], "citas-040": ["f57dacd8661c1da95776b0ed62b0e0d7ab6def7c05e26e8863e483ae7ced6efc", 450399], "citas-041": ["32027675b472b687c34f2481f882d25d609e629e70ccd3e93d2a5ce1a51c3150", 450842], "citas-042": ["25904bf306089cc694d7fa83415da2523673e2dcfd137df0c081330eb78ff36a", 451730], "citas-043": ["77c1c60f26d300b15656efede8bfa6cfa7b110414daebd5dab6f6af254167082", 447259], "citas-044": ["5af525133e10584f6fdaf7b4f726ae5331fb8d431548955de843feaecf775b61", 460050], "citas-045": ["d35784cfb848df3aa15e4f315d7abebe755ad5858563bf6ff7d06e5573519d09", 238370], "fichas-000": ["cf3ab52f8a135309dea922ce4f0a46901394f3021d430b2be5551b1956d02d68", 511654], "fichas-001": ["69900e3eea531e4a4a0a8635379f3edcc6280d076b800a719b4f4c265d62e7a4", 453718], "fichas-002": ["a8c0faf4fd40153018b1e82c3376baec939882d06eb85d750b7820c87fec9aa9", 569364], "fichas-003": ["fd26c7460f52b42b36dc9210569fa90783b713f2067acffb9dd895f2689303a7", 488970], "fichas-004": ["9a165b1cfd99e139d2713c33f88d84a9dd9ac495c04102a2872c910ddeac9a69", 612937], "fichas-005": ["ae2e4f387bf5622a16acb39f466d4a287b8eef1941af2f0de123d17189c8b894", 494679], "fichas-006": ["1038b360d41001d283b6b6e3b162a628710cfaf0421fce5ec3d9be114b864793", 587785], "fichas-007": ["4127f252f5c1d1623ca5aed006e19b2f260c6f7a02c99b786fb578e259ed40aa", 438106], "fichas-008": ["0978eb31b26c0c1e0343b83210c61116a3e4adc6c187277e98ae7a00bcb18f05", 613099], "fichas-009": ["7257879c6501b453af2eafb2997231568dba92ebd2825baf86a08cf59e7325c6", 589947], "fichas-010": ["d062fef565d767ea754cb6505b36c3cced37bc288b32cd7efa9ec4cf3cdebb08", 584035], "fichas-011": ["43e277dbd9652a9c4729b15c43d6ed76d71f68ab3e7e74128db453856f4b1212", 663880], "fichas-012": ["7fc9799b0a1d1d575cdd7e0dfa2b8145335991001b2462e700bd876f5b0ade9e", 512652], "fichas-013": ["0df73c50fb896ef2b9977d42ecbaaa4d08063881532221d2e5e7c522b4b28dc2", 590915], "fichas-014": ["5176129997bbaca86c54080910218302ec28ba0b6d41b6541e48b53d9d4edf24", 581805], "fichas-015": ["112a0d918a0cb1d62c6e75870c0c78cbcb672b324796e476717966dc05ddda6e", 522622], "fichas-016": ["8e60f6589ccbcafa916a7a131a345a66eaba2b08929f21a5f82b1b8439394000", 491068], "fichas-017": ["9023be29be5faa89795c516b77b63611160b7fb801e38c61b901eb6c1378ced7", 670545], "fichas-018": ["dbf77937120a34eaeae136357296388001fe88b17c701b458261beb2674e9b5b", 439622], "fichas-019": ["2389710ce052fee17dca5f7db749eeb5d4c4fd49dfd059a7802edcedb97a364e", 498471], "fichas-020": ["337ba6c01df53eed6c0ca0dcc9ccbaa0be5f2db63529d4cac762a27296121fe7", 478540], "fichas-021": ["f77d384e07166bb4659b62acb75e278ab472f9e1bfb5fad91bdaf4740ef0f81a", 520603], "fichas-022": ["afb47e265615d11ff0d96e36e6ff0ee93876fbf6c05c1ff5c94d31bb698af929", 579711], "fichas-023": ["d4dd7ce8ddaeb2ef1b879bad7dce9a06d6887b89db003492c2a10f796a2b8ad0", 472367], "fichas-024": ["1717b86a4494b191410835f1575100f8a0944a738852955ebe683c398f3b57b6", 558956], "fichas-025": ["6b583cb46d86834da792741b35313b16aeb189dc5e0fc00c7afb8c9be41dd4b1", 455548], "fichas-026": ["2584459f4f01f975234f6661169aa89be156b9fcbe1a021d6eadd6fc04dde447", 584584], "fichas-027": ["7ed5f912835fd714a9c734223c69df98d790c2b8cba7f08c616d168c8101c157", 511355], "fichas-028": ["840a41816903fca6d85ba2a1aca3ee645787dfcdbbb01a796511de5b8624c766", 553008], "fichas-029": ["5b3c2d3fe5d3a90f064c55f19d8ea2f6746d6bb57dc8c61dfb0718433e1fbcbe", 563996], "fichas-030": ["6609ba831b7a7da289fa8e2495f389d4c6af7cdfe6c9689b834d34951150390e", 593075], "fichas-031": ["a2df84da55b87565ddec9ac4f6481eb87d14b0f67e7162b53fb3435198ecbae8", 500825], "fichas-032": ["fc0ae5b85b99253fd56da97360106d70c2777e645f47abf99b4315eeaf5c2d90", 715629], "fichas-033": ["19112cac37d2dd506a427b9fad9a710893bb21a90990ffeff3abf20d8e411107", 451699], "fichas-034": ["5fe34313aa88173e2ea3f028ac09649bcf1057df6430e94652f134560e50a446", 534505], "fichas-035": ["ed51465a8c19781a4ae5a245f0f6c61364f77170fca505e694a0ca2c94ea2b04", 511386], "fichas-036": ["7b838c7de786ff1a654b5cd686888f1e3a3be1199e371e8594f7f08230c641d0", 700369], "fichas-037": ["77ebcb2656bbbadbf2c218f8d40c9709edbe68d70b8577d67111ca741c99ecc7", 745637], "fichas-038": ["d108518b77a247637d7d173ff24e8fb6aaaa1645cdca34d52c01a5bf7c29c1e2", 481770], "fichas-039": ["33a25cee9a6790ee12197e5261e7e138c0ad5532122c69327415d34bacbca55b", 738617], "fichas-040": ["d52fe17a982f9241f25c9c0b5b516ff488276a252121951052d0b2a1abe875bb", 542256], "fichas-041": ["db445c3cbb08d378264f58f28c766f9798467a29aec0867e2c413ecd9a9aa03f", 820541], "fichas-042": ["5a342d6c9ff8ab96d4b66e8f1ba475c7b0766911f64b3b48d58292ee90844b4f", 600724], "fichas-043": ["4fae124c987c1d81888e662f8e5152710d4f1e0578967c0a688668d10723503e", 539325], "fichas-044": ["4d8b8b771defbeb67d5ebb352a5913833d0389bc1db0a6ac26f545367404eb9a", 701447], "fichas-045": ["ce7d25ac3c172ceb6d323adfbdb118758df06330cb5627bf4437490c0b5be6f1", 495011], "fichas-046": ["29e1c59e4dcb41c1f625cc69821aa977b3daa6dd12115acb3410f0cbbbc38ac7", 633983], "fichas-047": ["432c0a5fe8d2b528d7a0d451e2230b0d52bdc40a77fae808ff80c7384bb1b4de", 468314], "hallazgos-00": ["efd346751aa001dd7ceb0d74e664eb5be6d59d07753b92b5e0067e6d6944ba5c", 121397], "hallazgos-01": ["efe36d7e1c04b8a369c9b99e6d1b0e823108d943119a33b5724ba8d0edefdddb", 95235], "hallazgos-02": ["211edcb3fe026f6fc0dc1ff4a5a01c099682563adc2b71efa7beded42ace1dc7", 423734], "hallazgos-03": ["ae9cbb58708b9941c6ec8ede1a8281f7c7e873e7098d93e475a94f746fd7af0d", 426258], "hallazgos-04": ["d2edc6b43ecc87c508220a6c908ca1607a88cf2cf041ea2dded769fdefa25e20", 426538], "hallazgos-05": ["157fa36567d66cf9a1d17e25f48e58489b21f24cccd3d29385425989b38037e6", 423874], "hallazgos-06": ["6d692034c58ba337b22c64cdad4866b252b8cf084c3d59e7a6c4016ec05bd980", 426391], "hallazgos-07": ["473a532e5b86157180bfe94d8fd855b43c15e1f68500e53aa6e14ce34272ff35", 296819], "normas-00": ["73e4b76054484dbba4a8637918396e3ac89e5674667cfd9b98a4ffb30dff1fee", 311890], "normas-01": ["737fb0461156ecd595f334bf86566aeb27ec7513708a47f46d0373f59dd378f7", 339395], "normas-02": ["5c961a598930056b4e2cb99e236fae21625a5bf8f428663a796f6ed667f72ca5", 349376], "normas-03": ["47988f80212ab85557971f55b99eebabe8b2a6b17f14c951aa88cd52dea18e51", 362909], "normas-04": ["246ba97516f18245878baf06426ee9fa97d3a45c254c15e21f053442c3a0b294", 372687], "normas-05": ["d09d252cad10448515dd86e43a9b0faaa39d95e76aded91a412ced6ef710c7a2", 429939], "normas-06": ["7cc59f7a94bd96d34457c8f381e921809ec5c4caf2d7cb2b70b6c005f4e83ca9", 431634], "normas-07": ["1fbabbfb9502c81c103c150c80b2792d5733e343e946a804109382e253be58c8", 157181]}, "normas": ["normas-00", "normas-01", "normas-02", "normas-03", "normas-04", "normas-05", "normas-06", "normas-07"], "resumen": {"articulos": 233532, "articulosVigentes": 181372, "citasAsignadas": 156065, "citasDesignacionAmbigua": 1134, "citasPropioBloque": 761, "citasValidas": 157960, "normas": 8878, "normasVigentes": 6865}, "ruta": "datos/indice/"};
  /* </manifiesto-generado> */

  const ESQUEMA = 1;
  const ESPERA_MS = 30000;
  const ID_NORMA = /^BOE-A-\d{4}-\d{1,6}$/;
  const ID_BLOQUE = /^[A-Za-z0-9._()\-]{1,64}$/;
  const SHA = /^[0-9a-f]{64}$/;
  const ESTADOS = ['vigente', 'derogada', 'anulada', 'vigencia_agotada'];
  const CLASES = ['articulo', 'articulo_unico', 'disposicion_adicional', 'disposicion_transitoria',
    'disposicion_derogatoria', 'disposicion_final'];
  const MAX = { tituloNorma: 2000, corto: 90, rango: 120, alias: 12, aliasTexto: 200, numero: 80,
    encabezado: 300, tituloBloque: 200, fragmento: 300, nota: 320, citas: 1000000 };
  const HALLAZGOS_CLASES = ['dangling', 'duplicados', 'inactivas'];
  const INACTIVAS_CATS = ['inactive_law_block', 'inactive_law', 'inactive_block'];
  const BOE = 'https://www.boe.es/buscar/act.php?id=';

  if (global.IndiceBOE && global.IndiceBOE.__api === ESQUEMA) return; // cargado dos veces

  class IndiceError extends Error {
    constructor(codigo, mensaje, opciones) {
      super(mensaje);
      this.name = 'IndiceError';
      this.codigo = codigo;
      this.reintentable = !!(opciones && opciones.reintentable);
      this.detalle = (opciones && opciones.detalle) || null;
    }
  }
  const error = (codigo, mensaje, opciones) => new IndiceError(codigo, mensaje, opciones);
  const rechazo = (codigo, mensaje, opciones) => Promise.reject(error(codigo, mensaje, opciones));

  /* ------------------------------------------------------------------ SHA-256 */
  const K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);

  function sha256Hex(bytes) {
    const n = bytes.length;
    const total = Math.ceil((n + 9) / 64) * 64;
    const buf = new Uint8Array(total);
    buf.set(bytes);
    buf[n] = 0x80;
    const dv = new DataView(buf.buffer);
    dv.setUint32(total - 8, Math.floor(n / 0x20000000));
    dv.setUint32(total - 4, (n * 8) >>> 0);
    const w = new Uint32Array(64);
    let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
    let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
    const r = (x, k) => (x >>> k) | (x << (32 - k));
    for (let off = 0; off < total; off += 64) {
      for (let t = 0; t < 16; t++) w[t] = dv.getUint32(off + 4 * t);
      for (let t = 16; t < 64; t++) {
        const a = w[t - 15], b = w[t - 2];
        w[t] = (w[t - 16] + (r(a, 7) ^ r(a, 18) ^ (a >>> 3)) + w[t - 7] + (r(b, 17) ^ r(b, 19) ^ (b >>> 10))) | 0;
      }
      let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
      for (let t = 0; t < 64; t++) {
        const t1 = (h + (r(e, 6) ^ r(e, 11) ^ r(e, 25)) + ((e & f) ^ (~e & g)) + K[t] + w[t]) | 0;
        const t2 = ((r(a, 2) ^ r(a, 13) ^ r(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      h0 = (h0 + a) | 0; h1 = (h1 + b) | 0; h2 = (h2 + c) | 0; h3 = (h3 + d) | 0;
      h4 = (h4 + e) | 0; h5 = (h5 + f) | 0; h6 = (h6 + g) | 0; h7 = (h7 + h) | 0;
    }
    return [h0, h1, h2, h3, h4, h5, h6, h7].map(x => (x >>> 0).toString(16).padStart(8, '0')).join('');
  }

  function fnv1a32(texto) {
    const bytes = new TextEncoder().encode(texto);
    let v = 0x811c9dc5;
    for (const b of bytes) { v ^= b; v = Math.imul(v, 0x01000193) >>> 0; }
    return v >>> 0;
  }

  /* ------------------------------------------------------------------ validación */
  const esEntero = (v, min, max) => Number.isInteger(v) && v >= min && v <= max;
  const esTexto = (v, max, vacio) => typeof v === 'string' && v.length <= max && (vacio || v.length > 0);
  function exigir(condicion, lote, que) {
    if (!condicion) throw error('DATOS_INVALIDOS', 'El lote ' + lote + ' no tiene el formato esperado (' + que + ').',
      { detalle: { lote } });
  }

  function manifiestoValido(m) {
    try {
      return !!m && m.esquema === ESQUEMA && typeof m.corte === 'string' &&
        /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(m.corte) && SHA.test(m.huella) &&
        typeof m.ruta === 'string' && /^[a-z0-9/_-]+\/$/.test(m.ruta) &&
        esEntero(m.fichas, 1, 4096) && Array.isArray(m.normas) && m.normas.length > 0 &&
        m.lotes && typeof m.lotes === 'object' &&
        Object.keys(m.lotes).every(k => /^(normas|citas|fichas|hallazgos)-\d{2,3}$/.test(k) &&
          Array.isArray(m.lotes[k]) && SHA.test(m.lotes[k][0]) && esEntero(m.lotes[k][1], 1, 64e6)) &&
        m.normas.every(k => Object.prototype.hasOwnProperty.call(m.lotes, k)) &&
        (!m.hallazgos || (typeof m.hallazgos === 'object' && HALLAZGOS_CLASES.every(c =>
          Array.isArray(m.hallazgos[c]) && m.hallazgos[c].every(k => Object.prototype.hasOwnProperty.call(m.lotes, k)))));
    } catch (e) { return false; }
  }
  const DISPONIBLE = manifiestoValido(MANIFIESTO);

  /* ------------------------------------------------------------------ carga de lotes */
  function base() {
    const actual = global.document && global.document.currentScript;
    const desde = (actual && actual.src) || (global.document && global.document.baseURI) || global.location.href;
    return new URL(DISPONIBLE ? MANIFIESTO.ruta : 'datos/indice/', desde).href;
  }
  const BASE = (() => { try { return base(); } catch (e) { return null; } })();

  const recibidos = new Map();   // nombre -> carga (cadena) recibida por el lote
  const esperando = new Set();   // nombres en vuelo
  const cache = new Map();       // nombre -> Promise<objeto validado>

  Object.defineProperty(global, '__indiceBOE', {
    configurable: false, enumerable: false, writable: false,
    value: function (nombre, carga) {
      if (typeof nombre === 'string' && esperando.has(nombre) && typeof carga === 'string' && !recibidos.has(nombre)) {
        recibidos.set(nombre, carga);
      }
    },
  });

  function insertarScript(nombre) {
    return new Promise((resolver, rechazar) => {
      const doc = global.document;
      if (!doc || !doc.createElement || !BASE) {
        rechazar(error('ENTORNO_NO_COMPATIBLE', 'No hay documento para cargar los datos del índice.'));
        return;
      }
      const s = doc.createElement('script');
      let terminado = false;
      const fin = (fallo) => {
        if (terminado) return;
        terminado = true;
        clearTimeout(reloj);
        s.onload = s.onerror = null;
        if (s.parentNode) s.parentNode.removeChild(s);
        if (fallo) rechazar(fallo); else resolver();
      };
      const reloj = setTimeout(() => fin(error('CARGA_FALLIDA',
        'Se agotó el tiempo al cargar los datos del índice (' + nombre + ').',
        { reintentable: true, detalle: { lote: nombre, motivo: 'tiempo' } })), ESPERA_MS);
      s.onload = () => fin(null);
      s.onerror = () => fin(error('CARGA_FALLIDA', 'No se pudo cargar el archivo de datos ' + nombre + '.',
        { reintentable: true, detalle: { lote: nombre, motivo: 'red' } }));
      s.async = true;
      s.charset = 'utf-8';
      s.src = BASE + nombre + '.js?v=' + MANIFIESTO.lotes[nombre][0].slice(0, 12);
      (doc.head || doc.documentElement || doc.body).appendChild(s);
    });
  }

  function cargarLote(nombre, tipo, validar) {
    if (!DISPONIBLE) return rechazo('ENTORNO_NO_COMPATIBLE', 'El índice no incluye un manifiesto válido.');
    if (cache.has(nombre)) return cache.get(nombre);
    const info = Object.prototype.hasOwnProperty.call(MANIFIESTO.lotes, nombre) ? MANIFIESTO.lotes[nombre] : null;
    if (!info) return rechazo('DATOS_INVALIDOS', 'El manifiesto no incluye el lote ' + nombre + '.', { detalle: { lote: nombre } });
    esperando.add(nombre);
    recibidos.delete(nombre);
    const promesa = insertarScript(nombre).then(() => {
      const carga = recibidos.get(nombre);
      if (typeof carga !== 'string') {
        throw error('CARGA_FALLIDA', 'El archivo ' + nombre + ' no entregó datos.',
          { reintentable: true, detalle: { lote: nombre, motivo: 'vacio' } });
      }
      if (typeof TextEncoder !== 'function') throw error('ENTORNO_NO_COMPATIBLE', 'El navegador no ofrece TextEncoder.');
      const bytes = new TextEncoder().encode(carga);
      if (bytes.length !== info[1] || sha256Hex(bytes) !== info[0]) {
        throw error('DATOS_ALTERADOS', 'El lote ' + nombre + ' no coincide con la huella SHA-256 del manifiesto.',
          { reintentable: true, detalle: { lote: nombre } });
      }
      let datos;
      try { datos = JSON.parse(carga); } catch (e) { exigir(false, nombre, 'JSON'); }
      exigir(datos && typeof datos === 'object' && !Array.isArray(datos), nombre, 'objeto');
      exigir(datos.v === ESQUEMA && datos.tipo === tipo && datos.lote === nombre, nombre, 'cabecera');
      if (datos.corte !== MANIFIESTO.corte || datos.huella !== MANIFIESTO.huella) {
        throw error('CORTE_DISTINTO', 'El lote ' + nombre + ' pertenece a otro corte de datos.',
          { detalle: { lote: nombre, corte: String(datos.corte), esperado: MANIFIESTO.corte } });
      }
      return validar(datos, nombre);
    }).finally(() => {
      esperando.delete(nombre);
      recibidos.delete(nombre);
    });
    cache.set(nombre, promesa);
    promesa.catch(() => { if (cache.get(nombre) === promesa) cache.delete(nombre); });
    return promesa;
  }

  /* ------------------------------------------------------------------ objetos públicos */
  const normasPorId = new Map();
  const congelar = Object.freeze;

  function norma(fila, lote) {
    exigir(Array.isArray(fila) && fila.length === 6, lote, 'norma');
    const [id, titulo, corto, rango, estado, alias] = fila;
    exigir(typeof id === 'string' && ID_NORMA.test(id), lote, 'id de norma');
    exigir(esTexto(titulo, MAX.tituloNorma) && esTexto(corto, MAX.corto) && esTexto(rango, MAX.rango), lote, 'texto de norma');
    exigir(ESTADOS.includes(estado), lote, 'estado');
    exigir(Array.isArray(alias) && alias.length <= MAX.alias && alias.every(a => esTexto(a, MAX.aliasTexto)), lote, 'alias');
    const previa = normasPorId.get(id);
    if (previa) return previa;
    const n = congelar({
      id, titulo, corto, rango, vigente: estado === 'vigente', alias: congelar(alias.slice()),
      estado, url: BOE + id,
    });
    normasPorId.set(id, n);
    return n;
  }

  function validarNormas(datos, lote) {
    exigir(Array.isArray(datos.normas), lote, 'normas');
    return congelar(datos.normas.map(f => norma(f, lote)));
  }

  function validarFichas(datos, lote) {
    exigir(datos.partes === MANIFIESTO.fichas && Array.isArray(datos.fichas), lote, 'fichas');
    const parte = Number(lote.slice(7));
    const totalCitas = Object.keys(MANIFIESTO.lotes).filter(k => k.startsWith('citas-')).length;
    const mapa = new Map();
    for (const ficha of datos.fichas) {
      exigir(Array.isArray(ficha) && ficha.length === 2 && Array.isArray(ficha[1]), lote, 'ficha');
      const n = norma(ficha[0], lote);
      exigir(fnv1a32(n.id) % MANIFIESTO.fichas === parte && !mapa.has(n.id), lote, 'reparto');
      const vistos = new Set();
      const arts = ficha[1].map(f => {
        exigir(Array.isArray(f) && f.length === 13, lote, 'artículo');
        const [id, numero, titulo, clase, flags, total, internas, normasExt, propio, c0, c1, hermanos, designacion] = f;
        exigir(typeof id === 'string' && ID_BLOQUE.test(id) && !vistos.has(id), lote, 'id de bloque');
        vistos.add(id);
        exigir(esTexto(numero, MAX.numero) && esTexto(titulo, MAX.encabezado, true) && esTexto(designacion, MAX.numero + 40),
          lote, 'texto de artículo');
        exigir(esEntero(clase, 0, CLASES.length - 1) && esEntero(flags, 0, 15), lote, 'clase');
        exigir(esEntero(total, 0, MAX.citas) && esEntero(internas, 0, total) && esEntero(normasExt, 0, total - internas) &&
          esEntero(propio, 0, MAX.citas), lote, 'recuentos');
        exigir(total === 0 ? c0 === -1 && c1 === -1 : esEntero(c0, 0, totalCitas - 1) && esEntero(c1, c0, totalCitas - 1),
          lote, 'punteros');
        exigir(Array.isArray(hermanos) && hermanos.every(h => typeof h === 'string' && ID_BLOQUE.test(h)), lote, 'hermanos');
        const vigente = (flags & 1) === 1;
        exigir(!vigente || (n.vigente && (flags & 8) === 8), lote, 'vigencia');
        return {
          publico: congelar({
            id, numero, titulo, vigente, clase: CLASES[clase], designacion, especial: (flags & 4) === 4,
            ambiguo: (flags & 2) === 2, nCitas: total, nInternas: internas, nExternas: total - internas,
            nNormasExternas: normasExt, nPropioBloque: propio, url: BOE + n.id + '#' + encodeURIComponent(id),
          }),
          lotes: [c0, c1], hermanos: congelar(hermanos.slice()),
        };
      });
      const porBloque = new Map(arts.map(a => [a.publico.id, a]));
      mapa.set(n.id, { norma: n, lista: congelar(arts.map(a => a.publico)), porBloque });
    }
    return mapa;
  }

  function validarCitas(datos, lote) {
    exigir(Array.isArray(datos.normas) && Array.isArray(datos.grupos), lote, 'citas');
    const fuentes = datos.normas.map(f => norma(f, lote));
    const grupos = new Map();
    for (const g of datos.grupos) {
      exigir(Array.isArray(g) && g.length === 3 && typeof g[0] === 'string' && ID_NORMA.test(g[0]) &&
        typeof g[1] === 'string' && ID_BLOQUE.test(g[1]) && Array.isArray(g[2]), lote, 'grupo');
      const clave = g[0] + '#' + g[1];
      exigir(!grupos.has(clave), lote, 'grupo repetido');
      grupos.set(clave, g[2].map(f => {
        exigir(Array.isArray(f) && f.length === 5, lote, 'cita');
        const [i, bloque, titulo, texto, ocurrencia] = f;
        exigir(esEntero(i, 0, fuentes.length - 1), lote, 'norma de origen');
        exigir(typeof bloque === 'string' && ID_BLOQUE.test(bloque), lote, 'bloque de origen');
        exigir(esTexto(titulo, MAX.tituloBloque, true) && esTexto(texto, MAX.fragmento), lote, 'texto de cita');
        exigir(esEntero(ocurrencia, 0, 1e9), lote, 'ocurrencia');
        const origen = fuentes[i];
        return congelar({
          norma: origen, bloque, titulo, texto, interna: origen.id === g[0], ocurrencia,
          url: BOE + origen.id + '#' + encodeURIComponent(bloque),
        });
      }));
    }
    return grupos;
  }

  function validarHallazgos(datos, lote) {
    exigir(HALLAZGOS_CLASES.includes(datos.clase) && Array.isArray(datos.normas) && Array.isArray(datos.items), lote, 'hallazgos');
    const tabla = datos.normas.map(f => norma(f, lote));
    const clase = datos.clase;
    const salida = datos.items.map(f => {
      if (clase === 'dangling') {
        exigir(Array.isArray(f) && f.length === 8, lote, 'dangling');
        const [si, blk, stit, ti, desig, texto, verif, nota] = f;
        exigir(esEntero(si, 0, tabla.length - 1) && esEntero(ti, 0, tabla.length - 1), lote, 'norma');
        exigir(typeof blk === 'string' && ID_BLOQUE.test(blk), lote, 'bloque');
        exigir(esTexto(stit, MAX.tituloBloque, true) && esTexto(desig, MAX.numero + 40) &&
          esTexto(texto, MAX.fragmento) && esEntero(verif, 0, 1) && esTexto(nota, MAX.nota, true), lote, 'texto');
        const src = tabla[si], tgt = tabla[ti];
        return congelar({
          origen: src, bloque: blk, tituloBloque: stit, destino: tgt, designacion: desig,
          texto, propia: src.id === tgt.id, verificado: verif === 1, nota,
          urlOrigen: BOE + src.id + '#' + encodeURIComponent(blk),
          urlDestino: BOE + tgt.id,
        });
      }
      if (clase === 'duplicados') {
        exigir(Array.isArray(f) && f.length === 7, lote, 'duplicado');
        const [ni, desig, veces, bloques, esDisp, verif, nota] = f;
        exigir(esEntero(ni, 0, tabla.length - 1) && esTexto(desig, MAX.numero + 40) && esEntero(veces, 2, 1000), lote, 'duplicado');
        exigir(Array.isArray(bloques) && bloques.length >= 2 && bloques.every(b => typeof b === 'string' && ID_BLOQUE.test(b)), lote, 'bloques');
        exigir(esEntero(esDisp, 0, 1) && esEntero(verif, 0, 1) && esTexto(nota, MAX.nota, true), lote, 'texto');
        const n = tabla[ni];
        return congelar({
          norma: n, designacion: desig, veces, bloques: congelar(bloques.slice()),
          esDisposicion: esDisp === 1, verificado: verif === 1, nota,
          url: BOE + n.id + '#' + encodeURIComponent(bloques[0]),
        });
      }
      exigir(Array.isArray(f) && f.length === 9, lote, 'inactiva');
      const [cat, si, blk, stit, ti, desig, texto, verif, nota] = f;
      exigir(esEntero(cat, 0, INACTIVAS_CATS.length - 1) && esEntero(si, 0, tabla.length - 1) && esEntero(ti, 0, tabla.length - 1), lote, 'inactiva');
      exigir(typeof blk === 'string' && ID_BLOQUE.test(blk), lote, 'bloque');
      exigir(esTexto(stit, MAX.tituloBloque, true) && esTexto(desig, MAX.numero + 40) &&
        esTexto(texto, MAX.fragmento) && esEntero(verif, 0, 1) && esTexto(nota, MAX.nota, true), lote, 'texto');
      const src = tabla[si], tgt = tabla[ti];
      return congelar({
        categoria: INACTIVAS_CATS[cat], origen: src, bloque: blk, tituloBloque: stit,
        destino: tgt, designacion: desig, texto, verificado: verif === 1, nota,
        urlOrigen: BOE + src.id + '#' + encodeURIComponent(blk),
        urlDestino: BOE + tgt.id,
      });
    });
    return congelar(salida);
  }

  /* ------------------------------------------------------------------ API */
  function comprobarId(idNorma) {
    if (typeof idNorma !== 'string' || !ID_NORMA.test(idNorma.trim())) {
      throw error('ARGUMENTO_INVALIDO', 'Identificador BOE no válido: se espera BOE-A-AAAA-NNNNN.',
        { detalle: { idNorma: String(idNorma).slice(0, 80) } });
    }
    return idNorma.trim();
  }

  let catalogo = null;
  function normas() {
    if (!catalogo) {
      catalogo = Promise.all(DISPONIBLE ? MANIFIESTO.normas.map(n => cargarLote(n, 'normas', validarNormas))
        : [rechazo('ENTORNO_NO_COMPATIBLE', 'El índice no incluye un manifiesto válido.')])
        .then(partes => {
          const todas = [].concat(...partes);
          if (MANIFIESTO.resumen && todas.length !== MANIFIESTO.resumen.normas) {
            throw error('DATOS_INVALIDOS', 'El catálogo no tiene el número de normas del manifiesto.');
          }
          return congelar(todas);
        });
      catalogo.catch(() => { catalogo = null; });
    }
    return catalogo;
  }

  function ficha(idNorma) {
    let id;
    try { id = comprobarId(idNorma); } catch (e) { return Promise.reject(e); }
    if (!DISPONIBLE) return rechazo('ENTORNO_NO_COMPATIBLE', 'El índice no incluye un manifiesto válido.');
    const nombre = 'fichas-' + String(fnv1a32(id) % MANIFIESTO.fichas).padStart(3, '0');
    return cargarLote(nombre, 'fichas', validarFichas).then(mapa => {
      const f = mapa.get(id);
      if (!f) throw error('NORMA_NO_ENCONTRADA', 'La norma ' + id + ' no está en el corpus estatal consolidado de este corte.',
        { detalle: { idNorma: id } });
      return f;
    });
  }

  function articulos(idNorma) {
    return ficha(idNorma).then(f => f.lista);
  }

  function consulta(idNorma, idBloque, opciones) {
    const permitirAmbigua = !!(opciones && opciones.permitirAmbigua);
    if (typeof idBloque !== 'string' || !ID_BLOQUE.test(idBloque.trim())) {
      return rechazo('ARGUMENTO_INVALIDO', 'Identificador de bloque no válido.', { detalle: { idBloque: String(idBloque).slice(0, 80) } });
    }
    const bloque = idBloque.trim();
    return ficha(idNorma).then(f => {
      const a = f.porBloque.get(bloque);
      if (!a) throw error('ARTICULO_NO_ENCONTRADO', 'El bloque ' + bloque + ' no es un artículo ni una disposición de ' + f.norma.corto + '.',
        { detalle: { idNorma: f.norma.id, idBloque: bloque } });
      const art = a.publico;
      if (!f.norma.vigente) throw error('NORMA_NO_VIGENTE',
        f.norma.corto + ' no está vigente (' + f.norma.estado.replace('_', ' ') + '); no hay recuento comparable.',
        { detalle: { norma: f.norma, articulo: art } });
      if (!art.vigente) throw error('ARTICULO_NO_VIGENTE',
        'El ' + (art.clase.startsWith('articulo') ? 'artículo ' : '') + art.numero + ' no está vigente en este corte; no hay recuento comparable.',
        { detalle: { norma: f.norma, articulo: art } });
      if (art.ambiguo && !permitirAmbigua) throw error('DESIGNACION_AMBIGUA',
        'La designación ' + art.numero + ' aparece en varios bloques vigentes de ' + f.norma.corto + '; las citas no distinguen entre ellos.',
        { detalle: { norma: f.norma, articulo: art, bloques: a.hermanos } });
      if (art.nCitas === 0) return congelar({ norma: f.norma, articulo: art, citas: congelar([]), corte: MANIFIESTO.corte });
      const nombres = [];
      for (let k = a.lotes[0]; k <= a.lotes[1]; k++) nombres.push('citas-' + String(k).padStart(3, '0'));
      return Promise.all(nombres.map(n => cargarLote(n, 'citas', validarCitas))).then(partes => {
        const citas = [];
        for (const grupos of partes) {
          const g = grupos.get(f.norma.id + '#' + bloque);
          if (g) citas.push(...g);
        }
        const internas = citas.filter(c => c.interna).length;
        const externas = new Set(citas.filter(c => !c.interna).map(c => c.norma.id)).size;
        if (citas.length !== art.nCitas || internas !== art.nInternas || externas !== art.nNormasExternas) {
          throw error('DATOS_INVALIDOS', 'Las citas cargadas no cuadran con los recuentos del índice.',
            { detalle: { esperadas: art.nCitas, cargadas: citas.length } });
        }
        return congelar({ norma: f.norma, articulo: art, citas: congelar(citas), corte: MANIFIESTO.corte });
      });
    });
  }

  /* Desglose de un resultado de consulta(): mismas reglas que la muestra de la portada. */
  function desglose(resultado) {
    if (!resultado || !resultado.norma || !Array.isArray(resultado.citas)) {
      throw error('ARGUMENTO_INVALIDO', 'desglose() espera el resultado de consulta().');
    }
    const propia = resultado.norma.id;
    const porNorma = new Map();
    for (const c of resultado.citas) {
      if (!porNorma.has(c.norma.id)) porNorma.set(c.norma.id, { norma: c.norma, citas: 0 });
      porNorma.get(c.norma.id).citas++;
    }
    const tipos = [['reales_decretos', 'Reales decretos'], ['ordenes', 'Órdenes'], ['otras', 'Otras normas'], ['propia', 'Propia ley']]
      .map(([clave, etiqueta]) => ({ clave, etiqueta, citas: 0, normas: 0, ids: [] }));
    const frecuencias = [['1', '1 cita'], ['2', '2 citas'], ['3-4', '3 o 4 citas'], ['5+', '5 o más citas']]
      .map(([clave, etiqueta]) => ({ clave, etiqueta, citas: 0, normas: 0, ids: [] }));
    const rangos = new Map();
    for (const { norma: n, citas } of porNorma.values()) {
      const t = tipos[n.id === propia ? 3 : n.titulo.startsWith('Real Decreto ') ? 0 : n.titulo.startsWith('Orden ') ? 1 : 2];
      const q = frecuencias[citas === 1 ? 0 : citas === 2 ? 1 : citas <= 4 ? 2 : 3];
      for (const g of [t, q]) { g.citas += citas; g.normas++; g.ids.push(n.id); }
      if (!rangos.has(n.rango)) rangos.set(n.rango, { rango: n.rango, citas: 0, normas: 0, ids: [] });
      const r = rangos.get(n.rango); r.citas += citas; r.normas++; r.ids.push(n.id);
    }
    const internas = porNorma.has(propia) ? porNorma.get(propia).citas : 0;
    return congelar({
      total: resultado.citas.length, internas, externas: resultado.citas.length - internas,
      normas: porNorma.size, normasExternas: porNorma.size - (internas ? 1 : 0),
      porTipo: congelar(tipos.map(congelar)), porFrecuencia: congelar(frecuencias.map(congelar)),
      porRango: congelar([...rangos.values()].sort((a, b) => b.citas - a.citas || a.rango.localeCompare(b.rango, 'es')).map(congelar)),
    });
  }

  const hallazgosCache = new Map();
  function hallazgos(clase) {
    if (!HALLAZGOS_CLASES.includes(clase)) {
      return rechazo('ARGUMENTO_INVALIDO', 'Tipo de hallazgos no válido: use inactivas, duplicados o dangling.',
        { detalle: { clase: String(clase).slice(0, 40) } });
    }
    if (!DISPONIBLE || !MANIFIESTO.hallazgos || !Array.isArray(MANIFIESTO.hallazgos[clase])) {
      return rechazo('ENTORNO_NO_COMPATIBLE', 'El manifiesto no incluye los lotes de hallazgos.');
    }
    if (!hallazgosCache.has(clase)) {
      const p = Promise.all(MANIFIESTO.hallazgos[clase].map(n => cargarLote(n, 'hallazgos', validarHallazgos)))
        .then(partes => congelar({ tipo: clase, corte: MANIFIESTO.corte, items: congelar([].concat(...partes)) }));
      hallazgosCache.set(clase, p);
      p.catch(() => { if (hallazgosCache.get(clase) === p) hallazgosCache.delete(clase); });
    }
    return hallazgosCache.get(clase);
  }

  const api = {
    corte: DISPONIBLE ? MANIFIESTO.corte : '',
    huella: DISPONIBLE ? MANIFIESTO.huella : '',
    esquema: ESQUEMA,
    disponible: DISPONIBLE,
    resumen: DISPONIBLE ? congelar(Object.assign({}, MANIFIESTO.resumen)) : null,
    normas, articulos, consulta, desglose, hallazgos,
    urlBOE: (id, bloque) => BOE + comprobarId(id) + (bloque ? '#' + encodeURIComponent(bloque) : ''),
    IndiceError,
  };
  Object.defineProperty(api, '__api', { value: ESQUEMA });
  Object.defineProperty(global, 'IndiceBOE', { value: congelar(api), configurable: false, enumerable: true, writable: false });
})(typeof window !== 'undefined' ? window : globalThis);
