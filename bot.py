from __future__ import annotations

import html
import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import telebot
from telebot.apihelper import ApiTelegramException
from telebot.types import CallbackQuery, Message

from app.config import load_config
from app.database import Database
from app.keyboards import (
    build_admin_panel,
    build_help_panel,
    build_home_panel,
    build_main_menu,
    build_payment_keyboard,
    build_purchase_queue,
    build_report_panel,
    build_request_detail_panel,
    build_request_filters,
    build_request_actions,
    build_special_payment_keyboard,
    build_result_keyboard,
    build_special_collection_actions,
    build_special_collections_browser,
    build_user_management_actions,
    build_user_panel,
    build_users_browser,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

config = load_config()
db = Database(config.db_path, config.monthly_fee, config.timezone)
bot = telebot.TeleBot(config.bot_token, parse_mode="HTML")
sessions: dict[int, dict[str, Any]] = {}

INACTIVE_TEXT = "Siz hozir aktiv xodimlar ro'yxatida emassiz. Admin bilan bog'laning."
INVALID_ARGUMENT = object()


def format_money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " so'm"


def parse_amount(raw_value: str) -> int | None:
    cleaned = raw_value.replace(" ", "").replace(",", "")
    if not cleaned.isdigit():
        return None

    amount = int(cleaned)
    return amount if amount > 0 else None


def safe(value: Any) -> str:
    return html.escape(str(value or "-"))


def humanize_timestamp(value: str | None) -> str:
    if not value:
        return "-"
    return safe(value.replace("T", " "))


def period_label(period: str) -> str:
    year, month = period.split("-")
    return f"{month}-oy / {year}"


def parse_period(raw_value: str) -> str | None:
    try:
        datetime.strptime(raw_value, "%Y-%m")
        return raw_value
    except ValueError:
        return None


def parse_due_date(raw_value: str) -> str | None:
    try:
        return datetime.strptime(raw_value.strip(), "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def command_parts(message: Message, maxsplit: int = 1) -> list[str]:
    return (message.text or "").split(maxsplit=maxsplit)


def parse_optional_period_argument(message: Message, format_hint: str) -> str | None | object:
    parts = command_parts(message, maxsplit=1)
    if len(parts) == 1:
        return None
    period = parse_period(parts[1].strip())
    if not period:
        bot.reply_to(message, format_hint)
        return INVALID_ARGUMENT
    return period


def parse_optional_limit_argument(
    message: Message,
    format_hint: str,
    default: int = 15,
    min_value: int = 1,
    max_value: int = 50,
) -> int | object:
    parts = command_parts(message, maxsplit=1)
    if len(parts) == 1:
        return default
    if not parts[1].strip().isdigit():
        bot.reply_to(message, format_hint)
        return INVALID_ARGUMENT
    value = int(parts[1].strip())
    return max(min_value, min(value, max_value))


def parse_required_int_argument(message: Message, format_hint: str, index: int = 1) -> int | object:
    parts = command_parts(message, maxsplit=index)
    if len(parts) <= index or not parts[index].strip().isdigit():
        bot.reply_to(message, format_hint)
        return INVALID_ARGUMENT
    return int(parts[index].strip())


def parse_required_text_argument(message: Message, format_hint: str) -> str | object:
    parts = command_parts(message, maxsplit=1)
    if len(parts) != 2 or not parts[1].strip():
        bot.reply_to(message, format_hint)
        return INVALID_ARGUMENT
    return parts[1].strip()


def reply_with_period_render(message: Message, renderer, format_hint: str) -> bool:
    period = parse_optional_period_argument(message, format_hint)
    if period is INVALID_ARGUMENT:
        return False
    bot.reply_to(message, renderer(period))
    return True


def previous_period(period: str | None = None) -> str:
    base = datetime.strptime(period or db.current_period(), "%Y-%m")
    year = base.year
    month = base.month - 1
    if month == 0:
        year -= 1
        month = 12
    return f"{year:04d}-{month:02d}"


def period_from_key(period_key: str) -> str:
    return db.current_period() if period_key == "cur" else previous_period()


def normalize_request_status(raw_value: str) -> str | None:
    value = raw_value.lower().strip()
    if value in {"all", "hammasi"}:
        return None
    if value in {"overdue", "muddati_otgan", "muddati-o'tgan"}:
        return "overdue"
    if value in {"pending", "approved", "rejected", "completed", "cancelled"}:
        return value
    return "invalid"


def normalize_priority(raw_value: str) -> str | None:
    value = raw_value.lower().strip()
    mapping = {
        "1": "low",
        "past": "low",
        "low": "low",
        "2": "medium",
        "orta": "medium",
        "o'rta": "medium",
        "medium": "medium",
        "3": "high",
        "yuqori": "high",
        "high": "high",
    }
    return mapping.get(value)


def request_status_label(status: str) -> str:
    mapping = {
        "pending": "Kutilmoqda",
        "approved": "Tasdiqlangan",
        "rejected": "Rad etilgan",
        "completed": "Bajarilgan",
        "cancelled": "Bekor qilingan",
    }
    return mapping.get(status, status)


def priority_label(priority: str | None) -> str:
    mapping = {
        "high": "Yuqori",
        "medium": "O'rta",
        "low": "Past",
    }
    return mapping.get(priority or "medium", "O'rta")


def today_date() -> str:
    return datetime.now(ZoneInfo(config.timezone)).strftime("%Y-%m-%d")


def is_request_overdue(request_row: Any) -> bool:
    needed_by = request_row["needed_by"] if "needed_by" in request_row.keys() else None
    if not needed_by:
        return False
    return request_row["status"] in {"pending", "approved"} and needed_by < today_date()


def request_age_days(request_row: Any) -> int:
    created_at = request_row["created_at"]
    created_date = datetime.fromisoformat(created_at).date()
    current_date = datetime.now(ZoneInfo(config.timezone)).date()
    return max(0, (current_date - created_date).days)


def low_balance_warning() -> str:
    threshold = db.get_low_balance_threshold()
    balance = db.get_balance()
    if threshold > 0 and balance <= threshold:
        return (
            f"\nPast balans ogohlantirishi: <b>{format_money(balance)}</b> "
            f"(threshold: {format_money(threshold)})"
        )
    return ""


def purchase_flag_reasons(purchase_row: Any) -> list[str]:
    reasons: list[str] = []
    threshold = db.get_large_purchase_threshold()
    if threshold > 0 and purchase_row["amount"] >= threshold:
        reasons.append(f"Katta summa ({format_money(threshold)}+)")
    if not purchase_row["request_id"]:
        reasons.append("So'rovga bog'lanmagan")
    if not purchase_row["receipt_ref"]:
        reasons.append("Receipt yo'q")
    return reasons


def audit_actor_label(row: Any) -> str:
    if not row["actor_name"]:
        return "System"
    username = row["actor_username"] if row["actor_username"] else ""
    actor_name = safe(row["actor_name"])
    actor_username = safe(username)
    return f"{actor_name} (@{actor_username})" if actor_username else actor_name


def payment_status_label(status: str | None) -> str:
    if status == "paid":
        return "Tolangan"
    if status == "pending":
        return "Tolov kutilmoqda"
    return "-"


def entry_type_label(entry_type: str) -> tuple[str, str]:
    mapping = {
        "contribution": ("+", "Yig'im"),
        "income": ("+", "Kirim"),
        "purchase": ("-", "Xarid"),
    }
    return mapping.get(entry_type, ("", entry_type))


def user_display_name(row: Any) -> str:
    username = row["username"] if row["username"] else ""
    full_name = safe(row["full_name"])
    username = safe(username)
    return f"{full_name} (@{username})" if username != "-" and username else full_name


def get_role_hint(telegram_id: int) -> str | None:
    return "admin" if telegram_id in config.admin_ids else None


def ensure_member_from_user(telegram_user: Any):
    full_name = " ".join(part for part in [telegram_user.first_name, telegram_user.last_name] if part).strip()
    member = db.upsert_user(
        tg_id=telegram_user.id,
        full_name=full_name or str(telegram_user.id),
        username=telegram_user.username,
        role_hint=get_role_hint(telegram_user.id),
    )
    db.ensure_monthly_contributions()
    db.ensure_special_collection_targets()
    return member


def ensure_member(message: Message):
    return ensure_member_from_user(message.from_user)


def is_admin(member: Any) -> bool:
    return member["role"] == "admin" or member["tg_id"] in config.admin_ids


def is_active_member(member: Any) -> bool:
    return bool(member["is_active"])


def cancel_session(chat_id: int) -> None:
    sessions.pop(chat_id, None)


def require_admin(message: Message):
    member = ensure_member(message)
    if not is_admin(member):
        bot.reply_to(message, "Bu bo'lim faqat adminlar uchun.")
        return None
    return member


def require_active_member(message: Message):
    member = ensure_member(message)
    if not is_active_member(member) and not is_admin(member):
        bot.reply_to(message, INACTIVE_TEXT)
        return None
    return member


def send_or_edit_message(
    chat_id: int,
    text: str,
    reply_markup=None,
    message_id: int | None = None,
) -> None:
    if message_id is None:
        bot.send_message(chat_id, text, reply_markup=reply_markup)
        return

    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=reply_markup)
    except ApiTelegramException:
        bot.send_message(chat_id, text, reply_markup=reply_markup)


def render_dashboard_text(member: Any) -> str:
    contribution = db.get_user_contribution(member["id"])
    balance = db.get_balance()
    requests = db.list_requests(user_id=member["id"], limit=100)
    specials = db.list_special_collections_for_user(member["id"], status="active", limit=20)
    open_requests = sum(1 for item in requests if item["status"] in {"pending", "approved"})
    approved_requests = sum(1 for item in requests if item["status"] == "approved")
    overdue_requests = sum(1 for item in requests if is_request_overdue(item))
    pending_specials = sum(1 for item in specials if item["user_status"] == "pending")
    contribution_status = payment_status_label(contribution["status"]) if contribution else "-"
    contribution_amount = format_money(contribution["amount"]) if contribution else format_money(db.get_monthly_fee())
    return (
        "<b>User dashboard</b>\n"
        f"Xodim: <b>{user_display_name(member)}</b>\n"
        f"Joriy oy status: <b>{contribution_status}</b>\n"
        f"Oylik yig'im: <b>{contribution_amount}</b>\n"
        f"Ochiq so'rovlar: <b>{open_requests}</b>\n"
        f"Tasdiqlangan so'rovlar: <b>{approved_requests}</b>\n"
        f"Muddati o'tgan so'rovlar: <b>{overdue_requests}</b>\n"
        f"Pending maxsus yig'imlar: <b>{pending_specials}</b>\n"
        f"Jamoa balansi: <b>{format_money(balance)}</b>"
        f"{low_balance_warning()}"
    )


def render_admin_dashboard_text(member: Any) -> str:
    report = db.get_monthly_report()
    active_specials = db.list_special_collections(status="active", limit=20)
    pending_users = db.list_pending_users_with_status(report["period"])
    purchase_queue = db.list_purchase_queue(limit=50)
    overdue_requests = db.list_overdue_requests(limit=50)
    threshold = db.get_low_balance_threshold()
    flagged_count = len(db.list_flagged_purchases(period=report["period"], limit=100))
    return (
        "<b>Admin panel</b>\n"
        f"Admin: <b>{user_display_name(member)}</b>\n"
        f"Joriy oy: <b>{period_label(report['period'])}</b>\n"
        f"Aktiv xodimlar: <b>{report['total_users']}</b>\n"
        f"Tolaganlar: <b>{report['paid_count']}</b> | Tolamaganlar: <b>{report['pending_count']}</b>\n"
        f"Qolgan yig'im: <b>{format_money(report['pending_amount'])}</b>\n"
        f"Jamoa balansi: <b>{format_money(report['balance'])}</b>\n"
        f"Low balance threshold: <b>{format_money(threshold)}</b>\n"
        f"Shubhali xaridlar: <b>{flagged_count}</b>\n"
        f"Sotib olish navbati: <b>{len(purchase_queue)}</b>\n"
        f"Muddati o'tgan so'rovlar: <b>{len(overdue_requests)}</b>\n"
        f"Aktiv maxsus yig'imlar: <b>{len(active_specials)}</b>\n"
        f"Pending xodimlar soni: <b>{len(pending_users)}</b>"
        f"{low_balance_warning()}"
    )


def render_help_center_text(member: Any) -> str:
    lines = [
        "<b>Yordam markazi</b>",
        "User va admin bo'limlari uchun alohida help sahifalar bor.",
        "Slash komandalarni yozmasdan inline panel orqali ham ishlatishingiz mumkin.",
        "So'rov -> Tasdiqlash -> Sotib olish navbati -> Xarid oqimi endi alohida ko'rsatiladi.",
        "Kerakli bo'limni pastdagi tugmalar orqali tanlang.",
    ]
    if is_admin(member):
        lines.append("Admin bo'lsangiz, `Admin help` va `Admin panel` orqali boshqarasiz.")
    return "\n".join(lines)


def render_user_help_text() -> str:
    return "\n".join(
        [
            "<b>User help</b>",
            "1. `Holatim` bilan joriy oy to'lov holatini ko'rasiz.",
            "2. `Balans` umumiy fond qoldig'ini ko'rsatadi.",
            "3. `So'rov yuborish` oqimida nom, summa, kategoriya, muhimlik va izoh yuborasiz.",
            "4. Endi so'rov uchun kerak bo'ladigan sanani ham kiritasiz.",
            "5. `So'rovlarim` bo'limida pending, approved, completed va cancelled holatlar ko'rinadi.",
            "6. Pending so'rovni `/cancelrequest <id>` bilan bekor qila olasiz.",
            "7. Approved bo'lgach admin uni sotib olish navbatidan xarid qiladi.",
            "8. `Ochiq hisobot` orqali receipt coverage va shubhali xaridlar sonini ko'rasiz.",
            "9. `/purchase`, `/incomeview`, `/requestview` bilan aniq kartani ochib ko'rasiz.",
            "10. `/findpurchase` va `/findrequest` qidiruvni tezlashtiradi.",
            "11. `Maxsus yig'imlar` tugmasida tug'ilgan kun yoki boshqa alohida yig'imlar chiqadi.",
            "",
            "<b>Asosiy komandalar</b>",
            "/status, /balance, /request, /requestview, /myrequests, /mypayments, /history, /purchase, /findpurchase, /findrequest, /purchases, /transactions, /incomes, /incomeview, /categories, /trend, /transparency, /coverage, /specials, /cancelrequest, /cancel",
        ]
    )


def render_admin_help_text() -> str:
    return "\n".join(
        [
            "<b>Admin help</b>",
            "1. `Yig'im yuborish` pending xodimlarga eslatma yuboradi.",
            "2. `To'lov board` orqali oylik to'lovlar bir bosishda tasdiqlanadi.",
            "3. `So'rovlar` bo'limida requestni approve/reject qilasiz.",
            "4. Approved requestlar `Sotib olish navbati` ga tushadi va u yerdan actual xarid boshlanadi.",
            "5. `Muddati o'tgan so'rovlar` va `queue` bo'yicha tez ko'rish qo'shildi.",
            "6. `Hisobotlar`, `Xodimlar` va `Maxsus yig'imlar` inline panel orqali boshqariladi.",
            "7. `Fee sozlash`, `Rol`, `Aktiv/Inactive`, `Unpay` xodim kartasi ichida ishlaydi.",
            "8. `Kirim` va `Xarid` flowlarida receipt/link yozish mumkin.",
            "9. Low balance threshold `/setlowbalance` bilan sozlanadi.",
            "10. Audit log, shubhali xaridlar va receipt nazorati alohida report bo'ldi.",
            "11. Vendor, requester, aging va unlinked reportlar qo'shildi.",
            "",
            "<b>Admin komandalar</b>",
            "/collect, /pay, /unpay, /queue, /overdue, /setlowbalance, /setflaglimit, /audit, /flags, /needsreceipt, /vendors, /requesters, /aging, /unlinked, /reopenrequest, /specialcreate, /specialpay, /specialreport, /specialclose, /income, /expense, /announce, /users, /user, /pending, /requests, /report, /transparency, /coverage, /setfee, /setuserfee, /activate, /deactivate, /setrole",
        ]
    )


def render_reports_panel_text() -> str:
    current = db.current_period()
    prev = previous_period(current)
    return (
        "<b>Hisobotlar paneli</b>\n"
        f"Shu oy: <b>{period_label(current)}</b>\n"
        f"Oldingi oy: <b>{period_label(prev)}</b>\n"
        "Pastdagi tugmalar orqali hisobot, coverage, vendor, requester, unlinked va audit reportlarni ko'ring."
    )


def render_requests_panel_text() -> str:
    counts = {
        "pending": len(db.list_requests(status="pending", limit=100)),
        "approved": len(db.list_requests(status="approved", limit=100)),
        "rejected": len(db.list_requests(status="rejected", limit=100)),
        "completed": len(db.list_requests(status="completed", limit=100)),
        "cancelled": len(db.list_requests(status="cancelled", limit=100)),
    }
    return (
        "<b>So'rovlar paneli</b>\n"
        f"Pending: <b>{counts['pending']}</b>\n"
        f"Approved: <b>{counts['approved']}</b>\n"
        f"Rejected: <b>{counts['rejected']}</b>\n"
        f"Completed: <b>{counts['completed']}</b>\n"
        f"Cancelled: <b>{counts['cancelled']}</b>\n"
        f"Sotib olish navbati: <b>{len(db.list_purchase_queue(limit=100))}</b>\n"
        f"Muddati o'tganlar: <b>{len(db.list_overdue_requests(limit=100))}</b>\n"
        "Filtrni tanlang yoki approved requestni xarid navbatiga yuboring."
    )


def render_purchase_hub_text() -> str:
    queue = db.list_purchase_queue(limit=10)
    flagged_count = len(db.list_flagged_purchases(period=db.current_period(), limit=100))
    lines = [
        "<b>Sotib olish markazi</b>",
        f"Joriy balans: <b>{format_money(db.get_balance())}</b>",
        f"Tasdiqlangan va kutayotgan so'rovlar: <b>{len(db.list_purchase_queue(limit=100))}</b>",
        f"Muddati o'tgan requestlar: <b>{len(db.list_overdue_requests(limit=100))}</b>",
        f"Shubhali xaridlar (shu oy): <b>{flagged_count}</b>",
    ]
    warning = low_balance_warning()
    if warning:
        lines.append(warning.strip())
    if not queue:
        lines.append("Hozircha approved so'rov yo'q. Pastdagi tugma bilan manual xarid qo'shishingiz mumkin.")
        return "\n".join(lines)

    lines.append("Tavsiya: avval approved so'rovdan kirib actual xaridni yozing.")
    for item in queue[:5]:
        due_line = f" | muddat: <b>{safe(item['needed_by'])}</b>" if item["needed_by"] else ""
        overdue_line = " | <b>OVERDUE</b>" if is_request_overdue(item) else ""
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b>\n"
            f"Muhimlik: <b>{priority_label(item['priority'])}</b> | "
            f"Taxminiy summa: <b>{format_money(item['estimated_amount'])}</b>{due_line}{overdue_line}"
        )
    return "\n\n".join(lines)


