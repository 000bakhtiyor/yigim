# Jamoa Fondi Telegram Bot

Bu loyiha `pyTelegramBotAPI` asosida yozilgan Telegram bot. Bot ishxonadagi xodimlardan oylik yig'imni yuritadi, umumiy balansni hisoblaydi, qo'shimcha kirimlarni saqlaydi va jamoa uchun kerakli xaridlar tarixini olib boradi.

Botda bundan tashqari maxsus yig'imlar ham bor. Masalan tug'ilgan kun, bayram yoki jamoaviy sovg'a uchun admin alohida yig'im ochadi, bot esa kim to'laganini alohida yuritadi. Bu maxsus yig'imlar oddiy oylik fond balansidan alohida hisoblanadi.

Endi bot inline buttonlar bilan ham ishlaydi. Ko'p komandalarni yozmasdan `Menyu`, `Yordam`, `User panel`, `Admin panel`, `Hisobotlar`, `Xodimlar`, `So'rovlar` va `Maxsus yig'imlar` paneli orqali boshqarish mumkin.

Request va purchase workflow ham yaxshilandi: user so'rov yuborganda muhimlik darajasi ham yoziladi, admin esa approved so'rovlarni alohida `Sotib olish navbati` panelidan boshqaradi. Shunday qilib admin qo'lda request ID yozib yurmaydi.

Endi botda yana deadline, overdue report, vendor/store, low-balance alert, request cancel/reopen, receipt/reference, audit log, ochiq transparency report, qidiruvlar va chuqur reportlar ham bor.

## Asosiy workflow

1. Har bir xodim botga kirib `/start` bosadi.
2. Bot xodimni ro'yxatga oladi va joriy oy uchun oylik yig'im yozuvini yaratadi.
3. Admin kerak bo'lganda `Yig'im yuborish` yoki `/collect` orqali pending xodimlarga joriy oy yig'im xabarini qo'lda yuboradi.
4. Admin xodim pulini olgach `To'lovni belgilash` yoki `/pay` orqali to'lovni tasdiqlaydi.
5. Admin kerak bo'lsa qo'shimcha pulni `Kirim qo'shish` yoki `/income` orqali fondga qo'shadi.
6. Yig'ilgan pullar umumiy fond balansida va tranzaksiyalar tarixida ko'rinadi.
7. Userlar `So'rov yuborish` orqali kategoriya bilan jamoa uchun kerakli narsa so'raydi.
8. So'rovda taxminiy summa, kategoriya, muhimlik va izoh saqlanadi.
9. So'rovda kerak bo'ladigan sana ham saqlanishi mumkin.
10. Admin so'rovni tasdiqlaydi yoki rad etadi.
11. Tasdiqlangan so'rov `Sotib olish navbati` ga tushadi.
12. Admin shu navbatdan requestni tanlab actual xarid summasi, vendor, receipt/check reference va izohini kiritadi.
13. Xarid summasi umumiy balansdan ayriladi, so'rov `completed` bo'ladi va historyda saqlanadi.
14. Balans threshold'dan pastga tushsa adminlarga ogohlantirish chiqadi.
15. Katta summa, receipt yo'q yoki requestga bog'lanmagan xaridlar alohida flag bo'ladi.

## Maxsus yig'im workflow

1. Admin `/specialcreate` yoki `Maxsus yig'im ochish` orqali yangi yig'im yaratadi.
2. Bot nomi, har bir xodim uchun summa, izoh va ixtiyoriy muddatni so'raydi.
3. Yig'im ochilgach bot aktiv xodimlarga maxsus yig'im haqida xabar yuboradi.
4. Admin pulni olgach `/specialpay <id>` orqali shu yig'im uchun payment board ochadi.
5. Admin tugmalar orqali kim to'laganini belgilaydi.
6. `/specialreport <id>` orqali yig'ilgan summa, qolgan summa va to'lamaganlar ro'yxati ko'rinadi.
7. Yig'im tugagach `/specialclose <id>` bilan yopiladi.

## Inline boshqaruv

1. `/start` yoki `/menu` dan keyin bot inline bosh sahifa ochadi.
2. `User panel` ichida user komandalarining deyarli hammasi tugmalar bilan ishlaydi.
3. `Admin panel` ichida yig'im, hisobot, xodimlar, so'rovlar va maxsus yig'imlar boshqariladi.
4. `Sotib olish navbati` panelida approved requestlar alohida ko'rinadi.
5. `Yordam` bo'limida `User help` va `Admin help` alohida ochiladi.
6. `Xodimlar` panelida user kartasi, rol, aktivlik, individual summa va `unpay` inline boshqariladi.
7. `Hisobotlar` panelida shu oy va oldingi oy bo'yicha report/pending tez ochiladi.
8. `Muddati o'tganlar` bo'limi alohida ochiladi.
9. `Ochiq report`, `Audit log`, `Shubhali xaridlar` va `Receipt nazorati` tugmalari qo'shildi.

