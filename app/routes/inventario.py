from decimal import Decimal, InvalidOperation
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from app import db
from app.models.inventario import MovimientoInventario
from app.models.producto import Categoria, Producto
from app.models.proveedor import DetalleCompra
from app.models.venta import DetalleVenta

inventario_bp = Blueprint('inventario', __name__, url_prefix='/inventario')


def _es_admin():
    roles = session.get('roles', [])
    return 'Administrador' in roles


@inventario_bp.route('/')
def index():
    categorias = (
        Categoria.query
        .filter_by(estado=True)
        .order_by(Categoria.nombre.asc())
        .all()
    )

    productos = (
        Producto.query
        .filter_by(estado=True)
        .order_by(Producto.id_producto.desc())
        .all()
    )

    return render_template(
        'inventario/index.html',
        categorias=categorias,
        productos=productos,
    )


@inventario_bp.route('/categorias/nueva', methods=['POST'])
def nueva_categoria():
    nombre = request.form.get('nombre_categoria', '').strip()
    descripcion = request.form.get('descripcion_categoria', '').strip() or None

    if not nombre:
        flash('El nombre de la categoría es obligatorio.', 'danger')
        return redirect(url_for('inventario.index'))

    existente = Categoria.query.filter(Categoria.nombre.ilike(nombre)).first()
    if existente:
        if not existente.estado:
            existente.estado = True
            if descripcion:
                existente.descripcion = descripcion
            db.session.commit()
            flash(f'Categoría "{existente.nombre}" reactivada correctamente.', 'success')
        else:
            flash(f'La categoría "{existente.nombre}" ya existe.', 'warning')
        return redirect(url_for('inventario.index'))

    nueva = Categoria(
        nombre=nombre,
        descripcion=descripcion,
        estado=True,
    )
    db.session.add(nueva)
    db.session.commit()

    flash(f'Categoría "{nueva.nombre}" creada con éxito.', 'success')
    return redirect(url_for('inventario.index'))


@inventario_bp.route('/categorias/<int:id_categoria>/eliminar', methods=['POST'])
def eliminar_categoria(id_categoria):
    if not _es_admin():
        flash('Solo un Administrador puede eliminar categorías.', 'danger')
        return redirect(url_for('inventario.index'))

    categoria = db.session.get(Categoria, id_categoria)
    if not categoria:
        flash('La categoría no existe.', 'danger')
        return redirect(url_for('inventario.index'))

    productos_activos = Producto.query.filter_by(
        id_categoria=categoria.id_categoria,
        estado=True,
    ).count()

    if productos_activos > 0:
        flash(
            f'No puedes eliminar "{categoria.nombre}" porque tiene {productos_activos} producto(s) activo(s). '
            'Elimina o reasigna esos productos primero.',
            'warning',
        )
        return redirect(url_for('inventario.index'))

    # Revisamos si quedaron productos inactivos con historial bajo esta categoría
    productos_totales = Producto.query.filter_by(id_categoria=categoria.id_categoria).count()

    if productos_totales > 0:
        categoria.estado = False
        db.session.commit()
        flash(
            f'Categoría "{categoria.nombre}" archivada/desactivada (conserva productos históricos).',
            'info',
        )
    else:
        db.session.delete(categoria)
        db.session.commit()
        flash(f'Categoría "{categoria.nombre}" eliminada definitivamente.', 'success')

    return redirect(url_for('inventario.index'))


@inventario_bp.route('/productos/nuevo', methods=['POST'])
def nuevo_producto():
    usuario_id = session.get('usuario_id')
    nombre = request.form.get('nombre', '').strip()
    descripcion = request.form.get('descripcion', '').strip() or None
    tipo = (request.form.get('tipo') or 'Físico').strip()
    id_categoria_raw = request.form.get('id_categoria', '').strip()
    precio_raw = request.form.get('precio_venta', '').strip()
    stock_raw = request.form.get('stock_actual', '0').strip()
    stock_min_raw = request.form.get('stock_minimo', '5').strip()

    if not nombre or not id_categoria_raw or not precio_raw:
        flash('Completa nombre, categoría y precio de venta.', 'danger')
        return redirect(url_for('inventario.index'))

    categoria = db.session.get(Categoria, int(id_categoria_raw))
    if not categoria or not categoria.estado:
        flash('Selecciona una categoría válida.', 'danger')
        return redirect(url_for('inventario.index'))

    try:
        precio_venta = Decimal(precio_raw.replace(',', '.'))
        if precio_venta <= 0:
            raise InvalidOperation()
    except InvalidOperation:
        flash('El precio de venta debe ser un número mayor a cero.', 'danger')
        return redirect(url_for('inventario.index'))

    try:
        es_servicio = tipo.lower() == 'servicio'
        stock_actual = 0 if es_servicio else int(stock_raw or 0)
        stock_minimo = 0 if es_servicio else int(stock_min_raw or 5)
        if stock_actual < 0 or stock_minimo < 0:
            raise ValueError()
    except ValueError:
        flash('El stock actual y el stock mínimo deben ser números enteros válidos (>= 0).', 'danger')
        return redirect(url_for('inventario.index'))

    producto = Producto(
        id_categoria=categoria.id_categoria,
        nombre=nombre,
        descripcion=descripcion,
        tipo='Servicio' if es_servicio else 'Físico',
        precio_venta=precio_venta,
        stock_actual=stock_actual,
        stock_minimo=stock_minimo,
        publicado=True,
        estado=True,
    )
    db.session.add(producto)
    db.session.flush()

    if not es_servicio and stock_actual > 0 and usuario_id:
        mov = MovimientoInventario(
            id_producto=producto.id_producto,
            id_usuario=usuario_id,
            tipo_movimiento='Entrada',
            cantidad_base=stock_actual,
            motivo='Stock inicial al registrar producto',
            tipo_referencia='Inicial',
            id_referencia=producto.id_producto,
        )
        db.session.add(mov)

    db.session.commit()
    flash(f'Producto "{producto.nombre}" registrado correctamente.', 'success')
    return redirect(url_for('inventario.index'))


