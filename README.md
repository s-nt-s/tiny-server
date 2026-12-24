# tiny-server

Una librería Python ligera para crear APIs JSON con una API minimalista basada en decoradores. Implementa una aplicación WSGI y puede ejecutarse con Waitress.

## Instalación

```bash
python -m pip install -e .
```

Para desarrollo y pruebas:

```bash
python -m pip install -e '.[test]'
```

## Uso

```python
from http import HTTPStatus

from tiny_server import Server, ServerException

server = Server("127.0.0.1:8080")

@server.route("/hello")
def hello(name="mundo"):
    return {"message": f"Hola, {name}!"}

@server.route("/error")
def error():
    raise ServerException(
        HTTPStatus.BAD_REQUEST,
        "Solicitud inválida",
        code=1001,
    )

server.start()
```

Ejemplos:

```bash
curl 'http://127.0.0.1:8080/hello?name=Ana'
curl 'http://127.0.0.1:8080/error'
```

## API

- `Server(listen, headers=CORS_HEADERS)`: crea el servidor. `listen` debe usar el formato `host:puerto`. Las cabeceras se representan como tuplas `(nombre, valor)` y reemplazan completamente las cabeceras CORS predeterminadas.
- `@server.route("/ruta")`: registra una ruta GET. Los parámetros nombrados de la función se rellenan con parámetros de consulta.
- `server.create_app()`: devuelve la aplicación WSGI para integrarla con servidores compatibles.
- `server.start()`: inicia la aplicación con Waitress.
- `ServerException(status, message, code=None)`: genera una respuesta JSON controlada con el estado HTTP indicado.
- `Body(content, content_type)`: permite devolver contenido binario o de texto con un tipo MIME personalizado.

Las cabeceras pueden contener nombres repetidos mediante tuplas distintas:

```python
server = Server(
    "127.0.0.1:8080",
    headers=(
        ("Set-Cookie", "session=abc; HttpOnly"),
        ("Set-Cookie", "theme=dark"),
        ("X-Custom", "enabled"),
    ),
)
```

## Respuestas

Todas las respuestas tienen contenido JSON. Si no se proporcionan cabeceras personalizadas, se usan las cabeceras CORS predeterminadas. Los métodos distintos de `GET` o `OPTIONS` responden con `405`; las rutas desconocidas responden con `404`; y las excepciones no controladas responden con `500`.

## Pruebas

```bash
pytest
```
