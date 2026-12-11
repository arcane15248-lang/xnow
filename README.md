# xnow — Echobot para ArcaneChat y Delta Chat

Un echobot que responde con el mismo texto a cada mensaje que recibe,
diseñado para correr **24/7 desde GitHub Actions**.

Funciona sobre el protocolo **chatmail** con el servidor JSON-RPC
(`deltachat-rpc-server`). ArcaneChat y Delta Chat usan el mismo protocolo y el
mismo servidor de Core, por lo que **una sola cuenta y una sola instancia del bot
sirven para ambas apps**.

## Cómo funciona

GitHub-hosted jobs tienen un límite duro de **6 horas** por ejecución. Para lograr
24/7, el workflow combina:

1. **Cron de cada 4 horas** (`schedule`, UTC): `0 */4 * * *`.
2. **Self-chain**: al llegar al deadline (3h50m, por debajo del límite de 6h), el bot
   se apaga limpio y el workflow re-dispara este mismo workflow con
   `gh workflow run` (requiere el secreto `GH_PAT`).
3. **Perfil persistente** vía `actions/cache`: La cuenta y sus claves PGP se cachean
   entre ejecuciones para no re-registrar nada y no re-responder mensajes viejos.
4. `concurrency` con `cancel-in-progress: false`: una ejecución siempre termina
   antes de que empiece la siguiente; ninguna se interrumpe a medias.

> **Nota importante:** los triggers `schedule` solo funcionan desde la **rama
> default** del repositorio. Por eso hay que fusionar la rama con el workflow a
> la rama default (p. ej. `main`) para que corra automáticamente. El workflow
> también se puede lanzar manualmente con `workflow_dispatch` para pruebas.

## Paso 1 — Crea la cuenta chatmail del bot

ArcaneChat y Delta Chat comparten relays chatmail. Usa la app en **la cuenta que
servirá de bot** (no una cuenta de usuario personal):

1. Instala la app de Delta Chat o ArcaneChat.
2. Crea una cuenta (o úsala con QR invite) usando un relay de chatmail, por ejemplo
   `nine.testrun.org`:
   - En la app → **Crear cuenta** → scanea el QR o sigue la página del relay.
   - O haz clic en el QR invite de cualquier relay (p. ej. https://nine.testrun.org/new).
3. Anota el **email** del bot (`nombre@relay.org`) y la **contraseña**.

> El bot corre como cuenta chatmail normal (es un email con cifrado PGP). Con la
> app de Delta Chat o ArcaneChat también puedes añadirla como contacto y así
> compartir el bot con usuarios; cuando lo hagan desde la app, al abrir el QR
> invite del bot en la misma app se conectarán.

## Paso 2 — Configura los secretos en GitHub

En el repositorio → **Settings → Secrets and variables → Actions** crea:

| Secret              | Obligatorio | Descripción |
| ------------------- | ----------- | ------------------------------------------------ |
| `DELTACHAT_EMAIL`   | Sí          | Email del bot (`alias@relay.org`)                 |
| `DELTACHAT_PASSWORD`| Sí          | Contraseña del bot                                |
| `GH_PAT`            | Recomendado | Personal access token con permiso `actions:write`. Necesario para el self-chain 24/7 (`GITHUB_TOKEN` no puede disparar nuevos workflows de forma confiable). |
| `DISPLAY_NAME`      | No          | Nombre a mostrar del bot                          |
| `SELF_STATUS`       | No          | Texto de estado/descripción del bot               |

## Paso 3 — Activa Actions y dispara la primera ejecución

1. En el repo → **Actions → General**: si las Actions están deshabilitadas,
   actívalas. (Si el repo es público, no hay costes; si es privado usa las
   2 000 min/mes incluidas.)
2. Ve a **Actions → Echobot → Run workflow** (o haz `git push` con el workflow
   en la rama default) y pulsa **Run workflow**. Marca o no la casilla **chain**:
   - `chain` marcada → la ejecución re-dispara la siguiente al terminar (24/7).
   - Sin marcar → ejecución única, solo para pruebas.
3. Tras la primera ejecución verás el QR invite del bot en los logs
   (`Invite link ...`).

Desde entonces, el workflow se dispara cada 4 horas por cron y/o por el
self-chain (si `GH_PAT` está configurado).

## Ejecutar localmente

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

DELTACHAT_EMAIL=bot@nine.testrun.org \
DELTACHAT_PASSWORD=secreto \
ACCOUNTS_DIR=.dc-accounts \
ECHOBOT_DEADLINE_SECONDS=3600 \
python echobot.py
```

El perfil se guarda en `.dc-accounts/` (ignorado por git).

## Limitaciones

- **El cron de GitHub es best-effort**: puede retrasarse o perderse (unos minutos
  o más bajo carga). El self-chain con `GH_PAT` reduce ese problema, pero no lo
  elimina (el repo puede quedar inactivo si la cuenta/repo de GitHub tiene problemas).
- **Límite de 6 h por job**: por eso cada ejecución se limita a ~3h50m.
- **PGP en caché**: la caché `actions/cache` guarda el perfil (incluidas claves PGP).
  Haz el repo **privado** y restringe los accesos — cualquier miembro del repo con
  acceso a Actions puede leer esa caché.
- **Reliability de los relays**: el estado del bot depende del relay chatmail
  elegido. Los relays de terceras partes pueden tener mantenimiento o caerse.

## Archivos

- `echobot.py` — el bot (echo + deadline controlado + logging).
- `requirements.txt` — dependencias (`deltachat-rpc-client` y `deltachat-rpc-server` 2.69.0).
- `.github/workflows/echobot.yml` — workflow de GitHub Actions con cron + self-chain.
