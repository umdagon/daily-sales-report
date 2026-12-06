"""Report texts in English, Russian and Hebrew.

Templates may contain Telegram HTML tags (<b>, <i>). Values put into
templates are escaped by the caller, never here.
"""
from datetime import date

TEXTS = {
    "en": {
        "title": "📊 <b>Daily sales report</b> · {date}",
        "revenue": "Revenue",
        "orders": "Orders",
        "aov": "Avg order",
        "vs_week": "vs same day last week",
        "no_history": "not enough history to compare yet",
        "units": "Units sold: {units}",
        "discounted": "Sold with a discount: {share} of revenue",
        "top": "🏆 <b>Top products</b>",
        "no_sales": "No sales recorded",
        "highlights": "🔥 <b>Highlights</b>",
        "attention": "⚠️ <b>Needs attention</b>",
        "all_good": "✅ No anomalies detected",
        "data_check": "🧾 <b>Data check</b>",
        "weekly": "📅 <b>Week {start} – {end}</b>",
        "vs_prev_week": "vs previous week",
        "best_category": "Best category: {cat} ({value})",
        "growing": "Growing: {cat} {change}",
        "declining": "Declining: {cat} {change}",
        "demo": "<i>Demo · synthetic data</i>",
        "a_revenue_drop": "Revenue is down {pct} vs the same day last week",
        "a_orders_drop": "Orders are down {pct} vs the same day last week",
        "a_category_drop": "{cat}: {value} vs usual {usual} ({change}). Check stock, prices or product pages",
        "a_no_orders": "No orders at all on this day. Check the website and checkout",
        "a_no_orders_streak": "No orders for {days} days in a row. Check the website, checkout and whether the order sheet is still updated",
        "h_revenue_up": "Revenue is up {pct} vs the same day last week",
        "h_best_weekday": "Best {weekday} in {weeks} weeks",
        "h_product_up": "{product}: {value} vs usual {usual} ({change})",
        "d_skipped": "Rows skipped: {n} (missing or invalid date/revenue), so the numbers above may be too low",
        "d_duplicates": "Duplicate rows removed: {n}",
        "d_stale": "Last order in the data: {date}. Is the order sheet still being updated?",
        "e_header": "⚠️ <b>Daily sales report for {date} could not be built</b>",
        "e_hint": "Fix the data source and re-run the workflow from the Actions tab.",
        "e_missing_columns": "Missing columns in the order sheet: {cols}",
        "e_duplicate_columns": "The order sheet has the same column twice: {cols}",
        "e_empty": "The order sheet has no valid rows",
        "e_before_start": "The data starts on {start}, after the report date",
        "e_source_unreachable": "The order sheet could not be downloaded ({reason})",
        "e_source_too_large": "The order sheet is larger than {mb} MB",
        "e_source_scheme": "DATA_SOURCE must be an https:// link or a local file path",
        "e_source_not_found": "The order file was not found",
        "e_unreadable": "The order sheet could not be read as CSV",
        "e_not_csv": "The link returned a web page, not CSV. Is the sheet published as CSV?",
        "e_config": "Configuration error: {reason}",
        "e_internal": "Internal error. Details are in the GitHub Actions log",
        "chart_title": "Revenue, last 30 days",
        "chart_daily": "Daily revenue",
        "chart_avg": "7-day average",
        "chart_today": "Report day",
        "chart_last_week": "Same day last week",
    },
    "ru": {
        "title": "📊 <b>Продажи за день</b> · {date}",
        "revenue": "Выручка",
        "orders": "Заказы",
        "aov": "Средний чек",
        "vs_week": "к тому же дню прошлой недели",
        "no_history": "пока мало истории для сравнения",
        "units": "Продано единиц: {units}",
        "discounted": "Продано со скидкой: {share} выручки",
        "top": "🏆 <b>Топ товаров</b>",
        "no_sales": "Продаж нет",
        "highlights": "🔥 <b>Хорошие новости</b>",
        "attention": "⚠️ <b>Требует внимания</b>",
        "all_good": "✅ Аномалий не найдено",
        "data_check": "🧾 <b>Проверка данных</b>",
        "weekly": "📅 <b>Неделя {start} – {end}</b>",
        "vs_prev_week": "к прошлой неделе",
        "best_category": "Лучшая категория: {cat} ({value})",
        "growing": "Растёт: {cat} {change}",
        "declining": "Падает: {cat} {change}",
        "demo": "<i>Демо · синтетические данные</i>",
        "a_revenue_drop": "Выручка упала на {pct} к тому же дню прошлой недели",
        "a_orders_drop": "Заказов меньше на {pct} к тому же дню прошлой недели",
        "a_category_drop": "{cat}: {value} при обычных {usual} ({change}). Проверьте остатки, цены и страницы товаров",
        "a_no_orders": "За день не было ни одного заказа. Проверьте сайт и оформление заказа",
        "a_no_orders_streak": "Нет заказов {days} дн. подряд. Проверьте сайт, оформление заказа и обновляется ли таблица заказов",
        "h_revenue_up": "Выручка выросла на {pct} к тому же дню прошлой недели",
        "h_best_weekday": "{best} {weekday} за {weeks}",
        "h_product_up": "{product}: {value} при обычных {usual} ({change})",
        "d_skipped": "Пропущено строк: {n} (нет или неверная дата/выручка), цифры выше могут быть занижены",
        "d_duplicates": "Удалено дублей: {n}",
        "d_stale": "Последний заказ в данных: {date}. Таблица заказов ещё обновляется?",
        "e_header": "⚠️ <b>Отчёт о продажах за {date} не собран</b>",
        "e_hint": "Исправьте источник данных и перезапустите workflow во вкладке Actions.",
        "e_missing_columns": "В таблице заказов нет колонок: {cols}",
        "e_duplicate_columns": "В таблице заказов колонка повторяется: {cols}",
        "e_empty": "В таблице заказов нет корректных строк",
        "e_before_start": "Данные начинаются {start}, позже даты отчёта",
        "e_source_unreachable": "Не удалось скачать таблицу заказов ({reason})",
        "e_source_too_large": "Таблица заказов больше {mb} МБ",
        "e_source_scheme": "DATA_SOURCE должен быть ссылкой https:// или путём к локальному файлу",
        "e_source_not_found": "Файл заказов не найден",
        "e_unreadable": "Таблицу заказов не удалось прочитать как CSV",
        "e_not_csv": "По ссылке открылась веб-страница, а не CSV. Таблица опубликована как CSV?",
        "e_config": "Ошибка настройки: {reason}",
        "e_internal": "Внутренняя ошибка. Подробности в логе GitHub Actions",
        "chart_title": "Выручка за 30 дней",
        "chart_daily": "Выручка за день",
        "chart_avg": "Среднее за 7 дней",
        "chart_today": "День отчёта",
        "chart_last_week": "Неделю назад",
    },
    "he": {
        "title": "📊 <b>דוח מכירות יומי</b> · {date}",
        "revenue": "הכנסות",
        "orders": "הזמנות",
        "aov": "סל ממוצע",
        "vs_week": "לעומת אותו יום בשבוע שעבר",
        "no_history": "אין עדיין מספיק היסטוריה להשוואה",
        "units": "יחידות שנמכרו: {units}",
        "discounted": "נמכר בהנחה: {share} מההכנסות",
        "top": "🏆 <b>המוצרים המובילים</b>",
        "no_sales": "לא נרשמו מכירות",
        "highlights": "🔥 <b>נקודות חיוביות</b>",
        "attention": "⚠️ <b>דורש תשומת לב</b>",
        "all_good": "✅ לא נמצאו חריגות",
        "data_check": "🧾 <b>בדיקת נתונים</b>",
        "weekly": "📅 <b>שבוע {start} – {end}</b>",
        "vs_prev_week": "לעומת השבוע הקודם",
        "best_category": "הקטגוריה המובילה: {cat} ({value})",
        "growing": "בעלייה: {cat} {change}",
        "declining": "בירידה: {cat} {change}",
        "demo": "<i>הדגמה · נתונים סינתטיים</i>",
        "a_revenue_drop": "ההכנסות ירדו ב-{pct} לעומת אותו יום בשבוע שעבר",
        "a_orders_drop": "מספר ההזמנות ירד ב-{pct} לעומת אותו יום בשבוע שעבר",
        "a_category_drop": "{cat}: {value} לעומת {usual} בדרך כלל ({change}). בדקו מלאי, מחירים ודפי מוצר",
        "a_no_orders": "לא התקבלה אף הזמנה ביום זה. בדקו את האתר ואת תהליך התשלום",
        "a_no_orders_streak": "ימים ברצף ללא הזמנות: {days}. בדקו את האתר, את תהליך התשלום ואם גיליון ההזמנות מתעדכן",
        "h_revenue_up": "ההכנסות עלו ב-{pct} לעומת אותו יום בשבוע שעבר",
        "h_best_weekday": "{weekday} הטוב ביותר ב-{weeks} השבועות האחרונים",
        "h_product_up": "{product}: {value} לעומת {usual} בדרך כלל ({change})",
        "d_skipped": "שורות שדולגו: {n} (תאריך או הכנסה חסרים או שגויים), ייתכן שהמספרים למעלה נמוכים מדי",
        "d_duplicates": "שורות כפולות שהוסרו: {n}",
        "d_stale": "ההזמנה האחרונה בנתונים: {date}. האם גיליון ההזמנות עדיין מתעדכן?",
        "e_header": "⚠️ <b>לא ניתן היה להפיק את דוח המכירות ל-{date}</b>",
        "e_hint": "תקנו את מקור הנתונים והריצו שוב את ה-workflow מלשונית Actions.",
        "e_missing_columns": "חסרות עמודות בגיליון ההזמנות: {cols}",
        "e_duplicate_columns": "עמודה מופיעה פעמיים בגיליון ההזמנות: {cols}",
        "e_empty": "אין שורות תקינות בגיליון ההזמנות",
        "e_before_start": "הנתונים מתחילים ב-{start}, אחרי תאריך הדוח",
        "e_source_unreachable": "לא ניתן היה להוריד את גיליון ההזמנות ({reason})",
        "e_source_too_large": "גיליון ההזמנות גדול מ-{mb} MB",
        "e_source_scheme": "DATA_SOURCE חייב להיות קישור https:// או נתיב לקובץ מקומי",
        "e_source_not_found": "קובץ ההזמנות לא נמצא",
        "e_unreadable": "לא ניתן היה לקרוא את גיליון ההזמנות כ-CSV",
        "e_not_csv": "הקישור החזיר דף אינטרנט ולא CSV. האם הגיליון פורסם כ-CSV?",
        "e_config": "שגיאת הגדרות: {reason}",
        "e_internal": "שגיאה פנימית. הפרטים ביומן של GitHub Actions",
        "chart_title": "הכנסות בחודש האחרון",
        "chart_daily": "הכנסה יומית",
        "chart_avg": "ממוצע שבועי",
        "chart_today": "יום הדוח",
        "chart_last_week": "לפני שבוע",
    },
}