def render_users_browser_text() -> str:
    users = db.list_users_with_current_status()
    active_count = sum(1 for user in users if user["is_active"])
    admin_count = sum(1 for user in users if user["role"] == "admin")
    return (
        "<b>Xodimlar paneli</b>\n"
        f"Jami userlar: <b>{len(users)}</b>\n"
        f"Aktivlar: <b>{active_count}</b>\n"
        f"Adminlar: <b>{admin_count}</b>\n"
        "Pastdan userni tanlab batafsil boshqaring."
    )


def render_specials_browser_text(member: Any) -> str:
    if is_admin(member):
        collections = db.list_special_collections(status="active", limit=20)
        return (
            "<b>Maxsus yig'imlar paneli</b>\n"
            f"Aktiv yig'imlar: <b>{len(collections)}</b>\n"
            "Pastdan yig'imni tanlab report, to'lov yoki yopish amallarini bajaring."
        )

    collections = db.list_special_collections_for_user(member["id"], status="active", limit=20)
    pending_count = sum(1 for item in collections if item["user_status"] == "pending")
    return (
        "<b>Maxsus yig'imlar</b>\n"
        f"Aktiv yig'imlar: <b>{len(collections)}</b>\n"
        f"Pending yig'imlar: <b>{pending_count}</b>\n"
        "Pastdan maxsus yig'imni tanlab batafsil ko'ring."
    )


def render_special_collection_detail_text(member: Any, collection_id: int) -> str:
    collection = db.get_special_collection(collection_id)
    if not collection:
        return "Bunday maxsus yig'im topilmadi."

    if is_admin(member):
        return render_special_report_text(collection_id)

    payment = db.get_special_collection_payment(collection_id, member["id"])
    if not payment:
        return "Bu maxsus yig'im sizga tegishli emas."

    deadline_line = f"\nMuddat: <b>{safe(collection['deadline'])}</b>" if collection["deadline"] else ""
    return (
        "<b>Maxsus yig'im tafsiloti</b>\n"
        f"ID: <code>{collection['id']}</code>\n"
        f"Nomi: <b>{safe(collection['title'])}</b>{deadline_line}\n"
        f"Holat: <b>{safe(collection['status'])}</b>\n"
        f"Siz uchun summa: <b>{format_money(payment['amount'])}</b>\n"
        f"Sizning statusingiz: <b>{payment_status_label(payment['status'])}</b>\n"
        f"Tolangan vaqt: <b>{humanize_timestamp(payment['paid_at'])}</b>\n"
        f"Izoh: {safe(collection['description'])}"
    )


def render_balance_text() -> str:
    report = db.get_monthly_report()
    return (
        f"<b>Jamoa balansi</b>\n"
        f"Joriy oy: <b>{period_label(report['period'])}</b>\n"
        f"Kutilgan yig'im: <b>{format_money(report['expected_amount'])}</b>\n"
        f"Yig'ilgan summa: <b>{format_money(report['paid_amount'])}</b>\n"
        f"Qolgan yig'im: <b>{format_money(report['pending_amount'])}</b>\n"
        f"Shu oy qo'shimcha kirim: <b>{format_money(report['manual_income_month'])}</b>\n"
        f"Shu oy xarajat: <b>{format_money(report['purchase_month'])}</b>\n"
        f"Umumiy qo'shimcha kirim: <b>{format_money(report['manual_income_total'])}</b>\n"
        f"Umumiy xarajat: <b>{format_money(report['purchase_total'])}</b>\n"
        f"Umumiy balans: <b>{format_money(report['balance'])}</b>"
        f"{low_balance_warning()}"
    )


def render_status_text(member: Any) -> str:
    contribution = db.get_user_contribution(member["id"])
    if not contribution:
        return INACTIVE_TEXT

    history = db.list_user_contributions(member["id"], limit=12)
    paid_months = sum(1 for item in history if item["status"] == "paid")
    balance = db.get_balance()
    return (
        f"<b>Sizning holatingiz</b>\n"
        f"Xodim: <b>{user_display_name(member)}</b>\n"
        f"Oy: <b>{period_label(contribution['period'])}</b>\n"
        f"Oylik yig'im: <b>{format_money(contribution['amount'])}</b>\n"
        f"Status: <b>{payment_status_label(contribution['status'])}</b>\n"
        f"Tolangan vaqt: <b>{humanize_timestamp(contribution['paid_at'])}</b>\n"
        f"Jami to'langan oylar: <b>{paid_months}</b>\n"
        f"Jamoa balansidagi qolgan pul: <b>{format_money(balance)}</b>"
    )


def render_purchases_text(period: str | None = None) -> str:
    purchases = db.list_recent_purchases(period=period)
    if not purchases:
        return "<b>Oxirgi xaridlar</b>\nHali xarid kiritilmagan."

    lines = ["<b>Oxirgi xaridlar</b>"]
    if period:
        lines = [f"<b>Oxirgi xaridlar</b>\nOy: <b>{period_label(period)}</b>"]
    for item in purchases:
        category_line = f"\nKategoriya: {safe(item['category'])}" if item["category"] else ""
        vendor_line = f"\nDo'kon/Vendor: {safe(item['vendor'])}" if item["vendor"] else ""
        receipt_line = f"\nReceipt/Chek: {safe(item['receipt_ref'])}" if item["receipt_ref"] else "\nReceipt/Chek: <b>yo'q</b>"
        request_line = ""
        if item["request_id"]:
            request_line = f"\nBog'langan so'rov: #{item['request_id']} {safe(item['request_title'])}"
            if item["request_estimated_amount"] is not None:
                diff = item["amount"] - item["request_estimated_amount"]
                sign = "+" if diff > 0 else "-" if diff < 0 else ""
                request_line += (
                    f"\nTaxminiy: {format_money(item['request_estimated_amount'])} | "
                    f"Farq: {sign}{format_money(abs(diff)) if diff != 0 else format_money(0)}"
                )
        flags = purchase_flag_reasons(item)
        flag_line = f"\nFlag: <b>{safe(', '.join(flags))}</b>" if flags else ""
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b> - {format_money(item['amount'])}"
            f"{category_line}{vendor_line}{receipt_line}{request_line}{flag_line}\n"
            f"Izoh: {safe(item['description'])}\n"
            f"Sana: {humanize_timestamp(item['purchased_at'])}"
        )
    return "\n\n".join(lines)


def render_overdue_text(member: Any | None = None) -> str:
    user_id = member["id"] if member and not is_admin(member) else None
    overdue = db.list_overdue_requests(limit=20, user_id=user_id)
    title = "<b>Muddati o'tgan so'rovlar</b>"
    if member and not is_admin(member):
        title = "<b>Mening muddati o'tgan so'rovlarim</b>"
    if not overdue:
        return title + "\nHozircha muddati o'tgan so'rov yo'q."

    lines = [title]
    for item in overdue:
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b>\n"
            f"Xodim: {user_display_name(item)}\n"
            f"Muddat: <b>{safe(item['needed_by'])}</b> | "
            f"Status: <b>{request_status_label(item['status'])}</b> | "
            f"Muhimlik: <b>{priority_label(item['priority'])}</b>"
        )
    return "\n\n".join(lines)


def render_request_text(request_row: Any) -> str:
    category_line = f"\nKategoriya: <b>{safe(request_row['category'])}</b>" if request_row["category"] else ""
    review_line = f"\nIzoh: {safe(request_row['review_note'])}" if request_row["review_note"] else ""
    needed_line = f"\nKerak bo'ladigan sana: <b>{safe(request_row['needed_by'])}</b>" if request_row["needed_by"] else ""
    overdue_line = "\nOgohlantirish: <b>MUDDATI O'TGAN</b>" if is_request_overdue(request_row) else ""
    next_step = {
        "pending": "Keyingi qadam: admin ko'rib chiqadi",
        "approved": "Keyingi qadam: admin sotib olishni kiritadi",
        "completed": "Natija: xarid kiritilgan",
        "rejected": "Natija: so'rov rad etilgan",
        "cancelled": "Natija: user tomonidan bekor qilingan",
    }.get(request_row["status"], "")
    next_step_line = f"\n{next_step}" if next_step else ""
    return (
        f"<b>So'rov #{request_row['id']}</b>\n"
        f"Xodim: <b>{user_display_name(request_row)}</b>\n"
        f"Narsa: <b>{safe(request_row['title'])}</b>\n"
        f"Taxminiy summa: <b>{format_money(request_row['estimated_amount'])}</b>\n"
        f"Muhimlik: <b>{priority_label(request_row['priority'])}</b>"
        f"{category_line}{needed_line}{overdue_line}\n"
        f"Batafsil: {safe(request_row['description'])}\n"
        f"Status: <b>{request_status_label(request_row['status'])}</b>\n"
        f"Yuborilgan vaqt: {humanize_timestamp(request_row['created_at'])}"
        f"{review_line}{next_step_line}"
    )


def render_report_text(period: str | None = None) -> str:
    report = db.get_monthly_report(period)
    snapshot = db.get_transparency_snapshot(report["period"])
    lines = [
        "<b>Oylik hisobot</b>",
        f"Oy: <b>{period_label(report['period'])}</b>",
        f"Xodimlar soni: <b>{report['total_users']}</b>",
        f"Tolaganlar: <b>{report['paid_count']}</b>",
        f"Tolamaganlar: <b>{report['pending_count']}</b>",
        f"Kutilgan summa: <b>{format_money(report['expected_amount'])}</b>",
        f"Yig'ilgan summa: <b>{format_money(report['paid_amount'])}</b>",
        f"Qolgan yig'im: <b>{format_money(report['pending_amount'])}</b>",
        f"Shu oy qo'shimcha kirim: <b>{format_money(report['manual_income_month'])}</b>",
        f"Shu oy xarajat: <b>{format_money(report['purchase_month'])}</b>",
        f"Umumiy balans: <b>{format_money(report['balance'])}</b>",
        f"Low balance threshold: <b>{format_money(db.get_low_balance_threshold())}</b>",
        f"Muddati o'tgan requestlar: <b>{len(db.list_overdue_requests(limit=100))}</b>",
        f"Receipt bilan xaridlar: <b>{snapshot['purchase_with_receipt']}/{snapshot['purchase_count']}</b>",
        f"Shubhali xaridlar: <b>{snapshot['flagged_count']}</b>",
    ]

    if report["pending_users"]:
        waiting = ", ".join(
            safe(row["full_name"]) if not row["username"] else f"{safe(row['full_name'])} (@{safe(row['username'])})"
            for row in report["pending_users"]
        )
        lines.append(f"Tolov qilmaganlar: {waiting}")

    return "\n".join(lines)


def render_collection_message(target_user: Any, admin_member: Any, period: str) -> str:
    return (
        "<b>Yangi yig'im xabari</b>\n"
        f"Oy: <b>{period_label(period)}</b>\n"
        f"Xodim: <b>{user_display_name(target_user)}</b>\n"
        f"Summa: <b>{format_money(target_user['amount'])}</b>\n"
        f"Yuborgan admin: <b>{safe(admin_member['full_name'])}</b>\n"
        "Iltimos to'lovni adminga topshiring. To'lov tasdiqlangach botda holatingiz yangilanadi."
    )


def render_special_collection_message(collection: Any, admin_member: Any) -> str:
    deadline_line = f"\nMuddat: <b>{safe(collection['deadline'])}</b>" if collection["deadline"] else ""
    return (
        "<b>Maxsus yig'im ochildi</b>\n"
        f"Nomi: <b>{safe(collection['title'])}</b>\n"
        f"Har bir xodim uchun: <b>{format_money(collection['per_user_amount'])}</b>{deadline_line}\n"
        f"Izoh: {safe(collection['description'])}\n"
        f"Yuborgan admin: <b>{safe(admin_member['full_name'])}</b>\n"
        f"Yig'im ID: <code>{collection['id']}</code>"
    )


def render_specials_text(member: Any) -> str:
    if is_admin(member):
        collections = db.list_special_collections(status="active", limit=20)
        if not collections:
            return "<b>Maxsus yig'imlar</b>\nAktiv yig'im yo'q."

        lines = ["<b>Maxsus yig'imlar</b>"]
        for collection in collections:
            report = db.get_special_collection_report(collection["id"])
            deadline_line = f" | muddat: {safe(collection['deadline'])}" if collection["deadline"] else ""
            lines.append(
                f"#{collection['id']} | <b>{safe(collection['title'])}</b>{deadline_line}\n"
                f"Har bir xodim: {format_money(collection['per_user_amount'])}\n"
                f"Tolaganlar: <b>{report['paid_count']}/{report['total_users']}</b> | "
                f"Yig'ilgan: <b>{format_money(report['paid_amount'])}</b>"
            )
        return "\n\n".join(lines)

    collections = db.list_special_collections_for_user(member["id"], status="active", limit=20)
    if not collections:
        return "<b>Maxsus yig'imlar</b>\nSiz uchun aktiv yig'im yo'q."

    lines = ["<b>Maxsus yig'imlar</b>"]
    for collection in collections:
        deadline_line = f" | muddat: {safe(collection['deadline'])}" if collection["deadline"] else ""
        lines.append(
            f"#{collection['id']} | <b>{safe(collection['title'])}</b>{deadline_line}\n"
            f"Summa: <b>{format_money(collection['user_amount'])}</b> | "
            f"Status: <b>{payment_status_label(collection['user_status'])}</b>\n"
            f"Izoh: {safe(collection['description'])}"
        )
    return "\n\n".join(lines)


