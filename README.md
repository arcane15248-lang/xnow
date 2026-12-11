# xnow — Echobot para ArcaneChat y Delta Chat (arcanechat.me)

Un echobot que responde con el mismo texto a cada mensaje que recibe,
diseñado para correr **24/7 desde GitHub Actions** sobre el relay
**arcanechat.me** (el relay oficial de la app ArcaneChat).

ArcaneChat y Delta Chat hablan el mismo protocolo **chatmail** sobre el servidor
JSON-RPC (`deltachat-rpc-server`), por lo que **una sola cuenta y una sola
instancia del bot sirven para ambas apps**.

## Cómo funciona

GitHub-hosted jobs tienen un límite duro de **6 horas** por ejecución. Para lograr
24/7, el workflow combina:

1. **Cron de cada 4 horas** (`schedule`, UTC): `0 */4 * * *`.
2. **Self-chain**: al llegar al deadline (3h50m, por debajo del límite de 6h), el bot
   se apaga limpio y el workflow re-dispara este mismo workflow con
   `gh workflow run` (requiere el secreto `GH_PAT`).
3. **Perfil persistente** vía `actions/cache`: la cuenta y sus claves PGP se cachean
   entre ejecuciones para no re-registrar nada y no re-responder mensajes viejos.
4. `concurrency` con `cancel-in-progress: false`: una ejecución siempre termina
   antes de que empiece la siguiente; ninguna se interrumpe a medias.

> **Nota importante:** los triggers `schedule` solo funcionan desde la **rama
> default** del repositorio. Por eso hay que fusionar la rama con los workflows
> a la rama default (p. ej. `main`) para que corra automáticamente. Los
> workflows también se pueden lanzar manualmente con `workflow_dispatch` para
> pruebas.

## Paso 1 — Crea la cuenta del bot en arcanechat.me

1. Elige el nombre del bot (9 caracteres alfanuméricos aleatorios, como el
   flujo oficial del relay): `xnowbot9` → `xnowbot9@arcanechat.me`.
2. Genera la contraseña aleatoria (12 caracteres alfanuméricos):

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(12))"
   ```

3. **No la guardes en texto plano**: el código levanta la conexión IMAP/SMTP con
   ese email+contraseña; el relay crea el mailbox en el primer login. La cuenta
   del bot se crea automáticamente — **no necesitas la app en ningún momento**.

> Puedes hacer el mismo procedimiento con alguna app chatmail (p. ej. la app de
   Delta Chat o ArcaneChat) si prefieres usar el QR invite del relay. El flujo
   con email+contraseña es equivalente y te permite automatizarlo desde el bot.

## Paso 2 — Configura los secretos en GitHub

En el repositorio → **Settings → Secrets and variables → Actions** crea:

| Secret               | Obligatorio | Descripción |
| -------------------- | ----------- | ------------------------------------------------ |
| `DELTACHAT_EMAIL`    | Sí          | Email del bot (`nombre@arcanechat.me`)           |
| `DELTACHAT_PASSWORD` | Sí          | Contraseña del bot                               |
| `GH_PAT`             | Recomendado | Personal access token con `actions:write`. Necesario para el self-chain 24/7 (`GITHUB_TOKEN` no dispara nuevos workflows de forma confiable). |
| `DISPLAY_NAME`       | No          | Nombre a mostrar del bot                         |
| `SELF_STATUS`        | No          | Texto de estado/descripción del bot              |

## Paso 3 — Dispara la primera ejecución (crea la cuenta del bot)

1. Verifica que las Actions estén habilitadas (**Actions → General**).
2. **Actions → Echobot → Run workflow** → ejecuta (sin marcar `chain` al
   principio). En la primera ejecución el bot:
   - configura el transporte contra arcanechat.me (crea el mailbox),
   - imprime el **invite link** del bot en los logs (`Invite link (share this ...)`),
   - y se queda escuchando.
3. Ese enlace de invitación es el **link de invitación del bot**: compártelo con
   los usuarios y/o escáenlo con la app (es el QR invite del bot).

> El bot **no** se crea manualmente con la app: al ejecutarlo por primera vez y
   conectar, el relay crea el mailbox. Por eso la primera corrida es la que
   materializa la cuenta.

Desde la segunda ejecución el bot reusa el perfil cacheado (claves PGP y
mailbox) y solo se queda escuchando. A partir de ahí el workflow se dispara
también por cron (cada 4 h) y/o por el self-chain.

## Paso 4 — Cuentas de prueba y prueba en tiempo real

### Cuentas de prueba

Crea 1 a 3 cuentas de prueba (las mismas instrucciones que el bot):

1. Elige un email de prueba: `test1@arcanechat.me` (aleatorio).
2. Genera la contraseña aleatoria.
3. Crea el secret `TEST_1_EMAIL` y `TEST_1_PASSWORD` (y `TEST_2_*`, `TEST_3_*`
   si quieres más pruebas).

> Las cuentas de prueba **no** deben tener `bot=1` (no se crean como bots): el
> bot las ignora como emisores de mensajes bots. El test runner se encarga de
> eso — no configures `set_config("bot", "1")` para los test accounts.

### Workflow de prueba

`.github/workflows/test-echobot.yml` (solo `workflow_dispatch`):

1. **Actions → Test Echo Bot (realtime) → Run workflow**
2. Opciones:
   - `deadline_seconds` — cuánto corre el bot (por defecto 1500 s).
   - `test_count` — cuántas cuentas de prueba usar (1/2/3, por defecto 3).
3. En los logs verás por cada cuenta de prueba: `RESULT test N: PASS/FAIL`
   (en tiempo real, el test espera a que el bot responda al mensaje de prueba).

El test positivo significa: la cuenta de prueba envió un marker al bot y el
bot devolvió exactamente el mismo texto dentro de la ventana de espera.

## Ejecutar localmente

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

DELTACHAT_EMAIL=bot@arcanechat.me \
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
- **PGP en caché**: la caché `actions/cache` guarda el perfil (incluidas claves
  PGP). **Haz el repo privado** y restringe los accesos — cualquier miembro del
  repo con acceso a Actions puede leer esa caché. Un repo público hace que las
  claves sean legibles para cualquiera. ⚠️ El repo de este proyecto **es público**:
  no ejecutes el workflow contra arcanechat.me hasta que lo conviertas en
  privado (Settings → General → Danger Zone → Change visibility) y vuelvas a
  disparar la primera configuración.
- **Disponibilidad del relay**: el estado del bot depende de arcanechat.me y de
  la disponibilidad de su infraestructura.

## Archivos

- `echobot.py` — el bot (echo + deadline controlado + invite link en logs).
- `scripts/test_echo.py` — prueba en tiempo real bot ↔ test accounts.
- `requirements.txt` — dependencias (`deltachat-rpc-client` y `deltachat-rpc-server` 2.69.0).
- `.github/workflows/echobot.yml` — workflow 24/7 (cron + self-chain).
- `.github/workflows/test-echobot.yml` — workflow de prueba (solo manual).
