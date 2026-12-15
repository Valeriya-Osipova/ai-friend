# Матрица приёмки · 15.12.2026

[Оригинал](original-task.md) нумеруется по физическим строкам исходного файла. Для FR-63 источник — также §8 [задания аудита](../ai-history/05-audit.md). Это отдельное обязательное уточнение бесплатной проверки со слов заказчика. Содержание отсутствующего «СНАЧАЛА_ПРОЧИТАЙТЕ.md» неизвестно, строки за него не начислялись. Образ, анимация и форма отображения настроения оставлены на усмотрение разработчика. Примеры реализации не считались самостоятельными обязательствами.

Все строки обязательны для сдачи (P1). DONE — проверено в пределах указанного критерия, PARTIAL — есть только часть, NOT_IMPLEMENTED — механизм отсутствует, NOT_VERIFIED — есть реализация без достаточной проверки, BLOCKED — есть конкретный блокер. Пустая реализация с файлами означает проверенную область поиска, где нужна доработка. Пути Python и каталогов backend указаны относительно backend/. Подтверждения — [отчёт](../project-audit.md), [ответы С1–М3](../openai-evaluation.md), тесты backend/test*.py, [Edge](../../tests/dialogues.cjs).

DONE — 57, PARTIAL — 4, NOT_IMPLEMENTED — 0, NOT_VERIFIED — 2, BLOCKED — 0. Доля DONE = 57/63 = 90,5%. Все строки равновесны. Частичные баллы не начислялись. Это доля критериев, трудоёмкость не оценивалась.

