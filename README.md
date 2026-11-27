# NetSpeed

تطبيق بسيط لويندوز لقياس سرعة الإنترنت الفعلية (Ping / Download / Upload).

## كيف يقيس (بدون وهم)
- **التحميل/الرفع**: 6 / 4 اتصالات متوازية مع سيرفرات Cloudflare، بيانات عشوائية غير قابلة للضغط، ويُحسب كل بايت يمر فعلاً. أول 2.5 ثانية (slow start) تُستثنى، ثم يُقاس 10 ثوانٍ كاملة.
- **Ping**: 25 رحلة HTTPS على اتصال واحد، مع Min / Avg / Jitter / Packet loss.
- الوحدة Mbps (ميغابِت/ثانية) مثل fast.com و speedtest.net. للتحويل إلى MB/s اقسم على 8.

## التشغيل
- من الكود: `python app.py` (Python 3.9+ فقط، بدون مكتبات إضافية)
- بناء exe: شغّل `build.bat` ← `dist\NetSpeed.exe`
- أو من GitHub: تبويب Actions ← Build Windows exe ← حمّل artifact `NetSpeed-windows`
