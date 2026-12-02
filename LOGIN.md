# Acceso por correo y contraseña

Todas las cuentas tienen el mismo acceso. No hay registro público ni roles. La base SQLite guarda únicamente el correo y el hash de contraseña de cada cuenta, además de los datos técnicos mínimos para expirar y cerrar sesiones. No se guardan CSV ni análisis en las cuentas. Los PDF generados siguen en la carpeta `exports` como antes.

## Archivos permanentes y chat

Desde el dashboard puedes pulsar **Guardar archivo activo** para conservar sus filas en la cuenta actual. Los archivos aparecen en **Archivos guardados permanentemente** y se pueden volver a abrir o eliminar. Las conversaciones del chat también quedan asociadas a la cuenta y al primer archivo seleccionado.

El botón **Abrir chat en otra pestaña** abre `/chat` en una pestaña independiente. Puedes seleccionar uno o varios archivos guardados y hacer preguntas sobre sus indicadores y registros. El historial visible pertenece únicamente a la cuenta que inició sesión.

## Crear la primera cuenta

Desde una terminal abierta en la carpeta del proyecto:

```powershell
py manage_users.py create tu-correo@dominio.com
```

El comando pide la contraseña dos veces sin mostrarla. Debe tener al menos 12 caracteres. Repite el comando con otros correos para crear más cuentas. No hay usuarios ni contraseñas predeterminados; la aplicación exige iniciar sesión incluso si todavía no creaste ninguna cuenta.

Inicia la aplicación con `py run.py` y abre `http://localhost:8000`. Inicia sesión con el correo registrado. El correo se utiliza como identificador: no se envían mensajes ni se requiere conectar una cuenta de correo.

## Administrar las cuentas desde la terminal

```powershell
py manage_users.py list
py manage_users.py password tu-correo@dominio.com
py manage_users.py delete tu-correo@dominio.com
```

Cambiar la contraseña cierra todas las sesiones anteriores de esa cuenta. Eliminarla revoca su acceso; el comando pide confirmación. No se admiten contraseñas como argumentos para evitar guardarlas en el historial de la terminal.

## Configuración

Estas variables son opcionales en `.env`:

```dotenv
AUTH_DB_PATH=var/auth.sqlite3
AUTH_SESSION_HOURS=8
AUTH_COOKIE_SECURE=false
```

Para publicar con HTTPS, usa `AUTH_COOKIE_SECURE=true`. El frontend y la API deben servirse desde el mismo origen; abre la aplicación desde el servidor, no abriendo `index.html` directamente. La base de cuentas está excluida de Git. No elimines `var/auth.sqlite3` si quieres conservar las cuentas.

La contraseña se protege con scrypt y sal aleatoria siguiendo los parámetros publicados por [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html). Las sesiones usan tokens aleatorios, se guardan como hash y se transmiten en una cookie HttpOnly y SameSite=Strict. El inicio de sesión admite diez intentos por minuto por correo o dirección del cliente. La API, las páginas internas, los ejemplos CSV y las descargas requieren una sesión válida; la pantalla de acceso y sus estilos son públicos.

## Pruebas

```powershell
py -m unittest discover -s tests -v
node --test tests/frontend_multi_upload.test.cjs
node tests/browser_smoke.cjs
```

Las pruebas usan cuentas y bases temporales y no crean usuarios en la aplicación real. La prueba de navegador utiliza Edge en Windows y no hace consultas reales a la IA.