def render_special_report_text(collection_id: int) -> str:
    report = db.get_special_collection_report(collection_id)
    if not report:
        return "Bunday maxsus yig'im topilmadi."

    collection = report["collection"]
    lines = [
        "<b>Maxsus yig'im hisobot</b>",
        f"ID: <code>{collection['id']}</code>",
        f"Nomi: <b>{safe(collection['title'])}</b>",
        f"Holat: <b>{safe(collection['status'])}</b>",
        f"Har bir xodim summa: <b>{format_money(collection['per_user_amount'])}</b>",
        f"Kutilgan jami: <b>{format_money(report['expected_amount'])}</b>",
        f"Yig'ilgan: <b>{format_money(report['paid_amount'])}</b>",
        f"Qolgan: <b>{format_money(report['pending_amount'])}</b>",
        f"Tolaganlar: <b>{report['paid_count']}</b>",
        f"Tolamaganlar: <b>{report['pending_count']}</b>",
    ]
    if collection["deadline"]:
        lines.append(f"Muddat: <b>{safe(collection['deadline'])}</b>")
    if report["pending_users"]:
        pending_names = ", ".join(
            row["full_name"] if not row["username"] else f"{row['full_name']} (@{row['username']})"
            for row in report["pending_users"]
        )
        lines.append(f"Pendinglar: {safe(pending_names)}")
    return "\n".join(lines)


def render_my_requests_text(member: Any) -> str:
    requests = db.list_requests(limit=10, user_id=member["id"])
    if not requests:
        return "<b>Mening so'rovlarim</b>\nSiz hali so'rov yubormagansiz."

    lines = ["<b>Mening so'rovlarim</b>"]
    for item in requests:
        category_line = f" | {safe(item['category'])}" if item["category"] else ""
        due_line = f" | muddat: {safe(item['needed_by'])}" if item["needed_by"] else ""
        overdue_line = " | OVERDUE" if is_request_overdue(item) else ""
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b>{category_line}\n"
            f"Status: <b>{request_status_label(item['status'])}</b> | "
            f"Muhimlik: <b>{priority_label(item['priority'])}</b>\n"
            f"Taxminiy summa: {format_money(item['estimated_amount'])}{due_line}{overdue_line}\n"
            f"Sana: {humanize_timestamp(item['created_at'])}"
        )
    return "\n\n".join(lines)


def render_payment_history_text(member: Any) -> str:
    history = db.list_user_contributions(member["id"], limit=12)
    if not history:
        return "<b>To'lovlar tarixi</b>\nHali to'lov yozuvi yo'q."

    lines = ["<b>To'lovlar tarixi</b>"]
    for item in history:
        lines.append(
            f"{period_label(item['period'])} | <b>{payment_status_label(item['status'])}</b>\n"
            f"Summa: {format_money(item['amount'])} | "
            f"Vaqt: {humanize_timestamp(item['paid_at'])}"
        )
    return "\n\n".join(lines)


def render_transactions_text() -> str:
    transactions = db.list_recent_transactions(limit=15)
    if not transactions:
        return "<b>Oxirgi tranzaksiyalar</b>\nHali tranzaksiya yo'q."

    lines = ["<b>Oxirgi tranzaksiyalar</b>"]
    for item in transactions:
        sign, title = entry_type_label(item["entry_type"])
        category_line = f" | {safe(item['category'])}" if item["category"] else ""
        lines.append(
            f"{sign} <b>{title}</b> | {safe(item['title'])}{category_line}\n"
            f"Summa: {format_money(item['amount'])}\n"
            f"Izoh: {safe(item['description'])}\n"
            f"Sana: {humanize_timestamp(item['happened_at'])}"
        )
    return "\n\n".join(lines)


def render_transparency_text(period: str | None = None) -> str:
    period = period or db.current_period()
    snapshot = db.get_transparency_snapshot(period)
    lines = [
        "<b>Ochiq hisobot</b>",
        f"Oy: <b>{period_label(period)}</b>",
        f"Shu oy xaridlar soni: <b>{snapshot['purchase_count']}</b>",
        f"Shu oy xarid jami: <b>{format_money(snapshot['purchase_total'])}</b>",
        f"Receipt bilan xaridlar: <b>{snapshot['purchase_with_receipt']}/{snapshot['purchase_count']}</b>",
        f"Receipt yo'q xaridlar: <b>{snapshot['missing_receipt_count']}</b>",
        f"So'rovga bog'langan xaridlar: <b>{snapshot['purchase_linked_count']}/{snapshot['purchase_count']}</b>",
        f"Bog'lanmagan xaridlar: <b>{snapshot['unlinked_count']}</b>",
        f"Shubhali xaridlar: <b>{snapshot['flagged_count']}</b>",
        f"Katta xaridlar: <b>{snapshot['large_purchase_count']}</b> (threshold: {format_money(db.get_large_purchase_threshold())})",
        f"Qo'shimcha kirimlar: <b>{snapshot['income_count']}</b> | jami: <b>{format_money(snapshot['income_total'])}</b>",
        f"Receipt bilan kirimlar: <b>{snapshot['income_with_receipt']}/{snapshot['income_count']}</b>",
    ]
    return "\n".join(lines)


def render_flags_text(period: str | None = None) -> str:
    flagged = db.list_flagged_purchases(period=period, limit=20)
    title = "<b>Shubhali xaridlar</b>"
    if period:
        title += f"\nOy: <b>{period_label(period)}</b>"
    if not flagged:
        return title + "\nHozircha shubhali xarid topilmadi."

    lines = [title]
    for item in flagged:
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b> - {format_money(item['amount'])}\n"
            f"Flaglar: <b>{safe(', '.join(purchase_flag_reasons(item)))}</b>\n"
            f"Vendor: {safe(item['vendor'])} | Receipt: {safe(item['receipt_ref'])}\n"
            f"Sana: {humanize_timestamp(item['purchased_at'])}"
        )
    return "\n\n".join(lines)


def render_missing_receipts_text(period: str | None = None) -> str:
    purchases = db.list_purchases_missing_receipt(period=period, limit=20)
    title = "<b>Receipt yo'q xaridlar</b>"
    if period:
        title += f"\nOy: <b>{period_label(period)}</b>"
    if not purchases:
        return title + "\nBarcha xaridlarda receipt yoki reference bor."

    lines = [title]
    for item in purchases:
        request_line = f" | so'rov #{item['request_id']}" if item["request_id"] else " | bog'lanmagan"
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b> - {format_money(item['amount'])}{request_line}\n"
            f"Vendor: {safe(item['vendor'])}\n"
            f"Sana: {humanize_timestamp(item['purchased_at'])}"
        )
    return "\n\n".join(lines)


def render_audit_text(limit: int = 15) -> str:
    rows = db.list_audit_logs(limit=limit)
    if not rows:
        return "<b>Audit log</b>\nHali audit yozuvi yo'q."

    lines = [f"<b>Audit log</b>\nOxirgi yozuvlar: <b>{limit}</b>"]
    for row in rows:
        amount_line = f" | {format_money(row['amount'])}" if row["amount"] else ""
        entity_id = row["entity_id"] if row["entity_id"] is not None else "-"
        lines.append(
            f"#{row['id']} | <b>{safe(row['action_type'])}</b>{amount_line}\n"
            f"Kim: {audit_actor_label(row)}\n"
            f"Obyekt: {safe(row['entity_type'])} / {safe(entity_id)}\n"
            f"Izoh: {safe(row['details'])}\n"
            f"Vaqt: {humanize_timestamp(row['created_at'])}"
        )
    return "\n\n".join(lines)


def render_coverage_text(period: str | None = None) -> str:
    period = period or db.current_period()
    snapshot = db.get_transparency_snapshot(period)
    purchase_count = snapshot["purchase_count"]
    income_count = snapshot["income_count"]
    purchase_receipt_pct = 0 if purchase_count == 0 else round(snapshot["purchase_with_receipt"] * 100 / purchase_count)
    linked_pct = 0 if purchase_count == 0 else round(snapshot["purchase_linked_count"] * 100 / purchase_count)
    income_receipt_pct = 0 if income_count == 0 else round(snapshot["income_with_receipt"] * 100 / income_count)
    return "\n".join(
        [
            "<b>Coverage report</b>",
            f"Oy: <b>{period_label(period)}</b>",
            f"Xarid receipt coverage: <b>{snapshot['purchase_with_receipt']}/{purchase_count}</b> ({purchase_receipt_pct}%)",
            f"Xarid link coverage: <b>{snapshot['purchase_linked_count']}/{purchase_count}</b> ({linked_pct}%)",
            f"Kirim receipt coverage: <b>{snapshot['income_with_receipt']}/{income_count}</b> ({income_receipt_pct}%)",
            f"Receipt yo'q xaridlar: <b>{snapshot['missing_receipt_count']}</b>",
            f"Bog'lanmagan xaridlar: <b>{snapshot['unlinked_count']}</b>",
            f"Shubhali xaridlar: <b>{snapshot['flagged_count']}</b>",
        ]
    )


def render_purchase_detail_text(purchase_id: int) -> str:
    purchase = db.get_purchase(purchase_id)
    if not purchase:
        return "Bunday xarid topilmadi."

    vendor_line = f"\nVendor: <b>{safe(purchase['vendor'])}</b>" if purchase["vendor"] else ""
    receipt_line = f"\nReceipt: <b>{safe(purchase['receipt_ref'])}</b>" if purchase["receipt_ref"] else "\nReceipt: <b>yo'q</b>"
    request_line = ""
    if purchase["request_id"]:
        request_line = f"\nBog'langan so'rov: <b>#{purchase['request_id']} {safe(purchase['request_title'])}</b>"
        if purchase["request_estimated_amount"] is not None:
            diff = purchase["amount"] - purchase["request_estimated_amount"]
            sign = "+" if diff > 0 else "-" if diff < 0 else ""
            request_line += (
                f"\nTaxminiy summa: <b>{format_money(purchase['request_estimated_amount'])}</b>"
                f"\nFarq: <b>{sign}{format_money(abs(diff)) if diff != 0 else format_money(0)}</b>"
            )
    flags = purchase_flag_reasons(purchase)
    flag_line = f"\nFlaglar: <b>{safe(', '.join(flags))}</b>" if flags else ""
    return (
        f"<b>Xarid #{purchase['id']}</b>\n"
        f"Nomi: <b>{safe(purchase['title'])}</b>\n"
        f"Summa: <b>{format_money(purchase['amount'])}</b>\n"
        f"Kategoriya: <b>{safe(purchase['category'])}</b>"
        f"{vendor_line}{receipt_line}{request_line}{flag_line}\n"
        f"Izoh: {safe(purchase['description'])}\n"
        f"Kiritgan: <b>{safe(purchase['creator_name'])}</b>\n"
        f"Sana: <b>{humanize_timestamp(purchase['purchased_at'])}</b>"
    )


def render_income_detail_text(income_id: int) -> str:
    income = db.get_income(income_id)
    if not income:
        return "Bunday kirim topilmadi."
    receipt_line = f"\nReceipt/Manba ref: <b>{safe(income['receipt_ref'])}</b>" if income["receipt_ref"] else "\nReceipt/Manba ref: <b>yo'q</b>"
    return (
        f"<b>Kirim #{income['id']}</b>\n"
        f"Nomi: <b>{safe(income['title'])}</b>\n"
        f"Summa: <b>{format_money(income['amount'])}</b>{receipt_line}\n"
        f"Izoh: {safe(income['description'])}\n"
        f"Kiritgan: <b>{safe(income['creator_name'])}</b>\n"
        f"Sana: <b>{humanize_timestamp(income['received_at'])}</b>"
    )


def render_purchase_search_text(query: str) -> str:
    rows = db.search_purchases(query, limit=10)
    if not rows:
        return f"<b>Xarid qidiruvi</b>\nSo'rov: <b>{safe(query)}</b>\nMos xarid topilmadi."
    lines = [f"<b>Xarid qidiruvi</b>\nSo'rov: <b>{safe(query)}</b>"]
    for item in rows:
        vendor = safe(item["vendor"]) if item["vendor"] else "-"
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b> - {format_money(item['amount'])}\n"
            f"Vendor: {vendor} | Sana: {humanize_timestamp(item['purchased_at'])}"
        )
    return "\n\n".join(lines)


def render_request_search_text(query: str, member: Any) -> str:
    rows = db.search_requests(query, limit=10, user_id=None if is_admin(member) else member["id"])
    if not rows:
        return f"<b>So'rov qidiruvi</b>\nSo'rov: <b>{safe(query)}</b>\nMos so'rov topilmadi."
    lines = [f"<b>So'rov qidiruvi</b>\nSo'rov: <b>{safe(query)}</b>"]
    for item in rows:
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b>\n"
            f"Status: <b>{request_status_label(item['status'])}</b> | Muhimlik: <b>{priority_label(item['priority'])}</b>\n"
            f"Taxminiy summa: <b>{format_money(item['estimated_amount'])}</b>"
        )
    return "\n\n".join(lines)


def render_vendor_spending_text(period: str | None = None) -> str:
    vendors = db.get_vendor_spending(period=period, limit=10)
    title = "<b>Vendor report</b>"
    if period:
        title += f"\nOy: <b>{period_label(period)}</b>"
    if not vendors:
        return title + "\nHali vendor bo'yicha xarid yo'q."
    lines = [title]
    for item in vendors:
        lines.append(
            f"{safe(item['vendor_name'])} | xaridlar: <b>{item['purchase_count']}</b> | "
            f"summa: <b>{format_money(item['total_amount'])}</b> | receipt: <b>{item['receipt_count']}</b>"
        )
    return "\n".join(lines)


def render_requesters_text(period: str | None = None) -> str:
    rows = db.get_requester_stats(period=period, limit=10)
    title = "<b>Requester report</b>"
    if period:
        title += f"\nOy: <b>{period_label(period)}</b>"
    if not rows:
        return title + "\nHali request yo'q."
    lines = [title]
    for item in rows:
        lines.append(
            f"{user_display_name(item)}\n"
            f"So'rovlar: <b>{item['request_count']}</b> | "
            f"Approved: <b>{item['approved_count']}</b> | Completed: <b>{item['completed_count']}</b>\n"
            f"Taxminiy jami: <b>{format_money(item['estimated_total'])}</b>"
        )
    return "\n\n".join(lines)


def render_request_aging_text() -> str:
    rows = db.list_open_requests_by_age(limit=30)
    if not rows:
        return "<b>Request aging</b>\nOchiq so'rov yo'q."

    buckets = {"0-3 kun": 0, "4-7 kun": 0, "8-14 kun": 0, "15+ kun": 0}
    lines = ["<b>Request aging</b>"]
    for row in rows:
        age = request_age_days(row)
        if age <= 3:
            buckets["0-3 kun"] += 1
        elif age <= 7:
            buckets["4-7 kun"] += 1
        elif age <= 14:
            buckets["8-14 kun"] += 1
        else:
            buckets["15+ kun"] += 1
    lines.append(
        " | ".join(f"{label}: <b>{count}</b>" for label, count in buckets.items())
    )
    for row in rows[:10]:
        lines.append(
            f"#{row['id']} | <b>{safe(row['title'])}</b>\n"
            f"Yoshi: <b>{request_age_days(row)} kun</b> | Status: <b>{request_status_label(row['status'])}</b>\n"
            f"Xodim: {user_display_name(row)}"
        )
    return "\n\n".join(lines)


def render_unlinked_purchases_text(period: str | None = None) -> str:
    rows = db.list_unlinked_purchases(period=period, limit=20)
    title = "<b>Bog'lanmagan xaridlar</b>"
    if period:
        title += f"\nOy: <b>{period_label(period)}</b>"
    if not rows:
        return title + "\nHamma xaridlar so'rovga bog'langan."
    lines = [title]
    for item in rows:
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b> - {format_money(item['amount'])}\n"
            f"Vendor: {safe(item['vendor'])} | Sana: {humanize_timestamp(item['purchased_at'])}"
        )
    return "\n\n".join(lines)


def render_users_text() -> str:
    users = db.list_users_with_current_status()
    if not users:
        return "<b>Xodimlar ro'yxati</b>\nHali userlar yo'q."

    lines = ["<b>Xodimlar ro'yxati</b>"]
    for item in users:
        active_label = "aktiv" if item["is_active"] else "inactive"
        payment_label = payment_status_label(item["status"])
        amount_label = format_money(item["amount"]) if item["amount"] else format_money(item["monthly_fee_override"] or db.get_monthly_fee())
        fee_line = (
            f"custom fee: {format_money(item['monthly_fee_override'])}"
            if item["monthly_fee_override"]
            else f"default fee: {format_money(db.get_monthly_fee())}"
        )
        lines.append(
            f"{user_display_name(item)}\n"
            f"tg_id: <code>{item['tg_id']}</code> | rol: <b>{safe(item['role'])}</b> | holat: <b>{active_label}</b>\n"
            f"Joriy oy status: <b>{payment_label}</b> | summa: {amount_label}\n"
            f"{fee_line}"
        )
    return "\n\n".join(lines)


