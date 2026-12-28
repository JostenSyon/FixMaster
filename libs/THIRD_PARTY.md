# Librerie di terze parti in `libs/`

Queste librerie **non sono di FixMaster**: sono copiate, senza modifiche, dai pacchetti ufficiali Debian 11 (bullseye) arm64 e servono ai port di PortMaster che le danno per presenti nel sistema. Ognuna mantiene la sua licenza; i testi di copyright dei pacchetti sono in `licenses/<pacchetto>/copyright`.

FixMaster le scarica una alla volta, solo se un port le chiede e il sistema non le ha, e verifica lo SHA-256 qui sotto. Non sostituisce mai una libreria di sistema.

Il sorgente di ogni libreria e' quello del pacchetto Debian indicato (link nell'ultima colonna).

| File | Pacchetto Debian | Versione | Dimensione | SHA-256 | Licenza (dai testi del pacchetto) | Sorgente |
|---|---|---|---|---|---|---|
| libX11.so.6 | libx11-6 | 2:1.7.2-1+deb11u2 | 1274 KB | `8d896250090855176b1f73acc47ab0ee63f5141ff1a2ce3a81f0fd6f1ce6a844` | vedi `licenses/libx11-6/copyright` | https://sources.debian.org/src/libx11/2:1.7.2-1+deb11u2/ |
| libXau.so.6 | libxau6 | 1:1.0.9-1 | 14 KB | `d43657a20d5b1b779e91e417f31e3deaccbcede10d7dd38991e31b86e550152b` | vedi `licenses/libxau6/copyright` | https://sources.debian.org/src/libxau/1:1.0.9-1/ |
| libXdmcp.so.6 | libxdmcp6 | 1:1.1.2-3 | 22 KB | `cff589ca553d339123ba32528cdf45f071761624aef1ebb4b3970fe9180b7e3b` | vedi `licenses/libxdmcp6/copyright` | https://sources.debian.org/src/libxdmcp/1:1.1.2-3/ |
| libXext.so.6 | libxext6 | 2:1.3.3-1.1 | 80 KB | `dc8ba51df716b102eac066f69686f573a03ce2f0ef25b998f24c76c46393f109` | vedi `licenses/libxext6/copyright` | https://sources.debian.org/src/libxext/2:1.3.3-1.1/ |
| libXrender.so.1 | libxrender1 | 1:0.9.10-1 | 34 KB | `7af329737a4f29b14155791f4f5d3f077ebf68f4e70ee841f23d3bf1697b8746` | vedi `licenses/libxrender1/copyright` | https://sources.debian.org/src/libxrender/1:0.9.10-1/ |
| libbrotlicommon.so.1 | libbrotli1 | 1.0.9-2+b2 | 130 KB | `857aa7f4aaca29b4c8428cf7888b3fe006567a0f081dc12667f6502dadbcf533` | MIT | https://sources.debian.org/src/brotli/1.0.9-2/ |
| libbrotlidec.so.1 | libbrotli1 | 1.0.9-2+b2 | 42 KB | `9197b3105f9f7442146147992d522b055318d2239d41ce3fe8c85709bff57816` | MIT | https://sources.debian.org/src/brotli/1.0.9-2/ |
| libbsd.so.0 | libbsd0 | 0.11.3-1+deb11u1 | 78 KB | `e159310b4adfdc2cbe0f50ea2ce73157a8580f4b04deb2e6ad4d6f271e128a39` | BSD-2-clause,BSD-2-clause-NetBSD,BSD-2-clause-author,BSD-2-clause-verbatim,BSD-3 | https://sources.debian.org/src/libbsd/0.11.3-1+deb11u1/ |
| libcairo.so.2 | libcairo2 | 1.16.0-5 | 1119 KB | `1fcb60894f5bf54d0084c8f4299f676962bb661e4c1687365a179ae42168bb38` | vedi `licenses/libcairo2/copyright` | https://sources.debian.org/src/cairo/1.16.0-5/ |
| libfontconfig.so.1 | libfontconfig1 | 2.13.1-4.2 | 275 KB | `53748e544be7bc8262359f2cd0696d9184788f1146813fc006649330e9e0c363` | vedi `licenses/libfontconfig1/copyright` | https://sources.debian.org/src/fontconfig/2.13.1-4.2/ |
| libgomp.so.1 | libgomp1 | 10.2.1-6 | 244 KB | `d199903e13e452411c815135b2dc447754189c3a5fa56ce49eebf5695824f0ad` | vedi `licenses/libgomp1/copyright` | https://sources.debian.org/src/gcc-10/10.2.1-6/ |
| libmd.so.0 | libmd0 | 1.0.3-3 | 46 KB | `1845530f6dbe9f4f3e4c3ce2965374eaafbbac9da7292567fee98e5b2adf9d2c` | BSD-2-clause,BSD-2-clause-NetBSD,BSD-3-clause,BSD-3-clause-Aaron-D-Gifford,Beerw | https://sources.debian.org/src/libmd/1.0.3-3/ |
| libopus.so.0 | libopus0 | 1.3.1-0.1 | 310 KB | `e40a7ac1b8dedd51c44c5efe0272a9e26ed9e4d479dcba82b9e07a1890892c70` | vedi `licenses/libopus0/copyright` | https://sources.debian.org/src/opus/1.3.1-0.1/ |
| libopusfile.so.0 | libopusfile0 | 0.9+20170913-1.1 | 46 KB | `8ec1a146fa5323d80a7c5b18136a8859c3b7cf5194f822891dfdd49fc553718a` | vedi `licenses/libopusfile0/copyright` | https://sources.debian.org/src/opusfile/0.9+20170913-1.1/ |
| libpixman-1.so.0 | libpixman-1-0 | 0.40.0-1.1~deb11u1 | 394 KB | `e1dfb301bdc6b510d71a581f7cec1547def276fb3b50670147e89c1e42d3c0bc` | vedi `licenses/libpixman-1-0/copyright` | https://sources.debian.org/src/pixman/0.40.0-1.1~deb11u1/ |
| libxcb-render.so.0 | libxcb-render0 | 1.14-3 | 50 KB | `a5d01dae5826acfed81d3bd6eaca589e384917827ff343867df2ae06963d2328` | vedi `licenses/libxcb-render0/copyright` | https://sources.debian.org/src/libxcb/1.14-3/ |
| libxcb-shm.so.0 | libxcb-shm0 | 1.14-3 | 14 KB | `05fb9e180f00273c60f7c86ef9a6b904a42a8fe08d40edb46f146fc8c8ee9235` | vedi `licenses/libxcb-shm0/copyright` | https://sources.debian.org/src/libxcb/1.14-3/ |
| libxcb.so.1 | libxcb1 | 1.14-3 | 159 KB | `3c5c95e54c143bfaa98cff5b0b982ab957f56e321c5abbf2fa72345b68a972ef` | vedi `licenses/libxcb1/copyright` | https://sources.debian.org/src/libxcb/1.14-3/ |

## Licenze con obblighi particolari

Il testo di ogni licenza richiamata si trova in `licenses/common/` (copiato dal pacchetto `base-files` di Debian 11).

- **libcairo.so.2** (cairo 1.16.0): secondo il file `licenses/libcairo2/copyright`, ogni file del sorgente e' ridistribuibile **a scelta** sotto la LGPL 2.1 (`licenses/common/LGPL-2.1`) oppure la MPL 1.1 (`licenses/common/MPL-1.1`). Il file e' distribuito senza modifiche; il sorgente e' al link della tabella.
- **libgomp.so.1** (GCC 10.2.1): GPL v3 (`licenses/common/GPL-3`) con la **GCC Runtime Library Exception**, il cui testo e' nel file `licenses/libgomp1/copyright` (sezione "GCC RUNTIME LIBRARY EXCEPTION"). Il file e' distribuito senza modifiche; il sorgente e' al link della tabella.
- Le altre librerie (fontconfig, opus, opusfile, pixman, xcb, X11, brotli, libbsd, libmd) hanno licenze permissive di tipo MIT/BSD: basta conservare il copyright, che e' in `licenses/<pacchetto>/copyright`.

Questo documento descrive quello che dicono i file dei pacchetti; non e' una consulenza legale.
