# ShelfVision — готовый full-stack сайт

В комплекте:

- фронтенд для телефона и компьютера;
- backend на Flask;
- SQLite с постоянным сохранением;
- 84 филиала Астаны;
- 12 мерчандайзеров;
- несколько фотографий на один филиал;
- недельный контроль и оценка;
- архивирование недели;
- серверная проверка пароля `201100`;
- ассортимент, изображения товаров и TOP-приоритет;
- необязательное подключение OpenAI для анализа изображений.

## Самый простой запуск через Docker

```bash
cp .env.example .env
docker compose up -d --build
```

Откройте:

```text
http://IP_СЕРВЕРА:8000
```

Проверка работоспособности:

```text
http://IP_СЕРВЕРА:8000/health
```

## Настройка

Отредактируйте `.env`:

```env
SECRET_KEY=длинная-случайная-строка
RESET_PASSWORD=201100
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
MAX_UPLOAD_MB=20
```

Без `OPENAI_API_KEY` сайт полностью сохраняет филиалы, фото, недели, оценки и ассортимент, но оценка фотографий работает в демонстрационном режиме.

С ключом backend отправляет фотографии в OpenAI. Ключ хранится только на сервере и не попадает в HTML.

## Данные

- база: `data/shelfvision.db`;
- фотографии: `static/uploads/`.

Эти папки подключены как Docker volumes, поэтому данные не исчезают после перезапуска контейнера.

## Запуск без Docker

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
set -a; source .env; set +a
python app.py
```

## Для публичного сервера

Поставьте перед приложением Nginx или Caddy и включите HTTPS. Ограничьте доступ к папке проекта и делайте резервные копии `data/` и `static/uploads/`.

## GitHub

Проект подготовлен для GitHub:

- `.gitignore` не позволяет загрузить `.env`, базу SQLite и фотографии;
- GitHub Actions автоматически проверяет приложение и собирает Docker-образ;
- отдельный workflow может обновлять приложение на вашем сервере после push в `main`.

### Первая загрузка в новый репозиторий

Создайте пустой репозиторий на GitHub, затем выполните в папке проекта:

```bash
git init
git add .
git commit -m "Initial ShelfVision release"
git branch -M main
git remote add origin https://github.com/ВАШ_ЛОГИН/НАЗВАНИЕ_РЕПОЗИТОРИЯ.git
git push -u origin main
```

Не загружайте настоящий `.env`. На сервере создайте его отдельно:

```bash
cp .env.example .env
nano .env
```

### Автоматический деплой из GitHub

На сервере сначала клонируйте репозиторий:

```bash
git clone https://github.com/ВАШ_ЛОГИН/НАЗВАНИЕ_РЕПОЗИТОРИЯ.git
cd НАЗВАНИЕ_РЕПОЗИТОРИЯ
cp .env.example .env
nano .env
docker compose up -d --build
```

В GitHub откройте **Settings → Secrets and variables → Actions** и добавьте:

- `SSH_HOST` — IP или домен сервера;
- `SSH_USER` — пользователь SSH;
- `SSH_PRIVATE_KEY` — приватный SSH-ключ для подключения;
- `SSH_PORT` — порт SSH, обычно `22`;
- `APP_DIR` — полный путь к папке проекта на сервере, например `/opt/shelfvision`.

После этого каждый push в ветку `main` будет запускать `.github/workflows/deploy.yml` и обновлять приложение на сервере.

### Важно

Файлы `data/shelfvision.db`, `static/uploads/` и `.env` не попадают в GitHub. Они остаются только на сервере и не удаляются при обновлении через Docker Compose.
