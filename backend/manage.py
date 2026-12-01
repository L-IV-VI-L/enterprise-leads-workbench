import argparse
import secrets
import sqlite3

from .auth import create_account, initialize_auth, replace_account


def main():
    parser = argparse.ArgumentParser(description='管理工作台登录账号。')
    parser.add_argument('command', choices=('create-account', 'reset-account'))
    parser.add_argument('--username', default='workbench', help='登录账号，默认 workbench。')
    args = parser.parse_args()
    username = args.username.strip()
    if not 1 <= len(username) <= 80:
        parser.error('账号长度须为 1–80 个字符。')

    initialize_auth()
    password = secrets.token_urlsafe(24)
    try:
        if args.command == 'create-account':
            create_account(username, password)
        else:
            replace_account(username, password)
    except sqlite3.IntegrityError:
        parser.error('账号已存在。需要更换账号或密码时请使用 reset-account。')
    except LookupError as error:
        parser.error(str(error))

    print(f'账号  {username}')
    print(f'密码  {password}')


if __name__ == '__main__':
    main()
