from __future__ import annotations

from telebot.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)


def _clip(text: str, limit: int = 28) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_main_menu(is_admin: bool) -> ReplyKeyboardMarkup:
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.row(KeyboardButton("Menyu"), KeyboardButton("Yordam"))
    keyboard.row(KeyboardButton("Mening holatim"), KeyboardButton("Jamoa balansi"))
    keyboard.row(KeyboardButton("So'rov yuborish"), KeyboardButton("Maxsus yig'imlar"))
    keyboard.row(KeyboardButton("Oxirgi xaridlar"), KeyboardButton("Tranzaksiyalar"))

    if is_admin:
        keyboard.row(KeyboardButton("Admin panel"))

    keyboard.row(KeyboardButton("Bekor qilish"))

    return keyboard


def build_request_actions(request_row: dict) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    request_id = request_row["id"]
    status = request_row["status"]
    if status == "pending":
        keyboard.row(
            InlineKeyboardButton("Tasdiqlash", callback_data=f"request:approve:{request_id}"),
            InlineKeyboardButton("Rad etish", callback_data=f"request:reject:{request_id}"),
        )
    elif status == "approved":
        keyboard.row(
            InlineKeyboardButton("Sotib olish", callback_data=f"request:buy:{request_id}"),
            InlineKeyboardButton("Ko'rish", callback_data=f"request:view:{request_id}"),
        )
    elif status in {"rejected", "cancelled"}:
        keyboard.row(
            InlineKeyboardButton("Qayta ochish", callback_data=f"request:reopen:{request_id}"),
            InlineKeyboardButton("Ko'rish", callback_data=f"request:view:{request_id}"),
        )
    else:
        keyboard.row(InlineKeyboardButton("Ko'rish", callback_data=f"request:view:{request_id}"))
    return keyboard


def build_request_detail_panel(request_row: dict) -> InlineKeyboardMarkup:
    keyboard = build_request_actions(request_row)
    keyboard.row(
        InlineKeyboardButton("So'rovlar", callback_data="nav:requests"),
        InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
    )
    return keyboard


def build_payment_keyboard(users: list, period: str) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    for user in users:
        icon = "OK" if user["status"] == "paid" else "PAY"
        label = f"{icon} {user['full_name']}"
        keyboard.row(
            InlineKeyboardButton(
                label[:64],
                callback_data=f"pay:{user['id']}:{period}",
            )
        )
    return keyboard


def build_special_payment_keyboard(members: list, collection_id: int) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    for member in members:
        icon = "OK" if member["status"] == "paid" else "PAY"
        label = f"{icon} {member['full_name']}"
        keyboard.row(
            InlineKeyboardButton(
                label[:64],
                callback_data=f"spay:{collection_id}:{member['user_id']}",
            )
        )
    return keyboard


def build_home_panel(is_admin: bool) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("User panel", callback_data="nav:user"),
        InlineKeyboardButton("Yordam", callback_data="nav:help"),
    )
    keyboard.row(
        InlineKeyboardButton("Dashboard", callback_data="act:dashboard"),
        InlineKeyboardButton("Maxsus yig'imlar", callback_data="nav:specials"),
    )
    if is_admin:
        keyboard.row(InlineKeyboardButton("Admin panel", callback_data="nav:admin"))
    return keyboard


