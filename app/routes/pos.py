from decimal import Decimal
from flask import Blueprint, jsonify, render_template, request, session
from app import db
from app.models.inventario import MovimientoInventario
from app.models.producto import Categoria, PresentacionProducto, Producto
from app.models.venta import DetalleVenta, Venta

pos_bp = Blueprint('pos', __name__, url_prefix='/pos')


@pos_bp.route('/')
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
        .order_by(Producto.nombre.asc())
        .all()
    )

    catalogo_serializado = []
    for p in productos:
        presentaciones_activas = [
            {
                'id_presentacion': pres.id_presentacion,
                'nombre_presentacion': pres.nombre_presentacion,
                'unidades_por_presentacion': pres.unidades_por_presentacion,
                'precio_venta': float(pres.precio_venta),
            }
            for pres in p.presentaciones
            if pres.estado
        ]

        catalogo_serializado.append({
            'id_producto': p.id_producto,
            'id_categoria': p.id_categoria,
            'categoria_nombre': p.categoria.nombre if p.categoria else 'Sin categoría',
            'nombre': p.nombre,
            'descripcion': p.descripcion or '',
            'tipo': p.tipo,
            'precio_venta': float(p.precio_venta),
            'stock_actual': p.stock_actual,
            'stock_minimo': p.stock_minimo,
            'presentaciones': presentaciones_activas,
        })

    return render_template(
        'pos/index.html',
        categorias=categorias,
        productos=productos,
        catalogo_json=catalogo_serializado,
    )


@pos_bp.route('/registrar-venta', methods=['POST'])
def registrar_venta():
    usuario_id = session.get('usuario_id')
    if not usuario_id:
        return jsonify({'ok': False, 'mensaje': 'Sesión no válida. Inicia sesión de nuevo.'}), 401

    data = request.get_json(silent=True) or {}
    items = data.get('items', [])
    medio_pago = (data.get('medio_pago') or 'Efectivo').strip()

    if not items:
        return jsonify({'ok': False, 'mensaje': 'El carrito está vacío.'}), 400

    try:
        # 1. Agrupamos consumo total de unidades base por producto para validar stock real
        unidades_requeridas_por_producto = {}
        lineas_preparadas = []
        total_venta = Decimal('0.00')

        for item in items:
            id_producto = int(item.get('id_producto'))
            id_presentacion = item.get('id_presentacion')
            cantidad = int(item.get('cantidad', 0))

            if cantidad <= 0:
                return jsonify({'ok': False, 'mensaje': 'Las cantidades deben ser mayores a cero.'}), 400

            producto = db.session.get(Producto, id_producto)
            if not producto or not producto.estado:
                return jsonify({'ok': False, 'mensaje': 'Uno de los productos ya no está disponible.'}), 404

            unidades_por_pres = 1
            precio_unitario = Decimal(str(producto.precio_venta))
            presentacion_obj = None

            if id_presentacion is not None:
                presentacion_obj = db.session.get(PresentacionProducto, int(id_presentacion))
                if (
                    not presentacion_obj
                    or not presentacion_obj.estado
                    or presentacion_obj.id_producto != producto.id_producto
                ):
                    return jsonify({
                        'ok': False,
                        'mensaje': f'Presentación inválida para {producto.nombre}.',
                    }), 400
                unidades_por_pres = presentacion_obj.unidades_por_presentacion
                precio_unitario = Decimal(str(presentacion_obj.precio_venta))

            unidades_base = cantidad * unidades_por_pres
            subtotal = precio_unitario * Decimal(cantidad)
            total_venta += subtotal

            unidades_requeridas_por_producto[producto.id_producto] = (
                unidades_requeridas_por_producto.get(producto.id_producto, 0) + unidades_base
            )

            lineas_preparadas.append({
                'producto': producto,
                'presentacion': presentacion_obj,
                'cantidad': cantidad,
                'unidades_por_pres': unidades_por_pres,
                'unidades_base': unidades_base,
                'precio_unitario': precio_unitario,
                'subtotal': subtotal,
            })

        # 2. Validar stock en productos físicos (los tipo 'Servicio' no descuentan inventario)
        for id_prod, req_unidades in unidades_requeridas_por_producto.items():
            prod = db.session.get(Producto, id_prod)
            if prod.tipo.lower() != 'servicio' and prod.stock_actual < req_unidades:
                return jsonify({
                    'ok': False,
                    'mensaje': f'Stock insuficiente para "{prod.nombre}". Disponible: {prod.stock_actual}, solicitado: {req_unidades}.',
                }), 400

        # 3. Crear encabezado de Venta
        nueva_venta = Venta(
            id_usuario=usuario_id,
            total=total_venta,
            medio_pago=medio_pago,
            estado='Completada',
        )
        db.session.add(nueva_venta)
        db.session.flush()  # Obtenemos id_venta antes del commit

        # 4. Guardar detalles, descontar stock y registrar MovimientoInventario
        for linea in lineas_preparadas:
            prod = linea['producto']
            pres = linea['presentacion']

            detalle = DetalleVenta(
                id_venta=nueva_venta.id_venta,
                id_producto=prod.id_producto,
                id_presentacion=pres.id_presentacion if pres else None,
                cantidad=linea['cantidad'],
                unidades_por_presentacion_aplicadas=linea['unidades_por_pres'],
                precio_unitario=linea['precio_unitario'],
                subtotal=linea['subtotal'],
            )
            db.session.add(detalle)

            if prod.tipo.lower() != 'servicio':
                prod.stock_actual -= linea['unidades_base']

                etiqueta_pres = f" ({pres.nombre_presentacion})" if pres else ""
                movimiento = MovimientoInventario(
                    id_producto=prod.id_producto,
                    id_usuario=usuario_id,
                    tipo_movimiento='Salida',
                    cantidad_base=linea['unidades_base'],
                    motivo=f'Venta POS #{nueva_venta.id_venta}{etiqueta_pres}',
                    tipo_referencia='Venta',
                    id_referencia=nueva_venta.id_venta,
                )
                db.session.add(movimiento)

        db.session.commit()

        return jsonify({
            'ok': True,
            'mensaje': f'Venta #{nueva_venta.id_venta} registrada correctamente.',
            'id_venta': nueva_venta.id_venta,
            'total': float(total_venta),
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({'ok': False, 'mensaje': f'Error al registrar la venta: {str(e)}'}), 500