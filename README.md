# DirectBot для Instagram

Выберите [запуск на VPS](#vps-без-покупки-домена) для постоянной работы или [локальный запуск](#локальный-запуск-на-windows) для теста.

## VPS без покупки домена

Этот вариант рассчитан на чистый VPS с Ubuntu 24.04 LTS, постоянным публичным IPv4 и доступом по SSH с правами sudo. Компьютер можно выключать. Бесплатный поддомен DuckDNS указывает на VPS, а Caddy получает и продлевает сертификат HTTPS. В интернет выходит только `/webhook`. Панель открывается через SSH без отдельного пароля в браузере. Используйте сервер, к которому имеют доступ только доверенные пользователи.

### 1. Подготовьте адрес и порты

1. Войдите на [DuckDNS](https://www.duckdns.org/), придумайте свободное имя и нажмите **add domain**. В поле **current ip** укажите IPv4 **сервера** и нажмите **update ip**. Удалите ошибочную запись IPv6, если она есть. При постоянном IP клиент DuckDNS не нужен.
2. В сетевых правилах хостинга разрешите входящие TCP 80 и 443. Сохраните доступ к SSH (обычно 22) со своего адреса. Не открывайте 8789, 8790 и 8791. Если на сервере уже работает UFW, разрешите в нём 80 и 443. Не меняйте правила SSH.
3. В PowerShell на компьютере проверьте адрес. Замените пример своим именем. Дождитесь, пока команда покажет IP сервера.

```powershell
Resolve-DnsName mydirectbot.duckdns.org -Type A
```

### 2. Перенесите код с компьютера

Откройте PowerShell в папке с `bot.py`. Если папки ещё нет, скачайте **Code → Download ZIP** из [закрытого репозитория](https://github.com/legendaryouroboros-cyber/DirectBot) и распакуйте. Подставьте в первую строку логин SSH и IP от хостинга. При первом подключении сверьте отпечаток ключа с данными хостинга.

```powershell
$server = "ubuntu@203.0.113.10"
ssh $server "mkdir -p directbot-src"
scp bot.py panel.html test_bot.py "${server}:directbot-src/"
ssh $server
```

Копируются только три файла. Доступ к GitHub на VPS не нужен. База и токены остаются на компьютере. Если бот уже настроен локально, на VPS потребуется заново подключить профили. Далее выполняйте команды в открывшемся терминале **сервера**.

### 3. Установите бота и включите автозапуск

```bash
sudo apt update
sudo apt install -y python3 caddy curl sqlite3
cd "$HOME/directbot-src" && python3 -B test_bot.py
```

Продолжайте, если тесты показали `OK`. Создайте системного пользователя без интерактивного входа и каталог для программы. Бот создаёт базу рядом с кодом.

```bash
sudo useradd --system --home-dir /opt/directbot --shell /usr/sbin/nologin directbot
sudo install -d -m 750 -o directbot -g directbot /opt/directbot
sudo install -m 644 "$HOME/directbot-src/bot.py" "$HOME/directbot-src/panel.html" /opt/directbot/
sudo tee /etc/systemd/system/directbot.service >/dev/null <<'UNIT'
[Unit]
Description=DirectBot for Instagram
After=network-online.target
Wants=network-online.target

[Service]
User=directbot
Group=directbot
WorkingDirectory=/opt/directbot
Environment=ADMIN_PORT=8791
ExecStart=/usr/bin/python3 -B -u /opt/directbot/bot.py
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now directbot
sudo systemctl is-active directbot
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8791/
```

Ожидайте `active` и `200`. Порт 8791 выбран специально, чтобы отличать серверную панель от локальной на 8790. Не запускайте второй экземпляр вручную.

### 4. Включите HTTPS

В первой строке замените имя на своё. Команды сохраняют копию стандартной конфигурации Caddy и заменяют её. Если на VPS уже есть сайты, добавьте только блок нового сайта к действующей конфигурации и сохраните остальные сайты.

```bash
DOMAIN=mydirectbot.duckdns.org
sudo cp -n /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-directbot
sudo tee /etc/caddy/Caddyfile >/dev/null <<EOF
$DOMAIN {
    handle /webhook {
        reverse_proxy 127.0.0.1:8789
    }
    handle {
        respond 404
    }
}
EOF
sudo caddy validate --config /etc/caddy/Caddyfile &&
sudo systemctl enable --now caddy &&
sudo systemctl reload caddy
```

Дайте [Caddy время на выпуск сертификата](https://caddyserver.com/docs/automatic-https). Проверьте оба адреса в том же окне SSH.

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "https://$DOMAIN/webhook"
curl -sS -o /dev/null -w '%{http_code}\n' "https://$DOMAIN/"
```

Ожидаемые ответы — **403** для запроса без параметров проверки Meta и **404** для корня сайта. Если сертификат не выпускается, проверьте DNS, порты 80 и 443 и журнал Caddy. Не отключайте проверку TLS.

### 5. Откройте серверную панель

В **новом окне PowerShell на компьютере** выполните команду со своими данными SSH.

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8791:127.0.0.1:8791 ubuntu@203.0.113.10
```

После входа окно может оставаться пустым. Откройте **[http://127.0.0.1:8791/](http://127.0.0.1:8791/)** именно по этому адресу. Панель проверяет имя хоста. Для закрытия туннеля нажмите Ctrl+C. Бот продолжит работать. Для следующего входа повторите только эту команду.

### 6. Подключите Instagram и проверьте выдачу

1. В [кабинете Meta](https://developers.facebook.com/apps/) выберите приложение с **Instagram API with Instagram Login**. Нужен профиль Business или Creator с доступом подключённых инструментов к сообщениям. Для тестового режима проверьте роли и приглашения.
2. В серверной панели **Настроить приложение Meta** сохраните **App Secret** из **App settings → Basic**. Из панели скопируйте **Verify token**. У каждого экземпляра бота он свой.
3. В **Configure webhooks** укажите Callback URL вида `https://mydirectbot.duckdns.org/webhook` со своим именем и серверный Verify token. Нажмите **Verify and save**. Включите `comments`, `messages`, `messaging_postbacks`. При переходе с Windows замените старый адрес Cloudflare. Для VPS этот туннель больше не нужен.
4. В **Generate access tokens** добавьте профиль, подтвердите вход и получите токен с правами `instagram_business_basic`, `instagram_business_manage_comments` и `instagram_business_manage_messages`. Для чужих профилей проверьте требования Meta к App Review и Advanced Access.
5. В панели нажмите **Добавить аккаунт**, вставьте токен, задайте слово «хочу» и HTTPS-ссылку на материал. Для теста укажите числовой Media ID одного ролика. Пустое поле включает все публикации. Для каждого следующего профиля повторите пункты 4–5 в том же приложении.
6. С другого разрешённого тестового аккаунта без подписки оставьте «Хочу 🔥». Откройте запросы в Direct и нажмите «Старт». Сначала должно прийти напоминание. Подпишитесь и повторите. Проверьте ссылку и запись «Ссылка отправлена» в панели. После успешного перехода остановите старый экземпляр на компьютере.

### 7. Диагностика, резервная копия и обновление

Выполняйте на VPS. Если нет событий, сначала проверьте адрес в Meta, выбранные поля вебхука, доступ к Direct и фильтр Media ID. Если панель не открывается, проверьте SSH-туннель из шага 5.

```bash
sudo systemctl status directbot caddy --no-pager
sudo journalctl -u directbot -n 50 --no-pager
sudo journalctl -u caddy -n 50 --no-pager
```

Перед обновлением создайте согласованную копию SQLite в закрытом каталоге. Копия содержит секреты. Для защиты от потери VPS храните отдельную зашифрованную копию вне сервера.

```bash
sudo install -d -m 700 /var/backups/directbot
sudo sqlite3 /opt/directbot/private.sqlite ".backup '/var/backups/directbot/$(date +%Y%m%d-%H%M%S).sqlite'"
```

Для обновления повторите загрузку трёх файлов из шага 2 и запустите тесты. Если результат `OK`, выполните на VPS следующие команды. База сохранится.

```bash
sudo install -m 644 "$HOME/directbot-src/bot.py" "$HOME/directbot-src/panel.html" /opt/directbot/ &&
sudo systemctl restart directbot &&
sudo systemctl is-active directbot
```

## Локальный запуск на Windows

1. Распакуйте архив в личную папку с правом записи. Нужен Python 3.11 или новее. Внешних библиотек нет.
2. На Windows запустите Start.cmd и оставьте окно открытым. Другой вариант — выполните `python bot.py` и откройте [панель](http://127.0.0.1:8790/). Запускайте только один экземпляр.
3. В [Meta for Developers](https://developers.facebook.com/apps/) настройте приложение с Instagram API with Instagram Login. Для подключения нужны профессиональные профили Business или Creator. Включите доступ к сообщениям для подключённых инструментов. Для собственных тестовых профилей назначьте роли и примите приглашения. Для сторонних аккаунтов проверьте требования Meta к App Review и Advanced Access.
4. В разделе «Настроить приложение Meta» введите App Secret для проверки подписи вебхуков. Скопируйте сгенерированный Verify token в настройки вебхука Meta. Это разные значения.
5. Настройте публичный HTTPS-адрес через обратный прокси или туннель к локальному порту 8789. Например, при установленном cloudflared для теста выполните в отдельном окне `cloudflared tunnel --url http://127.0.0.1:8789`. Допишите /webhook к полученному HTTPS-адресу и вставьте в Callback URL. При смене адреса обновите его в Meta. Не публикуйте порт 8790.
6. В настройках вебхуков Instagram включите comments, messages и messaging_postbacks. Для каждого аккаунта получите отдельный Instagram User Access Token через то же приложение с правами instagram_business_basic, instagram_business_manage_comments и instagram_business_manage_messages.
7. В панели укажите токен, кодовое слово, ссылку HTTPS на PDF или другой материал. Проверьте доступность ссылки без входа. Чтобы ограничить ответы одним видео, укажите числовой Instagram Media ID из API. Пустое поле охватывает все публикации, включая фото. При сохранении бот запрашивает имя профиля и подключает события. Повторите через «Добавить аккаунт».
8. С другого профиля оставьте «Хочу 🔥» под роликом. Проверьте запросы в Direct. Нажмите «Старт» до подписки, подпишитесь и повторите. В журнале панели должна появиться запись «Ссылка отправлена».

## Поведение и эксплуатация

- Для каждого профиля доступно одно активное правило. Регистр игнорируется. Слово «хочу» сработает в «я хочу PDF», но не в «захочу». Бот цитирует до 140 символов комментария.
- Если Meta отклоняет формат кнопки с кодом 100, бот пробует текстовое приглашение. Можно ответить «Старт» вручную. Проверяется поле [is_user_follow_business](https://www.postman.com/meta/instagram/request/gispfjr/get-user-profile-info) для собеседника именно этого профиля. Неизвестный статус не открывает доступ.
- Заявка хранится 30 дней или до выдачи. При нескольких приглашениях действует последнее. Изменение ссылки применяется к новым приглашениям. Статическую ссылку получатель может переслать.
- Настройки, токены и секрет хранятся без шифрования в private.sqlite рядом с программой. Ограничьте доступ к папке и резервным копиям. Не пересылайте файл базы. Пауза отключает обработку, но не отзывает токен. Обновляйте токены вручную через «Изменить» до истечения срока.
- Для постоянной работы нужны непрерывно работающий процесс и стабильный HTTPS-адрес. Версия Graph API задаётся переменной GRAPH_VERSION, по умолчанию v25.0. Проверка без Instagram — `python -B test_bot.py`. Тесты используют отдельную временную базу и имитируют ответы Meta.