def build_user_panel(is_admin: bool) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("Holatim", callback_data="act:status"),
        InlineKeyboardButton("Balans", callback_data="act:balance"),
    )
    keyboard.row(
        InlineKeyboardButton("So'rov yuborish", callback_data="act:request"),
        InlineKeyboardButton("So'rovlarim", callback_data="act:myrequests"),
    )
    keyboard.row(
        InlineKeyboardButton("To'lovlarim", callback_data="act:mypayments"),
        InlineKeyboardButton("Maxsus yig'imlar", callback_data="nav:specials"),
    )
    keyboard.row(
        InlineKeyboardButton("Xaridlar", callback_data="act:history"),
        InlineKeyboardButton("Tranzaksiyalar", callback_data="act:transactions"),
    )
    keyboard.row(
        InlineKeyboardButton("Kirimlar", callback_data="act:incomes:cur"),
        InlineKeyboardButton("Kategoriyalar", callback_data="act:categories:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Trend", callback_data="act:trend"),
        InlineKeyboardButton("Ochiq hisobot", callback_data="act:transparency:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Yordam", callback_data="nav:help:user"),
    )
    if is_admin:
        keyboard.row(
            InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
            InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
        )
    else:
        keyboard.row(InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"))
    return keyboard


def build_admin_panel() -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("Yig'im yuborish", callback_data="act:collect"),
        InlineKeyboardButton("To'lov board", callback_data="act:pay:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Hisobotlar", callback_data="nav:reports"),
        InlineKeyboardButton("So'rovlar", callback_data="nav:requests"),
    )
    keyboard.row(
        InlineKeyboardButton("Xodimlar", callback_data="nav:users"),
        InlineKeyboardButton("Maxsus yig'imlar", callback_data="nav:specials"),
    )
    keyboard.row(
        InlineKeyboardButton("Sotib olish navbati", callback_data="nav:purchases"),
        InlineKeyboardButton("Maxsus yig'im ochish", callback_data="act:specialcreate"),
    )
    keyboard.row(
        InlineKeyboardButton("Audit log", callback_data="act:audit"),
        InlineKeyboardButton("Shubhali xaridlar", callback_data="act:flags:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Receipt nazorati", callback_data="act:needsreceipt:cur"),
        InlineKeyboardButton("Ochiq hisobot", callback_data="act:transparency:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Manual xarid", callback_data="act:expense"),
        InlineKeyboardButton("Kirim qo'shish", callback_data="act:income"),
        InlineKeyboardButton("E'lon yuborish", callback_data="act:announce"),
    )
    keyboard.row(InlineKeyboardButton("Oylik summa", callback_data="act:setfee"))
    keyboard.row(InlineKeyboardButton("Admin help", callback_data="nav:help:admin"))
    keyboard.row(
        InlineKeyboardButton("User panel", callback_data="nav:user"),
        InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
    )
    return keyboard


def build_help_panel(is_admin: bool) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(InlineKeyboardButton("User help", callback_data="nav:help:user"))
    if is_admin:
        keyboard.row(InlineKeyboardButton("Admin help", callback_data="nav:help:admin"))
        keyboard.row(
            InlineKeyboardButton("User panel", callback_data="nav:user"),
            InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
        )
    else:
        keyboard.row(InlineKeyboardButton("User panel", callback_data="nav:user"))
    keyboard.row(InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"))
    return keyboard


def build_result_keyboard(back_callback: str, is_admin: bool) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("Orqaga", callback_data=back_callback),
        InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
    )
    if is_admin and back_callback != "nav:admin":
        keyboard.row(InlineKeyboardButton("Admin panel", callback_data="nav:admin"))
    return keyboard


def build_report_panel() -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("Hisobot: shu oy", callback_data="act:report:cur"),
        InlineKeyboardButton("Hisobot: oldingi oy", callback_data="act:report:prev"),
    )
    keyboard.row(
        InlineKeyboardButton("Pending: shu oy", callback_data="act:pending:cur"),
        InlineKeyboardButton("Pending: oldingi oy", callback_data="act:pending:prev"),
    )
    keyboard.row(InlineKeyboardButton("Muddati o'tganlar", callback_data="act:overdue"))
    keyboard.row(
        InlineKeyboardButton("Ochiq report", callback_data="act:transparency:cur"),
        InlineKeyboardButton("Shubhali xaridlar", callback_data="act:flags:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Receipt yo'q", callback_data="act:needsreceipt:cur"),
        InlineKeyboardButton("Audit log", callback_data="act:audit"),
    )
    keyboard.row(
        InlineKeyboardButton("Coverage", callback_data="act:coverage:cur"),
        InlineKeyboardButton("Bog'lanmagan", callback_data="act:unlinked:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Vendorlar", callback_data="act:vendors:cur"),
        InlineKeyboardButton("Requesterlar", callback_data="act:requesters:cur"),
    )
    keyboard.row(InlineKeyboardButton("Aging", callback_data="act:aging"))
    keyboard.row(
        InlineKeyboardButton("Kirimlar", callback_data="act:incomes:cur"),
        InlineKeyboardButton("Kategoriyalar", callback_data="act:categories:cur"),
    )
    keyboard.row(
        InlineKeyboardButton("Trend", callback_data="act:trend"),
        InlineKeyboardButton("Tranzaksiyalar", callback_data="act:transactions"),
    )
    keyboard.row(
        InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
        InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
    )
    return keyboard


