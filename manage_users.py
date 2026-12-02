"""Local-only account management: py manage_users.py create correo@dominio.com"""
import argparse
import getpass
import sys

from backend.auth import AuthStore
from backend.config import AUTH_DB_PATH


def main():
    parser = argparse.ArgumentParser(description='Administrar las cuentas de acceso de la aplicación.')
    subparsers = parser.add_subparsers(dest='command', required=True)
    for name, help_text in [('create', 'Crear una cuenta'), ('password', 'Cambiar la contraseña y cerrar sus sesiones'),
                            ('delete', 'Eliminar una cuenta y sus sesiones')]:
        subparsers.add_parser(name, help=help_text).add_argument('email')
    subparsers.add_parser('list', help='Listar los correos registrados')
    args = parser.parse_args()
    store = AuthStore(AUTH_DB_PATH)
    try:
        if args.command == 'list':
            print('\n'.join(store.list_users()) or 'No hay cuentas. Crea una con: py manage_users.py create correo@dominio.com')
        elif args.command == 'delete':
            if input(f'Eliminar la cuenta {args.email} y cerrar sus sesiones (escribe ELIMINAR): ') != 'ELIMINAR':
                print('Operación cancelada.')
                return 0
            store.delete_user(args.email)
            print('Cuenta eliminada.')
        else:
            if not sys.stdin.isatty():
                raise ValueError('Ejecuta este comando en una terminal interactiva para introducir la contraseña de forma oculta.')
            password = getpass.getpass('Contraseña (mínimo 12 caracteres): ')
            if password != getpass.getpass('Repite la contraseña: '):
                raise ValueError('Las contraseñas no coinciden.')
            if args.command == 'create':
                email = store.create_user(args.email, password)
                print(f'Cuenta creada: {email}')
            else:
                store.set_password(args.email, password)
                print('Contraseña actualizada. Las sesiones anteriores quedaron cerradas.')
    except (ValueError, EOFError, KeyboardInterrupt) as exc:
        print(str(exc) or 'Operación cancelada.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
