# instai/render/ — ساختِ فایل

مونتاژ، دوربین، کپشن، عروسک، آدمک چوبی، کنترلِ کیفیت و تحویل.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `assemble.py`، `camera.py`، `ffmpeg.py`؛ `captions.py`، `subtitles.py`، `srt.py`؛ `loudness.py`، `audioqc.py`، `qc.py`، `delivery.py`.
- `puppet/`: عروسکِ دوبعدی؛ `stick/`: کیتِ آدمک چوبی؛ `fa_text.py`: متنِ فارسی با Pillow.
- `prosody.py`: پس‌پردازشِ آهنگِ گفتار (سرعت، زیروبمی، بلندی، تعادلِ زیروبم، مکث) روی wav؛ راهِ پشتیبانِ لحنِ صدا برای هر موتور؛ `analyze` اثرش را می‌سنجد. `ffmpeg_filters` فهرستِ فیلترهای ffmpegِ این رایانه را می‌خواند و `drop_missing` فیلترِ ناموجود (مثلاً `bass` در ffmpegِ کوچک) را تنها کنار می‌گذارد تا بقیهٔ تغییرها هنوز اعمال شوند.

## اگر خواستید عوض کنید

- پریستِ کپشنِ تازه: `captions.PRESETS`؛ شبکهٔ تحویلِ تازه: `delivery.NETWORKS`.