def build_request_filters() -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(
        InlineKeyboardButton("Pending", callback_data="act:requests:pending"),
        InlineKeyboardButton("Approved", callback_data="act:requests:approved"),
    )
    keyboard.row(
        InlineKeyboardButton("Rejected", callback_data="act:requests:rejected"),
        InlineKeyboardButton("Cancelled", callback_data="act:requests:cancelled"),
    )
    keyboard.row(
        InlineKeyboardButton("Completed", callback_data="act:requests:completed"),
        InlineKeyboardButton("Overdue", callback_data="act:requests:overdue"),
    )
    keyboard.row(InlineKeyboardButton("Hammasi", callback_data="act:requests:all"))
    keyboard.row(InlineKeyboardButton("Sotib olish navbati", callback_data="nav:purchases"))
    keyboard.row(
        InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
        InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
    )
    return keyboard


def build_purchase_queue(requests: list) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(InlineKeyboardButton("Manual xarid", callback_data="act:expense"))
    for request in requests:
        label = _clip(f"#{request['id']} {request['title']}", 34)
        keyboard.row(InlineKeyboardButton(label, callback_data=f"request:buy:{request['id']}"))
    keyboard.row(
        InlineKeyboardButton("So'rovlar", callback_data="nav:requests"),
        InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
    )
    return keyboard


def build_users_browser(users: list) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    for user in users:
        icon = "A" if user["role"] == "admin" else "U"
        active = "on" if user["is_active"] else "off"
        label = _clip(f"{icon}/{active} {user['full_name']}", 34)
        keyboard.row(InlineKeyboardButton(label, callback_data=f"usr:view:{user['tg_id']}"))
    keyboard.row(
        InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
        InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
    )
    return keyboard


def build_user_management_actions(target_user: dict, can_unpay: bool) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    active_label = "Inactive qilish" if target_user["is_active"] else "Aktiv qilish"
    role_label = "User qilish" if target_user["role"] == "admin" else "Admin qilish"
    keyboard.row(
        InlineKeyboardButton(active_label, callback_data=f"usr:active:{target_user['tg_id']}"),
        InlineKeyboardButton(role_label, callback_data=f"usr:role:{target_user['tg_id']}"),
    )
    keyboard.row(InlineKeyboardButton("Fee sozlash", callback_data=f"usr:fee:{target_user['tg_id']}"))
    if can_unpay:
        keyboard.row(InlineKeyboardButton("Shu oy unpay", callback_data=f"usr:unpay:{target_user['tg_id']}"))
    keyboard.row(
        InlineKeyboardButton("Xodimlar", callback_data="nav:users"),
        InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
    )
    return keyboard


def build_special_collections_browser(collections: list, is_admin: bool) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    for collection in collections:
        label = _clip(f"#{collection['id']} {collection['title']}", 34)
        keyboard.row(InlineKeyboardButton(label, callback_data=f"spc:view:{collection['id']}"))

    if is_admin:
        keyboard.row(InlineKeyboardButton("Maxsus yig'im ochish", callback_data="act:specialcreate"))
        keyboard.row(
            InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
            InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
        )
    else:
        keyboard.row(
            InlineKeyboardButton("User panel", callback_data="nav:user"),
            InlineKeyboardButton("Bosh sahifa", callback_data="nav:home"),
        )
    return keyboard


def build_special_collection_actions(collection_id: int, is_admin: bool, is_active: bool) -> InlineKeyboardMarkup:
    keyboard = InlineKeyboardMarkup()
    keyboard.row(InlineKeyboardButton("Hisobot", callback_data=f"spc:report:{collection_id}"))
    if is_admin:
        keyboard.row(InlineKeyboardButton("To'lovlarni belgilash", callback_data=f"spc:pay:{collection_id}"))
        if is_active:
            keyboard.row(InlineKeyboardButton("Yopish", callback_data=f"spc:close:{collection_id}"))
        keyboard.row(
            InlineKeyboardButton("Maxsus yig'imlar", callback_data="nav:specials"),
            InlineKeyboardButton("Admin panel", callback_data="nav:admin"),
        )
    else:
        keyboard.row(
            InlineKeyboardButton("Maxsus yig'imlar", callback_data="nav:specials"),
            InlineKeyboardButton("User panel", callback_data="nav:user"),
        )
    return keyboard
