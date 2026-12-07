# فهرست اولیه قابلیت‌های مهندسی

این فهرست متصل به منبع، ممیزی مستقل یا فهرست جامع تاریخی و محصول نیست. اعتبارسنجی میدانی، پذیرش مشتری و تأیید سازنده اثبات نشده‌اند.

| موتور | نسخه | وضعیت | منبع |
|---|---|---|---|
| `drilling.mse` | 1.1.1 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/mechanics.py` |
| `hydraulics.concentric_circulation` | 1.0.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/circulation_path.py` |
| `hydraulics.laminar` | 1.7.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/fluids.py` |
| `hydraulics.power_law_pipe` | 1.0.0 | `INDEPENDENT_SOFTWARE_REFERENCE_CHECKED` | `backend/src/drillai/engines/power_law.py` |
| `integrity.barrier_envelope` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/integrity.py` |
| `offsets.similarity` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/offsets.py` |
| `optimization.pareto` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/optimization.py` |
| `optimization.sweep` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/optimization.py` |
| `readiness.assessment` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/readiness.py` |
| `schematic.well_model` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/schematic.py` |
| `torque_drag.soft_string` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/mechanics.py` |
| `trajectory.geometric_proximity` | 1.0.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/proximity.py` |
| `trajectory.minimum_curvature` | 1.3.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/trajectory.py` |
| `tubulars.api_5c3` | 1.1.0 | `NEEDS_FIELD_VALIDATION` | `backend/src/drillai/engines/tubulars.py` |
| `twin.reconciliation` | 1.2.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/twin.py` |
| `well_control.kill_sheet` | 1.3.0 | `NEEDS_FIELD_VALIDATION` | `backend/src/drillai/engines/wellcontrol.py` |
| `wellbore.capacity` | 1.5.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/fluids.py` |
| `wellbore.multi_annulus_capacity` | 1.0.0 | `INDEPENDENT_SOFTWARE_REFERENCE_CHECKED` | `backend/src/drillai/engines/multi_annulus.py` |

## نقاط تاریخی منتخب
- `bfa066b`: آغاز مخزن؛ نشانه توانایی فعلی نیست.
- `09bef03`: بسته اولیه محاسبات مسیر و سیالات.
- `80aee9f`: آزمون‌های تحلیلی نرم‌افزاری؛ نه اعتبارسنجی میدانی.
- `658c4f0`: منشأ مبنا و زمان برداشت مسیر.
- `d7526a1`: محصولات مهندسی دارای حاکمیت و شواهد OCR.
- `11e6cd2`: اصلاح OCR بدون احراز معیار پذیرش.
- `85396bc` و `e212fa1`: محافظت عددی و هندسی ظرفیت و هیدرولیک.
- `0735fc1`: ترتیب قطعی داده آزمون شواهد.

## وضعیت گردش‌کار
- ظرفیت و گردش: ناقص؛ هندسه فیزیکی متحدالمرکز نسخه‌دار و محاسبات چندحلقه‌ای بخش‌بندی‌شده ذخیره می‌شوند؛ طراحی کامل تأییدشده و گزارش جامع وجود ندارد.
- هیدرولیک و ECD: ناقص؛ غربالگری محدود نیوتنی از نسخه دقیق برداشت و پروفیل عمق استفاده می‌کند اما اعتبارسنجی مستقل، رئولوژی گسترده، تجهیزات و مقایسه، بررسی و گزارش کامل وجود ندارد.
- ضدبرخورد: فقط `GEOMETRIC_PROXIMITY_ONLY`؛ بدون عدم‌قطعیت و ضریب جدایش.
- OCR فارسی: پذیرفته نشده؛ آزمون مستقل holdout موجود نیست.

## حوزه‌های آینده
هیدرولیک آشفته، رئولوژی پیشرفته، پاک‌سازی چاه، عدم‌قطعیت ضدبرخورد، گشتاور و درگ، surge/swab، جداری، سیمان‌کاری، پایداری چاه، کنترل فشار، MPD، اقتصاد چاه و بهینه‌سازی پیشرفته.

جزئیات ورودی، خروجی، واحد، فرض‌ها و منابع ادعاشده در JSON آمده است. هش منبع با نرمال‌سازی CRLF به LF محاسبه می‌شود.

## مأموریت ۳۳ — مرحله میانی
رکوردهای نسخه‌دار و تأییدنشده تجهیزات اظهاری را می‌توان به اجزای مستقیم و مرتب‌شده پیوند داد؛ تغییر منبع موجب کهنگی سناریوی ذخیره‌شده می‌شود. تأیید سازنده، ظرفیت، BHA کامل یا تصویب طراحی اثبات نشده است.

## مأموریت ۳۴ — مرحله میانی ناقص
نمونه جزء اظهاری مخصوص چاه با نسخه دقیق محصول و BHA برنامه یا نصب‌شده ذخیره می‌شود. نمودار جهت‌دار محدود به نسخه دقیق ساختار و BHA متصل است و بازه اجزا، سطح اظهاری ابزار، نازل و حلقوی را بررسی می‌کند؛ تغییر منبع موجب کهنگی نمودار می‌شود. شبکه تأییدشده، حلگر فشار یا اتصال به برنامه و دستورالعمل کنترل‌شده وجود ندارد.

