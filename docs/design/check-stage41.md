# Проверка 3.2 и 4.1 в PowerShell

Открывайте каждый терминал из корня проекта. Для повторной проверки используйте свежий тестовый сервер и свободные порты 5173 и 8011. Рабочий backend на 8000 для этих тестов не нужен.

## 1. Терминал A · тесты и сборка

```powershell
Push-Location backend
..\.tools\venv211\Scripts\python.exe -m pytest -q
..\.tools\venv211\Scripts\python.exe -m pytest test_adaptation.py -vv
Pop-Location
Push-Location frontend
.\node_modules\.bin\tsc.cmd --noEmit
npm.cmd run build
Pop-Location
git diff --check
```

## 2. Терминал B · временная база с миграциями

Оставьте процесс работающим до конца браузерных тестов.

```powershell
Set-Location backend
..\.tools\venv211\Scripts\python.exe -c "import tempfile,uvicorn; from pathlib import Path; from main import create_app; from providers import DemoProvider; uvicorn.run(create_app(Path(tempfile.mkdtemp())/'test.db',DemoProvider()),host='127.0.0.1',port=8011)"
```

## 3. Терминал C · интерфейс

Если Vite уже работает на 5173, используйте его.

```powershell
npm.cmd --prefix frontend run dev -- --host 127.0.0.1 --strictPort
```

## 4. Терминал A · Edge

Сценарии перенаправляют запросы в демо. Обычная вкладка Vite обращается к backend на 8000.

```powershell
$env:NODE_PATH="$PWD\.tools\node_modules"
$env:TEST_PYTHON="$PWD\.tools\venv211\Scripts\python.exe"
node tests/adaptation.cjs
node tests/dialogues.cjs
node tests/design.cjs
node tests/memory.cjs
node tests/emotions.cjs
node tests/life.cjs
node tests/social.cjs
node tests/news.cjs
```

## 5. Ручная проверка

Для бесплатной проверки при свободном порте 8000 повторите команду терминала B в отдельном терминале, заменив 8011 на 8000. Откройте http://127.0.0.1:5173 и проверьте надпись «Демо без нейросети» в профиле. Остановить запущенные для проверки процессы можно через Ctrl+C.

- 390 px — переключите собеседника сверху, откройте клавиатуру, введите длинный текст и проверьте доступность кнопки отправки.
- 1024 px — проверьте две строки плашек и перемотку через часы.
- 1440 px — проверьте сцену и прокрутку длинной истории при закреплённом вводе.
- В демо отправьте «Ты идиот». Проверьте сердитую реакцию, сохранение после перезагрузки и возврат к устойчивому состоянию после перемотки на час без новых событий и смену чата во время реакции.
- Откройте профиль через многоточие, проверьте память, события, настройки общения и закрытие по Escape.
- Спросите «Расскажи о себе», отправьте «Отвечай покороче», повторите вопрос. Смените оценку, отмените её, сбросьте адаптацию и сравните ответ с исходным.
