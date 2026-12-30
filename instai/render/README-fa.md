# instai/render/ — ساختِ فایل

مونتاژ، دوربین، کپشن، عروسک، آدمک چوبی، کنترلِ کیفیت و تحویل.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `assemble.py`، `camera.py`، `ffmpeg.py`؛ `captions.py`، `subtitles.py`، `srt.py`؛ `loudness.py`، `audioqc.py`، `qc.py`، `delivery.py`.
- `puppet/`: عروسکِ دوبعدی؛ `stick/`: کیتِ آدمک چوبی؛ `fa_text.py`: متنِ فارسی با Pillow.
- `puppet/motionlib.py`: کلاینتِ «کتابخانهٔ حرکت و مدلِ» NMarketing — حرکتِ طبیعی (موشن‌کپچرِ CMU/100STYLE، Quaternius CC0، دست‌کلیدیِ NM) به‌جای حرکت‌های دستیِ عروسک؛ با `NM_MOTIONLIB_URL` و `NM_MOTIONLIB_KEY` روشن می‌شود، کلیپ را روی دیسک کَش می‌کند و بی‌شبکه به حرکتِ داخلی برمی‌گردد.
- `prosody.py`: پس‌پردازشِ آهنگِ گفتار (سرعت، زیروبمی، بلندی، تعادلِ زیروبم، مکث) روی wav؛ راهِ پشتیبانِ لحنِ صدا برای هر موتور؛ `analyze` اثرش را می‌سنجد. `ffmpeg_filters` فهرستِ فیلترهای ffmpegِ این رایانه را می‌خواند و `drop_missing` فیلترِ ناموجود (مثلاً `bass` در ffmpegِ کوچک) را تنها کنار می‌گذارد تا بقیهٔ تغییرها هنوز اعمال شوند. از ۰٫۳۰ `_bright_check`/`air_fix_db`/`spectral_tilt`: اگر زیروبمی/سرعت یا فشرده‌ساز روشنیِ صدا را از «اثرِ EQ ِ تنها» دور کرده باشد (روی MOSSِ واقعی +۳ نیم‌پرده ⇐ ۶٫۵dB تیره‌تر)، یک قفسهٔ ۴kHz جبران می‌کند و در `applied.air_fix_db` گزارش می‌شود.

## اگر خواستید عوض کنید

- پریستِ کپشنِ تازه: `captions.PRESETS`؛ شبکهٔ تحویلِ تازه: `delivery.NETWORKS`.
- `colour.py`: رنگِ خانه BT.601 با نشان است؛ گامِ آخر آن را BT.709 می‌کند و نشانش را می‌نویسد، تا گوشی و مرورگر همان رنگِ عکس‌ها را نشان دهند.