@inventario_bp.route('/productos/<int:id_producto>/eliminar', methods=['POST'])
def eliminar_producto(id_producto):
    if not _es_admin():
        flash('Solo un Administrador puede eliminar productos del inventario.', 'danger')
        return redirect(url_for('inventario.index'))

    producto = db.session.get(Producto, id_producto)
    if not producto:
        flash('El producto no existe.', 'danger')
        return redirect(url_for('inventario.index'))

    tiene_ventas = DetalleVenta.query.filter_by(id_producto=producto.id_producto).first() is not None
    tiene_compras = DetalleCompra.query.filter_by(id_producto=producto.id_producto).first() is not None

    if tiene_ventas or tiene_compras:
        # Conservamos integridad histórica: lo retiramos del catálogo activo y del POS
        producto.estado = False
        producto.publicado = False
        for pres in producto.presentaciones:
            pres.estado = False
        db.session.commit()
        flash(
            f'"{producto.nombre}" ya tiene historial de ventas o compras, así que fue desactivado '
            'y retirado del POS sin dañar tus registros.',
            'info',
        )
    else:
        # Nunca se vendió ni compró: borramos movimientos iniciales, presentaciones y el producto
        MovimientoInventario.query.filter_by(id_producto=producto.id_producto).delete()
        for pres in list(producto.presentaciones):
            db.session.delete(pres)
        db.session.delete(producto)
        db.session.commit()
        flash(f'Producto "{producto.nombre}" eliminado definitivamente.', 'success')

    return redirect(url_for('inventario.index'))


@inventario_bp.route('/productos/<int:id_producto>/movimiento', methods=['POST'])
def registrar_movimiento(id_producto):
    usuario_id = session.get('usuario_id')
    producto = db.session.get(Producto, id_producto)

    if not producto:
        flash('Producto no encontrado.', 'danger')
        return redirect(url_for('inventario.index'))

    if producto.tipo.lower() == 'servicio':
        flash('Los productos de tipo Servicio no manejan stock físico.', 'warning')
        return redirect(url_for('inventario.index'))

    tipo_mov = (request.form.get('tipo_movimiento') or 'Entrada').strip()
    motivo = request.form.get('motivo', '').strip() or f'{tipo_mov} de inventario'

    try:
        cantidad = int(request.form.get('cantidad', '0').strip())
        if cantidad <= 0:
            raise ValueError()
    except ValueError:
        flash('La cantidad debe ser un número entero mayor a cero.', 'danger')
        return redirect(url_for('inventario.index'))

    if tipo_mov == 'Entrada':
        producto.stock_actual += cantidad
        cantidad_base = cantidad
    elif tipo_mov == 'Ajuste':
        modo_ajuste = request.form.get('modo_ajuste', 'sumar')
        if modo_ajuste == 'restar':
            if producto.stock_actual < cantidad:
                flash(f'No puedes descontar {cantidad} unidades; stock actual: {producto.stock_actual}.', 'danger')
                return redirect(url_for('inventario.index'))
            producto.stock_actual -= cantidad
            cantidad_base = cantidad
        else:
            producto.stock_actual += cantidad
            cantidad_base = cantidad
    else:
        flash('Tipo de movimiento no válido.', 'danger')
        return redirect(url_for('inventario.index'))

    mov = MovimientoInventario(
        id_producto=producto.id_producto,
        id_usuario=usuario_id,
        tipo_movimiento=tipo_mov,
        cantidad_base=cantidad_base,
        motivo=motivo,
        tipo_referencia='Ajuste Manual',
        id_referencia=producto.id_producto,
    )
    db.session.add(mov)
    db.session.commit()

    flash(f'Stock actualizado para "{producto.nombre}" (Nuevo stock: {producto.stock_actual}).', 'success')
    return redirect(url_for('inventario.index'))