## Rollar

- `user`: o'z holatini ko'radi, balansni ko'radi, xarid so'rovi yuboradi.
- `admin`: to'lovlarni tasdiqlaydi, hisobot ko'radi, xarid va kirim qo'shadi, e'lon yuboradi, so'rovlarni ko'rib chiqadi.

## Yangi imkoniyatlar

1. User uchun `my requests` tarixi.
2. User uchun `my payments` tarixi.
3. Oxirgi tranzaksiyalar lentasi.
4. Qo'shimcha kirimlar qo'shish.
5. Xarid va so'rovga kategoriya berish.
6. Xaridni so'rovga bog'lash va `completed` qilish.
7. Admin uchun barcha xodimlar ro'yxati.
8. Admin uchun pending to'lovchilar ro'yxati.
9. Userlarni `active/inactive` qilish.
10. Aktiv xodimlarga ommaviy e'lon yuborish.

## Qo'shimcha 10 ta feature

1. `report` komandasi endi `YYYY-MM` formatdagi oy bilan ishlaydi.
2. `pending` komandasi ham tanlangan oy bo'yicha ishlaydi.
3. `pay` komandasi istalgan oy uchun payment board ochadi.
4. `requests` komandasi status bo'yicha filter qila oladi.
5. `categories` bilan xarajatlar kategoriya bo'yicha ko'rinadi.
6. `trend` bilan oxirgi 6 oylik trend ko'rinadi.
7. `user <tg_id>` bilan bitta xodimning batafsil kartasi chiqadi.
8. `setuserfee` bilan user uchun alohida oylik summa beriladi.
9. `unpay` bilan paid yozuvni qayta pending holatga tushirish mumkin.
10. `incomes` bilan kirimlar tarixi ko'rinadi.

## Maxsus yig'im imkoniyatlari

1. Oylik yig'imdan alohida maxsus yig'im ochish.
2. Har bir maxsus yig'im uchun alohida summa.
3. Yig'imga izoh va sabab yozish.
4. Ixtiyoriy muddat belgilash.
5. Aktiv xodimlarga avtomatik xabar yuborish.
6. Userlar o'ziga tegishli aktiv maxsus yig'imlarni ko'rishi.
7. Admin barcha aktiv maxsus yig'imlarni progress bilan ko'rishi.
8. Maxsus yig'im uchun alohida payment board.
9. Maxsus yig'im hisobotini ko'rish.
10. Maxsus yig'imni yopish.

## Yangi UX featurelar

1. User dashboard qo'shildi: `/dashboard`
2. Admin dashboard qo'shildi: `/adminpanel`
3. Inline home panel qo'shildi.
4. User panel qo'shildi.
5. Admin panel qo'shildi.
6. User va admin uchun alohida help sahifalari qo'shildi.
7. Requests filter inline panel qo'shildi.
8. Reports inline panel qo'shildi.
9. Xodimni inline boshqarish qo'shildi.
10. Special collection inline browser qo'shildi.

## Request va purchase UX

1. So'rov yuborishda muhimlik darajasi qo'shildi.
2. So'rov kartasida keyingi qadam ko'rinadi.
3. Approved requestlar alohida purchase queue ga tushadi.
4. Admin request ichidan bevosita `Sotib olish` tugmasini bosadi.
5. `/expense` endi purchase center ochadi.
6. Requestdan purchase flow qisqardi: admin faqat actual summa va izoh kiritadi.
7. Manual purchase hali ham mavjud.
8. Pending requestni purchasega bog'lash bloklandi.
9. Admin dashboardda purchase queue soni ko'rinadi.
10. User dashboardda approved requestlar soni ko'rinadi.

## Qidiruv va report uchun 10 ta feature

1. So'rovga `needed_by` deadline qo'shildi.
2. Muddati o'tgan so'rovlar avtomatik aniqlanadi.
3. `overdue` report qo'shildi.
4. Pending so'rovni user `/cancelrequest <id>` bilan bekor qila oladi.
5. Rejected yoki cancelled so'rovni admin `/reopenrequest <id>` bilan qayta ochadi.
6. Xaridga `vendor/store` maydoni qo'shildi.
7. Xaridlar tarixini oy bo'yicha ko'rish qo'shildi: `/purchases [YYYY-MM]`
8. Low balance threshold qo'shildi: `/setlowbalance <amount|off>`
9. Low balance warning dashboard va purchase natijasida ko'rinadi.
10. Purchase va requestlarda taxminiy summa bilan actual summa farqi ko'rinadi.

## Ochiqlik uchun 10 ta feature