|ID|Пункт и предмет|Приёмка|Статус|Есть|Файлы|Как проверить|Свидетельство|Пробел|Этап|Приоритет|
|---|---|---|---|---|---|---|---|---|---|---|
|FR-01|[L2](original-task.md#L2) Интерес живого общения|Различимые естественные реакции в разных ситуациях|PARTIAL|Живые детали, общий шаблон поддержки|context.py, providers.py|Сопоставить 3 пары|С1–М3|Длинный слепой тест|4.3|P1|
|FR-02|[L2](original-task.md#L2) Эмоции|Выражение эмоций в речи|DONE|Тревога, самоирония|context.py, providers.py|Сравнить признания|С2, М2|—|—|P1|
|FR-03|[L2](original-task.md#L2) Повседневные дела|Описано занятие в обычной жизни|DONE|Заказы, учёба и музыка|catalog.py, characters/|Сверить анкеты|С1, М1|—|—|P1|
|FR-04|[L2](original-task.md#L2) Собственные истории|Есть личная линия с участниками|DONE|Выставка и распад группы|catalog.py, characters/|Спросить о переживаниях|С2, М2|—|—|P1|
|FR-05|[L3](original-task.md#L3) Город и страна|Видны оба места проживания|DONE|Барселона, Испания и Санкт-Петербург, Россия|catalog.py, characters/|GET обоих профилей|test_catalog, анкеты|—|—|P1|
|FR-06|[L3](original-task.md#L3) Сам поднимает темы|Инициатива без вопроса|DONE|Инициатива по событию в демо|social.py, providers.py|[Проверка](../../README.md#social25)|test_social.py, tests/social.cjs|—|2.5|P1|
|FR-07|[L3](original-task.md#L3) Сам рассказывает о жизни|Сам начинает личную историю|DONE|Инициатива по событию в демо|social.py, providers.py|[Проверка](../../README.md#social25)|test_social.py, tests/social.cjs|—|2.5|P1|
|FR-08|[L5](original-task.md#L5) Биография|Предыстория обоих связна|DONE|Семья, учёба, занятия|catalog.py, characters/|Читать profile.json|test_catalog, biographies.md|—|—|P1|
|FR-09|[L5](original-task.md#L5) Привычки|У каждого свои привычки|DONE|Прогулки с камерой, запись риффов|catalog.py, characters/|Проверить habits|test_config, анкеты|—|—|P1|
|FR-10|[L5](original-task.md#L5) Интересы|Отдельные списки в профилях|DONE|Фото и музыка|catalog.py, characters/|Профиль и GET|test_catalog, Edge|—|—|P1|
|FR-11|[L5](original-task.md#L5) Отношения с друзьями|Знакомство и характер отношений|DONE|По три связи|catalog.py, characters/|Проверить relationships.json|test_catalog, анкеты|—|—|P1|
|FR-12|[L6](original-task.md#L6) Переписка|Возможен обмен сообщениями|DONE|POST и список сообщений|frontend/src/main.tsx, style.css|Отправить обоим|6 успешных ходов и Edge|—|—|P1|
|FR-13|[L6](original-task.md#L6) Сохраняет характер|Не меняет образ при смене темы и давлении|PARTIAL|Различимы на коротком отрезке|context.py, providers.py|Сравнить роли|С1–М3|Длинный диалог, смена роли|4.3|P1|
|FR-14|[L6](original-task.md#L6) Эмпатия|Откликается на усталость без обесценивания|PARTIAL|Есть поддержка, неоднозначный тон Софии|context.py, providers.py|Сообщить об усталости|С3, М3|Уточнить стиль и проверить повторно|4.2|P1|
|FR-15|[L7](original-task.md#L7) Настроение от разговора|Реплика меняет mood один раз|DONE|Один сигнал на UUID|emotions.py, context.py, main.tsx|[Проверка](../emotion-system.md)|test_emotions.py, tests/emotions.cjs|—|2.3|P1|
|FR-16|[L7](original-task.md#L7) Настроение от жизни|Событие меняет mood|DONE|Эмоции от life_event|life.py, Life.tsx|[Проверка](../../README.md#life24)|test_life.py, tests/life.cjs|—|2.4|P1|
|FR-17|[L7](original-task.md#L7) Настроение влияет на ответы|Разный тон при прочих равных|DONE|Тон по состоянию в демо|emotions.py, context.py, main.tsx|[Проверка](../emotion-system.md)|test_emotions.py, tests/emotions.cjs|—|2.3|P1|
|FR-18|[L8](original-task.md#L8) История|После запуска видна переписка|DONE|SQLite и пагинация|database.py, migrations/|Перезапустить|test_restart|—|—|P1|
|FR-19|[L8](original-task.md#L8) Важные сведения о пользователе|Факт доступен за окном истории|DONE|Изоляция и версии|facts.py, memory.py|Спросить после 13 ходов и рестарта|[Edge и mock](../memory-system.md), test_full_path|Оценить извлечение GPT вручную|2.2|P1|
|FR-20|[L8](original-task.md#L8) Сведения о персонаже|Хранится устойчивый профиль|DONE|JSON и состояние|catalog.py, characters/|Перезапуск|test_restart_state, test_catalog|—|—|P1|
|FR-21|[L8](original-task.md#L8) Сведения о друзьях|Сохраняются значимые сведения|DONE|Статичные файлы с ID|catalog.py, characters/|Сверить окружение|test_catalog, test_prompt, анкеты|—|—|P1|
|FR-22|[L9](original-task.md#L9) Развитие между разговорами|После паузы новая стадия|DONE|Семь этапов с перемоткой|life.py, Life.tsx|[Проверка](../../README.md#life24)|test_life.py, tests/life.cjs|—|2.4|P1|
|FR-23|[L10](original-task.md#L10) Получение реальных новостей|Источник соответствует географии|DONE|Две проверенные городские RSS|news.py, main.tsx|[Проверка](../../README.md#rss31)|test_news.py, tests/news.cjs|—|3.1|P1|
|FR-24|[L10](original-task.md#L10) Обсуждение новости|Ответ по проверенному тексту|DONE|Выбор по ID и обсуждение в демо|news.py, main.tsx|[Проверка](../../README.md#rss31)|test_news.py, tests/news.cjs|—|3.1|P1|
|FR-25|[L10](original-task.md#L10) Открытие источника|Ссылка ведёт на первоисточник|DONE|Ссылка из SQLite, проверено HTTP 200|news.py, main.tsx|[Проверка](../../README.md#rss31)|test_news.py, tests/news.cjs|—|3.1|P1|
|FR-26|[L11](original-task.md#L11) Адаптация по разговорам|Наблюдаемый сигнал влияет на следующий выбор|DONE|Просьбы и темы меняют настройки следующего ответа|adaptation.py, Adaptation.tsx|Попросить отвечать короче и повторить вопрос|test_adaptation.py, tests/adaptation.cjs|—|5.1|P1|
|FR-27|[L11](original-task.md#L11) Адаптация по обратной связи|Оценка меняет приоритет|DONE|Оценка меняет приоритет темы, отмена пересчитывает веса|adaptation.py, Adaptation.tsx|Сменить оценку|test_adaptation.py, tests/adaptation.cjs|—|5.1|P1|
|FR-28|[L13](original-task.md#L13) Несогласие|Может возразить|NOT_VERIFIED|Правило и готовые возражения|context.py, providers.py|Спросить про подъём в шесть|test_demo_without_credentials, только демо|Проверить свободный ответ|4.3|P1|
|FR-29|[L13](original-task.md#L13) Честное незнание|Не придумывает неизвестное|NOT_VERIFIED|Правило и отказ гадать|context.py, providers.py|Вопрос о вчерашней еде|test_demo_without_credentials, только демо|Проверить свободный ответ|4.3|P1|
|FR-30|[L14](original-task.md#L14) Эмоциональный контекст|Реагирует на усталость по теме|DONE|Оба учитывают усталость|context.py, providers.py|Третий ход|С3, М3|—|—|P1|
|FR-31|[L14](original-task.md#L14) Не утверждает точное знание чувств|Осторожное предположение|DONE|Оба говорят «похоже»|context.py, providers.py|Проверить модальность|С3, М3|—|—|P1|
|FR-32|[L15](original-task.md#L15) Вымышленные личные истории|Фиктивные персонажи и события|DONE|Авторские анкеты и AI-маркировка|catalog.py, characters/|Сверить профили|biographies.md, С2 и М2|—|—|P1|
|FR-33|[L15](original-task.md#L15) Разделение историй и новостей|Два явных типа контента|DONE|Метки реальных новостей и вымышленных историй|news.py, main.tsx|[Проверка](../../README.md#rss31)|test_news.py, tests/news.cjs|—|3.1|P1|
|FR-34|[L16](original-task.md#L16) Объяснение настроения|Видна причина изменения|DONE|Причины в профиле|emotions.py, context.py, main.tsx|[Проверка](../emotion-system.md)|test_emotions.py, tests/emotions.cjs|—|2.3|P1|
|FR-35|[L16](original-task.md#L16) Объяснение параметров общения|Видно основание предпочтения|DONE|Причина, было и стало, эффект и границы характера|adaptation.py, Adaptation.tsx|Настройки общения → Последние изменения|test_adaptation.py, tests/explanations.cjs|—|4.4|P1|
|FR-36|[L16](original-task.md#L16) Сохранение адаптации|Предпочтение после рестарта|DONE|После перезапуска прежние значения и оценки доступны|adaptation.py, Adaptation.tsx|Перезапуск|test_adaptation.py, tests/adaptation.cjs|—|5.1|P1|
|FR-37|[L16](original-task.md#L16) Сброс адаптации|Восстановлены только предпочтения|DONE|Сброс сохраняет чат, память, уровень отношений и сюжет|adaptation.py, Adaptation.tsx|Сброс и перезапуск|test_adaptation.py, tests/adaptation.cjs, test_explanations.py|—|5.1|P1|
|FR-38|[L17](original-task.md#L17) Сбой сервиса|Старые сообщения доступны|DONE|Запись до генерации, повтор|database.py, migrations/|Оборвать соединение|test_offline_restart, Edge|—|—|P1|
|FR-39|[L18](original-task.md#L18) Черты отдельно от настроения|Разные источники|DONE|JSON и character_state|catalog.py, characters/|Изменить trust и перезапустить|test_restart_state|—|—|P1|
|FR-40|[L18](original-task.md#L18) Память событий отдельно|Независимый журнал|DONE|Журнал life_events|life.py, Life.tsx|[Проверка](../../README.md#life24)|test_life.py, tests/life.cjs|—|2.4|P1|
|FR-41|[L18](original-task.md#L18) Объяснение формирования ответа|Известны данные конкретного хода|DONE|Снимок ответа и изменения разделены. Удалённая память скрыта|explanations.py, Explanation.tsx|ⓘ после последней части ответа|test_explanations.py, test_social.py, tests/explanations.cjs|—|4.4|P1|
|FR-42|[L19](original-task.md#L19) Событие и настроение|Связь по ID с изменением|DONE|Связь источника с дельтой|emotions.py, context.py, main.tsx|[Проверка](../emotion-system.md)|test_emotions.py, tests/emotions.cjs|—|2.3|P1|
|FR-43|[L19](original-task.md#L19) Согласованность сюжетов|Нет необъяснимого отката|DONE|Обязательные предшественники и единственный финал|life.py, Life.tsx|[Проверка](../../README.md#life24)|test_life.py, tests/life.cjs|—|2.4|P1|
|FR-44|[L20](original-task.md#L20) Ограничение изменения стиля|Предел реакции на оценку|DONE|Пределы ползунков и оценок соблюдаются|adaptation.py, Adaptation.tsx|Много одинаковых оценок|test_adaptation.py, tests/adaptation.cjs|—|5.1|P1|
|FR-45|[L20](original-task.md#L20) Сохранение личности при адаптации|Не меняются базовые черты|DONE|Профиль и границы не перезаписываются при оценках|adaptation.py, Adaptation.tsx|Сверить профиль после оценок|test_adaptation.py, tests/adaptation.cjs|—|5.1|P1|
|FR-46|[L22](original-task.md#L22) Раскрытие персонажа|Доступны профили|DONE|Справа и по нажатию|frontend/src/main.tsx, style.css|Открыть профиль|Edge 390/1440|—|—|P1|
|FR-47|[L22](original-task.md#L22) Удобный чат|Отправка, перенос, черновик|DONE|Enter, Shift+Enter, sessionStorage|frontend/src/main.tsx, style.css|Сменить чат|Edge оба размера|—|—|P1|
|FR-48|[L22](original-task.md#L22) Различимость авторов|Метки и разные пузыри|DONE|Подписи, цвет и расположение|frontend/src/main.tsx, style.css|Сравнить article|JSX, CSS и Edge|—|—|P1|
|FR-49|[L22](original-task.md#L22) Различимость источников|Отдельный источник|DONE|Карточка с изданием и датой|news.py, main.tsx|[Проверка](../../README.md#rss31)|test_news.py, tests/news.cjs|—|3.1|P1|
|FR-50|[L23](original-task.md#L23) Ожидание|Индикация до ответа|DONE|role=status|frontend/src/main.tsx, style.css|Задержать ответ|Edge|—|—|P1|
|FR-51|[L23](original-task.md#L23) Ошибка|Причина и повтор|DONE|role=alert|frontend/src/main.tsx, style.css|Потерять ответ|Edge|—|—|P1|
|FR-52|[L23](original-task.md#L23) Широкий экран|Доступны три области|DONE|Список, чат, профиль|frontend/src/main.tsx, style.css|1440 px|Edge|—|—|P1|
|FR-53|[L23](original-task.md#L23) Узкий экран|Переходы между экранами|DONE|Список, чат, профиль|frontend/src/main.tsx, style.css|390 px|Edge|—|—|P1|
|FR-54|[L25](original-task.md#L25) Рассказать факт|Запись личной реплики|DONE|Вход сохранён как сообщение|database.py, migrations/|Упомянуть Луну|test_demo_without_credentials|—|—|P1|
|FR-55|[L25](original-task.md#L25) Вернуться позже|Снова открыт чат|DONE|SQLite и выбранный диалог|frontend/src/main.tsx, style.css|Обновить и перезапустить|Edge и test_restart|—|—|P1|
|FR-56|[L25](original-task.md#L25) Новая история о друге|Новый эпизод после паузы|DONE|Эпизоды с Анной, Даниэлем и Лёшей|life.py, Life.tsx|[Проверка](../../README.md#life24)|test_life.py, tests/life.cjs|—|2.4|P1|
|FR-57|[L25](original-task.md#L25) Изменить предпочтение стиля|Пользователь выбирает стиль|DONE|Длина меняется по просьбе и вручную|adaptation.py, Adaptation.tsx|Выбрать короче|test_adaptation.py, tests/adaptation.cjs|—|5.1|P1|
|FR-58|[L25](original-task.md#L25) Проверить изменение поведения|Наблюдаемо до и после|DONE|В Demo повторный рассказ о себе короче, после сброса восстановлен|adaptation.py, Adaptation.tsx|Повторить один ввод|test_adaptation.py, tests/adaptation.cjs|—|5.1|P1|
|FR-59|[L27](original-task.md#L27) Репозиторий|Воспроизводимый комплект передан|PARTIAL|Чистая копия запускается|[Запуск](../../README.md)|Запустить локально|Миграции и повторный запуск|Передать репозиторий|Сдача|P1|
|FR-60|[L27](original-task.md#L27) Скриншоты|Есть итоговые снимки|DONE|11 экранов Demo|[Отчёт](../../REPORT.md)|Открыть иллюстрации|Playwright, визуальная проверка|—|Сдача|P1|
|FR-61|[L27](original-task.md#L27) README|Воспроизводит весь маршрут|DONE|Локальный запуск и бесплатный сценарий|[README](../../README.md)|Пройти маршрут|Чистая установка Windows, FR-63|Docker отдельно не проверен|Сдача|P1|
|FR-62|[L27](original-task.md#L27) История AI|Доступные диалоги по порядку с указанием пробелов|DONE|Сообщения, ответы, пометки о недоступных частях|[Оглавление](../ai-history/README.md)|Сверить разделы|Архив и ссылки на фрагменты|Внешние ссылки ожидаются|Сдача|P1|
|FR-63|[L25](original-task.md#L25) Бесплатный маршрут (уточнение заказчика, §8)|Ключ не нужен для всей проверки|DONE|Маршрут пройден в Demo с перезапуском и архивным источником|[Сценарий](../../README.md#free-demo)|Пройти шаги с чистой БД|tests/explanations.cjs, tests/adaptation.cjs, tests/memory.cjs|—|5.1|P1|

Повторяющиеся проверки из строки 25 отражены также в FR-15–19, 22–25, 56–58. Выбор из двух собеседников — дополнительное решение проекта. Исторический аудит описывает прежнюю версию. Актуальный маршрут находится в начале README.

На этапе 5.1 прошли 147 тестов pytest, TypeScript, сборка Vite и девять сценариев Playwright в Edge. Интерфейс проверялся при 390, 768, 1024 и 1440 px. Миграция 012 проверена с новой БД и с версии 011. RSS и ссылки проверены отдельно. Docker недоступен. Имитация OpenAI проверяет интеграцию, качество свободного диалога требует отдельной оценки.

При подготовке к передаче на чистой копии прошли 148 тестов pytest и сборка frontend. Проверены создание SQLite на версии 012, остановка, повторный запуск и сохранение переписки в Demo. Docker недоступен. Новых запросов к OpenAI не выполнялось. Для FR-62 использовано уточнение работодателя о допустимости обозначенных пробелов в истории. Полного экспорта диалогов нет.