def render_pending_text(period: str | None = None) -> str:
    period = period or db.current_period()
    pending_users = db.list_pending_users_with_status(period)
    if not pending_users:
        return "<b>Pending ro'yxat</b>\nJoriy oy uchun to'lov kutayotgan user yo'q."

    lines = [f"<b>Pending ro'yxat</b>\nOy: <b>{period_label(period)}</b>"]
    for item in pending_users:
        lines.append(f"{user_display_name(item)} - {format_money(item['amount'])}")
    return "\n".join(lines)


def render_incomes_text(period: str | None = None) -> str:
    incomes = db.list_recent_incomes(period=period, limit=10)
    if not incomes:
        return "<b>Kirimlar tarixi</b>\nHali kirim yozuvi yo'q."

    title = "<b>Kirimlar tarixi</b>"
    if period:
        title += f"\nOy: <b>{period_label(period)}</b>"
    lines = [title]
    for item in incomes:
        receipt_line = f"\nReceipt/Manba ref: {safe(item['receipt_ref'])}" if item["receipt_ref"] else "\nReceipt/Manba ref: <b>yo'q</b>"
        lines.append(
            f"#{item['id']} | <b>{safe(item['title'])}</b> - {format_money(item['amount'])}\n"
            f"Izoh: {safe(item['description'])}{receipt_line}\n"
            f"Sana: {humanize_timestamp(item['received_at'])}"
        )
    return "\n\n".join(lines)


def render_categories_text(period: str | None = None) -> str:
    items = db.get_category_spending(period=period, limit=10)
    if not items:
        return "<b>Kategoriya statistikasi</b>\nHali xarid kategoriyalari yo'q."

    title = "<b>Kategoriya statistikasi</b>"
    if period:
        title += f"\nOy: <b>{period_label(period)}</b>"
    lines = [title]
    for item in items:
        lines.append(
            f"{safe(item['category_name'])} | xaridlar: <b>{item['purchase_count']}</b> | summa: <b>{format_money(item['total_amount'])}</b>"
        )
    return "\n".join(lines)


def render_trend_text() -> str:
    trend_rows = db.get_monthly_trend(months=6)
    lines = ["<b>6 oylik trend</b>"]
    for item in trend_rows:
        lines.append(
            f"{period_label(item['period'])} | yig'ilgan: <b>{format_money(item['paid_amount'])}</b> | "
            f"qo'shimcha kirim: <b>{format_money(item['manual_income_month'])}</b> | "
            f"xarajat: <b>{format_money(item['purchase_month'])}</b> | "
            f"pending: <b>{item['pending_count']}</b>"
        )
    return "\n".join(lines)


def render_user_detail_text(target_user: Any) -> str:
    contribution = db.get_user_contribution(target_user["id"])
    payment_history = db.list_user_contributions(target_user["id"], limit=6)
    requests = db.list_requests(user_id=target_user["id"], limit=100)
    paid_count = sum(1 for item in payment_history if item["status"] == "paid")
    request_counts = {
        "pending": sum(1 for item in requests if item["status"] == "pending"),
        "approved": sum(1 for item in requests if item["status"] == "approved"),
        "rejected": sum(1 for item in requests if item["status"] == "rejected"),
        "completed": sum(1 for item in requests if item["status"] == "completed"),
    }
    monthly_fee = target_user["monthly_fee_override"] or db.get_monthly_fee()
    current_status = payment_status_label(contribution["status"]) if contribution else "-"
    paid_at = humanize_timestamp(contribution["paid_at"]) if contribution else "-"
    active_label = "aktiv" if target_user["is_active"] else "inactive"
    return (
        f"<b>User kartasi</b>\n"
        f"Xodim: <b>{user_display_name(target_user)}</b>\n"
        f"tg_id: <code>{target_user['tg_id']}</code>\n"
        f"Rol: <b>{safe(target_user['role'])}</b> | Holat: <b>{active_label}</b>\n"
        f"Amaldagi oylik summa: <b>{format_money(monthly_fee)}</b>\n"
        f"Joriy oy status: <b>{current_status}</b>\n"
        f"So'nggi to'lov vaqti: <b>{paid_at}</b>\n"
        f"Jami to'langan oylar: <b>{paid_count}</b>\n"
        f"So'rovlar: pending <b>{request_counts['pending']}</b>, approved <b>{request_counts['approved']}</b>, "
        f"rejected <b>{request_counts['rejected']}</b>, completed <b>{request_counts['completed']}</b>"
    )


def notify_admins(text: str, reply_markup=None) -> None:
    admin_ids = set(config.admin_ids)
    admin_ids.update(db.list_admin_tg_ids())

    for admin_id in admin_ids:
        try:
            bot.send_message(admin_id, text, reply_markup=reply_markup)
        except ApiTelegramException:
            logging.warning("Admin %s ga habar yuborib bo'lmadi", admin_id)


def show_home_panel(chat_id: int, member: Any, message_id: int | None = None) -> None:
    lines = [
        "<b>Bosh sahifa</b>",
        f"Joriy oy: <b>{period_label(db.current_period())}</b>",
        f"Oylik yig'im: <b>{format_money(db.get_monthly_fee())}</b>",
        f"Jamoa balansi: <b>{format_money(db.get_balance())}</b>",
    ]
    if is_admin(member):
        lines.append(f"Aktiv maxsus yig'imlar: <b>{len(db.list_special_collections(status='active', limit=20))}</b>")
        lines.append("Pastdagi tugmalar orqali user yoki admin panelga o'ting.")
    else:
        lines.append("Pastdagi tugmalar orqali kerakli bo'limni tanlang.")
    send_or_edit_message(
        chat_id,
        "\n".join(lines),
        reply_markup=build_home_panel(is_admin(member)),
        message_id=message_id,
    )


def show_user_panel(chat_id: int, member: Any, message_id: int | None = None) -> None:
    send_or_edit_message(
        chat_id,
        render_dashboard_text(member),
        reply_markup=build_user_panel(is_admin(member)),
        message_id=message_id,
    )


def show_admin_panel(chat_id: int, member: Any, message_id: int | None = None) -> None:
    send_or_edit_message(
        chat_id,
        render_admin_dashboard_text(member),
        reply_markup=build_admin_panel(),
        message_id=message_id,
    )


def show_help_panel(chat_id: int, member: Any, message_id: int | None = None) -> None:
    send_or_edit_message(
        chat_id,
        render_help_center_text(member),
        reply_markup=build_help_panel(is_admin(member)),
        message_id=message_id,
    )


def show_reports_panel(chat_id: int, message_id: int | None = None) -> None:
    send_or_edit_message(
        chat_id,
        render_reports_panel_text(),
        reply_markup=build_report_panel(),
        message_id=message_id,
    )


def show_requests_panel(chat_id: int, message_id: int | None = None) -> None:
    send_or_edit_message(
        chat_id,
        render_requests_panel_text(),
        reply_markup=build_request_filters(),
        message_id=message_id,
    )


def show_purchase_hub(chat_id: int, message_id: int | None = None) -> None:
    queue = db.list_purchase_queue(limit=15)
    send_or_edit_message(
        chat_id,
        render_purchase_hub_text(),
        reply_markup=build_purchase_queue(queue),
        message_id=message_id,
    )


def show_users_browser(chat_id: int, message_id: int | None = None) -> None:
    users = db.list_users_with_current_status()
    send_or_edit_message(
        chat_id,
        render_users_browser_text(),
        reply_markup=build_users_browser(users),
        message_id=message_id,
    )


def show_user_management_panel(chat_id: int, tg_id: int, message_id: int | None = None) -> None:
    target_user = db.get_user_by_tg_id(tg_id)
    if not target_user:
        send_or_edit_message(chat_id, "Bunday user topilmadi.", message_id=message_id)
        return

    contribution = db.get_user_contribution(target_user["id"])
    can_unpay = bool(contribution and contribution["status"] == "paid")
    target_payload = {
        "tg_id": target_user["tg_id"],
        "is_active": target_user["is_active"],
        "role": target_user["role"],
    }
    send_or_edit_message(
        chat_id,
        render_user_detail_text(target_user),
        reply_markup=build_user_management_actions(target_payload, can_unpay),
        message_id=message_id,
    )


def show_specials_panel(chat_id: int, member: Any, message_id: int | None = None) -> None:
    if is_admin(member):
        collections = db.list_special_collections(status="active", limit=20)
    else:
        collections = db.list_special_collections_for_user(member["id"], status="active", limit=20)

    send_or_edit_message(
        chat_id,
        render_specials_browser_text(member),
        reply_markup=build_special_collections_browser(collections, is_admin(member)),
        message_id=message_id,
    )


def show_special_collection_panel(chat_id: int, member: Any, collection_id: int, message_id: int | None = None) -> None:
    collection = db.get_special_collection(collection_id)
    if not collection:
        send_or_edit_message(chat_id, "Bunday maxsus yig'im topilmadi.", message_id=message_id)
        return

    send_or_edit_message(
        chat_id,
        render_special_collection_detail_text(member, collection_id),
        reply_markup=build_special_collection_actions(
            collection_id,
            is_admin(member),
            collection["status"] == "active",
        ),
        message_id=message_id,
    )


def send_callback_result(
    call: CallbackQuery,
    text: str,
    back_callback: str,
    admin_view: bool,
) -> None:
    bot.answer_callback_query(call.id)
    send_or_edit_message(
        call.message.chat.id,
        text,
        reply_markup=build_result_keyboard(back_callback, admin_view),
        message_id=call.message.message_id,
    )


def send_period_callback_result(
    call: CallbackQuery,
    period_key: str,
    renderer,
    back_callback: str,
    admin_view: bool,
) -> None:
    send_callback_result(
        call,
        renderer(period_from_key(period_key)),
        back_callback,
        admin_view,
    )


def send_requests_list(chat_id: int, status: str | None, status_label: str) -> int:
    if status == "overdue":
        requests = db.list_overdue_requests(limit=30)
    else:
        requests = db.list_requests(status=status, limit=30)
    if not requests:
        bot.send_message(chat_id, f"Hozircha {safe(status_label)} bo'yicha so'rovlar yo'q.")
        return 0

    for request_row in requests:
        bot.send_message(
            chat_id,
            render_request_text(request_row),
            reply_markup=build_request_actions(request_row),
        )
    return len(requests)


def send_main_menu(chat_id: int, member: Any) -> None:
    bot.send_message(
        chat_id,
        "Asosiy menyu yangilandi. Pastdagi tugmalar yoki inline paneldan foydalaning.",
        reply_markup=build_main_menu(is_admin(member)),
    )
    show_home_panel(chat_id, member)


def send_payment_board(chat_id: int, period: str, message_id: int | None = None) -> None:
    users = db.list_active_users_with_status(period)
    paid_count = sum(1 for user in users if user["status"] == "paid")
    text = (
        f"<b>To'lovlarni belgilash</b>\n"
        f"Oy: <b>{period_label(period)}</b>\n"
        f"Admin kerakli xodimni bosadi va to'lovni tasdiqlaydi.\n"
        f"Tolaganlar: <b>{paid_count}/{len(users)}</b>\n"
        f"Oylik summa: <b>{format_money(db.get_monthly_fee())}</b>"
    )
    keyboard = build_payment_keyboard(users, period)

    if message_id is None:
        bot.send_message(chat_id, text, reply_markup=keyboard)
        return

    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=keyboard)
    except ApiTelegramException:
        bot.send_message(chat_id, text, reply_markup=keyboard)


def send_collection_broadcast(admin_member: Any, period: str) -> tuple[int, int]:
    pending_users = db.list_pending_users_with_status(period)
    sent_count = 0
    failed_count = 0

    for target_user in pending_users:
        if target_user["tg_id"] == admin_member["tg_id"]:
            continue

        try:
            bot.send_message(
                target_user["tg_id"],
                render_collection_message(target_user, admin_member, period),
            )
            sent_count += 1
        except ApiTelegramException:
            failed_count += 1
            logging.warning("User %s ga yig'im habari yuborilmadi", target_user["tg_id"])

    return sent_count, failed_count


def send_special_collection_broadcast(admin_member: Any, collection: Any) -> tuple[int, int]:
    sent_count = 0
    failed_count = 0
    users = db.list_users_with_current_status(include_inactive=False)

    for target_user in users:
        if target_user["tg_id"] == admin_member["tg_id"]:
            continue

        try:
            bot.send_message(
                target_user["tg_id"],
                render_special_collection_message(collection, admin_member),
            )
            sent_count += 1
        except ApiTelegramException:
            failed_count += 1
            logging.warning("User %s ga maxsus yig'im habari yuborilmadi", target_user["tg_id"])

    return sent_count, failed_count


def send_special_payment_board(chat_id: int, collection_id: int, message_id: int | None = None) -> None:
    collection = db.get_special_collection(collection_id)
    if not collection:
        bot.send_message(chat_id, "Bunday maxsus yig'im topilmadi.")
        return

    members = db.list_special_collection_members(collection_id)
    paid_count = sum(1 for member in members if member["status"] == "paid")
    deadline_line = f"\nMuddat: <b>{safe(collection['deadline'])}</b>" if collection["deadline"] else ""
    text = (
        f"<b>Maxsus yig'im to'lovlari</b>\n"
        f"ID: <code>{collection['id']}</code>\n"
        f"Nomi: <b>{safe(collection['title'])}</b>\n"
        f"Holat: <b>{safe(collection['status'])}</b>\n"
        f"Har bir xodim summa: <b>{format_money(collection['per_user_amount'])}</b>{deadline_line}\n"
        f"Tolaganlar: <b>{paid_count}/{len(members)}</b>"
    )
    keyboard = build_special_payment_keyboard(members, collection_id)

    if message_id is None:
        bot.send_message(chat_id, text, reply_markup=keyboard)
        return

    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=keyboard)
    except ApiTelegramException:
        bot.send_message(chat_id, text, reply_markup=keyboard)


def send_announcement_broadcast(admin_member: Any, announcement_text: str) -> tuple[int, int]:
    sent_count = 0
    failed_count = 0
    users = db.list_users_with_current_status(include_inactive=False)

    for target_user in users:
        if target_user["tg_id"] == admin_member["tg_id"]:
            continue

        try:
            bot.send_message(
                target_user["tg_id"],
                (
                    "<b>Admin e'loni</b>\n"
                    f"Yuborgan: <b>{safe(admin_member['full_name'])}</b>\n\n"
                    f"{safe(announcement_text)}"
                ),
            )
            sent_count += 1
        except ApiTelegramException:
            failed_count += 1
            logging.warning("User %s ga e'lon yuborilmadi", target_user["tg_id"])

    return sent_count, failed_count


def start_request_flow(chat_id: int) -> None:
    sessions[chat_id] = {"flow": "request", "step": "title", "data": {}}
    bot.send_message(
        chat_id,
        "<b>Yangi so'rov</b>\n"
        "1/6. Kerakli narsaning nomini yuboring.\n"
        "Masalan: choy, qog'oz, klaviatura.\nBekor qilish uchun /cancel.",
    )


def start_purchase_flow(chat_id: int, request_row: Any | None = None) -> None:
    if request_row:
        sessions[chat_id] = {
            "flow": "purchase",
            "step": "amount",
            "data": {
                "title": request_row["title"],
                "category": request_row["category"],
                "request_id": request_row["id"],
                "request_user_tg_id": request_row["tg_id"],
                "request_title": request_row["title"],
                "request_estimated_amount": request_row["estimated_amount"],
            },
        }
        category_line = f"\nKategoriya: <b>{safe(request_row['category'])}</b>" if request_row["category"] else ""
        due_line = f"\nMuddat: <b>{safe(request_row['needed_by'])}</b>" if request_row["needed_by"] else ""
        bot.send_message(
            chat_id,
            "<b>So'rovdan xarid qilish</b>\n"
            f"So'rov: <b>{safe(request_row['title'])}</b>\n"
            f"Muhimlik: <b>{priority_label(request_row['priority'])}</b>{category_line}{due_line}\n"
            f"Taxminiy summa: <b>{format_money(request_row['estimated_amount'])}</b>\n"
            f"Joriy balans: <b>{format_money(db.get_balance())}</b>\n\n"
            "1/4. Haqiqiy xarid summasini yuboring.",
        )
        return

    sessions[chat_id] = {"flow": "purchase", "step": "title", "data": {}}
    bot.send_message(
        chat_id,
        "<b>Manual xarid</b>\n"
        "1/7. Xarid nomini yuboring.\n"
        "Masalan: Ofis qog'ozi yoki Choy-paket.\nBekor qilish uchun /cancel.",
    )


