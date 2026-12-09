"""Carga los datos iniciales y comerciales optimizados para Miscelia (idempotente).

Uso:  python seed.py
Variables opcionales en el .env: ADMIN_USER, ADMIN_PASSWORD
"""
import os
import secrets

from app import create_app, db
from app.models import Categoria, Rol, Usuario

# 1. Roles del sistema
ROLES = [
    ('Administrador', 'Control total, gestión de usuarios, inventario y finanzas'),
    ('Vendedor', 'Acceso al Punto de Venta (POS) y registro de transacciones'),
]

# 2. Categorías comerciales depuradas según el inventario real de la miscelánea (Cero electrodomésticos, cero muebles)
CATEGORIAS_MISCELANIA = [
    'Papelería y Útiles Escolares',
    'Ferretería y Accesorios Menores',
    'Plásticos y Organizadores del Hogar',  # ¡Aquí van los porta-comidas!
    'Cristalería y Menaje Menor',          # Vasos, jarras, jarrones de vidrio
    'Aseo, Limpieza y Perfumería',
    'Joyería, Bisutería y Piercings',
    'Variedades, Regalos y Novedades',
]


def crear_roles():
    for nombre, descripcion in ROLES:
        if not Rol.query.filter_by(nombre=nombre).first():
            db.session.add(Rol(nombre=nombre, descripcion=descripcion))
    db.session.flush()
    print("Roles de usuario verificados/creados.")


def crear_categorias():
    for nombre in CATEGORIAS_MISCELANIA:
        if not Categoria.query.filter_by(nombre=nombre).first():
            db.session.add(Categoria(nombre=nombre))
    db.session.flush()
    print("Categorías comerciales de Miscelia verificadas/creadas con éxito.")


def crear_super_admin():
    # Tu usuario principal configurado como Super Admin
    usuario_acceso = os.getenv('ADMIN_USER', 'duber_admin')
    
    if Usuario.query.filter_by(usuario_acceso=usuario_acceso).first():
        print(f"El Super Administrador '{usuario_acceso}' ya existe; omitiendo creación.")
        return

    password = os.getenv('ADMIN_PASSWORD') or secrets.token_urlsafe(10)
    generada = not os.getenv('ADMIN_PASSWORD')

    # Crear tu cuenta personal como Super Admin
    super_admin = Usuario(nombre='Duber Andrés Urbano Martínez', usuario_acceso=usuario_acceso)
    super_admin.establecer_password(password)
    
    # Asignar el rol de Administrador de manera relacional
    rol_admin = Rol.query.filter_by(nombre='Administrador').one()
    super_admin.roles.append(rol_admin)
    
    db.session.add(super_admin)
    print(f"✨ Super Administrador creado con éxito -> Usuario: '{usuario_acceso}'")
    
    if generada:
        print(f"🔑 Contraseña temporal generada para ti (guárdala bien): {password}")


def main():
    app = create_app()
    with app.app_context():
        print("Iniciando la siembra inteligente para Miscelia...")
        crear_roles()
        crear_categorias()
        crear_super_admin()
        db.session.commit()
    print("¡Base de datos lista con identidad de negocio real!")


if __name__ == '__main__':
    main()