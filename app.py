import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, g, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "cambia-esta-clave-por-otra"
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ventas.db")
METODOS_PAGO = [
    "Tarjeta Débito / Crédito",
    "Pago NFC / Contactless",
    "Transferencia QR Dinámico",
    "Efectivo",
]
ESTADOS_PEDIDO = ["pendiente", "en preparacion", "listo", "entregado"]

# ---------- Base de datos ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def cerrar_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def crear_tablas():
    db = sqlite3.connect(DB)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS usuarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        usuario TEXT UNIQUE NOT NULL,
        rut TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        idioma TEXT NOT NULL DEFAULT 'es',
        rol TEXT NOT NULL DEFAULT 'vendedor'
    );
    CREATE TABLE IF NOT EXISTS productos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo TEXT,
        nombre TEXT NOT NULL,
        precio INTEGER NOT NULL,
        stock INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS ventas (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT NOT NULL,
        total INTEGER NOT NULL,
        usuario_id INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS detalle_venta (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        venta_id INTEGER NOT NULL,
        producto_id INTEGER NOT NULL,
        cantidad INTEGER NOT NULL,
        precio_unitario INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS pedidos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        venta_id INTEGER NOT NULL,
        estado TEXT NOT NULL DEFAULT 'en preparacion'
    );
    """)

    # Migraciones para bases creadas antes
    cols_productos = [c[1] for c in db.execute("PRAGMA table_info(productos)")]
    if "codigo" not in cols_productos:
        db.execute("ALTER TABLE productos ADD COLUMN codigo TEXT")

    cols_usuarios = [c[1] for c in db.execute("PRAGMA table_info(usuarios)")]
    if "rol" not in cols_usuarios:
        db.execute("ALTER TABLE usuarios ADD COLUMN rol TEXT NOT NULL DEFAULT 'vendedor'")
    cols_ventas = [c[1] for c in db.execute("PRAGMA table_info(ventas)")]

    if "metodo_pago" not in cols_ventas:
            db.execute("ALTER TABLE ventas ADD COLUMN metodo_pago TEXT NOT NULL DEFAULT ''")
    # Si existen usuarios pero ninguno es admin (base antigua), el primero pasa a admin
    hay_admin = db.execute("SELECT COUNT(*) FROM usuarios WHERE rol = 'admin'").fetchone()[0]
    if hay_admin == 0:
        db.execute("UPDATE usuarios SET rol = 'admin' WHERE id = (SELECT MIN(id) FROM usuarios)")

    # Productos de ejemplo si no hay ninguno
    if db.execute("SELECT COUNT(*) FROM productos").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO productos (codigo, nombre, precio, stock) VALUES (?, ?, ?, ?)",
            [
                ("GAL-001", "Galletas Serranita Display 24 uds", 4500, 100),
                ("TAB-001", "Tabletones Caja 30 uds", 3800, 50),
                ("JUG-001", "Jugo en Polvo Fruna Pack 20 sobres", 1900, 80),
            ],
        )
    db.commit()
    db.close()


# ---------- Utilidades ----------
def normalizar_rut(texto):
    """Deja el RUT como 12345678-5 (sin puntos, con guion)."""
    rut = texto.replace(".", "").replace(" ", "").replace("-", "").upper()
    if len(rut) < 2:
        return rut
    return rut[:-1] + "-" + rut[-1]


def rut_valido(rut):
    """Valida el dígito verificador de un RUT ya normalizado."""
    if "-" not in rut:
        return False
    cuerpo, dv = rut.split("-")
    if not cuerpo.isdigit() or len(dv) != 1:
        return False
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else "K" if resto == 10 else str(resto)
    return dv == esperado


def hay_usuarios():
    return get_db().execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] > 0


def admin_requerido(f):
    @wraps(f)
    def envoltura(*args, **kwargs):
        if "usuario_id" not in session:
            return redirect(url_for("login"))
        if session.get("rol") != "admin":
            flash("No tienes permiso para acceder a esa sección")
            return redirect(url_for("inicio"))
        return f(*args, **kwargs)
    return envoltura


def crear_usuario(db, usuario, rut, clave, clave2, rol):
    """Crea el usuario. Devuelve un mensaje de error, o None si salió bien."""
    usuario = usuario.strip()
    rut = normalizar_rut(rut)
    if len(usuario) < 3:
        return "El usuario debe tener al menos 3 caracteres"
    if rut_valido(normalizar_rut(usuario)):
        return "El nombre de usuario no puede ser un RUT"
    if not rut_valido(rut):
        return "El RUT no es válido"
    if len(clave) < 6:
        return "La contraseña debe tener al menos 6 caracteres"
    if clave != clave2:
        return "Las contraseñas no coinciden"
    existe = db.execute(
        "SELECT 1 FROM usuarios WHERE LOWER(usuario) = LOWER(?) OR rut = ?",
        (usuario, rut),
    ).fetchone()
    if existe:
        return "Ya existe un usuario con ese nombre o RUT"
    db.execute(
        "INSERT INTO usuarios (usuario, rut, password_hash, rol) VALUES (?, ?, ?, ?)",
        (usuario, rut, generate_password_hash(clave), rol),
    )
    db.commit()
    return None


@app.template_filter("clp")
def formato_pesos(valor):
    return "$" + f"{valor:,}".replace(",", ".")


def login_requerido(f):
    @wraps(f)
    def envoltura(*args, **kwargs):
        if "usuario_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return envoltura


def obtener_carrito():
    return session.get("carrito", [])


def total_carrito(carrito):
    return sum(i["precio"] * i["cantidad"] for i in carrito)


# ---------- Login ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if not hay_usuarios():
        return redirect(url_for("configuracion_inicial"))
    if request.method == "POST":
        dato = request.form["usuario_o_rut"].strip()
        clave = request.form["password"]
        db = get_db()
        user = db.execute(
            "SELECT * FROM usuarios WHERE LOWER(usuario) = LOWER(?) OR rut = ?",
            (dato, normalizar_rut(dato)),
        ).fetchone()
        if user and check_password_hash(user["password_hash"], clave):
            session["usuario_id"] = user["id"]
            session["usuario"] = user["usuario"]
            session["idioma"] = user["idioma"]
            session["rol"] = user["rol"]
            return redirect(url_for("inicio"))
        flash("Usuario o contraseña incorrectos")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_requerido
def inicio():
    return render_template("inicio.html")


# ---------- Realizar venta ----------
@app.route("/venta")
@login_requerido
def venta():
    db = get_db()
    productos = db.execute("SELECT * FROM productos ORDER BY nombre").fetchall()
    orden = db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM ventas").fetchone()[0]
    carrito = obtener_carrito()
    return render_template(
        "venta.html",
        productos=productos,
        carrito=carrito,
        total=total_carrito(carrito),
        orden=orden,
        metodos=METODOS_PAGO,
    )


@app.route("/venta/agregar", methods=["POST"])
@login_requerido
def venta_agregar():
    texto = request.form["producto"].strip()
    try:
        cantidad = int(request.form["cantidad"])
    except ValueError:
        cantidad = 0

    if not texto:
        flash("Escribe el nombre o código del producto")
        return redirect(url_for("venta"))
    if cantidad < 1:
        flash("La cantidad debe ser al menos 1")
        return redirect(url_for("venta"))

    db = get_db()
    # Primero busca coincidencia exacta de código o nombre
    resultados = db.execute(
        "SELECT * FROM productos WHERE LOWER(codigo) = LOWER(?) OR LOWER(nombre) = LOWER(?)",
        (texto, texto),
    ).fetchall()
    # Si no hay, busca nombres que contengan el texto
    if not resultados:
        resultados = db.execute(
            "SELECT * FROM productos WHERE nombre LIKE ?", (f"%{texto}%",)
        ).fetchall()

    if len(resultados) == 0:
        flash("No se encontró el producto")
        return redirect(url_for("venta"))
    if len(resultados) > 1:
        flash("Hay varios productos parecidos, escribe el nombre completo o el código")
        return redirect(url_for("venta"))

    producto = resultados[0]
    carrito = list(obtener_carrito())

    for item in carrito:
        if item["producto_id"] == producto["id"]:
            nueva = item["cantidad"] + cantidad
            if nueva > producto["stock"]:
                flash(f"Stock insuficiente. Disponible: {producto['stock']}")
                return redirect(url_for("venta"))
            item["cantidad"] = nueva
            break
    else:
        if cantidad > producto["stock"]:
            flash(f"Stock insuficiente. Disponible: {producto['stock']}")
            return redirect(url_for("venta"))
        carrito.append({
            "producto_id": producto["id"],
            "nombre": producto["nombre"],
            "precio": producto["precio"],
            "cantidad": cantidad,
        })

    session["carrito"] = carrito
    return redirect(url_for("venta"))


@app.route("/venta/quitar", methods=["POST"])
@login_requerido
def venta_quitar():
    indice = request.form.get("indice")
    carrito = list(obtener_carrito())
    if indice is None or not indice.isdigit() or int(indice) >= len(carrito):
        flash("Selecciona primero un ítem de la tabla")
    else:
        carrito.pop(int(indice))
        session["carrito"] = carrito
    return redirect(url_for("venta"))

# ---------- Inventario ----------
STOCK_MINIMO = 20


def entero_valido(valor):
    """Devuelve un entero >= 0, o None si no es válido."""
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


@app.route("/inventario")
@login_requerido
def inventario():
    q = request.args.get("q", "").strip()
    db = get_db()
    if q:
        productos = db.execute(
            "SELECT * FROM productos WHERE codigo LIKE ? OR nombre LIKE ? ORDER BY nombre",
            (f"%{q}%", f"%{q}%"),
        ).fetchall()
    else:
        productos = db.execute("SELECT * FROM productos ORDER BY nombre").fetchall()
    total = db.execute("SELECT COUNT(*) FROM productos").fetchone()[0]
    bajos = db.execute(
        "SELECT COUNT(*) FROM productos WHERE stock < ?", (STOCK_MINIMO,)
    ).fetchone()[0]
    return render_template(
        "inventario.html",
        productos=productos, q=q, total=total, bajos=bajos, minimo=STOCK_MINIMO,
    )


@app.route("/inventario/agregar", methods=["POST"])
@login_requerido
def inventario_agregar():
    sku = request.form["sku"].strip().upper()
    nombre = request.form["nombre"].strip()
    precio = entero_valido(request.form["precio"])
    stock = entero_valido(request.form["stock"])

    if not sku or not nombre or precio is None or stock is None:
        flash("Completa todos los campos con valores válidos")
        return redirect(url_for("inventario"))

    db = get_db()
    existe = db.execute(
        "SELECT 1 FROM productos WHERE LOWER(codigo) = LOWER(?)", (sku,)
    ).fetchone()
    if existe:
        flash("Ya existe un producto con ese SKU")
        return redirect(url_for("inventario"))

    db.execute(
        "INSERT INTO productos (codigo, nombre, precio, stock) VALUES (?, ?, ?, ?)",
        (sku, nombre, precio, stock),
    )
    db.commit()
    flash("Producto agregado")
    return redirect(url_for("inventario"))


@app.route("/inventario/<int:producto_id>/editar", methods=["GET", "POST"])
@login_requerido
def inventario_editar(producto_id):
    db = get_db()
    producto = db.execute(
        "SELECT * FROM productos WHERE id = ?", (producto_id,)
    ).fetchone()
    if producto is None:
        flash("El producto no existe")
        return redirect(url_for("inventario"))

    if request.method == "POST":
        nombre = request.form["nombre"].strip()
        precio = entero_valido(request.form["precio"])
        stock = entero_valido(request.form["stock"])
        if not nombre or precio is None or stock is None:
            flash("Completa todos los campos con valores válidos")
            return redirect(url_for("inventario_editar", producto_id=producto_id))
        db.execute(
            "UPDATE productos SET nombre = ?, precio = ?, stock = ? WHERE id = ?",
            (nombre, precio, stock, producto_id),
        )
        db.commit()
        flash("Producto actualizado")
        return redirect(url_for("inventario"))

    return render_template("inventario_editar.html", producto=producto)

# ---------- Usuarios ----------
@app.route("/configuracion-inicial", methods=["GET", "POST"])
def configuracion_inicial():
    # Solo está disponible mientras no exista ningún usuario
    if hay_usuarios():
        return redirect(url_for("login"))
    if request.method == "POST":
        error = crear_usuario(
            get_db(),
            request.form["usuario"],
            request.form["rut"],
            request.form["password"],
            request.form["password2"],
            "admin",
        )
        if error:
            flash(error)
        else:
            flash("Administrador creado. Ahora puedes iniciar sesión")
            return redirect(url_for("login"))
    return render_template("configuracion_inicial.html")


@app.route("/usuarios", methods=["GET", "POST"])
@admin_requerido
def usuarios():
    db = get_db()
    if request.method == "POST":
        rol = request.form.get("rol", "vendedor")
        if rol not in ("vendedor", "bodega"):
            rol = "vendedor"
        error = crear_usuario(
            db,
            request.form["usuario"],
            request.form["rut"],
            request.form["password"],
            request.form["password2"],
            rol,
        )
        if error:
            flash(error)
        else:
            flash("Usuario creado", "ok")
        return redirect(url_for("usuarios"))

    q = request.args.get("q", "").strip()
    if q:
        lista = db.execute(
            "SELECT id, usuario, rut, rol FROM usuarios "
            "WHERE usuario LIKE ? OR rut LIKE ? ORDER BY id",
            (f"%{q}%", f"%{q.replace('.', '')}%"),
        ).fetchall()
    else:
        lista = db.execute(
            "SELECT id, usuario, rut, rol FROM usuarios ORDER BY id"
        ).fetchall()
    return render_template("usuarios.html", usuarios=lista, q=q)

    q = request.args.get("q", "").strip()
    if q:
        lista = db.execute(
            "SELECT id, usuario, rut, rol FROM usuarios "
            "WHERE usuario LIKE ? OR rut LIKE ? ORDER BY id",
            (f"%{q}%", f"%{q.replace('.', '')}%"),
        ).fetchall()
    else:
        lista = db.execute(
            "SELECT id, usuario, rut, rol FROM usuarios ORDER BY id"
        ).fetchall()
    return render_template("usuarios.html", usuarios=lista, q=q)

@app.route("/usuarios/eliminar", methods=["POST"])
@admin_requerido
def usuarios_eliminar():
    usuario_id = request.form.get("usuario_id", "")
    if not usuario_id.isdigit():
        flash("Selecciona primero un usuario de la tabla")
        return redirect(url_for("usuarios"))

    db = get_db()
    user = db.execute(
        "SELECT * FROM usuarios WHERE id = ?", (int(usuario_id),)
    ).fetchone()

    if user is None:
        flash("El usuario no existe")
    elif user["rol"] == "admin":
        flash("No se puede eliminar a un administrador")
    else:
        db.execute("DELETE FROM usuarios WHERE id = ?", (user["id"],))
        db.commit()
        flash(f"Usuario {user['usuario']} eliminado")
    return redirect(url_for("usuarios"))

@app.route("/venta/cobrar", methods=["POST"])
@login_requerido
def venta_cobrar():
    metodo = request.form.get("metodo", "")
    if metodo not in METODOS_PAGO:
        flash("Selecciona un método de pago")
        return redirect(url_for("venta"))

    carrito = obtener_carrito()
    if not carrito:
        flash("La venta no tiene productos")
        return redirect(url_for("venta"))

    db = get_db()
    # Verifica el stock otra vez justo antes de cobrar
    for item in carrito:
        prod = db.execute(
            "SELECT nombre, stock FROM productos WHERE id = ?", (item["producto_id"],)
        ).fetchone()
        if prod is None or item["cantidad"] > prod["stock"]:
            flash(f"Stock insuficiente para {item['nombre']}. Ajusta la venta")
            return redirect(url_for("venta"))

    fecha = datetime.now().isoformat(timespec="seconds")
    cursor = db.execute(
        "INSERT INTO ventas (fecha, total, usuario_id, metodo_pago) VALUES (?, ?, ?, ?)",
        (fecha, total_carrito(carrito), session["usuario_id"], metodo),
    )
    venta_id = cursor.lastrowid

    for item in carrito:
        db.execute(
            "INSERT INTO detalle_venta (venta_id, producto_id, cantidad, precio_unitario) "
            "VALUES (?, ?, ?, ?)",
            (venta_id, item["producto_id"], item["cantidad"], item["precio"]),
        )
        db.execute(
            "UPDATE productos SET stock = stock - ? WHERE id = ?",
            (item["cantidad"], item["producto_id"]),
        )

    db.execute(
        "INSERT INTO pedidos (venta_id, estado) VALUES (?, 'pendiente')", (venta_id,)
    )
    db.commit()

    session.pop("carrito", None)
    flash(f"Pago aprobado ({metodo}). Orden #{venta_id} enviada a preparación", "ok")
    return redirect(url_for("venta"))


# ---------- Pedidos ----------
def cargar_pedidos(db, estados):
    """Trae los pedidos en esos estados, con sus productos y los minutos de espera."""
    marcas = ",".join("?" * len(estados))
    filas = db.execute(
        f"SELECT p.id, p.venta_id, p.estado, v.fecha FROM pedidos p "
        f"JOIN ventas v ON v.id = p.venta_id "
        f"WHERE p.estado IN ({marcas}) ORDER BY v.fecha, p.id",
        estados,
    ).fetchall()

    resultado = []
    for f in filas:
        lineas = db.execute(
            "SELECT d.cantidad, pr.nombre FROM detalle_venta d "
            "JOIN productos pr ON pr.id = d.producto_id WHERE d.venta_id = ?",
            (f["venta_id"],),
        ).fetchall()
        espera = datetime.now() - datetime.fromisoformat(f["fecha"])
        resultado.append({
            "id": f["id"],
            "venta_id": f["venta_id"],
            "estado": f["estado"],
            "minutos": max(int(espera.total_seconds() // 60), 0),
            "lineas": lineas,
        })
    return resultado

@app.route("/pedidos")
@login_requerido
def pedidos():
    db = get_db()
    return render_template(
        "pedidos.html",
        pendientes=cargar_pedidos(db, ["pendiente"]),
        preparacion=cargar_pedidos(db, ["en preparacion"]),
        listos=cargar_pedidos(db, ["listo"]),
    )

@app.route("/pedidos/<int:pedido_id>/mover", methods=["POST"])
@login_requerido
def pedido_mover(pedido_id):
    destino = request.form.get("destino", "")
    if destino not in ESTADOS_PEDIDO:
        flash("Estado no válido")
        return redirect(url_for("pedidos"))
    db = get_db()
    db.execute("UPDATE pedidos SET estado = ? WHERE id = ?", (destino, pedido_id))
    db.commit()
    return redirect(url_for("pedidos"))


@app.route("/pantalla")
def pantalla():
    # Pantalla pública para la TV: no pide login y solo muestra números de orden
    db = get_db()
    return render_template(
        "pantalla.html",
        preparacion=cargar_pedidos(db, ["pendiente", "en preparacion"]),
        listos=cargar_pedidos(db, ["listo"]),
    )

@app.route("/historial_ventas")
@admin_requerido
def historial_ventas():
    db = get_db()
    ventas = db.execute("""
    SELECT
        v.id AS venta_id,
        v.fecha,
        v.total,
        u.usuario AS nombre_usuario
    FROM ventas v
    INNER JOIN usuarios u
        ON v.usuario_id = u.id
    ORDER BY v.fecha DESC
    """).fetchall()
    total = db.execute("SELECT COUNT(*) FROM ventas").fetchone()[0]
    return render_template(
        "historial_ventas.html",
        ventas=ventas, total=total,
    )

RUTAS_BODEGA = {
    "pedidos", "pedido_mover", "pantalla",
    "inventario", "inventario_agregar", "inventario_editar",
    "login", "logout", "static",
}

@app.before_request
def restringir_bodega():
    # Los usuarios de bodega solo pueden usar la cola de pedidos
    if session.get("rol") == "bodega" and request.endpoint not in RUTAS_BODEGA:
        return redirect(url_for("pedidos"))

if __name__ == "__main__":
    crear_tablas()
    app.run(debug=False)