def start_set_fee_flow(chat_id: int) -> None:
    sessions[chat_id] = {"flow": "set_fee", "step": "amount", "data": {}}
    bot.send_message(
        chat_id,
        f"Yangi oylik summani yuboring.\nHozirgi summa: {format_money(db.get_monthly_fee())}\nBekor qilish uchun /cancel.",
    )


def start_set_user_fee_flow(chat_id: int, tg_id: int) -> None:
    target_user = db.get_user_by_tg_id(tg_id)
    if not target_user:
        bot.send_message(chat_id, "Bunday user topilmadi.")
        return

    sessions[chat_id] = {"flow": "set_user_fee", "step": "amount", "data": {"tg_id": tg_id}}
    bot.send_message(
        chat_id,
        "Yangi individual summani yuboring yoki <code>default</code> deb yozing.\n"
        f"User: {safe(target_user['full_name'])}\nBekor qilish uchun /cancel.",
    )


def start_income_flow(chat_id: int) -> None:
    sessions[chat_id] = {"flow": "income", "step": "title", "data": {}}
    bot.send_message(
        chat_id,
        "1/4. Qo'shimcha kirim nomini yuboring.\nMasalan: direktor qo'shimcha budjet.\nBekor qilish uchun /cancel.",
    )


def start_announce_flow(chat_id: int) -> None:
    sessions[chat_id] = {"flow": "announce", "step": "text", "data": {}}
    bot.send_message(
        chat_id,
        "Barcha aktiv xodimlarga yuboriladigan e'lon matnini yuboring.\nBekor qilish uchun /cancel.",
    )


def start_special_collection_flow(chat_id: int) -> None:
    sessions[chat_id] = {"flow": "special_collection", "step": "title", "data": {}}
    bot.send_message(
        chat_id,
        "Maxsus yig'im nomini yuboring.\nMasalan: Azizning tug'ilgan kuni.\nBekor qilish uchun /cancel.",
    )


def complete_request_flow(message: Message, member: Any) -> None:
    session = sessions[message.chat.id]
    text = (message.text or "").strip()
    if not text:
        bot.reply_to(message, "Bo'sh matn yubormang.")
        return

    if session["step"] == "title":
        session["data"]["title"] = text
        session["step"] = "amount"
        bot.reply_to(message, "2/6. Taxminiy summani yuboring. Faqat son kiriting.\nMasalan: 250000")
        return

    if session["step"] == "amount":
        amount = parse_amount(text)
        if amount is None:
            bot.reply_to(message, "Summani faqat son bilan kiriting.\nMasalan: 150000")
            return
        session["data"]["estimated_amount"] = amount
        session["step"] = "category"
        bot.reply_to(message, "3/6. Kategoriya yozing.\nMasalan: ofis, choyxona, texnika")
        return

    if session["step"] == "category":
        session["data"]["category"] = text
        session["step"] = "needed_by"
        bot.reply_to(message, "4/6. Kerak bo'ladigan sanani yuboring yoki 0 yozing.\nFormat: YYYY-MM-DD")
        return

    if session["step"] == "needed_by":
        if text in {"0", "yoq", "yo'q", "skip"}:
            session["data"]["needed_by"] = None
        else:
            needed_by = parse_due_date(text)
            if not needed_by:
                bot.reply_to(message, "Sana formati noto'g'ri. Misol: 2026-04-05 yoki 0 yuboring.")
                return
            session["data"]["needed_by"] = needed_by

        session["step"] = "priority"
        bot.reply_to(message, "5/6. Muhimlik darajasini yozing: past, o'rta yoki yuqori")
        return

    if session["step"] == "priority":
        priority = normalize_priority(text)
        if not priority:
            bot.reply_to(message, "Muhimlik uchun `past`, `o'rta` yoki `yuqori` deb yozing.")
            return
        session["data"]["priority"] = priority
        session["step"] = "description"
        bot.reply_to(message, "6/6. Qisqa izoh yozing. Nima uchun kerak?")
        return

    request_row = db.create_request(
        user_id=member["id"],
        title=session["data"]["title"],
        description=text,
        estimated_amount=session["data"]["estimated_amount"],
        category=session["data"]["category"],
        priority=session["data"]["priority"],
        needed_by=session["data"]["needed_by"],
    )
    cancel_session(message.chat.id)
    bot.reply_to(
        message,
        "So'rov yuborildi.\nAdmin tasdiqlasa, u sotib olish navbatiga tushadi.",
    )
    notify_admins(render_request_text(request_row), reply_markup=build_request_actions(request_row))


def complete_purchase_flow(message: Message, member: Any) -> None:
    session = sessions[message.chat.id]
    text = (message.text or "").strip()
    if not text:
        bot.reply_to(message, "Bo'sh matn yubormang.")
        return

    if session["step"] == "title":
        session["data"]["title"] = text
        session["step"] = "amount"
        bot.reply_to(message, "2/7. Xarid summasini yuboring. Faqat son.\nMasalan: 120000")
        return

    if session["step"] == "amount":
        amount = parse_amount(text)
        if amount is None:
            bot.reply_to(message, "Summani faqat son bilan kiriting.")
            return

        current_balance = db.get_balance()
        if amount > current_balance:
            bot.reply_to(
                message,
                f"Balans yetmaydi.\nJoriy balans: {format_money(current_balance)}\nQayta summa kiriting yoki /cancel qiling.",
            )
            return

        session["data"]["amount"] = amount
        if session["data"].get("request_id"):
            session["step"] = "vendor"
            bot.reply_to(message, "2/4. Do'kon yoki vendor nomini yuboring yoki 0 yozing.")
            return
        session["step"] = "category"
        bot.reply_to(message, "3/7. Kategoriya yozing.\nMasalan: ofis, choyxona, texnika")
        return

    if session["step"] == "category":
        session["data"]["category"] = text
        session["step"] = "vendor"
        bot.reply_to(message, "4/7. Do'kon yoki vendor nomini yuboring yoki 0 yozing.")
        return

    if session["step"] == "vendor":
        session["data"]["vendor"] = None if text in {"0", "yoq", "yo'q", "skip"} else text
        session["step"] = "receipt"
        if session["data"].get("request_id"):
            bot.reply_to(message, "3/4. Receipt, chek raqami yoki link yuboring. Bo'lmasa 0 yozing.")
            return

        bot.reply_to(message, "5/7. Receipt, chek raqami yoki link yuboring. Bo'lmasa 0 yozing.")
        return

    if session["step"] == "receipt":
        session["data"]["receipt_ref"] = None if text in {"0", "yoq", "yo'q", "skip"} else text
        if session["data"].get("request_id"):
            session["step"] = "description"
            bot.reply_to(message, "4/4. Izoh yozing. Nima olindi yoki qanday sotib olindi?")
            return

        session["step"] = "request_id"
        bot.reply_to(
            message,
            "6/7. Agar xarid ma'lum bir so'rovga bog'lansa, so'rov ID sini yuboring.\nBog'lamaslik uchun 0 yuboring.",
        )
        return

    if session["step"] == "request_id":
        if text in {"0", "yoq", "yo'q", "skip"}:
            session["data"]["request_id"] = None
        else:
            if not text.isdigit():
                bot.reply_to(message, "So'rov ID si faqat son bo'lishi kerak. Yoki 0 yuboring.")
                return

            request_row = db.get_request(int(text))
            if not request_row:
                bot.reply_to(message, "Bunday so'rov topilmadi. Qayta yuboring yoki 0 yuboring.")
                return

            if request_row["status"] != "approved":
                bot.reply_to(
                    message,
                    "Xaridni faqat approved so'rovga bog'lash mumkin. Boshqa ID yuboring yoki 0 yuboring.",
                )
                return

            session["data"]["request_id"] = request_row["id"]
            session["data"]["request_user_tg_id"] = request_row["tg_id"]
            session["data"]["request_title"] = request_row["title"]

        session["step"] = "description"
        bot.reply_to(message, "7/7. Izoh yozing. Nima olindi?")
        return

    purchase = db.add_purchase(
        title=session["data"]["title"],
        amount=session["data"]["amount"],
        description=text,
        category=session["data"]["category"],
        vendor=session["data"].get("vendor"),
        receipt_ref=session["data"].get("receipt_ref"),
        created_by=member["id"],
        request_id=session["data"].get("request_id"),
    )
    request_id = session["data"].get("request_id")
    request_user_tg_id = session["data"].get("request_user_tg_id")
    request_title = session["data"].get("request_title")
    request_estimated_amount = session["data"].get("request_estimated_amount")
    cancel_session(message.chat.id)

    extra_text = ""
    if request_id:
        extra_text = f"\nBog'langan so'rov: #{request_id} ({safe(request_title)})"
        if request_estimated_amount:
            diff = purchase["amount"] - request_estimated_amount
            sign = "+" if diff > 0 else "-" if diff < 0 else ""
            extra_text += (
                f"\nTaxminiy summa: {format_money(request_estimated_amount)} | "
                f"Farq: {sign}{format_money(abs(diff)) if diff != 0 else format_money(0)}"
            )
    vendor_text = f"\nVendor: {safe(session['data']['vendor'])}" if session["data"].get("vendor") else ""
    receipt_text = (
        f"\nReceipt: {safe(session['data']['receipt_ref'])}"
        if session["data"].get("receipt_ref")
        else "\nReceipt: yo'q"
    )
    low_balance_text = low_balance_warning()
    flags = purchase_flag_reasons(purchase)
    flag_text = f"\nFlaglar: {safe(', '.join(flags))}" if flags else ""

    bot.reply_to(
        message,
        f"Xarid saqlandi.\n{safe(purchase['title'])} - {format_money(purchase['amount'])}{vendor_text}{receipt_text}{extra_text}{flag_text}\n"
        f"Yangi balans: {format_money(db.get_balance())}{low_balance_text}",
    )

    if request_user_tg_id:
        try:
            diff_line = ""
            if request_estimated_amount:
                diff = purchase["amount"] - request_estimated_amount
                sign = "+" if diff > 0 else "-" if diff < 0 else ""
                diff_line = (
                    f"\nTaxminiy summa: {format_money(request_estimated_amount)}\n"
                    f"Farq: {sign}{format_money(abs(diff)) if diff != 0 else format_money(0)}"
                )
            bot.send_message(
                request_user_tg_id,
                f"Sizning #{request_id} so'rovingiz bo'yicha xarid kiritildi.\n"
                f"Narsa: {safe(purchase['title'])}\n"
                f"Summa: {format_money(purchase['amount'])}"
                f"{vendor_text}{receipt_text}{diff_line}",
            )
        except ApiTelegramException:
            logging.warning("User %s ga completed so'rov habari yuborilmadi", request_user_tg_id)

    if low_balance_text:
        notify_admins(
            "<b>Past balans ogohlantirishi</b>\n"
            f"Xariddan keyingi balans: <b>{format_money(db.get_balance())}</b>\n"
            f"Threshold: <b>{format_money(db.get_low_balance_threshold())}</b>\n"
            f"Oxirgi xarid: <b>{safe(purchase['title'])}</b> - {format_money(purchase['amount'])}"
        )

    if flags:
        notify_admins(
            "<b>Shubhali xarid ogohlantirishi</b>\n"
            f"Xarid: <b>{safe(purchase['title'])}</b>\n"
            f"Summa: <b>{format_money(purchase['amount'])}</b>\n"
            f"Flaglar: <b>{safe(', '.join(flags))}</b>\n"
            f"Receipt: {safe(purchase['receipt_ref'])}\n"
            f"Request ID: {safe(purchase['request_id'])}",
        )


def complete_set_fee_flow(message: Message) -> None:
    text = (message.text or "").strip()
    amount = parse_amount(text)
    if amount is None:
        bot.reply_to(message, "Summani faqat son bilan yuboring.")
        return

    db.set_monthly_fee(amount)
    actor = ensure_member(message)
    db.log_action("monthly_fee_changed", "setting", actor["id"], amount=amount, details="Oylik yig'im yangilandi")
    cancel_session(message.chat.id)
    bot.reply_to(
        message,
        f"Oylik summa yangilandi: {format_money(amount)}\nJoriy oy uchun hali to'lanmagan yozuvlar ham yangilandi.",
    )


def complete_set_user_fee_flow(message: Message) -> None:
    session = sessions[message.chat.id]
    text = (message.text or "").strip().lower()
    tg_id = session["data"]["tg_id"]

    if text == "default":
        updated = db.set_user_monthly_fee_by_tg_id(tg_id, None)
        actor = ensure_member(message)
        cancel_session(message.chat.id)
        if not updated:
            bot.reply_to(message, "Bunday user topilmadi.")
            return
        db.log_action(
            "user_fee_changed",
            "user",
            actor["id"],
            entity_id=updated["id"],
            amount=0,
            details="Individual fee defaultga qaytdi",
        )
        bot.reply_to(message, f"User uchun individual summa olib tashlandi: {safe(updated['full_name'])}")
        return

    amount = parse_amount(text)
    if amount is None:
        bot.reply_to(message, "Summani son bilan yuboring yoki <code>default</code> deb yozing.")
        return

    updated = db.set_user_monthly_fee_by_tg_id(tg_id, amount)
    actor = ensure_member(message)
    cancel_session(message.chat.id)
    if not updated:
        bot.reply_to(message, "Bunday user topilmadi.")
        return
    db.log_action(
        "user_fee_changed",
        "user",
        actor["id"],
        entity_id=updated["id"],
        amount=amount,
        details="Individual fee yangilandi",
    )

    bot.reply_to(
        message,
        f"User uchun individual summa yangilandi: {safe(updated['full_name'])} -> {format_money(amount)}",
    )


def complete_income_flow(message: Message, member: Any) -> None:
    session = sessions[message.chat.id]
    text = (message.text or "").strip()
    if not text:
        bot.reply_to(message, "Bo'sh matn yubormang.")
        return

    if session["step"] == "title":
        session["data"]["title"] = text
        session["step"] = "amount"
        bot.reply_to(message, "2/4. Kirim summasini yuboring. Faqat son.")
        return

    if session["step"] == "amount":
        amount = parse_amount(text)
        if amount is None:
            bot.reply_to(message, "Summani faqat son bilan kiriting.")
            return
        session["data"]["amount"] = amount
        session["step"] = "receipt"
        bot.reply_to(message, "3/4. Receipt, manba reference yoki link yuboring. Bo'lmasa 0 yozing.")
        return

    if session["step"] == "receipt":
        session["data"]["receipt_ref"] = None if text in {"0", "yoq", "yo'q", "skip"} else text
        session["step"] = "description"
        bot.reply_to(message, "4/4. Qisqa izoh yozing. Bu kirim qayerdan keldi?")
        return

    income = db.add_manual_income(
        title=session["data"]["title"],
        amount=session["data"]["amount"],
        description=text,
        receipt_ref=session["data"].get("receipt_ref"),
        created_by=member["id"],
    )
    cancel_session(message.chat.id)
    bot.reply_to(
        message,
        f"Kirim saqlandi.\n{safe(income['title'])} - {format_money(income['amount'])}\n"
        f"Receipt: {safe(income['receipt_ref'])}\nYangi balans: {format_money(db.get_balance())}",
    )


def complete_announce_flow(message: Message, member: Any) -> None:
    text = (message.text or "").strip()
    if not text:
        bot.reply_to(message, "Bo'sh matn yubormang.")
        return

    sent_count, failed_count = send_announcement_broadcast(member, text)
    db.log_action(
        "announcement_sent",
        "announcement",
        member["id"],
        amount=sent_count,
        details=f"failed={failed_count}",
    )
    cancel_session(message.chat.id)
    bot.reply_to(
        message,
        f"E'lon yuborildi.\nYuborildi: {sent_count}\nYuborilmadi: {failed_count}",
    )