## مأموریت ۳۵ — وابستگی محدود دارای حاکمیت
نسخه جدید برنامه مرتبط با ساختار می‌تواند به توپولوژی و زنجیره مجموعه و تجهیزات همان چاه سنجاق شود. کهنگی زنجیره اعتبارسنجی و خروجی کنترل‌شده را مسدود می‌کند و صلاحیت دستورالعمل به برنامه وابسته است. حلگر فشار، تأیید فیزیکی، برنامه زمان‌بندی کامل و آزمون کامل A–E اثبات نشده است.

## مأموریت ۲۷ — وابستگی معماری، وضعیت ناقص

معماری پیش‌نویس می‌تواند به مقاطع داده اصلی و اجرای ظرفیت اسمی و سپس به پیش‌نویس برنامه متصل شود. تغییر منبع، اعتبارسنجی و خروجی جاری را مسدود می‌کند. این زنجیره کامل، تأیید مهندسی یا اعتبارسنجی میدانی نیست. گزارش فارسی: [مأموریت ۲۷](mission-reports/MISSION27-REPORT-FA.md).

### بازیابی تاریخی

افزودن مسیر به تاریخچه به معنی نخستین پیاده‌سازی عملی نیست. وضعیت نخستین اجرای کاربردی و ممیزی کامل هر ۱۸ حوزه همچنان `UNKNOWN` است؛ جزئیات و مسیرهای منبع در [فهرست ساخت‌یافته](ENGINEERING_CAPABILITY_CATALOGUE.json) و جدول انگلیسی آمده است.

### ۲۲ حوزه باقی‌مانده

همه ۲۲ حوزه موروثی در فهرست ساخت‌یافته با شکاف، وابستگی و معیار پذیرش جداگانه حفظ شده‌اند. هیچ‌کدام به استناد یک فرمول، کارت رابط یا آزمون نرم‌افزاری کامل یا تأیید میدانی تلقی نمی‌شود.

## مأموریت ۲۸ — گردش کار محصول (ناقص)

نسخه تازه برنامه می‌تواند به ساختار جاری و اجرای دقیق ظرفیت متصل شود و متن تولیدشده ویرایش‌شده را خودکار جایگزین نمی‌کند. رویه وابسته به برنامه قدیمی یا کهنه قابل خروجی نیست. مقایسه نسخه و افزودن فعالیت برنامه به شکل گام ناقص در محیط موجود فراهم است؛ این امکانات تأیید مهندسی یا گردش‌کار کامل نیستند. شرح ۱۸ حوزه، منابع و کار باقی‌مانده در JSON و جدول انگلیسی ثبت شده است؛ نخستین اجرای کاربردی همچنان `UNKNOWN` است. [گزارش فارسی](mission-reports/MISSION28-REPORT-FA.md).

## مأموریت ۲۹ — هویت تاریخی برنامه (ناقص)

وضعیت واقعی نسخه برنامه پیوندشده از صلاحیت جاری و دلیل عدم صلاحیت جدا شده است. نسخه جایگزین‌شده، خراب، ناموجود یا خارج از دامنه یکسان نیستند؛ پیوند نامعتبر همچنان مانع خروجی کنترل‌شده است. این تغییر، معماری چندحلقه‌ای یا طراحی مهندسی کامل و تأیید میدانی نیست. [گزارش مأموریت ۲۹](mission-reports/MISSION29-REPORT-FA.md). جدول ۱۸ حوزه تاریخی و تمام ۲۲ حوزه آینده حفظ شده‌اند و زمان نخستین عملکرد اثبات‌نشده `UNKNOWN` است.

## مأموریت ۳۰ — حفاظت از تعارض (ناقص)

به‌روزرسانی منبع، مقدار دارای مشاهده‌های متعارض را با مقدار داده اصلی بی‌صدا جایگزین نمی‌کند و رفع صریح تعارض لازم است. آزمون مصنوعی دو چاه، اجرای ذخیره‌شده را در تاریخچه انتخاب و شناسه دقیق را در ناحیه نتیجه بررسی می‌کند. رفع کامل تعارض در سطح فیلد و مدل چندحلقه‌ای هنوز کامل نیستند. [گزارش فارسی](mission-reports/MISSION30-REPORT-FA.md). ۱۸ حوزه تاریخی، ۲۲ حوزه آینده و ۱۶ موتور بدون ارتقای وضعیت حفظ شده‌اند.

## مأموریت ۳۲ — ناقص
سناریوی محدود گردش آرام نیوتنی با نسخه‌های سیال، مجموعه، ساختار و پیمایش ذخیره می‌شود. این قابلیت کاتالوگ عمومی BHA، هیدرولیک تأییدشده میدانی یا اتصال سناریو به برنامه و دستورالعمل نیست. وضعیت ۱۷ موتور قبلی، ۱۸ حوزه محصول و ۲۲ حوزه موروثی و موارد نامعلوم بدون ارتقا باقی است.