WEEKDAY_NAMES = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "ru": ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"],
    "he": ["יום שני", "יום שלישי", "יום רביעי", "יום חמישי", "יום שישי", "יום שבת", "יום ראשון"],
}
WEEKDAY_SHORT = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "ru": ["пн", "вт", "ср", "чт", "пт", "сб", "вс"],
    "he": ["יום ב׳", "יום ג׳", "יום ד׳", "יום ה׳", "יום ו׳", "שבת", "יום א׳"],
}
MONTH_SHORT = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "ru": ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"],
}
# Grammatical gender of Russian weekday names: "Лучший вторник", "Лучшая пятница", "Лучшее воскресенье"
_RU_BEST = ["Лучший", "Лучший", "Лучшая", "Лучший", "Лучшая", "Лучшая", "Лучшее"]


def t(lang: str, key: str, **params) -> str:
    template = TEXTS[lang].get(key) or TEXTS["en"][key]
    return template.format(**params)


def ru_weeks(n: int) -> str:
    """'1 неделю', '3 недели', '5 недель' (accusative after 'за')."""
    if n % 10 == 1 and n % 100 != 11:
        word = "неделю"
    elif n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        word = "недели"
    else:
        word = "недель"
    return f"{n} {word}"


def best_weekday(lang: str, weekday: int, weeks: int) -> str:
    if lang == "ru":
        return t(lang, "h_best_weekday", best=_RU_BEST[weekday],
                 weekday=WEEKDAY_NAMES["ru"][weekday], weeks=ru_weeks(weeks))
    return t(lang, "h_best_weekday", weekday=WEEKDAY_NAMES[lang][weekday], weeks=weeks)


def date_long(lang: str, d: date) -> str:
    if lang == "he":
        return f"{WEEKDAY_SHORT['he'][d.weekday()]}, {d:%d.%m.%Y}"
    return f"{WEEKDAY_SHORT[lang][d.weekday()]}, {d.day:02d} {MONTH_SHORT[lang][d.month - 1]} {d.year}"


def date_short(lang: str, d: date) -> str:
    if lang == "he":
        return f"{d:%d.%m}"
    return f"{d.day:02d} {MONTH_SHORT[lang][d.month - 1]}"