def complete_special_collection_flow(message: Message, member: Any) -> None:
    session = sessions[message.chat.id]
    text = (message.text or "").strip()
    if not text:
        bot.reply_to(message, "Bo'sh matn yubormang.")
        return

    if session["step"] == "title":
        session["data"]["title"] = text
        session["step"] = "amount"
        bot.reply_to(message, "Har bir xodim uchun summani yuboring. Faqat son.")
        return

    if session["step"] == "amount":
        amount = parse_amount(text)
        if amount is None:
            bot.reply_to(message, "Summani faqat son bilan kiriting.")
            return
        session["data"]["amount"] = amount
        session["step"] = "description"
        bot.reply_to(message, "Qisqa izoh yozing. Nima uchun yig'ilmoqda?")
        return

    if session["step"] == "description":
        session["data"]["description"] = text
        session["step"] = "deadline"
        bot.reply_to(message, "Muddatni yozing yoki 0 yuboring.\nMasalan: 2026-04-10 yoki juma kuni")
        return

    deadline = None if text in {"0", "yoq", "yo'q", "skip"} else text
    collection = db.create_special_collection(
        title=session["data"]["title"],
        description=session["data"]["description"],
        per_user_amount=session["data"]["amount"],
        deadline=deadline,
        created_by=member["id"],
    )
    cancel_session(message.chat.id)

    sent_count, failed_count = send_special_collection_broadcast(member, collection)
    bot.reply_to(
        message,
        f"Maxsus yig'im yaratildi.\nID: {collection['id']}\nNomi: {safe(collection['title'])}\n"
        f"Har bir xodim: {format_money(collection['per_user_amount'])}\n"
        f"Xabar yuborildi: {sent_count}\nYuborilmadi: {failed_count}",
    )


def handle_active_session(message: Message, member: Any) -> bool:
    session = sessions.get(message.chat.id)
    if not session:
        return False

    if session["flow"] == "request":
        complete_request_flow(message, member)
        return True

    if session["flow"] == "purchase":
        if not is_admin(member):
            cancel_session(message.chat.id)
            bot.reply_to(message, "Bu oqim faqat admin uchun.")
            return True
        complete_purchase_flow(message, member)
        return True

    if session["flow"] == "set_fee":
        if not is_admin(member):
            cancel_session(message.chat.id)
            bot.reply_to(message, "Bu oqim faqat admin uchun.")
            return True
        complete_set_fee_flow(message)
        return True

    if session["flow"] == "set_user_fee":
        if not is_admin(member):
            cancel_session(message.chat.id)
            bot.reply_to(message, "Bu oqim faqat admin uchun.")
            return True
        complete_set_user_fee_flow(message)
        return True

    if session["flow"] == "income":
        if not is_admin(member):
            cancel_session(message.chat.id)
            bot.reply_to(message, "Bu oqim faqat admin uchun.")
            return True
        complete_income_flow(message, member)
        return True

    if session["flow"] == "announce":
        if not is_admin(member):
            cancel_session(message.chat.id)
            bot.reply_to(message, "Bu oqim faqat admin uchun.")
            return True
        complete_announce_flow(message, member)
        return True

    if session["flow"] == "special_collection":
        if not is_admin(member):
            cancel_session(message.chat.id)
            bot.reply_to(message, "Bu oqim faqat admin uchun.")
            return True
        complete_special_collection_flow(message, member)
        return True

    return False


@bot.message_handler(commands=["start"])
def handle_start(message: Message) -> None:
    member = ensure_member(message)
    if not is_active_member(member) and not is_admin(member):
        bot.reply_to(message, INACTIVE_TEXT)
        return

    greeting = (
        "<b>Jamoa fondi botiga xush kelibsiz.</b>\n"
        f"Joriy oylik yig'im: <b>{format_money(db.get_monthly_fee())}</b>\n"
        "Bu bot orqali yig'im, balans, qo'shimcha kirim va jamoa xaridlari yuritiladi."
    )
    bot.reply_to(message, greeting, reply_markup=build_main_menu(is_admin(member)))
    show_home_panel(message.chat.id, member)


@bot.message_handler(commands=["menu"])
def handle_menu(message: Message) -> None:
    member = ensure_member(message)
    if not is_active_member(member) and not is_admin(member):
        bot.reply_to(message, INACTIVE_TEXT)
        return

    bot.reply_to(
        message,
        "Menyu ochildi.",
        reply_markup=build_main_menu(is_admin(member)),
    )
    show_home_panel(message.chat.id, member)


@bot.message_handler(commands=["help", "helpuser", "helpadmin"])
def handle_help(message: Message) -> None:
    member = ensure_member(message)
    if not is_active_member(member) and not is_admin(member):
        bot.reply_to(message, INACTIVE_TEXT)
        return

    command = (message.text or "").split()[0].lower()
    if command == "/helpuser":
        bot.reply_to(
            message,
            render_user_help_text(),
            reply_markup=build_main_menu(is_admin(member)),
        )
        show_help_panel(message.chat.id, member)
        return

    if command == "/helpadmin":
        if not is_admin(member):
            bot.reply_to(message, "Bu bo'lim faqat adminlar uchun.")
            return
        bot.reply_to(
            message,
            render_admin_help_text(),
            reply_markup=build_main_menu(True),
        )
        show_help_panel(message.chat.id, member)
        return

    lines = [
        "<b>Asosiy komandalar</b>",
        "/start - ro'yxatdan o'tish va menyu olish",
        "/menu - inline menyuni ochish",
        "/dashboard - user dashboard",
        "/help - yordam markazi",
        "/helpuser - user help",
        "/status - joriy oy holatingiz",
        "/balance - jamoa fondi balansi",
        "/request - yangi so'rov yuborish",
        "/cancelrequest <id> - pending so'rovni bekor qilish",
        "/myrequests - o'zingiz yuborgan so'rovlar",
        "/mypayments - to'lovlar tarixingiz",
        "/history - oxirgi xaridlar",
        "/purchases [YYYY-MM] - xaridlar tarixi",
        "/purchase <id> - bitta xarid kartasi",
        "/incomeview <id> - bitta kirim kartasi",
        "/requestview <id> - bitta so'rov kartasi",
        "/findpurchase <matn> - xarid qidirish",
        "/findrequest <matn> - so'rov qidirish",
        "/transparency [YYYY-MM] - ochiq hisobot",
        "/coverage [YYYY-MM] - coverage report",
        "/incomes - kirimlar tarixi",
        "/categories - kategoriya statistikasi",
        "/trend - 6 oylik trend",
        "/transactions - oxirgi tranzaksiyalar",
        "/specials - maxsus yig'imlar ro'yxati",
        "/cancel - aktiv jarayonni to'xtatish",
    ]

    if is_admin(member):
        lines.extend(
            [
                "",
                "<b>Admin komandalar</b>",
                "/adminpanel - admin dashboard",
                "/helpadmin - admin help",
                "/collect - pending xodimlarga yig'im xabarini yuborish",
                "/pay [YYYY-MM] - xodim to'lovini tasdiqlash",
                "/unpay <tg_id> [YYYY-MM] - to'lovni qayta pending qilish",
                "/queue - sotib olish navbati",
                "/overdue - muddati o'tgan so'rovlar",
                "/reopenrequest <id> - rejected/cancelled so'rovni qayta ochish",
                "/setlowbalance <amount|off> - low balance threshold",
                "/setflaglimit <amount|off> - katta xarid threshold",
                "/audit [limit] - audit log",
                "/flags [YYYY-MM] - shubhali xaridlar",
                "/needsreceipt [YYYY-MM] - receipt yo'q xaridlar",
                "/vendors [YYYY-MM] - vendor report",
                "/requesters [YYYY-MM] - requester report",
                "/aging - open request yoshi",
                "/unlinked [YYYY-MM] - so'rovga bog'lanmagan xaridlar",
                "/specialcreate - maxsus yig'im ochish",
                "/specialpay <id> - maxsus yig'im uchun to'lov belgilash",
                "/specialreport <id> - maxsus yig'im hisobotini ko'rish",
                "/specialclose <id> - maxsus yig'imni yopish",
                "/income - qo'shimcha kirim qo'shish",
                "/expense - fondan xarid qo'shish",
                "/announce - aktiv userlarga e'lon yuborish",
                "/user <tg_id> - bitta user kartasi",
                "/users - xodimlar ro'yxati",
                "/pending [YYYY-MM] - to'lamaganlar ro'yxati",
                "/requests [status|all] - so'rovlarni filtrlab ko'rish",
                "/report [YYYY-MM] - oylik hisobot",
                "/setfee - oylik summani o'zgartirish",
                "/setuserfee <tg_id> <amount|default> - user uchun individual summa",
                "/activate <tg_id> - userni aktiv qilish",
                "/deactivate <tg_id> - userni inactive qilish",
                "/setrole <tg_id> <admin|user> - rolni almashtirish",
            ]
        )

    bot.reply_to(message, "\n".join(lines), reply_markup=build_main_menu(is_admin(member)))
    show_help_panel(message.chat.id, member)


@bot.message_handler(commands=["dashboard"])
def handle_dashboard(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_dashboard_text(member), reply_markup=build_main_menu(is_admin(member)))
    show_user_panel(message.chat.id, member)