1. Har bir xaridga `receipt/check/link/reference` yozish mumkin.
2. Har bir qo'shimcha kirimga ham receipt yoki manba reference yozish mumkin.
3. `audit_logs` jadvali qo'shildi va asosiy admin amallar izi saqlanadi.
4. `/audit [limit]` bilan oxirgi audit yozuvlarini ko'rish mumkin.
5. `/transparency [YYYY-MM]` bilan user ham ochiq oylik reportni ko'ra oladi.
6. `/setflaglimit <amount|off>` bilan katta xarid threshold belgilanadi.
7. Threshold'dan katta xaridlar avtomatik flag bo'ladi.
8. Requestga bog'lanmagan xaridlar alohida flag bo'ladi.
9. Receipt yo'q xaridlar alohida reportga tushadi: `/needsreceipt [YYYY-MM]`
10. Shubhali xaridlar umumiy reporti qo'shildi: `/flags [YYYY-MM]`

## Yangi 10 ta feature

1. `/purchase <id>` bilan bitta xaridning to'liq kartasi ochiladi.
2. `/incomeview <id>` bilan bitta kirim kartasi ochiladi.
3. `/requestview <id>` bilan bitta so'rov kartasi ochiladi.
4. `/findpurchase <matn>` bilan xaridlar qidiriladi.
5. `/findrequest <matn>` bilan so'rovlar qidiriladi.
6. `/coverage [YYYY-MM]` bilan receipt/link coverage report chiqadi.
7. `/vendors [YYYY-MM]` bilan vendorlar bo'yicha sarf reporti chiqadi.
8. `/requesters [YYYY-MM]` bilan eng ko'p so'rov yuboruvchilar reporti chiqadi.
9. `/aging` bilan ochiq so'rovlarning yoshi ko'rinadi.
10. `/unlinked [YYYY-MM]` bilan so'rovga bog'lanmagan xaridlar chiqadi.

## Kod sifati yaxshilanishi

1. Command argument parse qilish uchun umumiy helperlar qo'shildi.
2. Period-based handlerlar bir xil helper orqali ishlaydi, kod takrorlanishi kamaydi.
3. Period-based inline callbacklar ham umumiy helperga yig'ildi.
4. Qidiruv va detail reportlar uchun baza metodlari alohida yozildi, `bot.py` ichidagi SQL logika kamaydi.

Adminlar `.env` ichidagi `ADMIN_IDS` orqali belgilanadi. Keyin kerak bo'lsa bot ichida `/setrole <tg_id> <admin|user>` bilan rol almashtirish mumkin.

## O'rnatish

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`.env` ichiga quyidagilarni yozing:

```env
BOT_TOKEN=telegram_bot_token
ADMIN_IDS=123456789,987654321
MONTHLY_FEE=100000
DB_PATH=fund_bot.db
TIMEZONE=Asia/Tashkent
```

## Ishga tushirish

```bash
python3 bot.py
```

## User komandalar

- `/start`
- `/menu`
- `/dashboard`
- `/help`
- `/helpuser`
- `/status`
- `/balance`
- `/request`
- `/cancelrequest <id>`
- `/myrequests`
- `/mypayments`
- `/history`
- `/purchases [YYYY-MM]`
- `/purchase <id>`
- `/incomeview <id>`
- `/requestview <id>`
- `/findpurchase <matn>`
- `/findrequest <matn>`
- `/transparency [YYYY-MM]`
- `/coverage [YYYY-MM]`
- `/incomes`
- `/categories`
- `/trend`
- `/transactions`
- `/specials`
- `/cancel`

## Admin komandalar

- `/collect`
- `/adminpanel`
- `/helpadmin`
- `/pay [YYYY-MM]`
- `/unpay <tg_id> [YYYY-MM]`
- `/queue`
- `/overdue`
- `/reopenrequest <id>`
- `/setlowbalance <amount|off>`
- `/setflaglimit <amount|off>`
- `/audit [limit]`
- `/flags [YYYY-MM]`
- `/needsreceipt [YYYY-MM]`
- `/vendors [YYYY-MM]`
- `/requesters [YYYY-MM]`
- `/aging`
- `/unlinked [YYYY-MM]`
- `/specialcreate`
- `/specialpay <id>`
- `/specialreport <id>`
- `/specialclose <id>`
- `/income`
- `/expense`
- `/announce`
- `/user <tg_id>`
- `/users`
- `/pending [YYYY-MM]`
- `/requests [status|all]`
- `/report [YYYY-MM]`
- `/setfee`
- `/setuserfee <tg_id> <amount|default>`
- `/activate <tg_id>`
- `/deactivate <tg_id>`
- `/setrole <tg_id> <admin|user>`

## Ma'lumotlar bazasi

Loyiha `SQLite` ishlatadi. Barcha ma'lumotlar standart holatda `fund_bot.db` fayliga yoziladi.

## Muhim eslatma

Bu bot pul o'tkazmani o'zi qilmaydi, balki ichki hisob-kitobni yuritadi. Ya'ni admin tashqarida pulni oladi, bot ichida esa to'lovni tasdiqlab boradi.
