# Fruna — Sistema POS & Despacho, Proyecto Final

<p align="center">
  <img src="static/img/logo.png" alt="Fruna" width="300">
</p>

Sistema web para el mesón de un local de Fruna. Con él, el personal registra los pedidos, cobra y entrega **todo desde un mismo lugar**, y una pantalla de TV muestra a los clientes qué pedidos están en preparación y cuáles ya están listos para retirar.

Proyecto de Especialidad (AIEP). Solo es **prototipo funcional** que corre de forma local: no incluye integración real con terminales de pago ni pedidos en línea para clientes.

## ¿Qué problema resuelve?

En los locales a nivel Nacional, tomar el pedido, gritar "¡¡APARTE JEFE!!", entrega de boleta y hacer fila para pagar, se hace de forma desordenada, con esperas largas. Este sistema ordena el flujo completo:

1. El personal del mesón registra el pedido y se realiza el pago.
2. El pedido pasa automáticamente a la cola de preparación.
3. El personal de bodega lo prepara y lo marca como listo para retiro.
4. En una TV se avisa al cliente con el número de su pedido si esta en preparación o listo para retior.

## Funcionalidades

| Módulo | Qué hace |
|---|---|
| **Inicio de sesión** | Ingreso con usuario o RUT y contraseña. Las contraseñas se guardan cifradas. |
| **Realizar ventas** | Busca productos por nombre o código, agrega o quita ítems, calcula el total y cobra con el método de pago elegido (tarjeta débito/crédito, NFC/contactless, transferencia QR o efectivo). El pago es **simulado**. Valida el stock antes de cobrar y lo descuenta al confirmar. |
| **Inventario** | Lista de productos con SKU, nombre, precio y stock. Permite buscar, agregar y editar productos, y marca el estado "Stock Bajo" cuando baja del mínimo (`STOCK_MINIMO` en `app.py`). |
| **Cola de pedidos** | Pantalla para bodega con 3 etapas: *Pendiente*, *En preparación* y *Listo*. Los pedidos se mueven de una etapa a otra manualmente. |
| **Pantalla de clientes (TV)** | Muestra solo los números de pedido en dos columnas: *En preparación* (negro si está pendiente, verde si ya se está preparando) y *Listo para retirar*. Se actualiza sola cada 5 segundos y no necesita iniciar sesión. |
| **Historial de ventas** | Registro de las ventas realizadas (solo administrador). |
| **Usuarios** | Crear y eliminar usuarios, con validación de RUT (solo administrador). |

## Roles

| Rol | Acceso |
|---|---|
| **admin** | Sistema total, incluyendo creación de usuarios e historial de ventas. |
| **vendedor** | Realizar ventas, inventario y cola de pedidos. |
| **bodega** | Solo cola de pedidos, pantalla de clientes e inventario. Si intenta entrar a otra sección, vuelve a la cola de pedidos. |

## Tecnologías

- **Python** con **Flask** (servidor web y rutas)
- **SQLite** (base de datos local, archivo `ventas.db`)
- **HTML + CSS** con plantillas Jinja2 (sin frameworks de frontend)
- **uv** para gestionar el entorno y las dependencias

## Cómo ejecutarlo

Tener instalado **Python** y **uv** (o, en su defecto, `pip install flask`).

```bash
# Desde la carpeta del proyecto
uv run app.py
```

Luego abre en el navegador: <http://127.0.0.1:5000>

**Primera vez:** Por default viene "admin" y "admin123".

**Pantalla de TV:** abre `http://127.0.0.1:5000/pantalla` en el navegador del televisor (o en una pestaña aparte) y ponla en pantalla completa con `F11`.

## Limitaciones

- Los pagos son una simulación: no hay conexión con Transbank, POS ni pasarelas reales.
- No hay pedidos por internet ni interfaz para clientes, salvo la pantalla de TV.
- Está pensado para ejecutarse de forma local (un solo local y un terminal). No está preparado para publicarse en internet.
- La clave secreta de sesión (`app.secret_key` en `app.py`) es de ejemplo. Debe cambiarse antes de usar el sistema fuera de un entorno de pruebas.

## Integrantes
- Nicolas Vidal
- Kimberly Alcatruz
- Bastian Gallardo