@bot.message_handler(commands=["adminpanel"])
def handle_adminpanel(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    bot.reply_to(message, render_admin_dashboard_text(admin), reply_markup=build_main_menu(True))
    show_admin_panel(message.chat.id, admin)


@bot.message_handler(commands=["cancel"])
def handle_cancel(message: Message) -> None:
    cancel_session(message.chat.id)
    member = ensure_member(message)
    if not is_active_member(member) and not is_admin(member):
        bot.reply_to(message, INACTIVE_TEXT)
        return

    bot.reply_to(
        message,
        "Aktiv jarayon bekor qilindi.",
        reply_markup=build_main_menu(is_admin(member)),
    )
    show_home_panel(message.chat.id, member)


@bot.message_handler(commands=["status"])
def handle_status(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_status_text(member))


@bot.message_handler(commands=["balance"])
def handle_balance(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_balance_text())


@bot.message_handler(commands=["history"])
def handle_history(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_purchases_text())


@bot.message_handler(commands=["purchases"])
def handle_purchases(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    reply_with_period_render(message, render_purchases_text, "Format: /purchases yoki /purchases YYYY-MM")


@bot.message_handler(commands=["transparency"])
def handle_transparency(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    reply_with_period_render(message, render_transparency_text, "Format: /transparency yoki /transparency YYYY-MM")


@bot.message_handler(commands=["coverage"])
def handle_coverage(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    reply_with_period_render(message, render_coverage_text, "Format: /coverage yoki /coverage YYYY-MM")


@bot.message_handler(commands=["purchase"])
def handle_purchase_detail(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    purchase_id = parse_required_int_argument(message, "Format: /purchase <id>")
    if purchase_id is INVALID_ARGUMENT:
        return
    bot.reply_to(message, render_purchase_detail_text(purchase_id))


@bot.message_handler(commands=["incomeview"])
def handle_income_detail(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    income_id = parse_required_int_argument(message, "Format: /incomeview <id>")
    if income_id is INVALID_ARGUMENT:
        return
    bot.reply_to(message, render_income_detail_text(income_id))


@bot.message_handler(commands=["requestview"])
def handle_requestview(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    request_id = parse_required_int_argument(message, "Format: /requestview <id>")
    if request_id is INVALID_ARGUMENT:
        return
    request_row = db.get_request(request_id)
    if not request_row:
        bot.reply_to(message, "Bunday so'rov topilmadi.")
        return
    if not is_admin(member) and request_row["user_id"] != member["id"]:
        bot.reply_to(message, "Bu so'rov sizga tegishli emas.")
        return
    bot.reply_to(message, render_request_text(request_row))


@bot.message_handler(commands=["findpurchase"])
def handle_findpurchase(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    query = parse_required_text_argument(message, "Format: /findpurchase <matn>")
    if query is INVALID_ARGUMENT:
        return
    bot.reply_to(message, render_purchase_search_text(query))


@bot.message_handler(commands=["findrequest"])
def handle_findrequest(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    query = parse_required_text_argument(message, "Format: /findrequest <matn>")
    if query is INVALID_ARGUMENT:
        return
    bot.reply_to(message, render_request_search_text(query, member))


@bot.message_handler(commands=["transactions"])
def handle_transactions(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_transactions_text())


@bot.message_handler(commands=["request"])
def handle_request(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    start_request_flow(message.chat.id)


@bot.message_handler(commands=["cancelrequest"])
def handle_cancelrequest(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    request_id = parse_required_int_argument(message, "Format: /cancelrequest <id>")
    if request_id is INVALID_ARGUMENT:
        return
    request_row = db.get_request(request_id)
    if not request_row or request_row["user_id"] != member["id"]:
        bot.reply_to(message, "Bu ID sizga tegishli so'rov emas.")
        return

    if request_row["status"] != "pending":
        bot.reply_to(message, "Faqat pending so'rovni bekor qilish mumkin.")
        return

    cancelled = db.cancel_request(request_id, member["id"])
    bot.reply_to(message, f"So'rov bekor qilindi: #{cancelled['id']} {safe(cancelled['title'])}")
    notify_admins(
        f"<b>So'rov bekor qilindi</b>\n"
        f"Xodim: <b>{user_display_name(member)}</b>\n"
        f"So'rov: <b>#{cancelled['id']} {safe(cancelled['title'])}</b>"
    )


@bot.message_handler(commands=["myrequests"])
def handle_myrequests(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_my_requests_text(member))


@bot.message_handler(commands=["mypayments"])
def handle_mypayments(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_payment_history_text(member))


@bot.message_handler(commands=["specials"])
def handle_specials(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_specials_text(member))
    show_specials_panel(message.chat.id, member)


@bot.message_handler(commands=["pay"])
def handle_pay(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split(maxsplit=1)
    period = db.current_period()
    if len(parts) == 2:
        parsed = parse_period(parts[1].strip())
        if not parsed:
            bot.reply_to(message, "Format: /pay yoki /pay YYYY-MM")
            return
        period = parsed

    send_payment_board(message.chat.id, period)


@bot.message_handler(commands=["collect"])
def handle_collect(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    period = db.current_period()
    pending_users = db.list_pending_users_with_status(period)
    if not pending_users:
        bot.reply_to(message, "Joriy oy uchun yig'im yuboriladigan pending xodimlar yo'q.")
        return

    sent_count, failed_count = send_collection_broadcast(admin, period)
    db.log_action(
        "collection_broadcast_sent",
        "collection",
        admin["id"],
        amount=sent_count,
        details=f"period={period} | failed={failed_count}",
    )
    if sent_count == 0 and failed_count == 0:
        bot.reply_to(message, "Yig'im yuboriladigan boshqa pending xodim topilmadi.")
        return

    bot.reply_to(
        message,
        f"Yig'im xabari yuborildi.\nOy: {period_label(period)}\nYuborildi: {sent_count}\nYuborilmadi: {failed_count}",
    )


@bot.message_handler(commands=["queue"])
def handle_queue(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    bot.reply_to(message, render_purchase_hub_text())
    show_purchase_hub(message.chat.id)


@bot.message_handler(commands=["overdue"])
def handle_overdue(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_overdue_text(member))
    if is_admin(member):
        send_requests_list(message.chat.id, "overdue", "overdue")


@bot.message_handler(commands=["reopenrequest"])
def handle_reopenrequest(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    request_id = parse_required_int_argument(message, "Format: /reopenrequest <id>")
    if request_id is INVALID_ARGUMENT:
        return
    current = db.get_request(request_id)
    if not current:
        bot.reply_to(message, "So'rov topilmadi.")
        return
    if current["status"] not in {"rejected", "cancelled"}:
        bot.reply_to(message, "Faqat rejected yoki cancelled so'rovni qayta ochish mumkin.")
        return

    reopened = db.reopen_request(request_id, admin["id"])
    bot.reply_to(message, f"So'rov qayta ochildi: #{reopened['id']} {safe(reopened['title'])}")
    try:
        bot.send_message(
            reopened["tg_id"],
            f"Siz yuborgan #{reopened['id']} so'rov qayta ochildi va pending holatga qaytdi.",
        )
    except ApiTelegramException:
        logging.warning("User %s ga reopen habari yuborilmadi", reopened["tg_id"])


@bot.message_handler(commands=["setlowbalance"])
def handle_setlowbalance(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split()
    if len(parts) != 2:
        bot.reply_to(message, "Format: /setlowbalance <amount|off>")
        return

    raw = parts[1].lower()
    if raw == "off":
        db.set_low_balance_threshold(0)
        db.log_action("low_balance_threshold_changed", "setting", admin["id"], amount=0, details="Low balance off")
        bot.reply_to(message, "Low balance threshold o'chirildi.")
        return

    amount = parse_amount(parts[1])
    if amount is None:
        bot.reply_to(message, "Summani son bilan yuboring yoki off deb yozing.")
        return

    db.set_low_balance_threshold(amount)
    db.log_action(
        "low_balance_threshold_changed",
        "setting",
        admin["id"],
        amount=amount,
        details="Low balance threshold yangilandi",
    )
    bot.reply_to(message, f"Low balance threshold yangilandi: {format_money(amount)}")


@bot.message_handler(commands=["setflaglimit"])
def handle_setflaglimit(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split()
    if len(parts) != 2:
        bot.reply_to(message, "Format: /setflaglimit <amount|off>")
        return

    raw = parts[1].lower()
    if raw == "off":
        db.set_large_purchase_threshold(0)
        db.log_action("large_purchase_threshold_changed", "setting", admin["id"], amount=0, details="Large purchase off")
        bot.reply_to(message, "Katta xarid threshold o'chirildi.")
        return

    amount = parse_amount(parts[1])
    if amount is None:
        bot.reply_to(message, "Summani son bilan yuboring yoki off deb yozing.")
        return

    db.set_large_purchase_threshold(amount)
    db.log_action(
        "large_purchase_threshold_changed",
        "setting",
        admin["id"],
        amount=amount,
        details="Katta xarid threshold yangilandi",
    )
    bot.reply_to(message, f"Katta xarid threshold yangilandi: {format_money(amount)}")


@bot.message_handler(commands=["audit"])
def handle_audit(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    limit = parse_optional_limit_argument(message, "Format: /audit yoki /audit 20")
    if limit is INVALID_ARGUMENT:
        return
    bot.reply_to(message, render_audit_text(limit))


@bot.message_handler(commands=["flags"])
def handle_flags(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    reply_with_period_render(message, render_flags_text, "Format: /flags yoki /flags YYYY-MM")


@bot.message_handler(commands=["needsreceipt"])
def handle_needsreceipt(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    reply_with_period_render(message, render_missing_receipts_text, "Format: /needsreceipt yoki /needsreceipt YYYY-MM")


@bot.message_handler(commands=["vendors"])
def handle_vendors(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    reply_with_period_render(message, render_vendor_spending_text, "Format: /vendors yoki /vendors YYYY-MM")


@bot.message_handler(commands=["requesters"])
def handle_requesters(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    reply_with_period_render(message, render_requesters_text, "Format: /requesters yoki /requesters YYYY-MM")


@bot.message_handler(commands=["aging"])
def handle_aging(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    bot.reply_to(message, render_request_aging_text())


@bot.message_handler(commands=["unlinked"])
def handle_unlinked(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    reply_with_period_render(message, render_unlinked_purchases_text, "Format: /unlinked yoki /unlinked YYYY-MM")


@bot.message_handler(commands=["specialcreate"])
def handle_specialcreate(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    start_special_collection_flow(message.chat.id)


@bot.message_handler(commands=["specialpay"])
def handle_specialpay(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    collection_id = parse_required_int_argument(message, "Format: /specialpay <id>")
    if collection_id is INVALID_ARGUMENT:
        return

    send_special_payment_board(message.chat.id, collection_id)


@bot.message_handler(commands=["specialreport"])
def handle_specialreport(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    collection_id = parse_required_int_argument(message, "Format: /specialreport <id>")
    if collection_id is INVALID_ARGUMENT:
        return

    bot.reply_to(message, render_special_report_text(collection_id))


@bot.message_handler(commands=["specialclose"])
def handle_specialclose(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    collection_id = parse_required_int_argument(message, "Format: /specialclose <id>")
    if collection_id is INVALID_ARGUMENT:
        return

    closed = db.close_special_collection(collection_id, closed_by=admin["id"])
    if not closed:
        bot.reply_to(message, "Bunday maxsus yig'im topilmadi.")
        return

    bot.reply_to(
        message,
        f"Maxsus yig'im yopildi.\nID: {closed['id']}\nNomi: {safe(closed['title'])}",
    )


@bot.message_handler(commands=["income"])
def handle_income(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    start_income_flow(message.chat.id)


@bot.message_handler(commands=["incomes"])
def handle_incomes(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    reply_with_period_render(message, render_incomes_text, "Format: /incomes yoki /incomes YYYY-MM")


@bot.message_handler(commands=["expense"])
def handle_expense(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    bot.reply_to(message, render_purchase_hub_text())
    show_purchase_hub(message.chat.id)


@bot.message_handler(commands=["announce"])
def handle_announce(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    start_announce_flow(message.chat.id)


@bot.message_handler(commands=["categories"])
def handle_categories(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    reply_with_period_render(message, render_categories_text, "Format: /categories yoki /categories YYYY-MM")


@bot.message_handler(commands=["trend"])
def handle_trend(message: Message) -> None:
    member = require_active_member(message)
    if not member:
        return
    bot.reply_to(message, render_trend_text())


@bot.message_handler(commands=["users"])
def handle_users(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    bot.reply_to(message, render_users_text())
    show_users_browser(message.chat.id)


@bot.message_handler(commands=["user"])
def handle_user(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    tg_id = parse_required_int_argument(message, "Format: /user <tg_id>")
    if tg_id is INVALID_ARGUMENT:
        return

    target_user = db.get_user_by_tg_id(tg_id)
    if not target_user:
        bot.reply_to(message, "Bunday user topilmadi.")
        return

    bot.reply_to(message, render_user_detail_text(target_user))


@bot.message_handler(commands=["pending"])
def handle_pending(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    reply_with_period_render(message, render_pending_text, "Format: /pending yoki /pending YYYY-MM")


@bot.message_handler(commands=["requests"])
def handle_requests(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split(maxsplit=1)
    status = "pending"
    status_label = "pending"
    if len(parts) == 2:
        normalized = normalize_request_status(parts[1])
        if normalized == "invalid":
            bot.reply_to(message, "Format: /requests yoki /requests pending|approved|rejected|completed|cancelled|overdue|all")
            return
        status = normalized
        status_label = parts[1].strip()

    send_requests_list(message.chat.id, status, status_label)
    show_requests_panel(message.chat.id)


@bot.message_handler(commands=["report"])
def handle_report(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    period = parse_optional_period_argument(message, "Format: /report yoki /report YYYY-MM")
    if period is INVALID_ARGUMENT:
        return
    bot.reply_to(message, render_report_text(period))
    show_reports_panel(message.chat.id)


@bot.message_handler(commands=["setfee"])
def handle_setfee(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return
    start_set_fee_flow(message.chat.id)


@bot.message_handler(commands=["setuserfee"])
def handle_setuserfee(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split()
    if len(parts) != 3:
        bot.reply_to(message, "Format: /setuserfee <tg_id> <amount|default>")
        return

    try:
        tg_id = int(parts[1])
    except ValueError:
        bot.reply_to(message, "tg_id faqat son bo'lishi kerak.")
        return

    if parts[2].lower() == "default":
        updated = db.set_user_monthly_fee_by_tg_id(tg_id, None)
        if not updated:
            bot.reply_to(message, "Bunday user topilmadi.")
            return
        db.log_action(
            "user_fee_changed",
            "user",
            admin["id"],
            entity_id=updated["id"],
            amount=0,
            details="Individual fee defaultga qaytdi",
        )
        bot.reply_to(message, f"User uchun individual summa olib tashlandi: {safe(updated['full_name'])}")
        return

    amount = parse_amount(parts[2])
    if amount is None:
        bot.reply_to(message, "Summani son bilan yuboring yoki default deb yozing.")
        return

    updated = db.set_user_monthly_fee_by_tg_id(tg_id, amount)
    if not updated:
        bot.reply_to(message, "Bunday user topilmadi.")
        return
    db.log_action(
        "user_fee_changed",
        "user",
        admin["id"],
        entity_id=updated["id"],
        amount=amount,
        details="Individual fee yangilandi",
    )

    bot.reply_to(
        message,
        f"User uchun individual summa o'rnatildi: {safe(updated['full_name'])} -> {format_money(amount)}",
    )


@bot.message_handler(commands=["unpay"])
def handle_unpay(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split()
    if len(parts) not in {2, 3}:
        bot.reply_to(message, "Format: /unpay <tg_id> [YYYY-MM]")
        return

    try:
        tg_id = int(parts[1])
    except ValueError:
        bot.reply_to(message, "tg_id faqat son bo'lishi kerak.")
        return

    period = db.current_period()
    if len(parts) == 3:
        parsed = parse_period(parts[2])
        if not parsed:
            bot.reply_to(message, "Period formati noto'g'ri. Misol: 2026-03")
            return
        period = parsed

    target_user = db.get_user_by_tg_id(tg_id)
    if not target_user:
        bot.reply_to(message, "Bunday user topilmadi.")
        return

    contribution = db.get_user_contribution(target_user["id"], period)
    if not contribution or contribution["status"] != "paid":
        bot.reply_to(message, "Bu user uchun ko'rsatilgan oyda paid to'lov topilmadi.")
        return

    updated = db.unmark_contribution_paid(target_user["id"], period, changed_by=admin["id"])
    bot.reply_to(
        message,
        f"To'lov pending holatga qaytarildi.\nUser: {safe(updated['full_name'])}\nOy: {period_label(period)}",
    )

    try:
        bot.send_message(
            updated["tg_id"],
            f"Sizning {period_label(period)} bo'yicha to'lovingiz pending holatga qaytarildi.",
        )
    except ApiTelegramException:
        logging.warning("User %s ga unpay habari yuborilmadi", updated["tg_id"])

@bot.message_handler(commands=["activate"])
def handle_activate(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split()
    if len(parts) != 2:
        bot.reply_to(message, "Format: /activate <tg_id>")
        return

    try:
        tg_id = int(parts[1])
    except ValueError:
        bot.reply_to(message, "tg_id faqat son bo'lishi kerak.")
        return

    updated = db.set_user_active_by_tg_id(tg_id, True)
    if not updated:
        bot.reply_to(message, "Bu tg_id bilan user topilmadi. Avval user /start qilishi kerak.")
        return

    db.log_action("user_activated", "user", admin["id"], entity_id=updated["id"], details="User aktiv qilindi")
    bot.reply_to(message, f"User aktiv qilindi: {safe(updated['full_name'])} ({tg_id})")


@bot.message_handler(commands=["deactivate"])
def handle_deactivate(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split()
    if len(parts) != 2:
        bot.reply_to(message, "Format: /deactivate <tg_id>")
        return

    try:
        tg_id = int(parts[1])
    except ValueError:
        bot.reply_to(message, "tg_id faqat son bo'lishi kerak.")
        return

    target = db.get_user_by_tg_id(tg_id)
    if not target:
        bot.reply_to(message, "Bu tg_id bilan user topilmadi.")
        return

    if target["role"] == "admin" or tg_id in config.admin_ids:
        bot.reply_to(message, "Admin userni inactive qilib bo'lmaydi.")
        return

    updated = db.set_user_active_by_tg_id(tg_id, False)
    db.log_action("user_deactivated", "user", admin["id"], entity_id=updated["id"], details="User inactive qilindi")
    bot.reply_to(message, f"User inactive qilindi: {safe(updated['full_name'])} ({tg_id})")


@bot.message_handler(commands=["setrole"])
def handle_setrole(message: Message) -> None:
    admin = require_admin(message)
    if not admin:
        return

    parts = (message.text or "").split()
    if len(parts) != 3 or parts[2] not in {"admin", "user"}:
        bot.reply_to(message, "Format: /setrole <tg_id> <admin|user>")
        return

    try:
        tg_id = int(parts[1])
    except ValueError:
        bot.reply_to(message, "tg_id faqat son bo'lishi kerak.")
        return

    changed = db.set_role_by_tg_id(tg_id, parts[2])
    if not changed:
        bot.reply_to(message, "Bu tg_id bilan user topilmadi. Avval user /start qilishi kerak.")
        return

    target = db.get_user_by_tg_id(tg_id)
    if target:
        db.log_action("user_role_changed", "user", admin["id"], entity_id=target["id"], details=f"role={parts[2]}")
    bot.reply_to(message, f"Rol yangilandi: {tg_id} -> {parts[2]}")


@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call: CallbackQuery) -> None:
    member = ensure_member_from_user(call.from_user)

    if not is_active_member(member) and not is_admin(member):
        bot.answer_callback_query(call.id, INACTIVE_TEXT)
        return

    if call.data == "nav:home":
        bot.answer_callback_query(call.id)
        show_home_panel(call.message.chat.id, member, message_id=call.message.message_id)
        return

    if call.data == "nav:user":
        bot.answer_callback_query(call.id)
        show_user_panel(call.message.chat.id, member, message_id=call.message.message_id)
        return

    if call.data == "nav:admin":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id)
        show_admin_panel(call.message.chat.id, member, message_id=call.message.message_id)
        return

    if call.data == "nav:help":
        bot.answer_callback_query(call.id)
        show_help_panel(call.message.chat.id, member, message_id=call.message.message_id)
        return

    if call.data == "nav:help:user":
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_user_help_text(),
            reply_markup=build_result_keyboard("nav:help", is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data == "nav:help:admin":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_admin_help_text(),
            reply_markup=build_result_keyboard("nav:help", True),
            message_id=call.message.message_id,
        )
        return

    if call.data == "nav:reports":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id)
        show_reports_panel(call.message.chat.id, message_id=call.message.message_id)
        return

    if call.data == "nav:requests":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id)
        show_requests_panel(call.message.chat.id, message_id=call.message.message_id)
        return

    if call.data == "nav:purchases":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id)
        show_purchase_hub(call.message.chat.id, message_id=call.message.message_id)
        return

    if call.data == "nav:users":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id)
        show_users_browser(call.message.chat.id, message_id=call.message.message_id)
        return

    if call.data == "nav:specials":
        bot.answer_callback_query(call.id)
        show_specials_panel(call.message.chat.id, member, message_id=call.message.message_id)
        return

    if call.data == "act:dashboard":
        bot.answer_callback_query(call.id)
        show_user_panel(call.message.chat.id, member, message_id=call.message.message_id)
        return

    if call.data == "act:status":
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_status_text(member),
            reply_markup=build_result_keyboard("nav:user", is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data == "act:balance":
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_balance_text(),
            reply_markup=build_result_keyboard("nav:user", is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data == "act:request":
        bot.answer_callback_query(call.id, "So'rov yuborish boshlandi.")
        start_request_flow(call.message.chat.id)
        return

    if call.data == "act:myrequests":
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_my_requests_text(member),
            reply_markup=build_result_keyboard("nav:user", is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data == "act:mypayments":
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_payment_history_text(member),
            reply_markup=build_result_keyboard("nav:user", is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data == "act:history":
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_purchases_text(),
            reply_markup=build_result_keyboard("nav:user", is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data == "act:transactions":
        back_callback = "nav:admin" if is_admin(member) else "nav:user"
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_transactions_text(),
            reply_markup=build_result_keyboard(back_callback, is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data.startswith("act:incomes:"):
        _, _, period_key = call.data.split(":")
        back_callback = "nav:admin" if is_admin(member) else "nav:user"
        send_period_callback_result(call, period_key, render_incomes_text, back_callback, is_admin(member))
        return

    if call.data.startswith("act:categories:"):
        _, _, period_key = call.data.split(":")
        back_callback = "nav:admin" if is_admin(member) else "nav:user"
        send_period_callback_result(call, period_key, render_categories_text, back_callback, is_admin(member))
        return

    if call.data == "act:trend":
        back_callback = "nav:admin" if is_admin(member) else "nav:user"
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_trend_text(),
            reply_markup=build_result_keyboard(back_callback, is_admin(member)),
            message_id=call.message.message_id,
        )
        return

    if call.data == "act:collect":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return

        period = db.current_period()
        pending_users = db.list_pending_users_with_status(period)
        if not pending_users:
            bot.answer_callback_query(call.id, "Pending xodim yo'q.")
            return

        sent_count, failed_count = send_collection_broadcast(member, period)
        db.log_action(
            "collection_broadcast_sent",
            "collection",
            member["id"],
            amount=sent_count,
            details=f"period={period} | failed={failed_count}",
        )
        bot.answer_callback_query(call.id, "Yig'im yuborildi.")
        send_or_edit_message(
            call.message.chat.id,
            f"Yig'im xabari yuborildi.\nOy: {period_label(period)}\nYuborildi: {sent_count}\nYuborilmadi: {failed_count}",
            reply_markup=build_result_keyboard("nav:admin", True),
            message_id=call.message.message_id,
        )
        return

    if call.data.startswith("act:pay:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        period = db.current_period() if period_key == "cur" else previous_period()
        bot.answer_callback_query(call.id)
        send_payment_board(call.message.chat.id, period, message_id=call.message.message_id)
        return

    if call.data.startswith("act:report:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        send_period_callback_result(call, period_key, render_report_text, "nav:reports", True)
        return

    if call.data.startswith("act:transparency:"):
        _, _, period_key = call.data.split(":")
        back_callback = "nav:reports" if is_admin(member) else "nav:user"
        send_period_callback_result(call, period_key, render_transparency_text, back_callback, is_admin(member))
        return

    if call.data.startswith("act:coverage:"):
        _, _, period_key = call.data.split(":")
        back_callback = "nav:reports" if is_admin(member) else "nav:user"
        send_period_callback_result(call, period_key, render_coverage_text, back_callback, is_admin(member))
        return

    if call.data.startswith("act:pending:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        send_period_callback_result(call, period_key, render_pending_text, "nav:reports", True)
        return

    if call.data.startswith("act:flags:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        send_period_callback_result(call, period_key, render_flags_text, "nav:reports", True)
        return

    if call.data.startswith("act:needsreceipt:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        send_period_callback_result(call, period_key, render_missing_receipts_text, "nav:reports", True)
        return

    if call.data.startswith("act:vendors:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        send_period_callback_result(call, period_key, render_vendor_spending_text, "nav:reports", True)
        return

    if call.data.startswith("act:requesters:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        send_period_callback_result(call, period_key, render_requesters_text, "nav:reports", True)
        return

    if call.data.startswith("act:unlinked:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        _, _, period_key = call.data.split(":")
        send_period_callback_result(call, period_key, render_unlinked_purchases_text, "nav:reports", True)
        return

    if call.data == "act:aging":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        send_callback_result(call, render_request_aging_text(), "nav:reports", True)
        return

    if call.data == "act:audit":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        send_callback_result(call, render_audit_text(), "nav:reports", True)
        return

    if call.data.startswith("act:requests:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        status = call.data.split(":")[2]
        normalized = normalize_request_status(status)
        count = send_requests_list(call.message.chat.id, normalized, status)
        bot.answer_callback_query(call.id, f"{count} ta so'rov yuborildi.")
        show_requests_panel(call.message.chat.id, message_id=call.message.message_id)
        return

    if call.data == "act:overdue":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id)
        send_or_edit_message(
            call.message.chat.id,
            render_overdue_text(),
            reply_markup=build_result_keyboard("nav:reports", True),
            message_id=call.message.message_id,
        )
        return

    if call.data == "act:income":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id, "Kirim qo'shish boshlandi.")
        start_income_flow(call.message.chat.id)
        return

    if call.data == "act:expense":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id, "Manual xarid boshlandi.")
        start_purchase_flow(call.message.chat.id)
        return

    if call.data == "act:announce":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id, "E'lon yuborish boshlandi.")
        start_announce_flow(call.message.chat.id)
        return

    if call.data == "act:specialcreate":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id, "Maxsus yig'im yaratish boshlandi.")
        start_special_collection_flow(call.message.chat.id)
        return

    if call.data == "act:setfee":
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        bot.answer_callback_query(call.id, "Oylik summa o'zgartirish boshlandi.")
        start_set_fee_flow(call.message.chat.id)
        return

    if call.data.startswith("usr:view:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        tg_id = int(call.data.split(":")[2])
        bot.answer_callback_query(call.id)
        show_user_management_panel(call.message.chat.id, tg_id, message_id=call.message.message_id)
        return

    if call.data.startswith("usr:active:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        tg_id = int(call.data.split(":")[2])
        target = db.get_user_by_tg_id(tg_id)
        if not target:
            bot.answer_callback_query(call.id, "User topilmadi.")
            return
        if target["role"] == "admin" or tg_id in config.admin_ids:
            bot.answer_callback_query(call.id, "Adminni inactive qilib bo'lmaydi.")
            return
        updated = db.set_user_active_by_tg_id(tg_id, not bool(target["is_active"]))
        db.log_action(
            "user_activated" if updated["is_active"] else "user_deactivated",
            "user",
            member["id"],
            entity_id=updated["id"],
            details="Inline user holati yangilandi",
        )
        bot.answer_callback_query(call.id, f"{updated['full_name']} holati yangilandi.")
        show_user_management_panel(call.message.chat.id, tg_id, message_id=call.message.message_id)
        return

    if call.data.startswith("usr:role:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        tg_id = int(call.data.split(":")[2])
        target = db.get_user_by_tg_id(tg_id)
        if not target:
            bot.answer_callback_query(call.id, "User topilmadi.")
            return
        next_role = "user" if target["role"] == "admin" else "admin"
        db.set_role_by_tg_id(tg_id, next_role)
        db.log_action("user_role_changed", "user", member["id"], entity_id=target["id"], details=f"role={next_role}")
        bot.answer_callback_query(call.id, f"Rol yangilandi: {next_role}")
        show_user_management_panel(call.message.chat.id, tg_id, message_id=call.message.message_id)
        return

    if call.data.startswith("usr:fee:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        tg_id = int(call.data.split(":")[2])
        bot.answer_callback_query(call.id, "Fee sozlash boshlandi.")
        start_set_user_fee_flow(call.message.chat.id, tg_id)
        return

    if call.data.startswith("usr:unpay:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        tg_id = int(call.data.split(":")[2])
        target_user = db.get_user_by_tg_id(tg_id)
        if not target_user:
            bot.answer_callback_query(call.id, "User topilmadi.")
            return
        period = db.current_period()
        contribution = db.get_user_contribution(target_user["id"], period)
        if not contribution or contribution["status"] != "paid":
            bot.answer_callback_query(call.id, "Paid to'lov topilmadi.")
            return
        updated = db.unmark_contribution_paid(target_user["id"], period, changed_by=member["id"])
        bot.answer_callback_query(call.id, "To'lov pending qilindi.")
        show_user_management_panel(call.message.chat.id, tg_id, message_id=call.message.message_id)
        try:
            bot.send_message(
                updated["tg_id"],
                f"Sizning {period_label(period)} bo'yicha to'lovingiz pending holatga qaytarildi.",
            )
        except ApiTelegramException:
            logging.warning("User %s ga unpay habari yuborilmadi", updated["tg_id"])
        return

    if call.data.startswith("spc:view:"):
        collection_id = int(call.data.split(":")[2])
        bot.answer_callback_query(call.id)
        show_special_collection_panel(call.message.chat.id, member, collection_id, message_id=call.message.message_id)
        return

    if call.data.startswith("spc:report:"):
        collection_id = int(call.data.split(":")[2])
        bot.answer_callback_query(call.id)
        show_special_collection_panel(call.message.chat.id, member, collection_id, message_id=call.message.message_id)
        return

    if call.data.startswith("spc:pay:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        collection_id = int(call.data.split(":")[2])
        bot.answer_callback_query(call.id)
        send_special_payment_board(call.message.chat.id, collection_id, message_id=call.message.message_id)
        return

    if call.data.startswith("spc:close:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return
        collection_id = int(call.data.split(":")[2])
        closed = db.close_special_collection(collection_id, closed_by=member["id"])
        if not closed:
            bot.answer_callback_query(call.id, "Yig'im topilmadi.")
            return
        bot.answer_callback_query(call.id, "Maxsus yig'im yopildi.")
        show_special_collection_panel(call.message.chat.id, member, collection_id, message_id=call.message.message_id)
        return

    if call.data.startswith("pay:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return

        _, user_id_raw, period = call.data.split(":")
        user_id = int(user_id_raw)
        current = db.get_user_contribution(user_id, period)
        if current and current["status"] == "paid":
            bot.answer_callback_query(call.id, "Bu xodim uchun to'lov allaqachon tasdiqlangan.")
            send_payment_board(call.message.chat.id, period, message_id=call.message.message_id)
            return

        contribution = db.mark_contribution_paid(user_id, period, member["id"])
        bot.answer_callback_query(call.id, f"{contribution['full_name']} uchun to'lov belgilandi.")
        send_payment_board(call.message.chat.id, period, message_id=call.message.message_id)

        try:
            bot.send_message(
                contribution["tg_id"],
                f"Sizning {period_label(period)} uchun to'lovingiz tasdiqlandi.\nSumma: {format_money(contribution['amount'])}",
            )
        except ApiTelegramException:
            logging.warning("User %s ga to'lov habari yuborilmadi", contribution["tg_id"])
        return

    if call.data.startswith("spay:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return

        _, collection_id_raw, user_id_raw = call.data.split(":")
        collection_id = int(collection_id_raw)
        user_id = int(user_id_raw)

        collection = db.get_special_collection(collection_id)
        if not collection:
            bot.answer_callback_query(call.id, "Maxsus yig'im topilmadi.")
            return

        payment = db.get_special_collection_payment(collection_id, user_id)
        if not payment:
            bot.answer_callback_query(call.id, "Bu user uchun yozuv topilmadi.")
            return

        if payment["status"] == "paid":
            bot.answer_callback_query(call.id, "Bu user allaqachon to'lagan.")
            send_special_payment_board(call.message.chat.id, collection_id, message_id=call.message.message_id)
            return

        updated = db.mark_special_collection_paid(collection_id, user_id, member["id"])
        if not updated:
            bot.answer_callback_query(call.id, "To'lovni yangilab bo'lmadi.")
            return

        bot.answer_callback_query(call.id, f"{updated['full_name']} uchun to'lov belgilandi.")
        send_special_payment_board(call.message.chat.id, collection_id, message_id=call.message.message_id)

        try:
            bot.send_message(
                updated["tg_id"],
                f"Sizning maxsus yig'im bo'yicha to'lovingiz tasdiqlandi.\n"
                f"Yig'im: {safe(collection['title'])}\n"
                f"Summa: {format_money(updated['amount'])}",
            )
        except ApiTelegramException:
            logging.warning("User %s ga maxsus yig'im to'lovi habari yuborilmadi", updated["tg_id"])
        return

    if call.data.startswith("request:"):
        if not is_admin(member):
            bot.answer_callback_query(call.id, "Bu amal faqat admin uchun.")
            return

        _, action, request_id_raw = call.data.split(":")
        request_id = int(request_id_raw)
        current = db.get_request(request_id)
        if not current:
            bot.answer_callback_query(call.id, "So'rov topilmadi.")
            return

        if action == "view":
            bot.answer_callback_query(call.id)
            send_or_edit_message(
                call.message.chat.id,
                render_request_text(current),
                reply_markup=build_request_detail_panel(current),
                message_id=call.message.message_id,
            )
            return

        if action == "buy":
            if current["status"] != "approved":
                bot.answer_callback_query(call.id, "Faqat approved so'rovni xaridga o'tkazish mumkin.")
                return
            bot.answer_callback_query(call.id, "So'rovdan xarid qilish boshlandi.")
            start_purchase_flow(call.message.chat.id, current)
            return

        if action == "reopen":
            if current["status"] not in {"rejected", "cancelled"}:
                bot.answer_callback_query(call.id, "Bu so'rovni qayta ochib bo'lmaydi.")
                return
            reopened = db.reopen_request(request_id, member["id"])
            bot.answer_callback_query(call.id, "So'rov qayta ochildi.")
            send_or_edit_message(
                call.message.chat.id,
                render_request_text(reopened),
                reply_markup=build_request_detail_panel(reopened),
                message_id=call.message.message_id,
            )
            try:
                bot.send_message(
                    reopened["tg_id"],
                    f"Siz yuborgan #{reopened['id']} so'rov qayta ochildi va pending holatga qaytdi.",
                )
            except ApiTelegramException:
                logging.warning("User %s ga reopen habari yuborilmadi", reopened["tg_id"])
            return

        if current["status"] != "pending":
            bot.answer_callback_query(call.id, "Bu so'rov allaqachon ko'rib chiqilgan.")
            return

        status = "approved" if action == "approve" else "rejected"
        reviewed = db.review_request(request_id, status, member["id"])
        bot.answer_callback_query(call.id, "So'rov yangilandi.")

        status_text = "tasdiqlandi" if status == "approved" else "rad etildi"
        new_text = render_request_text(reviewed) + f"\nKo'rib chiqish: <b>{status_text}</b>"
        try:
            bot.edit_message_text(
                new_text,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=build_request_detail_panel(reviewed),
            )
        except ApiTelegramException:
            bot.send_message(call.message.chat.id, new_text, reply_markup=build_request_detail_panel(reviewed))

        try:
            bot.send_message(
                reviewed["tg_id"],
                f"Siz yuborgan #{reviewed['id']} so'rov {status_text}.\nNarsa: {safe(reviewed['title'])}",
            )
        except ApiTelegramException:
            logging.warning("User %s ga so'rov natijasi yuborilmadi", reviewed["tg_id"])
        return

    bot.answer_callback_query(call.id, "Noma'lum amal.")


@bot.message_handler(func=lambda message: True, content_types=["text"])
def handle_text(message: Message) -> None:
    member = ensure_member(message)
    if not is_active_member(member) and not is_admin(member):
        cancel_session(message.chat.id)
        bot.reply_to(message, INACTIVE_TEXT)
        return

    if handle_active_session(message, member):
        return

    text = (message.text or "").strip()

    if text == "Bekor qilish":
        cancel_session(message.chat.id)
        send_main_menu(message.chat.id, member)
        return

    if text == "Menyu":
        send_main_menu(message.chat.id, member)
        return

    if text == "Yordam":
        bot.reply_to(message, render_help_center_text(member))
        show_help_panel(message.chat.id, member)
        return

    if text == "Admin panel" and is_admin(member):
        bot.reply_to(message, render_admin_dashboard_text(member))
        show_admin_panel(message.chat.id, member)
        return

    if text == "Mening holatim":
        bot.reply_to(message, render_status_text(member))
        return

    if text == "Jamoa balansi":
        bot.reply_to(message, render_balance_text())
        return

    if text == "So'rov yuborish":
        start_request_flow(message.chat.id)
        return

    if text == "Oxirgi xaridlar":
        bot.reply_to(message, render_purchases_text())
        return

    if text == "Tranzaksiyalar":
        bot.reply_to(message, render_transactions_text())
        return

    if text == "Maxsus yig'imlar":
        bot.reply_to(message, render_specials_text(member))
        show_specials_panel(message.chat.id, member)
        return

    if text == "Yig'im yuborish" and is_admin(member):
        period = db.current_period()
        pending_users = db.list_pending_users_with_status(period)
        if not pending_users:
            bot.reply_to(message, "Joriy oy uchun yig'im yuboriladigan pending xodimlar yo'q.")
            return

        sent_count, failed_count = send_collection_broadcast(member, period)
        if sent_count == 0 and failed_count == 0:
            bot.reply_to(message, "Yig'im yuboriladigan boshqa pending xodim topilmadi.")
            return

        bot.reply_to(
            message,
            f"Yig'im xabari yuborildi.\nOy: {period_label(period)}\nYuborildi: {sent_count}\nYuborilmadi: {failed_count}",
        )
        return

    if text == "Maxsus yig'im ochish" and is_admin(member):
        start_special_collection_flow(message.chat.id)
        return

    if text == "Kirim qo'shish" and is_admin(member):
        start_income_flow(message.chat.id)
        return

    if text == "E'lon yuborish" and is_admin(member):
        start_announce_flow(message.chat.id)
        return

    if text == "Xodimlar" and is_admin(member):
        bot.reply_to(message, render_users_browser_text())
        show_users_browser(message.chat.id)
        return

    if text == "To'lovni belgilash" and is_admin(member):
        send_payment_board(message.chat.id, db.current_period())
        return

    if text == "Xarid qo'shish" and is_admin(member):
        bot.reply_to(message, render_purchase_hub_text())
        show_purchase_hub(message.chat.id)
        return

    if text == "So'rovlar" and is_admin(member):
        send_requests_list(message.chat.id, "pending", "pending")
        show_requests_panel(message.chat.id)
        return

    if text == "Hisobot" and is_admin(member):
        bot.reply_to(message, render_report_text())
        show_reports_panel(message.chat.id)
        return

    send_main_menu(message.chat.id, member)


if __name__ == "__main__":
    logging.info("Bot ishga tushdi")
    bot.infinity_polling(skip_pending=True)
